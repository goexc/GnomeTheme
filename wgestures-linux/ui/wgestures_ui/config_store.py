"""Native Linux JSON v1 config store, default presets, mnemonics, and backup export/import.

Strictly implements Contract 4 (PROTOCOL_CONTRACTS.md) and FEATURE_SPEC §1.1 & §4.2.
Does NOT implement Windows .wg2/.wgb import (Architecture Lock L4).
"""

from __future__ import annotations

from contextlib import contextmanager
import copy
import datetime
import json
import os
import shutil
import subprocess
import tempfile
import threading
import uuid
from pathlib import Path
from typing import Any, Callable, Iterator

try:
    import fcntl as _fcntl
except ImportError:  # Windows unit tests
    _fcntl = None  # type: ignore[assignment]

try:
    import msvcrt as _msvcrt
except ImportError:
    _msvcrt = None  # type: ignore[assignment]

from . import asset_path

_FALLBACK_LOCK_GUARD = threading.Lock()
_FALLBACK_LOCKS: dict[str, threading.RLock] = {}

# ---------------------------------------------------------------------------
# Frozen Bitmask Enums (Contract 1.2 & FEATURE_SPEC §1.1)
# ---------------------------------------------------------------------------

TRIGGER_NONE = 0
TRIGGER_RIGHT = 1
TRIGGER_MIDDLE = 2
TRIGGER_X1 = 4
TRIGGER_X2 = 8
TRIGGER_SUPER = 16

TRIGGER_SYMBOLS: dict[int, str] = {
    TRIGGER_RIGHT: "◑",
    TRIGGER_MIDDLE: "●",
    TRIGGER_X1: "X1",
    TRIGGER_X2: "X2",
    TRIGGER_SUPER: "◑",
}

DIR_SYMBOLS: dict[int, str] = {
    0: "↑",
    1: "↗",
    2: "→",
    3: "↘",
    4: "↓",
    5: "↙",
    6: "←",
    7: "↖",
}

MOD_NONE = 0
MOD_WHEEL_UP = 1
MOD_WHEEL_DOWN = 2
MOD_MIDDLE = 4
MOD_LEFT = 8
MOD_RIGHT = 16
MOD_X1 = 32
MOD_X2 = 64

MOD_SYMBOLS: dict[int, str] = {
    MOD_NONE: "",
    MOD_WHEEL_UP: "▲",
    MOD_WHEEL_DOWN: "▼",
    MOD_MIDDLE: "●",
    MOD_LEFT: "◐",
    MOD_RIGHT: "◑",
    MOD_X1: "X1",
    MOD_X2: "X2",
}

ALL_COMMAND_TYPES: tuple[str, ...] = (
    "hotkey",
    "send_text",
    "window_control",
    "task_switcher",
    "audio_volume",
    "web_search",
    "goto_url",
    "open_file",
    "cmd",
    "lua_script",
    "pause",
    "do_nothing",
)

WINDOW_CONTROL_OPS: tuple[str, ...] = (
    "maximize_restore",
    "minimize",
    "close",
    "toggle_top_most",
    "dock_left",
    "dock_right",
)

HOT_CORNER_KEYS: tuple[str, ...] = (
    "left_top",
    "right_top",
    "left_bottom",
    "right_bottom",
)

RUB_EDGE_KEYS: tuple[str, ...] = (
    "top",
    "bottom",
    "left",
    "right",
)

DEFAULT_VIEW_COLORS: dict[str, str] = {
    "main_path_color": "#27D9F8",
    "middle_btn_path_color": "#2DDD00",
    "x_btn_path_color": "#FF8040",
    "unrecognized_path_color": "#667999",
    "path_border_color": "#FFFFFF",
}

WEB_SEARCH_PRESETS: tuple[tuple[str, str], ...] = (
    ("Bing", "https://www.bing.com/search?q={0}"),
    ("Google", "https://www.google.com/search?q={0}"),
    ("Baidu", "https://www.baidu.com/s?wd={0}"),
)


# ---------------------------------------------------------------------------
# Gesture Mnemonic & Conflict Helpers
# ---------------------------------------------------------------------------

def normalize_gesture(raw: dict[str, Any] | None) -> dict[str, Any]:
    """Return a clean gesture dict matching {'button': int, 'dirs': list[int], 'modifier': int}."""
    data = raw if isinstance(raw, dict) else {}
    btn = int(data.get("button", TRIGGER_RIGHT))
    if btn not in (TRIGGER_RIGHT, TRIGGER_MIDDLE, TRIGGER_X1, TRIGGER_X2, TRIGGER_SUPER):
        btn = TRIGGER_RIGHT
    dirs_raw = data.get("dirs", [])
    dirs: list[int] = []
    if isinstance(dirs_raw, list):
        for item in dirs_raw[:12]:
            try:
                d = int(item)
            except (TypeError, ValueError):
                continue
            if 0 <= d <= 7:
                if not dirs or dirs[-1] != d:
                    dirs.append(d)
    mod = int(data.get("modifier", MOD_NONE))
    if mod not in MOD_SYMBOLS:
        mod = MOD_NONE
    return {"button": btn, "dirs": dirs, "modifier": mod}


def format_mnemonic(gesture: dict[str, Any] | None) -> str:
    """Format a gesture dict into canonical WGestures mnemonic string, e.g. '◑ ↓ →'."""
    g = normalize_gesture(gesture)
    parts: list[str] = []
    trig = TRIGGER_SYMBOLS.get(g["button"], "◑")
    parts.append(trig)
    if g["dirs"]:
        parts.append(" ".join(DIR_SYMBOLS[d] for d in g["dirs"]))
    mod_sym = MOD_SYMBOLS.get(g["modifier"], "")
    if mod_sym:
        parts.append(mod_sym)
    return " ".join(parts)


