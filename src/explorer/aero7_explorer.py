#!/usr/bin/env python3
"""
Aero7 Explorer - 1:1 Native GTK4 Windows 7 Ultimate File Explorer for AlmaLinux 10

Architecture:
  - Native GTK 4.16 + PyGObject + Gio (zero third-party pip dependencies)
  - Inherits shared Aero7AppWindow (custom extended-header titlebar + opaque client)
    with canonical priority-812 explorer.css and priority-815 live dynamic glass sync
  - Authentic Win7 regions: Fused Aqua Back/Forward Orbs + History Chevron,
    Crystal Breadcrumb Address Bar + Side-by-Side Instant Search Box,
    Ice-Blue Gloss Dynamic Command Bar + Vertical View-Mode Slider,
    Collapsible Color-Icon Tree Navigation Pane, Multi-View File Canvas with
    Cairo Rubber-Band Marquee Selection + Drag-and-Drop + Computer Drive Capacity Bars,
    Toggleable 16KB-Capped Live Preview Pane, and Ice-Blue Gloss Bottom Details Pane.
  - Modularized across explorer_menus.py, explorer_preview.py, and explorer_views.py.
"""

from __future__ import annotations

import importlib
import os
import sys
import threading
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from typing import Any, Callable

import gi

gi.require_version("Gtk", "4.0")
gi.require_version("Gdk", "4.0")
gi.require_version("Gio", "2.0")
gi.require_version("GdkPixbuf", "2.0")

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

import archive_helper as arch  # noqa: E402
import fs_backend as fs  # noqa: E402
from folder_options_dialog import (  # noqa: E402
    Aero7FolderOptionsDialog,
    FolderOptionsState,
    default_folder_options,
)
from i18n import I18n, load_aero7_gsettings  # noqa: E402
from progress_dialog import (  # noqa: E402
    Aero7ProgressDialog,
    OperationResult,
    copy_move_worker,
    delete_worker,
)
from properties_dialog import Aero7PropertiesDialog  # noqa: E402
from thumbnailer import AsyncThumbnailer  # noqa: E402

from aero7_nav_bar import Win7NavBar  # noqa: E402
from aero7_window import (  # noqa: E402
    Aero7AppWindow,
    Win32MenuPopover,
    ensure_aero7_css,
    load_app_css,
    make_color_icon as _shared_make_color_icon,
    show_aero7_confirm_dialog,
    show_aero7_info_dialog,
    show_aero7_prompt_dialog,
)

# Load sibling Explorer submodules dynamically via importlib (keeps local path
# resolution uniform across src/, dist/, user, and system RPM layouts).
_menus = importlib.import_module("explorer_menus")
_preview = importlib.import_module("explorer_preview")
_views = importlib.import_module("explorer_views")


APP_ID = "org.aero7.Explorer"
VIEW_MODES = [
    ("extra_large", 256, "view.extra_large"),
    ("large", 96, "view.large"),
    ("medium", 48, "view.medium"),
    ("small", 16, "view.small"),
    ("list", 16, "view.list"),
    ("details", 16, "view.details"),
    ("tiles", 48, "view.tiles"),
    ("content", 32, "view.content"),
]

VIEW_MODE_ICONS: dict[str, str] = {
    "extra_large": "aero7-view-extra-large",
    "large": "aero7-view-large",
    "medium": "aero7-view-medium",
    "small": "aero7-view-small",
    "list": "aero7-view-small",
    "details": "aero7-view-details",
    "tiles": "aero7-view-tiles",
    "content": "aero7-view-tiles",
}

# Shared in-app Cut/Copy clipboard state
_CLIPBOARD_URIS: list[str] = []
_CLIPBOARD_IS_CUT: bool = False


def make_color_icon(
    icon_name: str,
    pixel_size: int,
    css_class: str = "aero7-file-icon",
    fallback: str | None = None,
) -> Gtk.Image:
    return _shared_make_color_icon(icon_name, pixel_size, css_class=css_class, fallback=fallback)


