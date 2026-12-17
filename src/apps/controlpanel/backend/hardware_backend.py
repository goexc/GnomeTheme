#!/usr/bin/env python3
"""
Aero7 Control Panel - Hardware Backend (Display, Sound Schemes, Mouse/XCursor, Default Apps)
and Hardware Cairo Drawing Primitives.

Includes ADR-0002 Option A Mutter/gdctl display scaling, injection-safe startup sound launcher,
native XCursor binary decoder/encoder, and async-friendly `gio mime` probing.
Zero third-party pip dependencies.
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
from typing import Any, Callable, Mapping, Sequence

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

from common.aero7_window import (  # noqa: E402
    BaseI18n,
    detect_theme_language,
    load_aero7_gsettings,
    make_color_icon,
)
from ..cp_i18n import HW_STRINGS  # noqa: E402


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


# ADR-0003 L12: Curated discrete text-scaling presets that simultaneously yield
# exact integer Xft DPI (96/112/120/128/144) AND exact integer 9pt physical pixel heights
# (12/14/15/16/18px) on a 100% integer-scaled monitor — preventing arbitrary/fractional glyph blur.
CURATED_TEXT_SCALE_PRESETS: tuple[tuple[float, int, int, str, str], ...] = (
    (1.00, 96, 12, "disp.scale_100", "disp.scale_100_desc"),
    (1.166667, 112, 14, "disp.scale_117", "disp.scale_117_desc"),
    (1.25, 120, 15, "disp.scale_125", "disp.scale_125_desc"),
    (1.333333, 128, 16, "disp.scale_133", "disp.scale_133_desc"),
    (1.50, 144, 18, "disp.scale_150", "disp.scale_150_desc"),
)

TEXT_SCALE_PRESETS: list[tuple[float, str, str]] = [
    (factor, title_key, desc_key)
    for factor, _dpi, _px, title_key, desc_key in CURATED_TEXT_SCALE_PRESETS
]

DEFAULT_RECOMMENDED_TEXT_SCALE: float = 1.25  # 2K default: 120 DPI / 15px @ 9pt
DEFAULT_UI_GEOMETRY_SCALE: float = 1.25       # ADR-0003 L11: Win7 125% UI baseline at 100% integer scale
CURATED_MONO_FONT_SIZES: tuple[int, ...] = (9, 10, 11, 12)


CURSOR_SIZES: tuple[int, ...] = (24, 32, 48)

# Official Windows 7 3-tier Aero system pointer schemes:
# (theme_id, i18n_key, recommended_cursor_size_px)
AERO7_SYSTEM_CURSOR_SCHEMES: tuple[tuple[str, str, int], ...] = (
    ("Aero7-Cursors", "mouse.dlg.scheme_aero7_system", 32),
    ("Aero7-Cursors-Large", "mouse.dlg.scheme_aero7_large_system", 32),
    ("Aero7-Cursors-XL", "mouse.dlg.scheme_aero7_xl_system", 32),
)
AERO7_SYSTEM_CURSOR_SCHEME_ORDER: dict[str, int] = {
    tid: idx for idx, (tid, _lkey, _sz) in enumerate(AERO7_SYSTEM_CURSOR_SCHEMES)
}
AERO7_SYSTEM_CURSOR_SCHEME_I18N: dict[str, str] = {
    tid: lkey for tid, lkey, _sz in AERO7_SYSTEM_CURSOR_SCHEMES
}
AERO7_SYSTEM_CURSOR_SCHEME_SIZES: dict[str, int] = {
    tid: sz for tid, _lkey, sz in AERO7_SYSTEM_CURSOR_SCHEMES
}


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


_SOUND_PROPS_TAB_INDEX: dict[str, int] = {
    "playback": 0,
    "recording": 1,
    "sounds": 2,
    "communications": 3,
}


_MOUSE_PROPS_TAB_INDEX: dict[str, int] = {
    "buttons": 0,
    "pointers": 1,
    "pointer_options": 2,
    "wheel": 3,
}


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
        if getattr(win, "_destroyed", False):
            return False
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


_STARTUP_SOUND_SH_SCRIPT = (
    'if [ -f "$1" ]; then '
    'if command -v paplay >/dev/null 2>&1; then paplay "$1"; '
    'elif command -v pw-play >/dev/null 2>&1; then pw-play "$1"; '
    'elif command -v canberra-gtk-play >/dev/null 2>&1; then canberra-gtk-play -f "$1"; '
    'fi; fi'
)


def _desktop_exec_quote(arg: str) -> str:
    """Quote a single Exec= argument per Freedesktop Desktop Entry Spec."""
    cleaned = "".join(ch for ch in str(arg) if ord(ch) >= 0x20 and ord(ch) != 0x7F)
    escaped = (
        cleaned.replace("\\", "\\\\")
        .replace('"', '\\"')
        .replace("`", "\\`")
        .replace("$", "\\$")
        .replace("%", "%%")
    )
    return f'"{escaped}"'


def set_startup_sound_enabled(
    enabled: bool,
    *,
    scheme_id: str | None = None,
    _resolve_sound_fn: Callable[..., tuple[Path | None, str]] | None = None,
    _startup_path_fn: Callable[[], Path] | None = None,
    _legacy_path_fn: Callable[[], Path] | None = None,
    _load_prefs_fn: Callable[[], dict[str, Any]] | None = None,
    _save_prefs_fn: Callable[[dict[str, Any]], bool] | None = None,
) -> bool:
    """Toggle ~/.config/autostart/aero7-startup-sound.desktop and sync sound-prefs.json."""
    resolve_fn = _resolve_sound_fn or resolve_sound_event_file
    startup_path_fn = _startup_path_fn or _startup_sound_desktop_path
    legacy_path_fn = _legacy_path_fn or _legacy_login_sound_desktop_path
    load_prefs_fn = _load_prefs_fn or _load_sound_prefs
    save_prefs_fn = _save_prefs_fn or _save_sound_prefs

    target_scheme = scheme_id
    if not target_scheme or target_scheme == NO_SOUNDS_SCHEME_ID:
        target_scheme = "Aero7-Sounds"
    wav_path, _kind = resolve_fn(target_scheme, "system-ready")
    if wav_path is None:
        wav_path = find_sound_event_file("Aero7-Sounds", "system-ready")
    wav_str = str(
        wav_path
        if wav_path is not None
        else (Path.home() / ".local" / "share" / "sounds" / "Aero7-Sounds" / "stereo" / "system-ready.wav")
    )
    exec_cmd = f"sh -c '{_STARTUP_SOUND_SH_SCRIPT}' _ {_desktop_exec_quote(wav_str)}"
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
        sp = startup_path_fn()
        sp.parent.mkdir(parents=True, exist_ok=True)
        sp.write_bytes(desktop_content.encode("utf-8"))
    except OSError:
        ok = False

    # Prevent duplicate chime playback if legacy aero7-login-sound.desktop exists
    legacy = legacy_path_fn()
    if legacy.is_file():
        _patch_desktop_autostart_state(legacy, False)

    prefs = load_prefs_fn()
    prefs["play_startup_sound"] = bool(enabled)
    prefs["startup_sound_file"] = wav_str
    save_prefs_fn(prefs)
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


def snap_to_curated_text_scale(value: float) -> float:
    """Snap any text-scaling value to the nearest ADR-0003 integer-DPI / integer-pixel curated preset."""
    try:
        target = float(value)
    except Exception:
        return DEFAULT_RECOMMENDED_TEXT_SCALE
    best = min(CURATED_TEXT_SCALE_PRESETS, key=lambda p: abs(p[0] - target))
    return best[0]


def resolve_curated_text_scale_meta(value: float) -> tuple[float, int, int, str, str]:
    """Return `(factor, xft_dpi, px_at_9pt, title_key, desc_key)` for the nearest curated preset."""
    snapped = snap_to_curated_text_scale(value)
    for preset in CURATED_TEXT_SCALE_PRESETS:
        if abs(preset[0] - snapped) < 1e-4:
            return preset
    return CURATED_TEXT_SCALE_PRESETS[2]


def resolve_decoupled_text_scale(iface_gs: Any) -> float:
    """
    Resolve the active decoupled text-scaling preset from `org.gnome.desktop.interface text-scaling-factor`
    strictly independent of Wayland monitor physical scale (ADR-0003 L12).
    """
    if iface_gs is not None and _schema_has_key(iface_gs, "text-scaling-factor"):
        try:
            ts = float(iface_gs.get_double("text-scaling-factor"))
            if 0.5 <= ts <= 3.0:
                return snap_to_curated_text_scale(ts)
        except Exception:
            pass
    return DEFAULT_RECOMMENDED_TEXT_SCALE


def apply_decoupled_text_scale(target_scale: float, iface_gs: Any) -> float:
    """
    Apply a curated crisp text-scaling factor strictly to `org.gnome.desktop.interface text-scaling-factor`
    without touching Wayland screen scale or `ui-scale-factor` (ADR-0003 L12).
    """
    snapped = snap_to_curated_text_scale(target_scale)
    if iface_gs is not None and _schema_has_key(iface_gs, "text-scaling-factor"):
        try:
            iface_gs.set_double("text-scaling-factor", snapped)
        except Exception:
            pass
    return snapped


def enforce_integer_100_screen_scale(
    dinfo: Mapping[str, Any],
    aero7_gs: Any,
    *,
    _which_fn: Callable[[str], str | None] | None = None,
    _build_argv_fn: Callable[..., list[str] | None] | None = None,
    _run_cmd_fn: Callable[..., tuple[int, str]] | None = None,
) -> tuple[bool, bool]:
    """
    Enforce ADR-0003 L10 & L11 without altering `text-scaling-factor`:
      - Disable Mutter `scale-monitor-framebuffer` / `xwayland-native-scaling` fractional scaling
      - Set Wayland monitor physical scale to 1.0 (100% integer) via `gdctl set -P` when needed
      - Ensure `ui-scale-factor = 1.25` (Win7 125% UI geometry baseline at 100% integer scale)
    Returns `(compositor_changed, fractional_flag_disabled)`.
    """
    which_fn = _which_fn or shutil.which
    build_argv_fn = _build_argv_fn or build_gdctl_scale_argv
    run_cmd_fn = _run_cmd_fn or _run_cmd

    frac_disabled = set_mutter_fractional_scaling_enabled(False)
    comp_changed = False
    monitors = dinfo.get("monitors") or []
    needs_1x = any(abs(float(m.get("scale") or 1.0) - 1.0) > 0.02 for m in monitors)
    if needs_1x and which_fn("gdctl") is not None:
        argv = build_argv_fn(monitors, 1.0, persistent=True)
        if argv is not None:
            rc, _out = run_cmd_fn(argv, timeout=3.0)
            comp_changed = rc == 0

    if aero7_gs is not None and _schema_has_key(aero7_gs, "ui-scale-factor"):
        try:
            aero7_gs.set_double("ui-scale-factor", DEFAULT_UI_GEOMETRY_SCALE)
        except Exception:
            pass
    return comp_changed, frac_disabled


def resolve_unified_display_scale(
    dinfo: Mapping[str, Any],
    iface_gs: Any,
    aero7_gs: Any,
) -> tuple[float, str]:
    """
    Resolve the active curated crisp text-scaling preset under ADR-0003:
      - Screen physical scale is locked to 100% integer (1.0x) with Win7 125% UI geometry baked in.
      - Text size is completely decoupled and read exclusively from `text-scaling-factor`,
        snapped to the curated integer-DPI / integer-pixel preset table.
    """
    _ = (dinfo, aero7_gs)
    return resolve_decoupled_text_scale(iface_gs), "text-decoupled"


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
    *,
    _which_fn: Callable[[str], str | None] | None = None,
    _build_argv_fn: Callable[..., list[str] | None] | None = None,
    _run_cmd_fn: Callable[..., tuple[int, str]] | None = None,
) -> tuple[str, float]:
    """
    Apply curated crisp text scaling strictly decoupled from screen scale under ADR-0003:
      - Enforces 100% integer Wayland screen scale (disables fractional scaling if active and
        switches compositor to 1.0x when needed, keeping `ui-scale-factor = 1.25`).
      - Snaps `target_scale` to the nearest curated integer-DPI / integer-pixel preset and writes
        ONLY `org.gnome.desktop.interface text-scaling-factor` (never resets it to 1.0).
    """
    enforce_integer_100_screen_scale(
        dinfo,
        aero7_gs,
        _which_fn=_which_fn,
        _build_argv_fn=_build_argv_fn,
        _run_cmd_fn=_run_cmd_fn,
    )
    snapped = apply_decoupled_text_scale(target_scale, iface_gs)
    return "text-decoupled", snapped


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
            AERO7_SYSTEM_CURSOR_SCHEME_ORDER.get(
                x["id"],
                10 if x["id"] == "Adwaita" else 20,
            ),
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
# Per-Extension MIME Associations (`/usr/share/mime/globs2` + Built-in Fallback)
# ---------------------------------------------------------------------------

FALLBACK_MIME_ASSOCIATIONS: tuple[tuple[str, str, str], ...] = (
    (".7z", "application/x-7z-compressed", "7-Zip Archive"),
    (".aac", "audio/aac", "AAC Audio"),
    (".avi", "video/x-msvideo", "AVI Video"),
    (".bmp", "image/bmp", "Bitmap Image"),
    (".css", "text/css", "Cascading Style Sheet"),
    (".csv", "text/csv", "Comma-Separated Values"),
    (".doc", "application/msword", "Word Document"),
    (".docx", "application/vnd.openxmlformats-officedocument.wordprocessingml.document", "Word Document (OOXML)"),
    (".flac", "audio/flac", "FLAC Audio"),
    (".gif", "image/gif", "GIF Image"),
    (".gz", "application/gzip", "GZip Archive"),
    (".htm", "text/html", "HTML Document"),
    (".html", "text/html", "HTML Document"),
    (".ico", "image/vnd.microsoft.icon", "Icon File"),
    (".iso", "application/x-cd-image", "Disc Image File"),
    (".jpeg", "image/jpeg", "JPEG Image"),
    (".jpg", "image/jpeg", "JPEG Image"),
    (".js", "application/javascript", "JavaScript File"),
    (".json", "application/json", "JSON Document"),
    (".m4a", "audio/mp4", "MPEG-4 Audio"),
    (".md", "text/markdown", "Markdown Document"),
    (".mkv", "video/x-matroska", "Matroska Video"),
    (".mov", "video/quicktime", "QuickTime Video"),
    (".mp3", "audio/mpeg", "MP3 Audio"),
    (".mp4", "video/mp4", "MP4 Video"),
    (".ogg", "audio/ogg", "Ogg Audio"),
    (".opus", "audio/opus", "Opus Audio"),
    (".pdf", "application/pdf", "PDF Document"),
    (".png", "image/png", "PNG Image"),
    (".ppt", "application/vnd.ms-powerpoint", "PowerPoint Presentation"),
    (".pptx", "application/vnd.openxmlformats-officedocument.presentationml.presentation", "PowerPoint Presentation (OOXML)"),
    (".py", "text/x-python", "Python Script"),
    (".rar", "application/vnd.rar", "RAR Archive"),
    (".sh", "application/x-shellscript", "Shell Script"),
    (".svg", "image/svg+xml", "SVG Vector Image"),
    (".tar", "application/x-tar", "TAR Archive"),
    (".txt", "text/plain", "Text Document"),
    (".wav", "audio/wav", "WAVE Audio"),
    (".webm", "video/webm", "WebM Video"),
    (".webp", "image/webp", "WebP Image"),
    (".wmv", "video/x-ms-wmv", "Windows Media Video"),
    (".xls", "application/vnd.ms-excel", "Excel Spreadsheet"),
    (".xlsx", "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet", "Excel Spreadsheet (OOXML)"),
    (".xml", "application/xml", "XML Document"),
    (".zip", "application/zip", "ZIP Archive"),
)

_FALLBACK_MIME_DESC_MAP: dict[str, str] = {
    mime: desc for _ext, mime, desc in FALLBACK_MIME_ASSOCIATIONS
}

_GLOBS2_EXT_RE = re.compile(r"^\*(\.[A-Za-z0-9][A-Za-z0-9._+-]*)$")


def describe_mime_type(mime_type: str, ext: str = "") -> str:
    """Return a concise human-readable description for a MIME type."""
    mt = (mime_type or "").strip()
    if mt and hasattr(Gio, "content_type_get_description"):
        try:
            desc = Gio.content_type_get_description(mt)
            if desc and str(desc).strip() and str(desc).strip() != mt:
                return str(desc).strip()
        except Exception:
            pass
    if mt in _FALLBACK_MIME_DESC_MAP:
        return _FALLBACK_MIME_DESC_MAP[mt]
    clean_ext = ext.lstrip(".").upper()
    if clean_ext:
        return f"{clean_ext} File ({mt})" if mt else f"{clean_ext} File"
    return mt or "Unknown File"


def parse_mime_globs2_text(text: str) -> list[dict[str, str]]:
    """
    Parse freedesktop.org `globs2` content (`weight:mime/type:pattern[:flags]`) into
    deduplicated per-extension records keeping the highest-weight MIME mapping per `.ext`.
    """
    best_by_ext: dict[str, tuple[int, str]] = {}
    for raw_line in (text or "").splitlines():
        line = raw_line.strip()
        if not line or line.startswith("#"):
            continue
        parts = line.split(":")
        if len(parts) < 3:
            continue
        try:
            weight = int(parts[0].strip())
        except ValueError:
            continue
        mime = parts[1].strip()
        pattern = parts[2].strip()
        if not mime or "/" not in mime:
            continue
        m = _GLOBS2_EXT_RE.match(pattern)
        if not m:
            continue
        ext = m.group(1).lower()
        prev = best_by_ext.get(ext)
        if prev is None or weight > prev[0]:
            best_by_ext[ext] = (weight, mime)

    out: list[dict[str, str]] = []
    for ext in sorted(best_by_ext.keys()):
        _weight, mime = best_by_ext[ext]
        out.append(
            {
                "ext": ext,
                "mime": mime,
                "description": describe_mime_type(mime, ext),
            }
        )
    return out


def load_mime_extension_associations(
    globs2_path: Path | str | None = None,
    *,
    include_user_globs: bool = True,
) -> list[dict[str, str]]:
    """
    Enumerate per-extension MIME associations from `/usr/share/mime/globs2` (plus optional
    `~/.local/share/mime/globs2`), falling back to `FALLBACK_MIME_ASSOCIATIONS` when absent.
    """
    chunks: list[str] = []
    if globs2_path is not None:
        p = Path(globs2_path)
        if p.is_file():
            try:
                chunks.append(p.read_text(encoding="utf-8", errors="replace"))
            except OSError:
                pass
    else:
        sys_globs = Path("/usr/share/mime/globs2")
        if sys_globs.is_file():
            try:
                chunks.append(sys_globs.read_text(encoding="utf-8", errors="replace"))
            except OSError:
                pass
        if include_user_globs:
            user_globs = Path.home() / ".local" / "share" / "mime" / "globs2"
            if user_globs.is_file():
                try:
                    chunks.append(user_globs.read_text(encoding="utf-8", errors="replace"))
                except OSError:
                    pass

    if chunks:
        parsed = parse_mime_globs2_text("\n".join(chunks))
        if parsed:
            return parsed

    return [
        {"ext": ext, "mime": mime, "description": desc}
        for ext, mime, desc in FALLBACK_MIME_ASSOCIATIONS
    ]


def query_default_app_for_mime(mime_type: str) -> dict[str, str]:
    """Query current default handler `{id, name, icon}` for `mime_type` via `Gio.AppInfo`."""
    mt = (mime_type or "").strip()
    empty = {"id": "", "name": "", "icon": "application-x-executable"}
    if not mt or not hasattr(Gio, "AppInfo"):
        return empty
    try:
        app = Gio.AppInfo.get_default_for_type(mt, False)
        if app is None:
            return empty
        app_id = str(app.get_id() or "") if hasattr(app, "get_id") else ""
        name = ""
        for attr in ("get_display_name", "get_name"):
            fn = getattr(app, attr, None)
            if callable(fn):
                val = fn()
                if val:
                    name = str(val)
                    break
        icon_name = "application-x-executable"
        gicon = app.get_icon() if hasattr(app, "get_icon") else None
        if gicon is not None and hasattr(gicon, "get_names"):
            names = gicon.get_names() or []
            if names:
                icon_name = str(names[0])
        elif gicon is not None and hasattr(gicon, "to_string"):
            s = gicon.to_string()
            if s:
                icon_name = str(s)
        return {
            "id": app_id,
            "name": name or (app_id.removesuffix(".desktop") if app_id else ""),
            "icon": icon_name,
        }
    except Exception:
        return empty


def filter_mime_associations(
    entries: Sequence[Mapping[str, Any]],
    query: str,
) -> list[dict[str, Any]]:
    """Case-insensitive live search filter over extension, MIME type, description, or default app."""
    q = (query or "").strip().lower()
    if not q:
        return [dict(e) for e in entries]
    q_nodot = q.lstrip(".")
    matched: list[dict[str, Any]] = []
    for entry in entries:
        ext = str(entry.get("ext") or "").lower()
        mime = str(entry.get("mime") or "").lower()
        desc = str(entry.get("description") or "").lower()
        app_name = str(entry.get("default_name") or "").lower()
        app_id = str(entry.get("default_id") or "").lower()
        if (
            q in ext
            or (q_nodot and q_nodot in ext.lstrip("."))
            or q in mime
            or q in desc
            or q in app_name
            or q in app_id
        ):
            matched.append(dict(entry))
    return matched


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
                eff_size = int(state.get("cursor_size", 32))
                rec_size = AERO7_SYSTEM_CURSOR_SCHEME_SIZES.get(base_theme)
                if rec_size is not None and eff_size < rec_size:
                    eff_size = rec_size
                    state["cursor_size"] = eff_size
                iface_gs.set_int("cursor-size", eff_size)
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
        i18n_key = AERO7_SYSTEM_CURSOR_SCHEME_I18N.get(tid)
        label = (
            t(i18n_key)
            if i18n_key is not None
            else (f"{th['label']} ({tid})" if th["label"].lower() != tid.lower() else th["label"])
        )
        catalog.append(
            {
                "id": tid,
                "label": label,
                "is_custom": False,
                "base_theme": tid,
                "recommended_size": AERO7_SYSTEM_CURSOR_SCHEME_SIZES.get(tid),
                "overrides": {},
            }
        )

    if not catalog:
        for tid, lkey, rec_sz in AERO7_SYSTEM_CURSOR_SCHEMES:
            catalog.append(
                {
                    "id": tid,
                    "label": t(lkey),
                    "is_custom": False,
                    "base_theme": tid,
                    "recommended_size": rec_sz,
                    "overrides": {},
                }
            )
            seen.add(tid)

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
