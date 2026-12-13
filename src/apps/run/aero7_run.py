#!/usr/bin/env python3
"""
Aero7 Run - 1:1 Windows 7 Ultimate Run Dialog (Win+R / Super+R)
Engineered natively for AlmaLinux 10 (GNOME 47-49 / GTK 4.16 / PyGObject).

Features:
  - Authentic fixed 424x204 Windows 7 Ultimate Run dialog with Aero7 frosted glass
    frame and single crystal-red [x] close button
  - Pure-white upper content area with 36x36 color icon, wrapped Windows 7 prompt,
    editable history ComboBox (persistent MRU in ~/.config/aero7-run-history.json,
    inline dropdown popover, Up/Down arrow history cycling, Tab completion), and
    subtle inline error banner for unknown commands
  - Classic #f0f0f0 gray dialog footer with right-aligned OK / Cancel / Browse...
    pushbuttons (Gtk.FileDialog for Browse...)
  - Smart Windows 7 -> AlmaLinux 10 command resolver (aliases with/without .exe,
    shell: URIs, local folders -> aero7-explorer, URLs & files -> default handler,
    and full Linux CLI command execution)
  - Full 5-language support (en, zh-CN, zh-TW, ja, ko) synced live to GSettings
"""

from __future__ import annotations

import json
import os
import shlex
import shutil
import subprocess
import sys
import time
from pathlib import Path
from typing import Any

import gi

gi.require_version("Gtk", "4.0")
gi.require_version("Gdk", "4.0")
gi.require_version("Gio", "2.0")
gi.require_version("Pango", "1.0")

from gi.repository import Gdk, Gio, GLib, Gtk, Pango  # noqa: E402

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from common.aero7_window import Aero7AppWindow, BaseI18n, make_color_icon  # noqa: E402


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
        "history.empty": "No recent commands",
        "browse.title": "Browse",
        "browse.filter.all": "All Files (*)",
        "browse.filter.programs": "Programs & Scripts",
        "err.not_found": "Aero7 cannot find '{cmd}'. Make sure you typed the name correctly, and then try again.",
        "err.launch_failed": "Unable to open '{cmd}': {detail}",
    },
    "zh-CN": {
        "title": "运行",
        "desc": "请键入程序、文件夹、文档或 Internet 资源的名称，Aero7 将为您打开它。",
        "open_label": "打开(_O):",
        "btn.ok": "确定",
        "btn.cancel": "取消",
        "btn.browse": "浏览(_B)...",
        "history.empty": "无最近运行记录",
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
        "history.empty": "沒有最近的執行紀錄",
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
        "history.empty": "最近の履歴はありません",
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
        "history.empty": "최근 실행 기록이 없습니다",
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
    try:
        HISTORY_PATH.parent.mkdir(parents=True, exist_ok=True)
        payload = json.dumps(items[:MAX_HISTORY], ensure_ascii=False, indent=2) + "\n"
        tmp = HISTORY_PATH.with_suffix(".json.tmp")
        tmp.write_text(payload, encoding="utf-8")
        os.replace(tmp, HISTORY_PATH)
    except Exception:
        try:
            HISTORY_PATH.write_text(
                json.dumps(items[:MAX_HISTORY], ensure_ascii=False, indent=2) + "\n",
                encoding="utf-8",
            )
        except Exception:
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
    "cmd": (("ptyxis", "kgx", "gnome-terminal", "xterm"), ()),
    "powershell": (("ptyxis", "kgx", "gnome-terminal", "xterm"), ()),
    "wt": (("ptyxis", "kgx", "gnome-terminal", "xterm"), ()),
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
    "mmsys.cpl": (("gnome-control-center",), ("sound",)),
    "sysdm.cpl": (("~/.local/bin/aero7-control-panel", "aero7-control-panel"), ("--page=system",)),
    "timedate.cpl": (("~/.local/bin/aero7-control-panel", "aero7-control-panel"), ("--page=region",)),
    "intl.cpl": (("~/.local/bin/aero7-control-panel", "aero7-control-panel"), ("--page=region",)),
    "powercfg.cpl": (("~/.local/bin/aero7-control-panel", "aero7-control-panel"), ("--page=power",)),
    "winver": (("~/.local/bin/aero7-control-panel", "aero7-control-panel"), ("--page=system",)),
    "appwiz.cpl": (("~/.local/bin/aero7-control-panel", "aero7-control-panel"), ("--page=programs",)),
    "snippingtool": (("~/.local/bin/aero7-snipping", "aero7-snipping"), ()),
    "gadgets": (("~/.local/bin/aero7-gadgets", "aero7-gadgets"), ()),
    "sidebar": (("~/.local/bin/aero7-gadgets", "aero7-gadgets"), ("--showcase",)),
    "stikynot": (("~/.local/bin/aero7-gadgets", "aero7-gadgets"), ("--gadget=notes",)),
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
}

