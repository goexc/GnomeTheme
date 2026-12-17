#!/usr/bin/env python3
"""
Aero7 Task Manager - 1:1 Windows 10 Task Manager with Aero7 Crystal Glass Frame
Engineered natively for AlmaLinux 10 (GNOME 47-49 / GTK 4.16 / PyGObject / Cairo).

Features:
  - Aero7 4-sided 7px translucent crystal glass frame (9px bezel) + glowing 36px titlebar
    (ADR-0003 Win7 125% @ 100% scale, paired with Mutter real-time blur + parallax shader)
  - 1:1 Windows 10 interior: File/Options/View menu bar, sharp 1px 6-tab strip
    (Processes, Performance, Startup, Users, Details, Services), Compact/Detailed mode
    toggle, Summary View (double-click any Performance graph), Ctrl+F live filter,
    and Ctrl-hold refresh freeze
  - Processes tab: 3-tier collapsible tree (Apps / Background / System), 2-line live
    global heatmap headers, 4-tier amber heatmap cells, resizable columns, rich context
    menu (End task, Open file location via aero7-explorer, Go to details, Set priority,
    Set affinity, Properties)
  - Performance tab: Live Cairo sparkline sidebar, scrolling-grid vector graphs for CPU
    (Overall & multi-core Logical Processors + Kernel Times), Memory (+ Memory Composition
    segmented bar), Disks (Active % + Read/Write throughput), Networks (Send/Receive
    auto-scaling), and GPUs (4-engine 2x2 grid + Dedicated/Shared GPU memory charts)
  - Startup tab: Live XDG autostart management (Enable/Disable) with impact badges
  - Users tab: Live loginctl user sessions grouped with per-user resource heatmap totals,
    expandable per-user process list, and Disconnect / Sign out actions
  - Details tab: Full PID/User/CPU/Memory(K)/Threads/Priority table + real CPU Affinity
    modal dialog (Aero7DialogWindow + sched_getaffinity/sched_setaffinity) & Nice priority
  - Services tab: Real systemd units with async Start / Stop / Restart (pkexec)
  - Atomic JSON preference persistence (~/.config/aero7-taskmgr/prefs.json)
"""

from __future__ import annotations

import dataclasses
import math
import os
import shlex
import shutil
import signal
import subprocess
import sys
import threading
import time
import urllib.parse
from collections import deque
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from typing import Any, Callable, Sequence

import cairo
import gi

gi.require_version("Gtk", "4.0")
gi.require_version("Gdk", "4.0")
gi.require_version("Gio", "2.0")
gi.require_version("Pango", "1.0")

from gi.repository import Gdk, Gio, GLib, Gtk, Pango  # noqa: E402

def _bootstrap_common_path() -> None:
    here = Path(__file__).resolve().parent
    candidates = (
        here.parent / "apps" / "common",
        Path.home() / ".local" / "share" / "aero7-apps" / "common",
        Path("/usr/share/aero7-glass-suite/apps/common"),
        here,
    )
    for cand in reversed(candidates):
        if cand.is_dir():
            s = str(cand)
            if s not in sys.path:
                sys.path.insert(0, s)


_bootstrap_common_path()

import sys_backend as backend  # noqa: E402
from charts import (  # noqa: E402
    HISTORY_LEN,
    MemoryCompositionBar,
    MultiCoreGridCanvas,
    PerfGraphCanvas,
    SparklineCanvas,
    pick_disk_scale,
    pick_network_scale,
)
from i18n import I18n, load_aero7_gsettings  # noqa: E402
from prefs import VALID_TABS, TaskMgrPrefs, load_prefs, save_prefs  # noqa: E402
from win10_table import ColumnDef, TableRow, Win10Table, Win10TabStrip  # noqa: E402

from aero7_window import (  # noqa: E402
    DWM_FLAG_ALWAYS_ON_TOP,
    Aero7AppWindow,
    Aero7DialogWindow,
    Win32MenuBarController,
    Win32MenuPopover,
    ensure_aero7_css,
    load_app_css,
    make_color_icon,
    open_file_dialog,
    parse_win32_mnemonic,
    show_aero7_confirm_dialog,
    snap_logical_dimension,
)


APP_ID = "org.aero7.TaskManager"

SHELL_BRIDGE_BUS = "org.aero7.ShellBridge"
SHELL_BRIDGE_PATH = "/org/aero7/ShellBridge"
SHELL_BRIDGE_IFACE = "org.aero7.ShellBridge"

_SNI_WATCHER_BUS = "org.kde.StatusNotifierWatcher"
_SNI_WATCHER_PATH = "/StatusNotifierWatcher"
_SNI_WATCHER_IFACE = "org.kde.StatusNotifierWatcher"
_SNI_ITEM_IFACE = "org.kde.StatusNotifierItem"
_SNI_ITEM_PATH = "/StatusNotifierItem"
_SNI_MENU_IFACE = "com.canonical.dbusmenu"
_SNI_MENU_PATH = "/StatusNotifierMenu"
_SNI_ITEM_XML = """
<node>
  <interface name="org.kde.StatusNotifierItem">
    <method name="Activate">
      <arg name="x" type="i" direction="in"/>
      <arg name="y" type="i" direction="in"/>
    </method>
    <method name="SecondaryActivate">
      <arg name="x" type="i" direction="in"/>
      <arg name="y" type="i" direction="in"/>
    </method>
    <method name="ContextMenu">
      <arg name="x" type="i" direction="in"/>
      <arg name="y" type="i" direction="in"/>
    </method>
    <method name="Scroll">
      <arg name="delta" type="i" direction="in"/>
      <arg name="orientation" type="s" direction="in"/>
    </method>
    <property name="Category" type="s" access="read"/>
    <property name="Id" type="s" access="read"/>
    <property name="Title" type="s" access="read"/>
    <property name="Status" type="s" access="read"/>
    <property name="IconName" type="s" access="read"/>
    <property name="IconPixmap" type="a(iiay)" access="read"/>
    <property name="Menu" type="o" access="read"/>
    <property name="ItemIsMenu" type="b" access="read"/>
    <property name="ToolTip" type="(sa(iiay)ss)" access="read"/>
    <signal name="NewTitle"/>
    <signal name="NewIcon"/>
    <signal name="NewToolTip"/>
    <signal name="NewStatus">
      <arg name="status" type="s"/>
    </signal>
  </interface>
</node>
"""
_SNI_MENU_XML = """
<node>
  <interface name="com.canonical.dbusmenu">
    <method name="GetLayout">
      <arg name="parentId" type="i" direction="in"/>
      <arg name="recursionDepth" type="i" direction="in"/>
      <arg name="propertyNames" type="as" direction="in"/>
      <arg name="revision" type="u" direction="out"/>
      <arg name="layout" type="(ia{sv}av)" direction="out"/>
    </method>
    <method name="GetGroupProperties">
      <arg name="ids" type="ai" direction="in"/>
      <arg name="propertyNames" type="as" direction="in"/>
      <arg name="properties" type="a(ia{sv})" direction="out"/>
    </method>
    <method name="Event">
      <arg name="id" type="i" direction="in"/>
      <arg name="eventId" type="s" direction="in"/>
      <arg name="data" type="v" direction="in"/>
      <arg name="timestamp" type="u" direction="in"/>
    </method>
    <method name="AboutToShow">
      <arg name="id" type="i" direction="in"/>
      <arg name="needUpdate" type="b" direction="out"/>
    </method>
    <property name="Version" type="u" access="read"/>
    <property name="Status" type="s" access="read"/>
    <signal name="LayoutUpdated">
      <arg name="revision" type="u"/>
      <arg name="parent" type="i"/>
    </signal>
  </interface>
</node>
"""

_EXTRA_STRINGS: dict[str, dict[str, str]] = {
    "en": {
        "col.ppid": "PPID",
        "col.type": "Type",
        "col.cmdline": "Command line",
        "type.app": "App",
        "type.background": "Background process",
        "type.system": "System process",
        "ctx.select_columns": "Select columns...",
        "ctx.switch_to": "Switch to",
        "ctx.restart_proc": "Restart",
        "ctx.search_online": "Search online",
        "menu.opt.default_tab": "Set default tab",
        "menu.opt.default_tab_last": "Last active tab",
        "menu.view.display_values": "Display values",
        "menu.view.val_values": "Values",
        "menu.view.val_percents": "Percents",
        "footer.open_resmon": "Open Resource Monitor",
        "dlg.columns.title": "Select columns",
        "dlg.columns.desc": "Select the columns that will appear on the {tab} page of Task Manager.",
        "dlg.columns.reset": "Reset defaults",
        "dlg.resmon.title": "Resource Monitor",
        "dlg.resmon.summary": "Live system telemetry snapshot (CPU / Memory / Disk / Network)",
        "dlg.services.title": "Services",
        "dlg.services.desc": "Systemd service details (select a service on the Services tab to inspect it).",
        "dlg.services.refresh": "Refresh",
        "tray.tooltip": "CPU: {cpu}%  Memory: {mem}%",
        "tray.restore": "Restore",
        "tray.close": "Close",
        "err.no_switch_window": "No visible application window was found for \"{name}\".",
        "err.cannot_restart": "Unable to determine the launch command for \"{name}\".",
    },
    "zh-CN": {
        "col.ppid": "父 PID",
        "col.type": "类型",
        "col.cmdline": "命令行",
        "type.app": "应用",
        "type.background": "后台进程",
        "type.system": "系统进程",
        "ctx.select_columns": "选择列...",
        "ctx.switch_to": "切换至",
        "ctx.restart_proc": "重新启动",
        "ctx.search_online": "联机搜索",
        "menu.opt.default_tab": "设置默认选项卡",
        "menu.opt.default_tab_last": "上次使用的选项卡",
        "menu.view.display_values": "显示值",
        "menu.view.val_values": "数值",
        "menu.view.val_percents": "百分比",
        "footer.open_resmon": "打开资源监视器",
        "dlg.columns.title": "选择列",
        "dlg.columns.desc": "选择要在任务管理器“{tab}”页中显示的列。",
        "dlg.columns.reset": "恢复默认",
        "dlg.resmon.title": "资源监视器",
        "dlg.resmon.summary": "实时系统遥测概览（CPU / 内存 / 磁盘 / 网络）",
        "dlg.services.title": "服务",
        "dlg.services.desc": "systemd 服务详情（可在“服务”选项卡选中某项后查看）。",
        "dlg.services.refresh": "刷新",
        "tray.tooltip": "CPU: {cpu}%  内存: {mem}%",
        "tray.restore": "还原",
        "tray.close": "关闭",
        "err.no_switch_window": "未找到与“{name}”关联的可见应用窗口。",
        "err.cannot_restart": "无法获取“{name}”的启动命令以重新启动。",
    },
    "zh-TW": {
        "col.ppid": "父 PID",
        "col.type": "類型",
        "col.cmdline": "命令列",
        "type.app": "應用程式",
        "type.background": "背景處理程序",
        "type.system": "系統處理程序",
        "ctx.select_columns": "選取欄...",
        "ctx.switch_to": "切換至",
        "ctx.restart_proc": "重新啟動",
        "ctx.search_online": "線上搜尋",
        "menu.opt.default_tab": "設定預設索引標籤",
        "menu.opt.default_tab_last": "上次使用的索引標籤",
        "menu.view.display_values": "顯示值",
        "menu.view.val_values": "數值",
        "menu.view.val_percents": "百分比",
        "footer.open_resmon": "開啟資源監視器",
        "dlg.columns.title": "選取欄",
        "dlg.columns.desc": "選取要顯示在工作管理員「{tab}」頁面上的欄。",
        "dlg.columns.reset": "重設預設值",
        "dlg.resmon.title": "資源監視器",
        "dlg.resmon.summary": "即時系統遙測摘要（CPU / 記憶體 / 磁碟 / 網路）",
        "dlg.services.title": "服務",
        "dlg.services.desc": "systemd 服務詳細資訊（在「服務」索引標籤選取項目以檢視）。",
        "dlg.services.refresh": "重新整理",
        "tray.tooltip": "CPU: {cpu}%  記憶體: {mem}%",
        "tray.restore": "還原",
        "tray.close": "關閉",
        "err.no_switch_window": "找不到「{name}」的可見應用程式視窗。",
        "err.cannot_restart": "無法取得「{name}」的啟動命令以重新啟動。",
    },
    "ja": {
        "col.ppid": "親 PID",
        "col.type": "種類",
        "col.cmdline": "コマンド ライン",
        "type.app": "アプリ",
        "type.background": "バックグラウンド プロセス",
        "type.system": "システム プロセス",
        "ctx.select_columns": "列の選択...",
        "ctx.switch_to": "切り替え",
        "ctx.restart_proc": "再起動",
        "ctx.search_online": "オンラインで検索",
        "menu.opt.default_tab": "既定のタブの設定",
        "menu.opt.default_tab_last": "最後に使用したタブ",
        "menu.view.display_values": "値の表示",
        "menu.view.val_values": "値",
        "menu.view.val_percents": "パーセント",
        "footer.open_resmon": "リソース モニターを開く",
        "dlg.columns.title": "列の選択",
        "dlg.columns.desc": "タスク マネージャーの「{tab}」ページに表示する列を選択してください。",
        "dlg.columns.reset": "既定値に戻す",
        "dlg.resmon.title": "リソース モニター",
        "dlg.resmon.summary": "ライブ システム テレメトリ概要 (CPU / メモリ / ディスク / ネットワーク)",
        "dlg.services.title": "サービス",
        "dlg.services.desc": "systemd サービス詳細 (「サービス」タブで項目を選択して確認できます)。",
        "dlg.services.refresh": "最新の情報に更新",
        "tray.tooltip": "CPU: {cpu}%  メモリ: {mem}%",
        "tray.restore": "元のサイズに戻す",
        "tray.close": "閉じる",
        "err.no_switch_window": "「{name}」の表示中のアプリケーション ウィンドウが見つかりませんでした。",
        "err.cannot_restart": "「{name}」を再起動するための起動コマンドを取得できませんでした。",
    },
    "ko": {
        "col.ppid": "부모 PID",
        "col.type": "유형",
        "col.cmdline": "명령줄",
        "type.app": "앱",
        "type.background": "백그라운드 프로세스",
        "type.system": "시스템 프로세스",
        "ctx.select_columns": "열 선택...",
        "ctx.switch_to": "전환",
        "ctx.restart_proc": "다시 시작",
        "ctx.search_online": "온라인 검색",
        "menu.opt.default_tab": "기본 탭 설정",
        "menu.opt.default_tab_last": "마지막 활성 탭",
        "menu.view.display_values": "값 표시",
        "menu.view.val_values": "값",
        "menu.view.val_percents": "백분율",
        "footer.open_resmon": "리소스 모니터 열기",
        "dlg.columns.title": "열 선택",
        "dlg.columns.desc": "작업 관리자의 \"{tab}\" 페이지에 표시할 열을 선택합니다.",
        "dlg.columns.reset": "기본값 복원",
        "dlg.resmon.title": "리소스 모니터",
        "dlg.resmon.summary": "실시간 시스템 텔레메트리 요약 (CPU / 메모리 / 디스크 / 네트워크)",
        "dlg.services.title": "서비스",
        "dlg.services.desc": "systemd 서비스 세부 정보 (\"서비스\" 탭에서 항목을 선택하여 확인할 수 있습니다).",
        "dlg.services.refresh": "새로 고침",
        "tray.tooltip": "CPU: {cpu}%  메모리: {mem}%",
        "tray.restore": "복원",
        "tray.close": "닫기",
        "err.no_switch_window": "\"{name}\"의 표시된 응용 프로그램 창을 찾을 수 없습니다.",
        "err.cannot_restart": "\"{name}\"을(를) 다시 시작할 실행 명령을 확인할 수 없습니다.",
    },
}

_DEFAULT_COL_VISIBILITY: dict[str, dict[str, bool]] = {
    "processes": {
        "name": True,
        "pid": False,
        "type": False,
        "status": True,
        "cpu": True,
        "memory": True,
        "disk": True,
        "network": True,
        "gpu": True,
        "cmdline": False,
    },
    "details": {
        "name": True,
        "pid": True,
        "ppid": False,
        "status": True,
        "user": True,
        "cpu": True,
        "memory": True,
        "threads": True,
        "handles": True,
        "nice": True,
        "description": True,
    },
    "startup": {
        "name": True,
        "publisher": True,
        "status": True,
        "impact": True,
        "command": True,
    },
    "users": {
        "user": True,
        "sid": True,
        "status": True,
        "session": True,
        "cpu": True,
        "memory": True,
        "disk": True,
        "network": True,
    },
    "services": {
        "name": True,
        "pid": True,
        "description": True,
        "status": True,
        "startup": True,
        "group": True,
    },
}


def build_cpu_tray_argb32_pixmap(cpu_pct: float, size: int = 16) -> tuple[int, int, bytes]:
    """
    Generate an authentic Windows Task Manager live green CPU-meter tray icon
    in StatusNotifierItem big-endian ARGB32 format `(width, height, bytes)`.

    Renders a crisp 1px metallic bezel around a pure-black interior with twin
    vertical segmented green load columns (`#00FF00` lit bars rising with
    `cpu_pct` over `#004200` dark-green unlit bars). Pure stdlib for headless
    testing and zero-overhead per-tick updates.
    """
    s = max(8, min(64, int(size)))
    try:
        pct = max(0.0, min(100.0, float(cpu_pct)))
    except Exception:
        pct = 0.0

    buf = bytearray(s * s * 4)

    def _set_px(x: int, y: int, a: int, r: int, g: int, b: int) -> None:
        off = (y * s + x) * 4
        buf[off] = a
        buf[off + 1] = r
        buf[off + 2] = g
        buf[off + 3] = b

    # 1. Fill pure black interior and 1px Win7 steel bezel frame
    for y in range(s):
        for x in range(s):
            if y == 0 or x == 0:
                _set_px(x, y, 0xFF, 0x62, 0x66, 0x6C)
            elif y == s - 1 or x == s - 1:
                _set_px(x, y, 0xFF, 0x26, 0x2A, 0x30)
            else:
                _set_px(x, y, 0xFF, 0x00, 0x00, 0x00)

    # 2. Twin vertical segmented green CPU bar columns inside [2 .. s-3]
    inner_top = 2
    inner_bot = s - 3
    bar_rows = [y for y in range(inner_bot, inner_top - 1, -1) if ((inner_bot - y) % 2 == 0)]
    total_segs = len(bar_rows)
    if pct <= 0.5:
        lit_segs = 0
    else:
        lit_segs = max(1, min(total_segs, int(round((pct / 100.0) * total_segs))))

    mid = s // 2
    left_cols = range(3, max(4, mid - 1))
    right_cols = range(min(s - 4, mid + 1), s - 3)
    all_cols = tuple(left_cols) + tuple(right_cols)

    for idx, y in enumerate(bar_rows):
        is_lit = idx < lit_segs
        for x in all_cols:
            if is_lit:
                _set_px(x, y, 0xFF, 0x00, 0xFF, 0x00)
            else:
                _set_px(x, y, 0xFF, 0x00, 0x42, 0x00)

    return (s, s, bytes(buf))


def build_sni_menu_items(
    restore_label: str,
    always_on_top_label: str,
    close_label: str,
    *,
    always_on_top: bool = False,
) -> list[dict[str, Any]]:
    """Build deterministic tray context menu descriptor shared by DBusMenu & GTK fallback."""
    return [
        {"id": 1, "type": "standard", "label": restore_label or "Restore", "action": "restore"},
        {
            "id": 2,
            "type": "standard",
            "label": always_on_top_label or "Always on top",
            "toggle_type": "checkmark",
            "toggle_state": 1 if always_on_top else 0,
            "action": "always_on_top",
        },
        {"id": 3, "type": "separator", "label": "", "action": ""},
        {"id": 4, "type": "standard", "label": close_label or "Close", "action": "close"},
    ]


class _TaskMgrSniTray:
    """
    Pure-Gio StatusNotifierItem (SNI) + com.canonical.dbusmenu tray icon for
    Hide-when-minimized, rendering a live 16x16 ARGB32 green CPU meter
    (`IconPixmap`, falling back to `IconName`) and a real context menu
    (`Restore`, `Always on top`, `Close`).
    """

    def __init__(
        self,
        bus_getter: Callable[[], Gio.DBusConnection | None],
        on_activate: Callable[[], None],
        *,
        on_toggle_always_on_top: Callable[[], None] | None = None,
        on_close: Callable[[], None] | None = None,
        on_context_menu: Callable[[int, int], None] | None = None,
        menu_state_getter: Callable[[], dict[str, Any]] | None = None,
    ) -> None:
        self._bus_getter = bus_getter
        self._on_activate = on_activate
        self._on_toggle_always_on_top = on_toggle_always_on_top
        self._on_close = on_close
        self._on_context_menu = on_context_menu
        self._menu_state_getter = menu_state_getter
        self._reg_id: int = 0
        self._menu_reg_id: int = 0
        self._menu_revision: int = 1
        self._conn: Gio.DBusConnection | None = None
        self._active: bool = False
        self._title: str = "Task Manager"
        self._tooltip: str = ""
        self._cpu_pct: float = 0.0
        self._cpu_bucket: int = -1
        self._icon_pixmap: tuple[int, int, bytes] | None = None
        self._iface_info: Gio.DBusInterfaceInfo | None = None
        self._menu_iface_info: Gio.DBusInterfaceInfo | None = None
        try:
            node_info = Gio.DBusNodeInfo.new_for_xml(_SNI_ITEM_XML)
            if node_info and node_info.interfaces:
                self._iface_info = node_info.interfaces[0]
        except Exception:
            self._iface_info = None
        try:
            menu_node = Gio.DBusNodeInfo.new_for_xml(_SNI_MENU_XML)
            if menu_node and menu_node.interfaces:
                self._menu_iface_info = menu_node.interfaces[0]
        except Exception:
            self._menu_iface_info = None

    def _ensure_cpu_pixmap(self, cpu_pct: float, *, force: bool = False) -> bool:
        clamped = max(0.0, min(100.0, float(cpu_pct)))
        bucket = int(round(clamped / 5.0))
        if not force and self._icon_pixmap is not None and bucket == self._cpu_bucket:
            return False
        self._cpu_pct = clamped
        self._cpu_bucket = bucket
        try:
            self._icon_pixmap = build_cpu_tray_argb32_pixmap(clamped, 16)
        except Exception:
            self._icon_pixmap = None
        return True

    def _current_menu_items(self) -> list[dict[str, Any]]:
        st: dict[str, Any] = {}
        if self._menu_state_getter is not None:
            try:
                st = self._menu_state_getter() or {}
            except Exception:
                st = {}
        return build_sni_menu_items(
            str(st.get("restore_label") or "Restore"),
            str(st.get("always_on_top_label") or "Always on top"),
            str(st.get("close_label") or "Close"),
            always_on_top=bool(st.get("always_on_top", False)),
        )

    def show(self, title: str, tooltip: str = "", cpu_pct: float = 0.0) -> None:
        self._title = title or "Task Manager"
        self._tooltip = tooltip or ""
        self._ensure_cpu_pixmap(cpu_pct, force=True)
        self._active = True
        conn = self._bus_getter()
        if conn is None or self._iface_info is None:
            return
        self._conn = conn
        if not self._reg_id:
            try:
                self._reg_id = conn.register_object(
                    _SNI_ITEM_PATH,
                    self._iface_info,
                    self._on_method_call,
                    self._on_get_property,
                    None,
                )
            except Exception:
                self._reg_id = 0
                return
        if not self._menu_reg_id and self._menu_iface_info is not None:
            try:
                self._menu_reg_id = conn.register_object(
                    _SNI_MENU_PATH,
                    self._menu_iface_info,
                    self._on_menu_method_call,
                    self._on_menu_get_property,
                    None,
                )
            except Exception:
                self._menu_reg_id = 0
        try:
            conn.call(
                _SNI_WATCHER_BUS,
                _SNI_WATCHER_PATH,
                _SNI_WATCHER_IFACE,
                "RegisterStatusNotifierItem",
                GLib.Variant("(s)", (_SNI_ITEM_PATH,)),
                None,
                Gio.DBusCallFlags.NONE,
                1200,
                None,
                self._on_register_done,
            )
        except Exception:
            pass
        self._emit_signal("NewStatus", GLib.Variant("(s)", ("Active",)))
        self._emit_signal("NewIcon", None)
        self._emit_signal("NewToolTip", None)

    def update_telemetry(self, title: str, tooltip: str, cpu_pct: float) -> None:
        if not self._active or not self._reg_id:
            return
        icon_changed = self._ensure_cpu_pixmap(cpu_pct)
        tip_changed = (title != self._title) or (tooltip != self._tooltip)
        if title:
            self._title = title
        self._tooltip = tooltip
        if icon_changed:
            self._emit_signal("NewIcon", None)
        if tip_changed or icon_changed:
            self._emit_signal("NewToolTip", None)

    def update_tooltip(self, title: str, tooltip: str) -> None:
        self.update_telemetry(title, tooltip, self._cpu_pct)

    def notify_menu_changed(self) -> None:
        self._menu_revision += 1
        if self._conn is None or not self._menu_reg_id:
            return
        try:
            self._conn.emit_signal(
                None,
                _SNI_MENU_PATH,
                _SNI_MENU_IFACE,
                "LayoutUpdated",
                GLib.Variant("(ui)", (self._menu_revision, 0)),
            )
        except Exception:
            pass

    def hide(self) -> None:
        self._active = False
        if self._conn is not None and self._menu_reg_id:
            try:
                self._conn.unregister_object(self._menu_reg_id)
            except Exception:
                pass
            self._menu_reg_id = 0
        if self._conn is not None and self._reg_id:
            self._emit_signal("NewStatus", GLib.Variant("(s)", ("Passive",)))
            try:
                self._conn.unregister_object(self._reg_id)
            except Exception:
                pass
            self._reg_id = 0

    def destroy(self) -> None:
        self.hide()
        self._conn = None

    def _emit_signal(self, name: str, params: GLib.Variant | None) -> None:
        if self._conn is None or not self._reg_id:
            return
        try:
            self._conn.emit_signal(None, _SNI_ITEM_PATH, _SNI_ITEM_IFACE, name, params)
        except Exception:
            pass

    @staticmethod
    def _on_register_done(conn: Gio.DBusConnection, res: Gio.AsyncResult) -> None:
        try:
            conn.call_finish(res)
        except Exception:
            pass

    def _dispatch_menu_action(self, item_id: int) -> None:
        if item_id == 1:
            GLib.idle_add(lambda: (self._on_activate(), False)[1])
        elif item_id == 2 and self._on_toggle_always_on_top is not None:
            GLib.idle_add(lambda: (self._on_toggle_always_on_top(), False)[1])
        elif item_id == 4 and self._on_close is not None:
            GLib.idle_add(lambda: (self._on_close(), False)[1])

    def _on_method_call(
        self,
        _conn: Gio.DBusConnection,
        _sender: str,
        _obj_path: str,
        _iface: str,
        method_name: str,
        params: GLib.Variant,
        invocation: Gio.DBusMethodInvocation,
    ) -> None:
        if method_name in ("Activate", "SecondaryActivate"):
            GLib.idle_add(lambda: (self._on_activate(), False)[1])
        elif method_name == "ContextMenu":
            x, y = 0, 0
            try:
                unpacked = params.unpack()
                if isinstance(unpacked, tuple) and len(unpacked) >= 2:
                    x, y = int(unpacked[0]), int(unpacked[1])
            except Exception:
                pass
            if self._on_context_menu is not None:
                GLib.idle_add(lambda px=x, py=y: (self._on_context_menu(px, py), False)[1])
            else:
                GLib.idle_add(lambda: (self._on_activate(), False)[1])
        try:
            invocation.return_value(None)
        except Exception:
            pass

    def _item_dbus_props(self, item: dict[str, Any]) -> dict[str, GLib.Variant]:
        if item["type"] == "separator":
            return {"type": GLib.Variant("s", "separator")}
        props: dict[str, GLib.Variant] = {
            "type": GLib.Variant("s", "standard"),
            "label": GLib.Variant("s", str(item["label"])),
            "enabled": GLib.Variant("b", True),
            "visible": GLib.Variant("b", True),
        }
        if item.get("toggle_type"):
            props["toggle-type"] = GLib.Variant("s", str(item["toggle_type"]))
            props["toggle-state"] = GLib.Variant("i", int(item.get("toggle_state", 0)))
        return props

    def _on_menu_method_call(
        self,
        _conn: Gio.DBusConnection,
        _sender: str,
        _obj_path: str,
        _iface: str,
        method_name: str,
        params: GLib.Variant,
        invocation: Gio.DBusMethodInvocation,
    ) -> None:
        try:
            items = self._current_menu_items()
            if method_name == "GetLayout":
                unpacked = params.unpack()
                parent_id = int(unpacked[0]) if unpacked else 0
                if parent_id == 0:
                    children = [
                        GLib.Variant("(ia{sv}av)", (int(it["id"]), self._item_dbus_props(it), []))
                        for it in items
                    ]
                    root = (0, {"children-display": GLib.Variant("s", "submenu")}, children)
                else:
                    match = next((it for it in items if int(it["id"]) == parent_id), None)
                    props = self._item_dbus_props(match) if match is not None else {}
                    root = (parent_id, props, [])
                invocation.return_value(GLib.Variant("(u(ia{sv}av))", (self._menu_revision, root)))
                return
            if method_name == "GetGroupProperties":
                unpacked = params.unpack()
                wanted_ids = set(int(i) for i in (unpacked[0] if unpacked else []))
                out = [
                    (int(it["id"]), self._item_dbus_props(it))
                    for it in items
                    if (not wanted_ids or int(it["id"]) in wanted_ids)
                ]
                invocation.return_value(GLib.Variant("(a(ia{sv}))", (out,)))
                return
            if method_name == "AboutToShow":
                invocation.return_value(GLib.Variant("(b)", (True,)))
                return
            if method_name == "Event":
                unpacked = params.unpack()
                if isinstance(unpacked, tuple) and len(unpacked) >= 2:
                    item_id = int(unpacked[0])
                    event_id = str(unpacked[1])
                    if event_id == "clicked":
                        self._dispatch_menu_action(item_id)
                invocation.return_value(None)
                return
            invocation.return_value(None)
        except Exception:
            try:
                invocation.return_value(None)
            except Exception:
                pass

    def _on_menu_get_property(
        self,
        _conn: Gio.DBusConnection,
        _sender: str,
        _obj_path: str,
        _iface: str,
        prop_name: str,
    ) -> GLib.Variant | None:
        if prop_name == "Version":
            return GLib.Variant("u", 3)
        if prop_name == "Status":
            return GLib.Variant("s", "normal")
        return None

    def _on_get_property(
        self,
        _conn: Gio.DBusConnection,
        _sender: str,
        _obj_path: str,
        _iface: str,
        prop_name: str,
    ) -> GLib.Variant | None:
        if prop_name == "Category":
            return GLib.Variant("s", "SystemServices")
        if prop_name == "Id":
            return GLib.Variant("s", "aero7-taskmgr")
        if prop_name == "Title":
            return GLib.Variant("s", self._title)
        if prop_name == "Status":
            return GLib.Variant("s", "Active" if self._active else "Passive")
        if prop_name == "IconName":
            return GLib.Variant("s", "" if self._icon_pixmap is not None else "utilities-system-monitor")
        if prop_name == "IconPixmap":
            pix_list = [self._icon_pixmap] if self._icon_pixmap is not None else []
            return GLib.Variant("a(iiay)", pix_list)
        if prop_name == "Menu":
            return GLib.Variant("o", _SNI_MENU_PATH)
        if prop_name == "ItemIsMenu":
            return GLib.Variant("b", False)
        if prop_name == "ToolTip":
            pix_list = [self._icon_pixmap] if self._icon_pixmap is not None else []
            icon_name = "" if pix_list else "utilities-system-monitor"
            return GLib.Variant("(sa(iiay)ss)", (icon_name, pix_list, self._title, self._tooltip))
        return None


