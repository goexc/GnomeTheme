"""All 12 WGestures command parameter editor views + ShortcutRecordButton + CommandEditorPanel.

Strictly implements Contract 4.3 lossless JSON <-> GTK 4.16 widget roundtrip.
"""

from __future__ import annotations

from typing import Any, Callable

import gi

gi.require_version("Gtk", "4.0")
gi.require_version("Gdk", "4.0")
from gi.repository import Gdk, Gio, GLib, Gtk

from .config_store import (
    ALL_COMMAND_TYPES,
    WEB_SEARCH_PRESETS,
    WINDOW_CONTROL_OPS,
    default_command_for_type,
    format_hotkey_label,
    normalize_command,
)
from .i18n import t

# ---------------------------------------------------------------------------
# Keyval -> Canonical Key Name Mapping
# ---------------------------------------------------------------------------

_MODIFIER_KEYVALS = {
    Gdk.KEY_Control_L, Gdk.KEY_Control_R,
    Gdk.KEY_Shift_L, Gdk.KEY_Shift_R,
    Gdk.KEY_Alt_L, Gdk.KEY_Alt_R, Gdk.KEY_Meta_L, Gdk.KEY_Meta_R,
    Gdk.KEY_Super_L, Gdk.KEY_Super_R,
    Gdk.KEY_Hyper_L, Gdk.KEY_Hyper_R,
    Gdk.KEY_ISO_Level3_Shift, Gdk.KEY_Caps_Lock, Gdk.KEY_Num_Lock,
}

_SPECIAL_KEYVAL_NAMES: dict[int, str] = {
    Gdk.KEY_Return: "Return",
    Gdk.KEY_KP_Enter: "Return",
    Gdk.KEY_Tab: "Tab",
    Gdk.KEY_ISO_Left_Tab: "Tab",
    Gdk.KEY_Escape: "Escape",
    Gdk.KEY_BackSpace: "BackSpace",
    Gdk.KEY_Delete: "Delete",
    Gdk.KEY_Insert: "Insert",
    Gdk.KEY_Home: "Home",
    Gdk.KEY_End: "End",
    Gdk.KEY_Page_Up: "Page_Up",
    Gdk.KEY_Page_Down: "Page_Down",
    Gdk.KEY_Left: "Left",
    Gdk.KEY_Right: "Right",
    Gdk.KEY_Up: "Up",
    Gdk.KEY_Down: "Down",
    Gdk.KEY_space: "Space",
    Gdk.KEY_Print: "Print",
    Gdk.KEY_Pause: "Pause",
    Gdk.KEY_equal: "Equal",
    Gdk.KEY_plus: "Equal",
    Gdk.KEY_minus: "Minus",
    Gdk.KEY_underscore: "Minus",
    Gdk.KEY_bracketleft: "BracketLeft",
    Gdk.KEY_bracketright: "BracketRight",
    Gdk.KEY_comma: "Comma",
    Gdk.KEY_period: "Period",
    Gdk.KEY_slash: "Slash",
    Gdk.KEY_backslash: "Backslash",
    Gdk.KEY_semicolon: "Semicolon",
    Gdk.KEY_apostrophe: "Apostrophe",
    Gdk.KEY_grave: "Grave",
}

for _fn in range(1, 13):
    _kv = getattr(Gdk, f"KEY_F{_fn}", None)
    if _kv is not None:
        _SPECIAL_KEYVAL_NAMES[_kv] = f"F{_fn}"

for _xf in (
    "XF86AudioPlay",
    "XF86AudioPause",
    "XF86AudioStop",
    "XF86AudioPrev",
    "XF86AudioNext",
    "XF86AudioRaiseVolume",
    "XF86AudioLowerVolume",
    "XF86AudioMute",
):
    _kv = getattr(Gdk, f"KEY_{_xf}", None)
    if _kv is not None:
        _SPECIAL_KEYVAL_NAMES[_kv] = _xf


def keyval_to_canonical_name(keyval: int) -> str | None:
    """Convert a GDK keyval into canonical key name used by Contract 4.3."""
    if keyval in _MODIFIER_KEYVALS:
        return None
    if keyval in _SPECIAL_KEYVAL_NAMES:
        return _SPECIAL_KEYVAL_NAMES[keyval]
    if Gdk.KEY_a <= keyval <= Gdk.KEY_z:
        return chr(ord("A") + (keyval - Gdk.KEY_a))
    if Gdk.KEY_A <= keyval <= Gdk.KEY_Z:
        return chr(keyval)
    if Gdk.KEY_0 <= keyval <= Gdk.KEY_9:
        return chr(keyval)
    name = Gdk.keyval_name(keyval)
    if name:
        return name
    return None


def state_to_mods(state: Gdk.ModifierType) -> list[str]:
    mods: list[str] = []
    if state & Gdk.ModifierType.CONTROL_MASK:
        mods.append("ctrl")
    if state & Gdk.ModifierType.SHIFT_MASK:
        mods.append("shift")
    if state & Gdk.ModifierType.ALT_MASK:
        mods.append("alt")
    if state & Gdk.ModifierType.SUPER_MASK:
        mods.append("super")
    return mods


# ---------------------------------------------------------------------------
# Reusable ShortcutRecordButton
# ---------------------------------------------------------------------------

