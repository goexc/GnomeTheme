#!/usr/bin/env python3
"""
Aero7 Desktop Gadgets Suite (org.aero7.Gadgets)
1:1 Native GTK 4.16 + PyGObject + Cairo Windows 7 Ultimate Desktop Gadgets Gallery,
Showcase Strip, and 5 Floating Cairo Glass Gadgets for AlmaLinux 10.

CLI Modes:
  aero7-gadgets                           Open Windows 7 Desktop Gadgets Gallery
  aero7-gadgets --gallery                 Open Windows 7 Desktop Gadgets Gallery
  aero7-gadgets --gadget=clock|cpumeter|calendar|notes|slideshow|all
                                          Launch one, comma-separated, or all floating gadgets
  aero7-gadgets --showcase                Open vertical frameless glass Showcase Strip
  aero7-gadgets --restore                 Restore active gadgets from ~/.config/aero7-gadgets.json
"""

from __future__ import annotations

import datetime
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
    ensure_aero7_css,
    load_aero7_gsettings,
    make_color_icon,
)
from gadgets_core import (  # noqa: E402
    AUTOSTART_DESKTOP_PATH,
    CLOCK_FACE_COUNT,
    CPU_STYLE_COUNT,
    GADGET_ALIASES,
    GADGET_ORDER,
    GadgetsConfig,
    is_autostart_enabled,
    normalize_slideshow_interval,
    set_autostart_enabled,
)
from gadget_widgets import (  # noqa: E402
    FLOAT_TITLE_TAG,
    GADGET_STRINGS,
    GADGETS_CSS_PATH,
    CalendarGadget,
    ClockGadget,
    CpuMeterGadget,
    FloatingGadgetWindow,
    GadgetHoverContainer,
    SlideShowGadget,
    StickyNoteGadget,
    StickyNotesStore,
    draw_calendar_compact,
    draw_clock_artwork,
    draw_cpumeter_artwork,
    draw_slideshow_preview_artwork,
    draw_sticky_preview_artwork,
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
            size=138,
            on_face_changed=app.on_clock_face_changed,
            on_open_gallery=app.open_gallery,
            on_close=self.close,
        )
        self.clock_host = GadgetHoverContainer(
            self.clock_gadget,
            self.i18n,
            gadget_kind="clock",
            wrap_window_handle=True,
            show_close=False,
            on_cycle_style=self.clock_gadget.cycle_style,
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
            on_cycle_style=self.cpu_gadget.cycle_style,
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
            on_cycle_style=self.cal_gadget.cycle_style,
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
            on_cycle_style=self.slideshow_gadget.open_options_dialog,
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
# Windows 7 Ultimate Desktop Gadgets Gallery (Aero7AppWindow, 580x420)
# ---------------------------------------------------------------------------


class GadgetsGalleryWindow(Aero7AppWindow):
    """Authentic Windows 7 Desktop Gadgets Gallery with live Cairo preview grid."""

    def __init__(self, app: "Aero7GadgetsApp") -> None:
        self.app_ref = app
        self.i18n = app.i18n
        super().__init__(
            app=app,
            title=self.i18n.t("gallery.title"),
            icon_name="aero7-gadgets",
            width=648,
            height=468,
            show_min=True,
            show_max=True,
            white_client=True,
            extra_css=GADGETS_CSS_PATH,
        )
        self.add_css_class("aero7-gadgets-window")
        self.set_size_request(540, 388)

        self._selected_id: str = "clock"
        self._syncing_autostart: bool = False
        self._tiles: dict[str, Gtk.FlowBoxChild] = {}
        self._tile_labels: dict[str, Gtk.Label] = {}
        self._tile_badges: dict[str, Gtk.Label] = {}
        self._tile_previews: dict[str, Gtk.Widget] = {}
        self._footer_thumbs: dict[str, Gtk.DrawingArea] = {}

        self._build_ui()
        self._apply_i18n()
        self.sync_autostart_state()
        self.sync_active_badges()
        self._select_gadget("clock")
        self.connect("close-request", self._on_close_request)

    def _build_ui(self) -> None:
        # 1. Top Windows 7 Ice-Blue Gloss Command Bar + Recessed Search Box
        cmd_bar = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=4)
        cmd_bar.add_css_class("gadgets-cmdbar")

        self.btn_add = Gtk.Button()
        self.btn_add.add_css_class("gadgets-cmd-btn")
        self.btn_add.add_css_class("primary")
        self.btn_add.connect("clicked", lambda _b: self._launch_selected())
        cmd_bar.append(self.btn_add)

        cmd_sep = Gtk.Box()
        cmd_sep.add_css_class("gadgets-cmd-sep")
        cmd_bar.append(cmd_sep)

        self.btn_launch_all = Gtk.Button()
        self.btn_launch_all.add_css_class("gadgets-cmd-btn")
        self.btn_launch_all.connect("clicked", lambda _b: self.app_ref.launch_all_gadgets())
        cmd_bar.append(self.btn_launch_all)

        self.btn_showcase = Gtk.Button()
        self.btn_showcase.add_css_class("gadgets-cmd-btn")
        self.btn_showcase.connect("clicked", lambda _b: self.app_ref.open_showcase())
        cmd_bar.append(self.btn_showcase)

        self.btn_close_all = Gtk.Button()
        self.btn_close_all.add_css_class("gadgets-cmd-btn")
        self.btn_close_all.connect("clicked", lambda _b: self.app_ref.close_all_floating())
        cmd_bar.append(self.btn_close_all)

        spacer = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=0)
        spacer.set_hexpand(True)
        cmd_bar.append(spacer)

        self.search_entry = Gtk.SearchEntry()
        self.search_entry.add_css_class("gadgets-search")
        self.search_entry.set_size_request(176, -1)
        self.search_entry.connect("search-changed", self._on_search_changed)
        cmd_bar.append(self.search_entry)

        self.client_box.append(cmd_bar)

        # 2. Crisp White Grid of Live Cairo Gadget Previews
        self.content_stack = Gtk.Stack()
        self.content_stack.set_hexpand(True)
        self.content_stack.set_vexpand(True)
        self.content_stack.add_css_class("gadgets-grid-wrap")

        scroll = Gtk.ScrolledWindow()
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

        scroll.set_child(self.flow)
        self.content_stack.add_named(scroll, "grid")

        self.empty_label = Gtk.Label()
        self.empty_label.add_css_class("gadgets-empty-label")
        self.empty_label.set_halign(Gtk.Align.CENTER)
        self.empty_label.set_valign(Gtk.Align.CENTER)
        self.content_stack.add_named(self.empty_label, "empty")
        self.content_stack.set_visible_child_name("grid")

        self.client_box.append(self.content_stack)

        # 3. Bottom Windows 7 Details / Description Footer
        footer = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=12)
        footer.add_css_class("gadgets-footer")

        self.footer_thumb_stack = Gtk.Stack()
        self.footer_thumb_stack.set_valign(Gtk.Align.CENTER)
        for gid in GADGET_ORDER:
            area = self._make_static_thumb(gid, 48)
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

        self.client_box.append(footer)

        # 4. Bottom Login Autostart Restoration Strip (~/.config/autostart/aero7-gadgets-restore.desktop)
        autostart_bar = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
        autostart_bar.add_css_class("gadgets-autostart-bar")

        self.chk_autostart = Gtk.CheckButton()
        self.chk_autostart.add_css_class("gadgets-autostart-check")
        self.chk_autostart.set_halign(Gtk.Align.START)
        self.chk_autostart.set_valign(Gtk.Align.CENTER)
        self.chk_autostart.connect("toggled", self._on_autostart_toggled)
        autostart_bar.append(self.chk_autostart)

        self.client_box.append(autostart_bar)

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
        overlay.set_size_request(92, 86)

        preview: Gtk.Widget
        if gid == "clock":
            preview = ClockGadget(
                self.i18n,
                face_index=self.app_ref.config.clock_face,
                size=82,
                interactive=False,
            )
        elif gid == "cpumeter":
            preview = CpuMeterGadget(
                self.i18n,
                style_index=self.app_ref.config.cpu_style,
                width=90,
                height=76,
                interactive=False,
            )
        elif gid == "calendar":
            preview = CalendarGadget(
                self.i18n,
                expanded=False,
                compact_size=(80, 82),
                interactive=False,
            )
        elif gid == "slideshow":
            area = Gtk.DrawingArea()
            area.set_content_width(92)
            area.set_content_height(78)
            area.set_draw_func(self._draw_slideshow_tile)
            preview = area
        else:
            area = Gtk.DrawingArea()
            area.set_content_width(82)
            area.set_content_height(82)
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
                draw_clock_artwork(cr, float(w), float(h), self.app_ref.config.clock_face, datetime.datetime.now())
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
            else:
                notes = self.app_ref.notes_store.load(default_text=self.i18n.t("note.welcome"))
                color = notes[0]["color"] if notes else "yellow"
                draw_sticky_preview_artwork(cr, float(w), float(h), color)

        area.set_draw_func(_draw)
        return area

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

    def _launch_selected(self) -> None:
        if self._selected_id == "notes":
            self.app_ref.launch_gadget("notes", spawn_extra_if_open=True)
        else:
            self.app_ref.launch_gadget(self._selected_id)

    def _on_search_changed(self, entry: Gtk.SearchEntry) -> None:
        q = entry.get_text().strip().lower()
        visible_count = 0
        first_visible: str | None = None
        for gid in GADGET_ORDER:
            haystack = " ".join(
                [
                    gid,
                    self.i18n.t(f"gadget.{gid}.name"),
                    self.i18n.t(f"gadget.{gid}.desc"),
                    self.i18n.t(f"gadget.{gid}.kw"),
                ]
            ).lower()
            match = (not q) or (q in haystack)
            self._tiles[gid].set_visible(match)
            if match:
                visible_count += 1
                if first_visible is None:
                    first_visible = gid

        if visible_count == 0:
            self.content_stack.set_visible_child_name("empty")
        else:
            self.content_stack.set_visible_child_name("grid")
            if not self._tiles[self._selected_id].get_visible() and first_visible is not None:
                self._select_gadget(first_visible)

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
        self.btn_add.set_label(f"+ {btn_text}" if not is_running or gid == "notes" else btn_text)
        self.btn_footer_add.set_label(btn_text)

    def sync_active_badges(self) -> None:
        any_open = self.app_ref.has_any_floating()
        self.btn_close_all.set_sensitive(any_open)
        running_txt = self.i18n.t("gallery.running")
        for gid, badge in self._tile_badges.items():
            active = self.app_ref.is_gadget_running(gid)
            badge.set_text(f"● {running_txt}")
            badge.set_visible(active)
        self._update_footer()

    def sync_preview_styles(self) -> None:
        clk = self._tile_previews.get("clock")
        if isinstance(clk, ClockGadget):
            clk.face_index = self.app_ref.config.clock_face
            clk.area.queue_draw()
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
        self.btn_launch_all.set_label(self.i18n.t("gallery.launch_all"))
        self.btn_showcase.set_label(self.i18n.t("gallery.showcase"))
        self.btn_close_all.set_label(self.i18n.t("gallery.close_all"))
        self.search_entry.set_placeholder_text(self.i18n.t("gallery.search_placeholder"))
        self.empty_label.set_text(self.i18n.t("gallery.empty_search"))
        self.chk_autostart.set_label(self.i18n.t("gallery.autostart"))
        self.chk_autostart.set_tooltip_text(self.i18n.t("gallery.autostart_tip"))
        for gid, lbl in self._tile_labels.items():
            lbl.set_text(self.i18n.t(f"gadget.{gid}.name"))
        for prev in self._tile_previews.values():
            if hasattr(prev, "refresh_i18n"):
                prev.refresh_i18n()
        self.sync_active_badges()
        self._update_footer()

    def refresh_i18n(self) -> None:
        self._apply_i18n()

    def _on_close_request(self, *_args) -> bool:
        self.app_ref.on_gallery_closed()
        return False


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
        self.config = GadgetsConfig()
        self.notes_store = StickyNotesStore()

        self._gallery: GadgetsGalleryWindow | None = None
        self._showcase: ShowcaseStripWindow | None = None
        self._floating: dict[str, FloatingGadgetWindow] = {}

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
        if self._gallery is not None:
            self._gallery.sync_preview_styles()

    def on_cpu_style_changed(self, style_idx: int) -> None:
        self.config.cpu_style = style_idx % CPU_STYLE_COUNT
        self.config.save()
        if self._gallery is not None:
            self._gallery.sync_preview_styles()

    def on_calendar_expanded_changed(self, expanded: bool) -> None:
        self.config.calendar_expanded = expanded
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
        if norm == "clock":
            widget = ClockGadget(
                self.i18n,
                face_index=self.config.clock_face,
                size=156,
                on_face_changed=self.on_clock_face_changed,
                on_open_gallery=self.open_gallery,
                on_close=lambda: self._close_instance("clock"),
            )
            cycle_cb = widget.cycle_style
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
            cycle_cb = widget.cycle_style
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
            cycle_cb = widget.cycle_style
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
            cycle_cb = widget.open_options_dialog

        saved_pos = self.config.ensure_position(norm)
        win = FloatingGadgetWindow(
            self,
            self.i18n,
            norm,
            widget,
            instance_key=norm,
            saved_position=saved_pos,
            on_cycle_style=cycle_cb,
            on_closed=self._on_floating_closed,
        )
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
            on_cycle_style=note_widget.cycle_style,
            on_new_note=self.spawn_new_sticky_note,
            on_closed=self._on_floating_closed,
        )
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
        self._sync_active_config()

    def close_all_floating(self) -> None:
        for win in list(self._floating.values()):
            win.close()

    # --- GTK Application Activation & CLI Dispatch ---

    def do_activate(self) -> None:
        self.open_gallery()

    def do_command_line(self, command_line: Gio.ApplicationCommandLine) -> int:
        argv = command_line.get_arguments()[1:]
        ensure_aero7_css(GADGETS_CSS_PATH)

        if not argv:
            self.open_gallery()
            return 0

        open_gallery = False
        open_showcase = False
        restore = False
        close_all = False
        requested_gadgets: list[str] = []

        i = 0
        while i < len(argv):
            arg = argv[i]
            if arg in ("--gallery", "-g"):
                open_gallery = True
            elif arg in ("--showcase", "-s"):
                open_showcase = True
            elif arg == "--restore":
                restore = True
            elif arg == "--close-all":
                close_all = True
            elif arg.startswith("--gadget="):
                raw_val = arg.split("=", 1)[1]
                for tok in raw_val.split(","):
                    tok = tok.strip().lower()
                    if tok:
                        requested_gadgets.append(tok)
            elif arg == "--gadget" and i + 1 < len(argv):
                i += 1
                for tok in argv[i].split(","):
                    tok = tok.strip().lower()
                    if tok:
                        requested_gadgets.append(tok)
            i += 1

        if close_all:
            self.close_all_floating()
            if self._showcase is not None:
                self._showcase.close()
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