def _format_menubar_label(text: str, fallback_mnemonic: str) -> str:
    """Ensure a Win32 menu bar label carries an underlined mnemonic (supports _X and CJK (X))."""
    disp, _mn, has_ul = parse_win32_mnemonic(text)
    if has_ul:
        return disp
    idx = text.lower().find(fallback_mnemonic.lower())
    if idx >= 0:
        return f"{text[:idx]}_{text[idx:]}"
    return text

SPEED_INTERVALS_MS = {
    "high": 500,
    "normal": 1000,
    "low": 2000,
    "paused": 0,
}

USERS_POLL_INTERVAL_SEC = 5.0

TAB_ALIASES: dict[str, str] = {
    "processes": "processes",
    "proc": "processes",
    "process": "processes",
    "performance": "performance",
    "perf": "performance",
    "startup": "startup",
    "users": "users",
    "user": "users",
    "details": "details",
    "detail": "details",
    "services": "services",
    "service": "services",
    "svc": "services",
}

PERF_CARD_ALIASES: dict[str, str] = {
    "cpu": "cpu",
    "memory": "memory",
    "mem": "memory",
    "ram": "memory",
    "disk": "disk",
    "network": "network",
    "net": "network",
    "gpu": "gpu",
}


@dataclasses.dataclass(frozen=True)
class TaskMgrCliOptions:
    tab: str | None = None
    compact: bool | None = None
    perf_card: str | None = None


def parse_cli_args(argv: Sequence[str]) -> TaskMgrCliOptions:
    """Parse Task Manager CLI arguments (supports both `--tab X` and `--tab=X`)."""
    tab: str | None = None
    compact: bool | None = None
    perf_card: str | None = None

    args = [str(a) for a in argv]
    idx = 0
    n = len(args)
    while idx < n:
        arg = args[idx]
        if arg in ("--tab", "-t"):
            if idx + 1 < n:
                cand = args[idx + 1].strip().lower()
                resolved = TAB_ALIASES.get(cand)
                if resolved in VALID_TABS:
                    tab = resolved
                idx += 2
                continue
        elif arg.startswith("--tab=") or arg.startswith("-t="):
            cand = arg.split("=", 1)[1].strip().lower()
            resolved = TAB_ALIASES.get(cand)
            if resolved in VALID_TABS:
                tab = resolved
        elif arg in ("--perf-card", "--card"):
            if idx + 1 < n:
                cand = args[idx + 1].strip().lower()
                if cand in PERF_CARD_ALIASES:
                    perf_card = PERF_CARD_ALIASES[cand]
                elif cand.startswith(("disk:", "net:", "gpu:")):
                    perf_card = cand
                idx += 2
                continue
        elif arg.startswith("--perf-card=") or arg.startswith("--card="):
            cand = arg.split("=", 1)[1].strip().lower()
            if cand in PERF_CARD_ALIASES:
                perf_card = PERF_CARD_ALIASES[cand]
            elif cand.startswith(("disk:", "net:", "gpu:")):
                perf_card = cand
        elif arg in ("--compact", "--fewer-details"):
            compact = True
        elif arg in ("--detailed", "--more-details"):
            compact = False
        idx += 1

    if perf_card is not None and tab is None:
        tab = "performance"

    return TaskMgrCliOptions(tab=tab, compact=compact, perf_card=perf_card)


class _Win10ChevronCircle(Gtk.DrawingArea):
    """Mathematically centered 18x18 Win10 footer disclosure chevron circle (^ / v)."""

    def __init__(self, point_up: bool = True) -> None:
        super().__init__()
        self._point_up = bool(point_up)
        self._hovered = False
        self.add_css_class("win10-chevron-circle-canvas")
        self.set_content_width(18)
        self.set_content_height(18)
        self.set_size_request(18, 18)
        self.set_valign(Gtk.Align.CENTER)
        self.set_draw_func(self._on_draw)

    def set_point_up(self, point_up: bool) -> None:
        val = bool(point_up)
        if self._point_up != val:
            self._point_up = val
            self.queue_draw()

    def set_hovered(self, hovered: bool) -> None:
        val = bool(hovered)
        if self._hovered != val:
            self._hovered = val
            self.queue_draw()

    def _on_draw(self, _area, cr, w: int, h: int) -> None:
        cx = w / 2.0
        cy = h / 2.0
        r = max(5.5, min(w, h) / 2.0 - 1.0)
        aa = getattr(cairo, "ANTIALIAS_BEST", cairo.ANTIALIAS_DEFAULT)
        cr.set_antialias(aa)

        # Clean white interior fill
        cr.arc(cx, cy, r, 0.0, math.tau)
        if self._hovered:
            cr.set_source_rgb(0.945, 0.980, 1.0)
        else:
            cr.set_source_rgb(1.0, 1.0, 1.0)
        cr.fill()

        # Crisp 1px outer ring
        cr.arc(cx, cy, r, 0.0, math.tau)
        if self._hovered:
            cr.set_source_rgb(0.0, 0.471, 0.843)  # #0078D7
        else:
            cr.set_source_rgb(0.463, 0.463, 0.463)  # #767676
        cr.set_line_width(1.0)
        cr.stroke()

        # Crisp centered chevron (^ for Fewer details, v for More details)
        if self._hovered:
            cr.set_source_rgb(0.0, 0.471, 0.843)
        else:
            cr.set_source_rgb(0.20, 0.20, 0.20)
        cr.set_line_width(1.25)
        cr.set_line_cap(cairo.LINE_CAP_ROUND)
        cr.set_line_join(cairo.LINE_JOIN_ROUND)
        cr.new_path()
        if self._point_up:
            cr.move_to(cx - 3.3, cy + 1.5)
            cr.line_to(cx, cy - 1.9)
            cr.line_to(cx + 3.3, cy + 1.5)
        else:
            cr.move_to(cx - 3.3, cy - 1.5)
            cr.line_to(cx, cy + 1.9)
            cr.line_to(cx + 3.3, cy - 1.5)
        cr.stroke()


def _zero_dq() -> deque[float]:
    return deque([0.0] * HISTORY_LEN, maxlen=HISTORY_LEN)


def _nice_to_label(nice: int, i18n: I18n) -> str:
    if nice <= -15:
        return i18n.t("ctx.prio.realtime").split(" ")[0]
    if nice <= -8:
        return i18n.t("ctx.prio.high").split(" ")[0]
    if nice <= -2:
        return i18n.t("ctx.prio.above").split(" ")[0]
    if nice <= 2:
        return i18n.t("ctx.prio.normal").split(" ")[0]
    if nice <= 10:
        return i18n.t("ctx.prio.below").split(" ")[0]
    return i18n.t("ctx.prio.low").split(" ")[0]


# ---------------------------------------------------------------------------
# Main Task Manager Window
# ---------------------------------------------------------------------------

