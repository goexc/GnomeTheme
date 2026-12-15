#!/usr/bin/env python3
"""
Aero7 Glass - Reusable Windows 7 Win32 Native GTK4 Control Primitives

Provides authentic Windows 7 Win32 composite widgets built on Win32MenuPopover
with zero inline Python CSS and full keyboard accessibility:
  - Win32SplitButton(Gtk.Box): Win7 BS_SPLITBUTTON (.aero7-split-btn) combining
    a primary action button, etched vertical divider, and dropdown chevron that
    opens a Win32MenuPopover (with F4 / Alt+Down keyboard support).
  - Win32ComboBox(Gtk.Box): Sharp-corner 0px Win7 CBS_DROPDOWNLIST wrapping a
    button + Win32MenuPopover with Up / Down / Home / End / F4 / Alt+Down and
    first-letter type-ahead cycling even while closed.
  - Win32MenuBarController: Manages (button, popover) menu bar entries so
    hovering over a sibling top-level button while any menu is open immediately
    switches menus, plus Left / Right arrow switching across sibling menus.
"""

from __future__ import annotations

import sys
from pathlib import Path
from typing import Any, Callable, Sequence

import gi

gi.require_version("Gtk", "4.0")
gi.require_version("Gdk", "4.0")

from gi.repository import Gdk, Gtk, Pango  # noqa: E402


def _import_aero7_window() -> Any:
    """Resolve sibling aero7_window whether imported as common.* or flat module."""
    pkg = __package__
    if pkg and f"{pkg}.aero7_window" in sys.modules:
        return sys.modules[f"{pkg}.aero7_window"]
    if "common.aero7_window" in sys.modules:
        return sys.modules["common.aero7_window"]
    if "aero7_window" in sys.modules:
        return sys.modules["aero7_window"]
    if pkg and pkg in sys.modules:
        from . import aero7_window as _mod

        return _mod
    try:
        from common import aero7_window as _mod

        return _mod
    except ImportError:
        common_dir = str(Path(__file__).resolve().parent)
        if common_dir not in sys.path:
            sys.path.insert(0, common_dir)
        import aero7_window as _mod

        return _mod


_a7w = _import_aero7_window()
Win32MenuPopover = _a7w.Win32MenuPopover
make_color_icon = _a7w.make_color_icon


# ---------------------------------------------------------------------------
# Pure Helpers (Testable Without a Live Display)
# ---------------------------------------------------------------------------

def _keyval_to_char(keyval: int) -> str:
    """Convert a GDK keyval into a lowercase printable character, or '' if non-printable."""
    try:
        uni = int(Gdk.keyval_to_unicode(keyval))
        if uni > 0:
            ch = chr(uni)
            if ch.isprintable() and not ch.isspace():
                return ch.lower()
    except Exception:
        pass
    if 0x21 <= keyval <= 0x7E:
        return chr(keyval).lower()
    return ""


def find_next_prefix_match(
    items: Sequence[tuple[str, str]],
    current_index: int,
    char: str,
) -> int | None:
    """
    Find the next item index after `current_index` (wrapping around) whose label
    starts with `char` (case-insensitive). Matches authentic Win32 CBS_DROPDOWNLIST
    first-letter type-ahead cycling.
    """
    n = len(items)
    needle = (char or "").strip().lower()
    if n == 0 or not needle:
        return None
    start = (current_index + 1) % n if 0 <= current_index < n else 0
    for offset in range(n):
        idx = (start + offset) % n
        label = str(items[idx][1]).lstrip().replace("_", "").lower()
        if label.startswith(needle):
            return idx
    return None


def _normalize_combo_items(
    items: Sequence[tuple[str, str] | str] | None,
) -> list[tuple[str, str]]:
    out: list[tuple[str, str]] = []
    if not items:
        return out
    for entry in items:
        if isinstance(entry, tuple) and len(entry) >= 2:
            out.append((str(entry[0]), str(entry[1])))
        else:
            s = str(entry)
            out.append((s, s))
    return out


# ---------------------------------------------------------------------------
# Win32SplitButton: Authentic Win7 BS_SPLITBUTTON (.aero7-split-btn)
# ---------------------------------------------------------------------------

