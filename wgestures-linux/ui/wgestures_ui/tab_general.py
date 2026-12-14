"""Tab 3 (General): Compact 2-column light-flat settings, 4 flat color swatches, pause hotkey & live i18n."""

from __future__ import annotations

from typing import Any

import gi

gi.require_version("Gtk", "4.0")
gi.require_version("Gdk", "4.0")
from gi.repository import Gdk, Gio, GLib, Gtk

from .command_views import ShortcutRecordButton
from .config_store import (
    DEFAULT_VIEW_COLORS,
    TRIGGER_MIDDLE,
    TRIGGER_RIGHT,
    TRIGGER_SUPER,
    TRIGGER_X1,
    TRIGGER_X2,
    ConfigStore,
)
from .dbus_client import WGesturesDBusClient
from .i18n import set_language, t


def _hex_to_rgba(hex_str: str) -> Gdk.RGBA:
    rgba = Gdk.RGBA()
    if not rgba.parse(hex_str or "#27D9F8"):
        rgba.parse("#27D9F8")
    return rgba


def _rgba_to_hex(rgba: Gdk.RGBA) -> str:
    r = max(0, min(255, round(rgba.red * 255)))
    g = max(0, min(255, round(rgba.green * 255)))
    b = max(0, min(255, round(rgba.blue * 255)))
    return f"#{r:02X}{g:02X}{b:02X}"


class _FlatColorPicker(Gtk.Box):
    """Crisp flat color swatch button using GTK 4.16 Gtk.ColorDialog (zero deprecated ColorButton)."""

    def __init__(self, on_color_changed: Any) -> None:
        super().__init__(orientation=Gtk.Orientation.HORIZONTAL, spacing=6)
        self._on_changed = on_color_changed
        self._hex = "#27D9F8"

        self._swatch = Gtk.DrawingArea()
        self._swatch.set_content_width(38)
        self._swatch.set_content_height(16)
        self._swatch.set_draw_func(self._draw_swatch)

        self._btn = Gtk.Button()
        self._btn.add_css_class("wg-swatch-btn")
        self._btn.set_child(self._swatch)
        self._btn.connect("clicked", self._on_clicked)

        self._hex_lbl = Gtk.Label(label=self._hex, xalign=0.0)
        self._hex_lbl.add_css_class("wg-muted")

        self.append(self._btn)
        self.append(self._hex_lbl)

    def set_hex(self, hex_color: str) -> None:
        rgba = _hex_to_rgba(hex_color)
        self._hex = _rgba_to_hex(rgba)
        self._hex_lbl.set_text(self._hex)
        self._swatch.queue_draw()

    def get_hex(self) -> str:
        return self._hex

    def _draw_swatch(self, _area: Gtk.DrawingArea, cr: Any, w: int, h: int) -> None:
        rgba = _hex_to_rgba(self._hex)
        cr.set_source_rgb(rgba.red, rgba.green, rgba.blue)
        cr.rectangle(0, 0, w, h)
        cr.fill()

    def _on_clicked(self, _btn: Gtk.Button) -> None:
        dialog = Gtk.ColorDialog(title=t("general.pick_color_title"), with_alpha=False)
        root = self.get_root()
        win = root if isinstance(root, Gtk.Window) else None
        dialog.choose_rgba(win, _hex_to_rgba(self._hex), None, self._on_picked)

    def _on_picked(self, dialog: Gtk.ColorDialog, res: Gio.AsyncResult) -> None:
        try:
            rgba = dialog.choose_rgba_finish(res)
        except GLib.Error:
            return
        if rgba is not None:
            self.set_hex(_rgba_to_hex(rgba))
            self._on_changed(self._hex)


