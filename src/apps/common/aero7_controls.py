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
import math
import re
import sys
import time
from pathlib import Path
from typing import Any, Callable, NamedTuple, Sequence

try:
    import cairo
except Exception:  # pragma: no cover - headless environments without pycairo
    cairo = None  # type: ignore[assignment]

import gi

gi.require_version("Gtk", "4.0")
gi.require_version("Gdk", "4.0")

from gi.repository import Gdk, GLib, Gtk, Pango  # noqa: E402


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
        ns_lbl = getattr(button, "_aero7_nine_slice_label", None)
        if ns_lbl is not None and isinstance(ns_lbl, Gtk.Label):
            return ns_lbl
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


# ---------------------------------------------------------------------------
# Win7 UxTheme Sprite Cache, 3px Corner-Locked 9-Slice & Dual-Frame Animation
# ---------------------------------------------------------------------------

PUSHBUTTON_STATES: tuple[str, ...] = (
    "normal",
    "hover",
    "pressed",
    "defaulted",
    "defaulted-anim",
    "disabled",
)
SCROLLBAR_DIRECTIONS: tuple[str, ...] = ("up", "down", "left", "right")
SCROLLBAR_BG_STATES: tuple[str, ...] = (
    "normal",
    "hover",
    "pressed",
    "disabled",
    "trackhover",
)
SCROLLBAR_GLYPH_STATES: tuple[str, ...] = ("normal", "hover", "pressed", "disabled")

SCROLLBAR_STEPPER_SIZE: int = 17
STEPPER_REPEAT_INITIAL_MS: int = 320
STEPPER_REPEAT_INTERVAL_MS: int = 45
STEPPER_DEFAULT_INCREMENT: float = 32.0

_NINE_SLICE_EXCLUDED_CLASSES: frozenset[str] = frozenset(
    {
        "minimize",
        "maximize",
        "close",
        "aero7-cap-btn",
        "titlebutton",
        "flat",
    }
)

# Authentic Win7 aero.msstyles PushButton (Button:p1) transition durations (ms)
UXTHEME_PUSHBUTTON_TRANSITIONS_MS: dict[tuple[str, str], int] = {
    ("normal", "hover"): 225,
    ("hover", "normal"): 1000,
    ("normal", "pressed"): 150,
    ("hover", "pressed"): 150,
    ("defaulted", "pressed"): 150,
    ("defaulted-anim", "pressed"): 150,
    ("pressed", "hover"): 150,
    ("pressed", "normal"): 150,
    ("pressed", "defaulted"): 150,
    ("defaulted", "hover"): 225,
    ("defaulted-anim", "hover"): 225,
    ("hover", "defaulted"): 1000,
    ("defaulted", "defaulted-anim"): 2000,
    ("defaulted-anim", "defaulted"): 2000,
    ("normal", "defaulted"): 225,
    ("defaulted", "normal"): 225,
    ("defaulted-anim", "normal"): 225,
}


class NineSlicePatch(NamedTuple):
    """Single 9-slice region pairing source sprite pixels with destination rect."""

    name: str
    src: tuple[float, float, float, float]
    dst: tuple[float, float, float, float]


class TransitionFrame(NamedTuple):
    """Dual-frame alpha cross-fade sample produced by UxThemeBufferedTransition."""

    prev_state: str
    prev_alpha: float
    curr_state: str
    curr_alpha: float
    progress: float
    animating: bool


def _default_repo_root() -> Path:
    """Resolve repository root when running from `<repo>/src/apps/common/`."""
    here = Path(__file__).resolve()
    parents = here.parents
    if len(parents) >= 4:
        return parents[3]
    return parents[-1]


def default_msstyles_search_dirs(
    *,
    home_dir: Path | str | None = None,
    repo_root: Path | str | None = None,
) -> tuple[Path, ...]:
    """
    Return the ordered runtime search directories for extracted Win7 aero.msstyles
    sprites (strict priority: user theme -> system theme -> repo local-assets -> repo dist).
    """
    home = Path(home_dir) if home_dir is not None else Path.home()
    repo = Path(repo_root) if repo_root is not None else _default_repo_root()
    return (
        home / ".themes" / "Aero7-Glass" / "gtk-4.0" / "assets" / "msstyles",
        Path("/usr/share/themes/Aero7-Glass/gtk-4.0/assets/msstyles"),
        repo / "local-assets" / "msstyles" / "gtk",
        repo / "dist" / "themes" / "Aero7-Glass" / "gtk-4.0" / "assets" / "msstyles",
    )


def _normalize_button_state(state: str) -> str:
    st = str(state or "normal").strip().lower()
    if st == "default":
        return "defaulted"
    if st in PUSHBUTTON_STATES:
        return st
    return "normal"


class Aero7ThemeSpriteCache:
    """
    Runtime sprite resolver & Cairo ImageSurface cache for extracted Win7
    `aero.msstyles` PushButton and ScrollBar stepper PNGs with graceful
    missing-asset fallback to clean-room Cairo vector rendering.
    """

    def __init__(
        self,
        search_dirs: Sequence[Path | str] | None = None,
        *,
        surface_loader: Callable[[Path], Any] | None = None,
    ) -> None:
        if search_dirs is None:
            self._search_dirs: tuple[Path, ...] = default_msstyles_search_dirs()
        else:
            self._search_dirs = tuple(Path(p) for p in search_dirs)
        self._surface_loader = surface_loader
        self._path_cache: dict[str, Path | None] = {}
        self._surface_cache: dict[str, Any] = {}

    @property
    def search_dirs(self) -> tuple[Path, ...]:
        return self._search_dirs

    def clear(self) -> None:
        self._path_cache.clear()
        self._surface_cache.clear()

    def resolve_path(self, filename: str) -> Path | None:
        """Resolve `filename` across `search_dirs` in strict priority order."""
        name = str(filename or "").strip()
        if not name or "/" in name or "\\" in name or ".." in name:
            return None
        if name in self._path_cache:
            return self._path_cache[name]
        found: Path | None = None
        for root in self._search_dirs:
            try:
                cand = root / name
                if cand.is_file():
                    found = cand
                    break
            except OSError:
                continue
        self._path_cache[name] = found
        return found

    def get_surface(self, filename: str) -> Any | None:
        """Load and cache a Cairo ImageSurface for `filename`, or None if unavailable."""
        name = str(filename or "").strip()
        if not name:
            return None
        if name in self._surface_cache:
            return self._surface_cache[name]
        path = self.resolve_path(name)
        if path is None:
            self._surface_cache[name] = None
            return None
        surf: Any = None
        if self._surface_loader is not None:
            try:
                surf = self._surface_loader(path)
            except Exception:
                surf = None
        elif cairo is not None and hasattr(cairo, "ImageSurface") and hasattr(
            cairo.ImageSurface, "create_from_png"
        ):
            try:
                surf = cairo.ImageSurface.create_from_png(str(path))
            except Exception:
                surf = None
        self._surface_cache[name] = surf
        return surf

    def get_button_surface(self, state: str) -> Any | None:
        st = _normalize_button_state(state)
        surf = self.get_surface(f"btn-{st}.png")
        if surf is None and st == "defaulted-anim":
            surf = self.get_surface("btn-defaulted.png")
        return surf

    def get_scrollbar_arrow_bg_surface(self, direction: str, state: str) -> Any | None:
        d = str(direction or "up").strip().lower()
        st = str(state or "normal").strip().lower()
        if d not in SCROLLBAR_DIRECTIONS:
            return None
        if st not in SCROLLBAR_BG_STATES:
            st = "normal"
        surf = self.get_surface(f"scrollbar-arrow-bg-{d}-{st}.png")
        if surf is None and st == "trackhover":
            surf = self.get_surface(f"scrollbar-arrow-bg-{d}-normal.png")
        return surf

    def get_scrollbar_arrow_glyph_surface(self, direction: str, state: str) -> Any | None:
        d = str(direction or "up").strip().lower()
        st = str(state or "normal").strip().lower()
        if d not in SCROLLBAR_DIRECTIONS:
            return None
        if st == "trackhover" or st not in SCROLLBAR_GLYPH_STATES:
            st = "normal"
        return self.get_surface(f"scrollbar-arrow-{d}-{st}.png")

    def has_button_sprites(self) -> bool:
        return self.resolve_path("btn-normal.png") is not None

    def has_scrollbar_sprites(self) -> bool:
        return self.resolve_path("scrollbar-arrow-bg-up-normal.png") is not None


_THEME_SPRITE_CACHE_SINGLETON: Aero7ThemeSpriteCache | None = None


def get_theme_sprite_cache() -> Aero7ThemeSpriteCache:
    """Return the process-wide singleton Aero7ThemeSpriteCache."""
    global _THEME_SPRITE_CACHE_SINGLETON
    if _THEME_SPRITE_CACHE_SINGLETON is None:
        _THEME_SPRITE_CACHE_SINGLETON = Aero7ThemeSpriteCache()
    return _THEME_SPRITE_CACHE_SINGLETON