def is_valid_gesture(gesture: dict[str, Any] | None) -> bool:
    """A valid gesture must have at least one direction step or a non-zero modifier."""
    g = normalize_gesture(gesture)
    return bool(g["dirs"]) or g["modifier"] != MOD_NONE


def gesture_key(gesture: dict[str, Any] | None) -> tuple[int, tuple[int, ...], int]:
    """Canonical conflict key (Super trigger maps identically to Right trigger)."""
    g = normalize_gesture(gesture)
    btn = TRIGGER_RIGHT if g["button"] == TRIGGER_SUPER else g["button"]
    return (btn, tuple(g["dirs"]), g["modifier"])


def find_gesture_conflict(
    intents: list[dict[str, Any]],
    gesture: dict[str, Any],
    exclude_id: str | None = None,
) -> dict[str, Any] | None:
    """Return the first conflicting intent in the same scope, or None."""
    target = gesture_key(gesture)
    for intent in intents:
        if exclude_id and intent.get("id") == exclude_id:
            continue
        if gesture_key(intent.get("gesture")) == target:
            return intent
    return None


# ---------------------------------------------------------------------------
# Command Defaults, Normalization & Human Summary (Contract 4.3)
# ---------------------------------------------------------------------------

def default_command_for_type(cmd_type: str) -> dict[str, Any]:
    """Return a clean default command JSON object for any of the 12 frozen types."""
    if cmd_type == "hotkey":
        return {"type": "hotkey", "mods": [], "keys": []}
    if cmd_type == "send_text":
        return {"type": "send_text", "text": ""}
    if cmd_type == "window_control":
        return {"type": "window_control", "op": "maximize_restore"}
    if cmd_type == "task_switcher":
        return {"type": "task_switcher"}
    if cmd_type == "audio_volume":
        return {"type": "audio_volume", "delta": 4}
    if cmd_type == "web_search":
        return {
            "type": "web_search",
            "engine_name": "Bing",
            "url_template": "https://www.bing.com/search?q={0}",
            "browser_cmd": "",
        }
    if cmd_type == "goto_url":
        return {"type": "goto_url", "url": "https://"}
    if cmd_type == "open_file":
        return {"type": "open_file", "path": ""}
    if cmd_type == "cmd":
        return {
            "type": "cmd",
            "code": "",
            "show_window": False,
            "auto_working_dir": False,
        }
    if cmd_type == "lua_script":
        return {
            "type": "lua_script",
            "init_script": "",
            "script": "",
            "handle_modifiers": False,
            "on_recognized": "",
            "on_modifier": "",
            "on_ended": "",
        }
    if cmd_type == "pause":
        return {"type": "pause"}
    return {"type": "do_nothing"}


def normalize_command(raw: dict[str, Any] | None) -> dict[str, Any]:
    """Normalize a command object strictly against Contract 4.3."""
    if not isinstance(raw, dict):
        return default_command_for_type("do_nothing")
    ctype = str(raw.get("type", "do_nothing"))
    if ctype not in ALL_COMMAND_TYPES:
        return default_command_for_type("do_nothing")

    if ctype == "hotkey":
        valid_mods = ("ctrl", "shift", "alt", "super")
        mods_in = raw.get("mods", [])
        mods = [m for m in (mods_in if isinstance(mods_in, list) else []) if m in valid_mods]
        # Preserve canonical modifier order without duplicates
        mods = [m for m in valid_mods if m in mods]
        keys_in = raw.get("keys", [])
        keys = [str(k) for k in (keys_in if isinstance(keys_in, list) else []) if str(k)]
        return {"type": "hotkey", "mods": mods, "keys": keys}

    if ctype == "send_text":
        return {"type": "send_text", "text": str(raw.get("text", ""))}

    if ctype == "window_control":
        op = str(raw.get("op", "maximize_restore"))
        if op not in WINDOW_CONTROL_OPS:
            op = "maximize_restore"
        return {"type": "window_control", "op": op}

    if ctype == "task_switcher":
        return {"type": "task_switcher"}

    if ctype == "audio_volume":
        try:
            delta = int(raw.get("delta", 4))
        except (TypeError, ValueError):
            delta = 4
        delta = max(1, min(50, delta))
        return {"type": "audio_volume", "delta": delta}

    if ctype == "web_search":
        return {
            "type": "web_search",
            "engine_name": str(raw.get("engine_name", "Bing")),
            "url_template": str(raw.get("url_template", "https://www.bing.com/search?q={0}")),
            "browser_cmd": str(raw.get("browser_cmd", "")),
        }

    if ctype == "goto_url":
        return {"type": "goto_url", "url": str(raw.get("url", ""))}

    if ctype == "open_file":
        return {"type": "open_file", "path": str(raw.get("path", ""))}

    if ctype == "cmd":
        return {
            "type": "cmd",
            "code": str(raw.get("code", "")),
            "show_window": bool(raw.get("show_window", False)),
            "auto_working_dir": bool(raw.get("auto_working_dir", False)),
        }

    if ctype == "lua_script":
        return {
            "type": "lua_script",
            "init_script": str(raw.get("init_script", "")),
            "script": str(raw.get("script", "")),
            "handle_modifiers": bool(raw.get("handle_modifiers", False)),
            "on_recognized": str(raw.get("on_recognized", "")),
            "on_modifier": str(raw.get("on_modifier", "")),
            "on_ended": str(raw.get("on_ended", "")),
        }

    if ctype == "pause":
        return {"type": "pause"}

    return {"type": "do_nothing"}


