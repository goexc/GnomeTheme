#!/usr/bin/env python3
"""
Aero7 Control Panel - Classic Windows 7 Desktop Icon Settings Modal Property Sheet (`desk.cpl`).
"""

from __future__ import annotations

import json
import os
from pathlib import Path
from typing import Any, Callable

import gi

gi.require_version("Gtk", "4.0")
gi.require_version("Gdk", "4.0")
gi.require_version("Gio", "2.0")
gi.require_version("GdkPixbuf", "2.0")
gi.require_version("Pango", "1.0")

from gi.repository import Gdk, GdkPixbuf, Gio, GLib, Gtk, Pango  # noqa: E402

from common.aero7_window import (  # noqa: E402
    Aero7DialogWindow,
    Aero7PropertySheetDialog,
    make_color_icon,
)
from .. import ensure_controlpanel_css  # noqa: E402
from ..backend.personalize_backend import (  # noqa: E402
    DESKTOP_ICON_CHECKBOXES,
    DESKTOP_ICON_PICKER_BUILTINS,
    DESKTOP_ICON_SLOTS,
    _clear_box,
    _load_square_cropped_pixbuf,
    _read_desktop_custom_icons,
    _safe_is_file,
    _schema_has_key,
)


def _make_desktop_icon_widget(icon_spec: str, fallback_icon: str, size: int = 34) -> Gtk.Widget:
    """Render either a local custom icon image file or a theme icon name at `size` px."""
    spec = (icon_spec or "").strip()
    if spec and ("/" in spec or "\\" in spec or spec.startswith("~")):
        cand = Path(os.path.expanduser(spec))
        if _safe_is_file(cand):
            pb = _load_square_cropped_pixbuf(cand, size)
            if pb is not None:
                try:
                    pic = Gtk.Picture.new_for_paintable(Gdk.Texture.new_for_pixbuf(pb))
                    pic.set_size_request(size, size)
                    pic.set_can_shrink(True)
                    return pic
                except Exception:
                    pass
    return make_color_icon(spec or fallback_icon, size, "cp-cat-icon", fallback=fallback_icon)


def _open_change_icon_picker_dialog(
    parent_dlg: Gtk.Window,
    t: Callable[..., str],
    current_value: str,
    default_icon: str,
    on_selected: Callable[[str], None],
) -> None:
    """Nested Windows 7 'Change Icon' dialog (built-in Aero7 icons + Browse custom file)."""
    picker = Aero7DialogWindow(
        parent=parent_dlg,
        title=t("dicons.picker_title"),
        icon_name="preferences-desktop-wallpaper",
        width=440,
        height=-1,
        modal=True,
        resizable=False,
        white_client=False,
        show_close_button=True,
    )

    body = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=10)
    body.add_css_class("aero7-dialog-body")
    body.add_css_class("gray-bg")
    picker.client_box.append(body)

    prompt = Gtk.Label(label=t("dicons.picker_prompt"), xalign=0.0)
    prompt.add_css_class("aero7-dialog-message")
    body.append(prompt)

    entry_row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
    ent = Gtk.Entry()
    ent.add_css_class("aero7-dialog-entry")
    ent.set_hexpand(True)
    ent.set_text(current_value or default_icon)
    entry_row.append(ent)

    btn_browse = Gtk.Button(label=t("dicons.picker_browse"))
    btn_browse.add_css_class("aero7-win7-btn")
    entry_row.append(btn_browse)
    body.append(entry_row)

    hint = Gtk.Label(label=t("dicons.picker_select_hint"), xalign=0.0)
    hint.add_css_class("aero7-dialog-sub")
    body.append(hint)

    scroll = Gtk.ScrolledWindow()
    scroll.add_css_class("cp-win7-sunken-list")
    scroll.add_css_class("cp-dicons-picker-scroll")
    scroll.set_policy(Gtk.PolicyType.NEVER, Gtk.PolicyType.AUTOMATIC)
    scroll.set_min_content_height(184)
    scroll.set_max_content_height(210)
    body.append(scroll)

    flow = Gtk.FlowBox()
    flow.set_selection_mode(Gtk.SelectionMode.NONE)
    flow.set_homogeneous(True)
    flow.set_min_children_per_line(6)
    flow.set_max_children_per_line(6)
    flow.set_column_spacing(6)
    flow.set_row_spacing(6)
    flow.set_margin_top(6)
    flow.set_margin_bottom(6)
    flow.set_margin_start(6)
    flow.set_margin_end(6)
    scroll.set_child(flow)

    tile_btns: list[tuple[str, Gtk.Button]] = []
    chosen_val = [current_value or default_icon]

    def _select_name(val: str) -> None:
        chosen_val[0] = val
        ent.set_text(val)
        for ic_name, b in tile_btns:
            if ic_name == val:
                b.add_css_class("selected")
            else:
                b.remove_css_class("selected")

    for ic_name in DESKTOP_ICON_PICKER_BUILTINS:
        btn = Gtk.Button()
        btn.add_css_class("cp-dicons-picker-tile")
        btn.set_tooltip_text(ic_name)
        btn.set_cursor_from_name("pointer")
        btn.set_child(make_color_icon(ic_name, 32, "cp-cat-icon", fallback=default_icon))
        if ic_name == chosen_val[0]:
            btn.add_css_class("selected")
        btn.connect("clicked", lambda _b, n=ic_name: _select_name(n))
        flow.append(btn)
        tile_btns.append((ic_name, btn))

    def _on_browse(_btn: Gtk.Button) -> None:
        fd = Gtk.FileDialog()
        fd.set_title(t("dicons.picker_file_title"))
        fd.set_modal(True)
        try:
            filters = Gio.ListStore.new(Gtk.FileFilter)
            f_ic = Gtk.FileFilter()
            f_ic.set_name(t("usr.av.filter_images"))
            for pat in ("*.png", "*.svg", "*.ico", "*.xpm", "*.jpg", "*.jpeg", "*.webp", "*.bmp"):
                f_ic.add_pattern(pat)
            filters.append(f_ic)
            fd.set_filters(filters)
            fd.set_default_filter(f_ic)
        except Exception:
            pass

        def _done(dialog: Gtk.FileDialog, res: Gio.AsyncResult) -> None:
            try:
                gf = dialog.open_finish(res)
            except (GLib.Error, Exception):
                return
            if gf is None or not gf.get_path():
                return
            p = gf.get_path()
            if p and _safe_is_file(Path(p)):
                _select_name(p)

        fd.open(picker, None, _done)

    btn_browse.connect("clicked", _on_browse)

    def _commit_ok() -> None:
        val = ent.get_text().strip() or default_icon
        on_selected(val)
        picker.close()

    picker.add_footer_buttons(
        [
            (t("dicons.btn_ok"), _commit_ok, True),
            (t("dicons.btn_cancel"), picker.close, False),
        ]
    )
    picker.present()