_SHELL_DIR_ALIASES: dict[str, str] = {
    "shell:downloads": "~/Downloads",
    "shell:documents": "~/Documents",
    "shell:desktop": "~/Desktop",
    "shell:pictures": "~/Pictures",
    "shell:music": "~/Music",
    "shell:videos": "~/Videos",
    "shell:home": "~",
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
    "sysdm.cpl",
    "appwiz.cpl",
    "ncpa.cpl",
    "aero7",
    "personalize",
    "desk.cpl",
    "iexplore",
    "msedge",
    "firefox",
    "shell:trash",
    "shell:computer",
    "shell:downloads",
    "shell:documents",
    "shell:desktop",
    "shell:pictures",
)


def _looks_like_path(text: str) -> bool:
    return text == "~" or text.startswith(("~/", "/", "./", "../")) or "/" in text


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


def _spawn_detached(argv: list[str]) -> None:
    subprocess.Popen(
        argv,
        start_new_session=True,
        stdin=subprocess.DEVNULL,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
    )


def _open_in_explorer(target: str, fallback_uri: str | None = None) -> tuple[bool, str | None, dict[str, str]]:
    exe = _resolve_first(_EXPLORER_CANDIDATES)
    if exe:
        arg = target
        if target == "aero7://computer" and Path(exe).name == "nautilus":
            arg = "computer:///"
        try:
            _spawn_detached([exe, arg])
            return (True, None, {})
        except Exception as exc:
            return (False, "err.launch_failed", {"cmd": target, "detail": str(exc)})
    uri = fallback_uri or target
    try:
        Gio.AppInfo.launch_default_for_uri(uri, None)
        return (True, None, {})
    except Exception as exc:
        return (False, "err.launch_failed", {"cmd": target, "detail": str(exc)})


def _launch_local_file(path: Path, extra_args: list[str], raw_cmd: str) -> tuple[bool, str | None, dict[str, str]]:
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
            _spawn_detached([str(path), *extra_args])
            return (True, None, {})
        except Exception as exc:
            return (False, "err.launch_failed", {"cmd": raw_cmd, "detail": str(exc)})

    try:
        uri = path.resolve().as_uri()
        Gio.AppInfo.launch_default_for_uri(uri, None)
        return (True, None, {})
    except Exception as exc:
        return (False, "err.launch_failed", {"cmd": raw_cmd, "detail": str(exc)})


