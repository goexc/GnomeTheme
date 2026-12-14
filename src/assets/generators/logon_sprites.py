#!/usr/bin/env python3
"""
Aero7 Glass - Pure-Python Open-Source Win7 LogonUI / AuthUI Vector Suite (37 Sprites).

Generates all 37 open-source SVG fallback sprites matching `docs/M11_LOGONUI_CONTRACT.md`
for clean `--no-byoa` builds (crystal pillow avatar/tile frames, glass/ruby split plates,
sapphire submit orb, edit frames, and a11y/power/chevron/warning glyphs).
"""

from __future__ import annotations

import math
from pathlib import Path


def _write_lf(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(text.replace("\r\n", "\n").encode("utf-8"))


def _squircle_pillow_path(
    x0: float,
    y0: float,
    x1: float,
    y1: float,
    corner_r: float,
    bulge: float,
) -> str:
    """
    Build a mathematically G1-continuous outward-bulging pillow squircle SVG path
    matching Windows 7 Ultimate `authui.dll` crystal avatar/tile frames.
    """
    w = max(1.0, x1 - x0)
    h = max(1.0, y1 - y0)
    r = min(corner_r, w * 0.35, h * 0.35)
    xm = 0.5 * (x0 + x1)
    ym = 0.5 * (y0 + y1)
    k = 0.56 * r
    dx_h = k * (2.0 * bulge / max(1.0, w - 2.0 * r))
    dx_v = k * (2.0 * bulge / max(1.0, h - 2.0 * r))
    return (
        f"M {x0 + r:.2f},{y0:.2f} "
        f"Q {xm:.2f},{y0 - bulge:.2f} {x1 - r:.2f},{y0:.2f} "
        f"C {x1 - r + k:.2f},{y0 + dx_h:.2f} {x1 - dx_v:.2f},{y0 + r - k:.2f} {x1:.2f},{y0 + r:.2f} "
        f"Q {x1 + bulge:.2f},{ym:.2f} {x1:.2f},{y1 - r:.2f} "
        f"C {x1 - dx_v:.2f},{y1 - r + k:.2f} {x1 - r + k:.2f},{y1 - dx_h:.2f} {x1 - r:.2f},{y1:.2f} "
        f"Q {xm:.2f},{y1 + bulge:.2f} {x0 + r:.2f},{y1:.2f} "
        f"C {x0 + r - k:.2f},{y1 - dx_h:.2f} {x0 + dx_v:.2f},{y1 - r + k:.2f} {x0:.2f},{y1 - r:.2f} "
        f"Q {x0 - bulge:.2f},{ym:.2f} {x0:.2f},{y0 + r:.2f} "
        f"C {x0 + dx_v:.2f},{y0 + r - k:.2f} {x0 + r - k:.2f},{y0 + dx_h:.2f} {x0 + r:.2f},{y0:.2f} Z"
    )


def _make_logon_pillow_frame_svg(
    canvas: int,
    outer_box: tuple[float, float, float, float],
    cutout_box: tuple[float, float, float, float],
    *,
    corner_r: float,
    bulge: float,
    cutout_r: float,
    shadow_blur: float,
    shadow_dy: float,
    variant: str = "normal",
) -> str:
    """
    Generate a 1:1 open-source Windows 7 Aero crystal pillow avatar/tile frame SVG:
      - Gently outward-bowed squircle outer contour + crisp transparent avatar cutout
      - Luminous silver-white upper glass, sharp y≈49% horizon split, cool translucent
        lower glass, vibrant #47DCFF cyan caustic lower/corner rim, and soft outer shadow
      - Supports tile variants: 'normal', 'hover' (outer cyan aura), 'active' (outer glass ring)
    """
    ox0, oy0, ox1, oy1 = outer_box
    ix0, iy0, ix1, iy1 = cutout_box
    iw = ix1 - ix0
    ih = iy1 - iy0
    oh = oy1 - oy0
    mid_y = oy0 + oh * 0.49

    outer_d = _squircle_pillow_path(ox0, oy0, ox1, oy1, corner_r, bulge)
    bevel_pad = max(1.1, (ox1 - ox0) * 0.0085)
    inner_bevel_d = _squircle_pillow_path(
        ox0 + bevel_pad,
        oy0 + bevel_pad,
        ox1 - bevel_pad,
        oy1 - bevel_pad,
        max(2.0, corner_r - bevel_pad),
        bulge * 0.88,
    )

    hover_glow = ""
    if variant == "hover":
        glow_d = _squircle_pillow_path(
            ox0 - 2.0, oy0 - 2.0, ox1 + 2.0, oy1 + 2.0, corner_r + 1.8, bulge * 1.05
        )
        hover_glow = (
            f'  <path d="{glow_d}" fill="none" stroke="#3CEEFF" stroke-width="5.5" '
            f'stroke-opacity="0.72" filter="url(#hoverHalo)"/>\n'
            f'  <path d="{outer_d}" fill="none" stroke="#8CF7FF" stroke-width="2.2" '
            f'stroke-opacity="0.88" filter="url(#hoverTight)"/>\n'
        )

    active_ring = ""
    if variant == "active":
        ring_d = _squircle_pillow_path(3.2, 2.5, canvas - 3.2, canvas - 3.9, 13.0, 2.4)
        active_ring = (
            f'  <path d="{ring_d}" fill="url(#activeRingGrad)" mask="url(#cutoutMask)"/>\n'
            f'  <path d="{ring_d}" fill="none" stroke="#536B84" stroke-opacity="0.72" stroke-width="1.0"/>\n'
        )

    caustic_opacity = "0.95" if variant in ("hover", "active") else "0.84"
    stroke_w = "1.15" if canvas >= 180 else "1.0"

    return (
        f'<svg xmlns="http://www.w3.org/2000/svg" width="{canvas}" height="{canvas}" viewBox="0 0 {canvas} {canvas}">\n'
        f'  <defs>\n'
        f'    <filter id="dropSh" x="-25%" y="-25%" width="150%" height="150%">\n'
        f'      <feGaussianBlur stdDeviation="{shadow_blur:.2f}"/>\n'
        f'    </filter>\n'
        f'    <filter id="hoverHalo" x="-30%" y="-30%" width="160%" height="160%">\n'
        f'      <feGaussianBlur stdDeviation="4.2"/>\n'
        f'    </filter>\n'
        f'    <filter id="hoverTight" x="-20%" y="-20%" width="140%" height="140%">\n'
        f'      <feGaussianBlur stdDeviation="1.4"/>\n'
        f'    </filter>\n'
        f'    <linearGradient id="glassTop" x1="0" y1="0" x2="0" y2="1">\n'
        f'      <stop offset="0%" stop-color="#FFFFFF" stop-opacity="0.96"/>\n'
        f'      <stop offset="52%" stop-color="#EDF5FC" stop-opacity="0.84"/>\n'
        f'      <stop offset="100%" stop-color="#D5E4F1" stop-opacity="0.68"/>\n'
        f'    </linearGradient>\n'
        f'    <linearGradient id="glassBot" x1="0" y1="0" x2="0" y2="1">\n'
        f'      <stop offset="0%" stop-color="#8FAEC9" stop-opacity="0.62"/>\n'
        f'      <stop offset="68%" stop-color="#A8CBE3" stop-opacity="0.76"/>\n'
        f'      <stop offset="100%" stop-color="#82D4F4" stop-opacity="0.92"/>\n'
        f'    </linearGradient>\n'
        f'    <radialGradient id="cyanCaustic" cx="56%" cy="96%" r="64%">\n'
        f'      <stop offset="0%" stop-color="#47DCFF" stop-opacity="{caustic_opacity}"/>\n'
        f'      <stop offset="55%" stop-color="#47DCFF" stop-opacity="0.34"/>\n'
        f'      <stop offset="100%" stop-color="#47DCFF" stop-opacity="0"/>\n'
        f'    </radialGradient>\n'
        f'    <linearGradient id="rightCyanEdge" x1="0" y1="0.35" x2="1" y2="0.85">\n'
        f'      <stop offset="0%" stop-color="#47DCFF" stop-opacity="0"/>\n'
        f'      <stop offset="76%" stop-color="#47DCFF" stop-opacity="0"/>\n'
        f'      <stop offset="100%" stop-color="#47DCFF" stop-opacity="{caustic_opacity}"/>\n'
        f'    </linearGradient>\n'
        f'    <linearGradient id="activeRingGrad" x1="0" y1="0" x2="0" y2="1">\n'
        f'      <stop offset="0%" stop-color="#FFFFFF" stop-opacity="0.54"/>\n'
        f'      <stop offset="50%" stop-color="#EAF4FC" stop-opacity="0.36"/>\n'
        f'      <stop offset="100%" stop-color="#CBE7FA" stop-opacity="0.48"/>\n'
        f'    </linearGradient>\n'
        f'    <mask id="cutoutMask">\n'
        f'      <rect x="0" y="0" width="{canvas}" height="{canvas}" fill="#FFFFFF"/>\n'
        f'      <rect x="{ix0:.2f}" y="{iy0:.2f}" width="{iw:.2f}" height="{ih:.2f}" rx="{cutout_r:.2f}" ry="{cutout_r:.2f}" fill="#000000"/>\n'
        f'    </mask>\n'
        f'    <clipPath id="upperHalf">\n'
        f'      <rect x="0" y="0" width="{canvas}" height="{mid_y:.2f}"/>\n'
        f'    </clipPath>\n'
        f'    <clipPath id="lowerHalf">\n'
        f'      <rect x="0" y="{mid_y:.2f}" width="{canvas}" height="{canvas - mid_y:.2f}"/>\n'
        f'    </clipPath>\n'
        f'  </defs>\n'
        f'{active_ring}'
        f'  <path d="{outer_d}" transform="translate(0,{shadow_dy:.2f})" fill="#04101E" fill-opacity="0.46" filter="url(#dropSh)" mask="url(#cutoutMask)"/>\n'
        f'{hover_glow}'
        f'  <g mask="url(#cutoutMask)">\n'
        f'    <path d="{outer_d}" fill="url(#glassTop)" clip-path="url(#upperHalf)"/>\n'
        f'    <path d="{outer_d}" fill="url(#glassBot)" clip-path="url(#lowerHalf)"/>\n'
        f'    <path d="{outer_d}" fill="url(#cyanCaustic)" clip-path="url(#lowerHalf)"/>\n'
        f'    <path d="{outer_d}" fill="url(#rightCyanEdge)"/>\n'
        f'    <path d="{inner_bevel_d}" fill="none" stroke="#FFFFFF" stroke-opacity="0.86" stroke-width="{stroke_w}"/>\n'
        f'    <path d="{inner_bevel_d}" fill="none" stroke="#47DCFF" stroke-opacity="{caustic_opacity}" stroke-width="{max(1.2, float(stroke_w) + 0.35):.2f}" clip-path="url(#lowerHalf)"/>\n'
        f'  </g>\n'
        f'  <path d="{outer_d}" fill="none" stroke="#22364C" stroke-opacity="0.72" stroke-width="{stroke_w}"/>\n'
        f'  <rect x="{ix0 - 0.8:.2f}" y="{iy0 - 0.8:.2f}" width="{iw + 1.6:.2f}" height="{ih + 1.6:.2f}" rx="{cutout_r + 0.6:.2f}" ry="{cutout_r + 0.6:.2f}" fill="none" stroke="#FFFFFF" stroke-opacity="0.58" stroke-width="0.9"/>\n'
        f'  <rect x="{ix0:.2f}" y="{iy0:.2f}" width="{iw:.2f}" height="{ih:.2f}" rx="{cutout_r:.2f}" ry="{cutout_r:.2f}" fill="none" stroke="#2A3E52" stroke-opacity="0.78" stroke-width="1.0"/>\n'
        f'</svg>\n'
    )


def _make_logon_glass_plate_svg(
    w: int,
    h: int,
    palette: str,
    state: str,
    *,
    round_left: bool = True,
    round_right: bool = True,
) -> str:
    """
    Generate crisp Aero7 glass button plates for LogonUI (`btn-blue-*`, `btn-glass-*`,
    `power-main-*`, `power-arrow-*`) with authentic 50% horizon split and state feedback.
    """
    r = 3.5
    x0, y0, x1, y1 = 1.0, 1.0, w - 1.0, h - 1.0
    if not round_left:
        x0 = 0.0
    if not round_right:
        x1 = float(w)
    rl = r if round_left else 0.0
    rr = r if round_right else 0.0

    def _rect_path(ax0: float, ay0: float, ax1: float, ay1: float, lrad: float, rrad: float) -> str:
        return (
            f"M {ax0 + lrad:.2f},{ay0:.2f} "
            f"L {ax1 - rrad:.2f},{ay0:.2f} "
            + (f"Q {ax1:.2f},{ay0:.2f} {ax1:.2f},{ay0 + rrad:.2f} " if rrad > 0 else f"L {ax1:.2f},{ay0:.2f} ")
            + f"L {ax1:.2f},{ay1 - rrad:.2f} "
            + (f"Q {ax1:.2f},{ay1:.2f} {ax1 - rrad:.2f},{ay1:.2f} " if rrad > 0 else f"L {ax1:.2f},{ay1:.2f} ")
            + f"L {ax0 + lrad:.2f},{ay1:.2f} "
            + (f"Q {ax0:.2f},{ay1:.2f} {ax0:.2f},{ay1 - lrad:.2f} " if lrad > 0 else f"L {ax0:.2f},{ay1:.2f} ")
            + f"L {ax0:.2f},{ay0 + lrad:.2f} "
            + (f"Q {ax0:.2f},{ay0:.2f} {ax0 + lrad:.2f},{ay0:.2f} Z" if lrad > 0 else "Z")
        )

    outer_d = _rect_path(x0, y0, x1, y1, rl, rr)
    in_x0 = x0 + (1.0 if round_left else 0.6)
    in_x1 = x1 - (1.0 if round_right else 0.6)
    inner_d = _rect_path(in_x0, y0 + 1.0, in_x1, y1 - 1.0, max(0.0, rl - 1.0), max(0.0, rr - 1.0))

    palettes: dict[tuple[str, str], dict[str, str]] = {
        ("blue", "normal"): {
            "t0": "#C2D8F0", "t1": "#7AA0CC", "b0": "#466996", "b1": "#7CC7F0",
            "op": "0.90", "rim": "#E6F4FF", "rim_op": "0.82", "brd": "#0C213B", "glow": "",
        },
        ("blue", "hover"): {
            "t0": "#DCF0FF", "t1": "#9CC4EC", "b0": "#76AAD8", "b1": "#ACEBFF",
            "op": "0.94", "rim": "#54F2FF", "rim_op": "0.96", "brd": "#1B4B72", "glow": "#44F0FF",
        },
        ("blue", "focus"): {
            "t0": "#CEE4FA", "t1": "#84ACE0", "b0": "#4E78AC", "b1": "#8CD6FA",
            "op": "0.92", "rim": "#82EEFF", "rim_op": "0.95", "brd": "#0E2D52", "glow": "#62E6FF",
        },
        ("blue", "pressed"): {
            "t0": "#7892B0", "t1": "#547292", "b0": "#304868", "b1": "#548AA8",
            "op": "0.95", "rim": "#A0C4DC", "rim_op": "0.45", "brd": "#071424", "glow": "",
        },
        ("blue", "disabled"): {
            "t0": "#A8BDD4", "t1": "#7C96B4", "b0": "#5A7696", "b1": "#88B0CA",
            "op": "0.52", "rim": "#D6E6F4", "rim_op": "0.45", "brd": "#283E58", "glow": "",
        },
        ("glass", "normal"): {
            "t0": "#C8DBE8", "t1": "#7C97B2", "b0": "#2B5378", "b1": "#70BEDE",
            "op": "0.84", "rim": "#E8F6FF", "rim_op": "0.70", "brd": "#162A3E", "glow": "",
        },
        ("glass", "hover"): {
            "t0": "#F6FBFF", "t1": "#E2EFF8", "b0": "#C8DEEE", "b1": "#DFF6FF",
            "op": "0.92", "rim": "#46F2FF", "rim_op": "0.96", "brd": "#28607E", "glow": "#3EF0FF",
        },
        ("glass", "focus"): {
            "t0": "#D6E8F6", "t1": "#8AA8C6", "b0": "#386690", "b1": "#82D2F2",
            "op": "0.88", "rim": "#80EEFF", "rim_op": "0.92", "brd": "#1A3854", "glow": "#5CE6FF",
        },
        ("glass", "pressed"): {
            "t0": "#8CA2B8", "t1": "#5B748C", "b0": "#24435E", "b1": "#548DA8",
            "op": "0.92", "rim": "#9AB8CE", "rim_op": "0.42", "brd": "#0E1E2E", "glow": "",
        },
        ("glass", "disabled"): {
            "t0": "#B2C4D4", "t1": "#849AAF", "b0": "#54708A", "b1": "#80A6BE",
            "op": "0.48", "rim": "#DCEAF4", "rim_op": "0.40", "brd": "#2B4054", "glow": "",
        },
        ("ruby", "normal"): {
            "t0": "#E2C0BE", "t1": "#A67674", "b0": "#6C201E", "b1": "#B83C38",
            "op": "0.94", "rim": "#FFD4D2", "rim_op": "0.78", "brd": "#2A0C0B", "glow": "#F25852",
        },
        ("ruby", "hover"): {
            "t0": "#F6D4D2", "t1": "#C48480", "b0": "#9A1C18", "b1": "#EA3C34",
            "op": "0.96", "rim": "#FFE6E4", "rim_op": "0.92", "brd": "#3A0D0B", "glow": "#FF6A64",
        },
        ("ruby", "focus"): {
            "t0": "#ECC8C6", "t1": "#B27E7A", "b0": "#782420", "b1": "#CA443E",
            "op": "0.95", "rim": "#FFE0DE", "rim_op": "0.90", "brd": "#2E0C0B", "glow": "#FF7670",
        },
        ("ruby", "pressed"): {
            "t0": "#927A7A", "t1": "#6A5454", "b0": "#461A18", "b1": "#702C2A",
            "op": "0.96", "rim": "#C49896", "rim_op": "0.46", "brd": "#1B0807", "glow": "",
        },
    }
    p = palettes[(palette, state)]
    mid_y = h * 0.50

    bottom_glow = ""
    if p["glow"]:
        bottom_glow = (
            f'  <path d="{inner_d}" fill="none" stroke="{p["glow"]}" '
            f'stroke-opacity="0.72" stroke-width="1.35" clip-path="url(#botClip)"/>\n'
        )

    divider = ""
    if not round_right:
        divider = f'  <line x1="{w - 0.5:.1f}" y1="1.5" x2="{w - 0.5:.1f}" y2="{h - 1.5:.1f}" stroke="#260A09" stroke-opacity="0.58" stroke-width="1"/>\n'
    elif not round_left:
        divider = f'  <line x1="0.5" y1="1.5" x2="0.5" y2="{h - 1.5:.1f}" stroke="#FFE2E0" stroke-opacity="0.42" stroke-width="1"/>\n'

    return (
        f'<svg xmlns="http://www.w3.org/2000/svg" width="{w}" height="{h}" viewBox="0 0 {w} {h}" preserveAspectRatio="none">\n'
        f'  <defs>\n'
        f'    <linearGradient id="topG" x1="0" y1="0" x2="0" y2="1">\n'
        f'      <stop offset="0%" stop-color="{p["t0"]}"/>\n'
        f'      <stop offset="100%" stop-color="{p["t1"]}"/>\n'
        f'    </linearGradient>\n'
        f'    <linearGradient id="botG" x1="0" y1="0" x2="0" y2="1">\n'
        f'      <stop offset="0%" stop-color="{p["b0"]}"/>\n'
        f'      <stop offset="100%" stop-color="{p["b1"]}"/>\n'
        f'    </linearGradient>\n'
        f'    <clipPath id="topClip"><rect x="0" y="0" width="{w}" height="{mid_y:.2f}"/></clipPath>\n'
        f'    <clipPath id="botClip"><rect x="0" y="{mid_y:.2f}" width="{w}" height="{h - mid_y:.2f}"/></clipPath>\n'
        f'  </defs>\n'
        f'  <g opacity="{p["op"]}">\n'
        f'    <path d="{outer_d}" fill="url(#topG)" clip-path="url(#topClip)"/>\n'
        f'    <path d="{outer_d}" fill="url(#botG)" clip-path="url(#botClip)"/>\n'
        f'    <path d="{inner_d}" fill="none" stroke="{p["rim"]}" stroke-opacity="{p["rim_op"]}" stroke-width="1.05"/>\n'
        f'{bottom_glow}'
        f'    <path d="{outer_d}" fill="none" stroke="{p["brd"]}" stroke-opacity="0.86" stroke-width="1.0"/>\n'
        f'{divider}'
        f'  </g>\n'
        f'</svg>\n'
    )


def _make_logon_orb_arrow_svg(state: str) -> str:
    """Generate 38x38 sapphire-glass circular right-arrow submit orb (`orb-arrow-*.svg`)."""
    specs = {
        "normal": {
            "top0": "#E4F4FF", "top1": "#5CA0EC", "mid": "#0038A8", "bot": "#1C9BF0",
            "glow": "#5CE2FF", "brd": "#0A2A6A", "op": "1.0", "dy": "0.0",
        },
        "hover": {
            "top0": "#F2FAFF", "top1": "#7EC2FF", "mid": "#0C56D6", "bot": "#38BEFF",
            "glow": "#8CF2FF", "brd": "#144A9E", "op": "1.0", "dy": "0.0",
        },
        "pressed": {
            "top0": "#92ACC8", "top1": "#36567C", "mid": "#031A4E", "bot": "#0C64AE",
            "glow": "#30B8F0", "brd": "#051228", "op": "1.0", "dy": "0.6",
        },
        "disabled": {
            "top0": "#EBF4FC", "top1": "#9AC0E4", "mid": "#5A88BE", "bot": "#8CC6EC",
            "glow": "#BEE6FA", "brd": "#4C6C8E", "op": "0.62", "dy": "0.0",
        },
    }
    s = specs[state]
    return (
        '<svg xmlns="http://www.w3.org/2000/svg" width="38" height="38" viewBox="0 0 38 38">\n'
        '  <defs>\n'
        '    <linearGradient id="orbBody" x1="0" y1="0" x2="0" y2="1">\n'
        f'      <stop offset="0%" stop-color="{s["top1"]}"/>\n'
        f'      <stop offset="48%" stop-color="{s["mid"]}"/>\n'
        f'      <stop offset="100%" stop-color="{s["bot"]}"/>\n'
        '    </linearGradient>\n'
        '    <linearGradient id="orbGloss" x1="0" y1="0" x2="0" y2="1">\n'
        f'      <stop offset="0%" stop-color="{s["top0"]}" stop-opacity="0.96"/>\n'
        f'      <stop offset="100%" stop-color="{s["top1"]}" stop-opacity="0.16"/>\n'
        '    </linearGradient>\n'
        '    <radialGradient id="orbCaustic" cx="50%" cy="88%" r="48%">\n'
        f'      <stop offset="0%" stop-color="{s["glow"]}" stop-opacity="0.92"/>\n'
        f'      <stop offset="100%" stop-color="{s["glow"]}" stop-opacity="0"/>\n'
        '    </radialGradient>\n'
        '    <linearGradient id="arrowFill" x1="0" y1="0" x2="0" y2="1">\n'
        '      <stop offset="0%" stop-color="#FFFFFF"/>\n'
        '      <stop offset="100%" stop-color="#DCE8F4"/>\n'
        '    </linearGradient>\n'
        '  </defs>\n'
        f'  <g opacity="{s["op"]}">\n'
        '    <circle cx="19" cy="19" r="17.2" fill="url(#orbBody)"/>\n'
        '    <circle cx="19" cy="19" r="16.2" fill="url(#orbCaustic)"/>\n'
        '    <path d="M 4.5,16.5 A 15,15 0 0 1 33.5,16.5 Q 19,21.5 4.5,16.5 Z" fill="url(#orbGloss)"/>\n'
        '    <circle cx="19" cy="19" r="16.1" fill="none" stroke="#FFFFFF" stroke-opacity="0.72" stroke-width="1.15"/>\n'
        f'    <circle cx="19" cy="19" r="17.2" fill="none" stroke="{s["brd"]}" stroke-opacity="0.92" stroke-width="1.2"/>\n'
        f'    <g transform="translate(0,{s["dy"]})">\n'
        '      <path d="M 10.5,16.3 H 20.4 L 17.0,12.7 A 2.1,2.1 0 0 1 20.0,9.8 L 28.4,18.0 A 1.4,1.4 0 0 1 28.4,20.0 L 20.0,28.2 A 2.1,2.1 0 0 1 17.0,25.3 L 20.4,21.7 H 10.5 A 2.2,2.2 0 0 1 10.5,16.3 Z" transform="translate(0,1.0)" fill="#041A44" fill-opacity="0.52"/>\n'
        '      <path d="M 10.5,16.3 H 20.4 L 17.0,12.7 A 2.1,2.1 0 0 1 20.0,9.8 L 28.4,18.0 A 1.4,1.4 0 0 1 28.4,20.0 L 20.0,28.2 A 2.1,2.1 0 0 1 17.0,25.3 L 20.4,21.7 H 10.5 A 2.2,2.2 0 0 1 10.5,16.3 Z" fill="url(#arrowFill)"/>\n'
        '    </g>\n'
        '  </g>\n'
        '</svg>\n'
    )


def _make_logon_glyph_a11y_svg() -> str:
    """Generate 24x24 Win7 Ease of Access cobalt-disc segmented wheel glyph (`glyph-a11y.svg`)."""
    seg_paths: list[str] = []
    cx, cy = 12.0, 12.0
    r_in, r_out = 3.6, 7.4
    for a0_deg, a1_deg in ((210, 250), (168, 204), (126, 162), (84, 120), (42, 78)):
        a0 = math.radians(a0_deg)
        a1 = math.radians(a1_deg)
        x0i, y0i = cx + r_in * math.cos(a0), cy + r_in * math.sin(a0)
        x0o, y0o = cx + r_out * math.cos(a0), cy + r_out * math.sin(a0)
        x1o, y1o = cx + r_out * math.cos(a1), cy + r_out * math.sin(a1)
        x1i, y1i = cx + r_in * math.cos(a1), cy + r_in * math.sin(a1)
        seg_paths.append(
            f'    <path d="M {x0i:.2f},{y0i:.2f} L {x0o:.2f},{y0o:.2f} '
            f'A {r_out:.1f},{r_out:.1f} 0 0 1 {x1o:.2f},{y1o:.2f} '
            f'L {x1i:.2f},{y1i:.2f} A {r_in:.1f},{r_in:.1f} 0 0 0 {x0i:.2f},{y0i:.2f} Z" fill="#FFFFFF"/>\n'
        )
    return (
        '<svg xmlns="http://www.w3.org/2000/svg" width="24" height="24" viewBox="0 0 24 24">\n'
        '  <defs>\n'
        '    <linearGradient id="a11yDisc" x1="0" y1="0" x2="0" y2="1">\n'
        '      <stop offset="0%" stop-color="#3572EC"/>\n'
        '      <stop offset="55%" stop-color="#194CC0"/>\n'
        '      <stop offset="100%" stop-color="#0E3496"/>\n'
        '    </linearGradient>\n'
        '    <linearGradient id="a11yRim" x1="0" y1="0" x2="0" y2="1">\n'
        '      <stop offset="0%" stop-color="#F6FAFF"/>\n'
        '      <stop offset="100%" stop-color="#B0C4D8"/>\n'
        '    </linearGradient>\n'
        '  </defs>\n'
        '  <circle cx="12" cy="12" r="10.8" fill="none" stroke="#182C4A" stroke-opacity="0.65" stroke-width="1.2"/>\n'
        '  <circle cx="12" cy="12" r="9.6" fill="url(#a11yDisc)" stroke="url(#a11yRim)" stroke-width="1.6"/>\n'
        '  <path d="M 4.5,10.5 A 7.8,7.8 0 0 1 19.5,10.5 Q 12,12.5 4.5,10.5 Z" fill="#FFFFFF" fill-opacity="0.18"/>\n'
        '  <g fill="#FFFFFF">\n'
        + "".join(seg_paths)
        + '    <path d="M 11.4,4.2 H 13.8 V 9.0 L 15.2,9.0 L 12.6,12.0 L 10.0,9.0 L 11.4,9.0 Z"/>\n'
        '    <path d="M 14.6,10.0 H 18.0 V 8.5 L 20.6,11.1 L 18.0,13.7 V 12.2 H 14.6 Z"/>\n'
        '  </g>\n'
        '</svg>\n'
    )


def _make_logon_glyph_power_svg() -> str:
    """Generate 24x24 crisp white closed-ring power glyph (`glyph-power.svg`, authui #12215)."""
    return (
        '<svg xmlns="http://www.w3.org/2000/svg" width="24" height="24" viewBox="0 0 24 24">\n'
        '  <g fill="none" stroke-linecap="round">\n'
        '    <circle cx="12" cy="12" r="7.2" stroke="#182230" stroke-opacity="0.68" stroke-width="3.8"/>\n'
        '    <line x1="12" y1="8.2" x2="12" y2="15.8" stroke="#182230" stroke-opacity="0.68" stroke-width="3.8"/>\n'
        '    <circle cx="12" cy="12" r="7.2" stroke="#FFFFFF" stroke-width="2.2"/>\n'
        '    <line x1="12" y1="8.2" x2="12" y2="15.8" stroke="#FFFFFF" stroke-width="2.2"/>\n'
        '  </g>\n'
        '</svg>\n'
    )


def _make_logon_glyph_chevron_up_svg() -> str:
    """Generate 9x6 crisp white upward triangle glyph (`glyph-chevron-up.svg`, authui #12217)."""
    return (
        '<svg xmlns="http://www.w3.org/2000/svg" width="9" height="6" viewBox="0 0 9 6">\n'
        '  <polygon points="4.5,0.9 8.1,5.1 0.9,5.1" fill="#FFFFFF" stroke="#182230" stroke-opacity="0.62" stroke-width="0.7" stroke-linejoin="round"/>\n'
        '</svg>\n'
    )


def _make_logon_edit_frame_svg(state: str = "normal") -> str:
    """Generate 9x9 Win7 LogonUI double-beveled 9-slice input box frame (`edit-*.svg`)."""
    outer_stroke = "rgba(179,229,245,0.70)" if state == "hover" else "rgba(255,255,255,0.50)"
    inner_stroke = {
        "normal": "#666666",
        "hover": "#3C7FB1",
        "focus": "#2C628B",
        "disabled": "#666666",
    }.get(state, "#666666")
    fill_color = "rgba(255,255,255,0.50)" if state == "disabled" else "#FFFFFF"
    return (
        '<?xml version="1.0" encoding="UTF-8"?>\n'
        '<svg xmlns="http://www.w3.org/2000/svg" width="9" height="9" viewBox="0 0 9 9">\n'
        f'  <rect x="0.5" y="0.5" width="8" height="8" rx="2.5" ry="2.5" fill="none" stroke="{outer_stroke}" stroke-width="1"/>\n'
        f'  <rect x="1.5" y="1.5" width="6" height="6" rx="1.5" ry="1.5" fill="{fill_color}" stroke="{inner_stroke}" stroke-width="1"/>\n'
        '</svg>\n'
    )


def _make_logon_glyph_warning_svg() -> str:
    """Generate 32x32 Win7 golden warning triangle glyph (`glyph-warning.svg`) for Caps Lock & errors."""
    return (
        '<?xml version="1.0" encoding="UTF-8"?>\n'
        '<svg xmlns="http://www.w3.org/2000/svg" width="32" height="32" viewBox="0 0 32 32">\n'
        '  <defs>\n'
        '    <linearGradient id="warnGold" x1="0" y1="0" x2="0" y2="1">\n'
        '      <stop offset="0%" stop-color="#FFF28A"/>\n'
        '      <stop offset="48%" stop-color="#FFD426"/>\n'
        '      <stop offset="100%" stop-color="#E59800"/>\n'
        '    </linearGradient>\n'
        '  </defs>\n'
        '  <path d="M16 3.2 L29.2 27.4 Q29.8 28.6 28.5 28.6 L3.5 28.6 Q2.2 28.6 2.8 27.4 Z" fill="url(#warnGold)" stroke="#9B6600" stroke-width="1.4" stroke-linejoin="round"/>\n'
        '  <path d="M16 5.4 L27.3 26.8 L4.7 26.8 Z" fill="none" stroke="rgba(255,255,255,0.68)" stroke-width="1.1"/>\n'
        '  <rect x="14.6" y="11.2" width="2.8" height="9.2" rx="1.2" fill="#2A2418"/>\n'
        '  <circle cx="16" cy="23.6" r="1.6" fill="#2A2418"/>\n'
        '</svg>\n'
    )


def make_logon_ui_svgs() -> dict[str, str]:
    """
    Build all 37 open-source Win7 LogonUI / AuthUI SVG fallback sprites matching
    every stem in docs/M11_LOGONUI_CONTRACT.md & M11.5 for clean `--no-byoa` builds.
    """
    svgs: dict[str, str] = {
        "avatar-frame-100.svg": _make_logon_pillow_frame_svg(
            190,
            (21.0, 22.0, 169.0, 170.0),
            (32.0, 32.0, 157.0, 157.0),
            corner_r=14.0,
            bulge=3.6,
            cutout_r=3.5,
            shadow_blur=5.2,
            shadow_dy=2.8,
            variant="normal",
        ),
        "avatar-frame-125.svg": _make_logon_pillow_frame_svg(
            238,
            (27.0, 28.0, 212.0, 213.0),
            (41.0, 41.0, 197.0, 197.0),
            corner_r=17.5,
            bulge=4.5,
            cutout_r=4.2,
            shadow_blur=6.5,
            shadow_dy=3.4,
            variant="normal",
        ),
        "tile-frame-normal.svg": _make_logon_pillow_frame_svg(
            100,
            (15.0, 14.0, 85.0, 84.0),
            (21.0, 20.0, 78.0, 77.0),
            corner_r=7.8,
            bulge=2.0,
            cutout_r=2.4,
            shadow_blur=3.0,
            shadow_dy=1.8,
            variant="normal",
        ),
        "tile-frame-hover.svg": _make_logon_pillow_frame_svg(
            100,
            (15.0, 14.0, 85.0, 84.0),
            (21.0, 20.0, 78.0, 77.0),
            corner_r=7.8,
            bulge=2.0,
            cutout_r=2.4,
            shadow_blur=3.0,
            shadow_dy=1.6,
            variant="hover",
        ),
        "tile-frame-selected.svg": _make_logon_pillow_frame_svg(
            100,
            (15.0, 14.0, 85.0, 84.0),
            (21.0, 20.0, 78.0, 77.0),
            corner_r=7.8,
            bulge=2.0,
            cutout_r=2.4,
            shadow_blur=3.0,
            shadow_dy=1.6,
            variant="hover",
        ),
        "tile-frame-active.svg": _make_logon_pillow_frame_svg(
            100,
            (15.0, 14.0, 85.0, 84.0),
            (21.0, 20.0, 78.0, 77.0),
            corner_r=7.8,
            bulge=2.0,
            cutout_r=2.4,
            shadow_blur=2.8,
            shadow_dy=1.6,
            variant="active",
        ),
    }

    for st in ("normal", "hover", "focus", "pressed", "disabled"):
        svgs[f"btn-blue-{st}.svg"] = _make_logon_glass_plate_svg(44, 35, "blue", st)
        svgs[f"btn-glass-{st}.svg"] = _make_logon_glass_plate_svg(44, 35, "glass", st)
    svgs["btn-glass-hover-focus.svg"] = _make_logon_glass_plate_svg(44, 35, "glass", "focus")

    for st in ("normal", "hover", "pressed", "disabled"):
        svgs[f"orb-arrow-{st}.svg"] = _make_logon_orb_arrow_svg(st)

    for st in ("normal", "hover", "focus", "disabled"):
        svgs[f"edit-{st}.svg"] = _make_logon_edit_frame_svg(st)

    for st in ("normal", "hover", "focus", "pressed"):
        svgs[f"power-main-{st}.svg"] = _make_logon_glass_plate_svg(
            48, 35, "ruby", st, round_left=True, round_right=False
        )
        svgs[f"power-arrow-{st}.svg"] = _make_logon_glass_plate_svg(
            26, 35, "ruby", st, round_left=False, round_right=True
        )

    svgs["glyph-a11y.svg"] = _make_logon_glyph_a11y_svg()
    svgs["glyph-power.svg"] = _make_logon_glyph_power_svg()
    svgs["glyph-chevron-up.svg"] = _make_logon_glyph_chevron_up_svg()
    svgs["glyph-warning.svg"] = _make_logon_glyph_warning_svg()
    return svgs


def generate_logon_assets(dist_root: Path) -> list[Path]:
    """
    Generate all 37 pure open-source Win7 LogonUI SVG fallback assets into `dist/logon/`
    (and mirror them into extension `assets/logon/` directories when present), LF-normalized.
    """
    svgs = make_logon_ui_svgs()
    logon_dir = dist_root / "logon"
    logon_dir.mkdir(parents=True, exist_ok=True)
    written: list[Path] = []
    for fname, svg_text in svgs.items():
        dst = logon_dir / fname
        _write_lf(dst, svg_text)
        written.append(dst)

    for ext_root in (
        dist_root / "extension" / "aero7-glass@aero7-theme",
        dist_root / "logon-extension" / "aero7-logon@aero7-theme",
    ):
        if ext_root.is_dir():
            ext_logon = ext_root / "assets" / "logon"
            ext_logon.mkdir(parents=True, exist_ok=True)
            for fname, svg_text in svgs.items():
                _write_lf(ext_logon / fname, svg_text)

    return written