class ShortcutRecordButton(Gtk.Box):
    """Click-to-record hotkey widget with optional Special-key menu & Clear button."""

    _SPECIAL_PRESETS: tuple[tuple[str, list[str], list[str]], ...] = (
        ("Super", ["super"], []),
        ("Super+D", ["super"], ["D"]),
        ("Super+Tab", ["super"], ["Tab"]),
        ("Alt+Tab", ["alt"], ["Tab"]),
        ("Alt+F4", ["alt"], ["F4"]),
        ("Ctrl+Alt+Left", ["ctrl", "alt"], ["Left"]),
        ("Ctrl+Alt+Right", ["ctrl", "alt"], ["Right"]),
        ("Escape", [], ["Escape"]),
        ("Print", [], ["Print"]),
        ("XF86AudioPlay", [], ["XF86AudioPlay"]),
        ("XF86AudioPrev", [], ["XF86AudioPrev"]),
        ("XF86AudioNext", [], ["XF86AudioNext"]),
    )

    def __init__(
        self,
        on_changed: Callable[[list[str], list[str]], None] | None = None,
        single_key: bool = False,
        show_special_menu: bool = True,
    ) -> None:
        super().__init__(orientation=Gtk.Orientation.HORIZONTAL, spacing=4)
        self._on_changed = on_changed
        self._single_key = single_key
        self._recording = False
        self._mods: list[str] = []
        self._keys: list[str] = []

        self._record_btn = Gtk.Button()
        self._record_btn.add_css_class("wg-hotkey-btn")
        self._record_btn.set_hexpand(True)
        self._record_btn.connect("clicked", self._on_record_clicked)
        self.append(self._record_btn)

        key_ctrl = Gtk.EventControllerKey()
        key_ctrl.connect("key-pressed", self._on_key_pressed)
        self._record_btn.add_controller(key_ctrl)

        focus_ctrl = Gtk.EventControllerFocus()
        focus_ctrl.connect("leave", self._on_focus_leave)
        self._record_btn.add_controller(focus_ctrl)

        self._special_btn: Gtk.MenuButton | None = None
        if show_special_menu:
            self._special_btn = Gtk.MenuButton()
            self._special_btn.add_css_class("wg-menubtn")
            popover = Gtk.Popover()
            pop_box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=2)
            for label, mods, keys in self._SPECIAL_PRESETS:
                if self._single_key and not keys:
                    continue
                item = Gtk.Button(label=label)
                item.add_css_class("wg-menu-item")
                item.set_halign(Gtk.Align.FILL)
                item.connect(
                    "clicked",
                    self._on_special_chosen,
                    list(mods),
                    list(keys),
                    popover,
                )
                pop_box.append(item)
            popover.set_child(pop_box)
            self._special_btn.set_popover(popover)
            self.append(self._special_btn)

        self._clear_btn = Gtk.Button(label="×")
        self._clear_btn.add_css_class("wg-btn")
        self._clear_btn.add_css_class("wg-btn-compact")
        self._clear_btn.connect("clicked", self._on_clear_clicked)
        self.append(self._clear_btn)

        self.retranslate()

    def set_hotkey(self, mods: list[str], keys: list[str]) -> None:
        self._recording = False
        self._record_btn.remove_css_class("recording")
        self._mods = [m for m in ("ctrl", "shift", "alt", "super") if m in mods]
        self._keys = [str(k) for k in keys if str(k)]
        if self._single_key and len(self._keys) > 1:
            self._keys = [self._keys[0]]
        self._update_label()

    def get_hotkey(self) -> tuple[list[str], list[str]]:
        return list(self._mods), list(self._keys)

    def set_pause_hotkey(self, data: dict[str, Any]) -> None:
        mods = data.get("mods", []) if isinstance(data, dict) else []
        key = str(data.get("key", "")) if isinstance(data, dict) else ""
        self.set_hotkey(list(mods), [key] if key else [])

    def get_pause_hotkey(self) -> dict[str, Any]:
        return {"mods": list(self._mods), "key": self._keys[0] if self._keys else ""}

    def retranslate(self) -> None:
        self._clear_btn.set_tooltip_text(t("common.clear"))
        if self._special_btn is not None:
            self._special_btn.set_label(t("cmdview.hotkey_quick"))
        self._update_label()

    def _update_label(self) -> None:
        if self._recording:
            self._record_btn.set_label(t("cmdview.hotkey_prompt"))
            return
        text = format_hotkey_label(self._mods, self._keys, t("cmdview.hotkey_empty"))
        self._record_btn.set_label(text)

    def _on_record_clicked(self, _btn: Gtk.Button) -> None:
        self._recording = not self._recording
        if self._recording:
            self._record_btn.add_css_class("recording")
            self._record_btn.grab_focus()
        else:
            self._record_btn.remove_css_class("recording")
        self._update_label()

    def _on_focus_leave(self, _ctrl: Gtk.EventControllerFocus) -> None:
        if self._recording:
            self._recording = False
            self._record_btn.remove_css_class("recording")
            self._update_label()

    def _on_key_pressed(
        self,
        _ctrl: Gtk.EventControllerKey,
        keyval: int,
        _keycode: int,
        state: Gdk.ModifierType,
    ) -> bool:
        if not self._recording:
            return False

        mods = state_to_mods(state)
        if keyval == Gdk.KEY_Escape and not mods:
            self._recording = False
            self._record_btn.remove_css_class("recording")
            self._update_label()
            return True

        key_name = keyval_to_canonical_name(keyval)
        if key_name is None:
            return True

        self._mods = mods
        self._keys = [key_name]
        self._recording = False
        self._record_btn.remove_css_class("recording")
        self._update_label()
        if self._on_changed:
            self._on_changed(list(self._mods), list(self._keys))
        return True

    def _on_special_chosen(
        self,
        _btn: Gtk.Button,
        mods: list[str],
        keys: list[str],
        popover: Gtk.Popover,
    ) -> None:
        popover.popdown()
        self.set_hotkey(mods, keys)
        if self._on_changed:
            self._on_changed(list(self._mods), list(self._keys))

    def _on_clear_clicked(self, _btn: Gtk.Button) -> None:
        self.set_hotkey([], [])
        if self._on_changed:
            self._on_changed([], [])