def compute_nine_slice_rects(
    src_w: int,
    src_h: int,
    dst_w: int,
    dst_h: int,
    inset: int = 3,
) -> list[NineSlicePatch]:
    """
    Compute strict corner-locked 9-slice patches (`SIZINGMARGINS=(inset, inset, inset, inset)`).

    Invariants:
      - 4 corners are drawn at exact 1:1 unstretched pixels whenever
        `dst_w >= 2 * inset` and `dst_h >= 2 * inset` (and source is large enough).
      - Top & bottom edges stretch horizontally only (`dst_h == src_h == inset`).
      - Left & right edges stretch vertically only (`dst_w == src_w == inset`).
      - Center fills the remaining interior.
      - Tiny targets (e.g. `4x4` with `inset=3`) gracefully clamp corners without
        overlap, gap, or negative dimensions; sum of destination patch areas == `dst_w * dst_h`.
    """
    sw = int(src_w)
    sh = int(src_h)
    dw = int(dst_w)
    dh = int(dst_h)
    if sw <= 0 or sh <= 0 or dw <= 0 or dh <= 0:
        return []

    ins = max(0, int(inset))
    if ins == 0:
        return [
            NineSlicePatch(
                "center",
                (0.0, 0.0, float(sw), float(sh)),
                (0.0, 0.0, float(dw), float(dh)),
            )
        ]

    # Source corner insets (reserve >=1px stretchable center when source >= 3px)
    if sw >= 2 * ins + 1:
        sl = ins
        sr = ins
    elif sw >= 3:
        sl = min(ins, (sw - 1) // 2)
        sr = min(ins, sw - 1 - sl)
    else:
        sl = 0
        sr = 0

    if sh >= 2 * ins + 1:
        st = ins
        sb = ins
    elif sh >= 3:
        st = min(ins, (sh - 1) // 2)
        sb = min(ins, sh - 1 - st)
    else:
        st = 0
        sb = 0

    # Destination corner dimensions (exact 1:1 when space allows; proportional clamp on tiny targets)
    if dw >= sl + sr:
        dl = sl
        dr = sr
        dcw = dw - dl - dr
    else:
        dl = dw // 2
        dr = dw - dl
        sl = min(sl, dl)
        sr = min(sr, dr)
        dcw = 0

    if dh >= st + sb:
        dt = st
        db = sb
        dch = dh - dt - db
    else:
        dt = dh // 2
        db = dh - dt
        st = min(st, dt)
        sb = min(sb, db)
        dch = 0

    scw = sw - sl - sr
    sch = sh - st - sb

    cols: list[tuple[str, float, float, float, float]] = [
        ("left", 0.0, float(sl), 0.0, float(dl)),
        ("center", float(sl), float(scw), float(dl), float(dcw)),
        ("right", float(sw - sr), float(sr), float(dw - dr), float(dr)),
    ]
    rows: list[tuple[str, float, float, float, float]] = [
        ("top", 0.0, float(st), 0.0, float(dt)),
        ("middle", float(st), float(sch), float(dt), float(dch)),
        ("bottom", float(sh - sb), float(sb), float(dh - db), float(db)),
    ]

    name_map = {
        ("top", "left"): "top-left",
        ("top", "center"): "top",
        ("top", "right"): "top-right",
        ("middle", "left"): "left",
        ("middle", "center"): "center",
        ("middle", "right"): "right",
        ("bottom", "left"): "bottom-left",
        ("bottom", "center"): "bottom",
        ("bottom", "right"): "bottom-right",
    }

    patches: list[NineSlicePatch] = []
    for r_key, sy, r_sh, dy, r_dh in rows:
        if r_sh <= 0.0 or r_dh <= 0.0:
            continue
        for c_key, sx, c_sw, dx, c_dw in cols:
            if c_sw <= 0.0 or c_dw <= 0.0:
                continue
            patches.append(
                NineSlicePatch(
                    name_map[(r_key, c_key)],
                    (sx, sy, c_sw, r_sh),
                    (dx, dy, c_dw, r_dh),
                )
            )
    return patches


def draw_nine_slice_surface(
    cr: Any,
    surface: Any,
    dst_w: int | float,
    dst_h: int | float,
    inset: int = 3,
    alpha: float = 1.0,
) -> bool:
    """
    Paint `surface` onto Cairo context `cr` at `(0, 0, dst_w, dst_h)` using strict
    corner-locked 9-slice geometry so 4 corners remain exact 1:1 unstretched pixels.
    """
    a = min(1.0, max(0.0, float(alpha)))
    if cr is None or surface is None or a <= 0.0:
        return False
    dw = int(round(float(dst_w)))
    dh = int(round(float(dst_h)))
    if dw <= 0 or dh <= 0:
        return False
    try:
        src_w = int(surface.get_width())
        src_h = int(surface.get_height())
    except Exception:
        return False
    patches = compute_nine_slice_rects(src_w, src_h, dw, dh, inset=inset)
    if not patches:
        return False

    for patch in patches:
        sx, sy, sw, sh = patch.src
        dx, dy, pdw, pdh = patch.dst
        scale_x = pdw / sw
        scale_y = pdh / sh
        is_one_to_one = abs(scale_x - 1.0) < 1e-6 and abs(scale_y - 1.0) < 1e-6

        cr.save()
        cr.rectangle(dx, dy, pdw, pdh)
        cr.clip()
        cr.translate(dx, dy)
        if not is_one_to_one:
            cr.scale(scale_x, scale_y)

        sub = None
        if hasattr(surface, "create_for_rectangle"):
            try:
                sub = surface.create_for_rectangle(sx, sy, sw, sh)
            except Exception:
                sub = None
        if sub is not None:
            cr.set_source_surface(sub, 0.0, 0.0)
        else:
            cr.set_source_surface(surface, -sx, -sy)

        pat = cr.get_source() if hasattr(cr, "get_source") else None
        if pat is not None and cairo is not None:
            try:
                if hasattr(pat, "set_extend") and hasattr(cairo, "EXTEND_PAD"):
                    pat.set_extend(cairo.EXTEND_PAD)
                if hasattr(pat, "set_filter"):
                    filt = (
                        getattr(cairo, "FILTER_NEAREST", None)
                        if is_one_to_one
                        else getattr(cairo, "FILTER_BILINEAR", None)
                    )
                    if filt is not None:
                        pat.set_filter(filt)
            except Exception:
                pass

        if a >= 0.999:
            cr.paint()
        else:
            cr.paint_with_alpha(a)
        cr.restore()
    return True


def _cairo_rounded_rect_path(
    cr: Any,
    x: float,
    y: float,
    w: float,
    h: float,
    r: float,
) -> None:
    rad = max(0.0, min(float(r), w / 2.0, h / 2.0))
    if rad <= 0.01:
        cr.rectangle(x, y, w, h)
        return
    cr.new_sub_path()
    cr.arc(x + w - rad, y + rad, rad, -math.pi / 2.0, 0.0)
    cr.arc(x + w - rad, y + h - rad, rad, 0.0, math.pi / 2.0)
    cr.arc(x + rad, y + h - rad, rad, math.pi / 2.0, math.pi)
    cr.arc(x + rad, y + rad, rad, math.pi, 1.5 * math.pi)
    cr.close_path()


def draw_win7_pushbutton_fallback(
    cr: Any,
    width: int | float,
    height: int | float,
    state: str = "normal",
    alpha: float = 1.0,
) -> None:
    """Clean-room Win7 Aero glossy PushButton Cairo vector fallback when BYOA sprites are absent."""
    a = min(1.0, max(0.0, float(alpha)))
    w = float(width)
    h = float(height)
    if cr is None or w <= 1.0 or h <= 1.0 or a <= 0.0:
        return
    st = _normalize_button_state(state)

    # Clean-room Win7 PushButton two-band gloss stops & border colors
    palettes: dict[str, tuple[tuple[float, float, float], ...]] = {
        "normal": (
            (0.949, 0.949, 0.949),
            (0.922, 0.922, 0.922),
            (0.867, 0.867, 0.867),
            (0.812, 0.812, 0.812),
            (0.439, 0.439, 0.439),  # outer border #707070
            (1.000, 1.000, 1.000),  # inner highlight
        ),
        "hover": (
            (0.918, 0.965, 0.992),
            (0.851, 0.941, 0.988),
            (0.745, 0.902, 0.992),
            (0.655, 0.851, 0.961),
            (0.235, 0.498, 0.694),  # outer border #3C7FB1
            (0.950, 0.988, 1.000),
        ),
        "pressed": (
            (0.898, 0.957, 0.988),
            (0.769, 0.898, 0.965),
            (0.596, 0.820, 0.937),
            (0.408, 0.702, 0.859),
            (0.173, 0.384, 0.545),  # outer border #2C628B
            (0.680, 0.855, 0.945),
        ),
        "defaulted": (
            (0.949, 0.949, 0.949),
            (0.922, 0.922, 0.922),
            (0.867, 0.867, 0.867),
            (0.812, 0.812, 0.812),
            (0.235, 0.498, 0.694),  # #3C7FB1 default ring
            (0.745, 0.902, 0.992),  # #BEE6FD inner cyan glow
        ),
        "defaulted-anim": (
            (0.929, 0.973, 0.996),
            (0.867, 0.949, 0.992),
            (0.784, 0.918, 0.992),
            (0.710, 0.878, 0.976),
            (0.180, 0.569, 0.835),  # bright cyan breathing border
            (0.349, 0.761, 0.973),  # #59C2F8 intensified breathing halo
        ),
        "disabled": (
            (0.957, 0.957, 0.957),
            (0.957, 0.957, 0.957),
            (0.957, 0.957, 0.957),
            (0.957, 0.957, 0.957),
            (0.678, 0.698, 0.710),  # #ADB2B5
            (0.980, 0.980, 0.980),
        ),
    }
    c0, c1, c2, c3, border_rgb, inner_rgb = palettes.get(st, palettes["normal"])

    use_group = a < 0.999 and hasattr(cr, "push_group") and hasattr(cr, "pop_group_to_source")
    cr.save()
    if use_group:
        cr.push_group()
        eff_a = 1.0
    else:
        eff_a = a

    try:
        _cairo_rounded_rect_path(cr, 0.5, 0.5, w - 1.0, h - 1.0, 2.0)
        if cairo is not None and hasattr(cairo, "LinearGradient"):
            grad = cairo.LinearGradient(0.0, 0.5, 0.0, h - 0.5)
            grad.add_color_stop_rgba(0.0, c0[0], c0[1], c0[2], eff_a)
            grad.add_color_stop_rgba(0.47, c1[0], c1[1], c1[2], eff_a)
            grad.add_color_stop_rgba(0.50, c2[0], c2[1], c2[2], eff_a)
            grad.add_color_stop_rgba(1.0, c3[0], c3[1], c3[2], eff_a)
            cr.set_source(grad)
        else:
            cr.set_source_rgba(c1[0], c1[1], c1[2], eff_a)
        cr.fill_preserve()

        cr.set_line_width(1.0)
        cr.set_source_rgba(border_rgb[0], border_rgb[1], border_rgb[2], eff_a)
        cr.stroke()

        # Inner bevel / default cyan halo
        if w > 4.0 and h > 4.0:
            _cairo_rounded_rect_path(cr, 1.5, 1.5, w - 3.0, h - 3.0, 1.5)
            inner_a = eff_a * (0.92 if st in ("defaulted", "defaulted-anim") else 0.72)
            cr.set_line_width(1.0)
            cr.set_source_rgba(inner_rgb[0], inner_rgb[1], inner_rgb[2], inner_a)
            cr.stroke()
    finally:
        if use_group:
            cr.pop_group_to_source()
            cr.paint_with_alpha(a)
        cr.restore()


def _draw_win7_scrollbar_arrow_glyph(
    cr: Any,
    width: float,
    height: float,
    direction: str,
    state: str,
) -> None:
    """Draw a crisp pixel-aligned clean-room Win7 scrollbar chevron triangle."""
    cx = width / 2.0
    cy = height / 2.0
    if state == "disabled":
        r, g, b = (0.64, 0.65, 0.67)
    elif state in ("hover", "pressed"):
        r, g, b = (0.12, 0.16, 0.22)
    else:
        r, g, b = (0.37, 0.39, 0.42)

    cr.save()
    cr.set_source_rgba(r, g, b, 1.0)
    cr.new_path()
    if direction == "up":
        cr.move_to(cx, cy - 2.5)
        cr.line_to(cx + 3.5, cy + 1.8)
        cr.line_to(cx - 3.5, cy + 1.8)
    elif direction == "down":
        cr.move_to(cx, cy + 2.5)
        cr.line_to(cx + 3.5, cy - 1.8)
        cr.line_to(cx - 3.5, cy - 1.8)
    elif direction == "left":
        cr.move_to(cx - 2.5, cy)
        cr.line_to(cx + 1.8, cy - 3.5)
        cr.line_to(cx + 1.8, cy + 3.5)
    else:
        cr.move_to(cx + 2.5, cy)
        cr.line_to(cx - 1.8, cy - 3.5)
        cr.line_to(cx - 1.8, cy + 3.5)
    cr.close_path()
    cr.fill()
    cr.restore()


def draw_win7_scrollbar_stepper_fallback(
    cr: Any,
    width: int | float,
    height: int | float,
    direction: str = "up",
    state: str = "normal",
) -> None:
    """Clean-room Win7 17x17 scrollbar stepper plate + arrow glyph Cairo fallback."""
    w = float(width)
    h = float(height)
    if cr is None or w <= 1.0 or h <= 1.0:
        return
    d = str(direction or "up").strip().lower()
    st = str(state or "normal").strip().lower()

    cr.save()
    # Base trough background (#F0F0F0)
    cr.set_source_rgba(0.941, 0.941, 0.941, 1.0)
    cr.rectangle(0.0, 0.0, w, h)
    cr.fill()

    if st in ("trackhover", "hover", "pressed"):
        if st == "pressed":
            top_c, mid_c, bot_c, brd_c = (
                (0.87, 0.95, 0.99),
                (0.65, 0.85, 0.96),
                (0.45, 0.74, 0.90),
                (0.17, 0.38, 0.55),
            )
        elif st == "hover":
            top_c, mid_c, bot_c, brd_c = (
                (0.92, 0.97, 1.00),
                (0.80, 0.92, 0.99),
                (0.68, 0.87, 0.97),
                (0.24, 0.50, 0.69),
            )
        else:  # trackhover
            top_c, mid_c, bot_c, brd_c = (
                (0.96, 0.96, 0.96),
                (0.91, 0.91, 0.91),
                (0.85, 0.85, 0.85),
                (0.64, 0.66, 0.69),
            )
        _cairo_rounded_rect_path(cr, 0.5, 0.5, w - 1.0, h - 1.0, 1.5)
        if cairo is not None and hasattr(cairo, "LinearGradient"):
            if d in ("up", "down"):
                grad = cairo.LinearGradient(0.5, 0.0, w - 0.5, 0.0)
            else:
                grad = cairo.LinearGradient(0.0, 0.5, 0.0, h - 0.5)
            grad.add_color_stop_rgba(0.0, *top_c, 1.0)
            grad.add_color_stop_rgba(0.5, *mid_c, 1.0)
            grad.add_color_stop_rgba(1.0, *bot_c, 1.0)
            cr.set_source(grad)
        else:
            cr.set_source_rgba(*mid_c, 1.0)
        cr.fill_preserve()
        cr.set_line_width(1.0)
        cr.set_source_rgba(*brd_c, 1.0)
        cr.stroke()

    glyph_st = "normal" if st == "trackhover" else st
    _draw_win7_scrollbar_arrow_glyph(cr, w, h, d, glyph_st)
    cr.restore()


def lookup_pushbutton_transition_ms(from_state: str, to_state: str) -> int:
    """Return the exact Win7 aero.msstyles PushButton cross-fade duration in ms."""
    src = _normalize_button_state(from_state)
    dst = _normalize_button_state(to_state)
    if src == dst:
        return 0
    if src == "disabled" or dst == "disabled":
        return 0
    return int(UXTHEME_PUSHBUTTON_TRANSITIONS_MS.get((src, dst), 150))


class UxThemeBufferedTransition:
    """
    Pure-Python Win7 `BeginBufferedAnimation` Dual-Frame Pixel Alpha Cross-Fade
    controller with exact `aero.msstyles` durations, smooth easing, `CStoryboard`-like
    zero-pop mid-flight retargeting, and idle completion (`is_animating == False`).
    """

    def __init__(
        self,
        initial_state: str = "normal",
        *,
        clock_ms: Callable[[], float] | None = None,
    ) -> None:
        self._clock_ms: Callable[[], float] = (
            clock_ms if clock_ms is not None else (lambda: time.monotonic() * 1000.0)
        )
        init = _normalize_button_state(initial_state)
        self._prev_state: str = init
        self._curr_state: str = init
        self._start_ms: float = float(self._clock_ms())
        self._duration_ms: float = 0.0
        self._base_blend: float = 0.0
        self._animating: bool = False
        self._pulse_enabled: bool = False

    def _now(self, now_ms: float | None = None) -> float:
        return float(self._clock_ms()) if now_ms is None else float(now_ms)

    @property
    def prev_state(self) -> str:
        return self._prev_state

    @property
    def curr_state(self) -> str:
        return self._curr_state

    @property
    def duration_ms(self) -> float:
        return self._duration_ms

    @property
    def pulse_enabled(self) -> bool:
        return self._pulse_enabled

    @property
    def is_animating(self) -> bool:
        return self._animating

    def _ease(self, raw_t: float) -> float:
        t = min(1.0, max(0.0, float(raw_t)))
        if {self._prev_state, self._curr_state} == {"defaulted", "defaulted-anim"}:
            return 0.5 - 0.5 * math.cos(math.pi * t)
        inv = 1.0 - t
        return 1.0 - inv * inv * inv

    def _current_curr_alpha(self, now: float) -> tuple[float, float]:
        if not self._animating or self._duration_ms <= 0.0:
            return (1.0, 1.0)
        elapsed = max(0.0, now - self._start_ms)
        if elapsed >= self._duration_ms:
            return (1.0, 1.0)
        raw_t = elapsed / self._duration_ms
        eased = self._ease(raw_t)
        curr_alpha = self._base_blend + (1.0 - self._base_blend) * eased
        curr_alpha = min(1.0, max(0.0, curr_alpha))
        return (curr_alpha, raw_t)

    def _start_next_pulse_leg(self, now: float) -> None:
        nxt = "defaulted-anim" if self._curr_state == "defaulted" else "defaulted"
        self._prev_state = self._curr_state
        self._curr_state = nxt
        self._base_blend = 0.0
        self._duration_ms = float(lookup_pushbutton_transition_ms(self._prev_state, nxt))
        self._start_ms = now
        self._animating = self._duration_ms > 0.0

    def snap_to(self, state: str, now_ms: float | None = None) -> TransitionFrame:
        """Immediately settle at `state` with zero ongoing animation (`is_animating == False`)."""
        now = self._now(now_ms)
        st = _normalize_button_state(state)
        self._prev_state = st
        self._curr_state = st
        self._start_ms = now
        self._duration_ms = 0.0
        self._base_blend = 0.0
        self._animating = False
        return TransitionFrame(st, 0.0, st, 1.0, 1.0, False)

    def set_pulse_enabled(self, enabled: bool, now_ms: float | None = None) -> bool:
        """
        Enable or pause the 2000ms `defaulted <-> defaulted-anim` breathing pulse.
        Disabling while pulsing settles cleanly so idle CPU stays at 0%.
        """
        now = self._now(now_ms)
        want = bool(enabled)
        if want == self._pulse_enabled:
            if want and not self._animating and self._curr_state in ("defaulted", "defaulted-anim"):
                self._start_next_pulse_leg(now)
            return self._animating

        self.advance(now)
        self._pulse_enabled = want
        if want:
            if not self._animating and self._curr_state in ("defaulted", "defaulted-anim"):
                self._start_next_pulse_leg(now)
        else:
            if {self._prev_state, self._curr_state} <= {"defaulted", "defaulted-anim"}:
                self.snap_to("defaulted", now)
        return self._animating

    def transition_to(
        self,
        target_state: str,
        now_ms: float | None = None,
        *,
        pulse_enabled: bool | None = None,
    ) -> bool:
        """
        Begin (or seamlessly retarget mid-flight) a dual-frame cross-fade toward `target_state`.
        Returns True iff an active transition or breathing pulse is now animating.
        """
        now = self._now(now_ms)
        target = _normalize_button_state(target_state)
        self.advance(now)

        if pulse_enabled is not None:
            self._pulse_enabled = bool(pulse_enabled)

        # If pulse is active and caller re-asserts "defaulted" while already breathing, keep breathing
        if (
            self._pulse_enabled
            and target == "defaulted"
            and self._curr_state in ("defaulted", "defaulted-anim")
            and self._prev_state in ("defaulted", "defaulted-anim")
        ):
            if not self._animating:
                self._start_next_pulse_leg(now)
            return self._animating

        if target == self._curr_state:
            if not self._pulse_enabled and self._curr_state == "defaulted-anim":
                self.snap_to("defaulted", now)
            return self._animating

        if target == "disabled":
            self._pulse_enabled = False
            self.snap_to("disabled", now)
            return False

        if self._animating:
            w_curr, _raw_t = self._current_curr_alpha(now)
            if target == self._prev_state and 0.0 < w_curr < 1.0:
                # Seamless zero-pop mid-flight reversal (CStoryboard handoff)
                full_dur = float(lookup_pushbutton_transition_ms(self._curr_state, target))
                old_curr = self._curr_state
                self._prev_state = old_curr
                self._curr_state = target
                self._base_blend = 1.0 - w_curr
                self._duration_ms = max(1.0, full_dur * w_curr) if full_dur > 0.0 else 0.0
                self._start_ms = now
                self._animating = self._duration_ms > 0.0
            else:
                # Three-way retargeting (e.g. normal->hover interrupted by click->pressed)
                anchor = self._curr_state if w_curr >= 0.5 else self._prev_state
                dur = float(lookup_pushbutton_transition_ms(anchor, target))
                self._prev_state = anchor
                self._curr_state = target
                self._base_blend = 0.0
                self._duration_ms = dur
                self._start_ms = now
                self._animating = dur > 0.0
        else:
            dur = float(lookup_pushbutton_transition_ms(self._curr_state, target))
            self._prev_state = self._curr_state
            self._curr_state = target
            self._base_blend = 0.0
            self._duration_ms = dur
            self._start_ms = now
            self._animating = dur > 0.0

        if not self._animating:
            self._prev_state = self._curr_state
            self._base_blend = 0.0
            if self._pulse_enabled and self._curr_state in ("defaulted", "defaulted-anim"):
                self._start_next_pulse_leg(now)

        return self._animating

    def advance(self, now_ms: float | None = None) -> TransitionFrame:
        """Advance state machine to `now_ms` and return the current dual-frame sample."""
        now = self._now(now_ms)
        if not self._animating:
            if self._pulse_enabled and self._curr_state in ("defaulted", "defaulted-anim"):
                self._start_next_pulse_leg(now)
            else:
                return TransitionFrame(
                    self._curr_state, 0.0, self._curr_state, 1.0, 1.0, False
                )

        elapsed = max(0.0, now - self._start_ms)
        if self._duration_ms <= 0.0 or elapsed >= self._duration_ms:
            self._prev_state = self._curr_state
            self._base_blend = 0.0
            self._duration_ms = 0.0
            self._animating = False
            if self._pulse_enabled and self._curr_state in ("defaulted", "defaulted-anim"):
                self._start_next_pulse_leg(now)
                return TransitionFrame(
                    self._prev_state, 1.0, self._curr_state, 0.0, 0.0, True
                )
            return TransitionFrame(
                self._curr_state, 0.0, self._curr_state, 1.0, 1.0, False
            )

        curr_alpha, raw_t = self._current_curr_alpha(now)
        prev_alpha = max(0.0, 1.0 - curr_alpha)
        return TransitionFrame(
            self._prev_state,
            prev_alpha,
            self._curr_state,
            curr_alpha,
            raw_t,
            True,
        )


class Aero7NineSliceController:
    """
    Attaches Win7 3px corner-locked 9-slice rendering and idle-safe 60Hz
    `BeginBufferedAnimation` dual-frame cross-fade to any standard `Gtk.Button`.
    """

    def __init__(
        self,
        button: Gtk.Button,
        *,
        sprite_cache: Aero7ThemeSpriteCache | None = None,
        inset: int = 3,
        clock_ms: Callable[[], float] | None = None,
        initial_label: str | None = None,
    ) -> None:
        self._button = button
        self._cache = sprite_cache if sprite_cache is not None else get_theme_sprite_cache()
        self._inset = max(0, int(inset))
        self._hovered: bool = False
        self._pressed: bool = False
        self._key_pressed: bool = False
        self._backdrop: bool = False
        self._mapped: bool = False
        self._destroyed: bool = False
        self._timer_id: int = 0
        self._root_window: Any = None
        self._root_active_sig_id: int = 0

        try:
            if hasattr(button, "get_mapped") and button.get_mapped() is True:
                self._mapped = True
        except Exception:
            pass

        # Extract or build interior label while preserving UiStateMnemonicController label reference
        existing_child: Any = None
        label_widget: Gtk.Label | None = None
        try:
            existing_child = button.get_child() if hasattr(button, "get_child") else None
        except Exception:
            existing_child = None

        if existing_child is not None:
            if isinstance(existing_child, Gtk.Label):
                label_widget = existing_child
            try:
                button.set_child(None)
            except Exception:
                pass
        else:
            txt = initial_label
            if txt is None and hasattr(button, "get_label"):
                try:
                    txt = button.get_label()
                except Exception:
                    txt = ""
            label_widget = Gtk.Label(label=str(txt or ""))
            label_widget.add_css_class("aero7-nineslice-label")
            existing_child = label_widget

        self._label: Gtk.Label | None = label_widget
        if self._label is not None:
            try:
                self._label.add_css_class("aero7-nineslice-label")
            except Exception:
                pass

        self._overlay = Gtk.Overlay()
        self._overlay.add_css_class("aero7-nineslice-overlay")
        self._overlay.set_hexpand(True)
        self._overlay.set_vexpand(True)

        self._bg_canvas = Gtk.DrawingArea()
        self._bg_canvas.add_css_class("aero7-nineslice-canvas")
        self._bg_canvas.set_hexpand(True)
        self._bg_canvas.set_vexpand(True)
        if hasattr(self._bg_canvas, "set_can_target"):
            try:
                self._bg_canvas.set_can_target(False)
            except Exception:
                pass
        self._bg_canvas.set_draw_func(self._on_draw)
        self._overlay.set_child(self._bg_canvas)

        self._content_box = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=4)
        self._content_box.add_css_class("aero7-nineslice-content")
        self._content_box.set_halign(Gtk.Align.CENTER)
        self._content_box.set_valign(Gtk.Align.CENTER)
        self._content_box.set_hexpand(True)
        self._content_box.set_vexpand(True)
        if hasattr(self._content_box, "set_can_target"):
            try:
                self._content_box.set_can_target(False)
            except Exception:
                pass
        self._content_box.append(existing_child)
        self._overlay.add_overlay(self._content_box)
        if hasattr(self._overlay, "set_measure_overlay"):
            try:
                self._overlay.set_measure_overlay(self._content_box, True)
            except Exception:
                pass
        if hasattr(self._overlay, "set_clip_overlay"):
            try:
                self._overlay.set_clip_overlay(self._content_box, False)
            except Exception:
                pass

        button.set_child(self._overlay)
        button.add_css_class("aero7-nineslice-btn")
        try:
            setattr(button, "_aero7_nine_slice_controller", self)
            if self._label is not None:
                setattr(button, "_aero7_nine_slice_label", self._label)
        except Exception:
            pass

        init_state, init_pulse = self._compute_target_state()
        self._transition = UxThemeBufferedTransition(initial_state=init_state, clock_ms=clock_ms)
        if init_pulse:
            self._transition.set_pulse_enabled(True)

        self._install_controllers()
        if self._mapped and self._transition.is_animating:
            self._ensure_timer()

    @staticmethod
    def is_excluded_button(button: Any) -> bool:
        """Return True iff `button` is a window caption / flat / titlebutton that must never be touched."""
        if button is None:
            return True
        try:
            if hasattr(button, "has_css_class"):
                for cls in _NINE_SLICE_EXCLUDED_CLASSES:
                    if button.has_css_class(cls) is True:
                        return True
            if hasattr(button, "get_css_classes"):
                classes = set(button.get_css_classes() or ())
                if classes & _NINE_SLICE_EXCLUDED_CLASSES:
                    return True
        except Exception:
            pass
        return False

    @property
    def transition(self) -> UxThemeBufferedTransition:
        return self._transition

    @property
    def sprite_cache(self) -> Aero7ThemeSpriteCache:
        return self._cache

    @property
    def overlay(self) -> Gtk.Overlay:
        return self._overlay

    @property
    def canvas(self) -> Gtk.DrawingArea:
        return self._bg_canvas

    @property
    def label_widget(self) -> Gtk.Label | None:
        return self._label

    @property
    def is_timer_active(self) -> bool:
        return self._timer_id != 0

    def _install_controllers(self) -> None:
        motion = Gtk.EventControllerMotion()
        motion.connect("enter", self._on_hover_enter)
        motion.connect("leave", self._on_hover_leave)
        self._button.add_controller(motion)

        click = Gtk.GestureClick()
        click.set_button(1)
        if hasattr(Gtk, "PropagationPhase") and hasattr(click, "set_propagation_phase"):
            try:
                click.set_propagation_phase(Gtk.PropagationPhase.CAPTURE)
            except Exception:
                pass
        click.connect("pressed", self._on_press_begin)
        click.connect("released", self._on_press_end)
        click.connect("stopped", self._on_press_end)
        click.connect("unpaired-release", self._on_press_end)
        self._button.add_controller(click)

        key_ctrl = Gtk.EventControllerKey()
        key_ctrl.connect("key-pressed", self._on_key_pressed)
        key_ctrl.connect("key-released", self._on_key_released)
        self._button.add_controller(key_ctrl)

        for sig, cb in (
            ("state-flags-changed", self._on_state_flags_changed),
            ("notify::sensitive", self._on_sensitive_changed),
            ("notify::css-classes", self._on_css_classes_changed),
            ("map", self._on_map),
            ("unmap", self._on_unmap),
            ("destroy", self._on_destroy),
        ):
            try:
                self._button.connect(sig, cb)
            except Exception:
                pass

    def _is_sensitive(self) -> bool:
        try:
            if hasattr(self._button, "get_sensitive") and self._button.get_sensitive() is False:
                return False
        except Exception:
            pass
        return True

    def _is_default_button(self) -> bool:
        try:
            if hasattr(self._button, "has_css_class"):
                if self._button.has_css_class("default") is True:
                    return True
                if self._button.has_css_class("suggested-action") is True:
                    return True
        except Exception:
            pass
        return False

    def _compute_target_state(self) -> tuple[str, bool]:
        if not self._is_sensitive():
            return ("disabled", False)
        if self._pressed or self._key_pressed:
            return ("pressed", False)
        if self._hovered:
            return ("hover", False)
        if self._is_default_button():
            want_pulse = self._mapped and not self._backdrop
            return ("defaulted", want_pulse)
        return ("normal", False)

    def _ensure_timer(self) -> None:
        if self._destroyed or not self._mapped or self._timer_id:
            return
        if not self._transition.is_animating:
            return
        try:
            tid = GLib.timeout_add(16, self._on_tick)
            self._timer_id = int(tid) if tid else 0
        except Exception:
            self._timer_id = 0

    def _stop_timer(self) -> None:
        if self._timer_id:
            try:
                GLib.source_remove(self._timer_id)
            except Exception:
                pass
            self._timer_id = 0

    def _on_tick(self) -> bool:
        if self._destroyed or not self._mapped:
            self._timer_id = 0
            return bool(getattr(GLib, "SOURCE_REMOVE", False))
        frame = self._transition.advance()
        try:
            self._bg_canvas.queue_draw()
        except Exception:
            pass
        if not frame.animating:
            self._timer_id = 0
            return bool(getattr(GLib, "SOURCE_REMOVE", False))
        return bool(getattr(GLib, "SOURCE_CONTINUE", True))

    def sync_widget_state(self, *, snap: bool = False) -> None:
        """Re-evaluate button hover/pressed/default/disabled/backdrop state and update transition."""
        if self._destroyed:
            return
        target, want_pulse = self._compute_target_state()
        if snap or not self._mapped:
            self._transition.set_pulse_enabled(False)
            self._transition.snap_to(target)
            self._stop_timer()
        else:
            animating = self._transition.transition_to(target, pulse_enabled=want_pulse)
            if animating:
                self._ensure_timer()
            else:
                self._stop_timer()
        try:
            self._bg_canvas.queue_draw()
        except Exception:
            pass

    def _on_hover_enter(self, *_args: Any) -> None:
        self._hovered = True
        self.sync_widget_state()

    def _on_hover_leave(self, *_args: Any) -> None:
        self._hovered = False
        self.sync_widget_state()

    def _on_press_begin(self, *_args: Any) -> None:
        self._pressed = True
        self.sync_widget_state()

    def _on_press_end(self, *_args: Any) -> None:
        if self._pressed:
            self._pressed = False
            self.sync_widget_state()

    def _on_key_pressed(
        self,
        _ctrl: Gtk.EventControllerKey,
        keyval: int,
        _keycode: int,
        _state: Gdk.ModifierType,
    ) -> bool:
        if keyval in (
            getattr(Gdk, "KEY_space", 0x020),
            getattr(Gdk, "KEY_Return", 0xFF0D),
            getattr(Gdk, "KEY_KP_Enter", 0xFF8D),
        ):
            self._key_pressed = True
            self.sync_widget_state()
        return False

    def _on_key_released(
        self,
        _ctrl: Gtk.EventControllerKey,
        keyval: int,
        _keycode: int,
        _state: Gdk.ModifierType,
    ) -> None:
        if self._key_pressed and keyval in (
            getattr(Gdk, "KEY_space", 0x020),
            getattr(Gdk, "KEY_Return", 0xFF0D),
            getattr(Gdk, "KEY_KP_Enter", 0xFF8D),
        ):
            self._key_pressed = False
            self.sync_widget_state()

    def _on_state_flags_changed(self, *_args: Any) -> None:
        state_flags_cls = getattr(Gtk, "StateFlags", None)
        if state_flags_cls is not None and hasattr(self._button, "get_state_flags"):
            try:
                flags = self._button.get_state_flags()
                if flags is not None:
                    self._backdrop = bool(flags & state_flags_cls.BACKDROP)
                    if bool(flags & state_flags_cls.INSENSITIVE):
                        self._hovered = False
                        self._pressed = False
                        self._key_pressed = False
            except Exception:
                pass
        self.sync_widget_state()

    def _on_sensitive_changed(self, *_args: Any) -> None:
        if not self._is_sensitive():
            self._hovered = False
            self._pressed = False
            self._key_pressed = False
        self.sync_widget_state()

    def _on_css_classes_changed(self, *_args: Any) -> None:
        self.sync_widget_state()

    def _detach_root_listener(self) -> None:
        if self._root_window is not None and self._root_active_sig_id:
            try:
                self._root_window.disconnect(self._root_active_sig_id)
            except Exception:
                pass
        self._root_window = None
        self._root_active_sig_id = 0

    def _on_root_active_changed(self, *_args: Any) -> None:
        win = self._root_window
        if win is not None and hasattr(win, "is_active"):
            try:
                self._backdrop = not bool(win.is_active())
            except Exception:
                pass
        self.sync_widget_state()

    def _on_map(self, *_args: Any) -> None:
        self._mapped = True
        self._detach_root_listener()
        try:
            root = self._button.get_root() if hasattr(self._button, "get_root") else None
        except Exception:
            root = None
        if root is not None and root is not self._button and hasattr(root, "is_active"):
            try:
                self._backdrop = not bool(root.is_active())
                self._root_window = root
                self._root_active_sig_id = int(
                    root.connect("notify::is-active", self._on_root_active_changed) or 0
                )
            except Exception:
                self._root_window = None
                self._root_active_sig_id = 0
        self.sync_widget_state()

    def _on_unmap(self, *_args: Any) -> None:
        self._mapped = False
        self._hovered = False
        self._pressed = False
        self._key_pressed = False
        self._detach_root_listener()
        self._transition.set_pulse_enabled(False)
        target, _ = self._compute_target_state()
        self._transition.snap_to(target)
        self._stop_timer()

    def _on_destroy(self, *_args: Any) -> None:
        self._destroyed = True
        self._mapped = False
        self._detach_root_listener()
        self._transition.set_pulse_enabled(False)
        self._stop_timer()

    def _paint_single_state(
        self,
        cr: Any,
        width: int,
        height: int,
        state: str,
        alpha: float,
    ) -> None:
        surf = self._cache.get_button_surface(state)
        if surf is not None:
            draw_nine_slice_surface(cr, surf, width, height, inset=self._inset, alpha=alpha)
        else:
            draw_win7_pushbutton_fallback(cr, width, height, state=state, alpha=alpha)

    def paint_frame(
        self,
        cr: Any,
        width: int,
        height: int,
        frame: TransitionFrame,
    ) -> None:
        """Composite `frame.prev_state` at `prev_alpha` and `frame.curr_state` at `curr_alpha`."""
        if cr is None or width <= 0 or height <= 0:
            return
        if frame.prev_alpha <= 0.001 or frame.prev_state == frame.curr_state:
            self._paint_single_state(cr, width, height, frame.curr_state, 1.0)
            return

        # True Win7 BeginBufferedAnimation dual-frame linear pixel alpha blend
        has_group = (
            hasattr(cr, "push_group")
            and hasattr(cr, "pop_group_to_source")
            and hasattr(cr, "set_operator")
            and cairo is not None
            and hasattr(cairo, "OPERATOR_ADD")
            and hasattr(cairo, "OPERATOR_SOURCE")
        )
        if has_group:
            cr.save()
            cr.push_group()
            cr.set_operator(cairo.OPERATOR_SOURCE)
            self._paint_single_state(cr, width, height, frame.prev_state, frame.prev_alpha)
            cr.set_operator(cairo.OPERATOR_ADD)
            self._paint_single_state(cr, width, height, frame.curr_state, frame.curr_alpha)
            cr.pop_group_to_source()
            cr.paint()
            cr.restore()
        else:
            self._paint_single_state(cr, width, height, frame.prev_state, frame.prev_alpha)
            self._paint_single_state(cr, width, height, frame.curr_state, frame.curr_alpha)

    def _on_draw(
        self,
        _area: Gtk.DrawingArea,
        cr: Any,
        width: int,
        height: int,
    ) -> None:
        frame = self._transition.advance()
        self.paint_frame(cr, width, height, frame)
        if not frame.animating:
            self._stop_timer()


def attach_aero7_nine_slice_button(
    button: Gtk.Button,
    *,
    sprite_cache: Aero7ThemeSpriteCache | None = None,
    inset: int = 3,
    clock_ms: Callable[[], float] | None = None,
    initial_label: str | None = None,
) -> Aero7NineSliceController | None:
    """
    Upgrade a standard `Gtk.Button` in-place with Win7 3px corner-locked 9-slice
    rendering and dual-frame `BeginBufferedAnimation` cross-fade.
    Never modifies window caption buttons (`.minimize`, `.maximize`, `.close`, `.aero7-cap-btn`).
    """
    if Aero7NineSliceController.is_excluded_button(button):
        return None
    existing = getattr(button, "_aero7_nine_slice_controller", None)
    if isinstance(existing, Aero7NineSliceController):
        return existing
    return Aero7NineSliceController(
        button,
        sprite_cache=sprite_cache,
        inset=inset,
        clock_ms=clock_ms,
        initial_label=initial_label,
    )


class Aero7NineSliceButton(Gtk.Button):
    """
    Win7 Aero PushButton (`Gtk.Button` subclass) with built-in 3px corner-locked
    9-slice rendering and dual-frame `BeginBufferedAnimation` cross-fade.
    Preserves full `Gtk.Button`, `DM_SETDEFID`, and `WM_UPDATEUISTATE` compatibility.
    """

    def __init__(
        self,
        label: str = "",
        *,
        button_class: str = "aero7-win7-btn",
        sprite_cache: Aero7ThemeSpriteCache | None = None,
        inset: int = 3,
        clock_ms: Callable[[], float] | None = None,
    ) -> None:
        super().__init__()
        if button_class:
            base_add = getattr(super(), "add_css_class", None)
            if callable(base_add):
                base_add(button_class)
        self._nine_slice_ctrl = attach_aero7_nine_slice_button(
            self,
            sprite_cache=sprite_cache,
            inset=inset,
            clock_ms=clock_ms,
            initial_label=str(label),
        )

    @property
    def nine_slice_controller(self) -> Aero7NineSliceController | None:
        return self._nine_slice_ctrl

    @property
    def transition(self) -> UxThemeBufferedTransition | None:
        return self._nine_slice_ctrl.transition if self._nine_slice_ctrl is not None else None

    def set_label(self, label: str) -> None:
        txt = str(label)
        lbl = getattr(self, "_aero7_nine_slice_label", None)
        if lbl is not None:
            lbl.set_text(txt)
            return
        base_fn = getattr(super(), "set_label", None)
        if callable(base_fn):
            base_fn(txt)

    def get_label(self) -> str:
        lbl = getattr(self, "_aero7_nine_slice_label", None)
        if lbl is not None and hasattr(lbl, "get_text"):
            return str(lbl.get_text())
        base_fn = getattr(super(), "get_label", None)
        return str((base_fn() if callable(base_fn) else "") or "")

    def add_css_class(self, css_class: str) -> None:
        base_fn = getattr(super(), "add_css_class", None)
        if callable(base_fn):
            base_fn(css_class)
        ctrl = getattr(self, "_nine_slice_ctrl", None)
        if ctrl is not None and css_class in ("default", "suggested-action"):
            ctrl.sync_widget_state()

    def remove_css_class(self, css_class: str) -> None:
        base_fn = getattr(super(), "remove_css_class", None)
        if callable(base_fn):
            base_fn(css_class)
        ctrl = getattr(self, "_nine_slice_ctrl", None)
        if ctrl is not None and css_class in ("default", "suggested-action"):
            ctrl.sync_widget_state()

    def set_sensitive(self, sensitive: bool) -> None:
        base_fn = getattr(super(), "set_sensitive", None)
        if callable(base_fn):
            base_fn(sensitive)
        ctrl = getattr(self, "_nine_slice_ctrl", None)
        if ctrl is not None:
            ctrl._on_sensitive_changed()


# ---------------------------------------------------------------------------
# GTK4 Win7 Scrollbar Stepper Wrapper (Aero7ScrolledWindow)
# ---------------------------------------------------------------------------

def should_show_scrollbar_rail(
    policy: Any,
    lower: float,
    upper: float,
    page_size: float,
    *,
    never_policy: Any = None,
    always_policy: Any = None,
) -> bool:
    """
    Determine whether a Win7 scrollbar rail (`▲/▼` or `◀/▶`) should be visible.
    Respects `PolicyType.NEVER` (always hidden), `PolicyType.ALWAYS` (always shown),
    and hides dynamically whenever `upper - lower <= page_size + 0.5`.
    """
    pol_never = never_policy if never_policy is not None else getattr(Gtk.PolicyType, "NEVER", None)
    pol_always = always_policy if always_policy is not None else getattr(Gtk.PolicyType, "ALWAYS", None)
    if pol_never is not None and policy == pol_never:
        return False
    if pol_always is not None and policy == pol_always:
        return True
    span = float(upper) - float(lower)
    return span > (float(page_size) + 0.5)


def compute_stepper_scroll_value(
    value: float,
    lower: float,
    upper: float,
    page_size: float,
    step_increment: float | None,
    direction: str,
    *,
    default_step: float = STEPPER_DEFAULT_INCREMENT,
) -> float:
    """
    Compute the next clamped Win32 `WM_VSCROLL`/`WM_HSCROLL` adjustment value
    for a single stepper click or auto-repeat tick, clamped to `[lower, upper - page_size]`.
    """
    lo = float(lower)
    hi = max(lo, float(upper) - float(page_size))
    step = float(step_increment) if (step_increment is not None and float(step_increment) > 0.0) else float(default_step)
    d = str(direction or "down").strip().lower()
    delta = -step if d in ("up", "left") else step
    nxt = float(value) + delta
    if nxt < lo:
        return lo
    if nxt > hi:
        return hi
    return nxt


class _Aero7ScrollbarStepper(Gtk.DrawingArea):
    """Authentic 17x17 Win7 scrollbar arrow stepper with 320ms/45ms press-and-hold repeat."""

    def __init__(
        self,
        direction: str,
        on_step: Callable[[str], Any],
        *,
        sprite_cache: Aero7ThemeSpriteCache | None = None,
    ) -> None:
        super().__init__()
        self._direction = str(direction).strip().lower()
        self._on_step = on_step
        self._cache = sprite_cache if sprite_cache is not None else get_theme_sprite_cache()
        self._hovered: bool = False
        self._rail_hovered: bool = False
        self._pressed: bool = False
        self._enabled: bool = True
        self._repeat_timer_id: int = 0
        self._repeat_phase: str = "idle"

        self.add_css_class("aero7-scroll-stepper")
        self.add_css_class(f"aero7-scroll-stepper-{self._direction}")
        self.set_content_width(SCROLLBAR_STEPPER_SIZE)
        self.set_content_height(SCROLLBAR_STEPPER_SIZE)
        self.set_size_request(SCROLLBAR_STEPPER_SIZE, SCROLLBAR_STEPPER_SIZE)
        if hasattr(self, "set_focusable"):
            try:
                self.set_focusable(False)
            except Exception:
                pass
        self.set_draw_func(self._on_draw)

        motion = Gtk.EventControllerMotion()
        motion.connect("enter", self._on_enter)
        motion.connect("leave", self._on_leave)
        self.add_controller(motion)

        click = Gtk.GestureClick()
        click.set_button(1)
        click.connect("pressed", self._on_pressed)
        click.connect("released", self._on_released)
        click.connect("stopped", self._on_released)
        click.connect("unpaired-release", self._on_released)
        self.add_controller(click)

        for sig, cb in (("unmap", self._on_teardown), ("destroy", self._on_teardown)):
            try:
                self.connect(sig, cb)
            except Exception:
                pass

    @property
    def direction(self) -> str:
        return self._direction

    @property
    def is_repeating(self) -> bool:
        return self._repeat_timer_id != 0

    def set_enabled(self, enabled: bool) -> None:
        val = bool(enabled)
        if val == self._enabled:
            return
        self._enabled = val
        if not val:
            self._pressed = False
            self._cancel_repeat()
        self.set_sensitive(val)
        self.queue_draw()

    def set_rail_hovered(self, hovered: bool) -> None:
        val = bool(hovered)
        if val != self._rail_hovered:
            self._rail_hovered = val
            self.queue_draw()

    def current_visual_state(self) -> str:
        if not self._enabled or self.get_sensitive() is False:
            return "disabled"
        if self._pressed:
            return "pressed"
        if self._hovered:
            return "hover"
        if self._rail_hovered:
            return "trackhover"
        return "normal"

    def _cancel_repeat(self) -> None:
        if self._repeat_timer_id:
            try:
                GLib.source_remove(self._repeat_timer_id)
            except Exception:
                pass
            self._repeat_timer_id = 0
        self._repeat_phase = "idle"

    def _on_enter(self, *_args: Any) -> None:
        self._hovered = True
        self.queue_draw()

    def _on_leave(self, *_args: Any) -> None:
        self._hovered = False
        if self._pressed:
            self._pressed = False
            self._cancel_repeat()
        self.queue_draw()

    def _on_pressed(self, *_args: Any) -> None:
        if not self._enabled or self.get_sensitive() is False:
            return
        self._pressed = True
        self.queue_draw()
        self._on_step(self._direction)
        self._cancel_repeat()
        self._repeat_phase = "initial"
        try:
            tid = GLib.timeout_add(STEPPER_REPEAT_INITIAL_MS, self._on_initial_repeat)
            self._repeat_timer_id = int(tid) if tid else 0
        except Exception:
            self._repeat_timer_id = 0

    def _on_initial_repeat(self) -> bool:
        self._repeat_timer_id = 0
        if not self._pressed or not self._enabled:
            self._repeat_phase = "idle"
            return bool(getattr(GLib, "SOURCE_REMOVE", False))
        self._on_step(self._direction)
        self._repeat_phase = "repeat"
        try:
            tid = GLib.timeout_add(STEPPER_REPEAT_INTERVAL_MS, self._on_continuous_repeat)
            self._repeat_timer_id = int(tid) if tid else 0
        except Exception:
            self._repeat_timer_id = 0
        return bool(getattr(GLib, "SOURCE_REMOVE", False))

    def _on_continuous_repeat(self) -> bool:
        if not self._pressed or not self._enabled:
            self._repeat_timer_id = 0
            self._repeat_phase = "idle"
            return bool(getattr(GLib, "SOURCE_REMOVE", False))
        self._on_step(self._direction)
        return bool(getattr(GLib, "SOURCE_CONTINUE", True))

    def _on_released(self, *_args: Any) -> None:
        self._pressed = False
        self._cancel_repeat()
        self.queue_draw()

    def _on_teardown(self, *_args: Any) -> None:
        self._hovered = False
        self._rail_hovered = False
        self._pressed = False
        self._cancel_repeat()

    def _on_draw(
        self,
        _area: Gtk.DrawingArea,
        cr: Any,
        width: int,
        height: int,
    ) -> None:
        if cr is None or width <= 0 or height <= 0:
            return
        st = self.current_visual_state()
        bg_surf = self._cache.get_scrollbar_arrow_bg_surface(self._direction, st)
        if bg_surf is not None:
            try:
                bw = int(bg_surf.get_width())
                bh = int(bg_surf.get_height())
            except Exception:
                bw, bh = 0, 0
            if bw > 0 and bh > 0:
                cr.save()
                if bw != width or bh != height:
                    cr.scale(width / float(bw), height / float(bh))
                cr.set_source_surface(bg_surf, 0.0, 0.0)
                cr.paint()
                cr.restore()

                glyph_st = "normal" if st == "trackhover" else st
                glyph_surf = self._cache.get_scrollbar_arrow_glyph_surface(
                    self._direction, glyph_st
                )
                if glyph_surf is not None:
                    try:
                        gw = int(glyph_surf.get_width())
                        gh = int(glyph_surf.get_height())
                    except Exception:
                        gw, gh = 0, 0
                    if gw > 0 and gh > 0:
                        ox = float((width - gw) // 2)
                        oy = float((height - gh) // 2)
                        cr.save()
                        cr.set_source_surface(glyph_surf, ox, oy)
                        pat = cr.get_source() if hasattr(cr, "get_source") else None
                        if pat is not None and cairo is not None and hasattr(pat, "set_filter"):
                            filt = getattr(cairo, "FILTER_NEAREST", None)
                            if filt is not None:
                                try:
                                    pat.set_filter(filt)
                                except Exception:
                                    pass
                        cr.paint()
                        cr.restore()
                        return
                _draw_win7_scrollbar_arrow_glyph(
                    cr, float(width), float(height), self._direction, glyph_st
                )
                return

        draw_win7_scrollbar_stepper_fallback(
            cr, float(width), float(height), direction=self._direction, state=st
        )


class Aero7ScrolledWindow(Gtk.Box):
    """
    Drop-in GTK4 `Gtk.ScrolledWindow` wrapper adding authentic 17px Windows 7
    scrollbar stepper buttons (`▲/▼` vertical rail, `◀/▶` horizontal rail) with
    Win32 `WM_VSCROLL`/`WM_HSCROLL` 320ms/45ms press-and-hold auto-repeat and
    automatic dynamic visibility whenever `upper <= page_size + 0.5`.
    """

    def __init__(
        self,
        *,
        sprite_cache: Aero7ThemeSpriteCache | None = None,
    ) -> None:
        super().__init__(orientation=Gtk.Orientation.VERTICAL, spacing=0)
        self.add_css_class("aero7-scrolled-window")
        self._cache = sprite_cache if sprite_cache is not None else get_theme_sprite_cache()
        self._hpolicy: Any = Gtk.PolicyType.AUTOMATIC
        self._vpolicy: Any = Gtk.PolicyType.AUTOMATIC
        self._vadj_sigs: tuple[Any, list[int]] = (None, [])
        self._hadj_sigs: tuple[Any, list[int]] = (None, [])

        self._grid = Gtk.Grid()
        self._grid.set_row_spacing(0)
        self._grid.set_column_spacing(0)
        self._grid.set_hexpand(True)
        self._grid.set_vexpand(True)

        self._scrolled = Gtk.ScrolledWindow()
        self._scrolled.add_css_class("aero7-scrolled-inner")
        self._scrolled.set_overlay_scrolling(False)
        self._scrolled.set_hexpand(True)
        self._scrolled.set_vexpand(True)

        self._fallback_vadj: Any = None
        self._fallback_hadj: Any = None
        vadj = self._ensure_adjustment("v")
        hadj = self._ensure_adjustment("h")

        # Vertical 17px Win7 scrollbar rail: ▲ + Gtk.Scrollbar + ▼
        self._v_rail = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=0)
        self._v_rail.add_css_class("aero7-scroll-rail-v")
        self._v_rail.set_vexpand(True)
        self._v_rail.set_hexpand(False)

        self.btn_up = _Aero7ScrollbarStepper("up", self.step_scroll, sprite_cache=self._cache)
        self._v_scrollbar = Gtk.Scrollbar(orientation=Gtk.Orientation.VERTICAL)
        self._v_scrollbar.add_css_class("aero7-scroll-bar-v")
        self._v_scrollbar.set_vexpand(True)
        if vadj is not None and hasattr(self._v_scrollbar, "set_adjustment"):
            try:
                self._v_scrollbar.set_adjustment(vadj)
            except Exception:
                pass
        self.btn_down = _Aero7ScrollbarStepper("down", self.step_scroll, sprite_cache=self._cache)

        self._v_rail.append(self.btn_up)
        self._v_rail.append(self._v_scrollbar)
        self._v_rail.append(self.btn_down)

        v_motion = Gtk.EventControllerMotion()
        v_motion.connect("enter", lambda *_a: self._set_v_rail_hover(True))
        v_motion.connect("leave", lambda *_a: self._set_v_rail_hover(False))
        self._v_rail.add_controller(v_motion)

        # Horizontal 17px Win7 scrollbar rail: ◀ + Gtk.Scrollbar + ▶
        self._h_rail = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=0)
        self._h_rail.add_css_class("aero7-scroll-rail-h")
        self._h_rail.set_hexpand(True)
        self._h_rail.set_vexpand(False)

        self.btn_left = _Aero7ScrollbarStepper("left", self.step_scroll, sprite_cache=self._cache)
        self._h_scrollbar = Gtk.Scrollbar(orientation=Gtk.Orientation.HORIZONTAL)
        self._h_scrollbar.add_css_class("aero7-scroll-bar-h")
        self._h_scrollbar.set_hexpand(True)
        if hadj is not None and hasattr(self._h_scrollbar, "set_adjustment"):
            try:
                self._h_scrollbar.set_adjustment(hadj)
            except Exception:
                pass
        self.btn_right = _Aero7ScrollbarStepper("right", self.step_scroll, sprite_cache=self._cache)

        self._h_rail.append(self.btn_left)
        self._h_rail.append(self._h_scrollbar)
        self._h_rail.append(self.btn_right)

        h_motion = Gtk.EventControllerMotion()
        h_motion.connect("enter", lambda *_a: self._set_h_rail_hover(True))
        h_motion.connect("leave", lambda *_a: self._set_h_rail_hover(False))
        self._h_rail.add_controller(h_motion)

        # Bottom-right 17x17 Win7 scrollbar junction corner
        self._corner = Gtk.Box()
        self._corner.add_css_class("aero7-scroll-corner")
        self._corner.set_size_request(SCROLLBAR_STEPPER_SIZE, SCROLLBAR_STEPPER_SIZE)

        self._grid.attach(self._scrolled, 0, 0, 1, 1)
        self._grid.attach(self._v_rail, 1, 0, 1, 1)
        self._grid.attach(self._h_rail, 0, 1, 1, 1)
        self._grid.attach(self._corner, 1, 1, 1, 1)
        self.append(self._grid)

        self._apply_inner_policy()
        self._bind_adjustment("v", vadj)
        self._bind_adjustment("h", hadj)

        for sig, cb in (
            ("notify::vadjustment", self._on_vadj_replaced),
            ("notify::hadjustment", self._on_hadj_replaced),
        ):
            try:
                self._scrolled.connect(sig, cb)
            except Exception:
                pass
        try:
            self.connect("destroy", self._on_destroy)
        except Exception:
            pass

        self.sync_steppers()

    def _ensure_adjustment(self, axis: str) -> Any:
        getter = "get_vadjustment" if axis == "v" else "get_hadjustment"
        setter = "set_vadjustment" if axis == "v" else "set_hadjustment"
        adj = None
        try:
            adj = getattr(self._scrolled, getter)()
        except Exception:
            adj = None
        if adj is not None:
            return adj
        fallback_attr = "_fallback_vadj" if axis == "v" else "_fallback_hadj"
        existing = getattr(self, fallback_attr, None)
        if existing is not None:
            return existing
        try:
            adj = Gtk.Adjustment(
                value=0.0,
                lower=0.0,
                upper=0.0,
                step_increment=STEPPER_DEFAULT_INCREMENT,
                page_increment=100.0,
                page_size=0.0,
            )
        except Exception:
            try:
                adj = Gtk.Adjustment(0.0, 0.0, 0.0)
            except Exception:
                adj = None
        setattr(self, fallback_attr, adj)
        if adj is not None and hasattr(self._scrolled, setter):
            try:
                getattr(self._scrolled, setter)(adj)
            except Exception:
                pass
        return adj

    def _unbind_adjustment(self, axis: str) -> None:
        attr = "_vadj_sigs" if axis == "v" else "_hadj_sigs"
        old_adj, sig_ids = getattr(self, attr)
        if old_adj is not None:
            for sid in sig_ids:
                try:
                    old_adj.disconnect(sid)
                except Exception:
                    pass
        setattr(self, attr, (None, []))

    def _bind_adjustment(self, axis: str, adj: Any) -> None:
        self._unbind_adjustment(axis)
        if adj is None:
            return
        sig_ids: list[int] = []
        for sig in ("changed", "value-changed"):
            try:
                sid = adj.connect(sig, lambda *_a: self.sync_steppers())
                if sid:
                    sig_ids.append(int(sid))
            except Exception:
                pass
        attr = "_vadj_sigs" if axis == "v" else "_hadj_sigs"
        setattr(self, attr, (adj, sig_ids))
        sb = self._v_scrollbar if axis == "v" else self._h_scrollbar
        if hasattr(sb, "set_adjustment"):
            try:
                sb.set_adjustment(adj)
            except Exception:
                pass

    def _on_vadj_replaced(self, *_args: Any) -> None:
        self._bind_adjustment("v", self.get_vadjustment())
        self.sync_steppers()

    def _on_hadj_replaced(self, *_args: Any) -> None:
        self._bind_adjustment("h", self.get_hadjustment())
        self.sync_steppers()

    def _set_v_rail_hover(self, hovered: bool) -> None:
        self.btn_up.set_rail_hovered(hovered)
        self.btn_down.set_rail_hovered(hovered)

    def _set_h_rail_hover(self, hovered: bool) -> None:
        self.btn_left.set_rail_hovered(hovered)
        self.btn_right.set_rail_hovered(hovered)

    def _apply_inner_policy(self) -> None:
        pol_never = Gtk.PolicyType.NEVER
        pol_ext = getattr(Gtk.PolicyType, "EXTERNAL", Gtk.PolicyType.AUTOMATIC)
        inner_h = pol_never if self._hpolicy == pol_never else pol_ext
        inner_v = pol_never if self._vpolicy == pol_never else pol_ext
        try:
            self._scrolled.set_policy(inner_h, inner_v)
        except Exception:
            pass

    @staticmethod
    def _read_adj_bounds(adj: Any) -> tuple[float, float, float, float, float]:
        if adj is None:
            return (0.0, 0.0, 0.0, 0.0, STEPPER_DEFAULT_INCREMENT)

        def _f(name: str, default: float) -> float:
            fn = getattr(adj, name, None)
            if callable(fn):
                try:
                    val = fn()
                    if val is not None:
                        return float(val)
                except Exception:
                    pass
            return default

        return (
            _f("get_value", 0.0),
            _f("get_lower", 0.0),
            _f("get_upper", 0.0),
            _f("get_page_size", 0.0),
            _f("get_step_increment", STEPPER_DEFAULT_INCREMENT),
        )

    def sync_steppers(self) -> tuple[bool, bool]:
        """Recompute and apply vertical/horizontal stepper rail visibility. Returns `(v_vis, h_vis)`."""
        _vv, v_lo, v_hi, v_pg, _v_step = self._read_adj_bounds(self.get_vadjustment())
        _hv, h_lo, h_hi, h_pg, _h_step = self._read_adj_bounds(self.get_hadjustment())

        v_vis = should_show_scrollbar_rail(self._vpolicy, v_lo, v_hi, v_pg)
        h_vis = should_show_scrollbar_rail(self._hpolicy, h_lo, h_hi, h_pg)
        v_scrollable = (v_hi - v_lo) > (v_pg + 0.5)
        h_scrollable = (h_hi - h_lo) > (h_pg + 0.5)

        self._v_rail.set_visible(v_vis)
        self._h_rail.set_visible(h_vis)
        self._corner.set_visible(v_vis and h_vis)
        self.btn_up.set_enabled(v_vis and v_scrollable)
        self.btn_down.set_enabled(v_vis and v_scrollable)
        self.btn_left.set_enabled(h_vis and h_scrollable)
        self.btn_right.set_enabled(h_vis and h_scrollable)
        return (v_vis, h_vis)

    def step_scroll(self, direction: str) -> float:
        """Execute a single Win32 `WM_VSCROLL`/`WM_HSCROLL` step along `direction`."""
        d = str(direction).strip().lower()
        adj = self.get_vadjustment() if d in ("up", "down") else self.get_hadjustment()
        if adj is None:
            return 0.0
        val, lo, hi, pg, step_inc = self._read_adj_bounds(adj)
        nxt = compute_stepper_scroll_value(val, lo, hi, pg, step_inc, d)
        try:
            adj.set_value(nxt)
        except Exception:
            pass
        return nxt

    def _on_destroy(self, *_args: Any) -> None:
        self._unbind_adjustment("v")
        self._unbind_adjustment("h")
        for btn in (self.btn_up, self.btn_down, self.btn_left, self.btn_right):
            btn._on_teardown()

    # -- Full drop-in Gtk.ScrolledWindow proxy API --

    @property
    def scrolled_window(self) -> Gtk.ScrolledWindow:
        return self._scrolled

    def set_child(self, child: Gtk.Widget | None) -> None:
        self._scrolled.set_child(child)
        self.sync_steppers()

    def get_child(self) -> Gtk.Widget | None:
        return self._scrolled.get_child()

    def get_vadjustment(self) -> Any:
        adj = None
        try:
            adj = self._scrolled.get_vadjustment()
        except Exception:
            adj = None
        return adj if adj is not None else self._fallback_vadj

    def get_hadjustment(self) -> Any:
        adj = None
        try:
            adj = self._scrolled.get_hadjustment()
        except Exception:
            adj = None
        return adj if adj is not None else self._fallback_hadj

    def set_policy(self, hscrollbar_policy: Any, vscrollbar_policy: Any) -> None:
        self._hpolicy = hscrollbar_policy
        self._vpolicy = vscrollbar_policy
        self._apply_inner_policy()
        self.sync_steppers()

    def get_policy(self) -> tuple[Any, Any]:
        return (self._hpolicy, self._vpolicy)

    def set_min_content_height(self, height: int) -> None:
        self._scrolled.set_min_content_height(int(height))

    def set_min_content_width(self, width: int) -> None:
        self._scrolled.set_min_content_width(int(width))

    def set_max_content_height(self, height: int) -> None:
        self._scrolled.set_max_content_height(int(height))

    def set_max_content_width(self, width: int) -> None:
        self._scrolled.set_max_content_width(int(width))

    def set_propagate_natural_height(self, propagate: bool) -> None:
        self._scrolled.set_propagate_natural_height(bool(propagate))

    def set_propagate_natural_width(self, propagate: bool) -> None:
        self._scrolled.set_propagate_natural_width(bool(propagate))

    def set_vexpand(self, expand: bool) -> None:
        val = bool(expand)
        base_fn = getattr(super(), "set_vexpand", None)
        if callable(base_fn):
            base_fn(val)
        self._grid.set_vexpand(val)
        self._scrolled.set_vexpand(val)

    def set_hexpand(self, expand: bool) -> None:
        val = bool(expand)
        base_fn = getattr(super(), "set_hexpand", None)
        if callable(base_fn):
            base_fn(val)
        self._grid.set_hexpand(val)
        self._scrolled.set_hexpand(val)

    def set_overlay_scrolling(self, overlay_scrolling: bool) -> None:
        self._scrolled.set_overlay_scrolling(bool(overlay_scrolling))


# Complete reverse re-export if aero7_controls was imported before aero7_window finished
for _export_name, _export_val in (
    ("parse_mnemonic_label", parse_mnemonic_label),
    ("UiStateMnemonicController", UiStateMnemonicController),
    ("Win32SplitButton", Win32SplitButton),
    ("Win32ComboBox", Win32ComboBox),
    ("Win32MenuBarController", Win32MenuBarController),
    ("PUSHBUTTON_STATES", PUSHBUTTON_STATES),
    ("SCROLLBAR_DIRECTIONS", SCROLLBAR_DIRECTIONS),
    ("SCROLLBAR_STEPPER_SIZE", SCROLLBAR_STEPPER_SIZE),
    ("STEPPER_REPEAT_INITIAL_MS", STEPPER_REPEAT_INITIAL_MS),
    ("STEPPER_REPEAT_INTERVAL_MS", STEPPER_REPEAT_INTERVAL_MS),
    ("STEPPER_DEFAULT_INCREMENT", STEPPER_DEFAULT_INCREMENT),
    ("UXTHEME_PUSHBUTTON_TRANSITIONS_MS", UXTHEME_PUSHBUTTON_TRANSITIONS_MS),
    ("NineSlicePatch", NineSlicePatch),
    ("TransitionFrame", TransitionFrame),
    ("default_msstyles_search_dirs", default_msstyles_search_dirs),
    ("Aero7ThemeSpriteCache", Aero7ThemeSpriteCache),
    ("get_theme_sprite_cache", get_theme_sprite_cache),
    ("compute_nine_slice_rects", compute_nine_slice_rects),
    ("draw_nine_slice_surface", draw_nine_slice_surface),
    ("draw_win7_pushbutton_fallback", draw_win7_pushbutton_fallback),
    ("draw_win7_scrollbar_stepper_fallback", draw_win7_scrollbar_stepper_fallback),
    ("lookup_pushbutton_transition_ms", lookup_pushbutton_transition_ms),
    ("UxThemeBufferedTransition", UxThemeBufferedTransition),
    ("Aero7NineSliceController", Aero7NineSliceController),
    ("attach_aero7_nine_slice_button", attach_aero7_nine_slice_button),
    ("Aero7NineSliceButton", Aero7NineSliceButton),
    ("should_show_scrollbar_rail", should_show_scrollbar_rail),
    ("compute_stepper_scroll_value", compute_stepper_scroll_value),
    ("Aero7ScrolledWindow", Aero7ScrolledWindow),
):
    if not hasattr(_a7w, _export_name):
        setattr(_a7w, _export_name, _export_val)
