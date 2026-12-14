#!/usr/bin/env python3
"""
Aero7 Control Panel - Hardware, Sound, Display, Mouse & Default Programs Sub-Pages.
Modular extension for aero7_control_panel.py (Track C-2 / M3.5).

Provides 4 real, actionable Windows 7 Ultimate Control Panel sub-pages:
  1. sound            - PipeWire (wpctl / pactl) output & input volume/mute/device switcher
                        + org.gnome.desktop.sound Aero7-Sounds theme & live event preview
  2. display          - Live monitor topology & resolution/scale cards, GNOME text-scaling-factor,
                        Night Light toggle/temperature, and GNOME Display settings shortcut
  3. mouse            - Live GNOME mouse speed, accel profile, natural scroll, left-handed mode
                        with Cairo button diagram, XCursor theme & size (24/32/48) live preview
  4. default_programs - Real gio mime viewer & switcher for browser, file manager, text editor,
                        photo viewer, video player & audio player (Aero7 Suite + PotPlayer Linux)

Zero third-party pip dependencies (Python 3 stdlib + PyGObject GTK4 / Gio / Gdk / Cairo / Pango).
Full 5-language support (en, zh-CN, zh-TW, ja, ko) synced live to Aero7 GSettings.
"""

from __future__ import annotations

import configparser
import copy
import hashlib
import json
import math
import os
import re
import shutil
import struct
import subprocess
import sys
import threading
import time
import zlib
from pathlib import Path
from typing import Any, Callable, Mapping

import cairo
import gi

gi.require_version("Gtk", "4.0")
gi.require_version("Gdk", "4.0")
gi.require_version("Gio", "2.0")
gi.require_version("Pango", "1.0")
try:
    gi.require_version("GdkPixbuf", "2.0")
    from gi.repository import GdkPixbuf  # noqa: E402
except Exception:
    GdkPixbuf = None  # type: ignore[assignment]

from gi.repository import Gdk, Gio, GLib, Gtk, Pango  # noqa: E402

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from common.aero7_window import (  # noqa: E402
    Aero7DialogWindow,
    Aero7PropertySheetDialog,
    BaseI18n,
    detect_theme_language,
    load_aero7_gsettings,
    make_color_icon,
    show_aero7_confirm_dialog,
    show_aero7_info_dialog,
    show_aero7_prompt_dialog,
)


# ---------------------------------------------------------------------------
# Constants: Sound Schemes/Events, Display Scaling, 15 Cursor Roles & MIME Groups
# ---------------------------------------------------------------------------

NO_SOUNDS_SCHEME_ID = "__none__"
SOUND_EXTS: tuple[str, ...] = (".wav", ".oga", ".ogg", ".flac")

BUILTIN_SOUND_SCHEMES: tuple[tuple[str, str], ...] = (
    (NO_SOUNDS_SCHEME_ID, "snd.scheme.none"),
    ("Aero7-Sounds", "snd.scheme.default"),
    ("Aero7-Sounds-Cityscape", "snd.scheme.cityscape"),
    ("Aero7-Sounds-Characters", "snd.scheme.characters"),
    ("Aero7-Sounds-Landscape", "snd.scheme.landscape"),
    ("Aero7-Sounds-Garden", "snd.scheme.garden"),
    ("Aero7-Sounds-Afternoon", "snd.scheme.afternoon"),
    ("Aero7-Sounds-Calligraphy", "snd.scheme.calligraphy"),
)
BUILTIN_SOUND_SCHEME_IDS: frozenset[str] = frozenset(sid for sid, _ in BUILTIN_SOUND_SCHEMES)
BUILTIN_SOUND_SCHEME_KEYS: dict[str, str] = dict(BUILTIN_SOUND_SCHEMES)

SOUND_EVENTS: list[tuple[str, str]] = [
    ("system-ready", "snd.ev.system_ready"),
    ("desktop-login", "snd.ev.desktop_login"),
    ("desktop-logout", "snd.ev.desktop_logout"),
    ("system-shutdown", "snd.ev.system_shutdown"),
    ("dialog-error", "snd.ev.dialog_error"),
    ("dialog-warning", "snd.ev.dialog_warning"),
    ("dialog-information", "snd.ev.dialog_information"),
    ("window-attention", "snd.ev.uac"),
    ("bell", "snd.ev.bell"),
    ("audio-volume-change", "snd.ev.volume_change"),
    ("device-added", "snd.ev.device_added"),
    ("device-removed", "snd.ev.device_removed"),
    ("trash-empty", "snd.ev.trash_empty"),
    ("message-new-instant", "snd.ev.message"),
    ("battery-low", "snd.ev.battery_low"),
    ("complete", "snd.ev.complete"),
    ("window-minimized", "snd.ev.minimize"),
    ("window-unminimized", "snd.ev.restore_up"),
    ("menu-click", "snd.ev.menu_command"),
]

TEXT_SCALE_PRESETS: list[tuple[float, str, str]] = [
    (1.00, "disp.scale_100", "disp.scale_100_desc"),
    (1.25, "disp.scale_125", "disp.scale_125_desc"),
    (1.50, "disp.scale_150", "disp.scale_150_desc"),
]

CURSOR_SIZES: tuple[int, ...] = (24, 32, 48)
DOUBLE_CLICK_MIN_MS = 180
DOUBLE_CLICK_MAX_MS = 900
CUSTOM_CURSOR_THEME_ID = "Aero7-Custom-Cursors"

CURSOR_PREVIEW_ROLES: list[tuple[str, str, tuple[str, ...], str]] = [
    ("default", "mouse.cur_normal", ("left_ptr", "default", "arrow"), "default"),
    ("pointer", "mouse.cur_link", ("hand2", "pointer", "hand1", "hand"), "pointer"),
    ("text", "mouse.cur_text", ("xterm", "text", "ibeam"), "text"),
    ("progress", "mouse.cur_bg", ("left_ptr_watch", "progress", "half-busy"), "progress"),
    ("wait", "mouse.cur_busy", ("watch", "wait"), "wait"),
    ("move", "mouse.cur_move", ("fleur", "move", "all-scroll"), "move"),
]

# Complete 15 Windows 7 Ultimate Pointer Roles (exact classic order & Freedesktop aliases)
# Each entry: (role_id, i18n_key, canonical_xcur, aliases, css_cursor_name)
CURSOR_ROLES_15: list[tuple[str, str, str, tuple[str, ...], str]] = [
    (
        "normal",
        "mouse.role.normal",
        "left_ptr",
        (
            "left_ptr",
            "default",
            "arrow",
            "top_left_arrow",
            "right_ptr",
            "left-arrow",
            "context-menu",
            "copy",
            "alias",
            "dnd-copy",
            "dnd-link",
            "dnd-move",
            "dnd-none",
        ),
        "default",
    ),
    (
        "help",
        "mouse.role.help",
        "help",
        ("help", "question_arrow", "whats_this", "left_ptr_help", "dnd-ask"),
        "help",
    ),
    (
        "working",
        "mouse.role.working",
        "left_ptr_watch",
        ("left_ptr_watch", "progress", "half-busy"),
        "progress",
    ),
    (
        "busy",
        "mouse.role.busy",
        "watch",
        ("watch", "wait", "progress_only", "clock"),
        "wait",
    ),
    (
        "precision",
        "mouse.role.precision",
        "crosshair",
        ("crosshair", "cross", "tcross", "plus", "cell"),
        "crosshair",
    ),
    (
        "text",
        "mouse.role.text",
        "xterm",
        ("xterm", "text", "ibeam"),
        "text",
    ),
    (
        "handwriting",
        "mouse.role.handwriting",
        "pencil",
        ("pencil", "draft_large", "draft_small", "pen"),
        "default",
    ),
    (
        "unavailable",
        "mouse.role.unavailable",
        "not-allowed",
        ("not-allowed", "crossed_circle", "no-drop", "forbidden", "circle", "dnd-no-drop"),
        "not-allowed",
    ),
    (
        "resize_v",
        "mouse.role.resize_v",
        "sb_v_double_arrow",
        (
            "sb_v_double_arrow",
            "ns-resize",
            "n-resize",
            "s-resize",
            "row-resize",
            "size_ver",
            "v_double_arrow",
            "double_arrow",
            "split_v",
            "top_side",
            "bottom_side",
        ),
        "ns-resize",
    ),
    (
        "resize_h",
        "mouse.role.resize_h",
        "sb_h_double_arrow",
        (
            "sb_h_double_arrow",
            "ew-resize",
            "e-resize",
            "w-resize",
            "col-resize",
            "size_hor",
            "h_double_arrow",
            "split_h",
            "left_side",
            "right_side",
        ),
        "ew-resize",
    ),
    (
        "resize_d1",
        "mouse.role.resize_d1",
        "nwse-resize",
        (
            "nwse-resize",
            "bd_double_arrow",
            "top_left_corner",
            "bottom_right_corner",
            "size_fdiag",
            "nw-resize",
            "se-resize",
        ),
        "nwse-resize",
    ),
    (
        "resize_d2",
        "mouse.role.resize_d2",
        "nesw-resize",
        (
            "nesw-resize",
            "fd_double_arrow",
            "top_right_corner",
            "bottom_left_corner",
            "size_bdiag",
            "ne-resize",
            "sw-resize",
        ),
        "nesw-resize",
    ),
    (
        "move",
        "mouse.role.move",
        "fleur",
        ("fleur", "move", "all-scroll", "all-resize", "size_all"),
        "move",
    ),
    (
        "alternate",
        "mouse.role.alternate",
        "up_arrow",
        ("up_arrow", "center_ptr", "up-arrow"),
        "default",
    ),
    (
        "link",
        "mouse.role.link",
        "hand2",
        ("hand2", "pointer", "hand", "hand1", "pointing_hand", "openhand", "grab", "grabbing", "closedhand"),
        "pointer",
    ),
]
CURSOR_ROLES_15_BY_ID: dict[str, tuple[str, str, str, tuple[str, ...], str]] = {
    item[0]: item for item in CURSOR_ROLES_15
}

ACCEL_PROFILES: tuple[tuple[str, str], ...] = (
    ("default", "mouse.accel_default"),
    ("adaptive", "mouse.accel_adaptive"),
    ("flat", "mouse.accel_flat"),
)

DEFAULT_APP_CATEGORIES: list[dict[str, Any]] = [
    {
        "id": "browser",
        "title_key": "defp.cat.browser",
        "desc_key": "defp.cat.browser_desc",
        "icon": "web-browser",
        "fallback": "web-browser",
        "probe_mime": "x-scheme-handler/http",
        "apply_mimes": ("x-scheme-handler/http", "x-scheme-handler/https", "text/html"),
        "preferred": (
            "org.mozilla.firefox.desktop",
            "firefox.desktop",
            "google-chrome.desktop",
            "chromium-browser.desktop",
            "org.gnome.Epiphany.desktop",
        ),
    },
    {
        "id": "file_manager",
        "title_key": "defp.cat.files",
        "desc_key": "defp.cat.files_desc",
        "icon": "system-file-manager",
        "fallback": "folder",
        "probe_mime": "inode/directory",
        "apply_mimes": ("inode/directory", "x-scheme-handler/trash"),
        "preferred": (
            "org.aero7.Explorer.desktop",
            "org.gnome.Nautilus.desktop",
        ),
    },
    {
        "id": "text_editor",
        "title_key": "defp.cat.editor",
        "desc_key": "defp.cat.editor_desc",
        "icon": "org.gnome.TextEditor",
        "fallback": "text-x-generic",
        "probe_mime": "text/plain",
        "apply_mimes": ("text/plain",),
        "preferred": (
            "org.aero7.Notepad.desktop",
            "org.gnome.TextEditor.desktop",
            "org.gnome.gedit.desktop",
        ),
    },
    {
        "id": "photo_viewer",
        "title_key": "defp.cat.photos",
        "desc_key": "defp.cat.photos_desc",
        "icon": "aero7-photoviewer",
        "fallback": "image-x-generic",
        "probe_mime": "image/png",
        "apply_mimes": (
            "image/png",
            "image/jpeg",
            "image/webp",
            "image/gif",
            "image/bmp",
            "image/svg+xml",
        ),
        "preferred": (
            "org.aero7.PhotoViewer.desktop",
            "org.gnome.Loupe.desktop",
            "org.gnome.eog.desktop",
        ),
    },
    {
        "id": "video_player",
        "title_key": "defp.cat.video",
        "desc_key": "defp.cat.video_desc",
        "icon": "video-x-generic",
        "fallback": "video-x-generic",
        "probe_mime": "video/mp4",
        "apply_mimes": (
            "video/mp4",
            "video/x-matroska",
            "video/webm",
            "video/x-msvideo",
            "video/quicktime",
            "video/x-flv",
            "video/mpeg",
            "video/mp2t",
            "video/ogg",
            "video/x-ms-wmv",
        ),
        "preferred": (
            "org.potplayer.Linux.desktop",
            "org.gnome.Totem.desktop",
            "org.gnome.Showtime.desktop",
            "vlc.desktop",
            "mpv.desktop",
        ),
    },
    {
        "id": "audio_player",
        "title_key": "defp.cat.audio",
        "desc_key": "defp.cat.audio_desc",
        "icon": "audio-x-generic",
        "fallback": "audio-x-generic",
        "probe_mime": "audio/mpeg",
        "apply_mimes": (
            "audio/mpeg",
            "audio/flac",
            "audio/x-flac",
            "audio/wav",
            "audio/x-wav",
            "audio/ogg",
            "audio/opus",
            "audio/aac",
            "audio/mp4",
        ),
        "preferred": (
            "org.potplayer.Linux.desktop",
            "org.gnome.Decibels.desktop",
            "org.gnome.Rhythmbox3.desktop",
            "vlc.desktop",
            "mpv.desktop",
        ),
    },
]

AERO7_COMPANIONS: tuple[tuple[str, str, str], ...] = (
    ("org.aero7.Explorer.desktop", "defp.comp.explorer", "file_manager"),
    ("org.aero7.PhotoViewer.desktop", "defp.comp.photoviewer", "photo_viewer"),
    ("org.aero7.Notepad.desktop", "defp.comp.notepad", "text_editor"),
    ("org.potplayer.Linux.desktop", "defp.comp.potplayer", "video_player"),
)


# ---------------------------------------------------------------------------
# 5-Language Localization Dictionary (Validated by preflight.py --strict-i18n)
# ---------------------------------------------------------------------------

HW_STRINGS: dict[str, dict[str, str]] = {
    "en": {
        # --- Sound Page ---
        "snd.title": "Sound",
        "snd.subtitle": "Adjust output and input volume, switch default audio devices, and customize Aero7 system event sounds.",
        "snd.sec_output": "Playback (Output Device)",
        "snd.sec_input": "Recording (Input Device)",
        "snd.sec_scheme": "Sound Scheme & Event Sounds",
        "snd.sec_events": "Program Events Preview",
        "snd.backend_fmt": "Audio engine: {backend}",
        "snd.backend_unavailable": "Neither wpctl (PipeWire) nor pactl (PulseAudio) responded. Volume and device controls are currently read-only.",
        "snd.device_label": "Default device:",
        "snd.volume_label": "Volume:",
        "snd.mute_label": "Mute:",
        "snd.muted": "Muted",
        "snd.unmuted": "Active",
        "snd.no_devices": "No audio devices detected",
        "snd.test_tone": "Test",
        "snd.event_sounds": "Enable Windows / GNOME system event sounds",
        "snd.input_feedback": "Enable UI click and input feedback sounds",
        "snd.scheme_label": "Sound scheme:",
        "snd.use_aero7": "Use Aero7-Sounds",
        "snd.aero7_installed": "Aero7-Sounds installed ({n} event sounds)",
        "snd.aero7_missing": "Aero7-Sounds not installed (using system sound theme)",
        "snd.gsettings_missing": "GNOME sound schema (org.gnome.desktop.sound) is unavailable.",
        "snd.events_hint": "Click Test to preview any system event sound from the active sound scheme.",
        "snd.file_ready": "Ready",
        "snd.file_fallback": "System fallback",
        "snd.btn_test": "Test",
        "snd.btn_gnome": "Open GNOME Sound Settings...",
        "snd.notice_device_set": "Default audio device switched to \"{name}\".",
        "snd.notice_scheme_set": "Sound scheme switched to \"{name}\".",
        "snd.notice_player_missing": "Neither canberra-gtk-play nor paplay is installed to preview sounds.",
        "snd.notice_event_missing": "No audio file found for event \"{ev}\" in the selected sound scheme.",
        "snd.ev.system_ready": "Windows Startup Chime (System Ready)",
        "snd.ev.desktop_login": "Windows Logon",
        "snd.ev.desktop_logout": "Windows Logoff",
        "snd.ev.system_shutdown": "Windows Shutdown",
        "snd.ev.dialog_error": "Critical Stop (Error)",
        "snd.ev.dialog_warning": "Exclamation (Warning)",
        "snd.ev.dialog_information": "Asterisk (Information)",
        "snd.ev.bell": "Default Beep",
        "snd.ev.volume_change": "Volume Adjust Feedback",
        "snd.ev.device_added": "Device Connect",
        "snd.ev.device_removed": "Device Disconnect",
        "snd.ev.trash_empty": "Empty Recycle Bin",
        "snd.ev.message": "Notification / Instant Message",
        "snd.ev.battery_low": "Low Battery Alarm",
        "snd.ev.complete": "Task Complete",
        "snd.ev.uac": "Windows User Account Control",
        "snd.ev.minimize": "Minimize",
        "snd.ev.restore_up": "Restore Up",
        "snd.ev.menu_command": "Menu Command",
        "snd.back_personalization": "← Back to Personalization",
        "snd.scheme.none": "No Sounds",
        "snd.scheme.default": "Windows Default",
        "snd.scheme.cityscape": "Cityscape",
        "snd.scheme.characters": "Characters",
        "snd.scheme.landscape": "Landscape",
        "snd.scheme.garden": "Garden",
        "snd.scheme.afternoon": "Afternoon",
        "snd.scheme.calligraphy": "Calligraphy",
        "snd.scheme_tag_custom": "Custom",
        "snd.scheme_tag_modified": "modified",
        "snd.schemes_installed_fmt": "{n} Aero7 schemes ready",
        "snd.btn_save_as": "Save As...",
        "snd.btn_delete": "Delete",
        "snd.btn_delete_plain": "Delete",
        "snd.play_startup_sound": "Play Windows Startup sound",
        "snd.selected_sound_label": "Sounds:",
        "snd.sound_none": "(None)",
        "snd.file_custom": "Custom",
        "snd.file_none": "None",
        "snd.btn_test_accel": "Test",
        "snd.btn_browse": "Browse...",
        "snd.btn_restore_event": "Restore Default",
        "snd.browse_dlg_title": "Browse for Sound File",
        "snd.browse_filter_audio": "Audio Files (*.wav, *.oga, *.ogg, *.flac)",
        "snd.browse_filter_all": "All Files",
        "snd.save_as_title": "Save Scheme As",
        "snd.save_as_prompt": "Save this sound scheme as:",
        "snd.save_as_default_name": "My Sound Scheme",
        "snd.delete_title": "Confirm Scheme Delete",
        "snd.delete_msg": "Are you sure you want to delete the sound scheme \"{name}\"?",
        "snd.notice_startup_on": "Windows Startup sound enabled for login.",
        "snd.notice_startup_off": "Windows Startup sound disabled.",
        "snd.notice_event_bound": "Assigned \"{name}\" to event \"{ev}\".",
        "snd.notice_event_restored": "Restored default sound for event \"{ev}\".",
        "snd.notice_scheme_saved": "Saved custom sound scheme \"{name}\".",
        "snd.notice_scheme_deleted": "Deleted custom sound scheme \"{name}\".",
        # --- Display Page ---
        "disp.title": "Display",
        "disp.subtitle": "View connected monitors, resolution and scaling details, adjust text size, and configure Night Light.",
        "disp.sec_monitors": "Connected Displays & Resolution",
        "disp.sec_scaling": "Make it easier to read what's on your screen (Text Scaling)",
        "disp.sec_nightlight": "Night Light (Blue Light Filter)",
        "disp.sec_actions": "System Display Configuration",
        "disp.primary_badge": "Primary",
        "disp.session_fmt": "Session: {session}  •  Displays: {count}",
        "disp.fractional_on": "Fractional scaling: Enabled",
        "disp.fractional_off": "Fractional scaling: Standard integer",
        "disp.enable_fractional_chk": "Enable native Wayland fractional scaling (125% / 150% system-wide DPI, recommended)",
        "disp.notice_fractional_toggled": "Wayland fractional scaling updated (re-login if 125% / 150% is not yet listed).",
        "disp.no_monitors": "No monitor information was reported by GDK.",
        "disp.resolution": "Resolution:",
        "disp.logical_fmt": "{phys_w} × {phys_h}  (Logical {log_w} × {log_h})",
        "disp.scale": "Display scale:",
        "disp.refresh": "Refresh rate:",
        "disp.position": "Position:",
        "disp.physical": "Physical size:",
        "disp.unknown": "Unknown",
        "disp.scale_100": "Smaller - 100% (default)",
        "disp.scale_100_desc": "Standard crisp desktop text size for 1080p and native DPI monitors.",
        "disp.scale_125": "Medium - 125%",
        "disp.scale_125_desc": "Recommended comfortable readability on 2K (2560×1440) displays.",
        "disp.scale_150": "Larger - 150%",
        "disp.scale_150_desc": "Larger interface text for high-DPI screens or distant viewing.",
        "disp.scale_custom_label": "Fine-tune text scaling factor:",
        "disp.scale_reset": "Reset 100%",
        "disp.scale_preview_title": "Text size preview:",
        "disp.scale_preview_sample": "Aero7 Glass Ultimate — The quick brown fox jumps over 1234567890.",
        "disp.nl_enable": "Enable Night Light (warmer display colors at night)",
        "disp.nl_temp": "Color temperature:",
        "disp.nl_temp_fmt": "{k} K",
        "disp.nl_warm": "Warmer",
        "disp.nl_neutral": "Neutral",
        "disp.nl_auto": "Schedule automatically (Sunset to Sunrise)",
        "disp.nl_unavailable": "Night Light schema (org.gnome.settings-daemon.plugins.color) was not found.",
        "disp.btn_gnome": "Open GNOME Display Settings (Resolution & Layout)...",
        "disp.btn_personalization": "Window Color & Aero7 Glass...",
        # --- Mouse & Pointers Page ---
        "mouse.title": "Mouse & Pointers",
        "mouse.subtitle": "Configure pointer speed, scrolling direction, primary button layout, and Aero7 cursor theme and size.",
        "mouse.sec_motion": "Pointer Speed & Scrolling",
        "mouse.sec_buttons": "Button Configuration",
        "mouse.sec_cursors": "Cursor Theme & Size",
        "mouse.sec_preview": "Pointer Scheme Live Preview",
        "mouse.speed_label": "Pointer speed:",
        "mouse.slow": "Slow",
        "mouse.fast": "Fast",
        "mouse.speed_reset": "Default",
        "mouse.accel_label": "Acceleration profile:",
        "mouse.accel_default": "System Default",
        "mouse.accel_adaptive": "Adaptive (Enhanced Pointer Precision)",
        "mouse.accel_flat": "Flat (Raw 1:1 linear input)",
        "mouse.natural_scroll": "Natural scrolling (content tracks wheel direction)",
        "mouse.left_handed": "Switch primary and secondary buttons (Left-handed mode)",
        "mouse.left_handed_hint": "Select this option to make the right button the primary click button.",
        "mouse.primary_left": "Primary: Left Button",
        "mouse.primary_right": "Primary: Right Button",
        "mouse.theme_label": "Cursor scheme:",
        "mouse.size_label": "Cursor size:",
        "mouse.size_24": "24 px (Standard)",
        "mouse.size_32": "32 px (Aero7 Default)",
        "mouse.size_48": "48 px (Large)",
        "mouse.size_current_fmt": "Active: {px} px",
        "mouse.use_aero7": "Use Aero7-Cursors",
        "mouse.preview_hint": "Showing rendered pointers from the selected scheme at {px} px. Hover any tile to test live.",
        "mouse.cur_normal": "Normal Select",
        "mouse.cur_link": "Link Select",
        "mouse.cur_text": "Text Select",
        "mouse.cur_bg": "Working",
        "mouse.cur_busy": "Busy",
        "mouse.cur_move": "Move",
        "mouse.schema_missing": "GNOME mouse schema (org.gnome.desktop.peripherals.mouse) was not found.",
        "mouse.notice_theme_set": "Cursor scheme switched to \"{name}\" ({px} px).",
        "mouse.btn_gnome": "Open GNOME Mouse & Touchpad Settings...",
        "mouse.open_classic_dialog": "Open Classic \"Mouse Properties\" Window...",
        "mouse.open_pointers_link": "Change mouse pointers...",
        "mouse.role.normal": "Normal Select",
        "mouse.role.help": "Help Select",
        "mouse.role.working": "Working in Background",
        "mouse.role.busy": "Busy",
        "mouse.role.precision": "Precision Select",
        "mouse.role.text": "Text Select",
        "mouse.role.handwriting": "Handwriting",
        "mouse.role.unavailable": "Unavailable",
        "mouse.role.resize_v": "Vertical Resize",
        "mouse.role.resize_h": "Horizontal Resize",
        "mouse.role.resize_d1": "Diagonal Resize 1",
        "mouse.role.resize_d2": "Diagonal Resize 2",
        "mouse.role.move": "Move",
        "mouse.role.alternate": "Alternate Select",
        "mouse.role.link": "Link Select",
        "mouse.dlg.title": "Mouse Properties",
        "mouse.dlg.tab_buttons": "Buttons",
        "mouse.dlg.tab_pointers": "Pointers",
        "mouse.dlg.tab_pointer_options": "Pointer Options",
        "mouse.dlg.tab_wheel": "Wheel",
        "mouse.dlg.ok": "OK",
        "mouse.dlg.cancel": "Cancel",
        "mouse.dlg.apply": "Apply",
        "mouse.dlg.grp_btn_cfg": "Button configuration",
        "mouse.dlg.switch_buttons": "Switch primary and secondary buttons",
        "mouse.dlg.switch_buttons_desc": "Select this check box to make the button on the right the one you use for primary functions such as selecting and dragging.",
        "mouse.dlg.grp_dblclick": "Double-click speed",
        "mouse.dlg.dblclick_desc": "Double-click the folder to test your setting. If the folder does not open or close, try using a slower setting.",
        "mouse.dlg.dblclick_speed": "Speed:",
        "mouse.dlg.grp_clicklock": "ClickLock",
        "mouse.dlg.clicklock": "Turn on ClickLock",
        "mouse.dlg.clicklock_desc": "Enables you to highlight or drag without holding down the mouse button. To set, briefly press the mouse button. To release, click the mouse button again.",
        "mouse.dlg.grp_scheme": "Scheme",
        "mouse.dlg.scheme_aero7_system": "Windows Aero (system scheme)",
        "mouse.dlg.btn_save_as": "Save As...",
        "mouse.dlg.btn_delete": "Delete",
        "mouse.dlg.customize_label": "Customize:",
        "mouse.dlg.enable_shadow": "Enable pointer shadow",
        "mouse.dlg.allow_theme_cursors": "Allow themes to change mouse pointers",
        "mouse.dlg.btn_use_default": "Use Default",
        "mouse.dlg.btn_browse": "Browse...",
        "mouse.dlg.browse_title": "Browse Cursor File",
        "mouse.dlg.browse_filter_cursors": "Cursors & Images (*.cur, *.png, *.ico, XCursor)",
        "mouse.dlg.browse_invalid": "Could not load \"{name}\" as a valid XCursor, .cur, or image cursor file.",
        "mouse.dlg.save_scheme_title": "Save Scheme",
        "mouse.dlg.save_scheme_prompt": "Save this cursor scheme as:",
        "mouse.dlg.save_default_name": "My Pointer Scheme",
        "mouse.dlg.del_scheme_title": "Delete Scheme",
        "mouse.dlg.del_scheme_msg": "Are you sure you want to delete the cursor scheme \"{name}\"?",
        "mouse.dlg.grp_motion": "Motion",
        "mouse.dlg.select_speed": "Select a pointer speed:",
        "mouse.dlg.enhance_precision": "Enhance pointer precision",
        "mouse.dlg.grp_snap_to": "Snap To",
        "mouse.dlg.snap_to_default": "Automatically move pointer to the default button in a dialog box",
        "mouse.dlg.grp_visibility": "Visibility",
        "mouse.dlg.display_trails": "Display pointer trails",
        "mouse.dlg.short": "Short",
        "mouse.dlg.long": "Long",
        "mouse.dlg.hide_typing": "Hide pointer while typing",
        "mouse.dlg.locate_pointer": "Show location of pointer when I press the CTRL key",
        "mouse.dlg.grp_vscroll": "Vertical Scrolling",
        "mouse.dlg.vscroll_desc": "Roll the wheel one notch to scroll:",
        "mouse.dlg.vscroll_lines": "The following number of lines at a time:",
        "mouse.dlg.vscroll_screen": "One screen at a time",
        "mouse.dlg.grp_hscroll": "Horizontal Scrolling",
        "mouse.dlg.hscroll_desc": "Tilt the wheel to scroll the following number of characters at a time:",
        "mouse.dlg.notice_applied": "Mouse Properties settings applied.",
        # --- Default Programs Page ---
        "defp.title": "Default Programs",
        "defp.subtitle": "Choose the default applications used to open web links, folders, text files, photos, videos, and music via gio mime.",
        "defp.sec_apps": "Set Default Applications by Category",
        "defp.sec_companions": "Aero7 Suite & Companion Media Player Status",
        "defp.cat.browser": "Web Browser",
        "defp.cat.browser_desc": "HTTP / HTTPS links and HTML web pages",
        "defp.cat.files": "File Manager",
        "defp.cat.files_desc": "Folders (inode/directory) and Recycle Bin",
        "defp.cat.editor": "Text Editor",
        "defp.cat.editor_desc": "Plain text documents (text/plain)",
        "defp.cat.photos": "Photo Viewer",
        "defp.cat.photos_desc": "PNG, JPEG, WebP, GIF, BMP, and SVG images",
        "defp.cat.video": "Video Player",
        "defp.cat.video_desc": "MP4, MKV, WebM, AVI, MOV, and WMV videos",
        "defp.cat.audio": "Music & Audio Player",
        "defp.cat.audio_desc": "MP3, FLAC, WAV, OGG, Opus, and AAC audio",
        "defp.none_set": "Not configured",
        "defp.no_candidates": "No registered applications found",
        "defp.mime_count_fmt": "{n} file types",
        "defp.comp.explorer": "Aero7 Explorer",
        "defp.comp.photoviewer": "Aero7 Photo Viewer",
        "defp.comp.notepad": "Aero7 Notepad",
        "defp.comp.potplayer": "PotPlayer Linux",
        "defp.status_installed": "Installed",
        "defp.status_not_installed": "Not installed",
        "defp.btn_restore_aero7": "Restore Aero7 Suite Defaults",
        "defp.btn_set_potplayer": "Set PotPlayer as Default Media Player",
        "defp.btn_gnome": "Open GNOME Default Apps...",
        "defp.notice_applied": "Default {category} set to \"{app}\" ({n} MIME types updated).",
        "defp.notice_failed": "Failed to update default {category} via gio mime.",
        "defp.notice_aero7_restored": "Restored Aero7 Suite default associations ({n} categories updated).",
        "defp.notice_aero7_none": "No installed Aero7 desktop entries were found to apply.",
        "defp.notice_potplayer_set": "PotPlayer Linux is now the default Video and Audio player.",
        "defp.notice_potplayer_missing": "PotPlayer Linux (org.potplayer.Linux.desktop) is not installed.",
        # --- M10.3 / M10.4 Win7 4-Tab Sound Dialog & De-Cardified Hardware Pages ---
        "snd.dlg.title": "Sound",
        "snd.dlg.tab_playback": "Playback",
        "snd.dlg.tab_recording": "Recording",
        "snd.dlg.tab_sounds": "Sounds",
        "snd.dlg.tab_communications": "Communications",
        "snd.dlg.playback_desc": "Select a playback device below to modify its settings:",
        "snd.dlg.recording_desc": "Select a recording device below to modify its settings:",
        "snd.dlg.dev_default": "Default Device",
        "snd.dlg.dev_ready": "Ready",
        "snd.dlg.dev_muted_tag": "(Muted)",
        "snd.dlg.speakers_generic": "Speakers",
        "snd.dlg.mic_generic": "Microphone",
        "snd.dlg.btn_configure": "Configure",
        "snd.dlg.btn_set_default": "Set Default",
        "snd.dlg.btn_properties": "Properties",
        "snd.dlg.dev_props_title": "{name} Properties",
        "snd.dlg.dev_props_levels": "Levels",
        "snd.dlg.dev_props_general": "General",
        "snd.dlg.dev_props_device": "Device:",
        "snd.dlg.dev_props_status": "Status:",
        "snd.dlg.dev_props_engine": "Audio Engine:",
        "snd.dlg.dev_props_test": "Test Sound",
        "snd.dlg.sounds_intro": "A sound scheme is a set of sounds applied to events in Windows and programs. You can select an existing scheme or save one you have modified.",
        "snd.dlg.sounds_change_hint": "To change sounds, click a program event in the following list and then select a sound to apply. You can save the changes as a new sound scheme.",
        "snd.dlg.scheme_accel": "Sound Scheme:",
        "snd.dlg.btn_save_as_accel": "Save As...",
        "snd.dlg.btn_delete_accel": "Delete",
        "snd.dlg.play_startup_accel": "Play Windows Startup sound",
        "snd.dlg.events_accel": "Program Events:",
        "snd.dlg.tree_root_windows": "Windows",
        "snd.dlg.sounds_file_accel": "Sounds:",
        "snd.dlg.btn_test_t": "Test",
        "snd.dlg.btn_browse_b": "Browse...",
        "snd.dlg.comm_intro": "Windows can automatically adjust the volume of different sounds when you are using your PC to place or receive telephone calls.",
        "snd.dlg.comm_prompt": "When Windows detects communications activity:",
        "snd.dlg.comm_mute": "Mute all other sounds",
        "snd.dlg.comm_reduce_80": "Reduce the volume of other sounds by 80%",
        "snd.dlg.comm_reduce_50": "Reduce the volume of other sounds by 50%",
        "snd.dlg.comm_none": "Do nothing",
        "snd.dlg.notice_applied": "Sound settings applied.",
        "snd.dlg.notice_configure_tested": "Played stereo test tone on \"{name}\".",
        "snd.hub.manage_devices": "Manage audio devices",
        "snd.hub.manage_devices_desc": "Configure speakers, headphones, microphones, and default playback or recording devices.",
        "snd.hub.change_sounds": "Change system sounds",
        "snd.hub.change_sounds_desc": "Choose a Windows 7 sound scheme, customize individual program events, and toggle the Windows Startup chime.",
        "snd.hub.adjust_volume": "Adjust system volume",
        "snd.hub.adjust_volume_desc": "Adjust output/input device levels, preview test tones, or configure communications attenuation.",
        "snd.hub.quick_summary": "Live Audio Summary & Quick Sound Scheme",
        "snd.hub.customize_events_link": "Customize event sounds...",
        "snd.hub.recording_link": "Recording devices...",
        "snd.hub.comm_link": "Communications...",
        "disp.win7_heading": "Make it easier to read what's on your screen",
        "disp.win7_intro": "You can change the size of text and other items on your screen by choosing one of these options.",
        "disp.preview_label": "Preview",
        "disp.btn_apply": "Apply",
        "disp.notice_scale_applied": "Display text scaling set to {pct}%.",
        "disp.sidebar_resolution": "Adjust resolution",
        "disp.sidebar_settings": "Change display settings",
        "disp.custom_dpi_link": "Set custom text size (DPI)",
        "mouse.hub.props_title": "Change mouse settings",
        "mouse.hub.props_desc": "Open the classic 4-tab Mouse Properties window to configure buttons, double-click speed, pointers, motion, and wheel.",
        "mouse.hub.pointers_title": "Change how the mouse pointer looks",
        "mouse.hub.pointers_desc": "Choose a Windows Aero pointer scheme, browse custom .cur or XCursor files, and toggle pointer shadow.",
        "mouse.hub.wheel_title": "Change pointer motion and wheel scrolling",
        "mouse.hub.wheel_desc": "Adjust pointer speed, enhanced precision, Ctrl pointer locator, and vertical or horizontal wheel scrolling.",
        "mouse.hub.quick_sec": "Quick Mouse & Cursor Summary",
        "defp.win7_heading": "Choose the programs that Windows uses by default",
        "defp.entry_set_default": "Set your default programs",
        "defp.entry_set_default_desc": "Make a program the default for all file types and protocols it can open.",
        "defp.entry_assoc": "Associate a file type or protocol with a program",
        "defp.entry_assoc_desc": "Make a file type or protocol (such as .mp3 or http://) always open in a specific program.",
        "defp.entry_aero7": "Restore Aero7 Suite default programs",
        "defp.entry_aero7_desc": "Assign Aero7 Explorer, Notepad, and Photo Viewer as default handlers for folders, text files, and images.",
        "defp.entry_access": "Set program access and computer defaults",
        "defp.entry_access_desc": "Control access to media and desktop default apps (supports PotPlayer Linux and GNOME Default Apps).",
        "defp.col_category": "Category",
        "defp.col_current": "Current Default Program",
    },
    "zh-CN": {
        # --- Sound Page ---
        "snd.title": "声音",
        "snd.subtitle": "调节系统输出与输入音量、切换默认音频设备，并管理 Aero7 系统事件音效方案与试听。",
        "snd.sec_output": "播放（输出设备）",
        "snd.sec_input": "录制（输入设备）",
        "snd.sec_scheme": "声音方案与事件音效",
        "snd.sec_events": "程序事件音效试听",
        "snd.backend_fmt": "音频引擎：{backend}",
        "snd.backend_unavailable": "未检测到可用的 wpctl（PipeWire）或 pactl（PulseAudio）服务，音量与设备控制当前为只读状态。",
        "snd.device_label": "默认设备：",
        "snd.volume_label": "音量：",
        "snd.mute_label": "静音：",
        "snd.muted": "已静音",
        "snd.unmuted": "正常",
        "snd.no_devices": "未检测到音频设备",
        "snd.test_tone": "试音",
        "snd.event_sounds": "启用系统事件音效（登录、提示、错误等）",
        "snd.input_feedback": "启用界面点击与输入反馈音效",
        "snd.scheme_label": "声音方案：",
        "snd.use_aero7": "启用 Aero7-Sounds",
        "snd.aero7_installed": "Aero7-Sounds 已安装（含 {n} 个事件音效）",
        "snd.aero7_missing": "未检测到 Aero7-Sounds（当前使用系统默认音效主题）",
        "snd.gsettings_missing": "未找到 GNOME 声音配置架构（org.gnome.desktop.sound）。",
        "snd.events_hint": "点击“试听”即可播放当前声音方案中对应的系统事件音效。",
        "snd.file_ready": "已就绪",
        "snd.file_fallback": "系统回退",
        "snd.btn_test": "试听",
        "snd.btn_gnome": "打开 GNOME 声音设置...",
        "snd.notice_device_set": "默认音频设备已切换为“{name}”。",
        "snd.notice_scheme_set": "声音方案已切换为“{name}”。",
        "snd.notice_player_missing": "当前系统未安装 canberra-gtk-play 或 paplay，无法试听音效。",
        "snd.notice_event_missing": "在所选声音方案中未找到事件“{ev}”对应的音效文件。",
        "snd.ev.system_ready": "Windows 开机启动和弦（System Ready）",
        "snd.ev.desktop_login": "Windows 登录音效",
        "snd.ev.desktop_logout": "Windows 注销音效",
        "snd.ev.system_shutdown": "Windows 关机音效",
        "snd.ev.dialog_error": "关键性停止（错误提示）",
        "snd.ev.dialog_warning": "感叹号（警告提示）",
        "snd.ev.dialog_information": "星号（系统信息）",
        "snd.ev.bell": "默认响声",
        "snd.ev.volume_change": "音量调节提示音",
        "snd.ev.device_added": "设备连接",
        "snd.ev.device_removed": "设备断开连接",
        "snd.ev.trash_empty": "清空回收站",
        "snd.ev.message": "系统通知 / 即时消息",
        "snd.ev.battery_low": "电池电量不足警报",
        "snd.ev.complete": "任务完成提示",
        "snd.ev.uac": "Windows 用户帐户控制",
        "snd.ev.minimize": "最小化",
        "snd.ev.restore_up": "向上还原",
        "snd.ev.menu_command": "菜单命令",
        "snd.back_personalization": "← 返回个性化",
        "snd.scheme.none": "无声",
        "snd.scheme.default": "Windows 默认",
        "snd.scheme.cityscape": "城市风光",
        "snd.scheme.characters": "人物",
        "snd.scheme.landscape": "风景",
        "snd.scheme.garden": "花园",
        "snd.scheme.afternoon": "午后",
        "snd.scheme.calligraphy": "书法",
        "snd.scheme_tag_custom": "自定义",
        "snd.scheme_tag_modified": "已修改",
        "snd.schemes_installed_fmt": "已就绪 {n} 套 Aero7 音效方案",
        "snd.btn_save_as": "另存为(A)...",
        "snd.btn_delete": "删除(D)",
        "snd.btn_delete_plain": "删除",
        "snd.play_startup_sound": "播放 Windows 启动声音",
        "snd.selected_sound_label": "声音(O)：",
        "snd.sound_none": "(无)",
        "snd.file_custom": "自定义",
        "snd.file_none": "无声",
        "snd.btn_test_accel": "测试(T)",
        "snd.btn_browse": "浏览(B)...",
        "snd.btn_restore_event": "还原默认",
        "snd.browse_dlg_title": "浏览声音文件",
        "snd.browse_filter_audio": "音频文件 (*.wav, *.oga, *.ogg, *.flac)",
        "snd.browse_filter_all": "所有文件",
        "snd.save_as_title": "将方案另存为",
        "snd.save_as_prompt": "将此声音方案保存为：",
        "snd.save_as_default_name": "我的声音方案",
        "snd.delete_title": "确认删除方案",
        "snd.delete_msg": "确定要删除自定义声音方案“{name}”吗？",
        "snd.notice_startup_on": "已开启登录后播放 Windows 启动声音。",
        "snd.notice_startup_off": "已关闭 Windows 启动声音。",
        "snd.notice_event_bound": "已为事件“{ev}”绑定音频“{name}”。",
        "snd.notice_event_restored": "已还原事件“{ev}”的默认音效。",
        "snd.notice_scheme_saved": "已保存自定义声音方案“{name}”。",
        "snd.notice_scheme_deleted": "已删除自定义声音方案“{name}”。",
        # --- Display Page ---
        "disp.title": "显示",
        "disp.subtitle": "查看当前显示器分辨率与缩放信息，调整 GNOME 文本缩放比例、夜间模式并快速打开系统显示配置。",
        "disp.sec_monitors": "已连接的显示器与分辨率",
        "disp.sec_scaling": "更改文本、应用和其他项目的大小（文本缩放）",
        "disp.sec_nightlight": "夜间模式（护眼色温）",
        "disp.sec_actions": "系统显示配置",
        "disp.primary_badge": "主显示器",
        "disp.session_fmt": "显示会话：{session}  •  显示器数量：{count}",
        "disp.fractional_on": "分数缩放：已启用",
        "disp.fractional_off": "分数缩放：标准整数倍",
        "disp.enable_fractional_chk": "启用 Wayland 原生分数缩放（125% / 150% 全局 DPI 对齐，推荐）",
        "disp.notice_fractional_toggled": "已更新 Wayland 原生分数缩放开关（若 125% / 150% 未立即生效，注销重登后生效）。",
        "disp.no_monitors": "GDK 未返回显示器信息。",
        "disp.resolution": "分辨率：",
        "disp.logical_fmt": "{phys_w} × {phys_h}  （逻辑 {log_w} × {log_h}）",
        "disp.scale": "显示缩放：",
        "disp.refresh": "刷新率：",
        "disp.position": "屏幕坐标：",
        "disp.physical": "物理尺寸：",
        "disp.unknown": "未知",
        "disp.scale_100": "较小(S) - 100% (默认)",
        "disp.scale_100_desc": "适合 1080p 及原生标准 DPI 显示器的清晰文字比例。",
        "disp.scale_125": "中等(M) - 125%",
        "disp.scale_125_desc": "推荐用于 2K（2560×1440）高分辨率显示器的舒适阅读比例。",
        "disp.scale_150": "较大(L) - 150%",
        "disp.scale_150_desc": "适合高分屏或较远观看距离的更大界面字体。",
        "disp.scale_custom_label": "微调文本缩放比例：",
        "disp.scale_reset": "恢复 100%",
        "disp.scale_preview_title": "文字缩放实时预览：",
        "disp.scale_preview_sample": "Aero7 Glass Ultimate — 清晰锐利的桌面文字预览 1234567890。",
        "disp.nl_enable": "启用夜间模式（在夜间使用更柔和的暖色调）",
        "disp.nl_temp": "色温调节：",
        "disp.nl_temp_fmt": "{k} K",
        "disp.nl_warm": "更暖",
        "disp.nl_neutral": "标准",
        "disp.nl_auto": "按日落至日出自动调度",
        "disp.nl_unavailable": "未找到夜间模式配置架构（org.gnome.settings-daemon.plugins.color）。",
        "disp.btn_gnome": "打开 GNOME 系统显示设置（分辨率与多屏排列）...",
        "disp.btn_personalization": "窗口颜色与 Aero7 玻璃外观...",
        # --- Mouse & Pointers Page ---
        "mouse.title": "鼠标与指针",
        "mouse.subtitle": "实时调整 GNOME 鼠标指针速度、自然滚动、左手习惯，以及 Aero7 光标主题与尺寸预览。",
        "mouse.sec_motion": "指针移动速度与滚轮",
        "mouse.sec_buttons": "鼠标按键配置",
        "mouse.sec_cursors": "光标主题与尺寸",
        "mouse.sec_preview": "指针方案实时预览",
        "mouse.speed_label": "指针移动速度：",
        "mouse.slow": "慢",
        "mouse.fast": "快",
        "mouse.speed_reset": "默认",
        "mouse.accel_label": "指针加速模式：",
        "mouse.accel_default": "系统默认",
        "mouse.accel_adaptive": "自适应（提高指针精确度）",
        "mouse.accel_flat": "平坦（无加速 1:1 原始输入）",
        "mouse.natural_scroll": "启用自然滚动（内容随滚轮方向移动）",
        "mouse.left_handed": "切换主要和次要按钮（左手模式）",
        "mouse.left_handed_hint": "启用后将鼠标右键设为主要单击按钮，适合左手使用习惯。",
        "mouse.primary_left": "主键：鼠标左键",
        "mouse.primary_right": "主键：鼠标右键",
        "mouse.theme_label": "光标方案：",
        "mouse.size_label": "光标尺寸：",
        "mouse.size_24": "24 px（标准）",
        "mouse.size_32": "32 px（Aero7 默认）",
        "mouse.size_48": "48 px（大号）",
        "mouse.size_current_fmt": "当前：{px} px",
        "mouse.use_aero7": "使用 Aero7-Cursors",
        "mouse.preview_hint": "当前正按 {px} px 渲染所选光标方案的真实指针图形；将鼠标悬停在任意卡片上可即时体验。",
        "mouse.cur_normal": "正常选择",
        "mouse.cur_link": "链接选择",
        "mouse.cur_text": "文本选择",
        "mouse.cur_bg": "后台运行",
        "mouse.cur_busy": "忙",
        "mouse.cur_move": "移动",
        "mouse.schema_missing": "未找到 GNOME 鼠标配置架构（org.gnome.desktop.peripherals.mouse）。",
        "mouse.notice_theme_set": "光标方案已切换为“{name}”（{px} px）。",
        "mouse.btn_gnome": "打开 GNOME 鼠标和触摸板设置...",
        "mouse.open_classic_dialog": "打开经典「鼠标 属性」窗口...",
        "mouse.open_pointers_link": "更改鼠标指针...",
        "mouse.role.normal": "正常选择",
        "mouse.role.help": "帮助选择",
        "mouse.role.working": "后台运行",
        "mouse.role.busy": "忙",
        "mouse.role.precision": "精确选择",
        "mouse.role.text": "文本选择",
        "mouse.role.handwriting": "手写",
        "mouse.role.unavailable": "不可用",
        "mouse.role.resize_v": "垂直调整大小",
        "mouse.role.resize_h": "水平调整大小",
        "mouse.role.resize_d1": "沿对角线调整大小 1",
        "mouse.role.resize_d2": "沿对角线调整大小 2",
        "mouse.role.move": "移动",
        "mouse.role.alternate": "候选",
        "mouse.role.link": "链接选择",
        "mouse.dlg.title": "鼠标 属性",
        "mouse.dlg.tab_buttons": "鼠标键",
        "mouse.dlg.tab_pointers": "指针",
        "mouse.dlg.tab_pointer_options": "指针选项",
        "mouse.dlg.tab_wheel": "滑轮",
        "mouse.dlg.ok": "确定",
        "mouse.dlg.cancel": "取消",
        "mouse.dlg.apply": "应用(A)",
        "mouse.dlg.grp_btn_cfg": "鼠标键配置",
        "mouse.dlg.switch_buttons": "切换主要和次要的按钮(S)",
        "mouse.dlg.switch_buttons_desc": "选中此复选框，使右侧按钮成为用于选择和拖动等主要功能的按钮。",
        "mouse.dlg.grp_dblclick": "双击速度",
        "mouse.dlg.dblclick_desc": "双击该文件夹以测试您的设置。如果文件夹没有打开或关闭，请尝试使用较慢的设置。",
        "mouse.dlg.dblclick_speed": "速度(D)：",
        "mouse.dlg.grp_clicklock": "单击锁定",
        "mouse.dlg.clicklock": "启用单击锁定(T)",
        "mouse.dlg.clicklock_desc": "使您不必一直按着鼠标按钮就可以突出显示或拖动。要设置，请短暂按下鼠标按钮；要释放，请再次单击鼠标按钮。",
        "mouse.dlg.grp_scheme": "方案(S)",
        "mouse.dlg.scheme_aero7_system": "Windows Aero (系统方案)",
        "mouse.dlg.btn_save_as": "另存为(V)...",
        "mouse.dlg.btn_delete": "删除(D)",
        "mouse.dlg.customize_label": "自定义(C)：",
        "mouse.dlg.enable_shadow": "启用指针阴影(E)",
        "mouse.dlg.allow_theme_cursors": "允许主题更改鼠标指针(L)",
        "mouse.dlg.btn_use_default": "使用默认值(F)",
        "mouse.dlg.btn_browse": "浏览(B)...",
        "mouse.dlg.browse_title": "浏览光标文件",
        "mouse.dlg.browse_filter_cursors": "光标与图像文件 (*.cur, *.png, *.ico, XCursor)",
        "mouse.dlg.browse_invalid": "无法将“{name}”识别为有效的 XCursor、.cur 或图像光标文件。",
        "mouse.dlg.save_scheme_title": "保存方案",
        "mouse.dlg.save_scheme_prompt": "将此指针方案另存为：",
        "mouse.dlg.save_default_name": "我的指针方案",
        "mouse.dlg.del_scheme_title": "删除方案",
        "mouse.dlg.del_scheme_msg": "确定要删除自定义指针方案“{name}”吗？",
        "mouse.dlg.grp_motion": "移动",
        "mouse.dlg.select_speed": "选择指针移动速度(C)：",
        "mouse.dlg.enhance_precision": "提高指针精确度(E)",
        "mouse.dlg.grp_snap_to": "对齐",
        "mouse.dlg.snap_to_default": "自动将指针移动到对话框中的默认按钮(U)",
        "mouse.dlg.grp_visibility": "可见性",
        "mouse.dlg.display_trails": "显示指针轨迹(D)",
        "mouse.dlg.short": "短",
        "mouse.dlg.long": "长",
        "mouse.dlg.hide_typing": "在打字时隐藏指针(H)",
        "mouse.dlg.locate_pointer": "当按 CTRL 键时显示指针的位置(S)",
        "mouse.dlg.grp_vscroll": "垂直滚动",
        "mouse.dlg.vscroll_desc": "转动滑轮一个格齿以滚动：",
        "mouse.dlg.vscroll_lines": "一次滚动下列行数(N)：",
        "mouse.dlg.vscroll_screen": "一次滚动一个屏幕(O)",
        "mouse.dlg.grp_hscroll": "水平倾斜",
        "mouse.dlg.hscroll_desc": "倾斜滑轮一次滚动下列字符数(H)：",
        "mouse.dlg.notice_applied": "已应用鼠标属性设置。",
        # --- Default Programs Page ---
        "defp.title": "默认程序",
        "defp.subtitle": "基于 gio mime 查看与切换浏览器、文件管理器、文本编辑器、图片查看器、视频与音频播放器，全面兼容 Aero7 全家桶与 PotPlayer。",
        "defp.sec_apps": "按类别设置默认应用程序",
        "defp.sec_companions": "Aero7 全家桶与伴生播放器状态",
        "defp.cat.browser": "Web 浏览器",
        "defp.cat.browser_desc": "HTTP / HTTPS 网页链接与 HTML 文档",
        "defp.cat.files": "文件管理器",
        "defp.cat.files_desc": "文件夹（inode/directory）与回收站",
        "defp.cat.editor": "文本编辑器",
        "defp.cat.editor_desc": "纯文本文档（text/plain）",
        "defp.cat.photos": "图片查看器",
        "defp.cat.photos_desc": "PNG、JPEG、WebP、GIF、BMP、SVG 图像",
        "defp.cat.video": "视频播放器",
        "defp.cat.video_desc": "MP4、MKV、WebM、AVI、MOV、WMV 视频",
        "defp.cat.audio": "音乐与音频播放器",
        "defp.cat.audio_desc": "MP3、FLAC、WAV、OGG、Opus、AAC 音频",
        "defp.none_set": "未配置",
        "defp.no_candidates": "未找到已注册应用程序",
        "defp.mime_count_fmt": "关联 {n} 种类型",
        "defp.comp.explorer": "Aero7 文件资源管理器",
        "defp.comp.photoviewer": "Aero7 照片查看器",
        "defp.comp.notepad": "Aero7 记事本",
        "defp.comp.potplayer": "PotPlayer 播放器",
        "defp.status_installed": "已安装",
        "defp.status_not_installed": "未安装",
        "defp.btn_restore_aero7": "一键恢复 Aero7 全家桶默认关联",
        "defp.btn_set_potplayer": "将 PotPlayer 设为默认音视频播放器",
        "defp.btn_gnome": "打开 GNOME 默认应用设置...",
        "defp.notice_applied": "已将默认{category}设为“{app}”（已更新 {n} 项 MIME 关联）。",
        "defp.notice_failed": "通过 gio mime 更新默认{category}失败。",
        "defp.notice_aero7_restored": "已恢复 Aero7 全家桶默认关联（更新了 {n} 个类别）。",
        "defp.notice_aero7_none": "未检测到已安装的 Aero7 桌面应用项。",
        "defp.notice_potplayer_set": "已将 PotPlayer 设为默认视频与音频播放器。",
        "defp.notice_potplayer_missing": "当前未安装 PotPlayer（未找到 org.potplayer.Linux.desktop）。",
        # --- M10.3 / M10.4 Win7 4-Tab Sound Dialog & De-Cardified Hardware Pages ---
        "snd.dlg.title": "声音",
        "snd.dlg.tab_playback": "播放",
        "snd.dlg.tab_recording": "录制",
        "snd.dlg.tab_sounds": "声音",
        "snd.dlg.tab_communications": "通信",
        "snd.dlg.playback_desc": "选择以下播放设备来修改设置:",
        "snd.dlg.recording_desc": "选择以下录制设备来修改设置:",
        "snd.dlg.dev_default": "默认设备",
        "snd.dlg.dev_ready": "就绪",
        "snd.dlg.dev_muted_tag": "(已静音)",
        "snd.dlg.speakers_generic": "扬声器",
        "snd.dlg.mic_generic": "麦克风",
        "snd.dlg.btn_configure": "配置(C)",
        "snd.dlg.btn_set_default": "设为默认值(S)",
        "snd.dlg.btn_properties": "属性(P)",
        "snd.dlg.dev_props_title": "{name} 属性",
        "snd.dlg.dev_props_levels": "级别",
        "snd.dlg.dev_props_general": "常规",
        "snd.dlg.dev_props_device": "设备:",
        "snd.dlg.dev_props_status": "状态:",
        "snd.dlg.dev_props_engine": "音频引擎:",
        "snd.dlg.dev_props_test": "测试音",
        "snd.dlg.sounds_intro": "声音主题是应用于 Windows 和程序事件中的一组声音。您可以选择现有方案或保存修改后的方案。",
        "snd.dlg.sounds_change_hint": "要更改声音，请单击以下列表中的程序事件，然后选择要应用的声音。您可以将更改保存为新的声音方案。",
        "snd.dlg.scheme_accel": "声音方案(H):",
        "snd.dlg.btn_save_as_accel": "另存为(V)...",
        "snd.dlg.btn_delete_accel": "删除(D)",
        "snd.dlg.play_startup_accel": "播放 Windows 启动声音(P)",
        "snd.dlg.events_accel": "程序事件(E):",
        "snd.dlg.tree_root_windows": "Windows",
        "snd.dlg.sounds_file_accel": "声音(S):",
        "snd.dlg.btn_test_t": "测试(T)",
        "snd.dlg.btn_browse_b": "浏览(B)...",
        "snd.dlg.comm_intro": "当使用计算机拨打或接听电话时，Windows 可以自动调整不同声音的音量。",
        "snd.dlg.comm_prompt": "当 Windows 检测到通信活动时:",
        "snd.dlg.comm_mute": "将所有其他声音静音(M)",
        "snd.dlg.comm_reduce_80": "将其他声音的音量减小 80%(R)",
        "snd.dlg.comm_reduce_50": "将其他声音的音量减小 50%(E)",
        "snd.dlg.comm_none": "不执行任何操作(D)",
        "snd.dlg.notice_applied": "声音设置已应用。",
        "snd.dlg.notice_configure_tested": "已在“{name}”上播放立体声测试音。",
        "snd.hub.manage_devices": "管理音频设备",
        "snd.hub.manage_devices_desc": "配置扬声器、耳机、麦克风以及默认播放或录制设备。",
        "snd.hub.change_sounds": "更改系统声音",
        "snd.hub.change_sounds_desc": "选择 Windows 7 声音方案、自定义单个程序事件音效以及开关 Windows 启动声音。",
        "snd.hub.adjust_volume": "调整系统音量",
        "snd.hub.adjust_volume_desc": "调节输出/输入设备音量级别、试听测试音或配置通信音量衰减。",
        "snd.hub.quick_summary": "实时音频摘要与方案快速切换",
        "snd.hub.customize_events_link": "自定义事件音效...",
        "snd.hub.recording_link": "录制设备...",
        "snd.hub.comm_link": "通信设置...",
        "disp.win7_heading": "使阅读屏幕上的内容更容易",
        "disp.win7_intro": "通过选择其中一个选项，可以更改屏幕上的文本大小以及其他项。",
        "disp.preview_label": "预览",
        "disp.btn_apply": "应用(A)",
        "disp.notice_scale_applied": "显示文本缩放已应用为 {pct}%。",
        "disp.sidebar_resolution": "调整分辨率",
        "disp.sidebar_settings": "更改显示器设置",
        "disp.custom_dpi_link": "设置自定义文本大小(DPI)",
        "mouse.hub.props_title": "更改鼠标设置",
        "mouse.hub.props_desc": "打开经典 4 标签「鼠标 属性」弹窗，配置鼠标键、双击速度、指针方案、移动速度与滑轮。",
        "mouse.hub.pointers_title": "更改鼠标指针的外观",
        "mouse.hub.pointers_desc": "选择 Windows Aero 指针方案、为 15 项指针角色浏览自定义光标或开关指针阴影。",
        "mouse.hub.wheel_title": "更改指针移动选项与滑轮滚动",
        "mouse.hub.wheel_desc": "调节指针移动速度、提高精确度、按 Ctrl 显示指针位置以及垂直/水平滚轮行数。",
        "mouse.hub.quick_sec": "常用鼠标与光标快速调节",
        "defp.win7_heading": "选择 Windows 默认使用的程序",
        "defp.entry_set_default": "设置默认程序",
        "defp.entry_set_default_desc": "使程序成为可以打开所有文件类型和协议的默认程序。",
        "defp.entry_assoc": "将文件类型或协议与程序关联",
        "defp.entry_assoc_desc": "使文件类型或协议(如 .mp3 或 http://)始终在特定程序中打开。",
        "defp.entry_aero7": "恢复 Aero7 套件默认程序",
        "defp.entry_aero7_desc": "一键将 Aero7 资源管理器、记事本与照片查看器设为文件夹、文本文档与图片的默认程序。",
        "defp.entry_access": "设置程序访问和计算机的默认值",
        "defp.entry_access_desc": "控制对音视频与桌面默认程序的访问（支持一键联动 PotPlayer Linux 或 GNOME 默认应用）。",
        "defp.col_category": "类别",
        "defp.col_current": "当前默认程序",
    },
    "zh-TW": {
        # --- Sound Page ---
        "snd.title": "音效",
        "snd.subtitle": "調整系統輸出與輸入音量、切換預設音訊裝置，並自訂 Aero7 系統事件音效配置與試聽。",
        "snd.sec_output": "播放（輸出裝置）",
        "snd.sec_input": "錄製（輸入裝置）",
        "snd.sec_scheme": "音效配置與事件音效",
        "snd.sec_events": "程式事件音效試聽",
        "snd.backend_fmt": "音訊引擎：{backend}",
        "snd.backend_unavailable": "找不到可用的 wpctl（PipeWire）或 pactl（PulseAudio）服務，音量與裝置控制目前為唯讀狀態。",
        "snd.device_label": "預設裝置：",
        "snd.volume_label": "音量：",
        "snd.mute_label": "靜音：",
        "snd.muted": "已靜音",
        "snd.unmuted": "正常",
        "snd.no_devices": "未偵測到音訊裝置",
        "snd.test_tone": "測試",
        "snd.event_sounds": "啟用系統事件音效（登入、提示、錯誤等）",
        "snd.input_feedback": "啟用介面點按與輸入回饋音效",
        "snd.scheme_label": "音效配置：",
        "snd.use_aero7": "套用 Aero7-Sounds",
        "snd.aero7_installed": "已安裝 Aero7-Sounds（含 {n} 個事件音效）",
        "snd.aero7_missing": "未安裝 Aero7-Sounds（目前使用系統音效主題）",
        "snd.gsettings_missing": "找不到 GNOME 音效結構描述（org.gnome.desktop.sound）。",
        "snd.events_hint": "按一下「試聽」即可播放目前音效配置中對應的事件音效。",
        "snd.file_ready": "已就緒",
        "snd.file_fallback": "系統回退",
        "snd.btn_test": "試聽",
        "snd.btn_gnome": "開啟 GNOME 音效設定...",
        "snd.notice_device_set": "預設音訊裝置已切換為「{name}」。",
        "snd.notice_scheme_set": "音效配置已切換為「{name}」。",
        "snd.notice_player_missing": "系統未安裝 canberra-gtk-play 或 paplay，無法試聽音效。",
        "snd.notice_event_missing": "在所選音效配置中找不到事件「{ev}」的音效檔案。",
        "snd.ev.system_ready": "Windows 開機啟動音效（System Ready）",
        "snd.ev.desktop_login": "Windows 登入音效",
        "snd.ev.desktop_logout": "Windows 登出音效",
        "snd.ev.system_shutdown": "Windows 關機音效",
        "snd.ev.dialog_error": "重大停止（錯誤）",
        "snd.ev.dialog_warning": "驚嘆號（警告）",
        "snd.ev.dialog_information": "星號（資訊）",
        "snd.ev.bell": "預設嗶聲",
        "snd.ev.volume_change": "音量調整提示音",
        "snd.ev.device_added": "裝置連線",
        "snd.ev.device_removed": "裝置中斷連線",
        "snd.ev.trash_empty": "清理資源回收筒",
        "snd.ev.message": "系統通知 / 即時訊息",
        "snd.ev.battery_low": "低電量警示",
        "snd.ev.complete": "作業完成提示",
        "snd.ev.uac": "Windows 使用者帳戶控制",
        "snd.ev.minimize": "最小化",
        "snd.ev.restore_up": "向上還原",
        "snd.ev.menu_command": "功能表命令",
        "snd.back_personalization": "← 返回個人化",
        "snd.scheme.none": "無音效",
        "snd.scheme.default": "Windows 預設",
        "snd.scheme.cityscape": "都會",
        "snd.scheme.characters": "角色",
        "snd.scheme.landscape": "風景",
        "snd.scheme.garden": "花園",
        "snd.scheme.afternoon": "午後",
        "snd.scheme.calligraphy": "書法",
        "snd.scheme_tag_custom": "自訂",
        "snd.scheme_tag_modified": "已修改",
        "snd.schemes_installed_fmt": "已就緒 {n} 套 Aero7 音效配置",
        "snd.btn_save_as": "另存新檔(A)...",
        "snd.btn_delete": "刪除(D)",
        "snd.btn_delete_plain": "刪除",
        "snd.play_startup_sound": "播放 Windows 啟動音效",
        "snd.selected_sound_label": "音效(O)：",
        "snd.sound_none": "(無)",
        "snd.file_custom": "自訂",
        "snd.file_none": "無音效",
        "snd.btn_test_accel": "測試(T)",
        "snd.btn_browse": "瀏覽(B)...",
        "snd.btn_restore_event": "還原預設值",
        "snd.browse_dlg_title": "瀏覽音效檔案",
        "snd.browse_filter_audio": "音訊檔案 (*.wav, *.oga, *.ogg, *.flac)",
        "snd.browse_filter_all": "所有檔案",
        "snd.save_as_title": "另存配置",
        "snd.save_as_prompt": "將此音效配置儲存為：",
        "snd.save_as_default_name": "我的音效配置",
        "snd.delete_title": "確認刪除配置",
        "snd.delete_msg": "確定要刪除自訂音效配置「{name}」嗎？",
        "snd.notice_startup_on": "已開啟登入時播放 Windows 啟動音效。",
        "snd.notice_startup_off": "已關閉 Windows 啟動音效。",
        "snd.notice_event_bound": "已將「{name}」套用至事件「{ev}」。",
        "snd.notice_event_restored": "已還原事件「{ev}」的預設音效。",
        "snd.notice_scheme_saved": "已儲存自訂音效配置「{name}」。",
        "snd.notice_scheme_deleted": "已刪除自訂音效配置「{name}」。",
        # --- Display Page ---
        "disp.title": "顯示",
        "disp.subtitle": "檢視已連接顯示器的解析度與縮放資訊，調整 GNOME 文字縮放、夜燈模式並快速開啟系統顯示設定。",
        "disp.sec_monitors": "已連接的顯示器與解析度",
        "disp.sec_scaling": "讓螢幕上的內容更容易閱讀（文字縮放）",
        "disp.sec_nightlight": "夜燈模式（護眼色溫）",
        "disp.sec_actions": "系統顯示設定",
        "disp.primary_badge": "主要顯示器",
        "disp.session_fmt": "顯示工作階段：{session}  •  顯示器數量：{count}",
        "disp.fractional_on": "分數縮放：已啟用",
        "disp.fractional_off": "分數縮放：標準整數倍",
        "disp.enable_fractional_chk": "啟用 Wayland 原生分數縮放（125% / 150% 全域 DPI 對齊，建議）",
        "disp.notice_fractional_toggled": "已更新 Wayland 原生分數縮放開關（若 125% / 150% 尚未套用，登出重登後生效）。",
        "disp.no_monitors": "GDK 未回報顯示器資訊。",
        "disp.resolution": "解析度：",
        "disp.logical_fmt": "{phys_w} × {phys_h}  （邏輯 {log_w} × {log_h}）",
        "disp.scale": "顯示縮放：",
        "disp.refresh": "重新整理頻率：",
        "disp.position": "螢幕座標：",
        "disp.physical": "實體尺寸：",
        "disp.unknown": "未知",
        "disp.scale_100": "較小 - 100%（預設）",
        "disp.scale_100_desc": "適合 1080p 與原生標準 DPI 顯示器的清晰文字比例。",
        "disp.scale_125": "中等 - 125%",
        "disp.scale_125_desc": "建議用於 2K（2560×1440）顯示器的舒適閱讀比例。",
        "disp.scale_150": "較大 - 150%",
        "disp.scale_150_desc": "適合高解析度螢幕或較遠觀看距離的較大介面字體。",
        "disp.scale_custom_label": "微調文字縮放倍率：",
        "disp.scale_reset": "重設 100%",
        "disp.scale_preview_title": "文字縮放即時預覽：",
        "disp.scale_preview_sample": "Aero7 Glass Ultimate — 清晰銳利的桌面文字預覽 1234567890。",
        "disp.nl_enable": "啟用夜燈模式（夜間使用較柔和的暖色調）",
        "disp.nl_temp": "色溫調整：",
        "disp.nl_temp_fmt": "{k} K",
        "disp.nl_warm": "較暖",
        "disp.nl_neutral": "標準",
        "disp.nl_auto": "依日落至日出自動排程",
        "disp.nl_unavailable": "找不到夜燈模式結構描述（org.gnome.settings-daemon.plugins.color）。",
        "disp.btn_gnome": "開啟 GNOME 系統顯示設定（解析度與排列）...",
        "disp.btn_personalization": "視窗色彩與 Aero7 玻璃外觀...",
        # --- Mouse & Pointers Page ---
        "mouse.title": "滑鼠與指標",
        "mouse.subtitle": "即時調整 GNOME 滑鼠指標速度、自然捲動、左手模式，以及 Aero7 游標主題與尺寸預覽。",
        "mouse.sec_motion": "指標移動速度與捲動",
        "mouse.sec_buttons": "滑鼠按鈕設定",
        "mouse.sec_cursors": "指標主題與尺寸",
        "mouse.sec_preview": "指標配置即時預覽",
        "mouse.speed_label": "指標移動速度：",
        "mouse.slow": "慢",
        "mouse.fast": "快",
        "mouse.speed_reset": "預設",
        "mouse.accel_label": "指標加速模式：",
        "mouse.accel_default": "系統預設",
        "mouse.accel_adaptive": "自動調整（增強指標精準度）",
        "mouse.accel_flat": "線性平坦（無加速 1:1 輸入）",
        "mouse.natural_scroll": "啟用自然捲動（內容跟隨滾輪方向移動）",
        "mouse.left_handed": "切換主要和次要按鈕（左手模式）",
        "mouse.left_handed_hint": "選取此選項會將滑鼠右鍵設為主要點按按鈕。",
        "mouse.primary_left": "主鍵：滑鼠左鍵",
        "mouse.primary_right": "主鍵：滑鼠右鍵",
        "mouse.theme_label": "指標配置：",
        "mouse.size_label": "指標尺寸：",
        "mouse.size_24": "24 px（標準）",
        "mouse.size_32": "32 px（Aero7 預設）",
        "mouse.size_48": "48 px（大型）",
        "mouse.size_current_fmt": "目前：{px} px",
        "mouse.use_aero7": "套用 Aero7-Cursors",
        "mouse.preview_hint": "目前以 {px} px 顯示所選指標配置的真實游標；將游標移至卡片上即可即時體驗。",
        "mouse.cur_normal": "正常選擇",
        "mouse.cur_link": "連結選擇",
        "mouse.cur_text": "文字選擇",
        "mouse.cur_bg": "背景作業",
        "mouse.cur_busy": "忙碌",
        "mouse.cur_move": "移動",
        "mouse.schema_missing": "找不到 GNOME 滑鼠結構描述（org.gnome.desktop.peripherals.mouse）。",
        "mouse.notice_theme_set": "指標配置已切換為「{name}」（{px} px）。",
        "mouse.btn_gnome": "開啟 GNOME 滑鼠與觸控板設定...",
        "mouse.open_classic_dialog": "開啟經典「滑鼠 內容」視窗...",
        "mouse.open_pointers_link": "變更滑鼠指標...",
        "mouse.role.normal": "正常選擇",
        "mouse.role.help": "說明選擇",
        "mouse.role.working": "背景作業",
        "mouse.role.busy": "忙碌",
        "mouse.role.precision": "精確選擇",
        "mouse.role.text": "文字選擇",
        "mouse.role.handwriting": "手寫",
        "mouse.role.unavailable": "無法使用",
        "mouse.role.resize_v": "垂直調整大小",
        "mouse.role.resize_h": "水平調整大小",
        "mouse.role.resize_d1": "對角線調整大小 1",
        "mouse.role.resize_d2": "對角線調整大小 2",
        "mouse.role.move": "移動",
        "mouse.role.alternate": "候選",
        "mouse.role.link": "連結選擇",
        "mouse.dlg.title": "滑鼠 內容",
        "mouse.dlg.tab_buttons": "按鈕",
        "mouse.dlg.tab_pointers": "指標",
        "mouse.dlg.tab_pointer_options": "指標選項",
        "mouse.dlg.tab_wheel": "滾輪",
        "mouse.dlg.ok": "確定",
        "mouse.dlg.cancel": "取消",
        "mouse.dlg.apply": "套用(A)",
        "mouse.dlg.grp_btn_cfg": "按鈕設定",
        "mouse.dlg.switch_buttons": "切換主要和次要按鈕(S)",
        "mouse.dlg.switch_buttons_desc": "核取此方塊會讓右鍵成為選取和拖曳等主要功能的按鈕。",
        "mouse.dlg.grp_dblclick": "按兩下速度",
        "mouse.dlg.dblclick_desc": "按兩下資料夾測試您的設定。如果資料夾沒有開啟或關閉，請嘗試較慢的設定。",
        "mouse.dlg.dblclick_speed": "速度(D)：",
        "mouse.dlg.grp_clicklock": "點選鎖定",
        "mouse.dlg.clicklock": "開啟點選鎖定(T)",
        "mouse.dlg.clicklock_desc": "讓您不必持續按住滑鼠按鈕即可反白顯示或拖曳。短按一下可設定，再按一下可取消。",
        "mouse.dlg.grp_scheme": "配置(S)",
        "mouse.dlg.scheme_aero7_system": "Windows Aero (系統配置)",
        "mouse.dlg.btn_save_as": "另存新檔(V)...",
        "mouse.dlg.btn_delete": "刪除(D)",
        "mouse.dlg.customize_label": "自訂(C)：",
        "mouse.dlg.enable_shadow": "啟用指標陰影(E)",
        "mouse.dlg.allow_theme_cursors": "允許佈景主題變更滑鼠指標(L)",
        "mouse.dlg.btn_use_default": "使用預設值(F)",
        "mouse.dlg.btn_browse": "瀏覽(B)...",
        "mouse.dlg.browse_title": "瀏覽指標檔案",
        "mouse.dlg.browse_filter_cursors": "指標與圖片檔案 (*.cur, *.png, *.ico, XCursor)",
        "mouse.dlg.browse_invalid": "無法將「{name}」載入為有效的 XCursor、.cur 或圖片游標檔案。",
        "mouse.dlg.save_scheme_title": "儲存配置",
        "mouse.dlg.save_scheme_prompt": "將此指標配置儲存為：",
        "mouse.dlg.save_default_name": "我的指標配置",
        "mouse.dlg.del_scheme_title": "刪除配置",
        "mouse.dlg.del_scheme_msg": "確定要刪除自訂指標配置「{name}」嗎？",
        "mouse.dlg.grp_motion": "移動",
        "mouse.dlg.select_speed": "選取指標移動速度(C)：",
        "mouse.dlg.enhance_precision": "增強指標精確度(E)",
        "mouse.dlg.grp_snap_to": "鎖點",
        "mouse.dlg.snap_to_default": "自動將指標移到對話方塊的預設按鈕(U)",
        "mouse.dlg.grp_visibility": "可見度",
        "mouse.dlg.display_trails": "顯示指標軌跡(D)",
        "mouse.dlg.short": "短",
        "mouse.dlg.long": "長",
        "mouse.dlg.hide_typing": "打字時隱藏指標(H)",
        "mouse.dlg.locate_pointer": "當我按 CTRL 鍵時顯示指標的位置(S)",
        "mouse.dlg.grp_vscroll": "垂直捲動",
        "mouse.dlg.vscroll_desc": "將滾輪轉動一格以捲動：",
        "mouse.dlg.vscroll_lines": "一次捲動下列行數(N)：",
        "mouse.dlg.vscroll_screen": "一次捲動一個畫面(O)",
        "mouse.dlg.grp_hscroll": "水平捲動",
        "mouse.dlg.hscroll_desc": "傾斜滾輪一次捲動下列字元數(H)：",
        "mouse.dlg.notice_applied": "已套用滑鼠內容設定。",
        # --- Default Programs Page ---
        "defp.title": "預設程式",
        "defp.subtitle": "透過 gio mime 檢視與切換瀏覽器、檔案管理員、文字編輯器、相片檢視器、影片與音訊播放器，完整支援 Aero7 套件與 PotPlayer。",
        "defp.sec_apps": "依類別設定預設應用程式",
        "defp.sec_companions": "Aero7 套件與伴生播放器狀態",
        "defp.cat.browser": "網頁瀏覽器",
        "defp.cat.browser_desc": "HTTP / HTTPS 連結與 HTML 網頁",
        "defp.cat.files": "檔案管理員",
        "defp.cat.files_desc": "資料夾（inode/directory）與資源回收筒",
        "defp.cat.editor": "文字編輯器",
        "defp.cat.editor_desc": "純文字文件（text/plain）",
        "defp.cat.photos": "相片檢視器",
        "defp.cat.photos_desc": "PNG、JPEG、WebP、GIF、BMP 與 SVG 圖片",
        "defp.cat.video": "影片播放器",
        "defp.cat.video_desc": "MP4、MKV、WebM、AVI、MOV 與 WMV 影片",
        "defp.cat.audio": "音樂與音訊播放器",
        "defp.cat.audio_desc": "MP3、FLAC、WAV、OGG、Opus 與 AAC 音訊",
        "defp.none_set": "尚未設定",
        "defp.no_candidates": "找不到已註冊的應用程式",
        "defp.mime_count_fmt": "關聯 {n} 種格式",
        "defp.comp.explorer": "Aero7 檔案總管",
        "defp.comp.photoviewer": "Aero7 相片檢視器",
        "defp.comp.notepad": "Aero7 記事本",
        "defp.comp.potplayer": "PotPlayer 播放器",
        "defp.status_installed": "已安裝",
        "defp.status_not_installed": "未安裝",
        "defp.btn_restore_aero7": "還原 Aero7 套件預設關聯",
        "defp.btn_set_potplayer": "將 PotPlayer 設為預設影音播放器",
        "defp.btn_gnome": "開啟 GNOME 預設應用程式設定...",
        "defp.notice_applied": "已將預設{category}設為「{app}」（更新了 {n} 個 MIME 類型）。",
        "defp.notice_failed": "無法透過 gio mime 更新預設{category}。",
        "defp.notice_aero7_restored": "已還原 Aero7 套件預設關聯（更新了 {n} 個類別）。",
        "defp.notice_aero7_none": "找不到已安裝的 Aero7 應用程式項目。",
        "defp.notice_potplayer_set": "已將 PotPlayer 設為預設影片與音訊播放器。",
        "defp.notice_potplayer_missing": "尚未安裝 PotPlayer（找不到 org.potplayer.Linux.desktop）。",
        # --- M10.3 / M10.4 Win7 4-Tab Sound Dialog & De-Cardified Hardware Pages ---
        "snd.dlg.title": "音效",
        "snd.dlg.tab_playback": "播放",
        "snd.dlg.tab_recording": "錄製",
        "snd.dlg.tab_sounds": "音效",
        "snd.dlg.tab_communications": "通訊",
        "snd.dlg.playback_desc": "在下面選取播放裝置來修改其設定:",
        "snd.dlg.recording_desc": "在下面選取錄製裝置來修改其設定:",
        "snd.dlg.dev_default": "預設裝置",
        "snd.dlg.dev_ready": "就緒",
        "snd.dlg.dev_muted_tag": "(已靜音)",
        "snd.dlg.speakers_generic": "喇叭",
        "snd.dlg.mic_generic": "麥克風",
        "snd.dlg.btn_configure": "設定(C)",
        "snd.dlg.btn_set_default": "設為預設值(S)",
        "snd.dlg.btn_properties": "內容(P)",
        "snd.dlg.dev_props_title": "{name} 內容",
        "snd.dlg.dev_props_levels": "等級",
        "snd.dlg.dev_props_general": "一般",
        "snd.dlg.dev_props_device": "裝置:",
        "snd.dlg.dev_props_status": "狀態:",
        "snd.dlg.dev_props_engine": "音訊引擎:",
        "snd.dlg.dev_props_test": "測試音效",
        "snd.dlg.sounds_intro": "音效配置是一組套用到 Windows 與程式事件的音效。您可以選取現有的配置，或是儲存已修改的配置。",
        "snd.dlg.sounds_change_hint": "若要變更音效，請按一下下列清單中的程式事件，然後選取要套用的音效。您可以將變更儲存為新的音效配置。",
        "snd.dlg.scheme_accel": "音效配置(H):",
        "snd.dlg.btn_save_as_accel": "另存新檔(V)...",
        "snd.dlg.btn_delete_accel": "刪除(D)",
        "snd.dlg.play_startup_accel": "播放 Windows 啟動音效(P)",
        "snd.dlg.events_accel": "程式事件(E):",
        "snd.dlg.tree_root_windows": "Windows",
        "snd.dlg.sounds_file_accel": "音效(S):",
        "snd.dlg.btn_test_t": "測試(T)",
        "snd.dlg.btn_browse_b": "瀏覽(B)...",
        "snd.dlg.comm_intro": "當您使用電腦撥打或接聽電話時，Windows 可以自動調整不同音效的音量。",
        "snd.dlg.comm_prompt": "當 Windows 偵測到通訊活動時:",
        "snd.dlg.comm_mute": "將所有其他音效靜音(M)",
        "snd.dlg.comm_reduce_80": "將其他音效的音量降低 80%(R)",
        "snd.dlg.comm_reduce_50": "將其他音效的音量降低 50%(E)",
        "snd.dlg.comm_none": "不執行任何動作(D)",
        "snd.dlg.notice_applied": "音效設定已套用。",
        "snd.dlg.notice_configure_tested": "已在「{name}」上播放立體聲測試音。",
        "snd.hub.manage_devices": "管理音訊裝置",
        "snd.hub.manage_devices_desc": "設定喇叭、耳機、麥克風及預設播放或錄製裝置。",
        "snd.hub.change_sounds": "變更系統音效",
        "snd.hub.change_sounds_desc": "選擇 Windows 7 音效配置、自訂個別程式事件音效，並切換 Windows 啟動音效。",
        "snd.hub.adjust_volume": "調整系統音量",
        "snd.hub.adjust_volume_desc": "調整輸出/輸入裝置音量等級、試聽測試音或設定通訊音量衰減。",
        "snd.hub.quick_summary": "即時音訊摘要與配置快速切換",
        "snd.hub.customize_events_link": "自訂事件音效...",
        "snd.hub.recording_link": "錄製裝置...",
        "snd.hub.comm_link": "通訊設定...",
        "disp.win7_heading": "讓螢幕上的內容更容易閱讀",
        "disp.win7_intro": "您可以選擇下列其中一個選項，來變更螢幕上文字與其他項目的大小。",
        "disp.preview_label": "預覽",
        "disp.btn_apply": "套用(A)",
        "disp.notice_scale_applied": "顯示文字縮放已套用為 {pct}%。",
        "disp.sidebar_resolution": "調整解析度",
        "disp.sidebar_settings": "變更顯示器設定",
        "disp.custom_dpi_link": "設定自訂文字大小(DPI)",
        "mouse.hub.props_title": "變更滑鼠設定",
        "mouse.hub.props_desc": "開啟經典 4 分頁「滑鼠 內容」視窗，設定按鍵、按兩下速度、指標配置、移動速度與滾輪。",
        "mouse.hub.pointers_title": "變更滑鼠指標外觀",
        "mouse.hub.pointers_desc": "選擇 Windows Aero 指標配置、為 15 種指標角色瀏覽自訂游標或切換指標陰影。",
        "mouse.hub.wheel_title": "變更指標移動選項與滾輪捲動",
        "mouse.hub.wheel_desc": "調整指標移動速度、增強指標精確度、按 Ctrl 顯示指標位置以及垂直/水平滾輪行數。",
        "mouse.hub.quick_sec": "常用滑鼠與游標快速調整",
        "defp.win7_heading": "選擇 Windows 預設使用的程式",
        "defp.entry_set_default": "設定預設程式",
        "defp.entry_set_default_desc": "讓程式成為可開啟所有檔案類型與通訊協定的預設程式。",
        "defp.entry_assoc": "將檔案類型或通訊協定與程式關聯",
        "defp.entry_assoc_desc": "讓檔案類型或通訊協定(例如 .mp3 或 http://)一律以特定程式開啟。",
        "defp.entry_aero7": "還原 Aero7 套件預設程式",
        "defp.entry_aero7_desc": "一鍵將 Aero7 檔案總管、記事本與相片檢視器設為資料夾、文字檔與圖片的預設程式。",
        "defp.entry_access": "設定程式存取及電腦預設值",
        "defp.entry_access_desc": "控制影音與桌面預設程式存取（支援一鍵連動 PotPlayer Linux 或 GNOME 預設應用程式）。",
        "defp.col_category": "類別",
        "defp.col_current": "目前預設程式",
    },
    "ja": {
        # --- Sound Page ---
        "snd.title": "サウンド",
        "snd.subtitle": "出力・入力音量の調整、既定オーディオ デバイスの切り替え、および Aero7 イベント サウンドの試聴を行います。",
        "snd.sec_output": "再生（出力デバイス）",
        "snd.sec_input": "録音（入力デバイス）",
        "snd.sec_scheme": "サウンド設定とイベント サウンド",
        "snd.sec_events": "プログラム イベントの試聴",
        "snd.backend_fmt": "オーディオ エンジン: {backend}",
        "snd.backend_unavailable": "wpctl（PipeWire）または pactl（PulseAudio）が応答しません。音量およびデバイス制御は読み取り専用です。",
        "snd.device_label": "既定のデバイス:",
        "snd.volume_label": "音量:",
        "snd.mute_label": "ミュート:",
        "snd.muted": "ミュート中",
        "snd.unmuted": "有効",
        "snd.no_devices": "オーディオ デバイスが検出されませんでした",
        "snd.test_tone": "テスト",
        "snd.event_sounds": "システム イベント サウンドを有効にする",
        "snd.input_feedback": "UI クリックおよび入力フィードバック音を有効にする",
        "snd.scheme_label": "サウンド設定:",
        "snd.use_aero7": "Aero7-Sounds を使用",
        "snd.aero7_installed": "Aero7-Sounds インストール済み（{n} 個のサウンド）",
        "snd.aero7_missing": "Aero7-Sounds 未インストール（システム標準を使用中）",
        "snd.gsettings_missing": "GNOME サウンド スキーマ（org.gnome.desktop.sound）が見つかりません。",
        "snd.events_hint": "「テスト」をクリックすると、選択中のサウンド設定からイベント音を再生します。",
        "snd.file_ready": "利用可能",
        "snd.file_fallback": "システム既定",
        "snd.btn_test": "テスト",
        "snd.btn_gnome": "GNOME サウンド設定を開く...",
        "snd.notice_device_set": "既定のオーディオ デバイスを「{name}」に切り替えました。",
        "snd.notice_scheme_set": "サウンド設定を「{name}」に切り替えました。",
        "snd.notice_player_missing": "サウンド試聴用の canberra-gtk-play または paplay がインストールされていません。",
        "snd.notice_event_missing": "選択中のサウンド設定にイベント「{ev}」の音声ファイルが見つかりません。",
        "snd.ev.system_ready": "Windows スタートアップ チャイム（System Ready）",
        "snd.ev.desktop_login": "Windows ログオン",
        "snd.ev.desktop_logout": "Windows ログオフ",
        "snd.ev.system_shutdown": "Windows シャットダウン",
        "snd.ev.dialog_error": "システム エラー",
        "snd.ev.dialog_warning": "メッセージ（警告）",
        "snd.ev.dialog_information": "メッセージ（情報）",
        "snd.ev.bell": "一般の警告音",
        "snd.ev.volume_change": "音量調整フィードバック",
        "snd.ev.device_added": "デバイスの接続",
        "snd.ev.device_removed": "デバイスの切断",
        "snd.ev.trash_empty": "ごみ箱を空にする",
        "snd.ev.message": "通知 / インスタント メッセージ",
        "snd.ev.battery_low": "バッテリ低下アラーム",
        "snd.ev.complete": "処理の完了",
        "snd.ev.uac": "Windows ユーザー アカウント制御",
        "snd.ev.minimize": "最小化",
        "snd.ev.restore_up": "元のサイズに戻す",
        "snd.ev.menu_command": "メニュー コマンド",
        "snd.back_personalization": "← 個人設定に戻る",
        "snd.scheme.none": "サウンドなし",
        "snd.scheme.default": "Windows 標準",
        "snd.scheme.cityscape": "都会",
        "snd.scheme.characters": "キャラクター",
        "snd.scheme.landscape": "風景",
        "snd.scheme.garden": "ガーデン",
        "snd.scheme.afternoon": "アフタヌーン",
        "snd.scheme.calligraphy": "書道",
        "snd.scheme_tag_custom": "カスタム",
        "snd.scheme_tag_modified": "変更済み",
        "snd.schemes_installed_fmt": "{n} 個の Aero7 設定が利用可能",
        "snd.btn_save_as": "名前を付けて保存(A)...",
        "snd.btn_delete": "削除(D)",
        "snd.btn_delete_plain": "削除",
        "snd.play_startup_sound": "Windows スタートアップのサウンドを再生する",
        "snd.selected_sound_label": "サウンド(O):",
        "snd.sound_none": "(なし)",
        "snd.file_custom": "カスタム",
        "snd.file_none": "なし",
        "snd.btn_test_accel": "テスト(T)",
        "snd.btn_browse": "参照(B)...",
        "snd.btn_restore_event": "既定に戻す",
        "snd.browse_dlg_title": "サウンド ファイルの参照",
        "snd.browse_filter_audio": "オーディオ ファイル (*.wav, *.oga, *.ogg, *.flac)",
        "snd.browse_filter_all": "すべてのファイル",
        "snd.save_as_title": "名前を付けて保存",
        "snd.save_as_prompt": "このサウンド設定を保存する名前:",
        "snd.save_as_default_name": "マイ サウンド設定",
        "snd.delete_title": "設定の削除の確認",
        "snd.delete_msg": "カスタム サウンド設定「{name}」を削除しますか？",
        "snd.notice_startup_on": "ログイン時の Windows スタートアップ サウンドを有効にしました。",
        "snd.notice_startup_off": "Windows スタートアップ サウンドを無効にしました。",
        "snd.notice_event_bound": "イベント「{ev}」に「{name}」を割り当てました。",
        "snd.notice_event_restored": "イベント「{ev}」を既定のサウンドに戻しました。",
        "snd.notice_scheme_saved": "カスタム サウンド設定「{name}」を保存しました。",
        "snd.notice_scheme_deleted": "カスタム サウンド設定「{name}」を削除しました。",
        # --- Display Page ---
        "disp.title": "ディスプレイ",
        "disp.subtitle": "接続中のモニター解像度と拡大率を確認し、テキスト スケーリングや夜間モードを設定します。",
        "disp.sec_monitors": "接続されたディスプレイと解像度",
        "disp.sec_scaling": "画面上のテキストを読みやすくする（テキスト スケーリング）",
        "disp.sec_nightlight": "夜間モード（ブルーライト軽減）",
        "disp.sec_actions": "システム ディスプレイ構成",
        "disp.primary_badge": "プライマリ",
        "disp.session_fmt": "セッション: {session}  •  ディスプレイ数: {count}",
        "disp.fractional_on": "分数スケーリング: 有効",
        "disp.fractional_off": "分数スケーリング: 標準整数",
        "disp.enable_fractional_chk": "ネイティブ Wayland 分数スケーリングを有効にする (125% / 150% システム全体 DPI・推奨)",
        "disp.notice_fractional_toggled": "Wayland 分数スケーリング設定を更新しました（即時反映されない場合は再ログイン後に適用）。",
        "disp.no_monitors": "GDK からモニター情報を取得できませんでした。",
        "disp.resolution": "解像度:",
        "disp.logical_fmt": "{phys_w} × {phys_h}  （論理 {log_w} × {log_h}）",
        "disp.scale": "表示スケール:",
        "disp.refresh": "リフレッシュ レート:",
        "disp.position": "配置座標:",
        "disp.physical": "物理サイズ:",
        "disp.unknown": "不明",
        "disp.scale_100": "小 - 100%（既定）",
        "disp.scale_100_desc": "1080p や標準 DPI モニター向けの標準文字サイズです。",
        "disp.scale_125": "中 - 125%",
        "disp.scale_125_desc": "2K（2560×1440）ディスプレイで快適に読める推奨サイズです。",
        "disp.scale_150": "大 - 150%",
        "disp.scale_150_desc": "高精細モニターや離れた距離からの視認性に適した大きい文字サイズです。",
        "disp.scale_custom_label": "テキスト拡大率の微調整:",
        "disp.scale_reset": "100% に戻す",
        "disp.scale_preview_title": "テキスト サイズのプレビュー:",
        "disp.scale_preview_sample": "Aero7 Glass Ultimate — 鮮明なデスクトップ文字プレビュー 1234567890。",
        "disp.nl_enable": "夜間モードを有効にする（夜間に暖色系の表示にする）",
        "disp.nl_temp": "色温度:",
        "disp.nl_temp_fmt": "{k} K",
        "disp.nl_warm": "暖色",
        "disp.nl_neutral": "標準",
        "disp.nl_auto": "日の入りから日の出まで自動的に切り替える",
        "disp.nl_unavailable": "夜間モード スキーマ（org.gnome.settings-daemon.plugins.color）が見つかりません。",
        "disp.btn_gnome": "GNOME ディスプレイ設定を開く（解像度と配置）...",
        "disp.btn_personalization": "ウィンドウの色と Aero7 ガラス設定...",
        # --- Mouse & Pointers Page ---
        "mouse.title": "マウスとポインター",
        "mouse.subtitle": "ポインター速度、ナチュラル スクロール、左手モード、および Aero7 カーソル テーマとサイズを設定します。",
        "mouse.sec_motion": "ポインター速度とスクロール",
        "mouse.sec_buttons": "ボタンの構成",
        "mouse.sec_cursors": "カーソル テーマとサイズ",
        "mouse.sec_preview": "ポインター設定のライブ プレビュー",
        "mouse.speed_label": "ポインターの速度:",
        "mouse.slow": "遅く",
        "mouse.fast": "速く",
        "mouse.speed_reset": "既定",
        "mouse.accel_label": "加速プロファイル:",
        "mouse.accel_default": "システム既定",
        "mouse.accel_adaptive": "適応型（ポインターの精度を高める）",
        "mouse.accel_flat": "フラット（加速なし 1:1 入力）",
        "mouse.natural_scroll": "ナチュラル スクロール（コンテンツがホイール方向に移動）",
        "mouse.left_handed": "主と副のボタンを切り替える（左手モード）",
        "mouse.left_handed_hint": "このチェック ボックスをオンにすると、右ボタンが主な操作ボタンになります。",
        "mouse.primary_left": "主ボタン: 左ボタン",
        "mouse.primary_right": "主ボタン: 右ボタン",
        "mouse.theme_label": "カーソル設定:",
        "mouse.size_label": "カーソル サイズ:",
        "mouse.size_24": "24 px（標準）",
        "mouse.size_32": "32 px（Aero7 既定）",
        "mouse.size_48": "48 px（大）",
        "mouse.size_current_fmt": "現在: {px} px",
        "mouse.use_aero7": "Aero7-Cursors を使用",
        "mouse.preview_hint": "選択中のカーソル設定を {px} px でレンダリングしています。各タイルにカーソルを合わせると実際に確認できます。",
        "mouse.cur_normal": "通常の選択",
        "mouse.cur_link": "リンクの選択",
        "mouse.cur_text": "テキスト選択",
        "mouse.cur_bg": "バックグラウンド",
        "mouse.cur_busy": "待ち状態",
        "mouse.cur_move": "移動",
        "mouse.schema_missing": "GNOME マウス スキーマ（org.gnome.desktop.peripherals.mouse）が見つかりません。",
        "mouse.notice_theme_set": "カーソル設定を「{name}」（{px} px）に変更しました。",
        "mouse.btn_gnome": "GNOME マウスとタッチパッド設定を開く...",
        "mouse.open_classic_dialog": "クラシック「マウスのプロパティ」を開く...",
        "mouse.open_pointers_link": "マウス ポインターの変更...",
        "mouse.role.normal": "通常の選択",
        "mouse.role.help": "ヘルプの選択",
        "mouse.role.working": "バックグラウンドで作業中",
        "mouse.role.busy": "待ち状態",
        "mouse.role.precision": "領域選択",
        "mouse.role.text": "テキスト選択",
        "mouse.role.handwriting": "手書き",
        "mouse.role.unavailable": "利用不可",
        "mouse.role.resize_v": "上下に拡大/縮小",
        "mouse.role.resize_h": "左右に拡大/縮小",
        "mouse.role.resize_d1": "斜めに拡大/縮小 1",
        "mouse.role.resize_d2": "斜めに拡大/縮小 2",
        "mouse.role.move": "移動",
        "mouse.role.alternate": "代替選択",
        "mouse.role.link": "リンクの選択",
        "mouse.dlg.title": "マウスのプロパティ",
        "mouse.dlg.tab_buttons": "ボタン",
        "mouse.dlg.tab_pointers": "ポインター",
        "mouse.dlg.tab_pointer_options": "ポインター オプション",
        "mouse.dlg.tab_wheel": "ホイール",
        "mouse.dlg.ok": "OK",
        "mouse.dlg.cancel": "キャンセル",
        "mouse.dlg.apply": "適用(A)",
        "mouse.dlg.grp_btn_cfg": "ボタンの構成",
        "mouse.dlg.switch_buttons": "主と副のボタンを切り替える(S)",
        "mouse.dlg.switch_buttons_desc": "このチェック ボックスをオンにすると、選択やドラッグなどの主な機能で右ボタンを使用します。",
        "mouse.dlg.grp_dblclick": "ダブルクリックの速度",
        "mouse.dlg.dblclick_desc": "フォルダーをダブルクリックしてテストします。開閉しない場合は速度を遅くしてください。",
        "mouse.dlg.dblclick_speed": "速度(D):",
        "mouse.dlg.grp_clicklock": "クリックロック",
        "mouse.dlg.clicklock": "クリックロックをオンにする(T)",
        "mouse.dlg.clicklock_desc": "マウス ボタンを押し続けずに選択やドラッグができます。短く押すと設定、再度クリックすると解除されます。",
        "mouse.dlg.grp_scheme": "デザイン(S)",
        "mouse.dlg.scheme_aero7_system": "Windows Aero (システム設定)",
        "mouse.dlg.btn_save_as": "名前を付けて保存(V)...",
        "mouse.dlg.btn_delete": "削除(D)",
        "mouse.dlg.customize_label": "カスタマイズ(C):",
        "mouse.dlg.enable_shadow": "ポインターの影を有効にする(E)",
        "mouse.dlg.allow_theme_cursors": "テーマによるマウス ポインターの変更を許可する(L)",
        "mouse.dlg.btn_use_default": "既定値を使う(F)",
        "mouse.dlg.btn_browse": "参照(B)...",
        "mouse.dlg.browse_title": "カーソル ファイルの参照",
        "mouse.dlg.browse_filter_cursors": "カーソルおよび画像 (*.cur, *.png, *.ico, XCursor)",
        "mouse.dlg.browse_invalid": "「{name}」を有効な XCursor / .cur / 画像カーソルとして読み込めませんでした。",
        "mouse.dlg.save_scheme_title": "デザインの保存",
        "mouse.dlg.save_scheme_prompt": "このポインター デザインを保存する名前:",
        "mouse.dlg.save_default_name": "マイ ポインター設定",
        "mouse.dlg.del_scheme_title": "デザインの削除",
        "mouse.dlg.del_scheme_msg": "カスタム ポインター設定「{name}」を削除しますか？",
        "mouse.dlg.grp_motion": "速度",
        "mouse.dlg.select_speed": "ポインターの速度を選択する(C):",
        "mouse.dlg.enhance_precision": "ポインターの精度を高める(E)",
        "mouse.dlg.grp_snap_to": "自動的にポインターを既定のボタン上に移動する",
        "mouse.dlg.snap_to_default": "ダイアログ ボックスの既定のボタンに自動的に移動する(U)",
        "mouse.dlg.grp_visibility": "表示",
        "mouse.dlg.display_trails": "ポインターの軌跡を表示する(D)",
        "mouse.dlg.short": "短く",
        "mouse.dlg.long": "長く",
        "mouse.dlg.hide_typing": "文字の入力中にポインターを非表示にする(H)",
        "mouse.dlg.locate_pointer": "Ctrl キーを押すとポインターの位置を表示する(S)",
        "mouse.dlg.grp_vscroll": "垂直スクロール",
        "mouse.dlg.vscroll_desc": "ホイールを 1 ノッチ回転したときのスクロール量:",
        "mouse.dlg.vscroll_lines": "一度に次の行数スクロールする(N):",
        "mouse.dlg.vscroll_screen": "一度に 1 画面ずつスクロールする(O)",
        "mouse.dlg.grp_hscroll": "水平スクロール",
        "mouse.dlg.hscroll_desc": "ホイールを傾けたときにスクロールする文字数(H):",
        "mouse.dlg.notice_applied": "マウスのプロパティ設定を適用しました。",
        # --- Default Programs Page ---
        "defp.title": "既定のプログラム",
        "defp.subtitle": "gio mime を使用してブラウザー、ファイル マネージャー、テキスト エディター、フォト、動画・音楽プレーヤーの既定アプリを切り替えます。",
        "defp.sec_apps": "カテゴリ別の既定のアプリケーション",
        "defp.sec_companions": "Aero7 スイートおよび PotPlayer の導入状況",
        "defp.cat.browser": "Web ブラウザー",
        "defp.cat.browser_desc": "HTTP / HTTPS リンクおよび HTML ページ",
        "defp.cat.files": "ファイル マネージャー",
        "defp.cat.files_desc": "フォルダー（inode/directory）とごみ箱",
        "defp.cat.editor": "テキスト エディター",
        "defp.cat.editor_desc": "プレーン テキスト ファイル（text/plain）",
        "defp.cat.photos": "フォト ビューアー",
        "defp.cat.photos_desc": "PNG、JPEG、WebP、GIF、BMP、SVG 画像",
        "defp.cat.video": "ビデオ プレーヤー",
        "defp.cat.video_desc": "MP4、MKV、WebM、AVI、MOV、WMV 動画",
        "defp.cat.audio": "ミュージック / オーディオ プレーヤー",
        "defp.cat.audio_desc": "MP3、FLAC、WAV、OGG、Opus、AAC 音声",
        "defp.none_set": "未設定",
        "defp.no_candidates": "登録済みのアプリが見つかりません",
        "defp.mime_count_fmt": "{n} 種類を関連付け",
        "defp.comp.explorer": "Aero7 エクスプローラー",
        "defp.comp.photoviewer": "Aero7 フォト ビューアー",
        "defp.comp.notepad": "Aero7 メモ帳",
        "defp.comp.potplayer": "PotPlayer Linux",
        "defp.status_installed": "インストール済み",
        "defp.status_not_installed": "未インストール",
        "defp.btn_restore_aero7": "Aero7 スイートの既定関連付けを復元",
        "defp.btn_set_potplayer": "PotPlayer を既定のメディア プレーヤーに設定",
        "defp.btn_gnome": "GNOME 既定のアプリ設定を開く...",
        "defp.notice_applied": "既定の{category}を「{app}」に設定しました（{n} 個の MIME タイプを更新）。",
        "defp.notice_failed": "gio mime による既定の{category}の更新に失敗しました。",
        "defp.notice_aero7_restored": "Aero7 スイートの既定関連付けを復元しました（{n} カテゴリを更新）。",
        "defp.notice_aero7_none": "適用可能な Aero7 デスクトップ アプリが見つかりませんでした。",
        "defp.notice_potplayer_set": "PotPlayer Linux を既定の動画・音声プレーヤーに設定しました。",
        "defp.notice_potplayer_missing": "PotPlayer Linux（org.potplayer.Linux.desktop）はインストールされていません。",
        # --- M10.3 / M10.4 Win7 4-Tab Sound Dialog & De-Cardified Hardware Pages ---
        "snd.dlg.title": "サウンド",
        "snd.dlg.tab_playback": "再生",
        "snd.dlg.tab_recording": "録音",
        "snd.dlg.tab_sounds": "サウンド",
        "snd.dlg.tab_communications": "通信",
        "snd.dlg.playback_desc": "設定を変更する再生デバイスを下から選択してください:",
        "snd.dlg.recording_desc": "設定を変更する録音デバイスを下から選択してください:",
        "snd.dlg.dev_default": "既定のデバイス",
        "snd.dlg.dev_ready": "準備完了",
        "snd.dlg.dev_muted_tag": "(ミュート)",
        "snd.dlg.speakers_generic": "スピーカー",
        "snd.dlg.mic_generic": "マイク",
        "snd.dlg.btn_configure": "構成(C)",
        "snd.dlg.btn_set_default": "既定値に設定(S)",
        "snd.dlg.btn_properties": "プロパティ(P)",
        "snd.dlg.dev_props_title": "{name} のプロパティ",
        "snd.dlg.dev_props_levels": "レベル",
        "snd.dlg.dev_props_general": "全般",
        "snd.dlg.dev_props_device": "デバイス:",
        "snd.dlg.dev_props_status": "状態:",
        "snd.dlg.dev_props_engine": "オーディオ エンジン:",
        "snd.dlg.dev_props_test": "テスト",
        "snd.dlg.sounds_intro": "サウンド設定は、Windows やプログラムのイベントに適用されるサウンドの組み合わせです。既存の設定を選択するか、変更した設定を保存できます。",
        "snd.dlg.sounds_change_hint": "サウンドを変更するには、下の一覧でプログラム イベントをクリックし、適用するサウンドを選択します。変更内容は新しいサウンド設定として保存できます。",
        "snd.dlg.scheme_accel": "サウンド設定(H):",
        "snd.dlg.btn_save_as_accel": "名前を付けて保存(V)...",
        "snd.dlg.btn_delete_accel": "削除(D)",
        "snd.dlg.play_startup_accel": "Windows スタートアップのサウンドを再生する(P)",
        "snd.dlg.events_accel": "プログラム イベント(E):",
        "snd.dlg.tree_root_windows": "Windows",
        "snd.dlg.sounds_file_accel": "サウンド(S):",
        "snd.dlg.btn_test_t": "テスト(T)",
        "snd.dlg.btn_browse_b": "参照(B)...",
        "snd.dlg.comm_intro": "PC を使用して電話をかけたり受けたりしている場合、Windows は自動的に他のサウンドの音量を調整できます。",
        "snd.dlg.comm_prompt": "Windows が通信アクティビティを検出したとき:",
        "snd.dlg.comm_mute": "他のすべてのサウンドをミュートする(M)",
        "snd.dlg.comm_reduce_80": "他のサウンドの音量を 80% 下げる(R)",
        "snd.dlg.comm_reduce_50": "他のサウンドの音量を 50% 下げる(E)",
        "snd.dlg.comm_none": "何もしない(D)",
        "snd.dlg.notice_applied": "サウンド設定を適用しました。",
        "snd.dlg.notice_configure_tested": "「{name}」でステレオ テスト音を再生しました。",
        "snd.hub.manage_devices": "オーディオ デバイスの管理",
        "snd.hub.manage_devices_desc": "スピーカー、ヘッドフォン、マイク、および既定の再生・録音デバイスを構成します。",
        "snd.hub.change_sounds": "システムの音の変更",
        "snd.hub.change_sounds_desc": "Windows 7 サウンド設定の選択、プログラム イベント音のカスタマイズ、スタートアップ音の切り替えを行います。",
        "snd.hub.adjust_volume": "システム音量の調整",
        "snd.hub.adjust_volume_desc": "出力・入力デバイスの音量レベル調整、テスト再生、または通信時の音量減衰を設定します。",
        "snd.hub.quick_summary": "現在のオーディオ概要とサウンド設定の切り替え",
        "snd.hub.customize_events_link": "イベント サウンドのカスタマイズ...",
        "snd.hub.recording_link": "録音デバイス...",
        "snd.hub.comm_link": "通信設定...",
        "disp.win7_heading": "画面上のテキストやその他の項目の大きさの変更",
        "disp.win7_intro": "これらのオプションのいずれかを選択して、画面上のテキストやその他の項目のサイズを変更できます。",
        "disp.preview_label": "プレビュー",
        "disp.btn_apply": "適用(A)",
        "disp.notice_scale_applied": "テキストの拡大率を {pct}% に設定しました。",
        "disp.sidebar_resolution": "解像度の調整",
        "disp.sidebar_settings": "ディスプレイの設定の変更",
        "disp.custom_dpi_link": "カスタム テキスト サイズの設定(DPI)",
        "mouse.hub.props_title": "マウス設定の変更",
        "mouse.hub.props_desc": "従来の 4 タブ「マウスのプロパティ」ウィンドウを開き、ボタン・ダブルクリック速度・ポインター・動作・ホイールを設定します。",
        "mouse.hub.pointers_title": "マウス ポインターのデザインを変更する",
        "mouse.hub.pointers_desc": "Windows Aero ポインター設定の選択、15 種類のカスタム カーソル設定、影の切り替えを行います。",
        "mouse.hub.wheel_title": "ポインター動作とホイール スクロールの変更",
        "mouse.hub.wheel_desc": "ポインター速度、精度を高める設定、Ctrl キー位置表示、縦横ホイール行数を調整します。",
        "mouse.hub.quick_sec": "マウスとカーソルのクイック調整",
        "defp.win7_heading": "Windows が既定で使用するプログラムを選択します",
        "defp.entry_set_default": "既定のプログラムの設定",
        "defp.entry_set_default_desc": "プログラムで開くことのできるすべてのファイルの種類とプロトコルの既定に設定します。",
        "defp.entry_assoc": "ファイルの種類またはプロトコルのプログラムへの関連付け",
        "defp.entry_assoc_desc": "ファイルの種類やプロトコル (.mp3 や http:// など) を常に特定のプログラムで開くようにします。",
        "defp.entry_aero7": "Aero7 スイートの既定プログラムを復元",
        "defp.entry_aero7_desc": "Aero7 エクスプローラー、メモ帳、フォト ビューアーをフォルダー・テキスト・画像の既定アプリに設定します。",
        "defp.entry_access": "プログラムのアクセスとコンピューターの既定の設定",
        "defp.entry_access_desc": "メディアおよびデスクトップの既定アプリへのアクセスを制御します（PotPlayer Linux や GNOME 設定に対応）。",
        "defp.col_category": "カテゴリ",
        "defp.col_current": "現在の既定プログラム",
    },
    "ko": {
        # --- Sound Page ---
        "snd.title": "소리",
        "snd.subtitle": "출력 및 입력 볼륨을 조절하고 기본 오디오 장치를 전환하며 Aero7 시스템 이벤트 소리를 미리 듣습니다.",
        "snd.sec_output": "재생 (출력 장치)",
        "snd.sec_input": "녹음 (입력 장치)",
        "snd.sec_scheme": "소리 구성표 및 이벤트 소리",
        "snd.sec_events": "프로그램 이벤트 미리 듣기",
        "snd.backend_fmt": "오디오 엔진: {backend}",
        "snd.backend_unavailable": "wpctl(PipeWire) 또는 pactl(PulseAudio) 서비스에 연결할 수 없어 볼륨 및 장치 제어가 읽기 전용으로 표시됩니다.",
        "snd.device_label": "기본 장치:",
        "snd.volume_label": "볼륨:",
        "snd.mute_label": "음소거:",
        "snd.muted": "음소거됨",
        "snd.unmuted": "활성",
        "snd.no_devices": "감지된 오디오 장치가 없습니다",
        "snd.test_tone": "테스트",
        "snd.event_sounds": "시스템 이벤트 소리 사용",
        "snd.input_feedback": "UI 클릭 및 입력 피드백 소리 사용",
        "snd.scheme_label": "소리 구성표:",
        "snd.use_aero7": "Aero7-Sounds 사용",
        "snd.aero7_installed": "Aero7-Sounds 설치됨 ({n}개 이벤트 소리)",
        "snd.aero7_missing": "Aero7-Sounds 미설치 (시스템 기본 테마 사용 중)",
        "snd.gsettings_missing": "GNOME 소리 스키마(org.gnome.desktop.sound)를 찾을 수 없습니다.",
        "snd.events_hint": "테스트를 클릭하면 현재 소리 구성표의 해당 이벤트 소리를 바로 재생합니다.",
        "snd.file_ready": "준비됨",
        "snd.file_fallback": "시스템 기본값",
        "snd.btn_test": "테스트",
        "snd.btn_gnome": "GNOME 소리 설정 열기...",
        "snd.notice_device_set": "기본 오디오 장치가 \"{name}\"(으)로 변경되었습니다.",
        "snd.notice_scheme_set": "소리 구성표가 \"{name}\"(으)로 변경되었습니다.",
        "snd.notice_player_missing": "소리를 미리 들을 canberra-gtk-play 또는 paplay가 설치되어 있지 않습니다.",
        "snd.notice_event_missing": "선택한 소리 구성표에서 이벤트 \"{ev}\"의 오디오 파일을 찾을 수 없습니다.",
        "snd.ev.system_ready": "Windows 시작 차임 (System Ready)",
        "snd.ev.desktop_login": "Windows 로그온",
        "snd.ev.desktop_logout": "Windows 로그오프",
        "snd.ev.system_shutdown": "Windows 종료",
        "snd.ev.dialog_error": "치명적 오류",
        "snd.ev.dialog_warning": "경고 알림",
        "snd.ev.dialog_information": "정보 알림",
        "snd.ev.bell": "기본 경고음",
        "snd.ev.volume_change": "볼륨 조절 알림음",
        "snd.ev.device_added": "장치 연결",
        "snd.ev.device_removed": "장치 연결 해제",
        "snd.ev.trash_empty": "휴지통 비우기",
        "snd.ev.message": "알림 / 인스턴트 메시지",
        "snd.ev.battery_low": "배터리 부족 경고",
        "snd.ev.complete": "작업 완료",
        "snd.ev.uac": "Windows 사용자 계정 컨트롤",
        "snd.ev.minimize": "최소화",
        "snd.ev.restore_up": "위로 복원",
        "snd.ev.menu_command": "메뉴 명령",
        "snd.back_personalization": "← 개인 설정으로 돌아가기",
        "snd.scheme.none": "소리 없음",
        "snd.scheme.default": "Windows 기본값",
        "snd.scheme.cityscape": "도시 경관",
        "snd.scheme.characters": "캐릭터",
        "snd.scheme.landscape": "풍경",
        "snd.scheme.garden": "정원",
        "snd.scheme.afternoon": "오후",
        "snd.scheme.calligraphy": "서예",
        "snd.scheme_tag_custom": "사용자 지정",
        "snd.scheme_tag_modified": "수정됨",
        "snd.schemes_installed_fmt": "Aero7 구성표 {n}개 준비됨",
        "snd.btn_save_as": "다른 이름으로 저장(A)...",
        "snd.btn_delete": "삭제(D)",
        "snd.btn_delete_plain": "삭제",
        "snd.play_startup_sound": "Windows 시작 소리 재생",
        "snd.selected_sound_label": "소리(O):",
        "snd.sound_none": "(없음)",
        "snd.file_custom": "사용자 지정",
        "snd.file_none": "없음",
        "snd.btn_test_accel": "테스트(T)",
        "snd.btn_browse": "찾아보기(B)...",
        "snd.btn_restore_event": "기본값 복원",
        "snd.browse_dlg_title": "소리 파일 찾아보기",
        "snd.browse_filter_audio": "오디오 파일 (*.wav, *.oga, *.ogg, *.flac)",
        "snd.browse_filter_all": "모든 파일",
        "snd.save_as_title": "다른 이름으로 구성표 저장",
        "snd.save_as_prompt": "이 소리 구성표를 저장할 이름:",
        "snd.save_as_default_name": "내 소리 구성표",
        "snd.delete_title": "구성표 삭제 확인",
        "snd.delete_msg": "사용자 지정 소리 구성표 \"{name}\"을(를) 삭제하시겠습니까?",
        "snd.notice_startup_on": "로그인 시 Windows 시작 소리가 활성화되었습니다.",
        "snd.notice_startup_off": "Windows 시작 소리가 비활성화되었습니다.",
        "snd.notice_event_bound": "이벤트 \"{ev}\"에 \"{name}\"을(를) 지정했습니다.",
        "snd.notice_event_restored": "이벤트 \"{ev}\"의 기본 소리를 복원했습니다.",
        "snd.notice_scheme_saved": "사용자 지정 소리 구성표 \"{name}\"을(를) 저장했습니다.",
        "snd.notice_scheme_deleted": "사용자 지정 소리 구성표 \"{name}\"을(를) 삭제했습니다.",
        # --- Display Page ---
        "disp.title": "디스플레이",
        "disp.subtitle": "연결된 모니터 해상도와 배율 정보를 확인하고 텍스트 배율, 야간 모드 및 시스템 디스플레이 설정을 관리합니다.",
        "disp.sec_monitors": "연결된 디스플레이 및 해상도",
        "disp.sec_scaling": "화면의 텍스트 및 항목 크기 조정 (텍스트 배율)",
        "disp.sec_nightlight": "야간 모드 (블루라이트 필터)",
        "disp.sec_actions": "시스템 디스플레이 구성",
        "disp.primary_badge": "주 모니터",
        "disp.session_fmt": "세션: {session}  •  디스플레이: {count}개",
        "disp.fractional_on": "소수점 배율: 사용함",
        "disp.fractional_off": "소수점 배율: 표준 정수",
        "disp.enable_fractional_chk": "네이티브 Wayland 소수점 배율 활성화 (125% / 150% 시스템 전체 DPI, 권장)",
        "disp.notice_fractional_toggled": "Wayland 소수점 배율 설정이 업데이트되었습니다 (즉시 반영되지 않으면 다시 로그인하세요).",
        "disp.no_monitors": "GDK에서 모니터 정보를 보고하지 않았습니다.",
        "disp.resolution": "해상도:",
        "disp.logical_fmt": "{phys_w} × {phys_h}  (논리 {log_w} × {log_h})",
        "disp.scale": "디스플레이 배율:",
        "disp.refresh": "재생 빈도:",
        "disp.position": "위치 좌표:",
        "disp.physical": "물리적 크기:",
        "disp.unknown": "알 수 없음",
        "disp.scale_100": "작게 - 100% (기본값)",
        "disp.scale_100_desc": "1080p 및 표준 DPI 모니터에 적합한 선명한 기본 텍스트 크기입니다.",
        "disp.scale_125": "중간 - 125%",
        "disp.scale_125_desc": "2K(2560×1440) 디스플레이에서 편안한 가독성을 위한 권장 크기입니다.",
        "disp.scale_150": "크게 - 150%",
        "disp.scale_150_desc": "고해상도 화면이나 먼 거리에서 보기 편한 큰 인터페이스 글꼴입니다.",
        "disp.scale_custom_label": "텍스트 배율 미세 조정:",
        "disp.scale_reset": "100% 초기화",
        "disp.scale_preview_title": "텍스트 크기 미리 보기:",
        "disp.scale_preview_sample": "Aero7 Glass Ultimate — 선명한 데스크톱 글꼴 미리 보기 1234567890.",
        "disp.nl_enable": "야간 모드 켜기 (야간에 따뜻한 색온도 적용)",
        "disp.nl_temp": "색온도:",
        "disp.nl_temp_fmt": "{k} K",
        "disp.nl_warm": "따뜻하게",
        "disp.nl_neutral": "표준",
        "disp.nl_auto": "일몰에서 일출까지 자동 예약",
        "disp.nl_unavailable": "야간 모드 스키마(org.gnome.settings-daemon.plugins.color)를 찾을 수 없습니다.",
        "disp.btn_gnome": "GNOME 시스템 디스플레이 설정 열기 (해상도 및 배열)...",
        "disp.btn_personalization": "창 색 및 Aero7 글래스 모양...",
        # --- Mouse & Pointers Page ---
        "mouse.title": "마우스 및 포인터",
        "mouse.subtitle": "GNOME 마우스 포인터 속도, 자연스러운 스크롤, 왼손잡이 모드, 커서 테마 및 크기를 실시간으로 설정합니다.",
        "mouse.sec_motion": "포인터 속도 및 스크롤",
        "mouse.sec_buttons": "단추 구성",
        "mouse.sec_cursors": "커서 테마 및 크기",
        "mouse.sec_preview": "포인터 구성표 실시간 미리 보기",
        "mouse.speed_label": "포인터 속도:",
        "mouse.slow": "느리게",
        "mouse.fast": "빠르게",
        "mouse.speed_reset": "기본값",
        "mouse.accel_label": "가속 프로필:",
        "mouse.accel_default": "시스템 기본값",
        "mouse.accel_adaptive": "적응형 (포인터 정확도 향상)",
        "mouse.accel_flat": "플랫 (가속 없음 1:1 입력)",
        "mouse.natural_scroll": "자연스러운 스크롤 (휠 방향으로 콘텐츠 이동)",
        "mouse.left_handed": "기본 단추와 보조 단추 바꾸기 (왼손잡이 모드)",
        "mouse.left_handed_hint": "선택하면 오른쪽 단추가 기본 클릭 단추로 동작합니다.",
        "mouse.primary_left": "기본 단추: 왼쪽 단추",
        "mouse.primary_right": "기본 단추: 오른쪽 단추",
        "mouse.theme_label": "커서 구성표:",
        "mouse.size_label": "커서 크기:",
        "mouse.size_24": "24 px (표준)",
        "mouse.size_32": "32 px (Aero7 기본값)",
        "mouse.size_48": "48 px (크게)",
        "mouse.size_current_fmt": "현재: {px} px",
        "mouse.use_aero7": "Aero7-Cursors 사용",
        "mouse.preview_hint": "선택한 커서 구성표의 실제 포인터를 {px} px 크기로 렌더링했습니다. 타일에 마우스를 올려 직접 확인하세요.",
        "mouse.cur_normal": "일반 선택",
        "mouse.cur_link": "연결 선택",
        "mouse.cur_text": "텍스트 선택",
        "mouse.cur_bg": "백그라운드 작업",
        "mouse.cur_busy": "사용 중",
        "mouse.cur_move": "이동",
        "mouse.schema_missing": "GNOME 마우스 스키마(org.gnome.desktop.peripherals.mouse)를 찾을 수 없습니다.",
        "mouse.notice_theme_set": "커서 구성표가 \"{name}\"({px} px)(으)로 변경되었습니다.",
        "mouse.btn_gnome": "GNOME 마우스 및 터치패드 설정 열기...",
        "mouse.open_classic_dialog": "클래식 \"마우스 속성\" 창 열기...",
        "mouse.open_pointers_link": "마우스 포인터 변경...",
        "mouse.role.normal": "일반 선택",
        "mouse.role.help": "도움말 선택",
        "mouse.role.working": "백그라운드 작업",
        "mouse.role.busy": "사용 중",
        "mouse.role.precision": "정밀도 선택",
        "mouse.role.text": "텍스트 선택",
        "mouse.role.handwriting": "필기",
        "mouse.role.unavailable": "사용할 수 없음",
        "mouse.role.resize_v": "세로 크기 조정",
        "mouse.role.resize_h": "가로 크기 조정",
        "mouse.role.resize_d1": "대각선 크기 조정 1",
        "mouse.role.resize_d2": "대각선 크기 조정 2",
        "mouse.role.move": "이동",
        "mouse.role.alternate": "대체 선택",
        "mouse.role.link": "연결 선택",
        "mouse.dlg.title": "마우스 속성",
        "mouse.dlg.tab_buttons": "단추",
        "mouse.dlg.tab_pointers": "포인터",
        "mouse.dlg.tab_pointer_options": "포인터 옵션",
        "mouse.dlg.tab_wheel": "휠",
        "mouse.dlg.ok": "확인",
        "mouse.dlg.cancel": "취소",
        "mouse.dlg.apply": "적용(A)",
        "mouse.dlg.grp_btn_cfg": "단추 구성",
        "mouse.dlg.switch_buttons": "기본 단추와 보조 단추 바꾸기(S)",
        "mouse.dlg.switch_buttons_desc": "이 확인란을 선택하면 오른쪽 단추가 선택 및 끌기 등의 기본 기능으로 동작합니다.",
        "mouse.dlg.grp_dblclick": "두 번 클릭 속도",
        "mouse.dlg.dblclick_desc": "폴더를 두 번 클릭하여 설정을 테스트하세요. 폴더가 열리거나 닫히지 않으면 더 느린 설정을 시도하세요.",
        "mouse.dlg.dblclick_speed": "속도(D):",
        "mouse.dlg.grp_clicklock": "클릭 잠금",
        "mouse.dlg.clicklock": "클릭 잠금 켜기(T)",
        "mouse.dlg.clicklock_desc": "마우스 단추를 누르고 있지 않아도 선택하거나 끌 수 있습니다. 짧게 눌러 설정하고 다시 클릭하여 해제합니다.",
        "mouse.dlg.grp_scheme": "구성표(S)",
        "mouse.dlg.scheme_aero7_system": "Windows Aero (시스템 구성표)",
        "mouse.dlg.btn_save_as": "다른 이름으로 저장(V)...",
        "mouse.dlg.btn_delete": "삭제(D)",
        "mouse.dlg.customize_label": "사용자 지정(C):",
        "mouse.dlg.enable_shadow": "포인터 그림자 사용(E)",
        "mouse.dlg.allow_theme_cursors": "테마에서 마우스 포인터를 바꿀 수 있도록 허용(L)",
        "mouse.dlg.btn_use_default": "기본값 사용(F)",
        "mouse.dlg.btn_browse": "찾아보기(B)...",
        "mouse.dlg.browse_title": "커서 파일 찾아보기",
        "mouse.dlg.browse_filter_cursors": "커서 및 이미지 파일 (*.cur, *.png, *.ico, XCursor)",
        "mouse.dlg.browse_invalid": "\"{name}\"을(를) 유효한 XCursor, .cur 또는 이미지 커서로 불러올 수 없습니다.",
        "mouse.dlg.save_scheme_title": "구성표 저장",
        "mouse.dlg.save_scheme_prompt": "이 포인터 구성표를 저장할 이름:",
        "mouse.dlg.save_default_name": "내 포인터 구성표",
        "mouse.dlg.del_scheme_title": "구성표 삭제",
        "mouse.dlg.del_scheme_msg": "사용자 지정 포인터 구성표 \"{name}\"을(를) 삭제하시겠습니까?",
        "mouse.dlg.grp_motion": "동작",
        "mouse.dlg.select_speed": "포인터 속도 선택(C):",
        "mouse.dlg.enhance_precision": "포인터 정확도 향상(E)",
        "mouse.dlg.grp_snap_to": "자동으로 이동",
        "mouse.dlg.snap_to_default": "대화 상자의 기본 단추로 포인터 자동 이동(U)",
        "mouse.dlg.grp_visibility": "표시 유형",
        "mouse.dlg.display_trails": "포인터 자국 표시(D)",
        "mouse.dlg.short": "짧게",
        "mouse.dlg.long": "길게",
        "mouse.dlg.hide_typing": "입력할 때 포인터 숨기기(H)",
        "mouse.dlg.locate_pointer": "Ctrl 키를 누르면 포인터 위치 표시(S)",
        "mouse.dlg.grp_vscroll": "세로 스크롤",
        "mouse.dlg.vscroll_desc": "휠을 한 눈금 돌릴 때 스크롤할 양:",
        "mouse.dlg.vscroll_lines": "한 번에 다음 줄 수만큼 스크롤(N):",
        "mouse.dlg.vscroll_screen": "한 번에 한 화면씩 스크롤(O)",
        "mouse.dlg.grp_hscroll": "가로 스크롤",
        "mouse.dlg.hscroll_desc": "휠을 기울일 때 한 번에 스크롤할 문자 수(H):",
        "mouse.dlg.notice_applied": "마우스 속성 설정이 적용되었습니다.",
        # --- Default Programs Page ---
        "defp.title": "기본 프로그램",
        "defp.subtitle": "gio mime을 통해 웹 브라우저, 파일 관리자, 텍스트 편집기, 사진 뷰어, 동영상 및 오디오 기본 앱을 확인하고 전환합니다.",
        "defp.sec_apps": "카테고리별 기본 응용 프로그램 설정",
        "defp.sec_companions": "Aero7 제품군 및 PotPlayer 설치 상태",
        "defp.cat.browser": "웹 브라우저",
        "defp.cat.browser_desc": "HTTP / HTTPS 링크 및 HTML 웹 페이지",
        "defp.cat.files": "파일 관리자",
        "defp.cat.files_desc": "폴더(inode/directory) 및 휴지통",
        "defp.cat.editor": "텍스트 편집기",
        "defp.cat.editor_desc": "일반 텍스트 문서(text/plain)",
        "defp.cat.photos": "사진 뷰어",
        "defp.cat.photos_desc": "PNG, JPEG, WebP, GIF, BMP, SVG 이미지",
        "defp.cat.video": "동영상 플레이어",
        "defp.cat.video_desc": "MP4, MKV, WebM, AVI, MOV, WMV 동영상",
        "defp.cat.audio": "음악 및 오디오 플레이어",
        "defp.cat.audio_desc": "MP3, FLAC, WAV, OGG, Opus, AAC 오디오",
        "defp.none_set": "설정되지 않음",
        "defp.no_candidates": "등록된 앱이 없습니다",
        "defp.mime_count_fmt": "{n}개 형식 연결",
        "defp.comp.explorer": "Aero7 파일 탐색기",
        "defp.comp.photoviewer": "Aero7 사진 뷰어",
        "defp.comp.notepad": "Aero7 메모장",
        "defp.comp.potplayer": "PotPlayer Linux",
        "defp.status_installed": "설치됨",
        "defp.status_not_installed": "미설치",
        "defp.btn_restore_aero7": "Aero7 제품군 기본 연결 복원",
        "defp.btn_set_potplayer": "PotPlayer를 기본 미디어 플레이어로 설정",
        "defp.btn_gnome": "GNOME 기본 앱 설정 열기...",
        "defp.notice_applied": "기본 {category}이(가) \"{app}\"(으)로 설정되었습니다 ({n}개 MIME 형식 업데이트).",
        "defp.notice_failed": "gio mime을 통해 기본 {category}을(를) 업데이트하지 못했습니다.",
        "defp.notice_aero7_restored": "Aero7 제품군 기본 연결을 복원했습니다 ({n}개 카테고리 업데이트).",
        "defp.notice_aero7_none": "적용할 설치된 Aero7 앱 항목을 찾지 못했습니다.",
        "defp.notice_potplayer_set": "PotPlayer Linux가 기본 동영상 및 오디오 플레이어로 설정되었습니다.",
        "defp.notice_potplayer_missing": "PotPlayer Linux(org.potplayer.Linux.desktop)가 설치되어 있지 않습니다.",
        # --- M10.3 / M10.4 Win7 4-Tab Sound Dialog & De-Cardified Hardware Pages ---
        "snd.dlg.title": "소리",
        "snd.dlg.tab_playback": "재생",
        "snd.dlg.tab_recording": "녹음",
        "snd.dlg.tab_sounds": "소리",
        "snd.dlg.tab_communications": "통신",
        "snd.dlg.playback_desc": "설정을 수정할 재생 장치를 아래에서 선택하십시오:",
        "snd.dlg.recording_desc": "설정을 수정할 녹음 장치를 아래에서 선택하십시오:",
        "snd.dlg.dev_default": "기본 장치",
        "snd.dlg.dev_ready": "준비됨",
        "snd.dlg.dev_muted_tag": "(음소거됨)",
        "snd.dlg.speakers_generic": "스피커",
        "snd.dlg.mic_generic": "마이크",
        "snd.dlg.btn_configure": "구성(C)",
        "snd.dlg.btn_set_default": "기본값으로 설정(S)",
        "snd.dlg.btn_properties": "속성(P)",
        "snd.dlg.dev_props_title": "{name} 속성",
        "snd.dlg.dev_props_levels": "수준",
        "snd.dlg.dev_props_general": "일반",
        "snd.dlg.dev_props_device": "장치:",
        "snd.dlg.dev_props_status": "상태:",
        "snd.dlg.dev_props_engine": "오디오 엔진:",
        "snd.dlg.dev_props_test": "테스트 소리",
        "snd.dlg.sounds_intro": "소리 구성표는 Windows 및 프로그램의 이벤트에 적용되는 소리 집합입니다. 기존 구성표를 선택하거나 수정한 구성표를 저장할 수 있습니다.",
        "snd.dlg.sounds_change_hint": "소리를 변경하려면 다음 목록에서 프로그램 이벤트를 클릭한 다음 적용할 소리를 선택하십시오. 변경 내용을 새 소리 구성표로 저장할 수 있습니다.",
        "snd.dlg.scheme_accel": "소리 구성표(H):",
        "snd.dlg.btn_save_as_accel": "다른 이름으로 저장(V)...",
        "snd.dlg.btn_delete_accel": "삭제(D)",
        "snd.dlg.play_startup_accel": "Windows 시작 소리 재생(P)",
        "snd.dlg.events_accel": "프로그램 이벤트(E):",
        "snd.dlg.tree_root_windows": "Windows",
        "snd.dlg.sounds_file_accel": "소리(S):",
        "snd.dlg.btn_test_t": "테스트(T)",
        "snd.dlg.btn_browse_b": "찾아보기(B)...",
        "snd.dlg.comm_intro": "PC를 사용하여 전화를 걸거나 받을 때 Windows에서 자동으로 다른 소리의 볼륨을 조절할 수 있습니다.",
        "snd.dlg.comm_prompt": "Windows에서 통신 활동을 감지하는 경우:",
        "snd.dlg.comm_mute": "다른 모든 소리 음소거(M)",
        "snd.dlg.comm_reduce_80": "다른 소리의 볼륨을 80% 줄임(R)",
        "snd.dlg.comm_reduce_50": "다른 소리의 볼륨을 50% 줄임(E)",
        "snd.dlg.comm_none": "아무 작업도 안 함(D)",
        "snd.dlg.notice_applied": "소리 설정이 적용되었습니다.",
        "snd.dlg.notice_configure_tested": "\"{name}\"에서 스테레오 테스트 소리를 재생했습니다.",
        "snd.hub.manage_devices": "오디오 장치 관리",
        "snd.hub.manage_devices_desc": "스피커, 헤드폰, 마이크 및 기본 재생/녹음 장치를 구성합니다.",
        "snd.hub.change_sounds": "시스템 소리 변경",
        "snd.hub.change_sounds_desc": "Windows 7 소리 구성표를 선택하고 개별 프로그램 이벤트 소리와 시작 소리를 설정합니다.",
        "snd.hub.adjust_volume": "시스템 볼륨 조절",
        "snd.hub.adjust_volume_desc": "출력/입력 장치 볼륨 수준을 조절하고 테스트 소리를 재생하거나 통신 볼륨 감소를 설정합니다.",
        "snd.hub.quick_summary": "현재 오디오 요약 및 구성표 빠른 전환",
        "snd.hub.customize_events_link": "이벤트 소리 사용자 지정...",
        "snd.hub.recording_link": "녹음 장치...",
        "snd.hub.comm_link": "통신 설정...",
        "disp.win7_heading": "화면의 내용을 더 쉽게 읽을 수 있도록 만들기",
        "disp.win7_intro": "다음 옵션 중 하나를 선택하여 화면의 텍스트 및 기타 항목의 크기를 변경할 수 있습니다.",
        "disp.preview_label": "미리 보기",
        "disp.btn_apply": "적용(A)",
        "disp.notice_scale_applied": "디스플레이 텍스트 배율이 {pct}%로 적용되었습니다.",
        "disp.sidebar_resolution": "해상도 조정",
        "disp.sidebar_settings": "디스플레이 설정 변경",
        "disp.custom_dpi_link": "사용자 지정 텍스트 크기 설정(DPI)",
        "mouse.hub.props_title": "마우스 설정 변경",
        "mouse.hub.props_desc": "기본 4탭 '마우스 속성' 창을 열어 단추, 두 번 클릭 속도, 포인터, 동작 및 휠을 설정합니다.",
        "mouse.hub.pointers_title": "마우스 포인터 모양 변경",
        "mouse.hub.pointers_desc": "Windows Aero 포인터 구성표를 선택하고 15개 역할의 사용자 지정 커서 및 그림자를 설정합니다.",
        "mouse.hub.wheel_title": "포인터 동작 및 휠 스크롤 변경",
        "mouse.hub.wheel_desc": "포인터 속도, 정확도 향상, Ctrl 위치 표시 및 세로/가로 휠 스크롤을 조정합니다.",
        "mouse.hub.quick_sec": "마우스 및 커서 빠른 조절",
        "defp.win7_heading": "Windows에서 기본적으로 사용하는 프로그램 선택",
        "defp.entry_set_default": "기본 프로그램 설정",
        "defp.entry_set_default_desc": "프로그램이 열 수 있는 모든 파일 형식 및 프로토콜의 기본 프로그램으로 설정합니다.",
        "defp.entry_assoc": "파일 형식 또는 프로토콜을 프로그램과 연결",
        "defp.entry_assoc_desc": "파일 형식 또는 프로토콜(예: .mp3 또는 http://)을 항상 특정 프로그램에서 열도록 설정합니다.",
        "defp.entry_aero7": "Aero7 제품군 기본 프로그램 복원",
        "defp.entry_aero7_desc": "Aero7 탐색기, 메모장, 사진 뷰어를 폴더, 텍스트 및 이미지의 기본 프로그램으로 설정합니다.",
        "defp.entry_access": "프로그램 액세스 및 컴퓨터 기본값 설정",
        "defp.entry_access_desc": "미디어 및 데스크톱 기본 앱 액세스를 제어합니다 (PotPlayer Linux 및 GNOME 기본 앱 지원).",
        "defp.col_category": "범주",
        "defp.col_current": "현재 기본 프로그램",
    },
}


# ---------------------------------------------------------------------------
# Shared Low-Level Helpers (GSettings, Subprocess, Widget Cleanup, Timers)
# ---------------------------------------------------------------------------

def _c_env() -> dict[str, str]:
    env = os.environ.copy()
    env["LC_ALL"] = "C"
    env["LANG"] = "C"
    return env


def _run_cmd(cmd: list[str], timeout: float = 3.0) -> tuple[int, str]:
    try:
        proc = subprocess.run(
            cmd,
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=timeout,
            env=_c_env(),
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


def load_gsettings_schema(schema_id: str) -> Gio.Settings | None:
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


def _schedule_debounced(
    win: Any,
    timer_key: str,
    delay_ms: int,
    callback: Callable[[], None],
) -> None:
    timers: dict[str, int] = getattr(win, "_hw_timers", None)
    if timers is None:
        timers = {}
        win._hw_timers = timers
    old_id = timers.pop(timer_key, 0)
    if old_id:
        try:
            GLib.source_remove(old_id)
        except Exception:
            pass

    def _fire() -> bool:
        timers.pop(timer_key, None)
        callback()
        return False

    timers[timer_key] = GLib.timeout_add(delay_ms, _fire)


def cleanup_hardware_timers(win: Any) -> None:
    """Cancel any pending debounced slider timers on window close."""
    timers: dict[str, int] | None = getattr(win, "_hw_timers", None)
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
# Backend 1: Audio (PipeWire wpctl + PulseAudio pactl) & Sound Themes
# ---------------------------------------------------------------------------

def _parse_wpctl_volume(text: str) -> tuple[int, bool] | None:
    m = re.search(r"Volume:\s*([0-9]+(?:\.[0-9]+)?)", text)
    if not m:
        return None
    vol = int(round(float(m.group(1)) * 100.0))
    vol = max(0, min(150, vol))
    muted = "[MUTED]" in text.upper()
    return vol, muted


def _parse_wpctl_status(text: str) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    sinks: list[dict[str, Any]] = []
    sources: list[dict[str, Any]] = []
    in_audio = False
    section: str | None = None

    for raw_line in text.splitlines():
        if not raw_line.strip():
            section = None
            continue
        # Top-level category headings have no leading tree characters or spaces
        if not raw_line[0].isspace() and raw_line[0] not in "│├└─":
            head = raw_line.strip().lower()
            in_audio = head == "audio"
            section = None
            continue
        if not in_audio:
            continue

        cleaned = re.sub(r"^[│├└─\s]+", "", raw_line).strip()
        if not cleaned:
            section = None
            continue
        low = cleaned.lower()
        if low.endswith(":"):
            if low == "sinks:":
                section = "sinks"
            elif low == "sources:":
                section = "sources"
            else:
                section = None
            continue

        if section in ("sinks", "sources"):
            m = re.match(r"^(\*)?\s*(\d+)\.\s+(.+?)(?:\s+\[(.*)\])?$", cleaned)
            if m:
                bracket = m.group(4) or ""
                vol_val: int | None = None
                muted_val: bool | None = None
                if bracket:
                    vm = re.search(r"vol:\s*([0-9]+(?:\.[0-9]+)?)", bracket, re.IGNORECASE)
                    if vm:
                        vol_val = max(0, min(150, int(round(float(vm.group(1)) * 100.0))))
                    muted_val = "MUTED" in bracket.upper()
                item: dict[str, Any] = {
                    "id": m.group(2),
                    "name": m.group(3).strip(),
                    "default": bool(m.group(1)),
                }
                if vol_val is not None:
                    item["volume"] = vol_val
                if muted_val is not None:
                    item["muted"] = muted_val
                if section == "sinks":
                    sinks.append(item)
                else:
                    sources.append(item)

    return sinks, sources


def _parse_pactl_devices(text: str, default_name: str, skip_monitors: bool = False) -> list[dict[str, Any]]:
    devices: list[dict[str, Any]] = []
    fallback_monitors: list[dict[str, Any]] = []
    blocks = re.split(r"(?m)^(?:Sink|Source)\s+#\d+\s*$", text)
    for blk in blocks[1:]:
        name_m = re.search(r"^\s*Name:\s*(.+)$", blk, re.MULTILINE)
        if not name_m:
            continue
        dev_name = name_m.group(1).strip()
        desc_m = re.search(r"^\s*Description:\s*(.+)$", blk, re.MULTILINE)
        desc = desc_m.group(1).strip() if desc_m else dev_name
        mute_m = re.search(r"^\s*Mute:\s*(\w+)", blk, re.MULTILINE)
        muted = bool(mute_m and mute_m.group(1).lower() == "yes")
        vol_m = re.search(r"^\s*Volume:.*?(\d+)%", blk, re.MULTILINE)
        vol = int(vol_m.group(1)) if vol_m else 50
        item = {
            "id": dev_name,
            "name": desc,
            "default": dev_name == default_name,
            "volume": max(0, min(150, vol)),
            "muted": muted,
        }
        if skip_monitors and (dev_name.endswith(".monitor") or desc.lower().startswith("monitor of ")):
            fallback_monitors.append(item)
        else:
            devices.append(item)

    return devices if devices else fallback_monitors


def collect_audio_state() -> dict[str, Any]:
    state: dict[str, Any] = {
        "available": False,
        "backend": "",
        "sinks": [],
        "sources": [],
        "output_vol": 65,
        "output_muted": False,
        "input_vol": 65,
        "input_muted": False,
    }

    wpctl = shutil.which("wpctl")
    if wpctl:
        rc_st, out_st = _run_cmd([wpctl, "status"])
        rc_sv, out_sv = _run_cmd([wpctl, "get-volume", "@DEFAULT_AUDIO_SINK@"])
        rc_iv, out_iv = _run_cmd([wpctl, "get-volume", "@DEFAULT_AUDIO_SOURCE@"])
        sinks, sources = _parse_wpctl_status(out_st) if rc_st == 0 else ([], [])
        sv = _parse_wpctl_volume(out_sv) if rc_sv == 0 else None
        iv = _parse_wpctl_volume(out_iv) if rc_iv == 0 else None
        if sinks or sv is not None:
            state["available"] = True
            state["backend"] = "wpctl"
            state["sinks"] = sinks
            state["sources"] = sources
            if sv is not None:
                state["output_vol"], state["output_muted"] = sv
            if iv is not None:
                state["input_vol"], state["input_muted"] = iv
            for sk in sinks:
                if "volume" not in sk:
                    sk["volume"] = state["output_vol"] if sk.get("default") else 65
                if "muted" not in sk:
                    sk["muted"] = state["output_muted"] if sk.get("default") else False
            for sr in sources:
                if "volume" not in sr:
                    sr["volume"] = state["input_vol"] if sr.get("default") else 65
                if "muted" not in sr:
                    sr["muted"] = state["input_muted"] if sr.get("default") else False
            return state

    pactl = shutil.which("pactl")
    if pactl:
        rc_info, out_info = _run_cmd([pactl, "info"])
        if rc_info == 0:
            ds_m = re.search(r"^Default Sink:\s*(.+)$", out_info, re.MULTILINE)
            di_m = re.search(r"^Default Source:\s*(.+)$", out_info, re.MULTILINE)
            def_sink = ds_m.group(1).strip() if ds_m else ""
            def_src = di_m.group(1).strip() if di_m else ""
            _, out_sinks = _run_cmd([pactl, "list", "sinks"])
            _, out_srcs = _run_cmd([pactl, "list", "sources"])
            sinks = _parse_pactl_devices(out_sinks, def_sink, skip_monitors=False)
            sources = _parse_pactl_devices(out_srcs, def_src, skip_monitors=True)
            state["available"] = True
            state["backend"] = "pactl"
            state["sinks"] = sinks
            state["sources"] = sources
            for s in sinks:
                if s["default"]:
                    state["output_vol"] = s["volume"]
                    state["output_muted"] = s["muted"]
                    break
            for s in sources:
                if s["default"]:
                    state["input_vol"] = s["volume"]
                    state["input_muted"] = s["muted"]
                    break
            return state

    return state


def _apply_audio_volume(
    backend: str,
    is_input: bool,
    pct: int,
    device_id: str | None = None,
) -> None:
    pct = max(0, min(100, int(pct)))
    if backend == "wpctl":
        exe = shutil.which("wpctl")
        if exe:
            target = str(device_id) if device_id else ("@DEFAULT_AUDIO_SOURCE@" if is_input else "@DEFAULT_AUDIO_SINK@")
            _run_cmd([exe, "set-volume", "-l", "1.0", target, f"{pct / 100.0:.2f}"])
            return
    exe = shutil.which("pactl")
    if exe:
        sub = "set-source-volume" if is_input else "set-sink-volume"
        target = str(device_id) if device_id else ("@DEFAULT_SOURCE@" if is_input else "@DEFAULT_SINK@")
        _run_cmd([exe, sub, target, f"{pct}%"])


def _apply_audio_mute(
    backend: str,
    is_input: bool,
    muted: bool,
    device_id: str | None = None,
) -> None:
    flag = "1" if muted else "0"
    if backend == "wpctl":
        exe = shutil.which("wpctl")
        if exe:
            target = str(device_id) if device_id else ("@DEFAULT_AUDIO_SOURCE@" if is_input else "@DEFAULT_AUDIO_SINK@")
            _run_cmd([exe, "set-mute", target, flag])
            return
    exe = shutil.which("pactl")
    if exe:
        sub = "set-source-mute" if is_input else "set-sink-mute"
        target = str(device_id) if device_id else ("@DEFAULT_SOURCE@" if is_input else "@DEFAULT_SINK@")
        _run_cmd([exe, sub, target, flag])


def _apply_default_audio_device(backend: str, is_input: bool, device_id: str) -> None:
    if not device_id:
        return
    if backend == "wpctl":
        exe = shutil.which("wpctl")
        if exe:
            _run_cmd([exe, "set-default", str(device_id)])
            return
    exe = shutil.which("pactl")
    if exe:
        sub = "set-default-source" if is_input else "set-default-sink"
        _run_cmd([exe, sub, str(device_id)])


def _aero7_config_dir() -> Path:
    return Path.home() / ".config" / "aero7-glass"


def _sound_schemes_path() -> Path:
    return _aero7_config_dir() / "sound-schemes.json"


def _sound_prefs_path() -> Path:
    return _aero7_config_dir() / "sound-prefs.json"


def _startup_sound_desktop_path() -> Path:
    return Path.home() / ".config" / "autostart" / "aero7-startup-sound.desktop"


def _legacy_login_sound_desktop_path() -> Path:
    return Path.home() / ".config" / "autostart" / "aero7-login-sound.desktop"


def _mouse_prefs_path() -> Path:
    return _aero7_config_dir() / "mouse-prefs.json"


def _cursor_schemes_path() -> Path:
    return _aero7_config_dir() / "cursor-schemes.json"


def _read_json_dict(path: Path, default: dict[str, Any]) -> dict[str, Any]:
    if not path.is_file():
        return copy.deepcopy(default)
    try:
        raw = json.loads(path.read_text(encoding="utf-8"))
        if isinstance(raw, dict):
            merged = copy.deepcopy(default)
            merged.update(raw)
            return merged
    except Exception:
        pass
    return copy.deepcopy(default)


def _write_json_dict(path: Path, data: dict[str, Any]) -> bool:
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        payload = json.dumps(data, ensure_ascii=False, indent=2) + "\n"
        tmp = path.with_suffix(path.suffix + ".tmp")
        tmp.write_bytes(payload.replace("\r\n", "\n").encode("utf-8"))
        os.replace(tmp, path)
        return True
    except Exception:
        return False


def _hw_translate(key: str, lang: str | None = None, **kwargs: Any) -> str:
    use_lang = lang
    if not use_lang:
        try:
            use_lang = detect_theme_language(load_aero7_gsettings())
        except Exception:
            use_lang = "en"
    table = HW_STRINGS.get(use_lang) or HW_STRINGS.get("en", {})
    raw = table.get(key) or HW_STRINGS.get("en", {}).get(key) or key
    if kwargs:
        try:
            return raw.format(**kwargs)
        except Exception:
            return raw
    return raw


def _sanitize_scheme_id(name: str, prefix: str, existing: set[str] | None = None) -> str:
    cleaned = re.sub(r"[^A-Za-z0-9_-]+", "-", (name or "").strip()).strip("-_")
    if not cleaned:
        digest = hashlib.sha1((name or "custom").encode("utf-8")).hexdigest()[:8]
        cleaned = f"Custom-{digest}"
    else:
        # Append short hash if non-ASCII chars were stripped so distinct CJK names never collide
        if any(ord(ch) > 127 for ch in (name or "")):
            digest = hashlib.sha1(name.encode("utf-8")).hexdigest()[:6]
            cleaned = f"{cleaned[:28]}-{digest}"
        else:
            cleaned = cleaned[:36]
    base_id = f"{prefix}{cleaned}"
    taken = existing or set()
    cand = base_id
    idx = 2
    while cand in taken:
        cand = f"{base_id}-{idx}"
        idx += 1
    return cand


def _sound_search_roots() -> list[Path]:
    return [
        Path.home() / ".local" / "share" / "sounds",
        Path("/usr/local/share/sounds"),
        Path("/usr/share/sounds"),
    ]


def _load_sound_schemes_store() -> dict[str, Any]:
    store = _read_json_dict(
        _sound_schemes_path(),
        {
            "version": 1,
            "active_scheme": "Aero7-Sounds",
            "custom_schemes": {},
            "scheme_overrides": {},
        },
    )
    if not isinstance(store.get("custom_schemes"), dict):
        store["custom_schemes"] = {}
    if not isinstance(store.get("scheme_overrides"), dict):
        store["scheme_overrides"] = {}
    return store


def _save_sound_schemes_store(store: dict[str, Any]) -> bool:
    return _write_json_dict(_sound_schemes_path(), store)


SOUND_COMM_ACTIONS: tuple[str, ...] = ("mute", "reduce_80", "reduce_50", "none")


def _load_sound_prefs() -> dict[str, Any]:
    return _read_json_dict(
        _sound_prefs_path(),
        {
            "version": 1,
            "play_startup_sound": True,
            "startup_sound_file": "",
            "communications_action": "reduce_80",
        },
    )


def _save_sound_prefs(prefs: dict[str, Any]) -> bool:
    return _write_json_dict(_sound_prefs_path(), prefs)


def get_sound_communications_action() -> str:
    """Read Win7 Communications attenuation preference from ~/.config/aero7-glass/sound-prefs.json."""
    prefs = _load_sound_prefs()
    act = str(prefs.get("communications_action") or "reduce_80").strip()
    return act if act in SOUND_COMM_ACTIONS else "reduce_80"


def set_sound_communications_action(action: str) -> bool:
    """Persist Win7 Communications attenuation preference to ~/.config/aero7-glass/sound-prefs.json."""
    clean = action if action in SOUND_COMM_ACTIONS else "reduce_80"
    prefs = _load_sound_prefs()
    prefs["communications_action"] = clean
    return _save_sound_prefs(prefs)


def _list_scheme_sound_files(scheme_id: str) -> list[Path]:
    """Enumerate available .wav/.oga/.ogg/.flac audio files for the Sounds tab dropdown."""
    search_dirs: list[str] = []
    if scheme_id and scheme_id != NO_SOUNDS_SCHEME_ID:
        search_dirs.append(scheme_id)
    for fb in ("Aero7-Sounds", "freedesktop"):
        if fb not in search_dirs:
            search_dirs.append(fb)
    seen_names: set[str] = set()
    files: list[Path] = []
    roots = _sound_search_roots()
    for tn in search_dirs:
        for root in roots:
            stereo = root / tn / "stereo"
            if not stereo.is_dir():
                continue
            try:
                for p in sorted(stereo.iterdir(), key=lambda x: x.name.lower()):
                    if p.is_file() and p.suffix.lower() in SOUND_EXTS and p.name.lower() not in seen_names:
                        seen_names.add(p.name.lower())
                        files.append(p)
            except OSError:
                continue
    return files


def _split_audio_device_display(
    raw_name: str,
    is_input: bool,
    backend: str,
    t: Callable[..., str],
) -> tuple[str, str, str]:
    """Return (friendly_title, hardware_subtitle, icon_name) matching Win7 mmsys.cpl 3-line rows."""
    clean = (raw_name or "").strip()
    low = clean.lower()
    if is_input:
        icon_name = "audio-input-microphone"
        generic = t("snd.dlg.mic_generic")
    else:
        if any(k in low for k in ("headphone", "headset", "earphone", "earbud", "airpod")):
            icon_name = "audio-headphones"
        elif any(k in low for k in ("hdmi", "displayport", "digital", "spdif", "iec958")):
            icon_name = "video-display"
        else:
            icon_name = "audio-speakers"
        generic = t("snd.dlg.speakers_generic")

    if not clean:
        return generic, backend or "PipeWire", icon_name
    if len(clean) > 34 or "/" in clean or "(" in clean:
        return generic, clean, icon_name
    return clean, (f"PipeWire ({backend})" if backend == "wpctl" else (f"PulseAudio ({backend})" if backend else "High Definition Audio")), icon_name


def _read_autostart_enabled(desktop_path: Path) -> bool | None:
    if not desktop_path.is_file():
        return None
    cp = configparser.ConfigParser(interpolation=None)
    try:
        cp.read(desktop_path, encoding="utf-8")
        if not cp.has_section("Desktop Entry"):
            return True
        if cp.has_option("Desktop Entry", "Hidden"):
            if cp.get("Desktop Entry", "Hidden").strip().lower() == "true":
                return False
        if cp.has_option("Desktop Entry", "X-GNOME-Autostart-enabled"):
            if cp.get("Desktop Entry", "X-GNOME-Autostart-enabled").strip().lower() == "false":
                return False
        return True
    except Exception:
        return None


def _patch_desktop_autostart_state(desktop_path: Path, enabled: bool) -> None:
    if not desktop_path.is_file():
        return
    try:
        lines = desktop_path.read_text(encoding="utf-8", errors="replace").splitlines()
    except OSError:
        return
    out: list[str] = []
    saw_hidden = False
    saw_gnome = False
    hidden_val = "false" if enabled else "true"
    gnome_val = "true" if enabled else "false"
    for line in lines:
        stripped = line.strip()
        if stripped.startswith("Hidden="):
            out.append(f"Hidden={hidden_val}")
            saw_hidden = True
        elif stripped.startswith("X-GNOME-Autostart-enabled="):
            out.append(f"X-GNOME-Autostart-enabled={gnome_val}")
            saw_gnome = True
        else:
            out.append(line)
    if not saw_hidden:
        out.append(f"Hidden={hidden_val}")
    if not saw_gnome:
        out.append(f"X-GNOME-Autostart-enabled={gnome_val}")
    try:
        desktop_path.write_bytes(("\n".join(out) + "\n").encode("utf-8"))
    except OSError:
        pass


def is_startup_sound_enabled() -> bool:
    """Detect whether the Aero7 Windows Startup chime autostart entry is enabled."""
    primary = _read_autostart_enabled(_startup_sound_desktop_path())
    if primary is not None:
        return primary
    legacy = _read_autostart_enabled(_legacy_login_sound_desktop_path())
    if legacy is not None:
        return legacy
    prefs = _load_sound_prefs()
    if "play_startup_sound" in prefs:
        return bool(prefs["play_startup_sound"])
    return find_sound_event_file("Aero7-Sounds", "system-ready") is not None


def set_startup_sound_enabled(enabled: bool, *, scheme_id: str | None = None) -> bool:
    """Toggle ~/.config/autostart/aero7-startup-sound.desktop and sync sound-prefs.json."""
    target_scheme = scheme_id
    if not target_scheme or target_scheme == NO_SOUNDS_SCHEME_ID:
        target_scheme = "Aero7-Sounds"
    wav_path, _kind = resolve_sound_event_file(target_scheme, "system-ready")
    if wav_path is None:
        wav_path = find_sound_event_file("Aero7-Sounds", "system-ready")
    wav_str = str(
        wav_path
        if wav_path is not None
        else (Path.home() / ".local" / "share" / "sounds" / "Aero7-Sounds" / "stereo" / "system-ready.wav")
    )
    quoted_wav = wav_str.replace("'", "'\"'\"'")
    exec_cmd = (
        f"sh -c 'if [ -f \"{wav_str}\" ]; then "
        f"if command -v paplay >/dev/null 2>&1; then paplay \"{wav_str}\"; "
        f"elif command -v pw-play >/dev/null 2>&1; then pw-play \"{wav_str}\"; "
        f"elif command -v canberra-gtk-play >/dev/null 2>&1; then canberra-gtk-play -f \"{wav_str}\"; fi; fi'"
    )
    if "'" in wav_str or '"' in wav_str:
        exec_cmd = (
            f"sh -c 'f={quoted_wav}; [ -f \"$f\" ] && "
            f"(paplay \"$f\" 2>/dev/null || pw-play \"$f\" 2>/dev/null || canberra-gtk-play -f \"$f\" 2>/dev/null)'"
        )
    hidden_val = "false" if enabled else "true"
    gnome_val = "true" if enabled else "false"
    desktop_content = (
        "[Desktop Entry]\n"
        "Type=Application\n"
        "Name=Aero7 Startup Chime\n"
        f"Exec={exec_cmd}\n"
        "OnlyShowIn=GNOME;\n"
        f"Hidden={hidden_val}\n"
        f"X-GNOME-Autostart-enabled={gnome_val}\n"
        "NoDisplay=true\n"
    )
    ok = True
    try:
        sp = _startup_sound_desktop_path()
        sp.parent.mkdir(parents=True, exist_ok=True)
        sp.write_bytes(desktop_content.encode("utf-8"))
    except OSError:
        ok = False

    # Prevent duplicate chime playback if legacy aero7-login-sound.desktop exists
    legacy = _legacy_login_sound_desktop_path()
    if legacy.is_file():
        _patch_desktop_autostart_state(legacy, False)

    prefs = _load_sound_prefs()
    prefs["play_startup_sound"] = bool(enabled)
    prefs["startup_sound_file"] = wav_str
    _save_sound_prefs(prefs)
    return ok


def discover_sound_themes() -> list[dict[str, Any]]:
    roots = _sound_search_roots()
    found: dict[str, dict[str, Any]] = {}
    for root in roots:
        if not root.is_dir():
            continue
        try:
            entries = sorted(root.iterdir(), key=lambda p: p.name.lower())
        except OSError:
            continue
        for d in entries:
            if not d.is_dir() or d.name.startswith("."):
                continue
            stereo = d / "stereo"
            idx_file = d / "index.theme"
            if not stereo.is_dir() and not idx_file.is_file():
                continue
            count = 0
            if stereo.is_dir():
                try:
                    count = sum(
                        1
                        for f in stereo.iterdir()
                        if f.is_file() and f.suffix.lower() in SOUND_EXTS
                    )
                except OSError:
                    count = 0
            if d.name in found:
                # Merge sound count if user dir overrides system dir
                if count > found[d.name]["count"]:
                    found[d.name]["count"] = count
                continue
            disp_name = d.name
            if idx_file.is_file():
                cp = configparser.ConfigParser(interpolation=None)
                try:
                    cp.read(idx_file, encoding="utf-8")
                    if cp.has_option("Sound Theme", "Name"):
                        disp_name = cp.get("Sound Theme", "Name").strip() or d.name
                except Exception:
                    pass
            found[d.name] = {
                "id": d.name,
                "label": disp_name,
                "path": d,
                "count": count,
            }

    themes = list(found.values())
    themes.sort(
        key=lambda x: (
            0 if x["id"] == "Aero7-Sounds" else (1 if x["id"] == "freedesktop" else 2),
            x["id"].lower(),
        )
    )
    return themes


def _materialize_sound_scheme_dir(
    dir_name: str,
    display_name: str,
    base_scheme: str,
    overrides: dict[str, str],
) -> Path | None:
    """Materialize ~/.local/share/sounds/<dir_name>/stereo/ + index.theme with LF line endings."""
    base_dir = Path.home() / ".local" / "share" / "sounds" / dir_name
    stereo_dir = base_dir / "stereo"
    try:
        stereo_dir.mkdir(parents=True, exist_ok=True)
    except OSError:
        return None

    # Build clean Freedesktop Inherits chain (never self-referential)
    inherits_chain: list[str] = []
    for cand in (base_scheme, "Aero7-Sounds", "freedesktop"):
        if cand and cand != NO_SOUNDS_SCHEME_ID and cand != dir_name and cand not in inherits_chain:
            inherits_chain.append(cand)
    inherits_line = ",".join(inherits_chain) if inherits_chain else "freedesktop"

    index_txt = (
        "[Sound Theme]\n"
        f"Name={display_name}\n"
        "Comment=Aero7 Custom Sound Scheme\n"
        "Directories=stereo\n"
        f"Inherits={inherits_line}\n"
        "\n"
        "[stereo]\n"
        "OutputProfile=stereo\n"
    )
    try:
        (base_dir / "index.theme").write_bytes(index_txt.encode("utf-8"))
    except OSError:
        return None

    # Clean stale event files inside our managed overlay directory before re-linking
    valid_overrides: dict[str, Path] = {}
    for ev_id, raw_path in (overrides or {}).items():
        if not ev_id or not raw_path:
            continue
        src = Path(raw_path)
        if src.is_file():
            valid_overrides[ev_id] = src

    try:
        for existing in list(stereo_dir.iterdir()):
            if existing.is_file() or existing.is_symlink():
                try:
                    existing.unlink()
                except OSError:
                    pass
    except OSError:
        pass

    for ev_id, src in valid_overrides.items():
        ext = src.suffix.lower() if src.suffix.lower() in SOUND_EXTS else ".wav"
        dst = stereo_dir / f"{ev_id}{ext}"
        try:
            os.symlink(src.resolve(), dst)
        except OSError:
            try:
                shutil.copy2(src, dst)
            except OSError:
                pass

    return base_dir


def get_effective_event_overrides(scheme_id: str, store: dict[str, Any] | None = None) -> dict[str, str]:
    st = store if store is not None else _load_sound_schemes_store()
    if scheme_id in st["custom_schemes"]:
        ev = st["custom_schemes"][scheme_id].get("events")
        return dict(ev) if isinstance(ev, dict) else {}
    ov = st["scheme_overrides"].get(scheme_id)
    return dict(ov) if isinstance(ov, dict) else {}


def _sound_scheme_display_name(
    scheme_id: str,
    *,
    lang: str | None = None,
    store: dict[str, Any] | None = None,
    disk_by_id: dict[str, dict[str, Any]] | None = None,
) -> str:
    if scheme_id in BUILTIN_SOUND_SCHEME_KEYS:
        return _hw_translate(BUILTIN_SOUND_SCHEME_KEYS[scheme_id], lang=lang)
    st = store if store is not None else _load_sound_schemes_store()
    if scheme_id in st["custom_schemes"]:
        name = str(st["custom_schemes"][scheme_id].get("name") or "").strip()
        if name:
            return name
    if disk_by_id is None:
        disk_by_id = {th["id"]: th for th in discover_sound_themes()}
    if scheme_id in disk_by_id:
        return str(disk_by_id[scheme_id].get("label") or scheme_id)
    return scheme_id


def discover_sound_schemes(lang: str | None = None) -> list[dict[str, Any]]:
    """
    Build the full Win7 Sound Schemes catalog:
      1. No Sounds (__none__)
      2. Windows Default (Aero7-Sounds) + 6 Aero Theme Sound Schemes
      3. Other discovered system sound themes (e.g., freedesktop)
      4. User custom schemes persisted in ~/.config/aero7-glass/sound-schemes.json
    """
    disk_themes = discover_sound_themes()
    disk_by_id = {th["id"]: th for th in disk_themes}
    store = _load_sound_schemes_store()
    custom_map: dict[str, Any] = store.get("custom_schemes", {})
    schemes: list[dict[str, Any]] = []
    seen: set[str] = set()

    # 1. No Sounds + 7 Built-in Win7 Aero Theme Schemes
    for sid, label_key in BUILTIN_SOUND_SCHEMES:
        seen.add(sid)
        if sid == NO_SOUNDS_SCHEME_ID:
            schemes.append(
                {
                    "id": sid,
                    "label": _hw_translate(label_key, lang=lang),
                    "kind": "none",
                    "builtin": True,
                    "installed": True,
                    "path": None,
                    "count": 0,
                    "base_scheme": "",
                    "overrides": {},
                }
            )
            continue
        disk_info = disk_by_id.get(sid)
        overrides = get_effective_event_overrides(sid, store)
        schemes.append(
            {
                "id": sid,
                "label": _hw_translate(label_key, lang=lang),
                "kind": "builtin",
                "builtin": True,
                "installed": disk_info is not None,
                "path": disk_info["path"] if disk_info else None,
                "count": int(disk_info["count"]) if disk_info else 0,
                "base_scheme": "Aero7-Sounds" if sid != "Aero7-Sounds" else "freedesktop",
                "overrides": overrides,
            }
        )

    # 2. Other discovered system themes (excluding our internal *-Modified overlays and custom_map dirs)
    for th in disk_themes:
        tid = th["id"]
        if tid in seen or tid in custom_map:
            continue
        if tid.endswith("-Modified") and tid[:-9] in BUILTIN_SOUND_SCHEME_IDS:
            continue
        seen.add(tid)
        schemes.append(
            {
                "id": tid,
                "label": th["label"],
                "kind": "system",
                "builtin": True,
                "installed": True,
                "path": th["path"],
                "count": int(th["count"]),
                "base_scheme": "freedesktop",
                "overrides": get_effective_event_overrides(tid, store),
            }
        )

    # 3. User Custom Sound Schemes
    for cid, cdata in sorted(
        custom_map.items(),
        key=lambda kv: str(kv[1].get("name", kv[0])).lower(),
    ):
        if not isinstance(cdata, dict) or cid in seen:
            continue
        seen.add(cid)
        disk_info = disk_by_id.get(cid)
        ev_map = cdata.get("events") if isinstance(cdata.get("events"), dict) else {}
        schemes.append(
            {
                "id": cid,
                "label": str(cdata.get("name") or cid),
                "kind": "custom",
                "builtin": False,
                "installed": True,
                "path": disk_info["path"] if disk_info else (Path.home() / ".local" / "share" / "sounds" / cid),
                "count": max(len(ev_map), int(disk_info["count"]) if disk_info else 0),
                "base_scheme": str(cdata.get("base_scheme") or "Aero7-Sounds"),
                "overrides": dict(ev_map),
            }
        )

    return schemes


def get_active_sound_scheme_summary() -> tuple[str, str]:
    """
    Frozen cross-track contract (M9.4 -> Personalization summary card).
    Returns (scheme_id, localized_or_display_name) for the currently active sound scheme.
    """
    store = _load_sound_schemes_store()
    sound_gs = load_gsettings_schema("org.gnome.desktop.sound")
    scheme_id = str(store.get("active_scheme") or "Aero7-Sounds")

    if sound_gs is not None:
        ev_on = True
        if _schema_has_key(sound_gs, "event-sounds"):
            try:
                ev_on = bool(sound_gs.get_boolean("event-sounds"))
            except Exception:
                ev_on = True
        if not ev_on:
            return (NO_SOUNDS_SCHEME_ID, _hw_translate("snd.scheme.none"))
        if _schema_has_key(sound_gs, "theme-name"):
            try:
                gs_theme = (sound_gs.get_string("theme-name") or "").strip()
                if gs_theme:
                    if gs_theme.endswith("-Modified") and gs_theme[:-9] in BUILTIN_SOUND_SCHEME_IDS:
                        scheme_id = gs_theme[:-9]
                    else:
                        scheme_id = gs_theme
            except Exception:
                pass

    label = _sound_scheme_display_name(scheme_id, store=store)
    return (scheme_id, label)


def get_active_sound_scheme_id() -> str:
    """
    Frozen cross-track contract (M13 §1.3 -> Personalization theme matcher).
    Returns the active sound scheme ID (e.g. 'Aero7-Sounds', '__none__', or custom ID).
    """
    scheme_id, _label = get_active_sound_scheme_summary()
    return scheme_id


def apply_sound_scheme(scheme_id: str) -> bool:
    """
    Frozen cross-track contract (M9.4 -> Personalization themes & Sound page).
    Switch and persist active sound scheme:
      - "__none__": sets org.gnome.desktop.sound event-sounds = false
      - Built-in 7 Aero7 schemes, system schemes, or custom schemes (~/.config/aero7-glass/sound-schemes.json):
        sets event-sounds = true & theme-name (materializing ~/.local/share/sounds/<Scheme>/stereo/
        and index.theme whenever custom single-event overrides exist).
    """
    sid = (scheme_id or "").strip()
    if not sid:
        return False

    store = _load_sound_schemes_store()
    sound_gs = load_gsettings_schema("org.gnome.desktop.sound")

    if sid == NO_SOUNDS_SCHEME_ID:
        store["active_scheme"] = NO_SOUNDS_SCHEME_ID
        _save_sound_schemes_store(store)
        if sound_gs is not None and _schema_has_key(sound_gs, "event-sounds"):
            try:
                sound_gs.set_boolean("event-sounds", False)
            except Exception:
                return False
        return True

    custom_map: dict[str, Any] = store.get("custom_schemes", {})
    disk_by_id = {th["id"]: th for th in discover_sound_themes()}
    is_custom = sid in custom_map and isinstance(custom_map[sid], dict)
    is_builtin = sid in BUILTIN_SOUND_SCHEME_IDS
    is_disk = sid in disk_by_id

    if not (is_custom or is_builtin or is_disk):
        return False

    target_gs_theme = sid
    if is_custom:
        cdata = custom_map[sid]
        disp_name = str(cdata.get("name") or sid)
        base_scheme = str(cdata.get("base_scheme") or "Aero7-Sounds")
        overrides = cdata.get("events") if isinstance(cdata.get("events"), dict) else {}
        mat = _materialize_sound_scheme_dir(sid, disp_name, base_scheme, overrides)
        if mat is None:
            return False
        target_gs_theme = sid
    else:
        overrides = get_effective_event_overrides(sid, store)
        valid_ov = {k: v for k, v in overrides.items() if v and Path(v).is_file()}
        if valid_ov:
            mod_dir_name = f"{sid}-Modified"
            disp_name = _sound_scheme_display_name(sid, store=store, disk_by_id=disk_by_id)
            mat = _materialize_sound_scheme_dir(mod_dir_name, f"{disp_name} (Modified)", sid, valid_ov)
            if mat is not None:
                target_gs_theme = mod_dir_name

    store["active_scheme"] = sid
    _save_sound_schemes_store(store)

    if sound_gs is not None:
        try:
            if _schema_has_key(sound_gs, "event-sounds"):
                sound_gs.set_boolean("event-sounds", True)
            if _schema_has_key(sound_gs, "theme-name"):
                sound_gs.set_string("theme-name", target_gs_theme)
        except Exception:
            return False

    # Keep startup sound desktop entry synced to the newly active scheme if enabled
    if is_startup_sound_enabled():
        set_startup_sound_enabled(True, scheme_id=sid)

    return True


def save_custom_sound_scheme(
    name: str,
    base_scheme: str,
    overrides: dict[str, str],
    *,
    apply_now: bool = True,
) -> dict[str, Any] | None:
    """Save current sound scheme + custom event overrides to sound-schemes.json and materialize."""
    clean_name = (name or "").strip()
    if not clean_name:
        return None
    store = _load_sound_schemes_store()
    custom_map: dict[str, Any] = store.setdefault("custom_schemes", {})

    # Reuse ID if user overwrites an existing custom scheme with the same display name
    existing_id: str | None = None
    for cid, cdata in custom_map.items():
        if isinstance(cdata, dict) and str(cdata.get("name", "")).strip().lower() == clean_name.lower():
            existing_id = cid
            break

    base_clean = base_scheme
    if base_clean in custom_map and isinstance(custom_map[base_clean], dict):
        base_clean = str(custom_map[base_clean].get("base_scheme") or "Aero7-Sounds")
    if not base_clean or base_clean == NO_SOUNDS_SCHEME_ID:
        base_clean = "Aero7-Sounds"

    scheme_id = existing_id or _sanitize_scheme_id(
        clean_name,
        "Aero7-Custom-",
        existing=set(custom_map.keys()) | set(BUILTIN_SOUND_SCHEME_IDS),
    )
    clean_events = {
        str(k): str(v)
        for k, v in (overrides or {}).items()
        if k and v and (v == NO_SOUNDS_SCHEME_ID or Path(str(v)).is_file())
    }
    entry = {
        "id": scheme_id,
        "name": clean_name,
        "base_scheme": base_clean,
        "events": clean_events,
    }
    custom_map[scheme_id] = entry
    if not _save_sound_schemes_store(store):
        return None
    if apply_now:
        if not apply_sound_scheme(scheme_id):
            return None
    else:
        _materialize_sound_scheme_dir(scheme_id, clean_name, base_clean, clean_events)
    return entry


def delete_custom_sound_scheme(scheme_id: str) -> bool:
    """Delete a user-created custom sound scheme (built-in schemes cannot be deleted)."""
    if not scheme_id or scheme_id in BUILTIN_SOUND_SCHEME_IDS:
        return False
    store = _load_sound_schemes_store()
    custom_map: dict[str, Any] = store.get("custom_schemes", {})
    if scheme_id not in custom_map:
        return False
    custom_map.pop(scheme_id, None)
    was_active = store.get("active_scheme") == scheme_id
    if was_active:
        store["active_scheme"] = "Aero7-Sounds"
    _save_sound_schemes_store(store)

    # Remove materialized user sound theme directory safely
    mat_dir = Path.home() / ".local" / "share" / "sounds" / scheme_id
    if mat_dir.is_dir() and scheme_id.startswith("Aero7-Custom-"):
        try:
            shutil.rmtree(mat_dir)
        except OSError:
            pass

    if was_active:
        apply_sound_scheme("Aero7-Sounds")
    return True


def set_sound_event_override(scheme_id: str, event_id: str, audio_path: str | None) -> bool:
    """Bind or clear a custom audio file override for one program event in the active scheme."""
    if not scheme_id or not event_id:
        return False
    store = _load_sound_schemes_store()
    custom_map: dict[str, Any] = store.setdefault("custom_schemes", {})
    overrides_map: dict[str, Any] = store.setdefault("scheme_overrides", {})

    if scheme_id == NO_SOUNDS_SCHEME_ID:
        # Promote No Sounds to Aero7-Sounds override if user binds a custom event sound
        scheme_id = "Aero7-Sounds"

    if scheme_id in custom_map and isinstance(custom_map[scheme_id], dict):
        ev_dict = custom_map[scheme_id].setdefault("events", {})
        if not isinstance(ev_dict, dict):
            ev_dict = {}
            custom_map[scheme_id]["events"] = ev_dict
        if audio_path:
            ev_dict[event_id] = str(audio_path)
        else:
            ev_dict.pop(event_id, None)
    else:
        ev_dict = overrides_map.setdefault(scheme_id, {})
        if not isinstance(ev_dict, dict):
            ev_dict = {}
            overrides_map[scheme_id] = ev_dict
        if audio_path:
            ev_dict[event_id] = str(audio_path)
        else:
            ev_dict.pop(event_id, None)
        if not ev_dict:
            overrides_map.pop(scheme_id, None)

    if not _save_sound_schemes_store(store):
        return False
    return apply_sound_scheme(scheme_id)


def find_sound_event_file(theme_name: str, event_id: str) -> Path | None:
    if theme_name == NO_SOUNDS_SCHEME_ID:
        return None
    search_themes: list[str] = []
    if theme_name:
        search_themes.append(theme_name)
        if theme_name.startswith("Aero7-Sounds-"):
            search_themes.append("Aero7-Sounds")
    search_themes.append("freedesktop")

    seen: set[str] = set()
    ordered_themes: list[str] = []
    for tn in search_themes:
        if tn and tn not in seen:
            seen.add(tn)
            ordered_themes.append(tn)

    roots = _sound_search_roots()
    for tn in ordered_themes:
        for root in roots:
            stereo = root / tn / "stereo"
            if not stereo.is_dir():
                continue
            for ext in SOUND_EXTS:
                cand = stereo / f"{event_id}{ext}"
                if cand.is_file():
                    return cand
    return None


def resolve_sound_event_file(scheme_id: str, event_id: str) -> tuple[Path | None, str]:
    """
    Resolve the effective audio file for (scheme_id, event_id).
    Returns (Path | None, source_kind) where source_kind is 'custom' | 'scheme' | 'fallback' | 'none'.
    """
    if not scheme_id or scheme_id == NO_SOUNDS_SCHEME_ID:
        return None, "none"

    store = _load_sound_schemes_store()
    overrides = get_effective_event_overrides(scheme_id, store)
    ov_raw = overrides.get(event_id)
    if ov_raw == NO_SOUNDS_SCHEME_ID:
        return None, "none"
    if ov_raw:
        ov_p = Path(ov_raw)
        if ov_p.is_file():
            return ov_p, "custom"

    # Build lookup chain: custom base -> scheme -> Aero7-Sounds -> freedesktop
    chain: list[tuple[str, str]] = []
    if scheme_id in store["custom_schemes"] and isinstance(store["custom_schemes"][scheme_id], dict):
        base = str(store["custom_schemes"][scheme_id].get("base_scheme") or "Aero7-Sounds")
        chain.append((scheme_id, "custom"))
        if base and base != scheme_id:
            chain.append((base, "scheme"))
    else:
        chain.append((scheme_id, "scheme"))

    if scheme_id.startswith("Aero7-Sounds-"):
        chain.append(("Aero7-Sounds", "scheme"))
    elif scheme_id != "Aero7-Sounds":
        chain.append(("Aero7-Sounds", "fallback"))
    chain.append(("freedesktop", "fallback"))

    roots = _sound_search_roots()
    seen_t: set[str] = set()
    for tn, kind in chain:
        if not tn or tn in seen_t:
            continue
        seen_t.add(tn)
        for root in roots:
            stereo = root / tn / "stereo"
            if not stereo.is_dir():
                continue
            for ext in SOUND_EXTS:
                cand = stereo / f"{event_id}{ext}"
                if cand.is_file():
                    return cand, kind
    return None, "none"


def play_sound_event_async(
    theme_name: str,
    event_id: str,
    on_error: Callable[[str], None] | None = None,
    *,
    file_path: Path | str | None = None,
) -> None:
    sound_file: Path | None = None
    if file_path is not None:
        cand = Path(file_path)
        if cand.is_file():
            sound_file = cand
    if sound_file is None:
        resolved, _kind = resolve_sound_event_file(theme_name, event_id)
        sound_file = resolved if resolved is not None else find_sound_event_file(theme_name, event_id)

    paplay = shutil.which("paplay")
    pwplay = shutil.which("pw-play")
    canberra = shutil.which("canberra-gtk-play")

    if not paplay and not pwplay and not canberra:
        if on_error:
            on_error("player_missing")
        return

    cmd: list[str] | None = None
    if sound_file is not None:
        # Prefer direct paplay / pw-play for explicit auditioning so GSettings event-sounds=false never silences preview
        if paplay:
            cmd = [paplay, str(sound_file)]
        elif pwplay:
            cmd = [pwplay, str(sound_file)]
        elif canberra:
            cmd = [canberra, "-f", str(sound_file)]
    elif canberra and theme_name != NO_SOUNDS_SCHEME_ID:
        cmd = [canberra, "-i", event_id]
    else:
        if on_error:
            on_error("event_missing")
        return

    def _worker() -> None:
        try:
            subprocess.Popen(
                cmd,
                start_new_session=True,
                stdin=subprocess.DEVNULL,
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
            )
        except Exception:
            if on_error:
                GLib.idle_add(on_error, "player_missing")

    threading.Thread(target=_worker, daemon=True).start()


# ---------------------------------------------------------------------------
# Backend 2: Displays (GDK4 + Optional Mutter DisplayConfig D-Bus)
# ---------------------------------------------------------------------------

def _probe_mutter_display_config() -> dict[str, dict[str, Any]]:
    """Optional fast D-Bus query to enrich primary status, physical mode & fractional scale."""
    info: dict[str, dict[str, Any]] = {}
    try:
        bus = Gio.bus_get_sync(Gio.BusType.SESSION, None)
        res = bus.call_sync(
            "org.gnome.Mutter.DisplayConfig",
            "/org/gnome/Mutter/DisplayConfig",
            "org.gnome.Mutter.DisplayConfig",
            "GetCurrentState",
            None,
            None,
            Gio.DBusCallFlags.NONE,
            400,
            None,
        )
        if res is None:
            return info
        unpacked = res.unpack()
        if not isinstance(unpacked, tuple) or len(unpacked) < 3:
            return info
        _serial, monitors, logical_monitors = unpacked[0], unpacked[1], unpacked[2]

        # Extract current physical mode per connector
        for mon in monitors:
            spec, modes = mon[0], mon[1]
            connector = str(spec[0])
            entry: dict[str, Any] = {
                "vendor": str(spec[1]) if len(spec) > 1 else "",
                "product": str(spec[2]) if len(spec) > 2 else "",
                "primary": False,
                "scale": None,
                "supported_scales": [],
                "phys_w": 0,
                "phys_h": 0,
                "refresh": 0.0,
                "lm_x": 0,
                "lm_y": 0,
                "lm_transform": 0,
            }
            for mode in modes:
                m_props = mode[6] if len(mode) > 6 and isinstance(mode[6], dict) else {}
                if m_props.get("is-current"):
                    entry["phys_w"] = int(mode[1])
                    entry["phys_h"] = int(mode[2])
                    entry["refresh"] = float(mode[3])
                    raw_scales = mode[5] if len(mode) > 5 and isinstance(mode[5], (list, tuple)) else ()
                    entry["supported_scales"] = [
                        round(float(s), 4) for s in raw_scales if isinstance(s, (int, float)) and float(s) > 0
                    ]
                    break
            info[connector] = entry

        for lm in logical_monitors:
            if len(lm) < 6:
                continue
            lm_x = int(lm[0])
            lm_y = int(lm[1])
            scale = float(lm[2])
            lm_transform = int(lm[3])
            is_primary = bool(lm[4])
            lm_mons = lm[5]
            for mspec in lm_mons:
                conn = str(mspec[0])
                if conn in info:
                    info[conn]["primary"] = is_primary
                    info[conn]["scale"] = scale
                    info[conn]["lm_x"] = lm_x
                    info[conn]["lm_y"] = lm_y
                    info[conn]["lm_transform"] = lm_transform
    except Exception:
        pass
    return info


def detect_display_session_type(
    env: Mapping[str, str] | None = None,
    gdk_display: Any = None,
) -> str:
    """
    Detect the active graphical display session protocol accurately on GNOME Wayland / X11.

    Prioritizes `WAYLAND_DISPLAY` over `XDG_SESSION_TYPE` because detached or remote-launched
    Wayland apps (e.g., via runuser/systemd/SSH helpers) may inherit `XDG_SESSION_TYPE=tty`
    even while connected to an active Wayland compositor (`WAYLAND_DISPLAY=wayland-0`).
    """
    src = os.environ if env is None else env
    if (src.get("WAYLAND_DISPLAY") or "").strip():
        return "Wayland"

    xdg = (src.get("XDG_SESSION_TYPE") or "").strip().lower()
    if xdg == "wayland":
        return "Wayland"
    if xdg == "x11":
        return "X11"
    if xdg == "mir":
        return "Mir"

    disp = gdk_display
    if disp is None and env is None:
        try:
            disp = Gdk.Display.get_default()
        except Exception:
            disp = None
    if disp is not None:
        disp_type = type(disp).__name__.lower()
        if "wayland" in disp_type:
            return "Wayland"
        if "x11" in disp_type:
            return "X11"

    if (src.get("DISPLAY") or "").strip():
        return "X11"
    if xdg:
        return xdg.upper()
    return "Wayland"


def collect_display_info() -> dict[str, Any]:
    monitors_out: list[dict[str, Any]] = []
    mutter_map = _probe_mutter_display_config()

    display = Gdk.Display.get_default()
    if display is not None:
        mon_list = display.get_monitors()
        n = mon_list.get_n_items() if mon_list is not None else 0
        for idx in range(n):
            mon = mon_list.get_item(idx)
            if mon is None:
                continue
            geom = mon.get_geometry()
            conn = mon.get_connector() or f"Display-{idx + 1}"
            desc = mon.get_description() or ""
            mfg = mon.get_manufacturer() or ""
            model = mon.get_model() or ""
            title = desc.strip() or " ".join(p for p in (mfg, model) if p).strip() or conn

            scale_val = 1.0
            if hasattr(mon, "get_scale"):
                try:
                    scale_val = float(mon.get_scale())
                except Exception:
                    scale_val = float(mon.get_scale_factor())
            else:
                scale_val = float(mon.get_scale_factor())

            refresh_hz = 0.0
            try:
                mhz = int(mon.get_refresh_rate())
                if mhz > 0:
                    refresh_hz = mhz / 1000.0
            except Exception:
                pass

            w_mm = int(mon.get_width_mm() or 0)
            h_mm = int(mon.get_height_mm() or 0)
            diag_in = round(math.hypot(w_mm, h_mm) / 25.4, 1) if (w_mm > 0 and h_mm > 0) else 0.0

            log_w = int(geom.width)
            log_h = int(geom.height)
            phys_w = int(round(log_w * scale_val))
            phys_h = int(round(log_h * scale_val))
            is_primary = idx == 0

            mm = mutter_map.get(conn)
            supported_scales: list[float] = [1.0, 2.0]
            lm_transform = 0
            if mm:
                if mm.get("phys_w") and mm.get("phys_h"):
                    phys_w = int(mm["phys_w"])
                    phys_h = int(mm["phys_h"])
                if mm.get("scale"):
                    scale_val = float(mm["scale"])
                if mm.get("supported_scales"):
                    supported_scales = [float(s) for s in mm["supported_scales"]]
                if mm.get("refresh") and float(mm["refresh"]) > 0:
                    refresh_hz = float(mm["refresh"])
                lm_transform = int(mm.get("lm_transform", 0) or 0)
                is_primary = bool(mm.get("primary"))

            monitors_out.append(
                {
                    "index": idx + 1,
                    "connector": conn,
                    "title": title,
                    "x": int(geom.x),
                    "y": int(geom.y),
                    "log_w": log_w,
                    "log_h": log_h,
                    "phys_w": phys_w,
                    "phys_h": phys_h,
                    "scale": scale_val,
                    "supported_scales": supported_scales,
                    "transform": lm_transform,
                    "refresh_hz": refresh_hz,
                    "w_mm": w_mm,
                    "h_mm": h_mm,
                    "diag_in": diag_in,
                    "primary": is_primary,
                }
            )

    # Ensure at least one monitor is marked primary if monitors exist
    if monitors_out and not any(m["primary"] for m in monitors_out):
        monitors_out[0]["primary"] = True

    fractional = False
    mutter_gs = load_gsettings_schema("org.gnome.mutter")
    if _schema_has_key(mutter_gs, "experimental-features"):
        try:
            feats = list(mutter_gs.get_strv("experimental-features"))
            fractional = "scale-monitor-framebuffer" in feats
        except Exception:
            pass

    session = detect_display_session_type(gdk_display=display)
    return {
        "monitors": monitors_out,
        "fractional": fractional,
        "session": session,
    }


_GDCTL_TRANSFORM_NAMES: dict[int, str] = {
    0: "normal",
    1: "90",
    2: "180",
    3: "270",
    4: "flipped",
    5: "flipped-90",
    6: "flipped-180",
    7: "flipped-270",
}


def build_gdctl_scale_argv(
    monitors: Sequence[Mapping[str, Any]],
    target_scale: float,
    *,
    persistent: bool = True,
) -> list[str] | None:
    """
    Build a topology-preserving `gdctl set` command to apply `target_scale` to the primary monitor.
    Returns None when no monitors exist or when the primary monitor's current mode does not
    advertise a matching compositor scale (within ±0.025).
    """
    if not monitors:
        return None
    primary = next((m for m in monitors if m.get("primary")), monitors[0])
    supported = [float(s) for s in (primary.get("supported_scales") or (1.0,))]
    matched: float | None = None
    best_diff = 0.025
    for cand in supported:
        diff = abs(cand - float(target_scale))
        if diff <= best_diff:
            best_diff = diff
            matched = cand
    if matched is None:
        return None

    argv: list[str] = ["gdctl", "set"]
    if persistent:
        argv.append("-P")
    for mon in monitors:
        conn = str(mon.get("connector") or "").strip()
        if not conn:
            continue
        is_prim = bool(mon is primary or mon.get("primary"))
        use_scale = matched if is_prim else float(mon.get("scale") or 1.0)
        argv.extend(["-L", "-M", conn, "--scale", f"{use_scale:g}"])
        if is_prim:
            argv.append("--primary")
        t_name = _GDCTL_TRANSFORM_NAMES.get(int(mon.get("transform", 0) or 0), "normal")
        if t_name != "normal":
            argv.extend(["--transform", t_name])
        if len(monitors) > 1:
            argv.extend(["--x", str(int(mon.get("x", 0))), "--y", str(int(mon.get("y", 0)))])
    return argv if "-M" in argv else None


def resolve_unified_display_scale(
    dinfo: Mapping[str, Any],
    iface_gs: Any,
    aero7_gs: Any,
) -> tuple[float, str]:
    """
    Resolve the single active Windows 7-style DPI scale across Path 1 (native Wayland compositor
    scale) and Path 2 (explicit Aero7 `ui-scale-factor` / `text-scaling-factor`).
    """
    monitors = dinfo.get("monitors") or []
    if monitors:
        prim = next((m for m in monitors if m.get("primary")), monitors[0])
        comp_scale = float(prim.get("scale") or 1.0)
        if comp_scale > 1.05:
            return max(0.75, min(2.0, round(comp_scale, 2))), "compositor"

    if aero7_gs is not None and _schema_has_key(aero7_gs, "ui-scale-factor"):
        try:
            ui_val = float(aero7_gs.get_double("ui-scale-factor"))
            if 0.75 <= ui_val <= 2.0:
                return round(ui_val, 2), "explicit-dpi"
        except Exception:
            pass

    if iface_gs is not None and _schema_has_key(iface_gs, "text-scaling-factor"):
        try:
            ts = float(iface_gs.get_double("text-scaling-factor"))
            if 0.75 <= ts <= 2.0:
                return round(ts, 2), "text"
        except Exception:
            pass
    return 1.25, "explicit-dpi"


def set_mutter_fractional_scaling_enabled(enabled: bool) -> bool:
    """Toggle `scale-monitor-framebuffer` + `xwayland-native-scaling` while preserving other flags."""
    mutter_gs = load_gsettings_schema("org.gnome.mutter")
    if mutter_gs is None or not _schema_has_key(mutter_gs, "experimental-features"):
        return False
    try:
        feats = list(mutter_gs.get_strv("experimental-features"))
        wanted = ("scale-monitor-framebuffer", "xwayland-native-scaling")
        if enabled:
            for f in wanted:
                if f not in feats:
                    feats.append(f)
        else:
            feats = [f for f in feats if f not in wanted]
        mutter_gs.set_strv("experimental-features", feats)
        return True
    except Exception:
        return False


def apply_unified_display_scale(
    target_scale: float,
    dinfo: Mapping[str, Any],
    iface_gs: Any,
    aero7_gs: Any,
) -> tuple[str, float]:
    """
    Apply Windows 7 dual-track DPI scaling:
      - Always persist explicit `ui-scale-factor` (Path 2 resolution-independent Shell lock).
      - When Wayland fractional/native compositor scaling supports `target_scale`, apply it via
        `gdctl set -P` (Path 1) and reset `text-scaling-factor = 1.0` to prevent double scaling.
      - Otherwise keep compositor at 1.0x and sync `text-scaling-factor` cleanly.
    """
    val = max(0.75, min(2.0, round(float(target_scale), 2)))

    if aero7_gs is not None and _schema_has_key(aero7_gs, "ui-scale-factor"):
        try:
            aero7_gs.set_double("ui-scale-factor", val)
        except Exception:
            pass

    has_gdctl = shutil.which("gdctl") is not None
    monitors = dinfo.get("monitors") or []
    if has_gdctl and monitors:
        argv = build_gdctl_scale_argv(monitors, val, persistent=True)
        if argv is not None and (dinfo.get("fractional") or abs(val - round(val)) < 0.02):
            rc, _out, _err = _run_cmd(argv, timeout=3.0)
            if rc == 0:
                if iface_gs is not None and _schema_has_key(iface_gs, "text-scaling-factor"):
                    try:
                        iface_gs.set_double("text-scaling-factor", 1.0)
                    except Exception:
                        pass
                return "compositor", val

    if iface_gs is not None and _schema_has_key(iface_gs, "text-scaling-factor"):
        try:
            iface_gs.set_double("text-scaling-factor", val)
        except Exception:
            pass
    return "explicit-dpi", val


def make_monitor_topology_widget(monitors: list[dict[str, Any]]) -> Gtk.DrawingArea:
    """Classic Windows 7 Screen Resolution glossy blue monitor layout diagram."""
    da = Gtk.DrawingArea()
    da.set_content_height(110)
    da.set_hexpand(True)

    def _draw(_a: Gtk.DrawingArea, cr: cairo.Context, w: int, h: int) -> None:
        if w <= 0 or h <= 0:
            return
        # Soft recessed Win7 preview stage backdrop
        bg = cairo.LinearGradient(0, 0, 0, h)
        bg.add_color_stop_rgb(0.0, 0.94, 0.97, 1.0)
        bg.add_color_stop_rgb(1.0, 0.87, 0.92, 0.98)
        cr.rectangle(0.5, 0.5, w - 1, h - 1)
        cr.set_source(bg)
        cr.fill_preserve()
        cr.set_source_rgb(0.75, 0.83, 0.92)
        cr.set_line_width(1.0)
        cr.stroke()

        items = monitors or [
            {"index": 1, "x": 0, "y": 0, "log_w": 1920, "log_h": 1080, "phys_w": 1920, "phys_h": 1080, "primary": True}
        ]
        min_x = min(m["x"] for m in items)
        min_y = min(m["y"] for m in items)
        max_x = max(m["x"] + max(1, m["log_w"]) for m in items)
        max_y = max(m["y"] + max(1, m["log_h"]) for m in items)
        span_w = max(1.0, float(max_x - min_x))
        span_h = max(1.0, float(max_y - min_y))

        pad_x = 26.0
        pad_top = 14.0
        pad_bot = 24.0
        avail_w = max(40.0, w - pad_x * 2)
        avail_h = max(40.0, h - pad_top - pad_bot)
        scale = min(avail_w / span_w, avail_h / span_h)
        ox = (w - span_w * scale) / 2.0
        oy = pad_top + (avail_h - span_h * scale) / 2.0

        for m in items:
            rx = ox + (m["x"] - min_x) * scale + 2.0
            ry = oy + (m["y"] - min_y) * scale + 2.0
            rw = max(56.0, m["log_w"] * scale - 4.0)
            rh = max(36.0, m["log_h"] * scale - 4.0)

            # Monitor stand
            stand_w = min(22.0, rw * 0.24)
            base_w = min(44.0, rw * 0.44)
            cx = rx + rw / 2.0
            cr.set_source_rgb(0.46, 0.56, 0.68)
            cr.rectangle(cx - stand_w / 2.0, ry + rh, stand_w, 7.0)
            cr.fill()
            cr.rectangle(cx - base_w / 2.0, ry + rh + 6.0, base_w, 3.5)
            cr.fill()

            # Bezel + glossy Aero screen
            bezel = cairo.LinearGradient(rx, ry, rx, ry + rh)
            if m.get("primary"):
                bezel.add_color_stop_rgb(0.0, 0.20, 0.56, 0.88)
                bezel.add_color_stop_rgb(0.5, 0.12, 0.43, 0.75)
                bezel.add_color_stop_rgb(1.0, 0.16, 0.52, 0.82)
            else:
                bezel.add_color_stop_rgb(0.0, 0.40, 0.62, 0.82)
                bezel.add_color_stop_rgb(1.0, 0.26, 0.48, 0.70)
            cr.rectangle(rx, ry, rw, rh)
            cr.set_source(bezel)
            cr.fill()

            # Gloss reflection top band
            gloss = cairo.LinearGradient(rx, ry, rx, ry + rh * 0.48)
            gloss.add_color_stop_rgba(1.0, 1.0, 1.0, 1.0, 0.04)
            gloss.add_color_stop_rgba(0.0, 1.0, 1.0, 1.0, 0.34)
            cr.rectangle(rx + 2, ry + 2, rw - 4, rh * 0.46)
            cr.set_source(gloss)
            cr.fill()

            # Outer crisp dark monitor border + inner highlight
            cr.set_line_width(1.5)
            cr.set_source_rgb(0.10, 0.24, 0.42)
            cr.rectangle(rx + 0.75, ry + 0.75, rw - 1.5, rh - 1.5)
            cr.stroke()

            # Monitor index number + resolution
            cr.select_font_face("Sans", cairo.FONT_SLANT_NORMAL, cairo.FONT_WEIGHT_BOLD)
            cr.set_font_size(min(22.0, rh * 0.38))
            num_txt = str(m["index"])
            ext = cr.text_extents(num_txt)
            cr.set_source_rgba(0.0, 0.10, 0.24, 0.55)
            cr.move_to(cx - ext.width / 2.0 + 1, ry + rh * 0.52 + 1)
            cr.show_text(num_txt)
            cr.set_source_rgb(1.0, 1.0, 1.0)
            cr.move_to(cx - ext.width / 2.0, ry + rh * 0.52)
            cr.show_text(num_txt)

            res_txt = f"{m['phys_w']}×{m['phys_h']}"
            cr.select_font_face("Sans", cairo.FONT_SLANT_NORMAL, cairo.FONT_WEIGHT_NORMAL)
            cr.set_font_size(9.5)
            rext = cr.text_extents(res_txt)
            if rext.width < rw - 8:
                cr.set_source_rgba(0.92, 0.97, 1.0, 0.95)
                cr.move_to(cx - rext.width / 2.0, ry + rh - 7.0)
                cr.show_text(res_txt)

    da.set_draw_func(_draw)
    return da


def make_kelvin_swatch(get_kelvin: Callable[[], int]) -> Gtk.DrawingArea:
    """Small warm-to-neutral color preview swatch for Night Light temperature."""
    da = Gtk.DrawingArea()
    da.set_content_width(28)
    da.set_content_height(18)
    da.set_valign(Gtk.Align.CENTER)

    def _draw(_a: Gtk.DrawingArea, cr: cairo.Context, w: int, h: int) -> None:
        k = max(1700, min(6500, get_kelvin()))
        t = (k - 1700.0) / (6500.0 - 1700.0)
        # Interpolate amber warm (1700K) -> crisp daylight white (6500K)
        r = 1.0
        g = 0.56 + 0.42 * t
        b = 0.18 + 0.80 * t
        cr.rectangle(1, 1, w - 2, h - 2)
        cr.set_source_rgb(r, g, b)
        cr.fill()
        cr.set_line_width(1.0)
        cr.set_source_rgb(0.48, 0.58, 0.70)
        cr.rectangle(0.5, 0.5, w - 1, h - 1)
        cr.stroke()

    da.set_draw_func(_draw)
    return da


# ---------------------------------------------------------------------------
# Backend 3: Mouse, Cursor Theme Discovery & Native XCursor Binary Preview
# ---------------------------------------------------------------------------

def discover_cursor_themes() -> list[dict[str, Any]]:
    roots = [
        Path.home() / ".local" / "share" / "icons",
        Path.home() / ".icons",
        Path("/usr/local/share/icons"),
        Path("/usr/share/icons"),
    ]
    found: dict[str, dict[str, Any]] = {}
    for root in roots:
        if not root.is_dir():
            continue
        try:
            entries = sorted(root.iterdir(), key=lambda p: p.name.lower())
        except OSError:
            continue
        for d in entries:
            if not d.is_dir() or d.name.startswith("."):
                continue
            cdir = d / "cursors"
            if not cdir.is_dir():
                continue
            try:
                has_files = any(cdir.iterdir())
            except OSError:
                has_files = False
            if not has_files:
                continue
            if d.name in found:
                continue
            label = d.name
            inherits: list[str] = []
            idx_file = d / "index.theme"
            if idx_file.is_file():
                cp = configparser.ConfigParser(interpolation=None)
                try:
                    cp.read(idx_file, encoding="utf-8")
                    if cp.has_option("Icon Theme", "Name"):
                        label = cp.get("Icon Theme", "Name").strip() or d.name
                    if cp.has_option("Icon Theme", "Inherits"):
                        inherits = [
                            s.strip()
                            for s in cp.get("Icon Theme", "Inherits").split(",")
                            if s.strip()
                        ]
                except Exception:
                    pass
            found[d.name] = {
                "id": d.name,
                "label": label,
                "path": d,
                "inherits": inherits,
            }

    themes = list(found.values())
    themes.sort(
        key=lambda x: (
            0 if x["id"] == "Aero7-Cursors" else (1 if x["id"] == "Adwaita" else 2),
            x["id"].lower(),
        )
    )
    return themes


def _read_xcursor_surface(path: Path, target_size: int) -> cairo.ImageSurface | None:
    """Parse a standard X11/Wayland binary XCursor file into a premultiplied ARGB32 Cairo surface."""
    XCUR_IMAGE_TYPE = 0xFFFD0002
    try:
        data = path.read_bytes()
    except OSError:
        return None
    if len(data) < 16 or data[:4] != b"Xcur":
        return None
    _magic, hdr_size, _ver, ntoc = struct.unpack_from("<4sIII", data, 0)
    if hdr_size < 16 or ntoc == 0 or hdr_size + ntoc * 12 > len(data):
        return None

    best_pos = -1
    best_dist = 10**9
    for i in range(ntoc):
        ctype, subtype, pos = struct.unpack_from("<III", data, hdr_size + i * 12)
        if ctype != XCUR_IMAGE_TYPE:
            continue
        dist = abs(int(subtype) - target_size)
        if dist < best_dist:
            best_dist = dist
            best_pos = pos

    if best_pos < 0 or best_pos + 36 > len(data):
        return None

    chunk_hdr, ctype, _sub, _cver, w, h, _xh, _yh, _delay = struct.unpack_from(
        "<IIIIIIIII", data, best_pos
    )
    if ctype != XCUR_IMAGE_TYPE or w <= 0 or h <= 0 or w > 256 or h > 256:
        return None
    pix_start = best_pos + chunk_hdr
    pix_len = w * h * 4
    if pix_start + pix_len > len(data):
        return None

    stride = cairo.ImageSurface.format_stride_for_width(cairo.FORMAT_ARGB32, w)
    if stride != w * 4:
        return None
    buf = bytearray(data[pix_start : pix_start + pix_len])
    if sys.byteorder != "little":
        for off in range(0, len(buf), 4):
            buf[off : off + 4] = buf[off : off + 4][::-1]
    try:
        tmp = cairo.ImageSurface.create_for_data(buf, cairo.FORMAT_ARGB32, w, h, stride)
        owned = cairo.ImageSurface(cairo.FORMAT_ARGB32, w, h)
        ctx = cairo.Context(owned)
        ctx.set_source_surface(tmp, 0, 0)
        ctx.paint()
        tmp.finish()
        return owned
    except Exception:
        return None


def _resolve_cursor_surface(
    themes_by_id: dict[str, dict[str, Any]],
    theme_id: str,
    aliases: tuple[str, ...],
    target_size: int,
) -> cairo.ImageSurface | None:
    visited: set[str] = set()
    queue: list[str] = [theme_id]
    while queue:
        cur_id = queue.pop(0)
        if cur_id in visited:
            continue
        visited.add(cur_id)
        tinfo = themes_by_id.get(cur_id)
        if not tinfo:
            continue
        cdir: Path = tinfo["path"] / "cursors"
        for name in aliases:
            cand = cdir / name
            if cand.is_file():
                surf = _read_xcursor_surface(cand, target_size)
                if surf is not None:
                    return surf
        for inh in tinfo.get("inherits", []):
            if inh not in visited:
                queue.append(inh)
    return None


def _draw_fallback_cursor_vector(cr: cairo.Context, role: str, cx: float, cy: float, px: float) -> None:
    """Clean Aero-style procedural fallback pointer for all 15 Win7 roles (plus legacy aliases)."""
    norm_role = {
        "default": "normal",
        "pointer": "link",
        "progress": "working",
        "wait": "busy",
    }.get(role, role)

    s = px / 32.0
    cr.save()
    cr.translate(cx - 12.0 * s, cy - 13.0 * s)
    cr.scale(s, s)

    def _draw_arrow(ox: float = 0.0, oy: float = 0.0) -> None:
        cr.save()
        cr.translate(ox, oy)
        cr.move_to(3, 2)
        cr.line_to(3, 21)
        cr.line_to(8, 16.5)
        cr.line_to(11.5, 24)
        cr.line_to(14.5, 22.5)
        cr.line_to(11, 15.2)
        cr.line_to(17.5, 15.2)
        cr.close_path()
        cr.set_source_rgb(1.0, 1.0, 1.0)
        cr.fill_preserve()
        cr.set_line_width(1.6)
        cr.set_source_rgb(0.10, 0.16, 0.26)
        cr.stroke()
        cr.restore()

    def _draw_double_arrow(angle: float) -> None:
        cr.save()
        cr.translate(12, 13)
        cr.rotate(angle)
        cr.move_to(0, -10.5)
        cr.line_to(-4.2, -5.5)
        cr.line_to(-1.6, -5.5)
        cr.line_to(-1.6, 5.5)
        cr.line_to(-4.2, 5.5)
        cr.line_to(0, 10.5)
        cr.line_to(4.2, 5.5)
        cr.line_to(1.6, 5.5)
        cr.line_to(1.6, -5.5)
        cr.line_to(4.2, -5.5)
        cr.close_path()
        cr.set_source_rgb(1.0, 1.0, 1.0)
        cr.fill_preserve()
        cr.set_line_width(1.4)
        cr.set_source_rgb(0.10, 0.16, 0.26)
        cr.stroke()
        cr.restore()

    if norm_role == "text":
        cr.set_line_width(2.2)
        cr.set_source_rgb(0.10, 0.14, 0.20)
        cr.move_to(12, 3)
        cr.line_to(12, 23)
        cr.move_to(8, 3)
        cr.line_to(16, 3)
        cr.move_to(8, 23)
        cr.line_to(16, 23)
        cr.stroke()
    elif norm_role == "busy":
        cr.set_line_width(3.0)
        cr.set_source_rgba(0.12, 0.56, 0.88, 0.32)
        cr.arc(12, 13, 8.5, 0, math.tau)
        cr.stroke()
        cr.set_source_rgb(0.10, 0.64, 0.94)
        cr.arc(12, 13, 8.5, -math.pi * 0.45, math.pi * 0.72)
        cr.stroke()
    elif norm_role == "precision":
        cr.set_line_width(1.8)
        cr.set_source_rgb(0.10, 0.16, 0.26)
        cr.move_to(12, 2)
        cr.line_to(12, 9.5)
        cr.move_to(12, 16.5)
        cr.line_to(12, 24)
        cr.move_to(1, 13)
        cr.line_to(8.5, 13)
        cr.move_to(15.5, 13)
        cr.line_to(23, 13)
        cr.stroke()
        cr.arc(12, 13, 1.3, 0, math.tau)
        cr.fill()
    elif norm_role == "unavailable":
        cr.set_line_width(2.6)
        cr.set_source_rgb(0.82, 0.14, 0.14)
        cr.arc(12, 13, 8.2, 0, math.tau)
        cr.stroke()
        cr.move_to(6.3, 7.3)
        cr.line_to(17.7, 18.7)
        cr.stroke()
    elif norm_role == "handwriting":
        cr.save()
        cr.translate(12, 13)
        cr.rotate(-math.pi / 4.0)
        cr.move_to(-9, -2.5)
        cr.line_to(6, -2.5)
        cr.line_to(9.5, 0)
        cr.line_to(6, 2.5)
        cr.line_to(-9, 2.5)
        cr.close_path()
        cr.set_source_rgb(1.0, 0.96, 0.72)
        cr.fill_preserve()
        cr.set_line_width(1.4)
        cr.set_source_rgb(0.14, 0.20, 0.28)
        cr.stroke()
        cr.restore()
    elif norm_role == "resize_v":
        _draw_double_arrow(0.0)
    elif norm_role == "resize_h":
        _draw_double_arrow(math.pi / 2.0)
    elif norm_role == "resize_d1":
        _draw_double_arrow(-math.pi / 4.0)
    elif norm_role == "resize_d2":
        _draw_double_arrow(math.pi / 4.0)
    elif norm_role == "move":
        _draw_double_arrow(0.0)
        _draw_double_arrow(math.pi / 2.0)
    elif norm_role == "alternate":
        cr.move_to(12, 2)
        cr.line_to(5.5, 13)
        cr.line_to(9.5, 13)
        cr.line_to(9.5, 24)
        cr.line_to(14.5, 24)
        cr.line_to(14.5, 13)
        cr.line_to(18.5, 13)
        cr.close_path()
        cr.set_source_rgb(1.0, 1.0, 1.0)
        cr.fill_preserve()
        cr.set_line_width(1.5)
        cr.set_source_rgb(0.10, 0.16, 0.26)
        cr.stroke()
    elif norm_role == "link":
        # Stylized pointing hand
        cr.move_to(9.5, 2.5)
        cr.line_to(12.5, 2.5)
        cr.line_to(12.5, 10.5)
        cr.line_to(18.5, 10.5)
        cr.line_to(19.5, 19.5)
        cr.line_to(15.5, 23.5)
        cr.line_to(8.5, 23.5)
        cr.line_to(5.0, 17.0)
        cr.line_to(6.8, 14.5)
        cr.line_to(9.5, 16.5)
        cr.close_path()
        cr.set_source_rgb(1.0, 1.0, 1.0)
        cr.fill_preserve()
        cr.set_line_width(1.5)
        cr.set_source_rgb(0.10, 0.16, 0.26)
        cr.stroke()
    elif norm_role == "help":
        _draw_arrow(-1.0, 0.0)
        cr.set_source_rgb(0.08, 0.36, 0.72)
        cr.select_font_face("Sans", cairo.FONT_SLANT_NORMAL, cairo.FONT_WEIGHT_BOLD)
        cr.set_font_size(12.5)
        cr.move_to(15.5, 22.0)
        cr.show_text("?")
    elif norm_role == "working":
        _draw_arrow(-1.0, 0.0)
        cr.set_line_width(2.2)
        cr.set_source_rgba(0.12, 0.56, 0.88, 0.35)
        cr.arc(19.0, 19.5, 4.8, 0, math.tau)
        cr.stroke()
        cr.set_source_rgb(0.10, 0.66, 0.96)
        cr.arc(19.0, 19.5, 4.8, -0.5, math.pi * 1.1)
        cr.stroke()
    else:
        _draw_arrow(0.0, 0.0)
    cr.restore()


# ---------------------------------------------------------------------------
# Mouse Preferences, Double-Click Mapping & Custom Cursor Theme Generator
# ---------------------------------------------------------------------------

def default_mouse_prefs() -> dict[str, Any]:
    return {
        "version": 1,
        "click_lock": False,
        "pointer_shadow": True,
        "allow_theme_cursors": True,
        "snap_to_default": False,
        "show_trails": False,
        "trail_length": 5,
        "hide_while_typing": True,
        "wheel_mode": "lines",
        "wheel_lines": 3,
        "wheel_h_chars": 3,
        "active_cursor_scheme": "",
        "active_cursor_overrides": {},
    }


def _load_mouse_prefs() -> dict[str, Any]:
    prefs = _read_json_dict(_mouse_prefs_path(), default_mouse_prefs())
    if not isinstance(prefs.get("active_cursor_overrides"), dict):
        prefs["active_cursor_overrides"] = {}
    return prefs


def _save_mouse_prefs(prefs: dict[str, Any]) -> bool:
    return _write_json_dict(_mouse_prefs_path(), prefs)


def _load_cursor_schemes_store() -> dict[str, Any]:
    store = _read_json_dict(
        _cursor_schemes_path(),
        {"version": 1, "custom_schemes": {}},
    )
    if not isinstance(store.get("custom_schemes"), dict):
        store["custom_schemes"] = {}
    return store


def _save_cursor_schemes_store(store: dict[str, Any]) -> bool:
    return _write_json_dict(_cursor_schemes_path(), store)


def double_click_ms_to_slider(ms: int) -> float:
    """Reverse-map GNOME double-click milliseconds (900..180ms) to Win7 Slow(0)..Fast(10) slider."""
    clamped = max(DOUBLE_CLICK_MIN_MS, min(DOUBLE_CLICK_MAX_MS, int(ms)))
    span = float(DOUBLE_CLICK_MAX_MS - DOUBLE_CLICK_MIN_MS)
    return round(((DOUBLE_CLICK_MAX_MS - clamped) / span) * 10.0, 2)


def slider_to_double_click_ms(slider_val: float) -> int:
    """Map Win7 Slow(0)..Fast(10) double-click slider to GNOME milliseconds (900..180ms)."""
    clamped = max(0.0, min(10.0, float(slider_val)))
    span = float(DOUBLE_CLICK_MAX_MS - DOUBLE_CLICK_MIN_MS)
    return int(round(DOUBLE_CLICK_MAX_MS - (clamped / 10.0) * span))


def _rgba_bytes_to_xcur_argb(w: int, h: int, rgba: bytes | bytearray) -> list[int]:
    out: list[int] = []
    n_px = w * h
    for i in range(n_px):
        o = i * 4
        r, g, b, a = rgba[o], rgba[o + 1], rgba[o + 2], rgba[o + 3]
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


def _decode_png_bytes_pure(blob: bytes) -> tuple[int, int, bytes] | None:
    """Minimal pure-Python PNG decoder (8-bit RGB/RGBA) used when GdkPixbuf is unavailable."""
    if len(blob) < 33 or blob[:8] != b"\x89PNG\r\n\x1a\n":
        return None
    pos = 8
    w = h = bit_depth = color_type = 0
    idat = bytearray()
    while pos + 12 <= len(blob):
        clen, ctype = struct.unpack_from(">I4s", blob, pos)
        pos += 8
        if pos + clen + 4 > len(blob):
            break
        chunk = blob[pos : pos + clen]
        pos += clen + 4
        if ctype == b"IHDR" and len(chunk) >= 13:
            w, h, bit_depth, color_type = struct.unpack_from(">IIBB", chunk, 0)
        elif ctype == b"IDAT":
            idat.extend(chunk)
        elif ctype == b"IEND":
            break
    if w <= 0 or h <= 0 or w > 256 or h > 256 or bit_depth != 8 or color_type not in (2, 6):
        return None
    try:
        raw = zlib.decompress(bytes(idat))
    except Exception:
        return None
    bpp = 4 if color_type == 6 else 3
    stride = w * bpp
    if len(raw) < h * (stride + 1):
        return None
    prev = bytearray(stride)
    out = bytearray()
    off = 0
    for _y in range(h):
        flt = raw[off]
        off += 1
        cur = bytearray(raw[off : off + stride])
        off += stride
        if flt == 1:
            for i in range(bpp, stride):
                cur[i] = (cur[i] + cur[i - bpp]) & 0xFF
        elif flt == 2:
            for i in range(stride):
                cur[i] = (cur[i] + prev[i]) & 0xFF
        elif flt == 3:
            for i in range(stride):
                a = cur[i - bpp] if i >= bpp else 0
                cur[i] = (cur[i] + ((a + prev[i]) >> 1)) & 0xFF
        elif flt == 4:
            for i in range(stride):
                a = cur[i - bpp] if i >= bpp else 0
                b = prev[i]
                c = prev[i - bpp] if i >= bpp else 0
                p = a + b - c
                pa, pb, pc = abs(p - a), abs(p - b), abs(p - c)
                pr = a if (pa <= pb and pa <= pc) else (b if pb <= pc else c)
                cur[i] = (cur[i] + pr) & 0xFF
        if color_type == 6:
            out.extend(cur)
        else:
            for x in range(w):
                xo = x * 3
                out.extend((cur[xo], cur[xo + 1], cur[xo + 2], 255))
        prev = cur
    return w, h, bytes(out)


def _decode_dib_to_rgba(dib: bytes) -> tuple[int, int, bytes] | None:
    """Decode Windows ICO/CUR DIB (32/24/8/4/1bpp) into top-down straight RGBA bytes."""
    if len(dib) < 40:
        return None
    hdr_sz, w, raw_h, _planes, bpp, comp, _img_sz, _xr, _yr, clr_used, _imp = struct.unpack_from(
        "<IiiHHIIiiII", dib, 0
    )
    if hdr_sz < 40 or w <= 0 or w > 256 or comp != 0:
        return None
    top_down = raw_h < 0
    h = abs(raw_h) // 2 if abs(raw_h) == 2 * w else abs(raw_h)
    if h <= 0 or h > 256:
        return None

    pal_off = hdr_sz
    pal_entries = clr_used if clr_used else (1 << bpp if bpp <= 8 else 0)
    palette: list[tuple[int, int, int]] = []
    if bpp <= 8:
        for i in range(pal_entries):
            po = pal_off + i * 4
            if po + 4 <= len(dib):
                b, g, r, _ = dib[po : po + 4]
                palette.append((r, g, b))
    xor_off = pal_off + (pal_entries * 4 if bpp <= 8 else 0)
    xor_stride = ((w * bpp + 31) // 32) * 4
    and_off = xor_off + xor_stride * h
    and_stride = ((w + 31) // 32) * 4
    if xor_off + xor_stride * h > len(dib):
        return None
    has_and = and_off + and_stride * h <= len(dib)

    rgba = bytearray(w * h * 4)
    has_alpha = False
    for dst_y in range(h):
        src_y = dst_y if top_down else (h - 1 - dst_y)
        row_off = xor_off + src_y * xor_stride
        for x in range(w):
            o = (dst_y * w + x) * 4
            if bpp == 32:
                po = row_off + x * 4
                b, g, r, a = dib[po], dib[po + 1], dib[po + 2], dib[po + 3]
                if a:
                    has_alpha = True
                rgba[o : o + 4] = bytes((r, g, b, a))
            elif bpp == 24:
                po = row_off + x * 3
                b, g, r = dib[po], dib[po + 1], dib[po + 2]
                rgba[o : o + 4] = bytes((r, g, b, 255))
            elif bpp == 8:
                idx = dib[row_off + x]
                r, g, b = palette[idx] if idx < len(palette) else (0, 0, 0)
                rgba[o : o + 4] = bytes((r, g, b, 255))
            elif bpp == 4:
                byte_v = dib[row_off + (x // 2)]
                idx = (byte_v >> 4) if (x % 2 == 0) else (byte_v & 0x0F)
                r, g, b = palette[idx] if idx < len(palette) else (0, 0, 0)
                rgba[o : o + 4] = bytes((r, g, b, 255))
            elif bpp == 1:
                bit = (dib[row_off + (x // 8)] >> (7 - (x % 8))) & 1
                r, g, b = palette[bit] if bit < len(palette) else (255 * bit, 255 * bit, 255 * bit)
                rgba[o : o + 4] = bytes((r, g, b, 255))
            else:
                return None

    if has_and and (bpp != 32 or not has_alpha):
        for dst_y in range(h):
            src_y = dst_y if top_down else (h - 1 - dst_y)
            arow = and_off + src_y * and_stride
            for x in range(w):
                masked = (dib[arow + (x // 8)] >> (7 - (x % 8))) & 1
                o = (dst_y * w + x) * 4
                rgba[o + 3] = 0 if masked else 255

    return w, h, bytes(rgba)


def _decode_image_via_pixbuf(path: Path, max_dim: int = 64) -> tuple[int, int, bytes] | None:
    if GdkPixbuf is None:
        return None
    try:
        pb = GdkPixbuf.Pixbuf.new_from_file(str(path))
        if pb is None:
            return None
        w, h = pb.get_width(), pb.get_height()
        if w <= 0 or h <= 0:
            return None
        if max(w, h) > max_dim:
            scale = float(max_dim) / float(max(w, h))
            nw = max(1, int(round(w * scale)))
            nh = max(1, int(round(h * scale)))
            pb = pb.scale_simple(nw, nh, GdkPixbuf.InterpType.BILINEAR)
            if pb is None:
                return None
            w, h = pb.get_width(), pb.get_height()
        if not pb.get_has_alpha():
            pb = pb.add_alpha(False, 0, 0, 0)
        rs = pb.get_rowstride()
        raw = pb.get_pixels()
        if rs == w * 4:
            return w, h, bytes(raw[: w * h * 4])
        out = bytearray(w * h * 4)
        for y in range(h):
            out[y * w * 4 : (y + 1) * w * 4] = raw[y * rs : y * rs + w * 4]
        return w, h, bytes(out)
    except Exception:
        return None


def _parse_cur_blob_frames(blob: bytes, target_size: int = 32) -> list[tuple[int, int, int, int, list[int]]]:
    """Parse Windows .cur/.ico binary blob -> [(w, h, hx, hy, argb_pixels), ...]."""
    if len(blob) < 6:
        return []
    _res, itype, count = struct.unpack_from("<HHH", blob, 0)
    if itype not in (1, 2) or count == 0 or count > 64:
        return []
    decoded: list[tuple[int, int, int, int, list[int]]] = []
    for i in range(count):
        eo = 6 + i * 16
        if eo + 16 > len(blob):
            break
        _bw, _bh, _cc, _r, hx, hy, sz, off = struct.unpack_from("<BBBBHHII", blob, eo)
        if off + sz > len(blob):
            continue
        payload = blob[off : off + sz]
        res = (
            _decode_png_bytes_pure(payload)
            if payload[:8] == b"\x89PNG\r\n\x1a\n"
            else _decode_dib_to_rgba(payload)
        )
        if res is None:
            continue
        w, h, rgba = res
        if itype == 1:
            hx = min(w - 1, hx if hx < w else 0)
            hy = min(h - 1, hy if hy < h else 0)
        else:
            hx = min(w - 1, hx)
            hy = min(h - 1, hy)
        decoded.append((w, h, hx, hy, _rgba_bytes_to_xcur_argb(w, h, rgba)))
    if not decoded:
        return []
    # Deduplicate by width keeping highest index/closest to target_size first
    by_w: dict[int, tuple[int, int, int, int, list[int]]] = {}
    for item in decoded:
        by_w[item[0]] = item
    return sorted(by_w.values(), key=lambda x: abs(x[0] - target_size))


def _write_xcursor_binary(
    out_path: Path,
    frames: list[tuple[int, int, int, int, int, int, list[int]]],
) -> None:
    """Write standard X11/Wayland binary XCursor file."""
    XCUR_IMAGE_TYPE = 0xFFFD0002
    n = len(frames)
    header_size = 16
    offset = header_size + n * 12
    toc = bytearray()
    chunks = bytearray()
    for nominal, w, h, hx, hy, delay_ms, pixels in frames:
        toc += struct.pack("<III", XCUR_IMAGE_TYPE, nominal, offset)
        ch = bytearray(struct.pack("<IIIIIIIII", 36, XCUR_IMAGE_TYPE, nominal, 1, w, h, hx, hy, delay_ms))
        ch += struct.pack(f"<{len(pixels)}I", *pixels)
        chunks += ch
        offset += len(ch)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_bytes(b"Xcur" + struct.pack("<III", header_size, 0x00010000, n) + bytes(toc) + bytes(chunks))


def _argb_pixels_to_cairo_surface(w: int, h: int, argb_pixels: list[int]) -> cairo.ImageSurface | None:
    if w <= 0 or h <= 0 or len(argb_pixels) != w * h:
        return None
    stride = cairo.ImageSurface.format_stride_for_width(cairo.FORMAT_ARGB32, w)
    if stride != w * 4:
        return None
    raw = struct.pack(f"<{len(argb_pixels)}I", *argb_pixels)
    buf = bytearray(raw)
    if sys.byteorder != "little":
        for off in range(0, len(buf), 4):
            buf[off : off + 4] = buf[off : off + 4][::-1]
    try:
        tmp = cairo.ImageSurface.create_for_data(buf, cairo.FORMAT_ARGB32, w, h, stride)
        owned = cairo.ImageSurface(cairo.FORMAT_ARGB32, w, h)
        ctx = cairo.Context(owned)
        ctx.set_source_surface(tmp, 0, 0)
        ctx.paint()
        tmp.finish()
        return owned
    except Exception:
        return None


def _load_cursor_file_surface(path: Path, target_size: int = 32) -> cairo.ImageSurface | None:
    """Load an XCursor, Windows .cur/.ico, or .png/.svg image as a Cairo ARGB32 preview surface."""
    if not path.is_file():
        return None
    try:
        head = path.read_bytes()[:16]
    except OSError:
        return None
    if head[:4] == b"Xcur":
        return _read_xcursor_surface(path, target_size)
    if len(head) >= 6 and head[:2] == b"\x00\x00" and head[2:4] in (b"\x01\x00", b"\x02\x00"):
        try:
            frames = _parse_cur_blob_frames(path.read_bytes(), target_size=target_size)
        except OSError:
            frames = []
        if frames:
            w, h, _hx, _hy, argb = frames[0]
            return _argb_pixels_to_cairo_surface(w, h, argb)
    dec = _decode_image_via_pixbuf(path, max_dim=max(48, target_size))
    if dec is None and head[:8] == b"\x89PNG\r\n\x1a\n":
        try:
            dec = _decode_png_bytes_pure(path.read_bytes())
        except OSError:
            dec = None
    if dec is not None:
        w, h, rgba = dec
        return _argb_pixels_to_cairo_surface(w, h, _rgba_bytes_to_xcur_argb(w, h, rgba))
    return None


def _convert_cursor_file_to_xcursor(
    src_path: Path,
    out_path: Path,
    *,
    role_id: str = "normal",
    target_size: int = 32,
) -> bool:
    """Convert/copy an XCursor, Windows .cur/.ico, or .png file into a valid Linux XCursor binary."""
    if not src_path.is_file():
        return False
    try:
        blob = src_path.read_bytes()
    except OSError:
        return False
    if len(blob) >= 16 and blob[:4] == b"Xcur":
        try:
            out_path.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(src_path, out_path)
            return True
        except OSError:
            return False

    if len(blob) >= 6 and blob[:2] == b"\x00\x00" and blob[2:4] in (b"\x01\x00", b"\x02\x00"):
        parsed = _parse_cur_blob_frames(blob, target_size=target_size)
        if parsed:
            xframes = [(w, w, h, hx, hy, 0, px) for (w, h, hx, hy, px) in parsed]
            try:
                _write_xcursor_binary(out_path, xframes)
                return True
            except OSError:
                return False

    dec = _decode_image_via_pixbuf(src_path, max_dim=max(48, target_size))
    if dec is None and blob[:8] == b"\x89PNG\r\n\x1a\n":
        dec = _decode_png_bytes_pure(blob)
    if dec is not None:
        w, h, rgba = dec
        centered = role_id in (
            "busy",
            "precision",
            "text",
            "unavailable",
            "resize_v",
            "resize_h",
            "resize_d1",
            "resize_d2",
            "move",
        )
        hx = (w // 2) if centered else min(3, max(0, w - 1))
        hy = (h // 2) if centered else min(2, max(0, h - 1))
        argb = _rgba_bytes_to_xcur_argb(w, h, rgba)
        try:
            _write_xcursor_binary(out_path, [(max(w, h), w, h, hx, hy, 0, argb)])
            return True
        except OSError:
            return False
    return False


def materialize_custom_cursor_theme(
    base_theme: str,
    overrides: dict[str, str],
    *,
    theme_name: str = CUSTOM_CURSOR_THEME_ID,
    display_name: str | None = None,
    target_size: int = 32,
) -> Path | None:
    """
    Generate ~/.icons/Aero7-Custom-Cursors/ (plus ~/.local/share/icons/ symlink mirror)
    containing index.theme + binary XCursor overrides & Freedesktop aliases.
    """
    icon_dir = Path.home() / ".icons" / theme_name
    cursors_dir = icon_dir / "cursors"
    try:
        cursors_dir.mkdir(parents=True, exist_ok=True)
    except OSError:
        return None

    # Clean stale cursor overrides so removed entries cleanly fall back to Inherits
    try:
        for old in list(cursors_dir.iterdir()):
            if old.is_file() or old.is_symlink():
                try:
                    old.unlink()
                except OSError:
                    pass
    except OSError:
        pass

    inherits_chain: list[str] = []
    for cand in (base_theme, "Aero7-Cursors", "Adwaita"):
        if cand and cand != theme_name and cand not in inherits_chain:
            inherits_chain.append(cand)
    inherits_str = ",".join(inherits_chain) if inherits_chain else "Adwaita"
    label = (display_name or theme_name).strip() or theme_name

    index_txt = (
        "[Icon Theme]\n"
        f"Name={label}\n"
        "Comment=Aero7 Custom Mouse Pointer Scheme\n"
        f"Inherits={inherits_str}\n"
    )
    try:
        (icon_dir / "index.theme").write_bytes(index_txt.encode("utf-8"))
    except OSError:
        return None

    for role_id, raw_src in (overrides or {}).items():
        if not raw_src:
            continue
        role_meta = CURSOR_ROLES_15_BY_ID.get(role_id)
        if role_meta is None:
            continue
        src_p = Path(raw_src)
        if not src_p.is_file():
            continue
        _rid, _lkey, canonical, aliases, _css_cur = role_meta
        dst_canonical = cursors_dir / canonical
        if not _convert_cursor_file_to_xcursor(
            src_p, dst_canonical, role_id=role_id, target_size=target_size
        ):
            continue
        for alias in aliases:
            if alias == canonical:
                continue
            dst_alias = cursors_dir / alias
            try:
                if dst_alias.exists() or dst_alias.is_symlink():
                    dst_alias.unlink()
                os.symlink(canonical, dst_alias)
            except OSError:
                try:
                    shutil.copy2(dst_canonical, dst_alias)
                except OSError:
                    pass

    # Mirror/symlink into ~/.local/share/icons/ so GTK4 & Mutter Wayland discover it immediately
    xdg_icons = Path.home() / ".local" / "share" / "icons"
    xdg_link = xdg_icons / theme_name
    try:
        xdg_icons.mkdir(parents=True, exist_ok=True)
        if xdg_link.is_symlink():
            if xdg_link.resolve() != icon_dir.resolve():
                xdg_link.unlink()
                os.symlink(icon_dir, xdg_link)
        elif not xdg_link.exists():
            os.symlink(icon_dir, xdg_link)
    except OSError:
        pass

    return icon_dir


def make_mouse_diagram_widget(
    is_left_handed: Callable[[], bool],
    *,
    on_toggle: Callable[[], None] | None = None,
) -> Gtk.DrawingArea:
    """Classic Windows 7 Mouse Properties button highlight diagram (Left vs Right primary)."""
    da = Gtk.DrawingArea()
    da.set_content_width(72)
    da.set_content_height(84)
    da.set_valign(Gtk.Align.CENTER)
    if on_toggle is not None:
        da.set_cursor_from_name("pointer")
        click = Gtk.GestureClick()

        def _on_pressed(_g: Gtk.GestureClick, _n: int, _x: float, _y: float) -> None:
            on_toggle()
            da.queue_draw()

        click.connect("pressed", _on_pressed)
        da.add_controller(click)

    def _draw(_a: Gtk.DrawingArea, cr: cairo.Context, w: int, h: int) -> None:
        left_hand = is_left_handed()
        cx = w / 2.0
        # Soft ground shadow
        cr.save()
        cr.translate(cx, h - 8.0)
        cr.scale(1.0, 0.28)
        sh = cairo.RadialGradient(0, 0, 4, 0, 0, 26)
        sh.add_color_stop_rgba(0.0, 0.06, 0.14, 0.24, 0.26)
        sh.add_color_stop_rgba(1.0, 0.06, 0.14, 0.24, 0.0)
        cr.set_source(sh)
        cr.arc(0, 0, 26, 0, math.tau)
        cr.fill()
        cr.restore()

        # Mouse cord stub at top
        cr.set_source_rgb(0.46, 0.54, 0.64)
        cr.set_line_width(2.0)
        cr.move_to(cx, 1.0)
        cr.line_to(cx, 10.0)
        cr.stroke()

        # Mouse body rounded capsule
        bx, by, bw, bh = cx - 22.0, 9.0, 44.0, 64.0
        r = 18.0

        def _rounded_body() -> None:
            cr.new_sub_path()
            cr.arc(bx + bw - r, by + r, r, -math.pi / 2, 0)
            cr.arc(bx + bw - r, by + bh - r, r, 0, math.pi / 2)
            cr.arc(bx + r, by + bh - r, r, math.pi / 2, math.pi)
            cr.arc(bx + r, by + r, r, math.pi, 3 * math.pi / 2)
            cr.close_path()

        _rounded_body()
        body_grad = cairo.LinearGradient(bx, by, bx, by + bh)
        body_grad.add_color_stop_rgb(0.0, 0.98, 0.99, 1.0)
        body_grad.add_color_stop_rgb(0.55, 0.90, 0.94, 0.98)
        body_grad.add_color_stop_rgb(1.0, 0.80, 0.86, 0.93)
        cr.set_source(body_grad)
        cr.fill()

        # Clip to mouse body and highlight primary button
        cr.save()
        _rounded_body()
        cr.clip()
        btn_grad = cairo.LinearGradient(bx, by, bx, by + 30.0)
        btn_grad.add_color_stop_rgb(0.0, 0.44, 0.78, 1.0)
        btn_grad.add_color_stop_rgb(0.48, 0.22, 0.60, 0.94)
        btn_grad.add_color_stop_rgb(1.0, 0.10, 0.42, 0.78)
        cr.set_source(btn_grad)
        if left_hand:
            cr.rectangle(cx, by, bw / 2.0, 30.0)
        else:
            cr.rectangle(bx, by, bw / 2.0, 30.0)
        cr.fill()

        # Top glass gloss highlight
        gloss = cairo.LinearGradient(bx, by, bx, by + 14.0)
        gloss.add_color_stop_rgba(0.0, 1.0, 1.0, 1.0, 0.52)
        gloss.add_color_stop_rgba(1.0, 1.0, 1.0, 1.0, 0.0)
        cr.set_source(gloss)
        cr.rectangle(bx, by, bw, 14.0)
        cr.fill()

        # Divider lines
        cr.set_source_rgb(0.42, 0.54, 0.66)
        cr.set_line_width(1.0)
        cr.move_to(bx, by + 30.0)
        cr.line_to(bx + bw, by + 30.0)
        cr.move_to(cx, by)
        cr.line_to(cx, by + 30.0)
        cr.stroke()
        cr.restore()

        # Scroll wheel pill
        cr.set_source_rgb(0.28, 0.38, 0.50)
        cr.rectangle(cx - 2.6, by + 7.5, 5.2, 13.0)
        cr.fill()
        cr.set_source_rgba(1.0, 1.0, 1.0, 0.45)
        cr.rectangle(cx - 1.4, by + 9.0, 2.0, 4.0)
        cr.fill()

        # Outer mouse border
        _rounded_body()
        cr.set_line_width(1.4)
        cr.set_source_rgb(0.28, 0.42, 0.58)
        cr.stroke()

    da.set_draw_func(_draw)
    return da


def _make_folder_dblclick_widget(
    get_threshold_ms: Callable[[], int],
    *,
    on_toggled: Callable[[bool], None] | None = None,
) -> tuple[Gtk.DrawingArea, Callable[[], None]]:
    """
    Authentic Windows 7 Double-Click Test Folder widget.
    Detects consecutive clicks strictly against the live slider threshold (get_threshold_ms())
    and toggles a glossy Aero yellow folder between Closed and Open with a pop bounce.
    """
    da = Gtk.DrawingArea()
    da.set_content_width(68)
    da.set_content_height(64)
    da.set_halign(Gtk.Align.CENTER)
    da.set_valign(Gtk.Align.CENTER)
    da.set_cursor_from_name("pointer")

    state: dict[str, Any] = {
        "open": False,
        "last_click_ms": 0.0,
        "last_x": -999.0,
        "last_y": -999.0,
        "pulse": 0.0,
        "timer_id": 0,
    }

    def _cancel_timer() -> None:
        tid = state.get("timer_id", 0)
        if tid:
            try:
                GLib.source_remove(tid)
            except Exception:
                pass
            state["timer_id"] = 0

    def _start_pulse() -> None:
        _cancel_timer()
        state["pulse"] = 1.0

        def _tick() -> bool:
            state["pulse"] = max(0.0, float(state["pulse"]) - 0.18)
            da.queue_draw()
            if state["pulse"] <= 0.01:
                state["timer_id"] = 0
                return False
            return True

        state["timer_id"] = GLib.timeout_add(24, _tick)

    click_ctrl = Gtk.GestureClick()
    click_ctrl.set_button(0)

    def _on_click(_g: Gtk.GestureClick, _n_press: int, x: float, y: float) -> None:
        now_ms = time.monotonic() * 1000.0
        dt = now_ms - float(state["last_click_ms"])
        dist = math.hypot(x - float(state["last_x"]), y - float(state["last_y"]))
        thresh = max(DOUBLE_CLICK_MIN_MS, min(DOUBLE_CLICK_MAX_MS, int(get_threshold_ms())))
        if 15.0 <= dt <= float(thresh) and dist <= 24.0:
            state["open"] = not bool(state["open"])
            state["last_click_ms"] = 0.0
            _start_pulse()
            da.queue_draw()
            if on_toggled is not None:
                on_toggled(bool(state["open"]))
        else:
            state["last_click_ms"] = now_ms
            state["last_x"] = x
            state["last_y"] = y

    click_ctrl.connect("pressed", _on_click)
    da.add_controller(click_ctrl)
    da.connect("destroy", lambda _w: _cancel_timer())

    def _draw(_a: Gtk.DrawingArea, cr: cairo.Context, w: int, h: int) -> None:
        is_open = bool(state["open"])
        pulse = float(state["pulse"])
        cx, cy = w / 2.0, h / 2.0

        # Subtle sparkle ring when double-click succeeds
        if pulse > 0.02:
            cr.save()
            cr.set_source_rgba(0.18, 0.62, 0.96, 0.45 * pulse)
            cr.set_line_width(2.0)
            cr.arc(cx, cy, 18.0 + (1.0 - pulse) * 14.0, 0, math.tau)
            cr.stroke()
            cr.restore()

        cr.save()
        scale = 1.0 + 0.08 * math.sin(pulse * math.pi)
        cr.translate(cx, cy + 2.0)
        cr.scale(scale, scale)
        cr.translate(-22.0, -18.0)

        # Back folder plate + tab
        cr.move_to(2, 6)
        cr.line_to(16, 6)
        cr.line_to(20, 10)
        cr.line_to(41, 10)
        cr.line_to(41, 34)
        cr.line_to(2, 34)
        cr.close_path()
        back_g = cairo.LinearGradient(0, 6, 0, 34)
        back_g.add_color_stop_rgb(0.0, 0.99, 0.87, 0.42)
        back_g.add_color_stop_rgb(1.0, 0.88, 0.66, 0.16)
        cr.set_source(back_g)
        cr.fill_preserve()
        cr.set_line_width(1.1)
        cr.set_source_rgb(0.68, 0.48, 0.10)
        cr.stroke()

        if is_open:
            # Crisp white document sheets peeking out of open folder
            cr.rectangle(7, 4, 24, 24)
            cr.set_source_rgb(1.0, 1.0, 1.0)
            cr.fill_preserve()
            cr.set_source_rgb(0.66, 0.74, 0.82)
            cr.set_line_width(1.0)
            cr.stroke()

            cr.set_source_rgb(0.42, 0.62, 0.84)
            for ly in (9, 13, 17):
                cr.move_to(11, ly)
                cr.line_to(26, ly)
            cr.stroke()

            # Tilted open front flap
            cr.move_to(2, 34)
            cr.line_to(7, 17)
            cr.line_to(44, 17)
            cr.line_to(40, 34)
            cr.close_path()
            front_g = cairo.LinearGradient(0, 17, 0, 34)
            front_g.add_color_stop_rgb(0.0, 1.0, 0.94, 0.58)
            front_g.add_color_stop_rgb(0.55, 0.98, 0.82, 0.30)
            front_g.add_color_stop_rgb(1.0, 0.92, 0.68, 0.16)
            cr.set_source(front_g)
            cr.fill_preserve()
            cr.set_line_width(1.1)
            cr.set_source_rgb(0.68, 0.48, 0.10)
            cr.stroke()
        else:
            # Closed front folder cover with Win7 gloss bar
            cr.rectangle(2, 12, 39, 22)
            front_g = cairo.LinearGradient(0, 12, 0, 34)
            front_g.add_color_stop_rgb(0.0, 1.0, 0.93, 0.56)
            front_g.add_color_stop_rgb(0.45, 0.99, 0.84, 0.34)
            front_g.add_color_stop_rgb(1.0, 0.92, 0.70, 0.18)
            cr.set_source(front_g)
            cr.fill_preserve()
            cr.set_line_width(1.1)
            cr.set_source_rgb(0.68, 0.48, 0.10)
            cr.stroke()
            cr.set_source_rgba(1.0, 1.0, 1.0, 0.55)
            cr.rectangle(3, 13, 37, 3)
            cr.fill()
        cr.restore()

    da.set_draw_func(_draw)
    return da, _cancel_timer


def _make_mp_option_icon(kind: str) -> Gtk.DrawingArea:
    """Compact Win7 Mouse Properties Cairo illustration (38x34) for Pointer Options & Wheel tabs."""
    da = Gtk.DrawingArea()
    da.set_content_width(38)
    da.set_content_height(34)
    da.set_valign(Gtk.Align.START)

    def _draw(_a: Gtk.DrawingArea, cr: cairo.Context, w: int, h: int) -> None:
        cx, cy = w / 2.0, h / 2.0
        if kind == "motion":
            # Arrow with horizontal speed lines
            cr.set_source_rgba(0.24, 0.56, 0.86, 0.70)
            cr.set_line_width(1.4)
            for y_off, x0 in ((10, 4), (16, 2), (22, 6)):
                cr.move_to(x0, y_off)
                cr.line_to(14, y_off)
            cr.stroke()
            _draw_fallback_cursor_vector(cr, "normal", cx + 6, cy + 1, 22.0)
        elif kind == "snap":
            # Tiny Win7 OK button + arrow pointing at it
            cr.rectangle(4, 14, 24, 13)
            cr.set_source_rgb(0.92, 0.95, 0.99)
            cr.fill_preserve()
            cr.set_source_rgb(0.24, 0.50, 0.72)
            cr.set_line_width(1.2)
            cr.stroke()
            cr.set_source_rgb(0.12, 0.22, 0.34)
            cr.select_font_face("Sans", cairo.FONT_SLANT_NORMAL, cairo.FONT_WEIGHT_NORMAL)
            cr.set_font_size(8.5)
            cr.move_to(9, 23.5)
            cr.show_text("OK")
            _draw_fallback_cursor_vector(cr, "normal", cx + 7, cy - 2, 18.0)
        elif kind == "trails":
            for i, alpha in enumerate((0.22, 0.48, 0.96)):
                cr.save()
                cr.translate(i * 6.5 - 6.0, i * 2.0 - 2.0)
                cr.set_source_rgba(0.14, 0.30, 0.48, alpha)
                _draw_fallback_cursor_vector(cr, "normal", cx, cy, 18.0)
                cr.restore()
        elif kind == "typing":
            cr.rectangle(5, 6, 28, 22)
            cr.set_source_rgb(1.0, 1.0, 1.0)
            cr.fill_preserve()
            cr.set_source_rgb(0.48, 0.58, 0.68)
            cr.set_line_width(1.1)
            cr.stroke()
            cr.set_source_rgb(0.26, 0.34, 0.44)
            for y_off, x1 in ((12, 26), (17, 22), (22, 28)):
                cr.move_to(9, y_off)
                cr.line_to(x1, y_off)
            cr.stroke()
        elif kind == "ctrl":
            # Sonar concentric rings around pointer
            for rad, alpha in ((13.0, 0.35), (9.0, 0.60), (5.0, 0.85)):
                cr.set_source_rgba(0.14, 0.52, 0.88, alpha)
                cr.set_line_width(1.3)
                cr.arc(cx, cy, rad, 0, math.tau)
                cr.stroke()
            _draw_fallback_cursor_vector(cr, "normal", cx + 2, cy + 2, 16.0)
        elif kind in ("wheel_v", "wheel_h"):
            # Mini mouse with vertical or horizontal scroll arrows
            cr.set_source_rgb(0.92, 0.95, 0.99)
            cr.arc(cx, cy, 11.0, 0, math.tau)
            cr.fill_preserve()
            cr.set_source_rgb(0.32, 0.46, 0.62)
            cr.set_line_width(1.2)
            cr.stroke()
            cr.set_source_rgb(0.16, 0.50, 0.84)
            cr.set_line_width(2.0)
            if kind == "wheel_v":
                cr.move_to(cx, cy - 8)
                cr.line_to(cx, cy + 8)
                cr.stroke()
            else:
                cr.move_to(cx - 8, cy)
                cr.line_to(cx + 8, cy)
                cr.stroke()

    da.set_draw_func(_draw)
    return da


# ---------------------------------------------------------------------------
# Backend 4: Default Programs (gio mime + Desktop Entry Metadata)
# ---------------------------------------------------------------------------

def _desktop_search_dirs() -> list[Path]:
    dirs = [
        Path.home() / ".local" / "share" / "applications",
        Path("/usr/local/share/applications"),
        Path("/usr/share/applications"),
    ]
    for extra in os.environ.get("XDG_DATA_DIRS", "").split(":"):
        if extra:
            p = Path(extra) / "applications"
            if p not in dirs:
                dirs.append(p)
    return dirs


def find_desktop_file(desktop_id: str) -> Path | None:
    if not desktop_id:
        return None
    for d in _desktop_search_dirs():
        cand = d / desktop_id
        try:
            if cand.is_file():
                return cand
        except OSError:
            continue
    return None


def resolve_desktop_app_meta(desktop_id: str) -> dict[str, str]:
    """Return human-readable Name, Icon, and badge for a .desktop ID."""
    meta = {
        "id": desktop_id,
        "name": desktop_id.removesuffix(".desktop"),
        "icon": "application-x-executable",
        "tag": "",
    }
    if desktop_id.startswith("org.aero7."):
        meta["tag"] = "Aero7"
    elif desktop_id == "org.potplayer.Linux.desktop":
        meta["tag"] = "PotPlayer"

    # Try Gio.DesktopAppInfo first (honors localized Name[])
    try:
        dai = Gio.DesktopAppInfo.new(desktop_id)
        if dai is None:
            fpath = find_desktop_file(desktop_id)
            if fpath is not None:
                dai = Gio.DesktopAppInfo.new_from_filename(str(fpath))
        if dai is not None:
            name = dai.get_display_name() or dai.get_name()
            if name:
                meta["name"] = name
            gicon = dai.get_icon()
            if gicon is not None and hasattr(gicon, "get_names"):
                names = gicon.get_names()
                if names:
                    meta["icon"] = names[0]
            elif gicon is not None:
                meta["icon"] = gicon.to_string() or meta["icon"]
            return meta
    except Exception:
        pass

    # Fallback direct INI parse for local .desktop files
    fpath = find_desktop_file(desktop_id)
    if fpath is not None:
        cp = configparser.ConfigParser(interpolation=None)
        try:
            cp.read(fpath, encoding="utf-8")
            if cp.has_section("Desktop Entry"):
                if cp.has_option("Desktop Entry", "Name"):
                    meta["name"] = cp.get("Desktop Entry", "Name").strip() or meta["name"]
                if cp.has_option("Desktop Entry", "Icon"):
                    meta["icon"] = cp.get("Desktop Entry", "Icon").strip() or meta["icon"]
        except Exception:
            pass
    return meta


def query_gio_mime(probe_mime: str, preferred_ids: tuple[str, ...] = ()) -> tuple[str, list[dict[str, str]]]:
    """Query default handler and candidate applications for a MIME type via `gio mime` + Gio.AppInfo."""
    default_id = ""
    cand_ids: list[str] = []

    gio_exe = shutil.which("gio")
    if gio_exe:
        rc, out = _run_cmd([gio_exe, "mime", probe_mime])
        if rc == 0 and out:
            for line in out.splitlines():
                stripped = line.strip()
                if not stripped:
                    continue
                if stripped.startswith("Default application for"):
                    if ":" in stripped:
                        val = stripped.split(":", 1)[1].strip()
                        if val.endswith(".desktop"):
                            default_id = val
                elif stripped.endswith(".desktop") and " " not in stripped:
                    if stripped not in cand_ids:
                        cand_ids.append(stripped)

    # Supplement with Gio.AppInfo so all installed handlers appear reliably
    try:
        if not default_id:
            def_app = Gio.AppInfo.get_default_for_type(probe_mime, False)
            if def_app is not None and def_app.get_id():
                default_id = str(def_app.get_id())
        for app_info in Gio.AppInfo.get_all_for_type(probe_mime):
            aid = app_info.get_id()
            if aid and aid.endswith(".desktop") and aid not in cand_ids:
                cand_ids.append(str(aid))
    except Exception:
        pass

    # Ensure installed preferred Aero7 / PotPlayer / system apps are always discoverable
    for pid in preferred_ids:
        if pid not in cand_ids and find_desktop_file(pid) is not None:
            cand_ids.insert(0, pid)

    if default_id and default_id not in cand_ids:
        cand_ids.insert(0, default_id)

    # Order: current default first, then preferred companions, then remaining alphabetically
    pref_rank = {pid: idx for idx, pid in enumerate(preferred_ids)}
    metas = [resolve_desktop_app_meta(cid) for cid in cand_ids]
    metas.sort(
        key=lambda m: (
            0 if m["id"] == default_id else 1,
            pref_rank.get(m["id"], 999),
            m["name"].lower(),
        )
    )
    return default_id, metas


def apply_gio_mime_default(mime_types: tuple[str, ...], desktop_id: str) -> tuple[bool, int]:
    """Apply a default desktop handler across all MIME types in a category via `gio mime`."""
    if not desktop_id:
        return False, 0
    gio_exe = shutil.which("gio")
    xdg_exe = shutil.which("xdg-mime")
    updated = 0
    for mt in mime_types:
        ok = False
        if gio_exe:
            rc, _ = _run_cmd([gio_exe, "mime", mt, desktop_id], timeout=4.0)
            ok = rc == 0
        if not ok and xdg_exe:
            rc, _ = _run_cmd([xdg_exe, "default", desktop_id, mt], timeout=4.0)
            ok = rc == 0
        if ok:
            updated += 1
    return updated > 0, updated


# ---------------------------------------------------------------------------
# Scoped Win7 Win32 Local Stylesheet & Cairo Primitives (M10.3 / M10.4)
# ---------------------------------------------------------------------------

_HW_LOCAL_CSS_LOADED = False
_HW_LOCAL_CSS_DISPLAY: Any = None

_SOUND_PROPS_TAB_INDEX: dict[str, int] = {
    "playback": 0,
    "recording": 1,
    "sounds": 2,
    "communications": 3,
}

_HW_LOCAL_CSS = """
/* Scoped Win7 Classic 4-Tab Sound Properties Dialog & De-Cardified Hardware Pages (priority 818) */
window.aero7-sound-props-dialog .aero7-win7-propsheet {
  padding: 8px 10px 8px 10px;
}

window.aero7-sound-props-dialog .sp-tab-body {
  padding: 10px 12px 10px 12px;
  background-color: #ffffff;
  color: #141c24;
}

window.aero7-sound-props-dialog label.sp-desc {
  color: #141c24;
  font-size: 8.8pt;
}

window.aero7-sound-props-dialog label.sp-field-lbl {
  color: #141c24;
  font-size: 8.8pt;
  font-weight: 400;
}

window.aero7-sound-props-dialog label.sp-dev-title {
  color: #101820;
  font-size: 9.0pt;
  font-weight: 400;
}

window.aero7-sound-props-dialog label.sp-dev-sub {
  color: #4c5866;
  font-size: 8.3pt;
  font-weight: 400;
}

window.aero7-sound-props-dialog .sp-sunken-scroll {
  border-top: 1px solid #828790;
  border-left: 1px solid #828790;
  border-right: 1px solid #c8cfd8;
  border-bottom: 1px solid #c8cfd8;
  border-radius: 0;
  background-color: #ffffff;
}

window.aero7-sound-props-dialog list.sp-device-list,
window.aero7-sound-props-dialog .sp-device-list {
  background-color: #ffffff;
  color: #101820;
}

window.aero7-sound-props-dialog list.sp-device-list > row {
  padding: 5px 8px;
  border-bottom: 1px solid #f0f3f7;
  background-color: #ffffff;
  background-image: none;
  color: #101820;
}

window.aero7-sound-props-dialog list.sp-device-list > row:hover {
  background-color: #edf6ff;
  background-image: none;
}

window.aero7-sound-props-dialog list.sp-device-list > row:selected,
window.aero7-sound-props-dialog list.sp-device-list > row:selected:hover {
  background-color: #cde6ff;
  background-image: none;
  color: #0b1420;
  border: 1px solid #84bce8;
}

window.aero7-sound-props-dialog list.sp-device-list > row:selected label.sp-dev-title,
window.aero7-sound-props-dialog list.sp-device-list > row:selected label.sp-dev-sub {
  color: #0b1420;
}

window.aero7-sound-props-dialog list.sp-tree-list,
window.aero7-sound-props-dialog .sp-tree-list {
  background-color: #ffffff;
  color: #101820;
}

window.aero7-sound-props-dialog list.sp-tree-list > row {
  min-height: 19px;
  padding: 0 5px;
  background-color: #ffffff;
  background-image: none;
  color: #101820;
}

window.aero7-sound-props-dialog list.sp-tree-list > row:hover {
  background-color: #edf6ff;
  background-image: none;
}

window.aero7-sound-props-dialog list.sp-tree-list > row:selected,
window.aero7-sound-props-dialog list.sp-tree-list > row:selected:hover {
  background-color: #3399ff;
  background-image: none;
  color: #ffffff;
}

window.aero7-sound-props-dialog list.sp-tree-list > row:selected label {
  color: #ffffff;
}

window.aero7-sound-props-dialog dropdown.sp-dropdown > button {
  min-height: 23px;
  padding: 1px 7px;
  border-radius: 2px;
  border: 1px solid #7f9db9;
  background-color: #ffffff;
  background-image: linear-gradient(
    to bottom,
    #f8fafc 0%,
    #eef3f8 48%,
    #e2eaf2 52%,
    #f0f5fa 100%
  );
  color: #101820;
  font-size: 8.8pt;
}

window.aero7-sound-props-dialog dropdown.sp-dropdown > button:hover {
  border-color: #3c7fb1;
  background-image: linear-gradient(
    to bottom,
    #eaf6fd 0%,
    #d9f0fc 48%,
    #bee6fd 52%,
    #a7d9f5 100%
  );
}

window.aero7-sound-props-dialog button.sp-btn {
  min-width: 72px;
  min-height: 23px;
  padding: 1px 8px;
  font-size: 8.8pt;
}

window.aero7-sound-props-dialog button.sp-btn-wide {
  min-width: 88px;
  min-height: 23px;
  padding: 1px 8px;
  font-size: 8.8pt;
}

window.aero7-sound-props-dialog checkbutton.sp-comm-radio {
  padding: 3px 0;
  color: #141c24;
  font-size: 8.9pt;
}

/* Authentic Win7 Radio Buttons with clean indicator-to-label gap across Hardware pages & dialogs */
checkbutton.hw-win7-radio {
  padding: 2px 4px 2px 0;
  color: #141c24;
  font-size: 9.3pt;
}

checkbutton.hw-win7-radio > radio {
  min-width: 14px;
  min-height: 14px;
  margin-right: 7px;
  border-radius: 999px;
  border: 1px solid #8e8f8f;
  background-color: #ffffff;
  background-image: linear-gradient(to bottom, #e6e9ed 0%, #ffffff 100%);
  color: transparent;
  -gtk-icon-source: none;
}

checkbutton.hw-win7-radio:hover > radio {
  border-color: #3c7fb1;
  background-image: linear-gradient(to bottom, #def1fd 0%, #ffffff 100%);
}

checkbutton.hw-win7-radio > radio:checked {
  border-color: #3c7fb1;
  color: transparent;
  -gtk-icon-source: none;
  background-image: radial-gradient(
    circle at 38% 36%,
    #78c8ff 0%,
    #2484d8 30%,
    #1458a4 44%,
    #ffffff 50%,
    #f2f7fc 100%
  );
}

/* De-Cardified Win7 Hardware Sub-Page Primitives (Sound / Display / Mouse / Default Programs) */
.hw-win7-action-entry {
  padding: 3px 2px;
  background-color: transparent;
  border: none;
}

button.hw-win7-action-link {
  min-height: 0;
  min-width: 0;
  padding: 0;
  margin: 0;
  border: none;
  border-radius: 0;
  background-color: transparent;
  background-image: none;
  box-shadow: none;
  color: #0066cc;
  font-size: 10.0pt;
  font-weight: 400;
}

button.hw-win7-action-link:hover {
  color: #3399ff;
  text-decoration-line: underline;
  background-color: transparent;
  background-image: none;
  border: none;
}

button.hw-win7-action-link:hover label {
  color: #3399ff;
  text-decoration-line: underline;
}

label.hw-win7-action-desc {
  color: #2b3440;
  font-size: 8.7pt;
}

label.hw-win7-meta-text {
  color: #5a6a7c;
  font-size: 8.4pt;
}

.hw-win7-hrule {
  min-height: 1px;
  margin-top: 8px;
  margin-bottom: 8px;
  background-color: #d6dfee;
}

.hw-win7-flat-block {
  padding: 4px 0 8px 0;
  background-color: transparent;
  border: none;
}

label.hw-disp-preview-hdr {
  color: #1e395b;
  font-size: 9.2pt;
  font-weight: 400;
}

.hw-win7-preview-rule {
  min-height: 1px;
  background-color: #c4d2e2;
}

label.hw-disp-scale-100 {
  color: #101820;
  font-size: 9.3pt;
  font-weight: 400;
}

label.hw-disp-scale-125 {
  color: #101820;
  font-size: 10.6pt;
  font-weight: 400;
}

label.hw-disp-scale-150 {
  color: #101820;
  font-size: 12.2pt;
  font-weight: 400;
}

.hw-win7-assoc-frame {
  border-top: 1px solid #828790;
  border-left: 1px solid #828790;
  border-right: 1px solid #c8cfd8;
  border-bottom: 1px solid #c8cfd8;
  border-radius: 0;
  background-color: #ffffff;
}

.hw-win7-assoc-hdr {
  padding: 4px 10px;
  background-color: #f3f6fa;
  background-image: linear-gradient(to bottom, #ffffff 0%, #eef2f7 100%);
  border-bottom: 1px solid #d0d8e2;
}

.hw-win7-assoc-hdr-sep {
  min-width: 1px;
  background-color: #d0d8e2;
}

label.hw-win7-assoc-hdr-lbl {
  color: #3e4e60;
  font-size: 8.5pt;
  font-weight: 600;
}

.hw-win7-assoc-row {
  padding: 5px 10px;
  border-bottom: 1px solid #edf2f7;
  background-color: #ffffff;
}

.hw-win7-assoc-row:last-child {
  border-bottom: none;
}

.hw-win7-assoc-row:hover {
  background-color: #f2f8ff;
}

.hw-win7-cursor-strip {
  padding: 8px 10px;
  border-top: 1px solid #828790;
  border-left: 1px solid #828790;
  border-right: 1px solid #c8cfd8;
  border-bottom: 1px solid #c8cfd8;
  border-radius: 0;
  background-color: #ffffff;
}

.hw-win7-cursor-cell {
  padding: 4px 6px;
  border-radius: 2px;
  border: 1px solid transparent;
  background-color: transparent;
}

.hw-win7-cursor-cell:hover {
  border-color: #8abce8;
  background-color: #edf6ff;
}
"""


def _ensure_hw_local_css() -> None:
    global _HW_LOCAL_CSS_LOADED, _HW_LOCAL_CSS_DISPLAY
    display = Gdk.Display.get_default()
    if display is None:
        return
    if _HW_LOCAL_CSS_LOADED and _HW_LOCAL_CSS_DISPLAY is display:
        return
    provider = Gtk.CssProvider()
    if hasattr(provider, "load_from_string"):
        provider.load_from_string(_HW_LOCAL_CSS)
    else:
        provider.load_from_data(_HW_LOCAL_CSS.encode("utf-8"))
    Gtk.StyleContext.add_provider_for_display(
        display,
        provider,
        Gtk.STYLE_PROVIDER_PRIORITY_USER + 18,
    )
    _HW_LOCAL_CSS_LOADED = True
    _HW_LOCAL_CSS_DISPLAY = display


def _make_default_check_badge(is_default_fn: Callable[[], bool]) -> Gtk.DrawingArea:
    """Classic Windows 7 green circular white-checkmark overlay badge for default audio devices."""
    da = Gtk.DrawingArea()
    da.set_content_width(16)
    da.set_content_height(16)
    da.set_halign(Gtk.Align.END)
    da.set_valign(Gtk.Align.END)

    def _draw(_a: Gtk.DrawingArea, cr: cairo.Context, w: int, h: int) -> None:
        if not is_default_fn():
            return
        cx, cy = w / 2.0, h / 2.0
        r = min(w, h) / 2.0 - 1.0
        # Crisp white outer halo ring
        cr.arc(cx, cy, r + 0.6, 0, math.tau)
        cr.set_source_rgba(1.0, 1.0, 1.0, 0.96)
        cr.fill()
        # Glossy emerald green Win7 circle
        g = cairo.LinearGradient(0, cy - r, 0, cy + r)
        g.add_color_stop_rgb(0.0, 0.36, 0.86, 0.38)
        g.add_color_stop_rgb(0.48, 0.16, 0.68, 0.20)
        g.add_color_stop_rgb(1.0, 0.10, 0.50, 0.14)
        cr.arc(cx, cy, r - 0.5, 0, math.tau)
        cr.set_source(g)
        cr.fill_preserve()
        cr.set_line_width(0.8)
        cr.set_source_rgb(0.08, 0.40, 0.12)
        cr.stroke()
        # Top glass highlight arc
        cr.arc(cx, cy - r * 0.25, r * 0.55, math.pi, math.tau)
        cr.set_source_rgba(1.0, 1.0, 1.0, 0.36)
        cr.fill()
        # Crisp white checkmark
        cr.set_source_rgb(1.0, 1.0, 1.0)
        cr.set_line_width(2.0)
        cr.set_line_cap(cairo.LINE_CAP_ROUND)
        cr.set_line_join(cairo.LINE_JOIN_ROUND)
        cr.move_to(cx - 3.3, cy + 0.1)
        cr.line_to(cx - 0.8, cy + 2.7)
        cr.line_to(cx + 3.6, cy - 2.6)
        cr.stroke()

    da.set_draw_func(_draw)
    return da


def _make_sound_level_meter_widget(
    get_vol_muted: Callable[[], tuple[int, bool]],
) -> Gtk.DrawingArea:
    """Classic Windows 7 vertical segmented green VU/volume level meter bar (10 bars)."""
    da = Gtk.DrawingArea()
    da.set_content_width(14)
    da.set_content_height(46)
    da.set_valign(Gtk.Align.CENTER)

    def _draw(_a: Gtk.DrawingArea, cr: cairo.Context, w: int, h: int) -> None:
        vol, muted = get_vol_muted()
        vol = max(0, min(100, int(vol)))
        bars = 10
        lit = 0 if muted else int(round(vol / 10.0))
        bar_h = 2.6
        gap = 1.6
        total_h = bars * bar_h + (bars - 1) * gap
        y0 = max(1.0, (h - total_h) / 2.0)
        bx = 2.0
        bw = max(6.0, w - 4.0)

        for idx in range(bars):
            # idx=0 is top bar (100%), idx=bars-1 is bottom bar (10%)
            rank_from_bottom = bars - idx
            by = y0 + idx * (bar_h + gap)
            if rank_from_bottom <= lit:
                g = cairo.LinearGradient(bx, by, bx + bw, by)
                g.add_color_stop_rgb(0.0, 0.24, 0.78, 0.26)
                g.add_color_stop_rgb(0.5, 0.18, 0.68, 0.20)
                g.add_color_stop_rgb(1.0, 0.12, 0.54, 0.15)
                cr.set_source(g)
            else:
                cr.set_source_rgb(0.80, 0.84, 0.88)
            cr.rectangle(bx, by, bw, bar_h)
            cr.fill()

    da.set_draw_func(_draw)
    return da


def _make_sound_tree_glyph(
    kind: str,
    *,
    get_expanded: Callable[[], bool] | None = None,
    get_has_sound: Callable[[], bool] | None = None,
    is_last: bool = False,
) -> Gtk.DrawingArea:
    """Win32 dotted TreeView connector + [-] box (root) or speaker icon (event child)."""
    da = Gtk.DrawingArea()
    da.set_content_width(24 if kind == "root" else 42)
    da.set_content_height(20)
    da.set_valign(Gtk.Align.CENTER)

    def _draw(_a: Gtk.DrawingArea, cr: cairo.Context, w: int, h: int) -> None:
        cy = h / 2.0
        cr.set_line_width(1.0)
        if kind == "root":
            expanded = bool(get_expanded()) if get_expanded is not None else True
            # Dotted line below [-] box when expanded
            if expanded:
                cr.save()
                cr.set_dash([1.0, 1.0])
                cr.set_source_rgb(0.56, 0.60, 0.66)
                cr.move_to(7.5, cy + 4.5)
                cr.line_to(7.5, h)
                cr.stroke()
                cr.restore()
            # Classic 9x9 Win32 [-] / [+] box
            bx, by = 3.5, cy - 4.5
            cr.rectangle(bx, by, 8.0, 8.0)
            cr.set_source_rgb(1.0, 1.0, 1.0)
            cr.fill_preserve()
            cr.set_source_rgb(0.50, 0.56, 0.64)
            cr.stroke()
            cr.set_source_rgb(0.18, 0.24, 0.32)
            cr.move_to(bx + 2.0, cy - 0.5)
            cr.line_to(bx + 6.0, cy - 0.5)
            if not expanded:
                cr.move_to(bx + 4.0, by + 2.0)
                cr.line_to(bx + 4.0, by + 6.0)
            cr.stroke()
            # Dotted horizontal stem to folder icon
            cr.save()
            cr.set_dash([1.0, 1.0])
            cr.set_source_rgb(0.56, 0.60, 0.66)
            cr.move_to(12.5, cy - 0.5)
            cr.line_to(16.0, cy - 0.5)
            cr.stroke()
            cr.restore()
            # Tiny Win7 yellow folder / Windows node icon
            cr.rectangle(16.0, cy - 4.5, 6.5, 8.5)
            cr.set_source_rgb(0.95, 0.80, 0.34)
            cr.fill_preserve()
            cr.set_source_rgb(0.66, 0.50, 0.14)
            cr.set_line_width(0.8)
            cr.stroke()
        else:
            has_snd = bool(get_has_sound()) if get_has_sound is not None else False
            # Dotted vertical trunk + horizontal branch
            cr.save()
            cr.set_dash([1.0, 1.0])
            cr.set_source_rgb(0.56, 0.60, 0.66)
            cr.move_to(7.5, 0.0)
            cr.line_to(7.5, cy if is_last else h)
            cr.move_to(8.5, cy - 0.5)
            cr.line_to(21.0, cy - 0.5)
            cr.stroke()
            cr.restore()
            if has_snd:
                # Classic miniature Win7 yellow/gold speaker glyph matching mmsys.cpl
                sx, sy = 23.0, cy - 5.5
                cr.move_to(sx, sy + 3.5)
                cr.line_to(sx + 3.0, sy + 3.5)
                cr.line_to(sx + 7.2, sy + 0.5)
                cr.line_to(sx + 7.2, sy + 10.5)
                cr.line_to(sx + 3.0, sy + 7.5)
                cr.line_to(sx, sy + 7.5)
                cr.close_path()
                sg = cairo.LinearGradient(sx, sy, sx, sy + 11.0)
                sg.add_color_stop_rgb(0.0, 0.98, 0.88, 0.42)
                sg.add_color_stop_rgb(1.0, 0.84, 0.64, 0.14)
                cr.set_source(sg)
                cr.fill_preserve()
                cr.set_source_rgb(0.52, 0.38, 0.08)
                cr.set_line_width(0.85)
                cr.stroke()
                # Subtle blue sound wave arcs
                cr.set_source_rgb(0.18, 0.50, 0.82)
                cr.set_line_width(1.0)
                cr.arc(sx + 7.5, cy, 3.0, -0.7, 0.7)
                cr.stroke()
                cr.arc(sx + 7.5, cy, 5.4, -0.65, 0.65)
                cr.stroke()

    da.set_draw_func(_draw)
    return da


def _make_play_triangle_icon() -> Gtk.DrawingArea:
    """Iconic Win7 green play triangle inside the Sounds tab Test(T) button."""
    da = Gtk.DrawingArea()
    da.set_content_width(11)
    da.set_content_height(12)
    da.set_valign(Gtk.Align.CENTER)

    def _draw(_a: Gtk.DrawingArea, cr: cairo.Context, w: int, h: int) -> None:
        cr.move_to(2.0, 1.5)
        cr.line_to(w - 1.5, h / 2.0)
        cr.line_to(2.0, h - 1.5)
        cr.close_path()
        g = cairo.LinearGradient(0, 1, 0, h - 1)
        g.add_color_stop_rgb(0.0, 0.34, 0.80, 0.36)
        g.add_color_stop_rgb(1.0, 0.12, 0.56, 0.16)
        cr.set_source(g)
        cr.fill_preserve()
        cr.set_line_width(0.8)
        cr.set_source_rgb(0.08, 0.42, 0.12)
        cr.stroke()

    da.set_draw_func(_draw)
    return da


def _make_sound_comm_icon() -> Gtk.DrawingArea:
    """Classic Windows 7 Communications tab telephone handset & wave illustration (44x44)."""
    da = Gtk.DrawingArea()
    da.set_content_width(44)
    da.set_content_height(44)
    da.set_valign(Gtk.Align.START)

    def _draw(_a: Gtk.DrawingArea, cr: cairo.Context, w: int, h: int) -> None:
        # Soft circular Aero backdrop halo
        bg = cairo.RadialGradient(w * 0.45, h * 0.40, 2, w * 0.5, h * 0.5, 20)
        bg.add_color_stop_rgba(0.0, 0.84, 0.94, 1.0, 0.90)
        bg.add_color_stop_rgba(1.0, 0.84, 0.94, 1.0, 0.0)
        cr.set_source(bg)
        cr.arc(w / 2.0, h / 2.0, 20, 0, math.tau)
        cr.fill()

        # Glossy blue/silver telephone handset diagonal silhouette
        cr.save()
        cr.translate(w * 0.44, h * 0.54)
        cr.rotate(-math.pi / 4.0)
        cr.move_to(-14, -4)
        cr.curve_to(-14, -10, -8, -10, -6, -6)
        cr.line_to(-6, -3)
        cr.line_to(6, -3)
        cr.line_to(6, -6)
        cr.curve_to(8, -10, 14, -10, 14, -4)
        cr.curve_to(14, 2, 9, 4, 5, 4)
        cr.line_to(-5, 4)
        cr.curve_to(-9, 4, -14, 2, -14, -4)
        cr.close_path()
        hg = cairo.LinearGradient(0, -10, 0, 5)
        hg.add_color_stop_rgb(0.0, 0.40, 0.72, 0.96)
        hg.add_color_stop_rgb(0.55, 0.16, 0.48, 0.80)
        hg.add_color_stop_rgb(1.0, 0.10, 0.34, 0.62)
        cr.set_source(hg)
        cr.fill_preserve()
        cr.set_line_width(1.1)
        cr.set_source_rgb(0.08, 0.24, 0.46)
        cr.stroke()
        cr.restore()

        # Crisp emerald/cyan call wave arcs at upper-right
        cr.set_line_width(1.6)
        cr.set_line_cap(cairo.LINE_CAP_ROUND)
        for rad, alpha in ((6.0, 0.90), (10.5, 0.62), (15.0, 0.36)):
            cr.set_source_rgba(0.14, 0.64, 0.34, alpha)
            cr.arc(w * 0.56, h * 0.42, rad, -1.15, 0.15)
            cr.stroke()

    da.set_draw_func(_draw)
    return da


def _make_win7_hw_cairo_icon(kind: str, size: int = 36) -> Gtk.DrawingArea:
    """
    Full-color procedural Windows 7 Aero Control Panel icon renderer (zero symbolic fallback).
    Guaranteed crisp glossy Aero appearance in both Pure-OSS and BYOA modes for:
      - 'sound_schemes'  : Silver metallic Win7 speaker + floating glossy cobalt-blue musical notes
      - 'sound_devices'  : Angled Win7 glossy desktop speaker cabinet with silver woofer ring & green LED
      - 'sound_volume'   : Glossy metallic Win7 speaker cone + vivid azure soundwave arcs
      - 'sound_mic'      : Chrome studio microphone on dark metallic desktop stand
      - 'default_access' : Miniature Win7 Aero window frame + emerald-green checkmark badge (win7_ref_b3_defaults)
    """
    da = Gtk.DrawingArea()
    da.set_content_width(size)
    da.set_content_height(size)
    da.set_halign(Gtk.Align.CENTER)
    da.set_valign(Gtk.Align.CENTER)

    def _draw(_a: Gtk.DrawingArea, cr: cairo.Context, w: int, h: int) -> None:
        s = min(w, h) / 36.0
        cr.save()
        cr.translate((w - 36.0 * s) / 2.0, (h - 36.0 * s) / 2.0)
        cr.scale(s, s)

        if kind in ("sound_schemes", "sound_volume"):
            # Subtle soft floor shadow
            cr.save()
            cr.translate(16.0, 31.5)
            cr.scale(1.0, 0.25)
            sh = cairo.RadialGradient(0, 0, 2, 0, 0, 12)
            sh.add_color_stop_rgba(0.0, 0.08, 0.14, 0.24, 0.26)
            sh.add_color_stop_rgba(1.0, 0.08, 0.14, 0.24, 0.0)
            cr.set_source(sh)
            cr.arc(0, 0, 12, 0, math.tau)
            cr.fill()
            cr.restore()

            # Classic Win7 silver-grey metallic speaker cabinet & cone
            cr.move_to(3.0, 14.0)
            cr.line_to(9.5, 14.0)
            cr.line_to(18.5, 7.0)
            cr.line_to(18.5, 29.0)
            cr.line_to(9.5, 22.5)
            cr.line_to(3.0, 22.5)
            cr.close_path()
            body_g = cairo.LinearGradient(3.0, 7.0, 18.5, 29.0)
            body_g.add_color_stop_rgb(0.0, 0.96, 0.98, 1.0)
            body_g.add_color_stop_rgb(0.38, 0.78, 0.84, 0.90)
            body_g.add_color_stop_rgb(0.75, 0.56, 0.64, 0.72)
            body_g.add_color_stop_rgb(1.0, 0.42, 0.50, 0.58)
            cr.set_source(body_g)
            cr.fill_preserve()
            cr.set_line_width(1.1)
            cr.set_source_rgb(0.28, 0.36, 0.46)
            cr.stroke()

            # Front oval speaker bezel + dark slate driver dome
            cr.save()
            cr.translate(18.8, 18.0)
            cr.scale(0.36, 1.0)
            rim_g = cairo.LinearGradient(0, -10.5, 0, 10.5)
            rim_g.add_color_stop_rgb(0.0, 0.88, 0.93, 0.98)
            rim_g.add_color_stop_rgb(0.5, 0.44, 0.54, 0.66)
            rim_g.add_color_stop_rgb(1.0, 0.72, 0.80, 0.88)
            cr.arc(0, 0, 10.2, 0, math.tau)
            cr.set_source(rim_g)
            cr.fill_preserve()
            cr.set_line_width(1.6)
            cr.set_source_rgb(0.26, 0.34, 0.44)
            cr.stroke()
            cr.arc(0, 0, 5.2, 0, math.tau)
            cr.set_source_rgb(0.24, 0.34, 0.46)
            cr.fill()
            cr.restore()

            if kind == "sound_schemes":
                # Vivid Win7 cobalt-azure paired eighth musical notes floating right
                note_g = cairo.LinearGradient(22.0, 4.0, 33.0, 26.0)
                note_g.add_color_stop_rgb(0.0, 0.34, 0.76, 1.0)
                note_g.add_color_stop_rgb(0.55, 0.12, 0.50, 0.92)
                note_g.add_color_stop_rgb(1.0, 0.06, 0.32, 0.72)
                cr.set_source(note_g)
                # Beam + stems
                cr.move_to(24.5, 10.5)
                cr.line_to(33.2, 7.6)
                cr.line_to(33.2, 11.0)
                cr.line_to(24.5, 13.8)
                cr.close_path()
                cr.fill()
                cr.set_line_width(2.0)
                cr.move_to(25.3, 12.2)
                cr.line_to(25.3, 24.5)
                cr.move_to(32.3, 9.6)
                cr.line_to(32.3, 21.8)
                cr.stroke()
                # Glossy note heads
                for nx, ny in ((23.4, 24.8), (30.4, 22.1)):
                    cr.save()
                    cr.translate(nx, ny)
                    cr.rotate(-0.32)
                    cr.scale(1.25, 0.85)
                    cr.arc(0, 0, 2.7, 0, math.tau)
                    cr.set_source(note_g)
                    cr.fill_preserve()
                    cr.set_line_width(0.75)
                    cr.set_source_rgb(0.05, 0.24, 0.54)
                    cr.stroke()
                    cr.restore()
            else:
                # 3 glossy azure-cyan concentric soundwave arcs
                cr.set_line_cap(cairo.LINE_CAP_ROUND)
                for rad, lw, col in (
                    (5.2, 2.0, (0.14, 0.62, 0.96, 0.96)),
                    (8.8, 2.0, (0.18, 0.56, 0.92, 0.82)),
                    (12.4, 1.8, (0.26, 0.66, 0.96, 0.56)),
                ):
                    cr.set_source_rgba(*col)
                    cr.set_line_width(lw)
                    cr.arc(19.5, 18.0, rad, -0.78, 0.78)
                    cr.stroke()

        elif kind == "sound_devices":
            # Classic Win7 angled desktop stereo speaker enclosure (matches win7_ref_b3_sound_playback)
            cr.save()
            cr.translate(18.0, 32.5)
            cr.scale(1.0, 0.24)
            sh = cairo.RadialGradient(0, 0, 2, 0, 0, 12)
            sh.add_color_stop_rgba(0.0, 0.08, 0.14, 0.22, 0.30)
            sh.add_color_stop_rgba(1.0, 0.08, 0.14, 0.22, 0.0)
            cr.set_source(sh)
            cr.arc(0, 0, 12, 0, math.tau)
            cr.fill()
            cr.restore()

            # Stand foot
            cr.rectangle(11.0, 28.5, 14.0, 3.2)
            cr.set_source_rgb(0.42, 0.48, 0.56)
            cr.fill()

            # Speaker cabinet body with rounded top
            bx, by, bw, bh, r = 8.0, 4.0, 20.0, 25.5, 3.5
            cr.new_sub_path()
            cr.arc(bx + bw - r, by + r, r, -math.pi / 2, 0)
            cr.arc(bx + bw - r, by + bh - r, r, 0, math.pi / 2)
            cr.arc(bx + r, by + bh - r, r, math.pi / 2, math.pi)
            cr.arc(bx + r, by + r, r, math.pi, 3 * math.pi / 2)
            cr.close_path()
            cab = cairo.LinearGradient(bx, by, bx + bw, by + bh)
            cab.add_color_stop_rgb(0.0, 0.86, 0.90, 0.94)
            cab.add_color_stop_rgb(0.32, 0.56, 0.62, 0.69)
            cab.add_color_stop_rgb(0.85, 0.32, 0.38, 0.45)
            cab.add_color_stop_rgb(1.0, 0.24, 0.28, 0.35)
            cr.set_source(cab)
            cr.fill_preserve()
            cr.set_line_width(1.1)
            cr.set_source_rgb(0.20, 0.25, 0.32)
            cr.stroke()

            # Tweeter cone (top)
            cr.arc(18.0, 10.5, 3.3, 0, math.tau)
            cr.set_source_rgb(0.20, 0.26, 0.34)
            cr.fill_preserve()
            cr.set_line_width(0.9)
            cr.set_source_rgb(0.84, 0.89, 0.94)
            cr.stroke()

            # Main silver-rimmed woofer cone (bottom)
            wg = cairo.RadialGradient(16.5, 18.8, 1.0, 18.0, 20.2, 6.8)
            wg.add_color_stop_rgb(0.0, 0.60, 0.72, 0.86)
            wg.add_color_stop_rgb(0.55, 0.24, 0.32, 0.42)
            wg.add_color_stop_rgb(1.0, 0.14, 0.18, 0.26)
            cr.arc(18.0, 20.2, 6.4, 0, math.tau)
            cr.set_source(wg)
            cr.fill_preserve()
            cr.set_line_width(1.4)
            cr.set_source_rgb(0.82, 0.88, 0.94)
            cr.stroke()
            # Dust cap
            cr.arc(18.0, 20.2, 2.2, 0, math.tau)
            cr.set_source_rgb(0.76, 0.84, 0.92)
            cr.fill()
            # Emerald power LED
            cr.arc(24.2, 26.8, 1.3, 0, math.tau)
            cr.set_source_rgb(0.20, 0.86, 0.36)
            cr.fill()

        elif kind == "sound_mic":
            # Glossy Win7 silver-chrome desktop studio microphone
            cr.set_line_cap(cairo.LINE_CAP_ROUND)
            # Base plate
            cr.save()
            cr.translate(18.0, 30.2)
            cr.scale(1.0, 0.38)
            cr.arc(0, 0, 9.5, 0, math.tau)
            bg = cairo.LinearGradient(-9, 0, 9, 0)
            bg.add_color_stop_rgb(0.0, 0.38, 0.45, 0.54)
            bg.add_color_stop_rgb(0.5, 0.68, 0.75, 0.82)
            bg.add_color_stop_rgb(1.0, 0.30, 0.36, 0.44)
            cr.set_source(bg)
            cr.fill_preserve()
            cr.set_line_width(1.5)
            cr.set_source_rgb(0.20, 0.26, 0.34)
            cr.stroke()
            cr.restore()
            # Stem & cradle
            cr.set_source_rgb(0.36, 0.44, 0.54)
            cr.set_line_width(2.2)
            cr.move_to(18.0, 23.0)
            cr.line_to(18.0, 29.0)
            cr.stroke()
            cr.arc(18.0, 15.5, 7.6, 0.22, math.pi - 0.22)
            cr.set_line_width(1.8)
            cr.stroke()
            # Capsule body
            cr.save()
            cr.translate(18.0, 13.0)
            cr.scale(0.66, 1.0)
            mg = cairo.LinearGradient(-7, -8, 7, 8)
            mg.add_color_stop_rgb(0.0, 0.96, 0.98, 1.0)
            mg.add_color_stop_rgb(0.45, 0.68, 0.76, 0.86)
            mg.add_color_stop_rgb(1.0, 0.36, 0.44, 0.56)
            cr.arc(0, 0, 7.8, 0, math.tau)
            cr.set_source(mg)
            cr.fill_preserve()
            cr.set_line_width(1.2)
            cr.set_source_rgb(0.24, 0.32, 0.42)
            cr.stroke()
            cr.restore()
            # Grille horizontal lines
            cr.set_source_rgba(0.20, 0.28, 0.38, 0.45)
            cr.set_line_width(0.85)
            for gy in (9.0, 11.5, 14.0):
                cr.move_to(14.0, gy)
                cr.line_to(22.0, gy)
            cr.stroke()

        elif kind == "default_access":
            # 1:1 Win7 Default Programs #4 icon: Glossy Aero mini window + emerald checkmark badge
            wx, wy, ww, wh = 2.5, 4.0, 26.5, 22.0
            # Soft drop shadow
            cr.rectangle(wx + 1.5, wy + 2.0, ww, wh)
            cr.set_source_rgba(0.08, 0.16, 0.28, 0.18)
            cr.fill()
            # Outer Aero window frame
            wg = cairo.LinearGradient(wx, wy, wx, wy + wh)
            wg.add_color_stop_rgb(0.0, 0.68, 0.85, 0.98)
            wg.add_color_stop_rgb(0.32, 0.44, 0.70, 0.93)
            wg.add_color_stop_rgb(1.0, 0.34, 0.58, 0.84)
            cr.rectangle(wx, wy, ww, wh)
            cr.set_source(wg)
            cr.fill_preserve()
            cr.set_line_width(1.0)
            cr.set_source_rgb(0.20, 0.42, 0.66)
            cr.stroke()
            # Crisp red miniature close capsule on top-right
            cr.rectangle(wx + ww - 6.5, wy + 1.2, 5.0, 3.6)
            cr.set_source_rgb(0.84, 0.30, 0.24)
            cr.fill()
            # White interior client area
            cr.rectangle(wx + 2.2, wy + 6.2, ww - 4.4, wh - 8.4)
            cr.set_source_rgb(1.0, 1.0, 1.0)
            cr.fill_preserve()
            cr.set_line_width(0.6)
            cr.set_source_rgb(0.62, 0.72, 0.84)
            cr.stroke()
            # Mini sidebar + blue list lines inside window
            cr.rectangle(wx + 2.5, wy + 6.5, 6.2, wh - 9.0)
            cr.set_source_rgb(0.91, 0.95, 0.99)
            cr.fill()
            cr.set_source_rgb(0.26, 0.56, 0.86)
            cr.set_line_width(1.4)
            for ly in (13.8, 17.6, 21.4):
                cr.move_to(wx + 10.6, ly)
                cr.line_to(wx + ww - 4.5, ly)
            cr.stroke()
            # Bottom-right glossy emerald Win7 checkmark badge
            cx, cy, r = 26.8, 25.4, 6.8
            cr.arc(cx, cy, r + 1.0, 0, math.tau)
            cr.set_source_rgba(1.0, 1.0, 1.0, 0.96)
            cr.fill()
            cg = cairo.LinearGradient(cx, cy - r, cx, cy + r)
            cg.add_color_stop_rgb(0.0, 0.40, 0.88, 0.42)
            cg.add_color_stop_rgb(0.48, 0.16, 0.70, 0.22)
            cg.add_color_stop_rgb(1.0, 0.08, 0.52, 0.14)
            cr.arc(cx, cy, r, 0, math.tau)
            cr.set_source(cg)
            cr.fill_preserve()
            cr.set_line_width(0.9)
            cr.set_source_rgb(0.08, 0.40, 0.12)
            cr.stroke()
            cr.arc(cx, cy - r * 0.26, r * 0.58, math.pi, math.tau)
            cr.set_source_rgba(1.0, 1.0, 1.0, 0.36)
            cr.fill()
            cr.set_source_rgb(1.0, 1.0, 1.0)
            cr.set_line_width(2.1)
            cr.set_line_cap(cairo.LINE_CAP_ROUND)
            cr.set_line_join(cairo.LINE_JOIN_ROUND)
            cr.move_to(cx - 3.3, cy + 0.1)
            cr.line_to(cx - 0.8, cy + 2.8)
            cr.line_to(cx + 3.6, cy - 2.6)
            cr.stroke()

        cr.restore()

    da.set_draw_func(_draw)
    return da


def _make_display_scale_preview_widget(get_scale: Callable[[], float]) -> Gtk.DrawingArea:
    """1:1 Windows 7 Display page miniature light-blue Aero desktop preview (win7_ref_b3_display)."""
    da = Gtk.DrawingArea()
    da.set_content_width(164)
    da.set_content_height(114)
    da.set_halign(Gtk.Align.CENTER)
    da.set_valign(Gtk.Align.START)

    def _draw(_a: Gtk.DrawingArea, cr: cairo.Context, w: int, h: int) -> None:
        sc = max(0.75, min(2.0, float(get_scale())))
        # Proportional visual growth factor matching Win7 100% / 125% / 150% preview scaling
        k = 0.78 + 0.28 * sc

        # Outer crisp silver Win7 preview border + 2px white matte
        cr.rectangle(0.5, 0.5, w - 1, h - 1)
        cr.set_source_rgb(0.98, 0.99, 1.0)
        cr.fill_preserve()
        cr.set_line_width(1.0)
        cr.set_source_rgb(0.64, 0.70, 0.78)
        cr.stroke()

        # Inner airy periwinkle-sky Win7 Aero miniature desktop canvas (matches win7_ref_b3_display)
        dx, dy, dw, dh = 3.0, 3.0, w - 6.0, h - 6.0
        desk = cairo.LinearGradient(dx, dy, dx + dw, dy + dh)
        desk.add_color_stop_rgb(0.0, 0.44, 0.56, 0.76)
        desk.add_color_stop_rgb(0.50, 0.38, 0.50, 0.72)
        desk.add_color_stop_rgb(1.0, 0.50, 0.63, 0.82)
        cr.save()
        cr.rectangle(dx, dy, dw, dh)
        cr.clip()
        cr.set_source(desk)
        cr.rectangle(dx, dy, dw, dh)
        cr.fill()

        # Soft bright Aero sky-cyan horizon glow
        glow = cairo.RadialGradient(
            dx + dw * 0.74, dy + dh * 0.72, 4.0,
            dx + dw * 0.74, dy + dh * 0.72, dw * 0.65,
        )
        glow.add_color_stop_rgba(0.0, 0.74, 0.88, 1.0, 0.34)
        glow.add_color_stop_rgba(1.0, 0.74, 0.88, 1.0, 0.0)
        cr.set_source(glow)
        cr.rectangle(dx, dy, dw, dh)
        cr.fill()

        tb_bot = max(9.0, min(16.0, 10.0 * k))

        # Miniature left desktop icons scaling visibly with k
        ico_s = max(5.5, 6.2 * k)
        for row_i in range(2):
            iy = dy + 6.0 + row_i * (ico_s + 7.0)
            if iy + ico_s < dy + dh - tb_bot - 6.0:
                cr.rectangle(dx + 6.0, iy, ico_s, ico_s)
                cr.set_source_rgba(0.95, 0.98, 1.0, 0.92)
                cr.fill()
                cr.rectangle(dx + 6.0, iy + ico_s + 1.8, ico_s * 1.35, 1.6)
                cr.set_source_rgba(1.0, 1.0, 1.0, 0.76)
                cr.fill()

        # Classic Win7 miniature Start Menu rising above taskbar (left-center)
        sm_w = min(dw * 0.44, 52.0 * k)
        sm_h = min(dh - tb_bot - 8.0, 62.0 * k)
        sm_x = dx + 22.0
        sm_y = dy + dh - tb_bot - sm_h
        # Outer Start Menu glass border
        cr.rectangle(sm_x, sm_y, sm_w, sm_h)
        cr.set_source_rgba(0.28, 0.40, 0.58, 0.86)
        cr.fill_preserve()
        cr.set_line_width(0.9)
        cr.set_source_rgb(0.84, 0.91, 0.98)
        cr.stroke()
        # Left white programs column inside Start Menu
        lp_w = sm_w * 0.60
        cr.rectangle(sm_x + 2.0, sm_y + 3.0, lp_w - 2.0, sm_h - 6.0)
        cr.set_source_rgb(1.0, 1.0, 1.0)
        cr.fill()
        # Mini item bars inside Start Menu white pane
        bar_step = max(4.2, 5.2 * k)
        by_cur = sm_y + 6.0
        while by_cur < sm_y + sm_h - 6.0:
            cr.rectangle(sm_x + 4.0, by_cur, lp_w - 8.0, max(2.0, 2.2 * k))
            cr.set_source_rgb(0.68, 0.74, 0.82)
            cr.fill()
            by_cur += bar_step

        # Foreground Win7 Aero Glass window overlapping Start Menu (right)
        fw = min(dw * 0.56, 66.0 * k)
        fh = min(dh - tb_bot - 14.0, 50.0 * k)
        fx = dx + dw - fw - 7.0
        fy = dy + max(10.0, (dh - tb_bot - fh) * 0.46)
        # Soft drop shadow
        cr.rectangle(fx + 1.8, fy + 2.0, fw, fh)
        cr.set_source_rgba(0.08, 0.14, 0.26, 0.26)
        cr.fill()
        # Light translucent glass window frame
        fg = cairo.LinearGradient(fx, fy, fx, fy + fh)
        fg.add_color_stop_rgb(0.0, 0.88, 0.94, 0.99)
        fg.add_color_stop_rgb(0.35, 0.74, 0.85, 0.96)
        fg.add_color_stop_rgb(1.0, 0.68, 0.80, 0.93)
        cr.rectangle(fx, fy, fw, fh)
        cr.set_source(fg)
        cr.fill_preserve()
        cr.set_line_width(0.9)
        cr.set_source_rgb(0.24, 0.38, 0.56)
        cr.stroke()

        f_tb = max(7.0, 7.6 * k)
        # Tiny red close button on miniature Aero titlebar
        cr.rectangle(fx + fw - 11.0, fy + 1.4, 8.5, max(4.0, f_tb - 3.0))
        cr.set_source_rgb(0.84, 0.32, 0.26)
        cr.fill()
        # Crisp white interior pane
        cr.rectangle(fx + 2.5, fy + f_tb, fw - 5.0, max(10.0, fh - f_tb - 2.5))
        cr.set_source_rgb(1.0, 1.0, 1.0)
        cr.fill()
        # Mini content lines & scaled scale indicator
        cr.set_source_rgb(0.76, 0.84, 0.92)
        cr.rectangle(fx + 2.5, fy + f_tb, fw - 5.0, max(3.5, 4.0 * k))
        cr.fill()
        cr.select_font_face("Sans", cairo.FONT_SLANT_NORMAL, cairo.FONT_WEIGHT_NORMAL)
        cr.set_font_size(min(13.5, max(7.2, 8.2 * sc)))
        cr.set_source_rgb(0.14, 0.24, 0.38)
        cr.move_to(fx + 6.0, fy + f_tb + min(fh - f_tb - 6.0, 14.0 * sc))
        cr.show_text(f"{int(round(sc * 100))}%")

        # Miniature glossy Aero glass taskbar at bottom
        tb_g = cairo.LinearGradient(dx, dy + dh - tb_bot, dx, dy + dh)
        tb_g.add_color_stop_rgba(0.0, 0.34, 0.50, 0.72, 0.88)
        tb_g.add_color_stop_rgba(1.0, 0.16, 0.30, 0.50, 0.94)
        cr.rectangle(dx, dy + dh - tb_bot, dw, tb_bot)
        cr.set_source(tb_g)
        cr.fill()
        cr.set_source_rgba(0.86, 0.94, 1.0, 0.72)
        cr.set_line_width(0.8)
        cr.move_to(dx, dy + dh - tb_bot + 0.5)
        cr.line_to(dx + dw, dy + dh - tb_bot + 0.5)
        cr.stroke()
        # Start Orb
        orb_r = max(3.4, min(5.4, tb_bot * 0.42))
        cr.arc(dx + orb_r + 3.0, dy + dh - tb_bot / 2.0, orb_r, 0, math.tau)
        og = cairo.RadialGradient(
            dx + orb_r + 2.2, dy + dh - tb_bot / 2.0 - 1.2, 0.5,
            dx + orb_r + 3.0, dy + dh - tb_bot / 2.0, orb_r,
        )
        og.add_color_stop_rgb(0.0, 0.54, 0.90, 1.0)
        og.add_color_stop_rgb(0.65, 0.14, 0.56, 0.86)
        og.add_color_stop_rgb(1.0, 0.06, 0.30, 0.56)
        cr.set_source(og)
        cr.fill()
        cr.restore()

    da.set_draw_func(_draw)
    return da


def _make_win7_action_entry(
    icon_name: str,
    title: str,
    desc: str,
    on_click: Callable[[], Any],
    *,
    icon_size: int = 44,
    fallback: str = "preferences-system",
    icon_widget: Gtk.Widget | None = None,
) -> Gtk.Box:
    """Authentic Win7 Control Panel flat action entry: color icon on left + blue link + 1-line desc."""
    row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=11)
    row.add_css_class("hw-win7-action-entry")
    row.set_hexpand(True)

    ico: Gtk.Widget = (
        icon_widget
        if icon_widget is not None
        else make_color_icon(icon_name, icon_size, "cp-cat-icon", fallback=fallback)
    )
    ico.set_valign(Gtk.Align.START)
    ico.set_cursor_from_name("pointer")
    ico_click = Gtk.GestureClick()
    ico_click.connect("pressed", lambda _g, _n, _x, _y: on_click())
    ico.add_controller(ico_click)
    row.append(ico)

    col = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=1)
    col.set_hexpand(True)
    col.set_valign(Gtk.Align.CENTER)

    link_btn = Gtk.Button()
    link_btn.add_css_class("hw-win7-action-link")
    link_btn.set_halign(Gtk.Align.START)
    link_btn.set_cursor_from_name("pointer")
    lbl = Gtk.Label(label=title, xalign=0.0)
    lbl.set_wrap(True)
    link_btn.set_child(lbl)
    link_btn.connect("clicked", lambda _b: on_click())
    col.append(link_btn)

    dlbl = Gtk.Label(label=desc, xalign=0.0)
    dlbl.add_css_class("hw-win7-action-desc")
    dlbl.set_wrap(True)
    col.append(dlbl)

    row.append(col)
    return row


# ---------------------------------------------------------------------------
# Sub-Page 1: Classic 4-Tab "Sound" (mmsys.cpl) Modal Dialog (M10.3) & Sound Page
# ---------------------------------------------------------------------------

def _read_live_sound_state(lang: str | None = None) -> dict[str, Any]:
    """Read unified PipeWire/PulseAudio, sound scheme, startup chime & communications state."""
    audio = collect_audio_state()
    schemes = discover_sound_schemes(lang=lang)
    active_scheme_id, _ = get_active_sound_scheme_summary()
    store = _load_sound_schemes_store()

    if not any(sc["id"] == active_scheme_id for sc in schemes):
        schemes.append(
            {
                "id": active_scheme_id,
                "label": active_scheme_id,
                "kind": "system",
                "builtin": True,
                "installed": False,
                "path": None,
                "count": 0,
                "base_scheme": "Aero7-Sounds",
                "overrides": {},
            }
        )

    overrides_by_scheme: dict[str, dict[str, str]] = {}
    for sc in schemes:
        overrides_by_scheme[sc["id"]] = dict(get_effective_event_overrides(sc["id"], store))

    sinks: list[dict[str, Any]] = []
    for sk in audio.get("sinks", []):
        sinks.append(
            {
                "id": str(sk.get("id", "")),
                "name": str(sk.get("name", "")),
                "default": bool(sk.get("default", False)),
                "volume": int(sk.get("volume", audio.get("output_vol", 65))),
                "muted": bool(sk.get("muted", audio.get("output_muted", False))),
            }
        )
    sources: list[dict[str, Any]] = []
    for sr in audio.get("sources", []):
        sources.append(
            {
                "id": str(sr.get("id", "")),
                "name": str(sr.get("name", "")),
                "default": bool(sr.get("default", False)),
                "volume": int(sr.get("volume", audio.get("input_vol", 65))),
                "muted": bool(sr.get("muted", audio.get("input_muted", False))),
            }
        )

    return {
        "available": bool(audio.get("available", False)),
        "backend": str(audio.get("backend", "")),
        "sinks": sinks,
        "sources": sources,
        "scheme_id": active_scheme_id,
        "overrides_by_scheme": overrides_by_scheme,
        "play_startup_sound": is_startup_sound_enabled(),
        "communications_action": get_sound_communications_action(),
        "schemes_catalog": schemes,
    }


def _resolve_draft_event_sound(
    scheme_id: str,
    event_id: str,
    overrides_by_scheme: dict[str, dict[str, str]],
) -> tuple[Path | None, str]:
    """Resolve event audio file against unsaved draft overrides without writing disk."""
    if not scheme_id or scheme_id == NO_SOUNDS_SCHEME_ID:
        return None, "none"
    ov_map = overrides_by_scheme.get(scheme_id) or {}
    if event_id in ov_map:
        raw = ov_map[event_id]
        if raw == NO_SOUNDS_SCHEME_ID or not raw:
            return None, "none"
        cand = Path(raw)
        if cand.is_file():
            return cand, "custom"

    # Fall back to scheme's natural disk files (ignoring persisted overrides for scheme_id)
    store = _load_sound_schemes_store()
    chain: list[tuple[str, str]] = []
    if scheme_id in store["custom_schemes"] and isinstance(store["custom_schemes"][scheme_id], dict):
        base = str(store["custom_schemes"][scheme_id].get("base_scheme") or "Aero7-Sounds")
        if base and base != scheme_id:
            chain.append((base, "scheme"))
    else:
        chain.append((scheme_id, "scheme"))

    if scheme_id.startswith("Aero7-Sounds-"):
        chain.append(("Aero7-Sounds", "scheme"))
    elif scheme_id != "Aero7-Sounds":
        chain.append(("Aero7-Sounds", "fallback"))
    chain.append(("freedesktop", "fallback"))

    roots = _sound_search_roots()
    seen_t: set[str] = set()
    for tn, kind in chain:
        if not tn or tn in seen_t:
            continue
        seen_t.add(tn)
        for root in roots:
            stereo = root / tn / "stereo"
            if not stereo.is_dir():
                continue
            for ext in SOUND_EXTS:
                cand = stereo / f"{event_id}{ext}"
                if cand.is_file():
                    return cand, kind
    return None, "none"


class Aero7SoundPropertiesDialog(Aero7PropertySheetDialog):
    """
    1:1 Windows 7 Ultimate Classic "Sound" (mmsys.cpl) 4-Tab Property Sheet Dialog (M13):
      - Inherits shared M12 Aero7PropertySheetDialog (418x472px, single Close button, #F0F0F0 sheet,
        4 white-surface tabs, dirty-state OK / Cancel / Apply(A) with lossless Cancel discard)
      Tab 0: Playback       (3D sunken device list, 32px full-color icon + green checkmark badge, level meter)
      Tab 1: Recording      (symmetric microphone/input device list + Set Default/Properties)
      Tab 2: Sounds         (Sound Scheme(H) + Save As(V)... + Delete(D) inline, Program Events(E) tree,
                             Play Windows Startup sound(P), bottom Sounds(S) + green-triangle Test(T) + Browse(B)...)
      Tab 3: Communications (classic 4 radio options persisted to ~/.config/aero7-glass/sound-prefs.json)
    """

    def __init__(
        self,
        parent_win: Any,
        initial_tab: str | int = "sounds",
        on_applied: Callable[[], None] | None = None,
    ) -> None:
        _ensure_hw_local_css()
        self._parent_win = parent_win
        self._on_applied_cb = on_applied
        self._t = _resolve_dialog_translator(parent_win)
        parent_i18n = getattr(parent_win, "i18n", None) if parent_win is not None else None
        self._lang: str | None = getattr(parent_i18n, "lang", None)
        t = self._t

        icon_name = "audio-x-generic"
        try:
            display = Gdk.Display.get_default()
            if display is not None:
                it = Gtk.IconTheme.get_for_display(display)
                if it.has_icon("aero7-cp-sound"):
                    icon_name = "aero7-cp-sound"
        except Exception:
            pass

        super().__init__(
            parent_win if isinstance(parent_win, Gtk.Window) else None,
            title=t("snd.dlg.title"),
            icon_name=icon_name,
            width=418,
            height=472,
            modal=True,
            resizable=False,
            white_client=False,
            close_on_escape=True,
            show_close_button=True,
            ok_label=t("mouse.dlg.ok"),
            cancel_label=t("mouse.dlg.cancel"),
            apply_label=t("mouse.dlg.apply"),
            show_apply=True,
        )
        self.add_css_class("aero7-sound-props-dialog")

        self._syncing = False
        self._tree_expanded = True

        live = _read_live_sound_state(lang=self._lang)
        self._schemes: list[dict[str, Any]] = live.pop("schemes_catalog")
        self._applied: dict[str, Any] = copy.deepcopy(live)
        self._draft: dict[str, Any] = copy.deepcopy(live)

        # Device tab UI refs
        self._sel_dev_id: dict[bool, str] = {
            False: self._pick_initial_dev_id(False),
            True: self._pick_initial_dev_id(True),
        }
        self._dev_widgets: dict[bool, dict[str, dict[str, Any]]] = {False: {}, True: {}}
        self._dev_buttons: dict[bool, dict[str, Gtk.Button | None]] = {False: {}, True: {}}

        # Sounds tab UI refs
        self._selected_event_id: str = SOUND_EVENTS[0][0]
        self._scheme_dd: Gtk.DropDown | None = None
        self._btn_del_scheme: Gtk.Button | None = None
        self._tree_root_da: Gtk.DrawingArea | None = None
        self._event_tree_rows: dict[str, tuple[Gtk.ListBoxRow, Gtk.DrawingArea]] = {}
        self._sound_file_dd: Gtk.DropDown | None = None
        self._sound_file_choices: list[tuple[str, Path | None]] = []
        self._btn_test_sound: Gtk.Button | None = None

        # Bind shared Aero7PropertySheetDialog notebook & footer buttons
        self._notebook = self.notebook
        self._btn_apply = self.btn_apply
        for btn in (self.btn_ok, self.btn_cancel, self.btn_apply):
            btn.add_css_class("sp-btn")

        self.add_tab(t("snd.dlg.tab_playback"), self._build_devices_tab(is_input=False))
        self.add_tab(t("snd.dlg.tab_recording"), self._build_devices_tab(is_input=True))
        self.add_tab(t("snd.dlg.tab_sounds"), self._build_sounds_tab())
        self.add_tab(t("snd.dlg.tab_communications"), self._build_communications_tab())

        self.select_tab(initial_tab)
        self.connect("destroy", self._on_dialog_destroy)

    def _pick_initial_dev_id(self, is_input: bool) -> str:
        devs = self._draft["sources" if is_input else "sinks"]
        for d in devs:
            if d.get("default"):
                return str(d["id"])
        return str(devs[0]["id"]) if devs else ""

    def select_tab(self, tab_key: str | int) -> None:
        raw = (str(tab_key) if tab_key is not None else "sounds").strip().lower()
        if raw in ("0", "1", "2", "3"):
            idx = int(raw)
        else:
            idx = _SOUND_PROPS_TAB_INDEX.get(raw, 2)
        self.notebook.set_current_page(idx)

    def set_on_applied(self, cb: Callable[[], None] | None) -> None:
        if cb is not None:
            self._on_applied_cb = cb

    def _mark_dirty(self) -> None:
        if self._syncing:
            return
        self.set_dirty(True)

    # ------------------------------------------------------------------
    # Tabs 0 & 1: Playback (播放) & Recording (录制)
    # ------------------------------------------------------------------

    def _find_draft_dev(self, is_input: bool, dev_id: str) -> dict[str, Any] | None:
        devs = self._draft["sources" if is_input else "sinks"]
        for d in devs:
            if str(d["id"]) == str(dev_id):
                return d
        return None

    def _refresh_device_tab_ui(self, is_input: bool) -> None:
        t = self._t
        devs = self._draft["sources" if is_input else "sinks"]
        wmap = self._dev_widgets[is_input]
        sel_id = self._sel_dev_id[is_input]
        sel_dev = self._find_draft_dev(is_input, sel_id)

        for d in devs:
            did = str(d["id"])
            entry = wmap.get(did)
            if not entry:
                continue
            status_txt = t("snd.dlg.dev_default") if d.get("default") else t("snd.dlg.dev_ready")
            if d.get("muted"):
                status_txt = f"{status_txt} {t('snd.dlg.dev_muted_tag')}"
            entry["status_lbl"].set_text(status_txt)
            entry["badge_da"].queue_draw()
            entry["meter_da"].queue_draw()

        btns = self._dev_buttons[is_input]
        has_sel = sel_dev is not None and bool(self._draft.get("available"))
        b_cfg = btns.get("configure")
        if b_cfg is not None:
            b_cfg.set_sensitive(has_sel)
        b_def = btns.get("set_default")
        if b_def is not None:
            b_def.set_sensitive(has_sel and not bool(sel_dev and sel_dev.get("default")))
        b_prop = btns.get("properties")
        if b_prop is not None:
            b_prop.set_sensitive(has_sel)

    def _open_device_properties_dialog(self, is_input: bool, dev_id: str) -> None:
        dev = self._find_draft_dev(is_input, dev_id)
        if dev is None:
            return
        t = self._t
        friendly, hw_sub, icon_nm = _split_audio_device_display(
            dev["name"], is_input, self._draft.get("backend", ""), t
        )

        sub_dlg = Aero7DialogWindow(
            self,
            title=t("snd.dlg.dev_props_title", name=friendly),
            icon_name=icon_nm,
            width=408,
            height=336,
            modal=True,
            resizable=False,
            white_client=False,
            close_on_escape=True,
            show_close_button=True,
        )
        sub_dlg.add_css_class("aero7-sound-props-dialog")

        body = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=10)
        body.set_margin_start(12)
        body.set_margin_end(12)
        body.set_margin_top(10)
        body.set_margin_bottom(8)
        body.set_vexpand(True)

        # General GroupBox
        g1_wrap = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=2)
        g1_lbl = Gtk.Label(label=t("snd.dlg.dev_props_general"), xalign=0.0)
        g1_lbl.add_css_class("cp-win7-group-title")
        g1_wrap.append(g1_lbl)
        g1 = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=12)
        g1.add_css_class("cp-win7-groupbox")
        g1.append(_make_win7_hw_cairo_icon("sound_mic" if is_input else "sound_devices", 36))
        info_col = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=3)
        info_col.set_hexpand(True)
        n_lbl = Gtk.Label(label=friendly, xalign=0.0)
        n_lbl.add_css_class("cp-field-val-strong")
        info_col.append(n_lbl)
        h_lbl = Gtk.Label(label=hw_sub, xalign=0.0)
        h_lbl.add_css_class("sp-dev-sub")
        h_lbl.set_wrap(True)
        info_col.append(h_lbl)
        st_str = t("snd.dlg.dev_default") if dev.get("default") else t("snd.dlg.dev_ready")
        eng_str = self._draft.get("backend") or "PipeWire"
        meta_lbl = Gtk.Label(
            label=f"{t('snd.dlg.dev_props_status')} {st_str}   •   {t('snd.dlg.dev_props_engine')} {eng_str}",
            xalign=0.0,
        )
        meta_lbl.add_css_class("hw-win7-meta-text")
        info_col.append(meta_lbl)
        g1.append(info_col)
        g1_wrap.append(g1)
        body.append(g1_wrap)

        # Levels GroupBox
        g2_wrap = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=2)
        g2_lbl = Gtk.Label(label=t("snd.dlg.dev_props_levels"), xalign=0.0)
        g2_lbl.add_css_class("cp-win7-group-title")
        g2_wrap.append(g2_lbl)
        g2 = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8)
        g2.add_css_class("cp-win7-groupbox")

        local_vol = [max(0, min(100, int(dev.get("volume", 65))))]
        local_muted = [bool(dev.get("muted", False))]

        vol_row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
        vl = Gtk.Label(label=t("snd.volume_label"), xalign=0.0)
        vl.add_css_class("sp-field-lbl")
        vol_row.append(vl)

        sc = Gtk.Scale.new_with_range(Gtk.Orientation.HORIZONTAL, 0.0, 100.0, 1.0)
        sc.add_css_class("aero7-win7-scale")
        sc.set_draw_value(False)
        sc.set_digits(0)
        sc.set_hexpand(True)
        for mk in (0, 25, 50, 75, 100):
            sc.add_mark(float(mk), Gtk.PositionType.BOTTOM, None)
        sc.set_value(float(local_vol[0]))
        vol_row.append(sc)

        pct_lbl = Gtk.Label(label=f"{local_vol[0]}%", xalign=1.0)
        pct_lbl.set_width_chars(4)
        vol_row.append(pct_lbl)

        mute_btn = Gtk.ToggleButton()
        mute_btn.add_css_class("aero7-win7-btn")
        mute_btn.add_css_class("cp-mute-btn")
        mute_btn.set_active(local_muted[0])

        def _sync_mute_visual(is_m: bool) -> None:
            ic = (
                "microphone-sensitivity-muted-symbolic"
                if (is_input and is_m)
                else (
                    "audio-input-microphone-symbolic"
                    if is_input
                    else ("audio-volume-muted-symbolic" if is_m else "audio-volume-high-symbolic")
                )
            )
            bx = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=4)
            bx.append(Gtk.Image.new_from_icon_name(ic))
            bx.append(Gtk.Label(label=t("snd.muted") if is_m else t("snd.unmuted")))
            mute_btn.set_child(bx)
            if is_m:
                mute_btn.add_css_class("is-muted")
            else:
                mute_btn.remove_css_class("is-muted")

        _sync_mute_visual(local_muted[0])
        vol_row.append(mute_btn)
        g2.append(vol_row)

        def _on_sc(scale: Gtk.Scale) -> None:
            v = int(round(scale.get_value()))
            local_vol[0] = v
            pct_lbl.set_text(f"{v}%")

        sc.connect("value-changed", _on_sc)

        def _on_mt(btn: Gtk.ToggleButton) -> None:
            local_muted[0] = btn.get_active()
            _sync_mute_visual(local_muted[0])

        mute_btn.connect("toggled", _on_mt)

        if not is_input:
            test_row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
            test_row.set_halign(Gtk.Align.END)
            t_btn = Gtk.Button(label=t("snd.dlg.dev_props_test"))
            t_btn.add_css_class("aero7-win7-btn")
            t_btn.add_css_class("sp-btn")
            t_btn.connect(
                "clicked",
                lambda _b: play_sound_event_async(
                    "Aero7-Sounds"
                    if self._draft["scheme_id"] == NO_SOUNDS_SCHEME_ID
                    else self._draft["scheme_id"],
                    "audio-volume-change",
                ),
            )
            test_row.append(t_btn)
            g2.append(test_row)

        g2_wrap.append(g2)
        body.append(g2_wrap)
        sub_dlg.client_box.append(body)

        def _commit_sub() -> None:
            if dev.get("volume") != local_vol[0] or dev.get("muted") != local_muted[0]:
                dev["volume"] = local_vol[0]
                dev["muted"] = local_muted[0]
                self._refresh_device_tab_ui(is_input)
                self._mark_dirty()
            sub_dlg.close()

        fbtns = sub_dlg.add_footer_buttons(
            [
                (t("mouse.dlg.ok"), _commit_sub, True),
                (t("mouse.dlg.cancel"), sub_dlg.close, False),
            ],
            footer_class="sp-footer",
            button_class="aero7-win7-btn",
        )
        for fb in fbtns:
            fb.add_css_class("sp-btn")
        sub_dlg.present()

    def _build_devices_tab(self, *, is_input: bool) -> Gtk.Box:
        t = self._t
        page = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=9)
        page.add_css_class("sp-tab-body")

        desc = Gtk.Label(
            label=t("snd.dlg.recording_desc" if is_input else "snd.dlg.playback_desc"),
            xalign=0.0,
        )
        desc.add_css_class("sp-desc")
        desc.set_wrap(True)
        page.append(desc)

        scroll = Gtk.ScrolledWindow()
        scroll.add_css_class("cp-win7-sunken-list")
        scroll.add_css_class("sp-sunken-scroll")
        scroll.set_policy(Gtk.PolicyType.NEVER, Gtk.PolicyType.AUTOMATIC)
        scroll.set_vexpand(True)
        scroll.set_min_content_height(246)
        page.append(scroll)

        listbox = Gtk.ListBox()
        listbox.add_css_class("sp-device-list")
        listbox.set_selection_mode(Gtk.SelectionMode.SINGLE)
        scroll.set_child(listbox)

        devs = self._draft["sources" if is_input else "sinks"]
        backend = self._draft.get("backend", "")
        selected_row_to_focus: Gtk.ListBoxRow | None = None

        if not devs:
            empty_row = Gtk.ListBoxRow()
            empty_row.set_selectable(False)
            elbl = Gtk.Label(
                label=t("snd.no_devices") if self._draft.get("available") else t("snd.backend_unavailable"),
                xalign=0.0,
            )
            elbl.add_css_class("sp-dev-sub")
            elbl.set_wrap(True)
            elbl.set_margin_top(12)
            elbl.set_margin_bottom(12)
            elbl.set_margin_start(8)
            elbl.set_margin_end(8)
            empty_row.set_child(elbl)
            listbox.append(empty_row)
        else:
            for d in devs:
                did = str(d["id"])
                friendly, hw_sub, icon_nm = _split_audio_device_display(d["name"], is_input, backend, t)

                lrow = Gtk.ListBoxRow()
                lrow._dev_id = did  # type: ignore[attr-defined]

                hbox = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=10)
                hbox.set_hexpand(True)

                # 32px full-color Win7 speaker/mic icon + bottom-right green checkmark badge overlay
                ov = Gtk.Overlay()
                ov.set_size_request(38, 38)
                ov.set_valign(Gtk.Align.CENTER)
                base_ico = _make_win7_hw_cairo_icon("sound_mic" if is_input else "sound_devices", 32)
                base_ico.set_halign(Gtk.Align.CENTER)
                base_ico.set_valign(Gtk.Align.CENTER)
                ov.set_child(base_ico)
                badge_da = _make_default_check_badge(
                    lambda dev_ref=d: bool(dev_ref.get("default", False))
                )
                ov.add_overlay(badge_da)
                hbox.append(ov)

                # 3-line classic Win7 device info block
                info = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=1)
                info.set_hexpand(True)
                info.set_valign(Gtk.Align.CENTER)

                l1 = Gtk.Label(label=friendly, xalign=0.0)
                l1.add_css_class("sp-dev-title")
                l1.set_ellipsize(Pango.EllipsizeMode.END)
                info.append(l1)

                l2 = Gtk.Label(label=hw_sub, xalign=0.0)
                l2.add_css_class("sp-dev-sub")
                l2.set_ellipsize(Pango.EllipsizeMode.END)
                info.append(l2)

                l3 = Gtk.Label(label="", xalign=0.0)
                l3.add_css_class("sp-dev-sub")
                info.append(l3)
                hbox.append(info)

                # Vertical segmented green volume level bar
                meter_da = _make_sound_level_meter_widget(
                    lambda dev_ref=d: (int(dev_ref.get("volume", 65)), bool(dev_ref.get("muted", False)))
                )
                hbox.append(meter_da)

                lrow.set_child(hbox)
                listbox.append(lrow)

                self._dev_widgets[is_input][did] = {
                    "row": lrow,
                    "status_lbl": l3,
                    "badge_da": badge_da,
                    "meter_da": meter_da,
                }
                if did == self._sel_dev_id[is_input]:
                    selected_row_to_focus = lrow

            if selected_row_to_focus is not None:
                listbox.select_row(selected_row_to_focus)

        # Bottom action buttons matching Win7 mmsys.cpl
        btn_row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=6)
        btn_cfg: Gtk.Button | None = None
        if not is_input:
            btn_cfg = Gtk.Button(label=t("snd.dlg.btn_configure"))
            btn_cfg.add_css_class("aero7-win7-btn")
            btn_cfg.add_css_class("sp-btn")

            def _on_cfg(_b: Gtk.Button) -> None:
                sel = self._find_draft_dev(False, self._sel_dev_id[False])
                sid = (
                    "Aero7-Sounds"
                    if self._draft["scheme_id"] == NO_SOUNDS_SCHEME_ID
                    else self._draft["scheme_id"]
                )
                play_sound_event_async(sid, "audio-volume-change")
                if sel is not None and self._parent_win is not None:
                    show_notice = getattr(self._parent_win, "_show_notice", None)
                    if callable(show_notice):
                        show_notice(t("snd.dlg.notice_configure_tested", name=sel["name"]))

            btn_cfg.connect("clicked", _on_cfg)
            btn_row.append(btn_cfg)

        spacer = Gtk.Box()
        spacer.set_hexpand(True)
        btn_row.append(spacer)

        btn_set_def = Gtk.Button(label=t("snd.dlg.btn_set_default"))
        btn_set_def.add_css_class("aero7-win7-btn")
        btn_set_def.add_css_class("sp-btn-wide")

        def _on_set_def(_b: Gtk.Button) -> None:
            sid_sel = self._sel_dev_id[is_input]
            if not sid_sel:
                return
            changed = False
            for d in self._draft["sources" if is_input else "sinks"]:
                want = str(d["id"]) == sid_sel
                if bool(d.get("default")) != want:
                    d["default"] = want
                    changed = True
            if changed:
                self._refresh_device_tab_ui(is_input)
                self._mark_dirty()

        btn_set_def.connect("clicked", _on_set_def)
        btn_row.append(btn_set_def)

        btn_props = Gtk.Button(label=t("snd.dlg.btn_properties"))
        btn_props.add_css_class("aero7-win7-btn")
        btn_props.add_css_class("sp-btn")
        btn_props.connect(
            "clicked",
            lambda _b: self._open_device_properties_dialog(is_input, self._sel_dev_id[is_input]),
        )
        btn_row.append(btn_props)
        page.append(btn_row)

        self._dev_buttons[is_input] = {
            "configure": btn_cfg,
            "set_default": btn_set_def,
            "properties": btn_props,
        }

        def _on_row_sel(_lb: Gtk.ListBox, row: Gtk.ListBoxRow | None) -> None:
            if row is not None and hasattr(row, "_dev_id"):
                self._sel_dev_id[is_input] = str(row._dev_id)
                self._refresh_device_tab_ui(is_input)

        def _on_row_act(_lb: Gtk.ListBox, row: Gtk.ListBoxRow) -> None:
            if hasattr(row, "_dev_id"):
                self._sel_dev_id[is_input] = str(row._dev_id)
                self._open_device_properties_dialog(is_input, self._sel_dev_id[is_input])

        listbox.connect("row-selected", _on_row_sel)
        listbox.connect("row-activated", _on_row_act)

        self._refresh_device_tab_ui(is_input)
        return page

    # ------------------------------------------------------------------
    # Tab 2: Sounds (声音 — Default Entry from Personalization)
    # ------------------------------------------------------------------

    def _scheme_meta_by_id(self, sid: str) -> dict[str, Any] | None:
        for sc in self._schemes:
            if sc["id"] == sid:
                return sc
        return None

    def _format_scheme_name(self, sc: dict[str, Any]) -> str:
        t = self._t
        lbl = str(sc["label"])
        ov = self._draft["overrides_by_scheme"].get(sc["id"]) or {}
        if sc["kind"] == "custom":
            return lbl
        if sc["kind"] == "builtin" and sc["id"] != NO_SOUNDS_SCHEME_ID and ov:
            return f"{lbl} ({t('snd.scheme_tag_modified')})"
        return lbl

    def _rebuild_scheme_dropdown(self) -> None:
        if self._scheme_dd is None:
            return
        prev = self._syncing
        self._syncing = True
        try:
            labels = [self._format_scheme_name(sc) for sc in self._schemes]
            self._scheme_dd.set_model(Gtk.StringList.new(labels))
            ids = [sc["id"] for sc in self._schemes]
            sid = self._draft["scheme_id"]
            self._scheme_dd.set_selected(ids.index(sid) if sid in ids else 0)
        finally:
            self._syncing = prev
        if self._btn_del_scheme is not None:
            meta = self._scheme_meta_by_id(self._draft["scheme_id"])
            self._btn_del_scheme.set_sensitive(bool(meta and not meta.get("builtin", True)))

    def _refresh_sound_file_bar(self) -> None:
        t = self._t
        if self._sound_file_dd is None:
            return
        sid = self._draft["scheme_id"]
        ev_id = self._selected_event_id
        resolved_p, _kind = _resolve_draft_event_sound(
            sid, ev_id, self._draft["overrides_by_scheme"]
        )

        # Build choices: [(None), scheme sound files..., optional custom file]
        choices: list[tuple[str, Path | None]] = [(t("snd.sound_none"), None)]
        scheme_files = _list_scheme_sound_files(sid)
        seen_paths: set[str] = set()
        for fp in scheme_files:
            key = str(fp.resolve()) if fp.exists() else str(fp)
            if key not in seen_paths:
                seen_paths.add(key)
                choices.append((fp.name, fp))

        sel_idx = 0
        if resolved_p is not None:
            r_key = str(resolved_p.resolve()) if resolved_p.exists() else str(resolved_p)
            matched = -1
            for i, (_lbl, cp) in enumerate(choices):
                if cp is not None:
                    c_key = str(cp.resolve()) if cp.exists() else str(cp)
                    if c_key == r_key or cp.name.lower() == resolved_p.name.lower():
                        matched = i
                        break
            if matched >= 0:
                sel_idx = matched
            else:
                choices.append((resolved_p.name, resolved_p))
                sel_idx = len(choices) - 1

        self._sound_file_choices = choices
        prev = self._syncing
        self._syncing = True
        try:
            self._sound_file_dd.set_model(Gtk.StringList.new([lbl for lbl, _p in choices]))
            self._sound_file_dd.set_selected(sel_idx)
        finally:
            self._syncing = prev

        if self._btn_test_sound is not None:
            self._btn_test_sound.set_sensitive(resolved_p is not None)

    def _refresh_event_tree_glyphs(self) -> None:
        for _ev_id, (_lrow, da) in self._event_tree_rows.items():
            da.queue_draw()
        self._refresh_sound_file_bar()

    def _audition_draft_event(self, ev_id: str) -> None:
        sid = self._draft["scheme_id"]
        resolved_p, _kind = _resolve_draft_event_sound(
            sid, ev_id, self._draft["overrides_by_scheme"]
        )
        if resolved_p is None:
            return
        play_sound_event_async(sid, ev_id, file_path=resolved_p)

    def _build_sounds_tab(self) -> Gtk.Box:
        t = self._t
        page = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=6)
        page.add_css_class("sp-tab-body")

        intro = Gtk.Label(label=t("snd.dlg.sounds_intro"), xalign=0.0)
        intro.add_css_class("sp-desc")
        intro.set_wrap(True)
        page.append(intro)

        sch_lbl = Gtk.Label(label=t("snd.dlg.scheme_accel"), xalign=0.0)
        sch_lbl.add_css_class("sp-field-lbl")
        sch_lbl.set_margin_top(2)
        page.append(sch_lbl)

        # 1:1 win7_ref_b3_sound_schemes.png: Sound Scheme(H) dropdown + Save As(V)... + Delete(D) on ONE row
        sch_row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=6)
        sch_dd = Gtk.DropDown.new_from_strings([self._format_scheme_name(sc) for sc in self._schemes])
        sch_dd.add_css_class("sp-dropdown")
        sch_dd.set_hexpand(True)
        self._scheme_dd = sch_dd
        sch_row.append(sch_dd)

        btn_save_as = Gtk.Button(label=t("snd.dlg.btn_save_as_accel"))
        btn_save_as.add_css_class("aero7-win7-btn")
        btn_save_as.add_css_class("sp-btn")
        sch_row.append(btn_save_as)

        btn_del = Gtk.Button(label=t("snd.dlg.btn_delete_accel"))
        btn_del.add_css_class("aero7-win7-btn")
        btn_del.add_css_class("sp-btn")
        self._btn_del_scheme = btn_del
        sch_row.append(btn_del)
        page.append(sch_row)

        # Win7 helper instruction paragraph between Scheme row and Program Events(E) tree
        hint = Gtk.Label(label=t("snd.dlg.sounds_change_hint"), xalign=0.0)
        hint.add_css_class("sp-desc")
        hint.set_wrap(True)
        hint.set_margin_top(1)
        page.append(hint)

        # Program Events(E): collapsible Windows treeview inside 3D sunken scroll box
        ev_lbl = Gtk.Label(label=t("snd.dlg.events_accel"), xalign=0.0)
        ev_lbl.add_css_class("sp-field-lbl")
        ev_lbl.set_margin_top(1)
        page.append(ev_lbl)

        tree_scroll = Gtk.ScrolledWindow()
        tree_scroll.add_css_class("cp-win7-sunken-list")
        tree_scroll.add_css_class("sp-sunken-scroll")
        tree_scroll.set_policy(Gtk.PolicyType.NEVER, Gtk.PolicyType.AUTOMATIC)
        tree_scroll.set_vexpand(True)
        tree_scroll.set_min_content_height(114)
        page.append(tree_scroll)

        tree_lb = Gtk.ListBox()
        tree_lb.add_css_class("sp-tree-list")
        tree_lb.set_selection_mode(Gtk.SelectionMode.SINGLE)
        tree_scroll.set_child(tree_lb)

        # Collapsible root branch: [-] Windows
        root_row = Gtk.ListBoxRow()
        root_row._is_tree_root = True  # type: ignore[attr-defined]
        root_box = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=4)
        root_da = _make_sound_tree_glyph("root", get_expanded=lambda: self._tree_expanded)
        self._tree_root_da = root_da
        root_box.append(root_da)
        root_lbl = Gtk.Label(label=t("snd.dlg.tree_root_windows"), xalign=0.0)
        root_lbl.set_hexpand(True)
        root_box.append(root_lbl)
        root_row.set_child(root_box)
        tree_lb.append(root_row)

        def _toggle_tree_branch() -> None:
            self._tree_expanded = not self._tree_expanded
            if self._tree_root_da is not None:
                self._tree_root_da.queue_draw()
            for _eid, (erow, _eda) in self._event_tree_rows.items():
                erow.set_visible(self._tree_expanded)

        root_click = Gtk.GestureClick()
        root_click.connect("pressed", lambda _g, _n, _x, _y: _toggle_tree_branch())
        root_da.add_controller(root_click)

        # 19 Program Event child nodes
        total_events = len(SOUND_EVENTS)
        first_event_row: Gtk.ListBoxRow | None = None
        for idx_ev, (ev_id, ev_key) in enumerate(SOUND_EVENTS):
            lrow = Gtk.ListBoxRow()
            lrow._event_id = ev_id  # type: ignore[attr-defined]
            ebox = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=4)
            glyph = _make_sound_tree_glyph(
                "event",
                get_has_sound=lambda eid=ev_id: (
                    _resolve_draft_event_sound(
                        self._draft["scheme_id"],
                        eid,
                        self._draft["overrides_by_scheme"],
                    )[0]
                    is not None
                ),
                is_last=(idx_ev == total_events - 1),
            )
            ebox.append(glyph)
            elbl = Gtk.Label(label=t(ev_key), xalign=0.0)
            elbl.set_hexpand(True)
            elbl.set_ellipsize(Pango.EllipsizeMode.END)
            ebox.append(elbl)
            lrow.set_child(ebox)
            tree_lb.append(lrow)
            self._event_tree_rows[ev_id] = (lrow, glyph)
            if idx_ev == 0:
                first_event_row = lrow

        if first_event_row is not None:
            tree_lb.select_row(first_event_row)

        # 1:1 win7_ref_b3_sound_schemes.png: Play Windows Startup sound(P) sits BELOW the events tree
        startup_chk = Gtk.CheckButton(label=t("snd.dlg.play_startup_accel"))
        startup_chk.set_active(bool(self._draft["play_startup_sound"]))
        startup_chk.set_margin_top(2)
        page.append(startup_chk)

        def _on_startup_toggled(chk: Gtk.CheckButton) -> None:
            if self._syncing:
                return
            self._draft["play_startup_sound"] = chk.get_active()
            self._mark_dirty()

        startup_chk.connect("toggled", _on_startup_toggled)

        # Bottom Sounds(S): selector + green play-triangle Test(T) + Browse(B)...
        snd_lbl = Gtk.Label(label=t("snd.dlg.sounds_file_accel"), xalign=0.0)
        snd_lbl.add_css_class("sp-field-lbl")
        page.append(snd_lbl)

        bot_row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=6)
        snd_dd = Gtk.DropDown.new_from_strings([t("snd.sound_none")])
        snd_dd.add_css_class("sp-dropdown")
        snd_dd.set_hexpand(True)
        self._sound_file_dd = snd_dd
        bot_row.append(snd_dd)

        btn_test = Gtk.Button()
        btn_test.add_css_class("aero7-win7-btn")
        btn_test.add_css_class("sp-btn")
        tbox = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=5)
        tbox.set_halign(Gtk.Align.CENTER)
        tbox.append(_make_play_triangle_icon())
        tbox.append(Gtk.Label(label=t("snd.dlg.btn_test_t")))
        btn_test.set_child(tbox)
        self._btn_test_sound = btn_test
        bot_row.append(btn_test)

        btn_browse = Gtk.Button(label=t("snd.dlg.btn_browse_b"))
        btn_browse.add_css_class("aero7-win7-btn")
        btn_browse.add_css_class("sp-btn")
        bot_row.append(btn_browse)
        page.append(bot_row)

        # Handlers
        def _on_scheme_dd(drop: Gtk.DropDown, _pspec: Any) -> None:
            if self._syncing:
                return
            idx = drop.get_selected()
            if 0 <= idx < len(self._schemes):
                sc = self._schemes[idx]
                self._draft["scheme_id"] = sc["id"]
                if self._btn_del_scheme is not None:
                    self._btn_del_scheme.set_sensitive(not sc.get("builtin", True))
                self._refresh_event_tree_glyphs()
                self._mark_dirty()

        sch_dd.connect("notify::selected", _on_scheme_dd)

        def _on_tree_sel(_lb: Gtk.ListBox, row: Gtk.ListBoxRow | None) -> None:
            if row is not None and hasattr(row, "_event_id"):
                self._selected_event_id = str(row._event_id)
                self._refresh_sound_file_bar()

        def _on_tree_act(_lb: Gtk.ListBox, row: Gtk.ListBoxRow) -> None:
            if getattr(row, "_is_tree_root", False):
                _toggle_tree_branch()
                return
            if hasattr(row, "_event_id"):
                self._selected_event_id = str(row._event_id)
                self._refresh_sound_file_bar()
                self._audition_draft_event(self._selected_event_id)

        tree_lb.connect("row-selected", _on_tree_sel)
        tree_lb.connect("row-activated", _on_tree_act)

        def _on_sound_file_dd(drop: Gtk.DropDown, _pspec: Any) -> None:
            if self._syncing:
                return
            idx = drop.get_selected()
            if not (0 <= idx < len(self._sound_file_choices)):
                return
            _lbl, chosen_path = self._sound_file_choices[idx]
            ev_id = self._selected_event_id
            sid = self._draft["scheme_id"]
            if chosen_path is None:
                if sid != NO_SOUNDS_SCHEME_ID:
                    self._draft["overrides_by_scheme"].setdefault(sid, {})[ev_id] = NO_SOUNDS_SCHEME_ID
            else:
                if sid == NO_SOUNDS_SCHEME_ID:
                    sid = "Aero7-Sounds"
                    self._draft["scheme_id"] = sid
                ov_dict = self._draft["overrides_by_scheme"].setdefault(sid, {})
                nat_path, _nk = _resolve_draft_event_sound(sid, ev_id, {})
                if nat_path is not None and nat_path.name.lower() == chosen_path.name.lower():
                    ov_dict.pop(ev_id, None)
                else:
                    ov_dict[ev_id] = str(chosen_path)
            self._rebuild_scheme_dropdown()
            self._refresh_event_tree_glyphs()
            self._mark_dirty()

        snd_dd.connect("notify::selected", _on_sound_file_dd)
        btn_test.connect("clicked", lambda _b: self._audition_draft_event(self._selected_event_id))

        def _on_browse(_b: Gtk.Button) -> None:
            ev_id = self._selected_event_id
            fd = Gtk.FileDialog()
            fd.set_title(t("snd.browse_dlg_title"))
            fd.set_modal(True)
            try:
                filters = Gio.ListStore.new(Gtk.FileFilter)
                f_aud = Gtk.FileFilter()
                f_aud.set_name(t("snd.browse_filter_audio"))
                for pat in ("*.wav", "*.oga", "*.ogg", "*.flac", "*.WAV", "*.OGA", "*.OGG", "*.FLAC"):
                    f_aud.add_pattern(pat)
                filters.append(f_aud)
                f_all = Gtk.FileFilter()
                f_all.set_name(t("snd.browse_filter_all"))
                f_all.add_pattern("*")
                filters.append(f_all)
                fd.set_filters(filters)
                fd.set_default_filter(f_aud)
                init_dir = Path.home() / ".local" / "share" / "sounds" / "Aero7-Sounds" / "stereo"
                if init_dir.is_dir():
                    fd.set_initial_folder(Gio.File.new_for_path(str(init_dir)))
            except Exception:
                pass

            def _done(dialog: Gtk.FileDialog, res: Gio.AsyncResult) -> None:
                try:
                    gf = dialog.open_finish(res)
                except Exception:
                    return
                if gf is None or not gf.get_path():
                    return
                chosen = Path(gf.get_path())
                if not chosen.is_file():
                    return
                sid = self._draft["scheme_id"]
                if sid == NO_SOUNDS_SCHEME_ID:
                    sid = "Aero7-Sounds"
                    self._draft["scheme_id"] = sid
                self._draft["overrides_by_scheme"].setdefault(sid, {})[ev_id] = str(chosen)
                self._rebuild_scheme_dropdown()
                self._refresh_event_tree_glyphs()
                self._mark_dirty()

            fd.open(self, None, _done)

        btn_browse.connect("clicked", _on_browse)

        def _on_save_as(_b: Gtk.Button) -> None:
            cur_meta = self._scheme_meta_by_id(self._draft["scheme_id"])
            default_nm = (
                cur_meta["label"]
                if (cur_meta and not cur_meta.get("builtin", True))
                else t("snd.save_as_default_name")
            )

            def _do_save(new_name: str) -> None:
                cur_sid = self._draft["scheme_id"]
                ov = dict(self._draft["overrides_by_scheme"].get(cur_sid) or {})
                created = save_custom_sound_scheme(new_name, cur_sid, ov, apply_now=False)
                if created is not None:
                    self._schemes = discover_sound_schemes(lang=self._lang)
                    cid = created["id"]
                    self._draft["scheme_id"] = cid
                    self._draft["overrides_by_scheme"][cid] = dict(created.get("events") or {})
                    self._rebuild_scheme_dropdown()
                    self._refresh_event_tree_glyphs()
                    self._mark_dirty()

            show_aero7_prompt_dialog(
                self,
                title=t("snd.save_as_title"),
                default_text=default_nm,
                on_ok=_do_save,
                prompt_label=t("snd.save_as_prompt"),
                icon_name="audio-x-generic",
                ok_label=t("mouse.dlg.ok"),
                cancel_label=t("mouse.dlg.cancel"),
                select_stem=False,
            )

        btn_save_as.connect("clicked", _on_save_as)

        def _on_delete(_b: Gtk.Button) -> None:
            sid = self._draft["scheme_id"]
            sc = self._scheme_meta_by_id(sid)
            if not sc or sc.get("builtin", True):
                return

            def _do_del() -> None:
                if delete_custom_sound_scheme(sid):
                    self._schemes = discover_sound_schemes(lang=self._lang)
                    self._draft["overrides_by_scheme"].pop(sid, None)
                    self._draft["scheme_id"] = "Aero7-Sounds"
                    self._rebuild_scheme_dropdown()
                    self._refresh_event_tree_glyphs()
                    self._mark_dirty()

            show_aero7_confirm_dialog(
                self,
                title=t("snd.delete_title"),
                message=t("snd.delete_msg", name=sc["label"]),
                on_confirm=_do_del,
                confirm_label=t("snd.btn_delete_plain"),
                cancel_label=t("mouse.dlg.cancel"),
                icon_name="dialog-warning",
                default_cancel=True,
            )

        btn_del.connect("clicked", _on_delete)

        self._rebuild_scheme_dropdown()
        self._refresh_event_tree_glyphs()
        return page

    # ------------------------------------------------------------------
    # Tab 3: Communications (通信)
    # ------------------------------------------------------------------

    def _build_communications_tab(self) -> Gtk.Box:
        t = self._t
        page = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=12)
        page.add_css_class("sp-tab-body")

        top_row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=12)
        top_row.append(_make_sound_comm_icon())
        intro = Gtk.Label(label=t("snd.dlg.comm_intro"), xalign=0.0)
        intro.add_css_class("sp-desc")
        intro.set_wrap(True)
        intro.set_hexpand(True)
        intro.set_valign(Gtk.Align.CENTER)
        top_row.append(intro)
        page.append(top_row)

        prompt_lbl = Gtk.Label(label=t("snd.dlg.comm_prompt"), xalign=0.0)
        prompt_lbl.add_css_class("sp-field-lbl")
        prompt_lbl.set_margin_top(4)
        page.append(prompt_lbl)

        radio_box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=6)
        radio_box.set_margin_start(14)

        options = [
            ("mute", "snd.dlg.comm_mute"),
            ("reduce_80", "snd.dlg.comm_reduce_80"),
            ("reduce_50", "snd.dlg.comm_reduce_50"),
            ("none", "snd.dlg.comm_none"),
        ]
        cur_act = str(self._draft.get("communications_action") or "reduce_80")
        leader: Gtk.CheckButton | None = None
        for act_id, lbl_key in options:
            rb = Gtk.CheckButton(label=t(lbl_key))
            rb.add_css_class("hw-win7-radio")
            rb.add_css_class("sp-comm-radio")
            if leader is None:
                leader = rb
            else:
                rb.set_group(leader)
            rb.set_active(act_id == cur_act)

            def _on_comm_toggled(btn: Gtk.CheckButton, aid: str = act_id) -> None:
                if self._syncing or not btn.get_active():
                    return
                self._draft["communications_action"] = aid
                self._mark_dirty()

            rb.connect("toggled", _on_comm_toggled)
            radio_box.append(rb)

        page.append(radio_box)
        return page

    # ------------------------------------------------------------------
    # OK / Cancel (Lossless Discard) / Apply (Live Commit + on_applied)
    # ------------------------------------------------------------------

    def _apply_current_draft(self) -> None:
        backend = str(self._draft.get("backend") or "")
        avail = bool(self._draft.get("available"))

        # 1. Commit Playback & Recording device default / volume / mute diffs
        if avail:
            applied_sinks = {str(d["id"]): d for d in self._applied.get("sinks", [])}
            applied_sources = {str(d["id"]): d for d in self._applied.get("sources", [])}
            pending_audio_ops: list[tuple[str, bool, Any]] = []

            for is_input, draft_list, app_map in (
                (False, self._draft.get("sinks", []), applied_sinks),
                (True, self._draft.get("sources", []), applied_sources),
            ):
                for d in draft_list:
                    did = str(d["id"])
                    prev = app_map.get(did, {})
                    if d.get("default") and not prev.get("default"):
                        pending_audio_ops.append(("default", is_input, did))
                for d in draft_list:
                    did = str(d["id"])
                    prev = app_map.get(did, {})
                    if int(d.get("volume", 65)) != int(prev.get("volume", 65)):
                        pending_audio_ops.append(("volume", is_input, (did, int(d["volume"]))))
                    if bool(d.get("muted", False)) != bool(prev.get("muted", False)):
                        pending_audio_ops.append(("mute", is_input, (did, bool(d["muted"]))))

            if pending_audio_ops:
                def _audio_worker(ops: list[tuple[str, bool, Any]] = pending_audio_ops) -> None:
                    for kind, is_in, payload in ops:
                        if kind == "default":
                            _apply_default_audio_device(backend, is_in, str(payload))
                        elif kind == "volume":
                            dev_id, vol = payload
                            _apply_audio_volume(backend, is_in, vol, device_id=dev_id)
                        elif kind == "mute":
                            dev_id, muted = payload
                            _apply_audio_mute(backend, is_in, muted, device_id=dev_id)

                threading.Thread(target=_audio_worker, daemon=True).start()

        # 2. Persist scheme overrides & active sound scheme
        store = _load_sound_schemes_store()
        custom_map: dict[str, Any] = store.setdefault("custom_schemes", {})
        ov_map: dict[str, Any] = store.setdefault("scheme_overrides", {})
        for sid, ev_dict in (self._draft.get("overrides_by_scheme") or {}).items():
            if sid == NO_SOUNDS_SCHEME_ID:
                continue
            clean_ev = {
                str(k): str(v)
                for k, v in (ev_dict or {}).items()
                if k and v and (v == NO_SOUNDS_SCHEME_ID or Path(str(v)).is_file())
            }
            if sid in custom_map and isinstance(custom_map[sid], dict):
                custom_map[sid]["events"] = clean_ev
            else:
                if clean_ev:
                    ov_map[sid] = clean_ev
                else:
                    ov_map.pop(sid, None)
        _save_sound_schemes_store(store)

        target_sid = str(self._draft.get("scheme_id") or "Aero7-Sounds")
        apply_sound_scheme(target_sid)

        # 3. Startup sound autostart entry & Communications attenuation pref
        set_startup_sound_enabled(bool(self._draft.get("play_startup_sound", True)), scheme_id=target_sid)
        set_sound_communications_action(str(self._draft.get("communications_action") or "reduce_80"))

        self._applied = copy.deepcopy(self._draft)
        self.set_dirty(False)

        if callable(self._on_applied_cb):
            try:
                self._on_applied_cb()
            except Exception:
                pass

        pw = self._parent_win
        if pw is not None:
            try:
                if getattr(pw, "current_page", "") == "sound" and "sound" in getattr(pw, "_page_containers", {}):
                    rebuild_sound_page(pw, from_personalization=bool(getattr(pw, "_sound_from_personalization", False)))
                if callable(getattr(pw, "_show_notice", None)):
                    pw._show_notice(self._t("snd.dlg.notice_applied"))
            except Exception:
                pass

    def on_apply_changes(self) -> bool:
        self._apply_current_draft()
        return True

    def _handle_cancel(self) -> None:
        self._draft = copy.deepcopy(self._applied)
        self.set_dirty(False)
        super()._handle_cancel()

    def _on_apply(self) -> None:
        self._handle_apply()

    def _on_ok(self) -> None:
        self._handle_ok()

    def _on_cancel(self) -> None:
        self._handle_cancel()

    def _on_dialog_destroy(self, *_args: Any) -> None:
        if self._parent_win is not None and getattr(self._parent_win, "_sound_props_dlg", None) is self:
            self._parent_win._sound_props_dlg = None


def open_sound_properties_dialog(
    parent_win: Any,
    initial_tab: str | int = "sounds",
    on_applied: Callable[[], None] | None = None,
) -> None:
    """
    Frozen cross-track contract (M13 -> Personalization bottom bar & Sound sub-page).
    Open the 1:1 Windows 7 Classic 4-tab "Sound" (mmsys.cpl) modal dialog (Aero7PropertySheetDialog).
    Supported initial_tab values: "playback" | "recording" | "sounds" | "communications" (or 0..3).
    """
    if parent_win is not None:
        existing = getattr(parent_win, "_sound_props_dlg", None)
        if existing is not None:
            try:
                if existing.get_visible():
                    existing.set_on_applied(on_applied)
                    existing.select_tab(initial_tab)
                    existing.present()
                    return
            except Exception:
                parent_win._sound_props_dlg = None

    dlg = Aero7SoundPropertiesDialog(parent_win, initial_tab=initial_tab, on_applied=on_applied)
    if parent_win is not None:
        parent_win._sound_props_dlg = dlg
    dlg.present()


def rebuild_sound_page(win: Any, *, from_personalization: bool = False) -> None:
    _ensure_hw_local_css()
    container = win._page_containers["sound"]
    _clear_box(container)
    t = win.i18n.t
    lang = getattr(win.i18n, "lang", None)
    win._sound_from_personalization = bool(from_personalization)

    audio = collect_audio_state()
    schemes = discover_sound_schemes(lang=lang)
    active_scheme_id, active_scheme_label = get_active_sound_scheme_summary()

    def _refresh_self() -> None:
        if getattr(win, "current_page", "") in ("sound", "personalization_sound"):
            rebuild_sound_page(win, from_personalization=from_personalization)

    if from_personalization:
        primary_links = [
            (t("snd.back_personalization"), lambda: win.navigate("personalization"), False),
            (t("app.sound"), lambda: None, True),
            (t("snd.hub.change_sounds"), lambda: open_sound_properties_dialog(win, "sounds", on_applied=_refresh_self), False),
            (t("snd.hub.manage_devices"), lambda: open_sound_properties_dialog(win, "playback", on_applied=_refresh_self), False),
            (t("mouse.open_pointers_link"), lambda: open_mouse_properties_dialog(win, "pointers"), False),
            (t("snd.btn_gnome"), lambda: win._dispatch_action(("gcc", "sound")), False),
        ]
        see_also_links = [
            (t("app.display"), lambda: win.navigate("display")),
            (t("app.mouse"), lambda: win.navigate("mouse")),
            (t("app.power"), lambda: win.navigate("power")),
            (t("app.default_programs"), lambda: win.navigate("default_programs")),
        ]
    else:
        primary_links = [
            (t("app.sound"), lambda: None, True),
            (t("snd.hub.manage_devices"), lambda: open_sound_properties_dialog(win, "playback", on_applied=_refresh_self), False),
            (t("snd.hub.change_sounds"), lambda: open_sound_properties_dialog(win, "sounds", on_applied=_refresh_self), False),
            (t("app.display"), lambda: win.navigate("display"), False),
            (t("app.mouse"), lambda: win.navigate("mouse"), False),
            (t("snd.btn_gnome"), lambda: win._dispatch_action(("gcc", "sound")), False),
        ]
        see_also_links = [
            (t("app.personalization"), lambda: win.navigate("personalization")),
            (t("app.power"), lambda: win.navigate("power")),
            (t("app.default_programs"), lambda: win.navigate("default_programs")),
        ]

    shell, pane = win._make_subpage_shell(
        "sound",
        primary_links=primary_links,
        see_also_links=see_also_links,
    )
    container.append(shell)

    # Top Win7 blue heading (zero modern pills / zero rounded white cards)
    hdr_row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=10)
    title = Gtk.Label(label=t("snd.title"), xalign=0.0)
    title.add_css_class("cp-page-title")
    title.set_hexpand(True)
    hdr_row.append(title)
    if from_personalization:
        back_pers_btn = Gtk.Button(label=t("snd.back_personalization"))
        back_pers_btn.add_css_class("cp-win7-link")
        back_pers_btn.set_valign(Gtk.Align.CENTER)
        back_pers_btn.set_cursor_from_name("pointer")
        back_pers_btn.connect("clicked", lambda _b: win.navigate("personalization"))
        hdr_row.append(back_pers_btn)
    pane.append(hdr_row)

    sub = Gtk.Label(label=t("snd.subtitle"), xalign=0.0)
    sub.add_css_class("cp-page-subtitle")
    sub.set_wrap(True)
    pane.append(sub)

    if not audio["available"]:
        warn = Gtk.Label(label=t("snd.backend_unavailable"), xalign=0.0)
        warn.add_css_class("cp-notice-bar")
        warn.set_wrap(True)
        pane.append(warn)

    # Classic Win7 Control Panel flat action hub -> direct 1-click launch to 4-tab mmsys.cpl dialog
    hub_box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=5)
    hub_box.set_margin_top(6)
    hub_box.append(
        _make_win7_action_entry(
            "aero7-cp-sound",
            t("snd.hub.change_sounds"),
            t("snd.hub.change_sounds_desc"),
            lambda: open_sound_properties_dialog(win, 2, on_applied=_refresh_self),
            icon_size=36,
            fallback="audio-x-generic",
            icon_widget=_make_win7_hw_cairo_icon("sound_schemes", 36),
        )
    )
    hub_box.append(
        _make_win7_action_entry(
            "aero7-cp-sound",
            t("snd.hub.manage_devices"),
            t("snd.hub.manage_devices_desc"),
            lambda: open_sound_properties_dialog(win, 0, on_applied=_refresh_self),
            icon_size=36,
            fallback="audio-x-generic",
            icon_widget=_make_win7_hw_cairo_icon("sound_devices", 36),
        )
    )
    hub_box.append(
        _make_win7_action_entry(
            "aero7-cp-sound",
            t("snd.hub.adjust_volume"),
            t("snd.hub.adjust_volume_desc"),
            lambda: open_sound_properties_dialog(win, 0, on_applied=_refresh_self),
            icon_size=36,
            fallback="audio-x-generic",
            icon_widget=_make_win7_hw_cairo_icon("sound_volume", 36),
        )
    )
    pane.append(hub_box)

    # Direct secondary Win7 tab shortcuts (Recording=1 / Communications=3)
    sub_links = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=16)
    sub_links.set_margin_start(49)
    for lbl_k, tab_idx in (
        ("snd.hub.recording_link", 1),
        ("snd.hub.comm_link", 3),
    ):
        lb = Gtk.Button(label=t(lbl_k))
        lb.add_css_class("cp-win7-link")
        lb.set_cursor_from_name("pointer")
        lb.connect("clicked", lambda _b, ti=tab_idx: open_sound_properties_dialog(win, ti, on_applied=_refresh_self))
        sub_links.append(lb)
    pane.append(sub_links)

    # Clean flat Win7 section: Live Audio Summary & Quick Sound Scheme Switch (zero cards / zero pills)
    pane.append(win._make_section_header(t("snd.hub.quick_summary")))

    summary_box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8)
    summary_box.add_css_class("hw-win7-flat-block")

    backend = audio["backend"]
    def_sink = next((d for d in audio["sinks"] if d.get("default")), None)
    def_sink_name = def_sink["name"] if def_sink else (audio["sinks"][0]["name"] if audio["sinks"] else t("snd.no_devices"))
    def_src = next((d for d in audio["sources"] if d.get("default")), None)
    def_src_name = def_src["name"] if def_src else (audio["sources"][0]["name"] if audio["sources"] else t("snd.no_devices"))

    summary_box.append(win._make_kv_row(t("snd.sec_output"), def_sink_name, strong=True))

    # Flat Output Volume Row with authentic Win7 shield scale
    out_vol = int(audio["output_vol"])
    out_muted = bool(audio["output_muted"])
    vol_row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=10)
    vlbl = Gtk.Label(label=t("snd.volume_label"), xalign=0.0)
    vlbl.add_css_class("cp-field-key")
    vol_row.append(vlbl)

    sc = Gtk.Scale.new_with_range(Gtk.Orientation.HORIZONTAL, 0.0, 100.0, 1.0)
    sc.add_css_class("aero7-win7-scale")
    sc.set_draw_value(False)
    sc.set_digits(0)
    sc.set_hexpand(True)
    sc.set_value(min(100, max(0, out_vol)))
    sc.set_sensitive(audio["available"])
    vol_row.append(sc)

    pct_lbl = Gtk.Label(label=f"{out_vol}%", xalign=1.0)
    pct_lbl.add_css_class("cp-slider-val")
    vol_row.append(pct_lbl)

    mute_btn = Gtk.ToggleButton()
    mute_btn.add_css_class("aero7-win7-btn")
    mute_btn.add_css_class("cp-mute-btn")
    mute_btn.set_active(out_muted)
    mute_btn.set_sensitive(audio["available"])

    def _sync_mute_btn(is_m: bool) -> None:
        bx = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=5)
        bx.append(Gtk.Image.new_from_icon_name("audio-volume-muted-symbolic" if is_m else "audio-volume-high-symbolic"))
        bx.append(Gtk.Label(label=t("snd.muted") if is_m else t("snd.unmuted")))
        mute_btn.set_child(bx)
        if is_m:
            mute_btn.add_css_class("is-muted")
        else:
            mute_btn.remove_css_class("is-muted")

    _sync_mute_btn(out_muted)
    vol_row.append(mute_btn)

    test_btn = Gtk.Button(label=t("snd.test_tone"))
    test_btn.add_css_class("aero7-win7-btn")
    test_btn.set_sensitive(audio["available"])
    test_btn.connect(
        "clicked",
        lambda _b: play_sound_event_async(
            "Aero7-Sounds" if get_active_sound_scheme_summary()[0] == NO_SOUNDS_SCHEME_ID else get_active_sound_scheme_summary()[0],
            "audio-volume-change",
            on_error=lambda code: win._show_notice(
                t("snd.notice_player_missing") if code == "player_missing" else t("snd.notice_event_missing", ev="audio-volume-change")
            ),
        ),
    )
    vol_row.append(test_btn)
    summary_box.append(vol_row)

    def _on_vol_changed(scale: Gtk.Scale) -> None:
        val = int(round(scale.get_value()))
        pct_lbl.set_text(f"{val}%")
        if win._syncing or not audio["available"]:
            return
        _schedule_debounced(
            win,
            "snd_out_vol",
            45,
            lambda v=val: threading.Thread(target=_apply_audio_volume, args=(backend, False, v), daemon=True).start(),
        )

    sc.connect("value-changed", _on_vol_changed)

    def _on_mute_toggled(btn: Gtk.ToggleButton) -> None:
        is_m = btn.get_active()
        _sync_mute_btn(is_m)
        if win._syncing or not audio["available"]:
            return
        threading.Thread(target=_apply_audio_mute, args=(backend, False, is_m), daemon=True).start()

    mute_btn.connect("toggled", _on_mute_toggled)

    summary_box.append(win._make_kv_row(t("snd.sec_input"), f"{def_src_name} ({audio['input_vol']}%)"))

    # Quick Sound Scheme Switcher Row (flat on white)
    scheme_ids = [s["id"] for s in schemes]
    if active_scheme_id not in scheme_ids:
        schemes.append({"id": active_scheme_id, "label": active_scheme_label or active_scheme_id, "kind": "system", "builtin": True, "count": 0})
        scheme_ids.append(active_scheme_id)

    sch_row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=10)
    sch_row.set_margin_top(4)
    sch_k = Gtk.Label(label=t("snd.scheme_label"), xalign=0.0)
    sch_k.add_css_class("cp-field-key")
    sch_row.append(sch_k)

    sch_dd = Gtk.DropDown.new_from_strings([str(s["label"]) for s in schemes])
    sch_dd.add_css_class("cp-dropdown")
    sch_dd.set_hexpand(True)
    sch_dd.set_selected(scheme_ids.index(active_scheme_id) if active_scheme_id in scheme_ids else 0)
    sch_row.append(sch_dd)

    cust_link = Gtk.Button(label=t("snd.hub.customize_events_link"))
    cust_link.add_css_class("cp-win7-link")
    cust_link.set_valign(Gtk.Align.CENTER)
    cust_link.set_cursor_from_name("pointer")
    cust_link.connect("clicked", lambda _b: open_sound_properties_dialog(win, "sounds", on_applied=_refresh_self))
    sch_row.append(cust_link)
    summary_box.append(sch_row)

    def _on_quick_scheme(drop: Gtk.DropDown, _pspec: Any) -> None:
        if win._syncing:
            return
        idx = drop.get_selected()
        if 0 <= idx < len(schemes):
            chosen = schemes[idx]
            apply_sound_scheme(chosen["id"])
            win._show_notice(t("snd.notice_scheme_set", name=chosen["label"]))

    sch_dd.connect("notify::selected", _on_quick_scheme)

    # Flat Startup sound checkbox + plain text engine note (no pills)
    st_row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=12)
    st_row.set_margin_start(160)
    startup_chk = Gtk.CheckButton(label=t("snd.play_startup_sound"))
    startup_chk.set_active(is_startup_sound_enabled())

    def _on_startup_chk(chk: Gtk.CheckButton) -> None:
        if win._syncing:
            return
        en = chk.get_active()
        cur_sid, _ = get_active_sound_scheme_summary()
        set_startup_sound_enabled(en, scheme_id=cur_sid)
        win._show_notice(t("snd.notice_startup_on") if en else t("snd.notice_startup_off"))

    startup_chk.connect("toggled", _on_startup_chk)
    st_row.append(startup_chk)
    summary_box.append(st_row)

    if audio["available"]:
        eng_lbl = Gtk.Label(
            label=t("snd.backend_fmt", backend=audio["backend"]),
            xalign=0.0,
        )
        eng_lbl.add_css_class("hw-win7-meta-text")
        eng_lbl.set_margin_start(160)
        summary_box.append(eng_lbl)

    pane.append(summary_box)


# ---------------------------------------------------------------------------
# Sub-Page 2: Display (Monitors, Text Scaling Factor & Night Light)
# ---------------------------------------------------------------------------

def rebuild_display_page(win: Any) -> None:
    _ensure_hw_local_css()
    container = win._page_containers["display"]
    _clear_box(container)
    t = win.i18n.t

    dinfo = collect_display_info()
    monitors: list[dict[str, Any]] = dinfo["monitors"]
    iface_gs = load_gsettings_schema("org.gnome.desktop.interface")
    color_gs = load_gsettings_schema("org.gnome.settings-daemon.plugins.color")

    shell, pane = win._make_subpage_shell(
        "display",
        primary_links=[
            (t("disp.sidebar_resolution"), lambda: win._dispatch_action(("gcc", "display")), False),
            (t("disp.sidebar_settings"), lambda: win._dispatch_action(("gcc", "display")), False),
            (t("app.display"), lambda: None, True),
            (t("app.sound"), lambda: win.navigate("sound"), False),
            (t("app.mouse"), lambda: win.navigate("mouse"), False),
        ],
        see_also_links=[
            (t("app.personalization"), lambda: win.navigate("personalization")),
            (t("app.power"), lambda: win.navigate("power")),
            (t("app.system"), lambda: win.navigate("system")),
        ],
    )
    container.append(shell)

    # 1:1 Win7 Display Top Heading ("Make it easier to read what's on your screen") — pure white, zero cards/pills
    title = Gtk.Label(label=t("disp.win7_heading"), xalign=0.0)
    title.add_css_class("cp-page-title")
    pane.append(title)

    intro = Gtk.Label(label=t("disp.win7_intro"), xalign=0.0)
    intro.add_css_class("cp-field-val")
    intro.set_wrap(True)
    pane.append(intro)

    has_iface = _schema_has_key(iface_gs, "text-scaling-factor")
    has_aero_dpi = win.gsettings is not None and _schema_has_key(win.gsettings, "ui-scale-factor")
    can_scale = has_iface or has_aero_dpi
    applied_scale, _scale_mode = resolve_unified_display_scale(dinfo, iface_gs, win.gsettings)

    applied_ref: list[float] = [applied_scale]
    pending_ref: list[float] = [applied_scale]

    # Classic Win7 2-column scaling selector (3 radio buttons on left + Preview graphic on right)
    main_cols = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=32)
    main_cols.set_margin_top(12)
    main_cols.set_margin_bottom(8)

    radio_col = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=13)
    radio_col.set_margin_start(10)
    radio_col.set_size_request(210, -1)
    radio_col.set_valign(Gtk.Align.START)

    scale_radios: dict[float, Gtk.CheckButton] = {}
    scale_label_classes = {
        1.00: "hw-disp-scale-100",
        1.25: "hw-disp-scale-125",
        1.50: "hw-disp-scale-150",
    }
    group_leader: Gtk.CheckButton | None = None

    preview_da = _make_display_scale_preview_widget(lambda: pending_ref[0])

    # Custom fine-tune scale widgets (declared ahead for clean sync)
    scale_slider = Gtk.Scale.new_with_range(Gtk.Orientation.HORIZONTAL, 0.75, 2.00, 0.05)
    scale_slider.add_css_class("aero7-win7-scale")
    scale_slider.set_draw_value(False)
    scale_slider.set_digits(2)
    scale_slider.set_hexpand(True)
    for mk in (0.75, 1.00, 1.25, 1.50, 1.75, 2.00):
        scale_slider.add_mark(mk, Gtk.PositionType.BOTTOM, None)
    scale_slider.set_value(applied_scale)
    scale_slider.set_sensitive(can_scale)

    scale_val_lbl = Gtk.Label(label=f"{int(round(applied_scale * 100))}%", xalign=1.0)
    scale_val_lbl.add_css_class("cp-slider-val")

    apply_btn = Gtk.Button(label=t("disp.btn_apply"))
    apply_btn.add_css_class("aero7-win7-btn")
    apply_btn.set_size_request(82, 25)
    apply_btn.set_sensitive(False)

    def _sync_scale_ui(val: float, *, from_slider: bool = False) -> None:
        clamped = max(0.75, min(2.0, round(val, 2)))
        pending_ref[0] = clamped
        prev = win._syncing
        win._syncing = True
        try:
            scale_val_lbl.set_text(f"{int(round(clamped * 100))}%")
            if not from_slider:
                scale_slider.set_value(clamped)
            for pf, rad in scale_radios.items():
                if abs(clamped - pf) < 0.02:
                    rad.set_active(True)
            preview_da.queue_draw()
            apply_btn.set_sensitive(can_scale and abs(clamped - applied_ref[0]) >= 0.01)
        finally:
            win._syncing = prev

    for preset_val, title_key, _desc_key in TEXT_SCALE_PRESETS:
        rad = Gtk.CheckButton()
        rad.add_css_class("hw-win7-radio")
        rad_lbl = Gtk.Label(label=t(title_key), xalign=0.0)
        rad_lbl.add_css_class(scale_label_classes.get(preset_val, "hw-disp-scale-100"))
        rad.set_child(rad_lbl)
        if group_leader is None:
            group_leader = rad
        else:
            rad.set_group(group_leader)
        rad.set_active(abs(applied_scale - preset_val) < 0.02)
        rad.set_sensitive(can_scale)

        def _on_preset_toggled(btn: Gtk.CheckButton, pv: float = preset_val) -> None:
            if win._syncing or not btn.get_active():
                return
            _sync_scale_ui(pv, from_slider=False)

        rad.connect("toggled", _on_preset_toggled)
        scale_radios[preset_val] = rad
        radio_col.append(rad)

    main_cols.append(radio_col)

    # Right column: "Preview" heading with inline extending thin rule + light-blue Aero mini desktop
    prev_col = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8)
    prev_col.set_hexpand(True)
    prev_hdr = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
    prev_lbl = Gtk.Label(label=t("disp.preview_label"), xalign=0.0)
    prev_lbl.add_css_class("hw-disp-preview-hdr")
    prev_hdr.append(prev_lbl)
    prev_rule = Gtk.Separator(orientation=Gtk.Orientation.HORIZONTAL)
    prev_rule.add_css_class("hw-win7-preview-rule")
    prev_rule.set_hexpand(True)
    prev_rule.set_valign(Gtk.Align.CENTER)
    prev_hdr.append(prev_rule)
    prev_col.append(prev_hdr)
    prev_col.append(preview_da)
    main_cols.append(prev_col)
    pane.append(main_cols)

    # Thin horizontal separator line + right-aligned Win7 "Apply(A)" button matching win7_ref_b3_display.png
    rule_sep = Gtk.Separator(orientation=Gtk.Orientation.HORIZONTAL)
    rule_sep.add_css_class("hw-win7-hrule")
    pane.append(rule_sep)

    apply_row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=10)
    dpi_lbl = Gtk.Label(
        label=t("disp.session_fmt", session=dinfo["session"], count=len(monitors))
        + "   •   "
        + (t("disp.fractional_on") if dinfo["fractional"] else t("disp.fractional_off")),
        xalign=0.0,
    )
    dpi_lbl.add_css_class("hw-win7-meta-text")
    dpi_lbl.set_hexpand(True)
    dpi_lbl.set_valign(Gtk.Align.CENTER)
    apply_row.append(dpi_lbl)

    def _commit_text_scale(*_args: Any) -> None:
        val = pending_ref[0]
        latest_dinfo = collect_display_info()
        mode_used, applied_val = apply_unified_display_scale(val, latest_dinfo, iface_gs, win.gsettings)
        applied_ref[0] = applied_val
        apply_btn.set_sensitive(False)
        win._show_notice(t("disp.notice_scale_applied", pct=int(round(applied_val * 100))))
        if mode_used == "compositor":
            GLib.timeout_add(350, lambda: (rebuild_display_page(win), False)[1])

    apply_btn.connect("clicked", _commit_text_scale)
    apply_row.append(apply_btn)
    pane.append(apply_row)

    # Path 1 native Wayland fractional scaling toggle (clean Win7 checkbox directly under session bar)
    mutter_gs_chk = load_gsettings_schema("org.gnome.mutter")
    if mutter_gs_chk is not None and _schema_has_key(mutter_gs_chk, "experimental-features"):
        frac_chk = Gtk.CheckButton(label=t("disp.enable_fractional_chk"))
        frac_chk.set_active(bool(dinfo["fractional"]))
        frac_chk.set_margin_top(2)

        def _on_frac_toggled(cb: Gtk.CheckButton) -> None:
            if win._syncing:
                return
            if set_mutter_fractional_scaling_enabled(cb.get_active()):
                win._show_notice(t("disp.notice_fractional_toggled"))
                GLib.timeout_add(250, lambda: (rebuild_display_page(win), False)[1])

        frac_chk.connect("toggled", _on_frac_toggled)
        pane.append(frac_chk)

    # Flat Custom Text Size (DPI) fine-tune row (no card wrapper)
    srow = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=10)
    srow.set_margin_top(6)
    slbl = Gtk.Label(label=t("disp.scale_custom_label"), xalign=0.0)
    slbl.add_css_class("cp-field-key")
    srow.append(slbl)
    srow.append(scale_slider)
    srow.append(scale_val_lbl)

    btn_reset_sc = Gtk.Button(label=t("disp.scale_reset"))
    btn_reset_sc.add_css_class("aero7-win7-btn")
    btn_reset_sc.set_sensitive(can_scale)
    btn_reset_sc.connect("clicked", lambda _b: (_sync_scale_ui(1.0, from_slider=False), _commit_text_scale()))
    srow.append(btn_reset_sc)
    pane.append(srow)

    def _on_scale_slider(sc: Gtk.Scale) -> None:
        if win._syncing:
            return
        _sync_scale_ui(sc.get_value(), from_slider=True)

    scale_slider.connect("value-changed", _on_scale_slider)

    # Section 2: Connected Displays & Monitor Topology (flat on white, zero rounded cards/badges)
    pane.append(win._make_section_header(t("disp.sec_monitors")))
    pane.append(make_monitor_topology_widget(monitors))

    if not monitors:
        empty = Gtk.Label(label=t("disp.no_monitors"), xalign=0.0)
        empty.add_css_class("cp-page-subtitle")
        pane.append(empty)
    else:
        for mon in monitors:
            mblock = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=2)
            mblock.add_css_class("cp-win7-section")
            prim_tag = f"  [{t('disp.primary_badge')}]" if mon["primary"] else ""
            if abs(mon["scale"] - 1.0) > 0.01:
                res_str = t(
                    "disp.logical_fmt",
                    phys_w=mon["phys_w"],
                    phys_h=mon["phys_h"],
                    log_w=mon["log_w"],
                    log_h=mon["log_h"],
                )
            else:
                res_str = f"{mon['phys_w']} × {mon['phys_h']}"
            ref_str = f"{mon['refresh_hz']:.2f} Hz" if mon["refresh_hz"] > 0 else t("disp.unknown")
            spec_str = (
                f"{res_str}   •   {int(round(mon['scale'] * 100))}%   •   {ref_str}   •   ({mon['x']}, {mon['y']})"
            )
            if mon["diag_in"] > 0:
                spec_str += f"   •   {mon['diag_in']}\" ({mon['w_mm']} × {mon['h_mm']} mm)"
            mblock.append(
                win._make_kv_row(
                    f"{mon['index']}. {mon['title']} ({mon['connector']}){prim_tag}",
                    spec_str,
                    strong=bool(mon["primary"]),
                )
            )
            pane.append(mblock)

    # Section 3: Night Light (flat Win7 checkboxes + shield slider — zero cards or modern switches)
    pane.append(win._make_section_header(t("disp.sec_nightlight")))

    has_nl = _schema_has_key(color_gs, "night-light-enabled")
    if not has_nl:
        nl_warn = Gtk.Label(label=t("disp.nl_unavailable"), xalign=0.0)
        nl_warn.add_css_class("cp-notice-bar")
        nl_warn.set_wrap(True)
        pane.append(nl_warn)

    nl_enabled = False
    nl_temp = 3700
    nl_auto = True
    if has_nl and color_gs is not None:
        try:
            nl_enabled = bool(color_gs.get_boolean("night-light-enabled"))
        except Exception:
            pass
        if _schema_has_key(color_gs, "night-light-temperature"):
            try:
                nl_temp = int(color_gs.get_uint("night-light-temperature"))
            except Exception:
                nl_temp = 3700
        if _schema_has_key(color_gs, "night-light-schedule-automatic"):
            try:
                nl_auto = bool(color_gs.get_boolean("night-light-schedule-automatic"))
            except Exception:
                nl_auto = True
    nl_temp = max(1700, min(6500, nl_temp))

    nl_block = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=6)
    nl_block.add_css_class("hw-win7-flat-block")

    nl_chk = Gtk.CheckButton(label=t("disp.nl_enable"))
    nl_chk.set_active(nl_enabled)
    nl_chk.set_sensitive(has_nl)

    def _on_nl_chk(chk: Gtk.CheckButton) -> None:
        if win._syncing or color_gs is None:
            return
        try:
            color_gs.set_boolean("night-light-enabled", chk.get_active())
        except Exception:
            pass

    nl_chk.connect("toggled", _on_nl_chk)
    nl_block.append(nl_chk)

    temp_ref = [nl_temp]
    k_swatch = make_kelvin_swatch(lambda: temp_ref[0])

    temp_row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
    temp_row.set_margin_start(22)
    tlbl = Gtk.Label(label=t("disp.nl_temp"), xalign=0.0)
    tlbl.add_css_class("cp-field-key")
    temp_row.append(tlbl)

    warm_l = Gtk.Label(label=t("disp.nl_warm"))
    warm_l.add_css_class("hw-win7-meta-text")
    temp_row.append(warm_l)

    temp_sc = Gtk.Scale.new_with_range(Gtk.Orientation.HORIZONTAL, 1700.0, 6500.0, 100.0)
    temp_sc.add_css_class("aero7-win7-scale")
    temp_sc.set_draw_value(False)
    temp_sc.set_digits(0)
    temp_sc.set_hexpand(True)
    temp_sc.set_value(nl_temp)
    temp_sc.set_sensitive(has_nl and _schema_has_key(color_gs, "night-light-temperature"))
    temp_row.append(temp_sc)

    neut_l = Gtk.Label(label=t("disp.nl_neutral"))
    neut_l.add_css_class("hw-win7-meta-text")
    temp_row.append(neut_l)
    temp_row.append(k_swatch)

    temp_val = Gtk.Label(label=t("disp.nl_temp_fmt", k=nl_temp), xalign=1.0)
    temp_val.add_css_class("cp-slider-val")
    temp_row.append(temp_val)
    nl_block.append(temp_row)

    def _on_temp_changed(sc: Gtk.Scale) -> None:
        kv = int(round(sc.get_value() / 100.0) * 100)
        temp_ref[0] = kv
        temp_val.set_text(t("disp.nl_temp_fmt", k=kv))
        k_swatch.queue_draw()
        if win._syncing or color_gs is None:
            return
        try:
            color_gs.set_uint("night-light-temperature", kv)
        except Exception:
            pass

    temp_sc.connect("value-changed", _on_temp_changed)

    if _schema_has_key(color_gs, "night-light-schedule-automatic"):
        auto_chk = Gtk.CheckButton(label=t("disp.nl_auto"))
        auto_chk.set_margin_start(22)
        auto_chk.set_active(nl_auto)
        auto_chk.set_sensitive(has_nl)

        def _on_auto_chk(chk: Gtk.CheckButton) -> None:
            if win._syncing or color_gs is None:
                return
            try:
                color_gs.set_boolean("night-light-schedule-automatic", chk.get_active())
            except Exception:
                pass

        auto_chk.connect("toggled", _on_auto_chk)
        nl_block.append(auto_chk)

    pane.append(nl_block)

    # Bottom flat Win7 links/actions
    act_row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=10)
    act_row.set_margin_top(6)
    btn_gcc = Gtk.Button(label=t("disp.btn_gnome"))
    btn_gcc.add_css_class("aero7-win7-btn")
    btn_gcc.connect("clicked", lambda _b: win._dispatch_action(("gcc", "display")))
    act_row.append(btn_gcc)

    btn_pers = Gtk.Button(label=t("disp.btn_personalization"))
    btn_pers.add_css_class("aero7-win7-btn")
    btn_pers.connect("clicked", lambda _b: win.navigate("personalization"))
    act_row.append(btn_pers)
    pane.append(act_row)


# ---------------------------------------------------------------------------
# Sub-Page 3: Classic 4-Tab "Mouse Properties" Modal Dialog (M9.8) & Mouse Page
# ---------------------------------------------------------------------------

_MOUSE_PROPS_CSS_LOADED = False
_MOUSE_PROPS_CSS_DISPLAY: Any = None

_MOUSE_PROPS_TAB_INDEX: dict[str, int] = {
    "buttons": 0,
    "pointers": 1,
    "pointer_options": 2,
    "wheel": 3,
}

_MOUSE_PROPS_LOCAL_CSS = """
/* Scoped Win7 Classic Mouse Properties 4-Tab Property Sheet Stylesheet (priority 818) */
window.aero7-mouse-props-dialog .aero7-win7-propsheet {
  padding: 8px 10px 8px 10px;
}

window.aero7-mouse-props-dialog .mp-tab-body {
  padding: 9px 11px 9px 11px;
  background-color: #ffffff;
  color: #141c24;
}

window.aero7-mouse-props-dialog .aero7-propsheet-group-inner {
  padding: 6px 9px 7px 9px;
}

window.aero7-mouse-props-dialog label.mp-desc {
  color: #1e2730;
  font-size: 8.7pt;
}

window.aero7-mouse-props-dialog label.mp-hint {
  color: #546476;
  font-size: 8.1pt;
}

window.aero7-mouse-props-dialog .mp-preview-frame,
window.aero7-mouse-props-dialog .mp-dblclick-frame {
  border-top: 1px solid #828790;
  border-left: 1px solid #828790;
  border-right: 1px solid #c8cfd8;
  border-bottom: 1px solid #c8cfd8;
  border-radius: 0;
  background-color: #ffffff;
  padding: 1px;
  box-shadow: inset 0 1px 1px rgba(0, 0, 0, 0.06);
}

window.aero7-mouse-props-dialog .mp-list-scroll {
  border-top: 1px solid #828790;
  border-left: 1px solid #828790;
  border-right: 1px solid #c8cfd8;
  border-bottom: 1px solid #c8cfd8;
  border-radius: 0;
  background-color: #ffffff;
}

window.aero7-mouse-props-dialog list.mp-role-list,
window.aero7-mouse-props-dialog .mp-role-list {
  background-color: #ffffff;
  color: #101820;
}

window.aero7-mouse-props-dialog list.mp-role-list > row {
  min-height: 20px;
  padding: 0 6px;
  background-color: #ffffff;
  background-image: none;
  color: #101820;
}

window.aero7-mouse-props-dialog list.mp-role-list > row:hover {
  background-color: #eaf4ff;
  background-image: none;
}

window.aero7-mouse-props-dialog list.mp-role-list > row:selected,
window.aero7-mouse-props-dialog list.mp-role-list > row:selected:hover {
  background-color: #3399ff;
  background-image: none;
  color: #ffffff;
}

window.aero7-mouse-props-dialog list.mp-role-list > row:selected label {
  color: #ffffff;
}

window.aero7-mouse-props-dialog dropdown.mp-dropdown > button {
  min-height: 23px;
  padding: 1px 7px;
  border-radius: 2px;
  border: 1px solid #7f9db9;
  background-color: #ffffff;
  background-image: linear-gradient(
    to bottom,
    #f8fafc 0%,
    #eef3f8 48%,
    #e2eaf2 52%,
    #f0f5fa 100%
  );
  color: #101820;
  font-size: 8.8pt;
}

window.aero7-mouse-props-dialog dropdown.mp-dropdown > button:hover {
  border-color: #3c7fb1;
  background-image: linear-gradient(
    to bottom,
    #eaf6fd 0%,
    #d9f0fc 48%,
    #bee6fd 52%,
    #a7d9f5 100%
  );
}

window.aero7-mouse-props-dialog button.mp-btn {
  min-width: 72px;
  min-height: 23px;
  padding: 1px 8px;
  font-size: 8.8pt;
}

window.aero7-mouse-props-dialog spinbutton.mp-spin {
  min-height: 23px;
  font-size: 9.0pt;
}
"""


def _ensure_mouse_props_css() -> None:
    global _MOUSE_PROPS_CSS_LOADED, _MOUSE_PROPS_CSS_DISPLAY
    display = Gdk.Display.get_default()
    if display is None:
        return
    if _MOUSE_PROPS_CSS_LOADED and _MOUSE_PROPS_CSS_DISPLAY is display:
        return
    provider = Gtk.CssProvider()
    if hasattr(provider, "load_from_string"):
        provider.load_from_string(_MOUSE_PROPS_LOCAL_CSS)
    else:
        provider.load_from_data(_MOUSE_PROPS_LOCAL_CSS.encode("utf-8"))
    Gtk.StyleContext.add_provider_for_display(
        display,
        provider,
        Gtk.STYLE_PROVIDER_PRIORITY_USER + 18,
    )
    _MOUSE_PROPS_CSS_LOADED = True
    _MOUSE_PROPS_CSS_DISPLAY = display


def _resolve_dialog_translator(parent_win: Any) -> Callable[..., str]:
    parent_i18n = getattr(parent_win, "i18n", None) if parent_win is not None else None
    if parent_i18n is not None and callable(getattr(parent_i18n, "t", None)):
        try:
            if parent_i18n.t("mouse.dlg.title") != "mouse.dlg.title":
                return parent_i18n.t
        except Exception:
            pass
    fallback_i18n = BaseI18n(HW_STRINGS, load_aero7_gsettings())
    return fallback_i18n.t


def _read_live_mouse_state() -> dict[str, Any]:
    """Read unified mouse & pointer state from GNOME GSettings + mouse-prefs.json."""
    mouse_gs = load_gsettings_schema("org.gnome.desktop.peripherals.mouse")
    iface_gs = load_gsettings_schema("org.gnome.desktop.interface")
    prefs = _load_mouse_prefs()

    left_handed = False
    double_click_ms = 400
    speed = 0.0
    accel_raw = "default"
    natural_scroll = False
    cursor_theme = "Aero7-Cursors"
    cursor_size = 32
    locate_pointer = False

    if mouse_gs is not None:
        if _schema_has_key(mouse_gs, "left-handed"):
            try:
                left_handed = bool(mouse_gs.get_boolean("left-handed"))
            except Exception:
                pass
        if _schema_has_key(mouse_gs, "double-click"):
            try:
                double_click_ms = int(mouse_gs.get_int("double-click"))
            except Exception:
                pass
        if _schema_has_key(mouse_gs, "speed"):
            try:
                speed = max(-1.0, min(1.0, float(mouse_gs.get_double("speed"))))
            except Exception:
                pass
        if _schema_has_key(mouse_gs, "accel-profile"):
            try:
                accel_raw = mouse_gs.get_string("accel-profile") or "default"
            except Exception:
                pass
        if _schema_has_key(mouse_gs, "natural-scroll"):
            try:
                natural_scroll = bool(mouse_gs.get_boolean("natural-scroll"))
            except Exception:
                pass

    if iface_gs is not None:
        if _schema_has_key(iface_gs, "cursor-theme"):
            try:
                cursor_theme = iface_gs.get_string("cursor-theme") or "Adwaita"
            except Exception:
                pass
        if _schema_has_key(iface_gs, "cursor-size"):
            try:
                cursor_size = int(iface_gs.get_int("cursor-size"))
            except Exception:
                pass
        if _schema_has_key(iface_gs, "locate-pointer"):
            try:
                locate_pointer = bool(iface_gs.get_boolean("locate-pointer"))
            except Exception:
                pass

    double_click_ms = max(DOUBLE_CLICK_MIN_MS, min(DOUBLE_CLICK_MAX_MS, double_click_ms))
    active_scheme = str(prefs.get("active_cursor_scheme") or "")
    saved_overrides = prefs.get("active_cursor_overrides")
    overrides: dict[str, str] = {}
    if cursor_theme == CUSTOM_CURSOR_THEME_ID and isinstance(saved_overrides, dict):
        overrides = {
            str(k): str(v)
            for k, v in saved_overrides.items()
            if k in CURSOR_ROLES_15_BY_ID and v and Path(str(v)).is_file()
        }
    else:
        active_scheme = cursor_theme

    if not active_scheme:
        active_scheme = cursor_theme

    wheel_mode = str(prefs.get("wheel_mode") or "lines")
    if wheel_mode not in ("lines", "screen"):
        wheel_mode = "lines"

    return {
        "left_handed": left_handed,
        "double_click_ms": double_click_ms,
        "click_lock": bool(prefs.get("click_lock", False)),
        "cursor_theme_live": cursor_theme,
        "cursor_scheme_id": active_scheme,
        "cursor_size": cursor_size,
        "cursor_overrides": overrides,
        "pointer_shadow": bool(prefs.get("pointer_shadow", True)),
        "allow_theme_cursors": bool(prefs.get("allow_theme_cursors", True)),
        "speed": speed,
        "accel_profile_raw": accel_raw,
        "enhance_precision": accel_raw != "flat",
        "enhance_precision_dirty": False,
        "snap_to_default": bool(prefs.get("snap_to_default", False)),
        "show_trails": bool(prefs.get("show_trails", False)),
        "trail_length": max(2, min(7, int(prefs.get("trail_length", 5)))),
        "hide_while_typing": bool(prefs.get("hide_while_typing", True)),
        "locate_pointer": locate_pointer,
        "wheel_mode": wheel_mode,
        "wheel_lines": max(1, min(100, int(prefs.get("wheel_lines", 3)))),
        "wheel_h_chars": max(1, min(100, int(prefs.get("wheel_h_chars", 3)))),
        "natural_scroll": natural_scroll,
    }


def _apply_mouse_state(state: dict[str, Any], scheme_catalog: list[dict[str, Any]]) -> bool:
    """Persist and apply Mouse Properties draft state to GNOME GSettings + custom XCursor + JSON."""
    mouse_gs = load_gsettings_schema("org.gnome.desktop.peripherals.mouse")
    iface_gs = load_gsettings_schema("org.gnome.desktop.interface")

    if mouse_gs is not None:
        if _schema_has_key(mouse_gs, "left-handed"):
            try:
                mouse_gs.set_boolean("left-handed", bool(state["left_handed"]))
            except Exception:
                pass
        if _schema_has_key(mouse_gs, "double-click"):
            try:
                mouse_gs.set_int(
                    "double-click",
                    max(DOUBLE_CLICK_MIN_MS, min(DOUBLE_CLICK_MAX_MS, int(state["double_click_ms"]))),
                )
            except Exception:
                pass
        if _schema_has_key(mouse_gs, "speed"):
            try:
                mouse_gs.set_double("speed", max(-1.0, min(1.0, float(state["speed"]))))
            except Exception:
                pass
        if _schema_has_key(mouse_gs, "accel-profile"):
            try:
                if state.get("enhance_precision_dirty"):
                    prof = "adaptive" if state.get("enhance_precision", True) else "flat"
                else:
                    prof = str(state.get("accel_profile_raw") or "default")
                mouse_gs.set_string("accel-profile", prof)
            except Exception:
                pass
        if _schema_has_key(mouse_gs, "natural-scroll"):
            try:
                mouse_gs.set_boolean("natural-scroll", bool(state["natural_scroll"]))
            except Exception:
                pass

    # Resolve target cursor theme (materialize ~/.icons/Aero7-Custom-Cursors/ when overrides exist)
    scheme_id = str(state.get("cursor_scheme_id") or "Aero7-Cursors")
    scheme_meta = next((s for s in scheme_catalog if s["id"] == scheme_id), None)
    clean_overrides = {
        str(k): str(v)
        for k, v in (state.get("cursor_overrides") or {}).items()
        if k in CURSOR_ROLES_15_BY_ID and v and Path(str(v)).is_file()
    }
    base_theme = (
        str(scheme_meta.get("base_theme") or "Aero7-Cursors")
        if (scheme_meta is not None and scheme_meta.get("is_custom"))
        else (scheme_id if scheme_id != CUSTOM_CURSOR_THEME_ID else "Aero7-Cursors")
    )
    target_theme_id = base_theme
    if clean_overrides:
        disp = str(scheme_meta["label"]) if scheme_meta is not None else CUSTOM_CURSOR_THEME_ID
        mat = materialize_custom_cursor_theme(
            base_theme,
            clean_overrides,
            theme_name=CUSTOM_CURSOR_THEME_ID,
            display_name=disp,
            target_size=int(state.get("cursor_size", 32)),
        )
        if mat is not None:
            target_theme_id = CUSTOM_CURSOR_THEME_ID

    if iface_gs is not None:
        if _schema_has_key(iface_gs, "cursor-theme"):
            try:
                iface_gs.set_string("cursor-theme", target_theme_id)
            except Exception:
                pass
        if _schema_has_key(iface_gs, "cursor-size"):
            try:
                iface_gs.set_int("cursor-size", int(state.get("cursor_size", 32)))
            except Exception:
                pass
        if _schema_has_key(iface_gs, "locate-pointer"):
            try:
                iface_gs.set_boolean("locate-pointer", bool(state.get("locate_pointer", False)))
            except Exception:
                pass

    prefs = _load_mouse_prefs()
    prefs.update(
        {
            "version": 1,
            "click_lock": bool(state["click_lock"]),
            "pointer_shadow": bool(state["pointer_shadow"]),
            "allow_theme_cursors": bool(state["allow_theme_cursors"]),
            "snap_to_default": bool(state["snap_to_default"]),
            "show_trails": bool(state["show_trails"]),
            "trail_length": int(state["trail_length"]),
            "hide_while_typing": bool(state["hide_while_typing"]),
            "wheel_mode": str(state["wheel_mode"]),
            "wheel_lines": int(state["wheel_lines"]),
            "wheel_h_chars": int(state["wheel_h_chars"]),
            "active_cursor_scheme": scheme_id,
            "active_cursor_overrides": clean_overrides,
        }
    )
    _save_mouse_prefs(prefs)
    state["cursor_theme_live"] = target_theme_id
    return True


def _build_cursor_scheme_catalog(t: Callable[..., str]) -> tuple[list[dict[str, Any]], dict[str, dict[str, Any]]]:
    """Merge installed XCursor themes with saved user schemes from cursor-schemes.json."""
    disk_themes = discover_cursor_themes()
    disk_by_id = {th["id"]: th for th in disk_themes}
    store = _load_cursor_schemes_store()
    custom_map: dict[str, Any] = store.get("custom_schemes", {})

    catalog: list[dict[str, Any]] = []
    seen: set[str] = set()

    for th in disk_themes:
        tid = th["id"]
        if tid == CUSTOM_CURSOR_THEME_ID or tid in seen:
            continue
        seen.add(tid)
        label = (
            t("mouse.dlg.scheme_aero7_system")
            if tid == "Aero7-Cursors"
            else (f"{th['label']} ({tid})" if th["label"].lower() != tid.lower() else th["label"])
        )
        catalog.append(
            {
                "id": tid,
                "label": label,
                "is_custom": False,
                "base_theme": tid,
                "overrides": {},
            }
        )

    if not catalog:
        catalog.append(
            {
                "id": "Aero7-Cursors",
                "label": t("mouse.dlg.scheme_aero7_system"),
                "is_custom": False,
                "base_theme": "Aero7-Cursors",
                "overrides": {},
            }
        )
        seen.add("Aero7-Cursors")

    for cid, cdata in sorted(
        custom_map.items(),
        key=lambda kv: str(kv[1].get("name", kv[0])).lower(),
    ):
        if not isinstance(cdata, dict) or cid in seen:
            continue
        seen.add(cid)
        raw_ov = cdata.get("overrides") if isinstance(cdata.get("overrides"), dict) else {}
        catalog.append(
            {
                "id": cid,
                "label": str(cdata.get("name") or cid),
                "is_custom": True,
                "base_theme": str(cdata.get("base_theme") or "Aero7-Cursors"),
                "overrides": dict(raw_ov),
            }
        )

    return catalog, disk_by_id


class Aero7MousePropertiesDialog(Aero7PropertySheetDialog):
    """
    1:1 Windows 7 Ultimate Classic "Mouse Properties" (main.cpl) 4-Tab Property Sheet Dialog (M13):
      - Inherits shared M12 Aero7PropertySheetDialog (418x485px, single Close button, #F0F0F0 sheet,
        4 white-surface tabs, #003399 GroupBoxes, dirty-state OK / Cancel / Apply(A) lossless rollback)
      Tab 0: Buttons         (left-handed + diagram, double-click speed + live folder test, ClickLock)
      Tab 1: Pointers        (default tab; Scheme GroupBox + 64x64 live XCursor preview, 15 Win7 roles
                              2-col list with #3399FF selection, Shadow/Theme checkboxes + Use Default/Browse)
      Tab 2: Pointer Options (speed, enhance precision, snap to default, trails, hide typing, Ctrl locate)
      Tab 3: Wheel           (vertical lines / 1 screen, natural scroll, horizontal tilt chars)
    """

    def __init__(self, parent_win: Any, initial_tab: str | int = "pointers") -> None:
        _ensure_hw_local_css()
        _ensure_mouse_props_css()
        self._parent_win = parent_win
        self._t = _resolve_dialog_translator(parent_win)
        t = self._t

        icon_name = "input-mouse"
        try:
            display = Gdk.Display.get_default()
            if display is not None:
                it = Gtk.IconTheme.get_for_display(display)
                if it.has_icon("aero7-cp-mouse"):
                    icon_name = "aero7-cp-mouse"
        except Exception:
            pass

        super().__init__(
            parent_win if isinstance(parent_win, Gtk.Window) else None,
            title=t("mouse.dlg.title"),
            icon_name=icon_name,
            width=418,
            height=485,
            modal=True,
            resizable=False,
            white_client=False,
            close_on_escape=True,
            show_close_button=True,
            ok_label=t("mouse.dlg.ok"),
            cancel_label=t("mouse.dlg.cancel"),
            apply_label=t("mouse.dlg.apply"),
            show_apply=True,
        )
        self.add_css_class("aero7-mouse-props-dialog")

        self._syncing = False
        self._cleanup_callbacks: list[Callable[[], None]] = []

        self._applied_state: dict[str, Any] = _read_live_mouse_state()
        self._draft: dict[str, Any] = copy.deepcopy(self._applied_state)
        self._scheme_catalog, self._disk_themes_by_id = _build_cursor_scheme_catalog(t)

        # Ensure current scheme is selectable in catalog
        cur_sid = self._draft["cursor_scheme_id"]
        if cur_sid == CUSTOM_CURSOR_THEME_ID or not any(s["id"] == cur_sid for s in self._scheme_catalog):
            self._draft["cursor_scheme_id"] = self._scheme_catalog[0]["id"]
            self._applied_state["cursor_scheme_id"] = self._scheme_catalog[0]["id"]

        self._selected_role_id = CURSOR_ROLES_15[0][0]
        self._role_surfaces: dict[str, cairo.ImageSurface | None] = {}
        self._role_draw_areas: dict[str, Gtk.DrawingArea] = {}
        self._role_tag_labels: dict[str, Gtk.Label] = {}
        self._big_preview_da: Gtk.DrawingArea | None = None
        self._btn_use_default: Gtk.Button | None = None
        self._btn_del_scheme: Gtk.Button | None = None
        self._scheme_dd: Gtk.DropDown | None = None

        # Bind shared Aero7PropertySheetDialog notebook & footer buttons
        self._notebook = self.notebook
        self._btn_apply = self.btn_apply
        for btn in (self.btn_ok, self.btn_cancel, self.btn_apply):
            btn.add_css_class("mp-btn")

        # Build exactly 4 Win7 tabs (no Hardware tab)
        self.add_tab(t("mouse.dlg.tab_buttons"), self._build_buttons_tab())
        self.add_tab(t("mouse.dlg.tab_pointers"), self._build_pointers_tab())
        self.add_tab(t("mouse.dlg.tab_pointer_options"), self._build_pointer_options_tab())
        self.add_tab(t("mouse.dlg.tab_wheel"), self._build_wheel_tab())

        self.select_tab(initial_tab)
        self.connect("destroy", self._on_dialog_destroy)

    def select_tab(self, tab_key: str | int) -> None:
        raw = (str(tab_key) if tab_key is not None else "pointers").strip().lower()
        if raw in ("0", "1", "2", "3"):
            idx = int(raw)
        else:
            idx = _MOUSE_PROPS_TAB_INDEX.get(raw, 1)
        self.notebook.set_current_page(idx)

    def _mark_dirty(self) -> None:
        if self._syncing:
            return
        self.set_dirty(True)

    def _make_groupbox(self, title: str) -> tuple[Gtk.Box, Gtk.Box]:
        return self.make_groupbox(title)

    # ------------------------------------------------------------------
    # Tab 0: Buttons (鼠标键)
    # ------------------------------------------------------------------

    def _build_buttons_tab(self) -> Gtk.Box:
        t = self._t
        page = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8)
        page.add_css_class("mp-tab-body")

        # Group 1: Button configuration
        g1_wrap, g1 = self._make_groupbox(t("mouse.dlg.grp_btn_cfg"))
        g1_row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=12)
        g1_left = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=6)
        g1_left.set_hexpand(True)

        lh_chk = Gtk.CheckButton(label=t("mouse.dlg.switch_buttons"))
        lh_chk.set_active(bool(self._draft["left_handed"]))
        g1_left.append(lh_chk)

        lh_desc = Gtk.Label(label=t("mouse.dlg.switch_buttons_desc"), xalign=0.0)
        lh_desc.add_css_class("mp-desc")
        lh_desc.set_wrap(True)
        lh_desc.set_margin_start(22)
        g1_left.append(lh_desc)
        g1_row.append(g1_left)

        def _toggle_left_handed_from_diagram() -> None:
            lh_chk.set_active(not lh_chk.get_active())

        mouse_da = make_mouse_diagram_widget(
            lambda: bool(self._draft["left_handed"]),
            on_toggle=_toggle_left_handed_from_diagram,
        )
        g1_row.append(mouse_da)
        g1.append(g1_row)
        page.append(g1_wrap)

        def _on_lh_toggled(chk: Gtk.CheckButton) -> None:
            self._draft["left_handed"] = chk.get_active()
            mouse_da.queue_draw()
            self._mark_dirty()

        lh_chk.connect("toggled", _on_lh_toggled)

        # Group 2: Double-click speed + interactive Win7 folder animation
        g2_wrap, g2 = self._make_groupbox(t("mouse.dlg.grp_dblclick"))
        dc_desc = Gtk.Label(label=t("mouse.dlg.dblclick_desc"), xalign=0.0)
        dc_desc.add_css_class("mp-desc")
        dc_desc.set_wrap(True)
        g2.append(dc_desc)

        dc_row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=14)
        dc_left = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=4)
        dc_left.set_hexpand(True)
        dc_left.set_valign(Gtk.Align.CENTER)

        dc_hdr = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
        dc_lbl = Gtk.Label(label=t("mouse.dlg.dblclick_speed"), xalign=0.0)
        dc_lbl.add_css_class("mp-desc")
        dc_lbl.set_hexpand(True)
        dc_hdr.append(dc_lbl)
        dc_ms_lbl = Gtk.Label(label=f"{self._draft['double_click_ms']} ms", xalign=1.0)
        dc_ms_lbl.add_css_class("mp-hint")
        dc_hdr.append(dc_ms_lbl)
        dc_left.append(dc_hdr)

        dc_sc_row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=6)
        slow_l = Gtk.Label(label=t("mouse.slow"))
        slow_l.add_css_class("mp-desc")
        dc_sc_row.append(slow_l)

        dc_sc = Gtk.Scale.new_with_range(Gtk.Orientation.HORIZONTAL, 0.0, 10.0, 1.0)
        dc_sc.add_css_class("aero7-win7-scale")
        dc_sc.set_draw_value(False)
        dc_sc.set_digits(0)
        dc_sc.set_hexpand(True)
        for mk in range(0, 11, 2):
            dc_sc.add_mark(float(mk), Gtk.PositionType.BOTTOM, None)
        dc_sc.set_value(double_click_ms_to_slider(int(self._draft["double_click_ms"])))
        dc_sc_row.append(dc_sc)

        fast_l = Gtk.Label(label=t("mouse.fast"))
        fast_l.add_css_class("mp-desc")
        dc_sc_row.append(fast_l)
        dc_left.append(dc_sc_row)
        dc_row.append(dc_left)

        folder_frame = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=0)
        folder_frame.add_css_class("mp-dblclick-frame")
        folder_frame.set_valign(Gtk.Align.CENTER)
        folder_da, cancel_folder_timer = _make_folder_dblclick_widget(
            lambda: int(self._draft["double_click_ms"])
        )
        self._cleanup_callbacks.append(cancel_folder_timer)
        folder_frame.append(folder_da)
        dc_row.append(folder_frame)
        g2.append(dc_row)
        page.append(g2_wrap)

        def _on_dc_changed(sc: Gtk.Scale) -> None:
            ms = slider_to_double_click_ms(sc.get_value())
            self._draft["double_click_ms"] = ms
            dc_ms_lbl.set_text(f"{ms} ms")
            self._mark_dirty()

        dc_sc.connect("value-changed", _on_dc_changed)

        # Group 3: ClickLock
        g3_wrap, g3 = self._make_groupbox(t("mouse.dlg.grp_clicklock"))
        cl_chk = Gtk.CheckButton(label=t("mouse.dlg.clicklock"))
        cl_chk.set_active(bool(self._draft["click_lock"]))
        g3.append(cl_chk)

        cl_desc = Gtk.Label(label=t("mouse.dlg.clicklock_desc"), xalign=0.0)
        cl_desc.add_css_class("mp-desc")
        cl_desc.set_wrap(True)
        cl_desc.set_margin_start(22)
        g3.append(cl_desc)
        page.append(g3_wrap)

        def _on_cl_toggled(chk: Gtk.CheckButton) -> None:
            self._draft["click_lock"] = chk.get_active()
            self._mark_dirty()

        cl_chk.connect("toggled", _on_cl_toggled)
        return page

    # ------------------------------------------------------------------
    # Tab 1: Pointers (指针 — Default Entry Tab, 15 Win7 Roles)
    # ------------------------------------------------------------------

    def _current_scheme_meta(self) -> dict[str, Any]:
        sid = self._draft["cursor_scheme_id"]
        for sc in self._scheme_catalog:
            if sc["id"] == sid:
                return sc
        return self._scheme_catalog[0]

    def _reload_pointer_surfaces(self) -> None:
        meta = self._current_scheme_meta()
        base_theme = str(meta.get("base_theme") or "Aero7-Cursors")
        overrides: dict[str, str] = self._draft.get("cursor_overrides") or {}
        sz = max(24, min(48, int(self._draft.get("cursor_size", 32))))
        self._role_surfaces.clear()
        for role_id, _lkey, _canonical, aliases, _css_cur in CURSOR_ROLES_15:
            ov_path = overrides.get(role_id)
            surf: cairo.ImageSurface | None = None
            if ov_path:
                surf = _load_cursor_file_surface(Path(ov_path), sz)
            if surf is None:
                surf = _resolve_cursor_surface(self._disk_themes_by_id, base_theme, aliases, sz)
            self._role_surfaces[role_id] = surf
            da = self._role_draw_areas.get(role_id)
            if da is not None:
                da.queue_draw()
            tag_lbl = self._role_tag_labels.get(role_id)
            if tag_lbl is not None:
                tag_lbl.set_text(Path(ov_path).name if ov_path else "")
                tag_lbl.set_visible(bool(ov_path))
        if self._big_preview_da is not None:
            role_meta = CURSOR_ROLES_15_BY_ID.get(self._selected_role_id)
            if role_meta is not None:
                self._big_preview_da.set_cursor_from_name(role_meta[4])
            self._big_preview_da.queue_draw()
        self._refresh_pointers_buttons()

    def _refresh_pointers_buttons(self) -> None:
        if self._btn_use_default is not None:
            overrides = self._draft.get("cursor_overrides") or {}
            self._btn_use_default.set_sensitive(bool(overrides.get(self._selected_role_id)))
        if self._btn_del_scheme is not None:
            meta = self._current_scheme_meta()
            self._btn_del_scheme.set_sensitive(bool(meta.get("is_custom")))

    def _rebuild_scheme_dropdown_model(self) -> None:
        if self._scheme_dd is None:
            return
        prev = self._syncing
        self._syncing = True
        try:
            labels = [str(sc["label"]) for sc in self._scheme_catalog]
            model = Gtk.StringList.new(labels)
            self._scheme_dd.set_model(model)
            ids = [sc["id"] for sc in self._scheme_catalog]
            sid = self._draft["cursor_scheme_id"]
            self._scheme_dd.set_selected(ids.index(sid) if sid in ids else 0)
        finally:
            self._syncing = prev

    def _build_pointers_tab(self) -> Gtk.Box:
        t = self._t
        page = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=7)
        page.add_css_class("mp-tab-body")

        # Top row: Scheme(S) GroupBox (left) + 64x64px White Sunken Live XCursor Preview Frame (right)
        top_row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
        sch_wrap, sch_box = self._make_groupbox(t("mouse.dlg.grp_scheme"))
        sch_wrap.set_hexpand(True)

        sch_dd = Gtk.DropDown.new_from_strings([str(sc["label"]) for sc in self._scheme_catalog])
        sch_dd.add_css_class("mp-dropdown")
        sch_dd.set_hexpand(True)
        ids = [sc["id"] for sc in self._scheme_catalog]
        cur_sid = self._draft["cursor_scheme_id"]
        sch_dd.set_selected(ids.index(cur_sid) if cur_sid in ids else 0)
        sch_box.append(sch_dd)
        self._scheme_dd = sch_dd

        sch_btn_row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=6)
        sch_btn_row.set_halign(Gtk.Align.END)
        btn_save_as = Gtk.Button(label=t("mouse.dlg.btn_save_as"))
        btn_save_as.add_css_class("aero7-win7-btn")
        btn_save_as.add_css_class("mp-btn")
        sch_btn_row.append(btn_save_as)

        btn_del = Gtk.Button(label=t("mouse.dlg.btn_delete"))
        btn_del.add_css_class("aero7-win7-btn")
        btn_del.add_css_class("mp-btn")
        sch_btn_row.append(btn_del)
        self._btn_del_scheme = btn_del
        sch_box.append(sch_btn_row)
        top_row.append(sch_wrap)

        # Right-side 64x64px white sunken preview box for the currently selected XCursor role
        prev_wrap = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=0)
        prev_wrap.set_valign(Gtk.Align.END)
        prev_frame = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=0)
        prev_frame.add_css_class("mp-preview-frame")
        prev_frame.set_size_request(64, 64)
        big_da = Gtk.DrawingArea()
        big_da.set_content_width(60)
        big_da.set_content_height(60)
        self._big_preview_da = big_da

        def _draw_big(_a: Gtk.DrawingArea, cr: cairo.Context, w: int, h: int) -> None:
            cr.set_source_rgb(1.0, 1.0, 1.0)
            cr.rectangle(0, 0, w, h)
            cr.fill()
            rid = self._selected_role_id
            surf = self._role_surfaces.get(rid)
            target_px = 42.0
            if surf is not None:
                sw = float(max(1, surf.get_width()))
                sh = float(max(1, surf.get_height()))
                scale = target_px / max(sw, sh)
                dw = sw * scale
                dh = sh * scale
                cr.save()
                cr.translate((w - dw) / 2.0, (h - dh) / 2.0)
                cr.scale(scale, scale)
                cr.set_source_surface(surf, 0, 0)
                cr.paint()
                cr.restore()
            else:
                _draw_fallback_cursor_vector(cr, rid, w / 2.0, h / 2.0, 38.0)

        big_da.set_draw_func(_draw_big)
        prev_frame.append(big_da)
        prev_wrap.append(prev_frame)
        top_row.append(prev_wrap)
        page.append(top_row)

        # Middle section: Customize 15 pointer roles scrollable list
        cust_lbl = Gtk.Label(label=t("mouse.dlg.customize_label"), xalign=0.0)
        cust_lbl.add_css_class("mp-desc")
        page.append(cust_lbl)

        list_scroll = Gtk.ScrolledWindow()
        list_scroll.add_css_class("cp-win7-sunken-list")
        list_scroll.add_css_class("mp-list-scroll")
        list_scroll.set_policy(Gtk.PolicyType.NEVER, Gtk.PolicyType.AUTOMATIC)
        list_scroll.set_vexpand(True)
        list_scroll.set_min_content_height(168)
        page.append(list_scroll)

        role_list = Gtk.ListBox()
        role_list.add_css_class("mp-role-list")
        role_list.set_selection_mode(Gtk.SelectionMode.SINGLE)
        list_scroll.set_child(role_list)

        for idx_r, (role_id, lkey, _canonical, _aliases, _css_cur) in enumerate(CURSOR_ROLES_15):
            lrow = Gtk.ListBoxRow()
            lrow._role_id = role_id  # type: ignore[attr-defined]
            hbox = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
            hbox.set_hexpand(True)

            name_lbl = Gtk.Label(label=t(lkey), xalign=0.0)
            name_lbl.set_hexpand(True)
            name_lbl.set_ellipsize(Pango.EllipsizeMode.END)
            hbox.append(name_lbl)

            tag_lbl = Gtk.Label(label="", xalign=1.0)
            tag_lbl.add_css_class("mp-hint")
            tag_lbl.set_ellipsize(Pango.EllipsizeMode.MIDDLE)
            tag_lbl.set_max_width_chars(14)
            tag_lbl.set_visible(False)
            hbox.append(tag_lbl)
            self._role_tag_labels[role_id] = tag_lbl

            rda = Gtk.DrawingArea()
            rda.set_content_width(24)
            rda.set_content_height(21)
            rda.set_valign(Gtk.Align.CENTER)

            def _draw_row_cur(
                _a: Gtk.DrawingArea,
                cr: cairo.Context,
                w: int,
                h: int,
                rid: str = role_id,
            ) -> None:
                surf = self._role_surfaces.get(rid)
                target_px = 19.0
                if surf is not None:
                    sw = float(max(1, surf.get_width()))
                    sh = float(max(1, surf.get_height()))
                    scale = target_px / max(sw, sh)
                    dw = sw * scale
                    dh = sh * scale
                    cr.save()
                    cr.translate((w - dw) / 2.0, (h - dh) / 2.0)
                    cr.scale(scale, scale)
                    cr.set_source_surface(surf, 0, 0)
                    cr.paint()
                    cr.restore()
                else:
                    _draw_fallback_cursor_vector(cr, rid, w / 2.0, h / 2.0, 19.0)

            rda.set_draw_func(_draw_row_cur)
            hbox.append(rda)
            self._role_draw_areas[role_id] = rda

            lrow.set_child(hbox)
            role_list.append(lrow)
            if idx_r == 0:
                role_list.select_row(lrow)

        # Bottom controls matching Win7 main.cpl:
        # Row 1: [x] Enable pointer shadow(E) on left + [Use Default(F)] [Browse(B)...] on right
        # Row 2: [x] Allow themes to change mouse pointers(L) full-width below
        bot_wrap = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=4)
        bot_row1 = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=6)

        shadow_chk = Gtk.CheckButton(label=t("mouse.dlg.enable_shadow"))
        shadow_chk.set_active(bool(self._draft["pointer_shadow"]))
        shadow_chk.set_hexpand(True)
        shadow_chk.set_valign(Gtk.Align.CENTER)
        bot_row1.append(shadow_chk)

        btn_default = Gtk.Button(label=t("mouse.dlg.btn_use_default"))
        btn_default.add_css_class("aero7-win7-btn")
        btn_default.add_css_class("mp-btn")
        bot_row1.append(btn_default)
        self._btn_use_default = btn_default

        btn_browse = Gtk.Button(label=t("mouse.dlg.btn_browse"))
        btn_browse.add_css_class("aero7-win7-btn")
        btn_browse.add_css_class("mp-btn")
        bot_row1.append(btn_browse)
        bot_wrap.append(bot_row1)

        allow_theme_chk = Gtk.CheckButton(label=t("mouse.dlg.allow_theme_cursors"))
        allow_theme_chk.set_active(bool(self._draft["allow_theme_cursors"]))
        bot_wrap.append(allow_theme_chk)
        page.append(bot_wrap)

        # Handlers
        def _on_scheme_dd(drop: Gtk.DropDown, _pspec: Any) -> None:
            if self._syncing:
                return
            idx = drop.get_selected()
            if 0 <= idx < len(self._scheme_catalog):
                sc = self._scheme_catalog[idx]
                self._draft["cursor_scheme_id"] = sc["id"]
                self._draft["cursor_overrides"] = dict(sc.get("overrides") or {})
                self._reload_pointer_surfaces()
                self._mark_dirty()

        sch_dd.connect("notify::selected", _on_scheme_dd)

        def _on_role_selected(_lb: Gtk.ListBox, row: Gtk.ListBoxRow | None) -> None:
            if row is not None and hasattr(row, "_role_id"):
                self._selected_role_id = str(row._role_id)
                if self._big_preview_da is not None:
                    rm = CURSOR_ROLES_15_BY_ID.get(self._selected_role_id)
                    if rm is not None:
                        self._big_preview_da.set_cursor_from_name(rm[4])
                    self._big_preview_da.queue_draw()
                self._refresh_pointers_buttons()

        role_list.connect("row-selected", _on_role_selected)

        def _open_cursor_browse(*_args: Any) -> None:
            rid = self._selected_role_id
            fd = Gtk.FileDialog()
            fd.set_title(t("mouse.dlg.browse_title"))
            fd.set_modal(True)
            try:
                filters = Gio.ListStore.new(Gtk.FileFilter)
                f_cur = Gtk.FileFilter()
                f_cur.set_name(t("mouse.dlg.browse_filter_cursors"))
                for pat in ("*.cur", "*.CUR", "*.png", "*.PNG", "*.ico", "*.ICO", "*"):
                    f_cur.add_pattern(pat)
                filters.append(f_cur)
                fd.set_filters(filters)
                fd.set_default_filter(f_cur)
                init_dir = Path.home() / ".local" / "share" / "icons" / "Aero7-Cursors" / "cursors"
                if init_dir.is_dir():
                    fd.set_initial_folder(Gio.File.new_for_path(str(init_dir)))
            except Exception:
                pass

            def _done(dialog: Gtk.FileDialog, res: Gio.AsyncResult) -> None:
                try:
                    gf = dialog.open_finish(res)
                except Exception:
                    return
                if gf is None or not gf.get_path():
                    return
                chosen = Path(gf.get_path())
                if not chosen.is_file():
                    return
                surf = _load_cursor_file_surface(chosen, int(self._draft.get("cursor_size", 32)))
                if surf is None:
                    show_aero7_info_dialog(
                        self,
                        title=t("mouse.dlg.title"),
                        message=t("mouse.dlg.browse_invalid", name=chosen.name),
                        icon_name="dialog-warning",
                        ok_label=t("mouse.dlg.ok"),
                    )
                    return
                self._draft.setdefault("cursor_overrides", {})[rid] = str(chosen)
                self._reload_pointer_surfaces()
                self._mark_dirty()

            fd.open(self, None, _done)

        role_list.connect("row-activated", lambda _lb, _row: _open_cursor_browse())
        btn_browse.connect("clicked", _open_cursor_browse)

        def _on_use_default(_b: Gtk.Button) -> None:
            rid = self._selected_role_id
            ov = self._draft.get("cursor_overrides") or {}
            if rid in ov:
                ov.pop(rid, None)
                self._reload_pointer_surfaces()
                self._mark_dirty()

        btn_default.connect("clicked", _on_use_default)

        def _on_save_scheme(_b: Gtk.Button) -> None:
            cur_meta = self._current_scheme_meta()
            default_nm = cur_meta["label"] if cur_meta.get("is_custom") else t("mouse.dlg.save_default_name")

            def _do_save(new_name: str) -> None:
                store = _load_cursor_schemes_store()
                cmap: dict[str, Any] = store.setdefault("custom_schemes", {})
                existing_id: str | None = None
                for cid, cdata in cmap.items():
                    if isinstance(cdata, dict) and str(cdata.get("name", "")).strip().lower() == new_name.lower():
                        existing_id = cid
                        break
                cid = existing_id or _sanitize_scheme_id(
                    new_name,
                    "Aero7-Cursors-",
                    existing=set(cmap.keys()) | set(self._disk_themes_by_id.keys()),
                )
                base_th = str(cur_meta.get("base_theme") or "Aero7-Cursors")
                cmap[cid] = {
                    "id": cid,
                    "name": new_name,
                    "base_theme": base_th,
                    "overrides": dict(self._draft.get("cursor_overrides") or {}),
                }
                _save_cursor_schemes_store(store)
                self._scheme_catalog, self._disk_themes_by_id = _build_cursor_scheme_catalog(t)
                self._draft["cursor_scheme_id"] = cid
                self._rebuild_scheme_dropdown_model()
                self._reload_pointer_surfaces()
                self._mark_dirty()

            show_aero7_prompt_dialog(
                self,
                title=t("mouse.dlg.save_scheme_title"),
                default_text=default_nm,
                on_ok=_do_save,
                prompt_label=t("mouse.dlg.save_scheme_prompt"),
                icon_name="input-mouse",
                ok_label=t("mouse.dlg.ok"),
                cancel_label=t("mouse.dlg.cancel"),
                select_stem=False,
            )

        btn_save_as.connect("clicked", _on_save_scheme)

        def _on_del_scheme(_b: Gtk.Button) -> None:
            meta = self._current_scheme_meta()
            if not meta.get("is_custom"):
                return
            cid = meta["id"]

            def _confirmed() -> None:
                store = _load_cursor_schemes_store()
                store.get("custom_schemes", {}).pop(cid, None)
                _save_cursor_schemes_store(store)
                self._scheme_catalog, self._disk_themes_by_id = _build_cursor_scheme_catalog(t)
                self._draft["cursor_scheme_id"] = self._scheme_catalog[0]["id"]
                self._draft["cursor_overrides"] = {}
                self._rebuild_scheme_dropdown_model()
                self._reload_pointer_surfaces()
                self._mark_dirty()

            show_aero7_confirm_dialog(
                self,
                title=t("mouse.dlg.del_scheme_title"),
                message=t("mouse.dlg.del_scheme_msg", name=meta["label"]),
                on_confirm=_confirmed,
                confirm_label=t("snd.btn_delete_plain"),
                cancel_label=t("mouse.dlg.cancel"),
                icon_name="dialog-warning",
                default_cancel=True,
            )

        btn_del.connect("clicked", _on_del_scheme)

        def _on_shadow(chk: Gtk.CheckButton) -> None:
            self._draft["pointer_shadow"] = chk.get_active()
            self._mark_dirty()

        shadow_chk.connect("toggled", _on_shadow)

        def _on_allow_theme(chk: Gtk.CheckButton) -> None:
            self._draft["allow_theme_cursors"] = chk.get_active()
            self._mark_dirty()

        allow_theme_chk.connect("toggled", _on_allow_theme)

        self._reload_pointer_surfaces()
        return page

    # ------------------------------------------------------------------
    # Tab 2: Pointer Options (指针选项)
    # ------------------------------------------------------------------

    def _build_pointer_options_tab(self) -> Gtk.Box:
        t = self._t
        page = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8)
        page.add_css_class("mp-tab-body")

        # Group 1: Motion
        g1_wrap, g1 = self._make_groupbox(t("mouse.dlg.grp_motion"))
        m_row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=10)
        m_row.append(_make_mp_option_icon("motion"))

        m_col = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=6)
        m_col.set_hexpand(True)
        m_lbl = Gtk.Label(label=t("mouse.dlg.select_speed"), xalign=0.0)
        m_lbl.add_css_class("mp-desc")
        m_col.append(m_lbl)

        sp_row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=6)
        s_slow = Gtk.Label(label=t("mouse.slow"))
        s_slow.add_css_class("mp-desc")
        sp_row.append(s_slow)

        sp_sc = Gtk.Scale.new_with_range(Gtk.Orientation.HORIZONTAL, -1.0, 1.0, 0.05)
        sp_sc.add_css_class("aero7-win7-scale")
        sp_sc.set_draw_value(False)
        sp_sc.set_digits(2)
        sp_sc.set_hexpand(True)
        for mk in (-1.0, -0.5, 0.0, 0.5, 1.0):
            sp_sc.add_mark(mk, Gtk.PositionType.BOTTOM, None)
        sp_sc.set_value(float(self._draft["speed"]))
        sp_row.append(sp_sc)

        s_fast = Gtk.Label(label=t("mouse.fast"))
        s_fast.add_css_class("mp-desc")
        sp_row.append(s_fast)
        m_col.append(sp_row)

        enh_chk = Gtk.CheckButton(label=t("mouse.dlg.enhance_precision"))
        enh_chk.set_active(bool(self._draft["enhance_precision"]))
        m_col.append(enh_chk)
        m_row.append(m_col)
        g1.append(m_row)
        page.append(g1_wrap)

        def _on_sp(sc: Gtk.Scale) -> None:
            self._draft["speed"] = round(sc.get_value(), 2)
            self._mark_dirty()

        sp_sc.connect("value-changed", _on_sp)

        def _on_enh(chk: Gtk.CheckButton) -> None:
            self._draft["enhance_precision"] = chk.get_active()
            self._draft["enhance_precision_dirty"] = True
            self._mark_dirty()

        enh_chk.connect("toggled", _on_enh)

        # Group 2: Snap To
        g2_wrap, g2 = self._make_groupbox(t("mouse.dlg.grp_snap_to"))
        snap_row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=10)
        snap_row.append(_make_mp_option_icon("snap"))
        snap_chk = Gtk.CheckButton(label=t("mouse.dlg.snap_to_default"))
        snap_chk.set_active(bool(self._draft["snap_to_default"]))
        snap_chk.set_valign(Gtk.Align.CENTER)
        snap_row.append(snap_chk)
        g2.append(snap_row)
        page.append(g2_wrap)

        def _on_snap(chk: Gtk.CheckButton) -> None:
            self._draft["snap_to_default"] = chk.get_active()
            self._mark_dirty()

        snap_chk.connect("toggled", _on_snap)

        # Group 3: Visibility
        g3_wrap, g3 = self._make_groupbox(t("mouse.dlg.grp_visibility"))

        # Row A: Pointer trails + Short..Long scale
        tr_row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=10)
        tr_row.append(_make_mp_option_icon("trails"))
        tr_col = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=4)
        tr_col.set_hexpand(True)
        tr_chk = Gtk.CheckButton(label=t("mouse.dlg.display_trails"))
        tr_chk.set_active(bool(self._draft["show_trails"]))
        tr_col.append(tr_chk)

        tr_sc_row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=6)
        tr_sc_row.set_margin_start(22)
        tr_short = Gtk.Label(label=t("mouse.dlg.short"))
        tr_short.add_css_class("mp-desc")
        tr_sc_row.append(tr_short)

        tr_sc = Gtk.Scale.new_with_range(Gtk.Orientation.HORIZONTAL, 2.0, 7.0, 1.0)
        tr_sc.add_css_class("aero7-win7-scale")
        tr_sc.set_draw_value(False)
        tr_sc.set_digits(0)
        tr_sc.set_hexpand(True)
        for mk in (2.0, 3.0, 4.0, 5.0, 6.0, 7.0):
            tr_sc.add_mark(mk, Gtk.PositionType.BOTTOM, None)
        tr_sc.set_value(float(self._draft["trail_length"]))
        tr_sc.set_sensitive(bool(self._draft["show_trails"]))
        tr_sc_row.append(tr_sc)

        tr_long = Gtk.Label(label=t("mouse.dlg.long"))
        tr_long.add_css_class("mp-desc")
        tr_sc_row.append(tr_long)
        tr_col.append(tr_sc_row)
        tr_row.append(tr_col)
        g3.append(tr_row)

        def _on_tr_chk(chk: Gtk.CheckButton) -> None:
            active = chk.get_active()
            self._draft["show_trails"] = active
            tr_sc.set_sensitive(active)
            self._mark_dirty()

        tr_chk.connect("toggled", _on_tr_chk)

        def _on_tr_sc(sc: Gtk.Scale) -> None:
            self._draft["trail_length"] = int(round(sc.get_value()))
            self._mark_dirty()

        tr_sc.connect("value-changed", _on_tr_sc)

        # Row B: Hide pointer while typing
        ht_row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=10)
        ht_row.append(_make_mp_option_icon("typing"))
        ht_chk = Gtk.CheckButton(label=t("mouse.dlg.hide_typing"))
        ht_chk.set_active(bool(self._draft["hide_while_typing"]))
        ht_chk.set_valign(Gtk.Align.CENTER)
        ht_row.append(ht_chk)
        g3.append(ht_row)

        def _on_ht(chk: Gtk.CheckButton) -> None:
            self._draft["hide_while_typing"] = chk.get_active()
            self._mark_dirty()

        ht_chk.connect("toggled", _on_ht)

        # Row C: Show location of pointer when I press the CTRL key (real GNOME locate-pointer!)
        ctrl_row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=10)
        ctrl_row.append(_make_mp_option_icon("ctrl"))
        ctrl_chk = Gtk.CheckButton(label=t("mouse.dlg.locate_pointer"))
        ctrl_chk.set_active(bool(self._draft["locate_pointer"]))
        ctrl_chk.set_valign(Gtk.Align.CENTER)
        ctrl_row.append(ctrl_chk)
        g3.append(ctrl_row)

        def _on_ctrl(chk: Gtk.CheckButton) -> None:
            self._draft["locate_pointer"] = chk.get_active()
            self._mark_dirty()

        ctrl_chk.connect("toggled", _on_ctrl)
        page.append(g3_wrap)
        return page

    # ------------------------------------------------------------------
    # Tab 3: Wheel (滑轮)
    # ------------------------------------------------------------------

    def _build_wheel_tab(self) -> Gtk.Box:
        t = self._t
        page = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=9)
        page.add_css_class("mp-tab-body")

        # Group 1: Vertical Scrolling
        g1_wrap, g1 = self._make_groupbox(t("mouse.dlg.grp_vscroll"))
        v_top = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=10)
        v_top.append(_make_mp_option_icon("wheel_v"))
        v_desc = Gtk.Label(label=t("mouse.dlg.vscroll_desc"), xalign=0.0)
        v_desc.add_css_class("mp-desc")
        v_desc.set_wrap(True)
        v_desc.set_valign(Gtk.Align.CENTER)
        v_top.append(v_desc)
        g1.append(v_top)

        rb_lines = Gtk.CheckButton(label=t("mouse.dlg.vscroll_lines"))
        rb_lines.add_css_class("hw-win7-radio")
        rb_screen = Gtk.CheckButton(label=t("mouse.dlg.vscroll_screen"))
        rb_screen.add_css_class("hw-win7-radio")
        rb_screen.set_group(rb_lines)

        is_lines = self._draft["wheel_mode"] != "screen"
        rb_lines.set_active(is_lines)
        rb_screen.set_active(not is_lines)
        g1.append(rb_lines)

        spin_row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
        spin_row.set_margin_start(24)
        v_adj = Gtk.Adjustment(
            value=float(self._draft["wheel_lines"]),
            lower=1.0,
            upper=100.0,
            step_increment=1.0,
            page_increment=5.0,
        )
        v_spin = Gtk.SpinButton(adjustment=v_adj, climb_rate=1.0, digits=0)
        v_spin.add_css_class("mp-spin")
        v_spin.set_numeric(True)
        v_spin.set_width_chars(5)
        v_spin.set_sensitive(is_lines)
        spin_row.append(v_spin)
        g1.append(spin_row)

        g1.append(rb_screen)

        nat_chk = Gtk.CheckButton(label=t("mouse.natural_scroll"))
        nat_chk.set_active(bool(self._draft["natural_scroll"]))
        nat_chk.set_margin_top(6)
        g1.append(nat_chk)
        page.append(g1_wrap)

        def _on_vmode(_rb: Gtk.CheckButton) -> None:
            use_lines = rb_lines.get_active()
            self._draft["wheel_mode"] = "lines" if use_lines else "screen"
            v_spin.set_sensitive(use_lines)
            self._mark_dirty()

        rb_lines.connect("toggled", _on_vmode)
        rb_screen.connect("toggled", _on_vmode)

        def _on_vlines(sp: Gtk.SpinButton) -> None:
            self._draft["wheel_lines"] = max(1, min(100, sp.get_value_as_int()))
            self._mark_dirty()

        v_spin.connect("value-changed", _on_vlines)

        def _on_nat(chk: Gtk.CheckButton) -> None:
            self._draft["natural_scroll"] = chk.get_active()
            self._mark_dirty()

        nat_chk.connect("toggled", _on_nat)

        # Group 2: Horizontal Scrolling (Tilt Wheel)
        g2_wrap, g2 = self._make_groupbox(t("mouse.dlg.grp_hscroll"))
        h_top = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=10)
        h_top.append(_make_mp_option_icon("wheel_h"))
        h_desc = Gtk.Label(label=t("mouse.dlg.hscroll_desc"), xalign=0.0)
        h_desc.add_css_class("mp-desc")
        h_desc.set_wrap(True)
        h_desc.set_valign(Gtk.Align.CENTER)
        h_top.append(h_desc)
        g2.append(h_top)

        h_spin_row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
        h_spin_row.set_margin_start(48)
        h_adj = Gtk.Adjustment(
            value=float(self._draft["wheel_h_chars"]),
            lower=1.0,
            upper=100.0,
            step_increment=1.0,
            page_increment=5.0,
        )
        h_spin = Gtk.SpinButton(adjustment=h_adj, climb_rate=1.0, digits=0)
        h_spin.add_css_class("mp-spin")
        h_spin.set_numeric(True)
        h_spin.set_width_chars(5)
        h_spin_row.append(h_spin)
        g2.append(h_spin_row)
        page.append(g2_wrap)

        def _on_hchars(sp: Gtk.SpinButton) -> None:
            self._draft["wheel_h_chars"] = max(1, min(100, sp.get_value_as_int()))
            self._mark_dirty()

        h_spin.connect("value-changed", _on_hchars)
        return page

    # ------------------------------------------------------------------
    # OK / Cancel (Lossless Rollback) / Apply (Live Write Without Closing)
    # ------------------------------------------------------------------

    def _apply_current_draft(self) -> None:
        _apply_mouse_state(self._draft, self._scheme_catalog)
        self._applied_state = copy.deepcopy(self._draft)
        self.set_dirty(False)
        # Sync parent embedded Mouse page live if open
        pw = self._parent_win
        if pw is not None:
            try:
                if getattr(pw, "current_page", "") == "mouse" and "mouse" in getattr(pw, "_page_containers", {}):
                    rebuild_mouse_page(pw)
                if callable(getattr(pw, "_show_notice", None)):
                    pw._show_notice(self._t("mouse.dlg.notice_applied"))
            except Exception:
                pass

    def on_apply_changes(self) -> bool:
        self._apply_current_draft()
        return True

    def _handle_cancel(self) -> None:
        # Discard all unapplied modifications cleanly without touching persisted state
        self._draft = copy.deepcopy(self._applied_state)
        self.set_dirty(False)
        super()._handle_cancel()

    def _on_apply(self) -> None:
        self._handle_apply()

    def _on_ok(self) -> None:
        self._handle_ok()

    def _on_cancel(self) -> None:
        self._handle_cancel()

    def _on_dialog_destroy(self, *_args: Any) -> None:
        for cb in list(self._cleanup_callbacks):
            try:
                cb()
            except Exception:
                pass
        self._cleanup_callbacks.clear()
        if self._parent_win is not None and getattr(self._parent_win, "_mouse_props_dlg", None) is self:
            self._parent_win._mouse_props_dlg = None


def open_mouse_properties_dialog(parent_win: Any, initial_tab: str | int = "pointers") -> None:
    """
    Frozen cross-track contract (M13 -> Personalization "Change mouse pointers" & Mouse sub-page).
    Open the 1:1 Windows 7 Classic 4-tab "Mouse Properties" modal dialog (Aero7PropertySheetDialog).
    Supported initial_tab values: "buttons" | "pointers" | "pointer_options" | "wheel" (or 0..3).
    """
    if parent_win is not None:
        existing = getattr(parent_win, "_mouse_props_dlg", None)
        if existing is not None:
            try:
                if existing.get_visible():
                    existing.select_tab(initial_tab)
                    existing.present()
                    return
            except Exception:
                parent_win._mouse_props_dlg = None

    dlg = Aero7MousePropertiesDialog(parent_win, initial_tab=initial_tab)
    if parent_win is not None:
        parent_win._mouse_props_dlg = dlg
    dlg.present()


def rebuild_mouse_page(win: Any) -> None:
    _ensure_hw_local_css()
    container = win._page_containers["mouse"]
    _clear_box(container)
    t = win.i18n.t

    mouse_gs = load_gsettings_schema("org.gnome.desktop.peripherals.mouse")
    iface_gs = load_gsettings_schema("org.gnome.desktop.interface")
    cursor_themes = discover_cursor_themes()

    shell, pane = win._make_subpage_shell(
        "mouse",
        primary_links=[
            (t("app.mouse"), lambda: None, True),
            (t("mouse.open_classic_dialog"), lambda: open_mouse_properties_dialog(win, "buttons"), False),
            (t("mouse.open_pointers_link"), lambda: open_mouse_properties_dialog(win, "pointers"), False),
            (t("app.sound"), lambda: win.navigate("sound"), False),
            (t("app.display"), lambda: win.navigate("display"), False),
            (t("mouse.btn_gnome"), lambda: win._dispatch_action(("gcc", "mouse")), False),
        ],
        see_also_links=[
            (t("app.personalization"), lambda: win.navigate("personalization")),
            (t("app.system"), lambda: win.navigate("system")),
            (t("cat.ease"), lambda: win._dispatch_action(("gcc", "universal-access"))),
        ],
    )
    container.append(shell)

    title = Gtk.Label(label=t("mouse.title"), xalign=0.0)
    title.add_css_class("cp-page-title")
    pane.append(title)

    sub = Gtk.Label(label=t("mouse.subtitle"), xalign=0.0)
    sub.add_css_class("cp-page-subtitle")
    sub.set_wrap(True)
    pane.append(sub)

    has_mgs = mouse_gs is not None
    if not has_mgs:
        warn = Gtk.Label(label=t("mouse.schema_missing"), xalign=0.0)
        warn.add_css_class("cp-notice-bar")
        warn.set_wrap(True)
        pane.append(warn)

    # Clean Win7 Control Panel flat action hub -> direct launch into 4-tab Mouse Properties dialog
    hub_box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=6)
    hub_box.set_margin_top(6)
    hub_box.append(
        _make_win7_action_entry(
            "aero7-cp-mouse",
            t("mouse.hub.props_title"),
            t("mouse.hub.props_desc"),
            lambda: open_mouse_properties_dialog(win, "buttons"),
            icon_size=40,
            fallback="input-mouse",
        )
    )
    hub_box.append(
        _make_win7_action_entry(
            "preferences-desktop-peripherals",
            t("mouse.hub.pointers_title"),
            t("mouse.hub.pointers_desc"),
            lambda: open_mouse_properties_dialog(win, "pointers"),
            icon_size=40,
            fallback="input-mouse",
        )
    )
    hub_box.append(
        _make_win7_action_entry(
            "input-mouse",
            t("mouse.hub.wheel_title"),
            t("mouse.hub.wheel_desc"),
            lambda: open_mouse_properties_dialog(win, "pointer_options"),
            icon_size=40,
            fallback="preferences-desktop-peripherals",
        )
    )
    pane.append(hub_box)

    # Read current mouse values
    cur_speed = 0.0
    cur_nat_scroll = False
    cur_left_handed = False
    cur_accel = "default"
    if mouse_gs is not None:
        if _schema_has_key(mouse_gs, "speed"):
            try:
                cur_speed = max(-1.0, min(1.0, float(mouse_gs.get_double("speed"))))
            except Exception:
                pass
        if _schema_has_key(mouse_gs, "natural-scroll"):
            try:
                cur_nat_scroll = bool(mouse_gs.get_boolean("natural-scroll"))
            except Exception:
                pass
        if _schema_has_key(mouse_gs, "left-handed"):
            try:
                cur_left_handed = bool(mouse_gs.get_boolean("left-handed"))
            except Exception:
                pass
        if _schema_has_key(mouse_gs, "accel-profile"):
            try:
                cur_accel = mouse_gs.get_string("accel-profile") or "default"
            except Exception:
                pass

    # Flat Win7 Quick Mouse & Cursor Summary (zero cards, zero pills, zero modern switches)
    pane.append(win._make_section_header(t("mouse.hub.quick_sec")))

    quick_box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8)
    quick_box.add_css_class("hw-win7-flat-block")

    # Pointer speed row with Win7 shield scale
    sp_row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
    sp_lbl = Gtk.Label(label=t("mouse.speed_label"), xalign=0.0)
    sp_lbl.add_css_class("cp-field-key")
    sp_row.append(sp_lbl)

    slow_l = Gtk.Label(label=t("mouse.slow"))
    slow_l.add_css_class("hw-win7-meta-text")
    sp_row.append(slow_l)

    sp_sc = Gtk.Scale.new_with_range(Gtk.Orientation.HORIZONTAL, -1.0, 1.0, 0.05)
    sp_sc.add_css_class("aero7-win7-scale")
    sp_sc.set_draw_value(False)
    sp_sc.set_digits(2)
    sp_sc.set_hexpand(True)
    for mk in (-1.0, -0.5, 0.0, 0.5, 1.0):
        sp_sc.add_mark(mk, Gtk.PositionType.BOTTOM, None)
    sp_sc.set_value(cur_speed)
    sp_sc.set_sensitive(has_mgs and _schema_has_key(mouse_gs, "speed"))
    sp_row.append(sp_sc)

    fast_l = Gtk.Label(label=t("mouse.fast"))
    fast_l.add_css_class("hw-win7-meta-text")
    sp_row.append(fast_l)

    sp_val = Gtk.Label(label=f"{cur_speed:+.2f}", xalign=1.0)
    sp_val.add_css_class("cp-slider-val")
    sp_row.append(sp_val)

    sp_reset = Gtk.Button(label=t("mouse.speed_reset"))
    sp_reset.add_css_class("aero7-win7-btn")
    sp_reset.set_sensitive(has_mgs and _schema_has_key(mouse_gs, "speed"))
    sp_reset.connect("clicked", lambda _b: sp_sc.set_value(0.0))
    sp_row.append(sp_reset)
    quick_box.append(sp_row)

    def _on_speed(sc: Gtk.Scale) -> None:
        v = round(sc.get_value(), 2)
        sp_val.set_text(f"{v:+.2f}")
        if win._syncing or mouse_gs is None:
            return
        try:
            mouse_gs.set_double("speed", v)
        except Exception:
            pass

    sp_sc.connect("value-changed", _on_speed)

    if _schema_has_key(mouse_gs, "accel-profile"):
        ac_row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=12)
        ac_lbl = Gtk.Label(label=t("mouse.accel_label"), xalign=0.0)
        ac_lbl.add_css_class("cp-field-key")
        ac_row.append(ac_lbl)

        ac_ids = [aid for aid, _k in ACCEL_PROFILES]
        ac_dd = Gtk.DropDown.new_from_strings([t(k) for _aid, k in ACCEL_PROFILES])
        ac_dd.add_css_class("cp-dropdown")
        ac_dd.set_hexpand(True)
        ac_dd.set_selected(ac_ids.index(cur_accel) if cur_accel in ac_ids else 0)

        def _on_accel(drop: Gtk.DropDown, _pspec: Any) -> None:
            if win._syncing or mouse_gs is None:
                return
            idx = drop.get_selected()
            if 0 <= idx < len(ac_ids):
                try:
                    mouse_gs.set_string("accel-profile", ac_ids[idx])
                except Exception:
                    pass

        ac_dd.connect("notify::selected", _on_accel)
        ac_row.append(ac_dd)
        quick_box.append(ac_row)

    # Flat checkboxes for Left-Handed & Natural Scroll + clickable Win7 mouse diagram
    btn_row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=16)
    btn_row.set_margin_top(2)
    lh_ref = [cur_left_handed]

    chk_col = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=4)
    chk_col.set_hexpand(True)
    chk_col.set_valign(Gtk.Align.CENTER)

    lh_chk = Gtk.CheckButton(label=t("mouse.left_handed"))
    lh_chk.set_active(cur_left_handed)
    lh_chk.set_sensitive(has_mgs and _schema_has_key(mouse_gs, "left-handed"))
    chk_col.append(lh_chk)

    lh_state_lbl = Gtk.Label(
        label=t("mouse.primary_right") if cur_left_handed else t("mouse.primary_left"),
        xalign=0.0,
    )
    lh_state_lbl.add_css_class("hw-win7-meta-text")
    lh_state_lbl.set_margin_start(22)
    chk_col.append(lh_state_lbl)

    ns_chk = Gtk.CheckButton(label=t("mouse.natural_scroll"))
    ns_chk.set_active(cur_nat_scroll)
    ns_chk.set_sensitive(has_mgs and _schema_has_key(mouse_gs, "natural-scroll"))

    def _on_ns(chk: Gtk.CheckButton) -> None:
        if win._syncing or mouse_gs is None:
            return
        try:
            mouse_gs.set_boolean("natural-scroll", chk.get_active())
        except Exception:
            pass

    ns_chk.connect("toggled", _on_ns)
    chk_col.append(ns_chk)
    btn_row.append(chk_col)

    mouse_da = make_mouse_diagram_widget(
        lambda: lh_ref[0],
        on_toggle=lambda: lh_chk.set_active(not lh_chk.get_active()),
    )
    btn_row.append(mouse_da)
    quick_box.append(btn_row)

    def _on_lh(chk: Gtk.CheckButton) -> None:
        active = chk.get_active()
        lh_ref[0] = active
        lh_state_lbl.set_text(t("mouse.primary_right") if active else t("mouse.primary_left"))
        mouse_da.queue_draw()
        if win._syncing or mouse_gs is None:
            return
        try:
            mouse_gs.set_boolean("left-handed", active)
        except Exception:
            pass

    lh_chk.connect("toggled", _on_lh)
    pane.append(quick_box)

    # Cursor Scheme & Size + Sunken Live Preview Strip (zero cards / zero pills)
    pane.append(win._make_section_header(t("mouse.sec_cursors")))

    has_cur_gs = _schema_has_key(iface_gs, "cursor-theme") and _schema_has_key(iface_gs, "cursor-size")
    cur_theme = "Aero7-Cursors"
    cur_size = 32
    if has_cur_gs and iface_gs is not None:
        try:
            cur_theme = iface_gs.get_string("cursor-theme") or "Adwaita"
        except Exception:
            cur_theme = "Adwaita"
        try:
            cur_size = int(iface_gs.get_int("cursor-size"))
        except Exception:
            cur_size = 32

    theme_ids = [th["id"] for th in cursor_themes]
    if cur_theme and cur_theme not in theme_ids:
        cursor_themes.append({"id": cur_theme, "label": cur_theme, "path": Path("/nonexistent"), "inherits": []})
        theme_ids.append(cur_theme)
    if not cursor_themes:
        cursor_themes.append({"id": "Adwaita", "label": "Adwaita", "path": Path("/nonexistent"), "inherits": []})
        theme_ids.append("Adwaita")
    themes_by_id = {th["id"]: th for th in cursor_themes}

    state_theme = [cur_theme]
    state_size = [cur_size]

    cur_block = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8)
    cur_block.add_css_class("hw-win7-flat-block")

    th_row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=10)
    th_lbl = Gtk.Label(label=t("mouse.theme_label"), xalign=0.0)
    th_lbl.add_css_class("cp-field-key")
    th_row.append(th_lbl)

    th_labels = [
        f"{th['label']} ({th['id']})" if th["label"].lower() != th["id"].lower() else th["id"]
        for th in cursor_themes
    ]
    th_dd = Gtk.DropDown.new_from_strings(th_labels)
    th_dd.add_css_class("cp-dropdown")
    th_dd.set_hexpand(True)
    th_dd.set_sensitive(has_cur_gs)
    th_dd.set_selected(theme_ids.index(cur_theme) if cur_theme in theme_ids else 0)
    th_row.append(th_dd)

    use_a7_cur: Gtk.Button | None = None
    if "Aero7-Cursors" in theme_ids and has_cur_gs:
        use_a7_cur = Gtk.Button(label=t("mouse.use_aero7"))
        use_a7_cur.add_css_class("aero7-win7-btn")
        use_a7_cur.set_sensitive(cur_theme != "Aero7-Cursors")
        use_a7_cur.connect("clicked", lambda _b: th_dd.set_selected(theme_ids.index("Aero7-Cursors")))
        th_row.append(use_a7_cur)
    cur_block.append(th_row)

    # Classic Win7 radio buttons for Cursor Size (24 / 32 / 48 px) with generous horizontal breathing room
    sz_row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=12)
    sz_row.set_margin_top(2)
    sz_row.set_margin_bottom(2)
    sz_lbl = Gtk.Label(label=t("mouse.size_label"), xalign=0.0)
    sz_lbl.add_css_class("cp-field-key")
    sz_lbl.set_valign(Gtk.Align.CENTER)
    sz_row.append(sz_lbl)

    sz_radios_box = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=22)
    sz_radios_box.set_valign(Gtk.Align.CENTER)
    size_keys = {24: "mouse.size_24", 32: "mouse.size_32", 48: "mouse.size_48"}
    sz_leader: Gtk.CheckButton | None = None
    size_radios: dict[int, Gtk.CheckButton] = {}
    for sz in CURSOR_SIZES:
        rb = Gtk.CheckButton(label=t(size_keys[sz]))
        rb.add_css_class("hw-win7-radio")
        if sz_leader is None:
            sz_leader = rb
        else:
            rb.set_group(sz_leader)
        rb.set_active(cur_size == sz)
        rb.set_sensitive(has_cur_gs)
        sz_radios_box.append(rb)
        size_radios[sz] = rb
    sz_row.append(sz_radios_box)
    cur_block.append(sz_row)

    # Recessed Win7 white cursor preview strip
    prev_hint = Gtk.Label(label=t("mouse.preview_hint", px=cur_size), xalign=0.0)
    prev_hint.add_css_class("hw-win7-meta-text")
    prev_hint.set_wrap(True)
    cur_block.append(prev_hint)

    strip_box = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=6)
    strip_box.add_css_class("hw-win7-cursor-strip")
    strip_box.set_homogeneous(True)
    cur_block.append(strip_box)

    preview_areas: list[tuple[str, tuple[str, ...], Gtk.DrawingArea]] = []
    cached_surfaces: dict[str, cairo.ImageSurface | None] = {}

    def _reload_cursor_surfaces() -> None:
        tid = state_theme[0]
        sz = state_size[0]
        cached_surfaces.clear()
        for role, _lkey, aliases, _css_cur in CURSOR_PREVIEW_ROLES:
            cached_surfaces[role] = _resolve_cursor_surface(themes_by_id, tid, aliases, sz)
        prev_hint.set_text(t("mouse.preview_hint", px=sz))
        for _r, _al, da in preview_areas:
            da.queue_draw()

    for role, lkey, aliases, css_cur in CURSOR_PREVIEW_ROLES:
        cell = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=3)
        cell.add_css_class("hw-win7-cursor-cell")
        cell.set_cursor_from_name(css_cur)

        da = Gtk.DrawingArea()
        da.set_content_width(52)
        da.set_content_height(48)
        da.set_halign(Gtk.Align.CENTER)
        da.set_valign(Gtk.Align.CENTER)

        def _draw_cur(
            _a: Gtk.DrawingArea,
            cr: cairo.Context,
            w: int,
            h: int,
            r_id: str = role,
        ) -> None:
            target_px = float(max(16, min(44, state_size[0])))
            surf = cached_surfaces.get(r_id)
            if surf is not None:
                sw = float(max(1, surf.get_width()))
                sh = float(max(1, surf.get_height()))
                scale = target_px / max(sw, sh)
                dw = sw * scale
                dh = sh * scale
                cr.save()
                cr.translate((w - dw) / 2.0, (h - dh) / 2.0)
                cr.scale(scale, scale)
                cr.set_source_surface(surf, 0, 0)
                cr.paint()
                cr.restore()
            else:
                _draw_fallback_cursor_vector(cr, r_id, w / 2.0, h / 2.0, target_px)

        da.set_draw_func(_draw_cur)
        cell.append(da)

        rlbl = Gtk.Label(label=t(lkey))
        rlbl.add_css_class("cp-cursor-label")
        rlbl.set_ellipsize(Pango.EllipsizeMode.END)
        cell.append(rlbl)
        strip_box.append(cell)
        preview_areas.append((role, aliases, da))

    _reload_cursor_surfaces()

    def _apply_cursor_settings(new_theme: str, new_size: int) -> None:
        state_theme[0] = new_theme
        state_size[0] = new_size
        if use_a7_cur is not None:
            use_a7_cur.set_sensitive(new_theme != "Aero7-Cursors")
        if has_cur_gs and iface_gs is not None:
            try:
                iface_gs.set_string("cursor-theme", new_theme)
                iface_gs.set_int("cursor-size", new_size)
            except Exception:
                pass
        if new_theme != CUSTOM_CURSOR_THEME_ID:
            mp = _load_mouse_prefs()
            mp["active_cursor_scheme"] = new_theme
            mp["active_cursor_overrides"] = {}
            _save_mouse_prefs(mp)
        _reload_cursor_surfaces()
        win._show_notice(t("mouse.notice_theme_set", name=new_theme, px=new_size))

    def _on_theme_dd(drop: Gtk.DropDown, _pspec: Any) -> None:
        if win._syncing:
            return
        idx = drop.get_selected()
        if 0 <= idx < len(theme_ids):
            _apply_cursor_settings(theme_ids[idx], state_size[0])

    th_dd.connect("notify::selected", _on_theme_dd)

    for sz, rb in size_radios.items():
        def _on_sz_rad(btn: Gtk.CheckButton, s: int = sz) -> None:
            if win._syncing or not btn.get_active():
                return
            _apply_cursor_settings(state_theme[0], s)

        rb.connect("toggled", _on_sz_rad)

    pane.append(cur_block)

    act_row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
    act_row.set_margin_top(6)
    act_row.set_halign(Gtk.Align.END)
    btn_ptr_dlg = Gtk.Button(label=t("mouse.open_classic_dialog"))
    btn_ptr_dlg.add_css_class("aero7-win7-btn")
    btn_ptr_dlg.connect("clicked", lambda _b: open_mouse_properties_dialog(win, "buttons"))
    act_row.append(btn_ptr_dlg)

    btn_gcc = Gtk.Button(label=t("mouse.btn_gnome"))
    btn_gcc.add_css_class("aero7-win7-btn")
    btn_gcc.connect("clicked", lambda _b: win._dispatch_action(("gcc", "mouse")))
    act_row.append(btn_gcc)
    pane.append(act_row)


# ---------------------------------------------------------------------------
# Sub-Page 4: Default Programs (1:1 Win7 Entry Hub + Compact Association Table)
# ---------------------------------------------------------------------------

def rebuild_default_programs_page(win: Any) -> None:
    _ensure_hw_local_css()
    container = win._page_containers["default_programs"]
    _clear_box(container)
    t = win.i18n.t

    shell, pane = win._make_subpage_shell(
        "default_programs",
        primary_links=[
            (t("app.default_programs"), lambda: None, True),
            (t("app.programs"), lambda: win.navigate("programs"), False),
            (t("nav.refresh"), lambda: rebuild_default_programs_page(win), False),
            (t("defp.btn_gnome"), lambda: win._dispatch_action(("gcc", "default-apps")), False),
        ],
        see_also_links=[
            (t("app.sound"), lambda: win.navigate("sound")),
            (t("app.display"), lambda: win.navigate("display")),
            (t("app.mouse"), lambda: win.navigate("mouse")),
        ],
    )
    container.append(shell)

    installed_map: dict[str, bool] = {
        did: (find_desktop_file(did) is not None)
        for did, _name_key, _cat_id in AERO7_COMPANIONS
    }
    has_pot = installed_map.get("org.potplayer.Linux.desktop", False)

    def _restore_aero7() -> None:
        cat_by_id = {c["id"]: c for c in DEFAULT_APP_CATEGORIES}
        targets = [
            ("org.aero7.Explorer.desktop", cat_by_id["file_manager"]["apply_mimes"]),
            ("org.aero7.Notepad.desktop", cat_by_id["text_editor"]["apply_mimes"]),
            ("org.aero7.PhotoViewer.desktop", cat_by_id["photo_viewer"]["apply_mimes"]),
        ]

        def _worker() -> None:
            cats_done = 0
            for did, mimes in targets:
                if find_desktop_file(did) is not None:
                    ok, _ = apply_gio_mime_default(mimes, did)
                    if ok:
                        cats_done += 1

            def _done() -> bool:
                if container.get_root() is None:
                    return False
                if win.current_page == "default_programs":
                    rebuild_default_programs_page(win)
                if cats_done > 0:
                    win._show_notice(t("defp.notice_aero7_restored", n=cats_done))
                else:
                    win._show_notice(t("defp.notice_aero7_none"))
                return False

            GLib.idle_add(_done)

        threading.Thread(target=_worker, daemon=True).start()

    def _set_potplayer() -> None:
        if not has_pot:
            win._show_notice(t("defp.notice_potplayer_missing"))
            return
        cat_by_id = {c["id"]: c for c in DEFAULT_APP_CATEGORIES}
        all_media = (
            cat_by_id["video_player"]["apply_mimes"] + cat_by_id["audio_player"]["apply_mimes"]
        )

        def _worker() -> None:
            ok, _ = apply_gio_mime_default(all_media, "org.potplayer.Linux.desktop")

            def _done() -> bool:
                if container.get_root() is None:
                    return False
                if win.current_page == "default_programs":
                    rebuild_default_programs_page(win)
                if ok:
                    win._show_notice(t("defp.notice_potplayer_set"))
                else:
                    win._show_notice(t("defp.notice_failed", category=t("defp.cat.video")))
                return False

            GLib.idle_add(_done)

        threading.Thread(target=_worker, daemon=True).start()

    # 1:1 Win7 Default Programs Top Blue Heading (win7_ref_b3_defaults.png) — pure white, zero cards
    title = Gtk.Label(label=t("defp.win7_heading"), xalign=0.0)
    title.add_css_class("cp-page-title")
    pane.append(title)

    first_dd_ref: list[Gtk.DropDown | None] = [None]

    def _focus_assoc_table() -> None:
        if first_dd_ref[0] is not None:
            first_dd_ref[0].grab_focus()

    # 4 Classic Win7 32px Full-Color Icon Action Entries directly on pure white canvas (win7_ref_b3_defaults.png)
    entries_box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=4)
    entries_box.set_margin_top(6)
    entries_box.append(
        _make_win7_action_entry(
            "preferences-desktop-default-applications",
            t("defp.entry_set_default"),
            t("defp.entry_set_default_desc"),
            _focus_assoc_table,
            icon_size=32,
            fallback="preferences-system",
        )
    )
    entries_box.append(
        _make_win7_action_entry(
            "application-x-executable",
            t("defp.entry_assoc"),
            t("defp.entry_assoc_desc"),
            _focus_assoc_table,
            icon_size=32,
            fallback="text-x-generic",
        )
    )
    entries_box.append(
        _make_win7_action_entry(
            "aero7-cp-programs",
            t("defp.entry_aero7"),
            t("defp.entry_aero7_desc"),
            _restore_aero7,
            icon_size=32,
            fallback="system-file-manager",
        )
    )
    entries_box.append(
        _make_win7_action_entry(
            "preferences-desktop-default-applications",
            t("defp.entry_access"),
            t("defp.entry_access_desc"),
            _set_potplayer if has_pot else (lambda: win._dispatch_action(("gcc", "default-apps"))),
            icon_size=32,
            fallback="preferences-system",
            icon_widget=_make_win7_hw_cairo_icon("default_access", 32),
        )
    )
    pane.append(entries_box)

    # Compact Win7 Sunken File & Protocol Association Table (zero rounded cards / zero pill badges)
    pane.append(win._make_section_header(t("defp.sec_apps")))

    assoc_frame = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=0)
    assoc_frame.add_css_class("hw-win7-assoc-frame")
    pane.append(assoc_frame)

    hdr = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
    hdr.add_css_class("hw-win7-assoc-hdr")
    h_cat = Gtk.Label(label=t("defp.col_category"), xalign=0.0)
    h_cat.add_css_class("hw-win7-assoc-hdr-lbl")
    h_cat.set_hexpand(True)
    hdr.append(h_cat)
    h_sep = Gtk.Separator(orientation=Gtk.Orientation.VERTICAL)
    h_sep.add_css_class("hw-win7-assoc-hdr-sep")
    hdr.append(h_sep)
    h_cur = Gtk.Label(label=t("defp.col_current"), xalign=0.0)
    h_cur.add_css_class("hw-win7-assoc-hdr-lbl")
    h_cur.set_size_request(230, -1)
    hdr.append(h_cur)
    assoc_frame.append(hdr)

    for spec in DEFAULT_APP_CATEGORIES:
        cat_title = t(spec["title_key"])
        default_id, candidates = query_gio_mime(spec["probe_mime"], spec["preferred"])

        row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=10)
        row.add_css_class("hw-win7-assoc-row")

        ico = make_color_icon(spec["icon"], 22, "cp-cat-icon", fallback=spec["fallback"])
        ico.set_valign(Gtk.Align.CENTER)
        row.append(ico)

        info_col = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=1)
        info_col.set_hexpand(True)
        info_col.set_valign(Gtk.Align.CENTER)

        clbl = Gtk.Label(
            label=f"{cat_title}  ({t('defp.mime_count_fmt', n=len(spec['apply_mimes']))})",
            xalign=0.0,
        )
        clbl.add_css_class("cp-field-val-strong")
        info_col.append(clbl)

        dlbl = Gtk.Label(label=t(spec["desc_key"]), xalign=0.0)
        dlbl.add_css_class("hw-win7-meta-text")
        dlbl.set_ellipsize(Pango.EllipsizeMode.END)
        info_col.append(dlbl)
        row.append(info_col)

        cur_meta = next((c for c in candidates if c["id"] == default_id), None)
        if candidates:
            labels = [
                f"{c['name']} [{c['tag']}]" if c["tag"] else c["name"]
                for c in candidates
            ]
            dd = Gtk.DropDown.new_from_strings(labels)
            dd.add_css_class("cp-dropdown")
            dd.set_valign(Gtk.Align.CENTER)
            dd.set_size_request(230, -1)
            sel_idx = candidates.index(cur_meta) if cur_meta is not None else 0
            dd.set_selected(sel_idx)
            if first_dd_ref[0] is None:
                first_dd_ref[0] = dd

            def _on_app_selected(
                drop: Gtk.DropDown,
                _pspec: Any,
                cands: list[dict[str, str]] = candidates,
                mimes: tuple[str, ...] = spec["apply_mimes"],
                ctitle: str = cat_title,
            ) -> None:
                if win._syncing:
                    return
                idx = drop.get_selected()
                if 0 <= idx < len(cands):
                    chosen = cands[idx]

                    def _apply_worker() -> None:
                        ok, count = apply_gio_mime_default(mimes, chosen["id"])

                        def _done() -> bool:
                            if container.get_root() is None:
                                return False
                            if ok:
                                win._show_notice(
                                    t(
                                        "defp.notice_applied",
                                        category=ctitle,
                                        app=chosen["name"],
                                        n=count,
                                    )
                                )
                            else:
                                win._show_notice(t("defp.notice_failed", category=ctitle))
                            return False

                        GLib.idle_add(_done)

                    threading.Thread(target=_apply_worker, daemon=True).start()

            dd.connect("notify::selected", _on_app_selected)
            row.append(dd)
        else:
            no_lbl = Gtk.Label(label=t("defp.no_candidates"), xalign=0.0)
            no_lbl.add_css_class("hw-win7-meta-text")
            no_lbl.set_size_request(230, -1)
            no_lbl.set_valign(Gtk.Align.CENTER)
            row.append(no_lbl)

        assoc_frame.append(row)

    # Compact flat Aero7 Suite & PotPlayer companion status line + standard Win7 action buttons
    comp_parts = [
        f"{t(name_key)}: {t('defp.status_installed') if installed_map.get(did) else t('defp.status_not_installed')}"
        for did, name_key, _cat_id in AERO7_COMPANIONS
    ]
    comp_line = Gtk.Label(label="   •   ".join(comp_parts), xalign=0.0)
    comp_line.add_css_class("hw-win7-meta-text")
    comp_line.set_wrap(True)
    comp_line.set_margin_top(6)
    pane.append(comp_line)

    act_row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
    act_row.set_margin_top(6)

    btn_restore_a7 = Gtk.Button(label=t("defp.btn_restore_aero7"))
    btn_restore_a7.add_css_class("aero7-win7-btn")
    btn_restore_a7.connect("clicked", lambda _b: _restore_aero7())
    act_row.append(btn_restore_a7)

    btn_pot = Gtk.Button(label=t("defp.btn_set_potplayer"))
    btn_pot.add_css_class("aero7-win7-btn")
    btn_pot.set_sensitive(has_pot)
    btn_pot.connect("clicked", lambda _b: _set_potplayer())
    act_row.append(btn_pot)

    btn_gcc = Gtk.Button(label=t("defp.btn_gnome"))
    btn_gcc.add_css_class("aero7-win7-btn")
    btn_gcc.connect("clicked", lambda _b: win._dispatch_action(("gcc", "default-apps")))
    act_row.append(btn_gcc)
    pane.append(act_row)
