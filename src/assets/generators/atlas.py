#!/usr/bin/env python3
"""
Clean-Room Open-Source Aero7 Glass 9-Slice & Shell Sprite Atlas Generator.

100% original procedural RGBA8 PNG synthesis using pure Python 3 stdlib (zero pip deps,
ADR-0001 L3 & L4). Generates `dist/atlas/` + `atlas.json`, consumed natively by `aero7-dwm`
(and optionally overlaid by local gitignored BYOA `aero.msstyles` / `explorer.exe` sprites
compiled by `src/tools/win_asset_converter.py --compile-atlas`).
"""

from __future__ import annotations

import json
import math
import struct
import zlib
from pathlib import Path
from typing import Any

PNG_SIG = b"\x89PNG\r\n\x1a\n"
ATLAS_SCHEMA_VERSION = "1.0.0"


def _png_chunk(ctype: bytes, payload: bytes) -> bytes:
    crc = zlib.crc32(ctype)
    crc = zlib.crc32(payload, crc) & 0xFFFFFFFF
    return struct.pack(">I", len(payload)) + ctype + payload + struct.pack(">I", crc)


def encode_rgba_png(w: int, h: int, rgba: bytes | bytearray) -> bytes:
    """Encode an unpremultiplied 8-bit RGBA buffer into a lossless PNG."""
    ihdr = struct.pack(">IIBBBBB", w, h, 8, 6, 0, 0, 0)
    stride = w * 4
    rows = bytearray((stride + 1) * h)
    for y in range(h):
        d = y * (stride + 1)
        rows[d] = 0
        s = y * stride
        rows[d + 1 : d + 1 + stride] = rgba[s : s + stride]
    idat = zlib.compress(bytes(rows), level=6)
    return PNG_SIG + _png_chunk(b"IHDR", ihdr) + _png_chunk(b"IDAT", idat) + _png_chunk(b"IEND", b"")


def _clamp01(v: float) -> float:
    return 0.0 if v < 0.0 else (1.0 if v > 1.0 else v)


def _smoothstep(e0: float, e1: float, x: float) -> float:
    if abs(e1 - e0) < 1e-9:
        return 1.0 if x >= e1 else 0.0
    t = _clamp01((x - e0) / (e1 - e0))
    return t * t * (3.0 - 2.0 * t)


def _mix(a: float, b: float, t: float) -> float:
    return a + (b - a) * t


def _sd_round_rect(px: float, py: float, hx: float, hy: float, r: float) -> float:
    qx = abs(px) - hx + r
    qy = abs(py) - hy + r
    return math.hypot(max(qx, 0.0), max(qy, 0.0)) + min(max(qx, qy), 0.0) - r


def _blend_px(buf: bytearray, w: int, h: int, x: int, y: int, r: float, g: float, b: float, a: float) -> None:
    if x < 0 or y < 0 or x >= w or y >= h or a <= 0.001:
        return
    idx = (y * w + x) * 4
    sa = _clamp01(a)
    da = buf[idx + 3] / 255.0
    oa = sa + da * (1.0 - sa)
    if oa <= 1e-6:
        return
    dr = buf[idx] / 255.0
    dg = buf[idx + 1] / 255.0
    db = buf[idx + 2] / 255.0
    orr = (_clamp01(r) * sa + dr * da * (1.0 - sa)) / oa
    og = (_clamp01(g) * sa + dg * da * (1.0 - sa)) / oa
    ob = (_clamp01(b) * sa + db * da * (1.0 - sa)) / oa
    buf[idx] = int(round(_clamp01(orr) * 255.0))
    buf[idx + 1] = int(round(_clamp01(og) * 255.0))
    buf[idx + 2] = int(round(_clamp01(ob) * 255.0))
    buf[idx + 3] = int(round(_clamp01(oa) * 255.0))


