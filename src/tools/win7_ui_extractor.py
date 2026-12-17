#!/usr/bin/env python3
"""
Aero7 Glass Suite — Comprehensive Local Windows 7 Original UI Asset Extractor (ADR-0005 L17)

Pure Python 3 stdlib (zero pip dependencies). Extracts authentic Windows 7 SP1 UI sprites
from user-local gitignored `extracted/win7-ultimate/` into gitignored `local-assets/`:
  - 125% DPI native 3-state Start Orb (`explorer.exe:BITMAP/6802`, 66x198 -> 3x 66x66)
  - Dynamic multi-state System Tray sprites (`SndVolSSO.dll`, `pnidui.dll`, `batmeter.dll`,
    `ActionCenter.dll`) + 3D Desktop Shortcut Arrow (`imageres.dll:163`)
  - Native app UI sprite packs:
      * `ui/snipping/`      (`SnippingTool.exe` 125% DPI toolbar strips `bmp_222/224/226`)
      * `ui/photoviewer/`   (`PhotoViewer.dll` curved silver wing caps & play-orb collar `PNG_4146..4178`)
      * `ui/shellstyle/`    (`shellstyle.dll` Command Bar & Details Pane bitmaps)
      * `ui/branding/`      (`basebrd.dll` `1121/1120` + `shellbrd.dll` `2050/2000` System Properties logo)
      * `ui/calc/`          (`calc.exe` LCD & button sprites)
      * `ui/gadgets/`       (`sidebar.exe` 125% hover-bar chrome `RCDATA_4010..4014` + optional `.Gadget` skins)
      * `ui/controlpanel/`  (`mmsys.cpl` speaker diagrams, `imageres.dll:78` UAC shield, `imageres.dll:81` info, `shell32.dll:160` Run)
  - All 13 stock Windows 7 sound schemes (`Windows/Media/*`)
"""

from __future__ import annotations

import argparse
import json
import os
import shutil
import stat
import sys
from pathlib import Path
from typing import Any

TOOLS_DIR = Path(__file__).resolve().parent
if str(TOOLS_DIR) not in sys.path:
    sys.path.insert(0, str(TOOLS_DIR))

from msstyles_compiler import crop_rgba, slice_vertical_strip  # noqa: E402
from win_asset_converter import (  # noqa: E402
    PEResourceReader,
    PNG_MAGIC,
    decode_png_to_rgba,
    encode_rgba_png,
    png_dimensions,
    resolve_binary,
)

REPO_ROOT = Path(__file__).resolve().parents[2]
DEFAULT_SOURCE = REPO_ROOT / "extracted" / "win7-ultimate"
DEFAULT_OUT = REPO_ROOT / "local-assets"


def _make_writable(path: Path) -> None:
    try:
        os.chmod(path, os.stat(path).st_mode | stat.S_IWRITE)
    except OSError:
        pass


def _write_bytes(path: Path, payload: bytes) -> bool:
    if not payload:
        return False
    path.parent.mkdir(parents=True, exist_ok=True)
    if path.exists():
        _make_writable(path)
    path.write_bytes(payload)
    _make_writable(path)
    return True


def _write_lf(path: Path, text: str) -> None:
    _write_bytes(path, text.replace("\r\n", "\n").encode("utf-8"))


def _slice_horizontal_strip(png_bytes: bytes, frame_count: int) -> list[tuple[int, int, bytes]]:
    dec = decode_png_to_rgba(png_bytes)
    if not dec or frame_count <= 0:
        return []
    w, h, rgba_rows = dec
    fw = w // frame_count
    if fw <= 0 or h <= 0:
        return []
    out: list[tuple[int, int, bytes]] = []
    for idx in range(frame_count):
        cw, ch, sub = crop_rgba(rgba_rows, w, h, idx * fw, 0, (idx + 1) * fw, h)
        if cw > 0 and ch > 0:
            out.append((cw, ch, encode_rgba_png(cw, ch, sub)))
    return out


