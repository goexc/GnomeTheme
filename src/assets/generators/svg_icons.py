#!/usr/bin/env python3
"""
Aero7 Glass - Original Procedural SVG Icon Theme, Start Orbs & Extension Assets.

Pure Python 3 stdlib, zero copyrighted Windows binaries or assets:
  - 3-state luminous Start Orbs, Flip 3D icon, and Taskbar notification tray SVGs
  - Complete open-source Win7 Aero SVG icon suite covering ALL 95 WINDOWS_ICON_MAP
    entries plus `aero7-cp-defaults` and dedicated accessory app icons
  - Symbolic window caption icons & Explorer command-bar / address-bar actions
"""

from __future__ import annotations

import math
import sys
from pathlib import Path

_ASSETS_DIR = str(Path(__file__).resolve().parent.parent)
if _ASSETS_DIR not in sys.path:
    sys.path.insert(0, _ASSETS_DIR)

from aero7_icons_studio import (  # noqa: E402
    make_calculator_app_svg,
    make_computer_svg as make_studio_computer_svg,
    make_doc_svg as make_studio_doc_svg,
    make_explorer_app_svg as make_studio_explorer_svg,
    make_folder_svg as make_studio_folder_svg,
    make_globe_svg as make_studio_globe_svg,
    make_hdd_svg as make_studio_hdd_svg,
    make_monitor_app_svg as make_studio_monitor_svg,
    make_notepad_app_svg,
    make_settings_app_svg as make_studio_settings_svg,
    make_software_app_svg,
    make_terminal_app_svg as make_studio_terminal_svg,
    make_trash_svg as make_studio_trash_svg,
    make_zip_folder_svg as make_studio_zip_folder_svg,
)