def synthesize_start_orb_png(state: str = "normal", size: int = 66) -> bytes:
    """Synthesize a crisp 66x66 clean-room Win7 Aero glossy Start Orb (normal/hover/pressed)."""
    buf = bytearray(size * size * 4)
    cx = (size - 1) * 0.5
    cy = (size - 1) * 0.5
    radius = size * 0.42
    glow_boost = 1.0 if state == "hover" else (0.72 if state == "pressed" else 0.0)
    press_shift = 1.0 if state == "pressed" else 0.0

    for y in range(size):
        for x in range(size):
            dx = x - cx
            dy = y - cy - press_shift * 0.5
            d = math.hypot(dx, dy)
            nx = dx / radius
            ny = dy / radius

            # Soft outer luminous cyan aura on hover / subtle drop halo otherwise
            if d > radius:
                if state == "hover" and d < radius * 1.18:
                    ga = (1.0 - _smoothstep(radius, radius * 1.18, d)) * 0.48
                    _blend_px(buf, size, size, x, y, 0.32, 0.85, 1.0, ga)
                elif d < radius * 1.08:
                    sa = (1.0 - _smoothstep(radius, radius * 1.08, d)) * 0.28
                    _blend_px(buf, size, size, x, y, 0.02, 0.06, 0.12, sa)
                continue

            mask = 1.0 - _smoothstep(radius - 1.35, radius + 0.15, d)
            # Base sapphire-teal sphere gradient
            v = _clamp01((ny + 1.0) * 0.5)
            r = _mix(0.03, 0.08, v) + 0.06 * glow_boost
            g = _mix(0.20, 0.52, v) + 0.16 * glow_boost
            b = _mix(0.42, 0.78, v) + 0.18 * glow_boost

            # Bottom cyan internal caustic glow (stronger on hover)
            caustic = math.exp(-((nx * 1.15) ** 2 + ((ny - 0.62) * 1.45) ** 2) * 2.6)
            c_strength = 0.78 if state == "hover" else (0.36 if state == "pressed" else 0.56)
            r += 0.20 * caustic * c_strength
            g += 0.72 * caustic * c_strength
            b += 0.92 * caustic * c_strength

            # 4 curved glazed window panes centered in the orb
            wx = nx * 1.05
            wy = ny * 1.05 - 0.05 * math.sin(nx * 3.1)
            pane_x = abs(wx)
            pane_y = abs(wy)
            if 0.055 < pane_x < 0.49 and 0.055 < pane_y < 0.46:
                edge_aa = (
                    _smoothstep(0.055, 0.095, pane_x)
                    * (1.0 - _smoothstep(0.45, 0.49, pane_x))
                    * _smoothstep(0.055, 0.095, pane_y)
                    * (1.0 - _smoothstep(0.42, 0.46, pane_y))
                )
                if wx < 0 and wy < 0:
                    pr, pg, pb = 0.95, 0.30, 0.12  # Red-orange
                elif wx >= 0 and wy < 0:
                    pr, pg, pb = 0.48, 0.79, 0.11  # Lime-green
                elif wx < 0 and wy >= 0:
                    pr, pg, pb = 0.11, 0.62, 0.96  # Azure-blue
                else:
                    pr, pg, pb = 0.99, 0.76, 0.08  # Amber-gold
                pane_hi = 0.18 * (1.0 - _clamp01((ny + 0.5) * 0.9))
                blend_k = 0.94 * edge_aa
                r = _mix(r, pr + pane_hi, blend_k)
                g = _mix(g, pg + pane_hi, blend_k)
                b = _mix(b, pb + pane_hi, blend_k)

            # Upper crystal specular dome reflection
            dome_d = math.hypot(nx * 0.95, (ny + 0.42) * 1.45)
            dome = (1.0 - _smoothstep(0.10, 0.88, dome_d)) * _smoothstep(0.15, -0.35, ny)
            dome_k = 0.68 if state == "hover" else (0.38 if state == "pressed" else 0.58)
            r += 0.95 * dome * dome_k
            g += 0.98 * dome * dome_k
            b += 1.00 * dome * dome_k

            # Crisp double crystal rim (bright inner specular + dark outer steel edge)
            inner_rim = _smoothstep(radius - 3.0, radius - 1.7, d) * (1.0 - _smoothstep(radius - 1.5, radius - 0.5, d))
            outer_rim = _smoothstep(radius - 1.3, radius - 0.4, d)
            r = _mix(r, 0.90, inner_rim * (0.85 if state == "hover" else 0.68))
            g = _mix(g, 0.97, inner_rim * (0.90 if state == "hover" else 0.72))
            b = _mix(b, 1.00, inner_rim * (0.95 if state == "hover" else 0.78))
            r = _mix(r, 0.04, outer_rim * 0.85)
            g = _mix(g, 0.10, outer_rim * 0.85)
            b = _mix(b, 0.18, outer_rim * 0.85)

            _blend_px(buf, size, size, x, y, r, g, b, mask)

    return encode_rgba_png(size, size, buf)