def format_hotkey_label(mods: list[str], keys: list[str], empty_text: str = "") -> str:
    """Format hotkey mods + keys into human-readable string like 'Ctrl+Shift+T'."""
    mod_names = {"ctrl": "Ctrl", "shift": "Shift", "alt": "Alt", "super": "Super"}
    parts = [mod_names[m] for m in ("ctrl", "shift", "alt", "super") if m in mods]
    parts.extend(k for k in keys if k)
    return "+".join(parts) if parts else empty_text


def summarize_command(cmd: dict[str, Any] | None, translate: Callable[..., str]) -> str:
    """Return a concise localized action summary for gesture rows & hot-zone tooltips."""
    c = normalize_command(cmd)
    ctype = c["type"]
    if ctype == "hotkey":
        return format_hotkey_label(c["mods"], c["keys"], translate("summary.hotkey_empty"))
    if ctype == "send_text":
        snippet = c["text"].replace("\n", " ").strip()
        if len(snippet) > 28:
            snippet = snippet[:27] + "…"
        return translate("summary.send_text", text=snippet or "…")
    if ctype == "window_control":
        return translate(f"cmdview.winop_{c['op']}")
    if ctype == "task_switcher":
        return translate("cmd.task_switcher")
    if ctype == "audio_volume":
        return translate("summary.audio_volume", delta=c["delta"])
    if ctype == "web_search":
        return translate("summary.web_search", engine=c["engine_name"] or "Web")
    if ctype == "goto_url":
        url = c["url"].strip()
        if len(url) > 30:
            url = url[:29] + "…"
        return translate("summary.goto_url", url=url or "…")
    if ctype == "open_file":
        path = c["path"].strip()
        base = os.path.basename(path) if path else "…"
        return translate("summary.open_file", path=base)
    if ctype == "cmd":
        code = c["code"].strip()
        first = code.splitlines()[0].strip() if code else ""
        if first.startswith("#"):
            first = first.lstrip("#").strip()
        elif first.startswith("::"):
            first = first[2:].strip()
        if len(first) > 28:
            first = first[:27] + "…"
        return translate("summary.cmd", code=first or "…")
    if ctype == "lua_script":
        return translate("summary.lua_mods" if c["handle_modifiers"] else "summary.lua")
    if ctype == "pause":
        return translate("cmd.pause")
    return translate("common.unassigned")


# ---------------------------------------------------------------------------
# Defaults (Contract 4.1, 4.2 & FEATURE_SPEC §4.2)
# ---------------------------------------------------------------------------

def default_config() -> dict[str, Any]:
    """Return exact Contract 4.1 default config.json dictionary."""
    return {
        "schema_version": 1,
        "language": "zh-CN",
        "first_run": True,
        "auto_start": True,
        "tray_icon_visible": True,
        "trigger_buttons": 15,
        "enable_super_trigger": False,
        "enable_8_dir": True,
        "max_gesture_steps": 12,
        "initial_valid_move": 5,
        "effective_move": 20,
        "step_size": 3,
        "initial_stay_timeout": True,
        "initial_stay_timeout_ms": 200,
        "stay_timeout": False,
        "stay_timeout_ms": 500,
        "perform_normal_on_timeout": False,
        "prefer_cursor_window": True,
        "disable_in_fullscreen": False,
        "enable_hot_corners": True,
        "enable_rub_edges": True,
        "override_gnome_top_left_corner": False,
        "pause_hotkey": {"mods": ["ctrl", "alt", "shift"], "key": "W"},
        "view": {
            "show_path": True,
            "show_command_name": True,
            "fade_out": True,
            "main_path_color": "#27D9F8",
            "middle_btn_path_color": "#2DDD00",
            "x_btn_path_color": "#FF8040",
            "unrecognized_path_color": "#667999",
            "path_border_color": "#FFFFFF",
            "path_width": 4.0,
            "path_border_width": 2.0,
            "path_shadow_width": 4.0,
        },
    }


def _intent(
    slug: str,
    name_zh: str,
    name_en: str,
    lang: str,
    button: int,
    dirs: list[int],
    modifier: int,
    command: dict[str, Any],
    execute_on_modifier: bool = False,
) -> dict[str, Any]:
    return {
        "id": slug,
        "name": name_zh if lang == "zh-CN" else name_en,
        "gesture": {"button": button, "dirs": list(dirs), "modifier": modifier},
        "execute_on_modifier": execute_on_modifier,
        "command": command,
    }


