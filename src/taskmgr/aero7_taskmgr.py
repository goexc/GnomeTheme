#!/usr/bin/env python3
"""
Aero7 Task Manager - Authentic Windows 7 Ultimate Six-Tab Task Manager
Engineered natively for AlmaLinux 10 (GNOME 47-49 / GTK 4.16 / PyGObject / Cairo).

Features:
  - Aero7 4-sided 6px translucent crystal glass window frame + glowing 30px titlebar
    (auto-paired with Mutter real-time Gaussian blur + screen-space parallax shader)
  - Authentic Windows 7 Task Manager interior:
      * Classic 5-menu bar: File / Options / View / Shut Down / Help
      * Classic Win7 6-tab SysTabControl32 strip:
          1. Applications (running user GUI apps + End Task / Switch To / New Task...)
          2. Processes (Image Name, User Name, CPU, Memory Private Working Set, Description
                        + 'Show processes from all users' + full right-click actions)
          3. Services (real systemd services + async Start / Stop / Restart via pkexec)
          4. Performance (classic Win7 sunken black #00FF00 LED meters & scrolling
                          oscilloscope history grids for CPU & Physical Memory, One Graph
                          vs One Graph Per CPU, Show Kernel Times red overlay, 4 stat boxes)
          5. Networking (classic Win7 green/yellow/red oscilloscope + Adapter table)
          6. Users (live loginctl user sessions + Disconnect / Logoff)
      * Classic 3-cell bottom status bar: Processes | CPU Usage | Physical Memory
      * Ctrl-hold freeze, Ctrl+F process/service filter, double-click graph-only mode
"""

from __future__ import annotations

import os
import signal
import sys
import threading
from collections import deque
from pathlib import Path
from typing import Any, Callable

import gi

gi.require_version("Gtk", "4.0")
gi.require_version("Gdk", "4.0")
gi.require_version("Gio", "2.0")
gi.require_version("Pango", "1.0")

from gi.repository import Gdk, Gio, GLib, Gtk, Pango  # noqa: E402

import sys_backend as backend  # noqa: E402
from charts import (  # noqa: E402
    HISTORY_LEN,
    Win7LedMeterCanvas,
    Win7MultiCoreScopeCanvas,
    Win7ScopeCanvas,
    pick_network_scale,
)
from i18n import I18n, load_aero7_gsettings  # noqa: E402
from win10_table import ColumnDef, TableRow, Win10Table, Win10TabStrip  # noqa: E402

try:
    from aero7_window import Aero7DialogWindow, ensure_aero7_css, make_color_icon  # noqa: E402
except ImportError:
    sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "apps" / "common"))
    from aero7_window import Aero7DialogWindow, ensure_aero7_css, make_color_icon  # noqa: E402


APP_ID = "org.aero7.TaskManager"

SPEED_INTERVALS_MS = {
    "high": 500,
    "normal": 1000,
    "low": 2000,
    "paused": 0,
}

VALID_TABS = ("applications", "processes", "services", "performance", "networking", "users")


def _zero_dq() -> deque[float]:
    return deque([0.0] * HISTORY_LEN, maxlen=HISTORY_LEN)


def _nice_to_label(nice: int, i18n: I18n) -> str:
    if nice <= -15:
        return i18n.t("ctx.priority.realtime")
    if nice <= -8:
        return i18n.t("ctx.priority.high")
    if nice <= -2:
        return i18n.t("ctx.priority.above")
    if nice <= 2:
        return i18n.t("ctx.priority.normal")
    if nice <= 10:
        return i18n.t("ctx.priority.below")
    return i18n.t("ctx.priority.low")


# ---------------------------------------------------------------------------
# Main Windows 7 Task Manager Window
# ---------------------------------------------------------------------------