def synthesize_user_avatar_frame_png(size: int = 80) -> bytes:
    """Synthesize Win7 80x80 double-crystal translucent user avatar frame (with 60x60 clear hole)."""
    buf = bytearray(size * size * 4)
    half = size * 0.5
    inner_half = 30.0
    for y in range(size):
        for x in range(size):
            px = x + 0.5 - half
            py = y + 0.5 - half
            d_out = _sd_round_rect(px, py, half - 3.0, half - 3.0, 6.0)
            d_in = _sd_round_rect(px, py, inner_half, inner_half, 3.0)
            if d_out > 0.6:
                sh = math.exp(-max(0.0, d_out) * 0.95) * 0.34
                _blend_px(buf, size, size, x, y, 0.02, 0.05, 0.10, sh)
                continue
            if d_in < -0.6:
                continue
            out_a = 1.0 - _smoothstep(-0.6, 0.6, d_out)
            in_a = _smoothstep(-0.6, 0.6, d_in)
            ring_a = out_a * in_a
            sheen = _clamp01(1.0 - (y / float(size)) * 1.35) * 0.36
            r = 0.74 + sheen * 0.25
            g = 0.86 + sheen * 0.14
            b = 0.96 + sheen * 0.04
            alpha = 0.42 + sheen * 0.30
            outer_dark = _smoothstep(-1.4, -0.3, d_out)
            inner_white = _smoothstep(-2.4, -1.4, d_out) * (1.0 - _smoothstep(-1.1, -0.3, d_out))
            hole_rim = 1.0 - _smoothstep(0.0, 1.4, abs(d_in))
            r = _mix(r, 1.0, inner_white * 0.92)
            g = _mix(g, 1.0, inner_white * 0.95)
            b = _mix(b, 1.0, inner_white * 0.98)
            r = _mix(r, 0.08, outer_dark * 0.75 + hole_rim * 0.48)
            g = _mix(g, 0.16, outer_dark * 0.75 + hole_rim * 0.48)
            b = _mix(b, 0.28, outer_dark * 0.75 + hole_rim * 0.48)
            alpha = max(alpha, max(inner_white * 0.86, outer_dark * 0.82, hole_rim * 0.72))
            _blend_px(buf, size, size, x, y, r, g, b, alpha * ring_a)
    return encode_rgba_png(size, size, buf)


