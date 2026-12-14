#!/usr/bin/env python3
"""
Headless pure-Python unit tests for Aero7 backend & asset-conversion core functions.

Requires zero GTK display service and zero third-party packages; runs identically on
Windows developer hosts and Linux CI / AlmaLinux 10 targets.

Covers:
  1. src/tools/win_asset_converter.py: PNG/DIB/RT_BITMAP/BMP/XCursor/.cur/.ani codecs
     plus bilinear resize & Porter-Duff compositing.
  2. src/explorer/fs_backend.py: DriveEntry metrics, XDG special folder classification,
     MIME/extension icon mapping, size/mtime formatting, unique path & local file ops.
  3. src/taskmgr/sys_backend.py: /proc/stat, /proc/meminfo, /proc/<pid>/stat,
     /proc/diskstats, /proc/net/dev, .desktop localization parser, and byte/bit/uptime formatters.
"""

from __future__ import annotations

import datetime
import importlib.util
import struct
import sys
import tempfile
import types
import unittest
import zlib
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]


def _load_module(name: str, path: Path):
    spec = importlib.util.spec_from_file_location(name, path)
    assert spec and spec.loader
    mod = importlib.util.module_from_spec(spec)
    sys.modules[name] = mod
    spec.loader.exec_module(mod)
    return mod


def _load_fs_backend_headless():
    """Import src/explorer/fs_backend.py even when PyGObject (`gi`) is absent."""
    injected: dict[str, types.ModuleType | None] = {}
    need_stub = "gi.repository" not in sys.modules
    if need_stub:
        try:
            __import__("gi.repository")
            need_stub = False
        except Exception:
            need_stub = True

    if need_stub:
        gi_mod = types.ModuleType("gi")
        repo_mod = types.ModuleType("gi.repository")
        gio_mod = types.SimpleNamespace()
        glib_mod = types.SimpleNamespace(
            UserDirectory=types.SimpleNamespace(
                DIRECTORY_DESKTOP=0,
                DIRECTORY_DOCUMENTS=1,
                DIRECTORY_DOWNLOAD=2,
                DIRECTORY_MUSIC=3,
                DIRECTORY_PICTURES=4,
                DIRECTORY_VIDEOS=5,
                DIRECTORY_PUBLIC_SHARE=6,
                DIRECTORY_TEMPLATES=7,
            ),
            get_user_special_dir=lambda _kind: None,
        )
        repo_mod.Gio = gio_mod
        repo_mod.GLib = glib_mod
        gi_mod.repository = repo_mod
        for mod_name, mod_obj in (("gi", gi_mod), ("gi.repository", repo_mod)):
            injected[mod_name] = sys.modules.get(mod_name)
            sys.modules[mod_name] = mod_obj
    try:
        return _load_module("aero7_fs_backend_test", REPO_ROOT / "src" / "explorer" / "fs_backend.py")
    finally:
        for mod_name, prev in injected.items():
            if prev is None:
                sys.modules.pop(mod_name, None)
            else:
                sys.modules[mod_name] = prev


# ---------------------------------------------------------------------------
# Synthetic Win32 Binary Builders for win_asset_converter Tests
# ---------------------------------------------------------------------------

