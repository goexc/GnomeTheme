#!/usr/bin/env python3
"""
Aero7 Shut Down Windows - 1:1 Windows 7 Ultimate Classic Shut Down / Log Off Dialog
Engineered natively for AlmaLinux 10 (GNOME 47-49 / GTK 4.16 / PyGObject / Cairo).

Features:
  - Authentic 628x310 (ADR-0003 Win7 125% @ 100% scale) Windows 7 Ultimate "Shut Down Windows" dialog
    built on shared Aero7DialogWindow (frosted glass outer bezel, pure-text
    titlebar with zero caption control buttons, live dynamic glass tinting)
  - 90px seamless #f0f0f0 brand banner (matching the dialog body with no white
    box and no divider line): auto-detects optional local BYOA banner at
    assets/shutdown-banner.png (content-bbox centered crisp high-DPI draw), or
    renders a 100% clean-room Cairo glowing 4-pane crystal window emblem +
    "Aero7 Glass" + slim "Ultimate" wordmark directly on #f0f0f0
  - Classic #f0f0f0 dialog body: 40x40 Cairo colorful computer/power icon,
    mnemonic prompt, 1:1 Win7 CBS_DROPDOWNLIST Gtk.DropDown (~420x27px, custom
    SignalListItemFactory without checkmark column, arrowless 0px sharp-corner
    popover synced live to button width) for the 5 classic actions in authentic
    Win7 order (Switch user, Log off, Restart, Sleep, Shut down), live
    per-action description, and right-aligned 98x27 OK / Cancel / Help(H)
    glossy pushbuttons
  - Persistent last-used action in ~/.config/aero7-shutdown/prefs.json plus
    --action=<id> and --dry-run CLI flags
  - Real, safe Linux / GNOME 49 DBus + systemd/CLI power executor with clean
    fallback chains and zero third-party pip dependencies
  - Full 5-language localization (en, zh-CN, zh-TW, ja, ko) synced live to GSettings
"""

from __future__ import annotations

from dataclasses import dataclass
import inspect
import io
import json
import math
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import threading
from typing import Any

try:
    import cairo
    import gi

    gi.require_version("Gtk", "4.0")
    gi.require_version("Gdk", "4.0")
    gi.require_version("GdkPixbuf", "2.0")
    gi.require_version("Gio", "2.0")
    gi.require_version("Pango", "1.0")
    gi.require_version("PangoCairo", "1.0")

    from gi.repository import Gdk, GdkPixbuf, Gio, GLib, Gtk, Pango, PangoCairo  # noqa: E402

    _HAS_GTK = True
except ImportError:
    cairo = None  # type: ignore[assignment]
    gi = None  # type: ignore[assignment]
    Gdk = GdkPixbuf = Gio = GLib = Gtk = Pango = PangoCairo = None  # type: ignore[assignment]
    _HAS_GTK = False

if _HAS_GTK:
    sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
    from common.aero7_dwm_bridge import DWM_FLAG_SKIP_TASKBAR  # noqa: E402
    from common.aero7_window import (  # noqa: E402
        Aero7DialogWindow,
        BaseI18n,
        show_aero7_info_dialog,
    )
else:
    DWM_FLAG_SKIP_TASKBAR = 1 << 1

    class Aero7DialogWindow:  # type: ignore[no-redef]
        pass

    class BaseI18n:  # type: ignore[no-redef]
        def __init__(self, strings: dict[str, dict[str, str]], settings: Any = None) -> None:
            self._strings = strings
            self.settings = settings
            self.lang = "en"

        def refresh(self) -> str:
            return self.lang

        def t(self, key: str, **kwargs: Any) -> str:
            raw = self._strings.get(self.lang, {}).get(key) or self._strings.get("en", {}).get(key) or key
            return raw.format(**kwargs) if kwargs else raw

    class _GtkApplicationStub:
        pass

    class _GtkStub:
        Application = _GtkApplicationStub

    Gtk = _GtkStub  # type: ignore[assignment]
    show_aero7_info_dialog = None  # type: ignore[assignment]


APP_ID = "org.aero7.Shutdown"
DIALOG_WIDTH = 628
DIALOG_HEIGHT = 310
BANNER_HEIGHT = 90
COMPUTER_ICON_SIZE = 40
DROPDOWN_TARGET_WIDTH = 420

DIALOG_BG_HEX = "#f0f0f0"
DIALOG_BG_RGB: tuple[float, float, float] = (240.0 / 255.0, 240.0 / 255.0, 240.0 / 255.0)

PREFS_DIR = Path.home() / ".config" / "aero7-shutdown"
PREFS_PATH = PREFS_DIR / "prefs.json"
BYOA_BANNER_PATH = Path(__file__).resolve().parent / "assets" / "shutdown-banner.png"
APP_CSS_PATH = Path(__file__).resolve().parent / "shutdown.css"

ACTIONS: tuple[str, ...] = (
    "switch-user",
    "logout",
    "restart",
    "sleep",
    "shutdown",
)
OPTIONAL_ACTIONS: tuple[str, ...] = ("hibernate",)
ALL_SUPPORTED_ACTIONS: tuple[str, ...] = ACTIONS + OPTIONAL_ACTIONS
DEFAULT_ACTION = "shutdown"

ACTION_ALIASES: dict[str, str] = {
    "switch-user": "switch-user",
    "switch_user": "switch-user",
    "switchuser": "switch-user",
    "switch": "switch-user",
    "logout": "logout",
    "log-out": "logout",
    "logoff": "logout",
    "log-off": "logout",
    "signout": "logout",
    "sign-out": "logout",
    "sleep": "sleep",
    "suspend": "sleep",
    "standby": "sleep",
    "restart": "restart",
    "reboot": "restart",
    "shutdown": "shutdown",
    "shut-down": "shutdown",
    "poweroff": "shutdown",
    "power-off": "shutdown",
    "halt": "shutdown",
}

OPTIONAL_ACTION_ALIASES: dict[str, str] = {
    "hibernate": "hibernate",
    "hibernation": "hibernate",
    "suspend-to-disk": "hibernate",
}

_CAN_HIBERNATE_CACHE: bool | None = None


# ---------------------------------------------------------------------------
# 5-Language Localization (Windows 7 Ultimate Authentic Strings)
# ---------------------------------------------------------------------------

SHUTDOWN_STRINGS: dict[str, dict[str, str]] = {
    "en": {
        "title": "Shut Down Windows",
        "banner.edition": "Ultimate",
        "prompt": "_What do you want the computer to do?",
        "action.switch-user.label": "Switch user",
        "action.switch-user.desc": "Switches users without closing your programs.",
        "action.logout.label": "Log off",
        "action.logout.desc": "Closes all programs and logs you off.",
        "action.sleep.label": "Sleep",
        "action.sleep.desc": "Keeps your session in memory and puts the computer in a low-power state.",
        "action.hibernate.label": "Hibernate",
        "action.hibernate.desc": "Saves your session to disk and turns off the computer so you can resume where you left off.",
        "action.restart.label": "Restart",
        "action.restart.desc": "Closes all programs, shuts down the computer, and then starts it again.",
        "action.shutdown.label": "Shut down",
        "action.shutdown.desc": "Closes all programs and turns off the computer.",
        "btn.ok": "OK",
        "btn.cancel": "Cancel",
        "btn.help": "_Help",
        "btn.close": "Close",
        "help.title": "Shut Down Windows - Help",
        "help.heading": "Choosing a power or session option",
        "help.intro": "Select an option from the list and click OK to perform it:",
        "help.shortcuts": "Shortcuts: Up/Down or S/R/L/U changes selection, Enter confirms, Esc cancels, Alt+W focuses the list.",
        "err.title": "Shut Down Windows",
        "err.heading": "Unable to complete \"{action}\"",
        "err.detail": "The system session or power service could not complete this request:\n{detail}",
    },
    "zh-CN": {
        "title": "关闭 Windows",
        "banner.edition": "旗舰版",
        "prompt": "希望计算机做什么(_W)?",
        "action.switch-user.label": "切换用户",
        "action.switch-user.desc": "在不关闭程序的情况下切换用户。",
        "action.logout.label": "注销",
        "action.logout.desc": "关闭程序并注销。",
        "action.sleep.label": "睡眠",
        "action.sleep.desc": "在内存中保存会话，使计算机处于低能耗状态。",
        "action.hibernate.label": "休眠",
        "action.hibernate.desc": "将会话保存到磁盘并关闭计算机，以便下次开机后恢复原状。",
        "action.restart.label": "重新启动",
        "action.restart.desc": "关闭所有程序，关闭计算机，然后重新启动。",
        "action.shutdown.label": "关机",
        "action.shutdown.desc": "关闭所有程序并关闭计算机。",
        "btn.ok": "确定",
        "btn.cancel": "取消",
        "btn.help": "帮助(_H)",
        "btn.close": "关闭",
        "help.title": "电源与会话选项帮助",
        "help.heading": "选择电源或会话选项",
        "help.intro": "从下拉列表中选择一项操作，然后点击“确定”立即执行：",
        "help.shortcuts": "快捷键：方向键或 S/R/L/U 快速切换选项，Enter 确认执行，Esc 取消关闭，Alt+W 定位到下拉框。",
        "err.title": "关闭 Windows",
        "err.heading": "无法执行“{action}”",
        "err.detail": "系统会话或电源服务未能完成该请求：\n{detail}",
    },
    "zh-TW": {
        "title": "關閉 Windows",
        "banner.edition": "旗艦版",
        "prompt": "您要電腦執行什麼動作(_W)?",
        "action.switch-user.label": "切換使用者",
        "action.switch-user.desc": "在不關閉程式的情況下切換使用者。",
        "action.logout.label": "登出",
        "action.logout.desc": "關閉程式並登出。",
        "action.sleep.label": "睡眠",
        "action.sleep.desc": "將工作階段保留在記憶體中，並讓電腦進入低耗電狀態。",
        "action.hibernate.label": "休眠",
        "action.hibernate.desc": "將工作階段儲存到磁碟並關閉電腦，以便下次開機時恢復工作進度。",
        "action.restart.label": "重新啟動",
        "action.restart.desc": "關閉所有程式，關閉電腦，然後重新啟動。",
        "action.shutdown.label": "關機",
        "action.shutdown.desc": "關閉所有程式並關閉電腦。",
        "btn.ok": "確定",
        "btn.cancel": "取消",
        "btn.help": "說明(_H)",
        "btn.close": "關閉",
        "help.title": "電源與工作階段選項說明",
        "help.heading": "選擇電源或工作階段選項",
        "help.intro": "從下拉式清單中選擇一項動作，然後按一下「確定」以執行：",
        "help.shortcuts": "快速鍵：方向鍵或 S/R/L/U 切換選項，Enter 確認，Esc 取消，Alt+W 聚焦清單。",
        "err.title": "關閉 Windows",
        "err.heading": "無法執行「{action}」",
        "err.detail": "系統工作階段或電源服務無法完成此要求：\n{detail}",
    },
    "ja": {
        "title": "Windows のシャットダウン",
        "banner.edition": "Ultimate",
        "prompt": "実行する操作を選んでください(_W):",
        "action.switch-user.label": "ユーザーの切り替え",
        "action.switch-user.desc": "プログラムを閉じないでユーザーを切り替えます。",
        "action.logout.label": "ログオフ",
        "action.logout.desc": "プログラムを閉じてログオフします。",
        "action.sleep.label": "スリープ",
        "action.sleep.desc": "セッションをメモリに保持したまま、低電力状態にします。",
        "action.hibernate.label": "休止状態",
        "action.hibernate.desc": "セッションをディスクに保存してコンピューターの電源を切り、次回起動時に作業を再開できるようにします。",
        "action.restart.label": "再起動",
        "action.restart.desc": "すべてのプログラムを閉じて、コンピューターをシャットダウンしてから再起動します。",
        "action.shutdown.label": "シャットダウン",
        "action.shutdown.desc": "すべてのプログラムを閉じて、コンピューターをシャットダウンします。",
        "btn.ok": "OK",
        "btn.cancel": "キャンセル",
        "btn.help": "ヘルプ(_H)",
        "btn.close": "閉じる",
        "help.title": "電源オプションのヘルプ",
        "help.heading": "電源およびセッション オプションの選択",
        "help.intro": "一覧から操作を選択し、[OK] をクリックして実行します:",
        "help.shortcuts": "ショートカット: 上下キーまたは S/R/L/U で選択、Enter で実行、Esc でキャンセル、Alt+W で一覧に移動します。",
        "err.title": "Windows のシャットダウン",
        "err.heading": "「{action}」を実行できませんでした",
        "err.detail": "システム セッションまたは電源サービスで要求を完了できませんでした:\n{detail}",
    },
    "ko": {
        "title": "Windows 종료",
        "banner.edition": "Ultimate",
        "prompt": "컴퓨터에서 수행할 작업을 선택하십시오(_W).",
        "action.switch-user.label": "사용자 전환",
        "action.switch-user.desc": "프로그램을 닫지 않고 사용자를 전환합니다.",
        "action.logout.label": "로그오프",
        "action.logout.desc": "프로그램을 닫고 로그오프합니다.",
        "action.sleep.label": "절전",
        "action.sleep.desc": "세션을 메모리에 유지한 채 컴퓨터를 저전력 상태로 전환합니다.",
        "action.hibernate.label": "최대 절전 모드",
        "action.hibernate.desc": "세션을 디스크에 저장하고 컴퓨터를 끈 다음 다시 시작할 때 작업을 이어서 할 수 있습니다.",
        "action.restart.label": "다시 시작",
        "action.restart.desc": "모든 프로그램을 닫고 컴퓨터를 끈 다음 다시 시작합니다.",
        "action.shutdown.label": "시스템 종료",
        "action.shutdown.desc": "모든 프로그램을 닫고 컴퓨터를 끕니다.",
        "btn.ok": "확인",
        "btn.cancel": "취소",
        "btn.help": "도움말(_H)",
        "btn.close": "닫기",
        "help.title": "전원 및 세션 옵션 도움말",
        "help.heading": "전원 또는 세션 옵션 선택",
        "help.intro": "목록에서 작업을 선택한 다음 [확인]을 클릭하여 실행합니다:",
        "help.shortcuts": "단축키: 위/아래 화살표 또는 S/R/L/U로 선택 변경, Enter로 확인, Esc로 취소, Alt+W로 목록 포커스.",
        "err.title": "Windows 종료",
        "err.heading": "\"{action}\" 작업을 완료할 수 없습니다",
        "err.detail": "시스템 세션 또는 전원 서비스에서 요청을 처리하지 못했습니다:\n{detail}",
    },
}


