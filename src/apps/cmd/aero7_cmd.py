#!/usr/bin/env python3
"""
Aero7 Command Prompt (`aero7-cmd` / `org.aero7.CommandPrompt`)
Authentic Windows 7 Ultimate `cmd.exe`-style native GTK 4.16 + Vte-3.91 bash terminal
for AlmaLinux 10 (`aero7-dwm` and `GNOME 49` dual-session support).

Features:
  - Genuine Windows 7 Aero Glass chrome (`Aero7AppWindow`, `aero_dwm_v1` frosted glass)
  - Zero tabs, zero modern toolbars: pure `#000000` canvas + classic 17px Win7 silver scrollbar
  - Classic Win7 16-color palette (`#C0C0C0` text on `#000000` black), blinking underline cursor
  - Concise Win7-style first-line startup version header (e.g. `AlmaLinux OS [版本 10.3]`)
  - Real interactive `/bin/bash` PTY via `Vte-3.91` (`vte291-gtk4`)
  - Titlebar `C:\\_` system menu extras (`Edit ▸`, `New Window`, `Defaults`, `Properties`)
  - 4-tab Win7 Command Prompt Properties sheet (Options / Font / Layout / Colors)
  - QuickEdit right-click copy/paste, Shift+Right-Click menu, Win7 Find dialog, file drag-drop
"""

from __future__ import annotations

import os
import re
import subprocess
import sys
from pathlib import Path
from typing import Any, Callable
from urllib.parse import unquote, urlparse

import gi

gi.require_version("Gtk", "4.0")
gi.require_version("Gdk", "4.0")
gi.require_version("Gio", "2.0")

from gi.repository import Gdk, Gio, GLib, Gtk, Pango  # noqa: E402

try:
    gi.require_version("Vte", "3.91")
    from gi.repository import Vte  # noqa: E402
except Exception as _vte_err:  # pragma: no cover - runtime guard on Linux host
    Vte = None  # type: ignore[assignment]
    _VTE_IMPORT_ERROR: Exception | None = _vte_err
else:
    _VTE_IMPORT_ERROR = None

_APP_DIR = Path(__file__).resolve().parent
sys.path.insert(0, str(_APP_DIR))
sys.path.insert(0, str(_APP_DIR.parent))
from common.aero7_window import (  # noqa: E402
    Aero7AppWindow,
    Aero7DialogWindow,
    Aero7PropertySheetDialog,
    BaseI18n,
    Win32MenuPopover,
    load_aero7_gsettings,
)
from cmd_core import (  # noqa: E402
    APP_ICON,
    APP_ID,
    CMD_FONT_FAMILIES,
    CMD_FONT_SIZES,
    DEFAULT_PREFS_PATH,
    STRINGS,
    WIN7_CMD_SWATCHES,
    WIN7_VTE_ANSI_PALETTE,
    CmdLaunchOptions,
    CmdPrefs,
    build_win7_cmd_banner,
    compute_cmd_window_size,
    load_cmd_prefs,
    parse_cmd_cli_args,
    quote_dropped_paths,
    resolve_interactive_shell_argv,
    save_cmd_prefs,
)

CSS_PATH = _APP_DIR / "cmd.css"
PCRE2_CASELESS = 0x00000008


def _load_css_text(provider: Gtk.CssProvider, css: str) -> None:
    if hasattr(provider, "load_from_string"):
        provider.load_from_string(css)
    else:
        provider.load_from_data(css.encode("utf-8"))


def _hex_to_rgb01(hex_color: str) -> tuple[float, float, float]:
    h = hex_color.lstrip("#")
    if len(h) != 6:
        return (0.0, 0.0, 0.0)
    return (int(h[0:2], 16) / 255.0, int(h[2:4], 16) / 255.0, int(h[4:6], 16) / 255.0)


def _hex_to_rgba(hex_color: str) -> Gdk.RGBA:
    rgba = Gdk.RGBA()
    if not rgba.parse(hex_color):
        rgba.parse("#000000")
    return rgba


def _uri_to_local_dir(uri: str | None) -> str | None:
    if not uri:
        return None
    try:
        parsed = urlparse(uri)
        if parsed.scheme == "file" and parsed.path:
            local = unquote(parsed.path)
            if os.path.isdir(local):
                return local
    except Exception:
        pass
    return None