def default_gestures(lang: str = "zh-CN") -> dict[str, Any]:
    """Return full Linux native preset library matching daemon/defaults.py, FEATURE_SPEC §4.2 and Contract 4.2."""
    is_zh = lang == "zh-CN"
    intents = [
        # --- Edit & Text ---
        _intent("global-copy", "复制", "Copy", lang, 1, [0], 0, {"type": "hotkey", "mods": ["ctrl"], "keys": ["C"]}),
        _intent("global-paste", "粘贴", "Paste", lang, 1, [4], 0, {"type": "hotkey", "mods": ["ctrl"], "keys": ["V"]}),
        _intent("global-paste-enter", "粘贴并回车", "Paste & Enter", lang, 1, [4], 8, {"type": "send_text", "text": "^v{enter}"}),
        _intent("global-cut", "剪切", "Cut", lang, 1, [0], 8, {"type": "hotkey", "mods": ["ctrl"], "keys": ["X"]}, True),
        _intent("global-undo", "撤销", "Undo", lang, 1, [4, 2, 0, 2, 4], 0, {"type": "hotkey", "mods": ["ctrl"], "keys": ["Z"]}),
        _intent("global-backspace", "退格", "Backspace", lang, 1, [6, 2], 0, {"type": "hotkey", "mods": [], "keys": ["BackSpace"]}),
        _intent("global-delete", "删除", "Delete", lang, 1, [6, 2, 6, 2], 0, {"type": "hotkey", "mods": [], "keys": ["Delete"]}),
        _intent("global-enter", "回车", "Enter", lang, 1, [4, 2, 4], 0, {"type": "hotkey", "mods": [], "keys": ["Return"]}),
        _intent(
            "global-web-search", "Web 搜索", "Web Search", lang, 1, [0, 4], 0,
            {
                "type": "web_search",
                "engine_name": "必应" if is_zh else "Bing",
                "url_template": "https://www.bing.com/search?q={0}",
                "browser_cmd": "",
            },
        ),
        # --- Window & Desktop ---
        _intent("global-maximize-restore", "最大化/还原", "Maximize / Restore", lang, 1, [1], 0, {"type": "window_control", "op": "maximize_restore"}),
        _intent("global-minimize", "最小化", "Minimize", lang, 1, [5], 0, {"type": "window_control", "op": "minimize"}),
        _intent("global-fullscreen", "全屏", "Fullscreen", lang, 1, [1], 4, {"type": "hotkey", "mods": [], "keys": ["F11"]}, True),
        _intent("global-close-tab-window", "关闭标签/窗口", "Close Tab / Window", lang, 1, [4, 2], 0, {"type": "hotkey", "mods": ["ctrl"], "keys": ["W"]}),
        _intent("global-quit-app", "退出应用", "Quit Application", lang, 1, [4, 6], 0, {"type": "hotkey", "mods": ["alt"], "keys": ["F4"]}),
        _intent(
            "global-force-kill", "强制结束进程", "Force Kill Process", lang, 1, [4, 6], 8,
            {
                "type": "cmd",
                "code": '# 强制结束进程\nkill -9 "$WG_PROCID"' if is_zh else '# Force Kill Process\nkill -9 "$WG_PROCID"',
                "show_window": False,
                "auto_working_dir": False,
            },
        ),
        _intent("global-toggle-top-most", "窗口置顶", "Always on Top", lang, 1, [0, 2, 0], 0, {"type": "window_control", "op": "toggle_top_most"}),
        _intent("global-activities", "活动概览/开始", "Activities Overview", lang, 1, [7], 0, {"type": "hotkey", "mods": ["super"], "keys": []}),
        _intent("global-show-desktop", "显示桌面", "Show Desktop", lang, 1, [3], 0, {"type": "hotkey", "mods": ["super"], "keys": ["D"]}),
        _intent("global-switch-last-window", "切换上一个窗口", "Switch Last Window", lang, 1, [2, 4, 2], 0, {"type": "hotkey", "mods": ["alt"], "keys": ["Tab"]}),
        _intent("global-task-switcher-up", "交互式任务切换（上滚）", "Task Switcher (Wheel Up)", lang, 1, [2, 4, 2], 1, {"type": "task_switcher"}, True),
        _intent("global-task-switcher-down", "交互式任务切换（下滚）", "Task Switcher (Wheel Down)", lang, 1, [2, 4, 2], 2, {"type": "task_switcher"}, True),
        _intent("global-next-workspace", "下一个工作区", "Next Workspace", lang, 4, [2], 0, {"type": "hotkey", "mods": ["ctrl", "alt"], "keys": ["Right"]}),
        _intent("global-prev-workspace", "上一个工作区", "Previous Workspace", lang, 4, [6], 0, {"type": "hotkey", "mods": ["ctrl", "alt"], "keys": ["Left"]}),
        # --- Navigation & Zoom ---
        _intent("global-forward", "前进", "Forward", lang, 1, [2], 0, {"type": "hotkey", "mods": ["alt"], "keys": ["Right"]}),
        _intent("global-back", "后退", "Back", lang, 1, [6], 0, {"type": "hotkey", "mods": ["alt"], "keys": ["Left"]}),
        _intent("global-address-bar", "地址栏", "Address Bar", lang, 1, [2, 0], 0, {"type": "hotkey", "mods": ["ctrl"], "keys": ["L"]}),
        _intent("global-bookmark", "添加书签", "Bookmark", lang, 1, [2, 0], 4, {"type": "hotkey", "mods": ["ctrl"], "keys": ["D"]}),
        _intent("global-new-tab", "新标签", "New Tab", lang, 1, [2, 4], 0, {"type": "hotkey", "mods": ["ctrl"], "keys": ["T"]}),
        _intent("global-reopen-tab", "恢复关闭标签", "Reopen Closed Tab", lang, 1, [2, 4], 8, {"type": "hotkey", "mods": ["ctrl", "shift"], "keys": ["T"]}, True),
        _intent("global-refresh", "刷新", "Refresh", lang, 1, [6, 0, 2], 0, {"type": "hotkey", "mods": [], "keys": ["F5"]}),
        _intent("global-hard-refresh", "强制刷新", "Hard Refresh", lang, 1, [6, 0, 2], 8, {"type": "hotkey", "mods": ["ctrl", "shift"], "keys": ["R"]}),
        _intent("global-scroll-top", "跳到顶部", "Scroll to Top", lang, 1, [6, 0], 0, {"type": "hotkey", "mods": [], "keys": ["Home"]}),
        _intent("global-scroll-bottom", "跳到底部", "Scroll to Bottom", lang, 1, [6, 4], 0, {"type": "hotkey", "mods": [], "keys": ["End"]}),
        _intent("global-prev-tab", "上一标签", "Previous Tab", lang, 1, [], 1, {"type": "hotkey", "mods": ["ctrl", "shift"], "keys": ["Tab"]}, True),
        _intent("global-next-tab", "下一标签", "Next Tab", lang, 1, [], 2, {"type": "hotkey", "mods": ["ctrl"], "keys": ["Tab"]}, True),
        _intent("global-quick-new-tab", "新标签", "New Tab", lang, 1, [], 8, {"type": "hotkey", "mods": ["ctrl"], "keys": ["T"]}, True),
        _intent("global-quick-close-tab", "关闭标签", "Close Tab", lang, 1, [], 4, {"type": "hotkey", "mods": ["ctrl"], "keys": ["W"]}, True),
        _intent("global-zoom-in", "放大", "Zoom In", lang, 1, [0], 1, {"type": "hotkey", "mods": ["ctrl"], "keys": ["Equal"]}, True),
        _intent("global-zoom-out", "缩小", "Zoom Out", lang, 1, [0], 2, {"type": "hotkey", "mods": ["ctrl"], "keys": ["Minus"]}, True),
        _intent("global-zoom-reset", "重置缩放", "Reset Zoom", lang, 1, [0], 4, {"type": "hotkey", "mods": ["ctrl"], "keys": ["0"]}, True),
        # --- Media & Volume ---
        _intent("global-mute-toggle", "静音切换", "Toggle Mute", lang, 1, [0, 2, 4], 0, {"type": "audio_volume", "delta": 4}),
        _intent("global-volume-up", "音量增大", "Volume Up", lang, 1, [0, 2, 4], 1, {"type": "audio_volume", "delta": 4}, True),
        _intent("global-volume-down", "音量减小", "Volume Down", lang, 1, [0, 2, 4], 2, {"type": "audio_volume", "delta": 4}, True),
        _intent("global-media-play-pause", "播放/暂停", "Play / Pause", lang, 1, [4, 2, 0, 2], 4, {"type": "hotkey", "mods": [], "keys": ["XF86AudioPlay"]}, True),
        _intent("global-media-prev", "上一曲", "Previous Track", lang, 1, [4, 2, 0, 2], 1, {"type": "hotkey", "mods": [], "keys": ["XF86AudioPrev"]}, True),
        _intent("global-media-next", "下一曲", "Next Track", lang, 1, [4, 2, 0, 2], 2, {"type": "hotkey", "mods": [], "keys": ["XF86AudioNext"]}, True),
    ]

    apps = [
        {
            "id": "app-ptyxis",
            "name": "终端 (Ptyxis)" if is_zh else "Terminal (Ptyxis)",
            "icon_name": "org.gnome.Ptyxis",
            "match": {
                "app_id": "org.gnome.Ptyxis",
                "wm_class": "ptyxis",
                "exe_path": "",
            },
            "enabled": True,
            "inherit_global": True,
            "intents": [
                _intent("ptyxis-copy", "终端复制", "Terminal Copy", lang, 1, [0], 0, {"type": "hotkey", "mods": ["ctrl", "shift"], "keys": ["C"]}),
                _intent("ptyxis-paste", "终端粘贴", "Terminal Paste", lang, 1, [4], 0, {"type": "hotkey", "mods": ["ctrl", "shift"], "keys": ["V"]}),
            ],
        },
        {
            "id": "app-gnome-terminal",
            "name": "GNOME 终端" if is_zh else "GNOME Terminal",
            "icon_name": "org.gnome.Terminal",
            "match": {
                "app_id": "org.gnome.Terminal",
                "wm_class": "gnome-terminal-server",
                "exe_path": "",
            },
            "enabled": True,
            "inherit_global": True,
            "intents": [
                _intent("gnome-term-copy", "终端复制", "Terminal Copy", lang, 1, [0], 0, {"type": "hotkey", "mods": ["ctrl", "shift"], "keys": ["C"]}),
                _intent("gnome-term-paste", "终端粘贴", "Terminal Paste", lang, 1, [4], 0, {"type": "hotkey", "mods": ["ctrl", "shift"], "keys": ["V"]}),
            ],
        },
        {
            "id": "app-nautilus",
            "name": "文件管理器 (Nautilus)" if is_zh else "Files (Nautilus)",
            "icon_name": "org.gnome.Nautilus",
            "match": {
                "app_id": "org.gnome.Nautilus",
                "wm_class": "org.gnome.Nautilus",
                "exe_path": "",
            },
            "enabled": True,
            "inherit_global": True,
            "intents": [
                _intent("nautilus-new-window", "新窗口", "New Window", lang, 1, [2, 4], 0, {"type": "hotkey", "mods": ["ctrl"], "keys": ["N"]}),
                _intent("nautilus-rename", "重命名", "Rename", lang, 1, [0, 2], 0, {"type": "hotkey", "mods": [], "keys": ["F2"]}),
            ],
        },
    ]

    return {
        "schema_version": 1,
        "global": {
            "enabled": True,
            "intents": intents,
        },
        "apps": apps,
        "hot_corners": {
            "left_bottom": {"type": "hotkey", "mods": ["super"], "keys": []},
            "left_top": {"type": "hotkey", "mods": ["alt"], "keys": ["Tab"]},
            "right_top": {"type": "hotkey", "mods": ["super"], "keys": ["Tab"]},
            "right_bottom": {"type": "hotkey", "mods": ["super"], "keys": ["D"]},
        },
        "rub_edges": {
            "left": {
                "type": "cmd",
                "code": "# 设置\ngnome-control-center" if is_zh else "# Settings\ngnome-control-center",
                "show_window": False,
                "auto_working_dir": False,
            },
            "top": {
                "type": "cmd",
                "code": "# 锁屏\nloginctl lock-session" if is_zh else "# Lock Screen\nloginctl lock-session",
                "show_window": False,
                "auto_working_dir": False,
            },
            "right": {
                "type": "cmd",
                "code": "# 系统监视器\ngnome-system-monitor" if is_zh else "# System Monitor\ngnome-system-monitor",
                "show_window": False,
                "auto_working_dir": False,
            },
            "bottom": {"type": "do_nothing"},
        },
    }


