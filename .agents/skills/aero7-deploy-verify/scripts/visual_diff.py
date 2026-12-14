#!/usr/bin/env python3
"""Pure Python 3 stdlib visual diff, dynamic Filmstrip & DWM glass optics analyzer.

Zero third-party pip dependencies (no Pillow, no numpy, no OpenCV).
Supports lossless 8-bit PNG read/write (RGB/RGBA/Grayscale, all 5 PNG filters) and provides:
  1. compare           : Crop ROI from Win7 & Alma PNGs -> 1x side-by-side, Nx zoom, heatmap, diff_report.json
  2. filmstrip         : Build timeline Filmstrip + frame-delta strip + onset/duration/curve JSON from motion_manifest.json
  3. filmstrip-compare : Align Win7 & Alma motion manifests on trigger-relative timeline -> stacked dual_filmstrip.png
  4. optics            : Invert DWM glass alpha/tint/blur sigma from Win7 calibration capture
"""

from __future__ import annotations

import argparse
import json
import math
import struct
import sys
import zlib
from pathlib import Path
from typing import Any

PNG_SIG = b"\x89PNG\r\n\x1a\n"

# Minimal 5x7 uppercase/digit bitmap font for crisp timeline & panel labels (no external font deps)
_FONT_5X7: dict[str, tuple[str, ...]] = {
    "0": ("01110", "10001", "10011", "10101", "11001", "10001", "01110"),
    "1": ("00100", "01100", "00100", "00100", "00100", "00100", "01110"),
    "2": ("01110", "10001", "00001", "00110", "01000", "10000", "11111"),
    "3": ("11110", "00001", "00001", "01110", "00001", "00001", "11110"),
    "4": ("00010", "00110", "01010", "10010", "11111", "00010", "00010"),
    "5": ("11111", "10000", "11110", "00001", "00001", "10001", "01110"),
    "6": ("00110", "01000", "10000", "11110", "10001", "10001", "01110"),
    "7": ("11111", "00001", "00010", "00100", "01000", "01000", "01000"),
    "8": ("01110", "10001", "10001", "01110", "10001", "10001", "01110"),
    "9": ("01110", "10001", "10001", "01111", "00001", "00010", "01100"),
    "A": ("01110", "10001", "10001", "11111", "10001", "10001", "10001"),
    "B": ("11110", "10001", "10001", "11110", "10001", "10001", "11110"),
    "C": ("01110", "10001", "10000", "10000", "10000", "10001", "01110"),
    "D": ("11100", "10010", "10001", "10001", "10001", "10010", "11100"),
    "E": ("11111", "10000", "10000", "11110", "10000", "10000", "11111"),
    "F": ("11111", "10000", "10000", "11110", "10000", "10000", "10000"),
    "G": ("01110", "10001", "10000", "10111", "10001", "10001", "01110"),
    "H": ("10001", "10001", "10001", "11111", "10001", "10001", "10001"),
    "I": ("01110", "00100", "00100", "00100", "00100", "00100", "01110"),
    "K": ("10001", "10010", "10100", "11000", "10100", "10010", "10001"),
    "L": ("10000", "10000", "10000", "10000", "10000", "10000", "11111"),
    "M": ("10001", "11011", "10101", "10101", "10001", "10001", "10001"),
    "N": ("10001", "11001", "10101", "10011", "10001", "10001", "10001"),
    "O": ("01110", "10001", "10001", "10001", "10001", "10001", "01110"),
    "P": ("11110", "10001", "10001", "11110", "10000", "10000", "10000"),
    "R": ("11110", "10001", "10001", "11110", "10100", "10010", "10001"),
    "S": ("01111", "10000", "10000", "01110", "00001", "00001", "11110"),
    "T": ("11111", "00100", "00100", "00100", "00100", "00100", "00100"),
    "U": ("10001", "10001", "10001", "10001", "10001", "10001", "01110"),
    "V": ("10001", "10001", "10001", "10001", "10001", "01010", "00100"),
    "W": ("10001", "10001", "10001", "10101", "10101", "11011", "10001"),
    "X": ("10001", "10001", "01010", "00100", "01010", "10001", "10001"),
    "Y": ("10001", "10001", "01010", "00100", "00100", "00100", "00100"),
    "Z": ("11111", "00001", "00010", "00100", "01000", "10000", "11111"),
    "+": ("00000", "00100", "00100", "11111", "00100", "00100", "00000"),
    "-": ("00000", "00000", "00000", "11111", "00000", "00000", "00000"),
    ".": ("00000", "00000", "00000", "00000", "00000", "01100", "01100"),
    ":": ("00000", "01100", "01100", "00000", "01100", "01100", "00000"),
    "=": ("00000", "00000", "11111", "00000", "11111", "00000", "00000"),
    "/": ("00001", "00010", "00100", "01000", "10000", "00000", "00000"),
    "%": ("11001", "11010", "00100", "01000", "10110", "00110", "00000"),
    " ": ("00000", "00000", "00000", "00000", "00000", "00000", "00000"),
}