def synthesize_reflection_png(w: int = 256, h: int = 128) -> bytes:
    """Synthesize seamless screen-space diagonal Win7 Aero glass reflection streaks."""
    buf = bytearray(w * h * 4)
    for y in range(h):
        vy = y / float(h)
        for x in range(w):
            vx = x / float(w)
            diag = (vx + vy * 0.5) % 1.0
            b1 = _smoothstep(0.05, 0.18, diag) * (1.0 - _smoothstep(0.18, 0.36, diag))
            b2 = _smoothstep(0.46, 0.55, diag) * (1.0 - _smoothstep(0.55, 0.69, diag))
            b3 = _smoothstep(0.76, 0.83, diag) * (1.0 - _smoothstep(0.83, 0.92, diag))
            a = _clamp01(b1 * 0.42 + b2 * 0.24 + b3 * 0.14)
            idx = (y * w + x) * 4
            buf[idx] = 240
            buf[idx + 1] = 248
            buf[idx + 2] = 255
            buf[idx + 3] = int(round(a * 255.0))
    return encode_rgba_png(w, h, buf)


def synthesize_taskbar_tile_strip_png(w: int = 60, frame_h: int = 40, frames: int = 10) -> bytes:
    """Synthesize 10-frame 60x400 Win7 Superbar tile state strip (clean-room IMAGE_1014 equivalent)."""
    h = frame_h * frames
    buf = bytearray(w * h * 4)
    # Per-frame (fill_rgb, fill_alpha, border_alpha, sheen_alpha, edges_only)
    specs = [
        ((0.55, 0.72, 0.90), 0.18, 0.48, 0.14, False),  # 0: Running normal
        ((0.72, 0.88, 1.00), 0.34, 0.72, 0.24, False),  # 1: Running hover
        ((0.78, 0.92, 1.00), 0.46, 0.88, 0.32, False),  # 2: Active focused
        ((0.86, 0.95, 1.00), 0.54, 0.94, 0.38, False),  # 3: Active hover
        ((0.36, 0.54, 0.74), 0.42, 0.82, 0.10, False),  # 4: Pressed
        ((0.98, 0.56, 0.12), 0.76, 0.92, 0.28, False),  # 5: Attention flash
        ((0.40, 0.52, 0.66), 0.14, 0.36, 0.08, False),  # 6: Minimized
        ((0.80, 0.92, 1.00), 0.00, 0.42, 0.00, True),   # 7: Unrunning hover (M17.3 etched sides)
        ((0.82, 0.94, 1.00), 0.10, 0.52, 0.10, True),   # 8: Unrunning hover bright
        ((0.68, 0.86, 1.00), 0.28, 0.64, 0.18, False),  # 9: Group stacked back card
    ]
    for fi, (rgb, fa, ba, sa, edges_only) in enumerate(specs[:frames]):
        y0 = fi * frame_h
        for ly in range(frame_h):
            ny = ly / max(1.0, frame_h - 1.0)
            for lx in range(w):
                px = lx + 0.5 - w * 0.5
                py = ly + 0.5 - frame_h * 0.5
                if edges_only:
                    vert_fade = math.sin(ny * math.pi)
                    near_side = (lx <= 1 or lx >= w - 2)
                    if near_side:
                        _blend_px(buf, w, h, lx, y0 + ly, 0.94, 0.98, 1.0, ba * vert_fade)
                    continue
                d = _sd_round_rect(px, py, w * 0.5 - 1.5, frame_h * 0.5 - 1.5, 3.0)
                if d > 0.6:
                    continue
                cov = 1.0 - _smoothstep(-0.6, 0.6, d)
                top_gloss = sa * (1.0 if ny < 0.46 else 0.0) * (1.0 - ny * 0.8)
                rr = _clamp01(rgb[0] + top_gloss)
                gg = _clamp01(rgb[1] + top_gloss)
                bb = _clamp01(rgb[2] + top_gloss)
                border_w = _smoothstep(-1.4, -0.3, d)
                rr = _mix(rr, 0.96, border_w * ba)
                gg = _mix(gg, 0.99, border_w * ba)
                bb = _mix(bb, 1.00, border_w * ba)
                a_out = max(fa + top_gloss * 0.4, border_w * ba) * cov
                _blend_px(buf, w, h, lx, y0 + ly, rr, gg, bb, a_out)
    return encode_rgba_png(w, h, buf)