def _deep_merge(base: dict[str, Any], override: dict[str, Any]) -> dict[str, Any]:
    result = copy.deepcopy(base)
    for k, v in override.items():
        if k in result and isinstance(result[k], dict) and isinstance(v, dict):
            result[k] = _deep_merge(result[k], v)
        else:
            result[k] = copy.deepcopy(v)
    return result


def normalize_intent(raw: dict[str, Any]) -> dict[str, Any]:
    return {
        "id": str(raw.get("id") or f"intent-{uuid.uuid4().hex[:8]}"),
        "name": str(raw.get("name", "")),
        "gesture": normalize_gesture(raw.get("gesture")),
        "execute_on_modifier": bool(raw.get("execute_on_modifier", False)),
        "command": normalize_command(raw.get("command")),
    }


def normalize_app_entry(raw: dict[str, Any]) -> dict[str, Any]:
    match_in = raw.get("match") if isinstance(raw.get("match"), dict) else {}
    intents_raw = raw.get("intents") if isinstance(raw.get("intents"), list) else []
    return {
        "id": str(raw.get("id") or f"app-{uuid.uuid4().hex[:8]}"),
        "name": str(raw.get("name", "Application")),
        "icon_name": str(raw.get("icon_name", "application-x-executable")),
        "match": {
            "app_id": str(match_in.get("app_id", "")),
            "wm_class": str(match_in.get("wm_class", "")),
            "exe_path": str(match_in.get("exe_path", "")),
        },
        "enabled": bool(raw.get("enabled", True)),
        "inherit_global": bool(raw.get("inherit_global", True)),
        "intents": [normalize_intent(it) for it in intents_raw if isinstance(it, dict)],
    }


