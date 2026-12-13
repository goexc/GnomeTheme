#!/usr/bin/env python3
"""
Procedural 100% original Aero7 Glass asset generator (v0.3 Razor-Sharp Architectural Aero).
Generates:
  1. 3-state luminous glass Start Orbs + Quick Launch Flip 3D glass icon (SVG)
  2. Razor-sharp architectural Aero7 SVG Icon Theme:
     - Fine 0.7px hairlines, crisp chamfered corners, hard-edged crystal specular planes
     - Crisp laminated golden folders with layered document sheets & sleek etched glyphs
     - Iconic metallic-zipper golden archive folder (.zip / .tar.gz / .rpm)
     - Faceted crystal prism Recycle Bin, ultra-thin titanium/piano-black Monitor, sharp documents
  3. Studio-grade 2560x1440 Aurora Glass Desktop & Logon Wallpapers
  4. Pure-Python binary XCursor theme (including 12-frame animated glowing turquoise Aero loading ring)
  5. Pure-Python procedural crystal-glass Freedesktop sound theme (`Aero7-Sounds`, math + struct + wave)
  6. Pure-Python original geometric / aurora glass user avatar fallbacks (`avatars/*.png`)
"""

from __future__ import annotations

import io
import json
import math
import shutil
import struct
import subprocess
import wave
import zlib
from pathlib import Path