class RgbImage:
    """Compact RGB24 image buffer (row-major bytearray of length w * h * 3)."""

    __slots__ = ("w", "h", "data")

    def __init__(self, w: int, h: int, data: bytearray | None = None, fill: tuple[int, int, int] = (0, 0, 0)):
        self.w = int(w)
        self.h = int(h)
        if data is not None:
            self.data = data
        else:
            r, g, b = fill
            self.data = bytearray(bytes((r, g, b)) * (self.w * self.h))

    def crop(self, x: int, y: int, w: int, h: int) -> "RgbImage":
        x0 = max(0, min(self.w - 1, int(x)))
        y0 = max(0, min(self.h - 1, int(y)))
        cw = max(1, min(self.w - x0, int(w)))
        ch = max(1, min(self.h - y0, int(h)))
        out = bytearray(cw * ch * 3)
        src = self.data
        src_stride = self.w * 3
        dst_stride = cw * 3
        for row in range(ch):
            s_off = (y0 + row) * src_stride + x0 * 3
            d_off = row * dst_stride
            out[d_off : d_off + dst_stride] = src[s_off : s_off + dst_stride]
        return RgbImage(cw, ch, out)

    def scale_nearest(self, factor: int) -> "RgbImage":
        f = max(1, int(factor))
        if f == 1:
            return RgbImage(self.w, self.h, bytearray(self.data))
        nw, nh = self.w * f, self.h * f
        out = bytearray(nw * nh * 3)
        src = self.data
        s_stride = self.w * 3
        d_stride = nw * 3
        for y in range(self.h):
            row_buf = bytearray(d_stride)
            s_row = y * s_stride
            for x in range(self.w):
                px = src[s_row + x * 3 : s_row + x * 3 + 3]
                dx = x * f * 3
                for k in range(f):
                    row_buf[dx + k * 3 : dx + k * 3 + 3] = px
            for ky in range(f):
                d_off = (y * f + ky) * d_stride
                out[d_off : d_off + d_stride] = row_buf
        return RgbImage(nw, nh, out)

    def resize_box(self, target_w: int, target_h: int) -> "RgbImage":
        """Clean nearest/center-sample resize to fit filmstrip tiles."""
        tw, th = max(1, int(target_w)), max(1, int(target_h))
        if tw == self.w and th == self.h:
            return RgbImage(self.w, self.h, bytearray(self.data))
        out = bytearray(tw * th * 3)
        src = self.data
        s_stride = self.w * 3
        d_stride = tw * 3
        x_map = [min(self.w - 1, int((x + 0.5) * self.w / tw)) * 3 for x in range(tw)]
        for y in range(th):
            sy = min(self.h - 1, int((y + 0.5) * self.h / th))
            s_row = sy * s_stride
            d_row = y * d_stride
            for x, sx3 in enumerate(x_map):
                d_off = d_row + x * 3
                out[d_off : d_off + 3] = src[s_row + sx3 : s_row + sx3 + 3]
        return RgbImage(tw, th, out)

    def paste(self, other: "RgbImage", dx: int, dy: int) -> None:
        if dx >= self.w or dy >= self.h:
            return
        sx0 = max(0, -dx)
        sy0 = max(0, -dy)
        tx0 = max(0, dx)
        ty0 = max(0, dy)
        cw = min(other.w - sx0, self.w - tx0)
        ch = min(other.h - sy0, self.h - ty0)
        if cw <= 0 or ch <= 0:
            return
        d_stride = self.w * 3
        s_stride = other.w * 3
        row_bytes = cw * 3
        for r in range(ch):
            s_off = (sy0 + r) * s_stride + sx0 * 3
            d_off = (ty0 + r) * d_stride + tx0 * 3
            self.data[d_off : d_off + row_bytes] = other.data[s_off : s_off + row_bytes]

    def fill_rect(self, x: int, y: int, w: int, h: int, color: tuple[int, int, int]) -> None:
        x0 = max(0, int(x))
        y0 = max(0, int(y))
        x1 = min(self.w, int(x + w))
        y1 = min(self.h, int(y + h))
        if x1 <= x0 or y1 <= y0:
            return
        row_pat = bytes(color) * (x1 - x0)
        stride = self.w * 3
        for py in range(y0, y1):
            off = py * stride + x0 * 3
            self.data[off : off + len(row_pat)] = row_pat

    def draw_text(self, x: int, y: int, text: str, color: tuple[int, int, int] = (255, 255, 255), scale: int = 1) -> None:
        cx = int(x)
        cy = int(y)
        s = max(1, int(scale))
        for ch in text.upper():
            glyph = _FONT_5X7.get(ch, _FONT_5X7[" "])
            for ry, bits in enumerate(glyph):
                for rx, bit in enumerate(bits):
                    if bit == "1":
                        self.fill_rect(cx + rx * s, cy + ry * s, s, s, color)
            cx += 6 * s


def _paeth(a: int, b: int, c: int) -> int:
    p = a + b - c
    pa = abs(p - a)
    pb = abs(p - b)
    pc = abs(p - c)
    if pa <= pb and pa <= pc:
        return a
    if pb <= pc:
        return b
    return c