class Aero7TaskManagerWindow(Gtk.ApplicationWindow):
    def __init__(self, app: Gtk.Application, initial_tab: str = "processes") -> None:
        super().__init__(application=app)
        self.add_css_class("aero7-taskmgr-window")

        self.gsettings = load_aero7_gsettings()
        self.i18n = I18n(self.gsettings)
        self.telemetry = backend.SystemTelemetry()
        self.telemetry.set_language(self.i18n.lang)
        self.current_user = self.telemetry.current_username()

        # Core state
        self.active_tab: str = initial_tab if initial_tab in VALID_TABS else "processes"
        self.update_speed: str = "normal"
        self.always_on_top: bool = False
        self.minimize_on_use: bool = False
        self.hide_when_minimized: bool = False
        self.cpu_per_core: bool = True
        self.show_kernel_times: bool = False
        self.show_all_users: bool = True
        self.graph_only_mode: bool = False
        self.ctrl_paused: bool = False
        self.filter_text: str = ""
        self._tick_count: int = 0
        self._timer_id: int = 0
        self._active_popover: Gtk.Popover | None = None
        self._active_menu_btn: Gtk.Button | None = None

        # Sorting state
        self.apps_sort: tuple[str, bool] = ("task", True)
        self.proc_sort: tuple[str, bool] = ("cpu", False)
        self.svc_sort: tuple[str, bool] = ("name", True)

        # Cached telemetry & history
        self.last_snap: backend.TelemetrySnapshot | None = None
        self.services_cache: list[backend.ServiceItem] = []
        self.users_cache: list[backend.UserSessionItem] = []
        self.cpu_hist: deque[float] = _zero_dq()
        self.cpu_kern_hist: deque[float] = _zero_dq()
        self.core_hists: list[deque[float]] = []
        self.core_kern_hists: list[deque[float]] = []
        self.mem_hist: deque[float] = _zero_dq()
        self.net_total_hist: deque[float] = _zero_dq()
        self.net_recv_hist: deque[float] = _zero_dq()
        self.net_send_hist: deque[float] = _zero_dq()

        self.set_default_size(640, 560)
        self.set_size_request(520, 440)
        self.set_title(self._t("app.title"))

        self._build_ui()
        self._install_shortcuts()
        self._apply_language()
        self._switch_tab(self.active_tab)

        if self.gsettings is not None:
            try:
                self.gsettings.connect("changed::theme-language", self._on_lang_changed)
            except Exception:
                pass

        self.connect("close-request", self._on_close_request)

        # Initial immediate warm-up + async services/users load + periodic timer
        self._sample_and_render(force=True)
        self._load_services_async()
        self._load_users_async()
        GLib.timeout_add(300, self._warmup_tick)
        self._restart_timer()

    def _t(self, key: str, **kwargs: Any) -> str:
        return self.i18n.t(key, **kwargs)

    # -----------------------------------------------------------------------
    # UI Construction (Aero7 Glass Outer Frame + Authentic Win7 6-Tab Interior)
    # -----------------------------------------------------------------------

    def _build_ui(self) -> None:
        # 1. Translucent 30px Aero7 Glass Titlebar
        self.titlebar_handle = Gtk.WindowHandle()
        self.titlebar_handle.add_css_class("aero7-tm-titlebar")
        tb_box = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=0)
        tb_box.set_hexpand(True)

        left = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=0)
        left.add_css_class("aero7-tm-title-left")
        left.set_hexpand(True)
        left.set_valign(Gtk.Align.CENTER)

        self.title_icon = make_color_icon("utilities-system-monitor", 16, "aero7-tm-title-icon")
        left.append(self.title_icon)

        self.title_lbl = Gtk.Label(label=self._t("app.title"), xalign=0.0)
        self.title_lbl.add_css_class("aero7-tm-title-label")
        self.title_lbl.set_ellipsize(Pango.EllipsizeMode.END)
        left.append(self.title_lbl)
        tb_box.append(left)

        cap_wrap = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=0)
        cap_wrap.add_css_class("aero7-caption-wrap")
        cap_wrap.set_valign(Gtk.Align.START)
        wc = Gtk.WindowControls(side=Gtk.PackType.END)
        wc.set_decoration_layout(":minimize,maximize,close")
        cap_wrap.append(wc)
        tb_box.append(cap_wrap)

        self.titlebar_handle.set_child(tb_box)
        self.set_titlebar(self.titlebar_handle)

        # 2. Classic Windows 7 Opaque Dialog Client Interior (#F0F0F0)
        self.client_box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=0)
        self.client_box.add_css_class("aero7-tm-client")
        self.client_box.set_hexpand(True)
        self.client_box.set_vexpand(True)

        # 2a. Classic Win7 5-Item Top Menu Bar (File | Options | View | Shut Down | Help)
        self.menubar = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=2)
        self.menubar.add_css_class("w7tm-menubar")
        self.menu_btns: dict[str, Gtk.Button] = {}
        for mid, handler in (
            ("file", self._open_file_menu),
            ("options", self._open_options_menu),
            ("view", self._open_view_menu),
            ("shutdown", self._open_shutdown_menu),
            ("help", self._open_help_menu),
        ):
            btn = Gtk.Button(label=self._t(f"menu.{mid}"))
            btn.add_css_class("w7tm-menu-btn")
            btn.connect("clicked", lambda b, h=handler: h(b))
            mot = Gtk.EventControllerMotion()
            mot.connect("enter", lambda _c, _x, _y, b=btn, h=handler: self._on_menubar_hover(b, h))
            btn.add_controller(mot)
            self.menubar.append(btn)
            self.menu_btns[mid] = btn
        self.client_box.append(self.menubar)

        # 2b. Classic Win7 Six-Tab SysTabControl32 Strip
        self.tabstrip_wrap = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=0)
        self.tabstrip_wrap.add_css_class("w7tm-tabstrip-wrap")
        self.tab_strip = Win10TabStrip(
            tabs=[(tid, self._t(f"tab.{tid}")) for tid in VALID_TABS],
            active_id=self.active_tab,
            on_change=self._switch_tab,
        )
        self.tabstrip_wrap.append(self.tab_strip)
        self.client_box.append(self.tabstrip_wrap)

        # 2c. Recessed White Tab Sheet Container
        self.tab_sheet = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=0)
        self.tab_sheet.add_css_class("w7tm-tab-sheet")
        self.tab_sheet.set_hexpand(True)
        self.tab_sheet.set_vexpand(True)

        # Quick Filter Bar (Ctrl+F, hidden by default)
        self.filter_bar = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=6)
        self.filter_bar.add_css_class("w7tm-filter-bar")
        self.filter_bar.set_visible(False)
        self.filter_entry = Gtk.Entry()
        self.filter_entry.add_css_class("w7tm-filter-entry")
        self.filter_entry.set_hexpand(True)
        self.filter_entry.set_placeholder_text(self._t("filter.placeholder"))
        self.filter_entry.connect("changed", self._on_filter_changed)
        self.filter_bar.append(self.filter_entry)
        btn_fclose = Gtk.Button(label="×")
        btn_fclose.add_css_class("w7tm-btn")
        btn_fclose.set_size_request(26, 22)
        btn_fclose.connect("clicked", lambda _b: self._toggle_filter_bar(False))
        self.filter_bar.append(btn_fclose)
        self.tab_sheet.append(self.filter_bar)

        # Stacked Tab Pages
        self.page_stack = Gtk.Stack()
        self.page_stack.set_transition_type(Gtk.StackTransitionType.NONE)
        self.page_stack.set_hexpand(True)
        self.page_stack.set_vexpand(True)

        self.page_stack.add_named(self._build_applications_page(), "applications")
        self.page_stack.add_named(self._build_processes_page(), "processes")
        self.page_stack.add_named(self._build_services_page(), "services")
        self.page_stack.add_named(self._build_performance_page(), "performance")
        self.page_stack.add_named(self._build_networking_page(), "networking")
        self.page_stack.add_named(self._build_users_page(), "users")

        self.tab_sheet.append(self.page_stack)
        self.client_box.append(self.tab_sheet)

        # 2d. Classic Windows 7 3-Cell Recessed Bottom Status Bar
        self.statusbar = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=0)
        self.statusbar.add_css_class("w7tm-statusbar")

        self.sb_procs = Gtk.Label(label=self._t("sb.processes", n=0), xalign=0.0)
        self.sb_procs.add_css_class("w7tm-sb-cell")
        self.sb_procs.set_size_request(130, -1)
        self.statusbar.append(self.sb_procs)

        self.sb_cpu = Gtk.Label(label=self._t("sb.cpu", pct=0), xalign=0.0)
        self.sb_cpu.add_css_class("w7tm-sb-cell")
        self.sb_cpu.set_size_request(145, -1)
        self.statusbar.append(self.sb_cpu)

        self.sb_mem = Gtk.Label(label=self._t("sb.memory", pct=0), xalign=0.0)
        self.sb_mem.add_css_class("w7tm-sb-cell-last")
        self.sb_mem.set_hexpand(True)
        self.statusbar.append(self.sb_mem)

        self.sb_paused = Gtk.Label(label="", xalign=1.0)
        self.sb_paused.add_css_class("w7tm-sb-paused")
        self.sb_paused.set_visible(False)
        self.statusbar.append(self.sb_paused)

        self.client_box.append(self.statusbar)
        self.set_child(self.client_box)

    # -----------------------------------------------------------------------
    # Tab 1: Applications (Classic Win7 Task + Status + 3 Buttons)
    # -----------------------------------------------------------------------

    def _build_applications_page(self) -> Gtk.Widget:
        box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8)
        box.set_hexpand(True)
        box.set_vexpand(True)

        frame = Gtk.Box(orientation=Gtk.Orientation.VERTICAL)
        frame.add_css_class("w7tm-table-frame")
        frame.set_hexpand(True)
        frame.set_vexpand(True)

        self.apps_cols = [
            ColumnDef("task", self._t("col.task"), 380, min_width=160),
            ColumnDef("status", self._t("col.status"), 120, min_width=80),
        ]
        self.apps_table = Win10Table(
            columns=self.apps_cols,
            two_line_header=False,
            on_sort=self._on_apps_sort,
            on_select=lambda _r: self._sync_tab_buttons(),
            on_context_menu=self._on_apps_context_menu,
            on_delete_key=self._end_selected_app,
        )
        self.apps_table.set_sort(*self.apps_sort)
        frame.append(self.apps_table)
        box.append(frame)

        btn_row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=6)
        btn_row.set_halign(Gtk.Align.END)

        self.btn_end_task = Gtk.Button(label=self._t("btn.end_task"))
        self.btn_end_task.add_css_class("w7tm-btn")
        self.btn_end_task.connect("clicked", lambda _b: self._end_selected_app(self.apps_table.get_selected_row()))
        btn_row.append(self.btn_end_task)

        self.btn_switch_to = Gtk.Button(label=self._t("btn.switch_to"))
        self.btn_switch_to.add_css_class("w7tm-btn")
        self.btn_switch_to.connect("clicked", lambda _b: self._goto_process_from_app())
        btn_row.append(self.btn_switch_to)

        self.btn_new_task = Gtk.Button(label=self._t("btn.new_task"))
        self.btn_new_task.add_css_class("w7tm-btn")
        self.btn_new_task.connect("clicked", lambda _b: self._show_run_task_dialog())
        btn_row.append(self.btn_new_task)

        box.append(btn_row)
        return box

    # -----------------------------------------------------------------------
    # Tab 2: Processes (Classic Win7 Flat Process List + All-Users Checkbox)
    # -----------------------------------------------------------------------

    def _build_processes_page(self) -> Gtk.Widget:
        box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8)
        box.set_hexpand(True)
        box.set_vexpand(True)

        frame = Gtk.Box(orientation=Gtk.Orientation.VERTICAL)
        frame.add_css_class("w7tm-table-frame")
        frame.set_hexpand(True)
        frame.set_vexpand(True)

        self.proc_cols = [
            ColumnDef("image", self._t("col.image_name"), 155, min_width=100),
            ColumnDef("user", self._t("col.user_name"), 85, min_width=64),
            ColumnDef("cpu", self._t("col.cpu"), 52, min_width=44, align="right"),
            ColumnDef("mem", self._t("col.memory"), 128, min_width=90, align="right"),
            ColumnDef("desc", self._t("col.description"), 200, min_width=100),
        ]
        self.proc_table = Win10Table(
            columns=self.proc_cols,
            two_line_header=False,
            on_sort=self._on_proc_sort,
            on_select=lambda _r: self._sync_tab_buttons(),
            on_context_menu=self._on_proc_context_menu,
            on_delete_key=self._end_selected_proc,
        )
        self.proc_table.set_sort(*self.proc_sort)
        frame.append(self.proc_table)
        box.append(frame)

        foot = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
        self.chk_all_users = Gtk.CheckButton(label=self._t("btn.show_all_users"))
        self.chk_all_users.add_css_class("w7tm-check")
        self.chk_all_users.set_active(self.show_all_users)
        self.chk_all_users.set_hexpand(True)
        self.chk_all_users.connect("toggled", self._on_toggle_all_users)
        foot.append(self.chk_all_users)

        self.btn_end_proc = Gtk.Button(label=self._t("btn.end_process"))
        self.btn_end_proc.add_css_class("w7tm-btn")
        self.btn_end_proc.connect("clicked", lambda _b: self._end_selected_proc(self.proc_table.get_selected_row()))
        foot.append(self.btn_end_proc)

        box.append(foot)
        return box

    # -----------------------------------------------------------------------
    # Tab 3: Services (Real systemd Services)
    # -----------------------------------------------------------------------

    def _build_services_page(self) -> Gtk.Widget:
        box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8)
        box.set_hexpand(True)
        box.set_vexpand(True)

        frame = Gtk.Box(orientation=Gtk.Orientation.VERTICAL)
        frame.add_css_class("w7tm-table-frame")
        frame.set_hexpand(True)
        frame.set_vexpand(True)

        self.svc_cols = [
            ColumnDef("name", self._t("col.svc_name"), 145, min_width=90),
            ColumnDef("pid", self._t("col.pid"), 62, min_width=48, align="right"),
            ColumnDef("desc", self._t("col.description"), 240, min_width=120),
            ColumnDef("status", self._t("col.status"), 82, min_width=64),
            ColumnDef("group", self._t("col.svc_group"), 90, min_width=60),
        ]
        self.svc_table = Win10Table(
            columns=self.svc_cols,
            two_line_header=False,
            on_sort=self._on_svc_sort,
            on_select=lambda _r: self._sync_tab_buttons(),
            on_context_menu=self._on_svc_context_menu,
        )
        self.svc_table.set_sort(*self.svc_sort)
        frame.append(self.svc_table)
        box.append(frame)

        foot = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=6)
        foot.set_halign(Gtk.Align.END)
        self.btn_refresh_svc = Gtk.Button(label=self._t("btn.refresh_services"))
        self.btn_refresh_svc.add_css_class("w7tm-btn")
        self.btn_refresh_svc.connect("clicked", lambda _b: self._load_services_async())
        foot.append(self.btn_refresh_svc)
        box.append(foot)
        return box

    # -----------------------------------------------------------------------
    # Tab 4: Performance (Iconic Win7 Green-on-Black Meters & Oscilloscopes)
    # -----------------------------------------------------------------------

    def _make_groupbox(self, title_key: str) -> tuple[Gtk.Box, Gtk.Label]:
        gb = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=4)
        gb.add_css_class("w7tm-groupbox")
        lbl = Gtk.Label(label=self._t(title_key), xalign=0.0)
        lbl.add_css_class("w7tm-groupbox-title")
        gb.append(lbl)
        return gb, lbl

    def _make_kv_grid(self, keys: list[tuple[str, str]]) -> tuple[Gtk.Grid, dict[str, Gtk.Label], dict[str, Gtk.Label]]:
        grid = Gtk.Grid(column_spacing=12, row_spacing=2)
        key_lbls: dict[str, Gtk.Label] = {}
        val_lbls: dict[str, Gtk.Label] = {}
        for idx, (slot_id, i18n_key) in enumerate(keys):
            kl = Gtk.Label(label=self._t(i18n_key), xalign=0.0)
            kl.add_css_class("w7tm-stat-key")
            kl.set_hexpand(True)
            vl = Gtk.Label(label="0", xalign=1.0)
            vl.add_css_class("w7tm-stat-val")
            vl.set_ellipsize(Pango.EllipsizeMode.END)
            grid.attach(kl, 0, idx, 1, 1)
            grid.attach(vl, 1, idx, 1, 1)
            key_lbls[slot_id] = kl
            val_lbls[slot_id] = vl
        return grid, key_lbls, val_lbls

    def _build_performance_page(self) -> Gtk.Widget:
        box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8)
        box.set_hexpand(True)
        box.set_vexpand(True)

        # Row 1: CPU Usage LED Meter + CPU Usage History Oscilloscope
        row_cpu = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
        row_cpu.set_vexpand(True)

        gb_cpu_m, self.lbl_gb_cpu_m = self._make_groupbox("perf.cpu_usage")
        self.cpu_led = Win7LedMeterCanvas(width=88, height=118)
        gb_cpu_m.append(self.cpu_led)
        row_cpu.append(gb_cpu_m)

        gb_cpu_h, self.lbl_gb_cpu_h = self._make_groupbox("perf.cpu_history")
        gb_cpu_h.set_hexpand(True)
        self.cpu_scope_stack = Gtk.Stack()
        self.cpu_scope_stack.set_hexpand(True)
        self.cpu_scope_stack.set_vexpand(True)
        self.cpu_scope_one = Win7ScopeCanvas(min_h=118)
        self.cpu_scope_per = Win7MultiCoreScopeCanvas(min_h=118)
        self._attach_scope_dblclick(self.cpu_scope_one)
        self._attach_scope_dblclick(self.cpu_scope_per)
        self.cpu_scope_stack.add_named(self.cpu_scope_one, "one")
        self.cpu_scope_stack.add_named(self.cpu_scope_per, "per")
        self.cpu_scope_stack.set_visible_child_name("per" if self.cpu_per_core else "one")
        gb_cpu_h.append(self.cpu_scope_stack)
        row_cpu.append(gb_cpu_h)
        box.append(row_cpu)

        # Row 2: Memory LED Meter + Physical Memory Usage History Oscilloscope
        row_mem = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
        row_mem.set_vexpand(True)

        gb_mem_m, self.lbl_gb_mem_m = self._make_groupbox("perf.mem_usage")
        self.mem_led = Win7LedMeterCanvas(width=88, height=110)
        gb_mem_m.append(self.mem_led)
        row_mem.append(gb_mem_m)

        gb_mem_h, self.lbl_gb_mem_h = self._make_groupbox("perf.mem_history")
        gb_mem_h.set_hexpand(True)
        self.mem_scope = Win7ScopeCanvas(min_h=110)
        self._attach_scope_dblclick(self.mem_scope)
        gb_mem_h.append(self.mem_scope)
        row_mem.append(gb_mem_h)
        box.append(row_mem)

        # Row 3: Classic Windows 7 Recessed Metric GroupBoxes (2x2 Grid)
        self.perf_stats_grid = Gtk.Grid(column_spacing=8, row_spacing=8)
        self.perf_stats_grid.set_column_homogeneous(True)

        gb_phys, self.lbl_gb_phys = self._make_groupbox("perf.phys_mem_mb")
        g_phys, self.k_phys, self.v_phys = self._make_kv_grid([
            ("total", "perf.total"),
            ("cached", "perf.cached"),
            ("avail", "perf.available"),
            ("free", "perf.free"),
        ])
        gb_phys.append(g_phys)
        self.perf_stats_grid.attach(gb_phys, 0, 0, 1, 1)

        gb_sys, self.lbl_gb_sys = self._make_groupbox("perf.system")
        g_sys, self.k_sys, self.v_sys = self._make_kv_grid([
            ("handles", "perf.handles"),
            ("threads", "perf.threads"),
            ("procs", "perf.processes"),
            ("uptime", "perf.uptime"),
            ("commit", "perf.commit"),
        ])
        gb_sys.append(g_sys)
        self.perf_stats_grid.attach(gb_sys, 1, 0, 1, 1)

        gb_kern, self.lbl_gb_kern = self._make_groupbox("perf.kernel_mem_mb")
        g_kern, self.k_kern, self.v_kern = self._make_kv_grid([
            ("paged", "perf.paged"),
            ("nonpaged", "perf.nonpaged"),
        ])
        gb_kern.append(g_kern)
        self.perf_stats_grid.attach(gb_kern, 0, 1, 1, 1)

        gb_hw, self.lbl_gb_hw = self._make_groupbox("perf.hardware")
        g_hw, self.k_hw, self.v_hw = self._make_kv_grid([
            ("cpu", "perf.cpu_model"),
            ("speed", "perf.cpu_speed"),
            ("cores", "perf.cpu_cores"),
            ("gpu", "perf.gpu"),
        ])
        gb_hw.append(g_hw)
        self.perf_stats_grid.attach(gb_hw, 1, 1, 1, 1)

        box.append(self.perf_stats_grid)
        return box

    def _attach_scope_dblclick(self, widget: Gtk.Widget) -> None:
        click = Gtk.GestureClick()
        click.set_button(1)
        click.connect("pressed", lambda _g, n, _x, _y: self._toggle_graph_only() if n == 2 else None)
        widget.add_controller(click)

    def _toggle_graph_only(self) -> None:
        self.graph_only_mode = not self.graph_only_mode
        show = not self.graph_only_mode
        self.menubar.set_visible(show)
        self.tabstrip_wrap.set_visible(show)
        self.perf_stats_grid.set_visible(show)
        self.statusbar.set_visible(show)

    # -----------------------------------------------------------------------
    # Tab 5: Networking (Classic Win7 Oscilloscope + Adapter Table)
    # -----------------------------------------------------------------------

    def _build_networking_page(self) -> Gtk.Widget:
        box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8)
        box.set_hexpand(True)
        box.set_vexpand(True)

        self.net_scope = Win7ScopeCanvas(min_h=190)
        self.net_scope.primary_rgb = (0.0, 1.0, 0.0)     # Total green
        self.net_scope.tertiary_rgb = (1.0, 0.96, 0.0)   # Recv yellow
        self.net_scope.secondary_rgb = (1.0, 0.16, 0.16)  # Send red
        box.append(self.net_scope)

        self.net_legend_lbl = Gtk.Label(label=self._t("net.legend"), xalign=0.0)
        self.net_legend_lbl.add_css_class("w7tm-net-legend")
        box.append(self.net_legend_lbl)

        frame = Gtk.Box(orientation=Gtk.Orientation.VERTICAL)
        frame.add_css_class("w7tm-table-frame")
        frame.set_size_request(-1, 130)
        frame.set_hexpand(True)

        self.net_cols = [
            ColumnDef("adapter", self._t("col.adapter_name"), 220, min_width=120),
            ColumnDef("util", self._t("col.net_util"), 120, min_width=90, align="right"),
            ColumnDef("speed", self._t("col.link_speed"), 110, min_width=80, align="right"),
            ColumnDef("state", self._t("col.state"), 110, min_width=70),
        ]
        self.net_table = Win10Table(columns=self.net_cols, two_line_header=False)
        frame.append(self.net_table)
        box.append(frame)
        return box

    # -----------------------------------------------------------------------
    # Tab 6: Users (Active Linux Sessions + Disconnect / Logoff)
    # -----------------------------------------------------------------------

    def _build_users_page(self) -> Gtk.Widget:
        box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8)
        box.set_hexpand(True)
        box.set_vexpand(True)

        frame = Gtk.Box(orientation=Gtk.Orientation.VERTICAL)
        frame.add_css_class("w7tm-table-frame")
        frame.set_hexpand(True)
        frame.set_vexpand(True)

        self.users_cols = [
            ColumnDef("user", self._t("col.user"), 130, min_width=80),
            ColumnDef("sid", self._t("col.session_id"), 64, min_width=48, align="right"),
            ColumnDef("status", self._t("col.status"), 90, min_width=70),
            ColumnDef("client", self._t("col.client_name"), 140, min_width=90),
            ColumnDef("session", self._t("col.session"), 150, min_width=90),
        ]
        self.users_table = Win10Table(
            columns=self.users_cols,
            two_line_header=False,
            on_select=lambda _r: self._sync_tab_buttons(),
        )
        frame.append(self.users_table)
        box.append(frame)

        foot = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=6)
        foot.set_halign(Gtk.Align.END)

        self.btn_user_disconnect = Gtk.Button(label=self._t("btn.disconnect"))
        self.btn_user_disconnect.add_css_class("w7tm-btn")
        self.btn_user_disconnect.connect("clicked", lambda _b: self._user_session_action("disconnect"))
        foot.append(self.btn_user_disconnect)

        self.btn_user_logoff = Gtk.Button(label=self._t("btn.logoff"))
        self.btn_user_logoff.add_css_class("w7tm-btn")
        self.btn_user_logoff.connect("clicked", lambda _b: self._user_session_action("logoff"))
        foot.append(self.btn_user_logoff)

        box.append(foot)
        return box

    # -----------------------------------------------------------------------
    # Keyboard Shortcuts + Ctrl-Hold Pause
    # -----------------------------------------------------------------------

    def _install_shortcuts(self) -> None:
        key_ctrl = Gtk.EventControllerKey()
        key_ctrl.connect("key-pressed", self._on_key_pressed)
        key_ctrl.connect("key-released", self._on_key_released)
        self.add_controller(key_ctrl)

    def _on_key_pressed(self, _ctrl, keyval: int, _keycode: int, state: Gdk.ModifierType) -> bool:
        if keyval in (Gdk.KEY_Control_L, Gdk.KEY_Control_R):
            self.ctrl_paused = True
            self._sync_paused_badge()
            return False
        if keyval == Gdk.KEY_F5:
            self._sample_and_render(force=True)
            if self.active_tab == "services":
                self._load_services_async()
            elif self.active_tab == "users":
                self._load_users_async()
            return True
        if keyval == Gdk.KEY_Escape:
            if self.graph_only_mode:
                self._toggle_graph_only()
                return True
            if self.filter_bar.get_visible():
                self._toggle_filter_bar(False)
                return True
        ctrl = bool(state & Gdk.ModifierType.CONTROL_MASK)
        if ctrl and keyval in (Gdk.KEY_f, Gdk.KEY_F):
            self._toggle_filter_bar(True)
            return True
        if ctrl and keyval in (Gdk.KEY_n, Gdk.KEY_N):
            self._show_run_task_dialog()
            return True
        if ctrl and keyval == Gdk.KEY_Tab:
            idx = VALID_TABS.index(self.active_tab)
            step = -1 if (state & Gdk.ModifierType.SHIFT_MASK) else 1
            self._switch_tab(VALID_TABS[(idx + step) % len(VALID_TABS)])
            return True
        return False

    def _on_key_released(self, _ctrl, keyval: int, _keycode: int, _state: Gdk.ModifierType) -> None:
        if keyval in (Gdk.KEY_Control_L, Gdk.KEY_Control_R):
            self.ctrl_paused = False
            self._sync_paused_badge()

    def _sync_paused_badge(self) -> None:
        paused = self.ctrl_paused or self.update_speed == "paused"
        self.sb_paused.set_text(self._t("sb.paused") if paused else "")
        self.sb_paused.set_visible(paused)

    def _toggle_filter_bar(self, show: bool | None = None) -> None:
        target = (not self.filter_bar.get_visible()) if show is None else show
        self.filter_bar.set_visible(target)
        if target:
            self.filter_entry.grab_focus()
        else:
            self.filter_entry.set_text("")
            self.filter_text = ""
            self._render_active_tab()

    def _on_filter_changed(self, entry: Gtk.Entry) -> None:
        self.filter_text = entry.get_text().strip().lower()
        self._render_active_tab()

    # -----------------------------------------------------------------------
    # Tab Switching & Sampling Loop
    # -----------------------------------------------------------------------

    def _switch_tab(self, tab_id: str) -> None:
        if tab_id not in VALID_TABS:
            tab_id = "processes"
        self.active_tab = tab_id
        self.tab_strip.set_active(tab_id)
        self.page_stack.set_visible_child_name(tab_id)
        if tab_id == "services" and not self.services_cache:
            self._load_services_async()
        elif tab_id == "users":
            self._load_users_async()
        self._render_active_tab()
        self._sync_tab_buttons()

    def _sync_tab_buttons(self) -> None:
        has_app = self.apps_table.get_selected_row() is not None
        self.btn_end_task.set_sensitive(has_app)
        self.btn_switch_to.set_sensitive(has_app)
        self.btn_end_proc.set_sensitive(self.proc_table.get_selected_row() is not None)
        has_user = self.users_table.get_selected_row() is not None
        self.btn_user_disconnect.set_sensitive(has_user)
        self.btn_user_logoff.set_sensitive(has_user)

    def _warmup_tick(self) -> bool:
        self._sample_and_render(force=True)
        return False

    def _restart_timer(self) -> None:
        if self._timer_id:
            GLib.Source.remove(self._timer_id)
            self._timer_id = 0
        interval = SPEED_INTERVALS_MS.get(self.update_speed, 1000)
        if interval > 0:
            self._timer_id = GLib.timeout_add(interval, self._on_timer_tick)
        self._sync_paused_badge()

    def _on_timer_tick(self) -> bool:
        if not self.ctrl_paused and self.update_speed != "paused":
            self._sample_and_render(force=False)
        return True

    def _sample_and_render(self, force: bool = False) -> None:
        snap = self.telemetry.sample()
        self.last_snap = snap
        self._tick_count += 1
        self._push_history(snap)
        self._update_statusbar(snap)
        if force or not self.ctrl_paused:
            self._render_active_tab()

    def _push_history(self, snap: backend.TelemetrySnapshot) -> None:
        self.cpu_hist.append(snap.cpu.total_pct)
        self.cpu_kern_hist.append(snap.cpu.kernel_pct)
        ncpu = len(snap.cpu.per_core_pct)
        if len(self.core_hists) != ncpu:
            self.core_hists = [_zero_dq() for _ in range(ncpu)]
            self.core_kern_hists = [_zero_dq() for _ in range(ncpu)]
        for i, val in enumerate(snap.cpu.per_core_pct):
            self.core_hists[i].append(val)
        for i, val in enumerate(snap.cpu.per_core_kernel_pct):
            if i < len(self.core_kern_hists):
                self.core_kern_hists[i].append(val)
        self.mem_hist.append(snap.memory.in_use_pct)

        # Aggregate network throughput in bps
        tot_rx = sum(n.recv_bps for n in snap.networks)
        tot_tx = sum(n.send_bps for n in snap.networks)
        self.net_recv_hist.append(tot_rx)
        self.net_send_hist.append(tot_tx)
        self.net_total_hist.append(tot_rx + tot_tx)

    def _update_statusbar(self, snap: backend.TelemetrySnapshot) -> None:
        self.sb_procs.set_text(self._t("sb.processes", n=snap.cpu.processes or len(snap.processes)))
        self.sb_cpu.set_text(self._t("sb.cpu", pct=int(round(snap.cpu.total_pct))))
        self.sb_mem.set_text(self._t("sb.memory", pct=int(round(snap.memory.in_use_pct))))

    def _render_active_tab(self) -> None:
        if self.last_snap is None:
            return
        if self.active_tab == "applications":
            self._render_applications(self.last_snap)
        elif self.active_tab == "processes":
            self._render_processes(self.last_snap)
        elif self.active_tab == "services":
            self._render_services()
        elif self.active_tab == "performance":
            self._render_performance(self.last_snap)
        elif self.active_tab == "networking":
            self._render_networking(self.last_snap)
        elif self.active_tab == "users":
            self._render_users()

    # -----------------------------------------------------------------------
    # Tab Renderers
    # -----------------------------------------------------------------------

    def _render_applications(self, snap: backend.TelemetrySnapshot) -> None:
        apps = [g for g in snap.groups if g.category == "apps"]
        if self.filter_text:
            q = self.filter_text
            apps = [g for g in apps if q in g.display_name.lower()]
        key, asc = self.apps_sort
        apps.sort(key=lambda g: g.display_name.lower(), reverse=not asc)

        rows: list[TableRow] = []
        for g in apps:
            rows.append(
                TableRow(
                    row_id=f"app:{g.key}",
                    kind="item",
                    cells={
                        "task": g.display_name,
                        "status": self._t("status.running"),
                    },
                    icon_name=g.icon_name,
                    icon_fallback="app",
                    payload=g,
                )
            )
        self.apps_table.set_rows(rows)
        self._sync_tab_buttons()

    def _render_processes(self, snap: backend.TelemetrySnapshot) -> None:
        procs = list(snap.processes)
        if not self.show_all_users:
            procs = [p for p in procs if p.user == self.current_user]
        if self.filter_text:
            q = self.filter_text
            procs = [
                p for p in procs
                if q in p.comm.lower()
                or q in p.display_name.lower()
                or q in p.description.lower()
                or q in p.user.lower()
                or q in str(p.pid)
            ]

        key, asc = self.proc_sort
        if key == "image":
            procs.sort(key=lambda p: p.comm.lower(), reverse=not asc)
        elif key == "user":
            procs.sort(key=lambda p: (p.user.lower(), p.comm.lower()), reverse=not asc)
        elif key == "cpu":
            procs.sort(key=lambda p: (p.cpu_pct, p.mem_bytes), reverse=not asc)
        elif key == "mem":
            procs.sort(key=lambda p: (p.mem_bytes, p.cpu_pct), reverse=not asc)
        else:
            procs.sort(key=lambda p: (p.description or p.display_name).lower(), reverse=not asc)

        rows: list[TableRow] = []
        for p in procs:
            kb = max(0, p.mem_bytes // 1024)
            cpu_i = int(round(p.cpu_pct))
            desc = p.description or (p.display_name if p.display_name != p.comm else p.cmdline[:70])
            rows.append(
                TableRow(
                    row_id=f"pid:{p.pid}",
                    kind="item",
                    cells={
                        "image": p.comm,
                        "user": p.user,
                        "cpu": f"{cpu_i:02d}",
                        "mem": f"{kb:,} K",
                        "desc": desc,
                    },
                    icon_name=p.icon_name,
                    icon_fallback="app" if p.category == "apps" else ("sys" if p.category == "system" else "bg"),
                    payload=p,
                )
            )
        self.proc_table.set_rows(rows)
        self._sync_tab_buttons()

    def _load_services_async(self) -> None:
        def _worker() -> None:
            svcs = self.telemetry.list_services()
            GLib.idle_add(self._on_services_loaded, svcs)

        threading.Thread(target=_worker, daemon=True).start()

    def _on_services_loaded(self, svcs: list[backend.ServiceItem]) -> bool:
        self.services_cache = svcs
        if self.active_tab == "services":
            self._render_services()
        return False

    def _render_services(self) -> None:
        svcs = list(self.services_cache)
        if self.filter_text:
            q = self.filter_text
            svcs = [s for s in svcs if q in s.name.lower() or q in s.description.lower() or q in s.status.lower()]
        key, asc = self.svc_sort
        if key == "pid":
            svcs.sort(key=lambda s: s.pid, reverse=not asc)
        elif key == "desc":
            svcs.sort(key=lambda s: s.description.lower(), reverse=not asc)
        elif key == "status":
            svcs.sort(key=lambda s: s.status.lower(), reverse=not asc)
        elif key == "group":
            svcs.sort(key=lambda s: s.group.lower(), reverse=not asc)
        else:
            svcs.sort(key=lambda s: s.name.lower(), reverse=not asc)

        rows: list[TableRow] = []
        for s in svcs:
            st_key = f"status.{s.status}" if s.status in ("running", "stopped", "failed", "starting") else "status.stopped"
            rows.append(
                TableRow(
                    row_id=f"svc:{s.unit}",
                    kind="item",
                    cells={
                        "name": s.name,
                        "pid": str(s.pid) if s.pid > 0 else "",
                        "desc": s.description,
                        "status": self._t(st_key),
                        "group": s.group or s.startup_state,
                    },
                    icon_fallback="svc",
                    payload=s,
                )
            )
        self.svc_table.set_rows(rows)

    def _render_performance(self, snap: backend.TelemetrySnapshot) -> None:
        cpu = snap.cpu
        mem = snap.memory
        self.cpu_led.update_data(
            cpu.total_pct,
            f"{int(round(cpu.total_pct))}%",
            kernel_pct=cpu.kernel_pct,
            show_kernel=self.show_kernel_times,
        )
        kern_arg = self.cpu_kern_hist if self.show_kernel_times else None
        self.cpu_scope_one.update_data(self.cpu_hist, secondary=kern_arg, max_val=100.0, scroll_phase=self._tick_count)
        self.cpu_scope_per.update_data(
            self.core_hists,
            kernel_cores=self.core_kern_hists if self.show_kernel_times else None,
            scroll_phase=self._tick_count,
        )

        mem_gb = mem.in_use_bytes / (1024.0 ** 3)
        self.mem_led.update_data(mem.in_use_pct, f"{mem_gb:.2f} GB")
        self.mem_scope.update_data(self.mem_hist, max_val=100.0, scroll_phase=self._tick_count)

        mb = 1024 * 1024
        self.v_phys["total"].set_text(f"{mem.total_bytes // mb:,}")
        self.v_phys["cached"].set_text(f"{mem.cached_bytes // mb:,}")
        self.v_phys["avail"].set_text(f"{mem.available_bytes // mb:,}")
        self.v_phys["free"].set_text(f"{mem.free_bytes // mb:,}")

        self.v_sys["handles"].set_text(f"{cpu.handles:,}")
        self.v_sys["threads"].set_text(f"{cpu.threads:,}")
        self.v_sys["procs"].set_text(f"{cpu.processes:,}")
        self.v_sys["uptime"].set_text(backend.format_uptime(cpu.uptime_seconds))
        self.v_sys["commit"].set_text(f"{mem.committed_bytes // mb:,} / {mem.commit_limit_bytes // mb:,}")

        self.v_kern["paged"].set_text(f"{mem.paged_pool_bytes // mb:,}")
        self.v_kern["nonpaged"].set_text(f"{(mem.non_paged_pool_bytes or mem.buffers_bytes) // mb:,}")

        self.v_hw["cpu"].set_text(cpu.model_name[:28])
        spd = f"{cpu.cur_speed_ghz:.2f} GHz" if cpu.cur_speed_ghz > 0 else "—"
        self.v_hw["speed"].set_text(spd)
        self.v_hw["cores"].set_text(f"{cpu.physical_cores} / {cpu.logical_processors}")
        gpu_name = snap.gpus[0].name[:26] if snap.gpus else "—"
        self.v_hw["gpu"].set_text(gpu_name)

    def _render_networking(self, snap: backend.TelemetrySnapshot) -> None:
        peak = max(max(self.net_total_hist), 100_000.0)
        scale_max, scale_label = pick_network_scale(peak)
        primary_if = snap.networks[0].adapter_name if snap.networks else self._t("net.no_adapter")
        self.net_scope.update_data(
            self.net_total_hist,
            secondary=self.net_send_hist,
            tertiary=self.net_recv_hist,
            max_val=scale_max,
            scroll_phase=self._tick_count,
            label=f"{primary_if}   ({scale_label})",
        )

        rows: list[TableRow] = []
        for n in snap.networks:
            speed_bps = max(1, n.speed_mbps) * 1_000_000.0 if n.speed_mbps > 0 else 1_000_000_000.0
            util = min(100.0, ((n.recv_bps + n.send_bps) / speed_bps) * 100.0)
            speed_str = f"{n.speed_mbps} Mbps" if n.speed_mbps > 0 else "1 Gbps"
            rows.append(
                TableRow(
                    row_id=f"net:{n.iface}",
                    kind="item",
                    cells={
                        "adapter": n.adapter_name or n.iface,
                        "util": f"{util:.2f}% ({backend.format_net_bits(n.recv_bps + n.send_bps)})",
                        "speed": speed_str,
                        "state": self._t("status.connected" if n.link_up else "status.disconnected"),
                    },
                    icon_name="network-workgroup",
                    icon_fallback="app",
                    payload=n,
                )
            )
        self.net_table.set_rows(rows)

    def _load_users_async(self) -> None:
        def _worker() -> None:
            users = self.telemetry.list_user_sessions()
            GLib.idle_add(self._on_users_loaded, users)

        threading.Thread(target=_worker, daemon=True).start()

    def _on_users_loaded(self, users: list[backend.UserSessionItem]) -> bool:
        self.users_cache = users
        if self.active_tab == "users":
            self._render_users()
        return False

    def _render_users(self) -> None:
        rows: list[TableRow] = []
        for u in self.users_cache:
            st_key = "status.active" if u.status == "Active" else ("status.disconnected" if u.status == "Disconnected" else "status.online")
            rows.append(
                TableRow(
                    row_id=f"usr:{u.session_id}",
                    kind="item",
                    cells={
                        "user": u.user,
                        "sid": u.session_id,
                        "status": self._t(st_key),
                        "client": u.client_name,
                        "session": u.session_type,
                    },
                    icon_name="system-users",
                    icon_fallback="app",
                    payload=u,
                )
            )
        self.users_table.set_rows(rows)
        self._sync_tab_buttons()

    # -----------------------------------------------------------------------
    # Sort & Checkbox Callbacks
    # -----------------------------------------------------------------------

    def _on_apps_sort(self, key: str, asc: bool) -> None:
        self.apps_sort = (key, asc)
        self._render_active_tab()

    def _on_proc_sort(self, key: str, asc: bool) -> None:
        self.proc_sort = (key, asc)
        self._render_active_tab()

    def _on_svc_sort(self, key: str, asc: bool) -> None:
        self.svc_sort = (key, asc)
        self._render_active_tab()

    def _on_toggle_all_users(self, btn: Gtk.CheckButton) -> None:
        self.show_all_users = btn.get_active()
        self._render_active_tab()

    # -----------------------------------------------------------------------
    # Popover Menus (File / Options / View / Shut Down / Help + Context Menus)
    # -----------------------------------------------------------------------

    def _on_menubar_hover(self, btn: Gtk.Button, handler: Callable[[Gtk.Button], None]) -> None:
        if self._active_popover is not None and self._active_menu_btn is not None and self._active_menu_btn is not btn:
            handler(btn)

    def _close_popover(self) -> None:
        pop = self._active_popover
        self._active_popover = None
        if self._active_menu_btn is not None:
            self._active_menu_btn.remove_css_class("menu-open")
            self._active_menu_btn = None
        if pop is not None:
            try:
                pop.popdown()
            except Exception:
                pass
            try:
                if pop.get_parent() is not None:
                    pop.unparent()
            except Exception:
                pass

    def _show_popover_menu(
        self,
        parent: Gtk.Widget,
        items: list[dict[str, Any]],
        rect: Gdk.Rectangle | None = None,
        menu_btn: Gtk.Button | None = None,
    ) -> None:
        self._close_popover()
        pop = Gtk.Popover()
        pop.add_css_class("w7tm-popover")
        pop.set_has_arrow(False)
        pop.set_autohide(True)
        pop.set_parent(parent)
        if rect is not None:
            pop.set_pointing_to(rect)

        box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=0)
        for spec in items:
            if spec.get("sep"):
                sep = Gtk.Box()
                sep.add_css_class("w7tm-pop-sep")
                box.append(sep)
                continue
            if spec.get("header"):
                hl = Gtk.Label(label=spec["header"], xalign=0.0)
                hl.add_css_class("w7tm-pop-section")
                box.append(hl)
                continue
            btn = Gtk.Button()
            btn.add_css_class("w7tm-pop-item")
            inner = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=6)
            chk = Gtk.Label(label=("✓" if spec.get("checked") else ("●" if spec.get("radio") else "")), xalign=0.5)
            chk.add_css_class("w7tm-pop-check")
            inner.append(chk)
            lbl = Gtk.Label(label=spec["label"], xalign=0.0)
            lbl.set_hexpand(True)
            inner.append(lbl)
            btn.set_child(inner)
            if spec.get("disabled"):
                btn.set_sensitive(False)
            cb = spec.get("cb")
            if cb is not None:
                btn.connect("clicked", lambda _b, fn=cb: (self._close_popover(), fn()))
            box.append(btn)

        pop.set_child(box)
        self._active_popover = pop
        self._active_menu_btn = menu_btn
        if menu_btn is not None:
            menu_btn.add_css_class("menu-open")

        def _on_closed(_p: Gtk.Popover) -> None:
            if self._active_popover is pop:
                self._active_popover = None
                if self._active_menu_btn is not None:
                    self._active_menu_btn.remove_css_class("menu-open")
                    self._active_menu_btn = None
            GLib.idle_add(lambda: (pop.unparent() if pop.get_parent() is not None else None) or False)

        pop.connect("closed", _on_closed)
        pop.popup()

    def _open_file_menu(self, btn: Gtk.Button) -> None:
        self._show_popover_menu(
            btn,
            [
                {"label": self._t("menu.file.new_task"), "cb": self._show_run_task_dialog},
                {"sep": True},
                {"label": self._t("menu.file.exit"), "cb": self.close},
            ],
            menu_btn=btn,
        )

    def _open_options_menu(self, btn: Gtk.Button) -> None:
        self._show_popover_menu(
            btn,
            [
                {"label": self._t("menu.options.always_on_top"), "checked": self.always_on_top, "cb": self._toggle_aot},
                {"label": self._t("menu.options.min_on_use"), "checked": self.minimize_on_use, "cb": self._toggle_min_on_use},
                {"label": self._t("menu.options.hide_min"), "checked": self.hide_when_minimized, "cb": self._toggle_hide_min},
            ],
            menu_btn=btn,
        )

    def _open_view_menu(self, btn: Gtk.Button) -> None:
        items: list[dict[str, Any]] = [
            {"label": self._t("menu.view.refresh"), "cb": lambda: self._sample_and_render(force=True)},
            {"label": self._t("menu.view.filter"), "cb": lambda: self._toggle_filter_bar(True)},
            {"sep": True},
            {"header": self._t("menu.view.speed")},
        ]
        for sp in ("high", "normal", "low", "paused"):
            items.append({
                "label": self._t(f"menu.view.speed.{sp}"),
                "radio": self.update_speed == sp,
                "cb": lambda s=sp: self._set_speed(s),
            })
        items.extend([
            {"sep": True},
            {"header": self._t("menu.view.cpu_history")},
            {"label": self._t("menu.view.cpu_one"), "radio": not self.cpu_per_core, "cb": lambda: self._set_cpu_mode(False)},
            {"label": self._t("menu.view.cpu_per"), "radio": self.cpu_per_core, "cb": lambda: self._set_cpu_mode(True)},
            {"sep": True},
            {"label": self._t("menu.view.kernel_times"), "checked": self.show_kernel_times, "cb": self._toggle_kernel_times},
        ])
        self._show_popover_menu(btn, items, menu_btn=btn)

    def _open_shutdown_menu(self, btn: Gtk.Button) -> None:
        self._show_popover_menu(
            btn,
            [
                {"label": self._t("menu.shutdown.standby"), "cb": lambda: self._run_power("suspend")},
                {"label": self._t("menu.shutdown.hibernate"), "cb": lambda: self._run_power("hibernate")},
                {"label": self._t("menu.shutdown.turnoff"), "cb": lambda: self._run_power("poweroff")},
                {"label": self._t("menu.shutdown.restart"), "cb": lambda: self._run_power("reboot")},
                {"sep": True},
                {"label": self._t("menu.shutdown.logoff"), "cb": lambda: self._run_power("logoff")},
                {"label": self._t("menu.shutdown.lock"), "cb": lambda: self._run_power("lock")},
            ],
            menu_btn=btn,
        )

    def _open_help_menu(self, btn: Gtk.Button) -> None:
        self._show_popover_menu(
            btn,
            [{"label": self._t("menu.help.about"), "cb": self._show_about_dialog}],
            menu_btn=btn,
        )

    def _toggle_aot(self) -> None:
        self.always_on_top = not self.always_on_top

    def _toggle_min_on_use(self) -> None:
        self.minimize_on_use = not self.minimize_on_use

    def _toggle_hide_min(self) -> None:
        self.hide_when_minimized = not self.hide_when_minimized

    def _set_speed(self, sp: str) -> None:
        self.update_speed = sp
        self._restart_timer()

    def _set_cpu_mode(self, per_core: bool) -> None:
        self.cpu_per_core = per_core
        self.cpu_scope_stack.set_visible_child_name("per" if per_core else "one")
        self._render_active_tab()

    def _toggle_kernel_times(self) -> None:
        self.show_kernel_times = not self.show_kernel_times
        self._render_active_tab()

    # Context menus
    def _on_apps_context_menu(self, row: TableRow, widget: Gtk.Widget, x: float, y: float) -> None:
        rect = Gdk.Rectangle()
        rect.x, rect.y, rect.width, rect.height = int(x), int(y), 1, 1
        self._show_popover_menu(
            widget,
            [
                {"label": self._t("ctx.goto_process"), "cb": self._goto_process_from_app},
                {"sep": True},
                {"label": self._t("ctx.end_task"), "cb": lambda: self._end_selected_app(row)},
            ],
            rect=rect,
        )

    def _on_proc_context_menu(self, row: TableRow, widget: Gtk.Widget, x: float, y: float) -> None:
        proc: backend.ProcessInfo | None = row.payload if isinstance(row.payload, backend.ProcessInfo) else None
        if proc is None:
            return
        rect = Gdk.Rectangle()
        rect.x, rect.y, rect.width, rect.height = int(x), int(y), 1, 1
        cur_nice = proc.nice
        items: list[dict[str, Any]] = [
            {"label": self._t("ctx.end_process"), "cb": lambda: self._confirm_kill_proc(proc, tree=False)},
            {"label": self._t("ctx.end_tree"), "cb": lambda: self._confirm_kill_proc(proc, tree=True)},
            {"sep": True},
            {
                "label": self._t("ctx.resume" if proc.is_suspended else "ctx.suspend"),
                "cb": lambda: self._suspend_resume(proc),
            },
            {"sep": True},
            {"header": self._t("ctx.priority")},
            {"label": self._t("ctx.priority.realtime"), "radio": cur_nice <= -15, "cb": lambda: self._set_nice(proc.pid, -20)},
            {"label": self._t("ctx.priority.high"), "radio": -15 < cur_nice <= -8, "cb": lambda: self._set_nice(proc.pid, -10)},
            {"label": self._t("ctx.priority.above"), "radio": -8 < cur_nice <= -2, "cb": lambda: self._set_nice(proc.pid, -5)},
            {"label": self._t("ctx.priority.normal"), "radio": -2 < cur_nice <= 2, "cb": lambda: self._set_nice(proc.pid, 0)},
            {"label": self._t("ctx.priority.below"), "radio": 2 < cur_nice <= 10, "cb": lambda: self._set_nice(proc.pid, 5)},
            {"label": self._t("ctx.priority.low"), "radio": cur_nice > 10, "cb": lambda: self._set_nice(proc.pid, 15)},
            {"sep": True},
            {"label": self._t("ctx.affinity"), "cb": lambda: self._show_affinity_dialog(proc)},
            {"label": self._t("ctx.open_location"), "disabled": not proc.exe_path, "cb": lambda: self._open_location(proc.exe_path)},
            {"label": self._t("ctx.properties"), "cb": lambda: self._show_properties_dialog(proc)},
        ]
        self._show_popover_menu(widget, items, rect=rect)

    def _on_svc_context_menu(self, row: TableRow, widget: Gtk.Widget, x: float, y: float) -> None:
        svc: backend.ServiceItem | None = row.payload if isinstance(row.payload, backend.ServiceItem) else None
        if svc is None:
            return
        rect = Gdk.Rectangle()
        rect.x, rect.y, rect.width, rect.height = int(x), int(y), 1, 1
        self._show_popover_menu(
            widget,
            [
                {"label": self._t("ctx.svc_start"), "disabled": svc.status == "running", "cb": lambda: self._run_svc(svc.unit, "start")},
                {"label": self._t("ctx.svc_stop"), "disabled": svc.status != "running", "cb": lambda: self._run_svc(svc.unit, "stop")},
                {"label": self._t("ctx.svc_restart"), "cb": lambda: self._run_svc(svc.unit, "restart")},
                {"sep": True},
                {"label": self._t("ctx.goto_process"), "disabled": svc.pid <= 0, "cb": lambda: self._goto_pid(svc.pid)},
            ],
            rect=rect,
        )

    # -----------------------------------------------------------------------
    # Actions Execution
    # -----------------------------------------------------------------------

    def _run_bg(self, fn: Callable[[], tuple[bool, str]], refresh_svc: bool = False, refresh_users: bool = False) -> None:
        def _worker() -> None:
            ok, err = fn()
            def _done() -> bool:
                if not ok and err:
                    self._show_error(err)
                self._sample_and_render(force=True)
                if refresh_svc:
                    self._load_services_async()
                if refresh_users:
                    self._load_users_async()
                return False
            GLib.idle_add(_done)

        threading.Thread(target=_worker, daemon=True).start()

    def _end_selected_app(self, row: TableRow | None) -> None:
        if row is None or not isinstance(row.payload, backend.ProcessGroup):
            return
        grp = row.payload
        def _kill() -> tuple[bool, str]:
            last_err = ""
            for p in grp.children:
                ok, err = self.telemetry.signal_process(p.pid, signal.SIGTERM)
                if not ok and err:
                    last_err = err
            return (last_err == ""), last_err
        self._run_bg(_kill)

    def _goto_process_from_app(self) -> None:
        row = self.apps_table.get_selected_row()
        if row is not None and isinstance(row.payload, backend.ProcessGroup):
            self._goto_pid(row.payload.lead_pid)

    def _goto_pid(self, pid: int) -> None:
        if pid <= 0:
            return
        self.show_all_users = True
        self.chk_all_users.set_active(True)
        self._switch_tab("processes")
        self.proc_table.select_row_id(f"pid:{pid}")
        self._sync_tab_buttons()

    def _end_selected_proc(self, row: TableRow | None) -> None:
        if row is None or not isinstance(row.payload, backend.ProcessInfo):
            return
        self._confirm_kill_proc(row.payload, tree=False)

    def _confirm_kill_proc(self, proc: backend.ProcessInfo, tree: bool = False) -> None:
        dlg = Aero7DialogWindow(
            self,
            title=self._t("dlg.confirm_end.title"),
            icon_name="dialog-warning",
            width=400,
            modal=True,
            resizable=False,
            white_client=False,
        )
        body = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=12)
        body.add_css_class("w7tm-dialog-body")
        ico = make_color_icon("dialog-warning", 32)
        ico.set_valign(Gtk.Align.START)
        body.append(ico)
        lbl = Gtk.Label(label=self._t("dlg.confirm_end.body", name=proc.comm, pid=proc.pid), xalign=0.0)
        lbl.set_wrap(True)
        lbl.set_max_width_chars(44)
        body.append(lbl)
        dlg.client_box.append(body)

        def _do_kill() -> None:
            dlg.close()
            if tree:
                self._run_bg(lambda: self.telemetry.end_process_tree(proc.pid))
            else:
                self._run_bg(lambda: self.telemetry.signal_process(proc.pid, signal.SIGTERM))

        dlg.add_footer_buttons(
            [
                (self._t("btn.end_process"), _do_kill, True),
                (self._t("btn.cancel"), dlg.close, False),
            ],
            footer_class="w7tm-dialog-footer",
            button_class="w7tm-btn",
        )
        dlg.present()

    def _suspend_resume(self, proc: backend.ProcessInfo) -> None:
        sig = signal.SIGCONT if proc.is_suspended else signal.SIGSTOP
        self._run_bg(lambda: self.telemetry.signal_process(proc.pid, sig))

    def _set_nice(self, pid: int, nice_val: int) -> None:
        self._run_bg(lambda: self.telemetry.set_process_nice(pid, nice_val))

    def _open_location(self, exe_path: str) -> None:
        ok, err = self.telemetry.open_file_location(exe_path)
        if not ok and err:
            self._show_error(err)

    def _run_svc(self, unit: str, action: str) -> None:
        self._run_bg(lambda: self.telemetry.control_service(unit, action), refresh_svc=True)

    def _user_session_action(self, action: str) -> None:
        row = self.users_table.get_selected_row()
        if row is None or not isinstance(row.payload, backend.UserSessionItem):
            return
        sid = row.payload.session_id
        self._run_bg(lambda: self.telemetry.session_action(sid, action), refresh_users=True)

    def _run_power(self, action: str) -> None:
        ok, err = self.telemetry.power_action(action)
        if not ok and err:
            self._show_error(err)

    # -----------------------------------------------------------------------
    # Authentic Windows 7 Dialogs (Create New Task, Affinity, Properties, About)
    # -----------------------------------------------------------------------

    def _show_run_task_dialog(self) -> None:
        dlg = Aero7DialogWindow(
            self,
            title=self._t("dlg.run.title"),
            icon_name="system-run",
            width=420,
            modal=True,
            resizable=False,
            white_client=False,
        )
        body = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=10)
        body.add_css_class("w7tm-dialog-body")

        top = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=12)
        ico = make_color_icon("system-run", 32, fallback="utilities-terminal")
        ico.set_valign(Gtk.Align.START)
        top.append(ico)
        desc = Gtk.Label(label=self._t("dlg.run.desc"), xalign=0.0)
        desc.set_wrap(True)
        desc.set_max_width_chars(44)
        top.append(desc)
        body.append(top)

        row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
        row.append(Gtk.Label(label=self._t("dlg.run.open"), xalign=0.0))
        entry = Gtk.Entry()
        entry.add_css_class("w7tm-filter-entry")
        entry.set_hexpand(True)
        row.append(entry)
        body.append(row)

        chk_admin = Gtk.CheckButton(label=self._t("dlg.run.admin"))
        chk_admin.add_css_class("w7tm-check")
        body.append(chk_admin)
        dlg.client_box.append(body)

        def _submit(*_a) -> None:
            cmd = entry.get_text().strip()
            as_admin = chk_admin.get_active()
            dlg.close()
            if cmd:
                ok, err = self.telemetry.run_new_task(cmd, as_admin=as_admin)
                if not ok and err:
                    self._show_error(err)
                elif self.minimize_on_use:
                    self.minimize()

        entry.connect("activate", _submit)
        dlg.add_footer_buttons(
            [(self._t("btn.ok"), _submit, True), (self._t("btn.cancel"), dlg.close, False)],
            footer_class="w7tm-dialog-footer",
            button_class="w7tm-btn",
        )
        dlg.present()
        entry.grab_focus()

    def _show_affinity_dialog(self, proc: backend.ProcessInfo) -> None:
        ncpu = os.cpu_count() or 1
        current = self.telemetry.get_process_affinity(proc.pid) or set(range(ncpu))
        dlg = Aero7DialogWindow(
            self,
            title=self._t("dlg.affinity.title"),
            icon_name="utilities-system-monitor",
            width=360,
            modal=True,
            resizable=False,
            white_client=False,
        )
        body = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8)
        body.add_css_class("w7tm-dialog-body")
        desc = Gtk.Label(label=self._t("dlg.affinity.desc", name=proc.comm, pid=proc.pid), xalign=0.0)
        desc.set_wrap(True)
        body.append(desc)

        chk_all = Gtk.CheckButton(label=self._t("dlg.affinity.all"))
        chk_all.add_css_class("w7tm-check")
        chk_all.set_active(len(current) == ncpu)
        body.append(chk_all)

        grid = Gtk.Grid(column_spacing=12, row_spacing=4)
        cpu_checks: list[Gtk.CheckButton] = []
        syncing = [False]

        def _on_all(b: Gtk.CheckButton) -> None:
            if syncing[0]:
                return
            syncing[0] = True
            st = b.get_active()
            for c in cpu_checks:
                c.set_active(st)
            syncing[0] = False

        def _on_one(_b: Gtk.CheckButton) -> None:
            if syncing[0]:
                return
            syncing[0] = True
            chk_all.set_active(all(c.get_active() for c in cpu_checks))
            syncing[0] = False

        chk_all.connect("toggled", _on_all)
        for i in range(ncpu):
            cb = Gtk.CheckButton(label=f"CPU {i}")
            cb.add_css_class("w7tm-check")
            cb.set_active(i in current)
            cb.connect("toggled", _on_one)
            grid.attach(cb, i % 4, i // 4, 1, 1)
            cpu_checks.append(cb)
        body.append(grid)
        dlg.client_box.append(body)

        def _apply() -> None:
            chosen = {i for i, cb in enumerate(cpu_checks) if cb.get_active()}
            if not chosen:
                return
            dlg.close()
            self._run_bg(lambda: self.telemetry.set_process_affinity(proc.pid, chosen))

        dlg.add_footer_buttons(
            [(self._t("btn.ok"), _apply, True), (self._t("btn.cancel"), dlg.close, False)],
            footer_class="w7tm-dialog-footer",
            button_class="w7tm-btn",
        )
        dlg.present()

    def _show_properties_dialog(self, proc: backend.ProcessInfo) -> None:
        dlg = Aero7DialogWindow(
            self,
            title=self._t("dlg.props.title", name=proc.comm),
            icon_name=proc.icon_name or "utilities-system-monitor",
            width=450,
            modal=True,
            resizable=False,
            white_client=False,
        )
        body = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8)
        body.add_css_class("w7tm-dialog-body")
        grid = Gtk.Grid(column_spacing=12, row_spacing=5)
        rows = [
            (self._t("dlg.props.pid"), str(proc.pid)),
            (self._t("dlg.props.ppid"), str(proc.ppid)),
            (self._t("dlg.props.user"), proc.user),
            (self._t("dlg.props.state"), proc.state),
            (self._t("dlg.props.priority"), f"{_nice_to_label(proc.nice, self.i18n)} (nice {proc.nice})"),
            (self._t("dlg.props.threads"), str(proc.threads)),
            (self._t("dlg.props.handles"), str(proc.handles)),
            (self._t("dlg.props.memory"), f"{proc.mem_bytes // 1024:,} K"),
            (self._t("dlg.props.exe"), proc.exe_path or "—"),
            (self._t("dlg.props.cmd"), proc.cmdline or "—"),
        ]
        for idx, (k, v) in enumerate(rows):
            kl = Gtk.Label(label=k, xalign=0.0)
            kl.add_css_class("w7tm-stat-key")
            kl.set_valign(Gtk.Align.START)
            vl = Gtk.Label(label=v, xalign=0.0)
            vl.add_css_class("w7tm-stat-val")
            vl.set_selectable(True)
            vl.set_wrap(True)
            vl.set_max_width_chars(42)
            grid.attach(kl, 0, idx, 1, 1)
            grid.attach(vl, 1, idx, 1, 1)
        body.append(grid)
        dlg.client_box.append(body)
        dlg.add_footer_buttons(
            [(self._t("btn.ok"), dlg.close, True)],
            footer_class="w7tm-dialog-footer",
            button_class="w7tm-btn",
        )
        dlg.present()

    def _show_about_dialog(self) -> None:
        dlg = Aero7DialogWindow(
            self,
            title=self._t("dlg.about.title"),
            icon_name="utilities-system-monitor",
            width=430,
            modal=True,
            resizable=False,
            white_client=False,
        )
        body = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=14)
        body.add_css_class("w7tm-dialog-body")
        ico = make_color_icon("utilities-system-monitor", 48)
        ico.set_valign(Gtk.Align.START)
        body.append(ico)
        lbl = Gtk.Label(label=self._t("dlg.about.body"), xalign=0.0)
        lbl.set_wrap(True)
        lbl.set_max_width_chars(42)
        body.append(lbl)
        dlg.client_box.append(body)
        dlg.add_footer_buttons(
            [(self._t("btn.ok"), dlg.close, True)],
            footer_class="w7tm-dialog-footer",
            button_class="w7tm-btn",
        )
        dlg.present()

    def _show_error(self, msg: str) -> None:
        dlg = Aero7DialogWindow(
            self,
            title=self._t("dlg.error.title"),
            icon_name="dialog-error",
            width=380,
            modal=True,
            resizable=False,
            white_client=False,
        )
        body = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=12)
        body.add_css_class("w7tm-dialog-body")
        ico = make_color_icon("dialog-error", 32)
        ico.set_valign(Gtk.Align.START)
        body.append(ico)
        lbl = Gtk.Label(label=msg, xalign=0.0)
        lbl.set_wrap(True)
        lbl.set_max_width_chars(40)
        body.append(lbl)
        dlg.client_box.append(body)
        dlg.add_footer_buttons(
            [(self._t("btn.ok"), dlg.close, True)],
            footer_class="w7tm-dialog-footer",
            button_class="w7tm-btn",
        )
        dlg.present()

    # -----------------------------------------------------------------------
    # Live 5-Language Switching & Shutdown
    # -----------------------------------------------------------------------

    def _apply_language(self) -> None:
        self.set_title(self._t("app.title"))
        self.title_lbl.set_text(self._t("app.title"))
        for mid, btn in self.menu_btns.items():
            btn.set_label(self._t(f"menu.{mid}"))
        self.tab_strip.set_labels({tid: self._t(f"tab.{tid}") for tid in VALID_TABS})
        self.filter_entry.set_placeholder_text(self._t("filter.placeholder"))

        self.apps_cols[0].title = self._t("col.task")
        self.apps_cols[1].title = self._t("col.status")
        self.btn_end_task.set_label(self._t("btn.end_task"))
        self.btn_switch_to.set_label(self._t("btn.switch_to"))
        self.btn_new_task.set_label(self._t("btn.new_task"))

        self.proc_cols[0].title = self._t("col.image_name")
        self.proc_cols[1].title = self._t("col.user_name")
        self.proc_cols[2].title = self._t("col.cpu")
        self.proc_cols[3].title = self._t("col.memory")
        self.proc_cols[4].title = self._t("col.description")
        self.chk_all_users.set_label(self._t("btn.show_all_users"))
        self.btn_end_proc.set_label(self._t("btn.end_process"))

        self.svc_cols[0].title = self._t("col.svc_name")
        self.svc_cols[1].title = self._t("col.pid")
        self.svc_cols[2].title = self._t("col.description")
        self.svc_cols[3].title = self._t("col.status")
        self.svc_cols[4].title = self._t("col.svc_group")
        self.btn_refresh_svc.set_label(self._t("btn.refresh_services"))

        self.lbl_gb_cpu_m.set_text(self._t("perf.cpu_usage"))
        self.lbl_gb_cpu_h.set_text(self._t("perf.cpu_history"))
        self.lbl_gb_mem_m.set_text(self._t("perf.mem_usage"))
        self.lbl_gb_mem_h.set_text(self._t("perf.mem_history"))
        self.lbl_gb_phys.set_text(self._t("perf.phys_mem_mb"))
        self.lbl_gb_sys.set_text(self._t("perf.system"))
        self.lbl_gb_kern.set_text(self._t("perf.kernel_mem_mb"))
        self.lbl_gb_hw.set_text(self._t("perf.hardware"))

        for slot, k in (("total", "perf.total"), ("cached", "perf.cached"), ("avail", "perf.available"), ("free", "perf.free")):
            self.k_phys[slot].set_text(self._t(k))
        for slot, k in (("handles", "perf.handles"), ("threads", "perf.threads"), ("procs", "perf.processes"), ("uptime", "perf.uptime"), ("commit", "perf.commit")):
            self.k_sys[slot].set_text(self._t(k))
        for slot, k in (("paged", "perf.paged"), ("nonpaged", "perf.nonpaged")):
            self.k_kern[slot].set_text(self._t(k))
        for slot, k in (("cpu", "perf.cpu_model"), ("speed", "perf.cpu_speed"), ("cores", "perf.cpu_cores"), ("gpu", "perf.gpu")):
            self.k_hw[slot].set_text(self._t(k))

        self.net_legend_lbl.set_text(self._t("net.legend"))
        self.net_cols[0].title = self._t("col.adapter_name")
        self.net_cols[1].title = self._t("col.net_util")
        self.net_cols[2].title = self._t("col.link_speed")
        self.net_cols[3].title = self._t("col.state")

        self.users_cols[0].title = self._t("col.user")
        self.users_cols[1].title = self._t("col.session_id")
        self.users_cols[2].title = self._t("col.status")
        self.users_cols[3].title = self._t("col.client_name")
        self.users_cols[4].title = self._t("col.session")
        self.btn_user_disconnect.set_label(self._t("btn.disconnect"))
        self.btn_user_logoff.set_label(self._t("btn.logoff"))

        for tbl in (self.apps_table, self.proc_table, self.svc_table, self.net_table, self.users_table):
            tbl.header_area.queue_draw()

        if self.last_snap is not None:
            self._update_statusbar(self.last_snap)
        self._sync_paused_badge()
        self._render_active_tab()

    def _on_lang_changed(self, *_args) -> None:
        self.i18n.refresh()
        self.telemetry.set_language(self.i18n.lang)
        self._apply_language()

    def _on_close_request(self, *_args) -> bool:
        self._close_popover()
        if self._timer_id:
            GLib.Source.remove(self._timer_id)
            self._timer_id = 0
        return False


