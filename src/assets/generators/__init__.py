#!/usr/bin/env python3
"""
Aero7 Glass procedural asset generator submodules.

Split cleanly by domain (pure Python 3 stdlib, zero third-party deps):
  - svg_icons: Start Orbs, Tray/Flip3D, Explorer/ControlPanel/System SVG icon suite
  - wallpapers_avatars: 7 Aero theme procedural wallpapers, logon wallpaper, 8 OSS avatars,
    and transparent 438x63 lockscreen branding watermark
  - cursors_sounds: multi-size (24/32/48px) binary XCursor compiler & crystal-glass WAV themes
  - logon_sprites: 37 OSS LogonUI / AuthUI vector fallback sprites
"""

from __future__ import annotations

from .cursors_sounds import (
    ALL_SOUND_SCHEMES,
    CURSOR_SIZES,
    SOUND_SAMPLE_RATE,
    THEME_SOUND_CORE_EVENTS,
    THEME_SOUND_SCHEME_PROFILES,
    generate_cursor_theme,
    generate_sound_theme,
    generate_theme_sound_schemes,
    write_xcursor,
)
from .logon_sprites import (
    generate_logon_assets,
    make_logon_ui_svgs,
)
from .svg_icons import (
    generate_icon_theme_and_extension_assets,
    make_explorer_action_svgs,
    make_flip3d_icon_svg,
    make_optical_svg,
    make_printer_svg,
    make_start_orb_svg,
    make_status_orb_svg,
    make_symbolic_caption_svgs,
    make_taskbar_tray_svgs,
    make_usb_svg,
)
from .wallpapers_avatars import (
    LOGON_BRAND_HEIGHT,
    LOGON_BRAND_WIDTH,
    THEME_WALLPAPER_IDS,
    generate_fallback_avatars,
    generate_logon_brand_png,
    generate_theme_wallpapers,
    generate_wallpapers_and_brand,
    make_desktop_wallpaper_svg,
    make_logon_wallpaper_svg,
    make_theme_wallpaper_svgs,
)

__all__ = [
    "ALL_SOUND_SCHEMES",
    "CURSOR_SIZES",
    "LOGON_BRAND_HEIGHT",
    "LOGON_BRAND_WIDTH",
    "SOUND_SAMPLE_RATE",
    "THEME_SOUND_CORE_EVENTS",
    "THEME_SOUND_SCHEME_PROFILES",
    "THEME_WALLPAPER_IDS",
    "generate_cursor_theme",
    "generate_fallback_avatars",
    "generate_icon_theme_and_extension_assets",
    "generate_logon_assets",
    "generate_logon_brand_png",
    "generate_sound_theme",
    "generate_theme_sound_schemes",
    "generate_theme_wallpapers",
    "generate_wallpapers_and_brand",
    "make_desktop_wallpaper_svg",
    "make_explorer_action_svgs",
    "make_flip3d_icon_svg",
    "make_logon_ui_svgs",
    "make_logon_wallpaper_svg",
    "make_optical_svg",
    "make_printer_svg",
    "make_start_orb_svg",
    "make_status_orb_svg",
    "make_symbolic_caption_svgs",
    "make_taskbar_tray_svgs",
    "make_theme_wallpaper_svgs",
    "make_usb_svg",
    "write_xcursor",
]
