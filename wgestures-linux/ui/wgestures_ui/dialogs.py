"""Modal dialogs: EditGestureDialog (live Daemon capture + fallback) and EditAppDialog (ShellBridge crosshair picker)."""

from __future__ import annotations

import math
import os
from pathlib import Path
from typing import Any, Callable

import gi

gi.require_version("Gtk", "4.0")
gi.require_version("Gdk", "4.0")
from gi.repository import Gdk, Gio, GLib, Gtk

from . import asset_path
from .config_store import (
    DIR_SYMBOLS,
    MOD_LEFT,
    MOD_MIDDLE,
    MOD_NONE,
    MOD_RIGHT,
    MOD_WHEEL_DOWN,
    MOD_WHEEL_UP,
    MOD_X1,
    MOD_X2,
    TRIGGER_MIDDLE,
    TRIGGER_RIGHT,
    TRIGGER_SUPER,
    TRIGGER_X1,
    TRIGGER_X2,
    find_gesture_conflict,
    format_mnemonic,
    is_valid_gesture,
    normalize_gesture,
)
from .dbus_client import WGesturesDBusClient
from .i18n import t

_TRIGGER_CHOICES: tuple[tuple[int, str], ...] = (
    (TRIGGER_RIGHT, "trigger.right"),
    (TRIGGER_MIDDLE, "trigger.middle"),
    (TRIGGER_X1, "trigger.x1"),
    (TRIGGER_X2, "trigger.x2"),
    (TRIGGER_SUPER, "trigger.super"),
)

_MOD_CHOICES: tuple[tuple[int, str], ...] = (
    (MOD_NONE, "mod.none"),
    (MOD_WHEEL_UP, "mod.wheel_up"),
    (MOD_WHEEL_DOWN, "mod.wheel_down"),
    (MOD_MIDDLE, "mod.middle"),
    (MOD_LEFT, "mod.left"),
    (MOD_RIGHT, "mod.right"),
    (MOD_X1, "mod.x1"),
    (MOD_X2, "mod.x2"),
)


def _angle_to_dir(dx: float, dy: float, enable_8_dir: bool = True) -> int:
    """Convert screen-space displacement (dx, dy) into GestureDir 0..7 (FEATURE_SPEC §1.2)."""
    angle = math.degrees(math.atan2(-dy, dx))
    if angle < 0:
        angle += 360.0
    if not enable_8_dir:
        if 45 <= angle < 135:
            return 0  # Up
        if 135 <= angle < 225:
            return 6  # Left
        if 225 <= angle < 315:
            return 4  # Down
        return 2  # Right

    # 8-direction sectors (axis bias +/-26 deg, diagonals +/-19 deg)
    if angle >= 334 or angle < 26:
        return 2  # Right
    if 26 <= angle < 64:
        return 1  # RightUp
    if 64 <= angle < 116:
        return 0  # Up
    if 116 <= angle < 154:
        return 7  # LeftUp
    if 154 <= angle < 206:
        return 6  # Left
    if 206 <= angle < 244:
        return 5  # LeftDown
    if 244 <= angle < 296:
        return 4  # Down
    return 3  # RightDown


# ---------------------------------------------------------------------------
# EditGestureDialog
# ---------------------------------------------------------------------------

