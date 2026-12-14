#!/usr/bin/env python3
"""
Aero7 Glass - Multi-Size Binary XCursor Compiler (24/32/48px) & Crystal Sound Themes.

Pure Python 3 stdlib (`io`, `math`, `struct`, `wave`), zero third-party deps:
  - Compiles binary XCursor files embedding 32px, 24px, and 48px nominal sizes per cursor
    for crisp 100% / 125% / 150% / 200% Wayland cursor scaling
  - 12-frame animated glowing turquoise Aero loading rings (`watch`, `left_ptr_watch`)
  - Crisp Aero white pointing hand (`hand2`) with dark charcoal outline, knuckle creases & shadow
  - 7 pure-Python stereo 16-bit PCM WAV crystal-glass Freedesktop sound schemes
"""

from __future__ import annotations

import io
import math
import struct
import wave
from pathlib import Path

# Embedded XCursor nominal sizes (32px first so legacy single-chunk readers see 32x32 first;
# libXcursor scans all TOC entries and selects the exact/closest size for 100%-200% scaling).
CURSOR_SIZES: tuple[int, ...] = (32, 24, 48, 64)

# Official 3-tier Windows 7 Aero cursor scheme metadata (Standard / Large / Extra Large)
# Format: (theme_id, display_comment, glyph_scale_in_canvas, nominal_sizes)
AERO7_CURSOR_THEMES: tuple[tuple[str, str, float, tuple[int, ...]], ...] = (
    (
        "Aero7-Cursors",
        "Glossy Aero7 Glass multi-size XCursor theme (Windows Aero standard)",
        0.78,
        CURSOR_SIZES,
    ),
    (
        "Aero7-Cursors-Large",
        "Glossy Aero7 Glass multi-size XCursor theme (Windows Aero Large)",
        0.98,
        CURSOR_SIZES,
    ),
    (
        "Aero7-Cursors-XL",
        "Glossy Aero7 Glass multi-size XCursor theme (Windows Aero Extra Large)",
        1.14,
        CURSOR_SIZES,
    ),
)

AERO7_CURSOR_THEME_IDS: tuple[str, ...] = tuple(item[0] for item in AERO7_CURSOR_THEMES)