class CmdFindDialog(Aero7DialogWindow):
    """Non-modal Windows 7 Command Prompt Find dialog backed by Vte.Regex search."""

    def __init__(self, parent: "Aero7CmdWindow") -> None:
        self._cmd_win = parent
        i18n = parent.i18n
        super().__init__(
            parent=parent,
            title=i18n.t("find.title"),
            icon_name=APP_ICON,
            width=390,
            height=-1,
            modal=False,
            resizable=False,
            white_client=False,
            extra_css=CSS_PATH,
        )
        self.set_dwm_window_flags(skip_taskbar=True)

        body = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=10)
        body.add_css_class("aero7-cmd-find-body")

        row_find = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
        lbl = Gtk.Label(label=i18n.t("find.label"), xalign=0.0)
        row_find.append(lbl)

        self.entry = Gtk.Entry()
        self.entry.set_hexpand(True)
        self.entry.set_text(parent._last_find_query)
        self.entry.connect("activate", lambda _e: self._do_find())
        row_find.append(self.entry)
        body.append(row_find)

        opts_row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=14)
        self.chk_case = Gtk.CheckButton(label=i18n.t("find.match_case"))
        self.chk_case.set_active(parent._last_find_match_case)
        self.chk_case.set_valign(Gtk.Align.CENTER)
        opts_row.append(self.chk_case)

        dir_outer, dir_inner = Aero7PropertySheetDialog.make_groupbox(i18n.t("find.dir_group"))
        dir_row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=12)
        self.rad_up = Gtk.CheckButton(label=i18n.t("find.up"))
        self.rad_down = Gtk.CheckButton(label=i18n.t("find.down"))
        self.rad_down.set_group(self.rad_up)
        if parent._last_find_up:
            self.rad_up.set_active(True)
        else:
            self.rad_down.set_active(True)
        dir_row.append(self.rad_up)
        dir_row.append(self.rad_down)
        dir_inner.append(dir_row)
        opts_row.append(dir_outer)
        body.append(opts_row)

        self.client_box.append(body)
        self.add_footer_buttons(
            [
                (i18n.t("find.next"), self._do_find, True),
                (i18n.t("find.cancel"), self.close, False),
            ]
        )

    def _do_find(self) -> None:
        query = self.entry.get_text()
        if not query:
            return
        match_case = self.chk_case.get_active()
        search_up = self.rad_up.get_active()
        self._cmd_win.perform_find(query, match_case=match_case, search_up=search_up)