def _pick_best_icon_png(pe: PEResourceReader, group_id: int, preferred_sizes: tuple[int, ...] = (32, 24, 20, 48, 16, 256)) -> bytes | None:
    pngs = pe.extract_group_pngs(group_id)
    if not pngs:
        return None
    for sz in preferred_sizes:
        if sz in pngs and pngs[sz].startswith(PNG_MAGIC):
            return pngs[sz]
    # Fallback to largest available size
    for sz in sorted(pngs.keys(), reverse=True):
        if pngs[sz].startswith(PNG_MAGIC):
            return pngs[sz]
    return None


def _search_dirs(source_dir: Path) -> list[Path]:
    return [
        source_dir / "Windows" / "System32",
        source_dir / "Windows",
        source_dir / "Windows" / "Resources" / "Themes" / "Aero" / "Shell" / "NormalColor",
        source_dir / "Windows" / "Branding" / "Basebrd",
        source_dir / "Windows" / "Branding" / "ShellBrd",
        source_dir / "Program Files" / "Windows Photo Viewer",
        source_dir / "Program Files" / "Windows Sidebar",
        source_dir,
    ]


def _bmp_png(pe: PEResourceReader, bmp_id: int) -> bytes | None:
    res = pe.extract_bitmap_png(bmp_id)
    if res is None:
        return None
    if isinstance(res, tuple) and len(res) == 3:
        return res[2]
    return res if isinstance(res, (bytes, bytearray)) else None


def extract_125_start_orb(source_dir: Path, out_dir: Path) -> int:
    """Extract crisp 125% DPI native Win7 Start Orb (`explorer.exe:BITMAP/6802`, 66x198 -> 3x 66x66)."""
    exp_bin = resolve_binary("explorer.exe", _search_dirs(source_dir))
    if exp_bin is None:
        return 0
    pe = PEResourceReader(exp_bin)
    count = 0
    for bmp_id in (6802, 6806, 6801):
        raw = _bmp_png(pe, bmp_id)
        if not raw:
            continue
        frames = slice_vertical_strip(raw, 3)
        if len(frames) == 3 and frames[0][0] >= 54:
            mapping = (
                ("start-orb-normal.png", "start_orb_normal.png", frames[0][2]),
                ("start-orb-hover.png", "start_orb_hover.png", frames[1][2]),
                ("start-orb-active.png", "start_orb_pressed.png", frames[2][2]),
            )
            for orb_name, atlas_name, png_b in mapping:
                _write_bytes(out_dir / "start-orb" / orb_name, png_b)
                _write_bytes(out_dir / "dwm" / orb_name, png_b)
                _write_bytes(out_dir / "atlas" / atlas_name, png_b)
                count += 1
            break
    return count