def resolve_and_launch(raw_input: str) -> tuple[bool, str | None, dict[str, str]]:
    """
    Resolve Windows 7 aliases, shell: URIs, directories, URLs, local files, or
    Linux CLI commands and launch them cleanly on AlmaLinux 10.
    Returns (success, error_i18n_key, format_kwargs).
    """
    raw = raw_input.strip()
    if not raw:
        return (False, None, {})

    low = raw.lower()

    # 1. Special Windows shell: / trash:/// / aero7:// URIs
    if low in _SHELL_URI_ALIASES:
        target = _SHELL_URI_ALIASES[low]
        fallback = "trash:///" if target == "trash:///" else None
        return _open_in_explorer(target, fallback_uri=fallback)

    if low in _SHELL_DIR_ALIASES:
        folder = Path(os.path.expanduser(_SHELL_DIR_ALIASES[low]))
        if folder.is_dir():
            return _open_in_explorer(str(folder), fallback_uri=folder.resolve().as_uri())
        return (False, "err.not_found", {"cmd": raw})

    if low.startswith("aero7://"):
        return _open_in_explorer(raw)

    # 2. Standard URLs (https://, http://, file://, ftp://, mailto:)
    if any(low.startswith(scheme) for scheme in _URI_SCHEMES) and not any(ch.isspace() for ch in raw):
        try:
            Gio.AppInfo.launch_default_for_uri(raw, None)
            return (True, None, {})
        except Exception as exc:
            return (False, "err.launch_failed", {"cmd": raw, "detail": str(exc)})

    # 3. Direct whole-string local directory or file path (handles spaces cleanly)
    unquoted = _strip_matching_quotes(raw)
    if _looks_like_path(unquoted):
        expanded = Path(os.path.expanduser(unquoted))
        if expanded.is_dir():
            return _open_in_explorer(str(expanded), fallback_uri=expanded.resolve().as_uri())
        if expanded.is_file():
            return _launch_local_file(expanded, [], raw)

    # 4. Tokenize into command + arguments
    try:
        tokens = shlex.split(raw)
    except ValueError:
        tokens = raw.split()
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
        if exe:
            try:
                _spawn_detached([exe, *prefix_args, *extra_args])
                return (True, None, {})
            except Exception as exc:
                return (False, "err.launch_failed", {"cmd": raw, "detail": str(exc)})
        return (False, "err.not_found", {"cmd": raw})

    # 6. Path-based first token with arguments (e.g., ~/bin/tool --flag or "/path/app" arg1)
    if _looks_like_path(cmd_token):
        expanded = Path(os.path.expanduser(cmd_token))
        if expanded.is_dir() and not extra_args:
            return _open_in_explorer(str(expanded), fallback_uri=expanded.resolve().as_uri())
        if expanded.is_file():
            return _launch_local_file(expanded, extra_args, raw)
        return (False, "err.not_found", {"cmd": raw})

    # 7. Standard Linux CLI command in ~/.local/bin or $PATH
    exe = _resolve_executable(cmd_token)
    if exe:
        try:
            _spawn_detached([exe, *extra_args])
            return (True, None, {})
        except Exception as exc:
            return (False, "err.launch_failed", {"cmd": raw, "detail": str(exc)})

    # 8. Bare "www.example.com" Internet resource shorthand
    if len(tokens) == 1 and low.startswith("www.") and "." in low[4:]:
        try:
            Gio.AppInfo.launch_default_for_uri(f"https://{raw}", None)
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
    expanded = os.path.expanduser(token)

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


# ---------------------------------------------------------------------------
# Aero7 Run Dialog Window (1:1 Windows 7 Ultimate Win+R)
# ---------------------------------------------------------------------------