# ---------------------------------------------------------------------------
# Base Class for 12 Command Views
# ---------------------------------------------------------------------------

class BaseCommandView(Gtk.Box):
    """Base contract for every command parameter sub-panel."""

    command_type: str = "do_nothing"

    def __init__(self, on_changed: Callable[[], None]) -> None:
        super().__init__(orientation=Gtk.Orientation.VERTICAL, spacing=6)
        self._on_changed = on_changed
        self._loading = False

    def _emit_changed(self) -> None:
        if not self._loading:
            self._on_changed()

    def load(self, cmd: dict[str, Any]) -> None:
        raise NotImplementedError

    def dump(self) -> dict[str, Any]:
        raise NotImplementedError

    def retranslate(self) -> None:
        pass


# ---------------------------------------------------------------------------
# 1. HotKeyCommandView
# ---------------------------------------------------------------------------

class HotKeyCommandView(BaseCommandView):
    command_type = "hotkey"

    def __init__(self, on_changed: Callable[[], None]) -> None:
        super().__init__(on_changed)
        row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
        self._lbl = Gtk.Label(xalign=0.0)
        self._lbl.set_size_request(96, -1)
        self._recorder = ShortcutRecordButton(on_changed=self._on_hotkey_changed)
        self._recorder.set_hexpand(True)
        row.append(self._lbl)
        row.append(self._recorder)
        self.append(row)

        self._hint = Gtk.Label(xalign=0.0, wrap=True)
        self._hint.add_css_class("wg-muted")
        self.append(self._hint)
        self.retranslate()

    def _on_hotkey_changed(self, _mods: list[str], _keys: list[str]) -> None:
        self._emit_changed()

    def load(self, cmd: dict[str, Any]) -> None:
        c = normalize_command(cmd)
        self._loading = True
        self._recorder.set_hotkey(c.get("mods", []), c.get("keys", []))
        self._loading = False

    def dump(self) -> dict[str, Any]:
        mods, keys = self._recorder.get_hotkey()
        return {"type": "hotkey", "mods": mods, "keys": keys}

    def retranslate(self) -> None:
        self._lbl.set_text(t("cmdview.hotkey_label"))
        self._hint.set_text(t("cmdview.hotkey_hint"))
        self._recorder.retranslate()


# ---------------------------------------------------------------------------
# 2. SendTextCommandView
# ---------------------------------------------------------------------------

class SendTextCommandView(BaseCommandView):
    command_type = "send_text"

    def __init__(self, on_changed: Callable[[], None]) -> None:
        super().__init__(on_changed)
        top = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=6)
        self._lbl = Gtk.Label(xalign=0.0)
        self._lbl.set_hexpand(True)
        top.append(self._lbl)

        for token in ("{enter}", "{tab}", "{esc}", "{sleep 100}"):
            chip = Gtk.Button(label=token)
            chip.add_css_class("wg-btn")
            chip.add_css_class("wg-btn-compact")
            chip.connect("clicked", self._insert_token, token)
            top.append(chip)
        self.append(top)

        self._textview = Gtk.TextView()
        self._textview.add_css_class("wg-code-editor")
        self._textview.set_wrap_mode(Gtk.WrapMode.WORD_CHAR)
        self._textview.set_left_margin(6)
        self._textview.set_right_margin(6)
        self._textview.set_top_margin(4)
        self._textview.set_bottom_margin(4)
        self._buffer = self._textview.get_buffer()
        self._buffer.connect("changed", lambda _b: self._emit_changed())

        scroll = Gtk.ScrolledWindow()
        scroll.add_css_class("wg-code-frame")
        scroll.set_min_content_height(62)
        scroll.set_max_content_height(92)
        scroll.set_child(self._textview)
        self.append(scroll)

        self._hint = Gtk.Label(xalign=0.0, wrap=True)
        self._hint.add_css_class("wg-muted")
        self.append(self._hint)
        self.retranslate()

    def _insert_token(self, _btn: Gtk.Button, token: str) -> None:
        self._buffer.insert_at_cursor(token)
        self._textview.grab_focus()

    def load(self, cmd: dict[str, Any]) -> None:
        c = normalize_command(cmd)
        self._loading = True
        self._buffer.set_text(c.get("text", ""))
        self._loading = False

    def dump(self) -> dict[str, Any]:
        start, end = self._buffer.get_bounds()
        return {"type": "send_text", "text": self._buffer.get_text(start, end, True)}

    def retranslate(self) -> None:
        self._lbl.set_text(t("cmdview.sendtext_label"))
        self._hint.set_text(t("cmdview.sendtext_hint"))


# ---------------------------------------------------------------------------
# 3. WindowControlCommandView
# ---------------------------------------------------------------------------