def read_png(path: Path, roi: tuple[int, int, int, int] | None = None) -> RgbImage:
    """Decode an 8-bit PNG (RGB/RGBA/Grayscale) into RgbImage, with optional fast early-stop ROI crop."""
    raw = path.read_bytes()
    if raw[:8] != PNG_SIG:
        raise ValueError(f"Not a valid PNG file: {path}")

    pos = 8
    width = height = bit_depth = color_type = interlace = 0
    idat_parts: list[bytes] = []

    while pos + 8 <= len(raw):
        length, ctype = struct.unpack(">I4s", raw[pos : pos + 8])
        pos += 8
        cdata = raw[pos : pos + length]
        pos += length + 4  # skip CRC
        if ctype == b"IHDR":
            width, height, bit_depth, color_type, _comp, _filt, interlace = struct.unpack(">IIBBBBB", cdata)
        elif ctype == b"IDAT":
            idat_parts.append(cdata)
        elif ctype == b"IEND":
            break

    if bit_depth != 8 or interlace != 0:
        raise ValueError(f"Unsupported PNG format (bit_depth={bit_depth}, interlace={interlace}) in {path}")
    if color_type == 2:
        bpp = 3
    elif color_type == 6:
        bpp = 4
    elif color_type == 0:
        bpp = 1
    elif color_type == 4:
        bpp = 2
    else:
        raise ValueError(f"Unsupported PNG color_type={color_type} in {path}")

    if roi is not None:
        rx, ry, rw, rh = roi
        rx = max(0, min(width - 1, int(rx)))
        ry = max(0, min(height - 1, int(ry)))
        rw = max(1, min(width - rx, int(rw)))
        rh = max(1, min(height - ry, int(rh)))
        stop_y = ry + rh
    else:
        rx, ry, rw, rh = 0, 0, width, height
        stop_y = height

    stride = width * bpp
    # Decompress only as much as needed (fast path for top/partial ROIs)
    decomp = zlib.decompressobj()
    need_bytes = stop_y * (stride + 1)
    buf = decomp.decompress(b"".join(idat_parts), need_bytes)

    out = bytearray(rw * rh * 3)
    prev = bytearray(stride)
    cur = bytearray(stride)

    src_pos = 0
    for y in range(stop_y):
        ftype = buf[src_pos]
        src_pos += 1
        row_raw = buf[src_pos : src_pos + stride]
        src_pos += stride

        if ftype == 0:
            cur[:] = row_raw
        elif ftype == 1:
            for i in range(bpp):
                cur[i] = row_raw[i]
            for i in range(bpp, stride):
                cur[i] = (row_raw[i] + cur[i - bpp]) & 0xFF
        elif ftype == 2:
            for i in range(stride):
                cur[i] = (row_raw[i] + prev[i]) & 0xFF
        elif ftype == 3:
            for i in range(bpp):
                cur[i] = (row_raw[i] + (prev[i] >> 1)) & 0xFF
            for i in range(bpp, stride):
                cur[i] = (row_raw[i] + ((cur[i - bpp] + prev[i]) >> 1)) & 0xFF
        elif ftype == 4:
            for i in range(bpp):
                cur[i] = (row_raw[i] + prev[i]) & 0xFF
            for i in range(bpp, stride):
                cur[i] = (row_raw[i] + _paeth(cur[i - bpp], prev[i], prev[i - bpp])) & 0xFF
        else:
            raise ValueError(f"Invalid PNG filter type {ftype} at row {y}")

        if y >= ry:
            d_off = (y - ry) * rw * 3
            if bpp == 3:
                s0 = rx * 3
                out[d_off : d_off + rw * 3] = cur[s0 : s0 + rw * 3]
            elif bpp == 4:
                s_idx = rx * 4
                for x in range(rw):
                    o_idx = d_off + x * 3
                    out[o_idx] = cur[s_idx]
                    out[o_idx + 1] = cur[s_idx + 1]
                    out[o_idx + 2] = cur[s_idx + 2]
                    s_idx += 4
            elif bpp == 1:
                for x in range(rw):
                    v = cur[rx + x]
                    o_idx = d_off + x * 3
                    out[o_idx] = v
                    out[o_idx + 1] = v
                    out[o_idx + 2] = v
            else:  # bpp == 2
                s_idx = rx * 2
                for x in range(rw):
                    v = cur[s_idx]
                    o_idx = d_off + x * 3
                    out[o_idx] = v
                    out[o_idx + 1] = v
                    out[o_idx + 2] = v
                    s_idx += 2

        prev, cur = cur, prev

    return RgbImage(rw, rh, out)


def write_png(path: Path, img: RgbImage) -> None:
    """Encode RgbImage to a standard lossless 8-bit RGB PNG."""
    path.parent.mkdir(parents=True, exist_ok=True)

    def chunk(ctype: bytes, payload: bytes) -> bytes:
        crc = zlib.crc32(ctype)
        crc = zlib.crc32(payload, crc) & 0xFFFFFFFF
        return struct.pack(">I", len(payload)) + ctype + payload + struct.pack(">I", crc)

    ihdr = struct.pack(">IIBBBBB", img.w, img.h, 8, 2, 0, 0, 0)
    stride = img.w * 3
    raw_rows = bytearray((stride + 1) * img.h)
    src = img.data
    for y in range(img.h):
        d_off = y * (stride + 1)
        raw_rows[d_off] = 0  # filter None (fast & clean)
        s_off = y * stride
        raw_rows[d_off + 1 : d_off + 1 + stride] = src[s_off : s_off + stride]

    idat = zlib.compress(bytes(raw_rows), level=3)
    png_bytes = PNG_SIG + chunk(b"IHDR", ihdr) + chunk(b"IDAT", idat) + chunk(b"IEND", b"")
    path.write_bytes(png_bytes)