def _draw_line_aa(buf: bytearray, w: int, h: int, x0: float, y0: float, x1: float, y1: float, thickness: float, rgba: tuple[float, float, float, float]) -> None:
    dx = x1 - x0
    dy = y1 - y0
    len2 = max(1e-6, dx * dx + dy * dy)
    pad = int(math.ceil(thickness + 2))
    min_x = max(0, int(min(x0, x1)) - pad)
    max_x = min(w - 1, int(max(x0, x1)) + pad)
    min_y = max(0, int(min(y0, y1)) - pad)
    max_y = min(h - 1, int(max(y0, y1)) + pad)
    half_t = thickness * 0.5
    for y in range(min_y, max_y + 1):
        for x in range(min_x, max_x + 1):
            t = _clamp01(((x + 0.5 - x0) * dx + (y + 0.5 - y0) * dy) / len2)
            dist = math.hypot(x + 0.5 - (x0 + t * dx), y + 0.5 - (y0 + t * dy))
            cov = 1.0 - _smoothstep(half_t - 0.5, half_t + 0.65, dist)
            if cov > 0.01:
                _blend_px(buf, w, h, x, y, rgba[0], rgba[1], rgba[2], rgba[3] * cov)


def synthesize_tray_glyph_png(kind: str, size: int = 24) -> bytes:
    """Synthesize crisp 24x24 white Win7 Superbar notification tray icon sprites."""
    buf = bytearray(size * size * 4)
    wht = (0.96, 0.985, 1.0, 0.96)
    shd = (0.02, 0.06, 0.14, 0.58)
    red = (0.98, 0.28, 0.22, 0.98)

    def draw_rect(x0: int, y0: int, rw: int, rh: int, col: tuple[float, float, float, float]) -> None:
        for yy in range(y0, y0 + rh):
            for xx in range(x0, x0 + rw):
                _blend_px(buf, size, size, xx, yy, *col)

    if kind == "chevron":
        _draw_line_aa(buf, size, size, 6.5, 14.5, 12.0, 8.8, 2.2, shd)
        _draw_line_aa(buf, size, size, 12.0, 8.8, 17.5, 14.5, 2.2, shd)
        _draw_line_aa(buf, size, size, 6.5, 13.8, 12.0, 8.2, 1.8, wht)
        _draw_line_aa(buf, size, size, 12.0, 8.2, 17.5, 13.8, 1.8, wht)
    elif kind == "action_center":
        _draw_line_aa(buf, size, size, 6.5, 5.0, 6.5, 19.5, 2.0, shd)
        _draw_line_aa(buf, size, size, 6.0, 4.5, 6.0, 19.0, 1.6, wht)
        for y in range(5, 14):
            wave = int(round(math.sin((y - 5) * 0.4) * 0.8))
            for x in range(7, 19):
                wy = y + int(round(math.sin((x - 7) * 0.5) * 1.1))
                _blend_px(buf, size, size, x + 1, wy + 1 + wave, *shd)
                _blend_px(buf, size, size, x, wy + wave, 0.95, 0.98, 1.0, 0.92)
    elif kind == "network_wired":
        # Classic Win7 monitor + ethernet plug outline
        draw_rect(4, 5, 16, 11, shd)
        draw_rect(3, 4, 16, 11, wht)
        draw_rect(5, 6, 12, 7, (0.14, 0.34, 0.56, 0.85))
        draw_rect(9, 15, 4, 2, wht)
        draw_rect(6, 17, 10, 2, wht)
    elif kind == "network_wifi":
        for i in range(5):
            bh = 3 + i * 3
            draw_rect(3 + i * 4, 19 - bh, 3, bh, wht)
    elif kind in ("volume_high", "volume_muted"):
        draw_rect(3, 9, 4, 6, wht)
        for x in range(7, 13):
            t = (x - 7) / 5.0
            top = int(round(9 - t * 4))
            bot = int(round(15 + t * 4))
            draw_rect(x, top, 1, bot - top, wht)
        if kind == "volume_muted":
            _draw_line_aa(buf, size, size, 15.0, 9.0, 21.0, 15.0, 2.0, red)
            _draw_line_aa(buf, size, size, 21.0, 9.0, 15.0, 15.0, 2.0, red)
        else:
            for rad in (4.5, 7.6):
                for deg in range(-42, 43, 6):
                    a = math.radians(deg)
                    _blend_px(buf, size, size, int(round(12.5 + math.cos(a) * rad)), int(round(12.0 + math.sin(a) * rad)), *wht)
    elif kind == "battery":
        draw_rect(9, 3, 6, 2, wht)
        draw_rect(6, 5, 12, 16, wht)
        draw_rect(8, 7, 8, 12, (0.14, 0.30, 0.48, 0.85))
        draw_rect(8, 9, 8, 10, (0.42, 0.94, 0.52, 0.96))

    return encode_rgba_png(size, size, buf)