class WindowControlCommandView(BaseCommandView):
    command_type = "window_control"

    def __init__(self, on_changed: Callable[[], None]) -> None:
        super().__init__(on_changed)
        row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
        self._lbl = Gtk.Label(xalign=0.0)
        self._lbl.set_size_request(96, -1)
        self._dropdown = Gtk.DropDown()
        self._dropdown.set_hexpand(True)
        self._dropdown.connect("notify::selected", lambda _d, _p: self._emit_changed())
        row.append(self._lbl)
        row.append(self._dropdown)
        self.append(row)
        self.retranslate()

    def load(self, cmd: dict[str, Any]) -> None:
        c = normalize_command(cmd)
        op = c.get("op", "maximize_restore")
        idx = WINDOW_CONTROL_OPS.index(op) if op in WINDOW_CONTROL_OPS else 0
        self._loading = True
        self._dropdown.set_selected(idx)
        self._loading = False

    def dump(self) -> dict[str, Any]:
        idx = self._dropdown.get_selected()
        op = WINDOW_CONTROL_OPS[idx] if 0 <= idx < len(WINDOW_CONTROL_OPS) else "maximize_restore"
        return {"type": "window_control", "op": op}

    def retranslate(self) -> None:
        saved = self._dropdown.get_selected()
        if saved == Gtk.INVALID_LIST_POSITION or saved >= len(WINDOW_CONTROL_OPS):
            saved = 0
        self._loading = True
        self._lbl.set_text(t("cmdview.winop_label"))
        model = Gtk.StringList.new([t(f"cmdview.winop_{op}") for op in WINDOW_CONTROL_OPS])
        self._dropdown.set_model(model)
        self._dropdown.set_selected(saved)
        self._loading = False


# ---------------------------------------------------------------------------
# 4. TaskSwitcherCommandView
# ---------------------------------------------------------------------------

class TaskSwitcherCommandView(BaseCommandView):
    command_type = "task_switcher"

    def __init__(self, on_changed: Callable[[], None]) -> None:
        super().__init__(on_changed)
        self._desc = Gtk.Label(xalign=0.0, wrap=True)
        self._desc.add_css_class("wg-muted")
        self.append(self._desc)
        self.retranslate()

    def load(self, _cmd: dict[str, Any]) -> None:
        pass

    def dump(self) -> dict[str, Any]:
        return {"type": "task_switcher"}

    def retranslate(self) -> None:
        self._desc.set_text(t("cmdview.task_switcher_desc"))


# ---------------------------------------------------------------------------
# 5. AudioVolumeCommandView
# ---------------------------------------------------------------------------

class AudioVolumeCommandView(BaseCommandView):
    command_type = "audio_volume"

    def __init__(self, on_changed: Callable[[], None]) -> None:
        super().__init__(on_changed)
        row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
        self._lbl = Gtk.Label(xalign=0.0)
        self._lbl.set_size_request(110, -1)
        adj = Gtk.Adjustment(value=4, lower=1, upper=50, step_increment=1, page_increment=5)
        self._spin = Gtk.SpinButton(adjustment=adj, digits=0)
        self._spin.set_numeric(True)
        self._spin.connect("value-changed", lambda _s: self._emit_changed())
        unit = Gtk.Label(label="%")
        unit.add_css_class("wg-muted")
        row.append(self._lbl)
        row.append(self._spin)
        row.append(unit)
        self.append(row)

        self._desc = Gtk.Label(xalign=0.0, wrap=True)
        self._desc.add_css_class("wg-muted")
        self.append(self._desc)
        self.retranslate()

    def load(self, cmd: dict[str, Any]) -> None:
        c = normalize_command(cmd)
        self._loading = True
        self._spin.set_value(int(c.get("delta", 4)))
        self._loading = False

    def dump(self) -> dict[str, Any]:
        return {"type": "audio_volume", "delta": int(self._spin.get_value())}

    def retranslate(self) -> None:
        self._lbl.set_text(t("cmdview.volume_delta"))
        self._desc.set_text(t("cmdview.volume_desc"))


# ---------------------------------------------------------------------------
# 6. WebSearchCommandView
# ---------------------------------------------------------------------------

