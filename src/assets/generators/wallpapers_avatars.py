#!/usr/bin/env python3
"""
Aero7 Glass - Procedural 2560x1440 Wallpapers, 8 OSS Avatars & 438x63 Logon Brand PNG.

Pure Python 3 stdlib (`math`, `struct`, `zlib`, `shutil`, `subprocess`), zero third-party deps:
  - Default Desktop & Logon Aurora Glass 2560x1440 SVGs (+ optional rsvg-convert rasterization)
  - 7 frozen Windows 7 Aero theme wallpaper suites (3 stylized variants each)
  - 8 geometric / aurora glass 128x128 RGBA PNG fallback user avatars
  - 438x63 transparent RGBA PNG lockscreen brand watermark (`aero7-logon-brand.png`)
"""

from __future__ import annotations

import math
import shutil
import struct
import subprocess
import zlib
from pathlib import Path


def _write_lf(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(text.replace("\r\n", "\n").encode("utf-8"))


# ---------------------------------------------------------------------------
# 1. STUDIO-GRADE 2560x1440 AURORA GLASS WALLPAPERS (7 AERO THEMES)
# ---------------------------------------------------------------------------

def make_desktop_wallpaper_svg() -> str:
    return '''<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 2560 1440" width="2560" height="1440">
  <defs>
    <radialGradient id="skyBg" cx="38%" cy="68%" r="78%">
      <stop offset="0%" stop-color="#6ae8ff"/>
      <stop offset="28%" stop-color="#1e94ec"/>
      <stop offset="66%" stop-color="#0b55ad"/>
      <stop offset="100%" stop-color="#062c6c"/>
    </radialGradient>
    <radialGradient id="topRightDepth" cx="85%" cy="18%" r="58%">
      <stop offset="0%" stop-color="#0a4494" stop-opacity="0.76"/>
      <stop offset="100%" stop-color="#0a4494" stop-opacity="0"/>
    </radialGradient>
    <radialGradient id="lowerLeftAqua" cx="22%" cy="84%" r="42%">
      <stop offset="0%" stop-color="#7efce4" stop-opacity="0.58"/>
      <stop offset="48%" stop-color="#38d8ff" stop-opacity="0.28"/>
      <stop offset="100%" stop-color="#1078d8" stop-opacity="0"/>
    </radialGradient>
    <linearGradient id="ribbonA" x1="0" y1="1" x2="1" y2="0">
      <stop offset="0%" stop-color="#5cf8e8" stop-opacity="0.06"/>
      <stop offset="28%" stop-color="#8cfaff" stop-opacity="0.46"/>
      <stop offset="58%" stop-color="#ffffff" stop-opacity="0.34"/>
      <stop offset="100%" stop-color="#58b8ff" stop-opacity="0"/>
    </linearGradient>
    <linearGradient id="ribbonB" x1="0" y1="0.8" x2="1" y2="0.2">
      <stop offset="0%" stop-color="#74fcce" stop-opacity="0.08"/>
      <stop offset="32%" stop-color="#74f6e2" stop-opacity="0.34"/>
      <stop offset="72%" stop-color="#a2e8ff" stop-opacity="0.22"/>
      <stop offset="100%" stop-color="#1476d8" stop-opacity="0"/>
    </linearGradient>
    <linearGradient id="diagRay" x1="0" y1="0" x2="1" y2="1">
      <stop offset="0%" stop-color="#ffffff" stop-opacity="0.16"/>
      <stop offset="55%" stop-color="#9ee8ff" stop-opacity="0.06"/>
      <stop offset="100%" stop-color="#9ee8ff" stop-opacity="0"/>
    </linearGradient>
    <filter id="blurSoft"><feGaussianBlur stdDeviation="20"/></filter>
    <filter id="blurGlow"><feGaussianBlur stdDeviation="46"/></filter>
  </defs>
  <rect width="2560" height="1440" fill="url(#skyBg)"/>
  <rect width="2560" height="1440" fill="url(#topRightDepth)"/>
  <rect width="2560" height="1440" fill="url(#lowerLeftAqua)"/>
  <!-- Crisp subtle architectural diagonal glass light beams -->
  <polygon points="360,0 820,0 260,1440 -140,1440" fill="url(#diagRay)"/>
  <polygon points="1540,0 1980,0 1320,1440 940,1440" fill="url(#diagRay)"/>
  <!-- Sweeping luminous aurora wave ribbons -->
  <path d="M-120,1320 C380,980 860,640 1440,560 C1920,490 2260,260 2720,40 L2720,280 C2220,520 1860,720 1380,770 C820,830 420,1180 -120,1480 Z"
        fill="url(#ribbonA)" filter="url(#blurSoft)"/>
  <path d="M-160,1260 C340,1040 880,1020 1460,1160 C1860,1260 2180,1120 2680,940 L2680,1140 C2160,1320 1820,1390 1400,1290 C840,1160 360,1220 -160,1460 Z"
        fill="url(#ribbonB)" filter="url(#blurSoft)"/>
  <!-- Razor-sharp luminous white-cyan harmony filaments matching Win7 blueprint -->
  <path d="M-80,1260 C460,1040 1060,960 1560,1140 C1760,1215 1900,1330 2020,1460"
        fill="none" stroke="#ffffff" stroke-opacity="0.72" stroke-width="5.5"/>
  <path d="M-80,1290 C480,1070 1060,995 1545,1170 C1740,1245 1875,1350 1990,1460"
        fill="none" stroke="#b6f8ff" stroke-opacity="0.44" stroke-width="2.4"/>
  <path d="M-60,1180 C440,940 980,740 1560,590 C1980,480 2320,310 2640,130"
        fill="none" stroke="#e4fcff" stroke-opacity="0.34" stroke-width="3.0"/>
  <path d="M-60,1220 C480,985 1020,790 1595,645 C2010,540 2340,365 2640,190"
        fill="none" stroke="#9ef4ff" stroke-opacity="0.22" stroke-width="1.6"/>
  <!-- Delicate emerald-cyan accent filament on lower-left matching blueprint -->
  <path d="M180,1440 C280,1160 480,1040 720,1120 C880,1175 960,1300 1020,1440"
        fill="none" stroke="#96ffda" stroke-opacity="0.46" stroke-width="2.8"/>
  <!-- Subtle glass bokeh highlights -->
  <circle cx="520" cy="1120" r="140" fill="#8efcf0" fill-opacity="0.16" filter="url(#blurGlow)"/>
  <circle cx="1520" cy="610" r="170" fill="#b4f4ff" fill-opacity="0.14" filter="url(#blurGlow)"/>
  <circle cx="485" cy="1148" r="7" fill="#ffffff" fill-opacity="0.62"/>
  <circle cx="628" cy="1095" r="5" fill="#d8fcff" fill-opacity="0.54"/>
  <circle cx="1410" cy="635" r="6" fill="#ffffff" fill-opacity="0.46"/>
</svg>
'''


def make_logon_wallpaper_svg() -> str:
    return '''<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 2560 1440" width="2560" height="1440">
  <defs>
    <radialGradient id="logonBg" cx="50%" cy="42%" r="72%">
      <stop offset="0%" stop-color="#32a8f0"/>
      <stop offset="44%" stop-color="#115eae"/>
      <stop offset="82%" stop-color="#093672"/>
      <stop offset="100%" stop-color="#051c40"/>
    </radialGradient>
    <linearGradient id="waveL" x1="0" y1="0" x2="1" y2="1">
      <stop offset="0%" stop-color="#84faff" stop-opacity="0.38"/>
      <stop offset="50%" stop-color="#40d8de" stop-opacity="0.16"/>
      <stop offset="100%" stop-color="#0c468c" stop-opacity="0"/>
    </linearGradient>
    <filter id="lBlur"><feGaussianBlur stdDeviation="36"/></filter>
  </defs>
  <rect width="2560" height="1440" fill="url(#logonBg)"/>
  <path d="M-100,1440 C380,1040 820,960 1320,1080 C1860,1210 2220,920 2660,540 L2660,1440 Z"
        fill="url(#waveL)" filter="url(#lBlur)"/>
  <path d="M-100,260 C460,420 960,140 1560,260 C2060,360 2320,180 2660,40 L2660,0 L-100,0 Z"
        fill="url(#waveL)" filter="url(#lBlur)"/>
  <path d="M-60,1260 C560,960 1080,980 1620,1090 C2040,1175 2340,950 2620,760"
        fill="none" stroke="#cef8ff" stroke-opacity="0.36" stroke-width="3"/>
</svg>
'''


# Frozen v1.3 Aero7 theme wallpaper group IDs (7 Windows 7 Ultimate Aero themes)
THEME_WALLPAPER_IDS: tuple[str, ...] = (
    "windows7",
    "architecture",
    "characters",
    "landscapes",
    "nature",
    "scenes",
    "china",
)


def _make_aurora_variant_svg(
    bg_stops: tuple[str, str, str, str],
    glow_color: str,
    ribbon_a: tuple[str, str],
    ribbon_b: tuple[str, str],
    accent_stroke: str,
    extra_shapes: str,
    seed_id: str,
) -> str:
    return (
        f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 2560 1440" width="2560" height="1440">\n'
        f'  <defs>\n'
        f'    <radialGradient id="bg_{seed_id}" cx="42%" cy="62%" r="78%">\n'
        f'      <stop offset="0%" stop-color="{bg_stops[0]}"/>\n'
        f'      <stop offset="32%" stop-color="{bg_stops[1]}"/>\n'
        f'      <stop offset="68%" stop-color="{bg_stops[2]}"/>\n'
        f'      <stop offset="100%" stop-color="{bg_stops[3]}"/>\n'
        f'    </radialGradient>\n'
        f'    <radialGradient id="gl_{seed_id}" cx="74%" cy="24%" r="54%">\n'
        f'      <stop offset="0%" stop-color="{glow_color}" stop-opacity="0.46"/>\n'
        f'      <stop offset="100%" stop-color="{glow_color}" stop-opacity="0"/>\n'
        f'    </radialGradient>\n'
        f'    <linearGradient id="ra_{seed_id}" x1="0" y1="1" x2="1" y2="0">\n'
        f'      <stop offset="0%" stop-color="{ribbon_a[0]}" stop-opacity="0.08"/>\n'
        f'      <stop offset="45%" stop-color="{ribbon_a[1]}" stop-opacity="0.44"/>\n'
        f'      <stop offset="100%" stop-color="{ribbon_a[0]}" stop-opacity="0"/>\n'
        f'    </linearGradient>\n'
        f'    <linearGradient id="rb_{seed_id}" x1="0" y1="0.7" x2="1" y2="0.2">\n'
        f'      <stop offset="0%" stop-color="{ribbon_b[0]}" stop-opacity="0.06"/>\n'
        f'      <stop offset="52%" stop-color="{ribbon_b[1]}" stop-opacity="0.36"/>\n'
        f'      <stop offset="100%" stop-color="{ribbon_b[0]}" stop-opacity="0"/>\n'
        f'    </linearGradient>\n'
        f'    <filter id="bs_{seed_id}"><feGaussianBlur stdDeviation="24"/></filter>\n'
        f'    <filter id="bg2_{seed_id}"><feGaussianBlur stdDeviation="52"/></filter>\n'
        f'  </defs>\n'
        f'  <rect width="2560" height="1440" fill="url(#bg_{seed_id})"/>\n'
        f'  <rect width="2560" height="1440" fill="url(#gl_{seed_id})"/>\n'
        f'  <path d="M-120,1240 C420,900 940,660 1520,560 C1980,480 2320,240 2720,60 L2720,300 '
        f'C2260,520 1900,720 1440,780 C880,860 440,1160 -120,1460 Z" fill="url(#ra_{seed_id})" filter="url(#bs_{seed_id})"/>\n'
        f'  <path d="M-140,1320 C360,1080 920,1020 1480,1180 C1900,1300 2240,1120 2700,920 L2700,1160 '
        f'C2220,1340 1840,1420 1400,1310 C840,1180 360,1240 -140,1480 Z" fill="url(#rb_{seed_id})" filter="url(#bs_{seed_id})"/>\n'
        f'{extra_shapes}\n'
        f'  <path d="M-60,1240 C480,1020 1080,940 1580,1120 C1860,1220 2180,1060 2640,860" '
        f'fill="none" stroke="{accent_stroke}" stroke-opacity="0.54" stroke-width="4.0"/>\n'
        f'  <path d="M-60,1160 C460,920 1020,730 1600,590 C2020,490 2340,320 2640,150" '
        f'fill="none" stroke="#ffffff" stroke-opacity="0.34" stroke-width="2.4"/>\n'
        f'</svg>\n'
    )


def make_theme_wallpaper_svgs() -> dict[str, list[tuple[str, str]]]:
    """
    Generate 100% original open-source 2560x1440 SVG wallpaper collections for all 7 frozen
    Windows 7 Aero themes (`windows7`, `architecture`, `characters`, `landscapes`, `nature`,
    `scenes`, `china`). Each theme provides 3 stylized high-craft variants.
    """
    return {
        "windows7": [
            ("aero7-windows7-01.svg", make_desktop_wallpaper_svg()),
            (
                "aero7-windows7-02.svg",
                _make_aurora_variant_svg(
                    ("#84f0ff", "#229ef2", "#0c56b0", "#05265c"),
                    "#7afce8",
                    ("#60f4ff", "#e8fdff"),
                    ("#56d6ff", "#8ffae0"),
                    "#d4fcff",
                    '  <polygon points="480,0 920,0 380,1440 -40,1440" fill="#ffffff" fill-opacity="0.11"/>\n'
                    '  <polygon points="1620,0 2060,0 1440,1440 1020,1440" fill="#a8f0ff" fill-opacity="0.09"/>\n'
                    '  <circle cx="1760" cy="480" r="220" fill="#8efaff" fill-opacity="0.18" filter="url(#bg2_w72)"/>',
                    "w72",
                ),
            ),
            (
                "aero7-windows7-03.svg",
                _make_aurora_variant_svg(
                    ("#72fce2", "#1b96d8", "#0a4c94", "#04204c"),
                    "#92fff0",
                    ("#88ffea", "#ffffff"),
                    ("#4cc8ff", "#98ffda"),
                    "#b6ffef",
                    '  <circle cx="620" cy="960" r="260" fill="#7affea" fill-opacity="0.18" filter="url(#bg2_w73)"/>\n'
                    '  <circle cx="1880" cy="640" r="190" fill="#92e6ff" fill-opacity="0.16" filter="url(#bg2_w73)"/>\n'
                    '  <circle cx="710" cy="910" r="8" fill="#ffffff" fill-opacity="0.64"/>\n'
                    '  <circle cx="1480" cy="540" r="6" fill="#d8fcff" fill-opacity="0.52"/>',
                    "w73",
                ),
            ),
        ],
        "architecture": [
            (
                "aero7-architecture-01.svg",
                _make_aurora_variant_svg(
                    ("#4ea6ff", "#0e60c8", "#043482", "#021844"),
                    "#8cd2ff",
                    ("#60b8ff", "#dceeff"),
                    ("#2072d8", "#7cc8ff"),
                    "#c4e6ff",
                    '  <g stroke="#d8f0ff" stroke-opacity="0.24" stroke-width="2">\n'
                    '    <line x1="0" y1="240" x2="2560" y2="620"/><line x1="0" y1="540" x2="2560" y2="860"/>\n'
                    '    <line x1="0" y1="880" x2="2560" y2="1140"/><line x1="420" y1="0" x2="180" y2="1440"/>\n'
                    '    <line x1="980" y1="0" x2="760" y2="1440"/><line x1="1580" y1="0" x2="1360" y2="1440"/>\n'
                    '    <line x1="2140" y1="0" x2="1940" y2="1440"/>\n'
                    '  </g>\n'
                    '  <polygon points="980,0 1580,0 1360,1440 760,1440" fill="#ffffff" fill-opacity="0.08"/>\n'
                    '  <polygon points="0,980 2560,640 2560,1440 0,1440" fill="#032056" fill-opacity="0.46"/>',
                    "ar1",
                ),
            ),
            (
                "aero7-architecture-02.svg",
                _make_aurora_variant_svg(
                    ("#62b8ff", "#1454b2", "#082d6e", "#031336"),
                    "#9ad8ff",
                    ("#72c4ff", "#eef7ff"),
                    ("#1a66cc", "#86c8ff"),
                    "#d2ecff",
                    '  <path d="M-80,1440 Q640,420 1360,1440" fill="none" stroke="#d4ecff" stroke-opacity="0.34" stroke-width="5"/>\n'
                    '  <path d="M420,1440 Q1240,260 2060,1440" fill="none" stroke="#a6daff" stroke-opacity="0.28" stroke-width="4"/>\n'
                    '  <path d="M1120,1440 Q1880,440 2640,1440" fill="none" stroke="#ffffff" stroke-opacity="0.24" stroke-width="3.5"/>\n'
                    '  <rect x="0" y="1060" width="2560" height="380" fill="#021438" fill-opacity="0.52"/>',
                    "ar2",
                ),
            ),
            (
                "aero7-architecture-03.svg",
                _make_aurora_variant_svg(
                    ("#4698eb", "#0d4a9e", "#062a64", "#02112e"),
                    "#74c2ff",
                    ("#5eb4ff", "#d4ecff"),
                    ("#185cb8", "#74c0ff"),
                    "#b4dcff",
                    '  <polygon points="0,1440 0,760 1180,380 1180,1440" fill="#08306e" fill-opacity="0.55"/>\n'
                    '  <polygon points="1180,380 2560,720 2560,1440 1180,1440" fill="#041c48" fill-opacity="0.62"/>\n'
                    '  <polygon points="1180,380 1240,395 1240,1440 1180,1440" fill="#a8dcff" fill-opacity="0.24"/>\n'
                    '  <line x1="0" y1="760" x2="1180" y2="380" stroke="#e4f4ff" stroke-opacity="0.55" stroke-width="3"/>\n'
                    '  <line x1="1180" y1="380" x2="2560" y2="720" stroke="#9cd4ff" stroke-opacity="0.45" stroke-width="2.5"/>',
                    "ar3",
                ),
            ),
        ],
        "characters": [
            (
                "aero7-characters-01.svg",
                _make_aurora_variant_svg(
                    ("#ffe296", "#d8a84e", "#946f2e", "#4d3814"),
                    "#fff2c4",
                    ("#ffdc7c", "#fff8de"),
                    ("#f29d52", "#ffe59c"),
                    "#fff4cf",
                    '  <circle cx="520" cy="520" r="185" fill="#fff0c0" fill-opacity="0.28"/>\n'
                    '  <circle cx="640" cy="460" r="130" fill="#ffd270" fill-opacity="0.32"/>\n'
                    '  <circle cx="1940" cy="640" r="220" fill="#ffae64" fill-opacity="0.28"/>\n'
                    '  <circle cx="1760" cy="540" r="115" fill="#70d8c8" fill-opacity="0.28"/>\n'
                    '  <polygon points="1260,340 1320,490 1480,505 1355,605 1392,760 1260,676 1128,760 1165,605 1040,505 1200,490" '
                    'fill="#fff6d4" fill-opacity="0.22" stroke="#ffffff" stroke-opacity="0.38" stroke-width="3"/>',
                    "ch1",
                ),
            ),
            (
                "aero7-characters-02.svg",
                _make_aurora_variant_svg(
                    ("#ffd082", "#c88e42", "#7d5426", "#3d2710"),
                    "#ffe8b4",
                    ("#ffb86c", "#fff0c8"),
                    ("#66cfc4", "#ffe09e"),
                    "#ffeec2",
                    '  <rect x="280" y="340" width="320" height="320" rx="64" transform="rotate(-14 440 500)" fill="#ff8a5c" fill-opacity="0.26" stroke="#fff3d4" stroke-opacity="0.36" stroke-width="3"/>\n'
                    '  <circle cx="1280" cy="720" r="250" fill="#ffd466" fill-opacity="0.24" stroke="#ffffff" stroke-opacity="0.30" stroke-width="3"/>\n'
                    '  <rect x="1840" y="420" width="290" height="290" rx="56" transform="rotate(18 1985 565)" fill="#58c4b8" fill-opacity="0.26" stroke="#e4fff8" stroke-opacity="0.34" stroke-width="3"/>',
                    "ch2",
                ),
            ),
            (
                "aero7-characters-03.svg",
                _make_aurora_variant_svg(
                    ("#fce4a6", "#c69648", "#805c28", "#3e2a12"),
                    "#fff5d6",
                    ("#ffca6e", "#fff8e4"),
                    ("#f0a25e", "#ffe6a8"),
                    "#fff4d4",
                    '  <polygon points="780,740 1260,360 1440,680" fill="#fff2cc" fill-opacity="0.24" stroke="#ffffff" stroke-opacity="0.40" stroke-width="2.5"/>\n'
                    '  <polygon points="1260,360 1820,560 1440,680" fill="#ffbe68" fill-opacity="0.28" stroke="#fff6de" stroke-opacity="0.34" stroke-width="2.5"/>\n'
                    '  <polygon points="1440,680 1820,560 1620,960" fill="#f08b54" fill-opacity="0.24"/>\n'
                    '  <circle cx="520" cy="960" r="140" fill="#fff0be" fill-opacity="0.18" filter="url(#bg2_ch3)"/>',
                    "ch3",
                ),
            ),
        ],
        "landscapes": [
            (
                "aero7-landscapes-01.svg",
                _make_aurora_variant_svg(
                    ("#b4c8dc", "#6d8094", "#3d4854", "#1d242c"),
                    "#e4f0fc",
                    ("#c6daee", "#f2f8ff"),
                    ("#7b92a8", "#cadbec"),
                    "#e4effa",
                    '  <path d="M0,1040 L440,680 L880,900 L1420,540 L1940,860 L2340,640 L2560,780 L2560,1440 L0,1440 Z" fill="#323d48" fill-opacity="0.72"/>\n'
                    '  <path d="M0,1160 L580,820 L1140,1020 L1720,740 L2260,980 L2560,880 L2560,1440 L0,1440 Z" fill="#232c35" fill-opacity="0.82"/>\n'
                    '  <path d="M0,1280 L760,1040 L1520,1200 L2140,1020 L2560,1160 L2560,1440 L0,1440 Z" fill="#161c22" fill-opacity="0.88"/>',
                    "ls1",
                ),
            ),
            (
                "aero7-landscapes-02.svg",
                _make_aurora_variant_svg(
                    ("#a8c2d8", "#5f768c", "#344250", "#182028"),
                    "#dcecf8",
                    ("#b6d0e6", "#eef6ff"),
                    ("#6a849e", "#bfd4e8"),
                    "#dcebf8",
                    '  <path d="M0,880 L520,560 L1080,820 L1660,480 L2220,760 L2560,640 L2560,920 L0,920 Z" fill="#2b3744" fill-opacity="0.78"/>\n'
                    '  <rect x="0" y="920" width="2560" height="520" fill="#1c2733" fill-opacity="0.84"/>\n'
                    '  <line x1="0" y1="920" x2="2560" y2="920" stroke="#e4f2ff" stroke-opacity="0.55" stroke-width="2.5"/>\n'
                    '  <path d="M0,960 L520,1220 L1080,1000 L1660,1280 L2220,1040 L2560,1140 L2560,920 L0,920 Z" fill="#465c72" fill-opacity="0.30"/>',
                    "ls2",
                ),
            ),
            (
                "aero7-landscapes-03.svg",
                _make_aurora_variant_svg(
                    ("#c2d0de", "#768492", "#434c56", "#20262c"),
                    "#edf4fa",
                    ("#d2dee8", "#ffffff"),
                    ("#8a98a6", "#d8e2ec"),
                    "#eaf2fa",
                    '  <path d="M0,980 Q640,860 1280,920 T2560,860 L2560,1440 L0,1440 Z" fill="#36404a" fill-opacity="0.68"/>\n'
                    '  <path d="M0,1120 Q720,980 1440,1080 T2560,1020 L2560,1440 L0,1440 Z" fill="#262e36" fill-opacity="0.78"/>\n'
                    '  <path d="M0,1260 Q680,1160 1380,1240 T2560,1200 L2560,1440 L0,1440 Z" fill="#181e24" fill-opacity="0.86"/>',
                    "ls3",
                ),
            ),
        ],
        "nature": [
            (
                "aero7-nature-01.svg",
                _make_aurora_variant_svg(
                    ("#e2b4eb", "#9a64a6", "#583464", "#281430"),
                    "#f8d4ff",
                    ("#c884dc", "#fceaff"),
                    ("#72d4a0", "#e6b8f2"),
                    "#f4d8fc",
                    '  <ellipse cx="920" cy="640" rx="340" ry="180" transform="rotate(-24 920 640)" fill="#f0c4fa" fill-opacity="0.22"/>\n'
                    '  <ellipse cx="1520" cy="760" rx="380" ry="190" transform="rotate(20 1520 760)" fill="#8ce8b8" fill-opacity="0.20"/>\n'
                    '  <circle cx="1180" cy="680" r="68" fill="#ffffff" fill-opacity="0.24" stroke="#ffffff" stroke-opacity="0.58" stroke-width="2.5"/>\n'
                    '  <circle cx="1158" cy="656" r="16" fill="#ffffff" fill-opacity="0.68"/>\n'
                    '  <circle cx="1640" cy="540" r="44" fill="#f8dcff" fill-opacity="0.22" stroke="#ffffff" stroke-opacity="0.46" stroke-width="2"/>',
                    "nt1",
                ),
            ),
            (
                "aero7-nature-02.svg",
                _make_aurora_variant_svg(
                    ("#9ce8bc", "#4a9e74", "#3c4d66", "#1d1a34"),
                    "#d2ffe4",
                    ("#84eab0", "#ecfff4"),
                    ("#b482c8", "#a8f4ca"),
                    "#d8ffea",
                    '  <path d="M-80,1440 C260,960 660,720 1180,620 C780,820 480,1080 280,1440 Z" fill="#1e6446" fill-opacity="0.46"/>\n'
                    '  <path d="M2640,1440 C2220,980 1820,760 1320,680 C1720,880 2020,1120 2220,1440 Z" fill="#3a2854" fill-opacity="0.42"/>\n'
                    '  <circle cx="1280" cy="420" r="240" fill="#e2fff0" fill-opacity="0.20" filter="url(#bg2_nt2)"/>',
                    "nt2",
                ),
            ),
            (
                "aero7-nature-03.svg",
                _make_aurora_variant_svg(
                    ("#d4a4e2", "#865496", "#4c2c5e", "#20102c"),
                    "#f0ccfc",
                    ("#b87ed2", "#f6e4ff"),
                    ("#6ccca4", "#dcb4ea"),
                    "#eed2fa",
                    '  <path d="M180,1440 Q380,860 640,480" fill="none" stroke="#9ef0c4" stroke-opacity="0.46" stroke-width="5"/>\n'
                    '  <path d="M440,1440 Q620,940 880,620" fill="none" stroke="#e8c4fa" stroke-opacity="0.42" stroke-width="4"/>\n'
                    '  <path d="M1960,1440 Q1760,920 1520,560" fill="none" stroke="#c0f4d8" stroke-opacity="0.42" stroke-width="4.5"/>\n'
                    '  <circle cx="640" cy="480" r="26" fill="#ffffff" fill-opacity="0.48"/>\n'
                    '  <circle cx="1520" cy="560" r="22" fill="#f4d8ff" fill-opacity="0.48"/>',
                    "nt3",
                ),
            ),
        ],
        "scenes": [
            (
                "aero7-scenes-01.svg",
                _make_aurora_variant_svg(
                    ("#c692f4", "#7642ad", "#431f6e", "#1a0a32"),
                    "#f0b8ff",
                    ("#a668e6", "#f4dcff"),
                    ("#e278b8", "#c896fa"),
                    "#ecd0ff",
                    '  <ellipse cx="1280" cy="900" rx="920" ry="180" fill="#f6a8d8" fill-opacity="0.26" filter="url(#bg2_sc1)"/>\n'
                    '  <rect x="0" y="920" width="2560" height="520" fill="#210e3e" fill-opacity="0.72"/>\n'
                    '  <line x1="0" y1="920" x2="2560" y2="920" stroke="#f6d2ff" stroke-opacity="0.56" stroke-width="3"/>\n'
                    '  <ellipse cx="1280" cy="1080" rx="520" ry="64" fill="#e69ce8" fill-opacity="0.24" filter="url(#bs_sc1)"/>',
                    "sc1",
                ),
            ),
            (
                "aero7-scenes-02.svg",
                _make_aurora_variant_svg(
                    ("#d89ae8", "#7e44a8", "#48226b", "#1c0b30"),
                    "#ffc4e4",
                    ("#b46ee2", "#fce0ff"),
                    ("#f294b4", "#d69ef6"),
                    "#f4d2fc",
                    '  <path d="M0,1080 Q580,900 1180,1020 T2560,960 L2560,1440 L0,1440 Z" fill="#281244" fill-opacity="0.78"/>\n'
                    '  <path d="M0,1220 Q680,1080 1400,1180 T2560,1120 L2560,1440 L0,1440 Z" fill="#180a2c" fill-opacity="0.88"/>\n'
                    '  <circle cx="1720" cy="520" r="160" fill="#ffd2ec" fill-opacity="0.22" filter="url(#bg2_sc2)"/>',
                    "sc2",
                ),
            ),
            (
                "aero7-scenes-03.svg",
                _make_aurora_variant_svg(
                    ("#9c70e2", "#582e92", "#2d1456", "#110626"),
                    "#d2b0ff",
                    ("#8e62e0", "#ead6ff"),
                    ("#6288e6", "#b692f8"),
                    "#dec8ff",
                    '  <circle cx="480" cy="280" r="4" fill="#ffffff" fill-opacity="0.78"/>\n'
                    '  <circle cx="920" cy="190" r="3" fill="#e8dcff" fill-opacity="0.72"/>\n'
                    '  <circle cx="1460" cy="260" r="5" fill="#ffffff" fill-opacity="0.84"/>\n'
                    '  <circle cx="1980" cy="210" r="3.5" fill="#dcd0ff" fill-opacity="0.74"/>\n'
                    '  <circle cx="2220" cy="360" r="4" fill="#ffffff" fill-opacity="0.70"/>\n'
                    '  <path d="M1880,320 A96,96 0 1,0 1990,450 A76,76 0 1,1 1880,320 Z" fill="#f6ecff" fill-opacity="0.74"/>',
                    "sc3",
                ),
            ),
        ],
        "china": [
            (
                "aero7-china-01.svg",
                _make_aurora_variant_svg(
                    ("#f8d2a0", "#d48d56", "#8c4828", "#3e1c10"),
                    "#ffebd0",
                    ("#f4b678", "#fff0d8"),
                    ("#e2764e", "#fad09c"),
                    "#ffe6c4",
                    '  <path d="M0,1140 Q260,640 520,1040 Q780,580 1060,980 Q1380,620 1680,1020 Q2020,560 2320,960 L2560,840 L2560,1440 L0,1440 Z" fill="#5e2a18" fill-opacity="0.62"/>\n'
                    '  <path d="M0,1240 Q420,920 840,1160 Q1280,860 1760,1140 Q2180,920 2560,1100 L2560,1440 L0,1440 Z" fill="#3c1a0e" fill-opacity="0.76"/>\n'
                    '  <circle cx="1820" cy="380" r="145" fill="#fff0cc" fill-opacity="0.34" filter="url(#bs_cn1)"/>',
                    "cn1",
                ),
            ),
            (
                "aero7-china-02.svg",
                _make_aurora_variant_svg(
                    ("#f6c48c", "#c86c42", "#7e2c1e", "#34100c"),
                    "#ffe2b8",
                    ("#f29c64", "#ffe8cc"),
                    ("#d8543c", "#f8c894"),
                    "#ffe0b8",
                    '  <path d="M220,1020 Q680,980 960,840 L1600,840 Q1880,980 2340,1020 L2120,1060 L440,1060 Z" fill="#3c120d" fill-opacity="0.82"/>\n'
                    '  <rect x="660" y="1060" width="1240" height="380" fill="#2a0c08" fill-opacity="0.82"/>\n'
                    '  <circle cx="540" cy="440" r="18" fill="#ffd8c4" fill-opacity="0.46"/>\n'
                    '  <circle cx="620" cy="510" r="12" fill="#ffe6d6" fill-opacity="0.40"/>\n'
                    '  <circle cx="1980" cy="480" r="16" fill="#ffd8c4" fill-opacity="0.44"/>',
                    "cn2",
                ),
            ),
            (
                "aero7-china-03.svg",
                _make_aurora_variant_svg(
                    ("#e8dcc0", "#a69c74", "#5c6858", "#243028"),
                    "#fff4d8",
                    ("#d8c89a", "#faf2dc"),
                    ("#8eb89c", "#e4d8b4"),
                    "#f2e8cc",
                    '  <path d="M0,1080 Q640,940 1280,1060 T2560,980 L2560,1440 L0,1440 Z" fill="#3c4e42" fill-opacity="0.62"/>\n'
                    '  <path d="M0,1240 Q760,1100 1520,1220 T2560,1160 L2560,1440 L0,1440 Z" fill="#243228" fill-opacity="0.76"/>\n'
                    '  <line x1="2120" y1="1440" x2="2180" y2="320" stroke="#223426" stroke-opacity="0.56" stroke-width="10"/>\n'
                    '  <line x1="2260" y1="1440" x2="2300" y2="460" stroke="#223426" stroke-opacity="0.46" stroke-width="8"/>\n'
                    '  <ellipse cx="2060" cy="540" rx="84" ry="18" transform="rotate(-26 2060 540)" fill="#2a4030" fill-opacity="0.50"/>\n'
                    '  <ellipse cx="2240" cy="680" rx="76" ry="16" transform="rotate(24 2240 680)" fill="#2a4030" fill-opacity="0.46"/>',
                    "cn3",
                ),
            ),
        ],
    }


def generate_theme_wallpapers(wall_dir: Path) -> int:
    """Write open-source procedural 2560x1440 SVG wallpapers for all 7 frozen Aero themes."""
    themes_root = wall_dir / "themes"
    written = 0
    for theme_id, items in make_theme_wallpaper_svgs().items():
        tdir = themes_root / theme_id
        tdir.mkdir(parents=True, exist_ok=True)
        for fname, svg_text in items:
            _write_lf(tdir / fname, svg_text)
            written += 1
    return written


# ---------------------------------------------------------------------------
# 2. PURE-PYTHON GEOMETRIC / AURORA GLASS FALLBACK AVATARS (M3.2 OPEN-SOURCE)
# ---------------------------------------------------------------------------

def _png_chunk(tag: bytes, data: bytes) -> bytes:
    crc = zlib.crc32(tag + data) & 0xFFFFFFFF
    return struct.pack(">I", len(data)) + tag + data + struct.pack(">I", crc)


def _encode_rgba_png(width: int, height: int, rows: list[bytes]) -> bytes:
    raw = b"".join(b"\x00" + r for r in rows)
    ihdr = struct.pack(">IIBBBBB", width, height, 8, 6, 0, 0, 0)
    return (
        b"\x89PNG\r\n\x1a\n"
        + _png_chunk(b"IHDR", ihdr)
        + _png_chunk(b"IDAT", zlib.compress(raw, level=6))
        + _png_chunk(b"IEND", b"")
    )


def _smoothstep(edge0: float, edge1: float, x: float) -> float:
    if edge0 == edge1:
        return 0.0 if x < edge0 else 1.0
    t = (x - edge0) / (edge1 - edge0)
    if t <= 0.0:
        return 0.0
    if t >= 1.0:
        return 1.0
    return t * t * (3.0 - 2.0 * t)


def _dist_seg(px: float, py: float, x1: float, y1: float, x2: float, y2: float) -> float:
    dx, dy = x2 - x1, y2 - y1
    l2 = dx * dx + dy * dy
    if l2 < 1e-9:
        return math.hypot(px - x1, py - y1)
    t = max(0.0, min(1.0, ((px - x1) * dx + (py - y1) * dy) / l2))
    return math.hypot(px - (x1 + t * dx), py - (y1 + t * dy))


def _render_aero_avatar_png(
    size: int,
    shape: str,
    bg_top: tuple[float, float, float],
    bg_bot: tuple[float, float, float],
    aurora: tuple[float, float, float],
    accent: tuple[float, float, float],
    phase: float,
) -> bytes:
    """Render an original 128x128 geometric/aurora Aero7 glass user avatar PNG."""
    rows: list[bytes] = []
    inv = 1.0 / float(max(1, size - 1))
    cos35, sin35 = math.cos(0.61), math.sin(0.61)
    sqrt3_2 = 0.8660254037844386

    for y in range(size):
        ty = y * inv
        v = ty * 2.0 - 1.0
        row = bytearray(size * 4)
        edge_y = min(y, size - 1 - y)

        for x in range(size):
            tx = x * inv
            u = tx * 2.0 - 1.0

            gt = max(0.0, min(1.0, 0.62 * ty + 0.38 * tx))
            r = bg_top[0] + (bg_bot[0] - bg_top[0]) * gt
            g = bg_top[1] + (bg_bot[1] - bg_top[1]) * gt
            b = bg_top[2] + (bg_bot[2] - bg_top[2]) * gt

            dx0 = u + 0.36
            dy0 = v + 0.42
            bloom = math.exp(-(dx0 * dx0 + dy0 * dy0) * 1.45) * 0.42
            r += (aurora[0] * 0.55 + 255.0 * 0.45 - r) * bloom
            g += (aurora[1] * 0.55 + 255.0 * 0.45 - g) * bloom
            b += (aurora[2] * 0.55 + 255.0 * 0.45 - b) * bloom

            rib_y = 0.22 * math.sin(2.4 * u + phase) - 0.16 * u
            rib_d = v - rib_y
            rib = math.exp(-(rib_d * rib_d) * 14.0) * 0.44
            rib_core = math.exp(-(rib_d * rib_d) * 85.0) * 0.22
            r += (aurora[0] - r) * rib + (255.0 - r) * rib_core
            g += (aurora[1] - g) * rib + (255.0 - g) * rib_core
            b += (aurora[2] - b) * rib + (255.0 - b) * rib_core

            dist_c = math.hypot(u, v)
            emblem = 0.0
            facet = 0.5

            if shape == "star4":
                au, av = abs(u), abs(v)
                d_star = (au ** 0.72 + av ** 0.72) ** (1.0 / 0.72) - 0.68
                emblem = 1.0 - _smoothstep(-0.025, 0.025, d_star)
                inner_d = math.hypot(u, v) - 0.20
                inner_m = 1.0 - _smoothstep(-0.025, 0.025, inner_d)
                facet = 0.85 - 0.40 * _smoothstep(-0.028, 0.028, u + v)
                emblem = max(emblem * 0.78, inner_m * 0.92)
            elif shape == "leaf":
                lu = u * cos35 - v * sin35
                lv = u * sin35 + v * cos35
                d_vesica = max(math.hypot(lu - 0.36, lv) - 0.66, math.hypot(lu + 0.36, lv) - 0.66)
                emblem = (1.0 - _smoothstep(-0.025, 0.025, d_vesica)) * 0.84
                vein = math.exp(-(lu * lu) * 180.0) * emblem * 0.45
                facet = (0.78 - 0.30 * _smoothstep(-0.024, 0.024, lu)) + vein
            elif shape == "sunburst":
                ang = math.atan2(v, u)
                rad = 0.56 + 0.13 * math.cos(8.0 * ang)
                d_sun = dist_c - rad
                outer_m = (1.0 - _smoothstep(-0.025, 0.025, d_sun)) * 0.76
                ring_m = (1.0 - _smoothstep(0.03, 0.075, abs(dist_c - 0.32))) * 0.88
                emblem = max(outer_m, ring_m)
                facet = 0.72 + 0.25 * math.cos(ang + 0.8)
            elif shape == "orb":
                orb_m = (1.0 - _smoothstep(-0.025, 0.025, dist_c - 0.46)) * 0.86
                ou = u * cos35 - v * sin35
                ov = (u * sin35 + v * cos35) * 2.35
                ring_m = (1.0 - _smoothstep(0.035, 0.085, abs(math.hypot(ou, ov) - 0.68))) * 0.78
                emblem = max(orb_m, ring_m)
                hl = math.exp(-((u + 0.18) ** 2 + (v + 0.20) ** 2) * 8.0)
                facet = 0.42 + 0.55 * hl
            elif shape == "hexprism":
                au, av = abs(u), abs(v)
                d_hex = max(au * sqrt3_2 + av * 0.5, av) - 0.54
                emblem = (1.0 - _smoothstep(-0.025, 0.025, d_hex)) * 0.84
                s_top = 1.0 - _smoothstep(-0.022, 0.022, v + 0.52 * abs(u))
                s_left = 1.0 - _smoothstep(-0.022, 0.022, u)
                facet = s_top * 0.88 + (1.0 - s_top) * (s_left * 0.62 + (1.0 - s_left) * 0.36)
            elif shape == "diamond":
                d1 = abs(u) + abs(v) - 0.74
                d2 = max(abs(u), abs(v)) - 0.44
                m1 = (1.0 - _smoothstep(-0.025, 0.025, d1)) * 0.58
                m2 = (1.0 - _smoothstep(-0.025, 0.025, d2)) * 0.82
                emblem = max(m1, m2)
                facet = 0.82 - 0.36 * _smoothstep(-0.028, 0.028, u - v)
            elif shape == "wave":
                w1 = 1.0 - _smoothstep(0.035, 0.08, abs(dist_c - 0.64))
                w2 = 1.0 - _smoothstep(0.035, 0.08, abs(dist_c - 0.40))
                w3 = 1.0 - _smoothstep(-0.025, 0.025, dist_c - 0.18)
                emblem = max(w1 * 0.62, w2 * 0.76, w3 * 0.90)
                facet = 0.55 + 0.35 * (1.0 - ty)
            else:  # lotus
                ang = math.atan2(v, u)
                rad = 0.44 + 0.24 * abs(math.cos(3.0 * ang))
                d_lot = dist_c - rad
                petal = (1.0 - _smoothstep(-0.025, 0.025, d_lot)) * 0.80
                core = (1.0 - _smoothstep(-0.025, 0.025, dist_c - 0.18)) * 0.94
                emblem = max(petal, core)
                facet = 0.48 + 0.48 * max(0.0, 1.0 - dist_c * 1.1)

            if emblem > 0.0:
                cr = accent[0] * (0.55 + 0.45 * facet) + 255.0 * (0.38 * max(0.0, facet - 0.4))
                cg = accent[1] * (0.55 + 0.45 * facet) + 255.0 * (0.38 * max(0.0, facet - 0.4))
                cb = accent[2] * (0.55 + 0.45 * facet) + 255.0 * (0.38 * max(0.0, facet - 0.4))
                r += (min(255.0, cr) - r) * emblem
                g += (min(255.0, cg) - g) * emblem
                b += (min(255.0, cb) - b) * emblem

            dome_curve = -0.06 + 0.18 * (u * u)
            dome = (1.0 - _smoothstep(-0.05, 0.06, v - dome_curve)) * (0.30 - 0.16 * ty)
            if dome > 0.0:
                r += (255.0 - r) * dome
                g += (255.0 - g) * dome
                b += (255.0 - b) * dome

            edge_d = min(edge_y, x, size - 1 - x)
            if edge_d == 0:
                r *= 0.56
                g *= 0.60
                b *= 0.66
            elif edge_d <= 2:
                rim = 0.36 if edge_d == 1 else 0.16
                r += (255.0 - r) * rim
                g += (255.0 - g) * rim
                b += (255.0 - b) * rim

            off = x * 4
            row[off] = max(0, min(255, int(round(r))))
            row[off + 1] = max(0, min(255, int(round(g))))
            row[off + 2] = max(0, min(255, int(round(b))))
            row[off + 3] = 255
        rows.append(bytes(row))
    return _encode_rgba_png(size, size, rows)


def generate_fallback_avatars(avatars_dir: Path, size: int = 128) -> int:
    """
    Generate original 100% open-source geometric / aurora glass 128x128 PNG user avatars
    into `dist/avatars/` as a clean-room fallback when no local BYOA avatars are present.
    """
    avatars_dir.mkdir(parents=True, exist_ok=True)
    presets = [
        ("aero7-aurora-sapphire.png", "star4", (18.0, 96.0, 188.0), (8.0, 38.0, 96.0), (88.0, 224.0, 255.0), (145.0, 236.0, 255.0), 0.3),
        ("aero7-aurora-emerald.png", "leaf", (14.0, 134.0, 112.0), (8.0, 56.0, 62.0), (108.0, 246.0, 184.0), (156.0, 255.0, 196.0), 1.1),
        ("aero7-aurora-amber.png", "sunburst", (222.0, 118.0, 24.0), (118.0, 42.0, 12.0), (255.0, 226.0, 118.0), (255.0, 214.0, 102.0), 2.0),
        ("aero7-aurora-amethyst.png", "orb", (94.0, 56.0, 178.0), (32.0, 18.0, 82.0), (196.0, 146.0, 255.0), (218.0, 176.0, 255.0), 2.8),
        ("aero7-prism-cyan.png", "hexprism", (14.0, 138.0, 198.0), (10.0, 58.0, 116.0), (126.0, 244.0, 255.0), (178.0, 248.0, 255.0), 0.7),
        ("aero7-prism-coral.png", "diamond", (204.0, 64.0, 94.0), (92.0, 22.0, 54.0), (255.0, 176.0, 148.0), (255.0, 192.0, 178.0), 1.7),
        ("aero7-crystal-wave.png", "wave", (12.0, 112.0, 152.0), (6.0, 42.0, 74.0), (84.0, 236.0, 226.0), (138.0, 246.0, 240.0), 3.4),
        ("aero7-crystal-lotus.png", "lotus", (52.0, 126.0, 206.0), (24.0, 52.0, 118.0), (255.0, 224.0, 158.0), (255.0, 238.0, 190.0), 4.2),
    ]
    for fname, shape, bg_top, bg_bot, aurora, accent, phase in presets:
        png_bytes = _render_aero_avatar_png(size, shape, bg_top, bg_bot, aurora, accent, phase)
        (avatars_dir / fname).write_bytes(png_bytes)
    return len(presets)


# ---------------------------------------------------------------------------
# 3. PURE-PYTHON TRANSPARENT LOCKSCREEN BRAND WATERMARK (438x63 RGBA PNG)
# ---------------------------------------------------------------------------

LOGON_BRAND_WIDTH = 438
LOGON_BRAND_HEIGHT = 63


def _sample_arc_segments(
    cx: float,
    cy: float,
    rx: float,
    ry: float,
    a0: float,
    a1: float,
    steps: int = 16,
) -> list[tuple[float, float, float, float]]:
    segs: list[tuple[float, float, float, float]] = []
    px = cx + rx * math.cos(a0)
    py = cy + ry * math.sin(a0)
    for i in range(1, steps + 1):
        t = i / float(steps)
        ang = a0 + (a1 - a0) * t
        nx = cx + rx * math.cos(ang)
        ny = cy + ry * math.sin(ang)
        segs.append((px, py, nx, ny))
        px, py = nx, ny
    return segs


def _brand_glyph_segments(ch: str) -> tuple[float, list[tuple[float, float, float, float]]]:
    """Smooth vector-stroke glyph primitives in normalized [0..adv] x [0..1] cap box."""
    pi = math.pi
    if ch == "A":
        return 0.68, [
            (0.05, 1.00, 0.34, 0.02),
            (0.34, 0.02, 0.63, 1.00),
            (0.15, 0.68, 0.53, 0.68),
        ]
    if ch == "e":
        segs = _sample_arc_segments(0.28, 0.64, 0.23, 0.36, 0.24 * pi, 2.00 * pi, 18)
        segs.append((0.06, 0.62, 0.51, 0.62))
        return 0.56, segs
    if ch == "r":
        segs = [(0.10, 0.29, 0.10, 1.00)]
        segs.extend(_sample_arc_segments(0.26, 0.48, 0.16, 0.20, 1.00 * pi, 1.72 * pi, 10))
        return 0.38, segs
    if ch == "o":
        return 0.58, _sample_arc_segments(0.29, 0.64, 0.24, 0.36, 0.0, 2.0 * pi, 20)
    if ch == "7":
        return 0.58, [
            (0.04, -0.04, 0.54, -0.04),
            (0.54, -0.04, 0.38, 0.30),
            (0.38, 0.30, 0.26, 0.66),
            (0.26, 0.66, 0.20, 1.00),
        ]
    if ch == "G":
        segs = _sample_arc_segments(0.37, 0.50, 0.31, 0.49, 0.18 * pi, 1.80 * pi, 22)
        segs.append((0.40, 0.54, 0.66, 0.54))
        segs.append((0.66, 0.54, 0.66, 0.90))
        return 0.72, segs
    if ch == "l":
        return 0.22, [(0.11, 0.00, 0.11, 1.00)]
    if ch == "a":
        segs = _sample_arc_segments(0.25, 0.48, 0.19, 0.19, 1.15 * pi, 2.00 * pi, 14)
        segs.append((0.44, 0.48, 0.44, 1.00))
        segs.extend(_sample_arc_segments(0.24, 0.80, 0.19, 0.19, 0.20 * pi, 1.78 * pi, 16))
        segs.append((0.24, 0.61, 0.44, 0.61))
        return 0.52, segs
    if ch == "s":
        segs = _sample_arc_segments(0.23, 0.45, 0.17, 0.16, 0.62 * pi, 1.86 * pi, 14)
        segs.append((0.17, 0.60, 0.30, 0.66))
        segs.extend(_sample_arc_segments(0.23, 0.82, 0.18, 0.17, -0.34 * pi, 0.88 * pi, 14))
        return 0.46, segs
    return 0.32, []


def _blend_rgba_over(
    buf_r: list[float],
    buf_g: list[float],
    buf_b: list[float],
    buf_a: list[float],
    idx: int,
    sr: float,
    sg: float,
    sb: float,
    sa: float,
) -> None:
    if sa <= 0.0:
        return
    da = buf_a[idx]
    out_a = sa + da * (1.0 - sa)
    if out_a <= 1e-6:
        return
    inv = 1.0 / out_a
    buf_r[idx] = (sr * sa + buf_r[idx] * da * (1.0 - sa)) * inv
    buf_g[idx] = (sg * sa + buf_g[idx] * da * (1.0 - sa)) * inv
    buf_b[idx] = (sb * sa + buf_b[idx] * da * (1.0 - sa)) * inv
    buf_a[idx] = out_a


def _render_logon_brand_png(
    width: int = LOGON_BRAND_WIDTH,
    height: int = LOGON_BRAND_HEIGHT,
) -> bytes:
    """
    Render a 100% original open-source 438x63 transparent RGBA PNG lockscreen/logon
    watermark featuring a luminous 4-pane glass emblem and crisp white `Aero7 Glass`
    lettering with a subtle soft drop shadow (pure Python stdlib `math`+`struct`+`zlib`).
    """
    total = width * height
    buf_r = [0.0] * total
    buf_g = [0.0] * total
    buf_b = [0.0] * total
    buf_a = [0.0] * total

    em_cx = 114.0
    em_cy = 31.5
    pane_specs = (
        (-21.0, -1.6, -18.5, -1.5, (255.0, 128.0, 68.0), (218.0, 48.0, 24.0)),
        (1.6, 21.0, -18.5, -1.5, (164.0, 232.0, 68.0), (88.0, 168.0, 24.0)),
        (-21.0, -1.6, 1.5, 18.5, (86.0, 212.0, 255.0), (18.0, 118.0, 214.0)),
        (1.6, 21.0, 1.5, 18.5, (255.0, 224.0, 86.0), (236.0, 152.0, 16.0)),
    )

    def _pane_sdf(lx: float, ly: float, u0: float, u1: float, v0: float, v1: float) -> tuple[float, float, float]:
        u = lx + ly * 0.14
        wave = 2.6 * math.sin((u / 21.0) * math.pi * 0.85)
        v = ly - wave
        uc = 0.5 * (u0 + u1)
        vc = 0.5 * (v0 + v1)
        hw = 0.5 * (u1 - u0) - 2.2
        hh = 0.5 * (v1 - v0) - 2.2
        dx = max(abs(u - uc) - hw, 0.0)
        dy = max(abs(v - vc) - hh, 0.0)
        dist = math.hypot(dx, dy) - 2.2
        nu = (u - u0) / max(1e-3, (u1 - u0))
        nv = (v - v0) / max(1e-3, (v1 - v0))
        return dist, nu, nv

    ex0 = max(0, int(em_cx - 32))
    ex1 = min(width, int(em_cx + 34))
    ey0 = max(0, int(em_cy - 28))
    ey1 = min(height, int(em_cy + 29))
    for y in range(ey0, ey1):
        row_off = y * width
        for x in range(ex0, ex1):
            lx = (x + 0.5) - em_cx
            ly = (y + 0.5) - em_cy
            sh_best = 999.0
            for u0, u1, v0, v1, _ct, _cb in pane_specs:
                sd, _, _ = _pane_sdf(lx - 1.4, ly - 2.0, u0, u1, v0, v1)
                if sd < sh_best:
                    sh_best = sd
            if sh_best < 3.4:
                sh_cov = _smoothstep(3.4, -0.6, sh_best) * 0.40
                _blend_rgba_over(buf_r, buf_g, buf_b, buf_a, row_off + x, 6.0, 22.0, 52.0, sh_cov)

            for u0, u1, v0, v1, c_top, c_bot in pane_specs:
                d_center, nu, nv = _pane_sdf(lx, ly, u0, u1, v0, v1)
                if d_center > 1.8:
                    continue
                cov = 0.0
                for oy in (-0.25, 0.25):
                    for ox in (-0.25, 0.25):
                        ds, _, _ = _pane_sdf(lx + ox, ly + oy, u0, u1, v0, v1)
                        cov += _smoothstep(0.65, -0.65, ds) * 0.25
                if cov <= 0.002:
                    continue
                t_grad = max(0.0, min(1.0, nv * 0.85 + nu * 0.15))
                pr = c_top[0] * (1.0 - t_grad) + c_bot[0] * t_grad
                pg = c_top[1] * (1.0 - t_grad) + c_bot[1] * t_grad
                pb = c_top[2] * (1.0 - t_grad) + c_bot[2] * t_grad
                spec = _smoothstep(0.55, 0.0, nv) * 0.36
                rim = _smoothstep(-2.4, -0.3, d_center) * 0.24
                pr = min(255.0, pr + (255.0 - pr) * (spec + rim))
                pg = min(255.0, pg + (255.0 - pg) * (spec + rim))
                pb = min(255.0, pb + (255.0 - pb) * (spec + rim))
                _blend_rgba_over(buf_r, buf_g, buf_b, buf_a, row_off + x, pr, pg, pb, cov * 0.96)

    stroke_items: list[tuple[float, float, float, float, float, float]] = []

    def _layout_word(
        word: str,
        start_x: float,
        base_y: float,
        cap_h: float,
        radius: float,
        alpha_peak: float,
        tracking: float,
    ) -> float:
        cur_x = start_x
        top_y = base_y - cap_h
        for ch in word:
            adv, segs = _brand_glyph_segments(ch)
            for x1, y1, x2, y2 in segs:
                stroke_items.append((
                    cur_x + x1 * cap_h,
                    top_y + y1 * cap_h,
                    cur_x + x2 * cap_h,
                    top_y + y2 * cap_h,
                    radius,
                    alpha_peak,
                ))
            cur_x += adv * cap_h + tracking
        return cur_x

    x_after_aero = _layout_word("Aero", 150.0, 45.5, 31.0, 1.48, 0.96, 3.0)
    x_after_7 = _layout_word("7", x_after_aero + 1.0, 45.5, 31.0, 1.56, 0.98, 2.0)
    _layout_word("Glass", x_after_7 + 15.0, 45.5, 25.0, 1.08, 0.88, 2.8)

    tx0 = max(0, int(min(min(s[0], s[2]) for s in stroke_items) - 6))
    tx1 = min(width, int(max(max(s[0], s[2]) for s in stroke_items) + 8))
    ty0 = max(0, int(min(min(s[1], s[3]) for s in stroke_items) - 6))
    ty1 = min(height, int(max(max(s[1], s[3]) for s in stroke_items) + 8))

    seg_records = [
        (
            x1,
            y1,
            x2,
            y2,
            rad,
            alp,
            min(x1, x2) - rad - 4.5,
            max(x1, x2) + rad + 5.5,
            min(y1, y2) - rad - 4.5,
            max(y1, y2) + rad + 5.5,
        )
        for x1, y1, x2, y2, rad, alp in stroke_items
    ]

    for y in range(ty0, ty1):
        py = y + 0.5
        row_off = y * width
        row_segs = [s for s in seg_records if s[8] <= py <= s[9]]
        if not row_segs:
            continue
        for x in range(tx0, tx1):
            px = x + 0.5
            best_fg = 0.0
            best_sh = 0.0
            for x1, y1, x2, y2, rad, alp, bx0, bx1, _by0, _by1 in row_segs:
                if px < bx0 or px > bx1:
                    continue
                d_sh = _dist_seg(px - 1.2, py - 1.8, x1, y1, x2, y2) - rad
                if d_sh < 2.8:
                    sh = _smoothstep(2.8, -0.5, d_sh) * 0.42 * alp
                    if sh > best_sh:
                        best_sh = sh
                d_fg = _dist_seg(px, py, x1, y1, x2, y2) - rad
                if d_fg < 0.9:
                    fg = _smoothstep(0.85, -0.65, d_fg) * alp
                    if fg > best_fg:
                        best_fg = fg
            idx = row_off + x
            if best_sh > 0.002:
                _blend_rgba_over(buf_r, buf_g, buf_b, buf_a, idx, 4.0, 22.0, 56.0, best_sh)
            if best_fg > 0.002:
                _blend_rgba_over(buf_r, buf_g, buf_b, buf_a, idx, 255.0, 255.0, 255.0, best_fg)

    rows: list[bytes] = []
    for y in range(height):
        row = bytearray(width * 4)
        base = y * width
        for x in range(width):
            idx = base + x
            a = int(round(max(0.0, min(1.0, buf_a[idx])) * 255.0))
            if a == 0:
                continue
            off = x * 4
            row[off] = int(round(max(0.0, min(255.0, buf_r[idx]))))
            row[off + 1] = int(round(max(0.0, min(255.0, buf_g[idx]))))
            row[off + 2] = int(round(max(0.0, min(255.0, buf_b[idx]))))
            row[off + 3] = a
        rows.append(bytes(row))
    return _encode_rgba_png(width, height, rows)


def generate_logon_brand_png(wall_dir: Path) -> Path:
    """Write the 438x63 open-source transparent PNG lockscreen watermark (`aero7-logon-brand.png`)."""
    wall_dir.mkdir(parents=True, exist_ok=True)
    out_path = wall_dir / "aero7-logon-brand.png"
    out_path.write_bytes(_render_logon_brand_png(LOGON_BRAND_WIDTH, LOGON_BRAND_HEIGHT))
    return out_path


def generate_wallpapers_and_brand(wall_dir: Path, *, rasterize_wallpapers: bool = True) -> None:
    """Generate desktop/logon SVGs, 7 theme wallpaper suites, brand watermark, and optional PNG rasterization."""
    wall_dir.mkdir(parents=True, exist_ok=True)
    desk_svg = wall_dir / "aero7-desktop.svg"
    logon_svg = wall_dir / "aero7-logon.svg"
    _write_lf(desk_svg, make_desktop_wallpaper_svg())
    _write_lf(logon_svg, make_logon_wallpaper_svg())
    generate_theme_wallpapers(wall_dir)
    generate_logon_brand_png(wall_dir)

    rsvg = shutil.which("rsvg-convert") if rasterize_wallpapers else None
    if rsvg:
        subprocess.run([rsvg, "-w", "2560", "-h", "1440", str(desk_svg), "-o", str(wall_dir / "aero7-desktop.png")], check=True)
        subprocess.run([rsvg, "-w", "2560", "-h", "1440", str(logon_svg), "-o", str(wall_dir / "aero7-logon.png")], check=True)