from aero7_icons_studio import (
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


# ---------------------------------------------------------------------------
# 1. LUMINOUS 3-STATE START ORB & FLIP 3D QUICK-LAUNCH ICON (SVG)
# ---------------------------------------------------------------------------

def make_start_orb_svg(state: str) -> str:
    """
    Pixel-faithful Windows 7 Ultimate Start Orb (explorer.exe #6801 / #6805 aesthetic, 64x64 viewBox):
    - Full-bleed radiant 4-color wavy Windows flag filling ~82% of the crystal jewel sphere
    - Luminous ocean-sapphire glass backing (never flat dark/black) with vibrant turquoise lower crescent glow
    - Iconic curved frosted-white upper specular glass dome gliding across the upper half of the flag
    - Brushed silver-steel outer glass bezel + state-authentic hover halo & pressed sapphire core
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
    <radialGradient id="innerBloom" cx="50%" cy="52%" r="48%">
      <stop offset="0%" stop-color="#ffffff" stop-opacity="{flag_sat_glow}"/>
      <stop offset="100%" stop-color="#ffffff" stop-opacity="0"/>
    </radialGradient>
    <linearGradient id="bezelRing" x1="0" y1="0" x2="0" y2="1">
      <stop offset="0%" stop-color="{rim_top}" stop-opacity="0.96"/>
      <stop offset="44%" stop-color="{rim_mid}" stop-opacity="0.90"/>
      <stop offset="76%" stop-color="#224c6c" stop-opacity="0.92"/>
      <stop offset="100%" stop-color="{rim_bot}" stop-opacity="0.96"/>
    </linearGradient>
    <linearGradient id="upperDome" x1="0" y1="0" x2="0" y2="1">
      <stop offset="0%" stop-color="#ffffff" stop-opacity="{dome_op_top}"/>
      <stop offset="52%" stop-color="#eef9ff" stop-opacity="0.34"/>
      <stop offset="100%" stop-color="#cdeeff" stop-opacity="{dome_op_bot}"/>
    </linearGradient>
    <linearGradient id="topCrescent" x1="0" y1="0" x2="0" y2="1">
      <stop offset="0%" stop-color="#ffffff" stop-opacity="0.92"/>
      <stop offset="100%" stop-color="#ffffff" stop-opacity="0.0"/>
    </linearGradient>
    <!-- Authentic Windows 7 vibrant luminous flag quadrants -->
    <radialGradient id="q1" cx="72%" cy="76%" r="78%">
      <stop offset="0%" stop-color="#ff9a52"/>
      <stop offset="44%" stop-color="#f24e1c"/>
      <stop offset="86%" stop-color="#cf260a"/>
      <stop offset="100%" stop-color="#9e1804"/>
    </radialGradient>
    <radialGradient id="q2" cx="28%" cy="74%" r="78%">
      <stop offset="0%" stop-color="#c6fc66"/>
      <stop offset="46%" stop-color="#76d422"/>
      <stop offset="86%" stop-color="#3c9c10"/>
      <stop offset="100%" stop-color="#226e08"/>
    </radialGradient>
    <radialGradient id="q3" cx="72%" cy="24%" r="80%">
      <stop offset="0%" stop-color="#8ae8ff"/>
      <stop offset="44%" stop-color="#28a8f8"/>
      <stop offset="86%" stop-color="#0e6cc8"/>
      <stop offset="100%" stop-color="#084a94"/>
    </radialGradient>
    <radialGradient id="q4" cx="28%" cy="24%" r="80%">
      <stop offset="0%" stop-color="#fff888"/>
      <stop offset="44%" stop-color="#fed224"/>
      <stop offset="86%" stop-color="#ea9808"/>
      <stop offset="100%" stop-color="#ba6e04"/>
    </radialGradient>
    <filter id="flagAura" x="-22%" y="-22%" width="144%" height="144%">
      <feGaussianBlur stdDeviation="2.2" result="blur"/>
      <feMerge>
        <feMergeNode in="blur"/>
        <feMergeNode in="SourceGraphic"/>
      </feMerge>
    </filter>
  </defs>
  {outer_halo}
  <circle cx="32" cy="32.4" r="29.4" fill="#02101e" fill-opacity="0.62"/>
  <circle cx="32" cy="32" r="28.4" fill="url(#orbCore)" stroke="url(#bezelRing)" stroke-width="1.6"/>
  <g clip-path="url(#orbClip)">
    <circle cx="32" cy="32" r="27.4" fill="url(#bottomAqua)"/>
    <!-- Full-bleed glowing Windows 7 wavy 4-color flag (~82% sphere fill matching explorer.exe #6801) -->
    <g filter="url(#flagAura)" transform="translate(32.0 32.2) scale(1.24)">
      <path d="M-13.2,-2.1 C-8.8,-4.9 -4.7,-4.2 -1.2,-1.9 L-3.1,-12.5 C-6.9,-14.6 -11.3,-14.8 -15.4,-12.3 Z" fill="url(#q1)"/>
      <path d="M1.1,-1.4 C5.4,0.7 9.6,0.6 14.0,-2.0 L12.2,-12.6 C7.9,-10.2 3.8,-10.1 -0.3,-12.0 Z" fill="url(#q2)"/>
      <path d="M-15.6,1.6 C-11.2,-0.8 -7.1,-0.5 -3.1,1.7 L-1.3,12.4 C-5.5,10.5 -9.6,10.4 -13.8,12.9 Z" fill="url(#q3)"/>
      <path d="M-0.2,2.2 C4.0,4.3 8.2,4.3 12.5,2.0 L14.4,12.6 C9.8,15.0 5.6,14.8 1.4,12.6 Z" fill="url(#q4)"/>
    </g>
    <circle cx="32" cy="32" r="27.4" fill="url(#innerBloom)"/>
    <!-- Iconic Windows 7 frosted curved upper glass dome (softens upper red/green panes into crystal gloss) -->
    <path d="M 2,2 H 62 V 29.5 Q 32,37.2 2,29.5 Z" fill="url(#upperDome)"/>
    <ellipse cx="32" cy="11.5" rx="18.2" ry="6.8" fill="url(#topCrescent)"/>
    <!-- Bottom vibrant aqua reflection rim inside the glass sphere -->
    <ellipse cx="32" cy="56.0" rx="17.0" ry="6.2" fill="{aura_core}" fill-opacity="0.52"/>
  </g>
  <circle cx="32" cy="32" r="27.0" fill="none" stroke="#ffffff" stroke-opacity="0.46" stroke-width="0.9"/>
  <circle cx="32" cy="32" r="29.0" fill="none" stroke="#031222" stroke-opacity="0.68" stroke-width="0.9"/>
</svg>
'''


def make_taskbar_tray_svgs() -> dict[str, str]:
    """Open-source 1:1 Windows 7 taskbar right-side notification area SVGs (fallbacks + chevron)."""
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
# 2. RAZOR-SHARP ARCHITECTURAL AERO7 SVG ICON SUITE
# ---------------------------------------------------------------------------

def make_folder_svg(badge: str = "", open_style: bool = False, blue_glass: bool = False) -> str:
    """
    Authentic 3D isometric standing Windows 7 Ultimate Aero folder (matching design blueprint):
    - Vertical standing 3D folder angled right (~18 deg perspective), NOT flat horizontal XP boxes
    - Rear cover + emerging crisp layered document / glossy 3D emblem + open tilted front cover leaf
    - Fine 0.7px hairlines, luminous gold-amber vertical gradients, hard-edged specular rim
    """
    if blue_glass:
        b0, b1, b2, edge = "#dff6ff", "#58b8f6", "#1a6cc2", "#144e8c"
        f0, f1, f2, f3 = "#eefaff", "#8cd8ff", "#389ee8", "#1864b4"
        spine_col = "#165aa4"
    else:
        b0, b1, b2, edge = "#fff4bd", "#f3c74c", "#c88d1c", "#a37014"
        f0, f1, f2, f3 = "#fffbe0", "#ffe074", "#f5be36", "#d89618"
        spine_col = "#c28618"

    # Emerging 3D content tucked inside the open right-side folder pocket
    if badge == "documents":
        content_svg = '''
        <g>
          <polygon points="24,11 49,16 49,53 24,48" fill="#ffffff" stroke="#7c98b6" stroke-width="0.75"/>
          <polygon points="24,11 49,16 49,21 24,16" fill="#edf4fc"/>
          <line x1="28" y1="21" x2="45" y2="24.4" stroke="#2c7cd2" stroke-width="1.4"/>
          <line x1="28" y1="26" x2="45" y2="29.4" stroke="#7ea4cb" stroke-width="1.2"/>
          <line x1="28" y1="31" x2="45" y2="34.4" stroke="#7ea4cb" stroke-width="1.2"/>
          <line x1="28" y1="36" x2="41" y2="38.6" stroke="#9ab8d6" stroke-width="1.2"/>
          <line x1="28" y1="41" x2="43" y2="44.0" stroke="#9ab8d6" stroke-width="1.2"/>
        </g>'''
    elif badge == "download":
        content_svg = '''
        <g>
          <polygon points="23,13 44,17 44,50 23,46" fill="#f9fcff" stroke="#8aa6c2" stroke-width="0.65"/>
        </g>'''
    elif badge == "pictures":
        content_svg = '''
        <g>
          <polygon points="24,18 55,23.5 55,48.5 24,43" fill="#ffffff" stroke="#6486aa" stroke-width="0.85"/>
          <polygon points="26.5,20.8 52.5,25.4 52.5,45.5 26.5,40.9" fill="url(#picSky)"/>
          <polygon points="26.5,40.9 35.5,31.5 42.5,37.8 47.0,33.8 52.5,45.5" fill="#2c8e50"/>
          <polygon points="26.5,40.9 33.5,35.2 39.5,43.2" fill="#1e6f3d"/>
          <circle cx="46.0" cy="29.2" r="2.6" fill="#ffe662"/>
          <polygon points="26.5,20.8 44,23.8 34,42.2 26.5,40.9" fill="#ffffff" fill-opacity="0.22"/>
        </g>'''
    elif badge == "videos":
        content_svg = '''
        <g>
          <polygon points="27,15 53,19.5 53,53.5 27,49" fill="#182738" stroke="#0c1724" stroke-width="0.85"/>
          <polygon points="31.5,18.2 48.5,21.2 48.5,33.2 31.5,30.2" fill="url(#vidA)"/>
          <polygon points="31.5,33.8 48.5,36.8 48.5,49.0 31.5,46.0" fill="url(#vidB)"/>
          <polygon points="38,22.5 44,26.2 38,28.8" fill="#ffffff" fill-opacity="0.90"/>
          <rect x="28.3" y="18.0" width="2.0" height="2.6" fill="#dceeff"/>
          <rect x="28.3" y="23.5" width="2.0" height="2.6" fill="#dceeff"/>
          <rect x="28.3" y="29.0" width="2.0" height="2.6" fill="#dceeff"/>
          <rect x="28.3" y="34.5" width="2.0" height="2.6" fill="#dceeff"/>
          <rect x="28.3" y="40.0" width="2.0" height="2.6" fill="#dceeff"/>
          <rect x="28.3" y="45.2" width="2.0" height="2.4" fill="#dceeff"/>
          <rect x="49.7" y="21.8" width="2.0" height="2.6" fill="#dceeff"/>
          <rect x="49.7" y="27.3" width="2.0" height="2.6" fill="#dceeff"/>
          <rect x="49.7" y="32.8" width="2.0" height="2.6" fill="#dceeff"/>
          <rect x="49.7" y="38.3" width="2.0" height="2.6" fill="#dceeff"/>
          <rect x="49.7" y="43.8" width="2.0" height="2.6" fill="#dceeff"/>
          <rect x="49.7" y="49.0" width="2.0" height="2.4" fill="#dceeff"/>
        </g>'''
    else:
        content_svg = '''
        <g>
          <polygon points="22,12.5 45.5,16.8 45.5,50.5 22,46.2" fill="#f2f7fc" stroke="#8aa6c2" stroke-width="0.65"/>
          <polygon points="20.5,14.5 43.5,18.8 43.5,51.5 20.5,47.2" fill="url(#paperA)" stroke="#84a0bc" stroke-width="0.65"/>
        </g>'''

    # Floating front-right glossy 3D emblems (emerging in front of the tilted front flap)
    front_emblem_svg = ""
    if badge == "download":
        front_emblem_svg = '''
        <g>
          <polygon points="35.5,24 44.5,24 44.5,37 51.5,37 40.0,51.5 28.5,37 35.5,37"
                   fill="url(#dlGrad)" stroke="#0d4c8e" stroke-width="0.9" stroke-linejoin="miter"/>
          <polygon points="36.8,25.2 43.2,25.2 43.2,37 37.8,37" fill="#ffffff" fill-opacity="0.34"/>
        </g>'''
    elif badge == "music":
        front_emblem_svg = '''
        <g>
          <path d="M40,46.5 L40,21.5 C46,23.5 52,27 52,33.5 C52,37.2 49.5,39.5 46.8,40.8 C48.2,37.4 48.2,32.6 43.4,29.5 L43.4,47.0 Z"
                fill="url(#dlGrad)" stroke="#0e4a8c" stroke-width="0.85" stroke-linejoin="round"/>
          <ellipse cx="36.5" cy="48.2" rx="6.8" ry="4.6" transform="rotate(-20 36.5 48.2)"
                   fill="url(#dlGrad)" stroke="#0d4888" stroke-width="0.9"/>
          <ellipse cx="35.0" cy="46.8" rx="3.2" ry="1.6" transform="rotate(-20 35.0 46.8)" fill="#ffffff" fill-opacity="0.45"/>
        </g>'''
    elif badge == "home":
        front_emblem_svg = '''
        <g>
          <polygon points="41.5,26 54.5,37.5 50.5,37.5 50.5,51 32.5,51 32.5,37.5 28.5,37.5"
                   fill="url(#dlGrad)" stroke="#0c4686" stroke-width="0.9" stroke-linejoin="miter"/>
          <rect x="38.5" y="41.5" width="6.0" height="9.5" fill="#e8f6ff"/>
          <polygon points="41.5,27.4 51.8,36.4 41.5,36.4" fill="#ffffff" fill-opacity="0.30"/>
        </g>'''
    elif badge == "search":
        front_emblem_svg = '''
        <g>
          <circle cx="40" cy="36" r="8.2" fill="#eefaff" fill-opacity="0.90" stroke="#145aa8" stroke-width="2.1"/>
          <line x1="46" y1="42" x2="54" y2="50" stroke="#145aa8" stroke-width="3.0" stroke-linecap="butt"/>
          <path d="M35.5,32.5 A6,6 0 0,1 43.5,31.5" fill="none" stroke="#ffffff" stroke-width="1.5"/>
        </g>'''
    elif badge == "public":
        front_emblem_svg = '''
        <g>
          <circle cx="42" cy="32.5" r="4.5" fill="url(#dlGrad)" stroke="#0d4a8c" stroke-width="0.85"/>
          <path d="M33,50 L34.8,42 C36,39.2 48,39.2 49.2,42 L51,50 Z" fill="url(#dlGrad)" stroke="#0d4a8c" stroke-width="0.85"/>
        </g>'''

    # Front cover flap width narrows gracefully when rich content (docs/pics/videos) emerges out the right pocket
    front_right_x = 31.5 if badge in ("documents", "pictures", "videos", "music", "download") else (38.0 if open_style else 42.5)
    front_top_y = 14.2 if front_right_x < 35 else 15.8

    return f'''<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 64 64" width="64" height="64">
  <defs>
    <linearGradient id="backPlate" x1="0" y1="0" x2="1" y2="1">
      <stop offset="0%" stop-color="{b0}"/>
      <stop offset="50%" stop-color="{b1}"/>
      <stop offset="100%" stop-color="{b2}"/>
    </linearGradient>
    <linearGradient id="paperA" x1="0" y1="0" x2="0" y2="1">
      <stop offset="0%" stop-color="#ffffff"/>
      <stop offset="100%" stop-color="#dce8f4"/>
    </linearGradient>
    <linearGradient id="frontLeaf" x1="0" y1="0" x2="1" y2="1">
      <stop offset="0%" stop-color="{f0}" stop-opacity="0.99"/>
      <stop offset="34%" stop-color="{f1}" stop-opacity="0.97"/>
      <stop offset="68%" stop-color="{f2}" stop-opacity="0.98"/>
      <stop offset="100%" stop-color="{f3}" stop-opacity="1.0"/>
    </linearGradient>
    <linearGradient id="sharpCut" x1="0" y1="0" x2="1" y2="1">
      <stop offset="0%" stop-color="#ffffff" stop-opacity="0.72"/>
      <stop offset="55%" stop-color="#ffffff" stop-opacity="0.20"/>
      <stop offset="100%" stop-color="#ffffff" stop-opacity="0.0"/>
    </linearGradient>
    <linearGradient id="dlGrad" x1="0" y1="0" x2="0" y2="1">
      <stop offset="0%" stop-color="#76dcff"/>
      <stop offset="46%" stop-color="#228ce8"/>
      <stop offset="100%" stop-color="#0e52a4"/>
    </linearGradient>
    <linearGradient id="picSky" x1="0" y1="0" x2="0" y2="1">
      <stop offset="0%" stop-color="#58c2ff"/><stop offset="100%" stop-color="#d6f2ff"/>
    </linearGradient>
    <linearGradient id="vidA" x1="0" y1="0" x2="1" y2="1">
      <stop offset="0%" stop-color="#5ec4ff"/><stop offset="100%" stop-color="#1e6ec4"/>
    </linearGradient>
    <linearGradient id="vidB" x1="0" y1="0" x2="1" y2="1">
      <stop offset="0%" stop-color="#ffba5a"/><stop offset="100%" stop-color="#c45c1e"/>
    </linearGradient>
  </defs>
  <!-- Crisp subtle ground contact shadow -->
  <ellipse cx="32" cy="57.5" rx="20" ry="2.6" fill="#061424" fill-opacity="0.24"/>
  <!-- 3D Rear Standing Folder Cover (angled right with sharp top tab) -->
  <path d="M14.5,7.2 L23.5,8.8 L27.0,11.6 L47.5,15.2 C48.4,15.4 49.0,16.1 49.0,17.0 L49.0,53.2 C49.0,54.0 48.3,54.6 47.4,54.4 L14.5,48.5 Z"
        fill="url(#backPlate)" stroke="{edge}" stroke-width="0.75" stroke-linejoin="miter"/>
  <!-- Emerging 3D content inside open folder pocket -->
  {content_svg}
  <!-- Subtle dark spine crease -->
  <polygon points="13.5,8.2 15.8,8.8 15.8,49.8 13.5,48.8" fill="{spine_col}" fill-opacity="0.55"/>
  <!-- 3D Open Front Standing Folder Leaf (tilted outward toward viewer) -->
  <path d="M13.5,8.2 L{front_right_x:.1f},{front_top_y:.1f} C{front_right_x + 1.0:.1f},{front_top_y + 0.3:.1f} {front_right_x + 1.5:.1f},{front_top_y + 1.1:.1f} {front_right_x + 1.5:.1f},{front_top_y + 2.2:.1f} L{front_right_x + 1.5:.1f},55.4 C{front_right_x + 1.5:.1f},56.4 {front_right_x + 0.6:.1f},57.0 {front_right_x - 0.4:.1f},56.7 L13.5,49.2 Z"
        fill="url(#frontLeaf)" stroke="{edge}" stroke-width="0.75" stroke-linejoin="miter"/>
  <!-- Hard-edged diagonal crystal specular plane across front leaf -->
  <polygon points="14.2,9.2 {front_right_x + 0.6:.1f},{front_top_y + 1.0:.1f} {front_right_x - 4.0:.1f},46.0 14.2,39.0" fill="url(#sharpCut)"/>
  <!-- Razor-sharp 1px top & spine specular highlight lines -->
  <line x1="14.4" y1="9.2" x2="{front_right_x + 0.4:.1f}" y2="{front_top_y + 1.0:.1f}" stroke="#ffffff" stroke-opacity="0.92" stroke-width="0.95"/>
  <line x1="14.4" y1="9.2" x2="14.4" y2="48.6" stroke="#ffffff" stroke-opacity="0.72" stroke-width="0.85"/>
  <!-- Floating glossy 3D front-right emblem (if applicable) -->
  {front_emblem_svg}
</svg>
'''


def make_zip_folder_svg() -> str:
    """Iconic Windows 7 3D standing golden compressed archive folder with vertical brushed-chrome zipper."""
    teeth = []
    for i in range(11):
        y = 18.2 + i * 3.35
        x_off = -1.4 if i % 2 == 0 else 0.4
        teeth.append(f'<rect x="{37.0 + x_off:.1f}" y="{y:.1f}" width="2.3" height="1.7" fill="#f0f6fc" stroke="#526476" stroke-width="0.45"/>')
    teeth_svg = "\n  ".join(teeth)
    return f'''<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 64 64" width="64" height="64">
  <defs>
    <linearGradient id="zBack" x1="0" y1="0" x2="1" y2="1">
      <stop offset="0%" stop-color="#fff4bd"/><stop offset="50%" stop-color="#f3c74c"/><stop offset="100%" stop-color="#c68816"/>
    </linearGradient>
    <linearGradient id="zFront" x1="0" y1="0" x2="1" y2="1">
      <stop offset="0%" stop-color="#fffbe0"/><stop offset="34%" stop-color="#ffe074"/><stop offset="68%" stop-color="#f4ba32"/><stop offset="100%" stop-color="#d49014"/>
    </linearGradient>
    <linearGradient id="chrome" x1="0" y1="0" x2="1" y2="0">
      <stop offset="0%" stop-color="#f4f9ff"/><stop offset="48%" stop-color="#8a9eb2"/><stop offset="100%" stop-color="#e0eaf4"/>
    </linearGradient>
  </defs>
  <ellipse cx="32" cy="57.5" rx="20" ry="2.6" fill="#061424" fill-opacity="0.24"/>
  <!-- Rear 3D standing cover -->
  <path d="M14.5,7.2 L23.5,8.8 L27.0,11.6 L47.5,15.2 C48.4,15.4 49.0,16.1 49.0,17.0 L49.0,53.2 C49.0,54.0 48.3,54.6 47.4,54.4 L14.5,48.5 Z"
        fill="url(#zBack)" stroke="#a37014" stroke-width="0.75"/>
  <!-- Front 3D standing cover -->
  <path d="M13.5,8.2 L44.5,15.4 C45.5,15.7 46.2,16.5 46.2,17.6 L46.2,55.2 C46.2,56.2 45.3,56.8 44.3,56.5 L13.5,49.2 Z"
        fill="url(#zFront)" stroke="#a37014" stroke-width="0.75"/>
  <polygon points="14.2,9.2 45.2,16.4 38.0,46.5 14.2,40.0" fill="#ffffff" fill-opacity="0.30"/>
  <line x1="14.4" y1="9.2" x2="45.0" y2="16.3" stroke="#ffffff" stroke-opacity="0.92" stroke-width="0.95"/>
  <!-- Vertical recessed zipper channel -->
  <rect x="34.8" y="14.5" width="5.8" height="40.8" fill="#6a4e1a" fill-opacity="0.54"/>
  {teeth_svg}
  <!-- Brushed chrome metallic zipper slider & pull tab -->
  <rect x="34.0" y="10.2" width="7.4" height="8.2" rx="1.2" fill="url(#chrome)" stroke="#445668" stroke-width="0.75"/>
  <polygon points="35.0,18.2 40.4,18.2 41.8,27.8 37.7,30.2 33.6,27.8" fill="url(#chrome)" stroke="#445668" stroke-width="0.75"/>
  <rect x="36.4" y="20.6" width="2.6" height="4.8" rx="0.5" fill="#4c5e70"/>
</svg>
'''


def make_trash_svg(full: bool = False) -> str:
    """Razor-sharp faceted crystal glass Aero Recycle Bin (zero cartoon outline)."""
    papers = '''
    <g>
      <polygon points="18,22 29,12 40,21 28,31" fill="#ffffff" stroke="#8caac6" stroke-width="0.7"/>
      <polygon points="31,18 46,12 49,25 36,30" fill="#eef6ff" stroke="#82a0bc" stroke-width="0.7"/>
      <polygon points="21,31 38,25 43,39 24,42" fill="#f7fbff" stroke="#8aa8c4" stroke-width="0.7"/>
      <polygon points="25,38 41,35 43,49 24,48" fill="#ffffff" fill-opacity="0.88" stroke="#9ab6d0" stroke-width="0.6"/>
    </g>''' if full else ""
    return f'''<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 64 64" width="64" height="64">
  <defs>
    <linearGradient id="binGlass" x1="0" y1="0" x2="1" y2="0">
      <stop offset="0%" stop-color="#b4dbf8" stop-opacity="0.84"/>
      <stop offset="18%" stop-color="#ffffff" stop-opacity="0.86"/>
      <stop offset="46%" stop-color="#d6eefc" stop-opacity="0.46"/>
      <stop offset="76%" stop-color="#8ec4ec" stop-opacity="0.58"/>
      <stop offset="92%" stop-color="#e8f6ff" stop-opacity="0.82"/>
      <stop offset="100%" stop-color="#6098c8" stop-opacity="0.88"/>
    </linearGradient>
    <linearGradient id="rimMetal" x1="0" y1="0" x2="1" y2="0">
      <stop offset="0%" stop-color="#c4dff4"/>
      <stop offset="35%" stop-color="#ffffff"/>
      <stop offset="70%" stop-color="#8fb8dc"/>
      <stop offset="100%" stop-color="#d6ecfc"/>
    </linearGradient>
  </defs>
  <ellipse cx="32" cy="57.4" rx="17.5" ry="2.6" fill="#041426" fill-opacity="0.26"/>
  <!-- Inner rear glass oval -->
  <ellipse cx="32" cy="14" rx="19.5" ry="4.6" fill="#cfe9fc" fill-opacity="0.82" stroke="#5c88b0" stroke-width="0.8"/>
  {papers}
  <!-- Crystal cylinder body -->
  <path d="M12.5,14 L17.6,54.2 C18.1,56.5 24.4,57.8 32,57.8 C39.6,57.8 45.9,56.5 46.4,54.2 L51.5,14 C51.5,16.5 42.8,18.6 32,18.6 C21.2,18.6 12.5,16.5 12.5,14 Z"
        fill="url(#binGlass)" stroke="#4c7ca8" stroke-width="0.85"/>
  <!-- Razor-sharp crystal specular vertical refraction ribs -->
  <polygon points="17.5,18.2 21.5,18.6 24.5,55.0 21.0,54.6" fill="#ffffff" fill-opacity="0.58"/>
  <polygon points="24.0,18.8 26.2,18.9 28.0,55.5 26.2,55.4" fill="#ffffff" fill-opacity="0.34"/>
  <polygon points="41.8,18.4 45.2,17.8 42.4,54.6 39.4,55.0" fill="#ffffff" fill-opacity="0.44"/>
  <!-- Crisp glass base refraction ring -->
  <ellipse cx="32" cy="54.2" rx="14.2" ry="2.6" fill="none" stroke="#ffffff" stroke-opacity="0.65" stroke-width="0.9"/>
  <!-- Sharp beveled upper glass rim -->
  <ellipse cx="32" cy="14" rx="19.5" ry="4.6" fill="none" stroke="url(#rimMetal)" stroke-width="1.6"/>
  <ellipse cx="32" cy="14" rx="19.5" ry="4.6" fill="none" stroke="#4f7ea8" stroke-opacity="0.55" stroke-width="0.6"/>
</svg>
'''


def make_globe_svg(accent: str = "#1686e4") -> str:
    return f'''<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 64 64" width="64" height="64">
  <defs>
    <radialGradient id="gSphere" cx="40%" cy="32%" r="62%">
      <stop offset="0%" stop-color="#a8f4ff"/>
      <stop offset="46%" stop-color="{accent}"/>
      <stop offset="90%" stop-color="#093872"/>
      <stop offset="100%" stop-color="#041c42"/>
    </radialGradient>
    <linearGradient id="gGloss" x1="0" y1="0" x2="0" y2="1">
      <stop offset="0%" stop-color="#ffffff" stop-opacity="0.90"/>
      <stop offset="100%" stop-color="#ffffff" stop-opacity="0.0"/>
    </linearGradient>
  </defs>
  <ellipse cx="32" cy="57.2" rx="19" ry="2.6" fill="#041426" fill-opacity="0.24"/>
  <circle cx="32" cy="31" r="24" fill="url(#gSphere)" stroke="#144e8c" stroke-width="0.9"/>
  <path d="M16,22 C22,15 30,17 31,24 C29,29 22,30 18,27 Z" fill="#72f2a2" fill-opacity="0.58"/>
  <path d="M34,26 C41,22 49,26 47,36 C43,43 35,42 33,34 Z" fill="#72f2a2" fill-opacity="0.58"/>
  <ellipse cx="32" cy="31" rx="11.5" ry="24" fill="none" stroke="#ffffff" stroke-opacity="0.34" stroke-width="0.9"/>
  <ellipse cx="32" cy="31" rx="24" ry="8.5" fill="none" stroke="#ffffff" stroke-opacity="0.34" stroke-width="0.9"/>
  <ellipse cx="32" cy="18.5" rx="16.5" ry="9.2" fill="url(#gGloss)"/>
  <circle cx="32" cy="31" r="23.2" fill="none" stroke="#ffffff" stroke-opacity="0.30" stroke-width="0.7"/>
</svg>
'''


def make_computer_svg() -> str:
    """Razor-sharp slim widescreen titanium/piano-black monitor with crisp 45-deg glass reflection."""
    return '''<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 64 64" width="64" height="64">
  <defs>
    <linearGradient id="bezel" x1="0" y1="0" x2="0" y2="1">
      <stop offset="0%" stop-color="#5a6878"/>
      <stop offset="15%" stop-color="#26303c"/>
      <stop offset="85%" stop-color="#141a22"/>
      <stop offset="100%" stop-color="#384654"/>
    </linearGradient>
    <linearGradient id="screen" x1="0" y1="0" x2="1" y2="1">
      <stop offset="0%" stop-color="#6ed8ff"/>
      <stop offset="48%" stop-color="#1674dc"/>
      <stop offset="100%" stop-color="#072b62"/>
    </linearGradient>
    <linearGradient id="stand" x1="0" y1="0" x2="1" y2="0">
      <stop offset="0%" stop-color="#a8b6c4"/>
      <stop offset="45%" stop-color="#f2f6fa"/>
      <stop offset="70%" stop-color="#8796a6"/>
      <stop offset="100%" stop-color="#c6d2de"/>
    </linearGradient>
  </defs>
  <ellipse cx="32" cy="56.8" rx="20" ry="2.4" fill="#041426" fill-opacity="0.26"/>
  <rect x="27.5" y="45" width="9" height="8" fill="url(#stand)" stroke="#526272" stroke-width="0.7"/>
  <polygon points="17,53 47,53 49.5,56 14.5,56" fill="url(#stand)" stroke="#526272" stroke-width="0.75"/>
  <line x1="17.5" y1="53.6" x2="46.5" y2="53.6" stroke="#ffffff" stroke-opacity="0.85" stroke-width="0.8"/>
  <!-- Slim sharp-cornered architectural bezel -->
  <rect x="5" y="9" width="54" height="36.5" rx="2.0" fill="url(#bezel)" stroke="#121a24" stroke-width="0.9"/>
  <rect x="6" y="10" width="52" height="34.5" rx="1.4" fill="none" stroke="#ffffff" stroke-opacity="0.24" stroke-width="0.7"/>
  <rect x="8.2" y="12.2" width="47.6" height="30.0" rx="0.6" fill="url(#screen)"/>
  <!-- Aurora wave + razor-sharp 45-degree specular glass cut -->
  <path d="M8.2,35.5 C20,25 36,35 55.8,22.5 L55.8,42.2 L8.2,42.2 Z" fill="#5ce8ec" fill-opacity="0.40"/>
  <path d="M8.2,34.5 C22,25 38,31 55.8,20.5" fill="none" stroke="#ffffff" stroke-opacity="0.60" stroke-width="1.0"/>
  <polygon points="8.2,12.2 39.0,12.2 21.0,42.2 8.2,42.2" fill="#ffffff" fill-opacity="0.24"/>
  <rect x="30.5" y="43.5" width="3" height="1.2" rx="0.5" fill="#6ce6ff"/>
</svg>
'''


def make_hdd_svg() -> str:
    return '''<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 64 64" width="64" height="64">
  <defs>
    <linearGradient id="hddTop" x1="0" y1="0" x2="1" y2="1">
      <stop offset="0%" stop-color="#f6f9fc"/>
      <stop offset="55%" stop-color="#cdd8e4"/>
      <stop offset="100%" stop-color="#98a8b8"/>
    </linearGradient>
    <linearGradient id="hddFront" x1="0" y1="0" x2="0" y2="1">
      <stop offset="0%" stop-color="#8b9bac"/>
      <stop offset="50%" stop-color="#5d6c7c"/>
      <stop offset="100%" stop-color="#404d5a"/>
    </linearGradient>
  </defs>
  <ellipse cx="32" cy="54.2" rx="24" ry="3.2" fill="#041426" fill-opacity="0.24"/>
  <polygon points="13,18 51,18 58.5,38 5.5,38" fill="url(#hddTop)" stroke="#627282" stroke-width="0.85" stroke-linejoin="miter"/>
  <line x1="13.5" y1="18.8" x2="50.5" y2="18.8" stroke="#ffffff" stroke-opacity="0.9" stroke-width="0.8"/>
  <rect x="5.5" y="38" width="53" height="12" rx="1.2" fill="url(#hddFront)" stroke="#384452" stroke-width="0.85"/>
  <rect x="10.5" y="42" width="29" height="4.2" rx="0.8" fill="#18222c"/>
  <rect x="11" y="42.5" width="18" height="3.2" rx="0.5" fill="#22a6f8"/>
  <circle cx="51.5" cy="44" r="2.0" fill="#46f568" stroke="#ffffff" stroke-width="0.5"/>
</svg>
'''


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


def make_explorer_app_svg() -> str:
    """Razor-sharp Windows 7 Explorer: crisp golden folder inside translucent chamfered blue crystal rack."""
    return '''<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 64 64" width="64" height="64">
  <defs>
    <linearGradient id="holder" x1="0" y1="0" x2="0" y2="1">
      <stop offset="0%" stop-color="#dcf4ff" stop-opacity="0.92"/>
      <stop offset="46%" stop-color="#6ac0f6" stop-opacity="0.86"/>
      <stop offset="50%" stop-color="#2c8ae0" stop-opacity="0.90"/>
      <stop offset="100%" stop-color="#1864b8" stop-opacity="0.96"/>
    </linearGradient>
    <linearGradient id="goldF" x1="0" y1="0" x2="0" y2="1">
      <stop offset="0%" stop-color="#fff4b8"/>
      <stop offset="50%" stop-color="#f7c438"/>
      <stop offset="100%" stop-color="#d28d12"/>
    </linearGradient>
  </defs>
  <ellipse cx="32" cy="57.6" rx="23" ry="2.4" fill="#041426" fill-opacity="0.24"/>
  <path d="M11,10.5 L25,10.5 L29,15.5 L53,15.5 L53,48 L11,48 Z" fill="url(#goldF)" stroke="#a46e0e" stroke-width="0.8"/>
  <rect x="13.5" y="18" width="37" height="22" fill="#ffffff" stroke="#9cb4cc" stroke-width="0.7"/>
  <!-- Architectural chamfered blue glass rack -->
  <path d="M5.5,25.5 L18.5,25.5 L23.5,32.5 L40.5,32.5 L45.5,25.5 L58.5,25.5 L55.5,55.2 C55.4,56.2 54.6,56.8 53.5,56.8 L10.5,56.8 C9.4,56.8 8.6,56.2 8.5,55.2 Z"
        fill="url(#holder)" stroke="#14508c" stroke-width="0.9" stroke-linejoin="miter"/>
  <polygon points="7,26.5 18,26.5 23,33.5 34,33.5 22,56 10,56" fill="#ffffff" fill-opacity="0.28"/>
  <line x1="7" y1="26.5" x2="18" y2="26.5" stroke="#ffffff" stroke-opacity="0.92" stroke-width="1.0"/>
  <line x1="46" y1="26.5" x2="57" y2="26.5" stroke="#ffffff" stroke-opacity="0.92" stroke-width="1.0"/>
</svg>
'''


def make_terminal_app_svg() -> str:
    return '''<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 64 64" width="64" height="64">
  <defs>
    <linearGradient id="winBar" x1="0" y1="0" x2="0" y2="1">
      <stop offset="0%" stop-color="#dcf2ff"/>
      <stop offset="48%" stop-color="#76b8ec"/>
      <stop offset="100%" stop-color="#9ad0f8"/>
    </linearGradient>
  </defs>
  <rect x="6" y="10" width="52" height="44" rx="2.5" fill="url(#winBar)" stroke="#1c4a78" stroke-width="0.9"/>
  <rect x="7" y="11" width="50" height="42" rx="1.8" fill="none" stroke="#ffffff" stroke-opacity="0.72" stroke-width="0.7"/>
  <rect x="9.5" y="20.5" width="45" height="30" rx="0.8" fill="#0d1520" stroke="#183654" stroke-width="0.8"/>
  <rect x="44" y="11.5" width="10" height="5.5" rx="0.8" fill="#dc3e32"/>
  <polygon points="9.5,20.5 34,20.5 21,50.5 9.5,50.5" fill="#ffffff" fill-opacity="0.08"/>
  <text x="14.5" y="38.5" fill="#82ecff" font-family="monospace" font-size="14" font-weight="bold">&gt;_</text>
</svg>
'''


def make_settings_app_svg() -> str:
    return '''<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 64 64" width="64" height="64">
  <defs>
    <linearGradient id="cpFrame" x1="0" y1="0" x2="0" y2="1">
      <stop offset="0%" stop-color="#dcf2ff"/>
      <stop offset="48%" stop-color="#6cb4ea"/>
      <stop offset="100%" stop-color="#367ec2"/>
    </linearGradient>
  </defs>
  <rect x="6" y="10" width="52" height="44" rx="2.5" fill="url(#cpFrame)" stroke="#184a7a" stroke-width="0.9"/>
  <rect x="9.5" y="19.5" width="45" height="31" rx="1" fill="#ffffff" stroke="#5c8ab6" stroke-width="0.7"/>
  <line x1="15" y1="29" x2="36" y2="29" stroke="#8cb2d8" stroke-width="2.4"/>
  <rect x="25" y="25.5" width="5" height="7" rx="1" fill="#1e80dc" stroke="#ffffff" stroke-width="0.8"/>
  <line x1="15" y1="39.5" x2="36" y2="39.5" stroke="#8cb2d8" stroke-width="2.4"/>
  <rect x="19" y="36" width="5" height="7" rx="1" fill="#20b442" stroke="#ffffff" stroke-width="0.8"/>
  <circle cx="44.5" cy="35" r="6.8" fill="#2082da" stroke="#145496" stroke-width="0.9"/>
  <circle cx="44.5" cy="35" r="2.6" fill="#ffffff"/>
</svg>
'''


def make_monitor_app_svg() -> str:
    return '''<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 64 64" width="64" height="64">
  <rect x="6" y="10" width="52" height="44" rx="2.5" fill="#88c2f0" stroke="#1c4a78" stroke-width="0.9"/>
  <rect x="9.5" y="19" width="45" height="31.5" rx="0.8" fill="#0a1e16" stroke="#1a4232" stroke-width="0.8"/>
  <polyline points="11.5,42 19,40 25.5,27 32,44 39,24 46,37 52.5,31" fill="none" stroke="#42f870" stroke-width="2.0" stroke-linejoin="miter"/>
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


def make_doc_svg(accent: str, label: str) -> str:
    """Razor-sharp porcelain Aero document page with crisp dog-ear fold & glassy ribbon tag."""
    return f'''<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 64 64" width="64" height="64">
  <defs>
    <linearGradient id="sheet" x1="0" y1="0" x2="0" y2="1">
      <stop offset="0%" stop-color="#ffffff"/>
      <stop offset="100%" stop-color="#e8f0f8"/>
    </linearGradient>
    <linearGradient id="fold" x1="0" y1="1" x2="1" y2="0">
      <stop offset="0%" stop-color="#ffffff"/>
      <stop offset="100%" stop-color="#c2d6ea"/>
    </linearGradient>
  </defs>
  <rect x="13" y="56" width="38" height="2.4" rx="1.2" fill="#041426" fill-opacity="0.20"/>
  <polygon points="11.5,6.5 40.5,6.5 52.5,18.5 52.5,57.5 11.5,57.5" fill="url(#sheet)" stroke="#7c96b2" stroke-width="0.85" stroke-linejoin="miter"/>
  <!-- Crisp dog-ear fold shadow & corner -->
  <polygon points="39.5,18.5 52.5,18.5 52.5,21.5 39.5,20.5" fill="#0c2642" fill-opacity="0.12"/>
  <polygon points="40.5,6.5 40.5,18.5 52.5,18.5" fill="url(#fold)" stroke="#7c96b2" stroke-width="0.75" stroke-linejoin="miter"/>
  <!-- Fine crisp document lines -->
  <rect x="17" y="21" width="18" height="2" fill="#adc4dc"/>
  <rect x="17" y="26.5" width="30" height="1.8" fill="#c0d4e8"/>
  <rect x="17" y="31.5" width="26" height="1.8" fill="#c8daec"/>
  <!-- Sleek glassy jewel-cut type ribbon -->
  <rect x="14.5" y="39.5" width="35" height="12.5" rx="1.4" fill="{accent}"/>
  <rect x="14.5" y="39.5" width="35" height="6.0" rx="1.2" fill="#ffffff" fill-opacity="0.24"/>
  <text x="32" y="48.8" text-anchor="middle" fill="#ffffff" font-family="sans-serif" font-size="8.2" font-weight="bold" letter-spacing="0.6">{label}</text>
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
# 3. STUDIO-GRADE 2560x1440 AURORA GLASS WALLPAPERS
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
# 4. PURE-PYTHON BINARY XCURSOR COMPILER (12-FRAME ANIMATED AERO RING)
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
        best = min(best, _dist_seg(px, py, x1, y1, x2, y2))
    return best


def _draw_aero_polygon(buf: list[int], size: int, poly: list[tuple[float, float]]) -> None:
    s = size / 32.0
    for y in range(size):
        for x in range(size):
            px, py = x - 1.4 * s, y - 1.8 * s
            if _point_in_poly(px, py, poly):
                _blend_pixel(buf, size, size, x, y, 0, 12, 28, 72)
            else:
                d = _dist_poly_edge(px, py, poly)
                if d < 1.8 * s:
                    _blend_pixel(buf, size, size, x, y, 0, 12, 28, int(60 * (1.0 - d / (1.8 * s))))
    for y in range(size):
        for x in range(size):
            px, py = x + 0.5, y + 0.5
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
            best = min(best, _dist_seg(px, py, x1, y1, x2, y2))
        return best

    for y in range(size):
        for x in range(size):
            ds = _q_dist(x + 0.5 - 1.1 * s, y + 0.5 - 1.4 * s)
            if ds < 2.9 * s:
                alpha = int(78 * max(0.0, min(1.0, (2.9 * s - ds) / (1.5 * s))))
                _blend_pixel(buf, size, size, x, y, 0, 14, 34, alpha)

    for y in range(size):
        for x in range(size):
            px, py = x + 0.5, y + 0.5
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

    for y in range(size):
        for x in range(size):
            px, py = x - 1.3 * s, y - 1.7 * s
            if _point_in_poly(px, py, poly):
                _blend_pixel(buf, size, size, x, y, 0, 12, 28, 72)
            else:
                d = _dist_poly_edge(px, py, poly)
                if d < 1.8 * s:
                    _blend_pixel(buf, size, size, x, y, 0, 12, 28, int(58 * (1.0 - d / (1.8 * s))))

    for y in range(size):
        for x in range(size):
            px, py = x + 0.5, y + 0.5
            inside = _point_in_poly(px, py, poly)
            d = _dist_poly_edge(px, py, poly)
            if inside:
                dx = (px - ox) / s
                dy = (py - oy) / s
                u = (dx + dy) * inv_sqrt2
                v = (dy - dx) * inv_sqrt2
                if u < 3.4:
                    if v < 0.0:
                        r, g, b = 74, 86, 104
                    else:
                        r, g, b = 34, 42, 54
                elif u < 7.4:
                    if v < -0.4:
                        r, g, b = 248, 228, 190
                    else:
                        r, g, b = 216, 182, 134
                elif u < 22.6:
                    if v < -1.0:
                        r, g, b = 252, 254, 255
                    elif v <= 1.0:
                        r, g, b = 212, 236, 252
                    else:
                        r, g, b = 152, 194, 228
                elif u < 25.0:
                    if v < 0.0:
                        r, g, b = 204, 218, 232
                    else:
                        r, g, b = 136, 154, 174
                else:
                    if v < 0.0:
                        r, g, b = 240, 148, 156
                    else:
                        r, g, b = 198, 96, 108
                _blend_pixel(buf, size, size, x, y, r, g, b, 255)
                if abs(u - 7.4) < 0.45 or abs(u - 22.6) < 0.45 or abs(u - 25.0) < 0.45:
                    _blend_pixel(buf, size, size, x, y, 42, 60, 82, 135)
            if d < 1.18 * s:
                cov = max(0.0, min(1.0, (1.18 * s - d) / (0.8 * s)))
                _blend_pixel(buf, size, size, x, y, 18, 28, 42, int(245 * cov))

    return buf, max(1, int(round(4 * s))), max(1, int(round(4 * s)))


def _draw_aero_ring(buf: list[int], size: int, cx: float, cy: float, r_outer: float, r_inner: float, phase: float) -> None:
    for y in range(size):
        for x in range(size):
            dx = (x + 0.5) - cx
            dy = (y + 0.5) - cy
            dist = math.hypot(dx, dy)
            if r_inner - 1.2 <= dist <= r_outer + 1.5:
                ang = (math.atan2(dy, dx) - phase) % (2.0 * math.pi)
                arc = math.exp(-((ang / 1.55) ** 2))
                ring_edge = 1.0
                if dist < r_inner:
                    ring_edge = max(0.0, 1.0 - (r_inner - dist) / 1.2)
                elif dist > r_outer:
                    ring_edge = max(0.0, 1.0 - (dist - r_outer) / 1.5)
                _blend_pixel(
                    buf, size, size, x, y,
                    int(28 + 200 * arc),
                    int(172 + 83 * arc),
                    int(228 + 27 * arc),
                    int((105 + 150 * arc) * ring_edge),
                )


def _render_simple_glyph(size: int, kind: str) -> tuple[list[int], int, int]:
    buf = [0] * (size * size)
    cx = cy = size // 2
    if kind == "xterm":
        for y in range(4, size - 4):
            _blend_pixel(buf, size, size, cx, y, 255, 255, 255, 255)
            _blend_pixel(buf, size, size, cx - 1, y, 20, 32, 48, 230)
            _blend_pixel(buf, size, size, cx + 1, y, 20, 32, 48, 230)
        for dx in range(-4, 5):
            for y in (4, size - 5):
                _blend_pixel(buf, size, size, cx + dx, y, 20, 32, 48, 240)
                _blend_pixel(buf, size, size, cx + dx, y + (1 if y == 4 else -1), 255, 255, 255, 230)
        return buf, cx, cy
    if kind == "hand2":
        buf = _render_aero_arrow(size)
        for y in range(10):
            for x in range(10):
                d = math.hypot(x - 4, y - 3)
                if d < 5:
                    _blend_pixel(buf, size, size, x, y, 100, 210, 255, int(90 * (1 - d / 5)))
        return buf, 3, 2
    if kind == "crosshair":
        for i in range(4, size - 4):
            if abs(i - cx) > 2:
                _blend_pixel(buf, size, size, i, cy, 20, 32, 48, 255)
                _blend_pixel(buf, size, size, i, cy - 1, 255, 255, 255, 220)
                _blend_pixel(buf, size, size, cx, i, 20, 32, 48, 255)
                _blend_pixel(buf, size, size, cx - 1, i, 255, 255, 255, 220)
        return buf, cx, cy
    if kind == "not-allowed":
        for y in range(size):
            for x in range(size):
                dx, dy = x - cx, y - cy
                d = math.hypot(dx, dy)
                if 7.5 <= d <= 11.5 or (d < 7.5 and abs(dx - dy) < 1.8):
                    _blend_pixel(buf, size, size, x, y, 224, 44, 34, 245)
        return buf, cx, cy
    for i in range(5, size - 5):
        if kind in ("sb_h_double_arrow", "fleur"):
            _blend_pixel(buf, size, size, i, cy, 255, 255, 255, 255)
            _blend_pixel(buf, size, size, i, cy - 1, 18, 30, 44, 245)
            _blend_pixel(buf, size, size, i, cy + 1, 18, 30, 44, 245)
        if kind in ("sb_v_double_arrow", "fleur"):
            _blend_pixel(buf, size, size, cx, i, 255, 255, 255, 255)
            _blend_pixel(buf, size, size, cx - 1, i, 18, 30, 44, 245)
            _blend_pixel(buf, size, size, cx + 1, i, 18, 30, 44, 245)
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


def generate_cursor_theme(out_dir: Path, manifest: dict) -> None:
    cursors_dir = out_dir / "cursors"
    cursors_dir.mkdir(parents=True, exist_ok=True)
    (out_dir / "index.theme").write_text(
        "[Icon Theme]\nName=Aero7-Cursors\nComment=Glossy Aero7 Glass XCursor theme with animated turquoise loading ring\n",
        encoding="utf-8",
        newline="\n",
    )
    arrow_px = _render_aero_arrow(32)
    write_xcursor(cursors_dir / "left_ptr", [(32, 32, 32, 3, 2, 0, arrow_px)])

    watch_frames = []
    for f in range(12):
        buf = [0] * (32 * 32)
        _draw_aero_ring(buf, 32, 16.0, 16.0, 12.0, 7.6, (f / 12.0) * 2.0 * math.pi)
        watch_frames.append((32, 32, 32, 16, 16, 65, buf))
    write_xcursor(cursors_dir / "watch", watch_frames)

    progress_frames = []
    for f in range(12):
        buf = list(arrow_px)
        _draw_aero_ring(buf, 32, 23.0, 23.0, 7.2, 4.3, (f / 12.0) * 2.0 * math.pi)
        progress_frames.append((32, 32, 32, 3, 2, 65, buf))
    write_xcursor(cursors_dir / "left_ptr_watch", progress_frames)

    for kind in ("hand2", "xterm", "sb_h_double_arrow", "sb_v_double_arrow", "fleur", "crosshair", "not-allowed"):
        px, hx, hy = _render_simple_glyph(32, kind)
        write_xcursor(cursors_dir / kind, [(32, 32, 32, hx, hy, 0, px)])

    extra_cursors = {
        "nwse-resize": _render_diag_double_arrow(32, mirror_x=False),
        "nesw-resize": _render_diag_double_arrow(32, mirror_x=True),
        "help": _render_help_cursor(32),
        "up_arrow": _render_up_arrow(32),
        "pencil": _render_pencil_cursor(32),
    }
    for kind, (px, hx, hy) in extra_cursors.items():
        write_xcursor(cursors_dir / kind, [(32, 32, 32, hx, hy, 0, px)])

    for canonical, aliases in manifest.get("cursor_aliases", {}).items():
        src = cursors_dir / canonical
        if not src.exists():
            continue
        data = src.read_bytes()
        for alias in aliases:
            dst = cursors_dir / alias
            if not dst.exists():
                dst.write_bytes(data)


# ---------------------------------------------------------------------------
# 5. PURE-PYTHON CRYSTAL-GLASS SOUND THEME (M3.1 OPEN-SOURCE FALLBACK)
# ---------------------------------------------------------------------------

SOUND_SAMPLE_RATE = 22050


def _write_lf(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(text.replace("\r\n", "\n").encode("utf-8"))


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

# Core events customized by the 6 additional Aero theme sound schemes (mirrors Win7 Media/<Scheme>)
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

# Distinct acoustic synthesis profiles for the 6 additional open-source sound schemes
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

_PENTATONIC_SEMITONES: tuple[int, ...] = (2, 4, 6, 9, 11)  # D major pentatonic (D, E, F#, A, B)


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
        # Serene Aurora Glass startup chime (D major 9 crystal harp arpeggio + airy low pad)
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
        # Desktop login: bright ascending sunlit crystal triad (G5 -> B5 -> D6)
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
        # Desktop logout: calm descending crystal resolve (D6 -> B5 -> G5)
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
        # System shutdown: warm twilight 4-note descent (E5 -> D5 -> B4 -> G4 + soft G3)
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
        # Pure crystal droplet ding (bell + volume feedback)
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
        # Soft glass bubble (dialog-information)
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
        # Inquisitive crystal fifth (dialog-question)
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
        # Warm amber double-chime (dialog-warning)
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
        # Firm resonant low ruby stop (dialog-error)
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
        # Sparkling notification triplet (message / instant / email)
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
        # Airy crystal/paper sweep + light release tick (trash-empty)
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
        # Crisp ascending connect fifth (device-added + power-plug)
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
        # Crisp descending disconnect fifth (device-removed + power-unplug)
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
        # Calm two-beat low-power chime (battery-low)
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
        # Urgent 3-pulse low-power alert (battery-caution)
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
        # Downward glass glide (window-minimized)
        (
            "window-minimized",
            (),
            0.20,
            [
                {"start_s": 0.00, "dur_s": 0.20, "freq": 880.00, "pitch_end": 523.25, "amp": 0.30, "pan": 0.0, "decay_s": 0.09, "shimmer": 0.18, "glass_ping": 0.06, "attack_s": 0.006},
            ],
            None,
        ),
        # Upward glass bloom (window-unminimized)
        (
            "window-unminimized",
            (),
            0.20,
            [
                {"start_s": 0.00, "dur_s": 0.20, "freq": 523.25, "pitch_end": 880.00, "amp": 0.30, "pan": 0.0, "decay_s": 0.10, "shimmer": 0.20, "glass_ping": 0.07, "attack_s": 0.006},
            ],
            None,
        ),
        # Elevated translucent crystal guard chime (window-attention / UAC)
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
        # Task complete sparkling arpeggio (complete + complete-print)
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
        # Micro crisp glass click (button-pressed + screen-capture)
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
        # Soft rounded glass menu pip (menu-click)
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


# ---------------------------------------------------------------------------
# 6. PURE-PYTHON GEOMETRIC / AURORA GLASS FALLBACK AVATARS (M3.2 OPEN-SOURCE)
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

            # 1. Luminous diagonal aurora glass backdrop
            gt = max(0.0, min(1.0, 0.62 * ty + 0.38 * tx))
            r = bg_top[0] + (bg_bot[0] - bg_top[0]) * gt
            g = bg_top[1] + (bg_bot[1] - bg_top[1]) * gt
            b = bg_top[2] + (bg_bot[2] - bg_top[2]) * gt

            # Soft upper-left crystal illumination bloom
            dx0 = u + 0.36
            dy0 = v + 0.42
            bloom = math.exp(-(dx0 * dx0 + dy0 * dy0) * 1.45) * 0.42
            r += (aurora[0] * 0.55 + 255.0 * 0.45 - r) * bloom
            g += (aurora[1] * 0.55 + 255.0 * 0.45 - g) * bloom
            b += (aurora[2] * 0.55 + 255.0 * 0.45 - b) * bloom

            # Flowing sinusoidal aurora glass ribbon
            rib_y = 0.22 * math.sin(2.4 * u + phase) - 0.16 * u
            rib_d = v - rib_y
            rib = math.exp(-(rib_d * rib_d) * 14.0) * 0.44
            rib_core = math.exp(-(rib_d * rib_d) * 85.0) * 0.22
            r += (aurora[0] - r) * rib + (255.0 - r) * rib_core
            g += (aurora[1] - g) * rib + (255.0 - g) * rib_core
            b += (aurora[2] - b) * rib + (255.0 - b) * rib_core

            # 2. Anti-aliased geometric crystal centerpiece emblem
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
                # Smooth anti-aliased 3-plane isometric cube-in-hex crystal facets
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

            # 3. Signature Aero 7 upper glass dome specular sheen
            dome_curve = -0.06 + 0.18 * (u * u)
            dome = (1.0 - _smoothstep(-0.05, 0.06, v - dome_curve)) * (0.30 - 0.16 * ty)
            if dome > 0.0:
                r += (255.0 - r) * dome
                g += (255.0 - g) * dome
                b += (255.0 - b) * dome

            # 4. Crisp 1px outer dark edge + 2px luminous inner crystal highlight rim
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
# 6b. PURE-PYTHON TRANSPARENT LOCKSCREEN BRAND WATERMARK (438x63 RGBA PNG)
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

    # 1. Luminous 4-pane waving glass emblem on the left (horizontally balanced with "Aero7 Glass")
    em_cx = 114.0
    em_cy = 31.5
    pane_specs = (
        # (u_min, u_max, v_min, v_max, color_top, color_bot)
        (-21.0, -1.6, -18.5, -1.5, (255.0, 128.0, 68.0), (218.0, 48.0, 24.0)),   # Vermilion glass
        (1.6, 21.0, -18.5, -1.5, (164.0, 232.0, 68.0), (88.0, 168.0, 24.0)),     # Emerald glass
        (-21.0, -1.6, 1.5, 18.5, (86.0, 212.0, 255.0), (18.0, 118.0, 214.0)),    # Sapphire glass
        (1.6, 21.0, 1.5, 18.5, (255.0, 224.0, 86.0), (236.0, 152.0, 16.0)),      # Solar amber glass
    )

    def _pane_sdf(lx: float, ly: float, u0: float, u1: float, v0: float, v1: float) -> tuple[float, float, float]:
        # Gently slanted waving glass coordinates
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
        # Local normalized coordinates inside the pane [0..1]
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
            # Soft emblem drop shadow first
            sh_best = 999.0
            for u0, u1, v0, v1, _ct, _cb in pane_specs:
                sd, _, _ = _pane_sdf(lx - 1.4, ly - 2.0, u0, u1, v0, v1)
                if sd < sh_best:
                    sh_best = sd
            if sh_best < 3.4:
                sh_cov = _smoothstep(3.4, -0.6, sh_best) * 0.40
                _blend_rgba_over(buf_r, buf_g, buf_b, buf_a, row_off + x, 6.0, 22.0, 52.0, sh_cov)

            # Foreground luminous glass panes (2x2 supersampled coverage)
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
                # Upper crystal gloss specular + inner rim bevel
                spec = _smoothstep(0.55, 0.0, nv) * 0.36
                rim = _smoothstep(-2.4, -0.3, d_center) * 0.24
                pr = min(255.0, pr + (255.0 - pr) * (spec + rim))
                pg = min(255.0, pg + (255.0 - pg) * (spec + rim))
                pb = min(255.0, pb + (255.0 - pb) * (spec + rim))
                _blend_rgba_over(buf_r, buf_g, buf_b, buf_a, row_off + x, pr, pg, pb, cov * 0.96)

    # 2. Crisp pure-white vector SDF typography: "Aero7" (bold-regular) + "Glass" (refined light)
    # Build positioned segment batches: (x1, y1, x2, y2, radius, alpha_peak)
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

    # Compute overall text bounding box for fast per-pixel analytical SDF evaluation
    tx0 = max(0, int(min(min(s[0], s[2]) for s in stroke_items) - 6))
    tx1 = min(width, int(max(max(s[0], s[2]) for s in stroke_items) + 8))
    ty0 = max(0, int(min(min(s[1], s[3]) for s in stroke_items) - 6))
    ty1 = min(height, int(max(max(s[1], s[3]) for s in stroke_items) + 8))

    # Precompute segment bounding boxes to skip distant strokes cleanly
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


# ---------------------------------------------------------------------------
# 6c. PURE-PYTHON OPEN-SOURCE WIN7 LOGONUI / AUTHUI VECTOR SUITE (M11.1)
# ---------------------------------------------------------------------------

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
        # Blue crystal plates (authui #12259..12263)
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
        # Light silver-blue glass plates (authui #12264..12268)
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
        # Ruby-red power split plates (authui #12303..12306 & #12292..12295)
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
    # 5 white radial wedge segments sweeping clockwise from ~245 deg down to ~50 deg + clockwise arrows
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
    Generate all 30 pure open-source Win7 LogonUI SVG fallback assets into `dist/logon/`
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


# ---------------------------------------------------------------------------
# 7. MAIN ENTRYPOINT
# ---------------------------------------------------------------------------

def make_explorer_action_svgs() -> dict[str, str]:
    """Open-source Win7-style fallback SVGs for Explorer address-bar & command-bar icons."""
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
        "aero7-cmd-delete-x.svg": """<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 16 16">
  <defs>
    <linearGradient id="rx" x1="0" y1="0" x2="0" y2="1"><stop offset="0" stop-color="#f04a3e"/><stop offset="1" stop-color="#b8160c"/></linearGradient>
  </defs>
  <path d="M3.2 4.6L4.6 3.2 8 6.6 11.4 3.2 12.8 4.6 9.4 8 12.8 11.4 11.4 12.8 8 9.4 4.6 12.8 3.2 11.4 6.6 8Z" fill="url(#rx)" stroke="#8e0e08" stroke-width="0.6" stroke-linejoin="round"/>
</svg>
""",
    }


def generate_all_assets(dist_root: Path, manifest_path: Path, *, rasterize_wallpapers: bool = True) -> None:
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))

    ext_assets = dist_root / "extension" / "aero7-glass@aero7-theme" / "assets"
    ext_assets.mkdir(parents=True, exist_ok=True)
    for st in ("normal", "hover", "active"):
        (ext_assets / f"start-orb-{st}.svg").write_text(make_start_orb_svg(st), encoding="utf-8", newline="\n")
    (ext_assets / "flip3d-icon.svg").write_text(make_flip3d_icon_svg(), encoding="utf-8", newline="\n")
    for fn, content in make_taskbar_tray_svgs().items():
        (ext_assets / fn).write_text(content, encoding="utf-8", newline="\n")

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
    (icon_root / "index.theme").write_text(icon_index, encoding="utf-8", newline="\n")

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
    }
    for fn, content in place_files.items():
        (places_dir / fn).write_text(content, encoding="utf-8", newline="\n")

    device_files = {
        "computer.svg": make_studio_computer_svg(),
        "drive-harddisk.svg": make_studio_hdd_svg(),
        "drive-optical.svg": make_optical_svg(),
        "drive-removable-media.svg": make_usb_svg(),
        "printer.svg": make_printer_svg(),
    }
    for fn, content in device_files.items():
        (devices_dir / fn).write_text(content, encoding="utf-8", newline="\n")

    app_files = {
        "system-file-manager.svg": make_studio_explorer_svg(),
        "utilities-terminal.svg": make_studio_terminal_svg(),
        "preferences-system.svg": make_studio_settings_svg(),
        "org.gnome.TextEditor.svg": make_notepad_app_svg(),
        "org.gnome.Calculator.svg": make_calculator_app_svg(),
        "web-browser.svg": make_studio_globe_svg("#1492f0"),
        "utilities-system-monitor.svg": make_studio_monitor_svg(),
        "system-software-install.svg": make_software_app_svg(),
        "accessories-screenshot.svg": make_studio_computer_svg(),
        "system-users.svg": make_status_orb_svg("#76dcff", "#1c72c8", "U"),
        "preferences-desktop-wallpaper.svg": make_studio_computer_svg(),
    }
    for fn, content in app_files.items():
        (apps_dir / fn).write_text(content, encoding="utf-8", newline="\n")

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
        (mimes_dir / fn).write_text(content, encoding="utf-8", newline="\n")

    status_files = {
        "dialog-information.svg": make_status_orb_svg("#78e0ff", "#1468c8", "i"),
        "dialog-warning.svg": make_status_orb_svg("#ffe96a", "#d88a08", "!"),
        "dialog-error.svg": make_status_orb_svg("#ff887c", "#c81d14", "×"),
        "dialog-question.svg": make_status_orb_svg("#7ce6ff", "#1874d2", "?"),
    }
    for fn, content in status_files.items():
        (status_dir / fn).write_text(content, encoding="utf-8", newline="\n")

    for fn, content in make_explorer_action_svgs().items():
        (actions_dir / fn).write_text(content, encoding="utf-8", newline="\n")

    for fn, content in make_symbolic_caption_svgs().items():
        (actions_sym / fn).write_text(content, encoding="utf-8", newline="\n")

    # Procedural SVG fallbacks for dedicated Aero7 app icons (auto-cleared when native BYOA PNG overrides exist)
    for app_stem, fallback_src in (
        ("aero7-photoviewer", mimes_dir / "image-x-generic.svg"),
        ("aero7-gadgets", apps_dir / "preferences-desktop-wallpaper.svg"),
        ("system-run", apps_dir / "utilities-terminal.svg"),
    ):
        dst_svg = apps_dir / f"{app_stem}.svg"
        if not dst_svg.exists() and fallback_src.exists():
            dst_svg.write_text(fallback_src.read_text(encoding="utf-8"), encoding="utf-8", newline="\n")

    cat_dirs = {
        "places": places_dir,
        "devices": devices_dir,
        "apps": apps_dir,
        "mimetypes": mimes_dir,
        "status": status_dir,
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
                    dst.write_text(svg_txt, encoding="utf-8", newline="\n")

    wall_dir = dist_root / "wallpapers"
    wall_dir.mkdir(parents=True, exist_ok=True)
    desk_svg = wall_dir / "aero7-desktop.svg"
    logon_svg = wall_dir / "aero7-logon.svg"
    desk_svg.write_text(make_desktop_wallpaper_svg(), encoding="utf-8", newline="\n")
    logon_svg.write_text(make_logon_wallpaper_svg(), encoding="utf-8", newline="\n")
    generate_theme_wallpapers(wall_dir)
    generate_logon_brand_png(wall_dir)

    rsvg = shutil.which("rsvg-convert") if rasterize_wallpapers else None
    if rsvg:
        subprocess.run([rsvg, "-w", "2560", "-h", "1440", str(desk_svg), "-o", str(wall_dir / "aero7-desktop.png")], check=True)
        subprocess.run([rsvg, "-w", "2560", "-h", "1440", str(logon_svg), "-o", str(wall_dir / "aero7-logon.png")], check=True)

    generate_cursor_theme(dist_root / "cursors" / "Aero7-Cursors", manifest)
    generate_sound_theme(dist_root / "sounds" / "Aero7-Sounds")
    generate_theme_sound_schemes(dist_root / "sounds")
    generate_fallback_avatars(dist_root / "avatars")
    generate_logon_assets(dist_root)


if __name__ == "__main__":
    repo = Path(__file__).resolve().parents[2]
    generate_all_assets(repo / "dist", repo / "src" / "assets" / "icon-manifest.json")
    print("[Aero7-Glass] Procedural assets (v0.3 sharp) generated successfully.")