# ---------------------------------------------------------------------------
# CLI Argument Parsing & Last-Action Persistence (~/.config/aero7-shutdown/)
# ---------------------------------------------------------------------------

@dataclass
class LaunchOptions:
    action: str | None = None
    dry_run: bool = False
    show_help: bool = False


def normalize_action(raw: str | None) -> str | None:
    """Normalize CLI or stored action aliases to a canonical power/session action ID."""
    if not raw:
        return None
    key = raw.strip().lower().replace(" ", "-")
    return ACTION_ALIASES.get(key) or OPTIONAL_ACTION_ALIASES.get(key)


def build_available_actions(*, can_hibernate: bool = False) -> tuple[str, ...]:
    """
    Return the ordered dropdown actions tuple.
    Preserves canonical 5-action Win7 order by default and inserts `"hibernate"`
    directly after `"sleep"` when `systemd-logind` reports hibernation support.
    """
    if can_hibernate:
        return ("switch-user", "logout", "restart", "sleep", "hibernate", "shutdown")
    return ACTIONS


def probe_can_hibernate(
    *,
    use_cache: bool = True,
    probe_fn: Any | None = None,
    timeout_ms: int = 400,
) -> bool:
    """
    Query `org.freedesktop.login1.Manager.CanHibernate()` safely and cache the result.
    Returns True only when logind replies `"yes"` or `"challenge"`.
    """
    global _CAN_HIBERNATE_CACHE
    if use_cache and probe_fn is None and _CAN_HIBERNATE_CACHE is not None:
        return _CAN_HIBERNATE_CACHE

    result = False
    if probe_fn is not None:
        try:
            ans = str(probe_fn() or "").strip().lower()
            result = ans in ("yes", "challenge")
        except Exception:
            result = False
        return result

    if _HAS_GTK and Gio is not None:
        try:
            conn = Gio.bus_get_sync(Gio.BusType.SYSTEM, None)
            ret = conn.call_sync(
                "org.freedesktop.login1",
                "/org/freedesktop/login1",
                "org.freedesktop.login1.Manager",
                "CanHibernate",
                None,
                None,
                Gio.DBusCallFlags.NONE,
                max(100, int(timeout_ms)),
                None,
            )
            if ret is not None:
                val = ret.unpack()[0]
                result = str(val).strip().lower() in ("yes", "challenge")
        except Exception:
            result = False

    if use_cache:
        _CAN_HIBERNATE_CACHE = result
    return result


def parse_cli_args(argv: list[str]) -> LaunchOptions:
    """Parse --action=<id>, --action <id>, --dry-run/-n, and --help/-h cleanly."""
    opts = LaunchOptions()
    i = 0
    while i < len(argv):
        arg = argv[i]
        if arg in ("-h", "--help"):
            opts.show_help = True
        elif arg in ("--dry-run", "-n"):
            opts.dry_run = True
        elif arg.startswith("--action="):
            raw_val = arg.split("=", 1)[1]
            norm = normalize_action(raw_val)
            if norm is not None:
                opts.action = norm
            else:
                print(
                    f"[aero7-shutdown] Ignoring unknown --action value: {raw_val!r}",
                    file=sys.stderr,
                )
        elif arg == "--action" and i + 1 < len(argv):
            i += 1
            raw_val = argv[i]
            norm = normalize_action(raw_val)
            if norm is not None:
                opts.action = norm
            else:
                print(
                    f"[aero7-shutdown] Ignoring unknown --action value: {raw_val!r}",
                    file=sys.stderr,
                )
        i += 1
    return opts


def format_cli_help() -> str:
    return (
        "Usage: aero7-shutdown [OPTIONS]\n"
        "\n"
        "Classic Windows 7 Aero Glass 'Shut Down Windows' confirmation dialog.\n"
        "\n"
        "Options:\n"
        "  --action=ACTION  Pre-select an action: switch-user, logout, restart,\n"
        "                   sleep, suspend, shutdown\n"
        "  --dry-run, -n    Log planned power/session calls without executing them\n"
        "  -h, --help       Show this help message and exit\n"
    )


def load_last_action(prefs_path: Path = PREFS_PATH) -> str:
    """Load last confirmed action from ~/.config/aero7-shutdown/prefs.json."""
    try:
        if prefs_path.is_file():
            data = json.loads(prefs_path.read_text(encoding="utf-8"))
            if isinstance(data, dict):
                saved = normalize_action(str(data.get("last_action", "")))
                if saved in ALL_SUPPORTED_ACTIONS:
                    return saved
    except Exception:
        pass
    return DEFAULT_ACTION


def save_last_action(action: str, prefs_path: Path = PREFS_PATH) -> bool:
    """Atomically persist last confirmed action to ~/.config/aero7-shutdown/prefs.json."""
    norm = normalize_action(action)
    if norm not in ALL_SUPPORTED_ACTIONS:
        return False
    tmp_path: str | None = None
    try:
        prefs_path.parent.mkdir(parents=True, exist_ok=True)
        payload = json.dumps({"last_action": norm}, ensure_ascii=False, indent=2) + "\n"
        fd, tmp_path = tempfile.mkstemp(
            dir=str(prefs_path.parent),
            prefix=".aero7-shutdown-prefs-",
            suffix=".tmp",
        )
        with os.fdopen(fd, "w", encoding="utf-8", newline="\n") as fh:
            fh.write(payload)
            fh.flush()
        os.replace(tmp_path, prefs_path)
        tmp_path = None
        return True
    except Exception:
        if tmp_path:
            try:
                os.unlink(tmp_path)
            except OSError:
                pass
        return False


def resolve_initial_action(cli_action: str | None, prefs_path: Path = PREFS_PATH) -> str:
    """Use explicit CLI --action if valid, otherwise restore saved preference."""
    norm = normalize_action(cli_action)
    if norm in ALL_SUPPORTED_ACTIONS:
        return norm
    return load_last_action(prefs_path)


# ---------------------------------------------------------------------------
# Real Linux / GNOME 49 Power & Session Action Executor (DBus + Safe Fallbacks)
# ---------------------------------------------------------------------------

@dataclass(frozen=True)
class ActionResult:
    ok: bool
    action: str
    method: str
    detail: str
    dry_run: bool = False


def describe_action_plan(action: str) -> list[str]:
    """Return ordered human-readable DBus / CLI dispatch steps for an action."""
    norm = normalize_action(action) or DEFAULT_ACTION
    plans: dict[str, list[str]] = {
        "logout": [
            "DBus(session) org.gnome.SessionManager.Logout(1)",
            "CLI gnome-session-quit --logout --no-prompt",
            "CLI loginctl terminate-session $XDG_SESSION_ID",
        ],
        "shutdown": [
            "DBus(system) org.freedesktop.login1.Manager.PowerOff(true)",
            "DBus(session) org.gnome.SessionManager.Shutdown()",
            "CLI systemctl poweroff",
        ],
        "restart": [
            "DBus(system) org.freedesktop.login1.Manager.Reboot(true)",
            "DBus(session) org.gnome.SessionManager.Reboot()",
            "CLI systemctl reboot",
        ],
        "sleep": [
            "DBus(system) org.freedesktop.login1.Manager.Suspend(true)",
            "CLI systemctl suspend",
        ],
        "hibernate": [
            "DBus(system) org.freedesktop.login1.Manager.Hibernate(true)",
            "CLI systemctl hibernate",
        ],
        "switch-user": [
            "DBus(session) org.gnome.ScreenSaver.Lock() + DBus(system) org.gnome.DisplayManager.LocalDisplayFactory.CreateTransientDisplay()",
            "CLI gdmflexiserver",
            "CLI loginctl lock-session",
        ],
    }
    return list(plans[norm])