def extract_dynamic_tray_and_overlays(source_dir: Path, out_dir: Path) -> dict[str, int]:
    """Extract multi-state Volume, Network, Battery, Action Center tray sprites + shortcut arrow."""
    sdirs = _search_dirs(source_dir)
    tray_dir = out_dir / "tray"
    atlas_dir = out_dir / "atlas"
    stats = {"volume": 0, "network": 0, "battery": 0, "action_center": 0, "shortcut": 0}

    # 1. SndVolSSO.dll (120=muted, 121=0-wave, 122=1-wave, 123=2-wave, 124=3-wave, 125=err)
    snd_bin = resolve_binary("SndVolSSO.dll", sdirs)
    if snd_bin is not None:
        pe = PEResourceReader(snd_bin)
        for gid, fname, atlas_alias in (
            (120, "tray-vol-muted.png", "tray_volume_muted.png"),
            (121, "tray-vol-0.png", None),
            (122, "tray-vol-1.png", None),
            (123, "tray-vol-2.png", None),
            (124, "tray-vol-3.png", "tray_volume_high.png"),
            (125, "tray-vol-err.png", None),
        ):
            raw = _pick_best_icon_png(pe, gid, (24, 32, 20, 16))
            if raw:
                _write_bytes(tray_dir / fname, raw)
                if atlas_alias:
                    _write_bytes(atlas_dir / atlas_alias, raw)
                stats["volume"] += 1

    # 2. pnidui.dll (Wired, Offline, Warning, Wi-Fi 0..5 bars)
    net_bin = resolve_binary("pnidui.dll", sdirs)
    if net_bin is not None:
        pe = PEResourceReader(net_bin)
        for gid, fname, atlas_alias in (
            (3020, "tray-net-wired.png", "tray_network_wired.png"),
            (3021, "tray-net-wired-warn.png", None),
            (3022, "tray-net-offline.png", None),
            (3071, "tray-net-wifi-0.png", None),
            (3072, "tray-net-wifi-1.png", None),
            (3073, "tray-net-wifi-2.png", None),
            (3074, "tray-net-wifi-3.png", None),
            (3075, "tray-net-wifi-4.png", "tray_network_wifi.png"),
            (3076, "tray-net-wifi-warn.png", None),
            (3077, "tray-net-wifi-offline.png", None),
        ):
            raw = _pick_best_icon_png(pe, gid, (24, 32, 20, 16))
            if raw:
                _write_bytes(tray_dir / fname, raw)
                if atlas_alias:
                    _write_bytes(atlas_dir / atlas_alias, raw)
                stats["network"] += 1

    # 3. batmeter.dll (bmp_304: 860x20 = 43 exact 125% DPI 20x20 tray states; bmp_302: 1240x40 = 31 flyout states)
    bat_bin = resolve_binary("batmeter.dll", sdirs)
    if bat_bin is not None:
        pe = PEResourceReader(bat_bin)
        raw_tray = _bmp_png(pe, 304)
        if raw_tray:
            frames = _slice_horizontal_strip(raw_tray, 43)
            for idx, (_w, _h, fpng) in enumerate(frames):
                _write_bytes(tray_dir / f"tray-bat-{idx:02d}.png", fpng)
                stats["battery"] += 1
            if len(frames) > 10:
                _write_bytes(atlas_dir / "tray_battery.png", frames[10][2])
        raw_fly = _bmp_png(pe, 302)
        if raw_fly:
            fly_frames = _slice_horizontal_strip(raw_fly, 31)
            for idx, (_w, _h, fpng) in enumerate(fly_frames):
                _write_bytes(out_dir / "ui" / "flyouts" / f"battery-gauge-{idx:02d}.png", fpng)
                stats["battery"] += 1

    # 4. ActionCenter.dll (id_5..8 = Clean / Red-X / Yellow-Warn / Snooze)
    ac_bin = resolve_binary("ActionCenter.dll", sdirs)
    if ac_bin is not None:
        pe = PEResourceReader(ac_bin)
        for gid, fname, atlas_alias in (
            (5, "tray-ac-ok.png", "tray_action_center.png"),
            (6, "tray-ac-err.png", None),
            (7, "tray-ac-warn.png", None),
            (8, "tray-ac-snooze.png", None),
        ):
            raw = _pick_best_icon_png(pe, gid, (24, 32, 20, 16))
            if raw:
                _write_bytes(tray_dir / fname, raw)
                if atlas_alias:
                    _write_bytes(atlas_dir / atlas_alias, raw)
                stats["action_center"] += 1

    # 5. Desktop 3D Shortcut Overlay Arrow (imageres.dll:163, fallback shell32.dll:30)
    for dll_name, gid in (("imageres.dll", 163), ("shell32.dll", 30)):
        bin_p = resolve_binary(dll_name, sdirs)
        if bin_p is None:
            continue
        pe = PEResourceReader(bin_p)
        raw = _pick_best_icon_png(pe, gid, (32, 48, 24, 16, 256))
        if raw:
            _write_bytes(atlas_dir / "shortcut_arrow.png", raw)
            _write_bytes(tray_dir / "shortcut-arrow.png", raw)
            stats["shortcut"] = 1
            break

    return stats


