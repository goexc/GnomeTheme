#!/usr/bin/env python3
"""
Aero7 Control Panel - Classic 4-Tab Mouse Properties Modal Property Sheet (`main.cpl`).
"""

from __future__ import annotations

import copy
import time
from pathlib import Path
from typing import Any

import cairo
import gi

gi.require_version("Gtk", "4.0")
gi.require_version("Gdk", "4.0")
gi.require_version("Gio", "2.0")
gi.require_version("Pango", "1.0")

from gi.repository import Gdk, Gio, GLib, Gtk, Pango  # noqa: E402

from common.aero7_window import (  # noqa: E402
    Aero7PropertySheetDialog,
    show_aero7_confirm_dialog,
    show_aero7_info_dialog,
    show_aero7_prompt_dialog,
)
from .. import ensure_controlpanel_css  # noqa: E402
from ..backend.hardware_backend import (  # noqa: E402
    AERO7_SYSTEM_CURSOR_SCHEME_SIZES,
    CURSOR_ROLES_15,
    CURSOR_ROLES_15_BY_ID,
    CUSTOM_CURSOR_THEME_ID,
    _MOUSE_PROPS_TAB_INDEX,
    _apply_mouse_state,
    _build_cursor_scheme_catalog,
    _clear_box,
    _draw_fallback_cursor_vector,
    _load_cursor_file_surface,
    _load_cursor_schemes_store,
    _make_folder_dblclick_widget,
    _make_mp_option_icon,
    _read_live_mouse_state,
    _resolve_cursor_surface,
    _resolve_dialog_translator,
    _sanitize_scheme_id,
    _save_cursor_schemes_store,
    double_click_ms_to_slider,
    make_mouse_diagram_widget,
    slider_to_double_click_ms,
)