def _dbus_call_sync(
    bus_kind: str,
    bus_name: str,
    object_path: str,
    interface_name: str,
    method_name: str,
    variant_sig: str | None = None,
    variant_args: tuple[Any, ...] = (),
    timeout_ms: int = 15000,
) -> tuple[bool, str]:
    """Invoke a GNOME/systemd DBus method safely via Gio.DBusConnection."""
    if not _HAS_GTK or Gio is None or GLib is None:
        return False, "PyGObject Gio DBus unavailable"
    try:
        bus_type = Gio.BusType.SYSTEM if bus_kind == "system" else Gio.BusType.SESSION
        conn = Gio.bus_get_sync(bus_type, None)
        params = GLib.Variant(variant_sig, variant_args) if variant_sig else None
        conn.call_sync(
            bus_name,
            object_path,
            interface_name,
            method_name,
            params,
            None,
            Gio.DBusCallFlags.NONE,
            timeout_ms,
            None,
        )
        return True, f"DBus({bus_kind}) {interface_name}.{method_name}"
    except Exception as exc:
        return False, f"DBus({bus_kind}) {interface_name}.{method_name}: {exc}"


def _run_cli_command(cmd: list[str], *, detached: bool = False) -> tuple[bool, str]:
    """Execute a system command safely without shell=True."""
    exe = shutil.which(cmd[0]) if not os.path.isabs(cmd[0]) else (cmd[0] if os.access(cmd[0], os.X_OK) else None)
    if not exe:
        return False, f"Command not found: {cmd[0]}"
    full_cmd = [exe, *cmd[1:]]
    try:
        if detached:
            proc = subprocess.Popen(
                full_cmd,
                stdin=subprocess.DEVNULL,
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
                start_new_session=True,
            )
            try:
                rc = proc.wait(timeout=0.35)
            except subprocess.TimeoutExpired:
                return True, " ".join(cmd)
            if rc == 0:
                return True, " ".join(cmd)
            return False, f"{' '.join(cmd)}: exit {rc}"
        proc = subprocess.run(
            full_cmd,
            stdin=subprocess.DEVNULL,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
            timeout=10,
            check=False,
        )
        if proc.returncode == 0:
            return True, " ".join(cmd)
        err_msg = (proc.stderr or proc.stdout or f"exit {proc.returncode}").strip()
        return False, f"{' '.join(cmd)}: {err_msg}"
    except Exception as exc:
        return False, f"{' '.join(cmd)}: {exc}"


def _find_gdmflexiserver() -> str | None:
    """Locate gdmflexiserver across EL10 / Fedora / standard Linux paths."""
    found = shutil.which("gdmflexiserver")
    if found:
        return found
    for candidate in ("/usr/libexec/gdmflexiserver", "/usr/lib/gdm/gdmflexiserver"):
        if os.path.isfile(candidate) and os.access(candidate, os.X_OK):
            return candidate
    return None


def execute_power_action(action: str, *, dry_run: bool = False) -> ActionResult:
    """Execute one of the Win7 power/session actions via GNOME 49 DBus or safe fallbacks."""
    norm = normalize_action(action)
    if norm not in ALL_SUPPORTED_ACTIONS:
        return ActionResult(False, str(action), "none", f"Unsupported action: {action!r}", dry_run=dry_run)

    if dry_run:
        plan = describe_action_plan(norm)
        summary = " -> ".join(plan)
        print(f"[aero7-shutdown][dry-run] action={norm} plan={summary}", flush=True)
        return ActionResult(True, norm, "dry-run", summary, dry_run=True)

    errors: list[str] = []

    if norm == "logout":
        ok, info = _dbus_call_sync(
            "session",
            "org.gnome.SessionManager",
            "/org/gnome/SessionManager",
            "org.gnome.SessionManager",
            "Logout",
            "(u)",
            (1,),
        )
        if ok:
            return ActionResult(True, norm, info, info)
        errors.append(info)

        ok, info = _run_cli_command(["gnome-session-quit", "--logout", "--no-prompt"], detached=True)
        if ok:
            return ActionResult(True, norm, info, info)
        errors.append(info)

        sid = os.environ.get("XDG_SESSION_ID", "").strip()
        if sid:
            ok, info = _run_cli_command(["loginctl", "terminate-session", sid])
            if ok:
                return ActionResult(True, norm, info, info)
            errors.append(info)

    elif norm == "shutdown":
        # Prefer login1 PowerOff(true) first so GNOME Shell does not spawn a duplicate
        # native 60s confirmation dialog after the user already confirmed here.
        ok, info = _dbus_call_sync(
            "system",
            "org.freedesktop.login1",
            "/org/freedesktop/login1",
            "org.freedesktop.login1.Manager",
            "PowerOff",
            "(b)",
            (True,),
        )
        if ok:
            return ActionResult(True, norm, info, info)
        errors.append(info)

        ok, info = _dbus_call_sync(
            "session",
            "org.gnome.SessionManager",
            "/org/gnome/SessionManager",
            "org.gnome.SessionManager",
            "Shutdown",
        )
        if ok:
            return ActionResult(True, norm, info, info)
        errors.append(info)

        ok, info = _run_cli_command(["systemctl", "poweroff"])
        if ok:
            return ActionResult(True, norm, info, info)
        errors.append(info)

    elif norm == "restart":
        ok, info = _dbus_call_sync(
            "system",
            "org.freedesktop.login1",
            "/org/freedesktop/login1",
            "org.freedesktop.login1.Manager",
            "Reboot",
            "(b)",
            (True,),
        )
        if ok:
            return ActionResult(True, norm, info, info)
        errors.append(info)

        ok, info = _dbus_call_sync(
            "session",
            "org.gnome.SessionManager",
            "/org/gnome/SessionManager",
            "org.gnome.SessionManager",
            "Reboot",
        )
        if ok:
            return ActionResult(True, norm, info, info)
        errors.append(info)

        ok, info = _run_cli_command(["systemctl", "reboot"])
        if ok:
            return ActionResult(True, norm, info, info)
        errors.append(info)

    elif norm == "sleep":
        ok, info = _dbus_call_sync(
            "system",
            "org.freedesktop.login1",
            "/org/freedesktop/login1",
            "org.freedesktop.login1.Manager",
            "Suspend",
            "(b)",
            (True,),
        )
        if ok:
            return ActionResult(True, norm, info, info)
        errors.append(info)

        ok, info = _run_cli_command(["systemctl", "suspend"])
        if ok:
            return ActionResult(True, norm, info, info)
        errors.append(info)

    elif norm == "hibernate":
        ok, info = _dbus_call_sync(
            "system",
            "org.freedesktop.login1",
            "/org/freedesktop/login1",
            "org.freedesktop.login1.Manager",
            "Hibernate",
            "(b)",
            (True,),
        )
        if ok:
            return ActionResult(True, norm, info, info)
        errors.append(info)

        ok, info = _run_cli_command(["systemctl", "hibernate"])
        if ok:
            return ActionResult(True, norm, info, info)
        errors.append(info)

    elif norm == "switch-user":
        # Prefer D-Bus first so a failing/unsupported detached CLI never dead-ends fallback.
        lock_ok, lock_info = _dbus_call_sync(
            "session",
            "org.gnome.ScreenSaver",
            "/org/gnome/ScreenSaver",
            "org.gnome.ScreenSaver",
            "Lock",
        )
        if not lock_ok:
            errors.append(lock_info)

        seat_path = os.environ.get("XDG_SEAT_PATH", "").strip()
        if seat_path:
            ok, info = _dbus_call_sync(
                "system",
                "org.freedesktop.DisplayManager",
                seat_path,
                "org.freedesktop.DisplayManager.Seat",
                "SwitchToGreeter",
            )
            if ok:
                return ActionResult(True, norm, info, info)
            errors.append(info)

        ok, info = _dbus_call_sync(
            "system",
            "org.gnome.DisplayManager",
            "/org/gnome/DisplayManager/LocalDisplayFactory",
            "org.gnome.DisplayManager.LocalDisplayFactory",
            "CreateTransientDisplay",
        )
        if ok:
            return ActionResult(True, norm, info, info)
        errors.append(info)

        gdm_flex = _find_gdmflexiserver()
        if gdm_flex:
            ok, info = _run_cli_command([gdm_flex], detached=True)
            if ok:
                return ActionResult(True, norm, info, info)
            errors.append(info)

        if lock_ok:
            return ActionResult(True, norm, lock_info, lock_info)

        ok, info = _run_cli_command(["loginctl", "lock-session"])
        if ok:
            return ActionResult(True, norm, info, info)
        errors.append(info)

    return ActionResult(False, norm, "failed", "\n".join(errors) or "Unknown error")


# ---------------------------------------------------------------------------
# Brand Banner Loader & 100% Clean-Room Cairo Artwork
# ---------------------------------------------------------------------------

def _load_png_surface(path: Path) -> Any:
    """Load an optional local BYOA PNG banner into a Cairo ImageSurface."""
    if not _HAS_GTK or cairo is None or not path.is_file():
        return None
    try:
        return cairo.ImageSurface.create_from_png(str(path))
    except Exception:
        pass
    if GdkPixbuf is None:
        return None
    try:
        pb = GdkPixbuf.Pixbuf.new_from_file(str(path))
        ok, data = pb.save_to_bufferv("png", [], [])
        if ok and data:
            return cairo.ImageSurface.create_from_png(io.BytesIO(data))
    except Exception:
        return None
    return None


def _measure_surface_content_bbox(surface: Any) -> tuple[int, int, int, int]:
    """Return tight non-transparent pixel bbox (x, y, w, h) for ARGB32 banners."""
    sw = int(surface.get_width())
    sh = int(surface.get_height())
    if sw <= 0 or sh <= 0:
        return (0, 0, max(1, sw), max(1, sh))
    try:
        if cairo is None or surface.get_format() != cairo.FORMAT_ARGB32:
            return (0, 0, sw, sh)
        surface.flush()
        stride = int(surface.get_stride())
        raw = bytes(surface.get_data())
        alpha_off = 3 if sys.byteorder == "little" else 0
        min_x, max_x = sw, -1
        min_y, max_y = sh, -1
        for y in range(sh):
            row_start = y * stride
            alphas = raw[row_start + alpha_off : row_start + sw * 4 : 4]
            if not any(a > 10 for a in alphas):
                continue
            if y < min_y:
                min_y = y
            if y > max_y:
                max_y = y
            for x, a in enumerate(alphas):
                if a > 10:
                    if x < min_x:
                        min_x = x
                    break
            for x in range(sw - 1, -1, -1):
                if alphas[x] > 10:
                    if x > max_x:
                        max_x = x
                    break
        if max_x >= min_x and max_y >= min_y:
            return (min_x, min_y, max_x - min_x + 1, max_y - min_y + 1)
    except Exception:
        pass
    return (0, 0, sw, sh)