class CmdPropertiesDialog(Aero7PropertySheetDialog):
    """Authentic 4-tab Windows 7 Command Prompt Properties sheet (Options/Font/Layout/Colors)."""

    def __init__(
        self,
        parent: "Aero7CmdWindow",
        prefs: CmdPrefs,
        *,
        is_defaults: bool = False,
        on_applied: Callable[[CmdPrefs, bool], None] | None = None,
    ) -> None:
        self._cmd_win = parent
        self._i18n = parent.i18n
        self._is_defaults = is_defaults
        self._on_applied = on_applied
        self._draft = CmdPrefs(**prefs.normalized().__dict__)
        self._building = True
        self._swatch_buttons: list[Gtk.Button] = []
        self._display = Gdk.Display.get_default()
        self._dynamic_css_provider = Gtk.CssProvider()
        if self._display is not None:
            Gtk.StyleContext.add_provider_for_display(
                self._display,
                self._dynamic_css_provider,
                Gtk.STYLE_PROVIDER_PRIORITY_APPLICATION + 35,
            )
        self._preview_labels: list[Gtk.Label] = []
        self._preview_boxes: list[Gtk.Box] = []

        title = self._i18n.t("props.defaults_title" if is_defaults else "props.title")
        super().__init__(
            parent=parent,
            title=title,
            icon_name=APP_ICON,
            width=468,
            height=448,
            modal=True,
            resizable=False,
            extra_css=CSS_PATH,
        )
        self.set_dwm_window_flags(skip_taskbar=True)
        self.connect("destroy", self._on_props_destroy)

        self.add_tab(self._i18n.t("props.tab_options"), self._build_options_tab())
        self.add_tab(self._i18n.t("props.tab_font"), self._build_font_tab())
        self.add_tab(self._i18n.t("props.tab_layout"), self._build_layout_tab())
        self.add_tab(self._i18n.t("props.tab_colors"), self._build_colors_tab())

        self._building = False
        self._sync_swatch_highlight()
        self._refresh_previews()
        self.set_dirty(False)

    def _mark_dirty(self) -> None:
        if not self._building:
            self.set_dirty(True)
            self._refresh_previews()

    def _build_options_tab(self) -> Gtk.Widget:
        i18n = self._i18n
        page = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=10)
        page.add_css_class("aero7-cmd-props-page")

        cur_outer, cur_inner = self.make_groupbox(i18n.t("props.cursor_group"))
        self.rad_cur_small = Gtk.CheckButton(label=i18n.t("props.cursor_small"))
        self.rad_cur_med = Gtk.CheckButton(label=i18n.t("props.cursor_medium"))
        self.rad_cur_large = Gtk.CheckButton(label=i18n.t("props.cursor_large"))
        self.rad_cur_med.set_group(self.rad_cur_small)
        self.rad_cur_large.set_group(self.rad_cur_small)

        if self._draft.cursor_shape == "ibeam":
            self.rad_cur_med.set_active(True)
        elif self._draft.cursor_shape == "block":
            self.rad_cur_large.set_active(True)
        else:
            self.rad_cur_small.set_active(True)

        def _on_cursor_toggled(_btn: Gtk.CheckButton, shape: str) -> None:
            if _btn.get_active():
                self._draft.cursor_shape = shape
                self._mark_dirty()

        self.rad_cur_small.connect("toggled", _on_cursor_toggled, "underline")
        self.rad_cur_med.connect("toggled", _on_cursor_toggled, "ibeam")
        self.rad_cur_large.connect("toggled", _on_cursor_toggled, "block")

        cur_inner.append(self.rad_cur_small)
        cur_inner.append(self.rad_cur_med)
        cur_inner.append(self.rad_cur_large)
        page.append(cur_outer)

        edit_outer, edit_inner = self.make_groupbox(i18n.t("props.edit_group"))

        self.chk_quick_edit = Gtk.CheckButton(label=i18n.t("props.quick_edit"))
        self.chk_quick_edit.set_active(self._draft.quick_edit)
        self.chk_quick_edit.connect("toggled", self._on_bool_opt, "quick_edit")
        edit_inner.append(self.chk_quick_edit)

        self.chk_blink = Gtk.CheckButton(label=i18n.t("props.cursor_blink"))
        self.chk_blink.set_active(self._draft.cursor_blink)
        self.chk_blink.connect("toggled", self._on_bool_opt, "cursor_blink")
        edit_inner.append(self.chk_blink)

        self.chk_bell = Gtk.CheckButton(label=i18n.t("props.audible_bell"))
        self.chk_bell.set_active(self._draft.audible_bell)
        self.chk_bell.connect("toggled", self._on_bool_opt, "audible_bell")
        edit_inner.append(self.chk_bell)

        self.chk_banner = Gtk.CheckButton(label=i18n.t("props.show_banner"))
        self.chk_banner.set_active(self._draft.show_banner)
        self.chk_banner.connect("toggled", self._on_bool_opt, "show_banner")
        edit_inner.append(self.chk_banner)

        page.append(edit_outer)
        return page

    def _on_bool_opt(self, btn: Gtk.CheckButton, field_name: str) -> None:
        setattr(self._draft, field_name, bool(btn.get_active()))
        self._mark_dirty()

    def _build_font_tab(self) -> Gtk.Widget:
        i18n = self._i18n
        page = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=10)
        page.add_css_class("aero7-cmd-props-page")

        cols = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=12)

        # Left: Size list
        col_sz = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=4)
        col_sz.append(Gtk.Label(label=i18n.t("props.font_size"), xalign=0.0))
        sz_scroll = Gtk.ScrolledWindow()
        sz_scroll.add_css_class("aero7-cmd-list-frame")
        sz_scroll.set_size_request(86, 146)
        sz_scroll.set_policy(Gtk.PolicyType.NEVER, Gtk.PolicyType.AUTOMATIC)
        self.size_list = Gtk.ListBox()
        self.size_list.set_selection_mode(Gtk.SelectionMode.SINGLE)
        sizes = list(CMD_FONT_SIZES)
        if self._draft.font_size not in sizes:
            sizes.append(self._draft.font_size)
            sizes.sort()
        selected_sz_row = None
        for sz in sizes:
            row = Gtk.ListBoxRow()
            row._cmd_value = sz  # type: ignore[attr-defined]
            lbl = Gtk.Label(label=str(sz), xalign=0.0)
            lbl.set_margin_start(6)
            lbl.set_margin_top(2)
            lbl.set_margin_bottom(2)
            row.set_child(lbl)
            self.size_list.append(row)
            if sz == self._draft.font_size:
                selected_sz_row = row
        if selected_sz_row is not None:
            self.size_list.select_row(selected_sz_row)
        self.size_list.connect("row-selected", self._on_size_selected)
        sz_scroll.set_child(self.size_list)
        col_sz.append(sz_scroll)
        cols.append(col_sz)

        # Right: Font family list + Bold checkbox
        col_fam = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=4)
        col_fam.set_hexpand(True)
        col_fam.append(Gtk.Label(label=i18n.t("props.font_family"), xalign=0.0))
        fam_scroll = Gtk.ScrolledWindow()
        fam_scroll.add_css_class("aero7-cmd-list-frame")
        fam_scroll.set_size_request(220, 146)
        fam_scroll.set_hexpand(True)
        fam_scroll.set_policy(Gtk.PolicyType.AUTOMATIC, Gtk.PolicyType.AUTOMATIC)
        self.font_list = Gtk.ListBox()
        self.font_list.set_selection_mode(Gtk.SelectionMode.SINGLE)
        families = list(CMD_FONT_FAMILIES)
        if self._draft.font_family not in families:
            families.insert(0, self._draft.font_family)
        selected_fam_row = None
        for fam in families:
            row = Gtk.ListBoxRow()
            row._cmd_value = fam  # type: ignore[attr-defined]
            lbl = Gtk.Label(label=fam, xalign=0.0)
            lbl.set_margin_start(6)
            lbl.set_margin_top(2)
            lbl.set_margin_bottom(2)
            row.set_child(lbl)
            self.font_list.append(row)
            if fam == self._draft.font_family:
                selected_fam_row = row
        if selected_fam_row is not None:
            self.font_list.select_row(selected_fam_row)
        self.font_list.connect("row-selected", self._on_family_selected)
        fam_scroll.set_child(self.font_list)
        col_fam.append(fam_scroll)

        self.chk_bold = Gtk.CheckButton(label=i18n.t("props.font_bold"))
        self.chk_bold.set_active(self._draft.font_bold)
        self.chk_bold.connect("toggled", self._on_bool_opt, "font_bold")
        col_fam.append(self.chk_bold)
        cols.append(col_fam)

        page.append(cols)

        prev_outer, prev_inner = self.make_groupbox(i18n.t("props.font_preview"))
        pbox, plbl = self._make_preview_widget()
        prev_inner.append(pbox)
        self._preview_boxes.append(pbox)
        self._preview_labels.append(plbl)
        page.append(prev_outer)
        return page

    def _on_size_selected(self, _lb: Gtk.ListBox, row: Gtk.ListBoxRow | None) -> None:
        if row is None:
            return
        val = getattr(row, "_cmd_value", None)
        if isinstance(val, int):
            self._draft.font_size = val
            self._mark_dirty()

    def _on_family_selected(self, _lb: Gtk.ListBox, row: Gtk.ListBoxRow | None) -> None:
        if row is None:
            return
        val = getattr(row, "_cmd_value", None)
        if isinstance(val, str) and val:
            self._draft.font_family = val
            self._mark_dirty()

    def _build_layout_tab(self) -> Gtk.Widget:
        i18n = self._i18n
        page = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=10)
        page.add_css_class("aero7-cmd-props-page")

        buf_outer, buf_inner = self.make_groupbox(i18n.t("props.layout_buf_group"))
        buf_grid = Gtk.Grid(column_spacing=12, row_spacing=6)
        buf_grid.attach(Gtk.Label(label=i18n.t("props.layout_scrollback"), xalign=0.0), 0, 0, 1, 1)
        self.spin_scrollback = Gtk.SpinButton.new_with_range(200, 100000, 500)
        self.spin_scrollback.set_value(self._draft.scrollback_lines)
        self.spin_scrollback.connect("value-changed", self._on_spin_opt, "scrollback_lines")
        buf_grid.attach(self.spin_scrollback, 1, 0, 1, 1)
        buf_inner.append(buf_grid)
        page.append(buf_outer)

        win_outer, win_inner = self.make_groupbox(i18n.t("props.layout_win_group"))
        win_grid = Gtk.Grid(column_spacing=12, row_spacing=8)
        win_grid.attach(Gtk.Label(label=i18n.t("props.layout_cols"), xalign=0.0), 0, 0, 1, 1)
        self.spin_cols = Gtk.SpinButton.new_with_range(40, 220, 1)
        self.spin_cols.set_value(self._draft.cols)
        self.spin_cols.connect("value-changed", self._on_spin_opt, "cols")
        win_grid.attach(self.spin_cols, 1, 0, 1, 1)

        win_grid.attach(Gtk.Label(label=i18n.t("props.layout_rows"), xalign=0.0), 0, 1, 1, 1)
        self.spin_rows = Gtk.SpinButton.new_with_range(12, 80, 1)
        self.spin_rows.set_value(self._draft.rows)
        self.spin_rows.connect("value-changed", self._on_spin_opt, "rows")
        win_grid.attach(self.spin_rows, 1, 1, 1, 1)
        win_inner.append(win_grid)
        page.append(win_outer)
        return page

    def _on_spin_opt(self, spin: Gtk.SpinButton, field_name: str) -> None:
        setattr(self._draft, field_name, int(spin.get_value()))
        self._mark_dirty()

    def _build_colors_tab(self) -> Gtk.Widget:
        i18n = self._i18n
        page = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=10)
        page.add_css_class("aero7-cmd-props-page")

        target_outer, target_inner = self.make_groupbox(i18n.t("props.colors_target_group"))
        trow = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=16)
        self.rad_color_fg = Gtk.CheckButton(label=i18n.t("props.colors_fg"))
        self.rad_color_bg = Gtk.CheckButton(label=i18n.t("props.colors_bg"))
        self.rad_color_bg.set_group(self.rad_color_fg)
        self.rad_color_fg.set_active(True)
        self.rad_color_fg.connect("toggled", lambda _b: self._sync_swatch_highlight())
        self.rad_color_bg.connect("toggled", lambda _b: self._sync_swatch_highlight())
        trow.append(self.rad_color_fg)
        trow.append(self.rad_color_bg)

        btn_reset = Gtk.Button(label=i18n.t("props.colors_reset"))
        btn_reset.add_css_class("aero7-win7-btn")
        btn_reset.set_halign(Gtk.Align.END)
        btn_reset.set_hexpand(True)
        btn_reset.connect("clicked", self._on_reset_colors)
        trow.append(btn_reset)
        target_inner.append(trow)
        page.append(target_outer)

        pal_outer, pal_inner = self.make_groupbox(i18n.t("props.colors_palette_group"))
        swatch_row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=0)
        swatch_row.add_css_class("aero7-cmd-swatch-row")
        swatch_row.set_halign(Gtk.Align.START)
        for idx, (hex_col, color_name) in enumerate(WIN7_CMD_SWATCHES):
            btn = Gtk.Button()
            btn.add_css_class("aero7-cmd-swatch")
            btn.set_tooltip_text(f"{color_name} ({hex_col})")
            swatch_area = Gtk.DrawingArea()
            swatch_area.set_content_width(20)
            swatch_area.set_content_height(20)
            rgb = _hex_to_rgb01(hex_col)

            def _draw_swatch(_area: Gtk.DrawingArea, cr: Any, w: int, h: int, c: tuple[float, float, float] = rgb) -> None:
                cr.set_source_rgb(c[0], c[1], c[2])
                cr.rectangle(0, 0, w, h)
                cr.fill()

            swatch_area.set_draw_func(_draw_swatch)
            btn.set_child(swatch_area)
            btn.connect("clicked", self._on_swatch_clicked, idx)
            self._swatch_buttons.append(btn)
            swatch_row.append(btn)
        pal_inner.append(swatch_row)
        page.append(pal_outer)

        prev_outer, prev_inner = self.make_groupbox(i18n.t("props.colors_preview"))
        pbox, plbl = self._make_preview_widget()
        prev_inner.append(pbox)
        self._preview_boxes.append(pbox)
        self._preview_labels.append(plbl)
        page.append(prev_outer)
        return page

    def _on_props_destroy(self, _w: Gtk.Widget) -> None:
        if self._display is not None:
            try:
                Gtk.StyleContext.remove_provider_for_display(self._display, self._dynamic_css_provider)
            except Exception:
                pass

    def _make_preview_widget(self) -> tuple[Gtk.Box, Gtk.Label]:
        box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=0)
        box.add_css_class("aero7-cmd-preview-box")
        box.set_hexpand(True)
        lbl = Gtk.Label(label=self._i18n.t("props.preview_sample"), xalign=0.0, yalign=0.0)
        lbl.set_wrap(True)
        box.append(lbl)
        return box, lbl

    def _sync_swatch_highlight(self) -> None:
        active_idx = self._draft.fg_index if self.rad_color_fg.get_active() else self._draft.bg_index
        for idx, btn in enumerate(self._swatch_buttons):
            if idx == active_idx:
                btn.add_css_class("active")
            else:
                btn.remove_css_class("active")

    def _on_swatch_clicked(self, _btn: Gtk.Button, idx: int) -> None:
        if self.rad_color_fg.get_active():
            self._draft.fg_index = idx
        else:
            self._draft.bg_index = idx
        self._sync_swatch_highlight()
        self._mark_dirty()

    def _on_reset_colors(self, _btn: Gtk.Button) -> None:
        self._draft.fg_index = 7
        self._draft.bg_index = 0
        self._sync_swatch_highlight()
        self._mark_dirty()

    def _refresh_previews(self) -> None:
        clean = self._draft.normalized()
        weight = "700" if clean.font_bold else "400"
        fam_escaped = clean.font_family.replace('"', '\\"')
        css = (
            f".aero7-cmd-preview-box {{ background-color: {clean.bg_hex}; }}\n"
            f".aero7-cmd-preview-box label {{ color: {clean.fg_hex}; "
            f'font-family: "{fam_escaped}", monospace; font-size: {clean.font_size}pt; font-weight: {weight}; }}\n'
        )
        _load_css_text(self._dynamic_css_provider, css)

    def on_apply_changes(self) -> bool:
        clean = self._draft.normalized()
        save_cmd_prefs(clean, DEFAULT_PREFS_PATH)
        if self._on_applied is not None:
            self._on_applied(clean, self._is_defaults)
        return True