def normalize_gestures_doc(raw: dict[str, Any] | None, lang: str = "zh-CN") -> dict[str, Any]:
    defaults = default_gestures(lang)
    if not isinstance(raw, dict):
        return defaults
    global_in = raw.get("global") if isinstance(raw.get("global"), dict) else defaults["global"]
    g_intents = global_in.get("intents") if isinstance(global_in.get("intents"), list) else []
    apps_in = raw.get("apps") if isinstance(raw.get("apps"), list) else []

    hc_in = raw.get("hot_corners") if isinstance(raw.get("hot_corners"), dict) else {}
    hot_corners = {
        key: normalize_command(hc_in.get(key, defaults["hot_corners"][key]))
        for key in HOT_CORNER_KEYS
    }

    re_in = raw.get("rub_edges") if isinstance(raw.get("rub_edges"), dict) else {}
    rub_edges = {
        key: normalize_command(re_in.get(key, defaults["rub_edges"][key]))
        for key in RUB_EDGE_KEYS
    }

    return {
        "schema_version": 1,
        "global": {
            "enabled": bool(global_in.get("enabled", True)),
            "intents": [normalize_intent(it) for it in g_intents if isinstance(it, dict)],
        },
        "apps": [normalize_app_entry(a) for a in apps_in if isinstance(a, dict)],
        "hot_corners": hot_corners,
        "rub_edges": rub_edges,
    }


# ---------------------------------------------------------------------------
# Atomic ConfigStore
# ---------------------------------------------------------------------------

def get_config_dir() -> Path:
    """Resolve configuration directory ($WGESTURES_CONFIG_DIR or $XDG_CONFIG_HOME/wgestures-linux)."""
    env_override = os.environ.get("WGESTURES_CONFIG_DIR")
    if env_override:
        return Path(env_override).expanduser()
    xdg = os.environ.get("XDG_CONFIG_HOME")
    base = Path(xdg) if xdg else (Path.home() / ".config")
    return base / "wgestures-linux"


