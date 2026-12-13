#!/usr/bin/env python3
"""
Aero7 Explorer - 1:1 Native GTK4 Windows 7 Ultimate File Explorer for AlmaLinux 10

Architecture:
  - Native GTK 4.16 + PyGObject + Gio (zero extra dependencies)
  - 60px transparent top Aero glass chrome + 6px 4-sided crystal glass bezels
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
import sys
import urllib.parse
from pathlib import Path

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

APP_ID = "org.aero7.Explorer"
VIEW_MODES = [
    ("extra_large", 128, "view.extra_large"),
    ("large", 80, "view.large"),
    ("medium", 48, "view.medium"),
    ("small", 24, "view.small"),
    ("tiles", 48, "view.tiles"),
    ("details", 16, "view.details"),
]

VIEW_MODE_ICONS: dict[str, str] = {
    "extra_large": "aero7-view-extra-large",
    "large": "aero7-view-large",
    "medium": "aero7-view-medium",
    "small": "aero7-view-small",
    "tiles": "aero7-view-tiles",
    "details": "aero7-view-details",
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


class Aero7ExplorerWindow(Gtk.ApplicationWindow):
    def __init__(
        self,
        app: Gtk.Application,
        initial_uri: str | None = None,
        initial_view: str = "large",
        show_preview: bool = False,
    ) -> None:
        super().__init__(application=app)
        self.set_default_size(1120, 720)
        self.set_size_request(760, 480)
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
        self.show_hidden: bool = False
        self.show_nav_pane: bool = True
        self.show_preview_pane: bool = show_preview
        self.show_details_pane: bool = True
        self.search_query: str = ""

        self.entries: list[fs.FileEntry] = []
        self.filtered_entries: list[fs.FileEntry] = []
        self.selected_entries: list[fs.FileEntry] = []
        self.selected_drive: fs.DriveEntry | None = None
        self._entry_by_widget: dict[Gtk.Widget, fs.FileEntry] = {}
        self._widget_by_uri: dict[str, Gtk.Widget] = {}
        self._active_flow: Gtk.FlowBox | None = None
        self._active_listbox: Gtk.ListBox | None = None
        self._file_monitor: Gio.FileMonitor | None = None
        self._reload_timer_id: int = 0
        self._active_popover: Gtk.Popover | None = None
        self._active_op_dialogs: list[Aero7ProgressDialog] = []
        self.thumbnailer = AsyncThumbnailer()
        self._grid_thumb_gen: int = 0

        # Tree group expanded state
        self.group_expanded = {
            "favorites": True,
            "libraries": True,
            "computer": True,
        }

        # Rubber-band marquee drag state
        self._drag_active: bool = False
        self._drag_start: tuple[float, float] = (0.0, 0.0)
        self._drag_cur: tuple[float, float] = (0.0, 0.0)

        self.connect("close-request", self._on_window_close)
        self._build_ui()
        self._install_shortcuts()
        self.navigate(self.current_uri, record_history=True)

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
        # 1. Top 60px Translucent Aero Glass Titlebar (native Wayland CSD WindowHandle!)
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

        # Fused Windows 7 ExplorerFrame Back / Forward Orbs + Integrated History Dropdown (70x29 compact, HiDPI auto)
        self.nav_bar = Win7NavBar(
            on_back=self.go_back,
            on_forward=self.go_forward,
            on_history=self._show_history_popover,
            show_history=True,
            large=False,
        )
        self.btn_back = self.nav_bar.btn_back
        self.btn_forward = self.nav_bar.btn_forward
        self.btn_history = self.nav_bar.btn_history
        nav_row.append(self.nav_bar)

        # Recessed Translucent Crystal-White Breadcrumb Address Bar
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
        self.btn_refresh.set_child(make_color_icon("aero7-addr-refresh", 15, "aero7-bar-icon"))
        self.btn_refresh.connect("clicked", lambda _b: self.reload())
        self.addr_box.append(self.btn_refresh)
        nav_row.append(self.addr_box)

        # Recessed Translucent Crystal-White Instant Search Box (side-by-side!)
        search_box = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=0)
        search_box.add_css_class("aero7-search-box")
        search_box.set_valign(Gtk.Align.CENTER)

        self.search_entry = Gtk.Entry()
        self.search_entry.add_css_class("aero7-search-entry")
        self.search_entry.set_hexpand(True)
        self.search_entry.set_width_chars(18)
        self.search_entry.connect("changed", self._on_search_changed)
        search_box.append(self.search_entry)

        self.btn_search_icon = Gtk.Button()
        self.btn_search_icon.add_css_class("aero7-search-icon-btn")
        self.btn_search_icon.set_child(make_color_icon("aero7-search-lens", 14, "aero7-bar-icon"))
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
        title_overlay.add_overlay(caption_wrap)

        self.set_titlebar(self.titlebar_handle)

        # 2. Etched Double-Bevel Solid Opaque Client Frame (inset 6px inside 4-sided glass bezel!)
        self.client_frame = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=0)
        self.client_frame.add_css_class("aero7-client-frame")
        self.client_frame.set_vexpand(True)
        self.client_frame.set_hexpand(True)
        self.set_child(self.client_frame)

        # 2a. Iconic Windows 7 Ice-Blue Gloss Command Bar (31px)
        self.command_bar = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=2)
        self.command_bar.add_css_class("aero7-command-bar")
        self.client_frame.append(self.command_bar)

        self.cmd_left_box = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=2)
        self.cmd_left_box.set_hexpand(True)
        self.command_bar.append(self.cmd_left_box)

        self.cmd_right_box = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=2)
        self.command_bar.append(self.cmd_right_box)
        self._build_command_bar_right()

        # 2b. Main Split Area: Left Nav Tree | Center File View | Optional Right Preview Pane
        self.main_paned = Gtk.Paned(orientation=Gtk.Orientation.HORIZONTAL)
        self.main_paned.add_css_class("aero7-main-paned")
        self.main_paned.set_vexpand(True)
        self.main_paned.set_hexpand(True)
        self.main_paned.set_position(204)
        self.main_paned.set_shrink_start_child(False)
        self.main_paned.set_shrink_end_child(False)
        self.client_frame.append(self.main_paned)

        self.nav_scroll = Gtk.ScrolledWindow()
        self.nav_scroll.add_css_class("aero7-nav-scroll")
        self.nav_scroll.set_policy(Gtk.PolicyType.NEVER, Gtk.PolicyType.AUTOMATIC)
        self.nav_scroll.set_size_request(176, -1)
        self.nav_box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=0)
        self.nav_box.add_css_class("aero7-nav-pane")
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

        # 2c. Iconic Windows 7 Bottom Ice-Blue Gloss Details Pane (55px compact Win7 proportions)
        self.details_pane = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=12)
        self.details_pane.add_css_class("aero7-details-pane")
        self.details_pane.set_valign(Gtk.Align.END)
        self.client_frame.append(self.details_pane)

        self.details_icon_box = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL)
        self.details_icon_box.set_valign(Gtk.Align.CENTER)
        self.details_pane.append(self.details_icon_box)

        self.details_meta_box = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=20)
        self.details_meta_box.set_hexpand(True)
        self.details_meta_box.set_valign(Gtk.Align.CENTER)
        self.details_pane.append(self.details_meta_box)

        # 2d. Classic Windows 7 Bottom Status Bar (item count, multi-selection total size, free space)
        self.status_bar = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=0)
        self.status_bar.add_css_class("aero7-status-bar")
        self.status_bar.set_valign(Gtk.Align.END)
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
        self.btn_views.set_child(make_color_icon(icon_name, 16, "aero7-bar-icon"))

    def _sync_preview_icon(self) -> None:
        icon_name = "aero7-preview-pane" if self.show_preview_pane else "aero7-preview-pane-off"
        self.btn_preview.set_child(make_color_icon(icon_name, 16, "aero7-bar-icon"))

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
        self.btn_views_drop.set_child(make_color_icon("aero7-addr-dropdown", 11, "aero7-bar-icon"))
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
        self.btn_help.set_child(make_color_icon("aero7-help-orb", 16, "aero7-bar-icon"))
        self.btn_help.connect("clicked", lambda _b: self._show_about_dialog())
        self.cmd_right_box.append(self.btn_help)

    def _rebuild_command_bar_left(self) -> None:
        while child := self.cmd_left_box.get_first_child():
            self.cmd_left_box.remove(child)

        t = self.i18n.t

        # Always first: "组织" + crisp Win7 dropdown arrow
        btn_org = Gtk.Button()
        btn_org.add_css_class("aero7-cmd-btn")
        org_inner = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=3)
        org_inner.append(Gtk.Label(label=t("cmd.organize")))
        org_arrow = make_color_icon("aero7-addr-dropdown", 11, "aero7-bar-icon")
        org_arrow.set_valign(Gtk.Align.CENTER)
        org_inner.append(org_arrow)
        btn_org.set_child(org_inner)
        btn_org.connect("clicked", self._show_organize_popover)
        self.cmd_left_box.append(btn_org)

        sep = Gtk.Box()
        sep.add_css_class("aero7-cmd-sep")
        self.cmd_left_box.append(sep)

        if self.current_uri == fs.TRASH_URI:
            btn_empty = Gtk.Button(label=t("cmd.empty_trash"))
            btn_empty.add_css_class("aero7-cmd-btn")
            btn_empty.connect("clicked", lambda _b: self._confirm_empty_trash())
            self.cmd_left_box.append(btn_empty)

            restore_lbl = t("cmd.restore_sel") if self.selected_entries else t("cmd.restore_all")
            btn_restore = Gtk.Button(label=restore_lbl)
            btn_restore.add_css_class("aero7-cmd-btn")
            btn_restore.connect("clicked", lambda _b: self._restore_trash_action())
            self.cmd_left_box.append(btn_restore)
        elif self.current_uri == fs.COMPUTER_URI:
            btn_cp = Gtk.Button(label=t("cmd.control_panel"))
            btn_cp.add_css_class("aero7-cmd-btn")
            btn_cp.connect("clicked", lambda _b: fs.open_control_panel())
            self.cmd_left_box.append(btn_cp)
        else:
            if self.selected_entries:
                btn_open = Gtk.Button(label=t("cmd.open"))
                btn_open.add_css_class("aero7-cmd-btn")
                btn_open.connect("clicked", lambda _b: self._open_selected())
                self.cmd_left_box.append(btn_open)

                btn_copy = Gtk.Button(label=t("cmd.copy"))
                btn_copy.add_css_class("aero7-cmd-btn")
                btn_copy.connect("clicked", lambda _b: self._copy_selected(cut=False))
                self.cmd_left_box.append(btn_copy)

                btn_del = Gtk.Button(label=t("cmd.delete"))
                btn_del.add_css_class("aero7-cmd-btn")
                btn_del.connect("clicked", lambda _b: self._delete_selected(permanent=False))
                self.cmd_left_box.append(btn_del)

            cur_path = self._current_local_path()
            if cur_path:
                btn_new = Gtk.Button(label=t("cmd.new_folder"))
                btn_new.add_css_class("aero7-cmd-btn")
                btn_new.connect("clicked", lambda _b: self._create_new_builtin("folder"))
                self.cmd_left_box.append(btn_new)

                btn_term = Gtk.Button(label=t("cmd.open_terminal"))
                btn_term.add_css_class("aero7-cmd-btn")
                btn_term.connect("clicked", lambda _b: fs.open_terminal_in(cur_path))
                self.cmd_left_box.append(btn_term)

            if len(self.selected_entries) == 1:
                btn_props = Gtk.Button(label=t("cmd.properties"))
                btn_props.add_css_class("aero7-cmd-btn")
                btn_props.connect("clicked", lambda _b: self._show_properties_dialog(self.selected_entries[0]))
                self.cmd_left_box.append(btn_props)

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
            exp_btn.set_valign(Gtk.Align.CENTER)
            exp_btn.connect("clicked", lambda _b, k=key: self._toggle_nav_group(k))
            row.append(exp_btn)

            grp_btn = Gtk.Button()
            grp_btn.add_css_class("aero7-nav-group-btn")
            grp_btn.set_hexpand(True)
            grp_btn.set_valign(Gtk.Align.CENTER)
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

        for idx, (lbl, uri, sub_path) in enumerate(crumbs):
            is_last = idx == len(crumbs) - 1
            btn = Gtk.Button(label=lbl)
            btn.add_css_class("aero7-crumb-btn")
            if is_last:
                btn.add_css_class("current")
            btn.connect("clicked", lambda _b, u=uri: self.navigate(u))
            self.crumb_box.append(btn)

            if not is_last or sub_path is not None:
                chev = Gtk.Button(label="▸")
                chev.add_css_class("aero7-crumb-chev")
                chev.connect("clicked", lambda b, sp=sub_path, u=uri: self._show_crumb_dropdown(b, sp, u))
                self.crumb_box.append(chev)

        # Spacer filling rest of address bar so clicking blank space opens path entry
        filler = Gtk.Box()
        filler.set_hexpand(True)
        self.crumb_box.append(filler)

    def _show_crumb_dropdown(self, anchor: Gtk.Widget, local_path: str | None, uri: str) -> None:
        items: list[tuple[str, str, str]] = []
        if uri == fs.COMPUTER_URI:
            hard, rem = fs.list_computer_drives(self.i18n.t("place.root"))
            for d in hard + rem:
                items.append((d.name, d.icon_name, d.uri))
        elif local_path:
            for name, sub_uri in fs.list_subdirectories(local_path):
                items.append((name, "folder", sub_uri))
        if not items:
            return

        pop = self._make_popover(anchor)
        scroll = Gtk.ScrolledWindow()
        scroll.set_policy(Gtk.PolicyType.NEVER, Gtk.PolicyType.AUTOMATIC)
        scroll.set_max_content_height(320)
        scroll.set_propagate_natural_height(True)
        box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=0)
        for name, icon, target_uri in items:
            self._add_menu_item(
                box,
                name,
                lambda u=target_uri: self.navigate(u),
                pop,
                icon_name=icon,
            )
        scroll.set_child(box)
        pop.set_child(scroll)
        anchor.add_css_class("menu-open")
        if isinstance(anchor, Gtk.Button):
            anchor.set_label("▾")

        def _on_crumb_closed(_p: Gtk.Popover) -> None:
            anchor.remove_css_class("menu-open")
            if isinstance(anchor, Gtk.Button):
                anchor.set_label("▸")

        pop.connect("closed", _on_crumb_closed)
        pop.popup()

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
        q = entry.get_text().strip().lower()
        self.search_query = q
        self.btn_search_icon.set_child(
            make_color_icon("aero7-search-clear" if q else "aero7-search-lens", 14, "aero7-bar-icon")
        )
        if self.current_uri != fs.COMPUTER_URI:
            self._apply_filter_and_sort()
            self._render_file_view()
            self._update_details_pane()

    def _on_search_icon_clicked(self, _btn) -> None:
        if self.search_query:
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

    def _render_computer_view(self) -> None:
        self._grid_thumb_gen = self.thumbnailer.begin_generation("grid")
        self._entry_by_widget.clear()
        self._widget_by_uri.clear()
        self._active_flow = None
        self._active_listbox = None
        t = self.i18n.t
        hard, rem = fs.list_computer_drives(t("place.root"))

        page = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=14)
        page.add_css_class("aero7-computer-page")

        def add_section(title_str: str, drives: list[fs.DriveEntry]) -> None:
            if not drives:
                return
            hdr = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=6)
            lbl = Gtk.Label(label=title_str, xalign=0.0)
            lbl.add_css_class("aero7-section-title")
            hdr.append(lbl)
            rule = Gtk.Box()
            rule.add_css_class("aero7-section-rule")
            rule.set_hexpand(True)
            rule.set_valign(Gtk.Align.CENTER)
            hdr.append(rule)
            page.append(hdr)

            flow = Gtk.FlowBox()
            flow.set_selection_mode(Gtk.SelectionMode.NONE)
            flow.set_column_spacing(10)
            flow.set_row_spacing(8)
            flow.set_halign(Gtk.Align.START)

            for drv in drives:
                card = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=10)
                card.add_css_class("aero7-drive-tile")
                card.append(make_color_icon(drv.icon_name, 48, "aero7-file-icon"))

                info_col = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=2)
                info_col.set_valign(Gtk.Align.CENTER)
                name_lbl = Gtk.Label(label=drv.name, xalign=0.0)
                name_lbl.add_css_class("aero7-file-label")
                info_col.append(name_lbl)

                pbar = Gtk.ProgressBar()
                pbar.add_css_class("aero7-drive-bar")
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
                click.connect("pressed", self._on_drive_tile_click, drv, card)
                card.add_controller(click)
                flow.append(card)
            page.append(flow)

        add_section(t("computer.hard_drives", n=len(hard)), hard)
        add_section(t("computer.removable", n=len(rem)), rem)
        self.content_scroll.set_child(page)

    def _on_drive_tile_click(self, _gesture, n_press, _x, _y, drv: fs.DriveEntry, card: Gtk.Widget) -> None:
        self.selected_drive = drv
        self._update_details_pane()
        if n_press == 2:
            self.navigate(drv.uri)

    def _render_file_view(self) -> None:
        self._grid_thumb_gen = self.thumbnailer.begin_generation("grid")
        self._entry_by_widget.clear()
        self._widget_by_uri.clear()
        self._active_flow = None
        self._active_listbox = None
        self.selected_entries = []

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

        if self.view_mode == "details":
            self._render_details_view()
        else:
            self._render_flow_view()

    def _render_flow_view(self) -> None:
        icon_px = dict((m[0], m[1]) for m in VIEW_MODES).get(self.view_mode, 80)
        is_tiles = self.view_mode == "tiles"
        is_small = self.view_mode == "small"

        flow = Gtk.FlowBox()
        flow.add_css_class("aero7-icon-flow")
        flow.set_selection_mode(Gtk.SelectionMode.MULTIPLE)
        flow.set_activate_on_single_click(False)
        flow.set_homogeneous(True)
        flow.set_valign(Gtk.Align.START)
        flow.set_row_spacing(6 if is_small else 10)
        flow.set_column_spacing(8 if is_small else 12)
        flow.set_min_children_per_line(1)
        flow.set_max_children_per_line(18)

        for entry in self.filtered_entries:
            if is_tiles or is_small:
                item = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
                item.set_size_request(210 if is_tiles else 170, -1)
                item.append(self._make_entry_visual(entry, icon_px, scope="grid", generation=self._grid_thumb_gen))
                col = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=1)
                col.set_valign(Gtk.Align.CENTER)
                lbl = Gtk.Label(label=entry.display_name, xalign=0.0)
                lbl.add_css_class("aero7-file-label")
                lbl.set_ellipsize(Pango.EllipsizeMode.END)
                lbl.set_max_width_chars(22)
                col.append(lbl)
                if is_tiles:
                    sub = self.i18n.t(entry.type_key)
                    if not entry.is_dir and entry.size > 0:
                        sub = f"{sub}  ·  {fs.format_size(entry.size)}"
                    slbl = Gtk.Label(label=sub, xalign=0.0)
                    slbl.add_css_class("aero7-file-sublabel")
                    slbl.set_ellipsize(Pango.EllipsizeMode.END)
                    col.append(slbl)
                item.append(col)
            else:
                cell_w = max(84, icon_px + 26)
                item = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=4)
                item.set_size_request(cell_w, -1)
                item.set_halign(Gtk.Align.CENTER)
                vis = self._make_entry_visual(entry, icon_px, scope="grid", generation=self._grid_thumb_gen)
                vis.set_halign(Gtk.Align.CENTER)
                item.append(vis)

                lbl = Gtk.Label(label=entry.display_name)
                lbl.add_css_class("aero7-file-label")
                lbl.set_justify(Gtk.Justification.CENTER)
                lbl.set_wrap(True)
                lbl.set_wrap_mode(Pango.WrapMode.WORD_CHAR)
                lbl.set_lines(2)
                lbl.set_ellipsize(Pango.EllipsizeMode.END)
                lbl.set_max_width_chars(14 if icon_px >= 80 else 12)
                item.append(lbl)

            child = Gtk.FlowBoxChild()
            child.set_child(item)
            self._entry_by_widget[child] = entry
            self._widget_by_uri[entry.uri] = child

            # Right-click context menu on item
            rc = Gtk.GestureClick()
            rc.set_button(3)
            rc.connect("pressed", self._on_item_right_click, entry, flow, child)
            child.add_controller(rc)

            flow.append(child)

        flow.connect("selected-children-changed", self._on_flow_selection_changed)
        flow.connect("child-activated", self._on_flow_activated)
        self._active_flow = flow
        self.content_scroll.set_child(flow)

    def _make_thumb_frame(
        self,
        tex: Gdk.Texture,
        target_px: int,
        *,
        is_video: bool = False,
        expand_v: bool = False,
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
            icon_px >= 42
            and not entry.is_dir
            and entry.path
            and classify_media_kind(entry.path, entry.content_type) is not None
        ):
            is_vid = is_video_file(entry.path, entry.content_type)
            cached_tex = self.thumbnailer.lookup_memory(entry.path, entry.mtime, icon_px)
            if cached_tex is not None:
                return self._make_thumb_frame(cached_tex, icon_px, is_video=is_vid)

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
                    frame = self._make_thumb_frame(tex, icon_px, is_video=is_vid)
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

    def _render_details_view(self) -> None:
        t = self.i18n.t
        wrapper = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=0)

        # Sortable crisp Win7 Column Headers (aligned to row column geometry)
        hdr = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=0)
        hdr.add_css_class("aero7-details-header")
        cols = [
            ("name", t("col.name"), True, 200),
            ("mtime", t("col.modified"), False, 138),
            ("type", t("col.type"), False, 128),
            ("size", t("col.size"), False, 88),
        ]
        for key, label, expand, min_w in cols:
            arrow = (" ▲" if self.sort_asc else " ▼") if self.sort_by == key else ""
            btn = Gtk.Button(label=f"{label}{arrow}")
            btn.add_css_class("aero7-col-btn")
            btn.add_css_class(f"col-{key}")
            if self.sort_by == key:
                btn.add_css_class("sorted")
            hdr_lbl = btn.get_child()
            if hdr_lbl is not None:
                hdr_lbl.set_xalign(0.0 if key != "size" else 1.0)
                hdr_lbl.set_valign(Gtk.Align.CENTER)
            btn.set_size_request(min_w, -1)
            btn.set_hexpand(expand)
            btn.set_halign(Gtk.Align.FILL)
            btn.connect("clicked", lambda _b, k=key: self._toggle_sort(k))
            hdr.append(btn)
        wrapper.append(hdr)

        lb = Gtk.ListBox()
        lb.add_css_class("aero7-details-list")
        lb.set_selection_mode(Gtk.SelectionMode.MULTIPLE)
        lb.set_activate_on_single_click(False)

        for entry in self.filtered_entries:
            row_box = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=0)
            row_box.set_valign(Gtk.Align.CENTER)

            name_cell = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=6)
            name_cell.set_hexpand(True)
            name_cell.set_size_request(192, -1)
            name_cell.set_valign(Gtk.Align.CENTER)
            name_cell.set_margin_start(2)
            name_cell.set_margin_end(6)
            eico = make_color_icon(entry.icon_name, 16, "aero7-nav-icon")
            eico.set_valign(Gtk.Align.CENTER)
            name_cell.append(eico)
            nlbl = Gtk.Label(label=entry.display_name, xalign=0.0)
            nlbl.add_css_class("aero7-file-label")
            nlbl.set_valign(Gtk.Align.CENTER)
            nlbl.set_ellipsize(Pango.EllipsizeMode.END)
            name_cell.append(nlbl)
            row_box.append(name_cell)

            mlbl = Gtk.Label(label=fs.format_mtime(entry.mtime), xalign=0.0)
            mlbl.add_css_class("aero7-file-sublabel")
            mlbl.add_css_class("aero7-details-cell")
            mlbl.set_valign(Gtk.Align.CENTER)
            mlbl.set_size_request(138, -1)
            mlbl.set_ellipsize(Pango.EllipsizeMode.END)
            row_box.append(mlbl)

            tlbl = Gtk.Label(label=t(entry.type_key), xalign=0.0)
            tlbl.add_css_class("aero7-file-sublabel")
            tlbl.add_css_class("aero7-details-cell")
            tlbl.set_valign(Gtk.Align.CENTER)
            tlbl.set_size_request(128, -1)
            tlbl.set_ellipsize(Pango.EllipsizeMode.END)
            row_box.append(tlbl)

            sz_txt = "" if entry.is_dir else fs.format_size(entry.size)
            slbl = Gtk.Label(label=sz_txt, xalign=1.0)
            slbl.add_css_class("aero7-file-sublabel")
            slbl.add_css_class("aero7-details-cell-size")
            slbl.set_valign(Gtk.Align.CENTER)
            slbl.set_size_request(80, -1)
            slbl.set_ellipsize(Pango.EllipsizeMode.END)
            row_box.append(slbl)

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
        self._active_flow = None
        self._active_listbox = lb
        wrapper.append(lb)
        self.content_scroll.set_child(wrapper)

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
        if self.current_uri == fs.COMPUTER_URI or self.view_mode == "details":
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
        if isinstance(self._active_flow, Gtk.FlowBox) and isinstance(widget, Gtk.FlowBoxChild):
            self._active_flow.unselect_all()
            self._active_flow.select_child(widget)
        elif isinstance(self._active_listbox, Gtk.ListBox) and isinstance(widget, Gtk.ListBoxRow):
            self._active_listbox.unselect_all()
            self._active_listbox.select_row(widget)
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
            if isinstance(self._active_flow, Gtk.FlowBox) and isinstance(widget, Gtk.FlowBoxChild):
                self._active_flow.select_child(widget)
                restored.append(entry)
            elif isinstance(self._active_listbox, Gtk.ListBox) and isinstance(widget, Gtk.ListBoxRow):
                self._active_listbox.select_row(widget)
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

        def add_primary_col(primary: str, subtitle: str | None = None, *, max_chars: int = 28) -> None:
            col = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=2)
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
            grid.set_column_spacing(6)
            grid.set_row_spacing(2)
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
                hard, rem = fs.list_computer_drives(t("place.root"))
                total_d = len(hard) + len(rem)
                cnt_txt = t("details.one_item") if total_d == 1 else t("details.items", n=total_d)
                add_primary_col(cnt_txt, t("nav.computer"))
            return

        # Case 2: Single file/folder selected (compact dual-column metadata layout)
        if len(self.selected_entries) == 1:
            e = self.selected_entries[0]
            is_media_thumb = (
                not e.is_dir
                and bool(e.path)
                and classify_media_kind(e.path, e.content_type) is not None
            )
            icon_px = 44 if is_media_thumb else 48
            self.details_icon_box.append(self._make_entry_visual(e, icon_px, scope="details", generation=details_gen))
            add_primary_col(e.display_name, t(e.type_key))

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
        title = Gtk.Label(label=e.display_name, xalign=0.0)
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
        pop = self._make_popover(anchor)
        box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=0)

        seen_uris: set[str] = set()
        # Show visited history locations first (most recent on top)
        for idx in range(len(self.history) - 1, -1, -1):
            uri = self.history[idx]
            if uri in seen_uris:
                continue
            seen_uris.add(uri)
            self._add_menu_item(
                box,
                self._display_name_for_uri(uri),
                lambda i=idx: self._jump_history(i),
                pop,
                icon_name=self._icon_for_uri(uri),
                active=(idx == self.history_idx),
            )

        # Quick standard Windows 7 locations below a crisp separator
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
                self._add_menu_sep(box)
            for uri in extras:
                self._add_menu_item(
                    box,
                    self._display_name_for_uri(uri),
                    lambda u=uri: self.navigate(u),
                    pop,
                    icon_name=self._icon_for_uri(uri),
                    active=(uri == self.current_uri),
                )

        pop.set_child(box)
        anchor.add_css_class("menu-open")
        pop.connect("closed", lambda _p: anchor.remove_css_class("menu-open"))
        pop.popup()

    def _jump_history(self, idx: int) -> None:
        if 0 <= idx < len(self.history):
            self.history_idx = idx
            self.navigate(self.history[idx], record_history=False)

    def _show_organize_popover(self, anchor: Gtk.Widget) -> None:
        """Authentic 1:1 Windows 7 Ultimate 'Organize' dropdown menu + cascading 'Layout' submenu."""
        t = self.i18n.t
        pop = self._make_popover(anchor, extra_class="aero7-organize-popover")
        box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=0)

        has_sel = bool(self.selected_entries)
        can_edit = has_sel and self.current_uri != fs.TRASH_URI
        can_paste = bool(_CLIPBOARD_URIS and self._current_local_path())
        can_rename = len(self.selected_entries) == 1 and self.current_uri != fs.TRASH_URI
        can_props = len(self.selected_entries) == 1
        can_select_all = self.current_uri != fs.COMPUTER_URI

        layout_sub: list[Gtk.Popover | None] = [None]

        def close_layout_sub() -> None:
            sp = layout_sub[0]
            if sp is not None:
                try:
                    sp.popdown()
                    sp.unparent()
                except Exception:
                    pass
                layout_sub[0] = None

        def open_layout_sub(parent_btn: Gtk.Button) -> None:
            if layout_sub[0] is not None:
                return
            sp = Gtk.Popover()
            sp.add_css_class("aero7-popover")
            sp.add_css_class("aero7-submenu-popover")
            sp.set_has_arrow(False)
            sp.set_autohide(False)
            sp.set_position(Gtk.PositionType.RIGHT)
            sp.set_halign(Gtk.Align.START)
            sp.set_parent(parent_btn)

            sbox = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=0)

            def run_sub(fn) -> None:
                close_layout_sub()
                pop.popdown()
                fn()

            self._add_menu_item(
                sbox, t("cmd.show_details"), lambda: run_sub(self._toggle_details_pane), sp,
                checked=self.show_details_pane,
            )
            self._add_menu_item(
                sbox, t("cmd.show_preview"),
                lambda: run_sub(lambda: self.btn_preview.set_active(not self.show_preview_pane)),
                sp,
                checked=self.show_preview_pane,
            )
            self._add_menu_item(
                sbox, t("cmd.show_nav"), lambda: run_sub(self._toggle_nav_pane), sp,
                checked=self.show_nav_pane,
            )
            sp.set_child(sbox)
            layout_sub[0] = sp
            sp.popup()

        # 1. Edit block: Cut, Copy, Paste, Undo, Redo (matching Win7 Ultimate Organize exactly)
        self._add_menu_item(
            box, t("cmd.cut"), lambda: self._copy_selected(cut=True), pop,
            icon_name="aero7-cmd-cut", sensitive=can_edit, on_hover=close_layout_sub,
        )
        self._add_menu_item(
            box, t("cmd.copy"), lambda: self._copy_selected(cut=False), pop,
            icon_name="aero7-cmd-copy", sensitive=can_edit, on_hover=close_layout_sub,
        )
        self._add_menu_item(
            box, t("cmd.paste"), self._paste_here, pop,
            icon_name="aero7-cmd-paste", sensitive=can_paste, on_hover=close_layout_sub,
        )
        self._add_menu_item(
            box, t("cmd.undo"), None, pop, sensitive=False, on_hover=close_layout_sub,
        )
        self._add_menu_item(
            box, t("cmd.redo"), None, pop, sensitive=False, on_hover=close_layout_sub,
        )
        self._add_menu_sep(box)

        # 2. Selection block
        self._add_menu_item(
            box, t("cmd.select_all"), self._select_all, pop,
            sensitive=can_select_all, on_hover=close_layout_sub,
        )
        self._add_menu_sep(box)

        # 3. Layout submenu + Folder & Search Options
        layout_btn_ref: list[Gtk.Button | None] = [None]
        layout_btn = self._add_menu_item(
            box, t("cmd.layout"),
            lambda: open_layout_sub(layout_btn_ref[0]) if layout_btn_ref[0] is not None else None,
            pop,
            icon_name="aero7-cmd-layout",
            submenu_arrow=True,
            on_hover=lambda: open_layout_sub(layout_btn_ref[0]) if layout_btn_ref[0] is not None else None,
        )
        layout_btn_ref[0] = layout_btn
        self._add_menu_item(
            box, t("cmd.folder_options"), self._show_folder_options_dialog, pop,
            on_hover=close_layout_sub,
        )
        self._add_menu_sep(box)

        # 4. File item actions: Delete (Win7 red X), Rename, Properties
        self._add_menu_item(
            box, t("cmd.delete"), lambda: self._delete_selected(False), pop,
            icon_name="aero7-cmd-delete-x", sensitive=has_sel, on_hover=close_layout_sub,
        )
        self._add_menu_item(
            box, t("cmd.rename"), self._prompt_rename, pop,
            sensitive=can_rename, on_hover=close_layout_sub,
        )
        self._add_menu_item(
            box, t("cmd.properties"),
            lambda: self._show_properties_dialog(self.selected_entries[0]) if self.selected_entries else None,
            pop,
            sensitive=can_props, on_hover=close_layout_sub,
        )
        self._add_menu_sep(box)

        # 5. Close window
        self._add_menu_item(
            box, t("cmd.close"), self.close, pop, on_hover=close_layout_sub,
        )

        pop.set_child(box)
        anchor.add_css_class("menu-open")
        pop.connect("closed", lambda _p: (close_layout_sub(), anchor.remove_css_class("menu-open")))
        pop.popup()

    def _show_view_slider_popover(self, anchor: Gtk.Widget) -> None:
        """Authentic Windows 7 Explorer View-Mode Vertical Slider Popover!"""
        t = self.i18n.t
        pop = self._make_popover(anchor, extra_class="aero7-view-popover")
        outer = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=4)

        # Left vertical slider (0..5 matching VIEW_MODES top-to-bottom)
        cur_idx = next((i for i, m in enumerate(VIEW_MODES) if m[0] == self.view_mode), 1)
        scale = Gtk.Scale.new_with_range(Gtk.Orientation.VERTICAL, 0, len(VIEW_MODES) - 1, 1)
        scale.set_draw_value(False)
        scale.set_size_request(24, 156)
        scale.set_value(cur_idx)
        for i in range(len(VIEW_MODES)):
            scale.add_mark(i, Gtk.PositionType.RIGHT, None)
        scale.connect("value-changed", lambda sc: self._set_view_mode(VIEW_MODES[int(round(sc.get_value()))][0]))
        outer.append(scale)

        # Right mode buttons with authentic Windows 7 view icons
        col = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=0)
        for mode_id, _px, i18n_key in VIEW_MODES:
            active = mode_id == self.view_mode
            self._add_menu_item(
                col,
                t(i18n_key),
                lambda m=mode_id: self._set_view_mode(m),
                pop,
                icon_name=VIEW_MODE_ICONS.get(mode_id),
                radio=True,
                active=active,
            )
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
        order = ["large", "medium", "details", "tiles", "extra_large", "small"]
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
        if self.current_uri == fs.COMPUTER_URI:
            return
        self._show_context_menu(self.content_scroll, x, y, on_item=False)

    def _show_context_menu(self, anchor: Gtk.Widget, x: float, y: float, on_item: bool) -> None:
        t = self.i18n.t
        pop = self._make_popover(anchor)
        rect = Gdk.Rectangle()
        rect.x, rect.y, rect.width, rect.height = int(x), int(y), 1, 1
        pop.set_pointing_to(rect)

        box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=0)
        if on_item and self.selected_entries:
            if self.current_uri == fs.TRASH_URI:
                self._add_menu_item(box, t("cmd.restore_sel"), self._restore_trash_action, pop)
                self._add_menu_item(box, t("cmd.delete_perm"), lambda: self._delete_selected(True), pop, icon_name="aero7-cmd-delete-x")
            else:
                self._add_menu_item(box, t("cmd.open"), self._open_selected, pop, active=True)
                if len(self.selected_entries) == 1 and self.selected_entries[0].is_dir and self.selected_entries[0].path:
                    self._add_menu_item(box, t("cmd.open_terminal"), lambda: fs.open_terminal_in(self.selected_entries[0].path), pop, icon_name="utilities-terminal")
                self._add_menu_sep(box)
                self._add_menu_item(box, t("cmd.cut"), lambda: self._copy_selected(True), pop, icon_name="aero7-cmd-cut", shortcut="Ctrl+X")
                self._add_menu_item(box, t("cmd.copy"), lambda: self._copy_selected(False), pop, icon_name="aero7-cmd-copy", shortcut="Ctrl+C")
                if len(self.selected_entries) == 1:
                    self._add_menu_item(box, t("cmd.rename"), self._prompt_rename, pop, icon_name="aero7-cmd-rename", shortcut="F2")
                self._add_menu_item(box, t("cmd.delete"), lambda: self._delete_selected(False), pop, icon_name="aero7-cmd-delete-x", shortcut="Del")
                local_sel = [e for e in self.selected_entries if e.path]
                if local_sel:
                    self._add_menu_sep(box)
                    self._add_menu_item(
                        box,
                        t("cmd.compress_zip"),
                        self._compress_selected_to_zip,
                        pop,
                        icon_name="application-x-archive",
                    )
                    if (
                        len(self.selected_entries) == 1
                        and not self.selected_entries[0].is_dir
                        and self.selected_entries[0].path
                        and arch.is_supported_archive(self.selected_entries[0].path)
                    ):
                        arc_path = self.selected_entries[0].path
                        sub_name = arch.archive_extract_folder_name(Path(arc_path))
                        self._add_menu_item(
                            box,
                            t("cmd.extract_here"),
                            lambda p=arc_path: self._extract_archive(p, to_subfolder=False),
                            pop,
                            icon_name="application-x-archive",
                        )
                        self._add_menu_item(
                            box,
                            t("cmd.extract_subfolder", name=sub_name),
                            lambda p=arc_path: self._extract_archive(p, to_subfolder=True),
                            pop,
                            icon_name="folder",
                        )
                if len(self.selected_entries) == 1:
                    self._add_menu_sep(box)
                    self._add_menu_item(box, t("cmd.properties"), lambda: self._show_properties_dialog(self.selected_entries[0]), pop)
        else:
            new_sub: list[Gtk.Popover | None] = [None]

            def close_new_sub() -> None:
                sp = new_sub[0]
                if sp is not None:
                    try:
                        sp.popdown()
                        sp.unparent()
                    except Exception:
                        pass
                    new_sub[0] = None

            def open_new_sub(parent_btn: Gtk.Button) -> None:
                if new_sub[0] is not None:
                    return
                sp = Gtk.Popover()
                sp.add_css_class("aero7-popover")
                sp.add_css_class("aero7-submenu-popover")
                sp.set_has_arrow(False)
                sp.set_autohide(False)
                sp.set_position(Gtk.PositionType.RIGHT)
                sp.set_halign(Gtk.Align.START)
                sp.set_parent(parent_btn)

                sbox = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=0)

                def run_new(fn) -> None:
                    close_new_sub()
                    pop.popdown()
                    fn()

                # Built-in Windows 7 + Linux power-user creation items
                self._add_menu_item(
                    sbox,
                    t("new.folder"),
                    lambda: run_new(lambda: self._create_new_builtin("folder")),
                    sp,
                    icon_name="folder",
                    shortcut="Ctrl+Shift+N",
                )
                self._add_menu_item(
                    sbox,
                    t("new.desktop_shortcut"),
                    lambda: run_new(lambda: self._create_new_builtin("desktop")),
                    sp,
                    icon_name="application-x-executable",
                )
                self._add_menu_sep(sbox)
                self._add_menu_item(
                    sbox,
                    t("new.text_doc"),
                    lambda: run_new(lambda: self._create_new_builtin("txt")),
                    sp,
                    icon_name="text-x-generic",
                )
                self._add_menu_item(
                    sbox,
                    t("new.markdown_doc"),
                    lambda: run_new(lambda: self._create_new_builtin("md")),
                    sp,
                    icon_name="org.gnome.TextEditor",
                )
                self._add_menu_item(
                    sbox,
                    t("new.shell_script"),
                    lambda: run_new(lambda: self._create_new_builtin("sh")),
                    sp,
                    icon_name="text-x-script",
                )

                # Dynamic XDG user templates (~/Templates or XDG_TEMPLATES_DIR)
                user_templates = fs.list_xdg_templates(limit=24)
                if user_templates:
                    self._add_menu_sep(sbox)
                    for tmpl in user_templates:
                        self._add_menu_item(
                            sbox,
                            tmpl.name,
                            lambda tp=tmpl.path: run_new(lambda p=tp: self._create_new_from_template(p)),
                            sp,
                            icon_name=tmpl.icon_name,
                        )

                if len(user_templates) > 8:
                    sc = Gtk.ScrolledWindow()
                    sc.add_css_class("aero7-submenu-scroll")
                    sc.set_policy(Gtk.PolicyType.NEVER, Gtk.PolicyType.AUTOMATIC)
                    sc.set_propagate_natural_height(True)
                    sc.set_max_content_height(420)
                    sc.set_child(sbox)
                    sp.set_child(sc)
                else:
                    sp.set_child(sbox)

                new_sub[0] = sp
                sp.popup()

            self._add_menu_item(
                box, t("tip.refresh"), self.reload, pop,
                icon_name="aero7-addr-refresh", shortcut="F5", on_hover=close_new_sub,
            )
            cur_p = self._current_local_path()
            if cur_p:
                self._add_menu_sep(box)
                self._add_menu_item(
                    box, t("cmd.paste"), self._paste_here, pop,
                    icon_name="aero7-cmd-paste", shortcut="Ctrl+V",
                    sensitive=bool(_CLIPBOARD_URIS), on_hover=close_new_sub,
                )
                self._add_menu_sep(box)
                new_btn_ref: list[Gtk.Button | None] = [None]
                new_btn = self._add_menu_item(
                    box,
                    t("cmd.new"),
                    lambda: open_new_sub(new_btn_ref[0]) if new_btn_ref[0] is not None else None,
                    pop,
                    submenu_arrow=True,
                    on_hover=lambda: open_new_sub(new_btn_ref[0]) if new_btn_ref[0] is not None else None,
                )
                new_btn_ref[0] = new_btn
                self._add_menu_sep(box)
                self._add_menu_item(
                    box, t("cmd.open_terminal"), lambda: fs.open_terminal_in(cur_p), pop,
                    icon_name="utilities-terminal", on_hover=close_new_sub,
                )
            self._add_menu_sep(box)
            for skey, lbl_key in (("name", "sort.name"), ("mtime", "sort.modified"), ("type", "sort.type"), ("size", "sort.size")):
                self._add_menu_item(
                    box,
                    f"{t('sort.by')}: {t(lbl_key)}",
                    lambda k=skey: self._toggle_sort(k),
                    pop,
                    radio=True,
                    active=(self.sort_by == skey),
                    on_hover=close_new_sub,
                )
            pop.connect("closed", lambda _p: close_new_sub())

        pop.set_child(box)
        pop.popup()

    # ------------------------------------------------------------------
    # FILE OPERATIONS & WINDOWS 7 STYLE DIALOGS
    # ------------------------------------------------------------------

    def _toggle_nav_pane(self) -> None:
        self.show_nav_pane = not self.show_nav_pane
        self.nav_scroll.set_visible(self.show_nav_pane)

    def _toggle_details_pane(self) -> None:
        self.show_details_pane = not self.show_details_pane
        self._update_details_pane()

    def _toggle_hidden(self) -> None:
        self.show_hidden = not self.show_hidden
        self.reload()

    def _select_all(self) -> None:
        if self.view_mode == "details" and hasattr(self, "_active_listbox") and self._active_listbox:
            self._active_listbox.select_all()
        elif hasattr(self, "_active_flow") and self._active_flow:
            self._active_flow.select_all()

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

    def _show_folder_options_dialog(self) -> None:
        """Authentic Windows 7 'Folder Options' Aero7DialogWindow."""
        t = self.i18n.t
        dlg = Aero7DialogWindow(
            self,
            title=t("dlg.folder_opts_title"),
            icon_name="folder",
            width=408,
            modal=True,
            resizable=False,
            white_client=True,
        )

        body = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=10)
        body.add_css_class("aero7-dialog-body")
        body.set_vexpand(True)

        hdr1 = Gtk.Label(label=t("dlg.folder_opts_hidden_hdr"), xalign=0.0)
        hdr1.add_css_class("aero7-section-title")
        body.append(hdr1)

        chk_hidden = Gtk.CheckButton(label=t("dlg.folder_opts_show_hidden"))
        chk_hidden.set_active(self.show_hidden)
        body.append(chk_hidden)

        body.append(Gtk.Separator(orientation=Gtk.Orientation.HORIZONTAL))

        hdr2 = Gtk.Label(label=t("dlg.folder_opts_panes_hdr"), xalign=0.0)
        hdr2.add_css_class("aero7-section-title")
        body.append(hdr2)

        chk_nav = Gtk.CheckButton(label=t("cmd.show_nav"))
        chk_nav.set_active(self.show_nav_pane)
        body.append(chk_nav)

        chk_prev = Gtk.CheckButton(label=t("cmd.show_preview"))
        chk_prev.set_active(self.show_preview_pane)
        body.append(chk_prev)

        chk_det = Gtk.CheckButton(label=t("cmd.show_details"))
        chk_det.set_active(self.show_details_pane)
        body.append(chk_det)

        dlg.client_box.append(body)

        def apply_opts() -> None:
            need_reload = (chk_hidden.get_active() != self.show_hidden)
            self.show_hidden = chk_hidden.get_active()
            if chk_nav.get_active() != self.show_nav_pane:
                self._toggle_nav_pane()
            if chk_prev.get_active() != self.show_preview_pane:
                self.btn_preview.set_active(chk_prev.get_active())
            if chk_det.get_active() != self.show_details_pane:
                self._toggle_details_pane()
            if need_reload:
                self.reload()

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
        self.add_controller(key_ctrl)

    def _on_window_key(self, _ctrl, keyval: int, _keycode: int, state: Gdk.ModifierType) -> bool:
        focus = self.get_focus()
        in_text = isinstance(focus, (Gtk.Entry, Gtk.Text, Gtk.TextView))
        ctrl = bool(state & Gdk.ModifierType.CONTROL_MASK)
        alt = bool(state & Gdk.ModifierType.ALT_MASK)
        shift = bool(state & Gdk.ModifierType.SHIFT_MASK)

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

        for arg in argv:
            if arg.startswith("--view="):
                view_mode = arg.split("=", 1)[1].strip()
            elif arg == "--preview":
                show_preview = True
            elif not arg.startswith("-"):
                target_uri = arg

        win = Aero7ExplorerWindow(self, initial_uri=target_uri, initial_view=view_mode, show_preview=show_preview)
        win.present()
        return 0


def main() -> int:
    app = Aero7ExplorerApp()
    return app.run(sys.argv)


if __name__ == "__main__":
    raise SystemExit(main())
