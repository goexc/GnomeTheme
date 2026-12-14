#!/usr/bin/env python3
"""
Aero7 Glass - Windows 7 Reference Pack Importer & Visual Resource Cataloger

Unpacks a ZIP archive created by `src/tools/win7_collector/collect_win7_assets.bat`
(or scans an already-unpacked Windows 7 folder) into gitignored `extracted/`,
losslessly extracts ALL Windows 7 icons (RT_GROUP_ICON), UI bitmaps (RT_BITMAP),
and embedded PNG/IMAGE sprites (e.g. aero.msstyles, PhotoViewer.dll, authui.dll,
ExplorerFrame.dll, shellstyle.dll) plus cursor previews, and builds an offline
searchable HTML reference catalog (`extracted/win7-reference/index.html`).

Optionally pass `--apply-byoa` to also run `src/tools/win_asset_converter.py`
against the unpacked Windows 7 source and populate gitignored `local-assets/`.

Zero external dependencies (Python 3 stdlib only).
"""

from __future__ import annotations

import argparse
import html
import json
import os
import re
import shutil
import stat
import struct
import sys
import zipfile
from collections import Counter
from pathlib import Path
from typing import Any

REPO_ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(REPO_ROOT / "src" / "tools"))

import win_asset_converter as wac  # noqa: E402

PNG_MAGIC = wac.PNG_MAGIC
RT_BITMAP = 2
RT_ICON = 3
RT_RCDATA = 10
RT_GROUP_ICON = 14

DEFAULT_UNPACK_DIR = REPO_ROOT / "extracted" / "win7-ultimate"
DEFAULT_REF_DIR = REPO_ROOT / "extracted" / "win7-reference"

# Binaries whose RT_BITMAP resources are especially valuable for UI/theme reference
UI_BITMAP_BINARIES = {
    "explorer.exe",
    "explorerframe.dll",
    "authui.dll",
    "photoviewer.dll",
    "shellstyle.dll",
    "aero.msstyles",
    "basebrd.dll",
    "shellbrd.dll",
    "winbrand.dll",
    "wmploc.dll",
    "ieframe.dll",
    "imageres.dll",
    "shell32.dll",
    "actioncenter.dll",
    "pnidui.dll",
    "sndvolsso.dll",
    "batmeter.dll",
    "stobject.dll",
    "sidebar.exe",
    "calc.exe",
    "snippingtool.exe",
    "taskmgr.exe",
}


# ---------------------------------------------------------------------------
# 1. Extended Pure-Python PE Resource Reader (Icons + Bitmaps + PNG/IMAGE)
# ---------------------------------------------------------------------------