class Aero7ExplorerWindow(Aero7AppWindow):
    VIEW_MODES = VIEW_MODES
    VIEW_MODE_ICONS = VIEW_MODE_ICONS

    def __init__(
        self,
        app: Gtk.Application,
        initial_uri: str | None = None,
        initial_view: str = "large",
        show_preview: bool = False,
        open_in_new_window: bool = False,
    ) -> None:
        super().__init__(
            app,
            title="Explorer",
            icon_name="system-file-manager",
            width=1160,
            height=740,
            extra_css=Path(__file__).resolve().parent / "explorer.css",
            custom_titlebar=True,
            custom_client=True,
            window_css_class="aero7-explorer-window",
            add_default_window_class=False,
        )
        self._destroyed: bool = False
        self.set_size_request(780, 500)

        if self.gsettings is None:
            self.gsettings = load_aero7_gsettings()
        self.i18n = I18n(self.gsettings)
        self.connect_gsettings_signal("changed::theme-language", self._on_lang_changed)

        self.xdg = fs.get_xdg_dirs()
        self.current_uri: str = initial_uri or self.xdg["home"].as_uri()
        self.history: list[str] = []
        self.history_idx: int = -1
        self.view_mode: str = initial_view if any(m[0] == initial_view for m in VIEW_MODES) else "large"
        self.sort_by: str = "name"
        self.sort_asc: bool = True
        self.group_by: str = "none"

        defaults = default_folder_options()
        self.show_hidden: bool = defaults.show_hidden
        self.hide_extensions: bool = defaults.hide_extensions
        self.show_menu_bar: bool = defaults.show_menu_bar
        self._menu_bar_temp_visible: bool = False
        self._alt_only_pressed: bool = False
        self.show_status_bar: bool = defaults.show_status_bar
        self.show_nav_pane: bool = defaults.show_nav_pane
        self.show_preview_pane: bool = show_preview
        self.show_details_pane: bool = defaults.show_details_pane
        self.single_click_open: bool = defaults.single_click_open
        self.show_file_icon_on_thumb: bool = defaults.show_file_icon_on_thumb
        self.open_in_new_window: bool = bool(open_in_new_window)
        self.search_query: str = ""

        self.entries: list[fs.FileEntry] = []
        self.filtered_entries: list[fs.FileEntry] = []
        self.selected_entries: list[fs.FileEntry] = []
        self.selected_drive: fs.DriveEntry | None = None
        self._entry_by_widget: dict[Gtk.Widget, fs.FileEntry] = {}
        self._widget_by_uri: dict[str, Gtk.Widget] = {}
        self._active_flow: Gtk.FlowBox | None = None
        self._active_listbox: Gtk.ListBox | None = None
        self._active_group_flows: list[Gtk.FlowBox] = []
        self._active_group_lists: list[Gtk.ListBox] = []
        self._drive_cards: list[tuple[fs.DriveEntry, Gtk.Widget]] = []
        self._file_monitor: Gio.FileMonitor | None = None
        self._reload_timer_id: int = 0
        self._search_debounce_id: int = 0
        self._details_count_seq: int = 0
        self._preview_count_seq: int = 0
        self._dir_count_executor = ThreadPoolExecutor(
            max_workers=1,
            thread_name_prefix="aero7-exp-count",
        )
        self._active_op_dialogs: list[Aero7ProgressDialog] = []
        self.thumbnailer = AsyncThumbnailer()
        self._grid_thumb_gen: int = 0
        self._details_height: int = 66
        self._details_drag_start_h: int = 66
        self.visible_cols: list[str] = ["name", "mtime", "type", "size"]
        self.col_widths: dict[str, int] = {
            "name": 210,
            "mtime": 128,
            "type": 118,
            "size": 80,
            "perms": 78,
        }
        self._computer_summary: dict[str, str] = fs.get_computer_summary()

        # Tree & content group expanded state
        self.group_expanded = {
            "favorites": True,
            "libraries": True,
            "computer": True,
        }
        self._computer_group_expanded = {
            "hard": True,
            "removable": True,
        }
        self._group_collapsed: set[str] = set()

        # Rubber-band marquee drag state
        self._drag_active: bool = False
        self._drag_start: tuple[float, float] = (0.0, 0.0)
        self._drag_cur: tuple[float, float] = (0.0, 0.0)

        self.connect("close-request", self._on_window_close)
        self.connect("destroy", self._on_window_destroy)
        self.connect("notify::is-active", self._on_window_active_changed)
        self._build_ui()
        self._install_shortcuts()
        self.navigate(self.current_uri, record_history=True)

    def _on_window_active_changed(self, *_args: Any) -> None:
        if hasattr(self, "nav_bar") and hasattr(self.nav_bar, "set_backdrop"):
            try:
                self.nav_bar.set_backdrop(not self.is_active())
            except Exception:
                pass

    def _cleanup_resources(self) -> None:
        self._destroyed = True
        for attr in ("_reload_timer_id", "_search_debounce_id"):
            sid = getattr(self, attr, 0)
            if sid:
                try:
                    GLib.source_remove(sid)
                except Exception:
                    pass
                setattr(self, attr, 0)
        if self._file_monitor is not None:
            try:
                self._file_monitor.cancel()
            except Exception:
                pass
            self._file_monitor = None
        self.disconnect_gsettings_signals()
        try:
            self._dir_count_executor.shutdown(wait=False, cancel_futures=True)
        except Exception:
            pass
        try:
            self.thumbnailer.shutdown()
        except Exception:
            pass

    def _on_window_close(self, *_args: Any) -> bool:
        self._cleanup_resources()
        return False

    def _on_window_destroy(self, *_args: Any) -> None:
        self._cleanup_resources()

    # ------------------------------------------------------------------
    # UI CONSTRUCTION
    # ------------------------------------------------------------------

    def _build_ui(self) -> None:
        # 1. Top 75px/80px Extended Translucent Aero Glass Titlebar (ADR-0003 Win7 125%)
        # Keep caption_wrap OUTSIDE Gtk.WindowHandle so WindowHandle's 8px drag
        # gesture never hijacks Min/Max/Close clicks on slight pointer drift.
        self.titlebar_overlay = Gtk.Overlay()
        self.titlebar_overlay.add_css_class("aero7-titlebar")

        self.titlebar_handle = Gtk.WindowHandle()
        self.titlebar_handle.set_hexpand(True)
        self.titlebar_handle.set_vexpand(True)
        self.titlebar_overlay.set_child(self.titlebar_handle)

        # Navigation Row: [←][→][▾]  [Crystal Address Bar]  [Crystal Search Box]
        nav_row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=0)
        nav_row.add_css_class("aero7-nav-row")
        nav_row.set_hexpand(True)
        nav_row.set_valign(Gtk.Align.END)
        self.titlebar_handle.set_child(nav_row)

        # Fused Windows 7 ExplorerFrame Back / Forward Orbs + Integrated History Dropdown
        self.nav_bar = Win7NavBar(
            on_back=self.go_back,
            on_forward=self.go_forward,
            on_history=self._show_history_popover,
            show_history=True,
            large=True,
        )
        self.btn_back = self.nav_bar.btn_back
        self.btn_forward = self.nav_bar.btn_forward
        self.btn_history = self.nav_bar.btn_history
        nav_row.append(self.nav_bar)

        # Recessed Translucent Crystal-White Breadcrumb Address Bar (25px @ Win7 125%)
        self.addr_box = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=0)
        self.addr_box.add_css_class("aero7-address-box")
        self.addr_box.set_hexpand(True)
        self.addr_box.set_valign(Gtk.Align.CENTER)

        self.addr_icon = make_color_icon("folder", 16, "aero7-address-icon")
        self.addr_icon.set_valign(Gtk.Align.CENTER)
        self.addr_box.append(self.addr_icon)

        self.addr_stack = Gtk.Stack()
        self.addr_stack.set_hexpand(True)
        self.addr_stack.set_transition_type(Gtk.StackTransitionType.NONE)

        self.crumb_box = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=0)
        self.crumb_box.set_hexpand(True)
        crumb_click = Gtk.GestureClick()
        crumb_click.connect("released", self._on_addr_blank_click)
        self.crumb_box.add_controller(crumb_click)
        self.addr_stack.add_named(self.crumb_box, "crumbs")

        self.path_entry = Gtk.Entry()
        self.path_entry.add_css_class("aero7-path-entry")
        self.path_entry.set_hexpand(True)
        self.path_entry.connect("activate", self._on_path_entry_activate)
        path_key = Gtk.EventControllerKey()
        path_key.connect("key-pressed", self._on_path_entry_key)
        self.path_entry.add_controller(path_key)
        path_focus = Gtk.EventControllerFocus()
        path_focus.connect("leave", lambda _c: self.addr_stack.set_visible_child_name("crumbs"))
        self.path_entry.add_controller(path_focus)
        self.addr_stack.add_named(self.path_entry, "entry")
        self.addr_stack.set_visible_child_name("crumbs")
        self.addr_box.append(self.addr_stack)

        # Authentic Windows 7 Address Bar right-side Previous Locations dropdown & Refresh icons
        self.btn_addr_drop = Gtk.Button()
        self.btn_addr_drop.add_css_class("aero7-addr-action")
        self.btn_addr_drop.add_css_class("aero7-addr-drop")
        self.btn_addr_drop.set_child(make_color_icon("aero7-addr-dropdown", 12, "aero7-bar-icon"))
        self.btn_addr_drop.connect("clicked", self._show_address_dropdown)
        self.addr_box.append(self.btn_addr_drop)

        self.btn_refresh = Gtk.Button()
        self.btn_refresh.add_css_class("aero7-addr-action")
        self.btn_refresh.set_child(make_color_icon("aero7-addr-refresh", 16, "aero7-bar-icon"))
        self.btn_refresh.connect("clicked", lambda _b: self.reload())
        self.addr_box.append(self.btn_refresh)
        nav_row.append(self.addr_box)

        # Recessed Translucent Crystal-White Instant Search Box (side-by-side, 240px default width)
        search_box = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=0)
        search_box.add_css_class("aero7-search-box")
        search_box.set_size_request(240, -1)
        search_box.set_valign(Gtk.Align.CENTER)

        self.search_entry = Gtk.Entry()
        self.search_entry.add_css_class("aero7-search-entry")
        self.search_entry.set_hexpand(True)
        self.search_entry.set_width_chars(18)
        self.search_entry.connect("changed", self._on_search_changed)
        search_key = Gtk.EventControllerKey()
        search_key.connect("key-pressed", self._on_search_entry_key)
        self.search_entry.add_controller(search_key)
        search_box.append(self.search_entry)

        self.btn_search_icon = Gtk.Button()
        self.btn_search_icon.add_css_class("aero7-search-icon-btn")
        self.btn_search_icon.set_child(make_color_icon("aero7-search-lens", 16, "aero7-bar-icon"))
        self.btn_search_icon.connect("clicked", self._on_search_icon_clicked)
        search_box.append(self.btn_search_icon)
        nav_row.append(search_box)

        # Flush-top Zero-Gap Win7 Crystal Caption Capsule (— □ ×) at y=0 top-right
        caption_wrap = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL)
        caption_wrap.add_css_class("aero7-caption-wrap")
        caption_wrap.set_halign(Gtk.Align.END)
        caption_wrap.set_valign(Gtk.Align.START)
        self.win_controls = Gtk.WindowControls(side=Gtk.PackType.END)
        caption_wrap.append(self.win_controls)
        self.titlebar_overlay.add_overlay(caption_wrap)

        self.set_titlebar(self.titlebar_overlay)

        # 2. Etched Double-Bevel Solid Opaque Client Frame
        self.client_frame = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=0)
        self.client_frame.add_css_class("aero7-client-frame")
        self.client_frame.set_vexpand(True)
        self.client_frame.set_hexpand(True)
        self.set_child(self.client_frame)

        # 2a-0. Classic Windows 7 Menu Bar (hidden by default; Organize -> Layout -> Menu bar or Alt)
        self.menu_bar = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=0)
        self.menu_bar.add_css_class("aero7-menu-bar")
        self.menu_bar.set_visible(False)
        self.client_frame.append(self.menu_bar)
        self._rebuild_menu_bar()

        # 2a. Iconic Windows 7 Ice-Blue Gloss Command Bar
        self.command_bar = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=2)
        self.command_bar.add_css_class("aero7-command-bar")
        self.client_frame.append(self.command_bar)

        self.cmd_left_box = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=2)
        self.cmd_left_box.set_hexpand(True)
        self.command_bar.append(self.cmd_left_box)

        self.cmd_right_box = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=2)
        self.command_bar.append(self.cmd_right_box)
        self._build_command_bar_right()

        # 2b. Main Split Area: Left Nav Tree | Center File View (+ Marquee & Drop) | Right Preview Pane
        _views.build_main_paned(self)

        # 2c. Bottom Ice-Blue Gloss Details Pane & 2d. Classic Win7 Status Bar
        _preview.build_details_and_status_panes(self)

        self._apply_tooltips()
        self._rebuild_nav_tree()
        self._rebuild_command_bar_left()
        self._update_preview_pane()

    def _apply_tooltips(self) -> None:
        t = self.i18n.t
        self.btn_back.set_tooltip_text(t("tip.back"))
        self.btn_forward.set_tooltip_text(t("tip.forward"))
        self.btn_history.set_tooltip_text(t("tip.recent_pages"))
        self.btn_addr_drop.set_tooltip_text(t("tip.recent_pages"))
        self.btn_refresh.set_tooltip_text(t("tip.refresh"))
        self.btn_views.set_tooltip_text(t("tip.views"))
        self.btn_views_drop.set_tooltip_text(t("tip.views"))
        self.btn_preview.set_tooltip_text(t("tip.preview"))
        self.btn_help.set_tooltip_text(t("tip.help"))

    def _sync_view_mode_icon(self) -> None:
        icon_name = VIEW_MODE_ICONS.get(self.view_mode, "aero7-view-large")
        self.btn_views.set_child(make_color_icon(icon_name, 16, "aero7-bar-icon", fallback="aero7-view-large"))

    def _sync_preview_icon(self) -> None:
        icon_name = "aero7-preview-pane" if self.show_preview_pane else "aero7-preview-pane-off"
        self.btn_preview.set_child(make_color_icon(icon_name, 16, "aero7-bar-icon"))

    def _sync_menu_bar_visibility(self) -> None:
        self.menu_bar.set_visible(self.show_menu_bar or self._menu_bar_temp_visible)

    def _dismiss_temp_menu_bar(self) -> None:
        if self._menu_bar_temp_visible and not self.show_menu_bar:
            self._menu_bar_temp_visible = False
            self._sync_menu_bar_visibility()

    def _rebuild_menu_bar(self) -> None:
        _menus.rebuild_menu_bar(self)

    def _build_command_bar_right(self) -> None:
        _menus.build_command_bar_right(self)

    def _rebuild_command_bar_left(self) -> None:
        _menus.rebuild_command_bar_left(self)

    def _rebuild_nav_tree(self) -> None:
        _views.rebuild_nav_tree(self)

    def _toggle_nav_group(self, key: str) -> None:
        self.group_expanded[key] = not self.group_expanded.get(key, True)
        self._rebuild_nav_tree()

    # ------------------------------------------------------------------
    # NAVIGATION, BREADCRUMBS & FILE MONITOR
    # ------------------------------------------------------------------

    def _current_local_path(self) -> str | None:
        if self.current_uri.startswith("file://"):
            return Gio.File.new_for_uri(self.current_uri).get_path()
        return None

    def _display_name_for_uri(self, uri: str) -> str:
        t = self.i18n.t
        if uri == fs.COMPUTER_URI:
            return t("nav.computer")
        if uri == fs.RECENT_URI:
            return t("place.recent")
        if uri == fs.NETWORK_URI:
            return t("nav.network")
        if uri == fs.TRASH_URI:
            return t("nav.trash")
        p = Gio.File.new_for_uri(uri).get_path()
        if not p:
            return uri
        rp = Path(p)
        if rp == Path("/"):
            return t("place.root")
        try:
            resolved = rp.resolve()
            if resolved == self.xdg["home"].resolve():
                return t("place.home")
        except OSError:
            pass
        return rp.name or p

    def _icon_for_uri(self, uri: str) -> str:
        if uri == fs.COMPUTER_URI:
            return "computer"
        if uri == fs.RECENT_URI:
            return "folder-saved-search"
        if uri == fs.NETWORK_URI:
            return "network-workgroup"
        if uri == fs.TRASH_URI:
            return "user-trash-full" if fs.is_trash_full() else "user-trash"
        p = Gio.File.new_for_uri(uri).get_path()
        if p:
            if p == "/":
                return "drive-harddisk-system"
            return fs.special_folder_icon(Path(p), self.xdg)
        return "folder"

    def navigate(self, uri: str, record_history: bool = True) -> None:
        if uri.startswith("/"):
            uri = Path(uri).as_uri()
        elif uri.startswith("~"):
            uri = Path(uri).expanduser().as_uri()

        if record_history:
            if self.history_idx < len(self.history) - 1:
                self.history = self.history[: self.history_idx + 1]
            if not self.history or self.history[-1] != uri:
                self.history.append(uri)
                self.history_idx = len(self.history) - 1

        self.current_uri = uri
        self.selected_entries = []
        self.selected_drive = None

        if self.search_entry.get_text():
            self.search_entry.set_text("")
        self.search_query = ""

        self._setup_file_monitor()
        self.reload()

    def go_back(self) -> None:
        if self.history_idx > 0:
            self.history_idx -= 1
            self.navigate(self.history[self.history_idx], record_history=False)

    def go_forward(self) -> None:
        if self.history_idx < len(self.history) - 1:
            self.history_idx += 1
            self.navigate(self.history[self.history_idx], record_history=False)

    def go_up(self) -> None:
        if self.current_uri in (fs.COMPUTER_URI, fs.RECENT_URI, fs.NETWORK_URI, fs.TRASH_URI):
            if self.current_uri != fs.COMPUTER_URI:
                self.navigate(fs.COMPUTER_URI)
            return
        p = self._current_local_path()
        if not p:
            return
        rp = Path(p)
        if rp == Path("/"):
            self.navigate(fs.COMPUTER_URI)
        else:
            self.navigate(rp.parent.as_uri())

    def _jump_history(self, idx: int) -> None:
        if 0 <= idx < len(self.history):
            self.history_idx = idx
            self.navigate(self.history[idx], record_history=False)

    def _setup_file_monitor(self) -> None:
        if self._file_monitor is not None:
            try:
                self._file_monitor.cancel()
            except Exception:
                pass
            self._file_monitor = None
        if self.current_uri.startswith(("file://", "trash:")):
            try:
                gfile = Gio.File.new_for_uri(self.current_uri)
                mon = gfile.monitor_directory(Gio.FileMonitorFlags.NONE, None)
                mon.connect("changed", self._on_fs_changed)
                self._file_monitor = mon
            except Exception:
                pass

    def _on_fs_changed(self, *_args: Any) -> None:
        if self._reload_timer_id:
            return
        self._reload_timer_id = GLib.timeout_add(240, self._deferred_reload)

    def _deferred_reload(self) -> bool:
        self._reload_timer_id = 0
        if self._destroyed:
            return GLib.SOURCE_REMOVE
        self.reload(preserve_selection=True)
        return GLib.SOURCE_REMOVE

    def reload(self, *, select_uri: str | None = None, preserve_selection: bool = False) -> None:
        if self._destroyed:
            return
        prev_selected_uris = [e.uri for e in self.selected_entries] if (preserve_selection and not select_uri) else []

        self.btn_back.set_sensitive(self.history_idx > 0)
        self.btn_forward.set_sensitive(self.history_idx < len(self.history) - 1)
        self.btn_history.set_sensitive(len(self.history) >= 1)

        title = self._display_name_for_uri(self.current_uri)
        self.set_title(title)
        self.search_entry.set_placeholder_text(self.i18n.t("search.placeholder", folder=title))
        self.addr_icon.set_from_icon_name(self._icon_for_uri(self.current_uri))

        self._rebuild_breadcrumbs()
        self._rebuild_nav_tree()

        if self.current_uri == fs.COMPUTER_URI:
            self.entries = []
            self.filtered_entries = []
            self._render_computer_view()
        else:
            self.entries = fs.list_directory(self.current_uri, show_hidden=self.show_hidden)
            self._apply_filter_and_sort()
            self._render_file_view()
            if select_uri:
                self._select_and_scroll_to_uri(select_uri)
            elif prev_selected_uris:
                self._restore_selection_uris(prev_selected_uris)

        self._rebuild_command_bar_left()
        self._update_details_pane()
        self._update_preview_pane()

    def _rebuild_breadcrumbs(self) -> None:
        _views.rebuild_breadcrumbs(self)

    def _on_addr_blank_click(self, _gesture: Any, _n_press: int, _x: float, _y: float) -> None:
        p = self._current_local_path() or self.current_uri
        self.path_entry.set_text(p)
        self.addr_stack.set_visible_child_name("entry")
        self.path_entry.grab_focus()
        self.path_entry.select_region(0, -1)

    def _on_path_entry_activate(self, entry: Gtk.Entry) -> None:
        raw = entry.get_text().strip()
        self.addr_stack.set_visible_child_name("crumbs")
        if not raw:
            return
        if raw.startswith(("file://", "trash://", "aero7://")):
            self.navigate(raw)
        else:
            p = Path(raw).expanduser()
            if p.is_dir():
                self.navigate(p.as_uri())

    def _on_path_entry_key(self, _ctrl: Any, keyval: int, _keycode: int, _state: Any) -> bool:
        if keyval == Gdk.KEY_Escape:
            self.addr_stack.set_visible_child_name("crumbs")
            return True
        return False

    # ------------------------------------------------------------------
    # SEARCH, FILTER & SORT
    # ------------------------------------------------------------------

    def _on_search_changed(self, entry: Gtk.Entry) -> None:
        raw = entry.get_text()
        self.search_query = raw.strip().lower()
        has_text = bool(raw)
        self.btn_search_icon.set_child(
            make_color_icon("aero7-search-clear" if has_text else "aero7-search-lens", 14, "aero7-bar-icon")
        )
        self.btn_search_icon.set_tooltip_text(self.i18n.t("tip.clear_search") if has_text else "")
        if self._search_debounce_id:
            try:
                GLib.source_remove(self._search_debounce_id)
            except Exception:
                pass
            self._search_debounce_id = 0
        if self.current_uri != fs.COMPUTER_URI and not self._destroyed:
            self._search_debounce_id = GLib.timeout_add(150, self._on_search_debounce_fire)

    def _on_search_debounce_fire(self) -> bool:
        self._search_debounce_id = 0
        if self._destroyed:
            return False
        if self.current_uri != fs.COMPUTER_URI:
            self._apply_filter_and_sort()
            self._render_file_view()
            self._update_details_pane()
        return False

    def _on_search_entry_key(self, _ctrl: Any, keyval: int, _keycode: int, _state: Gdk.ModifierType) -> bool:
        if keyval == Gdk.KEY_Escape and self.search_entry.get_text():
            self.search_entry.set_text("")
            return True
        return False

    def _on_search_icon_clicked(self, _btn: Any) -> None:
        if self.search_entry.get_text():
            self.search_entry.set_text("")
        else:
            self.search_entry.grab_focus()

    def _apply_filter_and_sort(self) -> None:
        q = self.search_query
        items = [e for e in self.entries if not q or q in e.display_name.lower()]

        def sort_val(e: fs.FileEntry) -> Any:
            if self.sort_by == "mtime":
                return e.mtime
            if self.sort_by == "size":
                return e.size
            if self.sort_by == "type":
                return self.i18n.t(e.type_key).lower()
            return e.display_name.lower()

        items.sort(key=sort_val, reverse=not self.sort_asc)
        folders = [e for e in items if e.is_dir]
        files = [e for e in items if not e.is_dir]
        self.filtered_entries = folders + files

    # ------------------------------------------------------------------
    # DELEGATES TO MODULARIZED VIEWS / PREVIEW / MENUS SUBMODULES
    # ------------------------------------------------------------------

    def _entry_label(self, entry: fs.FileEntry) -> str:
        return fs.format_display_label(entry, hide_extensions=self.hide_extensions)

    def _render_computer_view(self) -> None:
        _views.render_computer_view(self)

    def _render_file_view(self) -> None:
        _views.render_file_view(self)

    def _make_thumb_frame(self, tex: Gdk.Texture, target_px: int, **kwargs: Any) -> Gtk.Widget:
        return _views.make_thumb_frame(self, tex, target_px, **kwargs)

    def _make_entry_visual(self, entry: fs.FileEntry, icon_px: int, **kwargs: Any) -> Gtk.Widget:
        return _views.make_entry_visual(self, entry, icon_px, **kwargs)

    def _reset_column_widths(self) -> None:
        self.col_widths = {"name": 260, "mtime": 158, "type": 146, "size": 98, "perms": 96}
        if self.view_mode == "details" and self.current_uri != fs.COMPUTER_URI:
            self._render_file_view()

    def _toggle_sort(self, col_key: str) -> None:
        if self.sort_by == col_key:
            self.sort_asc = not self.sort_asc
        else:
            self.sort_by = col_key
            self.sort_asc = True
        _views.refresh_file_view_preserving_selection(self, resort=True, update_preview=True)

    def _on_flow_selection_changed(self, flow: Gtk.FlowBox) -> None:
        _views.on_flow_selection_changed(self, flow)

    def _on_flow_activated(self, _flow: Gtk.FlowBox, child: Gtk.FlowBoxChild) -> None:
        entry = self._entry_by_widget.get(child)
        if entry:
            self._activate_entry(entry)

    def _on_details_selection_changed(self, lb: Gtk.ListBox) -> None:
        _views.on_details_selection_changed(self, lb)

    def _on_details_activated(self, _lb: Gtk.ListBox, row: Gtk.ListBoxRow) -> None:
        entry = self._entry_by_widget.get(row)
        if entry:
            self._activate_entry(entry)

    def _activate_entry(self, entry: fs.FileEntry) -> None:
        if entry.is_dir and self.current_uri != fs.TRASH_URI:
            if self.open_in_new_window:
                self._open_in_new_window(entry.uri)
            else:
                self.navigate(entry.uri)
        elif self.current_uri != fs.TRASH_URI:
            fs.open_entry_default(entry.uri)

    def _open_selected(self) -> None:
        for e in self.selected_entries[:4]:
            self._activate_entry(e)

    def _select_and_scroll_to_uri(self, target_uri: str) -> fs.FileEntry | None:
        return _views.select_and_scroll_to_uri(self, target_uri)

    def _restore_selection_uris(self, uris: list[str]) -> None:
        _views.restore_selection_uris(self, uris)

    def _select_all(self) -> None:
        _views.select_all(self)

    def _invert_selection(self) -> None:
        _views.invert_selection(self)

    def _update_status_bar(self) -> None:
        _preview.update_status_bar(self)

    def _update_details_pane(self) -> None:
        _preview.update_details_pane(self)

    def _on_preview_toggled(self, btn: Gtk.ToggleButton) -> None:
        _preview.on_preview_toggled(self, btn)

    def _update_preview_pane(self) -> None:
        _preview.update_preview_pane(self)

    def _new_win32_menu(self, parent: Gtk.Widget, *, extra_class: str = "", min_width: int = 180) -> Win32MenuPopover:
        return _menus.new_win32_menu(self, parent, extra_class=extra_class, min_width=min_width)

    def _show_root_crumb_dropdown(self, anchor: Gtk.Widget) -> None:
        _menus.show_root_crumb_dropdown(self, anchor)

    def _show_crumb_dropdown(
        self,
        anchor: Gtk.Widget,
        local_path: str | None,
        uri: str,
        *,
        active_uri: str | None = None,
    ) -> None:
        _menus.show_crumb_dropdown(self, anchor, local_path, uri, active_uri=active_uri)

    def _show_columns_menu(self, anchor: Gtk.Widget, x: float, y: float) -> None:
        _menus.show_columns_menu(self, anchor, x, y)

    def _show_history_popover(self, anchor: Gtk.Widget) -> None:
        _menus.show_history_popover(self, anchor)

    def _show_address_dropdown(self, anchor: Gtk.Widget) -> None:
        _menus.show_address_dropdown(self, anchor)

    def _show_organize_popover(self, anchor: Gtk.Widget) -> None:
        _menus.show_organize_popover(self, anchor)

    def _show_view_slider_popover(self, anchor: Gtk.Widget) -> None:
        _menus.show_view_slider_popover(self, anchor)

    def _set_view_mode(self, mode: str) -> None:
        if mode == self.view_mode:
            return
        self.view_mode = mode
        self._sync_view_mode_icon()
        _views.refresh_file_view_preserving_selection(self, resort=False, update_preview=True)

    def _cycle_view_mode(self) -> None:
        order = [m[0] for m in VIEW_MODES]
        idx = (order.index(self.view_mode) + 1) % len(order) if self.view_mode in order else 0
        self._set_view_mode(order[idx])

    def _on_item_right_click(self, gesture: Any, _n: int, x: float, y: float, _entry: fs.FileEntry, flow: Gtk.FlowBox, child: Gtk.FlowBoxChild) -> None:
        gesture.set_state(Gtk.EventSequenceState.CLAIMED)
        if not child.is_selected():
            flow.unselect_all()
            flow.select_child(child)
        self._show_context_menu(child, x, y, on_item=True)

    def _on_details_right_click(self, gesture: Any, _n: int, x: float, y: float, _entry: fs.FileEntry, lb: Gtk.ListBox, row: Gtk.ListBoxRow) -> None:
        gesture.set_state(Gtk.EventSequenceState.CLAIMED)
        if not row.is_selected():
            lb.unselect_all()
            lb.select_row(row)
        self._show_context_menu(row, x, y, on_item=True)

    def _on_background_right_click(self, _gesture: Any, _n: int, x: float, y: float) -> None:
        self._show_context_menu(self.content_scroll, x, y, on_item=False)

    def _show_context_menu(self, anchor: Gtk.Widget, x: float, y: float, on_item: bool) -> None:
        _menus.show_context_menu(self, anchor, x, y, on_item=on_item)

    # ------------------------------------------------------------------
    # VIEW TOGGLES, FILE OPERATIONS, DRAG-AND-DROP & WIN7 DIALOGS
    # ------------------------------------------------------------------

    def _toggle_menu_bar(self) -> None:
        self.show_menu_bar = not self.show_menu_bar
        self._menu_bar_temp_visible = False
        self._sync_menu_bar_visibility()

    def _toggle_status_bar(self) -> None:
        self.show_status_bar = not self.show_status_bar
        self.status_bar.set_visible(self.show_status_bar)
        if self.show_status_bar:
            self._update_status_bar()

    def _toggle_nav_pane(self) -> None:
        self.show_nav_pane = not self.show_nav_pane
        self.nav_scroll.set_visible(self.show_nav_pane)

    def _toggle_details_pane(self) -> None:
        self.show_details_pane = not self.show_details_pane
        self._update_details_pane()

    def _toggle_hidden(self) -> None:
        self.show_hidden = not self.show_hidden
        self.reload()

    def _set_sort_field(self, col_key: str) -> None:
        if self.sort_by == col_key:
            return
        self.sort_by = col_key
        _views.refresh_file_view_preserving_selection(self, resort=True)

    def _set_sort_order(self, asc: bool) -> None:
        if self.sort_asc == asc:
            return
        self.sort_asc = asc
        _views.refresh_file_view_preserving_selection(self, resort=True)

    def _set_group_by(self, group_key: str) -> None:
        if self.group_by == group_key:
            return
        self.group_by = group_key
        self._group_collapsed.clear()
        _views.refresh_file_view_preserving_selection(self, resort=False)

    def _copy_text_to_clipboard(self, text: str) -> None:
        display = Gdk.Display.get_default()
        if display is not None:
            try:
                display.get_clipboard().set(text)
            except Exception:
                pass

    def _copy_selected_paths(self) -> None:
        if self.selected_entries:
            paths = [e.path or e.uri for e in self.selected_entries]
            self._copy_text_to_clipboard("\n".join(paths))
        else:
            cur_p = self._current_local_path() or self.current_uri
            self._copy_text_to_clipboard(cur_p)

    def _open_in_new_window(self, uri: str | None = None) -> None:
        target = uri or (
            self.selected_entries[0].uri
            if len(self.selected_entries) == 1 and self.selected_entries[0].is_dir
            else self.current_uri
        )
        app = self.get_application()
        if app is not None:
            win = Aero7ExplorerWindow(
                app,
                initial_uri=target,
                initial_view=self.view_mode,
                show_preview=self.show_preview_pane,
                open_in_new_window=self.open_in_new_window,
            )
            win.show_hidden = self.show_hidden
            win.hide_extensions = self.hide_extensions
            win.single_click_open = self.single_click_open
            win.show_file_icon_on_thumb = self.show_file_icon_on_thumb
            win.present()

    def _run_slideshow(self) -> None:
        cur_p = self._current_local_path() or ""
        sel_paths = [e.path for e in self.selected_entries if e.path and not e.is_dir]
        if not fs.open_slideshow_in(cur_p, sel_paths or None):
            t = self.i18n.t
            show_aero7_info_dialog(self, title=t("cmd.slideshow"), message=t("details.no_media"), icon_name="image-x-generic", ok_label=t("dlg.ok"))

    def _run_play_all(self) -> None:
        cur_p = self._current_local_path() or ""
        sel_paths = [e.path for e in self.selected_entries if e.path and not e.is_dir]
        if not fs.play_all_media_in(cur_p, sel_paths or None):
            t = self.i18n.t
            show_aero7_info_dialog(self, title=t("cmd.play_all"), message=t("details.no_media"), icon_name="audio-x-generic", ok_label=t("dlg.ok"))

    def _prompt_map_network_drive(self) -> None:
        _menus.prompt_map_network_drive(self)

    def _show_current_folder_properties(self, local_path: str) -> None:
        p = Path(local_path)
        try:
            st = p.stat()
            mtime = st.st_mtime
        except OSError:
            mtime = 0.0
        entry = fs.FileEntry(
            name=p.name or local_path,
            display_name=p.name or local_path,
            uri=p.as_uri(),
            path=local_path,
            is_dir=True,
            is_hidden=p.name.startswith("."),
            size=0,
            mtime=mtime,
            content_type="inode/directory",
            icon_name=fs.special_folder_icon(p, self.xdg),
            type_key="type.folder",
        )
        self._show_properties_dialog(entry)

    def _has_pasteable_clipboard(self) -> bool:
        if _CLIPBOARD_URIS:
            return True
        try:
            display = Gdk.Display.get_default()
            if display is None:
                return False
            fmts = display.get_clipboard().get_formats()
            return bool(
                fmts.contain_mime_type("x-special/gnome-copied-files")
                or fmts.contain_mime_type("text/uri-list")
            )
        except Exception:
            return False

    def _write_system_clipboard_uris(self, uris: list[str], cut: bool) -> None:
        display = Gdk.Display.get_default()
        if display is None or not uris:
            return
        clipboard = display.get_clipboard()
        uri_bytes = ("\r\n".join(uris) + "\r\n").encode("utf-8")
        gnome_bytes = (("cut\n" if cut else "copy\n") + "\n".join(uris)).encode("utf-8")
        plain_text = "\n".join(uris)
        try:
            providers = [
                Gdk.ContentProvider.new_for_bytes("x-special/gnome-copied-files", GLib.Bytes.new(gnome_bytes)),
                Gdk.ContentProvider.new_for_bytes("text/uri-list", GLib.Bytes.new(uri_bytes)),
                Gdk.ContentProvider.new_for_value(plain_text),
            ]
            clipboard.set_content(Gdk.ContentProvider.new_union(providers))
            return
        except Exception:
            pass
        try:
            clipboard.set_content(Gdk.ContentProvider.new_for_bytes("text/uri-list", GLib.Bytes.new(uri_bytes)))
            return
        except Exception:
            pass
        try:
            clipboard.set(plain_text)
        except Exception:
            pass

    @staticmethod
    def _parse_clipboard_payload(raw_text: str, mime_type: str) -> tuple[list[str], bool]:
        lines = [ln.strip() for ln in raw_text.splitlines() if ln.strip()]
        is_cut = False
        if mime_type == "x-special/gnome-copied-files" and lines:
            head = lines[0].lower()
            if head in ("cut", "copy"):
                is_cut = head == "cut"
                lines = lines[1:]
        uris: list[str] = []
        for ln in lines:
            if ln.startswith("#"):
                continue
            if ln.startswith("file://"):
                uris.append(ln)
            elif ln.startswith("/"):
                p = Path(ln)
                if p.exists() or p.is_symlink():
                    uris.append(p.as_uri())
        return uris, is_cut

    def _copy_selected(self, cut: bool) -> None:
        global _CLIPBOARD_URIS, _CLIPBOARD_IS_CUT
        if not self.selected_entries:
            return
        _CLIPBOARD_URIS = [e.uri for e in self.selected_entries]
        _CLIPBOARD_IS_CUT = cut
        self._write_system_clipboard_uris(_CLIPBOARD_URIS, cut)

    def _launch_progress_op(
        self,
        op_kind: str,
        worker_fn: Callable[[Any], Any],
        *,
        src_label: str = "",
        dst_label: str = "",
        on_complete: Callable[[OperationResult], None] | None = None,
    ) -> Aero7ProgressDialog:
        dlg = Aero7ProgressDialog(
            self,
            op_kind=op_kind,
            i18n=self.i18n,
            worker_fn=worker_fn,
            src_label=src_label,
            dst_label=dst_label,
            on_complete=on_complete,
        )
        self._active_op_dialogs.append(dlg)

        def _cleanup(_w: Any) -> None:
            try:
                self._active_op_dialogs.remove(dlg)
            except ValueError:
                pass

        dlg.connect("destroy", _cleanup)
        dlg.start()
        return dlg

    def _execute_drop_uris(
        self,
        uris: list[str],
        dest_uri: str,
        *,
        offered_actions: Any = None,
    ) -> bool:
        return _views.execute_drop_uris(self, uris, dest_uri, offered_actions=offered_actions)

    def _execute_paste_uris(self, uris_snap: list[str], is_cut: bool, *, from_internal: bool = True) -> None:
        cur_p = self._current_local_path()
        if not cur_p or not uris_snap:
            return
        dest_dir = Path(cur_p)
        if not dest_dir.is_dir():
            return

        src_items: list[tuple[str, Path]] = []
        for uri in uris_snap:
            src_path_str = Gio.File.new_for_uri(uri).get_path()
            if src_path_str:
                src_items.append((uri, Path(src_path_str)))
        if not src_items:
            return

        src_label = src_items[0][1].parent.name or str(src_items[0][1].parent)
        dst_label = dest_dir.name or str(dest_dir)

        def _on_done(result: OperationResult) -> None:
            global _CLIPBOARD_URIS, _CLIPBOARD_IS_CUT
            if from_internal and is_cut and result.moved_uris:
                moved_set = set(result.moved_uris)
                _CLIPBOARD_URIS = [u for u in _CLIPBOARD_URIS if u not in moved_set]
                if not _CLIPBOARD_URIS:
                    _CLIPBOARD_IS_CUT = False
            if not self._destroyed:
                self.reload()

        self._launch_progress_op(
            "move" if is_cut else "copy",
            lambda ctx: copy_move_worker(src_items, dest_dir, is_cut, ctx),
            src_label=src_label,
            dst_label=dst_label,
            on_complete=_on_done,
        )

    def _paste_here(self) -> None:
        cur_p = self._current_local_path()
        if not cur_p:
            return
        if _CLIPBOARD_URIS:
            self._execute_paste_uris(list(_CLIPBOARD_URIS), _CLIPBOARD_IS_CUT, from_internal=True)
            return

        display = Gdk.Display.get_default()
        if display is None:
            return
        clipboard = display.get_clipboard()

        def _on_clip_ready(cb: Gdk.Clipboard, res: Gio.AsyncResult) -> None:
            if self._destroyed:
                return
            try:
                stream, mime = cb.read_finish(res)
                if stream is None:
                    return
                chunks: list[bytes] = []
                try:
                    while True:
                        gbytes = stream.read_bytes(65536, None)
                        data = gbytes.get_data() if gbytes is not None else b""
                        if not data:
                            break
                        chunks.append(data)
                        if sum(len(c) for c in chunks) > 1024 * 1024:
                            break
                finally:
                    try:
                        stream.close(None)
                    except Exception:
                        pass
                raw_text = b"".join(chunks).decode("utf-8", errors="replace")
                uris, is_cut = self._parse_clipboard_payload(raw_text, mime or "")
                if uris:
                    self._execute_paste_uris(uris, is_cut, from_internal=False)
            except Exception:
                pass

        try:
            clipboard.read_async(
                ["x-special/gnome-copied-files", "text/uri-list", "text/plain;charset=utf-8", "text/plain"],
                GLib.PRIORITY_DEFAULT,
                None,
                _on_clip_ready,
            )
        except Exception:
            pass

    def _delete_selected(self, permanent: bool) -> None:
        if not self.selected_entries:
            return
        targets = list(self.selected_entries)
        src_label = self._display_name_for_uri(self.current_uri)

        def _run_delete(is_perm: bool) -> None:
            specs = [(e.uri, e.path, e.display_name, e.is_dir) for e in targets]
            self._launch_progress_op(
                "delete" if is_perm else "trash",
                lambda ctx: delete_worker(specs, is_perm, ctx),
                src_label=src_label,
                dst_label="" if is_perm else self.i18n.t("nav.trash"),
                on_complete=lambda _res: self.reload(),
            )

        if permanent or self.current_uri == fs.TRASH_URI:
            t = self.i18n.t
            self._confirm_dialog(
                t("cmd.delete_perm"),
                t("dlg.perm_delete_detail"),
                lambda: _run_delete(True),
                heading=t("dlg.confirm_perm_delete", n=len(targets)),
                icon_name="dialog-warning",
                title_icon="user-trash-full" if self.current_uri == fs.TRASH_URI else "dialog-warning",
            )
        else:
            _run_delete(False)

    def _confirm_empty_trash(self) -> None:
        t = self.i18n.t
        count = len(self.entries) if self.current_uri == fs.TRASH_URI else 0
        if count == 1:
            heading = t("dlg.confirm_empty_trash_1")
        elif count > 1:
            heading = t("dlg.confirm_empty_trash_n", n=count)
        else:
            heading = t("dlg.confirm_empty_trash")

        def _do_empty_trash() -> None:
            def _worker(ctx: Any) -> None:
                ctx.set_phase_scanning()
                items = fs.list_directory(fs.TRASH_URI, show_hidden=True)
                specs = [(e.uri, e.path, e.display_name, e.is_dir) for e in items]
                delete_worker(specs, True, ctx)

            self._launch_progress_op(
                "delete",
                _worker,
                src_label=t("nav.trash"),
                dst_label="",
                on_complete=lambda _res: self.reload(),
            )

        self._confirm_dialog(
            t("cmd.empty_trash"),
            t("dlg.empty_trash_detail"),
            _do_empty_trash,
            heading=heading,
            icon_name="user-trash-full",
            title_icon="user-trash-full",
        )

    def _compress_selected_to_zip(self) -> None:
        src_paths = [Path(e.path) for e in self.selected_entries if e.path]
        if not src_paths:
            return
        cur_p = self._current_local_path()
        dest_dir = Path(cur_p) if cur_p else src_paths[0].parent
        zip_out = arch.default_zip_target(src_paths, dest_dir)
        self._launch_progress_op(
            "compress",
            lambda ctx: arch.compress_to_zip_worker(src_paths, zip_out, ctx),
            src_label=dest_dir.name or str(dest_dir),
            dst_label=zip_out.name,
            on_complete=lambda _res: self.reload(),
        )

    def _extract_archive(self, archive_path_str: str, to_subfolder: bool) -> None:
        arc_p = Path(archive_path_str)
        if not arc_p.is_file():
            return
        cur_p = self._current_local_path()
        dest_dir = Path(cur_p) if cur_p else arc_p.parent
        dst_lbl = (
            arch.archive_extract_folder_name(arc_p)
            if to_subfolder
            else (dest_dir.name or str(dest_dir))
        )
        self._launch_progress_op(
            "extract",
            lambda ctx: arch.extract_archive_worker(arc_p, dest_dir, to_subfolder, ctx),
            src_label=arc_p.name,
            dst_label=dst_lbl,
            on_complete=lambda _res: self.reload(),
        )

    def _restore_trash_action(self) -> None:
        targets = list(self.selected_entries) if self.selected_entries else list(self.filtered_entries)
        if not targets or self._destroyed:
            return

        def _worker() -> None:
            _count, errors = fs.restore_from_trash_detailed(targets)

            def _finish() -> bool:
                if self._destroyed:
                    return False
                self.reload()
                if errors:
                    t = self.i18n.t
                    show_aero7_info_dialog(
                        self,
                        title=t("cmd.restore"),
                        message="\n".join(errors[:20]),
                        icon_name="dialog-error",
                        ok_label=t("dlg.ok"),
                    )
                return False

            GLib.idle_add(_finish)

        threading.Thread(target=_worker, name="aero7-exp-restore", daemon=True).start()

    def _prompt_text_dialog(
        self,
        title: str,
        default_text: str,
        on_ok: Callable[[str], None],
        icon_name: str = "document-edit",
    ) -> None:
        t = self.i18n.t
        show_aero7_prompt_dialog(
            self,
            title=title,
            default_text=default_text,
            on_ok=on_ok,
            prompt_label=t("dlg.name_label"),
            icon_name=icon_name,
            ok_label=t("dlg.ok"),
            cancel_label=t("dlg.cancel"),
        )

    def _confirm_dialog(
        self,
        title: str,
        message: str,
        on_yes: Callable[[], None],
        *,
        heading: str | None = None,
        icon_name: str = "dialog-warning",
        title_icon: str | None = None,
    ) -> None:
        t = self.i18n.t
        show_aero7_confirm_dialog(
            self,
            title=title,
            heading=heading,
            message=message,
            on_confirm=on_yes,
            icon_name=icon_name,
            title_icon=title_icon or icon_name,
            confirm_label=t("dlg.yes"),
            cancel_label=t("dlg.no"),
        )

    def _finish_create_and_rename(self, created_path: Path) -> None:
        """Refresh view, locate & select newly created item, and trigger Win7 rename."""
        if self._reload_timer_id:
            try:
                GLib.source_remove(self._reload_timer_id)
            except Exception:
                pass
            self._reload_timer_id = 0

        if self._search_debounce_id:
            try:
                GLib.source_remove(self._search_debounce_id)
            except Exception:
                pass
            self._search_debounce_id = 0
        if self.search_query:
            self.search_entry.set_text("")
            self.search_query = ""
            if self._search_debounce_id:
                try:
                    GLib.source_remove(self._search_debounce_id)
                except Exception:
                    pass
                self._search_debounce_id = 0

        target_uri = created_path.as_uri()
        self.reload(select_uri=target_uri)
        GLib.idle_add(self._trigger_rename_for_uri, target_uri)

    def _trigger_rename_for_uri(self, target_uri: str) -> bool:
        if self._destroyed:
            return False
        entry = self._select_and_scroll_to_uri(target_uri)
        if entry is not None:
            self._rebuild_command_bar_left()
            self._update_details_pane()
            self._update_preview_pane()
            self._prompt_rename(entry)
        return False

    def _create_new_builtin(self, kind: str) -> None:
        cur_p = self._current_local_path()
        if not cur_p:
            return
        t = self.i18n.t
        default_keys = {
            "folder": "new.default_folder",
            "txt": "new.default_txt",
            "md": "new.default_md",
            "sh": "new.default_sh",
            "desktop": "new.default_desktop",
        }
        default_name = t(default_keys.get(kind, "new.default_txt"))
        try:
            created = fs.create_builtin_item(cur_p, kind, default_name)
        except Exception as exc:
            show_aero7_info_dialog(
                self,
                title=t("dlg.create_error_title"),
                message=t("dlg.create_error_msg", error=str(exc)),
                icon_name="dialog-error",
                ok_label=t("dlg.ok"),
            )
            return
        self._finish_create_and_rename(created)

    def _create_new_from_template(self, template_path: Path) -> None:
        cur_p = self._current_local_path()
        if not cur_p:
            return
        t = self.i18n.t
        try:
            created = fs.create_from_template(cur_p, template_path)
        except Exception as exc:
            show_aero7_info_dialog(
                self,
                title=t("dlg.create_error_title"),
                message=t("dlg.create_error_msg", error=str(exc)),
                icon_name="dialog-error",
                ok_label=t("dlg.ok"),
            )
            return
        self._finish_create_and_rename(created)

    def _prompt_new_folder(self) -> None:
        self._create_new_builtin("folder")

    def _prompt_new_file(self) -> None:
        self._create_new_builtin("txt")

    def _prompt_rename(self, entry: fs.FileEntry | None = None) -> None:
        if entry is None:
            if len(self.selected_entries) != 1:
                return
            target = self.selected_entries[0]
        else:
            target = entry
        if self.current_uri == fs.TRASH_URI:
            return
        t = self.i18n.t

        def _do_rename(new_name: str) -> None:
            try:
                new_uri = fs.rename_entry(target, new_name)
            except Exception as exc:
                show_aero7_info_dialog(
                    self,
                    title=t("dlg.rename_error_title"),
                    message=t("dlg.rename_error_msg", name=target.display_name, error=str(exc)),
                    icon_name="dialog-error",
                    ok_label=t("dlg.ok"),
                )
                return
            if target.path:
                self.thumbnailer.invalidate_path(target.path)
            self.reload(select_uri=new_uri or target.uri)

        self._prompt_text_dialog(
            t("dlg.rename_title"),
            target.display_name,
            _do_rename,
            icon_name=target.icon_name or "document-edit",
        )

    def _show_properties_dialog(self, entry: fs.FileEntry) -> None:
        Aero7PropertiesDialog(self, entry, self.i18n, on_changed=self.reload)

    def _get_folder_options_state(self) -> FolderOptionsState:
        return FolderOptionsState(
            show_hidden=self.show_hidden,
            hide_extensions=self.hide_extensions,
            show_menu_bar=self.show_menu_bar,
            show_status_bar=self.show_status_bar,
            show_nav_pane=self.show_nav_pane,
            show_details_pane=self.show_details_pane,
            show_preview_pane=self.show_preview_pane,
            single_click_open=self.single_click_open,
            show_file_icon_on_thumb=self.show_file_icon_on_thumb,
            open_in_new_window=self.open_in_new_window,
        )

    def _apply_folder_options(self, state: FolderOptionsState) -> None:
        need_reload = state.show_hidden != self.show_hidden
        need_rerender = (
            state.hide_extensions != self.hide_extensions
            or state.single_click_open != self.single_click_open
            or state.show_file_icon_on_thumb != self.show_file_icon_on_thumb
        )
        self.show_hidden = bool(state.show_hidden)
        self.hide_extensions = bool(state.hide_extensions)
        self.single_click_open = bool(state.single_click_open)
        self.show_file_icon_on_thumb = bool(state.show_file_icon_on_thumb)
        self.open_in_new_window = bool(state.open_in_new_window)

        if bool(state.show_menu_bar) != self.show_menu_bar:
            self.show_menu_bar = bool(state.show_menu_bar)
            self._menu_bar_temp_visible = False
            self._sync_menu_bar_visibility()
        if bool(state.show_status_bar) != self.show_status_bar:
            self.show_status_bar = bool(state.show_status_bar)
            self.status_bar.set_visible(self.show_status_bar)
            if self.show_status_bar:
                self._update_status_bar()
        if bool(state.show_nav_pane) != self.show_nav_pane:
            self._toggle_nav_pane()
        if bool(state.show_preview_pane) != self.show_preview_pane:
            self.btn_preview.set_active(bool(state.show_preview_pane))
        if bool(state.show_details_pane) != self.show_details_pane:
            self._toggle_details_pane()

        if need_reload:
            self.reload(preserve_selection=True)
        elif need_rerender:
            if self.current_uri == fs.COMPUTER_URI:
                self._render_computer_view()
            else:
                prev_uris = [e.uri for e in self.selected_entries]
                self._render_file_view()
                if prev_uris:
                    self._restore_selection_uris(prev_uris)
            self._update_details_pane()
            self._update_preview_pane()

    def _show_folder_options_dialog(self) -> None:
        Aero7FolderOptionsDialog(
            self,
            self._get_folder_options_state(),
            self.i18n,
            on_apply=self._apply_folder_options,
        )

    def _show_about_dialog(self) -> None:
        _menus.show_about_dialog(self)

    # ------------------------------------------------------------------
    # KEYBOARD SHORTCUTS & LIVE LANGUAGE REFRESH
    # ------------------------------------------------------------------

    def _install_shortcuts(self) -> None:
        key_ctrl = Gtk.EventControllerKey()
        key_ctrl.connect("key-pressed", self._on_window_key)
        key_ctrl.connect("key-released", self._on_window_key_release)
        self.add_controller(key_ctrl)

    def _on_window_key_release(self, _ctrl: Any, keyval: int, _keycode: int, _state: Gdk.ModifierType) -> None:
        if keyval in (Gdk.KEY_Alt_L, Gdk.KEY_Alt_R) and self._alt_only_pressed:
            self._alt_only_pressed = False
            if not self.show_menu_bar:
                self._menu_bar_temp_visible = not self._menu_bar_temp_visible
                self._sync_menu_bar_visibility()

    def _on_window_key(self, _ctrl: Any, keyval: int, _keycode: int, state: Gdk.ModifierType) -> bool:
        if keyval in (Gdk.KEY_Alt_L, Gdk.KEY_Alt_R):
            self._alt_only_pressed = True
            return False
        self._alt_only_pressed = False

        focus = self.get_focus()
        in_text = isinstance(focus, (Gtk.Entry, Gtk.Text, Gtk.TextView))
        ctrl = bool(state & Gdk.ModifierType.CONTROL_MASK)
        alt = bool(state & Gdk.ModifierType.ALT_MASK)
        shift = bool(state & Gdk.ModifierType.SHIFT_MASK)

        if keyval == Gdk.KEY_Escape and self._menu_bar_temp_visible and not self.show_menu_bar:
            self._dismiss_temp_menu_bar()
            return True
        if ctrl and keyval in (Gdk.KEY_w, Gdk.KEY_W):
            self.close()
            return True
        if alt and keyval == Gdk.KEY_Left:
            self.go_back()
            return True
        if alt and keyval == Gdk.KEY_Right:
            self.go_forward()
            return True
        if alt and keyval == Gdk.KEY_Up:
            self.go_up()
            return True
        if keyval == Gdk.KEY_F5 or (ctrl and keyval in (Gdk.KEY_r, Gdk.KEY_R)):
            self.reload()
            return True
        if (ctrl and keyval in (Gdk.KEY_l, Gdk.KEY_L)) or (alt and keyval in (Gdk.KEY_d, Gdk.KEY_D)):
            self._on_addr_blank_click(None, 1, 0, 0)
            return True
        if ctrl and keyval in (Gdk.KEY_f, Gdk.KEY_F):
            self.search_entry.grab_focus()
            return True
        if alt and keyval in (Gdk.KEY_p, Gdk.KEY_P):
            self.btn_preview.set_active(not self.show_preview_pane)
            return True
        if ctrl and shift and keyval in (Gdk.KEY_n, Gdk.KEY_N):
            self._create_new_builtin("folder")
            return True
        if ctrl and keyval in (Gdk.KEY_h, Gdk.KEY_H):
            self._toggle_hidden()
            return True

        if in_text:
            return False

        if keyval == Gdk.KEY_BackSpace:
            self.go_back()
            return True
        if keyval == Gdk.KEY_F2:
            self._prompt_rename()
            return True
        if keyval == Gdk.KEY_Delete:
            self._delete_selected(permanent=shift)
            return True
        if alt and keyval in (Gdk.KEY_Return, Gdk.KEY_KP_Enter):
            if len(self.selected_entries) == 1:
                self._show_properties_dialog(self.selected_entries[0])
            return True
        if ctrl and keyval in (Gdk.KEY_c, Gdk.KEY_C):
            self._copy_selected(cut=False)
            return True
        if ctrl and keyval in (Gdk.KEY_x, Gdk.KEY_X):
            self._copy_selected(cut=True)
            return True
        if ctrl and keyval in (Gdk.KEY_v, Gdk.KEY_V):
            self._paste_here()
            return True
        if ctrl and keyval in (Gdk.KEY_a, Gdk.KEY_A):
            self._select_all()
            return True
        return False

    def _on_lang_changed(self, *_args: Any) -> None:
        if self._destroyed:
            return
        self.i18n.refresh()
        self._apply_tooltips()
        self._rebuild_menu_bar()
        self.reload()