def _draw_wave_pane(
    cr: Any,
    x0: float,
    y0: float,
    w: float,
    h: float,
    wave: float,
    tilt: float,
    colors: tuple[tuple[float, float, float], tuple[float, float, float], tuple[float, float, float]],
) -> None:
    """Draw one glowing curved crystal glass pane of the 4-pane Aero7 emblem."""
    c_hi, c_mid, c_deep = colors
    cr.save()
    cr.new_path()
    # Top edge curves smoothly like a gently fluttering translucent glass flag
    cr.move_to(x0, y0)
    cr.curve_to(
        x0 + w * 0.34,
        y0 - wave,
        x0 + w * 0.68,
        y0 + wave * 0.85,
        x0 + w,
        y0 + tilt,
    )
    # Right edge leans slightly in perspective
    cr.line_to(x0 + w - 2.1, y0 + h + tilt)
    # Bottom edge mirrors the top wave
    cr.curve_to(
        x0 + w * 0.68 - 2.1,
        y0 + h + wave * 0.85,
        x0 + w * 0.34 - 2.1,
        y0 + h - wave,
        x0 - 2.1,
        y0 + h,
    )
    cr.close_path()

    # Volumetric radial + diagonal crystal fill
    grad = cairo.RadialGradient(
        x0 + w * 0.30,
        y0 + h * 0.25,
        1.0,
        x0 + w * 0.50,
        y0 + h * 0.55,
        max(w, h) * 1.05,
    )
    grad.add_color_stop_rgba(0.0, c_hi[0], c_hi[1], c_hi[2], 0.98)
    grad.add_color_stop_rgba(0.55, c_mid[0], c_mid[1], c_mid[2], 0.97)
    grad.add_color_stop_rgba(1.0, c_deep[0], c_deep[1], c_deep[2], 0.98)
    cr.set_source(grad)
    cr.fill_preserve()

    # Clip specular glass highlight inside the pane
    cr.save()
    cr.clip_preserve()
    gloss = cairo.LinearGradient(x0, y0 - 2.0, x0, y0 + h * 0.68)
    gloss.add_color_stop_rgba(0.0, 1.0, 1.0, 1.0, 0.58)
    gloss.add_color_stop_rgba(0.55, 1.0, 1.0, 1.0, 0.16)
    gloss.add_color_stop_rgba(1.0, 1.0, 1.0, 1.0, 0.0)
    cr.set_source(gloss)
    cr.rectangle(x0 - 4.0, y0 - 4.0, w + 8.0, h * 0.62)
    cr.fill()
    cr.restore()

    # Crisp glass bevel rim
    cr.set_source_rgba(1.0, 1.0, 1.0, 0.42)
    cr.set_line_width(0.75)
    cr.stroke_preserve()
    cr.set_source_rgba(c_deep[0] * 0.62, c_deep[1] * 0.62, c_deep[2] * 0.62, 0.48)
    cr.set_line_width(0.55)
    cr.stroke()
    cr.restore()


def _draw_aero7_crystal_emblem(cr: Any, ox: float, oy: float) -> None:
    """Draw a 100% original 42x36 glowing 4-pane crystal glass window emblem."""
    cr.save()
    cr.translate(ox, oy)

    # Subtle ambient glow behind emblem blended cleanly into #f0f0f0
    halo = cairo.RadialGradient(21.0, 18.0, 3.0, 21.0, 18.0, 24.0)
    halo.add_color_stop_rgba(0.0, 0.72, 0.87, 0.98, 0.16)
    halo.add_color_stop_rgba(1.0, 0.72, 0.87, 0.98, 0.0)
    cr.set_source(halo)
    cr.arc(21.0, 18.0, 24.0, 0.0, math.tau)
    cr.fill()

    # Ground contact shadow
    shadow = cairo.RadialGradient(20.0, 35.5, 1.0, 20.0, 35.5, 18.0)
    shadow.add_color_stop_rgba(0.0, 0.08, 0.16, 0.28, 0.16)
    shadow.add_color_stop_rgba(1.0, 0.08, 0.16, 0.28, 0.0)
    cr.save()
    cr.translate(20.0, 35.5)
    cr.scale(1.0, 0.22)
    cr.set_source(shadow)
    cr.arc(0.0, 0.0, 18.0, 0.0, math.tau)
    cr.fill()
    cr.restore()

    pw = 16.4
    ph = 14.0
    gx = 2.6
    gy = 2.5

    # Top-left: luminous coral-ruby glass
    _draw_wave_pane(
        cr,
        4.2,
        2.6,
        pw,
        ph,
        wave=2.5,
        tilt=1.2,
        colors=((1.00, 0.60, 0.36), (0.94, 0.30, 0.13), (0.76, 0.15, 0.06)),
    )
    # Top-right: vibrant emerald-lime glass
    _draw_wave_pane(
        cr,
        4.2 + pw + gx,
        4.0,
        pw,
        ph,
        wave=-2.3,
        tilt=-1.2,
        colors=((0.74, 0.94, 0.28), (0.46, 0.74, 0.07), (0.28, 0.54, 0.04)),
    )
    # Bottom-left: bright sapphire-aqua glass
    _draw_wave_pane(
        cr,
        2.1,
        2.6 + ph + gy,
        pw,
        ph,
        wave=2.5,
        tilt=1.2,
        colors=((0.42, 0.87, 1.00), (0.04, 0.62, 0.92), (0.02, 0.40, 0.72)),
    )
    # Bottom-right: glowing solar-amber glass
    _draw_wave_pane(
        cr,
        2.1 + pw + gx,
        4.0 + ph + gy,
        pw,
        ph,
        wave=-2.3,
        tilt=-1.2,
        colors=((1.00, 0.92, 0.40), (0.99, 0.73, 0.04), (0.85, 0.52, 0.00)),
    )
    cr.restore()


def _resolve_byoa_banner_path(lang: str) -> tuple[Path | None, bool]:
    """Resolve locale-specific BYOA shutdown banner first, falling back to generic BYOA banner."""
    assets_dir = BYOA_BANNER_PATH.parent
    norm = (lang or "en").strip()
    candidates: list[Path] = []
    if norm:
        candidates.append(assets_dir / f"shutdown-banner-{norm}.png")
        candidates.append(assets_dir / f"shutdown-banner-{norm.lower()}.png")
    if norm == "zh-CN":
        candidates.append(assets_dir / "shutdown-banner-zh.png")
    elif norm == "zh-TW":
        candidates.append(assets_dir / "shutdown-banner-zh-hant.png")

    for cand in candidates:
        if cand.is_file():
            return (cand, True)
    if BYOA_BANNER_PATH.is_file():
        return (BYOA_BANNER_PATH, False)
    return (None, False)


def _detect_byoa_edition_split(
    surface: Any,
    bbox: tuple[int, int, int, int],
) -> tuple[int, int, int, int, int] | None:
    """
    Detect the rightmost >=8px vertical blank gap separating '[flag] Windows 7'
    from the trailing English edition word ('Ultimate') in an unlocalized BYOA
    basebrd banner so zh-CN/zh-TW can localize the edition seamlessly.

    Returns `(prefix_end_x, gap_width, ed_top_y, ed_bot_y, ed_height)` or None.
    """
    if not _HAS_GTK or cairo is None or surface is None:
        return None
    bx0, by0, bw, bh = bbox
    if bw < 120 or bh < 20:
        return None
    try:
        if surface.get_format() != cairo.FORMAT_ARGB32:
            return None
        surface.flush()
        sw = int(surface.get_width())
        sh = int(surface.get_height())
        stride = int(surface.get_stride())
        raw = bytes(surface.get_data())
        alpha_off = 3 if sys.byteorder == "little" else 0
        x_end = min(sw - 1, bx0 + bw - 1)
        y_end = min(sh - 1, by0 + bh - 1)

        col_has = [False] * bw
        col_miny = [sh] * bw
        col_maxy = [-1] * bw
        for y in range(by0, y_end + 1):
            row_start = y * stride
            for dx in range(bw):
                x = bx0 + dx
                if x > x_end:
                    break
                if raw[row_start + x * 4 + alpha_off] > 12:
                    col_has[dx] = True
                    if y < col_miny[dx]:
                        col_miny[dx] = y
                    if y > col_maxy[dx]:
                        col_maxy[dx] = y

        gaps: list[tuple[int, int, int]] = []
        in_gap = False
        g_start = 0
        for dx in range(bw):
            if not col_has[dx] and not in_gap:
                in_gap = True
                g_start = dx
            elif col_has[dx] and in_gap:
                in_gap = False
                g_len = dx - g_start
                if g_len >= 8:
                    gaps.append((g_start, dx - 1, g_len))

        if not gaps:
            return None
        # Pick the rightmost wide gap (between '7' and 'Ultimate')
        g_start, g_end, g_len = gaps[-1]
        prefix_w = g_start
        suffix_w = bw - (g_end + 1)
        if not (0.50 * bw <= prefix_w <= 0.84 * bw):
            return None
        if not (0.14 * bw <= suffix_w <= 0.44 * bw):
            return None

        ed_top = min((col_miny[dx] for dx in range(g_end + 1, bw) if col_has[dx]), default=by0)
        ed_bot = max((col_maxy[dx] for dx in range(g_end + 1, bw) if col_has[dx]), default=y_end)
        ed_h = max(12, ed_bot - ed_top + 1)
        return (bx0 + g_start - 1, g_len, ed_top, ed_bot, ed_h)
    except Exception:
        return None


