#!/usr/bin/env python3
"""
Aero7 Explorer - 1:1 Native GTK4 Windows 7 Ultimate File Explorer for AlmaLinux 10

Architecture:
  - Native GTK 4.16 + PyGObject + Gio (zero extra dependencies)
  - 80px transparent top Aero glass chrome + 10px 4-sided crystal glass bezels
    driven by Mutter real-time Gaussian blur + screen-space parallax GLSL shader
  - Authentic Win7 regions: Fused Aqua Back/Forward Orbs + History Chevron,
    Crystal Breadcrumb Address Bar + Side-by-Side Instant Search Box,
    Ice-Blue Gloss Dynamic Command Bar + Vertical View-Mode Slider,
    Collapsible Color-Icon Tree Navigation Pane, Multi-View File Canvas with
    Cairo Rubber-Band Marquee Selection + Computer Drive Capacity Bars,
    Toggleable Live Preview Pane, and Ice-Blue Gloss Bottom Details Pane.
"""

from __future__ import annotations

import os
import shutil
import stat
import subprocess
import sys
import urllib.parse
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Callable

import gi

gi.require_version("Gtk", "4.0")
gi.require_version("Gdk", "4.0")
gi.require_version("Gio", "2.0")
gi.require_version("GdkPixbuf", "2.0")

from gi.repository import Gdk, GdkPixbuf, Gio, GLib, Gtk, Pango  # noqa: E402

import archive_helper as arch  # noqa: E402
import fs_backend as fs  # noqa: E402
from i18n import I18n, load_aero7_gsettings  # noqa: E402
from progress_dialog import (  # noqa: E402
    Aero7ProgressDialog,
    OperationResult,
    copy_move_worker,
    delete_worker,
)
from properties_dialog import Aero7PropertiesDialog  # noqa: E402
from thumbnailer import (  # noqa: E402
    AsyncThumbnailer,
    classify_media_kind,
    is_video_file,
)

try:
    from aero7_nav_bar import Win7NavBar  # noqa: E402
    from aero7_window import (  # noqa: E402
        Aero7DialogWindow,
        ensure_aero7_css,
        show_aero7_confirm_dialog,
        show_aero7_info_dialog,
        show_aero7_prompt_dialog,
    )
except ImportError:
    sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "apps" / "common"))
    from aero7_nav_bar import Win7NavBar  # noqa: E402
    from aero7_window import (  # noqa: E402
        Aero7DialogWindow,
        ensure_aero7_css,
        show_aero7_confirm_dialog,
        show_aero7_info_dialog,
        show_aero7_prompt_dialog,
    )

try:
    from aero7_window import Win32MenuPopover as _SharedWin32MenuPopover  # noqa: E402
except ImportError:
    _SharedWin32MenuPopover = None

try:
    from folder_options_dialog import (  # noqa: E402
        Aero7FolderOptionsDialog as _SharedFolderOptionsDialog,
        FolderOptionsState,
        default_folder_options,
    )
except ImportError:
    _SharedFolderOptionsDialog = None

    @dataclass
    class FolderOptionsState:
        show_hidden: bool = False
        hide_extensions: bool = False
        show_menu_bar: bool = False
        show_status_bar: bool = False
        show_nav_pane: bool = True
        show_details_pane: bool = True
        show_preview_pane: bool = False
        single_click_open: bool = False
        show_file_icon_on_thumb: bool = True

    def default_folder_options() -> FolderOptionsState:
        return FolderOptionsState()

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


def make_color_icon(icon_name: str, pixel_size: int, css_class: str = "aero7-file-icon", fallback: str | None = None) -> Gtk.Image:
    chosen = icon_name
    if fallback:
        display = Gdk.Display.get_default()
        if display is not None:
            theme = Gtk.IconTheme.get_for_display(display)
            if not theme.has_icon(icon_name):
                chosen = fallback
    img = Gtk.Image.new_from_icon_name(chosen)
    img.set_pixel_size(pixel_size)
    img.add_css_class(css_class)
    return img


class _FallbackWin32MenuPopover(Gtk.Popover):
    """Contract-compatible Win32 28px-gutter menu fallback when Track E1 Win32MenuPopover is absent."""

    def __init__(self, anchor: Gtk.Widget, *, extra_class: str = "", min_width: int = 180) -> None:
        super().__init__()
        self.add_css_class("aero7-popover")
        self.add_css_class("aero7-win32-menu")
        for cls in extra_class.split():
            if cls:
                self.add_css_class(cls)
        self.set_has_arrow(False)
        self.set_halign(Gtk.Align.START)
        self.set_parent(anchor)

        self._min_width = max(120, int(min_width))
        self._box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=0)
        self._box.set_size_request(self._min_width, -1)
        self._open_sub: _FallbackWin32MenuPopover | None = None
        self._open_sub_btn: Gtk.Button | None = None
        self._parent_menu: _FallbackWin32MenuPopover | None = None
        self._item_count = 0
        self._scroll_wrapped = False
        self.set_child(self._box)
        self.connect("closed", self._on_self_closed)

    def _on_self_closed(self, *_args) -> None:
        self._close_submenu()

    def _close_submenu(self) -> None:
        sp = self._open_sub
        if sp is not None:
            self._open_sub = None
            self._open_sub_btn = None
            try:
                sp.popdown()
                sp.unparent()
            except Exception:
                pass

    def _popdown_chain(self) -> None:
        self._close_submenu()
        try:
            self.popdown()
        except Exception:
            pass
        if self._parent_menu is not None:
            self._parent_menu._popdown_chain()

    def add_separator(self) -> None:
        sep = Gtk.Separator(orientation=Gtk.Orientation.HORIZONTAL)
        sep.add_css_class("aero7-menu-sep")
        self._box.append(sep)

    def add_item(
        self,
        label: str,
        callback: Callable[[], None] | None = None,
        *,
        icon_name: str | None = None,
        shortcut: str = "",
        sensitive: bool = True,
        checked: bool = False,
        radio: bool = False,
        bold: bool = False,
        on_hover: Callable[[], None] | None = None,
    ) -> Gtk.Button:
        btn = Gtk.Button()
        btn.add_css_class("aero7-menu-row")
        if bold or (radio and checked):
            btn.add_css_class("active-mode")
        btn.set_sensitive(sensitive)
        btn.set_focus_on_click(False)

        row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=0)
        gutter = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL)
        gutter.add_css_class("aero7-menu-gutter")
        gutter.set_size_request(28, 22)
        gutter.set_hexpand(False)
        gutter.set_halign(Gtk.Align.START)
        gutter.set_valign(Gtk.Align.CENTER)

        if checked:
            badge = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL)
            badge.add_css_class("aero7-menu-check-badge")
            badge.set_size_request(20, 20)
            badge.set_halign(Gtk.Align.CENTER)
            badge.set_valign(Gtk.Align.CENTER)
            if radio and icon_name:
                ico = make_color_icon(icon_name, 16, "aero7-nav-icon")
                ico.set_hexpand(True)
                ico.set_vexpand(True)
                ico.set_halign(Gtk.Align.CENTER)
                ico.set_valign(Gtk.Align.CENTER)
                badge.append(ico)
            else:
                glyph = Gtk.Label(label="●" if radio else "✓")
                glyph.add_css_class("aero7-menu-radio-glyph" if radio else "aero7-menu-check-glyph")
                glyph.set_hexpand(True)
                glyph.set_vexpand(True)
                glyph.set_xalign(0.5)
                glyph.set_halign(Gtk.Align.CENTER)
                glyph.set_valign(Gtk.Align.CENTER)
                badge.append(glyph)
            badge.set_margin_start(3)
            gutter.append(badge)
        elif icon_name:
            ico = make_color_icon(icon_name, 16, "aero7-nav-icon")
            ico.set_margin_start(5)
            ico.set_halign(Gtk.Align.CENTER)
            ico.set_valign(Gtk.Align.CENTER)
            gutter.append(ico)

        row.append(gutter)

        lbl = Gtk.Label(label=label, xalign=0.0)
        lbl.add_css_class("aero7-menu-label")
        lbl.set_hexpand(True)
        row.append(lbl)

        if shortcut:
            sl = Gtk.Label(label=shortcut, xalign=1.0)
            sl.add_css_class("aero7-menu-shortcut")
            row.append(sl)

        btn.set_child(row)

        def _on_enter(*_args) -> None:
            self._close_submenu()
            if on_hover is not None:
                on_hover()

        mot = Gtk.EventControllerMotion()
        mot.connect("enter", _on_enter)
        btn.add_controller(mot)

        if sensitive and callback is not None:
            def _on_clicked(_b: Gtk.Button) -> None:
                self._popdown_chain()
                callback()

            btn.connect("clicked", _on_clicked)

        self._box.append(btn)
        self._item_count += 1
        return btn

    def add_submenu(
        self,
        label: str,
        builder: Callable[[Any], None],
        *,
        icon_name: str | None = None,
        sensitive: bool = True,
    ) -> Gtk.Button:
        btn = Gtk.Button()
        btn.add_css_class("aero7-menu-row")
        btn.set_sensitive(sensitive)
        btn.set_focus_on_click(False)

        row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=0)
        gutter = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL)
        gutter.add_css_class("aero7-menu-gutter")
        gutter.set_size_request(28, 22)
        gutter.set_hexpand(False)
        gutter.set_halign(Gtk.Align.START)
        gutter.set_valign(Gtk.Align.CENTER)
        if icon_name:
            ico = make_color_icon(icon_name, 16, "aero7-nav-icon")
            ico.set_margin_start(5)
            ico.set_halign(Gtk.Align.CENTER)
            ico.set_valign(Gtk.Align.CENTER)
            gutter.append(ico)
        row.append(gutter)

        lbl = Gtk.Label(label=label, xalign=0.0)
        lbl.add_css_class("aero7-menu-label")
        lbl.set_hexpand(True)
        row.append(lbl)

        arr = Gtk.Label(label="▸", xalign=1.0)
        arr.add_css_class("aero7-menu-subarrow")
        row.append(arr)
        btn.set_child(row)

        def _open_sub() -> None:
            if not sensitive:
                return
            if self._open_sub is not None and self._open_sub_btn is btn:
                return
            self._close_submenu()
            sub = _FallbackWin32MenuPopover(btn, extra_class="aero7-submenu-popover", min_width=168)
            sub.set_autohide(False)
            sub.set_position(Gtk.PositionType.RIGHT)
            sub._parent_menu = self
            builder(sub)
            self._open_sub = sub
            self._open_sub_btn = btn
            sub.popup_at()

        if sensitive:
            mot = Gtk.EventControllerMotion()
            mot.connect("enter", lambda *_a: _open_sub())
            btn.add_controller(mot)
            btn.connect("clicked", lambda _b: _open_sub())

        self._box.append(btn)
        self._item_count += 1
        return btn

    def popup_at(self, x: float | None = None, y: float | None = None) -> None:
        if self._item_count > 14 and not self._scroll_wrapped:
            self._scroll_wrapped = True
            self.set_child(None)
            sc = Gtk.ScrolledWindow()
            sc.add_css_class("aero7-submenu-scroll")
            sc.set_policy(Gtk.PolicyType.NEVER, Gtk.PolicyType.AUTOMATIC)
            sc.set_propagate_natural_height(True)
            sc.set_max_content_height(380)
            sc.set_child(self._box)
            self.set_child(sc)
        if x is not None and y is not None:
            rect = Gdk.Rectangle()
            rect.x, rect.y, rect.width, rect.height = int(x), int(y), 1, 1
            self.set_pointing_to(rect)
        self.popup()


_MenuPopoverCls = _SharedWin32MenuPopover if _SharedWin32MenuPopover is not None else _FallbackWin32MenuPopover