class Win32SplitButton(Gtk.Box):
    """
    Reusable Windows 7 BS_SPLITBUTTON (.aero7-split-btn) combining:
      - Primary clickable button (`self.main_button`)
      - Etched vertical separator (`self.divider`)
      - Dropdown chevron button (`self.drop_button`) opening a Win32MenuPopover
      - Keyboard support: F4 / Alt+Down opens the dropdown menu; Alt+Up / Esc closes it
    """

    def __init__(
        self,
        label: str = "",
        on_clicked: Callable[[], Any] | None = None,
        menu_builder: Callable[[Win32MenuPopover], None] | None = None,
        *,
        icon_name: str | None = None,
        tooltip: str = "",
        drop_tooltip: str = "",
        menu_min_width: int = 160,
        extra_class: str = "",
        button_style: str = "push",
    ) -> None:
        super().__init__(orientation=Gtk.Orientation.HORIZONTAL, spacing=0)
        self.add_css_class("aero7-split-btn")
        if button_style == "push":
            self.add_css_class("aero7-split-btn-push")
        for cls in (extra_class or "").split():
            self.add_css_class(cls)

        self._label_text = label
        self._icon_name = icon_name
        self._on_clicked = on_clicked
        self._menu_builder = menu_builder
        self._menu_min_width = max(0, int(menu_min_width))
        self._active_popover: Win32MenuPopover | None = None

        # Primary clickable portion
        self.main_button = Gtk.Button()
        self.main_button.add_css_class("aero7-split-main")
        if button_style == "push":
            self.main_button.add_css_class("aero7-win7-btn")
        if tooltip:
            self.main_button.set_tooltip_text(tooltip)

        self._main_content = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=6)
        self._main_content.set_halign(Gtk.Align.CENTER)
        self._main_content.set_valign(Gtk.Align.CENTER)

        self._icon_widget: Gtk.Image | None = None
        if icon_name:
            self._icon_widget = make_color_icon(icon_name, 16, "aero7-split-icon")
            self._main_content.append(self._icon_widget)

        self._label_widget = Gtk.Label(label=label, xalign=0.5)
        self._label_widget.add_css_class("aero7-split-label")
        self._label_widget.set_visible(bool(label))
        self._main_content.append(self._label_widget)

        self.main_button.set_child(self._main_content)
        self.main_button.connect("clicked", self._handle_main_clicked)
        self.append(self.main_button)

        # Etched vertical divider
        self.divider = Gtk.Separator(orientation=Gtk.Orientation.VERTICAL)
        self.divider.add_css_class("aero7-split-divider")
        self.append(self.divider)

        # Dropdown chevron button
        self.drop_button = Gtk.Button()
        self.drop_button.add_css_class("aero7-split-drop")
        if button_style == "push":
            self.drop_button.add_css_class("aero7-win7-btn")
        if drop_tooltip:
            self.drop_button.set_tooltip_text(drop_tooltip)
        elif tooltip:
            self.drop_button.set_tooltip_text(tooltip)

        self._arrow_label = Gtk.Label(label="▾")
        self._arrow_label.add_css_class("aero7-split-arrow")
        self.drop_button.set_child(self._arrow_label)
        self.drop_button.connect("clicked", lambda _b: self.toggle_menu())
        self.append(self.drop_button)

        # Keyboard shortcuts (F4 / Alt+Down opens dropdown; Alt+Up closes)
        key_ctrl = Gtk.EventControllerKey()
        key_ctrl.connect("key-pressed", self._on_key_pressed)
        self.add_controller(key_ctrl)

        self.connect("destroy", self._on_destroy)

    def _handle_main_clicked(self, _btn: Gtk.Button) -> None:
        self.close_menu()
        if self._on_clicked is not None:
            self._on_clicked()

    def _on_key_pressed(
        self,
        _ctrl: Gtk.EventControllerKey,
        keyval: int,
        _keycode: int,
        state: Gdk.ModifierType,
    ) -> bool:
        alt_mask = getattr(Gdk.ModifierType, "ALT_MASK", 0) if hasattr(Gdk, "ModifierType") else 0
        is_alt = bool(int(state) & int(alt_mask)) if alt_mask else False
        key_f4 = getattr(Gdk, "KEY_F4", 0xFFC1)
        key_down = getattr(Gdk, "KEY_Down", 0xFF54)
        key_kp_down = getattr(Gdk, "KEY_KP_Down", 0xFF99)
        key_up = getattr(Gdk, "KEY_Up", 0xFF52)
        key_kp_up = getattr(Gdk, "KEY_KP_Up", 0xFF97)

        if keyval == key_f4 or (is_alt and keyval in (key_down, key_kp_down)):
            self.toggle_menu(focus_first=True)
            return True
        if is_alt and keyval in (key_up, key_kp_up) and self.is_menu_open():
            self.close_menu()
            return True
        return False

    def set_label(self, label: str) -> None:
        self._label_text = label
        self._label_widget.set_text(label)
        self._label_widget.set_visible(bool(label))

    def get_label(self) -> str:
        return self._label_text

    def set_icon_name(self, icon_name: str | None) -> None:
        self._icon_name = icon_name
        if self._icon_widget is not None:
            try:
                self._main_content.remove(self._icon_widget)
            except Exception:
                pass
            self._icon_widget = None
        if icon_name:
            self._icon_widget = make_color_icon(icon_name, 16, "aero7-split-icon")
            self._main_content.prepend(self._icon_widget)

    def set_on_clicked(self, callback: Callable[[], Any] | None) -> None:
        self._on_clicked = callback

    def set_menu_builder(self, builder: Callable[[Win32MenuPopover], None] | None) -> None:
        self._menu_builder = builder

    def is_menu_open(self) -> bool:
        pop = self._active_popover
        if pop is None:
            return False
        try:
            return bool(pop.get_visible())
        except Exception:
            return True

    def open_menu(self, *, focus_first: bool = False) -> Win32MenuPopover | None:
        """Build and open the Win32MenuPopover below the split button."""
        if self._menu_builder is None:
            return None
        self.close_menu()
        try:
            width = max(self._menu_min_width, int(self.get_width()))
        except Exception:
            width = self._menu_min_width

        pop = Win32MenuPopover(
            self,
            extra_class="aero7-split-menu",
            min_width=width,
        )
        pop.set_position(Gtk.PositionType.BOTTOM)
        pop.set_halign(Gtk.Align.START)

        try:
            self._menu_builder(pop)
        except Exception:
            try:
                if pop.get_parent() is not None:
                    pop.unparent()
            except Exception:
                pass
            raise

        self._active_popover = pop
        self.add_css_class("menu-open")
        self.drop_button.add_css_class("menu-open")

        def _on_pop_closed(_p: Gtk.Popover) -> None:
            if self._active_popover is pop:
                self._active_popover = None
            self.remove_css_class("menu-open")
            self.drop_button.remove_css_class("menu-open")
            try:
                if pop.get_parent() is not None:
                    pop.unparent()
            except Exception:
                pass

        pop.connect("closed", _on_pop_closed)
        pop.popup()
        if focus_first and hasattr(pop, "focus_first_item"):
            pop.focus_first_item()
        return pop

    def close_menu(self) -> None:
        pop = self._active_popover
        self._active_popover = None
        self.remove_css_class("menu-open")
        self.drop_button.remove_css_class("menu-open")
        if pop is not None:
            try:
                pop.close_submenus()
            except Exception:
                pass
            try:
                pop.popdown()
            except Exception:
                pass
            try:
                if pop.get_parent() is not None:
                    pop.unparent()
            except Exception:
                pass

    def toggle_menu(self, *, focus_first: bool = False) -> None:
        if self.is_menu_open():
            self.close_menu()
        else:
            self.open_menu(focus_first=focus_first)

    def _on_destroy(self, *_args: Any) -> None:
        self.close_menu()


