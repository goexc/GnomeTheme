#!/usr/bin/env python3
"""
Aero7 Control Panel - 1:1 Native GTK4 Windows 7 Ultimate Control Panel (control.exe)
Engineered natively for AlmaLinux 10 (GNOME 47-49 / GTK 4.16 / PyGObject / Cairo).

Focused shell window inheriting from `Aero7AppWindow` (`src/apps/common/aero7_window.py`)
with canonical 3-tier CSS priority (`810` chrome -> `812` app/dialogs -> `815` dynamic glass),
plus CLI entrypoint (`python3 .../aero7_control_panel.py [--page ...] [--view ...] [--dialog ...]`).

Submodules under `src/apps/controlpanel/`:
  - `cp_i18n.py`                     5-language strings (`en`, `zh-CN`, `zh-TW`, `ja`, `ko`)
  - `backend/system_backend.py`      System, programs, network, power, region, user probes & Cairo artwork
  - `backend/personalize_backend.py` 7 Aero themes, slideshow systemd, window color, avatars, fonts
  - `backend/hardware_backend.py`    Display Option A scaling, sound schemes, mouse/XCursor, MIME apps
  - `dialogs/*.py`                   Classic Win32 `.cpl` modals (`intl`, `desk`, `mmsys`, `main`)
  - `pages/*.py`                     Home, system, personalization, accounts/fonts & hardware sub-pages
"""

from __future__ import annotations

import importlib.util
import json
import os
import sys
from pathlib import Path
from typing import Any, Callable

import gi

gi.require_version("Gtk", "4.0")
gi.require_version("Gdk", "4.0")
gi.require_version("Gio", "2.0")

from gi.repository import Gdk, Gio, GLib, Gtk  # noqa: E402

_CP_DIR = str(Path(__file__).resolve().parent)
_APPS_DIR = str(Path(__file__).resolve().parent.parent)
if _APPS_DIR not in sys.path:
    sys.path.insert(0, _APPS_DIR)
if _CP_DIR not in sys.path:
    sys.path.insert(0, _CP_DIR)

from common.aero7_nav_bar import Win7NavBar  # noqa: E402
from common.aero7_window import (  # noqa: E402
    Aero7AppWindow,
    Aero7PropertySheetDialog,  # noqa: F401
    BaseI18n,
    Win32MenuPopover,
    ensure_aero7_css,  # noqa: F401
    load_aero7_gsettings,  # noqa: F401
    load_app_css,
    make_color_icon,
    show_aero7_info_dialog,
)
from controlpanel import ensure_controlpanel_css  # noqa: E402, F401
from controlpanel.cp_i18n import (  # noqa: E402, F401
    ALL_STRINGS as _ALL_STRINGS,
    CP_STRINGS,
    HW_STRINGS,
    PERS_STRINGS,
    STRINGS,
)
from controlpanel.backend.hardware_backend import cleanup_hardware_timers  # noqa: E402
from controlpanel.backend.personalize_backend import (  # noqa: E402
    _schema_has_key,
    cleanup_personalize_timers,
    sync_personalization_from_gsettings,
)
from controlpanel.backend.system_backend import (  # noqa: E402, F401
    APP_ID,
    GLASS_SWATCHES,
    IDLE_DELAY_OPTIONS,
    LANG_CODES,
    PAGE_ALIASES,
    VALID_PAGES,
    VALID_VIEWS,
    PackageItem,
    _REGION_LOCATIONS,
    _REGION_LONG_DATE_PATTERNS,
    _REGION_LONG_TIME_PATTERNS,
    _REGION_SHORT_DATE_PATTERNS,
    _REGION_SHORT_TIME_PATTERNS,
    _hex_to_rgb,
    clear_box,
    clear_flowbox,
    collect_backlight_info,
    collect_network_info,
    collect_packages_raw,
    collect_power_profiles,
    collect_region_info,
    collect_system_info,
    collect_user_info,
    format_bytes,
    format_region_preview,
    get_gnome_version,
    highlight_search_markup,
    load_gnome_session_gsettings,
    make_analog_clock_widget,
    make_glass_swatch_tile,
    make_net_connector,
    make_sys_aurora_background,
    make_sys_edition_orb,
    make_sys_genuine_badge,
    make_sys_sidebar_aurora,
    make_uac_shield_icon,
    parse_human_size,
    resolve_executable,
    resolve_page_alias,
    set_backlight_percent_async,
    spawn_detached,
)
from controlpanel.dialogs.deskicons_dialog import open_desktop_icons_dialog  # noqa: E402
from controlpanel.dialogs.devmgmt_dialog import (  # noqa: E402, F401
    Aero7DeviceManagerDialog,
    open_device_manager_dialog,
)
from controlpanel.dialogs.diskmgmt_dialog import (  # noqa: E402, F401
    Aero7DiskManagementDialog,
    open_disk_management_dialog,
)
from controlpanel.dialogs.firewall_dialog import (  # noqa: E402, F401
    Aero7FirewallAppsDialog,
    Aero7FirewallToggleDialog,
    open_firewall_apps_dialog,
    open_firewall_toggle_dialog,
)
from controlpanel.dialogs.fontview_dialog import (  # noqa: E402, F401
    Aero7FontViewerWindow,
    open_font_viewer_window,
)
from controlpanel.dialogs.keyboard_dialog import (  # noqa: E402, F401
    Aero7KeyboardPropertiesDialog,
    open_keyboard_properties_dialog,
)
from controlpanel.dialogs.mouse_dialog import open_mouse_properties_dialog  # noqa: E402
from controlpanel.dialogs.region_dialog import (  # noqa: E402, F401
    Aero7RegionPropertiesDialog,
    load_region_prefs,
    open_region_properties_dialog,
)
from controlpanel.dialogs.sound_dialog import open_sound_properties_dialog  # noqa: E402
from controlpanel.dialogs.sysdm_dialog import (  # noqa: E402, F401
    Aero7SystemPropertiesDialog,
    open_system_properties_dialog,
)
from controlpanel.dialogs.taskbar_props_dialog import (  # noqa: E402, F401
    Aero7TaskbarPropertiesDialog,
    open_taskbar_properties_dialog,
)
from controlpanel.dialogs.timedate_dialog import (  # noqa: E402, F401
    Aero7DateTimeDialog,
    open_timedate_properties_dialog,
)
from controlpanel.pages.accounts_fonts_pages import (  # noqa: E402
    rebuild_change_picture_page,
    rebuild_fonts_page,
    rebuild_users_page,
)
from controlpanel.pages.hardware_pages import (  # noqa: E402
    rebuild_default_programs_page,
    rebuild_display_page,
    rebuild_mouse_page,
    rebuild_sound_page,
)
from controlpanel.pages.home_pages import (  # noqa: E402
    applet_specs,
    category_specs,
    render_home_content,
)
from controlpanel.pages.personalize_pages import (  # noqa: E402
    rebuild_desktop_background_page,
    rebuild_personalization_page,
    rebuild_window_color_page,
)
from controlpanel.pages.system_pages import (  # noqa: E402
    apply_program_filter,
    ensure_clock_timer,
    load_packages_async,
    rebuild_firewall_page,
    rebuild_network_page,
    rebuild_power_page,
    rebuild_programs_page,
    rebuild_region_page,
    rebuild_system_page,
)


_CP_ADDRESS_ROUTES: dict[str, tuple[str, str]] = {
    "control panel": ("home_view", "category"),
    "control": ("home_view", "category"),
    "home": ("home_view", "category"),
    "控制面板": ("home_view", "category"),
    "控制台": ("home_view", "category"),
    "コントロール パネル": ("home_view", "category"),
    "제어판": ("home_view", "category"),
    "all control panel items": ("home_view", "large"),
    "all items": ("home_view", "large"),
    "所有控制面板项": ("home_view", "large"),
    "所有控制台項目": ("home_view", "large"),
    "すべてのコントロール パネル項目": ("home_view", "large"),
    "모든 제어판 항목": ("home_view", "large"),
    "system and security": ("page", "system"),
    "system": ("page", "system"),
    "系统和安全": ("page", "system"),
    "系统": ("page", "system"),
    "系統與安全性": ("page", "system"),
    "系統": ("page", "system"),
    "システムとセキュリティ": ("page", "system"),
    "システム": ("page", "system"),
    "시스템 및 보안": ("page", "system"),
    "시스템": ("page", "system"),
    "sysdm": ("sysdm_dialog", "computer_name"),
    "sysdm.cpl": ("sysdm_dialog", "computer_name"),
    "system properties": ("sysdm_dialog", "computer_name"),
    "系统属性": ("sysdm_dialog", "computer_name"),
    "device manager": ("devmgmt_dialog", ""),
    "devmgmt": ("devmgmt_dialog", ""),
    "devmgmt.msc": ("devmgmt_dialog", ""),
    "设备管理器": ("devmgmt_dialog", ""),
    "裝置管理員": ("devmgmt_dialog", ""),
    "デバイス マネージャー": ("devmgmt_dialog", ""),
    "장치 관리자": ("devmgmt_dialog", ""),
    "disk management": ("diskmgmt_dialog", ""),
    "diskmgmt": ("diskmgmt_dialog", ""),
    "diskmgmt.msc": ("diskmgmt_dialog", ""),
    "磁盘管理": ("diskmgmt_dialog", ""),
    "磁碟管理": ("diskmgmt_dialog", ""),
    "ディスクの管理": ("diskmgmt_dialog", ""),
    "디스크 관리": ("diskmgmt_dialog", ""),
    "firewall": ("page", "firewall"),
    "firewall.cpl": ("page", "firewall"),
    "wf.msc": ("page", "firewall"),
    "windows firewall": ("page", "firewall"),
    "windows 防火墙": ("page", "firewall"),
    "防火墙": ("page", "firewall"),
    "windows 防火牆": ("page", "firewall"),
    "防火牆": ("page", "firewall"),
    "windows ファイアウォール": ("page", "firewall"),
    "ファイアウォール": ("page", "firewall"),
    "windows 방화벽": ("page", "firewall"),
    "방화벽": ("page", "firewall"),
    "advanced system settings": ("sysdm_dialog", "advanced"),
    "高级系统设置": ("sysdm_dialog", "advanced"),
    "system protection": ("sysdm_dialog", "protection"),
    "系统保护": ("sysdm_dialog", "protection"),
    "remote settings": ("sysdm_dialog", "remote"),
    "远程设置": ("sysdm_dialog", "remote"),
    "appearance and personalization": ("page", "personalization"),
    "personalization": ("page", "personalization"),
    "外观和个性化": ("page", "personalization"),
    "个性化": ("page", "personalization"),
    "外觀及個人化": ("page", "personalization"),
    "個人化": ("page", "personalization"),
    "デスクトップのカスタマイズ": ("page", "personalization"),
    "個人設定": ("page", "personalization"),
    "모양 및 개인 설정": ("page", "personalization"),
    "개인 설정": ("page", "personalization"),
    "desktop background": ("page", "desktop_background"),
    "桌面背景": ("page", "desktop_background"),
    "window color": ("page", "window_color"),
    "window color and appearance": ("page", "window_color"),
    "窗口颜色": ("page", "window_color"),
    "窗口颜色和外观": ("page", "window_color"),
    "fonts": ("page", "fonts"),
    "字体": ("page", "fonts"),
    "字型": ("page", "fonts"),
    "フォント": ("page", "fonts"),
    "글꼴": ("page", "fonts"),
    "folder options": ("folder_options", ""),
    "folder-options": ("folder_options", ""),
    "folder_options": ("folder_options", ""),
    "文件夹选项": ("folder_options", ""),
    "資料夾選項": ("folder_options", ""),
    "フォルダー オプション": ("folder_options", ""),
    "폴더 옵션": ("folder_options", ""),
    "programs": ("page", "programs"),
    "programs and features": ("page", "programs"),
    "appwiz.cpl": ("page", "programs"),
    "程序": ("page", "programs"),
    "程序和功能": ("page", "programs"),
    "default programs": ("page", "default_programs"),
    "默认程序": ("page", "default_programs"),
    "network and internet": ("page", "network"),
    "network and sharing center": ("page", "network"),
    "ncpa.cpl": ("page", "network"),
    "网络和共享中心": ("page", "network"),
    "power options": ("page", "power"),
    "powercfg.cpl": ("page", "power"),
    "电源选项": ("page", "power"),
    "hardware and sound": ("page", "sound"),
    "sound": ("page", "sound"),
    "声音": ("page", "sound"),
    "mmsys.cpl": ("sound_dialog", "playback"),
    "display": ("page", "display"),
    "显示": ("page", "display"),
    "mouse": ("page", "mouse"),
    "鼠标": ("page", "mouse"),
    "main.cpl": ("mouse_dialog", "pointers"),
    "keyboard": ("keyboard_dialog", "speed"),
    "keyboard.cpl": ("keyboard_dialog", "speed"),
    "键盘": ("keyboard_dialog", "speed"),
    "clock, language, and region": ("page", "region"),
    "region and language": ("page", "region"),
    "区域和语言": ("page", "region"),
    "intl.cpl": ("region_dialog", ""),
    "date and time": ("timedate_dialog", "datetime"),
    "timedate.cpl": ("timedate_dialog", "datetime"),
    "日期和时间": ("timedate_dialog", "datetime"),
    "user accounts": ("page", "users"),
    "user accounts and family safety": ("page", "users"),
    "用户账户": ("page", "users"),
    "change your picture": ("page", "change_picture"),
    "更改图片": ("page", "change_picture"),
    "taskbar and start menu": ("taskbar_dialog", "taskbar"),
    "任务栏和「开始」菜单": ("taskbar_dialog", "taskbar"),
    "desk.cpl": ("deskicons_dialog", ""),
    "desktop icon settings": ("deskicons_dialog", ""),
}