def parse_roi(spec: str | None) -> tuple[int, int, int, int] | None:
    if not spec:
        return None
    parts = [int(p.strip()) for p in spec.replace(":", ",").split(",")]
    if len(parts) != 4:
        raise ValueError(f"ROI must be 'x,y,w,h', got: {spec!r}")
    return (parts[0], parts[1], parts[2], parts[3])


def _heat_color(diff_val: int) -> tuple[int, int, int]:
    """Map [0..255] pixel delta to perceptual heatmap (black -> blue -> cyan -> yellow -> red)."""
    v = max(0, min(255, int(diff_val)))
    if v < 12:
        return (0, 0, v * 4)
    if v < 64:
        t = (v - 12) / 52.0
        return (0, int(200 * t), int(80 + 175 * (1.0 - t)))
    if v < 140:
        t = (v - 64) / 76.0
        return (int(255 * t), int(200 + 55 * t), 0)
    t = min(1.0, (v - 140) / 115.0)
    return (255, int(255 * (1.0 - t)), 0)


def compare_images(
    win7_path: Path,
    alma_path: Path,
    out_dir: Path,
    roi: tuple[int, int, int, int] | None = None,
    zoom: int = 3,
) -> dict[str, Any]:
    out_dir.mkdir(parents=True, exist_ok=True)
    img_w = read_png(win7_path, roi=roi)
    img_a = read_png(alma_path, roi=roi)

    cw = min(img_w.w, img_a.w)
    ch = min(img_w.h, img_a.h)
    if img_w.w != cw or img_w.h != ch:
        img_w = img_w.crop(0, 0, cw, ch)
    if img_a.w != cw or img_a.h != ch:
        img_a = img_a.crop(0, 0, cw, ch)

    total_px = cw * ch
    sum_abs = 0.0
    sum_sq = 0.0
    within_8 = 0
    within_16 = 0
    within_32 = 0
    heat = RgbImage(cw, ch)
    dw = img_w.data
    da = img_a.data
    dh = heat.data

    for i in range(0, total_px * 3, 3):
        dr = abs(dw[i] - da[i])
        dg = abs(dw[i + 1] - da[i + 1])
        db = abs(dw[i + 2] - da[i + 2])
        m = (dr + dg + db) / 3.0
        sum_abs += m
        sum_sq += (dr * dr + dg * dg + db * db) / 3.0
        mx = max(dr, dg, db)
        if mx <= 8:
            within_8 += 1
        if mx <= 16:
            within_16 += 1
        if mx <= 32:
            within_32 += 1
        hr, hg, hb = _heat_color(int(min(255, m * 2.2)))
        dh[i] = hr
        dh[i + 1] = hg
        dh[i + 2] = hb

    mae = sum_abs / max(1, total_px)
    rmse = math.sqrt(sum_sq / max(1, total_px))
    psnr = 99.0 if rmse < 1e-6 else 20.0 * math.log10(255.0 / rmse)

    # 1x side-by-side (Win7 | Alma | Heatmap)
    header_h = 20
    gap = 4
    sbs = RgbImage(cw * 3 + gap * 2, ch + header_h, fill=(24, 28, 36))
    sbs.draw_text(6, 6, "WIN7 REF", (180, 225, 255), scale=1)
    sbs.draw_text(cw + gap + 6, 6, "ALMA AERO7", (190, 255, 195), scale=1)
    sbs.draw_text(cw * 2 + gap * 2 + 6, 6, f"DIFF MAE={mae:.1f}", (255, 215, 140), scale=1)
    sbs.paste(img_w, 0, header_h)
    sbs.paste(img_a, cw + gap, header_h)
    sbs.paste(heat, cw * 2 + gap * 2, header_h)
    sbs_path = out_dir / "side_by_side_1x.png"
    write_png(sbs_path, sbs)

    # Zoomed comparison (capped to keep PNG crisp & reasonable size)
    zoom_path = None
    if zoom > 1 and cw * zoom <= 1800 and ch * zoom <= 1800:
        zw = img_w.scale_nearest(zoom)
        za = img_a.scale_nearest(zoom)
        zsbs = RgbImage(zw.w * 2 + gap, zw.h + header_h, fill=(24, 28, 36))
        zsbs.draw_text(6, 6, f"WIN7 {zoom}X", (180, 225, 255), scale=1)
        zsbs.draw_text(zw.w + gap + 6, 6, f"ALMA {zoom}X", (190, 255, 195), scale=1)
        zsbs.paste(zw, 0, header_h)
        zsbs.paste(za, zw.w + gap, header_h)
        zoom_path = out_dir / f"side_by_side_{zoom}x.png"
        write_png(zoom_path, zsbs)

    report = {
        "win7_image": str(win7_path),
        "alma_image": str(alma_path),
        "roi": list(roi) if roi else [0, 0, cw, ch],
        "compared_size": [cw, ch],
        "mae_rgb": round(mae, 3),
        "rmse_rgb": round(rmse, 3),
        "psnr_db": round(psnr, 2),
        "pct_pixels_within_8": round(within_8 * 100.0 / max(1, total_px), 2),
        "pct_pixels_within_16": round(within_16 * 100.0 / max(1, total_px), 2),
        "pct_pixels_within_32": round(within_32 * 100.0 / max(1, total_px), 2),
        "outputs": {
            "side_by_side_1x": str(sbs_path),
            "side_by_side_zoom": str(zoom_path) if zoom_path else None,
        },
    }
    (out_dir / "diff_report.json").write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
    return report