def _draw_brand_banner(
    cr: Any,
    width: int,
    height: int,
    byoa_surface: Any,
    byoa_bbox: tuple[int, int, int, int] | None = None,
    *,
    lang: str = "en",
    edition_text: str = "Ultimate",
    byoa_is_localized: bool = False,
    byoa_edition_split: tuple[int, int, int, int, int] | None = None,
) -> None:
    """Paint the 90px seamless #f0f0f0 brand banner (locale-aware BYOA PNG or clean-room Cairo)."""
    w = float(width)
    h = float(height)

    # Seamless classic Windows 7 #f0f0f0 dialog surface (no white block, no bottom divider)
    cr.set_source_rgb(*DIALOG_BG_RGB)
    cr.rectangle(0.0, 0.0, w, h)
    cr.fill()

    if byoa_surface is not None:
        sw = int(byoa_surface.get_width())
        sh = int(byoa_surface.get_height())
        if sw > 0 and sh > 0:
            bx0, by0, bw, bh = byoa_bbox if byoa_bbox is not None else (0, 0, sw, sh)
            bw_f = float(max(1, bw))
            bh_f = float(max(1, bh))
            max_w = max(16.0, w - 38.0)
            max_h = max(16.0, h - 16.0)

            # Locale-aware CJK edition overlay when only unlocalized English BYOA banner is present
            if (
                not byoa_is_localized
                and lang in ("zh-CN", "zh-TW")
                and byoa_edition_split is not None
                and PangoCairo is not None
                and edition_text
            ):
                prefix_end_x, gap_px, ed_top_y, ed_bot_y, ed_h = byoa_edition_split
                prefix_w = float(max(1, prefix_end_x - bx0 + 1))
                gap_f = float(max(10, gap_px))

                # Size CJK edition text in source-banner coordinate space to match 'Ultimate' ink height
                layout = PangoCairo.create_layout(cr)
                safe_ed = GLib.markup_escape_text(edition_text) if GLib is not None else edition_text
                pango_size = int(round(max(18000.0, min(34000.0, ed_h * 740.0))))
                font_fam = (
                    "Microsoft YaHei, Noto Sans CJK SC, Source Han Sans SC, WenQuanYi Micro Hei, Sans"
                    if lang == "zh-CN"
                    else "Microsoft JhengHei, Noto Sans CJK TC, Source Han Sans TC, Noto Sans CJK SC, Sans"
                )
                layout.set_markup(
                    f'<span font_family="{font_fam}" size="{pango_size}" '
                    f'weight="light" foreground="#12161c">{safe_ed}</span>',
                    -1,
                )
                ink, logical = layout.get_pixel_extents()
                ed_w = float(max(logical.width, ink.x + ink.width))
                total_src_w = prefix_w + gap_f + ed_w
                scale = min(max_w / max(1.0, total_src_w), max_h / bh_f, 1.0)
                draw_w = total_src_w * scale
                draw_h = bh_f * scale
                dx = (w - draw_w) * 0.5
                dy = (h - draw_h) * 0.5 + 2.0

                cr.save()
                cr.translate(dx, dy)
                cr.scale(scale, scale)

                # 1. Draw crisp BYOA '[4-pane flag] Windows® 7' prefix
                cr.save()
                cr.rectangle(0.0, 0.0, prefix_w, bh_f)
                cr.clip()
                cr.set_source_surface(byoa_surface, -float(bx0), -float(by0))
                cr.get_source().set_filter(cairo.FILTER_BEST)
                cr.paint()
                cr.restore()

                # 2. Align localized '旗舰版' / '旗艦版' optically to the 'Windows 7' baseline
                target_mid_y = float(ed_top_y - by0) + float(ed_h) * 0.50
                ink_mid_y = float(ink.y) + float(ink.height) * 0.50
                cr.move_to(prefix_w + gap_f - float(ink.x), target_mid_y - ink_mid_y)
                PangoCairo.show_layout(cr, layout)
                cr.restore()
                return

            scale = min(max_w / bw_f, max_h / bh_f, 1.0)
            draw_w = bw_f * scale
            draw_h = bh_f * scale
            dx = (w - draw_w) * 0.5
            dy = (h - draw_h) * 0.5 + 2.0
            cr.save()
            cr.translate(dx, dy)
            cr.scale(scale, scale)
            cr.rectangle(0.0, 0.0, bw_f, bh_f)
            cr.clip()
            cr.set_source_surface(byoa_surface, -float(bx0), -float(by0))
            cr.get_source().set_filter(cairo.FILTER_BEST)
            cr.paint()
            cr.restore()
            return

    # 100% clean-room Aero7 Glass brand banner drawn directly on #f0f0f0 with localized edition
    emblem_scale = 1.0
    emblem_w = 43.0 * emblem_scale
    emblem_h = 37.0 * emblem_scale
    gap = 10.0

    layout = PangoCairo.create_layout(cr)
    safe_edition = GLib.markup_escape_text(edition_text or "Ultimate") if GLib is not None else (edition_text or "Ultimate")
    edition_font = (
        "Microsoft YaHei, Noto Sans CJK SC, Noto Sans, Sans"
        if lang == "zh-CN"
        else (
            "Microsoft JhengHei, Noto Sans CJK TC, Noto Sans, Sans"
            if lang == "zh-TW"
            else "Segoe UI, Selawik, Cantarell, Noto Sans, Sans"
        )
    )
    edition_size = "14800" if lang in ("zh-CN", "zh-TW") else "14000"
    markup = (
        '<span font_family="Segoe UI, Selawik, Cantarell, Noto Sans, Sans" '
        'size="22400" weight="semibold" foreground="#101419">Aero</span>'
        '<span font_family="Segoe UI, Selawik, Cantarell, Noto Sans, Sans" '
        'size="23600" weight="light" foreground="#1a222b">7</span>'
        '<span font_family="Segoe UI, Selawik, Cantarell, Noto Sans, Sans" '
        'size="19600" weight="light" foreground="#25303d"> Glass</span>'
        f'<span font_family="{edition_font}" '
        f'size="{edition_size}" weight="light" foreground="#4b5a6b">  {safe_edition}</span>'
    )
    layout.set_markup(markup, -1)
    ink, logical = layout.get_pixel_extents()
    text_w = float(logical.width)
    total_w = emblem_w + gap + text_w

    max_content_w = max(80.0, w - 44.0)
    fit_scale = min(1.0, max_content_w / max(1.0, total_w))

    cr.save()
    scaled_w = total_w * fit_scale
    start_x = (w - scaled_w) * 0.5
    center_y = h * 0.5 + 2.0
    cr.translate(start_x, center_y)
    cr.scale(fit_scale, fit_scale)

    cr.save()
    cr.translate(0.0, -emblem_h * 0.5 + 0.5)
    cr.scale(emblem_scale, emblem_scale)
    _draw_aero7_crystal_emblem(cr, 0.0, 0.0)
    cr.restore()

    # Align text visual ink center smoothly to banner vertical center
    ink_mid_y = float(ink.y) + float(ink.height) * 0.5
    cr.move_to(emblem_w + gap, -ink_mid_y)
    PangoCairo.show_layout(cr, layout)
    cr.restore()


def _rounded_rect(cr: Any, x: float, y: float, w: float, h: float, r: float) -> None:
    r = min(r, w * 0.5, h * 0.5)
    cr.new_sub_path()
    cr.arc(x + w - r, y + r, r, -math.pi * 0.5, 0.0)
    cr.arc(x + w - r, y + h - r, r, 0.0, math.pi * 0.5)
    cr.arc(x + r, y + h - r, r, math.pi * 0.5, math.pi)
    cr.arc(x + r, y + r, r, math.pi, math.pi * 1.5)
    cr.close_path()


def _draw_computer_icon(cr: Any, width: int, height: int) -> None:
    """Draw a razor-sharp 32x32 Win7-style colorful glossy LCD monitor + silver PC tower icon."""
    cr.save()
    scale = min(float(width), float(height)) / 32.0
    ox = (float(width) - 32.0 * scale) * 0.5
    oy = (float(height) - 32.0 * scale) * 0.5
    cr.translate(ox, oy)
    cr.scale(scale, scale)

    # Soft grounded shadow
    sh = cairo.RadialGradient(16.0, 29.2, 1.0, 16.0, 29.2, 13.5)
    sh.add_color_stop_rgba(0.0, 0.06, 0.12, 0.22, 0.30)
    sh.add_color_stop_rgba(1.0, 0.06, 0.12, 0.22, 0.0)
    cr.save()
    cr.translate(16.0, 29.2)
    cr.scale(1.0, 0.24)
    cr.set_source(sh)
    cr.arc(0.0, 0.0, 13.5, 0.0, math.tau)
    cr.fill()
    cr.restore()

    # 1. Right-rear brushed silver PC mini-tower
    _rounded_rect(cr, 18.2, 3.5, 10.6, 23.2, 1.4)
    tower_grad = cairo.LinearGradient(18.2, 3.5, 28.8, 26.7)
    tower_grad.add_color_stop_rgb(0.0, 0.90, 0.93, 0.96)
    tower_grad.add_color_stop_rgb(0.45, 0.74, 0.79, 0.85)
    tower_grad.add_color_stop_rgb(1.0, 0.54, 0.60, 0.68)
    cr.set_source(tower_grad)
    cr.fill_preserve()
    cr.set_source_rgba(0.30, 0.36, 0.44, 0.90)
    cr.set_line_width(0.85)
    cr.stroke()

    # Right bevel face shading & drive slots
    cr.set_source_rgba(0.24, 0.30, 0.38, 0.26)
    cr.rectangle(25.8, 4.2, 2.4, 21.8)
    cr.fill()
    cr.set_source_rgba(0.32, 0.38, 0.46, 0.65)
    cr.set_line_width(0.8)
    for slot_y in (8.2, 11.4):
        cr.move_to(20.0, slot_y)
        cr.line_to(25.2, slot_y)
        cr.stroke()

    # Glowing emerald-cyan power button LED on tower front
    led_glow = cairo.RadialGradient(23.2, 16.5, 0.4, 23.2, 16.5, 3.4)
    led_glow.add_color_stop_rgba(0.0, 0.28, 0.88, 1.0, 0.85)
    led_glow.add_color_stop_rgba(1.0, 0.14, 0.64, 0.96, 0.0)
    cr.set_source(led_glow)
    cr.arc(23.2, 16.5, 3.4, 0.0, math.tau)
    cr.fill()
    cr.set_source_rgb(0.20, 0.76, 0.96)
    cr.arc(23.2, 16.5, 1.35, 0.0, math.tau)
    cr.fill()
    cr.set_source_rgba(1.0, 1.0, 1.0, 0.82)
    cr.arc(22.9, 16.1, 0.45, 0.0, math.tau)
    cr.fill()

    # 2. Monitor stand (chrome neck + curved foot)
    cr.set_source_rgb(0.56, 0.62, 0.70)
    cr.rectangle(10.8, 22.8, 3.4, 3.4)
    cr.fill()
    cr.new_path()
    cr.move_to(6.8, 27.6)
    cr.curve_to(8.0, 25.4, 17.0, 25.4, 18.2, 27.6)
    cr.close_path()
    foot_grad = cairo.LinearGradient(6.8, 25.5, 18.2, 27.6)
    foot_grad.add_color_stop_rgb(0.0, 0.84, 0.88, 0.93)
    foot_grad.add_color_stop_rgb(0.5, 0.96, 0.98, 1.00)
    foot_grad.add_color_stop_rgb(1.0, 0.58, 0.64, 0.72)
    cr.set_source(foot_grad)
    cr.fill_preserve()
    cr.set_source_rgba(0.32, 0.38, 0.46, 0.85)
    cr.set_line_width(0.75)
    cr.stroke()

    # 3. Front-left glossy widescreen LCD monitor bezel
    _rounded_rect(cr, 1.8, 7.2, 21.4, 16.2, 1.8)
    bezel_grad = cairo.LinearGradient(1.8, 7.2, 1.8, 23.4)
    bezel_grad.add_color_stop_rgb(0.0, 0.36, 0.42, 0.50)
    bezel_grad.add_color_stop_rgb(0.45, 0.21, 0.26, 0.33)
    bezel_grad.add_color_stop_rgb(1.0, 0.13, 0.17, 0.23)
    cr.set_source(bezel_grad)
    cr.fill_preserve()
    cr.set_source_rgba(0.08, 0.12, 0.18, 0.92)
    cr.set_line_width(0.85)
    cr.stroke()

    # Vibrant Aero7 aurora desktop inside monitor
    sx, sy, sw, sh_h = 3.3, 8.7, 18.4, 12.2
    screen_grad = cairo.LinearGradient(sx, sy, sx + sw, sy + sh_h)
    screen_grad.add_color_stop_rgb(0.00, 0.04, 0.32, 0.68)
    screen_grad.add_color_stop_rgb(0.48, 0.12, 0.58, 0.92)
    screen_grad.add_color_stop_rgb(1.00, 0.36, 0.84, 0.98)
    cr.set_source(screen_grad)
    cr.rectangle(sx, sy, sw, sh_h)
    cr.fill()

    # Subtle glowing aurora highlight & diagonal glass reflection
    cr.save()
    cr.rectangle(sx, sy, sw, sh_h)
    cr.clip()
    aurora = cairo.RadialGradient(sx + sw * 0.55, sy + sh_h * 0.62, 0.8, sx + sw * 0.55, sy + sh_h * 0.62, 10.5)
    aurora.add_color_stop_rgba(0.0, 0.64, 0.96, 1.0, 0.68)
    aurora.add_color_stop_rgba(1.0, 0.12, 0.56, 0.92, 0.0)
    cr.set_source(aurora)
    cr.rectangle(sx, sy, sw, sh_h)
    cr.fill()

    cr.new_path()
    cr.move_to(sx, sy)
    cr.line_to(sx + sw * 0.68, sy)
    cr.line_to(sx + sw * 0.32, sy + sh_h)
    cr.line_to(sx, sy + sh_h)
    cr.close_path()
    sheen = cairo.LinearGradient(sx, sy, sx + sw * 0.5, sy + sh_h * 0.7)
    sheen.add_color_stop_rgba(0.0, 1.0, 1.0, 1.0, 0.42)
    sheen.add_color_stop_rgba(1.0, 1.0, 1.0, 1.0, 0.02)
    cr.set_source(sheen)
    cr.fill()

    # Mini translucent taskbar & Start orb dot at bottom of screen
    cr.set_source_rgba(0.05, 0.16, 0.32, 0.62)
    cr.rectangle(sx, sy + sh_h - 2.1, sw, 2.1)
    cr.fill()
    cr.set_source_rgb(0.32, 0.84, 1.0)
    cr.arc(sx + 1.4, sy + sh_h - 1.05, 0.75, 0.0, math.tau)
    cr.fill()
    cr.restore()

    # Crisp inner screen frame & bottom monitor LED
    cr.set_source_rgba(0.75, 0.88, 1.0, 0.45)
    cr.set_line_width(0.6)
    cr.rectangle(sx, sy, sw, sh_h)
    cr.stroke()
    cr.set_source_rgb(0.38, 0.86, 1.0)
    cr.arc(12.5, 22.1, 0.65, 0.0, math.tau)
    cr.fill()

    cr.restore()