class WebSearchCommandView(BaseCommandView):
    command_type = "web_search"

    def __init__(self, on_changed: Callable[[], None]) -> None:
        super().__init__(on_changed)
        grid = Gtk.Grid(column_spacing=8, row_spacing=5)

        self._lbl_preset = Gtk.Label(xalign=0.0)
        self._preset_dd = Gtk.DropDown()
        self._preset_dd.set_hexpand(True)
        self._preset_dd.connect("notify::selected", self._on_preset_selected)
        grid.attach(self._lbl_preset, 0, 0, 1, 1)
        grid.attach(self._preset_dd, 1, 0, 1, 1)

        self._lbl_name = Gtk.Label(xalign=0.0)
        self._name_entry = Gtk.Entry()
        self._name_entry.set_hexpand(True)
        self._name_entry.connect("changed", lambda _e: self._emit_changed())
        grid.attach(self._lbl_name, 2, 0, 1, 1)
        grid.attach(self._name_entry, 3, 0, 1, 1)

        self._lbl_url = Gtk.Label(xalign=0.0)
        self._url_entry = Gtk.Entry()
        self._url_entry.set_hexpand(True)
        self._url_entry.connect("changed", self._on_url_typed)
        grid.attach(self._lbl_url, 0, 1, 1, 1)
        grid.attach(self._url_entry, 1, 1, 3, 1)

        self._lbl_browser = Gtk.Label(xalign=0.0)
        browser_box = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=4)
        self._browser_entry = Gtk.Entry()
        self._browser_entry.set_hexpand(True)
        self._browser_entry.connect("changed", lambda _e: self._emit_changed())
        self._browse_btn = Gtk.Button()
        self._browse_btn.add_css_class("wg-btn")
        self._browse_btn.connect("clicked", self._on_browse_browser)
        browser_box.append(self._browser_entry)
        browser_box.append(self._browse_btn)
        grid.attach(self._lbl_browser, 0, 2, 1, 1)
        grid.attach(browser_box, 1, 2, 3, 1)

        self.append(grid)

        self._hint = Gtk.Label(xalign=0.0, wrap=True)
        self._hint.add_css_class("wg-muted")
        self.append(self._hint)
        self.retranslate()

    def _on_preset_selected(self, _dd: Gtk.DropDown, _pspec: Any) -> None:
        if self._loading:
            return
        idx = self._preset_dd.get_selected()
        if 0 <= idx < len(WEB_SEARCH_PRESETS):
            name, tmpl = WEB_SEARCH_PRESETS[idx]
            self._loading = True
            self._name_entry.set_text(name)
            self._url_entry.set_text(tmpl)
            self._loading = False
            self._emit_changed()

    def _on_url_typed(self, _entry: Gtk.Entry) -> None:
        if self._loading:
            return
        url = self._url_entry.get_text().strip()
        match_idx = len(WEB_SEARCH_PRESETS)  # Custom
        for i, (_n, tmpl) in enumerate(WEB_SEARCH_PRESETS):
            if url == tmpl:
                match_idx = i
                break
        if self._preset_dd.get_selected() != match_idx:
            self._loading = True
            self._preset_dd.set_selected(match_idx)
            self._loading = False
        self._emit_changed()

    def _on_browse_browser(self, _btn: Gtk.Button) -> None:
        dialog = Gtk.FileDialog(title=t("cmdview.file_dialog_title"))
        parent = self.get_root()
        win = parent if isinstance(parent, Gtk.Window) else None
        dialog.open(win, None, self._on_file_picked)

    def _on_file_picked(self, dialog: Gtk.FileDialog, res: Gio.AsyncResult) -> None:
        try:
            gfile = dialog.open_finish(res)
        except GLib.Error:
            return
        if gfile and gfile.get_path():
            self._browser_entry.set_text(gfile.get_path())

    def load(self, cmd: dict[str, Any]) -> None:
        c = normalize_command(cmd)
        self._loading = True
        self._name_entry.set_text(c.get("engine_name", "Bing"))
        url = c.get("url_template", "https://www.bing.com/search?q={0}")
        self._url_entry.set_text(url)
        self._browser_entry.set_text(c.get("browser_cmd", ""))
        match_idx = len(WEB_SEARCH_PRESETS)
        for i, (_n, tmpl) in enumerate(WEB_SEARCH_PRESETS):
            if url == tmpl:
                match_idx = i
                break
        self._preset_dd.set_selected(match_idx)
        self._loading = False

    def dump(self) -> dict[str, Any]:
        return {
            "type": "web_search",
            "engine_name": self._name_entry.get_text(),
            "url_template": self._url_entry.get_text(),
            "browser_cmd": self._browser_entry.get_text(),
        }

    def retranslate(self) -> None:
        saved = self._preset_dd.get_selected()
        total = len(WEB_SEARCH_PRESETS) + 1
        if saved == Gtk.INVALID_LIST_POSITION or saved >= total:
            saved = 0
        self._loading = True
        self._lbl_preset.set_text(t("cmdview.web_engine"))
        self._lbl_name.set_text(t("cmdview.web_name"))
        self._lbl_url.set_text(t("cmdview.web_url"))
        self._lbl_browser.set_text(t("cmdview.web_browser"))
        self._browser_entry.set_placeholder_text(t("cmdview.web_browser_placeholder"))
        self._browse_btn.set_label(t("common.browse"))
        self._hint.set_text(t("cmdview.web_url_hint"))
        labels = [name for name, _ in WEB_SEARCH_PRESETS] + [t("cmdview.web_engine_custom")]
        self._preset_dd.set_model(Gtk.StringList.new(labels))
        self._preset_dd.set_selected(saved)
        self._loading = False


# ---------------------------------------------------------------------------
# 7. GotoUrlCommandView
# ---------------------------------------------------------------------------

class GotoUrlCommandView(BaseCommandView):
    command_type = "goto_url"

    def __init__(self, on_changed: Callable[[], None]) -> None:
        super().__init__(on_changed)
        row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
        self._lbl = Gtk.Label(xalign=0.0)
        self._lbl.set_size_request(96, -1)
        self._entry = Gtk.Entry()
        self._entry.set_hexpand(True)
        self._entry.connect("changed", lambda _e: self._emit_changed())
        row.append(self._lbl)
        row.append(self._entry)
        self.append(row)
        self.retranslate()

    def load(self, cmd: dict[str, Any]) -> None:
        c = normalize_command(cmd)
        self._loading = True
        self._entry.set_text(c.get("url", ""))
        self._loading = False

    def dump(self) -> dict[str, Any]:
        return {"type": "goto_url", "url": self._entry.get_text()}

    def retranslate(self) -> None:
        self._lbl.set_text(t("cmdview.url_label"))
        self._entry.set_placeholder_text(t("cmdview.url_placeholder"))