class TabGeneral(Gtk.ScrolledWindow):
    """Compact two-column general settings tab matching FEATURE_SPEC §5.2 item 3."""

    def __init__(self, store: ConfigStore, dbus: WGesturesDBusClient) -> None:
        super().__init__()
        self.add_css_class("wg-content")
        self.set_policy(Gtk.PolicyType.NEVER, Gtk.PolicyType.AUTOMATIC)
        self._store = store
        self._dbus = dbus
        self._loading = False

        grid = Gtk.Grid(column_spacing=22, row_spacing=0)
        grid.set_column_homogeneous(True)
        grid.set_margin_top(10)
        grid.set_margin_bottom(10)
        grid.set_margin_start(16)
        grid.set_margin_end(16)

        # ================================================================
        # Left Column: Trigger & Recognition
        # ================================================================
        left = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=5)
        self._sec_trigger = self._make_section_header()
        left.append(self._sec_trigger)

        self._lbl_triggers = Gtk.Label(xalign=0.0)
        self._lbl_triggers.add_css_class("wg-muted")
        left.append(self._lbl_triggers)

        trig_grid = Gtk.Grid(column_spacing=12, row_spacing=4)
        self._chk_right = Gtk.CheckButton()
        self._chk_mid = Gtk.CheckButton()
        self._chk_x = Gtk.CheckButton()
        self._chk_super = Gtk.CheckButton()
        for chk in (self._chk_right, self._chk_mid, self._chk_x, self._chk_super):
            chk.connect("toggled", self._on_field_changed)
        trig_grid.attach(self._chk_right, 0, 0, 1, 1)
        trig_grid.attach(self._chk_mid, 1, 0, 1, 1)
        trig_grid.attach(self._chk_x, 0, 1, 1, 1)
        trig_grid.attach(self._chk_super, 1, 1, 1, 1)
        left.append(trig_grid)

        self._chk_8dir = Gtk.CheckButton()
        self._chk_8dir.connect("toggled", self._on_field_changed)
        left.append(self._chk_8dir)

        # Dead zone & Effective move spins
        self._lbl_deadzone, self._spin_deadzone, row_dz = self._make_spin_row(1, 100, 1, "general.unit_px")
        self._lbl_effmove, self._spin_effmove, row_em = self._make_spin_row(5, 200, 1, "general.unit_px")
        left.append(row_dz)
        left.append(row_em)

        # Initial stay timeout + ms
        row_init_to = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=6)
        self._chk_init_to = Gtk.CheckButton()
        self._chk_init_to.set_hexpand(True)
        self._chk_init_to.connect("toggled", self._on_field_changed)
        self._spin_init_to = Gtk.SpinButton(
            adjustment=Gtk.Adjustment(value=200, lower=50, upper=2000, step_increment=10, page_increment=50),
            digits=0,
        )
        self._spin_init_to.set_numeric(True)
        self._spin_init_to.connect("value-changed", self._on_field_changed)
        self._lbl_ms1 = Gtk.Label()
        self._lbl_ms1.add_css_class("wg-muted")
        row_init_to.append(self._chk_init_to)
        row_init_to.append(self._spin_init_to)
        row_init_to.append(self._lbl_ms1)
        left.append(row_init_to)

        # Mid-gesture stay timeout + ms + normal click on timeout
        row_mid_to = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=6)
        self._chk_mid_to = Gtk.CheckButton()
        self._chk_mid_to.set_hexpand(True)
        self._chk_mid_to.connect("toggled", self._on_field_changed)
        self._spin_mid_to = Gtk.SpinButton(
            adjustment=Gtk.Adjustment(value=500, lower=100, upper=5000, step_increment=25, page_increment=100),
            digits=0,
        )
        self._spin_mid_to.set_numeric(True)
        self._spin_mid_to.connect("value-changed", self._on_field_changed)
        self._lbl_ms2 = Gtk.Label()
        self._lbl_ms2.add_css_class("wg-muted")
        row_mid_to.append(self._chk_mid_to)
        row_mid_to.append(self._spin_mid_to)
        row_mid_to.append(self._lbl_ms2)
        left.append(row_mid_to)

        self._chk_normal_to = Gtk.CheckButton()
        self._chk_normal_to.set_margin_start(20)
        self._chk_normal_to.connect("toggled", self._on_field_changed)
        left.append(self._chk_normal_to)

        self._chk_cursor_win = Gtk.CheckButton()
        self._chk_cursor_win.connect("toggled", self._on_field_changed)
        left.append(self._chk_cursor_win)

        self._chk_fullscreen = Gtk.CheckButton()
        self._chk_fullscreen.connect("toggled", self._on_field_changed)
        left.append(self._chk_fullscreen)

        # ================================================================
        # Right Column: Visual Appearance + System & Hotkey
        # ================================================================
        right = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=5)

        self._sec_visual = self._make_section_header()
        right.append(self._sec_visual)

        self._chk_show_path = Gtk.CheckButton()
        self._chk_show_name = Gtk.CheckButton()
        self._chk_fade_out = Gtk.CheckButton()
        for chk in (self._chk_show_path, self._chk_show_name, self._chk_fade_out):
            chk.connect("toggled", self._on_field_changed)
            right.append(chk)

        # 4 Flat Color Pickers
        color_grid = Gtk.Grid(column_spacing=8, row_spacing=3)
        color_grid.set_margin_top(1)
        self._color_labels: dict[str, Gtk.Label] = {}
        self._color_pickers: dict[str, _FlatColorPicker] = {}
        color_specs = (
            ("main_path_color", "general.color_main"),
            ("middle_btn_path_color", "general.color_middle"),
            ("x_btn_path_color", "general.color_x"),
            ("unrecognized_path_color", "general.color_unrecognized"),
        )
        for row_idx, (field, _i18n_k) in enumerate(color_specs):
            lbl = Gtk.Label(xalign=0.0)
            lbl.set_hexpand(True)
            picker = _FlatColorPicker(lambda hex_val, f=field: self._on_color_changed(f, hex_val))
            color_grid.attach(lbl, 0, row_idx, 1, 1)
            color_grid.attach(picker, 1, row_idx, 1, 1)
            self._color_labels[field] = lbl
            self._color_pickers[field] = picker
        right.append(color_grid)

        self._btn_reset_colors = Gtk.Button()
        self._btn_reset_colors.add_css_class("wg-btn")
        self._btn_reset_colors.add_css_class("wg-btn-compact")
        self._btn_reset_colors.set_halign(Gtk.Align.END)
        self._btn_reset_colors.connect("clicked", self._on_reset_colors)
        right.append(self._btn_reset_colors)

        # System & Hotkey Section
        self._sec_system = self._make_section_header()
        self._sec_system.set_margin_top(4)
        right.append(self._sec_system)

        self._chk_autostart = Gtk.CheckButton()
        self._chk_autostart.connect("toggled", self._on_autostart_toggled)
        self._chk_tray = Gtk.CheckButton()
        self._chk_tray.connect("toggled", self._on_field_changed)
        right.append(self._chk_autostart)
        right.append(self._chk_tray)

        hk_row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
        self._lbl_pause_hk = Gtk.Label(xalign=0.0)
        self._lbl_pause_hk.set_size_request(112, -1)
        self._pause_recorder = ShortcutRecordButton(
            on_changed=self._on_pause_hotkey_changed,
            single_key=True,
            show_special_menu=False,
        )
        self._pause_recorder.set_hexpand(True)
        hk_row.append(self._lbl_pause_hk)
        hk_row.append(self._pause_recorder)
        right.append(hk_row)

        lang_row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
        self._lbl_lang = Gtk.Label(xalign=0.0)
        self._lbl_lang.set_size_request(112, -1)
        self._lang_dd = Gtk.DropDown()
        self._lang_dd.set_hexpand(True)
        self._lang_dd.connect("notify::selected", self._on_language_selected)
        lang_row.append(self._lbl_lang)
        lang_row.append(self._lang_dd)
        right.append(lang_row)

        grid.attach(left, 0, 0, 1, 1)
        grid.attach(right, 1, 0, 1, 1)
        self.set_child(grid)

        self.retranslate()
        self.reload_from_store()

    @staticmethod
    def _make_section_header() -> Gtk.Box:
        box = Gtk.Box()
        box.add_css_class("wg-section-header")
        box.append(Gtk.Label(xalign=0.0))
        return box

    def _make_spin_row(
        self, lower: int, upper: int, step: int, unit_key: str
    ) -> tuple[Gtk.Label, Gtk.SpinButton, Gtk.Box]:
        row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=6)
        lbl = Gtk.Label(xalign=0.0)
        lbl.set_hexpand(True)
        spin = Gtk.SpinButton(
            adjustment=Gtk.Adjustment(value=lower, lower=lower, upper=upper, step_increment=step, page_increment=step * 5),
            digits=0,
        )
        spin.set_numeric(True)
        spin.connect("value-changed", self._on_field_changed)
        unit = Gtk.Label(label=t(unit_key))
        unit.add_css_class("wg-muted")
        row.append(lbl)
        row.append(spin)
        row.append(unit)
        return lbl, spin, row

    # ------------------------------------------------------------------
    # Load / Save
    # ------------------------------------------------------------------

    def reload_from_store(self) -> None:
        self._loading = True
        cfg = self._store.config
        mask = int(cfg.get("trigger_buttons", 15))
        self._chk_right.set_active(bool(mask & TRIGGER_RIGHT))
        self._chk_mid.set_active(bool(mask & TRIGGER_MIDDLE))
        self._chk_x.set_active(bool(mask & (TRIGGER_X1 | TRIGGER_X2)))
        self._chk_super.set_active(bool(cfg.get("enable_super_trigger", False)) or bool(mask & TRIGGER_SUPER))
        self._chk_8dir.set_active(bool(cfg.get("enable_8_dir", True)))

        self._spin_deadzone.set_value(int(cfg.get("initial_valid_move", 5)))
        self._spin_effmove.set_value(int(cfg.get("effective_move", 20)))

        init_to = bool(cfg.get("initial_stay_timeout", True))
        self._chk_init_to.set_active(init_to)
        self._spin_init_to.set_value(int(cfg.get("initial_stay_timeout_ms", 200)))
        self._spin_init_to.set_sensitive(init_to)

        mid_to = bool(cfg.get("stay_timeout", False))
        self._chk_mid_to.set_active(mid_to)
        self._spin_mid_to.set_value(int(cfg.get("stay_timeout_ms", 500)))
        self._spin_mid_to.set_sensitive(mid_to)
        self._chk_normal_to.set_active(bool(cfg.get("perform_normal_on_timeout", False)))
        self._chk_normal_to.set_sensitive(mid_to)

        self._chk_cursor_win.set_active(bool(cfg.get("prefer_cursor_window", True)))
        self._chk_fullscreen.set_active(bool(cfg.get("disable_in_fullscreen", False)))

        view = cfg.get("view") or {}
        self._chk_show_path.set_active(bool(view.get("show_path", True)))
        self._chk_show_name.set_active(bool(view.get("show_command_name", True)))
        self._chk_fade_out.set_active(bool(view.get("fade_out", True)))
        for field, picker in self._color_pickers.items():
            picker.set_hex(str(view.get(field, DEFAULT_VIEW_COLORS[field])))

        self._chk_autostart.set_active(bool(cfg.get("auto_start", True)))
        self._chk_tray.set_active(bool(cfg.get("tray_icon_visible", True)))
        self._pause_recorder.set_pause_hotkey(cfg.get("pause_hotkey", {"mods": ["ctrl", "alt", "shift"], "key": "W"}))

        lang = str(cfg.get("language", "zh-CN"))
        self._lang_dd.set_selected(0 if lang == "zh-CN" else 1)
        self._loading = False

    def _on_field_changed(self, *_args: Any) -> None:
        if self._loading:
            return
        cfg = self._store.config
        mask = 0
        if self._chk_right.get_active():
            mask |= TRIGGER_RIGHT
        if self._chk_mid.get_active():
            mask |= TRIGGER_MIDDLE
        if self._chk_x.get_active():
            mask |= TRIGGER_X1 | TRIGGER_X2
        super_on = self._chk_super.get_active()
        if super_on:
            mask |= TRIGGER_SUPER
        cfg["trigger_buttons"] = mask
        cfg["enable_super_trigger"] = super_on
        cfg["enable_8_dir"] = self._chk_8dir.get_active()

        cfg["initial_valid_move"] = int(self._spin_deadzone.get_value())
        cfg["effective_move"] = int(self._spin_effmove.get_value())

        init_to = self._chk_init_to.get_active()
        cfg["initial_stay_timeout"] = init_to
        cfg["initial_stay_timeout_ms"] = int(self._spin_init_to.get_value())
        self._spin_init_to.set_sensitive(init_to)

        mid_to = self._chk_mid_to.get_active()
        cfg["stay_timeout"] = mid_to
        cfg["stay_timeout_ms"] = int(self._spin_mid_to.get_value())
        cfg["perform_normal_on_timeout"] = self._chk_normal_to.get_active()
        self._spin_mid_to.set_sensitive(mid_to)
        self._chk_normal_to.set_sensitive(mid_to)

        cfg["prefer_cursor_window"] = self._chk_cursor_win.get_active()
        cfg["disable_in_fullscreen"] = self._chk_fullscreen.get_active()

        view = cfg.setdefault("view", {})
        view["show_path"] = self._chk_show_path.get_active()
        view["show_command_name"] = self._chk_show_name.get_active()
        view["fade_out"] = self._chk_fade_out.get_active()

        cfg["tray_icon_visible"] = self._chk_tray.get_active()
        self._store.save_config(notify=True)

    def _on_color_changed(self, field: str, hex_val: str) -> None:
        if self._loading:
            return
        self._store.config.setdefault("view", {})[field] = hex_val
        self._store.save_config(notify=True)

    def _on_reset_colors(self, _btn: Gtk.Button) -> None:
        view = self._store.config.setdefault("view", {})
        for field, picker in self._color_pickers.items():
            default_hex = DEFAULT_VIEW_COLORS[field]
            view[field] = default_hex
            picker.set_hex(default_hex)
        self._store.save_config(notify=True)

    def _on_autostart_toggled(self, _chk: Gtk.CheckButton) -> None:
        if self._loading:
            return
        enabled = self._chk_autostart.get_active()
        self._store.config["auto_start"] = enabled
        self._store.sync_autostart(enabled)
        self._store.save_config(notify=True)

    def _on_pause_hotkey_changed(self, _mods: list[str], _keys: list[str]) -> None:
        if self._loading:
            return
        self._store.config["pause_hotkey"] = self._pause_recorder.get_pause_hotkey()
        self._store.save_config(notify=True)

    def _on_language_selected(self, _dd: Gtk.DropDown, _pspec: Any) -> None:
        if self._loading:
            return
        lang = "zh-CN" if self._lang_dd.get_selected() == 0 else "en"
        self._store.config["language"] = lang
        self._store.save_config(notify=True)
        # Notify Shell tray directly as fallback when daemon is offline
        self._dbus.set_tray_state_async(
            False, bool(self._store.config.get("tray_icon_visible", True)), lang
        )
        GLib.idle_add(self._apply_language_idle, lang)

    @staticmethod
    def _apply_language_idle(lang: str) -> bool:
        set_language(lang)
        return False

    # ------------------------------------------------------------------
    # Live Retranslation
    # ------------------------------------------------------------------

    def retranslate(self) -> None:
        saved_lang_idx = 0 if self._store.config.get("language", "zh-CN") == "zh-CN" else 1
        self._loading = True

        self._sec_trigger.get_first_child().set_text(t("general.sec_trigger"))  # type: ignore[union-attr]
        self._sec_visual.get_first_child().set_text(t("general.sec_visual"))  # type: ignore[union-attr]
        self._sec_system.get_first_child().set_text(t("general.sec_system"))  # type: ignore[union-attr]

        self._lbl_triggers.set_text(t("general.trigger_buttons"))
        self._chk_right.set_label(t("general.btn_right"))
        self._chk_mid.set_label(t("general.btn_middle"))
        self._chk_x.set_label(t("general.btn_x"))
        self._chk_super.set_label(t("general.btn_super"))
        self._chk_8dir.set_label(t("general.enable_8_dir"))

        self._lbl_deadzone.set_text(t("general.initial_valid_move"))
        self._lbl_effmove.set_text(t("general.effective_move"))
        self._chk_init_to.set_label(t("general.initial_stay_timeout"))
        self._chk_mid_to.set_label(t("general.stay_timeout"))
        self._chk_normal_to.set_label(t("general.perform_normal_on_timeout"))
        self._lbl_ms1.set_text(t("general.unit_ms"))
        self._lbl_ms2.set_text(t("general.unit_ms"))
        self._chk_cursor_win.set_label(t("general.prefer_cursor_window"))
        self._chk_fullscreen.set_label(t("general.disable_in_fullscreen"))

        self._chk_show_path.set_label(t("general.show_path"))
        self._chk_show_name.set_label(t("general.show_command_name"))
        self._chk_fade_out.set_label(t("general.fade_out"))
        self._color_labels["main_path_color"].set_text(t("general.color_main"))
        self._color_labels["middle_btn_path_color"].set_text(t("general.color_middle"))
        self._color_labels["x_btn_path_color"].set_text(t("general.color_x"))
        self._color_labels["unrecognized_path_color"].set_text(t("general.color_unrecognized"))
        self._btn_reset_colors.set_label(t("general.reset_colors"))

        self._chk_autostart.set_label(t("general.auto_start"))
        self._chk_tray.set_label(t("general.tray_icon_visible"))
        self._lbl_pause_hk.set_text(t("general.pause_hotkey"))
        self._pause_recorder.retranslate()
        self._lbl_lang.set_text(t("general.language"))
        self._lang_dd.set_model(Gtk.StringList.new([t("general.lang_zh"), t("general.lang_en")]))
        self._lang_dd.set_selected(saved_lang_idx)

        self._loading = False