@contextmanager
def config_file_lock(config_dir: Path, exclusive: bool = True) -> Iterator[None]:
    """Acquire shared/exclusive POSIX flock (with safe Windows thread-lock fallback) matching daemon."""
    config_dir.mkdir(parents=True, exist_ok=True)
    lock_path = config_dir / ".config.lock"
    key = str(lock_path.resolve())
    with _FALLBACK_LOCK_GUARD:
        tlock = _FALLBACK_LOCKS.setdefault(key, threading.RLock())

    with tlock:
        if _fcntl is not None:
            fh = open(lock_path, "a+b")
            try:
                mode = _fcntl.LOCK_EX if exclusive else _fcntl.LOCK_SH
                _fcntl.flock(fh.fileno(), mode)
                try:
                    yield
                finally:
                    try:
                        _fcntl.flock(fh.fileno(), _fcntl.LOCK_UN)
                    except OSError:
                        pass
            finally:
                fh.close()
            return

        if _msvcrt is not None:
            fh = open(lock_path, "a+b")
            try:
                if fh.tell() == 0:
                    fh.write(b"\0")
                    fh.flush()
                fh.seek(0)
                _msvcrt.locking(fh.fileno(), _msvcrt.LK_LOCK, 1)
                try:
                    yield
                finally:
                    try:
                        fh.seek(0)
                        _msvcrt.locking(fh.fileno(), _msvcrt.LK_UNLCK, 1)
                    except OSError:
                        pass
            finally:
                fh.close()
            return

        yield