def _frame_delta_stats(a: RgbImage, b: RgbImage) -> tuple[float, tuple[int, int, int, int] | None, RgbImage]:
    """Compute mean absolute delta, bounding box of changed pixels (delta>14), and delta heatmap."""
    w, h = min(a.w, b.w), min(a.h, b.h)
    da, db = a.data, b.data
    heat = RgbImage(w, h)
    dh = heat.data
    total = w * h
    acc = 0.0
    min_x, min_y, max_x, max_y = w, h, -1, -1
    for y in range(h):
        row_off = y * w * 3
        for x in range(w):
            i = row_off + x * 3
            m = (abs(da[i] - db[i]) + abs(da[i + 1] - db[i + 1]) + abs(da[i + 2] - db[i + 2])) / 3.0
            acc += m
            if m > 14.0:
                if x < min_x:
                    min_x = x
                if y < min_y:
                    min_y = y
                if x > max_x:
                    max_x = x
                if y > max_y:
                    max_y = y
            hr, hg, hb = _heat_color(int(min(255, m * 3.0)))
            dh[i] = hr
            dh[i + 1] = hg
            dh[i + 2] = hb
    bbox = (min_x, min_y, max_x - min_x + 1, max_y - min_y + 1) if max_x >= min_x else None
    return (acc / max(1, total), bbox, heat)


def build_filmstrip(
    manifest_path: Path,
    out_dir: Path,
    max_frames: int = 10,
    tile_max_w: int = 240,
) -> dict[str, Any]:
    out_dir.mkdir(parents=True, exist_ok=True)
    man = json.loads(manifest_path.read_text(encoding="utf-8"))
    base_dir = manifest_path.parent
    frame_meta = man.get("frames", [])
    if not frame_meta:
        raise ValueError(f"No frames listed in {manifest_path}")

    imgs: list[RgbImage] = []
    times: list[float] = []
    for fm in frame_meta:
        imgs.append(read_png(base_dir / fm["file"]))
        times.append(float(fm["t_ms"]))

    trig_ms = float(man.get("actual_trigger_ms", man.get("trigger_delay_ms", 0.0)))
    base_img = imgs[0]
    from_base: list[float] = [0.0]
    step_deltas: list[float] = [0.0]
    bboxes: list[list[int] | None] = [None]
    delta_imgs: list[RgbImage] = [RgbImage(base_img.w, base_img.h)]

    for i in range(1, len(imgs)):
        eb, bb, _ = _frame_delta_stats(base_img, imgs[i])
        ep, _, h_prev = _frame_delta_stats(imgs[i - 1], imgs[i])
        from_base.append(round(eb, 3))
        step_deltas.append(round(ep, 3))
        bboxes.append(list(bb) if bb else None)
        delta_imgs.append(h_prev)

    # Detect animation onset & settle timestamps from step_deltas
    peak_step = max(step_deltas) if step_deltas else 0.0
    peak_base = max(from_base) if from_base else 0.0
    motion_thresh = max(0.35, peak_step * 0.08)

    onset_idx = None
    settle_idx = None
    for i, sd in enumerate(step_deltas):
        if times[i] >= max(0.0, trig_ms - 25.0) and sd >= motion_thresh:
            if onset_idx is None:
                onset_idx = i
            settle_idx = i

    onset_ms = times[onset_idx] if onset_idx is not None else None
    settle_ms = times[settle_idx] if settle_idx is not None else None
    active_dur_ms = round(settle_ms - onset_ms, 2) if (onset_ms is not None and settle_ms is not None) else 0.0

    # Normalized progress curve [0..1] across frames
    final_base = from_base[-1] if from_base[-1] > 0.5 else peak_base
    curve = []
    for i in range(len(imgs)):
        prog = (from_base[i] / final_base) if final_base > 1e-6 else 0.0
        curve.append(
            {
                "index": i,
                "t_ms": round(times[i], 2),
                "dt_from_trigger_ms": round(times[i] - trig_ms, 2),
                "delta_from_base": from_base[i],
                "delta_from_prev": step_deltas[i],
                "progress_norm": round(min(1.2, prog), 4),
                "changed_bbox": bboxes[i],
            }
        )

    # Pick representative frames covering baseline + active motion window + final settled frame
    n = len(imgs)
    if n <= max_frames:
        picked = list(range(n))
    else:
        lo = max(0, (onset_idx - 1) if onset_idx is not None else 0)
        hi = min(n - 1, (settle_idx + 1) if settle_idx is not None else (n - 1))
        if hi - lo + 1 >= max_frames:
            picked = sorted({int(round(lo + (hi - lo) * k / (max_frames - 1))) for k in range(max_frames)})
        else:
            picked = sorted({int(round((n - 1) * k / (max_frames - 1))) for k in range(max_frames)})

    scale_ratio = min(1.0, float(tile_max_w) / max(1, base_img.w))
    tw = max(48, int(round(base_img.w * scale_ratio)))
    th = max(36, int(round(base_img.h * scale_ratio)))
    hdr_h = 20
    gap = 3
    strip_w = len(picked) * tw + max(0, len(picked) - 1) * gap
    strip = RgbImage(strip_w, th + hdr_h, fill=(22, 26, 34))
    dstrip = RgbImage(strip_w, th + hdr_h, fill=(22, 26, 34))

    for col, idx in enumerate(picked):
        ox = col * (tw + gap)
        dt = times[idx] - trig_ms
        sign = "+" if dt >= 0 else ""
        label = f"{sign}{int(round(dt))}MS"
        strip.draw_text(ox + 4, 6, label, (195, 232, 255), scale=1)
        dstrip.draw_text(ox + 4, 6, f"{label} D={step_deltas[idx]:.1f}", (255, 220, 145), scale=1)
        strip.paste(imgs[idx].resize_box(tw, th), ox, hdr_h)
        dstrip.paste(delta_imgs[idx].resize_box(tw, th), ox, hdr_h)

    strip_path = out_dir / "filmstrip.png"
    dstrip_path = out_dir / "delta_filmstrip.png"
    write_png(strip_path, strip)
    write_png(dstrip_path, dstrip)

    metrics = {
        "host": man.get("host", "unknown"),
        "scene": man.get("scene", "unknown"),
        "frame_count": n,
        "measured_fps": man.get("measured_fps"),
        "roi": man.get("roi"),
        "trigger_ms": round(trig_ms, 2),
        "detected_onset_ms": round(onset_ms, 2) if onset_ms is not None else None,
        "onset_latency_ms": round(onset_ms - trig_ms, 2) if onset_ms is not None else None,
        "detected_settle_ms": round(settle_ms, 2) if settle_ms is not None else None,
        "active_duration_ms": active_dur_ms,
        "peak_delta_from_base": round(peak_base, 3),
        "peak_step_delta": round(peak_step, 3),
        "picked_indices": picked,
        "outputs": {
            "filmstrip": str(strip_path),
            "delta_filmstrip": str(dstrip_path),
        },
        "curve": curve,
    }
    (out_dir / "motion_metrics.json").write_text(json.dumps(metrics, indent=2) + "\n", encoding="utf-8")
    return metrics