class Aero7ExplorerWindow(Gtk.ApplicationWindow):
    def __init__(
        self,
        app: Gtk.Application,
        initial_uri: str | None = None,
        initial_view: str = "large",
        show_preview: bool = False,
    ) -> None:
        super().__init__(application=app)
        self.set_default_size(1160, 740)
        self.set_size_request(780, 500)
        self.add_css_class("aero7-explorer-window")

        self.gsettings = load_aero7_gsettings()
        self.i18n = I18n(self.gsettings)
        if self.gsettings is not None:
            try:
                self.gsettings.connect("changed::theme-language", self._on_lang_changed)
            except Exception:
                pass

        self.xdg = fs.get_xdg_dirs()
        self.current_uri: str = initial_uri or self.xdg["home"].as_uri()
        self.history: list[str] = []
        self.history_idx: int = -1
        self.view_mode: str = initial_view if any(m[0] == initial_view for m in VIEW_MODES) else "large"
        self.sort_by: str = "name"
        self.sort_asc: bool = True
        self.group_by: str = "none"
        self.show_hidden: bool = False
        self.hide_extensions: bool = False
        self.show_menu_bar: bool = False
        self._menu_bar_temp_visible: bool = False
        self._alt_only_pressed: bool = False
        self.show_status_bar: bool = False
        self.show_nav_pane: bool = True
        self.show_preview_pane: bool = show_preview
        self.show_details_pane: bool = True
        self.single_click_open: bool = False
        self.show_file_icon_on_thumb: bool = True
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
        self._active_popover: Gtk.Popover | None = None
        self._active_op_dialogs: list[Aero7ProgressDialog] = []
        self.thumbnailer = AsyncThumbnailer()
        self._grid_thumb_gen: int = 0
        self._details_height: int = 66
        self._details_drag_start_h: int = 66
        self.visible_cols: list[str] = ["name", "mtime", "type", "size"]
        self.col_widths: dict[str, int] = {
            "name": 260,
            "mtime": 158,
            "type": 146,
            "size": 98,
            "perms": 96,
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
        self.connect("notify::is-active", self._on_window_active_changed)
        self._build_ui()
        self._install_shortcuts()
        self.navigate(self.current_uri, record_history=True)

    def _on_window_active_changed(self, *_args) -> None:
        if hasattr(self, "nav_bar") and hasattr(self.nav_bar, "set_backdrop"):
            try:
                self.nav_bar.set_backdrop(not self.is_active())
            except Exception:
                pass

    def _on_window_close(self, *_args) -> bool:
        if self._reload_timer_id:
            try:
                GLib.source_remove(self._reload_timer_id)
            except Exception:
                pass
            self._reload_timer_id = 0
        if self._file_monitor is not None:
            try:
                self._file_monitor.cancel()
            except Exception:
                pass
            self._file_monitor = None
        self.thumbnailer.shutdown()
        return False

    # ------------------------------------------------------------------
    # UI CONSTRUCTION
    # ------------------------------------------------------------------

    def _build_ui(self) -> None:
        # 1. Top 80px Translucent Aero Glass Titlebar (native Wayland CSD WindowHandle!)
        self.titlebar_handle = Gtk.WindowHandle()
        self.titlebar_handle.add_css_class("aero7-titlebar")

        title_overlay = Gtk.Overlay()
        self.titlebar_handle.set_child(title_overlay)

        # Navigation Row: [←][→][▾]  [Crystal Address Bar]  [Crystal Search Box]
        nav_row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=0)
        nav_row.add_css_class("aero7-nav-row")
        nav_row.set_hexpand(True)
        nav_row.set_valign(Gtk.Align.END)
        title_overlay.set_child(nav_row)

        # Fused Windows 7 ExplorerFrame Back / Forward Orbs + Integrated History Dropdown (87x36 125% HiDPI, ~32px orbs)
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

        # Recessed Translucent Crystal-White Breadcrumb Address Bar (27px outer height)
        self.addr_box = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=0)
        self.addr_box.add_css_class("aero7-address-box")
        self.addr_box.set_hexpand(True)
        self.addr_box.set_valign(Gtk.Align.CENTER)

        self.addr_icon = make_color_icon("folder", 18, "aero7-address-icon")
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

        # Flush-top Zero-Gap Win7 Crystal Caption Capsule (— □ ×) at y=0 top-right (34/34/56 x 25px)
        caption_wrap = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL)
        caption_wrap.add_css_class("aero7-caption-wrap")
        caption_wrap.set_halign(Gtk.Align.END)
        caption_wrap.set_valign(Gtk.Align.START)
        self.win_controls = Gtk.WindowControls(side=Gtk.PackType.END)
        caption_wrap.append(self.win_controls)
        title_overlay.add_overlay(caption_wrap)

        self.set_titlebar(self.titlebar_handle)

        # 2. Etched Double-Bevel Solid Opaque Client Frame (inset 10px inside 4-sided glass bezel!)
        self.client_frame = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=0)
        self.client_frame.add_css_class("aero7-client-frame")
        self.client_frame.set_vexpand(True)
        self.client_frame.set_hexpand(True)
        self.set_child(self.client_frame)

        # 2a-0. Classic Windows 7 22px Menu Bar (hidden by default; Organize -> Layout -> Menu bar or Alt)
        self.menu_bar = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=0)
        self.menu_bar.add_css_class("aero7-menu-bar")
        self.menu_bar.set_visible(False)
        self.client_frame.append(self.menu_bar)
        self._rebuild_menu_bar()

        # 2a. Iconic Windows 7 Ice-Blue Gloss Command Bar (39px)
        self.command_bar = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=2)
        self.command_bar.add_css_class("aero7-command-bar")
        self.client_frame.append(self.command_bar)

        self.cmd_left_box = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=2)
        self.cmd_left_box.set_hexpand(True)
        self.command_bar.append(self.cmd_left_box)

        self.cmd_right_box = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=2)
        self.command_bar.append(self.cmd_right_box)
        self._build_command_bar_right()

        # 2b. Main Split Area: Left Nav Tree (198px default) | Center File View | Optional Right Preview Pane
        self.main_paned = Gtk.Paned(orientation=Gtk.Orientation.HORIZONTAL)
        self.main_paned.add_css_class("aero7-main-paned")
        self.main_paned.set_vexpand(True)
        self.main_paned.set_hexpand(True)
        self.main_paned.set_position(198)
        self.main_paned.set_shrink_start_child(False)
        self.main_paned.set_shrink_end_child(False)
        self.client_frame.append(self.main_paned)

        self.nav_scroll = Gtk.ScrolledWindow()
        self.nav_scroll.add_css_class("aero7-nav-scroll")
        self.nav_scroll.set_policy(Gtk.PolicyType.NEVER, Gtk.PolicyType.AUTOMATIC)
        self.nav_scroll.set_size_request(164, -1)
        self.nav_box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=0)
        self.nav_box.add_css_class("aero7-nav-pane")
        nav_motion = Gtk.EventControllerMotion()
        nav_motion.connect("enter", lambda *_a: self.nav_box.add_css_class("nav-hovered"))
        nav_motion.connect("leave", lambda *_a: self.nav_box.remove_css_class("nav-hovered"))
        self.nav_scroll.add_controller(nav_motion)
        self.nav_scroll.set_child(self.nav_box)
        self.main_paned.set_start_child(self.nav_scroll)

        # Center + Preview split
        self.content_paned = Gtk.Paned(orientation=Gtk.Orientation.HORIZONTAL)
        self.content_paned.add_css_class("aero7-main-paned")
        self.content_paned.set_hexpand(True)
        self.content_paned.set_vexpand(True)
        self.content_paned.set_resize_start_child(True)
        self.content_paned.set_resize_end_child(False)
        self.main_paned.set_end_child(self.content_paned)

        # Center content overlay (for Cairo Rubber-Band Marquee!)
        self.content_overlay = Gtk.Overlay()
        self.content_overlay.set_hexpand(True)
        self.content_overlay.set_vexpand(True)
        self.content_paned.set_start_child(self.content_overlay)

        self.content_scroll = Gtk.ScrolledWindow()
        self.content_scroll.add_css_class("aero7-content-scroll")
        self.content_scroll.set_hexpand(True)
        self.content_scroll.set_vexpand(True)
        self.content_overlay.set_child(self.content_scroll)

        # Background right-click menu & rubber-band drag gesture on content_scroll
        bg_click = Gtk.GestureClick()
        bg_click.set_button(3)
        bg_click.connect("pressed", self._on_background_right_click)
        self.content_scroll.add_controller(bg_click)

        marquee_drag = Gtk.GestureDrag()
        marquee_drag.set_button(1)
        marquee_drag.connect("drag-begin", self._on_marquee_begin)
        marquee_drag.connect("drag-update", self._on_marquee_update)
        marquee_drag.connect("drag-end", self._on_marquee_end)
        self.content_scroll.add_controller(marquee_drag)

        self.marquee_area = Gtk.DrawingArea()
        self.marquee_area.set_can_target(False)
        self.marquee_area.set_draw_func(self._draw_marquee)
        self.content_overlay.add_overlay(self.marquee_area)

        # Optional Right Live Preview Pane
        self.preview_box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8)
        self.preview_box.add_css_class("aero7-preview-pane")
        self.preview_box.set_size_request(235, -1)
        self.preview_box.set_visible(self.show_preview_pane)
        self.content_paned.set_end_child(self.preview_box)

        # 2c. Iconic Windows 7 Bottom Ice-Blue Gloss Details Pane (66px flush to 9px glass bezel + top drag resize)
        self.details_pane = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=0)
        self.details_pane.add_css_class("aero7-details-pane")
        self.details_pane.set_vexpand(False)
        self.details_pane.set_vexpand_set(True)
        self.details_pane.set_valign(Gtk.Align.END)
        self.details_pane.set_size_request(-1, self._details_height)
        self.client_frame.append(self.details_pane)

        self.details_grip = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL)
        self.details_grip.add_css_class("aero7-details-grip")
        self.details_grip.set_size_request(-1, 4)
        self.details_grip.set_hexpand(True)
        self.details_grip.set_cursor_from_name("ns-resize")
        grip_drag = Gtk.GestureDrag()
        grip_drag.set_button(1)
        grip_drag.connect("drag-begin", self._on_details_grip_begin)
        grip_drag.connect("drag-update", self._on_details_grip_update)
        self.details_grip.add_controller(grip_drag)
        grip_dbl = Gtk.GestureClick()
        grip_dbl.set_button(1)
        grip_dbl.connect("pressed", self._on_details_grip_click)
        self.details_grip.add_controller(grip_dbl)
        self.details_pane.append(self.details_grip)

        self.details_inner = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=14)
        self.details_inner.add_css_class("aero7-details-inner")
        self.details_inner.set_hexpand(True)
        self.details_inner.set_vexpand(True)
        self.details_inner.set_valign(Gtk.Align.CENTER)
        self.details_pane.append(self.details_inner)

        self.details_icon_box = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL)
        self.details_icon_box.set_valign(Gtk.Align.CENTER)
        self.details_inner.append(self.details_icon_box)

        self.details_meta_box = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=24)
        self.details_meta_box.set_hexpand(True)
        self.details_meta_box.set_valign(Gtk.Align.CENTER)
        self.details_inner.append(self.details_meta_box)

        # 2d. Classic Windows 7 Bottom Status Bar (hidden by default; toggle via View -> Status bar or Folder Options)
        self.status_bar = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=0)
        self.status_bar.add_css_class("aero7-status-bar")
        self.status_bar.set_valign(Gtk.Align.END)
        self.status_bar.set_visible(self.show_status_bar)
        self.client_frame.append(self.status_bar)

        self.status_left_lbl = Gtk.Label(label="", xalign=0.0)
        self.status_left_lbl.add_css_class("aero7-status-text")
        self.status_left_lbl.set_ellipsize(Pango.EllipsizeMode.END)
        self.status_bar.append(self.status_left_lbl)

        self.status_sep_mid = Gtk.Separator(orientation=Gtk.Orientation.VERTICAL)
        self.status_sep_mid.add_css_class("aero7-status-sep")
        self.status_bar.append(self.status_sep_mid)

        self.status_mid_lbl = Gtk.Label(label="", xalign=0.0)
        self.status_mid_lbl.add_css_class("aero7-status-text")
        self.status_mid_lbl.set_hexpand(True)
        self.status_mid_lbl.set_ellipsize(Pango.EllipsizeMode.END)
        self.status_bar.append(self.status_mid_lbl)

        self.status_right_lbl = Gtk.Label(label="", xalign=1.0)
        self.status_right_lbl.add_css_class("aero7-status-text")
        self.status_right_lbl.add_css_class("aero7-status-right")
        self.status_right_lbl.set_ellipsize(Pango.EllipsizeMode.END)
        self.status_bar.append(self.status_right_lbl)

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
        self.btn_views.set_child(make_color_icon(icon_name, 18, "aero7-bar-icon", fallback="aero7-view-large"))

    def _sync_preview_icon(self) -> None:
        icon_name = "aero7-preview-pane" if self.show_preview_pane else "aero7-preview-pane-off"
        self.btn_preview.set_child(make_color_icon(icon_name, 18, "aero7-bar-icon"))

    def _on_details_grip_begin(self, _gesture, _x: float, _y: float) -> None:
        cur_h = self.details_pane.get_height()
        self._details_drag_start_h = max(66, cur_h if cur_h > 0 else self._details_height)

    def _on_details_grip_update(self, _gesture, _offset_x: float, offset_y: float) -> None:
        new_h = max(66, min(260, int(round(self._details_drag_start_h - offset_y))))
        if new_h != self._details_height:
            self._details_height = new_h
            self.details_pane.set_size_request(-1, new_h)

    def _on_details_grip_click(self, _gesture, n_press: int, _x: float, _y: float) -> None:
        if n_press == 2:
            self._details_height = 66
            self.details_pane.set_size_request(-1, 66)

    def _sync_menu_bar_visibility(self) -> None:
        self.menu_bar.set_visible(self.show_menu_bar or self._menu_bar_temp_visible)

    def _dismiss_temp_menu_bar(self) -> None:
        if self._menu_bar_temp_visible and not self.show_menu_bar:
            self._menu_bar_temp_visible = False
            self._sync_menu_bar_visibility()

    def _rebuild_menu_bar(self) -> None:
        while child := self.menu_bar.get_first_child():
            self.menu_bar.remove(child)
        t = self.i18n.t
        menus = [
            ("file", t("menu.file"), self._show_menubar_file),
            ("edit", t("menu.edit"), self._show_menubar_edit),
            ("view", t("menu.view"), self._show_menubar_view),
            ("tools", t("menu.tools"), self._show_menubar_tools),
            ("help", t("menu.help"), self._show_menubar_help),
        ]
        for _mid, label, handler in menus:
            btn = Gtk.Button(label=label)
            btn.add_css_class("aero7-menubar-btn")
            btn.set_focus_on_click(False)
            btn.connect("clicked", handler)
            self.menu_bar.append(btn)

    def _make_cmd_btn(self, label: str, callback: Callable[[Gtk.Button], None], *, dropdown: bool = False) -> Gtk.Button:
        btn = Gtk.Button()
        btn.add_css_class("aero7-cmd-btn")
        btn.set_focus_on_click(False)
        if dropdown:
            inner = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=4)
            inner.append(Gtk.Label(label=label))
            arrow = make_color_icon("aero7-addr-dropdown", 12, "aero7-bar-icon")
            arrow.set_valign(Gtk.Align.CENTER)
            inner.append(arrow)
            btn.set_child(inner)
        else:
            btn.set_label(label)
        btn.connect("clicked", callback)
        return btn

    def _build_command_bar_right(self) -> None:
        while child := self.cmd_right_box.get_first_child():
            self.cmd_right_box.remove(child)

        # Authentic Windows 7 Split View-Mode button + integrated dropdown chevron
        view_group = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=0)
        view_group.add_css_class("aero7-split-btn")

        self.btn_views = Gtk.Button()
        self.btn_views.add_css_class("aero7-split-main")
        self._sync_view_mode_icon()
        self.btn_views.connect("clicked", lambda _b: self._cycle_view_mode())
        view_group.append(self.btn_views)

        self.btn_views_drop = Gtk.Button()
        self.btn_views_drop.add_css_class("aero7-split-drop")
        self.btn_views_drop.set_child(make_color_icon("aero7-addr-dropdown", 12, "aero7-bar-icon"))
        self.btn_views_drop.connect("clicked", self._show_view_slider_popover)
        view_group.append(self.btn_views_drop)
        self.cmd_right_box.append(view_group)

        # Authentic Windows 7 colorful Show/Hide Preview Pane icon
        self.btn_preview = Gtk.ToggleButton()
        self.btn_preview.add_css_class("aero7-cmd-icon-btn")
        self.btn_preview.set_active(self.show_preview_pane)
        self._sync_preview_icon()
        self.btn_preview.connect("toggled", self._on_preview_toggled)
        self.cmd_right_box.append(self.btn_preview)

        # Authentic Windows 7 glossy blue Get Help orb icon (shell32 #24)
        self.btn_help = Gtk.Button()
        self.btn_help.add_css_class("aero7-cmd-icon-btn")
        self.btn_help.add_css_class("aero7-help-btn")
        self.btn_help.set_child(make_color_icon("aero7-help-orb", 18, "aero7-bar-icon"))
        self.btn_help.connect("clicked", lambda _b: self._show_about_dialog())
        self.cmd_right_box.append(self.btn_help)

    def _rebuild_command_bar_left(self) -> None:
        while child := self.cmd_left_box.get_first_child():
            self.cmd_left_box.remove(child)

        t = self.i18n.t

        # Always first: "组织 ▾"
        self.cmd_left_box.append(self._make_cmd_btn(t("cmd.organize"), self._show_organize_popover, dropdown=True))

        sep = Gtk.Box()
        sep.add_css_class("aero7-cmd-sep")
        self.cmd_left_box.append(sep)

        if self.current_uri == fs.TRASH_URI:
            self.cmd_left_box.append(self._make_cmd_btn(t("cmd.empty_trash"), lambda _b: self._confirm_empty_trash()))
            restore_lbl = t("cmd.restore_sel") if self.selected_entries else t("cmd.restore_all")
            self.cmd_left_box.append(self._make_cmd_btn(restore_lbl, lambda _b: self._restore_trash_action()))
        elif self.current_uri == fs.COMPUTER_URI:
            # 1:1 Win7 Computer Command Bar (win7_ref_c_explorer.png)
            self.cmd_left_box.append(self._make_cmd_btn(t("cmd.system_props"), lambda _b: fs.open_control_panel("system")))
            self.cmd_left_box.append(self._make_cmd_btn(t("cmd.uninstall_prog"), lambda _b: fs.open_control_panel("programs")))
            self.cmd_left_box.append(self._make_cmd_btn(t("cmd.map_drive"), lambda _b: self._prompt_map_network_drive()))
            self.cmd_left_box.append(self._make_cmd_btn(t("cmd.control_panel"), lambda _b: fs.open_control_panel()))
        elif self.current_uri == fs.NETWORK_URI:
            self.cmd_left_box.append(self._make_cmd_btn(t("cmd.map_drive"), lambda _b: self._prompt_map_network_drive()))
            self.cmd_left_box.append(self._make_cmd_btn(t("cmd.control_panel"), lambda _b: fs.open_control_panel("network")))
        else:
            cur_path = self._current_local_path()
            folder_kind = fs.classify_folder_kind(cur_path, self.xdg, self.entries)
            sel_has_image = any(
                not e.is_dir and (Path(e.name).suffix.lower() in fs.IMAGE_EXTS or e.content_type.startswith("image/"))
                for e in self.selected_entries
            )
            sel_has_media = any(
                not e.is_dir
                and (
                    Path(e.name).suffix.lower() in (fs.AUDIO_EXTS | fs.VIDEO_EXTS)
                    or e.content_type.startswith(("audio/", "video/"))
                )
                for e in self.selected_entries
            )

            if self.selected_entries:
                self.cmd_left_box.append(self._make_cmd_btn(t("cmd.open"), lambda _b: self._open_selected()))

            if folder_kind == "pictures" or sel_has_image:
                self.cmd_left_box.append(self._make_cmd_btn(t("cmd.slideshow"), lambda _b: self._run_slideshow()))
            if folder_kind in ("music", "videos") or sel_has_media:
                self.cmd_left_box.append(self._make_cmd_btn(t("cmd.play_all"), lambda _b: self._run_play_all()))

            if cur_path:
                if not self.selected_entries:
                    self.cmd_left_box.append(
                        self._make_cmd_btn(t("cmd.include_lib"), self._show_include_library_popover, dropdown=True)
                    )
                self.cmd_left_box.append(
                    self._make_cmd_btn(t("cmd.share_with"), self._show_share_popover, dropdown=True)
                )
                self.cmd_left_box.append(
                    self._make_cmd_btn(t("cmd.new_folder"), lambda _b: self._create_new_builtin("folder"))
                )
                self.cmd_left_box.append(
                    self._make_cmd_btn(t("cmd.open_terminal"), lambda _b, p=cur_path: fs.open_terminal_in(p))
                )

            if len(self.selected_entries) == 1:
                self.cmd_left_box.append(
                    self._make_cmd_btn(
                        t("cmd.properties"),
                        lambda _b: self._show_properties_dialog(self.selected_entries[0]),
                    )
                )

    # ------------------------------------------------------------------
    # LEFT COLOR-ICON COLLAPSIBLE NAVIGATION TREE
    # ------------------------------------------------------------------

    def _rebuild_nav_tree(self) -> None:
        while child := self.nav_box.get_first_child():
            self.nav_box.remove(child)

        t = self.i18n.t
        xdg = self.xdg
        trash_icon = "user-trash-full" if fs.is_trash_full() else "user-trash"

        def add_group(
            key: str,
            label: str,
            icon: str,
            fallback_icon: str,
            target_uri: str | None,
            items: list[tuple[str, str, str, str]],
            *,
            spaced: bool = False,
        ) -> None:
            row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=2)
            row.add_css_class("aero7-nav-group-row")
            if spaced:
                row.add_css_class("nav-group-spaced")
            if target_uri and self.current_uri == target_uri:
                row.add_css_class("active")

            expanded = self.group_expanded.get(key, True)
            exp_btn = Gtk.Button(label="◢" if expanded else "▷")
            exp_btn.add_css_class("aero7-nav-expander")
            if expanded:
                exp_btn.add_css_class("expanded")
            exp_btn.set_valign(Gtk.Align.CENTER)
            exp_btn.set_focus_on_click(False)
            exp_btn.connect("clicked", lambda _b, k=key: self._toggle_nav_group(k))
            row.append(exp_btn)

            grp_btn = Gtk.Button()
            grp_btn.add_css_class("aero7-nav-group-btn")
            grp_btn.set_hexpand(True)
            grp_btn.set_valign(Gtk.Align.CENTER)
            grp_btn.set_focus_on_click(False)
            inner = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=6)
            inner.set_valign(Gtk.Align.CENTER)
            gico = make_color_icon(icon, 16, "aero7-nav-icon", fallback=fallback_icon)
            gico.set_valign(Gtk.Align.CENTER)
            inner.append(gico)
            lbl = Gtk.Label(label=label, xalign=0.0)
            lbl.set_valign(Gtk.Align.CENTER)
            lbl.set_ellipsize(Pango.EllipsizeMode.END)
            inner.append(lbl)
            grp_btn.set_child(inner)
            if target_uri:
                grp_btn.connect("clicked", lambda _b, u=target_uri: self.navigate(u))
            else:
                grp_btn.connect("clicked", lambda _b, k=key: self._toggle_nav_group(k))
            row.append(grp_btn)
            self.nav_box.append(row)

            if expanded:
                for ilabel, iicon, ifallback, iuri in items:
                    btn = Gtk.Button()
                    btn.add_css_class("aero7-nav-item")
                    btn.add_css_class("child-item")
                    btn.set_focus_on_click(False)
                    if self.current_uri.rstrip("/") == iuri.rstrip("/"):
                        btn.add_css_class("active")
                    cbox = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=6)
                    cbox.set_valign(Gtk.Align.CENTER)
                    cico = make_color_icon(iicon, 16, "aero7-nav-icon", fallback=ifallback)
                    cico.set_valign(Gtk.Align.CENTER)
                    cbox.append(cico)
                    clbl = Gtk.Label(label=ilabel, xalign=0.0)
                    clbl.set_valign(Gtk.Align.CENTER)
                    clbl.set_ellipsize(Pango.EllipsizeMode.END)
                    cbox.append(clbl)
                    btn.set_child(cbox)
                    btn.connect("clicked", lambda _b, u=iuri: self.navigate(u))
                    self.nav_box.append(btn)

        # 1. Favorites (Authentic Win7 Golden 3D Star!)
        add_group(
            "favorites",
            t("nav.favorites"),
            "user-bookmarks",
            "starred",
            None,
            [
                (t("place.desktop"), "user-desktop", "user-desktop", xdg["desktop"].as_uri()),
                (t("place.downloads"), "folder-download", "folder-download", xdg["downloads"].as_uri()),
                (t("place.recent"), "folder-saved-search", "folder-saved-search", fs.RECENT_URI),
            ],
            spaced=False,
        )

        # 2. Libraries (Authentic Win7 Blue-Platform Library Icons!)
        add_group(
            "libraries",
            t("nav.libraries"),
            "aero7-libraries",
            "folder-documents",
            None,
            [
                (t("place.documents"), "aero7-lib-documents", "folder-documents", xdg["documents"].as_uri()),
                (t("place.music"), "aero7-lib-music", "folder-music", xdg["music"].as_uri()),
                (t("place.pictures"), "aero7-lib-pictures", "folder-pictures", xdg["pictures"].as_uri()),
                (t("place.videos"), "aero7-lib-videos", "folder-videos", xdg["videos"].as_uri()),
            ],
            spaced=True,
        )

        # 3. Computer (+ live drives!)
        hard, rem = fs.list_computer_drives(t("place.root"))
        comp_items: list[tuple[str, str, str, str]] = [
            (f"{t('place.home')} ({xdg['home'].name})", "user-home", "user-home", xdg["home"].as_uri()),
        ]
        for drv in hard + rem:
            comp_items.append((drv.name, drv.icon_name, "drive-harddisk", drv.uri))
        add_group("computer", t("nav.computer"), "computer", "computer", fs.COMPUTER_URI, comp_items, spaced=True)

        # 4. Network & 5. Recycle Bin (top-level nodes with clear Win7 group separation)
        for label, icon, uri, gap_cls in (
            (t("nav.network"), "network-workgroup", fs.NETWORK_URI, "nav-group-spaced"),
            (t("nav.trash"), trash_icon, fs.TRASH_URI, "nav-group-subspaced"),
        ):
            row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=2)
            row.add_css_class("aero7-nav-group-row")
            row.add_css_class(gap_cls)
            if self.current_uri == uri:
                row.add_css_class("active")
            spacer = Gtk.Box()
            spacer.set_size_request(14, -1)
            row.append(spacer)
            btn = Gtk.Button()
            btn.add_css_class("aero7-nav-group-btn")
            btn.set_hexpand(True)
            btn.set_valign(Gtk.Align.CENTER)
            btn.set_focus_on_click(False)
            inner = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=6)
            inner.set_valign(Gtk.Align.CENTER)
            nico = make_color_icon(icon, 16, "aero7-nav-icon")
            nico.set_valign(Gtk.Align.CENTER)
            inner.append(nico)
            nlbl = Gtk.Label(label=label, xalign=0.0)
            nlbl.set_valign(Gtk.Align.CENTER)
            nlbl.set_ellipsize(Pango.EllipsizeMode.END)
            inner.append(nlbl)
            btn.set_child(inner)
            btn.connect("clicked", lambda _b, u=uri: self.navigate(u))
            row.append(btn)
            self.nav_box.append(row)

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
        # Normalize local paths passed directly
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

        # Clear active search when changing folders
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

    def _on_fs_changed(self, *_args) -> None:
        if self._reload_timer_id:
            return
        self._reload_timer_id = GLib.timeout_add(240, self._deferred_reload)

    def _deferred_reload(self) -> bool:
        self._reload_timer_id = 0
        self.reload(preserve_selection=True)
        return GLib.SOURCE_REMOVE

    def reload(self, *, select_uri: str | None = None, preserve_selection: bool = False) -> None:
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
        while child := self.crumb_box.get_first_child():
            self.crumb_box.remove(child)

        t = self.i18n.t
        crumbs: list[tuple[str, str, str | None]] = []  # (label, uri, local_path_for_subfolders)

        if self.current_uri == fs.COMPUTER_URI:
            crumbs.append((t("nav.computer"), fs.COMPUTER_URI, None))
        elif self.current_uri == fs.TRASH_URI:
            crumbs.append((t("nav.trash"), fs.TRASH_URI, None))
        elif self.current_uri == fs.RECENT_URI:
            crumbs.append((t("nav.favorites"), fs.RECENT_URI, None))
            crumbs.append((t("place.recent"), fs.RECENT_URI, None))
        elif self.current_uri == fs.NETWORK_URI:
            crumbs.append((t("nav.network"), fs.NETWORK_URI, None))
        else:
            p_str = self._current_local_path()
            if p_str:
                rp = Path(p_str)
                home = self.xdg["home"]
                try:
                    rel_home = rp.relative_to(home)
                    crumbs.append((t("place.home"), home.as_uri(), str(home)))
                    acc = home
                    for part in rel_home.parts:
                        acc = acc / part
                        crumbs.append((part, acc.as_uri(), str(acc)))
                except ValueError:
                    crumbs.append((t("nav.computer"), fs.COMPUTER_URI, None))
                    crumbs.append((t("place.root"), "file:///", "/"))
                    acc = Path("/")
                    for part in rp.parts[1:]:
                        acc = acc / part
                        crumbs.append((part, acc.as_uri(), str(acc)))
            else:
                crumbs.append((self.current_uri, self.current_uri, None))

        # Authentic Windows 7 leading root chevron (▸ Desktop / Home / Libraries / Computer / Network / Trash)
        root_chev = Gtk.Button(label="▸")
        root_chev.add_css_class("aero7-crumb-chev")
        root_chev.set_focus_on_click(False)
        root_chev.connect("clicked", self._show_root_crumb_dropdown)
        self.crumb_box.append(root_chev)

        for idx, (lbl, uri, sub_path) in enumerate(crumbs):
            is_last = idx == len(crumbs) - 1
            next_uri = crumbs[idx + 1][1] if idx + 1 < len(crumbs) else None
            btn = Gtk.Button(label=lbl)
            btn.add_css_class("aero7-crumb-btn")
            btn.set_focus_on_click(False)
            if is_last:
                btn.add_css_class("current")
            btn.connect("clicked", lambda _b, u=uri: self.navigate(u))
            self.crumb_box.append(btn)

            has_sub_menu = (not is_last) or (sub_path is not None) or (uri == fs.COMPUTER_URI)
            if has_sub_menu:
                chev = Gtk.Button(label="▸")
                chev.add_css_class("aero7-crumb-chev")
                chev.set_focus_on_click(False)
                chev.connect(
                    "clicked",
                    lambda b, sp=sub_path, u=uri, nu=next_uri: self._show_crumb_dropdown(b, sp, u, active_uri=nu),
                )
                self.crumb_box.append(chev)

        # Spacer filling rest of address bar so clicking blank space opens path entry
        filler = Gtk.Box()
        filler.set_hexpand(True)
        self.crumb_box.append(filler)

    def _show_root_crumb_dropdown(self, anchor: Gtk.Widget) -> None:
        t = self.i18n.t
        xdg = self.xdg
        trash_icon = "user-trash-full" if fs.is_trash_full() else "user-trash"
        roots = [
            (t("place.desktop"), "user-desktop", xdg["desktop"].as_uri()),
            (t("place.home"), "user-home", xdg["home"].as_uri()),
            (t("place.documents"), "aero7-lib-documents", xdg["documents"].as_uri()),
            (t("place.pictures"), "aero7-lib-pictures", xdg["pictures"].as_uri()),
            (t("place.music"), "aero7-lib-music", xdg["music"].as_uri()),
            (t("place.videos"), "aero7-lib-videos", xdg["videos"].as_uri()),
            (t("nav.computer"), "computer", fs.COMPUTER_URI),
            (t("nav.network"), "network-workgroup", fs.NETWORK_URI),
            (t("nav.trash"), trash_icon, fs.TRASH_URI),
        ]
        pop = self._new_win32_menu(anchor, min_width=190)
        for name, icon, target_uri in roots:
            is_cur = self.current_uri.rstrip("/") == target_uri.rstrip("/")
            pop.add_item(
                name,
                lambda u=target_uri: self.navigate(u),
                icon_name=icon,
                bold=is_cur,
            )
        anchor.add_css_class("menu-open")
        if isinstance(anchor, Gtk.Button):
            anchor.set_label("▾")

        def _on_closed(_p: Gtk.Popover) -> None:
            anchor.remove_css_class("menu-open")
            if isinstance(anchor, Gtk.Button):
                anchor.set_label("▸")

        pop.connect("closed", _on_closed)
        pop.popup_at()

    def _show_crumb_dropdown(
        self,
        anchor: Gtk.Widget,
        local_path: str | None,
        uri: str,
        *,
        active_uri: str | None = None,
    ) -> None:
        items: list[tuple[str, str, str]] = []
        if uri == fs.COMPUTER_URI:
            hard, rem = fs.list_computer_drives(self.i18n.t("place.root"))
            for d in hard + rem:
                items.append((d.name, d.icon_name, d.uri))
        elif local_path:
            for name, sub_uri in fs.list_subdirectories(local_path, limit=24, show_hidden=self.show_hidden):
                items.append((name, "folder", sub_uri))
        if not items:
            return

        pop = self._new_win32_menu(anchor, min_width=190)
        for name, icon, target_uri in items:
            is_active = bool(active_uri and target_uri.rstrip("/") == active_uri.rstrip("/"))
            pop.add_item(
                name,
                lambda u=target_uri: self.navigate(u),
                icon_name=icon,
                bold=is_active,
            )
        anchor.add_css_class("menu-open")
        if isinstance(anchor, Gtk.Button):
            anchor.set_label("▾")

        def _on_crumb_closed(_p: Gtk.Popover) -> None:
            anchor.remove_css_class("menu-open")
            if isinstance(anchor, Gtk.Button):
                anchor.set_label("▸")

        pop.connect("closed", _on_crumb_closed)
        pop.popup_at()

    def _on_addr_blank_click(self, _gesture, _n_press, x, _y) -> None:
        # Activate path entry when clicking empty area right of breadcrumbs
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

    def _on_path_entry_key(self, _ctrl, keyval, _keycode, _state) -> bool:
        if keyval == Gdk.KEY_Escape:
            self.addr_stack.set_visible_child_name("crumbs")
            return True
        return False

    # ------------------------------------------------------------------
    # SEARCH, FILTER & SORT
    # ------------------------------------------------------------------

    def _on_search_changed(self, entry: Gtk.Entry) -> None:
        raw = entry.get_text()
        q = raw.strip().lower()
        self.search_query = q
        has_text = bool(raw)
        self.btn_search_icon.set_child(
            make_color_icon("aero7-search-clear" if has_text else "aero7-search-lens", 16, "aero7-bar-icon")
        )
        self.btn_search_icon.set_tooltip_text(self.i18n.t("tip.clear_search") if has_text else "")
        if self.current_uri != fs.COMPUTER_URI:
            self._apply_filter_and_sort()
            self._render_file_view()
            self._update_details_pane()

    def _on_search_entry_key(self, _ctrl, keyval: int, _keycode: int, _state: Gdk.ModifierType) -> bool:
        if keyval == Gdk.KEY_Escape and self.search_entry.get_text():
            self.search_entry.set_text("")
            return True
        return False

    def _on_search_icon_clicked(self, _btn) -> None:
        if self.search_entry.get_text():
            self.search_entry.set_text("")
        else:
            self.search_entry.grab_focus()

    def _apply_filter_and_sort(self) -> None:
        q = self.search_query
        items = [e for e in self.entries if not q or q in e.display_name.lower()]

        def sort_key(e: fs.FileEntry):
            dir_rank = 0 if e.is_dir else 1
            if self.sort_by == "mtime":
                val = e.mtime
            elif self.sort_by == "size":
                val = e.size
            elif self.sort_by == "type":
                val = self.i18n.t(e.type_key).lower()
            else:
                val = e.display_name.lower()
            return (dir_rank, val)

        items.sort(key=lambda e: sort_key(e)[1], reverse=not self.sort_asc)
        # Always keep folders grouped before files (Windows Explorer classic behavior)
        folders = [e for e in items if e.is_dir]
        files = [e for e in items if not e.is_dir]
        self.filtered_entries = folders + files

    # ------------------------------------------------------------------
    # MAIN CONTENT RENDERERS (ICON / TILES / DETAILS / COMPUTER DRIVES)
    # ------------------------------------------------------------------

    def _entry_label(self, entry: fs.FileEntry) -> str:
        return fs.format_display_label(entry, hide_extensions=self.hide_extensions)

    def _make_collapsible_section_header(
        self,
        title_str: str,
        expanded: bool,
        on_toggle: Callable[[], None],
    ) -> Gtk.Box:
        hdr = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=4)
        hdr.add_css_class("aero7-section-header")

        btn = Gtk.Button()
        btn.add_css_class("aero7-section-toggle")
        btn.set_focus_on_click(False)
        inner = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=5)
        arrow = Gtk.Label(label="◢" if expanded else "▷")
        arrow.add_css_class("aero7-section-arrow")
        inner.append(arrow)
        lbl = Gtk.Label(label=title_str, xalign=0.0)
        lbl.add_css_class("aero7-section-title")
        inner.append(lbl)
        btn.set_child(inner)
        btn.connect("clicked", lambda _b: on_toggle())
        hdr.append(btn)

        rule = Gtk.Box()
        rule.add_css_class("aero7-section-rule")
        rule.set_hexpand(True)
        rule.set_valign(Gtk.Align.CENTER)
        hdr.append(rule)
        return hdr

    def _render_computer_view(self) -> None:
        self._grid_thumb_gen = self.thumbnailer.begin_generation("grid")
        self._entry_by_widget.clear()
        self._widget_by_uri.clear()
        self._active_flow = None
        self._active_listbox = None
        self._active_group_flows = []
        self._active_group_lists = []
        self._drive_cards = []
        self.content_scroll.set_policy(Gtk.PolicyType.AUTOMATIC, Gtk.PolicyType.AUTOMATIC)

        t = self.i18n.t
        hard, rem = fs.list_computer_drives(t("place.root"))

        page = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=12)
        page.add_css_class("aero7-computer-page")

        def toggle_comp_group(gkey: str) -> None:
            self._computer_group_expanded[gkey] = not self._computer_group_expanded.get(gkey, True)
            self._render_computer_view()

        def add_section(gkey: str, title_str: str, drives: list[fs.DriveEntry]) -> None:
            if not drives:
                return
            expanded = self._computer_group_expanded.get(gkey, True)
            page.append(
                self._make_collapsible_section_header(
                    title_str,
                    expanded,
                    lambda k=gkey: toggle_comp_group(k),
                )
            )
            if not expanded:
                return

            flow = Gtk.FlowBox()
            flow.set_selection_mode(Gtk.SelectionMode.NONE)
            flow.set_column_spacing(12)
            flow.set_row_spacing(8)
            flow.set_halign(Gtk.Align.START)
            flow.set_margin_start(14)

            for drv in drives:
                card = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=10)
                card.add_css_class("aero7-drive-tile")
                if self.single_click_open:
                    card.add_css_class("single-click-open")
                if self.selected_drive is not None and self.selected_drive.uri == drv.uri:
                    card.add_css_class("selected")
                ico = make_color_icon(drv.icon_name, 48, "aero7-file-icon")
                ico.set_valign(Gtk.Align.CENTER)
                card.append(ico)

                info_col = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=2)
                info_col.set_valign(Gtk.Align.CENTER)
                name_lbl = Gtk.Label(label=drv.name, xalign=0.0)
                name_lbl.add_css_class("aero7-file-label")
                name_lbl.set_ellipsize(Pango.EllipsizeMode.END)
                name_lbl.set_max_width_chars(26)
                info_col.append(name_lbl)

                pbar = Gtk.ProgressBar()
                pbar.add_css_class("aero7-drive-bar")
                pbar.set_size_request(150, 15)
                pbar.set_halign(Gtk.Align.START)
                frac = drv.used_fraction
                if frac >= 0.90:
                    pbar.add_css_class("critical")
                pbar.set_fraction(frac)
                info_col.append(pbar)

                space_lbl = Gtk.Label(
                    label=t("computer.free_of", free=fs.format_size(drv.free_bytes), total=fs.format_size(drv.total_bytes)),
                    xalign=0.0,
                )
                space_lbl.add_css_class("aero7-file-sublabel")
                info_col.append(space_lbl)

                card.append(info_col)

                click = Gtk.GestureClick()
                click.set_button(1)
                click.connect("pressed", self._on_drive_tile_click, drv, card)
                card.add_controller(click)
                self._drive_cards.append((drv, card))
                flow.append(card)
            page.append(flow)

        add_section("hard", t("computer.hard_drives", n=len(hard)), hard)
        add_section("removable", t("computer.removable", n=len(rem)), rem)
        self.content_scroll.set_child(page)

    def _on_drive_tile_click(self, _gesture, n_press, _x, _y, drv: fs.DriveEntry, card: Gtk.Widget) -> None:
        self.selected_drive = drv
        for _d, w in self._drive_cards:
            if w is card:
                w.add_css_class("selected")
            else:
                w.remove_css_class("selected")
        self._update_details_pane()
        if (self.single_click_open and n_press == 1) or n_press == 2:
            self.navigate(drv.uri)

    def _partition_entries_into_groups(self, entries: list[fs.FileEntry]) -> list[tuple[str, str, list[fs.FileEntry]]]:
        t = self.i18n.t
        buckets: dict[str, tuple[str, list[fs.FileEntry]]] = {}

        def add_bucket(key: str, label: str, entry: fs.FileEntry) -> None:
            if key not in buckets:
                buckets[key] = (label, [])
            buckets[key][1].append(entry)

        for e in entries:
            if self.group_by == "type":
                lbl = t(e.type_key)
                add_bucket(f"type:{e.type_key}", lbl, e)
            elif self.group_by == "mtime":
                if e.mtime > 0:
                    ym = fs.format_mtime(e.mtime)[:7]
                    add_bucket(f"mtime:{ym}", ym, e)
                else:
                    add_bucket("mtime:other", t("group.other"), e)
            elif self.group_by == "size":
                if e.is_dir:
                    add_bucket("size:0_dir", t("group.folders"), e)
                elif e.size <= 0:
                    add_bucket("size:1_empty", t("group.size_empty"), e)
                elif e.size < 10 * 1024:
                    add_bucket("size:2_tiny", t("group.size_tiny"), e)
                elif e.size < 100 * 1024:
                    add_bucket("size:3_small", t("group.size_small"), e)
                elif e.size < 1024 * 1024:
                    add_bucket("size:4_medium", t("group.size_medium"), e)
                elif e.size < 16 * 1024 * 1024:
                    add_bucket("size:5_large", t("group.size_large"), e)
                else:
                    add_bucket("size:6_huge", t("group.size_huge"), e)
            else:
                # group_by == "name"
                if e.is_dir:
                    add_bucket("name:0_dir", t("group.folders"), e)
                else:
                    ch = (e.display_name[:1] or "").upper()
                    if "0" <= ch <= "9":
                        add_bucket("name:1_09", "0 - 9", e)
                    elif "A" <= ch <= "H":
                        add_bucket("name:2_ah", "A - H", e)
                    elif "I" <= ch <= "P":
                        add_bucket("name:3_ip", "I - P", e)
                    elif "Q" <= ch <= "Z":
                        add_bucket("name:4_qz", "Q - Z", e)
                    else:
                        add_bucket("name:5_other", t("group.other"), e)

        keys = sorted(buckets.keys(), reverse=(self.group_by == "mtime"))
        return [(k, buckets[k][0], buckets[k][1]) for k in keys]

    def _render_file_view(self) -> None:
        self._grid_thumb_gen = self.thumbnailer.begin_generation("grid")
        self._entry_by_widget.clear()
        self._widget_by_uri.clear()
        self._active_flow = None
        self._active_listbox = None
        self._active_group_flows = []
        self._active_group_lists = []
        self.selected_entries = []

        if self.view_mode == "list" and self.group_by == "none":
            self.content_scroll.set_policy(Gtk.PolicyType.AUTOMATIC, Gtk.PolicyType.NEVER)
        else:
            self.content_scroll.set_policy(Gtk.PolicyType.AUTOMATIC, Gtk.PolicyType.AUTOMATIC)

        if not self.filtered_entries:
            msg_key = "empty.folder"
            if self.search_query:
                msg_key = "empty.search"
            elif self.current_uri == fs.TRASH_URI:
                msg_key = "empty.trash"
            elif self.current_uri == fs.NETWORK_URI:
                msg_key = "empty.network"
            empty = Gtk.Label(label=self.i18n.t(msg_key))
            empty.add_css_class("aero7-empty-label")
            empty.set_valign(Gtk.Align.START)
            empty.set_halign(Gtk.Align.CENTER)
            self.content_scroll.set_child(empty)
            return

        if self.group_by != "none":
            self._render_grouped_view()
            return

        if self.view_mode == "details":
            self._render_details_view()
        elif self.view_mode == "content":
            self._render_content_view()
        elif self.view_mode == "list":
            self._render_list_view()
        else:
            self._render_flow_view()

    def _render_grouped_view(self) -> None:
        page = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=10)
        page.add_css_class("aero7-grouped-page")
        groups = self._partition_entries_into_groups(self.filtered_entries)

        def toggle_group(gkey: str) -> None:
            if gkey in self._group_collapsed:
                self._group_collapsed.remove(gkey)
            else:
                self._group_collapsed.add(gkey)
            self._render_file_view()

        for gkey, glabel, gentries in groups:
            expanded = gkey not in self._group_collapsed
            page.append(
                self._make_collapsible_section_header(
                    f"{glabel} ({len(gentries)})",
                    expanded,
                    lambda k=gkey: toggle_group(k),
                )
            )
            if not expanded:
                continue
            if self.view_mode == "details":
                sub = self._build_details_widget(gentries, grouped=True)
                page.append(sub)
            elif self.view_mode == "content":
                lb = self._build_content_listbox(gentries, grouped=True)
                page.append(lb)
            else:
                flow = self._build_flow_widget(gentries, grouped=True)
                page.append(flow)

        self.content_scroll.set_child(page)

    def _build_flow_widget(self, entries: list[fs.FileEntry], *, grouped: bool = False) -> Gtk.FlowBox:
        icon_px = dict((m[0], m[1]) for m in VIEW_MODES).get(self.view_mode, 96)
        is_tiles = self.view_mode == "tiles"
        is_small = self.view_mode == "small"
        is_list = self.view_mode == "list"

        flow = Gtk.FlowBox()
        flow.add_css_class("aero7-icon-flow")
        if self.single_click_open:
            flow.add_css_class("single-click-open")
        if is_list:
            flow.add_css_class("aero7-list-flow")
            if not grouped:
                flow.set_orientation(Gtk.Orientation.VERTICAL)
                flow.set_vexpand(True)
                flow.set_halign(Gtk.Align.START)
                flow.set_valign(Gtk.Align.FILL)
            else:
                flow.set_valign(Gtk.Align.START)
        else:
            flow.set_valign(Gtk.Align.START)

        flow.set_selection_mode(Gtk.SelectionMode.MULTIPLE)
        flow.set_activate_on_single_click(self.single_click_open)
        flow.set_homogeneous(True)
        if is_list or is_small:
            flow.set_row_spacing(2)
            flow.set_column_spacing(10)
            flow.set_min_children_per_line(1)
            flow.set_max_children_per_line(40 if is_list else 18)
        elif is_tiles:
            flow.set_row_spacing(6)
            flow.set_column_spacing(10)
            flow.set_min_children_per_line(1)
            flow.set_max_children_per_line(12)
        else:
            flow.set_row_spacing(12 if icon_px >= 96 else 8)
            flow.set_column_spacing(14 if icon_px >= 96 else 10)
            flow.set_min_children_per_line(1)
            flow.set_max_children_per_line(4 if icon_px >= 256 else 16)

        for entry in entries:
            disp = self._entry_label(entry)
            if is_list or is_small:
                item = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=6)
                item.set_size_request(192 if is_list else 166, 22)
                item.set_valign(Gtk.Align.CENTER)
                ico = make_color_icon(entry.icon_name, 16, "aero7-file-icon")
                ico.set_valign(Gtk.Align.CENTER)
                item.append(ico)
                lbl = Gtk.Label(label=disp, xalign=0.0)
                lbl.add_css_class("aero7-file-label")
                lbl.set_valign(Gtk.Align.CENTER)
                lbl.set_ellipsize(Pango.EllipsizeMode.END)
                lbl.set_max_width_chars(24 if is_list else 20)
                item.append(lbl)
            elif is_tiles:
                item = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=10)
                item.set_size_request(234, 54)
                vis = self._make_entry_visual(entry, icon_px, scope="grid", generation=self._grid_thumb_gen)
                vis.set_valign(Gtk.Align.CENTER)
                item.append(vis)
                col = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=1)
                col.set_valign(Gtk.Align.CENTER)
                lbl = Gtk.Label(label=disp, xalign=0.0)
                lbl.add_css_class("aero7-file-label")
                lbl.set_ellipsize(Pango.EllipsizeMode.END)
                lbl.set_max_width_chars(22)
                col.append(lbl)
                tlbl = Gtk.Label(label=self.i18n.t(entry.type_key), xalign=0.0)
                tlbl.add_css_class("aero7-file-sublabel")
                tlbl.set_ellipsize(Pango.EllipsizeMode.END)
                col.append(tlbl)
                if not entry.is_dir:
                    slbl = Gtk.Label(label=fs.format_size(entry.size), xalign=0.0)
                    slbl.add_css_class("aero7-file-sublabel")
                    slbl.set_ellipsize(Pango.EllipsizeMode.END)
                    col.append(slbl)
                item.append(col)
            else:
                cell_w = 276 if icon_px >= 256 else (112 if icon_px >= 96 else 86)
                item = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=5 if icon_px >= 96 else 4)
                item.set_size_request(cell_w, -1)
                item.set_halign(Gtk.Align.CENTER)
                vis = self._make_entry_visual(entry, icon_px, scope="grid", generation=self._grid_thumb_gen)
                vis.set_halign(Gtk.Align.CENTER)
                item.append(vis)

                lbl = Gtk.Label(label=disp)
                lbl.add_css_class("aero7-file-label")
                lbl.set_justify(Gtk.Justification.CENTER)
                lbl.set_wrap(True)
                lbl.set_wrap_mode(Pango.WrapMode.WORD_CHAR)
                lbl.set_lines(2)
                lbl.set_ellipsize(Pango.EllipsizeMode.END)
                lbl.set_max_width_chars(26 if icon_px >= 256 else (14 if icon_px >= 96 else 12))
                item.append(lbl)

            child = Gtk.FlowBoxChild()
            child.set_child(item)
            self._entry_by_widget[child] = entry
            self._widget_by_uri[entry.uri] = child

            rc = Gtk.GestureClick()
            rc.set_button(3)
            rc.connect("pressed", self._on_item_right_click, entry, flow, child)
            child.add_controller(rc)

            flow.append(child)

        flow.connect("selected-children-changed", self._on_flow_selection_changed)
        flow.connect("child-activated", self._on_flow_activated)
        if grouped:
            self._active_group_flows.append(flow)
        else:
            self._active_flow = flow
        return flow

    def _render_flow_view(self) -> None:
        flow = self._build_flow_widget(self.filtered_entries, grouped=False)
        self.content_scroll.set_child(flow)

    def _render_list_view(self) -> None:
        flow = self._build_flow_widget(self.filtered_entries, grouped=False)
        self.content_scroll.set_child(flow)

    def _build_content_listbox(self, entries: list[fs.FileEntry], *, grouped: bool = False) -> Gtk.ListBox:
        t = self.i18n.t
        lb = Gtk.ListBox()
        lb.add_css_class("aero7-content-list")
        if self.single_click_open:
            lb.add_css_class("single-click-open")
        lb.set_selection_mode(Gtk.SelectionMode.MULTIPLE)
        lb.set_activate_on_single_click(self.single_click_open)

        for entry in entries:
            row_box = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=12)
            row_box.add_css_class("aero7-content-row")
            row_box.set_valign(Gtk.Align.CENTER)

            vis = self._make_entry_visual(entry, 32, scope="grid", generation=self._grid_thumb_gen)
            vis.set_valign(Gtk.Align.CENTER)
            row_box.append(vis)

            left_col = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=2)
            left_col.set_hexpand(True)
            left_col.set_valign(Gtk.Align.CENTER)
            nlbl = Gtk.Label(label=self._entry_label(entry), xalign=0.0)
            nlbl.add_css_class("aero7-file-label")
            nlbl.set_ellipsize(Pango.EllipsizeMode.END)
            left_col.append(nlbl)

            type_row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=4)
            tk = Gtk.Label(label=t("details.type_lbl"), xalign=0.0)
            tk.add_css_class("aero7-content-key")
            tv = Gtk.Label(label=t(entry.type_key), xalign=0.0)
            tv.add_css_class("aero7-file-sublabel")
            tv.set_ellipsize(Pango.EllipsizeMode.END)
            type_row.append(tk)
            type_row.append(tv)
            left_col.append(type_row)
            row_box.append(left_col)

            right_col = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=2)
            right_col.set_size_request(230, -1)
            right_col.set_valign(Gtk.Align.CENTER)

            mod_row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=4)
            mk = Gtk.Label(label=t("details.mod_lbl"), xalign=0.0)
            mk.add_css_class("aero7-content-key")
            mv = Gtk.Label(label=fs.format_mtime(entry.mtime) or "—", xalign=0.0)
            mv.add_css_class("aero7-content-val")
            mv.set_ellipsize(Pango.EllipsizeMode.END)
            mod_row.append(mk)
            mod_row.append(mv)
            right_col.append(mod_row)

            if not entry.is_dir:
                sz_row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=4)
                sk = Gtk.Label(label=t("details.size_lbl"), xalign=0.0)
                sk.add_css_class("aero7-content-key")
                sv = Gtk.Label(label=fs.format_size(entry.size), xalign=0.0)
                sv.add_css_class("aero7-content-val")
                sz_row.append(sk)
                sz_row.append(sv)
                right_col.append(sz_row)
            row_box.append(right_col)

            row = Gtk.ListBoxRow()
            row.set_child(row_box)
            self._entry_by_widget[row] = entry
            self._widget_by_uri[entry.uri] = row

            rc = Gtk.GestureClick()
            rc.set_button(3)
            rc.connect("pressed", self._on_details_right_click, entry, lb, row)
            row.add_controller(rc)

            lb.append(row)

        lb.connect("selected-rows-changed", self._on_details_selection_changed)
        lb.connect("row-activated", self._on_details_activated)
        if grouped:
            self._active_group_lists.append(lb)
        else:
            self._active_listbox = lb
        return lb

    def _render_content_view(self) -> None:
        lb = self._build_content_listbox(self.filtered_entries, grouped=False)
        self.content_scroll.set_child(lb)

    def _make_thumb_frame(
        self,
        tex: Gdk.Texture,
        target_px: int,
        *,
        is_video: bool = False,
        expand_v: bool = False,
        icon_name: str | None = None,
    ) -> Gtk.Widget:
        pic = Gtk.Picture.new_for_paintable(tex)
        pic.set_can_shrink(True)
        if hasattr(pic, "set_content_fit"):
            pic.set_content_fit(Gtk.ContentFit.CONTAIN)
        if expand_v:
            pic.set_vexpand(True)
            pic.set_size_request(min(target_px, 180), min(target_px, 160))
        else:
            pic.set_size_request(target_px, target_px)

        frame = Gtk.Box()
        frame.add_css_class("aero7-thumb-frame")
        if is_video:
            frame.add_css_class("aero7-video-thumb")
        frame.set_halign(Gtk.Align.CENTER)
        frame.set_valign(Gtk.Align.CENTER)
        if expand_v:
            frame.set_vexpand(True)

        if is_video and target_px >= 48:
            ov = Gtk.Overlay()
            ov.set_child(pic)
            badge = Gtk.Label(label="▶")
            badge.add_css_class("aero7-video-badge")
            badge.set_halign(Gtk.Align.END)
            badge.set_valign(Gtk.Align.END)
            badge.set_can_target(False)
            ov.add_overlay(badge)
            frame.append(ov)
        elif (not is_video) and self.show_file_icon_on_thumb and icon_name and target_px >= 48 and not expand_v:
            ov = Gtk.Overlay()
            ov.set_child(pic)
            badge_ico = make_color_icon(icon_name, 16, "aero7-thumb-type-badge")
            badge_ico.set_halign(Gtk.Align.END)
            badge_ico.set_valign(Gtk.Align.END)
            badge_ico.set_can_target(False)
            ov.add_overlay(badge_ico)
            frame.append(ov)
        else:
            frame.append(pic)
        return frame

    def _make_entry_visual(
        self,
        entry: fs.FileEntry,
        icon_px: int,
        *,
        scope: str = "grid",
        generation: int | None = None,
    ) -> Gtk.Widget:
        if (
            icon_px >= 32
            and not entry.is_dir
            and entry.path
            and classify_media_kind(entry.path, entry.content_type) is not None
        ):
            is_vid = is_video_file(entry.path, entry.content_type)
            cached_tex = self.thumbnailer.lookup_memory(entry.path, entry.mtime, icon_px)
            if cached_tex is not None:
                return self._make_thumb_frame(cached_tex, icon_px, is_video=is_vid, icon_name=entry.icon_name)

            stack = Gtk.Stack()
            stack.set_transition_type(Gtk.StackTransitionType.CROSSFADE)
            stack.set_transition_duration(120)
            stack.set_size_request(icon_px, icon_px)
            stack.set_halign(Gtk.Align.CENTER)
            stack.set_valign(Gtk.Align.CENTER)
            placeholder = make_color_icon(entry.icon_name, icon_px, "aero7-file-icon")
            stack.add_named(placeholder, "icon")
            stack.set_visible_child_name("icon")

            def _on_thumb_ready(tex: Gdk.Texture | None) -> None:
                if tex is None:
                    return
                try:
                    if stack.get_root() is None:
                        return
                    if stack.get_child_by_name("thumb") is not None:
                        return
                    frame = self._make_thumb_frame(tex, icon_px, is_video=is_vid, icon_name=entry.icon_name)
                    stack.add_named(frame, "thumb")
                    stack.set_visible_child_name("thumb")
                except Exception:
                    pass

            self.thumbnailer.request_async(
                entry.path,
                entry.mtime,
                icon_px,
                _on_thumb_ready,
                file_size=entry.size,
                content_type=entry.content_type,
                scope=scope,
                generation=generation,
            )
            return stack
        return make_color_icon(entry.icon_name, icon_px, "aero7-file-icon")

    def _build_details_widget(self, entries: list[fs.FileEntry], *, grouped: bool = False) -> Gtk.Box:
        t = self.i18n.t
        wrapper = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=0)

        all_col_defs = {
            "name": (t("col.name"), True),
            "mtime": (t("col.modified"), False),
            "type": (t("col.type"), False),
            "size": (t("col.size"), False),
            "perms": (t("col.perms"), False),
        }
        active_cols = [c for c in self.visible_cols if c in all_col_defs]
        if "name" not in active_cols:
            active_cols.insert(0, "name")

        col_cells: dict[str, list[Gtk.Widget]] = {k: [] for k in active_cols}

        # 3D silver-gray Win7 Column Headers with live resize handles + right-click column chooser
        hdr = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=0)
        hdr.add_css_class("aero7-details-header")
        hdr_rc = Gtk.GestureClick()
        hdr_rc.set_button(3)
        hdr_rc.connect("pressed", lambda g, _n, x, y: (g.set_state(Gtk.EventSequenceState.CLAIMED), self._show_columns_menu(hdr, x, y)))
        hdr.add_controller(hdr_rc)

        for idx, key in enumerate(active_cols):
            label, expand = all_col_defs[key]
            width = self.col_widths.get(key, 140)
            arrow = (" ▲" if self.sort_asc else " ▼") if self.sort_by == key else ""
            btn = Gtk.Button(label=f"{label}{arrow}")
            btn.add_css_class("aero7-col-btn")
            btn.add_css_class(f"col-{key}")
            btn.set_focus_on_click(False)
            if self.sort_by == key:
                btn.add_css_class("sorted")
            hdr_lbl = btn.get_child()
            if hdr_lbl is not None:
                hdr_lbl.set_xalign(0.0 if key != "size" else 1.0)
                hdr_lbl.set_valign(Gtk.Align.CENTER)
            btn.set_size_request(width, -1)
            btn.set_hexpand(expand and len(active_cols) == 1)
            btn.set_halign(Gtk.Align.FILL)
            if key in ("name", "mtime", "type", "size"):
                btn.connect("clicked", lambda _b, k=key: self._toggle_sort(k))
            col_cells[key].append(btn)
            hdr.append(btn)

            # Live column-width drag handle
            resizer = Gtk.Box()
            resizer.add_css_class("aero7-col-resizer")
            resizer.set_size_request(5, -1)
            resizer.set_cursor_from_name("col-resize")
            drag = Gtk.GestureDrag()
            drag.set_button(1)
            start_w_ref = [width]

            def _on_col_drag_begin(_g, _x, _y, k=key, b=btn, ref=start_w_ref) -> None:
                cur = b.get_width()
                ref[0] = cur if cur > 0 else self.col_widths.get(k, 140)

            def _on_col_drag_update(_g, ox, _oy, k=key, ref=start_w_ref) -> None:
                nw = max(64, min(620, int(round(ref[0] + ox))))
                if nw != self.col_widths.get(k):
                    self.col_widths[k] = nw
                    for w in col_cells[k]:
                        w.set_size_request(nw, -1)

            drag.connect("drag-begin", _on_col_drag_begin)
            drag.connect("drag-update", _on_col_drag_update)
            resizer.add_controller(drag)
            hdr.append(resizer)

        hdr_tail = Gtk.Box()
        hdr_tail.set_hexpand(True)
        hdr.append(hdr_tail)
        wrapper.append(hdr)

        lb = Gtk.ListBox()
        lb.add_css_class("aero7-details-list")
        if self.single_click_open:
            lb.add_css_class("single-click-open")
        lb.set_selection_mode(Gtk.SelectionMode.MULTIPLE)
        lb.set_activate_on_single_click(self.single_click_open)

        for entry in entries:
            row_box = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=0)
            row_box.set_valign(Gtk.Align.FILL)

            for key in active_cols:
                width = self.col_widths.get(key, 140)
                is_sorted_col = (self.sort_by == key)
                if key == "name":
                    name_cell = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=6)
                    name_cell.add_css_class("aero7-details-name-cell")
                    if is_sorted_col:
                        name_cell.add_css_class("sorted-col")
                    name_cell.set_size_request(width, -1)
                    name_cell.set_valign(Gtk.Align.FILL)
                    eico = make_color_icon(entry.icon_name, 16, "aero7-nav-icon")
                    eico.set_valign(Gtk.Align.CENTER)
                    name_cell.append(eico)
                    nlbl = Gtk.Label(label=self._entry_label(entry), xalign=0.0)
                    nlbl.add_css_class("aero7-file-label")
                    nlbl.set_valign(Gtk.Align.CENTER)
                    nlbl.set_ellipsize(Pango.EllipsizeMode.END)
                    name_cell.append(nlbl)
                    col_cells[key].append(name_cell)
                    row_box.append(name_cell)
                elif key == "mtime":
                    mlbl = Gtk.Label(label=fs.format_mtime(entry.mtime), xalign=0.0)
                    mlbl.add_css_class("aero7-file-sublabel")
                    mlbl.add_css_class("aero7-details-cell")
                    if is_sorted_col:
                        mlbl.add_css_class("sorted-col")
                    mlbl.set_valign(Gtk.Align.FILL)
                    mlbl.set_size_request(width, -1)
                    mlbl.set_ellipsize(Pango.EllipsizeMode.END)
                    col_cells[key].append(mlbl)
                    row_box.append(mlbl)
                elif key == "type":
                    tlbl = Gtk.Label(label=t(entry.type_key), xalign=0.0)
                    tlbl.add_css_class("aero7-file-sublabel")
                    tlbl.add_css_class("aero7-details-cell")
                    if is_sorted_col:
                        tlbl.add_css_class("sorted-col")
                    tlbl.set_valign(Gtk.Align.FILL)
                    tlbl.set_size_request(width, -1)
                    tlbl.set_ellipsize(Pango.EllipsizeMode.END)
                    col_cells[key].append(tlbl)
                    row_box.append(tlbl)
                elif key == "size":
                    sz_txt = "" if entry.is_dir else fs.format_size(entry.size)
                    slbl = Gtk.Label(label=sz_txt, xalign=1.0)
                    slbl.add_css_class("aero7-file-sublabel")
                    slbl.add_css_class("aero7-details-cell-size")
                    if is_sorted_col:
                        slbl.add_css_class("sorted-col")
                    slbl.set_valign(Gtk.Align.FILL)
                    slbl.set_size_request(width, -1)
                    slbl.set_ellipsize(Pango.EllipsizeMode.END)
                    col_cells[key].append(slbl)
                    row_box.append(slbl)
                elif key == "perms":
                    perm_str = ""
                    if entry.path:
                        try:
                            perm_str = stat.filemode(os.lstat(entry.path).st_mode)[1:]
                        except OSError:
                            perm_str = ""
                    plbl = Gtk.Label(label=perm_str, xalign=0.0)
                    plbl.add_css_class("aero7-file-sublabel")
                    plbl.add_css_class("aero7-details-cell")
                    plbl.set_valign(Gtk.Align.FILL)
                    plbl.set_size_request(width, -1)
                    plbl.set_ellipsize(Pango.EllipsizeMode.END)
                    col_cells[key].append(plbl)
                    row_box.append(plbl)

                spacer = Gtk.Box()
                spacer.set_size_request(5, -1)
                row_box.append(spacer)

            row_tail = Gtk.Box()
            row_tail.set_hexpand(True)
            row_box.append(row_tail)

            row = Gtk.ListBoxRow()
            row.set_child(row_box)
            self._entry_by_widget[row] = entry
            self._widget_by_uri[entry.uri] = row

            rc = Gtk.GestureClick()
            rc.set_button(3)
            rc.connect("pressed", self._on_details_right_click, entry, lb, row)
            row.add_controller(rc)

            lb.append(row)

        lb.connect("selected-rows-changed", self._on_details_selection_changed)
        lb.connect("row-activated", self._on_details_activated)
        if grouped:
            self._active_group_lists.append(lb)
        else:
            self._active_listbox = lb
        wrapper.append(lb)
        return wrapper

    def _render_details_view(self) -> None:
        wrapper = self._build_details_widget(self.filtered_entries, grouped=False)
        self.content_scroll.set_child(wrapper)

    def _show_columns_menu(self, anchor: Gtk.Widget, x: float, y: float) -> None:
        t = self.i18n.t
        pop = self._new_win32_menu(anchor, min_width=190)
        pop.add_item(t("col.name"), None, checked=True, sensitive=False)
        for col_key, i18n_key in (
            ("mtime", "col.modified"),
            ("type", "col.type"),
            ("size", "col.size"),
            ("perms", "col.perms"),
        ):
            shown = col_key in self.visible_cols

            def _toggle_col(k: str = col_key) -> None:
                if k in self.visible_cols:
                    self.visible_cols = [c for c in self.visible_cols if c != k]
                else:
                    order = ["name", "mtime", "type", "size", "perms"]
                    cur = set(self.visible_cols) | {k}
                    self.visible_cols = [c for c in order if c in cur]
                if self.view_mode == "details" and self.current_uri != fs.COMPUTER_URI:
                    self._render_file_view()

            pop.add_item(t(i18n_key), _toggle_col, checked=shown)
        pop.add_separator()
        pop.add_item(t("cmd.size_col_fit"), self._reset_column_widths)
        pop.popup_at(x, y)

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
        prev_uris = [e.uri for e in self.selected_entries]
        self._apply_filter_and_sort()
        self._render_file_view()
        if prev_uris:
            self._restore_selection_uris(prev_uris)
        self._update_details_pane()
        self._update_preview_pane()

    # ------------------------------------------------------------------
    # RUBBER-BAND MARQUEE SELECTION (CAIRO OVERLAY)
    # ------------------------------------------------------------------

    def _on_marquee_begin(self, _gesture, x: float, y: float) -> None:
        if self.current_uri == fs.COMPUTER_URI or self.view_mode in ("details", "content") or self.group_by != "none":
            return
        flow = getattr(self, "_active_flow", None)
        if not isinstance(flow, Gtk.FlowBox):
            return
        # Only start rubber-band marquee when clicking on empty space (not directly on an icon)
        adj_v = self.content_scroll.get_vadjustment().get_value()
        adj_h = self.content_scroll.get_hadjustment().get_value()
        child = flow.get_child_at_pos(int(x + adj_h), int(y + adj_v))
        if child is not None:
            return
        self._drag_active = True
        self._drag_start = (x, y)
        self._drag_cur = (x, y)
        flow.unselect_all()
        self.marquee_area.queue_draw()

    def _on_marquee_update(self, _gesture, offset_x: float, offset_y: float) -> None:
        if not self._drag_active:
            return
        sx, sy = self._drag_start
        cx, cy = sx + offset_x, sy + offset_y
        self._drag_cur = (cx, cy)
        self.marquee_area.queue_draw()

        flow = getattr(self, "_active_flow", None)
        if not isinstance(flow, Gtk.FlowBox):
            return
        adj_v = self.content_scroll.get_vadjustment().get_value()
        adj_h = self.content_scroll.get_hadjustment().get_value()
        rx1, rx2 = min(sx, cx) + adj_h, max(sx, cx) + adj_h
        ry1, ry2 = min(sy, cy) + adj_v, max(sy, cy) + adj_v

        child = flow.get_first_child()
        while child is not None:
            alloc = child.get_allocation()
            cx1, cy1 = alloc.x, alloc.y
            cx2, cy2 = cx1 + alloc.width, cy1 + alloc.height
            hit = not (cx2 < rx1 or cx1 > rx2 or cy2 < ry1 or cy1 > ry2)
            if hit:
                flow.select_child(child)
            else:
                flow.unselect_child(child)
            child = child.get_next_sibling()

    def _on_marquee_end(self, *_args) -> None:
        if self._drag_active:
            self._drag_active = False
            self.marquee_area.queue_draw()

    def _draw_marquee(self, _area, cr, _w, _h) -> None:
        if not self._drag_active:
            return
        sx, sy = self._drag_start
        cx, cy = self._drag_cur
        x, y = min(sx, cx), min(sy, cy)
        w, h = abs(cx - sx), abs(cy - sy)
        if w < 3 or h < 3:
            return
        cr.set_source_rgba(0.20, 0.60, 1.0, 0.24)
        cr.rectangle(x, y, w, h)
        cr.fill()
        cr.set_source_rgba(0.16, 0.52, 0.90, 0.88)
        cr.set_line_width(1.0)
        cr.rectangle(x + 0.5, y + 0.5, w - 1.0, h - 1.0)
        cr.stroke()

    # ------------------------------------------------------------------
    # SELECTION, DETAILS PANE & PREVIEW PANE
    # ------------------------------------------------------------------

    def _on_flow_selection_changed(self, flow: Gtk.FlowBox) -> None:
        if self._active_group_flows:
            sel: list[fs.FileEntry] = []
            for gf in self._active_group_flows:
                for c in gf.get_selected_children():
                    if c in self._entry_by_widget:
                        sel.append(self._entry_by_widget[c])
            self.selected_entries = sel
        else:
            self.selected_entries = [
                self._entry_by_widget[c] for c in flow.get_selected_children() if c in self._entry_by_widget
            ]
        self._rebuild_command_bar_left()
        self._update_details_pane()
        self._update_preview_pane()

    def _on_flow_activated(self, _flow: Gtk.FlowBox, child: Gtk.FlowBoxChild) -> None:
        entry = self._entry_by_widget.get(child)
        if entry:
            self._activate_entry(entry)

    def _on_details_selection_changed(self, lb: Gtk.ListBox) -> None:
        if self._active_group_lists:
            sel: list[fs.FileEntry] = []
            for gl in self._active_group_lists:
                for r in gl.get_selected_rows():
                    if r in self._entry_by_widget:
                        sel.append(self._entry_by_widget[r])
            self.selected_entries = sel
        else:
            self.selected_entries = [
                self._entry_by_widget[r] for r in lb.get_selected_rows() if r in self._entry_by_widget
            ]
        self._rebuild_command_bar_left()
        self._update_details_pane()
        self._update_preview_pane()

    def _on_details_activated(self, _lb: Gtk.ListBox, row: Gtk.ListBoxRow) -> None:
        entry = self._entry_by_widget.get(row)
        if entry:
            self._activate_entry(entry)

    def _activate_entry(self, entry: fs.FileEntry) -> None:
        if entry.is_dir and self.current_uri != fs.TRASH_URI:
            self.navigate(entry.uri)
        elif self.current_uri != fs.TRASH_URI:
            fs.open_entry_default(entry.uri)

    def _open_selected(self) -> None:
        for e in self.selected_entries[:4]:
            self._activate_entry(e)

    def _scroll_widget_into_view(self, widget: Gtk.Widget) -> bool:
        try:
            if widget.get_root() is None:
                return False
            widget.grab_focus()
            parent = widget.get_parent()
            if parent is None:
                return False
            ok, rect = widget.compute_bounds(parent)
            if not ok:
                return False
            vadj = self.content_scroll.get_vadjustment()
            if vadj is None:
                return False
            top = rect.get_y()
            bottom = top + rect.get_height()
            cur = vadj.get_value()
            page = vadj.get_page_size()
            if page > 0:
                if top < cur:
                    vadj.set_value(max(0.0, top - 12.0))
                elif bottom > cur + page:
                    vadj.set_value(max(0.0, bottom - page + 12.0))
        except Exception:
            pass
        return False

    def _select_and_scroll_to_uri(self, target_uri: str) -> fs.FileEntry | None:
        widget = self._widget_by_uri.get(target_uri)
        if widget is None:
            return None
        entry = self._entry_by_widget.get(widget)
        if entry is None:
            return None
        parent = widget.get_parent()
        if isinstance(parent, Gtk.FlowBox) and isinstance(widget, Gtk.FlowBoxChild):
            parent.unselect_all()
            parent.select_child(widget)
        elif isinstance(parent, Gtk.ListBox) and isinstance(widget, Gtk.ListBoxRow):
            parent.unselect_all()
            parent.select_row(widget)
        self.selected_entries = [entry]
        GLib.idle_add(self._scroll_widget_into_view, widget)
        return entry

    def _restore_selection_uris(self, uris: list[str]) -> None:
        restored: list[fs.FileEntry] = []
        for uri in uris:
            widget = self._widget_by_uri.get(uri)
            if widget is None:
                continue
            entry = self._entry_by_widget.get(widget)
            if entry is None:
                continue
            parent = widget.get_parent()
            if isinstance(parent, Gtk.FlowBox) and isinstance(widget, Gtk.FlowBoxChild):
                parent.select_child(widget)
                restored.append(entry)
            elif isinstance(parent, Gtk.ListBox) and isinstance(widget, Gtk.ListBoxRow):
                parent.select_row(widget)
                restored.append(entry)
        self.selected_entries = restored

    def _update_status_bar(self) -> None:
        t = self.i18n.t

        # Right segment: free space on current local volume (when applicable)
        right_text = ""
        cur_p = self._current_local_path()
        if cur_p:
            try:
                du = shutil.disk_usage(cur_p)
                right_text = f"{t('details.space_lbl')} {fs.format_size(du.free)}"
            except OSError:
                pass

        if self.current_uri == fs.COMPUTER_URI:
            hard, rem = fs.list_computer_drives(t("place.root"))
            total_d = len(hard) + len(rem)
            left_text = t("details.one_item") if total_d == 1 else t("details.items", n=total_d)
            mid_text = ""
            if self.selected_drive is not None:
                drv = self.selected_drive
                mid_text = f"{drv.name}  ·  {t('computer.free_of', free=fs.format_size(drv.free_bytes), total=fs.format_size(drv.total_bytes))}"
                right_text = f"{t('details.space_lbl')} {fs.format_size(drv.free_bytes)}"
            self.status_left_lbl.set_text(left_text)
            self.status_sep_mid.set_visible(bool(mid_text))
            self.status_mid_lbl.set_text(mid_text)
            self.status_right_lbl.set_text(right_text)
            return

        shown = len(self.filtered_entries)
        total = len(self.entries)
        if self.search_query and shown != total:
            left_text = t("status.filtered", shown=shown, total=total)
        else:
            left_text = t("details.one_item") if shown == 1 else t("details.items", n=shown)

        mid_text = ""
        if self.selected_entries:
            sel = fs.summarize_selection(self.selected_entries)
            cnt_txt = t("details.selected_one") if sel.total_count == 1 else t("details.selected", n=sel.total_count)
            if sel.files_only:
                mid_text = t("status.sel_with_size", count_text=cnt_txt, size=fs.format_size(sel.total_file_bytes))
            elif sel.has_files and sel.has_folders:
                sz_txt = t("details.size_plus_folders", size=fs.format_size(sel.total_file_bytes), folders=sel.folder_count)
                mid_text = t("status.sel_with_size", count_text=cnt_txt, size=sz_txt)
            elif sel.total_count > 1 and sel.folders_only:
                mid_text = t("status.sel_with_size", count_text=cnt_txt, size=t("details.sel_folders", n=sel.folder_count))
            else:
                mid_text = cnt_txt
        else:
            folder_sum = fs.summarize_selection(self.filtered_entries)
            if folder_sum.has_files:
                mid_text = t("status.folder_files_size", size=fs.format_size(folder_sum.total_file_bytes))

        self.status_left_lbl.set_text(left_text)
        self.status_sep_mid.set_visible(bool(mid_text))
        self.status_mid_lbl.set_text(mid_text)
        self.status_right_lbl.set_text(right_text)

    def _update_details_pane(self) -> None:
        self.status_bar.set_visible(self.show_status_bar)
        if self.show_status_bar:
            self._update_status_bar()
        details_gen = self.thumbnailer.begin_generation("details")
        self.details_pane.set_visible(self.show_details_pane)
        if not self.show_details_pane:
            return
        while child := self.details_icon_box.get_first_child():
            self.details_icon_box.remove(child)
        while child := self.details_meta_box.get_first_child():
            self.details_meta_box.remove(child)

        t = self.i18n.t

        def add_primary_col(primary: str, subtitle: str | None = None, *, max_chars: int = 30) -> None:
            col = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=3)
            col.add_css_class("aero7-details-primary-col")
            col.set_valign(Gtk.Align.CENTER)
            p_lbl = Gtk.Label(label=primary, xalign=0.0)
            p_lbl.add_css_class("aero7-details-primary")
            p_lbl.set_ellipsize(Pango.EllipsizeMode.END)
            p_lbl.set_max_width_chars(max_chars)
            col.append(p_lbl)
            if subtitle:
                s_lbl = Gtk.Label(label=subtitle, xalign=0.0)
                s_lbl.add_css_class("aero7-details-sub")
                s_lbl.set_ellipsize(Pango.EllipsizeMode.END)
                s_lbl.set_max_width_chars(max_chars)
                col.append(s_lbl)
            self.details_meta_box.append(col)

        def add_kv_col(
            pairs: list[tuple[str, str]],
            *,
            max_chars: int = 30,
            ellip: Pango.EllipsizeMode = Pango.EllipsizeMode.END,
        ) -> None:
            if not pairs:
                return
            grid = Gtk.Grid()
            grid.set_column_spacing(7)
            grid.set_row_spacing(3)
            grid.set_valign(Gtk.Align.CENTER)
            for row_idx, (k, v) in enumerate(pairs):
                kl = Gtk.Label(label=k, xalign=1.0)
                kl.add_css_class("aero7-details-key")
                kl.set_halign(Gtk.Align.END)
                kl.set_valign(Gtk.Align.CENTER)
                vl = Gtk.Label(label=v, xalign=0.0)
                vl.add_css_class("aero7-details-val")
                vl.set_halign(Gtk.Align.START)
                vl.set_valign(Gtk.Align.CENTER)
                vl.set_ellipsize(ellip)
                if max_chars > 0:
                    vl.set_max_width_chars(max_chars)
                grid.attach(kl, 0, row_idx, 1, 1)
                grid.attach(vl, 1, row_idx, 1, 1)
            self.details_meta_box.append(grid)

        # Case 1: Drive selected in Computer View
        if self.current_uri == fs.COMPUTER_URI:
            drv = self.selected_drive
            if drv is not None:
                self.details_icon_box.append(make_color_icon(drv.icon_name, 48, "aero7-details-icon"))
                add_primary_col(drv.name, t("type.removable" if drv.is_removable else "type.drive"))
                add_kv_col([
                    (t("details.space_lbl"), fs.format_size(drv.free_bytes)),
                    (t("details.size_lbl"), fs.format_size(drv.total_bytes)),
                ])
                if drv.mount_path:
                    add_kv_col(
                        [(t("details.loc_lbl"), drv.mount_path)],
                        max_chars=28,
                        ellip=Pango.EllipsizeMode.MIDDLE,
                    )
            else:
                self.details_icon_box.append(make_color_icon("computer", 48, "aero7-details-icon"))
                info = self._computer_summary
                hostname = info.get("hostname") or t("nav.computer")
                add_primary_col(hostname, None, max_chars=28)
                col1: list[tuple[str, str]] = []
                if info.get("workgroup"):
                    col1.append((t("details.workgroup_lbl"), info["workgroup"]))
                if info.get("processor"):
                    col1.append((t("details.processor_lbl"), info["processor"]))
                add_kv_col(col1, max_chars=30)
                if info.get("memory"):
                    add_kv_col([(t("details.memory_lbl"), info["memory"])], max_chars=20)
            return

        # Case 2: Single file/folder selected (66px details pane with 48px preview icon + two-row metadata)
        if len(self.selected_entries) == 1:
            e = self.selected_entries[0]
            self.details_icon_box.append(self._make_entry_visual(e, 48, scope="details", generation=details_gen))
            add_primary_col(self._entry_label(e), t(e.type_key))

            meta_col1: list[tuple[str, str]] = [(t("details.mod_lbl"), fs.format_mtime(e.mtime) or "—")]
            if not e.is_dir:
                meta_col1.append((t("details.size_lbl"), fs.format_size(e.size)))
            elif e.path:
                try:
                    sub_n = sum(1 for _ in Path(e.path).iterdir())
                    meta_col1.append((
                        t("props.contains_lbl"),
                        t("details.one_item") if sub_n == 1 else t("details.items", n=sub_n),
                    ))
                except OSError:
                    pass
            add_kv_col(meta_col1, max_chars=24)

            meta_col2: list[tuple[str, str]] = []
            loc_str = ""
            if e.trash_orig_path:
                loc_str = str(Path(e.trash_orig_path).parent)
            elif e.path:
                loc_str = str(Path(e.path).parent)
            else:
                loc_str = self._display_name_for_uri(self.current_uri)
            if loc_str:
                meta_col2.append((t("details.loc_lbl"), loc_str))
            if e.path:
                try:
                    perm_str = stat.filemode(os.lstat(e.path).st_mode)[1:]
                    meta_col2.append((t("details.perms_lbl"), perm_str))
                except OSError:
                    pass
            add_kv_col(meta_col2, max_chars=28, ellip=Pango.EllipsizeMode.MIDDLE)
            return

        # Case 3: Multi-selection with total file size & file/folder breakdown
        if len(self.selected_entries) > 1:
            sel = fs.summarize_selection(self.selected_entries)
            self.details_icon_box.append(make_color_icon(self.selected_entries[0].icon_name, 48, "aero7-details-icon"))
            if sel.has_files and sel.has_folders:
                breakdown = t("details.sel_mix", files=sel.file_count, folders=sel.folder_count)
            elif sel.files_only:
                breakdown = t("details.sel_files", n=sel.file_count)
            else:
                breakdown = t("details.sel_folders", n=sel.folder_count)
            add_primary_col(t("details.selected", n=sel.total_count), breakdown)

            if sel.files_only:
                add_kv_col([(t("details.total_size_lbl"), fs.format_size(sel.total_file_bytes))], max_chars=26)
            elif sel.has_files and sel.has_folders:
                add_kv_col(
                    [(
                        t("details.total_size_lbl"),
                        t("details.size_plus_folders", size=fs.format_size(sel.total_file_bytes), folders=sel.folder_count),
                    )],
                    max_chars=28,
                )
            else:
                add_kv_col([(t("details.type_lbl"), t("type.folder"))], max_chars=24)

            cur_p = self._current_local_path()
            if cur_p:
                add_kv_col([(t("details.loc_lbl"), cur_p)], max_chars=28, ellip=Pango.EllipsizeMode.MIDDLE)
            return

        # Case 4: Folder summary (nothing selected)
        self.details_icon_box.append(make_color_icon(self._icon_for_uri(self.current_uri), 48, "aero7-details-icon"))
        n = len(self.filtered_entries)
        total = len(self.entries)
        if self.search_query and n != total:
            cnt_text = t("status.filtered", shown=n, total=total)
        else:
            cnt_text = t("details.one_item") if n == 1 else t("details.items", n=n)
        add_primary_col(cnt_text, self._display_name_for_uri(self.current_uri))

        meta_col1 = []
        cur_p = self._current_local_path()
        if cur_p:
            try:
                du = shutil.disk_usage(cur_p)
                meta_col1.append((t("details.space_lbl"), fs.format_size(du.free)))
            except OSError:
                pass
        folder_sum = fs.summarize_selection(self.filtered_entries)
        if folder_sum.has_files:
            meta_col1.append((t("details.total_size_lbl"), fs.format_size(folder_sum.total_file_bytes)))
        add_kv_col(meta_col1, max_chars=24)

        meta_col2 = []
        if folder_sum.has_files and folder_sum.has_folders:
            meta_col2.append((
                t("props.contains_lbl"),
                t("details.sel_mix", files=folder_sum.file_count, folders=folder_sum.folder_count),
            ))
        if cur_p:
            meta_col2.append((t("details.loc_lbl"), cur_p))
        add_kv_col(meta_col2, max_chars=28, ellip=Pango.EllipsizeMode.MIDDLE)

    def _on_preview_toggled(self, btn: Gtk.ToggleButton) -> None:
        self.show_preview_pane = btn.get_active()
        self._sync_preview_icon()
        self.preview_box.set_visible(self.show_preview_pane)
        if self.show_preview_pane:
            w = self.get_width() or 980
            self.content_paned.set_position(max(360, w - 480))
        self._update_preview_pane()

    def _update_preview_pane(self) -> None:
        prev_gen = self.thumbnailer.begin_generation("preview")
        if not self.show_preview_pane:
            return
        while child := self.preview_box.get_first_child():
            self.preview_box.remove(child)

        t = self.i18n.t
        if len(self.selected_entries) != 1:
            lbl = Gtk.Label(label=t("preview.empty"))
            lbl.add_css_class("aero7-empty-label")
            lbl.set_wrap(True)
            self.preview_box.append(lbl)
            return

        e = self.selected_entries[0]
        title = Gtk.Label(label=self._entry_label(e), xalign=0.0)
        title.add_css_class("aero7-preview-title")
        title.set_ellipsize(Pango.EllipsizeMode.END)
        self.preview_box.append(title)

        if e.is_dir:
            self.preview_box.append(make_color_icon(e.icon_name, 96, "aero7-file-icon"))
            sub_n = 0
            if e.path:
                try:
                    sub_n = sum(1 for _ in Path(e.path).iterdir())
                except OSError:
                    pass
            info = Gtk.Label(label=t("preview.folder", name=e.display_name, n=sub_n), xalign=0.0)
            info.add_css_class("aero7-file-sublabel")
            self.preview_box.append(info)
            return

        media_kind = classify_media_kind(e.path, e.content_type) if e.path else None
        if e.path and media_kind in ("image", "video"):
            is_vid = media_kind == "video"
            cached_tex = self.thumbnailer.lookup_memory(e.path, e.mtime, 240)
            if cached_tex is not None:
                self.preview_box.append(
                    self._make_thumb_frame(cached_tex, 240, is_video=is_vid, expand_v=True)
                )
                return

            stack = Gtk.Stack()
            stack.set_transition_type(Gtk.StackTransitionType.CROSSFADE)
            stack.set_transition_duration(140)
            stack.set_vexpand(True)
            stack.set_hexpand(True)

            ph_box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8)
            ph_box.set_valign(Gtk.Align.START)
            ph_box.append(make_color_icon(e.icon_name, 96, "aero7-file-icon"))
            ph_lbl = Gtk.Label(label=t("preview.loading"), xalign=0.0)
            ph_lbl.add_css_class("aero7-file-sublabel")
            ph_lbl.set_wrap(True)
            ph_box.append(ph_lbl)
            stack.add_named(ph_box, "placeholder")
            stack.set_visible_child_name("placeholder")
            self.preview_box.append(stack)

            fallback_msg = (
                t("preview.video_no_tool")
                if (is_vid and not self.thumbnailer.has_video_support)
                else t("preview.unsupported")
            )

            def _on_prev_ready(tex: Gdk.Texture | None) -> None:
                try:
                    if stack.get_root() is None:
                        return
                    if tex is not None:
                        if stack.get_child_by_name("thumb") is None:
                            frame = self._make_thumb_frame(tex, 240, is_video=is_vid, expand_v=True)
                            stack.add_named(frame, "thumb")
                        stack.set_visible_child_name("thumb")
                    else:
                        ph_lbl.set_text(fallback_msg)
                except Exception:
                    pass

            scheduled = self.thumbnailer.request_async(
                e.path,
                e.mtime,
                240,
                _on_prev_ready,
                file_size=e.size,
                content_type=e.content_type,
                scope="preview",
                generation=prev_gen,
            )
            if not scheduled:
                ph_lbl.set_text(fallback_msg)
            return

        if e.path and (Path(e.path).suffix.lower() in fs.TEXT_EXTS or Path(e.path).suffix.lower() in fs.SCRIPT_EXTS):
            try:
                snippet = Path(e.path).read_text(encoding="utf-8", errors="replace")[:4000]
                scroll = Gtk.ScrolledWindow()
                scroll.set_vexpand(True)
                tv = Gtk.TextView()
                tv.add_css_class("aero7-preview-text")
                tv.set_editable(False)
                tv.set_wrap_mode(Gtk.WrapMode.WORD_CHAR)
                tv.get_buffer().set_text(snippet)
                scroll.set_child(tv)
                self.preview_box.append(scroll)
                return
            except OSError:
                pass

        self.preview_box.append(make_color_icon(e.icon_name, 96, "aero7-file-icon"))
        uns = Gtk.Label(label=t("preview.unsupported"), xalign=0.0)
        uns.add_css_class("aero7-file-sublabel")
        uns.set_wrap(True)
        self.preview_box.append(uns)

    # ------------------------------------------------------------------
    # POPOVERS: HISTORY, ORGANIZE, WIN7 VERTICAL VIEW SLIDER, CONTEXT MENU
    # ------------------------------------------------------------------

    def _new_win32_menu(
        self,
        parent: Gtk.Widget,
        *,
        extra_class: str = "",
        min_width: int = 180,
    ):
        if self._active_popover is not None:
            try:
                self._active_popover.popdown()
                self._active_popover.unparent()
            except Exception:
                pass
            self._active_popover = None
        pop = _MenuPopoverCls(parent, extra_class=extra_class, min_width=min_width)
        self._active_popover = pop
        return pop

    def _make_popover(self, parent: Gtk.Widget, extra_class: str | None = None) -> Gtk.Popover:
        if self._active_popover is not None:
            try:
                self._active_popover.popdown()
                self._active_popover.unparent()
            except Exception:
                pass
        pop = Gtk.Popover()
        pop.add_css_class("aero7-popover")
        if extra_class:
            pop.add_css_class(extra_class)
        pop.set_has_arrow(False)
        pop.set_halign(Gtk.Align.START)
        pop.set_parent(parent)
        self._active_popover = pop
        return pop

    def _add_menu_sep(self, box: Gtk.Box) -> None:
        sep = Gtk.Separator(orientation=Gtk.Orientation.HORIZONTAL)
        sep.add_css_class("aero7-menu-sep")
        box.append(sep)

    def _add_menu_item(
        self,
        box: Gtk.Box,
        label: str,
        callback,
        pop: Gtk.Popover,
        *,
        icon_name: str | None = None,
        checked: bool | None = None,
        radio: bool = False,
        shortcut: str = "",
        submenu_arrow: bool = False,
        sensitive: bool = True,
        active: bool = False,
        on_hover=None,
    ) -> Gtk.Button:
        btn = Gtk.Button()
        btn.add_css_class("aero7-menu-row")
        if active:
            btn.add_css_class("active-mode")
        btn.set_sensitive(sensitive)
        btn.set_focus_on_click(False)

        row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=0)

        # Fixed 26px Windows 7 left gutter cell (checkmark / radio badge / 18px color icon / blank)
        gutter = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL)
        gutter.add_css_class("aero7-menu-gutter")
        gutter.set_size_request(26, 22)
        gutter.set_hexpand(False)
        gutter.set_halign(Gtk.Align.START)
        gutter.set_valign(Gtk.Align.CENTER)

        if checked is True or (radio and active):
            badge = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL)
            badge.add_css_class("aero7-menu-check-badge")
            badge.set_size_request(20, 20)
            badge.set_hexpand(False)
            badge.set_halign(Gtk.Align.CENTER)
            badge.set_valign(Gtk.Align.CENTER)
            if radio and icon_name:
                ico = make_color_icon(icon_name, 16, "aero7-nav-icon")
                ico.set_hexpand(True)
                ico.set_vexpand(True)
                ico.set_halign(Gtk.Align.CENTER)
                ico.set_valign(Gtk.Align.CENTER)
                badge.append(ico)
            else:
                glyph = Gtk.Label(label="●" if radio else "✓")
                glyph.add_css_class("aero7-menu-radio-glyph" if radio else "aero7-menu-check-glyph")
                glyph.set_hexpand(True)
                glyph.set_vexpand(True)
                glyph.set_xalign(0.5)
                glyph.set_halign(Gtk.Align.CENTER)
                glyph.set_valign(Gtk.Align.CENTER)
                badge.append(glyph)
            badge.set_margin_start(3)
            gutter.append(badge)
        elif icon_name:
            ico = make_color_icon(icon_name, 18, "aero7-nav-icon")
            ico.set_margin_start(4)
            ico.set_halign(Gtk.Align.CENTER)
            ico.set_valign(Gtk.Align.CENTER)
            gutter.append(ico)

        row.append(gutter)

        lbl = Gtk.Label(label=label, xalign=0.0)
        lbl.add_css_class("aero7-menu-label")
        lbl.set_hexpand(True)
        row.append(lbl)

        if shortcut:
            sl = Gtk.Label(label=shortcut, xalign=1.0)
            sl.add_css_class("aero7-menu-shortcut")
            row.append(sl)

        if submenu_arrow:
            arr = Gtk.Label(label="▸", xalign=1.0)
            arr.add_css_class("aero7-menu-subarrow")
            row.append(arr)

        btn.set_child(row)
        if on_hover is not None:
            mot = Gtk.EventControllerMotion()
            mot.connect("enter", lambda *_a: on_hover())
            btn.add_controller(mot)
        if sensitive and callback is not None:
            if submenu_arrow:
                btn.connect("clicked", lambda _b: callback())
            else:
                btn.connect("clicked", lambda _b: (pop.popdown(), callback()))
        box.append(btn)
        return btn

    def _show_history_popover(self, _anchor: Gtk.Widget) -> None:
        """Authentic Windows 7 Back/Forward right-chevron 'Recent Pages' dropdown menu."""
        if not self.history:
            return
        pop = self._make_popover(self.nav_bar, extra_class="aero7-history-popover")
        box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=0)

        # Windows 7 lists most-recent / forward pages at top, current checked in bold, older pages below
        for idx in range(len(self.history) - 1, -1, -1):
            uri = self.history[idx]
            is_cur = (idx == self.history_idx)
            btn = Gtk.Button()
            btn.add_css_class("aero7-history-row")
            if is_cur:
                btn.add_css_class("current-page")
            btn.set_focus_on_click(False)

            row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=0)
            chk = Gtk.Label(label="✓" if is_cur else "", xalign=0.5)
            chk.add_css_class("aero7-history-check")
            chk.set_size_request(22, 20)
            chk.set_hexpand(False)
            row.append(chk)

            lbl = Gtk.Label(label=self._display_name_for_uri(uri), xalign=0.0)
            lbl.add_css_class("aero7-history-label")
            lbl.set_hexpand(True)
            row.append(lbl)

            btn.set_child(row)
            btn.connect("clicked", lambda _b, i=idx, p=pop: (p.popdown(), self._jump_history(i)))
            box.append(btn)

        pop.set_child(box)
        self.nav_bar.set_history_open(True)
        pop.connect("closed", lambda _p: self.nav_bar.set_history_open(False))
        pop.popup()

    def _show_address_dropdown(self, anchor: Gtk.Widget) -> None:
        """Authentic Windows 7 Address Bar right-side Previous & Quick Locations dropdown."""
        pop = self._new_win32_menu(anchor, min_width=204)

        seen_uris: set[str] = set()
        for idx in range(len(self.history) - 1, -1, -1):
            uri = self.history[idx]
            if uri in seen_uris:
                continue
            seen_uris.add(uri)
            pop.add_item(
                self._display_name_for_uri(uri),
                lambda i=idx: self._jump_history(i),
                icon_name=self._icon_for_uri(uri),
                bold=(idx == self.history_idx),
            )

        quick_uris = [
            fs.COMPUTER_URI,
            self.xdg["home"].as_uri(),
            self.xdg["desktop"].as_uri(),
            self.xdg["downloads"].as_uri(),
            fs.TRASH_URI,
        ]
        extras = [u for u in quick_uris if u not in seen_uris]
        if extras:
            if seen_uris:
                pop.add_separator()
            for uri in extras:
                pop.add_item(
                    self._display_name_for_uri(uri),
                    lambda u=uri: self.navigate(u),
                    icon_name=self._icon_for_uri(uri),
                    bold=(uri == self.current_uri),
                )

        anchor.add_css_class("menu-open")
        pop.connect("closed", lambda _p: anchor.remove_css_class("menu-open"))
        pop.popup_at()

    def _jump_history(self, idx: int) -> None:
        if 0 <= idx < len(self.history):
            self.history_idx = idx
            self.navigate(self.history[idx], record_history=False)

    def _populate_layout_submenu(self, sub) -> None:
        t = self.i18n.t
        sub.add_item(t("cmd.show_menu_bar"), self._toggle_menu_bar, checked=self.show_menu_bar)
        sub.add_item(t("cmd.show_details"), self._toggle_details_pane, checked=self.show_details_pane)
        sub.add_item(
            t("cmd.show_preview"),
            lambda: self.btn_preview.set_active(not self.show_preview_pane),
            checked=self.show_preview_pane,
        )
        sub.add_item(t("cmd.show_nav"), self._toggle_nav_pane, checked=self.show_nav_pane)

    def _populate_view_submenu(self, sub) -> None:
        t = self.i18n.t
        for mode_id, _px, i18n_key in VIEW_MODES:
            sub.add_item(
                t(i18n_key),
                lambda m=mode_id: self._set_view_mode(m),
                icon_name=VIEW_MODE_ICONS.get(mode_id),
                checked=(self.view_mode == mode_id),
                radio=True,
            )

    def _populate_sort_submenu(self, sub) -> None:
        t = self.i18n.t
        for skey, lbl_key in (
            ("name", "sort.name"),
            ("mtime", "sort.modified"),
            ("type", "sort.type"),
            ("size", "sort.size"),
        ):
            sub.add_item(
                t(lbl_key),
                lambda k=skey: self._set_sort_field(k),
                checked=(self.sort_by == skey),
                radio=True,
            )
        sub.add_separator()
        sub.add_item(t("sort.ascending"), lambda: self._set_sort_order(True), checked=self.sort_asc, radio=True)
        sub.add_item(t("sort.descending"), lambda: self._set_sort_order(False), checked=not self.sort_asc, radio=True)

    def _populate_group_submenu(self, sub) -> None:
        t = self.i18n.t
        for gkey, lbl_key in (
            ("none", "group.none"),
            ("name", "sort.name"),
            ("mtime", "sort.modified"),
            ("type", "sort.type"),
            ("size", "sort.size"),
        ):
            sub.add_item(
                t(lbl_key),
                lambda k=gkey: self._set_group_by(k),
                checked=(self.group_by == gkey),
                radio=True,
            )

    def _populate_new_submenu(self, sub) -> None:
        t = self.i18n.t
        sub.add_item(t("new.folder"), lambda: self._create_new_builtin("folder"), icon_name="folder", shortcut="Ctrl+Shift+N")
        sub.add_item(t("new.desktop_shortcut"), lambda: self._create_new_builtin("desktop"), icon_name="application-x-executable")
        sub.add_separator()
        sub.add_item(t("new.text_doc"), lambda: self._create_new_builtin("txt"), icon_name="text-x-generic")
        sub.add_item(t("new.markdown_doc"), lambda: self._create_new_builtin("md"), icon_name="org.gnome.TextEditor")
        sub.add_item(t("new.shell_script"), lambda: self._create_new_builtin("sh"), icon_name="text-x-script")
        user_templates = fs.list_xdg_templates(limit=24)
        if user_templates:
            sub.add_separator()
            for tmpl in user_templates:
                sub.add_item(
                    tmpl.name,
                    lambda tp=tmpl.path: self._create_new_from_template(tp),
                    icon_name=tmpl.icon_name,
                )

    def _show_include_library_popover(self, anchor: Gtk.Widget) -> None:
        t = self.i18n.t
        cur_p = self._current_local_path()
        if not cur_p:
            return
        cur_name = Path(cur_p).name or cur_p
        pop = self._new_win32_menu(anchor, min_width=184)
        libs = [
            (t("place.documents"), "aero7-lib-documents", self.xdg["documents"]),
            (t("place.music"), "aero7-lib-music", self.xdg["music"]),
            (t("place.pictures"), "aero7-lib-pictures", self.xdg["pictures"]),
            (t("place.videos"), "aero7-lib-videos", self.xdg["videos"]),
        ]
        for lib_name, icon, lib_dir in libs:
            def _include(ln=lib_name, ld=lib_dir) -> None:
                try:
                    ld.mkdir(parents=True, exist_ok=True)
                    link_dest = fs.unique_dest_path(ld, cur_name)
                    if Path(cur_p).resolve() != ld.resolve():
                        os.symlink(cur_p, link_dest)
                except OSError:
                    pass
                show_aero7_info_dialog(
                    self,
                    title=t("cmd.include_lib"),
                    message=t("cmd.include_lib_added", name=cur_name, lib=ln),
                    icon_name="aero7-libraries",
                    ok_label=t("dlg.ok"),
                )

            pop.add_item(lib_name, _include, icon_name=icon)
        anchor.add_css_class("menu-open")
        pop.connect("closed", lambda _p: anchor.remove_css_class("menu-open"))
        pop.popup_at()

    def _show_share_popover(self, anchor: Gtk.Widget) -> None:
        t = self.i18n.t
        target_path = (
            self.selected_entries[0].path
            if len(self.selected_entries) == 1 and self.selected_entries[0].path
            else self._current_local_path()
        )
        if not target_path:
            return

        def _copy_and_notify() -> None:
            self._copy_text_to_clipboard(target_path)
            show_aero7_info_dialog(
                self,
                title=t("cmd.share_with"),
                message=t("cmd.share_copied", path=target_path),
                icon_name="network-workgroup",
                ok_label=t("dlg.ok"),
            )

        pop = self._new_win32_menu(anchor, min_width=196)
        pop.add_item(t("cmd.share_nobody"), lambda: None, icon_name="changes-prevent")
        pop.add_separator()
        pop.add_item(t("cmd.share_read"), _copy_and_notify, icon_name="network-workgroup")
        pop.add_item(t("cmd.share_readwrite"), _copy_and_notify, icon_name="folder-publicshare")
        pop.add_separator()
        pop.add_item(t("cmd.copy_path"), self._copy_selected_paths, icon_name="aero7-cmd-copy")
        anchor.add_css_class("menu-open")
        pop.connect("closed", lambda _p: anchor.remove_css_class("menu-open"))
        pop.popup_at()

    def _show_menubar_file(self, anchor: Gtk.Widget) -> None:
        t = self.i18n.t
        cur_p = self._current_local_path()
        has_sel = bool(self.selected_entries)
        can_rename = len(self.selected_entries) == 1 and self.current_uri != fs.TRASH_URI
        can_props = len(self.selected_entries) == 1
        pop = self._new_win32_menu(anchor, min_width=206)
        pop.add_item(t("cmd.open"), lambda: (self._dismiss_temp_menu_bar(), self._open_selected()), sensitive=has_sel, bold=has_sel)
        pop.add_item(t("cmd.open_new_win"), lambda: (self._dismiss_temp_menu_bar(), self._open_in_new_window()), icon_name="folder")
        if cur_p:
            pop.add_item(
                t("cmd.open_terminal"),
                lambda p=cur_p: (self._dismiss_temp_menu_bar(), fs.open_terminal_in(p)),
                icon_name="utilities-terminal",
            )
            pop.add_separator()
            pop.add_submenu(t("cmd.new"), self._populate_new_submenu)
        pop.add_separator()
        pop.add_item(
            t("cmd.delete"),
            lambda: (self._dismiss_temp_menu_bar(), self._delete_selected(False)),
            icon_name="aero7-cmd-delete-x",
            shortcut="Del",
            sensitive=has_sel,
        )
        pop.add_item(
            t("cmd.rename"),
            lambda: (self._dismiss_temp_menu_bar(), self._prompt_rename()),
            shortcut="F2",
            sensitive=can_rename,
        )
        pop.add_item(
            t("cmd.properties"),
            lambda: (self._dismiss_temp_menu_bar(), self._show_properties_dialog(self.selected_entries[0])) if self.selected_entries else None,
            shortcut="Alt+Enter",
            sensitive=can_props,
        )
        pop.add_separator()
        pop.add_item(t("cmd.close"), self.close, shortcut="Ctrl+W")
        anchor.add_css_class("menu-open")
        pop.connect("closed", lambda _p: anchor.remove_css_class("menu-open"))
        pop.popup_at()

    def _show_menubar_edit(self, anchor: Gtk.Widget) -> None:
        t = self.i18n.t
        has_sel = bool(self.selected_entries)
        can_edit = has_sel and self.current_uri != fs.TRASH_URI
        can_paste = bool(_CLIPBOARD_URIS and self._current_local_path())
        can_select = self.current_uri != fs.COMPUTER_URI
        pop = self._new_win32_menu(anchor, min_width=200)
        pop.add_item(t("cmd.undo"), None, shortcut="Ctrl+Z", sensitive=False)
        pop.add_item(t("cmd.redo"), None, shortcut="Ctrl+Y", sensitive=False)
        pop.add_separator()
        pop.add_item(t("cmd.cut"), lambda: (self._dismiss_temp_menu_bar(), self._copy_selected(True)), icon_name="aero7-cmd-cut", shortcut="Ctrl+X", sensitive=can_edit)
        pop.add_item(t("cmd.copy"), lambda: (self._dismiss_temp_menu_bar(), self._copy_selected(False)), icon_name="aero7-cmd-copy", shortcut="Ctrl+C", sensitive=can_edit)
        pop.add_item(t("cmd.paste"), lambda: (self._dismiss_temp_menu_bar(), self._paste_here()), icon_name="aero7-cmd-paste", shortcut="Ctrl+V", sensitive=can_paste)
        pop.add_item(t("cmd.copy_path"), lambda: (self._dismiss_temp_menu_bar(), self._copy_selected_paths()), sensitive=bool(has_sel or self._current_local_path()))
        pop.add_separator()
        pop.add_item(t("cmd.select_all"), lambda: (self._dismiss_temp_menu_bar(), self._select_all()), shortcut="Ctrl+A", sensitive=can_select)
        pop.add_item(t("cmd.invert_selection"), lambda: (self._dismiss_temp_menu_bar(), self._invert_selection()), sensitive=can_select)
        anchor.add_css_class("menu-open")
        pop.connect("closed", lambda _p: anchor.remove_css_class("menu-open"))
        pop.popup_at()

    def _show_menubar_view(self, anchor: Gtk.Widget) -> None:
        t = self.i18n.t
        pop = self._new_win32_menu(anchor, min_width=212)
        pop.add_item(t("cmd.show_status_bar"), lambda: (self._dismiss_temp_menu_bar(), self._toggle_status_bar()), checked=self.show_status_bar)
        pop.add_submenu(t("cmd.layout"), self._populate_layout_submenu, icon_name="aero7-cmd-layout")
        pop.add_separator()
        for mode_id, _px, i18n_key in VIEW_MODES:
            pop.add_item(
                t(i18n_key),
                lambda m=mode_id: (self._dismiss_temp_menu_bar(), self._set_view_mode(m)),
                icon_name=VIEW_MODE_ICONS.get(mode_id),
                checked=(self.view_mode == mode_id),
                radio=True,
            )
        pop.add_separator()
        pop.add_submenu(t("sort.by"), self._populate_sort_submenu)
        pop.add_submenu(t("cmd.group_by"), self._populate_group_submenu)
        pop.add_item(t("cmd.show_hidden"), lambda: (self._dismiss_temp_menu_bar(), self._toggle_hidden()), shortcut="Ctrl+H", checked=self.show_hidden)
        pop.add_separator()
        pop.add_item(t("cmd.menu_go_up"), lambda: (self._dismiss_temp_menu_bar(), self.go_up()), shortcut="Alt+Up")
        pop.add_item(t("tip.refresh"), lambda: (self._dismiss_temp_menu_bar(), self.reload()), icon_name="aero7-addr-refresh", shortcut="F5")
        anchor.add_css_class("menu-open")
        pop.connect("closed", lambda _p: anchor.remove_css_class("menu-open"))
        pop.popup_at()

    def _show_menubar_tools(self, anchor: Gtk.Widget) -> None:
        t = self.i18n.t
        cur_p = self._current_local_path()
        pop = self._new_win32_menu(anchor, min_width=216)
        pop.add_item(t("cmd.map_drive"), lambda: (self._dismiss_temp_menu_bar(), self._prompt_map_network_drive()), icon_name="network-workgroup")
        pop.add_item(t("cmd.control_panel"), lambda: (self._dismiss_temp_menu_bar(), fs.open_control_panel()), icon_name="preferences-system")
        if cur_p:
            pop.add_item(t("cmd.open_terminal"), lambda p=cur_p: (self._dismiss_temp_menu_bar(), fs.open_terminal_in(p)), icon_name="utilities-terminal")
        pop.add_separator()
        pop.add_item(t("cmd.folder_options"), lambda: (self._dismiss_temp_menu_bar(), self._show_folder_options_dialog()), icon_name="folder")
        anchor.add_css_class("menu-open")
        pop.connect("closed", lambda _p: anchor.remove_css_class("menu-open"))
        pop.popup_at()

    def _show_menubar_help(self, anchor: Gtk.Widget) -> None:
        t = self.i18n.t
        pop = self._new_win32_menu(anchor, min_width=196)
        pop.add_item(t("tip.help"), lambda: (self._dismiss_temp_menu_bar(), self._show_about_dialog()), icon_name="aero7-help-orb")
        anchor.add_css_class("menu-open")
        pop.connect("closed", lambda _p: anchor.remove_css_class("menu-open"))
        pop.popup_at()

    def _show_organize_popover(self, anchor: Gtk.Widget) -> None:
        """Authentic 1:1 Windows 7 Ultimate 'Organize' dropdown menu + cascading 'Layout' submenu."""
        t = self.i18n.t
        pop = self._new_win32_menu(anchor, extra_class="aero7-organize-popover", min_width=196)

        has_sel = bool(self.selected_entries)
        can_edit = has_sel and self.current_uri != fs.TRASH_URI
        can_paste = bool(_CLIPBOARD_URIS and self._current_local_path())
        can_rename = len(self.selected_entries) == 1 and self.current_uri != fs.TRASH_URI
        can_props = len(self.selected_entries) == 1
        can_select_all = self.current_uri != fs.COMPUTER_URI

        # 1. Edit block: Cut, Copy, Paste, Undo, Redo
        pop.add_item(t("cmd.cut"), lambda: self._copy_selected(cut=True), icon_name="aero7-cmd-cut", shortcut="Ctrl+X", sensitive=can_edit)
        pop.add_item(t("cmd.copy"), lambda: self._copy_selected(cut=False), icon_name="aero7-cmd-copy", shortcut="Ctrl+C", sensitive=can_edit)
        pop.add_item(t("cmd.paste"), self._paste_here, icon_name="aero7-cmd-paste", shortcut="Ctrl+V", sensitive=can_paste)
        pop.add_item(t("cmd.undo"), None, sensitive=False)
        pop.add_item(t("cmd.redo"), None, sensitive=False)
        pop.add_separator()

        # 2. Selection block
        pop.add_item(t("cmd.select_all"), self._select_all, shortcut="Ctrl+A", sensitive=can_select_all)
        pop.add_separator()

        # 3. Layout submenu (Menu bar / Details / Preview / Navigation) + Folder & Search Options
        pop.add_submenu(t("cmd.layout"), self._populate_layout_submenu, icon_name="aero7-cmd-layout")
        pop.add_item(t("cmd.folder_options"), self._show_folder_options_dialog)
        pop.add_separator()

        # 4. File item actions: Delete (Win7 red X), Rename, Properties
        pop.add_item(t("cmd.delete"), lambda: self._delete_selected(False), icon_name="aero7-cmd-delete-x", shortcut="Del", sensitive=has_sel)
        pop.add_item(t("cmd.rename"), self._prompt_rename, shortcut="F2", sensitive=can_rename)
        pop.add_item(
            t("cmd.properties"),
            lambda: self._show_properties_dialog(self.selected_entries[0]) if self.selected_entries else None,
            sensitive=can_props,
        )
        pop.add_separator()

        # 5. Close window
        pop.add_item(t("cmd.close"), self.close)

        anchor.add_css_class("menu-open")
        pop.connect("closed", lambda _p: anchor.remove_css_class("menu-open"))
        pop.popup_at()

    def _show_view_slider_popover(self, anchor: Gtk.Widget) -> None:
        """Authentic Windows 7 Explorer 8-Step View-Mode Vertical Tick Slider Popover."""
        t = self.i18n.t
        pop = self._make_popover(anchor, extra_class="aero7-view-popover")
        outer = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=4)

        cur_idx = next((i for i, m in enumerate(VIEW_MODES) if m[0] == self.view_mode), 1)
        scale = Gtk.Scale.new_with_range(Gtk.Orientation.VERTICAL, 0, len(VIEW_MODES) - 1, 1)
        scale.set_draw_value(False)
        scale.set_size_request(26, 208)
        scale.set_value(cur_idx)
        for i in range(len(VIEW_MODES)):
            scale.add_mark(i, Gtk.PositionType.RIGHT, None)

        updating = [False]
        mode_btns: list[tuple[str, Gtk.Button]] = []

        def _sync_mode_buttons(active_mode: str) -> None:
            for mid, b in mode_btns:
                if mid == active_mode:
                    b.add_css_class("active-mode")
                else:
                    b.remove_css_class("active-mode")

        def _on_scale_changed(sc: Gtk.Scale) -> None:
            if updating[0]:
                return
            idx = max(0, min(len(VIEW_MODES) - 1, int(round(sc.get_value()))))
            target_mode = VIEW_MODES[idx][0]
            if target_mode != self.view_mode:
                self._set_view_mode(target_mode)
                _sync_mode_buttons(target_mode)

        scale.connect("value-changed", _on_scale_changed)
        outer.append(scale)

        col = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=0)
        for idx, (mode_id, _px, i18n_key) in enumerate(VIEW_MODES):
            active = mode_id == self.view_mode

            def _pick(m=mode_id, i=idx) -> None:
                updating[0] = True
                scale.set_value(i)
                updating[0] = False
                self._set_view_mode(m)

            b = self._add_menu_item(
                col,
                t(i18n_key),
                _pick,
                pop,
                icon_name=VIEW_MODE_ICONS.get(mode_id),
                radio=True,
                active=active,
            )
            mode_btns.append((mode_id, b))
        outer.append(col)
        pop.set_child(outer)
        anchor.add_css_class("menu-open")
        pop.connect("closed", lambda _p: anchor.remove_css_class("menu-open"))
        pop.popup()

    def _set_view_mode(self, mode: str) -> None:
        if mode == self.view_mode:
            return
        self.view_mode = mode
        self._sync_view_mode_icon()
        if self.current_uri != fs.COMPUTER_URI:
            prev_uris = [e.uri for e in self.selected_entries]
            self._render_file_view()
            if prev_uris:
                self._restore_selection_uris(prev_uris)
            self._update_details_pane()
            self._update_preview_pane()

    def _cycle_view_mode(self) -> None:
        order = [m[0] for m in VIEW_MODES]
        idx = (order.index(self.view_mode) + 1) % len(order) if self.view_mode in order else 0
        self._set_view_mode(order[idx])

    def _on_item_right_click(self, gesture, _n, x, y, entry: fs.FileEntry, flow: Gtk.FlowBox, child: Gtk.FlowBoxChild) -> None:
        gesture.set_state(Gtk.EventSequenceState.CLAIMED)
        if not child.is_selected():
            flow.unselect_all()
            flow.select_child(child)
        self._show_context_menu(child, x, y, on_item=True)

    def _on_details_right_click(self, gesture, _n, x, y, entry: fs.FileEntry, lb: Gtk.ListBox, row: Gtk.ListBoxRow) -> None:
        gesture.set_state(Gtk.EventSequenceState.CLAIMED)
        if not row.is_selected():
            lb.unselect_all()
            lb.select_row(row)
        self._show_context_menu(row, x, y, on_item=True)

    def _on_background_right_click(self, _gesture, _n, x, y) -> None:
        self._show_context_menu(self.content_scroll, x, y, on_item=False)

    def _show_context_menu(self, anchor: Gtk.Widget, x: float, y: float, on_item: bool) -> None:
        t = self.i18n.t
        pop = self._new_win32_menu(anchor, min_width=206)

        if self.current_uri == fs.COMPUTER_URI and not on_item:
            pop.add_item(t("tip.refresh"), self.reload, icon_name="aero7-addr-refresh", shortcut="F5")
            pop.add_separator()
            pop.add_item(t("cmd.map_drive"), self._prompt_map_network_drive, icon_name="network-workgroup")
            pop.add_item(t("cmd.control_panel"), lambda: fs.open_control_panel(), icon_name="preferences-system")
            pop.add_separator()
            pop.add_item(t("cmd.system_props"), lambda: fs.open_control_panel("system"), icon_name="computer")
            pop.popup_at(x, y)
            return

        if on_item and self.selected_entries:
            if self.current_uri == fs.TRASH_URI:
                pop.add_item(t("cmd.restore_sel"), self._restore_trash_action, bold=True)
                pop.add_item(t("cmd.delete_perm"), lambda: self._delete_selected(True), icon_name="aero7-cmd-delete-x")
            else:
                pop.add_item(t("cmd.open"), self._open_selected, bold=True)
                if len(self.selected_entries) == 1 and self.selected_entries[0].is_dir and self.selected_entries[0].path:
                    pop.add_item(
                        t("cmd.open_new_win"),
                        lambda u=self.selected_entries[0].uri: self._open_in_new_window(u),
                        icon_name="folder",
                    )
                    pop.add_item(
                        t("cmd.open_terminal"),
                        lambda p=self.selected_entries[0].path: fs.open_terminal_in(p),
                        icon_name="utilities-terminal",
                    )
                pop.add_separator()
                pop.add_item(t("cmd.cut"), lambda: self._copy_selected(True), icon_name="aero7-cmd-cut", shortcut="Ctrl+X")
                pop.add_item(t("cmd.copy"), lambda: self._copy_selected(False), icon_name="aero7-cmd-copy", shortcut="Ctrl+C")
                pop.add_item(t("cmd.copy_path"), self._copy_selected_paths)
                if len(self.selected_entries) == 1:
                    pop.add_item(t("cmd.rename"), self._prompt_rename, icon_name="aero7-cmd-rename", shortcut="F2")
                pop.add_item(t("cmd.delete"), lambda: self._delete_selected(False), icon_name="aero7-cmd-delete-x", shortcut="Del")
                local_sel = [e for e in self.selected_entries if e.path]
                if local_sel:
                    pop.add_separator()
                    pop.add_item(t("cmd.compress_zip"), self._compress_selected_to_zip, icon_name="application-x-archive")
                    if (
                        len(self.selected_entries) == 1
                        and not self.selected_entries[0].is_dir
                        and self.selected_entries[0].path
                        and arch.is_supported_archive(self.selected_entries[0].path)
                    ):
                        arc_path = self.selected_entries[0].path
                        sub_name = arch.archive_extract_folder_name(Path(arc_path))
                        pop.add_item(
                            t("cmd.extract_here"),
                            lambda p=arc_path: self._extract_archive(p, to_subfolder=False),
                            icon_name="application-x-archive",
                        )
                        pop.add_item(
                            t("cmd.extract_subfolder", name=sub_name),
                            lambda p=arc_path: self._extract_archive(p, to_subfolder=True),
                            icon_name="folder",
                        )
                if len(self.selected_entries) == 1:
                    pop.add_separator()
                    pop.add_item(
                        t("cmd.properties"),
                        lambda: self._show_properties_dialog(self.selected_entries[0]),
                        shortcut="Alt+Enter",
                    )
        else:
            # Authentic Win7 background right-click: View (8 modes) / Sort by / Group by / Refresh / Paste / New / Terminal
            pop.add_submenu(t("cmd.view_menu"), self._populate_view_submenu)
            pop.add_submenu(t("sort.by"), self._populate_sort_submenu)
            pop.add_submenu(t("cmd.group_by"), self._populate_group_submenu)
            pop.add_item(t("tip.refresh"), self.reload, icon_name="aero7-addr-refresh", shortcut="F5")
            cur_p = self._current_local_path()
            if cur_p:
                pop.add_separator()
                pop.add_item(
                    t("cmd.paste"),
                    self._paste_here,
                    icon_name="aero7-cmd-paste",
                    shortcut="Ctrl+V",
                    sensitive=bool(_CLIPBOARD_URIS),
                )
                pop.add_separator()
                pop.add_submenu(t("cmd.new"), self._populate_new_submenu)
                pop.add_separator()
                pop.add_item(
                    t("cmd.open_terminal"),
                    lambda p=cur_p: fs.open_terminal_in(p),
                    icon_name="utilities-terminal",
                )
                pop.add_item(
                    t("cmd.properties"),
                    lambda p=cur_p: self._show_current_folder_properties(p),
                )

        pop.popup_at(x, y)

    # ------------------------------------------------------------------
    # FILE OPERATIONS & WINDOWS 7 STYLE DIALOGS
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
        prev_uris = [e.uri for e in self.selected_entries]
        self._apply_filter_and_sort()
        self._render_file_view()
        if prev_uris:
            self._restore_selection_uris(prev_uris)
        self._update_details_pane()

    def _set_sort_order(self, asc: bool) -> None:
        if self.sort_asc == asc:
            return
        self.sort_asc = asc
        prev_uris = [e.uri for e in self.selected_entries]
        self._apply_filter_and_sort()
        self._render_file_view()
        if prev_uris:
            self._restore_selection_uris(prev_uris)
        self._update_details_pane()

    def _set_group_by(self, group_key: str) -> None:
        if self.group_by == group_key:
            return
        self.group_by = group_key
        self._group_collapsed.clear()
        if self.current_uri != fs.COMPUTER_URI:
            prev_uris = [e.uri for e in self.selected_entries]
            self._render_file_view()
            if prev_uris:
                self._restore_selection_uris(prev_uris)
            self._update_details_pane()

    def _select_all(self) -> None:
        if self._active_group_lists:
            for gl in self._active_group_lists:
                gl.select_all()
        elif self._active_group_flows:
            for gf in self._active_group_flows:
                gf.select_all()
        elif self._active_listbox is not None:
            self._active_listbox.select_all()
        elif self._active_flow is not None:
            self._active_flow.select_all()

    def _invert_selection(self) -> None:
        if self._active_listbox is not None:
            lb = self._active_listbox
            row = lb.get_first_child()
            while row is not None:
                if isinstance(row, Gtk.ListBoxRow):
                    if row.is_selected():
                        lb.unselect_row(row)
                    else:
                        lb.select_row(row)
                row = row.get_next_sibling()
        elif self._active_flow is not None:
            fl = self._active_flow
            child = fl.get_first_child()
            while child is not None:
                if isinstance(child, Gtk.FlowBoxChild):
                    if child.is_selected():
                        fl.unselect_child(child)
                    else:
                        fl.select_child(child)
                child = child.get_next_sibling()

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
            win = Aero7ExplorerWindow(app, initial_uri=target, initial_view=self.view_mode, show_preview=self.show_preview_pane)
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
        t = self.i18n.t

        def _on_uri(raw: str) -> None:
            uri = raw.strip()
            if not uri:
                return

            def _done(ok: bool, info: str) -> None:
                if ok:
                    self.navigate(info)
                else:
                    show_aero7_info_dialog(
                        self,
                        title=t("cmd.map_drive_title"),
                        message=t("cmd.map_drive_error", error=info),
                        icon_name="dialog-error",
                        ok_label=t("dlg.ok"),
                    )

            fs.mount_network_location(uri, on_done=_done)

        show_aero7_prompt_dialog(
            self,
            title=t("cmd.map_drive_title"),
            default_text="smb://",
            on_ok=_on_uri,
            prompt_label=t("cmd.map_drive_prompt"),
            icon_name="network-workgroup",
            ok_label=t("dlg.ok"),
            cancel_label=t("dlg.cancel"),
        )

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

    def _copy_selected(self, cut: bool) -> None:
        global _CLIPBOARD_URIS, _CLIPBOARD_IS_CUT
        if not self.selected_entries:
            return
        _CLIPBOARD_URIS = [e.uri for e in self.selected_entries]
        _CLIPBOARD_IS_CUT = cut

    def _launch_progress_op(
        self,
        op_kind: str,
        worker_fn,
        *,
        src_label: str = "",
        dst_label: str = "",
        on_complete=None,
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

        def _cleanup(_w) -> None:
            try:
                self._active_op_dialogs.remove(dlg)
            except ValueError:
                pass

        dlg.connect("destroy", _cleanup)
        dlg.start()
        return dlg

    def _paste_here(self) -> None:
        global _CLIPBOARD_URIS, _CLIPBOARD_IS_CUT
        cur_p = self._current_local_path()
        if not cur_p or not _CLIPBOARD_URIS:
            return
        dest_dir = Path(cur_p)
        if not dest_dir.is_dir():
            return

        uris_snap = list(_CLIPBOARD_URIS)
        is_cut = _CLIPBOARD_IS_CUT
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
            if is_cut and result.moved_uris:
                moved_set = set(result.moved_uris)
                _CLIPBOARD_URIS = [u for u in _CLIPBOARD_URIS if u not in moved_set]
                if not _CLIPBOARD_URIS:
                    _CLIPBOARD_IS_CUT = False
            self.reload()

        self._launch_progress_op(
            "move" if is_cut else "copy",
            lambda ctx: copy_move_worker(src_items, dest_dir, is_cut, ctx),
            src_label=src_label,
            dst_label=dst_label,
            on_complete=_on_done,
        )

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
            def _worker(ctx) -> None:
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
        targets = self.selected_entries if self.selected_entries else list(self.filtered_entries)
        if targets:
            fs.restore_from_trash(targets)
            self.reload()

    def _prompt_text_dialog(
        self,
        title: str,
        default_text: str,
        on_ok,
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
        on_yes,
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

        if self.search_query:
            self.search_entry.set_text("")
            self.search_query = ""

        target_uri = created_path.as_uri()
        self.reload(select_uri=target_uri)
        GLib.idle_add(self._trigger_rename_for_uri, target_uri)

    def _trigger_rename_for_uri(self, target_uri: str) -> bool:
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
        """Delegate to Track E3 Aero7FolderOptionsDialog when present; graceful 2-tab fallback otherwise."""
        if _SharedFolderOptionsDialog is not None:
            _SharedFolderOptionsDialog(
                self,
                self._get_folder_options_state(),
                self.i18n,
                on_apply=self._apply_folder_options,
            )
            return

        t = self.i18n.t
        cur = self._get_folder_options_state()
        dlg = Aero7DialogWindow(
            self,
            title=t("dlg.folder_opts_title"),
            icon_name="folder",
            width=436,
            modal=True,
            resizable=False,
            white_client=False,
        )

        nb = Gtk.Notebook()
        nb.add_css_class("aero7-tabs")
        nb.set_margin_start(8)
        nb.set_margin_end(8)
        nb.set_margin_top(8)
        nb.set_vexpand(True)

        # Tab 1: General
        gen_box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=10)
        gen_box.add_css_class("aero7-dialog-body")
        lbl_click = Gtk.Label(label=t("fopt.click_group"), xalign=0.0)
        lbl_click.add_css_class("aero7-section-title")
        gen_box.append(lbl_click)

        rb_single = Gtk.CheckButton(label=t("fopt.single_click"))
        rb_double = Gtk.CheckButton(label=t("fopt.double_click"))
        rb_double.set_group(rb_single)
        rb_single.set_active(cur.single_click_open)
        rb_double.set_active(not cur.single_click_open)
        gen_box.append(rb_single)
        gen_box.append(rb_double)

        gen_box.append(Gtk.Separator(orientation=Gtk.Orientation.HORIZONTAL))
        lbl_nav = Gtk.Label(label=t("fopt.nav_group"), xalign=0.0)
        lbl_nav.add_css_class("aero7-section-title")
        gen_box.append(lbl_nav)

        chk_nav = Gtk.CheckButton(label=t("cmd.show_nav"))
        chk_nav.set_active(cur.show_nav_pane)
        gen_box.append(chk_nav)

        chk_prev = Gtk.CheckButton(label=t("cmd.show_preview"))
        chk_prev.set_active(cur.show_preview_pane)
        gen_box.append(chk_prev)

        chk_det = Gtk.CheckButton(label=t("cmd.show_details"))
        chk_det.set_active(cur.show_details_pane)
        gen_box.append(chk_det)

        nb.append_page(gen_box, Gtk.Label(label=t("fopt.tab_general")))

        # Tab 2: View
        view_box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8)
        view_box.add_css_class("aero7-dialog-body")
        lbl_adv = Gtk.Label(label=t("fopt.adv_group"), xalign=0.0)
        lbl_adv.add_css_class("aero7-section-title")
        view_box.append(lbl_adv)

        chk_hidden = Gtk.CheckButton(label=t("dlg.folder_opts_show_hidden"))
        chk_hidden.set_active(cur.show_hidden)
        view_box.append(chk_hidden)

        chk_hide_ext = Gtk.CheckButton(label=t("fopt.hide_ext"))
        chk_hide_ext.set_active(cur.hide_extensions)
        view_box.append(chk_hide_ext)

        chk_menu = Gtk.CheckButton(label=t("fopt.always_menu"))
        chk_menu.set_active(cur.show_menu_bar)
        view_box.append(chk_menu)

        chk_status = Gtk.CheckButton(label=t("fopt.show_status"))
        chk_status.set_active(cur.show_status_bar)
        view_box.append(chk_status)

        chk_thumb_ico = Gtk.CheckButton(label=t("fopt.thumb_icon"))
        chk_thumb_ico.set_active(cur.show_file_icon_on_thumb)
        view_box.append(chk_thumb_ico)

        btn_restore = Gtk.Button(label=t("fopt.restore_defaults"))
        btn_restore.add_css_class("aero7-btn")
        btn_restore.set_halign(Gtk.Align.END)

        def _restore_defaults(_b) -> None:
            d = default_folder_options()
            rb_single.set_active(d.single_click_open)
            rb_double.set_active(not d.single_click_open)
            chk_nav.set_active(d.show_nav_pane)
            chk_prev.set_active(d.show_preview_pane)
            chk_det.set_active(d.show_details_pane)
            chk_hidden.set_active(d.show_hidden)
            chk_hide_ext.set_active(d.hide_extensions)
            chk_menu.set_active(d.show_menu_bar)
            chk_status.set_active(d.show_status_bar)
            chk_thumb_ico.set_active(d.show_file_icon_on_thumb)

        btn_restore.connect("clicked", _restore_defaults)
        view_box.append(btn_restore)

        nb.append_page(view_box, Gtk.Label(label=t("fopt.tab_view")))
        dlg.client_box.append(nb)

        def _collect_state() -> FolderOptionsState:
            return FolderOptionsState(
                show_hidden=chk_hidden.get_active(),
                hide_extensions=chk_hide_ext.get_active(),
                show_menu_bar=chk_menu.get_active(),
                show_status_bar=chk_status.get_active(),
                show_nav_pane=chk_nav.get_active(),
                show_details_pane=chk_det.get_active(),
                show_preview_pane=chk_prev.get_active(),
                single_click_open=rb_single.get_active(),
                show_file_icon_on_thumb=chk_thumb_ico.get_active(),
            )

        def apply_opts() -> None:
            self._apply_folder_options(_collect_state())

        def on_ok() -> None:
            apply_opts()
            dlg.close()

        btns = dlg.add_footer_buttons([
            (t("dlg.ok"), on_ok, True),
            (t("dlg.cancel"), dlg.close, False),
            (t("dlg.apply"), apply_opts, False),
        ])
        dlg.present()
        btns[0].grab_focus()

    def _show_about_dialog(self) -> None:
        t = self.i18n.t
        dlg = Aero7DialogWindow(
            self,
            title=t("dlg.about_title"),
            icon_name="system-file-manager",
            width=430,
            modal=True,
            resizable=False,
            white_client=True,
        )

        row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=14)
        row.add_css_class("aero7-dialog-about-banner")
        row.set_vexpand(True)

        ico = make_color_icon("system-file-manager", 48, "aero7-file-icon")
        ico.set_valign(Gtk.Align.START)
        row.append(ico)

        lbl = Gtk.Label(label=t("dlg.about_body"), xalign=0.0)
        lbl.add_css_class("aero7-dialog-message")
        lbl.set_wrap(True)
        lbl.set_max_width_chars(44)
        lbl.set_hexpand(True)
        row.append(lbl)
        dlg.client_box.append(row)

        btns = dlg.add_footer_buttons([(t("dlg.ok"), dlg.close, True)])
        dlg.present()
        btns[0].grab_focus()

    # ------------------------------------------------------------------
    # KEYBOARD SHORTCUTS & LIVE LANGUAGE REFRESH
    # ------------------------------------------------------------------

    def _install_shortcuts(self) -> None:
        key_ctrl = Gtk.EventControllerKey()
        key_ctrl.connect("key-pressed", self._on_window_key)
        key_ctrl.connect("key-released", self._on_window_key_release)
        self.add_controller(key_ctrl)

    def _on_window_key_release(self, _ctrl, keyval: int, _keycode: int, _state: Gdk.ModifierType) -> None:
        if keyval in (Gdk.KEY_Alt_L, Gdk.KEY_Alt_R) and self._alt_only_pressed:
            self._alt_only_pressed = False
            if not self.show_menu_bar:
                self._menu_bar_temp_visible = not self._menu_bar_temp_visible
                self._sync_menu_bar_visibility()

    def _on_window_key(self, _ctrl, keyval: int, _keycode: int, state: Gdk.ModifierType) -> bool:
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

    def _on_lang_changed(self, *_args) -> None:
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

        for arg in argv:
            if arg.startswith("--view="):
                view_mode = arg.split("=", 1)[1].strip()
            elif arg == "--preview":
                show_preview = True
            elif arg == "--menu-bar":
                show_menu_bar = True
            elif arg == "--status-bar":
                show_status_bar = True
            elif not arg.startswith("-"):
                target_uri = arg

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