def _make_dib_ico_32bpp(
    w: int,
    h: int,
    bgra_top_down: list[tuple[int, int, int, int]],
    *,
    top_down: bool = False,
    and_bits: list[int] | None = None,
) -> bytes:
    """Build a synthetic 32bpp ICO/CUR DIB (BITMAPINFOHEADER with 2*h height + XOR + AND)."""
    bi_h = -2 * h if top_down else 2 * h
    hdr = struct.pack("<IiiHHIIiiII", 40, w, bi_h, 1, 32, 0, 0, 0, 0, 0, 0)
    xor_buf = bytearray()
    for dst_y in range(h):
        src_y = dst_y if top_down else (h - 1 - dst_y)
        for x in range(w):
            b, g, r, a = bgra_top_down[src_y * w + x]
            xor_buf.extend((b, g, r, a))
    and_stride = ((w + 31) // 32) * 4
    and_buf = bytearray(and_stride * h)
    if and_bits is not None:
        for dst_y in range(h):
            src_y = dst_y if top_down else (h - 1 - dst_y)
            for x in range(w):
                if and_bits[src_y * w + x]:
                    and_buf[dst_y * and_stride + (x // 8)] |= 1 << (7 - (x % 8))
    return hdr + bytes(xor_buf) + bytes(and_buf)


def _make_rt_bitmap_32bpp(
    w: int,
    h: int,
    bgra_top_down: list[tuple[int, int, int, int]],
    *,
    top_down: bool = False,
) -> bytes:
    """Build a synthetic 32bpp RT_BITMAP DIB (1*h height)."""
    bi_h = -h if top_down else h
    hdr = struct.pack("<IiiHHIIiiII", 40, w, bi_h, 1, 32, 0, 0, 0, 0, 0, 0)
    buf = bytearray()
    for dst_y in range(h):
        src_y = dst_y if top_down else (h - 1 - dst_y)
        for x in range(w):
            b, g, r, a = bgra_top_down[src_y * w + x]
            buf.extend((b, g, r, a))
    return hdr + bytes(buf)


def _make_cur_blob(entries: list[tuple[int, int, int, int, bytes]]) -> bytes:
    """Pack [(w, h, hx, hy, payload), ...] into a valid Windows .CUR binary."""
    count = len(entries)
    header = struct.pack("<HHH", 0, 2, count)
    offset = 6 + count * 16
    dir_bytes = bytearray()
    payloads = bytearray()
    for w, h, hx, hy, payload in entries:
        bw = 0 if w >= 256 else w
        bh = 0 if h >= 256 else h
        dir_bytes += struct.pack("<BBBBHHII", bw, bh, 0, 0, hx, hy, len(payload), offset)
        payloads += payload
        offset += len(payload)
    return header + bytes(dir_bytes) + bytes(payloads)


def _make_ani_blob(cur_frames: list[bytes], *, jif_rate: int = 3, rates: list[int] | None = None, seq: list[int] | None = None) -> bytes:
    """Build a valid Windows RIFF ACON (.ani) binary container."""
    def _chunk(tag: bytes, data: bytes) -> bytes:
        pad = b"\x00" if (len(data) & 1) else b""
        return tag + struct.pack("<I", len(data)) + data + pad

    n = len(cur_frames)
    anih_data = struct.pack("<9I", 36, n, len(seq) if seq else n, 0, 0, 0, 1, jif_rate, 1)
    body = bytearray(_chunk(b"anih", anih_data))
    if rates:
        body += _chunk(b"rate", struct.pack(f"<{len(rates)}I", *rates))
    if seq:
        body += _chunk(b"seq ", struct.pack(f"<{len(seq)}I", *seq))
    fram_inner = bytearray(b"fram")
    for fb in cur_frames:
        fram_inner += _chunk(b"icon", fb)
    body += _chunk(b"LIST", bytes(fram_inner))
    riff_payload = b"ACON" + bytes(body)
    return b"RIFF" + struct.pack("<I", len(riff_payload)) + riff_payload


def _encode_png_with_filter(w: int, h: int, rows: list[bytes], filter_type: int, color_type: int = 6) -> bytes:
    """Encode an 8-bit PNG using a specific scanline filter (0..4) to test decode_png_to_rgba."""
    bpp = 4 if color_type == 6 else 3
    stride = w * bpp

    def paeth(a: int, b: int, c: int) -> int:
        p = a + b - c
        pa, pb, pc = abs(p - a), abs(p - b), abs(p - c)
        if pa <= pb and pa <= pc:
            return a
        return b if pb <= pc else c

    raw = bytearray()
    prev = bytes(stride)
    for row in rows:
        raw.append(filter_type)
        for i in range(stride):
            a = row[i - bpp] if i >= bpp else 0
            b = prev[i]
            c = prev[i - bpp] if i >= bpp else 0
            if filter_type == 0:
                val = row[i]
            elif filter_type == 1:
                val = (row[i] - a) & 0xFF
            elif filter_type == 2:
                val = (row[i] - b) & 0xFF
            elif filter_type == 3:
                val = (row[i] - ((a + b) >> 1)) & 0xFF
            elif filter_type == 4:
                val = (row[i] - paeth(a, b, c)) & 0xFF
            else:
                raise ValueError(filter_type)
            raw.append(val)
        prev = row

    def chunk(tag: bytes, payload: bytes) -> bytes:
        crc = zlib.crc32(tag + payload) & 0xFFFFFFFF
        return struct.pack(">I", len(payload)) + tag + payload + struct.pack(">I", crc)

    ihdr = struct.pack(">IIBBBBB", w, h, 8, color_type, 0, 0, 0)
    return b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", ihdr) + chunk(b"IDAT", zlib.compress(bytes(raw))) + chunk(b"IEND", b"")


# ---------------------------------------------------------------------------
# 1. win_asset_converter.py Unit Tests
# ---------------------------------------------------------------------------

class TestWinAssetConverterCodecs(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.wac = _load_module("aero7_wac_test", REPO_ROOT / "src" / "tools" / "win_asset_converter.py")

    def test_png_encode_decode_roundtrip_and_dimensions(self) -> None:
        rows = [
            bytes([255, 0, 0, 255, 0, 255, 0, 128]),
            bytes([0, 0, 255, 64, 12, 34, 56, 0]),
        ]
        png = self.wac.encode_rgba_png(2, 2, rows)
        self.assertTrue(png.startswith(self.wac.PNG_MAGIC))
        self.assertEqual(self.wac.png_dimensions(png), (2, 2))

        decoded = self.wac.decode_png_to_rgba(png)
        self.assertIsNotNone(decoded)
        w, h, out_rows = decoded
        self.assertEqual((w, h), (2, 2))
        self.assertEqual(out_rows, rows)

        self.assertEqual(self.wac.png_dimensions(b"not a png"), (0, 0))
        self.assertIsNone(self.wac.decode_png_to_rgba(b"not a png"))

    def test_decode_png_all_five_filters_and_rgb24(self) -> None:
        rgba_rows = [
            bytes([10, 20, 30, 255, 40, 50, 60, 200, 70, 80, 90, 128]),
            bytes([15, 25, 35, 100, 45, 55, 65, 255, 250, 100, 5, 50]),
        ]
        for flt in range(5):
            png = _encode_png_with_filter(3, 2, rgba_rows, flt, color_type=6)
            dec = self.wac.decode_png_to_rgba(png)
            self.assertEqual(dec, (3, 2, rgba_rows), f"PNG filter={flt} decode mismatch")

        # 24-bit RGB PNG should expand alpha to 255
        rgb_rows = [bytes([10, 20, 30, 40, 50, 60])]
        png_rgb = _encode_png_with_filter(2, 1, rgb_rows, filter_type=4, color_type=2)
        dec_rgb = self.wac.decode_png_to_rgba(png_rgb)
        self.assertEqual(dec_rgb, (2, 1, [bytes([10, 20, 30, 255, 40, 50, 60, 255])]))

    def test_decode_dib_32bpp_bottom_up_and_top_down(self) -> None:
        # Pixel layout (top-down): row0 = Red(a=255), Green(a=128); row1 = Blue(a=64), Clear(a=0)
        bgra = [
            (0, 0, 255, 255), (0, 255, 0, 128),
            (255, 0, 0, 64), (0, 0, 0, 0),
        ]
        expected_rows = [
            bytes([255, 0, 0, 255, 0, 255, 0, 128]),
            bytes([0, 0, 255, 64, 0, 0, 0, 0]),
        ]
        for top_down in (False, True):
            dib = _make_dib_ico_32bpp(2, 2, bgra, top_down=top_down)
            dec = self.wac.decode_dib_to_rgba(dib)
            self.assertEqual(dec, (2, 2, expected_rows), f"top_down={top_down} mismatch")

    def test_decode_dib_32bpp_zero_alpha_uses_and_mask(self) -> None:
        bgra = [(10, 20, 30, 0), (40, 50, 60, 0)]
        # Pixel 0 opaque (AND=0), pixel 1 transparent (AND=1)
        dib = _make_dib_ico_32bpp(2, 1, bgra, and_bits=[0, 1])
        w, h, rows = self.wac.decode_dib_to_rgba(dib)
        self.assertEqual((w, h), (2, 1))
        self.assertEqual(rows, [bytes([30, 20, 10, 255, 60, 50, 40, 0])])

    def test_decode_dib_24bpp_8bpp_and_4bpp_with_and_mask(self) -> None:
        # 24bpp BGR (2x1): pixel0=(R=10,G=20,B=30) opaque, pixel1=(R=40,G=50,B=60) masked out
        hdr24 = struct.pack("<IiiHHIIiiII", 40, 2, 2, 1, 24, 0, 0, 0, 0, 0, 0)
        xor24 = bytes([30, 20, 10, 60, 50, 40, 0, 0])  # stride=8
        and24 = bytes([0b01000000, 0, 0, 0])  # pixel1 transparent
        self.assertEqual(
            self.wac.decode_dib_to_rgba(hdr24 + xor24 + and24),
            (2, 1, [bytes([10, 20, 30, 255, 40, 50, 60, 0])]),
        )

        # 8bpp paletted (2x1, clr_used=2)
        hdr8 = struct.pack("<IiiHHIIiiII", 40, 2, 2, 1, 8, 0, 0, 0, 0, 2, 0)
        pal8 = struct.pack("<BBBBBBBB", 5, 10, 15, 0, 20, 25, 30, 0)  # BGRA palette entries
        xor8 = bytes([0, 1, 0, 0])
        and8 = bytes([0, 0, 0, 0])
        self.assertEqual(
            self.wac.decode_dib_to_rgba(hdr8 + pal8 + xor8 + and8),
            (2, 1, [bytes([15, 10, 5, 255, 30, 25, 20, 255])]),
        )

        # 4bpp paletted (2x1, clr_used=2): high nibble=1, low nibble=0
        hdr4 = struct.pack("<IiiHHIIiiII", 40, 2, 2, 1, 4, 0, 0, 0, 0, 2, 0)
        xor4 = bytes([0x10, 0, 0, 0])
        self.assertEqual(
            self.wac.decode_dib_to_rgba(hdr4 + pal8 + xor4 + and8),
            (2, 1, [bytes([30, 25, 20, 255, 15, 10, 5, 255])]),
        )

        # Invalid/truncated DIB returns None
        self.assertIsNone(self.wac.decode_dib_to_rgba(b"short"))

    def test_decode_dib_1bpp_xor_invert_adds_white_halo(self) -> None:
        # 3x3 monochrome cursor with single center XOR-invert pixel (XOR=1, AND=1)
        hdr = struct.pack("<IiiHHIIiiII", 40, 3, 6, 1, 1, 0, 0, 0, 0, 2, 0)
        palette = struct.pack("<BBBBBBBB", 0, 0, 0, 0, 255, 255, 255, 0)
        # Stride for 3px @ 1bpp = 4 bytes; bottom-up rows 2, 1, 0
        xor_rows = bytes([0, 0, 0, 0]) + bytes([0b01000000, 0, 0, 0]) + bytes([0, 0, 0, 0])
        and_rows = bytes([0b11100000, 0, 0, 0]) * 3  # all transparent except XOR-invert center
        dib = hdr + palette + xor_rows + and_rows
        w, h, rows = self.wac.decode_dib_to_rgba(dib)
        self.assertEqual((w, h), (3, 3))
        # Center (1,1) is opaque black; neighbors become opaque white halo
        self.assertEqual(rows[1][4:8], bytes([0, 0, 0, 255]))
        self.assertEqual(rows[0][0:4], bytes([255, 255, 255, 255]))
        self.assertEqual(rows[2][8:12], bytes([255, 255, 255, 255]))

    def test_decode_rt_bitmap_unpremultiplies_bgra_and_bmp_file(self) -> None:
        # Premultiplied BGRA: straight RGB=(200, 100, 0) at a=128 -> premul=(100, 50, 0)
        dib_premul = _make_rt_bitmap_32bpp(2, 1, [(0, 50, 100, 128), (255, 255, 255, 255)])
        res = self.wac.decode_rt_bitmap_to_png(dib_premul)
        self.assertIsNotNone(res)
        w, h, png = res
        self.assertEqual((w, h), (2, 1))
        _, _, rows = self.wac.decode_png_to_rgba(png)
        r0, g0, b0, a0 = rows[0][0:4]
        self.assertEqual(a0, 128)
        self.assertAlmostEqual(r0, 200, delta=1)
        self.assertAlmostEqual(g0, 100, delta=1)
        self.assertEqual(b0, 0)

        # Standalone .bmp file (14-byte BITMAPFILEHEADER + RT_BITMAP DIB)
        with tempfile.TemporaryDirectory() as td:
            bmp_path = Path(td) / "sample.bmp"
            file_hdr = struct.pack("<2sIHHI", b"BM", 14 + len(dib_premul), 0, 0, 54)
            bmp_path.write_bytes(file_hdr + dib_premul)
            dec_bmp = self.wac.decode_bmp_file_to_rgba(bmp_path)
            self.assertIsNotNone(dec_bmp)
            self.assertEqual(dec_bmp[:2], (2, 1))
            self.assertEqual(dec_bmp[2][0][4:8], bytes([255, 255, 255, 255]))

    def test_payload_to_png_passthrough_and_dib(self) -> None:
        rows = [bytes([1, 2, 3, 255])]
        png_in = self.wac.encode_rgba_png(1, 1, rows)
        self.assertEqual(self.wac.payload_to_png(png_in), (1, 1, png_in))

        dib = _make_dib_ico_32bpp(1, 1, [(3, 2, 1, 255)])
        out = self.wac.payload_to_png(dib)
        self.assertIsNotNone(out)
        self.assertEqual(out[:2], (1, 1))
        self.assertEqual(self.wac.decode_png_to_rgba(out[2]), (1, 1, rows))

    def test_resize_bilinear_and_composite_rgba_over(self) -> None:
        src = [
            bytes([0, 0, 0, 255, 200, 0, 0, 255]),
            bytes([0, 200, 0, 255, 200, 200, 0, 255]),
        ]
        self.assertEqual(self.wac.resize_rgba_bilinear(2, 2, src, 2, 2), src)
        down = self.wac.resize_rgba_bilinear(2, 2, src, 1, 1)
        self.assertEqual(len(down), 1)
        self.assertEqual(list(down[0]), [100, 100, 0, 255])

        # Porter-Duff source-over: 50% red over opaque blue
        dst = [bytes([0, 0, 255, 255, 0, 0, 255, 255])]
        over = [bytes([255, 0, 0, 128])]
        comp = self.wac.composite_rgba_over(2, 1, dst, 1, 1, over, offset_x=1, offset_y=0)
        # Pixel 0 untouched; pixel 1 blended (~128, 0, ~127, 255)
        self.assertEqual(comp[0][0:4], bytes([0, 0, 255, 255]))
        self.assertAlmostEqual(comp[0][4], 128, delta=1)
        self.assertEqual(comp[0][5], 0)
        self.assertAlmostEqual(comp[0][6], 127, delta=1)
        self.assertEqual(comp[0][7], 255)

    def test_xcursor_argb_premul_and_cur_ani_conversion(self) -> None:
        # Premultiplied ARGB32 math
        argb = self.wac._rgba_rows_to_xcur_argb(
            3, 1, [bytes([255, 0, 0, 0, 10, 20, 30, 255, 255, 0, 128, 128])]
        )
        self.assertEqual(argb[0], 0)
        self.assertEqual(argb[1], (255 << 24) | (10 << 16) | (20 << 8) | 30)
        self.assertEqual(argb[2], (128 << 24) | (128 << 16) | (0 << 8) | 64)

        # Build a multi-size .cur (32x32 PNG + 48x48 32bpp DIB)
        png32 = self.wac.encode_rgba_png(32, 32, [bytes([255, 255, 255, 255] * 32)] * 32)
        dib48 = _make_dib_ico_32bpp(48, 48, [(255, 128, 0, 255)] * (48 * 48))
        cur_bytes = _make_cur_blob([(32, 32, 4, 5, png32), (48, 48, 6, 7, dib48)])

        with tempfile.TemporaryDirectory() as td:
            cur_path = Path(td) / "aero_arrow.cur"
            xcur_path = Path(td) / "left_ptr"
            cur_path.write_bytes(cur_bytes)
            written_sizes = self.wac.convert_cur_to_xcursor(cur_path, xcur_path)
            # M17.1 standard/large/XL multi-size ladder includes 24, 32, 48, 64px
            self.assertEqual(written_sizes, [24, 32, 48, 64])

            raw = xcur_path.read_bytes()
            magic, hdr_sz, version, ntoc = struct.unpack_from("<4sIII", raw, 0)
            self.assertEqual((magic, hdr_sz, version, ntoc), (b"Xcur", 16, 0x00010000, 4))
            # Verify 32px TOC entry & image chunk header (32x32, hotspot 4,5)
            toc_entries = [struct.unpack_from("<III", raw, 16 + i * 12) for i in range(ntoc)]
            entry_32 = next((e for e in toc_entries if e[1] == 32), None)
            self.assertIsNotNone(entry_32)
            assert entry_32 is not None
            ctype, nominal, off = entry_32
            self.assertEqual((ctype, nominal), (0xFFFD0002, 32))
            ch_hdr, ch_type, ch_sub, ch_ver, cw, ch, hx, hy, delay = struct.unpack_from("<9I", raw, off)
            self.assertEqual((ch_hdr, ch_type, ch_sub, ch_ver, cw, ch, hx, hy, delay), (36, 0xFFFD0002, 32, 1, 32, 32, 4, 5, 0))

            # Build an animated .ani (2 distinct frames, seq=[0, 1, 0], rates=[3, 6, 3] jiffies)
            f0 = _make_cur_blob([(32, 32, 16, 16, png32)])
            png32_b = self.wac.encode_rgba_png(32, 32, [bytes([0, 180, 255, 255] * 32)] * 32)
            f1 = _make_cur_blob([(32, 32, 16, 16, png32_b)])
            ani_path = Path(td) / "aero_busy.ani"
            ani_out = Path(td) / "watch"
            ani_path.write_bytes(_make_ani_blob([f0, f1], jif_rate=4, rates=[3, 6, 3], seq=[0, 1, 0]))

            summary = self.wac.convert_ani_to_xcursor(ani_path, ani_out)
            # M17.1 multi-size ladder synthesizes 24px & 64px companions around 32px
            self.assertIn((32, 3), summary)
            ani_raw = ani_out.read_bytes()
            _, _, _, ani_ntoc = struct.unpack_from("<4sIII", ani_raw, 0)
            self.assertEqual(ani_ntoc, sum(cnt for _sz, cnt in summary))
            delays = []
            for idx in range(ani_ntoc):
                _, nominal_sz, chunk_off = struct.unpack_from("<III", ani_raw, 16 + idx * 12)
                if nominal_sz == 32:
                    delays.append(struct.unpack_from("<I", ani_raw, chunk_off + 32)[0])
            self.assertEqual(delays, [50, 100, 50])

    def test_normalize_cursor_scheme_name(self) -> None:
        self.assertEqual(self.wac.normalize_cursor_scheme_name("  windows aero  "), "Windows Aero")
        self.assertEqual(self.wac.normalize_cursor_scheme_name("default-large"), "Windows Aero L")
        self.assertEqual(self.wac.normalize_cursor_scheme_name("XL"), "Windows Aero XL)")
        self.assertEqual(self.wac.normalize_cursor_scheme_name("Windows 默认(大)"), "Windows Aero L")
        self.assertEqual(self.wac.normalize_cursor_scheme_name("  Custom Scheme  "), "Custom Scheme")

    def test_v13_logon_brand_ids_theme_wallpapers_and_sound_schemes(self) -> None:
        """M9.1 / M9.6: verify basebrd.dll #1120 mapping, 7 theme wallpapers (incl. MCT-CN), and 6 Media sound schemes."""
        # 1. Frozen logon brand resource ID priority (#1120 -> #120 -> #2120)
        self.assertEqual(self.wac.WINDOWS_LOGON_BRAND_IDS, (1120, 120, 2120))

        # 2. Frozen 7 theme wallpaper map includes MCT-CN China
        theme_map = dict(self.wac.WINDOWS_THEME_WALLPAPER_MAP)
        self.assertEqual(
            tuple(theme_map.keys()),
            ("windows7", "architecture", "characters", "landscapes", "nature", "scenes", "china"),
        )
        self.assertTrue(
            any("Globalization/MCT/MCT-CN/Wallpaper" in rel for rel in theme_map["china"]),
            f"china theme must map to MCT-CN Wallpaper, got {theme_map['china']}",
        )

        # 3. Frozen 6 additional sound schemes map cleanly to Win7 Media subdirs
        self.assertEqual(
            [(name, sub) for name, sub, _c in self.wac.WINDOWS_THEME_SOUND_SCHEMES],
            [
                ("Aero7-Sounds-Cityscape", "Cityscape"),
                ("Aero7-Sounds-Characters", "Characters"),
                ("Aero7-Sounds-Landscape", "Landscape"),
                ("Aero7-Sounds-Garden", "Garden"),
                ("Aero7-Sounds-Afternoon", "Afternoon"),
                ("Aero7-Sounds-Calligraphy", "Calligraphy"),
            ],
        )

        # 4. Synthetic functional test for extract_logon_brand_png (#1120 primary + #120 fallback)
        png_1120 = self.wac.encode_rgba_png(438, 63, [bytes([255, 255, 255, 180] * 438)] * 63)
        png_120 = self.wac.encode_rgba_png(350, 50, [bytes([255, 255, 255, 200] * 350)] * 50)

        class _StubReader:
            def __init__(self, table: dict[int, tuple[int, int, bytes]]):
                self._table = table
                self.queried: list[int] = []

            def extract_bitmap_png(self, bmp_id: int):
                self.queried.append(bmp_id)
                return self._table.get(bmp_id)

        with tempfile.TemporaryDirectory(prefix="aero7_wac_v13_") as td:
            root = Path(td)
            out_brand = root / "out" / "wallpapers" / "aero7-logon-brand.png"
            r_primary = _StubReader({1120: (438, 63, png_1120), 120: (350, 50, png_120)})
            self.assertTrue(self.wac.extract_logon_brand_png(r_primary, out_brand))
            self.assertEqual(r_primary.queried, [1120])
            self.assertEqual(self.wac.png_dimensions(out_brand.read_bytes()), (438, 63))

            out_fb = root / "out" / "wallpapers" / "aero7-logon-brand-fb.png"
            r_fallback = _StubReader({120: (350, 50, png_120)})
            self.assertTrue(self.wac.extract_logon_brand_png(r_fallback, out_fb))
            self.assertEqual(r_fallback.queried, [1120, 120])
            self.assertEqual(self.wac.png_dimensions(out_fb.read_bytes()), (350, 50))

            # 5. Synthetic functional test for extract_theme_wallpapers (all 7 dirs incl. MCT-CN + BMP->PNG)
            win_src = root / "win7_src"
            for theme_id, rel_cands in self.wac.WINDOWS_THEME_WALLPAPER_MAP:
                src_dir = win_src / rel_cands[0]
                src_dir.mkdir(parents=True, exist_ok=True)
                (src_dir / f"{theme_id}_1.jpg").write_bytes(b"\xff\xd8\xff\xe0MOCK-JPG")
                if theme_id == "china":
                    # Also verify BMP wallpaper converts cleanly to PNG
                    dib = _make_rt_bitmap_32bpp(2, 1, [(10, 20, 30, 255), (40, 50, 60, 255)])
                    fhdr = struct.pack("<2sIHHI", b"BM", 14 + len(dib), 0, 0, 54)
                    (src_dir / "cn_extra.bmp").write_bytes(fhdr + dib)

            wp_out = root / "out" / "wallpapers"
            wp_counts = self.wac.extract_theme_wallpapers(win_src, wp_out)
            self.assertEqual(set(wp_counts.keys()), set(theme_map.keys()))
            self.assertEqual(wp_counts["china"], 2)
            self.assertTrue((wp_out / "themes" / "china" / "china_1.jpg").is_file())
            self.assertTrue((wp_out / "themes" / "china" / "cn_extra.png").is_file())
            self.assertEqual(self.wac.png_dimensions((wp_out / "themes" / "china" / "cn_extra.png").read_bytes()), (2, 1))

            # 6. Synthetic functional test for extract_theme_sound_schemes (all 6 Media/<Scheme> dirs)
            media_root = win_src / "Windows" / "Media"
            sample_wav = b"RIFF\x24\x00\x00\x00WAVEfmt " + b"\x00" * 32
            for scheme_name, subdir_name, _comment in self.wac.WINDOWS_THEME_SOUND_SCHEMES:
                sdir = media_root / subdir_name
                sdir.mkdir(parents=True, exist_ok=True)
                for fname in (
                    "Windows Ding.wav",
                    "Windows Logon Sound.wav",
                    "Windows Notify.wav",
                    "Windows Hardware Fail.wav",
                ):
                    (sdir / fname).write_bytes(sample_wav)

            snd_out = root / "out" / "sounds"
            snd_counts = self.wac.extract_theme_sound_schemes(media_root, snd_out)
            self.assertEqual(len(snd_counts), 6)
            for scheme_name, _subdir_name, _comment in self.wac.WINDOWS_THEME_SOUND_SCHEMES:
                self.assertIn(scheme_name, snd_counts)
                self.assertGreaterEqual(snd_counts[scheme_name], 6)
                idx = snd_out / scheme_name / "index.theme"
                self.assertTrue(idx.is_file())
                idx_raw = idx.read_bytes()
                self.assertNotIn(b"\r\n", idx_raw)
                idx_txt = idx_raw.decode("utf-8")
                self.assertIn(f"Name={scheme_name}", idx_txt)
                self.assertIn("Inherits=Aero7-Sounds,freedesktop", idx_txt)
                self.assertTrue((snd_out / scheme_name / "stereo" / "bell.wav").is_file())
                self.assertTrue((snd_out / scheme_name / "stereo" / "desktop-login.wav").is_file())
                self.assertTrue((snd_out / scheme_name / "stereo" / "device-error.wav").is_file())

    def test_win7_collector_includes_mct_cn_china_theme(self) -> None:
        """M9.1: collect_win7_assets.ps1 must collect MCT-CN CN.theme and Wallpaper/*.jpg for the China Aero theme."""
        ps1 = (REPO_ROOT / "src" / "tools" / "win7_collector" / "collect_win7_assets.ps1").read_text(encoding="utf-8")
        self.assertIn(r"Globalization\MCT\MCT-CN\Theme\CN.theme", ps1)
        self.assertIn(r"Globalization\MCT\MCT-CN\Wallpaper", ps1)


# ---------------------------------------------------------------------------
# 2. src/explorer/fs_backend.py Pure Unit Tests
# ---------------------------------------------------------------------------

class TestExplorerFsBackendPure(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.fs = _load_fs_backend_headless()

    def test_drive_entry_used_fraction_and_clamping(self) -> None:
        d_zero = self.fs.DriveEntry("Empty", "/", "file:///", "drive-harddisk", 0, 0, 0, False)
        self.assertEqual(d_zero.used_fraction, 0.0)

        d_half = self.fs.DriveEntry("Sys", "/", "file:///", "drive-harddisk-system", 1000, 500, 500, False)
        self.assertAlmostEqual(d_half.used_fraction, 0.5)

        d_over = self.fs.DriveEntry("Over", "/", "file:///", "drive-harddisk", 100, 0, 150, False)
        self.assertEqual(d_over.used_fraction, 1.0)

        d_neg = self.fs.DriveEntry("Neg", "/", "file:///", "drive-harddisk", 100, 100, -10, False)
        self.assertEqual(d_neg.used_fraction, 0.0)

    def test_special_folder_icon_and_classify_file_icon(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            home = Path(td)
            xdg = {
                "home": home,
                "desktop": home / "Desktop",
                "documents": home / "Documents",
                "downloads": home / "Downloads",
                "music": home / "Music",
                "pictures": home / "Pictures",
                "videos": home / "Videos",
                "public": home / "Public",
                "templates": home / "Templates",
            }
            for p in xdg.values():
                p.mkdir(exist_ok=True)
            other = home / "Projects"
            other.mkdir()

            self.assertEqual(self.fs.special_folder_icon(home, xdg), "user-home")
            self.assertEqual(self.fs.special_folder_icon(xdg["desktop"], xdg), "user-desktop")
            self.assertEqual(self.fs.special_folder_icon(xdg["downloads"], xdg), "folder-download")
            self.assertEqual(self.fs.special_folder_icon(other, xdg), "folder")

            # Folders
            self.assertEqual(
                self.fs.classify_file_icon("Documents", True, xdg["documents"], xdg),
                ("folder-documents", "type.folder"),
            )
            self.assertEqual(
                self.fs.classify_file_icon("VirtualDir", True, None, xdg),
                ("folder", "type.folder"),
            )

            # File types by extension and content-type
            cases = [
                ("backup.tar.gz", "", ("application-x-archive", "type.archive")),
                ("pkg.rpm", "", ("application-x-archive", "type.archive")),
                ("manual.pdf", "", ("application-pdf", "type.document")),
                ("scan", "application/pdf", ("application-pdf", "type.document")),
                ("photo.WEBP", "", ("image-x-generic", "type.image")),
                ("song.flac", "", ("audio-x-generic", "type.audio")),
                ("movie.mkv", "", ("video-x-generic", "type.video")),
                ("build.py", "", ("text-x-script", "type.script")),
                ("run_bin", "application/x-executable", ("text-x-script", "type.script")),
                ("notes.md", "", ("text-x-generic", "type.document")),
                ("blob.unknownbin", "", ("text-x-generic", "type.file")),
            ]
            for name, ctype, expected in cases:
                self.assertEqual(
                    self.fs.classify_file_icon(name, False, None, xdg, ctype),
                    expected,
                    f"classify_file_icon mismatch for {name} ({ctype})",
                )

    def test_format_size_and_format_mtime(self) -> None:
        self.assertEqual(self.fs.format_size(-1), "")
        self.assertEqual(self.fs.format_size(0), "0 B")
        self.assertEqual(self.fs.format_size(1023), "1023 B")
        self.assertEqual(self.fs.format_size(1024), "1.0 KB")
        self.assertEqual(self.fs.format_size(150 * 1024), "150 KB")
        self.assertEqual(self.fs.format_size(2 * 1024 * 1024), "2.0 MB")
        self.assertEqual(self.fs.format_size(5 * 1024 ** 3), "5.0 GB")

        self.assertEqual(self.fs.format_mtime(0), "")
        self.assertEqual(self.fs.format_mtime(-10), "")
        ts = datetime.datetime(2026, 12, 12, 9, 5).timestamp()
        self.assertEqual(self.fs.format_mtime(ts), "2026/12/12 09:05")

    def test_unique_dest_create_and_list_subdirectories(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            f1 = self.fs.create_text_file(str(root), "report.txt")
            f2 = self.fs.create_text_file(str(root), "report.txt")
            f3 = self.fs.create_text_file(str(root), "   ")
            self.assertEqual(f1.name, "report.txt")
            self.assertEqual(f2.name, "report (2).txt")
            self.assertEqual(f3.name, "New Text Document.txt")

            d1 = self.fs.create_folder(str(root), "zeta")
            d2 = self.fs.create_folder(str(root), "zeta")
            d3 = self.fs.create_folder(str(root), "Alpha")
            d4 = self.fs.create_folder(str(root), "")
            (root / ".hidden_dir").mkdir()
            self.assertEqual(d1.name, "zeta")
            self.assertEqual(d2.name, "zeta (2)")
            self.assertEqual(d3.name, "Alpha")
            self.assertEqual(d4.name, "New folder")

            subs = self.fs.list_subdirectories(str(root))
            names = [n for n, _uri in subs]
            self.assertEqual(names, ["Alpha", "New folder", "zeta", "zeta (2)"])
            self.assertEqual(len(self.fs.list_subdirectories(str(root), limit=2)), 2)


# ---------------------------------------------------------------------------
# 3. src/taskmgr/sys_backend.py Pure Unit Tests
# ---------------------------------------------------------------------------

class TestTaskMgrSysBackendPure(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.sb = _load_module("aero7_sys_backend_test", REPO_ROOT / "src" / "taskmgr" / "sys_backend.py")

    def test_parse_proc_stat(self) -> None:
        sample = (
            "cpu  100 10 40 800 20 5 15 10 0 0\n"
            "cpu0 60 5 20 400 10 2 8 5 0 0\n"
            "cpu1 40 5 20 400 10 3 7 5 0 0\n"
            "intr 12345 0 0\n"
            "ctxt 99999\n"
            "cpu_short 1 2\n"
        )
        parsed = self.sb.parse_proc_stat(sample)
        self.assertEqual(set(parsed.keys()), {"cpu", "cpu0", "cpu1"})
        # cpu: total=100+10+40+800+20+5+15+10=1000, busy=1000-800-20=180, kernel=40+5+15=60
        self.assertEqual(parsed["cpu"], (1000, 180, 60))
        self.assertEqual(parsed["cpu0"], (510, 100, 30))
        self.assertEqual(parsed["cpu1"], (490, 80, 30))

    def test_parse_proc_meminfo(self) -> None:
        sample = (
            "MemTotal:       16384000 kB\n"
            "MemFree:         2048000 kB\n"
            "MemAvailable:   10240000 kB\n"
            "HugePages_Total:       4\n"
            "CustomPool:           16 MB\n"
            "MalformedLine\n"
            "BadVal:          notanint kB\n"
        )
        parsed = self.sb.parse_proc_meminfo(sample)
        self.assertEqual(parsed["MemTotal"], 16384000 * 1024)
        self.assertEqual(parsed["MemAvailable"], 10240000 * 1024)
        self.assertEqual(parsed["HugePages_Total"], 4)
        self.assertEqual(parsed["CustomPool"], 16 * 1024 * 1024)
        self.assertNotIn("BadVal", parsed)

    def test_parse_proc_pid_stat_handles_spaces_and_nested_parens(self) -> None:
        # Fields after ')': state(0) ppid(1) ... utime(11) stime(12) ... nice(16) num_threads(17) ... starttime(19)
        rest = ["S", "1001", "1001", "1001", "0", "-1", "4194304", "0", "0", "0", "0",
                "321", "45", "0", "0", "20", "-5", "12", "0", "987654", "100000"]
        line = "4321 (Web Content (1)) " + " ".join(rest)
        parsed = self.sb.parse_proc_pid_stat(line)
        self.assertEqual(parsed, ("Web Content (1)", "S", 1001, 321, 45, -5, 12, 987654))

        self.assertIsNone(self.sb.parse_proc_pid_stat("no parens here"))
        self.assertIsNone(self.sb.parse_proc_pid_stat("123 (short) S 1 2"))

    def test_parse_proc_diskstats(self) -> None:
        sample = (
            " 259       0 nvme0n1 100 10 2000 50 300 30 6000 120 0 80 170 0 0 0 0\n"
            "   8       0 sda 10 0 200 5 20 0 400 10 0 12 15\n"
            "short line\n"
        )
        parsed = self.sb.parse_proc_diskstats(sample)
        self.assertEqual(parsed["nvme0n1"], (100, 2000, 50, 300, 6000, 120, 80))
        self.assertEqual(parsed["sda"], (10, 200, 5, 20, 400, 10, 12))

    def test_parse_proc_net_dev(self) -> None:
        sample = (
            "Inter-|   Receive                                                |  Transmit\n"
            " face |bytes    packets errs drop fifo frame compressed multicast|bytes    packets errs drop fifo colls carrier compressed\n"
            "    lo: 102400    100    0    0    0     0          0         0   204800    100    0    0    0     0       0          0\n"
            "  eth0: 9876543  5000    0    0    0     0          0         0  1234567   3000    0    0    0     0       0          0\n"
        )
        parsed = self.sb.parse_proc_net_dev(sample)
        self.assertEqual(parsed["lo"], (102400, 204800))
        self.assertEqual(parsed["eth0"], (9876543, 1234567))

    def test_parse_desktop_file_localization_and_section_scope(self) -> None:
        desktop = """
# Comment line
[Desktop Entry]
Type=Application
Name=Windows Task Manager
Name[zh_CN]=Windows 任务管理器
Name[ja]=Windows タスク マネージャー
Comment=Monitor processes
Comment[zh_CN]=监控进程
Exec=/usr/bin/aero7-taskmgr

[Desktop Action NewWindow]
Name=Should Not Override Entry Name
"""
        zh = self.sb.parse_desktop_file(desktop, lang="zh-CN")
        self.assertEqual(zh["Name"], "Windows 任务管理器")
        self.assertEqual(zh["Comment"], "监控进程")
        self.assertEqual(zh["Exec"], "/usr/bin/aero7-taskmgr")

        ja = self.sb.parse_desktop_file(desktop, lang="ja-JP")
        self.assertEqual(ja["Name"], "Windows タスク マネージャー")
        self.assertEqual(ja["Comment"], "Monitor processes")

        en = self.sb.parse_desktop_file(desktop, lang="en")
        self.assertEqual(en["Name"], "Windows Task Manager")

    def test_metric_formatters(self) -> None:
        self.assertEqual(self.sb.format_bytes(-50), "0 B")
        self.assertEqual(self.sb.format_bytes(512), "512 B")
        self.assertEqual(self.sb.format_bytes(2048), "2.0 KB")
        self.assertEqual(self.sb.format_bytes(3 * 1024 ** 2, precision=2), "3.00 MB")
        self.assertEqual(self.sb.format_mb(1536 * 1024), "1.5 MB")
        self.assertEqual(self.sb.format_gb(2 * 1024 ** 3), "2.0 GB")

        self.assertEqual(self.sb.format_bps_rate(500), "500 B/s")
        self.assertEqual(self.sb.format_bps_rate(2048), "2.0 KB/s")
        self.assertEqual(self.sb.format_bps_rate(5 * 1024 ** 2), "5.0 MB/s")
        self.assertEqual(self.sb.format_bps_rate(2 * 1024 ** 3), "2.00 GB/s")

        self.assertEqual(self.sb.format_net_bits(500), "500 bps")
        self.assertEqual(self.sb.format_net_bits(2500), "2.5 Kbps")
        self.assertEqual(self.sb.format_net_bits(12_500_000), "12.5 Mbps")
        self.assertEqual(self.sb.format_net_bits(2_500_000_000), "2.50 Gbps")

        self.assertEqual(self.sb.format_uptime(-5), "0:00:00:00")
        self.assertEqual(self.sb.format_uptime(0), "0:00:00:00")
        self.assertEqual(self.sb.format_uptime(93784), "1:02:03:04")


if __name__ == "__main__":
    unittest.main()