def compare_filmstrips(
    win7_manifest: Path,
    alma_manifest: Path,
    out_dir: Path,
    max_frames: int = 8,
    tile_max_w: int = 220,
) -> dict[str, Any]:
    out_dir.mkdir(parents=True, exist_ok=True)
    cached_w = win7_manifest.parent / "motion_metrics.json"
    cached_a = alma_manifest.parent / "motion_metrics.json"
    m_w = json.loads(cached_w.read_text(encoding="utf-8")) if cached_w.is_file() else build_filmstrip(
        win7_manifest, out_dir / "win7_motion", max_frames=max_frames, tile_max_w=tile_max_w
    )
    m_a = json.loads(cached_a.read_text(encoding="utf-8")) if cached_a.is_file() else build_filmstrip(
        alma_manifest, out_dir / "alma_motion", max_frames=max_frames, tile_max_w=tile_max_w
    )

    man_w = json.loads(win7_manifest.read_text(encoding="utf-8"))
    man_a = json.loads(alma_manifest.read_text(encoding="utf-8"))
    dir_w = win7_manifest.parent
    dir_a = alma_manifest.parent

    trig_w = float(man_w.get("actual_trigger_ms", man_w.get("trigger_delay_ms", 0.0)))
    trig_a = float(man_a.get("actual_trigger_ms", man_a.get("trigger_delay_ms", 0.0)))
    frames_w = man_w["frames"]
    frames_a = man_a["frames"]

    # Common trigger-relative timeline checkpoints (ms)
    span_w = max(120.0, (m_w["active_duration_ms"] or 350.0) + 120.0)
    span_a = max(120.0, (m_a["active_duration_ms"] or 350.0) + 120.0)
    span = min(1000.0, max(span_w, span_a))
    slots = [-40.0] + [round(span * k / max(1, max_frames - 2), 1) for k in range(1, max_frames)]

    def nearest_frame(flist: list[dict[str, Any]], trig: float, target_dt: float) -> tuple[dict[str, Any], float]:
        best = min(flist, key=lambda f: abs((float(f["t_ms"]) - trig) - target_dt))
        return best, float(best["t_ms"]) - trig

    sample_w = read_png(dir_w / frames_w[0]["file"])
    scale_ratio = min(1.0, float(tile_max_w) / max(1, sample_w.w))
    tw = max(48, int(round(sample_w.w * scale_ratio)))
    th = max(36, int(round(sample_w.h * scale_ratio)))

    hdr_h = 20
    gap = 3
    row_gap = 6
    canvas_w = len(slots) * tw + max(0, len(slots) - 1) * gap
    canvas_h = (hdr_h + th) * 2 + row_gap
    canvas = RgbImage(canvas_w, canvas_h, fill=(20, 24, 32))

    aligned_pairs = []
    for col, dt in enumerate(slots):
        ox = col * (tw + gap)
        fw, actual_dt_w = nearest_frame(frames_w, trig_w, dt)
        fa, actual_dt_a = nearest_frame(frames_a, trig_a, dt)
        iw = read_png(dir_w / fw["file"]).resize_box(tw, th)
        ia = read_png(dir_a / fa["file"]).resize_box(tw, th)

        sw_sign = "+" if actual_dt_w >= 0 else ""
        sa_sign = "+" if actual_dt_a >= 0 else ""
        canvas.draw_text(ox + 4, 6, f"W7 {sw_sign}{int(round(actual_dt_w))}MS", (180, 225, 255), scale=1)
        canvas.paste(iw, ox, hdr_h)

        row2_y = hdr_h + th + row_gap
        canvas.draw_text(ox + 4, row2_y + 6, f"AL {sa_sign}{int(round(actual_dt_a))}MS", (190, 255, 195), scale=1)
        canvas.paste(ia, ox, row2_y + hdr_h)

        aligned_pairs.append(
            {
                "target_dt_ms": dt,
                "win7_file": fw["file"],
                "win7_dt_ms": round(actual_dt_w, 2),
                "alma_file": fa["file"],
                "alma_dt_ms": round(actual_dt_a, 2),
            }
        )

    dual_path = out_dir / "dual_filmstrip.png"
    write_png(dual_path, canvas)

    report = {
        "scene_win7": m_w["scene"],
        "scene_alma": m_a["scene"],
        "win7_fps": m_w["measured_fps"],
        "alma_fps": m_a["measured_fps"],
        "win7_active_duration_ms": m_w["active_duration_ms"],
        "alma_active_duration_ms": m_a["active_duration_ms"],
        "duration_delta_ms": round(m_a["active_duration_ms"] - m_w["active_duration_ms"], 2),
        "win7_onset_latency_ms": m_w["onset_latency_ms"],
        "alma_onset_latency_ms": m_a["onset_latency_ms"],
        "aligned_slots": aligned_pairs,
        "dual_filmstrip": str(dual_path),
    }
    (out_dir / "dual_motion_report.json").write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
    return report