def decode_rt_bitmap_extended(dib: bytes) -> tuple[int, int, bytes] | None:
    """Decode Windows RT_BITMAP DIB (1/4/8/24/32 bpp) to lossless RGBA PNG."""
    if len(dib) < 40:
        return None
    bi_size, bi_w, bi_h_raw, _planes, bpp, compression = struct.unpack_from("<IiiHHI", dib, 0)
    if bi_size < 40 or compression not in (0, 3) or bi_w <= 0 or bi_h_raw == 0:
        return None
    top_down = bi_h_raw < 0
    bi_h = abs(bi_h_raw)
    if bi_w > 4096 or bi_h > 4096 or bpp not in (1, 4, 8, 24, 32):
        return None

    clr_used = struct.unpack_from("<I", dib, 32)[0]
    palette_count = 0
    if bpp <= 8:
        max_colors = 1 << bpp
        if clr_used > max_colors:
            return None
        palette_count = clr_used if clr_used > 0 else max_colors
    elif compression == 3 and bi_size == 40:
        # BI_BITFIELDS has 3 DWORD masks after BITMAPINFOHEADER
        if len(dib) < 52:
            return None
        bi_size = 52

    palette_off = bi_size
    pixel_off = palette_off + palette_count * 4
    stride = ((bi_w * bpp + 31) // 32) * 4
    if palette_off > len(dib) or pixel_off + stride * bi_h > len(dib):
        return None

    palette: list[tuple[int, int, int]] = []
    for i in range(palette_count):
        b, g, r, _ = struct.unpack_from("<BBBB", dib, palette_off + i * 4)
        palette.append((r, g, b))

    # For 32bpp RT_BITMAP, check whether alpha channel is actually used (non-zero anywhere)
    has_alpha = False
    if bpp == 32:
        for y in range(bi_h):
            rs = pixel_off + y * stride
            for x in range(bi_w):
                if dib[rs + x * 4 + 3] != 0:
                    has_alpha = True
                    break
            if has_alpha:
                break

    rows: list[bytes] = []
    for dst_y in range(bi_h):
        src_y = dst_y if top_down else (bi_h - 1 - dst_y)
        rs = pixel_off + src_y * stride
        out = bytearray(bi_w * 4)
        if bpp == 32:
            for x in range(bi_w):
                off = rs + x * 4
                b, g, r, al = dib[off], dib[off + 1], dib[off + 2], dib[off + 3]
                o = x * 4
                out[o] = r
                out[o + 1] = g
                out[o + 2] = b
                out[o + 3] = al if has_alpha else 255
        elif bpp == 24:
            for x in range(bi_w):
                off = rs + x * 3
                b, g, r = dib[off], dib[off + 1], dib[off + 2]
                o = x * 4
                out[o] = r
                out[o + 1] = g
                out[o + 2] = b
                out[o + 3] = 255
        elif bpp == 8:
            for x in range(bi_w):
                idx = dib[rs + x]
                r, g, b = palette[idx] if idx < len(palette) else (0, 0, 0)
                o = x * 4
                out[o] = r
                out[o + 1] = g
                out[o + 2] = b
                out[o + 3] = 255
        elif bpp == 4:
            for x in range(bi_w):
                byte = dib[rs + (x // 2)]
                idx = (byte >> 4) if (x % 2 == 0) else (byte & 0x0F)
                r, g, b = palette[idx] if idx < len(palette) else (0, 0, 0)
                o = x * 4
                out[o] = r
                out[o + 1] = g
                out[o + 2] = b
                out[o + 3] = 255
        elif bpp == 1:
            for x in range(bi_w):
                byte = dib[rs + (x // 8)]
                idx = (byte >> (7 - (x % 8))) & 1
                r, g, b = palette[idx] if idx < len(palette) else (0, 0, 0)
                o = x * 4
                out[o] = r
                out[o + 1] = g
                out[o + 2] = b
                out[o + 3] = 255
        rows.append(bytes(out))

    return bi_w, bi_h, wac.encode_rgba_png(bi_w, bi_h, rows)


class FullPEResourceReader(wac.PEResourceReader):
    """Extends PEResourceReader to also capture embedded PNG/IMAGE/STREAM/RCDATA blobs."""

    def __init__(self, path: Path) -> None:
        self.embedded_pngs: list[tuple[str, int | str, bytes]] = []  # (rtype_label, res_id, png_bytes)
        super().__init__(path)

    def _walk_root(self, root_off: int) -> None:
        super()._walk_root(root_off)
        for rtype, is_dir, type_off in self._read_dir_entries(root_off):
            if not is_dir:
                continue
            if rtype in (RT_BITMAP, RT_ICON, RT_GROUP_ICON):
                continue
            # Inspect named image/png/stream types (aero.msstyles IMAGE, PhotoViewer/authui PNG, etc.) & RCDATA
            is_interesting_str = isinstance(rtype, str) and rtype.upper() in (
                "IMAGE", "PNG", "STREAM", "BITMAP", "ICON", "RCDATA", "UIIMAGE", "WIC"
            )
            if not (is_interesting_str or rtype == RT_RCDATA):
                continue
            type_label = str(rtype) if isinstance(rtype, str) else "RCDATA"
            for res_id, is_sub, sub_off in self._read_dir_entries(type_off):
                if not is_sub:
                    continue
                blob = self._extract_first_leaf(sub_off)
                if blob and len(blob) >= 24 and blob[:8] == PNG_MAGIC:
                    self.embedded_pngs.append((type_label, res_id, blob))


def decode_bmp_file_to_png(bmp_path: Path) -> tuple[int, int, bytes] | None:
    """Convert a standalone .bmp file (BITMAPFILEHEADER + DIB) into lossless RGBA PNG."""
    raw = bmp_path.read_bytes()
    if len(raw) < 54 or raw[:2] != b"BM":
        return None
    return decode_rt_bitmap_extended(raw[14:])


def render_cursor_preview_png(cur_path: Path) -> tuple[int, int, bytes, bool, int] | None:
    """Render first frame of a .cur or .ani file into (w, h, png_bytes, is_animated, frame_count)."""
    data = cur_path.read_bytes()
    is_ani = len(data) >= 12 and data[:4] == b"RIFF" and data[8:12] == b"ACON"
    frame_count = 1
    cur_blob = data

    if is_ani:
        raw_frames: list[bytes] = []
        pos = 12
        while pos + 8 <= len(data):
            cid = data[pos : pos + 4]
            csz = struct.unpack_from("<I", data, pos + 4)[0]
            cdata = data[pos + 8 : pos + 8 + csz]
            pos += 8 + csz + (csz & 1)
            if cid == b"LIST" and len(cdata) >= 4 and cdata[:4] == b"fram":
                fpos = 4
                while fpos + 8 <= len(cdata):
                    fid = cdata[fpos : fpos + 4]
                    fsz = struct.unpack_from("<I", cdata, fpos + 4)[0]
                    fblob = cdata[fpos + 8 : fpos + 8 + fsz]
                    fpos += 8 + fsz + (fsz & 1)
                    if fid == b"icon":
                        raw_frames.append(fblob)
        if not raw_frames:
            return None
        frame_count = len(raw_frames)
        cur_blob = raw_frames[0]

    parsed = wac._parse_cur_blob_all_sizes(cur_blob, target_sizes=(48, 32, 64, 96, 128))
    if not parsed:
        return None
    # Prefer 48px or 32px or largest available
    best = max(parsed, key=lambda t: (1 if t[0] in (32, 48) else 0, t[0]))
    w, h, _hx, _hy, argb = best
    rows: list[bytes] = []
    for y in range(h):
        row = bytearray(w * 4)
        for x in range(w):
            px = argb[y * w + x]
            a = (px >> 24) & 0xFF
            pr = (px >> 16) & 0xFF
            pg = (px >> 8) & 0xFF
            pb = px & 0xFF
            # Un-premultiply for PNG
            if a == 0:
                r = g = b = 0
            elif a == 255:
                r, g, b = pr, pg, pb
            else:
                r = min(255, (pr * 255 + (a // 2)) // a)
                g = min(255, (pg * 255 + (a // 2)) // a)
                b = min(255, (pb * 255 + (a // 2)) // a)
            o = x * 4
            row[o] = r
            row[o + 1] = g
            row[o + 2] = b
            row[o + 3] = a
        rows.append(bytes(row))
    return w, h, wac.encode_rgba_png(w, h, rows), is_ani, frame_count


# ---------------------------------------------------------------------------
# 2. Safe ZIP Unpacker & Read-Only-Safe Filesystem Helpers
# ---------------------------------------------------------------------------

MAX_ZIP_TOTAL_BYTES = 2 * 1024 * 1024 * 1024  # 2 GiB
MAX_ZIP_FILE_BYTES = 256 * 1024 * 1024        # 256 MiB


def _make_writable(path: Path) -> None:
    try:
        os.chmod(path, os.stat(path).st_mode | stat.S_IWRITE)
    except OSError:
        pass


def _rmtree_force(path: Path) -> None:
    if not path.exists():
        return

    def _handle_err(func: Any, fpath: str, _exc: Any) -> None:
        try:
            os.chmod(fpath, stat.S_IWRITE | stat.S_IREAD)
        except OSError:
            pass
        func(fpath)

    if sys.version_info >= (3, 12):
        shutil.rmtree(path, onexc=_handle_err)
    else:
        shutil.rmtree(path, onerror=_handle_err)


def safe_unpack_zip(zip_path: Path, dest_dir: Path, merge: bool = False) -> int:
    if dest_dir.exists() and not merge:
        _rmtree_force(dest_dir)
    dest_dir.mkdir(parents=True, exist_ok=True)
    dest_resolved = dest_dir.resolve()
    has_manifest = (dest_resolved / "manifest.json").is_file()
    count = 0
    total_written = 0
    with zipfile.ZipFile(zip_path, "r") as zf:
        for info in zf.infolist():
            if info.is_dir():
                continue
            unix_mode = (info.external_attr >> 16) & 0o170000
            if unix_mode == 0o120000:
                raise RuntimeError(f"Unsafe ZIP symlink entry detected: {info.filename}")
            rel = info.filename.replace("\\", "/").lstrip("/")
            if not rel:
                continue
            if merge and has_manifest and rel.lower() == "manifest.json":
                rel = f"manifest.{_safe_slug(zip_path.stem)}.json"
            target = (dest_resolved / rel).resolve()
            try:
                target.relative_to(dest_resolved)
            except ValueError as exc:
                raise RuntimeError(f"Unsafe ZIP path detected: {info.filename}") from exc
            if info.file_size > MAX_ZIP_FILE_BYTES:
                raise RuntimeError(
                    f"ZIP entry exceeds max allowed size ({MAX_ZIP_FILE_BYTES} bytes): {info.filename}"
                )
            target.parent.mkdir(parents=True, exist_ok=True)
            if target.exists():
                _make_writable(target)
            file_written = 0
            try:
                with zf.open(info, "r") as src_f, target.open("wb") as dst_f:
                    while True:
                        chunk = src_f.read(65536)
                        if not chunk:
                            break
                        file_written += len(chunk)
                        total_written += len(chunk)
                        if file_written > MAX_ZIP_FILE_BYTES:
                            raise RuntimeError(
                                f"ZIP entry exceeds max allowed size ({MAX_ZIP_FILE_BYTES} bytes): {info.filename}"
                            )
                        if total_written > MAX_ZIP_TOTAL_BYTES:
                            raise RuntimeError(
                                f"ZIP archive exceeds max total unpacked size ({MAX_ZIP_TOTAL_BYTES} bytes)"
                            )
                        dst_f.write(chunk)
            except BaseException:
                try:
                    target.unlink(missing_ok=True)
                except OSError:
                    pass
                raise
            count += 1
    return count


def _safe_slug(name: str) -> str:
    return re.sub(r"[^A-Za-z0-9._-]+", "_", name).strip("_") or "item"


# ---------------------------------------------------------------------------
# 3. Reference Extraction Pipeline
# ---------------------------------------------------------------------------

def extract_reference_catalog(
    source_root: Path,
    ref_dir: Path,
    all_sizes: bool = False,
    all_bitmaps: bool = False,
) -> dict[str, Any]:
    if ref_dir.exists():
        _rmtree_force(ref_dir)
    ref_dir.mkdir(parents=True, exist_ok=True)

    manifest_info: dict[str, Any] = {}
    manifest_file = wac._find_case_insensitive(source_root, "manifest.json")
    if manifest_file is not None and manifest_file.is_file():
        try:
            manifest_info = json.loads(manifest_file.read_text(encoding="utf-8-sig"))
        except Exception:
            manifest_info = {}

    items: list[dict[str, Any]] = []

    # Discover PE binaries (.dll, .exe, .cpl, .msstyles, .mun) case-insensitively
    pe_exts = (".dll", ".exe", ".cpl", ".msstyles", ".mun")
    pe_files: list[Path] = wac.find_files_ci(source_root, pe_exts, recursive=True)

    # Prefer .mun over empty stub .dll when both exist (e.g. if tested on Win10/11)
    mun_bases = {
        p.name[:-4].lower()
        for p in pe_files
        if p.name.lower().endswith(".mun")
    }

    parsed_binaries = 0
    for pe_path in pe_files:
        low_name = pe_path.name.lower()
        display_bin = pe_path.name[:-4] if low_name.endswith(".mun") else pe_path.name
        bin_slug = _safe_slug(display_bin)

        try:
            reader = FullPEResourceReader(pe_path)
        except Exception:
            continue

        # Skip empty Win10/11 stubs if corresponding .mun was also collected
        if (not low_name.endswith(".mun")) and (low_name in mun_bases):
            if not reader.groups and not reader.bitmaps and not reader.embedded_pngs:
                continue

        has_any = bool(reader.groups or reader.bitmaps or reader.embedded_pngs)
        if not has_any:
            continue
        parsed_binaries += 1

        # A) RT_GROUP_ICON
        if reader.groups:
            icon_dir = ref_dir / "icons" / bin_slug
            icon_dir.mkdir(parents=True, exist_ok=True)
            for grp_id in sorted(reader.groups.keys(), key=lambda x: (0, x) if isinstance(x, int) else (1, str(x))):
                frames = reader.extract_group_pngs(grp_id)
                if not frames:
                    continue
                sizes_sorted = sorted(frames.keys())
                max_sz = sizes_sorted[-1]
                id_str = str(grp_id)
                id_slug = _safe_slug(id_str)
                out_name = f"id_{id_slug}_{max_sz}px.png"
                out_file = icon_dir / out_name
                out_file.write_bytes(frames[max_sz])

                if all_sizes and len(sizes_sorted) > 1:
                    multi_dir = icon_dir / f"id_{id_slug}_all"
                    multi_dir.mkdir(parents=True, exist_ok=True)
                    for sz, pbytes in frames.items():
                        (multi_dir / f"{sz}x{sz}.png").write_bytes(pbytes)

                items.append({
                    "kind": "icon",
                    "source": display_bin,
                    "source_rel": pe_path.relative_to(source_root).as_posix(),
                    "res_type": "RT_GROUP_ICON",
                    "res_id": grp_id,
                    "width": max_sz,
                    "height": max_sz,
                    "sizes": sizes_sorted,
                    "preview": out_file.relative_to(ref_dir).as_posix(),
                })

        # B) Embedded PNG / IMAGE / STREAM resources (aero.msstyles, PhotoViewer.dll, authui.dll, etc.)
        if reader.embedded_pngs:
            img_dir = ref_dir / "images" / bin_slug
            img_dir.mkdir(parents=True, exist_ok=True)
            for rtype_label, res_id, png_bytes in reader.embedded_pngs:
                w, h = wac.png_dimensions(png_bytes)
                if w <= 0 or h <= 0:
                    continue
                id_slug = _safe_slug(str(res_id))
                type_slug = _safe_slug(rtype_label)
                out_name = f"{type_slug}_{id_slug}_{w}x{h}.png"
                out_file = img_dir / out_name
                out_file.write_bytes(png_bytes)
                items.append({
                    "kind": "image",
                    "source": display_bin,
                    "source_rel": pe_path.relative_to(source_root).as_posix(),
                    "res_type": rtype_label,
                    "res_id": res_id,
                    "width": w,
                    "height": h,
                    "sizes": [max(w, h)],
                    "preview": out_file.relative_to(ref_dir).as_posix(),
                })

        # C) RT_BITMAP resources (for key UI binaries or all if requested)
        if reader.bitmaps and (all_bitmaps or display_bin.lower() in UI_BITMAP_BINARIES):
            bmp_dir = ref_dir / "bitmaps" / bin_slug
            bmp_dir.mkdir(parents=True, exist_ok=True)
            for bmp_id in sorted(
                reader.bitmaps.keys(),
                key=lambda x: (0, x) if isinstance(x, int) else (1, str(x)),
            ):
                dec = decode_rt_bitmap_extended(reader.bitmaps[bmp_id])
                if not dec:
                    continue
                bw, bh, png_bytes = dec
                bmp_slug = str(bmp_id) if isinstance(bmp_id, int) else _safe_slug(str(bmp_id))
                out_name = f"bmp_{bmp_slug}_{bw}x{bh}.png"
                out_file = bmp_dir / out_name
                out_file.write_bytes(png_bytes)
                items.append({
                    "kind": "bitmap",
                    "source": display_bin,
                    "source_rel": pe_path.relative_to(source_root).as_posix(),
                    "res_type": "RT_BITMAP",
                    "res_id": bmp_id,
                    "width": bw,
                    "height": bh,
                    "sizes": [max(bw, bh)],
                    "preview": out_file.relative_to(ref_dir).as_posix(),
                })

    # D) Cursors previews (.cur / .ani, case-insensitive lookup)
    cursors_src = (
        wac._resolve_relative_dir_ci(source_root, "Windows/Cursors")
        or wac._resolve_relative_dir_ci(source_root, "Cursors")
    )
    if cursors_src is not None and cursors_src.is_dir():
        cur_prev_dir = ref_dir / "cursors"
        cur_prev_dir.mkdir(parents=True, exist_ok=True)
        for cf in wac.find_files_ci(cursors_src, (".cur", ".ani"), recursive=True):
            try:
                res = render_cursor_preview_png(cf)
            except Exception:
                res = None
            if not res:
                continue
            cw, ch, png_bytes, is_ani, frame_cnt = res
            out_file = cur_prev_dir / f"{_safe_slug(cf.name)}.png"
            out_file.write_bytes(png_bytes)
            items.append({
                "kind": "cursor",
                "source": "Windows/Cursors",
                "source_rel": cf.relative_to(source_root).as_posix(),
                "res_type": f"ANI ({frame_cnt}f)" if is_ani else "CUR",
                "res_id": cf.name,
                "width": cw,
                "height": ch,
                "sizes": [cw],
                "preview": out_file.relative_to(ref_dir).as_posix(),
            })

    # E) Avatars, Gadgets & Wallpapers previews (case-insensitive paths + regional MCT themes)
    media_root_specs = [
        ("avatar", "User Account Pictures", ("ProgramData/Microsoft/User Account Pictures", "User Account Pictures")),
        ("gadget", "Windows Sidebar Gadgets", ("Program Files/Windows Sidebar/Gadgets", "Windows Sidebar/Gadgets")),
        ("wallpaper", "Wallpapers", ("Windows/Web/Wallpaper", "Web/Wallpaper")),
        ("wallpaper", "Regional MCT Wallpapers", ("Windows/Globalization/MCT", "Globalization/MCT")),
        ("wallpaper", "OOBE Logon Background", ("Windows/System32/oobe", "System32/oobe", "oobe")),
    ]
    for kind, src_label, rel_cands in media_root_specs:
        mroot = None
        for rel_c in rel_cands:
            resolved_m = wac._resolve_relative_dir_ci(source_root, rel_c)
            if resolved_m is not None:
                mroot = resolved_m
                break
        if mroot is None or not mroot.is_dir():
            continue
        out_sub = ref_dir / f"{kind}s"
        out_sub.mkdir(parents=True, exist_ok=True)
        for mf in wac.find_files_ci(mroot, (".png", ".jpg", ".jpeg", ".bmp", ".gif"), recursive=True):
            ext = mf.suffix.lower()
            rel_sub = mf.relative_to(mroot)
            slug = _safe_slug("_".join(rel_sub.parts))
            if ext == ".bmp":
                dec = decode_bmp_file_to_png(mf)
                if not dec:
                    continue
                mw, mh, png_bytes = dec
                out_file = out_sub / f"{slug}.png"
                out_file.write_bytes(png_bytes)
            else:
                out_file = out_sub / slug
                shutil.copy2(mf, out_file)
                mw, mh = (wac.png_dimensions(out_file.read_bytes()) if ext == ".png" else (0, 0))
            items.append({
                "kind": kind,
                "source": src_label,
                "source_rel": mf.relative_to(source_root).as_posix(),
                "res_type": ext.lstrip(".").upper(),
                "res_id": rel_sub.as_posix(),
                "width": mw,
                "height": mh,
                "sizes": [max(mw, mh)] if mw and mh else [],
                "preview": out_file.relative_to(ref_dir).as_posix(),
            })

    summary = {
        "host": manifest_info.get("host", {}),
        "collected_at": manifest_info.get("collected_at", ""),
        "mode": manifest_info.get("mode", ""),
        "parsed_binaries": parsed_binaries,
        "total_items": len(items),
        "by_kind": dict(Counter(it["kind"] for it in items)),
        "by_source": dict(Counter(it["source"] for it in items).most_common()),
    }

    catalog_data = {"summary": summary, "items": items}
    (ref_dir / "catalog.json").write_text(
        json.dumps(catalog_data, indent=2, ensure_ascii=False) + "\n",
        encoding="utf-8",
    )

    write_html_catalog(ref_dir / "index.html", summary, items)
    return summary


# ---------------------------------------------------------------------------
# 4. Offline Interactive Visual Catalog Generator (index.html)
# ---------------------------------------------------------------------------

def write_html_catalog(html_path: Path, summary: dict[str, Any], items: list[dict[str, Any]]) -> None:
    host = summary.get("host", {})
    os_title = " ".join(
        p for p in (host.get("os_caption", ""), host.get("service_pack", ""), host.get("architecture", "")) if p
    ).strip() or "Windows 7 Reference Pack"
    build_str = f"Build {host['os_build']}" if host.get("os_build") else ""
    subtitle = " · ".join(p for p in (os_title, build_str, summary.get("collected_at", "")) if p)

    # Embed compact JSON payload safely inside script tag
    payload_json = json.dumps(items, ensure_ascii=False, separators=(",", ":")).replace("</", "<\\/")
    sources_json = json.dumps(list(summary.get("by_source", {}).items()), ensure_ascii=False).replace("</", "<\\/")
    kinds_json = json.dumps(summary.get("by_kind", {}), ensure_ascii=False).replace("</", "<\\/")

    doc = f"""<!DOCTYPE html>
<html lang="zh-CN">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>Aero7 Glass — Windows 7 系统图标与 UI 参考图库</title>
<style>
  :root {{
    --bg: #0f1722;
    --panel: #162233;
    --panel-2: #1d2d44;
    --border: #2c4363;
    --text: #e8f1fb;
    --muted: #93acc8;
    --accent: #38bdf8;
    --card-bg: #182536;
  }}
  * {{ box-sizing: border-box; }}
  body {{
    margin: 0;
    font-family: "Segoe UI", "Microsoft YaHei UI", system-ui, -apple-system, sans-serif;
    background: var(--bg);
    color: var(--text);
  }}
  header {{
    position: sticky;
    top: 0;
    z-index: 20;
    background: linear-gradient(180deg, rgba(16,44,78,0.96), rgba(14,27,44,0.96));
    backdrop-filter: blur(12px);
    border-bottom: 1px solid rgba(125,211,252,0.28);
    padding: 14px 20px;
  }}
  .top-row {{
    display: flex;
    flex-wrap: wrap;
    align-items: baseline;
    justify-content: space-between;
    gap: 8px 16px;
    margin-bottom: 12px;
  }}
  h1 {{
    margin: 0;
    font-size: 18px;
    font-weight: 600;
    letter-spacing: 0.2px;
  }}
  .sub {{
    font-size: 12px;
    color: var(--muted);
  }}
  .controls {{
    display: flex;
    flex-wrap: wrap;
    gap: 8px;
    align-items: center;
  }}
  input, select, button {{
    background: var(--panel);
    color: var(--text);
    border: 1px solid var(--border);
    border-radius: 6px;
    padding: 6px 10px;
    font-size: 13px;
    outline: none;
  }}
  input:focus, select:focus {{ border-color: var(--accent); }}
  input[type="search"] {{ min-width: 220px; flex: 1 1 220px; max-width: 360px; }}
  button {{ cursor: pointer; }}
  button:hover {{ background: var(--panel-2); }}
  .tabs {{ display: flex; flex-wrap: wrap; gap: 6px; }}
  .tab {{ padding: 5px 10px; font-size: 12px; border-radius: 999px; }}
  .tab.active {{
    background: linear-gradient(180deg, #38bdf8, #0284c7);
    color: #fff;
    border-color: #7dd3fc;
    font-weight: 600;
  }}
  .bg-swatches {{ display: inline-flex; gap: 4px; align-items: center; margin-left: auto; }}
  .swatch {{
    width: 24px; height: 24px; padding: 0; border-radius: 5px;
    border: 2px solid transparent;
  }}
  .swatch.active {{ border-color: #7dd3fc; }}
  .sw-check {{ background: repeating-conic-gradient(#cbd5e1 0% 25%, #94a3b8 0% 50%) 50% / 12px 12px; }}
  .sw-aero  {{ background: linear-gradient(135deg, #0b4f8a, #2488c8); }}
  .sw-dark  {{ background: #14181f; }}
  .sw-light {{ background: #f8fafc; }}

  .status-bar {{
    padding: 10px 20px 0;
    font-size: 12px;
    color: var(--muted);
    display: flex;
    justify-content: space-between;
    align-items: center;
  }}
  .grid {{
    display: grid;
    grid-template-columns: repeat(auto-fill, minmax(148px, 1fr));
    gap: 12px;
    padding: 14px 20px 32px;
  }}
  .grid.compact {{ grid-template-columns: repeat(auto-fill, minmax(108px, 1fr)); gap: 8px; }}
  .grid.large {{ grid-template-columns: repeat(auto-fill, minmax(220px, 1fr)); gap: 14px; }}

  .card {{
    background: var(--card-bg);
    border: 1px solid rgba(148,163,184,0.18);
    border-radius: 8px;
    overflow: hidden;
    cursor: pointer;
    transition: transform 0.12s ease, border-color 0.12s ease;
    display: flex;
    flex-direction: column;
  }}
  .card:hover {{
    transform: translateY(-2px);
    border-color: rgba(56,189,248,0.7);
  }}
  .thumb {{
    height: 104px;
    display: flex;
    align-items: center;
    justify-content: center;
    padding: 10px;
    overflow: hidden;
  }}
  .grid.compact .thumb {{ height: 74px; padding: 6px; }}
  .grid.large .thumb {{ height: 156px; padding: 12px; }}
  .thumb img {{
    max-width: 100%;
    max-height: 100%;
    object-fit: contain;
    image-rendering: auto;
  }}
  .bg-check .thumb {{ background: repeating-conic-gradient(#cbd5e1 0% 25%, #94a3b8 0% 50%) 50% / 14px 14px; }}
  .bg-aero  .thumb {{ background: linear-gradient(135deg, #0b4f8a 0%, #1c78b8 55%, #114574 100%); }}
  .bg-dark  .thumb {{ background: #14181f; }}
  .bg-light .thumb {{ background: #f8fafc; }}

  .meta {{
    padding: 7px 9px;
    border-top: 1px solid rgba(148,163,184,0.14);
    font-size: 11px;
    line-height: 1.35;
  }}
  .meta-top {{
    display: flex;
    justify-content: space-between;
    gap: 6px;
    font-weight: 600;
    color: var(--text);
  }}
  .meta-id {{ overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }}
  .meta-dim {{ color: #7dd3fc; flex-shrink: 0; font-family: Consolas, monospace; }}
  .meta-src {{ color: var(--muted); overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }}

  .pager {{
    display: flex;
    justify-content: center;
    gap: 10px;
    padding: 0 20px 36px;
    align-items: center;
  }}

  dialog {{
    background: #132030;
    color: var(--text);
    border: 1px solid rgba(125,211,252,0.4);
    border-radius: 12px;
    max-width: 680px;
    width: calc(100vw - 32px);
    padding: 0;
    box-shadow: 0 24px 64px rgba(0,0,0,0.65);
  }}
  dialog::backdrop {{ background: rgba(4, 10, 18, 0.72); backdrop-filter: blur(4px); }}
  .dlg-head {{
    display: flex;
    justify-content: space-between;
    align-items: center;
    padding: 12px 16px;
    border-bottom: 1px solid var(--border);
  }}
  .dlg-body {{ padding: 16px; }}
  .dlg-preview {{
    min-height: 220px;
    max-height: 360px;
    border-radius: 8px;
    display: flex;
    align-items: center;
    justify-content: center;
    padding: 18px;
    margin-bottom: 14px;
    overflow: auto;
  }}
  .dlg-preview img {{ max-width: 100%; max-height: 320px; object-fit: contain; }}
  .kv {{ display: grid; grid-template-columns: 110px 1fr; gap: 6px 12px; font-size: 13px; }}
  .kv .k {{ color: var(--muted); }}
  .code-box {{
    margin-top: 12px;
    background: #0b131e;
    border: 1px solid var(--border);
    border-radius: 6px;
    padding: 9px 11px;
    font-family: Consolas, monospace;
    font-size: 12px;
    color: #7dd3fc;
    display: flex;
    justify-content: space-between;
    align-items: center;
    gap: 10px;
    word-break: break-all;
  }}
</style>
</head>
<body class="bg-check">
<header>
  <div class="top-row">
    <h1>Aero7 Glass — Windows 7 参考资源图库</h1>
    <div class="sub">{html.escape(subtitle)}</div>
  </div>
  <div class="controls">
    <div class="tabs" id="kindTabs"></div>
    <select id="sourceSelect"><option value="">全部来源文件</option></select>
    <input type="search" id="searchInput" placeholder="搜索 ID / 文件名 / 尺寸 (如 256 或 184)...">
    <select id="sizeMode">
      <option value="">标准网格</option>
      <option value="compact">紧凑网格</option>
      <option value="large">大图预览</option>
    </select>
    <div class="bg-swatches" title="切换预览背景">
      <button class="swatch sw-check active" data-bg="bg-check" title="棋盘格"></button>
      <button class="swatch sw-aero" data-bg="bg-aero" title="Aero 蓝玻璃"></button>
      <button class="swatch sw-dark" data-bg="bg-dark" title="深色背景"></button>
      <button class="swatch sw-light" data-bg="bg-light" title="浅色背景"></button>
    </div>
  </div>
</header>

<div class="status-bar">
  <span id="countInfo"></span>
  <span id="pageInfo"></span>
</div>

<main class="grid" id="grid"></main>
<div class="pager" id="pager"></div>

<dialog id="detailDialog">
  <div class="dlg-head">
    <strong id="dlgTitle">详情</strong>
    <button id="dlgClose">关闭</button>
  </div>
  <div class="dlg-body">
    <div class="dlg-preview thumb" id="dlgPreview"></div>
    <div class="kv" id="dlgKv"></div>
    <div class="code-box">
      <code id="dlgSnippet"></code>
      <button id="dlgCopy">复制映射</button>
    </div>
  </div>
</dialog>

<script>
const ITEMS = {payload_json};
const SOURCES = {sources_json};
const KINDS = {kinds_json};

const KIND_LABELS = {{
  all: '全部',
  icon: '系统图标 (ICO)',
  image: 'Aero/UI 精灵 (PNG)',
  bitmap: '位图 (BMP)',
  cursor: '鼠标指针',
  avatar: '用户头像',
  gadget: '桌面小工具',
  wallpaper: '壁纸/登录背景',
}};

function esc(v) {{
  return String(v ?? '').replace(/[&<>"']/g, c => ({{'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}}[c]));
}}

const PAGE_SIZE = 240;
let state = {{ kind: 'all', source: '', query: '', page: 1 }};

const tabsEl = document.getElementById('kindTabs');
const srcSel = document.getElementById('sourceSelect');
const searchEl = document.getElementById('searchInput');
const sizeSel = document.getElementById('sizeMode');
const gridEl = document.getElementById('grid');
const pagerEl = document.getElementById('pager');
const countEl = document.getElementById('countInfo');
const pageEl = document.getElementById('pageInfo');
const dlg = document.getElementById('detailDialog');

function initControls() {{
  const order = ['all', 'icon', 'image', 'bitmap', 'cursor', 'avatar', 'gadget', 'wallpaper'];
  order.forEach(k => {{
    const cnt = k === 'all' ? ITEMS.length : (KINDS[k] || 0);
    if (k !== 'all' && cnt === 0) return;
    const btn = document.createElement('button');
    btn.className = 'tab' + (k === 'all' ? ' active' : '');
    btn.textContent = `${{KIND_LABELS[k] || k}} (${{cnt}})`;
    btn.dataset.kind = k;
    btn.onclick = () => {{
      state.kind = k;
      state.page = 1;
      document.querySelectorAll('.tab').forEach(b => b.classList.toggle('active', b.dataset.kind === k));
      render();
    }};
    tabsEl.appendChild(btn);
  }});

  SOURCES.forEach(([name, cnt]) => {{
    const opt = document.createElement('option');
    opt.value = name;
    opt.textContent = `${{name}} (${{cnt}})`;
    srcSel.appendChild(opt);
  }});

  srcSel.onchange = () => {{ state.source = srcSel.value; state.page = 1; render(); }};
  searchEl.oninput = () => {{ state.query = searchEl.value.trim().toLowerCase(); state.page = 1; render(); }};
  sizeSel.onchange = () => {{ gridEl.className = 'grid ' + sizeSel.value; }};

  document.querySelectorAll('.swatch').forEach(sw => {{
    sw.onclick = () => {{
      document.body.className = sw.dataset.bg;
      document.querySelectorAll('.swatch').forEach(s => s.classList.toggle('active', s === sw));
    }};
  }});

  document.getElementById('dlgClose').onclick = () => dlg.close();
  dlg.onclick = (e) => {{ if (e.target === dlg) dlg.close(); }};
  document.getElementById('dlgCopy').onclick = () => {{
    const text = document.getElementById('dlgSnippet').textContent;
    if (navigator.clipboard) navigator.clipboard.writeText(text);
    const btn = document.getElementById('dlgCopy');
    btn.textContent = '已复制';
    setTimeout(() => btn.textContent = '复制映射', 1200);
  }};
}}

function getFiltered() {{
  return ITEMS.filter(it => {{
    if (state.kind !== 'all' && it.kind !== state.kind) return false;
    if (state.source && it.source !== state.source) return false;
    if (state.query) {{
      const hay = `${{it.source}} ${{it.res_type}} ${{it.res_id}} ${{it.width}}x${{it.height}} ${{it.source_rel}}`.toLowerCase();
      if (!hay.includes(state.query)) return false;
    }}
    return true;
  }});
}}

function openDetail(it) {{
  document.getElementById('dlgTitle').textContent = `${{it.source}} — ${{it.res_type}} #${{it.res_id}}`;
  const prev = document.getElementById('dlgPreview');
  prev.innerHTML = '';
  const img = document.createElement('img');
  img.src = it.preview;
  prev.appendChild(img);

  const dims = (it.width && it.height) ? `${{it.width}} × ${{it.height}} px` : '原始尺寸';
  const sizesStr = (it.sizes && it.sizes.length) ? it.sizes.join(', ') + ' px' : '-';
  document.getElementById('dlgKv').innerHTML = `
    <div class="k">来源文件</div><div>${{esc(it.source_rel)}}</div>
    <div class="k">资源类型</div><div>${{esc(it.res_type)}}</div>
    <div class="k">资源 ID</div><div><code>${{esc(it.res_id)}}</code></div>
    <div class="k">预览尺寸</div><div>${{esc(dims)}}</div>
    <div class="k">包含分辨率</div><div>${{esc(sizesStr)}}</div>
    <div class="k">提取文件</div><div><code>${{esc(it.preview)}}</code></div>
  `;

  let snippet = '';
  if (it.kind === 'icon') {{
    const idLit = typeof it.res_id === 'number' ? it.res_id : JSON.stringify(it.res_id);
    snippet = `("places", "your-icon-name", "${{it.source}}", ${{idLit}}),`;
  }} else if (it.kind === 'bitmap') {{
    snippet = `("output-name.png", "${{it.source}}", ${{it.res_id}}),`;
  }} else {{
    snippet = `${{it.source_rel}}  [${{it.res_type}} #${{it.res_id}}]`;
  }}
  document.getElementById('dlgSnippet').textContent = snippet;
  dlg.showModal();
}}

function render() {{
  const list = getFiltered();
  const totalPages = Math.max(1, Math.ceil(list.length / PAGE_SIZE));
  if (state.page > totalPages) state.page = totalPages;
  const start = (state.page - 1) * PAGE_SIZE;
  const slice = list.slice(start, start + PAGE_SIZE);

  countEl.textContent = `匹配 ${{list.length}} 项（总计 ${{ITEMS.length}} 项）`;
  pageEl.textContent = `第 ${{state.page}} / ${{totalPages}} 页`;

  gridEl.innerHTML = '';
  const frag = document.createDocumentFragment();
  slice.forEach(it => {{
    const card = document.createElement('div');
    card.className = 'card';
    card.onclick = () => openDetail(it);

    const thumb = document.createElement('div');
    thumb.className = 'thumb';
    const img = document.createElement('img');
    img.loading = 'lazy';
    img.src = it.preview;
    img.alt = `${{it.source}} #${{it.res_id}}`;
    thumb.appendChild(img);

    const meta = document.createElement('div');
    meta.className = 'meta';
    const dimText = (it.width && it.height) ? `${{it.width}}×${{it.height}}` : it.res_type;
    meta.innerHTML = `
      <div class="meta-top">
        <span class="meta-id" title="${{esc(it.res_id)}}">#${{esc(it.res_id)}}</span>
        <span class="meta-dim">${{esc(dimText)}}</span>
      </div>
      <div class="meta-src" title="${{esc(it.source)}} (${{esc(it.res_type)}})">${{esc(it.source)}}</div>
    `;
    card.appendChild(thumb);
    card.appendChild(meta);
    frag.appendChild(card);
  }});
  gridEl.appendChild(frag);

  pagerEl.innerHTML = '';
  if (totalPages > 1) {{
    const prev = document.createElement('button');
    prev.textContent = '上一页';
    prev.disabled = state.page <= 1;
    prev.onclick = () => {{ state.page--; render(); window.scrollTo(0, 0); }};
    const next = document.createElement('button');
    next.textContent = '下一页';
    next.disabled = state.page >= totalPages;
    next.onclick = () => {{ state.page++; render(); window.scrollTo(0, 0); }};
    const info = document.createElement('span');
    info.textContent = `${{state.page}} / ${{totalPages}}`;
    pagerEl.append(prev, info, next);
  }}
}}

initControls();
render();
</script>
</body>
</html>
"""
    html_path.write_text(doc, encoding="utf-8")


# ---------------------------------------------------------------------------
# 5. CLI Entry Point
# ---------------------------------------------------------------------------

def main() -> None:
    parser = argparse.ArgumentParser(
        description="Import a collected Windows 7 asset ZIP/folder into extracted/ and generate a visual reference catalog."
    )
    parser.add_argument(
        "pack",
        type=Path,
        help="Path to win7-assets-*.zip (or an already unpacked Windows 7 directory)",
    )
    parser.add_argument(
        "--unpack-dir",
        type=Path,
        default=DEFAULT_UNPACK_DIR,
        help=f"Destination for raw unpacked Win7 files (default: {DEFAULT_UNPACK_DIR})",
    )
    parser.add_argument(
        "--ref-dir",
        type=Path,
        default=DEFAULT_REF_DIR,
        help=f"Destination for extracted PNGs & HTML visual catalog (default: {DEFAULT_REF_DIR})",
    )
    parser.add_argument(
        "--merge",
        action="store_true",
        help="Overlay unpacked ZIP files into --unpack-dir without wiping existing files (useful when combining multiple packs)",
    )
    parser.add_argument(
        "--no-catalog",
        action="store_true",
        help="Skip extracting all reference PNGs and HTML catalog (unpack only)",
    )
    parser.add_argument(
        "--all-sizes",
        action="store_true",
        help="Save every embedded icon resolution (16..256px) alongside the highest-res preview",
    )
    parser.add_argument(
        "--all-bitmaps",
        action="store_true",
        help="Extract RT_BITMAP from every binary (default extracts from core UI/Aero binaries)",
    )
    parser.add_argument(
        "--apply-byoa",
        action="store_true",
        help="Also run win_asset_converter.py to populate gitignored local-assets/ from this Win7 pack",
    )
    parser.add_argument(
        "--cursor-scheme",
        type=str,
        default="Windows Aero L",
        help="Cursor scheme when --apply-byoa is enabled (default: 'Windows Aero L')",
    )
    args = parser.parse_args()

    pack_path = args.pack.resolve()
    if not pack_path.exists():
        raise SystemExit(f"[ERROR] Input not found: {pack_path}")

    if pack_path.is_file() and pack_path.suffix.lower() == ".zip":
        action = "Merging" if args.merge else "Unpacking"
        print(f"[Win7Import] {action} {pack_path.name} -> {args.unpack_dir} ...")
        unpacked_count = safe_unpack_zip(pack_path, args.unpack_dir, merge=args.merge)
        print(f"[Win7Import] {action} complete: {unpacked_count} file(s).")
        source_root = args.unpack_dir
    elif pack_path.is_dir():
        source_root = pack_path
        print(f"[Win7Import] Using existing directory: {source_root}")
    else:
        raise SystemExit(f"[ERROR] Expected a .zip file or directory: {pack_path}")

    if not args.no_catalog:
        print(f"[Win7Import] Extracting icons, bitmaps, Aero sprites & cursor previews -> {args.ref_dir} ...")
        summary = extract_reference_catalog(
            source_root=source_root,
            ref_dir=args.ref_dir,
            all_sizes=args.all_sizes,
            all_bitmaps=args.all_bitmaps,
        )
        by_kind = summary.get("by_kind", {})
        print(
            f"[Win7Import] Catalog complete: {summary['total_items']} reference asset(s) "
            f"from {summary['parsed_binaries']} PE binary/binaries "
            f"({', '.join(f'{k}={v}' for k, v in by_kind.items())})."
        )
        print(f"[Win7Import] Visual gallery: {args.ref_dir / 'index.html'}")

    if args.apply_byoa:
        print(f"[Win7Import] Running win_asset_converter.py --source {source_root} -> local-assets/ ...")
        res = wac.convert_windows_assets(
            source_dir=source_root,
            windows_dir=Path("C:/Windows"),
            out_dir=wac.DEFAULT_OUT,
            include_icons=True,
            include_ui=True,
            include_cursors=True,
            cursor_scheme=args.cursor_scheme,
        )
        print(
            f"[Win7Import] BYOA updated: {res['extracted_icons']} icon groups "
            f"({res['written_icon_files']} PNGs), {res['extracted_ui_bitmaps']} UI/tray/orb bitmaps, "
            f"{res['converted_cursors']} cursors ({res['written_cursor_files']} XCursor files)."
        )
        if res["missing"]:
            print(f"[Win7Import] Note: {len(res['missing'])} optional mapping(s) missing.")


if __name__ == "__main__":
    main()