def extract_app_ui_packs(source_dir: Path, out_dir: Path) -> dict[str, int]:
    """Extract original Win7 UI sprites for Snipping, PhotoViewer, Explorer, Branding, Calc, Gadgets & CPL."""
    sdirs = _search_dirs(source_dir)
    counts = {
        "snipping": 0,
        "photoviewer_extra": 0,
        "shellstyle": 0,
        "branding": 0,
        "calc": 0,
        "gadgets": 0,
        "controlpanel": 0,
    }

    # 1. SnippingTool.exe (125% DPI toolbar strips: bmp_222 90x30 [3], bmp_224 90x30 [3], bmp_226 210x30 [7])
    snip_bin = resolve_binary("SnippingTool.exe", sdirs)
    if snip_bin is not None:
        pe = PEResourceReader(snip_bin)
        snip_dir = out_dir / "ui" / "snipping"
        for bmp_id, n_frames, names in (
            (222, 3, ("snip-new.png", "snip-cancel.png", "snip-options.png")),
            (224, 3, ("snip-new-alt.png", "snip-cancel-alt.png", "snip-options-alt.png")),
            (226, 7, ("snip-new-ed.png", "snip-save.png", "snip-copy.png", "snip-email.png", "snip-pen.png", "snip-highlighter.png", "snip-eraser.png")),
        ):
            raw = _bmp_png(pe, bmp_id)
            if not raw:
                continue
            frames = _slice_horizontal_strip(raw, n_frames)
            for idx, fname in enumerate(names):
                if idx < len(frames):
                    _write_bytes(snip_dir / fname, frames[idx][2])
                    counts["snipping"] += 1

    # 2. PhotoViewer.dll curved silver capsule wings & center play-orb collar
    pv_bin = resolve_binary("PhotoViewer.dll", sdirs)
    if pv_bin is not None:
        pe = PEResourceReader(pv_bin)
        pv_dir = out_dir / "ui" / "photoviewer"
        for res_id, fname in (
            (4146, "pv-wing-left.png"),
            (4147, "pv-wing-right.png"),
            (4148, "pv-wing-mid.png"),
            (4149, "pv-wing-sep.png"),
            (4178, "pv-orb-collar.png"),
            (4179, "pv-bar-extra.png"),
        ):
            raw = pe.extract_named_resource("PNG", res_id) or pe.extract_named_resource("IMAGE", res_id)
            if raw and raw.startswith(PNG_MAGIC):
                _write_bytes(pv_dir / fname, raw)
                counts["photoviewer_extra"] += 1

    # 3. shellstyle.dll (Command Bar & Details Pane bitmaps)
    ss_bin = resolve_binary("shellstyle.dll", sdirs)
    if ss_bin is not None:
        pe = PEResourceReader(ss_bin)
        ss_dir = out_dir / "ui" / "shellstyle"
        for bmp_id in (10, 11, 12, 13, 14, 15, 16, 17, 18, 19, 20, 21, 25, 27, 29):
            raw = _bmp_png(pe, bmp_id)
            if raw:
                _write_bytes(ss_dir / f"shellstyle-bmp-{bmp_id}.png", raw)
                counts["shellstyle"] += 1

    # 4. basebrd.dll + shellbrd.dll (winver/Shutdown banner + System Properties logo)
    brand_dir = out_dir / "ui" / "branding"
    basebrd = resolve_binary("basebrd.dll", sdirs)
    if basebrd is not None:
        pe = PEResourceReader(basebrd)
        for bmp_id, fname in ((1121, "winver-banner.png"), (2121, "winver-banner-150.png"), (1120, "logon-brand-125.png")):
            raw = _bmp_png(pe, bmp_id)
            if raw:
                _write_bytes(brand_dir / fname, raw)
                counts["branding"] += 1
    shellbrd = resolve_binary("shellbrd.dll", sdirs)
    if shellbrd is not None:
        pe = PEResourceReader(shellbrd)
        for bmp_id, fname in (
            (2050, "system-win7-logo.png"),
            (2000, "system-brand-pane.png"),
            (1050, "system-win7-logo-100.png"),
        ):
            raw = _bmp_png(pe, bmp_id)
            if raw:
                _write_bytes(brand_dir / fname, raw)
                counts["branding"] += 1

    # 5. calc.exe (LCD & button sprites)
    calc_bin = resolve_binary("calc.exe", sdirs)
    if calc_bin is not None:
        pe = PEResourceReader(calc_bin)
        calc_dir = out_dir / "ui" / "calc"
        for img_id in (165, 170, 204, 208, 217, 218, 3000, 3015, 3045):
            raw = pe.extract_named_resource("IMAGE", img_id)
            if raw and raw.startswith(PNG_MAGIC):
                _write_bytes(calc_dir / f"calc-img-{img_id}.png", raw)
                counts["calc"] += 1

    # 6. sidebar.exe (125% DPI hover toolbar chrome RCDATA_4010..4014) + optional Gadgets/*.Gadget folders
    sb_bin = resolve_binary("sidebar.exe", sdirs)
    gad_dir = out_dir / "ui" / "gadgets"
    if sb_bin is not None:
        pe = PEResourceReader(sb_bin)
        for rc_id, stem, n_frames in (
            (4010, "gadget-close", 3),
            (4011, "gadget-size", 3),
            (4012, "gadget-drag", 1),
            (4013, "gadget-options", 3),
            (4014, "gadget-dock", 3),
        ):
            raw = pe.extract_named_resource(10, rc_id) or pe.extract_named_resource("RCDATA", rc_id)
            if not raw or not raw.startswith(PNG_MAGIC):
                continue
            if n_frames > 1:
                frames = slice_vertical_strip(raw, n_frames)
                for idx, st_name in enumerate(("normal", "hover", "pressed")):
                    if idx < len(frames):
                        _write_bytes(gad_dir / f"{stem}-{st_name}.png", frames[idx][2])
                        counts["gadgets"] += 1
            else:
                _write_bytes(gad_dir / f"{stem}.png", raw)
                counts["gadgets"] += 1
    # Auto-copy user-supplied .Gadget folders if present in extracted/win7-ultimate
    gadgets_src = source_dir / "Program Files" / "Windows Sidebar" / "Gadgets"
    if gadgets_src.is_dir():
        for img in sorted(gadgets_src.rglob("*")):
            if img.is_file() and img.suffix.lower() in (".png", ".jpg", ".bmp"):
                rel = img.relative_to(gadgets_src)
                dst = gad_dir / "skins" / rel
                dst.parent.mkdir(parents=True, exist_ok=True)
                shutil.copy2(img, dst)
                _make_writable(dst)
                counts["gadgets"] += 1

    # 7. Control Panel & Common badges (mmsys.cpl speaker diagrams, UAC shield, Info badge, Run icon)
    cpl_dir = out_dir / "ui" / "controlpanel"
    mmsys_bin = resolve_binary("mmsys.cpl", sdirs)
    if mmsys_bin is not None:
        pe = PEResourceReader(mmsys_bin)
        for img_id in (200, 201, 202, 205, 206, 207, 210, 224, 240, 241, 242, 243):
            raw = pe.extract_named_resource("PNG", img_id) or pe.extract_named_resource("IMAGE", img_id)
            if raw and raw.startswith(PNG_MAGIC):
                _write_bytes(cpl_dir / f"mmsys-{img_id}.png", raw)
                counts["controlpanel"] += 1
    imageres_bin = resolve_binary("imageres.dll", sdirs)
    if imageres_bin is not None:
        pe = PEResourceReader(imageres_bin)
        for gid, fname, sizes in (
            (78, "uac-shield.png", (16, 24, 32, 48)),
            (81, "info-badge.png", (24, 32, 48, 16)),
        ):
            raw = _pick_best_icon_png(pe, gid, sizes)
            if raw:
                _write_bytes(cpl_dir / fname, raw)
                counts["controlpanel"] += 1
    shell32_bin = resolve_binary("shell32.dll", sdirs)
    if shell32_bin is not None:
        pe = PEResourceReader(shell32_bin)
        raw = _pick_best_icon_png(pe, 160, (48, 32, 256))
        if raw:
            _write_bytes(cpl_dir / "run-icon.png", raw)
            counts["controlpanel"] += 1

    return counts