# ---------------------------------------------------------------------------
# 8. OpenFileCommandView
# ---------------------------------------------------------------------------

class OpenFileCommandView(BaseCommandView):
    command_type = "open_file"

    def __init__(self, on_changed: Callable[[], None]) -> None:
        super().__init__(on_changed)
        row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=6)
        self._lbl = Gtk.Label(xalign=0.0)
        self._lbl.set_size_request(112, -1)
        self._entry = Gtk.Entry()
        self._entry.set_hexpand(True)
        self._entry.connect("changed", lambda _e: self._emit_changed())
        self._browse_btn = Gtk.Button()
        self._browse_btn.add_css_class("wg-btn")
        self._browse_btn.connect("clicked", self._on_browse)
        row.append(self._lbl)
        row.append(self._entry)
        row.append(self._browse_btn)
        self.append(row)
        self.retranslate()

    def _on_browse(self, _btn: Gtk.Button) -> None:
        dialog = Gtk.FileDialog(title=t("cmdview.file_dialog_title"))
        parent = self.get_root()
        win = parent if isinstance(parent, Gtk.Window) else None
        dialog.open(win, None, self._on_file_picked)

    def _on_file_picked(self, dialog: Gtk.FileDialog, res: Gio.AsyncResult) -> None:
        try:
            gfile = dialog.open_finish(res)
        except GLib.Error:
            return
        if gfile and gfile.get_path():
            self._entry.set_text(gfile.get_path())

    def load(self, cmd: dict[str, Any]) -> None:
        c = normalize_command(cmd)
        self._loading = True
        self._entry.set_text(c.get("path", ""))
        self._loading = False

    def dump(self) -> dict[str, Any]:
        return {"type": "open_file", "path": self._entry.get_text()}

    def retranslate(self) -> None:
        self._lbl.set_text(t("cmdview.file_label"))
        self._entry.set_placeholder_text(t("cmdview.file_placeholder"))
        self._browse_btn.set_label(t("common.browse"))


# ---------------------------------------------------------------------------
# 9. CmdCommandView
# ---------------------------------------------------------------------------

class CmdCommandView(BaseCommandView):
    command_type = "cmd"

    def __init__(self, on_changed: Callable[[], None]) -> None:
        super().__init__(on_changed)
        self._lbl = Gtk.Label(xalign=0.0)
        self.append(self._lbl)

        self._tv = Gtk.TextView()
        self._tv.add_css_class("wg-code-editor")
        self._tv.set_wrap_mode(Gtk.WrapMode.NONE)
        self._tv.set_left_margin(6)
        self._tv.set_right_margin(6)
        self._tv.set_top_margin(4)
        self._tv.set_bottom_margin(4)
        self._buf = self._tv.get_buffer()
        self._buf.connect("changed", lambda _b: self._emit_changed())

        scroll = Gtk.ScrolledWindow()
        scroll.add_css_class("wg-code-frame")
        scroll.set_min_content_height(64)
        scroll.set_max_content_height(96)
        scroll.set_child(self._tv)
        self.append(scroll)

        opts = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=14)
        self._chk_show = Gtk.CheckButton()
        self._chk_show.connect("toggled", lambda _c: self._emit_changed())
        self._chk_cwd = Gtk.CheckButton()
        self._chk_cwd.connect("toggled", lambda _c: self._emit_changed())
        opts.append(self._chk_show)
        opts.append(self._chk_cwd)
        self.append(opts)

        self._hint = Gtk.Label(xalign=0.0, wrap=True)
        self._hint.add_css_class("wg-muted")
        self.append(self._hint)
        self.retranslate()

    def load(self, cmd: dict[str, Any]) -> None:
        c = normalize_command(cmd)
        self._loading = True
        self._buf.set_text(c.get("code", ""))
        self._chk_show.set_active(bool(c.get("show_window", False)))
        self._chk_cwd.set_active(bool(c.get("auto_working_dir", False)))
        self._loading = False

    def dump(self) -> dict[str, Any]:
        s, e = self._buf.get_bounds()
        return {
            "type": "cmd",
            "code": self._buf.get_text(s, e, True),
            "show_window": self._chk_show.get_active(),
            "auto_working_dir": self._chk_cwd.get_active(),
        }

    def retranslate(self) -> None:
        self._lbl.set_text(t("cmdview.cmd_code"))
        self._chk_show.set_label(t("cmdview.cmd_show_window"))
        self._chk_cwd.set_label(t("cmdview.cmd_auto_cwd"))
        self._hint.set_text(t("cmdview.cmd_hint"))


# ---------------------------------------------------------------------------
# 10. LuaScriptCommandView
# ---------------------------------------------------------------------------