# ---------------------------------------------------------------------------
# Power Options Help Modal (Aero7DialogWindow)
# ---------------------------------------------------------------------------

class Aero7ShutdownHelpDialog(Aero7DialogWindow):
    """Concise Windows 7 Aero Glass help popup describing all 5 power options."""

    def __init__(self, parent: Gtk.Window, i18n: BaseI18n) -> None:
        self.i18n = i18n
        super().__init__(
            parent=parent,
            title=i18n.t("help.title"),
            icon_name="dialog-information",
            width=352,
            height=-1,
            modal=True,
            resizable=False,
            white_client=True,
            extra_css=APP_CSS_PATH,
            close_on_escape=True,
        )
        self.add_css_class("aero7-shutdown-help-window")
        self.client_box.set_overflow(Gtk.Overflow.HIDDEN)

        self._heading_lbl: Gtk.Label | None = None
        self._intro_lbl: Gtk.Label | None = None
        self._item_labels: list[tuple[str, Gtk.Label, Gtk.Label]] = []
        self._shortcuts_lbl: Gtk.Label | None = None
        self._close_btn: Gtk.Button | None = None

        self._build_ui()
        self.apply_language()

    def _build_ui(self) -> None:
        body = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8)
        body.add_css_class("aero7-dialog-body")
        body.add_css_class("aero7-shutdown-help-body")
        body.set_hexpand(True)

        self._heading_lbl = Gtk.Label(xalign=0.0)
        self._heading_lbl.add_css_class("aero7-dialog-heading")
        self._heading_lbl.set_wrap(True)
        self._heading_lbl.set_max_width_chars(46)
        body.append(self._heading_lbl)

        self._intro_lbl = Gtk.Label(xalign=0.0)
        self._intro_lbl.add_css_class("aero7-dialog-sub")
        self._intro_lbl.set_wrap(True)
        self._intro_lbl.set_max_width_chars(50)
        body.append(self._intro_lbl)

        list_box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=6)
        list_box.add_css_class("aero7-shutdown-help-list")
        for action_id in ACTIONS:
            row = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=1)
            row.add_css_class("aero7-shutdown-help-row")

            title_lbl = Gtk.Label(xalign=0.0)
            title_lbl.add_css_class("aero7-shutdown-help-item-title")
            row.append(title_lbl)

            desc_lbl = Gtk.Label(xalign=0.0)
            desc_lbl.add_css_class("aero7-shutdown-help-item-desc")
            desc_lbl.set_wrap(True)
            desc_lbl.set_max_width_chars(52)
            row.append(desc_lbl)

            list_box.append(row)
            self._item_labels.append((action_id, title_lbl, desc_lbl))
        body.append(list_box)

        self._shortcuts_lbl = Gtk.Label(xalign=0.0)
        self._shortcuts_lbl.add_css_class("aero7-shutdown-help-tip")
        self._shortcuts_lbl.set_wrap(True)
        self._shortcuts_lbl.set_max_width_chars(52)
        body.append(self._shortcuts_lbl)

        self.client_box.append(body)

        btns = self.add_footer_buttons([(self.i18n.t("btn.close"), self.close, True)])
        self._close_btn = btns[0]

    def apply_language(self) -> None:
        self.set_dialog_title(self.i18n.t("help.title"))
        if self._heading_lbl is not None:
            self._heading_lbl.set_text(self.i18n.t("help.heading"))
        if self._intro_lbl is not None:
            self._intro_lbl.set_text(self.i18n.t("help.intro"))
        for action_id, title_lbl, desc_lbl in self._item_labels:
            title_lbl.set_text(f"• {self.i18n.t(f'action.{action_id}.label')}")
            desc_lbl.set_text(self.i18n.t(f"action.{action_id}.desc"))
        if self._shortcuts_lbl is not None:
            self._shortcuts_lbl.set_text(self.i18n.t("help.shortcuts"))
        if self._close_btn is not None:
            self._close_btn.set_label(self.i18n.t("btn.close"))


def _dialog_supports_kwarg(name: str) -> bool:
    """Return True if Aero7DialogWindow.__init__ accepts keyword `name`."""
    try:
        sig = inspect.signature(Aero7DialogWindow.__init__)
    except (TypeError, ValueError):
        return False
    if name in sig.parameters:
        return True
    return any(p.kind == inspect.Parameter.VAR_KEYWORD for p in sig.parameters.values())


# ---------------------------------------------------------------------------
# Classic Windows 7 "Shut Down Windows" Dialog (Aero7DialogWindow)
# ---------------------------------------------------------------------------