def analyze_glass_optics(meta_path: Path, out_path: Path) -> dict[str, Any]:
    """Invert real DWM glass transmission/alpha, tint RGB, and Gaussian blur sigma from calibration images."""
    meta = json.loads(meta_path.read_text(encoding="utf-8"))
    base_dir = meta_path.parent

    def mean_rgb(img: RgbImage, rect: dict[str, Any]) -> tuple[float, float, float]:
        sub = img.crop(rect["x"], rect["y"], rect["w"], rect["h"])
        d = sub.data
        n = sub.w * sub.h
        sr = sg = sb = 0.0
        for i in range(0, n * 3, 3):
            sr += d[i]
            sg += d[i + 1]
            sb += d[i + 2]
        return (sr / max(1, n), sg / max(1, n), sb / max(1, n))

    def estimate_blur_sigma(img: RgbImage, strip: dict[str, Any]) -> dict[str, Any]:
        sub = img.crop(strip["x"], strip["y"], strip["w"], strip["h"])
        # Average vertical luminance profile across the 1px Black|White vertical edge
        profile = []
        d = sub.data
        for x in range(sub.w):
            acc = 0.0
            for y in range(sub.h):
                i = (y * sub.w + x) * 3
                acc += 0.299 * d[i] + 0.587 * d[i + 1] + 0.114 * d[i + 2]
            profile.append(acc / max(1, sub.h))

        # First derivative = Line Spread Function (LSF)
        lsf = [max(0.0, profile[i + 1] - profile[i]) for i in range(len(profile) - 1)]
        total_w = sum(lsf)
        if total_w < 1e-3:
            return {"sigma_moment_px": 0.0, "sigma_fwhm_px": 0.0, "edge_contrast": 0.0}

        # Second central moment of LSF = Gaussian sigma^2
        mean_x = sum((i + 0.5) * v for i, v in enumerate(lsf)) / total_w
        var_x = sum(((i + 0.5 - mean_x) ** 2) * v for i, v in enumerate(lsf)) / total_w
        sigma_moment = math.sqrt(max(0.0, var_x))

        # FWHM estimate (robust against long tails / reflection streaks)
        peak = max(lsf)
        half = peak * 0.5
        above = [i for i, v in enumerate(lsf) if v >= half]
        fwhm = (above[-1] - above[0] + 1) if above else 0.0
        sigma_fwhm = fwhm / 2.35482

        return {
            "sigma_moment_px": round(sigma_moment, 2),
            "sigma_fwhm_px": round(sigma_fwhm, 2),
            "fwhm_px": round(fwhm, 2),
            "edge_contrast_luma": round(profile[-1] - profile[0], 2),
        }

    def solve_state(png_name: str) -> dict[str, Any]:
        img = read_png(base_dir / png_name)
        blk = mean_rgb(img, meta["black_glass_patch"])
        wht = mean_rgb(img, meta["white_glass_patch"])
        trans = [(wht[c] - blk[c]) / 255.0 for c in range(3)]
        alpha = [max(0.0, min(1.0, 1.0 - trans[c])) for c in range(3)]
        tint = [min(255.0, blk[c] / alpha[c]) if alpha[c] > 0.02 else 0.0 for c in range(3)]
        blur = estimate_blur_sigma(img, meta["step_edge_strip"])
        return {
            "black_glass_mean_rgb": [round(v, 2) for v in blk],
            "white_glass_mean_rgb": [round(v, 2) for v in wht],
            "transmission_rgb": [round(v, 4) for v in trans],
            "effective_alpha_rgb": [round(v, 4) for v in alpha],
            "effective_alpha_mean": round(sum(alpha) / 3.0, 4),
            "inferred_tint_base_rgb": [round(v, 1) for v in tint],
            "blur_psf": blur,
        }

    result = {
        "source_meta": str(meta_path),
        "dwm_colorization_argb_hex": meta.get("dwm_colorization_argb_hex"),
        "dwm_opaque_blend": meta.get("dwm_opaque_blend"),
        "active": solve_state(meta["active_png"]),
        "backdrop": solve_state(meta["backdrop_png"]),
    }
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text(json.dumps(result, indent=2) + "\n", encoding="utf-8")
    return result