class LuaScriptCommandView(BaseCommandView):
    command_type = "lua_script"

    _FIELDS: tuple[tuple[str, str], ...] = (
        ("script", "cmdview.lua_tab_script"),
        ("init_script", "cmdview.lua_tab_init"),
        ("on_recognized", "cmdview.lua_tab_recognized"),
        ("on_modifier", "cmdview.lua_tab_modifier"),
        ("on_ended", "cmdview.lua_tab_ended"),
    )

    def __init__(self, on_changed: Callable[[], None]) -> None:
        super().__init__(on_changed)
        self._chk_mods = Gtk.CheckButton()
        self._chk_mods.connect("toggled", self._on_mods_toggled)
        self.append(self._chk_mods)

        tab_bar = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=4)
        self._tab_btns: dict[str, Gtk.ToggleButton] = {}
        self._stack = Gtk.Stack()
        self._buffers: dict[str, Gtk.TextBuffer] = {}

        first_btn: Gtk.ToggleButton | None = None
        for field_key, _i18n_key in self._FIELDS:
            btn = Gtk.ToggleButton()
            btn.add_css_class("wg-subtab-btn")
            if first_btn is None:
                first_btn = btn
                btn.set_active(True)
            else:
                btn.set_group(first_btn)
            btn.connect("toggled", self._on_subtab_toggled, field_key)
            tab_bar.append(btn)
            self._tab_btns[field_key] = btn

            tv = Gtk.TextView()
            tv.add_css_class("wg-code-editor")
            tv.set_wrap_mode(Gtk.WrapMode.NONE)
            tv.set_left_margin(6)
            tv.set_right_margin(6)
            tv.set_top_margin(4)
            tv.set_bottom_margin(4)
            buf = tv.get_buffer()
            buf.connect("changed", lambda _b: self._emit_changed())
            self._buffers[field_key] = buf

            scroll = Gtk.ScrolledWindow()
            scroll.add_css_class("wg-code-frame")
            scroll.set_min_content_height(66)
            scroll.set_max_content_height(98)
            scroll.set_child(tv)
            self._stack.add_named(scroll, field_key)

        self.append(tab_bar)
        self.append(self._stack)

        self._hint = Gtk.Label(xalign=0.0, wrap=True)
        self._hint.add_css_class("wg-muted")
        self.append(self._hint)
        self._update_mod_tabs_sensitivity()
        self.retranslate()

    def _on_subtab_toggled(self, btn: Gtk.ToggleButton, field_key: str) -> None:
        if btn.get_active():
            self._stack.set_visible_child_name(field_key)

    def _on_mods_toggled(self, _chk: Gtk.CheckButton) -> None:
        self._update_mod_tabs_sensitivity()
        self._emit_changed()

    def _update_mod_tabs_sensitivity(self) -> None:
        active = self._chk_mods.get_active()
        for key in ("on_recognized", "on_modifier", "on_ended"):
            self._tab_btns[key].set_sensitive(active)
        if not active and self._stack.get_visible_child_name() in ("on_recognized", "on_modifier", "on_ended"):
            self._tab_btns["script"].set_active(True)

    def load(self, cmd: dict[str, Any]) -> None:
        c = normalize_command(cmd)
        self._loading = True
        self._chk_mods.set_active(bool(c.get("handle_modifiers", False)))
        for field_key, _ in self._FIELDS:
            self._buffers[field_key].set_text(str(c.get(field_key, "")))
        self._update_mod_tabs_sensitivity()
        self._loading = False

    def dump(self) -> dict[str, Any]:
        result: dict[str, Any] = {
            "type": "lua_script",
            "handle_modifiers": self._chk_mods.get_active(),
        }
        for field_key, _ in self._FIELDS:
            buf = self._buffers[field_key]
            s, e = buf.get_bounds()
            result[field_key] = buf.get_text(s, e, True)
        return result

    def retranslate(self) -> None:
        self._chk_mods.set_label(t("cmdview.lua_handle_mods"))
        for field_key, i18n_key in self._FIELDS:
            self._tab_btns[field_key].set_label(t(i18n_key))
        self._hint.set_text(t("cmdview.lua_hint"))


# ---------------------------------------------------------------------------
# 11. PauseCommandView & 12. DoNothingCommandView
# ---------------------------------------------------------------------------

class PauseCommandView(BaseCommandView):
    command_type = "pause"

    def __init__(self, on_changed: Callable[[], None]) -> None:
        super().__init__(on_changed)
        self._desc = Gtk.Label(xalign=0.0, wrap=True)
        self._desc.add_css_class("wg-muted")
        self.append(self._desc)
        self.retranslate()

    def load(self, _cmd: dict[str, Any]) -> None:
        pass

    def dump(self) -> dict[str, Any]:
        return {"type": "pause"}

    def retranslate(self) -> None:
        self._desc.set_text(t("cmdview.pause_desc"))


class DoNothingCommandView(BaseCommandView):
    command_type = "do_nothing"

    def __init__(self, on_changed: Callable[[], None]) -> None:
        super().__init__(on_changed)
        self._desc = Gtk.Label(xalign=0.0, wrap=True)
        self._desc.add_css_class("wg-muted")
        self.append(self._desc)
        self.retranslate()

    def load(self, _cmd: dict[str, Any]) -> None:
        pass

    def dump(self) -> dict[str, Any]:
        return {"type": "do_nothing"}

    def retranslate(self) -> None:
        self._desc.set_text(t("cmdview.nothing_desc"))


# ---------------------------------------------------------------------------
# Unified CommandEditorPanel (Reused by Gestures Tab & HotZones Tab)
# ---------------------------------------------------------------------------

