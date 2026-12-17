#!/usr/bin/env python3
"""
Aero7 Desktop Gadgets Suite (org.aero7.Gadgets)
1:1 Native GTK 4.16 + PyGObject + Cairo Windows 7 Ultimate Desktop Gadgets Gallery,
Showcase Strip, and 5 Floating Cairo Glass Gadgets for AlmaLinux 10.

CLI Modes:
  aero7-gadgets                           Open Windows 7 Desktop Gadgets Gallery
  aero7-gadgets --gallery                 Open Windows 7 Desktop Gadgets Gallery
  aero7-gadgets --launch-gadget clock|cpu|calendar|notes|slideshow|all
                                          Launch one, comma-separated, or all floating gadgets
  aero7-gadgets --gadget=clock|cpumeter|calendar|notes|slideshow|all
                                          Alias for --launch-gadget
  aero7-gadgets --showcase                Open vertical frameless glass Showcase Strip
  aero7-gadgets --restore                 Restore active gadgets from ~/.config/aero7-gadgets.json
"""

from __future__ import annotations

import datetime
import signal
import sys
from pathlib import Path
from typing import Any

import cairo
import gi

gi.require_version("Gtk", "4.0")
gi.require_version("Gdk", "4.0")
gi.require_version("Gio", "2.0")

from gi.repository import Gdk, Gio, GLib, Gtk, Pango  # noqa: E402

_HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(_HERE.parent))
sys.path.insert(0, str(_HERE))
from common.aero7_window import (  # noqa: E402
    Aero7AppWindow,
    BaseI18n,
    Win32MenuPopover,
    ensure_aero7_css,
    load_aero7_gsettings,
    make_color_icon,
)
from common.aero7_dwm_bridge import (  # noqa: E402
    AeroDwmWindowController,
    DWM_FLAG_DISABLE_PEEK,
    DWM_FLAG_SKIP_TASKBAR,
    build_window_flags,
)
from gadgets_core import (  # noqa: E402
    AUTOSTART_DESKTOP_PATH,
    CPU_STYLE_COUNT,
    GADGET_ALIASES,
    GADGET_ORDER,
    is_autostart_enabled,
    normalize_slideshow_interval,
    parse_gadgets_cli_args,
    set_autostart_enabled,
    should_enable_dwm_blur_behind,
)
from gadget_widgets import (  # noqa: E402
    CLOCK_FACE_COUNT,
    FLOAT_TITLE_TAG,
    GADGET_STRINGS,
    GADGETS_CSS_PATH,
    Aero7GadgetsConfig,
    CalendarGadget,
    ClockGadget,
    CpuMeterGadget,
    CurrencyGadget,
    FeedHeadlinesGadget,
    FloatingGadgetWindow,
    GadgetHoverContainer,
    PicturePuzzleGadget,
    SlideShowGadget,
    StickyNoteGadget,
    StickyNotesStore,
    WeatherGadget,
    draw_calendar_compact,
    draw_clock_artwork,
    draw_cpumeter_artwork,
    draw_currency_artwork,
    draw_feeds_artwork,
    draw_puzzle_artwork,
    draw_slideshow_preview_artwork,
    draw_sticky_preview_artwork,
    draw_weather_artwork,
    get_clock_now,
    get_metrics_reader,
)

APP_ID = "org.aero7.Gadgets"


# ---------------------------------------------------------------------------
# Windows 7 Desktop Gadget Showcase Strip (--showcase)
# ---------------------------------------------------------------------------


class ShowcaseStripWindow(Gtk.ApplicationWindow):
    """
    Single vertical frameless translucent glass column holding all 5 gadgets
    stacked neatly together — ideal for Wayland sidebar docking & visual showcase.
    """

    def __init__(self, app: "Aero7GadgetsApp") -> None:
        ensure_aero7_css(GADGETS_CSS_PATH)
        super().__init__(application=app)
        self.app_ref = app
        self.i18n = app.i18n

        self.set_decorated(False)
        self.set_resizable(False)
        self.add_css_class("aero7-gadget-float")
        self._dwm_controller = AeroDwmWindowController(
            self,
            extended_margins=None,
            blur_behind=True,
            window_flags=DWM_FLAG_SKIP_TASKBAR | DWM_FLAG_DISABLE_PEEK,
            corner_radius=8,
            apply_native_glass_css=True,
        )

        # Subtle frosted glass sidebar column
        self.column = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=6)
        self.column.add_css_class("aero7-showcase-column")

        # Top slim draggable Aero glass grip bar with quick Gallery + Close buttons
        top_bar = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=5)
        top_bar.add_css_class("aero7-showcase-topbar")

        top_bar.append(make_color_icon("aero7-gadgets", 14, "aero7-app-icon", fallback="preferences-desktop-wallpaper"))

        self.grip_label = Gtk.Label(label="Aero7", xalign=0.0)
        self.grip_label.add_css_class("aero7-showcase-grip")
        self.grip_label.set_hexpand(True)
        top_bar.append(self.grip_label)

        self.btn_gallery = Gtk.Button(label="⊞")
        self.btn_gallery.add_css_class("aero7-pill-btn")
        self.btn_gallery.connect("clicked", lambda _b: self.app_ref.open_gallery())
        top_bar.append(self.btn_gallery)

        self.btn_close = Gtk.Button(label="×")
        self.btn_close.add_css_class("aero7-pill-btn")
        self.btn_close.add_css_class("close")
        self.btn_close.connect("clicked", lambda _b: self.close())
        top_bar.append(self.btn_close)

        top_handle = Gtk.WindowHandle()
        top_handle.set_child(top_bar)
        self.column.append(top_handle)

        # 1. Clock Gadget
        self.clock_gadget = ClockGadget(
            self.i18n,
            face_index=app.config.clock_face,
            clock_name=app.config.clock_name,
            timezone_name=app.config.clock_timezone,
            show_seconds=app.config.clock_show_seconds,
            size=138,
            on_face_changed=app.on_clock_face_changed,
            on_options_changed=app.on_clock_options_changed,
            on_open_gallery=app.open_gallery,
            on_close=self.close,
        )
        self.clock_host = GadgetHoverContainer(
            self.clock_gadget,
            self.i18n,
            gadget_kind="clock",
            wrap_window_handle=True,
            show_close=False,
            on_options=self.clock_gadget.open_options_dialog,
        )
        self.clock_host.set_halign(Gtk.Align.CENTER)
        self.column.append(self.clock_host)

        # 2. CPU Meter Gadget
        self.cpu_gadget = CpuMeterGadget(
            self.i18n,
            style_index=app.config.cpu_style,
            width=150,
            height=124,
            on_style_changed=app.on_cpu_style_changed,
            on_open_gallery=app.open_gallery,
            on_close=self.close,
        )
        self.cpu_host = GadgetHoverContainer(
            self.cpu_gadget,
            self.i18n,
            gadget_kind="cpumeter",
            wrap_window_handle=True,
            show_close=False,
            on_toggle_size=self.cpu_gadget.toggle_large_size,
            on_options=self.cpu_gadget.cycle_style,
        )
        self.cpu_host.set_halign(Gtk.Align.CENTER)
        self.column.append(self.cpu_host)

        # 3. Calendar Gadget
        self.cal_gadget = CalendarGadget(
            self.i18n,
            expanded=False,
            compact_size=(138, 142),
            expanded_size=(204, 168),
            on_expanded_changed=app.on_calendar_expanded_changed,
            on_open_gallery=app.open_gallery,
            on_close=self.close,
        )
        self.cal_host = GadgetHoverContainer(
            self.cal_gadget,
            self.i18n,
            gadget_kind="calendar",
            wrap_window_handle=True,
            show_close=False,
            on_toggle_size=self.cal_gadget.cycle_style,
        )
        self.cal_host.set_halign(Gtk.Align.CENTER)
        self.column.append(self.cal_host)

        # 4. Slide Show Gadget (proportional scale of 176x146 Win7 glass photo frame)
        self.slideshow_gadget = SlideShowGadget(
            self.i18n,
            folder=app.config.slideshow_folder,
            interval=app.config.slideshow_interval,
            shuffle=app.config.slideshow_shuffle,
            width=160,
            height=133,
            on_settings_changed=app.on_slideshow_settings_changed,
            on_open_gallery=app.open_gallery,
            on_close=self.close,
        )
        self.slideshow_host = GadgetHoverContainer(
            self.slideshow_gadget,
            self.i18n,
            gadget_kind="slideshow",
            wrap_window_handle=True,
            show_close=False,
            on_toggle_size=self.slideshow_gadget.toggle_large_size,
            on_options=self.slideshow_gadget.open_options_dialog,
        )
        self.slideshow_host.set_halign(Gtk.Align.CENTER)
        self.column.append(self.slideshow_host)

        # 5. Sticky Note Gadget (linked live to ~/.config/aero7-sticky-notes.json)
        notes = app.notes_store.load(default_text=self.i18n.t("note.welcome"))
        first_note = notes[0]
        self.note_gadget = StickyNoteGadget(
            self.i18n,
            app.notes_store,
            note_id=first_note["id"],
            color=first_note["color"],
            initial_text=first_note["text"],
            width=178,
            height=142,
            draggable_header=True,
            show_close_in_header=False,
            on_new_note=app.spawn_new_sticky_note,
            on_open_gallery=app.open_gallery,
            on_close=self.close,
        )
        self.note_host = GadgetHoverContainer(
            self.note_gadget,
            self.i18n,
            gadget_kind="notes",
            wrap_window_handle=False,
            show_close=False,
            on_cycle_style=self.note_gadget.cycle_style,
            on_new_note=app.spawn_new_sticky_note,
        )
        self.note_host.set_halign(Gtk.Align.CENTER)
        self.column.append(self.note_host)

        self.set_child(self.column)
        self.refresh_i18n()
        self.connect("close-request", self._on_close_request)

    def sync_clock_options(
        self,
        face_index: int,
        clock_name: str,
        timezone_name: str,
        show_seconds: bool,
    ) -> None:
        self.clock_gadget.apply_options(
            face_index,
            clock_name,
            timezone_name,
            show_seconds,
            notify=False,
        )

    def sync_slideshow_settings(self, folder: str, interval: int, shuffle: bool) -> None:
        self.slideshow_gadget.apply_settings(folder, interval, shuffle, notify=False)

    def _on_close_request(self, *_args) -> bool:
        self.note_gadget.flush_save()
        self.app_ref.on_showcase_closed()
        return False

    def refresh_i18n(self) -> None:
        title = self.i18n.t("gallery.showcase_title")
        self.set_title(f"{title} {FLOAT_TITLE_TAG}")
        self.grip_label.set_text(title)
        self.btn_gallery.set_tooltip_text(self.i18n.t("tip.open_gallery"))
        self.btn_close.set_tooltip_text(self.i18n.t("tip.close_strip"))
        for host in (self.clock_host, self.cpu_host, self.cal_host, self.slideshow_host, self.note_host):
            host.refresh_i18n()
        for g in (self.clock_gadget, self.cpu_gadget, self.cal_gadget, self.slideshow_gadget, self.note_gadget):
            g.refresh_i18n()