def extract_tar_safe(tar_path: Path, dest_dir: Path) -> int:
    """Safely extract flat files from a tar archive into dest_dir (preventing path traversal)."""
    import tarfile

    dest_dir.mkdir(parents=True, exist_ok=True)
    dest_abs = dest_dir.resolve()
    count = 0
    with tarfile.open(tar_path, "r:*") as tf:
        for member in tf.getmembers():
            if not member.isfile():
                continue
            safe_name = Path(member.name).name
            if not safe_name or safe_name in (".", ".."):
                continue
            target = (dest_abs / safe_name).resolve()
            if target.parent != dest_abs:
                continue
            src = tf.extractfile(member)
            if src is None:
                continue
            with src:
                target.write_bytes(src.read())
            count += 1
    return count


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Aero7 pure-stdlib visual diff, Filmstrip & DWM optics analyzer.")
    sub = parser.add_subparsers(dest="cmd", required=True)

    p_cmp = sub.add_parser("compare", help="Compare Win7 and AlmaLinux PNG screenshots (optional ROI)")
    p_cmp.add_argument("--win7", type=Path, required=True)
    p_cmp.add_argument("--alma", type=Path, required=True)
    p_cmp.add_argument("--out", type=Path, required=True)
    p_cmp.add_argument("--roi", type=str, default=None, help="x,y,w,h")
    p_cmp.add_argument("--zoom", type=int, default=3)

    p_fs = sub.add_parser("filmstrip", help="Build Filmstrip & motion curve report from a motion_manifest.json")
    p_fs.add_argument("--manifest", type=Path, required=True)
    p_fs.add_argument("--out", type=Path, required=True)
    p_fs.add_argument("--max-frames", type=int, default=10)
    p_fs.add_argument("--tile-max-w", type=int, default=240)

    p_dfc = sub.add_parser("filmstrip-compare", help="Build dual stacked Win7 vs Alma timeline Filmstrip")
    p_dfc.add_argument("--win7-manifest", type=Path, required=True)
    p_dfc.add_argument("--alma-manifest", type=Path, required=True)
    p_dfc.add_argument("--out", type=Path, required=True)
    p_dfc.add_argument("--max-frames", type=int, default=8)
    p_dfc.add_argument("--tile-max-w", type=int, default=220)

    p_opt = sub.add_parser("optics", help="Invert DWM glass alpha, tint, and blur sigma from calibration PNGs")
    p_opt.add_argument("--meta", type=Path, required=True)
    p_opt.add_argument("--out", type=Path, required=True)

    p_tar = sub.add_parser("untar", help="Safely extract a tar archive into a destination directory")
    p_tar.add_argument("--tar", type=Path, required=True)
    p_tar.add_argument("--dest", type=Path, required=True)

    args = parser.parse_args(argv)
    if args.cmd == "compare":
        res = compare_images(args.win7, args.alma, args.out, roi=parse_roi(args.roi), zoom=args.zoom)
        print(json.dumps(res, indent=2))
    elif args.cmd == "filmstrip":
        res = build_filmstrip(args.manifest, args.out, max_frames=args.max_frames, tile_max_w=args.tile_max_w)
        print(json.dumps({k: v for k, v in res.items() if k != "curve"}, indent=2))
    elif args.cmd == "filmstrip-compare":
        res = compare_filmstrips(
            args.win7_manifest, args.alma_manifest, args.out, max_frames=args.max_frames, tile_max_w=args.tile_max_w
        )
        print(json.dumps(res, indent=2))
    elif args.cmd == "optics":
        res = analyze_glass_optics(args.meta, args.out)
        print(json.dumps(res, indent=2))
    elif args.cmd == "untar":
        n = extract_tar_safe(args.tar, args.dest)
        print(json.dumps({"extracted_files": n, "dest": str(args.dest)}))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
