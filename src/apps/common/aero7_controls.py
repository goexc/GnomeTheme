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

import html
import re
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


def filter_combo_completions(
    prefix: str,
    items: Sequence[tuple[str, str]] | None = None,
    completions: Sequence[str] | None = None,
    *,
    limit: int = 12,
) -> list[str]:
    """
    Filter candidate completion strings for editable Win32ComboBox (CBS_DROPDOWN).
    Returns case-insensitive prefix matches first, then substring matches, deduplicated.
    """
    needle = (prefix or "").strip().lower()
    if not needle:
        return []
    pool: list[str] = []
    seen: set[str] = set()
    for raw in completions or ():
        s = str(raw).strip()
        low = s.lower()
        if s and low not in seen:
            seen.add(low)
            pool.append(s)
    for _iid, lbl in items or ():
        s = str(lbl).strip()
        low = s.lower()
        if s and low not in seen:
            seen.add(low)
            pool.append(s)

    prefix_hits: list[str] = []
    substr_hits: list[str] = []
    for cand in pool:
        low = cand.lower()
        if low.startswith(needle):
            prefix_hits.append(cand)
        elif needle in low:
            substr_hits.append(cand)
    combined = prefix_hits + substr_hits
    if limit > 0:
        return combined[:limit]
    return combined


_MNEMONIC_PAREN_RE = re.compile(r"\(([A-Za-z0-9])\)(?=\s*(?:\.\.\.|…)?\s*$)")


def parse_mnemonic_label(text: str) -> tuple[str, str, str | None]:
    """
    Parse a Win32 / GTK mnemonic label into `(plain_text, underlined_markup, accel_key)`.

    Supports:
      - GTK underscore (`_File`, `E_xit`, `文件(_F)`), honoring `__` as literal `_`
      - Win32 ampersand (`&Apply`, `文件(&F)`), honoring `&&` as literal `&`
      - Parenthesized CJK / Win32 suffix (`应用(A)`, `另存为(A)...`, `Close (C)`)

    Returns:
      - `plain_text`: clean text WITHOUT underline cue markers (for `UISF_HIDEACCEL`)
      - `underlined_markup`: Pango-escaped markup wrapping the accel character in `<u>...</u>`
      - `accel_key`: lowercase single alphanumeric mnemonic key, or `None`
    """
    raw = str(text or "")
    if not raw:
        return ("", "", None)

    def _esc(s: str) -> str:
        return html.escape(s, quote=False)

    def _scan_marker(src: str, marker: str) -> tuple[str, str, str | None] | None:
        plain_parts: list[str] = []
        markup_parts: list[str] = []
        accel: str | None = None
        i = 0
        n = len(src)
        while i < n:
            ch = src[i]
            if ch == marker:
                if i + 1 < n and src[i + 1] == marker:
                    plain_parts.append(marker)
                    markup_parts.append(_esc(marker))
                    i += 2
                    continue
                if accel is None and i + 1 < n and src[i + 1].isalnum():
                    target = src[i + 1]
                    accel = target.lower()
                    plain_parts.append(target)
                    markup_parts.append(f"<u>{_esc(target)}</u>")
                    i += 2
                    continue
            plain_parts.append(ch)
            markup_parts.append(_esc(ch))
            i += 1
        if accel is not None:
            return ("".join(plain_parts), "".join(markup_parts), accel)
        return None

    # 1. GTK `_X` marker (unescaping `__` -> `_`, and also unescaping `&&` if present)
    hit = _scan_marker(raw, "_")
    if hit is not None:
        return hit

    # 2. Win32 `&X` / `(&X)` marker (unescaping `&&` -> `&`; bare `& ` stays literal)
    hit = _scan_marker(raw, "&")
    if hit is not None:
        return hit

    # Unescape literal `__` / `&&` before checking plain parenthesized `(X)` suffix
    cleaned = raw.replace("__", "_").replace("&&", "&")
    m = _MNEMONIC_PAREN_RE.search(cleaned)
    if m:
        ch = m.group(1)
        before = cleaned[: m.start()]
        after = cleaned[m.end() :]
        markup = f"{_esc(before)}(<u>{_esc(ch)}</u>){_esc(after)}"
        return (cleaned, markup, ch.lower())

    return (cleaned, _esc(cleaned), None)