class Aero7RunWindow(Aero7AppWindow):
    def __init__(self, app: Gtk.Application, prefill: str | None = None) -> None:
        super().__init__(
            app=app,
            title="Run",
            icon_name="system-run",
            width=486,
            height=236,
            show_min=False,
            show_max=False,
            white_client=True,
            extra_css=Path(__file__).resolve().parent / "run.css",
        )
        self.add_css_class("aero7-run-window")
        self.set_resizable(False)
        self.set_size_request(486, 236)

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

        # Tab-completion state
        self._path_commands_cache: list[str] | None = None
        self._tab_matches: list[str] = []
        self._tab_index: int = -1

        self._build_ui()
        self._install_controllers()
        self._apply_language()
        self.apply_prefill(prefill)

        self.connect("close-request", self._on_close_request)
        self.connect("destroy", self._on_destroy)

    # -----------------------------------------------------------------------
    # UI Construction
    # -----------------------------------------------------------------------

    def _build_ui(self) -> None:
        # 1. Top Pure-White Content Area
        body = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=0)
        body.add_css_class("aero7-run-body")
        body.set_hexpand(True)
        body.set_vexpand(True)

        # Row 1: 32x32 color icon + wrapped two-line Windows 7 instruction prompt
        top_row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=14)
        top_row.set_hexpand(True)

        self.hero_icon = make_color_icon(
            "system-run",
            32,
            "aero7-run-hero-icon",
            fallback="utilities-terminal",
        )
        self.hero_icon.set_valign(Gtk.Align.START)
        top_row.append(self.hero_icon)

        self.desc_label = Gtk.Label(xalign=0.0, yalign=0.0)
        self.desc_label.add_css_class("aero7-run-desc")
        self.desc_label.set_wrap(True)
        self.desc_label.set_wrap_mode(Pango.WrapMode.WORD_CHAR)
        self.desc_label.set_max_width_chars(50)
        self.desc_label.set_hexpand(True)
        top_row.append(self.desc_label)
        body.append(top_row)

        # Row 2: Open: label + Authentic Windows 7 Editable History ComboBox
        input_row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=10)
        input_row.add_css_class("aero7-run-input-row")
        input_row.set_hexpand(True)

        self.open_label = Gtk.Label(xalign=0.0)
        self.open_label.add_css_class("aero7-run-open-label")
        self.open_label.set_use_underline(True)
        self.open_label.set_valign(Gtk.Align.CENTER)
        input_row.append(self.open_label)

        self.combo_box = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=0)
        self.combo_box.add_css_class("aero7-run-combo")
        self.combo_box.set_hexpand(True)
        self.combo_box.set_valign(Gtk.Align.CENTER)

        self.entry = Gtk.Entry()
        self.entry.add_css_class("aero7-run-entry")
        self.entry.set_hexpand(True)
        self.entry.connect("changed", self._on_entry_changed)
        self.entry.connect("activate", lambda _e: self._on_ok_clicked())
        self.entry.connect("notify::has-focus", self._sync_combo_focus)
        self.combo_box.append(self.entry)

        self.drop_btn = Gtk.Button()
        self.drop_btn.add_css_class("aero7-run-drop-btn")
        self.drop_btn.set_focusable(False)
        self.drop_btn.set_child(Gtk.Label(label="▾"))
        self.drop_btn.connect("clicked", self._on_drop_clicked)
        self.combo_box.append(self.drop_btn)

        self.open_label.set_mnemonic_widget(self.entry)
        input_row.append(self.combo_box)
        body.append(input_row)

        # Inline History Dropdown Popover anchored cleanly to combo_box
        self._history_pop: Gtk.Popover | None = Gtk.Popover()
        self._history_pop.add_css_class("aero7-run-history-pop")
        self._history_pop.set_has_arrow(False)
        self._history_pop.set_autohide(True)
        self._history_pop.set_position(Gtk.PositionType.BOTTOM)
        self._history_pop.set_parent(self.combo_box)
        self._history_pop.connect("closed", self._on_history_pop_closed)

        self._hist_scroll = Gtk.ScrolledWindow()
        self._hist_scroll.set_policy(Gtk.PolicyType.NEVER, Gtk.PolicyType.AUTOMATIC)
        self._hist_scroll.set_propagate_natural_height(True)
        self._hist_scroll.set_propagate_natural_width(False)
        self._hist_scroll.set_max_content_height(188)

        self._history_list = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=0)
        self._hist_scroll.set_child(self._history_list)
        self._history_pop.set_child(self._hist_scroll)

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

        # 2. Bottom Classic Gray Dialog Footer (#f0f0f0 + 1px #dfdfdf hairline)
        footer = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=0)
        footer.add_css_class("aero7-dialog-footer")
        footer.add_css_class("aero7-run-footer")
        footer.set_hexpand(True)

        btn_strip = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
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
        self.ok_btn.set_label(self.i18n.t("btn.ok"))
        self.cancel_btn.set_label(self.i18n.t("btn.cancel"))
        self.browse_btn.set_label(self.i18n.t("btn.browse"))
        if self._last_error is not None:
            key, kwargs = self._last_error
            self.error_label.set_text(self.i18n.t(key, **kwargs))

    def _on_lang_changed(self, *_args: Any) -> None:
        self.i18n.refresh()
        self._apply_language()

    def apply_prefill(self, prefill: str | None) -> None:
        self.history = load_history()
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
            self.entry.set_text(text)
            self.entry.set_position(-1)
        finally:
            self._suppress_change = False
        self._sync_ok_sensitivity()

    def _sync_ok_sensitivity(self) -> None:
        has_text = bool(self.entry.get_text().strip())
        self.ok_btn.set_sensitive(has_text)

    def _sync_combo_focus(self, *_args: Any) -> None:
        pop_open = self._history_pop is not None and self._history_pop.is_visible()
        if self.entry.has_focus() or pop_open:
            self.combo_box.add_css_class("focused")
        else:
            self.combo_box.remove_css_class("focused")

    def _on_entry_changed(self, *_args: Any) -> None:
        self._sync_ok_sensitivity()
        if self._suppress_change:
            return
        self._hist_index = -1
        self._reset_tab_state()
        self._hide_error()

    def _show_error(self, key: str, **kwargs: str) -> None:
        self._last_error = (key, kwargs)
        self.error_label.set_text(self.i18n.t(key, **kwargs))
        self.error_box.set_visible(True)

    def _hide_error(self) -> None:
        self._last_error = None
        if self.error_box.get_visible():
            self.error_box.set_visible(False)

    # -----------------------------------------------------------------------
    # History Dropdown Popover
    # -----------------------------------------------------------------------

    def _rebuild_history_popover(self) -> None:
        child = self._history_list.get_first_child()
        while child is not None:
            nxt = child.get_next_sibling()
            self._history_list.remove(child)
            child = nxt

        if not self.history:
            empty_lbl = Gtk.Label(label=self.i18n.t("history.empty"), xalign=0.0)
            empty_lbl.add_css_class("aero7-run-hist-empty")
            self._history_list.append(empty_lbl)
            return

        for idx, cmd in enumerate(self.history):
            btn = Gtk.Button()
            btn.add_css_class("aero7-run-hist-item")
            lbl = Gtk.Label(label=cmd, xalign=0.0)
            lbl.set_ellipsize(Pango.EllipsizeMode.END)
            lbl.set_max_width_chars(38)
            lbl.set_hexpand(True)
            btn.set_child(lbl)
            btn.connect("clicked", self._on_history_item_picked, idx, cmd)
            self._history_list.append(btn)

    def _toggle_history_popover(self) -> None:
        if self._history_pop is None:
            return
        if self._history_pop.is_visible():
            self._history_pop.popdown()
            return
        self.history = load_history()
        self._rebuild_history_popover()
        width = self.combo_box.get_width()
        if width > 40:
            inner_w = max(width - 4, 240)
            self._hist_scroll.set_min_content_width(inner_w)
            self._hist_scroll.set_max_content_width(inner_w)
            self._history_pop.set_size_request(width, -1)
        self.drop_btn.add_css_class("open")
        self._history_pop.popup()
        self._sync_combo_focus()

    def _on_drop_clicked(self, *_args: Any) -> None:
        # Guard against GTK4 autohide closing on press and clicked firing on release
        if time.monotonic() - self._pop_closed_at < 0.22:
            return
        self._toggle_history_popover()

    def _on_history_pop_closed(self, *_args: Any) -> None:
        self._pop_closed_at = time.monotonic()
        self.drop_btn.remove_css_class("open")
        self._sync_combo_focus()

    def _on_history_item_picked(self, _btn: Gtk.Button, idx: int, cmd: str) -> None:
        if self._history_pop is not None:
            self._history_pop.popdown()
        self._hist_index = idx
        self._reset_tab_state()
        self._hide_error()
        self._set_entry_programmatic(cmd)
        self.entry.grab_focus()
        self.entry.set_position(-1)

    # -----------------------------------------------------------------------
    # Keyboard Navigation: Escape, Up/Down History Cycling, Tab Completion
    # -----------------------------------------------------------------------

    def _on_window_key_pressed(
        self,
        _ctrl: Gtk.EventControllerKey,
        keyval: int,
        _keycode: int,
        _state: Gdk.ModifierType,
    ) -> bool:
        if keyval == Gdk.KEY_Escape:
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

    def _reset_tab_state(self) -> None:
        self._tab_matches = []
        self._tab_index = -1

    def _collect_completions(self, text: str) -> list[str]:
        if not text.strip():
            return []

        # Path completion when input (or trailing arg) looks like a path
        if _looks_like_path(text) or (" " in text and _looks_like_path(text.rsplit(" ", 1)[-1])):
            return _complete_filesystem_path(text)

        # Single-token command completion: history -> Win7 aliases -> $PATH executables
        low = text.lower()
        seen: set[str] = set()
        results: list[str] = []

        def _add(cand: str) -> None:
            key = cand.lower()
            if key not in seen:
                seen.add(key)
                results.append(cand)

        for item in self.history:
            if item.lower().startswith(low):
                _add(item)

        for alias in _COMPLETION_ALIASES:
            if alias.lower().startswith(low):
                _add(alias)

        if " " not in text:
            if self._path_commands_cache is None:
                self._path_commands_cache = _scan_path_commands()
            for cmd in self._path_commands_cache:
                if cmd.lower().startswith(low):
                    _add(cmd)
                    if len(results) >= 60:
                        break

        return results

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

    def _on_ok_clicked(self, *_args: Any) -> None:
        raw = self.entry.get_text().strip()
        if not raw:
            return
        if self._history_pop is not None and self._history_pop.is_visible():
            self._history_pop.popdown()

        ok, err_key, err_kwargs = resolve_and_launch(raw)
        if ok:
            self.history = record_history(self.history, raw)
            self.close()
            return

        if err_key:
            self._show_error(err_key, **err_kwargs)
        self.entry.grab_focus()
        self.entry.select_region(0, -1)

    def _on_browse_clicked(self, *_args: Any) -> None:
        dialog = Gtk.FileDialog()
        dialog.set_title(self.i18n.t("browse.title"))
        dialog.set_modal(True)

        cur = _strip_matching_quotes(self.entry.get_text().strip())
        if cur:
            try:
                p = Path(os.path.expanduser(cur))
                init_dir = p if p.is_dir() else p.parent
                if init_dir.is_dir():
                    dialog.set_initial_folder(Gio.File.new_for_path(str(init_dir)))
            except Exception:
                pass

        filters = Gio.ListStore.new(Gtk.FileFilter)

        f_all = Gtk.FileFilter()
        f_all.set_name(self.i18n.t("browse.filter.all"))
        f_all.add_pattern("*")
        filters.append(f_all)

        f_prog = Gtk.FileFilter()
        f_prog.set_name(self.i18n.t("browse.filter.programs"))
        f_prog.add_mime_type("application/x-executable")
        f_prog.add_mime_type("application/x-sharedlib")
        f_prog.add_mime_type("application/x-shellscript")
        f_prog.add_mime_type("application/x-desktop")
        f_prog.add_pattern("*.sh")
        f_prog.add_pattern("*.py")
        f_prog.add_pattern("*.desktop")
        f_prog.add_pattern("*.AppImage")
        filters.append(f_prog)

        dialog.set_filters(filters)
        dialog.set_default_filter(f_all)
        dialog.open(self, None, self._on_browse_finished)

    def _on_browse_finished(self, dialog: Gtk.FileDialog, result: Gio.AsyncResult) -> None:
        try:
            gfile = dialog.open_finish(result)
        except GLib.Error:
            return
        if gfile is None:
            return
        path = gfile.get_path()
        if path:
            formatted = f'"{path}"' if any(ch.isspace() for ch in path) else path
        else:
            formatted = gfile.get_uri() or ""
        if not formatted:
            return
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
        if self._history_pop is not None:
            try:
                self._history_pop.popdown()
                self._history_pop.unparent()
            except Exception:
                pass
            self._history_pop = None

    def _on_close_request(self, *_args: Any) -> bool:
        self._cleanup_resources()
        return False

    def _on_destroy(self, *_args: Any) -> None:
        self._cleanup_resources()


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

    def _present_window(self, prefill: str | None = None) -> None:
        if self._win is None:
            self._win = Aero7RunWindow(self, prefill=prefill)
            self._win.connect("destroy", self._on_win_destroy)
        elif prefill is not None:
            self._win.apply_prefill(prefill)
        else:
            self._win.apply_prefill(None)
        self._win.present()

    def do_activate(self) -> None:
        self._present_window(prefill=None)

    def do_command_line(self, command_line: Gio.ApplicationCommandLine) -> int:
        argv = command_line.get_arguments()[1:]
        prefill: str | None = None
        i = 0
        while i < len(argv):
            arg = argv[i]
            if arg.startswith("--prefill="):
                prefill = arg.split("=", 1)[1]
            elif arg == "--prefill" and i + 1 < len(argv):
                i += 1
                prefill = argv[i]
            i += 1

        self._present_window(prefill=prefill)
        return 0

    def _on_win_destroy(self, *_args: Any) -> None:
        self._win = None


def main() -> int:
    app = Aero7RunApp()
    return app.run(sys.argv)


if __name__ == "__main__":
    raise SystemExit(main())