def resolve_control_panel_address(raw_text: str) -> tuple[str, str] | None:
    """Resolve an edited Control Panel address bar path, alias, or `.cpl` name to an action tuple."""
    cleaned = (raw_text or "").strip()
    if not cleaned:
        return ("home_view", "category")
    low = cleaned.lower()
    for prefix in ("aero7://controlpanel/", "aero7://controlpanel", "control://"):
        if low.startswith(prefix):
            cleaned = cleaned[len(prefix):].strip()
            break
    if not cleaned:
        return ("home_view", "category")

    # Split on Windows-style `\`, POSIX `/`, or breadcrumb chevrons `>` / `▸`
    parts = [
        seg.strip()
        for seg in cleaned.replace("▸", "\\").replace(">", "\\").replace("/", "\\").split("\\")
        if seg.strip()
    ]
    candidates: list[str] = []
    if parts:
        candidates.append(parts[-1].lower())
    candidates.append(cleaned.strip().lower())

    for cand in candidates:
        if cand in _CP_ADDRESS_ROUTES:
            return _CP_ADDRESS_ROUTES[cand]
        alias_page = resolve_page_alias(cand)
        if alias_page is not None:
            return ("page", alias_page)
    return None


# ---------------------------------------------------------------------------
# Main Aero7 Control Panel Window (Inherits Shared Aero7AppWindow Base)
# ---------------------------------------------------------------------------