def match_menubar_mnemonic(
    labels: Sequence[str],
    char: str,
) -> int | None:
    """
    Match a single mnemonic character against top-level menu bar labels.
    Supports GTK `_File`, Win32 `&File`, CJK `文件(&F)` / `文件(_F)`, and `文件(F)`.
    """
    needle = (char or "").strip().lower()
    if not needle or len(needle) != 1:
        return None
    for idx, raw in enumerate(labels):
        _plain, _markup, accel = parse_mnemonic_label(str(raw or ""))
        if accel and accel.lower() == needle:
            return idx
    return None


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
    Reusable Windows 7 sharp-corner (0px) CBS_DROPDOWNLIST / CBS_DROPDOWN control:
      - Uses Win7's gutterless 0px white dropdown list (`Gtk.Popover` + `Gtk.ScrolledWindow`
        capped at `max_content_height=280` + `Gtk.ListBox`) with `#3399FF` selection highlight
        (zero 25px menu gutter and zero radio bullet dot).
      - Supports optional `editable=True` (`CBS_DROPDOWN`) with white entry + right dropdown
        button and live prefix `completions` autocomplete popup.
      - Full Win32 keyboard navigation: Up / Down / Home / End change selection while closed,
        F4 / Alt+Down opens/toggles dropdown, and first-letter type-ahead cycling works while closed.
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
        editable: bool = False,
        completions: Sequence[str] | None = None,
        on_activate: Callable[[str], Any] | None = None,
        max_popup_height: int = 280,
    ) -> None:
        super().__init__(orientation=Gtk.Orientation.HORIZONTAL, spacing=0)
        self.add_css_class("aero7-win32-combo")
        self._editable = bool(editable)
        if self._editable:
            self.add_css_class("aero7-win32-combo-editable")
        for cls in (extra_class or "").split():
            self.add_css_class(cls)

        self._items: list[tuple[str, str]] = []
        self._completions: list[str] = [str(c) for c in (completions or ())]
        self._selected_index: int = -1
        self._on_changed = on_changed
        self._on_activate = on_activate
        self._placeholder = placeholder
        self._min_width = max(0, int(min_width))
        self._menu_min_width = menu_min_width
        self._max_popup_height = max(80, int(max_popup_height))
        self._active_popover: Gtk.Popover | None = None
        self._completion_popover: Gtk.Popover | None = None
        self._completion_listbox: Gtk.ListBox | None = None
        self._completion_matches: list[str] = []
        self._suppress_entry_changed: bool = False
        self.entry: Gtk.Entry | None = None

        if self._editable:
            self.entry = Gtk.Entry()
            self.entry.add_css_class("aero7-win32-combo-entry")
            self.entry.set_hexpand(True)
            if placeholder:
                self.entry.set_placeholder_text(placeholder)
            if self._min_width > 20:
                self.entry.set_size_request(self._min_width - 20, -1)
            self.entry.connect("changed", self._on_entry_changed)
            self.entry.connect("activate", self._on_entry_activate)
            self.append(self.entry)

            self.value_label = Gtk.Label(label=placeholder, xalign=0.0)
            self.value_label.add_css_class("aero7-win32-combo-label")

            self.button = Gtk.Button()
            self.button.add_css_class("aero7-win32-combo-drop-btn")
            self.button.add_css_class("aero7-win7-btn")
            self.button.set_focus_on_click(False)
            self.arrow_label = Gtk.Label(label="▾", xalign=0.5)
            self.arrow_label.add_css_class("aero7-win32-combo-arrow")
            self.button.set_child(self.arrow_label)
            self.button.connect("clicked", lambda _b: self.toggle_popup(focus_selected=True))
            self.append(self.button)
        else:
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

    @property
    def is_editable(self) -> bool:
        return self._editable

    def _sync_label(self) -> None:
        if 0 <= self._selected_index < len(self._items):
            text = self._items[self._selected_index][1]
        else:
            text = self._placeholder
        self.value_label.set_text(text)
        if self.entry is not None:
            self._suppress_entry_changed = True
            try:
                self.entry.set_text(text if 0 <= self._selected_index < len(self._items) else "")
            finally:
                self._suppress_entry_changed = False

    def get_text(self) -> str:
        """Return current text (entry text when editable, otherwise selected item label)."""
        if self.entry is not None:
            return str(self.entry.get_text())
        return self.get_selected_label()

    def set_text(self, text: str, *, emit: bool = False) -> None:
        """Set editable text (or select matching item when non-editable)."""
        val = str(text or "")
        if self.entry is not None:
            self._suppress_entry_changed = True
            try:
                self.entry.set_text(val)
            finally:
                self._suppress_entry_changed = False
            self.value_label.set_text(val)
            if emit and self._on_changed is not None:
                self._on_changed(val, val)
            return
        for idx, (iid, lbl) in enumerate(self._items):
            if iid == val or lbl == val:
                self.set_selected_index(idx, emit=emit)
                return

    def select_region(self, start_pos: int, end_pos: int) -> None:
        """Select text range in the inner entry when editable (Gtk.Entry compatibility)."""
        if self.entry is not None and hasattr(self.entry, "select_region"):
            try:
                self.entry.select_region(int(start_pos), int(end_pos))
            except Exception:
                pass

    def grab_focus(self) -> bool:
        """Focus the inner entry when editable, otherwise the dropdown button."""
        target = self.entry if self.entry is not None else self.button
        try:
            return bool(target.grab_focus())
        except Exception:
            return False

    def set_completions(self, completions: Sequence[str] | None) -> None:
        """Update the live prefix autocomplete pool for editable CBS_DROPDOWN combos."""
        self._completions = [str(c) for c in (completions or ())]

    def get_completions(self) -> list[str]:
        return list(self._completions)

    def filter_completions(self, prefix: str | None = None, *, limit: int = 12) -> list[str]:
        """Return filtered autocomplete matches for `prefix` (or current entry text)."""
        query = self.get_text() if prefix is None else prefix
        return filter_combo_completions(query, self._items, self._completions, limit=limit)

    def _on_entry_changed(self, entry: Gtk.Entry) -> None:
        if self._suppress_entry_changed:
            return
        text = entry.get_text()
        self.value_label.set_text(text)
        matches = self.filter_completions(text)
        if matches and text.strip():
            self._show_completions_popup(matches)
        else:
            self.close_completions_popup()
        if self._on_changed is not None:
            self._on_changed(text, text)

    def _on_entry_activate(self, entry: Gtk.Entry) -> None:
        self.close_completions_popup()
        self.close_popup()
        if self._on_activate is not None:
            self._on_activate(entry.get_text())

    def _show_completions_popup(self, matches: list[str]) -> None:
        if self.entry is None or not matches:
            self.close_completions_popup()
            return
        self._completion_matches = list(matches)
        if self._completion_popover is None:
            pop = Gtk.Popover()
            pop.add_css_class("aero7-win32-combo-popover")
            pop.add_css_class("aero7-win32-combo-completions")
            pop.set_has_arrow(False)
            pop.set_autohide(False)
            pop.set_position(Gtk.PositionType.BOTTOM)
            pop.set_halign(Gtk.Align.START)
            pop.set_parent(self)

            scroll = Gtk.ScrolledWindow()
            scroll.add_css_class("aero7-win32-combo-scroll")
            scroll.set_policy(Gtk.PolicyType.NEVER, Gtk.PolicyType.AUTOMATIC)
            scroll.set_propagate_natural_height(True)
            scroll.set_max_content_height(min(220, self._max_popup_height))

            lb = Gtk.ListBox()
            lb.add_css_class("aero7-win32-combo-list")
            lb.set_selection_mode(Gtk.SelectionMode.SINGLE)
            lb.set_activate_on_single_click(True)
            lb.set_can_focus(False)
            lb.connect("row-activated", self._on_completion_row_activated)
            scroll.set_child(lb)
            pop.set_child(scroll)

            self._completion_popover = pop
            self._completion_listbox = lb

        lb = self._completion_listbox
        pop = self._completion_popover
        assert lb is not None and pop is not None
        try:
            w = max(self._min_width, int(self.get_width()))
        except Exception:
            w = self._min_width
        pop.set_size_request(max(120, w), -1)

        child = lb.get_first_child()
        while child is not None:
            nxt = child.get_next_sibling()
            lb.remove(child)
            child = nxt

        for text in matches:
            lbl = Gtk.Label(label=text, xalign=0.0)
            lbl.add_css_class("aero7-win32-combo-item-label")
            lbl.set_ellipsize(Pango.EllipsizeMode.END)
            row = Gtk.ListBoxRow()
            row.add_css_class("aero7-win32-combo-row")
            row.set_can_focus(False)
            row.set_child(lbl)
            lb.append(row)

        if not pop.get_visible():
            pop.popup()

    def _on_completion_row_activated(self, _lb: Gtk.ListBox, row: Gtk.ListBoxRow) -> None:
        idx = row.get_index()
        if 0 <= idx < len(self._completion_matches):
            chosen = self._completion_matches[idx]
            self.set_text(chosen, emit=True)
            if self.entry is not None:
                self.entry.set_position(-1)
        self.close_completions_popup()

    def close_completions_popup(self) -> None:
        pop = self._completion_popover
        self._completion_popover = None
        self._completion_listbox = None
        self._completion_matches = []
        if pop is not None:
            try:
                pop.popdown()
            except Exception:
                pass
            try:
                if pop.get_parent() is not None:
                    pop.unparent()
            except Exception:
                pass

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

        if self._selected_index < 0 and self._items and not self._editable:
            self._selected_index = 0

        self._sync_label()
        if emit and 0 <= self._selected_index < len(self._items) and self._on_changed is not None:
            iid, lbl = self._items[self._selected_index]
            self._on_changed(iid, lbl)

    def add_item(self, item_id: str, label: str | None = None) -> int:
        """Append a single item and return its index."""
        lbl = item_id if label is None else label
        self._items.append((str(item_id), str(lbl)))
        if self._selected_index < 0 and not self._editable:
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
        if self._editable and self.entry is not None:
            return self.entry.get_text()
        return None

    def get_selected_label(self) -> str:
        if 0 <= self._selected_index < len(self._items):
            return self._items[self._selected_index][1]
        if self._editable and self.entry is not None:
            return self.entry.get_text()
        return ""

    def set_selected_index(self, index: int, *, emit: bool = True) -> bool:
        """Select item by 0-based index. Returns True if selection changed."""
        if not (0 <= index < len(self._items)):
            return False
        changed = index != self._selected_index
        self._selected_index = int(index)
        self._sync_label()
        if (changed or self._editable) and emit and self._on_changed is not None:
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

    def open_popup(self, *, focus_selected: bool = True) -> Gtk.Popover | None:
        """Open the sharp-corner 0px gutterless white Win7 dropdown list (max 280px height)."""
        if not self._items:
            return None
        self.close_completions_popup()
        self.close_popup()

        anchor = self if self._editable else self.button
        try:
            anchor_w = int(anchor.get_width())
        except Exception:
            anchor_w = self._min_width
        min_w = max(
            self._menu_min_width if self._menu_min_width is not None else self._min_width,
            anchor_w,
        )

        pop = Gtk.Popover()
        pop.add_css_class("aero7-win32-combo-popover")
        pop.add_css_class("aero7-win32-combo-menu")
        pop.set_has_arrow(False)
        pop.set_autohide(True)
        pop.set_position(Gtk.PositionType.BOTTOM)
        pop.set_halign(Gtk.Align.START)
        pop.set_parent(anchor)
        pop.set_size_request(max(96, min_w), -1)

        scroll = Gtk.ScrolledWindow()
        scroll.add_css_class("aero7-win32-combo-scroll")
        scroll.set_policy(Gtk.PolicyType.NEVER, Gtk.PolicyType.AUTOMATIC)
        scroll.set_propagate_natural_height(True)
        scroll.set_max_content_height(self._max_popup_height)

        listbox = Gtk.ListBox()
        listbox.add_css_class("aero7-win32-combo-list")
        listbox.set_selection_mode(Gtk.SelectionMode.SINGLE)
        listbox.set_activate_on_single_click(True)

        rows: list[Gtk.ListBoxRow] = []
        for idx, (_iid, lbl) in enumerate(self._items):
            item_lbl = Gtk.Label(label=lbl, xalign=0.0)
            item_lbl.add_css_class("aero7-win32-combo-item-label")
            item_lbl.set_ellipsize(Pango.EllipsizeMode.END)
            item_lbl.set_hexpand(True)

            row = Gtk.ListBoxRow()
            row.add_css_class("aero7-win32-combo-row")
            row.set_child(item_lbl)
            listbox.append(row)
            rows.append(row)

        if 0 <= self._selected_index < len(rows):
            listbox.select_row(rows[self._selected_index])

        def _commit_row(_lb: Gtk.ListBox, row: Gtk.ListBoxRow) -> None:
            idx = row.get_index()
            if 0 <= idx < len(self._items):
                self.set_selected_index(idx, emit=True)
            self.close_popup()

        listbox.connect("row-activated", _commit_row)

        pop_key = Gtk.EventControllerKey()

        def _on_pop_key(
            _c: Gtk.EventControllerKey,
            keyval: int,
            _kc: int,
            state: Gdk.ModifierType,
        ) -> bool:
            mod_type = getattr(Gdk, "ModifierType", None)
            alt_mask = int(getattr(mod_type, "ALT_MASK", 0)) if mod_type else 0
            is_alt = bool(int(state) & alt_mask)
            if keyval == getattr(Gdk, "KEY_Escape", 0xFF1B) or keyval == getattr(Gdk, "KEY_F4", 0xFFC1):
                self.close_popup()
                return True
            if is_alt and keyval in (
                getattr(Gdk, "KEY_Up", 0xFF52),
                getattr(Gdk, "KEY_KP_Up", 0xFF97),
                getattr(Gdk, "KEY_Down", 0xFF54),
                getattr(Gdk, "KEY_KP_Down", 0xFF99),
            ):
                self.close_popup()
                return True
            if keyval in (getattr(Gdk, "KEY_Return", 0xFF0D), getattr(Gdk, "KEY_KP_Enter", 0xFF8D)):
                sel = listbox.get_selected_row()
                if sel is not None:
                    _commit_row(listbox, sel)
                else:
                    self.close_popup()
                return True
            return False

        pop_key.connect("key-pressed", _on_pop_key)
        pop.add_controller(pop_key)

        scroll.set_child(listbox)
        pop.set_child(scroll)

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

        if focus_selected and 0 <= self._selected_index < len(rows):
            try:
                rows[self._selected_index].grab_focus()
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
        key_esc = getattr(Gdk, "KEY_Escape", 0xFF1B)
        key_up = getattr(Gdk, "KEY_Up", 0xFF52)
        key_kp_up = getattr(Gdk, "KEY_KP_Up", 0xFF97)
        key_down = getattr(Gdk, "KEY_Down", 0xFF54)
        key_kp_down = getattr(Gdk, "KEY_KP_Down", 0xFF99)
        key_home = getattr(Gdk, "KEY_Home", 0xFF50)
        key_kp_home = getattr(Gdk, "KEY_KP_Home", 0xFF95)
        key_end = getattr(Gdk, "KEY_End", 0xFF57)
        key_kp_end = getattr(Gdk, "KEY_KP_End", 0xFF9C)
        key_ret = getattr(Gdk, "KEY_Return", 0xFF0D)
        key_kp_ret = getattr(Gdk, "KEY_KP_Enter", 0xFF8D)

        # F4 or Alt+Down/Alt+Up toggles the dropdown list
        if keyval == key_f4 or (is_alt and keyval in (key_down, key_kp_down, key_up, key_kp_up)):
            self.toggle_popup(focus_selected=True)
            return True

        # Editable completion popup keyboard control
        if self._editable and self._completion_popover is not None and self._completion_listbox is not None:
            if keyval == key_esc:
                self.close_completions_popup()
                return True
            if keyval in (key_down, key_kp_down, key_up, key_kp_up):
                lb = self._completion_listbox
                sel = lb.get_selected_row()
                cur_i = sel.get_index() if sel is not None else -1
                delta = 1 if keyval in (key_down, key_kp_down) else -1
                nxt_i = max(0, min(len(self._completion_matches) - 1, cur_i + delta))
                row = lb.get_row_at_index(nxt_i)
                if row is not None:
                    lb.select_row(row)
                return True
            if keyval in (key_ret, key_kp_ret):
                sel = self._completion_listbox.get_selected_row()
                if sel is not None:
                    self._on_completion_row_activated(self._completion_listbox, sel)
                    return True

        if has_ctrl_or_super or is_alt:
            return False

        # Editable entries should keep normal typing & Home/End cursor behavior
        if self._editable:
            if not self.is_popup_open() and keyval in (key_down, key_kp_down):
                self.select_next()
                return True
            if not self.is_popup_open() and keyval in (key_up, key_kp_up):
                self.select_prev()
                return True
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
        self.close_completions_popup()
        self.close_popup()