# ---------------------------------------------------------------------------
# Win32ComboBox: Sharp-Corner 0px Win7 CBS_DROPDOWNLIST + Type-Ahead Cycling
# ---------------------------------------------------------------------------

class Win32ComboBox(Gtk.Box):
    """
    Reusable Windows 7 sharp-corner (0px) CBS_DROPDOWNLIST control wrapping a
    button + Win32MenuPopover with full Win32 keyboard navigation:
      - Up / Down / Home / End change selection even while closed
      - F4 / Alt+Down opens or toggles the sharp-corner dropdown list
      - First-letter type-ahead cycling works even when closed (repeated presses
        cycle cleanly through all items starting with that letter)
    """

    def __init__(
        self,
        items: Sequence[tuple[str, str] | str] | None = None,
        *,
        selected_id: str | None = None,
        selected_index: int | None = None,
        on_changed: Callable[[str, str], Any] | None = None,
        placeholder: str = "",
        min_width: int = 140,
        menu_min_width: int | None = None,
        extra_class: str = "",
    ) -> None:
        super().__init__(orientation=Gtk.Orientation.HORIZONTAL, spacing=0)
        self.add_css_class("aero7-win32-combo")
        for cls in (extra_class or "").split():
            self.add_css_class(cls)

        self._items: list[tuple[str, str]] = []
        self._selected_index: int = -1
        self._on_changed = on_changed
        self._placeholder = placeholder
        self._min_width = max(0, int(min_width))
        self._menu_min_width = menu_min_width
        self._active_popover: Win32MenuPopover | None = None

        self.button = Gtk.Button()
        self.button.add_css_class("aero7-win32-combo-btn")
        self.button.add_css_class("aero7-win7-btn")
        self.button.set_hexpand(True)
        if self._min_width > 0:
            self.button.set_size_request(self._min_width, -1)

        inner = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=6)
        inner.set_hexpand(True)

        self.value_label = Gtk.Label(label=placeholder, xalign=0.0)
        self.value_label.add_css_class("aero7-win32-combo-label")
        self.value_label.set_hexpand(True)
        self.value_label.set_ellipsize(Pango.EllipsizeMode.END)
        inner.append(self.value_label)

        self.arrow_label = Gtk.Label(label="▾", xalign=1.0)
        self.arrow_label.add_css_class("aero7-win32-combo-arrow")
        inner.append(self.arrow_label)

        self.button.set_child(inner)
        self.button.connect("clicked", lambda _b: self.toggle_popup(focus_selected=True))
        self.append(self.button)

        key_ctrl = Gtk.EventControllerKey()
        key_ctrl.connect("key-pressed", self._on_key_pressed)
        self.add_controller(key_ctrl)

        self.connect("destroy", self._on_destroy)

        if items:
            self.set_items(
                items,
                selected_id=selected_id,
                selected_index=selected_index,
                emit=False,
            )

    def _sync_label(self) -> None:
        if 0 <= self._selected_index < len(self._items):
            self.value_label.set_text(self._items[self._selected_index][1])
        else:
            self.value_label.set_text(self._placeholder)

    def set_items(
        self,
        items: Sequence[tuple[str, str] | str],
        *,
        selected_id: str | None = None,
        selected_index: int | None = None,
        emit: bool = False,
    ) -> None:
        """Replace combo box items and establish the selected item."""
        self.close_popup()
        self._items = _normalize_combo_items(items)
        self._selected_index = -1

        if selected_id is not None:
            for idx, (iid, _lbl) in enumerate(self._items):
                if iid == selected_id:
                    self._selected_index = idx
                    break
        elif selected_index is not None and 0 <= selected_index < len(self._items):
            self._selected_index = int(selected_index)

        if self._selected_index < 0 and self._items:
            self._selected_index = 0

        self._sync_label()
        if emit and 0 <= self._selected_index < len(self._items) and self._on_changed is not None:
            iid, lbl = self._items[self._selected_index]
            self._on_changed(iid, lbl)

    def add_item(self, item_id: str, label: str | None = None) -> int:
        """Append a single item and return its index."""
        lbl = item_id if label is None else label
        self._items.append((str(item_id), str(lbl)))
        if self._selected_index < 0:
            self._selected_index = 0
            self._sync_label()
        return len(self._items) - 1

    def get_items(self) -> list[tuple[str, str]]:
        return list(self._items)

    def get_selected_index(self) -> int:
        return self._selected_index

    def get_selected_id(self) -> str | None:
        if 0 <= self._selected_index < len(self._items):
            return self._items[self._selected_index][0]
        return None

    def get_selected_label(self) -> str:
        if 0 <= self._selected_index < len(self._items):
            return self._items[self._selected_index][1]
        return ""

    def set_selected_index(self, index: int, *, emit: bool = True) -> bool:
        """Select item by 0-based index. Returns True if selection changed."""
        if not (0 <= index < len(self._items)):
            return False
        changed = index != self._selected_index
        self._selected_index = int(index)
        self._sync_label()
        if changed and emit and self._on_changed is not None:
            iid, lbl = self._items[self._selected_index]
            self._on_changed(iid, lbl)
        return changed

    def set_selected_id(self, item_id: str, *, emit: bool = True) -> bool:
        """Select item by ID. Returns True if found (and emits if changed)."""
        for idx, (iid, _lbl) in enumerate(self._items):
            if iid == item_id:
                self.set_selected_index(idx, emit=emit)
                return True
        return False

    def set_on_changed(self, callback: Callable[[str, str], Any] | None) -> None:
        self._on_changed = callback

    def select_next(self) -> bool:
        """Move selection down by one item (clamped to last item)."""
        if not self._items:
            return False
        nxt = min(len(self._items) - 1, self._selected_index + 1)
        return self.set_selected_index(nxt, emit=True)

    def select_prev(self) -> bool:
        """Move selection up by one item (clamped to first item)."""
        if not self._items:
            return False
        prv = max(0, self._selected_index - 1) if self._selected_index >= 0 else 0
        return self.set_selected_index(prv, emit=True)

    def select_first(self) -> bool:
        """Jump selection to the first item (Home)."""
        return self.set_selected_index(0, emit=True)

    def select_last(self) -> bool:
        """Jump selection to the last item (End)."""
        if not self._items:
            return False
        return self.set_selected_index(len(self._items) - 1, emit=True)

    def cycle_by_prefix(self, char: str) -> bool:
        """Cycle to the next item whose label starts with `char` (case-insensitive)."""
        idx = find_next_prefix_match(self._items, self._selected_index, char)
        if idx is None:
            return False
        self.set_selected_index(idx, emit=True)
        return True

    def is_popup_open(self) -> bool:
        pop = self._active_popover
        if pop is None:
            return False
        try:
            return bool(pop.get_visible())
        except Exception:
            return True

    def open_popup(self, *, focus_selected: bool = True) -> Win32MenuPopover | None:
        """Open the sharp-corner 0px Win32MenuPopover dropdown."""
        if not self._items:
            return None
        self.close_popup()

        try:
            btn_w = int(self.button.get_width())
        except Exception:
            btn_w = self._min_width
        min_w = max(
            self._menu_min_width if self._menu_min_width is not None else self._min_width,
            btn_w,
        )

        pop = Win32MenuPopover(
            self.button,
            extra_class="aero7-win32-combo-menu",
            min_width=min_w,
        )
        pop.set_position(Gtk.PositionType.BOTTOM)
        pop.set_halign(Gtk.Align.START)

        row_buttons: list[Gtk.Button] = []
        for idx, (_iid, lbl) in enumerate(self._items):
            btn = pop.add_item(
                lbl,
                lambda i=idx: self.set_selected_index(i, emit=True),
                checked=(idx == self._selected_index),
                radio=True,
                use_underline=False,
            )
            row_buttons.append(btn)

        self._active_popover = pop
        self.add_css_class("menu-open")
        self.button.add_css_class("menu-open")

        def _on_pop_closed(_p: Gtk.Popover) -> None:
            if self._active_popover is pop:
                self._active_popover = None
            self.remove_css_class("menu-open")
            self.button.remove_css_class("menu-open")
            try:
                if pop.get_parent() is not None:
                    pop.unparent()
            except Exception:
                pass

        pop.connect("closed", _on_pop_closed)
        pop.popup()

        if focus_selected and 0 <= self._selected_index < len(row_buttons):
            try:
                row_buttons[self._selected_index].grab_focus()
            except Exception:
                pass
        return pop

    def close_popup(self) -> None:
        pop = self._active_popover
        self._active_popover = None
        self.remove_css_class("menu-open")
        self.button.remove_css_class("menu-open")
        if pop is not None:
            try:
                pop.close_submenus()
            except Exception:
                pass
            try:
                pop.popdown()
            except Exception:
                pass
            try:
                if pop.get_parent() is not None:
                    pop.unparent()
            except Exception:
                pass

    def toggle_popup(self, *, focus_selected: bool = True) -> None:
        if self.is_popup_open():
            self.close_popup()
        else:
            self.open_popup(focus_selected=focus_selected)

    def _on_key_pressed(
        self,
        _ctrl: Gtk.EventControllerKey,
        keyval: int,
        _keycode: int,
        state: Gdk.ModifierType,
    ) -> bool:
        mod_type = getattr(Gdk, "ModifierType", None)
        alt_mask = int(getattr(mod_type, "ALT_MASK", 0)) if mod_type else 0
        ctrl_mask = int(getattr(mod_type, "CONTROL_MASK", 0)) if mod_type else 0
        super_mask = int(getattr(mod_type, "SUPER_MASK", 0)) if mod_type else 0
        state_i = int(state)
        is_alt = bool(state_i & alt_mask)
        has_ctrl_or_super = bool(state_i & (ctrl_mask | super_mask))

        key_f4 = getattr(Gdk, "KEY_F4", 0xFFC1)
        key_up = getattr(Gdk, "KEY_Up", 0xFF52)
        key_kp_up = getattr(Gdk, "KEY_KP_Up", 0xFF97)
        key_down = getattr(Gdk, "KEY_Down", 0xFF54)
        key_kp_down = getattr(Gdk, "KEY_KP_Down", 0xFF99)
        key_home = getattr(Gdk, "KEY_Home", 0xFF50)
        key_kp_home = getattr(Gdk, "KEY_KP_Home", 0xFF95)
        key_end = getattr(Gdk, "KEY_End", 0xFF57)
        key_kp_end = getattr(Gdk, "KEY_KP_End", 0xFF9C)

        # F4 or Alt+Down/Alt+Up toggles the dropdown list
        if keyval == key_f4 or (is_alt and keyval in (key_down, key_kp_down, key_up, key_kp_up)):
            self.toggle_popup(focus_selected=True)
            return True

        if has_ctrl_or_super or is_alt:
            return False

        # When closed, Up/Down/Home/End and first-letter type-ahead act directly
        if not self.is_popup_open():
            if keyval in (key_down, key_kp_down):
                self.select_next()
                return True
            if keyval in (key_up, key_kp_up):
                self.select_prev()
                return True
            if keyval in (key_home, key_kp_home):
                self.select_first()
                return True
            if keyval in (key_end, key_kp_end):
                self.select_last()
                return True

            ch = _keyval_to_char(keyval)
            if ch and self.cycle_by_prefix(ch):
                return True

        return False

    def _on_destroy(self, *_args: Any) -> None:
        self.close_popup()