COMMAND_VIEW_CLASSES: dict[str, type[BaseCommandView]] = {
    "hotkey": HotKeyCommandView,
    "send_text": SendTextCommandView,
    "window_control": WindowControlCommandView,
    "task_switcher": TaskSwitcherCommandView,
    "audio_volume": AudioVolumeCommandView,
    "web_search": WebSearchCommandView,
    "goto_url": GotoUrlCommandView,
    "open_file": OpenFileCommandView,
    "cmd": CmdCommandView,
    "lua_script": LuaScriptCommandView,
    "pause": PauseCommandView,
    "do_nothing": DoNothingCommandView,
}


class CommandEditorPanel(Gtk.Box):
    """Composite action editor switching cleanly across all 12 CommandViews."""

    def __init__(
        self,
        on_changed: Callable[[dict[str, Any], bool], None] | None = None,
        on_test: Callable[[dict[str, Any]], None] | None = None,
        show_execute_on_modifier: bool = True,
    ) -> None:
        super().__init__(orientation=Gtk.Orientation.VERTICAL, spacing=6)
        self._on_changed = on_changed
        self._on_test = on_test
        self._show_exec_mod = show_execute_on_modifier
        self._loading = False

        # Top control row: Action Type dropdown + Execute-on-modifier + Test button
        top_row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
        self._lbl_type = Gtk.Label(xalign=0.0)
        self._type_dd = Gtk.DropDown()
        self._type_dd.set_size_request(190, -1)
        self._type_dd.connect("notify::selected", self._on_type_selected)
        top_row.append(self._lbl_type)
        top_row.append(self._type_dd)

        self._chk_exec_mod = Gtk.CheckButton()
        self._chk_exec_mod.connect("toggled", lambda _c: self._emit_changed())
        if self._show_exec_mod:
            top_row.append(self._chk_exec_mod)

        spacer = Gtk.Box()
        spacer.set_hexpand(True)
        top_row.append(spacer)

        self._test_status = Gtk.Label()
        self._test_status.add_css_class("wg-muted")
        top_row.append(self._test_status)

        self._test_btn = Gtk.Button()
        self._test_btn.add_css_class("wg-btn")
        self._test_btn.connect("clicked", self._on_test_clicked)
        if self._on_test is not None:
            top_row.append(self._test_btn)

        self.append(top_row)

        # Dynamic view stack for all 12 commands
        self._stack = Gtk.Stack()
        self._stack.set_vhomogeneous(False)
        self._views: dict[str, BaseCommandView] = {}
        for ctype in ALL_COMMAND_TYPES:
            view = COMMAND_VIEW_CLASSES[ctype](self._emit_changed)
            self._views[ctype] = view
            self._stack.add_named(view, ctype)
        self.append(self._stack)

        self.retranslate()
        self.load_command(default_command_for_type("do_nothing"), False)

    def _current_type(self) -> str:
        idx = self._type_dd.get_selected()
        if 0 <= idx < len(ALL_COMMAND_TYPES):
            return ALL_COMMAND_TYPES[idx]
        return "do_nothing"

    def _on_type_selected(self, _dd: Gtk.DropDown, _pspec: Any) -> None:
        ctype = self._current_type()
        self._stack.set_visible_child_name(ctype)
        if not self._loading:
            self._views[ctype].load(default_command_for_type(ctype))
            self._emit_changed()

    def _emit_changed(self) -> None:
        if not self._loading and self._on_changed:
            self._on_changed(self.get_command(), self.get_execute_on_modifier())

    def _on_test_clicked(self, _btn: Gtk.Button) -> None:
        if self._on_test:
            self._on_test(self.get_command())

    def show_test_feedback(self, message: str, is_error: bool = False) -> None:
        self._test_status.set_text(message)
        self._test_status.remove_css_class("wg-danger")
        self._test_status.remove_css_class("wg-muted")
        self._test_status.add_css_class("wg-danger" if is_error else "wg-muted")
        GLib.timeout_add(3000, self._clear_test_feedback)

    def _clear_test_feedback(self) -> bool:
        self._test_status.set_text("")
        return False

    def load_command(self, cmd: dict[str, Any] | None, execute_on_modifier: bool = False) -> None:
        c = normalize_command(cmd)
        ctype = c["type"]
        idx = ALL_COMMAND_TYPES.index(ctype)
        self._loading = True
        self._chk_exec_mod.set_active(bool(execute_on_modifier))
        self._type_dd.set_selected(idx)
        self._stack.set_visible_child_name(ctype)
        self._views[ctype].load(c)
        self._loading = False

    def get_command(self) -> dict[str, Any]:
        ctype = self._current_type()
        return self._views[ctype].dump()

    def get_execute_on_modifier(self) -> bool:
        return self._chk_exec_mod.get_active()

    def set_editable(self, editable: bool) -> None:
        self.set_sensitive(editable)

    def retranslate(self) -> None:
        saved = self._type_dd.get_selected()
        if saved == Gtk.INVALID_LIST_POSITION or saved >= len(ALL_COMMAND_TYPES):
            saved = len(ALL_COMMAND_TYPES) - 1
        self._loading = True
        self._lbl_type.set_text(t("gestures.action_type"))
        self._chk_exec_mod.set_label(t("gestures.execute_on_modifier"))
        self._chk_exec_mod.set_tooltip_text(t("gestures.execute_on_modifier_tip"))
        self._test_btn.set_label(t("common.test"))
        self._type_dd.set_model(Gtk.StringList.new([t(f"cmd.{c}") for c in ALL_COMMAND_TYPES]))
        self._type_dd.set_selected(saved)
        for view in self._views.values():
            view.retranslate()
        self._loading = False