class Aero7TaskManagerWindow(Aero7AppWindow):
    def __init__(
        self,
        app: Gtk.Application,
        initial_tab: str | None = None,
        start_compact: bool | None = None,
        initial_perf_card: str | None = None,
    ) -> None:
        self._initializing: bool = True
        self._destroyed: bool = False
        self._prefs: TaskMgrPrefs = load_prefs()
        self._prefs_save_id: int = 0
        self._warmup_id: int = 0

        self._saved_size: tuple[int, int] = (self._prefs.window_width, self._prefs.window_height)
        self._is_maximized: bool = self._prefs.maximized
        super().__init__(
            app,
            title="Task Manager",
            icon_name="utilities-system-monitor",
            width=self._saved_size[0],
            height=self._saved_size[1],
            extra_css=Path(__file__).resolve().parent / "taskmgr.css",
            custom_titlebar=True,
            custom_client=True,
            window_css_class="aero7-taskmgr-window",
            add_default_window_class=False,
            dwm_window_flags=(DWM_FLAG_ALWAYS_ON_TOP if self._prefs.always_on_top else 0),
        )
        self.set_size_request(560, 400)

        if self.gsettings is None:
            self.gsettings = load_aero7_gsettings()
        self.i18n = I18n(self.gsettings)
        self.connect_gsettings_signal("changed::theme-language", self._on_lang_changed)

        self._telemetry_executor = ThreadPoolExecutor(
            max_workers=1,
            thread_name_prefix="aero7-tm-telemetry",
        )
        self._sample_inflight: bool = False
        self._sample_pending_force: bool = False
        self._startup_req_seq: int = 0
        self._desktop_index_seq: int = 0
        self.telemetry = backend.SystemTelemetry(lang=self.i18n.lang, defer_desktop_index=True)

        # UI State (CLI flags override persisted prefs; default_tab overrides last active_tab)
        self.default_tab: str = self._prefs.default_tab if self._prefs.default_tab in VALID_TABS else ""
        if initial_tab and initial_tab in VALID_TABS:
            self.active_tab: str = initial_tab
        elif self.default_tab in VALID_TABS:
            self.active_tab = self.default_tab
        else:
            self.active_tab = self._prefs.active_tab if self._prefs.active_tab in VALID_TABS else "processes"

        if start_compact is not None:
            self.compact_mode: bool = start_compact
        elif initial_tab and initial_tab in VALID_TABS:
            self.compact_mode = False
        else:
            self.compact_mode = self._prefs.compact_mode

        self._initial_perf_card: str | None = initial_perf_card

        self.summary_view: bool = False
        self.update_speed: str = self._prefs.update_speed
        self.always_on_top: bool = self._prefs.always_on_top
        self.group_by_type: bool = self._prefs.group_by_type
        self.mem_as_percent: bool = self._prefs.mem_as_percent
        self.disk_as_percent: bool = self._prefs.disk_as_percent
        self.net_as_percent: bool = self._prefs.net_as_percent
        self.minimize_on_use: bool = self._prefs.minimize_on_use
        self.hide_when_minimized: bool = self._prefs.hide_when_minimized
        self.cpu_logical_view: bool = self._prefs.cpu_logical_view
        self.cpu_show_kernel: bool = self._prefs.cpu_show_kernel
        self._ctrl_paused: bool = False
        self._filter_text: str = ""
        self._expanded_groups: set[str] = set()
        self._expanded_users: set[str] = set()
        self._active_popover: Win32MenuPopover | None = None
        self._active_menu_btn: Gtk.Button | None = None

        # Wayland D-Bus ShellBridge & Hide-When-Minimized Tray State
        self._session_bus: Gio.DBusConnection | None = None
        self._watched_surface: Any = None
        self._surface_state_sig_id: int = 0
        self._last_minimized_state: bool = False
        self._hidden_to_tray: bool = False
        self._tray_hold_active: bool = False
        self._always_on_top_retry_id: int = 0
        self._menubar_ctrl: Win32MenuBarController | None = None
        self._sni_tray = _TaskMgrSniTray(
            self._get_session_bus,
            self._restore_from_tray,
            on_toggle_always_on_top=self._toggle_always_on_top_from_tray,
            on_close=self.close,
            on_context_menu=self._on_tray_context_menu,
            menu_state_getter=self._get_tray_menu_state,
        )

        # Telemetry & Ring Buffers
        self._tick_count: int = 0
        self._timer_id: int = 0
        self._snapshot: backend.TelemetrySnapshot | None = None
        self._startup_items: list[backend.StartupItem] = []
        self._service_items: list[backend.ServiceItem] = []
        self._user_sessions: list[backend.UserSessionItem] = []
        self._services_loaded: bool = False
        self._startup_loaded: bool = False
        self._users_loaded: bool = False
        self._users_loading: bool = False
        self._users_last_poll: float = 0.0

        self.cpu_hist: deque[float] = _zero_dq()
        self.cpu_kern_hist: deque[float] = _zero_dq()
        self.core_hist: list[deque[float]] = []
        self.core_kern_hist: list[deque[float]] = []
        self.mem_hist: deque[float] = _zero_dq()
        self.disk_hist: dict[str, tuple[deque[float], deque[float], deque[float]]] = {}
        self.net_hist: dict[str, tuple[deque[float], deque[float]]] = {}
        # gpu_hist: (3d, copy, decode, encode, vram_gb, shared_gb)
        self.gpu_hist: dict[int, tuple[deque[float], deque[float], deque[float], deque[float], deque[float], deque[float]]] = {}

        # Performance sidebar state
        self._selected_perf_key: str = self._prefs.selected_perf_key or "cpu"
        self._perf_cards: dict[str, dict[str, Any]] = {}
        self._perf_sidebar_keys: list[str] = []

        # Sorting states per tab
        self._proc_sort = ("cpu", False)
        self._startup_sort = ("name", True)
        self._users_sort = ("user", True)
        self._details_sort = ("cpu", False)
        self._services_sort = ("name", True)

        self._build_ui()
        self._apply_saved_column_visibility()
        self._apply_saved_column_widths()
        self._install_shortcuts()
        self._apply_language()
        self._switch_tab(self.active_tab, persist=False)
        if self.compact_mode:
            self._apply_compact_mode(True, persist=False)
        elif self._is_maximized:
            GLib.idle_add(self._restore_maximized_idle)

        if self.always_on_top:
            GLib.idle_add(self._apply_always_on_top_idle)

        # Track window geometry, maximize state, Wayland surface state & active-focus sync
        self.connect("realize", self._on_window_realized)
        self.connect("map", self._on_window_mapped)
        self.connect("notify::default-width", self._on_window_geometry_changed)
        self.connect("notify::default-height", self._on_window_geometry_changed)
        self.connect("notify::maximized", self._on_window_maximized_changed)
        self.connect("notify::is-active", self._on_window_active_changed)
        self.connect("close-request", self._on_close_request)
        self.connect("destroy", self._on_destroy_cleanup)
        self._on_window_active_changed()

        self._initializing = False

        # Async desktop-index warm + initial sample + warm-up second tick so CPU deltas appear fast
        self._reload_desktop_index_async(self.i18n.lang, set_lang=False)
        self._sample_and_render()
        self._warmup_id = GLib.timeout_add(350, self._warmup_tick)
        self._restart_timer()

    def _t(self, key: str, **kwargs: Any) -> str:
        if key in _EXTRA_STRINGS["en"]:
            lang = self.i18n.lang
            table = _EXTRA_STRINGS.get(lang, _EXTRA_STRINGS["en"])
            val = table.get(key)
            if val is None and lang == "zh-TW":
                val = _EXTRA_STRINGS["zh-CN"].get(key)
            if val is None:
                val = _EXTRA_STRINGS["en"][key]
            if kwargs:
                try:
                    return val.format(**kwargs)
                except Exception:
                    return val
            return val
        return self.i18n.t(key, **kwargs)

    # -----------------------------------------------------------------------
    # Preference Persistence (Atomic ~/.config/aero7-taskmgr/prefs.json)
    # -----------------------------------------------------------------------

    def _table_registry(self) -> dict[str, Win10Table]:
        return {
            "processes": self.proc_table,
            "startup": self.startup_table,
            "users": self.users_table,
            "details": self.details_table,
            "services": self.services_table,
        }

    def _apply_saved_column_visibility(self) -> None:
        if not self._prefs.column_visibility:
            return
        for name, tbl in self._table_registry().items():
            vis = self._prefs.column_visibility.get(name)
            if vis:
                tbl.apply_column_visibility(vis)

    def _apply_saved_column_widths(self) -> None:
        if not self._prefs.column_widths:
            return
        for name, tbl in self._table_registry().items():
            widths = self._prefs.column_widths.get(name)
            if widths:
                tbl.apply_column_widths(widths)

    def _capture_prefs(self) -> TaskMgrPrefs:
        col_widths = {name: tbl.get_column_widths() for name, tbl in self._table_registry().items()}
        col_vis = {name: tbl.get_column_visibility() for name, tbl in self._table_registry().items()}
        w, h = self._saved_size
        if not self.is_maximized() and not self.compact_mode and not self.summary_view:
            cw, ch = self.get_width(), self.get_height()
            if cw >= 460 and ch >= 320:
                w, h = cw, ch
                self._saved_size = (w, h)
        return TaskMgrPrefs(
            window_width=w,
            window_height=h,
            maximized=bool(self._is_maximized if self.compact_mode or self.summary_view else self.is_maximized()),
            compact_mode=bool(self.compact_mode),
            active_tab=self.active_tab if self.active_tab in VALID_TABS else "processes",
            default_tab=self.default_tab if self.default_tab in VALID_TABS else "",
            column_widths=col_widths,
            column_visibility=col_vis,
            update_speed=self.update_speed,
            always_on_top=bool(self.always_on_top),
            minimize_on_use=bool(self.minimize_on_use),
            hide_when_minimized=bool(self.hide_when_minimized),
            cpu_show_kernel=bool(self.cpu_show_kernel),
            cpu_logical_view=bool(self.cpu_logical_view),
            group_by_type=bool(self.group_by_type),
            mem_as_percent=bool(self.mem_as_percent),
            disk_as_percent=bool(self.disk_as_percent),
            net_as_percent=bool(self.net_as_percent),
            selected_perf_key=self._selected_perf_key,
        )

    def _schedule_save_prefs(self) -> None:
        if self._initializing:
            return
        if self._prefs_save_id:
            GLib.Source.remove(self._prefs_save_id)
            self._prefs_save_id = 0
        self._prefs_save_id = GLib.timeout_add(300, self._flush_prefs_timer)

    def _flush_prefs_timer(self) -> bool:
        self._prefs_save_id = 0
        if self._destroyed:
            return False
        self._save_prefs_now()
        return False

    def _save_prefs_now(self) -> None:
        if self._prefs_save_id:
            GLib.Source.remove(self._prefs_save_id)
            self._prefs_save_id = 0
        if self._destroyed:
            return
        self._prefs = self._capture_prefs()
        save_prefs(self._prefs)

    def _restore_maximized_idle(self) -> bool:
        if self._destroyed:
            return False
        if not self.compact_mode and not self.summary_view:
            self.maximize()
        return False

    def _get_session_bus(self) -> Gio.DBusConnection | None:
        if self._session_bus is not None and not self._session_bus.is_closed():
            return self._session_bus
        app = self.get_application()
        if app is not None:
            try:
                conn = app.get_dbus_connection()
                if conn is not None and not conn.is_closed():
                    self._session_bus = conn
                    return conn
            except Exception:
                pass
        try:
            self._session_bus = Gio.bus_get_sync(Gio.BusType.SESSION, None)
            return self._session_bus
        except Exception:
            return None

    def _call_shell_bridge(
        self,
        method: str,
        variant_sig: str,
        args: tuple[Any, ...],
        on_result: Callable[[Any], None] | None = None,
    ) -> None:
        """Invoke org.aero7.ShellBridge asynchronously via session D-Bus without blocking UI."""
        conn = self._get_session_bus()
        if conn is None:
            if on_result:
                GLib.idle_add(lambda: (on_result(None), False)[1])
            return

        def _done(c: Gio.DBusConnection, res: Gio.AsyncResult) -> None:
            val: Any = None
            try:
                reply = c.call_finish(res)
                if reply is not None:
                    unpacked = reply.unpack()
                    val = unpacked[0] if isinstance(unpacked, tuple) and len(unpacked) == 1 else unpacked
            except Exception:
                val = None
            if on_result and not self._destroyed:
                on_result(val)

        try:
            conn.call(
                SHELL_BRIDGE_BUS,
                SHELL_BRIDGE_PATH,
                SHELL_BRIDGE_IFACE,
                method,
                GLib.Variant(variant_sig, args),
                None,
                Gio.DBusCallFlags.NONE,
                1500,
                None,
                _done,
            )
        except Exception:
            if on_result:
                GLib.idle_add(lambda: (on_result(None), False)[1])

    def _apply_always_on_top_idle(self) -> bool:
        self._always_on_top_retry_id = 0
        if self._destroyed:
            return False
        self._apply_always_on_top()
        return False

    def _apply_always_on_top(self) -> None:
        """Apply Always on top via aero_dwm_v1 on aero7-dwm, or GNOME ShellBridge + X11 wmctrl fallback."""
        dwm_updated = self.set_dwm_window_flags(always_on_top=bool(self.always_on_top))
        if dwm_updated and self.is_dwm_native_glass_active():
            return
        self._call_shell_bridge("SetWindowAbove", "(sb)", (APP_ID, bool(self.always_on_top)))
        try:
            surf = self.get_surface()
            if surf is not None and hasattr(surf, "get_xid"):
                xid = surf.get_xid()
                wmctrl = shutil.which("wmctrl")
                if xid and wmctrl:
                    action = "add" if self.always_on_top else "remove"
                    subprocess.Popen(
                        [wmctrl, "-i", "-r", hex(xid), "-b", f"{action},above"],
                        stdout=subprocess.DEVNULL,
                        stderr=subprocess.DEVNULL,
                    )
        except Exception:
            pass

    def _disconnect_surface_watch(self) -> None:
        if self._watched_surface is not None and self._surface_state_sig_id:
            try:
                self._watched_surface.disconnect(self._surface_state_sig_id)
            except Exception:
                pass
        self._watched_surface = None
        self._surface_state_sig_id = 0

    def _on_window_realized(self, *_args: Any) -> None:
        surf = self.get_surface()
        if surf is None or surf is self._watched_surface:
            return
        self._disconnect_surface_watch()
        self._watched_surface = surf
        try:
            if hasattr(surf, "get_state"):
                self._last_minimized_state = bool(surf.get_state() & Gdk.ToplevelState.MINIMIZED)
            self._surface_state_sig_id = surf.connect("notify::state", self._on_surface_state_changed)
        except Exception:
            self._surface_state_sig_id = 0

    def _on_window_mapped(self, *_args: Any) -> None:
        self._on_window_realized()
        if self.always_on_top and not self._destroyed:
            if self._always_on_top_retry_id:
                try:
                    GLib.Source.remove(self._always_on_top_retry_id)
                except Exception:
                    pass
            self._always_on_top_retry_id = GLib.timeout_add(120, self._apply_always_on_top_idle)

    def _on_surface_state_changed(self, surf: Any, _pspec: Any) -> None:
        if self._destroyed or not hasattr(surf, "get_state"):
            return
        try:
            is_min = bool(surf.get_state() & Gdk.ToplevelState.MINIMIZED)
        except Exception:
            return
        was_min = self._last_minimized_state
        self._last_minimized_state = is_min
        if is_min and not was_min and self.hide_when_minimized and not self._hidden_to_tray:
            GLib.idle_add(self._hide_to_tray)
        elif not is_min and was_min and self._hidden_to_tray:
            self._restore_from_tray()

    def _tray_tooltip_text(self) -> str:
        if self._snapshot is not None:
            return self._t(
                "tray.tooltip",
                cpu=f"{self._snapshot.cpu.total_pct:.0f}",
                mem=f"{self._snapshot.memory.in_use_pct:.0f}",
            )
        return self._t("app.title")

    def _get_tray_menu_state(self) -> dict[str, Any]:
        return {
            "restore_label": self._t("tray.restore"),
            "always_on_top_label": self._t("menu.opt.ontop"),
            "close_label": self._t("tray.close"),
            "always_on_top": bool(self.always_on_top),
        }

    def _toggle_always_on_top_from_tray(self) -> None:
        if self._destroyed:
            return
        self.always_on_top = not self.always_on_top
        self._apply_always_on_top()
        self._schedule_save_prefs()
        self._sni_tray.notify_menu_changed()

    def _on_tray_context_menu(self, _x: int, _y: int) -> None:
        """Fallback handler for SNI hosts that invoke ContextMenu(x, y) instead of DBusMenu."""
        if self._destroyed:
            return
        if self._hidden_to_tray:
            self._restore_from_tray()
        anchor = getattr(self, "title_icon", None) or self.menubar
        pop = self._make_win32_menu(anchor, min_width=190)
        pop.add_item(
            self._t("tray.restore"),
            self._defer_action(self._restore_from_tray),
            bold=True,
        )
        pop.add_item(
            self._t("menu.opt.ontop"),
            self._defer_action(self._toggle_always_on_top_from_tray),
            checked=bool(self.always_on_top),
        )
        pop.add_separator()
        pop.add_item(
            self._t("tray.close"),
            self._defer_action(self.close),
        )
        pop.popup()

    def _hide_to_tray(self) -> bool:
        if self._destroyed or not self.hide_when_minimized or self._hidden_to_tray:
            return False
        self._hidden_to_tray = True
        self._close_active_popover()
        app = self.get_application()
        if app is not None and not self._tray_hold_active:
            try:
                app.hold()
                self._tray_hold_active = True
            except Exception:
                pass
        cpu_now = float(self._snapshot.cpu.total_pct) if self._snapshot is not None else 0.0
        self._sni_tray.show(self._t("app.title"), self._tray_tooltip_text(), cpu_pct=cpu_now)
        self.set_dwm_window_flags(skip_taskbar=True)
        if not self.is_dwm_native_glass_active():
            self._call_shell_bridge("SetWindowSkipTaskbar", "(sb)", (APP_ID, True))
        try:
            self.set_visible(False)
        except Exception:
            pass
        return False

    def _restore_from_tray(self) -> None:
        if self._destroyed:
            return
        was_hidden = self._hidden_to_tray
        self._hidden_to_tray = False
        self._last_minimized_state = False
        self._sni_tray.hide()
        try:
            self.set_visible(True)
        except Exception:
            pass
        try:
            if hasattr(self, "unminimize"):
                self.unminimize()
        except Exception:
            pass
        self.present()
        self.set_dwm_window_flags(skip_taskbar=False, always_on_top=bool(self.always_on_top))
        if not self.is_dwm_native_glass_active():
            self._call_shell_bridge("SetWindowSkipTaskbar", "(sb)", (APP_ID, False))
        if self.always_on_top:
            if self._always_on_top_retry_id:
                try:
                    GLib.Source.remove(self._always_on_top_retry_id)
                except Exception:
                    pass
            self._always_on_top_retry_id = GLib.timeout_add(140, self._apply_always_on_top_idle)
        if self._tray_hold_active:
            app = self.get_application()
            if app is not None:
                try:
                    app.release()
                except Exception:
                    pass
            self._tray_hold_active = False
        if was_hidden and self._snapshot is not None:
            if self.compact_mode:
                self._render_compact_apps()
            elif self.active_tab == "performance":
                self._render_performance(self._snapshot)
            else:
                self._render_active_tables()

    def _on_window_geometry_changed(self, *_args: Any) -> None:
        if self._initializing or self.is_maximized() or self.compact_mode or self.summary_view:
            return
        w, h = self.get_width(), self.get_height()
        if w >= 460 and h >= 320:
            self._saved_size = (w, h)
            self._schedule_save_prefs()

    def _on_window_maximized_changed(self, *_args: Any) -> None:
        if self._initializing:
            return
        if not self.compact_mode and not self.summary_view:
            self._is_maximized = bool(self.is_maximized())
            self._schedule_save_prefs()

    def _on_window_active_changed(self, *_args: Any) -> None:
        active = bool(self.is_active())
        if active:
            self.remove_css_class("aero7-tm-inactive")
        else:
            self.add_css_class("aero7-tm-inactive")
        if hasattr(self, "tabstrip") and hasattr(self.tabstrip, "set_window_active"):
            self.tabstrip.set_window_active(active)
        if hasattr(self, "proc_table"):
            for tbl in self._table_registry().values():
                if hasattr(tbl, "set_window_active"):
                    tbl.set_window_active(active)
        if not active and self._ctrl_paused:
            self._ctrl_paused = False
            self._sync_paused_badge()

    # -----------------------------------------------------------------------
    # UI Construction (Aero7 Glass Outer Frame + 1:1 Win10 Interior)
    # -----------------------------------------------------------------------

    def _build_ui(self) -> None:
        # 1. Translucent Aero7 Crystal Glass Titlebar (30px + flush-top Win7 caption capsule)
        self.titlebar_overlay = Gtk.Overlay()
        self.titlebar_overlay.add_css_class("aero7-tm-titlebar")

        self.titlebar_handle = Gtk.WindowHandle()
        self.titlebar_handle.set_hexpand(True)
        self.titlebar_handle.set_vexpand(True)
        self._titlebar_rclick = Gtk.GestureClick()
        self._titlebar_rclick.set_button(3)
        if hasattr(Gtk, "PropagationPhase"):
            self._titlebar_rclick.set_propagation_phase(Gtk.PropagationPhase.CAPTURE)
        self._titlebar_rclick.connect("pressed", self._on_titlebar_right_clicked)
        self.titlebar_handle.add_controller(self._titlebar_rclick)
        self.titlebar_overlay.set_child(self.titlebar_handle)

        title_left = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=0)
        title_left.add_css_class("aero7-tm-title-left")
        title_left.set_valign(Gtk.Align.CENTER)
        title_left.set_halign(Gtk.Align.START)

        self.title_icon = make_color_icon("utilities-system-monitor", 20, "aero7-tm-title-icon")
        self._title_icon_click = Gtk.GestureClick()
        self._title_icon_click.set_button(0)
        if hasattr(Gtk, "PropagationPhase"):
            self._title_icon_click.set_propagation_phase(Gtk.PropagationPhase.CAPTURE)
        self._title_icon_click.connect("pressed", self._on_title_icon_pressed)
        self.title_icon.add_controller(self._title_icon_click)
        title_left.append(self.title_icon)

        self.title_label = Gtk.Label(label=self._t("app.title"))
        self.title_label.add_css_class("aero7-tm-title-label")
        title_left.append(self.title_label)
        self.titlebar_handle.set_child(title_left)

        caption_wrap = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL)
        caption_wrap.add_css_class("aero7-caption-wrap")
        caption_wrap.set_halign(Gtk.Align.END)
        caption_wrap.set_valign(Gtk.Align.START)
        caption_wrap.append(Gtk.WindowControls(side=Gtk.PackType.END))
        self.titlebar_overlay.add_overlay(caption_wrap)

        self.set_titlebar(self.titlebar_overlay)

        # 2. Etched Double-Bevel Solid Opaque Win10 Client Interior
        self.client_frame = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=0)
        self.client_frame.add_css_class("aero7-tm-client")
        self.client_frame.set_hexpand(True)
        self.client_frame.set_vexpand(True)
        self.set_child(self.client_frame)

        # 2a. Classic Win10 Menu Bar (File / Options / View via shared Win32MenuBarController + UISF_HIDEACCEL)
        self.menubar = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=0)
        self.menubar.add_css_class("win10-menubar")
        file_raw = _format_menubar_label(self._t("menu.file"), "f")
        opt_raw = _format_menubar_label(self._t("menu.options"), "o")
        view_raw = _format_menubar_label(self._t("menu.view"), "v")
        self.btn_menu_file = Gtk.Button()
        self.btn_menu_opt = Gtk.Button()
        self.btn_menu_view = Gtk.Button()

        menu_specs = [
            (self.btn_menu_file, self._open_file_menu, file_raw),
            (self.btn_menu_opt, self._open_options_menu, opt_raw),
            (self.btn_menu_view, self._open_view_menu, view_raw),
        ]
        self._menubar_specs = [(b, fn) for b, fn, _raw in menu_specs]
        self._menubar_ctrl = Win32MenuBarController(menubar=self.menubar, window=self)
        uistate = getattr(self, "uistate_mnemonics", None)
        for btn, handler, raw_lbl in menu_specs:
            if uistate is not None and hasattr(uistate, "register_button"):
                uistate.register_button(btn, raw_lbl)
            else:
                btn.set_label(raw_lbl)
                btn.set_use_underline(True)
            btn.add_css_class("flat")
            btn.add_css_class("win10-menu-btn")
            self.menubar.append(btn)
            self._menubar_ctrl.register(
                btn,
                factory=lambda b, fn=handler: fn(b, _auto_popup=False),
                underline_text=raw_lbl,
            )
        self.client_frame.append(self.menubar)

        # 2b. Pixel-Exact Cairo Win10 6-Tab Strip (SysTabControl32 1:1 visual replica)
        self.tabstrip = Win10TabStrip(
            [
                ("processes", self._t("tab.processes")),
                ("performance", self._t("tab.performance")),
                ("startup", self._t("tab.startup")),
                ("users", self._t("tab.users")),
                ("details", self._t("tab.details")),
                ("services", self._t("tab.services")),
            ],
            active_id=self.active_tab,
            on_change=self._switch_tab,
        )
        self.client_frame.append(self.tabstrip)

        # 2c. Collapsible Filter Bar (Ctrl+F, hidden by default for pure 1:1 look)
        self.filter_bar = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=6)
        self.filter_bar.add_css_class("win10-filter-bar")
        self.filter_bar.set_visible(False)
        self.filter_entry = Gtk.Entry()
        self.filter_entry.add_css_class("win10-filter-entry")
        self.filter_entry.set_hexpand(True)
        self.filter_entry.set_placeholder_text(self._t("filter.placeholder"))
        self.filter_entry.connect("changed", self._on_filter_changed)
        btn_close_f = Gtk.Button(label="✕")
        btn_close_f.add_css_class("flat")
        btn_close_f.add_css_class("win10-filter-close")
        btn_close_f.connect("clicked", lambda _b: self._toggle_filter_bar(False))
        self.filter_bar.append(self.filter_entry)
        self.filter_bar.append(btn_close_f)
        self.client_frame.append(self.filter_bar)

        # 2d. Main Content Stack (Compact Mode + 6 Detailed Tabs)
        self.main_stack = Gtk.Stack()
        self.main_stack.set_hexpand(True)
        self.main_stack.set_vexpand(True)
        self.main_stack.set_transition_type(Gtk.StackTransitionType.NONE)
        self.client_frame.append(self.main_stack)

        self._build_compact_page()
        self._build_processes_page()
        self._build_performance_page()
        self._build_startup_page()
        self._build_users_page()
        self._build_details_page()
        self._build_services_page()

        # 2e. Classic Win10 Bottom Action Footer Bar (40px)
        self.footer = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
        self.footer.add_css_class("win10-footer")

        self.btn_details_toggle = Gtk.Button()
        self.btn_details_toggle.add_css_class("flat")
        self.btn_details_toggle.add_css_class("win10-details-toggle")
        self.btn_details_toggle.set_valign(Gtk.Align.CENTER)
        tog_box = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=6)
        tog_box.set_valign(Gtk.Align.CENTER)
        self.chev_icon = _Win10ChevronCircle(point_up=True)
        self.lbl_details_toggle = Gtk.Label(label=self._t("footer.fewer"))
        self.lbl_details_toggle.set_valign(Gtk.Align.CENTER)
        tog_box.append(self.chev_icon)
        tog_box.append(self.lbl_details_toggle)
        self.btn_details_toggle.set_child(tog_box)
        tog_mot = Gtk.EventControllerMotion()
        tog_mot.connect("enter", lambda *_a: self.chev_icon.set_hovered(True))
        tog_mot.connect("leave", lambda *_a: self.chev_icon.set_hovered(False))
        self.btn_details_toggle.add_controller(tog_mot)
        self.btn_details_toggle.connect("clicked", lambda _b: self._apply_compact_mode(not self.compact_mode))
        self.footer.append(self.btn_details_toggle)

        self.lbl_paused = Gtk.Label(label="")
        self.lbl_paused.add_css_class("win10-paused-badge")
        self.lbl_paused.set_hexpand(True)
        self.lbl_paused.set_halign(Gtk.Align.CENTER)
        self.lbl_paused.set_valign(Gtk.Align.CENTER)
        self.footer.append(self.lbl_paused)

        self.btn_secondary_action = Gtk.Button(label=self._t("footer.disconnect"))
        self.btn_secondary_action.add_css_class("win10-action-btn")
        self.btn_secondary_action.set_valign(Gtk.Align.CENTER)
        self.btn_secondary_action.set_visible(False)
        self.btn_secondary_action.set_sensitive(False)
        self.btn_secondary_action.connect("clicked", self._on_secondary_action_clicked)
        self.footer.append(self.btn_secondary_action)

        self.btn_primary_action = Gtk.Button(label=self._t("footer.end_task"))
        self.btn_primary_action.add_css_class("win10-action-btn")
        self.btn_primary_action.set_valign(Gtk.Align.CENTER)
        self.btn_primary_action.set_sensitive(False)
        self.btn_primary_action.connect("clicked", self._on_primary_action_clicked)
        self.footer.append(self.btn_primary_action)

        self.client_frame.append(self.footer)

    # -----------------------------------------------------------------------
    # Page 0: Compact Mode ("Fewer details")
    # -----------------------------------------------------------------------

    def _build_compact_page(self) -> None:
        sc = Gtk.ScrolledWindow()
        sc.set_policy(Gtk.PolicyType.NEVER, Gtk.PolicyType.AUTOMATIC)
        sc.set_hexpand(True)
        sc.set_vexpand(True)

        self.compact_list = Gtk.ListBox()
        self.compact_list.add_css_class("win10-compact-list")
        self.compact_list.set_selection_mode(Gtk.SelectionMode.SINGLE)
        self.compact_list.connect("row-selected", lambda *_a: self._sync_footer_action())
        ckey = Gtk.EventControllerKey()
        ckey.connect("key-pressed", self._on_compact_key_pressed)
        self.compact_list.add_controller(ckey)
        sc.set_child(self.compact_list)
        self._compact_row_groups: dict[Gtk.ListBoxRow, backend.ProcessGroup] = {}
        self._compact_rows_by_key: dict[str, tuple[Gtk.ListBoxRow, Gtk.Image, Gtk.Label, str, str]] = {}
        self._compact_row_order: list[str] = []
        self._compact_empty_row: Gtk.ListBoxRow | None = None
        self._compact_empty_lbl: Gtk.Label | None = None
        self.main_stack.add_named(sc, "compact")

    def _on_compact_key_pressed(self, _ctrl, keyval: int, _keycode: int, state: Gdk.ModifierType) -> bool:
        lrow = self.compact_list.get_selected_row()
        grp = self._compact_row_groups.get(lrow) if lrow is not None else None
        if grp is None:
            return False
        if keyval == Gdk.KEY_Delete:
            self._kill_group(grp, force=False)
            return True
        if keyval == Gdk.KEY_Menu or (keyval == Gdk.KEY_F10 and bool(state & Gdk.ModifierType.SHIFT_MASK)):
            lead = grp.children[0] if grp.children else None
            pop = self._make_win32_menu(lrow, min_width=204)
            if lead:
                pop.add_item(
                    self._t("ctx.switch_to"),
                    self._defer_action(lambda p=lead, nm=grp.display_name: self._switch_to_process(p, nm)),
                    bold=True,
                )
            pop.add_item(self._t("ctx.end_task"), self._defer_action(lambda g=grp: self._kill_group(g, force=False)))
            if lead:
                pop.add_item(self._t("ctx.restart_proc"), self._defer_action(lambda g=grp: self._restart_process(g)))
                pop.add_separator()
                pop.add_item(self._t("ctx.goto_details"), self._defer_action(lambda pid=lead.pid: self._goto_details_pid(pid)))
                pop.add_item(
                    self._t("ctx.search_online"),
                    self._defer_action(lambda nm=grp.display_name, cm=lead.comm: self._search_online(nm, cm)),
                )
            pop.popup()
            pop.focus_first_item()
            return True
        return False

    # -----------------------------------------------------------------------
    # Page 1: Processes Tab (1:1 Win10 Heatmap & Collapsible 3-Tier Tree)
    # -----------------------------------------------------------------------

    def _build_processes_page(self) -> None:
        self.proc_cols = [
            ColumnDef("name", self._t("col.name"), 252, min_width=120, align="left", is_heatmap=False, visible=True, locked=True),
            ColumnDef("pid", self._t("col.pid"), 58, min_width=46, align="right", is_heatmap=False, visible=False),
            ColumnDef("type", self._t("col.type"), 118, min_width=76, align="left", is_heatmap=False, visible=False),
            ColumnDef("status", self._t("col.status"), 66, min_width=48, align="left", is_heatmap=False, visible=True),
            ColumnDef("cpu", self._t("col.cpu"), 64, min_width=54, align="right", is_heatmap=True, header_metric="0%", visible=True),
            ColumnDef("memory", self._t("col.memory"), 76, min_width=60, align="right", is_heatmap=True, header_metric="0%", visible=True),
            ColumnDef("disk", self._t("col.disk"), 70, min_width=56, align="right", is_heatmap=True, header_metric="0%", visible=True),
            ColumnDef("network", self._t("col.network"), 70, min_width=56, align="right", is_heatmap=True, header_metric="0%", visible=True),
            ColumnDef("gpu", self._t("col.gpu"), 58, min_width=48, align="right", is_heatmap=True, header_metric="0%", visible=True),
            ColumnDef("cmdline", self._t("col.cmdline"), 220, min_width=100, align="left", is_heatmap=False, visible=False),
        ]
        self.proc_table = Win10Table(
            self.proc_cols,
            two_line_header=True,
            on_sort=self._on_proc_sort,
            on_select=lambda _r: self._sync_footer_action(),
            on_toggle_expand=self._on_proc_toggle_expand,
            on_context_menu=self._on_proc_context_menu,
            on_delete_key=lambda r: self._kill_from_row(r, force=False),
            on_col_resize=self._schedule_save_prefs,
            on_header_context_menu=lambda w, x, y: self._on_table_header_context_menu("processes", w, x, y),
        )
        self.proc_table.set_sort("cpu", False)
        self.main_stack.add_named(self.proc_table, "processes")

    # -----------------------------------------------------------------------
    # Page 2: Performance Tab (Sidebar Sparklines + Live Cairo Detail Views)
    # -----------------------------------------------------------------------

    def _make_footer_link_button(
        self,
        icon_name: str,
        label_text: str,
        on_click: Callable[[], None],
    ) -> tuple[Gtk.Button, Gtk.Label]:
        btn = Gtk.Button()
        btn.add_css_class("flat")
        btn.add_css_class("win10-details-toggle")
        btn.set_halign(Gtk.Align.START)
        btn.set_valign(Gtk.Align.CENTER)
        inner = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=6)
        inner.set_valign(Gtk.Align.CENTER)
        inner.append(make_color_icon(icon_name, 16, "aero7-app-icon"))
        lbl = Gtk.Label()
        lbl.set_markup(f'<span foreground="#0066cc">{GLib.markup_escape_text(label_text)}</span>')
        lbl.set_valign(Gtk.Align.CENTER)
        inner.append(lbl)
        btn.set_child(inner)
        btn.connect("clicked", lambda _b: on_click())
        return btn, lbl

    def _build_performance_page(self) -> None:
        self.perf_page = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=0)
        self.perf_page.add_css_class("win10-perf-root")
        self.perf_page.set_hexpand(True)
        self.perf_page.set_vexpand(True)

        self.perf_root = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=0)
        self.perf_root.add_css_class("win10-perf-root")
        self.perf_root.set_hexpand(True)
        self.perf_root.set_vexpand(True)

        # Left Sparkline Sidebar
        self.perf_sidebar_scroll = Gtk.ScrolledWindow()
        self.perf_sidebar_scroll.add_css_class("win10-perf-sidebar-scroll")
        self.perf_sidebar_scroll.set_policy(Gtk.PolicyType.NEVER, Gtk.PolicyType.AUTOMATIC)
        self.perf_sidebar_scroll.set_size_request(228, -1)

        self.perf_sidebar = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=2)
        self.perf_sidebar.add_css_class("win10-perf-sidebar")
        self.perf_sidebar_scroll.set_child(self.perf_sidebar)
        self.perf_root.append(self.perf_sidebar_scroll)

        # Right Detail Stack (cpu, memory, disk, network, gpu)
        self.perf_detail_stack = Gtk.Stack()
        self.perf_detail_stack.set_hexpand(True)
        self.perf_detail_stack.set_vexpand(True)
        self.perf_detail_stack.set_transition_type(Gtk.StackTransitionType.NONE)
        self.perf_root.append(self.perf_detail_stack)

        self._build_perf_cpu_pane()
        self._build_perf_memory_pane()
        self._build_perf_disk_pane()
        self._build_perf_net_pane()
        self._build_perf_gpu_pane()

        self.perf_page.append(self.perf_root)

        # Authentic Win10 bottom-left "Open Resource Monitor" link strip
        self.perf_link_bar = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=6)
        self.perf_link_bar.set_margin_start(10)
        self.perf_link_bar.set_margin_end(10)
        self.perf_link_bar.set_margin_top(4)
        self.perf_link_bar.set_margin_bottom(6)
        self.btn_open_resmon, self.lbl_open_resmon = self._make_footer_link_button(
            "utilities-system-monitor",
            self._t("footer.open_resmon"),
            self._open_resource_monitor,
        )
        self.perf_link_bar.append(self.btn_open_resmon)
        self.perf_page.append(self.perf_link_bar)

        self.main_stack.add_named(self.perf_page, "performance")

    def _attach_graph_gestures(self, widget: Gtk.Widget, is_cpu: bool = False) -> None:
        click = Gtk.GestureClick()
        click.set_button(0)

        def on_press(g: Gtk.GestureClick, n_press: int, x: float, y: float) -> None:
            btn = g.get_current_button()
            if btn == 1 and n_press == 2:
                self._toggle_summary_view()
            elif btn == 3:
                self._open_perf_graph_context(widget, x, y, is_cpu=is_cpu)

        click.connect("pressed", on_press)
        widget.add_controller(click)

    def _make_perf_header(self) -> tuple[Gtk.Box, Gtk.Label, Gtk.Label]:
        row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=10)
        row.set_margin_bottom(6)
        lbl_title = Gtk.Label(label="")
        lbl_title.add_css_class("win10-perf-big-title")
        lbl_title.set_halign(Gtk.Align.START)
        lbl_title.set_valign(Gtk.Align.END)
        lbl_model = Gtk.Label(label="")
        lbl_model.add_css_class("win10-perf-hw-model")
        lbl_model.set_hexpand(True)
        lbl_model.set_halign(Gtk.Align.END)
        lbl_model.set_valign(Gtk.Align.END)
        lbl_model.set_margin_bottom(3)
        lbl_model.set_ellipsize(Pango.EllipsizeMode.END)
        row.append(lbl_title)
        row.append(lbl_model)
        return row, lbl_title, lbl_model

    def _make_stat_tile(self, title: str, small: bool = False, accent_css: str = "") -> tuple[Gtk.Box, Gtk.Label, Gtk.Label]:
        outer = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=0)
        outer.set_valign(Gtk.Align.START)
        if accent_css:
            bar = Gtk.Box()
            bar.add_css_class(accent_css)
            bar.set_vexpand(True)
            outer.append(bar)
        box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=0)
        lbl_k = Gtk.Label(label=title)
        lbl_k.add_css_class("win10-stat-label")
        lbl_k.set_halign(Gtk.Align.START)
        lbl_v = Gtk.Label(label="—")
        lbl_v.add_css_class("win10-stat-value-sm" if small else "win10-stat-value")
        lbl_v.set_halign(Gtk.Align.START)
        box.append(lbl_k)
        box.append(lbl_v)
        outer.append(box)
        return outer, lbl_k, lbl_v

    def _make_spec_table(self, keys: list[str]) -> tuple[Gtk.Grid, dict[str, tuple[Gtk.Label, Gtk.Label]]]:
        grid = Gtk.Grid()
        grid.add_css_class("win10-spec-grid")
        grid.set_row_spacing(3)
        grid.set_column_spacing(14)
        grid.set_valign(Gtk.Align.START)
        refs: dict[str, tuple[Gtk.Label, Gtk.Label]] = {}
        for r, k in enumerate(keys):
            lk = Gtk.Label(label=self._t(k))
            lk.add_css_class("win10-spec-key")
            lk.set_halign(Gtk.Align.START)
            lv = Gtk.Label(label="—")
            lv.add_css_class("win10-spec-val")
            lv.set_halign(Gtk.Align.START)
            lv.set_ellipsize(Pango.EllipsizeMode.END)
            lv.set_max_width_chars(28)
            grid.attach(lk, 0, r, 1, 1)
            grid.attach(lv, 1, r, 1, 1)
            refs[k] = (lk, lv)
        return grid, refs

    def _build_perf_cpu_pane(self) -> None:
        pane = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=6)
        pane.add_css_class("win10-perf-detail")
        hdr, self.cpu_hdr_title, self.cpu_hdr_model = self._make_perf_header()
        pane.append(hdr)

        self.cpu_graph_stack = Gtk.Stack()
        self.cpu_graph_stack.set_hexpand(True)
        self.cpu_graph_stack.set_vexpand(True)
        self.cpu_graph_stack.set_transition_type(Gtk.StackTransitionType.NONE)

        self.cpu_overall_graph = PerfGraphCanvas("cpu", min_height=210)
        self._attach_graph_gestures(self.cpu_overall_graph, is_cpu=True)
        self.cpu_graph_stack.add_named(self.cpu_overall_graph, "overall")

        self.cpu_cores_graph = MultiCoreGridCanvas()
        self._attach_graph_gestures(self.cpu_cores_graph, is_cpu=True)
        self.cpu_graph_stack.add_named(self.cpu_cores_graph, "logical")

        self.cpu_graph_stack.set_visible_child_name("logical" if self.cpu_logical_view else "overall")
        pane.append(self.cpu_graph_stack)

        # Bottom 2-column CPU stats + hardware specs
        self.cpu_bottom = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=28)
        self.cpu_bottom.set_margin_top(10)
        stats_grid = Gtk.Grid()
        stats_grid.set_row_spacing(10)
        stats_grid.set_column_spacing(22)

        self.cpu_stat_refs: dict[str, tuple[Gtk.Label, Gtk.Label]] = {}
        stat_layout = [
            ("perf.utilization", 0, 0, False),
            ("perf.speed", 1, 0, False),
            ("perf.processes", 0, 1, True),
            ("perf.threads", 1, 1, True),
            ("perf.handles", 2, 1, True),
            ("perf.uptime", 0, 2, True),
        ]
        for key, c, r, sm in stat_layout:
            tile, lk, lv = self._make_stat_tile(self._t(key), small=sm)
            stats_grid.attach(tile, c, r, 2 if key == "perf.uptime" else 1, 1)
            self.cpu_stat_refs[key] = (lk, lv)

        self.cpu_bottom.append(stats_grid)
        spec_grid, self.cpu_spec_refs = self._make_spec_table([
            "perf.base_speed",
            "perf.sockets",
            "perf.cores",
            "perf.logical_procs",
            "perf.virtualization",
            "perf.l1_cache",
            "perf.l2_cache",
            "perf.l3_cache",
        ])
        self.cpu_bottom.append(spec_grid)
        pane.append(self.cpu_bottom)
        self.perf_detail_stack.add_named(pane, "cpu")

    def _build_perf_memory_pane(self) -> None:
        pane = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=6)
        pane.add_css_class("win10-perf-detail")
        hdr, self.mem_hdr_title, self.mem_hdr_model = self._make_perf_header()
        pane.append(hdr)

        self.mem_graph = PerfGraphCanvas("memory", min_height=180)
        self._attach_graph_gestures(self.mem_graph)
        pane.append(self.mem_graph)

        self.mem_comp_bar = MemoryCompositionBar()
        self.mem_comp_bar.set_margin_top(4)
        pane.append(self.mem_comp_bar)

        self.mem_bottom = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=28)
        self.mem_bottom.set_margin_top(8)
        sg = Gtk.Grid()
        sg.set_row_spacing(10)
        sg.set_column_spacing(24)
        self.mem_stat_refs: dict[str, tuple[Gtk.Label, Gtk.Label]] = {}
        for key, c, r, sm in (
            ("perf.in_use", 0, 0, False),
            ("perf.available", 1, 0, False),
            ("perf.committed", 0, 1, True),
            ("perf.cached", 1, 1, True),
            ("perf.paged_pool", 0, 2, True),
            ("perf.non_paged_pool", 1, 2, True),
        ):
            tile, lk, lv = self._make_stat_tile(self._t(key), small=sm)
            sg.attach(tile, c, r, 1, 1)
            self.mem_stat_refs[key] = (lk, lv)
        self.mem_bottom.append(sg)

        spec_grid, self.mem_spec_refs = self._make_spec_table([
            "perf.mem_speed",
            "perf.slots_used",
            "perf.form_factor",
            "perf.swap_used",
        ])
        self.mem_bottom.append(spec_grid)
        pane.append(self.mem_bottom)
        self.perf_detail_stack.add_named(pane, "memory")

    def _build_perf_disk_pane(self) -> None:
        pane = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=6)
        pane.add_css_class("win10-perf-detail")
        hdr, self.disk_hdr_title, self.disk_hdr_model = self._make_perf_header()
        pane.append(hdr)

        self.disk_active_graph = PerfGraphCanvas("disk", min_height=145)
        self._attach_graph_gestures(self.disk_active_graph)
        pane.append(self.disk_active_graph)

        self.disk_xfer_graph = PerfGraphCanvas("disk", min_height=92)
        self.disk_xfer_graph.grid_rows = 4
        self._attach_graph_gestures(self.disk_xfer_graph)
        pane.append(self.disk_xfer_graph)

        self.disk_bottom = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=28)
        self.disk_bottom.set_margin_top(6)
        sg = Gtk.Grid()
        sg.set_row_spacing(10)
        sg.set_column_spacing(22)
        self.disk_stat_refs: dict[str, tuple[Gtk.Label, Gtk.Label]] = {}
        for key, c, r, sm, acc in (
            ("perf.active_time", 0, 0, False, ""),
            ("perf.avg_response", 1, 0, False, ""),
            ("perf.read_speed", 0, 1, True, "win10-accent-bar-solid-disk"),
            ("perf.write_speed", 1, 1, True, "win10-accent-bar-dashed-disk"),
        ):
            tile, lk, lv = self._make_stat_tile(self._t(key), small=sm, accent_css=acc)
            sg.attach(tile, c, r, 1, 1)
            self.disk_stat_refs[key] = (lk, lv)
        self.disk_bottom.append(sg)

        spec_grid, self.disk_spec_refs = self._make_spec_table([
            "perf.capacity",
            "perf.formatted",
            "perf.system_disk",
            "perf.page_file",
            "perf.disk_type",
            "perf.mounts",
        ])
        self.disk_bottom.append(spec_grid)
        pane.append(self.disk_bottom)
        self.perf_detail_stack.add_named(pane, "disk")

    def _build_perf_net_pane(self) -> None:
        pane = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=6)
        pane.add_css_class("win10-perf-detail")
        hdr, self.net_hdr_title, self.net_hdr_model = self._make_perf_header()
        pane.append(hdr)

        self.net_graph = PerfGraphCanvas("network", min_height=215)
        self._attach_graph_gestures(self.net_graph)
        pane.append(self.net_graph)

        self.net_bottom = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=28)
        self.net_bottom.set_margin_top(10)
        sg = Gtk.Grid()
        sg.set_row_spacing(10)
        sg.set_column_spacing(24)
        self.net_stat_refs: dict[str, tuple[Gtk.Label, Gtk.Label]] = {}
        for key, c, r, acc in (
            ("perf.send", 0, 0, "win10-accent-bar-dashed-net"),
            ("perf.receive", 1, 0, "win10-accent-bar-solid-net"),
        ):
            tile, lk, lv = self._make_stat_tile(self._t(key), small=False, accent_css=acc)
            sg.attach(tile, c, r, 1, 1)
            self.net_stat_refs[key] = (lk, lv)
        self.net_bottom.append(sg)

        spec_grid, self.net_spec_refs = self._make_spec_table([
            "perf.adapter_name",
            "perf.conn_type",
            "perf.link_speed",
            "perf.ipv4",
            "perf.ipv6",
            "perf.mac",
        ])
        self.net_bottom.append(spec_grid)
        pane.append(self.net_bottom)
        self.perf_detail_stack.add_named(pane, "network")

    def _build_perf_gpu_pane(self) -> None:
        pane = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=6)
        pane.add_css_class("win10-perf-detail")
        hdr, self.gpu_hdr_title, self.gpu_hdr_model = self._make_perf_header()
        pane.append(hdr)

        # Win10 Authentic 2x2 GPU Multi-Engine Graph Matrix
        grid = Gtk.Grid()
        grid.set_row_spacing(8)
        grid.set_column_spacing(10)
        grid.set_hexpand(True)
        grid.set_vexpand(True)

        self.gpu_g_3d = PerfGraphCanvas("gpu", min_height=92, compact_labels=True)
        self.gpu_g_copy = PerfGraphCanvas("gpu", min_height=92, compact_labels=True)
        self.gpu_g_dec = PerfGraphCanvas("gpu", min_height=92, compact_labels=True)
        self.gpu_g_enc = PerfGraphCanvas("gpu", min_height=92, compact_labels=True)
        for g in (self.gpu_g_3d, self.gpu_g_copy, self.gpu_g_dec, self.gpu_g_enc):
            self._attach_graph_gestures(g)
        grid.attach(self.gpu_g_3d, 0, 0, 1, 1)
        grid.attach(self.gpu_g_copy, 1, 0, 1, 1)
        grid.attach(self.gpu_g_dec, 0, 1, 1, 1)
        grid.attach(self.gpu_g_enc, 1, 1, 1, 1)
        pane.append(grid)

        # Dual Dedicated + Shared GPU memory live charts
        mem_row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=10)
        mem_row.set_homogeneous(True)
        mem_row.set_hexpand(True)

        self.gpu_vram_graph = PerfGraphCanvas("gpu", min_height=62, compact_labels=True)
        self.gpu_vram_graph.set_vexpand(False)
        self._attach_graph_gestures(self.gpu_vram_graph)
        mem_row.append(self.gpu_vram_graph)

        self.gpu_shared_graph = PerfGraphCanvas("gpu", min_height=62, compact_labels=True)
        self.gpu_shared_graph.set_vexpand(False)
        self._attach_graph_gestures(self.gpu_shared_graph)
        mem_row.append(self.gpu_shared_graph)

        pane.append(mem_row)

        self.gpu_bottom = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=28)
        self.gpu_bottom.set_margin_top(6)
        sg = Gtk.Grid()
        sg.set_row_spacing(8)
        sg.set_column_spacing(22)
        self.gpu_stat_refs: dict[str, tuple[Gtk.Label, Gtk.Label]] = {}
        for key, c, r, sm in (
            ("perf.utilization", 0, 0, False),
            ("perf.gpu_vram", 1, 0, True),
            ("perf.gpu_shared", 0, 1, True),
            ("perf.gpu_temp", 1, 1, True),
        ):
            tile, lk, lv = self._make_stat_tile(self._t(key), small=sm)
            sg.attach(tile, c, r, 1, 1)
            self.gpu_stat_refs[key] = (lk, lv)
        self.gpu_bottom.append(sg)

        spec_grid, self.gpu_spec_refs = self._make_spec_table([
            "perf.driver_ver",
            "perf.pci_bus",
        ])
        self.gpu_bottom.append(spec_grid)
        pane.append(self.gpu_bottom)
        self.perf_detail_stack.add_named(pane, "gpu")

    # -----------------------------------------------------------------------
    # Page 3: Startup Tab (XDG Autostart)
    # -----------------------------------------------------------------------

    def _build_startup_page(self) -> None:
        box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=0)
        self.lbl_startup_bios = Gtk.Label(label="")
        self.lbl_startup_bios.add_css_class("win10-startup-bios")
        self.lbl_startup_bios.set_halign(Gtk.Align.END)
        box.append(self.lbl_startup_bios)

        self.startup_cols = [
            ColumnDef("name", self._t("col.name"), 208, min_width=110, locked=True),
            ColumnDef("publisher", self._t("col.publisher"), 128, min_width=80),
            ColumnDef("status", self._t("col.status"), 78, min_width=60),
            ColumnDef("impact", self._t("col.impact"), 88, min_width=68),
            ColumnDef("command", self._t("col.command"), 208, min_width=100),
        ]
        self.startup_table = Win10Table(
            self.startup_cols,
            two_line_header=False,
            on_sort=self._on_startup_sort,
            on_select=lambda _r: self._sync_footer_action(),
            on_context_menu=self._on_startup_context_menu,
            on_col_resize=self._schedule_save_prefs,
            on_header_context_menu=lambda w, x, y: self._on_table_header_context_menu("startup", w, x, y),
        )
        box.append(self.startup_table)
        self.main_stack.add_named(box, "startup")

    # -----------------------------------------------------------------------
    # Page 4: Users Tab (1:1 Win10 Grouped Sessions + Resource Heatmap)
    # -----------------------------------------------------------------------

    def _build_users_page(self) -> None:
        self.users_cols = [
            ColumnDef("user", self._t("col.user"), 180, min_width=100, align="left", is_heatmap=False, locked=True),
            ColumnDef("sid", self._t("col.session_id"), 46, min_width=38, align="right", is_heatmap=False),
            ColumnDef("status", self._t("col.status"), 70, min_width=54, align="left", is_heatmap=False),
            ColumnDef("session", self._t("col.session"), 106, min_width=66, align="left", is_heatmap=False),
            ColumnDef("cpu", self._t("col.cpu"), 62, min_width=52, align="right", is_heatmap=True, header_metric="0%"),
            ColumnDef("memory", self._t("col.memory"), 74, min_width=58, align="right", is_heatmap=True, header_metric="0%"),
            ColumnDef("disk", self._t("col.disk"), 68, min_width=54, align="right", is_heatmap=True, header_metric="0%"),
            ColumnDef("network", self._t("col.network"), 68, min_width=54, align="right", is_heatmap=True, header_metric="0%"),
        ]
        self.users_table = Win10Table(
            self.users_cols,
            two_line_header=True,
            on_sort=self._on_users_sort,
            on_select=lambda _r: self._sync_footer_action(),
            on_toggle_expand=self._on_users_toggle_expand,
            on_context_menu=self._on_users_context_menu,
            on_delete_key=self._on_users_delete_key,
            on_col_resize=self._schedule_save_prefs,
            on_header_context_menu=lambda w, x, y: self._on_table_header_context_menu("users", w, x, y),
        )
        self.users_table.set_sort("user", True)
        self.main_stack.add_named(self.users_table, "users")

    # -----------------------------------------------------------------------
    # Page 5: Details Tab (Flat PID / Memory K / Priority / Affinity)
    # -----------------------------------------------------------------------

    def _build_details_page(self) -> None:
        self.details_cols = [
            ColumnDef("name", self._t("col.name"), 156, min_width=100, visible=True, locked=True),
            ColumnDef("pid", self._t("col.pid"), 56, min_width=44, align="right", visible=True),
            ColumnDef("ppid", self._t("col.ppid"), 58, min_width=44, align="right", visible=False),
            ColumnDef("status", self._t("col.status"), 68, min_width=52, visible=True),
            ColumnDef("user", self._t("col.user"), 78, min_width=60, visible=True),
            ColumnDef("cpu", self._t("col.cpu"), 52, min_width=44, align="right", visible=True),
            ColumnDef("memory", self._t("col.memory"), 78, min_width=60, align="right", visible=True),
            ColumnDef("threads", self._t("col.threads"), 52, min_width=44, align="right", visible=True),
            ColumnDef("handles", self._t("col.handles"), 58, min_width=46, align="right", visible=True),
            ColumnDef("nice", self._t("col.nice"), 66, min_width=52, visible=True),
            ColumnDef("description", self._t("col.description"), 208, min_width=100, visible=True),
        ]
        self.details_table = Win10Table(
            self.details_cols,
            two_line_header=False,
            on_sort=self._on_details_sort,
            on_select=lambda _r: self._sync_footer_action(),
            on_context_menu=self._on_details_context_menu,
            on_delete_key=lambda r: self._kill_from_row(r, force=False),
            on_col_resize=self._schedule_save_prefs,
            on_header_context_menu=lambda w, x, y: self._on_table_header_context_menu("details", w, x, y),
        )
        self.details_table.set_sort("cpu", False)
        self.main_stack.add_named(self.details_table, "details")

    # -----------------------------------------------------------------------
    # Page 6: Services Tab (systemd)
    # -----------------------------------------------------------------------

    def _build_services_page(self) -> None:
        self.services_page = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=0)
        self.services_page.add_css_class("win10-perf-root")
        self.services_page.set_hexpand(True)
        self.services_page.set_vexpand(True)

        self.services_cols = [
            ColumnDef("name", self._t("col.name"), 156, min_width=100, locked=True),
            ColumnDef("pid", self._t("col.pid"), 56, min_width=44, align="right"),
            ColumnDef("description", self._t("col.description"), 272, min_width=120),
            ColumnDef("status", self._t("col.status"), 74, min_width=56),
            ColumnDef("startup", self._t("col.startup_type"), 72, min_width=56),
            ColumnDef("group", self._t("col.group"), 68, min_width=52),
        ]
        self.services_table = Win10Table(
            self.services_cols,
            two_line_header=False,
            on_sort=self._on_services_sort,
            on_select=lambda _r: self._sync_footer_action(),
            on_context_menu=self._on_services_context_menu,
            on_col_resize=self._schedule_save_prefs,
            on_header_context_menu=lambda w, x, y: self._on_table_header_context_menu("services", w, x, y),
        )
        self.services_page.append(self.services_table)

        # Authentic Win10 bottom-left "Open Services" link strip
        self.services_link_bar = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=6)
        self.services_link_bar.set_margin_start(10)
        self.services_link_bar.set_margin_end(10)
        self.services_link_bar.set_margin_top(4)
        self.services_link_bar.set_margin_bottom(6)
        self.btn_open_services, self.lbl_open_services = self._make_footer_link_button(
            "preferences-system",
            self._t("footer.open_services"),
            self._open_services_console,
        )
        self.services_link_bar.append(self.btn_open_services)
        self.services_page.append(self.services_link_bar)

        self.main_stack.add_named(self.services_page, "services")

    # -----------------------------------------------------------------------
    # Keyboard Shortcuts + Authentic Win10 Ctrl-Hold Pause
    # -----------------------------------------------------------------------

    def _install_shortcuts(self) -> None:
        key_ctrl = Gtk.EventControllerKey()
        key_ctrl.set_propagation_phase(Gtk.PropagationPhase.CAPTURE)
        key_ctrl.connect("key-pressed", self._on_key_pressed)
        key_ctrl.connect("key-released", self._on_key_released)
        self.add_controller(key_ctrl)

    def _on_key_pressed(self, _ctrl, keyval: int, _keycode: int, state: Gdk.ModifierType) -> bool:
        ctrl = bool(state & Gdk.ModifierType.CONTROL_MASK)
        alt = bool(state & Gdk.ModifierType.ALT_MASK)
        if keyval in (Gdk.KEY_Control_L, Gdk.KEY_Control_R):
            if not self._ctrl_paused:
                self._ctrl_paused = True
                self._sync_paused_badge()
            return False

        if alt and not ctrl:
            if not self.compact_mode and not self.summary_view:
                if keyval in (Gdk.KEY_f, Gdk.KEY_F):
                    if self._menubar_ctrl is not None:
                        self._menubar_ctrl.open_index(0, focus_first=True)
                    else:
                        self._open_file_menu(self.btn_menu_file, focus_first=True)
                    return True
                if keyval in (Gdk.KEY_o, Gdk.KEY_O):
                    if self._menubar_ctrl is not None:
                        self._menubar_ctrl.open_index(1, focus_first=True)
                    else:
                        self._open_options_menu(self.btn_menu_opt, focus_first=True)
                    return True
                if keyval in (Gdk.KEY_v, Gdk.KEY_V):
                    if self._menubar_ctrl is not None:
                        self._menubar_ctrl.open_index(2, focus_first=True)
                    else:
                        self._open_view_menu(self.btn_menu_view, focus_first=True)
                    return True
            if keyval in (Gdk.KEY_d, Gdk.KEY_D) and not self.summary_view:
                self._apply_compact_mode(not self.compact_mode)
                return True
            if keyval in (Gdk.KEY_e, Gdk.KEY_E):
                if self.btn_primary_action.get_visible() and self.btn_primary_action.get_sensitive():
                    self._on_primary_action_clicked()
                    return True

        if keyval == Gdk.KEY_F5:
            self._sample_and_render(force=True)
            if self.active_tab == "services":
                self._load_services_async()
            elif self.active_tab == "startup":
                self._reload_startup()
            elif self.active_tab == "users":
                self._load_users_async(force=True)
            return True

        if ctrl and keyval in (Gdk.KEY_Tab, Gdk.KEY_ISO_Left_Tab) and not self.compact_mode and not self.summary_view:
            idx = VALID_TABS.index(self.active_tab) if self.active_tab in VALID_TABS else 0
            shift = bool(state & Gdk.ModifierType.SHIFT_MASK) or keyval == Gdk.KEY_ISO_Left_Tab
            nxt = VALID_TABS[(idx - 1) % len(VALID_TABS)] if shift else VALID_TABS[(idx + 1) % len(VALID_TABS)]
            self._switch_tab(nxt)
            return True

        if ctrl and keyval in (Gdk.KEY_f, Gdk.KEY_F) and not self.compact_mode and not self.summary_view:
            self._toggle_filter_bar(True)
            return True

        if keyval == Gdk.KEY_Escape:
            if self.summary_view:
                self._toggle_summary_view()
                return True
            if self.filter_bar.get_visible():
                self._toggle_filter_bar(False)
                return True
        return False

    def _on_key_released(self, _ctrl, keyval: int, _keycode: int, _state: Gdk.ModifierType) -> None:
        if keyval in (Gdk.KEY_Control_L, Gdk.KEY_Control_R):
            if self._ctrl_paused:
                self._ctrl_paused = False
                self._sync_paused_badge()

    def _sync_paused_badge(self) -> None:
        if self._ctrl_paused:
            self.lbl_paused.set_text(self._t("footer.paused_hint"))
        elif self.update_speed == "paused":
            self.lbl_paused.set_text(self._t("menu.view.speed_paused"))
        else:
            self.lbl_paused.set_text("")

    def _toggle_filter_bar(self, show: bool) -> None:
        self.filter_bar.set_visible(show)
        if show:
            self.filter_entry.grab_focus()
        else:
            self.filter_entry.set_text("")
            self._filter_text = ""
            self._render_active_tables()

    def _on_filter_changed(self, entry: Gtk.Entry) -> None:
        self._filter_text = entry.get_text().strip().lower()
        self._render_active_tables()

    # -----------------------------------------------------------------------
    # Mode & Tab Switching
    # -----------------------------------------------------------------------

    def _switch_tab(self, tab_id: str, persist: bool = True) -> None:
        if tab_id not in VALID_TABS:
            tab_id = "processes"
        self.active_tab = tab_id
        self.tabstrip.set_active(tab_id)
        if not self.compact_mode:
            self.main_stack.set_visible_child_name(tab_id)
        if tab_id == "startup" and not self._startup_loaded:
            self._reload_startup()
        elif tab_id == "users":
            if not self._users_loaded or (time.monotonic() - self._users_last_poll) >= USERS_POLL_INTERVAL_SEC:
                self._load_users_async(force=not self._users_loaded)
        elif tab_id == "services" and not self._services_loaded:
            self._load_services_async()
        self._sync_footer_action()
        if tab_id == "performance" and self._snapshot is not None:
            self._render_performance(self._snapshot)
        else:
            self._render_active_tables()
        if persist:
            self._schedule_save_prefs()

    def _apply_compact_mode(self, compact: bool, persist: bool = True) -> None:
        self.compact_mode = compact
        if self.summary_view and compact:
            self._toggle_summary_view()

        self.menubar.set_visible(not compact)
        self.tabstrip.set_visible(not compact)
        if compact:
            self.filter_bar.set_visible(False)
            if self.is_maximized():
                self._is_maximized = True
                self.unmaximize()
            else:
                w, h = self.get_width(), self.get_height()
                if w > 500 and h > 420:
                    self._saved_size = (w, h)
            self.main_stack.set_visible_child_name("compact")
            self.chev_icon.set_point_up(False)
            self.lbl_details_toggle.set_text(self._t("footer.more"))
            self.set_size_request(360, 260)
            self.set_default_size(436, 412)
            self._render_compact_apps()
        else:
            self.main_stack.set_visible_child_name(self.active_tab)
            self.chev_icon.set_point_up(True)
            self.lbl_details_toggle.set_text(self._t("footer.fewer"))
            self.set_size_request(560, 400)
            self.set_default_size(
                snap_logical_dimension(self._saved_size[0]),
                snap_logical_dimension(self._saved_size[1]),
            )
            if self._is_maximized:
                self.maximize()
            self._render_active_tables()
            if self.active_tab == "performance" and self._snapshot is not None:
                self._render_performance(self._snapshot)
        self._sync_footer_action()
        if persist:
            self._schedule_save_prefs()

    def _toggle_summary_view(self) -> None:
        self.summary_view = not self.summary_view
        if self.summary_view:
            if not self.is_maximized():
                w, h = self.get_width(), self.get_height()
                if w > 450 and h > 340:
                    self._saved_size = (w, h)
            if self.compact_mode:
                self.compact_mode = False
            self.active_tab = "performance"
            self.main_stack.set_visible_child_name("performance")
            self.menubar.set_visible(False)
            self.tabstrip.set_visible(False)
            self.filter_bar.set_visible(False)
            self.footer.set_visible(False)
            self.perf_link_bar.set_visible(False)
            self.perf_sidebar_scroll.set_visible(False)
            for box in (self.cpu_bottom, self.mem_bottom, self.disk_bottom, self.net_bottom, self.gpu_bottom):
                box.set_visible(False)
            if self.is_maximized():
                self.unmaximize()
            self.set_size_request(320, 220)
            self.set_default_size(400, 276)
        else:
            self.menubar.set_visible(True)
            self.tabstrip.set_visible(True)
            self.footer.set_visible(True)
            self.perf_link_bar.set_visible(True)
            self.perf_sidebar_scroll.set_visible(True)
            for box in (self.cpu_bottom, self.mem_bottom, self.disk_bottom, self.net_bottom, self.gpu_bottom):
                box.set_visible(True)
            self._switch_tab("performance", persist=False)
            self.set_size_request(560, 400)
            self.set_default_size(
                snap_logical_dimension(self._saved_size[0]),
                snap_logical_dimension(self._saved_size[1]),
            )
            if self._is_maximized:
                self.maximize()

    def _sync_footer_action(self) -> None:
        btn = self.btn_primary_action
        btn2 = self.btn_secondary_action
        btn2.set_visible(False)
        btn2.set_sensitive(False)

        if self.compact_mode:
            btn.set_visible(True)
            btn.set_label(self._t("footer.end_task"))
            sel_row = self.compact_list.get_selected_row()
            btn.set_sensitive(sel_row is not None and sel_row in self._compact_row_groups)
            return

        if self.active_tab == "processes":
            btn.set_visible(True)
            btn.set_label(self._t("footer.end_task"))
            btn.set_sensitive(self.proc_table.get_selected_row() is not None)
        elif self.active_tab == "details":
            btn.set_visible(True)
            btn.set_label(self._t("footer.end_task"))
            btn.set_sensitive(self.details_table.get_selected_row() is not None)
        elif self.active_tab == "users":
            row = self.users_table.get_selected_row()
            if row and isinstance(row.payload, backend.ProcessInfo):
                btn.set_visible(True)
                btn.set_label(self._t("footer.end_task"))
                btn.set_sensitive(True)
            else:
                has_user = bool(row and isinstance(row.payload, backend.UserSessionItem))
                btn2.set_visible(True)
                btn2.set_label(self._t("footer.disconnect"))
                btn2.set_sensitive(has_user)
                btn.set_visible(True)
                btn.set_label(self._t("footer.logoff"))
                btn.set_sensitive(has_user)
        elif self.active_tab == "startup":
            btn.set_visible(True)
            row = self.startup_table.get_selected_row()
            if row and isinstance(row.payload, backend.StartupItem):
                btn.set_label(self._t("footer.disable") if row.payload.enabled else self._t("footer.enable"))
                btn.set_sensitive(True)
            else:
                btn.set_label(self._t("footer.disable"))
                btn.set_sensitive(False)
        elif self.active_tab == "services":
            btn.set_visible(True)
            row = self.services_table.get_selected_row()
            if row and isinstance(row.payload, backend.ServiceItem):
                btn.set_label(self._t("ctx.svc.stop") if row.payload.status == "running" else self._t("ctx.svc.start"))
                btn.set_sensitive(True)
            else:
                btn.set_label(self._t("ctx.svc.restart"))
                btn.set_sensitive(False)
        else:
            btn.set_visible(False)

    def _on_secondary_action_clicked(self, *_args: Any) -> None:
        if self.active_tab == "users":
            row = self.users_table.get_selected_row()
            if row and isinstance(row.payload, backend.UserSessionItem):
                self._run_user_session_action(row.payload, "disconnect")

    def _on_primary_action_clicked(self, *_args: Any) -> None:
        if self.compact_mode:
            lrow = self.compact_list.get_selected_row()
            grp = self._compact_row_groups.get(lrow) if lrow else None
            if grp:
                self._kill_group(grp, force=False)
            return

        if self.active_tab == "processes":
            row = self.proc_table.get_selected_row()
            if row:
                self._kill_from_row(row, force=False)
        elif self.active_tab == "users":
            row = self.users_table.get_selected_row()
            if row and isinstance(row.payload, backend.ProcessInfo):
                self._kill_pid(row.payload.pid, force=False)
            elif row and isinstance(row.payload, backend.UserSessionItem):
                self._confirm_logoff_user(row.payload)
        elif self.active_tab == "details":
            row = self.details_table.get_selected_row()
            if row:
                self._kill_from_row(row, force=False)
        elif self.active_tab == "startup":
            row = self.startup_table.get_selected_row()
            if row and isinstance(row.payload, backend.StartupItem):
                self._toggle_startup_item(row.payload)
        elif self.active_tab == "services":
            row = self.services_table.get_selected_row()
            if row and isinstance(row.payload, backend.ServiceItem):
                act = "stop" if row.payload.status == "running" else "start"
                self._run_service_action(row.payload, act)

    # -----------------------------------------------------------------------
    # Live Sampling Timer Loop
    # -----------------------------------------------------------------------

    def _warmup_tick(self) -> bool:
        self._warmup_id = 0
        if self._destroyed:
            return False
        self._sample_and_render(force=True)
        return False

    def _restart_timer(self) -> None:
        if self._timer_id:
            GLib.Source.remove(self._timer_id)
            self._timer_id = 0
        if self._destroyed:
            return
        ms = SPEED_INTERVALS_MS.get(self.update_speed, 1000)
        if ms > 0:
            self._timer_id = GLib.timeout_add(ms, self._on_timer_tick)
        self._sync_paused_badge()

    def _on_timer_tick(self) -> bool:
        if self._destroyed:
            self._timer_id = 0
            return False
        if not self._ctrl_paused:
            self._sample_and_render()
        return True

    def _reload_desktop_index_async(self, lang: str, *, set_lang: bool = False) -> None:
        if self._destroyed:
            return
        self._desktop_index_seq += 1
        seq = self._desktop_index_seq

        def _worker() -> None:
            if self._destroyed or seq != self._desktop_index_seq:
                return
            try:
                if set_lang:
                    self.telemetry.set_language(lang)
                else:
                    self.telemetry.reload_desktop_index(lang)
            except Exception:
                pass
            GLib.idle_add(self._on_desktop_index_loaded, seq)

        try:
            self._telemetry_executor.submit(_worker)
        except RuntimeError:
            pass

    def _on_desktop_index_loaded(self, seq: int) -> bool:
        if self._destroyed or seq != self._desktop_index_seq:
            return False
        self._sample_and_render(force=True)
        return False

    def _sample_and_render(self, force: bool = False) -> None:
        if self._destroyed:
            return
        if self._ctrl_paused and not force:
            return
        if self._sample_inflight:
            if force:
                self._sample_pending_force = True
            return
        self._sample_inflight = True

        def _worker() -> None:
            if self._destroyed:
                return
            try:
                snap = self.telemetry.sample()
            except Exception:
                snap = None
            GLib.idle_add(self._on_sample_complete, snap)

        try:
            self._telemetry_executor.submit(_worker)
        except RuntimeError:
            self._sample_inflight = False

    def _on_sample_complete(self, snap: backend.TelemetrySnapshot | None) -> bool:
        self._sample_inflight = False
        if self._destroyed:
            return False
        if snap is not None:
            self._render_snapshot(snap)
        if self._sample_pending_force:
            self._sample_pending_force = False
            self._sample_and_render(force=True)
        return False

    def _render_snapshot(self, snap: backend.TelemetrySnapshot) -> None:
        if self._destroyed:
            return
        self._snapshot = snap
        self._tick_count += 1
        self._push_history(snap)

        if self._hidden_to_tray:
            self._sni_tray.update_telemetry(
                self._t("app.title"),
                self._tray_tooltip_text(),
                float(snap.cpu.total_pct),
            )
            return

        if self.compact_mode:
            self._render_compact_apps()
        elif self.active_tab == "performance":
            self._render_performance(snap)
        else:
            if self.active_tab == "users" and (time.monotonic() - self._users_last_poll) >= USERS_POLL_INTERVAL_SEC:
                self._load_users_async(force=False)
            self._render_active_tables()

    def _push_history(self, snap: backend.TelemetrySnapshot) -> None:
        self.cpu_hist.append(snap.cpu.total_pct)
        self.cpu_kern_hist.append(snap.cpu.kernel_pct)

        n_cores = len(snap.cpu.per_core_pct)
        while len(self.core_hist) < n_cores:
            self.core_hist.append(_zero_dq())
            self.core_kern_hist.append(_zero_dq())
        for i, val in enumerate(snap.cpu.per_core_pct):
            self.core_hist[i].append(val)
            kv = snap.cpu.per_core_kernel_pct[i] if i < len(snap.cpu.per_core_kernel_pct) else 0.0
            self.core_kern_hist[i].append(kv)

        self.mem_hist.append(snap.memory.in_use_bytes / (1024.0 ** 3))

        for d in snap.disks:
            if d.dev_name not in self.disk_hist:
                self.disk_hist[d.dev_name] = (_zero_dq(), _zero_dq(), _zero_dq())
            adq, rdq, wdq = self.disk_hist[d.dev_name]
            adq.append(d.active_pct)
            rdq.append(d.read_bps)
            wdq.append(d.write_bps)

        for n in snap.networks:
            if n.iface not in self.net_hist:
                self.net_hist[n.iface] = (_zero_dq(), _zero_dq())
            rdq, sdq = self.net_hist[n.iface]
            rdq.append(n.recv_bps)
            sdq.append(n.send_bps)

        for g in snap.gpus:
            if g.index not in self.gpu_hist:
                self.gpu_hist[g.index] = (
                    _zero_dq(), _zero_dq(), _zero_dq(), _zero_dq(), _zero_dq(), _zero_dq()
                )
            d3, dc, dd, de, dv, ds = self.gpu_hist[g.index]
            d3.append(g.engine_3d_pct)
            dc.append(g.engine_copy_pct)
            dd.append(g.engine_decode_pct)
            de.append(g.engine_encode_pct)
            dv.append(g.vram_used_bytes / (1024.0 ** 3))
            ds.append(g.shared_used_bytes / (1024.0 ** 3))

    # -----------------------------------------------------------------------
    # Rendering: Compact, Processes, Startup, Users, Details, Services
    # -----------------------------------------------------------------------

    def _render_compact_apps(self) -> None:
        if not self._snapshot:
            return

        apps = [g for g in self._snapshot.groups if g.category == "apps"]
        apps.sort(key=lambda g: g.display_name.lower())

        if not apps:
            if self._compact_rows_by_key:
                for row, _img, _lbl, _ico, _txt in list(self._compact_rows_by_key.values()):
                    self.compact_list.remove(row)
                self._compact_rows_by_key.clear()
                self._compact_row_groups.clear()
                self._compact_row_order.clear()
            empty_text = self._t("compact.no_apps")
            if self._compact_empty_row is None:
                empty_row = Gtk.ListBoxRow()
                empty_row.set_selectable(False)
                empty_row.set_activatable(False)
                lbl = Gtk.Label(label=empty_text)
                lbl.add_css_class("win10-compact-empty")
                empty_row.set_child(lbl)
                self.compact_list.append(empty_row)
                self._compact_empty_row = empty_row
                self._compact_empty_lbl = lbl
            elif self._compact_empty_lbl is not None and self._compact_empty_lbl.get_label() != empty_text:
                self._compact_empty_lbl.set_label(empty_text)
            self._sync_footer_action()
            return

        if self._compact_empty_row is not None:
            self.compact_list.remove(self._compact_empty_row)
            self._compact_empty_row = None
            self._compact_empty_lbl = None

        # Build unique stable keys per running app group (guarding rare duplicate keys)
        desired_keys: list[str] = []
        groups_by_key: dict[str, backend.ProcessGroup] = {}
        for g in apps:
            row_key = g.key
            if row_key in groups_by_key:
                pid_tag = g.pids[0] if g.pids else len(desired_keys)
                row_key = f"{row_key}#{pid_tag}"
            desired_keys.append(row_key)
            groups_by_key[row_key] = g

        # 1. Remove rows for exited apps only
        for old_key in [k for k in self._compact_rows_by_key if k not in groups_by_key]:
            row, _img, _lbl, _ico, _txt = self._compact_rows_by_key.pop(old_key)
            self._compact_row_groups.pop(row, None)
            self.compact_list.remove(row)
        cur_order = [k for k in self._compact_row_order if k in groups_by_key]

        # 2. Update surviving rows in place and insert newly launched apps at sorted index
        for idx, row_key in enumerate(desired_keys):
            g = groups_by_key[row_key]
            icon_name = g.icon_name or "application-x-executable"
            disp_name = g.display_name
            existing = self._compact_rows_by_key.get(row_key)
            if existing is not None:
                row, img, lbl, prev_ico, prev_txt = existing
                self._compact_row_groups[row] = g
                if icon_name != prev_ico:
                    img.set_from_icon_name(icon_name)
                if disp_name != prev_txt:
                    lbl.set_label(disp_name)
                if icon_name != prev_ico or disp_name != prev_txt:
                    self._compact_rows_by_key[row_key] = (row, img, lbl, icon_name, disp_name)
            else:
                row = Gtk.ListBoxRow()
                hbox = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
                img = Gtk.Image.new_from_icon_name(icon_name)
                img.set_pixel_size(16)
                hbox.append(img)
                lbl = Gtk.Label(label=disp_name)
                lbl.set_halign(Gtk.Align.START)
                lbl.set_hexpand(True)
                lbl.set_ellipsize(Pango.EllipsizeMode.END)
                hbox.append(lbl)
                row.set_child(hbox)
                self.compact_list.insert(row, idx)
                self._compact_rows_by_key[row_key] = (row, img, lbl, icon_name, disp_name)
                self._compact_row_groups[row] = g
                cur_order.insert(idx, row_key)

        # 3. Reposition only rows whose sort rank shifted (e.g. dynamic title change)
        if cur_order != desired_keys:
            sel_row = self.compact_list.get_selected_row()
            for idx, row_key in enumerate(desired_keys):
                if cur_order[idx] != row_key:
                    row = self._compact_rows_by_key[row_key][0]
                    was_sel = row is sel_row
                    self.compact_list.remove(row)
                    self.compact_list.insert(row, idx)
                    if was_sel:
                        self.compact_list.select_row(row)
                    cur_order.remove(row_key)
                    cur_order.insert(idx, row_key)

        self._compact_row_order = desired_keys
        self._sync_footer_action()

    def _render_active_tables(self) -> None:
        if self._snapshot is None:
            return
        if self.active_tab == "processes":
            self._render_processes_table(self._snapshot)
        elif self.active_tab == "users":
            self._render_users_table(self._snapshot)
        elif self.active_tab == "details":
            self._render_details_table(self._snapshot)
        elif self.active_tab == "startup":
            self._render_startup_table()
        elif self.active_tab == "services":
            self._render_services_table()

    def _format_proc_type(self, category: str) -> str:
        if category == "apps":
            return self._t("type.app")
        if category == "system":
            return self._t("type.system")
        return self._t("type.background")

    def _format_disk_cell(self, disk_bps: float, snap: backend.TelemetrySnapshot, total_disk_bps: float) -> str:
        if self.disk_as_percent:
            if disk_bps <= 0.0:
                return "0.0%"
            if total_disk_bps > 0.0:
                base_pct = snap.total_disk_pct if snap.total_disk_pct > 0.0 else min(100.0, (total_disk_bps / (100.0 * 1024.0 * 1024.0)) * 100.0)
                pct = max(0.0, min(100.0, (disk_bps / total_disk_bps) * base_pct))
            else:
                pct = 0.0
            return f"{pct:.1f}%"
        return f"{disk_bps / (1024.0 * 1024.0):.1f} MB/s"

    def _format_net_cell(self, net_bps: float, snap: backend.TelemetrySnapshot, total_net_bps: float) -> str:
        if self.net_as_percent:
            if net_bps <= 0.0:
                return "0.0%"
            if total_net_bps > 0.0:
                base_pct = snap.total_net_pct if snap.total_net_pct > 0.0 else min(100.0, (total_net_bps / 1_000_000_000.0) * 100.0)
                pct = max(0.0, min(100.0, (net_bps / total_net_bps) * base_pct))
            else:
                pct = 0.0
            return f"{pct:.1f}%"
        return f"{net_bps / 1_000_000.0:.1f} Mbps"

    def _render_processes_table(self, snap: backend.TelemetrySnapshot) -> None:
        # Update 2-line Win10 global heatmap headers
        col_map = {c.key: c for c in self.proc_cols}
        col_map["cpu"].header_metric = f"{round(snap.cpu.total_pct)}%"
        col_map["cpu"].header_heat = snap.cpu.total_pct / 100.0
        col_map["memory"].header_metric = f"{round(snap.memory.in_use_pct)}%"
        col_map["memory"].header_heat = snap.memory.in_use_pct / 100.0
        col_map["disk"].header_metric = f"{round(snap.total_disk_pct)}%"
        col_map["disk"].header_heat = snap.total_disk_pct / 100.0
        col_map["network"].header_metric = f"{round(snap.total_net_pct)}%"
        col_map["network"].header_heat = snap.total_net_pct / 100.0
        col_map["gpu"].header_metric = f"{round(snap.total_gpu_pct)}%"
        col_map["gpu"].header_heat = snap.total_gpu_pct / 100.0

        total_disk_bps = max(
            sum(d.read_bps + d.write_bps for d in snap.disks),
            sum(p.disk_bps for p in snap.processes),
        )
        total_net_bps = max(
            sum(n.send_bps + n.recv_bps for n in snap.networks),
            sum(p.net_bps for p in snap.processes),
        )

        sort_key, sort_asc = self._proc_sort
        flt = self._filter_text

        def group_sort_val(g: backend.ProcessGroup) -> Any:
            if sort_key == "name":
                return g.display_name.lower()
            if sort_key == "pid":
                return g.lead_pid
            if sort_key == "type":
                return {"apps": 0, "background": 1, "system": 2}.get(g.category, 3)
            if sort_key == "status":
                return g.status_text
            if sort_key == "cpu":
                return g.cpu_pct
            if sort_key == "memory":
                return g.mem_bytes
            if sort_key == "disk":
                return g.disk_bps
            if sort_key == "network":
                return g.net_bps
            if sort_key == "gpu":
                return g.gpu_pct
            if sort_key == "cmdline":
                lead = g.children[0] if g.children else None
                return (lead.cmdline or lead.exe_path or g.display_name).lower() if lead else g.display_name.lower()
            return g.cpu_pct

        def make_group_row(g: backend.ProcessGroup) -> TableRow:
            is_multi = len(g.children) > 1
            expanded = is_multi and (g.key in self._expanded_groups)
            lead = g.children[0] if g.children else None
            mem_txt = f"{g.mem_pct:.1f}%" if self.mem_as_percent else backend.format_mb(g.mem_bytes)
            disk_mb = g.disk_bps / (1024.0 * 1024.0)
            net_mbps = g.net_bps / 1_000_000.0
            status_lbl = self._t("status.suspended") if g.status_text == "suspended" else ""
            icon_nm = g.icon_name if g.category == "apps" else ""
            fb = "app" if g.category == "apps" else ("sys" if g.category == "system" else "bg")
            cmdline_txt = (lead.cmdline or lead.exe_path or g.display_name) if lead else g.display_name
            return TableRow(
                row_id=f"grp:{g.key}",
                kind="group",
                cells={
                    "name": g.display_name,
                    "pid": str(g.lead_pid) if g.lead_pid > 0 else "",
                    "type": self._format_proc_type(g.category),
                    "status": status_lbl,
                    "cpu": f"{g.cpu_pct:.1f}%",
                    "memory": mem_txt,
                    "disk": self._format_disk_cell(g.disk_bps, snap, total_disk_bps),
                    "network": self._format_net_cell(g.net_bps, snap, total_net_bps),
                    "gpu": f"{g.gpu_pct:.1f}%",
                    "cmdline": cmdline_txt,
                },
                heats={
                    "cpu": min(1.0, g.cpu_pct / 45.0),
                    "memory": min(1.0, g.mem_bytes / max(1, snap.memory.total_bytes * 0.25)),
                    "disk": min(1.0, disk_mb / 40.0),
                    "network": min(1.0, net_mbps / 25.0),
                    "gpu": min(1.0, g.gpu_pct / 50.0),
                },
                icon_name=icon_nm,
                icon_fallback=fb,
                indent=0,
                expandable=is_multi,
                expanded=expanded,
                count_suffix=f" ({len(g.children)})" if is_multi else "",
                payload=g,
            )

        def make_child_row(p: backend.ProcessInfo) -> TableRow:
            mem_txt = f"{p.mem_pct:.1f}%" if self.mem_as_percent else backend.format_mb(p.mem_bytes)
            disk_mb = p.disk_bps / (1024.0 * 1024.0)
            net_mbps = p.net_bps / 1_000_000.0
            fb = "app" if p.category == "apps" else ("sys" if p.category == "system" else "bg")
            return TableRow(
                row_id=f"pid:{p.pid}",
                kind="child",
                cells={
                    "name": f"{p.comm} (PID {p.pid})",
                    "pid": str(p.pid),
                    "type": self._format_proc_type(p.category),
                    "status": self._t("status.suspended") if p.is_suspended else "",
                    "cpu": f"{p.cpu_pct:.1f}%",
                    "memory": mem_txt,
                    "disk": self._format_disk_cell(p.disk_bps, snap, total_disk_bps),
                    "network": self._format_net_cell(p.net_bps, snap, total_net_bps),
                    "gpu": f"{p.gpu_pct:.1f}%",
                    "cmdline": p.cmdline or p.exe_path or p.comm,
                },
                heats={
                    "cpu": min(1.0, p.cpu_pct / 45.0),
                    "memory": min(1.0, p.mem_bytes / max(1, snap.memory.total_bytes * 0.25)),
                    "disk": min(1.0, disk_mb / 40.0),
                    "network": min(1.0, net_mbps / 25.0),
                    "gpu": min(1.0, p.gpu_pct / 50.0),
                },
                icon_name=p.icon_name if p.category == "apps" else "",
                icon_fallback=fb,
                indent=1,
                expandable=False,
                payload=p,
            )

        groups = snap.groups
        if flt:
            groups = [
                g for g in groups
                if flt in g.display_name.lower()
                or any(flt in str(c.pid) or flt in c.comm.lower() or flt in c.cmdline.lower() for c in g.children)
            ]

        rows: list[TableRow] = []
        if self.group_by_type:
            buckets = [
                ("apps", self._t("group.apps")),
                ("background", self._t("group.background")),
                ("system", self._t("group.system")),
            ]
            for cat, label in buckets:
                items = [g for g in groups if g.category == cat]
                if not items:
                    continue
                items.sort(key=group_sort_val, reverse=(not sort_asc))
                rows.append(TableRow(
                    row_id=f"sec:{cat}",
                    kind="section",
                    cells={"name": f"{label} ({len(items)})"},
                ))
                for g in items:
                    gr = make_group_row(g)
                    rows.append(gr)
                    if gr.expanded:
                        for ch in g.children:
                            rows.append(make_child_row(ch))
        else:
            all_g = sorted(groups, key=group_sort_val, reverse=(not sort_asc))
            for g in all_g:
                gr = make_group_row(g)
                rows.append(gr)
                if gr.expanded:
                    for ch in g.children:
                        rows.append(make_child_row(ch))

        self.proc_table.set_rows(rows)
        self._sync_footer_action()

    def _load_users_async(self, force: bool = False) -> None:
        if self._users_loading and not force:
            return
        self._users_loaded = True
        self._users_loading = True
        self._users_last_poll = time.monotonic()

        def worker() -> None:
            items = self.telemetry.list_user_sessions()
            GLib.idle_add(self._on_users_loaded, items)

        threading.Thread(target=worker, daemon=True).start()

    def _on_users_loaded(self, items: list[backend.UserSessionItem]) -> bool:
        self._users_loading = False
        if self._destroyed:
            return False
        self._user_sessions = items
        if self.active_tab == "users" and self._snapshot is not None:
            self._render_users_table(self._snapshot)
        return False

    def _render_users_table(self, snap: backend.TelemetrySnapshot) -> None:
        # Update 2-line Win10 global heatmap headers
        col_map = {c.key: c for c in self.users_cols}
        col_map["cpu"].header_metric = f"{round(snap.cpu.total_pct)}%"
        col_map["cpu"].header_heat = snap.cpu.total_pct / 100.0
        col_map["memory"].header_metric = f"{round(snap.memory.in_use_pct)}%"
        col_map["memory"].header_heat = snap.memory.in_use_pct / 100.0
        col_map["disk"].header_metric = f"{round(snap.total_disk_pct)}%"
        col_map["disk"].header_heat = snap.total_disk_pct / 100.0
        col_map["network"].header_metric = f"{round(snap.total_net_pct)}%"
        col_map["network"].header_heat = snap.total_net_pct / 100.0

        # Group live processes by UID (and username fallback)
        procs_by_uid: dict[int, list[backend.ProcessInfo]] = {}
        procs_by_user: dict[str, list[backend.ProcessInfo]] = {}
        for p in snap.processes:
            procs_by_uid.setdefault(p.uid, []).append(p)
            procs_by_user.setdefault(p.user, []).append(p)

        # Pick one primary session per UID so multi-session users do not double-count resources
        primary_sid_for_uid: dict[int, str] = {}
        status_rank = {"Active": 0, "Online": 1, "Disconnected": 2}
        for u in sorted(self._user_sessions, key=lambda s: (status_rank.get(s.status, 3), s.session_id)):
            if u.uid not in primary_sid_for_uid:
                primary_sid_for_uid[u.uid] = u.session_id

        entries: list[tuple[backend.UserSessionItem, list[backend.ProcessInfo], float, int, float, float, float]] = []
        flt = self._filter_text
        for u in self._user_sessions:
            if primary_sid_for_uid.get(u.uid) == u.session_id:
                u_procs = procs_by_uid.get(u.uid) or procs_by_user.get(u.user) or []
            else:
                u_procs = []

            if flt:
                user_hit = (
                    flt in u.user.lower()
                    or flt in u.session_id.lower()
                    or flt in u.status.lower()
                    or flt in u.session_type.lower()
                    or flt in u.client_name.lower()
                )
                matched_procs = [
                    p for p in u_procs
                    if flt in p.comm.lower() or flt in p.display_name.lower() or flt in str(p.pid)
                ]
                if not user_hit and not matched_procs:
                    continue
                if not user_hit:
                    u_procs = matched_procs

            cpu_sum = sum(p.cpu_pct for p in u_procs)
            mem_sum = sum(p.mem_bytes for p in u_procs)
            mem_pct_sum = (mem_sum * 100.0 / snap.memory.total_bytes) if snap.memory.total_bytes > 0 else 0.0
            disk_sum = sum(p.disk_bps for p in u_procs)
            net_sum = sum(p.net_bps for p in u_procs)
            entries.append((u, u_procs, cpu_sum, mem_sum, mem_pct_sum, disk_sum, net_sum))

        sk, s_asc = self._users_sort

        def sort_key_fn(item: tuple[backend.UserSessionItem, list[backend.ProcessInfo], float, int, float, float, float]) -> Any:
            u, _ps, cpu_s, mem_s, _mp, disk_s, net_s = item
            if sk == "user":
                return u.user.lower()
            if sk == "sid":
                return (0, int(u.session_id)) if u.session_id.isdigit() else (1, u.session_id)
            if sk == "status":
                return status_rank.get(u.status, 3)
            if sk == "session":
                return u.session_type.lower()
            if sk == "cpu":
                return cpu_s
            if sk == "memory":
                return mem_s
            if sk == "disk":
                return disk_s
            if sk == "network":
                return net_s
            return u.user.lower()

        entries.sort(key=sort_key_fn, reverse=(not s_asc))

        total_disk_bps = max(
            sum(d.read_bps + d.write_bps for d in snap.disks),
            sum(p.disk_bps for p in snap.processes),
        )
        total_net_bps = max(
            sum(n.send_bps + n.recv_bps for n in snap.networks),
            sum(p.net_bps for p in snap.processes),
        )

        rows: list[TableRow] = []
        for u, u_procs, cpu_s, mem_s, mem_pct_s, disk_s, net_s in entries:
            sid_key = f"{u.user}:{u.session_id}"
            expandable = len(u_procs) > 0
            expanded = expandable and (sid_key in self._expanded_users)

            st_key = (
                "status.active"
                if u.status == "Active"
                else ("status.disconnected" if u.status == "Disconnected" else "status.online")
            )
            colors: dict[str, tuple[float, float, float, float]] = {}
            if u.status == "Active":
                colors["status"] = (0.08, 0.42, 0.16, 1.0)
            elif u.status == "Disconnected":
                colors["status"] = (0.48, 0.48, 0.48, 1.0)

            mem_txt = f"{mem_pct_s:.1f}%" if self.mem_as_percent else backend.format_mb(mem_s)
            disk_mb = disk_s / (1024.0 * 1024.0)
            net_mbps = net_s / 1_000_000.0
            display_user = (
                f"{u.user} ({u.client_name})"
                if u.client_name and u.client_name not in ("—", "localhost")
                else u.user
            )

            rows.append(TableRow(
                row_id=f"usr:{sid_key}",
                kind="group",
                cells={
                    "user": display_user,
                    "sid": u.session_id,
                    "status": self._t(st_key),
                    "session": u.session_type,
                    "cpu": f"{cpu_s:.1f}%",
                    "memory": mem_txt,
                    "disk": self._format_disk_cell(disk_s, snap, total_disk_bps),
                    "network": self._format_net_cell(net_s, snap, total_net_bps),
                },
                heats={
                    "cpu": min(1.0, cpu_s / 45.0),
                    "memory": min(1.0, mem_s / max(1, snap.memory.total_bytes * 0.35)),
                    "disk": min(1.0, disk_mb / 40.0),
                    "network": min(1.0, net_mbps / 25.0),
                },
                cell_colors=colors,
                icon_name="system-users",
                icon_fallback="user",
                indent=0,
                expandable=expandable,
                expanded=expanded,
                count_suffix=f" ({len(u_procs)})" if expandable else "",
                payload=u,
            ))

            if expanded:
                child_list = sorted(u_procs, key=lambda p: (p.cpu_pct, p.mem_bytes), reverse=True)
                for p in child_list:
                    pmem_txt = f"{p.mem_pct:.1f}%" if self.mem_as_percent else backend.format_mb(p.mem_bytes)
                    pdisk_mb = p.disk_bps / (1024.0 * 1024.0)
                    pnet_mbps = p.net_bps / 1_000_000.0
                    fb = "app" if p.category == "apps" else ("sys" if p.category == "system" else "bg")
                    rows.append(TableRow(
                        row_id=f"usrpid:{u.session_id}:{p.pid}",
                        kind="child",
                        cells={
                            "user": p.display_name if p.display_name != p.comm else p.comm,
                            "sid": str(p.pid),
                            "status": self._t("status.suspended") if p.is_suspended else "",
                            "session": p.comm,
                            "cpu": f"{p.cpu_pct:.1f}%",
                            "memory": pmem_txt,
                            "disk": self._format_disk_cell(p.disk_bps, snap, total_disk_bps),
                            "network": self._format_net_cell(p.net_bps, snap, total_net_bps),
                        },
                        heats={
                            "cpu": min(1.0, p.cpu_pct / 45.0),
                            "memory": min(1.0, p.mem_bytes / max(1, snap.memory.total_bytes * 0.25)),
                            "disk": min(1.0, pdisk_mb / 40.0),
                            "network": min(1.0, pnet_mbps / 25.0),
                        },
                        icon_name=p.icon_name if p.category == "apps" else "",
                        icon_fallback=fb,
                        indent=1,
                        expandable=False,
                        payload=p,
                    ))

        self.users_table.set_rows(rows)
        self._sync_footer_action()

    def _render_details_table(self, snap: backend.TelemetrySnapshot) -> None:
        flt = self._filter_text
        procs = snap.processes
        if flt:
            procs = [
                p for p in procs
                if flt in p.comm.lower() or flt in str(p.pid) or flt in p.user.lower() or flt in p.cmdline.lower()
            ]
        sk, s_asc = self._details_sort

        def key_fn(p: backend.ProcessInfo) -> Any:
            if sk == "name":
                return p.comm.lower()
            if sk == "pid":
                return p.pid
            if sk == "ppid":
                return p.ppid
            if sk == "status":
                return p.state
            if sk == "user":
                return p.user.lower()
            if sk == "cpu":
                return p.cpu_pct
            if sk == "memory":
                return p.mem_bytes
            if sk == "threads":
                return p.threads
            if sk == "handles":
                return p.handles
            if sk == "nice":
                return p.nice
            return p.description.lower()

        procs = sorted(procs, key=key_fn, reverse=(not s_asc))
        rows: list[TableRow] = []
        for p in procs:
            st_lbl = self._t("status.suspended") if p.state == "T" else (
                self._t("status.zombie") if p.state == "Z" else self._t("status.running")
            )
            mem_k = f"{p.mem_bytes // 1024:,} K"
            fb = "app" if p.category == "apps" else ("sys" if p.category == "system" else "bg")
            rows.append(TableRow(
                row_id=f"det:{p.pid}",
                kind="item",
                cells={
                    "name": p.comm,
                    "pid": str(p.pid),
                    "ppid": str(p.ppid),
                    "status": st_lbl,
                    "user": p.user,
                    "cpu": f"{round(p.cpu_pct):02d}" if p.cpu_pct < 10 else f"{round(p.cpu_pct)}",
                    "memory": mem_k,
                    "threads": str(p.threads),
                    "handles": str(p.handles),
                    "nice": _nice_to_label(p.nice, self.i18n),
                    "description": p.description or p.cmdline,
                },
                icon_name=p.icon_name if p.category == "apps" else "",
                icon_fallback=fb,
                payload=p,
            ))
        self.details_table.set_rows(rows)
        self._sync_footer_action()

    def _reload_startup(self) -> None:
        if self._destroyed:
            return
        self._startup_loaded = True
        self._startup_req_seq += 1
        seq = self._startup_req_seq

        def _worker() -> None:
            if self._destroyed:
                return
            items = self.telemetry.list_startup_items()
            # Show real systemd boot time in Win10's "Last BIOS time" slot
            boot_txt = ""
            try:
                out = subprocess.check_output(
                    ["systemd-analyze", "time"],
                    stderr=subprocess.DEVNULL,
                    text=True,
                    timeout=1.0,
                    env=backend._c_env(),
                )
                if "=" in out:
                    boot_txt = out.split("=")[-1].strip().splitlines()[0]
            except Exception:
                pass
            GLib.idle_add(self._on_startup_loaded, seq, items, boot_txt)

        threading.Thread(target=_worker, daemon=True).start()

    def _on_startup_loaded(self, seq: int, items: list[backend.StartupItem], boot_txt: str) -> bool:
        if self._destroyed or seq != self._startup_req_seq:
            return False
        self._startup_items = items
        if boot_txt:
            self.lbl_startup_bios.set_text(f"{self._t('startup.last_bios')} {boot_txt}")
            self.lbl_startup_bios.set_visible(True)
        else:
            self.lbl_startup_bios.set_visible(False)
        if self.active_tab == "startup":
            self._render_startup_table()
        return False

    def _render_startup_table(self) -> None:
        flt = self._filter_text
        items = self._startup_items
        if flt:
            items = [it for it in items if flt in it.name.lower() or flt in it.publisher.lower() or flt in it.command.lower()]
        sk, s_asc = self._startup_sort

        def key_fn(it: backend.StartupItem) -> Any:
            if sk == "name":
                return it.name.lower()
            if sk == "publisher":
                return it.publisher.lower()
            if sk == "status":
                return 0 if it.enabled else 1
            if sk == "impact":
                order = {"high": 0, "medium": 1, "low": 2, "none": 3}
                return order.get(it.impact, 4)
            return it.command.lower()

        items = sorted(items, key=key_fn, reverse=(not s_asc))
        rows: list[TableRow] = []
        for it in items:
            imp_lbl = self._t(f"impact.{it.impact}")
            colors: dict[str, tuple[float, float, float, float]] = {}
            if it.impact == "high":
                colors["impact"] = (0.68, 0.14, 0.14, 1.0)
            elif it.impact == "medium":
                colors["impact"] = (0.64, 0.36, 0.04, 1.0)
            elif it.impact == "low":
                colors["impact"] = (0.14, 0.45, 0.22, 1.0)
            else:
                colors["impact"] = (0.45, 0.45, 0.45, 1.0)
            if not it.enabled:
                colors["status"] = (0.45, 0.45, 0.45, 1.0)
            rows.append(TableRow(
                row_id=f"st:{it.filename}",
                kind="item",
                cells={
                    "name": it.name,
                    "publisher": it.publisher,
                    "status": self._t("status.enabled") if it.enabled else self._t("status.disabled"),
                    "impact": imp_lbl,
                    "command": it.command,
                },
                cell_colors=colors,
                icon_name=it.icon_name,
                icon_fallback="app",
                payload=it,
            ))
        self.startup_table.set_rows(rows)
        self._sync_footer_action()

    def _load_services_async(self) -> None:
        self._services_loaded = True

        def worker() -> None:
            items = self.telemetry.list_services()
            GLib.idle_add(self._on_services_loaded, items)

        threading.Thread(target=worker, daemon=True).start()

    def _on_services_loaded(self, items: list[backend.ServiceItem]) -> bool:
        if self._destroyed:
            return False
        self._service_items = items
        if self.active_tab == "services":
            self._render_services_table()
        return False

    def _render_services_table(self) -> None:
        flt = self._filter_text
        items = self._service_items
        if flt:
            items = [s for s in items if flt in s.name.lower() or flt in s.description.lower() or flt in str(s.pid)]
        sk, s_asc = self._services_sort

        def key_fn(s: backend.ServiceItem) -> Any:
            if sk == "name":
                return s.name.lower()
            if sk == "pid":
                return s.pid
            if sk == "description":
                return s.description.lower()
            if sk == "status":
                return s.status
            if sk == "startup":
                return s.startup_state
            return s.group

        items = sorted(items, key=key_fn, reverse=(not s_asc))
        rows: list[TableRow] = []
        for s in items:
            st_key = f"status.{s.status}" if s.status in ("running", "stopped", "failed", "starting") else "status.stopped"
            colors: dict[str, tuple[float, float, float, float]] = {}
            if s.status == "failed":
                colors["status"] = (0.72, 0.12, 0.12, 1.0)
            elif s.status == "running":
                colors["status"] = (0.08, 0.42, 0.16, 1.0)
            rows.append(TableRow(
                row_id=f"svc:{s.unit}",
                kind="item",
                cells={
                    "name": s.name,
                    "pid": str(s.pid) if s.pid > 0 else "",
                    "description": s.description,
                    "status": self._t(st_key),
                    "startup": s.startup_state,
                    "group": s.group,
                },
                cell_colors=colors,
                icon_name="",
                icon_fallback="svc",
                payload=s,
            ))
        self.services_table.set_rows(rows)
        self._sync_footer_action()

    # -----------------------------------------------------------------------
    # Rendering: Performance Sidebar + Active Hardware Detail Pane
    # -----------------------------------------------------------------------

    def _sync_perf_sidebar_cards(self, snap: backend.TelemetrySnapshot) -> None:
        desired: list[tuple[str, str]] = [("cpu", "cpu"), ("memory", "memory")]
        for d in snap.disks:
            desired.append((f"disk:{d.dev_name}", "disk"))
        for n in snap.networks:
            desired.append((f"net:{n.iface}", "network"))
        for g in snap.gpus:
            desired.append((f"gpu:{g.index}", "gpu"))

        keys = [k for k, _ in desired]
        if keys != self._perf_sidebar_keys:
            child = self.perf_sidebar.get_first_child()
            while child is not None:
                nxt = child.get_next_sibling()
                self.perf_sidebar.remove(child)
                child = nxt
            self._perf_cards.clear()
            self._perf_sidebar_keys = keys

            for key, theme in desired:
                btn = Gtk.Button()
                btn.add_css_class("flat")
                btn.add_css_class("win10-perf-card")
                row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=9)
                spark = SparklineCanvas(theme)
                row.append(spark)
                tbox = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=1)
                tbox.set_valign(Gtk.Align.CENTER)
                tbox.set_hexpand(True)
                ltitle = Gtk.Label(label="")
                ltitle.add_css_class("win10-card-title")
                ltitle.set_halign(Gtk.Align.START)
                ltitle.set_ellipsize(Pango.EllipsizeMode.END)
                lsub1 = Gtk.Label(label="")
                lsub1.add_css_class("win10-card-sub")
                lsub1.set_halign(Gtk.Align.START)
                lsub1.set_ellipsize(Pango.EllipsizeMode.END)
                lsub2 = Gtk.Label(label="")
                lsub2.add_css_class("win10-card-sub")
                lsub2.set_halign(Gtk.Align.START)
                lsub2.set_ellipsize(Pango.EllipsizeMode.END)
                tbox.append(ltitle)
                tbox.append(lsub1)
                tbox.append(lsub2)
                row.append(tbox)
                btn.set_child(row)
                btn.connect("clicked", lambda _b, k=key: self._select_perf_card(k))
                self.perf_sidebar.append(btn)
                self._perf_cards[key] = {
                    "btn": btn,
                    "spark": spark,
                    "title": ltitle,
                    "sub1": lsub1,
                    "sub2": lsub2,
                }

            if self._initial_perf_card:
                self._select_perf_card_prefix(self._initial_perf_card, persist=False)
                self._initial_perf_card = None
            else:
                if self._selected_perf_key not in self._perf_cards:
                    self._selected_perf_key = "cpu"
                self._select_perf_card(self._selected_perf_key, persist=False)

    def _select_perf_card_prefix(self, spec: str, persist: bool = True) -> None:
        cand = (spec or "").strip().lower()
        if not cand or not self._perf_cards:
            return
        target: str | None = None
        if cand in self._perf_cards:
            target = cand
        else:
            prefix_map = {"disk": "disk:", "network": "net:", "net": "net:", "gpu": "gpu:"}
            pfx = prefix_map.get(cand, cand)
            for k in self._perf_sidebar_keys:
                if k == pfx or k.startswith(pfx):
                    target = k
                    break
        if target is not None:
            self._select_perf_card(target, persist=persist)

    def _select_perf_card(self, key: str, persist: bool = True) -> None:
        self._selected_perf_key = key
        for k, info in self._perf_cards.items():
            if k == key:
                info["btn"].add_css_class("selected")
            else:
                info["btn"].remove_css_class("selected")

        if key == "cpu":
            self.perf_detail_stack.set_visible_child_name("cpu")
        elif key == "memory":
            self.perf_detail_stack.set_visible_child_name("memory")
        elif key.startswith("disk:"):
            self.perf_detail_stack.set_visible_child_name("disk")
        elif key.startswith("net:"):
            self.perf_detail_stack.set_visible_child_name("network")
        elif key.startswith("gpu:"):
            self.perf_detail_stack.set_visible_child_name("gpu")

        if persist:
            self._schedule_save_prefs()
        if self._snapshot is not None:
            self._render_performance(self._snapshot)

    def _render_performance(self, snap: backend.TelemetrySnapshot) -> None:
        self._sync_perf_sidebar_cards(snap)

        # 1. Update Sidebar Cards
        c = self._perf_cards.get("cpu")
        if c:
            c["title"].set_text(self._t("perf.cpu"))
            c["sub1"].set_text(f"{round(snap.cpu.total_pct)}%  {snap.cpu.cur_speed_ghz:.2f} GHz")
            c["sub2"].set_visible(False)
            c["spark"].update_data(self.cpu_hist, 100.0)

        m = self._perf_cards.get("memory")
        if m:
            m["title"].set_text(self._t("perf.memory"))
            m["sub1"].set_text(
                f"{backend.format_gb(snap.memory.in_use_bytes)}/{backend.format_gb(snap.memory.total_bytes)} ({round(snap.memory.in_use_pct)}%)"
            )
            m["sub2"].set_visible(False)
            tot_gb = max(0.5, snap.memory.total_bytes / (1024.0 ** 3))
            m["spark"].update_data(self.mem_hist, tot_gb)

        for d in snap.disks:
            card = self._perf_cards.get(f"disk:{d.dev_name}")
            if not card:
                continue
            card["title"].set_text(f"{self._t('perf.disk')} {d.index} ({d.mount_label})")
            card["sub1"].set_text(d.disk_type)
            card["sub2"].set_text(f"{round(d.active_pct)}%")
            card["sub2"].set_visible(True)
            adq = self.disk_hist.get(d.dev_name, (_zero_dq(),))[0]
            card["spark"].update_data(adq, 100.0)

        for n in snap.networks:
            card = self._perf_cards.get(f"net:{n.iface}")
            if not card:
                continue
            lbl_kind = self._t("perf.wifi") if n.kind == "Wi-Fi" else self._t("perf.ethernet")
            card["title"].set_text(f"{lbl_kind} ({n.iface})")
            card["sub1"].set_text(f"S: {backend.format_net_bits(n.send_bps)}")
            card["sub2"].set_text(f"R: {backend.format_net_bits(n.recv_bps)}")
            card["sub2"].set_visible(True)
            rdq, sdq = self.net_hist.get(n.iface, (_zero_dq(), _zero_dq()))
            peak = max(max(rdq, default=0.0), max(sdq, default=0.0), 100_000.0)
            scale_lim, _ = pick_network_scale(peak)
            card["spark"].update_data(rdq, scale_lim, secondary=sdq)

        for g in snap.gpus:
            card = self._perf_cards.get(f"gpu:{g.index}")
            if not card:
                continue
            card["title"].set_text(f"{self._t('perf.gpu')} {g.index}")
            card["sub1"].set_text(g.name)
            temp_s = f" ({round(g.temp_c)} °C)" if g.temp_c is not None else ""
            card["sub2"].set_text(f"{round(g.util_pct)}%{temp_s}")
            card["sub2"].set_visible(True)
            d3 = self.gpu_hist.get(g.index, (_zero_dq(),))[0]
            card["spark"].update_data(d3, 100.0)

        # 2. Update Active Right Detail Pane
        sel = self._selected_perf_key
        if sel == "cpu":
            self._render_perf_cpu(snap)
        elif sel == "memory":
            self._render_perf_memory(snap)
        elif sel.startswith("disk:"):
            dev = sel.split(":", 1)[1]
            d = next((x for x in snap.disks if x.dev_name == dev), None)
            if d:
                self._render_perf_disk(d)
        elif sel.startswith("net:"):
            iface = sel.split(":", 1)[1]
            n = next((x for x in snap.networks if x.iface == iface), None)
            if n:
                self._render_perf_net(n)
        elif sel.startswith("gpu:"):
            try:
                idx = int(sel.split(":", 1)[1])
            except ValueError:
                idx = -1
            g = next((x for x in snap.gpus if x.index == idx), None)
            if g:
                self._render_perf_gpu(g)

    def _render_perf_cpu(self, snap: backend.TelemetrySnapshot) -> None:
        cpu = snap.cpu
        self.cpu_hdr_title.set_text(self._t("perf.cpu"))
        self.cpu_hdr_model.set_text(cpu.model_name)

        if self.cpu_logical_view:
            self.cpu_graph_stack.set_visible_child_name("logical")
            self.cpu_cores_graph.update_data(
                self.core_hist,
                self.core_kern_hist,
                self.cpu_show_kernel,
                self._tick_count,
                self._t("perf.util_axis"),
                self._t("perf.60s"),
            )
        else:
            self.cpu_graph_stack.set_visible_child_name("overall")
            self.cpu_overall_graph.update_data(
                self.cpu_hist,
                100.0,
                scroll_tick=self._tick_count,
                kernel=self.cpu_kern_hist,
                show_kernel=self.cpu_show_kernel,
                label_tl=self._t("perf.util_axis"),
                label_tr="100%",
                label_bl=self._t("perf.60s"),
                label_br="0",
            )

        self.cpu_stat_refs["perf.utilization"][1].set_text(f"{round(cpu.total_pct)}%")
        self.cpu_stat_refs["perf.speed"][1].set_text(f"{cpu.cur_speed_ghz:.2f} GHz")
        self.cpu_stat_refs["perf.processes"][1].set_text(str(cpu.processes))
        self.cpu_stat_refs["perf.threads"][1].set_text(str(cpu.threads))
        self.cpu_stat_refs["perf.handles"][1].set_text(f"{cpu.handles:,}")
        self.cpu_stat_refs["perf.uptime"][1].set_text(backend.format_uptime(cpu.uptime_seconds))

        self.cpu_spec_refs["perf.base_speed"][1].set_text(f"{cpu.base_speed_ghz:.2f} GHz" if cpu.base_speed_ghz else "—")
        self.cpu_spec_refs["perf.sockets"][1].set_text(str(cpu.sockets))
        self.cpu_spec_refs["perf.cores"][1].set_text(str(cpu.physical_cores))
        self.cpu_spec_refs["perf.logical_procs"][1].set_text(str(cpu.logical_processors))
        self.cpu_spec_refs["perf.virtualization"][1].set_text(
            self._t("perf.enabled") if cpu.virtualization == "Enabled" else self._t("perf.disabled")
        )
        self.cpu_spec_refs["perf.l1_cache"][1].set_text(cpu.l1_cache)
        self.cpu_spec_refs["perf.l2_cache"][1].set_text(cpu.l2_cache)
        self.cpu_spec_refs["perf.l3_cache"][1].set_text(cpu.l3_cache)

    def _render_perf_memory(self, snap: backend.TelemetrySnapshot) -> None:
        m = snap.memory
        tot_gb = max(0.5, m.total_bytes / (1024.0 ** 3))
        self.mem_hdr_title.set_text(self._t("perf.memory"))
        self.mem_hdr_model.set_text(f"{tot_gb:.1f} GB")

        self.mem_graph.update_data(
            self.mem_hist,
            tot_gb,
            scroll_tick=self._tick_count,
            label_tl=self._t("perf.mem_axis"),
            label_tr=f"{tot_gb:.1f} GB",
            label_bl=self._t("perf.60s"),
            label_br="0",
        )
        self.mem_comp_bar.update_data(
            self._t("perf.mem_comp"),
            m.total_bytes,
            m.in_use_bytes,
            m.dirty_bytes,
            m.cached_bytes,
            m.free_bytes,
            (
                self._t("perf.comp_in_use"),
                self._t("perf.comp_modified"),
                self._t("perf.comp_standby"),
                self._t("perf.comp_free"),
            ),
        )

        self.mem_stat_refs["perf.in_use"][1].set_text(backend.format_gb(m.in_use_bytes))
        self.mem_stat_refs["perf.available"][1].set_text(backend.format_gb(m.available_bytes))
        self.mem_stat_refs["perf.committed"][1].set_text(
            f"{backend.format_gb(m.committed_bytes)}/{backend.format_gb(m.commit_limit_bytes)}"
        )
        self.mem_stat_refs["perf.cached"][1].set_text(backend.format_gb(m.cached_bytes))
        self.mem_stat_refs["perf.paged_pool"][1].set_text(backend.format_bytes(m.paged_pool_bytes))
        self.mem_stat_refs["perf.non_paged_pool"][1].set_text(backend.format_bytes(m.non_paged_pool_bytes))

        self.mem_spec_refs["perf.mem_speed"][1].set_text(m.speed_mhz)
        self.mem_spec_refs["perf.slots_used"][1].set_text(m.slots_used)
        self.mem_spec_refs["perf.form_factor"][1].set_text(m.form_factor)
        swap_s = f"{backend.format_gb(m.swap_used_bytes)} / {backend.format_gb(m.swap_total_bytes)}" if m.swap_total_bytes > 0 else "0 GB"
        self.mem_spec_refs["perf.swap_used"][1].set_text(swap_s)

    def _render_perf_disk(self, d: backend.DiskSnapshot) -> None:
        self.disk_hdr_title.set_text(f"{self._t('perf.disk')} {d.index} ({d.mount_label})")
        self.disk_hdr_model.set_text(d.model)

        adq, rdq, wdq = self.disk_hist.get(d.dev_name, (_zero_dq(), _zero_dq(), _zero_dq()))
        self.disk_active_graph.update_data(
            adq,
            100.0,
            scroll_tick=self._tick_count,
            label_tl=self._t("perf.active_axis"),
            label_tr="100%",
            label_bl=self._t("perf.60s"),
            label_br="0",
        )
        peak_io = max(max(rdq, default=0.0), max(wdq, default=0.0), 100 * 1024.0)
        lim, lim_lbl = pick_disk_scale(peak_io)
        self.disk_xfer_graph.update_data(
            rdq,
            lim,
            scroll_tick=self._tick_count,
            secondary=wdq,
            label_tl=self._t("perf.disk_xfer"),
            label_tr=lim_lbl,
            label_bl=self._t("perf.60s"),
            label_br="0",
        )

        self.disk_stat_refs["perf.active_time"][1].set_text(f"{round(d.active_pct)}%")
        self.disk_stat_refs["perf.avg_response"][1].set_text(f"{d.avg_response_ms:.1f} ms")
        self.disk_stat_refs["perf.read_speed"][1].set_text(backend.format_bps_rate(d.read_bps))
        self.disk_stat_refs["perf.write_speed"][1].set_text(backend.format_bps_rate(d.write_bps))

        self.disk_spec_refs["perf.capacity"][1].set_text(backend.format_gb(d.capacity_bytes, 0))
        self.disk_spec_refs["perf.formatted"][1].set_text(backend.format_gb(d.formatted_bytes, 0))
        self.disk_spec_refs["perf.system_disk"][1].set_text(self._t("perf.yes") if d.is_system_disk else self._t("perf.no"))
        self.disk_spec_refs["perf.page_file"][1].set_text(self._t("perf.yes") if d.has_pagefile else self._t("perf.no"))
        self.disk_spec_refs["perf.disk_type"][1].set_text(d.disk_type)
        self.disk_spec_refs["perf.mounts"][1].set_text(d.mount_label)

    def _render_perf_net(self, n: backend.NetSnapshot) -> None:
        lbl_kind = self._t("perf.wifi") if n.kind == "Wi-Fi" else self._t("perf.ethernet")
        self.net_hdr_title.set_text(lbl_kind)
        self.net_hdr_model.set_text(n.adapter_name)

        rdq, sdq = self.net_hist.get(n.iface, (_zero_dq(), _zero_dq()))
        peak = max(max(rdq, default=0.0), max(sdq, default=0.0), 100_000.0)
        lim, lim_lbl = pick_network_scale(peak)
        self.net_graph.update_data(
            rdq,
            lim,
            scroll_tick=self._tick_count,
            secondary=sdq,
            label_tl=self._t("perf.throughput"),
            label_tr=lim_lbl,
            label_bl=self._t("perf.60s"),
            label_br="0",
        )

        self.net_stat_refs["perf.send"][1].set_text(backend.format_net_bits(n.send_bps))
        self.net_stat_refs["perf.receive"][1].set_text(backend.format_net_bits(n.recv_bps))

        self.net_spec_refs["perf.adapter_name"][1].set_text(n.iface)
        self.net_spec_refs["perf.conn_type"][1].set_text(lbl_kind)
        self.net_spec_refs["perf.link_speed"][1].set_text(f"{n.speed_mbps} Mbps" if n.speed_mbps else "—")
        self.net_spec_refs["perf.ipv4"][1].set_text(n.ipv4)
        self.net_spec_refs["perf.ipv6"][1].set_text(n.ipv6)
        self.net_spec_refs["perf.mac"][1].set_text(n.mac)

    def _render_perf_gpu(self, g: backend.GpuSnapshot) -> None:
        self.gpu_hdr_title.set_text(f"{self._t('perf.gpu')} {g.index}")
        self.gpu_hdr_model.set_text(g.name)

        d3, dc, dd, de, dv, ds = self.gpu_hist.get(
            g.index,
            (_zero_dq(), _zero_dq(), _zero_dq(), _zero_dq(), _zero_dq(), _zero_dq()),
        )
        self.gpu_g_3d.update_data(d3, 100.0, scroll_tick=self._tick_count, label_tl=self._t("perf.gpu_3d"), label_tr=f"{round(g.engine_3d_pct)}%")
        self.gpu_g_copy.update_data(dc, 100.0, scroll_tick=self._tick_count, label_tl=self._t("perf.gpu_copy"), label_tr=f"{round(g.engine_copy_pct)}%")
        self.gpu_g_dec.update_data(dd, 100.0, scroll_tick=self._tick_count, label_tl=self._t("perf.gpu_decode"), label_tr=f"{round(g.engine_decode_pct)}%")
        self.gpu_g_enc.update_data(de, 100.0, scroll_tick=self._tick_count, label_tl=self._t("perf.gpu_encode"), label_tr=f"{round(g.engine_encode_pct)}%")

        vram_tot_gb = max(0.5, g.vram_total_bytes / (1024.0 ** 3))
        vram_max_lbl = backend.format_gb(g.vram_total_bytes) if g.vram_total_bytes > 0 else "—"
        self.gpu_vram_graph.update_data(
            dv,
            vram_tot_gb,
            scroll_tick=self._tick_count,
            label_tl=self._t("perf.gpu_vram"),
            label_tr=vram_max_lbl,
        )

        shared_tot_gb = max(0.5, g.shared_total_bytes / (1024.0 ** 3))
        shared_max_lbl = backend.format_gb(g.shared_total_bytes) if g.shared_total_bytes > 0 else "—"
        self.gpu_shared_graph.update_data(
            ds,
            shared_tot_gb,
            scroll_tick=self._tick_count,
            label_tl=self._t("perf.gpu_shared"),
            label_tr=shared_max_lbl,
        )

        self.gpu_stat_refs["perf.utilization"][1].set_text(f"{round(g.util_pct)}%")
        vram_s = f"{backend.format_gb(g.vram_used_bytes)}/{backend.format_gb(g.vram_total_bytes)}" if g.vram_total_bytes > 0 else "—"
        self.gpu_stat_refs["perf.gpu_vram"][1].set_text(vram_s)
        self.gpu_stat_refs["perf.gpu_shared"][1].set_text(
            f"{backend.format_gb(g.shared_used_bytes)}/{backend.format_gb(g.shared_total_bytes)}"
        )
        self.gpu_stat_refs["perf.gpu_temp"][1].set_text(f"{round(g.temp_c)} °C" if g.temp_c is not None else "—")
        self.gpu_spec_refs["perf.driver_ver"][1].set_text(g.driver_version)
        self.gpu_spec_refs["perf.pci_bus"][1].set_text(g.pci_bus)

    # -----------------------------------------------------------------------
    # Sorting & Tree Expand Callbacks
    # -----------------------------------------------------------------------

    def _on_proc_sort(self, key: str, asc: bool) -> None:
        self._proc_sort = (key, asc)
        self._render_active_tables()

    def _on_startup_sort(self, key: str, asc: bool) -> None:
        self._startup_sort = (key, asc)
        self._render_startup_table()

    def _on_users_sort(self, key: str, asc: bool) -> None:
        self._users_sort = (key, asc)
        self._render_active_tables()

    def _on_details_sort(self, key: str, asc: bool) -> None:
        self._details_sort = (key, asc)
        self._render_active_tables()

    def _on_services_sort(self, key: str, asc: bool) -> None:
        self._services_sort = (key, asc)
        self._render_services_table()

    def _on_proc_toggle_expand(self, row: TableRow) -> None:
        if isinstance(row.payload, backend.ProcessGroup):
            k = row.payload.key
            if k in self._expanded_groups:
                self._expanded_groups.remove(k)
            else:
                self._expanded_groups.add(k)
            self._render_active_tables()

    def _on_users_toggle_expand(self, row: TableRow) -> None:
        if isinstance(row.payload, backend.UserSessionItem):
            k = f"{row.payload.user}:{row.payload.session_id}"
            if k in self._expanded_users:
                self._expanded_users.remove(k)
            else:
                self._expanded_users.add(k)
            self._render_active_tables()

    def _on_users_delete_key(self, row: TableRow) -> None:
        if isinstance(row.payload, backend.ProcessInfo):
            self._kill_pid(row.payload.pid, force=False)

    # -----------------------------------------------------------------------
    # Reusable M12 Win32MenuPopover Helper (Crash-free GTK4 unparent on close)
    # -----------------------------------------------------------------------

    def _on_menubar_hover(self, btn: Gtk.Button, handler: Callable[[Gtk.Button], None]) -> None:
        if self._active_popover is not None and self._active_menu_btn is not None and self._active_menu_btn is not btn:
            handler(btn)

    def _defer_action(self, cb: Callable[[], Any]) -> Callable[[], None]:
        return lambda fn=cb: GLib.idle_add(lambda: (fn(), False)[1])

    def _close_active_popover(self) -> None:
        pop = self._active_popover
        self._active_popover = None
        if pop is not None:
            try:
                pop.close_submenus()
            except Exception:
                pass
            try:
                pop.popdown()
            except Exception:
                pass
        if self._active_menu_btn is not None:
            try:
                self._active_menu_btn.remove_css_class("open")
            except Exception:
                pass
            self._active_menu_btn = None

    def _make_win32_menu(
        self,
        parent: Gtk.Widget,
        *,
        min_width: int = 204,
        menu_btn: Gtk.Button | None = None,
        show_accels: bool | None = None,
    ) -> Win32MenuPopover:
        self._close_active_popover()
        if show_accels is None:
            mb = self._menubar_ctrl
            resolved_accels = bool(
                menu_btn is not None
                and mb is not None
                and (mb._mnemonics_visible or mb._menubar_focused or mb._opened_by_keyboard)
            )
        else:
            resolved_accels = bool(show_accels)
        pop = Win32MenuPopover(
            parent,
            extra_class="win10-win32-menu",
            min_width=min_width,
            show_accels=resolved_accels,
        )
        pop.set_autohide(True)
        pop.set_position(Gtk.PositionType.BOTTOM)
        pop.set_halign(Gtk.Align.START)

        if menu_btn is not None:
            menu_btn.add_css_class("open")
            self._active_menu_btn = menu_btn
            specs = getattr(self, "_menubar_specs", None) or []
            btn_list = [b for b, _fn in specs]
            if menu_btn in btn_list:
                cur_idx = btn_list.index(menu_btn)

                def _nav(delta: int, idx: int = cur_idx) -> bool:
                    target_btn, target_fn = specs[(idx + delta) % len(specs)]
                    GLib.idle_add(lambda b=target_btn, fn=target_fn: (fn(b, focus_first=True), False)[1])
                    return True

                pop.set_horizontal_nav_callbacks(lambda: _nav(-1), lambda: _nav(1))

        def _cleanup(p: Win32MenuPopover, mb: Gtk.Button | None = menu_btn) -> None:
            if self._active_popover is p:
                self._active_popover = None
            if mb is not None and self._active_menu_btn is mb:
                mb.remove_css_class("open")
                self._active_menu_btn = None
            GLib.idle_add(lambda: (p.unparent() if p.get_parent() is not None else None, False)[1])

        pop.connect("closed", _cleanup)
        self._active_popover = pop
        return pop

    # -----------------------------------------------------------------------
    # Top Menu Bar Popovers (File / Options / View via Win32MenuPopover)
    # -----------------------------------------------------------------------

    def _open_file_menu(
        self,
        anchor: Gtk.Button,
        *,
        focus_first: bool = False,
        _auto_popup: bool = True,
    ) -> Win32MenuPopover:
        pop = self._make_win32_menu(anchor, min_width=210, menu_btn=anchor)
        pop.add_item(
            self._t("menu.file.run"),
            self._defer_action(self._show_run_task_dialog),
            icon_name="system-run",
        )
        pop.add_separator()
        pop.add_item(
            self._t("menu.file.exit"),
            self._defer_action(self.close),
            shortcut="Alt+F4",
        )
        if _auto_popup:
            pop.popup()
            if focus_first:
                pop.focus_first_item()
        return pop

    def _open_options_menu(
        self,
        anchor: Gtk.Button,
        *,
        focus_first: bool = False,
        _auto_popup: bool = True,
    ) -> Win32MenuPopover:
        def toggle_ontop() -> None:
            self.always_on_top = not self.always_on_top
            self._apply_always_on_top()
            self._schedule_save_prefs()
            self._sni_tray.notify_menu_changed()

        def toggle_min_use() -> None:
            self.minimize_on_use = not self.minimize_on_use
            self._schedule_save_prefs()

        def toggle_hide_min() -> None:
            self.hide_when_minimized = not self.hide_when_minimized
            if not self.hide_when_minimized and self._hidden_to_tray:
                self._restore_from_tray()
            self._schedule_save_prefs()

        def set_default_tab(tab_id: str) -> None:
            self.default_tab = tab_id if tab_id in VALID_TABS else ""
            self._schedule_save_prefs()

        def build_default_tab_submenu(sub: Win32MenuPopover) -> None:
            sub.add_item(
                self._t("menu.opt.default_tab_last"),
                self._defer_action(lambda: set_default_tab("")),
                checked=(not self.default_tab),
                radio=True,
            )
            sub.add_separator()
            for tab_id in VALID_TABS:
                sub.add_item(
                    self._t(f"tab.{tab_id}"),
                    self._defer_action(lambda tid=tab_id: set_default_tab(tid)),
                    checked=(self.default_tab == tab_id),
                    radio=True,
                )

        pop = self._make_win32_menu(anchor, min_width=220, menu_btn=anchor)
        pop.add_item(
            self._t("menu.opt.ontop"),
            self._defer_action(toggle_ontop),
            checked=self.always_on_top,
        )
        pop.add_item(
            self._t("menu.opt.min_on_use"),
            self._defer_action(toggle_min_use),
            checked=self.minimize_on_use,
        )
        pop.add_item(
            self._t("menu.opt.hide_min"),
            self._defer_action(toggle_hide_min),
            checked=self.hide_when_minimized,
        )
        pop.add_separator()
        pop.add_submenu(self._t("menu.opt.default_tab"), build_default_tab_submenu)
        if _auto_popup:
            pop.popup()
            if focus_first:
                pop.focus_first_item()
        return pop

    def _populate_display_values_submenu(self, sub: Win32MenuPopover) -> None:
        def set_unit(attr: str, as_pct: bool) -> None:
            setattr(self, attr, bool(as_pct))
            self._render_active_tables()
            self._schedule_save_prefs()

        def add_metric_sub(title_key: str, attr: str) -> None:
            def _build(leaf: Win32MenuPopover, a: str = attr) -> None:
                is_pct = bool(getattr(self, a))
                leaf.add_item(
                    self._t("menu.view.val_values"),
                    self._defer_action(lambda: set_unit(a, False)),
                    checked=(not is_pct),
                    radio=True,
                )
                leaf.add_item(
                    self._t("menu.view.val_percents"),
                    self._defer_action(lambda: set_unit(a, True)),
                    checked=is_pct,
                    radio=True,
                )

            sub.add_submenu(self._t(title_key), _build)

        add_metric_sub("col.memory", "mem_as_percent")
        add_metric_sub("col.disk", "disk_as_percent")
        add_metric_sub("col.network", "net_as_percent")

    def _open_view_menu(
        self,
        anchor: Gtk.Button,
        *,
        focus_first: bool = False,
        _auto_popup: bool = True,
    ) -> Win32MenuPopover:
        def refresh_now() -> None:
            self._sample_and_render(force=True)
            if self.active_tab == "services":
                self._load_services_async()
            elif self.active_tab == "startup":
                self._reload_startup()
            elif self.active_tab == "users":
                self._load_users_async(force=True)

        def set_speed(sp: str) -> None:
            self.update_speed = sp
            self._restart_timer()
            self._schedule_save_prefs()

        def toggle_group() -> None:
            self.group_by_type = not self.group_by_type
            self._render_active_tables()
            self._schedule_save_prefs()

        def expand_all() -> None:
            if self.active_tab == "users":
                self._expanded_users = {f"{u.user}:{u.session_id}" for u in self._user_sessions}
                self._render_active_tables()
            elif self._snapshot:
                self._expanded_groups = {g.key for g in self._snapshot.groups if len(g.children) > 1}
                self._render_active_tables()

        def collapse_all() -> None:
            if self.active_tab == "users":
                self._expanded_users.clear()
                self._render_active_tables()
            else:
                self._expanded_groups.clear()
                self._render_active_tables()

        def build_speed_submenu(sub: Win32MenuPopover) -> None:
            for sp_key, i18n_key in (
                ("high", "menu.view.speed_high"),
                ("normal", "menu.view.speed_normal"),
                ("low", "menu.view.speed_low"),
                ("paused", "menu.view.speed_paused"),
            ):
                sub.add_item(
                    self._t(i18n_key),
                    self._defer_action(lambda s=sp_key: set_speed(s)),
                    checked=(self.update_speed == sp_key),
                    radio=True,
                )

        pop = self._make_win32_menu(anchor, min_width=236, menu_btn=anchor)
        pop.add_item(
            self._t("menu.view.refresh"),
            self._defer_action(refresh_now),
            shortcut="F5",
        )
        pop.add_submenu(self._t("menu.view.speed"), build_speed_submenu)
        pop.add_separator()
        pop.add_item(
            self._t("menu.view.group_type"),
            self._defer_action(toggle_group),
            checked=self.group_by_type,
        )
        pop.add_item(self._t("menu.view.expand_all"), self._defer_action(expand_all))
        pop.add_item(self._t("menu.view.collapse_all"), self._defer_action(collapse_all))
        pop.add_separator()
        pop.add_submenu(self._t("menu.view.display_values"), self._populate_display_values_submenu)
        has_table = self.active_tab in self._table_registry()
        pop.add_item(
            self._t("ctx.select_columns"),
            self._defer_action(lambda t=self.active_tab: self._show_select_columns_dialog(t)),
            sensitive=has_table,
        )
        pop.add_separator()
        pop.add_item(
            self._t("menu.view.filter"),
            self._defer_action(lambda: self._toggle_filter_bar(not self.filter_bar.get_visible())),
            shortcut="Ctrl+F",
            checked=self.filter_bar.get_visible(),
        )
        pop.add_item(
            self._t("menu.view.summary_view"),
            self._defer_action(self._toggle_summary_view),
            checked=self.summary_view,
        )
        if _auto_popup:
            pop.popup()
            if focus_first:
                pop.focus_first_item()
        return pop

    def _on_table_header_context_menu(self, table_name: str, widget: Gtk.Widget, x: float, y: float) -> None:
        tbl = self._table_registry().get(table_name)
        if tbl is None:
            return
        pop = self._make_win32_menu(widget, min_width=216)
        for idx, col in enumerate(tbl.columns):
            if idx == 0 or col.locked:
                continue

            def _toggle(t: Win10Table = tbl, key: str = col.key, cur: bool = col.visible) -> None:
                t.set_column_visible(key, not cur)
                self._schedule_save_prefs()

            pop.add_item(col.title, self._defer_action(_toggle), checked=col.visible)
        pop.add_separator()
        if table_name in ("processes", "users"):
            pop.add_submenu(self._t("menu.view.display_values"), self._populate_display_values_submenu)
            pop.add_separator()
        pop.add_item(
            self._t("ctx.select_columns"),
            self._defer_action(lambda tn=table_name: self._show_select_columns_dialog(tn)),
            bold=True,
        )
        pop.popup_at(x, y)

    # -----------------------------------------------------------------------
    # Context Menus (Processes, Performance, Startup, Users, Details, Services)
    # -----------------------------------------------------------------------

    def _populate_priority_submenu(self, sub: Win32MenuPopover, proc: backend.ProcessInfo) -> None:
        def set_prio(val: int, pid: int = proc.pid) -> None:
            threading.Thread(
                target=lambda: self._run_bg_action(lambda: self.telemetry.set_process_nice(pid, val)),
                daemon=True,
            ).start()

        specs = (
            ("ctx.prio.realtime", -20, proc.nice <= -15),
            ("ctx.prio.high", -10, -14 <= proc.nice <= -8),
            ("ctx.prio.above", -5, -7 <= proc.nice <= -2),
            ("ctx.prio.normal", 0, -1 <= proc.nice <= 2),
            ("ctx.prio.below", 5, 3 <= proc.nice <= 10),
            ("ctx.prio.low", 15, proc.nice > 10),
        )
        for key, nice_val, is_cur in specs:
            sub.add_item(
                self._t(key),
                self._defer_action(lambda v=nice_val: set_prio(v)),
                checked=is_cur,
                radio=True,
            )

    def _on_proc_context_menu(self, row: TableRow, widget: Gtk.Widget, x: float, y: float) -> None:
        if isinstance(row.payload, backend.ProcessGroup):
            grp = row.payload
            lead = grp.children[0] if grp.children else None
            pop = self._make_win32_menu(widget, min_width=220)
            if len(grp.children) > 1:
                lbl = self._t("ctx.collapse") if row.expanded else self._t("ctx.expand")
                pop.add_item(lbl, self._defer_action(lambda r=row: self._on_proc_toggle_expand(r)), bold=True)
                pop.add_separator()
            if lead:
                pop.add_item(
                    self._t("ctx.switch_to"),
                    self._defer_action(lambda p=lead, nm=grp.display_name: self._switch_to_process(p, nm)),
                    bold=(len(grp.children) <= 1 and grp.category == "apps"),
                )
            pop.add_item(self._t("ctx.end_task"), self._defer_action(lambda g=grp: self._kill_group(g, force=False)))
            pop.add_item(self._t("ctx.force_kill"), self._defer_action(lambda g=grp: self._kill_group(g, force=True)))
            if lead:
                pop.add_item(self._t("ctx.restart_proc"), self._defer_action(lambda g=grp: self._restart_process(g)))
                pop.add_separator()
                pop.add_item(self._t("ctx.goto_details"), self._defer_action(lambda pid=lead.pid: self._goto_details_pid(pid)))
                pop.add_submenu(self._t("ctx.set_priority"), lambda sub, p=lead: self._populate_priority_submenu(sub, p))
                pop.add_item(self._t("ctx.set_affinity"), self._defer_action(lambda p=lead: self._show_affinity_dialog(p)))
                pop.add_separator()
                pop.add_item(
                    self._t("ctx.open_location"),
                    self._defer_action(lambda p=lead: self._open_location(p.exe_path)),
                    sensitive=bool(lead.exe_path),
                )
                pop.add_item(
                    self._t("ctx.search_online"),
                    self._defer_action(lambda nm=grp.display_name, cm=lead.comm: self._search_online(nm, cm)),
                )
                pop.add_item(self._t("ctx.properties"), self._defer_action(lambda p=lead: self._show_properties_dialog(p)))
            pop.popup_at(x, y)
        elif isinstance(row.payload, backend.ProcessInfo):
            p = row.payload
            pop = self._make_win32_menu(widget, min_width=220)
            pop.add_item(
                self._t("ctx.switch_to"),
                self._defer_action(lambda proc=p: self._switch_to_process(proc, proc.display_name)),
            )
            pop.add_item(self._t("ctx.end_task"), self._defer_action(lambda proc=p: self._kill_pid(proc.pid, force=False)))
            pop.add_item(self._t("ctx.force_kill"), self._defer_action(lambda proc=p: self._kill_pid(proc.pid, force=True)))
            pop.add_item(self._t("ctx.end_tree"), self._defer_action(lambda proc=p: self._kill_tree(proc.pid)))
            pop.add_item(self._t("ctx.restart_proc"), self._defer_action(lambda proc=p: self._restart_process(proc)))
            pop.add_separator()
            pop.add_item(
                self._t("ctx.resume") if p.is_suspended else self._t("ctx.suspend"),
                self._defer_action(lambda proc=p: self._suspend_resume(proc.pid, not proc.is_suspended)),
            )
            pop.add_item(self._t("ctx.goto_details"), self._defer_action(lambda pid=p.pid: self._goto_details_pid(pid)))
            pop.add_separator()
            pop.add_submenu(self._t("ctx.set_priority"), lambda sub, proc=p: self._populate_priority_submenu(sub, proc))
            pop.add_item(self._t("ctx.set_affinity"), self._defer_action(lambda proc=p: self._show_affinity_dialog(proc)))
            pop.add_separator()
            pop.add_item(
                self._t("ctx.open_location"),
                self._defer_action(lambda proc=p: self._open_location(proc.exe_path)),
                sensitive=bool(p.exe_path),
            )
            pop.add_item(
                self._t("ctx.search_online"),
                self._defer_action(lambda nm=p.display_name, cm=p.comm: self._search_online(nm, cm)),
            )
            pop.add_item(self._t("ctx.properties"), self._defer_action(lambda proc=p: self._show_properties_dialog(proc)))
            pop.popup_at(x, y)

    def _on_users_context_menu(self, row: TableRow, widget: Gtk.Widget, x: float, y: float) -> None:
        if isinstance(row.payload, backend.UserSessionItem):
            u = row.payload
            pop = self._make_win32_menu(widget, min_width=204)
            if row.expandable:
                lbl = self._t("ctx.collapse") if row.expanded else self._t("ctx.expand")
                pop.add_item(lbl, self._defer_action(lambda r=row: self._on_users_toggle_expand(r)), bold=True)
                pop.add_separator()
            pop.add_item(self._t("ctx.user.disconnect"), self._defer_action(lambda usr=u: self._run_user_session_action(usr, "disconnect")))
            pop.add_item(self._t("ctx.user.logoff"), self._defer_action(lambda usr=u: self._confirm_logoff_user(usr)))
            pop.add_separator()
            pop.add_item(self._t("ctx.user.refresh"), self._defer_action(lambda: self._load_users_async(force=True)))
            pop.popup_at(x, y)
        elif isinstance(row.payload, backend.ProcessInfo):
            p = row.payload
            pop = self._make_win32_menu(widget, min_width=220)
            pop.add_item(self._t("ctx.end_task"), self._defer_action(lambda proc=p: self._kill_pid(proc.pid, force=False)))
            pop.add_item(self._t("ctx.force_kill"), self._defer_action(lambda proc=p: self._kill_pid(proc.pid, force=True)))
            pop.add_separator()
            pop.add_item(self._t("ctx.goto_details"), self._defer_action(lambda pid=p.pid: self._goto_details_pid(pid)))
            pop.add_submenu(self._t("ctx.set_priority"), lambda sub, proc=p: self._populate_priority_submenu(sub, proc))
            pop.add_item(self._t("ctx.set_affinity"), self._defer_action(lambda proc=p: self._show_affinity_dialog(proc)))
            pop.add_separator()
            pop.add_item(
                self._t("ctx.open_location"),
                self._defer_action(lambda proc=p: self._open_location(proc.exe_path)),
                sensitive=bool(p.exe_path),
            )
            pop.add_item(self._t("ctx.properties"), self._defer_action(lambda proc=p: self._show_properties_dialog(proc)))
            pop.popup_at(x, y)

    def _on_details_context_menu(self, row: TableRow, widget: Gtk.Widget, x: float, y: float) -> None:
        if not isinstance(row.payload, backend.ProcessInfo):
            return
        p = row.payload
        pop = self._make_win32_menu(widget, min_width=220)
        pop.add_item(self._t("ctx.end_task"), self._defer_action(lambda: self._kill_pid(p.pid, force=False)))
        pop.add_item(self._t("ctx.force_kill"), self._defer_action(lambda: self._kill_pid(p.pid, force=True)))
        pop.add_item(self._t("ctx.end_tree"), self._defer_action(lambda: self._kill_tree(p.pid)))
        pop.add_separator()
        pop.add_item(
            self._t("ctx.resume") if p.is_suspended else self._t("ctx.suspend"),
            self._defer_action(lambda: self._suspend_resume(p.pid, not p.is_suspended)),
        )
        pop.add_separator()
        pop.add_submenu(self._t("ctx.set_priority"), lambda sub, proc=p: self._populate_priority_submenu(sub, proc))
        pop.add_item(self._t("ctx.set_affinity"), self._defer_action(lambda: self._show_affinity_dialog(p)))
        pop.add_separator()
        pop.add_item(
            self._t("ctx.open_location"),
            self._defer_action(lambda: self._open_location(p.exe_path)),
            sensitive=bool(p.exe_path),
        )
        pop.add_item(self._t("ctx.properties"), self._defer_action(lambda: self._show_properties_dialog(p)))
        pop.popup_at(x, y)

    def _on_startup_context_menu(self, row: TableRow, widget: Gtk.Widget, x: float, y: float) -> None:
        if not isinstance(row.payload, backend.StartupItem):
            return
        it = row.payload
        lbl = self._t("footer.disable") if it.enabled else self._t("footer.enable")
        pop = self._make_win32_menu(widget, min_width=204)
        pop.add_item(lbl, self._defer_action(lambda: self._toggle_startup_item(it)), bold=True)
        pop.add_separator()
        pop.add_item(self._t("ctx.open_location"), self._defer_action(lambda: self._open_location(it.source_path)))
        pop.popup_at(x, y)

    def _on_services_context_menu(self, row: TableRow, widget: Gtk.Widget, x: float, y: float) -> None:
        if not isinstance(row.payload, backend.ServiceItem):
            return
        svc = row.payload
        running = svc.status == "running"
        pop = self._make_win32_menu(widget, min_width=204)
        pop.add_item(self._t("ctx.svc.start"), self._defer_action(lambda: self._run_service_action(svc, "start")), sensitive=(not running))
        pop.add_item(self._t("ctx.svc.stop"), self._defer_action(lambda: self._run_service_action(svc, "stop")), sensitive=running)
        pop.add_item(self._t("ctx.svc.restart"), self._defer_action(lambda: self._run_service_action(svc, "restart")))
        pop.add_separator()
        pop.add_item(
            self._t("ctx.svc.goto_details"),
            self._defer_action(lambda: self._goto_details_pid(svc.pid)),
            sensitive=(svc.pid > 0),
        )
        pop.popup_at(x, y)

    def _open_perf_graph_context(self, widget: Gtk.Widget, x: float, y: float, is_cpu: bool = False) -> None:
        pop = self._make_win32_menu(widget, min_width=216)
        if is_cpu:
            def set_logical(val: bool) -> None:
                self.cpu_logical_view = val
                self._schedule_save_prefs()
                if self._snapshot:
                    self._render_perf_cpu(self._snapshot)

            def toggle_kern() -> None:
                self.cpu_show_kernel = not self.cpu_show_kernel
                self._schedule_save_prefs()
                if self._snapshot:
                    self._render_perf_cpu(self._snapshot)

            pop.add_item(
                self._t("ctx.perf.overall"),
                self._defer_action(lambda: set_logical(False)),
                checked=(not self.cpu_logical_view),
                radio=True,
            )
            pop.add_item(
                self._t("ctx.perf.logical"),
                self._defer_action(lambda: set_logical(True)),
                checked=self.cpu_logical_view,
                radio=True,
            )
            pop.add_separator()
            pop.add_item(
                self._t("ctx.perf.kernel"),
                self._defer_action(toggle_kern),
                checked=self.cpu_show_kernel,
            )
            pop.add_separator()
        pop.add_item(
            self._t("ctx.perf.summary"),
            self._defer_action(self._toggle_summary_view),
            checked=self.summary_view,
        )
        pop.add_item(self._t("ctx.perf.copy"), self._defer_action(self._copy_perf_summary))
        pop.popup_at(x, y)

    # -----------------------------------------------------------------------
    # Actions Execution (Non-blocking Threads + Crisp Feedback)
    # -----------------------------------------------------------------------

    def _run_bg_action(self, fn: Callable[[], tuple[bool, str]], on_done: Callable[[], None] | None = None) -> None:
        ok, err = fn()

        def _finish() -> bool:
            if self._destroyed:
                return False
            if not ok and err:
                self._show_error(err)
            if on_done:
                on_done()
            self._sample_and_render(force=True)
            return False

        GLib.idle_add(_finish)

    def _kill_from_row(self, row: TableRow, force: bool = False) -> None:
        if isinstance(row.payload, backend.ProcessGroup):
            self._kill_group(row.payload, force=force)
        elif isinstance(row.payload, backend.ProcessInfo):
            self._kill_pid(row.payload.pid, force=force)

    def _kill_group(self, grp: backend.ProcessGroup, force: bool = False) -> None:
        sig = signal.SIGKILL if force else signal.SIGTERM
        pids = [c.pid for c in grp.children]

        def work() -> tuple[bool, str]:
            ok_all, last_err = True, ""
            for pid in pids:
                ok, err = self.telemetry.signal_process(pid, sig)
                if not ok:
                    ok_all, last_err = False, err
            return ok_all, last_err

        threading.Thread(target=lambda: self._run_bg_action(work), daemon=True).start()

    def _kill_pid(self, pid: int, force: bool = False) -> None:
        sig = signal.SIGKILL if force else signal.SIGTERM
        threading.Thread(
            target=lambda: self._run_bg_action(lambda: self.telemetry.signal_process(pid, sig)),
            daemon=True,
        ).start()

    def _kill_tree(self, pid: int) -> None:
        procs = list(self._snapshot.processes) if self._snapshot else []
        threading.Thread(
            target=lambda: self._run_bg_action(lambda: self.telemetry.end_process_tree(pid, procs)),
            daemon=True,
        ).start()

    def _suspend_resume(self, pid: int, suspend: bool) -> None:
        sig = signal.SIGSTOP if suspend else signal.SIGCONT
        threading.Thread(
            target=lambda: self._run_bg_action(lambda: self.telemetry.signal_process(pid, sig)),
            daemon=True,
        ).start()

    def _toggle_startup_item(self, item: backend.StartupItem) -> None:
        ok, err = self.telemetry.set_startup_enabled(item, not item.enabled)
        if not ok and err:
            self._show_error(err)
        self._reload_startup()

    def _run_user_session_action(self, user_item: backend.UserSessionItem, action: str) -> None:
        sid = user_item.session_id
        threading.Thread(
            target=lambda: self._run_bg_action(
                lambda: self.telemetry.session_action(sid, action),
                on_done=lambda: self._load_users_async(force=True),
            ),
            daemon=True,
        ).start()

    def _confirm_logoff_user(self, user_item: backend.UserSessionItem) -> None:
        show_aero7_confirm_dialog(
            self,
            title=self._t("dlg.logoff.title"),
            heading=self._t("dlg.logoff.heading", user=user_item.user),
            message=self._t("dlg.logoff.msg", sid=user_item.session_id, user=user_item.user),
            on_confirm=lambda: self._run_user_session_action(user_item, "logoff"),
            icon_name="dialog-warning",
            title_icon="utilities-system-monitor",
            confirm_label=self._t("dlg.yes"),
            cancel_label=self._t("dlg.no"),
            default_cancel=True,
        )

    def _run_service_action(self, svc: backend.ServiceItem, action: str) -> None:
        threading.Thread(
            target=lambda: self._run_bg_action(
                lambda: self.telemetry.control_service(svc.unit, action),
                on_done=self._load_services_async,
            ),
            daemon=True,
        ).start()

    def _goto_details_pid(self, pid: int) -> None:
        if pid <= 0:
            return
        if self.compact_mode:
            self._apply_compact_mode(False)
        self._toggle_filter_bar(False)
        self._switch_tab("details")
        if self._snapshot:
            self._render_details_table(self._snapshot)
        self.details_table.select_row_id(f"det:{pid}", scroll_into_view=True)

    def _open_location(self, path: str) -> None:
        ok, err = self.telemetry.open_file_location(path)
        if not ok and err:
            self._show_error(err)
        elif self.minimize_on_use:
            self.minimize()

    def _switch_to_process(self, proc: backend.ProcessInfo, display_name: str = "") -> None:
        """Activate a process's window on Wayland via org.aero7.ShellBridge (with X11 fallback)."""
        query = (display_name or proc.display_name or proc.comm or "").strip()
        target_pid = int(proc.pid)

        def _after_bridge(ok: Any) -> None:
            if ok is True:
                if self.minimize_on_use:
                    self.minimize()
                return
            threading.Thread(
                target=lambda: self._switch_to_x11_fallback(target_pid, query, proc.comm),
                daemon=True,
            ).start()

        self._call_shell_bridge("ActivateWindow", "(si)", (query, target_pid), on_result=_after_bridge)

    def _switch_to_x11_fallback(self, pid: int, query: str, comm: str) -> None:
        activated = False
        wmctrl = shutil.which("wmctrl")
        if wmctrl:
            try:
                out = subprocess.check_output(
                    [wmctrl, "-l", "-p"],
                    stderr=subprocess.DEVNULL,
                    text=True,
                    timeout=1.5,
                )
                wid = ""
                q_low = (query or comm or "").lower()
                for line in out.splitlines():
                    parts = line.split(None, 4)
                    if len(parts) < 3:
                        continue
                    if parts[2].isdigit() and int(parts[2]) == pid:
                        wid = parts[0]
                        break
                    if not wid and q_low and len(parts) >= 5 and q_low in parts[4].lower():
                        wid = parts[0]
                if wid:
                    res = subprocess.run(
                        [wmctrl, "-i", "-a", wid],
                        stdout=subprocess.DEVNULL,
                        stderr=subprocess.DEVNULL,
                        timeout=1.5,
                    )
                    activated = res.returncode == 0
            except Exception:
                pass
        if not activated:
            xdotool = shutil.which("xdotool")
            if xdotool and pid > 0:
                try:
                    res = subprocess.run(
                        [xdotool, "search", "--pid", str(pid), "windowactivate"],
                        stdout=subprocess.DEVNULL,
                        stderr=subprocess.DEVNULL,
                        timeout=1.5,
                    )
                    activated = res.returncode == 0
                except Exception:
                    pass

        def _finish() -> bool:
            if self._destroyed:
                return False
            if activated:
                if self.minimize_on_use:
                    self.minimize()
            else:
                self._show_error(self._t("err.no_switch_window", name=query or comm or str(pid)))
            return False

        GLib.idle_add(_finish)

    @staticmethod
    def _read_proc_launch_spec(proc: backend.ProcessInfo) -> tuple[list[str], str | None]:
        argv: list[str] = []
        try:
            raw = Path(f"/proc/{proc.pid}/cmdline").read_bytes()
            if raw:
                parts = [p.decode("utf-8", errors="replace") for p in raw.split(b"\x00") if p]
                if parts:
                    argv = parts
        except OSError:
            pass
        if not argv and proc.cmdline:
            try:
                argv = shlex.split(proc.cmdline)
            except ValueError:
                argv = [proc.cmdline]
        if not argv and proc.exe_path:
            argv = [proc.exe_path]
        cwd: str | None = None
        try:
            link = os.readlink(f"/proc/{proc.pid}/cwd")
            if link and os.path.isdir(link):
                cwd = link
        except OSError:
            cwd = None
        return argv, cwd

    def _restart_process(self, target: backend.ProcessGroup | backend.ProcessInfo) -> None:
        """Terminate and relaunch a user process or process group cleanly in a background thread."""
        if isinstance(target, backend.ProcessGroup):
            ordered = sorted(target.children, key=lambda c: c.pid)
            rep = next((c for c in ordered if c.cmdline or c.exe_path), ordered[0] if ordered else None)
            pids = [c.pid for c in ordered]
            label = target.display_name
        else:
            rep = target
            pids = [target.pid]
            label = target.display_name or target.comm

        if rep is None:
            self._show_error(self._t("err.cannot_restart", name=label))
            return

        argv, cwd = self._read_proc_launch_spec(rep)
        if not argv:
            self._show_error(self._t("err.cannot_restart", name=label))
            return

        # If restarting Task Manager itself, spawn replacement before closing cleanly
        if os.getpid() in pids:
            try:
                subprocess.Popen(
                    argv,
                    cwd=cwd or str(Path.home()),
                    start_new_session=True,
                    stdin=subprocess.DEVNULL,
                    stdout=subprocess.DEVNULL,
                    stderr=subprocess.DEVNULL,
                )
                self.close()
            except OSError as exc:
                self._show_error(str(exc))
            return

        def _work() -> tuple[bool, str]:
            ok_any = False
            last_err = ""
            for pid in pids:
                ok, err = self.telemetry.signal_process(pid, signal.SIGTERM)
                if ok:
                    ok_any = True
                elif err:
                    last_err = err
            if not ok_any and last_err:
                return False, last_err
            deadline = time.monotonic() + 2.0
            while time.monotonic() < deadline:
                alive = False
                for pid in pids:
                    try:
                        os.kill(pid, 0)
                        alive = True
                        break
                    except ProcessLookupError:
                        continue
                    except PermissionError:
                        alive = True
                        break
                if not alive:
                    break
                time.sleep(0.1)
            try:
                subprocess.Popen(
                    argv,
                    cwd=cwd or str(Path.home()),
                    start_new_session=True,
                    stdin=subprocess.DEVNULL,
                    stdout=subprocess.DEVNULL,
                    stderr=subprocess.DEVNULL,
                )
                return True, ""
            except OSError as exc:
                return False, str(exc)

        threading.Thread(target=lambda: self._run_bg_action(_work), daemon=True).start()

    def _search_online(self, name: str, comm: str = "") -> None:
        base = (name or comm or "").strip()
        if not base:
            return
        query = f"{base} {comm}".strip() if (comm and comm.lower() not in base.lower()) else base
        url = f"https://www.google.com/search?q={urllib.parse.quote_plus(query)}"
        launched = False
        try:
            launched = bool(Gio.AppInfo.launch_default_for_uri(url, None))
        except Exception:
            launched = False
        if not launched:
            xdg_open = shutil.which("xdg-open")
            if xdg_open:
                try:
                    subprocess.Popen(
                        [xdg_open, url],
                        start_new_session=True,
                        stdout=subprocess.DEVNULL,
                        stderr=subprocess.DEVNULL,
                    )
                    launched = True
                except OSError:
                    pass
        if launched and self.minimize_on_use:
            self.minimize()

    def _open_resource_monitor(self) -> None:
        for cand in ("gnome-system-monitor", "missioncenter", "plasma-systemmonitor"):
            exe = shutil.which(cand)
            if exe:
                try:
                    subprocess.Popen(
                        [exe],
                        start_new_session=True,
                        stdout=subprocess.DEVNULL,
                        stderr=subprocess.DEVNULL,
                    )
                    if self.minimize_on_use:
                        self.minimize()
                    return
                except OSError:
                    pass
        self._show_resource_monitor_dialog()

    def _open_services_console(self) -> None:
        for cand in ("systemd-manager", "systemdgenie"):
            exe = shutil.which(cand)
            if exe:
                try:
                    subprocess.Popen(
                        [exe],
                        start_new_session=True,
                        stdout=subprocess.DEVNULL,
                        stderr=subprocess.DEVNULL,
                    )
                    if self.minimize_on_use:
                        self.minimize()
                    return
                except OSError:
                    pass
        self._show_services_console_dialog()

    def _copy_perf_summary(self) -> None:
        if not self._snapshot:
            return
        s = self._snapshot
        lines = [
            f"CPU: {s.cpu.model_name} | {s.cpu.total_pct:.1f}% @ {s.cpu.cur_speed_ghz:.2f} GHz",
            f"Memory: {backend.format_gb(s.memory.in_use_bytes)} / {backend.format_gb(s.memory.total_bytes)} ({s.memory.in_use_pct:.1f}%)",
        ]
        for d in s.disks:
            lines.append(
                f"Disk {d.index} ({d.mount_label}): {d.active_pct:.0f}% | R: {backend.format_bps_rate(d.read_bps)} W: {backend.format_bps_rate(d.write_bps)}"
            )
        for n in s.networks:
            lines.append(
                f"Network {n.iface}: Send {backend.format_net_bits(n.send_bps)} / Recv {backend.format_net_bits(n.recv_bps)}"
            )
        for g in s.gpus:
            lines.append(
                f"GPU {g.index} ({g.name}): {g.util_pct:.0f}% | VRAM {backend.format_gb(g.vram_used_bytes)}/{backend.format_gb(g.vram_total_bytes)}"
            )
        display = Gdk.Display.get_default()
        if display is not None:
            display.get_clipboard().set("\n".join(lines))

    # -----------------------------------------------------------------------
    # Authentic Win10 Dialogs (Run New Task, Processor Affinity, Properties)
    # -----------------------------------------------------------------------

    def _show_run_task_dialog(self) -> None:
        dlg = Aero7DialogWindow(
            self,
            title=self._t("dlg.run.title"),
            icon_name="utilities-system-monitor",
            width=360,
            modal=True,
            resizable=False,
            white_client=True,
        )
        dlg.add_css_class("win10-dialog")

        body = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=10)
        body.add_css_class("win10-dlg-body")
        body.set_vexpand(True)
        desc = Gtk.Label(label=self._t("dlg.run.desc"))
        desc.set_wrap(True)
        desc.set_xalign(0.0)
        body.append(desc)

        row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
        lbl = Gtk.Label(label=self._t("dlg.run.open"))
        entry = Gtk.Entry()
        entry.add_css_class("win10-dlg-entry")
        entry.set_hexpand(True)
        row.append(lbl)
        row.append(entry)
        body.append(row)

        chk_admin = Gtk.CheckButton(label=self._t("dlg.run.admin"))
        body.append(chk_admin)
        dlg.client_box.append(body)

        def do_run(*_args: Any) -> None:
            cmd = entry.get_text().strip()
            if not cmd:
                return
            ok, err = self.telemetry.run_new_task(cmd, as_admin=chk_admin.get_active())
            dlg.close()
            if not ok and err:
                self._show_error(err)
            elif self.minimize_on_use:
                self.minimize()

        def do_browse() -> None:
            def _on_pick(path: str | None) -> None:
                if path:
                    entry.set_text(path)

            open_file_dialog(
                dlg,
                title=self._t("dlg.run.browse"),
                initial_dir=str(Path.home()),
                filters=[
                    ("Programs (*.sh, *.AppImage, *.desktop)", "*.sh;*.AppImage;*.desktop;*"),
                    ("All Files (*.*)", "*"),
                ],
                callback=_on_pick,
            )

        entry.connect("activate", do_run)
        dlg.add_footer_buttons(
            [
                (self._t("dlg.ok"), do_run, True),
                (self._t("dlg.cancel"), dlg.close, False),
                (self._t("dlg.run.browse"), do_browse, False),
            ],
            footer_class="win10-dlg-footer",
            button_class="win10-action-btn",
        )
        dlg.present()
        entry.grab_focus()

    def _show_affinity_dialog(self, proc: backend.ProcessInfo) -> None:
        n_cpus = max(1, self._snapshot.cpu.logical_processors if self._snapshot else (os.cpu_count() or 1))
        cur_mask = self.telemetry.get_process_affinity(proc.pid)

        dlg = Aero7DialogWindow(
            self,
            title=self._t("dlg.affinity.title"),
            icon_name="utilities-system-monitor",
            width=300,
            height=290,
            modal=True,
            resizable=True,
            white_client=True,
        )
        dlg.add_css_class("win10-dialog")

        body = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8)
        body.add_css_class("win10-dlg-body")
        body.set_vexpand(True)
        lbl = Gtk.Label(label=self._t("dlg.affinity.desc", name=proc.comm, pid=proc.pid))
        lbl.set_wrap(True)
        lbl.set_xalign(0.0)
        body.append(lbl)

        sc = Gtk.ScrolledWindow()
        sc.add_css_class("win10-affinity-scroll")
        sc.set_vexpand(True)
        sc.set_min_content_height(144)
        cbox = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=4)
        sc.set_child(cbox)
        body.append(sc)

        chk_all = Gtk.CheckButton(label=self._t("dlg.affinity.all"))
        chk_all.set_active(len(cur_mask) >= n_cpus)
        cbox.append(chk_all)

        cpu_checks: list[Gtk.CheckButton] = []
        syncing = [False]

        def on_all_toggled(btn: Gtk.CheckButton) -> None:
            if syncing[0]:
                return
            syncing[0] = True
            val = btn.get_active()
            for cb in cpu_checks:
                cb.set_active(val)
            syncing[0] = False

        def on_one_toggled(_btn: Gtk.CheckButton) -> None:
            if syncing[0]:
                return
            syncing[0] = True
            chk_all.set_active(all(cb.get_active() for cb in cpu_checks))
            syncing[0] = False

        chk_all.connect("toggled", on_all_toggled)
        for i in range(n_cpus):
            cb = Gtk.CheckButton(label=f"CPU {i}")
            cb.set_active(i in cur_mask)
            cb.connect("toggled", on_one_toggled)
            cpu_checks.append(cb)
            cbox.append(cb)
        dlg.client_box.append(body)

        def do_apply() -> None:
            chosen = {i for i, cb in enumerate(cpu_checks) if cb.get_active()}
            if not chosen:
                self._show_error(self._t("dlg.affinity.select_one"))
                return
            dlg.close()
            threading.Thread(
                target=lambda: self._run_bg_action(lambda: self.telemetry.set_process_affinity(proc.pid, chosen)),
                daemon=True,
            ).start()

        btns = dlg.add_footer_buttons(
            [
                (self._t("dlg.ok"), do_apply, True),
                (self._t("dlg.cancel"), dlg.close, False),
            ],
            footer_class="win10-dlg-footer",
            button_class="win10-action-btn",
        )
        dlg.present()
        btns[0].grab_focus()

    def _show_properties_dialog(self, proc: backend.ProcessInfo) -> None:
        dlg = Aero7DialogWindow(
            self,
            title=f"{proc.display_name} — {self._t('dlg.props.title')}",
            icon_name="utilities-system-monitor",
            width=390,
            modal=True,
            resizable=False,
            white_client=True,
        )
        dlg.add_css_class("win10-dialog")

        body = Gtk.Grid()
        body.add_css_class("win10-dlg-body")
        body.set_row_spacing(6)
        body.set_column_spacing(14)
        body.set_vexpand(True)

        try:
            live_handles = len(os.listdir(f"/proc/{proc.pid}/fd"))
        except OSError:
            live_handles = proc.handles
        rows = [
            (self._t("col.name"), proc.display_name),
            (self._t("col.pid"), f"{proc.pid} (PPID: {proc.ppid})"),
            (self._t("col.user"), f"{proc.user} (UID: {proc.uid})"),
            (self._t("col.memory"), backend.format_mb(proc.mem_bytes)),
            (self._t("col.threads"), str(proc.threads)),
            (self._t("col.handles"), str(live_handles)),
            (self._t("col.nice"), f"{_nice_to_label(proc.nice, self.i18n)} (nice {proc.nice})"),
            (self._t("dlg.props.executable"), proc.exe_path or "—"),
            (self._t("dlg.props.cmdline"), proc.cmdline or "—"),
        ]
        for idx, (k, v) in enumerate(rows):
            lk = Gtk.Label(label=f"{k}:")
            lk.add_css_class("win10-spec-key")
            lk.set_halign(Gtk.Align.START)
            lk.set_valign(Gtk.Align.START)
            lv = Gtk.Label(label=v)
            lv.add_css_class("win10-spec-val")
            lv.set_halign(Gtk.Align.START)
            lv.set_wrap(True)
            lv.set_selectable(True)
            lv.set_max_width_chars(46)
            body.attach(lk, 0, idx, 1, 1)
            body.attach(lv, 1, idx, 1, 1)
        dlg.client_box.append(body)

        btns = dlg.add_footer_buttons(
            [(self._t("dlg.ok"), dlg.close, True)],
            footer_class="win10-dlg-footer",
            button_class="win10-action-btn",
        )
        dlg.present()
        btns[0].grab_focus()

    def _show_select_columns_dialog(self, table_name: str) -> None:
        tbl = self._table_registry().get(table_name)
        if tbl is None:
            return
        dlg = Aero7DialogWindow(
            self,
            title=self._t("dlg.columns.title"),
            icon_name="utilities-system-monitor",
            width=330,
            height=340,
            modal=True,
            resizable=True,
            white_client=True,
        )
        dlg.add_css_class("win10-dialog")

        body = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8)
        body.add_css_class("win10-dlg-body")
        body.set_vexpand(True)

        tab_title = self._t(f"tab.{table_name}") if table_name in VALID_TABS else table_name
        lbl = Gtk.Label(label=self._t("dlg.columns.desc", tab=tab_title))
        lbl.set_wrap(True)
        lbl.set_xalign(0.0)
        body.append(lbl)

        sc = Gtk.ScrolledWindow()
        sc.add_css_class("win10-affinity-scroll")
        sc.set_vexpand(True)
        sc.set_min_content_height(172)
        cbox = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=4)
        sc.set_child(cbox)
        body.append(sc)

        checks: dict[str, Gtk.CheckButton] = {}
        for idx, col in enumerate(tbl.columns):
            cb = Gtk.CheckButton(label=col.title)
            cb.set_active(bool(col.visible))
            if idx == 0 or col.locked:
                cb.set_active(True)
                cb.set_sensitive(False)
            checks[col.key] = cb
            cbox.append(cb)
        dlg.client_box.append(body)

        def do_reset() -> None:
            defaults = _DEFAULT_COL_VISIBILITY.get(table_name, {})
            for idx, col in enumerate(tbl.columns):
                cb = checks[col.key]
                if idx == 0 or col.locked:
                    cb.set_active(True)
                else:
                    cb.set_active(bool(defaults.get(col.key, True)))

        def do_apply() -> None:
            vis = {k: bool(cb.get_active()) for k, cb in checks.items()}
            tbl.apply_column_visibility(vis)
            self._schedule_save_prefs()
            dlg.close()

        btns = dlg.add_footer_buttons(
            [
                (self._t("dlg.ok"), do_apply, True),
                (self._t("dlg.cancel"), dlg.close, False),
                (self._t("dlg.columns.reset"), do_reset, False),
            ],
            footer_class="win10-dlg-footer",
            button_class="win10-action-btn",
        )
        dlg.present()
        btns[0].grab_focus()

    def _show_resource_monitor_dialog(self) -> None:
        dlg = Aero7DialogWindow(
            self,
            title=self._t("dlg.resmon.title"),
            icon_name="utilities-system-monitor",
            width=460,
            height=360,
            modal=True,
            resizable=True,
            white_client=True,
        )
        dlg.add_css_class("win10-dialog")

        body = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8)
        body.add_css_class("win10-dlg-body")
        body.set_vexpand(True)

        hdr = Gtk.Label(label=self._t("dlg.resmon.summary"))
        hdr.set_xalign(0.0)
        hdr.set_wrap(True)
        body.append(hdr)

        sc = Gtk.ScrolledWindow()
        sc.add_css_class("win10-affinity-scroll")
        sc.set_vexpand(True)
        tv = Gtk.TextView()
        tv.set_editable(False)
        tv.set_monospace(True)
        tv.set_wrap_mode(Gtk.WrapMode.WORD_CHAR)
        sc.set_child(tv)
        body.append(sc)
        dlg.client_box.append(body)

        lines: list[str] = []
        snap = self._snapshot
        if snap is not None:
            lines.append(
                f"CPU: {snap.cpu.model_name}\n"
                f"  Utilization: {snap.cpu.total_pct:.1f}%  Speed: {snap.cpu.cur_speed_ghz:.2f} GHz  "
                f"Processes: {snap.cpu.process_count}  Threads: {snap.cpu.thread_count}"
            )
            lines.append(
                f"Memory: {backend.format_gb(snap.memory.in_use_bytes)} / {backend.format_gb(snap.memory.total_bytes)} "
                f"({snap.memory.in_use_pct:.1f}%)  Cached: {backend.format_gb(snap.memory.cached_bytes)}"
            )
            for d in snap.disks:
                lines.append(
                    f"Disk {d.index} ({d.mount_label}): {d.active_pct:.0f}%  "
                    f"R {backend.format_bps_rate(d.read_bps)} / W {backend.format_bps_rate(d.write_bps)}"
                )
            for n in snap.networks:
                lines.append(
                    f"Network {n.iface}: Send {backend.format_net_bits(n.send_bps)} / "
                    f"Recv {backend.format_net_bits(n.recv_bps)}"
                )
            top_cpu = sorted(snap.processes, key=lambda p: p.cpu_pct, reverse=True)[:8]
            if top_cpu:
                lines.append("")
                lines.append("Top Processes (CPU / Memory):")
                for p in top_cpu:
                    lines.append(
                        f"  PID {p.pid:<6}  {p.cpu_pct:5.1f}%  {backend.format_mb(p.mem_bytes):>9}  {p.display_name}"
                    )
        tv.get_buffer().set_text("\n".join(lines) if lines else "—")

        btns = dlg.add_footer_buttons(
            [(self._t("dlg.ok"), dlg.close, True)],
            footer_class="win10-dlg-footer",
            button_class="win10-action-btn",
        )
        dlg.present()
        btns[0].grab_focus()

    def _show_services_console_dialog(self) -> None:
        sel = self.services_table.get_selected_row()
        svc = sel.payload if (sel and isinstance(sel.payload, backend.ServiceItem)) else None
        title = f"{svc.name} — {self._t('dlg.services.title')}" if svc else self._t("dlg.services.title")
        dlg = Aero7DialogWindow(
            self,
            title=title,
            icon_name="preferences-system",
            width=520,
            height=380,
            modal=True,
            resizable=True,
            white_client=True,
        )
        dlg.add_css_class("win10-dialog")

        body = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8)
        body.add_css_class("win10-dlg-body")
        body.set_vexpand(True)

        desc = Gtk.Label(label=self._t("dlg.services.desc"))
        desc.set_xalign(0.0)
        desc.set_wrap(True)
        body.append(desc)

        sc = Gtk.ScrolledWindow()
        sc.add_css_class("win10-affinity-scroll")
        sc.set_vexpand(True)
        tv = Gtk.TextView()
        tv.set_editable(False)
        tv.set_monospace(True)
        tv.set_wrap_mode(Gtk.WrapMode.WORD_CHAR)
        sc.set_child(tv)
        body.append(sc)
        dlg.client_box.append(body)

        closed_flag = [False]
        dlg.connect("destroy", lambda *_a: closed_flag.__setitem__(0, True))

        def _load_status() -> None:
            def _worker() -> None:
                cmd = (
                    ["systemctl", "status", "--no-pager", svc.unit]
                    if svc
                    else ["systemctl", "list-units", "--type=service", "--no-pager", "--no-legend"]
                )
                try:
                    proc = subprocess.run(
                        cmd,
                        capture_output=True,
                        text=True,
                        timeout=3.0,
                        env=backend._c_env(),
                    )
                    out = (proc.stdout or proc.stderr or "").strip() or "—"
                except Exception as exc:
                    out = str(exc)

                def _apply() -> bool:
                    if not closed_flag[0]:
                        tv.get_buffer().set_text(out)
                    return False

                GLib.idle_add(_apply)

            threading.Thread(target=_worker, daemon=True).start()

        _load_status()
        btns = dlg.add_footer_buttons(
            [
                (self._t("dlg.services.refresh"), _load_status, False),
                (self._t("dlg.ok"), dlg.close, True),
            ],
            footer_class="win10-dlg-footer",
            button_class="win10-action-btn",
        )
        dlg.present()
        btns[-1].grab_focus()

    def _show_error(self, message: str) -> None:
        dlg = Aero7DialogWindow(
            self,
            title=self._t("dlg.error.title"),
            icon_name="dialog-warning",
            width=336,
            modal=True,
            resizable=False,
            white_client=True,
        )
        dlg.add_css_class("win10-dialog")

        body = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=12)
        body.add_css_class("win10-dlg-body")
        body.set_vexpand(True)
        img = make_color_icon("dialog-warning", 32, "aero7-app-icon")
        img.set_valign(Gtk.Align.START)
        body.append(img)
        lbl = Gtk.Label(label=message)
        lbl.set_wrap(True)
        lbl.set_xalign(0.0)
        lbl.set_max_width_chars(42)
        lbl.set_hexpand(True)
        body.append(lbl)
        dlg.client_box.append(body)

        btns = dlg.add_footer_buttons(
            [(self._t("dlg.ok"), dlg.close, True)],
            footer_class="win10-dlg-footer",
            button_class="win10-action-btn",
        )
        dlg.present()
        btns[0].grab_focus()

    # -----------------------------------------------------------------------
    # Live Language Switching & Clean Shutdown
    # -----------------------------------------------------------------------

    def _apply_language(self) -> None:
        self.set_title(self._t("app.title"))
        self.title_label.set_text(self._t("app.title"))
        uistate = getattr(self, "uistate_mnemonics", None)
        for btn, key, fallback_mn in (
            (self.btn_menu_file, "menu.file", "f"),
            (self.btn_menu_opt, "menu.options", "o"),
            (self.btn_menu_view, "menu.view", "v"),
        ):
            raw_lbl = _format_menubar_label(self._t(key), fallback_mn)
            if uistate is not None and hasattr(uistate, "register_button"):
                uistate.register_button(btn, raw_lbl)
            else:
                btn.set_label(raw_lbl)
        self.tabstrip.set_labels({
            "processes": self._t("tab.processes"),
            "performance": self._t("tab.performance"),
            "startup": self._t("tab.startup"),
            "users": self._t("tab.users"),
            "details": self._t("tab.details"),
            "services": self._t("tab.services"),
        })
        self.filter_entry.set_placeholder_text(self._t("filter.placeholder"))
        self.lbl_details_toggle.set_text(self._t("footer.more" if self.compact_mode else "footer.fewer"))
        self.lbl_open_resmon.set_markup(
            f'<span foreground="#0066cc">{GLib.markup_escape_text(self._t("footer.open_resmon"))}</span>'
        )
        self.lbl_open_services.set_markup(
            f'<span foreground="#0066cc">{GLib.markup_escape_text(self._t("footer.open_services"))}</span>'
        )

        # Update column headers across all 5 tables by column key
        col_key_map = {
            "name": "col.name",
            "pid": "col.pid",
            "ppid": "col.ppid",
            "type": "col.type",
            "status": "col.status",
            "cpu": "col.cpu",
            "memory": "col.memory",
            "disk": "col.disk",
            "network": "col.network",
            "gpu": "col.gpu",
            "cmdline": "col.cmdline",
            "publisher": "col.publisher",
            "impact": "col.impact",
            "command": "col.command",
            "user": "col.user",
            "sid": "col.session_id",
            "session": "col.session",
            "threads": "col.threads",
            "handles": "col.handles",
            "nice": "col.nice",
            "description": "col.description",
            "startup": "col.startup_type",
            "group": "col.group",
        }
        for cols in (self.proc_cols, self.startup_cols, self.users_cols, self.details_cols, self.services_cols):
            for c in cols:
                i18n_key = col_key_map.get(c.key)
                if i18n_key:
                    c.title = self._t(i18n_key)
        for tbl in self._table_registry().values():
            tbl.header_area.queue_draw()

        # Update Performance stat/spec labels
        for ref_dict in (
            self.cpu_stat_refs, self.cpu_spec_refs,
            self.mem_stat_refs, self.mem_spec_refs,
            self.disk_stat_refs, self.disk_spec_refs,
            self.net_stat_refs, self.net_spec_refs,
            self.gpu_stat_refs, self.gpu_spec_refs,
        ):
            for key, (lk, _lv) in ref_dict.items():
                lk.set_text(self._t(key))

        self._sync_footer_action()
        self._sync_paused_badge()
        self._sni_tray.notify_menu_changed()

    def _on_lang_changed(self, *_args: Any) -> None:
        if self._destroyed:
            return
        lang = self.i18n.refresh()
        self._apply_language()
        if self.compact_mode:
            self._render_compact_apps()
        else:
            self._render_active_tables()
        if self._snapshot:
            self._render_performance(self._snapshot)
        self._reload_desktop_index_async(lang, set_lang=True)
        if self._startup_loaded:
            self._reload_startup()

    def _on_close_request(self, *_args: Any) -> bool:
        self._save_prefs_now()
        self._close_active_popover()
        self._sni_tray.destroy()
        self._disconnect_surface_watch()
        if self._tray_hold_active:
            app = self.get_application()
            if app is not None:
                try:
                    app.release()
                except Exception:
                    pass
            self._tray_hold_active = False
        for attr in ("_timer_id", "_warmup_id", "_prefs_save_id", "_always_on_top_retry_id"):
            sid = getattr(self, attr, 0)
            if sid:
                try:
                    GLib.Source.remove(sid)
                except Exception:
                    pass
                setattr(self, attr, 0)
        return False

    def _on_destroy_cleanup(self, *_args: Any) -> None:
        self._destroyed = True
        self._close_active_popover()
        if self._menubar_ctrl is not None:
            try:
                self._menubar_ctrl.destroy()
            except Exception:
                pass
            self._menubar_ctrl = None
        self._sni_tray.destroy()
        self._disconnect_surface_watch()
        if self._tray_hold_active:
            app = self.get_application()
            if app is not None:
                try:
                    app.release()
                except Exception:
                    pass
            self._tray_hold_active = False
        for attr in ("_timer_id", "_warmup_id", "_prefs_save_id", "_always_on_top_retry_id"):
            sid = getattr(self, attr, 0)
            if sid:
                try:
                    GLib.Source.remove(sid)
                except Exception:
                    pass
                setattr(self, attr, 0)
        try:
            self._telemetry_executor.shutdown(wait=False, cancel_futures=True)
        except Exception:
            pass
        self.disconnect_gsettings_signals()