class EditGestureDialog(Gtk.Window):
    """Modal gesture recorder calling Daemon.StartCaptureMode() with offline draw & manual composer."""

    def __init__(
        self,
        parent: Gtk.Window | None,
        dbus: WGesturesDBusClient,
        existing_intents: list[dict[str, Any]],
        initial_intent: dict[str, Any] | None = None,
        enable_8_dir: bool = True,
        on_accept: Callable[[dict[str, Any], str], None] | None = None,
    ) -> None:
        super().__init__(modal=True, resizable=False)
        if parent is not None:
            self.set_transient_for(parent)
        self.add_css_class("wg-dialog")
        self.set_default_size(450, 390)

        self._dbus = dbus
        self._existing = existing_intents
        self._exclude_id = initial_intent.get("id") if initial_intent else None
        self._enable_8_dir = enable_8_dir
        self._on_accept = on_accept
        self._loading = False
        self._capture_active = False
        self._unsub_capture: Callable[[], None] | None = None

        if initial_intent is not None:
            self.set_title(t("dlg.gesture_edit_title"))
            self._gesture = normalize_gesture(initial_intent.get("gesture"))
            init_name = str(initial_intent.get("name", ""))
        else:
            self.set_title(t("dlg.gesture_add_title"))
            self._gesture = {"button": TRIGGER_RIGHT, "dirs": [], "modifier": MOD_NONE}
            init_name = ""

        # Local fallback stroke state
        self._drag_origin = (0.0, 0.0)
        self._drag_ref = (0.0, 0.0)
        self._drag_dirs: list[int] = []

        root = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=10)
        root.set_margin_top(12)
        root.set_margin_bottom(12)
        root.set_margin_start(14)
        root.set_margin_end(14)

        # Capture status banner
        self._status_lbl = Gtk.Label(xalign=0.0, wrap=True)
        root.append(self._status_lbl)

        # Central light-cyan dashed capture box
        capture_box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=6)
        capture_box.add_css_class("wg-capture-box")
        capture_box.set_valign(Gtk.Align.FILL)

        self._mnemonic_lbl = Gtk.Label()
        self._mnemonic_lbl.add_css_class("wg-capture-mnemonic")
        self._mnemonic_lbl.set_vexpand(True)
        self._mnemonic_lbl.set_valign(Gtk.Align.CENTER)
        capture_box.append(self._mnemonic_lbl)

        # Offline right/middle mouse drag inside capture box
        drag_right = Gtk.GestureDrag()
        drag_right.set_button(3)
        drag_right.connect("drag-begin", self._on_local_drag_begin, TRIGGER_RIGHT)
        drag_right.connect("drag-update", self._on_local_drag_update)
        drag_right.connect("drag-end", self._on_local_drag_end)
        capture_box.add_controller(drag_right)

        drag_mid = Gtk.GestureDrag()
        drag_mid.set_button(2)
        drag_mid.connect("drag-begin", self._on_local_drag_begin, TRIGGER_MIDDLE)
        drag_mid.connect("drag-update", self._on_local_drag_update)
        drag_mid.connect("drag-end", self._on_local_drag_end)
        capture_box.add_controller(drag_mid)

        scroll_ctrl = Gtk.EventControllerScroll.new(Gtk.EventControllerScrollFlags.VERTICAL)
        scroll_ctrl.connect("scroll", self._on_local_scroll)
        capture_box.add_controller(scroll_ctrl)

        root.append(capture_box)

        # Conflict / Validation banner
        self._conflict_lbl = Gtk.Label(xalign=0.0, wrap=True)
        self._conflict_lbl.add_css_class("wg-error-banner")
        self._conflict_lbl.set_visible(False)
        root.append(self._conflict_lbl)

        # Compact manual composer controls (useful offline & for fine-tuning)
        manual_grid = Gtk.Grid(column_spacing=8, row_spacing=6)
        lbl_trig = Gtk.Label(label=t("dlg.gesture_manual_trigger"), xalign=0.0)
        self._trig_dd = Gtk.DropDown.new_from_strings([t(k) for _, k in _TRIGGER_CHOICES])
        self._trig_dd.connect("notify::selected", self._on_manual_changed)
        manual_grid.attach(lbl_trig, 0, 0, 1, 1)
        manual_grid.attach(self._trig_dd, 1, 0, 1, 1)

        lbl_mod = Gtk.Label(label=t("dlg.gesture_manual_mod"), xalign=0.0)
        self._mod_dd = Gtk.DropDown.new_from_strings([t(k) for _, k in _MOD_CHOICES])
        self._mod_dd.connect("notify::selected", self._on_manual_changed)
        manual_grid.attach(lbl_mod, 2, 0, 1, 1)
        manual_grid.attach(self._mod_dd, 3, 0, 1, 1)

        lbl_dirs = Gtk.Label(label=t("dlg.gesture_manual_dirs"), xalign=0.0)
        dirs_row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=3)
        for d_idx in range(8):
            dbtn = Gtk.Button(label=DIR_SYMBOLS[d_idx])
            dbtn.add_css_class("wg-btn")
            dbtn.add_css_class("wg-btn-compact")
            dbtn.connect("clicked", self._on_dir_btn_clicked, d_idx)
            dirs_row.append(dbtn)
        btn_back = Gtk.Button(label=t("dlg.gesture_backspace"))
        btn_back.add_css_class("wg-btn")
        btn_back.add_css_class("wg-btn-compact")
        btn_back.connect("clicked", self._on_dir_backspace)
        btn_clr = Gtk.Button(label=t("common.clear"))
        btn_clr.add_css_class("wg-btn")
        btn_clr.add_css_class("wg-btn-compact")
        btn_clr.connect("clicked", self._on_dir_clear)
        dirs_row.append(btn_back)
        dirs_row.append(btn_clr)
        manual_grid.attach(lbl_dirs, 0, 1, 1, 1)
        manual_grid.attach(dirs_row, 1, 1, 3, 1)
        root.append(manual_grid)

        # Gesture Name Entry
        name_row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
        name_lbl = Gtk.Label(label=t("dlg.gesture_name_label"), xalign=0.0)
        name_lbl.set_size_request(76, -1)
        self._name_entry = Gtk.Entry()
        self._name_entry.set_hexpand(True)
        self._name_entry.set_text(init_name)
        self._name_entry.set_placeholder_text(t("dlg.gesture_name_placeholder"))
        self._name_entry.connect("activate", lambda _e: self._on_ok_clicked(None))
        name_row.append(name_lbl)
        name_row.append(self._name_entry)
        root.append(name_row)

        # Bottom OK / Cancel buttons
        btn_row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
        btn_row.set_halign(Gtk.Align.END)
        btn_row.set_margin_top(4)
        cancel_btn = Gtk.Button(label=t("common.cancel"))
        cancel_btn.add_css_class("wg-btn")
        cancel_btn.connect("clicked", lambda _b: self.close())
        self._ok_btn = Gtk.Button(label=t("common.ok"))
        self._ok_btn.add_css_class("wg-btn-primary")
        self._ok_btn.connect("clicked", self._on_ok_clicked)
        btn_row.append(cancel_btn)
        btn_row.append(self._ok_btn)
        root.append(btn_row)

        self.set_child(root)
        self.connect("close-request", self._on_close_request)
        self.connect("destroy", self._on_destroy)
        self.connect("unmap", self._on_unmap)

        # Esc cancels dialog
        key_ctrl = Gtk.EventControllerKey()
        key_ctrl.connect("key-pressed", self._on_esc_key)
        self.add_controller(key_ctrl)

        self._sync_ui_from_gesture()
        self._start_live_capture()

    def _start_live_capture(self) -> None:
        try:
            self._unsub_capture = self._dbus.on_gesture_captured(self._on_daemon_gesture_captured)
            self._capture_active = bool(self._dbus.start_capture_mode())
            self._status_lbl.remove_css_class("wg-info-banner")
            self._status_lbl.remove_css_class("wg-warn-banner")
            if self._capture_active:
                self._status_lbl.add_css_class("wg-info-banner")
                self._status_lbl.set_text(t("dlg.gesture_live_status"))
            else:
                self._status_lbl.add_css_class("wg-warn-banner")
                self._status_lbl.set_text(t("dlg.gesture_offline_status"))
        except Exception:
            self._stop_live_capture()
            raise

    def _stop_live_capture(self) -> None:
        unsub = self._unsub_capture
        self._unsub_capture = None
        was_active = self._capture_active
        self._capture_active = False
        try:
            if unsub is not None:
                unsub()
        finally:
            if was_active:
                try:
                    self._dbus.stop_capture_mode()
                except Exception:
                    pass

    def _on_daemon_gesture_captured(self, gesture_dict: dict[str, Any]) -> None:
        self._gesture = normalize_gesture(gesture_dict)
        self._sync_ui_from_gesture()

    # Local pointer stroke fallback inside capture box
    def _on_local_drag_begin(
        self, _drag: Gtk.GestureDrag, x: float, y: float, trigger_btn: int
    ) -> None:
        self._drag_origin = (x, y)
        self._drag_ref = (x, y)
        self._drag_dirs = []
        self._gesture = {"button": trigger_btn, "dirs": [], "modifier": MOD_NONE}

    def _on_local_drag_update(
        self, _drag: Gtk.GestureDrag, offset_x: float, offset_y: float
    ) -> None:
        cur_x = self._drag_origin[0] + offset_x
        cur_y = self._drag_origin[1] + offset_y
        dx = cur_x - self._drag_ref[0]
        dy = cur_y - self._drag_ref[1]
        if math.hypot(dx, dy) >= 22.0:
            d = _angle_to_dir(dx, dy, self._enable_8_dir)
            if not self._drag_dirs or self._drag_dirs[-1] != d:
                if len(self._drag_dirs) < 12:
                    self._drag_dirs.append(d)
            self._drag_ref = (cur_x, cur_y)
            self._gesture["dirs"] = list(self._drag_dirs)
            self._sync_ui_from_gesture()

    def _on_local_drag_end(self, _drag: Gtk.GestureDrag, _ox: float, _oy: float) -> None:
        self._sync_ui_from_gesture()

    def _on_local_scroll(
        self, _ctrl: Gtk.EventControllerScroll, _dx: float, dy: float
    ) -> bool:
        if dy < 0:
            self._gesture["modifier"] = MOD_WHEEL_UP
        elif dy > 0:
            self._gesture["modifier"] = MOD_WHEEL_DOWN
        self._sync_ui_from_gesture()
        return True

    def _on_manual_changed(self, _dd: Gtk.DropDown, _pspec: Any) -> None:
        if self._loading:
            return
        t_idx = self._trig_dd.get_selected()
        m_idx = self._mod_dd.get_selected()
        if 0 <= t_idx < len(_TRIGGER_CHOICES):
            self._gesture["button"] = _TRIGGER_CHOICES[t_idx][0]
        if 0 <= m_idx < len(_MOD_CHOICES):
            self._gesture["modifier"] = _MOD_CHOICES[m_idx][0]
        self._sync_ui_from_gesture()

    def _on_dir_btn_clicked(self, _btn: Gtk.Button, d_idx: int) -> None:
        dirs = list(self._gesture["dirs"])
        if len(dirs) < 12 and (not dirs or dirs[-1] != d_idx):
            dirs.append(d_idx)
            self._gesture["dirs"] = dirs
            self._sync_ui_from_gesture()

    def _on_dir_backspace(self, _btn: Gtk.Button) -> None:
        if self._gesture["dirs"]:
            self._gesture["dirs"] = self._gesture["dirs"][:-1]
            self._sync_ui_from_gesture()

    def _on_dir_clear(self, _btn: Gtk.Button) -> None:
        self._gesture["dirs"] = []
        self._gesture["modifier"] = MOD_NONE
        self._sync_ui_from_gesture()

    def _sync_ui_from_gesture(self) -> None:
        self._loading = True
        trig_vals = [v for v, _ in _TRIGGER_CHOICES]
        if self._gesture["button"] in trig_vals:
            self._trig_dd.set_selected(trig_vals.index(self._gesture["button"]))
        mod_vals = [v for v, _ in _MOD_CHOICES]
        if self._gesture["modifier"] in mod_vals:
            self._mod_dd.set_selected(mod_vals.index(self._gesture["modifier"]))
        self._loading = False

        valid = is_valid_gesture(self._gesture)
        if valid:
            self._mnemonic_lbl.set_text(format_mnemonic(self._gesture))
        else:
            self._mnemonic_lbl.set_text(t("dlg.gesture_draw_prompt"))

        conflict = (
            find_gesture_conflict(self._existing, self._gesture, exclude_id=self._exclude_id)
            if valid
            else None
        )
        if conflict is not None:
            cname = conflict.get("name") or format_mnemonic(conflict.get("gesture"))
            self._conflict_lbl.set_text(t("dlg.gesture_conflict", name=cname))
            self._conflict_lbl.set_visible(True)
            self._ok_btn.set_sensitive(False)
        elif not valid:
            self._conflict_lbl.set_visible(False)
            self._ok_btn.set_sensitive(False)
        else:
            self._conflict_lbl.set_visible(False)
            self._ok_btn.set_sensitive(True)

    def _on_ok_clicked(self, _btn: Gtk.Button | None) -> None:
        if not self._ok_btn.get_sensitive():
            return
        name = self._name_entry.get_text().strip() or format_mnemonic(self._gesture)
        result_gesture = normalize_gesture(self._gesture)
        try:
            self._stop_live_capture()
            if self._on_accept:
                self._on_accept(result_gesture, name)
        finally:
            self._stop_live_capture()
            self.close()

    def _on_esc_key(
        self, _ctrl: Gtk.EventControllerKey, keyval: int, _kc: int, _state: Gdk.ModifierType
    ) -> bool:
        if keyval == Gdk.KEY_Escape:
            self._stop_live_capture()
            self.close()
            return True
        return False

    def _on_close_request(self, _win: Gtk.Window) -> bool:
        self._stop_live_capture()
        return False

    def _on_unmap(self, _win: Gtk.Window) -> None:
        self._stop_live_capture()

    def _on_destroy(self, _win: Gtk.Window) -> None:
        self._stop_live_capture()