# ---------------------------------------------------------------------------
# Single-Instance GTK4 Application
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
        ensure_aero7_css()
        css_path = Path(__file__).resolve().parent / "taskmgr.css"
        if css_path.is_file():
            provider = Gtk.CssProvider()
            provider.load_from_path(str(css_path))
            display = Gdk.Display.get_default()
            if display is not None:
                Gtk.StyleContext.add_provider_for_display(
                    display,
                    provider,
                    Gtk.STYLE_PROVIDER_PRIORITY_USER + 20,
                )

    def do_activate(self) -> None:
        self._ensure_css()
        if self._win is None:
            self._win = Aero7TaskManagerWindow(self)
            self._win.connect("destroy", self._on_win_destroy)
        self._win.present()

    def do_command_line(self, command_line: Gio.ApplicationCommandLine) -> int:
        self._ensure_css()
        argv = command_line.get_arguments()[1:]
        tab = "processes"
        for arg in argv:
            if arg.startswith("--tab="):
                cand = arg.split("=", 1)[1].strip().lower()
                if cand in VALID_TABS:
                    tab = cand
        if self._win is None:
            self._win = Aero7TaskManagerWindow(self, initial_tab=tab)
            self._win.connect("destroy", self._on_win_destroy)
        else:
            self._win._switch_tab(tab)
        self._win.present()
        return 0

    def _on_win_destroy(self, *_args) -> None:
        self._win = None


def main() -> int:
    app = Aero7TaskManagerApp()
    return app.run(sys.argv)


if __name__ == "__main__":
    raise SystemExit(main())