class Aero7CmdWindow(Aero7AppWindow):
    """Authentic Windows 7 Ultimate Command Prompt (`cmd.exe`) window running real `/bin/bash`."""

    def __init__(self, app: Gtk.Application, launch_opts: CmdLaunchOptions) -> None:
        self.i18n = BaseI18n(STRINGS, load_aero7_gsettings())
        self._launch_opts = launch_opts
        self.prefs = load_cmd_prefs(DEFAULT_PREFS_PATH)
        self._is_root = hasattr(os, "geteuid") and os.geteuid() == 0
        self._font_scale = 1.0
        self._last_find_query = ""
        self._last_find_match_case = False
        self._last_find_up = True
        self._find_dialog: CmdFindDialog | None = None
        self._props_dialog: CmdPropertiesDialog | None = None
        self._ctx_menu: Win32MenuPopover | None = None

        init_w, init_h = compute_cmd_window_size(self.prefs)
        super().__init__(
            app=app,
            title=self._base_title(),
            icon_name=APP_ICON,
            width=init_w,
            height=init_h,
            white_client=False,
            extra_css=CSS_PATH,
            window_css_class="aero7-cmd-window",
        )

        # Keep language live-synced with Aero7 Glass GSettings
        self.connect_gsettings_signal("changed::theme-language", self._on_language_changed)

        # Pure black client canvas + classic 17px Win7 vertical scrollbar (zero tabs/toolbars)
        self.cmd_host = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=0)
        self.cmd_host.add_css_class("aero7-cmd-host")
        self.cmd_host.set_hexpand(True)
        self.cmd_host.set_vexpand(True)
        self.client_box.append(self.cmd_host)

        self._display = Gdk.Display.get_default()
        self._bg_css_provider = Gtk.CssProvider()
        if self._display is not None:
            Gtk.StyleContext.add_provider_for_display(
                self._display,
                self._bg_css_provider,
                Gtk.STYLE_PROVIDER_PRIORITY_APPLICATION + 40,
            )
        self.connect("destroy", self._on_cmd_destroy)

        if Vte is None:  # pragma: no cover
            err_lbl = Gtk.Label(label=f"{self.i18n.t('err.vte_missing')}\n{_VTE_IMPORT_ERROR}")
            err_lbl.set_margin_top(24)
            err_lbl.set_margin_start(16)
            err_lbl.set_wrap(True)
            self.cmd_host.append(err_lbl)
            self.vte = None
            return

        self.vte = Vte.Terminal()
        self.vte.add_css_class("aero7-cmd-vte")
        self.vte.set_hexpand(True)
        self.vte.set_vexpand(True)
        self.vte.set_clear_background(True)
        self.vte.set_bold_is_bright(True)
        self.vte.set_allow_hyperlink(True)
        self.vte.set_mouse_autohide(False)
        self.vte.set_size(self.prefs.cols, self.prefs.rows)

        self.scrollbar = Gtk.Scrollbar.new(Gtk.Orientation.VERTICAL, self.vte.get_vadjustment())
        self.scrollbar.add_css_class("aero7-cmd-scrollbar")
        self.scrollbar.set_vexpand(True)

        self.cmd_host.append(self.vte)
        self.cmd_host.append(self.scrollbar)

        self.apply_prefs(self.prefs, resize_window=False)
        self._setup_vte_signals()
        self._setup_keyboard_shortcuts()
        self._setup_mouse_interactions()
        self._setup_drag_drop()

        # Feed concise Win7-style first-line header directly into VTE buffer before bash spawns
        if self.prefs.show_banner and not self._launch_opts.no_banner:
            banner = build_win7_cmd_banner(self.i18n.lang)
            self.vte.feed((banner + "\r\n\r\n").encode("utf-8"))

        self._spawn_shell()
        self.connect("map", lambda _w: self.vte.grab_focus() if self.vte is not None else None)

    def _base_title(self) -> str:
        if self._launch_opts.title:
            return self._launch_opts.title
        return self.i18n.t("app.title_admin" if self._is_root else "app.title")

    def _on_language_changed(self, *_args: Any) -> None:
        self.i18n.refresh()
        self._update_dynamic_title()

    def _update_dynamic_title(self) -> None:
        if self._launch_opts.title:
            self.set_aero_title(self._launch_opts.title)
            return
        sub = ""
        if self.vte is not None:
            try:
                termprop_title = getattr(Vte, "TERMPROP_XTERM_TITLE", None) if Vte is not None else None
                if termprop_title and hasattr(self.vte, "get_termprop_string"):
                    sub = (self.vte.get_termprop_string(termprop_title) or "").strip()
                if not sub:
                    sub = (self.vte.get_property("window-title") or "").strip()
            except Exception:
                sub = ""
        base = self._base_title()
        if not sub or sub == base:
            self.set_aero_title(base)
        elif self._is_root:
            self.set_aero_title(f"{base} - {sub}")
        else:
            self.set_aero_title(self.i18n.t("app.title_with_sub", sub=sub))

    def _on_cmd_destroy(self, _w: Gtk.Widget) -> None:
        if self._display is not None:
            try:
                Gtk.StyleContext.remove_provider_for_display(self._display, self._bg_css_provider)
            except Exception:
                pass

    def apply_prefs(self, prefs: CmdPrefs, *, resize_window: bool = False) -> None:
        self.prefs = prefs.normalized()
        if self.vte is None:
            return

        fg = _hex_to_rgba(self.prefs.fg_hex)
        bg = _hex_to_rgba(self.prefs.bg_hex)
        palette = [_hex_to_rgba(c) for c in WIN7_VTE_ANSI_PALETTE]
        self.vte.set_colors(fg, bg, palette)

        _load_css_text(
            self._bg_css_provider,
            f"window.aero7-cmd-window .aero7-app-client, .aero7-cmd-host {{ background-color: {self.prefs.bg_hex}; }}\n",
        )

        font_desc = Pango.FontDescription.from_string(self.prefs.pango_font_string())
        self.vte.set_font(font_desc)
        self.vte.set_font_scale(self._font_scale)

        shape_map = {
            "underline": Vte.CursorShape.UNDERLINE,
            "ibeam": Vte.CursorShape.IBEAM,
            "block": Vte.CursorShape.BLOCK,
        }
        self.vte.set_cursor_shape(shape_map.get(self.prefs.cursor_shape, Vte.CursorShape.UNDERLINE))
        self.vte.set_cursor_blink_mode(
            Vte.CursorBlinkMode.ON if self.prefs.cursor_blink else Vte.CursorBlinkMode.OFF
        )
        self.vte.set_scrollback_lines(self.prefs.scrollback_lines)
        self.vte.set_audible_bell(self.prefs.audible_bell)

        if resize_window:
            w, h = compute_cmd_window_size(self.prefs)
            self.set_default_size(w, h)

    def _spawn_shell(self) -> None:
        if self.vte is None:
            return
        cwd = self._launch_opts.cwd
        if not cwd or not os.path.isdir(cwd):
            cwd = os.path.expanduser("~")
        argv = resolve_interactive_shell_argv(self._launch_opts)

        env = os.environ.copy()
        env["TERM"] = "xterm-256color"
        env["COLORTERM"] = "truecolor"
        env["AERO7_CMD"] = "1"
        envv = [f"{k}={v}" for k, v in env.items()]

        def _on_spawned(_term: Any, pid: int, err: GLib.Error | None, *_extra: Any) -> None:
            if err is not None or pid <= 0:
                msg = f"\r\n[aero7-cmd] Failed to start {argv[0]}: {err}\r\n"
                if self.vte is not None:
                    self.vte.feed(msg.encode("utf-8"))

        self.vte.spawn_async(
            Vte.PtyFlags.DEFAULT,
            cwd,
            argv,
            envv,
            GLib.SpawnFlags.DEFAULT,
            None,
            None,
            -1,
            None,
            _on_spawned,
        )

    def _setup_vte_signals(self) -> None:
        assert self.vte is not None
        self.vte.connect("child-exited", lambda _t, _status: self.close())
        self.vte.connect("window-title-changed", lambda _t: self._update_dynamic_title())

    def _setup_keyboard_shortcuts(self) -> None:
        ctrl = Gtk.EventControllerKey()
        if hasattr(Gtk, "PropagationPhase"):
            ctrl.set_propagation_phase(Gtk.PropagationPhase.CAPTURE)
        ctrl.connect("key-pressed", self._on_key_pressed)
        self.add_controller(ctrl)

    def _on_key_pressed(
        self,
        _ctrl: Gtk.EventControllerKey,
        keyval: int,
        _keycode: int,
        state: Gdk.ModifierType,
    ) -> bool:
        if self.vte is None:
            return False
        st = int(state)
        ctrl_on = bool(st & int(Gdk.ModifierType.CONTROL_MASK))
        shift_on = bool(st & int(Gdk.ModifierType.SHIFT_MASK))
        alt_on = bool(st & int(Gdk.ModifierType.ALT_MASK))

        if alt_on:
            return False

        # Classic Win32 console copy/paste shortcuts: Ctrl+Insert / Shift+Insert
        if keyval == Gdk.KEY_Insert and ctrl_on and not shift_on:
            self.action_copy()
            return True
        if keyval == Gdk.KEY_Insert and shift_on and not ctrl_on:
            self.action_paste()
            return True

        if ctrl_on and shift_on:
            if keyval in (Gdk.KEY_C, Gdk.KEY_c):
                self.action_copy()
                return True
            if keyval in (Gdk.KEY_V, Gdk.KEY_v):
                self.action_paste()
                return True
            if keyval in (Gdk.KEY_A, Gdk.KEY_a):
                self.action_select_all()
                return True
            if keyval in (Gdk.KEY_F, Gdk.KEY_f):
                self.action_open_find()
                return True
            if keyval in (Gdk.KEY_N, Gdk.KEY_n):
                self.action_new_window()
                return True

        if ctrl_on and not shift_on:
            if keyval in (Gdk.KEY_plus, Gdk.KEY_equal, Gdk.KEY_KP_Add):
                self._adjust_zoom(0.1)
                return True
            if keyval in (Gdk.KEY_minus, Gdk.KEY_KP_Subtract):
                self._adjust_zoom(-0.1)
                return True
            if keyval in (Gdk.KEY_0, Gdk.KEY_KP_0):
                self._set_zoom(1.0)
                return True

        return False

    def _setup_mouse_interactions(self) -> None:
        assert self.vte is not None
        rclick = Gtk.GestureClick()
        rclick.set_button(3)
        if hasattr(Gtk, "PropagationPhase"):
            rclick.set_propagation_phase(Gtk.PropagationPhase.CAPTURE)
        rclick.connect("pressed", self._on_vte_right_click)
        self.vte.add_controller(rclick)

    def _on_vte_right_click(self, gesture: Gtk.GestureClick, _n_press: int, x: float, y: float) -> None:
        if self.vte is None:
            return
        state = gesture.get_current_event_state()
        shift_held = bool(int(state) & int(Gdk.ModifierType.SHIFT_MASK))
        if self.prefs.quick_edit and not shift_held:
            if self.vte.get_has_selection():
                self.action_copy()
                self.vte.unselect_all()
            else:
                self.action_paste()
            gesture.set_state(Gtk.EventSequenceState.CLAIMED)
            return

        gesture.set_state(Gtk.EventSequenceState.CLAIMED)
        self._open_context_menu(x, y)

    def _open_context_menu(self, x: float, y: float) -> None:
        if self.vte is None:
            return
        if self._ctx_menu is not None:
            try:
                self._ctx_menu.popdown()
                if self._ctx_menu.get_parent() is not None:
                    self._ctx_menu.unparent()
            except Exception:
                pass
            self._ctx_menu = None

        pop = Win32MenuPopover(self.vte, min_width=188)
        self._populate_edit_items(pop)
        pop.add_separator()
        pop.add_item(self.i18n.t("menu.new_window"), self.action_new_window, shortcut="Ctrl+Shift+N")
        pop.add_item(self.i18n.t("menu.properties"), lambda: self.action_open_properties(False))

        self._ctx_menu = pop

        def _on_closed(_p: Gtk.Popover) -> None:
            if self._ctx_menu is pop:
                self._ctx_menu = None
            try:
                if pop.get_parent() is not None:
                    pop.unparent()
            except Exception:
                pass

        pop.connect("closed", _on_closed)
        pop.popup_at(x, y)

    def _populate_edit_items(self, pop: Win32MenuPopover) -> None:
        has_sel = bool(self.vte is not None and self.vte.get_has_selection())
        pop.add_item(
            self.i18n.t("menu.copy"),
            self.action_copy,
            shortcut="Ctrl+Shift+C",
            sensitive=has_sel,
        )
        pop.add_item(self.i18n.t("menu.paste"), self.action_paste, shortcut="Ctrl+Shift+V")
        pop.add_item(self.i18n.t("menu.select_all"), self.action_select_all, shortcut="Ctrl+Shift+A")
        pop.add_separator()
        pop.add_item(self.i18n.t("menu.find"), self.action_open_find, shortcut="Ctrl+Shift+F")
        pop.add_item(self.i18n.t("menu.clear"), self.action_clear, shortcut="Ctrl+L")

    def populate_system_menu_extras(self, pop: Win32MenuPopover) -> None:
        """Append authentic Windows 7 Command Prompt entries to the titlebar C:\\_ system menu."""
        pop.add_separator()
        pop.add_submenu(self.i18n.t("menu.edit"), self._populate_edit_items)
        pop.add_item(self.i18n.t("menu.new_window"), self.action_new_window, shortcut="Ctrl+Shift+N")
        pop.add_separator()
        pop.add_item(self.i18n.t("menu.defaults"), lambda: self.action_open_properties(True))
        pop.add_item(self.i18n.t("menu.properties"), lambda: self.action_open_properties(False))

    def _setup_drag_drop(self) -> None:
        assert self.vte is not None
        drop = Gtk.DropTarget.new(Gdk.FileList, Gdk.DragAction.COPY)
        drop.connect("drop", self._on_drop_files)
        self.vte.add_controller(drop)

    def _on_drop_files(self, _target: Gtk.DropTarget, value: Any, _x: float, _y: float) -> bool:
        if self.vte is None or not isinstance(value, Gdk.FileList):
            return False
        paths: list[str] = []
        for gfile in value.get_files():
            p = gfile.get_path()
            if p:
                paths.append(p)
        payload = quote_dropped_paths(paths)
        if not payload:
            return False
        self.vte.feed_child(payload.encode("utf-8"))
        self.vte.grab_focus()
        return True

    def _adjust_zoom(self, delta: float) -> None:
        self._set_zoom(self._font_scale + delta)

    def _set_zoom(self, scale: float) -> None:
        if self.vte is None:
            return
        self._font_scale = max(0.5, min(2.5, round(scale, 2)))
        self.vte.set_font_scale(self._font_scale)

    def action_copy(self) -> None:
        if self.vte is not None and self.vte.get_has_selection():
            self.vte.copy_clipboard_format(Vte.Format.TEXT)

    def action_paste(self) -> None:
        if self.vte is not None:
            self.vte.paste_clipboard()
            self.vte.grab_focus()

    def action_select_all(self) -> None:
        if self.vte is not None:
            self.vte.select_all()

    def action_clear(self) -> None:
        if self.vte is not None:
            self.vte.reset(True, True)
            self.vte.feed_child(b"\x0c")
            self.vte.grab_focus()

    def action_new_window(self) -> None:
        cwd = None
        if self.vte is not None:
            cwd = _uri_to_local_dir(self.vte.get_current_directory_uri())
        if not cwd:
            cwd = self._launch_opts.cwd or os.path.expanduser("~")
        cmd = [sys.executable, str(Path(__file__).resolve()), "--cwd", cwd]
        try:
            subprocess.Popen(cmd, start_new_session=True)
        except Exception:
            pass

    def action_open_find(self) -> None:
        if self.vte is None:
            return
        if self._find_dialog is not None:
            try:
                self._find_dialog.present()
                self._find_dialog.entry.grab_focus()
                return
            except Exception:
                self._find_dialog = None
        dlg = CmdFindDialog(self)
        dlg.connect("destroy", lambda _d: setattr(self, "_find_dialog", None))
        self._find_dialog = dlg
        dlg.present()
        dlg.entry.grab_focus()

    def perform_find(self, query: str, *, match_case: bool = False, search_up: bool = True) -> bool:
        if self.vte is None or Vte is None or not query:
            return False
        self._last_find_query = query
        self._last_find_match_case = match_case
        self._last_find_up = search_up
        flags = int(Vte.REGEX_FLAGS_DEFAULT) | (0 if match_case else PCRE2_CASELESS)
        try:
            regex = Vte.Regex.new_for_search(re.escape(query), -1, flags)
            self.vte.search_set_regex(regex, 0)
            if hasattr(self.vte, "search_set_wrap_around"):
                self.vte.search_set_wrap_around(True)
            if search_up:
                return bool(self.vte.search_find_previous())
            return bool(self.vte.search_find_next())
        except Exception:
            return False

    def action_open_properties(self, is_defaults: bool = False) -> None:
        if self._props_dialog is not None:
            try:
                self._props_dialog.present()
                return
            except Exception:
                self._props_dialog = None

        def _on_applied(new_prefs: CmdPrefs, defaults_only: bool) -> None:
            size_changed = (new_prefs.cols != self.prefs.cols) or (new_prefs.rows != self.prefs.rows)
            if not defaults_only:
                self.apply_prefs(new_prefs, resize_window=size_changed)
            else:
                self.prefs = new_prefs

        dlg = CmdPropertiesDialog(self, self.prefs, is_defaults=is_defaults, on_applied=_on_applied)
        dlg.connect("destroy", lambda _d: setattr(self, "_props_dialog", None))
        self._props_dialog = dlg
        dlg.present()


class Aero7CmdApp(Gtk.Application):
    def __init__(self, launch_opts: CmdLaunchOptions) -> None:
        super().__init__(
            application_id=APP_ID,
            flags=Gio.ApplicationFlags.NON_UNIQUE,
        )
        self._launch_opts = launch_opts

    def do_activate(self) -> None:
        win = Aero7CmdWindow(self, self._launch_opts)
        win.present()


def main(argv: list[str] | None = None) -> int:
    raw_args = sys.argv[1:] if argv is None else list(argv)
    opts = parse_cmd_cli_args(raw_args)
    app = Aero7CmdApp(opts)
    return int(app.run([sys.argv[0]]))


if __name__ == "__main__":
    raise SystemExit(main())