# ---------------------------------------------------------------------------
# EditAppDialog (Crosshair PickWindow + Installed .desktop Chooser + Browse)
# ---------------------------------------------------------------------------

class EditAppDialog(Gtk.Window):
    """Add or edit a per-application rule using ShellBridge.PickWindow(), .desktop list, or executable."""

    def __init__(
        self,
        parent: Gtk.Window | None,
        dbus: WGesturesDBusClient,
        initial_app: dict[str, Any] | None = None,
        on_accept: Callable[[dict[str, Any]], None] | None = None,
    ) -> None:
        super().__init__(modal=True, resizable=False)
        if parent is not None:
            self.set_transient_for(parent)
        self.add_css_class("wg-dialog")
        self.set_default_size(460, 400)

        self._dbus = dbus
        self._on_accept = on_accept
        self._initial = initial_app

        self.set_title(t("dlg.app_edit_title") if initial_app else t("dlg.app_add_title"))

        root = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=10)
        root.set_margin_top(12)
        root.set_margin_bottom(12)
        root.set_margin_start(14)
        root.set_margin_end(14)

        # Quick-pick action bar: Crosshair PickWindow + Installed Apps + Browse Exe
        pick_bar = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=6)

        self._pick_btn = Gtk.Button()
        self._pick_btn.add_css_class("wg-btn-primary")
        pick_inner = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=6)
        crosshair_svg = asset_path("icons", "crosshair.svg")
        if crosshair_svg.is_file():
            img = Gtk.Image.new_from_file(str(crosshair_svg))
            img.set_pixel_size(16)
            pick_inner.append(img)
        pick_inner.append(Gtk.Label(label=t("dlg.app_pick_window")))
        self._pick_btn.set_child(pick_inner)
        self._pick_btn.connect("clicked", self._on_pick_window)
        pick_bar.append(self._pick_btn)

        self._installed_btn = Gtk.Button(label=t("dlg.app_choose_installed"))
        self._installed_btn.add_css_class("wg-btn")
        self._installed_btn.connect("clicked", self._on_choose_installed)
        pick_bar.append(self._installed_btn)

        browse_btn = Gtk.Button(label=t("dlg.app_browse_exe"))
        browse_btn.add_css_class("wg-btn")
        browse_btn.connect("clicked", self._on_browse_exe)
        pick_bar.append(browse_btn)
        root.append(pick_bar)

        # Status / Warning banner
        self._banner = Gtk.Label(xalign=0.0, wrap=True)
        self._banner.set_visible(False)
        root.append(self._banner)

        # Preview + Display Name row
        top_grid = Gtk.Grid(column_spacing=8, row_spacing=6)
        self._icon_preview = Gtk.Image.new_from_icon_name("application-x-executable")
        self._icon_preview.set_pixel_size(32)
        top_grid.attach(self._icon_preview, 0, 0, 1, 2)

        top_grid.attach(Gtk.Label(label=t("dlg.app_display_name"), xalign=0.0), 1, 0, 1, 1)
        self._name_entry = Gtk.Entry()
        self._name_entry.set_hexpand(True)
        self._name_entry.connect("changed", lambda _e: self._validate())
        top_grid.attach(self._name_entry, 2, 0, 1, 1)

        top_grid.attach(Gtk.Label(label=t("dlg.app_icon_name"), xalign=0.0), 1, 1, 1, 1)
        self._icon_entry = Gtk.Entry()
        self._icon_entry.set_hexpand(True)
        self._icon_entry.connect("changed", self._on_icon_changed)
        top_grid.attach(self._icon_entry, 2, 1, 1, 1)
        root.append(top_grid)

        # Match Criteria Section
        sec_hdr = Gtk.Box()
        sec_hdr.add_css_class("wg-section-header")
        sec_hdr.append(Gtk.Label(label=t("dlg.app_match_section"), xalign=0.0))
        root.append(sec_hdr)

        match_grid = Gtk.Grid(column_spacing=8, row_spacing=6)
        match_grid.attach(Gtk.Label(label=t("dlg.app_id"), xalign=0.0), 0, 0, 1, 1)
        self._appid_entry = Gtk.Entry()
        self._appid_entry.set_hexpand(True)
        self._appid_entry.set_placeholder_text("org.mozilla.firefox")
        self._appid_entry.connect("changed", lambda _e: self._validate())
        match_grid.attach(self._appid_entry, 1, 0, 1, 1)

        match_grid.attach(Gtk.Label(label=t("dlg.app_wm_class"), xalign=0.0), 0, 1, 1, 1)
        self._wmclass_entry = Gtk.Entry()
        self._wmclass_entry.set_hexpand(True)
        self._wmclass_entry.set_placeholder_text("firefox")
        self._wmclass_entry.connect("changed", lambda _e: self._validate())
        match_grid.attach(self._wmclass_entry, 1, 1, 1, 1)

        match_grid.attach(Gtk.Label(label=t("dlg.app_exe_path"), xalign=0.0), 0, 2, 1, 1)
        self._exe_entry = Gtk.Entry()
        self._exe_entry.set_hexpand(True)
        self._exe_entry.set_placeholder_text("/usr/bin/firefox")
        self._exe_entry.connect("changed", lambda _e: self._validate())
        match_grid.attach(self._exe_entry, 1, 2, 1, 1)
        root.append(match_grid)

        self._err_lbl = Gtk.Label(xalign=0.0, wrap=True)
        self._err_lbl.add_css_class("wg-danger")
        self._err_lbl.set_visible(False)
        root.append(self._err_lbl)

        spacer = Gtk.Box()
        spacer.set_vexpand(True)
        root.append(spacer)

        # Bottom OK / Cancel
        btn_row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
        btn_row.set_halign(Gtk.Align.END)
        cancel_btn = Gtk.Button(label=t("common.cancel"))
        cancel_btn.add_css_class("wg-btn")
        cancel_btn.connect("clicked", lambda _b: self.close())
        self._ok_btn = Gtk.Button(label=t("common.ok"))
        self._ok_btn.add_css_class("wg-btn-primary")
        self._ok_btn.connect("clicked", self._on_ok_clicked)
        btn_row.append(cancel_btn)
        btn_row.append(self._ok_btn)
        root.append(btn_row)

        self.set_child(root)

        key_ctrl = Gtk.EventControllerKey()
        key_ctrl.connect("key-pressed", self._on_esc_key)
        self.add_controller(key_ctrl)

        if initial_app:
            self._name_entry.set_text(str(initial_app.get("name", "")))
            self._icon_entry.set_text(str(initial_app.get("icon_name", "application-x-executable")))
            match = initial_app.get("match") or {}
            self._appid_entry.set_text(str(match.get("app_id", "")))
            self._wmclass_entry.set_text(str(match.get("wm_class", "")))
            self._exe_entry.set_text(str(match.get("exe_path", "")))
        else:
            self._icon_entry.set_text("application-x-executable")

        self._validate()

    def _set_banner(self, text: str, kind: str = "info") -> None:
        self._banner.remove_css_class("wg-info-banner")
        self._banner.remove_css_class("wg-warn-banner")
        self._banner.remove_css_class("wg-error-banner")
        if not text:
            self._banner.set_visible(False)
            return
        self._banner.add_css_class(f"wg-{kind}-banner")
        self._banner.set_text(text)
        self._banner.set_visible(True)

    def _on_icon_changed(self, _entry: Gtk.Entry) -> None:
        name = self._icon_entry.get_text().strip() or "application-x-executable"
        if os.path.isabs(name) and os.path.isfile(name):
            self._icon_preview.set_from_file(name)
        else:
            self._icon_preview.set_from_icon_name(name)

    def _on_pick_window(self, _btn: Gtk.Button) -> None:
        ok, _ver = self._dbus.ping_shell()
        if not ok:
            self._set_banner(t("dlg.app_shell_offline"), "warn")
            return
        self._pick_btn.set_sensitive(False)
        self._set_banner(t("dlg.app_picking"), "info")
        self._dbus.pick_window_async(self._on_pick_window_done)

    def _on_pick_window_done(self, ctx: dict[str, Any] | None, err: str) -> None:
        self._pick_btn.set_sensitive(True)
        if ctx is None:
            self._set_banner(t("dlg.app_shell_offline") if err else t("dlg.app_pick_cancelled"), "warn")
            return
        if ctx.get("cancelled"):
            self._set_banner(t("dlg.app_pick_cancelled"), "info")
            return

        app_id = str(ctx.get("app_id", "")).removesuffix(".desktop")
        wm_class = str(ctx.get("wm_class", ""))
        exe_path = str(ctx.get("exe_path", ""))
        display = str(ctx.get("display_name", "") or wm_class or os.path.basename(exe_path) or app_id)
        icon_name = str(ctx.get("icon_name", "") or "application-x-executable")

        self._name_entry.set_text(display)
        self._icon_entry.set_text(icon_name)
        self._appid_entry.set_text(app_id)
        self._wmclass_entry.set_text(wm_class)
        self._exe_entry.set_text(exe_path)
        self._set_banner(t("dlg.app_pick_done", name=display), "info")
        self._validate()

    def _on_choose_installed(self, _btn: Gtk.Button) -> None:
        chooser = _InstalledAppsChooser(self, on_selected=self._on_desktop_app_picked)
        chooser.present()

    def _on_desktop_app_picked(self, info: dict[str, str]) -> None:
        self._name_entry.set_text(info["name"])
        self._icon_entry.set_text(info["icon_name"])
        self._appid_entry.set_text(info["app_id"])
        self._wmclass_entry.set_text(info["wm_class"])
        self._exe_entry.set_text(info["exe_path"])
        self._set_banner("", "info")
        self._validate()

    def _on_browse_exe(self, _btn: Gtk.Button) -> None:
        dialog = Gtk.FileDialog(title=t("dlg.app_exe_dialog_title"))
        dialog.open(self, None, self._on_exe_chosen)

    def _on_exe_chosen(self, dialog: Gtk.FileDialog, res: Gio.AsyncResult) -> None:
        try:
            gfile = dialog.open_finish(res)
        except GLib.Error:
            return
        if not gfile or not gfile.get_path():
            return
        path = gfile.get_path()
        self._exe_entry.set_text(path)
        if not self._name_entry.get_text().strip():
            self._name_entry.set_text(Path(path).stem.capitalize())
        self._validate()

    def _validate(self) -> bool:
        name = self._name_entry.get_text().strip()
        has_match = any(
            e.get_text().strip()
            for e in (self._appid_entry, self._wmclass_entry, self._exe_entry)
        )
        ok = bool(name and has_match)
        self._ok_btn.set_sensitive(ok)
        self._err_lbl.set_visible(not ok and bool(name or has_match))
        if not ok:
            self._err_lbl.set_text(t("dlg.app_validation_err"))
        return ok

    def _on_ok_clicked(self, _btn: Gtk.Button) -> None:
        if not self._validate():
            return
        payload = {
            "name": self._name_entry.get_text().strip(),
            "icon_name": self._icon_entry.get_text().strip() or "application-x-executable",
            "match": {
                "app_id": self._appid_entry.get_text().strip(),
                "wm_class": self._wmclass_entry.get_text().strip(),
                "exe_path": self._exe_entry.get_text().strip(),
            },
        }
        if self._on_accept:
            self._on_accept(payload)
        self.close()

    def _on_esc_key(
        self, _ctrl: Gtk.EventControllerKey, keyval: int, _kc: int, _state: Gdk.ModifierType
    ) -> bool:
        if keyval == Gdk.KEY_Escape:
            self.close()
            return True
        return False