class Aero7ExplorerApp(Gtk.Application):
    def __init__(self) -> None:
        super().__init__(
            application_id=APP_ID,
            flags=Gio.ApplicationFlags.HANDLES_COMMAND_LINE,
        )
        self._css_loaded = False

    def _ensure_css(self) -> None:
        if self._css_loaded:
            return
        self._css_loaded = True
        css_path = Path(__file__).resolve().parent / "explorer.css"
        ensure_aero7_css(css_path if css_path.is_file() else None)
        if css_path.is_file():
            load_app_css(css_path)

    def do_activate(self) -> None:
        self._ensure_css()
        win = Aero7ExplorerWindow(self)
        win.present()

    def do_command_line(self, command_line: Gio.ApplicationCommandLine) -> int:
        self._ensure_css()
        argv = command_line.get_arguments()[1:]
        target_uri: str | None = None
        view_mode = "large"
        show_preview = False
        show_menu_bar = False
        show_status_bar = False

        idx = 0
        while idx < len(argv):
            arg = argv[idx]
            if arg.startswith("--view="):
                view_mode = arg.split("=", 1)[1].strip()
            elif arg == "--view" and idx + 1 < len(argv):
                view_mode = argv[idx + 1].strip()
                idx += 1
            elif arg.startswith("--path="):
                target_uri = arg.split("=", 1)[1].strip()
            elif arg == "--path" and idx + 1 < len(argv):
                target_uri = argv[idx + 1].strip()
                idx += 1
            elif arg == "--preview":
                show_preview = True
            elif arg == "--menu-bar":
                show_menu_bar = True
            elif arg == "--status-bar":
                show_status_bar = True
            elif not arg.startswith("-"):
                target_uri = arg
            idx += 1

        if target_uri and target_uri.strip().lower().rstrip("/") in ("computer:", "computer:/", "computer://"):
            target_uri = fs.COMPUTER_URI

        win = Aero7ExplorerWindow(self, initial_uri=target_uri, initial_view=view_mode, show_preview=show_preview)
        if show_menu_bar:
            win._toggle_menu_bar()
        if show_status_bar:
            win._toggle_status_bar()
        win.present()
        return 0


def main() -> int:
    app = Aero7ExplorerApp()
    return app.run(sys.argv)


if __name__ == "__main__":
    raise SystemExit(main())