class Aero7ControlPanelWindow(Aero7AppWindow):
    def __init__(
        self,
        app: Gtk.Application,
        initial_page: str = "home",
        initial_view: str = "category",
    ) -> None:
        cp_dir = Path(__file__).resolve().parent
        super().__init__(
            app,
            title="Control Panel",
            icon_name="preferences-system",
            width=1120,
            height=720,
            extra_css=cp_dir / "controlpanel.css",
            custom_titlebar=True,
            custom_client=True,
            window_css_class="aero7-cp-window",
            add_default_window_class=False,
            dwm_extended_margins=(9, 9, 75, 9),
        )
        load_app_css(cp_dir / "controlpanel_dialogs.css")

        self._destroyed: bool = False
        self._built_pages: set[str] = set()
        self.set_size_request(860, 580)

        self.session_gsettings = load_gnome_session_gsettings()
        self.i18n = BaseI18n(_ALL_STRINGS, self.gsettings)
        self._hw_timers: dict[str, int] = {}
        self._pers_timers: dict[str, int] = {}
        self._font_cache: list[dict[str, Any]] | None = None
        self._font_page_gen: int = 0

        resolved_init = resolve_page_alias(initial_page)
        self.current_page: str = resolved_init or "home"
        self.view_mode: str = initial_view if initial_view in VALID_VIEWS else "category"
        self.search_query: str = ""
        self.history: list[tuple[str, str]] = []
        self._history_queries: list[str] = []
        self.history_idx: int = -1

        self._syncing: bool = False
        self._lang_rebuild_pending: bool = False
        self._clock_timer_id: int = 0
        self._notice_timer_id: int = 0

        # Programs & Features async cache & models
        self._pkg_loaded: bool = False
        self._pkg_loading: bool = False
        self._pkg_raw_cache: list[dict[str, Any]] = []
        self._pkg_source_filter: str = "ALL"
        self._pkg_filter_text: str = ""
        self._pkg_store: Gio.ListStore | None = None
        self._pkg_filter: Gtk.CustomFilter | None = None
        self._pkg_selection: Gtk.SingleSelection | None = None
        self._prog_show_details_pane: bool = True
        self._prog_view_density: str = "details"

        # Live widget refs updated on ticks / GSettings / refresh
        self._clock_da: Gtk.DrawingArea | None = None
        self._clock_time_lbl: Gtk.Label | None = None
        self._clock_date_lbl: Gtk.Label | None = None
        self._clock_preview_labels: dict[str, Gtk.Label] = {}
        self._power_show_additional: bool = False
        self._power_show_plan_settings: bool = False
        self._region_active_tab: int = 0
        self._region_props_dlg: Any = None
        self._taskbar_props_dlg: Any = None
        self._timedate_props_dlg: Any = None
        self._keyboard_props_dlg: Any = None
        self._sysdm_props_dlg: Any = None
        self._devmgmt_dlg: Any = None
        self._diskmgmt_dlg: Any = None
        self._folder_options_dlg: Any = None
        self._font_viewer_wins: list[Any] = []
        self._region_prefs: dict[str, Any] = load_region_prefs()
        self._pers_widgets: dict[str, Any] = {}
        self._reg_widgets: dict[str, Any] = {}
        self._prog_widgets: dict[str, Any] = {}
        self._change_picture_return_page: str = "users"
        self._wc_sync_fn: Callable[[], None] | None = None

        self._build_chrome()
        self._build_pages()
        self._connect_gsettings_signals()
        self._install_shortcuts()

        self.connect("notify::is-active", self._on_window_active_changed)
        self._on_window_active_changed()
        self.connect("close-request", self._on_close_request)
        self.connect("destroy", self._on_destroy_cleanup)
        self.navigate(self.current_page, view_mode=self.view_mode, record_history=True)

    @property
    def _settings(self) -> Gio.Settings | None:
        return self.gsettings

    @property
    def _i18n(self) -> BaseI18n:
        return self.i18n

    def t(self, key: str, **kwargs: Any) -> str:
        return self.i18n.t(key, **kwargs)

    def _on_window_active_changed(self, *_args: Any) -> None:
        active = bool(self.is_active())
        if hasattr(self, "_nav_bar") and hasattr(self._nav_bar, "set_backdrop"):
            self._nav_bar.set_backdrop(not active)

    # ------------------------------------------------------------------
    # Top 75px/80px Extended Aero7 Glass Chrome (1:1 Pixel Match to Aero7 Explorer, ADR-0003 Win7 125%)
    # ------------------------------------------------------------------

    def _build_chrome(self) -> None:
        self.titlebar_overlay = Gtk.Overlay()
        self.titlebar_overlay.add_css_class("aero7-titlebar")

        self.titlebar_handle = Gtk.WindowHandle()
        self.titlebar_handle.set_hexpand(True)
        self.titlebar_handle.set_vexpand(True)
        self.attach_titlebar_system_menu_gesture(self.titlebar_handle)
        self.titlebar_overlay.set_child(self.titlebar_handle)

        # Bottom-aligned Navigation Row: [<-][->][v]  [Crystal Breadcrumb Bar]  [Crystal Search Box]
        nav_row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=0)
        nav_row.add_css_class("aero7-nav-row")
        nav_row.set_hexpand(True)
        nav_row.set_valign(Gtk.Align.END)
        self.titlebar_handle.set_child(nav_row)

        # Fused Windows 7 ExplorerFrame Back / Forward Orbs + Peanut Glass Capsule + History Dropdown
        self.nav_bar = Win7NavBar(
            on_back=self.go_back,
            on_forward=self.go_forward,
            on_history=self._show_history_popover,
            large=True,
        )
        self._nav_bar = self.nav_bar
        self.btn_back = self.nav_bar.btn_back
        self.btn_forward = self.nav_bar.btn_forward
        self.btn_history = self.nav_bar.btn_history
        nav_row.append(self.nav_bar)

        # Recessed Translucent Crystal-White Breadcrumb Address Bar
        self.addr_box = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=0)
        self.addr_box.add_css_class("aero7-address-box")
        self.addr_box.set_hexpand(True)
        self.addr_box.set_valign(Gtk.Align.CENTER)

        self.addr_icon = make_color_icon("preferences-system", 16, "aero7-address-icon")
        self.addr_box.append(self.addr_icon)

        self.addr_stack = Gtk.Stack()
        self.addr_stack.set_transition_type(Gtk.StackTransitionType.NONE)
        self.addr_stack.set_hexpand(True)

        self.crumb_box = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=0)
        self.crumb_box.set_hexpand(True)
        crumb_click = Gtk.GestureClick()
        crumb_click.set_button(1)
        crumb_click.connect("pressed", self._on_crumb_area_clicked)
        self.crumb_box.add_controller(crumb_click)
        self.addr_stack.add_named(self.crumb_box, "crumbs")

        self.path_entry = Gtk.Entry()
        self.path_entry.add_css_class("aero7-path-entry")
        self.path_entry.set_hexpand(True)
        self.path_entry.connect("activate", self._on_path_entry_activate)
        path_focus = Gtk.EventControllerFocus()
        path_focus.connect("leave", lambda _c: self._exit_address_edit_mode())
        self.path_entry.add_controller(path_focus)
        path_key = Gtk.EventControllerKey()
        path_key.connect("key-pressed", self._on_path_entry_key)
        self.path_entry.add_controller(path_key)
        self.addr_stack.add_named(self.path_entry, "entry")
        self.addr_stack.set_visible_child_name("crumbs")
        self.addr_box.append(self.addr_stack)

        self.btn_addr_drop = Gtk.Button()
        self.btn_addr_drop.add_css_class("aero7-addr-action")
        self.btn_addr_drop.add_css_class("aero7-addr-drop")
        self.btn_addr_drop.set_focus_on_click(False)
        self.btn_addr_drop.set_child(
            make_color_icon("aero7-addr-dropdown", 12, "aero7-bar-icon", fallback="pan-down-symbolic")
        )
        self.btn_addr_drop.connect("clicked", self._show_address_dropdown)
        self.addr_box.append(self.btn_addr_drop)

        self.btn_refresh = Gtk.Button()
        self.btn_refresh.add_css_class("aero7-addr-action")
        self.btn_refresh.set_focus_on_click(False)
        self.btn_refresh.set_child(
            make_color_icon("aero7-addr-refresh", 16, "aero7-bar-icon", fallback="view-refresh-symbolic")
        )
        self.btn_refresh.connect("clicked", lambda _b: self.refresh_current_page())
        self.addr_box.append(self.btn_refresh)
        nav_row.append(self.addr_box)

        # Side-by-Side Recessed Crystal-White Live Search Box
        search_box = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=0)
        search_box.add_css_class("aero7-search-box")
        search_box.set_valign(Gtk.Align.CENTER)

        self.search_entry = Gtk.Entry()
        self.search_entry.add_css_class("aero7-search-entry")
        self.search_entry.set_hexpand(True)
        self.search_entry.set_width_chars(19)
        self.search_entry.connect("changed", self._on_search_changed)
        search_box.append(self.search_entry)

        self.btn_search_icon = Gtk.Button()
        self.btn_search_icon.add_css_class("aero7-search-icon-btn")
        self.btn_search_icon.set_child(Gtk.Image.new_from_icon_name("edit-find-symbolic"))
        self.btn_search_icon.connect("clicked", self._on_search_icon_clicked)
        search_box.append(self.btn_search_icon)
        nav_row.append(search_box)

        # Flush-top Zero-Gap Win7 Crystal Caption Capsule (- [] x) at y=0 top-right.
        # Keep caption_wrap outside Gtk.WindowHandle (sibling on titlebar_overlay) so
        # WindowHandle's drag gesture can never swallow Close clicks.
        caption_wrap = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL)
        caption_wrap.add_css_class("aero7-caption-wrap")
        caption_wrap.set_halign(Gtk.Align.END)
        caption_wrap.set_valign(Gtk.Align.START)
        self.win_controls = Gtk.WindowControls(side=Gtk.PackType.END)
        caption_wrap.append(self.win_controls)
        self.titlebar_overlay.add_overlay(caption_wrap)

        self.set_titlebar(self.titlebar_overlay)

        # Etched Double-Bevel Pure-White Client Interior
        self.client_frame = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=0)
        self.client_frame.add_css_class("aero7-client-frame")
        self.client_frame.set_hexpand(True)
        self.client_frame.set_vexpand(True)
        self.set_child(self.client_frame)

        # Optional transient inline notice banner
        self.notice_bar = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
        self.notice_bar.add_css_class("cp-notice-bar")
        self.notice_bar.set_visible(False)
        self.notice_label = Gtk.Label(xalign=0.0)
        self.notice_label.set_hexpand(True)
        self.notice_label.set_wrap(True)
        self.notice_bar.append(self.notice_label)
        notice_close = Gtk.Button()
        notice_close.add_css_class("aero7-search-icon-btn")
        notice_close.set_child(Gtk.Image.new_from_icon_name("window-close-symbolic"))
        notice_close.connect("clicked", lambda _b: self.notice_bar.set_visible(False))
        self.notice_bar.append(notice_close)
        self.client_frame.append(self.notice_bar)

        # Main Page Stack
        self.page_stack = Gtk.Stack()
        self.page_stack.set_transition_type(Gtk.StackTransitionType.NONE)
        self.page_stack.set_hexpand(True)
        self.page_stack.set_vexpand(True)
        self.client_frame.append(self.page_stack)

    # ------------------------------------------------------------------
    # Popover & Action Dispatch
    # ------------------------------------------------------------------

    def _make_popover(self, parent: Gtk.Widget) -> Gtk.Popover:
        self._close_popover()
        return self.make_popover(parent)

    def _make_win32_menu(
        self,
        anchor: Gtk.Widget,
        *,
        min_width: int = 190,
        extra_class: str = "",
    ) -> Win32MenuPopover:
        self._close_popover()
        pop = Win32MenuPopover(anchor, min_width=min_width, extra_class=extra_class)
        self._active_popover = pop
        return pop

    def _close_popover(self) -> None:
        if self._active_popover is not None:
            try:
                if hasattr(self._active_popover, "close_submenus"):
                    self._active_popover.close_submenus()  # type: ignore[union-attr]
                self._active_popover.popdown()
                self._active_popover.unparent()
            except Exception:
                pass
            self._active_popover = None

    def _add_popover_row(
        self,
        box: Gtk.Box,
        label: str,
        callback: Callable[[], Any],
        pop: Gtk.Popover,
        active: bool = False,
        checked: bool | None = None,
    ) -> None:
        btn = Gtk.Button()
        btn.add_css_class("aero7-menu-row")
        if active:
            btn.add_css_class("active-mode")
        prefix = "● " if checked is True else ("   " if checked is False else "")
        lbl = Gtk.Label(label=f"{prefix}{label}", xalign=0.0)
        btn.set_child(lbl)
        btn.connect("clicked", lambda _b: (pop.popdown(), callback()))
        box.append(btn)

    def _show_notice(self, message: str) -> None:
        self.notice_label.set_text(message)
        self.notice_bar.set_visible(True)
        if self._notice_timer_id:
            GLib.source_remove(self._notice_timer_id)
        self._notice_timer_id = GLib.timeout_add_seconds(6, self._hide_notice_timeout)

    def _hide_notice_timeout(self) -> bool:
        self._notice_timer_id = 0
        if self._destroyed:
            return False
        self.notice_bar.set_visible(False)
        return False

    def _open_sound_dialog_or_page(
        self,
        initial_tab: str = "playback",
        fallback_page: str = "sound",
    ) -> None:
        """Open the 4-tab Win32 Sound Properties dialog (`mmsys.cpl`), falling back to sub-page."""
        try:
            open_sound_properties_dialog(self, initial_tab=initial_tab)
            return
        except Exception:
            pass
        self.navigate(fallback_page, record_history=True)

    def _dispatch_action(self, action: tuple[str, str]) -> None:
        kind, target = action
        if kind == "home_view":
            self._go_home_clear(target if target in VALID_VIEWS else "category")
            return
        if kind == "folder_options":
            self.open_folder_options_dialog()
            return
        if kind == "sysdm_dialog":
            tab_map = {
                "computer_name": 0,
                "computer": 0,
                "hardware": 1,
                "devmgr": 1,
                "advanced": 2,
                "protection": 3,
                "remote": 4,
            }
            tab_idx = tab_map.get((target or "computer_name").strip().lower(), 0)
            self.open_system_properties_dialog(initial_tab=tab_idx)
            return
        if kind == "devmgmt_dialog":
            self.open_device_manager_dialog()
            return
        if kind == "diskmgmt_dialog":
            self.open_disk_management_dialog()
            return
        if kind == "firewall_dialog":
            sub = (target or "").strip().lower()
            self.navigate("firewall", record_history=True)
            if sub in ("apps", "allow"):
                open_firewall_apps_dialog(self, on_changed=lambda: rebuild_firewall_page(self))
            elif sub in ("toggle", "onoff"):
                open_firewall_toggle_dialog(self, on_changed=lambda: rebuild_firewall_page(self))
            return
        if kind == "mouse_dialog":
            open_mouse_properties_dialog(self, initial_tab=target or "pointers")
            return
        if kind == "region_dialog":
            self.open_region_properties_dialog(0)
            return
        if kind == "deskicons_dialog":
            open_desktop_icons_dialog(self)
            return
        if kind == "sound_dialog":
            self._open_sound_dialog_or_page(initial_tab=target or "playback", fallback_page="sound")
            return
        if kind == "taskbar_dialog":
            tab_map = {"taskbar": 0, "start": 1, "start_menu": 1, "toolbars": 2}
            tab_idx = tab_map.get((target or "taskbar").strip().lower(), 0)
            self.open_taskbar_properties_dialog(initial_tab=tab_idx)
            return
        if kind == "timedate_dialog":
            tab_map = {"datetime": 0, "date": 0, "clocks": 1, "additional": 1, "ntp": 2, "internet": 2}
            tab_idx = tab_map.get((target or "datetime").strip().lower(), 0)
            self.open_timedate_properties_dialog(initial_tab=tab_idx)
            return
        if kind == "keyboard_dialog":
            tab_map = {"speed": 0, "hardware": 1}
            tab_idx = tab_map.get((target or "speed").strip().lower(), 0)
            self.open_keyboard_properties_dialog(initial_tab=tab_idx)
            return
        if kind == "fontview":
            self.open_font_viewer_window(font_path=target or None)
            return
        if kind == "page":
            self.navigate(target, record_history=True)
            return
        if kind == "gcc":
            if target == "datetime":
                self.open_timedate_properties_dialog(0)
                return
            if target == "keyboard":
                self.open_keyboard_properties_dialog(0)
                return
            ok, cmd = spawn_detached(("gnome-control-center",), (target,))
            if not ok:
                self._show_notice(self.i18n.t("notice.launch_missing", cmd=cmd))
            return
        if kind == "app":
            app_map: dict[str, tuple[tuple[str, ...], tuple[str, ...]]] = {
                "taskmgr": (
                    ("~/.local/bin/aero7-taskmgr", "aero7-taskmgr", "gnome-system-monitor"),
                    (),
                ),
                "explorer": (
                    ("~/.local/bin/aero7-explorer", "aero7-explorer", "nautilus"),
                    (),
                ),
                "explorer-home": (
                    ("~/.local/bin/aero7-explorer", "aero7-explorer", "nautilus"),
                    (str(Path.home()),),
                ),
                "gadgets": (
                    ("~/.local/bin/aero7-gadgets", "aero7-gadgets"),
                    (),
                ),
                "aero7-prefs": (
                    ("gnome-extensions",),
                    ("prefs", "aero7-glass@aero7-theme"),
                ),
            }
            cands, args = app_map.get(target, ((target,), ()))
            ok, cmd = spawn_detached(cands, args)
            if not ok:
                self._show_notice(self.i18n.t("notice.launch_missing", cmd=cmd))

    # ------------------------------------------------------------------
    # Navigation, History & Breadcrumb Bar
    # ------------------------------------------------------------------

    def _page_title(self, page_id: str) -> str:
        mapping = {
            "home": "app.title",
            "system": "app.system",
            "personalization": "app.personalization",
            "desktop_background": "app.desktop_background",
            "window_color": "app.window_color",
            "personalization_sound": "app.sound",
            "programs": "app.programs",
            "network": "app.network",
            "power": "app.power",
            "region": "app.region",
            "users": "app.users",
            "change_picture": "app.change_picture",
            "sound": "app.sound",
            "display": "app.display",
            "mouse": "app.mouse",
            "default_programs": "app.default_programs",
            "fonts": "app.fonts",
            "firewall": "app.firewall",
        }
        return self.i18n.t(mapping.get(page_id, "app.title"))

    def _page_icon(self, page_id: str) -> str:
        mapping = {
            "home": "preferences-system",
            "system": "computer",
            "personalization": "preferences-desktop-wallpaper",
            "desktop_background": "preferences-desktop-wallpaper",
            "window_color": "preferences-desktop-wallpaper",
            "personalization_sound": "audio-x-generic",
            "programs": "system-software-install",
            "network": "network-workgroup",
            "power": "preferences-system",
            "region": "web-browser",
            "users": "system-users",
            "change_picture": "system-users",
            "sound": "audio-x-generic",
            "display": "preferences-desktop-wallpaper",
            "mouse": "preferences-system",
            "default_programs": "system-software-install",
            "fonts": "preferences-desktop-font",
            "firewall": "security-high",
        }
        if page_id == "fonts":
            display = Gdk.Display.get_default()
            if display is not None:
                theme = Gtk.IconTheme.get_for_display(display)
                if theme.has_icon("aero7-cp-fonts"):
                    return "aero7-cp-fonts"
        return mapping.get(page_id, "preferences-system")

    def _rebuild_personalization_sound_page(self) -> str:
        ps_container = self._page_containers.get("personalization_sound")
        if ps_container is not None:
            clear_box(ps_container)
        try:
            rebuild_sound_page(self, from_personalization=True)
        except TypeError:
            rebuild_sound_page(self)
        if ps_container is not None and ps_container.get_first_child() is not None:
            return "personalization_sound"
        return "sound"

    def _sync_history_queries_len(self) -> None:
        while len(self._history_queries) < len(self.history):
            self._history_queries.append("")
        if len(self._history_queries) > len(self.history):
            self._history_queries = self._history_queries[: len(self.history)]

    def _current_history_query(self) -> str:
        self._sync_history_queries_len()
        if 0 <= self.history_idx < len(self._history_queries):
            return self._history_queries[self.history_idx]
        return ""

    def _push_history_entry(self, page_id: str, view_mode: str, search_query: str = "") -> None:
        self._sync_history_queries_len()
        entry = (page_id, view_mode)
        if self.history_idx >= 0:
            self.history = self.history[: self.history_idx + 1]
            self._history_queries = self._history_queries[: self.history_idx + 1]
        self.history.append(entry)
        self._history_queries.append(search_query)
        if len(self.history) > 40:
            self.history = self.history[-40:]
            self._history_queries = self._history_queries[-40:]
        self.history_idx = len(self.history) - 1

    def navigate(
        self,
        page_id: str,
        view_mode: str | None = None,
        record_history: bool = True,
        *,
        _search_query: str | None = None,
    ) -> None:
        resolved = resolve_page_alias(page_id)
        page_id = resolved or "home"
        if view_mode in VALID_VIEWS:
            self.view_mode = view_mode

        prev_page = self.current_page
        if prev_page == "window_color" and page_id != "window_color":
            self._wc_sync_fn = None
        if page_id == "change_picture" and prev_page != "change_picture":
            if prev_page in ("personalization", "users", "home"):
                self._change_picture_return_page = prev_page
        self.current_page = page_id

        # Restore explicit TravelLog search query, or clear top search when leaving Home search results
        if _search_query is not None:
            self._syncing = True
            self.search_query = _search_query
            self.search_entry.set_text(_search_query)
            self._syncing = False
        elif prev_page == "home" and page_id != "home" and self.search_query:
            self._syncing = True
            self.search_query = ""
            self.search_entry.set_text("")
            self._syncing = False

        if record_history:
            entry = (page_id, self.view_mode)
            target_q = self.search_query if page_id == "home" else ""
            if (
                self.history_idx < 0
                or self.history[self.history_idx] != entry
                or self._current_history_query() != target_q
            ):
                self._push_history_entry(page_id, self.view_mode, target_q)

        self._update_nav_buttons()
        self._rebuild_breadcrumbs()
        self._update_search_chrome()

        # Refresh dynamic content on target page (lazy instantiation on first visit)
        visible_stack_name = page_id
        if page_id == "home":
            self._render_home_content()
            self._built_pages.add("home")
        elif page_id == "system":
            self._rebuild_system_page()
            self._built_pages.add("system")
        elif page_id == "personalization":
            self._rebuild_personalization_page()
            self._built_pages.add("personalization")
        elif page_id == "desktop_background":
            rebuild_desktop_background_page(self)
            self._built_pages.add("desktop_background")
        elif page_id == "window_color":
            rebuild_window_color_page(self)
            self._built_pages.add("window_color")
        elif page_id == "personalization_sound":
            visible_stack_name = self._rebuild_personalization_sound_page()
            self._built_pages.add("personalization_sound")
        elif page_id == "programs":
            if "programs" not in self._built_pages:
                self._rebuild_programs_page()
                self._built_pages.add("programs")
            if not self._pkg_loaded and not self._pkg_loading:
                load_packages_async(self)
        elif page_id == "network":
            self._rebuild_network_page()
            self._built_pages.add("network")
        elif page_id == "power":
            self._rebuild_power_page()
            self._built_pages.add("power")
        elif page_id == "region":
            self._rebuild_region_page()
            self._built_pages.add("region")
        elif page_id == "users":
            self._rebuild_users_page()
            self._built_pages.add("users")
        elif page_id == "change_picture":
            rebuild_change_picture_page(self, collect_user_info)
            self._built_pages.add("change_picture")
        elif page_id == "sound":
            rebuild_sound_page(self)
            self._built_pages.add("sound")
        elif page_id == "display":
            rebuild_display_page(self)
            self._built_pages.add("display")
        elif page_id == "mouse":
            rebuild_mouse_page(self)
            self._built_pages.add("mouse")
        elif page_id == "default_programs":
            rebuild_default_programs_page(self)
            self._built_pages.add("default_programs")
        elif page_id == "fonts":
            rebuild_fonts_page(self)
            self._built_pages.add("fonts")
        elif page_id == "firewall":
            rebuild_firewall_page(self)
            self._built_pages.add("firewall")

        self.page_stack.set_visible_child_name(visible_stack_name)

        title = self._page_title(page_id)
        if page_id != "home":
            self.set_title(f"{title} - {self.i18n.t('app.title')}")
        else:
            self.set_title(title)

        icon_name = self._page_icon(page_id)
        self.addr_icon.set_from_icon_name(icon_name)

        # Manage 1s ticking clock only while on Region page
        self._ensure_clock_timer(page_id == "region")

    def go_back(self) -> None:
        if self.history_idx > 0:
            self.history_idx -= 1
            self._sync_history_queries_len()
            page_id, view_mode = self.history[self.history_idx]
            q = self._history_queries[self.history_idx]
            self.navigate(page_id, view_mode=view_mode, record_history=False, _search_query=q)

    def go_forward(self) -> None:
        if self.history_idx + 1 < len(self.history):
            self.history_idx += 1
            self._sync_history_queries_len()
            page_id, view_mode = self.history[self.history_idx]
            q = self._history_queries[self.history_idx]
            self.navigate(page_id, view_mode=view_mode, record_history=False, _search_query=q)

    def refresh_current_page(self) -> None:
        if self.current_page == "programs":
            self._pkg_loaded = False
            load_packages_async(self)
        elif self.current_page == "personalization":
            self._rebuild_personalization_page()
        elif self.current_page == "fonts":
            rebuild_fonts_page(self, force_rescan=True)
        else:
            self.navigate(self.current_page, view_mode=self.view_mode, record_history=False)

    def _update_nav_buttons(self) -> None:
        self.btn_back.set_sensitive(self.history_idx > 0)
        self.btn_forward.set_sensitive(self.history_idx + 1 < len(self.history))
        self.btn_history.set_sensitive(len(self.history) > 1)
        self.btn_back.set_tooltip_text(self.i18n.t("nav.back"))
        self.btn_forward.set_tooltip_text(self.i18n.t("nav.forward"))
        self.btn_history.set_tooltip_text(self.i18n.t("nav.recent"))
        self.btn_addr_drop.set_tooltip_text(self.i18n.t("nav.addr_history"))
        self.btn_refresh.set_tooltip_text(self.i18n.t("nav.refresh"))

    def _show_history_popover(self, btn: Gtk.Button) -> None:
        pop = self._make_win32_menu(btn, min_width=210)
        if not self.history:
            pop.add_item(self.i18n.t("nav.no_history"), sensitive=False)
        else:
            self._sync_history_queries_len()
            for idx in range(len(self.history) - 1, -1, -1):
                pg, vm = self.history[idx]
                hq = self._history_queries[idx]
                if hq:
                    lbl_txt = f"{self.i18n.t('crumb.search')}: {hq}"
                else:
                    lbl_txt = self._page_title(pg)
                    if pg == "home" and vm != "category":
                        lbl_txt = f"{lbl_txt} ({self.i18n.t('crumb.all_items')})"

                def _jump(i: int = idx, p: str = pg, v: str = vm, sq: str = hq) -> None:
                    self.history_idx = i
                    self.navigate(p, view_mode=v, record_history=False, _search_query=sq)

                is_cur = idx == self.history_idx
                pop.add_item(
                    lbl_txt,
                    _jump,
                    checked=is_cur,
                    radio=True,
                    bold=is_cur,
                )
        self.nav_bar.set_history_open(True)
        pop.connect("closed", lambda _p: self.nav_bar.set_history_open(False))
        pop.popup()

    def _show_address_dropdown(self, btn: Gtk.Button) -> None:
        pop = self._make_win32_menu(btn, min_width=240)
        is_home_cat = self.current_page == "home" and self.view_mode == "category"
        is_home_all = self.current_page == "home" and self.view_mode != "category"
        pop.add_item(
            self.i18n.t("crumb.root"),
            lambda: self._go_home_clear("category"),
            icon_name="preferences-system",
            checked=is_home_cat,
            radio=True,
            bold=is_home_cat,
        )
        pop.add_item(
            self.i18n.t("crumb.all_items"),
            lambda: self._go_home_clear("large"),
            icon_name="preferences-system",
            checked=is_home_all,
            radio=True,
            bold=is_home_all,
        )

        seen: set[str] = {"home"}
        recent_pages: list[str] = []
        for pg, _vm in reversed(self.history):
            if pg not in seen and pg in VALID_PAGES:
                seen.add(pg)
                recent_pages.append(pg)
        if recent_pages:
            pop.add_separator()
            for pg in recent_pages[:8]:
                is_cur = pg == self.current_page
                pop.add_item(
                    self._page_title(pg),
                    lambda p=pg: self.navigate(p, record_history=True),
                    icon_name=self._page_icon(pg),
                    checked=is_cur,
                    radio=True,
                    bold=is_cur,
                )

        pop.add_separator()
        for pg in ("system", "personalization", "programs", "network", "power", "region", "users"):
            if pg in seen:
                continue
            is_cur = pg == self.current_page
            pop.add_item(
                self._page_title(pg),
                lambda p=pg: self.navigate(p, record_history=True),
                icon_name=self._page_icon(pg),
                checked=is_cur,
                radio=True,
                bold=is_cur,
            )
        pop.popup()

    def _show_crumb_pages_popover(self, btn: Gtk.Button, scope: str = "root") -> None:
        pop = self._make_win32_menu(btn, min_width=220)
        scope_map: dict[str, list[tuple[str, str | None, str]]] = {
            "cat.system": [
                ("system", None, self.i18n.t("app.system")),
                ("firewall", None, self.i18n.t("app.firewall")),
                ("power", None, self.i18n.t("app.power")),
            ],
            "cat.network": [
                ("network", None, self.i18n.t("app.network")),
            ],
            "cat.hardware": [
                ("power", None, self.i18n.t("app.power")),
                ("sound", None, self.i18n.t("app.sound")),
                ("display", None, self.i18n.t("app.display")),
                ("mouse", None, self.i18n.t("app.mouse")),
            ],
            "cat.programs": [
                ("programs", None, self.i18n.t("app.programs")),
                ("default_programs", None, self.i18n.t("app.default_programs")),
            ],
            "cat.users": [
                ("users", None, self.i18n.t("app.users")),
                ("change_picture", None, self.i18n.t("app.change_picture")),
            ],
            "cat.appearance": [
                ("personalization", None, self.i18n.t("app.personalization")),
                ("desktop_background", None, self.i18n.t("app.desktop_background")),
                ("window_color", None, self.i18n.t("app.window_color")),
                ("fonts", None, self.i18n.t("app.fonts")),
            ],
            "cat.clock": [
                ("region", None, self.i18n.t("app.region")),
            ],
            "personalization": [
                ("desktop_background", None, self.i18n.t("app.desktop_background")),
                ("window_color", None, self.i18n.t("app.window_color")),
                ("personalization_sound", None, self.i18n.t("app.sound")),
            ],
        }
        items = scope_map.get(scope)
        if not items:
            items = [
                ("home", "category", self.i18n.t("sidebar.home")),
                ("home", "large", self.i18n.t("crumb.all_items")),
                ("system", None, self.i18n.t("app.system")),
                ("firewall", None, self.i18n.t("app.firewall")),
                ("personalization", None, self.i18n.t("app.personalization")),
                ("programs", None, self.i18n.t("app.programs")),
                ("network", None, self.i18n.t("app.network")),
                ("power", None, self.i18n.t("app.power")),
                ("region", None, self.i18n.t("app.region")),
                ("users", None, self.i18n.t("app.users")),
                ("sound", None, self.i18n.t("app.sound")),
                ("display", None, self.i18n.t("app.display")),
                ("mouse", None, self.i18n.t("app.mouse")),
                ("default_programs", None, self.i18n.t("app.default_programs")),
                ("fonts", None, self.i18n.t("app.fonts")),
            ]
        for idx, (pg, vm, label) in enumerate(items):
            if scope == "root" and idx == 2:
                pop.add_separator()
            is_cur = (pg == self.current_page) and (vm is None or vm == self.view_mode)
            pop.add_item(
                label,
                lambda p=pg, v=vm: self.navigate(p, view_mode=v, record_history=True),
                icon_name=self._page_icon(pg),
                checked=is_cur,
                radio=True,
                bold=is_cur,
            )
        pop.popup()

    def _rebuild_breadcrumbs(self) -> None:
        clear_box(self.crumb_box)

        def _add_crumb(text: str, on_click: Callable[[], Any], current: bool = False) -> None:
            b = Gtk.Button(label=text)
            b.add_css_class("aero7-crumb-btn")
            b.set_focus_on_click(False)
            if current:
                b.add_css_class("current")
            b.connect("clicked", lambda _b: on_click())
            self.crumb_box.append(b)

        def _add_chev(scope: str = "root") -> None:
            c = Gtk.Button(label="▸")
            c.add_css_class("aero7-crumb-chev")
            c.set_focus_on_click(False)
            c.connect("clicked", lambda btn, sc=scope: self._show_crumb_pages_popover(btn, scope=sc))
            self.crumb_box.append(c)

        is_root_cat = (
            self.current_page == "home"
            and self.view_mode == "category"
            and not self.search_query
        )
        _add_crumb(
            self.i18n.t("crumb.root"),
            lambda: self._go_home_clear("category"),
            current=is_root_cat,
        )
        _add_chev("root")

        cat_parent_map = {
            "system": "cat.system",
            "firewall": "cat.system",
            "network": "cat.network",
            "power": "cat.hardware",
            "sound": "cat.hardware",
            "display": "cat.hardware",
            "mouse": "cat.hardware",
            "programs": "cat.programs",
            "default_programs": "cat.programs",
            "region": "cat.clock",
            "users": "cat.users",
            "fonts": "cat.appearance",
        }

        if self.current_page == "home" and self.search_query:
            _add_crumb(self.i18n.t("crumb.search"), lambda: None, current=True)
        elif self.current_page == "home" and self.view_mode != "category":
            _add_crumb(
                self.i18n.t("crumb.all_items"),
                lambda: self._go_home_clear(self.view_mode),
                current=True,
            )
            _add_chev("root")
        elif self.current_page == "personalization":
            _add_crumb(
                self.i18n.t("cat.appearance"),
                lambda: self._go_home_clear("category"),
                current=False,
            )
            _add_chev("cat.appearance")
            _add_crumb(
                self.i18n.t("app.personalization"),
                lambda: self.refresh_current_page(),
                current=True,
            )
        elif self.current_page in ("desktop_background", "window_color", "personalization_sound"):
            _add_crumb(
                self.i18n.t("cat.appearance"),
                lambda: self._go_home_clear("category"),
                current=False,
            )
            _add_chev("cat.appearance")
            _add_crumb(
                self.i18n.t("app.personalization"),
                lambda: self.navigate("personalization", record_history=True),
                current=False,
            )
            _add_chev("personalization")
            _add_crumb(
                self._page_title(self.current_page),
                lambda: self.refresh_current_page(),
                current=True,
            )
        elif self.current_page == "change_picture":
            _add_crumb(
                self.i18n.t("cat.users"),
                lambda: self.navigate("users", record_history=True),
                current=False,
            )
            _add_chev("cat.users")
            _add_crumb(
                self.i18n.t("app.users"),
                lambda: self.navigate("users", record_history=True),
                current=False,
            )
            _add_chev("cat.users")
            _add_crumb(
                self.i18n.t("app.change_picture"),
                lambda: self.refresh_current_page(),
                current=True,
            )
        elif self.current_page != "home":
            parent_key = cat_parent_map.get(self.current_page)
            if self.view_mode == "category" and parent_key:
                _add_crumb(
                    self.i18n.t(parent_key),
                    lambda: self._go_home_clear("category"),
                    current=False,
                )
                _add_chev(parent_key)
            else:
                _add_crumb(
                    self.i18n.t("crumb.all_items"),
                    lambda: self._go_home_clear("large"),
                    current=False,
                )
                _add_chev("root")
            _add_crumb(
                self._page_title(self.current_page),
                lambda: self.refresh_current_page(),
                current=True,
            )

    def _go_home_clear(self, view_mode: str) -> None:
        if self.search_query:
            self._syncing = True
            self.search_query = ""
            self.search_entry.set_text("")
            self._syncing = False
        self.navigate("home", view_mode=view_mode, record_history=True)

    def _current_address_text(self) -> str:
        root = self.i18n.t("crumb.root")
        if self.current_page == "home":
            if self.view_mode != "category":
                return f"{root}\\{self.i18n.t('crumb.all_items')}"
            return root
        cat_parent_map = {
            "system": "cat.system",
            "firewall": "cat.system",
            "network": "cat.network",
            "power": "cat.hardware",
            "sound": "cat.hardware",
            "display": "cat.hardware",
            "mouse": "cat.hardware",
            "programs": "cat.programs",
            "default_programs": "cat.programs",
            "region": "cat.clock",
            "users": "cat.users",
            "fonts": "cat.appearance",
            "personalization": "cat.appearance",
        }
        if self.current_page in ("desktop_background", "window_color", "personalization_sound"):
            return (
                f"{root}\\{self.i18n.t('cat.appearance')}\\"
                f"{self.i18n.t('app.personalization')}\\{self._page_title(self.current_page)}"
            )
        if self.current_page == "change_picture":
            return (
                f"{root}\\{self.i18n.t('cat.users')}\\"
                f"{self.i18n.t('app.users')}\\{self._page_title(self.current_page)}"
            )
        parent_key = cat_parent_map.get(self.current_page)
        if self.view_mode == "category" and parent_key:
            return f"{root}\\{self.i18n.t(parent_key)}\\{self._page_title(self.current_page)}"
        return f"{root}\\{self.i18n.t('crumb.all_items')}\\{self._page_title(self.current_page)}"

    def _on_crumb_area_clicked(
        self,
        _gesture: Gtk.GestureClick,
        _n_press: int,
        x: float,
        y: float,
    ) -> None:
        picked = self.crumb_box.pick(x, y, Gtk.PickFlags.DEFAULT)
        cur = picked
        while cur is not None and cur is not self.crumb_box:
            if isinstance(cur, Gtk.Button):
                return
            cur = cur.get_parent()
        self._enter_address_edit_mode()

    def _enter_address_edit_mode(self) -> None:
        self.path_entry.set_text(self._current_address_text())
        self.addr_stack.set_visible_child_name("entry")
        self.path_entry.grab_focus()
        self.path_entry.select_region(0, -1)

    def _exit_address_edit_mode(self) -> None:
        if self.addr_stack.get_visible_child_name() != "crumbs":
            self.addr_stack.set_visible_child_name("crumbs")

    def _on_path_entry_key(
        self,
        _ctrl: Gtk.EventControllerKey,
        keyval: int,
        _keycode: int,
        _state: Gdk.ModifierType,
    ) -> bool:
        if keyval == Gdk.KEY_Escape:
            self._exit_address_edit_mode()
            return True
        return False

    def _on_path_entry_activate(self, entry: Gtk.Entry) -> None:
        raw = entry.get_text().strip()
        self._exit_address_edit_mode()
        action = resolve_control_panel_address(raw)
        if action is not None:
            self._dispatch_action(action)
            return
        if raw:
            self.search_entry.set_text(raw)
            self.search_entry.grab_focus()

    # ------------------------------------------------------------------
    # Live Search Box
    # ------------------------------------------------------------------

    def _update_search_chrome(self) -> None:
        if self.current_page == "programs":
            self.search_entry.set_placeholder_text(self.i18n.t("search.placeholder_programs"))
        else:
            self.search_entry.set_placeholder_text(self.i18n.t("search.placeholder"))

        has_text = bool(self.search_entry.get_text().strip())
        if has_text:
            self.btn_search_icon.set_child(
                make_color_icon("aero7-search-clear", 14, "aero7-bar-icon", fallback="window-close-symbolic")
            )
            self.btn_search_icon.set_tooltip_text(self.i18n.t("search.clear"))
        else:
            self.btn_search_icon.set_child(
                make_color_icon("aero7-search-lens", 16, "aero7-bar-icon", fallback="edit-find-symbolic")
            )
            self.btn_search_icon.set_tooltip_text(self.i18n.t("search.placeholder"))

    def _on_search_changed(self, entry: Gtk.Entry) -> None:
        if self._syncing:
            return
        q = entry.get_text().strip()
        self._update_search_chrome()

        if self.current_page == "programs":
            self._pkg_filter_text = q
            inline = self._prog_widgets.get("filter_entry")
            if inline is not None and inline.get_text().strip() != q:
                self._syncing = True
                inline.set_text(q)
                self._syncing = False
            apply_program_filter(self)
            return

        self.search_query = q
        if q:
            if self.current_page != "home":
                # Preserve origin sub-page in TravelLog so Back returns to the exact origin page
                if self.history_idx < 0 or self.history[self.history_idx][0] != self.current_page:
                    self._push_history_entry(self.current_page, self.view_mode, "")
                self._push_history_entry("home", self.view_mode, q)
                self.current_page = "home"
                self.page_stack.set_visible_child_name("home")
                self.addr_icon.set_from_icon_name("preferences-system")
                self._ensure_clock_timer(False)
            else:
                if self._current_history_query() == "":
                    if self.history_idx < 0:
                        self._push_history_entry("home", self.view_mode, "")
                    self._push_history_entry("home", self.view_mode, q)
                else:
                    self._sync_history_queries_len()
                    self._history_queries[self.history_idx] = q
            self._update_nav_buttons()
        self._rebuild_breadcrumbs()
        self._render_home_content()

    def _on_search_icon_clicked(self, _btn: Gtk.Button) -> None:
        if self.search_entry.get_text():
            self.search_entry.set_text("")
        else:
            self.search_entry.grab_focus()

    # ------------------------------------------------------------------
    # Reusable Sub-Page Builders (Sidebar + White Content + Blue Rules)
    # ------------------------------------------------------------------

    def _make_section_header(
        self,
        title: str,
        right_widget: Gtk.Widget | None = None,
    ) -> Gtk.Box:
        row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
        row.add_css_class("cp-section-header")
        row.set_hexpand(True)
        lbl = Gtk.Label(label=title, xalign=0.0)
        lbl.add_css_class("cp-section-title")
        lbl.set_valign(Gtk.Align.CENTER)
        row.append(lbl)
        rule = Gtk.Box()
        rule.add_css_class("cp-section-rule")
        rule.set_hexpand(True)
        rule.set_valign(Gtk.Align.CENTER)
        row.append(rule)
        if right_widget is not None:
            right_widget.set_valign(Gtk.Align.CENTER)
            row.append(right_widget)
        return row

    def _make_help_button(self, page_id: str) -> Gtk.Button:
        """Authentic Windows 7 18px glossy sapphire circular '?' help button."""
        btn = Gtk.Button()
        btn.add_css_class("cp-win7-help-btn")
        btn.set_focus_on_click(False)
        btn.set_cursor_from_name("pointer")
        btn.set_tooltip_text(self.i18n.t("help.tooltip"))
        btn.set_child(
            make_color_icon("aero7-help-orb", 18, "cp-help-orb-icon", fallback="help-about-symbolic")
        )
        btn.connect("clicked", lambda _b, pid=page_id: self._show_page_help(pid))
        return btn

    def _show_page_help(self, page_id: str) -> None:
        t = self.i18n.t
        body_key_map = {
            "system": "help.body_system",
            "programs": "help.body_programs",
            "network": "help.body_network",
            "power": "help.body_power",
            "region": "help.body_region",
        }
        body_key = body_key_map.get(page_id, "help.body_default")
        show_aero7_info_dialog(
            self,
            title=t("help.dialog_title"),
            heading=self._page_title(page_id),
            message=t(body_key),
            icon_name="aero7-help-orb",
            title_icon="aero7-help-orb",
            ok_label=t("reg.dialog_ok"),
            width=420,
        )

    def _make_win7_link(
        self,
        label: str,
        on_click: Callable[[], Any],
        icon_name: str | None = None,
        wrap: bool = True,
        uac: bool = False,
        markup: str | None = None,
    ) -> Gtk.Button:
        btn = Gtk.Button()
        btn.add_css_class("cp-task-link")
        btn.add_css_class("cp-win7-link")
        btn.set_halign(Gtk.Align.START)
        btn.set_focus_on_click(False)
        btn.set_cursor_from_name("pointer")
        if uac or icon_name:
            inner = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=5)
            inner.set_valign(Gtk.Align.CENTER)
            if uac:
                inner.append(make_uac_shield_icon(15))
            elif icon_name:
                inner.append(make_color_icon(icon_name, 16, "cp-cat-icon"))
            lbl = Gtk.Label(xalign=0.0)
            if markup is not None:
                lbl.set_markup(markup)
            else:
                lbl.set_text(label)
            lbl.set_wrap(wrap)
            inner.append(lbl)
            btn.set_child(inner)
        else:
            lbl = Gtk.Label(xalign=0.0)
            if markup is not None:
                lbl.set_markup(markup)
            else:
                lbl.set_text(label)
            lbl.set_wrap(wrap)
            btn.set_child(lbl)
        btn.connect("clicked", lambda _b: on_click())
        return btn

    def _make_groupbox(self, title: str) -> tuple[Gtk.Box, Gtk.Box]:
        """Classic Win32 GroupBox with blue title and subtle 1px #D5DFE5 frame."""
        outer = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=4)
        outer.set_hexpand(True)
        lbl = Gtk.Label(label=title, xalign=0.0)
        lbl.add_css_class("cp-win7-group-title")
        outer.append(lbl)
        body = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=6)
        body.add_css_class("cp-win7-groupbox")
        body.set_hexpand(True)
        outer.append(body)
        return outer, body

    def _make_kv_row(
        self,
        key_text: str,
        val_text: str,
        strong: bool = False,
        key_width: int = 0,
    ) -> Gtk.Box:
        row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=12)
        row.set_margin_top(2)
        row.set_margin_bottom(2)
        kl = Gtk.Label(label=key_text, xalign=0.0)
        kl.add_css_class("cp-field-key")
        if key_width > 0:
            kl.set_size_request(key_width, -1)
        kl.set_valign(Gtk.Align.START)
        row.append(kl)

        vl = Gtk.Label(label=val_text, xalign=0.0)
        vl.add_css_class("cp-field-val-strong" if strong else "cp-field-val")
        vl.set_wrap(True)
        vl.set_selectable(True)
        vl.set_hexpand(True)
        row.append(vl)
        return row

    def _make_sidebar(
        self,
        active_page: str,
        primary_links: list[tuple[Any, ...]],
        see_also_links: list[tuple[str, Callable[[], Any]]],
        sidebar_style: str = "default",
    ) -> Gtk.Widget:
        sb = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=2)
        if sidebar_style == "system":
            sb.set_margin_top(16)
            sb.set_margin_bottom(14)
            sb.set_margin_start(14)
            sb.set_margin_end(12)
        else:
            sb.add_css_class("cp-sidebar")
        sb.set_vexpand(True)

        home_btn = Gtk.Button()
        home_btn.add_css_class("cp-sidebar-link")
        home_btn.add_css_class("home-link")
        home_btn.set_focus_on_click(False)
        home_btn.set_cursor_from_name("pointer")
        home_btn.set_margin_bottom(12)
        hl = Gtk.Label(label=self.i18n.t("sidebar.home"), xalign=0.0)
        hl.set_wrap(True)
        home_btn.set_child(hl)
        home_btn.connect("clicked", lambda _b: self._go_home_clear("category"))
        sb.append(home_btn)

        for entry in primary_links:
            label = str(entry[0])
            cb = entry[1]
            is_active = bool(entry[2]) if len(entry) > 2 else False
            icon_tag = str(entry[3]) if len(entry) > 3 and entry[3] else ""

            b = Gtk.Button()
            b.add_css_class("cp-sidebar-link")
            if is_active:
                b.add_css_class("active-link")
            b.set_focus_on_click(False)
            b.set_cursor_from_name("pointer")
            if icon_tag:
                row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=5)
                row.set_valign(Gtk.Align.CENTER)
                if icon_tag == "uac":
                    row.append(make_uac_shield_icon(14))
                else:
                    row.append(make_color_icon(icon_tag, 15, "cp-cat-icon"))
                lbl = Gtk.Label(label=label, xalign=0.0)
                lbl.set_wrap(True)
                row.append(lbl)
                b.set_child(row)
            else:
                lbl = Gtk.Label(label=label, xalign=0.0)
                lbl.set_wrap(True)
                b.set_child(lbl)
            b.connect("clicked", lambda _b, fn=cb: fn())
            sb.append(b)

        spacer = Gtk.Box()
        spacer.set_vexpand(True)
        sb.append(spacer)

        if see_also_links:
            sa_hdr = Gtk.Label(label=self.i18n.t("sidebar.see_also"), xalign=0.0)
            sa_hdr.add_css_class("cp-sidebar-section")
            sa_hdr.set_margin_top(10)
            sb.append(sa_hdr)

            for label, cb in see_also_links:
                b = Gtk.Button()
                b.add_css_class("cp-sidebar-link")
                b.set_focus_on_click(False)
                b.set_cursor_from_name("pointer")
                lbl = Gtk.Label(label=label, xalign=0.0)
                lbl.set_wrap(True)
                b.set_child(lbl)
                b.connect("clicked", lambda _b, fn=cb: fn())
                sb.append(b)

        if sidebar_style == "system":
            overlay = Gtk.Overlay()
            overlay.add_css_class("cp-win7-sys-sidebar")
            overlay.set_vexpand(True)
            overlay.set_size_request(206, -1)
            overlay.set_child(make_sys_sidebar_aurora())
            overlay.add_overlay(sb)
            return overlay

        return sb

    def _make_subpage_shell(
        self,
        active_page: str,
        primary_links: list[tuple[Any, ...]],
        see_also_links: list[tuple[str, Callable[[], Any]]],
        scrollable: bool = True,
        sidebar_style: str = "default",
        show_help: bool = True,
    ) -> tuple[Gtk.Box, Gtk.Box]:
        root = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=0)
        root.set_hexpand(True)
        root.set_vexpand(True)

        sb = self._make_sidebar(
            active_page,
            primary_links,
            see_also_links,
            sidebar_style=sidebar_style,
        )
        root.append(sb)

        content = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8)
        content.add_css_class("cp-content-pane")
        content.set_hexpand(True)
        content.set_vexpand(True)

        right_widget: Gtk.Widget
        if scrollable:
            sw = Gtk.ScrolledWindow()
            sw.set_policy(Gtk.PolicyType.NEVER, Gtk.PolicyType.AUTOMATIC)
            sw.set_hexpand(True)
            sw.set_vexpand(True)
            sw.set_child(content)
            right_widget = sw
        else:
            right_widget = content

        if show_help:
            right_overlay = Gtk.Overlay()
            right_overlay.set_hexpand(True)
            right_overlay.set_vexpand(True)
            right_overlay.set_child(right_widget)

            help_btn = self._make_help_button(active_page)
            help_btn.set_halign(Gtk.Align.END)
            help_btn.set_valign(Gtk.Align.START)
            help_btn.set_margin_top(8)
            help_btn.set_margin_end(12)
            right_overlay.add_overlay(help_btn)
            root.append(right_overlay)
        else:
            root.append(right_widget)

        return root, content

    # ------------------------------------------------------------------
    # Page Stack & Thin Sub-Page Delegates
    # ------------------------------------------------------------------

    def _build_pages(self) -> None:
        self._page_containers: dict[str, Gtk.Box] = {}
        self._built_pages.clear()
        for page_id in VALID_PAGES:
            box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=0)
            box.set_hexpand(True)
            box.set_vexpand(True)
            self._page_containers[page_id] = box
            self.page_stack.add_named(box, page_id)

    def _category_specs(self) -> list[dict[str, Any]]:
        return category_specs(self)

    def _applet_specs(self) -> list[dict[str, Any]]:
        return applet_specs(self)

    def _render_home_content(self) -> None:
        render_home_content(self)

    def _rebuild_system_page(self) -> None:
        rebuild_system_page(self)

    def _rebuild_personalization_page(self) -> None:
        rebuild_personalization_page(self, make_glass_swatch_tile)

    def _set_glass_color(self, hex_color: str) -> None:
        if self.gsettings is None:
            return
        try:
            self.gsettings.set_string("glass-tint-color", hex_color)
        except Exception:
            pass
        self._sync_personalization_from_gsettings()

    def _reset_personalization_defaults(self, _btn: Gtk.Button) -> None:
        if self.gsettings is None:
            return
        for key in (
            "glass-tint-color",
            "blur-radius",
            "glass-opacity",
            "window-blur-radius",
            "window-glass-opacity",
            "streak-intensity",
            "enable-aero-peek",
            "enable-flip3d",
            "enable-hot-track-glow",
            "enable-window-glass",
        ):
            try:
                self.gsettings.reset(key)
            except Exception:
                pass
        self._sync_personalization_from_gsettings()

    def _sync_personalization_from_gsettings(self) -> None:
        sync_personalization_from_gsettings(self)

    def _rebuild_programs_page(self) -> None:
        rebuild_programs_page(self)

    def _rebuild_network_page(self) -> None:
        rebuild_network_page(self)

    def _rebuild_power_page(self) -> None:
        rebuild_power_page(self)

    def open_region_properties_dialog(self, initial_tab: int = 0) -> Aero7RegionPropertiesDialog:
        return open_region_properties_dialog(self, initial_tab=initial_tab)

    def open_taskbar_properties_dialog(self, initial_tab: int = 0) -> Aero7TaskbarPropertiesDialog:
        return open_taskbar_properties_dialog(self, initial_tab=initial_tab)

    def open_timedate_properties_dialog(self, initial_tab: int = 0) -> Aero7DateTimeDialog:
        return open_timedate_properties_dialog(self, initial_tab=initial_tab)

    def open_keyboard_properties_dialog(self, initial_tab: int = 0) -> Aero7KeyboardPropertiesDialog:
        return open_keyboard_properties_dialog(self, initial_tab=initial_tab)

    def open_system_properties_dialog(self, initial_tab: int = 0) -> Aero7SystemPropertiesDialog:
        dlg = open_system_properties_dialog(self, initial_tab=initial_tab)
        self._sysdm_props_dlg = dlg
        return dlg

    def open_device_manager_dialog(self) -> Aero7DeviceManagerDialog:
        dlg = open_device_manager_dialog(self)
        self._devmgmt_dlg = dlg
        return dlg

    def open_disk_management_dialog(self) -> Aero7DiskManagementDialog:
        dlg = open_disk_management_dialog(self)
        self._diskmgmt_dlg = dlg
        return dlg

    def open_folder_options_dialog(self) -> Any:
        """Open Aero7 Explorer's 3-tab Windows 7 Folder Options (`Aero7FolderOptionsDialog`)."""
        if self._folder_options_dlg is not None:
            try:
                self._folder_options_dlg.present()
                return self._folder_options_dlg
            except Exception:
                self._folder_options_dlg = None

        here = Path(__file__).resolve()
        explorer_candidates = (
            here.parents[2] / "explorer",
            Path.home() / ".local" / "share" / "aero7-glass" / "explorer",
            Path("/usr/share/aero7-glass-suite/explorer"),
        )
        explorer_dir = next(
            (d for d in explorer_candidates if (d / "folder_options_dialog.py").is_file()),
            None,
        )
        if explorer_dir is None:
            self._show_notice(self.i18n.t("notice.launch_missing", cmd="aero7-explorer"))
            return None

        def _load_mod(mod_name: str, file_path: Path) -> Any:
            existing = sys.modules.get(mod_name)
            if existing is not None:
                return existing
            spec = importlib.util.spec_from_file_location(mod_name, str(file_path))
            if spec is None or spec.loader is None:
                raise ImportError(f"Cannot load {file_path}")
            mod = importlib.util.module_from_spec(spec)
            sys.modules[mod_name] = mod
            spec.loader.exec_module(mod)
            return mod

        try:
            fopt_mod = _load_mod("aero7_cp_explorer_folder_options", explorer_dir / "folder_options_dialog.py")
            i18n_mod = _load_mod("aero7_cp_explorer_i18n", explorer_dir / "i18n.py")
        except Exception as exc:
            self._show_notice(str(exc))
            return None

        prefs_path = Path(
            os.environ.get("XDG_CONFIG_HOME") or (Path.home() / ".config")
        ) / "aero7-explorer" / "prefs.json"
        raw_prefs: dict[str, Any] = {}
        try:
            if prefs_path.is_file():
                loaded = json.loads(prefs_path.read_text(encoding="utf-8"))
                if isinstance(loaded, dict):
                    raw_prefs = loaded
        except Exception:
            raw_prefs = {}

        state = fopt_mod.FolderOptionsState(
            show_hidden=bool(raw_prefs.get("show_hidden", False)),
            hide_extensions=bool(raw_prefs.get("hide_extensions", False)),
            show_menu_bar=bool(raw_prefs.get("show_menu_bar", False)),
            show_status_bar=bool(raw_prefs.get("show_status_bar", False)),
            show_nav_pane=bool(raw_prefs.get("show_nav_pane", True)),
            show_details_pane=bool(raw_prefs.get("show_details_pane", True)),
            show_preview_pane=bool(raw_prefs.get("show_preview_pane", False)),
            single_click_open=bool(raw_prefs.get("single_click_open", False)),
            show_file_icon_on_thumb=bool(raw_prefs.get("show_file_icon_on_thumb", True)),
            open_in_new_window=bool(raw_prefs.get("open_in_new_window", False)),
            search_filenames_only=bool(raw_prefs.get("search_filenames_only", True)),
            search_include_subfolders=bool(raw_prefs.get("search_include_subfolders", True)),
            search_partial_matches=bool(raw_prefs.get("search_partial_matches", True)),
            search_use_natural_language=bool(raw_prefs.get("search_use_natural_language", False)),
            search_include_system_dirs=bool(raw_prefs.get("search_include_system_dirs", False)),
            search_include_compressed=bool(raw_prefs.get("search_include_compressed", False)),
        )

        def _persist_prefs(updated: dict[str, Any]) -> None:
            try:
                prefs_path.parent.mkdir(parents=True, exist_ok=True)
                tmp = prefs_path.with_suffix(".json.tmp")
                tmp.write_text(json.dumps(updated, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
                os.replace(str(tmp), str(prefs_path))
            except Exception:
                pass

        def _on_apply(new_state: Any) -> None:
            merged = dict(raw_prefs)
            for key in (
                "show_hidden",
                "hide_extensions",
                "show_menu_bar",
                "show_status_bar",
                "show_nav_pane",
                "show_details_pane",
                "show_preview_pane",
                "single_click_open",
                "show_file_icon_on_thumb",
                "open_in_new_window",
                "search_filenames_only",
                "search_include_subfolders",
                "search_partial_matches",
                "search_use_natural_language",
                "search_include_system_dirs",
                "search_include_compressed",
            ):
                merged[key] = bool(getattr(new_state, key, merged.get(key, False)))
            raw_prefs.clear()
            raw_prefs.update(merged)
            _persist_prefs(merged)

        def _on_reset_folders() -> None:
            raw_prefs["folder_type_views"] = {}
            _persist_prefs(raw_prefs)

        explorer_i18n = i18n_mod.I18n(self.gsettings)
        dlg = fopt_mod.Aero7FolderOptionsDialog(
            self,
            state,
            explorer_i18n,
            _on_apply,
            on_reset_folders=_on_reset_folders,
        )
        self._folder_options_dlg = dlg
        dlg.connect("destroy", lambda *_a: setattr(self, "_folder_options_dlg", None))
        dlg.present()
        return dlg

    def open_font_viewer_window(
        self,
        font_path: str | Path | None = None,
        font_family: str | None = None,
        on_installed: Callable[[], None] | None = None,
    ) -> Aero7FontViewerWindow:
        return open_font_viewer_window(
            self,
            font_path=font_path,
            font_family=font_family,
            on_installed=on_installed,
        )

    def navigate_up(self) -> None:
        """Navigate one level up in the Control Panel breadcrumb hierarchy (`Alt+Up`)."""
        if self.search_query:
            self._go_home_clear(self.view_mode)
            return
        if self.current_page in ("desktop_background", "window_color", "personalization_sound"):
            self.navigate("personalization", record_history=True)
            return
        if self.current_page == "change_picture":
            self.navigate(self._change_picture_return_page or "users", record_history=True)
            return
        if self.current_page != "home":
            self.navigate("home", record_history=True)

    def _is_text_input_focused(self) -> bool:
        focus = self.get_focus()
        if focus is None:
            return False
        text_types = (Gtk.Editable, Gtk.Entry, Gtk.Text, Gtk.TextView, Gtk.SpinButton)
        if isinstance(focus, text_types):
            return True
        parent = focus.get_parent() if hasattr(focus, "get_parent") else None
        return isinstance(parent, text_types)

    def _rebuild_region_page(self) -> None:
        rebuild_region_page(self)

    def _ensure_clock_timer(self, active: bool) -> None:
        ensure_clock_timer(self, active)

    def _rebuild_users_page(self) -> None:
        rebuild_users_page(self, collect_user_info)

    # ------------------------------------------------------------------
    # Live GSettings Sync & Keyboard Shortcuts (Managed via Aero7AppWindow)
    # ------------------------------------------------------------------

    def _connect_gsettings_signals(self) -> None:
        if self.gsettings is None:
            return
        if _schema_has_key(self.gsettings, "theme-language"):
            self.connect_gsettings_signal("changed::theme-language", self._on_theme_language_changed)
        if _schema_has_key(self.gsettings, "plugin-language"):
            self.connect_gsettings_signal("changed::plugin-language", self._on_plugin_language_changed)
        for key in (
            "glass-tint-color",
            "blur-radius",
            "glass-opacity",
            "window-blur-radius",
            "window-glass-opacity",
            "streak-intensity",
            "enable-glass-transparency",
            "enable-aero-peek",
            "enable-flip3d",
            "enable-hot-track-glow",
            "enable-window-glass",
        ):
            if _schema_has_key(self.gsettings, key):
                self.connect_gsettings_signal(f"changed::{key}", self._on_personalization_gsettings_changed)

    def _on_theme_language_changed(self, *_args: Any) -> None:
        if self._destroyed or self._lang_rebuild_pending:
            return
        self._lang_rebuild_pending = True
        GLib.idle_add(self._apply_theme_language_change)

    def _apply_theme_language_change(self) -> bool:
        self._lang_rebuild_pending = False
        if self._destroyed:
            return False
        self.i18n.refresh()
        prev_sync = self._syncing
        self._syncing = True
        try:
            self._close_popover()
            self._update_nav_buttons()
            self._rebuild_breadcrumbs()
            self._update_search_chrome()

            # Mark non-current pages unbuilt so they re-instantiate lazily in the new language
            cur = self.current_page
            for pid in list(self._built_pages):
                if pid != cur and pid in self._page_containers:
                    clear_box(self._page_containers[pid])
                    self._built_pages.discard(pid)

            if cur == "home":
                self._render_home_content()
            elif cur == "system":
                self._rebuild_system_page()
            elif cur == "personalization":
                self._rebuild_personalization_page()
            elif cur == "programs":
                self._rebuild_programs_page()
            elif cur == "network":
                self._rebuild_network_page()
            elif cur == "power":
                self._rebuild_power_page()
            elif cur == "region":
                self._rebuild_region_page()
            elif cur == "users":
                self._rebuild_users_page()
            elif cur == "sound":
                rebuild_sound_page(self)
            elif cur == "personalization_sound":
                vis = self._rebuild_personalization_sound_page()
                self.page_stack.set_visible_child_name(vis)
            elif cur == "desktop_background":
                rebuild_desktop_background_page(self)
            elif cur == "window_color":
                rebuild_window_color_page(self)
            elif cur == "change_picture":
                rebuild_change_picture_page(self, collect_user_info)
            elif cur == "display":
                rebuild_display_page(self)
            elif cur == "mouse":
                rebuild_mouse_page(self)
            elif cur == "default_programs":
                rebuild_default_programs_page(self)
            elif cur == "fonts":
                rebuild_fonts_page(self)
            self._built_pages.add(cur)

            title = self._page_title(cur)
            if cur != "home":
                self.set_title(f"{title} - {self.i18n.t('app.title')}")
            else:
                self.set_title(title)
        finally:
            self._syncing = prev_sync
        return False

    def _on_plugin_language_changed(self, *_args: Any) -> None:
        if self._destroyed:
            return
        dd = self._reg_widgets.get("plugin-language")
        if dd is None or self.gsettings is None:
            return
        prev_sync = self._syncing
        self._syncing = True
        try:
            val = self.gsettings.get_string("plugin-language") or "auto"
            idx = LANG_CODES.index(val) if val in LANG_CODES else 0
            dd.set_selected(idx)
        except Exception:
            pass
        finally:
            self._syncing = prev_sync

    def _on_personalization_gsettings_changed(self, *_args: Any) -> None:
        if self._destroyed:
            return
        if not self._syncing:
            self._sync_personalization_from_gsettings()

    def _install_shortcuts(self) -> None:
        key_ctrl = Gtk.EventControllerKey()
        key_ctrl.connect("key-pressed", self._on_key_pressed)
        self.add_controller(key_ctrl)

    def _on_key_pressed(
        self,
        _ctrl: Gtk.EventControllerKey,
        keyval: int,
        _keycode: int,
        state: Gdk.ModifierType,
    ) -> bool:
        ctrl = bool(state & Gdk.ModifierType.CONTROL_MASK)
        alt = bool(state & Gdk.ModifierType.ALT_MASK)

        if alt and keyval == Gdk.KEY_Left:
            self.go_back()
            return True
        if alt and keyval == Gdk.KEY_Right:
            self.go_forward()
            return True
        if alt and keyval == Gdk.KEY_Up:
            self.navigate_up()
            return True
        if alt and keyval == Gdk.KEY_Home:
            self._go_home_clear("category")
            return True
        if (alt and not ctrl and keyval in (Gdk.KEY_d, Gdk.KEY_D)) or (
            ctrl and not alt and keyval in (Gdk.KEY_l, Gdk.KEY_L)
        ):
            self._enter_address_edit_mode()
            return True
        if keyval == Gdk.KEY_BackSpace and not ctrl and not alt and not self._is_text_input_focused():
            self.go_back()
            return True
        if keyval == Gdk.KEY_F1 and not ctrl and not alt:
            self._show_page_help(self.current_page)
            return True
        if keyval == Gdk.KEY_F5:
            self.refresh_current_page()
            return True
        if ctrl and keyval in (Gdk.KEY_f, Gdk.KEY_F, Gdk.KEY_e, Gdk.KEY_E):
            self.search_entry.grab_focus()
            return True
        if keyval == Gdk.KEY_Escape and self.addr_stack.get_visible_child_name() == "entry":
            self._exit_address_edit_mode()
            return True
        if keyval == Gdk.KEY_Escape and self.search_entry.get_text():
            self.search_entry.set_text("")
            return True
        return False

    def _cleanup_window_resources(self) -> None:
        self._destroyed = True
        self._ensure_clock_timer(False)
        cleanup_hardware_timers(self)
        cleanup_personalize_timers(self)
        if self._notice_timer_id:
            try:
                GLib.source_remove(self._notice_timer_id)
            except Exception:
                pass
            self._notice_timer_id = 0
        self.disconnect_gsettings_signals()
        if self._region_props_dlg is not None:
            try:
                self._region_props_dlg.close()
            except Exception:
                pass
            self._region_props_dlg = None
        if self._taskbar_props_dlg is not None:
            try:
                self._taskbar_props_dlg.close()
            except Exception:
                pass
            self._taskbar_props_dlg = None
        if self._timedate_props_dlg is not None:
            try:
                self._timedate_props_dlg.close()
            except Exception:
                pass
            self._timedate_props_dlg = None
        if self._keyboard_props_dlg is not None:
            try:
                self._keyboard_props_dlg.close()
            except Exception:
                pass
            self._keyboard_props_dlg = None
        if self._sysdm_props_dlg is not None:
            try:
                self._sysdm_props_dlg.close()
            except Exception:
                pass
            self._sysdm_props_dlg = None
        if self._devmgmt_dlg is not None:
            try:
                self._devmgmt_dlg.close()
            except Exception:
                pass
            self._devmgmt_dlg = None
        if self._diskmgmt_dlg is not None:
            try:
                self._diskmgmt_dlg.close()
            except Exception:
                pass
            self._diskmgmt_dlg = None
        if self._folder_options_dlg is not None:
            try:
                self._folder_options_dlg.close()
            except Exception:
                pass
            self._folder_options_dlg = None
        for fv in list(self._font_viewer_wins):
            try:
                fv.close()
            except Exception:
                pass
        self._font_viewer_wins.clear()
        self._close_popover()

    def _on_close_request(self, _win: Gtk.Window) -> bool:
        self._cleanup_window_resources()
        return False

    def _on_destroy_cleanup(self, *_args: Any) -> None:
        self._cleanup_window_resources()


def resolve_cli_dialog_target(raw_dialog: str | None) -> tuple[str, str] | None:
    """Resolve Control Panel `--dialog=<name>` CLI tokens into canonical `(kind, arg)` pairs."""
    if not raw_dialog:
        return None
    low = raw_dialog.strip().lower()
    if low in ("region", "intl", "intl.cpl"):
        return ("region", "0")
    if low in ("timedate", "timedate.cpl", "datetime", "date-time", "date_time", "clock"):
        return ("timedate", "0")
    if low in ("keyboard", "keyboard.cpl", "kb"):
        return ("keyboard", "0")
    if low in ("fontview", "fontview.exe", "font-viewer", "font_viewer"):
        return ("fontview", "")
    if low in ("sound", "mmsys", "mmsys.cpl"):
        return ("sound", "playback")
    if low in ("sounds", "sound_schemes"):
        return ("sound", "sounds")
    if low in ("mouse", "main", "main.cpl"):
        return ("mouse", "pointers")
    if low in ("deskicons", "desktop_icons", "desk.cpl"):
        return ("deskicons", "")
    if low in ("taskbar", "taskbar-props", "taskbar_props", "taskbar-properties", "taskbar_properties"):
        return ("taskbar", "0")
    if low in ("sysdm", "sysdm.cpl", "system_properties", "system-properties"):
        return ("sysdm", "0")
    if low in ("folder_options", "folder-options", "folderoptions"):
        return ("folder_options", "")
    if low in ("devmgmt", "devmgmt.msc", "device_manager", "device-manager"):
        return ("devmgmt", "")
    if low in ("diskmgmt", "diskmgmt.msc", "disk_management", "disk-management"):
        return ("diskmgmt", "")
    if low in ("firewall", "firewall.cpl", "wf.msc", "windows_firewall", "windows-firewall"):
        return ("firewall", "page")
    if low in ("firewall-apps", "firewall_apps"):
        return ("firewall", "apps")
    if low in ("firewall-toggle", "firewall_toggle"):
        return ("firewall", "toggle")
    return None


# ---------------------------------------------------------------------------
# Gtk.Application Entrypoint
# ---------------------------------------------------------------------------

class Aero7ControlPanelApp(Gtk.Application):
    def __init__(self) -> None:
        super().__init__(
            application_id=APP_ID,
            flags=Gio.ApplicationFlags.HANDLES_COMMAND_LINE,
        )

    def _find_main_window(self) -> Aero7ControlPanelWindow | None:
        for w in self.get_windows():
            if isinstance(w, Aero7ControlPanelWindow):
                return w
        return None

    def do_activate(self) -> None:
        win = self._find_main_window()
        if win is None:
            win = Aero7ControlPanelWindow(self)
        win.present()

    def do_command_line(self, command_line: Gio.ApplicationCommandLine) -> int:
        argv = command_line.get_arguments()[1:]
        req_page: str | None = None
        req_view: str | None = None
        req_dialog: str | None = None
        req_font_path: str | None = None

        taskbar_aliases = ("taskbar", "taskbar-props", "taskbar_props", "taskbar-properties", "taskbar_properties")
        timedate_aliases = ("timedate", "timedate.cpl", "datetime", "date-time", "date_time", "clock")
        keyboard_aliases = ("keyboard", "keyboard.cpl", "kb")
        fontview_aliases = ("fontview", "fontview.exe", "font-viewer", "font_viewer")
        i = 0
        while i < len(argv):
            arg = argv[i].strip()
            if arg.startswith("--page="):
                raw_page = arg.split("=", 1)[1].strip().lower()
                if raw_page in taskbar_aliases:
                    req_dialog = "taskbar-props"
                elif raw_page in timedate_aliases:
                    req_dialog = "timedate"
                elif raw_page in keyboard_aliases:
                    req_dialog = "keyboard"
                else:
                    cand = resolve_page_alias(raw_page)
                    if cand is not None:
                        req_page = cand
            elif arg == "--page" and i + 1 < len(argv):
                i += 1
                raw_page = argv[i].strip().lower()
                if raw_page in taskbar_aliases:
                    req_dialog = "taskbar-props"
                elif raw_page in timedate_aliases:
                    req_dialog = "timedate"
                elif raw_page in keyboard_aliases:
                    req_dialog = "keyboard"
                else:
                    cand = resolve_page_alias(raw_page)
                    if cand is not None:
                        req_page = cand
            elif arg.startswith("--view="):
                cand_v = arg.split("=", 1)[1].strip().lower()
                if cand_v in VALID_VIEWS:
                    req_view = cand_v
            elif arg == "--view" and i + 1 < len(argv):
                i += 1
                cand_v = argv[i].strip().lower()
                if cand_v in VALID_VIEWS:
                    req_view = cand_v
            elif arg.startswith("--font="):
                req_font_path = arg.split("=", 1)[1].strip()
            elif arg == "--font" and i + 1 < len(argv):
                i += 1
                req_font_path = argv[i].strip()
            elif arg.startswith("--dialog="):
                raw_dlg = arg.split("=", 1)[1].strip()
                if raw_dlg.lower().startswith("fontview:"):
                    req_dialog = "fontview"
                    req_font_path = raw_dlg.split(":", 1)[1].strip() or req_font_path
                else:
                    req_dialog = raw_dlg.lower()
            elif arg == "--dialog" and i + 1 < len(argv):
                i += 1
                raw_dlg = argv[i].strip()
                if raw_dlg.lower().startswith("fontview:"):
                    req_dialog = "fontview"
                    req_font_path = raw_dlg.split(":", 1)[1].strip() or req_font_path
                else:
                    req_dialog = raw_dlg.lower()
            elif not arg.startswith("-"):
                raw_arg = arg.lower()
                if raw_arg.endswith((".ttf", ".otf", ".ttc")):
                    req_font_path = arg
                    if req_dialog is None:
                        req_dialog = "fontview"
                elif req_page is None:
                    if raw_arg in taskbar_aliases:
                        req_dialog = "taskbar-props"
                    elif raw_arg in timedate_aliases:
                        req_dialog = "timedate"
                    elif raw_arg in keyboard_aliases:
                        req_dialog = "keyboard"
                    else:
                        cand = resolve_page_alias(arg)
                        if cand is not None:
                            req_page = cand
            i += 1

        dialog_target = resolve_cli_dialog_target(req_dialog)
        if dialog_target is not None and dialog_target[0] == "firewall" and req_page is None:
            req_page = "firewall"

        existing = self._find_main_window()
        if isinstance(existing, Aero7ControlPanelWindow):
            target_page = req_page or existing.current_page
            existing.navigate(target_page, view_mode=req_view, record_history=True)
            existing.present()
            win = existing
        else:
            win = Aero7ControlPanelWindow(
                self,
                initial_page=req_page or "home",
                initial_view=req_view or "category",
            )
            win.present()

        if dialog_target is not None:
            dkind, darg = dialog_target
            if dkind == "region":
                GLib.idle_add(lambda w=win: (w.open_region_properties_dialog(0), False)[1])
            elif dkind == "timedate":
                GLib.idle_add(lambda w=win: (w.open_timedate_properties_dialog(0), False)[1])
            elif dkind == "keyboard":
                GLib.idle_add(lambda w=win: (w.open_keyboard_properties_dialog(0), False)[1])
            elif dkind == "fontview":
                GLib.idle_add(
                    lambda w=win, fp=req_font_path: (w.open_font_viewer_window(font_path=fp), False)[1]
                )
            elif dkind == "sound":
                GLib.idle_add(
                    lambda w=win, tab=darg: (
                        w._open_sound_dialog_or_page(initial_tab=tab, fallback_page="sound"),
                        False,
                    )[1]
                )
            elif dkind == "mouse":
                GLib.idle_add(
                    lambda w=win: (open_mouse_properties_dialog(w, initial_tab="pointers"), False)[1]
                )
            elif dkind == "deskicons":
                GLib.idle_add(lambda w=win: (open_desktop_icons_dialog(w), False)[1])
            elif dkind == "taskbar":
                GLib.idle_add(lambda w=win: (w.open_taskbar_properties_dialog(0), False)[1])
            elif dkind == "sysdm":
                GLib.idle_add(lambda w=win: (w.open_system_properties_dialog(0), False)[1])
            elif dkind == "folder_options":
                GLib.idle_add(lambda w=win: (w.open_folder_options_dialog(), False)[1])
            elif dkind == "devmgmt":
                GLib.idle_add(lambda w=win: (w.open_device_manager_dialog(), False)[1])
            elif dkind == "diskmgmt":
                GLib.idle_add(lambda w=win: (w.open_disk_management_dialog(), False)[1])
            elif dkind == "firewall":
                if darg == "apps":
                    GLib.idle_add(
                        lambda w=win: (
                            open_firewall_apps_dialog(w, on_changed=lambda: rebuild_firewall_page(w)),
                            False,
                        )[1]
                    )
                elif darg == "toggle":
                    GLib.idle_add(
                        lambda w=win: (
                            open_firewall_toggle_dialog(w, on_changed=lambda: rebuild_firewall_page(w)),
                            False,
                        )[1]
                    )
        return 0


def main() -> int:
    app = Aero7ControlPanelApp()
    return app.run(sys.argv)


if __name__ == "__main__":
    raise SystemExit(main())