class _InstalledAppsChooser(Gtk.Window):
    """Lightweight searchable list of installed XDG .desktop applications via Gio.AppInfo."""

    def __init__(
        self,
        parent: Gtk.Window,
        on_selected: Callable[[dict[str, str]], None],
    ) -> None:
        super().__init__(modal=True, transient_for=parent)
        self.add_css_class("wg-dialog")
        self.set_title(t("dlg.app_installed_title"))
        self.set_default_size(400, 420)
        self._on_selected = on_selected

        root = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8)
        root.set_margin_top(10)
        root.set_margin_bottom(10)
        root.set_margin_start(10)
        root.set_margin_end(10)

        self._search = Gtk.Entry()
        self._search.set_placeholder_text(t("dlg.app_search_placeholder"))
        self._search.connect("changed", self._on_filter_changed)
        root.append(self._search)

        self._listbox = Gtk.ListBox()
        self._listbox.add_css_class("wg-list")
        self._listbox.set_selection_mode(Gtk.SelectionMode.SINGLE)
        self._listbox.connect("row-activated", self._on_row_activated)

        scroll = Gtk.ScrolledWindow()
        scroll.add_css_class("wg-code-frame")
        scroll.set_vexpand(True)
        scroll.set_child(self._listbox)
        root.append(scroll)

        btn_row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
        btn_row.set_halign(Gtk.Align.END)
        cancel = Gtk.Button(label=t("common.cancel"))
        cancel.add_css_class("wg-btn")
        cancel.connect("clicked", lambda _b: self.close())
        ok = Gtk.Button(label=t("common.ok"))
        ok.add_css_class("wg-btn-primary")
        ok.connect("clicked", self._on_ok)
        btn_row.append(cancel)
        btn_row.append(ok)
        root.append(btn_row)

        self.set_child(root)
        self._entries: list[dict[str, str]] = self._scan_desktop_apps()
        self._populate("")

    @staticmethod
    def _scan_desktop_apps() -> list[dict[str, str]]:
        items: list[dict[str, str]] = []
        seen: set[str] = set()
        try:
            all_apps = Gio.AppInfo.get_all()
        except Exception:
            all_apps = []

        for app in all_apps:
            if not app.should_show():
                continue
            raw_id = app.get_id() or ""
            app_id = raw_id.removesuffix(".desktop")
            if not app_id or app_id in seen:
                continue
            seen.add(app_id)
            name = app.get_display_name() or app.get_name() or app_id
            exe = app.get_executable() or ""
            icon_obj = app.get_icon()
            icon_name = "application-x-executable"
            if isinstance(icon_obj, Gio.ThemedIcon):
                names = icon_obj.get_names()
                if names:
                    icon_name = names[0]
            wm_class = ""
            if isinstance(app, Gio.DesktopAppInfo):
                wm_class = app.get_startup_wm_class() or ""
            items.append({
                "name": name,
                "app_id": app_id,
                "wm_class": wm_class,
                "exe_path": exe if os.path.isabs(exe) else "",
                "icon_name": icon_name,
            })

        items.sort(key=lambda x: x["name"].lower())
        return items

    def _populate(self, query: str) -> None:
        while True:
            row = self._listbox.get_first_child()
            if row is None:
                break
            self._listbox.remove(row)
        q = query.strip().lower()
        for info in self._entries:
            if q and q not in info["name"].lower() and q not in info["app_id"].lower():
                continue
            row = Gtk.ListBoxRow()
            row._app_info = info  # type: ignore[attr-defined]
            box = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
            img = Gtk.Image.new_from_icon_name(info["icon_name"])
            img.set_pixel_size(20)
            col = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=1)
            lbl_name = Gtk.Label(label=info["name"], xalign=0.0)
            lbl_id = Gtk.Label(label=info["app_id"], xalign=0.0)
            lbl_id.add_css_class("wg-muted")
            col.append(lbl_name)
            col.append(lbl_id)
            box.append(img)
            box.append(col)
            row.set_child(box)
            self._listbox.append(row)

    def _on_filter_changed(self, _entry: Gtk.Entry) -> None:
        self._populate(self._search.get_text())

    def _on_row_activated(self, _lb: Gtk.ListBox, row: Gtk.ListBoxRow) -> None:
        info = getattr(row, "_app_info", None)
        if info:
            self._on_selected(info)
            self.close()

    def _on_ok(self, _btn: Gtk.Button) -> None:
        row = self._listbox.get_selected_row()
        if row is not None:
            info = getattr(row, "_app_info", None)
            if info:
                self._on_selected(info)
                self.close()