# ---------------------------------------------------------------------------
# Single-Instance GTK4 Application (matches Taskmgr.exe single-window UX)
# ---------------------------------------------------------------------------

class Aero7TaskManagerApp(Gtk.Application):
    def __init__(self) -> None:
        super().__init__(
            application_id=APP_ID,
            flags=Gio.ApplicationFlags.HANDLES_COMMAND_LINE,
        )
        self._css_loaded = False
        self._win: Aero7TaskManagerWindow | None = None

    def _ensure_css(self) -> None:
        if self._css_loaded:
            return
        self._css_loaded = True
        css_path = Path(__file__).resolve().parent / "taskmgr.css"
        ensure_aero7_css(css_path if css_path.is_file() else None)
        if css_path.is_file():
            load_app_css(css_path)

    def do_activate(self) -> None:
        self._ensure_css()
        if self._win is None:
            self._win = Aero7TaskManagerWindow(self)
            self._win.connect("destroy", self._on_win_destroy)
        if self._win._hidden_to_tray or not self._win.get_visible():
            self._win._restore_from_tray()
        else:
            self._win.present()

    def do_command_line(self, command_line: Gio.ApplicationCommandLine) -> int:
        self._ensure_css()
        argv = command_line.get_arguments()[1:]
        opts = parse_cli_args(argv)

        if self._win is None:
            self._win = Aero7TaskManagerWindow(
                self,
                initial_tab=opts.tab,
                start_compact=opts.compact,
                initial_perf_card=opts.perf_card,
            )
            self._win.connect("destroy", self._on_win_destroy)
        else:
            if self._win._hidden_to_tray or not self._win.get_visible():
                self._win._restore_from_tray()
            if self._win.summary_view and (opts.tab is not None or opts.compact is not None):
                self._win._toggle_summary_view()
            if opts.compact is not None and opts.compact != self._win.compact_mode:
                self._win._apply_compact_mode(opts.compact, persist=False)
            if opts.tab in VALID_TABS:
                if self._win.compact_mode and opts.compact is None:
                    self._win._apply_compact_mode(False, persist=False)
                self._win._switch_tab(opts.tab, persist=False)
            if opts.perf_card:
                self._win._select_perf_card_prefix(opts.perf_card, persist=False)
        self._win.present()
        return 0

    def _on_win_destroy(self, *_args: Any) -> None:
        self._win = None


def main() -> int:
    app = Aero7TaskManagerApp()
    return app.run(sys.argv)


if __name__ == "__main__":
    raise SystemExit(main())