def _write_lf(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(text.replace("\r\n", "\n").encode("utf-8"))


# ---------------------------------------------------------------------------
# 1. PURE-PYTHON MULTI-SIZE BINARY XCURSOR COMPILER (24 / 32 / 48px)
# ---------------------------------------------------------------------------

def _blend_pixel(buf: list[int], w: int, h: int, x: int, y: int, r: int, g: int, b: int, a: int) -> None:
    if not (0 <= x < w and 0 <= y < h) or a <= 0:
        return
    idx = y * w + x
    dst = buf[idx]
    da = (dst >> 24) & 0xFF
    dr = (dst >> 16) & 0xFF
    dg = (dst >> 8) & 0xFF
    db = dst & 0xFF
    sr = (r * a + 127) // 255
    sg = (g * a + 127) // 255
    sb = (b * a + 127) // 255
    inv = 255 - a
    oa = min(255, a + (da * inv + 127) // 255)
    orr = min(255, sr + (dr * inv + 127) // 255)
    og = min(255, sg + (dg * inv + 127) // 255)
    ob = min(255, sb + (db * inv + 127) // 255)
    buf[idx] = (oa << 24) | (orr << 16) | (og << 8) | ob


def _point_in_poly(px: float, py: float, poly: list[tuple[float, float]]) -> bool:
    inside = False
    n = len(poly)
    j = n - 1
    for i in range(n):
        xi, yi = poly[i]
        xj, yj = poly[j]
        if ((yi > py) != (yj > py)) and (px < (xj - xi) * (py - yi) / (yj - yi + 1e-12) + xi):
            inside = not inside
        j = i
    return inside


def _dist_seg(px: float, py: float, x1: float, y1: float, x2: float, y2: float) -> float:
    dx, dy = x2 - x1, y2 - y1
    l2 = dx * dx + dy * dy
    if l2 < 1e-9:
        return math.hypot(px - x1, py - y1)
    t = max(0.0, min(1.0, ((px - x1) * dx + (py - y1) * dy) / l2))
    return math.hypot(px - (x1 + t * dx), py - (y1 + t * dy))


def _dist_poly_edge(px: float, py: float, poly: list[tuple[float, float]]) -> float:
    best = 1e9
    n = len(poly)
    for i in range(n):
        x1, y1 = poly[i]
        x2, y2 = poly[(i + 1) % n]
        d = _dist_seg(px, py, x1, y1, x2, y2)
        if d < best:
            best = d
    return best


def _poly_bbox(poly: list[tuple[float, float]], size: int, pad: float) -> tuple[int, int, int, int]:
    xs = [p[0] for p in poly]
    ys = [p[1] for p in poly]
    x0 = max(0, int(math.floor(min(xs) - pad)))
    x1 = min(size, int(math.ceil(max(xs) + pad)) + 1)
    y0 = max(0, int(math.floor(min(ys) - pad)))
    y1 = min(size, int(math.ceil(max(ys) + pad)) + 1)
    return x0, x1, y0, y1


def _draw_aero_polygon(buf: list[int], size: int, poly: list[tuple[float, float]]) -> None:
    s = size / 32.0
    sh_x0, sh_x1, sh_y0, sh_y1 = _poly_bbox(poly, size, 4.0 * s)
    for y in range(sh_y0, sh_y1):
        py = y - 1.8 * s
        for x in range(sh_x0, sh_x1):
            px = x - 1.4 * s
            if _point_in_poly(px, py, poly):
                _blend_pixel(buf, size, size, x, y, 0, 12, 28, 72)
            else:
                d = _dist_poly_edge(px, py, poly)
                if d < 1.8 * s:
                    _blend_pixel(buf, size, size, x, y, 0, 12, 28, int(60 * (1.0 - d / (1.8 * s))))
    fg_x0, fg_x1, fg_y0, fg_y1 = _poly_bbox(poly, size, 2.2 * s)
    for y in range(fg_y0, fg_y1):
        py = y + 0.5
        for x in range(fg_x0, fg_x1):
            px = x + 0.5
            inside = _point_in_poly(px, py, poly)
            d = _dist_poly_edge(px, py, poly)
            if inside:
                shade = int(255 - min(22, (py / size) * 24))
                _blend_pixel(buf, size, size, x, y, shade, min(255, shade + 4), 255, 255)
            if d < 1.25 * s:
                cov = max(0.0, min(1.0, (1.25 * s - d) / (0.85 * s)))
                _blend_pixel(buf, size, size, x, y, 18, 28, 42, int(245 * cov))


def _render_aero_arrow(size: int = 32) -> list[int]:
    buf = [0] * (size * size)
    s = size / 32.0
    poly = [
        (3 * s, 2 * s),
        (3 * s, 24.5 * s),
        (8.5 * s, 19.2 * s),
        (12.2 * s, 27.5 * s),
        (15.6 * s, 26.0 * s),
        (11.9 * s, 17.8 * s),
        (19.0 * s, 17.8 * s),
    ]
    _draw_aero_polygon(buf, size, poly)
    return buf


def _render_aero_hand(size: int = 32) -> tuple[list[int], int, int]:
    """
    Render a crisp Windows 7 Aero white gloved pointing hand (`hand2` / link select)
    with dark charcoal outline, subtle drop shadow, finger creases, and wrist cuff.
    Scales analytically to 24px, 32px, and 48px.
    """
    buf = [0] * (size * size)
    s = size / 32.0

    # Capsules in logical 32x32 space scaled by s: (x1, y1, x2, y2, radius)
    capsules: tuple[tuple[float, float, float, float, float], ...] = (
        (11.6 * s, 3.6 * s, 11.6 * s, 15.8 * s, 2.15 * s),   # Extended pointing index finger
        (15.4 * s, 10.6 * s, 15.4 * s, 16.0 * s, 2.00 * s),  # Middle finger knuckle
        (19.0 * s, 11.7 * s, 19.0 * s, 16.8 * s, 1.92 * s),  # Ring finger knuckle
        (22.3 * s, 13.4 * s, 22.3 * s, 18.2 * s, 1.75 * s),  # Pinky finger knuckle
        (5.6 * s, 14.2 * s, 10.2 * s, 19.8 * s, 2.00 * s),   # Angled thumb
    )
    palm_poly: list[tuple[float, float]] = [
        (9.5 * s, 14.0 * s),
        (23.7 * s, 14.6 * s),
        (23.8 * s, 21.0 * s),
        (21.4 * s, 25.0 * s),
        (21.4 * s, 28.0 * s),
        (11.2 * s, 28.0 * s),
        (11.2 * s, 25.0 * s),
        (8.0 * s, 20.5 * s),
    ]
    # Interior finger crease lines & wrist cuff seam
    creases: tuple[tuple[float, float, float, float], ...] = (
        (13.5 * s, 11.4 * s, 13.5 * s, 16.2 * s),
        (17.2 * s, 12.2 * s, 17.2 * s, 16.6 * s),
        (20.6 * s, 13.4 * s, 20.6 * s, 17.3 * s),
        (11.8 * s, 25.2 * s, 20.8 * s, 25.2 * s),
    )

    def _hand_sdf(px: float, py: float) -> float:
        best = 1e9
        for x1, y1, x2, y2, rad in capsules:
            d = _dist_seg(px, py, x1, y1, x2, y2) - rad
            if d < best:
                best = d
        d_edge = _dist_poly_edge(px, py, palm_poly)
        d_palm = -d_edge if _point_in_poly(px, py, palm_poly) else d_edge
        return d_palm if d_palm < best else best

    x0 = max(0, int(math.floor(2.0 * s)))
    x1 = min(size, int(math.ceil(28.5 * s)))
    y0 = max(0, int(math.floor(0.5 * s)))
    y1 = min(size, int(math.ceil(31.5 * s)))

    # 1. Soft Aero drop shadow
    sh_dx, sh_dy = 1.3 * s, 1.7 * s
    sh_feather = 1.8 * s
    for y in range(y0, y1):
        py = y + 0.5 - sh_dy
        for x in range(x0, x1):
            ds = _hand_sdf(x + 0.5 - sh_dx, py)
            if ds <= 0.0:
                _blend_pixel(buf, size, size, x, y, 0, 12, 28, 68)
            elif ds < sh_feather:
                _blend_pixel(buf, size, size, x, y, 0, 12, 28, int(58 * (1.0 - ds / sh_feather)))

    # 2. Luminous Aero white glove body + crisp charcoal outline + interior creases
    stroke_out = 1.15 * s
    stroke_in = -0.25 * s
    aa_w = max(0.55, 0.72 * s)
    cuff_y = 25.2 * s
    crease_w = max(0.50, 0.65 * s)

    for y in range(y0, y1):
        py = y + 0.5
        for x in range(x0, x1):
            px = x + 0.5
            d = _hand_sdf(px, py)
            if d > stroke_out + aa_w:
                continue
            if d < 0.35 * s:
                fill_cov = 1.0 if d <= -0.35 * s else max(0.0, min(1.0, (0.35 * s - d) / (0.70 * s)))
                if py > cuff_y:
                    r, g, b = 226, 236, 246
                else:
                    shade = int(255 - min(22, (py / size) * 24))
                    r, g, b = shade, min(255, shade + 3), 255
                _blend_pixel(buf, size, size, x, y, r, g, b, int(255 * fill_cov))

                # Crisp subtle knuckle & cuff creases strictly inside glove interior
                if d < -0.55 * s:
                    c_best = 1e9
                    for cx1, cy1, cx2, cy2 in creases:
                        dc = _dist_seg(px, py, cx1, cy1, cx2, cy2)
                        if dc < c_best:
                            c_best = dc
                    if c_best < crease_w:
                        ccov = max(0.0, min(1.0, (crease_w - c_best) / crease_w))
                        _blend_pixel(buf, size, size, x, y, 36, 48, 66, int(190 * ccov))

            # Crisp dark charcoal Aero border around outer hand silhouette
            if stroke_in - aa_w <= d <= stroke_out + aa_w:
                if d < stroke_in:
                    ocov = max(0.0, min(1.0, (d - (stroke_in - aa_w)) / aa_w))
                elif d > stroke_out:
                    ocov = max(0.0, min(1.0, (stroke_out + aa_w - d) / aa_w))
                else:
                    ocov = 1.0
                if ocov > 0.0:
                    _blend_pixel(buf, size, size, x, y, 16, 26, 40, int(248 * ocov))

    xhot = max(1, min(size - 1, int(round(11.6 * s))))
    yhot = max(1, min(size - 1, int(round(2.0 * s))))
    return buf, xhot, yhot


def _render_diag_double_arrow(size: int, mirror_x: bool = False) -> tuple[list[int], int, int]:
    buf = [0] * (size * size)
    s = size / 32.0
    cx = cy = size / 2.0
    inv_sqrt2 = 0.7071067811865475
    sign = -1.0 if mirror_x else 1.0
    local_pts = [
        (-12.4, 0.0),
        (-6.6, -5.8),
        (-6.6, -1.9),
        (6.6, -1.9),
        (6.6, -5.8),
        (12.4, 0.0),
        (6.6, 5.8),
        (6.6, 1.9),
        (-6.6, 1.9),
        (-6.6, 5.8),
    ]
    poly = [
        (cx + sign * (u - v) * inv_sqrt2 * s, cy + (u + v) * inv_sqrt2 * s)
        for u, v in local_pts
    ]
    _draw_aero_polygon(buf, size, poly)
    return buf, size // 2, size // 2


def _render_axis_double_arrow(size: int, vertical: bool = False) -> tuple[list[int], int, int]:
    buf = [0] * (size * size)
    s = size / 32.0
    cx = cy = size / 2.0
    local_pts = [
        (-12.6, 0.0),
        (-6.8, -5.4),
        (-6.8, -1.8),
        (6.8, -1.8),
        (6.8, -5.4),
        (12.6, 0.0),
        (6.8, 5.4),
        (6.8, 1.8),
        (-6.8, 1.8),
        (-6.8, 5.4),
    ]
    if vertical:
        poly = [(cx + v * s, cy + u * s) for u, v in local_pts]
    else:
        poly = [(cx + u * s, cy + v * s) for u, v in local_pts]
    _draw_aero_polygon(buf, size, poly)
    return buf, size // 2, size // 2


def _render_fleur_cursor(size: int = 32) -> tuple[list[int], int, int]:
    buf = [0] * (size * size)
    s = size / 32.0
    cx = cy = size / 2.0
    pts = [
        (0.0, -12.6), (4.6, -7.2), (1.7, -7.2), (1.7, -1.7),
        (7.2, -1.7), (7.2, -4.6), (12.6, 0.0), (7.2, 4.6),
        (7.2, 1.7), (1.7, 1.7), (1.7, 7.2), (4.6, 7.2),
        (0.0, 12.6), (-4.6, 7.2), (-1.7, 7.2), (-1.7, 1.7),
        (-7.2, 1.7), (-7.2, 4.6), (-12.6, 0.0), (-7.2, -4.6),
        (-7.2, -1.7), (-1.7, -1.7), (-1.7, -7.2), (-4.6, -7.2),
    ]
    poly = [(cx + u * s, cy + v * s) for u, v in pts]
    _draw_aero_polygon(buf, size, poly)
    return buf, size // 2, size // 2


def _render_up_arrow(size: int = 32) -> tuple[list[int], int, int]:
    buf = [0] * (size * size)
    s = size / 32.0
    poly = [
        (16.0 * s, 3.5 * s),
        (23.5 * s, 14.5 * s),
        (18.7 * s, 14.5 * s),
        (18.7 * s, 27.5 * s),
        (13.3 * s, 27.5 * s),
        (13.3 * s, 14.5 * s),
        (8.5 * s, 14.5 * s),
    ]
    _draw_aero_polygon(buf, size, poly)
    return buf, size // 2, max(1, int(round(3.5 * s)))


def _render_help_cursor(size: int = 32) -> tuple[list[int], int, int]:
    buf = _render_aero_arrow(size)
    s = size / 32.0
    qx = 23.6 * s
    arc_cy = 17.4 * s
    arc_r = 3.2 * s
    hook_pts: list[tuple[float, float]] = []
    for i in range(25):
        deg = 195.0 + (412.0 - 195.0) * (i / 24.0)
        rad = math.radians(deg)
        hook_pts.append((qx + arc_r * math.cos(rad), arc_cy + arc_r * math.sin(rad)))
    hook_pts.extend([
        (qx + 0.55 * s, 21.3 * s),
        (qx, 22.3 * s),
        (qx, 24.0 * s),
    ])
    dot_x, dot_y = qx, 27.6 * s

    def _q_dist(px: float, py: float) -> float:
        best = math.hypot(px - dot_x, py - dot_y) - 0.15 * s
        for i in range(len(hook_pts) - 1):
            x1, y1 = hook_pts[i]
            x2, y2 = hook_pts[i + 1]
            d = _dist_seg(px, py, x1, y1, x2, y2)
            if d < best:
                best = d
        return best

    bx0 = max(0, int(math.floor(17.0 * s)))
    bx1 = min(size, int(math.ceil(31.5 * s)))
    by0 = max(0, int(math.floor(11.0 * s)))
    by1 = min(size, int(math.ceil(31.8 * s)))

    for y in range(by0, by1):
        py_sh = y + 0.5 - 1.4 * s
        for x in range(bx0, bx1):
            ds = _q_dist(x + 0.5 - 1.1 * s, py_sh)
            if ds < 2.9 * s:
                alpha = int(78 * max(0.0, min(1.0, (2.9 * s - ds) / (1.5 * s))))
                _blend_pixel(buf, size, size, x, y, 0, 14, 34, alpha)

    for y in range(by0, by1):
        py = y + 0.5
        for x in range(bx0, bx1):
            px = x + 0.5
            d = _q_dist(px, py)
            if d < 2.35 * s:
                cov_out = max(0.0, min(1.0, (2.35 * s - d) / (0.85 * s)))
                _blend_pixel(buf, size, size, x, y, 14, 42, 74, int(248 * cov_out))
            if d < 1.42 * s:
                cov_in = max(0.0, min(1.0, (1.42 * s - d) / (0.65 * s)))
                t = max(0.0, min(1.0, (py - 13.8 * s) / (14.5 * s)))
                r = int(124 * (1.0 - t) + 18 * t)
                g = int(230 * (1.0 - t) + 124 * t)
                b = int(255 * (1.0 - t) + 214 * t)
                if d < 0.65 * s and py < 19.0 * s:
                    r = min(255, r + 65)
                    g = min(255, g + 35)
                _blend_pixel(buf, size, size, x, y, r, g, b, int(255 * cov_in))

    return buf, max(1, int(round(3 * s))), max(1, int(round(2 * s)))


def _render_pencil_cursor(size: int = 32) -> tuple[list[int], int, int]:
    buf = [0] * (size * size)
    s = size / 32.0
    inv_sqrt2 = 0.7071067811865475
    ox, oy = 4.0 * s, 4.0 * s
    local_poly = [
        (0.0, 0.0),
        (7.4, -3.1),
        (27.0, -3.1),
        (28.4, -2.0),
        (28.4, 2.0),
        (27.0, 3.1),
        (7.4, 3.1),
    ]
    poly = [
        (ox + (u - v) * inv_sqrt2 * s, oy + (u + v) * inv_sqrt2 * s)
        for u, v in local_poly
    ]

    sh_x0, sh_x1, sh_y0, sh_y1 = _poly_bbox(poly, size, 4.0 * s)
    for y in range(sh_y0, sh_y1):
        py = y - 1.7 * s
        for x in range(sh_x0, sh_x1):
            px = x - 1.3 * s
            if _point_in_poly(px, py, poly):
                _blend_pixel(buf, size, size, x, y, 0, 12, 28, 72)
            else:
                d = _dist_poly_edge(px, py, poly)
                if d < 1.8 * s:
                    _blend_pixel(buf, size, size, x, y, 0, 12, 28, int(58 * (1.0 - d / (1.8 * s))))

    fg_x0, fg_x1, fg_y0, fg_y1 = _poly_bbox(poly, size, 2.2 * s)
    for y in range(fg_y0, fg_y1):
        py = y + 0.5
        for x in range(fg_x0, fg_x1):
            px = x + 0.5
            inside = _point_in_poly(px, py, poly)
            d = _dist_poly_edge(px, py, poly)
            if inside:
                dx = (px - ox) / s
                dy = (py - oy) / s
                u = (dx + dy) * inv_sqrt2
                v = (dy - dx) * inv_sqrt2
                if u < 3.4:
                    r, g, b = (74, 86, 104) if v < 0.0 else (34, 42, 54)
                elif u < 7.4:
                    r, g, b = (248, 228, 190) if v < -0.4 else (216, 182, 134)
                elif u < 22.6:
                    if v < -1.0:
                        r, g, b = 252, 254, 255
                    elif v <= 1.0:
                        r, g, b = 212, 236, 252
                    else:
                        r, g, b = 152, 194, 228
                elif u < 25.0:
                    r, g, b = (204, 218, 232) if v < 0.0 else (136, 154, 174)
                else:
                    r, g, b = (240, 148, 156) if v < 0.0 else (198, 96, 108)
                _blend_pixel(buf, size, size, x, y, r, g, b, 255)
                if abs(u - 7.4) < 0.45 or abs(u - 22.6) < 0.45 or abs(u - 25.0) < 0.45:
                    _blend_pixel(buf, size, size, x, y, 42, 60, 82, 135)
            if d < 1.18 * s:
                cov = max(0.0, min(1.0, (1.18 * s - d) / (0.8 * s)))
                _blend_pixel(buf, size, size, x, y, 18, 28, 42, int(245 * cov))

    return buf, max(1, int(round(4 * s))), max(1, int(round(4 * s)))


def _draw_aero_ring(buf: list[int], size: int, cx: float, cy: float, r_outer: float, r_inner: float, phase: float) -> None:
    pad_in = max(1.0, 1.2 * (size / 32.0))
    pad_out = max(1.2, 1.5 * (size / 32.0))
    r_min = r_inner - pad_in
    r_max = r_outer + pad_out
    x0 = max(0, int(math.floor(cx - r_max - 1.0)))
    x1 = min(size, int(math.ceil(cx + r_max + 1.0)))
    y0 = max(0, int(math.floor(cy - r_max - 1.0)))
    y1 = min(size, int(math.ceil(cy + r_max + 1.0)))
    two_pi = 2.0 * math.pi
    for y in range(y0, y1):
        dy = (y + 0.5) - cy
        for x in range(x0, x1):
            dx = (x + 0.5) - cx
            dist = math.hypot(dx, dy)
            if r_min <= dist <= r_max:
                ang = (math.atan2(dy, dx) - phase) % two_pi
                arc = math.exp(-((ang / 1.55) ** 2))
                ring_edge = 1.0
                if dist < r_inner:
                    ring_edge = max(0.0, 1.0 - (r_inner - dist) / pad_in)
                elif dist > r_outer:
                    ring_edge = max(0.0, 1.0 - (dist - r_outer) / pad_out)
                _blend_pixel(
                    buf, size, size, x, y,
                    int(28 + 200 * arc),
                    int(172 + 83 * arc),
                    int(228 + 27 * arc),
                    int((105 + 150 * arc) * ring_edge),
                )


def _render_simple_glyph(size: int, kind: str) -> tuple[list[int], int, int]:
    if kind == "hand2":
        return _render_aero_hand(size)
    if kind == "sb_h_double_arrow":
        return _render_axis_double_arrow(size, vertical=False)
    if kind == "sb_v_double_arrow":
        return _render_axis_double_arrow(size, vertical=True)
    if kind == "fleur":
        return _render_fleur_cursor(size)

    buf = [0] * (size * size)
    cx = cy = size // 2
    s = size / 32.0

    if kind == "xterm":
        pad = max(3, int(round(4 * s)))
        serif = max(3, int(round(4 * s)))
        stem_w = max(1, int(round(s)))
        for y in range(pad, size - pad):
            for dx in range(-stem_w, stem_w + 1):
                if abs(dx) == stem_w:
                    _blend_pixel(buf, size, size, cx + dx, y, 255, 255, 255, 235)
                else:
                    _blend_pixel(buf, size, size, cx + dx, y, 20, 32, 48, 250)
        for dx in range(-serif, serif + 1):
            for y_top, halo_dy in ((pad, -1), (size - pad - 1, 1)):
                _blend_pixel(buf, size, size, cx + dx, y_top, 20, 32, 48, 250)
                _blend_pixel(buf, size, size, cx + dx, y_top + halo_dy, 255, 255, 255, 225)
                _blend_pixel(buf, size, size, cx + dx, y_top - halo_dy, 255, 255, 255, 195)
        return buf, cx, cy

    if kind == "crosshair":
        pad = max(3, int(round(4 * s)))
        gap = max(2, int(round(2 * s)))
        for i in range(pad, size - pad):
            if abs(i - cx) > gap:
                _blend_pixel(buf, size, size, i, cy, 20, 32, 48, 255)
                _blend_pixel(buf, size, size, i, cy - 1, 255, 255, 255, 230)
                _blend_pixel(buf, size, size, i, cy + 1, 255, 255, 255, 200)
                _blend_pixel(buf, size, size, cx, i, 20, 32, 48, 255)
                _blend_pixel(buf, size, size, cx - 1, i, 255, 255, 255, 230)
                _blend_pixel(buf, size, size, cx + 1, i, 255, 255, 255, 200)
        return buf, cx, cy

    if kind == "not-allowed":
        r_in = 7.4 * s
        r_out = 11.4 * s
        bar_w = 1.85 * s
        c_f = size / 2.0
        for y in range(size):
            dy = (y + 0.5) - c_f
            for x in range(size):
                dx = (x + 0.5) - c_f
                d = math.hypot(dx, dy)
                on_ring = r_in <= d <= r_out
                on_bar = d <= r_in + 0.6 * s and abs(dx - dy) <= bar_w
                if on_ring or on_bar:
                    edge = min(abs(d - r_out), abs(d - r_in)) if on_ring else abs(abs(dx - dy) - bar_w)
                    if edge < 0.9 * s:
                        _blend_pixel(buf, size, size, x, y, 138, 18, 14, 245)
                    else:
                        _blend_pixel(buf, size, size, x, y, 228, 44, 34, 248)
        return buf, cx, cy

    return buf, cx, cy


def write_xcursor(path: Path, frames: list[tuple[int, int, int, int, int, int, list[int]]]) -> None:
    XCURSOR_IMAGE_TYPE = 0xFFFD0002
    ntoc = len(frames)
    header_size = 16
    offset = header_size + ntoc * 12
    toc_bytes = bytearray()
    chunks_bytes = bytearray()
    for nominal, w, h, xhot, yhot, delay_ms, pixels in frames:
        toc_bytes += struct.pack("<III", XCURSOR_IMAGE_TYPE, nominal, offset)
        chunk_hdr = struct.pack("<IIIIIIIII", 36, XCURSOR_IMAGE_TYPE, nominal, 1, w, h, xhot, yhot, delay_ms)
        pixel_bytes = struct.pack(f"<{len(pixels)}I", *pixels)
        chunks_bytes += chunk_hdr + pixel_bytes
        offset += 36 + len(pixel_bytes)
    file_hdr = struct.pack("<4sIII", b"Xcur", header_size, 0x00010000, ntoc)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(file_hdr + bytes(toc_bytes) + bytes(chunks_bytes))


def _place_glyph_on_canvas(
    glyph_px: list[int],
    g_sz: int,
    canvas_sz: int,
    hx: int,
    hy: int,
    *,
    anchor_top_left: bool = False,
) -> tuple[list[int], int, int]:
    """Place a rendered `g_sz x g_sz` cursor glyph onto a `canvas_sz x canvas_sz` canvas."""
    if g_sz == canvas_sz:
        return glyph_px, max(0, min(canvas_sz - 1, hx)), max(0, min(canvas_sz - 1, hy))

    out = [0] * (canvas_sz * canvas_sz)
    if anchor_top_left:
        # Compute non-transparent top-left origin so enlarged XL arrows sit flush at (1, 1)
        min_x, min_y = g_sz, g_sz
        for y in range(g_sz):
            row = y * g_sz
            for x in range(g_sz):
                if (glyph_px[row + x] >> 24) & 0xFF:
                    if x < min_x:
                        min_x = x
                    if y < min_y:
                        min_y = y
        if min_x >= g_sz:
            min_x, min_y = 0, 0
        pad = 1 if canvas_sz >= 24 else 0
        dx = pad - min_x
        dy = pad - min_y
    else:
        dx = (canvas_sz - g_sz) // 2
        dy = (canvas_sz - g_sz) // 2

    for y in range(g_sz):
        ty = y + dy
        if ty < 0 or ty >= canvas_sz:
            continue
        s_row = y * g_sz
        d_row = ty * canvas_sz
        for x in range(g_sz):
            tx = x + dx
            if 0 <= tx < canvas_sz:
                out[d_row + tx] = glyph_px[s_row + x]

    nhx = max(0, min(canvas_sz - 1, hx + dx))
    nhy = max(0, min(canvas_sz - 1, hy + dy))
    return out, nhx, nhy


def generate_cursor_theme(
    out_dir: Path,
    manifest: dict,
    sizes: tuple[int, ...] = CURSOR_SIZES,
    *,
    theme_name: str = "Aero7-Cursors",
    comment: str = "Glossy Aero7 Glass multi-size XCursor theme with animated turquoise loading ring",
    glyph_scale: float = 0.78,
) -> None:
    """Compile multi-size (32/24/48/64px) binary XCursor theme + all manifest aliases."""
    cursors_dir = out_dir / "cursors"
    cursors_dir.mkdir(parents=True, exist_ok=True)
    _write_lf(
        out_dir / "index.theme",
        "[Icon Theme]\n"
        f"Name={theme_name}\n"
        f"Comment={comment}\n"
        "Inherits=Adwaita\n",
    )
    _write_lf(
        out_dir / "cursor.theme",
        "[Icon Theme]\n"
        f"Inherits={theme_name}\n",
    )

    left_ptr_frames: list[tuple[int, int, int, int, int, int, list[int]]] = []
    watch_frames: list[tuple[int, int, int, int, int, int, list[int]]] = []
    progress_frames: list[tuple[int, int, int, int, int, int, list[int]]] = []

    for sz in sizes:
        g_sz = max(14, int(round(sz * glyph_scale)))
        sym_sz = min(sz, g_sz) if glyph_scale <= 1.0 else max(sz, min(int(round(sz * 1.08)), g_sz))
        s_arrow = g_sz / 32.0
        arrow_raw = _render_aero_arrow(g_sz)
        hx_raw = max(1, int(round(3 * s_arrow)))
        hy_raw = max(1, int(round(2 * s_arrow)))
        arrow_px, hx, hy = _place_glyph_on_canvas(
            arrow_raw, g_sz, sz, hx_raw, hy_raw, anchor_top_left=True
        )
        left_ptr_frames.append((sz, sz, sz, hx, hy, 0, arrow_px))

        s_sym = sym_sz / 32.0
        for f in range(12):
            phase = (f / 12.0) * 2.0 * math.pi
            wbuf_raw = [0] * (sym_sz * sym_sz)
            _draw_aero_ring(wbuf_raw, sym_sz, sym_sz / 2.0, sym_sz / 2.0, 12.0 * s_sym, 7.6 * s_sym, phase)
            wbuf, whx, why = _place_glyph_on_canvas(
                wbuf_raw, sym_sz, sz, sym_sz // 2, sym_sz // 2, anchor_top_left=False
            )
            watch_frames.append((sz, sz, sz, whx, why, 65, wbuf))

            pbuf_raw = list(arrow_raw)
            _draw_aero_ring(pbuf_raw, g_sz, 23.0 * s_arrow, 23.0 * s_arrow, 7.2 * s_arrow, 4.3 * s_arrow, phase)
            pbuf, phx, phy = _place_glyph_on_canvas(
                pbuf_raw, g_sz, sz, hx_raw, hy_raw, anchor_top_left=True
            )
            progress_frames.append((sz, sz, sz, phx, phy, 65, pbuf))

    write_xcursor(cursors_dir / "left_ptr", left_ptr_frames)
    write_xcursor(cursors_dir / "watch", watch_frames)
    write_xcursor(cursors_dir / "left_ptr_watch", progress_frames)

    top_left_kinds = {"hand2", "help", "pencil"}
    for kind in ("hand2", "xterm", "sb_h_double_arrow", "sb_v_double_arrow", "fleur", "crosshair", "not-allowed"):
        frames = []
        for sz in sizes:
            g_sz = max(14, int(round(sz * (glyph_scale if kind in top_left_kinds else min(1.06, glyph_scale)))))
            px_raw, hx_raw, hy_raw = _render_simple_glyph(g_sz, kind)
            px, hx, hy = _place_glyph_on_canvas(
                px_raw, g_sz, sz, hx_raw, hy_raw, anchor_top_left=(kind in top_left_kinds)
            )
            frames.append((sz, sz, sz, hx, hy, 0, px))
        write_xcursor(cursors_dir / kind, frames)

    extra_builders = {
        "nwse-resize": lambda sz: _render_diag_double_arrow(sz, mirror_x=False),
        "nesw-resize": lambda sz: _render_diag_double_arrow(sz, mirror_x=True),
        "help": _render_help_cursor,
        "up_arrow": _render_up_arrow,
        "pencil": _render_pencil_cursor,
    }
    for kind, builder in extra_builders.items():
        frames = []
        for sz in sizes:
            g_sz = max(14, int(round(sz * (glyph_scale if kind in top_left_kinds else min(1.06, glyph_scale)))))
            px_raw, hx_raw, hy_raw = builder(g_sz)
            px, hx, hy = _place_glyph_on_canvas(
                px_raw, g_sz, sz, hx_raw, hy_raw, anchor_top_left=(kind in top_left_kinds)
            )
            frames.append((sz, sz, sz, hx, hy, 0, px))
        write_xcursor(cursors_dir / kind, frames)

    for canonical, aliases in manifest.get("cursor_aliases", {}).items():
        src = cursors_dir / canonical
        if not src.exists():
            continue
        data = src.read_bytes()
        for alias in aliases:
            dst = cursors_dir / alias
            if not dst.exists():
                dst.write_bytes(data)


def generate_all_cursor_themes(cursors_root: Path, manifest: dict) -> None:
    """Generate all 3 Win7-aligned Aero7 open-source XCursor schemes (Standard, Large, Extra Large)."""
    for theme_id, comment, glyph_scale, sizes in AERO7_CURSOR_THEMES:
        generate_cursor_theme(
            cursors_root / theme_id,
            manifest,
            sizes=sizes,
            theme_name=theme_id,
            comment=comment,
            glyph_scale=glyph_scale,
        )


# ---------------------------------------------------------------------------
# 2. PURE-PYTHON CRYSTAL-GLASS SOUND THEME (M3.1 OPEN-SOURCE FALLBACK)
# ---------------------------------------------------------------------------

SOUND_SAMPLE_RATE = 22050


def _mix_crystal_note(
    left: list[float],
    right: list[float],
    sr: int,
    start_s: float,
    dur_s: float,
    freq: float,
    amp: float,
    pan: float = 0.0,
    decay_s: float = 0.28,
    shimmer: float = 0.22,
    glass_ping: float = 0.10,
    attack_s: float = 0.004,
    pitch_end: float | None = None,
) -> None:
    """Synthesize a luminous crystal-glass bell note into stereo float buffers."""
    total_len = len(left)
    start_idx = max(0, int(round(start_s * sr)))
    n = min(total_len - start_idx, max(1, int(round(dur_s * sr))))
    if n <= 0:
        return

    inv_sr = 1.0 / float(sr)
    two_pi = 2.0 * math.pi
    nyq_guard = sr * 0.45

    theta = (max(-1.0, min(1.0, pan)) + 1.0) * (math.pi * 0.25)
    gain_l = math.cos(theta) * amp
    gain_r = math.sin(theta) * amp

    attack_n = max(1, int(round(attack_s * sr)))
    rel_n = min(max(1, n // 4), max(1, int(round(0.014 * sr))))
    rel_start = n - rel_n

    d1 = math.exp(-inv_sr / max(0.008, decay_s))
    d2 = math.exp(-inv_sr / max(0.006, decay_s * 0.54))
    d3 = math.exp(-inv_sr / max(0.005, decay_s * 0.28))
    dg = math.exp(-inv_sr / max(0.004, min(0.055, decay_s * 0.22)))

    w_shimmer = shimmer if (freq * 2.0) < nyq_guard else 0.0
    w_h3 = (shimmer * 0.38) if (freq * 3.0) < nyq_guard else 0.0
    w_ping = glass_ping if (freq * 2.756) < nyq_guard else 0.0

    ph1 = 0.0
    ph2l = 0.0
    ph2r = 0.35
    ph3 = 0.0
    phg = 0.0
    e1 = e2 = e3 = eg = 1.0

    if pitch_end is None:
        inc1 = two_pi * freq * inv_sr
        inc2l = two_pi * (freq * 2.0) * inv_sr
        inc2r = two_pi * (freq * 2.0 + 0.85) * inv_sr
        inc3 = two_pi * (freq * 3.0) * inv_sr
        incg = two_pi * (freq * 2.756) * inv_sr
        for i in range(n):
            env = 1.0
            if i < attack_n:
                env = 0.5 * (1.0 - math.cos(math.pi * i / attack_n))
            elif i >= rel_start:
                env = 0.5 * (1.0 + math.cos(math.pi * (i - rel_start) / rel_n))

            base = math.sin(ph1) * e1
            if w_h3:
                base += w_h3 * math.sin(ph3) * e3
            if w_ping:
                base += w_ping * math.sin(phg) * eg

            val_l = (base + (w_shimmer * math.sin(ph2l) * e2 if w_shimmer else 0.0)) * env
            val_r = (base + (w_shimmer * math.sin(ph2r) * e2 if w_shimmer else 0.0)) * env

            idx = start_idx + i
            left[idx] += val_l * gain_l
            right[idx] += val_r * gain_r

            ph1 += inc1
            ph2l += inc2l
            ph2r += inc2r
            ph3 += inc3
            phg += incg
            e1 *= d1
            e2 *= d2
            e3 *= d3
            eg *= dg
    else:
        inv_n = 1.0 / float(max(1, n - 1))
        for i in range(n):
            u = i * inv_n
            cur_f = freq + (pitch_end - freq) * (u * u * (3.0 - 2.0 * u))
            env = 1.0
            if i < attack_n:
                env = 0.5 * (1.0 - math.cos(math.pi * i / attack_n))
            elif i >= rel_start:
                env = 0.5 * (1.0 + math.cos(math.pi * (i - rel_start) / rel_n))

            base = math.sin(ph1) * e1
            if w_h3 and cur_f * 3.0 < nyq_guard:
                base += w_h3 * math.sin(ph3) * e3
            if w_ping and cur_f * 2.756 < nyq_guard:
                base += w_ping * math.sin(phg) * eg

            s2_on = w_shimmer and cur_f * 2.0 < nyq_guard
            val_l = (base + (w_shimmer * math.sin(ph2l) * e2 if s2_on else 0.0)) * env
            val_r = (base + (w_shimmer * math.sin(ph2r) * e2 if s2_on else 0.0)) * env

            idx = start_idx + i
            left[idx] += val_l * gain_l
            right[idx] += val_r * gain_r

            inc1 = two_pi * cur_f * inv_sr
            ph1 += inc1
            ph2l += inc1 * 2.0
            ph2r += inc1 * 2.0 + two_pi * 0.85 * inv_sr
            ph3 += inc1 * 3.0
            phg += inc1 * 2.756
            e1 *= d1
            e2 *= d2
            e3 *= d3
            eg *= dg


def _mix_soft_rustle(
    left: list[float],
    right: list[float],
    sr: int,
    start_s: float,
    dur_s: float,
    amp: float,
    lp_alpha: float = 0.34,
    hp_alpha: float = 0.84,
    pan: float = 0.0,
) -> None:
    """Deterministic band-filtered airy rustle / tactile glass transient."""
    total_len = len(left)
    start_idx = max(0, int(round(start_s * sr)))
    n = min(total_len - start_idx, max(1, int(round(dur_s * sr))))
    if n <= 0:
        return

    theta = (max(-1.0, min(1.0, pan)) + 1.0) * (math.pi * 0.25)
    gain_l = math.cos(theta) * amp
    gain_r = math.sin(theta) * amp

    seed_l = 0x5EED7A07
    seed_r = 0x1A7E3C91
    lp_l = lp_r = 0.0
    hp_l = hp_r = 0.0
    prev_l = prev_r = 0.0
    inv_n = 1.0 / float(max(1, n - 1))

    for i in range(n):
        u = i * inv_n
        env = math.sin(math.pi * u) ** 1.5
        seed_l = (1664525 * seed_l + 1013904223) & 0xFFFFFFFF
        seed_r = (1664525 * seed_r + 1013904223) & 0xFFFFFFFF
        raw_l = (seed_l / 2147483647.5) - 1.0
        raw_r = (seed_r / 2147483647.5) - 1.0

        lp_l += lp_alpha * (raw_l - lp_l)
        lp_r += lp_alpha * (raw_r - lp_r)
        hp_l = hp_alpha * (hp_l + lp_l - prev_l)
        hp_r = hp_alpha * (hp_r + lp_r - prev_r)
        prev_l, prev_r = lp_l, lp_r

        idx = start_idx + i
        left[idx] += hp_l * env * gain_l
        right[idx] += hp_r * env * gain_r


def _encode_stereo_wav_bytes(left: list[float], right: list[float], sr: int = SOUND_SAMPLE_RATE) -> bytes:
    """Pack float stereo channels into a standard 16-bit PCM RIFF WAV byte buffer."""
    n = len(left)
    peak = 0.0
    for i in range(n):
        al = abs(left[i])
        ar = abs(right[i])
        if al > peak:
            peak = al
        if ar > peak:
            peak = ar
    scale = (0.86 / peak) if peak > 0.86 else 1.0
    gain = 32767.0 * scale

    interleaved = [0] * (n * 2)
    for i in range(n):
        sl = int(round(left[i] * gain))
        sr_val = int(round(right[i] * gain))
        interleaved[i * 2] = -32767 if sl < -32767 else (32767 if sl > 32767 else sl)
        interleaved[i * 2 + 1] = -32767 if sr_val < -32767 else (32767 if sr_val > 32767 else sr_val)

    pcm_bytes = struct.pack(f"<{n * 2}h", *interleaved)
    buf = io.BytesIO()
    with wave.open(buf, "wb") as wf:
        wf.setnchannels(2)
        wf.setsampwidth(2)
        wf.setframerate(sr)
        wf.writeframes(pcm_bytes)
    return buf.getvalue()


def _synth_sound_event(
    dur_s: float,
    notes: list[dict],
    rustles: list[dict] | None = None,
    sr: int = SOUND_SAMPLE_RATE,
) -> bytes:
    n = max(1, int(round(dur_s * sr)))
    left = [0.0] * n
    right = [0.0] * n
    for nd in notes:
        _mix_crystal_note(left, right, sr, **nd)
    if rustles:
        for rd in rustles:
            _mix_soft_rustle(left, right, sr, **rd)
    return _encode_stereo_wav_bytes(left, right, sr)


ALL_SOUND_SCHEMES: tuple[str, ...] = (
    "Aero7-Sounds",
    "Aero7-Sounds-Cityscape",
    "Aero7-Sounds-Characters",
    "Aero7-Sounds-Landscape",
    "Aero7-Sounds-Garden",
    "Aero7-Sounds-Afternoon",
    "Aero7-Sounds-Calligraphy",
)

THEME_SOUND_CORE_EVENTS: frozenset[str] = frozenset({
    "desktop-login",
    "desktop-logout",
    "bell",
    "dialog-information",
    "dialog-question",
    "dialog-warning",
    "dialog-error",
    "message",
    "device-added",
    "device-removed",
    "battery-low",
    "battery-caution",
    "window-attention",
    "complete",
    "button-pressed",
})

THEME_SOUND_SCHEME_PROFILES: tuple[tuple[str, str, dict[str, float | bool]], ...] = (
    (
        "Aero7-Sounds-Cityscape",
        "Original open-source Cityscape crystal sound scheme (Architecture theme)",
        {"pitch_mult": 1.12246, "decay_mult": 0.82, "shimmer_mult": 1.15, "ping_mult": 1.45, "attack_add": -0.001, "dur_mult": 0.90, "pentatonic": False},
    ),
    (
        "Aero7-Sounds-Characters",
        "Original open-source Characters playful chime sound scheme",
        {"pitch_mult": 1.25992, "decay_mult": 0.86, "shimmer_mult": 1.32, "ping_mult": 1.25, "attack_add": -0.001, "dur_mult": 0.88, "pentatonic": False},
    ),
    (
        "Aero7-Sounds-Landscape",
        "Original open-source Landscape airy acoustic sound scheme",
        {"pitch_mult": 0.94387, "decay_mult": 1.18, "shimmer_mult": 1.05, "ping_mult": 0.72, "attack_add": 0.004, "dur_mult": 1.04, "pentatonic": False},
    ),
    (
        "Aero7-Sounds-Garden",
        "Original open-source Garden botanical celesta sound scheme (Nature theme)",
        {"pitch_mult": 1.05946, "decay_mult": 1.08, "shimmer_mult": 1.22, "ping_mult": 0.85, "attack_add": 0.002, "dur_mult": 1.00, "pentatonic": False},
    ),
    (
        "Aero7-Sounds-Afternoon",
        "Original open-source Afternoon warm twilight sound scheme (Scenes theme)",
        {"pitch_mult": 0.89090, "decay_mult": 1.16, "shimmer_mult": 0.82, "ping_mult": 0.55, "attack_add": 0.006, "dur_mult": 1.02, "pentatonic": False},
    ),
    (
        "Aero7-Sounds-Calligraphy",
        "Original open-source Calligraphy pentatonic jade chime sound scheme (China theme)",
        {"pitch_mult": 1.00000, "decay_mult": 1.14, "shimmer_mult": 0.92, "ping_mult": 1.35, "attack_add": -0.0015, "dur_mult": 0.96, "pentatonic": True},
    ),
)

_PENTATONIC_SEMITONES: tuple[int, ...] = (2, 4, 6, 9, 11)


def _snap_pentatonic_freq(freq: float) -> float:
    if freq <= 20.0:
        return freq
    midi = 69.0 + 12.0 * math.log2(freq / 440.0)
    octave = int(math.floor(midi / 12.0))
    best_midi = midi
    best_dist = 999.0
    for oct_shift in (octave - 1, octave, octave + 1):
        for semi in _PENTATONIC_SEMITONES:
            cand = oct_shift * 12 + semi
            dist = abs(cand - midi)
            if dist < best_dist:
                best_dist = dist
                best_midi = float(cand)
    return 440.0 * (2.0 ** ((best_midi - 69.0) / 12.0))


def _base_sound_specs() -> list[tuple[str, tuple[str, ...], float, list[dict], list[dict] | None]]:
    """Original crystal-glass harmonic recipes covering all 29 Freedesktop XDG sound events."""
    return [
        (
            "system-ready",
            ("service-login",),
            1.38,
            [
                {"start_s": 0.00, "dur_s": 1.32, "freq": 293.66, "amp": 0.24, "pan": 0.00, "decay_s": 0.72, "shimmer": 0.14, "glass_ping": 0.03, "attack_s": 0.045},
                {"start_s": 0.03, "dur_s": 1.15, "freq": 587.33, "amp": 0.30, "pan": -0.35, "decay_s": 0.48, "shimmer": 0.24, "glass_ping": 0.11, "attack_s": 0.006},
                {"start_s": 0.16, "dur_s": 1.05, "freq": 739.99, "amp": 0.30, "pan": 0.25, "decay_s": 0.46, "shimmer": 0.26, "glass_ping": 0.11, "attack_s": 0.006},
                {"start_s": 0.30, "dur_s": 0.98, "freq": 880.00, "amp": 0.32, "pan": -0.20, "decay_s": 0.48, "shimmer": 0.28, "glass_ping": 0.12, "attack_s": 0.005},
                {"start_s": 0.44, "dur_s": 0.92, "freq": 1318.51, "amp": 0.28, "pan": 0.35, "decay_s": 0.46, "shimmer": 0.24, "glass_ping": 0.10, "attack_s": 0.005},
                {"start_s": 0.56, "dur_s": 0.82, "freq": 1174.66, "amp": 0.32, "pan": 0.00, "decay_s": 0.45, "shimmer": 0.26, "glass_ping": 0.09, "attack_s": 0.006},
            ],
            None,
        ),
        (
            "desktop-login",
            (),
            0.74,
            [
                {"start_s": 0.00, "dur_s": 0.56, "freq": 783.99, "amp": 0.30, "pan": -0.25, "decay_s": 0.26, "shimmer": 0.24, "glass_ping": 0.11},
                {"start_s": 0.11, "dur_s": 0.54, "freq": 987.77, "amp": 0.30, "pan": 0.22, "decay_s": 0.28, "shimmer": 0.24, "glass_ping": 0.11},
                {"start_s": 0.22, "dur_s": 0.52, "freq": 1174.66, "amp": 0.34, "pan": 0.00, "decay_s": 0.32, "shimmer": 0.26, "glass_ping": 0.10},
            ],
            None,
        ),
        (
            "desktop-logout",
            (),
            0.70,
            [
                {"start_s": 0.00, "dur_s": 0.48, "freq": 1174.66, "amp": 0.28, "pan": 0.22, "decay_s": 0.22, "shimmer": 0.22, "glass_ping": 0.09},
                {"start_s": 0.12, "dur_s": 0.48, "freq": 987.77, "amp": 0.28, "pan": -0.18, "decay_s": 0.24, "shimmer": 0.20, "glass_ping": 0.08},
                {"start_s": 0.24, "dur_s": 0.46, "freq": 783.99, "amp": 0.30, "pan": 0.00, "decay_s": 0.28, "shimmer": 0.18, "glass_ping": 0.06},
            ],
            None,
        ),
        (
            "system-shutdown",
            (),
            0.94,
            [
                {"start_s": 0.00, "dur_s": 0.50, "freq": 659.25, "amp": 0.28, "pan": 0.25, "decay_s": 0.24, "shimmer": 0.20, "glass_ping": 0.08},
                {"start_s": 0.13, "dur_s": 0.50, "freq": 587.33, "amp": 0.27, "pan": -0.20, "decay_s": 0.24, "shimmer": 0.18, "glass_ping": 0.07},
                {"start_s": 0.27, "dur_s": 0.52, "freq": 493.88, "amp": 0.27, "pan": 0.15, "decay_s": 0.26, "shimmer": 0.16, "glass_ping": 0.06},
                {"start_s": 0.41, "dur_s": 0.53, "freq": 392.00, "amp": 0.30, "pan": 0.00, "decay_s": 0.34, "shimmer": 0.14, "glass_ping": 0.04},
                {"start_s": 0.41, "dur_s": 0.53, "freq": 196.00, "amp": 0.16, "pan": 0.00, "decay_s": 0.36, "shimmer": 0.08, "glass_ping": 0.00, "attack_s": 0.020},
            ],
            None,
        ),
        (
            "bell",
            ("audio-volume-change",),
            0.28,
            [
                {"start_s": 0.00, "dur_s": 0.28, "freq": 880.00, "amp": 0.44, "pan": 0.0, "decay_s": 0.12, "shimmer": 0.25, "glass_ping": 0.13, "attack_s": 0.003},
                {"start_s": 0.00, "dur_s": 0.22, "freq": 1318.51, "amp": 0.14, "pan": 0.18, "decay_s": 0.08, "shimmer": 0.14, "glass_ping": 0.06, "attack_s": 0.003},
            ],
            None,
        ),
        (
            "dialog-information",
            (),
            0.34,
            [
                {"start_s": 0.00, "dur_s": 0.22, "freq": 659.25, "amp": 0.32, "pan": -0.15, "decay_s": 0.11, "shimmer": 0.22, "glass_ping": 0.10},
                {"start_s": 0.08, "dur_s": 0.26, "freq": 783.99, "amp": 0.36, "pan": 0.15, "decay_s": 0.14, "shimmer": 0.24, "glass_ping": 0.12},
            ],
            None,
        ),
        (
            "dialog-question",
            (),
            0.32,
            [
                {"start_s": 0.00, "dur_s": 0.20, "freq": 587.33, "amp": 0.32, "pan": -0.12, "decay_s": 0.10, "shimmer": 0.20, "glass_ping": 0.09},
                {"start_s": 0.08, "dur_s": 0.24, "freq": 880.00, "amp": 0.36, "pan": 0.14, "decay_s": 0.13, "shimmer": 0.24, "glass_ping": 0.11},
            ],
            None,
        ),
        (
            "dialog-warning",
            (),
            0.42,
            [
                {"start_s": 0.00, "dur_s": 0.26, "freq": 698.46, "amp": 0.36, "pan": -0.15, "decay_s": 0.13, "shimmer": 0.20, "glass_ping": 0.10},
                {"start_s": 0.12, "dur_s": 0.30, "freq": 587.33, "amp": 0.38, "pan": 0.15, "decay_s": 0.16, "shimmer": 0.18, "glass_ping": 0.09},
            ],
            None,
        ),
        (
            "dialog-error",
            (),
            0.44,
            [
                {"start_s": 0.00, "dur_s": 0.28, "freq": 293.66, "amp": 0.42, "pan": -0.10, "decay_s": 0.15, "shimmer": 0.16, "glass_ping": 0.06, "attack_s": 0.005},
                {"start_s": 0.00, "dur_s": 0.22, "freq": 311.13, "amp": 0.16, "pan": 0.10, "decay_s": 0.10, "shimmer": 0.08, "glass_ping": 0.03, "attack_s": 0.005},
                {"start_s": 0.11, "dur_s": 0.33, "freq": 220.00, "amp": 0.46, "pan": 0.00, "decay_s": 0.19, "shimmer": 0.14, "glass_ping": 0.05, "attack_s": 0.005},
            ],
            None,
        ),
        (
            "message",
            ("message-new-instant", "message-new-email"),
            0.46,
            [
                {"start_s": 0.00, "dur_s": 0.28, "freq": 783.99, "amp": 0.30, "pan": -0.25, "decay_s": 0.14, "shimmer": 0.26, "glass_ping": 0.12},
                {"start_s": 0.09, "dur_s": 0.30, "freq": 1046.50, "amp": 0.32, "pan": 0.22, "decay_s": 0.15, "shimmer": 0.26, "glass_ping": 0.12},
                {"start_s": 0.18, "dur_s": 0.28, "freq": 1318.51, "amp": 0.30, "pan": 0.00, "decay_s": 0.16, "shimmer": 0.24, "glass_ping": 0.10},
            ],
            None,
        ),
        (
            "trash-empty",
            (),
            0.38,
            [
                {"start_s": 0.21, "dur_s": 0.16, "freq": 987.77, "amp": 0.18, "pan": 0.12, "decay_s": 0.07, "shimmer": 0.18, "glass_ping": 0.10, "attack_s": 0.003},
            ],
            [
                {"start_s": 0.00, "dur_s": 0.22, "amp": 0.48, "lp_alpha": 0.38, "hp_alpha": 0.82, "pan": -0.15},
                {"start_s": 0.10, "dur_s": 0.24, "amp": 0.42, "lp_alpha": 0.26, "hp_alpha": 0.86, "pan": 0.18},
            ],
        ),
        (
            "device-added",
            ("power-plug",),
            0.30,
            [
                {"start_s": 0.00, "dur_s": 0.18, "freq": 523.25, "amp": 0.34, "pan": -0.18, "decay_s": 0.09, "shimmer": 0.22, "glass_ping": 0.11},
                {"start_s": 0.08, "dur_s": 0.22, "freq": 783.99, "amp": 0.38, "pan": 0.18, "decay_s": 0.12, "shimmer": 0.26, "glass_ping": 0.12},
            ],
            None,
        ),
        (
            "device-removed",
            ("power-unplug",),
            0.30,
            [
                {"start_s": 0.00, "dur_s": 0.18, "freq": 783.99, "amp": 0.34, "pan": 0.18, "decay_s": 0.09, "shimmer": 0.22, "glass_ping": 0.10},
                {"start_s": 0.08, "dur_s": 0.22, "freq": 523.25, "amp": 0.36, "pan": -0.18, "decay_s": 0.12, "shimmer": 0.18, "glass_ping": 0.08},
            ],
            None,
        ),
        (
            "battery-low",
            (),
            0.48,
            [
                {"start_s": 0.00, "dur_s": 0.24, "freq": 392.00, "amp": 0.36, "pan": -0.12, "decay_s": 0.13, "shimmer": 0.16, "glass_ping": 0.07},
                {"start_s": 0.18, "dur_s": 0.30, "freq": 329.63, "amp": 0.38, "pan": 0.12, "decay_s": 0.17, "shimmer": 0.14, "glass_ping": 0.06},
            ],
            None,
        ),
        (
            "battery-caution",
            (),
            0.56,
            [
                {"start_s": 0.00, "dur_s": 0.22, "freq": 440.00, "amp": 0.38, "pan": -0.15, "decay_s": 0.11, "shimmer": 0.18, "glass_ping": 0.08},
                {"start_s": 0.16, "dur_s": 0.22, "freq": 349.23, "amp": 0.40, "pan": 0.15, "decay_s": 0.11, "shimmer": 0.16, "glass_ping": 0.07},
                {"start_s": 0.32, "dur_s": 0.24, "freq": 293.66, "amp": 0.42, "pan": 0.00, "decay_s": 0.14, "shimmer": 0.14, "glass_ping": 0.06},
            ],
            None,
        ),
        (
            "window-minimized",
            (),
            0.20,
            [
                {"start_s": 0.00, "dur_s": 0.20, "freq": 880.00, "pitch_end": 523.25, "amp": 0.30, "pan": 0.0, "decay_s": 0.09, "shimmer": 0.18, "glass_ping": 0.06, "attack_s": 0.006},
            ],
            None,
        ),
        (
            "window-unminimized",
            (),
            0.20,
            [
                {"start_s": 0.00, "dur_s": 0.20, "freq": 523.25, "pitch_end": 880.00, "amp": 0.30, "pan": 0.0, "decay_s": 0.10, "shimmer": 0.20, "glass_ping": 0.07, "attack_s": 0.006},
            ],
            None,
        ),
        (
            "window-attention",
            (),
            0.48,
            [
                {"start_s": 0.00, "dur_s": 0.46, "freq": 880.00, "amp": 0.28, "pan": -0.22, "decay_s": 0.22, "shimmer": 0.26, "glass_ping": 0.14},
                {"start_s": 0.04, "dur_s": 0.44, "freq": 1108.73, "amp": 0.28, "pan": 0.22, "decay_s": 0.22, "shimmer": 0.26, "glass_ping": 0.14},
                {"start_s": 0.08, "dur_s": 0.40, "freq": 1318.51, "amp": 0.26, "pan": 0.00, "decay_s": 0.22, "shimmer": 0.24, "glass_ping": 0.12},
            ],
            None,
        ),
        (
            "complete",
            ("complete-print",),
            0.56,
            [
                {"start_s": 0.00, "dur_s": 0.32, "freq": 523.25, "amp": 0.26, "pan": -0.30, "decay_s": 0.16, "shimmer": 0.22, "glass_ping": 0.10},
                {"start_s": 0.08, "dur_s": 0.32, "freq": 659.25, "amp": 0.28, "pan": -0.10, "decay_s": 0.17, "shimmer": 0.24, "glass_ping": 0.10},
                {"start_s": 0.16, "dur_s": 0.34, "freq": 783.99, "amp": 0.30, "pan": 0.15, "decay_s": 0.18, "shimmer": 0.25, "glass_ping": 0.11},
                {"start_s": 0.24, "dur_s": 0.32, "freq": 1046.50, "amp": 0.32, "pan": 0.00, "decay_s": 0.20, "shimmer": 0.26, "glass_ping": 0.11},
            ],
            None,
        ),
        (
            "button-pressed",
            ("screen-capture",),
            0.07,
            [
                {"start_s": 0.00, "dur_s": 0.06, "freq": 1860.0, "amp": 0.26, "pan": 0.0, "decay_s": 0.014, "shimmer": 0.16, "glass_ping": 0.14, "attack_s": 0.0015},
            ],
            [
                {"start_s": 0.00, "dur_s": 0.025, "amp": 0.24, "lp_alpha": 0.55, "hp_alpha": 0.78, "pan": 0.0},
            ],
        ),
        (
            "menu-click",
            (),
            0.09,
            [
                {"start_s": 0.00, "dur_s": 0.085, "freq": 1320.0, "amp": 0.28, "pan": 0.0, "decay_s": 0.024, "shimmer": 0.18, "glass_ping": 0.10, "attack_s": 0.002},
            ],
            None,
        ),
    ]


def generate_sound_theme(sound_root: Path) -> int:
    """
    Generate a 100% original, lightweight crystal-glass Freedesktop sound theme (`Aero7-Sounds`)
    using Python stdlib (`math` + `struct` + `wave`) so out-of-the-box builds have full audio
    even without local BYOA overrides.
    """
    stereo_dir = sound_root / "stereo"
    stereo_dir.mkdir(parents=True, exist_ok=True)

    written = 0
    for primary, aliases, dur_s, notes, rustles in _base_sound_specs():
        wav_bytes = _synth_sound_event(dur_s, notes, rustles)
        for stem in (primary, *aliases):
            (stereo_dir / f"{stem}.wav").write_bytes(wav_bytes)
            written += 1

    _write_lf(
        sound_root / "index.theme",
        "[Sound Theme]\n"
        "Name=Aero7-Sounds\n"
        "Comment=Original open-source crystal glass Aero7 system sound theme\n"
        "Inherits=freedesktop\n"
        "Directories=stereo\n\n"
        "[stereo]\n"
        "OutputProfile=stereo\n",
    )
    return written


def _adapt_sound_notes(notes: list[dict], profile: dict[str, float | bool]) -> list[dict]:
    pitch_mult = float(profile["pitch_mult"])
    decay_mult = float(profile["decay_mult"])
    shimmer_mult = float(profile["shimmer_mult"])
    ping_mult = float(profile["ping_mult"])
    attack_add = float(profile["attack_add"])
    dur_mult = float(profile["dur_mult"])
    pentatonic = bool(profile["pentatonic"])

    adapted: list[dict] = []
    for nd in notes:
        item = dict(nd)
        freq = float(item["freq"]) * pitch_mult
        if pentatonic:
            freq = _snap_pentatonic_freq(freq)
        item["freq"] = freq
        if "pitch_end" in item and item["pitch_end"] is not None:
            pe = float(item["pitch_end"]) * pitch_mult
            item["pitch_end"] = _snap_pentatonic_freq(pe) if pentatonic else pe
        item["start_s"] = float(item["start_s"]) * dur_mult
        item["dur_s"] = max(0.03, float(item["dur_s"]) * dur_mult)
        item["decay_s"] = max(0.01, float(item.get("decay_s", 0.28)) * decay_mult)
        item["shimmer"] = max(0.0, min(0.45, float(item.get("shimmer", 0.22)) * shimmer_mult))
        item["glass_ping"] = max(0.0, min(0.32, float(item.get("glass_ping", 0.10)) * ping_mult))
        item["attack_s"] = max(0.0015, float(item.get("attack_s", 0.004)) + attack_add)
        adapted.append(item)
    return adapted


def generate_theme_sound_schemes(sounds_root: Path) -> int:
    """
    Generate the 6 additional open-source stereo sound schemes corresponding to the Aero7 themes
    (`Aero7-Sounds-Cityscape`, `Characters`, `Landscape`, `Garden`, `Afternoon`, `Calligraphy`),
    each with a distinct acoustic timbre and valid LF Freedesktop `index.theme` inheriting `Aero7-Sounds`.
    """
    core_specs = [s for s in _base_sound_specs() if s[0] in THEME_SOUND_CORE_EVENTS]
    total_written = 0
    for scheme_name, comment, profile in THEME_SOUND_SCHEME_PROFILES:
        scheme_root = sounds_root / scheme_name
        stereo_dir = scheme_root / "stereo"
        stereo_dir.mkdir(parents=True, exist_ok=True)
        dur_mult = float(profile["dur_mult"])
        for primary, aliases, dur_s, notes, rustles in core_specs:
            mod_notes = _adapt_sound_notes(notes, profile)
            mod_rustles = None
            if rustles:
                mod_rustles = [
                    {**rd, "start_s": float(rd["start_s"]) * dur_mult, "dur_s": max(0.015, float(rd["dur_s"]) * dur_mult)}
                    for rd in rustles
                ]
            wav_bytes = _synth_sound_event(max(0.05, dur_s * dur_mult), mod_notes, mod_rustles)
            for stem in (primary, *aliases):
                (stereo_dir / f"{stem}.wav").write_bytes(wav_bytes)
                total_written += 1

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
    return total_written
