#!/usr/bin/env python3
"""
Aero7 Glass - Lossless Windows Icon & Cursor Converter (Pure Python, Cross-Platform)

Extracts and converts native Windows PE icon libraries (imageres.dll / imageres.dll.mun,
shell32.dll / shell32.dll.mun, ddores.dll, explorer.exe, notepad.exe, cmd.exe, taskmgr.exe,
calc.exe, or loose .ico files) and Windows Aero cursors (.cur / animated .ani) into
standard Linux Freedesktop multi-size PNG icon themes + binary XCursor themes inside the
gitignored `local-assets/` directory.

Works seamlessly with BOTH:
  - Windows 10 / 11 (automatically resolves C:\\Windows\\SystemResources\\*.dll.mun)
  - Windows 7 Ultimate (pass --source <dir_with_win7_dlls_and_cursors>)

Zero external dependencies (Python 3 stdlib only). Never commits proprietary assets to Git.
"""

from __future__ import annotations

import argparse
import json
import os
import re
import shutil
import stat
import struct
import subprocess
import sys
import tempfile
import zlib
from collections import deque
from pathlib import Path
from typing import Any

REPO_ROOT = Path(__file__).resolve().parents[2]
MANIFEST_PATH = REPO_ROOT / "src" / "assets" / "icon-manifest.json"
DEFAULT_OUT = REPO_ROOT / "local-assets"

PNG_MAGIC = b"\x89PNG\r\n\x1a\n"
RT_BITMAP = 2
RT_ICON = 3
RT_GROUP_ICON = 14

TARGET_ICON_SIZES = (256, 64, 48, 32, 24, 16)


# ---------------------------------------------------------------------------
# 1. PURE-PYTHON LOSSLESS PNG ENCODER & WIN32 DIB/ICO/CUR DECODER
# ---------------------------------------------------------------------------

def _png_chunk(tag: bytes, payload: bytes) -> bytes:
    crc = zlib.crc32(tag + payload) & 0xFFFFFFFF
    return struct.pack(">I", len(payload)) + tag + payload + struct.pack(">I", crc)


def encode_rgba_png(width: int, height: int, rgba_rows: list[bytes]) -> bytes:
    """Encode raw top-down RGBA scanlines (each width*4 bytes) into a lossless PNG."""
    raw = b"".join(b"\x00" + row for row in rgba_rows)
    ihdr = struct.pack(">IIBBBBB", width, height, 8, 6, 0, 0, 0)
    return (
        PNG_MAGIC
        + _png_chunk(b"IHDR", ihdr)
        + _png_chunk(b"IDAT", zlib.compress(raw, level=9))
        + _png_chunk(b"IEND", b"")
    )


def png_dimensions(data: bytes) -> tuple[int, int]:
    if len(data) >= 24 and data[:8] == PNG_MAGIC:
        w, h = struct.unpack(">II", data[16:24])
        return w, h
    return 0, 0


def _bitmask_shift_bits(mask: int) -> tuple[int, int]:
    if mask == 0:
        return 0, 0
    lsb = mask & -mask
    shift = lsb.bit_length() - 1
    bits = (mask >> shift).bit_length()
    return shift, bits


def _extract_bitfield_channel(val: int, mask: int, shift: int, bits: int) -> int:
    if mask == 0 or bits <= 0:
        return 0
    raw = (val & mask) >> shift
    if bits == 8:
        return raw & 0xFF
    max_v = (1 << bits) - 1
    return (raw * 255 + (max_v >> 1)) // max_v


def _parse_dib_bitfields(
    dib: bytes,
    bi_size: int,
    bpp: int,
    compression: int,
) -> tuple[int, int, int, int, int, bool] | None:
    """
    Parse optional BI_BITFIELDS masks for 16/32bpp DIBs.
    Returns (extra_mask_bytes, r_mask, g_mask, b_mask, a_mask, use_bitfields) or None if invalid/truncated.
    """
    if bi_size > len(dib):
        return None
    if compression == 3:  # BI_BITFIELDS
        if bpp not in (16, 32):
            return None
        if bi_size == 40:
            if len(dib) < 52:
                return None
            r_mask, g_mask, b_mask = struct.unpack_from("<III", dib, 40)
            a_mask = 0
            extra_bytes = 12
        elif bi_size >= 52:
            r_mask, g_mask, b_mask = struct.unpack_from("<III", dib, 40)
            a_mask = struct.unpack_from("<I", dib, 52)[0] if bi_size >= 56 else 0
            extra_bytes = 0
        else:
            return None
        is_std_32 = (
            bpp == 32
            and r_mask == 0x00FF0000
            and g_mask == 0x0000FF00
            and b_mask == 0x000000FF
            and a_mask in (0, 0xFF000000)
        )
        return extra_bytes, r_mask, g_mask, b_mask, a_mask, (not is_std_32)
    if bpp == 16:
        # Standard 16bpp BI_RGB uses X1R5G5B5
        return 0, 0x7C00, 0x03E0, 0x001F, 0, True
    return 0, 0x00FF0000, 0x0000FF00, 0x000000FF, 0xFF000000, False


