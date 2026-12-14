#!/usr/bin/env python3
"""
Aero7 Control Panel - User Avatar Switcher, Upgraded Personalization & Fonts Sub-Pages.
Modular extension for aero7_control_panel.py (Track C-1 / M3.2 + M3.4).

Provides:
  1. M3.2 User Accounts Avatar Switcher (`rebuild_users_page`):
       - Scans `~/.local/share/aero7-avatars/` (8 open-source + 37 Win7 avatars,
         with safe multi-path fallback and full OSError handling) into a Win7 glass
         portrait frame grid.
       - Supports picking any library tile or importing a custom image via Gtk.FileDialog.
       - Center-crops and scales to 128x128 PNG saved atomically to `~/.face` (auto-linked
         with Start Menu) and best-effort async AccountsService (`busctl`/`gdbus`
         SetIconFile) sync for GDM login avatar with silent degradation on failure.
  2. M3.4 Deep Personalization (`rebuild_personalization_page`,
     `sync_personalization_from_gsettings`):
       - 6 Classic Win7 Aero Theme cards (Aero Sky / Aurora Frost / Twilight Violet /
         Emerald Leaf / Crimson Ruby / Graphite Night) with live Cairo miniature glass
         window previews; one-click writes Aero7 glass color, opacity, blur radius,
         streak intensity, and matching desktop wallpaper.
       - Desktop Wallpaper Slideshow (scans `~/.local/share/backgrounds/` + user-chosen
         folders, configures interval, shuffle, picture fit, writes
         `~/.config/aero7-glass/slideshow.json`, installs a stdlib rotator script and
         manages a lightweight user-level systemd timer/service on demand).
       - Save current configuration as custom theme JSON (`~/.config/aero7-glass/themes/*.json`)
         with one-click apply and delete.
       - Retains live 8 glass swatches, 4 frosted blur/opacity sliders, 4 visual effect
         toggles, and live GSettings sync.
  3. M3.4 Fonts Management Sub-Page (`rebuild_fonts_page`):
       - Asynchronous `fc-list` system font family scanner (with Pango fallback),
         pinning & highlighting `Segoe UI`, `Selawik`, `Consolas`, and `Noto Sans`.
       - Real-time PangoCairo multi-size (10/12/16/22/30 pt) preview canvas with editable
         sample text, keyword filtering, and category tabs.
       - Live interface font, monospace font, font size, antialiasing (ClearType/RGBA),
         and hinting controls backed by `org.gnome.desktop.interface`.

Zero third-party pip dependencies (Python 3 stdlib + PyGObject GTK4 / Gio / Gdk /
GdkPixbuf / Cairo / Pango / PangoCairo).
Full 5-language support (en, zh-CN, zh-TW, ja, ko) synced live to Aero7 GSettings.
"""

from __future__ import annotations

import colorsys
import copy
import io
import datetime
import json
import math
import os
import random
import re
import shutil
import subprocess
import sys
import threading
import time
import urllib.parse
from pathlib import Path
from typing import Any, Callable

import cairo
import gi

gi.require_version("Gtk", "4.0")
gi.require_version("Gdk", "4.0")
gi.require_version("Gio", "2.0")
gi.require_version("GdkPixbuf", "2.0")
gi.require_version("Pango", "1.0")
gi.require_version("PangoCairo", "1.0")

from gi.repository import Gdk, GdkPixbuf, Gio, GLib, Gtk, Pango, PangoCairo  # noqa: E402

sys.path.insert(0, str(Path(__file__).resolve().parent))
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import pages_hardware  # noqa: E402
from common.aero7_window import (  # noqa: E402
    Aero7DialogWindow,
    Aero7PropertySheetDialog,
    Win32MenuPopover,
    make_color_icon,
    show_aero7_confirm_dialog,
    show_aero7_prompt_dialog,
)


# ---------------------------------------------------------------------------
# Constants: Paths, 7 Classic Win7 Aero Themes, 16 Swatches, Slideshow & Fonts
# ---------------------------------------------------------------------------

IMAGE_EXTS: frozenset[str] = frozenset({".png", ".jpg", ".jpeg", ".webp", ".bmp", ".svg"})

GLASS_SWATCHES: list[tuple[str, str]] = [
    ("sky", "#246BB2"),
    ("frost", "#5B9BD5"),
    ("twilight", "#1E3A5F"),
    ("emerald", "#1D7A5E"),
    ("ruby", "#9B2335"),
    ("amber", "#B86B1A"),
    ("violet", "#5E3A8C"),
    ("graphite", "#2C3A47"),
]

# 1:1 Windows 7 Ultimate 16 Aero Glass Window Color Swatches (8 x 2 matrix)
WIN7_GLASS_SWATCHES: list[tuple[str, str]] = [
    ("sky", "#74B8FC"),
    ("twilight", "#0046AD"),
    ("sea", "#0D8596"),
    ("forest", "#2A8B3E"),
    ("lime", "#92C51B"),
    ("sun", "#F0CE20"),
    ("pumpkin", "#E06B1A"),
    ("ruby", "#C91F28"),
    ("fuchsia", "#C6247C"),
    ("blush", "#E67FA2"),
    ("violet", "#6E3BA1"),
    ("lavender", "#8D5A94"),
    ("taupe", "#98844C"),
    ("chocolate", "#7A4824"),
    ("slate", "#555555"),
    ("frost", "#D4E2F0"),
]

# 7 Frozen Windows 7 Ultimate Aero Themes (Track B <-> Track D <-> Track C contract)
BUILTIN_AERO_THEMES: list[dict[str, Any]] = [
    {
        "id": "windows7",
        "name_key": "pers.theme.windows7",
        "glass_tint_color": "#74B8FC",
        "glass_opacity": 0.34,
        "blur_radius": 10,
        "window_glass_opacity": 0.26,
        "window_blur_radius": 6,
        "streak_intensity": 0.30,
        "slideshow": False,
        "interval_minutes": 30,
        "sound_scheme": "Aero7-Sounds",
        "sound_label_key": "pers.snd.default",
        "wallpaper_primary": True,
        "palette": ("#0A3C7E", "#1977CC", "#74B8FC", "#BCE8FF"),
    },
    {
        "id": "architecture",
        "name_key": "pers.theme.architecture",
        "glass_tint_color": "#0046AD",
        "glass_opacity": 0.36,
        "blur_radius": 10,
        "window_glass_opacity": 0.28,
        "window_blur_radius": 6,
        "streak_intensity": 0.32,
        "slideshow": True,
        "interval_minutes": 30,
        "sound_scheme": "Aero7-Sounds-Cityscape",
        "sound_label_key": "pers.snd.cityscape",
        "wallpaper_primary": False,
        "palette": ("#061E4F", "#0046AD", "#4A8AE8", "#BBD8FF"),
    },
    {
        "id": "characters",
        "name_key": "pers.theme.characters",
        "glass_tint_color": "#98844C",
        "glass_opacity": 0.36,
        "blur_radius": 10,
        "window_glass_opacity": 0.28,
        "window_blur_radius": 6,
        "streak_intensity": 0.30,
        "slideshow": True,
        "interval_minutes": 30,
        "sound_scheme": "Aero7-Sounds-Characters",
        "sound_label_key": "pers.snd.characters",
        "wallpaper_primary": False,
        "palette": ("#4A3C1E", "#98844C", "#D4BC7A", "#F6E9C2"),
    },
    {
        "id": "landscapes",
        "name_key": "pers.theme.landscapes",
        "glass_tint_color": "#555555",
        "glass_opacity": 0.38,
        "blur_radius": 10,
        "window_glass_opacity": 0.30,
        "window_blur_radius": 6,
        "streak_intensity": 0.28,
        "slideshow": True,
        "interval_minutes": 30,
        "sound_scheme": "Aero7-Sounds-Landscape",
        "sound_label_key": "pers.snd.landscape",
        "wallpaper_primary": False,
        "palette": ("#1D2228", "#555555", "#8E969E", "#D6DDE4"),
    },
    {
        "id": "nature",
        "name_key": "pers.theme.nature",
        "glass_tint_color": "#8D5A94",
        "glass_opacity": 0.36,
        "blur_radius": 10,
        "window_glass_opacity": 0.28,
        "window_blur_radius": 6,
        "streak_intensity": 0.30,
        "slideshow": True,
        "interval_minutes": 30,
        "sound_scheme": "Aero7-Sounds-Garden",
        "sound_label_key": "pers.snd.garden",
        "wallpaper_primary": False,
        "palette": ("#381D42", "#8D5A94", "#C292C9", "#ECD4F0"),
    },
    {
        "id": "scenes",
        "name_key": "pers.theme.scenes",
        "glass_tint_color": "#6E3BA1",
        "glass_opacity": 0.38,
        "blur_radius": 10,
        "window_glass_opacity": 0.30,
        "window_blur_radius": 6,
        "streak_intensity": 0.32,
        "slideshow": True,
        "interval_minutes": 30,
        "sound_scheme": "Aero7-Sounds-Afternoon",
        "sound_label_key": "pers.snd.afternoon",
        "wallpaper_primary": False,
        "palette": ("#2B134C", "#6E3BA1", "#A874DC", "#DFC6FA"),
    },
    {
        "id": "china",
        "name_key": "pers.theme.china",
        "glass_tint_color": "#D6A172",
        "glass_opacity": 0.36,
        "blur_radius": 10,
        "window_glass_opacity": 0.28,
        "window_blur_radius": 6,
        "streak_intensity": 0.30,
        "slideshow": True,
        "interval_minutes": 30,
        "sound_scheme": "Aero7-Sounds-Calligraphy",
        "sound_label_key": "pers.snd.calligraphy",
        "wallpaper_primary": False,
        "palette": ("#5A2D18", "#B86E42", "#D6A172", "#F7DFC6"),
    },
]

SOUND_SCHEME_LABEL_MAP: dict[str, str] = {
    "": "pers.snd.none",
    "__none__": "pers.snd.none",
    "none": "pers.snd.none",
    "Aero7-Sounds": "pers.snd.default",
    "freedesktop": "pers.snd.default",
    "Aero7-Sounds-Cityscape": "pers.snd.cityscape",
    "Aero7-Sounds-Characters": "pers.snd.characters",
    "Aero7-Sounds-Landscape": "pers.snd.landscape",
    "Aero7-Sounds-Garden": "pers.snd.garden",
    "Aero7-Sounds-Afternoon": "pers.snd.afternoon",
    "Aero7-Sounds-Calligraphy": "pers.snd.calligraphy",
}

SLIDESHOW_INTERVALS: list[tuple[int, str]] = [
    (1, "pers.int.1m"),
    (5, "pers.int.5m"),
    (10, "pers.int.10m"),
    (15, "pers.int.15m"),
    (30, "pers.int.30m"),
    (60, "pers.int.60m"),
    (180, "pers.int.180m"),
    (360, "pers.int.360m"),
    (1440, "pers.int.1440m"),
]

# Full Win7 Slideshow Interval Ladder (10 seconds -> 1 day)
SLIDESHOW_INTERVALS_SEC: list[tuple[int, str]] = [
    (10, "pers.int.10s"),
    (30, "pers.int.30s"),
    (60, "pers.int.1m"),
    (180, "pers.int.3m"),
    (300, "pers.int.5m"),
    (600, "pers.int.10m"),
    (900, "pers.int.15m"),
    (1200, "pers.int.20m"),
    (1800, "pers.int.30m"),
    (3600, "pers.int.60m"),
    (7200, "pers.int.120m"),
    (10800, "pers.int.180m"),
    (14400, "pers.int.240m"),
    (21600, "pers.int.360m"),
    (43200, "pers.int.720m"),
    (86400, "pers.int.1440m"),
]

SOLID_BG_COLORS: list[tuple[str, str]] = [
    ("#000000", "Black"),
    ("#3A6EA5", "Classic Blue"),
    ("#004E98", "Ocean Blue"),
    ("#1E3A5F", "Midnight Blue"),
    ("#246BB2", "Aero Blue"),
    ("#4A86C5", "Sky Blue"),
    ("#008080", "Teal"),
    ("#1D6F63", "Deep Teal"),
    ("#2E7D32", "Forest Green"),
    ("#4E6E3A", "Olive Green"),
    ("#5B4C2A", "Bronze"),
    ("#7A4824", "Chocolate"),
    ("#8B2635", "Burgundy"),
    ("#B83232", "Crimson"),
    ("#C65B1C", "Burnt Orange"),
    ("#B5891A", "Gold"),
    ("#6E3BA1", "Violet"),
    ("#582F68", "Plum"),
    ("#8D5A94", "Lavender"),
    ("#3B444B", "Charcoal"),
    ("#555555", "Slate Gray"),
    ("#7F8C8D", "Steel Gray"),
    ("#B8C4CC", "Silver"),
    ("#E6EEF5", "Ice White"),
]

DESKTOP_ICON_CHECKBOXES: list[tuple[str, str, bool]] = [
    ("desktop-show-computer", "dicons.chk.computer", True),
    ("desktop-show-home", "dicons.chk.home", True),
    ("desktop-show-network", "dicons.chk.network", False),
    ("desktop-show-trash", "dicons.chk.trash", True),
    ("desktop-show-control-panel", "dicons.chk.control_panel", True),
]

DESKTOP_ICON_SLOTS: list[tuple[str, str, str]] = [
    ("computer", "computer", "dicons.slot.computer"),
    ("home", "user-home", ""),
    ("network", "network-workgroup", "dicons.slot.network"),
    ("trash_full", "user-trash-full", "dicons.slot.trash_full"),
    ("trash_empty", "user-trash", "dicons.slot.trash_empty"),
]

DESKTOP_ICON_PICKER_BUILTINS: tuple[str, ...] = (
    "computer",
    "user-home",
    "network-workgroup",
    "user-trash-full",
    "user-trash",
    "preferences-system",
    "folder",
    "folder-open",
    "folder-documents",
    "folder-download",
    "folder-music",
    "folder-pictures",
    "folder-videos",
    "user-desktop",
    "drive-harddisk",
    "drive-optical",
    "drive-removable-media",
    "printer",
    "system-file-manager",
    "utilities-terminal",
    "web-browser",
    "utilities-system-monitor",
    "system-software-install",
    "accessories-screenshot",
    "system-users",
    "preferences-desktop-wallpaper",
    "aero7-photoviewer",
    "aero7-gadgets",
    "system-run",
    "text-x-generic",
    "application-pdf",
    "image-x-generic",
    "audio-x-generic",
    "video-x-generic",
    "application-x-archive",
    "dialog-information",
)

PICTURE_POSITIONS: list[tuple[str, str]] = [
    ("zoom", "pers.pos.zoom"),
    ("scaled", "pers.pos.scaled"),
    ("stretched", "pers.pos.stretched"),
    ("wallpaper", "pers.pos.wallpaper"),
    ("centered", "pers.pos.centered"),
]

PINNED_FONT_FAMILIES: tuple[str, ...] = (
    "Segoe UI",
    "Selawik",
    "Consolas",
    "Noto Sans",
)

FONT_ANTIALIAS_OPTIONS: list[tuple[str, str]] = [
    ("rgba", "fnt.aa.rgba"),
    ("grayscale", "fnt.aa.grayscale"),
    ("none", "fnt.aa.none"),
]

FONT_HINTING_OPTIONS: list[tuple[str, str]] = [
    ("none", "fnt.hint.none"),
    ("slight", "fnt.hint.slight"),
    ("medium", "fnt.hint.medium"),
    ("full", "fnt.hint.full"),
]

PREVIEW_PT_SIZES: tuple[int, ...] = (10, 12, 16, 22, 30)

SYSTEMD_SERVICE_NAME = "aero7-wallpaper-slideshow.service"
SYSTEMD_TIMER_NAME = "aero7-wallpaper-slideshow.timer"


# ---------------------------------------------------------------------------
# 5-Language Localization Dictionary (Validated by preflight.py --strict-i18n)
# ---------------------------------------------------------------------------

PERS_STRINGS: dict[str, dict[str, str]] = {
    "en": {
        # User Accounts Avatar Switcher (M3.2)
        "usr.av.sec": "Change your account picture",
        "usr.av.hint": "Select a portrait from the Aero7 Glass and Windows 7 avatar library, or browse for a custom image. Saved as 128×128 PNG (~/.face) for Start Menu and GDM.",
        "usr.av.filter_all": "All ({n})",
        "usr.av.filter_win7": "Classic Win7 ({n})",
        "usr.av.filter_aero7": "Aero7 Glass ({n})",
        "usr.av.selected": "Selected: {name}",
        "usr.av.none_selected": "Click a portrait tile below or import a custom image.",
        "usr.av.btn_browse": "Browse custom image...",
        "usr.av.btn_apply": "Apply Picture",
        "usr.av.dlg_title": "Select Account Picture",
        "usr.av.filter_images": "Images (PNG, JPEG, WebP, BMP, SVG)",
        "usr.av.empty": "No library avatars found in ~/.local/share/aero7-avatars/. You can still import a custom picture.",
        "usr.av.applied": "Account picture saved to ~/.face (128×128 PNG) and linked to Start Menu.",
        "usr.av.applied_gdm": "Account picture saved to ~/.face and synced with GDM login screen (AccountsService).",
        "usr.av.apply_failed": "Unable to save account picture: {err}",
        "usr.av.custom_badge": "Custom image",
        "usr.av.source_face": "Current ~/.face",
        # Personalization: Themes & Slideshow (M3.4)
        "pers.sec_themes": "Aero7 Themes",
        "pers.themes_hint": "Click a classic Aero7 theme to apply matching glass tint, transparency, frosted blur, and desktop wallpaper together.",
        "pers.btn_save_theme": "Save Current Theme...",
        "pers.save_title": "Save Custom Theme",
        "pers.save_prompt": "Enter a name for this custom Aero7 theme:",
        "pers.save_default": "My Aero Theme",
        "pers.sec_custom_themes": "My Saved Themes",
        "pers.custom_empty": "No custom themes saved yet. Tune your glass color, blur, or wallpaper and click \"Save Current Theme...\".",
        "pers.theme_applied": "Applied theme \"{name}\".",
        "pers.theme_saved": "Saved custom theme \"{name}\".",
        "pers.theme_save_failed": "Unable to save theme: {err}",
        "pers.theme_deleted": "Deleted custom theme \"{name}\".",
        "pers.theme_delete_title": "Delete Custom Theme",
        "pers.theme_delete_msg": "Delete custom theme \"{name}\"? This action cannot be undone.",
        "pers.btn_delete": "Delete",
        "pers.btn_ok": "OK",
        "pers.btn_cancel": "Cancel",
        "pers.theme.aero_sky": "Aero Sky",
        "pers.theme.aurora_frost": "Aurora Frost",
        "pers.theme.twilight_violet": "Twilight Violet",
        "pers.theme.emerald_leaf": "Emerald Leaf",
        "pers.theme.crimson_ruby": "Crimson Ruby",
        "pers.theme.graphite_night": "Graphite Night",
        "pers.sec_slideshow": "Desktop Background & Slideshow",
        "pers.slide_enable": "Enable desktop wallpaper slideshow",
        "pers.slide_interval": "Change picture every:",
        "pers.slide_shuffle": "Shuffle order (random next wallpaper)",
        "pers.slide_position": "Picture position:",
        "pers.slide_folders": "Wallpaper folders:",
        "pers.slide_add_folder": "Add Folder...",
        "pers.slide_folder_dlg": "Select Wallpaper Folder",
        "pers.slide_next_now": "Next Wallpaper Now",
        "pers.slide_count": "{n} wallpaper(s) found",
        "pers.slide_no_wallpapers": "No wallpapers found in the configured folders.",
        "pers.slide_status_systemd": "systemd user timer active",
        "pers.slide_status_saved": "Saved to slideshow.json",
        "pers.slide_status_off": "Slideshow off",
        "pers.slide_updated": "Wallpaper slideshow settings updated.",
        "pers.slide_switched": "Desktop wallpaper switched to \"{name}\".",
        "pers.slide_wp_set": "Desktop wallpaper set to \"{name}\".",
        "pers.slide_remove_folder": "Remove folder",
        "pers.int.1m": "1 minute",
        "pers.int.5m": "5 minutes",
        "pers.int.10m": "10 minutes",
        "pers.int.15m": "15 minutes",
        "pers.int.30m": "30 minutes",
        "pers.int.60m": "1 hour",
        "pers.int.180m": "3 hours",
        "pers.int.360m": "6 hours",
        "pers.int.1440m": "1 day",
        "pers.pos.zoom": "Fill",
        "pers.pos.scaled": "Fit",
        "pers.pos.stretched": "Stretch",
        "pers.pos.wallpaper": "Tile",
        "pers.pos.centered": "Center",
        "pers.sidebar_fonts": "Fonts",
        # Fonts Management Sub-Page (M3.4)
        "fnt.title": "Fonts",
        "fnt.subtitle": "Browse installed system font families, preview multiple sizes live, and configure GNOME interface fonts and ClearType rendering.",
        "fnt.sec_settings": "Desktop Font & Rendering Settings",
        "fnt.ui_font": "Interface font:",
        "fnt.mono_font": "Monospace font:",
        "fnt.size_pt": "pt",
        "fnt.antialias": "Antialiasing (ClearType):",
        "fnt.hinting": "Font hinting:",
        "fnt.aa.rgba": "Subpixel LCD (RGBA / ClearType)",
        "fnt.aa.grayscale": "Grayscale (Standard)",
        "fnt.aa.none": "None (Aliased)",
        "fnt.hint.none": "None",
        "fnt.hint.slight": "Slight (Recommended)",
        "fnt.hint.medium": "Medium",
        "fnt.hint.full": "Full",
        "fnt.btn_recommended": "Restore Aero7 Recommended Fonts",
        "fnt.sec_browser": "Installed System Font Families",
        "fnt.filter_placeholder": "Filter font families (Segoe, Selawik, Consolas, Noto)...",
        "fnt.tab_all": "All",
        "fnt.tab_pinned": "Recommended",
        "fnt.tab_mono": "Monospace",
        "fnt.loading": "Scanning system fonts via fc-list...",
        "fnt.count": "Showing {shown} of {total} font families",
        "fnt.empty": "No font families match \"{q}\".",
        "fnt.badge_pinned": "Pinned",
        "fnt.badge_mono": "Mono",
        "fnt.styles_count": "{n} style(s)",
        "fnt.sec_preview": "Live Multi-Size Preview",
        "fnt.sample_label": "Sample text:",
        "fnt.sample_default": "The quick brown fox jumps over the lazy dog. 0123456789 · Aero7 Glass",
        "fnt.btn_set_ui": "Set as Interface Font",
        "fnt.btn_set_mono": "Set as Monospace Font",
        "fnt.applied_ui": "Interface font changed to \"{font}\".",
        "fnt.applied_mono": "Monospace font changed to \"{font}\".",
        "fnt.applied_preset": "Applied Aero7 recommended fonts ({ui} / {mono}).",
        "fnt.iface_missing": "org.gnome.desktop.interface GSettings schema was not found. Showing read-only view.",
        "fnt.btn_refresh": "Rescan Fonts",
        "fnt.file_label": "Font file:",
        # M9.1 Personalization Hub & 7 Frozen Win7 Aero Themes
        "pers.hub_title": "Change the visuals and sounds on your computer",
        "pers.hub_subtitle": "Click a theme to change the desktop background, window color, and sounds all at once.",
        "pers.sidebar.desktop_icons": "Change desktop icons",
        "pers.sidebar.mouse_pointers": "Change mouse pointers",
        "pers.sidebar.account_picture": "Change your account picture",
        "pers.sidebar.taskbar_start": "Taskbar and Start Menu",
        "pers.sidebar.ease_access": "Ease of Access Center",
        "pers.grp.my_themes": "My Themes ({n})",
        "pers.grp.aero_themes": "Aero Themes ({n})",
        "pers.unsaved_theme": "Unsaved Theme",
        "pers.link_save_theme": "Save theme",
        "pers.menu_apply": "Apply theme",
        "pers.menu_delete": "Delete theme",
        "pers.theme.windows7": "Windows 7",
        "pers.theme.architecture": "Architecture",
        "pers.theme.characters": "Characters",
        "pers.theme.landscapes": "Landscapes",
        "pers.theme.nature": "Nature",
        "pers.theme.scenes": "Scenes",
        "pers.theme.china": "China",
        "pers.snd.none": "No Sounds",
        "pers.snd.default": "Windows Default",
        "pers.snd.cityscape": "Cityscape",
        "pers.snd.characters": "Characters",
        "pers.snd.landscape": "Landscape",
        "pers.snd.garden": "Garden",
        "pers.snd.afternoon": "Afternoon",
        "pers.snd.calligraphy": "Calligraphy",
        "pers.bottom.bg_title": "Desktop Background",
        "pers.bottom.color_title": "Window Color",
        "pers.bottom.sound_title": "Sounds",
        "pers.bottom.bg_slideshow_fmt": "{name} (Slide Show)",
        "pers.bottom.bg_multi_fmt": "Slide Show ({n} pictures)",
        "pers.bottom.bg_solid": "Solid Color",
        "pers.bottom.bg_default": "Windows 7",
        "pers.bottom.color_custom": "Custom ({hex})",
        "pers.bottom.color_opaque_fmt": "{name} (Opaque)",
        # M9.2 Desktop Background Sub-Page
        "bg.title": "Choose your desktop background",
        "bg.subtitle": "Click a picture to make it your desktop background, or select more than one picture to create a slide show.",
        "bg.loc_label": "Picture location:",
        "bg.loc_win_bg": "Windows Desktop Backgrounds",
        "bg.loc_pictures": "Pictures Library",
        "bg.loc_solid": "Solid Colors",
        "bg.btn_browse": "Browse...",
        "bg.btn_select_all": "Select all",
        "bg.btn_clear_all": "Clear all",
        "bg.pos_label": "Picture position:",
        "bg.interval_label": "Change picture every:",
        "bg.shuffle": "Shuffle",
        "bg.btn_save": "Save changes",
        "bg.btn_cancel": "Cancel",
        "bg.saved_notice": "Desktop background settings saved.",
        "bg.reverted_notice": "Desktop background changes cancelled.",
        "bg.selected_one": "1 picture selected",
        "bg.selected_multi": "{n} pictures selected (Slide Show active)",
        "bg.selected_solid": "Solid color: {hex}",
        "bg.group_other": "Other Backgrounds",
        "bg.empty_location": "No pictures found in this location.",
        "pers.int.10s": "10 seconds",
        "pers.int.30s": "30 seconds",
        "pers.int.3m": "3 minutes",
        "pers.int.20m": "20 minutes",
        "pers.int.120m": "2 hours",
        "pers.int.240m": "4 hours",
        "pers.int.720m": "12 hours",
        # M9.3 Window Color and Appearance Sub-Page
        "wc.title": "Change the color of your window borders, Start menu, and taskbar",
        "wc.current_fmt": "Current color: {name} ({hex})",
        "wc.enable_transparency": "Enable transparency",
        "wc.intensity": "Color intensity:",
        "wc.show_mixer": "Show color mixer",
        "wc.hide_mixer": "Hide color mixer",
        "wc.hue": "Hue:",
        "wc.saturation": "Saturation:",
        "wc.brightness": "Brightness:",
        "wc.btn_save": "Save changes",
        "wc.btn_cancel": "Cancel",
        "wc.saved_notice": "Window color settings saved.",
        "wc.reverted_notice": "Window color changes cancelled.",
        "wswatch.sky": "Sky",
        "wswatch.twilight": "Twilight",
        "wswatch.sea": "Sea",
        "wswatch.forest": "Forest",
        "wswatch.lime": "Lime",
        "wswatch.sun": "Sun",
        "wswatch.pumpkin": "Pumpkin",
        "wswatch.ruby": "Ruby",
        "wswatch.fuchsia": "Fuchsia",
        "wswatch.blush": "Blush",
        "wswatch.violet": "Violet",
        "wswatch.lavender": "Lavender",
        "wswatch.taupe": "Taupe",
        "wswatch.chocolate": "Chocolate",
        "wswatch.slate": "Slate",
        "wswatch.frost": "Frost",
        # M9.7 Desktop Icon Settings Dialog & Change Account Picture Page
        "dicons.title": "Desktop Icon Settings",
        "dicons.tab": "Desktop Icons",
        "dicons.group": "Desktop icons",
        "dicons.chk.computer": "Computer",
        "dicons.chk.home": "User's Files",
        "dicons.chk.network": "Network",
        "dicons.chk.trash": "Recycle Bin",
        "dicons.chk.control_panel": "Control Panel",
        "dicons.slot.computer": "Computer",
        "dicons.slot.network": "Network",
        "dicons.slot.trash_full": "Recycle Bin (full)",
        "dicons.slot.trash_empty": "Recycle Bin (empty)",
        "dicons.btn_change": "Change Icon...",
        "dicons.btn_restore": "Restore Default",
        "dicons.allow_theme": "Allow themes to change desktop icons",
        "dicons.btn_ok": "OK",
        "dicons.btn_cancel": "Cancel",
        "dicons.btn_apply": "Apply",
        "dicons.picker_title": "Change Icon",
        "dicons.picker_prompt": "Look for icons in this file or icon name:",
        "dicons.picker_browse": "Browse...",
        "dicons.picker_select_hint": "Select an icon from the list below:",
        "dicons.picker_file_title": "Select Custom Icon Image",
        "dicons.applied_notice": "Desktop icon settings applied.",
        "chgpic.title": "Choose a new picture for your account",
        "chgpic.hint": "The picture you choose will appear on the Welcome screen and on the Start menu.",
        "chgpic.pwd_protected": "Password protected",
        "chgpic.browse_more": "Browse for more pictures...",
        "chgpic.btn_change": "Change Picture",
        "chgpic.btn_cancel": "Cancel",
        "usr.link_change_pic": "Change your picture",
        # M13 Track C2 Win7 Parity Strings
        "wc.transparency_tip": "Enabling transparency might affect performance on this computer.",
        "usr.win7.heading": "Make changes to your user account",
        "usr.win7.change_password": "Change your password",
        "usr.win7.manage_other": "Manage another account",
        "usr.win7.manage_creds": "Manage your credentials and privacy",
        "usr.win7.open_home": "Open your home folder",
        "usr.win7.card_tooltip": "Click to change your account picture ({user} · {home})",
        "fnt.specimen_alphabet": "abcdefghijklmnopqrstuvwxyz ABCDEFGHIJKLMNOPQRSTUVWXYZ 1234567890.:,;'\"(!?)",
    },
    "zh-CN": {
        # User Accounts Avatar Switcher (M3.2)
        "usr.av.sec": "更改账户头像",
        "usr.av.hint": "从 Aero7 Glass 与 Windows 7 头像库中挑选，或导入自定义图片。应用后自动裁剪为 128×128 PNG 保存至 ~/.face，联动开始菜单与 GDM 登录头像。",
        "usr.av.filter_all": "全部 ({n})",
        "usr.av.filter_win7": "经典 Win7 ({n})",
        "usr.av.filter_aero7": "Aero7 琉璃 ({n})",
        "usr.av.selected": "已选择：{name}",
        "usr.av.none_selected": "点击下方玻璃相框挑选头像，或浏览导入自定义图片。",
        "usr.av.btn_browse": "浏览自定义图片...",
        "usr.av.btn_apply": "应用头像",
        "usr.av.dlg_title": "选择账户头像图片",
        "usr.av.filter_images": "图片文件 (PNG, JPEG, WebP, BMP, SVG)",
        "usr.av.empty": "未在 ~/.local/share/aero7-avatars/ 中找到头像库，仍可通过下方按钮导入自定义图片。",
        "usr.av.applied": "账户头像已保存至 ~/.face（128×128 PNG），并自动联动开始菜单。",
        "usr.av.applied_gdm": "账户头像已保存至 ~/.face，并已同步至 GDM 登录界面（AccountsService）。",
        "usr.av.apply_failed": "保存账户头像失败：{err}",
        "usr.av.custom_badge": "自定义图片",
        "usr.av.source_face": "当前 ~/.face",
        # Personalization: Themes & Slideshow (M3.4)
        "pers.sec_themes": "Aero7 经典主题",
        "pers.themes_hint": "点击任意主题卡片，一键联动应用匹配的毛玻璃配色、透明度、模糊半径与桌面壁纸。",
        "pers.btn_save_theme": "保存当前主题...",
        "pers.save_title": "保存自定义主题",
        "pers.save_prompt": "请输入自定义 Aero7 主题名称：",
        "pers.save_default": "我的 Aero 主题",
        "pers.sec_custom_themes": "我的自定义主题",
        "pers.custom_empty": "尚未保存自定义主题。调整毛玻璃配色、模糊度或壁纸后点击“保存当前主题...”。",
        "pers.theme_applied": "已应用主题“{name}”。",
        "pers.theme_saved": "已保存自定义主题“{name}”。",
        "pers.theme_save_failed": "无法保存主题：{err}",
        "pers.theme_deleted": "已删除自定义主题“{name}”。",
        "pers.theme_delete_title": "删除自定义主题",
        "pers.theme_delete_msg": "确定要删除已保存的主题“{name}”吗？此操作无法撤销。",
        "pers.btn_delete": "删除",
        "pers.btn_ok": "确定",
        "pers.btn_cancel": "取消",
        "pers.theme.aero_sky": "Aero 天空蓝",
        "pers.theme.aurora_frost": "极光冰霜",
        "pers.theme.twilight_violet": "暮光紫",
        "pers.theme.emerald_leaf": "翠叶绿",
        "pers.theme.crimson_ruby": "绯红宝石",
        "pers.theme.graphite_night": "石墨暗夜",
        "pers.sec_slideshow": "桌面背景与壁纸幻灯片",
        "pers.slide_enable": "启用桌面壁纸定时幻灯片轮换",
        "pers.slide_interval": "图片切换间隔：",
        "pers.slide_shuffle": "无序播放（随机切换下一张壁纸）",
        "pers.slide_position": "图片位置：",
        "pers.slide_folders": "壁纸文件夹：",
        "pers.slide_add_folder": "添加文件夹...",
        "pers.slide_folder_dlg": "选择壁纸文件夹",
        "pers.slide_next_now": "立即切换下一张",
        "pers.slide_count": "共发现 {n} 张壁纸",
        "pers.slide_no_wallpapers": "所选文件夹中未找到可用壁纸图片。",
        "pers.slide_status_systemd": "systemd 用户定时器运行中",
        "pers.slide_status_saved": "已写入 slideshow.json",
        "pers.slide_status_off": "幻灯片已关闭",
        "pers.slide_updated": "壁纸幻灯片设置已更新。",
        "pers.slide_switched": "已切换桌面壁纸至“{name}”。",
        "pers.slide_wp_set": "已将桌面壁纸设为“{name}”。",
        "pers.slide_remove_folder": "移除文件夹",
        "pers.int.1m": "1 分钟",
        "pers.int.5m": "5 分钟",
        "pers.int.10m": "10 分钟",
        "pers.int.15m": "15 分钟",
        "pers.int.30m": "30 分钟",
        "pers.int.60m": "1 小时",
        "pers.int.180m": "3 小时",
        "pers.int.360m": "6 小时",
        "pers.int.1440m": "1 天",
        "pers.pos.zoom": "填充",
        "pers.pos.scaled": "适应",
        "pers.pos.stretched": "拉伸",
        "pers.pos.wallpaper": "平铺",
        "pers.pos.centered": "居中",
        "pers.sidebar_fonts": "字体",
        # Fonts Management Sub-Page (M3.4)
        "fnt.title": "字体管理",
        "fnt.subtitle": "浏览系统已安装字体族，实时多字号渲染预览，并配置桌面界面字体、等宽字体及 ClearType 抗锯齿与微调。",
        "fnt.sec_settings": "桌面字体与渲染设置",
        "fnt.ui_font": "界面字体：",
        "fnt.mono_font": "等宽字体：",
        "fnt.size_pt": "pt",
        "fnt.antialias": "抗锯齿 (ClearType)：",
        "fnt.hinting": "字体微调 (Hinting)：",
        "fnt.aa.rgba": "次像素平滑 (RGBA / ClearType)",
        "fnt.aa.grayscale": "灰度抗锯齿 (标准)",
        "fnt.aa.none": "无 (锐利像素)",
        "fnt.hint.none": "无",
        "fnt.hint.slight": "轻微 (推荐)",
        "fnt.hint.medium": "中等",
        "fnt.hint.full": "完全",
        "fnt.btn_recommended": "恢复 Aero7 推荐字体",
        "fnt.sec_browser": "已安装系统字体族",
        "fnt.filter_placeholder": "按关键词筛选字体族（如 Segoe、Selawik、Consolas、Noto）...",
        "fnt.tab_all": "全部",
        "fnt.tab_pinned": "置顶推荐",
        "fnt.tab_mono": "等宽字体",
        "fnt.loading": "正在通过 fc-list 异步扫描系统字体...",
        "fnt.count": "显示 {shown} / {total} 个字体族",
        "fnt.empty": "没有匹配“{q}”的字体族。",
        "fnt.badge_pinned": "置顶推荐",
        "fnt.badge_mono": "等宽",
        "fnt.styles_count": "{n} 种字重/样式",
        "fnt.sec_preview": "多字号实时渲染预览",
        "fnt.sample_label": "预览文本：",
        "fnt.sample_default": "敏捷的棕色狐狸跳过了懒狗 · The quick brown fox 0123456789 · Aero7 毛玻璃",
        "fnt.btn_set_ui": "设为界面字体",
        "fnt.btn_set_mono": "设为等宽字体",
        "fnt.applied_ui": "界面字体已切换为“{font}”。",
        "fnt.applied_mono": "等宽字体已切换为“{font}”。",
        "fnt.applied_preset": "已恢复 Aero7 推荐字体方案（{ui} / {mono}）。",
        "fnt.iface_missing": "未找到 org.gnome.desktop.interface GSettings 架构，当前为只读视图。",
        "fnt.btn_refresh": "重新扫描字体",
        "fnt.file_label": "字体文件：",
        # M9.1 个性化主控与 7 套 Win7 Aero 主题
        "pers.hub_title": "更改计算机上的视觉效果和声音",
        "pers.hub_subtitle": "单击主题可以同时更改桌面背景、窗口颜色和声音。",
        "pers.sidebar.desktop_icons": "更改桌面图标",
        "pers.sidebar.mouse_pointers": "更改鼠标指针",
        "pers.sidebar.account_picture": "更改账户图片",
        "pers.sidebar.taskbar_start": "任务栏和“开始”菜单",
        "pers.sidebar.ease_access": "轻松访问中心",
        "pers.grp.my_themes": "我的主题 ({n})",
        "pers.grp.aero_themes": "Aero 主题 ({n})",
        "pers.unsaved_theme": "未保存的主题",
        "pers.link_save_theme": "保存主题",
        "pers.menu_apply": "应用主题",
        "pers.menu_delete": "删除主题",
        "pers.theme.windows7": "Windows 7",
        "pers.theme.architecture": "建筑",
        "pers.theme.characters": "人物",
        "pers.theme.landscapes": "风景",
        "pers.theme.nature": "自然",
        "pers.theme.scenes": "场景",
        "pers.theme.china": "中国",
        "pers.snd.none": "无声",
        "pers.snd.default": "Windows 默认",
        "pers.snd.cityscape": "城市风光",
        "pers.snd.characters": "人物",
        "pers.snd.landscape": "风景",
        "pers.snd.garden": "花园",
        "pers.snd.afternoon": "午后",
        "pers.snd.calligraphy": "书法",
        "pers.bottom.bg_title": "桌面背景",
        "pers.bottom.color_title": "窗口颜色",
        "pers.bottom.sound_title": "声音",
        "pers.bottom.bg_slideshow_fmt": "{name}（幻灯片）",
        "pers.bottom.bg_multi_fmt": "幻灯片（{n} 张图片）",
        "pers.bottom.bg_solid": "纯色",
        "pers.bottom.bg_default": "Windows 7",
        "pers.bottom.color_custom": "自定义 ({hex})",
        "pers.bottom.color_opaque_fmt": "{name}（不透明）",
        # M9.2 桌面背景子页
        "bg.title": "选择桌面背景",
        "bg.subtitle": "单击图片将其设为桌面背景，或者选择多张图片创建幻灯片。",
        "bg.loc_label": "图片位置(L):",
        "bg.loc_win_bg": "Windows 桌面背景",
        "bg.loc_pictures": "图片库",
        "bg.loc_solid": "纯色",
        "bg.btn_browse": "浏览(B)...",
        "bg.btn_select_all": "全选(S)",
        "bg.btn_clear_all": "全部清除(E)",
        "bg.pos_label": "图片位置(P):",
        "bg.interval_label": "更改图片时间间隔(C):",
        "bg.shuffle": "无序播放(F)",
        "bg.btn_save": "保存修改(S)",
        "bg.btn_cancel": "取消",
        "bg.saved_notice": "桌面背景设置已保存。",
        "bg.reverted_notice": "已取消桌面背景修改并还原。",
        "bg.selected_one": "已选择 1 张图片",
        "bg.selected_multi": "已选择 {n} 张图片（已启用幻灯片）",
        "bg.selected_solid": "纯色：{hex}",
        "bg.group_other": "其他背景",
        "bg.empty_location": "此位置中未找到图片。",
        "pers.int.10s": "10 秒",
        "pers.int.30s": "30 秒",
        "pers.int.3m": "3 分钟",
        "pers.int.20m": "20 分钟",
        "pers.int.120m": "2 小时",
        "pers.int.240m": "4 小时",
        "pers.int.720m": "12 小时",
        # M9.3 窗口颜色和外观子页
        "wc.title": "更改窗口边框、“开始”菜单和任务栏的颜色",
        "wc.current_fmt": "当前颜色：{name} ({hex})",
        "wc.enable_transparency": "启用透明效果(E)",
        "wc.intensity": "颜色浓度(C):",
        "wc.show_mixer": "显示颜色混合器(M)",
        "wc.hide_mixer": "隐藏颜色混合器(M)",
        "wc.hue": "色调(H):",
        "wc.saturation": "饱和度(S):",
        "wc.brightness": "亮度(B):",
        "wc.btn_save": "保存修改(S)",
        "wc.btn_cancel": "取消",
        "wc.saved_notice": "窗口颜色设置已保存。",
        "wc.reverted_notice": "已取消窗口颜色修改并还原。",
        "wswatch.sky": "天空",
        "wswatch.twilight": "暮光",
        "wswatch.sea": "海洋",
        "wswatch.forest": "森林",
        "wswatch.lime": "酸橙",
        "wswatch.sun": "太阳",
        "wswatch.pumpkin": "南瓜",
        "wswatch.ruby": "红宝石",
        "wswatch.fuchsia": "紫红",
        "wswatch.blush": "腮红",
        "wswatch.violet": "紫罗兰",
        "wswatch.lavender": "熏衣草",
        "wswatch.taupe": "灰褐",
        "wswatch.chocolate": "巧克力",
        "wswatch.slate": "石板",
        "wswatch.frost": "霜冻",
        # M9.7 桌面图标设置弹窗与更改账户图片向导页
        "dicons.title": "桌面图标设置",
        "dicons.tab": "桌面图标",
        "dicons.group": "桌面图标",
        "dicons.chk.computer": "计算机(M)",
        "dicons.chk.home": "用户的文件(U)",
        "dicons.chk.network": "网络(N)",
        "dicons.chk.trash": "回收站(R)",
        "dicons.chk.control_panel": "控制面板(O)",
        "dicons.slot.computer": "计算机",
        "dicons.slot.network": "网络",
        "dicons.slot.trash_full": "回收站(满)",
        "dicons.slot.trash_empty": "回收站(空)",
        "dicons.btn_change": "更改图标(H)...",
        "dicons.btn_restore": "还原默认值(S)",
        "dicons.allow_theme": "允许主题更改桌面图标(L)",
        "dicons.btn_ok": "确定",
        "dicons.btn_cancel": "取消",
        "dicons.btn_apply": "应用(A)",
        "dicons.picker_title": "更改图标",
        "dicons.picker_prompt": "查找此文件中的图标或输入图标名:",
        "dicons.picker_browse": "浏览(B)...",
        "dicons.picker_select_hint": "从以下列表中选择图标:",
        "dicons.picker_file_title": "选择自定义图标图片",
        "dicons.applied_notice": "桌面图标设置已应用。",
        "chgpic.title": "为您的帐户选择一个新图片",
        "chgpic.hint": "您选择的图片将显示在欢迎屏幕和“开始”菜单上。",
        "chgpic.pwd_protected": "密码保护",
        "chgpic.browse_more": "浏览更多图片...",
        "chgpic.btn_change": "更改图片",
        "chgpic.btn_cancel": "取消",
        "usr.link_change_pic": "更改账户图片",
        # M13 Track C2 Win7 精修词条
        "wc.transparency_tip": "在此计算机上启用透明效果可能会影响性能。",
        "usr.win7.heading": "更改用户帐户",
        "usr.win7.change_password": "更改密码",
        "usr.win7.manage_other": "管理其他帐户",
        "usr.win7.manage_creds": "管理您的凭据与隐私设置",
        "usr.win7.open_home": "打开主文件夹",
        "usr.win7.card_tooltip": "单击以更改账户图片 ({user} · {home})",
        "fnt.specimen_alphabet": "abcdefghijklmnopqrstuvwxyz ABCDEFGHIJKLMNOPQRSTUVWXYZ 1234567890.:,;'\"(!?)",
    },
    "zh-TW": {
        # User Accounts Avatar Switcher (M3.2)
        "usr.av.sec": "變更帳戶圖片",
        "usr.av.hint": "從 Aero7 Glass 與 Windows 7 頭像庫挑選，或匯入自訂圖片。套用後裁切縮放為 128×128 PNG 儲存至 ~/.face，連動開始功能表與 GDM 登入頭像。",
        "usr.av.filter_all": "全部 ({n})",
        "usr.av.filter_win7": "經典 Win7 ({n})",
        "usr.av.filter_aero7": "Aero7 琉璃 ({n})",
        "usr.av.selected": "已選取：{name}",
        "usr.av.none_selected": "點選下方玻璃相框挑選頭像，或瀏覽匯入自訂圖片。",
        "usr.av.btn_browse": "瀏覽自訂圖片...",
        "usr.av.btn_apply": "套用圖片",
        "usr.av.dlg_title": "選擇帳戶圖片",
        "usr.av.filter_images": "圖片檔案 (PNG, JPEG, WebP, BMP, SVG)",
        "usr.av.empty": "在 ~/.local/share/aero7-avatars/ 中找不到頭像庫，您仍可匯入自訂圖片。",
        "usr.av.applied": "帳戶圖片已儲存至 ~/.face（128×128 PNG）並連動開始功能表。",
        "usr.av.applied_gdm": "帳戶圖片已儲存至 ~/.face 並同步至 GDM 登入畫面（AccountsService）。",
        "usr.av.apply_failed": "無法儲存帳戶圖片：{err}",
        "usr.av.custom_badge": "自訂圖片",
        "usr.av.source_face": "目前 ~/.face",
        # Personalization: Themes & Slideshow (M3.4)
        "pers.sec_themes": "Aero7 經典佈景主題",
        "pers.themes_hint": "點選任意主題卡片，一鍵連動套用匹配的毛玻璃色彩、透明度、模糊半徑與桌面背景。",
        "pers.btn_save_theme": "儲存目前主題...",
        "pers.save_title": "儲存自訂佈景主題",
        "pers.save_prompt": "請輸入自訂 Aero7 佈景主題名稱：",
        "pers.save_default": "我的 Aero 主題",
        "pers.sec_custom_themes": "我的自訂佈景主題",
        "pers.custom_empty": "尚未儲存任何自訂主題。調整玻璃色彩、模糊度或桌布後點選「儲存目前主題...」。",
        "pers.theme_applied": "已套用佈景主題「{name}」。",
        "pers.theme_saved": "已儲存自訂佈景主題「{name}」。",
        "pers.theme_save_failed": "無法儲存佈景主題：{err}",
        "pers.theme_deleted": "已刪除自訂佈景主題「{name}」。",
        "pers.theme_delete_title": "刪除自訂佈景主題",
        "pers.theme_delete_msg": "確定要刪除已儲存的主題「{name}」嗎？此動作無法復原。",
        "pers.btn_delete": "刪除",
        "pers.btn_ok": "確定",
        "pers.btn_cancel": "取消",
        "pers.theme.aero_sky": "Aero 天空藍",
        "pers.theme.aurora_frost": "極光冰霜",
        "pers.theme.twilight_violet": "暮光紫",
        "pers.theme.emerald_leaf": "翠葉綠",
        "pers.theme.crimson_ruby": "緋紅寶石",
        "pers.theme.graphite_night": "石墨暗夜",
        "pers.sec_slideshow": "桌面背景與桌布投影片放映",
        "pers.slide_enable": "啟用桌面背景投影片自動輪播",
        "pers.slide_interval": "圖片變更間隔：",
        "pers.slide_shuffle": "隨機播放順序",
        "pers.slide_position": "圖片位置：",
        "pers.slide_folders": "桌布資料夾：",
        "pers.slide_add_folder": "新增資料夾...",
        "pers.slide_folder_dlg": "選擇桌布資料夾",
        "pers.slide_next_now": "立即切換下一張",
        "pers.slide_count": "共找到 {n} 張桌布",
        "pers.slide_no_wallpapers": "所選資料夾中找不到桌布圖片。",
        "pers.slide_status_systemd": "systemd 使用者計時器運作中",
        "pers.slide_status_saved": "已寫入 slideshow.json",
        "pers.slide_status_off": "投影片已關閉",
        "pers.slide_updated": "桌布投影片設定已更新。",
        "pers.slide_switched": "已將桌面背景切換為「{name}」。",
        "pers.slide_wp_set": "已將桌面背景設為「{name}」。",
        "pers.slide_remove_folder": "移除資料夾",
        "pers.int.1m": "1 分鐘",
        "pers.int.5m": "5 分鐘",
        "pers.int.10m": "10 分鐘",
        "pers.int.15m": "15 分鐘",
        "pers.int.30m": "30 分鐘",
        "pers.int.60m": "1 小時",
        "pers.int.180m": "3 小時",
        "pers.int.360m": "6 小時",
        "pers.int.1440m": "1 天",
        "pers.pos.zoom": "填滿",
        "pers.pos.scaled": "符合",
        "pers.pos.stretched": "延展",
        "pers.pos.wallpaper": "並排",
        "pers.pos.centered": "置中",
        "pers.sidebar_fonts": "字型",
        # Fonts Management Sub-Page (M3.4)
        "fnt.title": "字型管理",
        "fnt.subtitle": "瀏覽系統已安裝字型家族，即時多字級渲染預覽，並調整桌面介面字型、等寬字型與 ClearType 抗鋸齒微調。",
        "fnt.sec_settings": "桌面字型與渲染設定",
        "fnt.ui_font": "介面字型：",
        "fnt.mono_font": "等寬字型：",
        "fnt.size_pt": "pt",
        "fnt.antialias": "抗鋸齒 (ClearType)：",
        "fnt.hinting": "字型微調 (Hinting)：",
        "fnt.aa.rgba": "次像素平滑 (RGBA / ClearType)",
        "fnt.aa.grayscale": "灰階抗鋸齒 (標準)",
        "fnt.aa.none": "無 (銳利像素)",
        "fnt.hint.none": "無",
        "fnt.hint.slight": "輕微 (建議)",
        "fnt.hint.medium": "中等",
        "fnt.hint.full": "完整",
        "fnt.btn_recommended": "還原 Aero7 建議字型",
        "fnt.sec_browser": "已安裝系統字型家族",
        "fnt.filter_placeholder": "篩選字型家族（Segoe、Selawik、Consolas、Noto）...",
        "fnt.tab_all": "全部",
        "fnt.tab_pinned": "置頂推薦",
        "fnt.tab_mono": "等寬字型",
        "fnt.loading": "正在透過 fc-list 非同步掃描系統字型...",
        "fnt.count": "顯示 {shown} / {total} 個字型家族",
        "fnt.empty": "找不到符合「{q}」的字型家族。",
        "fnt.badge_pinned": "置頂推薦",
        "fnt.badge_mono": "等寬",
        "fnt.styles_count": "{n} 種樣式",
        "fnt.sec_preview": "多字級即時預覽",
        "fnt.sample_label": "預覽文字：",
        "fnt.sample_default": "敏捷的棕色狐狸跳過了懶狗 · The quick brown fox 0123456789 · Aero7 毛玻璃",
        "fnt.btn_set_ui": "設為介面字型",
        "fnt.btn_set_mono": "設為等寬字型",
        "fnt.applied_ui": "介面字型已變更為「{font}」。",
        "fnt.applied_mono": "等寬字型已變更為「{font}」。",
        "fnt.applied_preset": "已套用 Aero7 建議字型方案（{ui} / {mono}）。",
        "fnt.iface_missing": "找不到 org.gnome.desktop.interface GSettings 架構，目前為唯讀檢視。",
        "fnt.btn_refresh": "重新掃描字型",
        "fnt.file_label": "字型檔案：",
        # M9.1 個人化主控與 7 套 Win7 Aero 佈景主題
        "pers.hub_title": "變更電腦上的視覺效果與音效",
        "pers.hub_subtitle": "按一下佈景主題，即可同時變更桌面背景、視窗色彩與音效。",
        "pers.sidebar.desktop_icons": "變更桌面圖示",
        "pers.sidebar.mouse_pointers": "變更滑鼠指標",
        "pers.sidebar.account_picture": "變更帳戶圖片",
        "pers.sidebar.taskbar_start": "工作列和 [開始] 功能表",
        "pers.sidebar.ease_access": "輕鬆存取中心",
        "pers.grp.my_themes": "我的佈景主題 ({n})",
        "pers.grp.aero_themes": "Aero 佈景主題 ({n})",
        "pers.unsaved_theme": "未儲存的佈景主題",
        "pers.link_save_theme": "儲存佈景主題",
        "pers.menu_apply": "套用佈景主題",
        "pers.menu_delete": "刪除佈景主題",
        "pers.theme.windows7": "Windows 7",
        "pers.theme.architecture": "建築",
        "pers.theme.characters": "人物",
        "pers.theme.landscapes": "風景",
        "pers.theme.nature": "自然",
        "pers.theme.scenes": "場景",
        "pers.theme.china": "中國",
        "pers.snd.none": "無音效",
        "pers.snd.default": "Windows 預設值",
        "pers.snd.cityscape": "城市風光",
        "pers.snd.characters": "人物",
        "pers.snd.landscape": "風景",
        "pers.snd.garden": "花園",
        "pers.snd.afternoon": "午後",
        "pers.snd.calligraphy": "書法",
        "pers.bottom.bg_title": "桌面背景",
        "pers.bottom.color_title": "視窗色彩",
        "pers.bottom.sound_title": "音效",
        "pers.bottom.bg_slideshow_fmt": "{name}（投影片放映）",
        "pers.bottom.bg_multi_fmt": "投影片放映（{n} 張圖片）",
        "pers.bottom.bg_solid": "純色",
        "pers.bottom.bg_default": "Windows 7",
        "pers.bottom.color_custom": "自訂 ({hex})",
        "pers.bottom.color_opaque_fmt": "{name}（不透明）",
        # M9.2 桌面背景子頁
        "bg.title": "選擇您的桌面背景",
        "bg.subtitle": "按一下圖片以將其設為桌面背景，或選取多張圖片以建立投影片放映。",
        "bg.loc_label": "圖片位置(L):",
        "bg.loc_win_bg": "Windows 桌面背景",
        "bg.loc_pictures": "圖片庫",
        "bg.loc_solid": "純色",
        "bg.btn_browse": "瀏覽(B)...",
        "bg.btn_select_all": "全選(S)",
        "bg.btn_clear_all": "全部清除(E)",
        "bg.pos_label": "圖片位置(P):",
        "bg.interval_label": "變更圖片間隔(C):",
        "bg.shuffle": "隨機播放(F)",
        "bg.btn_save": "儲存變更(S)",
        "bg.btn_cancel": "取消",
        "bg.saved_notice": "桌面背景設定已儲存。",
        "bg.reverted_notice": "已取消桌面背景變更並還原。",
        "bg.selected_one": "已選取 1 張圖片",
        "bg.selected_multi": "已選取 {n} 張圖片（已啟用投影片）",
        "bg.selected_solid": "純色：{hex}",
        "bg.group_other": "其他背景",
        "bg.empty_location": "在此位置中找不到圖片。",
        "pers.int.10s": "10 秒",
        "pers.int.30s": "30 秒",
        "pers.int.3m": "3 分鐘",
        "pers.int.20m": "20 分鐘",
        "pers.int.120m": "2 小時",
        "pers.int.240m": "4 小時",
        "pers.int.720m": "12 小時",
        # M9.3 視窗色彩及外觀子頁
        "wc.title": "變更視窗框線、[開始] 功能表與工作列的色彩",
        "wc.current_fmt": "目前色彩：{name} ({hex})",
        "wc.enable_transparency": "啟用透明效果(E)",
        "wc.intensity": "色彩濃度(C):",
        "wc.show_mixer": "顯示色彩混色器(M)",
        "wc.hide_mixer": "隱藏色彩混色器(M)",
        "wc.hue": "色調(H):",
        "wc.saturation": "飽和度(S):",
        "wc.brightness": "亮度(B):",
        "wc.btn_save": "儲存變更(S)",
        "wc.btn_cancel": "取消",
        "wc.saved_notice": "視窗色彩設定已儲存。",
        "wc.reverted_notice": "已取消視窗色彩變更並還原。",
        "wswatch.sky": "天空",
        "wswatch.twilight": "暮光",
        "wswatch.sea": "海洋",
        "wswatch.forest": "森林",
        "wswatch.lime": "萊姆",
        "wswatch.sun": "太陽",
        "wswatch.pumpkin": "南瓜",
        "wswatch.ruby": "紅寶石",
        "wswatch.fuchsia": "紫紅",
        "wswatch.blush": "腮紅",
        "wswatch.violet": "紫羅蘭",
        "wswatch.lavender": "薰衣草",
        "wswatch.taupe": "灰褐",
        "wswatch.chocolate": "巧克力",
        "wswatch.slate": "石板",
        "wswatch.frost": "霜凍",
        # M9.7 桌面圖示設定與變更帳戶圖片
        "dicons.title": "桌面圖示設定",
        "dicons.tab": "桌面圖示",
        "dicons.group": "桌面圖示",
        "dicons.chk.computer": "電腦(M)",
        "dicons.chk.home": "使用者的檔案(U)",
        "dicons.chk.network": "網路(N)",
        "dicons.chk.trash": "資源回收筒(R)",
        "dicons.chk.control_panel": "控制台(O)",
        "dicons.slot.computer": "電腦",
        "dicons.slot.network": "網路",
        "dicons.slot.trash_full": "資源回收筒(滿)",
        "dicons.slot.trash_empty": "資源回收筒(空)",
        "dicons.btn_change": "變更圖示(H)...",
        "dicons.btn_restore": "還原預設值(S)",
        "dicons.allow_theme": "允許佈景主題變更桌面圖示(L)",
        "dicons.btn_ok": "確定",
        "dicons.btn_cancel": "取消",
        "dicons.btn_apply": "套用(A)",
        "dicons.picker_title": "變更圖示",
        "dicons.picker_prompt": "在此檔案中尋找圖示或輸入圖示名稱:",
        "dicons.picker_browse": "瀏覽(B)...",
        "dicons.picker_select_hint": "從下列清單中選取圖示:",
        "dicons.picker_file_title": "選擇自訂圖示圖片",
        "dicons.applied_notice": "已套用桌面圖示設定。",
        "chgpic.title": "為您的帳戶選擇新圖片",
        "chgpic.hint": "您選擇的圖片將會顯示在歡迎畫面與 [開始] 功能表上。",
        "chgpic.pwd_protected": "受密碼保護",
        "chgpic.browse_more": "瀏覽更多圖片...",
        "chgpic.btn_change": "變更圖片",
        "chgpic.btn_cancel": "取消",
        "usr.link_change_pic": "變更帳戶圖片",
        # M13 Track C2 Win7 精修詞條
        "wc.transparency_tip": "在此電腦上啟用透明效果可能會影響效能。",
        "usr.win7.heading": "變更您的使用者帳戶",
        "usr.win7.change_password": "變更您的密碼",
        "usr.win7.manage_other": "管理其他帳戶",
        "usr.win7.manage_creds": "管理您的認證與隱私權設定",
        "usr.win7.open_home": "開啟主資料夾",
        "usr.win7.card_tooltip": "按一下以變更帳戶圖片 ({user} · {home})",
        "fnt.specimen_alphabet": "abcdefghijklmnopqrstuvwxyz ABCDEFGHIJKLMNOPQRSTUVWXYZ 1234567890.:,;'\"(!?)",
    },
    "ja": {
        # User Accounts Avatar Switcher (M3.2)
        "usr.av.sec": "アカウント画像の変更",
        "usr.av.hint": "Aero7 Glass と Windows 7 のアバターライブラリから選択するか、カスタム画像を取り込みます。128×128 PNG (~/.face) として保存し、スタートメニューと GDM に連携します。",
        "usr.av.filter_all": "すべて ({n})",
        "usr.av.filter_win7": "クラシック Win7 ({n})",
        "usr.av.filter_aero7": "Aero7 グラス ({n})",
        "usr.av.selected": "選択中: {name}",
        "usr.av.none_selected": "下のガラスフレームから選択するか、カスタム画像を参照してください。",
        "usr.av.btn_browse": "カスタム画像を参照...",
        "usr.av.btn_apply": "画像を適用",
        "usr.av.dlg_title": "アカウント画像を選択",
        "usr.av.filter_images": "画像 (PNG, JPEG, WebP, BMP, SVG)",
        "usr.av.empty": "~/.local/share/aero7-avatars/ にアバターが見つかりません。カスタム画像を取り込むことができます。",
        "usr.av.applied": "アカウント画像を ~/.face (128×128 PNG) に保存し、スタートメニューへ連携しました。",
        "usr.av.applied_gdm": "アカウント画像を ~/.face に保存し、GDM ログイン画面 (AccountsService) へ同期しました。",
        "usr.av.apply_failed": "アカウント画像の保存に失敗しました: {err}",
        "usr.av.custom_badge": "カスタム画像",
        "usr.av.source_face": "現在の ~/.face",
        # Personalization: Themes & Slideshow (M3.4)
        "pers.sec_themes": "Aero7 クラシックテーマ",
        "pers.themes_hint": "テーマカードをクリックすると、ガラスの色、透明度、ぼかし半径、デスクトップ壁紙を一括適用します。",
        "pers.btn_save_theme": "現在のテーマを保存...",
        "pers.save_title": "カスタムテーマの保存",
        "pers.save_prompt": "カスタム Aero7 テーマの名前を入力してください:",
        "pers.save_default": "マイ Aero テーマ",
        "pers.sec_custom_themes": "保存済みカスタムテーマ",
        "pers.custom_empty": "保存されたカスタムテーマはありません。ガラス色や壁紙を調整して「現在のテーマを保存...」をクリックしてください。",
        "pers.theme_applied": "テーマ「{name}」を適用しました。",
        "pers.theme_saved": "カスタムテーマ「{name}」を保存しました。",
        "pers.theme_save_failed": "テーマを保存できませんでした: {err}",
        "pers.theme_deleted": "カスタムテーマ「{name}」を削除しました。",
        "pers.theme_delete_title": "カスタムテーマの削除",
        "pers.theme_delete_msg": "保存済みテーマ「{name}」を削除しますか？この操作は元に戻せません。",
        "pers.btn_delete": "削除",
        "pers.btn_ok": "OK",
        "pers.btn_cancel": "キャンセル",
        "pers.theme.aero_sky": "Aero スカイブルー",
        "pers.theme.aurora_frost": "オーロラフロスト",
        "pers.theme.twilight_violet": "トワイライトバイオレット",
        "pers.theme.emerald_leaf": "エメラルドリーフ",
        "pers.theme.crimson_ruby": "クリムゾンルビー",
        "pers.theme.graphite_night": "グラファイトナイト",
        "pers.sec_slideshow": "デスクトップの背景とスライドショー",
        "pers.slide_enable": "デスクトップ壁紙のスライドショーを有効にする",
        "pers.slide_interval": "画像の変更間隔:",
        "pers.slide_shuffle": "シャッフル再生（ランダム順）",
        "pers.slide_position": "画像の配置:",
        "pers.slide_folders": "壁紙フォルダー:",
        "pers.slide_add_folder": "フォルダーを追加...",
        "pers.slide_folder_dlg": "壁紙フォルダーを選択",
        "pers.slide_next_now": "今すぐ次の壁紙へ",
        "pers.slide_count": "{n} 枚の壁紙を検出",
        "pers.slide_no_wallpapers": "選択されたフォルダーに壁紙が見つかりません。",
        "pers.slide_status_systemd": "systemd ユーザータイマー稼働中",
        "pers.slide_status_saved": "slideshow.json に保存済み",
        "pers.slide_status_off": "スライドショー無効",
        "pers.slide_updated": "壁紙スライドショー設定を更新しました。",
        "pers.slide_switched": "デスクトップ壁紙を「{name}」に変更しました。",
        "pers.slide_wp_set": "デスクトップ壁紙を「{name}」に設定しました。",
        "pers.slide_remove_folder": "フォルダーを削除",
        "pers.int.1m": "1 分",
        "pers.int.5m": "5 分",
        "pers.int.10m": "10 分",
        "pers.int.15m": "15 分",
        "pers.int.30m": "30 分",
        "pers.int.60m": "1 時間",
        "pers.int.180m": "3 時間",
        "pers.int.360m": "6 時間",
        "pers.int.1440m": "1 日",
        "pers.pos.zoom": "ページ幅に合わせる",
        "pers.pos.scaled": "画面に合わせる",
        "pers.pos.stretched": "拡大して表示",
        "pers.pos.wallpaper": "並べて表示",
        "pers.pos.centered": "中央に表示",
        "pers.sidebar_fonts": "フォント",
        # Fonts Management Sub-Page (M3.4)
        "fnt.title": "フォント管理",
        "fnt.subtitle": "システムにインストールされたフォントファミリーの一覧表示、複数サイズのリアルタイムプレビュー、UI/等幅フォントおよびアンチエイリアス・ヒンティング設定を行います。",
        "fnt.sec_settings": "デスクトップフォントと描画設定",
        "fnt.ui_font": "インターフェースフォント:",
        "fnt.mono_font": "等幅フォント:",
        "fnt.size_pt": "pt",
        "fnt.antialias": "アンチエイリアス (ClearType):",
        "fnt.hinting": "ヒンティング:",
        "fnt.aa.rgba": "サブピクセル LCD (RGBA / ClearType)",
        "fnt.aa.grayscale": "グレースケール (標準)",
        "fnt.aa.none": "なし (エイリアス)",
        "fnt.hint.none": "なし",
        "fnt.hint.slight": "微弱 (推奨)",
        "fnt.hint.medium": "中",
        "fnt.hint.full": "完全",
        "fnt.btn_recommended": "Aero7 推奨フォントに戻す",
        "fnt.sec_browser": "インストール済みシステムフォント",
        "fnt.filter_placeholder": "フォント名を検索（Segoe, Selawik, Consolas, Noto）...",
        "fnt.tab_all": "すべて",
        "fnt.tab_pinned": "推奨フォント",
        "fnt.tab_mono": "等幅",
        "fnt.loading": "fc-list でシステムフォントを非同期スキャン中...",
        "fnt.count": "{shown} / {total} フォントファミリーを表示",
        "fnt.empty": "「{q}」に一致するフォントがありません。",
        "fnt.badge_pinned": "推奨",
        "fnt.badge_mono": "等幅",
        "fnt.styles_count": "{n} スタイル",
        "fnt.sec_preview": "複数サイズ リアルタイムプレビュー",
        "fnt.sample_label": "サンプル文字列:",
        "fnt.sample_default": "いろはにほへと · The quick brown fox 0123456789 · Aero7 グラス",
        "fnt.btn_set_ui": "UI フォントに設定",
        "fnt.btn_set_mono": "等幅フォントに設定",
        "fnt.applied_ui": "インターフェースフォントを「{font}」に変更しました。",
        "fnt.applied_mono": "等幅フォントを「{font}」に変更しました。",
        "fnt.applied_preset": "Aero7 推奨フォント（{ui} / {mono}）を適用しました。",
        "fnt.iface_missing": "org.gnome.desktop.interface GSettings スキーマが見つかりません（読み取り専用）。",
        "fnt.btn_refresh": "フォントを再スキャン",
        "fnt.file_label": "フォントファイル:",
        # M9.1 個人設定ハブ & 7 Win7 Aero テーマ
        "pers.hub_title": "コンピューター上の視覚効果とサウンドを変更します",
        "pers.hub_subtitle": "テーマをクリックすると、デスクトップの背景、ウィンドウの色、サウンドをまとめて変更できます。",
        "pers.sidebar.desktop_icons": "デスクトップ アイコンの変更",
        "pers.sidebar.mouse_pointers": "マウス ポインターの変更",
        "pers.sidebar.account_picture": "アカウント画像の変更",
        "pers.sidebar.taskbar_start": "タスク バーと [スタート] メニュー",
        "pers.sidebar.ease_access": "コンピューターの簡単操作センター",
        "pers.grp.my_themes": "マイ テーマ ({n})",
        "pers.grp.aero_themes": "Aero テーマ ({n})",
        "pers.unsaved_theme": "未保存のテーマ",
        "pers.link_save_theme": "テーマの保存",
        "pers.menu_apply": "テーマを適用",
        "pers.menu_delete": "テーマの削除",
        "pers.theme.windows7": "Windows 7",
        "pers.theme.architecture": "建築",
        "pers.theme.characters": "キャラクター",
        "pers.theme.landscapes": "風景",
        "pers.theme.nature": "自然",
        "pers.theme.scenes": "シーン",
        "pers.theme.china": "中国",
        "pers.snd.none": "サウンドなし",
        "pers.snd.default": "Windows 標準",
        "pers.snd.cityscape": "シティスケープ",
        "pers.snd.characters": "キャラクター",
        "pers.snd.landscape": "風景",
        "pers.snd.garden": "ガーデン",
        "pers.snd.afternoon": "アフタヌーン",
        "pers.snd.calligraphy": "書道",
        "pers.bottom.bg_title": "デスクトップの背景",
        "pers.bottom.color_title": "ウィンドウの色",
        "pers.bottom.sound_title": "サウンド",
        "pers.bottom.bg_slideshow_fmt": "{name} (スライドショー)",
        "pers.bottom.bg_multi_fmt": "スライドショー ({n} 枚の画像)",
        "pers.bottom.bg_solid": "単色",
        "pers.bottom.bg_default": "Windows 7",
        "pers.bottom.color_custom": "カスタム ({hex})",
        "pers.bottom.color_opaque_fmt": "{name} (不透明)",
        # M9.2 デスクトップの背景サブページ
        "bg.title": "デスクトップの背景を選択してください",
        "bg.subtitle": "画像をクリックしてデスクトップの背景に設定するか、複数の画像を選択してスライドショーを作成します。",
        "bg.loc_label": "画像の場所(L):",
        "bg.loc_win_bg": "Windows デスクトップの背景",
        "bg.loc_pictures": "ピクチャ ライブラリ",
        "bg.loc_solid": "単色",
        "bg.btn_browse": "参照(B)...",
        "bg.btn_select_all": "すべて選択(S)",
        "bg.btn_clear_all": "すべてクリア(E)",
        "bg.pos_label": "画像の配置(P):",
        "bg.interval_label": "画像を変更する間隔(C):",
        "bg.shuffle": "シャッフル(F)",
        "bg.btn_save": "変更の保存(S)",
        "bg.btn_cancel": "キャンセル",
        "bg.saved_notice": "デスクトップの背景設定を保存しました。",
        "bg.reverted_notice": "デスクトップの背景の変更をキャンセルしました。",
        "bg.selected_one": "1 枚の画像を選択中",
        "bg.selected_multi": "{n} 枚の画像を選択中（スライドショー有効）",
        "bg.selected_solid": "単色: {hex}",
        "bg.group_other": "その他の背景",
        "bg.empty_location": "この場所には画像が見つかりませんでした。",
        "pers.int.10s": "10 秒",
        "pers.int.30s": "30 秒",
        "pers.int.3m": "3 分",
        "pers.int.20m": "20 分",
        "pers.int.120m": "2 時間",
        "pers.int.240m": "4 時間",
        "pers.int.720m": "12 時間",
        # M9.3 ウィンドウの色とデザインサブページ
        "wc.title": "ウィンドウの枠、[スタート] メニュー、タスク バーの色を変更します",
        "wc.current_fmt": "現在の色: {name} ({hex})",
        "wc.enable_transparency": "透明感を有効にする(E)",
        "wc.intensity": "色の濃度(C):",
        "wc.show_mixer": "カラー ミキサーの表示(M)",
        "wc.hide_mixer": "カラー ミキサーを隠す(M)",
        "wc.hue": "色相(H):",
        "wc.saturation": "彩度(S):",
        "wc.brightness": "明るさ(B):",
        "wc.btn_save": "変更の保存(S)",
        "wc.btn_cancel": "キャンセル",
        "wc.saved_notice": "ウィンドウの色設定を保存しました。",
        "wc.reverted_notice": "ウィンドウの色の変更をキャンセルしました。",
        "wswatch.sky": "空",
        "wswatch.twilight": "トワイライト",
        "wswatch.sea": "海",
        "wswatch.forest": "フォレスト",
        "wswatch.lime": "ライム",
        "wswatch.sun": "太陽",
        "wswatch.pumpkin": "パンプキン",
        "wswatch.ruby": "ルビー",
        "wswatch.fuchsia": "フクシア",
        "wswatch.blush": "ブラッシュ",
        "wswatch.violet": "バイオレット",
        "wswatch.lavender": "ラベンダー",
        "wswatch.taupe": "トープ",
        "wswatch.chocolate": "チョコレート",
        "wswatch.slate": "スレート",
        "wswatch.frost": "フロスト",
        # M9.7 デスクトップアイコン設定 & アカウント画像の変更
        "dicons.title": "デスクトップ アイコンの設定",
        "dicons.tab": "デスクトップ アイコン",
        "dicons.group": "デスクトップ アイコン",
        "dicons.chk.computer": "コンピューター(M)",
        "dicons.chk.home": "ユーザーのファイル(U)",
        "dicons.chk.network": "ネットワーク(N)",
        "dicons.chk.trash": "ごみ箱(R)",
        "dicons.chk.control_panel": "コントロール パネル(O)",
        "dicons.slot.computer": "コンピューター",
        "dicons.slot.network": "ネットワーク",
        "dicons.slot.trash_full": "ごみ箱 (いっぱい)",
        "dicons.slot.trash_empty": "ごみ箱 (空)",
        "dicons.btn_change": "アイコンの変更(H)...",
        "dicons.btn_restore": "既定値に戻す(S)",
        "dicons.allow_theme": "テーマによるデスクトップ アイコンの変更を許可する(L)",
        "dicons.btn_ok": "OK",
        "dicons.btn_cancel": "キャンセル",
        "dicons.btn_apply": "適用(A)",
        "dicons.picker_title": "アイコンの変更",
        "dicons.picker_prompt": "このファイルまたはアイコン名から検索:",
        "dicons.picker_browse": "参照(B)...",
        "dicons.picker_select_hint": "一覧からアイコンを選択してください:",
        "dicons.picker_file_title": "カスタム アイコン画像を選択",
        "dicons.applied_notice": "デスクトップ アイコンの設定を適用しました。",
        "chgpic.title": "アカウントの新しい画像を選択してください",
        "chgpic.hint": "選択した画像は、ようこそ画面と [スタート] メニューに表示されます。",
        "chgpic.pwd_protected": "パスワード保護",
        "chgpic.browse_more": "その他の画像を参照...",
        "chgpic.btn_change": "画像の変更",
        "chgpic.btn_cancel": "キャンセル",
        "usr.link_change_pic": "アカウント画像の変更",
        # M13 Track C2 Win7 精度強化
        "wc.transparency_tip": "このコンピューターで透明感を有効にすると、パフォーマンスに影響する場合があります。",
        "usr.win7.heading": "ユーザー アカウントの変更",
        "usr.win7.change_password": "パスワードの変更",
        "usr.win7.manage_other": "別のアカウントの管理",
        "usr.win7.manage_creds": "資格情報とプライバシーの管理",
        "usr.win7.open_home": "ホーム フォルダーを開く",
        "usr.win7.card_tooltip": "クリックしてアカウント画像を変更 ({user} · {home})",
        "fnt.specimen_alphabet": "abcdefghijklmnopqrstuvwxyz ABCDEFGHIJKLMNOPQRSTUVWXYZ 1234567890.:,;'\"(!?)",
    },
    "ko": {
        # User Accounts Avatar Switcher (M3.2)
        "usr.av.sec": "계정 사진 변경",
        "usr.av.hint": "Aero7 Glass 및 Windows 7 아바타 라이브러리에서 선택하거나 사용자 이미지를 가져옵니다. 128×128 PNG(~/.face)로 저장되어 시작 메뉴 및 GDM과 연동됩니다.",
        "usr.av.filter_all": "전체 ({n})",
        "usr.av.filter_win7": "클래식 Win7 ({n})",
        "usr.av.filter_aero7": "Aero7 글래스 ({n})",
        "usr.av.selected": "선택됨: {name}",
        "usr.av.none_selected": "아래 유리 액자에서 아바타를 선택하거나 사용자 이미지를 불러오세요.",
        "usr.av.btn_browse": "사용자 이미지 찾아보기...",
        "usr.av.btn_apply": "사진 적용",
        "usr.av.dlg_title": "계정 사진 선택",
        "usr.av.filter_images": "이미지 파일 (PNG, JPEG, WebP, BMP, SVG)",
        "usr.av.empty": "~/.local/share/aero7-avatars/ 에서 아바타를 찾을 수 없습니다. 사용자 이미지를 직접 가져올 수 있습니다.",
        "usr.av.applied": "계정 사진을 ~/.face (128×128 PNG)로 저장하고 시작 메뉴와 연동했습니다.",
        "usr.av.applied_gdm": "계정 사진을 ~/.face 에 저장하고 GDM 로그인 화면(AccountsService)과 동기화했습니다.",
        "usr.av.apply_failed": "계정 사진 저장 실패: {err}",
        "usr.av.custom_badge": "사용자 이미지",
        "usr.av.source_face": "현재 ~/.face",
        # Personalization: Themes & Slideshow (M3.4)
        "pers.sec_themes": "Aero7 클래식 테마",
        "pers.themes_hint": "테마 카드를 클릭하면 유리 색상, 투명도, 흐림 반경 및 바탕 화면 배경을 한 번에 적용합니다.",
        "pers.btn_save_theme": "현재 테마 저장...",
        "pers.save_title": "사용자 지정 테마 저장",
        "pers.save_prompt": "저장할 Aero7 테마 이름을 입력하세요:",
        "pers.save_default": "내 Aero 테마",
        "pers.sec_custom_themes": "내 저장된 테마",
        "pers.custom_empty": "저장된 사용자 지정 테마가 없습니다. 유리 색상, 흐림 또는 배경을 조정한 뒤 '현재 테마 저장...'을 클릭하세요.",
        "pers.theme_applied": "테마 '{name}'을(를) 적용했습니다.",
        "pers.theme_saved": "사용자 지정 테마 '{name}'을(를) 저장했습니다.",
        "pers.theme_save_failed": "테마 저장 실패: {err}",
        "pers.theme_deleted": "사용자 지정 테마 '{name}'을(를) 삭제했습니다.",
        "pers.theme_delete_title": "사용자 지정 테마 삭제",
        "pers.theme_delete_msg": "저장된 테마 '{name}'을(를) 삭제하시겠습니까? 이 작업은 되돌릴 수 없습니다.",
        "pers.btn_delete": "삭제",
        "pers.btn_ok": "확인",
        "pers.btn_cancel": "취소",
        "pers.theme.aero_sky": "Aero 스카이 블루",
        "pers.theme.aurora_frost": "오로라 프로스트",
        "pers.theme.twilight_violet": "트와일라잇 바이올렛",
        "pers.theme.emerald_leaf": "에메랄드 리프",
        "pers.theme.crimson_ruby": "크림슨 루비",
        "pers.theme.graphite_night": "그래파이트 나이트",
        "pers.sec_slideshow": "바탕 화면 배경 및 슬라이드 쇼",
        "pers.slide_enable": "바탕 화면 배경 슬라이드 쇼 사용",
        "pers.slide_interval": "사진 변경 간격:",
        "pers.slide_shuffle": "순서 섞기 (무작위 다음 배경)",
        "pers.slide_position": "사진 위치:",
        "pers.slide_folders": "배경 화면 폴더:",
        "pers.slide_add_folder": "폴더 추가...",
        "pers.slide_folder_dlg": "배경 화면 폴더 선택",
        "pers.slide_next_now": "지금 다음 배경으로",
        "pers.slide_count": "배경 화면 {n}개 발견됨",
        "pers.slide_no_wallpapers": "선택한 폴더에서 배경 화면을 찾지 못했습니다.",
        "pers.slide_status_systemd": "systemd 사용자 타이머 활성",
        "pers.slide_status_saved": "slideshow.json 저장됨",
        "pers.slide_status_off": "슬라이드 쇼 꺼짐",
        "pers.slide_updated": "배경 화면 슬라이드 쇼 설정이 업데이트되었습니다.",
        "pers.slide_switched": "바탕 화면 배경을 '{name}'(으)로 전환했습니다.",
        "pers.slide_wp_set": "바탕 화면 배경을 '{name}'(으)로 설정했습니다.",
        "pers.slide_remove_folder": "폴더 제거",
        "pers.int.1m": "1분",
        "pers.int.5m": "5분",
        "pers.int.10m": "10분",
        "pers.int.15m": "15분",
        "pers.int.30m": "30분",
        "pers.int.60m": "1시간",
        "pers.int.180m": "3시간",
        "pers.int.360m": "6시간",
        "pers.int.1440m": "1일",
        "pers.pos.zoom": "채우기",
        "pers.pos.scaled": "맞춤",
        "pers.pos.stretched": "늘이기",
        "pers.pos.wallpaper": "바둑판식 배열",
        "pers.pos.centered": "가운데",
        "pers.sidebar_fonts": "글꼴",
        # Fonts Management Sub-Page (M3.4)
        "fnt.title": "글꼴 관리",
        "fnt.subtitle": "설치된 시스템 글꼴 모음을 탐색하고 여러 크기로 실시간 미리 보며, GNOME 인터페이스 글꼴 및 ClearType 렌더링을 설정합니다.",
        "fnt.sec_settings": "데스크톱 글꼴 및 렌더링 설정",
        "fnt.ui_font": "인터페이스 글꼴:",
        "fnt.mono_font": "고정폭 글꼴:",
        "fnt.size_pt": "pt",
        "fnt.antialias": "안티앨리어싱 (ClearType):",
        "fnt.hinting": "글꼴 힌팅:",
        "fnt.aa.rgba": "서브픽셀 LCD (RGBA / ClearType)",
        "fnt.aa.grayscale": "그레이스케일 (표준)",
        "fnt.aa.none": "없음 (선명한 픽셀)",
        "fnt.hint.none": "없음",
        "fnt.hint.slight": "약하게 (권장)",
        "fnt.hint.medium": "보통",
        "fnt.hint.full": "전체",
        "fnt.btn_recommended": "Aero7 권장 글꼴 복원",
        "fnt.sec_browser": "설치된 시스템 글꼴 모음",
        "fnt.filter_placeholder": "글꼴 이름 필터링 (Segoe, Selawik, Consolas, Noto)...",
        "fnt.tab_all": "전체",
        "fnt.tab_pinned": "추천 글꼴",
        "fnt.tab_mono": "고정폭",
        "fnt.loading": "fc-list 로 시스템 글꼴을 비동기 스캔하는 중...",
        "fnt.count": "{total}개 중 {shown}개 글꼴 모음 표시",
        "fnt.empty": "'{q}'와(과) 일치하는 글꼴이 없습니다.",
        "fnt.badge_pinned": "추천",
        "fnt.badge_mono": "고정폭",
        "fnt.styles_count": "스타일 {n}개",
        "fnt.sec_preview": "다중 크기 실시간 미리 보기",
        "fnt.sample_label": "미리 보기 텍스트:",
        "fnt.sample_default": "다람쥐 헌 쳇바퀴에 타고파 · The quick brown fox 0123456789 · Aero7 글래스",
        "fnt.btn_set_ui": "인터페이스 글꼴로 설정",
        "fnt.btn_set_mono": "고정폭 글꼴로 설정",
        "fnt.applied_ui": "인터페이스 글꼴을 '{font}'(으)로 변경했습니다.",
        "fnt.applied_mono": "고정폭 글꼴을 '{font}'(으)로 변경했습니다.",
        "fnt.applied_preset": "Aero7 권장 글꼴({ui} / {mono})을 적용했습니다.",
        "fnt.iface_missing": "org.gnome.desktop.interface GSettings 스키마를 찾을 수 없어 읽기 전용으로 표시합니다.",
        "fnt.btn_refresh": "글꼴 다시 스캔",
        "fnt.file_label": "글꼴 파일:",
        # M9.1 개인 설정 허브 & 7대 Win7 Aero 테마
        "pers.hub_title": "컴퓨터의 시각 효과 및 소리 변경",
        "pers.hub_subtitle": "테마를 클릭하면 바탕 화면 배경, 창 색 및 소리를 한 번에 변경할 수 있습니다.",
        "pers.sidebar.desktop_icons": "바탕 화면 아이콘 변경",
        "pers.sidebar.mouse_pointers": "마우스 포인터 변경",
        "pers.sidebar.account_picture": "계정 사진 변경",
        "pers.sidebar.taskbar_start": "작업 표시줄 및 시작 메뉴",
        "pers.sidebar.ease_access": "접근성 센터",
        "pers.grp.my_themes": "내 테마 ({n})",
        "pers.grp.aero_themes": "Aero 테마 ({n})",
        "pers.unsaved_theme": "저장되지 않은 테마",
        "pers.link_save_theme": "테마 저장",
        "pers.menu_apply": "테마 적용",
        "pers.menu_delete": "테마 삭제",
        "pers.theme.windows7": "Windows 7",
        "pers.theme.architecture": "건축",
        "pers.theme.characters": "캐릭터",
        "pers.theme.landscapes": "풍경",
        "pers.theme.nature": "자연",
        "pers.theme.scenes": "장면",
        "pers.theme.china": "중국",
        "pers.snd.none": "소리 없음",
        "pers.snd.default": "Windows 기본값",
        "pers.snd.cityscape": "도시 풍경",
        "pers.snd.characters": "캐릭터",
        "pers.snd.landscape": "풍경",
        "pers.snd.garden": "정원",
        "pers.snd.afternoon": "오후",
        "pers.snd.calligraphy": "서예",
        "pers.bottom.bg_title": "바탕 화면 배경",
        "pers.bottom.color_title": "창 색",
        "pers.bottom.sound_title": "소리",
        "pers.bottom.bg_slideshow_fmt": "{name} (슬라이드 쇼)",
        "pers.bottom.bg_multi_fmt": "슬라이드 쇼 (사진 {n}개)",
        "pers.bottom.bg_solid": "단색",
        "pers.bottom.bg_default": "Windows 7",
        "pers.bottom.color_custom": "사용자 지정 ({hex})",
        "pers.bottom.color_opaque_fmt": "{name} (불투명)",
        # M9.2 바탕 화면 배경 하위 페이지
        "bg.title": "바탕 화면 배경 선택",
        "bg.subtitle": "사진을 클릭하여 바탕 화면 배경으로 설정하거나 여러 사진을 선택하여 슬라이드 쇼를 만드세요.",
        "bg.loc_label": "사진 위치(L):",
        "bg.loc_win_bg": "Windows 바탕 화면 배경",
        "bg.loc_pictures": "사진 라이브러리",
        "bg.loc_solid": "단색",
        "bg.btn_browse": "찾아보기(B)...",
        "bg.btn_select_all": "모두 선택(S)",
        "bg.btn_clear_all": "모두 지우기(E)",
        "bg.pos_label": "사진 위치(P):",
        "bg.interval_label": "사진 변경 간격(C):",
        "bg.shuffle": "순서 섞기(F)",
        "bg.btn_save": "변경 내용 저장(S)",
        "bg.btn_cancel": "취소",
        "bg.saved_notice": "바탕 화면 배경 설정을 저장했습니다.",
        "bg.reverted_notice": "바탕 화면 배경 변경을 취소하고 복원했습니다.",
        "bg.selected_one": "사진 1개 선택됨",
        "bg.selected_multi": "사진 {n}개 선택됨 (슬라이드 쇼 활성)",
        "bg.selected_solid": "단색: {hex}",
        "bg.group_other": "기타 배경",
        "bg.empty_location": "이 위치에서 사진을 찾을 수 없습니다.",
        "pers.int.10s": "10초",
        "pers.int.30s": "30초",
        "pers.int.3m": "3분",
        "pers.int.20m": "20분",
        "pers.int.120m": "2시간",
        "pers.int.240m": "4시간",
        "pers.int.720m": "12시간",
        # M9.3 창 색 및 모양 하위 페이지
        "wc.title": "창 테두리, 시작 메뉴 및 작업 표시줄의 색 변경",
        "wc.current_fmt": "현재 색: {name} ({hex})",
        "wc.enable_transparency": "투명 효과 사용(E)",
        "wc.intensity": "색 농도(C):",
        "wc.show_mixer": "색 혼합기 표시(M)",
        "wc.hide_mixer": "색 혼합기 숨기기(M)",
        "wc.hue": "색조(H):",
        "wc.saturation": "채도(S):",
        "wc.brightness": "밝기(B):",
        "wc.btn_save": "변경 내용 저장(S)",
        "wc.btn_cancel": "취소",
        "wc.saved_notice": "창 색 설정을 저장했습니다.",
        "wc.reverted_notice": "창 색 변경을 취소하고 복원했습니다.",
        "wswatch.sky": "하늘",
        "wswatch.twilight": "황혼",
        "wswatch.sea": "바다",
        "wswatch.forest": "숲",
        "wswatch.lime": "라임",
        "wswatch.sun": "태양",
        "wswatch.pumpkin": "호박",
        "wswatch.ruby": "루비",
        "wswatch.fuchsia": "자홍",
        "wswatch.blush": "연분홍",
        "wswatch.violet": "보라",
        "wswatch.lavender": "라벤더",
        "wswatch.taupe": "회갈색",
        "wswatch.chocolate": "초콜릿",
        "wswatch.slate": "슬레이트",
        "wswatch.frost": "서리",
        # M9.7 바탕 화면 아이콘 설정 & 계정 사진 변경
        "dicons.title": "바탕 화면 아이콘 설정",
        "dicons.tab": "바탕 화면 아이콘",
        "dicons.group": "바탕 화면 아이콘",
        "dicons.chk.computer": "컴퓨터(M)",
        "dicons.chk.home": "사용자 파일(U)",
        "dicons.chk.network": "네트워크(N)",
        "dicons.chk.trash": "휴지통(R)",
        "dicons.chk.control_panel": "제어판(O)",
        "dicons.slot.computer": "컴퓨터",
        "dicons.slot.network": "네트워크",
        "dicons.slot.trash_full": "휴지통 (가득 참)",
        "dicons.slot.trash_empty": "휴지통 (비어 있음)",
        "dicons.btn_change": "아이콘 변경(H)...",
        "dicons.btn_restore": "기본값 복원(S)",
        "dicons.allow_theme": "테마에서 바탕 화면 아이콘을 변경할 수 있도록 허용(L)",
        "dicons.btn_ok": "확인",
        "dicons.btn_cancel": "취소",
        "dicons.btn_apply": "적용(A)",
        "dicons.picker_title": "아이콘 변경",
        "dicons.picker_prompt": "이 파일 또는 아이콘 이름에서 찾기:",
        "dicons.picker_browse": "찾아보기(B)...",
        "dicons.picker_select_hint": "아래 목록에서 아이콘을 선택하세요:",
        "dicons.picker_file_title": "사용자 지정 아이콘 이미지 선택",
        "dicons.applied_notice": "바탕 화면 아이콘 설정이 적용되었습니다.",
        "chgpic.title": "계정에 사용할 새 사진 선택",
        "chgpic.hint": "선택한 사진이 시작 화면과 시작 메뉴에 표시됩니다.",
        "chgpic.pwd_protected": "암호로 보호됨",
        "chgpic.browse_more": "더 많은 사진 찾아보기...",
        "chgpic.btn_change": "사진 변경",
        "chgpic.btn_cancel": "취소",
        "usr.link_change_pic": "계정 사진 변경",
        # M13 Track C2 Win7 정밀 복원
        "wc.transparency_tip": "이 컴퓨터에서 투명 효과를 사용하면 성능에 영향을 줄 수 있습니다.",
        "usr.win7.heading": "사용자 계정 변경",
        "usr.win7.change_password": "암호 변경",
        "usr.win7.manage_other": "다른 계정 관리",
        "usr.win7.manage_creds": "자격 증명 및 개인 정보 관리",
        "usr.win7.open_home": "홈 폴더 열기",
        "usr.win7.card_tooltip": "클릭하여 계정 사진 변경 ({user} · {home})",
        "fnt.specimen_alphabet": "abcdefghijklmnopqrstuvwxyz ABCDEFGHIJKLMNOPQRSTUVWXYZ 1234567890.:,;'\"(!?)",
    },
}


# ---------------------------------------------------------------------------
# Shared Low-Level Helpers (Safe FS, GSettings, Subprocess, Color, Cleanup)
# ---------------------------------------------------------------------------

def _c_env() -> dict[str, str]:
    env = os.environ.copy()
    env["LC_ALL"] = "C"
    env["LANG"] = "C"
    return env


def _run_cmd(cmd: list[str], timeout: float = 4.0, force_c_locale: bool = True) -> tuple[int, str]:
    try:
        proc = subprocess.run(
            cmd,
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=timeout,
            env=_c_env() if force_c_locale else None,
            check=False,
        )
        return proc.returncode, proc.stdout
    except Exception:
        return -1, ""


def _clear_box(box: Gtk.Box) -> None:
    child = box.get_first_child()
    while child is not None:
        nxt = child.get_next_sibling()
        box.remove(child)
        child = nxt


def _clear_flowbox(fb: Gtk.FlowBox) -> None:
    child = fb.get_first_child()
    while child is not None:
        nxt = child.get_next_sibling()
        fb.remove(child)
        child = nxt


def _clear_listbox(lb: Gtk.ListBox) -> None:
    child = lb.get_first_child()
    while child is not None:
        nxt = child.get_next_sibling()
        lb.remove(child)
        child = nxt


def _load_gsettings(schema_id: str) -> Gio.Settings | None:
    try:
        src = Gio.SettingsSchemaSource.get_default()
        if src and src.lookup(schema_id, True):
            return Gio.Settings.new(schema_id)
    except Exception:
        pass
    return None


def _schema_has_key(gs: Gio.Settings | None, key: str) -> bool:
    if gs is None:
        return False
    try:
        schema = gs.get_property("settings-schema")
        if schema is not None:
            return bool(schema.has_key(key))
    except Exception:
        pass
    try:
        return key in gs.list_keys()
    except Exception:
        return False


def _hex_to_rgb(hex_str: str) -> tuple[float, float, float]:
    s = (hex_str or "").strip().lstrip("#")
    if len(s) != 6:
        return (0.14, 0.42, 0.70)
    try:
        return (
            int(s[0:2], 16) / 255.0,
            int(s[2:4], 16) / 255.0,
            int(s[4:6], 16) / 255.0,
        )
    except ValueError:
        return (0.14, 0.42, 0.70)


def _natural_sort_key(text: str) -> list[Any]:
    return [int(tok) if tok.isdigit() else tok.lower() for tok in re.split(r"(\d+)", text)]


def _safe_is_dir(path: Path) -> bool:
    try:
        return path.is_dir()
    except OSError:
        return False


def _safe_is_file(path: Path) -> bool:
    try:
        return path.is_file()
    except OSError:
        return False


def _write_text_lf_atomic(path: Path, text: str, mode: int | None = None) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.parent / f".{path.name}.aero7.tmp.{os.getpid()}"
    payload = text.replace("\r\n", "\n").encode("utf-8")
    try:
        tmp.write_bytes(payload)
        if mode is not None:
            try:
                os.chmod(tmp, mode)
            except OSError:
                pass
        os.replace(tmp, path)
    finally:
        try:
            if tmp.exists():
                tmp.unlink()
        except OSError:
            pass


def _clamp_float(val: Any, lo: float, hi: float, default: float) -> float:
    try:
        f = float(val)
        if math.isnan(f) or math.isinf(f):
            return default
        return max(lo, min(hi, f))
    except (TypeError, ValueError):
        return default


def _clamp_int(val: Any, lo: int, hi: int, default: int) -> int:
    try:
        return max(lo, min(hi, int(round(float(val)))))
    except (TypeError, ValueError):
        return default


def _uri_to_local_path(uri: str) -> Path | None:
    raw = (uri or "").strip().strip("'\"")
    if not raw:
        return None
    if raw.startswith("file://"):
        parsed = urllib.parse.urlparse(raw)
        decoded = urllib.parse.unquote(parsed.path)
        return Path(decoded) if decoded else None
    if raw.startswith("/"):
        return Path(raw)
    return None


def _path_to_file_uri(path: Path) -> str:
    try:
        return path.resolve().as_uri()
    except OSError:
        return "file://" + urllib.parse.quote(str(path))


def _config_root() -> Path:
    return Path.home() / ".config" / "aero7-glass"


def _themes_dir() -> Path:
    return _config_root() / "themes"


def _slideshow_config_path() -> Path:
    return _config_root() / "slideshow.json"


def _slideshow_rotator_path() -> Path:
    return _config_root() / "slideshow_rotator.py"


def _systemd_user_dir() -> Path:
    return Path.home() / ".config" / "systemd" / "user"


def _default_backgrounds_dir() -> Path:
    return Path.home() / ".local" / "share" / "backgrounds"


def _aero7_wallpapers_dir() -> Path:
    return _default_backgrounds_dir() / "aero7-glass"


def _active_theme_state_path() -> Path:
    return _config_root() / "active_theme.json"


def _rgb_to_hex(r: float, g: float, b: float) -> str:
    ri = max(0, min(255, int(round(r * 255.0))))
    gi = max(0, min(255, int(round(g * 255.0))))
    bi = max(0, min(255, int(round(b * 255.0))))
    return f"#{ri:02X}{gi:02X}{bi:02X}"


def _hex_to_hsv(hex_str: str) -> tuple[float, float, float]:
    """Convert #RRGGBB to (h_deg [0..360], s_pct [0..100], v_pct [0..100])."""
    r, g, b = _hex_to_rgb(hex_str)
    h, s, v = colorsys.rgb_to_hsv(r, g, b)
    return (h * 360.0, s * 100.0, v * 100.0)


def _hsv_to_hex(h_deg: float, s_pct: float, v_pct: float) -> str:
    """Convert (h_deg [0..360], s_pct [0..100], v_pct [0..100]) to #RRGGBB."""
    h = (float(h_deg) % 360.0) / 360.0
    s = max(0.0, min(1.0, float(s_pct) / 100.0))
    v = max(0.0, min(1.0, float(v_pct) / 100.0))
    r, g, b = colorsys.hsv_to_rgb(h, s, v)
    return _rgb_to_hex(r, g, b)


def _find_win7_swatch_name(hex_str: str, t_fn: Callable[..., str]) -> str:
    norm = (hex_str or "").strip().upper()
    for sw_key, sw_hex in WIN7_GLASS_SWATCHES:
        if sw_hex.upper() == norm:
            return t_fn(f"wswatch.{sw_key}")
    return t_fn("pers.bottom.color_custom", hex=norm or "#74B8FC")


def _find_matching_win7_swatch_hex(hex_str: str) -> str:
    """Return exact matching Win7 swatch hex or the perceptually closest HSV/RGB swatch."""
    norm = (hex_str or "#74B8FC").strip().upper()
    for _sw_key, sw_hex in WIN7_GLASS_SWATCHES:
        if sw_hex.upper() == norm:
            return sw_hex.upper()
    r0, g0, b0 = _hex_to_rgb(norm)
    h0, s0, v0 = colorsys.rgb_to_hsv(r0, g0, b0)
    best_hex = WIN7_GLASS_SWATCHES[0][1].upper()
    best_dist = 1e9
    for _sw_key, sw_hex in WIN7_GLASS_SWATCHES:
        r1, g1, b1 = _hex_to_rgb(sw_hex)
        if s0 < 0.14:
            # Neutral / grey tints: compare directly in RGB space
            dist = (r0 - r1) ** 2 + (g0 - g1) ** 2 + (b0 - b1) ** 2
        else:
            h1, s1, v1 = colorsys.rgb_to_hsv(r1, g1, b1)
            dh = abs(h0 - h1)
            if dh > 0.5:
                dh = 1.0 - dh
            # Strongly weight hue affinity so blues always map to Sky/Twilight/Sea, never Lavender
            hue_pen = (dh * 4.4) ** 2 if s1 >= 0.14 else 1.8
            dist = hue_pen + 0.55 * (s0 - s1) ** 2 + 0.35 * (v0 - v1) ** 2
        if dist < best_dist:
            best_dist = dist
            best_hex = sw_hex.upper()
    return best_hex


def _read_transparency_enabled(aero_gs: Gio.Settings | None) -> bool:
    """Read enable-glass-transparency safely, falling back to opacity threshold on old schemas."""
    if aero_gs is None:
        return True
    try:
        if _schema_has_key(aero_gs, "enable-glass-transparency"):
            return bool(aero_gs.get_boolean("enable-glass-transparency"))
        g_op = float(aero_gs.get_double("glass-opacity")) if _schema_has_key(aero_gs, "glass-opacity") else 0.34
        w_op = (
            float(aero_gs.get_double("window-glass-opacity"))
            if _schema_has_key(aero_gs, "window-glass-opacity")
            else 0.26
        )
        return not (g_op >= 0.82 and w_op >= 0.72)
    except Exception:
        return True


def _write_transparency_enabled(
    aero_gs: Gio.Settings | None,
    enabled: bool,
    fallback_intensity: float = 0.30,
    fallback_blur: tuple[int, int] = (26, 22),
) -> None:
    """Write enable-glass-transparency, or fall back smoothly to opacity/blur on older schemas."""
    if aero_gs is None:
        return
    try:
        if _schema_has_key(aero_gs, "enable-glass-transparency"):
            aero_gs.set_boolean("enable-glass-transparency", bool(enabled))
            return
        if not enabled:
            if _schema_has_key(aero_gs, "glass-opacity"):
                aero_gs.set_double("glass-opacity", 0.85)
            if _schema_has_key(aero_gs, "window-glass-opacity"):
                aero_gs.set_double("window-glass-opacity", 0.75)
            if _schema_has_key(aero_gs, "blur-radius"):
                aero_gs.set_int("blur-radius", 0)
            if _schema_has_key(aero_gs, "window-blur-radius"):
                aero_gs.set_int("window-blur-radius", 0)
        else:
            t_val = _clamp_float(fallback_intensity, 0.0, 1.0, 0.30)
            g_op = round(0.12 + t_val * (0.80 - 0.12), 2)
            w_op = round(0.10 + t_val * (0.70 - 0.10), 2)
            if _schema_has_key(aero_gs, "glass-opacity"):
                aero_gs.set_double("glass-opacity", _clamp_float(g_op, 0.12, 0.85, 0.34))
            if _schema_has_key(aero_gs, "window-glass-opacity"):
                aero_gs.set_double("window-glass-opacity", _clamp_float(w_op, 0.10, 0.75, 0.26))
            if _schema_has_key(aero_gs, "blur-radius"):
                aero_gs.set_int("blur-radius", _clamp_int(fallback_blur[0], 0, 64, 10))
            if _schema_has_key(aero_gs, "window-blur-radius"):
                aero_gs.set_int("window-blur-radius", _clamp_int(fallback_blur[1], 0, 48, 6))
    except Exception:
        pass


# ---------------------------------------------------------------------------
# Cross-Track Decoupled Interop Helpers (pages_hardware.py) & Scoped B-2 CSS
# ---------------------------------------------------------------------------

_B2_CSS_LOADED: bool = False

# Priority 809 fallback for Track B-1 frozen classes (yields automatically to
# aero7_chrome.css @ 810 & controlpanel.css @ 815 when present).
_B2_FALLBACK_CSS: str = """
.aero7-win7-propsheet {
  padding: 10px 12px 8px 12px;
  background-color: #f0f0f0;
  color: #101820;
}
.aero7-win7-propsheet .aero7-dialog-footer {
  padding: 8px 0 0 0;
  background-color: #f0f0f0;
  border-top: none;
  box-shadow: none;
}
scale.aero7-win7-scale > trough {
  min-height: 4px;
  border-radius: 1px;
  border: 1px solid #b0b8c2;
  background-color: #e7eaee;
  background-image: none;
  box-shadow: inset 0 1px 1px rgba(0, 0, 0, 0.12);
}
scale.aero7-win7-scale > trough > highlight {
  border: none;
  background-color: transparent;
  background-image: none;
  box-shadow: none;
}
scale.aero7-win7-scale > trough > slider {
  min-width: 11px;
  min-height: 20px;
  margin: -8px 0;
  border-radius: 2px 2px 4px 4px;
  border: 1px solid #8e98a4;
  background-color: #e6e9ed;
  background-image: linear-gradient(to bottom, #f2f2f2 0%, #e6e9ed 48%, #d8dde3 100%);
  box-shadow: inset 0 1px 0 rgba(255, 255, 255, 0.94);
}
scale.aero7-win7-scale > trough > slider:hover {
  border-color: #3c7fb1;
  background-image: linear-gradient(to bottom, #f2faff 0%, #e6f4ff 48%, #c8e6fb 100%);
}
.cp-win7-sunken-list {
  border-top: 1px solid #828790;
  border-left: 1px solid #828790;
  border-right: 1px solid #c8cfd8;
  border-bottom: 1px solid #c8cfd8;
  border-radius: 0;
  background-color: #ffffff;
  box-shadow: inset 0 1px 1px rgba(0, 0, 0, 0.06);
}
button.cp-win7-link, .cp-win7-link {
  min-height: 0;
  min-width: 0;
  padding: 1px 2px;
  border: none;
  border-radius: 0;
  background-color: transparent;
  background-image: none;
  box-shadow: none;
  color: #0066cc;
  font-size: 9.2pt;
  font-weight: 400;
}
button.cp-win7-link:hover, .cp-win7-link:hover {
  color: #3399ff;
  text-decoration-line: underline;
}
button.cp-win7-theme-tile {
  min-width: 114px;
  padding: 5px 2px 4px 2px;
  border-radius: 2px;
  border: 1px solid transparent;
  background-color: transparent;
  background-image: none;
  box-shadow: none;
}
button.cp-win7-theme-tile:hover {
  border-color: #b8d6fb;
  background-color: #eef6ff;
  background-image: linear-gradient(to bottom, rgba(244, 250, 255, 0.92) 0%, rgba(224, 240, 254, 0.88) 100%);
}
button.cp-win7-theme-tile.selected {
  border-color: #84acdd;
  background-color: #d1e6ff;
  background-image: linear-gradient(to bottom, #e8f3ff 0%, #d1e6ff 100%);
}
button.cp-win7-bottom-tile {
  min-width: 140px;
  padding: 6px 10px;
  border-radius: 2px;
  border: 1px solid transparent;
  background-color: transparent;
  background-image: none;
  box-shadow: none;
}
button.cp-win7-bottom-tile:hover {
  border-color: #b8d6fb;
  background-color: #eef6ff;
  background-image: linear-gradient(to bottom, rgba(245, 250, 255, 0.94) 0%, rgba(222, 239, 254, 0.92) 100%);
}
label.cp-win7-bottom-tile-title {
  color: #0066cc;
  font-size: 9.2pt;
  font-weight: 400;
}
label.cp-win7-bottom-tile-sub {
  color: #5a6573;
  font-size: 8.3pt;
  font-weight: 400;
}
"""

# Priority 816 strictly scoped .cp-b2-* refinements (never overrides shared
# controlpanel.css classes globally; only tightens Track B-2 Personalize views).
_B2_SCOPED_CSS: str = """
.cp-b2-pers-pane {
  background-color: #ffffff;
  padding: 14px 18px 12px 18px;
}
.cp-b2-gallery-frame {
  border: 1px solid #c6d0dc;
  border-radius: 0;
  background-color: #ffffff;
  box-shadow: none;
}
.cp-b2-gallery-inner {
  padding: 8px 8px 10px 8px;
  background-color: #ffffff;
}
label.cp-b2-group-title {
  color: #003399;
  font-size: 9.4pt;
  font-weight: 400;
}
.cp-b2-group-rule {
  min-height: 1px;
  background-color: #dce4ec;
  background-image: none;
}
button.cp-win7-theme-tile.cp-b2-theme-tile {
  min-width: 106px;
  padding: 4px 2px 4px 2px;
}
label.cp-b2-theme-title {
  color: #1e1e1e;
  font-size: 8.6pt;
  font-weight: 400;
}
.cp-b2-bottom-bar {
  padding: 6px 8px 2px 8px;
}
button.cp-win7-bottom-tile.cp-b2-bottom-tile {
  padding: 6px 12px 5px 12px;
}
.cp-b2-action-footer {
  min-height: 48px;
  padding: 10px 22px;
  background-color: #f0f0f0;
  border-top: 1px solid #dfdfdf;
  box-shadow: inset 0 1px 0 rgba(255, 255, 255, 0.72);
}
button.aero7-win7-btn.cp-b2-compact-btn {
  min-height: 24px;
  min-width: 78px;
  padding: 1px 10px;
  font-size: 9.2pt;
}
dropdown.cp-dropdown.cp-b2-compact-dd > button {
  min-height: 24px;
  min-width: 150px;
  padding: 1px 8px;
  font-size: 9pt;
}
.cp-b2-bg-pane {
  background-color: #ffffff;
  padding: 16px 24px 12px 24px;
}
.cp-b2-bg-scroll {
  border-top: 1px solid #828790;
  border-left: 1px solid #828790;
  border-right: 1px solid #c8cfd8;
  border-bottom: 1px solid #c8cfd8;
  border-radius: 0;
  background-color: #ffffff;
  box-shadow: inset 0 1px 1px rgba(0, 0, 0, 0.05);
}
.cp-b2-bg-inner {
  padding: 10px 12px 14px 12px;
  background-color: #ffffff;
}
button.cp-b2-bg-group-btn {
  min-height: 22px;
  min-width: 0;
  padding: 1px 6px 1px 2px;
  margin: 0;
  border: 1px solid transparent;
  border-radius: 2px;
  background-color: transparent;
  background-image: none;
  box-shadow: none;
}
button.cp-b2-bg-group-btn:hover {
  border-color: #b8d6fb;
  background-color: #eef6ff;
}
label.cp-b2-bg-tri {
  color: #364c66;
  font-size: 8.2pt;
  min-width: 12px;
}
.cp-b2-bg-tile-wrap {
  padding: 4px;
  border-radius: 2px;
  border: 1px solid transparent;
  background-color: transparent;
  transition: background-color 90ms ease, border-color 90ms ease;
}
.cp-b2-bg-tile-wrap:hover {
  border-color: #9ec8f0;
  background-color: #eef6ff;
  background-image: linear-gradient(to bottom, #f6fbff 0%, #e4f2ff 100%);
  box-shadow: inset 0 0 0 1px rgba(255, 255, 255, 0.90);
}
.cp-b2-bg-tile-wrap.selected {
  border-color: #3399ff;
  background-color: #d6ebff;
  background-image: linear-gradient(to bottom, #eaf5ff 0%, #cce6ff 100%);
  box-shadow: inset 0 0 0 1px rgba(255, 255, 255, 0.90), 0 0 4px rgba(51, 153, 255, 0.34);
}
button.cp-b2-bg-tile-btn {
  padding: 0;
  border-radius: 0;
  border: 1px solid #a2aebc;
  background-color: transparent;
  background-image: none;
  box-shadow: none;
}
button.cp-b2-bg-tile-btn:hover {
  border-color: #4690d8;
}
.cp-b2-bg-tile-wrap checkbutton.cp-b2-bg-tile-check {
  opacity: 0;
  transition: opacity 90ms ease;
}
.cp-b2-bg-tile-wrap:hover checkbutton.cp-b2-bg-tile-check,
.cp-b2-bg-tile-wrap.selected checkbutton.cp-b2-bg-tile-check,
.cp-b2-bg-tile-wrap checkbutton.cp-b2-bg-tile-check:checked {
  opacity: 1;
}
checkbutton.cp-b2-bg-tile-check > check {
  min-width: 14px;
  min-height: 14px;
  margin-right: 0;
  border-radius: 1px;
  border: 1px solid #4c749c;
  background-color: #ffffff;
  background-image: linear-gradient(to bottom, #f4f8fc 0%, #ffffff 100%);
  box-shadow: 0 1px 2px rgba(0, 0, 0, 0.30);
}
checkbutton.cp-b2-bg-tile-check > check:checked {
  border-color: #2b74b8;
  background-color: #e6f4ff;
  background-image: linear-gradient(to bottom, #e4f4ff 0%, #ffffff 100%);
  color: #165ca8;
  -gtk-icon-source: -gtk-icontheme("object-select-symbolic");
  -gtk-icon-size: 12px;
}
button.cp-b2-pos-combo {
  min-height: 44px;
  min-width: 180px;
  padding: 4px 8px 4px 5px;
  border-radius: 2px;
  border: 1px solid #707070;
  background-color: #ececec;
  background-image: linear-gradient(
    to bottom,
    #f6f6f6 0%,
    #eeeeee 47%,
    #e0e0e0 50%,
    #d2d2d2 100%
  );
  box-shadow: inset 0 1px 0 rgba(255, 255, 255, 0.92);
  color: #101820;
  font-size: 9.2pt;
  font-weight: 400;
}
button.cp-b2-pos-combo:hover {
  border-color: #3c7fb1;
  background-image: linear-gradient(
    to bottom,
    #eaf6fd 0%,
    #d9f0fc 47%,
    #bee6fd 50%,
    #a7d9f5 100%
  );
}
button.cp-b2-pos-combo:active,
button.cp-b2-pos-combo.open {
  border-color: #2c628b;
  background-image: linear-gradient(
    to bottom,
    #e5f4fc 0%,
    #c4e5f6 47%,
    #98d1ef 50%,
    #68b3db 100%
  );
}
button.cp-b2-pos-combo:disabled {
  border-color: #adb2b5;
  background-color: #f4f4f4;
  background-image: none;
  color: #838a92;
  box-shadow: none;
}
label.cp-b2-pos-arrow {
  color: #18222c;
  font-size: 8.6pt;
}
button.cp-b2-pos-combo:disabled label.cp-b2-pos-arrow {
  color: #838a92;
}
popover.cp-b2-pos-popover > contents {
  padding: 2px;
  border-radius: 0;
  border: 1px solid #7a8a9a;
  background-color: #ffffff;
  background-image: none;
  box-shadow: 2px 3px 8px rgba(0, 0, 0, 0.24);
}
button.cp-b2-pos-item {
  min-height: 40px;
  padding: 3px 10px 3px 5px;
  border-radius: 1px;
  border: 1px solid transparent;
  background-color: transparent;
  background-image: none;
  box-shadow: none;
  color: #101820;
  font-size: 9.2pt;
  font-weight: 400;
}
button.cp-b2-pos-item:hover {
  border-color: #7da2ce;
  background-color: #e4f2ff;
  background-image: linear-gradient(to bottom, #eef7ff 0%, #cfe6fd 100%);
  box-shadow: inset 0 0 0 1px rgba(255, 255, 255, 0.88);
}
button.cp-b2-pos-item.selected {
  border-color: #3399ff;
  background-color: #3399ff;
  background-image: none;
  color: #ffffff;
}
button.cp-b2-pos-item.selected label {
  color: #ffffff;
}
.cp-b2-wc-pane {
  background-color: #ffffff;
  padding: 18px 28px 16px 28px;
}
.cp-b2-wc-column {
  background-color: transparent;
}
button.cp-b2-swatch-btn {
  padding: 4px;
  border-radius: 3px;
  border: 1px solid transparent;
  background-color: transparent;
  background-image: none;
  box-shadow: none;
  transition: all 90ms ease;
}
button.cp-b2-swatch-btn:hover {
  border-color: #7eb8ea;
  background-color: #eef7ff;
  box-shadow: inset 0 0 0 1px rgba(255, 255, 255, 0.92);
}
button.cp-b2-swatch-btn.selected {
  border-color: #3399ff;
  background-color: #d6ecff;
  background-image: linear-gradient(to bottom, #ecf6ff 0%, #cce6ff 100%);
  box-shadow:
    inset 0 0 0 1px rgba(255, 255, 255, 0.92),
    0 0 5px rgba(51, 153, 255, 0.45);
}
label.cp-b2-wc-tip {
  color: #364452;
  font-size: 8.8pt;
  font-weight: 400;
}
scale.cp-b2-win7-scale trough {
  min-height: 4px;
  min-width: 4px;
  border-radius: 1px;
  border: 1px solid #b4bcc4;
  background-color: #e7eaee;
  background-image: none;
  box-shadow: inset 0 1px 1px rgba(0, 0, 0, 0.12);
}
scale.cp-b2-win7-scale highlight,
scale.cp-b2-win7-scale trough > highlight,
scale.cp-b2-win7-scale contents > trough > highlight {
  border: none;
  border-radius: 0;
  background-color: transparent;
  background-image: none;
  box-shadow: none;
}
scale.cp-b2-win7-scale slider,
scale.cp-b2-win7-scale trough > slider,
scale.cp-b2-win7-scale contents > trough > slider {
  min-width: 11px;
  min-height: 20px;
  margin: -8px 0;
  border-radius: 2px 2px 6px 6px;
  border: 1px solid #86909c;
  background-color: #e8ecef;
  background-image: linear-gradient(
    to bottom,
    #f8f9fa 0%,
    #eaedf0 46%,
    #d8dde3 100%
  );
  box-shadow: inset 0 1px 0 rgba(255, 255, 255, 0.96);
}
scale.cp-b2-win7-scale slider:hover,
scale.cp-b2-win7-scale trough > slider:hover {
  border-color: #3c7fb1;
  background-color: #e6f4ff;
  background-image: linear-gradient(
    to bottom,
    #f4fbff 0%,
    #e4f3ff 48%,
    #c4e4fc 100%
  );
  box-shadow:
    inset 0 1px 0 rgba(255, 255, 255, 0.96),
    0 0 3px rgba(51, 153, 255, 0.42);
}
scale.cp-b2-win7-scale slider:active,
scale.cp-b2-win7-scale trough > slider:active {
  border-color: #2c628b;
  background-image: linear-gradient(
    to bottom,
    #e5f4fc 0%,
    #c4e5f6 48%,
    #98d1ef 52%,
    #68b3db 100%
  );
}
button.cp-b2-mixer-toggle {
  min-height: 22px;
  padding: 2px 6px 2px 0;
  border: none;
  border-radius: 0;
  background-color: transparent;
  background-image: none;
  box-shadow: none;
  color: #141c24;
  font-size: 9.2pt;
  font-weight: 400;
}
button.cp-b2-mixer-toggle:hover {
  color: #0066cc;
}
.cp-b2-mixer-pane {
  padding: 6px 0 4px 0;
  background-color: transparent;
  border: none;
}
label.cp-b2-wc-label {
  color: #141c24;
  font-size: 9.2pt;
  font-weight: 400;
}
label.cp-b2-wc-val {
  color: #465668;
  font-size: 8.6pt;
  font-weight: 400;
  min-width: 38px;
}
.cp-b2-users-pane {
  background-color: #ffffff;
  padding: 18px 28px 20px 26px;
}
button.cp-b2-user-card {
  min-width: 214px;
  min-height: 86px;
  padding: 9px 16px 9px 10px;
  border-radius: 3px;
  border: 1px solid #d4e4f4;
  background-color: #f4f9ff;
  background-image: linear-gradient(
    to bottom,
    #f8fbff 0%,
    #eef6fe 52%,
    #e6f0fc 100%
  );
  box-shadow: inset 0 1px 0 rgba(255, 255, 255, 0.94);
}
button.cp-b2-user-card:hover {
  border-color: #7eb4e6;
  background-image: linear-gradient(
    to bottom,
    #f9fdff 0%,
    #e2f1fe 100%
  );
  box-shadow:
    inset 0 0 0 1px rgba(255, 255, 255, 0.95),
    0 0 4px rgba(51, 153, 255, 0.28);
}
button.cp-b2-user-card:active {
  border-color: #5b9bd5;
  background-image: linear-gradient(to bottom, #e6f3ff 0%, #d4e9fd 100%);
}
label.cp-b2-user-card-name {
  color: #0d1620;
  font-size: 10.6pt;
  font-weight: 600;
}
label.cp-b2-user-card-meta {
  color: #364250;
  font-size: 8.8pt;
  font-weight: 400;
}
.cp-b2-dicons-sheet {
  padding: 10px 12px 10px 12px;
  background-color: #ffffff;
}
.cp-b2-dicons-group-inner {
  padding: 6px 10px 10px 10px;
}
button.cp-b2-dicons-slot {
  min-width: 66px;
  padding: 5px 2px 4px 2px;
  border-radius: 1px;
  border: 1px solid transparent;
  background-color: transparent;
  background-image: none;
  box-shadow: none;
}
button.cp-b2-dicons-slot:hover {
  border-color: #a4ccf2;
  background-color: #eef7ff;
}
button.cp-b2-dicons-slot.selected {
  border-color: #3399ff;
  background-color: #cde8ff;
  box-shadow: inset 0 0 0 1px rgba(255, 255, 255, 0.72);
}
.cp-b2-chgpic-column {
  padding: 20px 28px 18px 28px;
  background-color: #ffffff;
}
button.cp-b2-chgpic-tile {
  padding: 2px;
  border-radius: 2px;
  border: 2px solid transparent;
  background-color: transparent;
  background-image: none;
  box-shadow: none;
  transition: all 80ms ease;
}
button.cp-b2-chgpic-tile:hover {
  border-color: #7eb8ea;
  background-color: #edf7ff;
}
button.cp-b2-chgpic-tile.selected {
  border-color: #3399ff;
  background-color: #cde8ff;
  box-shadow:
    inset 0 0 0 1px rgba(255, 255, 255, 0.90),
    0 0 5px rgba(51, 153, 255, 0.48);
}
.cp-b2-fonts-pane {
  background-color: #ffffff;
  padding: 14px 20px 16px 20px;
}
.cp-b2-fonts-section {
  padding: 4px 0 6px 0;
  border: none;
  background-color: transparent;
  background-image: none;
  box-shadow: none;
}
.cp-b2-font-canvas-frame {
  border-top: 1px solid #828790;
  border-left: 1px solid #828790;
  border-right: 1px solid #c8cfd8;
  border-bottom: 1px solid #c8cfd8;
  border-radius: 0;
  background-color: #ffffff;
  box-shadow: inset 0 1px 1px rgba(0, 0, 0, 0.05);
}
"""


def _load_b2_css(provider: Gtk.CssProvider, css: str) -> None:
    if hasattr(provider, "load_from_string"):
        provider.load_from_string(css)
    else:
        provider.load_from_data(css.encode("utf-8"))


def _ensure_personalize_b2_css() -> None:
    """Mount lightweight fallback (809) & strictly scoped .cp-b2-* CSS (816) once per display."""
    global _B2_CSS_LOADED
    if _B2_CSS_LOADED:
        return
    display = Gdk.Display.get_default()
    if display is None:
        return
    try:
        fb = Gtk.CssProvider()
        _load_b2_css(fb, _B2_FALLBACK_CSS)
        Gtk.StyleContext.add_provider_for_display(
            display,
            fb,
            Gtk.STYLE_PROVIDER_PRIORITY_USER + 9,
        )
        scoped = Gtk.CssProvider()
        _load_b2_css(scoped, _B2_SCOPED_CSS)
        Gtk.StyleContext.add_provider_for_display(
            display,
            scoped,
            Gtk.STYLE_PROVIDER_PRIORITY_USER + 16,
        )
        _B2_CSS_LOADED = True
    except Exception:
        pass


def open_mouse_pointers_dialog(win: Any) -> None:
    """Open Mouse Properties dialog at Pointers tab (Track B-3), falling back to mouse sub-page."""
    fn = getattr(pages_hardware, "open_mouse_properties_dialog", None)
    if callable(fn):
        try:
            fn(win, initial_tab="pointers")
            return
        except TypeError:
            try:
                fn(win)
                return
            except Exception:
                pass
        except Exception:
            pass
    win.navigate("mouse", record_history=True)


def open_sound_properties_from_personalize(
    win: Any,
    on_applied: Callable[[], None] | None = None,
) -> None:
    """
    Frozen cross-track contract (Track B-2 -> Track B-3):
    Open the classic 4-tab Windows 7 Sound Properties modal dialog positioned on the
    'Sounds' tab with an on_applied callback that refreshes Personalization's bottom
    bar subtitle; fall back cleanly to personalization_sound if unavailable.
    """
    fn = getattr(pages_hardware, "open_sound_properties_dialog", None)
    if callable(fn):
        try:
            fn(win, initial_tab="sounds", on_applied=on_applied)
            return
        except TypeError:
            try:
                fn(win, initial_tab="sounds")
                return
            except TypeError:
                try:
                    fn(win)
                    return
                except Exception:
                    pass
        except Exception:
            pass
    win.navigate("personalization_sound", record_history=True)


def get_active_sound_scheme_id() -> str:
    """Read current active sound scheme ID via Track C helper or org.gnome.desktop.sound."""
    fn = getattr(pages_hardware, "get_active_sound_scheme_summary", None)
    if callable(fn):
        try:
            res = fn()
            if isinstance(res, tuple) and len(res) >= 1 and isinstance(res[0], str) and res[0].strip():
                return res[0].strip()
        except Exception:
            pass
    snd_gs = _load_gsettings("org.gnome.desktop.sound")
    if snd_gs is None:
        return "Aero7-Sounds"
    try:
        if _schema_has_key(snd_gs, "event-sounds") and not snd_gs.get_boolean("event-sounds"):
            return "__none__"
        if _schema_has_key(snd_gs, "theme-name"):
            return (snd_gs.get_string("theme-name") or "").strip() or "Aero7-Sounds"
    except Exception:
        pass
    return "Aero7-Sounds"


def get_active_sound_scheme_summary(t_fn: Callable[..., str]) -> str:
    """Resolve human-readable sound scheme summary via Track C helper or GSettings fallback."""
    fn = getattr(pages_hardware, "get_active_sound_scheme_summary", None)
    if callable(fn):
        try:
            res = fn()
            if isinstance(res, tuple) and len(res) >= 2:
                sid = str(res[0] or "").strip()
                lbl = str(res[1] or "").strip()
                if lbl:
                    return lbl
                if sid in SOUND_SCHEME_LABEL_MAP:
                    return t_fn(SOUND_SCHEME_LABEL_MAP[sid])
            elif isinstance(res, str) and res.strip():
                return res.strip()
        except Exception:
            pass
    scheme_id = get_active_sound_scheme_id()
    lbl_key = SOUND_SCHEME_LABEL_MAP.get(scheme_id)
    if lbl_key:
        return t_fn(lbl_key)
    return scheme_id or t_fn("pers.snd.default")


def apply_sound_scheme(scheme_id: str) -> bool:
    """Apply a Win7/Aero7 sound scheme via Track C helper or org.gnome.desktop.sound fallback."""
    fn = getattr(pages_hardware, "apply_sound_scheme", None)
    if callable(fn):
        try:
            fn(scheme_id)
            return True
        except Exception:
            pass
    snd_gs = _load_gsettings("org.gnome.desktop.sound")
    if snd_gs is None:
        return False
    try:
        is_silent = (not scheme_id) or (scheme_id in ("__none__", "none"))
        if _schema_has_key(snd_gs, "event-sounds"):
            snd_gs.set_boolean("event-sounds", not is_silent)
        if _schema_has_key(snd_gs, "theme-name"):
            snd_gs.set_string("theme-name", "" if is_silent else str(scheme_id))
        return True
    except Exception:
        return False


def _read_desktop_custom_icons(aero_gs: Gio.Settings | None) -> dict[str, str]:
    """Read desktop-custom-icons JSON map safely from GSettings."""
    if aero_gs is None or not _schema_has_key(aero_gs, "desktop-custom-icons"):
        return {}
    try:
        raw = aero_gs.get_string("desktop-custom-icons") or ""
        if not raw.strip():
            return {}
        parsed = json.loads(raw)
        if isinstance(parsed, dict):
            return {
                str(k): str(v).strip()
                for k, v in parsed.items()
                if isinstance(k, str) and isinstance(v, str) and str(v).strip()
            }
    except Exception:
        pass
    return {}


def load_active_theme_state() -> dict[str, Any]:
    path = _active_theme_state_path()
    if not _safe_is_file(path):
        return {}
    try:
        raw = json.loads(path.read_text(encoding="utf-8"))
        return raw if isinstance(raw, dict) else {}
    except (OSError, ValueError, TypeError):
        return {}


def save_active_theme_state(state: dict[str, Any]) -> None:
    try:
        _write_text_lf_atomic(
            _active_theme_state_path(),
            json.dumps(state, indent=2, ensure_ascii=False) + "\n",
        )
    except OSError:
        pass


def cleanup_personalize_timers(win: Any) -> None:
    """Cancel any pending timers owned by pages_personalize on window close."""
    timers: dict[str, int] | None = getattr(win, "_pers_timers", None)
    if not timers:
        return
    for tid in list(timers.values()):
        if tid:
            try:
                GLib.source_remove(tid)
            except Exception:
                pass
    timers.clear()


# ---------------------------------------------------------------------------
# Backend 1: User Avatars Discovery, 128x128 Center-Crop & AccountsService
# ---------------------------------------------------------------------------

def _avatar_search_dirs() -> list[Path]:
    home = Path.home()
    here = Path(__file__).resolve()
    cands = [
        home / ".local" / "share" / "aero7-avatars",
        Path("/usr/share/aero7-avatars"),
        Path("/usr/local/share/aero7-avatars"),
        here.parents[3] / "dist" / "avatars" if len(here.parents) >= 4 else here.parent,
    ]
    out: list[Path] = []
    seen: set[str] = set()
    for d in cands:
        key = str(d)
        if key not in seen:
            seen.add(key)
            out.append(d)
    return out


def format_avatar_label(path: Path) -> str:
    stem = path.stem
    low = stem.lower()
    if low == "user":
        return "Default User"
    if low == "guest":
        return "Guest"
    m = re.fullmatch(r"usertile(\d+)", low)
    if m:
        return f"Win7 Tile #{int(m.group(1))}"
    if low.startswith("aero7-"):
        words = [w.capitalize() for w in stem[6:].replace("_", "-").split("-") if w]
        return " ".join(words) if words else stem
    words = [w.capitalize() for w in re.split(r"[-_\s]+", stem) if w]
    return " ".join(words) if words else stem


def discover_avatars() -> list[dict[str, Any]]:
    """
    Scan ~/.local/share/aero7-avatars/ (and fallbacks) safely.
    Returns list of dicts: {path, name, label, group ('aero7'|'win7')}.
    """
    found: list[dict[str, Any]] = []
    seen_names: set[str] = set()

    for base_dir in _avatar_search_dirs():
        if not _safe_is_dir(base_dir):
            continue
        try:
            entries = list(base_dir.iterdir())
        except OSError:
            continue
        for entry in entries:
            try:
                if not entry.is_file():
                    continue
                if entry.suffix.lower() not in IMAGE_EXTS:
                    continue
                fname = entry.name
                if fname.startswith(".") or fname.lower() in seen_names:
                    continue
                seen_names.add(fname.lower())
                group = "aero7" if fname.lower().startswith("aero7-") else "win7"
                found.append(
                    {
                        "path": entry,
                        "name": fname,
                        "label": format_avatar_label(entry),
                        "group": group,
                    }
                )
            except OSError:
                continue
        if found:
            break

    # Final fallback: single bundled user-avatar.png if library directory is absent
    if not found:
        for fb in (
            Path(__file__).resolve().parent.parent / "common" / "assets" / "user-avatar.png",
            Path.home() / ".local" / "share" / "aero7-apps" / "common" / "assets" / "user-avatar.png",
            Path.home()
            / ".local"
            / "share"
            / "gnome-shell"
            / "extensions"
            / "aero7-glass@aero7-theme"
            / "assets"
            / "user-avatar.png",
        ):
            if _safe_is_file(fb):
                found.append(
                    {
                        "path": fb,
                        "name": fb.name,
                        "label": format_avatar_label(fb),
                        "group": "aero7",
                    }
                )
                break

    # Sort: Aero7 Glass open-source tiles and Classic Win7 tiles in natural numeric order
    def _sort_key(item: dict[str, Any]) -> tuple[int, list[Any]]:
        grp_ord = 0 if item["group"] == "win7" else 1
        name_low = item["name"].lower()
        if name_low == "user.png":
            return (0, [0, "user"])
        if name_low == "guest.png":
            return (0, [1, "guest"])
        return (grp_ord, [2, *_natural_sort_key(item["name"])])

    found.sort(key=_sort_key)
    return found


def _load_square_cropped_pixbuf(src_path: Path, size: int) -> GdkPixbuf.Pixbuf | None:
    """Load an image, respect EXIF orientation, center-crop to square, and scale."""
    try:
        pb = GdkPixbuf.Pixbuf.new_from_file(str(src_path))
    except Exception:
        return None
    if pb is None:
        return None
    try:
        oriented = pb.apply_embedded_orientation()
        if oriented is not None:
            pb = oriented
    except Exception:
        pass
    w = pb.get_width()
    h = pb.get_height()
    if w <= 0 or h <= 0:
        return None
    side = min(w, h)
    x = max(0, (w - side) // 2)
    y = max(0, (h - side) // 2)
    try:
        square = pb.new_subpixbuf(x, y, side, side) if (w != h) else pb
        if square.get_width() == size and square.get_height() == size:
            return square
        return square.scale_simple(size, size, GdkPixbuf.InterpType.HYPER)
    except Exception:
        return None


def save_avatar_as_face(src_path: Path, target_path: Path | None = None) -> tuple[bool, str]:
    """
    Center-crop and scale `src_path` to a 128x128 PNG and atomically save as `~/.face`
    (also refreshes `~/.face.icon` if present so legacy greeter lookups never read stale data).
    Returns `(ok, error_message)`.
    """
    face_path = target_path or (Path.home() / ".face")
    if not _safe_is_file(src_path):
        return False, f"File not found: {src_path}"

    scaled = _load_square_cropped_pixbuf(src_path, 128)
    if scaled is None:
        return False, f"Unsupported or unreadable image: {src_path.name}"

    tmp_path = face_path.parent / f".face.aero7.tmp.{os.getpid()}"
    try:
        face_path.parent.mkdir(parents=True, exist_ok=True)
        scaled.savev(str(tmp_path), "png", [], [])
        try:
            os.chmod(tmp_path, 0o644)
        except OSError:
            pass
        os.replace(tmp_path, face_path)

        # Keep pre-existing ~/.face.icon in lockstep so no stale dotfile shadows ~/.face
        if face_path.name == ".face":
            face_icon_path = face_path.parent / ".face.icon"
            if _safe_is_file(face_icon_path) and not face_icon_path.is_symlink():
                tmp_icon = face_path.parent / f".face.icon.aero7.tmp.{os.getpid()}"
                try:
                    shutil.copy2(face_path, tmp_icon)
                    try:
                        os.chmod(tmp_icon, 0o644)
                    except OSError:
                        pass
                    os.replace(tmp_icon, face_icon_path)
                except OSError:
                    try:
                        if tmp_icon.exists():
                            tmp_icon.unlink()
                    except OSError:
                        pass
        return True, ""
    except (OSError, GLib.Error) as exc:
        return False, str(exc)
    except Exception as exc:
        return False, str(exc)
    finally:
        try:
            if tmp_path.exists():
                tmp_path.unlink()
        except OSError:
            pass


def _resolve_accounts_user_obj_path(
    conn: Any,
    uid: int,
    username: str | None = None,
) -> str:
    """Resolve `/org/freedesktop/Accounts/User<uid>` via system D-Bus FindUserById/Name."""
    fallback = f"/org/freedesktop/Accounts/User{uid}"
    if conn is None:
        return fallback
    try:
        res = conn.call_sync(
            "org.freedesktop.Accounts",
            "/org/freedesktop/Accounts",
            "org.freedesktop.Accounts",
            "FindUserById",
            GLib.Variant("(x)", (int(uid),)),
            GLib.VariantType("(o)"),
            Gio.DBusCallFlags.NONE,
            4000,
            None,
        )
        if res is not None:
            obj_path = str(res.unpack()[0])
            if obj_path.startswith("/org/freedesktop/Accounts/"):
                return obj_path
    except Exception:
        pass
    if username:
        try:
            res = conn.call_sync(
                "org.freedesktop.Accounts",
                "/org/freedesktop/Accounts",
                "org.freedesktop.Accounts",
                "FindUserByName",
                GLib.Variant("(s)", (str(username),)),
                GLib.VariantType("(o)"),
                Gio.DBusCallFlags.NONE,
                4000,
                None,
            )
            if res is not None:
                obj_path = str(res.unpack()[0])
                if obj_path.startswith("/org/freedesktop/Accounts/"):
                    return obj_path
        except Exception:
            pass
    return fallback


def _get_accounts_icon_file(conn: Any, obj_path: str) -> str:
    """Query `org.freedesktop.Accounts.User.IconFile` property over system D-Bus."""
    if conn is None:
        return ""
    try:
        res = conn.call_sync(
            "org.freedesktop.Accounts",
            obj_path,
            "org.freedesktop.DBus.Properties",
            "Get",
            GLib.Variant("(ss)", ("org.freedesktop.Accounts.User", "IconFile")),
            GLib.VariantType("(v)"),
            Gio.DBusCallFlags.NONE,
            3000,
            None,
        )
        if res is not None:
            val = res.unpack()[0]
            return str(val or "")
    except Exception:
        pass
    return ""


def _call_set_icon_file_dbus(conn: Any, obj_path: str, icon_path: str) -> bool:
    """Invoke `org.freedesktop.Accounts.User.SetIconFile` via Gio, busctl, or gdbus."""
    if conn is not None:
        try:
            conn.call_sync(
                "org.freedesktop.Accounts",
                obj_path,
                "org.freedesktop.Accounts.User",
                "SetIconFile",
                GLib.Variant("(s)", (icon_path,)),
                None,
                Gio.DBusCallFlags.NONE,
                4000,
                None,
            )
            return True
        except Exception:
            pass

    if shutil.which("busctl"):
        rc, _ = _run_cmd(
            [
                "busctl",
                "--system",
                "call",
                "org.freedesktop.Accounts",
                obj_path,
                "org.freedesktop.Accounts.User",
                "SetIconFile",
                "s",
                icon_path,
            ],
            timeout=4.0,
        )
        if rc == 0:
            return True

    if shutil.which("gdbus"):
        gvar = "'" + icon_path.replace("\\", "\\\\").replace("'", "\\'") + "'"
        rc, _ = _run_cmd(
            [
                "gdbus",
                "--system",
                "call",
                "--dest",
                "org.freedesktop.Accounts",
                "--object-path",
                obj_path,
                "--method",
                "org.freedesktop.Accounts.User.SetIconFile",
                gvar,
            ],
            timeout=4.0,
        )
        if rc == 0:
            return True

    return False


def _sync_accounts_service_direct_file(face_path: Path, username: str) -> bool:
    """
    Direct file fallback when running with write access to `/var/lib/AccountsService/icons/`
    (ensures 0644 world-readable portrait and matching `Icon=` key for GDM cold-start).
    """
    if not username or "/" in username or "\\" in username or ".." in username:
        return False
    icons_dir = Path("/var/lib/AccountsService/icons")
    users_dir = Path("/var/lib/AccountsService/users")
    if not icons_dir.is_dir():
        return False
    dst_icon = icons_dir / username
    tmp_icon = icons_dir / f".{username}.aero7.tmp.{os.getpid()}"
    try:
        shutil.copy2(face_path, tmp_icon)
        os.chmod(tmp_icon, 0o644)
        os.replace(tmp_icon, dst_icon)
    except OSError:
        try:
            if tmp_icon.exists():
                tmp_icon.unlink()
        except OSError:
            pass
        return False

    if users_dir.is_dir():
        user_cfg = users_dir / username
        try:
            existing = user_cfg.read_text(encoding="utf-8") if user_cfg.is_file() else ""
            lines = existing.splitlines()
            icon_line = f"Icon={dst_icon}"
            in_user_sec = False
            replaced = False
            has_user_sec = False
            out_lines: list[str] = []
            for line in lines:
                stripped = line.strip()
                if stripped.startswith("[") and stripped.endswith("]"):
                    if in_user_sec and not replaced:
                        out_lines.append(icon_line)
                        replaced = True
                    in_user_sec = stripped == "[User]"
                    if in_user_sec:
                        has_user_sec = True
                    out_lines.append(line)
                    continue
                if in_user_sec and stripped.startswith("Icon="):
                    out_lines.append(icon_line)
                    replaced = True
                else:
                    out_lines.append(line)
            if not has_user_sec:
                if out_lines and out_lines[-1] != "":
                    out_lines.append("")
                out_lines.extend(["[User]", icon_line])
            elif not replaced:
                out_lines.append(icon_line)
            user_cfg.write_bytes(("\n".join(out_lines) + "\n").encode("utf-8"))
            os.chmod(user_cfg, 0o644)
        except OSError:
            pass
    return True


def sync_accounts_service_avatar(
    face_path: Path,
    username: str | None = None,
) -> bool:
    """
    Synchronize `~/.face` into AccountsService (`/var/lib/AccountsService/icons/<user>`)
    so GDM cold-boot login screen displays the updated user avatar even when `$HOME` is 0700.

    Strategy:
      1. Resolve `org.freedesktop.Accounts` user object path via native `Gio.DBus` (`FindUserById`/`FindUserByName`).
      2. Call `SetIconFile` with `~/.face` (fallback to `busctl`/`gdbus`).
      3. If `accounts-daemon` cannot read hidden `~/.face` (e.g. strict 0700/SELinux) or kept a stale path,
         retry via a temporary `0644` non-hidden PNG in `/tmp` so `accounts-daemon` copies it into
         `/var/lib/AccountsService/icons/<username>`, verifying the resulting `IconFile` before cleanup.
      4. Final fallback: direct atomic write to `/var/lib/AccountsService/icons/<username>` if writable.
    """
    if not _safe_is_file(face_path):
        return False

    uid = os.getuid() if hasattr(os, "getuid") else -1
    if uid < 0:
        return False

    resolved_user = username
    if not resolved_user:
        try:
            import pwd

            resolved_user = pwd.getpwuid(uid).pw_name
        except Exception:
            resolved_user = os.environ.get("USER") or ""

    conn = None
    try:
        conn = Gio.bus_get_sync(Gio.BusType.SYSTEM, None)
    except Exception:
        conn = None

    obj_path = _resolve_accounts_user_obj_path(conn, uid, resolved_user)
    abs_face = str(face_path.resolve())

    # 1. Primary call with permanent ~/.face path
    synced = _call_set_icon_file_dbus(conn, obj_path, abs_face)
    current_icon = _get_accounts_icon_file(conn, obj_path) if synced else ""
    copied_to_sys = current_icon.startswith("/var/lib/AccountsService/icons/")

    # 2. If direct ~/.face failed (or accounts-daemon did not copy into system icon store),
    # stage a world-readable non-hidden PNG in /tmp so accounts-daemon copies fresh bytes to
    # /var/lib/AccountsService/icons/<username> (readable by `gdm` on cold boot).
    if not synced or (current_icon and not copied_to_sys):
        import tempfile

        stage_path = Path(tempfile.gettempdir()) / f"aero7-avatar-{uid}-{os.getpid()}.png"
        try:
            shutil.copy2(face_path, stage_path)
            try:
                os.chmod(stage_path, 0o644)
            except OSError:
                pass
            stage_str = str(stage_path.resolve())
            if _call_set_icon_file_dbus(conn, obj_path, stage_str):
                after_icon = _get_accounts_icon_file(conn, obj_path)
                if after_icon == stage_str:
                    # Guard against any daemon that stored the temp path literally without copying
                    _call_set_icon_file_dbus(conn, obj_path, abs_face)
                else:
                    synced = True
        except OSError:
            pass
        finally:
            try:
                if stage_path.exists():
                    stage_path.unlink()
            except OSError:
                pass

    # 3. Privileged direct write fallback if D-Bus failed
    if not synced and resolved_user:
        synced = _sync_accounts_service_direct_file(face_path, resolved_user)

    return synced


def sync_accounts_service_avatar_async(
    face_path: Path,
    on_done: Callable[[bool], None] | None = None,
    username: str | None = None,
) -> None:
    """
    Best-effort async AccountsService (`SetIconFile`) avatar sync so GDM cold-start
    and lock screen both display the updated portrait. Fails silently if unavailable.
    """
    def _worker() -> None:
        synced = False
        try:
            synced = sync_accounts_service_avatar(face_path, username=username)
        except Exception:
            synced = False

        if on_done is not None:
            GLib.idle_add(lambda: (on_done(synced), False)[1])

    threading.Thread(target=_worker, daemon=True).start()


# ---------------------------------------------------------------------------
# Backend 2: Built-In & Custom Aero7 Themes + Procedural Aurora Wallpapers
# ---------------------------------------------------------------------------

def _draw_aurora_wallpaper(
    cr: cairo.Context,
    w: float,
    h: float,
    palette: tuple[str, str, str, str],
    variant: int = 0,
) -> None:
    """Render an authentic Win7-inspired Aurora glass wallpaper backdrop on any Cairo surface."""
    c0 = _hex_to_rgb(palette[0])
    c1 = _hex_to_rgb(palette[1])
    c2 = _hex_to_rgb(palette[2])
    c3 = _hex_to_rgb(palette[3])

    v = int(variant) % 3
    if v == 1:
        c0, c1 = c1, (c0[0] * 0.85 + c2[0] * 0.15, c0[1] * 0.85 + c2[1] * 0.15, c0[2] * 0.85 + c2[2] * 0.15)
    elif v == 2:
        c2 = (
            min(1.0, c2[0] * 0.72 + c3[0] * 0.28),
            min(1.0, c2[1] * 0.72 + c3[1] * 0.28),
            min(1.0, c2[2] * 0.72 + c3[2] * 0.28),
        )

    # Deep diagonal sky backdrop
    if v == 1:
        bg = cairo.LinearGradient(w, 0.0, 0.0, h)
    elif v == 2:
        bg = cairo.LinearGradient(0.0, h * 0.15, w, h * 0.85)
    else:
        bg = cairo.LinearGradient(0.0, 0.0, w, h)
    bg.add_color_stop_rgb(0.0, *c0)
    bg.add_color_stop_rgb(0.52, *c1)
    bg.add_color_stop_rgb(1.0, c0[0] * 0.78, c0[1] * 0.82, c0[2] * 0.88)
    cr.set_source(bg)
    cr.rectangle(0, 0, w, h)
    cr.fill()

    # Soft central radial aurora bloom
    bx = (0.54, 0.36, 0.68)[v]
    by = (0.44, 0.56, 0.34)[v]
    rad = cairo.RadialGradient(w * bx, h * by, w * 0.02, w * bx, h * by, w * 0.62)
    rad.add_color_stop_rgba(0.0, c3[0], c3[1], c3[2], 0.46)
    rad.add_color_stop_rgba(0.45, c2[0], c2[1], c2[2], 0.25)
    rad.add_color_stop_rgba(1.0, c0[0], c0[1], c0[2], 0.0)
    cr.set_source(rad)
    cr.rectangle(0, 0, w, h)
    cr.fill()

    # Flowing ribbon 1
    dy = (0.0, -0.10, 0.08)[v]
    cr.save()
    cr.move_to(-w * 0.05, h * (0.68 + dy))
    cr.curve_to(w * 0.24, h * (0.34 - dy), w * 0.62, h * (0.74 + dy), w * 1.05, h * (0.24 - dy))
    cr.line_to(w * 1.05, h * (0.56 - dy))
    cr.curve_to(w * 0.66, h * (0.94 + dy), w * 0.26, h * (0.58 - dy), -w * 0.05, h * (0.92 + dy))
    cr.close_path()
    r1 = cairo.LinearGradient(0.0, h * 0.25, w, h * 0.85)
    r1.add_color_stop_rgba(0.0, c2[0], c2[1], c2[2], 0.04)
    r1.add_color_stop_rgba(0.45, c3[0], c3[1], c3[2], 0.42)
    r1.add_color_stop_rgba(0.75, c2[0], c2[1], c2[2], 0.22)
    r1.add_color_stop_rgba(1.0, c1[0], c1[1], c1[2], 0.0)
    cr.set_source(r1)
    cr.fill()
    cr.restore()

    # Flowing ribbon 2 (crisp specular crystal veil)
    cr.save()
    cr.move_to(-w * 0.05, h * (0.32 - dy * 0.5))
    cr.curve_to(w * 0.30, h * (0.08 + dy), w * 0.68, h * (0.46 - dy), w * 1.05, h * (0.14 + dy))
    cr.line_to(w * 1.05, h * (0.28 + dy))
    cr.curve_to(w * 0.64, h * (0.58 - dy), w * 0.30, h * (0.24 + dy), -w * 0.05, h * (0.48 - dy * 0.5))
    cr.close_path()
    r2 = cairo.LinearGradient(0.0, 0.0, w, h * 0.5)
    r2.add_color_stop_rgba(0.0, 1.0, 1.0, 1.0, 0.0)
    r2.add_color_stop_rgba(0.5, 1.0, 1.0, 1.0, 0.22)
    r2.add_color_stop_rgba(1.0, c3[0], c3[1], c3[2], 0.04)
    cr.set_source(r2)
    cr.fill()
    cr.restore()

    # Subtle diagonal light shaft
    shaft = cairo.LinearGradient(w * (0.15 + 0.08 * v), 0.0, w * (0.72 + 0.05 * v), h)
    shaft.add_color_stop_rgba(0.0, 1.0, 1.0, 1.0, 0.0)
    shaft.add_color_stop_rgba(0.42, 1.0, 1.0, 1.0, 0.11)
    shaft.add_color_stop_rgba(0.54, 1.0, 1.0, 1.0, 0.03)
    shaft.add_color_stop_rgba(1.0, 1.0, 1.0, 1.0, 0.0)
    cr.set_source(shaft)
    cr.rectangle(0, 0, w, h)
    cr.fill()


def _theme_wallpaper_search_dirs(theme_id: str) -> list[Path]:
    """Frozen Track D wallpaper directory search order for a Win7 Aero theme."""
    return [
        _aero7_wallpapers_dir() / "themes" / theme_id,
        Path("/usr/share/backgrounds/aero7-glass/themes") / theme_id,
        Path("/usr/local/share/backgrounds/aero7-glass/themes") / theme_id,
    ]


def _scan_flat_images(directory: Path, limit: int = 120) -> list[Path]:
    if not _safe_is_dir(directory):
        return []
    out: list[Path] = []
    try:
        entries = sorted(directory.iterdir(), key=lambda p: _natural_sort_key(p.name))
    except OSError:
        return []
    for entry in entries:
        if len(out) >= limit:
            break
        try:
            if entry.name.startswith(".") or not entry.is_file():
                continue
            if entry.suffix.lower() not in IMAGE_EXTS:
                continue
            if entry.stem.lower() == "aero7-logon":
                continue
            out.append(entry)
        except OSError:
            continue
    return out


def _generate_procedural_theme_wallpapers(theme: dict[str, Any]) -> list[Path]:
    """
    Generate on-demand HD procedural Aurora fallback wallpapers in a dedicated
    fallback-themes/<theme_id>/ directory so Track D's themes/<theme_id>/ stays clean.
    """
    theme_id = str(theme.get("id", "windows7"))
    is_slide = bool(theme.get("slideshow", False))
    count = 3 if is_slide else 1
    out_dir = _aero7_wallpapers_dir() / "fallback-themes" / theme_id
    palette = theme.get("palette") or ("#0A3C7E", "#1977CC", "#74B8FC", "#BCE8FF")
    results: list[Path] = []
    try:
        out_dir.mkdir(parents=True, exist_ok=True)
    except OSError:
        return []

    for idx in range(count):
        target = out_dir / f"aero7-{theme_id}-{idx + 1:02d}.png"
        if _safe_is_file(target):
            results.append(target)
            continue
        tmp = out_dir / f".{target.name}.tmp.{os.getpid()}"
        try:
            surf = cairo.ImageSurface(cairo.FORMAT_ARGB32, 1920, 1080)
            cr = cairo.Context(surf)
            _draw_aurora_wallpaper(cr, 1920.0, 1080.0, palette, variant=idx)
            surf.write_to_png(str(tmp))
            os.replace(tmp, target)
            results.append(target)
        except Exception:
            try:
                if tmp.exists():
                    tmp.unlink()
            except OSError:
                pass
    return results


def resolve_theme_wallpapers(theme: dict[str, Any], ensure_fallback: bool = True) -> list[Path]:
    """
    Resolve all wallpapers for one of the 7 Win7 Aero themes:
      1. ~/.local/share/backgrounds/aero7-glass/themes/<theme_id>/
      2. /usr/share/backgrounds/aero7-glass/themes/<theme_id>/
      3. /usr/local/share/backgrounds/aero7-glass/themes/<theme_id>/
      4. (for windows7) installed primary aero7-desktop.(png|jpg|svg)
      5. Procedural HD Aurora fallback wallpaper(s) in fallback-themes/<theme_id>/
    """
    theme_id = str(theme.get("id", "windows7"))
    for d in _theme_wallpaper_search_dirs(theme_id):
        imgs = _scan_flat_images(d)
        if imgs:
            return imgs

    if theme.get("wallpaper_primary") or theme_id == "windows7":
        for base in (_aero7_wallpapers_dir(), Path("/usr/share/backgrounds/aero7-glass")):
            for name in ("aero7-desktop.png", "aero7-desktop.jpg", "aero7-desktop.svg"):
                cand = base / name
                if _safe_is_file(cand):
                    return [cand]

    fb_dir = _aero7_wallpapers_dir() / "fallback-themes" / theme_id
    existing_fb = _scan_flat_images(fb_dir)
    if existing_fb:
        return existing_fb
    if ensure_fallback:
        return _generate_procedural_theme_wallpapers(theme)
    return []


def ensure_builtin_theme_wallpaper(theme: dict[str, Any]) -> Path | None:
    """Resolve or generate on-demand the primary wallpaper for a built-in Aero theme."""
    wps = resolve_theme_wallpapers(theme, ensure_fallback=True)
    return wps[0] if wps else None


def set_gnome_wallpaper(path_or_uri: Path | str, picture_options: str | None = None) -> bool:
    """Write org.gnome.desktop.background picture-uri & picture-uri-dark live."""
    bg_gs = _load_gsettings("org.gnome.desktop.background")
    if bg_gs is None:
        return False
    uri = (
        path_or_uri
        if isinstance(path_or_uri, str) and path_or_uri.startswith("file://")
        else _path_to_file_uri(Path(path_or_uri))
    )
    ok = False
    try:
        if _schema_has_key(bg_gs, "picture-uri"):
            bg_gs.set_string("picture-uri", uri)
            ok = True
        if _schema_has_key(bg_gs, "picture-uri-dark"):
            bg_gs.set_string("picture-uri-dark", uri)
        if picture_options and _schema_has_key(bg_gs, "picture-options"):
            bg_gs.set_string("picture-options", picture_options)
    except Exception:
        return False
    return ok


def set_gnome_solid_background(hex_color: str) -> bool:
    """Apply a solid color desktop background via org.gnome.desktop.background."""
    bg_gs = _load_gsettings("org.gnome.desktop.background")
    if bg_gs is None:
        return False
    clean = (hex_color or "#3A6EA5").strip().upper()
    if not re.fullmatch(r"#[0-9A-F]{6}", clean):
        clean = "#3A6EA5"
    try:
        if _schema_has_key(bg_gs, "picture-options"):
            bg_gs.set_string("picture-options", "none")
        if _schema_has_key(bg_gs, "color-shading-type"):
            bg_gs.set_string("color-shading-type", "solid")
        if _schema_has_key(bg_gs, "primary-color"):
            bg_gs.set_string("primary-color", clean)
        if _schema_has_key(bg_gs, "secondary-color"):
            bg_gs.set_string("secondary-color", clean)
        return True
    except Exception:
        return False


def snapshot_gnome_background() -> dict[str, str]:
    """Capture current org.gnome.desktop.background keys for lossless Cancel rollback."""
    snap: dict[str, str] = {}
    bg_gs = _load_gsettings("org.gnome.desktop.background")
    if bg_gs is None:
        return snap
    for key in ("picture-uri", "picture-uri-dark", "picture-options", "primary-color", "secondary-color", "color-shading-type"):
        if _schema_has_key(bg_gs, key):
            try:
                snap[key] = bg_gs.get_string(key) or ""
            except Exception:
                pass
    return snap


def restore_gnome_background(snap: dict[str, str]) -> None:
    """Restore a snapshot captured by snapshot_gnome_background()."""
    if not snap:
        return
    bg_gs = _load_gsettings("org.gnome.desktop.background")
    if bg_gs is None:
        return
    for key, val in snap.items():
        if _schema_has_key(bg_gs, key):
            try:
                bg_gs.set_string(key, val)
            except Exception:
                pass


def get_current_gnome_wallpaper_uri() -> str:
    bg_gs = _load_gsettings("org.gnome.desktop.background")
    if bg_gs is None:
        return ""
    try:
        if _schema_has_key(bg_gs, "picture-uri"):
            return bg_gs.get_string("picture-uri") or ""
    except Exception:
        pass
    return ""


def _slugify_theme_name(name: str) -> str:
    cleaned = re.sub(r"[^a-zA-Z0-9_-]+", "-", name.strip().lower()).strip("-_")
    if not cleaned:
        cleaned = f"custom-{datetime.datetime.now().strftime('%Y%m%d-%H%M%S')}"
    return cleaned[:48]


def load_custom_themes() -> list[dict[str, Any]]:
    """Load saved custom Aero7 theme JSON files from ~/.config/aero7-glass/themes/."""
    tdir = _themes_dir()
    if not _safe_is_dir(tdir):
        return []
    themes: list[dict[str, Any]] = []
    try:
        files = sorted(tdir.iterdir(), key=lambda p: p.name.lower())
    except OSError:
        return []

    for fpath in files:
        try:
            if not fpath.is_file() or fpath.suffix.lower() != ".json":
                continue
            raw = json.loads(fpath.read_text(encoding="utf-8"))
            if not isinstance(raw, dict):
                continue
            name = str(raw.get("name") or fpath.stem).strip() or fpath.stem
            tint = str(raw.get("glass_tint_color") or "#74B8FC").strip()
            if not re.fullmatch(r"#[0-9a-fA-F]{6}", tint):
                tint = "#74B8FC"
            themes.append(
                {
                    "id": str(raw.get("id") or fpath.stem),
                    "name": name,
                    "path": fpath,
                    "created_at": str(raw.get("created_at") or ""),
                    "glass_tint_color": tint.upper(),
                    "glass_opacity": _clamp_float(raw.get("glass_opacity"), 0.12, 0.85, 0.34),
                    "blur_radius": _clamp_int(raw.get("blur_radius"), 0, 64, 10),
                    "window_glass_opacity": _clamp_float(
                        raw.get("window_glass_opacity"), 0.10, 0.75, 0.26
                    ),
                    "window_blur_radius": _clamp_int(raw.get("window_blur_radius"), 0, 48, 6),
                    "streak_intensity": _clamp_float(raw.get("streak_intensity"), 0.0, 1.0, 0.30),
                    "enable_glass_transparency": bool(raw.get("enable_glass_transparency", True)),
                    "wallpaper_uri": str(raw.get("wallpaper_uri") or ""),
                    "picture_options": str(raw.get("picture_options") or "zoom"),
                    "primary_color": str(raw.get("primary_color") or "#3A6EA5"),
                    "sound_scheme": str(raw.get("sound_scheme") or "Aero7-Sounds"),
                    "slideshow": raw.get("slideshow") if isinstance(raw.get("slideshow"), dict) else None,
                    "effects": raw.get("effects") if isinstance(raw.get("effects"), dict) else {},
                }
            )
        except (OSError, ValueError, TypeError):
            continue

    themes.sort(key=lambda d: d.get("created_at", ""), reverse=True)
    return themes


def save_current_custom_theme(
    name: str,
    aero_gs: Gio.Settings | None,
) -> tuple[bool, Path | None, str]:
    """Snapshot current Aero7 GSettings + GNOME wallpaper + slideshow + sound scheme."""
    clean_name = name.strip()
    if not clean_name:
        return False, None, "Empty theme name"

    tint = "#74B8FC"
    g_op = 0.34
    blur = 26
    w_op = 0.26
    w_blur = 22
    streak = 0.30
    trans = _read_transparency_enabled(aero_gs)
    effects: dict[str, bool] = {}

    if aero_gs is not None:
        try:
            tint = aero_gs.get_string("glass-tint-color") or tint
            g_op = round(aero_gs.get_double("glass-opacity"), 2)
            blur = aero_gs.get_int("blur-radius")
            w_op = round(aero_gs.get_double("window-glass-opacity"), 2)
            w_blur = aero_gs.get_int("window-blur-radius")
            if _schema_has_key(aero_gs, "streak-intensity"):
                streak = round(aero_gs.get_double("streak-intensity"), 2)
            for ek in (
                "enable-aero-peek",
                "enable-flip3d",
                "enable-hot-track-glow",
                "enable-window-glass",
            ):
                if _schema_has_key(aero_gs, ek):
                    effects[ek] = bool(aero_gs.get_boolean(ek))
        except Exception:
            pass

    bg_snap = snapshot_gnome_background()
    wp_uri = bg_snap.get("picture-uri", "")
    pic_opt = bg_snap.get("picture-options", "zoom") or "zoom"
    primary_color = bg_snap.get("primary-color", "#3A6EA5") or "#3A6EA5"
    slide_cfg = load_slideshow_config()
    sound_scheme = get_active_sound_scheme_id()

    tdir = _themes_dir()
    slug = _slugify_theme_name(clean_name)
    target = tdir / f"{slug}.json"
    counter = 2
    while _safe_is_file(target):
        target = tdir / f"{slug}-{counter}.json"
        counter += 1

    payload = {
        "schema_version": 2,
        "id": target.stem,
        "name": clean_name,
        "created_at": datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "glass_tint_color": tint.upper(),
        "glass_opacity": _clamp_float(g_op, 0.12, 0.85, 0.34),
        "blur_radius": _clamp_int(blur, 0, 64, 10),
        "window_glass_opacity": _clamp_float(w_op, 0.10, 0.75, 0.26),
        "window_blur_radius": _clamp_int(w_blur, 0, 48, 6),
        "streak_intensity": _clamp_float(streak, 0.0, 1.0, 0.30),
        "enable_glass_transparency": trans,
        "wallpaper_uri": wp_uri,
        "picture_options": pic_opt,
        "primary_color": primary_color,
        "sound_scheme": sound_scheme,
        "slideshow": {
            "enabled": bool(slide_cfg.get("enabled", False)),
            "folders": list(slide_cfg.get("folders", [])),
            "selected_wallpapers": list(slide_cfg.get("selected_wallpapers", [])),
            "interval_seconds": int(slide_cfg.get("interval_seconds", 1800)),
            "interval_minutes": int(slide_cfg.get("interval_minutes", 30)),
            "shuffle": bool(slide_cfg.get("shuffle", False)),
            "picture_options": pic_opt,
            "theme_id": str(slide_cfg.get("theme_id") or ""),
        },
        "effects": effects,
    }
    try:
        _write_text_lf_atomic(target, json.dumps(payload, indent=2, ensure_ascii=False) + "\n")
        save_active_theme_state({"kind": "custom", "id": target.stem})
        return True, target, ""
    except OSError as exc:
        return False, None, str(exc)


def delete_custom_theme(theme_path: Path) -> bool:
    """Safely delete a saved custom theme JSON file inside ~/.config/aero7-glass/themes/."""
    try:
        base = _themes_dir().resolve()
        resolved = theme_path.resolve()
        if resolved.parent != base or resolved.suffix.lower() != ".json":
            return False
        if resolved.is_file():
            resolved.unlink()
            return True
    except OSError:
        return False
    return False


def _collect_live_theme_fingerprint(aero_gs: Gio.Settings | None) -> dict[str, Any]:
    """Read live glass, wallpaper, slideshow & sound state for Unsaved Theme detection."""
    tint = "#74B8FC"
    if aero_gs is not None and _schema_has_key(aero_gs, "glass-tint-color"):
        try:
            tint = (aero_gs.get_string("glass-tint-color") or tint).strip().upper()
        except Exception:
            pass
    bg = snapshot_gnome_background()
    slide = load_slideshow_config()
    return {
        "tint": tint,
        "transparency": _read_transparency_enabled(aero_gs),
        "picture_uri": bg.get("picture-uri", ""),
        "picture_options": bg.get("picture-options", "zoom") or "zoom",
        "primary_color": (bg.get("primary-color", "") or "").strip().upper(),
        "slideshow": slide,
        "sound_scheme": get_active_sound_scheme_id(),
    }


def _theme_matches_live(theme: dict[str, Any], live: dict[str, Any], is_custom: bool) -> bool:
    if str(theme.get("glass_tint_color") or "").upper() != live["tint"]:
        return False
    expected_trans = bool(theme.get("enable_glass_transparency", True)) if is_custom else True
    if bool(live["transparency"]) != expected_trans:
        return False

    expected_snd = str(theme.get("sound_scheme") or "")
    live_snd = str(live.get("sound_scheme") or "")
    if expected_snd and live_snd and expected_snd != live_snd:
        # Treat freedesktop/Aero7-Sounds as compatible for default Windows 7 sound scheme
        if not (expected_snd == "Aero7-Sounds" and live_snd in ("Aero7-Sounds", "freedesktop")):
            return False

    live_slide = live["slideshow"]
    live_is_solid = live["picture_options"] == "none"

    if is_custom:
        saved_opt = str(theme.get("picture_options") or "zoom")
        if saved_opt == "none":
            if not live_is_solid:
                return False
            saved_pc = str(theme.get("primary_color") or "").upper()
            return (not saved_pc) or (saved_pc == live["primary_color"])
        if live_is_solid:
            return False
        saved_slide = theme.get("slideshow") if isinstance(theme.get("slideshow"), dict) else {}
        saved_en = bool(saved_slide.get("enabled", False))
        if bool(live_slide.get("enabled", False)) != saved_en:
            return False
        if saved_en:
            saved_sel = saved_slide.get("selected_wallpapers") or []
            live_sel = live_slide.get("selected_wallpapers") or []
            if saved_sel and live_sel and set(saved_sel) != set(live_sel):
                return False
            return True
        saved_uri = str(theme.get("wallpaper_uri") or "")
        if saved_uri and live["picture_uri"] and saved_uri != live["picture_uri"]:
            return False
        return True

    # Built-in 7 Aero themes
    if live_is_solid:
        return False
    theme_id = str(theme.get("id") or "")
    wants_slide = bool(theme.get("slideshow", False))
    if wants_slide:
        if not bool(live_slide.get("enabled", False)):
            return False
        if str(live_slide.get("theme_id") or "") == theme_id:
            return True
        cur_p = _uri_to_local_path(live["picture_uri"])
        if cur_p is not None:
            for d in (*_theme_wallpaper_search_dirs(theme_id), _aero7_wallpapers_dir() / "fallback-themes" / theme_id):
                try:
                    if cur_p.resolve().parent == d.resolve():
                        return True
                except OSError:
                    continue
        return False

    # Single wallpaper theme (Windows 7)
    if bool(live_slide.get("enabled", False)):
        return False
    cur_p = _uri_to_local_path(live["picture_uri"])
    if cur_p is None:
        return True
    name_low = cur_p.name.lower()
    if "aero7-desktop" in name_low or "windows7" in str(cur_p).lower():
        return True
    for d in _theme_wallpaper_search_dirs("windows7"):
        try:
            if cur_p.resolve().parent == d.resolve():
                return True
        except OSError:
            continue
    return False


def detect_active_theme(
    aero_gs: Gio.Settings | None,
    custom_themes: list[dict[str, Any]],
) -> tuple[str | None, str | None, dict[str, Any]]:
    """
    Determine whether current desktop state matches a saved custom theme, one of the
    7 built-in Win7 Aero themes, or is an Unsaved Theme.
    Returns (kind: 'custom'|'builtin'|'unsaved', theme_id_or_None, live_fingerprint).
    """
    live = _collect_live_theme_fingerprint(aero_gs)
    saved_state = load_active_theme_state()
    pref_kind = saved_state.get("kind")
    pref_id = saved_state.get("id")

    if pref_kind == "custom" and pref_id:
        for ct in custom_themes:
            if ct["id"] == pref_id and _theme_matches_live(ct, live, is_custom=True):
                return ("custom", ct["id"], live)
    if pref_kind == "builtin" and pref_id:
        for bt in BUILTIN_AERO_THEMES:
            if bt["id"] == pref_id and _theme_matches_live(bt, live, is_custom=False):
                return ("builtin", bt["id"], live)

    for ct in custom_themes:
        if _theme_matches_live(ct, live, is_custom=True):
            return ("custom", ct["id"], live)
    for bt in BUILTIN_AERO_THEMES:
        if _theme_matches_live(bt, live, is_custom=False):
            return ("builtin", bt["id"], live)

    return ("unsaved", None, live)


# ---------------------------------------------------------------------------
# Backend 3: Wallpaper Slideshow (slideshow.json + User Systemd Timer/Rotator)
# ---------------------------------------------------------------------------

def default_slideshow_config() -> dict[str, Any]:
    return {
        "enabled": False,
        "folders": [str(_default_backgrounds_dir())],
        "selected_wallpapers": [],
        "interval_seconds": 1800,
        "interval_minutes": 30,
        "shuffle": False,
        "picture_options": "zoom",
        "current_index": 0,
        "last_wallpaper": "",
        "theme_id": "",
    }


def load_slideshow_config() -> dict[str, Any]:
    cfg = default_slideshow_config()
    path = _slideshow_config_path()
    if not _safe_is_file(path):
        return cfg
    try:
        raw = json.loads(path.read_text(encoding="utf-8"))
        if not isinstance(raw, dict):
            return cfg
        cfg["enabled"] = bool(raw.get("enabled", False))
        raw_folders = raw.get("folders")
        if isinstance(raw_folders, list):
            folders = [str(f).strip() for f in raw_folders if isinstance(f, str) and str(f).strip()]
            if folders:
                cfg["folders"] = list(dict.fromkeys(folders))
        raw_sel = raw.get("selected_wallpapers")
        if isinstance(raw_sel, list):
            cfg["selected_wallpapers"] = list(
                dict.fromkeys(str(p).strip() for p in raw_sel if isinstance(p, str) and str(p).strip())
            )
        mins = _clamp_int(raw.get("interval_minutes"), 1, 1440, 30)
        secs_raw = raw.get("interval_seconds")
        if secs_raw is not None:
            secs = _clamp_int(secs_raw, 10, 86400, mins * 60)
        else:
            secs = mins * 60
        cfg["interval_seconds"] = secs
        cfg["interval_minutes"] = max(1, (secs + 59) // 60)
        cfg["shuffle"] = bool(raw.get("shuffle", False))
        pos = str(raw.get("picture_options") or "zoom")
        valid_pos = {p for p, _ in PICTURE_POSITIONS}
        cfg["picture_options"] = pos if pos in valid_pos else "zoom"
        cfg["current_index"] = _clamp_int(raw.get("current_index"), 0, 1000000, 0)
        cfg["last_wallpaper"] = str(raw.get("last_wallpaper") or "")
        cfg["theme_id"] = str(raw.get("theme_id") or "")
    except (OSError, ValueError, TypeError):
        pass
    return cfg


def save_slideshow_config(cfg: dict[str, Any]) -> bool:
    secs_raw = cfg.get("interval_seconds")
    mins_raw = _clamp_int(cfg.get("interval_minutes"), 1, 1440, 30)
    secs = _clamp_int(secs_raw, 10, 86400, mins_raw * 60) if secs_raw is not None else mins_raw * 60
    payload = {
        "enabled": bool(cfg.get("enabled", False)),
        "folders": list(dict.fromkeys(str(f) for f in cfg.get("folders", []) if str(f).strip())),
        "selected_wallpapers": list(
            dict.fromkeys(str(p) for p in cfg.get("selected_wallpapers", []) if str(p).strip())
        ),
        "interval_seconds": secs,
        "interval_minutes": max(1, (secs + 59) // 60),
        "shuffle": bool(cfg.get("shuffle", False)),
        "picture_options": str(cfg.get("picture_options") or "zoom"),
        "current_index": _clamp_int(cfg.get("current_index"), 0, 1000000, 0),
        "last_wallpaper": str(cfg.get("last_wallpaper") or ""),
        "theme_id": str(cfg.get("theme_id") or ""),
        "updated_at": datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
    }
    if not payload["folders"]:
        payload["folders"] = [str(_default_backgrounds_dir())]
    try:
        _write_text_lf_atomic(
            _slideshow_config_path(),
            json.dumps(payload, indent=2, ensure_ascii=False) + "\n",
        )
        return True
    except OSError:
        return False


def discover_wallpapers(folders: list[str], limit: int = 300) -> list[Path]:
    """
    Scan configured folders recursively (depth <= 2) for wallpaper images.
    All filesystem probes catch OSError safely.
    """
    found: list[Path] = []
    fallback_logon: list[Path] = []
    seen: set[str] = set()

    def _scan_dir(directory: Path, depth: int) -> None:
        if len(found) >= limit or depth > 2:
            return
        if not _safe_is_dir(directory):
            return
        try:
            entries = sorted(directory.iterdir(), key=lambda p: _natural_sort_key(p.name))
        except OSError:
            return
        for entry in entries:
            if len(found) >= limit:
                return
            try:
                if entry.name.startswith("."):
                    continue
                if entry.is_dir():
                    _scan_dir(entry, depth + 1)
                elif entry.is_file() and entry.suffix.lower() in IMAGE_EXTS:
                    try:
                        rkey = str(entry.resolve())
                    except OSError:
                        rkey = str(entry)
                    if rkey in seen:
                        continue
                    seen.add(rkey)
                    if entry.stem.lower() == "aero7-logon":
                        fallback_logon.append(entry)
                    else:
                        found.append(entry)
            except OSError:
                continue

    for folder_str in folders:
        if folder_str:
            _scan_dir(Path(os.path.expanduser(folder_str)), 0)

    return found if found else fallback_logon


def pick_next_wallpaper(
    wallpapers: list[Path],
    cfg: dict[str, Any],
) -> tuple[Path | None, int]:
    """Choose the next wallpaper respecting shuffle and current_index."""
    if not wallpapers:
        return None, 0
    last = str(cfg.get("last_wallpaper") or "")
    if cfg.get("shuffle"):
        pool = [p for p in wallpapers if str(p) != last] if len(wallpapers) > 1 else wallpapers
        chosen = random.choice(pool)
        try:
            idx = wallpapers.index(chosen)
        except ValueError:
            idx = 0
        return chosen, idx

    cur_idx = _clamp_int(cfg.get("current_index"), 0, max(0, len(wallpapers) - 1), 0)
    if last:
        for i, wp in enumerate(wallpapers):
            if str(wp) == last:
                cur_idx = i
                break
    nxt = (cur_idx + 1) % len(wallpapers)
    return wallpapers[nxt], nxt


_ROTATOR_SCRIPT_SOURCE = """#!/usr/bin/env python3
\"\"\"Aero7 Glass lightweight wallpaper slideshow step script (stdlib-only).\"\"\"

from __future__ import annotations

import json
import os
import random
import re
import subprocess
import sys
import urllib.parse
from pathlib import Path

IMAGE_EXTS = {".png", ".jpg", ".jpeg", ".webp", ".bmp", ".svg"}
CFG_PATH = Path.home() / ".config" / "aero7-glass" / "slideshow.json"


def _nat_key(name: str):
    return [int(t) if t.isdigit() else t.lower() for t in re.split(r"(\\d+)", name)]


def _scan(folders: list[str], limit: int = 300) -> list[Path]:
    found: list[Path] = []
    logon: list[Path] = []
    seen: set[str] = set()

    def _walk(d: Path, depth: int) -> None:
        if len(found) >= limit or depth > 2:
            return
        try:
            if not d.is_dir():
                return
            entries = sorted(d.iterdir(), key=lambda p: _nat_key(p.name))
        except OSError:
            return
        for ent in entries:
            if len(found) >= limit:
                return
            try:
                if ent.name.startswith("."):
                    continue
                if ent.is_dir():
                    _walk(ent, depth + 1)
                elif ent.is_file() and ent.suffix.lower() in IMAGE_EXTS:
                    key = str(ent.resolve())
                    if key in seen:
                        continue
                    seen.add(key)
                    if ent.stem.lower() == "aero7-logon":
                        logon.append(ent)
                    else:
                        found.append(ent)
            except OSError:
                continue

    for f in folders:
        if f:
            _walk(Path(os.path.expanduser(f)), 0)
    return found if found else logon


def main() -> int:
    force = "--force" in sys.argv[1:]
    try:
        cfg = json.loads(CFG_PATH.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return 0
    if not isinstance(cfg, dict) or (not cfg.get("enabled") and not force):
        return 0

    raw_sel = cfg.get("selected_wallpapers")
    wallpapers: list[Path] = []
    if isinstance(raw_sel, list) and raw_sel:
        for item in raw_sel:
            try:
                p = Path(os.path.expanduser(str(item)))
                if p.is_file() and p.suffix.lower() in IMAGE_EXTS:
                    wallpapers.append(p)
            except OSError:
                continue
    if not wallpapers:
        folders = cfg.get("folders") or [str(Path.home() / ".local" / "share" / "backgrounds")]
        wallpapers = _scan([str(x) for x in folders])
    if not wallpapers:
        return 0

    last = str(cfg.get("last_wallpaper") or "")
    if cfg.get("shuffle"):
        pool = [p for p in wallpapers if str(p) != last] if len(wallpapers) > 1 else wallpapers
        chosen = random.choice(pool)
        idx = wallpapers.index(chosen)
    else:
        idx = int(cfg.get("current_index", 0) or 0)
        for i, p in enumerate(wallpapers):
            if str(p) == last:
                idx = i
                break
        idx = (idx + 1) % len(wallpapers)
        chosen = wallpapers[idx]

    try:
        uri = chosen.resolve().as_uri()
    except OSError:
        uri = "file://" + urllib.parse.quote(str(chosen))

    env = os.environ.copy()
    uid = os.getuid() if hasattr(os, "getuid") else 1000
    env.setdefault("XDG_RUNTIME_DIR", f"/run/user/{uid}")
    env.setdefault("DBUS_SESSION_BUS_ADDRESS", f"unix:path=/run/user/{uid}/bus")
    pos = str(cfg.get("picture_options") or "zoom")

    for key, val in (
        ("picture-uri", uri),
        ("picture-uri-dark", uri),
        ("picture-options", pos),
    ):
        try:
            subprocess.run(
                ["gsettings", "set", "org.gnome.desktop.background", key, val],
                env=env,
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
                timeout=4.0,
                check=False,
            )
        except Exception:
            pass

    cfg["current_index"] = idx
    cfg["last_wallpaper"] = str(chosen)
    try:
        tmp = CFG_PATH.parent / f".slideshow.json.tmp.{os.getpid()}"
        tmp.write_bytes((json.dumps(cfg, indent=2, ensure_ascii=False) + "\\n").encode("utf-8"))
        os.replace(tmp, CFG_PATH)
    except OSError:
        pass
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
"""


def _render_systemd_units(
    interval_minutes: int,
    interval_seconds: int | None = None,
) -> tuple[str, str]:
    secs = (
        max(10, int(interval_seconds))
        if interval_seconds is not None
        else max(60, int(interval_minutes) * 60)
    )
    if secs < 60:
        spec = f"{secs}s"
        acc = "2s"
    else:
        spec = f"{max(1, secs // 60)}min"
        acc = "15s"
    rotator = _slideshow_rotator_path()
    py_exe = shutil.which("python3") or "/usr/bin/python3"
    service = (
        "[Unit]\n"
        "Description=Aero7 Glass Desktop Wallpaper Slideshow Step\n"
        "\n"
        "[Service]\n"
        "Type=oneshot\n"
        f"ExecStart={py_exe} {rotator}\n"
    )
    timer = (
        "[Unit]\n"
        "Description=Aero7 Glass Desktop Wallpaper Slideshow Timer\n"
        "\n"
        "[Timer]\n"
        f"OnActiveSec={spec}\n"
        f"OnUnitActiveSec={spec}\n"
        f"AccuracySec={acc}\n"
        "Persistent=false\n"
        "\n"
        "[Install]\n"
        "WantedBy=timers.target\n"
    )
    return service, timer


def sync_slideshow_systemd_async(
    cfg: dict[str, Any],
    on_done: Callable[[str], None] | None = None,
) -> None:
    """
    Persist slideshow.json, install lightweight rotator script + user systemd timer/service,
    and enable/disable `aero7-wallpaper-slideshow.timer` asynchronously.
    `on_done` receives status code: 'systemd', 'saved', or 'off'.
    """
    enabled = bool(cfg.get("enabled", False))
    interval_min = _clamp_int(cfg.get("interval_minutes"), 1, 1440, 30)
    interval_sec = _clamp_int(cfg.get("interval_seconds"), 10, 86400, interval_min * 60)

    def _worker() -> None:
        status = "off" if not enabled else "saved"
        try:
            save_slideshow_config(cfg)
            unit_dir = _systemd_user_dir()
            svc_path = unit_dir / SYSTEMD_SERVICE_NAME
            tmr_path = unit_dir / SYSTEMD_TIMER_NAME

            if enabled:
                _write_text_lf_atomic(_slideshow_rotator_path(), _ROTATOR_SCRIPT_SOURCE, mode=0o755)
                svc_txt, tmr_txt = _render_systemd_units(interval_min, interval_seconds=interval_sec)
                _write_text_lf_atomic(svc_path, svc_txt)
                _write_text_lf_atomic(tmr_path, tmr_txt)
                if shutil.which("systemctl"):
                    _run_cmd(["systemctl", "--user", "daemon-reload"], timeout=4.0)
                    rc, _ = _run_cmd(
                        ["systemctl", "--user", "enable", "--now", SYSTEMD_TIMER_NAME],
                        timeout=4.0,
                    )
                    if rc == 0:
                        _run_cmd(["systemctl", "--user", "restart", SYSTEMD_TIMER_NAME], timeout=4.0)
                        status = "systemd"
            else:
                if shutil.which("systemctl"):
                    _run_cmd(
                        ["systemctl", "--user", "disable", "--now", SYSTEMD_TIMER_NAME],
                        timeout=4.0,
                    )
                for up in (tmr_path, svc_path):
                    try:
                        if up.is_file():
                            up.unlink()
                    except OSError:
                        pass
                if shutil.which("systemctl"):
                    _run_cmd(["systemctl", "--user", "daemon-reload"], timeout=4.0)
                status = "off"
        except Exception:
            status = "off" if not enabled else "saved"

        if on_done is not None:
            GLib.idle_add(lambda: (on_done(status), False)[1])

    threading.Thread(target=_worker, daemon=True).start()


def probe_slideshow_timer_status() -> str:
    cfg = load_slideshow_config()
    if not cfg.get("enabled"):
        return "off"
    if shutil.which("systemctl"):
        rc, out = _run_cmd(["systemctl", "--user", "is-active", SYSTEMD_TIMER_NAME], timeout=2.0)
        if rc == 0 and out.strip() == "active":
            return "systemd"
    return "saved"


# ---------------------------------------------------------------------------
# Backend 4: System Font Discovery (Async fc-list) & GNOME Interface Fonts
# ---------------------------------------------------------------------------

def parse_font_desc(font_str: str, default_family: str = "Sans", default_size: int = 10) -> tuple[str, int]:
    """Parse GNOME font string like 'Segoe UI 10' or 'Noto Sans CJK SC 11' -> (family, size_pt)."""
    raw = (font_str or "").strip()
    if not raw:
        return default_family, default_size
    m = re.match(r"^(.*?)\s+(\d+(?:\.\d+)?)$", raw)
    if m:
        fam = m.group(1).strip() or default_family
        sz = _clamp_int(float(m.group(2)), 6, 48, default_size)
        return fam, sz
    return raw, default_size


def format_font_desc(family: str, size_pt: int) -> str:
    fam = (family or "Sans").strip()
    sz = _clamp_int(size_pt, 6, 48, 10)
    return f"{fam} {sz}"


def parse_fc_list_output(output: str) -> list[dict[str, Any]]:
    """
    Parse `fc-list --format=%{family}\\t%{style}\\t%{spacing}\\t%{file}\\n` output into
    deduplicated font family records with pinned priority (`Segoe UI`, `Selawik`,
    `Consolas`, `Noto Sans`) sorted first.
    """
    pinned_lookup = {name.lower(): idx for idx, name in enumerate(PINNED_FONT_FAMILIES)}
    grouped: dict[str, dict[str, Any]] = {}

    for line in output.splitlines():
        if not line.strip():
            continue
        parts = line.split("\t")
        if len(parts) < 1:
            continue
        raw_fam = parts[0].strip()
        if not raw_fam:
            continue
        fam_candidates = [c.strip() for c in raw_fam.split(",") if c.strip()]
        if not fam_candidates:
            continue

        # Prefer canonical pinned match or first ASCII family name
        canonical = fam_candidates[0]
        for cand in fam_candidates:
            if cand.lower() in pinned_lookup:
                canonical = cand
                break
        else:
            for cand in fam_candidates:
                if cand.isascii():
                    canonical = cand
                    break

        raw_style = parts[1].strip() if len(parts) > 1 else ""
        style_first = raw_style.split(",")[0].strip() if raw_style else "Regular"
        spacing = parts[2].strip() if len(parts) > 2 else ""
        fpath = parts[3].strip() if len(parts) > 3 else ""

        key = canonical.lower()
        low_fam = key
        is_mono = (
            spacing in ("90", "100", "110")
            or "mono" in low_fam
            or "consolas" in low_fam
            or "courier" in low_fam
            or "code" in low_fam
            or "fixed" in low_fam
            or "terminal" in low_fam
        )

        rec = grouped.get(key)
        if rec is None:
            pin_rank = pinned_lookup.get(key, 99)
            rec = {
                "family": canonical,
                "styles": set(),
                "is_monospace": is_mono,
                "is_pinned": pin_rank < 99,
                "pin_rank": pin_rank,
                "sample_file": fpath,
            }
            grouped[key] = rec
        else:
            if is_mono:
                rec["is_monospace"] = True
            if not rec["sample_file"] and fpath:
                rec["sample_file"] = fpath

        if style_first:
            rec["styles"].add(style_first)

    result: list[dict[str, Any]] = []
    for rec in grouped.values():
        styles = sorted(rec["styles"]) if rec["styles"] else ["Regular"]
        result.append(
            {
                "family": rec["family"],
                "styles": styles,
                "style_count": len(styles),
                "is_monospace": rec["is_monospace"],
                "is_pinned": rec["is_pinned"],
                "pin_rank": rec["pin_rank"],
                "sample_file": rec["sample_file"],
            }
        )

    result.sort(key=lambda r: (r["pin_rank"], r["family"].lower()))
    return result


def collect_system_fonts() -> list[dict[str, Any]]:
    """Run `fc-list` to discover installed system font families."""
    if shutil.which("fc-list"):
        rc, out = _run_cmd(
            ["fc-list", "--format=%{family}\t%{style}\t%{spacing}\t%{file}\n"],
            timeout=6.0,
            force_c_locale=True,
        )
        if rc == 0 and out.strip():
            return parse_fc_list_output(out)
    return []


def collect_pango_fallback_fonts(widget: Gtk.Widget) -> list[dict[str, Any]]:
    """Fallback font list using GTK/Pango when fc-list is unavailable."""
    pinned_lookup = {name.lower(): idx for idx, name in enumerate(PINNED_FONT_FAMILIES)}
    out: list[dict[str, Any]] = []
    try:
        ctx = widget.get_pango_context()
        if ctx is None:
            return []
        for fam in ctx.list_families():
            name = fam.get_name()
            if not name:
                continue
            key = name.lower()
            pin_rank = pinned_lookup.get(key, 99)
            out.append(
                {
                    "family": name,
                    "styles": ["Regular"],
                    "style_count": 1,
                    "is_monospace": bool(fam.is_monospace()),
                    "is_pinned": pin_rank < 99,
                    "pin_rank": pin_rank,
                    "sample_file": "",
                }
            )
    except Exception:
        return []
    out.sort(key=lambda r: (r["pin_rank"], r["family"].lower()))
    return out


# ---------------------------------------------------------------------------
# Cairo Widgets: Win7 Theme Preview Card, 16 Swatches, HSV Bars & Font Canvas
# ---------------------------------------------------------------------------

_THUMB_PIXBUF_CACHE: dict[tuple[str, int, int, int], GdkPixbuf.Pixbuf] = {}
_THUMB_CACHE_MAX = 160


def _load_cached_thumb_pixbuf(path: Path, width: int, height: int) -> GdkPixbuf.Pixbuf | None:
    """Thread-safe decoded thumbnail cache keyed by (path, mtime_ns, w, h)."""
    try:
        st = path.stat()
        mtime = int(getattr(st, "st_mtime_ns", int(st.st_mtime)))
    except OSError:
        return None
    key = (str(path), mtime, width, height)
    cached = _THUMB_PIXBUF_CACHE.get(key)
    if cached is not None:
        return cached
    try:
        pb = GdkPixbuf.Pixbuf.new_from_file_at_scale(str(path), width, height, False)
    except Exception:
        return None
    if pb is None:
        return None
    if len(_THUMB_PIXBUF_CACHE) >= _THUMB_CACHE_MAX:
        try:
            _THUMB_PIXBUF_CACHE.pop(next(iter(_THUMB_PIXBUF_CACHE)))
        except StopIteration:
            pass
    _THUMB_PIXBUF_CACHE[key] = pb
    return pb


def _pixbuf_to_surface(pb: GdkPixbuf.Pixbuf | None) -> cairo.ImageSurface | None:
    """Convert a GdkPixbuf to an ARGB32 Cairo surface using GTK4-safe PNG buffer roundtrip."""
    if pb is None:
        return None
    try:
        ok, png_bytes = pb.save_to_bufferv("png", [], [])
        if ok and png_bytes:
            return cairo.ImageSurface.create_from_png(io.BytesIO(png_bytes))
    except Exception:
        return None
    return None


def _draw_aero_glass_square(
    cr: cairo.Context,
    x: float,
    y: float,
    rw: float,
    rh: float,
    tint_hex: str,
    transparent: bool = True,
    opacity: float = 0.36,
    radius: float = 4.0,
    window_corner: bool = False,
) -> None:
    """Draw the iconic Windows 7 beveled translucent Aero Glass color tile or theme corner pane."""
    tr, tg, tb = _hex_to_rgb(tint_hex)

    def _mix_white(c: float, w: float) -> float:
        return c + (1.0 - c) * w

    def _rrect(rx: float, ry: float, w: float, h: float, r: float) -> None:
        cr.new_sub_path()
        cr.arc(rx + w - r, ry + r, r, -math.pi / 2, 0)
        cr.arc(rx + w - r, ry + h - r, r, 0, math.pi / 2)
        cr.arc(rx + r, ry + h - r, r, math.pi / 2, math.pi)
        cr.arc(rx + r, ry + r, r, math.pi, 3 * math.pi / 2)
        cr.close_path()

    # Delicate Win7 glass drop shadow
    _rrect(x + 1.2, y + 1.8, rw, rh, radius)
    cr.set_source_rgba(0.02, 0.08, 0.18, 0.26 if window_corner else 0.22)
    cr.fill()

    if window_corner:
        alpha = 0.94 if not transparent else max(0.46, min(0.74, opacity + 0.22))
    else:
        alpha = 0.96 if not transparent else max(0.60, min(0.88, opacity + 0.36))

    cr.save()
    _rrect(x, y, rw, rh, radius)
    cr.clip()

    # Luminous base crystal gradient (airy top-left -> vivid glass core -> glowing bottom edge)
    grad = cairo.LinearGradient(x, y, x + rw * 0.24, y + rh)
    grad.add_color_stop_rgba(0.0, _mix_white(tr, 0.68), _mix_white(tg, 0.68), _mix_white(tb, 0.68), alpha * 0.88)
    grad.add_color_stop_rgba(0.40, _mix_white(tr, 0.28), _mix_white(tg, 0.28), _mix_white(tb, 0.28), alpha)
    grad.add_color_stop_rgba(0.52, tr * 0.92, tg * 0.92, tb * 0.92, min(0.96, alpha + 0.08))
    grad.add_color_stop_rgba(0.86, _mix_white(tr, 0.14), _mix_white(tg, 0.14), _mix_white(tb, 0.14), min(0.94, alpha + 0.04))
    grad.add_color_stop_rgba(1.0, _mix_white(tr, 0.36), _mix_white(tg, 0.36), _mix_white(tb, 0.36), alpha)
    cr.set_source(grad)
    cr.rectangle(x, y, rw, rh)
    cr.fill()

    # Signature Win7 top-left diagonal glass glare cut
    cr.save()
    cr.move_to(x, y)
    cr.line_to(x + rw * 0.94, y)
    cr.line_to(x + rw * 0.30, y + rh * 0.56)
    cr.line_to(x, y + rh * 0.74)
    cr.close_path()
    sheen = cairo.LinearGradient(x, y, x + rw * 0.38, y + rh * 0.64)
    sheen.add_color_stop_rgba(0.0, 1.0, 1.0, 1.0, 0.72 if transparent else 0.40)
    sheen.add_color_stop_rgba(0.62, 1.0, 1.0, 1.0, 0.30 if transparent else 0.14)
    sheen.add_color_stop_rgba(1.0, 1.0, 1.0, 1.0, 0.04)
    cr.set_source(sheen)
    cr.fill()
    cr.restore()

    # Crisp twin Aero diagonal reflection ribbons
    if transparent:
        cr.move_to(x + rw * 0.16, y)
        cr.line_to(x + rw * 0.42, y)
        cr.line_to(x + rw * 0.14, y + rh)
        cr.line_to(x - rw * 0.08, y + rh)
        cr.close_path()
        cr.set_source_rgba(1.0, 1.0, 1.0, 0.24)
        cr.fill()

        cr.move_to(x + rw * 0.58, y)
        cr.line_to(x + rw * 0.74, y)
        cr.line_to(x + rw * 0.46, y + rh)
        cr.line_to(x + rw * 0.34, y + rh)
        cr.close_path()
        cr.set_source_rgba(1.0, 1.0, 1.0, 0.16)
        cr.fill()

    # Authentic Win7 theme-card corner window subtle inner frosted bevel hint
    if window_corner:
        # Soft bright upper titlebar frost glaze
        top_frost = cairo.LinearGradient(x, y, x, y + rh * 0.34)
        top_frost.add_color_stop_rgba(0.0, 1.0, 1.0, 1.0, 0.38)
        top_frost.add_color_stop_rgba(1.0, 1.0, 1.0, 1.0, 0.0)
        cr.set_source(top_frost)
        cr.rectangle(x, y, rw, rh * 0.34)
        cr.fill()

        # Recessed subtle inner client-corner plane (mimics Win7 themeui glass corner frame)
        ix, iy, iw, ih = x + 6.5, y + 11.5, rw - 13.0, rh - 17.5
        if iw > 8.0 and ih > 8.0:
            cr.set_source_rgba(1.0, 1.0, 1.0, 0.22 if transparent else 0.18)
            cr.rectangle(ix, iy, iw, ih)
            cr.fill()
            cr.set_source_rgba(0.18, 0.32, 0.48, 0.24)
            cr.set_line_width(0.8)
            cr.rectangle(ix + 0.4, iy + 0.4, iw - 0.8, ih - 0.8)
            cr.stroke()

    # Subtle bottom-rim luminous bounce
    bounce = cairo.LinearGradient(x, y + rh * 0.78, x, y + rh)
    bounce.add_color_stop_rgba(0.0, 1.0, 1.0, 1.0, 0.0)
    bounce.add_color_stop_rgba(1.0, 1.0, 1.0, 1.0, 0.32)
    cr.set_source(bounce)
    cr.rectangle(x, y + rh * 0.78, rw, rh * 0.22)
    cr.fill()

    cr.restore()

    # Inner bright white specular rim + delicate outer Win7 silver-slate border
    _rrect(x + 1.5, y + 1.5, rw - 3.0, rh - 3.0, max(1.0, radius - 1.0))
    cr.set_line_width(1.0)
    cr.set_source_rgba(1.0, 1.0, 1.0, 0.88)
    cr.stroke()

    _rrect(x + 0.5, y + 0.5, rw - 1.0, rh - 1.0, radius)
    cr.set_line_width(1.0)
    cr.set_source_rgba(0.22, 0.34, 0.48, 0.68 if transparent else 0.80)
    cr.stroke()


def _make_win7_theme_card_preview(
    tint_hex: str,
    glass_opacity: float,
    palette: tuple[str, str, str, str] | None = None,
    wallpaper_paths: list[Path] | None = None,
    stacked: bool = False,
    transparent: bool = True,
    solid_color: str | None = None,
) -> Gtk.DrawingArea:
    """
    1:1 Windows 7 Personalization Theme Tile preview (116x78):
      - Crisp single wallpaper or 3-layer Win7 fanned collage with white rims & layered drop shadows
      - Bottom-left overlapping 52x44 beveled translucent Aero Glass corner window block
      - Asynchronous background thumbnail decoding via _pixbuf_to_surface()
    """
    da = Gtk.DrawingArea()
    da.set_content_width(106)
    da.set_content_height(72)
    da.set_halign(Gtk.Align.CENTER)

    tr, tg, tb = _hex_to_rgb(tint_hex)
    if palette is None:
        palette = (
            f"#{int(tr * 105):02X}{int(tg * 105):02X}{int(tb * 105):02X}",
            tint_hex,
            f"#{min(255, int(tr * 255 + 70)):02X}{min(255, int(tg * 255 + 70)):02X}{min(255, int(tb * 255 + 70)):02X}",
            "#E6F6FF",
        )

    surfaces: list[cairo.ImageSurface | None] = [None, None, None]
    paths = [p for p in (wallpaper_paths or []) if _safe_is_file(p)][:3]

    if paths and not solid_color:
        def _decode_worker() -> None:
            decoded: list[GdkPixbuf.Pixbuf | None] = []
            for p in paths:
                decoded.append(_load_cached_thumb_pixbuf(p, 96, 62))

            def _apply() -> bool:
                changed = False
                for idx, pb in enumerate(decoded[:3]):
                    if pb is not None:
                        s = _pixbuf_to_surface(pb)
                        if s is not None:
                            surfaces[idx] = s
                            changed = True
                if changed:
                    da.queue_draw()
                return False

            GLib.idle_add(_apply)

        threading.Thread(target=_decode_worker, daemon=True).start()

    def _draw_photo_card(
        cr: cairo.Context,
        x: float,
        y: float,
        cw: float,
        ch: float,
        surf: cairo.ImageSurface | None,
        variant: int,
        angle_deg: float = 0.0,
        white_rim: bool = True,
    ) -> None:
        cr.save()
        if abs(angle_deg) > 0.01:
            cx, cy = x + cw * 0.5, y + ch * 0.5
            cr.translate(cx, cy)
            cr.rotate(math.radians(angle_deg))
            cr.translate(-cx, -cy)

        # Layered drop shadow
        cr.set_source_rgba(0.03, 0.09, 0.18, 0.26)
        cr.rectangle(x + 1.5, y + 2.0, cw, ch)
        cr.fill()

        # Crisp Win7 white photo border separating stacked fan layers
        rim = 2.0 if white_rim else 1.0
        if white_rim:
            cr.set_source_rgb(0.985, 0.99, 1.0)
            cr.rectangle(x, y, cw, ch)
            cr.fill()

        ix, iy, iw, ih = x + rim, y + rim, cw - 2.0 * rim, ch - 2.0 * rim
        cr.save()
        cr.rectangle(ix, iy, iw, ih)
        cr.clip()
        if solid_color:
            sr, sg, sb = _hex_to_rgb(solid_color)
            cr.set_source_rgb(sr, sg, sb)
            cr.rectangle(ix, iy, iw, ih)
            cr.fill()
        elif surf is not None:
            sw = surf.get_width()
            sh = surf.get_height()
            if sw > 0 and sh > 0:
                cr.translate(ix, iy)
                cr.scale(iw / float(sw), ih / float(sh))
                cr.set_source_surface(surf, 0, 0)
                cr.paint()
        else:
            cr.translate(ix, iy)
            _draw_aurora_wallpaper(cr, iw, ih, palette, variant=variant)
        cr.restore()

        cr.set_source_rgba(0.32, 0.40, 0.50, 0.64)
        cr.set_line_width(1.0)
        cr.rectangle(x + 0.5, y + 0.5, cw - 1.0, ch - 1.0)
        cr.stroke()
        cr.restore()

    def _draw(_area: Gtk.DrawingArea, cr: cairo.Context, w: int, h: int) -> None:
        cr.save()
        if w > 0 and h > 0:
            cr.scale(float(w) / 116.0, float(h) / 78.0)
        if stacked and not solid_color:
            # Classic Win7 3-layer fanned wallpaper stack with crisp white rims (back -> mid -> front)
            _draw_photo_card(cr, 37.0, 4.0, 69.0, 45.0, surfaces[2], variant=2, angle_deg=6.0, white_rim=True)
            _draw_photo_card(cr, 30.0, 9.0, 69.0, 45.0, surfaces[1], variant=1, angle_deg=-5.0, white_rim=True)
            _draw_photo_card(cr, 23.0, 14.0, 72.0, 46.0, surfaces[0], variant=0, angle_deg=0.0, white_rim=True)
        else:
            _draw_photo_card(cr, 23.0, 7.0, 86.0, 54.0, surfaces[0], variant=0, angle_deg=0.0, white_rim=False)

        # Signature bottom-left overlapping 52x44 translucent Aero Glass corner window block
        _draw_aero_glass_square(
            cr,
            2.0,
            78.0 - 46.0,
            52.0,
            44.0,
            tint_hex,
            transparent=transparent,
            opacity=glass_opacity,
            radius=4.5,
            window_corner=True,
        )
        cr.restore()

    da.set_draw_func(_draw)
    return da


def _make_bottom_tile_bg_icon(
    wallpaper_path: Path | None,
    solid_color: str | None = None,
    tint_hex: str = "#74B8FC",
) -> Gtk.DrawingArea:
    """Authentic Win7 48px-tall crisp framed Desktop Background thumbnail (56x48) for Personalization bottom bar."""
    da = Gtk.DrawingArea()
    da.set_content_width(56)
    da.set_content_height(48)
    da.set_halign(Gtk.Align.CENTER)
    da.set_valign(Gtk.Align.CENTER)

    surf_holder: list[cairo.ImageSurface | None] = [None]
    if wallpaper_path is not None and _safe_is_file(wallpaper_path) and not solid_color:
        def _worker() -> None:
            pb = _load_cached_thumb_pixbuf(wallpaper_path, 52, 36)
            if pb is not None:
                def _apply() -> bool:
                    surf_holder[0] = _pixbuf_to_surface(pb)
                    da.queue_draw()
                    return False
                GLib.idle_add(_apply)
        threading.Thread(target=_worker, daemon=True).start()

    def _draw(_a: Gtk.DrawingArea, cr: cairo.Context, w: int, h: int) -> None:
        # Centered 52x36 crisp Win7 desktop thumbnail inside 56x48 icon slot
        fx, fy, fw, fh = 2.0, 6.0, w - 4.0, h - 12.0

        # Subtle drop shadow
        cr.set_source_rgba(0.04, 0.10, 0.20, 0.22)
        cr.rectangle(fx + 1.0, fy + 1.5, fw, fh)
        cr.fill()

        # Wallpaper interior
        sx, sy, sw, sh = fx + 1.0, fy + 1.0, fw - 2.0, fh - 2.0
        cr.save()
        cr.rectangle(sx, sy, sw, sh)
        cr.clip()
        if solid_color:
            sr, sg, sb = _hex_to_rgb(solid_color)
            cr.set_source_rgb(sr, sg, sb)
            cr.rectangle(sx, sy, sw, sh)
            cr.fill()
        elif surf_holder[0] is not None:
            iw, ih = surf_holder[0].get_width(), surf_holder[0].get_height()
            if iw > 0 and ih > 0:
                cr.translate(sx, sy)
                cr.scale(sw / float(iw), sh / float(ih))
                cr.set_source_surface(surf_holder[0], 0, 0)
                cr.paint()
        else:
            tr, tg, tb = _hex_to_rgb(tint_hex)
            grad = cairo.LinearGradient(sx, sy, sx + sw, sy + sh)
            grad.add_color_stop_rgb(0.0, tr * 0.42, tg * 0.54, min(1.0, tb * 0.84 + 0.14))
            grad.add_color_stop_rgb(1.0, min(1.0, tr + 0.25), min(1.0, tg + 0.28), min(1.0, tb + 0.30))
            cr.set_source(grad)
            cr.rectangle(sx, sy, sw, sh)
            cr.fill()
        cr.restore()

        # Fine inner specular highlight + crisp outer dark-slate frame
        cr.set_source_rgba(1.0, 1.0, 1.0, 0.55)
        cr.set_line_width(1.0)
        cr.rectangle(fx + 1.5, fy + 1.5, fw - 3.0, fh - 3.0)
        cr.stroke()

        cr.set_source_rgba(0.28, 0.36, 0.46, 0.78)
        cr.set_line_width(1.0)
        cr.rectangle(fx + 0.5, fy + 0.5, fw - 1.0, fh - 1.0)
        cr.stroke()

    da.set_draw_func(_draw)
    return da


def _make_bottom_tile_color_icon(state: dict[str, Any]) -> Gtk.DrawingArea:
    """Authentic Win7 38x38 luminous beveled Aero Glass refraction square (in 56x48 slot)."""
    da = Gtk.DrawingArea()
    da.set_content_width(56)
    da.set_content_height(48)
    da.set_halign(Gtk.Align.CENTER)
    da.set_valign(Gtk.Align.CENTER)

    def _draw(_a: Gtk.DrawingArea, cr: cairo.Context, w: int, h: int) -> None:
        hx = str(state.get("tint") or "#74B8FC")
        trans = bool(state.get("transparency", True))
        op = float(state.get("opacity", 0.36))
        box_sz = 38.0
        ox = round((w - box_sz) * 0.5)
        oy = round((h - box_sz) * 0.5)
        _draw_aero_glass_square(cr, ox, oy, box_sz, box_sz, hx, transparent=trans, opacity=op, radius=4.5)

    da.set_draw_func(_draw)
    return da


def _make_bottom_tile_sound_icon() -> Gtk.DrawingArea:
    """Authentic 1:1 clean-room Win7 Sounds icon (56x48): angled glossy speaker + 3 blue musical notes."""
    da = Gtk.DrawingArea()
    da.set_content_width(56)
    da.set_content_height(48)
    da.set_halign(Gtk.Align.CENTER)
    da.set_valign(Gtk.Align.CENTER)

    def _draw(_a: Gtk.DrawingArea, cr: cairo.Context, w: int, h: int) -> None:
        # 1. Soft floor shadow under angled speaker
        cr.save()
        cr.translate(29.0, 42.5)
        cr.scale(1.0, 0.32)
        sh_grad = cairo.RadialGradient(0, 0, 2.0, 0, 0, 19.0)
        sh_grad.add_color_stop_rgba(0.0, 0.04, 0.10, 0.20, 0.36)
        sh_grad.add_color_stop_rgba(1.0, 0.04, 0.10, 0.20, 0.0)
        cr.set_source(sh_grad)
        cr.arc(0, 0, 19.0, 0, 2 * math.pi)
        cr.fill()
        cr.restore()

        # 2. Angled glossy Win7 acoustic speaker body (perspective cabinet)
        cr.save()
        # Lower dark chassis base
        cr.move_to(13.0, 32.5)
        cr.line_to(28.0, 24.5)
        cr.line_to(44.0, 31.0)
        cr.line_to(43.5, 36.2)
        cr.line_to(29.0, 44.2)
        cr.line_to(13.5, 37.8)
        cr.close_path()
        base_grad = cairo.LinearGradient(13.0, 28.0, 44.0, 42.0)
        base_grad.add_color_stop_rgb(0.0, 0.22, 0.26, 0.31)
        base_grad.add_color_stop_rgb(0.50, 0.09, 0.11, 0.15)
        base_grad.add_color_stop_rgb(1.0, 0.18, 0.22, 0.28)
        cr.set_source(base_grad)
        cr.fill_preserve()
        cr.set_source_rgba(0.05, 0.07, 0.11, 0.90)
        cr.set_line_width(1.0)
        cr.stroke()

        # Glossy top face plate (tilted silver-graphite bevel)
        cr.move_to(12.5, 31.8)
        cr.line_to(28.0, 23.6)
        cr.line_to(44.2, 30.2)
        cr.line_to(29.0, 39.0)
        cr.close_path()
        top_grad = cairo.LinearGradient(13.0, 23.6, 44.0, 39.0)
        top_grad.add_color_stop_rgb(0.0, 0.78, 0.83, 0.88)
        top_grad.add_color_stop_rgb(0.32, 0.44, 0.49, 0.56)
        top_grad.add_color_stop_rgb(0.62, 0.16, 0.19, 0.24)
        top_grad.add_color_stop_rgb(1.0, 0.36, 0.41, 0.48)
        cr.set_source(top_grad)
        cr.fill_preserve()
        cr.set_source_rgba(0.90, 0.94, 0.98, 0.72)
        cr.set_line_width(0.9)
        cr.stroke()

        # Recessed woofer acoustic cone ellipse
        cr.save()
        cr.translate(28.4, 31.2)
        cr.rotate(math.radians(-6.0))
        cr.scale(1.0, 0.56)
        cone_grad = cairo.RadialGradient(-1.5, -1.5, 1.0, 0.0, 0.0, 9.8)
        cone_grad.add_color_stop_rgb(0.0, 0.28, 0.32, 0.38)
        cone_grad.add_color_stop_rgb(0.65, 0.08, 0.10, 0.14)
        cone_grad.add_color_stop_rgb(1.0, 0.56, 0.62, 0.68)
        cr.set_source(cone_grad)
        cr.arc(0, 0, 9.8, 0, 2 * math.pi)
        cr.fill()
        cr.set_source_rgba(0.84, 0.89, 0.95, 0.68)
        cr.set_line_width(1.1)
        cr.arc(0, 0, 9.5, 0, 2 * math.pi)
        cr.stroke()

        # Metallic center dust cap
        cap_grad = cairo.RadialGradient(-1.2, -1.2, 0.4, 0.0, 0.0, 3.8)
        cap_grad.add_color_stop_rgb(0.0, 0.96, 0.98, 1.0)
        cap_grad.add_color_stop_rgb(0.55, 0.56, 0.64, 0.74)
        cap_grad.add_color_stop_rgb(1.0, 0.18, 0.22, 0.28)
        cr.set_source(cap_grad)
        cr.arc(0, 0, 3.8, 0, 2 * math.pi)
        cr.fill()
        cr.restore()
        cr.restore()

        # 3. Three vivid Win7 cobalt-to-aqua floating musical notes above the speaker
        def _note_head(cx: float, cy: float, rx: float = 3.2, ry: float = 2.3) -> None:
            cr.save()
            cr.translate(cx, cy)
            cr.rotate(math.radians(-22.0))
            cr.scale(rx, ry)
            ng = cairo.RadialGradient(-0.3, -0.3, 0.1, 0.0, 0.0, 1.1)
            ng.add_color_stop_rgb(0.0, 0.52, 0.86, 1.0)
            ng.add_color_stop_rgb(0.52, 0.10, 0.48, 0.88)
            ng.add_color_stop_rgb(1.0, 0.04, 0.24, 0.58)
            cr.set_source(ng)
            cr.arc(0, 0, 1.0, 0, 2 * math.pi)
            cr.fill()
            cr.set_source_rgba(0.04, 0.20, 0.48, 0.78)
            cr.set_line_width(0.28)
            cr.arc(0, 0, 1.0, 0, 2 * math.pi)
            cr.stroke()
            cr.restore()

        # Left single eighth note (♪)
        cr.set_line_cap(cairo.LINE_CAP_ROUND)
        cr.set_source_rgb(0.08, 0.42, 0.82)
        cr.set_line_width(1.9)
        cr.move_to(17.5, 22.8)
        cr.line_to(17.5, 10.6)
        cr.stroke()
        cr.move_to(17.5, 10.8)
        cr.curve_to(22.2, 11.4, 23.4, 14.5, 21.6, 17.4)
        cr.set_line_width(2.0)
        cr.stroke()
        _note_head(15.2, 23.2, 3.1, 2.2)

        # Center-right beamed pair of eighth notes (♫)
        beam_grad = cairo.LinearGradient(28.0, 5.5, 42.0, 14.0)
        beam_grad.add_color_stop_rgb(0.0, 0.26, 0.68, 0.98)
        beam_grad.add_color_stop_rgb(0.60, 0.08, 0.44, 0.86)
        beam_grad.add_color_stop_rgb(1.0, 0.05, 0.28, 0.66)

        # Stems
        cr.set_source(beam_grad)
        cr.set_line_width(1.9)
        cr.move_to(30.4, 19.6)
        cr.line_to(30.4, 7.6)
        cr.move_to(41.8, 22.4)
        cr.line_to(41.8, 10.4)
        cr.stroke()

        # Glossy angled top beam
        cr.move_to(29.8, 6.4)
        cr.line_to(42.5, 9.2)
        cr.line_to(42.5, 12.2)
        cr.line_to(29.8, 9.4)
        cr.close_path()
        cr.set_source(beam_grad)
        cr.fill()
        cr.set_source_rgba(0.86, 0.96, 1.0, 0.72)
        cr.set_line_width(0.8)
        cr.move_to(30.4, 7.1)
        cr.line_to(41.9, 9.6)
        cr.stroke()

        _note_head(28.0, 20.0, 3.2, 2.3)
        _note_head(39.4, 22.8, 3.2, 2.3)

    da.set_draw_func(_draw)
    return da


def _make_win7_swatch_gem(hex_color: str, width: int = 52, height: int = 52) -> Gtk.DrawingArea:
    """Authentic Windows 7 Window Color 52x52 beveled crystal glass swatch square."""
    da = Gtk.DrawingArea()
    da.set_content_width(width)
    da.set_content_height(height)
    da.set_halign(Gtk.Align.CENTER)
    da.set_valign(Gtk.Align.CENTER)

    def _draw(_a: Gtk.DrawingArea, cr: cairo.Context, w: int, h: int) -> None:
        _draw_aero_glass_square(
            cr,
            1.0,
            1.0,
            w - 2.0,
            h - 2.0,
            hex_color,
            transparent=True,
            opacity=0.46,
            radius=3.5,
        )

    da.set_draw_func(_draw)
    return da


def _make_win7_info_badge(size: int = 16) -> Gtk.DrawingArea:
    """Crisp 16x16 Win7 glossy blue circular information icon ('i')."""
    da = Gtk.DrawingArea()
    da.set_content_width(size)
    da.set_content_height(size)
    da.set_valign(Gtk.Align.CENTER)

    def _draw(_a: Gtk.DrawingArea, cr: cairo.Context, w: int, h: int) -> None:
        cx, cy = w * 0.5, h * 0.5
        r = min(w, h) * 0.5 - 1.0
        bg = cairo.RadialGradient(cx - r * 0.25, cy - r * 0.35, r * 0.1, cx, cy, r)
        bg.add_color_stop_rgb(0.0, 0.54, 0.80, 1.0)
        bg.add_color_stop_rgb(0.55, 0.14, 0.45, 0.84)
        bg.add_color_stop_rgb(1.0, 0.08, 0.28, 0.62)
        cr.set_source(bg)
        cr.arc(cx, cy, r, 0, 2 * math.pi)
        cr.fill()

        cr.set_source_rgba(0.08, 0.26, 0.54, 0.88)
        cr.set_line_width(0.9)
        cr.arc(cx, cy, r, 0, 2 * math.pi)
        cr.stroke()

        # Crisp white 'i' glyph
        cr.set_source_rgb(1.0, 1.0, 1.0)
        cr.arc(cx, cy - r * 0.44, 1.25, 0, 2 * math.pi)
        cr.fill()
        cr.set_line_width(1.9)
        cr.set_line_cap(cairo.LINE_CAP_ROUND)
        cr.move_to(cx, cy - r * 0.12)
        cr.line_to(cx, cy + r * 0.48)
        cr.stroke()

    da.set_draw_func(_draw)
    return da


def _make_win7_disclosure_orb(expanded_ref: list[bool], hovered_ref: list[bool]) -> Gtk.DrawingArea:
    """Authentic 18x18 Windows 7 circular beveled disclosure button with crisp chevron (⌄/⌃)."""
    da = Gtk.DrawingArea()
    da.set_content_width(18)
    da.set_content_height(18)
    da.set_valign(Gtk.Align.CENTER)

    def _draw(_a: Gtk.DrawingArea, cr: cairo.Context, w: int, h: int) -> None:
        cx, cy = w * 0.5, h * 0.5
        r = min(w, h) * 0.5 - 1.0
        hov = bool(hovered_ref[0])
        exp = bool(expanded_ref[0])

        bg = cairo.LinearGradient(0, cy - r, 0, cy + r)
        if hov:
            bg.add_color_stop_rgb(0.0, 0.96, 0.99, 1.0)
            bg.add_color_stop_rgb(0.48, 0.86, 0.95, 1.0)
            bg.add_color_stop_rgb(0.52, 0.74, 0.90, 0.99)
            bg.add_color_stop_rgb(1.0, 0.86, 0.95, 1.0)
        else:
            bg.add_color_stop_rgb(0.0, 1.0, 1.0, 1.0)
            bg.add_color_stop_rgb(0.48, 0.94, 0.96, 0.98)
            bg.add_color_stop_rgb(0.52, 0.87, 0.90, 0.94)
            bg.add_color_stop_rgb(1.0, 0.95, 0.97, 0.99)
        cr.set_source(bg)
        cr.arc(cx, cy, r, 0, 2 * math.pi)
        cr.fill()

        # Inner highlight ring
        cr.set_source_rgba(1.0, 1.0, 1.0, 0.88)
        cr.set_line_width(0.9)
        cr.arc(cx, cy, r - 1.0, 0, 2 * math.pi)
        cr.stroke()

        # Outer silver / ice-blue rim
        if hov:
            cr.set_source_rgb(0.24, 0.50, 0.70)
        else:
            cr.set_source_rgb(0.56, 0.62, 0.69)
        cr.set_line_width(1.0)
        cr.arc(cx, cy, r, 0, 2 * math.pi)
        cr.stroke()

        # Crisp anti-aliased Win7 V-chevron
        cr.set_source_rgb(0.11, 0.24, 0.42)
        cr.set_line_width(1.6)
        cr.set_line_cap(cairo.LINE_CAP_ROUND)
        cr.set_line_join(cairo.LINE_JOIN_ROUND)
        if exp:
            cr.move_to(cx - 3.6, cy + 1.6)
            cr.line_to(cx, cy - 2.0)
            cr.line_to(cx + 3.6, cy + 1.6)
        else:
            cr.move_to(cx - 3.6, cy - 1.6)
            cr.line_to(cx, cy + 2.0)
            cr.line_to(cx + 3.6, cy - 1.6)
        cr.stroke()

    da.set_draw_func(_draw)
    return da


def _make_win7_uac_shield_icon(size: int = 16) -> Gtk.DrawingArea:
    """Crisp 16x16 Win7 4-quadrant UAC shield vector icon (clean-room Cairo)."""
    da = Gtk.DrawingArea()
    da.set_content_width(size)
    da.set_content_height(size)
    da.set_valign(Gtk.Align.CENTER)

    def _draw(_a: Gtk.DrawingArea, cr: cairo.Context, w: int, h: int) -> None:
        def _shield_path(inset: float) -> None:
            x0, y0 = 2.0 + inset, 1.2 + inset
            x1 = w - 2.0 - inset
            cx = w * 0.5
            ym = h * 0.56
            yb = h - 1.4 - inset
            cr.new_sub_path()
            cr.move_to(cx, y0)
            cr.line_to(x1, y0 + 1.8)
            cr.curve_to(x1, ym, cx + 3.2, yb - 1.6, cx, yb)
            cr.curve_to(cx - 3.2, yb - 1.6, x0, ym, x0, y0 + 1.8)
            cr.close_path()

        cr.save()
        _shield_path(0.6)
        cr.clip()
        cx, cy = w * 0.5, h * 0.50
        # Top-left: Win7 royal blue
        cr.set_source_rgb(0.16, 0.49, 0.86)
        cr.rectangle(0, 0, cx, cy)
        cr.fill()
        # Top-right: Win7 warm amber-gold
        cr.set_source_rgb(0.95, 0.78, 0.14)
        cr.rectangle(cx, 0, w - cx, cy)
        cr.fill()
        # Bottom-left: Win7 warm gold
        cr.set_source_rgb(0.92, 0.72, 0.10)
        cr.rectangle(0, cy, cx, h - cy)
        cr.fill()
        # Bottom-right: Win7 royal blue
        cr.set_source_rgb(0.12, 0.44, 0.80)
        cr.rectangle(cx, cy, w - cx, h - cy)
        cr.fill()

        # Glossy top highlight sheen
        sheen = cairo.LinearGradient(0, 1.0, 0, cy)
        sheen.add_color_stop_rgba(0.0, 1.0, 1.0, 1.0, 0.45)
        sheen.add_color_stop_rgba(1.0, 1.0, 1.0, 1.0, 0.0)
        cr.set_source(sheen)
        cr.rectangle(0, 0, w, cy)
        cr.fill()
        cr.restore()

        # Metallic outer silver-slate rim
        _shield_path(0.4)
        cr.set_source_rgba(0.28, 0.34, 0.42, 0.90)
        cr.set_line_width(1.0)
        cr.stroke()

    da.set_draw_func(_draw)
    return da


def _make_bg_position_preview(
    mode_getter: Callable[[], str],
    surface_holder: list[cairo.ImageSurface | None],
    solid_hex_holder: list[str],
) -> Gtk.DrawingArea:
    """
    Authentic Win7 44x32 miniature desktop-fit preview for the Picture Position combo button
    and dropdown items (Fill / Fit / Stretch / Tile / Center).
    """
    da = Gtk.DrawingArea()
    da.set_content_width(44)
    da.set_content_height(32)
    da.set_valign(Gtk.Align.CENTER)

    def _draw(_a: Gtk.DrawingArea, cr: cairo.Context, w: int, h: int) -> None:
        mode = mode_getter()
        surf = surface_holder[0]
        bg_r, bg_g, bg_b = _hex_to_rgb(solid_hex_holder[0] or "#1E3A5F")

        # Recessed thin Win7 desktop screen background
        ix, iy, iw, ih = 1.5, 1.5, w - 3.0, h - 3.0
        cr.save()
        cr.rectangle(ix, iy, iw, ih)
        cr.clip()

        # Screen backdrop (visible for Fit / Center letterbox margins)
        cr.set_source_rgb(bg_r * 0.45, bg_g * 0.48, bg_b * 0.56)
        cr.rectangle(ix, iy, iw, ih)
        cr.fill()

        def _paint_photo_box(bx: float, by: float, bw: float, bh: float, cover: bool = False) -> None:
            cr.save()
            cr.rectangle(bx, by, bw, bh)
            cr.clip()
            if surf is not None:
                sw, sh = float(surf.get_width()), float(surf.get_height())
                if sw > 0 and sh > 0:
                    if cover:
                        scale = max(bw / sw, bh / sh)
                        dw, dh = sw * scale, sh * scale
                        cr.translate(bx + (bw - dw) * 0.5, by + (bh - dh) * 0.5)
                        cr.scale(scale, scale)
                    else:
                        cr.translate(bx, by)
                        cr.scale(bw / sw, bh / sh)
                    cr.set_source_surface(surf, 0, 0)
                    cr.paint()
            else:
                grad = cairo.LinearGradient(bx, by, bx + bw, by + bh)
                grad.add_color_stop_rgb(0.0, 0.14, 0.46, 0.82)
                grad.add_color_stop_rgb(0.60, 0.24, 0.68, 0.94)
                grad.add_color_stop_rgb(1.0, 0.46, 0.84, 0.68)
                cr.set_source(grad)
                cr.rectangle(bx, by, bw, bh)
                cr.fill()
            cr.restore()

        if mode == "zoom":
            # Fill: full edge-to-edge cover crop
            _paint_photo_box(ix, iy, iw, ih, cover=True)
        elif mode == "scaled":
            # Fit: clear left/right letterbox bars showing preserved aspect ratio
            pad_x = 5.0
            _paint_photo_box(ix + pad_x, iy, iw - 2.0 * pad_x, ih, cover=False)
        elif mode == "stretched":
            # Stretch: full stretch across entire frame with subtle side guide lines
            _paint_photo_box(ix, iy, iw, ih, cover=False)
        elif mode == "wallpaper":
            # Tile: crisp 2x2 mosaic
            hw, hh = iw * 0.5, ih * 0.5
            for gy in range(2):
                for gx in range(2):
                    _paint_photo_box(ix + gx * hw, iy + gy * hh, hw - 0.5, hh - 0.5, cover=True)
        else:
            # Center: centered inset image surrounded by desktop color
            cw, ch = iw * 0.58, ih * 0.58
            cx, cy = ix + (iw - cw) * 0.5, iy + (ih - ch) * 0.5
            _paint_photo_box(cx, cy, cw, ch, cover=True)

        cr.restore()

        # Crisp Win7 outer monitor frame
        cr.set_source_rgba(0.28, 0.36, 0.46, 0.82)
        cr.set_line_width(1.0)
        cr.rectangle(0.5, 0.5, w - 1.0, h - 1.0)
        cr.stroke()

    da.set_draw_func(_draw)
    return da


def _make_hsv_gradient_bar(mode: str, hsv_state: dict[str, Any]) -> Gtk.DrawingArea:
    """Live Cairo HSV gradient strip for Hue / Saturation / Brightness mixer sliders."""
    da = Gtk.DrawingArea()
    da.set_hexpand(True)
    da.set_content_height(10)

    def _draw(_a: Gtk.DrawingArea, cr: cairo.Context, w: int, h: int) -> None:
        h_deg = float(hsv_state.get("h", 210.0))
        s_pct = float(hsv_state.get("s", 60.0))
        v_pct = float(hsv_state.get("v", 95.0))
        grad = cairo.LinearGradient(0.0, 0.0, float(w), 0.0)
        if mode == "h":
            for i in range(7):
                frac = i / 6.0
                r, g, b = colorsys.hsv_to_rgb(frac, 0.85, 0.95)
                grad.add_color_stop_rgb(frac, r, g, b)
        elif mode == "s":
            r0, g0, b0 = colorsys.hsv_to_rgb((h_deg % 360.0) / 360.0, 0.0, max(0.25, v_pct / 100.0))
            r1, g1, b1 = colorsys.hsv_to_rgb((h_deg % 360.0) / 360.0, 1.0, max(0.25, v_pct / 100.0))
            grad.add_color_stop_rgb(0.0, r0, g0, b0)
            grad.add_color_stop_rgb(1.0, r1, g1, b1)
        else:
            r0, g0, b0 = colorsys.hsv_to_rgb((h_deg % 360.0) / 360.0, s_pct / 100.0, 0.0)
            r1, g1, b1 = colorsys.hsv_to_rgb((h_deg % 360.0) / 360.0, s_pct / 100.0, 1.0)
            grad.add_color_stop_rgb(0.0, r0, g0, b0)
            grad.add_color_stop_rgb(1.0, r1, g1, b1)
        cr.set_source(grad)
        cr.rectangle(0.5, 0.5, max(1.0, w - 1.0), max(1.0, h - 1.0))
        cr.fill()
        cr.set_source_rgba(0.45, 0.54, 0.64, 0.72)
        cr.set_line_width(1.0)
        cr.rectangle(0.5, 0.5, max(1.0, w - 1.0), max(1.0, h - 1.0))
        cr.stroke()

    da.set_draw_func(_draw)
    return da


def _make_theme_preview_widget(
    tint_hex: str,
    glass_opacity: float,
    palette: tuple[str, str, str, str] | None = None,
    wallpaper_path: Path | None = None,
) -> Gtk.DrawingArea:
    """
    Render a miniature 156x88 Windows 7 Personalization theme preview:
    aurora or real wallpaper backdrop + frosted translucent Aero window + bottom Superbar.
    """
    da = Gtk.DrawingArea()
    da.set_content_width(156)
    da.set_content_height(88)
    da.set_halign(Gtk.Align.CENTER)

    thumb_surface: list[cairo.ImageSurface | None] = [None]
    if wallpaper_path is not None and _safe_is_file(wallpaper_path):
        try:
            pb = GdkPixbuf.Pixbuf.new_from_file_at_scale(str(wallpaper_path), 156, 88, False)
            if pb is not None:
                thumb_surface[0] = _pixbuf_to_surface(pb)
        except Exception:
            thumb_surface[0] = None

    tr, tg, tb = _hex_to_rgb(tint_hex)
    if palette is None:
        palette = (
            f"#{int(tr * 110):02X}{int(tg * 110):02X}{int(tb * 110):02X}",
            tint_hex,
            f"#{min(255, int(tr * 255 + 75)):02X}{min(255, int(tg * 255 + 75)):02X}{min(255, int(tb * 255 + 75)):02X}",
            "#E2F6FF",
        )

    def _draw(_area: Gtk.DrawingArea, cr: cairo.Context, w: int, h: int) -> None:
        rad = 4.0

        def _rrect(x: float, y: float, rw: float, rh: float, r: float) -> None:
            cr.new_sub_path()
            cr.arc(x + rw - r, y + r, r, -math.pi / 2, 0)
            cr.arc(x + rw - r, y + rh - r, r, 0, math.pi / 2)
            cr.arc(x + r, y + rh - r, r, math.pi / 2, math.pi)
            cr.arc(x + r, y + r, r, math.pi, 3 * math.pi / 2)
            cr.close_path()

        cr.save()
        _rrect(0.5, 0.5, w - 1.0, h - 1.0, rad)
        cr.clip()

        # 1. Miniature wallpaper background
        if thumb_surface[0] is not None:
            sw = thumb_surface[0].get_width()
            sh = thumb_surface[0].get_height()
            if sw > 0 and sh > 0:
                cr.save()
                cr.scale(w / float(sw), h / float(sh))
                cr.set_source_surface(thumb_surface[0], 0, 0)
                cr.paint()
                cr.restore()
        else:
            _draw_aurora_wallpaper(cr, float(w), float(h), palette)

        # 2. Miniature Win7 Aero Glass window floating in center-right
        wx, wy, ww, wh = 20.0, 12.0, w - 34.0, h - 28.0
        # Drop shadow
        _rrect(wx + 1.5, wy + 2.5, ww, wh, 4.0)
        cr.set_source_rgba(0.0, 0.05, 0.14, 0.42)
        cr.fill()

        # Frosted glass outer frame
        alpha = max(0.30, min(0.84, glass_opacity + 0.18))
        _rrect(wx, wy, ww, wh, 4.0)
        g_grad = cairo.LinearGradient(wx, wy, wx, wy + wh)
        g_grad.add_color_stop_rgba(0.0, min(1.0, tr + 0.25), min(1.0, tg + 0.25), min(1.0, tb + 0.25), alpha)
        g_grad.add_color_stop_rgba(0.35, tr, tg, tb, alpha + 0.08)
        g_grad.add_color_stop_rgba(1.0, tr * 0.72, tg * 0.72, tb * 0.72, alpha + 0.12)
        cr.set_source(g_grad)
        cr.fill()

        # Specular glass top sheen + diagonal streak
        cr.save()
        _rrect(wx, wy, ww, wh, 4.0)
        cr.clip()
        sheen = cairo.LinearGradient(wx, wy, wx, wy + 15.0)
        sheen.add_color_stop_rgba(0.0, 1.0, 1.0, 1.0, 0.56)
        sheen.add_color_stop_rgba(1.0, 1.0, 1.0, 1.0, 0.08)
        cr.set_source(sheen)
        cr.rectangle(wx, wy, ww, 15.0)
        cr.fill()

        cr.move_to(wx + ww * 0.18, wy)
        cr.line_to(wx + ww * 0.40, wy)
        cr.line_to(wx + ww * 0.22, wy + wh)
        cr.line_to(wx + ww * 0.04, wy + wh)
        cr.close_path()
        cr.set_source_rgba(1.0, 1.0, 1.0, 0.18)
        cr.fill()
        cr.restore()

        # Mini caption buttons (Min, Max, Red Close)
        cr.set_source_rgba(0.88, 0.95, 1.0, 0.65)
        cr.rectangle(wx + ww - 30.0, wy + 1.0, 8.0, 7.0)
        cr.rectangle(wx + ww - 21.0, wy + 1.0, 8.0, 7.0)
        cr.fill()
        cr.set_source_rgba(0.84, 0.24, 0.22, 0.90)
        cr.rectangle(wx + ww - 12.0, wy + 1.0, 10.0, 7.0)
        cr.fill()

        # Solid crisp white client area inside mini window
        cr.rectangle(wx + 4.5, wy + 14.0, ww - 9.0, wh - 18.5)
        cr.set_source_rgb(0.985, 0.992, 1.0)
        cr.fill()
        # Mini ice-blue sidebar strip inside window
        cr.rectangle(wx + 4.5, wy + 14.0, 22.0, wh - 18.5)
        cr.set_source_rgb(0.91, 0.95, 0.99)
        cr.fill()

        # Mini window border + inner white bevel
        _rrect(wx + 0.5, wy + 0.5, ww - 1.0, wh - 1.0, 3.5)
        cr.set_line_width(1.0)
        cr.set_source_rgba(0.06, 0.14, 0.24, 0.72)
        cr.stroke()
        _rrect(wx + 1.5, wy + 1.5, ww - 3.0, wh - 3.0, 2.8)
        cr.set_source_rgba(1.0, 1.0, 1.0, 0.62)
        cr.stroke()

        # 3. Miniature bottom Aero Superbar + glossy Start Orb
        bar_h = 12.0
        bar_y = h - bar_h
        bgrad = cairo.LinearGradient(0, bar_y, 0, h)
        bgrad.add_color_stop_rgba(0.0, min(1.0, tr + 0.15), min(1.0, tg + 0.15), min(1.0, tb + 0.15), min(0.92, alpha + 0.18))
        bgrad.add_color_stop_rgba(1.0, tr * 0.55, tg * 0.55, tb * 0.55, min(0.95, alpha + 0.26))
        cr.set_source(bgrad)
        cr.rectangle(0, bar_y, w, bar_h)
        cr.fill()
        cr.set_source_rgba(1.0, 1.0, 1.0, 0.55)
        cr.rectangle(0, bar_y, w, 1.0)
        cr.fill()

        # Start orb dot
        orb = cairo.RadialGradient(9.0, bar_y + 5.5, 1.0, 9.0, bar_y + 6.0, 5.5)
        orb.add_color_stop_rgba(0.0, 0.65, 0.95, 1.0, 0.98)
        orb.add_color_stop_rgba(0.65, 0.10, 0.52, 0.88, 0.96)
        orb.add_color_stop_rgba(1.0, 0.04, 0.20, 0.45, 0.95)
        cr.arc(9.0, bar_y + 6.0, 5.0, 0, 2 * math.pi)
        cr.set_source(orb)
        cr.fill()

        cr.restore()

        # Crisp outer border around preview tile
        _rrect(0.5, 0.5, w - 1.0, h - 1.0, rad)
        cr.set_line_width(1.0)
        cr.set_source_rgba(0.18, 0.34, 0.52, 0.55)
        cr.stroke()

    da.set_draw_func(_draw)
    return da


def _make_font_specimen_canvas(state: dict[str, Any]) -> Gtk.DrawingArea:
    """
    Live multi-size PangoCairo font preview canvas (10, 12, 16, 22, 30 pt) styled
    after the Windows 7 pure-white Font Viewer specimen sheet.
    Reads `state["family"]`, `state["sample_text"]`, and `state["alphabet"]` on redraw.
    """
    da = Gtk.DrawingArea()
    da.set_hexpand(True)
    da.set_content_height(262)
    da.add_css_class("cp-font-canvas")

    def _draw(_area: Gtk.DrawingArea, cr: cairo.Context, w: int, h: int) -> None:
        cr.set_source_rgb(1.0, 1.0, 1.0)
        cr.rectangle(0, 0, w, h)
        cr.fill()

        family = str(state.get("family") or "Sans")
        sample = str(state.get("sample_text") or "The quick brown fox jumps over the lazy dog. 0123456789")
        alphabet = str(
            state.get("alphabet")
            or "abcdefghijklmnopqrstuvwxyz ABCDEFGHIJKLMNOPQRSTUVWXYZ 1234567890.:,;'\"(!?)"
        )

        # Crisp Win7 Font Viewer header block (family name + alphabet line + hairline rule)
        hdr_layout = PangoCairo.create_layout(cr)
        hdr_desc = Pango.FontDescription.new()
        hdr_desc.set_family(family)
        hdr_desc.set_weight(Pango.Weight.SEMIBOLD)
        hdr_desc.set_size(int(13 * Pango.SCALE))
        hdr_layout.set_font_description(hdr_desc)
        hdr_layout.set_text(family, -1)
        hdr_layout.set_width(int(max(60, w - 24) * Pango.SCALE))
        hdr_layout.set_ellipsize(Pango.EllipsizeMode.END)
        cr.set_source_rgb(0.0, 0.20, 0.60)
        cr.move_to(12, 7)
        PangoCairo.show_layout(cr, hdr_layout)

        alpha_layout = PangoCairo.create_layout(cr)
        alpha_desc = Pango.FontDescription.new()
        alpha_desc.set_family(family)
        alpha_desc.set_size(int(9.2 * Pango.SCALE))
        alpha_layout.set_font_description(alpha_desc)
        alpha_layout.set_single_paragraph_mode(True)
        alpha_layout.set_ellipsize(Pango.EllipsizeMode.END)
        alpha_layout.set_width(int(max(60, w - 24) * Pango.SCALE))
        alpha_layout.set_text(alphabet, -1)
        cr.set_source_rgb(0.24, 0.30, 0.38)
        cr.move_to(12, 29)
        PangoCairo.show_layout(cr, alpha_layout)

        cr.set_source_rgb(0.835, 0.875, 0.90)
        cr.set_line_width(1.0)
        cr.move_to(10, 48.5)
        cr.line_to(w - 10, 48.5)
        cr.stroke()

        y = 54.0
        left_col = 48.0
        text_width = max(80.0, float(w) - left_col - 14.0)

        for pt in PREVIEW_PT_SIZES:
            if y > h - 10:
                break
            tag_layout = PangoCairo.create_layout(cr)
            tag_desc = Pango.FontDescription.new()
            tag_desc.set_family("Monospace")
            tag_desc.set_size(int(8.2 * Pango.SCALE))
            tag_layout.set_font_description(tag_desc)
            tag_layout.set_text(f"{pt}", -1)
            cr.set_source_rgb(0.38, 0.46, 0.56)
            cr.move_to(14, y + max(1.5, pt * 0.20))
            PangoCairo.show_layout(cr, tag_layout)

            layout = PangoCairo.create_layout(cr)
            desc = Pango.FontDescription.new()
            desc.set_family(family)
            desc.set_size(int(pt * Pango.SCALE))
            layout.set_font_description(desc)
            layout.set_single_paragraph_mode(True)
            layout.set_ellipsize(Pango.EllipsizeMode.END)
            layout.set_width(int(text_width * Pango.SCALE))
            layout.set_text(sample, -1)

            _, logical = layout.get_pixel_extents()
            line_h = max(int(pt * 1.35), logical.height)

            cr.set_source_rgb(0.06, 0.09, 0.14)
            cr.move_to(left_col, y)
            PangoCairo.show_layout(cr, layout)

            y += line_h + 4.5
            if y < h - 4:
                cr.set_source_rgba(0.82, 0.87, 0.92, 0.55)
                cr.set_line_width(1.0)
                cr.move_to(10, math.floor(y - 2.0) + 0.5)
                cr.line_to(w - 10, math.floor(y - 2.0) + 0.5)
                cr.stroke()

    da.set_draw_func(_draw)
    return da


# ---------------------------------------------------------------------------
# Sub-Page A (M3.2): User Accounts Page with 45-Avatar Win7 Glass Switcher
# ---------------------------------------------------------------------------

def _make_avatar_picture(path: Path, size: int) -> Gtk.Widget | None:
    pb = _load_square_cropped_pixbuf(path, size)
    if pb is None:
        return None
    try:
        pic = Gtk.Picture.new_for_paintable(Gdk.Texture.new_for_pixbuf(pb))
        pic.set_size_request(size, size)
        pic.set_can_shrink(True)
        return pic
    except Exception:
        return None


def _load_current_user_avatar_pixbuf(
    uinfo: dict[str, Any],
    avatars: list[dict[str, Any]] | None = None,
    size: int = 128,
) -> GdkPixbuf.Pixbuf | None:
    """Resolve and square-crop the active user's portrait (~/.face -> installed -> library)."""
    cands: list[Path] = []
    home_str = str(uinfo.get("home") or Path.home())
    cands.append(Path(home_str) / ".face")
    if uinfo.get("avatar_path") is not None:
        cands.append(Path(str(uinfo["avatar_path"])))
    cands.extend(
        [
            Path(__file__).resolve().parent.parent / "common" / "assets" / "user-avatar.png",
            Path.home() / ".local" / "share" / "aero7-apps" / "common" / "assets" / "user-avatar.png",
            Path.home()
            / ".local"
            / "share"
            / "gnome-shell"
            / "extensions"
            / "aero7-glass@aero7-theme"
            / "assets"
            / "user-avatar.png",
            Path.home() / ".local" / "share" / "aero7-avatars" / "aero7-daisy.png",
            Path("/usr/share/aero7-avatars/aero7-daisy.png"),
        ]
    )
    av_list = avatars if avatars is not None else discover_avatars()
    if av_list:
        for item in av_list:
            low_n = item["path"].name.lower()
            if "daisy" in low_n or "flower" in low_n or "user" in low_n:
                cands.append(item["path"])
        cands.append(av_list[0]["path"])

    for cand in cands:
        if _safe_is_file(cand):
            pb = _load_square_cropped_pixbuf(cand, size)
            if pb is not None:
                return pb
    return None


def rebuild_users_page(win: Any, collect_user_info_fn: Callable[[], dict[str, Any]]) -> None:
    """
    Build the authentic 1:1 Windows 7 Ultimate User Accounts sub-page:
      - Left Sidebar: Control Panel Home, Manage credentials/privacy, GNOME Users, Home folder,
        and bottom See also (Personalization / System / Privacy).
      - Main White Content Pane (clean 2-column Win7 layout, NO bloated inline 45-avatar wall):
          * Heading: Make changes to your user account (#003399)
          * Left column: Win7 blue task links (Change password, Change your picture,
            Open home folder) + UAC-shield links (Manage another account, Manage credentials)
          * Right column: Iconic Win7 pale-blue glass user card (~214x86px, 56x56 portrait
            inside Win7 crystal glass frame + bold username + Administrator / Password protected);
            clicking card/avatar or 'Change your picture' enters the standalone change_picture wizard.
    """
    _ensure_personalize_b2_css()
    container = win._page_containers["users"]
    _clear_box(container)
    t = win.i18n.t
    uinfo = collect_user_info_fn()

    def _open_change_pic_from_users() -> None:
        win._change_picture_return_page = "users"
        win.navigate("change_picture", record_history=True)

    shell, pane = win._make_subpage_shell(
        "users",
        primary_links=[
            (t("usr.win7.manage_creds"), lambda: win._dispatch_action(("gcc", "privacy")), False),
            (t("usr.link_change_pic"), _open_change_pic_from_users, False),
            (t("usr.btn_gnome"), lambda: win._dispatch_action(("gcc", "users")), False),
            (t("usr.btn_home"), lambda: win._dispatch_action(("app", "explorer-home")), False),
        ],
        see_also_links=[
            (t("app.personalization"), lambda: win.navigate("personalization")),
            (t("app.system"), lambda: win.navigate("system")),
            (t("app.privacy"), lambda: win._dispatch_action(("gcc", "privacy"))),
        ],
    )
    pane.add_css_class("cp-b2-users-pane")
    pane.set_spacing(10)
    container.append(shell)

    # Top Win7 blue heading
    title = Gtk.Label(label=t("usr.win7.heading"), xalign=0.0)
    title.add_css_class("cp-page-title")
    pane.append(title)

    # Classic Win7 2-column main layout (Left task links | Right pale-blue glass user card)
    cols = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=48)
    cols.set_margin_top(10)
    cols.set_valign(Gtk.Align.START)
    cols.set_halign(Gtk.Align.START)
    pane.append(cols)

    # Left column: Win7 blue task links (plain links aligned with UAC-shield link text)
    tasks_col = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=7)
    tasks_col.set_size_request(236, -1)
    tasks_col.set_valign(Gtk.Align.START)
    cols.append(tasks_col)

    for lbl_key, cb in (
        ("usr.win7.change_password", lambda: win._dispatch_action(("gcc", "users"))),
        ("usr.link_change_pic", _open_change_pic_from_users),
        ("usr.win7.open_home", lambda: win._dispatch_action(("app", "explorer-home"))),
    ):
        lnk = win._make_win7_link(t(lbl_key), cb, wrap=False)
        lnk.set_margin_start(22)
        tasks_col.append(lnk)

    # Small gap before UAC-shield administrative links (1:1 Win7 User Accounts rhythm)
    uac_spacer = Gtk.Box()
    uac_spacer.set_margin_top(8)
    tasks_col.append(uac_spacer)

    for lbl_key, cb in (
        ("usr.win7.manage_other", lambda: win._dispatch_action(("gcc", "users"))),
        ("usr.win7.manage_creds", lambda: win._dispatch_action(("gcc", "privacy"))),
    ):
        urow = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=6)
        urow.set_valign(Gtk.Align.CENTER)
        urow.append(_make_win7_uac_shield_icon(16))
        urow.append(win._make_win7_link(t(lbl_key), cb, wrap=False))
        tasks_col.append(urow)

    # Right column: Iconic Win7 pale-blue glass user profile card (~214x86px)
    cur_pb: list[GdkPixbuf.Pixbuf | None] = [_load_current_user_avatar_pixbuf(uinfo, size=128)]
    user_card = Gtk.Button()
    user_card.add_css_class("cp-b2-user-card")
    user_card.set_halign(Gtk.Align.START)
    user_card.set_valign(Gtk.Align.START)
    user_card.set_cursor_from_name("pointer")
    display_name = str(uinfo.get("fullname") or uinfo.get("username") or "User")
    user_card.set_tooltip_text(
        t(
            "usr.win7.card_tooltip",
            user=str(uinfo.get("username") or display_name),
            home=str(uinfo.get("home") or ""),
        )
    )

    card_row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=12)
    card_row.set_valign(Gtk.Align.CENTER)
    card_row.append(_make_crystal_avatar_preview(cur_pb, size=68))

    meta_col = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=2)
    meta_col.set_valign(Gtk.Align.CENTER)
    name_lbl = Gtk.Label(label=display_name, xalign=0.0)
    name_lbl.add_css_class("cp-b2-user-card-name")
    meta_col.append(name_lbl)

    role_lbl = Gtk.Label(
        label=t("usr.admin") if uinfo.get("is_admin") else t("usr.standard"),
        xalign=0.0,
    )
    role_lbl.add_css_class("cp-b2-user-card-meta")
    meta_col.append(role_lbl)

    pwd_lbl = Gtk.Label(label=t("chgpic.pwd_protected"), xalign=0.0)
    pwd_lbl.add_css_class("cp-b2-user-card-meta")
    meta_col.append(pwd_lbl)

    card_row.append(meta_col)
    user_card.set_child(card_row)
    user_card.connect("clicked", lambda _b: _open_change_pic_from_users())
    cols.append(user_card)


# ---------------------------------------------------------------------------
# Sub-Page B (M9.1): Authentic Windows 7 Ultimate Personalization Hub
# ---------------------------------------------------------------------------

def _apply_aero_theme_settings(win: Any, theme: dict[str, Any]) -> None:
    """Apply glass color, opacity, blur radius, transparency, streak intensity & effects live."""
    gs = win.gsettings
    if gs is None:
        return
    prev_sync = win._syncing
    win._syncing = True
    try:
        tint = str(theme.get("glass_tint_color") or "#74B8FC")
        if _schema_has_key(gs, "glass-tint-color"):
            gs.set_string("glass-tint-color", tint)
        trans = bool(theme.get("enable_glass_transparency", True))
        if _schema_has_key(gs, "enable-glass-transparency"):
            gs.set_boolean("enable-glass-transparency", trans)
        if not trans and not _schema_has_key(gs, "enable-glass-transparency"):
            _write_transparency_enabled(gs, False)
        else:
            if _schema_has_key(gs, "glass-opacity"):
                gs.set_double("glass-opacity", _clamp_float(theme.get("glass_opacity"), 0.12, 0.85, 0.34))
            if _schema_has_key(gs, "blur-radius"):
                gs.set_int("blur-radius", _clamp_int(theme.get("blur_radius"), 0, 64, 10))
            if _schema_has_key(gs, "window-glass-opacity"):
                gs.set_double(
                    "window-glass-opacity",
                    _clamp_float(theme.get("window_glass_opacity"), 0.10, 0.75, 0.26),
                )
            if _schema_has_key(gs, "window-blur-radius"):
                gs.set_int("window-blur-radius", _clamp_int(theme.get("window_blur_radius"), 0, 48, 6))
        if "streak_intensity" in theme and _schema_has_key(gs, "streak-intensity"):
            gs.set_double(
                "streak-intensity",
                _clamp_float(theme.get("streak_intensity"), 0.0, 1.0, 0.30),
            )
        effects = theme.get("effects")
        if isinstance(effects, dict):
            for ek, ev in effects.items():
                if _schema_has_key(gs, ek):
                    gs.set_boolean(ek, bool(ev))
    except Exception:
        pass
    finally:
        win._syncing = prev_sync

    sync_personalization_from_gsettings(win)


def sync_personalization_from_gsettings(win: Any) -> None:
    """Synchronize Personalization Hub summaries & Window Color sub-page with live GSettings."""
    wc_sync = getattr(win, "_wc_sync_fn", None)
    if callable(wc_sync) and getattr(win, "current_page", "") == "window_color":
        try:
            wc_sync()
        except Exception:
            pass

    widgets = getattr(win, "_pers_widgets", None)
    if not widgets:
        return
    refresh_hub = widgets.get("refresh_hub_live")
    if callable(refresh_hub):
        try:
            refresh_hub()
        except Exception:
            pass


def _describe_desktop_background_summary(live: dict[str, Any], t_fn: Callable[..., str]) -> str:
    """Format the 1-line Desktop Background subtitle for the Personalization bottom bar."""
    if live.get("picture_options") == "none":
        return t_fn("pers.bottom.bg_solid")
    slide = live.get("slideshow") or {}
    if slide.get("enabled"):
        tid = str(slide.get("theme_id") or "")
        for bt in BUILTIN_AERO_THEMES:
            if bt["id"] == tid:
                return t_fn("pers.bottom.bg_slideshow_fmt", name=t_fn(bt["name_key"]))
        sel = slide.get("selected_wallpapers") or []
        if len(sel) >= 2:
            return t_fn("pers.bottom.bg_multi_fmt", n=len(sel))
        wps = discover_wallpapers(slide.get("folders") or [], limit=60)
        return t_fn("pers.bottom.bg_multi_fmt", n=max(2, len(wps)))

    cur_p = _uri_to_local_path(live.get("picture_uri", ""))
    if cur_p is not None:
        low = str(cur_p).lower()
        if "aero7-desktop" in low or "windows7" in low:
            return t_fn("pers.bottom.bg_default")
        for bt in BUILTIN_AERO_THEMES:
            if f"/{bt['id']}/" in low.replace("\\", "/"):
                return t_fn(bt["name_key"])
        return cur_p.stem
    return t_fn("pers.bottom.bg_default")


def rebuild_personalization_page(
    win: Any,
    make_glass_swatch_tile_fn: Callable[[str], Gtk.DrawingArea] | None = None,
) -> None:
    """
    Build the 1:1 Windows 7 Ultimate Personalization Hub (M9.1):
      - Left Sidebar: Control Panel Home, Change desktop icons (M9.7 dialog),
        Change mouse pointers (M9.8 Track C dialog), Change your account picture
        (M9.7 wizard page), and bottom See also (Display / Taskbar & Start Menu / Ease of Access).
      - Center Scrollable White Bordered Theme Gallery:
          * My Themes (live Unsaved Theme detection + Save theme + saved custom themes with right-click/delete)
          * Aero Themes (7) (Windows 7 / Architecture / Characters / Landscapes / Nature / Scenes / China)
            with Cairo Win7 stacked wallpaper collage + bottom-left translucent Aero Glass color square.
      - Bottom 3 Entry Tiles ONLY (NO Screen Saver):
          * Desktop Background (M9.2)
          * Window Color (M9.3)
          * Sounds (M9.4 Track C bridge)
    """
    _ = make_glass_swatch_tile_fn
    _ensure_personalize_b2_css()
    container = win._page_containers["personalization"]
    _clear_box(container)
    win._pers_widgets = {}
    t = win.i18n.t
    gs = win.gsettings
    has_gs = gs is not None

    def _open_change_picture() -> None:
        win._change_picture_return_page = "personalization"
        win.navigate("change_picture", record_history=True)

    shell, pane = win._make_subpage_shell(
        "personalization",
        primary_links=[
            (t("pers.sidebar.desktop_icons"), lambda: open_desktop_icons_dialog(win), False),
            (t("pers.sidebar.mouse_pointers"), lambda: open_mouse_pointers_dialog(win), False),
            (t("pers.sidebar.account_picture"), _open_change_picture, False),
        ],
        see_also_links=[
            (t("app.display"), lambda: win.navigate("display")),
            (t("pers.sidebar.taskbar_start"), lambda: win._dispatch_action(("app", "aero7-prefs"))),
            (t("pers.sidebar.ease_access"), lambda: win._dispatch_action(("gcc", "universal-access"))),
        ],
        scrollable=False,
    )
    pane.add_css_class("cp-b2-pers-pane")
    pane.set_spacing(6)
    container.append(shell)

    title = Gtk.Label(label=t("pers.hub_title"), xalign=0.0)
    title.add_css_class("cp-page-title")
    pane.append(title)

    sub = Gtk.Label(label=t("pers.hub_subtitle"), xalign=0.0)
    sub.add_css_class("cp-page-subtitle")
    sub.set_wrap(True)
    pane.append(sub)

    if not has_gs:
        warn = Gtk.Label(label=t("notice.gsettings_missing"), xalign=0.0)
        warn.add_css_class("cp-notice-bar")
        warn.set_wrap(True)
        pane.append(warn)

    # Center White Bordered Scrollable Theme Gallery (1:1 Win7)
    gallery_frame = Gtk.ScrolledWindow()
    gallery_frame.add_css_class("cp-pers-gallery-frame")
    gallery_frame.add_css_class("cp-b2-gallery-frame")
    gallery_frame.set_policy(Gtk.PolicyType.NEVER, Gtk.PolicyType.AUTOMATIC)
    gallery_frame.set_hexpand(True)
    gallery_frame.set_vexpand(True)
    gallery_frame.set_min_content_height(248)
    pane.append(gallery_frame)

    gallery_inner = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8)
    gallery_inner.add_css_class("cp-pers-gallery-inner")
    gallery_inner.add_css_class("cp-b2-gallery-inner")
    gallery_frame.set_child(gallery_inner)

    my_themes_section = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=4)
    gallery_inner.append(my_themes_section)

    aero_section = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=4)
    gallery_inner.append(aero_section)

    # Bottom 3-Entry Bar: Authentic Win7 Vertical Icon-on-Top + Centered Blue Title + Gray Subtitle
    # (Desktop Background | Window Color | Sounds — STRICTLY NO Screen Saver)
    bottom_bar = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=16)
    bottom_bar.add_css_class("cp-pers-bottom-bar")
    bottom_bar.add_css_class("cp-b2-bottom-bar")
    bottom_bar.set_homogeneous(True)
    bottom_bar.set_margin_top(4)
    pane.append(bottom_bar)

    color_icon_state: dict[str, Any] = {"tint": "#74B8FC", "transparency": True, "opacity": 0.34}
    bottom_refs: dict[str, Any] = {}

    def _make_bottom_entry(
        icon_slot: Gtk.Box,
        title_text: str,
        on_click: Callable[[], Any],
    ) -> Gtk.Label:
        btn = Gtk.Button()
        btn.add_css_class("cp-win7-bottom-tile")
        btn.add_css_class("cp-b2-bottom-tile")
        btn.set_cursor_from_name("pointer")
        col = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=2)
        col.set_halign(Gtk.Align.CENTER)
        col.set_valign(Gtk.Align.CENTER)

        icon_slot.set_halign(Gtk.Align.CENTER)
        icon_slot.set_valign(Gtk.Align.CENTER)
        icon_slot.set_size_request(56, 48)
        icon_slot.set_margin_bottom(2)
        col.append(icon_slot)

        tl = Gtk.Label(label=title_text)
        tl.add_css_class("cp-win7-bottom-tile-title")
        tl.set_halign(Gtk.Align.CENTER)
        tl.set_justify(Gtk.Justification.CENTER)
        col.append(tl)

        sl = Gtk.Label(label="")
        sl.add_css_class("cp-win7-bottom-tile-sub")
        sl.set_halign(Gtk.Align.CENTER)
        sl.set_justify(Gtk.Justification.CENTER)
        sl.set_ellipsize(Pango.EllipsizeMode.END)
        sl.set_max_width_chars(24)
        col.append(sl)

        btn.set_child(col)
        btn.connect("clicked", lambda _b: on_click())
        bottom_bar.append(btn)
        return sl

    bg_icon_slot = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL)
    bg_sub_lbl = _make_bottom_entry(
        bg_icon_slot,
        t("pers.bottom.bg_title"),
        lambda: win.navigate("desktop_background", record_history=True),
    )

    color_icon_slot = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL)
    color_gem_da = _make_bottom_tile_color_icon(color_icon_state)
    color_icon_slot.append(color_gem_da)
    color_sub_lbl = _make_bottom_entry(
        color_icon_slot,
        t("pers.bottom.color_title"),
        lambda: win.navigate("window_color", record_history=True),
    )

    def _on_sound_dialog_applied() -> None:
        if getattr(win, "current_page", "") == "personalization":
            try:
                _rebuild_theme_gallery()
            except Exception:
                pass

    snd_icon_slot = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL)
    snd_ic = _make_bottom_tile_sound_icon()
    snd_icon_slot.append(snd_ic)
    snd_sub_lbl = _make_bottom_entry(
        snd_icon_slot,
        t("pers.bottom.sound_title"),
        lambda: open_sound_properties_from_personalize(win, on_applied=_on_sound_dialog_applied),
    )

    bottom_refs["bg_icon_slot"] = bg_icon_slot
    bottom_refs["bg_sub"] = bg_sub_lbl
    bottom_refs["color_da"] = color_gem_da
    bottom_refs["color_sub"] = color_sub_lbl
    bottom_refs["snd_sub"] = snd_sub_lbl

    aero_card_buttons: dict[str, Gtk.Button] = {}
    apply_gen = [0]

    def _refresh_bottom_summaries(live: dict[str, Any] | None = None) -> None:
        if live is None:
            live = _collect_live_theme_fingerprint(win.gsettings)
        # 1. Desktop Background summary + mini monitor icon
        bg_sub_lbl.set_text(_describe_desktop_background_summary(live, t))
        _clear_box(bg_icon_slot)
        is_solid = live.get("picture_options") == "none"
        wp_p = None if is_solid else _uri_to_local_path(live.get("picture_uri", ""))
        bg_icon_slot.append(
            _make_bottom_tile_bg_icon(
                wp_p,
                solid_color=live.get("primary_color") if is_solid else None,
                tint_hex=live.get("tint", "#74B8FC"),
            )
        )

        # 2. Window Color summary + live gem icon
        tint_hex = live.get("tint", "#74B8FC")
        trans = bool(live.get("transparency", True))
        op = 0.34
        if win.gsettings is not None and _schema_has_key(win.gsettings, "glass-opacity"):
            try:
                op = float(win.gsettings.get_double("glass-opacity"))
            except Exception:
                pass
        color_icon_state["tint"] = tint_hex
        color_icon_state["transparency"] = trans
        color_icon_state["opacity"] = op
        color_gem_da.queue_draw()
        cname = _find_win7_swatch_name(tint_hex, t)
        if not trans:
            cname = t("pers.bottom.color_opaque_fmt", name=cname)
        color_sub_lbl.set_text(cname)

        # 3. Sounds summary
        snd_sub_lbl.set_text(get_active_sound_scheme_summary(t))

    def _on_save_theme_clicked(*_args: Any) -> None:
        def _do_save(entered_name: str) -> None:
            ok, _path, err = save_current_custom_theme(entered_name, win.gsettings)
            if ok:
                win._show_notice(t("pers.theme_saved", name=entered_name))
                _rebuild_theme_gallery()
            else:
                win._show_notice(t("pers.theme_save_failed", err=err))

        show_aero7_prompt_dialog(
            win,
            title=t("pers.save_title"),
            default_text=t("pers.save_default"),
            on_ok=_do_save,
            prompt_label=t("pers.save_prompt"),
            ok_label=t("pers.btn_ok"),
            cancel_label=t("pers.btn_cancel"),
            select_stem=False,
        )

    def _apply_builtin_theme(theme_def: dict[str, Any]) -> None:
        apply_gen[0] += 1
        cur_gen = apply_gen[0]
        _apply_aero_theme_settings(win, theme_def)
        apply_sound_scheme(str(theme_def.get("sound_scheme") or "Aero7-Sounds"))
        save_active_theme_state({"kind": "builtin", "id": theme_def["id"]})
        th_name = t(theme_def["name_key"])
        win._show_notice(t("pers.theme_applied", name=th_name))

        def _wp_worker() -> None:
            wps = resolve_theme_wallpapers(theme_def, ensure_fallback=True)
            is_slide = bool(theme_def.get("slideshow", False)) and len(wps) >= 2
            first_wp = wps[0] if wps else None
            interval_min = int(theme_def.get("interval_minutes", 30))

            def _commit_on_main() -> bool:
                if apply_gen[0] != cur_gen:
                    return False
                if first_wp is not None:
                    set_gnome_wallpaper(first_wp, "zoom")
                slide_cfg = load_slideshow_config()
                slide_cfg["enabled"] = is_slide
                slide_cfg["picture_options"] = "zoom"
                slide_cfg["interval_minutes"] = interval_min
                slide_cfg["interval_seconds"] = interval_min * 60
                slide_cfg["shuffle"] = False
                slide_cfg["theme_id"] = str(theme_def["id"])
                if wps:
                    slide_cfg["folders"] = [str(wps[0].parent)]
                    slide_cfg["selected_wallpapers"] = [str(p) for p in wps] if is_slide else []
                    slide_cfg["last_wallpaper"] = str(first_wp)
                    slide_cfg["current_index"] = 0
                save_slideshow_config(slide_cfg)
                sync_slideshow_systemd_async(slide_cfg)
                _rebuild_theme_gallery()
                return False

            GLib.idle_add(_commit_on_main)

        threading.Thread(target=_wp_worker, daemon=True).start()

    def _apply_custom_theme(data: dict[str, Any]) -> None:
        _apply_aero_theme_settings(win, data)
        if data.get("sound_scheme"):
            apply_sound_scheme(str(data["sound_scheme"]))
        pic_opt = str(data.get("picture_options") or "zoom")
        saved_slide = data.get("slideshow") if isinstance(data.get("slideshow"), dict) else None
        if pic_opt == "none":
            set_gnome_solid_background(str(data.get("primary_color") or "#3A6EA5"))
            scfg = load_slideshow_config()
            scfg["enabled"] = False
            scfg["theme_id"] = ""
            save_slideshow_config(scfg)
            sync_slideshow_systemd_async(scfg)
        else:
            wp_uri = str(data.get("wallpaper_uri") or "")
            if wp_uri:
                local_p = _uri_to_local_path(wp_uri)
                if local_p is not None and _safe_is_file(local_p):
                    set_gnome_wallpaper(local_p, pic_opt)
            scfg = load_slideshow_config()
            if saved_slide is not None:
                scfg["enabled"] = bool(saved_slide.get("enabled", False))
                if saved_slide.get("folders"):
                    scfg["folders"] = list(saved_slide["folders"])
                scfg["selected_wallpapers"] = list(saved_slide.get("selected_wallpapers") or [])
                scfg["interval_seconds"] = int(saved_slide.get("interval_seconds", 1800))
                scfg["interval_minutes"] = int(saved_slide.get("interval_minutes", 30))
                scfg["shuffle"] = bool(saved_slide.get("shuffle", False))
                scfg["picture_options"] = pic_opt
                scfg["theme_id"] = str(saved_slide.get("theme_id") or "")
            else:
                scfg["enabled"] = False
                scfg["theme_id"] = ""
            save_slideshow_config(scfg)
            sync_slideshow_systemd_async(scfg)

        save_active_theme_state({"kind": "custom", "id": data["id"]})
        win._show_notice(t("pers.theme_applied", name=data["name"]))
        _rebuild_theme_gallery()

    def _confirm_delete_custom(data: dict[str, Any]) -> None:
        def _confirmed() -> None:
            if delete_custom_theme(data["path"]):
                win._show_notice(t("pers.theme_deleted", name=data["name"]))
                _rebuild_theme_gallery()

        show_aero7_confirm_dialog(
            win,
            title=t("pers.theme_delete_title"),
            message=t("pers.theme_delete_msg", name=data["name"]),
            on_confirm=_confirmed,
            confirm_label=t("pers.btn_delete"),
            cancel_label=t("pers.btn_cancel"),
            icon_name="dialog-warning",
            default_cancel=True,
        )

    def _rebuild_theme_gallery() -> None:
        custom_list = load_custom_themes()
        active_kind, active_id, live = detect_active_theme(win.gsettings, custom_list)

        # ---- Group 1: My Themes (Unsaved Theme + Saved Custom Themes) ----
        _clear_box(my_themes_section)
        my_count = len(custom_list) + (1 if active_kind == "unsaved" else 0)

        my_hdr = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
        my_hdr.add_css_class("cp-pers-group-header")
        my_lbl = Gtk.Label(label=t("pers.grp.my_themes", n=my_count), xalign=0.0)
        my_lbl.add_css_class("cp-b2-group-title")
        my_hdr.append(my_lbl)
        my_rule = Gtk.Box()
        my_rule.add_css_class("cp-b2-group-rule")
        my_rule.set_hexpand(True)
        my_rule.set_valign(Gtk.Align.CENTER)
        my_hdr.append(my_rule)

        save_link = Gtk.Button(label=t("pers.link_save_theme"))
        save_link.add_css_class("cp-win7-link")
        save_link.set_cursor_from_name("pointer")
        save_link.connect("clicked", _on_save_theme_clicked)
        my_hdr.append(save_link)
        my_themes_section.append(my_hdr)

        if my_count > 0:
            my_flow = Gtk.FlowBox()
            my_flow.set_selection_mode(Gtk.SelectionMode.NONE)
            my_flow.set_homogeneous(True)
            my_flow.set_halign(Gtk.Align.START)
            my_flow.set_min_children_per_line(1)
            my_flow.set_max_children_per_line(7)
            my_flow.set_column_spacing(2)
            my_flow.set_row_spacing(6)
            my_themes_section.append(my_flow)

            # Live "Unsaved Theme" tile when current state diverges from saved/built-in themes
            if active_kind == "unsaved":
                u_btn = Gtk.Button()
                u_btn.add_css_class("cp-win7-theme-tile")
                u_btn.add_css_class("cp-b2-theme-tile")
                u_btn.add_css_class("selected")
                u_btn.set_hexpand(False)
                u_btn.set_cursor_from_name("pointer")
                u_col = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=3)
                u_col.set_halign(Gtk.Align.CENTER)

                live_is_solid = live.get("picture_options") == "none"
                live_slide = live.get("slideshow") or {}
                live_wps: list[Path] = []
                if not live_is_solid:
                    if live_slide.get("enabled") and live_slide.get("selected_wallpapers"):
                        live_wps = [
                            Path(p) for p in live_slide["selected_wallpapers"][:3] if _safe_is_file(Path(p))
                        ]
                    if not live_wps:
                        cur_wp = _uri_to_local_path(live.get("picture_uri", ""))
                        if cur_wp is not None and _safe_is_file(cur_wp):
                            live_wps = [cur_wp]

                u_op = 0.34
                if win.gsettings is not None and _schema_has_key(win.gsettings, "glass-opacity"):
                    try:
                        u_op = float(win.gsettings.get_double("glass-opacity"))
                    except Exception:
                        pass

                u_col.append(
                    _make_win7_theme_card_preview(
                        live.get("tint", "#74B8FC"),
                        u_op,
                        wallpaper_paths=live_wps,
                        stacked=bool(live_slide.get("enabled") and not live_is_solid),
                        transparent=bool(live.get("transparency", True)),
                        solid_color=live.get("primary_color") if live_is_solid else None,
                    )
                )
                ulbl = Gtk.Label(label=t("pers.unsaved_theme"))
                ulbl.add_css_class("cp-b2-theme-title")
                ulbl.set_ellipsize(Pango.EllipsizeMode.END)
                ulbl.set_max_width_chars(14)
                u_col.append(ulbl)
                u_btn.set_child(u_col)
                u_btn.connect("clicked", _on_save_theme_clicked)
                my_flow.append(u_btn)

            # Saved custom theme tiles (with right-click Apply/Delete menu + corner delete button)
            for cth in custom_list:
                card_ov = Gtk.Overlay()
                apply_btn = Gtk.Button()
                apply_btn.add_css_class("cp-win7-theme-tile")
                apply_btn.add_css_class("cp-b2-theme-tile")
                apply_btn.set_hexpand(False)
                if active_kind == "custom" and active_id == cth["id"]:
                    apply_btn.add_css_class("selected")
                apply_btn.set_cursor_from_name("pointer")

                col = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=3)
                col.set_halign(Gtk.Align.CENTER)
                c_solid = cth.get("primary_color") if cth.get("picture_options") == "none" else None
                c_slide = cth.get("slideshow") if isinstance(cth.get("slideshow"), dict) else {}
                c_wps: list[Path] = []
                if not c_solid:
                    if c_slide.get("enabled") and c_slide.get("selected_wallpapers"):
                        c_wps = [Path(p) for p in c_slide["selected_wallpapers"][:3] if _safe_is_file(Path(p))]
                    if not c_wps:
                        wp_local = _uri_to_local_path(cth.get("wallpaper_uri", ""))
                        if wp_local is not None and _safe_is_file(wp_local):
                            c_wps = [wp_local]

                col.append(
                    _make_win7_theme_card_preview(
                        cth["glass_tint_color"],
                        float(cth["glass_opacity"]),
                        wallpaper_paths=c_wps,
                        stacked=bool(c_slide.get("enabled") and not c_solid),
                        transparent=bool(cth.get("enable_glass_transparency", True)),
                        solid_color=c_solid,
                    )
                )
                nlbl = Gtk.Label(label=cth["name"])
                nlbl.add_css_class("cp-b2-theme-title")
                nlbl.set_ellipsize(Pango.EllipsizeMode.END)
                nlbl.set_max_width_chars(14)
                col.append(nlbl)
                apply_btn.set_child(col)
                apply_btn.connect("clicked", lambda _b, d=cth: _apply_custom_theme(d))

                # Right-click Win32 context menu (Apply / Delete)
                rclick = Gtk.GestureClick()
                rclick.set_button(3)

                def _on_rclick(
                    _g: Gtk.GestureClick,
                    _n: int,
                    x: float,
                    y: float,
                    anchor: Gtk.Button = apply_btn,
                    d: dict[str, Any] = cth,
                ) -> None:
                    pop = Win32MenuPopover(anchor, min_width=156)
                    pop.add_item(
                        t("pers.menu_apply"),
                        lambda: _apply_custom_theme(d),
                        bold=True,
                    )
                    pop.add_separator()
                    pop.add_item(
                        t("pers.menu_delete"),
                        lambda: _confirm_delete_custom(d),
                    )
                    def _cleanup_pop(p: Win32MenuPopover) -> None:
                        def _do_unparent() -> bool:
                            try:
                                if p.get_parent() is not None:
                                    p.unparent()
                            except Exception:
                                pass
                            return False

                        GLib.idle_add(_do_unparent)

                    pop.connect("closed", _cleanup_pop)
                    pop.popup_at(x, y)

                rclick.connect("pressed", _on_rclick)
                apply_btn.add_controller(rclick)
                card_ov.set_child(apply_btn)

                # Subtle corner delete button for quick deletion
                del_btn = Gtk.Button(label="×")
                del_btn.add_css_class("cp-theme-del-badge")
                del_btn.set_tooltip_text(t("pers.menu_delete"))
                del_btn.set_halign(Gtk.Align.END)
                del_btn.set_valign(Gtk.Align.START)
                del_btn.set_margin_top(2)
                del_btn.set_margin_end(2)
                del_btn.set_cursor_from_name("pointer")
                del_btn.connect("clicked", lambda _b, d=cth: _confirm_delete_custom(d))
                card_ov.add_overlay(del_btn)
                my_flow.append(card_ov)

        # ---- Group 2: Aero Themes (7) — Single Horizontal Row at Standard Width ----
        if not aero_card_buttons:
            _clear_box(aero_section)
            ae_hdr = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
            ae_hdr.add_css_class("cp-pers-group-header")
            ae_lbl = Gtk.Label(label=t("pers.grp.aero_themes", n=len(BUILTIN_AERO_THEMES)), xalign=0.0)
            ae_lbl.add_css_class("cp-b2-group-title")
            ae_hdr.append(ae_lbl)
            ae_rule = Gtk.Box()
            ae_rule.add_css_class("cp-b2-group-rule")
            ae_rule.set_hexpand(True)
            ae_rule.set_valign(Gtk.Align.CENTER)
            ae_hdr.append(ae_rule)
            aero_section.append(ae_hdr)

            theme_flow = Gtk.FlowBox()
            theme_flow.set_selection_mode(Gtk.SelectionMode.NONE)
            theme_flow.set_homogeneous(True)
            theme_flow.set_halign(Gtk.Align.START)
            theme_flow.set_min_children_per_line(1)
            theme_flow.set_max_children_per_line(7)
            theme_flow.set_column_spacing(2)
            theme_flow.set_row_spacing(6)
            aero_section.append(theme_flow)

            for th in BUILTIN_AERO_THEMES:
                btn = Gtk.Button()
                btn.add_css_class("cp-win7-theme-tile")
                btn.add_css_class("cp-b2-theme-tile")
                btn.set_hexpand(False)
                btn.set_cursor_from_name("pointer")
                btn.set_tooltip_text(f"{t(th['name_key'])} · {th['glass_tint_color']} · {t(th['sound_label_key'])}")

                col = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=3)
                col.set_halign(Gtk.Align.CENTER)
                wp_preview_list = resolve_theme_wallpapers(th, ensure_fallback=False)
                col.append(
                    _make_win7_theme_card_preview(
                        th["glass_tint_color"],
                        float(th["glass_opacity"]),
                        palette=th["palette"],
                        wallpaper_paths=wp_preview_list[:3],
                        stacked=bool(th.get("slideshow", False)),
                        transparent=True,
                    )
                )
                name_lbl = Gtk.Label(label=t(th["name_key"]))
                name_lbl.add_css_class("cp-b2-theme-title")
                name_lbl.set_ellipsize(Pango.EllipsizeMode.END)
                name_lbl.set_max_width_chars(14)
                col.append(name_lbl)
                btn.set_child(col)
                btn.connect("clicked", lambda _b, td=th: _apply_builtin_theme(td))
                theme_flow.append(btn)
                aero_card_buttons[th["id"]] = btn

        for tid, btn in aero_card_buttons.items():
            if active_kind == "builtin" and active_id == tid:
                btn.add_css_class("selected")
            else:
                btn.remove_css_class("selected")

        _refresh_bottom_summaries(live)

    win._pers_widgets["refresh_hub_live"] = _rebuild_theme_gallery
    _rebuild_theme_gallery()


# ---------------------------------------------------------------------------
# Sub-Page B2 (M9.2): Desktop Background (Grouped Multi-Select + Slideshow)
# ---------------------------------------------------------------------------

def rebuild_desktop_background_page(win: Any) -> None:
    """
    Build the 1:1 Windows 7 Desktop Background sub-page:
      - Breadcrumb: Control Panel > Appearance and Personalization > Personalization > Desktop Background
      - Full-width white pane (no left sidebar)
      - Picture Location dropdown (Windows Desktop Backgrounds / 7 Theme Groups / Pictures Library / Solid Colors / Browse...)
      - Select all / Clear all buttons
      - Grouped wallpaper thumbnail grid with single-click preview + checkbox multi-select (auto-activates slideshow at >= 2)
      - Picture position (Fill/Fit/Stretch/Tile/Center), Change picture every (10s..1d), Shuffle
      - Save changes / Cancel (lossless rollback to pre-entry GNOME background & slideshow snapshot)
    """
    _ensure_personalize_b2_css()
    container = win._page_containers["desktop_background"]
    _clear_box(container)
    t = win.i18n.t

    # Capture lossless pre-entry rollback snapshot
    bg_snapshot = snapshot_gnome_background()
    slide_snapshot = copy.deepcopy(load_slideshow_config())
    active_theme_snapshot = load_active_theme_state()

    pane = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8)
    pane.add_css_class("cp-b2-bg-pane")
    pane.set_hexpand(True)
    pane.set_vexpand(True)
    container.append(pane)

    title = Gtk.Label(label=t("bg.title"), xalign=0.0)
    title.add_css_class("cp-page-title")
    pane.append(title)

    sub = Gtk.Label(label=t("bg.subtitle"), xalign=0.0)
    sub.add_css_class("cp-page-subtitle")
    sub.set_wrap(True)
    pane.append(sub)

    # Initial live state
    init_is_solid = bg_snapshot.get("picture-options") == "none"
    init_solid_hex = (bg_snapshot.get("primary-color") or "#3A6EA5").strip().upper()
    init_pos = str(bg_snapshot.get("picture-options") or slide_snapshot.get("picture_options") or "zoom")
    valid_pos_ids = [p for p, _ in PICTURE_POSITIONS]
    if init_pos not in valid_pos_ids:
        init_pos = "zoom"

    init_selected: list[str] = []
    if not init_is_solid:
        if slide_snapshot.get("enabled") and slide_snapshot.get("selected_wallpapers"):
            init_selected = [
                str(Path(p)) for p in slide_snapshot["selected_wallpapers"] if _safe_is_file(Path(p))
            ]
        if not init_selected:
            cur_p = _uri_to_local_path(bg_snapshot.get("picture-uri", ""))
            if cur_p is not None and _safe_is_file(cur_p):
                init_selected = [str(cur_p)]

    state: dict[str, Any] = {
        "loc_id": "solid" if init_is_solid else "win_all",
        "selected_paths": list(dict.fromkeys(init_selected)),
        "solid_color": init_solid_hex if re.fullmatch(r"#[0-9A-F]{6}", init_solid_hex) else "#3A6EA5",
        "picture_options": init_pos,
        "interval_seconds": int(slide_snapshot.get("interval_seconds", 1800)),
        "shuffle": bool(slide_snapshot.get("shuffle", False)),
        "custom_folders": [],
        "visible_paths": [],
        "tile_checks": {},  # str(path) -> Gtk.CheckButton
        "tile_overlays": {},  # str(path) -> Gtk.Widget
        "syncing": False,
        "gen": 0,
        "pos_surf_gen": 0,
    }
    pos_preview_surf: list[cairo.ImageSurface | None] = [None]
    pos_solid_hex: list[str] = [state["solid_color"]]

    # Preserve any custom folder from slideshow.json not under default aero7 themes
    pics_dir = GLib.get_user_special_dir(GLib.UserDirectory.DIRECTORY_PICTURES) or str(Path.home() / "Pictures")
    for fld in slide_snapshot.get("folders", []):
        fp = Path(os.path.expanduser(fld))
        if not _safe_is_dir(fp):
            continue
        fstr = str(fp)
        low = fstr.replace("\\", "/").lower()
        if "/backgrounds/aero7-glass/" in low or low.endswith("/backgrounds") or fstr == pics_dir:
            continue
        if fstr not in state["custom_folders"]:
            state["custom_folders"].append(fstr)

    # Top toolbar (1:1 Win7): [Picture location:] [Compact DropDown] [Browse...]  <spacer>  [Select all] [Clear all]
    top_bar = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=6)
    top_bar.set_margin_top(2)
    pane.append(top_bar)

    loc_lbl = Gtk.Label(label=t("bg.loc_label"), xalign=0.0)
    loc_lbl.add_css_class("cp-b2-wc-label")
    loc_lbl.set_valign(Gtk.Align.CENTER)
    top_bar.append(loc_lbl)

    loc_holder = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=0)
    loc_holder.set_hexpand(False)
    loc_holder.set_size_request(264, -1)
    top_bar.append(loc_holder)

    btn_browse = Gtk.Button(label=t("bg.btn_browse"))
    btn_browse.add_css_class("aero7-win7-btn")
    btn_browse.add_css_class("cp-b2-compact-btn")
    top_bar.append(btn_browse)

    top_spacer = Gtk.Box()
    top_spacer.set_hexpand(True)
    top_bar.append(top_spacer)

    btn_select_all = Gtk.Button(label=t("bg.btn_select_all"))
    btn_select_all.add_css_class("aero7-win7-btn")
    btn_select_all.add_css_class("cp-b2-compact-btn")
    top_bar.append(btn_select_all)

    btn_clear_all = Gtk.Button(label=t("bg.btn_clear_all"))
    btn_clear_all.add_css_class("aero7-win7-btn")
    btn_clear_all.add_css_class("cp-b2-compact-btn")
    top_bar.append(btn_clear_all)

    # Middle Scrollable Thumbnail Gallery (Win7 crisp recessed white canvas)
    gal_scroll = Gtk.ScrolledWindow()
    gal_scroll.add_css_class("cp-win7-sunken-list")
    gal_scroll.add_css_class("cp-b2-bg-scroll")
    gal_scroll.set_policy(Gtk.PolicyType.NEVER, Gtk.PolicyType.AUTOMATIC)
    gal_scroll.set_hexpand(True)
    gal_scroll.set_vexpand(True)
    gal_scroll.set_min_content_height(240)
    pane.append(gal_scroll)

    gal_inner = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=10)
    gal_inner.add_css_class("cp-b2-bg-inner")
    gal_scroll.set_child(gal_inner)

    # Bottom Controls Row (1:1 Win7: 44px Picture Position combo with live preview | Interval + Shuffle)
    opts_row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=18)
    opts_row.set_margin_top(4)
    opts_row.set_halign(Gtk.Align.START)
    opts_row.set_valign(Gtk.Align.START)
    pane.append(opts_row)

    pos_label_map: dict[str, str] = {pid: t(k) for pid, k in PICTURE_POSITIONS}

    pos_col = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=4)
    pos_col.set_valign(Gtk.Align.START)
    pos_lbl = Gtk.Label(label=t("bg.pos_label"), xalign=0.0)
    pos_lbl.add_css_class("cp-b2-wc-label")
    pos_col.append(pos_lbl)

    pos_btn = Gtk.Button()
    pos_btn.add_css_class("cp-b2-pos-combo")
    pos_btn.set_cursor_from_name("pointer")
    pos_btn_inner = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
    pos_btn_inner.set_valign(Gtk.Align.CENTER)
    pos_preview_da = _make_bg_position_preview(
        lambda: state["picture_options"],
        pos_preview_surf,
        pos_solid_hex,
    )
    pos_btn_inner.append(pos_preview_da)
    pos_btn_lbl = Gtk.Label(
        label=pos_label_map.get(state["picture_options"], t("pers.pos.zoom")),
        xalign=0.0,
    )
    pos_btn_lbl.set_hexpand(True)
    pos_btn_lbl.set_valign(Gtk.Align.CENTER)
    pos_btn_inner.append(pos_btn_lbl)
    pos_arrow = Gtk.Label(label="▾")
    pos_arrow.add_css_class("cp-b2-pos-arrow")
    pos_arrow.set_valign(Gtk.Align.CENTER)
    pos_btn_inner.append(pos_arrow)
    pos_btn.set_child(pos_btn_inner)
    pos_col.append(pos_btn)
    opts_row.append(pos_col)

    int_col = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=4)
    int_col.set_valign(Gtk.Align.START)
    int_lbl = Gtk.Label(label=t("bg.interval_label"), xalign=0.0)
    int_lbl.add_css_class("cp-b2-wc-label")
    int_col.append(int_lbl)

    int_ctrl_row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=14)
    int_ctrl_row.set_valign(Gtk.Align.CENTER)
    dd_interval = Gtk.DropDown.new_from_strings([t(k) for _, k in SLIDESHOW_INTERVALS_SEC])
    dd_interval.add_css_class("cp-dropdown")
    dd_interval.add_css_class("cp-b2-compact-dd")
    dd_interval.set_size_request(168, -1)
    # Pick closest interval index
    best_int_idx = 8  # 30 minutes
    best_diff = 10**9
    for idx, (sec_val, _) in enumerate(SLIDESHOW_INTERVALS_SEC):
        d = abs(sec_val - state["interval_seconds"])
        if d < best_diff:
            best_diff = d
            best_int_idx = idx
    dd_interval.set_selected(best_int_idx)
    int_ctrl_row.append(dd_interval)

    chk_shuffle = Gtk.CheckButton(label=t("bg.shuffle"))
    chk_shuffle.set_valign(Gtk.Align.CENTER)
    chk_shuffle.set_active(state["shuffle"])
    int_ctrl_row.append(chk_shuffle)

    int_col.append(int_ctrl_row)
    opts_row.append(int_col)

    # Bottom Edge-to-Edge Win7 #F0F0F0 48px Action Strip (Save changes / Cancel)
    act_footer = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
    act_footer.add_css_class("cp-b2-action-footer")
    act_spacer = Gtk.Box()
    act_spacer.set_hexpand(True)
    act_footer.append(act_spacer)
    btn_save = Gtk.Button(label=t("bg.btn_save"))
    btn_save.add_css_class("aero7-win7-btn")
    btn_save.add_css_class("primary")
    btn_save.add_css_class("cp-b2-compact-btn")
    btn_cancel = Gtk.Button(label=t("bg.btn_cancel"))
    btn_cancel.add_css_class("aero7-win7-btn")
    btn_cancel.add_css_class("cp-b2-compact-btn")
    act_footer.append(btn_save)
    act_footer.append(btn_cancel)
    container.append(act_footer)

    def _refresh_pos_preview_image(explicit_path: Path | None = None) -> None:
        pos_solid_hex[0] = state["solid_color"]
        target: Path | None = explicit_path
        if target is None and state["selected_paths"]:
            cand = Path(state["selected_paths"][0])
            if _safe_is_file(cand):
                target = cand
        if target is None:
            cur_p = _uri_to_local_path(get_current_gnome_wallpaper_uri())
            if cur_p is not None and _safe_is_file(cur_p):
                target = cur_p
        if target is None:
            pos_preview_surf[0] = None
            pos_preview_da.queue_draw()
            return
        state["pos_surf_gen"] += 1
        my_gen = state["pos_surf_gen"]

        def _dec() -> None:
            pb = _load_cached_thumb_pixbuf(target, 88, 64)

            def _done() -> bool:
                if state["pos_surf_gen"] != my_gen:
                    return False
                pos_preview_surf[0] = _pixbuf_to_surface(pb) if pb is not None else None
                pos_preview_da.queue_draw()
                return False

            GLib.idle_add(_done)

        threading.Thread(target=_dec, daemon=True).start()

    def _select_picture_position(pos_val: str) -> None:
        state["picture_options"] = pos_val
        pos_btn_lbl.set_text(pos_label_map.get(pos_val, pos_val))
        pos_preview_da.queue_draw()
        bg_gs = _load_gsettings("org.gnome.desktop.background")
        if bg_gs is not None and _schema_has_key(bg_gs, "picture-options"):
            try:
                bg_gs.set_string("picture-options", pos_val)
            except Exception:
                pass

    def _on_pos_combo_clicked(_btn: Gtk.Button) -> None:
        if not pos_btn.get_sensitive():
            return
        pop = Win32MenuPopover(
            pos_btn,
            extra_class="cp-b2-pos-popover",
            min_width=184,
        )
        pop.set_position(Gtk.PositionType.TOP)
        pos_btn.add_css_class("open")

        for pid, lkey in PICTURE_POSITIONS:
            item_btn = Gtk.Button()
            item_btn.add_css_class("cp-b2-pos-item")
            item_btn.set_focus_on_click(False)
            item_btn.set_cursor_from_name("pointer")
            if pid == state["picture_options"]:
                item_btn.add_css_class("selected")
            irow = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
            irow.set_valign(Gtk.Align.CENTER)
            irow.append(
                _make_bg_position_preview(
                    lambda mode_id=pid: mode_id,
                    pos_preview_surf,
                    pos_solid_hex,
                )
            )
            ilbl = Gtk.Label(label=t(lkey), xalign=0.0)
            ilbl.set_hexpand(True)
            ilbl.set_valign(Gtk.Align.CENTER)
            irow.append(ilbl)
            item_btn.set_child(irow)

            def _pick(_b: Gtk.Button, chosen: str = pid, p: Win32MenuPopover = pop) -> None:
                p.popdown()
                _select_picture_position(chosen)

            item_btn.connect("clicked", _pick)
            pop.menu_box.append(item_btn)

        def _on_pop_closed(p: Win32MenuPopover) -> None:
            pos_btn.remove_css_class("open")

            def _unparent_idle() -> bool:
                try:
                    if p.get_parent() is not None:
                        p.unparent()
                except Exception:
                    pass
                return False

            GLib.idle_add(_unparent_idle)

        pop.connect("closed", _on_pop_closed)
        pop.popup()

    def _update_controls_state() -> None:
        is_solid = state["loc_id"] == "solid"
        sel_n = len(state["selected_paths"])
        multi = (not is_solid) and sel_n >= 2
        btn_select_all.set_sensitive(not is_solid and bool(state["visible_paths"]))
        btn_clear_all.set_sensitive(not is_solid and sel_n > 0)
        pos_btn.set_sensitive(not is_solid)
        dd_interval.set_sensitive(multi)
        chk_shuffle.set_sensitive(multi)

        # Sync tile selection halos (checkboxes stay hidden on unselected tiles via CSS)
        prev = state["syncing"]
        state["syncing"] = True
        try:
            sel_set = set(state["selected_paths"])
            for pstr, ov in state["tile_overlays"].items():
                if pstr in sel_set:
                    ov.add_css_class("selected")
                else:
                    ov.remove_css_class("selected")
        finally:
            state["syncing"] = prev

    def _build_location_items() -> list[tuple[str, str]]:
        items: list[tuple[str, str]] = [("win_all", t("bg.loc_win_bg"))]
        for th in BUILTIN_AERO_THEMES:
            items.append((f"theme:{th['id']}", t(th["name_key"])))
        items.append(("pictures", t("bg.loc_pictures")))
        items.append(("solid", t("bg.loc_solid")))
        for cf in state["custom_folders"]:
            items.append((f"folder:{cf}", Path(cf).name or cf))
        return items

    def _collect_groups_for_location(loc_id: str) -> list[tuple[str, list[Path]]]:
        groups: list[tuple[str, list[Path]]] = []
        if loc_id == "win_all":
            seen: set[str] = set()
            for th in BUILTIN_AERO_THEMES:
                wps = resolve_theme_wallpapers(th, ensure_fallback=True)
                uniq = [p for p in wps if str(p) not in seen]
                for p in uniq:
                    seen.add(str(p))
                if uniq:
                    groups.append((t(th["name_key"]), uniq))
            extra = discover_wallpapers([str(_default_backgrounds_dir())], limit=80)
            extra_uniq = [
                p
                for p in extra
                if str(p) not in seen
                and not p.name.lower().startswith("aero7-logon")
                and not (groups and p.name.lower().startswith("aero7-desktop"))
            ]
            if extra_uniq:
                groups.append((t("bg.group_other"), extra_uniq))
        elif loc_id.startswith("theme:"):
            tid = loc_id.split(":", 1)[1]
            for th in BUILTIN_AERO_THEMES:
                if th["id"] == tid:
                    wps = resolve_theme_wallpapers(th, ensure_fallback=True)
                    if wps:
                        groups.append((t(th["name_key"]), wps))
                    break
        elif loc_id == "pictures":
            wps = discover_wallpapers([pics_dir], limit=160)
            if wps:
                groups.append((t("bg.loc_pictures"), wps))
        elif loc_id.startswith("folder:"):
            fdir = loc_id.split(":", 1)[1]
            wps = discover_wallpapers([fdir], limit=160)
            if wps:
                groups.append((Path(fdir).name or fdir, wps))
        return groups

    def _render_gallery() -> None:
        state["gen"] += 1
        cur_gen = state["gen"]
        _clear_box(gal_inner)
        state["visible_paths"] = []
        state["tile_checks"] = {}
        state["tile_overlays"] = {}

        if state["loc_id"] == "solid":
            sflow = Gtk.FlowBox()
            sflow.set_selection_mode(Gtk.SelectionMode.NONE)
            sflow.set_homogeneous(True)
            sflow.set_halign(Gtk.Align.START)
            sflow.set_min_children_per_line(1)
            sflow.set_max_children_per_line(10)
            sflow.set_column_spacing(6)
            sflow.set_row_spacing(6)
            gal_inner.append(sflow)

            solid_btns: list[tuple[str, Gtk.Button]] = []

            def _pick_solid(hx: str) -> None:
                state["solid_color"] = hx.upper()
                pos_solid_hex[0] = state["solid_color"]
                pos_preview_da.queue_draw()
                set_gnome_solid_background(hx)
                for c_hx, b in solid_btns:
                    if c_hx.upper() == hx.upper():
                        b.add_css_class("selected")
                    else:
                        b.remove_css_class("selected")
                _update_controls_state()

            for hx, cname in SOLID_BG_COLORS:
                btn = Gtk.Button()
                btn.add_css_class("cp-solid-swatch-btn")
                btn.set_tooltip_text(f"{cname} ({hx})")
                btn.set_cursor_from_name("pointer")
                if hx.upper() == state["solid_color"].upper():
                    btn.add_css_class("selected")

                da = Gtk.DrawingArea()
                da.set_content_width(64)
                da.set_content_height(46)

                def _draw_solid(
                    _a: Gtk.DrawingArea,
                    cr: cairo.Context,
                    w: int,
                    h: int,
                    c_hex: str = hx,
                ) -> None:
                    r, g, b = _hex_to_rgb(c_hex)
                    cr.set_source_rgb(r, g, b)
                    cr.rectangle(1, 1, w - 2, h - 2)
                    cr.fill()
                    cr.set_source_rgba(0.15, 0.20, 0.26, 0.55)
                    cr.set_line_width(1.0)
                    cr.rectangle(0.5, 0.5, w - 1, h - 1)
                    cr.stroke()

                da.set_draw_func(_draw_solid)
                btn.set_child(da)
                btn.connect("clicked", lambda _b, c=hx: _pick_solid(c))
                sflow.append(btn)
                solid_btns.append((hx, btn))

            _update_controls_state()
            return

        # Image location: load groups asynchronously so fallback generation / scanning stays smooth
        loading_lbl = Gtk.Label(label=t("fnt.loading") if False else "...", xalign=0.0)
        loading_lbl.add_css_class("cp-page-subtitle")
        gal_inner.append(loading_lbl)
        loc_snap = state["loc_id"]

        def _worker() -> None:
            groups = _collect_groups_for_location(loc_snap)
            decoded_groups: list[tuple[str, list[tuple[Path, GdkPixbuf.Pixbuf | None]]]] = []
            for gname, paths in groups:
                items = [(p, _load_cached_thumb_pixbuf(p, 124, 76)) for p in paths]
                decoded_groups.append((gname, items))

            def _populate() -> bool:
                if state["gen"] != cur_gen:
                    return False
                _clear_box(gal_inner)
                if not decoded_groups:
                    empty = Gtk.Label(label=t("bg.empty_location"), xalign=0.0)
                    empty.add_css_class("cp-page-subtitle")
                    gal_inner.append(empty)
                    _update_controls_state()
                    return False

                sel_set = set(state["selected_paths"])
                all_visible_strs = {str(p) for _, gitems in decoded_groups for p, _ in gitems}
                if (
                    state["loc_id"] in ("win_all", "theme:windows7")
                    and not (sel_set & all_visible_strs)
                    and decoded_groups
                    and decoded_groups[0][1]
                ):
                    # Active wallpaper alias (e.g. root aero7-desktop.png vs themes/windows7/img0.jpg)
                    if any(
                        Path(ps).name.lower().startswith("aero7-desktop")
                        for ps in state["selected_paths"]
                    ) or not state["selected_paths"]:
                        first_win7_str = str(decoded_groups[0][1][0][0])
                        state["selected_paths"] = [first_win7_str]
                        sel_set = {first_win7_str}
                for gname, items in decoded_groups:
                    gpaths = [p for p, _ in items]
                    state["visible_paths"].extend(gpaths)

                    # Authentic Win7 collapsible group header: ◢/▷ + #003399 blue title + inline rule (no checkbox)
                    ghdr = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=6)
                    gbtn = Gtk.Button()
                    gbtn.add_css_class("cp-b2-bg-group-btn")
                    gbtn.set_focus_on_click(False)
                    gbtn.set_cursor_from_name("pointer")
                    gbtn_row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=4)
                    gbtn_row.set_valign(Gtk.Align.CENTER)
                    gtri = Gtk.Label(label="◢")
                    gtri.add_css_class("cp-b2-bg-tri")
                    gbtn_row.append(gtri)
                    glbl = Gtk.Label(label=f"{gname} ({len(gpaths)})", xalign=0.0)
                    glbl.add_css_class("cp-b2-group-title")
                    gbtn_row.append(glbl)
                    gbtn.set_child(gbtn_row)
                    ghdr.append(gbtn)

                    grule = Gtk.Box()
                    grule.add_css_class("cp-b2-group-rule")
                    grule.set_hexpand(True)
                    grule.set_valign(Gtk.Align.CENTER)
                    ghdr.append(grule)
                    gal_inner.append(ghdr)

                    gflow = Gtk.FlowBox()
                    gflow.set_selection_mode(Gtk.SelectionMode.NONE)
                    gflow.set_homogeneous(True)
                    gflow.set_halign(Gtk.Align.START)
                    gflow.set_min_children_per_line(1)
                    gflow.set_max_children_per_line(7)
                    gflow.set_column_spacing(8)
                    gflow.set_row_spacing(8)
                    gal_inner.append(gflow)

                    def _toggle_group(
                        _b: Gtk.Button,
                        flow_w: Gtk.FlowBox = gflow,
                        tri_w: Gtk.Label = gtri,
                    ) -> None:
                        now_open = not flow_w.get_visible()
                        flow_w.set_visible(now_open)
                        tri_w.set_text("◢" if now_open else "▷")

                    gbtn.connect("clicked", _toggle_group)

                    for wp, pb in items:
                        pstr = str(wp)
                        ov = Gtk.Overlay()
                        ov.add_css_class("cp-b2-bg-tile-wrap")
                        ov.set_hexpand(False)
                        if pstr in sel_set:
                            ov.add_css_class("selected")

                        tbtn = Gtk.Button()
                        tbtn.add_css_class("cp-b2-bg-tile-btn")
                        tbtn.set_tooltip_text(wp.name)
                        tbtn.set_cursor_from_name("pointer")
                        if pb is not None:
                            pic = Gtk.Picture.new_for_paintable(Gdk.Texture.new_for_pixbuf(pb))
                            pic.set_size_request(124, 76)
                            pic.set_can_shrink(True)
                            tbtn.set_child(pic)
                        else:
                            tbtn.set_child(make_color_icon("image-x-generic", 48, "cp-cat-icon"))

                        def _on_tile_single_click(_b: Gtk.Button, target_p: Path = wp) -> None:
                            ps = str(target_p)
                            state["syncing"] = True
                            try:
                                state["selected_paths"] = [ps]
                                for k_ps, cb in state["tile_checks"].items():
                                    cb.set_active(k_ps == ps)
                            finally:
                                state["syncing"] = False
                            set_gnome_wallpaper(target_p, state["picture_options"])
                            _refresh_pos_preview_image(target_p)
                            _update_controls_state()

                        tbtn.connect("clicked", _on_tile_single_click)
                        ov.set_child(tbtn)

                        tchk = Gtk.CheckButton()
                        tchk.add_css_class("cp-b2-bg-tile-check")
                        tchk.set_halign(Gtk.Align.START)
                        tchk.set_valign(Gtk.Align.START)
                        tchk.set_margin_top(2)
                        tchk.set_margin_start(2)
                        tchk.set_active(pstr in sel_set)

                        def _on_tile_check_toggled(cb: Gtk.CheckButton, target_p: Path = wp) -> None:
                            if state["syncing"]:
                                return
                            ps = str(target_p)
                            if cb.get_active():
                                if ps not in state["selected_paths"]:
                                    state["selected_paths"].append(ps)
                                set_gnome_wallpaper(target_p, state["picture_options"])
                                _refresh_pos_preview_image(target_p)
                            else:
                                if ps in state["selected_paths"]:
                                    state["selected_paths"].remove(ps)
                                if state["selected_paths"]:
                                    first_left = Path(state["selected_paths"][0])
                                    if _safe_is_file(first_left):
                                        set_gnome_wallpaper(first_left, state["picture_options"])
                                        _refresh_pos_preview_image(first_left)
                            _update_controls_state()

                        tchk.connect("toggled", _on_tile_check_toggled)
                        ov.add_overlay(tchk)

                        state["tile_checks"][pstr] = tchk
                        state["tile_overlays"][pstr] = ov
                        gflow.append(ov)

                _update_controls_state()
                return False

            GLib.idle_add(_populate)

        threading.Thread(target=_worker, daemon=True).start()

    def _rebuild_location_dropdown() -> None:
        _clear_box(loc_holder)
        items = _build_location_items()
        dd = Gtk.DropDown.new_from_strings([lbl for _, lbl in items])
        dd.add_css_class("cp-dropdown")
        dd.add_css_class("cp-b2-compact-dd")
        dd.set_hexpand(True)
        cur_idx = 0
        for idx, (lid, _) in enumerate(items):
            if lid == state["loc_id"]:
                cur_idx = idx
                break
        dd.set_selected(cur_idx)

        def _on_loc_sel(dropdown: Gtk.DropDown, _pspec: Any, loc_list: list[tuple[str, str]] = items) -> None:
            idx = dropdown.get_selected()
            if 0 <= idx < len(loc_list):
                new_id = loc_list[idx][0]
                if new_id != state["loc_id"]:
                    state["loc_id"] = new_id
                    if new_id == "solid":
                        set_gnome_solid_background(state["solid_color"])
                    _render_gallery()

        dd.connect("notify::selected", _on_loc_sel)
        loc_holder.append(dd)

    def _on_browse_folder(_btn: Gtk.Button) -> None:
        fd = Gtk.FileDialog()
        fd.set_title(t("pers.slide_folder_dlg"))
        fd.set_modal(True)
        try:
            if pics_dir and _safe_is_dir(Path(pics_dir)):
                fd.set_initial_folder(Gio.File.new_for_path(pics_dir))
        except Exception:
            pass

        def _done(dialog: Gtk.FileDialog, res: Gio.AsyncResult) -> None:
            try:
                gf = dialog.select_folder_finish(res)
            except (GLib.Error, Exception):
                return
            if gf is None or not gf.get_path():
                return
            chosen_dir = str(Path(gf.get_path()))
            if chosen_dir not in state["custom_folders"]:
                state["custom_folders"].append(chosen_dir)
            state["loc_id"] = f"folder:{chosen_dir}"
            _rebuild_location_dropdown()
            _render_gallery()

        fd.select_folder(win, None, _done)

    def _on_select_all(_btn: Gtk.Button) -> None:
        if state["loc_id"] == "solid" or not state["visible_paths"]:
            return
        state["syncing"] = True
        try:
            state["selected_paths"] = list(dict.fromkeys(str(p) for p in state["visible_paths"]))
            for cb in state["tile_checks"].values():
                cb.set_active(True)
        finally:
            state["syncing"] = False
        set_gnome_wallpaper(state["visible_paths"][0], state["picture_options"])
        _refresh_pos_preview_image(state["visible_paths"][0])
        _update_controls_state()

    def _on_clear_all(_btn: Gtk.Button) -> None:
        if state["loc_id"] == "solid":
            return
        state["syncing"] = True
        try:
            state["selected_paths"] = []
            for cb in state["tile_checks"].values():
                cb.set_active(False)
        finally:
            state["syncing"] = False
        _update_controls_state()

    def _on_int_changed(dd: Gtk.DropDown, _pspec: Any) -> None:
        idx = dd.get_selected()
        if 0 <= idx < len(SLIDESHOW_INTERVALS_SEC):
            state["interval_seconds"] = SLIDESHOW_INTERVALS_SEC[idx][0]

    def _on_shuf_toggled(cb: Gtk.CheckButton) -> None:
        state["shuffle"] = bool(cb.get_active())

    def _on_save_clicked(_btn: Gtk.Button) -> None:
        new_cfg = load_slideshow_config()
        if state["loc_id"] == "solid":
            set_gnome_solid_background(state["solid_color"])
            new_cfg["enabled"] = False
            new_cfg["selected_wallpapers"] = []
            new_cfg["theme_id"] = ""
        else:
            sel = [p for p in state["selected_paths"] if _safe_is_file(Path(p))]
            is_slide = len(sel) >= 2
            if sel:
                set_gnome_wallpaper(Path(sel[0]), state["picture_options"])
                new_cfg["last_wallpaper"] = sel[0]
                folders = list(dict.fromkeys(str(Path(p).parent) for p in sel))
                new_cfg["folders"] = folders
            new_cfg["enabled"] = is_slide
            new_cfg["selected_wallpapers"] = sel if is_slide else []
            new_cfg["picture_options"] = state["picture_options"]
            new_cfg["interval_seconds"] = int(state["interval_seconds"])
            new_cfg["interval_minutes"] = max(1, (int(state["interval_seconds"]) + 59) // 60)
            new_cfg["shuffle"] = bool(state["shuffle"])
            new_cfg["current_index"] = 0
            # Keep theme_id only if exact theme selection matches
            matched_tid = ""
            if state["loc_id"].startswith("theme:"):
                matched_tid = state["loc_id"].split(":", 1)[1]
            new_cfg["theme_id"] = matched_tid

        save_slideshow_config(new_cfg)
        sync_slideshow_systemd_async(new_cfg)
        win._show_notice(t("bg.saved_notice"))
        win.navigate("personalization", record_history=True)

    def _on_cancel_clicked(_btn: Gtk.Button) -> None:
        restore_gnome_background(bg_snapshot)
        save_slideshow_config(slide_snapshot)
        sync_slideshow_systemd_async(slide_snapshot)
        if active_theme_snapshot:
            save_active_theme_state(active_theme_snapshot)
        win._show_notice(t("bg.reverted_notice"))
        win.navigate("personalization", record_history=True)

    btn_browse.connect("clicked", _on_browse_folder)
    btn_select_all.connect("clicked", _on_select_all)
    btn_clear_all.connect("clicked", _on_clear_all)
    pos_btn.connect("clicked", _on_pos_combo_clicked)
    dd_interval.connect("notify::selected", _on_int_changed)
    chk_shuffle.connect("toggled", _on_shuf_toggled)
    btn_save.connect("clicked", _on_save_clicked)
    btn_cancel.connect("clicked", _on_cancel_clicked)

    _rebuild_location_dropdown()
    _refresh_pos_preview_image()
    _render_gallery()


# ---------------------------------------------------------------------------
# Sub-Page B3 (M9.3): Window Color and Appearance (16 Swatches + HSV Mixer)
# ---------------------------------------------------------------------------

def rebuild_window_color_page(win: Any) -> None:
    """
    Build the 1:1 Windows 7 Window Color and Appearance sub-page:
      - Breadcrumb: Control Panel > Appearance and Personalization > Personalization > Window Color and Appearance
      - 16 Standard Win7 Aero Glass Color Swatches (8 x 2 matrix with glass sheen + blue selection box)
      - Enable transparency checkbox (enable-glass-transparency with graceful opacity fallback)
      - Color intensity slider (live shell & window glass opacity)
      - Collapsible Show/Hide color mixer (Hue / Saturation / Brightness real-time sliders synced bidirectionally)
      - Save changes / Cancel (lossless rollback to full pre-entry GSettings snapshot)
    """
    _ensure_personalize_b2_css()
    container = win._page_containers["window_color"]
    _clear_box(container)
    t = win.i18n.t
    gs = win.gsettings
    has_gs = gs is not None

    # Capture complete pre-entry GSettings snapshot for lossless Cancel rollback
    gs_snapshot: dict[str, Any] = {}
    if gs is not None:
        for key, kind in (
            ("glass-tint-color", "s"),
            ("glass-opacity", "d"),
            ("window-glass-opacity", "d"),
            ("blur-radius", "i"),
            ("window-blur-radius", "i"),
            ("streak-intensity", "d"),
            ("enable-glass-transparency", "b"),
        ):
            if _schema_has_key(gs, key):
                try:
                    if kind == "s":
                        gs_snapshot[key] = ("s", gs.get_string(key))
                    elif kind == "d":
                        gs_snapshot[key] = ("d", gs.get_double(key))
                    elif kind == "i":
                        gs_snapshot[key] = ("i", gs.get_int(key))
                    elif kind == "b":
                        gs_snapshot[key] = ("b", gs.get_boolean(key))
                except Exception:
                    pass

    sw = Gtk.ScrolledWindow()
    sw.set_policy(Gtk.PolicyType.NEVER, Gtk.PolicyType.AUTOMATIC)
    sw.set_hexpand(True)
    sw.set_vexpand(True)
    container.append(sw)

    pane = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=0)
    pane.add_css_class("cp-b2-wc-pane")
    pane.set_hexpand(True)
    pane.set_vexpand(True)
    sw.set_child(pane)

    col = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=10)
    col.add_css_class("cp-b2-wc-column")
    col.set_halign(Gtk.Align.START)
    col.set_margin_start(14)
    pane.append(col)

    title = Gtk.Label(label=t("wc.title"), xalign=0.0)
    title.add_css_class("cp-page-title")
    col.append(title)

    if not has_gs:
        warn = Gtk.Label(label=t("notice.gsettings_missing"), xalign=0.0)
        warn.add_css_class("cp-notice-bar")
        warn.set_wrap(True)
        col.append(warn)

    # Read initial values (crisp Win7 frosted defaults: blur=10, window_blur=6)
    init_hex = "#74B8FC"
    init_gop = 0.34
    init_blur = (10, 6)
    if gs is not None:
        try:
            if _schema_has_key(gs, "glass-tint-color"):
                init_hex = (gs.get_string("glass-tint-color") or init_hex).strip().upper()
            if _schema_has_key(gs, "glass-opacity"):
                init_gop = float(gs.get_double("glass-opacity"))
            init_blur = (
                int(gs.get_int("blur-radius")) if _schema_has_key(gs, "blur-radius") else 10,
                int(gs.get_int("window-blur-radius")) if _schema_has_key(gs, "window-blur-radius") else 6,
            )
        except Exception:
            pass
    init_trans = _read_transparency_enabled(gs)
    init_intensity = _clamp_float((init_gop - 0.12) / (0.85 - 0.12), 0.0, 1.0, 0.30)
    ih, isat, iv = _hex_to_hsv(init_hex)

    wc_state: dict[str, Any] = {
        "hex": init_hex,
        "h": ih,
        "s": isat,
        "v": iv,
        "transparency": init_trans,
        "intensity": init_intensity,
        "saved_blur": (max(6, init_blur[0]), max(4, init_blur[1])),
        "syncing": False,
    }

    def _format_current_color_label(hex_val: str) -> str:
        norm = (hex_val or "#74B8FC").strip().upper()
        for sw_key, sw_hex in WIN7_GLASS_SWATCHES:
            if sw_hex.upper() == norm:
                return t("wc.current_fmt", name=t(f"wswatch.{sw_key}"), hex=norm)
        custom_str = t("pers.bottom.color_custom", hex=norm)
        clean_custom = custom_str.replace(f" ({norm})", "").replace(f"({norm})", "").strip()
        return t("wc.current_fmt", name=clean_custom, hex=norm)

    # 1. 16 Standard Win7 Aero Glass Color Swatches (8 x 2 Grid directly under title, 1:1 Win7)
    swatch_grid = Gtk.Grid()
    swatch_grid.add_css_class("cp-wc-swatch-grid")
    swatch_grid.set_row_spacing(6)
    swatch_grid.set_column_spacing(6)
    swatch_grid.set_halign(Gtk.Align.START)
    swatch_grid.set_margin_top(2)
    col.append(swatch_grid)

    swatch_btns: list[tuple[str, Gtk.Button]] = []

    # 2. Clean Current Color Readout directly below the 16 swatches (1:1 Win7)
    cur_lbl = Gtk.Label(
        label=_format_current_color_label(init_hex),
        xalign=0.0,
    )
    cur_lbl.add_css_class("cp-b2-wc-label")
    cur_lbl.set_margin_top(2)
    col.append(cur_lbl)

    def _update_ui_for_color(hex_val: str, update_sliders: bool) -> None:
        norm = hex_val.strip().upper()
        wc_state["hex"] = norm
        cur_lbl.set_text(_format_current_color_label(norm))
        matched_hex = _find_matching_win7_swatch_hex(norm)
        for sw_hex, btn in swatch_btns:
            if sw_hex.upper() == matched_hex:
                btn.add_css_class("selected")
            else:
                btn.remove_css_class("selected")
        if update_sliders:
            nh, ns, nv = _hex_to_hsv(norm)
            if ns < 0.5:
                nh = wc_state["h"]
            wc_state["h"], wc_state["s"], wc_state["v"] = nh, ns, nv
            prev = wc_state["syncing"]
            wc_state["syncing"] = True
            try:
                sc_h.set_value(nh)
                sc_s.set_value(ns)
                sc_v.set_value(nv)
                lbl_h.set_text(f"{int(round(nh))}°")
                lbl_s.set_text(f"{int(round(ns))}%")
                lbl_v.set_text(f"{int(round(nv))}%")
            finally:
                wc_state["syncing"] = prev
        bar_s.queue_draw()
        bar_v.queue_draw()

    def _write_tint_live(hex_val: str) -> None:
        if gs is None or not _schema_has_key(gs, "glass-tint-color"):
            return
        prev = win._syncing
        win._syncing = True
        try:
            gs.set_string("glass-tint-color", hex_val.upper())
        except Exception:
            pass
        finally:
            win._syncing = prev

    def _on_swatch_clicked(_btn: Gtk.Button, sw_hex: str) -> None:
        _update_ui_for_color(sw_hex, update_sliders=True)
        _write_tint_live(sw_hex)

    init_matched_hex = _find_matching_win7_swatch_hex(init_hex)
    for idx, (sw_key, sw_hex) in enumerate(WIN7_GLASS_SWATCHES):
        btn = Gtk.Button()
        btn.add_css_class("cp-b2-swatch-btn")
        btn.set_tooltip_text(f"{t(f'wswatch.{sw_key}')} ({sw_hex})")
        btn.set_cursor_from_name("pointer")
        btn.set_sensitive(has_gs)
        if sw_hex.upper() == init_matched_hex:
            btn.add_css_class("selected")
        btn.set_child(_make_win7_swatch_gem(sw_hex, width=52, height=52))
        btn.connect("clicked", _on_swatch_clicked, sw_hex)
        swatch_grid.attach(btn, idx % 8, idx // 8, 1, 1)
        swatch_btns.append((sw_hex, btn))

    # 3. Enable Transparency checkbox + Win7 performance info tip row
    chk_trans = Gtk.CheckButton(label=t("wc.enable_transparency"))
    chk_trans.set_active(init_trans)
    chk_trans.set_sensitive(has_gs)
    chk_trans.set_margin_top(2)
    col.append(chk_trans)

    tip_row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=6)
    tip_row.set_margin_top(0)
    tip_row.set_margin_bottom(2)
    tip_row.append(_make_win7_info_badge(16))
    tip_lbl = Gtk.Label(label=t("wc.transparency_tip"), xalign=0.0)
    tip_lbl.add_css_class("cp-b2-wc-tip")
    tip_lbl.set_wrap(True)
    tip_lbl.set_valign(Gtk.Align.CENTER)
    tip_row.append(tip_lbl)
    col.append(tip_row)

    # 4. Color Intensity Slider (Win7 thin grey recessed trough, ZERO blue fill, shield thumb)
    int_row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=10)
    int_row.set_margin_top(4)
    int_lbl = Gtk.Label(label=t("wc.intensity"), xalign=0.0)
    int_lbl.add_css_class("cp-b2-wc-label")
    int_lbl.set_size_request(112, -1)
    int_lbl.set_valign(Gtk.Align.CENTER)
    int_row.append(int_lbl)

    sc_intensity = Gtk.Scale.new_with_range(Gtk.Orientation.HORIZONTAL, 0.0, 1.0, 0.01)
    sc_intensity.add_css_class("aero7-win7-scale")
    sc_intensity.add_css_class("cp-b2-win7-scale")
    sc_intensity.set_draw_value(False)
    sc_intensity.set_hexpand(False)
    sc_intensity.set_size_request(308, -1)
    sc_intensity.set_sensitive(has_gs)
    sc_intensity.set_value(init_intensity)
    int_row.append(sc_intensity)

    lbl_intensity = Gtk.Label(label=f"{int(round(init_intensity * 100))}%", xalign=1.0)
    lbl_intensity.add_css_class("cp-b2-wc-val")
    lbl_intensity.set_valign(Gtk.Align.CENTER)
    int_row.append(lbl_intensity)
    col.append(int_row)

    # 5. Collapsible Win7 Color Mixer (18px 3D Circular ⌄/⌃ Disclosure Orb + 3 HSV Spectrum Bars)
    mixer_expanded: list[bool] = [False]
    mixer_hovered: list[bool] = [False]
    mixer_btn = Gtk.Button()
    mixer_btn.add_css_class("cp-b2-mixer-toggle")
    mixer_btn.set_halign(Gtk.Align.START)
    mixer_btn.set_margin_top(4)
    mixer_btn.set_cursor_from_name("pointer")
    mixer_btn_row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=7)
    mixer_orb = _make_win7_disclosure_orb(mixer_expanded, mixer_hovered)
    mixer_text_lbl = Gtk.Label(label=t("wc.show_mixer"), xalign=0.0)
    mixer_text_lbl.set_valign(Gtk.Align.CENTER)
    mixer_btn_row.append(mixer_orb)
    mixer_btn_row.append(mixer_text_lbl)
    mixer_btn.set_child(mixer_btn_row)

    mixer_mot = Gtk.EventControllerMotion()

    def _on_mixer_enter(*_args: Any) -> None:
        mixer_hovered[0] = True
        mixer_orb.queue_draw()

    def _on_mixer_leave(*_args: Any) -> None:
        mixer_hovered[0] = False
        mixer_orb.queue_draw()

    mixer_mot.connect("enter", _on_mixer_enter)
    mixer_mot.connect("leave", _on_mixer_leave)
    mixer_btn.add_controller(mixer_mot)
    col.append(mixer_btn)

    mixer_rev = Gtk.Revealer()
    mixer_rev.set_transition_type(Gtk.RevealerTransitionType.SLIDE_DOWN)
    mixer_rev.set_transition_duration(130)
    mixer_rev.set_reveal_child(False)
    col.append(mixer_rev)

    mixer_pane = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8)
    mixer_pane.add_css_class("cp-b2-mixer-pane")
    mixer_rev.set_child(mixer_pane)

    def _make_hsv_row(
        label_text: str,
        mode: str,
        lo: float,
        hi: float,
        init_val: float,
        suffix: str,
    ) -> tuple[Gtk.Scale, Gtk.Label, Gtk.DrawingArea]:
        row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=10)
        kl = Gtk.Label(label=label_text, xalign=0.0)
        kl.add_css_class("cp-b2-wc-label")
        kl.set_size_request(112, -1)
        kl.set_valign(Gtk.Align.CENTER)
        row.append(kl)

        track_col = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=2)
        track_col.set_hexpand(False)
        track_col.set_size_request(308, -1)
        bar = _make_hsv_gradient_bar(mode, wc_state)
        bar.set_content_height(10)
        track_col.append(bar)
        sc = Gtk.Scale.new_with_range(Gtk.Orientation.HORIZONTAL, lo, hi, 1.0)
        sc.add_css_class("aero7-win7-scale")
        sc.add_css_class("cp-b2-win7-scale")
        sc.set_draw_value(False)
        sc.set_digits(0)
        sc.set_hexpand(True)
        sc.set_sensitive(has_gs)
        sc.set_value(init_val)
        track_col.append(sc)
        row.append(track_col)

        vl = Gtk.Label(label=f"{int(round(init_val))}{suffix}", xalign=1.0)
        vl.add_css_class("cp-b2-wc-val")
        vl.set_valign(Gtk.Align.CENTER)
        row.append(vl)
        mixer_pane.append(row)
        return sc, vl, bar

    sc_h, lbl_h, bar_h = _make_hsv_row(t("wc.hue"), "h", 0.0, 360.0, ih, "°")
    sc_s, lbl_s, bar_s = _make_hsv_row(t("wc.saturation"), "s", 0.0, 100.0, isat, "%")
    sc_v, lbl_v, bar_v = _make_hsv_row(t("wc.brightness"), "v", 0.0, 100.0, iv, "%")
    _ = bar_h

    def _on_toggle_mixer(_btn: Gtk.Button) -> None:
        shown = not mixer_rev.get_reveal_child()
        mixer_expanded[0] = shown
        mixer_rev.set_reveal_child(shown)
        mixer_orb.queue_draw()
        mixer_text_lbl.set_text(t("wc.hide_mixer") if shown else t("wc.show_mixer"))

    mixer_btn.connect("clicked", _on_toggle_mixer)

    def _on_hsv_changed(_sc: Gtk.Scale) -> None:
        if wc_state["syncing"]:
            return
        nh = sc_h.get_value()
        ns = sc_s.get_value()
        nv = sc_v.get_value()
        wc_state["h"], wc_state["s"], wc_state["v"] = nh, ns, nv
        lbl_h.set_text(f"{int(round(nh))}°")
        lbl_s.set_text(f"{int(round(ns))}%")
        lbl_v.set_text(f"{int(round(nv))}%")
        new_hex = _hsv_to_hex(nh, ns, nv)
        _update_ui_for_color(new_hex, update_sliders=False)
        _write_tint_live(new_hex)

    sc_h.connect("value-changed", _on_hsv_changed)
    sc_s.connect("value-changed", _on_hsv_changed)
    sc_v.connect("value-changed", _on_hsv_changed)

    def _on_transparency_toggled(cb: Gtk.CheckButton) -> None:
        if wc_state["syncing"] or gs is None:
            return
        enabled = bool(cb.get_active())
        wc_state["transparency"] = enabled
        prev = win._syncing
        win._syncing = True
        try:
            _write_transparency_enabled(
                gs,
                enabled,
                fallback_intensity=wc_state["intensity"],
                fallback_blur=wc_state["saved_blur"],
            )
        finally:
            win._syncing = prev

    def _on_intensity_changed(sc: Gtk.Scale) -> None:
        val = _clamp_float(sc.get_value(), 0.0, 1.0, 0.30)
        lbl_intensity.set_text(f"{int(round(val * 100))}%")
        if wc_state["syncing"] or gs is None:
            return
        wc_state["intensity"] = val
        g_op = round(0.12 + val * (0.85 - 0.12), 2)
        w_op = round(0.10 + val * (0.75 - 0.10), 2)
        # On legacy schema without enable-glass-transparency, keep opaque mode undisturbed until re-enabled
        if not wc_state["transparency"] and not _schema_has_key(gs, "enable-glass-transparency"):
            return
        prev = win._syncing
        win._syncing = True
        try:
            if _schema_has_key(gs, "glass-opacity"):
                gs.set_double("glass-opacity", _clamp_float(g_op, 0.12, 0.85, 0.34))
            if _schema_has_key(gs, "window-glass-opacity"):
                gs.set_double("window-glass-opacity", _clamp_float(w_op, 0.10, 0.75, 0.26))
        except Exception:
            pass
        finally:
            win._syncing = prev

    chk_trans.connect("toggled", _on_transparency_toggled)
    sc_intensity.connect("value-changed", _on_intensity_changed)

    def _sync_from_external_gs() -> None:
        if gs is None or wc_state["syncing"]:
            return
        wc_state["syncing"] = True
        try:
            cur_hex = (
                gs.get_string("glass-tint-color") if _schema_has_key(gs, "glass-tint-color") else "#74B8FC"
            ) or "#74B8FC"
            cur_gop = gs.get_double("glass-opacity") if _schema_has_key(gs, "glass-opacity") else 0.34
            cur_tr = _read_transparency_enabled(gs)
            cur_int = _clamp_float((cur_gop - 0.12) / (0.85 - 0.12), 0.0, 1.0, 0.30)
            wc_state["transparency"] = cur_tr
            wc_state["intensity"] = cur_int
            chk_trans.set_active(cur_tr)
            sc_intensity.set_value(cur_int)
            lbl_intensity.set_text(f"{int(round(cur_int * 100))}%")
            _update_ui_for_color(cur_hex, update_sliders=True)
        except Exception:
            pass
        finally:
            wc_state["syncing"] = False

    win._wc_sync_fn = _sync_from_external_gs

    # Bottom Edge-to-Edge Win7 #F0F0F0 Action Strip (Save changes / Cancel)
    act_footer = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
    act_footer.add_css_class("cp-b2-action-footer")
    act_spacer = Gtk.Box()
    act_spacer.set_hexpand(True)
    act_footer.append(act_spacer)

    def _on_save_wc(_btn: Gtk.Button) -> None:
        win._wc_sync_fn = None
        win._show_notice(t("wc.saved_notice"))
        win.navigate("personalization", record_history=True)

    def _on_cancel_wc(_btn: Gtk.Button) -> None:
        win._wc_sync_fn = None
        if gs is not None and gs_snapshot:
            prev = win._syncing
            win._syncing = True
            try:
                for k, (kind, val) in gs_snapshot.items():
                    if not _schema_has_key(gs, k):
                        continue
                    try:
                        if kind == "s":
                            gs.set_string(k, str(val))
                        elif kind == "d":
                            gs.set_double(k, float(val))
                        elif kind == "i":
                            gs.set_int(k, int(val))
                        elif kind == "b":
                            gs.set_boolean(k, bool(val))
                    except Exception:
                        pass
            finally:
                win._syncing = prev
        win._show_notice(t("wc.reverted_notice"))
        win.navigate("personalization", record_history=True)

    btn_save = Gtk.Button(label=t("wc.btn_save"))
    btn_save.add_css_class("aero7-win7-btn")
    btn_save.add_css_class("primary")
    btn_save.add_css_class("cp-b2-compact-btn")
    btn_save.connect("clicked", _on_save_wc)
    act_footer.append(btn_save)

    btn_cancel = Gtk.Button(label=t("wc.btn_cancel"))
    btn_cancel.add_css_class("aero7-win7-btn")
    btn_cancel.add_css_class("cp-b2-compact-btn")
    btn_cancel.connect("clicked", _on_cancel_wc)
    act_footer.append(btn_cancel)
    container.append(act_footer)


# ---------------------------------------------------------------------------
# Dialog D1 (M9.7): Classic Windows 7 "Desktop Icon Settings" Modal Dialog
# ---------------------------------------------------------------------------

def _make_desktop_icon_widget(icon_spec: str, fallback_icon: str, size: int = 34) -> Gtk.Widget:
    """Render either a local custom icon image file or a theme icon name at `size` px."""
    spec = (icon_spec or "").strip()
    if spec and ("/" in spec or "\\" in spec or spec.startswith("~")):
        cand = Path(os.path.expanduser(spec))
        if _safe_is_file(cand):
            pb = _load_square_cropped_pixbuf(cand, size)
            if pb is not None:
                try:
                    pic = Gtk.Picture.new_for_paintable(Gdk.Texture.new_for_pixbuf(pb))
                    pic.set_size_request(size, size)
                    pic.set_can_shrink(True)
                    return pic
                except Exception:
                    pass
    return make_color_icon(spec or fallback_icon, size, "cp-cat-icon", fallback=fallback_icon)


def _open_change_icon_picker_dialog(
    parent_dlg: Gtk.Window,
    t: Callable[..., str],
    current_value: str,
    default_icon: str,
    on_selected: Callable[[str], None],
) -> None:
    """Nested Windows 7 'Change Icon' dialog (built-in Aero7 icons + Browse custom file)."""
    picker = Aero7DialogWindow(
        parent=parent_dlg,
        title=t("dicons.picker_title"),
        icon_name="preferences-desktop-wallpaper",
        width=440,
        height=-1,
        modal=True,
        resizable=False,
        white_client=False,
        show_close_button=True,
    )

    body = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=10)
    body.add_css_class("aero7-dialog-body")
    body.add_css_class("gray-bg")
    picker.client_box.append(body)

    prompt = Gtk.Label(label=t("dicons.picker_prompt"), xalign=0.0)
    prompt.add_css_class("aero7-dialog-message")
    body.append(prompt)

    entry_row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
    ent = Gtk.Entry()
    ent.add_css_class("aero7-dialog-entry")
    ent.set_hexpand(True)
    ent.set_text(current_value or default_icon)
    entry_row.append(ent)

    btn_browse = Gtk.Button(label=t("dicons.picker_browse"))
    btn_browse.add_css_class("aero7-win7-btn")
    entry_row.append(btn_browse)
    body.append(entry_row)

    hint = Gtk.Label(label=t("dicons.picker_select_hint"), xalign=0.0)
    hint.add_css_class("aero7-dialog-sub")
    body.append(hint)

    scroll = Gtk.ScrolledWindow()
    scroll.add_css_class("cp-win7-sunken-list")
    scroll.add_css_class("cp-dicons-picker-scroll")
    scroll.set_policy(Gtk.PolicyType.NEVER, Gtk.PolicyType.AUTOMATIC)
    scroll.set_min_content_height(184)
    scroll.set_max_content_height(210)
    body.append(scroll)

    flow = Gtk.FlowBox()
    flow.set_selection_mode(Gtk.SelectionMode.NONE)
    flow.set_homogeneous(True)
    flow.set_min_children_per_line(6)
    flow.set_max_children_per_line(6)
    flow.set_column_spacing(6)
    flow.set_row_spacing(6)
    flow.set_margin_top(6)
    flow.set_margin_bottom(6)
    flow.set_margin_start(6)
    flow.set_margin_end(6)
    scroll.set_child(flow)

    tile_btns: list[tuple[str, Gtk.Button]] = []
    chosen_val = [current_value or default_icon]

    def _select_name(val: str) -> None:
        chosen_val[0] = val
        ent.set_text(val)
        for ic_name, b in tile_btns:
            if ic_name == val:
                b.add_css_class("selected")
            else:
                b.remove_css_class("selected")

    for ic_name in DESKTOP_ICON_PICKER_BUILTINS:
        btn = Gtk.Button()
        btn.add_css_class("cp-dicons-picker-tile")
        btn.set_tooltip_text(ic_name)
        btn.set_cursor_from_name("pointer")
        btn.set_child(make_color_icon(ic_name, 32, "cp-cat-icon", fallback=default_icon))
        if ic_name == chosen_val[0]:
            btn.add_css_class("selected")
        btn.connect("clicked", lambda _b, n=ic_name: _select_name(n))
        flow.append(btn)
        tile_btns.append((ic_name, btn))

    def _on_browse(_btn: Gtk.Button) -> None:
        fd = Gtk.FileDialog()
        fd.set_title(t("dicons.picker_file_title"))
        fd.set_modal(True)
        try:
            filters = Gio.ListStore.new(Gtk.FileFilter)
            f_ic = Gtk.FileFilter()
            f_ic.set_name(t("usr.av.filter_images"))
            for pat in ("*.png", "*.svg", "*.ico", "*.xpm", "*.jpg", "*.jpeg", "*.webp", "*.bmp"):
                f_ic.add_pattern(pat)
            filters.append(f_ic)
            fd.set_filters(filters)
            fd.set_default_filter(f_ic)
        except Exception:
            pass

        def _done(dialog: Gtk.FileDialog, res: Gio.AsyncResult) -> None:
            try:
                gf = dialog.open_finish(res)
            except (GLib.Error, Exception):
                return
            if gf is None or not gf.get_path():
                return
            p = gf.get_path()
            if p and _safe_is_file(Path(p)):
                _select_name(p)

        fd.open(picker, None, _done)

    btn_browse.connect("clicked", _on_browse)

    def _commit_ok() -> None:
        val = ent.get_text().strip() or default_icon
        on_selected(val)
        picker.close()

    picker.add_footer_buttons(
        [
            (t("dicons.btn_ok"), _commit_ok, True),
            (t("dicons.btn_cancel"), picker.close, False),
        ]
    )
    picker.present()


class _DesktopIconsPropertySheet(Aero7PropertySheetDialog):
    """M13 desk.cpl 'Desktop Icon Settings' property sheet built on M12 Aero7PropertySheetDialog."""

    def __init__(
        self,
        parent: Gtk.Window | None,
        title: str,
        *,
        ok_label: str,
        cancel_label: str,
        apply_label: str,
        apply_cb: Callable[[], bool],
    ) -> None:
        super().__init__(
            parent,
            title=title,
            icon_name="preferences-desktop-wallpaper",
            width=468,
            height=-1,
            modal=True,
            resizable=False,
            white_client=False,
            show_close_button=True,
            ok_label=ok_label,
            cancel_label=cancel_label,
            apply_label=apply_label,
            show_apply=True,
        )
        self._apply_cb = apply_cb
        self.notebook.add_css_class("cp-dicons-notebook")
        for b in (self.btn_ok, self.btn_cancel, self.btn_apply):
            b.add_css_class("cp-b2-compact-btn")

    def on_apply_changes(self) -> bool:
        return bool(self._apply_cb())


def open_desktop_icons_dialog(win: Any) -> None:
    """
    Open the 1:1 Windows 7 'Desktop Icon Settings' modal dialog (M13 / desk.cpl):
      - Built natively on M12 Aero7PropertySheetDialog (single Close '×' caption pill,
        #F0F0F0 sheet interior, white-surface single tab 'Desktop Icons', right-aligned
        OK / Cancel / Apply(A) buttons with unified dirty-state sensitivity tracking)
      - Win32 GroupBox (.aero7-propsheet-groupbox / #003399 blue title):
          * 2-column 5 checkboxes (Computer / User's Files / Network | Recycle Bin / Control Panel)
          * 3D sunken white 5-icon preview box (.cp-win7-sunken-list)
          * Right-aligned 'Change Icon(H)...' & 'Restore Default(S)' buttons
      - 'Allow themes to change desktop icons(L)' checkbox below GroupBox
    """
    _ensure_personalize_b2_css()
    t = win.i18n.t
    gs = win.gsettings
    has_gs = gs is not None

    # Read current GSettings safely via _schema_has_key
    staged_checks: dict[str, bool] = {}
    for key, _lbl_key, default_val in DESKTOP_ICON_CHECKBOXES:
        val = default_val
        if gs is not None and _schema_has_key(gs, key):
            try:
                val = bool(gs.get_boolean(key))
            except Exception:
                val = default_val
        staged_checks[key] = val

    staged_allow_theme = True
    if gs is not None and _schema_has_key(gs, "desktop-allow-theme-icons"):
        try:
            staged_allow_theme = bool(gs.get_boolean("desktop-allow-theme-icons"))
        except Exception:
            staged_allow_theme = True

    staged_custom_icons: dict[str, str] = _read_desktop_custom_icons(gs)
    state: dict[str, Any] = {
        "allow_theme": staged_allow_theme,
        "selected_slot": "computer",
    }

    def _commit_desktop_icons() -> bool:
        if gs is None:
            return True
        prev = win._syncing
        win._syncing = True
        try:
            for gkey, val in staged_checks.items():
                if _schema_has_key(gs, gkey):
                    try:
                        gs.set_boolean(gkey, bool(val))
                    except Exception:
                        pass
            if _schema_has_key(gs, "desktop-allow-theme-icons"):
                try:
                    gs.set_boolean("desktop-allow-theme-icons", bool(state["allow_theme"]))
                except Exception:
                    pass
            if _schema_has_key(gs, "desktop-custom-icons"):
                try:
                    payload = json.dumps(staged_custom_icons, ensure_ascii=False, sort_keys=True)
                    gs.set_string("desktop-custom-icons", payload)
                except Exception:
                    pass
        finally:
            win._syncing = prev
        win._show_notice(t("dicons.applied_notice"))
        return True

    dlg = _DesktopIconsPropertySheet(
        parent=win,
        title=t("dicons.title"),
        ok_label=t("dicons.btn_ok"),
        cancel_label=t("dicons.btn_cancel"),
        apply_label=t("dicons.btn_apply"),
        apply_cb=_commit_desktop_icons,
    )

    tab_sheet = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=10)
    tab_sheet.add_css_class("cp-dicons-tab-sheet")
    tab_sheet.add_css_class("cp-b2-dicons-sheet")
    dlg.add_tab(t("dicons.tab"), tab_sheet)

    # Native M12 Win32 GroupBox (#003399 blue title + #D5DFE5 frame)
    grp_outer, grp_inner = dlg.make_groupbox(t("dicons.group"))
    grp_inner.add_css_class("cp-b2-dicons-group-inner")
    grp_inner.set_spacing(10)
    tab_sheet.append(grp_outer)

    chk_grid = Gtk.Grid()
    chk_grid.set_column_spacing(26)
    chk_grid.set_row_spacing(5)
    chk_grid.set_column_homogeneous(True)
    grp_inner.append(chk_grid)

    def _mark_dirty() -> None:
        dlg.set_dirty(True)

    # Exact Win7 column-major layout: left (Computer, User's Files, Network), right (Recycle Bin, Control Panel)
    for idx, (gkey, lbl_key, _def) in enumerate(DESKTOP_ICON_CHECKBOXES):
        cb = Gtk.CheckButton(label=t(lbl_key))
        cb.set_active(staged_checks[gkey])
        cb.set_sensitive(has_gs)

        def _on_cb(chk: Gtk.CheckButton, k: str = gkey) -> None:
            staged_checks[k] = bool(chk.get_active())
            _mark_dirty()

        cb.connect("toggled", _on_cb)
        col_i = 0 if idx < 3 else 1
        row_i = idx if idx < 3 else (idx - 3)
        chk_grid.attach(cb, col_i, row_i, 1, 1)

    # Middle 3D Sunken White Icon Customization List (5 slots, generous Win7 vertical box)
    username_display = os.environ.get("USER") or Path.home().name or "User"
    try:
        import getpass as _gp
        username_display = _gp.getuser() or username_display
    except Exception:
        pass

    icon_list_scroll = Gtk.ScrolledWindow()
    icon_list_scroll.add_css_class("cp-win7-sunken-list")
    icon_list_scroll.set_policy(Gtk.PolicyType.AUTOMATIC, Gtk.PolicyType.NEVER)
    icon_list_scroll.set_min_content_width(392)
    icon_list_scroll.set_min_content_height(124)
    grp_inner.append(icon_list_scroll)

    icon_strip = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=4)
    icon_strip.set_homogeneous(True)
    icon_strip.set_margin_top(6)
    icon_strip.set_margin_bottom(6)
    icon_strip.set_margin_start(6)
    icon_strip.set_margin_end(6)
    icon_strip.set_valign(Gtk.Align.START)
    icon_list_scroll.set_child(icon_strip)

    slot_buttons: dict[str, Gtk.Button] = {}
    slot_icon_boxes: dict[str, Gtk.Box] = {}
    slot_defaults: dict[str, str] = {sk: def_ic for sk, def_ic, _ in DESKTOP_ICON_SLOTS}

    def _refresh_slot_visuals() -> None:
        for sk, def_ic, _lk in DESKTOP_ICON_SLOTS:
            box = slot_icon_boxes.get(sk)
            if box is not None:
                _clear_box(box)
                eff = staged_custom_icons.get(sk) or def_ic
                box.append(_make_desktop_icon_widget(eff, def_ic, size=32))
            btn = slot_buttons.get(sk)
            if btn is not None:
                if state["selected_slot"] == sk:
                    btn.add_css_class("selected")
                else:
                    btn.remove_css_class("selected")

    for sk, def_ic, lbl_key in DESKTOP_ICON_SLOTS:
        tile = Gtk.Button()
        tile.add_css_class("cp-b2-dicons-slot")
        tile.set_cursor_from_name("pointer")
        col = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=4)
        col.set_halign(Gtk.Align.CENTER)
        col.set_valign(Gtk.Align.START)

        ic_holder = Gtk.Box(orientation=Gtk.Orientation.VERTICAL)
        ic_holder.set_halign(Gtk.Align.CENTER)
        col.append(ic_holder)

        slot_txt = t(lbl_key) if lbl_key else username_display
        lbl = Gtk.Label(label=slot_txt)
        lbl.add_css_class("cp-dicons-slot-lbl")
        lbl.set_justify(Gtk.Justification.CENTER)
        lbl.set_ellipsize(Pango.EllipsizeMode.END)
        lbl.set_max_width_chars(10)
        lbl.set_tooltip_text(slot_txt)
        col.append(lbl)

        tile.set_child(col)

        def _on_slot_click(_b: Gtk.Button, slot_key: str = sk) -> None:
            state["selected_slot"] = slot_key
            _refresh_slot_visuals()

        tile.connect("clicked", _on_slot_click)
        icon_strip.append(tile)
        slot_buttons[sk] = tile
        slot_icon_boxes[sk] = ic_holder

    _refresh_slot_visuals()

    # Right-aligned Change Icon(H)... & Restore Default(S) buttons (1:1 Win7 desk.cpl)
    mid_btn_row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
    mid_btn_row.set_halign(Gtk.Align.END)
    btn_change_ic = Gtk.Button(label=t("dicons.btn_change"))
    btn_change_ic.add_css_class("aero7-win7-btn")
    btn_change_ic.add_css_class("cp-b2-compact-btn")
    btn_change_ic.set_sensitive(has_gs)
    mid_btn_row.append(btn_change_ic)

    btn_restore_ic = Gtk.Button(label=t("dicons.btn_restore"))
    btn_restore_ic.add_css_class("aero7-win7-btn")
    btn_restore_ic.add_css_class("cp-b2-compact-btn")
    btn_restore_ic.set_sensitive(has_gs)
    mid_btn_row.append(btn_restore_ic)
    grp_inner.append(mid_btn_row)

    def _on_change_icon(_btn: Gtk.Button) -> None:
        sk = state["selected_slot"]
        def_ic = slot_defaults.get(sk, "computer")
        cur_ic = staged_custom_icons.get(sk) or def_ic

        def _picked(new_val: str) -> None:
            if new_val == def_ic:
                staged_custom_icons.pop(sk, None)
            else:
                staged_custom_icons[sk] = new_val
            _refresh_slot_visuals()
            _mark_dirty()

        _open_change_icon_picker_dialog(dlg, t, cur_ic, def_ic, _picked)

    def _on_restore_default(_btn: Gtk.Button) -> None:
        sk = state["selected_slot"]
        if sk in staged_custom_icons:
            staged_custom_icons.pop(sk, None)
        _refresh_slot_visuals()
        _mark_dirty()

    btn_change_ic.connect("clicked", _on_change_icon)
    btn_restore_ic.connect("clicked", _on_restore_default)

    # Allow themes to change desktop icons checkbox below GroupBox inside white tab sheet
    chk_allow = Gtk.CheckButton(label=t("dicons.allow_theme"))
    chk_allow.set_active(state["allow_theme"])
    chk_allow.set_sensitive(has_gs)

    def _on_allow_toggled(cb: Gtk.CheckButton) -> None:
        state["allow_theme"] = bool(cb.get_active())
        _mark_dirty()

    chk_allow.connect("toggled", _on_allow_toggled)
    tab_sheet.append(chk_allow)

    dlg.present()


# ---------------------------------------------------------------------------
# Sub-Page D2 (M9.7 / M10.3): 1:1 Windows 7 "Change Your Picture" Standalone Wizard
# ---------------------------------------------------------------------------

def _make_crystal_avatar_preview(
    pixbuf_holder: list[GdkPixbuf.Pixbuf | None],
    size: int = 78,
) -> Gtk.DrawingArea:
    """
    Render the authentic Windows 7 double-layer crystal glass portrait frame (`size x size`,
    default 78x78 for wizard or 68x68 with 56x56 portrait for User Accounts card) wrapping
    the live portrait image with cached _pixbuf_to_surface() conversion and crisp glass sheen.
    """
    da = Gtk.DrawingArea()
    da.set_content_width(size)
    da.set_content_height(size)
    da.set_valign(Gtk.Align.CENTER)

    surf_cache: dict[str, Any] = {"pb_id": None, "surf": None}
    pad = 6.0 if size <= 70 else 8.0

    def _rrect(cr: cairo.Context, x: float, y: float, w: float, h: float, r: float) -> None:
        cr.new_sub_path()
        cr.arc(x + w - r, y + r, r, -math.pi / 2, 0)
        cr.arc(x + w - r, y + h - r, r, 0, math.pi / 2)
        cr.arc(x + r, y + h - r, r, math.pi / 2, math.pi)
        cr.arc(x + r, y + r, r, math.pi, 3 * math.pi / 2)
        cr.close_path()

    def _draw(_a: Gtk.DrawingArea, cr: cairo.Context, w: int, h: int) -> None:
        # Outer subtle drop shadow
        _rrect(cr, 2.5, 3.5, w - 4.5, h - 4.5, 6.5)
        cr.set_source_rgba(0.06, 0.16, 0.30, 0.22)
        cr.fill()

        # Translucent crystal glass outer bezel
        _rrect(cr, 1.5, 1.5, w - 4.0, h - 4.0, 6.0)
        frame_grad = cairo.LinearGradient(0, 1.5, 0, h - 2.5)
        frame_grad.add_color_stop_rgba(0.0, 0.96, 0.99, 1.0, 0.98)
        frame_grad.add_color_stop_rgba(0.45, 0.80, 0.91, 0.99, 0.96)
        frame_grad.add_color_stop_rgba(0.55, 0.69, 0.84, 0.96, 0.96)
        frame_grad.add_color_stop_rgba(1.0, 0.86, 0.94, 1.0, 0.98)
        cr.set_source(frame_grad)
        cr.fill()

        # Portrait inset area (56x56 at size=68, 61x61 at size=78)
        ix, iy, isz = pad, pad, float(w) - 2.0 * pad - 1.0
        pb = pixbuf_holder[0]
        pb_id = id(pb) if pb is not None else None
        if pb_id != surf_cache["pb_id"]:
            surf_cache["pb_id"] = pb_id
            surf_cache["surf"] = _pixbuf_to_surface(pb) if pb is not None else None
        surf = surf_cache["surf"]

        cr.save()
        _rrect(cr, ix, iy, isz, isz, 2.5)
        cr.clip()
        if surf is not None:
            pw, ph = surf.get_width(), surf.get_height()
            if pw > 0 and ph > 0:
                cr.translate(ix, iy)
                cr.scale(isz / float(pw), isz / float(ph))
                cr.set_source_surface(surf, 0, 0)
                cr.paint()
        else:
            bg = cairo.LinearGradient(ix, iy, ix, iy + isz)
            bg.add_color_stop_rgb(0.0, 0.52, 0.76, 0.94)
            bg.add_color_stop_rgb(1.0, 0.20, 0.48, 0.78)
            cr.set_source(bg)
            cr.rectangle(ix, iy, isz, isz)
            cr.fill()
        cr.restore()

        # Crisp inner portrait border
        _rrect(cr, ix + 0.5, iy + 0.5, isz - 1.0, isz - 1.0, 2.0)
        cr.set_line_width(1.0)
        cr.set_source_rgba(0.24, 0.40, 0.58, 0.62)
        cr.stroke()

        # Restrained top glass reflection sheen (preserves vivid portrait clarity)
        cr.save()
        _rrect(cr, 2.0, 2.0, w - 5.0, h - 5.0, 5.5)
        cr.clip()
        sheen = cairo.LinearGradient(0, 2.0, 0, h * 0.36)
        sheen.add_color_stop_rgba(0.0, 1.0, 1.0, 1.0, 0.24)
        sheen.add_color_stop_rgba(1.0, 1.0, 1.0, 1.0, 0.0)
        cr.set_source(sheen)
        cr.rectangle(2.0, 2.0, w - 5.0, h * 0.34)
        cr.fill()
        cr.restore()

        # Crisp inner white bevel + outer crystal rim
        _rrect(cr, 2.5, 2.5, w - 6.0, h - 6.0, 5.0)
        cr.set_line_width(1.0)
        cr.set_source_rgba(1.0, 1.0, 1.0, 0.88)
        cr.stroke()

        _rrect(cr, 1.5, 1.5, w - 4.0, h - 4.0, 6.0)
        cr.set_line_width(1.0)
        cr.set_source_rgba(0.34, 0.52, 0.70, 0.86)
        cr.stroke()

    da.set_draw_func(_draw)
    return da


def rebuild_change_picture_page(
    win: Any,
    collect_user_info_fn: Callable[[], dict[str, Any]],
) -> None:
    """
    Build the 1:1 Windows 7 'Change Your Picture' standalone wizard page (M9.7 / M10.3):
      - Breadcrumb: Control Panel > User Accounts and Family Safety > User Accounts > Change Your Picture
      - Pure white centered wizard layout with NO left sidebar
      - Blue heading + crisp Win7 crystal glass portrait frame + username / role / Password protected
      - 3D sunken thin-bordered 9-column compact avatar grid (.cp-win7-sunken-list + .cp-b2-chgpic-tile)
      - Bottom-left 'Browse for more pictures...' (.cp-win7-link)
      - Separator + right-aligned 'Change Picture' (disabled until a new picture is chosen) & 'Cancel'
    """
    _ensure_personalize_b2_css()
    container = win._page_containers["change_picture"]
    _clear_box(container)
    t = win.i18n.t
    uinfo = collect_user_info_fn()

    sw = Gtk.ScrolledWindow()
    sw.add_css_class("cp-chgpic-root")
    sw.set_policy(Gtk.PolicyType.NEVER, Gtk.PolicyType.AUTOMATIC)
    sw.set_hexpand(True)
    sw.set_vexpand(True)
    container.append(sw)

    center_wrap = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=0)
    center_wrap.add_css_class("cp-chgpic-center-wrap")
    center_wrap.set_hexpand(True)
    center_wrap.set_vexpand(True)
    sw.set_child(center_wrap)

    col = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=10)
    col.add_css_class("cp-chgpic-column")
    col.add_css_class("cp-b2-chgpic-column")
    col.set_halign(Gtk.Align.CENTER)
    col.set_size_request(580, -1)
    center_wrap.append(col)

    # 1. Blue Win7 Heading
    heading = Gtk.Label(label=t("chgpic.title"), xalign=0.0)
    heading.add_css_class("cp-page-title")
    heading.add_css_class("cp-chgpic-title")
    col.append(heading)

    # 2. Top Preview Row (Left Crystal Portrait Frame + Right User Metadata)
    hdr_row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=14)
    hdr_row.set_margin_top(2)
    col.append(hdr_row)

    # Discover avatars early so the crystal portrait frame ALWAYS has a crisp fallback
    avatars = discover_avatars()
    cur_pb: list[GdkPixbuf.Pixbuf | None] = [_load_current_user_avatar_pixbuf(uinfo, avatars=avatars, size=128)]

    preview_da = _make_crystal_avatar_preview(cur_pb, size=78)
    hdr_row.append(preview_da)

    meta_col = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=2)
    meta_col.set_valign(Gtk.Align.CENTER)
    hdr_row.append(meta_col)

    uname_lbl = Gtk.Label(label=uinfo.get("fullname") or uinfo.get("username") or "User", xalign=0.0)
    uname_lbl.add_css_class("cp-chgpic-username")
    meta_col.append(uname_lbl)

    role_lbl = Gtk.Label(
        label=t("usr.admin") if uinfo.get("is_admin") else t("usr.standard"),
        xalign=0.0,
    )
    role_lbl.add_css_class("cp-chgpic-meta")
    meta_col.append(role_lbl)

    pwd_lbl = Gtk.Label(label=t("chgpic.pwd_protected"), xalign=0.0)
    pwd_lbl.add_css_class("cp-chgpic-meta")
    meta_col.append(pwd_lbl)

    # 3. Hint Sentence
    hint = Gtk.Label(label=t("chgpic.hint"), xalign=0.0)
    hint.add_css_class("cp-chgpic-hint")
    hint.set_wrap(True)
    col.append(hint)

    # 4. Crisp 3D Sunken 9-Column Compact 48px Avatar Grid (.cp-win7-sunken-list)
    grid_scroll = Gtk.ScrolledWindow()
    grid_scroll.add_css_class("cp-win7-sunken-list")
    grid_scroll.add_css_class("cp-chgpic-grid-scroll")
    grid_scroll.set_policy(Gtk.PolicyType.NEVER, Gtk.PolicyType.AUTOMATIC)
    grid_scroll.set_min_content_height(246)
    grid_scroll.set_max_content_height(246)
    grid_scroll.set_hexpand(True)
    col.append(grid_scroll)

    flow = Gtk.FlowBox()
    flow.set_selection_mode(Gtk.SelectionMode.NONE)
    flow.set_homogeneous(True)
    flow.set_halign(Gtk.Align.START)
    flow.set_min_children_per_line(9)
    flow.set_max_children_per_line(9)
    flow.set_column_spacing(4)
    flow.set_row_spacing(4)
    flow.set_margin_top(6)
    flow.set_margin_bottom(6)
    flow.set_margin_start(6)
    flow.set_margin_end(6)
    grid_scroll.set_child(flow)

    state: dict[str, Any] = {
        "selected_path": None,
        "tile_buttons": [],
    }

    btn_change = Gtk.Button(label=t("chgpic.btn_change"))
    btn_change.add_css_class("aero7-win7-btn")
    btn_change.add_css_class("primary")
    btn_change.add_css_class("cp-b2-compact-btn")
    btn_change.set_sensitive(False)

    def _select_candidate(path: Path, from_grid: bool) -> None:
        pb = _load_square_cropped_pixbuf(path, 128)
        if pb is None:
            return
        state["selected_path"] = path
        cur_pb[0] = pb
        preview_da.queue_draw()
        btn_change.set_sensitive(True)
        for tpath, tbtn in state["tile_buttons"]:
            if from_grid and tpath == path:
                tbtn.add_css_class("selected")
            else:
                tbtn.remove_css_class("selected")

    if not avatars:
        empty = Gtk.Label(label=t("usr.av.empty"), xalign=0.0)
        empty.add_css_class("cp-page-subtitle")
        empty.set_wrap(True)
        flow.append(empty)
    else:
        for item in avatars:
            fpath: Path = item["path"]
            pic = _make_avatar_picture(fpath, 48)
            if pic is None:
                continue
            tbtn = Gtk.Button()
            tbtn.add_css_class("cp-b2-chgpic-tile")
            tbtn.set_tooltip_text(item["label"])
            tbtn.set_cursor_from_name("pointer")
            tbtn.set_child(pic)
            tbtn.connect("clicked", lambda _b, p=fpath: _select_candidate(p, from_grid=True))
            flow.append(tbtn)
            state["tile_buttons"].append((fpath, tbtn))

    # 5. Bottom-left "Browse for more pictures..." link (.cp-win7-link)
    browse_row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
    btn_browse_more = Gtk.Button(label=t("chgpic.browse_more"))
    btn_browse_more.add_css_class("cp-win7-link")
    btn_browse_more.set_cursor_from_name("pointer")
    browse_row.append(btn_browse_more)
    col.append(browse_row)

    def _on_browse_more(_btn: Gtk.Button) -> None:
        fd = Gtk.FileDialog()
        fd.set_title(t("usr.av.dlg_title"))
        fd.set_modal(True)
        try:
            filters = Gio.ListStore.new(Gtk.FileFilter)
            f_img = Gtk.FileFilter()
            f_img.set_name(t("usr.av.filter_images"))
            for pat in ("*.png", "*.jpg", "*.jpeg", "*.webp", "*.bmp", "*.svg", "*.PNG", "*.JPG", "*.JPEG"):
                f_img.add_pattern(pat)
            filters.append(f_img)
            fd.set_filters(filters)
            fd.set_default_filter(f_img)
            pics = GLib.get_user_special_dir(GLib.UserDirectory.DIRECTORY_PICTURES)
            if pics and _safe_is_dir(Path(pics)):
                fd.set_initial_folder(Gio.File.new_for_path(pics))
        except Exception:
            pass

        def _done(dialog: Gtk.FileDialog, res: Gio.AsyncResult) -> None:
            try:
                gf = dialog.open_finish(res)
            except (GLib.Error, Exception):
                return
            if gf is None or not gf.get_path():
                return
            chosen = Path(gf.get_path())
            if _safe_is_file(chosen):
                _select_candidate(chosen, from_grid=False)

        fd.open(win, None, _done)

    btn_browse_more.connect("clicked", _on_browse_more)

    # 6. Bottom Edge-to-Edge Win7 #F0F0F0 Action Footer Bar (Change Picture / Cancel)
    act_footer = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
    act_footer.add_css_class("cp-b2-action-footer")
    act_spacer = Gtk.Box()
    act_spacer.set_hexpand(True)
    act_footer.append(act_spacer)

    def _return_origin() -> str:
        origin = getattr(win, "_change_picture_return_page", None)
        if origin in ("personalization", "users", "home"):
            return str(origin)
        return "users"

    def _on_commit_picture(_btn: Gtk.Button) -> None:
        sel_path: Path | None = state.get("selected_path")
        if sel_path is None:
            return
        face_target = Path(uinfo["home"]) / ".face"
        ok, err = save_avatar_as_face(sel_path, target_path=face_target)
        if not ok:
            win._show_notice(t("usr.av.apply_failed", err=err))
            return

        win._show_notice(t("usr.av.applied"))

        def _on_gdm_synced(synced: bool) -> None:
            if synced:
                win._show_notice(t("usr.av.applied_gdm"))

        sync_accounts_service_avatar_async(
            face_target,
            on_done=_on_gdm_synced,
            username=uinfo.get("username"),
        )
        win.navigate(_return_origin(), record_history=True)

    def _on_cancel_picture(_btn: Gtk.Button) -> None:
        win.navigate(_return_origin(), record_history=True)

    btn_change.connect("clicked", _on_commit_picture)
    act_footer.append(btn_change)

    btn_cancel = Gtk.Button(label=t("chgpic.btn_cancel"))
    btn_cancel.add_css_class("aero7-win7-btn")
    btn_cancel.add_css_class("cp-b2-compact-btn")
    btn_cancel.connect("clicked", _on_cancel_picture)
    act_footer.append(btn_cancel)
    container.append(act_footer)


# ---------------------------------------------------------------------------
# Sub-Page C (M3.4): Fonts Management (Async fc-list + Live Preview + GSettings)
# ---------------------------------------------------------------------------

def rebuild_fonts_page(win: Any, force_rescan: bool = False) -> None:
    """
    Build the authentic Windows 7 Fonts Management sub-page:
      - Compact Win7 de-cardified top controls for GNOME interface/monospace fonts & ClearType
      - Pure-white multi-size live PangoCairo Font Viewer specimen canvas (10/12/16/22/30 pt)
      - Ice-blue Win7 command bar + sunken 3D installed system font family browser (async fc-list)
    """
    _ensure_personalize_b2_css()
    container = win._page_containers["fonts"]
    _clear_box(container)
    t = win.i18n.t
    iface_gs = _load_gsettings("org.gnome.desktop.interface")
    has_iface = iface_gs is not None

    gen = getattr(win, "_font_page_gen", 0) + 1
    win._font_page_gen = gen

    if force_rescan:
        win._font_cache = None

    shell, pane = win._make_subpage_shell(
        "fonts",
        primary_links=[
            (t("app.fonts"), lambda: None, True),
            (t("app.personalization"), lambda: win.navigate("personalization"), False),
            (t("app.display"), lambda: win.navigate("display"), False),
            (t("fnt.btn_refresh"), lambda: rebuild_fonts_page(win, force_rescan=True), False),
        ],
        see_also_links=[
            (t("app.region"), lambda: win.navigate("region")),
            (t("app.system"), lambda: win.navigate("system")),
        ],
    )
    pane.add_css_class("cp-b2-fonts-pane")
    pane.set_spacing(6)
    container.append(shell)

    title = Gtk.Label(label=t("fnt.title"), xalign=0.0)
    title.add_css_class("cp-page-title")
    pane.append(title)

    sub = Gtk.Label(label=t("fnt.subtitle"), xalign=0.0)
    sub.add_css_class("cp-page-subtitle")
    sub.set_wrap(True)
    pane.append(sub)

    if not has_iface:
        warn = Gtk.Label(label=t("fnt.iface_missing"), xalign=0.0)
        warn.add_css_class("cp-notice-bar")
        warn.set_wrap(True)
        pane.append(warn)

    # Read current GNOME font settings
    cur_ui_raw = "Segoe UI 10"
    cur_mono_raw = "Consolas 10"
    cur_aa = "rgba"
    cur_hint = "slight"
    if iface_gs is not None:
        try:
            if _schema_has_key(iface_gs, "font-name"):
                cur_ui_raw = iface_gs.get_string("font-name") or cur_ui_raw
            if _schema_has_key(iface_gs, "monospace-font-name"):
                cur_mono_raw = iface_gs.get_string("monospace-font-name") or cur_mono_raw
            if _schema_has_key(iface_gs, "font-antialiasing"):
                cur_aa = iface_gs.get_string("font-antialiasing") or cur_aa
            if _schema_has_key(iface_gs, "font-hinting"):
                cur_hint = iface_gs.get_string("font-hinting") or cur_hint
        except Exception:
            pass

    ui_fam, ui_size = parse_font_desc(cur_ui_raw, "Sans", 10)
    mono_fam, mono_size = parse_font_desc(cur_mono_raw, "Monospace", 10)

    font_state: dict[str, Any] = {
        "all_fonts": [],
        "tab": "all",
        "query": "",
        "family": ui_fam,
        "sample_text": t("fnt.sample_default"),
        "alphabet": t("fnt.specimen_alphabet"),
        "ui_fam": ui_fam,
        "ui_size": ui_size,
        "mono_fam": mono_fam,
        "mono_size": mono_size,
        "syncing": False,
    }

    # ------------------------------------------------------------------
    # Section 1: Compact Win7 Desktop Font & ClearType Rendering Controls
    # ------------------------------------------------------------------
    pane.append(win._make_section_header(t("fnt.sec_settings")))

    set_box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=7)
    set_box.add_css_class("cp-b2-fonts-section")
    pane.append(set_box)

    # Row 1: Interface Font + Size | Monospace Font + Size (compact side-by-side Win7 rhythm)
    fonts_row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
    ui_kl = Gtk.Label(label=t("fnt.ui_font"), xalign=0.0)
    ui_kl.add_css_class("cp-b2-wc-label")
    ui_kl.set_valign(Gtk.Align.CENTER)
    fonts_row.append(ui_kl)

    ui_choices: list[str] = [ui_fam]
    dd_ui_font = Gtk.DropDown.new_from_strings(ui_choices)
    dd_ui_font.add_css_class("cp-dropdown")
    dd_ui_font.add_css_class("cp-b2-compact-dd")
    dd_ui_font.set_enable_search(True)
    dd_ui_font.set_hexpand(True)
    dd_ui_font.set_sensitive(has_iface)
    dd_ui_font.set_selected(0)
    fonts_row.append(dd_ui_font)

    ui_spin = Gtk.SpinButton.new_with_range(7, 24, 1)
    ui_spin.set_value(float(ui_size))
    ui_spin.set_sensitive(has_iface)
    fonts_row.append(ui_spin)

    ui_pt_lbl = Gtk.Label(label=t("fnt.size_pt"))
    ui_pt_lbl.add_css_class("cp-page-subtitle")
    fonts_row.append(ui_pt_lbl)

    mono_kl = Gtk.Label(label=t("fnt.mono_font"), xalign=0.0)
    mono_kl.add_css_class("cp-b2-wc-label")
    mono_kl.set_margin_start(10)
    mono_kl.set_valign(Gtk.Align.CENTER)
    fonts_row.append(mono_kl)

    mono_choices: list[str] = [mono_fam]
    dd_mono_font = Gtk.DropDown.new_from_strings(mono_choices)
    dd_mono_font.add_css_class("cp-dropdown")
    dd_mono_font.add_css_class("cp-b2-compact-dd")
    dd_mono_font.set_enable_search(True)
    dd_mono_font.set_hexpand(True)
    dd_mono_font.set_sensitive(has_iface)
    dd_mono_font.set_selected(0)
    fonts_row.append(dd_mono_font)

    mono_spin = Gtk.SpinButton.new_with_range(7, 24, 1)
    mono_spin.set_value(float(mono_size))
    mono_spin.set_sensitive(has_iface)
    fonts_row.append(mono_spin)

    mono_pt_lbl = Gtk.Label(label=t("fnt.size_pt"))
    mono_pt_lbl.add_css_class("cp-page-subtitle")
    fonts_row.append(mono_pt_lbl)
    set_box.append(fonts_row)

    # Row 2: Antialiasing + Hinting + Restore Aero7 Recommended Fonts
    rend_row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
    aa_kl = Gtk.Label(label=t("fnt.antialias"), xalign=0.0)
    aa_kl.add_css_class("cp-b2-wc-label")
    aa_kl.set_valign(Gtk.Align.CENTER)
    rend_row.append(aa_kl)

    dd_aa = Gtk.DropDown.new_from_strings([t(k) for _, k in FONT_ANTIALIAS_OPTIONS])
    dd_aa.add_css_class("cp-dropdown")
    dd_aa.add_css_class("cp-b2-compact-dd")
    dd_aa.set_sensitive(has_iface)
    aa_idx = 0
    for idx, (val, _) in enumerate(FONT_ANTIALIAS_OPTIONS):
        if val == cur_aa:
            aa_idx = idx
            break
    dd_aa.set_selected(aa_idx)
    rend_row.append(dd_aa)

    hint_kl = Gtk.Label(label=t("fnt.hinting"), xalign=0.0)
    hint_kl.add_css_class("cp-b2-wc-label")
    hint_kl.set_margin_start(10)
    hint_kl.set_valign(Gtk.Align.CENTER)
    rend_row.append(hint_kl)

    dd_hint = Gtk.DropDown.new_from_strings([t(k) for _, k in FONT_HINTING_OPTIONS])
    dd_hint.add_css_class("cp-dropdown")
    dd_hint.add_css_class("cp-b2-compact-dd")
    dd_hint.set_sensitive(has_iface)
    hint_idx = 1
    for idx, (val, _) in enumerate(FONT_HINTING_OPTIONS):
        if val == cur_hint:
            hint_idx = idx
            break
    dd_hint.set_selected(hint_idx)
    rend_row.append(dd_hint)

    rend_spacer = Gtk.Box()
    rend_spacer.set_hexpand(True)
    rend_row.append(rend_spacer)

    btn_recommended = Gtk.Button(label=t("fnt.btn_recommended"))
    btn_recommended.add_css_class("aero7-win7-btn")
    btn_recommended.add_css_class("cp-b2-compact-btn")
    btn_recommended.set_sensitive(has_iface)
    rend_row.append(btn_recommended)
    set_box.append(rend_row)

    def _sync_font_dropdowns(fonts_list: list[dict[str, Any]]) -> None:
        ui_names: list[str] = []
        mono_names: list[str] = []
        seen_ui: set[str] = set()
        seen_mono: set[str] = set()

        def _add(target: list[str], seen: set[str], fam: str) -> None:
            k = fam.lower()
            if fam and k not in seen:
                seen.add(k)
                target.append(fam)

        _add(ui_names, seen_ui, font_state["ui_fam"])
        for rec in fonts_list:
            _add(ui_names, seen_ui, rec["family"])

        _add(mono_names, seen_mono, font_state["mono_fam"])
        for rec in fonts_list:
            if rec["is_monospace"] or rec["family"].lower() == "consolas":
                _add(mono_names, seen_mono, rec["family"])
        if len(mono_names) == 1:
            for rec in fonts_list[:20]:
                _add(mono_names, seen_mono, rec["family"])

        ui_choices.clear()
        ui_choices.extend(ui_names)
        mono_choices.clear()
        mono_choices.extend(mono_names)

        prev = font_state["syncing"]
        font_state["syncing"] = True
        try:
            dd_ui_font.set_model(Gtk.StringList.new(ui_choices))
            dd_mono_font.set_model(Gtk.StringList.new(mono_choices))
            ui_idx = next(
                (i for i, n in enumerate(ui_choices) if n.lower() == font_state["ui_fam"].lower()),
                0,
            )
            mono_idx = next(
                (i for i, n in enumerate(mono_choices) if n.lower() == font_state["mono_fam"].lower()),
                0,
            )
            dd_ui_font.set_selected(ui_idx)
            dd_mono_font.set_selected(mono_idx)
        finally:
            font_state["syncing"] = prev

    def _write_ui_font(fam: str, size_pt: int, notify: bool = True) -> None:
        font_state["ui_fam"] = fam
        font_state["ui_size"] = size_pt
        desc_str = format_font_desc(fam, size_pt)
        prev = font_state["syncing"]
        font_state["syncing"] = True
        try:
            if all(n.lower() != fam.lower() for n in ui_choices):
                ui_choices.insert(0, fam)
                dd_ui_font.set_model(Gtk.StringList.new(ui_choices))
            idx = next((i for i, n in enumerate(ui_choices) if n.lower() == fam.lower()), 0)
            dd_ui_font.set_selected(idx)
        finally:
            font_state["syncing"] = prev
        if iface_gs is not None and _schema_has_key(iface_gs, "font-name"):
            try:
                iface_gs.set_string("font-name", desc_str)
            except Exception:
                pass
        if notify:
            win._show_notice(t("fnt.applied_ui", font=desc_str))

    def _write_mono_font(fam: str, size_pt: int, notify: bool = True) -> None:
        font_state["mono_fam"] = fam
        font_state["mono_size"] = size_pt
        desc_str = format_font_desc(fam, size_pt)
        prev = font_state["syncing"]
        font_state["syncing"] = True
        try:
            if all(n.lower() != fam.lower() for n in mono_choices):
                mono_choices.insert(0, fam)
                dd_mono_font.set_model(Gtk.StringList.new(mono_choices))
            idx = next((i for i, n in enumerate(mono_choices) if n.lower() == fam.lower()), 0)
            dd_mono_font.set_selected(idx)
        finally:
            font_state["syncing"] = prev
        if iface_gs is not None and _schema_has_key(iface_gs, "monospace-font-name"):
            try:
                iface_gs.set_string("monospace-font-name", desc_str)
            except Exception:
                pass
        if notify:
            win._show_notice(t("fnt.applied_mono", font=desc_str))

    def _on_ui_font_dd_changed(dd: Gtk.DropDown, _pspec: Any) -> None:
        if font_state["syncing"]:
            return
        idx = dd.get_selected()
        if 0 <= idx < len(ui_choices):
            fam = ui_choices[idx]
            _write_ui_font(fam, ui_spin.get_value_as_int(), notify=True)
            font_state["family"] = fam
            specimen_da.queue_draw()

    def _on_mono_font_dd_changed(dd: Gtk.DropDown, _pspec: Any) -> None:
        if font_state["syncing"]:
            return
        idx = dd.get_selected()
        if 0 <= idx < len(mono_choices):
            fam = mono_choices[idx]
            _write_mono_font(fam, mono_spin.get_value_as_int(), notify=True)
            font_state["family"] = fam
            specimen_da.queue_draw()

    def _on_ui_size_changed(sb: Gtk.SpinButton) -> None:
        if font_state["syncing"]:
            return
        _write_ui_font(font_state["ui_fam"], sb.get_value_as_int(), notify=False)

    def _on_mono_size_changed(sb: Gtk.SpinButton) -> None:
        if font_state["syncing"]:
            return
        _write_mono_font(font_state["mono_fam"], sb.get_value_as_int(), notify=False)

    def _on_aa_changed(dd: Gtk.DropDown, _pspec: Any) -> None:
        if font_state["syncing"] or iface_gs is None:
            return
        idx = dd.get_selected()
        if 0 <= idx < len(FONT_ANTIALIAS_OPTIONS) and _schema_has_key(iface_gs, "font-antialiasing"):
            try:
                iface_gs.set_string("font-antialiasing", FONT_ANTIALIAS_OPTIONS[idx][0])
            except Exception:
                pass

    def _on_hint_changed(dd: Gtk.DropDown, _pspec: Any) -> None:
        if font_state["syncing"] or iface_gs is None:
            return
        idx = dd.get_selected()
        if 0 <= idx < len(FONT_HINTING_OPTIONS) and _schema_has_key(iface_gs, "font-hinting"):
            try:
                iface_gs.set_string("font-hinting", FONT_HINTING_OPTIONS[idx][0])
            except Exception:
                pass

    def _on_restore_recommended(_btn: Gtk.Button) -> None:
        installed_map = {f["family"].lower(): f["family"] for f in font_state["all_fonts"]}
        chosen_ui = (
            installed_map.get("segoe ui")
            or installed_map.get("selawik")
            or installed_map.get("noto sans")
            or "Sans"
        )
        chosen_mono = (
            installed_map.get("consolas")
            or installed_map.get("noto sans mono")
            or "Monospace"
        )
        font_state["syncing"] = True
        try:
            ui_spin.set_value(10.0)
            mono_spin.set_value(10.0)
            dd_aa.set_selected(0)    # rgba
            dd_hint.set_selected(1)  # slight
        finally:
            font_state["syncing"] = False

        _write_ui_font(chosen_ui, 10, notify=False)
        _write_mono_font(chosen_mono, 10, notify=False)
        if iface_gs is not None:
            try:
                if _schema_has_key(iface_gs, "font-antialiasing"):
                    iface_gs.set_string("font-antialiasing", "rgba")
                if _schema_has_key(iface_gs, "font-hinting"):
                    iface_gs.set_string("font-hinting", "slight")
            except Exception:
                pass
        win._show_notice(
            t(
                "fnt.applied_preset",
                ui=format_font_desc(chosen_ui, 10),
                mono=format_font_desc(chosen_mono, 10),
            )
        )

    dd_ui_font.connect("notify::selected", _on_ui_font_dd_changed)
    dd_mono_font.connect("notify::selected", _on_mono_font_dd_changed)
    ui_spin.connect("value-changed", _on_ui_size_changed)
    mono_spin.connect("value-changed", _on_mono_size_changed)
    dd_aa.connect("notify::selected", _on_aa_changed)
    dd_hint.connect("notify::selected", _on_hint_changed)
    btn_recommended.connect("clicked", _on_restore_recommended)

    # ------------------------------------------------------------------
    # Section 2: Live Multi-Size Preview Canvas (Pure-White Win7 Specimen)
    # ------------------------------------------------------------------
    pane.append(win._make_section_header(t("fnt.sec_preview")))

    prev_box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=6)
    prev_box.add_css_class("cp-b2-fonts-section")
    pane.append(prev_box)

    sample_row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
    slbl = Gtk.Label(label=t("fnt.sample_label"), xalign=0.0)
    slbl.add_css_class("cp-b2-wc-label")
    slbl.set_valign(Gtk.Align.CENTER)
    sample_row.append(slbl)

    sample_entry = Gtk.Entry()
    sample_entry.add_css_class("cp-inline-filter")
    sample_entry.set_hexpand(True)
    sample_entry.set_text(font_state["sample_text"])
    sample_row.append(sample_entry)

    btn_set_ui = Gtk.Button(label=t("fnt.btn_set_ui"))
    btn_set_ui.add_css_class("aero7-win7-btn")
    btn_set_ui.add_css_class("primary")
    btn_set_ui.add_css_class("cp-b2-compact-btn")
    btn_set_ui.set_sensitive(has_iface)
    sample_row.append(btn_set_ui)

    btn_set_mono = Gtk.Button(label=t("fnt.btn_set_mono"))
    btn_set_mono.add_css_class("aero7-win7-btn")
    btn_set_mono.add_css_class("cp-b2-compact-btn")
    btn_set_mono.set_sensitive(has_iface)
    sample_row.append(btn_set_mono)
    prev_box.append(sample_row)

    canvas_frame = Gtk.Box(orientation=Gtk.Orientation.VERTICAL)
    canvas_frame.add_css_class("cp-b2-font-canvas-frame")
    specimen_da = _make_font_specimen_canvas(font_state)
    canvas_frame.append(specimen_da)
    prev_box.append(canvas_frame)

    file_lbl = Gtk.Label(label="", xalign=0.0)
    file_lbl.add_css_class("cp-event-id")
    file_lbl.set_hexpand(True)
    file_lbl.set_ellipsize(Pango.EllipsizeMode.MIDDLE)
    prev_box.append(file_lbl)

    def _on_sample_changed(ent: Gtk.Entry) -> None:
        font_state["sample_text"] = ent.get_text() or t("fnt.sample_default")
        specimen_da.queue_draw()

    sample_entry.connect("changed", _on_sample_changed)
    btn_set_ui.connect(
        "clicked",
        lambda _b: _write_ui_font(font_state["family"], ui_spin.get_value_as_int(), notify=True),
    )
    btn_set_mono.connect(
        "clicked",
        lambda _b: _write_mono_font(font_state["family"], mono_spin.get_value_as_int(), notify=True),
    )

    # ------------------------------------------------------------------
    # Section 3: Installed System Font Families Browser (Async fc-list)
    # ------------------------------------------------------------------
    pane.append(win._make_section_header(t("fnt.sec_browser")))

    bar = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
    bar.add_css_class("cp-win7-cmdbar")
    pane.append(bar)

    filter_entry = Gtk.Entry()
    filter_entry.add_css_class("cp-inline-filter")
    filter_entry.set_placeholder_text(t("fnt.filter_placeholder"))
    filter_entry.set_hexpand(True)
    bar.append(filter_entry)

    tab_buttons: list[tuple[str, Gtk.Button]] = []
    for tab_id, tab_key in (
        ("all", "fnt.tab_all"),
        ("pinned", "fnt.tab_pinned"),
        ("mono", "fnt.tab_mono"),
    ):
        tb = Gtk.Button(label=t(tab_key))
        tb.add_css_class("cp-size-btn")
        tb.set_cursor_from_name("pointer")
        if tab_id == "all":
            tb.add_css_class("selected")
        bar.append(tb)
        tab_buttons.append((tab_id, tb))

    count_lbl = Gtk.Label(label=t("fnt.loading"), xalign=1.0)
    count_lbl.add_css_class("cp-page-subtitle")
    count_lbl.set_valign(Gtk.Align.CENTER)
    bar.append(count_lbl)

    list_frame = Gtk.Box(orientation=Gtk.Orientation.VERTICAL)
    list_frame.add_css_class("cp-win7-sunken-list")
    pane.append(list_frame)

    list_scroll = Gtk.ScrolledWindow()
    list_scroll.set_policy(Gtk.PolicyType.NEVER, Gtk.PolicyType.AUTOMATIC)
    list_scroll.set_min_content_height(240)
    list_scroll.set_max_content_height(320)
    list_scroll.set_hexpand(True)
    list_frame.append(list_scroll)

    font_listbox = Gtk.ListBox()
    font_listbox.add_css_class("cp-font-listbox")
    font_listbox.set_selection_mode(Gtk.SelectionMode.SINGLE)
    list_scroll.set_child(font_listbox)

    row_meta_map: dict[Gtk.ListBoxRow, dict[str, Any]] = {}

    def _select_font_record(rec: dict[str, Any]) -> None:
        font_state["family"] = rec["family"]
        sf = rec.get("sample_file", "")
        file_lbl.set_text(f"{t('fnt.file_label')} {sf}" if sf else "")
        specimen_da.queue_draw()

    def _on_row_selected(_lb: Gtk.ListBox, row: Gtk.ListBoxRow | None) -> None:
        if row is None:
            return
        rec = row_meta_map.get(row)
        if rec is not None:
            _select_font_record(rec)

    font_listbox.connect("row-selected", _on_row_selected)

    def _render_font_rows() -> None:
        _clear_listbox(font_listbox)
        row_meta_map.clear()

        all_fonts: list[dict[str, Any]] = font_state["all_fonts"]
        ql = font_state["query"].strip().lower()
        tab = font_state["tab"]

        filtered: list[dict[str, Any]] = []
        for rec in all_fonts:
            if tab == "pinned" and not rec["is_pinned"]:
                continue
            if tab == "mono" and not rec["is_monospace"]:
                continue
            if ql:
                hay = (rec["family"] + " " + " ".join(rec["styles"])).lower()
                if ql not in hay:
                    continue
            filtered.append(rec)

        count_lbl.set_text(t("fnt.count", shown=len(filtered), total=len(all_fonts)))

        if not filtered:
            row = Gtk.ListBoxRow()
            row.set_selectable(False)
            em = Gtk.Label(label=t("fnt.empty", q=font_state["query"] or tab), xalign=0.0)
            em.add_css_class("cp-page-subtitle")
            em.set_margin_top(12)
            em.set_margin_bottom(12)
            em.set_margin_start(12)
            row.set_child(em)
            font_listbox.append(row)
            return

        selected_row: Gtk.ListBoxRow | None = None
        active_fam_low = font_state["family"].lower()

        for rec in filtered:
            row = Gtk.ListBoxRow()
            row.add_css_class("cp-font-row")
            if rec["is_pinned"]:
                row.add_css_class("pinned")

            hbox = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=10)
            hbox.set_margin_top(5)
            hbox.set_margin_bottom(5)
            hbox.set_margin_start(10)
            hbox.set_margin_end(10)

            name_lbl = Gtk.Label(label=rec["family"], xalign=0.0)
            name_lbl.add_css_class("cp-font-name")
            name_lbl.set_hexpand(True)
            name_lbl.set_ellipsize(Pango.EllipsizeMode.END)
            try:
                attrs = Pango.AttrList()
                attrs.insert(Pango.attr_family_new(rec["family"]))
                name_lbl.set_attributes(attrs)
            except Exception:
                pass
            hbox.append(name_lbl)

            if rec["is_pinned"]:
                pin_badge = Gtk.Label(label=f"★ {t('fnt.badge_pinned')}")
                pin_badge.add_css_class("cp-font-pin-badge")
                pin_badge.set_valign(Gtk.Align.CENTER)
                hbox.append(pin_badge)

            if rec["is_monospace"]:
                mono_badge = Gtk.Label(label=t("fnt.badge_mono"))
                mono_badge.add_css_class("cp-source-tag")
                mono_badge.set_valign(Gtk.Align.CENTER)
                hbox.append(mono_badge)

            st_lbl = Gtk.Label(label=t("fnt.styles_count", n=rec["style_count"]))
            st_lbl.add_css_class("cp-meta-pill")
            st_lbl.set_valign(Gtk.Align.CENTER)
            hbox.append(st_lbl)

            row.set_child(hbox)
            font_listbox.append(row)
            row_meta_map[row] = rec

            if rec["family"].lower() == active_fam_low and selected_row is None:
                selected_row = row

        if selected_row is None:
            first = font_listbox.get_row_at_index(0)
            if first is not None and first in row_meta_map:
                selected_row = first
        if selected_row is not None:
            font_listbox.select_row(selected_row)

    def _on_tab_clicked(tid: str) -> None:
        font_state["tab"] = tid
        for k, b in tab_buttons:
            if k == tid:
                b.add_css_class("selected")
            else:
                b.remove_css_class("selected")
        _render_font_rows()

    for tid, tb in tab_buttons:
        tb.connect("clicked", lambda _b, k=tid: _on_tab_clicked(k))

    def _on_filter_changed(ent: Gtk.Entry) -> None:
        font_state["query"] = ent.get_text()
        _render_font_rows()

    filter_entry.connect("changed", _on_filter_changed)

    def _apply_loaded_fonts(fonts_list: list[dict[str, Any]]) -> bool:
        if getattr(win, "_font_page_gen", 0) != gen:
            return False
        if not fonts_list:
            fonts_list = collect_pango_fallback_fonts(win)
        win._font_cache = fonts_list
        font_state["all_fonts"] = fonts_list
        _sync_font_dropdowns(fonts_list)
        _render_font_rows()
        return False

    cached = getattr(win, "_font_cache", None)
    if isinstance(cached, list) and cached:
        font_state["all_fonts"] = cached
        _sync_font_dropdowns(cached)
        _render_font_rows()
    else:
        def _scan_worker() -> None:
            data = collect_system_fonts()
            GLib.idle_add(_apply_loaded_fonts, data)

        threading.Thread(target=_scan_worker, daemon=True).start()
