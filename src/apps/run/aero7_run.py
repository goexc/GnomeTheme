#!/usr/bin/env python3
"""
Aero7 Run - 1:1 Windows 7 Ultimate Run Dialog (Win+R / Super+R)
Engineered natively for AlmaLinux 10 (GNOME 47-49 / GTK 4.16 / PyGObject).

Features:
  - Authentic fixed 504x252 (ADR-0003 Win7 125% @ 100% scale) Windows 7 Ultimate Run dialog with
    Aero7 frosted glass frame and single crystal-red [x] close button
  - Pure-white upper content area with 40x40 color icon, wrapped Windows 7 prompt,
    editable history ComboBox (persistent MRU in ~/.config/aero7-run-history.json,
    inline dropdown popover, Up/Down arrow history cycling, Tab completion), and
    subtle inline error banner for unknown commands
  - Classic #f0f0f0 gray dialog footer with right-aligned OK / Cancel / Browse...
    pushbuttons (Aero7FileDialog for Browse...)
  - Smart Windows 7 -> AlmaLinux 10 command resolver (aliases with/without .exe,
    shell: URIs, local folders -> aero7-explorer, URLs & files -> default handler,
    and full Linux CLI command execution)
  - Full 5-language support (en, zh-CN, zh-TW, ja, ko) synced live to GSettings
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
import json
import math
import os
import re
import shlex
import shutil
import subprocess
import sys
import tempfile
import threading
import time
from pathlib import Path
from typing import Any

import cairo
import gi

gi.require_version("Gtk", "4.0")
gi.require_version("Gdk", "4.0")
gi.require_version("Gio", "2.0")
gi.require_version("Pango", "1.0")

from gi.repository import Gdk, Gio, GLib, Gtk, Pango  # noqa: E402

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from common.aero7_window import (  # noqa: E402
    Aero7AppWindow,
    BaseI18n,
    Win32ComboBox,
    Win32MenuPopover,
    open_file_dialog,
)
try:
    from common.aero7_dialogs import find_common_ui_asset as _find_common_ui_asset  # noqa: E402
except Exception:
    _find_common_ui_asset = None


APP_ID = "org.aero7.Run"
HISTORY_PATH = Path.home() / ".config" / "aero7-run-history.json"
MAX_HISTORY = 25


# ---------------------------------------------------------------------------
# 5-Language Localization (Windows 7 Ultimate Authentic Strings)
# ---------------------------------------------------------------------------

RUN_STRINGS: dict[str, dict[str, str]] = {
    "en": {
        "title": "Run",
        "desc": "Type the name of a program, folder, document, or Internet resource, and Aero7 will open it for you.",
        "open_label": "_Open:",
        "btn.ok": "OK",
        "btn.cancel": "Cancel",
        "btn.browse": "_Browse...",
        "admin_toggle": "Create this task with administrative privileges.",
        "history.empty": "No recent commands",
        "history.clear": "Clear Recent History",
        "browse.title": "Browse",
        "browse.filter.all": "All Files (*)",
        "browse.filter.programs": "Programs & Scripts",
        "err.not_found": "Aero7 cannot find '{cmd}'. Make sure you typed the name correctly, and then try again.",
        "err.launch_failed": "Unable to open '{cmd}': {detail}",
    },
    "zh-CN": {
        "title": "运行",
        "desc": "Aero7 将根据您所输入的名称，为您打开相应的程序、文件夹、文档或 Internet 资源。",
        "open_label": "打开(_O):",
        "btn.ok": "确定",
        "btn.cancel": "取消",
        "btn.browse": "浏览(_B)...",
        "admin_toggle": "使用管理权限创建此任务。",
        "history.empty": "无最近运行记录",
        "history.clear": "清除历史记录",
        "browse.title": "浏览",
        "browse.filter.all": "所有文件 (*)",
        "browse.filter.programs": "程序和脚本",
        "err.not_found": "Aero7 找不到“{cmd}”。请确定文件名是否正确后，再试一次。",
        "err.launch_failed": "无法打开“{cmd}”：{detail}",
    },
    "zh-TW": {
        "title": "執行",
        "desc": "輸入程式、資料夾、文件或網際網路資源的名稱，Aero7 會自動為您開啟。",
        "open_label": "開啟(_O):",
        "btn.ok": "確定",
        "btn.cancel": "取消",
        "btn.browse": "瀏覽(_B)...",
        "admin_toggle": "以系統管理權限建立此工作。",
        "history.empty": "沒有最近的執行紀錄",
        "history.clear": "清除最近紀錄",
        "browse.title": "瀏覽",
        "browse.filter.all": "所有檔案 (*)",
        "browse.filter.programs": "程式與指令碼",
        "err.not_found": "Aero7 找不到 '{cmd}'。請確定您輸入的名稱正確，然後再試一次。",
        "err.launch_failed": "無法開啟 '{cmd}'：{detail}",
    },
    "ja": {
        "title": "ファイル名を指定して実行",
        "desc": "実行するプログラム名、または開くフォルダーやドキュメント名、インターネット リソース名を入力してください。",
        "open_label": "名前(_O):",
        "btn.ok": "OK",
        "btn.cancel": "キャンセル",
        "btn.browse": "参照(_B)...",
        "admin_toggle": "このタスクに管理者特権を付与して作成します。",
        "history.empty": "最近の履歴はありません",
        "history.clear": "最近の履歴をクリア",
        "browse.title": "参照",
        "browse.filter.all": "すべてのファイル (*)",
        "browse.filter.programs": "プログラムとスクリプト",
        "err.not_found": "'{cmd}' が見つかりません。名前を正しく入力したかどうかを確認してから、やり直してください。",
        "err.launch_failed": "'{cmd}' を開けません: {detail}",
    },
    "ko": {
        "title": "실행",
        "desc": "열려는 프로그램, 폴더, 문서 또는 인터넷 리소스 이름을 입력하면 Aero7에서 해당 리소스를 엽니다.",
        "open_label": "열기(_O):",
        "btn.ok": "확인",
        "btn.cancel": "취소",
        "btn.browse": "찾아보기(_B)...",
        "admin_toggle": "관리자 권한으로 이 작업을 만듭니다.",
        "history.empty": "최근 실행 기록이 없습니다",
        "history.clear": "최근 실행 기록 지우기",
        "browse.title": "찾아보기",
        "browse.filter.all": "모든 파일 (*)",
        "browse.filter.programs": "프로그램 및 스크립트",
        "err.not_found": "Aero7에서 '{cmd}'을(를) 찾을 수 없습니다. 이름을 올바르게 입력했는지 확인하고 다시 시도하십시오.",
        "err.launch_failed": "'{cmd}'을(를) 열 수 없습니다: {detail}",
    },
}


# ---------------------------------------------------------------------------
# Persistent MRU Command History (~/.config/aero7-run-history.json)
# ---------------------------------------------------------------------------

def load_history() -> list[str]:
    if not HISTORY_PATH.is_file():
        return []
    try:
        raw = json.loads(HISTORY_PATH.read_text(encoding="utf-8"))
    except Exception:
        return []
    if isinstance(raw, dict):
        raw = raw.get("history", [])
    if not isinstance(raw, list):
        return []
    seen: set[str] = set()
    cleaned: list[str] = []
    for item in raw:
        if isinstance(item, str):
            val = item.strip()
            if val and val not in seen:
                seen.add(val)
                cleaned.append(val)
                if len(cleaned) >= MAX_HISTORY:
                    break
    return cleaned


def save_history(items: list[str]) -> None:
    tmp_path: str | None = None
    try:
        HISTORY_PATH.parent.mkdir(parents=True, exist_ok=True)
        payload = json.dumps(items[:MAX_HISTORY], ensure_ascii=False, indent=2) + "\n"
        fd, tmp_path = tempfile.mkstemp(
            dir=str(HISTORY_PATH.parent),
            prefix=".aero7-run-hist-",
            suffix=".tmp",
        )
        with os.fdopen(fd, "w", encoding="utf-8", newline="\n") as fh:
            fh.write(payload)
            fh.flush()
        os.replace(tmp_path, HISTORY_PATH)
        tmp_path = None
    except Exception:
        if tmp_path:
            try:
                os.unlink(tmp_path)
            except OSError:
                pass


def record_history(items: list[str], command: str) -> list[str]:
    cmd = command.strip()
    if not cmd:
        return items
    updated = [cmd] + [x for x in items if x != cmd]
    updated = updated[:MAX_HISTORY]
    save_history(updated)
    return updated


# ---------------------------------------------------------------------------
# Smart Windows 7 -> AlmaLinux 10 Command Resolver
# ---------------------------------------------------------------------------

_EXPLORER_CANDIDATES: tuple[str, ...] = (
    "~/.local/bin/aero7-explorer",
    "aero7-explorer",
    "nautilus",
)

# Alias table: canonical command key -> (candidate executables, fixed prefix args)
_WIN_ALIASES: dict[str, tuple[tuple[str, ...], tuple[str, ...]]] = {
    "explorer": (_EXPLORER_CANDIDATES, ()),
    "cmd": (("~/.local/bin/aero7-cmd", "aero7-cmd", "ptyxis", "kgx", "gnome-terminal", "xterm"), ()),
    "powershell": (("~/.local/bin/aero7-cmd", "aero7-cmd", "ptyxis", "kgx", "gnome-terminal", "xterm"), ()),
    "wt": (("~/.local/bin/aero7-cmd", "aero7-cmd", "ptyxis", "kgx", "gnome-terminal", "xterm"), ()),
    "notepad": (("~/.local/bin/aero7-notepad", "aero7-notepad", "gnome-text-editor", "gedit"), ()),
    "calc": (("~/.local/bin/aero7-calc", "aero7-calc", "gnome-calculator"), ()),
    "taskmgr": (("~/.local/bin/aero7-taskmgr", "aero7-taskmgr", "gnome-system-monitor"), ()),
    "photoviewer": (("~/.local/bin/aero7-photoviewer", "aero7-photoviewer", "loupe", "eog"), ()),
    "mspaint": (("~/.local/bin/aero7-photoviewer", "aero7-photoviewer", "loupe", "eog"), ()),
    "control": (("~/.local/bin/aero7-control-panel", "aero7-control-panel", "gnome-control-center"), ()),
    "aero7": (("gnome-extensions",), ("prefs", "aero7-glass@aero7-theme")),
    "personalize": (("~/.local/bin/aero7-control-panel", "aero7-control-panel"), ("--page=personalization",)),
    "desk.cpl": (("~/.local/bin/aero7-control-panel", "aero7-control-panel"), ("--page=personalization",)),
    "iexplore": (("firefox", "chromium", "google-chrome"), ()),
    "msedge": (("firefox", "chromium", "google-chrome"), ()),
    "firefox": (("firefox", "chromium", "google-chrome"), ()),
    "ncpa.cpl": (("~/.local/bin/aero7-control-panel", "aero7-control-panel"), ("--page=network",)),
    "mmsys.cpl": (("~/.local/bin/aero7-control-panel", "aero7-control-panel"), ("--page=sound",)),
    "main.cpl": (("~/.local/bin/aero7-control-panel", "aero7-control-panel"), ("--page=mouse",)),
    "sysdm.cpl": (("~/.local/bin/aero7-control-panel", "aero7-control-panel"), ("--page=system",)),
    "timedate.cpl": (("~/.local/bin/aero7-control-panel", "aero7-control-panel"), ("--page=region",)),
    "intl.cpl": (("~/.local/bin/aero7-control-panel", "aero7-control-panel"), ("--page=region",)),
    "powercfg.cpl": (("~/.local/bin/aero7-control-panel", "aero7-control-panel"), ("--page=power",)),
    "nusrmgr.cpl": (("~/.local/bin/aero7-control-panel", "aero7-control-panel"), ("--page=users",)),
    "fonts": (("~/.local/bin/aero7-control-panel", "aero7-control-panel"), ("--page=fonts",)),
    "dpiscaling": (("~/.local/bin/aero7-control-panel", "aero7-control-panel"), ("--page=display",)),
    "taskbar": (("~/.local/bin/aero7-control-panel", "aero7-control-panel"), ("--dialog=taskbar-props",)),
    "taskbar.cpl": (("~/.local/bin/aero7-control-panel", "aero7-control-panel"), ("--dialog=taskbar-props",)),
    "services.msc": (("~/.local/bin/aero7-taskmgr", "aero7-taskmgr"), ("--tab=services",)),
    "devmgmt.msc": (("~/.local/bin/aero7-control-panel", "aero7-control-panel"), ("--dialog=devmgmt",)),
    "compmgmt.msc": (("~/.local/bin/aero7-control-panel", "aero7-control-panel"), ("--page=system",)),
    "diskmgmt.msc": (("~/.local/bin/aero7-control-panel", "aero7-control-panel"), ("--dialog=diskmgmt",)),
    "firewall.cpl": (("~/.local/bin/aero7-control-panel", "aero7-control-panel"), ("--dialog=firewall",)),
    "wf.msc": (("~/.local/bin/aero7-control-panel", "aero7-control-panel"), ("--dialog=firewall",)),
    "msconfig": (("~/.local/bin/aero7-taskmgr", "aero7-taskmgr"), ("--tab=startup",)),
    "resmon": (("~/.local/bin/aero7-taskmgr", "aero7-taskmgr"), ("--tab=performance",)),
    "winver": (("~/.local/bin/aero7-run", "aero7-run"), ("--about-windows",)),
    "appwiz.cpl": (("~/.local/bin/aero7-control-panel", "aero7-control-panel"), ("--page=programs",)),
    "snippingtool": (("~/.local/bin/aero7-snipping", "aero7-snipping"), ()),
    "gadgets": (("~/.local/bin/aero7-gadgets", "aero7-gadgets"), ()),
    "sidebar": (("~/.local/bin/aero7-gadgets", "aero7-gadgets"), ("--showcase",)),
    "stikynot": (("~/.local/bin/aero7-gadgets", "aero7-gadgets"), ("--gadget=notes",)),
    "shutdown": (("~/.local/bin/aero7-shutdown", "aero7-shutdown"), ()),
    "eventvwr": (("gnome-logs",), ()),
    "eventvwr.msc": (("gnome-logs",), ()),
    "charmap": (("gnome-characters",), ()),
    "regedit": (("dconf-editor",), ()),
}

_SHELL_URI_ALIASES: dict[str, str] = {
    "shell:trash": "trash:///",
    "trash:///": "trash:///",
    "trash:": "trash:///",
    "shell:computer": "aero7://computer",
    "shell:mycomputerfolder": "aero7://computer",
    "computer": "aero7://computer",
    "computer:///": "aero7://computer",
    "shell:recent": "aero7://recent",
    "shell:network": "aero7://network",
}

_SHELL_DIR_ALIASES: dict[str, str] = {
    "shell:downloads": "~/Downloads",
    "shell:documents": "~/Documents",
    "shell:desktop": "~/Desktop",
    "shell:pictures": "~/Pictures",
    "shell:music": "~/Music",
    "shell:videos": "~/Videos",
    "shell:home": "~",
    "shell:startup": "~/.config/autostart",
    "shell:sendto": "~/.local/share/aero7-explorer/SendTo",
}

_URI_SCHEMES: tuple[str, ...] = (
    "https://",
    "http://",
    "file://",
    "ftp://",
    "ftps://",
    "mailto:",
)

_NON_EXEC_EXTS: frozenset[str] = frozenset({
    ".txt", ".md", ".log", ".json", ".yaml", ".yml", ".xml", ".csv", ".ini", ".conf",
    ".pdf", ".doc", ".docx", ".xls", ".xlsx", ".ppt", ".pptx", ".odt", ".ods", ".odp",
    ".png", ".jpg", ".jpeg", ".gif", ".webp", ".bmp", ".svg", ".ico", ".tif", ".tiff",
    ".mp3", ".wav", ".flac", ".ogg", ".m4a", ".mp4", ".mkv", ".webm", ".avi", ".mov",
    ".html", ".htm", ".css", ".zip", ".tar", ".gz", ".xz", ".bz2", ".7z", ".rar",
})

_COMPLETION_ALIASES: tuple[str, ...] = (
    "explorer",
    "cmd",
    "powershell",
    "notepad",
    "calc",
    "taskmgr",
    "photoviewer",
    "mspaint",
    "control",
    "snippingtool",
    "gadgets",
    "sidebar",
    "stikynot",
    "shutdown",
    "winver",
    "sysdm.cpl",
    "appwiz.cpl",
    "ncpa.cpl",
    "mmsys.cpl",
    "main.cpl",
    "timedate.cpl",
    "intl.cpl",
    "powercfg.cpl",
    "nusrmgr.cpl",
    "taskbar",
    "taskbar.cpl",
    "services.msc",
    "devmgmt.msc",
    "compmgmt.msc",
    "diskmgmt.msc",
    "firewall.cpl",
    "wf.msc",
    "msconfig",
    "resmon",
    "fonts",
    "dpiscaling",
    "aero7",
    "personalize",
    "desk.cpl",
    "iexplore",
    "msedge",
    "firefox",
    "shell:trash",
    "shell:computer",
    "shell:recent",
    "shell:network",
    "shell:startup",
    "shell:sendto",
    "shell:downloads",
    "shell:documents",
    "shell:desktop",
    "shell:pictures",
)

_ENV_VAR_RE = re.compile(
    r"%(?P<win>[A-Za-z_][A-Za-z0-9_]*)%"
    r"|\$\{(?P<brace>[A-Za-z_][A-Za-z0-9_]*)\}"
    r"|\$(?P<posix>[A-Za-z_][A-Za-z0-9_]*)"
)
_TILDE_BOUNDARY_RE = re.compile(r'(^|[\s"\'])~(?=$|[/\\]|\s|["\'])')


def _join_env_path(base: str, *parts: str) -> str:
    if base.startswith("/"):
        trimmed = base.rstrip("/") or "/"
        tail = "/".join(p.strip("/") for p in parts if p)
        return f"{trimmed}/{tail}" if trimmed != "/" else f"/{tail}"
    return os.path.join(base, *parts)


def expand_win7_env_vars(text: str, env: Mapping[str, str] | None = None) -> str:
    """
    Safely expand Windows-style `%USERPROFILE%`, `%HOME%`, `%TEMP%`, `%TMP%`,
    `%DESKTOP%`, `%APPDATA%`, `%LOCALAPPDATA%`, arbitrary `%ENV%`, POSIX `$VAR` /
    `${VAR}`, and standalone/leading `~` before resolving commands or paths.
    Never invokes a shell and leaves unknown variables or `$(...)` untouched.
    """
    if not text:
        return text

    env_map: Mapping[str, str] = os.environ if env is None else env
    raw_home = env_map.get("HOME") or env_map.get("USERPROFILE") or str(Path.home())
    home = raw_home.rstrip("/\\") if len(raw_home) > 1 else raw_home
    temp_dir = (
        env_map.get("TMPDIR")
        or env_map.get("TEMP")
        or env_map.get("TMP")
        or tempfile.gettempdir()
    )
    tmp_dir = (
        env_map.get("TMPDIR")
        or env_map.get("TMP")
        or env_map.get("TEMP")
        or tempfile.gettempdir()
    )

    win7_vars: dict[str, str] = {
        "USERPROFILE": home,
        "HOME": home,
        "TEMP": temp_dir,
        "TMP": tmp_dir,
        "DESKTOP": env_map.get("XDG_DESKTOP_DIR") or _join_env_path(home, "Desktop"),
        "APPDATA": env_map.get("XDG_CONFIG_HOME") or _join_env_path(home, ".config"),
        "LOCALAPPDATA": env_map.get("XDG_DATA_HOME") or _join_env_path(home, ".local", "share"),
    }

    def _replace_var(match: re.Match[str]) -> str:
        win_key = match.group("win")
        if win_key is not None:
            upper = win_key.upper()
            if upper in win7_vars:
                return win7_vars[upper]
            if win_key in env_map:
                return env_map[win_key]
            if upper in env_map:
                return env_map[upper]
            return match.group(0)

        posix_key = match.group("brace") or match.group("posix")
        if posix_key is not None:
            if posix_key in env_map:
                return env_map[posix_key]
            if posix_key == "HOME":
                return home
            return match.group(0)

        return match.group(0)

    expanded = _ENV_VAR_RE.sub(_replace_var, text)
    if "~" in expanded:
        expanded = _TILDE_BOUNDARY_RE.sub(lambda m: f"{m.group(1)}{home}", expanded)
    return expanded


def _is_winver_command(raw_input: str) -> bool:
    low = raw_input.strip().lower()
    return low in ("winver", "winver.exe")


def _resolve_about_windows_dialog_class() -> Any:
    """Resolve standard native Aero7AboutWindowsDialog from common.aero7_dialogs or common.aero7_window."""
    try:
        from common.aero7_dialogs import Aero7AboutWindowsDialog
        return Aero7AboutWindowsDialog
    except ImportError:
        pass
    try:
        from common.aero7_window import Aero7AboutWindowsDialog  # type: ignore[attr-defined]
        return Aero7AboutWindowsDialog
    except ImportError:
        return None


def _open_about_windows_dialog(
    app: Gtk.Application | None = None,
    parent: Gtk.Window | None = None,
) -> Any | None:
    dlg_cls = _resolve_about_windows_dialog_class()
    if dlg_cls is None:
        return None
    try:
        dlg = dlg_cls(
            parent=parent,
            modal=(parent is not None),
            application=app,
        )
    except TypeError:
        try:
            dlg = dlg_cls(parent=parent)
        except TypeError:
            dlg = dlg_cls(parent)
    if app is not None and hasattr(app, "add_window"):
        try:
            if not hasattr(dlg, "get_application") or dlg.get_application() is None:
                app.add_window(dlg)
        except Exception:
            pass
    if hasattr(dlg, "present"):
        dlg.present()
    if getattr(dlg, "btn_ok", None) is not None and hasattr(dlg.btn_ok, "grab_focus"):
        try:
            dlg.btn_ok.grab_focus()
        except Exception:
            pass
    return dlg


def _looks_like_path(text: str) -> bool:
    return (
        text == "~"
        or text.startswith(("~/", "/", "./", "../"))
        or "/" in text
        or (os.sep != "/" and os.sep in text)
    )


def _strip_matching_quotes(text: str) -> str:
    if len(text) >= 2 and text[0] == text[-1] and text[0] in ('"', "'"):
        return text[1:-1]
    return text


def _expand_arg_tilde(arg: str) -> str:
    if arg == "~" or arg.startswith("~/"):
        return os.path.expanduser(arg)
    return arg


def _resolve_executable(name: str) -> str | None:
    if not name:
        return None
    if name.startswith(("~", "/", "./", "../")) or "/" in name:
        p = Path(os.path.expanduser(name))
        if p.is_file() and os.access(p, os.X_OK):
            return str(p)
        return None
    local_bin = Path.home() / ".local" / "bin" / name
    if local_bin.is_file() and os.access(local_bin, os.X_OK):
        return str(local_bin)
    return shutil.which(name)


def _resolve_first(candidates: tuple[str, ...]) -> str | None:
    for cand in candidates:
        exe = _resolve_executable(cand)
        if exe:
            return exe
    return None


def build_elevated_env_pairs(environ: dict[str, str] | os._Environ[str] | None = None) -> list[str]:
    """
    Build `pkexec env ...` key=value assignments preserving Wayland/X11 session connectivity
    WITHOUT forwarding unprivileged `XDG_RUNTIME_DIR` into root's environment.
    When `WAYLAND_DISPLAY` is relative (e.g. `wayland-0`) and `XDG_RUNTIME_DIR` is a safe
    absolute directory, resolves an explicit absolute socket path (`WAYLAND_DISPLAY=/run/user/.../wayland-0`)
    which `libwayland-client` connects to directly without needing `XDG_RUNTIME_DIR`.
    """
    env = os.environ if environ is None else environ
    pairs: list[str] = []

    def _is_safe_val(val: str | None) -> bool:
        return bool(val) and not any(ch in val for ch in ("\n", "\r", "\x00"))

    display = env.get("DISPLAY")
    if _is_safe_val(display):
        pairs.append(f"DISPLAY={display}")

    wayland_disp = env.get("WAYLAND_DISPLAY")
    xdg_runtime = env.get("XDG_RUNTIME_DIR")
    if _is_safe_val(wayland_disp):
        assert wayland_disp is not None
        if (
            not wayland_disp.startswith("/")
            and "/" not in wayland_disp
            and ".." not in wayland_disp
            and _is_safe_val(xdg_runtime)
            and xdg_runtime is not None
            and xdg_runtime.startswith("/")
            and ".." not in xdg_runtime
        ):
            abs_sock = f"{xdg_runtime.rstrip('/')}/{wayland_disp}"
            pairs.append(f"WAYLAND_DISPLAY={abs_sock}")
        else:
            pairs.append(f"WAYLAND_DISPLAY={wayland_disp}")

    xauth = env.get("XAUTHORITY")
    if _is_safe_val(xauth):
        pairs.append(f"XAUTHORITY={xauth}")

    return pairs


def _spawn_detached(argv: list[str], *, as_admin: bool = False) -> None:
    cmd = list(argv)
    if as_admin and getattr(os, "geteuid", lambda: 1000)() != 0:
        pkexec = shutil.which("pkexec")
        if not pkexec:
            raise RuntimeError(
                "pkexec is not installed; cannot launch with administrative privileges."
            )
        env_pairs = build_elevated_env_pairs()
        cmd = [pkexec, "env", *env_pairs, "--", *cmd]
    subprocess.Popen(
        cmd,
        start_new_session=True,
        stdin=subprocess.DEVNULL,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
    )


def _open_in_explorer(
    target: str,
    fallback_uri: str | None = None,
    *,
    as_admin: bool = False,
) -> tuple[bool, str | None, dict[str, str]]:
    exe = _resolve_first(_EXPLORER_CANDIDATES)
    if exe:
        arg = target
        if Path(exe).name == "nautilus":
            if target == "aero7://computer":
                arg = "computer:///"
            elif target == "aero7://recent":
                arg = "recent:///"
            elif target == "aero7://network":
                arg = "network:///"
        try:
            _spawn_detached([exe, arg], as_admin=as_admin)
            return (True, None, {})
        except Exception as exc:
            return (False, "err.launch_failed", {"cmd": target, "detail": str(exc)})
    uri = fallback_uri or target
    try:
        Gio.AppInfo.launch_default_for_uri(uri, None)
        return (True, None, {})
    except Exception as exc:
        return (False, "err.launch_failed", {"cmd": target, "detail": str(exc)})


def _launch_local_file(
    path: Path,
    extra_args: list[str],
    raw_cmd: str,
    *,
    as_admin: bool = False,
) -> tuple[bool, str | None, dict[str, str]]:
    suffix = path.suffix.lower()
    if suffix == ".desktop":
        try:
            app_info = Gio.DesktopAppInfo.new_from_filename(str(path))
            if app_info is not None:
                app_info.launch([], None)
                return (True, None, {})
        except Exception as exc:
            return (False, "err.launch_failed", {"cmd": raw_cmd, "detail": str(exc)})

    is_exec = os.access(path, os.X_OK) and (suffix not in _NON_EXEC_EXTS or bool(extra_args))
    if is_exec:
        try:
            _spawn_detached([str(path), *extra_args], as_admin=as_admin)
            return (True, None, {})
        except Exception as exc:
            return (False, "err.launch_failed", {"cmd": raw_cmd, "detail": str(exc)})

    try:
        uri = path.resolve().as_uri()
        Gio.AppInfo.launch_default_for_uri(uri, None)
        return (True, None, {})
    except Exception as exc:
        return (False, "err.launch_failed", {"cmd": raw_cmd, "detail": str(exc)})


def resolve_and_launch(raw_input: str, *, as_admin: bool = False) -> tuple[bool, str | None, dict[str, str]]:
    """
    Resolve Windows 7 aliases, `%VAR%` / `$VAR` / `~` environment variables,
    shell: URIs, directories, URLs, local files, or Linux CLI commands and
    launch them cleanly on AlmaLinux 10.
    Returns (success, error_i18n_key, format_kwargs).
    """
    raw = raw_input.strip()
    if not raw:
        return (False, None, {})

    expanded_raw = expand_win7_env_vars(raw)
    low = expanded_raw.lower()

    # 1. Special Windows shell: / trash:/// / aero7:// URIs
    if low in _SHELL_URI_ALIASES:
        target = _SHELL_URI_ALIASES[low]
        fallback = (
            "trash:///"
            if target == "trash:///"
            else "recent:///"
            if target == "aero7://recent"
            else "network:///"
            if target == "aero7://network"
            else None
        )
        return _open_in_explorer(target, fallback_uri=fallback, as_admin=as_admin)

    if low in _SHELL_DIR_ALIASES:
        folder = Path(os.path.expanduser(_SHELL_DIR_ALIASES[low]))
        if low in ("shell:startup", "shell:sendto") and not folder.exists():
            try:
                folder.mkdir(parents=True, exist_ok=True)
            except OSError:
                pass
        if folder.is_dir():
            return _open_in_explorer(str(folder), fallback_uri=folder.resolve().as_uri(), as_admin=as_admin)
        return (False, "err.not_found", {"cmd": raw})

    if low.startswith("aero7://"):
        return _open_in_explorer(expanded_raw, as_admin=as_admin)

    # 2. Standard URLs (https://, http://, file://, ftp://, mailto:)
    if any(low.startswith(scheme) for scheme in _URI_SCHEMES) and not any(ch.isspace() for ch in expanded_raw):
        try:
            Gio.AppInfo.launch_default_for_uri(expanded_raw, None)
            return (True, None, {})
        except Exception as exc:
            return (False, "err.launch_failed", {"cmd": raw, "detail": str(exc)})

    # 3. Direct whole-string local directory or file path (handles spaces cleanly)
    unquoted = _strip_matching_quotes(expanded_raw)
    if _looks_like_path(unquoted):
        expanded = Path(os.path.expanduser(unquoted))
        if expanded.is_dir():
            return _open_in_explorer(str(expanded), fallback_uri=expanded.resolve().as_uri(), as_admin=as_admin)
        if expanded.is_file():
            return _launch_local_file(expanded, [], raw, as_admin=as_admin)

    # 4. Tokenize into command + arguments
    try:
        tokens = shlex.split(expanded_raw)
    except ValueError:
        tokens = expanded_raw.split()
    if not tokens:
        return (False, None, {})

    cmd_token = tokens[0]
    extra_args = [_expand_arg_tilde(a) for a in tokens[1:]]
    cmd_low = cmd_token.lower()
    cmd_base = cmd_low[:-4] if cmd_low.endswith(".exe") else cmd_low

    # 5. Built-in Windows 7 -> AlmaLinux 10 alias table
    alias_entry = _WIN_ALIASES.get(cmd_low) or _WIN_ALIASES.get(cmd_base)
    if alias_entry is not None:
        candidates, prefix_args = alias_entry
        exe = _resolve_first(candidates)
        if not exe and cmd_base == "winver":
            exe = sys.executable
            prefix_args = (str(Path(__file__).resolve()), "--about-windows")
        if exe:
            try:
                _spawn_detached([exe, *prefix_args, *extra_args], as_admin=as_admin)
                return (True, None, {})
            except Exception as exc:
                return (False, "err.launch_failed", {"cmd": raw, "detail": str(exc)})
        return (False, "err.not_found", {"cmd": raw})

    # 6. Path-based first token with arguments (e.g., ~/bin/tool --flag or "/path/app" arg1)
    if _looks_like_path(cmd_token):
        expanded = Path(os.path.expanduser(cmd_token))
        if expanded.is_dir() and not extra_args:
            return _open_in_explorer(str(expanded), fallback_uri=expanded.resolve().as_uri(), as_admin=as_admin)
        if expanded.is_file():
            return _launch_local_file(expanded, extra_args, raw, as_admin=as_admin)
        return (False, "err.not_found", {"cmd": raw})

    # 7. Standard Linux CLI command in ~/.local/bin or $PATH
    exe = _resolve_executable(cmd_token)
    if exe:
        try:
            _spawn_detached([exe, *extra_args], as_admin=as_admin)
            return (True, None, {})
        except Exception as exc:
            return (False, "err.launch_failed", {"cmd": raw, "detail": str(exc)})

    # 8. Bare "www.example.com" Internet resource shorthand
    if len(tokens) == 1 and low.startswith("www.") and "." in low[4:]:
        try:
            Gio.AppInfo.launch_default_for_uri(f"https://{expanded_raw}", None)
            return (True, None, {})
        except Exception as exc:
            return (False, "err.launch_failed", {"cmd": raw, "detail": str(exc)})

    return (False, "err.not_found", {"cmd": raw})


# ---------------------------------------------------------------------------
# Fast Tab Completion Engine (Paths, History, Win7 Aliases, $PATH Commands)
# ---------------------------------------------------------------------------

def _scan_path_commands() -> list[str]:
    dirs: list[Path] = [Path.home() / ".local" / "bin"]
    for part in os.environ.get("PATH", "").split(os.pathsep):
        if part:
            dirs.append(Path(part))
    found: set[str] = set()
    for d in dirs:
        if not d.is_dir():
            continue
        try:
            with os.scandir(d) as it:
                for entry in it:
                    name = entry.name
                    if name.startswith(".") or name in found:
                        continue
                    try:
                        if entry.is_file() and os.access(entry.path, os.X_OK):
                            found.add(name)
                    except OSError:
                        pass
        except OSError:
            pass
    return sorted(found)


def _complete_filesystem_path(raw_text: str) -> list[str]:
    # Determine whether completing whole text or the trailing path argument
    last_space = raw_text.rfind(" ")
    if last_space != -1 and not raw_text.startswith(('"', "'")):
        tail = raw_text[last_space + 1 :]
        if _looks_like_path(tail):
            head = raw_text[: last_space + 1]
            token = tail
        else:
            return []
    else:
        head = ""
        token = raw_text

    quote_char = ""
    if token.startswith(('"', "'")):
        quote_char = token[0]
        token = token[1:]

    use_tilde = token == "~" or token.startswith("~/")
    expanded = expand_win7_env_vars(token) if ("%" in token or "$" in token) else os.path.expanduser(token)

    if expanded.endswith(os.sep) or (token == "~"):
        parent = Path(expanded)
        prefix = ""
    else:
        parent = Path(expanded).parent
        prefix = Path(expanded).name

    if not parent.is_dir():
        return []

    home_str = str(Path.home())
    matches: list[str] = []
    try:
        with os.scandir(parent) as it:
            for entry in it:
                name = entry.name
                if prefix and not name.startswith(prefix):
                    continue
                if not prefix and name.startswith("."):
                    continue
                full = str(parent / name)
                if use_tilde and (full == home_str or full.startswith(home_str + os.sep)):
                    display = "~" + full[len(home_str) :]
                else:
                    display = full
                try:
                    if entry.is_dir():
                        display += "/"
                except OSError:
                    pass
                if quote_char:
                    display = f"{quote_char}{display}"
                elif any(ch.isspace() for ch in display):
                    display = f'"{display}"'
                matches.append(head + display)
                if len(matches) >= 80:
                    break
    except OSError:
        return []

    matches.sort(key=str.lower)
    return matches


def _longest_common_prefix(items: list[str]) -> str:
    if not items:
        return ""
    first = items[0]
    end = len(first)
    for other in items[1:]:
        limit = min(end, len(other))
        i = 0
        while i < limit and first[i].lower() == other[i].lower():
            i += 1
        end = i
        if end == 0:
            break
    return first[:end]


def suggest_run_completions(
    prefix: str,
    history: Sequence[str] = (),
    *,
    path_commands: Sequence[str] | None = None,
    aliases: Sequence[str] = _COMPLETION_ALIASES,
    limit: int = 12,
    include_filesystem: bool = True,
) -> list[str]:
    """
    Pure Windows 7 `SHAutoComplete` completion engine for the Run dialog.

    Ranks case-insensitive prefix matches across:
      1. Filesystem paths (when `prefix` or its trailing token looks like a path)
      2. Persistent MRU Run history
      3. Built-in Windows 7 command aliases (`_COMPLETION_ALIASES`)
      4. `$PATH` executables (`path_commands`)
    """
    if not prefix or not prefix.strip():
        return []
    cap = max(1, int(limit))
    seen: set[str] = set()
    results: list[str] = []

    def _add(cand: str) -> bool:
        key = cand.lower()
        if key not in seen:
            seen.add(key)
            results.append(cand)
        return len(results) >= cap

    if include_filesystem and (
        _looks_like_path(prefix)
        or (" " in prefix and _looks_like_path(prefix.rsplit(" ", 1)[-1]))
    ):
        for fs_match in _complete_filesystem_path(prefix):
            if _add(fs_match):
                return results

    low = prefix.lower()
    for item in history:
        if item.lower().startswith(low):
            if _add(item):
                return results

    for alias in aliases:
        if alias.lower().startswith(low):
            if _add(alias):
                return results

    if " " not in prefix and path_commands:
        for cmd in path_commands:
            if cmd.lower().startswith(low):
                if _add(cmd):
                    return results

    return results


def find_run_ui_asset(filename: str) -> Path | None:
    """Locate authentic BYOA `run-icon.png` / `uac-shield.png` in apps/common/assets/controlpanel/."""
    if _find_common_ui_asset is not None:
        found = _find_common_ui_asset("controlpanel", filename)
        if found is not None:
            return found
    here = Path(__file__).resolve()
    candidates = [
        here.parent.parent / "common" / "assets" / "controlpanel" / filename,
        Path.home() / ".local" / "share" / "aero7-apps" / "common" / "assets" / "controlpanel" / filename,
    ]
    for up in (2, 3):
        if len(here.parents) > up:
            candidates.append(here.parents[up] / "local-assets" / "ui" / "controlpanel" / filename)
    for cand in candidates:
        try:
            if cand.is_file():
                return cand
        except OSError:
            continue
    return None


def _load_png_surface(path: Path | None) -> cairo.ImageSurface | None:
    if path is None or not path.is_file():
        return None
    try:
        return cairo.ImageSurface.create_from_png(str(path))
    except Exception:
        return None


def _draw_surface_fit(cr: cairo.Context, surf: cairo.ImageSurface, width: int, height: int) -> bool:
    sw = float(surf.get_width())
    sh = float(surf.get_height())
    if sw <= 0 or sh <= 0 or width <= 0 or height <= 0:
        return False
    scale = min(float(width) / sw, float(height) / sh)
    dw = sw * scale
    dh = sh * scale
    ox = (float(width) - dw) * 0.5
    oy = (float(height) - dh) * 0.5
    cr.save()
    cr.translate(ox, oy)
    cr.scale(scale, scale)
    cr.set_source_surface(surf, 0.0, 0.0)
    if hasattr(cairo, "FILTER_BEST"):
        cr.get_source().set_filter(cairo.FILTER_BEST)
    cr.paint()
    cr.restore()
    return True


# ---------------------------------------------------------------------------
# Clean-Room Cairo Artwork: Classic Win7 32x32 Run Icon & 16x16 UAC Shield
# ---------------------------------------------------------------------------

def _rrect(cr: cairo.Context, x: float, y: float, w: float, h: float, r: float) -> None:
    r = min(r, w * 0.5, h * 0.5)
    cr.new_sub_path()
    cr.arc(x + w - r, y + r, r, -math.pi * 0.5, 0.0)
    cr.arc(x + w - r, y + h - r, r, 0.0, math.pi * 0.5)
    cr.arc(x + r, y + h - r, r, math.pi * 0.5, math.pi)
    cr.arc(x + r, y + r, r, math.pi, math.pi * 1.5)
    cr.close_path()


def _draw_run_hero_icon(cr: cairo.Context, width: int, height: int) -> None:
    """Draw a razor-sharp 32x32 Windows 7 Run dialog miniature glass window icon."""
    cr.save()
    scale = min(float(width), float(height)) / 32.0
    ox = (float(width) - 32.0 * scale) * 0.5
    oy = (float(height) - 32.0 * scale) * 0.5
    cr.translate(ox, oy)
    cr.scale(scale, scale)

    # Soft grounded shadow beneath the flying window
    sh = cairo.RadialGradient(18.5, 27.5, 1.0, 18.5, 27.5, 12.0)
    sh.add_color_stop_rgba(0.0, 0.08, 0.18, 0.34, 0.28)
    sh.add_color_stop_rgba(1.0, 0.08, 0.18, 0.34, 0.0)
    cr.save()
    cr.translate(18.5, 27.5)
    cr.scale(1.0, 0.24)
    cr.set_source(sh)
    cr.arc(0.0, 0.0, 12.0, 0.0, math.tau)
    cr.fill()
    cr.restore()

    # Left luminous cyan motion streaks (signature Win7 Run speed trails)
    for y_pos, x_start, x_end, alpha in (
        (10.0, 1.5, 9.2, 0.72),
        (14.5, 0.6, 8.8, 0.88),
        (19.0, 2.2, 8.6, 0.68),
        (23.2, 4.0, 8.8, 0.44),
    ):
        streak = cairo.LinearGradient(x_start, y_pos, x_end, y_pos)
        streak.add_color_stop_rgba(0.0, 0.38, 0.76, 0.98, 0.0)
        streak.add_color_stop_rgba(0.55, 0.24, 0.68, 0.96, alpha)
        streak.add_color_stop_rgba(1.0, 0.14, 0.48, 0.84, alpha * 0.85)
        cr.set_source(streak)
        cr.set_line_width(1.65)
        cr.set_line_cap(cairo.LINE_CAP_ROUND)
        cr.move_to(x_start, y_pos)
        cr.line_to(x_end, y_pos)
        cr.stroke()

    # Miniature Aero glass application window (outer rounded frame)
    wx, wy, ww, wh = 7.5, 5.2, 22.8, 20.6
    _rrect(cr, wx, wy, ww, wh, 2.4)
    frame_grad = cairo.LinearGradient(wx, wy, wx, wy + wh)
    frame_grad.add_color_stop_rgb(0.0, 0.56, 0.79, 0.97)
    frame_grad.add_color_stop_rgb(0.28, 0.24, 0.55, 0.86)
    frame_grad.add_color_stop_rgb(0.32, 0.16, 0.46, 0.78)
    frame_grad.add_color_stop_rgb(1.0, 0.74, 0.85, 0.95)
    cr.set_source(frame_grad)
    cr.fill_preserve()

    # Outer crisp steel-blue border
    cr.set_source_rgba(0.12, 0.31, 0.54, 0.95)
    cr.set_line_width(0.95)
    cr.stroke()

    # Glossy diagonal glass sheen over titlebar
    cr.save()
    _rrect(cr, wx + 0.6, wy + 0.6, ww - 1.2, 6.2, 1.8)
    cr.clip()
    gloss = cairo.LinearGradient(wx, wy, wx, wy + 6.5)
    gloss.add_color_stop_rgba(0.0, 1.0, 1.0, 1.0, 0.76)
    gloss.add_color_stop_rgba(0.52, 1.0, 1.0, 1.0, 0.24)
    gloss.add_color_stop_rgba(1.0, 1.0, 1.0, 1.0, 0.0)
    cr.set_source(gloss)
    cr.rectangle(wx, wy, ww, 6.5)
    cr.fill()
    cr.restore()

    # Miniature ruby-red close capsule in upper-right of mini titlebar
    _rrect(cr, wx + ww - 5.8, wy + 1.0, 4.4, 2.7, 0.8)
    cr.set_source_rgb(0.84, 0.26, 0.20)
    cr.fill()
    cr.set_source_rgba(1.0, 1.0, 1.0, 0.72)
    cr.rectangle(wx + ww - 5.2, wy + 1.2, 3.2, 0.7)
    cr.fill()

    # Crisp white inner client canvas
    cx, cy, cw, ch = wx + 2.0, wy + 6.2, ww - 4.0, wh - 8.2
    cr.set_source_rgb(0.99, 0.995, 1.0)
    cr.rectangle(cx, cy, cw, ch)
    cr.fill()
    cr.set_source_rgba(0.28, 0.45, 0.64, 0.65)
    cr.set_line_width(0.75)
    cr.rectangle(cx, cy, cw, ch)
    cr.stroke()

    # Subtle blue toolbar strip + miniature content rows inside window
    bar_grad = cairo.LinearGradient(cx, cy, cx, cy + 3.0)
    bar_grad.add_color_stop_rgb(0.0, 0.88, 0.94, 0.99)
    bar_grad.add_color_stop_rgb(1.0, 0.78, 0.88, 0.97)
    cr.set_source(bar_grad)
    cr.rectangle(cx + 0.5, cy + 0.5, cw - 1.0, 2.6)
    cr.fill()

    # Crisp dark-slate command prompt / document lines
    cr.set_source_rgba(0.22, 0.42, 0.66, 0.82)
    cr.rectangle(cx + 2.0, cy + 4.8, 2.2, 2.0)
    cr.fill()
    cr.set_source_rgba(0.32, 0.44, 0.58, 0.78)
    cr.rectangle(cx + 5.2, cy + 5.2, cw - 7.4, 1.2)
    cr.fill()
    cr.set_source_rgba(0.46, 0.58, 0.72, 0.62)
    cr.rectangle(cx + 2.0, cy + 8.2, cw - 5.4, 1.2)
    cr.fill()

    cr.restore()


def _draw_uac_shield(cr: cairo.Context, width: int, height: int) -> None:
    """Draw a crisp 16x16 Windows 7 4-quadrant blue/gold UAC security shield."""
    cr.save()
    scale = min(float(width), float(height)) / 16.0
    ox = (float(width) - 16.0 * scale) * 0.5
    oy = (float(height) - 16.0 * scale) * 0.5
    cr.translate(ox, oy)
    cr.scale(scale, scale)

    def _shield_path(inset: float = 0.0) -> None:
        x0 = 2.0 + inset
        x1 = 14.0 - inset
        mx = 8.0
        top = 1.4 + inset * 0.7
        mid = 7.8
        bot = 14.6 - inset * 0.9
        cr.new_path()
        cr.move_to(mx, top)
        cr.curve_to(mx + 2.2, top + 0.7, x1 - 1.0, top + 1.0, x1, top + 1.1)
        cr.line_to(x1, mid)
        cr.curve_to(x1, mid + 3.2, mx + 2.6, bot - 1.3, mx, bot)
        cr.curve_to(mx - 2.6, bot - 1.3, x0, mid + 3.2, x0, mid)
        cr.line_to(x0, top + 1.1)
        cr.curve_to(x0 + 1.0, top + 1.0, mx - 2.2, top + 0.7, mx, top)
        cr.close_path()

    # Metallic outer shield rim
    _shield_path(0.0)
    rim = cairo.LinearGradient(2.0, 1.4, 14.0, 14.6)
    rim.add_color_stop_rgb(0.0, 0.88, 0.92, 0.96)
    rim.add_color_stop_rgb(0.5, 0.56, 0.63, 0.71)
    rim.add_color_stop_rgb(1.0, 0.34, 0.40, 0.48)
    cr.set_source(rim)
    cr.fill()

    # Clipped inner 4-quadrant Win7 blue/gold shield fill
    cr.save()
    _shield_path(1.05)
    cr.clip()

    # Top-left & bottom-right: cobalt blue
    b_grad = cairo.LinearGradient(2.0, 2.0, 14.0, 14.0)
    b_grad.add_color_stop_rgb(0.0, 0.32, 0.68, 0.98)
    b_grad.add_color_stop_rgb(1.0, 0.08, 0.38, 0.78)
    cr.set_source(b_grad)
    cr.rectangle(1.0, 1.0, 7.0, 6.8)
    cr.fill()
    cr.rectangle(8.0, 7.8, 7.0, 7.6)
    cr.fill()

    # Top-right & bottom-left: warm gold
    g_grad = cairo.LinearGradient(2.0, 2.0, 14.0, 14.0)
    g_grad.add_color_stop_rgb(0.0, 0.99, 0.88, 0.32)
    g_grad.add_color_stop_rgb(1.0, 0.86, 0.64, 0.06)
    cr.set_source(g_grad)
    cr.rectangle(8.0, 1.0, 7.0, 6.8)
    cr.fill()
    cr.rectangle(1.0, 7.8, 7.0, 7.6)
    cr.fill()

    # Subtle white glass specular sheen across upper half
    sheen = cairo.LinearGradient(0.0, 1.5, 0.0, 8.0)
    sheen.add_color_stop_rgba(0.0, 1.0, 1.0, 1.0, 0.56)
    sheen.add_color_stop_rgba(1.0, 1.0, 1.0, 1.0, 0.0)
    cr.set_source(sheen)
    cr.rectangle(1.0, 1.0, 14.0, 7.0)
    cr.fill()
    cr.restore()

    # Crisp dark outline
    _shield_path(0.0)
    cr.set_source_rgba(0.24, 0.31, 0.40, 0.88)
    cr.set_line_width(0.75)
    cr.stroke()
    cr.restore()


# ---------------------------------------------------------------------------
# Aero7 Run Dialog Window (1:1 Windows 7 Ultimate Win+R)
# ---------------------------------------------------------------------------

class Aero7RunWindow(Aero7AppWindow):
    def __init__(self, app: Gtk.Application, prefill: str | None = None) -> None:
        super().__init__(
            app=app,
            title="Run",
            icon_name="system-run",
            width=504,
            height=252,
            show_min=False,
            show_max=False,
            white_client=True,
            extra_css=Path(__file__).resolve().parent / "run.css",
        )
        self.add_css_class("aero7-run-window")
        self.set_resizable(False)
        self.set_size_request(504, 252)

        # Authentic Win7 Run dialog titlebar: text + single red [×] close button only
        if hasattr(self, "title_icon") and self.title_icon is not None:
            self.title_icon.set_visible(False)

        self.i18n = BaseI18n(RUN_STRINGS, self.gsettings)
        self._gsettings_handler_id: int = 0
        if self.gsettings is not None:
            try:
                self._gsettings_handler_id = self.gsettings.connect(
                    "changed::theme-language",
                    self._on_lang_changed,
                )
            except Exception:
                self._gsettings_handler_id = 0

        self.history: list[str] = load_history()
        self._hist_index: int = -1
        self._draft_text: str = ""
        self._suppress_change: bool = False
        self._pop_closed_at: float = 0.0
        self._last_error: tuple[str, dict[str, str]] | None = None
        self._history_pop: Win32MenuPopover | None = None

        # Tab-completion & live SHAutoComplete state
        self._path_commands_cache: list[str] | None = None
        self._path_scan_started: bool = False
        self._tab_matches: list[str] = []
        self._tab_index: int = -1
        self._hero_icon_surface: cairo.ImageSurface | None = _load_png_surface(find_run_ui_asset("run-icon.png"))
        self._uac_shield_surface: cairo.ImageSurface | None = _load_png_surface(find_run_ui_asset("uac-shield.png"))

        self._build_ui()
        self._install_controllers()
        self._apply_language()
        self.apply_prefill(prefill)
        self._start_path_scan_async()

        self.connect("close-request", self._on_close_request)
        self.connect("destroy", self._on_destroy)

    # -----------------------------------------------------------------------
    # UI Construction
    # -----------------------------------------------------------------------

    def _build_ui(self) -> None:
        # 1. Top Pure-White Content Area (#FFFFFF)
        body = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=0)
        body.add_css_class("aero7-run-body")
        body.set_hexpand(True)
        body.set_vexpand(True)

        # Row 1: Crisp 40x40 Cairo Win7 Run icon (Win7 125%) + wrapped two-line instruction prompt
        top_row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=12)
        top_row.set_hexpand(True)

        self.hero_icon = Gtk.DrawingArea()
        self.hero_icon.add_css_class("aero7-run-hero-icon")
        self.hero_icon.set_content_width(40)
        self.hero_icon.set_content_height(40)
        self.hero_icon.set_valign(Gtk.Align.START)
        self.hero_icon.set_draw_func(self._draw_hero_icon)
        top_row.append(self.hero_icon)

        self.desc_label = Gtk.Label(xalign=0.0, yalign=0.0)
        self.desc_label.add_css_class("aero7-run-desc")
        self.desc_label.set_wrap(True)
        self.desc_label.set_wrap_mode(Pango.WrapMode.WORD_CHAR)
        self.desc_label.set_max_width_chars(44)
        self.desc_label.set_hexpand(True)
        top_row.append(self.desc_label)
        body.append(top_row)

        # Shared horizontal SizeGroup keeps the optional admin shield row aligned with ComboBox
        label_col_group = Gtk.SizeGroup(mode=Gtk.SizeGroupMode.HORIZONTAL)

        # Row 2: Open(O): label + Authentic Windows 7 Editable History ComboBox
        input_row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
        input_row.add_css_class("aero7-run-input-row")
        input_row.set_hexpand(True)

        self.open_label = Gtk.Label(xalign=0.0)
        self.open_label.add_css_class("aero7-run-open-label")
        self.open_label.set_use_underline(True)
        self.open_label.set_valign(Gtk.Align.CENTER)
        label_col_group.add_widget(self.open_label)
        input_row.append(self.open_label)

        # Authentic Win7 CBS_DROPDOWN gutterless white ComboBox with live SHAutoComplete
        self.combo_box = Win32ComboBox(
            items=[(cmd, cmd) for cmd in self.history[:12]],
            editable=True,
            completions=list(_COMPLETION_ALIASES),
            on_activate=lambda _txt: self._on_ok_clicked(),
            min_width=260,
            extra_class="aero7-run-combo",
        )
        self.combo_box.set_hexpand(True)
        self.combo_box.set_valign(Gtk.Align.CENTER)

        assert self.combo_box.entry is not None
        self.entry = self.combo_box.entry
        self.entry.add_css_class("aero7-run-entry")
        self.entry.connect("changed", self._on_entry_changed)
        self.entry.connect("notify::has-focus", self._sync_combo_focus)

        self.drop_btn = self.combo_box.button
        self.drop_btn.add_css_class("aero7-run-drop-btn")

        # Optional Win32MenuPopover context menu on dropdown button right-click to clear MRU history
        drop_rclick = Gtk.GestureClick(button=3)
        drop_rclick.connect("pressed", self._on_combo_context_menu)
        self.combo_box.add_controller(drop_rclick)

        self.open_label.set_mnemonic_widget(self.entry)
        input_row.append(self.combo_box)
        body.append(input_row)

        # Row 3: Optional Win7 Administrative Privileges Shield Row (aligned beneath ComboBox)
        admin_row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
        admin_row.add_css_class("aero7-run-admin-row")
        admin_row.set_hexpand(True)

        admin_spacer = Gtk.Box()
        label_col_group.add_widget(admin_spacer)
        admin_row.append(admin_spacer)

        self.admin_check = Gtk.CheckButton()
        self.admin_check.add_css_class("aero7-run-admin-check")
        self.admin_check.set_valign(Gtk.Align.CENTER)

        admin_content = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=5)
        admin_content.set_valign(Gtk.Align.CENTER)

        self.shield_area = Gtk.DrawingArea()
        self.shield_area.add_css_class("aero7-run-shield-icon")
        self.shield_area.set_content_width(16)
        self.shield_area.set_content_height(16)
        self.shield_area.set_valign(Gtk.Align.CENTER)
        self.shield_area.set_draw_func(self._draw_shield_icon)
        admin_content.append(self.shield_area)

        self.admin_label = Gtk.Label(xalign=0.0)
        self.admin_label.add_css_class("aero7-run-admin-label")
        self.admin_label.set_valign(Gtk.Align.CENTER)
        self.admin_label.set_ellipsize(Pango.EllipsizeMode.END)
        admin_content.append(self.admin_label)

        self.admin_check.set_child(admin_content)
        if getattr(os, "geteuid", lambda: 1000)() == 0:
            self.admin_check.set_active(True)
            self.admin_check.set_sensitive(False)
        admin_row.append(self.admin_check)
        body.append(admin_row)

        # Subtle Inline Red Error Banner (hidden by default)
        self.error_box = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=6)
        self.error_box.add_css_class("aero7-run-error")
        self.error_box.set_visible(False)

        err_icon = Gtk.Image.new_from_icon_name("dialog-error-symbolic")
        err_icon.set_pixel_size(14)
        err_icon.add_css_class("aero7-run-error-icon")
        err_icon.set_valign(Gtk.Align.START)
        self.error_box.append(err_icon)

        self.error_label = Gtk.Label(xalign=0.0, yalign=0.0)
        self.error_label.add_css_class("aero7-run-error-text")
        self.error_label.set_wrap(True)
        self.error_label.set_wrap_mode(Pango.WrapMode.WORD_CHAR)
        self.error_label.set_max_width_chars(48)
        self.error_label.set_hexpand(True)
        self.error_box.append(self.error_label)
        body.append(self.error_box)

        self.client_box.append(body)

        # 2. Bottom Classic Gray Dialog Footer (#F0F0F0 + 1px #DFDFDF hairline)
        footer = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=0)
        footer.add_css_class("aero7-dialog-footer")
        footer.add_css_class("aero7-run-footer")
        footer.set_hexpand(True)

        btn_strip = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=6)
        btn_strip.set_halign(Gtk.Align.END)
        btn_strip.set_hexpand(True)

        self.ok_btn = Gtk.Button()
        self.ok_btn.add_css_class("aero7-win7-btn")
        self.ok_btn.add_css_class("aero7-run-btn")
        self.ok_btn.add_css_class("primary")
        self.ok_btn.connect("clicked", self._on_ok_clicked)
        btn_strip.append(self.ok_btn)

        self.cancel_btn = Gtk.Button()
        self.cancel_btn.add_css_class("aero7-win7-btn")
        self.cancel_btn.add_css_class("aero7-run-btn")
        self.cancel_btn.connect("clicked", lambda _b: self.close())
        btn_strip.append(self.cancel_btn)

        self.browse_btn = Gtk.Button()
        self.browse_btn.add_css_class("aero7-win7-btn")
        self.browse_btn.add_css_class("aero7-run-btn")
        self.browse_btn.set_use_underline(True)
        self.browse_btn.connect("clicked", self._on_browse_clicked)
        btn_strip.append(self.browse_btn)

        footer.append(btn_strip)
        self.client_box.append(footer)

        self.set_default_widget(self.ok_btn)

    def _install_controllers(self) -> None:
        # Window-level Escape handling (closes dropdown first, then closes dialog)
        win_key = Gtk.EventControllerKey()
        win_key.set_propagation_phase(Gtk.PropagationPhase.CAPTURE)
        win_key.connect("key-pressed", self._on_window_key_pressed)
        self.add_controller(win_key)

        # Entry-level Up/Down history cycling, Alt+Down/F4 dropdown, Tab completion
        # CAPTURE phase ensures keys are intercepted before Gtk.Text / focus traversal
        entry_key = Gtk.EventControllerKey()
        entry_key.set_propagation_phase(Gtk.PropagationPhase.CAPTURE)
        entry_key.connect("key-pressed", self._on_entry_key_pressed)
        self.entry.add_controller(entry_key)

    # -----------------------------------------------------------------------
    # Language & Prefill
    # -----------------------------------------------------------------------

    def _apply_language(self) -> None:
        self.set_aero_title(self.i18n.t("title"))
        self.desc_label.set_text(self.i18n.t("desc"))
        self.open_label.set_text_with_mnemonic(self.i18n.t("open_label"))
        self.admin_label.set_text(self.i18n.t("admin_toggle"))
        self.ok_btn.set_label(self.i18n.t("btn.ok"))
        self.cancel_btn.set_label(self.i18n.t("btn.cancel"))
        self.browse_btn.set_label(self.i18n.t("btn.browse"))
        if self._last_error is not None:
            key, kwargs = self._last_error
            self.error_label.set_text(self.i18n.t(key, **kwargs))

    def _on_lang_changed(self, *_args: Any) -> None:
        self.i18n.refresh()
        self._apply_language()

    def _draw_hero_icon(self, _area: Gtk.DrawingArea, cr: cairo.Context, w: int, h: int) -> None:
        if self._hero_icon_surface is not None and _draw_surface_fit(cr, self._hero_icon_surface, w, h):
            return
        _draw_run_hero_icon(cr, w, h)

    def _draw_shield_icon(self, _area: Gtk.DrawingArea, cr: cairo.Context, w: int, h: int) -> None:
        if self._uac_shield_surface is not None and _draw_surface_fit(cr, self._uac_shield_surface, w, h):
            return
        _draw_uac_shield(cr, w, h)

    def _sync_history_combo(self) -> None:
        self.combo_box.set_items([(cmd, cmd) for cmd in self.history[:12]], emit=False)

    def apply_prefill(self, prefill: str | None) -> None:
        self.history = load_history()
        self._sync_history_combo()
        self._hist_index = -1
        self._draft_text = ""
        self._reset_tab_state()
        self._hide_error()

        if prefill is not None:
            initial = prefill
        elif self.history:
            initial = self.history[0]
        else:
            initial = ""

        self._set_entry_programmatic(initial)
        self._sync_ok_sensitivity()
        GLib.idle_add(self._focus_and_select_entry)

    def _focus_and_select_entry(self) -> bool:
        if not self.in_destruction():
            self.entry.grab_focus()
            if self.entry.get_text():
                self.entry.select_region(0, -1)
        return False

    # -----------------------------------------------------------------------
    # Entry, ComboBox Focus & Error Banner Helpers
    # -----------------------------------------------------------------------

    def _set_entry_programmatic(self, text: str) -> None:
        self._suppress_change = True
        try:
            self.combo_box.set_text(text, emit=False)
            self.entry.set_position(-1)
            self.combo_box.close_completions_popup()
        finally:
            self._suppress_change = False
        self._sync_ok_sensitivity()

    def _sync_ok_sensitivity(self) -> None:
        has_text = bool(self.entry.get_text().strip())
        self.ok_btn.set_sensitive(has_text)

    def _sync_combo_focus(self, *_args: Any) -> None:
        pop_open = (
            (self._history_pop is not None and self._history_pop.is_visible())
            or (self.combo_box._active_popover is not None and self.combo_box._active_popover.get_visible())
        )
        if self.entry.has_focus() or pop_open:
            self.combo_box.add_css_class("focused")
        else:
            self.combo_box.remove_css_class("focused")
            self.combo_box.close_completions_popup()

    def _on_entry_changed(self, *_args: Any) -> None:
        self._sync_ok_sensitivity()
        if self._suppress_change:
            return
        self._hist_index = -1
        self._reset_tab_state()
        self._hide_error()
        # Live SHAutoComplete dropdown (MRU history + Win7 aliases + $PATH + filesystem paths)
        cur = self.entry.get_text()
        if cur.strip():
            matches = suggest_run_completions(
                cur,
                self.history,
                path_commands=self._path_commands_cache,
                limit=10,
            )
            if matches and not (len(matches) == 1 and matches[0].lower() == cur.strip().lower()):
                self.combo_box._show_completions_popup(matches)
            else:
                self.combo_box.close_completions_popup()
        else:
            self.combo_box.close_completions_popup()

    def _show_error(self, key: str, **kwargs: str) -> None:
        self._last_error = (key, kwargs)
        self.error_label.set_text(self.i18n.t(key, **kwargs))
        self.error_box.set_visible(True)

    def _hide_error(self) -> None:
        self._last_error = None
        if self.error_box.get_visible():
            self.error_box.set_visible(False)

    # -----------------------------------------------------------------------
    # History Dropdown Popover (Win32MenuPopover)
    # -----------------------------------------------------------------------

    def _dispose_history_popover(self) -> None:
        pop = self._history_pop
        self._history_pop = None
        if pop is not None:
            try:
                pop.close_submenus()
                pop.popdown()
                if pop.get_parent() is not None:
                    pop.unparent()
            except Exception:
                pass

    def _on_combo_context_menu(self, _g: Gtk.GestureClick, _n: int, x: float, y: float) -> None:
        self._dispose_history_popover()
        pop = Win32MenuPopover(self.combo_box, extra_class="aero7-run-history-pop", min_width=180)
        pop.add_item(
            self.i18n.t("history.clear"),
            self._on_clear_history,
            icon_name="edit-clear-symbolic",
            sensitive=bool(self.history),
        )
        self._history_pop = pop
        pop.popup_at(x, y)

    def _toggle_history_popover(self) -> None:
        self.history = load_history()
        self._sync_history_combo()
        self.combo_box.close_completions_popup()
        self.combo_box.toggle_popup(focus_selected=True)
        self._sync_combo_focus()

    def _on_clear_history(self) -> None:
        self.history = []
        self._hist_index = -1
        save_history([])
        self._sync_history_combo()
        self._reset_tab_state()
        self.entry.grab_focus()

    def _on_drop_clicked(self, *_args: Any) -> None:
        # Guard against GTK4 autohide closing on press and clicked firing on release
        if time.monotonic() - self._pop_closed_at < 0.22:
            return
        self._toggle_history_popover()

    def _on_history_pop_closed(self, *_args: Any) -> None:
        self._pop_closed_at = time.monotonic()
        self.drop_btn.remove_css_class("open")
        self._sync_combo_focus()

    def _on_history_item_picked(self, idx: int, cmd: str) -> None:
        self._hist_index = idx
        self._reset_tab_state()
        self._hide_error()
        self._set_entry_programmatic(cmd)
        self.entry.grab_focus()
        self.entry.set_position(-1)

    # -----------------------------------------------------------------------
    # Keyboard Navigation: Escape, Ctrl+Shift+Enter, Up/Down History, Tab
    # -----------------------------------------------------------------------

    @staticmethod
    def _is_ctrl_shift_enter(keyval: int, mods: int) -> bool:
        has_alt = bool(mods & Gdk.ModifierType.ALT_MASK)
        has_ctrl = bool(mods & Gdk.ModifierType.CONTROL_MASK)
        has_shift = bool(mods & Gdk.ModifierType.SHIFT_MASK)
        return (
            keyval in (Gdk.KEY_Return, Gdk.KEY_KP_Enter)
            and has_ctrl
            and has_shift
            and not has_alt
        )

    def _on_window_key_pressed(
        self,
        _ctrl: Gtk.EventControllerKey,
        keyval: int,
        _keycode: int,
        state: Gdk.ModifierType,
    ) -> bool:
        mods = state & Gtk.accelerator_get_default_mod_mask()
        if self._is_ctrl_shift_enter(keyval, mods):
            if self._history_pop is not None and self._history_pop.is_visible():
                self._history_pop.popdown()
            self._execute_current_command(force_admin=True)
            return True
        if keyval == Gdk.KEY_Escape:
            if self.combo_box._completion_popover is not None and self.combo_box._completion_popover.get_visible():
                self.combo_box.close_completions_popup()
                self.entry.grab_focus()
                return True
            if self.combo_box._active_popover is not None and self.combo_box._active_popover.get_visible():
                self.combo_box.close_popup()
                self.entry.grab_focus()
                return True
            if self._history_pop is not None and self._history_pop.is_visible():
                self._history_pop.popdown()
                self.entry.grab_focus()
                return True
            self.close()
            return True
        return False

    def _on_entry_key_pressed(
        self,
        _ctrl: Gtk.EventControllerKey,
        keyval: int,
        _keycode: int,
        state: Gdk.ModifierType,
    ) -> bool:
        mods = state & Gtk.accelerator_get_default_mod_mask()
        has_alt = bool(mods & Gdk.ModifierType.ALT_MASK)
        has_ctrl = bool(mods & Gdk.ModifierType.CONTROL_MASK)
        has_shift = bool(mods & Gdk.ModifierType.SHIFT_MASK)

        # Classic Win7 Run shortcut: Ctrl+Shift+Enter immediately runs elevated (pkexec)
        if self._is_ctrl_shift_enter(keyval, mods):
            self._execute_current_command(force_admin=True)
            return True

        # Classic Win7 ComboBox shortcuts: Alt+Down or F4 toggles dropdown
        if (keyval == Gdk.KEY_Down and has_alt) or (keyval == Gdk.KEY_F4 and not mods):
            self._toggle_history_popover()
            return True

        # Down arrow: cycle forward through MRU history
        if keyval == Gdk.KEY_Down and not mods:
            if not self.history:
                return False
            self._reset_tab_state()
            self._hide_error()
            if self._hist_index == -1:
                self._draft_text = self.entry.get_text()
                self._hist_index = 0
            elif self._hist_index < len(self.history) - 1:
                self._hist_index += 1
            self._set_entry_programmatic(self.history[self._hist_index])
            return True

        # Up arrow: cycle backward through history (or recall latest from draft)
        if keyval == Gdk.KEY_Up and not mods:
            if not self.history:
                return False
            self._reset_tab_state()
            self._hide_error()
            if self._hist_index == -1:
                self._draft_text = self.entry.get_text()
                self._hist_index = 0
                self._set_entry_programmatic(self.history[0])
            elif self._hist_index > 0:
                self._hist_index -= 1
                self._set_entry_programmatic(self.history[self._hist_index])
            else:
                self._hist_index = -1
                self._set_entry_programmatic(self._draft_text)
            return True

        # Tab completion (only intercepts when non-empty and a completion exists)
        if keyval == Gdk.KEY_Tab and not has_alt and not has_ctrl and not has_shift:
            return self._handle_tab_complete()

        self._reset_tab_state()
        return False

    def _start_path_scan_async(self) -> None:
        if self._path_scan_started or self._path_commands_cache is not None:
            return
        self._path_scan_started = True

        def _worker() -> None:
            try:
                cmds = _scan_path_commands()
            except Exception:
                cmds = []
            self._path_commands_cache = cmds
            pool = list(_COMPLETION_ALIASES) + list(cmds)
            try:
                GLib.idle_add(lambda p=pool: (self.combo_box.set_completions(p), False)[1])
            except Exception:
                pass

        threading.Thread(
            target=_worker,
            name="aero7-run-path-scan",
            daemon=True,
        ).start()

    def _reset_tab_state(self) -> None:
        self._tab_matches = []
        self._tab_index = -1

    def _collect_completions(self, text: str) -> list[str]:
        if not text.strip():
            return []
        if self._path_commands_cache is None and " " not in text and not _looks_like_path(text):
            self._start_path_scan_async()
        return suggest_run_completions(
            text,
            self.history,
            path_commands=self._path_commands_cache,
            limit=60,
        )

    def _handle_tab_complete(self) -> bool:
        cur = self.entry.get_text()
        if not cur.strip():
            return False

        # Continue cycling through existing Tab match ring
        if self._tab_matches and self._tab_index >= 0:
            self._tab_index = (self._tab_index + 1) % len(self._tab_matches)
            self._set_entry_programmatic(self._tab_matches[self._tab_index])
            return True

        matches = self._collect_completions(cur)
        if not matches:
            return False

        if len(matches) == 1:
            if matches[0] == cur:
                return False
            self._set_entry_programmatic(matches[0])
            return True

        lcp = _longest_common_prefix(matches)
        if len(lcp) > len(cur):
            self._set_entry_programmatic(lcp)
            self._tab_matches = matches
            self._tab_index = -1
            return True

        self._tab_matches = matches
        self._tab_index = 0
        self._set_entry_programmatic(matches[0])
        return True

    # -----------------------------------------------------------------------
    # Actions: OK & Browse...
    # -----------------------------------------------------------------------

    def _execute_current_command(self, *, force_admin: bool = False) -> None:
        raw = self.entry.get_text().strip()
        if not raw:
            return
        if self._history_pop is not None and self._history_pop.is_visible():
            self._history_pop.popdown()

        as_admin = bool(force_admin or self.admin_check.get_active())
        if not as_admin and _is_winver_command(raw):
            app = self.get_application()
            if app is not None and hasattr(app, "_present_about_windows"):
                if app._present_about_windows():
                    self.history = record_history(self.history, raw)
                    self.close()
                    return

        ok, err_key, err_kwargs = resolve_and_launch(raw, as_admin=as_admin)
        if ok:
            self.history = record_history(self.history, raw)
            self.close()
            return

        if err_key:
            self._show_error(err_key, **err_kwargs)
        self.entry.grab_focus()
        self.entry.select_region(0, -1)

    def _on_ok_clicked(self, *_args: Any) -> None:
        self._execute_current_command(force_admin=False)

    def _on_browse_clicked(self, *_args: Any) -> None:
        self.combo_box.close_completions_popup()
        self.combo_box.close_popup()
        init_dir: Path = Path.home()
        cur = _strip_matching_quotes(expand_win7_env_vars(self.entry.get_text().strip()))
        if cur:
            try:
                p = Path(os.path.expanduser(cur))
                cand = p if p.is_dir() else p.parent
                if cand.is_dir():
                    init_dir = cand
            except Exception:
                pass

        open_file_dialog(
            self,
            title=self.i18n.t("browse.title"),
            initial_dir=init_dir,
            filters=[
                (self.i18n.t("browse.filter.all"), ["*"]),
                (self.i18n.t("browse.filter.programs"), ["*.sh", "*.py", "*.desktop", "*.AppImage"]),
            ],
            on_select=self._on_browse_selected,
            i18n=self.i18n,
        )

    def _on_browse_selected(self, path: str) -> None:
        if not path:
            return
        formatted = f'"{path}"' if any(ch.isspace() for ch in path) else path
        self._hist_index = -1
        self._reset_tab_state()
        self._hide_error()
        self._set_entry_programmatic(formatted)
        self.entry.grab_focus()
        self.entry.set_position(-1)

    # -----------------------------------------------------------------------
    # Clean Teardown (zero GTK4 unparent warnings)
    # -----------------------------------------------------------------------

    def _cleanup_resources(self) -> None:
        if self._gsettings_handler_id and self.gsettings is not None:
            try:
                self.gsettings.disconnect(self._gsettings_handler_id)
            except Exception:
                pass
            self._gsettings_handler_id = 0
        self._dispose_history_popover()
        if hasattr(self, "combo_box"):
            self.combo_box.close_completions_popup()
            self.combo_box.close_popup()

    def _on_close_request(self, *_args: Any) -> bool:
        self._cleanup_resources()
        return False

    def _on_destroy(self, *_args: Any) -> None:
        self._cleanup_resources()


# ---------------------------------------------------------------------------
# CLI Argument Parsing & Headless `--exec` Helper
# ---------------------------------------------------------------------------

def parse_cli_args(argv: list[str]) -> dict[str, Any]:
    """
    Parse CLI arguments for `aero7-run`:
      - `--prefill <text>` / `--prefill=<text>`: prefill Run dialog input
      - `--about-windows` / `--winver`: open native About Windows dialog (`Aero7AboutWindowsDialog`)
      - `--exec <command>` / `--exec=<command>`: headless alias + `%VAR%` resolver & launcher
      - `--admin` / `--as-admin`: run `--exec` command with elevated `pkexec` privileges
    """
    prefill: str | None = None
    exec_cmd: str | None = None
    about_windows = False
    as_admin = False

    i = 0
    while i < len(argv):
        arg = argv[i]
        if arg.startswith("--prefill="):
            prefill = arg.split("=", 1)[1]
        elif arg == "--prefill" and i + 1 < len(argv):
            i += 1
            prefill = argv[i]
        elif arg in ("--about-windows", "--winver"):
            about_windows = True
        elif arg in ("--admin", "--as-admin"):
            as_admin = True
        elif arg.startswith("--exec="):
            exec_cmd = arg.split("=", 1)[1]
        elif arg == "--exec" and i + 1 < len(argv):
            i += 1
            exec_cmd = argv[i]
        i += 1

    return {
        "prefill": prefill,
        "exec_cmd": exec_cmd,
        "about_windows": about_windows,
        "as_admin": as_admin,
    }


def run_cli_exec(command: str, *, as_admin: bool = False) -> int:
    """Headless `--exec <command>` entrypoint shared with Start Menu direct search run."""
    ok, err_key, err_kwargs = resolve_and_launch(command, as_admin=as_admin)
    if ok:
        return 0
    if err_key:
        template = RUN_STRINGS["en"].get(err_key, "{cmd}")
        try:
            msg = template.format(**err_kwargs)
        except Exception:
            msg = f"Failed to execute: {command}"
        print(msg, file=sys.stderr)
    return 1


# ---------------------------------------------------------------------------
# Single-Instance GTK4 Application
# ---------------------------------------------------------------------------

class Aero7RunApp(Gtk.Application):
    def __init__(self) -> None:
        super().__init__(
            application_id=APP_ID,
            flags=Gio.ApplicationFlags.HANDLES_COMMAND_LINE,
        )
        self._win: Aero7RunWindow | None = None
        self._about_win: Any | None = None

    def _present_window(self, prefill: str | None = None) -> None:
        if self._win is None:
            self._win = Aero7RunWindow(self, prefill=prefill)
            self._win.connect("destroy", self._on_win_destroy)
        elif prefill is not None:
            self._win.apply_prefill(prefill)
        else:
            self._win.apply_prefill(None)
        self._win.present()

    def _present_about_windows(self) -> bool:
        if self._about_win is not None:
            try:
                if not self._about_win.in_destruction():
                    self._about_win.present()
                    return True
            except Exception:
                pass
            self._about_win = None

        dlg = _open_about_windows_dialog(app=self, parent=None)
        if dlg is not None:
            self._about_win = dlg
            try:
                dlg.connect("destroy", self._on_about_win_destroy)
            except Exception:
                pass
            return True

        # Graceful fallback if Aero7AboutWindowsDialog is unavailable
        exe = _resolve_first(("~/.local/bin/aero7-control-panel", "aero7-control-panel"))
        if exe:
            try:
                _spawn_detached([exe, "--page=system"])
                return True
            except Exception:
                pass
        return False

    def do_activate(self) -> None:
        self._present_window(prefill=None)

    def do_command_line(self, command_line: Gio.ApplicationCommandLine) -> int:
        argv = command_line.get_arguments()[1:]
        parsed = parse_cli_args(argv)

        if parsed["exec_cmd"] is not None:
            return run_cli_exec(parsed["exec_cmd"], as_admin=bool(parsed["as_admin"]))

        if parsed["about_windows"]:
            self._present_about_windows()
            return 0

        self._present_window(prefill=parsed["prefill"])
        return 0

    def _on_win_destroy(self, *_args: Any) -> None:
        self._win = None

    def _on_about_win_destroy(self, *_args: Any) -> None:
        self._about_win = None


def main(argv: list[str] | None = None) -> int:
    cli_argv = list(sys.argv if argv is None else argv)
    parsed = parse_cli_args(cli_argv[1:])
    if parsed["exec_cmd"] is not None:
        return run_cli_exec(parsed["exec_cmd"], as_admin=bool(parsed["as_admin"]))
    app = Aero7RunApp()
    return app.run(cli_argv)


if __name__ == "__main__":
    raise SystemExit(main())