class Aero7ShutdownWindow(Aero7DialogWindow):
    """1:1 Windows 7 Ultimate Shut Down / Log Off confirmation dialog."""

    def __init__(
        self,
        app: Gtk.Application,
        *,
        initial_action: str | None = None,
        dry_run: bool = False,
    ) -> None:
        self._dry_run: bool = dry_run
        self._updating_ui: bool = False
        self._busy: bool = False
        self._destroyed: bool = False
        self._help_dialog: Aero7ShutdownHelpDialog | None = None
        self._dropdown_popover: Any = None
        self._dropdown_scrolled: Any = None
        self._byoa_path: Path | None = None
        self._byoa_surface: Any = None
        self._byoa_bbox: tuple[int, int, int, int] | None = None
        self._byoa_is_localized: bool = False
        self._byoa_edition_split: tuple[int, int, int, int, int] | None = None

        dialog_kwargs: dict[str, Any] = {
            "parent": None,
            "title": "Shut Down Windows",
            "icon_name": "system-shutdown",
            "width": DIALOG_WIDTH,
            "height": DIALOG_HEIGHT,
            "modal": True,
            "resizable": False,
            "white_client": False,
            "extra_css": APP_CSS_PATH,
            "close_on_escape": True,
        }
        if _dialog_supports_kwarg("show_close_button"):
            dialog_kwargs["show_close_button"] = False
        if _dialog_supports_kwarg("dwm_window_flags"):
            dialog_kwargs["dwm_window_flags"] = DWM_FLAG_SKIP_TASKBAR

        super().__init__(**dialog_kwargs)
        self.set_application(app)
        self.add_css_class("aero7-shutdown-window")
        self.set_size_request(DIALOG_WIDTH, DIALOG_HEIGHT)
        self.client_box.set_overflow(Gtk.Overflow.HIDDEN)

        # Match authentic Win7 "Shut Down Windows" titlebar:
        # plain text title at top-left, no left icon, zero right-side control buttons.
        if hasattr(self, "title_icon") and self.title_icon is not None:
            self.title_icon.set_visible(False)
        self._hide_titlebar_caption_controls()

        self.gsettings = self._glass_gsettings
        self.i18n = BaseI18n(SHUTDOWN_STRINGS, self.gsettings)
        self.connect_gsettings_signal("changed::theme-language", self._on_lang_changed)
        self._refresh_banner_surface()

        init_norm = resolve_initial_action(initial_action)
        self._available_actions: tuple[str, ...] = build_available_actions(
            can_hibernate=(init_norm == "hibernate")
        )
        self._selected_action: str = init_norm if init_norm in self._available_actions else DEFAULT_ACTION

        self._build_ui()
        self._install_controllers()
        self._apply_language()
        self.select_action(self._selected_action)
        self._probe_hibernate_async()

        self.connect("map", self._on_window_map)
        self.connect("destroy", self._on_shutdown_destroy)

    # -----------------------------------------------------------------------
    # UI Construction & Titlebar / Win7 CBS_DROPDOWNLIST Setup
    # -----------------------------------------------------------------------

    def _hide_titlebar_caption_controls(self) -> None:
        """Defensively hide any aero7-caption-wrap / caption buttons in the titlebar.

        Guarantees zero top-right control buttons regardless of whether shared
        Aero7DialogWindow exposes `show_close_button=False` yet.
        """
        cap_wrap = getattr(self, "caption_wrap", None)
        if cap_wrap is not None:
            cap_wrap.set_visible(False)

        titlebar = self.get_titlebar() if hasattr(self, "get_titlebar") else None
        if titlebar is None:
            return

        def _walk(widget: Any) -> None:
            child = widget.get_first_child()
            while child is not None:
                is_caption = (
                    child.has_css_class("aero7-caption-wrap")
                    or child.has_css_class("aero7-cap-btn")
                    or (
                        Gtk is not None
                        and hasattr(Gtk, "WindowControls")
                        and isinstance(child, Gtk.WindowControls)
                    )
                )
                if is_caption:
                    child.set_visible(False)
                else:
                    _walk(child)
                child = child.get_next_sibling()

        _walk(titlebar)

    def _find_descendant(self, root: Any, widget_type: Any) -> Any:
        """Recursively find the first descendant widget matching `widget_type`."""
        if root is None or widget_type is None:
            return None
        child = root.get_first_child()
        while child is not None:
            if isinstance(child, widget_type):
                return child
            found = self._find_descendant(child, widget_type)
            if found is not None:
                return found
            child = child.get_next_sibling()
        return None

    def _make_dropdown_item_factory(self, css_class: str) -> Any:
        """Create a lightweight SignalListItemFactory with plain text (zero checkmark column)."""
        factory = Gtk.SignalListItemFactory()

        def _on_setup(_factory: Any, list_item: Any) -> None:
            lbl = Gtk.Label(xalign=0.0)
            lbl.add_css_class(css_class)
            lbl.set_ellipsize(Pango.EllipsizeMode.END)
            lbl.set_hexpand(True)
            list_item.set_child(lbl)

        def _on_bind(_factory: Any, list_item: Any) -> None:
            lbl = list_item.get_child()
            item = list_item.get_item()
            if lbl is not None and item is not None:
                text = item.get_string() if hasattr(item, "get_string") else str(item)
                lbl.set_text(text)

        def _on_unbind(_factory: Any, list_item: Any) -> None:
            lbl = list_item.get_child()
            if lbl is not None:
                lbl.set_text("")

        factory.connect("setup", _on_setup)
        factory.connect("bind", _on_bind)
        factory.connect("unbind", _on_unbind)
        return factory

    def _configure_dropdown_popup(self) -> None:
        """Configure Gtk.DropDown for 1:1 Win7 CBS_DROPDOWNLIST look & popup behavior."""
        # Custom factory + list_factory eliminate GTK4's default checkmark icon & slot
        self.action_dropdown.set_factory(
            self._make_dropdown_item_factory("aero7-shutdown-dd-selected-label")
        )
        self.action_dropdown.set_list_factory(
            self._make_dropdown_item_factory("aero7-shutdown-dd-item-label")
        )

        # Recursively locate built-in Gtk.Popover: arrowless, 0px sharp corners flush to button
        popover = self._find_descendant(self.action_dropdown, Gtk.Popover)
        if popover is not None:
            self._dropdown_popover = popover
            popover.add_css_class("aero7-shutdown-dropdown-popover")
            popover.set_has_arrow(False)
            popover.set_position(Gtk.PositionType.BOTTOM)
            popover.set_halign(Gtk.Align.START)
            popover.set_offset(0, 0)
            popover.set_autohide(True)

            scrolled = self._find_descendant(popover, Gtk.ScrolledWindow)
            if scrolled is not None:
                self._dropdown_scrolled = scrolled
                scrolled.set_policy(Gtk.PolicyType.NEVER, Gtk.PolicyType.AUTOMATIC)
                scrolled.set_propagate_natural_width(False)
                scrolled.set_propagate_natural_height(True)

            popover.connect("notify::visible", self._on_dropdown_popover_visible)
            popover.connect("map", self._on_dropdown_popover_map)

        toggle = self._find_dropdown_toggle()
        if toggle is not None:
            toggle.connect("toggled", self._on_dropdown_toggle_changed)

        self._sync_dropdown_popup_width()

    def _sync_dropdown_popup_width(self, *_args: Any) -> None:
        """Keep the popup list strictly matched to the dropdown button's live allocated width."""
        popover = self._dropdown_popover or self._find_descendant(self.action_dropdown, Gtk.Popover)
        if popover is None:
            return
        self._dropdown_popover = popover

        toggle = self._find_dropdown_toggle()
        btn_w = 0
        if toggle is not None and hasattr(toggle, "get_width"):
            btn_w = int(toggle.get_width())
        if btn_w <= 0 and hasattr(self.action_dropdown, "get_width"):
            btn_w = int(self.action_dropdown.get_width())
        if btn_w <= 0:
            btn_w = DROPDOWN_TARGET_WIDTH

        # Contents chrome: 1px #646464 border + 1px white padding on each side = 4px
        inner_w = max(120, btn_w - 4)
        popover.set_size_request(btn_w, -1)

        scrolled = self._dropdown_scrolled or self._find_descendant(popover, Gtk.ScrolledWindow)
        if scrolled is not None:
            self._dropdown_scrolled = scrolled
            scrolled.set_min_content_width(inner_w)
            scrolled.set_max_content_width(inner_w)
            scrolled.set_size_request(inner_w, -1)

        listview = self._find_descendant(popover, Gtk.ListView)
        if listview is not None:
            listview.set_size_request(inner_w, -1)

    def _on_window_map(self, *_args: Any) -> None:
        self._sync_dropdown_popup_width()

    def _on_dropdown_toggle_changed(self, toggle: Any) -> None:
        if toggle.get_active():
            self._sync_dropdown_popup_width()

    def _on_dropdown_popover_visible(self, popover: Any, _pspec: Any) -> None:
        if popover.get_visible():
            self._sync_dropdown_popup_width()

    def _on_dropdown_popover_map(self, *_args: Any) -> None:
        self._sync_dropdown_popup_width()

    def _build_ui(self) -> None:
        # 1. Top 90px Seamless #f0f0f0 Brand Banner (BYOA PNG or clean-room Cairo, no divider)
        self.banner_area = Gtk.DrawingArea()
        self.banner_area.add_css_class("aero7-shutdown-banner")
        self.banner_area.set_hexpand(True)
        self.banner_area.set_content_height(BANNER_HEIGHT)
        self.banner_area.set_draw_func(self._on_draw_banner)
        self.client_box.append(self.banner_area)

        # 2. Middle Selection Area (#f0f0f0 classic dialog gray)
        body = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=16)
        body.add_css_class("aero7-shutdown-body")
        body.set_hexpand(True)
        body.set_vexpand(True)

        self.icon_area = Gtk.DrawingArea()
        self.icon_area.add_css_class("aero7-shutdown-icon")
        self.icon_area.set_content_width(COMPUTER_ICON_SIZE)
        self.icon_area.set_content_height(COMPUTER_ICON_SIZE)
        self.icon_area.set_valign(Gtk.Align.START)
        self.icon_area.set_halign(Gtk.Align.CENTER)
        self.icon_area.set_draw_func(self._on_draw_icon)
        body.append(self.icon_area)

        right_col = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=0)
        right_col.set_hexpand(True)
        right_col.set_vexpand(True)

        self.prompt_label = Gtk.Label(xalign=0.0)
        self.prompt_label.add_css_class("aero7-shutdown-prompt")
        self.prompt_label.set_use_underline(True)
        self.prompt_label.set_ellipsize(Pango.EllipsizeMode.END)
        self.prompt_label.set_hexpand(True)
        right_col.append(self.prompt_label)

        self.action_dropdown = Gtk.DropDown(
            model=Gtk.StringList.new(self._localized_action_labels())
        )
        self.action_dropdown.add_css_class("aero7-shutdown-dropdown")
        self.action_dropdown.set_hexpand(True)
        self.action_dropdown.set_halign(Gtk.Align.FILL)
        self._configure_dropdown_popup()
        self.action_dropdown.connect("notify::selected", self._on_dropdown_selected)
        self.prompt_label.set_mnemonic_widget(self.action_dropdown)
        right_col.append(self.action_dropdown)

        self.desc_label = Gtk.Label(xalign=0.0, yalign=0.0)
        self.desc_label.add_css_class("aero7-shutdown-desc")
        self.desc_label.set_wrap(True)
        self.desc_label.set_wrap_mode(Pango.WrapMode.WORD_CHAR)
        self.desc_label.set_lines(2)
        self.desc_label.set_ellipsize(Pango.EllipsizeMode.END)
        self.desc_label.set_max_width_chars(56)
        self.desc_label.set_hexpand(True)
        self.desc_label.set_vexpand(True)
        right_col.append(self.desc_label)

        body.append(right_col)
        self.client_box.append(body)

        # 3. Bottom Right-Aligned Classic Button Strip (seamless #f0f0f0, 78x22 buttons, 8px spacing)
        actions_bar = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
        actions_bar.add_css_class("aero7-shutdown-actions")
        actions_bar.set_hexpand(True)
        actions_bar.set_halign(Gtk.Align.FILL)

        spacer = Gtk.Box()
        spacer.set_hexpand(True)
        actions_bar.append(spacer)

        self.btn_ok = Gtk.Button()
        self.btn_ok.add_css_class("aero7-win7-btn")
        self.btn_ok.add_css_class("primary")
        self.btn_ok.set_use_underline(True)
        self.btn_ok.connect("clicked", self._on_ok_clicked)
        actions_bar.append(self.btn_ok)

        self.btn_cancel = Gtk.Button()
        self.btn_cancel.add_css_class("aero7-win7-btn")
        self.btn_cancel.set_use_underline(True)
        self.btn_cancel.connect("clicked", lambda _b: self.close())
        actions_bar.append(self.btn_cancel)

        self.btn_help = Gtk.Button()
        self.btn_help.add_css_class("aero7-win7-btn")
        self.btn_help.set_use_underline(True)
        self.btn_help.connect("clicked", self._on_help_clicked)
        actions_bar.append(self.btn_help)

        self.client_box.append(actions_bar)
        self.set_default_widget(self.btn_ok)

    # -----------------------------------------------------------------------
    # Cairo Drawing Callbacks
    # -----------------------------------------------------------------------

    def _refresh_banner_surface(self) -> None:
        """Load locale-aware BYOA banner surface & edition split metadata when language changes."""
        path, is_localized = _resolve_byoa_banner_path(self.i18n.lang)
        if path != self._byoa_path or is_localized != self._byoa_is_localized:
            self._byoa_path = path
            self._byoa_is_localized = is_localized
            self._byoa_surface = _load_png_surface(path) if path is not None else None
            self._byoa_bbox = (
                _measure_surface_content_bbox(self._byoa_surface)
                if self._byoa_surface is not None
                else None
            )
            self._byoa_edition_split = (
                _detect_byoa_edition_split(self._byoa_surface, self._byoa_bbox)
                if (self._byoa_surface is not None and self._byoa_bbox is not None and not is_localized)
                else None
            )

    def _on_draw_banner(self, _area: Gtk.DrawingArea, cr: Any, width: int, height: int) -> None:
        _draw_brand_banner(
            cr,
            width,
            height,
            self._byoa_surface,
            self._byoa_bbox,
            lang=self.i18n.lang,
            edition_text=self.i18n.t("banner.edition"),
            byoa_is_localized=self._byoa_is_localized,
            byoa_edition_split=self._byoa_edition_split,
        )

    def _on_draw_icon(self, _area: Gtk.DrawingArea, cr: Any, width: int, height: int) -> None:
        _draw_computer_icon(cr, width, height)

    # -----------------------------------------------------------------------
    # Keyboard Navigation (Classic Win7 ComboBox Enter / Up / Down / F1 / F4)
    # -----------------------------------------------------------------------

    def _install_controllers(self) -> None:
        # Capture Enter/Up/Down/F4 on the closed DropDown so it behaves 1:1 like
        # a Windows 7 ComboBox (Up/Down cycles actions, Enter immediately confirms).
        dd_key = Gtk.EventControllerKey()
        dd_key.set_propagation_phase(Gtk.PropagationPhase.CAPTURE)
        dd_key.connect("key-pressed", self._on_dropdown_key_pressed)
        self.action_dropdown.add_controller(dd_key)

        win_key = Gtk.EventControllerKey()
        win_key.set_propagation_phase(Gtk.PropagationPhase.CAPTURE)
        win_key.connect("key-pressed", self._on_window_key_pressed)
        self.add_controller(win_key)

    def _find_dropdown_toggle(self) -> Any:
        return self._find_descendant(self.action_dropdown, Gtk.ToggleButton)

    def _is_dropdown_open(self) -> bool:
        popover = self._dropdown_popover or self._find_descendant(self.action_dropdown, Gtk.Popover)
        if popover is not None and popover.get_visible():
            return True
        toggle = self._find_dropdown_toggle()
        if toggle is not None and toggle.get_active():
            return True
        return False

    def _open_dropdown_popup(self) -> None:
        self._sync_dropdown_popup_width()
        toggle = self._find_dropdown_toggle()
        if toggle is not None:
            toggle.set_active(True)

    def _on_dropdown_key_pressed(
        self,
        _ctrl: Gtk.EventControllerKey,
        keyval: int,
        _keycode: int,
        state: Gdk.ModifierType,
    ) -> bool:
        if self._is_dropdown_open():
            return False

        mods = state & (
            Gdk.ModifierType.CONTROL_MASK
            | Gdk.ModifierType.ALT_MASK
            | Gdk.ModifierType.SUPER_MASK
        )
        alt_only = mods == Gdk.ModifierType.ALT_MASK

        if keyval == Gdk.KEY_F4 or (alt_only and keyval in (Gdk.KEY_Down, Gdk.KEY_KP_Down)):
            self._open_dropdown_popup()
            return True

        if mods:
            return False

        if keyval in (Gdk.KEY_Return, Gdk.KEY_KP_Enter):
            self._on_ok_clicked()
            return True

        actions = getattr(self, "_available_actions", ACTIONS)
        cur = int(self.action_dropdown.get_selected())
        if cur >= len(actions):
            cur = actions.index(self._selected_action) if self._selected_action in actions else 0

        if keyval in (Gdk.KEY_Up, Gdk.KEY_KP_Up):
            if cur > 0:
                self.action_dropdown.set_selected(cur - 1)
            return True
        if keyval in (Gdk.KEY_Down, Gdk.KEY_KP_Down):
            if cur + 1 < len(actions):
                self.action_dropdown.set_selected(cur + 1)
            return True
        if keyval in (Gdk.KEY_Home, Gdk.KEY_KP_Home):
            self.action_dropdown.set_selected(0)
            return True
        if keyval in (Gdk.KEY_End, Gdk.KEY_KP_End):
            self.action_dropdown.set_selected(len(actions) - 1)
            return True

        # Classic Win7 Alt+F4 ComboBox first-letter type-ahead when closed:
        # S toggles Shut down <-> Sleep, R -> Restart, L -> Log off, U -> Switch user, H -> Hibernate.
        current_action = actions[cur] if 0 <= cur < len(actions) else self._selected_action
        if keyval in (Gdk.KEY_s, Gdk.KEY_S):
            target = "sleep" if current_action == "shutdown" else "shutdown"
            self.action_dropdown.set_selected(actions.index(target))
            return True
        if keyval in (Gdk.KEY_r, Gdk.KEY_R):
            self.action_dropdown.set_selected(actions.index("restart"))
            return True
        if keyval in (Gdk.KEY_l, Gdk.KEY_L):
            self.action_dropdown.set_selected(actions.index("logout"))
            return True
        if keyval in (Gdk.KEY_u, Gdk.KEY_U):
            self.action_dropdown.set_selected(actions.index("switch-user"))
            return True
        if keyval in (getattr(Gdk, "KEY_h", 0x68), getattr(Gdk, "KEY_H", 0x48)) and "hibernate" in actions:
            self.action_dropdown.set_selected(actions.index("hibernate"))
            return True
        return False

    def _on_window_key_pressed(
        self,
        _ctrl: Gtk.EventControllerKey,
        keyval: int,
        _keycode: int,
        state: Gdk.ModifierType,
    ) -> bool:
        mods = state & (
            Gdk.ModifierType.CONTROL_MASK
            | Gdk.ModifierType.ALT_MASK
            | Gdk.ModifierType.SUPER_MASK
        )
        if not mods and keyval == Gdk.KEY_F1:
            self._on_help_clicked()
            return True
        if mods == Gdk.ModifierType.ALT_MASK:
            if keyval in (Gdk.KEY_w, Gdk.KEY_W):
                self.focus_primary_control()
                return True
            if keyval in (Gdk.KEY_h, Gdk.KEY_H):
                self._on_help_clicked()
                return True
        return False

    # -----------------------------------------------------------------------
    # Localization & Action Selection
    # -----------------------------------------------------------------------

    def _probe_hibernate_async(self) -> None:
        """Non-blocking background probe of systemd-logind CanHibernate."""
        def _worker() -> None:
            supported = probe_can_hibernate(use_cache=True)
            if supported and GLib is not None:
                try:
                    GLib.idle_add(self._enable_hibernate_action)
                except Exception:
                    pass

        threading.Thread(target=_worker, name="aero7-shutdown-hibernate-probe", daemon=True).start()

    def _enable_hibernate_action(self) -> bool:
        if self._destroyed or "hibernate" in self._available_actions:
            return False
        self._available_actions = build_available_actions(can_hibernate=True)
        self._apply_language()
        return False

    def _localized_action_labels(self) -> list[str]:
        actions = getattr(self, "_available_actions", ACTIONS)
        return [self.i18n.t(f"action.{action_id}.label") for action_id in actions]

    def _on_lang_changed(self, *_args: Any) -> None:
        self.i18n.refresh()
        self._apply_language()

    def _apply_language(self) -> None:
        self._updating_ui = True
        try:
            self.set_dialog_title(self.i18n.t("title"))
            self.prompt_label.set_text_with_mnemonic(self.i18n.t("prompt"))

            actions = getattr(self, "_available_actions", ACTIONS)
            idx = actions.index(self._selected_action) if self._selected_action in actions else 0
            self.action_dropdown.set_model(Gtk.StringList.new(self._localized_action_labels()))
            self.action_dropdown.set_selected(idx)

            self.btn_ok.set_label(self.i18n.t("btn.ok"))
            self.btn_cancel.set_label(self.i18n.t("btn.cancel"))
            self.btn_help.set_label(self.i18n.t("btn.help"))
        finally:
            self._updating_ui = False

        self._refresh_banner_surface()
        self.banner_area.queue_draw()
        self._update_description()
        if self._help_dialog is not None:
            self._help_dialog.apply_language()

    def _on_dropdown_selected(self, dd: Gtk.DropDown, _pspec: Any) -> None:
        if self._updating_ui:
            return
        actions = getattr(self, "_available_actions", ACTIONS)
        idx = int(dd.get_selected())
        if 0 <= idx < len(actions):
            self._selected_action = actions[idx]
            self._update_description()

    def _update_description(self) -> None:
        self.desc_label.set_text(self.i18n.t(f"action.{self._selected_action}.desc"))

    def select_action(self, action_id: str) -> None:
        actions = getattr(self, "_available_actions", ACTIONS)
        norm = normalize_action(action_id) or DEFAULT_ACTION
        if norm == "hibernate" and "hibernate" not in actions:
            self._available_actions = build_available_actions(can_hibernate=True)
            actions = self._available_actions
            self._apply_language()
        if norm not in actions:
            norm = DEFAULT_ACTION
        self._selected_action = norm
        idx = actions.index(norm)
        self._updating_ui = True
        try:
            self.action_dropdown.set_selected(idx)
        finally:
            self._updating_ui = False
        self._update_description()

    def apply_launch_options(self, *, action: str | None = None, dry_run: bool | None = None) -> None:
        if dry_run is not None:
            self._dry_run = dry_run
        if action is not None:
            self.select_action(action)
        self.focus_primary_control()

    def focus_primary_control(self) -> None:
        """Focus the action dropdown toggle on open/Alt+W (just like native Windows 7)."""
        toggle = self._find_dropdown_toggle()
        if toggle is not None and hasattr(toggle, "grab_focus"):
            toggle.grab_focus()
        else:
            self.action_dropdown.grab_focus()

    # -----------------------------------------------------------------------
    # Button Handlers (OK / Help) & Clean Teardown
    # -----------------------------------------------------------------------

    def _set_controls_sensitive(self, sensitive: bool) -> None:
        self.action_dropdown.set_sensitive(sensitive)
        self.btn_ok.set_sensitive(sensitive)
        self.btn_cancel.set_sensitive(sensitive)
        self.btn_help.set_sensitive(sensitive)

    def _set_busy_state(self, busy: bool) -> None:
        self._busy = busy
        self._set_controls_sensitive(not busy)
        try:
            self.set_cursor_from_name("progress" if busy else "default")
        except Exception:
            pass

    def _on_ok_clicked(self, *_args: Any) -> None:
        if self._busy:
            return
        self._set_busy_state(True)

        action_id = self._selected_action
        dry_run = self._dry_run

        # Persist chosen action strictly BEFORE executing power/session teardown
        # so SIGTERM during logout/reboot/shutdown can never race prefs.json write.
        if not dry_run:
            save_last_action(action_id)

        def _worker() -> None:
            try:
                result = execute_power_action(action_id, dry_run=dry_run)
            except Exception as exc:
                result = ActionResult(False, action_id, "exception", str(exc), dry_run=dry_run)
            if GLib is not None:
                GLib.idle_add(self._on_power_action_done, action_id, result)
            else:
                self._on_power_action_done(action_id, result)

        threading.Thread(
            target=_worker,
            name="aero7-shutdown-exec",
            daemon=True,
        ).start()

    def _on_power_action_done(self, action_id: str, result: ActionResult) -> bool:
        if self._destroyed:
            return False
        if result.ok:
            self._set_busy_state(False)
            self.close()
            return False

        self._set_busy_state(False)
        action_label = self.i18n.t(f"action.{action_id}.label")
        title = self.i18n.t("err.title")
        heading = self.i18n.t("err.heading", action=action_label)
        detail_msg = self.i18n.t("err.detail", detail=result.detail)

        if show_aero7_info_dialog is not None:
            show_aero7_info_dialog(
                self,
                title=title,
                heading=heading,
                message=detail_msg,
                icon_name="dialog-error",
                ok_label=self.i18n.t("btn.ok"),
                width=340,
            )
        else:
            print(f"[aero7-shutdown] {heading}: {result.detail}", file=sys.stderr, flush=True)
            if Gtk is not None and hasattr(Gtk, "AlertDialog"):
                try:
                    alert = Gtk.AlertDialog()
                    alert.set_message(heading)
                    alert.set_detail(detail_msg)
                    alert.show(self)
                    return False
                except Exception:
                    pass
            self.desc_label.set_text(f"{heading}: {result.detail}")
        return False

    def _on_help_clicked(self, *_args: Any) -> None:
        if self._help_dialog is not None:
            self._help_dialog.present()
            return
        dlg = Aero7ShutdownHelpDialog(self, self.i18n)
        dlg.connect("destroy", self._on_help_destroyed)
        self._help_dialog = dlg
        dlg.present()
        if dlg._close_btn is not None:
            dlg._close_btn.grab_focus()

    def _on_help_destroyed(self, *_args: Any) -> None:
        self._help_dialog = None

    def _on_shutdown_destroy(self, *_args: Any) -> None:
        self._destroyed = True
        self._dropdown_popover = None
        self._dropdown_scrolled = None
        if self._help_dialog is not None:
            try:
                self._help_dialog.close()
            except Exception:
                pass
            self._help_dialog = None