# ---------------------------------------------------------------------------
# Windows 7 Ultimate Desktop Gadgets Gallery (1:1 Win7 Pagination + Glass Grid)
# ---------------------------------------------------------------------------

GALLERY_PAGE_SIZE = 8


class GadgetsGalleryWindow(Aero7AppWindow):
    """Authentic Windows 7 Desktop Gadgets Gallery with ice-blue glass grid & collapsible details."""

    def __init__(self, app: "Aero7GadgetsApp") -> None:
        self.app_ref = app
        self.i18n = app.i18n
        super().__init__(
            app=app,
            title=self.i18n.t("gallery.title"),
            icon_name="aero7-gadgets",
            width=636,
            height=348,
            show_min=True,
            show_max=False,
            white_client=False,
            extra_css=GADGETS_CSS_PATH,
        )
        self.add_css_class("aero7-gadgets-window")
        self.client_box.add_css_class("gadgets-gallery-surface")
        self.set_size_request(540, 304)

        self._selected_id: str = "clock"
        self._details_expanded: bool = False
        self._current_page: int = 1
        self._total_pages: int = 1
        self._filtered_ids: list[str] = list(GADGET_ORDER)
        self._syncing_autostart: bool = False
        self._gallery_menu: Win32MenuPopover | None = None

        self._tiles: dict[str, Gtk.FlowBoxChild] = {}
        self._tile_labels: dict[str, Gtk.Label] = {}
        self._tile_badges: dict[str, Gtk.Label] = {}
        self._tile_previews: dict[str, Gtk.Widget] = {}
        self._footer_thumbs: dict[str, Gtk.DrawingArea] = {}

        self._build_ui()
        self._setup_keyboard()
        self._apply_i18n()
        self.sync_autostart_state()
        self.sync_active_badges()
        self._apply_filter_and_pagination()
        self._select_gadget("clock")
        self.connect("close-request", self._on_close_request)
        self.connect("destroy", self._on_destroy)

    def _setup_keyboard(self) -> None:
        key_ctrl = Gtk.EventControllerKey()
        key_ctrl.set_propagation_phase(Gtk.PropagationPhase.CAPTURE)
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
        lk = Gdk.keyval_to_lower(keyval)

        # Ctrl+F: focus search box
        if ctrl and not alt and lk == Gdk.KEY_f:
            self.search_entry.grab_focus()
            self.search_entry.select_region(0, -1)
            return True

        # Esc: clear active search (or return focus from search box to grid)
        if not ctrl and not alt and keyval == Gdk.KEY_Escape:
            if self.search_entry.get_text():
                self._on_clear_search()
                self.flow.grab_focus()
                return True
            if self.search_entry.has_focus():
                self.flow.grab_focus()
                return True
            return False

        # Enter: add/show currently selected gadget (when filtered list is non-empty)
        if not ctrl and not alt and keyval in (Gdk.KEY_Return, Gdk.KEY_KP_Enter):
            if self._filtered_ids and self._selected_id in self._filtered_ids:
                self._launch_selected()
                return True
            return False

        return False

    def _build_ui(self) -> None:
        # 1. Authentic Win7 Top Strip: Left [◀ 第 1 页，共 1 页 ▶] + Right Win7 Search Box
        top_bar = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=6)
        top_bar.add_css_class("gadgets-topbar")

        pager_box = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=6)
        pager_box.add_css_class("gadgets-pager")
        pager_box.set_valign(Gtk.Align.CENTER)

        self.btn_prev_page = Gtk.Button(label="◀")
        self.btn_prev_page.add_css_class("gadgets-page-btn")
        self.btn_prev_page.set_valign(Gtk.Align.CENTER)
        self.btn_prev_page.connect("clicked", lambda _b: self._shift_page(-1))
        pager_box.append(self.btn_prev_page)

        self.page_label = Gtk.Label()
        self.page_label.add_css_class("gadgets-page-label")
        self.page_label.set_valign(Gtk.Align.CENTER)
        pager_box.append(self.page_label)

        self.btn_next_page = Gtk.Button(label="▶")
        self.btn_next_page.add_css_class("gadgets-page-btn")
        self.btn_next_page.set_valign(Gtk.Align.CENTER)
        self.btn_next_page.connect("clicked", lambda _b: self._shift_page(1))
        pager_box.append(self.btn_next_page)

        top_bar.append(pager_box)

        spacer = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=0)
        spacer.set_hexpand(True)
        top_bar.append(spacer)

        # Classic Win7 Recessed Search Box (right-aligned magnifying glass + clear button)
        self.search_box = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=0)
        self.search_box.add_css_class("gadgets-search-box")
        self.search_box.set_size_request(196, -1)
        self.search_box.set_valign(Gtk.Align.CENTER)

        self.search_entry = Gtk.Entry()
        self.search_entry.add_css_class("gadgets-search-entry")
        self.search_entry.set_hexpand(True)
        self.search_entry.connect("changed", self._on_search_changed)
        self.search_box.append(self.search_entry)

        self.btn_search_clear = Gtk.Button(label="×")
        self.btn_search_clear.add_css_class("gadgets-search-clear")
        self.btn_search_clear.set_focusable(False)
        self.btn_search_clear.set_visible(False)
        self.btn_search_clear.connect("clicked", self._on_clear_search)
        self.search_box.append(self.btn_search_clear)

        self.search_icon = Gtk.Image.new_from_icon_name("system-search-symbolic")
        self.search_icon.set_pixel_size(14)
        self.search_icon.add_css_class("gadgets-search-icon")
        self.search_icon.set_valign(Gtk.Align.CENTER)
        self.search_box.append(self.search_icon)

        top_bar.append(self.search_box)
        self.client_box.append(top_bar)

        # 2. Pale Ice-Blue Frosted Glass Large-Icon Grid (right-click Win32MenuPopover)
        self.content_stack = Gtk.Stack()
        self.content_stack.set_hexpand(True)
        self.content_stack.set_vexpand(True)
        self.content_stack.add_css_class("gadgets-grid-wrap")

        scroll = Gtk.ScrolledWindow()
        scroll.add_css_class("gadgets-grid-scroll")
        scroll.set_policy(Gtk.PolicyType.NEVER, Gtk.PolicyType.AUTOMATIC)
        scroll.set_hexpand(True)
        scroll.set_vexpand(True)

        self.flow = Gtk.FlowBox()
        self.flow.add_css_class("gadgets-flowbox")
        self.flow.set_valign(Gtk.Align.START)
        self.flow.set_homogeneous(True)
        self.flow.set_min_children_per_line(2)
        self.flow.set_max_children_per_line(5)
        self.flow.set_column_spacing(8)
        self.flow.set_row_spacing(10)
        self.flow.set_selection_mode(Gtk.SelectionMode.SINGLE)
        self.flow.set_activate_on_single_click(False)
        self.flow.connect("selected-children-changed", self._on_selection_changed)
        self.flow.connect("child-activated", self._on_child_activated)

        for gid in GADGET_ORDER:
            child = self._create_gadget_tile(gid)
            self._tiles[gid] = child
            self.flow.append(child)

        # Right-click background context menu (Win32MenuPopover)
        bg_rclick = Gtk.GestureClick()
        bg_rclick.set_button(3)
        bg_rclick.connect("pressed", self._on_grid_right_click)
        self.flow.add_controller(bg_rclick)

        scroll.set_child(self.flow)
        self.content_stack.add_named(scroll, "grid")

        self.empty_label = Gtk.Label()
        self.empty_label.add_css_class("gadgets-empty-label")
        self.empty_label.set_halign(Gtk.Align.CENTER)
        self.empty_label.set_valign(Gtk.Align.CENTER)
        self.content_stack.add_named(self.empty_label, "empty")
        self.content_stack.set_visible_child_name("grid")

        self.client_box.append(self.content_stack)

        # 3. Collapsible Win7 Details Drawer (hidden by default; smooth slide reveal)
        self.details_revealer = Gtk.Revealer()
        self.details_revealer.set_transition_type(Gtk.RevealerTransitionType.SLIDE_DOWN)
        self.details_revealer.set_transition_duration(180)
        self.details_revealer.set_reveal_child(False)

        details_panel = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=6)
        details_panel.add_css_class("gadgets-details-drawer")

        footer = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=12)
        footer.add_css_class("gadgets-footer")

        self.footer_thumb_stack = Gtk.Stack()
        self.footer_thumb_stack.set_valign(Gtk.Align.CENTER)
        for gid in GADGET_ORDER:
            area = self._make_static_thumb(gid, 46)
            self._footer_thumbs[gid] = area
            self.footer_thumb_stack.add_named(area, gid)
        footer.append(self.footer_thumb_stack)

        info_col = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=2)
        info_col.set_hexpand(True)
        info_col.set_valign(Gtk.Align.CENTER)

        title_row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
        self.footer_title = Gtk.Label(xalign=0.0)
        self.footer_title.add_css_class("gadgets-footer-title")
        title_row.append(self.footer_title)

        self.footer_vendor = Gtk.Label(xalign=0.0)
        self.footer_vendor.add_css_class("gadgets-footer-vendor")
        self.footer_vendor.set_ellipsize(Pango.EllipsizeMode.END)
        title_row.append(self.footer_vendor)
        info_col.append(title_row)

        self.footer_desc = Gtk.Label(xalign=0.0)
        self.footer_desc.add_css_class("gadgets-footer-desc")
        self.footer_desc.set_wrap(True)
        self.footer_desc.set_lines(2)
        self.footer_desc.set_ellipsize(Pango.EllipsizeMode.END)
        info_col.append(self.footer_desc)

        footer.append(info_col)

        self.btn_footer_add = Gtk.Button()
        self.btn_footer_add.add_css_class("aero7-win7-btn")
        self.btn_footer_add.add_css_class("gadgets-footer-btn")
        self.btn_footer_add.add_css_class("primary")
        self.btn_footer_add.set_valign(Gtk.Align.CENTER)
        self.btn_footer_add.connect("clicked", lambda _b: self._launch_selected())
        footer.append(self.btn_footer_add)

        details_panel.append(footer)

        self.chk_autostart = Gtk.CheckButton()
        self.chk_autostart.add_css_class("gadgets-autostart-check")
        self.chk_autostart.set_halign(Gtk.Align.START)
        self.chk_autostart.set_valign(Gtk.Align.CENTER)
        self.chk_autostart.connect("toggled", self._on_autostart_toggled)
        details_panel.append(self.chk_autostart)

        self.details_revealer.set_child(details_panel)
        self.client_box.append(self.details_revealer)

        # 4. Compact Win7 Bottom Bar: Left [⌄ 显示详细信息] + Right Quick Action Links
        bottom_bar = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
        bottom_bar.add_css_class("gadgets-bottombar")

        self.btn_details_toggle = Gtk.Button()
        self.btn_details_toggle.add_css_class("gadgets-details-toggle")
        self.btn_details_toggle.set_valign(Gtk.Align.CENTER)
        self.btn_details_toggle.connect("clicked", self._on_toggle_details)

        toggle_row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=6)
        toggle_row.set_valign(Gtk.Align.CENTER)

        self.chevron_badge = Gtk.Label(label="⌄")
        self.chevron_badge.add_css_class("gadgets-chevron-circle")
        self.chevron_badge.set_halign(Gtk.Align.CENTER)
        self.chevron_badge.set_valign(Gtk.Align.CENTER)
        toggle_row.append(self.chevron_badge)

        self.lbl_details_toggle = Gtk.Label(xalign=0.0)
        self.lbl_details_toggle.add_css_class("gadgets-details-toggle-lbl")
        toggle_row.append(self.lbl_details_toggle)

        self.btn_details_toggle.set_child(toggle_row)
        bottom_bar.append(self.btn_details_toggle)

        bottom_spacer = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=0)
        bottom_spacer.set_hexpand(True)
        bottom_bar.append(bottom_spacer)

        # Right-side quick actions (Win7 blue link style + Win32MenuPopover for extras)
        self.btn_launch_all = Gtk.Button()
        self.btn_launch_all.add_css_class("gadgets-link-btn")
        self.btn_launch_all.set_valign(Gtk.Align.CENTER)
        self.btn_launch_all.connect("clicked", lambda _b: self.app_ref.launch_all_gadgets())

        launch_row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=5)
        launch_ico = make_color_icon("aero7-gadgets", 15, "gadgets-link-icon", fallback="preferences-desktop-wallpaper")
        launch_row.append(launch_ico)
        self.lbl_launch_all = Gtk.Label()
        self.lbl_launch_all.add_css_class("gadgets-link-label")
        launch_row.append(self.lbl_launch_all)
        self.btn_launch_all.set_child(launch_row)
        bottom_bar.append(self.btn_launch_all)

        link_sep = Gtk.Box()
        link_sep.add_css_class("gadgets-bottom-sep")
        link_sep.set_valign(Gtk.Align.CENTER)
        bottom_bar.append(link_sep)

        self.btn_more_actions = Gtk.Button()
        self.btn_more_actions.add_css_class("gadgets-link-btn")
        self.btn_more_actions.set_valign(Gtk.Align.CENTER)
        self.btn_more_actions.connect("clicked", self._on_more_actions_clicked)
        bottom_bar.append(self.btn_more_actions)

        self.client_box.append(bottom_bar)

    def _create_gadget_tile(self, gid: str) -> Gtk.FlowBoxChild:
        child = Gtk.FlowBoxChild()
        child.add_css_class("gadgets-tile")
        child._gadget_id = gid  # type: ignore[attr-defined]

        box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=4)
        box.set_halign(Gtk.Align.CENTER)
        box.set_valign(Gtk.Align.CENTER)

        # Live Cairo preview overlay (with Active pill badge in upper-right)
        overlay = Gtk.Overlay()
        overlay.set_halign(Gtk.Align.CENTER)
        overlay.set_valign(Gtk.Align.CENTER)
        overlay.set_size_request(94, 88)

        preview: Gtk.Widget
        if gid == "clock":
            preview = ClockGadget(
                self.i18n,
                face_index=self.app_ref.config.clock_face,
                clock_name=self.app_ref.config.clock_name,
                timezone_name=self.app_ref.config.clock_timezone,
                show_seconds=self.app_ref.config.clock_show_seconds,
                size=68,
                interactive=False,
            )
        elif gid == "cpumeter":
            preview = CpuMeterGadget(
                self.i18n,
                style_index=self.app_ref.config.cpu_style,
                width=92,
                height=78,
                interactive=False,
            )
        elif gid == "calendar":
            preview = CalendarGadget(
                self.i18n,
                expanded=False,
                compact_size=(66, 68),
                interactive=False,
            )
        elif gid == "slideshow":
            area = Gtk.DrawingArea()
            area.set_content_width(76)
            area.set_content_height(64)
            area.set_draw_func(self._draw_slideshow_tile)
            preview = area
        elif gid == "weather":
            area = Gtk.DrawingArea()
            area.set_content_width(82)
            area.set_content_height(64)
            area.set_draw_func(
                lambda _a, cr, w, h: draw_weather_artwork(cr, w, h, i18n=self.i18n)
            )
            preview = area
        elif gid == "feeds":
            area = Gtk.DrawingArea()
            area.set_content_width(78)
            area.set_content_height(68)
            area.set_draw_func(lambda _a, cr, w, h: draw_feeds_artwork(cr, w, h))
            preview = area
        elif gid == "puzzle":
            area = Gtk.DrawingArea()
            area.set_content_width(72)
            area.set_content_height(72)
            area.set_draw_func(lambda _a, cr, w, h: draw_puzzle_artwork(cr, w, h))
            preview = area
        elif gid == "currency":
            area = Gtk.DrawingArea()
            area.set_content_width(78)
            area.set_content_height(62)
            area.set_draw_func(lambda _a, cr, w, h: draw_currency_artwork(cr, w, h))
            preview = area
        else:
            area = Gtk.DrawingArea()
            area.set_content_width(68)
            area.set_content_height(68)
            area.set_draw_func(self._draw_sticky_tile)
            preview = area

        preview.set_halign(Gtk.Align.CENTER)
        preview.set_valign(Gtk.Align.CENTER)
        self._tile_previews[gid] = preview
        overlay.set_child(preview)

        badge = Gtk.Label()
        badge.add_css_class("gadgets-active-badge")
        badge.set_halign(Gtk.Align.END)
        badge.set_valign(Gtk.Align.START)
        badge.set_visible(False)
        self._tile_badges[gid] = badge
        overlay.add_overlay(badge)

        box.append(overlay)

        lbl = Gtk.Label()
        lbl.add_css_class("gadgets-tile-name")
        lbl.set_halign(Gtk.Align.CENTER)
        lbl.set_ellipsize(Pango.EllipsizeMode.END)
        self._tile_labels[gid] = lbl
        box.append(lbl)

        # Tile-level right-click selects tile & opens Win32MenuPopover
        tile_rclick = Gtk.GestureClick()
        tile_rclick.set_button(3)
        tile_rclick.connect("pressed", self._on_tile_right_click, gid, child)
        child.add_controller(tile_rclick)

        child.set_child(box)
        return child

    def _draw_sticky_tile(self, _area: Gtk.DrawingArea, cr: cairo.Context, w: int, h: int) -> None:
        notes = self.app_ref.notes_store.load(default_text=self.i18n.t("note.welcome"))
        color = notes[0]["color"] if notes else "yellow"
        draw_sticky_preview_artwork(cr, float(w), float(h), color)

    def _draw_slideshow_tile(self, _area: Gtk.DrawingArea, cr: cairo.Context, w: int, h: int) -> None:
        draw_slideshow_preview_artwork(cr, float(w), float(h))

    def _make_static_thumb(self, gid: str, size: int) -> Gtk.DrawingArea:
        area = Gtk.DrawingArea()
        area.set_content_width(size)
        area.set_content_height(size)

        def _draw(_a: Gtk.DrawingArea, cr: cairo.Context, w: int, h: int) -> None:
            if gid == "clock":
                draw_clock_artwork(
                    cr,
                    float(w),
                    float(h),
                    self.app_ref.config.clock_face,
                    get_clock_now(self.app_ref.config.clock_timezone),
                    show_seconds=self.app_ref.config.clock_show_seconds,
                    clock_name=self.app_ref.config.clock_name,
                )
            elif gid == "cpumeter":
                reader = get_metrics_reader()
                draw_cpumeter_artwork(
                    cr,
                    float(w),
                    float(h),
                    reader.cpu_pct,
                    reader.ram_pct,
                    self.app_ref.config.cpu_style,
                )
            elif gid == "calendar":
                draw_calendar_compact(cr, float(w), float(h), self.i18n, datetime.date.today())
            elif gid == "slideshow":
                draw_slideshow_preview_artwork(cr, float(w), float(h))
            elif gid == "weather":
                draw_weather_artwork(cr, w, h, i18n=self.i18n)
            elif gid == "feeds":
                draw_feeds_artwork(cr, w, h)
            elif gid == "puzzle":
                draw_puzzle_artwork(cr, w, h)
            elif gid == "currency":
                draw_currency_artwork(cr, w, h)
            else:
                notes = self.app_ref.notes_store.load(default_text=self.i18n.t("note.welcome"))
                color = notes[0]["color"] if notes else "yellow"
                draw_sticky_preview_artwork(cr, float(w), float(h), color)

        area.set_draw_func(_draw)
        return area

    # --- Gallery Win32MenuPopover Context & Quick Actions Menu ---

    def _dispose_gallery_menu(self) -> None:
        pop = self._gallery_menu
        self._gallery_menu = None
        if pop is not None:
            try:
                pop.close_submenus()
                pop.popdown()
                if pop.get_parent() is not None:
                    pop.unparent()
            except Exception:
                pass

    def _popup_gallery_menu(
        self,
        anchor: Gtk.Widget,
        *,
        x: float | None = None,
        y: float | None = None,
        gid: str | None = None,
        position: Gtk.PositionType | None = None,
    ) -> None:
        self._dispose_gallery_menu()
        pop = Win32MenuPopover(anchor, min_width=204)
        if position is not None:
            pop.set_position(position)

        target_gid = gid or self._selected_id
        if target_gid in GADGET_ORDER:
            running = self.app_ref.is_gadget_running(target_gid)
            add_lbl = self.i18n.t("menu.show") if (running and target_gid != "notes") else self.i18n.t("menu.add")
            pop.add_item(
                add_lbl,
                lambda g=target_gid: self._launch_gadget_id(g),
                icon_name="list-add-symbolic",
                bold=True,
            )
            pop.add_separator()

        pop.add_item(
            self.i18n.t("menu.launch_all"),
            self.app_ref.launch_all_gadgets,
            icon_name="aero7-gadgets",
        )
        pop.add_item(
            self.i18n.t("menu.showcase"),
            self.app_ref.open_showcase,
            icon_name="view-sidebar-symbolic",
        )
        pop.add_item(
            self.i18n.t("menu.close_all"),
            self.app_ref.close_all_floating,
            icon_name="window-close-symbolic",
            sensitive=self.app_ref.has_any_floating(),
        )
        pop.add_separator()
        autostart_on = is_autostart_enabled(AUTOSTART_DESKTOP_PATH)
        pop.add_item(
            self.i18n.t("menu.autostart"),
            lambda cur=autostart_on: self._set_autostart_from_menu(not cur),
            checked=autostart_on,
        )
        details_key = "gallery.hide_details" if self._details_expanded else "gallery.show_details"
        pop.add_item(
            self.i18n.t(details_key),
            self._on_toggle_details,
            checked=self._details_expanded,
        )

        self._gallery_menu = pop
        pop.popup_at(x, y)

    def _on_tile_right_click(
        self,
        gesture: Gtk.GestureClick,
        _n: int,
        x: float,
        y: float,
        gid: str,
        child: Gtk.FlowBoxChild,
    ) -> None:
        gesture.set_state(Gtk.EventSequenceState.CLAIMED)
        self._select_gadget(gid)
        self._popup_gallery_menu(child, x=x, y=y, gid=gid)

    def _on_grid_right_click(
        self,
        gesture: Gtk.GestureClick,
        _n: int,
        x: float,
        y: float,
    ) -> None:
        gesture.set_state(Gtk.EventSequenceState.CLAIMED)
        self._popup_gallery_menu(self.flow, x=x, y=y, gid=self._selected_id)

    def _on_more_actions_clicked(self, btn: Gtk.Button) -> None:
        self._dispose_gallery_menu()
        pop = Win32MenuPopover(btn, min_width=204)
        pop.set_position(Gtk.PositionType.TOP)
        pop.add_item(
            self.i18n.t("menu.showcase"),
            self.app_ref.open_showcase,
            icon_name="view-sidebar-symbolic",
        )
        pop.add_item(
            self.i18n.t("menu.close_all"),
            self.app_ref.close_all_floating,
            icon_name="window-close-symbolic",
            sensitive=self.app_ref.has_any_floating(),
        )
        pop.add_separator()
        autostart_on = is_autostart_enabled(AUTOSTART_DESKTOP_PATH)
        pop.add_item(
            self.i18n.t("menu.autostart"),
            lambda cur=autostart_on: self._set_autostart_from_menu(not cur),
            checked=autostart_on,
        )
        self._gallery_menu = pop
        pop.popup()

    def _set_autostart_from_menu(self, desired: bool) -> None:
        set_autostart_enabled(desired, AUTOSTART_DESKTOP_PATH)
        self.sync_autostart_state()

    # --- Selection, Pagination, Filtering & Collapsible Details ---

    def _select_gadget(self, gid: str) -> None:
        if gid not in self._tiles:
            return
        self._selected_id = gid
        self.flow.select_child(self._tiles[gid])
        self._update_footer()

    def _on_selection_changed(self, _flow: Gtk.FlowBox) -> None:
        selected = self.flow.get_selected_children()
        if selected:
            gid = getattr(selected[0], "_gadget_id", "clock")
            self._selected_id = gid
            self._update_footer()

    def _on_child_activated(self, _flow: Gtk.FlowBox, child: Gtk.FlowBoxChild) -> None:
        gid = getattr(child, "_gadget_id", None)
        if gid:
            self._selected_id = gid
            self._launch_selected()

    def _launch_gadget_id(self, gid: str) -> None:
        if gid == "notes":
            self.app_ref.launch_gadget("notes", spawn_extra_if_open=True)
        else:
            self.app_ref.launch_gadget(gid)

    def _launch_selected(self) -> None:
        self._launch_gadget_id(self._selected_id)

    def _on_toggle_details(self, *_args: Any) -> None:
        self._details_expanded = not self._details_expanded
        self.details_revealer.set_reveal_child(self._details_expanded)
        self._sync_details_toggle_ui()

    def _sync_details_toggle_ui(self) -> None:
        self.chevron_badge.set_text("⌃" if self._details_expanded else "⌄")
        key = "gallery.hide_details" if self._details_expanded else "gallery.show_details"
        self.lbl_details_toggle.set_text(self.i18n.t(key))

    def _shift_page(self, delta: int) -> None:
        nxt = max(1, min(self._total_pages, self._current_page + delta))
        if nxt != self._current_page:
            self._current_page = nxt
            self._apply_filter_and_pagination()

    def _on_clear_search(self, *_args: Any) -> None:
        self.search_entry.set_text("")
        self.search_entry.grab_focus()

    def _on_search_changed(self, entry: Gtk.Entry) -> None:
        has_q = bool(entry.get_text())
        self.btn_search_clear.set_visible(has_q)
        self.search_icon.set_visible(not has_q)
        self._current_page = 1
        self._apply_filter_and_pagination()

    def _apply_filter_and_pagination(self) -> None:
        q = self.search_entry.get_text().strip().lower()
        matched: list[str] = []
        for gid in GADGET_ORDER:
            haystack = " ".join(
                [
                    gid,
                    self.i18n.t(f"gadget.{gid}.name"),
                    self.i18n.t(f"gadget.{gid}.desc"),
                    self.i18n.t(f"gadget.{gid}.kw"),
                ]
            ).lower()
            if (not q) or (q in haystack):
                matched.append(gid)

        self._filtered_ids = matched
        total = max(1, (len(matched) + GALLERY_PAGE_SIZE - 1) // GALLERY_PAGE_SIZE)
        self._total_pages = total
        self._current_page = max(1, min(self._current_page, total))

        start = (self._current_page - 1) * GALLERY_PAGE_SIZE
        page_slice = set(matched[start : start + GALLERY_PAGE_SIZE])

        for gid in GADGET_ORDER:
            self._tiles[gid].set_visible(gid in page_slice)

        self.page_label.set_text(
            self.i18n.t("gallery.page_indicator", cur=self._current_page, total=self._total_pages)
        )
        self.btn_prev_page.set_sensitive(self._current_page > 1)
        self.btn_next_page.set_sensitive(self._current_page < self._total_pages)

        if not matched:
            self.content_stack.set_visible_child_name("empty")
        else:
            self.content_stack.set_visible_child_name("grid")
            if self._selected_id not in page_slice:
                first_on_page = matched[start]
                self._select_gadget(first_on_page)

    def _update_footer(self) -> None:
        gid = self._selected_id
        self.footer_title.set_text(self.i18n.t(f"gadget.{gid}.name"))
        self.footer_vendor.set_text(self.i18n.t("gallery.vendor"))
        self.footer_desc.set_text(self.i18n.t(f"gadget.{gid}.desc"))
        self.footer_thumb_stack.set_visible_child_name(gid)
        if gid in self._footer_thumbs:
            self._footer_thumbs[gid].queue_draw()

        is_running = self.app_ref.is_gadget_running(gid)
        btn_text = self.i18n.t("gallery.focus") if (is_running and gid != "notes") else self.i18n.t("gallery.add")
        self.btn_footer_add.set_label(btn_text)

    def sync_active_badges(self) -> None:
        running_txt = self.i18n.t("gallery.running")
        for gid, badge in self._tile_badges.items():
            active = self.app_ref.is_gadget_running(gid)
            badge.set_text(f"● {running_txt}")
            badge.set_visible(active)
        self._update_footer()

    def sync_preview_styles(self) -> None:
        clk = self._tile_previews.get("clock")
        if isinstance(clk, ClockGadget):
            clk.apply_options(
                self.app_ref.config.clock_face,
                self.app_ref.config.clock_name,
                self.app_ref.config.clock_timezone,
                self.app_ref.config.clock_show_seconds,
                notify=False,
            )
        cpu = self._tile_previews.get("cpumeter")
        if isinstance(cpu, CpuMeterGadget):
            cpu.style_index = self.app_ref.config.cpu_style
            cpu.area.queue_draw()
        notes_prev = self._tile_previews.get("notes")
        if isinstance(notes_prev, Gtk.DrawingArea):
            notes_prev.queue_draw()
        for thumb in self._footer_thumbs.values():
            thumb.queue_draw()

    def sync_autostart_state(self) -> None:
        enabled = is_autostart_enabled(AUTOSTART_DESKTOP_PATH)
        self._syncing_autostart = True
        try:
            self.chk_autostart.set_active(enabled)
        finally:
            self._syncing_autostart = False

    def _on_autostart_toggled(self, btn: Gtk.CheckButton) -> None:
        if self._syncing_autostart:
            return
        desired = bool(btn.get_active())
        ok = set_autostart_enabled(desired, AUTOSTART_DESKTOP_PATH)
        if not ok:
            self.sync_autostart_state()

    def _apply_i18n(self) -> None:
        self.set_aero_title(self.i18n.t("gallery.title"))
        self.btn_prev_page.set_tooltip_text(self.i18n.t("gallery.prev_page"))
        self.btn_next_page.set_tooltip_text(self.i18n.t("gallery.next_page"))
        self.lbl_launch_all.set_text(self.i18n.t("gallery.launch_all"))
        self.btn_more_actions.set_label(f"{self.i18n.t('gallery.more_actions')} ▾")
        self.search_entry.set_placeholder_text(self.i18n.t("gallery.search_placeholder"))
        self.btn_search_clear.set_tooltip_text(self.i18n.t("gallery.clear_search"))
        self.empty_label.set_text(self.i18n.t("gallery.empty_search"))
        self.chk_autostart.set_label(self.i18n.t("gallery.autostart"))
        self.chk_autostart.set_tooltip_text(self.i18n.t("gallery.autostart_tip"))
        self._sync_details_toggle_ui()
        for gid, lbl in self._tile_labels.items():
            lbl.set_text(self.i18n.t(f"gadget.{gid}.name"))
        for prev in self._tile_previews.values():
            if hasattr(prev, "refresh_i18n"):
                prev.refresh_i18n()
        self._apply_filter_and_pagination()
        self.sync_active_badges()
        self._update_footer()

    def refresh_i18n(self) -> None:
        self._apply_i18n()

    def _on_close_request(self, *_args: Any) -> bool:
        self._dispose_gallery_menu()
        self.app_ref.on_gallery_closed()
        return False

    def _on_destroy(self, *_args: Any) -> None:
        self._dispose_gallery_menu()


# ---------------------------------------------------------------------------
# Main Single-Instance GTK4 Application (org.aero7.Gadgets)
# ---------------------------------------------------------------------------


class Aero7GadgetsApp(Gtk.Application):
    def __init__(self) -> None:
        super().__init__(
            application_id=APP_ID,
            flags=Gio.ApplicationFlags.HANDLES_COMMAND_LINE,
        )
        self.gsettings = load_aero7_gsettings()
        self.i18n = BaseI18n(GADGET_STRINGS, self.gsettings)
        self.config = Aero7GadgetsConfig()
        self.notes_store = StickyNotesStore()

        self._gallery: GadgetsGalleryWindow | None = None
        self._showcase: ShowcaseStripWindow | None = None
        self._floating: dict[str, FloatingGadgetWindow] = {}
        self._shutting_down: bool = False

        if self.gsettings is not None:
            try:
                self.gsettings.connect("changed::theme-language", self._on_lang_changed)
            except Exception:
                pass

    # --- Live 5-language GSettings sync ---

    def _on_lang_changed(self, *_args) -> None:
        self.i18n.refresh()
        if self._gallery is not None:
            self._gallery.refresh_i18n()
        if self._showcase is not None:
            self._showcase.refresh_i18n()
        for win in list(self._floating.values()):
            win.refresh_i18n()

    # --- Shared style persistence callbacks ---

    def on_clock_face_changed(self, face_idx: int) -> None:
        self.config.clock_face = face_idx % CLOCK_FACE_COUNT
        self.config.save()
        if self._showcase is not None:
            self._showcase.sync_clock_options(
                self.config.clock_face,
                self.config.clock_name,
                self.config.clock_timezone,
                self.config.clock_show_seconds,
            )
        if self._gallery is not None:
            self._gallery.sync_preview_styles()

    def on_clock_options_changed(
        self,
        face_idx: int,
        clock_name: str,
        timezone_name: str,
        show_seconds: bool,
    ) -> None:
        self.config.clock_face = face_idx % CLOCK_FACE_COUNT
        self.config.clock_name = (clock_name or "").strip()
        self.config.clock_timezone = (timezone_name or "").strip()
        self.config.clock_show_seconds = bool(show_seconds)
        self.config.save()
        win = self._floating.get("clock")
        if win is not None and isinstance(win.gadget, ClockGadget):
            win.gadget.apply_options(
                self.config.clock_face,
                self.config.clock_name,
                self.config.clock_timezone,
                self.config.clock_show_seconds,
                notify=False,
            )
        if self._showcase is not None:
            self._showcase.sync_clock_options(
                self.config.clock_face,
                self.config.clock_name,
                self.config.clock_timezone,
                self.config.clock_show_seconds,
            )
        if self._gallery is not None:
            self._gallery.sync_preview_styles()

    def on_gadget_opacity_changed(self, instance_key: str, opacity: float) -> None:
        self.config.set_opacity(instance_key, opacity)
        self.config.save()

    def on_gadget_always_on_top_changed(self, instance_key: str, above: bool) -> None:
        self.config.set_always_on_top(instance_key, above)
        self.config.save()
        win = self._floating.get(instance_key)
        ctrl = getattr(win, "_dwm_controller", None) if win is not None else None
        if ctrl is not None:
            ctrl.set_window_flags(always_on_top=bool(above))

    def _attach_floating_dwm_bridge(self, win: FloatingGadgetWindow) -> AeroDwmWindowController:
        """Return existing or attach opt-in `aero_dwm_v1` controller on `FloatingGadgetWindow`."""
        existing = getattr(win, "_dwm_controller", None)
        if existing is not None:
            return existing
        flags = build_window_flags(
            always_on_top=bool(getattr(win, "always_on_top", False)),
            skip_taskbar=True,
            disable_peek=True,
        )
        ctrl = AeroDwmWindowController(
            win,
            extended_margins=None,
            blur_behind=should_enable_dwm_blur_behind(win.gadget_kind),
            window_flags=flags,
            corner_radius=-1,
            apply_native_glass_css=True,
        )
        setattr(win, "_dwm_controller", ctrl)
        return ctrl

    def _get_sibling_rects(self, exclude_key: str) -> list[tuple[int, int, int, int]]:
        rects: list[tuple[int, int, int, int]] = []
        for k, w in self._floating.items():
            if k == exclude_key:
                continue
            pos = w.saved_position or self.config.get_position(k)
            try:
                ww = max(120, int(w.get_width() or 166))
                wh = max(100, int(w.get_height() or 156))
            except Exception:
                ww, wh = 166, 156
            rects.append((int(pos[0]), int(pos[1]), ww, wh))
        return rects

    def _get_work_rect(self) -> tuple[int, int, int, int]:
        try:
            disp = Gdk.Display.get_default()
            if disp is not None:
                mons = disp.get_monitors()
                if mons is not None and mons.get_n_items() > 0:
                    m0 = mons.get_item(0)
                    geo = m0.get_geometry()
                    return (int(geo.x), int(geo.y), int(geo.width), max(200, int(geo.height) - 50))
        except Exception:
            pass
        return (0, 0, 2560, 1390)

    def on_gadget_position_changed(self, instance_key: str, x: int, y: int) -> None:
        self.config.set_position(instance_key, x, y)
        self.config.save()

    def on_cpu_style_changed(self, style_idx: int) -> None:
        self.config.cpu_style = style_idx % CPU_STYLE_COUNT
        self.config.save()
        if self._gallery is not None:
            self._gallery.sync_preview_styles()

    def on_calendar_expanded_changed(self, expanded: bool) -> None:
        self.config.calendar_expanded = expanded
        self.config.save()

    def on_weather_options_changed(self, city: str, unit: str) -> None:
        self.config.weather_city = (city or "").strip()
        self.config.weather_unit = "F" if str(unit).upper() == "F" else "C"
        self.config.save()

    def on_feeds_options_changed(self, feed_url: str) -> None:
        self.config.feeds_url = (feed_url or "").strip()
        self.config.save()

    def on_puzzle_options_changed(self, preset: str, image_path: str) -> None:
        self.config.puzzle_preset = (preset or "").strip()
        self.config.puzzle_image_path = (image_path or "").strip()
        self.config.save()

    def on_slideshow_settings_changed(self, folder: str, interval: int, shuffle: bool) -> None:
        self.config.slideshow_folder = folder
        self.config.slideshow_interval = normalize_slideshow_interval(interval)
        self.config.slideshow_shuffle = bool(shuffle)
        self.config.ensure_position("slideshow")
        self.config.save()
        win = self._floating.get("slideshow")
        if win is not None and isinstance(win.gadget, SlideShowGadget):
            win.gadget.apply_settings(
                self.config.slideshow_folder,
                self.config.slideshow_interval,
                self.config.slideshow_shuffle,
                notify=False,
            )
        if self._showcase is not None:
            self._showcase.sync_slideshow_settings(
                self.config.slideshow_folder,
                self.config.slideshow_interval,
                self.config.slideshow_shuffle,
            )

    # --- Window / Gadget Lifecycle Management ---

    def is_gadget_running(self, kind: str) -> bool:
        if kind == "notes":
            return any(k.startswith("notes:") for k in self._floating)
        return kind in self._floating

    def has_any_floating(self) -> bool:
        return bool(self._floating)

    def _sync_active_config(self) -> None:
        active: list[str] = []
        for kind in GADGET_ORDER:
            if self.is_gadget_running(kind):
                active.append(kind)
        self.config.active_gadgets = active
        self.config.save()
        if self._gallery is not None:
            self._gallery.sync_active_badges()

    def open_gallery(self) -> None:
        ensure_aero7_css(GADGETS_CSS_PATH)
        if self._gallery is None:
            self._gallery = GadgetsGalleryWindow(self)
        else:
            self._gallery.sync_autostart_state()
        self._gallery.present()

    def on_gallery_closed(self) -> None:
        self._gallery = None

    def open_showcase(self) -> None:
        ensure_aero7_css(GADGETS_CSS_PATH)
        if self._showcase is None:
            self._showcase = ShowcaseStripWindow(self)
        self._showcase.present()

    def on_showcase_closed(self) -> None:
        self._showcase = None

    def launch_gadget(self, kind: str, *, spawn_extra_if_open: bool = False) -> None:
        ensure_aero7_css(GADGETS_CSS_PATH)
        norm = GADGET_ALIASES.get(kind.lower())
        if not norm:
            return

        if norm == "notes":
            existing_notes = [w for k, w in self._floating.items() if k.startswith("notes:")]
            if existing_notes and not spawn_extra_if_open:
                for w in existing_notes:
                    w.present()
                return
            if existing_notes and spawn_extra_if_open:
                self.spawn_new_sticky_note()
                return
            notes = self.notes_store.load(default_text=self.i18n.t("note.welcome"))
            for entry in notes:
                self._open_sticky_note_entry(entry)
            self._sync_active_config()
            return

        if norm in self._floating:
            self._floating[norm].present()
            return

        widget: Gtk.Widget
        toggle_size_cb: Any = None
        options_cb: Any = None
        if norm == "clock":
            widget = ClockGadget(
                self.i18n,
                face_index=self.config.clock_face,
                clock_name=self.config.clock_name,
                timezone_name=self.config.clock_timezone,
                show_seconds=self.config.clock_show_seconds,
                size=156,
                on_face_changed=self.on_clock_face_changed,
                on_options_changed=self.on_clock_options_changed,
                on_open_gallery=self.open_gallery,
                on_close=lambda: self._close_instance("clock"),
            )
            options_cb = widget.open_options_dialog
        elif norm == "cpumeter":
            widget = CpuMeterGadget(
                self.i18n,
                style_index=self.config.cpu_style,
                width=166,
                height=138,
                on_style_changed=self.on_cpu_style_changed,
                on_open_gallery=self.open_gallery,
                on_close=lambda: self._close_instance("cpumeter"),
            )
            toggle_size_cb = widget.toggle_large_size
            options_cb = widget.cycle_style
        elif norm == "calendar":
            widget = CalendarGadget(
                self.i18n,
                expanded=self.config.calendar_expanded,
                compact_size=(156, 160),
                expanded_size=(226, 184),
                on_expanded_changed=self.on_calendar_expanded_changed,
                on_open_gallery=self.open_gallery,
                on_close=lambda: self._close_instance("calendar"),
            )
            toggle_size_cb = widget.cycle_style
        elif norm == "weather":
            widget = WeatherGadget(
                self.i18n,
                width=166,
                height=124,
                unit=getattr(self.config, "weather_unit", "C"),
                city=getattr(self.config, "weather_city", ""),
                on_options_changed=self.on_weather_options_changed,
                on_open_gallery=self.open_gallery,
                on_close=lambda: self._close_instance("weather"),
            )
            toggle_size_cb = widget.toggle_large_size
            options_cb = widget.open_options_dialog
        elif norm == "feeds":
            widget = FeedHeadlinesGadget(
                self.i18n,
                feed_url=getattr(self.config, "feeds_url", ""),
                width=196,
                height=172,
                on_options_changed=self.on_feeds_options_changed,
                on_open_gallery=self.open_gallery,
                on_close=lambda: self._close_instance("feeds"),
            )
            toggle_size_cb = widget.toggle_large_size
            options_cb = widget.open_options_dialog
        elif norm == "puzzle":
            widget = PicturePuzzleGadget(
                self.i18n,
                size=152,
                preset=getattr(self.config, "puzzle_preset", "alpine_lake"),
                image_path=getattr(self.config, "puzzle_image_path", ""),
                on_options_changed=self.on_puzzle_options_changed,
                on_open_gallery=self.open_gallery,
                on_close=lambda: self._close_instance("puzzle"),
            )
            options_cb = widget.open_options_dialog
        elif norm == "currency":
            widget = CurrencyGadget(
                self.i18n,
                width=196,
                height=140,
                on_open_gallery=self.open_gallery,
                on_close=lambda: self._close_instance("currency"),
            )
            options_cb = widget.swap_currencies
        else:  # slideshow
            widget = SlideShowGadget(
                self.i18n,
                folder=self.config.slideshow_folder,
                interval=self.config.slideshow_interval,
                shuffle=self.config.slideshow_shuffle,
                width=176,
                height=146,
                on_settings_changed=self.on_slideshow_settings_changed,
                on_open_gallery=self.open_gallery,
                on_close=lambda: self._close_instance("slideshow"),
            )
            toggle_size_cb = widget.toggle_large_size
            options_cb = widget.open_options_dialog

        saved_pos = self.config.ensure_position(norm)
        win = FloatingGadgetWindow(
            self,
            self.i18n,
            norm,
            widget,
            instance_key=norm,
            saved_position=saved_pos,
            opacity=self.config.get_opacity(norm),
            always_on_top=self.config.get_always_on_top(norm),
            on_toggle_size=toggle_size_cb,
            on_options=options_cb,
            on_opacity_changed=self.on_gadget_opacity_changed,
            on_always_on_top_changed=self.on_gadget_always_on_top_changed,
            on_position_changed=self.on_gadget_position_changed,
            on_closed=self._on_floating_closed,
            get_siblings_cb=self._get_sibling_rects,
            get_work_rect_cb=self._get_work_rect,
        )
        self._attach_floating_dwm_bridge(win)
        self._floating[norm] = win
        win.present()
        self._sync_active_config()

    def _open_sticky_note_entry(self, entry: dict[str, str]) -> None:
        nid = entry["id"]
        key = f"notes:{nid}"
        if key in self._floating:
            self._floating[key].present()
            return

        note_widget = StickyNoteGadget(
            self.i18n,
            self.notes_store,
            note_id=nid,
            color=entry.get("color", "yellow"),
            initial_text=entry.get("text", ""),
            width=204,
            height=204,
            draggable_header=True,
            show_close_in_header=True,
            on_new_note=self.spawn_new_sticky_note,
            on_open_gallery=self.open_gallery,
            on_close=lambda k=key: self._close_instance(k),
        )
        saved_pos = self.config.ensure_position(key)
        win = FloatingGadgetWindow(
            self,
            self.i18n,
            "notes",
            note_widget,
            instance_key=key,
            saved_position=saved_pos,
            opacity=self.config.get_opacity(key),
            always_on_top=self.config.get_always_on_top(key),
            on_cycle_style=note_widget.cycle_style,
            on_new_note=self.spawn_new_sticky_note,
            on_opacity_changed=self.on_gadget_opacity_changed,
            on_always_on_top_changed=self.on_gadget_always_on_top_changed,
            on_position_changed=self.on_gadget_position_changed,
            on_closed=self._on_floating_closed,
            get_siblings_cb=self._get_sibling_rects,
            get_work_rect_cb=self._get_work_rect,
        )
        self._attach_floating_dwm_bridge(win)
        self._floating[key] = win
        win.present()

    def spawn_new_sticky_note(self) -> None:
        ensure_aero7_css(GADGETS_CSS_PATH)
        self.notes_store.load(default_text=self.i18n.t("note.welcome"))
        entry = self.notes_store.create_note(text="")
        self._open_sticky_note_entry(entry)
        self._sync_active_config()
        if self._gallery is not None:
            self._gallery.sync_preview_styles()

    def launch_all_gadgets(self) -> None:
        for gid in GADGET_ORDER:
            self.launch_gadget(gid)

    def _close_instance(self, instance_key: str) -> None:
        win = self._floating.get(instance_key)
        if win is not None:
            win.close()

    def _on_floating_closed(self, instance_key: str) -> None:
        win = self._floating.pop(instance_key, None)
        if win is not None and instance_key.startswith("notes:"):
            nid = instance_key.split(":", 1)[1]
            entry = self.notes_store.get_note(nid)
            if entry is not None and not entry.get("text", "").strip():
                all_notes = self.notes_store.load()
                if len(all_notes) > 1:
                    self.notes_store.delete_note(nid)
        if not self._shutting_down:
            self._sync_active_config()
        elif self._gallery is not None:
            self._gallery.sync_active_badges()

    def close_all_floating(self, *, preserve_active: bool = False) -> None:
        prev_shutting_down = self._shutting_down
        if preserve_active:
            self._shutting_down = True
        try:
            for win in list(self._floating.values()):
                win.close()
        finally:
            self._shutting_down = prev_shutting_down

    def do_startup(self) -> None:
        super().do_startup()
        if hasattr(GLib, "unix_signal_add") and hasattr(signal, "SIGTERM"):
            try:
                GLib.unix_signal_add(GLib.PRIORITY_HIGH, signal.SIGTERM, self._on_sigterm)
            except Exception:
                pass

    def _on_sigterm(self) -> bool:
        self._shutting_down = True
        self.quit()
        return False

    def do_shutdown(self) -> None:
        # Preserve persisted active_gadgets across session logout / app shutdown so
        # next-login `--restore` restores the user's open desktop gadgets.
        self._shutting_down = True
        for win in list(self._floating.values()):
            if isinstance(win.gadget, StickyNoteGadget):
                win.gadget.flush_save()
        super().do_shutdown()

    # --- GTK Application Activation & CLI Dispatch ---

    def do_activate(self) -> None:
        self.open_gallery()

    def do_command_line(self, command_line: Gio.ApplicationCommandLine) -> int:
        argv = command_line.get_arguments()[1:]
        ensure_aero7_css(GADGETS_CSS_PATH)

        if not argv:
            self.open_gallery()
            return 0

        parsed = parse_gadgets_cli_args(argv)
        open_gallery = bool(parsed["open_gallery"])
        open_showcase = bool(parsed["open_showcase"])
        restore = bool(parsed["restore"])
        close_all = bool(parsed["close_all"])
        requested_gadgets: list[str] = list(parsed["requested_gadgets"])

        if close_all:
            self._shutting_down = True
            try:
                self.close_all_floating(preserve_active=True)
                if self._showcase is not None:
                    self._showcase.close()
            finally:
                self._shutting_down = False
            return 0

        did_action = False

        if restore:
            self.config.load()
            if self.config.active_gadgets:
                for gid in list(self.config.active_gadgets):
                    self.launch_gadget(gid)
            did_action = True

        for tok in requested_gadgets:
            if tok == "all":
                self.launch_all_gadgets()
                did_action = True
            elif tok in GADGET_ALIASES:
                self.launch_gadget(GADGET_ALIASES[tok])
                did_action = True

        if open_showcase:
            self.open_showcase()
            did_action = True

        if open_gallery or not did_action:
            self.open_gallery()

        return 0


def main() -> int:
    app = Aero7GadgetsApp()
    return app.run(sys.argv)


if __name__ == "__main__":
    raise SystemExit(main())