def synthesize_shortcut_arrow_png(size: int = 18) -> bytes:
    """Synthesize Win7 18x18 classic white-framed blue curved shortcut arrow emblem."""
    buf = bytearray(size * size * 4)
    for y in range(size):
        for x in range(size):
            px = x + 0.5 - size * 0.5
            py = y + 0.5 - size * 0.5
            d = _sd_round_rect(px, py, size * 0.5 - 1.2, size * 0.5 - 1.2, 2.0)
            if d > 0.6:
                continue
            cov = 1.0 - _smoothstep(-0.6, 0.6, d)
            border = _smoothstep(-1.4, -0.3, d)
            r = _mix(0.98, 0.36, border)
            g = _mix(0.99, 0.44, border)
            b = _mix(1.00, 0.54, border)
            _blend_px(buf, size, size, x, y, r, g, b, 0.96 * cov)
    blue = (0.08, 0.42, 0.86, 0.98)
    _draw_line_aa(buf, size, size, 4.5, 13.5, 12.5, 5.5, 2.4, blue)
    _draw_line_aa(buf, size, size, 7.0, 5.5, 12.8, 5.5, 2.2, blue)
    _draw_line_aa(buf, size, size, 12.5, 5.5, 12.5, 11.2, 2.2, blue)
    return encode_rgba_png(size, size, buf)


def synthesize_clock_dial_png(size: int = 136) -> bytes:
    """Synthesize crisp 136x136 Win7 glass analog clock dial face (bezel + 12/60 ticks + dome)."""
    buf = bytearray(size * size * 4)
    cx = (size - 1) * 0.5
    cy = (size - 1) * 0.5
    rad = size * 0.46
    for y in range(size):
        for x in range(size):
            dx = x - cx
            dy = y - cy
            d = math.hypot(dx, dy)
            if d > rad + 2.0:
                continue
            if d > rad:
                sh = (1.0 - _smoothstep(rad, rad + 2.0, d)) * 0.25
                _blend_px(buf, size, size, x, y, 0.04, 0.10, 0.18, sh)
                continue
            cov = 1.0 - _smoothstep(rad - 1.2, rad, d)
            ny = dy / rad
            # Soft pale blue-white porcelain face + subtle metallic silver outer bezel
            if d > rad - 5.5:
                v = _clamp01((ny + 1.0) * 0.5)
                r = _mix(0.86, 0.48, v)
                g = _mix(0.92, 0.62, v)
                b = _mix(0.98, 0.78, v)
                _blend_px(buf, size, size, x, y, r, g, b, 0.96 * cov)
            else:
                v = _clamp01((ny + 1.0) * 0.5)
                r = _mix(0.99, 0.91, v)
                g = _mix(1.00, 0.95, v)
                b = _mix(1.00, 0.99, v)
                # Subtle top curved glass dome highlight
                dome = _smoothstep(0.15, -0.85, ny) * (1.0 - _smoothstep(rad * 0.4, rad * 0.9, d)) * 0.12
                _blend_px(buf, size, size, x, y, r + dome, g + dome, b + dome, 0.98 * cov)

    # 60 minute ticks + 12 bold sapphire-slate hour ticks
    for i in range(60):
        ang = (i / 60.0) * 2.0 * math.pi - math.pi * 0.5
        is_hour = (i % 5 == 0)
        is_cardinal = (i % 15 == 0)
        r0 = rad - (15.5 if is_cardinal else (13.0 if is_hour else 9.5))
        r1 = rad - 6.8
        col = (0.10, 0.24, 0.42, 0.96) if is_hour else (0.48, 0.58, 0.68, 0.75)
        lw = 2.4 if is_cardinal else (1.8 if is_hour else 1.0)
        _draw_line_aa(
            buf, size, size,
            cx + math.cos(ang) * r0, cy + math.sin(ang) * r0,
            cx + math.cos(ang) * r1, cy + math.sin(ang) * r1,
            lw, col,
        )
    return encode_rgba_png(size, size, buf)