# ---------------------------------------------------------------------------
# Single-Instance GTK4 Application
# ---------------------------------------------------------------------------

class Aero7ShutdownApp(Gtk.Application):
    """Single-instance GTK4 application for org.aero7.Shutdown."""

    def __init__(self) -> None:
        super().__init__(
            application_id=APP_ID,
            flags=Gio.ApplicationFlags.HANDLES_COMMAND_LINE,
        )
        self._win: Aero7ShutdownWindow | None = None

    def _present_dialog(self, opts: LaunchOptions) -> None:
        if self._win is None:
            self._win = Aero7ShutdownWindow(
                self,
                initial_action=opts.action,
                dry_run=opts.dry_run,
            )
            self._win.connect("destroy", self._on_win_destroy)
        else:
            self._win.apply_launch_options(action=opts.action, dry_run=opts.dry_run)
        self._win.present()
        self._win.focus_primary_control()

    def do_activate(self) -> None:
        self._present_dialog(LaunchOptions())

    def do_command_line(self, command_line: Gio.ApplicationCommandLine) -> int:
        argv = command_line.get_arguments()[1:]
        opts = parse_cli_args(argv)
        if opts.show_help:
            command_line.print_literal(format_cli_help())
            return 0
        self._present_dialog(opts)
        return 0

    def _on_win_destroy(self, *_args: Any) -> None:
        self._win = None


def main(argv: list[str] | None = None) -> int:
    raw_argv = list(sys.argv if argv is None else argv)
    opts = parse_cli_args(raw_argv[1:])
    if opts.show_help:
        print(format_cli_help(), end="")
        return 0
    if not _HAS_GTK:
        print(
            "[aero7-shutdown] Error: GTK 4 / PyGObject (gi) is required to run the dialog UI.",
            file=sys.stderr,
        )
        return 1
    app = Aero7ShutdownApp()
    return int(app.run(raw_argv))


if __name__ == "__main__":
    raise SystemExit(main())