class _DesktopIconsPropertySheet(Aero7PropertySheetDialog):
    """M13 desk.cpl 'Desktop Icon Settings' property sheet built on M12 Aero7PropertySheetDialog."""

    def __init__(
        self,
        parent: Gtk.Window | None,
        title: str,
        *,
        ok_label: str,
        cancel_label: str,
        apply_label: str,
        apply_cb: Callable[[], bool],
    ) -> None:
        super().__init__(
            parent,
            title=title,
            icon_name="preferences-desktop-wallpaper",
            width=468,
            height=-1,
            modal=True,
            resizable=False,
            white_client=False,
            show_close_button=True,
            ok_label=ok_label,
            cancel_label=cancel_label,
            apply_label=apply_label,
            show_apply=True,
        )
        self._apply_cb = apply_cb
        self.notebook.add_css_class("cp-dicons-notebook")
        for b in (self.btn_ok, self.btn_cancel, self.btn_apply):
            b.add_css_class("cp-b2-compact-btn")

    def on_apply_changes(self) -> bool:
        return bool(self._apply_cb())


def open_desktop_icons_dialog(win: Any) -> None:
    """
    Open the 1:1 Windows 7 'Desktop Icon Settings' modal dialog (M13 / desk.cpl):
      - Built natively on M12 Aero7PropertySheetDialog (single Close '×' caption pill,
        #F0F0F0 sheet interior, white-surface single tab 'Desktop Icons', right-aligned
        OK / Cancel / Apply(A) buttons with unified dirty-state sensitivity tracking)
      - Win32 GroupBox (.aero7-propsheet-groupbox / #003399 blue title):
          * 2-column 5 checkboxes (Computer / User's Files / Network | Recycle Bin / Control Panel)
          * 3D sunken white 5-icon preview box (.cp-win7-sunken-list)
          * Right-aligned 'Change Icon(H)...' & 'Restore Default(S)' buttons
      - 'Allow themes to change desktop icons(L)' checkbox below GroupBox
    """
    ensure_controlpanel_css()
    t = win.i18n.t
    gs = win.gsettings
    has_gs = gs is not None

    # Read current GSettings safely via _schema_has_key
    staged_checks: dict[str, bool] = {}
    for key, _lbl_key, default_val in DESKTOP_ICON_CHECKBOXES:
        val = default_val
        if gs is not None and _schema_has_key(gs, key):
            try:
                val = bool(gs.get_boolean(key))
            except Exception:
                val = default_val
        staged_checks[key] = val

    staged_allow_theme = True
    if gs is not None and _schema_has_key(gs, "desktop-allow-theme-icons"):
        try:
            staged_allow_theme = bool(gs.get_boolean("desktop-allow-theme-icons"))
        except Exception:
            staged_allow_theme = True

    staged_custom_icons: dict[str, str] = _read_desktop_custom_icons(gs)
    state: dict[str, Any] = {
        "allow_theme": staged_allow_theme,
        "selected_slot": "computer",
    }

    def _commit_desktop_icons() -> bool:
        if gs is None:
            return True
        prev = win._syncing
        win._syncing = True
        try:
            for gkey, val in staged_checks.items():
                if _schema_has_key(gs, gkey):
                    try:
                        gs.set_boolean(gkey, bool(val))
                    except Exception:
                        pass
            if _schema_has_key(gs, "desktop-allow-theme-icons"):
                try:
                    gs.set_boolean("desktop-allow-theme-icons", bool(state["allow_theme"]))
                except Exception:
                    pass
            if _schema_has_key(gs, "desktop-custom-icons"):
                try:
                    payload = json.dumps(staged_custom_icons, ensure_ascii=False, sort_keys=True)
                    gs.set_string("desktop-custom-icons", payload)
                except Exception:
                    pass
        finally:
            win._syncing = prev
        win._show_notice(t("dicons.applied_notice"))
        return True

    dlg = _DesktopIconsPropertySheet(
        parent=win,
        title=t("dicons.title"),
        ok_label=t("dicons.btn_ok"),
        cancel_label=t("dicons.btn_cancel"),
        apply_label=t("dicons.btn_apply"),
        apply_cb=_commit_desktop_icons,
    )

    tab_sheet = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=10)
    tab_sheet.add_css_class("cp-dicons-tab-sheet")
    tab_sheet.add_css_class("cp-b2-dicons-sheet")
    dlg.add_tab(t("dicons.tab"), tab_sheet)

    # Native M12 Win32 GroupBox (#003399 blue title + #D5DFE5 frame)
    grp_outer, grp_inner = dlg.make_groupbox(t("dicons.group"))
    grp_inner.add_css_class("cp-b2-dicons-group-inner")
    grp_inner.set_spacing(10)
    tab_sheet.append(grp_outer)

    chk_grid = Gtk.Grid()
    chk_grid.set_column_spacing(26)
    chk_grid.set_row_spacing(5)
    chk_grid.set_column_homogeneous(True)
    grp_inner.append(chk_grid)

    def _mark_dirty() -> None:
        dlg.set_dirty(True)

    # Exact Win7 column-major layout: left (Computer, User's Files, Network), right (Recycle Bin, Control Panel)
    for idx, (gkey, lbl_key, _def) in enumerate(DESKTOP_ICON_CHECKBOXES):
        cb = Gtk.CheckButton(label=t(lbl_key))
        cb.set_active(staged_checks[gkey])
        cb.set_sensitive(has_gs)

        def _on_cb(chk: Gtk.CheckButton, k: str = gkey) -> None:
            staged_checks[k] = bool(chk.get_active())
            _mark_dirty()

        cb.connect("toggled", _on_cb)
        col_i = 0 if idx < 3 else 1
        row_i = idx if idx < 3 else (idx - 3)
        chk_grid.attach(cb, col_i, row_i, 1, 1)

    # Middle 3D Sunken White Icon Customization List (5 slots, generous Win7 vertical box)
    username_display = os.environ.get("USER") or Path.home().name or "User"
    try:
        import getpass as _gp
        username_display = _gp.getuser() or username_display
    except Exception:
        pass

    icon_list_scroll = Gtk.ScrolledWindow()
    icon_list_scroll.add_css_class("cp-win7-sunken-list")
    icon_list_scroll.set_policy(Gtk.PolicyType.AUTOMATIC, Gtk.PolicyType.NEVER)
    icon_list_scroll.set_min_content_width(392)
    icon_list_scroll.set_min_content_height(124)
    grp_inner.append(icon_list_scroll)

    icon_strip = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=4)
    icon_strip.set_homogeneous(True)
    icon_strip.set_margin_top(6)
    icon_strip.set_margin_bottom(6)
    icon_strip.set_margin_start(6)
    icon_strip.set_margin_end(6)
    icon_strip.set_valign(Gtk.Align.START)
    icon_list_scroll.set_child(icon_strip)

    slot_buttons: dict[str, Gtk.Button] = {}
    slot_icon_boxes: dict[str, Gtk.Box] = {}
    slot_defaults: dict[str, str] = {sk: def_ic for sk, def_ic, _ in DESKTOP_ICON_SLOTS}

    def _refresh_slot_visuals() -> None:
        for sk, def_ic, _lk in DESKTOP_ICON_SLOTS:
            box = slot_icon_boxes.get(sk)
            if box is not None:
                _clear_box(box)
                eff = staged_custom_icons.get(sk) or def_ic
                box.append(_make_desktop_icon_widget(eff, def_ic, size=32))
            btn = slot_buttons.get(sk)
            if btn is not None:
                if state["selected_slot"] == sk:
                    btn.add_css_class("selected")
                else:
                    btn.remove_css_class("selected")

    for sk, def_ic, lbl_key in DESKTOP_ICON_SLOTS:
        tile = Gtk.Button()
        tile.add_css_class("cp-b2-dicons-slot")
        tile.set_cursor_from_name("pointer")
        col = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=4)
        col.set_halign(Gtk.Align.CENTER)
        col.set_valign(Gtk.Align.START)

        ic_holder = Gtk.Box(orientation=Gtk.Orientation.VERTICAL)
        ic_holder.set_halign(Gtk.Align.CENTER)
        col.append(ic_holder)

        slot_txt = t(lbl_key) if lbl_key else username_display
        lbl = Gtk.Label(label=slot_txt)
        lbl.add_css_class("cp-dicons-slot-lbl")
        lbl.set_justify(Gtk.Justification.CENTER)
        lbl.set_ellipsize(Pango.EllipsizeMode.END)
        lbl.set_max_width_chars(10)
        lbl.set_tooltip_text(slot_txt)
        col.append(lbl)

        tile.set_child(col)

        def _on_slot_click(_b: Gtk.Button, slot_key: str = sk) -> None:
            state["selected_slot"] = slot_key
            _refresh_slot_visuals()

        tile.connect("clicked", _on_slot_click)
        icon_strip.append(tile)
        slot_buttons[sk] = tile
        slot_icon_boxes[sk] = ic_holder

    _refresh_slot_visuals()

    # Right-aligned Change Icon(H)... & Restore Default(S) buttons (1:1 Win7 desk.cpl)
    mid_btn_row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
    mid_btn_row.set_halign(Gtk.Align.END)
    btn_change_ic = Gtk.Button(label=t("dicons.btn_change"))
    btn_change_ic.add_css_class("aero7-win7-btn")
    btn_change_ic.add_css_class("cp-b2-compact-btn")
    btn_change_ic.set_sensitive(has_gs)
    mid_btn_row.append(btn_change_ic)

    btn_restore_ic = Gtk.Button(label=t("dicons.btn_restore"))
    btn_restore_ic.add_css_class("aero7-win7-btn")
    btn_restore_ic.add_css_class("cp-b2-compact-btn")
    btn_restore_ic.set_sensitive(has_gs)
    mid_btn_row.append(btn_restore_ic)
    grp_inner.append(mid_btn_row)

    def _on_change_icon(_btn: Gtk.Button) -> None:
        sk = state["selected_slot"]
        def_ic = slot_defaults.get(sk, "computer")
        cur_ic = staged_custom_icons.get(sk) or def_ic

        def _picked(new_val: str) -> None:
            if new_val == def_ic:
                staged_custom_icons.pop(sk, None)
            else:
                staged_custom_icons[sk] = new_val
            _refresh_slot_visuals()
            _mark_dirty()

        _open_change_icon_picker_dialog(dlg, t, cur_ic, def_ic, _picked)

    def _on_restore_default(_btn: Gtk.Button) -> None:
        sk = state["selected_slot"]
        if sk in staged_custom_icons:
            staged_custom_icons.pop(sk, None)
        _refresh_slot_visuals()
        _mark_dirty()

    btn_change_ic.connect("clicked", _on_change_icon)
    btn_restore_ic.connect("clicked", _on_restore_default)

    # Allow themes to change desktop icons checkbox below GroupBox inside white tab sheet
    chk_allow = Gtk.CheckButton(label=t("dicons.allow_theme"))
    chk_allow.set_active(state["allow_theme"])
    chk_allow.set_sensitive(has_gs)

    def _on_allow_toggled(cb: Gtk.CheckButton) -> None:
        state["allow_theme"] = bool(cb.get_active())
        _mark_dirty()

    chk_allow.connect("toggled", _on_allow_toggled)
    tab_sheet.append(chk_allow)

    dlg.present()

Aero7DesktopIconsDialog = _DesktopIconsPropertySheet