def generate_atlas_assets(atlas_dir: Path) -> dict[str, Any]:
    """Generate the complete 100% open-source clean-room AeroThemeAtlas into `atlas_dir`."""
    atlas_dir.mkdir(parents=True, exist_ok=True)
    sprites: dict[str, dict[str, Any]] = {}

    def save_entry(
        key: str,
        filename: str,
        png_bytes: bytes,
        width: int,
        height: int,
        *,
        nine_slice: list[int] | None = None,
        frames: int = 1,
    ) -> None:
        (atlas_dir / filename).write_bytes(png_bytes)
        sprites[key] = {
            "file": filename,
            "width": width,
            "height": height,
            "frames": frames,
            "nine_slice": nine_slice or [0, 0, 0, 0],
            "origin": "clean-room",
        }

    save_entry("start_orb_normal", "start_orb_normal.png", synthesize_start_orb_png("normal", 66), 66, 66)
    save_entry("start_orb_hover", "start_orb_hover.png", synthesize_start_orb_png("hover", 66), 66, 66)
    save_entry("start_orb_pressed", "start_orb_pressed.png", synthesize_start_orb_png("pressed", 66), 66, 66)
    save_entry("user_avatar_frame", "user_avatar_frame.png", synthesize_user_avatar_frame_png(80), 80, 80, nine_slice=[10, 10, 10, 10])
    save_entry("reflection", "reflection.png", synthesize_reflection_png(256, 128), 256, 128)
    save_entry("taskbar_tile_strip", "taskbar_tile_strip.png", synthesize_taskbar_tile_strip_png(60, 40, 10), 60, 400, nine_slice=[6, 6, 6, 6], frames=10)
    save_entry("shortcut_arrow", "shortcut_arrow.png", synthesize_shortcut_arrow_png(18), 18, 18)
    save_entry("clock_dial", "clock_dial.png", synthesize_clock_dial_png(136), 136, 136)

    for tray_key in ("chevron", "action_center", "network_wired", "network_wifi", "volume_high", "volume_muted", "battery"):
        fname = f"tray_{tray_key}.png"
        save_entry(f"tray_{tray_key}", fname, synthesize_tray_glyph_png(tray_key, 24), 24, 24)

    manifest: dict[str, Any] = {
        "schema_version": ATLAS_SCHEMA_VERSION,
        "source_mode": "clean-room",
        "dpi_baseline": 120,
        "sprites": sprites,
    }
    manifest_text = json.dumps(manifest, ensure_ascii=False, indent=2) + "\n"
    (atlas_dir / "atlas.json").write_bytes(manifest_text.replace("\r\n", "\n").encode("utf-8"))
    return manifest