def decode_dib_to_rgba(dib: bytes) -> tuple[int, int, list[bytes]] | None:
    """Decode a Windows ICO/CUR DIB (BITMAPINFOHEADER + XOR + AND mask) to top-down RGBA rows."""
    if len(dib) < 40:
        return None
    bi_size, bi_w, bi_h_raw, _planes, bpp, compression = struct.unpack_from("<IiiHHI", dib, 0)
    if bi_size < 40 or compression not in (0, 3) or bi_w <= 0:
        return None
    if bpp not in (1, 4, 8, 16, 24, 32):
        return None
    # In ICO/CUR DIBs, biHeight is 2x the actual image height (XOR + AND masks)
    top_down = bi_h_raw < 0
    bi_h = abs(bi_h_raw) // 2 if abs(bi_h_raw) >= 2 else abs(bi_h_raw)
    if bi_h <= 0 or bi_w > 512 or bi_h > 512:
        return None

    bf = _parse_dib_bitfields(dib, bi_size, bpp, compression)
    if bf is None:
        return None
    extra_mask_bytes, r_mask, g_mask, b_mask, a_mask, use_bitfields = bf
    r_sh, r_bits = _bitmask_shift_bits(r_mask)
    g_sh, g_bits = _bitmask_shift_bits(g_mask)
    b_sh, b_bits = _bitmask_shift_bits(b_mask)
    a_sh, a_bits = _bitmask_shift_bits(a_mask)
    unused_top_alpha = (
        bpp == 32
        and a_mask == 0
        and ((r_mask | g_mask | b_mask) & 0xFF000000) == 0
    )

    clr_used = struct.unpack_from("<I", dib, 32)[0]
    palette_count = 0
    if bpp <= 8:
        max_colors = 1 << bpp
        if clr_used > max_colors:
            return None
        palette_count = clr_used if clr_used > 0 else max_colors
    palette_off = bi_size + extra_mask_bytes
    pixel_off = palette_off + palette_count * 4
    if palette_off > len(dib) or pixel_off > len(dib):
        return None

    palette: list[tuple[int, int, int]] = []
    for i in range(palette_count):
        b, g, r, _ = struct.unpack_from("<BBBB", dib, palette_off + i * 4)
        palette.append((r, g, b))

    xor_stride = ((bi_w * bpp + 31) // 32) * 4
    and_stride = ((bi_w + 31) // 32) * 4
    and_off = pixel_off + xor_stride * bi_h
    has_and = (and_off + and_stride * bi_h) <= len(dib)

    # First pass: check if 32-bit image actually uses non-zero alpha channel
    has_alpha_channel = False
    if bpp == 32 and pixel_off + xor_stride * bi_h <= len(dib):
        for y in range(bi_h):
            row_start = pixel_off + y * xor_stride
            for x in range(bi_w):
                off = row_start + x * 4
                if not use_bitfields:
                    al = dib[off + 3]
                elif a_mask != 0:
                    px = struct.unpack_from("<I", dib, off)[0]
                    al = _extract_bitfield_channel(px, a_mask, a_sh, a_bits)
                elif unused_top_alpha:
                    al = dib[off + 3]
                else:
                    al = 0
                if al != 0:
                    has_alpha_channel = True
                    break
            if has_alpha_channel:
                break

    rows: list[bytes] = []
    inverted_pixels: list[tuple[int, int]] = []
    opaque_normal_count = 0
    for dst_y in range(bi_h):
        src_y = dst_y if top_down else (bi_h - 1 - dst_y)
        row_start = pixel_off + src_y * xor_stride
        and_start = and_off + src_y * and_stride
        out = bytearray(bi_w * 4)

        for x in range(bi_w):
            a = 255
            idx = 0
            if bpp == 32:
                off = row_start + x * 4
                if off + 4 <= len(dib):
                    if not use_bitfields:
                        b, g, r, al = dib[off], dib[off + 1], dib[off + 2], dib[off + 3]
                    else:
                        px = struct.unpack_from("<I", dib, off)[0]
                        r = _extract_bitfield_channel(px, r_mask, r_sh, r_bits)
                        g = _extract_bitfield_channel(px, g_mask, g_sh, g_bits)
                        b = _extract_bitfield_channel(px, b_mask, b_sh, b_bits)
                        if a_mask != 0:
                            al = _extract_bitfield_channel(px, a_mask, a_sh, a_bits)
                        elif unused_top_alpha:
                            al = dib[off + 3]
                        else:
                            al = 255
                    a = al if has_alpha_channel else 255
                else:
                    r = g = b = a = 0
            elif bpp == 24:
                off = row_start + x * 3
                if off + 3 <= len(dib):
                    b, g, r = dib[off], dib[off + 1], dib[off + 2]
                else:
                    r = g = b = 0
            elif bpp == 16:
                off = row_start + x * 2
                if off + 2 <= len(dib):
                    px = struct.unpack_from("<H", dib, off)[0]
                    r = _extract_bitfield_channel(px, r_mask, r_sh, r_bits)
                    g = _extract_bitfield_channel(px, g_mask, g_sh, g_bits)
                    b = _extract_bitfield_channel(px, b_mask, b_sh, b_bits)
                    if a_mask != 0:
                        a = _extract_bitfield_channel(px, a_mask, a_sh, a_bits)
                else:
                    r = g = b = 0
            elif bpp == 8:
                off = row_start + x
                idx = dib[off] if off < len(dib) else 0
                r, g, b = palette[idx] if idx < len(palette) else (0, 0, 0)
            elif bpp == 4:
                off = row_start + (x // 2)
                byte = dib[off] if off < len(dib) else 0
                idx = (byte >> 4) if (x % 2 == 0) else (byte & 0x0F)
                r, g, b = palette[idx] if idx < len(palette) else (0, 0, 0)
            elif bpp == 1:
                off = row_start + (x // 8)
                byte = dib[off] if off < len(dib) else 0
                idx = (byte >> (7 - (x % 8))) & 1
                r, g, b = palette[idx] if idx < len(palette) else (0, 0, 0)
            else:
                return None

            if has_and and not has_alpha_channel:
                and_byte = dib[and_start + (x // 8)]
                and_bit = (and_byte >> (7 - (x % 8))) & 1
                if and_bit:
                    if bpp == 1 and idx == 1:
                        # Windows monochrome XOR-invert pixel (AND=1, XOR=1): render visible black in RGBA XCursor
                        r, g, b, a = 0, 0, 0, 255
                        inverted_pixels.append((x, dst_y))
                    else:
                        a = 0
                else:
                    opaque_normal_count += 1

            o = x * 4
            out[o] = r
            out[o + 1] = g
            out[o + 2] = b
            out[o + 3] = a
        rows.append(bytes(out))

    # If a 1bpp cursor uses ONLY XOR-invert pixels (like Windows beam_m.cur / cross_m.cur),
    # add a crisp 1px white halo around transparent neighbors so it remains readable on dark backgrounds.
    if inverted_pixels and opaque_normal_count == 0:
        mut = [bytearray(r) for r in rows]
        inv_set = set(inverted_pixels)
        for ix, iy in inverted_pixels:
            for dy in (-1, 0, 1):
                for dx in (-1, 0, 1):
                    if dx == 0 and dy == 0:
                        continue
                    nx, ny = ix + dx, iy + dy
                    if 0 <= nx < bi_w and 0 <= ny < bi_h and (nx, ny) not in inv_set:
                        o = nx * 4
                        if mut[ny][o + 3] == 0:
                            mut[ny][o] = 255
                            mut[ny][o + 1] = 255
                            mut[ny][o + 2] = 255
                            mut[ny][o + 3] = 255
        rows = [bytes(r) for r in mut]

    return bi_w, bi_h, rows


def payload_to_png(payload: bytes) -> tuple[int, int, bytes] | None:
    """Convert raw RT_ICON / ICO frame bytes (PNG or DIB) into (width, height, png_bytes)."""
    if payload[:8] == PNG_MAGIC:
        w, h = png_dimensions(payload)
        if w > 0 and h > 0:
            return w, h, payload
        return None
    decoded = decode_dib_to_rgba(payload)
    if not decoded:
        return None
    w, h, rows = decoded
    return w, h, encode_rgba_png(w, h, rows)


def decode_rt_bitmap_to_png(
    dib: bytes,
    *,
    unpremultiply: bool | None = None,
    clean_zero_alpha: bool = False,
) -> tuple[int, int, bytes] | None:
    """Decode a Windows RT_BITMAP DIB (1x biHeight, 16/24/32bpp BGRA/BGR/BI_BITFIELDS) into lossless RGBA PNG."""
    if len(dib) < 40:
        return None
    bi_size, bi_w, bi_h_raw, _planes, bpp, compression = struct.unpack_from("<IiiHHI", dib, 0)
    if bi_size < 40 or compression not in (0, 3) or bi_w <= 0 or bi_h_raw == 0:
        return None
    top_down = bi_h_raw < 0
    bi_h = abs(bi_h_raw)
    if bi_w > 2048 or bi_h > 2048:
        return None
    if bpp not in (16, 24, 32):
        return None

    bf = _parse_dib_bitfields(dib, bi_size, bpp, compression)
    if bf is None:
        return None
    extra_mask_bytes, r_mask, g_mask, b_mask, a_mask, use_bitfields = bf
    r_sh, r_bits = _bitmask_shift_bits(r_mask)
    g_sh, g_bits = _bitmask_shift_bits(g_mask)
    b_sh, b_bits = _bitmask_shift_bits(b_mask)
    a_sh, a_bits = _bitmask_shift_bits(a_mask)
    unused_top_alpha = (
        bpp == 32
        and a_mask == 0
        and ((r_mask | g_mask | b_mask) & 0xFF000000) == 0
    )

    stride = ((bi_w * bpp + 31) // 32) * 4
    pixel_off = bi_size + extra_mask_bytes
    if pixel_off + stride * bi_h > len(dib):
        return None

    has_alpha = False
    is_premultiplied = False
    if bpp == 32:
        semi_count = 0
        exceeds = 0
        for y in range(bi_h):
            rs = pixel_off + y * stride
            for x in range(bi_w):
                off = rs + x * 4
                if not use_bitfields:
                    b, g, r, a = dib[off], dib[off + 1], dib[off + 2], dib[off + 3]
                else:
                    px = struct.unpack_from("<I", dib, off)[0]
                    r = _extract_bitfield_channel(px, r_mask, r_sh, r_bits)
                    g = _extract_bitfield_channel(px, g_mask, g_sh, g_bits)
                    b = _extract_bitfield_channel(px, b_mask, b_sh, b_bits)
                    if a_mask != 0:
                        a = _extract_bitfield_channel(px, a_mask, a_sh, a_bits)
                    elif unused_top_alpha:
                        a = dib[off + 3]
                    else:
                        a = 0
                if a != 0:
                    has_alpha = True
                if 0 < a < 255:
                    semi_count += 1
                    if r > a or g > a or b > a:
                        exceeds += 1
        # Win32 AlphaBlend / DWM RT_BITMAPs (explorer.exe Start Orb, avatar frame, etc.) store premultiplied BGRA;
        # callers decoding straight-alpha libraries (e.g. authui.dll) can pass unpremultiply=False explicitly.
        if unpremultiply is None:
            is_premultiplied = semi_count > 0 and exceeds == 0
        else:
            is_premultiplied = bool(unpremultiply)

    rows: list[bytes] = []
    for dst_y in range(bi_h):
        src_y = dst_y if top_down else (bi_h - 1 - dst_y)
        row_start = pixel_off + src_y * stride
        out = bytearray(bi_w * 4)
        if bpp == 32:
            for x in range(bi_w):
                off = row_start + x * 4
                if not use_bitfields:
                    b, g, r, a = dib[off], dib[off + 1], dib[off + 2], dib[off + 3]
                else:
                    px = struct.unpack_from("<I", dib, off)[0]
                    r = _extract_bitfield_channel(px, r_mask, r_sh, r_bits)
                    g = _extract_bitfield_channel(px, g_mask, g_sh, g_bits)
                    b = _extract_bitfield_channel(px, b_mask, b_sh, b_bits)
                    if a_mask != 0:
                        a = _extract_bitfield_channel(px, a_mask, a_sh, a_bits)
                    elif unused_top_alpha:
                        a = dib[off + 3]
                    else:
                        a = 255
                if not has_alpha:
                    a = 255
                elif is_premultiplied:
                    if a == 0:
                        r = g = b = 0
                    elif a < 255:
                        half = a >> 1
                        r = min(255, (r * 255 + half) // a)
                        g = min(255, (g * 255 + half) // a)
                        b = min(255, (b * 255 + half) // a)
                elif clean_zero_alpha and a == 0:
                    r = g = b = 0
                o = x * 4
                out[o] = r
                out[o + 1] = g
                out[o + 2] = b
                out[o + 3] = a
        elif bpp == 16:
            for x in range(bi_w):
                off = row_start + x * 2
                px = struct.unpack_from("<H", dib, off)[0]
                r = _extract_bitfield_channel(px, r_mask, r_sh, r_bits)
                g = _extract_bitfield_channel(px, g_mask, g_sh, g_bits)
                b = _extract_bitfield_channel(px, b_mask, b_sh, b_bits)
                a = _extract_bitfield_channel(px, a_mask, a_sh, a_bits) if a_mask != 0 else 255
                o = x * 4
                out[o] = r
                out[o + 1] = g
                out[o + 2] = b
                out[o + 3] = a
        else:
            for x in range(bi_w):
                off = row_start + x * 3
                b, g, r = dib[off], dib[off + 1], dib[off + 2]
                o = x * 4
                out[o] = r
                out[o + 1] = g
                out[o + 2] = b
                out[o + 3] = 255
        rows.append(bytes(out))

    return bi_w, bi_h, encode_rgba_png(bi_w, bi_h, rows)


def decode_bmp_file_to_rgba(bmp_path: Path) -> tuple[int, int, list[bytes]] | None:
    """Decode a standalone 24/32bpp Windows .bmp file into (w, h, top-down RGBA rows)."""
    raw = bmp_path.read_bytes()
    if len(raw) < 54 or raw[:2] != b"BM":
        return None
    dec = decode_rt_bitmap_to_png(raw[14:])
    if not dec:
        return None
    return decode_png_to_rgba(dec[2])


def resize_rgba_bilinear(
    src_w: int, src_h: int, src_rows: list[bytes], dst_w: int, dst_h: int
) -> list[bytes]:
    """Pure-Python bilinear resizer for straight RGBA rows."""
    if src_w == dst_w and src_h == dst_h:
        return src_rows
    out_rows: list[bytes] = []
    sx_scale = src_w / float(dst_w)
    sy_scale = src_h / float(dst_h)
    for dy in range(dst_h):
        fy = (dy + 0.5) * sy_scale - 0.5
        y0 = max(0, min(src_h - 1, int(fy)))
        y1 = min(src_h - 1, y0 + 1)
        wy = max(0.0, min(1.0, fy - y0))
        r0 = src_rows[y0]
        r1 = src_rows[y1]
        out = bytearray(dst_w * 4)
        for dx in range(dst_w):
            fx = (dx + 0.5) * sx_scale - 0.5
            x0 = max(0, min(src_w - 1, int(fx)))
            x1 = min(src_w - 1, x0 + 1)
            wx = max(0.0, min(1.0, fx - x0))
            w00 = (1.0 - wx) * (1.0 - wy)
            w10 = wx * (1.0 - wy)
            w01 = (1.0 - wx) * wy
            w11 = wx * wy
            o00, o10, o01, o11 = x0 * 4, x1 * 4, x0 * 4, x1 * 4
            do = dx * 4
            for ch in range(4):
                val = (
                    r0[o00 + ch] * w00
                    + r0[o10 + ch] * w10
                    + r1[o01 + ch] * w01
                    + r1[o11 + ch] * w11
                )
                out[do + ch] = max(0, min(255, int(round(val))))
        out_rows.append(bytes(out))
    return out_rows


def composite_rgba_over(
    dst_w: int,
    dst_h: int,
    dst_rows: list[bytes],
    src_w: int,
    src_h: int,
    src_rows: list[bytes],
    offset_x: int = 0,
    offset_y: int = 0,
) -> list[bytes]:
    """Porter-Duff source-over composite of straight RGBA src onto dst."""
    mut = [bytearray(r) for r in dst_rows]
    for sy in range(src_h):
        dy = sy + offset_y
        if dy < 0 or dy >= dst_h:
            continue
        srow = src_rows[sy]
        drow = mut[dy]
        for sx in range(src_w):
            dx = sx + offset_x
            if dx < 0 or dx >= dst_w:
                continue
            so = sx * 4
            sa = srow[so + 3] / 255.0
            if sa <= 0.0:
                continue
            do = dx * 4
            if sa >= 1.0:
                drow[do : do + 4] = srow[so : so + 4]
                continue
            da = drow[do + 3] / 255.0
            out_a = sa + da * (1.0 - sa)
            if out_a <= 0.0:
                continue
            for ch in range(3):
                val = (srow[so + ch] * sa + drow[do + ch] * da * (1.0 - sa)) / out_a
                drow[do + ch] = max(0, min(255, int(round(val))))
            drow[do + 3] = max(0, min(255, int(round(out_a * 255.0))))
    return [bytes(r) for r in mut]


def unmatte_white_background_rgba(
    w: int,
    h: int,
    rows: list[bytes],
    sat_threshold: int = 22,
) -> list[bytes]:
    """
    Convert an opaque white-background branding bitmap (e.g. Win7 basebrd.dll #2121/#121)
    into clean RGBA transparency while preserving glossy white highlights inside colored logo panes.

    Flood-fills from near-white image borders through low-saturation pixels (background,
    anti-aliased text, and drop shadows), then un-mattes only those exterior/neutral pixels
    against pure white (255, 255, 255) so the result blends seamlessly over both #FFFFFF
    and classic Win7 #F0F0F0 dialog backgrounds.
    """
    if w <= 0 or h <= 0 or len(rows) < h:
        return rows

    visited = [[False] * w for _ in range(h)]
    q: deque[tuple[int, int]] = deque()

    def _try_seed(x: int, y: int) -> None:
        if visited[y][x]:
            return
        off = x * 4
        r, g, b = rows[y][off], rows[y][off + 1], rows[y][off + 2]
        if min(r, g, b) >= 240 and (max(r, g, b) - min(r, g, b)) <= 16:
            visited[y][x] = True
            q.append((x, y))

    for x in range(w):
        _try_seed(x, 0)
        _try_seed(x, h - 1)
    for y in range(h):
        _try_seed(0, y)
        _try_seed(w - 1, y)

    while q:
        cx, cy = q.popleft()
        for nx, ny in ((cx - 1, cy), (cx + 1, cy), (cx, cy - 1), (cx, cy + 1)):
            if 0 <= nx < w and 0 <= ny < h and not visited[ny][nx]:
                off = nx * 4
                r, g, b = rows[ny][off], rows[ny][off + 1], rows[ny][off + 2]
                if max(r, g, b) - min(r, g, b) <= sat_threshold:
                    visited[ny][nx] = True
                    q.append((nx, ny))

    out_rows: list[bytes] = []
    for y in range(h):
        src = rows[y]
        out = bytearray(src)
        vis_row = visited[y]
        for x in range(w):
            if not vis_row[x]:
                continue
            off = x * 4
            r, g, b = src[off], src[off + 1], src[off + 2]
            a = 255 - min(r, g, b)
            if a <= 0:
                out[off : off + 4] = b"\x00\x00\x00\x00"
            else:
                inv = 255 - a
                nr = max(0, min(255, int(round((r - inv) * 255.0 / a))))
                ng = max(0, min(255, int(round((g - inv) * 255.0 / a))))
                nb = max(0, min(255, int(round((b - inv) * 255.0 / a))))
                out[off] = nr
                out[off + 1] = ng
                out[off + 2] = nb
                out[off + 3] = a
        out_rows.append(bytes(out))
    return out_rows


def convert_jpeg_bytes_to_png(jpeg_bytes: bytes, out_png: Path) -> bool:
    """Convert raw JPEG bytes into a lossless PNG file using available platform codec (no pip deps required)."""
    out_png.parent.mkdir(parents=True, exist_ok=True)
    # 1. Try Pillow if installed
    try:
        from io import BytesIO
        from PIL import Image  # type: ignore[import-not-found]
        with Image.open(BytesIO(jpeg_bytes)) as im:
            im.convert("RGB").save(out_png, format="PNG")
        return out_png.is_file() and out_png.stat().st_size > 0
    except Exception:
        pass

    tmp_jpg: Path | None = None
    try:
        with tempfile.NamedTemporaryFile(suffix=".jpg", delete=False) as tf:
            tf.write(jpeg_bytes)
            tmp_jpg = Path(tf.name)

        # 2. Windows built-in .NET System.Drawing (fast, lossless, zero deps)
        if os.name == "nt":
            ps_cmd = (
                "Add-Type -AssemblyName System.Drawing; "
                f"$im=[System.Drawing.Image]::FromFile('{str(tmp_jpg).replace(chr(39), chr(39)*2)}'); "
                f"$im.Save('{str(out_png).replace(chr(39), chr(39)*2)}',[System.Drawing.Imaging.ImageFormat]::Png); "
                "$im.Dispose()"
            )
            r = subprocess.run(
                ["powershell", "-NoProfile", "-Command", ps_cmd],
                capture_output=True,
                timeout=30,
            )
            if r.returncode == 0 and out_png.is_file() and out_png.stat().st_size > 0:
                return True

        # 3. Linux/macOS CLI tools (ffmpeg / magick / convert)
        for cmd in (
            ["ffmpeg", "-y", "-loglevel", "error", "-i", str(tmp_jpg), str(out_png)],
            ["magick", str(tmp_jpg), str(out_png)],
            ["convert", str(tmp_jpg), str(out_png)],
        ):
            if shutil.which(cmd[0]):
                r = subprocess.run(cmd, capture_output=True, timeout=30)
                if r.returncode == 0 and out_png.is_file() and out_png.stat().st_size > 0:
                    return True
    except Exception:
        return False
    finally:
        if tmp_jpg and tmp_jpg.exists():
            try:
                tmp_jpg.unlink()
            except OSError:
                pass
    return False


def decode_png_to_rgba(png_bytes: bytes) -> tuple[int, int, list[bytes]] | None:
    """Minimal pure-Python decoder for standard 8-bit RGBA/RGB PNG frames (used for PNG-encoded CUR/ANI)."""
    if png_bytes[:8] != PNG_MAGIC:
        return None
    max_raw_bytes = 128 * 1024 * 1024
    pos = 8
    w = h = bit_depth = color_type = 0
    idat = bytearray()
    while pos + 8 <= len(png_bytes):
        length = struct.unpack_from(">I", png_bytes, pos)[0]
        if pos + 12 + length > len(png_bytes):
            return None
        ctype = png_bytes[pos + 4 : pos + 8]
        chunk = png_bytes[pos + 8 : pos + 8 + length]
        pos += 12 + length
        if ctype == b"IHDR":
            if length != 13:
                return None
            w, h, bit_depth, color_type, _comp, _flt, interlace = struct.unpack(">IIBBBBB", chunk)
            if bit_depth != 8 or color_type not in (2, 6) or interlace != 0:
                return None
        elif ctype == b"IDAT":
            if len(idat) + length > max_raw_bytes:
                return None
            idat.extend(chunk)
        elif ctype == b"IEND":
            break
    if w <= 0 or h <= 0 or not idat:
        return None
    bpp = 4 if color_type == 6 else 3
    stride = w * bpp
    expected_raw = h * (stride + 1)
    if expected_raw > max_raw_bytes:
        return None
    try:
        decomp = zlib.decompressobj()
        raw = decomp.decompress(bytes(idat), max_raw_bytes + 1)
        if decomp.unconsumed_tail or len(raw) > max_raw_bytes:
            return None
        if not decomp.eof:
            raw += decomp.flush()
            if len(raw) > max_raw_bytes:
                return None
    except zlib.error:
        return None
    if len(raw) < expected_raw:
        return None

    def paeth(a: int, b: int, c: int) -> int:
        p = a + b - c
        pa, pb, pc = abs(p - a), abs(p - b), abs(p - c)
        if pa <= pb and pa <= pc:
            return a
        return b if pb <= pc else c

    recon_prev = bytearray(stride)
    rgba_rows: list[bytes] = []
    off = 0
    for _y in range(h):
        flt = raw[off]
        off += 1
        if flt not in (0, 1, 2, 3, 4):
            return None
        cur = bytearray(raw[off : off + stride])
        off += stride
        for i in range(stride):
            a = cur[i - bpp] if i >= bpp else 0
            b = recon_prev[i]
            c = recon_prev[i - bpp] if i >= bpp else 0
            if flt == 1:
                cur[i] = (cur[i] + a) & 0xFF
            elif flt == 2:
                cur[i] = (cur[i] + b) & 0xFF
            elif flt == 3:
                cur[i] = (cur[i] + ((a + b) >> 1)) & 0xFF
            elif flt == 4:
                cur[i] = (cur[i] + paeth(a, b, c)) & 0xFF
        recon_prev = cur
        if bpp == 4:
            rgba_rows.append(bytes(cur))
        else:
            row = bytearray(w * 4)
            for x in range(w):
                row[x * 4 : x * 4 + 3] = cur[x * 3 : x * 3 + 3]
                row[x * 4 + 3] = 255
            rgba_rows.append(bytes(row))
    return w, h, rgba_rows


# ---------------------------------------------------------------------------
# 2. PURE-PYTHON CROSS-PLATFORM PE32 / PE32+ RESOURCE (.rsrc) PARSER
# ---------------------------------------------------------------------------

class PEResourceReader:
    """Zero-dependency reader for RT_GROUP_ICON & RT_ICON in Windows .dll / .dll.mun / .exe files."""

    def __init__(self, path: Path) -> None:
        self.path = path
        self.data = path.read_bytes()
        self.sections: list[tuple[int, int, int, int]] = []  # (vaddr, vsize, raw_ptr, raw_size)
        self.rsrc_rva = 0
        self.rsrc_raw = 0
        self.bitmaps: dict[int, bytes] = {}
        self.icons: dict[int, bytes] = {}
        self.groups: dict[int | str, list[tuple[int, int, int, int]]] = {}  # id -> [(w, h, bpp, icon_id)]
        self._parse()

    def _rva_to_offset(self, rva: int) -> int | None:
        for vaddr, _vsize, raw_ptr, raw_size in self.sections:
            if raw_size > 0 and vaddr <= rva < vaddr + raw_size:
                off = raw_ptr + (rva - vaddr)
                if 0 <= off < len(self.data):
                    return off
        return None

    def _parse(self) -> None:
        d = self.data
        if len(d) < 0x40 or d[:2] != b"MZ":
            return
        pe_off = struct.unpack_from("<I", d, 0x3C)[0]
        if pe_off + 24 > len(d) or d[pe_off : pe_off + 4] != b"PE\x00\x00":
            return
        _mach, num_sec, _ts, _sym, _nsym, opt_size, _chars = struct.unpack_from("<HHIIIHH", d, pe_off + 4)
        opt_off = pe_off + 24
        if opt_size < 2 or opt_off + 2 > len(d):
            return
        magic = struct.unpack_from("<H", d, opt_off)[0]
        if magic == 0x10B:  # PE32
            num_rva_off = opt_off + 92
            dd_off = opt_off + 96
        elif magic == 0x20B:  # PE32+
            num_rva_off = opt_off + 108
            dd_off = opt_off + 112
        else:
            return
        opt_end = min(len(d), opt_off + opt_size)
        if num_rva_off + 4 > opt_end:
            return
        num_rva_and_sizes = struct.unpack_from("<I", d, num_rva_off)[0]
        if num_rva_and_sizes <= 2:
            return
        # Resource directory is DataDirectory[2]
        if dd_off + 24 > len(d) or dd_off + 24 > opt_end:
            return
        self.rsrc_rva, rsrc_size = struct.unpack_from("<II", d, dd_off + 16)
        if self.rsrc_rva == 0 or rsrc_size == 0:
            return

        sec_off = opt_off + opt_size
        for i in range(num_sec):
            s = sec_off + i * 40
            if s + 40 > len(d):
                break
            vsize, vaddr, raw_size, raw_ptr = struct.unpack_from("<IIII", d, s + 8)
            self.sections.append((vaddr, vsize, raw_ptr, raw_size))

        rsrc_off = self._rva_to_offset(self.rsrc_rva)
        if rsrc_off is None:
            return
        self.rsrc_raw = rsrc_off
        self._walk_root(rsrc_off)

    def _read_dir_entries(self, dir_off: int) -> list[tuple[int | str, bool, int]]:
        d = self.data
        if dir_off + 16 > len(d):
            return []
        num_named, num_id = struct.unpack_from("<HH", d, dir_off + 12)
        total = num_named + num_id
        out = []
        for i in range(total):
            e_off = dir_off + 16 + i * 8
            if e_off + 8 > len(d):
                break
            name_or_id, data_or_sub = struct.unpack_from("<II", d, e_off)
            if name_or_id & 0x80000000:
                str_off = self.rsrc_raw + (name_or_id & 0x7FFFFFFF)
                if str_off + 2 <= len(d):
                    slen = struct.unpack_from("<H", d, str_off)[0]
                    key: int | str = d[str_off + 2 : str_off + 2 + slen * 2].decode("utf-16le", "ignore")
                else:
                    key = ""
            else:
                key = name_or_id
            is_dir = bool(data_or_sub & 0x80000000)
            target = self.rsrc_raw + (data_or_sub & 0x7FFFFFFF)
            out.append((key, is_dir, target))
        return out

    def _extract_first_leaf(self, node_off: int) -> bytes | None:
        d = self.data
        for _lang, is_dir, target in self._read_dir_entries(node_off):
            if not is_dir and target + 16 <= len(d):
                data_rva, size = struct.unpack_from("<II", d, target)
                file_off = self._rva_to_offset(data_rva)
                if file_off is not None and file_off + size <= len(d):
                    return d[file_off : file_off + size]
        return None

    def _walk_root(self, root_off: int) -> None:
        for rtype, is_dir, type_off in self._read_dir_entries(root_off):
            if not is_dir:
                continue
            if rtype == RT_BITMAP:
                for bmp_id, is_sub, sub_off in self._read_dir_entries(type_off):
                    if is_sub and isinstance(bmp_id, int):
                        blob = self._extract_first_leaf(sub_off)
                        if blob:
                            self.bitmaps[bmp_id] = blob
            elif rtype == RT_ICON:
                for icon_id, is_sub, sub_off in self._read_dir_entries(type_off):
                    if is_sub and isinstance(icon_id, int):
                        blob = self._extract_first_leaf(sub_off)
                        if blob:
                            self.icons[icon_id] = blob
            elif rtype == RT_GROUP_ICON:
                for grp_id, is_sub, sub_off in self._read_dir_entries(type_off):
                    if not is_sub:
                        continue
                    blob = self._extract_first_leaf(sub_off)
                    if not blob or len(blob) < 6:
                        continue
                    _res, _itype, count = struct.unpack_from("<HHH", blob, 0)
                    entries: list[tuple[int, int, int, int]] = []
                    for i in range(count):
                        eo = 6 + i * 14
                        if eo + 14 > len(blob):
                            break
                        bw, bh, _cc, _r, _pl, bpp, _sz, icon_id = struct.unpack_from("<BBBBHHIH", blob, eo)
                        w = 256 if bw == 0 else bw
                        h = 256 if bh == 0 else bh
                        entries.append((w, h, bpp, icon_id))
                    self.groups[grp_id] = entries

    def extract_group_pngs(self, grp_id: int | str | None = None) -> dict[int, bytes]:
        """
        Return {size: png_bytes} for a given group ID (or first group if grp_id is None).
        Picks the highest bit-depth / PNG frame for each size.
        """
        if not self.groups:
            return {}
        if grp_id is None:
            grp_id = next(iter(self.groups.keys()))
        entries = self.groups.get(grp_id)
        if not entries:
            return {}

        best: dict[int, tuple[int, bytes]] = {}  # size -> (score, png_bytes)
        for _ew, _eh, bpp, icon_id in entries:
            payload = self.icons.get(icon_id)
            if not payload:
                continue
            res = payload_to_png(payload)
            if not res:
                continue
            w, h, png_data = res
            if w != h:
                continue
            is_native_png = 1000 if payload[:8] == PNG_MAGIC else 0
            score = is_native_png + bpp
            prev = best.get(w)
            if prev is None or score > prev[0]:
                best[w] = (score, png_data)
        return {sz: data for sz, (_sc, data) in best.items()}

    def extract_bitmap_png(
        self,
        bmp_id: int,
        *,
        unpremultiply: bool | None = None,
        clean_zero_alpha: bool = False,
    ) -> tuple[int, int, bytes] | None:
        """Extract a single RT_BITMAP resource by numeric ID into (width, height, png_bytes)."""
        blob = self.bitmaps.get(bmp_id)
        if not blob:
            return None
        return decode_rt_bitmap_to_png(
            blob,
            unpremultiply=unpremultiply,
            clean_zero_alpha=clean_zero_alpha,
        )

    def extract_named_resource(self, res_type: str | int, res_id: int | str) -> bytes | None:
        """Extract raw bytes for any PE resource type/ID (e.g. imageres.dll IMAGE #5036 logon JPEG)."""
        if not self.rsrc_raw:
            return None
        for rtype, is_dir, type_off in self._read_dir_entries(self.rsrc_raw):
            if not is_dir:
                continue
            matched_type = (
                (isinstance(res_type, str) and isinstance(rtype, str) and rtype.upper() == res_type.upper())
                or rtype == res_type
            )
            if not matched_type:
                continue
            for eid, is_sub, sub_off in self._read_dir_entries(type_off):
                if is_sub and eid == res_id:
                    return self._extract_first_leaf(sub_off)
        return None


def extract_ico_file_pngs(ico_path: Path) -> dict[int, bytes]:
    """Extract {size: png_bytes} from a standalone Windows .ico file."""
    blob = ico_path.read_bytes()
    if len(blob) < 6:
        return {}
    _res, itype, count = struct.unpack_from("<HHH", blob, 0)
    if itype != 1:
        return {}
    best: dict[int, tuple[int, bytes]] = {}
    for i in range(count):
        eo = 6 + i * 16
        if eo + 16 > len(blob):
            break
        _bw, _bh, _cc, _r, _pl, bpp, sz, off = struct.unpack_from("<BBBBHHII", blob, eo)
        payload = blob[off : off + sz]
        res = payload_to_png(payload)
        if not res:
            continue
        w, h, png_data = res
        if w != h:
            continue
        score = (1000 if payload[:8] == PNG_MAGIC else 0) + bpp
        if w not in best or score > best[w][0]:
            best[w] = (score, png_data)
    return {sz: data for sz, (_sc, data) in best.items()}


# ---------------------------------------------------------------------------
# 3. WINDOWS .CUR / ANIMATED .ANI -> LINUX XCURSOR CONVERTER
# ---------------------------------------------------------------------------

def _rgba_rows_to_xcur_argb(w: int, h: int, rows: list[bytes]) -> list[int]:
    """Convert top-down RGBA rows to premultiplied ARGB32 uint32 list for XCursor."""
    out: list[int] = []
    for row in rows:
        for x in range(w):
            o = x * 4
            r, g, b, a = row[o], row[o + 1], row[o + 2], row[o + 3]
            if a == 0:
                out.append(0)
            elif a == 255:
                out.append((255 << 24) | (r << 16) | (g << 8) | b)
            else:
                pr = (r * a + 127) // 255
                pg = (g * a + 127) // 255
                pb = (b * a + 127) // 255
                out.append((a << 24) | (pr << 16) | (pg << 8) | pb)
    return out


DEFAULT_CUR_SIZES: tuple[int, ...] = (24, 32, 48, 64, 96, 128)
DEFAULT_ANI_SIZES: tuple[int, ...] = (24, 32, 48, 64)


def _resize_xcur_argb(
    src_w: int,
    src_h: int,
    src_hx: int,
    src_hy: int,
    src_px: list[int],
    dst_sz: int,
) -> tuple[int, int, int, int, list[int]]:
    """Resize a premultiplied ARGB32 cursor frame to `dst_sz x dst_sz` (exact 2x2 box or bilinear)."""
    if src_w == dst_sz and src_h == dst_sz:
        return src_w, src_h, src_hx, src_hy, list(src_px)

    out = [0] * (dst_sz * dst_sz)
    if src_w == dst_sz * 2 and src_h == dst_sz * 2:
        for y in range(dst_sz):
            sy = y * 2
            r0 = sy * src_w
            r1 = (sy + 1) * src_w
            drow = y * dst_sz
            for x in range(dst_sz):
                sx = x * 2
                p00 = src_px[r0 + sx]
                p10 = src_px[r0 + sx + 1]
                p01 = src_px[r1 + sx]
                p11 = src_px[r1 + sx + 1]
                a = (((p00 >> 24) & 0xFF) + ((p10 >> 24) & 0xFF) + ((p01 >> 24) & 0xFF) + ((p11 >> 24) & 0xFF) + 2) >> 2
                if a == 0:
                    continue
                r = (((p00 >> 16) & 0xFF) + ((p10 >> 16) & 0xFF) + ((p01 >> 16) & 0xFF) + ((p11 >> 16) & 0xFF) + 2) >> 2
                g = (((p00 >> 8) & 0xFF) + ((p10 >> 8) & 0xFF) + ((p01 >> 8) & 0xFF) + ((p11 >> 8) & 0xFF) + 2) >> 2
                b = ((p00 & 0xFF) + (p10 & 0xFF) + (p01 & 0xFF) + (p11 & 0xFF) + 2) >> 2
                out[drow + x] = (a << 24) | (min(a, r) << 16) | (min(a, g) << 8) | min(a, b)
    else:
        scale_x = src_w / float(dst_sz)
        scale_y = src_h / float(dst_sz)
        for y in range(dst_sz):
            fy = (y + 0.5) * scale_y - 0.5
            y0 = max(0, min(src_h - 1, int(fy)))
            y1 = max(0, min(src_h - 1, y0 + 1))
            wy = max(0.0, min(1.0, fy - y0))
            wy0 = 1.0 - wy
            r0 = y0 * src_w
            r1 = y1 * src_w
            drow = y * dst_sz
            for x in range(dst_sz):
                fx = (x + 0.5) * scale_x - 0.5
                x0 = max(0, min(src_w - 1, int(fx)))
                x1 = max(0, min(src_w - 1, x0 + 1))
                wx = max(0.0, min(1.0, fx - x0))
                wx0 = 1.0 - wx
                w00 = wx0 * wy0
                w10 = wx * wy0
                w01 = wx0 * wy
                w11 = wx * wy
                p00 = src_px[r0 + x0]
                p10 = src_px[r0 + x1]
                p01 = src_px[r1 + x0]
                p11 = src_px[r1 + x1]
                a = int(round(
                    ((p00 >> 24) & 0xFF) * w00 + ((p10 >> 24) & 0xFF) * w10
                    + ((p01 >> 24) & 0xFF) * w01 + ((p11 >> 24) & 0xFF) * w11
                ))
                if a <= 0:
                    continue
                a = min(255, a)
                r = min(a, int(round(
                    ((p00 >> 16) & 0xFF) * w00 + ((p10 >> 16) & 0xFF) * w10
                    + ((p01 >> 16) & 0xFF) * w01 + ((p11 >> 16) & 0xFF) * w11
                )))
                g = min(a, int(round(
                    ((p00 >> 8) & 0xFF) * w00 + ((p10 >> 8) & 0xFF) * w10
                    + ((p01 >> 8) & 0xFF) * w01 + ((p11 >> 8) & 0xFF) * w11
                )))
                b = min(a, int(round(
                    (p00 & 0xFF) * w00 + (p10 & 0xFF) * w10
                    + (p01 & 0xFF) * w01 + (p11 & 0xFF) * w11
                )))
                out[drow + x] = (a << 24) | (r << 16) | (g << 8) | b

    nhx = max(0, min(dst_sz - 1, int(round(src_hx * dst_sz / float(src_w)))))
    nhy = max(0, min(dst_sz - 1, int(round(src_hy * dst_sz / float(src_h)))))
    return dst_sz, dst_sz, nhx, nhy, out


def _cur_payload_quality(payload: bytes) -> int:
    """Rank embedded ICO/CUR frames at the same size: native PNG > 32bpp > 24bpp > 8bpp > 4bpp > 1bpp."""
    if payload[:8] == PNG_MAGIC:
        return 1000
    if len(payload) >= 16:
        return int(struct.unpack_from("<H", payload, 14)[0])
    return 0


def _parse_cur_blob_all_sizes(
    blob: bytes,
    target_sizes: tuple[int, ...] = DEFAULT_CUR_SIZES,
) -> list[tuple[int, int, int, int, list[int]]]:
    """Parse a Windows .cur/.ico blob and return [(w, h, hx, hy, argb_pixels), ...] for all requested sizes."""
    if len(blob) < 6:
        return []
    _res, itype, count = struct.unpack_from("<HHH", blob, 0)
    if itype not in (1, 2):
        return []
    by_size: dict[int, tuple[int, int, int, int, int, list[bytes]]] = {}
    for i in range(count):
        eo = 6 + i * 16
        if eo + 16 > len(blob):
            break
        bw, bh, _cc, _r, hx, hy, sz, off = struct.unpack_from("<BBBBHHII", blob, eo)
        if off + sz > len(blob):
            continue
        payload = blob[off : off + sz]
        if payload[:8] == PNG_MAGIC:
            dec = decode_png_to_rgba(payload)
        else:
            dec = decode_dib_to_rgba(payload)
        if not dec:
            continue
        dw, dh, rows = dec
        if dw != dh:
            continue
        if itype == 1:
            hx = min(dw - 1, hx if hx < dw else 0)
            hy = min(dh - 1, hy if hy < dh else 0)
        else:
            hx = min(dw - 1, hx)
            hy = min(dh - 1, hy)
        score = _cur_payload_quality(payload)
        prev = by_size.get(dw)
        if prev is None or score > prev[0]:
            by_size[dw] = (score, dw, dh, hx, hy, rows)

    if not by_size:
        return []

    wanted = [sz for sz in target_sizes if sz in by_size]
    if not wanted:
        # Fallback to closest available size to 32px
        best_sz = min(by_size.keys(), key=lambda s: (abs(s - 32), -s))
        wanted = [best_sz]

    results_by_sz: dict[int, tuple[int, int, int, int, list[int]]] = {}
    for sz in sorted(set(wanted)):
        _score, dw, dh, hx, hy, rows = by_size[sz]
        results_by_sz[dw] = (dw, dh, hx, hy, _rgba_rows_to_xcur_argb(dw, dh, rows))

    # Synthesize 24px (exact 2x2 downsample from 48px) and 64px (clean upscale from 48px)
    # when requested so GTK4/Wayland never logs cursor-size integer-multiple warnings.
    for synth_sz, pref_sources in ((24, (48, 32)), (64, (48, 32))):
        if synth_sz in target_sizes and synth_sz not in results_by_sz:
            src_frame = None
            for cand_sz in pref_sources:
                if cand_sz in results_by_sz:
                    src_frame = results_by_sz[cand_sz]
                    break
            if src_frame is not None:
                sw, sh, shx, shy, spx = src_frame
                results_by_sz[synth_sz] = _resize_xcur_argb(sw, sh, shx, shy, spx, synth_sz)

    return [results_by_sz[sz] for sz in sorted(results_by_sz.keys())]


def _parse_cur_blob(blob: bytes, target_size: int = 32) -> tuple[int, int, int, int, list[int]] | None:
    """Parse a Windows .cur blob -> (w, h, hx, hy, argb_pixels) picking closest to target_size."""
    parsed = _parse_cur_blob_all_sizes(blob, target_sizes=(target_size,))
    if parsed:
        return parsed[0]
    return None


def write_xcursor(path: Path, frames: list[tuple[int, int, int, int, int, int, list[int]]]) -> None:
    """Write binary XCursor file: frames = [(nominal, w, h, hx, hy, delay_ms, argb_pixels), ...]."""
    path.parent.mkdir(parents=True, exist_ok=True)
    n = len(frames)
    header_size = 16
    toc_size = n * 12
    offset = header_size + toc_size
    toc = bytearray()
    chunks = bytearray()
    for nominal, w, h, hx, hy, delay, pixels in frames:
        toc += struct.pack("<III", 0xFFFD0002, nominal, offset)
        chunk = bytearray(struct.pack("<IIIIIIIII", 36, 0xFFFD0002, nominal, 1, w, h, hx, hy, delay))
        chunk += struct.pack(f"<{len(pixels)}I", *pixels)
        chunks += chunk
        offset += len(chunk)
    header = b"Xcur" + struct.pack("<III", 16, 0x00010000, n)
    path.write_bytes(bytes(header + toc + chunks))


def convert_cur_to_xcursor(
    cur_path: Path,
    out_path: Path,
    target_size: int | None = None,
    target_sizes: tuple[int, ...] = DEFAULT_CUR_SIZES,
) -> list[int]:
    """Convert a Windows .cur file into a multi-size Linux XCursor. Returns written nominal sizes."""
    sizes = (target_size,) if target_size is not None else target_sizes
    parsed_list = _parse_cur_blob_all_sizes(cur_path.read_bytes(), target_sizes=sizes)
    if not parsed_list:
        return []
    frames = [(w, w, h, hx, hy, 0, pixels) for (w, h, hx, hy, pixels) in parsed_list]
    write_xcursor(out_path, frames)
    return [w for (w, _h, _hx, _hy, _px) in parsed_list]


def convert_ani_to_xcursor(
    ani_path: Path,
    out_path: Path,
    target_size: int | None = None,
    target_sizes: tuple[int, ...] = DEFAULT_ANI_SIZES,
) -> list[tuple[int, int]]:
    """Parse a Windows RIFF ACON (.ani) animated cursor into a multi-size multi-frame Linux XCursor."""
    data = ani_path.read_bytes()
    if len(data) < 12 or data[:4] != b"RIFF" or data[8:12] != b"ACON":
        return []

    default_jif = 4  # ~66ms
    rates: list[int] = []
    seq: list[int] = []
    raw_frames: list[bytes] = []

    pos = 12
    while pos + 8 <= len(data):
        cid = data[pos : pos + 4]
        csz = struct.unpack_from("<I", data, pos + 4)[0]
        cdata = data[pos + 8 : pos + 8 + csz]
        pos += 8 + csz + (csz & 1)

        if cid == b"anih" and len(cdata) >= 36:
            default_jif = max(1, struct.unpack_from("<I", cdata, 28)[0])
        elif cid == b"rate":
            rates = list(struct.unpack(f"<{len(cdata)//4}I", cdata[: (len(cdata) // 4) * 4]))
        elif cid == b"seq ":
            seq = list(struct.unpack(f"<{len(cdata)//4}I", cdata[: (len(cdata) // 4) * 4]))
        elif cid == b"LIST" and len(cdata) >= 4 and cdata[:4] == b"fram":
            fpos = 4
            while fpos + 8 <= len(cdata):
                fid = cdata[fpos : fpos + 4]
                fsz = struct.unpack_from("<I", cdata, fpos + 4)[0]
                fblob = cdata[fpos + 8 : fpos + 8 + fsz]
                fpos += 8 + fsz + (fsz & 1)
                if fid == b"icon":
                    raw_frames.append(fblob)

    if not raw_frames:
        return []

    sizes = (target_size,) if target_size is not None else target_sizes
    order = seq if seq else list(range(len(raw_frames)))
    frames_by_size: dict[int, list[tuple[int, int, int, int, int, int, list[int]]]] = {}
    for step_idx, frame_idx in enumerate(order):
        if frame_idx >= len(raw_frames):
            continue
        parsed_list = _parse_cur_blob_all_sizes(raw_frames[frame_idx], target_sizes=sizes)
        if not parsed_list:
            continue
        jif = rates[step_idx] if step_idx < len(rates) else default_jif
        delay_ms = max(16, int(round(jif * (1000.0 / 60.0))))
        for w, h, hx, hy, pixels in parsed_list:
            frames_by_size.setdefault(w, []).append((w, w, h, hx, hy, delay_ms, pixels))

    if not frames_by_size:
        return []

    xframes: list[tuple[int, int, int, int, int, int, list[int]]] = []
    summary: list[tuple[int, int]] = []
    for sz in sorted(frames_by_size.keys()):
        sz_frames = frames_by_size[sz]
        xframes.extend(sz_frames)
        summary.append((sz, len(sz_frames)))
    write_xcursor(out_path, xframes)
    return summary


# ---------------------------------------------------------------------------
# 4. WINDOWS RESOURCE ID -> FREEDESKTOP ICON THEME MAPPING (WIN 7 / 10 / 11)
# ---------------------------------------------------------------------------

# Format: (category, freedesktop_icon_name, candidates)
# where candidates is a list of (source_binary, group_id_or_None_for_first) tried in priority order.
# Prioritizes authentic Windows 7 Ultimate 256x256 icons while preserving Win10/11 compatibility!
IconCandidate = tuple[str, int | str | None]
WINDOWS_ICON_MAP: list[tuple[str, str, list[IconCandidate]]] = [
    # === PLACES (Folders, User Home, Desktop, Recycle Bin, Network, Libraries) ===
    ("places", "folder", [("imageres.dll", 3)]),
    ("places", "folder-open", [("imageres.dll", 4)]),
    ("places", "folder-documents", [("imageres.dll", 112)]),
    ("places", "folder-download", [("imageres.dll", 184)]),
    ("places", "folder-music", [("imageres.dll", 108)]),
    ("places", "folder-pictures", [("imageres.dll", 113)]),
    ("places", "folder-videos", [("imageres.dll", 189)]),
    ("places", "folder-saved-search", [("imageres.dll", 18), ("imageres.dll", 1025)]),
    ("places", "folder-publicshare", [("imageres.dll", 178)]),
    ("places", "folder-templates", [("imageres.dll", 166)]),
    ("places", "user-home", [("imageres.dll", 123)]),
    ("places", "user-desktop", [("imageres.dll", 183)]),
    ("places", "user-trash", [("imageres.dll", 55)]),
    ("places", "user-trash-full", [("imageres.dll", 54)]),
    ("places", "network-workgroup", [("imageres.dll", 25)]),
    ("places", "user-bookmarks", [("imageres.dll", 1024)]),
    ("places", "aero7-libraries", [("imageres.dll", 1023)]),
    ("places", "aero7-lib-documents", [("imageres.dll", 1002)]),
    ("places", "aero7-lib-pictures", [("imageres.dll", 1003)]),
    ("places", "aero7-lib-music", [("imageres.dll", 1004)]),
    ("places", "aero7-lib-videos", [("imageres.dll", 1005)]),

    # === DEVICES (Computer, Drives, Optical, USB, Printer) ===
    ("devices", "computer", [("imageres.dll", 109)]),
    ("devices", "drive-harddisk", [("imageres.dll", 32)]),
    ("devices", "drive-harddisk-system", [("imageres.dll", 36)]),
    ("devices", "drive-optical", [("imageres.dll", 30)]),
    ("devices", "drive-removable-media", [("imageres.dll", 35)]),
    ("devices", "printer", [("imageres.dll", 51)]),

    # === APPS (Authentic 256x256 Windows 7 Built-in Applications) ===
    ("apps", "system-file-manager", [("explorer.exe", "ICO_MYCOMPUTER"), ("imageres.dll", 1023), ("explorer.exe", None)]),
    ("apps", "web-browser", [("iexplore.exe", 7), ("iexplore.exe", 32528), ("iexplore.exe", None)]),
    ("apps", "utilities-terminal", [("cmd.exe", "IDI_APPICON"), ("cmd.exe", None)]),
    ("apps", "preferences-system", [("control.exe", 101), ("imageres.dll", 27)]),
    ("apps", "org.gnome.TextEditor", [("notepad.exe", 2), ("notepad.exe", None)]),
    ("apps", "org.gnome.Calculator", [("calc.exe", 234), ("calc.exe", None)]),
    ("apps", "utilities-system-monitor", [("imageres.dll", 150), ("taskmgr.exe", None)]),
    ("apps", "system-software-install", [("appwiz.cpl", 1500), ("imageres.dll", 87)]),
    ("apps", "accessories-screenshot", [("SnippingTool.exe", 165), ("SnippingTool.exe", None)]),
    ("apps", "system-users", [("usercpl.dll", 1), ("imageres.dll", 88)]),
    ("apps", "preferences-desktop-wallpaper", [("themecpl.dll", 1), ("imageres.dll", 197)]),
    ("apps", "aero7-photoviewer", [("PhotoViewer.dll", 3005), ("imageres.dll", 132)]),
    ("apps", "aero7-gadgets", [("sidebar.exe", 100), ("imageres.dll", 197)]),
    ("apps", "system-run", [("imageres.dll", 100), ("shell32.dll", 25)]),
    ("apps", "multimedia-player", [("wmplayer.exe", "IDR_MAINFRAME"), ("wmplayer.exe", None), ("imageres.dll", 131)]),
    ("apps", "applications-graphics", [("mspaint.exe", 2), ("mspaint.exe", None)]),

    # === CONTROL PANEL (Authentic 256x256 Windows 7 Categories & Applets) ===
    ("apps", "aero7-cp-security", [("imageres.dll", 195), ("FirewallControlPanel.dll", 1800)]),
    ("apps", "aero7-cp-network", [("netcenter.dll", 1), ("imageres.dll", 120), ("imageres.dll", 25)]),
    ("apps", "aero7-cp-hardware", [("imageres.dll", 196), ("DeviceCenter.dll", 1), ("imageres.dll", 51)]),
    ("apps", "aero7-cp-programs", [("appwiz.cpl", 1500), ("imageres.dll", 87)]),
    ("apps", "aero7-cp-users", [("usercpl.dll", 1), ("imageres.dll", 88)]),
    ("apps", "aero7-cp-appearance", [("imageres.dll", 197), ("themecpl.dll", 1)]),
    ("apps", "aero7-cp-personalization", [("themecpl.dll", 1), ("imageres.dll", 197)]),
    ("apps", "aero7-cp-clock", [("imageres.dll", 144), ("intl.cpl", 200)]),
    ("apps", "aero7-cp-ease", [("accessibilitycpl.dll", 1), ("imageres.dll", 86)]),
    ("apps", "aero7-cp-system", [("sysdm.cpl", 1), ("imageres.dll", 149), ("imageres.dll", 109)]),
    ("apps", "aero7-cp-power", [("powercpl.dll", 1), ("imageres.dll", 27)]),
    ("apps", "aero7-cp-sound", [("mmsys.cpl", 100), ("mmres.dll", 3004), ("imageres.dll", 131)]),
    ("apps", "aero7-cp-display", [("display.dll", 1), ("imageres.dll", 197)]),
    ("apps", "aero7-cp-mouse", [("main.cpl", 100), ("imageres.dll", 27)]),
    ("apps", "aero7-cp-printers", [("DeviceCenter.dll", 1), ("imageres.dll", 51)]),
    ("apps", "aero7-cp-bluetooth", [("bthprops.cpl", 151), ("imageres.dll", 25)]),
    ("apps", "aero7-cp-privacy", [("ActionCenterCPL.dll", 1), ("FirewallControlPanel.dll", 1800), ("imageres.dll", 195)]),
    ("apps", "aero7-cp-timedate", [("timedate.cpl", 50), ("imageres.dll", 144)]),
    ("apps", "aero7-cp-firewall", [("FirewallControlPanel.dll", 1), ("imageres.dll", 195)]),
    ("apps", "aero7-cp-fonts", [("fontext.dll", 410), ("imageres.dll", 129)]),
    ("apps", "aero7-uac-shield", [("imageres.dll", 78), ("UserAccountControlSettings.exe", 100)]),

    # === MIMETYPES (Zip/Archive, Text, Rich Doc/PDF, Image, Audio, Video, Executable) ===
    ("mimetypes", "application-x-archive", [("zipfldr.dll", 101), ("imageres.dll", 174)]),
    ("mimetypes", "text-x-generic", [("imageres.dll", 102), ("imageres.dll", 19)]),
    ("mimetypes", "application-pdf", [("imageres.dll", 90), ("imageres.dll", 19)]),
    ("mimetypes", "image-x-generic", [("imageres.dll", 132)]),
    ("mimetypes", "audio-x-generic", [("imageres.dll", 131)]),
    ("mimetypes", "video-x-generic", [("imageres.dll", 133)]),
    ("mimetypes", "text-x-script", [("imageres.dll", 15)]),

    # === STATUS ===
    ("status", "dialog-information", [("imageres.dll", 81)]),
    ("status", "dialog-warning", [("imageres.dll", 84)]),
    ("status", "dialog-error", [("imageres.dll", 98)]),
    ("status", "dialog-question", [("imageres.dll", 99)]),

    # === EXPLORER COMMAND BAR & TOOLBAR ACTIONS (Win7 shell32.dll / imageres.dll native icons) ===
    ("actions", "aero7-view-details", [("shell32.dll", 62998)]),
    ("actions", "aero7-view-tiles", [("shell32.dll", 62999)]),
    ("actions", "aero7-view-list", [("shell32.dll", 63000)]),
    ("actions", "aero7-view-extra-large", [("shell32.dll", 63001)]),
    ("actions", "aero7-view-large", [("shell32.dll", 63008)]),
    ("actions", "aero7-view-medium", [("shell32.dll", 63009)]),
    ("actions", "aero7-view-small", [("shell32.dll", 63010)]),
    ("actions", "aero7-view-content", [("shell32.dll", 63011)]),
    ("actions", "aero7-preview-pane", [("shell32.dll", 16757), ("shell32.dll", 16814)]),
    ("actions", "aero7-preview-pane-off", [("shell32.dll", 16758), ("shell32.dll", 16757)]),
    ("actions", "aero7-help-orb", [("shell32.dll", 24)]),
    ("actions", "aero7-search-glass", [("shell32.dll", 16774), ("imageres.dll", 177)]),
    ("actions", "aero7-cmd-cut", [("shell32.dll", 16762)]),
    ("actions", "aero7-cmd-copy", [("shell32.dll", 243)]),
    ("actions", "aero7-cmd-paste", [("shell32.dll", 16763)]),
    ("actions", "aero7-cmd-layout", [("shell32.dll", 16755)]),
    ("actions", "aero7-cmd-rename", [("imageres.dll", 94), ("shell32.dll", 16775)]),
    ("actions", "aero7-cmd-delete", [("shell32.dll", 16777)]),
    ("actions", "aero7-cmd-delete-x", [("shell32.dll", 240)]),
    ("actions", "aero7-cmd-select-all", [("shell32.dll", 274), ("shell32.dll", 16801)]),
]

# Authentic Windows 7 Taskbar System Tray 16x16 / 32x32 white monochrome icons + Flip 3D Quick-Launch icon
# Format: (output_stem, candidates, preferred_1x_size, preferred_2x_size)
WINDOWS_TRAY_ICON_MAP: list[tuple[str, list[IconCandidate], int, int]] = [
    ("tray-action-center", [("ActionCenter.dll", 5), ("ActionCenter.dll", 1)], 16, 32),
    ("tray-network", [("pnidui.dll", 3048)], 16, 32),
    ("tray-volume", [("SndVolSSO.dll", 124)], 16, 32),
    ("flip3d-icon", [("imageres.dll", "SHIDI_FLIP3D"), ("explorer.exe", 258)], 32, 48),
]

# Authentic Windows 7 ExplorerFrame Address Bar & Search Box 16x16 bitmap slices
# Format: (icon_name, source_binary, rt_bitmap_id, slot_index, total_slots, magenta_transparent)
WINDOWS_EXPLORER_BAR_SLICES: list[tuple[str, str, int, int, int, bool]] = [
    ("aero7-addr-refresh", "ExplorerFrame.dll", 3215, 2, 7, True),
    ("aero7-addr-dropdown", "ExplorerFrame.dll", 3215, 6, 7, True),
    ("aero7-search-lens", "ExplorerFrame.dll", 291, 0, 2, False),
    ("aero7-search-clear", "ExplorerFrame.dll", 291, 1, 2, False),
]

# Authentic Windows 7 Aero Back/Forward navigation orbs + fused glass capsule sprites
# (Preserved in ExplorerFrame.dll / ExplorerFrame.dll.mun across Windows 7, 10, and 11)
# Format: (output_filename, source_binary, rt_bitmap_id)
WINDOWS_NAV_BITMAP_MAP: list[tuple[str, str, int]] = [
    # 100% DPI (96 DPI): 70x29 x4 capsule + 27x27 x2 orbs
    ("nav-frame-1x.png", "ExplorerFrame.dll", 280),
    ("nav-orbs-normal-1x.png", "ExplorerFrame.dll", 577),
    ("nav-orbs-hover-1x.png", "ExplorerFrame.dll", 578),
    ("nav-orbs-disabled-1x.png", "ExplorerFrame.dll", 579),
    ("nav-orbs-pressed-1x.png", "ExplorerFrame.dll", 581),
    # 125% DPI (HiDPI): 87x36 x4 capsule + 34x34 x2 orbs
    ("nav-frame-125x.png", "ExplorerFrame.dll", 589),
    ("nav-orbs-normal-125x.png", "ExplorerFrame.dll", 585),
    ("nav-orbs-hover-125x.png", "ExplorerFrame.dll", 586),
    ("nav-orbs-disabled-125x.png", "ExplorerFrame.dll", 587),
    ("nav-orbs-pressed-125x.png", "ExplorerFrame.dll", 588),
]

# Authentic Windows 7 Photo Viewer 4-state horizontal toolbar sprites (Disabled | Normal | Hover | Pressed)
# Stored as named "PNG" resources in Program Files\Windows Photo Viewer\PhotoViewer.dll (prefer 125% DPI, fallback 100%)
WINDOWS_PHOTOVIEWER_SPRITE_MAP: list[tuple[str, tuple[int, ...]]] = [
    ("pv-play-orb.png", (4221, 4000)),
    ("pv-next.png", (4224, 4003)),
    ("pv-prev.png", (4227, 4006)),
    ("pv-rot-ccw.png", (4230, 4009)),
    ("pv-rot-cw.png", (4233, 4012)),
    ("pv-delete.png", (4236, 4015)),
    ("pv-zoom.png", (4239, 4019)),
    ("pv-actual.png", (4245, 4124)),
    ("pv-fit.png", (4248, 4179)),
]

# Authentic Windows 7 Ultimate LogonUI / AuthUI sprites from Windows\System32\authui.dll
# Frozen 1:1 filename & resource ID mapping per docs/M11_LOGONUI_CONTRACT.md §2.2 -> local-assets/logon/<filename>
WINDOWS_LOGON_SPRITE_MAP: list[tuple[str, int]] = [
    # Crystal pillow/squircle active user avatar frames (100% 190x190 & 125% 238x238)
    ("avatar-frame-100.png", 12223),
    ("avatar-frame-125.png", 12238),
    # GDM horizontal user tile frames (125% 100x100: normal / hover / selected / active)
    ("tile-frame-normal.png", 12237),
    ("tile-frame-hover.png", 12233),
    ("tile-frame-selected.png", 12234),
    ("tile-frame-active.png", 12235),
    # Blue/sapphire translucent glass button plates — UIFILE #12400 GenericButton & Accessibility (35x28 9-slice)
    ("btn-blue-normal.png", 12263),
    ("btn-blue-hover.png", 12260),
    ("btn-blue-focus.png", 12259),
    ("btn-blue-pressed.png", 12262),
    ("btn-blue-disabled.png", 12268),
    # Frosted glass button plates (Switch User / OK / Ease of Access — UIFILE #12400 6 states, 35x28 9-slice)
    ("btn-glass-normal.png", 12263),
    ("btn-glass-hover.png", 12260),
    ("btn-glass-focus.png", 12259),
    ("btn-glass-hover-focus.png", 12261),
    ("btn-glass-pressed.png", 12262),
    ("btn-glass-disabled.png", 12268),
    # Blue crystal circular arrow submit orb — UIFILE #12400 atom(Submit) HighDPI=true (38x38, 4 states)
    ("orb-arrow-normal.png", 12291),
    ("orb-arrow-hover.png", 12289),
    ("orb-arrow-pressed.png", 12290),
    ("orb-arrow-disabled.png", 12283),
    # Password / Username input box 9-slice frames — UIFILE #12400 <RestrictedEdit> (9x9, borderthickness=4)
    ("edit-normal.png", 11003),
    ("edit-hover.png", 11002),
    ("edit-focus.png", 11001),
    ("edit-disabled.png", 11000),
    # Ruby-red split power button — UIFILE #12400 atom(Shutdown) LEFT main segment (21x28 9-slice, rounded left / flat right)
    ("power-main-normal.png", 12296),
    ("power-main-hover.png", 12293),
    ("power-main-focus.png", 12294),
    ("power-main-pressed.png", 12295),
    # Ruby-red split power button — UIFILE #12400 atom(ShutdownOptions) RIGHT chevron segment (20x28 9-slice, flat left / rounded right)
    ("power-arrow-normal.png", 12302),
    ("power-arrow-hover.png", 12299),
    ("power-arrow-focus.png", 12300),
    ("power-arrow-pressed.png", 12301),
    # LogonUI button glyphs (Ease of Access wheel 24x24, Power 24x24, Up Chevron 9x6)
    ("glyph-a11y.png", 12213),
    ("glyph-power.png", 12215),
    ("glyph-chevron-up.png", 12217),
]

# Authentic Windows 7 Ultimate light-background branding banner from Windows\Branding\Basebrd\basebrd.dll
# Verified against Win7 Ultimate SP1 (6.1.7601):
#   #2121 (687x108, 150% DPI, cleanest HiDPI) > #121 (458x72, 100% DPI) > #1121 (573x90, 125% DPI)
# Note: #120/#1120/#2120 are white-text logon banners for dark backgrounds; #2121/#121/#1121
# are the dark-text classic Shut Down Windows / winver branding banners.
WINDOWS_BRANDING_BANNER_IDS: tuple[int, ...] = (2121, 121, 1121)

# Authentic Windows 7 Ultimate dark-background white-text logon/lockscreen brand watermark
# from Windows\Branding\Basebrd\basebrd.dll:
#   #1120 (438x63, 125% DPI, native 32bpp RGBA alpha) > #120 (350x50, 100% DPI) > #2120 (525x75, 150% DPI)
WINDOWS_LOGON_BRAND_IDS: tuple[int, ...] = (1120, 120, 2120)

# Frozen v1.3 Windows 7 7-Theme Wallpaper Groups -> local-assets/wallpapers/themes/<theme_id>/
WINDOWS_THEME_WALLPAPER_MAP: list[tuple[str, tuple[str, ...]]] = [
    ("windows7", ("Windows/Web/Wallpaper/Windows", "Web/Wallpaper/Windows")),
    ("architecture", ("Windows/Web/Wallpaper/Architecture", "Web/Wallpaper/Architecture")),
    ("characters", ("Windows/Web/Wallpaper/Characters", "Web/Wallpaper/Characters")),
    ("landscapes", ("Windows/Web/Wallpaper/Landscapes", "Web/Wallpaper/Landscapes")),
    ("nature", ("Windows/Web/Wallpaper/Nature", "Web/Wallpaper/Nature")),
    ("scenes", ("Windows/Web/Wallpaper/Scenes", "Web/Wallpaper/Scenes")),
    ("china", ("Windows/Globalization/MCT/MCT-CN/Wallpaper", "Globalization/MCT/MCT-CN/Wallpaper")),
]

# Frozen v1.3 Additional 6 Windows 7 Aero Theme Sound Schemes (Windows/Media/<subdir> -> local-assets/sounds/<SchemeName>/)
# Format: (scheme_name, win7_media_subdir, index_comment)
WINDOWS_THEME_SOUND_SCHEMES: list[tuple[str, str, str]] = [
    ("Aero7-Sounds-Cityscape", "Cityscape", "Windows 7 Cityscape sound scheme (Architecture theme)"),
    ("Aero7-Sounds-Characters", "Characters", "Windows 7 Characters sound scheme"),
    ("Aero7-Sounds-Landscape", "Landscape", "Windows 7 Landscape sound scheme"),
    ("Aero7-Sounds-Garden", "Garden", "Windows 7 Garden sound scheme (Nature theme)"),
    ("Aero7-Sounds-Afternoon", "Afternoon", "Windows 7 Afternoon sound scheme (Scenes theme)"),
    ("Aero7-Sounds-Calligraphy", "Calligraphy", "Windows 7 Calligraphy sound scheme (China theme)"),
]

# Extra theme-scheme WAV mappings present in Windows/Media/<Scheme>/ subdirectories
WINDOWS_EXTRA_SCHEME_SOUND_MAP: list[tuple[str, str]] = [
    ("device-error", "Windows Hardware Fail.wav"),
]

# Authentic Windows 7 Aero System Sound Theme -> Freedesktop XDG Sound Theme (Aero7-Sounds)
# Format: (xdg_event_id_stem, media_wav_filename)
WINDOWS_SOUND_MAP: list[tuple[str, str]] = [
    ("desktop-login", "Windows Logon Sound.wav"),
    ("desktop-logout", "Windows Logoff Sound.wav"),
    ("system-shutdown", "Windows Shutdown.wav"),
    ("bell", "Windows Ding.wav"),
    ("audio-volume-change", "Windows Ding.wav"),
    ("dialog-error", "Windows Critical Stop.wav"),
    ("dialog-warning", "Windows Exclamation.wav"),
    ("dialog-information", "Windows Balloon.wav"),
    ("dialog-question", "Windows Default.wav"),
    ("message", "Windows Notify.wav"),
    ("message-new-instant", "Windows Notify.wav"),
    ("message-new-email", "Windows Notify.wav"),
    ("trash-empty", "Windows Recycle.wav"),
    ("device-added", "Windows Hardware Insert.wav"),
    ("device-removed", "Windows Hardware Remove.wav"),
    ("power-plug", "Windows Hardware Insert.wav"),
    ("power-unplug", "Windows Hardware Remove.wav"),
    ("battery-low", "Windows Battery Low.wav"),
    ("battery-caution", "Windows Battery Critical.wav"),
    ("window-minimized", "Windows Minimize.wav"),
    ("window-unminimized", "Windows Restore.wav"),
    ("window-attention", "Windows User Account Control.wav"),
    ("complete", "Windows Print complete.wav"),
    ("complete-print", "Windows Print complete.wav"),
    ("screen-capture", "Windows Navigation Start.wav"),
    ("button-pressed", "Windows Navigation Start.wav"),
    ("menu-click", "Windows Menu Command.wav"),
]

# Official 17-slot order in HKLM\SOFTWARE\Microsoft\Windows\CurrentVersion\Control Panel\Cursors\Schemes
WINDOWS_SCHEME_SLOTS: tuple[str, ...] = (
    "Arrow",
    "Help",
    "AppStarting",
    "Wait",
    "Crosshair",
    "IBeam",
    "NWPen",
    "No",
    "SizeNS",
    "SizeWE",
    "SizeNWSE",
    "SizeNESW",
    "SizeAll",
    "UpArrow",
    "Hand",
    "Pin",
    "Person",
)

SLOT_TO_XCURSOR: dict[str, str] = {
    "Arrow": "left_ptr",
    "Help": "help",
    "AppStarting": "left_ptr_watch",
    "Wait": "watch",
    "Crosshair": "crosshair",
    "IBeam": "xterm",
    "NWPen": "pencil",
    "No": "not-allowed",
    "SizeNS": "sb_v_double_arrow",
    "SizeWE": "sb_h_double_arrow",
    "SizeNWSE": "nwse-resize",
    "SizeNESW": "nesw-resize",
    "SizeAll": "fleur",
    "UpArrow": "up_arrow",
    "Hand": "hand2",
    "Pin": "pin",
    "Person": "person",
}

CURSOR_SCHEME_ALIASES: dict[str, str] = {
    "windows aero": "Windows Aero",
    "windows-default": "Windows Aero",
    "default": "Windows Aero",
    "windows 默认": "Windows Aero",
    "windows 默认(系统方案)": "Windows Aero",
    "windows aero l": "Windows Aero L",
    "windows-default-large": "Windows Aero L",
    "default-large": "Windows Aero L",
    "large": "Windows Aero L",
    "windows 默认(大)": "Windows Aero L",
    "windows 默认(大)(系统方案)": "Windows Aero L",
    "windows aero xl)": "Windows Aero XL)",
    "windows aero xl": "Windows Aero XL)",
    "windows-default-xl": "Windows Aero XL)",
    "default-xl": "Windows Aero XL)",
    "xl": "Windows Aero XL)",
    "windows 默认(特大)": "Windows Aero XL)",
    "windows 默认(特大)(系统方案)": "Windows Aero XL)",
}

# Per-scheme Windows 7 Aero fallback cursor filenames (Standard, Large, Extra Large)
WINDOWS_CURSOR_MAP_STANDARD: dict[str, list[str]] = {
    "left_ptr": ["aero_arrow.cur", "aero_arrow_l.cur"],
    "hand2": ["aero_link.cur", "aero_link_l.cur"],
    "watch": ["aero_busy.ani", "aero_busy_l.ani"],
    "left_ptr_watch": ["aero_working.ani", "aero_working_l.ani"],
    "sb_h_double_arrow": ["aero_ew.cur", "aero_ew_l.cur"],
    "sb_v_double_arrow": ["aero_ns.cur", "aero_ns_l.cur"],
    "nwse-resize": ["aero_nwse.cur", "aero_nwse_l.cur"],
    "nesw-resize": ["aero_nesw.cur", "aero_nesw_l.cur"],
    "fleur": ["aero_move.cur", "aero_move_l.cur"],
    "not-allowed": ["aero_unavail.cur", "aero_unavail_l.cur"],
    "help": ["aero_helpsel.cur", "aero_helpsel_l.cur"],
    "up_arrow": ["aero_up.cur", "aero_up_l.cur"],
    "pencil": ["aero_pen.cur", "aero_pen_l.cur"],
    "pin": ["aero_pin.cur", "aero_pin_l.cur"],
    "person": ["aero_person.cur", "aero_person_l.cur"],
    "xterm": ["beam_r.cur", "beam_rm.cur", "libeam.cur"],
    "crosshair": ["cross_r.cur", "cross_rm.cur", "lcross.cur"],
}

# "Windows Aero (Large) (system scheme)" ("Windows Aero L")
WINDOWS_CURSOR_MAP: dict[str, list[str]] = {
    "left_ptr": ["aero_arrow_l.cur", "aero_arrow.cur"],
    "hand2": ["aero_link_l.cur", "aero_link.cur"],
    "watch": ["aero_busy_l.ani", "aero_busy.ani"],
    "left_ptr_watch": ["aero_working_l.ani", "aero_working.ani"],
    "sb_h_double_arrow": ["aero_ew_l.cur", "aero_ew.cur"],
    "sb_v_double_arrow": ["aero_ns_l.cur", "aero_ns.cur"],
    "nwse-resize": ["aero_nwse_l.cur", "aero_nwse.cur"],
    "nesw-resize": ["aero_nesw_l.cur", "aero_nesw.cur"],
    "fleur": ["aero_move_l.cur", "aero_move.cur"],
    "not-allowed": ["aero_unavail_l.cur", "aero_unavail.cur"],
    "help": ["aero_helpsel_l.cur", "aero_helpsel.cur"],
    "up_arrow": ["aero_up_l.cur", "aero_up.cur"],
    "pencil": ["aero_pen_l.cur", "aero_pen.cur"],
    "pin": ["aero_pin_l.cur", "aero_pin.cur"],
    "person": ["aero_person_l.cur", "aero_person.cur"],
    # Empty in Windows Aero L (uses system default); beam_rm/cross_rm provide exact Large opaque RGBA shapes
    "xterm": ["beam_rm.cur", "beam_m.cur", "beam_r.cur", "libeam.cur"],
    "crosshair": ["cross_rm.cur", "cross_m.cur", "cross_r.cur", "lcross.cur"],
}

# "Windows Aero (Extra Large) (system scheme)" ("Windows Aero XL)")
WINDOWS_CURSOR_MAP_XL: dict[str, list[str]] = {
    "left_ptr": ["aero_arrow_xl.cur", "aero_arrow_l.cur", "aero_arrow.cur"],
    "hand2": ["aero_link_xl.cur", "aero_link_l.cur", "aero_link.cur"],
    "watch": ["aero_busy_xl.ani", "aero_busy_l.ani", "aero_busy.ani"],
    "left_ptr_watch": ["aero_working_xl.ani", "aero_working_l.ani", "aero_working.ani"],
    "sb_h_double_arrow": ["aero_ew_xl.cur", "aero_ew_l.cur", "aero_ew.cur"],
    "sb_v_double_arrow": ["aero_ns_xl.cur", "aero_ns_l.cur", "aero_ns.cur"],
    "nwse-resize": ["aero_nwse_xl.cur", "aero_nwse_l.cur", "aero_nwse.cur"],
    "nesw-resize": ["aero_nesw_xl.cur", "aero_nesw_l.cur", "aero_nesw.cur"],
    "fleur": ["aero_move_xl.cur", "aero_move_l.cur", "aero_move.cur"],
    "not-allowed": ["aero_unavail_xl.cur", "aero_unavail_l.cur", "aero_unavail.cur"],
    "help": ["aero_helpsel_xl.cur", "aero_helpsel_l.cur", "aero_helpsel.cur"],
    "up_arrow": ["aero_up_xl.cur", "aero_up_l.cur", "aero_up.cur"],
    "pencil": ["aero_pen_xl.cur", "aero_pen_l.cur", "aero_pen.cur"],
    "pin": ["aero_pin_xl.cur", "aero_pin_l.cur", "aero_pin.cur"],
    "person": ["aero_person_xl.cur", "aero_person_l.cur", "aero_person.cur"],
    "xterm": ["beam_rl.cur", "beam_l.cur", "beam_rm.cur", "libeam.cur"],
    "crosshair": ["cross_rl.cur", "cross_l.cur", "cross_rm.cur", "lcross.cur"],
}

WINDOWS_CURSOR_MAPS_BY_SCHEME: dict[str, dict[str, list[str]]] = {
    "Windows Aero": WINDOWS_CURSOR_MAP_STANDARD,
    "Windows Aero L": WINDOWS_CURSOR_MAP,
    "Windows Aero XL)": WINDOWS_CURSOR_MAP_XL,
}

# Official 3-scheme Aero7 BYOA cursor suite: (xcursor_theme_id, win_scheme_name, raw_archive_dir)
AERO7_CURSOR_THEME_SPECS: tuple[tuple[str, str, str], ...] = (
    ("Aero7-Cursors", "Windows Aero", "windows-aero-raw"),
    ("Aero7-Cursors-Large", "Windows Aero L", "windows-aero-large-raw"),
    ("Aero7-Cursors-XL", "Windows Aero XL)", "windows-aero-xl-raw"),
)

SCHEME_EMPTY_SLOT_DEFAULTS: dict[str, dict[str, list[str]]] = {
    "Windows Aero": {
        "xterm": ["beam_r.cur", "beam_rm.cur", "libeam.cur"],
        "crosshair": ["cross_r.cur", "cross_rm.cur", "lcross.cur"],
    },
    "Windows Aero L": {
        "xterm": ["beam_rm.cur", "beam_m.cur", "beam_r.cur", "libeam.cur"],
        "crosshair": ["cross_rm.cur", "cross_m.cur", "cross_r.cur", "lcross.cur"],
    },
    "Windows Aero XL)": {
        "xterm": ["beam_rl.cur", "beam_l.cur", "beam_rm.cur", "libeam.cur"],
        "crosshair": ["cross_rl.cur", "cross_l.cur", "cross_rm.cur", "lcross.cur"],
    },
}

EXTRA_CURSOR_ALIASES: dict[str, list[str]] = {
    "left_ptr": [
        "default", "arrow", "top_left_arrow", "right_ptr", "left-arrow",
        "context-menu", "copy", "alias", "dnd-copy", "dnd-link", "dnd-move", "dnd-none",
    ],
    "hand2": [
        "pointer", "hand", "hand1", "pointing_hand", "openhand", "grab", "grabbing", "closedhand",
        "e29285e634086352946a0e7090d73106", "9d800788f1b08800ae810202380a0822",
    ],
    "watch": ["wait", "progress_only", "clock", "0426c94ea35c87780ff01dc239897213"],
    "left_ptr_watch": [
        "progress", "half-busy",
        "08e8e1c95fe2fc01f976f1e063a24ccd", "3ecb610c1bf2410f44200f48c40d3599",
    ],
    "sb_h_double_arrow": [
        "ew-resize", "e-resize", "w-resize", "col-resize", "size_hor", "h_double_arrow",
        "split_h", "left_side", "right_side", "sb_left_arrow", "sb_right_arrow",
        "028006030e0e7ebffc7f7070c0600140",
    ],
    "sb_v_double_arrow": [
        "ns-resize", "n-resize", "s-resize", "row-resize", "size_ver", "v_double_arrow",
        "double_arrow", "split_v", "top_side", "bottom_side", "sb_up_arrow", "sb_down_arrow",
        "00008160000006810000408080010102",
    ],
    "nwse-resize": [
        "bd_double_arrow", "top_left_corner", "bottom_right_corner", "size_fdiag",
        "nw-resize", "se-resize", "c7088f0f3e6c8088236ef8e1e3e70000",
    ],
    "nesw-resize": [
        "fd_double_arrow", "top_right_corner", "bottom_left_corner", "size_bdiag",
        "ne-resize", "sw-resize", "fcf1c3c7cd4491d801f1e1c78f100000",
    ],
    "fleur": ["move", "all-scroll", "all-resize", "size_all", "4498f0e0c1937ffe01fd06f973665830"],
    "not-allowed": [
        "crossed_circle", "no-drop", "forbidden", "circle", "dnd-no-drop",
        "03b6e0fcb3499374a867c041f52298f0",
    ],
    "help": ["question_arrow", "whats_this", "left_ptr_help", "dnd-ask", "d9ce0ab605698f320427677b458ad60b"],
    "xterm": ["text", "ibeam"],
    "crosshair": ["cross", "tcross", "plus", "cell", "cross_reverse", "diamond_cross"],
    "up_arrow": ["center_ptr", "up-arrow"],
    "pencil": ["draft_large", "draft_small", "pen"],
}


def normalize_cursor_scheme_name(scheme_name: str) -> str:
    return CURSOR_SCHEME_ALIASES.get(scheme_name.strip().lower(), scheme_name.strip())


def read_windows_cursor_scheme(scheme_name: str, windows_dir: Path) -> tuple[str, dict[str, Path]]:
    """Read a system cursor scheme from the local Windows Registry when running on Windows."""
    reg_name = normalize_cursor_scheme_name(scheme_name)
    resolved: dict[str, Path] = {}
    try:
        import winreg  # type: ignore[import-not-found]
    except ImportError:
        return reg_name, resolved

    reg_path = r"SOFTWARE\Microsoft\Windows\CurrentVersion\Control Panel\Cursors\Schemes"
    raw_val: str | None = None
    try:
        with winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE, reg_path) as key:
            try:
                val, _vtype = winreg.QueryValueEx(key, reg_name)
                if isinstance(val, str):
                    raw_val = val
            except FileNotFoundError:
                # Case-insensitive fallback scan over registry values
                i = 0
                while True:
                    try:
                        vname, val, _vtype = winreg.EnumValue(key, i)
                        if vname.lower() == reg_name.lower() and isinstance(val, str):
                            reg_name = vname
                            raw_val = val
                            break
                        i += 1
                    except OSError:
                        break
    except OSError:
        return reg_name, resolved

    if not raw_val:
        return reg_name, resolved

    # Strip trailing localized MUI resource reference (e.g., ",@C:\Windows\system32\main.cpl,-1021")
    mui_idx = raw_val.find(",@")
    csv_part = raw_val[:mui_idx] if mui_idx >= 0 else raw_val
    parts = csv_part.split(",")
    cursors_dir = windows_dir / "Cursors"

    for idx, slot in enumerate(WINDOWS_SCHEME_SLOTS):
        if idx >= len(parts):
            break
        entry = parts[idx].strip()
        if not entry:
            continue
        expanded = os.path.expandvars(entry)
        p = Path(expanded)
        if not p.is_file() and cursors_dir.is_dir():
            cand = _find_case_insensitive(cursors_dir, p.name)
            if cand:
                p = cand
        if p.is_file():
            resolved[slot] = p
    return reg_name, resolved


# Preferred locales scanned for localized basebrd.dll.mui logon watermarks before dynamic <locale> discovery
PREFERRED_BRANDING_LOCALES: tuple[str, ...] = ("zh-CN", "zh-TW", "en-US", "ja-JP", "ko-KR")
LOCALE_DIR_RE = re.compile(r"^[a-z]{2,3}(?:-[A-Za-z0-9]{2,8})*$", re.IGNORECASE)


def _decode_reg_text(reg_path: Path) -> str:
    raw = reg_path.read_bytes()
    if raw.startswith((b"\xff\xfe", b"\xfe\xff")):
        return raw.decode("utf-16", errors="replace")
    if raw.startswith(b"\xef\xbb\xbf"):
        return raw.decode("utf-8-sig", errors="replace")
    return raw.decode("utf-8", errors="replace")


def parse_cursor_schemes_reg(
    reg_path: Path,
    scheme_name: str,
    cursor_search: list[Path],
) -> tuple[str, dict[str, Path]]:
    """
    Parse a Windows `reg.exe export` file (`cursor-schemes-hklm.reg`) for a requested
    cursor scheme and resolve each slot's cursor filename case-insensitively under `cursor_search`.
    """
    reg_name = normalize_cursor_scheme_name(scheme_name)
    resolved: dict[str, Path] = {}
    if not reg_path.is_file():
        return reg_name, resolved
    try:
        text = _decode_reg_text(reg_path)
    except OSError:
        return reg_name, resolved

    # Reassemble lines split with Windows .reg trailing backslash continuation
    logical_lines: list[str] = []
    buf = ""
    for raw_line in text.splitlines():
        stripped = raw_line.strip()
        if not buf:
            if not stripped or stripped.startswith(";"):
                continue
            if stripped.endswith("\\"):
                buf = stripped[:-1].rstrip()
            else:
                logical_lines.append(stripped)
        else:
            if stripped.endswith("\\"):
                buf += stripped[:-1].rstrip()
            else:
                buf += stripped
                logical_lines.append(buf)
                buf = ""
    if buf:
        logical_lines.append(buf)

    schemes: dict[str, str] = {}
    in_schemes_section = False
    saw_any_section = False
    for line in logical_lines:
        if line.startswith("[") and line.endswith("]"):
            saw_any_section = True
            in_schemes_section = line.lower().rstrip("]").endswith(r"\cursors\schemes")
            continue
        if saw_any_section and not in_schemes_section:
            continue
        m = re.match(r'^"((?:[^"\\]|\\.)*)"\s*=\s*(.+)$', line)
        if not m:
            continue
        key_name = m.group(1).replace(r"\\", "\\").replace(r'\"', '"')
        rhs = m.group(2).strip()
        val_str: str | None = None
        if rhs.lower().startswith("hex(2):"):
            hex_body = rhs.split(":", 1)[1].strip()
            hex_tokens = [tok.strip() for tok in hex_body.split(",") if tok.strip()]
            try:
                raw_bytes = bytes(int(tok, 16) for tok in hex_tokens)
                val_str = raw_bytes.decode("utf-16-le", errors="ignore").rstrip("\x00")
            except ValueError:
                val_str = None
        elif rhs.startswith('"') and rhs.endswith('"') and len(rhs) >= 2:
            val_str = rhs[1:-1].replace(r"\\", "\\").replace(r'\"', '"')
        if val_str:
            schemes[key_name] = val_str

    if not schemes:
        return reg_name, resolved

    raw_val: str | None = None
    target_names = {reg_name.lower(), scheme_name.strip().lower()}
    for k, v in schemes.items():
        if k.lower() in target_names or normalize_cursor_scheme_name(k).lower() == reg_name.lower():
            reg_name = k
            raw_val = v
            break

    if not raw_val:
        return reg_name, resolved

    mui_idx = raw_val.find(",@")
    csv_part = raw_val[:mui_idx] if mui_idx >= 0 else raw_val
    parts = csv_part.split(",")

    for idx, slot in enumerate(WINDOWS_SCHEME_SLOTS):
        if idx >= len(parts):
            break
        entry = parts[idx].strip()
        if not entry:
            continue
        leaf = entry.replace("\\", "/").rsplit("/", 1)[-1].strip()
        if not leaf:
            continue
        for cd in cursor_search:
            if not cd.is_dir():
                continue
            cand = _find_case_insensitive(cd, leaf)
            if cand is not None:
                resolved[slot] = cand
                break

    return reg_name, resolved


def _find_case_insensitive(directory: Path, filename: str) -> Path | None:
    direct = directory / filename
    if direct.is_file():
        return direct
    target_low = filename.lower()
    try:
        for entry in directory.iterdir():
            if entry.name.lower() == target_low and entry.is_file():
                return entry
    except OSError:
        return None
    return None


def _find_file_ci(root: Path, rel_posix: str) -> Path | None:
    """Resolve a multi-segment relative POSIX file path case-insensitively on any filesystem."""
    parts = [p for p in rel_posix.replace("\\", "/").split("/") if p]
    if not parts:
        return None
    parent = _resolve_relative_dir_ci(root, "/".join(parts[:-1])) if len(parts) > 1 else root
    if parent is None:
        return None
    return _find_case_insensitive(parent, parts[-1])


def find_files_ci(
    directory: Path,
    suffixes: tuple[str, ...] | set[str] | list[str],
    recursive: bool = True,
) -> list[Path]:
    """Find files under `directory` matching any extension case-insensitively (.ICO/.TTF/.CUR/.ANI/.BMP/.WAV)."""
    if not directory.is_dir():
        return []
    norm_exts = {s.lower() if s.startswith(".") else f".{s.lower()}" for s in suffixes}
    iterator = directory.rglob("*") if recursive else directory.iterdir()
    matched: list[Path] = []
    try:
        for p in iterator:
            if p.is_file() and p.suffix.lower() in norm_exts:
                matched.append(p)
    except OSError:
        return []
    matched.sort(
        key=lambda p: (
            p.parent.relative_to(directory).as_posix().lower(),
            _natural_sort_key(p),
        )
    )
    return matched


def resolve_binary(name: str, source_dirs: list[Path]) -> Path | None:
    """Resolve .mun first (Win10/11 SystemResources), then full .dll/.exe (Win7 or custom folder)."""
    candidates: list[str] = []
    low = name.lower()
    if low.endswith((".dll", ".exe", ".cpl")):
        candidates.append(f"{name}.mun")
    candidates.append(name)

    for d in source_dirs:
        if not d.exists():
            continue
        for cand in candidates:
            p = _find_case_insensitive(d, cand)
            if p and p.stat().st_size > 12000:
                return p
    # Second pass without size threshold (e.g. small calc.exe stub)
    for d in source_dirs:
        if not d.exists():
            continue
        for cand in candidates:
            p = _find_case_insensitive(d, cand)
            if p:
                return p
    return None


def _write_lf(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(text.replace("\r\n", "\n").encode("utf-8"))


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


def _natural_sort_key(path: Path) -> tuple[Any, ...]:
    parts = re.split(r"(\d+)", path.name.lower())
    return tuple((0, int(tok)) if tok.isdigit() else (1, tok) for tok in parts)


def _find_subdir_case_insensitive(parent: Path, name: str) -> Path | None:
    if not parent.is_dir():
        return None
    direct = parent / name
    if direct.is_dir():
        return direct
    target = name.lower()
    try:
        for child in parent.iterdir():
            if child.is_dir() and child.name.lower() == target:
                return child
    except OSError:
        return None
    return None


def _resolve_relative_dir_ci(root: Path, rel_posix: str) -> Path | None:
    cur = root
    for part in rel_posix.split("/"):
        if not part:
            continue
        nxt = _find_subdir_case_insensitive(cur, part)
        if nxt is None:
            return None
        cur = nxt
    return cur


def extract_logon_brand_png(
    brd_reader: Any,
    out_path: Path,
    brand_ids: tuple[int, ...] = WINDOWS_LOGON_BRAND_IDS,
) -> bool:
    """
    Losslessly extract the white-text transparent Windows 7 logon/lockscreen brand
    watermark (`basebrd.dll` RT_BITMAP `#1120` 438x63 32bpp RGBA, fallback `#120`/`#2120`).
    """
    for brd_id in brand_ids:
        dec = brd_reader.extract_bitmap_png(brd_id)
        if not dec:
            continue
        _bw, _bh, png_bytes = dec
        if not png_bytes.startswith(PNG_MAGIC):
            continue
        out_path.parent.mkdir(parents=True, exist_ok=True)
        out_path.write_bytes(png_bytes)
        return True
    return False


def extract_logon_sprites(
    authui_reader: Any,
    out_dir: Path,
    sprite_map: list[tuple[str, int]] = WINDOWS_LOGON_SPRITE_MAP,
) -> int:
    """
    Losslessly extract all Windows 7 `authui.dll` LogonUI sprites into `out_dir`
    (typically `local-assets/logon/`) strictly per docs/M11_LOGONUI_CONTRACT.md §2.2.
    Decodes 32bpp DIBs as straight alpha and zeros RGB on fully transparent pixels.
    """
    extracted = 0
    for out_name, bmp_id in sprite_map:
        try:
            dec = authui_reader.extract_bitmap_png(
                bmp_id,
                unpremultiply=False,
                clean_zero_alpha=True,
            )
        except TypeError:
            dec = authui_reader.extract_bitmap_png(bmp_id)
        if not dec:
            continue
        _bw, _bh, png_bytes = dec
        if not png_bytes.startswith(PNG_MAGIC):
            continue
        out_dir.mkdir(parents=True, exist_ok=True)
        (out_dir / out_name).write_bytes(png_bytes)
        extracted += 1
    return extracted


def _is_valid_mui_candidate(cand: Path, min_size: int = 12000) -> bool:
    try:
        sz = cand.stat().st_size
        if sz > min_size:
            return True
        if sz >= 64:
            with cand.open("rb") as fh:
                return fh.read(2) == b"MZ"
    except OSError:
        return False
    return False


def resolve_localized_basebrd_mui(
    source_dir: Path | None,
    windows_dir: Path,
    locale: str = "zh-CN",
) -> Path | None:
    """
    Locate a bitmap-bearing localized `basebrd.dll.mui` (e.g. `zh-CN/basebrd.dll.mui`)
    for localized Windows 7 Ultimate lockscreen/logon brand watermarks (`#1120`).
    """
    rel_dirs = (
        f"Windows/Branding/Basebrd/{locale}",
        f"Branding/Basebrd/{locale}",
        f"Basebrd/{locale}",
        locale,
    )
    roots: list[Path] = [source_dir] if source_dir is not None else [windows_dir]
    fallback: Path | None = None
    for root in roots:
        if not root.exists():
            continue
        for rel in rel_dirs:
            sub = _resolve_relative_dir_ci(root, rel)
            if sub is None:
                continue
            cand = _find_case_insensitive(sub, "basebrd.dll.mui")
            if not cand:
                continue
            try:
                if cand.stat().st_size > 12000:
                    return cand
                if fallback is None and _is_valid_mui_candidate(cand, min_size=12000):
                    fallback = cand
            except OSError:
                continue
    return fallback


def discover_localized_basebrd_muis(
    source_dir: Path | None,
    windows_dir: Path,
    preferred_locales: tuple[str, ...] = PREFERRED_BRANDING_LOCALES,
) -> dict[str, Path]:
    """
    Discover localized `basebrd.dll.mui` files across preferred locales
    (`zh-CN`, `zh-TW`, `en-US`, `ja-JP`, `ko-KR`) and any additional `<locale>/basebrd.dll.mui`
    subdirectories present under the source tree.
    """
    discovered: dict[str, Path] = {}
    seen_lower: set[str] = set()

    for loc in preferred_locales:
        cand = resolve_localized_basebrd_mui(source_dir, windows_dir, locale=loc)
        if cand is not None:
            discovered[loc] = cand
            seen_lower.add(loc.lower())

    roots: list[Path] = [source_dir] if source_dir is not None else [windows_dir]
    base_rel_dirs = ("Windows/Branding/Basebrd", "Branding/Basebrd", "Basebrd", "")
    for root in roots:
        if not root.is_dir():
            continue
        for rel in base_rel_dirs:
            parent = _resolve_relative_dir_ci(root, rel) if rel else root
            if parent is None or not parent.is_dir():
                continue
            try:
                children = sorted((c for c in parent.iterdir() if c.is_dir()), key=lambda p: p.name.lower())
            except OSError:
                continue
            for child in children:
                loc_name = child.name
                loc_low = loc_name.lower()
                if loc_low in seen_lower or not LOCALE_DIR_RE.match(loc_name):
                    continue
                cand = _find_case_insensitive(child, "basebrd.dll.mui")
                if cand is not None and _is_valid_mui_candidate(cand, min_size=12000):
                    discovered[loc_name] = cand
                    seen_lower.add(loc_low)

    return discovered


def _copy_theme_wallpaper_dir(src_dir: Path, dst_dir: Path) -> int:
    img_files = find_files_ci(src_dir, (".jpg", ".jpeg", ".png", ".bmp"), recursive=False)
    if not img_files:
        return 0
    if dst_dir.exists():
        _rmtree_force(dst_dir)
    dst_dir.mkdir(parents=True, exist_ok=True)
    copied = 0
    for img_path in img_files:
        ext = img_path.suffix.lower()
        if ext == ".bmp":
            dec = decode_bmp_file_to_rgba(img_path)
            if dec:
                bw, bh, brows = dec
                (dst_dir / f"{img_path.stem}.png").write_bytes(encode_rgba_png(bw, bh, brows))
                copied += 1
        else:
            dst_file = dst_dir / img_path.name
            shutil.copy2(img_path, dst_file)
            _make_writable(dst_file)
            copied += 1
    return copied


def extract_theme_wallpapers(source_dir: Path, wallpapers_out: Path) -> dict[str, int]:
    """
    Batch-extract all 7 frozen Windows 7 Aero theme wallpaper groups (including MCT-CN China)
    plus any additional regional `MCT-*` or `Web/Wallpaper/<Theme>` groups into
    `<wallpapers_out>/themes/<theme_id>/`.
    """
    themes_root = wallpapers_out / "themes"
    counts: dict[str, int] = {}
    visited_dirs: set[Path] = set()

    for theme_id, rel_candidates in WINDOWS_THEME_WALLPAPER_MAP:
        src_dir = None
        for rel_cand in rel_candidates:
            resolved = _resolve_relative_dir_ci(source_dir, rel_cand)
            if resolved is not None:
                src_dir = resolved
                break
        if src_dir is None:
            continue
        visited_dirs.add(src_dir.resolve())
        copied = _copy_theme_wallpaper_dir(src_dir, themes_root / theme_id)
        if copied > 0:
            counts[theme_id] = copied

    # Generalized regional MCT-* wallpaper discovery (e.g. MCT-JP, MCT-US, MCT-GB, MCT-DE, MCT-TW, MCT-KR)
    for mct_rel in ("Windows/Globalization/MCT", "Globalization/MCT"):
        mct_root = _resolve_relative_dir_ci(source_dir, mct_rel)
        if mct_root is None or not mct_root.is_dir():
            continue
        try:
            mct_children = sorted((c for c in mct_root.iterdir() if c.is_dir()), key=lambda p: p.name.lower())
        except OSError:
            continue
        for mct_child in mct_children:
            wp_dir = _find_subdir_case_insensitive(mct_child, "Wallpaper")
            if wp_dir is None:
                continue
            wp_resolved = wp_dir.resolve()
            if wp_resolved in visited_dirs:
                continue
            visited_dirs.add(wp_resolved)
            theme_slug = re.sub(r"[^a-z0-9_-]+", "-", mct_child.name.lower()).strip("-")
            if not theme_slug or theme_slug in counts:
                continue
            copied = _copy_theme_wallpaper_dir(wp_dir, themes_root / theme_slug)
            if copied > 0:
                counts[theme_slug] = copied

    # Generalized additional Web/Wallpaper/<Theme> subdirectory discovery
    for wp_rel in ("Windows/Web/Wallpaper", "Web/Wallpaper"):
        wp_root = _resolve_relative_dir_ci(source_dir, wp_rel)
        if wp_root is None or not wp_root.is_dir():
            continue
        try:
            wp_children = sorted((c for c in wp_root.iterdir() if c.is_dir()), key=lambda p: p.name.lower())
        except OSError:
            continue
        for wp_child in wp_children:
            child_resolved = wp_child.resolve()
            if child_resolved in visited_dirs:
                continue
            visited_dirs.add(child_resolved)
            theme_slug = re.sub(r"[^a-z0-9_-]+", "-", wp_child.name.lower()).strip("-")
            if not theme_slug or theme_slug in counts:
                continue
            copied = _copy_theme_wallpaper_dir(wp_child, themes_root / theme_slug)
            if copied > 0:
                counts[theme_slug] = copied

    return counts


def extract_theme_sound_schemes(media_src: Path, sounds_out_root: Path) -> dict[str, int]:
    """
    Batch-convert all 6 additional Windows 7 theme sound scheme subdirectories under
    `Windows/Media/<Scheme>` into Freedesktop-compliant `<sounds_out_root>/Aero7-Sounds-<Scheme>/`
    directories with LF `index.theme` (`Inherits=Aero7-Sounds,freedesktop`) and XDG `stereo/*.wav`.
    """
    counts: dict[str, int] = {}
    if not media_src.is_dir():
        return counts

    combined_map = WINDOWS_SOUND_MAP + WINDOWS_EXTRA_SCHEME_SOUND_MAP
    for scheme_name, subdir_name, comment in WINDOWS_THEME_SOUND_SCHEMES:
        sub_src = _find_subdir_case_insensitive(media_src, subdir_name)
        if sub_src is None:
            continue

        scheme_root = sounds_out_root / scheme_name
        stereo_dir = scheme_root / "stereo"
        written = 0
        temp_entries: list[tuple[str, Path]] = []
        for xdg_id, wav_name in combined_map:
            src_wav = _find_case_insensitive(sub_src, wav_name)
            if src_wav is not None:
                temp_entries.append((xdg_id, src_wav))

        if not temp_entries:
            continue

        if scheme_root.exists():
            _rmtree_force(scheme_root)
        stereo_dir.mkdir(parents=True, exist_ok=True)
        for xdg_id, src_wav in temp_entries:
            shutil.copy2(src_wav, stereo_dir / f"{xdg_id}.wav")
            written += 1

        _write_lf(
            scheme_root / "index.theme",
            "[Sound Theme]\n"
            f"Name={scheme_name}\n"
            f"Comment={comment}\n"
            "Inherits=Aero7-Sounds,freedesktop\n"
            "Directories=stereo\n\n"
            "[stereo]\n"
            "OutputProfile=stereo\n",
        )
        counts[scheme_name] = written
    return counts


def convert_windows_assets(
    source_dir: Path | None,
    windows_dir: Path,
    out_dir: Path,
    include_icons: bool = True,
    include_ui: bool = True,
    include_cursors: bool = True,
    cursor_scheme: str = "Windows Aero L",
    inspect_dir: Path | None = None,
) -> dict[str, Any]:
    manifest = json.loads(MANIFEST_PATH.read_text(encoding="utf-8"))
    aliases_by_cat = manifest.get("aliases", {})
    cursor_aliases = manifest.get("cursor_aliases", {})

    search_dirs: list[Path] = []
    if source_dir:
        search_dirs.append(source_dir)
        for rel_sub in (
            "SystemResources",
            "System32",
            "Windows/SystemResources",
            "Windows/System32",
            "Windows/Branding/Basebrd",
            "Branding/Basebrd",
            "Windows/Resources/Themes/Aero",
            "Resources/Themes/Aero",
            "Windows",
            "Internet Explorer",
            "Program Files/Internet Explorer",
            "Program Files/Windows Photo Viewer",
            "Program Files/Windows Sidebar",
            "Program Files/Windows Media Player",
            "Program Files/Windows NT/Accessories",
        ):
            resolved_sub = _resolve_relative_dir_ci(source_dir, rel_sub)
            search_dirs.append(resolved_sub if resolved_sub is not None else (source_dir / Path(*rel_sub.split("/"))))
    else:
        search_dirs.extend([
            windows_dir / "SystemResources",
            windows_dir / "System32",
            windows_dir / "Branding" / "Basebrd",
            windows_dir / "Resources" / "Themes" / "Aero",
            windows_dir,
            windows_dir.parent / "Program Files" / "Internet Explorer",
            windows_dir.parent / "Program Files" / "Windows Photo Viewer",
            windows_dir.parent / "Program Files" / "Windows Sidebar",
            windows_dir.parent / "Program Files" / "Windows Media Player",
        ])

    reader_cache: dict[Path, PEResourceReader] = {}

    def get_reader(bin_name: str) -> PEResourceReader | None:
        p = resolve_binary(bin_name, search_dirs)
        if not p:
            return None
        if p not in reader_cache:
            reader_cache[p] = PEResourceReader(p)
        return reader_cache[p]

    extracted_icons = 0
    written_files = 0
    extracted_ui_bitmaps = 0
    extracted_logon_sprites = 0
    extracted_wallpapers = 0
    extracted_theme_wallpapers: dict[str, int] = {}
    extracted_logon_brand = False
    extracted_logon_brand_zh = False
    extracted_logon_brands: list[str] = []
    extracted_fonts = 0
    extracted_sounds = 0
    extracted_theme_sounds: dict[str, int] = {}
    extracted_avatars = 0
    missing: list[str] = []

    icon_out_root = out_dir / "icons" / "Aero7-Glass"
    if include_icons:
        if icon_out_root.exists():
            _rmtree_force(icon_out_root)
        icon_out_root.mkdir(parents=True, exist_ok=True)

        if inspect_dir:
            inspect_dir.mkdir(parents=True, exist_ok=True)

        for cat, name, candidates in WINDOWS_ICON_MAP:
            frames: dict[int, bytes] = {}
            used_desc = ""
            for bin_name, grp_id in candidates:
                reader = get_reader(bin_name)
                if not reader:
                    continue
                frames = reader.extract_group_pngs(grp_id)
                if not frames and bin_name.lower().endswith(".exe") and grp_id is not None:
                    frames = reader.extract_group_pngs(None)
                if frames:
                    used_desc = f"{reader.path.name}#{grp_id}"
                    break
            if not frames:
                cands_str = ", ".join(f"{b}#{g}" for b, g in candidates)
                missing.append(f"{cat}/{name} (none found among: {cands_str})")
                continue

            extracted_icons += 1
            all_names = [name] + [a for a in aliases_by_cat.get(cat, {}).get(name, []) if a != name]

            # Save largest frame to inspect_dir if requested
            if inspect_dir:
                max_sz = max(frames.keys())
                slug = used_desc.replace(".", "_").replace("#", "_id")
                (inspect_dir / f"{cat}__{name}__{slug}_{max_sz}.png").write_bytes(frames[max_sz])

            # Write every extracted target size (plus ensure 256/48/32/16 coverage)
            for sz, png_bytes in frames.items():
                if sz not in TARGET_ICON_SIZES:
                    continue
                sz_dir = icon_out_root / f"{sz}x{sz}" / cat
                sz_dir.mkdir(parents=True, exist_ok=True)
                for target_name in all_names:
                    (sz_dir / f"{target_name}.png").write_bytes(png_bytes)
                    written_files += 1

            # If an icon has no 256px frame (rare), copy its largest available frame into 256x256
            if 256 not in frames:
                max_sz = max(frames.keys())
                sz_dir = icon_out_root / "256x256" / cat
                sz_dir.mkdir(parents=True, exist_ok=True)
                for target_name in all_names:
                    (sz_dir / f"{target_name}.png").write_bytes(frames[max_sz])
                    written_files += 1

        # Also support loose .ico/.ICO overrides if user placed any in <source_dir>/ico/
        ico_override_dir = _find_subdir_case_insensitive(source_dir, "ico") if source_dir else None
        if ico_override_dir is not None:
            for ico_file in find_files_ci(ico_override_dir, (".ico",), recursive=True):
                rel = ico_file.relative_to(ico_override_dir)
                cat = rel.parts[0] if len(rel.parts) > 1 else "places"
                name = ico_file.stem
                frames = extract_ico_file_pngs(ico_file)
                for sz, png_bytes in frames.items():
                    if sz not in TARGET_ICON_SIZES:
                        continue
                    sz_dir = icon_out_root / f"{sz}x{sz}" / cat
                    sz_dir.mkdir(parents=True, exist_ok=True)
                    (sz_dir / f"{name}.png").write_bytes(png_bytes)
                    written_files += 1

    # Extract authentic Windows 7 Aero Navigation Bar bitmaps from ExplorerFrame.dll(.mun)
    if include_ui:
        # Clean managed output directories before regenerating so partial re-runs leave zero stale files
        for managed_sub in ("ui", "tray", "logon", "dwm"):
            managed_dir = out_dir / managed_sub
            if managed_dir.exists():
                _rmtree_force(managed_dir)
        if source_dir is not None:
            fonts_managed = out_dir / "fonts"
            if fonts_managed.exists():
                _rmtree_force(fonts_managed)

        nav_out = out_dir / "ui" / "nav-bar"
        for out_name, bin_name, bmp_id in WINDOWS_NAV_BITMAP_MAP:
            reader = get_reader(bin_name)
            if not reader:
                missing.append(f"ui/nav-bar/{out_name} (binary not found: {bin_name})")
                continue
            decoded = reader.extract_bitmap_png(bmp_id)
            if not decoded:
                missing.append(f"ui/nav-bar/{out_name} ({reader.path.name} RT_BITMAP={bmp_id} empty)")
                continue
            _bw, _bh, png_bytes = decoded
            nav_out.mkdir(parents=True, exist_ok=True)
            (nav_out / out_name).write_bytes(png_bytes)
            extracted_ui_bitmaps += 1

        # Also slice authentic Windows 7 Address Bar & Search Box 16x16 icons from ExplorerFrame.dll(.mun)
        for icon_name, bin_name, bmp_id, slot_idx, total_slots, magenta_key in WINDOWS_EXPLORER_BAR_SLICES:
            reader = get_reader(bin_name)
            if not reader:
                continue
            decoded = reader.extract_bitmap_png(bmp_id)
            if not decoded:
                continue
            _bw, _bh, png_bytes = decoded
            rgba = decode_png_to_rgba(png_bytes)
            if not rgba:
                continue
            iw, ih, irows = rgba
            slot_w = iw // total_slots
            if slot_w <= 0 or (slot_idx + 1) * slot_w > iw:
                continue
            sub_rows: list[bytes] = []
            for y in range(ih):
                row = bytearray(slot_w * 4)
                for x in range(slot_w):
                    off = (slot_idx * slot_w + x) * 4
                    r, g, b, a = irows[y][off : off + 4]
                    if magenta_key and r == 255 and g == 0 and b == 255:
                        r = g = b = a = 0
                    row[x * 4 : x * 4 + 4] = bytes((r, g, b, a))
                sub_rows.append(bytes(row))
            out_png_16 = encode_rgba_png(slot_w, ih, sub_rows)
            dir16 = icon_out_root / f"{slot_w}x{ih}" / "actions"
            dir16.mkdir(parents=True, exist_ok=True)
            (dir16 / f"{icon_name}.png").write_bytes(out_png_16)
            # Also save crisp 2x integer-upscaled copy for 32x32 HiDPI displays
            rows_2x: list[bytes] = []
            for y in range(ih):
                row2 = bytearray(slot_w * 2 * 4)
                for x in range(slot_w):
                    px = sub_rows[y][x * 4 : x * 4 + 4]
                    row2[(x * 2) * 4 : (x * 2 + 1) * 4] = px
                    row2[(x * 2 + 1) * 4 : (x * 2 + 2) * 4] = px
                b2 = bytes(row2)
                rows_2x.append(b2)
                rows_2x.append(b2)
            out_png_32 = encode_rgba_png(slot_w * 2, ih * 2, rows_2x)
            dir32 = icon_out_root / f"{slot_w * 2}x{ih * 2}" / "actions"
            dir32.mkdir(parents=True, exist_ok=True)
            (dir32 / f"{icon_name}.png").write_bytes(out_png_32)
            extracted_ui_bitmaps += 1

        # Extract authentic Windows 7 white system tray PNGs (Action Center Flag, Network, Volume) + Flip 3D icon
        tray_out = out_dir / "tray"
        for tray_stem, candidates, sz_1x, sz_2x in WINDOWS_TRAY_ICON_MAP:
            frames = {}
            for bin_name, grp_id in candidates:
                reader = get_reader(bin_name)
                if not reader:
                    continue
                frames = reader.extract_group_pngs(grp_id)
                if frames:
                    break
            if not frames:
                cands_str = ", ".join(f"{b}#{g}" for b, g in candidates)
                missing.append(f"tray/{tray_stem}.png (none found among: {cands_str})")
                continue
            tray_out.mkdir(parents=True, exist_ok=True)
            pick_1x = sz_1x if sz_1x in frames else min(frames.keys(), key=lambda s: abs(s - sz_1x))
            (tray_out / f"{tray_stem}.png").write_bytes(frames[pick_1x])
            pick_2x = sz_2x if sz_2x in frames else max(frames.keys())
            if pick_2x >= sz_2x or pick_2x > pick_1x:
                (tray_out / f"{tray_stem}@2x.png").write_bytes(frames[pick_2x])
            extracted_ui_bitmaps += 1

        # Extract native Windows 7 Start Orb 3-state vertical strip (prefer HiDPI 106x106 #6804/#6808/#6812)
        # AND Start Menu crystal glass avatar frame (#7016) + default Win7 orange daisy user portrait (user.bmp)
        exp_reader = get_reader("explorer.exe")
        orb_out = out_dir / "start-orb"
        if exp_reader:
            for orb_bmp_id in (6804, 6808, 6812, 6803, 6807, 6802, 6806, 6801, 6805):
                orb_dec = exp_reader.extract_bitmap_png(orb_bmp_id)
                if not orb_dec:
                    continue
                obw, obh, opng = orb_dec
                orgba = decode_png_to_rgba(opng)
                if not orgba or obh < obw * 3:
                    continue
                ow, oh, orows = orgba
                frame_h = oh // 3
                orb_out.mkdir(parents=True, exist_ok=True)
                for st_idx, st_name in enumerate(("normal", "hover", "active")):
                    sl = orows[st_idx * frame_h : (st_idx + 1) * frame_h]
                    orb_png = encode_rgba_png(ow, frame_h, sl)
                    (orb_out / f"start-orb-{st_name}.png").write_bytes(orb_png)
                    dwm_out = out_dir / "dwm"
                    dwm_out.mkdir(parents=True, exist_ok=True)
                    (dwm_out / f"start-orb-{st_name}.png").write_bytes(orb_png)
                    extracted_ui_bitmaps += 1
                break

        # Extract optional local BYOA DWM screen-space glass reflection map from aero.msstyles STREAM #971
        # (crops the organic 60-deg diagonal reflection region and normalizes alpha to 0..255 for aero7-dwm)
        ms_reader = get_reader("aero.msstyles")
        if ms_reader:
            stream_png = ms_reader.extract_named_resource("STREAM", 971)
            if stream_png and stream_png[:8] == b"\x89PNG\r\n\x1a\n":
                s_rgba = decode_png_to_rgba(stream_png)
                if s_rgba:
                    sw, sh, srows = s_rgba
                    rx0, ry0 = 555, 0
                    rx1, ry1 = min(sw, 1357), min(sh, 604)
                    if rx1 > rx0 + 128 and ry1 > ry0 + 128:
                        rw = rx1 - rx0
                        rh = ry1 - ry0
                        max_a = 1
                        for y in range(ry0, ry1):
                            row = srows[y]
                            for x in range(rx0, rx1):
                                av = row[x * 4 + 3]
                                if av > max_a:
                                    max_a = av
                        norm_rows: list[bytes] = []
                        for y in range(ry0, ry1):
                            src_row = srows[y]
                            out_row = bytearray(rw * 4)
                            for x in range(rw):
                                off = (rx0 + x) * 4
                                r, g, b, a = src_row[off : off + 4]
                                na = min(255, (a * 255 + max_a // 2) // max_a) if a > 0 else 0
                                dst_off = x * 4
                                out_row[dst_off] = r
                                out_row[dst_off + 1] = g
                                out_row[dst_off + 2] = b
                                out_row[dst_off + 3] = na
                            norm_rows.append(bytes(out_row))
                        dwm_out = out_dir / "dwm"
                        dwm_out.mkdir(parents=True, exist_ok=True)
                        (dwm_out / "reflection.png").write_bytes(encode_rgba_png(rw, rh, norm_rows))
                        extracted_ui_bitmaps += 1

            # Start Menu floating crystal avatar frame (explorer.exe RT_BITMAP #7016 128x128 -> #7015/#7014/#7013)
            frame_rgba: tuple[int, int, list[bytes]] | None = None
            for frm_id in (7016, 7015, 7014, 7013):
                frm_dec = exp_reader.extract_bitmap_png(frm_id)
                if frm_dec:
                    orb_out.mkdir(parents=True, exist_ok=True)
                    (orb_out / "user-avatar-frame.png").write_bytes(frm_dec[2])
                    frame_rgba = decode_png_to_rgba(frm_dec[2])
                    extracted_ui_bitmaps += 1
                    break

            # Default Windows 7 User Account Picture (orange gerbera daisy: user.bmp)
            avatar_cands: list[Path] = []
            if source_dir:
                for av_rel in (
                    "ProgramData/Microsoft/User Account Pictures/user.bmp",
                    "User Account Pictures/user.bmp",
                ):
                    av_found = _find_file_ci(source_dir, av_rel)
                    if av_found is not None:
                        avatar_cands.append(av_found)
            else:
                avatar_cands.append(Path("C:/ProgramData/Microsoft/User Account Pictures/user.bmp"))

            for av_path in avatar_cands:
                if av_path.is_file():
                    av_dec = decode_bmp_file_to_rgba(av_path)
                    if av_dec:
                        aw, ah, arows = av_dec
                        orb_out.mkdir(parents=True, exist_ok=True)
                        (orb_out / "user-avatar.png").write_bytes(encode_rgba_png(aw, ah, arows))
                        extracted_ui_bitmaps += 1
                        if frame_rgba:
                            fw, fh, frows = frame_rgba
                            # Win7 Start Menu avatar window occupies exact inner 3/4 square centered at (w/8, h/8)
                            inner_w = (fw * 3) // 4
                            inner_h = (fh * 3) // 4
                            pad_x = fw // 8
                            pad_y = fh // 8
                            resized_av = resize_rgba_bilinear(aw, ah, arows, inner_w, inner_h)
                            canvas = [bytes(fw * 4) for _ in range(fh)]
                            with_av = composite_rgba_over(fw, fh, canvas, inner_w, inner_h, resized_av, pad_x, pad_y)
                            final_tile = composite_rgba_over(fw, fh, with_av, fw, fh, frows, 0, 0)
                            (orb_out / "start-user-tile.png").write_bytes(encode_rgba_png(fw, fh, final_tile))
                            extracted_ui_bitmaps += 1
                    break

        # Extract full Windows 7 User Account Pictures library -> local-assets/avatars/*.png
        avatar_dir_cands: list[Path] = []
        if source_dir:
            for av_dir_rel in (
                "ProgramData/Microsoft/User Account Pictures",
                "User Account Pictures",
            ):
                resolved_av = _resolve_relative_dir_ci(source_dir, av_dir_rel)
                if resolved_av is not None:
                    avatar_dir_cands.append(resolved_av)
        else:
            avatar_dir_cands.append(Path("C:/ProgramData/Microsoft/User Account Pictures"))

        avatar_src_root = next((d for d in avatar_dir_cands if d.is_dir()), None)
        if avatar_src_root is not None:
            avatars_out = out_dir / "avatars"
            if avatars_out.exists():
                _rmtree_force(avatars_out)
            avatars_out.mkdir(parents=True, exist_ok=True)

            def _avatar_sort_key(p: Path) -> tuple[Any, ...]:
                parts = re.split(r"(\d+)", p.stem.lower())
                return tuple((0, int(tok)) if tok.isdigit() else (1, tok) for tok in parts)

            seen_avatar_stems: set[str] = set()
            for img_path in sorted((p for p in avatar_src_root.rglob("*") if p.is_file()), key=_avatar_sort_key):
                ext = img_path.suffix.lower()
                if ext not in (".bmp", ".png", ".jpg", ".jpeg"):
                    continue
                stem = img_path.stem.lower()
                if stem in seen_avatar_stems:
                    rel_slug = "_".join(img_path.relative_to(avatar_src_root).with_suffix("").parts).lower()
                    stem = re.sub(r"[^a-z0-9_-]+", "-", rel_slug).strip("-") or stem
                seen_avatar_stems.add(stem)
                dst_png = avatars_out / f"{stem}.png"
                if ext == ".bmp":
                    av_dec = decode_bmp_file_to_rgba(img_path)
                    if av_dec:
                        aw, ah, arows = av_dec
                        dst_png.write_bytes(encode_rgba_png(aw, ah, arows))
                        extracted_avatars += 1
                    else:
                        missing.append(f"avatars/{stem}.png (failed to decode {img_path.name})")
                elif ext == ".png":
                    shutil.copy2(img_path, dst_png)
                    extracted_avatars += 1
                else:
                    if convert_jpeg_bytes_to_png(img_path.read_bytes(), dst_png):
                        extracted_avatars += 1
                    else:
                        missing.append(f"avatars/{stem}.png (failed to convert {img_path.name})")

        # Extract authentic Windows 7 Photo Viewer 4-state glass toolbar sprites from PhotoViewer.dll
        pv_reader = get_reader("PhotoViewer.dll")
        if pv_reader:
            pv_out = out_dir / "ui" / "photoviewer"
            for out_name, res_ids in WINDOWS_PHOTOVIEWER_SPRITE_MAP:
                for rid in res_ids:
                    blob = pv_reader.extract_named_resource("PNG", rid)
                    if blob and blob[:8] == PNG_MAGIC:
                        pv_out.mkdir(parents=True, exist_ok=True)
                        (pv_out / out_name).write_bytes(blob)
                        extracted_ui_bitmaps += 1
                        break

        # Extract authentic Windows 7 Ultimate branding banner from basebrd.dll
        # -> local-assets/ui/branding/shutdown-banner.png (highest-res light-bg #2121 687x108,
        # exterior white un-matted to clean alpha so it blends seamlessly over #F0F0F0 & #FFFFFF)
        brd_reader = get_reader("basebrd.dll")
        if brd_reader:
            brd_out = out_dir / "ui" / "branding"
            for brd_id in WINDOWS_BRANDING_BANNER_IDS:
                brd_dec = brd_reader.extract_bitmap_png(brd_id)
                if not brd_dec:
                    continue
                _bw, _bh, bpng = brd_dec
                brgba = decode_png_to_rgba(bpng)
                if not brgba:
                    continue
                rw, rh, rrows = brgba
                has_native_alpha = any(
                    row[x * 4 + 3] < 255
                    for row in rrows
                    for x in range(rw)
                )
                if not has_native_alpha:
                    rrows = unmatte_white_background_rgba(rw, rh, rrows)
                    bpng = encode_rgba_png(rw, rh, rrows)
                brd_out.mkdir(parents=True, exist_ok=True)
                (brd_out / "shutdown-banner.png").write_bytes(bpng)
                extracted_ui_bitmaps += 1
                break

            # Extract authentic Windows 7 Ultimate lockscreen/logon white-text transparent watermark
            # (`basebrd.dll` RT_BITMAP #1120 438x63 32bpp RGBA, fallback #120 / #2120)
            if extract_logon_brand_png(brd_reader, out_dir / "wallpapers" / "aero7-logon-brand.png"):
                extracted_logon_brand = True
                extracted_ui_bitmaps += 1

        # Discover localized basebrd.dll.mui across zh-CN, zh-TW, en-US, ja-JP, ko-KR, and any <locale>/basebrd.dll.mui
        localized_muis = discover_localized_basebrd_muis(source_dir, windows_dir)
        for loc_code, mui_path in localized_muis.items():
            if mui_path not in reader_cache:
                reader_cache[mui_path] = PEResourceReader(mui_path)
            loc_brd_reader = reader_cache[mui_path]
            loc_low = loc_code.lower()
            loc_extracted = False

            if loc_low == "zh-cn" or (loc_low.startswith("zh-") and not extracted_logon_brand_zh):
                if extract_logon_brand_png(loc_brd_reader, out_dir / "wallpapers" / "aero7-logon-brand-zh.png"):
                    extracted_logon_brand_zh = True
                    extracted_ui_bitmaps += 1
                    loc_extracted = True
            if loc_low != "zh-cn":
                if extract_logon_brand_png(loc_brd_reader, out_dir / "wallpapers" / f"aero7-logon-brand-{loc_low}.png"):
                    extracted_ui_bitmaps += 1
                    loc_extracted = True

            if not extracted_logon_brand and (loc_low == "en-us" or loc_extracted):
                if extract_logon_brand_png(loc_brd_reader, out_dir / "wallpapers" / "aero7-logon-brand.png"):
                    extracted_logon_brand = True
                    extracted_ui_bitmaps += 1
                    loc_extracted = True

            if loc_extracted:
                extracted_logon_brands.append(loc_code)

        # Extract full Windows 7 LogonUI / AuthUI sprite suite from authui.dll -> local-assets/logon/
        authui_reader = get_reader("authui.dll")
        if authui_reader:
            extracted_logon_sprites = extract_logon_sprites(authui_reader, out_dir / "logon")
            extracted_ui_bitmaps += extracted_logon_sprites

        # Extract authentic Windows 7 Ultimate Desktop Wallpaper (img0.jpg) & Logon Background
        wp_out = out_dir / "wallpapers"
        desk_cands: list[Path] = []
        if source_dir:
            for desk_rel in (
                "Windows/Web/Wallpaper/Windows/img0.jpg",
                "Web/Wallpaper/Windows/img0.jpg",
            ):
                desk_found = _find_file_ci(source_dir, desk_rel)
                if desk_found is not None:
                    desk_cands.append(desk_found)
        for wp_src in desk_cands:
            if wp_src.is_file():
                if convert_jpeg_bytes_to_png(wp_src.read_bytes(), wp_out / "aero7-desktop.png"):
                    extracted_wallpapers += 1
                break

        # Batch-extract all 7 Win7 Aero theme wallpaper groups (+ regional MCT-* & custom theme dirs)
        if source_dir:
            extracted_theme_wallpapers = extract_theme_wallpapers(source_dir, wp_out)
            extracted_wallpapers += sum(extracted_theme_wallpapers.values())

        im_reader = get_reader("imageres.dll")
        if im_reader:
            # Extract imageres.dll icon #84 (yellow warning triangle used by authui.dll UIFILE #12400 CapsLockWarning)
            warn_grp = im_reader.extract_group_pngs(84)
            if isinstance(warn_grp, dict):
                warn_png = warn_grp.get(32) or warn_grp.get(24) or warn_grp.get(16) or warn_grp.get(48)
                if warn_png:
                    logon_out = out_dir / "logon"
                    logon_out.mkdir(parents=True, exist_ok=True)
                    (logon_out / "glyph-warning.png").write_bytes(warn_png)
                    extracted_logon_sprites += 1
                    extracted_ui_bitmaps += 1

        # Logon background priority in --source mode:
        #   1. Explicit OEM custom override: oobe/info/backgrounds/backgroundDefault.{jpg,jpeg,png,bmp}
        #   2. HiDPI imageres.dll IMAGE #5036/#5034/#5035/#5031 (1920x1200 aurora)
        #   3. Fallback oobe/background.bmp
        extracted_logon_bg = False
        if source_dir is not None:
            for bg_rel in (
                "Windows/System32/oobe/info/backgrounds/backgroundDefault.png",
                "System32/oobe/info/backgrounds/backgroundDefault.png",
                "oobe/info/backgrounds/backgroundDefault.png",
                "Windows/System32/oobe/info/backgrounds/backgroundDefault.jpg",
                "System32/oobe/info/backgrounds/backgroundDefault.jpg",
                "oobe/info/backgrounds/backgroundDefault.jpg",
                "Windows/System32/oobe/info/backgrounds/backgroundDefault.jpeg",
                "System32/oobe/info/backgrounds/backgroundDefault.jpeg",
                "oobe/info/backgrounds/backgroundDefault.jpeg",
                "Windows/System32/oobe/info/backgrounds/backgroundDefault.bmp",
                "System32/oobe/info/backgrounds/backgroundDefault.bmp",
                "oobe/info/backgrounds/backgroundDefault.bmp",
            ):
                oem_bg = _find_file_ci(source_dir, bg_rel)
                if oem_bg is None:
                    continue
                ext = oem_bg.suffix.lower()
                if ext == ".png":
                    wp_out.mkdir(parents=True, exist_ok=True)
                    shutil.copy2(oem_bg, wp_out / "aero7-logon.png")
                    _make_writable(wp_out / "aero7-logon.png")
                    extracted_logon_bg = True
                elif ext == ".bmp":
                    dec_bg = decode_bmp_file_to_rgba(oem_bg)
                    if dec_bg:
                        bw, bh, brows = dec_bg
                        wp_out.mkdir(parents=True, exist_ok=True)
                        (wp_out / "aero7-logon.png").write_bytes(encode_rgba_png(bw, bh, brows))
                        extracted_logon_bg = True
                else:
                    if convert_jpeg_bytes_to_png(oem_bg.read_bytes(), wp_out / "aero7-logon.png"):
                        extracted_logon_bg = True
                if extracted_logon_bg:
                    extracted_wallpapers += 1
                    break

        if not extracted_logon_bg and im_reader and source_dir is not None:
            for logon_id in (5036, 5034, 5035, 5031):
                jpg_blob = im_reader.extract_named_resource("IMAGE", logon_id)
                if jpg_blob and jpg_blob[:3] == b"\xff\xd8\xff":
                    if convert_jpeg_bytes_to_png(jpg_blob, wp_out / "aero7-logon.png"):
                        extracted_wallpapers += 1
                        extracted_logon_bg = True
                    break

        if not extracted_logon_bg and source_dir is not None:
            for oobe_bmp_rel in (
                "Windows/System32/oobe/background.bmp",
                "System32/oobe/background.bmp",
                "oobe/background.bmp",
            ):
                oobe_bmp = _find_file_ci(source_dir, oobe_bmp_rel)
                if oobe_bmp is None:
                    continue
                dec_bg = decode_bmp_file_to_rgba(oobe_bmp)
                if dec_bg:
                    bw, bh, brows = dec_bg
                    wp_out.mkdir(parents=True, exist_ok=True)
                    (wp_out / "aero7-logon.png").write_bytes(encode_rgba_png(bw, bh, brows))
                    extracted_wallpapers += 1
                    extracted_logon_bg = True
                    break

        # Copy native Windows 7 UI font families (Segoe UI, Microsoft YaHei, Consolas, SimSun; .ttf/.ttc)
        if source_dir:
            fonts_src = (
                _resolve_relative_dir_ci(source_dir, "Windows/Fonts")
                or _resolve_relative_dir_ci(source_dir, "Fonts")
            )
            if fonts_src is not None and fonts_src.is_dir():
                font_files = find_files_ci(fonts_src, (".ttf", ".ttc"), recursive=False)
                if font_files:
                    fonts_out = out_dir / "fonts"
                    fonts_out.mkdir(parents=True, exist_ok=True)
                    for fpath in font_files:
                        dst_font = fonts_out / fpath.name.lower()
                        shutil.copy2(fpath, dst_font)
                        _make_writable(dst_font)
                        extracted_fonts += 1

        # Build Freedesktop XDG Sound Theme (Aero7-Sounds) from Windows/Media/*.wav + imageres.dll WAVE #5080 startup chime
        if source_dir:
            media_src = (
                _resolve_relative_dir_ci(source_dir, "Windows/Media")
                or _resolve_relative_dir_ci(source_dir, "Media")
            )
            sound_theme_root = out_dir / "sounds" / "Aero7-Sounds"
            stereo_dir = sound_theme_root / "stereo"
            if (media_src is not None and media_src.is_dir()) or im_reader is not None:
                if sound_theme_root.exists():
                    _rmtree_force(sound_theme_root)
                if im_reader is not None:
                    startup_wav = im_reader.extract_named_resource("WAVE", 5080)
                    if startup_wav and startup_wav[:4] == b"RIFF":
                        stereo_dir.mkdir(parents=True, exist_ok=True)
                        (stereo_dir / "system-ready.wav").write_bytes(startup_wav)
                        (stereo_dir / "service-login.wav").write_bytes(startup_wav)
                        extracted_sounds += 2
                if media_src is not None and media_src.is_dir():
                    for xdg_id, wav_name in WINDOWS_SOUND_MAP:
                        src_wav = _find_case_insensitive(media_src, wav_name)
                        if src_wav:
                            stereo_dir.mkdir(parents=True, exist_ok=True)
                            shutil.copy2(src_wav, stereo_dir / f"{xdg_id}.wav")
                            extracted_sounds += 1
                if extracted_sounds > 0:
                    _write_lf(
                        sound_theme_root / "index.theme",
                        "[Sound Theme]\n"
                        "Name=Aero7-Sounds\n"
                        "Comment=Windows 7 Aero system sounds & startup chime\n"
                        "Inherits=freedesktop\n"
                        "Directories=stereo\n\n"
                        "[stereo]\n"
                        "OutputProfile=stereo\n",
                    )
                if media_src is not None and media_src.is_dir():
                    extracted_theme_sounds = extract_theme_sound_schemes(media_src, out_dir / "sounds")

    # Convert Windows System Cursor Schemes (.cur & animated .ani) -> Multi-size Linux XCursors
    # Extracts all 3 official Windows 7 Aero schemes (Standard, Large, Extra Large) when present.
    converted_cursors = 0
    written_cursor_files = 0
    cursor_records: list[dict[str, Any]] = []
    cursor_schemes_summary: dict[str, dict[str, int]] = {}
    resolved_scheme_name = normalize_cursor_scheme_name(cursor_scheme)

    if include_cursors:
        cursor_search: list[Path] = []
        if source_dir:
            for cur_rel in ("Cursors", "Windows/Cursors"):
                resolved_cur = _resolve_relative_dir_ci(source_dir, cur_rel)
                if resolved_cur is not None:
                    cursor_search.append(resolved_cur)
            cursor_search.append(source_dir)
        else:
            cursor_search.append(windows_dir / "Cursors")

        reg_cand = (
            (
                _find_file_ci(source_dir, "Registry/cursor-schemes-hklm.reg")
                or _find_file_ci(source_dir, "cursor-schemes-hklm.reg")
            )
            if source_dir is not None
            else None
        )

        # Build target scheme list: standard Aero7-Cursors uses requested scheme (defaulting to
        # "Windows Aero" when the caller kept the standard default), plus always build Large & XL.
        theme_specs = list(AERO7_CURSOR_THEME_SPECS)
        if resolved_scheme_name not in WINDOWS_CURSOR_MAPS_BY_SCHEME:
            theme_specs[0] = ("Aero7-Cursors", resolved_scheme_name, "windows-aero-raw")

        for theme_id, target_scheme_name, raw_subdir in theme_specs:
            registry_slots: dict[str, Path] = {}
            if source_dir is None:
                eff_scheme_name, registry_slots = read_windows_cursor_scheme(target_scheme_name, windows_dir)
            elif reg_cand is not None:
                eff_scheme_name, registry_slots = parse_cursor_schemes_reg(
                    reg_cand, target_scheme_name, cursor_search
                )
            else:
                eff_scheme_name = normalize_cursor_scheme_name(target_scheme_name)

            scheme_xname_files: dict[str, Path] = {}
            for slot, p in registry_slots.items():
                xname = SLOT_TO_XCURSOR.get(slot)
                if xname:
                    scheme_xname_files[xname] = p

            fallback_map = WINDOWS_CURSOR_MAPS_BY_SCHEME.get(eff_scheme_name, WINDOWS_CURSOR_MAP)
            empty_slot_overrides = SCHEME_EMPTY_SLOT_DEFAULTS.get(eff_scheme_name, {})

            cur_theme_root = out_dir / "cursors" / theme_id
            cur_out = cur_theme_root / "cursors"
            raw_out = out_dir / "cursors" / raw_subdir
            if cur_theme_root.exists():
                _rmtree_force(cur_theme_root)
            cur_out.mkdir(parents=True, exist_ok=True)
            if raw_out.exists():
                _rmtree_force(raw_out)
            raw_out.mkdir(parents=True, exist_ok=True)

            scheme_label = (
                eff_scheme_name
                if eff_scheme_name.lower().startswith("windows")
                else f"Windows {eff_scheme_name}"
            )
            _write_lf(
                cur_theme_root / "index.theme",
                "[Icon Theme]\n"
                f"Name={theme_id}\n"
                f"Comment={scheme_label} system cursor scheme converted to multi-size XCursor\n"
                "Inherits=Adwaita\n",
            )
            _write_lf(
                cur_theme_root / "cursor.theme",
                "[Icon Theme]\n"
                f"Inherits={theme_id}\n",
            )

            theme_converted = 0
            theme_written = 0
            theme_records: list[dict[str, Any]] = []

            for xname, fallback_cands in fallback_map.items():
                found_file: Path | None = scheme_xname_files.get(xname)
                if found_file is None:
                    cands = empty_slot_overrides.get(xname, fallback_cands)
                    for cd in cursor_search:
                        if not cd.exists():
                            continue
                        for wc in cands:
                            p = _find_case_insensitive(cd, wc)
                            if p:
                                found_file = p
                                break
                        if found_file:
                            break
                if not found_file:
                    if xname not in ("pin", "person"):
                        missing.append(f"cursor/{theme_id}/{xname} (no source cursor found)")
                    continue

                raw_copy = raw_out / found_file.name
                if not raw_copy.exists():
                    shutil.copy2(found_file, raw_copy)

                dst = cur_out / xname
                is_ani = found_file.suffix.lower() == ".ani"
                if is_ani:
                    ani_summary = convert_ani_to_xcursor(found_file, dst, target_sizes=DEFAULT_ANI_SIZES)
                    ok = bool(ani_summary)
                    sizes_info = [f"{sz}px({fc}f)" for sz, fc in ani_summary]
                else:
                    cur_sizes = convert_cur_to_xcursor(found_file, dst, target_sizes=DEFAULT_CUR_SIZES)
                    ok = bool(cur_sizes)
                    sizes_info = [f"{sz}px" for sz in cur_sizes]

                if ok:
                    theme_converted += 1
                    theme_written += 1
                    raw_xcur = dst.read_bytes()
                    all_aliases = sorted(
                        (set(cursor_aliases.get(xname, [])) | set(EXTRA_CURSOR_ALIASES.get(xname, []))) - {xname}
                    )
                    for alias in all_aliases:
                        (cur_out / alias).write_bytes(raw_xcur)
                        theme_written += 1
                    theme_records.append({
                        "xcursor": xname,
                        "source": str(found_file),
                        "raw_copy": found_file.name,
                        "animated": is_ani,
                        "sizes": sizes_info,
                        "aliases": all_aliases,
                    })
                else:
                    missing.append(f"cursor/{theme_id}/{xname} (failed to decode {found_file.name})")

            _write_lf(
                raw_out / "scheme-manifest.json",
                json.dumps(
                    {
                        "theme_id": theme_id,
                        "scheme": eff_scheme_name,
                        "registry_matched_slots": len(registry_slots),
                        "canonical_cursors": theme_converted,
                        "total_xcursor_files": theme_written,
                        "cursors": theme_records,
                    },
                    indent=2,
                    ensure_ascii=False,
                )
                + "\n",
            )
            cursor_schemes_summary[theme_id] = {
                "canonical": theme_converted,
                "total_files": theme_written,
            }
            converted_cursors += theme_converted
            written_cursor_files += theme_written
            if theme_id == "Aero7-Cursors":
                resolved_scheme_name = eff_scheme_name
                cursor_records = theme_records

    return {
        "extracted_icons": extracted_icons,
        "written_icon_files": written_files,
        "extracted_ui_bitmaps": extracted_ui_bitmaps,
        "extracted_logon_sprites": extracted_logon_sprites,
        "extracted_wallpapers": extracted_wallpapers,
        "extracted_theme_wallpapers": extracted_theme_wallpapers,
        "extracted_logon_brand": extracted_logon_brand,
        "extracted_logon_brand_zh": extracted_logon_brand_zh,
        "extracted_logon_brands": extracted_logon_brands,
        "extracted_fonts": extracted_fonts,
        "extracted_sounds": extracted_sounds,
        "extracted_theme_sounds": extracted_theme_sounds,
        "extracted_avatars": extracted_avatars,
        "converted_cursors": converted_cursors,
        "written_cursor_files": written_cursor_files,
        "cursor_scheme": resolved_scheme_name,
        "cursor_schemes": cursor_schemes_summary,
        "cursor_records": cursor_records,
        "missing": missing,
        "sources_used": [str(p) for p in reader_cache.keys()],
    }


def _slice_vertical_png_frames(png_bytes: bytes, frame_count: int) -> list[tuple[int, int, bytes]]:
    """Slice a vertically stacked RGBA PNG (e.g. explorer.exe 66x198 3-state Start Orb) into N PNGs."""
    dec = decode_png_to_rgba(png_bytes)
    if not dec or frame_count <= 0:
        return []
    w, h, rgba = dec
    fh = h // frame_count
    if fh <= 0 or w <= 0:
        return []
    out: list[tuple[int, int, bytes]] = []
    stride = w * 4
    for idx in range(frame_count):
        y0 = idx * fh
        sub = rgba[y0 * stride : (y0 + fh) * stride]
        out.append((w, fh, encode_rgba_png(w, fh, sub)))
    return out


def compile_byoa_atlas(
    source_dir: Path | None,
    out_dir: Path = DEFAULT_OUT,
    windows_dir: Path = Path("C:/Windows"),
) -> dict[str, Any]:
    """
    Compile local gitignored BYOA AeroThemeAtlas (`local-assets/atlas/atlas.json` + PNGs)
    from the user's local Windows 7 `aero.msstyles`, `explorer.exe`, and converted tray/avatar
    sprites. Any missing resource is safely omitted so runtime merges keep clean-room fallbacks.
    """
    atlas_dir = out_dir / "atlas"
    atlas_dir.mkdir(parents=True, exist_ok=True)
    sprites: dict[str, dict[str, Any]] = {}
    extracted = 0

    def record(
        key: str,
        filename: str,
        png_bytes: bytes,
        *,
        nine_slice: list[int] | None = None,
        frames: int = 1,
        src_desc: str = "byoa",
    ) -> None:
        nonlocal extracted
        if not png_bytes or not png_bytes.startswith(PNG_MAGIC):
            return
        w, h = png_dimensions(png_bytes)
        if w <= 0 or h <= 0:
            return
        target = atlas_dir / filename
        if target.exists():
            _make_writable(target)
        target.write_bytes(png_bytes)
        _make_writable(target)
        sprites[key] = {
            "file": filename,
            "width": w,
            "height": h,
            "frames": frames,
            "nine_slice": nine_slice or [0, 0, 0, 0],
            "origin": "byoa",
            "source_ref": src_desc,
        }
        extracted += 1

    # 1. Native 3-state Start Orb (prefer Win7 125% BITMAP 6802 66x198, fallback 6801 54x162 or start-orb/)
    bin_search_dirs: list[Path] = []
    if source_dir is not None:
        bin_search_dirs.extend([source_dir / "Windows", source_dir / "Windows" / "System32", source_dir])
    bin_search_dirs.extend([windows_dir, windows_dir / "System32"])
    explorer_bin = resolve_binary("explorer.exe", bin_search_dirs)
    orb_done = False
    if explorer_bin is not None:
        try:
            pe_exp = PEResourceReader(explorer_bin)
            for bmp_id in (6802, 6806, 6801, 6805):
                bmp_res = pe_exp.extract_bitmap_png(bmp_id)
                raw_png = bmp_res[2] if isinstance(bmp_res, tuple) and len(bmp_res) == 3 else bmp_res
                if raw_png:
                    frames = _slice_vertical_png_frames(raw_png, 3)
                    if len(frames) == 3 and frames[0][0] >= 48 and frames[0][1] >= 48:
                        for key, fname, fpng in (
                            ("start_orb_normal", "start_orb_normal.png", frames[0][2]),
                            ("start_orb_hover", "start_orb_hover.png", frames[1][2]),
                            ("start_orb_pressed", "start_orb_pressed.png", frames[2][2]),
                        ):
                            record(key, fname, fpng, src_desc=f"explorer.exe:BITMAP/{bmp_id}")
                        orb_done = True
                        break
        except OSError:
            pass
    if not orb_done:
        for key, src_name, dst_name in (
            ("start_orb_normal", "start-orb-normal.png", "start_orb_normal.png"),
            ("start_orb_hover", "start-orb-hover.png", "start_orb_hover.png"),
            ("start_orb_pressed", "start-orb-active.png", "start_orb_pressed.png"),
        ):
            cand = out_dir / "start-orb" / src_name
            if cand.is_file():
                record(key, dst_name, cand.read_bytes(), src_desc=f"local-assets/start-orb/{src_name}")

    # 2. aero.msstyles STREAM (DWM master atlas) + Reflection + Taskbar Tile Strip (IMAGE_1014)
    msstyles_path: Path | None = None
    search_roots = [r for r in (source_dir, windows_dir) if r is not None and r.exists()]
    for root in search_roots:
        for rel_dir, fname in (
            ("Windows/Resources/Themes/Aero", "aero.msstyles"),
            ("Resources/Themes/Aero", "aero.msstyles"),
            ("", "aero.msstyles"),
        ):
            cand = _resolve_relative_dir_ci(root, rel_dir) if rel_dir else root
            if cand is not None:
                f = _find_file_ci(cand, fname)
                if f is not None and f.is_file():
                    msstyles_path = f
                    break
        if msstyles_path is not None:
            break

    if msstyles_path is not None:
        try:
            pe_ms = PEResourceReader(msstyles_path)
            # STREAM master DWM atlas (typically STREAM/971 1357x780 in Win7 SP1 aero.msstyles)
            for rtype, is_dir, type_off in pe_ms._read_dir_entries(pe_ms.rsrc_raw):
                if not is_dir:
                    continue
                tname = str(rtype).upper()
                if tname == "STREAM":
                    for key_id, idir, off in pe_ms._read_dir_entries(type_off):
                        if not idir:
                            continue
                        raw = pe_ms._extract_first_leaf(off)
                        if raw and raw.startswith(PNG_MAGIC):
                            w, h = png_dimensions(raw)
                            if w >= 800 and h >= 400:
                                record("dwm_atlas", "dwm_atlas.png", raw, src_desc=f"aero.msstyles:STREAM/{key_id}")
                                break
                elif tname == "IMAGE":
                    # Map verified Win7 SP1 aero.msstyles IMAGE IDs with dimension fingerprints.
                    # Note: IMAGE/899 (830x55) is CommandModule p=11 (Explorer command bar shine),
                    # NOT DWM window reflection (which lives in STREAM/971 DWMWindow p=40 802x604!).
                    for img_id, spec in (
                        (1014, ("taskbar_tile_strip", "taskbar_tile_strip.png", (48, 200), [6, 6, 6, 6], 10)),
                        (899, ("chrome_reflection", "chrome_reflection.png", (200, 32), [0, 0, 0, 0], 1)),
                    ):
                        raw = pe_ms.extract_named_resource("IMAGE", img_id)
                        if raw and raw.startswith(PNG_MAGIC):
                            w, h = png_dimensions(raw)
                            min_w, min_h = spec[2]
                            if w >= min_w and h >= min_h:
                                record(
                                    spec[0],
                                    spec[1],
                                    raw,
                                    nine_slice=spec[3],
                                    frames=spec[4],
                                    src_desc=f"aero.msstyles:IMAGE/{img_id}",
                                )
        except OSError:
            pass

    # 2b. Authentic DWM window reflection (802x604 from STREAM/971 DWMWindow p=40)
    dwm_refl = out_dir / "dwm" / "reflection.png"
    if dwm_refl.is_file():
        record(
            "window_reflection",
            "window_reflection.png",
            dwm_refl.read_bytes(),
            src_desc="aero.msstyles:STREAM/971#p40",
        )

    # 3. User Avatar Crystal Frame + White-Glyph Tray Sprites from existing BYOA outputs
    av_frame = out_dir / "start-orb" / "user-avatar-frame.png"
    if av_frame.is_file():
        record("user_avatar_frame", "user_avatar_frame.png", av_frame.read_bytes(), nine_slice=[10, 10, 10, 10], src_desc="local-assets/start-orb/user-avatar-frame.png")

    for key, fname, cands in (
        ("tray_action_center", "tray_action_center.png", ("tray-action-center@2x.png", "tray-action-center.png")),
        ("tray_network_wired", "tray_network_wired.png", ("tray-network@2x.png", "tray-network.png")),
        ("tray_volume_high", "tray_volume_high.png", ("tray-volume@2x.png", "tray-volume.png")),
    ):
        for cname in cands:
            cpath = out_dir / "tray" / cname
            if cpath.is_file():
                record(key, fname, cpath.read_bytes(), src_desc=f"local-assets/tray/{cname}")
                break

    manifest = {
        "schema_version": "1.0.0",
        "source_mode": "byoa",
        "dpi_baseline": 120,
        "sprites": sprites,
    }
    _write_lf(atlas_dir / "atlas.json", json.dumps(manifest, ensure_ascii=False, indent=2) + "\n")
    return {"compiled_atlas_sprites": extracted, "atlas_dir": str(atlas_dir), "sprites": sorted(sprites.keys())}


def main() -> None:
    parser = argparse.ArgumentParser(description="Convert Windows PE icons, UI nav bitmaps, DWM atlas & system cursors to Linux local-assets/")
    parser.add_argument("--source", type=Path, default=None, help="Directory containing Windows DLLs & Cursors (default: local C:\\Windows)")
    parser.add_argument("--windows-dir", type=Path, default=Path("C:/Windows"), help="Windows installation directory (default: C:/Windows)")
    parser.add_argument("--out", type=Path, default=DEFAULT_OUT, help="Output BYOA directory (default: local-assets/)")
    parser.add_argument("--no-cursors", action="store_true", help="Skip .cur/.ani -> XCursor conversion")
    parser.add_argument("--cursors-only", action="store_true", help="Convert only Windows cursors without touching local-assets/icons/ or ui/")
    parser.add_argument("--ui-only", action="store_true", help="Extract only ExplorerFrame.dll navigation UI bitmaps into local-assets/ui/nav-bar/")
    parser.add_argument("--compile-atlas", action="store_true", help="Compile only local-assets/atlas/ (BYOA aero.msstyles + explorer.exe Start Orb + tray sprites)")
    parser.add_argument(
        "--cursor-scheme",
        type=str,
        default="Windows Aero",
        help="Primary Windows cursor scheme name (default: 'Windows Aero'; Large & XL Aero companions are always generated too)",
    )
    parser.add_argument("--inspect-dir", type=Path, default=None, help="Optional directory to save one largest PNG per mapped icon for visual verification")
    args = parser.parse_args()

    if args.compile_atlas:
        ares = compile_byoa_atlas(args.source, out_dir=args.out, windows_dir=args.windows_dir)
        print(f"[WinConverter] Compiled {ares['compiled_atlas_sprites']} BYOA atlas sprite(s) -> {ares['atlas_dir']} ({', '.join(ares['sprites'])}).")
        return

    inc_icons = not args.cursors_only and not args.ui_only
    inc_ui = not args.cursors_only
    inc_cursors = not args.no_cursors and not args.ui_only

    res = convert_windows_assets(
        source_dir=args.source,
        windows_dir=args.windows_dir,
        out_dir=args.out,
        include_icons=inc_icons,
        include_ui=inc_ui,
        include_cursors=inc_cursors,
        cursor_scheme=args.cursor_scheme,
        inspect_dir=args.inspect_dir,
    )
    if inc_ui:
        ares = compile_byoa_atlas(args.source, out_dir=args.out, windows_dir=args.windows_dir)
        res["compiled_atlas_sprites"] = ares["compiled_atlas_sprites"]
        if ares["compiled_atlas_sprites"]:
            print(f"[WinConverter] Compiled {ares['compiled_atlas_sprites']} BYOA atlas sprite(s) -> {ares['atlas_dir']}.")
    if inc_icons:
        print(f"[WinConverter] Extracted {res['extracted_icons']} icon groups ({res['written_icon_files']} multi-size PNGs).")
    if inc_ui:
        print(f"[WinConverter] Extracted {res['extracted_ui_bitmaps']} Win7 UI/tray/orb/avatar bitmap(s) -> {args.out}.")
        if res.get("extracted_wallpapers"):
            print(f"[WinConverter] Extracted {res['extracted_wallpapers']} Win7 desktop/logon/theme wallpaper(s) -> {args.out / 'wallpapers'}.")
        if res.get("extracted_theme_wallpapers"):
            tw = res["extracted_theme_wallpapers"]
            summary = ", ".join(f"{k}:{v}" for k, v in sorted(tw.items()))
            print(f"[WinConverter] Theme wallpaper groups ({len(tw)}/7): {summary}")
        if res.get("extracted_logon_brand"):
            print(f"[WinConverter] Extracted Win7 basebrd.dll logon watermark -> {args.out / 'wallpapers' / 'aero7-logon-brand.png'}.")
        if res.get("extracted_logon_brand_zh"):
            print(f"[WinConverter] Extracted Win7 zh-CN/basebrd.dll.mui logon watermark -> {args.out / 'wallpapers' / 'aero7-logon-brand-zh.png'}.")
        if res.get("extracted_logon_sprites"):
            print(f"[WinConverter] Extracted {res['extracted_logon_sprites']} Win7 authui.dll LogonUI sprite(s) -> {args.out / 'logon'}.")
        if res.get("extracted_fonts"):
            print(f"[WinConverter] Copied {res['extracted_fonts']} Win7 Segoe UI font(s) -> {args.out / 'fonts'}.")
        if res.get("extracted_sounds"):
            print(f"[WinConverter] Extracted {res['extracted_sounds']} Win7 Aero sound event(s) -> {args.out / 'sounds' / 'Aero7-Sounds'}.")
        if res.get("extracted_theme_sounds"):
            ts = res["extracted_theme_sounds"]
            summary = ", ".join(f"{k}:{v}" for k, v in sorted(ts.items()))
            print(f"[WinConverter] Theme sound schemes ({len(ts)}/6): {summary}")
        if res.get("extracted_avatars"):
            print(f"[WinConverter] Extracted {res['extracted_avatars']} Win7 user account avatar(s) -> {args.out / 'avatars'}.")
    if inc_cursors:
        print(
            f"[WinConverter] Converted scheme '{res['cursor_scheme']}': "
            f"{res['converted_cursors']} canonical cursors ({res['written_cursor_files']} total XCursor files incl. aliases)."
        )
        for rec in res["cursor_records"]:
            print(f"  * {rec['xcursor']:18s} <- {rec['raw_copy']:20s} [{', '.join(rec['sizes'])}] (+{len(rec['aliases'])} aliases)")
    if res["sources_used"]:
        print("[WinConverter] Icon sources used:")
        for s in res["sources_used"]:
            print(f"  - {s}")
    if res["missing"]:
        print("[WinConverter] Missing/skipped:")
        for m in res["missing"]:
            print(f"  ! {m}")


if __name__ == "__main__":
    main()