# ---------------------------------------------------------------------------
# Win32MenuBarController: Hover-Switching & Left/Right Sibling Navigation
# ---------------------------------------------------------------------------

class Win32MenuBarController:
    """
    Reusable controller managing a list of `(button, popover)` pairs on an
    application menu bar so:
      - Hovering over a sibling top-level menu button while ANY menu is open
        immediately switches to that sibling menu (authentic Win32 MenuBar
        hover-switching).
      - Pressing Left / Right arrows inside an open top-level menu (or on a
        focused menu bar button) smoothly switches to the previous / next
        sibling menu.
    Supports both static `(button, Win32MenuPopover/Gtk.Popover)` pairs and
    dynamic `(button, builder_callable)` pairs.
    """

    def __init__(
        self,
        entries: Sequence[tuple[Gtk.Widget, Any]] | None = None,
        *,
        menubar: Gtk.Widget | None = None,
        wire_clicks: bool = True,
    ) -> None:
        self._entries: list[dict[str, Any]] = []
        self._active_index: int | None = None
        self._switching: bool = False
        self._wire_clicks = bool(wire_clicks)
        self._menubar = menubar

        if menubar is not None:
            try:
                bar_mot = Gtk.EventControllerMotion()
                bar_mot.connect("motion", self._on_menubar_motion)
                menubar.add_controller(bar_mot)
            except Exception:
                pass

        if entries:
            for btn, menu in entries:
                self.register(btn, menu)

    @property
    def active_index(self) -> int | None:
        return self._active_index

    def is_open(self) -> bool:
        return self._active_index is not None

    def register(
        self,
        button: Gtk.Widget,
        popover: Any,
        *,
        builder: Callable[[Win32MenuPopover], None] | None = None,
    ) -> int:
        """Register a `(button, popover)` (or `(button, builder)`) top-level menu pair."""
        is_callable_factory = callable(popover) and not hasattr(popover, "popup")
        entry: dict[str, Any] = {
            "button": button,
            "popover": None if is_callable_factory else popover,
            "factory": popover if is_callable_factory else None,
            "builder": builder,
            "dynamic_popover": None,
        }
        idx = len(self._entries)
        self._entries.append(entry)

        # Hover over sibling top-level button while any menu is open -> immediate switch
        mot = Gtk.EventControllerMotion()

        def _on_enter(*_args: Any, e: dict[str, Any] = entry) -> None:
            cur_idx = self._index_of_entry(e)
            if cur_idx is not None and self._active_index is not None and self._active_index != cur_idx:
                self.switch_to(cur_idx, focus_first=False)

        mot.connect("enter", _on_enter)
        button.add_controller(mot)

        # Keyboard navigation on the menu bar button itself (Left / Right / Down)
        btn_key = Gtk.EventControllerKey()

        def _on_btn_key(
            _ctrl: Gtk.EventControllerKey,
            keyval: int,
            _keycode: int,
            _state: Gdk.ModifierType,
            e: dict[str, Any] = entry,
        ) -> bool:
            cur_idx = self._index_of_entry(e)
            if cur_idx is None:
                return False
            key_left = getattr(Gdk, "KEY_Left", 0xFF51)
            key_right = getattr(Gdk, "KEY_Right", 0xFF53)
            key_down = getattr(Gdk, "KEY_Down", 0xFF54)
            if keyval == key_right and self._entries:
                nxt = (cur_idx + 1) % len(self._entries)
                if self._active_index is not None:
                    self.switch_to(nxt, focus_first=True)
                else:
                    self._entries[nxt]["button"].grab_focus()
                return True
            if keyval == key_left and self._entries:
                prv = (cur_idx - 1) % len(self._entries)
                if self._active_index is not None:
                    self.switch_to(prv, focus_first=True)
                else:
                    self._entries[prv]["button"].grab_focus()
                return True
            if keyval == key_down:
                self.open_index(cur_idx, focus_first=True)
                return True
            return False

        btn_key.connect("key-pressed", _on_btn_key)
        button.add_controller(btn_key)

        if self._wire_clicks and hasattr(button, "connect"):
            def _on_clicked(_b: Gtk.Widget, e: dict[str, Any] = entry) -> None:
                cur_idx = self._index_of_entry(e)
                if cur_idx is None:
                    return
                if self._active_index == cur_idx:
                    self.close_all()
                else:
                    self.open_index(cur_idx, focus_first=False)

            button.connect("clicked", _on_clicked)

        if entry["popover"] is not None:
            self._wire_popover(entry, entry["popover"])

        return idx

    # Friendly alias
    add_menu = register

    def unregister(self, button: Gtk.Widget) -> bool:
        """Remove a button/popover pair from the controller."""
        for idx, entry in enumerate(self._entries):
            if entry["button"] is button:
                if self._active_index == idx:
                    self.close_all()
                elif self._active_index is not None and self._active_index > idx:
                    self._active_index -= 1
                self._entries.pop(idx)
                return True
        return False

    def _index_of_entry(self, target: dict[str, Any]) -> int | None:
        for idx, entry in enumerate(self._entries):
            if entry is target:
                return idx
        return None

    def _wire_popover(self, entry: dict[str, Any], pop: Any) -> None:
        """Connect Left/Right sibling switching and closed synchronization on a popover."""
        if hasattr(pop, "set_horizontal_nav_callbacks"):
            pop.set_horizontal_nav_callbacks(self.switch_prev, self.switch_next)
        else:
            key_ctrl = Gtk.EventControllerKey()

            def _on_pop_key(
                _ctrl: Gtk.EventControllerKey,
                keyval: int,
                _keycode: int,
                _state: Gdk.ModifierType,
            ) -> bool:
                if keyval == getattr(Gdk, "KEY_Left", 0xFF51):
                    return self.switch_prev()
                if keyval == getattr(Gdk, "KEY_Right", 0xFF53):
                    return self.switch_next()
                return False

            key_ctrl.connect("key-pressed", _on_pop_key)
            pop.add_controller(key_ctrl)

        def _on_pop_closed(_p: Gtk.Popover, e: dict[str, Any] = entry, p_ref: Any = pop) -> None:
            try:
                e["button"].remove_css_class("menu-open")
            except Exception:
                pass
            if e["dynamic_popover"] is p_ref:
                e["dynamic_popover"] = None
                try:
                    if p_ref.get_parent() is not None:
                        p_ref.unparent()
                except Exception:
                    pass
            if self._switching:
                return
            cur_idx = self._index_of_entry(e)
            if cur_idx is not None and self._active_index == cur_idx:
                self._active_index = None

        pop.connect("closed", _on_pop_closed)

    def _resolve_popover(self, entry: dict[str, Any]) -> Any:
        if entry["popover"] is not None:
            return entry["popover"]
        factory = entry["factory"]
        builder = entry["builder"]
        btn = entry["button"]
        if factory is not None:
            created = factory(btn)
            if created is not None:
                entry["dynamic_popover"] = created
                self._wire_popover(entry, created)
                return created
        if builder is not None:
            pop = Win32MenuPopover(btn, min_width=168)
            pop.set_position(Gtk.PositionType.BOTTOM)
            builder(pop)
            entry["dynamic_popover"] = pop
            self._wire_popover(entry, pop)
            return pop
        return None

    def _close_entry_popover(self, entry: dict[str, Any]) -> None:
        pop = entry["popover"] or entry["dynamic_popover"]
        try:
            entry["button"].remove_css_class("menu-open")
        except Exception:
            pass
        if pop is not None:
            if hasattr(pop, "close_submenus"):
                try:
                    pop.close_submenus()
                except Exception:
                    pass
            try:
                pop.popdown()
            except Exception:
                pass
            if entry["dynamic_popover"] is pop:
                entry["dynamic_popover"] = None
                try:
                    if pop.get_parent() is not None:
                        pop.unparent()
                except Exception:
                    pass

    def open_index(self, index: int, *, focus_first: bool = False) -> bool:
        """Open menu at `index`, closing any other currently open sibling menu."""
        return self.switch_to(index, focus_first=focus_first)

    def switch_to(self, index: int, *, focus_first: bool = False) -> bool:
        """Immediately switch the open top-level menu to `index`."""
        n = len(self._entries)
        if not (0 <= index < n):
            return False
        if self._active_index == index:
            return True

        prev_idx = self._active_index
        self._switching = True
        try:
            if prev_idx is not None and 0 <= prev_idx < n:
                self._close_entry_popover(self._entries[prev_idx])

            target = self._entries[index]
            pop = self._resolve_popover(target)
            if pop is None:
                self._active_index = None
                return False

            self._active_index = index
            try:
                target["button"].add_css_class("menu-open")
            except Exception:
                pass
            pop.popup()
            if focus_first and hasattr(pop, "focus_first_item"):
                pop.focus_first_item()
            return True
        finally:
            self._switching = False

    def switch_next(self) -> bool:
        """Switch to the next sibling top-level menu (Right arrow)."""
        n = len(self._entries)
        if n == 0:
            return False
        nxt = 0 if self._active_index is None else (self._active_index + 1) % n
        return self.switch_to(nxt, focus_first=True)

    def switch_prev(self) -> bool:
        """Switch to the previous sibling top-level menu (Left arrow)."""
        n = len(self._entries)
        if n == 0:
            return False
        prv = (n - 1) if self._active_index is None else (self._active_index - 1) % n
        return self.switch_to(prv, focus_first=True)

    def close_all(self) -> None:
        """Dismiss any currently open top-level menu."""
        idx = self._active_index
        self._active_index = None
        if idx is not None and 0 <= idx < len(self._entries):
            self._switching = True
            try:
                self._close_entry_popover(self._entries[idx])
            finally:
                self._switching = False

    def _on_menubar_motion(
        self,
        _ctrl: Gtk.EventControllerMotion,
        x: float,
        y: float,
    ) -> None:
        """Fallback sibling hover detection on the parent menu bar widget."""
        if self._active_index is None or self._menubar is None:
            return
        try:
            hit = self._menubar.pick(x, y, Gtk.PickFlags.DEFAULT)
        except Exception:
            return
        cur = hit
        while cur is not None and cur is not self._menubar:
            for idx, entry in enumerate(self._entries):
                if cur is entry["button"]:
                    if idx != self._active_index:
                        self.switch_to(idx, focus_first=False)
                    return
            try:
                cur = cur.get_parent()
            except Exception:
                break

    def destroy(self) -> None:
        """Close any active popovers and release all registered entries."""
        self.close_all()
        self._entries.clear()
        self._menubar = None


# Complete reverse re-export if aero7_controls was imported before aero7_window finished
if not hasattr(_a7w, "Win32SplitButton"):
    _a7w.Win32SplitButton = Win32SplitButton
if not hasattr(_a7w, "Win32ComboBox"):
    _a7w.Win32ComboBox = Win32ComboBox
if not hasattr(_a7w, "Win32MenuBarController"):
    _a7w.Win32MenuBarController = Win32MenuBarController