class Aero7MousePropertiesDialog(Aero7PropertySheetDialog):
    """
    1:1 Windows 7 Ultimate Classic "Mouse Properties" (main.cpl) 4-Tab Property Sheet Dialog (M13):
      - Inherits shared M12 Aero7PropertySheetDialog (418x485px, single Close button, #F0F0F0 sheet,
        4 white-surface tabs, #003399 GroupBoxes, dirty-state OK / Cancel / Apply(A) lossless rollback)
      Tab 0: Buttons         (left-handed + diagram, double-click speed + live folder test, ClickLock)
      Tab 1: Pointers        (default tab; Scheme GroupBox + 64x64 live XCursor preview, 15 Win7 roles
                              2-col list with #3399FF selection, Shadow/Theme checkboxes + Use Default/Browse)
      Tab 2: Pointer Options (speed, enhance precision, snap to default, trails, hide typing, Ctrl locate)
      Tab 3: Wheel           (vertical lines / 1 screen, natural scroll, horizontal tilt chars)
    """

    def __init__(self, parent_win: Any, initial_tab: str | int = "pointers") -> None:
        ensure_controlpanel_css()
        ensure_controlpanel_css()
        self._parent_win = parent_win
        self._t = _resolve_dialog_translator(parent_win)
        t = self._t

        icon_name = "input-mouse"
        try:
            display = Gdk.Display.get_default()
            if display is not None:
                it = Gtk.IconTheme.get_for_display(display)
                if it.has_icon("aero7-cp-mouse"):
                    icon_name = "aero7-cp-mouse"
        except Exception:
            pass

        super().__init__(
            parent_win if isinstance(parent_win, Gtk.Window) else None,
            title=t("mouse.dlg.title"),
            icon_name=icon_name,
            width=418,
            height=485,
            modal=True,
            resizable=False,
            white_client=False,
            close_on_escape=True,
            show_close_button=True,
            ok_label=t("mouse.dlg.ok"),
            cancel_label=t("mouse.dlg.cancel"),
            apply_label=t("mouse.dlg.apply"),
            show_apply=True,
        )
        self.add_css_class("aero7-mouse-props-dialog")

        self._syncing = False
        self._cleanup_callbacks: list[Callable[[], None]] = []

        self._applied_state: dict[str, Any] = _read_live_mouse_state()
        self._draft: dict[str, Any] = copy.deepcopy(self._applied_state)
        self._scheme_catalog, self._disk_themes_by_id = _build_cursor_scheme_catalog(t)

        # Ensure current scheme is selectable in catalog
        cur_sid = self._draft["cursor_scheme_id"]
        if cur_sid == CUSTOM_CURSOR_THEME_ID or not any(s["id"] == cur_sid for s in self._scheme_catalog):
            self._draft["cursor_scheme_id"] = self._scheme_catalog[0]["id"]
            self._applied_state["cursor_scheme_id"] = self._scheme_catalog[0]["id"]

        self._selected_role_id = CURSOR_ROLES_15[0][0]
        self._role_surfaces: dict[str, cairo.ImageSurface | None] = {}
        self._role_draw_areas: dict[str, Gtk.DrawingArea] = {}
        self._role_tag_labels: dict[str, Gtk.Label] = {}
        self._big_preview_da: Gtk.DrawingArea | None = None
        self._btn_use_default: Gtk.Button | None = None
        self._btn_del_scheme: Gtk.Button | None = None
        self._scheme_dd: Gtk.DropDown | None = None

        # Bind shared Aero7PropertySheetDialog notebook & footer buttons
        self._notebook = self.notebook
        self._btn_apply = self.btn_apply
        for btn in (self.btn_ok, self.btn_cancel, self.btn_apply):
            btn.add_css_class("mp-btn")

        # Build exactly 4 Win7 tabs (no Hardware tab)
        self.add_tab(t("mouse.dlg.tab_buttons"), self._build_buttons_tab())
        self.add_tab(t("mouse.dlg.tab_pointers"), self._build_pointers_tab())
        self.add_tab(t("mouse.dlg.tab_pointer_options"), self._build_pointer_options_tab())
        self.add_tab(t("mouse.dlg.tab_wheel"), self._build_wheel_tab())

        self.select_tab(initial_tab)
        self.connect("destroy", self._on_dialog_destroy)

    def select_tab(self, tab_key: str | int) -> None:
        raw = (str(tab_key) if tab_key is not None else "pointers").strip().lower()
        if raw in ("0", "1", "2", "3"):
            idx = int(raw)
        else:
            idx = _MOUSE_PROPS_TAB_INDEX.get(raw, 1)
        self.notebook.set_current_page(idx)

    def _mark_dirty(self) -> None:
        if self._syncing:
            return
        self.set_dirty(True)

    def _make_groupbox(self, title: str) -> tuple[Gtk.Box, Gtk.Box]:
        return self.make_groupbox(title)

    # ------------------------------------------------------------------
    # Tab 0: Buttons (鼠标键)
    # ------------------------------------------------------------------

    def _build_buttons_tab(self) -> Gtk.Box:
        t = self._t
        page = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8)
        page.add_css_class("mp-tab-body")

        # Group 1: Button configuration
        g1_wrap, g1 = self._make_groupbox(t("mouse.dlg.grp_btn_cfg"))
        g1_row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=12)
        g1_left = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=6)
        g1_left.set_hexpand(True)

        lh_chk = Gtk.CheckButton(label=t("mouse.dlg.switch_buttons"))
        lh_chk.set_active(bool(self._draft["left_handed"]))
        g1_left.append(lh_chk)

        lh_desc = Gtk.Label(label=t("mouse.dlg.switch_buttons_desc"), xalign=0.0)
        lh_desc.add_css_class("mp-desc")
        lh_desc.set_wrap(True)
        lh_desc.set_margin_start(22)
        g1_left.append(lh_desc)
        g1_row.append(g1_left)

        def _toggle_left_handed_from_diagram() -> None:
            lh_chk.set_active(not lh_chk.get_active())

        mouse_da = make_mouse_diagram_widget(
            lambda: bool(self._draft["left_handed"]),
            on_toggle=_toggle_left_handed_from_diagram,
        )
        g1_row.append(mouse_da)
        g1.append(g1_row)
        page.append(g1_wrap)

        def _on_lh_toggled(chk: Gtk.CheckButton) -> None:
            self._draft["left_handed"] = chk.get_active()
            mouse_da.queue_draw()
            self._mark_dirty()

        lh_chk.connect("toggled", _on_lh_toggled)

        # Group 2: Double-click speed + interactive Win7 folder animation
        g2_wrap, g2 = self._make_groupbox(t("mouse.dlg.grp_dblclick"))
        dc_desc = Gtk.Label(label=t("mouse.dlg.dblclick_desc"), xalign=0.0)
        dc_desc.add_css_class("mp-desc")
        dc_desc.set_wrap(True)
        g2.append(dc_desc)

        dc_row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=14)
        dc_left = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=4)
        dc_left.set_hexpand(True)
        dc_left.set_valign(Gtk.Align.CENTER)

        dc_hdr = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
        dc_lbl = Gtk.Label(label=t("mouse.dlg.dblclick_speed"), xalign=0.0)
        dc_lbl.add_css_class("mp-desc")
        dc_lbl.set_hexpand(True)
        dc_hdr.append(dc_lbl)
        dc_ms_lbl = Gtk.Label(label=f"{self._draft['double_click_ms']} ms", xalign=1.0)
        dc_ms_lbl.add_css_class("mp-hint")
        dc_hdr.append(dc_ms_lbl)
        dc_left.append(dc_hdr)

        dc_sc_row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=6)
        slow_l = Gtk.Label(label=t("mouse.slow"))
        slow_l.add_css_class("mp-desc")
        dc_sc_row.append(slow_l)

        dc_sc = Gtk.Scale.new_with_range(Gtk.Orientation.HORIZONTAL, 0.0, 10.0, 1.0)
        dc_sc.add_css_class("aero7-win7-scale")
        dc_sc.set_draw_value(False)
        dc_sc.set_digits(0)
        dc_sc.set_hexpand(True)
        for mk in range(0, 11, 2):
            dc_sc.add_mark(float(mk), Gtk.PositionType.BOTTOM, None)
        dc_sc.set_value(double_click_ms_to_slider(int(self._draft["double_click_ms"])))
        dc_sc_row.append(dc_sc)

        fast_l = Gtk.Label(label=t("mouse.fast"))
        fast_l.add_css_class("mp-desc")
        dc_sc_row.append(fast_l)
        dc_left.append(dc_sc_row)
        dc_row.append(dc_left)

        folder_frame = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=0)
        folder_frame.add_css_class("mp-dblclick-frame")
        folder_frame.set_valign(Gtk.Align.CENTER)
        folder_da, cancel_folder_timer = _make_folder_dblclick_widget(
            lambda: int(self._draft["double_click_ms"])
        )
        self._cleanup_callbacks.append(cancel_folder_timer)
        folder_frame.append(folder_da)
        dc_row.append(folder_frame)
        g2.append(dc_row)
        page.append(g2_wrap)

        def _on_dc_changed(sc: Gtk.Scale) -> None:
            ms = slider_to_double_click_ms(sc.get_value())
            self._draft["double_click_ms"] = ms
            dc_ms_lbl.set_text(f"{ms} ms")
            self._mark_dirty()

        dc_sc.connect("value-changed", _on_dc_changed)

        # Group 3: ClickLock
        g3_wrap, g3 = self._make_groupbox(t("mouse.dlg.grp_clicklock"))
        cl_chk = Gtk.CheckButton(label=t("mouse.dlg.clicklock"))
        cl_chk.set_active(bool(self._draft["click_lock"]))
        g3.append(cl_chk)

        cl_desc = Gtk.Label(label=t("mouse.dlg.clicklock_desc"), xalign=0.0)
        cl_desc.add_css_class("mp-desc")
        cl_desc.set_wrap(True)
        cl_desc.set_margin_start(22)
        g3.append(cl_desc)
        page.append(g3_wrap)

        def _on_cl_toggled(chk: Gtk.CheckButton) -> None:
            self._draft["click_lock"] = chk.get_active()
            self._mark_dirty()

        cl_chk.connect("toggled", _on_cl_toggled)
        return page

    # ------------------------------------------------------------------
    # Tab 1: Pointers (指针 — Default Entry Tab, 15 Win7 Roles)
    # ------------------------------------------------------------------

    def _current_scheme_meta(self) -> dict[str, Any]:
        sid = self._draft["cursor_scheme_id"]
        for sc in self._scheme_catalog:
            if sc["id"] == sid:
                return sc
        return self._scheme_catalog[0]

    def _reload_pointer_surfaces(self) -> None:
        meta = self._current_scheme_meta()
        base_theme = str(meta.get("base_theme") or "Aero7-Cursors")
        overrides: dict[str, str] = self._draft.get("cursor_overrides") or {}
        # Load 48px high-resolution native Win7 frames when available so Standard / Large / XL
        # display their exact relative glyph sizes crisply in the 60x60 preview box and role list.
        sz = max(32, min(48, int(self._draft.get("cursor_size", 32))))
        preview_sz = 48 if base_theme in AERO7_SYSTEM_CURSOR_SCHEME_SIZES else sz
        self._role_surfaces.clear()
        for role_id, _lkey, _canonical, aliases, _css_cur in CURSOR_ROLES_15:
            ov_path = overrides.get(role_id)
            surf: cairo.ImageSurface | None = None
            if ov_path:
                surf = _load_cursor_file_surface(Path(ov_path), preview_sz)
            if surf is None:
                surf = _resolve_cursor_surface(self._disk_themes_by_id, base_theme, aliases, preview_sz)
            self._role_surfaces[role_id] = surf
            da = self._role_draw_areas.get(role_id)
            if da is not None:
                da.queue_draw()
            tag_lbl = self._role_tag_labels.get(role_id)
            if tag_lbl is not None:
                tag_lbl.set_text(Path(ov_path).name if ov_path else "")
                tag_lbl.set_visible(bool(ov_path))
        if self._big_preview_da is not None:
            role_meta = CURSOR_ROLES_15_BY_ID.get(self._selected_role_id)
            if role_meta is not None:
                self._big_preview_da.set_cursor_from_name(role_meta[4])
            self._big_preview_da.queue_draw()
        self._refresh_pointers_buttons()

    def _refresh_pointers_buttons(self) -> None:
        if self._btn_use_default is not None:
            overrides = self._draft.get("cursor_overrides") or {}
            self._btn_use_default.set_sensitive(bool(overrides.get(self._selected_role_id)))
        if self._btn_del_scheme is not None:
            meta = self._current_scheme_meta()
            self._btn_del_scheme.set_sensitive(bool(meta.get("is_custom")))

    def _rebuild_scheme_dropdown_model(self) -> None:
        if self._scheme_dd is None:
            return
        prev = self._syncing
        self._syncing = True
        try:
            labels = [str(sc["label"]) for sc in self._scheme_catalog]
            model = Gtk.StringList.new(labels)
            self._scheme_dd.set_model(model)
            ids = [sc["id"] for sc in self._scheme_catalog]
            sid = self._draft["cursor_scheme_id"]
            self._scheme_dd.set_selected(ids.index(sid) if sid in ids else 0)
        finally:
            self._syncing = prev

    def _build_pointers_tab(self) -> Gtk.Box:
        t = self._t
        page = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=7)
        page.add_css_class("mp-tab-body")

        # Top row: Scheme(S) GroupBox (left) + 64x64px White Sunken Live XCursor Preview Frame (right)
        top_row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
        sch_wrap, sch_box = self._make_groupbox(t("mouse.dlg.grp_scheme"))
        sch_wrap.set_hexpand(True)

        sch_dd = Gtk.DropDown.new_from_strings([str(sc["label"]) for sc in self._scheme_catalog])
        sch_dd.add_css_class("mp-dropdown")
        sch_dd.set_hexpand(True)
        ids = [sc["id"] for sc in self._scheme_catalog]
        cur_sid = self._draft["cursor_scheme_id"]
        sch_dd.set_selected(ids.index(cur_sid) if cur_sid in ids else 0)
        sch_box.append(sch_dd)
        self._scheme_dd = sch_dd

        sch_btn_row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=6)
        sch_btn_row.set_halign(Gtk.Align.END)
        btn_save_as = Gtk.Button(label=t("mouse.dlg.btn_save_as"))
        btn_save_as.add_css_class("aero7-win7-btn")
        btn_save_as.add_css_class("mp-btn")
        sch_btn_row.append(btn_save_as)

        btn_del = Gtk.Button(label=t("mouse.dlg.btn_delete"))
        btn_del.add_css_class("aero7-win7-btn")
        btn_del.add_css_class("mp-btn")
        sch_btn_row.append(btn_del)
        self._btn_del_scheme = btn_del
        sch_box.append(sch_btn_row)
        top_row.append(sch_wrap)

        # Right-side 64x64px white sunken preview box for the currently selected XCursor role
        prev_wrap = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=0)
        prev_wrap.set_valign(Gtk.Align.END)
        prev_frame = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=0)
        prev_frame.add_css_class("mp-preview-frame")
        prev_frame.set_size_request(64, 64)
        big_da = Gtk.DrawingArea()
        big_da.set_content_width(60)
        big_da.set_content_height(60)
        self._big_preview_da = big_da

        def _draw_big(_a: Gtk.DrawingArea, cr: cairo.Context, w: int, h: int) -> None:
            cr.set_source_rgb(1.0, 1.0, 1.0)
            cr.rectangle(0, 0, w, h)
            cr.fill()
            rid = self._selected_role_id
            surf = self._role_surfaces.get(rid)
            target_px = 42.0
            if surf is not None:
                sw = float(max(1, surf.get_width()))
                sh = float(max(1, surf.get_height()))
                scale = target_px / max(sw, sh)
                dw = sw * scale
                dh = sh * scale
                cr.save()
                cr.translate((w - dw) / 2.0, (h - dh) / 2.0)
                cr.scale(scale, scale)
                cr.set_source_surface(surf, 0, 0)
                cr.paint()
                cr.restore()
            else:
                _draw_fallback_cursor_vector(cr, rid, w / 2.0, h / 2.0, 38.0)

        big_da.set_draw_func(_draw_big)
        prev_frame.append(big_da)
        prev_wrap.append(prev_frame)
        top_row.append(prev_wrap)
        page.append(top_row)

        # Middle section: Customize 15 pointer roles scrollable list
        cust_lbl = Gtk.Label(label=t("mouse.dlg.customize_label"), xalign=0.0)
        cust_lbl.add_css_class("mp-desc")
        page.append(cust_lbl)

        list_scroll = Gtk.ScrolledWindow()
        list_scroll.add_css_class("cp-win7-sunken-list")
        list_scroll.add_css_class("mp-list-scroll")
        list_scroll.set_policy(Gtk.PolicyType.NEVER, Gtk.PolicyType.AUTOMATIC)
        list_scroll.set_vexpand(True)
        list_scroll.set_min_content_height(168)
        page.append(list_scroll)

        role_list = Gtk.ListBox()
        role_list.add_css_class("mp-role-list")
        role_list.set_selection_mode(Gtk.SelectionMode.SINGLE)
        list_scroll.set_child(role_list)

        for idx_r, (role_id, lkey, _canonical, _aliases, _css_cur) in enumerate(CURSOR_ROLES_15):
            lrow = Gtk.ListBoxRow()
            lrow._role_id = role_id  # type: ignore[attr-defined]
            hbox = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
            hbox.set_hexpand(True)

            name_lbl = Gtk.Label(label=t(lkey), xalign=0.0)
            name_lbl.set_hexpand(True)
            name_lbl.set_ellipsize(Pango.EllipsizeMode.END)
            hbox.append(name_lbl)

            tag_lbl = Gtk.Label(label="", xalign=1.0)
            tag_lbl.add_css_class("mp-hint")
            tag_lbl.set_ellipsize(Pango.EllipsizeMode.MIDDLE)
            tag_lbl.set_max_width_chars(14)
            tag_lbl.set_visible(False)
            hbox.append(tag_lbl)
            self._role_tag_labels[role_id] = tag_lbl

            rda = Gtk.DrawingArea()
            rda.set_content_width(24)
            rda.set_content_height(21)
            rda.set_valign(Gtk.Align.CENTER)

            def _draw_row_cur(
                _a: Gtk.DrawingArea,
                cr: cairo.Context,
                w: int,
                h: int,
                rid: str = role_id,
            ) -> None:
                surf = self._role_surfaces.get(rid)
                target_px = 19.0
                if surf is not None:
                    sw = float(max(1, surf.get_width()))
                    sh = float(max(1, surf.get_height()))
                    scale = target_px / max(sw, sh)
                    dw = sw * scale
                    dh = sh * scale
                    cr.save()
                    cr.translate((w - dw) / 2.0, (h - dh) / 2.0)
                    cr.scale(scale, scale)
                    cr.set_source_surface(surf, 0, 0)
                    cr.paint()
                    cr.restore()
                else:
                    _draw_fallback_cursor_vector(cr, rid, w / 2.0, h / 2.0, 19.0)

            rda.set_draw_func(_draw_row_cur)
            hbox.append(rda)
            self._role_draw_areas[role_id] = rda

            lrow.set_child(hbox)
            role_list.append(lrow)
            if idx_r == 0:
                role_list.select_row(lrow)

        # Bottom controls matching Win7 main.cpl:
        # Row 1: [x] Enable pointer shadow(E) on left + [Use Default(F)] [Browse(B)...] on right
        # Row 2: [x] Allow themes to change mouse pointers(L) full-width below
        bot_wrap = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=4)
        bot_row1 = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=6)

        shadow_chk = Gtk.CheckButton(label=t("mouse.dlg.enable_shadow"))
        shadow_chk.set_active(bool(self._draft["pointer_shadow"]))
        shadow_chk.set_hexpand(True)
        shadow_chk.set_valign(Gtk.Align.CENTER)
        bot_row1.append(shadow_chk)

        btn_default = Gtk.Button(label=t("mouse.dlg.btn_use_default"))
        btn_default.add_css_class("aero7-win7-btn")
        btn_default.add_css_class("mp-btn")
        bot_row1.append(btn_default)
        self._btn_use_default = btn_default

        btn_browse = Gtk.Button(label=t("mouse.dlg.btn_browse"))
        btn_browse.add_css_class("aero7-win7-btn")
        btn_browse.add_css_class("mp-btn")
        bot_row1.append(btn_browse)
        bot_wrap.append(bot_row1)

        allow_theme_chk = Gtk.CheckButton(label=t("mouse.dlg.allow_theme_cursors"))
        allow_theme_chk.set_active(bool(self._draft["allow_theme_cursors"]))
        bot_wrap.append(allow_theme_chk)
        page.append(bot_wrap)

        # Handlers
        def _on_scheme_dd(drop: Gtk.DropDown, _pspec: Any) -> None:
            if self._syncing:
                return
            idx = drop.get_selected()
            if 0 <= idx < len(self._scheme_catalog):
                sc = self._scheme_catalog[idx]
                self._draft["cursor_scheme_id"] = sc["id"]
                self._draft["cursor_overrides"] = dict(sc.get("overrides") or {})
                rec_sz = sc.get("recommended_size") or AERO7_SYSTEM_CURSOR_SCHEME_SIZES.get(str(sc.get("base_theme") or ""))
                if rec_sz is not None:
                    self._draft["cursor_size"] = int(rec_sz)
                self._reload_pointer_surfaces()
                self._mark_dirty()

        sch_dd.connect("notify::selected", _on_scheme_dd)

        def _on_role_selected(_lb: Gtk.ListBox, row: Gtk.ListBoxRow | None) -> None:
            if row is not None and hasattr(row, "_role_id"):
                self._selected_role_id = str(row._role_id)
                if self._big_preview_da is not None:
                    rm = CURSOR_ROLES_15_BY_ID.get(self._selected_role_id)
                    if rm is not None:
                        self._big_preview_da.set_cursor_from_name(rm[4])
                    self._big_preview_da.queue_draw()
                self._refresh_pointers_buttons()

        role_list.connect("row-selected", _on_role_selected)

        def _open_cursor_browse(*_args: Any) -> None:
            rid = self._selected_role_id
            fd = Gtk.FileDialog()
            fd.set_title(t("mouse.dlg.browse_title"))
            fd.set_modal(True)
            try:
                filters = Gio.ListStore.new(Gtk.FileFilter)
                f_cur = Gtk.FileFilter()
                f_cur.set_name(t("mouse.dlg.browse_filter_cursors"))
                for pat in ("*.cur", "*.CUR", "*.png", "*.PNG", "*.ico", "*.ICO", "*"):
                    f_cur.add_pattern(pat)
                filters.append(f_cur)
                fd.set_filters(filters)
                fd.set_default_filter(f_cur)
                cur_meta = self._current_scheme_meta()
                cur_base = str(cur_meta.get("base_theme") or "Aero7-Cursors")
                init_dir = Path.home() / ".local" / "share" / "icons" / cur_base / "cursors"
                if not init_dir.is_dir():
                    init_dir = Path.home() / ".local" / "share" / "icons" / "Aero7-Cursors" / "cursors"
                if init_dir.is_dir():
                    fd.set_initial_folder(Gio.File.new_for_path(str(init_dir)))
            except Exception:
                pass

            def _done(dialog: Gtk.FileDialog, res: Gio.AsyncResult) -> None:
                try:
                    gf = dialog.open_finish(res)
                except Exception:
                    return
                if gf is None or not gf.get_path():
                    return
                chosen = Path(gf.get_path())
                if not chosen.is_file():
                    return
                surf = _load_cursor_file_surface(chosen, int(self._draft.get("cursor_size", 32)))
                if surf is None:
                    show_aero7_info_dialog(
                        self,
                        title=t("mouse.dlg.title"),
                        message=t("mouse.dlg.browse_invalid", name=chosen.name),
                        icon_name="dialog-warning",
                        ok_label=t("mouse.dlg.ok"),
                    )
                    return
                self._draft.setdefault("cursor_overrides", {})[rid] = str(chosen)
                self._reload_pointer_surfaces()
                self._mark_dirty()

            fd.open(self, None, _done)

        role_list.connect("row-activated", lambda _lb, _row: _open_cursor_browse())
        btn_browse.connect("clicked", _open_cursor_browse)

        def _on_use_default(_b: Gtk.Button) -> None:
            rid = self._selected_role_id
            ov = self._draft.get("cursor_overrides") or {}
            if rid in ov:
                ov.pop(rid, None)
                self._reload_pointer_surfaces()
                self._mark_dirty()

        btn_default.connect("clicked", _on_use_default)

        def _on_save_scheme(_b: Gtk.Button) -> None:
            cur_meta = self._current_scheme_meta()
            default_nm = cur_meta["label"] if cur_meta.get("is_custom") else t("mouse.dlg.save_default_name")

            def _do_save(new_name: str) -> None:
                store = _load_cursor_schemes_store()
                cmap: dict[str, Any] = store.setdefault("custom_schemes", {})
                existing_id: str | None = None
                for cid, cdata in cmap.items():
                    if isinstance(cdata, dict) and str(cdata.get("name", "")).strip().lower() == new_name.lower():
                        existing_id = cid
                        break
                cid = existing_id or _sanitize_scheme_id(
                    new_name,
                    "Aero7-Cursors-",
                    existing=set(cmap.keys()) | set(self._disk_themes_by_id.keys()),
                )
                base_th = str(cur_meta.get("base_theme") or "Aero7-Cursors")
                cmap[cid] = {
                    "id": cid,
                    "name": new_name,
                    "base_theme": base_th,
                    "overrides": dict(self._draft.get("cursor_overrides") or {}),
                }
                _save_cursor_schemes_store(store)
                self._scheme_catalog, self._disk_themes_by_id = _build_cursor_scheme_catalog(t)
                self._draft["cursor_scheme_id"] = cid
                self._rebuild_scheme_dropdown_model()
                self._reload_pointer_surfaces()
                self._mark_dirty()

            show_aero7_prompt_dialog(
                self,
                title=t("mouse.dlg.save_scheme_title"),
                default_text=default_nm,
                on_ok=_do_save,
                prompt_label=t("mouse.dlg.save_scheme_prompt"),
                icon_name="input-mouse",
                ok_label=t("mouse.dlg.ok"),
                cancel_label=t("mouse.dlg.cancel"),
                select_stem=False,
            )

        btn_save_as.connect("clicked", _on_save_scheme)

        def _on_del_scheme(_b: Gtk.Button) -> None:
            meta = self._current_scheme_meta()
            if not meta.get("is_custom"):
                return
            cid = meta["id"]

            def _confirmed() -> None:
                store = _load_cursor_schemes_store()
                store.get("custom_schemes", {}).pop(cid, None)
                _save_cursor_schemes_store(store)
                self._scheme_catalog, self._disk_themes_by_id = _build_cursor_scheme_catalog(t)
                self._draft["cursor_scheme_id"] = self._scheme_catalog[0]["id"]
                self._draft["cursor_overrides"] = {}
                self._rebuild_scheme_dropdown_model()
                self._reload_pointer_surfaces()
                self._mark_dirty()

            show_aero7_confirm_dialog(
                self,
                title=t("mouse.dlg.del_scheme_title"),
                message=t("mouse.dlg.del_scheme_msg", name=meta["label"]),
                on_confirm=_confirmed,
                confirm_label=t("snd.btn_delete_plain"),
                cancel_label=t("mouse.dlg.cancel"),
                icon_name="dialog-warning",
                default_cancel=True,
            )

        btn_del.connect("clicked", _on_del_scheme)

        def _on_shadow(chk: Gtk.CheckButton) -> None:
            self._draft["pointer_shadow"] = chk.get_active()
            self._mark_dirty()

        shadow_chk.connect("toggled", _on_shadow)

        def _on_allow_theme(chk: Gtk.CheckButton) -> None:
            self._draft["allow_theme_cursors"] = chk.get_active()
            self._mark_dirty()

        allow_theme_chk.connect("toggled", _on_allow_theme)

        self._reload_pointer_surfaces()
        return page

    # ------------------------------------------------------------------
    # Tab 2: Pointer Options (指针选项)
    # ------------------------------------------------------------------

    def _build_pointer_options_tab(self) -> Gtk.Box:
        t = self._t
        page = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8)
        page.add_css_class("mp-tab-body")

        # Group 1: Motion
        g1_wrap, g1 = self._make_groupbox(t("mouse.dlg.grp_motion"))
        m_row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=10)
        m_row.append(_make_mp_option_icon("motion"))

        m_col = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=6)
        m_col.set_hexpand(True)
        m_lbl = Gtk.Label(label=t("mouse.dlg.select_speed"), xalign=0.0)
        m_lbl.add_css_class("mp-desc")
        m_col.append(m_lbl)

        sp_row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=6)
        s_slow = Gtk.Label(label=t("mouse.slow"))
        s_slow.add_css_class("mp-desc")
        sp_row.append(s_slow)

        sp_sc = Gtk.Scale.new_with_range(Gtk.Orientation.HORIZONTAL, -1.0, 1.0, 0.05)
        sp_sc.add_css_class("aero7-win7-scale")
        sp_sc.set_draw_value(False)
        sp_sc.set_digits(2)
        sp_sc.set_hexpand(True)
        for mk in (-1.0, -0.5, 0.0, 0.5, 1.0):
            sp_sc.add_mark(mk, Gtk.PositionType.BOTTOM, None)
        sp_sc.set_value(float(self._draft["speed"]))
        sp_row.append(sp_sc)

        s_fast = Gtk.Label(label=t("mouse.fast"))
        s_fast.add_css_class("mp-desc")
        sp_row.append(s_fast)
        m_col.append(sp_row)

        enh_chk = Gtk.CheckButton(label=t("mouse.dlg.enhance_precision"))
        enh_chk.set_active(bool(self._draft["enhance_precision"]))
        m_col.append(enh_chk)
        m_row.append(m_col)
        g1.append(m_row)
        page.append(g1_wrap)

        def _on_sp(sc: Gtk.Scale) -> None:
            self._draft["speed"] = round(sc.get_value(), 2)
            self._mark_dirty()

        sp_sc.connect("value-changed", _on_sp)

        def _on_enh(chk: Gtk.CheckButton) -> None:
            self._draft["enhance_precision"] = chk.get_active()
            self._draft["enhance_precision_dirty"] = True
            self._mark_dirty()

        enh_chk.connect("toggled", _on_enh)

        # Group 2: Snap To
        g2_wrap, g2 = self._make_groupbox(t("mouse.dlg.grp_snap_to"))
        snap_row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=10)
        snap_row.append(_make_mp_option_icon("snap"))
        snap_chk = Gtk.CheckButton(label=t("mouse.dlg.snap_to_default"))
        snap_chk.set_active(bool(self._draft["snap_to_default"]))
        snap_chk.set_valign(Gtk.Align.CENTER)
        snap_row.append(snap_chk)
        g2.append(snap_row)
        page.append(g2_wrap)

        def _on_snap(chk: Gtk.CheckButton) -> None:
            self._draft["snap_to_default"] = chk.get_active()
            self._mark_dirty()

        snap_chk.connect("toggled", _on_snap)

        # Group 3: Visibility
        g3_wrap, g3 = self._make_groupbox(t("mouse.dlg.grp_visibility"))

        # Row A: Pointer trails + Short..Long scale
        tr_row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=10)
        tr_row.append(_make_mp_option_icon("trails"))
        tr_col = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=4)
        tr_col.set_hexpand(True)
        tr_chk = Gtk.CheckButton(label=t("mouse.dlg.display_trails"))
        tr_chk.set_active(bool(self._draft["show_trails"]))
        tr_col.append(tr_chk)

        tr_sc_row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=6)
        tr_sc_row.set_margin_start(22)
        tr_short = Gtk.Label(label=t("mouse.dlg.short"))
        tr_short.add_css_class("mp-desc")
        tr_sc_row.append(tr_short)

        tr_sc = Gtk.Scale.new_with_range(Gtk.Orientation.HORIZONTAL, 2.0, 7.0, 1.0)
        tr_sc.add_css_class("aero7-win7-scale")
        tr_sc.set_draw_value(False)
        tr_sc.set_digits(0)
        tr_sc.set_hexpand(True)
        for mk in (2.0, 3.0, 4.0, 5.0, 6.0, 7.0):
            tr_sc.add_mark(mk, Gtk.PositionType.BOTTOM, None)
        tr_sc.set_value(float(self._draft["trail_length"]))
        tr_sc.set_sensitive(bool(self._draft["show_trails"]))
        tr_sc_row.append(tr_sc)

        tr_long = Gtk.Label(label=t("mouse.dlg.long"))
        tr_long.add_css_class("mp-desc")
        tr_sc_row.append(tr_long)
        tr_col.append(tr_sc_row)
        tr_row.append(tr_col)
        g3.append(tr_row)

        def _on_tr_chk(chk: Gtk.CheckButton) -> None:
            active = chk.get_active()
            self._draft["show_trails"] = active
            tr_sc.set_sensitive(active)
            self._mark_dirty()

        tr_chk.connect("toggled", _on_tr_chk)

        def _on_tr_sc(sc: Gtk.Scale) -> None:
            self._draft["trail_length"] = int(round(sc.get_value()))
            self._mark_dirty()

        tr_sc.connect("value-changed", _on_tr_sc)

        # Row B: Hide pointer while typing
        ht_row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=10)
        ht_row.append(_make_mp_option_icon("typing"))
        ht_chk = Gtk.CheckButton(label=t("mouse.dlg.hide_typing"))
        ht_chk.set_active(bool(self._draft["hide_while_typing"]))
        ht_chk.set_valign(Gtk.Align.CENTER)
        ht_row.append(ht_chk)
        g3.append(ht_row)

        def _on_ht(chk: Gtk.CheckButton) -> None:
            self._draft["hide_while_typing"] = chk.get_active()
            self._mark_dirty()

        ht_chk.connect("toggled", _on_ht)

        # Row C: Show location of pointer when I press the CTRL key (real GNOME locate-pointer!)
        ctrl_row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=10)
        ctrl_row.append(_make_mp_option_icon("ctrl"))
        ctrl_chk = Gtk.CheckButton(label=t("mouse.dlg.locate_pointer"))
        ctrl_chk.set_active(bool(self._draft["locate_pointer"]))
        ctrl_chk.set_valign(Gtk.Align.CENTER)
        ctrl_row.append(ctrl_chk)
        g3.append(ctrl_row)

        def _on_ctrl(chk: Gtk.CheckButton) -> None:
            self._draft["locate_pointer"] = chk.get_active()
            self._mark_dirty()

        ctrl_chk.connect("toggled", _on_ctrl)
        page.append(g3_wrap)
        return page

    # ------------------------------------------------------------------
    # Tab 3: Wheel (滑轮)
    # ------------------------------------------------------------------

    def _build_wheel_tab(self) -> Gtk.Box:
        t = self._t
        page = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=9)
        page.add_css_class("mp-tab-body")

        # Group 1: Vertical Scrolling
        g1_wrap, g1 = self._make_groupbox(t("mouse.dlg.grp_vscroll"))
        v_top = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=10)
        v_top.append(_make_mp_option_icon("wheel_v"))
        v_desc = Gtk.Label(label=t("mouse.dlg.vscroll_desc"), xalign=0.0)
        v_desc.add_css_class("mp-desc")
        v_desc.set_wrap(True)
        v_desc.set_valign(Gtk.Align.CENTER)
        v_top.append(v_desc)
        g1.append(v_top)

        rb_lines = Gtk.CheckButton(label=t("mouse.dlg.vscroll_lines"))
        rb_lines.add_css_class("hw-win7-radio")
        rb_screen = Gtk.CheckButton(label=t("mouse.dlg.vscroll_screen"))
        rb_screen.add_css_class("hw-win7-radio")
        rb_screen.set_group(rb_lines)

        is_lines = self._draft["wheel_mode"] != "screen"
        rb_lines.set_active(is_lines)
        rb_screen.set_active(not is_lines)
        g1.append(rb_lines)

        spin_row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
        spin_row.set_margin_start(24)
        v_adj = Gtk.Adjustment(
            value=float(self._draft["wheel_lines"]),
            lower=1.0,
            upper=100.0,
            step_increment=1.0,
            page_increment=5.0,
        )
        v_spin = Gtk.SpinButton(adjustment=v_adj, climb_rate=1.0, digits=0)
        v_spin.add_css_class("mp-spin")
        v_spin.set_numeric(True)
        v_spin.set_width_chars(5)
        v_spin.set_sensitive(is_lines)
        spin_row.append(v_spin)
        g1.append(spin_row)

        g1.append(rb_screen)

        nat_chk = Gtk.CheckButton(label=t("mouse.natural_scroll"))
        nat_chk.set_active(bool(self._draft["natural_scroll"]))
        nat_chk.set_margin_top(6)
        g1.append(nat_chk)
        page.append(g1_wrap)

        def _on_vmode(_rb: Gtk.CheckButton) -> None:
            use_lines = rb_lines.get_active()
            self._draft["wheel_mode"] = "lines" if use_lines else "screen"
            v_spin.set_sensitive(use_lines)
            self._mark_dirty()

        rb_lines.connect("toggled", _on_vmode)
        rb_screen.connect("toggled", _on_vmode)

        def _on_vlines(sp: Gtk.SpinButton) -> None:
            self._draft["wheel_lines"] = max(1, min(100, sp.get_value_as_int()))
            self._mark_dirty()

        v_spin.connect("value-changed", _on_vlines)

        def _on_nat(chk: Gtk.CheckButton) -> None:
            self._draft["natural_scroll"] = chk.get_active()
            self._mark_dirty()

        nat_chk.connect("toggled", _on_nat)

        # Group 2: Horizontal Scrolling (Tilt Wheel)
        g2_wrap, g2 = self._make_groupbox(t("mouse.dlg.grp_hscroll"))
        h_top = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=10)
        h_top.append(_make_mp_option_icon("wheel_h"))
        h_desc = Gtk.Label(label=t("mouse.dlg.hscroll_desc"), xalign=0.0)
        h_desc.add_css_class("mp-desc")
        h_desc.set_wrap(True)
        h_desc.set_valign(Gtk.Align.CENTER)
        h_top.append(h_desc)
        g2.append(h_top)

        h_spin_row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
        h_spin_row.set_margin_start(48)
        h_adj = Gtk.Adjustment(
            value=float(self._draft["wheel_h_chars"]),
            lower=1.0,
            upper=100.0,
            step_increment=1.0,
            page_increment=5.0,
        )
        h_spin = Gtk.SpinButton(adjustment=h_adj, climb_rate=1.0, digits=0)
        h_spin.add_css_class("mp-spin")
        h_spin.set_numeric(True)
        h_spin.set_width_chars(5)
        h_spin_row.append(h_spin)
        g2.append(h_spin_row)
        page.append(g2_wrap)

        def _on_hchars(sp: Gtk.SpinButton) -> None:
            self._draft["wheel_h_chars"] = max(1, min(100, sp.get_value_as_int()))
            self._mark_dirty()

        h_spin.connect("value-changed", _on_hchars)
        return page

    # ------------------------------------------------------------------
    # OK / Cancel (Lossless Rollback) / Apply (Live Write Without Closing)
    # ------------------------------------------------------------------

    def _apply_current_draft(self) -> None:
        _apply_mouse_state(self._draft, self._scheme_catalog)
        self._applied_state = copy.deepcopy(self._draft)
        self.set_dirty(False)
        # Sync parent embedded Mouse page live if open
        pw = self._parent_win
        if pw is not None:
            try:
                if getattr(pw, "current_page", "") == "mouse" and "mouse" in getattr(pw, "_page_containers", {}):
                    from ..pages.hardware_pages import rebuild_mouse_page

                    rebuild_mouse_page(pw)
                if callable(getattr(pw, "_show_notice", None)):
                    pw._show_notice(self._t("mouse.dlg.notice_applied"))
            except Exception:
                pass

    def on_apply_changes(self) -> bool:
        self._apply_current_draft()
        return True

    def _handle_cancel(self) -> None:
        # Discard all unapplied modifications cleanly without touching persisted state
        self._draft = copy.deepcopy(self._applied_state)
        self.set_dirty(False)
        super()._handle_cancel()

    def _on_apply(self) -> None:
        self._handle_apply()

    def _on_ok(self) -> None:
        self._handle_ok()

    def _on_cancel(self) -> None:
        self._handle_cancel()

    def _on_dialog_destroy(self, *_args: Any) -> None:
        for cb in list(self._cleanup_callbacks):
            try:
                cb()
            except Exception:
                pass
        self._cleanup_callbacks.clear()
        if self._parent_win is not None and getattr(self._parent_win, "_mouse_props_dlg", None) is self:
            self._parent_win._mouse_props_dlg = None


def open_mouse_properties_dialog(parent_win: Any, initial_tab: str | int = "pointers") -> None:
    """
    Frozen cross-track contract (M13 -> Personalization "Change mouse pointers" & Mouse sub-page).
    Open the 1:1 Windows 7 Classic 4-tab "Mouse Properties" modal dialog (Aero7PropertySheetDialog).
    Supported initial_tab values: "buttons" | "pointers" | "pointer_options" | "wheel" (or 0..3).
    """
    if parent_win is not None:
        existing = getattr(parent_win, "_mouse_props_dlg", None)
        if existing is not None:
            try:
                if existing.get_visible():
                    existing.select_tab(initial_tab)
                    existing.present()
                    return
            except Exception:
                parent_win._mouse_props_dlg = None

    dlg = Aero7MousePropertiesDialog(parent_win, initial_tab=initial_tab)
    if parent_win is not None:
        parent_win._mouse_props_dlg = dlg
    dlg.present()

def open_mouse_pointers_dialog(win: Any) -> None:
    """Open Mouse Properties dialog at the Pointers tab, falling back to the Mouse sub-page."""
    try:
        open_mouse_properties_dialog(win, initial_tab="pointers")
    except Exception:
        win.navigate("mouse", record_history=True)