def extract_extra_sound_schemes(source_dir: Path, out_dir: Path) -> int:
    """Extract remaining Win7 stock sound schemes (Delta, Festival, Heritage, Quirky, Raga, Savanna, Sonata)."""
    media_root = source_dir / "Windows" / "Media"
    if not media_root.is_dir():
        return 0
    extra_schemes = ("Delta", "Festival", "Heritage", "Quirky", "Raga", "Savanna", "Sonata")
    event_map = {
        "Windows Default.wav": "bell.wav",
        "Windows Ding.wav": "dialog-information.wav",
        "Windows Critical Stop.wav": "dialog-error.wav",
        "Windows Exclamation.wav": "dialog-warning.wav",
        "Windows Error.wav": "dialog-error.wav",
        "Windows Balloon.wav": "message-new-instant.wav",
        "Windows Notify.wav": "message.wav",
        "Windows Hardware Insert.wav": "device-added.wav",
        "Windows Hardware Remove.wav": "device-removed.wav",
        "Windows Logon Sound.wav": "desktop-login.wav",
        "Windows Logoff Sound.wav": "desktop-logout.wav",
        "Windows Navigation Start.wav": "button-pressed.wav",
        "Windows Recycle.wav": "trash-empty.wav",
        "Windows User Account Control.wav": "dialog-question.wav",
        "Windows Battery Low.wav": "battery-low.wav",
        "Windows Battery Critical.wav": "battery-caution.wav",
    }
    copied = 0
    for name in extra_schemes:
        sdir = media_root / name
        if not sdir.is_dir():
            continue
        dst_scheme = out_dir / "sounds" / f"Aero7-Sounds-{name}"
        dst_stereo = dst_scheme / "stereo"
        dst_stereo.mkdir(parents=True, exist_ok=True)
        scheme_files = 0
        for src_wav, fdo_name in event_map.items():
            cand = sdir / src_wav
            if not cand.is_file():
                # Some schemes use "<Scheme> <Event>.wav" naming
                alt = sdir / src_wav.replace("Windows ", f"{name} ")
                cand = alt if alt.is_file() else cand
            if cand.is_file():
                target = dst_stereo / fdo_name
                if target.exists():
                    _make_writable(target)
                shutil.copy2(cand, target)
                _make_writable(target)
                scheme_files += 1
                copied += 1
        if scheme_files > 0:
            _write_lf(
                dst_scheme / "index.theme",
                f"[Sound Theme]\nName=Aero7-Sounds-{name}\nComment=Windows 7 {name} Sound Scheme (local gitignored)\nInherits=Aero7-Sounds\nDirectories=stereo\n\n[stereo]\nOutputProfile=stereo\n",
            )
    return copied