def _write_lf(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(text.replace("\r\n", "\n").encode("utf-8"))


# ---------------------------------------------------------------------------
# 1. LUMINOUS 3-STATE START ORB, TRAY & FLIP 3D QUICK-LAUNCH ICON (SVG)
# ---------------------------------------------------------------------------

def make_start_orb_svg(state: str) -> str:
    """
    Windows 7 Ultimate Start Orb procedural vector (64x64 viewBox):
    - Radiant 4-color wavy glass flag inside luminous ocean-sapphire jewel sphere
    - Curved frosted-white upper specular glass dome + turquoise lower caustic glow
    - Brushed silver-steel bezel + hover halo & pressed core states
    """
    if state == "hover":
        core_top, core_mid, core_edge = "#2cc0f8", "#1274b8", "#063664"
        aura_core, aura_mid, aura_op = "#d2feff", "#4ae8ff", "1.00"
        rim_top, rim_mid, rim_bot = "#ffffff", "#66bce6", "#c8f8ff"
        dome_op_top, dome_op_bot = "0.86", "0.24"
        flag_sat_glow = "0.42"
        outer_halo = (
            '<circle cx="32" cy="32" r="30.6" fill="#5ce8ff" fill-opacity="0.22"/>'
            '<circle cx="32" cy="32" r="29.9" fill="none" stroke="#98f4ff" stroke-opacity="0.82" stroke-width="1.8"/>'
        )
    elif state == "active":
        core_top, core_mid, core_edge = "#147eb8", "#08487c", "#032240"
        aura_core, aura_mid, aura_op = "#9efaff", "#22c8ee", "0.96"
        rim_top, rim_mid, rim_bot = "#e8f8ff", "#3e80aa", "#a6f0ff"
        dome_op_top, dome_op_bot = "0.68", "0.14"
        flag_sat_glow = "0.34"
        outer_halo = '<circle cx="32" cy="32" r="29.8" fill="none" stroke="#7ceeff" stroke-opacity="0.72" stroke-width="1.5"/>'
    else:
        core_top, core_mid, core_edge = "#187cb2", "#0b4e82", "#042646"
        aura_core, aura_mid, aura_op = "#7af8ff", "#1cc8ec", "0.94"
        rim_top, rim_mid, rim_bot = "#e0f2fc", "#467698", "#8ce2f4"
        dome_op_top, dome_op_bot = "0.78", "0.18"
        flag_sat_glow = "0.26"
        outer_halo = ""

    return f'''<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 64 64" width="64" height="64">
  <defs>
    <clipPath id="orbClip">
      <circle cx="32" cy="32" r="27.4"/>
    </clipPath>
    <radialGradient id="orbCore" cx="50%" cy="42%" r="58%">
      <stop offset="0%" stop-color="{core_top}"/>
      <stop offset="56%" stop-color="{core_mid}"/>
      <stop offset="92%" stop-color="{core_edge}"/>
      <stop offset="100%" stop-color="#02182c"/>
    </radialGradient>
    <radialGradient id="bottomAqua" cx="50%" cy="98%" r="58%">
      <stop offset="0%" stop-color="{aura_core}" stop-opacity="{aura_op}"/>
      <stop offset="36%" stop-color="{aura_mid}" stop-opacity="0.72"/>
      <stop offset="72%" stop-color="#1088ba" stop-opacity="0.22"/>
      <stop offset="100%" stop-color="#063458" stop-opacity="0"/>
    </radialGradient>
    <radialGradient id="centerGlow" cx="50%" cy="52%" r="36%">
      <stop offset="0%" stop-color="#ffffff" stop-opacity="{flag_sat_glow}"/>
      <stop offset="100%" stop-color="#ffffff" stop-opacity="0"/>
    </radialGradient>
    <linearGradient id="rimGrad" x1="0" y1="0" x2="0" y2="1">
      <stop offset="0%" stop-color="{rim_top}"/>
      <stop offset="48%" stop-color="{rim_mid}"/>
      <stop offset="100%" stop-color="{rim_bot}"/>
    </linearGradient>
    <linearGradient id="topDome" x1="0" y1="0" x2="0" y2="1">
      <stop offset="0%" stop-color="#ffffff" stop-opacity="{dome_op_top}"/>
      <stop offset="68%" stop-color="#e8f9ff" stop-opacity="{dome_op_bot}"/>
      <stop offset="100%" stop-color="#ffffff" stop-opacity="0.04"/>
    </linearGradient>
    <linearGradient id="paneRed" x1="0.1" y1="0" x2="0.9" y2="1">
      <stop offset="0%" stop-color="#ff9852"/>
      <stop offset="48%" stop-color="#f24418"/>
      <stop offset="100%" stop-color="#c41a08"/>
    </linearGradient>
    <linearGradient id="paneGreen" x1="0.1" y1="0" x2="0.9" y2="1">
      <stop offset="0%" stop-color="#b8f448"/>
      <stop offset="48%" stop-color="#5ec214"/>
      <stop offset="100%" stop-color="#288008"/>
    </linearGradient>
    <linearGradient id="paneBlue" x1="0.1" y1="0" x2="0.9" y2="1">
      <stop offset="0%" stop-color="#76e4ff"/>
      <stop offset="48%" stop-color="#1898f4"/>
      <stop offset="100%" stop-color="#084eb4"/>
    </linearGradient>
    <linearGradient id="paneYellow" x1="0.1" y1="0" x2="0.9" y2="1">
      <stop offset="0%" stop-color="#fff46e"/>
      <stop offset="48%" stop-color="#ffc20e"/>
      <stop offset="100%" stop-color="#d47204"/>
    </linearGradient>
  </defs>
  {outer_halo}
  <circle cx="32" cy="32" r="29.0" fill="#031222" fill-opacity="0.58"/>
  <circle cx="32" cy="32" r="28.1" fill="none" stroke="url(#rimGrad)" stroke-width="1.9"/>
  <g clip-path="url(#orbClip)">
    <circle cx="32" cy="32" r="27.4" fill="url(#orbCore)"/>
    <circle cx="32" cy="32" r="27.4" fill="url(#bottomAqua)"/>
    <g transform="translate(0 1.4)" fill="#031426" fill-opacity="0.40">
      <path d="M12.6,17.2 C18.8,14.0 24.8,14.8 30.8,18.2 L27.6,31.2 C22.0,28.2 16.4,27.8 10.6,30.4 Z"/>
      <path d="M33.2,19.4 C39.4,22.4 45.4,23.2 51.6,20.2 L48.4,33.2 C42.4,36.2 36.4,35.6 30.2,32.6 Z"/>
      <path d="M10.2,33.2 C16.0,30.6 21.6,31.0 27.2,34.0 L24.2,47.2 C18.6,44.4 13.0,44.0 7.4,46.6 Z"/>
      <path d="M29.8,35.4 C35.8,38.4 41.8,39.0 47.8,36.2 L44.6,49.4 C38.6,52.2 32.6,51.6 26.6,48.6 Z"/>
    </g>
    <g>
      <path d="M12.6,17.2 C18.8,14.0 24.8,14.8 30.8,18.2 L27.6,31.2 C22.0,28.2 16.4,27.8 10.6,30.4 Z"
            fill="url(#paneRed)" stroke="#ffbe86" stroke-opacity="0.45" stroke-width="0.6"/>
      <path d="M33.2,19.4 C39.4,22.4 45.4,23.2 51.6,20.2 L48.4,33.2 C42.4,36.2 36.4,35.6 30.2,32.6 Z"
            fill="url(#paneGreen)" stroke="#dcff98" stroke-opacity="0.45" stroke-width="0.6"/>
      <path d="M10.2,33.2 C16.0,30.6 21.6,31.0 27.2,34.0 L24.2,47.2 C18.6,44.4 13.0,44.0 7.4,46.6 Z"
            fill="url(#paneBlue)" stroke="#98f0ff" stroke-opacity="0.48" stroke-width="0.6"/>
      <path d="M29.8,35.4 C35.8,38.4 41.8,39.0 47.8,36.2 L44.6,49.4 C38.6,52.2 32.6,51.6 26.6,48.6 Z"
            fill="url(#paneYellow)" stroke="#fff8a8" stroke-opacity="0.48" stroke-width="0.6"/>
    </g>
    <circle cx="31.5" cy="33" r="19" fill="url(#centerGlow)"/>
    <path d="M4.2,29.5 C4.2,13.4 16.8,4.6 32.0,4.6 C47.2,4.6 59.8,13.4 59.8,29.5 C48.4,35.2 15.6,35.2 4.2,29.5 Z"
          fill="url(#topDome)"/>
    <ellipse cx="32" cy="11.4" rx="15.8" ry="5.6" fill="#ffffff" fill-opacity="0.34"/>
    <path d="M12.5,51.5 Q32,62.4 51.5,51.5 Q32,57.4 12.5,51.5 Z" fill="#b4fcff" fill-opacity="0.72"/>
  </g>
  <circle cx="32" cy="32" r="26.8" fill="none" stroke="#ffffff" stroke-opacity="0.46" stroke-width="0.85"/>
  <circle cx="32" cy="32" r="29.0" fill="none" stroke="#041526" stroke-opacity="0.72" stroke-width="0.9"/>
</svg>
'''


def make_taskbar_tray_svgs() -> dict[str, str]:
    """Open-source Windows 7 taskbar right-side notification area SVGs (fallbacks + chevron)."""
    return {
        "tray-chevron-up.svg": """<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 16 16" width="16" height="16">
  <path d="M8 5.2L3.6 10.2H12.4Z" fill="#061424" fill-opacity="0.58" transform="translate(0 0.8)"/>
  <path d="M8 5.4L4.2 9.8H11.8Z" fill="#ffffff" stroke="#d8ecfa" stroke-width="0.4" stroke-linejoin="round"/>
</svg>
""",
        "tray-action-center.svg": """<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 16 16" width="16" height="16">
  <g stroke="#041222" stroke-opacity="0.55" stroke-width="1.2" stroke-linejoin="round" fill="none" transform="translate(0 0.6)">
    <line x1="3.5" y1="2.2" x2="3.5" y2="14"/>
    <path d="M4.5 2.8C6.6 2.1 8.4 3.9 10.6 3.9C11.6 3.9 12.6 3.5 13.4 3.0V9.4C12.5 10.0 11.4 10.3 10.4 10.3C8.2 10.3 6.5 8.6 4.5 9.3Z"/>
  </g>
  <line x1="3.5" y1="2.2" x2="3.5" y2="14" stroke="#ffffff" stroke-width="1.4" stroke-linecap="round"/>
  <path d="M4.6 2.8C6.6 2.1 8.4 3.9 10.6 3.9C11.6 3.9 12.5 3.5 13.3 3.0V9.3C12.4 9.9 11.4 10.2 10.4 10.2C8.2 10.2 6.5 8.5 4.6 9.2Z" fill="#ffffff" stroke="#e4f2fc" stroke-width="0.4" stroke-linejoin="round"/>
</svg>
""",
        "tray-network.svg": """<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 16 16" width="16" height="16">
  <rect x="4.5" y="2.6" width="10" height="8.2" rx="0.6" fill="none" stroke="#ffffff" stroke-width="1.35"/>
  <line x1="9.5" y1="10.8" x2="9.5" y2="13.2" stroke="#ffffff" stroke-width="1.4"/>
  <line x1="6.8" y1="13.4" x2="12.2" y2="13.4" stroke="#ffffff" stroke-width="1.35" stroke-linecap="round"/>
  <rect x="1.5" y="2.8" width="4.4" height="5.0" rx="0.4" fill="#0d2642" stroke="#ffffff" stroke-width="1.15"/>
  <line x1="3.7" y1="7.8" x2="3.7" y2="13.8" stroke="#ffffff" stroke-width="1.3" stroke-linecap="round"/>
</svg>
""",
        "tray-volume.svg": """<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 16 16" width="16" height="16">
  <path d="M2.2 6.0H5.0L8.6 3.0V13.0L5.0 10.0H2.2Z" fill="#ffffff" stroke="#081a2e" stroke-opacity="0.35" stroke-width="0.5" stroke-linejoin="round"/>
  <path d="M10.4 6.1C11.2 6.9 11.2 9.1 10.4 9.9" fill="none" stroke="#ffffff" stroke-width="1.25" stroke-linecap="round"/>
  <path d="M12.2 4.5C13.8 6.1 13.8 9.9 12.2 11.5" fill="none" stroke="#ffffff" stroke-width="1.25" stroke-linecap="round"/>
  <path d="M13.9 3.0C16.0 5.4 16.0 10.6 13.9 13.0" fill="none" stroke="#ffffff" stroke-opacity="0.78" stroke-width="1.15" stroke-linecap="round"/>
</svg>
""",
    }


def make_flip3d_icon_svg() -> str:
    return '''<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 64 64" width="64" height="64">
  <defs>
    <linearGradient id="p1" x1="0" y1="0" x2="0" y2="1">
      <stop offset="0%" stop-color="#ccf0ff" stop-opacity="0.92"/>
      <stop offset="100%" stop-color="#328cd8" stop-opacity="0.88"/>
    </linearGradient>
    <linearGradient id="p2" x1="0" y1="0" x2="0" y2="1">
      <stop offset="0%" stop-color="#e4f8ff" stop-opacity="0.95"/>
      <stop offset="100%" stop-color="#52b0f2" stop-opacity="0.92"/>
    </linearGradient>
    <linearGradient id="p3" x1="0" y1="0" x2="0" y2="1">
      <stop offset="0%" stop-color="#ffffff" stop-opacity="0.98"/>
      <stop offset="100%" stop-color="#86d0ff" stop-opacity="0.95"/>
    </linearGradient>
  </defs>
  <polygon points="8,14 34,8 34,44 8,50" fill="url(#p1)" stroke="#174a7c" stroke-width="1.0" stroke-linejoin="miter"/>
  <polygon points="9.5,15.5 32.5,10 32.5,16.5 9.5,22" fill="#ffffff" fill-opacity="0.68"/>
  <polygon points="18,18 46,12 46,48 18,54" fill="url(#p2)" stroke="#174a7c" stroke-width="1.0" stroke-linejoin="miter"/>
  <polygon points="19.5,19.5 44.5,14 44.5,20.5 19.5,26" fill="#ffffff" fill-opacity="0.74"/>
  <polygon points="28,22 57,16 57,52 28,58" fill="url(#p3)" stroke="#124272" stroke-width="1.1" stroke-linejoin="miter"/>
  <polygon points="29.5,23.5 55.5,18 55.5,24.5 29.5,30" fill="#1e80da" fill-opacity="0.86"/>
  <polygon points="30.5,31.5 54.5,26.5 54.5,50.5 30.5,55.5" fill="#ffffff" fill-opacity="0.92"/>
</svg>
'''


# ---------------------------------------------------------------------------
# 2. CORE DEVICE, STATUS & SYMBOLIC SVG GENERATORS
# ---------------------------------------------------------------------------

def make_optical_svg() -> str:
    return '''<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 64 64" width="64" height="64">
  <defs>
    <linearGradient id="disc" x1="0" y1="0" x2="1" y2="1">
      <stop offset="0%" stop-color="#f2faff"/>
      <stop offset="30%" stop-color="#b0dcf8"/>
      <stop offset="55%" stop-color="#e8d2ff"/>
      <stop offset="78%" stop-color="#b4f2dc"/>
      <stop offset="100%" stop-color="#d2e4f4"/>
    </linearGradient>
  </defs>
  <circle cx="32" cy="32" r="25" fill="url(#disc)" stroke="#728fa8" stroke-width="0.9"/>
  <circle cx="32" cy="32" r="9.2" fill="#d8e6f4" fill-opacity="0.72" stroke="#8298b0" stroke-width="0.75"/>
  <circle cx="32" cy="32" r="4.8" fill="#ffffff" stroke="#728fa8" stroke-width="0.9"/>
  <polygon points="10,20 27,28 16,46 8,32" fill="#ffffff" fill-opacity="0.46"/>
</svg>
'''


def make_usb_svg() -> str:
    return '''<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 64 64" width="64" height="64">
  <defs>
    <linearGradient id="usbBody" x1="0" y1="0" x2="0" y2="1">
      <stop offset="0%" stop-color="#6cc4f8"/>
      <stop offset="48%" stop-color="#1e78d2"/>
      <stop offset="100%" stop-color="#124a88"/>
    </linearGradient>
  </defs>
  <rect x="23" y="8" width="18" height="14" rx="1" fill="#e2eaf2" stroke="#627282" stroke-width="0.85"/>
  <rect x="26" y="12" width="4" height="4" fill="#5e6e7e"/>
  <rect x="34" y="12" width="4" height="4" fill="#5e6e7e"/>
  <rect x="18" y="21" width="28" height="34" rx="3" fill="url(#usbBody)" stroke="#0e3a6a" stroke-width="0.9"/>
  <polygon points="19,22 39,22 28,54 19,54" fill="#ffffff" fill-opacity="0.22"/>
  <circle cx="32" cy="46" r="2.2" fill="#72f2ff"/>
</svg>
'''


def make_printer_svg() -> str:
    return '''<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 64 64" width="64" height="64">
  <defs>
    <linearGradient id="prBody" x1="0" y1="0" x2="0" y2="1">
      <stop offset="0%" stop-color="#eef4fa"/>
      <stop offset="50%" stop-color="#b6c4d2"/>
      <stop offset="100%" stop-color="#768696"/>
    </linearGradient>
  </defs>
  <rect x="17" y="9" width="30" height="17" rx="0.8" fill="#ffffff" stroke="#7e96ae" stroke-width="0.85"/>
  <rect x="7" y="23" width="50" height="23" rx="2.5" fill="url(#prBody)" stroke="#4c5c6c" stroke-width="0.9"/>
  <rect x="15" y="39" width="34" height="16" rx="0.8" fill="#ffffff" stroke="#748ea8" stroke-width="0.85"/>
  <line x1="20" y1="44" x2="42" y2="44" stroke="#82acd6" stroke-width="1.6"/>
  <line x1="20" y1="49" x2="36" y2="49" stroke="#a2c0dc" stroke-width="1.6"/>
  <circle cx="50" cy="30" r="2.0" fill="#46f568"/>
</svg>
'''


def make_system_hdd_svg() -> str:
    """Windows 7 OS System Drive (C:) — brushed-aluminum HDD topped with a 4-pane Aero glass emblem."""
    return '''<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 64 64" width="64" height="64">
  <defs>
    <linearGradient id="shTop" x1="0" y1="0" x2="1" y2="1">
      <stop offset="0%" stop-color="#ffffff"/><stop offset="52%" stop-color="#d2dce6"/><stop offset="100%" stop-color="#8fa0b2"/>
    </linearGradient>
    <linearGradient id="shFront" x1="0" y1="0" x2="0" y2="1">
      <stop offset="0%" stop-color="#96a6b8"/><stop offset="50%" stop-color="#5d6e7e"/><stop offset="100%" stop-color="#3a4754"/>
    </linearGradient>
  </defs>
  <ellipse cx="32" cy="56" rx="24" ry="3.2" fill="#041426" fill-opacity="0.24"/>
  <polygon points="13,22 51,22 58.5,41 5.5,41" fill="url(#shTop)" stroke="#5c6c7e" stroke-width="0.85" stroke-linejoin="round"/>
  <line x1="14" y1="22.8" x2="50" y2="22.8" stroke="#ffffff" stroke-opacity="0.9" stroke-width="0.8"/>
  <rect x="5.5" y="41" width="53" height="11.5" rx="1.4" fill="url(#shFront)" stroke="#34404e" stroke-width="0.85"/>
  <rect x="10.5" y="44.8" width="29" height="4.0" rx="0.8" fill="#16202a"/>
  <rect x="11.2" y="45.4" width="19" height="2.8" rx="0.5" fill="#22a8fa"/>
  <circle cx="51.5" cy="46.8" r="2.0" fill="#46f86c" stroke="#ffffff" stroke-width="0.5"/>
  <!-- Luminous 4-pane OS badge hovering over system drive -->
  <g transform="translate(0 -1.5)">
    <ellipse cx="32" cy="24.5" rx="11.5" ry="2.2" fill="#06182c" fill-opacity="0.22"/>
    <path d="M21.5,11.2 C25.0,9.4 28.4,9.8 31.2,11.6 L29.8,18.2 C26.8,16.6 23.6,16.4 20.4,17.8 Z" fill="#f04618" stroke="#a61e08" stroke-width="0.5"/>
    <path d="M33.0,12.2 C36.4,13.8 39.8,14.2 43.2,12.4 L41.8,19.0 C38.4,20.8 35.0,20.4 31.6,18.8 Z" fill="#68c818" stroke="#307e08" stroke-width="0.5"/>
    <path d="M20.0,19.4 C23.2,18.0 26.4,18.2 29.4,19.8 L28.0,26.2 C25.0,24.8 21.8,24.6 18.6,26.0 Z" fill="#1c9cf6" stroke="#0c54a8" stroke-width="0.5"/>
    <path d="M31.2,20.4 C34.6,22.0 38.0,22.4 41.4,20.6 L40.0,27.0 C36.6,28.8 33.2,28.4 29.8,26.8 Z" fill="#ffc412" stroke="#b86c06" stroke-width="0.5"/>
  </g>
</svg>
'''


def make_status_orb_svg(color_top: str, color_bot: str, glyph: str) -> str:
    return f'''<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 64 64" width="64" height="64">
  <defs>
    <radialGradient id="sOrb" cx="46%" cy="32%" r="60%">
      <stop offset="0%" stop-color="{color_top}"/>
      <stop offset="100%" stop-color="{color_bot}"/>
    </radialGradient>
  </defs>
  <ellipse cx="32" cy="57" rx="18" ry="2.4" fill="#041426" fill-opacity="0.24"/>
  <circle cx="32" cy="31" r="24" fill="url(#sOrb)" stroke="#ffffff" stroke-width="1.3"/>
  <ellipse cx="32" cy="18.5" rx="16.5" ry="9" fill="#ffffff" fill-opacity="0.44"/>
  <text x="32" y="40" text-anchor="middle" fill="#ffffff" font-family="sans-serif" font-size="27" font-weight="bold">{glyph}</text>
</svg>
'''


def make_symbolic_caption_svgs() -> dict[str, str]:
    return {
        "window-minimize-symbolic.svg": '''<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 16 16" width="16" height="16">
  <rect x="3" y="10.5" width="10" height="2" fill="#ffffff"/>
</svg>''',
        "window-maximize-symbolic.svg": '''<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 16 16" width="16" height="16">
  <path d="M3,3 L13,3 L13,13 L3,13 Z M4.6,5.6 L4.6,11.4 L11.4,11.4 L11.4,5.6 Z" fill="#ffffff" fill-rule="evenodd"/>
</svg>''',
        "window-restore-symbolic.svg": '''<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 16 16" width="16" height="16">
  <path d="M5,2.5 L13.5,2.5 L13.5,10.5 L11.5,10.5 L11.5,4.5 L5,4.5 Z" fill="#ffffff"/>
  <path d="M2.5,5.5 L10.5,5.5 L10.5,13.5 L2.5,13.5 Z M4,7.5 L4,12 L9,12 L9,7.5 Z" fill="#ffffff" fill-rule="evenodd"/>
</svg>''',
        "window-close-symbolic.svg": '''<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 16 16" width="16" height="16">
  <path d="M3.5,3.5 L12.5,12.5 M12.5,3.5 L3.5,12.5" stroke="#ffffff" stroke-width="2.1" stroke-linecap="square"/>
</svg>''',
    }


# ---------------------------------------------------------------------------
# 3. PLACES: FAVORITES STAR & 5 EXPLORER LIBRARY ICONS (6 NEW ICONS)
# ---------------------------------------------------------------------------

def make_favorites_star_svg() -> str:
    """Glossy 3D beveled Win7 golden Favorites star (`user-bookmarks`)."""
    return '''<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 64 64" width="64" height="64">
  <defs>
    <linearGradient id="starGold" x1="0" y1="0" x2="0.4" y2="1">
      <stop offset="0%" stop-color="#fff8b0"/>
      <stop offset="38%" stop-color="#ffd438"/>
      <stop offset="76%" stop-color="#f0a210"/>
      <stop offset="100%" stop-color="#c67204"/>
    </linearGradient>
    <linearGradient id="starSpec" x1="0" y1="0" x2="0" y2="1">
      <stop offset="0%" stop-color="#ffffff" stop-opacity="0.82"/>
      <stop offset="100%" stop-color="#ffffff" stop-opacity="0.0"/>
    </linearGradient>
  </defs>
  <ellipse cx="32" cy="57.2" rx="18" ry="2.5" fill="#061424" fill-opacity="0.22"/>
  <polygon points="32,6 39.6,22.2 57.4,24.4 44.2,36.6 47.6,54.2 32,45.4 16.4,54.2 19.8,36.6 6.6,24.4 24.4,22.2"
           fill="url(#starGold)" stroke="#9e5a04" stroke-width="1.2" stroke-linejoin="round"/>
  <!-- Upper crystal highlight facet -->
  <polygon points="32,8.5 38.4,22.6 53.6,24.5 32,33.0 10.4,24.5 25.6,22.6" fill="url(#starSpec)"/>
  <polygon points="32,7.8 39.0,22.6 55.2,24.6 43.0,36.0 46.0,52.2 32,44.2 18.0,52.2 21.0,36.0 8.8,24.6 25.0,22.6"
           fill="none" stroke="#fff9c4" stroke-opacity="0.65" stroke-width="0.75" stroke-linejoin="round"/>
</svg>
'''


def _make_library_base_svg(emblem_svg: str, tag_color: str = "#2288e0") -> str:
    """Shared Windows 7 Explorer Library translucent glass folder-stack frame."""
    return f'''<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 64 64" width="64" height="64">
  <defs>
    <linearGradient id="libBack" x1="0" y1="0" x2="1" y2="1">
      <stop offset="0%" stop-color="#fff4be"/><stop offset="55%" stop-color="#f2c444"/><stop offset="100%" stop-color="#c68616"/>
    </linearGradient>
    <linearGradient id="libGlass" x1="0" y1="0" x2="0" y2="1">
      <stop offset="0%" stop-color="#eefaff" stop-opacity="0.92"/>
      <stop offset="48%" stop-color="#9ad8fc" stop-opacity="0.80"/>
      <stop offset="100%" stop-color="{tag_color}" stop-opacity="0.90"/>
    </linearGradient>
    <linearGradient id="libSheet" x1="0" y1="0" x2="0" y2="1">
      <stop offset="0%" stop-color="#ffffff"/><stop offset="100%" stop-color="#e2eef8"/>
    </linearGradient>
  </defs>
  <ellipse cx="32" cy="57.8" rx="22" ry="2.6" fill="#061424" fill-opacity="0.24"/>
  <!-- Rear stacked golden folder leaves -->
  <path d="M12,9 L24,9 L28,13.5 L51,13.5 C52.4,13.5 53.5,14.6 53.5,16 L53.5,48.5 L12,48.5 Z"
        fill="url(#libBack)" stroke="#9e6a10" stroke-width="0.9" stroke-linejoin="round"/>
  <rect x="15" y="15.5" width="35" height="30" rx="1.2" fill="url(#libSheet)" stroke="#8ca6c0" stroke-width="0.8"/>
  {emblem_svg}
  <!-- Front translucent Aero glass library sleeve -->
  <path d="M7,27.5 L20,27.5 L24,32.5 L40,32.5 L44,27.5 L57,27.5 L54.5,54.2 C54.3,55.5 53.3,56.5 52,56.5 L12,56.5 C10.7,56.5 9.7,55.5 9.5,54.2 Z"
        fill="url(#libGlass)" stroke="#14508c" stroke-width="0.95" stroke-linejoin="round"/>
  <polygon points="8.5,28.5 19.6,28.5 23.6,33.5 34,33.5 22,55.5 11.2,55.5" fill="#ffffff" fill-opacity="0.28"/>
  <line x1="8.2" y1="28.5" x2="19.5" y2="28.5" stroke="#ffffff" stroke-opacity="0.9" stroke-width="0.9"/>
  <line x1="44.5" y1="28.5" x2="55.8" y2="28.5" stroke="#ffffff" stroke-opacity="0.9" stroke-width="0.9"/>
</svg>
'''


def make_libraries_svg() -> str:
    """Win7 Libraries root icon (`aero7-libraries`) — multi-layered golden/blue folders in glass rack."""
    emblem = '''
  <rect x="19" y="12.5" width="30" height="24" rx="1" fill="#f7fbff" stroke="#7c98b6" stroke-width="0.75"/>
  <line x1="23" y1="18" x2="44" y2="18" stroke="#2c80d4" stroke-width="1.6" stroke-linecap="round"/>
  <line x1="23" y1="22.5" x2="41" y2="22.5" stroke="#8ab0d4" stroke-width="1.3" stroke-linecap="round"/>
  <rect x="35" y="19" width="13" height="10" rx="1" fill="#68c6ff" stroke="#ffffff" stroke-width="0.9"/>
  <polygon points="36,28 40.5,23.5 44,26.2 47,24 47,28" fill="#2c9252"/>'''
    return _make_library_base_svg(emblem, "#1a72cc")


def make_lib_documents_svg() -> str:
    """Win7 Documents Library (`aero7-lib-documents`)."""
    emblem = '''
  <polygon points="18,10.5 41,10.5 48,17.5 48,44 18,44" fill="#ffffff" stroke="#6c8aa8" stroke-width="0.9"/>
  <polygon points="41,10.5 41,17.5 48,17.5" fill="#cde0f2" stroke="#6c8aa8" stroke-width="0.7"/>
  <line x1="22.5" y1="19" x2="38" y2="19" stroke="#1e78d4" stroke-width="1.8" stroke-linecap="round"/>
  <line x1="22.5" y1="23.5" x2="43.5" y2="23.5" stroke="#7ca2c8" stroke-width="1.4" stroke-linecap="round"/>
  <line x1="22.5" y1="27.5" x2="41" y2="27.5" stroke="#7ca2c8" stroke-width="1.4" stroke-linecap="round"/>'''
    return _make_library_base_svg(emblem, "#1e78d2")


def make_lib_pictures_svg() -> str:
    """Win7 Pictures Library (`aero7-lib-pictures`)."""
    emblem = '''
  <rect x="17" y="12" width="32" height="24" rx="1.2" fill="#ffffff" stroke="#5d7f9e" stroke-width="0.95"/>
  <rect x="19.5" y="14.5" width="27" height="19" fill="#6cc8ff"/>
  <circle cx="40" cy="19.2" r="2.8" fill="#ffe658"/>
  <polygon points="19.5,33.5 28.5,23 35.5,29.2 40.5,25.2 46.5,33.5" fill="#2a9452"/>
  <polygon points="19.5,33.5 25.5,26.8 31.8,33.5" fill="#1c703c"/>'''
    return _make_library_base_svg(emblem, "#2488c8")


def make_lib_music_svg() -> str:
    """Win7 Music Library (`aero7-lib-music`)."""
    emblem = '''
  <path d="M30,36 L30,13.5 L45,10.5 L45,32.5" fill="none" stroke="#1464bc" stroke-width="3.2" stroke-linecap="round" stroke-linejoin="round"/>
  <path d="M30,13.5 L45,10.5 L45,15.5 L30,18.5 Z" fill="#2ca0f6" stroke="#10529e" stroke-width="0.7"/>
  <ellipse cx="26.5" cy="36.5" rx="4.6" ry="3.2" transform="rotate(-18 26.5 36.5)" fill="#2494ee" stroke="#0e4a8c" stroke-width="0.8"/>
  <ellipse cx="41.5" cy="33.5" rx="4.6" ry="3.2" transform="rotate(-18 41.5 33.5)" fill="#2494ee" stroke="#0e4a8c" stroke-width="0.8"/>'''
    return _make_library_base_svg(emblem, "#2080d8")


def make_lib_videos_svg() -> str:
    """Win7 Videos Library (`aero7-lib-videos`)."""
    emblem = '''
  <rect x="17.5" y="11" width="29" height="28" rx="1.4" fill="#182738" stroke="#0c1724" stroke-width="0.9"/>
  <rect x="22" y="14" width="20" height="11" fill="#46aeff"/>
  <rect x="22" y="27" width="20" height="9" fill="#f09c44"/>
  <polygon points="29.5,16.5 36.5,19.5 29.5,22.5" fill="#ffffff" fill-opacity="0.92"/>
  <g fill="#dceeff">
    <rect x="19" y="13.5" width="1.8" height="2.4"/><rect x="19" y="18.2" width="1.8" height="2.4"/><rect x="19" y="23.0" width="1.8" height="2.4"/>
    <rect x="43.2" y="13.5" width="1.8" height="2.4"/><rect x="43.2" y="18.2" width="1.8" height="2.4"/><rect x="43.2" y="23.0" width="1.8" height="2.4"/>
  </g>'''
    return _make_library_base_svg(emblem, "#2872b8")


# ---------------------------------------------------------------------------
# 4. DEDICATED ACCESSORY & MEDIA APP ICONS (UPGRADED + NEW)
# ---------------------------------------------------------------------------

def make_photoviewer_app_svg() -> str:
    """Aero7 Photo Viewer (`aero7-photoviewer`) — glossy framed landscape photo tilted in glass bevel."""
    return '''<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 64 64" width="64" height="64">
  <defs>
    <linearGradient id="pvSky" x1="0" y1="0" x2="0" y2="1">
      <stop offset="0%" stop-color="#36a4f8"/><stop offset="68%" stop-color="#9ee0ff"/><stop offset="100%" stop-color="#e6f8ff"/>
    </linearGradient>
    <linearGradient id="pvFrame" x1="0" y1="0" x2="1" y2="1">
      <stop offset="0%" stop-color="#ffffff"/><stop offset="100%" stop-color="#dce8f4"/>
    </linearGradient>
  </defs>
  <ellipse cx="32" cy="57.5" rx="22" ry="2.6" fill="#061424" fill-opacity="0.24"/>
  <!-- Rear tilted photo card -->
  <g transform="rotate(-7 32 32)">
    <rect x="8" y="12" width="46" height="36" rx="2" fill="#e6f0fa" stroke="#7c98b4" stroke-width="0.9"/>
  </g>
  <!-- Front glossy framed photograph -->
  <g transform="rotate(3 32 32)">
    <rect x="8" y="13" width="48" height="38" rx="2.2" fill="url(#pvFrame)" stroke="#5b7896" stroke-width="1.0"/>
    <rect x="11.5" y="16.5" width="41" height="29" fill="url(#pvSky)" stroke="#88a8c6" stroke-width="0.6"/>
    <circle cx="43.5" cy="23.5" r="4.2" fill="#ffe864"/>
    <polygon points="11.5,45.5 24.5,28.5 34.5,38.0 41.5,31.5 52.5,45.5" fill="#2c9252"/>
    <polygon points="11.5,45.5 21.5,33.5 31.0,45.5" fill="#1d6f3c"/>
    <polygon points="11.5,16.5 36,16.5 22,45.5 11.5,45.5" fill="#ffffff" fill-opacity="0.22"/>
  </g>
</svg>
'''


def make_snipping_app_svg() -> str:
    """Aero7 Snipping Tool (`accessories-screenshot`) — brushed silver scissors + crimson dashed selection."""
    return '''<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 64 64" width="64" height="64">
  <defs>
    <linearGradient id="snBlade" x1="0" y1="0" x2="1" y2="1">
      <stop offset="0%" stop-color="#ffffff"/><stop offset="50%" stop-color="#bccad8"/><stop offset="100%" stop-color="#6d7e90"/>
    </linearGradient>
    <linearGradient id="snRing" x1="0" y1="0" x2="0" y2="1">
      <stop offset="0%" stop-color="#58b8ff"/><stop offset="100%" stop-color="#1458a8"/>
    </linearGradient>
  </defs>
  <ellipse cx="32" cy="57" rx="20" ry="2.4" fill="#061424" fill-opacity="0.22"/>
  <!-- Frosted white capture oval with crimson dashed selection border -->
  <ellipse cx="34" cy="30" rx="21" ry="18" fill="#ffffff" fill-opacity="0.88" stroke="#dc2626" stroke-width="2.2" stroke-dasharray="4.2 2.8"/>
  <ellipse cx="34" cy="24" rx="16" ry="8" fill="#e0f2ff" fill-opacity="0.52"/>
  <!-- Brushed steel scissor blades -->
  <path d="M18,46 L48,14 L51,17 L24,47 Z" fill="url(#snBlade)" stroke="#445466" stroke-width="0.9" stroke-linejoin="round"/>
  <path d="M18,22 L49,47 L46,50 L21,29 Z" fill="url(#snBlade)" stroke="#445466" stroke-width="0.9" stroke-linejoin="round"/>
  <circle cx="31.5" cy="34.5" r="2.2" fill="#e6f0f8" stroke="#445466" stroke-width="0.8"/>
  <!-- Glossy sapphire scissor finger loops -->
  <circle cx="15.5" cy="48.5" r="6.8" fill="none" stroke="url(#snRing)" stroke-width="3.6"/>
  <circle cx="15.5" cy="21.5" r="6.8" fill="none" stroke="url(#snRing)" stroke-width="3.6"/>
</svg>
'''


def make_gadgets_app_svg() -> str:
    """Aero7 Desktop Gadgets (`aero7-gadgets`) — floating analog clock, calendar tile & sticky note."""
    return '''<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 64 64" width="64" height="64">
  <defs>
    <linearGradient id="gNote" x1="0" y1="0" x2="0" y2="1">
      <stop offset="0%" stop-color="#fff8a8"/><stop offset="100%" stop-color="#f2d650"/>
    </linearGradient>
    <linearGradient id="gRim" x1="0" y1="0" x2="0" y2="1">
      <stop offset="0%" stop-color="#eef6ff"/><stop offset="50%" stop-color="#86a6c4"/><stop offset="100%" stop-color="#3a5470"/>
    </linearGradient>
  </defs>
  <ellipse cx="32" cy="57.5" rx="22" ry="2.5" fill="#061424" fill-opacity="0.22"/>
  <!-- Translucent sticky note -->
  <rect x="8" y="25" width="24" height="25" rx="2" fill="url(#gNote)" stroke="#b69828" stroke-width="0.9"/>
  <rect x="8" y="25" width="24" height="5.5" rx="1.5" fill="#ebd048"/>
  <line x1="12" y1="36" x2="27" y2="36" stroke="#8c7820" stroke-width="1.3" stroke-linecap="round"/>
  <line x1="12" y1="41" x2="24" y2="41" stroke="#8c7820" stroke-width="1.3" stroke-linecap="round"/>
  <!-- Crimson calendar gadget -->
  <rect x="33" y="29" width="23" height="24" rx="2.2" fill="#ffffff" stroke="#7c8ea0" stroke-width="0.9"/>
  <rect x="33" y="29" width="23" height="7" rx="2" fill="#d43028"/>
  <text x="44.5" y="48" text-anchor="middle" fill="#203044" font-family="sans-serif" font-size="13" font-weight="bold">7</text>
  <!-- Brushed-chrome analog clock gadget -->
  <circle cx="33" cy="21" r="14.5" fill="url(#gRim)" stroke="#243a52" stroke-width="1.0"/>
  <circle cx="33" cy="21" r="11.5" fill="#ffffff" stroke="#8aa4be" stroke-width="0.6"/>
  <line x1="33" y1="21" x2="33" y2="13.5" stroke="#18283c" stroke-width="1.8" stroke-linecap="round"/>
  <line x1="33" y1="21" x2="39.5" y2="23.5" stroke="#18283c" stroke-width="1.5" stroke-linecap="round"/>
  <circle cx="33" cy="21" r="1.4" fill="#d42c24"/>
</svg>
'''


def make_run_app_svg() -> str:
    """Aero7 Run Dialog (`system-run`) — mini Aero glass window with luminous sapphire launch arrow."""
    return '''<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 64 64" width="64" height="64">
  <defs>
    <linearGradient id="rnBar" x1="0" y1="0" x2="0" y2="1">
      <stop offset="0%" stop-color="#e4f6ff"/><stop offset="48%" stop-color="#76bef2"/><stop offset="100%" stop-color="#3688d6"/>
    </linearGradient>
    <linearGradient id="rnArr" x1="0" y1="0" x2="1" y2="1">
      <stop offset="0%" stop-color="#7ef2ff"/><stop offset="50%" stop-color="#1e88e8"/><stop offset="100%" stop-color="#0a4496"/>
    </linearGradient>
  </defs>
  <ellipse cx="32" cy="56.5" rx="22" ry="2.5" fill="#061424" fill-opacity="0.22"/>
  <rect x="6" y="10" width="46" height="36" rx="3" fill="url(#rnBar)" stroke="#184a7a" stroke-width="1.0"/>
  <rect x="9.5" y="18.5" width="39" height="24" rx="1" fill="#ffffff" stroke="#5d8ab8" stroke-width="0.8"/>
  <rect x="13" y="25" width="32" height="7" rx="1" fill="#f2f7fc" stroke="#7c9ec2" stroke-width="0.9"/>
  <line x1="16" y1="28.5" x2="29" y2="28.5" stroke="#2268b8" stroke-width="1.5" stroke-linecap="round"/>
  <!-- Glowing sapphire forward execution arrow -->
  <path d="M31,39 H45 V33.5 L58,43.5 L45,53.5 V48 H31 Z" fill="url(#rnArr)" stroke="#0c3c7a" stroke-width="1.0" stroke-linejoin="round"/>
  <path d="M32.5,40.2 H46.2 V36.2 L55.4,43.5 H32.5 Z" fill="#ffffff" fill-opacity="0.32"/>
</svg>
'''


def make_multimedia_player_svg() -> str:
    """Win7 Media Player style glossy crystal play orb (`multimedia-player`)."""
    return '''<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 64 64" width="64" height="64">
  <defs>
    <radialGradient id="mpOrb" cx="42%" cy="30%" r="64%">
      <stop offset="0%" stop-color="#ffd878"/>
      <stop offset="42%" stop-color="#f27a18"/>
      <stop offset="86%" stop-color="#b83c06"/>
      <stop offset="100%" stop-color="#6e1e04"/>
    </radialGradient>
    <linearGradient id="mpRing" x1="0" y1="0" x2="0" y2="1">
      <stop offset="0%" stop-color="#a6ecff"/><stop offset="50%" stop-color="#1a86e6"/><stop offset="100%" stop-color="#083c8a"/>
    </linearGradient>
  </defs>
  <ellipse cx="32" cy="57.2" rx="20" ry="2.6" fill="#061424" fill-opacity="0.24"/>
  <circle cx="32" cy="31" r="24" fill="url(#mpRing)" stroke="#0e4082" stroke-width="1.1"/>
  <circle cx="32" cy="31" r="18.2" fill="url(#mpOrb)" stroke="#ffffff" stroke-opacity="0.72" stroke-width="1.1"/>
  <ellipse cx="32" cy="21" rx="13" ry="6.8" fill="#ffffff" fill-opacity="0.44"/>
  <polygon points="26.5,21.5 43.5,31 26.5,40.5" fill="#ffffff" stroke="#8a2804" stroke-opacity="0.45" stroke-width="0.9" stroke-linejoin="round"/>
</svg>
'''


def make_paint_app_svg() -> str:
    """Win7 Paint (`applications-graphics`) — artist palette with vivid dollops & angled Aero brush."""
    return '''<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 64 64" width="64" height="64">
  <defs>
    <linearGradient id="ptPal" x1="0" y1="0" x2="1" y2="1">
      <stop offset="0%" stop-color="#fffdf4"/><stop offset="55%" stop-color="#dce8f6"/><stop offset="100%" stop-color="#9cb8d4"/>
    </linearGradient>
    <linearGradient id="ptHandle" x1="0" y1="0" x2="1" y2="1">
      <stop offset="0%" stop-color="#76d4ff"/><stop offset="100%" stop-color="#1458b0"/>
    </linearGradient>
  </defs>
  <ellipse cx="32" cy="57" rx="22" ry="2.6" fill="#061424" fill-opacity="0.22"/>
  <!-- Sculpted glass-porcelain artist palette -->
  <path d="M31,11 C16,11 7,21 7,33 C7,44 16,52 29,52 C35,52 38,49 38,45.5 C38,42.5 36.2,40.5 39,38.5 C42,36.5 55,39 55,28 C55,17 44,11 31,11 Z"
        fill="url(#ptPal)" stroke="#5c7896" stroke-width="1.1"/>
  <circle cx="20" cy="24" r="4.2" fill="#e63428" stroke="#ffffff" stroke-width="0.7"/>
  <circle cx="31" cy="19" r="4.2" fill="#f6c418" stroke="#ffffff" stroke-width="0.7"/>
  <circle cx="42" cy="22" r="4.2" fill="#28a846" stroke="#ffffff" stroke-width="0.7"/>
  <circle cx="17" cy="36" r="4.2" fill="#1e80e6" stroke="#ffffff" stroke-width="0.7"/>
  <circle cx="27" cy="43" r="3.4" fill="#eef4fa" stroke="#7c96b2" stroke-width="0.9"/>
  <!-- Angled cobalt paintbrush -->
  <path d="M54,10 L58,14 L38,37 L33,32 Z" fill="url(#ptHandle)" stroke="#0d3d78" stroke-width="0.9" stroke-linejoin="round"/>
  <path d="M33,32 L38,37 L32,42 C29.5,43.5 27,42 27.5,39.5 Z" fill="#f0821c" stroke="#8a3e08" stroke-width="0.8"/>
</svg>
'''


# ---------------------------------------------------------------------------
# 5. CONTROL PANEL 21 CATEGORY & APPLET ICONS + UAC SHIELD (ALL NEW!)
# ---------------------------------------------------------------------------

def make_uac_shield_svg() -> str:
    """Iconic 4-quadrant blue/gold glossy Aero UAC elevation shield (`aero7-uac-shield`)."""
    return '''<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 64 64" width="64" height="64">
  <defs>
    <clipPath id="uacClip">
      <path d="M32,6 L53,13.5 V31 C53,44.8 43.8,53.6 32,58 C20.2,53.6 11,44.8 11,31 V13.5 Z"/>
    </clipPath>
    <linearGradient id="uacBlue" x1="0" y1="0" x2="0" y2="1">
      <stop offset="0%" stop-color="#60c8ff"/><stop offset="52%" stop-color="#1a78d8"/><stop offset="100%" stop-color="#0c4696"/>
    </linearGradient>
    <linearGradient id="uacGold" x1="0" y1="0" x2="0" y2="1">
      <stop offset="0%" stop-color="#fff48c"/><stop offset="52%" stop-color="#f8be18"/><stop offset="100%" stop-color="#c47a04"/>
    </linearGradient>
    <linearGradient id="uacRim" x1="0" y1="0" x2="0" y2="1">
      <stop offset="0%" stop-color="#ffffff"/><stop offset="50%" stop-color="#9cb4cc"/><stop offset="100%" stop-color="#526a82"/>
    </linearGradient>
  </defs>
  <ellipse cx="32" cy="59" rx="16" ry="2.2" fill="#061424" fill-opacity="0.24"/>
  <g clip-path="url(#uacClip)">
    <rect x="10" y="5" width="22" height="27" fill="url(#uacBlue)"/>
    <rect x="32" y="5" width="22" height="27" fill="url(#uacGold)"/>
    <rect x="10" y="32" width="22" height="27" fill="url(#uacGold)"/>
    <rect x="32" y="32" width="22" height="27" fill="url(#uacBlue)"/>
    <line x1="32" y1="6" x2="32" y2="58" stroke="#ffffff" stroke-opacity="0.7" stroke-width="1.2"/>
    <line x1="11" y1="32" x2="53" y2="32" stroke="#ffffff" stroke-opacity="0.7" stroke-width="1.2"/>
    <path d="M11,13.5 L32,6 L53,13.5 V29 Q32,34 11,29 Z" fill="#ffffff" fill-opacity="0.26"/>
  </g>
  <path d="M32,6 L53,13.5 V31 C53,44.8 43.8,53.6 32,58 C20.2,53.6 11,44.8 11,31 V13.5 Z"
        fill="none" stroke="url(#uacRim)" stroke-width="2.4" stroke-linejoin="round"/>
  <path d="M32,6 L53,13.5 V31 C53,44.8 43.8,53.6 32,58 C20.2,53.6 11,44.8 11,31 V13.5 Z"
        fill="none" stroke="#243c56" stroke-opacity="0.7" stroke-width="0.9" stroke-linejoin="round"/>
</svg>
'''


def make_cp_security_svg() -> str:
    """Control Panel: System and Security (`aero7-cp-security`) — emerald check shield over brushed gear."""
    return '''<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 64 64" width="64" height="64">
  <defs>
    <linearGradient id="secGrn" x1="0" y1="0" x2="0" y2="1">
      <stop offset="0%" stop-color="#8cf48c"/><stop offset="48%" stop-color="#28a840"/><stop offset="100%" stop-color="#106a24"/>
    </linearGradient>
    <linearGradient id="secGear" x1="0" y1="0" x2="1" y2="1">
      <stop offset="0%" stop-color="#eef5fc"/><stop offset="100%" stop-color="#7c90a4"/>
    </linearGradient>
  </defs>
  <ellipse cx="32" cy="58" rx="19" ry="2.4" fill="#061424" fill-opacity="0.24"/>
  <!-- Brushed steel gear behind shield -->
  <circle cx="22" cy="24" r="13" fill="url(#secGear)" stroke="#4c6074" stroke-width="1.2" stroke-dasharray="5 2.5"/>
  <circle cx="22" cy="24" r="9.5" fill="url(#secGear)" stroke="#5c7084" stroke-width="0.9"/>
  <circle cx="22" cy="24" r="4.2" fill="#ffffff" stroke="#5c7084" stroke-width="0.9"/>
  <!-- Emerald glossy security shield -->
  <path d="M36,12 L55,18.5 V33.5 C55,45.5 46.8,53.2 36,57 C25.2,53.2 17,45.5 17,33.5 V18.5 Z"
        fill="url(#secGrn)" stroke="#0c4e1a" stroke-width="1.2" stroke-linejoin="round"/>
  <path d="M18.5,19.6 L36,13.8 L53.5,19.6 V31 Q36,35 18.5,31 Z" fill="#ffffff" fill-opacity="0.28"/>
  <polyline points="27,34.5 33.5,41 46,27.5" fill="none" stroke="#ffffff" stroke-width="3.6" stroke-linecap="round" stroke-linejoin="round"/>
</svg>
'''


def make_cp_network_svg() -> str:
    """Control Panel: Network and Internet (`aero7-cp-network`) — sapphire Earth globe + dual terminals."""
    return '''<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 64 64" width="64" height="64">
  <defs>
    <radialGradient id="netG" cx="38%" cy="30%" r="64%">
      <stop offset="0%" stop-color="#b8f6ff"/><stop offset="46%" stop-color="#1888ea"/><stop offset="100%" stop-color="#073476"/>
    </radialGradient>
  </defs>
  <ellipse cx="32" cy="57.5" rx="22" ry="2.6" fill="#061424" fill-opacity="0.24"/>
  <circle cx="30" cy="27" r="19" fill="url(#netG)" stroke="#0f4888" stroke-width="1.0"/>
  <path d="M18,20 C23,14 31,16 32,23 C28,27 21,27 17,24 Z" fill="#6af09c" fill-opacity="0.62"/>
  <path d="M34,25 C40,21 46,25 44,33 C40,38 34,37 33,31 Z" fill="#6af09c" fill-opacity="0.62"/>
  <ellipse cx="30" cy="17.5" rx="13" ry="6.8" fill="#ffffff" fill-opacity="0.40"/>
  <!-- Foreground linked Aero client monitors -->
  <path d="M18,48 H48" stroke="#22a864" stroke-width="2.4"/>
  <rect x="8" y="37" width="21" height="15" rx="1.6" fill="#223040" stroke="#101824" stroke-width="0.9"/>
  <rect x="10" y="39" width="17" height="11" fill="#52beff"/>
  <rect x="35" y="39" width="21" height="15" rx="1.6" fill="#223040" stroke="#101824" stroke-width="0.9"/>
  <rect x="37" y="41" width="17" height="11" fill="#52beff"/>
</svg>
'''


def make_cp_hardware_svg() -> str:
    """Control Panel: Hardware and Sound (`aero7-cp-hardware`) — silver printer + metallic acoustic speaker."""
    return '''<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 64 64" width="64" height="64">
  <defs>
    <linearGradient id="hwPr" x1="0" y1="0" x2="0" y2="1">
      <stop offset="0%" stop-color="#f2f7fc"/><stop offset="55%" stop-color="#b4c2d0"/><stop offset="100%" stop-color="#708090"/>
    </linearGradient>
    <linearGradient id="hwSpk" x1="0" y1="0" x2="1" y2="1">
      <stop offset="0%" stop-color="#dce6f0"/><stop offset="100%" stop-color="#4e5e70"/>
    </linearGradient>
  </defs>
  <ellipse cx="32" cy="57" rx="23" ry="2.6" fill="#061424" fill-opacity="0.24"/>
  <rect x="14" y="10" width="24" height="14" rx="0.8" fill="#ffffff" stroke="#7c94ae" stroke-width="0.9"/>
  <rect x="6" y="21" width="40" height="19" rx="2.2" fill="url(#hwPr)" stroke="#485868" stroke-width="0.95"/>
  <rect x="12" y="34" width="28" height="13" rx="0.8" fill="#ffffff" stroke="#748ea8" stroke-width="0.85"/>
  <circle cx="40" cy="27" r="1.8" fill="#46f568"/>
  <!-- Metallic audio speaker overlay -->
  <path d="M35,38 H41 L49,30 V54 L41,46 H35 Z" fill="url(#hwSpk)" stroke="#2c3a48" stroke-width="1.0" stroke-linejoin="round"/>
  <path d="M52,36 C55,39 55,45 52,48" fill="none" stroke="#1e88e6" stroke-width="2.0" stroke-linecap="round"/>
  <path d="M55.5,33 C60,37.5 60,46.5 55.5,51" fill="none" stroke="#42b0ff" stroke-width="1.8" stroke-linecap="round"/>
</svg>
'''


def make_cp_programs_svg() -> str:
    """Control Panel: Programs (`aero7-cp-programs`) — software disc emerging from sapphire crystal box."""
    return '''<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 64 64" width="64" height="64">
  <defs>
    <linearGradient id="pgDisc" x1="0" y1="0" x2="1" y2="1">
      <stop offset="0%" stop-color="#ffffff"/><stop offset="40%" stop-color="#a8dcff"/><stop offset="70%" stop-color="#e8ceff"/><stop offset="100%" stop-color="#a8f0d8"/>
    </linearGradient>
    <linearGradient id="pgBox" x1="0" y1="0" x2="0" y2="1">
      <stop offset="0%" stop-color="#76d2ff"/><stop offset="50%" stop-color="#1e82e0"/><stop offset="100%" stop-color="#0e4c9a"/>
    </linearGradient>
  </defs>
  <ellipse cx="32" cy="57.5" rx="22" ry="2.6" fill="#061424" fill-opacity="0.24"/>
  <!-- Iridescent software disc -->
  <circle cx="40" cy="25" r="16.5" fill="url(#pgDisc)" stroke="#6884a0" stroke-width="1.0"/>
  <circle cx="40" cy="25" r="5.2" fill="#ffffff" stroke="#7690aa" stroke-width="0.9"/>
  <!-- Open sapphire software package box -->
  <polygon points="8,24 29,17 48,24 27,31" fill="#bce8ff" stroke="#145090" stroke-width="0.9" stroke-linejoin="round"/>
  <polygon points="8,24 27,31 27,54 8,47" fill="url(#pgBox)" stroke="#0e4280" stroke-width="0.95" stroke-linejoin="round"/>
  <polygon points="27,31 48,24 48,47 27,54" fill="#1464bc" stroke="#0c3c74" stroke-width="0.95" stroke-linejoin="round"/>
  <polygon points="10,26 25,31.5 25,40 10,34.5" fill="#ffffff" fill-opacity="0.26"/>
</svg>
'''


def make_cp_users_svg() -> str:
    """Control Panel: User Accounts (`aero7-cp-users` & `system-users`) — dual glossy Aero user figures."""
    return '''<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 64 64" width="64" height="64">
  <defs>
    <linearGradient id="uHeadA" x1="0" y1="0" x2="0" y2="1">
      <stop offset="0%" stop-color="#8ae2ff"/><stop offset="55%" stop-color="#1e80e0"/><stop offset="100%" stop-color="#0d4896"/>
    </linearGradient>
    <linearGradient id="uHeadB" x1="0" y1="0" x2="0" y2="1">
      <stop offset="0%" stop-color="#a2f4b8"/><stop offset="55%" stop-color="#2a9c50"/><stop offset="100%" stop-color="#145e2c"/>
    </linearGradient>
  </defs>
  <ellipse cx="32" cy="57.2" rx="22" ry="2.6" fill="#061424" fill-opacity="0.24"/>
  <!-- Secondary rear user silhouette (emerald glass) -->
  <circle cx="42.5" cy="21" r="8.2" fill="url(#uHeadB)" stroke="#105226" stroke-width="0.95"/>
  <path d="M29,48 C29,36.5 34.5,31.5 42.5,31.5 C50.5,31.5 56,36.5 56,48 Z" fill="url(#uHeadB)" stroke="#105226" stroke-width="0.95" stroke-linejoin="round"/>
  <!-- Primary foreground user silhouette (sapphire glass) -->
  <circle cx="24" cy="21.5" r="9.6" fill="url(#uHeadA)" stroke="#0c4284" stroke-width="1.05"/>
  <ellipse cx="22.2" cy="17.8" rx="4.6" ry="2.6" fill="#ffffff" fill-opacity="0.45"/>
  <path d="M8,53 C8,39.5 14.8,33.5 24,33.5 C33.2,33.5 40,39.5 40,53 Z" fill="url(#uHeadA)" stroke="#0c4284" stroke-width="1.05" stroke-linejoin="round"/>
  <path d="M11,50 C11.5,41 16.5,36 24,36 C28,36 31,37.5 33,40 C26,41.5 17,45 11,50 Z" fill="#ffffff" fill-opacity="0.26"/>
</svg>
'''


def make_cp_appearance_svg() -> str:
    """Control Panel: Appearance and Personalization (`aero7-cp-appearance`) — Aero monitor + brush."""
    return '''<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 64 64" width="64" height="64">
  <defs>
    <linearGradient id="apScr" x1="0" y1="0" x2="1" y2="1">
      <stop offset="0%" stop-color="#76e4ff"/><stop offset="50%" stop-color="#1878dc"/><stop offset="100%" stop-color="#082e68"/>
    </linearGradient>
    <linearGradient id="apFrame" x1="0" y1="0" x2="0" y2="1">
      <stop offset="0%" stop-color="#586878"/><stop offset="100%" stop-color="#182028"/>
    </linearGradient>
  </defs>
  <ellipse cx="30" cy="56.5" rx="20" ry="2.4" fill="#061424" fill-opacity="0.24"/>
  <rect x="25" y="44" width="10" height="8" fill="#a8b6c4" stroke="#526272" stroke-width="0.8"/>
  <polygon points="16,52 44,52 46,55 14,55" fill="#c4d0dc" stroke="#526272" stroke-width="0.8"/>
  <rect x="6" y="10" width="48" height="34" rx="2.2" fill="url(#apFrame)" stroke="#101820" stroke-width="1.0"/>
  <rect x="9" y="13" width="42" height="28" fill="url(#apScr)"/>
  <path d="M9,35 C20,25 34,33 51,21 V41 H9 Z" fill="#64f0e8" fill-opacity="0.38"/>
  <!-- Mini Aero window inside screen -->
  <rect x="14" y="17" width="22" height="16" rx="1.4" fill="#ffffff" fill-opacity="0.90" stroke="#185496" stroke-width="0.8"/>
  <rect x="14" y="17" width="22" height="4.2" rx="1.2" fill="#46a4f0"/>
  <!-- Floating paintbrush badge -->
  <path d="M55,14 L59,18 L43,38 L39,34 Z" fill="#f0a624" stroke="#8a5208" stroke-width="0.9"/>
  <path d="M39,34 L43,38 L37.5,43 C35,44.5 33,42.5 34,40 Z" fill="#2296f2" stroke="#0c488a" stroke-width="0.8"/>
</svg>
'''


def make_cp_personalization_svg() -> str:
    """Control Panel: Personalization (`aero7-cp-personalization` & `preferences-desktop-wallpaper`)."""
    return '''<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 64 64" width="64" height="64">
  <defs>
    <linearGradient id="peScr" x1="0" y1="0" x2="1" y2="1">
      <stop offset="0%" stop-color="#80e8ff"/><stop offset="48%" stop-color="#1a7ee0"/><stop offset="100%" stop-color="#093472"/>
    </linearGradient>
  </defs>
  <ellipse cx="32" cy="57" rx="21" ry="2.4" fill="#061424" fill-opacity="0.24"/>
  <!-- Floating color glass theme swatches behind monitor -->
  <rect x="4" y="17" width="16" height="22" rx="2" transform="rotate(-12 12 28)" fill="#f27430" stroke="#983c10" stroke-width="0.9"/>
  <rect x="44" y="17" width="16" height="22" rx="2" transform="rotate(12 52 28)" fill="#30b858" stroke="#146e2e" stroke-width="0.9"/>
  <!-- Front widescreen Aero monitor -->
  <rect x="27" y="45" width="10" height="7" fill="#aebcc8" stroke="#526272" stroke-width="0.8"/>
  <polygon points="18,52 46,52 48,55 16,55" fill="#ccd8e4" stroke="#526272" stroke-width="0.8"/>
  <rect x="11" y="11" width="42" height="34" rx="2.2" fill="#1e2a36" stroke="#0e1620" stroke-width="1.0"/>
  <rect x="14" y="14" width="36" height="28" fill="url(#peScr)"/>
  <path d="M14,35 C24,25 36,33 50,22 V42 H14 Z" fill="#70f8ea" fill-opacity="0.44"/>
  <polygon points="14,14 36,14 23,42 14,42" fill="#ffffff" fill-opacity="0.24"/>
</svg>
'''


def make_cp_clock_svg() -> str:
    """Control Panel: Clock, Language, and Region (`aero7-cp-clock`) — crystal globe + analog clock."""
    return '''<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 64 64" width="64" height="64">
  <defs>
    <radialGradient id="clGl" cx="38%" cy="30%" r="64%">
      <stop offset="0%" stop-color="#b4f4ff"/><stop offset="48%" stop-color="#1888ea"/><stop offset="100%" stop-color="#073476"/>
    </radialGradient>
    <linearGradient id="clRim" x1="0" y1="0" x2="0" y2="1">
      <stop offset="0%" stop-color="#ffffff"/><stop offset="55%" stop-color="#8ca4bc"/><stop offset="100%" stop-color="#3e546c"/>
    </linearGradient>
  </defs>
  <ellipse cx="32" cy="57.5" rx="21" ry="2.5" fill="#061424" fill-opacity="0.24"/>
  <circle cx="26" cy="28" r="19" fill="url(#clGl)" stroke="#0e488a" stroke-width="1.0"/>
  <path d="M14,22 C19,16 27,18 28,25 C25,29 18,30 14,27 Z" fill="#6af09c" fill-opacity="0.62"/>
  <ellipse cx="26" cy="18" rx="12.5" ry="6.2" fill="#ffffff" fill-opacity="0.38"/>
  <!-- Foreground brushed-silver analog clock -->
  <circle cx="42" cy="40" r="15.5" fill="url(#clRim)" stroke="#243a52" stroke-width="1.0"/>
  <circle cx="42" cy="40" r="12.5" fill="#ffffff" stroke="#8aa4be" stroke-width="0.6"/>
  <line x1="42" y1="40" x2="42" y2="31.5" stroke="#18283c" stroke-width="2.0" stroke-linecap="round"/>
  <line x1="42" y1="40" x2="49.5" y2="42.5" stroke="#18283c" stroke-width="1.6" stroke-linecap="round"/>
  <circle cx="42" cy="40" r="1.5" fill="#d42c24"/>
</svg>
'''


def make_cp_ease_svg() -> str:
    """Control Panel: Ease of Access (`aero7-cp-ease`) — cobalt Aero accessibility wheel disc."""
    seg_paths: list[str] = []
    cx, cy = 32.0, 31.0
    r_in, r_out = 9.2, 18.8
    for a0_deg, a1_deg in ((210, 250), (168, 204), (126, 162), (84, 120), (42, 78)):
        a0, a1 = math.radians(a0_deg), math.radians(a1_deg)
        x0i, y0i = cx + r_in * math.cos(a0), cy + r_in * math.sin(a0)
        x0o, y0o = cx + r_out * math.cos(a0), cy + r_out * math.sin(a0)
        x1o, y1o = cx + r_out * math.cos(a1), cy + r_out * math.sin(a1)
        x1i, y1i = cx + r_in * math.cos(a1), cy + r_in * math.sin(a1)
        seg_paths.append(
            f'  <path d="M {x0i:.1f},{y0i:.1f} L {x0o:.1f},{y0o:.1f} '
            f'A {r_out:.1f},{r_out:.1f} 0 0 1 {x1o:.1f},{y1o:.1f} '
            f'L {x1i:.1f},{y1i:.1f} A {r_in:.1f},{r_in:.1f} 0 0 0 {x0i:.1f},{y0i:.1f} Z" fill="#ffffff"/>'
        )
    segs_str = "\n".join(seg_paths)
    return f'''<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 64 64" width="64" height="64">
  <defs>
    <linearGradient id="eaDisc" x1="0" y1="0" x2="0" y2="1">
      <stop offset="0%" stop-color="#4c96ff"/><stop offset="52%" stop-color="#1c56c8"/><stop offset="100%" stop-color="#0d3492"/>
    </linearGradient>
    <linearGradient id="eaRim" x1="0" y1="0" x2="0" y2="1">
      <stop offset="0%" stop-color="#ffffff"/><stop offset="100%" stop-color="#9cb4cc"/>
    </linearGradient>
  </defs>
  <ellipse cx="32" cy="57.5" rx="19" ry="2.5" fill="#061424" fill-opacity="0.24"/>
  <circle cx="32" cy="31" r="24" fill="url(#eaDisc)" stroke="url(#eaRim)" stroke-width="2.8"/>
  <circle cx="32" cy="31" r="25.2" fill="none" stroke="#163058" stroke-opacity="0.72" stroke-width="1.0"/>
  <ellipse cx="32" cy="19" rx="17" ry="8.5" fill="#ffffff" fill-opacity="0.28"/>
{segs_str}
  <path d="M30.5,11.5 H36.2 V23.5 H39.6 L33.4,31.2 L27.2,23.5 H30.5 Z" fill="#ffffff"/>
  <path d="M38.5,26.2 H47.0 V22.4 L53.8,29.0 L47.0,35.6 V31.8 H38.5 Z" fill="#ffffff"/>
</svg>
'''


def make_cp_system_svg() -> str:
    """Control Panel: System (`aero7-cp-system`) — widescreen Aero computer with sapphire info orb."""
    return '''<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 64 64" width="64" height="64">
  <defs>
    <linearGradient id="syScr" x1="0" y1="0" x2="1" y2="1">
      <stop offset="0%" stop-color="#76dcff"/><stop offset="48%" stop-color="#1876dc"/><stop offset="100%" stop-color="#082c64"/>
    </linearGradient>
    <radialGradient id="syOrb" cx="44%" cy="30%" r="62%">
      <stop offset="0%" stop-color="#8cf0ff"/><stop offset="100%" stop-color="#1260c4"/>
    </radialGradient>
  </defs>
  <ellipse cx="30" cy="56.5" rx="20" ry="2.4" fill="#061424" fill-opacity="0.24"/>
  <rect x="25" y="44" width="10" height="8" fill="#a8b6c4" stroke="#526272" stroke-width="0.8"/>
  <polygon points="16,52 44,52 46,55 14,55" fill="#ccd8e4" stroke="#526272" stroke-width="0.8"/>
  <rect x="6" y="10" width="48" height="34" rx="2.2" fill="#1e2a36" stroke="#101820" stroke-width="1.0"/>
  <rect x="9" y="13" width="42" height="28" fill="url(#syScr)"/>
  <polygon points="9,13 35,13 21,41 9,41" fill="#ffffff" fill-opacity="0.22"/>
  <circle cx="46" cy="44" r="12.5" fill="url(#syOrb)" stroke="#ffffff" stroke-width="1.4"/>
  <circle cx="46" cy="44" r="13.2" fill="none" stroke="#0d4288" stroke-width="0.8"/>
  <text x="46" y="49.5" text-anchor="middle" fill="#ffffff" font-family="serif" font-size="16" font-weight="bold">i</text>
</svg>
'''


def make_cp_power_svg() -> str:
    """Control Panel: Power Options (`aero7-cp-power`) — emerald glass battery + golden lightning bolt."""
    return '''<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 64 64" width="64" height="64">
  <defs>
    <linearGradient id="pwCyl" x1="0" y1="0" x2="1" y2="0">
      <stop offset="0%" stop-color="#8af496"/><stop offset="35%" stop-color="#36c852"/><stop offset="75%" stop-color="#1c8832"/><stop offset="100%" stop-color="#30a846"/>
    </linearGradient>
    <linearGradient id="pwBolt" x1="0" y1="0" x2="0" y2="1">
      <stop offset="0%" stop-color="#fff89c"/><stop offset="55%" stop-color="#ffbe16"/><stop offset="100%" stop-color="#d87a04"/>
    </linearGradient>
  </defs>
  <ellipse cx="32" cy="57.5" rx="19" ry="2.5" fill="#061424" fill-opacity="0.24"/>
  <!-- Metallic battery terminal cap -->
  <rect x="21" y="7" width="14" height="5.5" rx="1.2" fill="#d6e2ee" stroke="#5c7084" stroke-width="0.9"/>
  <!-- Emerald translucent glass battery cylinder -->
  <rect x="13" y="12.5" width="30" height="42" rx="3.2" fill="url(#pwCyl)" stroke="#145824" stroke-width="1.1"/>
  <rect x="15.5" y="14.5" width="7.5" height="38" rx="1.6" fill="#ffffff" fill-opacity="0.34"/>
  <!-- Radiant golden lightning bolt -->
  <polygon points="44,16 32,37 41,37 36,56 54,32 44.5,32" fill="url(#pwBolt)" stroke="#945004" stroke-width="1.1" stroke-linejoin="round"/>
</svg>
'''


def make_cp_sound_svg() -> str:
    """Control Panel: Sound (`aero7-cp-sound`) — sculpted silver speaker cone + radiant cyan wave arcs."""
    return '''<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 64 64" width="64" height="64">
  <defs>
    <linearGradient id="sdBody" x1="0" y1="0" x2="0" y2="1">
      <stop offset="0%" stop-color="#f2f8ff"/><stop offset="48%" stop-color="#98aec4"/><stop offset="100%" stop-color="#44566a"/>
    </linearGradient>
  </defs>
  <ellipse cx="30" cy="56.5" rx="20" ry="2.5" fill="#061424" fill-opacity="0.24"/>
  <path d="M9,24 H20 L35,11 V53 L20,40 H9 C7.8,40 7,39.2 7,38 V26 C7,24.8 7.8,24 9,24 Z"
        fill="url(#sdBody)" stroke="#2c3e52" stroke-width="1.15" stroke-linejoin="round"/>
  <path d="M9.5,25.5 H20 L33.5,14 V31 H9.5 Z" fill="#ffffff" fill-opacity="0.32"/>
  <path d="M40,24 C44.5,28 44.5,36 40,40" fill="none" stroke="#187ee0" stroke-width="3.0" stroke-linecap="round"/>
  <path d="M46,18.5 C53.5,25.5 53.5,38.5 46,45.5" fill="none" stroke="#2ea4f8" stroke-width="3.0" stroke-linecap="round"/>
  <path d="M52,13.5 C62,23 62,41 52,50.5" fill="none" stroke="#62ccff" stroke-width="2.6" stroke-linecap="round"/>
</svg>
'''


def make_cp_display_svg() -> str:
    """Control Panel: Display (`aero7-cp-display`) — widescreen Aero monitor with diagonal scale arrows."""
    return '''<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 64 64" width="64" height="64">
  <defs>
    <linearGradient id="dpScr" x1="0" y1="0" x2="1" y2="1">
      <stop offset="0%" stop-color="#7ce4ff"/><stop offset="52%" stop-color="#1a7ee0"/><stop offset="100%" stop-color="#0a3878"/>
    </linearGradient>
  </defs>
  <ellipse cx="32" cy="57" rx="21" ry="2.5" fill="#061424" fill-opacity="0.24"/>
  <rect x="27" y="45" width="10" height="7" fill="#aebcc8" stroke="#526272" stroke-width="0.8"/>
  <polygon points="17,52 47,52 49.5,55 14.5,55" fill="#ccd8e4" stroke="#526272" stroke-width="0.8"/>
  <rect x="6" y="10" width="52" height="35" rx="2.2" fill="#1e2a36" stroke="#101820" stroke-width="1.0"/>
  <rect x="9" y="13" width="46" height="29" fill="url(#dpScr)"/>
  <!-- Resolution diagonal double-arrow inside display -->
  <line x1="16" y1="36" x2="48" y2="19" stroke="#ffffff" stroke-width="2.6" stroke-linecap="round"/>
  <polyline points="24,36 16,36 16,28" fill="none" stroke="#ffffff" stroke-width="2.4" stroke-linecap="round" stroke-linejoin="round"/>
  <polyline points="40,19 48,19 48,27" fill="none" stroke="#ffffff" stroke-width="2.4" stroke-linecap="round" stroke-linejoin="round"/>
</svg>
'''


def make_cp_mouse_svg() -> str:
    """Control Panel: Mouse (`aero7-cp-mouse`) — sculpted pearl-white & chrome Aero optical mouse."""
    return '''<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 64 64" width="64" height="64">
  <defs>
    <linearGradient id="msBody" x1="0" y1="0" x2="1" y2="1">
      <stop offset="0%" stop-color="#ffffff"/><stop offset="48%" stop-color="#d6e2ee"/><stop offset="100%" stop-color="#889cb0"/>
    </linearGradient>
  </defs>
  <ellipse cx="32" cy="57.5" rx="15" ry="2.4" fill="#061424" fill-opacity="0.24"/>
  <path d="M32,8 C21.5,8 15.5,16 15.5,28 V38 C15.5,48.5 22.8,56 32,56 C41.2,56 48.5,48.5 48.5,38 V28 C48.5,16 42.5,8 32,8 Z"
        fill="url(#msBody)" stroke="#4c6074" stroke-width="1.15"/>
  <path d="M16.2,26 H47.8" stroke="#6c8096" stroke-width="1.0"/>
  <line x1="32" y1="8.8" x2="32" y2="26" stroke="#6c8096" stroke-width="1.0"/>
  <!-- Glowing sapphire scroll wheel -->
  <rect x="29.2" y="13.5" width="5.6" height="10" rx="2.6" fill="#289cf6" stroke="#104c8c" stroke-width="0.9"/>
  <ellipse cx="24" cy="22" rx="5.5" ry="9" fill="#ffffff" fill-opacity="0.45"/>
</svg>
'''


def make_cp_printers_svg() -> str:
    """Control Panel: Devices and Printers (`aero7-cp-printers`) — printer + LCD monitor device cluster."""
    return '''<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 64 64" width="64" height="64">
  <defs>
    <linearGradient id="dpBody" x1="0" y1="0" x2="0" y2="1">
      <stop offset="0%" stop-color="#f2f7fc"/><stop offset="55%" stop-color="#b4c2d0"/><stop offset="100%" stop-color="#708090"/>
    </linearGradient>
  </defs>
  <ellipse cx="32" cy="57.5" rx="23" ry="2.5" fill="#061424" fill-opacity="0.24"/>
  <!-- Rear LCD display -->
  <rect x="26" y="8" width="31" height="22" rx="1.8" fill="#1e2a36" stroke="#0e1620" stroke-width="0.9"/>
  <rect x="28.5" y="10.5" width="26" height="17" fill="#32a0f6"/>
  <rect x="38" y="30" width="7" height="5" fill="#9aaaba"/>
  <!-- Foreground printer -->
  <rect x="13" y="21" width="23" height="12" rx="0.8" fill="#ffffff" stroke="#7890aa" stroke-width="0.85"/>
  <rect x="6" y="31" width="38" height="17" rx="2" fill="url(#dpBody)" stroke="#485868" stroke-width="0.95"/>
  <rect x="12" y="43" width="26" height="11" rx="0.8" fill="#ffffff" stroke="#748ea8" stroke-width="0.85"/>
  <circle cx="38" cy="36.5" r="1.7" fill="#46f568"/>
</svg>
'''


def make_cp_bluetooth_svg() -> str:
    """Control Panel: Bluetooth Devices (`aero7-cp-bluetooth`) — sapphire oval gem + white Bluetooth rune."""
    return '''<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 64 64" width="64" height="64">
  <defs>
    <linearGradient id="btGem" x1="0" y1="0" x2="0" y2="1">
      <stop offset="0%" stop-color="#60c8ff"/><stop offset="48%" stop-color="#146cd6"/><stop offset="100%" stop-color="#083482"/>
    </linearGradient>
  </defs>
  <ellipse cx="32" cy="58" rx="15" ry="2.4" fill="#061424" fill-opacity="0.24"/>
  <rect x="14" y="6" width="36" height="50" rx="18" fill="url(#btGem)" stroke="#0a3272" stroke-width="1.2"/>
  <ellipse cx="32" cy="18" rx="13" ry="8.5" fill="#ffffff" fill-opacity="0.34"/>
  <polyline points="23,22 41,39 32,48 32,14 41,23 23,40" fill="none" stroke="#ffffff" stroke-width="3.2" stroke-linecap="round" stroke-linejoin="round"/>
</svg>
'''


def make_cp_privacy_svg() -> str:
    """Control Panel: Action Center / Privacy (`aero7-cp-privacy`) — porcelain Action Center flag + check."""
    return '''<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 64 64" width="64" height="64">
  <defs>
    <linearGradient id="acFlag" x1="0" y1="0" x2="1" y2="1">
      <stop offset="0%" stop-color="#ffffff"/><stop offset="60%" stop-color="#dce8f4"/><stop offset="100%" stop-color="#9cb4cc"/>
    </linearGradient>
    <linearGradient id="acOk" x1="0" y1="0" x2="0" y2="1">
      <stop offset="0%" stop-color="#7ef294"/><stop offset="100%" stop-color="#1a8e36"/>
    </linearGradient>
  </defs>
  <ellipse cx="30" cy="57.5" rx="18" ry="2.4" fill="#061424" fill-opacity="0.22"/>
  <line x1="15" y1="9" x2="15" y2="55" stroke="#526478" stroke-width="3.4" stroke-linecap="round"/>
  <path d="M17,11 C27,7 36,16 49,12 V38 C36,42 27,33 17,37 Z" fill="url(#acFlag)" stroke="#5c748c" stroke-width="1.1" stroke-linejoin="round"/>
  <circle cx="46" cy="44" r="12" fill="url(#acOk)" stroke="#ffffff" stroke-width="1.4"/>
  <polyline points="40,44.5 44.2,48.8 52.5,39.5" fill="none" stroke="#ffffff" stroke-width="2.8" stroke-linecap="round" stroke-linejoin="round"/>
</svg>
'''


def make_cp_timedate_svg() -> str:
    """Control Panel: Date and Time (`aero7-cp-timedate`) — crimson calendar + silver analog clock."""
    return '''<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 64 64" width="64" height="64">
  <defs>
    <linearGradient id="tdHdr" x1="0" y1="0" x2="0" y2="1">
      <stop offset="0%" stop-color="#f2584c"/><stop offset="100%" stop-color="#b41c14"/>
    </linearGradient>
    <linearGradient id="tdRim" x1="0" y1="0" x2="0" y2="1">
      <stop offset="0%" stop-color="#ffffff"/><stop offset="55%" stop-color="#8ca4bc"/><stop offset="100%" stop-color="#3e546c"/>
    </linearGradient>
  </defs>
  <ellipse cx="32" cy="57.5" rx="22" ry="2.5" fill="#061424" fill-opacity="0.24"/>
  <rect x="8" y="10" width="38" height="39" rx="2.8" fill="#ffffff" stroke="#6c8096" stroke-width="1.0"/>
  <rect x="8" y="10" width="38" height="11" rx="2.4" fill="url(#tdHdr)"/>
  <g fill="#7c92a8">
    <rect x="13" y="26" width="5" height="4" rx="0.6"/><rect x="21" y="26" width="5" height="4" rx="0.6"/><rect x="29" y="26" width="5" height="4" rx="0.6"/>
    <rect x="13" y="33" width="5" height="4" rx="0.6"/><rect x="21" y="33" width="5" height="4" rx="0.6"/><rect x="29" y="33" width="5" height="4" rx="0.6"/>
    <rect x="13" y="40" width="5" height="4" rx="0.6"/><rect x="21" y="40" width="5" height="4" rx="0.6"/>
  </g>
  <circle cx="44" cy="42" r="14" fill="url(#tdRim)" stroke="#243a52" stroke-width="1.0"/>
  <circle cx="44" cy="42" r="11" fill="#ffffff" stroke="#8aa4be" stroke-width="0.6"/>
  <line x1="44" y1="42" x2="44" y2="34.5" stroke="#18283c" stroke-width="1.8" stroke-linecap="round"/>
  <line x1="44" y1="42" x2="50.5" y2="44.5" stroke="#18283c" stroke-width="1.5" stroke-linecap="round"/>
  <circle cx="44" cy="42" r="1.4" fill="#d42c24"/>
</svg>
'''


def make_cp_firewall_svg() -> str:
    """Control Panel: Firewall (`aero7-cp-firewall`) — brick wall guarding luminous sapphire globe."""
    return '''<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 64 64" width="64" height="64">
  <defs>
    <radialGradient id="fwGl" cx="38%" cy="30%" r="64%">
      <stop offset="0%" stop-color="#b4f4ff"/><stop offset="48%" stop-color="#1888ea"/><stop offset="100%" stop-color="#073476"/>
    </radialGradient>
    <linearGradient id="fwBrk" x1="0" y1="0" x2="0" y2="1">
      <stop offset="0%" stop-color="#e87a54"/><stop offset="100%" stop-color="#a8341c"/>
    </linearGradient>
  </defs>
  <ellipse cx="32" cy="57.5" rx="22" ry="2.6" fill="#061424" fill-opacity="0.24"/>
  <circle cx="38" cy="26" r="18" fill="url(#fwGl)" stroke="#0e488a" stroke-width="1.0"/>
  <path d="M29,18 C34,14 42,16 43,23 C39,27 32,27 28,23 Z" fill="#6af09c" fill-opacity="0.60"/>
  <ellipse cx="38" cy="17" rx="12" ry="6" fill="#ffffff" fill-opacity="0.36"/>
  <!-- Protective terracotta brick wall -->
  <rect x="8" y="27" width="34" height="27" rx="1.6" fill="#e8e2dc" stroke="#6e2816" stroke-width="1.0"/>
  <g fill="url(#fwBrk)">
    <rect x="9.5" y="28.5" width="14" height="7" rx="0.6"/><rect x="25" y="28.5" width="15.5" height="7" rx="0.6"/>
    <rect x="9.5" y="37" width="9" height="7" rx="0.6"/><rect x="20" y="37" width="13" height="7" rx="0.6"/><rect x="34.5" y="37" width="6" height="7" rx="0.6"/>
    <rect x="9.5" y="45.5" width="15" height="7" rx="0.6"/><rect x="26" y="45.5" width="14.5" height="7" rx="0.6"/>
  </g>
</svg>
'''


def make_cp_fonts_svg() -> str:
    """Control Panel: Fonts (`aero7-cp-fonts`) — golden Aero folder with classic 'A' typography sheet."""
    return '''<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 64 64" width="64" height="64">
  <defs>
    <linearGradient id="fnGold" x1="0" y1="0" x2="1" y2="1">
      <stop offset="0%" stop-color="#fff4b8"/><stop offset="55%" stop-color="#f5c23c"/><stop offset="100%" stop-color="#cc8814"/>
    </linearGradient>
  </defs>
  <ellipse cx="32" cy="57.5" rx="21" ry="2.5" fill="#061424" fill-opacity="0.24"/>
  <path d="M10,12 L25,12 L29,17 L54,17 V52 H10 Z" fill="url(#fnGold)" stroke="#9e6810" stroke-width="0.95" stroke-linejoin="round"/>
  <rect x="16" y="10" width="32" height="36" rx="1.4" fill="#ffffff" stroke="#7690aa" stroke-width="0.9"/>
  <text x="27" y="36" text-anchor="middle" fill="#1860b8" font-family="serif" font-size="25" font-weight="bold">A</text>
  <text x="41" y="39" text-anchor="middle" fill="#32465c" font-family="sans-serif" font-size="16" font-weight="bold">a</text>
  <path d="M8,36 H56 L53,54 H11 Z" fill="url(#fnGold)" fill-opacity="0.92" stroke="#9e6810" stroke-width="0.95" stroke-linejoin="round"/>
  <line x1="9.5" y1="37" x2="54.5" y2="37" stroke="#ffffff" stroke-opacity="0.88" stroke-width="0.9"/>
</svg>
'''


def make_cp_defaults_svg() -> str:
    """Control Panel: Default Programs (`aero7-cp-defaults`) — Aero app window + golden star & check."""
    return '''<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 64 64" width="64" height="64">
  <defs>
    <linearGradient id="dfHdr" x1="0" y1="0" x2="0" y2="1">
      <stop offset="0%" stop-color="#e4f6ff"/><stop offset="50%" stop-color="#6cb8f0"/><stop offset="100%" stop-color="#2c7ed0"/>
    </linearGradient>
    <linearGradient id="dfStar" x1="0" y1="0" x2="0" y2="1">
      <stop offset="0%" stop-color="#fff490"/><stop offset="55%" stop-color="#ffc218"/><stop offset="100%" stop-color="#cc7604"/>
    </linearGradient>
  </defs>
  <ellipse cx="32" cy="57" rx="22" ry="2.5" fill="#061424" fill-opacity="0.22"/>
  <rect x="7" y="10" width="44" height="36" rx="2.8" fill="url(#dfHdr)" stroke="#184c82" stroke-width="1.0"/>
  <rect x="10.5" y="18.5" width="37" height="24" rx="1" fill="#ffffff" stroke="#5d8ab8" stroke-width="0.8"/>
  <rect x="14" y="23" width="14" height="14" rx="1.6" fill="#46a8f4"/>
  <line x1="31" y1="26" x2="43" y2="26" stroke="#7c9ab8" stroke-width="1.8" stroke-linecap="round"/>
  <line x1="31" y1="31" x2="41" y2="31" stroke="#9ab4ce" stroke-width="1.6" stroke-linecap="round"/>
  <line x1="31" y1="36" x2="39" y2="36" stroke="#b0c4d8" stroke-width="1.6" stroke-linecap="round"/>
  <!-- Golden default star badge -->
  <polygon points="46,27 49.4,34.4 57.5,35.4 51.5,40.8 53.1,48.8 46,44.8 38.9,48.8 40.5,40.8 34.5,35.4 42.6,34.4"
           fill="url(#dfStar)" stroke="#9a5604" stroke-width="1.0" stroke-linejoin="round"/>
</svg>
'''


# ---------------------------------------------------------------------------
# 6. EXPLORER ADDRESS-BAR & COMMAND-BAR ACTION SVGs (24 TOTAL, 6 NEW)
# ---------------------------------------------------------------------------

def make_explorer_action_svgs() -> dict[str, str]:
    """Open-source Win7-style fallback SVGs for ALL 24 Explorer address-bar & command-bar actions."""
    return {
        "aero7-addr-refresh.svg": """<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 16 16">
  <defs>
    <linearGradient id="rb1" x1="0" y1="0" x2="0" y2="1"><stop offset="0" stop-color="#30b4f4"/><stop offset="1" stop-color="#1458a8"/></linearGradient>
    <linearGradient id="rb2" x1="0" y1="0" x2="0" y2="1"><stop offset="0" stop-color="#48c4ff"/><stop offset="1" stop-color="#1862b8"/></linearGradient>
  </defs>
  <path d="M6.8 2.2C4.2 2.8 3.2 5.4 3.4 8H1.4L4.8 11.4 8.2 8H6.1C6.1 6.2 6.8 4.6 8.3 3.4Z" fill="url(#rb1)" stroke="#0d4284" stroke-width="0.6" stroke-linejoin="round"/>
  <path d="M9.2 13.8C11.8 13.2 12.8 10.6 12.6 8H14.6L11.2 4.6 7.8 8H9.9C9.9 9.8 9.2 11.4 7.7 12.6Z" fill="url(#rb2)" stroke="#0d4284" stroke-width="0.6" stroke-linejoin="round"/>
</svg>
""",
        "aero7-addr-dropdown.svg": """<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 16 16">
  <path d="M4.2 6.2H11.8L8 10.6Z" fill="#10294a"/>
</svg>
""",
        "aero7-search-lens.svg": """<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 16 16">
  <defs>
    <linearGradient id="sg" x1="0" y1="0" x2="1" y2="1"><stop offset="0" stop-color="#3ba8ec"/><stop offset="1" stop-color="#144c8c"/></linearGradient>
  </defs>
  <circle cx="9.6" cy="6.4" r="4.1" fill="#e8f5ff" stroke="url(#sg)" stroke-width="2.1"/>
  <line x1="6.4" y1="9.6" x2="2.6" y2="13.4" stroke="#185294" stroke-width="2.3" stroke-linecap="round"/>
</svg>
""",
        "aero7-search-glass.svg": """<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 16 16">
  <defs>
    <linearGradient id="sgl" x1="0" y1="0" x2="1" y2="1"><stop offset="0" stop-color="#48b8ff"/><stop offset="1" stop-color="#1454a0"/></linearGradient>
  </defs>
  <circle cx="9.4" cy="6.4" r="4.2" fill="#e4f4ff" stroke="url(#sgl)" stroke-width="2.0"/>
  <path d="M7.6 4.6A2.6 2.6 0 0 1 11.2 4.6" fill="none" stroke="#ffffff" stroke-width="0.9" stroke-linecap="round"/>
  <line x1="6.2" y1="9.6" x2="2.4" y2="13.4" stroke="#164e8e" stroke-width="2.3" stroke-linecap="round"/>
</svg>
""",
        "aero7-search-clear.svg": """<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 16 16">
  <path d="M4.5 4.5L11.5 11.5M11.5 4.5L4.5 11.5" stroke="#1f5e9e" stroke-width="2.2" stroke-linecap="round"/>
</svg>
""",
        "aero7-view-large.svg": """<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 16 16">
  <rect x="2" y="2.5" width="12" height="11" rx="1" fill="#ffffff" stroke="#7d8ea2" stroke-width="1"/>
  <rect x="3.5" y="4" width="9" height="4.5" fill="#70b8f8"/>
  <path d="M3.5 12V9.2L6.2 7.2 8.8 9.4 10.6 8.2 12.5 9.8V12Z" fill="#3a9858"/>
</svg>
""",
        "aero7-view-extra-large.svg": """<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 16 16">
  <rect x="1.5" y="2" width="13" height="12" rx="1" fill="#ffffff" stroke="#7d8ea2" stroke-width="1"/>
  <rect x="3" y="3.5" width="10" height="9" fill="#82c6ff"/>
  <circle cx="10.2" cy="6.6" r="2.1" fill="#f5c638"/>
  <path d="M3 12.5V9.6L6.2 7.8 9.2 10 13 8.4V12.5Z" fill="#3e9a50"/>
</svg>
""",
        "aero7-view-medium.svg": """<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 16 16">
  <rect x="2" y="2" width="5.5" height="5.5" fill="#ffffff" stroke="#7d8ea2"/><rect x="3" y="3" width="3.5" height="3.5" fill="#52a8f0"/>
  <rect x="8.5" y="2" width="5.5" height="5.5" fill="#ffffff" stroke="#7d8ea2"/><rect x="9.5" y="3" width="3.5" height="3.5" fill="#5cb85c"/>
  <rect x="2" y="8.5" width="5.5" height="5.5" fill="#ffffff" stroke="#7d8ea2"/><rect x="3" y="9.5" width="3.5" height="3.5" fill="#e69238"/>
  <rect x="8.5" y="8.5" width="5.5" height="5.5" fill="#ffffff" stroke="#7d8ea2"/><rect x="9.5" y="9.5" width="3.5" height="3.5" fill="#4696e8"/>
</svg>
""",
        "aero7-view-small.svg": """<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 16 16">
  <rect x="1.5" y="1.5" width="13" height="13" fill="#ffffff" stroke="#7d8ea2"/>
  <rect x="3" y="3" width="2.4" height="2.4" fill="#489ee8"/><rect x="6.8" y="3" width="2.4" height="2.4" fill="#58b058"/><rect x="10.6" y="3" width="2.4" height="2.4" fill="#e07830"/>
  <rect x="3" y="6.8" width="2.4" height="2.4" fill="#e0a030"/><rect x="6.8" y="6.8" width="2.4" height="2.4" fill="#489ee8"/><rect x="10.6" y="6.8" width="2.4" height="2.4" fill="#58b058"/>
  <rect x="3" y="10.6" width="2.4" height="2.4" fill="#58b058"/><rect x="6.8" y="10.6" width="2.4" height="2.4" fill="#e07830"/><rect x="10.6" y="10.6" width="2.4" height="2.4" fill="#489ee8"/>
</svg>
""",
        "aero7-view-list.svg": """<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 16 16">
  <rect x="1.5" y="2.2" width="2.4" height="2.4" fill="#489ee8"/><line x1="4.8" y1="3.4" x2="7.6" y2="3.4" stroke="#485c72" stroke-width="1.3"/>
  <rect x="1.5" y="6.8" width="2.4" height="2.4" fill="#58b058"/><line x1="4.8" y1="8.0" x2="7.6" y2="8.0" stroke="#485c72" stroke-width="1.3"/>
  <rect x="1.5" y="11.4" width="2.4" height="2.4" fill="#e08038"/><line x1="4.8" y1="12.6" x2="7.6" y2="12.6" stroke="#485c72" stroke-width="1.3"/>
  <rect x="8.8" y="2.2" width="2.4" height="2.4" fill="#e0a030"/><line x1="12.0" y1="3.4" x2="14.6" y2="3.4" stroke="#485c72" stroke-width="1.3"/>
  <rect x="8.8" y="6.8" width="2.4" height="2.4" fill="#489ee8"/><line x1="12.0" y1="8.0" x2="14.6" y2="8.0" stroke="#485c72" stroke-width="1.3"/>
  <rect x="8.8" y="11.4" width="2.4" height="2.4" fill="#58b058"/><line x1="12.0" y1="12.6" x2="14.6" y2="12.6" stroke="#485c72" stroke-width="1.3"/>
</svg>
""",
        "aero7-view-tiles.svg": """<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 16 16">
  <rect x="2" y="2" width="5" height="5" fill="#5cb2f4" stroke="#6f849c"/><line x1="8.8" y1="3.6" x2="14" y2="3.6" stroke="#485c72" stroke-width="1.4"/><line x1="8.8" y1="5.8" x2="12.5" y2="5.8" stroke="#7c8ea2" stroke-width="1.2"/>
  <rect x="2" y="9" width="5" height="5" fill="#62bc68" stroke="#6f849c"/><line x1="8.8" y1="10.6" x2="14" y2="10.6" stroke="#485c72" stroke-width="1.4"/><line x1="8.8" y1="12.8" x2="12.5" y2="12.8" stroke="#7c8ea2" stroke-width="1.2"/>
</svg>
""",
        "aero7-view-details.svg": """<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 16 16">
  <rect x="2" y="2.5" width="3" height="2.5" fill="#4aa0ea"/><line x1="6.5" y1="3.8" x2="14" y2="3.8" stroke="#485c72" stroke-width="1.4"/>
  <rect x="2" y="6.8" width="3" height="2.5" fill="#5ab860"/><line x1="6.5" y1="8.0" x2="14" y2="8.0" stroke="#485c72" stroke-width="1.4"/>
  <rect x="2" y="11" width="3" height="2.5" fill="#e08038"/><line x1="6.5" y1="12.2" x2="14" y2="12.2" stroke="#485c72" stroke-width="1.4"/>
</svg>
""",
        "aero7-view-content.svg": """<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 16 16">
  <rect x="1.5" y="1.5" width="13" height="13" rx="0.8" fill="#ffffff" stroke="#7c8fa4" stroke-width="0.9"/>
  <rect x="2.8" y="3.0" width="3.2" height="3.2" fill="#4aa4f0"/>
  <line x1="7.2" y1="4.0" x2="13.2" y2="4.0" stroke="#3c5268" stroke-width="1.2"/>
  <line x1="7.2" y1="5.8" x2="11.2" y2="5.8" stroke="#90a4b8" stroke-width="1.0"/>
  <line x1="2.2" y1="8.0" x2="13.8" y2="8.0" stroke="#d4dfe9" stroke-width="0.8"/>
  <rect x="2.8" y="9.5" width="3.2" height="3.2" fill="#5ab860"/>
  <line x1="7.2" y1="10.5" x2="13.2" y2="10.5" stroke="#3c5268" stroke-width="1.2"/>
  <line x1="7.2" y1="12.3" x2="11.2" y2="12.3" stroke="#90a4b8" stroke-width="1.0"/>
</svg>
""",
        "aero7-preview-pane.svg": """<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 16 16">
  <rect x="1.5" y="2.5" width="13" height="11" rx="0.8" fill="#ffffff" stroke="#5c728a" stroke-width="1"/>
  <rect x="2" y="3" width="12" height="2.2" fill="#6ca8df"/>
  <rect x="8.8" y="5.2" width="5.2" height="7.8" fill="#469ae8"/>
  <line x1="9.8" y1="7.2" x2="13" y2="7.2" stroke="#ffffff" stroke-width="1"/>
  <line x1="9.8" y1="9.2" x2="13" y2="9.2" stroke="#ffffff" stroke-width="1"/>
  <line x1="9.8" y1="11.2" x2="12.2" y2="11.2" stroke="#ffffff" stroke-width="1"/>
</svg>
""",
        "aero7-preview-pane-off.svg": """<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 16 16">
  <rect x="1.5" y="2.5" width="13" height="11" rx="0.8" fill="#ffffff" stroke="#5c728a" stroke-width="1"/>
  <rect x="2" y="3" width="12" height="2.2" fill="#7aaee0"/>
  <rect x="9.5" y="5.2" width="4.5" height="7.8" fill="#5eaaf0"/>
</svg>
""",
        "aero7-help-orb.svg": make_status_orb_svg("#78e0ff", "#1468c8", "?"),
        "aero7-cmd-cut.svg": """<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 16 16">
  <path d="M5.5 1.8L9.8 9.2M10.5 1.8L6.2 9.2" stroke="#6c7a88" stroke-width="1.4" stroke-linecap="round"/>
  <circle cx="5.2" cy="11.6" r="2.2" fill="none" stroke="#1e78c8" stroke-width="1.5"/>
  <circle cx="10.8" cy="11.6" r="2.2" fill="none" stroke="#1e78c8" stroke-width="1.5"/>
</svg>
""",
        "aero7-cmd-copy.svg": """<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 16 16">
  <rect x="2.2" y="1.8" width="7.6" height="9.4" rx="0.6" fill="#ffffff" stroke="#7c8e9e" stroke-width="1"/>
  <line x1="3.8" y1="4.4" x2="8.2" y2="4.4" stroke="#9aaaba" stroke-width="1"/>
  <line x1="3.8" y1="6.4" x2="7.4" y2="6.4" stroke="#9aaaba" stroke-width="1"/>
  <rect x="6.0" y="4.8" width="7.8" height="9.4" rx="0.6" fill="#ffffff" stroke="#62788e" stroke-width="1"/>
  <line x1="7.6" y1="7.6" x2="12.2" y2="7.6" stroke="#3c7ec4" stroke-width="1"/>
  <line x1="7.6" y1="9.6" x2="12.2" y2="9.6" stroke="#7c98b4" stroke-width="1"/>
  <line x1="7.6" y1="11.6" x2="11.0" y2="11.6" stroke="#7c98b4" stroke-width="1"/>
</svg>
""",
        "aero7-cmd-paste.svg": """<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 16 16">
  <rect x="2.6" y="2.4" width="10.8" height="12.2" rx="1" fill="#8b5a2b" stroke="#5c3a18" stroke-width="0.9"/>
  <rect x="4.0" y="4.0" width="8.0" height="9.4" fill="#ffffff"/>
  <rect x="5.4" y="1.4" width="5.2" height="2.4" rx="0.6" fill="#c0ccd8" stroke="#607080" stroke-width="0.8"/>
  <line x1="5.4" y1="6.6" x2="10.6" y2="6.6" stroke="#7c94ac" stroke-width="1"/>
  <line x1="5.4" y1="8.8" x2="10.6" y2="8.8" stroke="#7c94ac" stroke-width="1"/>
  <line x1="5.4" y1="11.0" x2="9.4" y2="11.0" stroke="#7c94ac" stroke-width="1"/>
</svg>
""",
        "aero7-cmd-layout.svg": """<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 16 16">
  <rect x="1.5" y="2.5" width="13" height="11" rx="0.8" fill="#ffffff" stroke="#5c728a" stroke-width="1"/>
  <rect x="2.0" y="3.0" width="12" height="2.2" fill="#7aaee0"/>
  <rect x="2.0" y="5.2" width="4.4" height="7.8" fill="#469ae8"/>
</svg>
""",
        "aero7-cmd-rename.svg": """<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 16 16">
  <rect x="1.5" y="4.5" width="13" height="7" rx="0.8" fill="#ffffff" stroke="#587492" stroke-width="1"/>
  <rect x="2.5" y="5.6" width="6.2" height="4.8" fill="#489ef0" fill-opacity="0.48"/>
  <path d="M9.6 2.5 H12.4 M11.0 2.5 V13.5 M9.6 13.5 H12.4" stroke="#18324c" stroke-width="1.2" stroke-linecap="round"/>
</svg>
""",
        "aero7-cmd-delete.svg": """<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 16 16">
  <path d="M3.2 4.4 H12.8 L11.8 14.0 H4.2 Z" fill="#d8eeff" stroke="#4c78a4" stroke-width="0.95" stroke-linejoin="round"/>
  <ellipse cx="8" cy="4.4" rx="4.8" ry="1.3" fill="#ffffff" stroke="#4c78a4" stroke-width="0.9"/>
  <path d="M5.6 7.0 L10.4 11.8 M10.4 7.0 L5.6 11.8" stroke="#d8281c" stroke-width="1.6" stroke-linecap="round"/>
</svg>
""",
        "aero7-cmd-delete-x.svg": """<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 16 16">
  <defs>
    <linearGradient id="rx" x1="0" y1="0" x2="0" y2="1"><stop offset="0" stop-color="#f04a3e"/><stop offset="1" stop-color="#b8160c"/></linearGradient>
  </defs>
  <path d="M3.2 4.6L4.6 3.2 8 6.6 11.4 3.2 12.8 4.6 9.4 8 12.8 11.4 11.4 12.8 8 9.4 4.6 12.8 3.2 11.4 6.6 8Z" fill="url(#rx)" stroke="#8e0e08" stroke-width="0.6" stroke-linejoin="round"/>
</svg>
""",
        "aero7-cmd-select-all.svg": """<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 16 16">
  <rect x="1.5" y="1.5" width="13" height="13" rx="1" fill="#cce6ff" fill-opacity="0.65" stroke="#2878d0" stroke-width="1" stroke-dasharray="2.2 1.2"/>
  <rect x="3.2" y="3.2" width="4.0" height="4.0" rx="0.5" fill="#3a94e8" stroke="#185296" stroke-width="0.6"/>
  <rect x="8.8" y="3.2" width="4.0" height="4.0" rx="0.5" fill="#52b458" stroke="#206c28" stroke-width="0.6"/>
  <rect x="3.2" y="8.8" width="4.0" height="4.0" rx="0.5" fill="#e89430" stroke="#965610" stroke-width="0.6"/>
  <rect x="8.8" y="8.8" width="4.0" height="4.0" rx="0.5" fill="#3a94e8" stroke="#185296" stroke-width="0.6"/>
</svg>
""",
    }


# ---------------------------------------------------------------------------
# 7. ORCHESTRATED ICON THEME & EXTENSION ASSET GENERATOR
# ---------------------------------------------------------------------------

def generate_icon_theme_and_extension_assets(dist_root: Path, manifest: dict) -> None:
    """Write extension SVGs, complete Aero7-Glass icon theme (95+ icons), index.theme, and aliases."""
    ext_assets = dist_root / "extension" / "aero7-glass@aero7-theme" / "assets"
    ext_assets.mkdir(parents=True, exist_ok=True)
    for st in ("normal", "hover", "active"):
        _write_lf(ext_assets / f"start-orb-{st}.svg", make_start_orb_svg(st))
    _write_lf(ext_assets / "flip3d-icon.svg", make_flip3d_icon_svg())
    for fn, content in make_taskbar_tray_svgs().items():
        _write_lf(ext_assets / fn, content)

    icon_root = dist_root / "icons" / "Aero7-Glass"
    places_dir = icon_root / "scalable" / "places"
    devices_dir = icon_root / "scalable" / "devices"
    apps_dir = icon_root / "scalable" / "apps"
    mimes_dir = icon_root / "scalable" / "mimetypes"
    status_dir = icon_root / "scalable" / "status"
    actions_dir = icon_root / "scalable" / "actions"
    actions_sym = icon_root / "symbolic" / "actions"

    for d in (places_dir, devices_dir, apps_dir, mimes_dir, status_dir, actions_dir, actions_sym):
        d.mkdir(parents=True, exist_ok=True)

    icon_index = """[Icon Theme]
Name=Aero7-Glass
Comment=Razor-sharp architectural Aero7 Glass vector icon theme
Inherits=Adwaita,hicolor
Directories=scalable/places,scalable/devices,scalable/apps,scalable/mimetypes,scalable/status,scalable/actions,symbolic/actions

[scalable/places]
Size=64
MinSize=16
MaxSize=256
Context=Places
Type=Scalable

[scalable/devices]
Size=64
MinSize=16
MaxSize=256
Context=Devices
Type=Scalable

[scalable/apps]
Size=64
MinSize=16
MaxSize=256
Context=Applications
Type=Scalable

[scalable/mimetypes]
Size=64
MinSize=16
MaxSize=256
Context=MimeTypes
Type=Scalable

[scalable/status]
Size=64
MinSize=16
MaxSize=256
Context=Status
Type=Scalable

[scalable/actions]
Size=16
MinSize=16
MaxSize=64
Context=Actions
Type=Scalable

[symbolic/actions]
Size=16
MinSize=16
MaxSize=64
Context=Actions
Type=Scalable
"""
    _write_lf(icon_root / "index.theme", icon_index)

    place_files = {
        "folder.svg": make_studio_folder_svg(),
        "folder-open.svg": make_studio_folder_svg(open_style=True),
        "folder-documents.svg": make_studio_folder_svg("documents"),
        "folder-download.svg": make_studio_folder_svg("download"),
        "folder-music.svg": make_studio_folder_svg("music"),
        "folder-pictures.svg": make_studio_folder_svg("pictures"),
        "folder-videos.svg": make_studio_folder_svg("videos"),
        "folder-saved-search.svg": make_studio_folder_svg("search", blue_glass=True),
        "folder-publicshare.svg": make_studio_folder_svg("public"),
        "folder-templates.svg": make_studio_folder_svg("templates"),
        "user-home.svg": make_studio_folder_svg("home"),
        "user-desktop.svg": make_studio_computer_svg(),
        "user-trash.svg": make_studio_trash_svg(False),
        "user-trash-full.svg": make_studio_trash_svg(True),
        "network-workgroup.svg": make_studio_globe_svg("#168ae6"),
        "user-bookmarks.svg": make_favorites_star_svg(),
        "aero7-libraries.svg": make_libraries_svg(),
        "aero7-lib-documents.svg": make_lib_documents_svg(),
        "aero7-lib-pictures.svg": make_lib_pictures_svg(),
        "aero7-lib-music.svg": make_lib_music_svg(),
        "aero7-lib-videos.svg": make_lib_videos_svg(),
    }
    for fn, content in place_files.items():
        _write_lf(places_dir / fn, content)

    device_files = {
        "computer.svg": make_studio_computer_svg(),
        "drive-harddisk.svg": make_studio_hdd_svg(),
        "drive-harddisk-system.svg": make_system_hdd_svg(),
        "drive-optical.svg": make_optical_svg(),
        "drive-removable-media.svg": make_usb_svg(),
        "printer.svg": make_printer_svg(),
    }
    for fn, content in device_files.items():
        _write_lf(devices_dir / fn, content)

    app_files = {
        "system-file-manager.svg": make_studio_explorer_svg(),
        "utilities-terminal.svg": make_studio_terminal_svg(),
        "preferences-system.svg": make_studio_settings_svg(),
        "org.gnome.TextEditor.svg": make_notepad_app_svg(),
        "org.gnome.Calculator.svg": make_calculator_app_svg(),
        "web-browser.svg": make_studio_globe_svg("#1492f0"),
        "utilities-system-monitor.svg": make_studio_monitor_svg(),
        "system-software-install.svg": make_software_app_svg(),
        "accessories-screenshot.svg": make_snipping_app_svg(),
        "system-users.svg": make_cp_users_svg(),
        "preferences-desktop-wallpaper.svg": make_cp_personalization_svg(),
        "aero7-photoviewer.svg": make_photoviewer_app_svg(),
        "aero7-gadgets.svg": make_gadgets_app_svg(),
        "system-run.svg": make_run_app_svg(),
        "multimedia-player.svg": make_multimedia_player_svg(),
        "applications-graphics.svg": make_paint_app_svg(),
        "aero7-cp-security.svg": make_cp_security_svg(),
        "aero7-cp-network.svg": make_cp_network_svg(),
        "aero7-cp-hardware.svg": make_cp_hardware_svg(),
        "aero7-cp-programs.svg": make_cp_programs_svg(),
        "aero7-cp-users.svg": make_cp_users_svg(),
        "aero7-cp-appearance.svg": make_cp_appearance_svg(),
        "aero7-cp-personalization.svg": make_cp_personalization_svg(),
        "aero7-cp-clock.svg": make_cp_clock_svg(),
        "aero7-cp-ease.svg": make_cp_ease_svg(),
        "aero7-cp-system.svg": make_cp_system_svg(),
        "aero7-cp-power.svg": make_cp_power_svg(),
        "aero7-cp-sound.svg": make_cp_sound_svg(),
        "aero7-cp-display.svg": make_cp_display_svg(),
        "aero7-cp-mouse.svg": make_cp_mouse_svg(),
        "aero7-cp-printers.svg": make_cp_printers_svg(),
        "aero7-cp-bluetooth.svg": make_cp_bluetooth_svg(),
        "aero7-cp-privacy.svg": make_cp_privacy_svg(),
        "aero7-cp-timedate.svg": make_cp_timedate_svg(),
        "aero7-cp-firewall.svg": make_cp_firewall_svg(),
        "aero7-cp-fonts.svg": make_cp_fonts_svg(),
        "aero7-cp-defaults.svg": make_cp_defaults_svg(),
        "aero7-uac-shield.svg": make_uac_shield_svg(),
    }
    for fn, content in app_files.items():
        _write_lf(apps_dir / fn, content)

    mime_files = {
        "text-x-generic.svg": make_studio_doc_svg("#3c84d0", "DOC"),
        "application-pdf.svg": make_studio_doc_svg("#cc2820", "PDF"),
        "image-x-generic.svg": make_studio_doc_svg("#26984c", "IMG"),
        "audio-x-generic.svg": make_studio_doc_svg("#7044cc", "AUD"),
        "video-x-generic.svg": make_studio_doc_svg("#cc6018", "VID"),
        "application-x-archive.svg": make_studio_zip_folder_svg(),
        "text-x-script.svg": make_studio_doc_svg("#246094", "SH"),
    }
    for fn, content in mime_files.items():
        _write_lf(mimes_dir / fn, content)

    status_files = {
        "dialog-information.svg": make_status_orb_svg("#78e0ff", "#1468c8", "i"),
        "dialog-warning.svg": make_status_orb_svg("#ffe96a", "#d88a08", "!"),
        "dialog-error.svg": make_status_orb_svg("#ff887c", "#c81d14", "×"),
        "dialog-question.svg": make_status_orb_svg("#7ce6ff", "#1874d2", "?"),
    }
    for fn, content in status_files.items():
        _write_lf(status_dir / fn, content)

    for fn, content in make_explorer_action_svgs().items():
        _write_lf(actions_dir / fn, content)

    for fn, content in make_symbolic_caption_svgs().items():
        _write_lf(actions_sym / fn, content)

    cat_dirs = {
        "places": places_dir,
        "devices": devices_dir,
        "apps": apps_dir,
        "mimetypes": mimes_dir,
        "status": status_dir,
        "actions": actions_dir,
    }
    for cat, mapping in manifest.get("aliases", {}).items():
        target_dir = cat_dirs.get(cat)
        if not target_dir:
            continue
        for canonical, aliases in mapping.items():
            src = target_dir / f"{canonical}.svg"
            if not src.exists():
                continue
            svg_txt = src.read_text(encoding="utf-8")
            for alias in aliases:
                dst = target_dir / f"{alias}.svg"
                if not dst.exists():
                    _write_lf(dst, svg_txt)