def _atomic_write_json(path: Path, payload: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    text = json.dumps(payload, ensure_ascii=False, indent=2) + "\n"
    raw = text.replace("\r\n", "\n").encode("utf-8")
    with config_file_lock(path.parent, exclusive=True):
        fd, tmp_name = tempfile.mkstemp(prefix=f".{path.name}.", suffix=".tmp", dir=str(path.parent))
        tmp_path = Path(tmp_name)
        try:
            with os.fdopen(fd, "wb") as fh:
                fh.write(raw)
                fh.flush()
                os.fsync(fh.fileno())
            os.replace(tmp_path, path)
        except Exception:
            try:
                tmp_path.unlink(missing_ok=True)
            except OSError:
                pass
            raise


class ConfigStore:
    """Manages ~/.config/wgestures-linux/{config,gestures}.json with atomic saves and D-Bus sync."""

    def __init__(
        self,
        config_dir: Path | None = None,
        on_saved: Callable[[], None] | None = None,
    ) -> None:
        self.config_dir = config_dir or get_config_dir()
        self.config_path = self.config_dir / "config.json"
        self.gestures_path = self.config_dir / "gestures.json"
        self._on_saved = on_saved
        self.config: dict[str, Any] = default_config()
        self.gestures: dict[str, Any] = default_gestures(self.config["language"])

    def set_on_saved(self, callback: Callable[[], None] | None) -> None:
        self._on_saved = callback

    def load(self) -> tuple[dict[str, Any], dict[str, Any]]:
        """Load config.json & gestures.json under shared flock, filling any missing schema fields cleanly."""
        base_cfg = default_config()
        raw_cfg: Any = None
        raw_g: Any = None
        if self.config_dir.exists():
            with config_file_lock(self.config_dir, exclusive=False):
                if self.config_path.is_file():
                    try:
                        raw_cfg = json.loads(self.config_path.read_text(encoding="utf-8"))
                    except Exception:
                        raw_cfg = None
                if self.gestures_path.is_file():
                    try:
                        raw_g = json.loads(self.gestures_path.read_text(encoding="utf-8"))
                    except Exception:
                        raw_g = None

        if isinstance(raw_cfg, dict):
            base_cfg = _deep_merge(base_cfg, raw_cfg)
        base_cfg["schema_version"] = 1
        self.config = base_cfg

        lang = str(self.config.get("language", "zh-CN"))
        if raw_g is not None:
            try:
                self.gestures = normalize_gestures_doc(raw_g, lang=lang)
            except Exception:
                self.gestures = default_gestures(lang)
        else:
            self.gestures = default_gestures(lang)

        return self.config, self.gestures

    def save_config(self, notify: bool = True) -> None:
        self.config["schema_version"] = 1
        _atomic_write_json(self.config_path, self.config)
        if notify and self._on_saved:
            self._on_saved()

    def save_gestures(self, notify: bool = True) -> None:
        self.gestures["schema_version"] = 1
        _atomic_write_json(self.gestures_path, self.gestures)
        if notify and self._on_saved:
            self._on_saved()

    def save_all(self, notify: bool = True) -> None:
        self.save_config(notify=False)
        self.save_gestures(notify=notify)

    def reset_default_gestures(self, lang: str | None = None, notify: bool = True) -> dict[str, Any]:
        target_lang = lang or str(self.config.get("language", "zh-CN"))
        self.gestures = default_gestures(target_lang)
        self.save_gestures(notify=notify)
        return self.gestures

    def export_native_json(self, dest: Path) -> None:
        """Export native Linux config + gestures backup bundle (.json)."""
        bundle = {
            "format": "wgestures-linux-backup",
            "schema_version": 1,
            "exported_at": datetime.datetime.now(datetime.timezone.utc).isoformat(),
            "config": copy.deepcopy(self.config),
            "gestures": copy.deepcopy(self.gestures),
        }
        _atomic_write_json(dest, bundle)

    def import_native_json(self, src: Path, mode: str = "merge", notify: bool = True) -> None:
        """Import native Linux JSON backup bundle or gestures.json (mode='merge' | 'replace')."""
        suffix = src.suffix.lower()
        if suffix in (".wg2", ".wgb"):
            raise ValueError("Windows .wg2/.wgb legacy files are not supported; use native JSON.")

        raw = json.loads(src.read_text(encoding="utf-8"))
        if not isinstance(raw, dict):
            raise ValueError("Invalid JSON root object.")

        lang = str(self.config.get("language", "zh-CN"))
        incoming_cfg: dict[str, Any] | None = None
        if raw.get("format") == "wgestures-linux-backup":
            if isinstance(raw.get("config"), dict):
                incoming_cfg = _deep_merge(default_config(), raw["config"])
            incoming_g = normalize_gestures_doc(raw.get("gestures"), lang=lang)
        elif "global" in raw or "apps" in raw:
            incoming_g = normalize_gestures_doc(raw, lang=lang)
        else:
            raise ValueError("Unrecognized WGestures JSON structure.")

        if mode == "replace":
            if incoming_cfg is not None:
                self.config = incoming_cfg
            self.gestures = incoming_g
            self.save_all(notify=notify)
            return

        # Merge mode: append non-conflicting global intents and merge/append apps
        existing_global = self.gestures["global"]["intents"]
        for it in incoming_g["global"]["intents"]:
            if find_gesture_conflict(existing_global, it["gesture"]) is None:
                item = copy.deepcopy(it)
                item["id"] = f"intent-{uuid.uuid4().hex[:8]}"
                existing_global.append(item)

        existing_apps = self.gestures["apps"]
        by_match = {
            (a["match"]["app_id"], a["match"]["wm_class"], a["match"]["exe_path"]): a
            for a in existing_apps
        }
        for app in incoming_g["apps"]:
            mkey = (app["match"]["app_id"], app["match"]["wm_class"], app["match"]["exe_path"])
            target_app = by_match.get(mkey)
            if target_app is None:
                new_app = copy.deepcopy(app)
                new_app["id"] = f"app-{uuid.uuid4().hex[:8]}"
                existing_apps.append(new_app)
                by_match[mkey] = new_app
            else:
                for it in app["intents"]:
                    if find_gesture_conflict(target_app["intents"], it["gesture"]) is None:
                        item = copy.deepcopy(it)
                        item["id"] = f"intent-{uuid.uuid4().hex[:8]}"
                        target_app["intents"].append(item)

        # Fill unassigned hot corners / rub edges from incoming
        for k in HOT_CORNER_KEYS:
            if self.gestures["hot_corners"].get(k, {}).get("type") == "do_nothing":
                self.gestures["hot_corners"][k] = copy.deepcopy(incoming_g["hot_corners"][k])
        for k in RUB_EDGE_KEYS:
            if self.gestures["rub_edges"].get(k, {}).get("type") == "do_nothing":
                self.gestures["rub_edges"][k] = copy.deepcopy(incoming_g["rub_edges"][k])

        self.save_gestures(notify=notify)

    def _has_systemd_user_unit(self, config_root: Path) -> bool:
        """Return True if wgestures-daemon.service is installed for systemd --user."""
        candidates = [config_root / "systemd" / "user" / "wgestures-daemon.service"]
        # Only inspect system-wide user unit paths when XDG_CONFIG_HOME is not redirected to a custom test dir
        if not os.environ.get("XDG_CONFIG_HOME"):
            candidates.extend([
                Path("/etc/systemd/user/wgestures-daemon.service"),
                Path("/usr/lib/systemd/user/wgestures-daemon.service"),
                Path("/usr/local/lib/systemd/user/wgestures-daemon.service"),
            ])
        return any(p.is_file() for p in candidates)

    def sync_autostart(self, enabled: bool) -> None:
        """Synchronize login autostart without launching duplicate daemon instances.

        Prefers `systemctl --user enable/disable wgestures-daemon.service` when the
        systemd user unit is installed (removing any redundant XDG autostart entry),
        and falls back cleanly to `$XDG_CONFIG_HOME/autostart/wgestures-linux.desktop`
        when systemd --user is unavailable.
        """
        xdg = os.environ.get("XDG_CONFIG_HOME")
        config_root = Path(xdg) if xdg else (Path.home() / ".config")
        autostart_dir = config_root / "autostart"
        target = autostart_dir / "wgestures-linux.desktop"

        systemctl = shutil.which("systemctl")
        if systemctl and self._has_systemd_user_unit(config_root):
            action = "enable" if enabled else "disable"
            try:
                proc = subprocess.run(
                    [systemctl, "--user", action, "wgestures-daemon.service"],
                    stdout=subprocess.DEVNULL,
                    stderr=subprocess.DEVNULL,
                    timeout=3,
                    check=False,
                )
                if proc.returncode == 0:
                    # Deduplicate: never leave an XDG autostart entry alongside systemd --user
                    try:
                        if target.exists():
                            target.unlink()
                    except OSError:
                        pass
                    return
            except OSError:
                pass

        if not enabled:
            try:
                if target.exists():
                    target.unlink()
            except OSError:
                pass
            return

        autostart_dir.mkdir(parents=True, exist_ok=True)
        tmpl = asset_path("wgestures-autostart.desktop.tmpl")
        daemon_bin = shutil.which("wgestures-daemon") or "/usr/local/bin/wgestures-daemon"
        icon_file = asset_path("icons", "wgestures-logo.svg")
        icon_val = str(icon_file) if icon_file.is_file() else "wgestures-logo"
        if tmpl.is_file():
            content = tmpl.read_text(encoding="utf-8")
            content = content.replace("@WGESTURES_DAEMON_BIN@", daemon_bin)
            content = content.replace("@WGESTURES_ICON@", icon_val)
        else:
            content = (
                "[Desktop Entry]\n"
                "Type=Application\n"
                "Name=WGestures Daemon\n"
                f"Exec={daemon_bin}\n"
                f"Icon={icon_val}\n"
                "NoDisplay=true\n"
                "X-GNOME-Autostart-enabled=true\n"
            )
        with open(target, "w", encoding="utf-8", newline="\n") as fh:
            fh.write(content)