def extract_all_win7_ui(
    source_dir: Path = DEFAULT_SOURCE,
    out_dir: Path = DEFAULT_OUT,
) -> dict[str, Any]:
    if not source_dir.is_dir():
        return {"found": False}
    orbs = extract_125_start_orb(source_dir, out_dir)
    tray = extract_dynamic_tray_and_overlays(source_dir, out_dir)
    apps = extract_app_ui_packs(source_dir, out_dir)
    sounds = extract_extra_sound_schemes(source_dir, out_dir)
    summary = {
        "found": True,
        "start_orb_125": orbs,
        "tray": tray,
        "apps": apps,
        "extra_sound_wavs": sounds,
    }
    _write_lf(out_dir / "ui" / "win7_ui_manifest.json", json.dumps(summary, ensure_ascii=False, indent=2) + "\n")
    return summary


def main() -> int:
    ap = argparse.ArgumentParser(description="Extract full local Win7 original UI asset packs into gitignored local-assets/")
    ap.add_argument("--source", type=Path, default=DEFAULT_SOURCE)
    ap.add_argument("--out", type=Path, default=DEFAULT_OUT)
    args = ap.parse_args()
    res = extract_all_win7_ui(source_dir=args.source, out_dir=args.out)
    print(f"[Aero7-Win7UI] {json.dumps(res, ensure_ascii=False)}")
    return 0 if res.get("found") else 1


if __name__ == "__main__":
    raise SystemExit(main())