# ---------------------------------------------------------------------------
# UiStateMnemonicController: Real Win32 WM_UPDATEUISTATE (UISF_HIDEACCEL)
# ---------------------------------------------------------------------------

class UiStateMnemonicController:
    """
    Authentic Windows 7 `WM_UPDATEUISTATE` (`UISF_HIDEACCEL`) mnemonic cue controller.

    - Registered buttons display plain text WITHOUT underlines by default.
    - Pressing `Alt` or `F10` activates mnemonic cue mode (`show_mnemonics()`), swapping
      registered button labels to Pango `<u>X</u>` underlined markup and toggling
      `.aero7-show-mnemonics` on the window.
    - Dismissing via `Escape`, pointer click, `Alt` release toggle, or window focus loss
      restores plain text (`hide_mnemonics()`).
    """

    def __init__(self, window: Gtk.Widget | None = None) -> None:
        self._window: Gtk.Widget | None = None
        self._visible: bool = False
        self._entries: list[dict[str, Any]] = []
        self._menubar_ctrl: Win32MenuBarController | None = None
        self._alt_down_alone: bool = False
        self._key_ctrl: Gtk.EventControllerKey | None = None
        self._click_ctrl: Gtk.GestureClick | None = None
        if window is not None:
            self.attach_window(window)

    @property
    def is_visible(self) -> bool:
        return self._visible

    def attach_window(self, window: Gtk.Widget) -> None:
        if window is None or self._window is window:
            return
        self._window = window
        try:
            kc = Gtk.EventControllerKey()
            if hasattr(Gtk, "PropagationPhase"):
                kc.set_propagation_phase(Gtk.PropagationPhase.CAPTURE)
            kc.connect("key-pressed", self._on_window_key_pressed)
            kc.connect("key-released", self._on_window_key_released)
            window.add_controller(kc)
            self._key_ctrl = kc
        except Exception:
            self._key_ctrl = None
        try:
            gc = Gtk.GestureClick()
            gc.set_button(0)
            if hasattr(Gtk, "PropagationPhase"):
                gc.set_propagation_phase(Gtk.PropagationPhase.CAPTURE)
            gc.connect("pressed", self._on_window_pointer_pressed)
            window.add_controller(gc)
            self._click_ctrl = gc
        except Exception:
            self._click_ctrl = None
        try:
            window.connect("notify::is-active", self._on_window_active_changed)
        except Exception:
            pass

    @staticmethod
    def _ensure_button_label(button: Gtk.Widget, plain_text: str) -> Gtk.Label | None:
        try:
            if hasattr(button, "set_use_underline"):
                button.set_use_underline(False)
        except Exception:
            pass
        try:
            child = button.get_child() if hasattr(button, "get_child") else None
        except Exception:
            child = None
        if isinstance(child, Gtk.Label):
            return child
        if child is not None and hasattr(child, "get_first_child"):
            try:
                cur = child.get_first_child()
                while cur is not None:
                    if isinstance(cur, Gtk.Label):
                        return cur
                    cur = cur.get_next_sibling()
            except Exception:
                pass
        if child is None and hasattr(button, "set_child"):
            try:
                lbl = Gtk.Label(label=plain_text)
                button.set_child(lbl)
                return lbl
            except Exception:
                pass
        return None

    def _apply_entry_state(self, entry: dict[str, Any]) -> None:
        lbl = entry.get("label_widget")
        btn = entry.get("button")
        if lbl is not None:
            try:
                if self._visible and entry["accel"] is not None:
                    lbl.set_markup(entry["markup"])
                else:
                    lbl.set_text(entry["plain"])
                return
            except Exception:
                pass
        if btn is not None and hasattr(btn, "set_label"):
            try:
                btn.set_label(entry["plain"])
            except Exception:
                pass

    def register_button(self, button: Gtk.Widget, underline_text: str) -> Gtk.Label | None:
        """
        Register `button` with Win32/GTK mnemonic text (`_File`, `&Apply`, `应用(A)`, `文件(&F)`).
        Displays plain text by default (`UISF_HIDEACCEL`) and swaps to Pango underlined markup
        while mnemonic cues are visible.
        """
        plain, markup, accel = parse_mnemonic_label(underline_text)
        try:
            setattr(button, "_uistate_mnemonic_raw", str(underline_text))
            setattr(button, "_uistate_mnemonic_accel", accel)
            setattr(button, "_uistate_mnemonic_plain", plain)
            setattr(button, "_uistate_mnemonic_markup", markup)
        except Exception:
            pass

        lbl = self._ensure_button_label(button, plain)
        for existing in self._entries:
            if existing["button"] is button:
                existing["raw"] = str(underline_text)
                existing["plain"] = plain
                existing["markup"] = markup
                existing["accel"] = accel
                if lbl is not None:
                    existing["label_widget"] = lbl
                self._apply_entry_state(existing)
                return existing.get("label_widget")

        record: dict[str, Any] = {
            "button": button,
            "label_widget": lbl,
            "raw": str(underline_text),
            "plain": plain,
            "markup": markup,
            "accel": accel,
        }
        self._entries.append(record)
        self._apply_entry_state(record)
        return lbl

    def unregister_button(self, button: Gtk.Widget) -> bool:
        for idx, entry in enumerate(self._entries):
            if entry["button"] is button:
                self._entries.pop(idx)
                return True
        return False

    def show_mnemonics(self) -> None:
        """Reveal Pango underlined mnemonic cues across all registered buttons."""
        self._visible = True
        if self._window is not None:
            try:
                self._window.add_css_class("aero7-show-mnemonics")
            except Exception:
                pass
        for entry in list(self._entries):
            self._apply_entry_state(entry)

    def hide_mnemonics(self) -> None:
        """Hide mnemonic underlines (`UISF_HIDEACCEL`), restoring crisp plain labels."""
        self._visible = False
        self._alt_down_alone = False
        if self._window is not None:
            try:
                self._window.remove_css_class("aero7-show-mnemonics")
            except Exception:
                pass
        for entry in list(self._entries):
            self._apply_entry_state(entry)

    def get_accel_button(self, char: str, *, exclude_buttons: set[Any] | None = None) -> Gtk.Widget | None:
        needle = (char or "").strip().lower()
        if not needle or len(needle) != 1:
            return None
        excluded = exclude_buttons or set()
        for entry in self._entries:
            if entry["accel"] != needle:
                continue
            btn = entry["button"]
            if btn in excluded:
                continue
            try:
                if hasattr(btn, "get_visible") and btn.get_visible() is False:
                    continue
                if hasattr(btn, "get_sensitive") and btn.get_sensitive() is False:
                    continue
            except Exception:
                pass
            return btn
        return None

    def activate_accel(self, char: str, *, exclude_buttons: set[Any] | None = None) -> bool:
        btn = self.get_accel_button(char, exclude_buttons=exclude_buttons)
        if btn is None:
            return False
        self.hide_mnemonics()
        try:
            if hasattr(btn, "emit"):
                btn.emit("clicked")
                return True
        except Exception:
            pass
        try:
            if hasattr(btn, "activate"):
                btn.activate()
                return True
        except Exception:
            pass
        return False

    def _on_window_active_changed(self, *_args: Any) -> None:
        if self._window is None:
            return
        try:
            if hasattr(self._window, "is_active") and not self._window.is_active():
                if self._visible:
                    self.hide_mnemonics()
        except Exception:
            pass

    def _on_window_pointer_pressed(self, *_args: Any) -> None:
        if self._visible and (self._menubar_ctrl is None or not self._menubar_ctrl.is_open()):
            self.hide_mnemonics()

    def _on_window_key_pressed(
        self,
        _ctrl: Gtk.EventControllerKey,
        keyval: int,
        _keycode: int,
        state: Gdk.ModifierType,
    ) -> bool:
        key_alt_l = getattr(Gdk, "KEY_Alt_L", 0xFFE9)
        key_alt_r = getattr(Gdk, "KEY_Alt_R", 0xFFEA)
        key_f10 = getattr(Gdk, "KEY_F10", 0xFFC7)
        key_esc = getattr(Gdk, "KEY_Escape", 0xFF1B)

        mod_type = getattr(Gdk, "ModifierType", None)
        alt_mask = int(getattr(mod_type, "ALT_MASK", 0)) if mod_type else 0
        ctrl_mask = int(getattr(mod_type, "CONTROL_MASK", 0)) if mod_type else 0
        super_mask = int(getattr(mod_type, "SUPER_MASK", 0)) if mod_type else 0
        shift_mask = int(getattr(mod_type, "SHIFT_MASK", 0)) if mod_type else 0
        st = int(state)
        is_alt = bool(st & alt_mask)
        has_other_mod = bool(st & (ctrl_mask | super_mask))

        # When a Win32MenuBarController owns this window, let it orchestrate Alt/F10/Esc
        if self._menubar_ctrl is not None:
            if is_alt and not has_other_mod:
                ch = _keyval_to_char(keyval)
                if ch:
                    mb_buttons = {e["button"] for e in self._menubar_ctrl._entries}
                    mb_labels = [self._menubar_ctrl._button_label_text(e["button"]) for e in self._menubar_ctrl._entries]
                    if match_menubar_mnemonic(mb_labels, ch) is None:
                        if self.activate_accel(ch, exclude_buttons=mb_buttons):
                            return True
            return False

        if keyval in (key_alt_l, key_alt_r) and not has_other_mod:
            self._alt_down_alone = True
            self.show_mnemonics()
            return False

        self._alt_down_alone = False

        if keyval == key_f10 and not has_other_mod and not is_alt and not (st & shift_mask):
            if self._visible:
                self.hide_mnemonics()
            else:
                self.show_mnemonics()
            return True

        if keyval == key_esc and self._visible:
            self.hide_mnemonics()
            return False

        if is_alt and not has_other_mod:
            ch = _keyval_to_char(keyval)
            if ch and self.activate_accel(ch):
                return True

        return False

    def _on_window_key_released(
        self,
        _ctrl: Gtk.EventControllerKey,
        keyval: int,
        _keycode: int,
        _state: Gdk.ModifierType,
    ) -> None:
        if self._menubar_ctrl is not None:
            return
        key_alt_l = getattr(Gdk, "KEY_Alt_L", 0xFFE9)
        key_alt_r = getattr(Gdk, "KEY_Alt_R", 0xFFEA)
        if keyval not in (key_alt_l, key_alt_r):
            return
        if self._alt_down_alone:
            self._alt_down_alone = False
            # Keep mnemonics visible after bare Alt release if any button has an accel, else hide
            if not any(e["accel"] is not None for e in self._entries):
                self.hide_mnemonics()
        elif self._visible:
            self.hide_mnemonics()

    def destroy(self) -> None:
        self._entries.clear()
        self._menubar_ctrl = None
        self._window = None
        self._key_ctrl = None
        self._click_ctrl = None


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
        window: Gtk.Widget | None = None,
        wire_clicks: bool = True,
    ) -> None:
        self._entries: list[dict[str, Any]] = []
        self._active_index: int | None = None
        self._switching: bool = False
        self._wire_clicks = bool(wire_clicks)
        self._menubar = menubar
        self._window: Gtk.Widget | None = None
        self._window_key_ctrl: Gtk.EventControllerKey | None = None
        self._uistate: UiStateMnemonicController | None = None
        self._alt_down_alone: bool = False
        self._mnemonics_visible: bool = False
        self._menubar_focused: bool = False
        self._opened_by_keyboard: bool = False

        if menubar is not None:
            try:
                bar_mot = Gtk.EventControllerMotion()
                bar_mot.connect("motion", self._on_menubar_motion)
                menubar.add_controller(bar_mot)
            except Exception:
                pass
            if window is None and hasattr(menubar, "connect"):
                try:
                    menubar.connect("realize", lambda *_a: self._auto_attach_window())
                except Exception:
                    pass

        if window is not None:
            self.attach_window(window)

        if entries:
            for btn, menu in entries:
                self.register(btn, menu)

    def _auto_attach_window(self) -> None:
        if self._window is not None or self._menubar is None:
            return
        try:
            root = self._menubar.get_root()
            if root is not None:
                self.attach_window(root)
        except Exception:
            pass

    def attach_window(self, window: Gtk.Widget) -> None:
        """Bind bare Alt / F10 activation & `.aero7-show-mnemonics` toggle onto `window`."""
        if self._window is window or window is None:
            return
        self._window = window
        uistate = getattr(window, "uistate_mnemonics", None)
        if (
            uistate is not None
            and hasattr(uistate, "show_mnemonics")
            and hasattr(uistate, "hide_mnemonics")
            and hasattr(uistate, "register_button")
        ):
            self._uistate = uistate
            uistate._menubar_ctrl = self
            for entry in self._entries:
                btn = entry["button"]
                raw_lbl = entry.get("underline_text") or self._button_label_text(btn)
                if raw_lbl:
                    uistate.register_button(btn, raw_lbl)
        try:
            kc = Gtk.EventControllerKey()
            if hasattr(Gtk, "PropagationPhase"):
                kc.set_propagation_phase(Gtk.PropagationPhase.CAPTURE)
            kc.connect("key-pressed", self._on_window_key_pressed)
            kc.connect("key-released", self._on_window_key_released)
            window.add_controller(kc)
            self._window_key_ctrl = kc
        except Exception:
            self._window_key_ctrl = None

    def set_mnemonics_visible(self, visible: bool) -> None:
        """Toggle the `.aero7-show-mnemonics` CSS class and real WM_UPDATEUISTATE underlines."""
        flag = bool(visible)
        self._mnemonics_visible = flag
        if self._uistate is not None:
            if flag:
                self._uistate.show_mnemonics()
            else:
                self._uistate.hide_mnemonics()
        for target in (self._window, self._menubar):
            if target is None:
                continue
            try:
                if flag:
                    target.add_css_class("aero7-show-mnemonics")
                else:
                    target.remove_css_class("aero7-show-mnemonics")
            except Exception:
                pass

    def _button_label_text(self, button: Gtk.Widget) -> str:
        raw = getattr(button, "_uistate_mnemonic_raw", None)
        if raw:
            return str(raw)
        try:
            if hasattr(button, "get_label"):
                lbl = button.get_label()
                if lbl:
                    return str(lbl)
            if hasattr(button, "get_child"):
                ch = button.get_child()
                if ch is not None and hasattr(ch, "get_text"):
                    return str(ch.get_text())
        except Exception:
            pass
        return ""

    def activate_menubar_focus(self) -> bool:
        """Focus the first visible menubar button and reveal Win32 mnemonic underlines."""
        for entry in self._entries:
            btn = entry["button"]
            try:
                if hasattr(btn, "get_visible") and not btn.get_visible():
                    continue
                if hasattr(btn, "get_sensitive") and not btn.get_sensitive():
                    continue
                self._menubar_focused = True
                self.set_mnemonics_visible(True)
                btn.grab_focus()
                return True
            except Exception:
                continue
        return False

    def deactivate_menubar_focus(self) -> None:
        self._menubar_focused = False
        self._alt_down_alone = False
        self.close_all()
        self.set_mnemonics_visible(False)

    def _on_window_key_pressed(
        self,
        _ctrl: Gtk.EventControllerKey,
        keyval: int,
        _keycode: int,
        state: Gdk.ModifierType,
    ) -> bool:
        key_alt_l = getattr(Gdk, "KEY_Alt_L", 0xFFE9)
        key_alt_r = getattr(Gdk, "KEY_Alt_R", 0xFFEA)
        key_f10 = getattr(Gdk, "KEY_F10", 0xFFC7)
        key_esc = getattr(Gdk, "KEY_Escape", 0xFF1B)

        mod_type = getattr(Gdk, "ModifierType", None)
        alt_mask = int(getattr(mod_type, "ALT_MASK", 0)) if mod_type else 0
        ctrl_mask = int(getattr(mod_type, "CONTROL_MASK", 0)) if mod_type else 0
        super_mask = int(getattr(mod_type, "SUPER_MASK", 0)) if mod_type else 0
        shift_mask = int(getattr(mod_type, "SHIFT_MASK", 0)) if mod_type else 0
        st = int(state)
        is_alt = bool(st & alt_mask)
        has_other_mod = bool(st & (ctrl_mask | super_mask))

        # Bare Alt press begins mnemonic reveal & arms release toggle
        if keyval in (key_alt_l, key_alt_r) and not has_other_mod:
            self._alt_down_alone = True
            self.set_mnemonics_visible(True)
            return False

        # Pressing any other key cancels bare-Alt release toggle
        self._alt_down_alone = False

        # F10 toggles Win32 menu bar focus mode + mnemonics
        if keyval == key_f10 and not has_other_mod and not is_alt and not (st & shift_mask):
            if self._active_index is not None or self._menubar_focused:
                self.deactivate_menubar_focus()
            else:
                self.activate_menubar_focus()
            return True

        if keyval == key_esc and (self._active_index is not None or self._menubar_focused or self._mnemonics_visible):
            self.deactivate_menubar_focus()
            return True

        # Alt + <mnemonic> opens matching top-level menu directly
        if is_alt and not has_other_mod:
            ch = _keyval_to_char(keyval)
            if ch:
                labels = [self._button_label_text(e["button"]) for e in self._entries]
                hit_idx = match_menubar_mnemonic(labels, ch)
                if hit_idx is not None:
                    self._menubar_focused = True
                    self.set_mnemonics_visible(True)
                    self.open_index(hit_idx, focus_first=True)
                    return True

        return False

    def _on_window_key_released(
        self,
        _ctrl: Gtk.EventControllerKey,
        keyval: int,
        _keycode: int,
        _state: Gdk.ModifierType,
    ) -> None:
        key_alt_l = getattr(Gdk, "KEY_Alt_L", 0xFFE9)
        key_alt_r = getattr(Gdk, "KEY_Alt_R", 0xFFEA)
        if keyval not in (key_alt_l, key_alt_r):
            return
        if self._alt_down_alone:
            self._alt_down_alone = False
            if self._active_index is not None or self._menubar_focused:
                self.deactivate_menubar_focus()
            else:
                self.activate_menubar_focus()
        elif self._active_index is None and not self._menubar_focused:
            self.set_mnemonics_visible(False)

    @property
    def active_index(self) -> int | None:
        return self._active_index

    def is_open(self) -> bool:
        return self._active_index is not None

    def register(
        self,
        button: Gtk.Widget,
        popover: Any = None,
        *,
        factory: Callable[[Gtk.Widget], Any] | None = None,
        builder: Callable[[Win32MenuPopover], None] | None = None,
        underline_text: str | None = None,
    ) -> int:
        """Register a `(button, popover)` (or `(button, factory=...)` / `(button, builder=...)`) top-level menu pair."""
        if factory is not None:
            resolved_popover = None
            resolved_factory = factory
        else:
            is_callable_factory = callable(popover) and not hasattr(popover, "popup")
            resolved_popover = None if is_callable_factory else popover
            resolved_factory = popover if is_callable_factory else None

        raw_lbl = underline_text if underline_text is not None else self._button_label_text(button)
        if self._uistate is not None and raw_lbl:
            self._uistate.register_button(button, raw_lbl)

        entry: dict[str, Any] = {
            "button": button,
            "popover": resolved_popover,
            "factory": resolved_factory,
            "builder": builder,
            "dynamic_popover": None,
            "underline_text": raw_lbl,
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
                self._menubar_focused = False
                self._opened_by_keyboard = False
                self.set_mnemonics_visible(False)

        pop.connect("closed", _on_pop_closed)

    def _resolve_popover(self, entry: dict[str, Any], *, show_accels: bool = False) -> Any:
        if entry["popover"] is not None:
            pop = entry["popover"]
            if hasattr(pop, "set_show_accels"):
                pop.set_show_accels(show_accels)
            return pop
        factory = entry["factory"]
        builder = entry["builder"]
        btn = entry["button"]
        if factory is not None:
            created = factory(btn)
            if created is not None:
                if hasattr(created, "set_show_accels"):
                    created.set_show_accels(show_accels)
                entry["dynamic_popover"] = created
                self._wire_popover(entry, created)
                return created
        if builder is not None:
            pop = Win32MenuPopover(btn, min_width=168, show_accels=show_accels)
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
            show_accels = bool(focus_first or self._mnemonics_visible or self._menubar_focused or self._opened_by_keyboard)
            self._opened_by_keyboard = show_accels
            pop = self._resolve_popover(target, show_accels=show_accels)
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
        self._menubar_focused = False
        if idx is not None and 0 <= idx < len(self._entries):
            self._switching = True
            try:
                self._close_entry_popover(self._entries[idx])
            finally:
                self._switching = False
        self.set_mnemonics_visible(False)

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
        self.deactivate_menubar_focus()
        if self._uistate is not None and self._uistate._menubar_ctrl is self:
            self._uistate._menubar_ctrl = None
        self._uistate = None
        self._entries.clear()
        self._menubar = None
        self._window = None
        self._window_key_ctrl = None


# Complete reverse re-export if aero7_controls was imported before aero7_window finished
if not hasattr(_a7w, "parse_mnemonic_label"):
    _a7w.parse_mnemonic_label = parse_mnemonic_label
if not hasattr(_a7w, "UiStateMnemonicController"):
    _a7w.UiStateMnemonicController = UiStateMnemonicController
if not hasattr(_a7w, "Win32SplitButton"):
    _a7w.Win32SplitButton = Win32SplitButton
if not hasattr(_a7w, "Win32ComboBox"):
    _a7w.Win32ComboBox = Win32ComboBox
if not hasattr(_a7w, "Win32MenuBarController"):
    _a7w.Win32MenuBarController = Win32MenuBarController
