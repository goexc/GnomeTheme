#!/usr/bin/env python3
"""
Round 4 Track R4-2 Comprehensive Unit & Contract Suite:
Win7 UxTheme 3px Corner-Locked 9-Slice + Dual-Frame `BeginBufferedAnimation`
PushButtons and GTK4 17px Win7 Scrollbar Stepper Wrapper (`Aero7ScrolledWindow`).

Covers:
  1. `compute_nine_slice_rects()` & `draw_nine_slice_surface()` strict 3px corner-lock
     invariants across normal, wide, tall, exact-min, tiny (4x4 / 5x5 / 1x1), and zero targets.
  2. `UxThemeBufferedTransition` exact Win7 `aero.msstyles` duration table (225ms / 1000ms /
     150ms / 2000ms), monotonic alpha blending, `CStoryboard`-like zero-pop mid-flight
     retargeting, idle completion (`is_animating == False`), and mapped-only default breathing.
  3. `Aero7ThemeSpriteCache` 4-tier runtime search priority, path-traversal safety, and
     graceful missing-sprite fallback to clean-room Win7 Cairo vector renderers.
  4. `Aero7NineSliceButton` / `attach_aero7_nine_slice_button`: caption-button exclusion lock,
     idle-safe 60Hz `GLib.timeout_add(16)` teardown (0% idle CPU), `DM_SETDEFID` focus transfer,
     `WM_UPDATEUISTATE` mnemonic underline compatibility, and dialog wiring across
     `make_dialog_footer()`, `Aero7DialogWindow.add_footer_buttons()`, `Aero7TaskDialog`,
     and `Aero7FileDialog`.
  5. `Aero7ScrolledWindow`: 17px vertical/horizontal stepper rails, Win32 `WM_VSCROLL`/`WM_HSCROLL`
     step/clamp math & 320ms/45ms press-and-hold auto-repeat, dynamic auto-hide (`upper <= page_size + 0.5`),
     `PolicyType.NEVER`, `trackhover` state propagation, full drop-in proxy API, and
     `Aero7FileDialog` wiring.
  6. Hygiene & ADR-0003 CSS guards (pure LF, zero inline CSS, pure `9pt` typography, caption lock).

Pure Python standard library `unittest` (zero GTK display server, zero third-party deps).
"""

from __future__ import annotations

import importlib.util
import re
import sys
import tempfile
import types
import unittest
from pathlib import Path
from typing import Any

REPO_ROOT = Path(__file__).resolve().parents[1]
SRC_DIR = REPO_ROOT / "src"
COMMON_DIR = SRC_DIR / "apps" / "common"


def _load_module(name: str, path: Path) -> Any:
    if name in sys.modules:
        return sys.modules[name]
    spec = importlib.util.spec_from_file_location(name, path)
    assert spec and spec.loader
    mod = importlib.util.module_from_spec(spec)
    sys.modules[name] = mod
    spec.loader.exec_module(mod)
    return mod


class _FakeCairoSurface:
    def __init__(self, width: int, height: int, tag: str = "surf") -> None:
        self._w = int(width)
        self._h = int(height)
        self.tag = tag

    def get_width(self) -> int:
        return self._w

    def get_height(self) -> int:
        return self._h

    def create_for_rectangle(self, x: float, y: float, w: float, h: float) -> "_FakeCairoSurface":
        return _FakeCairoSurface(int(w), int(h), tag=f"{self.tag}@({x},{y},{w},{h})")


class _FakeCairoPattern:
    def __init__(self) -> None:
        self.extend: Any = None
        self.filter: Any = None

    def set_extend(self, ext: Any) -> None:
        self.extend = ext

    def set_filter(self, flt: Any) -> None:
        self.filter = flt


class _RecordingCairoContext:
    def __init__(self) -> None:
        self.ops: list[tuple[Any, ...]] = []
        self._source: _FakeCairoPattern = _FakeCairoPattern()

    def save(self) -> None:
        self.ops.append(("save",))

    def restore(self) -> None:
        self.ops.append(("restore",))

    def push_group(self) -> None:
        self.ops.append(("push_group",))

    def pop_group_to_source(self) -> None:
        self.ops.append(("pop_group_to_source",))

    def set_operator(self, op: Any) -> None:
        self.ops.append(("set_operator", op))

    def rectangle(self, x: float, y: float, w: float, h: float) -> None:
        self.ops.append(("rectangle", x, y, w, h))

    def clip(self) -> None:
        self.ops.append(("clip",))

    def translate(self, tx: float, ty: float) -> None:
        self.ops.append(("translate", tx, ty))

    def scale(self, sx: float, sy: float) -> None:
        self.ops.append(("scale", sx, sy))

    def set_source_surface(self, surf: Any, x: float, y: float) -> None:
        self._source = _FakeCairoPattern()
        self.ops.append(("set_source_surface", getattr(surf, "tag", surf), x, y))

    def get_source(self) -> _FakeCairoPattern:
        return self._source

    def set_source(self, src: Any) -> None:
        self.ops.append(("set_source", src))

    def set_source_rgba(self, r: float, g: float, b: float, a: float) -> None:
        self.ops.append(("set_source_rgba", r, g, b, a))

    def set_line_width(self, lw: float) -> None:
        self.ops.append(("set_line_width", lw))

    def new_path(self) -> None:
        self.ops.append(("new_path",))

    def new_sub_path(self) -> None:
        self.ops.append(("new_sub_path",))

    def close_path(self) -> None:
        self.ops.append(("close_path",))

    def move_to(self, x: float, y: float) -> None:
        self.ops.append(("move_to", x, y))

    def line_to(self, x: float, y: float) -> None:
        self.ops.append(("line_to", x, y))

    def arc(self, xc: float, yc: float, r: float, a1: float, a2: float) -> None:
        self.ops.append(("arc", xc, yc, r, a1, a2))

    def fill(self) -> None:
        self.ops.append(("fill",))

    def fill_preserve(self) -> None:
        self.ops.append(("fill_preserve",))

    def stroke(self) -> None:
        self.ops.append(("stroke",))

    def paint(self) -> None:
        self.ops.append(("paint",))

    def paint_with_alpha(self, alpha: float) -> None:
        self.ops.append(("paint_with_alpha", alpha))


def _make_r4_gi_cairo_stubs() -> tuple[dict[str, types.ModuleType], dict[str, Any]]:
    """Rich stateful headless PyGObject + Cairo stubs with timer capture for R4-2 tests."""
    records: dict[str, Any] = {
        "timers": {},
        "timer_history": [],
        "removed_timers": [],
        "next_timer_id": 100,
    }

    class _StubEnum:
        def __init__(self, values: dict[str, int] | None = None) -> None:
            self._vals = dict(values or {})

        def __getattr__(self, name: str) -> int:
            if name in self._vals:
                return self._vals[name]
            v = abs(hash(name)) % 10000 + 1
            self._vals[name] = v
            return v

    class _StubWidget:
        def __init__(self, *args: Any, **kwargs: Any) -> None:
            self._css_classes: set[str] = set()
            self._signals: dict[str, list[Any]] = {}
            self._next_sig_id: int = 1
            self._children: list[Any] = []
            self._overlays: list[Any] = []
            self._child: Any = None
            self._parent: Any = None
            self._controllers: list[Any] = []
            self._sensitive: bool = True
            self._visible: bool = True
            self._mapped: bool = False
            self._active: bool = True
            self._title: str = ""
            self._text: str = str(kwargs.get("label", ""))
            self._markup: str | None = None
            self._use_underline: bool = False
            self._focus_widget: Any = None
            self._default_widget: Any = None
            self._draw_func: Any = None
            self._draw_count: int = 0
            self._hexpand: bool = False
            self._vexpand: bool = False
            self._overlay_scrolling: bool = True
            self._policy: tuple[Any, Any] = (None, None)
            self._min_content_w: int = -1
            self._min_content_h: int = -1
            self._prop_nat_w: bool = False
            self._prop_nat_h: bool = False
            self._state_flags: int = 0
            self._vadj: Any = None
            self._hadj: Any = None
            self._named_children: dict[str, Any] = {}
            self._visible_child_name: str = ""
            self._selected_row: Any = None
            self._selected_children: list[Any] = []
            self._active_check: bool = False

        def add_css_class(self, cls: str) -> None:
            self._css_classes.add(str(cls))

        def remove_css_class(self, cls: str) -> None:
            self._css_classes.discard(str(cls))

        def has_css_class(self, cls: str) -> bool:
            return str(cls) in self._css_classes

        def get_css_classes(self) -> list[str]:
            return sorted(self._css_classes)

        def connect(self, sig: str, cb: Any, *extra: Any) -> int:
            hid = self._next_sig_id
            self._next_sig_id += 1
            self._signals.setdefault(sig, []).append((hid, cb, extra))
            return hid

        def disconnect(self, hid: int) -> None:
            for lst in self._signals.values():
                lst[:] = [item for item in lst if item[0] != hid]

        def emit(self, sig: str, *args: Any) -> Any:
            if sig == "map":
                self._mapped = True
            elif sig == "unmap":
                self._mapped = False
            last = None
            for _hid, cb, extra in list(self._signals.get(sig, ())):
                last = cb(self, *args, *extra)
            return last

        def add_controller(self, ctrl: Any) -> None:
            ctrl._widget = self
            self._controllers.append(ctrl)

        def get_controllers(self) -> list[Any]:
            return list(self._controllers)

        def set_child(self, child: Any) -> None:
            self._child = child
            if child is not None:
                child._parent = self

        def get_child(self) -> Any:
            return self._child

        def add_overlay(self, widget: Any) -> None:
            widget._parent = self
            self._overlays.append(widget)

        def append(self, child: Any) -> None:
            if child is not None:
                child._parent = self
            self._children.append(child)

        def remove(self, child: Any) -> None:
            if child in self._children:
                self._children.remove(child)
                child._parent = None

        def get_first_child(self) -> Any:
            return self._children[0] if self._children else None

        def get_next_sibling(self) -> Any:
            p = self._parent
            if p is None or self not in p._children:
                return None
            idx = p._children.index(self)
            return p._children[idx + 1] if idx + 1 < len(p._children) else None

        def get_parent(self) -> Any:
            return self._parent

        def get_root(self) -> Any:
            cur = self
            while cur._parent is not None:
                cur = cur._parent
            return cur

        def set_label(self, txt: str) -> None:
            self._text = str(txt)
            self._markup = None

        def get_label(self) -> str:
            return self._text

        def set_text(self, txt: str) -> None:
            self._text = str(txt)
            self._markup = None

        def get_text(self) -> str:
            return self._text

        def set_markup(self, markup: str) -> None:
            self._markup = str(markup)
            self._text = re.sub(r"<[^>]+>", "", self._markup)

        def get_markup(self) -> str | None:
            return self._markup

        def set_use_underline(self, val: bool) -> None:
            self._use_underline = bool(val)

        def set_sensitive(self, val: bool) -> None:
            self._sensitive = bool(val)
            self.emit("notify::sensitive", None)

        def get_sensitive(self) -> bool:
            return self._sensitive

        def set_visible(self, val: bool) -> None:
            self._visible = bool(val)

        def get_visible(self) -> bool:
            return self._visible

        def get_mapped(self) -> bool:
            return self._mapped

        def is_active(self) -> bool:
            return self._active

        def set_active(self, val: bool) -> None:
            self._active_check = bool(val)

        def get_active(self) -> bool:
            return self._active_check

        def get_state_flags(self) -> int:
            return self._state_flags

        def set_focus(self, widget: Any) -> None:
            self._focus_widget = widget
            self.emit("notify::focus-widget", None)

        def get_focus(self) -> Any:
            return self._focus_widget

        def set_default_widget(self, widget: Any) -> None:
            self._default_widget = widget

        def get_default_widget(self) -> Any:
            return self._default_widget

        def set_draw_func(self, fn: Any) -> None:
            self._draw_func = fn

        def queue_draw(self) -> None:
            self._draw_count += 1

        def set_hexpand(self, val: bool) -> None:
            self._hexpand = bool(val)

        def set_vexpand(self, val: bool) -> None:
            self._vexpand = bool(val)

        def set_overlay_scrolling(self, val: bool) -> None:
            self._overlay_scrolling = bool(val)

        def set_policy(self, hpol: Any, vpol: Any) -> None:
            self._policy = (hpol, vpol)

        def set_min_content_width(self, w: int) -> None:
            self._min_content_w = int(w)

        def set_min_content_height(self, h: int) -> None:
            self._min_content_h = int(h)

        def set_propagate_natural_width(self, val: bool) -> None:
            self._prop_nat_w = bool(val)

        def set_propagate_natural_height(self, val: bool) -> None:
            self._prop_nat_h = bool(val)

        def set_vadjustment(self, adj: Any) -> None:
            self._vadj = adj

        def get_vadjustment(self) -> Any:
            return self._vadj

        def set_hadjustment(self, adj: Any) -> None:
            self._hadj = adj

        def get_hadjustment(self) -> Any:
            return self._hadj

        def add_named(self, child: Any, name: str) -> None:
            self._named_children[name] = child
            child._parent = self

        def set_visible_child_name(self, name: str) -> None:
            self._visible_child_name = name

        def get_visible_child_name(self) -> str:
            return self._visible_child_name

        def get_display(self) -> Any:
            return gdk_mod.Display.get_default()

        def __getattr__(self, _name: str) -> Any:
            return lambda *_a, **_kw: None

    class _StubAdjustment(_StubWidget):
        def __init__(
            self,
            value: float = 0.0,
            lower: float = 0.0,
            upper: float = 0.0,
            step_increment: float = 32.0,
            page_increment: float = 100.0,
            page_size: float = 0.0,
        ) -> None:
            super().__init__()
            self._value = float(value)
            self._lower = float(lower)
            self._upper = float(upper)
            self._step_increment = float(step_increment)
            self._page_increment = float(page_increment)
            self._page_size = float(page_size)

        def get_value(self) -> float:
            return self._value

        def set_value(self, v: float) -> None:
            self._value = float(v)
            self.emit("value-changed")

        def get_lower(self) -> float:
            return self._lower

        def get_upper(self) -> float:
            return self._upper

        def get_page_size(self) -> float:
            return self._page_size

        def get_step_increment(self) -> float:
            return self._step_increment

        def configure(
            self,
            val: float,
            lower: float,
            upper: float,
            step_inc: float,
            page_inc: float,
            page_size: float,
        ) -> None:
            self._value = float(val)
            self._lower = float(lower)
            self._upper = float(upper)
            self._step_increment = float(step_inc)
            self._page_increment = float(page_inc)
            self._page_size = float(page_size)
            self.emit("changed")

    class _StubScrolledWindow(_StubWidget):
        def __init__(self, *args: Any, **kwargs: Any) -> None:
            super().__init__(*args, **kwargs)
            self._vadj = _StubAdjustment(0.0, 0.0, 0.0, 32.0, 100.0, 0.0)
            self._hadj = _StubAdjustment(0.0, 0.0, 0.0, 32.0, 100.0, 0.0)

    class _StubController(_StubWidget):
        def __init__(self, *args: Any, **kwargs: Any) -> None:
            super().__init__(*args, **kwargs)
            self._button: int = 1
            self._widget: Any = None

        def set_button(self, b: int) -> None:
            self._button = int(b)

        def get_current_button(self) -> int:
            return self._button

    gtk_mod = types.ModuleType("Gtk")
    base_map: dict[str, type] = {
        "Widget": _StubWidget,
        "Window": type("Window", (_StubWidget,), {}),
        "Box": type("Box", (_StubWidget,), {}),
        "Overlay": type("Overlay", (_StubWidget,), {}),
        "WindowHandle": type("WindowHandle", (_StubWidget,), {}),
        "Button": type("Button", (_StubWidget,), {}),
        "Entry": type("Entry", (_StubWidget,), {}),
        "Text": type("Text", (_StubWidget,), {}),
        "Label": type("Label", (_StubWidget,), {}),
        "Image": type("Image", (_StubWidget,), {"new_from_icon_name": staticmethod(lambda _n: gtk_mod.Image())}),
        "Frame": type("Frame", (_StubWidget,), {}),
        "Grid": type("Grid", (_StubWidget,), {}),
        "Stack": type("Stack", (_StubWidget,), {}),
        "Paned": type("Paned", (_StubWidget,), {}),
        "ScrolledWindow": _StubScrolledWindow,
        "Scrollbar": type("Scrollbar", (_StubWidget,), {}),
        "FlowBox": type("FlowBox", (_StubWidget,), {}),
        "FlowBoxChild": type("FlowBoxChild", (_StubWidget,), {}),
        "ListBox": type("ListBox", (_StubWidget,), {}),
        "ListBoxRow": type("ListBoxRow", (_StubWidget,), {}),
        "Popover": type("Popover", (_StubWidget,), {}),
        "Notebook": type("Notebook", (_StubWidget,), {}),
        "DrawingArea": type("DrawingArea", (_StubWidget,), {}),
        "ProgressBar": type("ProgressBar", (_StubWidget,), {}),
        "CheckButton": type("CheckButton", (_StubWidget,), {}),
        "WindowControls": type("WindowControls", (_StubWidget,), {}),
        "Application": type("Application", (_StubWidget,), {}),
        "Adjustment": _StubAdjustment,
        "EventControllerKey": _StubController,
        "EventControllerFocus": _StubController,
        "EventControllerMotion": _StubController,
        "EventControllerScroll": _StubController,
        "GestureClick": _StubController,
        "GestureDrag": _StubController,
        "CssProvider": _StubWidget,
        "IconTheme": type("IconTheme", (_StubWidget,), {"get_for_display": staticmethod(lambda _d: _StubWidget())}),
    }
    base_map["ApplicationWindow"] = type("ApplicationWindow", (base_map["Window"],), {})
    base_map["ToggleButton"] = type("ToggleButton", (base_map["Button"],), {})
    base_map["MenuButton"] = type("MenuButton", (_StubWidget,), {})
    base_map["LinkButton"] = type("LinkButton", (base_map["Button"],), {})
    base_map["SpinButton"] = type("SpinButton", (_StubWidget,), {})
    for name, cls in base_map.items():
        setattr(gtk_mod, name, cls)

    gtk_mod.PolicyType = _StubEnum({"ALWAYS": 0, "AUTOMATIC": 1, "NEVER": 2, "EXTERNAL": 3})  # type: ignore[attr-defined]
    gtk_mod.StateFlags = _StubEnum(  # type: ignore[attr-defined]
        {"NORMAL": 0, "ACTIVE": 1, "PRELIGHT": 2, "INSENSITIVE": 8, "FOCUSED": 32, "BACKDROP": 64}
    )
    for enum_name in (
        "Orientation",
        "Align",
        "SelectionMode",
        "StackTransitionType",
        "PositionType",
        "PackType",
        "PropagationPhase",
        "PickFlags",
        "IconLookupFlags",
        "TextDirection",
        "EntryIconPosition",
        "ContentFit",
        "Justification",
        "DirectionType",
        "EventSequenceState",
        "EventControllerScrollFlags",
    ):
        setattr(gtk_mod, enum_name, _StubEnum())
    gtk_mod.STYLE_PROVIDER_PRIORITY_USER = 800  # type: ignore[attr-defined]
    gtk_mod.StyleContext = types.SimpleNamespace(  # type: ignore[attr-defined]
        add_provider_for_display=lambda *_a, **_kw: None,
        remove_provider_for_display=lambda *_a, **_kw: None,
    )
    gtk_mod.__getattr__ = lambda name: type(name, (_StubWidget,), {})  # type: ignore[attr-defined]

    gdk_mod = types.ModuleType("Gdk")
    default_display = types.SimpleNamespace(name="stub-display")
    gdk_mod.Display = types.SimpleNamespace(get_default=staticmethod(lambda: default_display))  # type: ignore[attr-defined]
    gdk_mod.Rectangle = lambda: types.SimpleNamespace(x=0, y=0, width=0, height=0)  # type: ignore[attr-defined]
    gdk_mod.ModifierType = _StubEnum({"SHIFT_MASK": 1, "CONTROL_MASK": 4, "ALT_MASK": 8})  # type: ignore[attr-defined]
    gdk_mod.keyval_to_unicode = lambda kv: kv if 0x20 <= kv <= 0x7E else 0  # type: ignore[attr-defined]
    for k, v in (
        ("Escape", 0xFF1B),
        ("Return", 0xFF0D),
        ("KP_Enter", 0xFF8D),
        ("space", 0x020),
        ("Tab", 0xFF09),
        ("ISO_Left_Tab", 0xFE20),
        ("Left", 0xFF51),
        ("Up", 0xFF52),
        ("Right", 0xFF53),
        ("Down", 0xFF54),
        ("Home", 0xFF50),
        ("End", 0xFF57),
        ("F4", 0xFFC1),
        ("F10", 0xFFC7),
        ("Alt_L", 0xFFE9),
        ("Alt_R", 0xFFEA),
    ):
        setattr(gdk_mod, f"KEY_{k}", v)

    gio_mod = types.ModuleType("Gio")
    for name in ("File", "Settings", "SettingsSchemaSource", "DBusConnection"):
        setattr(gio_mod, name, _StubWidget)
    for ename in ("ApplicationFlags", "DBusCallFlags", "BusType"):
        setattr(gio_mod, ename, _StubEnum())
    gio_mod.bus_get_sync = lambda *_a, **_kw: (_ for _ in ()).throw(RuntimeError("no bus"))  # type: ignore[attr-defined]

    glib_mod = types.ModuleType("GLib")
    glib_mod.SOURCE_REMOVE = False  # type: ignore[attr-defined]
    glib_mod.SOURCE_CONTINUE = True  # type: ignore[attr-defined]
    glib_mod.Variant = lambda fmt, val: types.SimpleNamespace(fmt=fmt, value=val)  # type: ignore[attr-defined]
    glib_mod.UserDirectory = _StubEnum()  # type: ignore[attr-defined]
    glib_mod.get_user_special_dir = lambda *_a: None  # type: ignore[attr-defined]
    glib_mod.get_prgname = lambda: "aero7-r4-test"  # type: ignore[attr-defined]
    glib_mod.idle_add = lambda *_a, **_kw: 1  # type: ignore[attr-defined]
    glib_mod.markup_escape_text = (  # type: ignore[attr-defined]
        lambda s: str(s).replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")
    )

    def _timeout_add(interval_ms: int, callback: Any, *args: Any) -> int:
        tid = records["next_timer_id"]
        records["next_timer_id"] += 1
        entry = {"id": tid, "interval_ms": int(interval_ms), "callback": callback, "args": args}
        records["timers"][tid] = entry
        records["timer_history"].append((tid, int(interval_ms)))
        return tid

    def _source_remove(tid: int) -> bool:
        records["removed_timers"].append(int(tid))
        return records["timers"].pop(int(tid), None) is not None

    glib_mod.timeout_add = _timeout_add  # type: ignore[attr-defined]
    glib_mod.timeout_add_seconds = lambda sec, cb, *a: _timeout_add(int(sec) * 1000, cb, *a)  # type: ignore[attr-defined]
    glib_mod.source_remove = _source_remove  # type: ignore[attr-defined]

    pango_mod = types.ModuleType("Pango")
    for ename in ("EllipsizeMode", "WrapMode", "Alignment", "Weight", "Style"):
        setattr(pango_mod, ename, _StubEnum())
    pango_mod.FontDescription = _StubWidget  # type: ignore[attr-defined]

    gobject_mod = types.ModuleType("GObject")
    gobject_mod.Object = _StubWidget  # type: ignore[attr-defined]

    gi_repo = types.ModuleType("gi.repository")
    gi_repo.Gtk = gtk_mod  # type: ignore[attr-defined]
    gi_repo.Gdk = gdk_mod  # type: ignore[attr-defined]
    gi_repo.Gio = gio_mod  # type: ignore[attr-defined]
    gi_repo.GLib = glib_mod  # type: ignore[attr-defined]
    gi_repo.GObject = gobject_mod  # type: ignore[attr-defined]
    gi_repo.Pango = pango_mod  # type: ignore[attr-defined]

    gi_mod = types.ModuleType("gi")
    gi_mod.require_version = lambda *_a, **_kw: None  # type: ignore[attr-defined]
    gi_mod.repository = gi_repo  # type: ignore[attr-defined]

    cairo_mod = types.ModuleType("cairo")
    cairo_mod.FORMAT_ARGB32 = 0  # type: ignore[attr-defined]
    cairo_mod.EXTEND_PAD = 3  # type: ignore[attr-defined]
    cairo_mod.FILTER_NEAREST = 3  # type: ignore[attr-defined]
    cairo_mod.FILTER_BILINEAR = 4  # type: ignore[attr-defined]
    cairo_mod.OPERATOR_SOURCE = 1  # type: ignore[attr-defined]
    cairo_mod.OPERATOR_ADD = 12  # type: ignore[attr-defined]

    class _FakeLinearGradient:
        def __init__(self, *_a: Any) -> None:
            self.stops: list[tuple[float, float, float, float, float]] = []

        def add_color_stop_rgba(self, offset: float, r: float, g: float, b: float, a: float) -> None:
            self.stops.append((offset, r, g, b, a))

    class _FakeImageSurface(_FakeCairoSurface):
        @staticmethod
        def create_from_png(path: str) -> _FakeCairoSurface:
            p = Path(path)
            if p.name.startswith("btn-"):
                return _FakeCairoSurface(13, 23, tag=p.name)
            if p.name.startswith("scrollbar-arrow-bg-"):
                return _FakeCairoSurface(17, 17, tag=p.name)
            if p.name.startswith("scrollbar-arrow-"):
                return _FakeCairoSurface(16, 16, tag=p.name)
            return _FakeCairoSurface(16, 16, tag=p.name)

    cairo_mod.LinearGradient = _FakeLinearGradient  # type: ignore[attr-defined]
    cairo_mod.ImageSurface = _FakeImageSurface  # type: ignore[attr-defined]

    stubs = {
        "gi": gi_mod,
        "gi.repository": gi_repo,
        "gi.repository.Gtk": gtk_mod,
        "gi.repository.Gdk": gdk_mod,
        "gi.repository.Gio": gio_mod,
        "gi.repository.GLib": glib_mod,
        "gi.repository.GObject": gobject_mod,
        "gi.repository.Pango": pango_mod,
        "cairo": cairo_mod,
    }
    return stubs, records


def _with_isolated_r4_env(fn: Any) -> Any:
    """
    Run `fn(stubs, records)` with full dual module-alias isolation
    (`aero7_*`, `common.aero7_*`, `gi.*`, `cairo`), restoring `sys.modules`
    and `sys.path` cleanly in `finally`.
    """
    stubs, records = _make_r4_gi_cairo_stubs()
    ephemeral = (
        "aero7_dwm_bridge",
        "aero7_window",
        "aero7_controls",
        "aero7_dialogs",
        "aero7_file_dialog",
        "aero7_nav_bar",
    )
    matched = [
        k
        for k in list(sys.modules.keys())
        if any(k == e or k.endswith(f".{e}") for e in ephemeral)
    ]
    all_keys = (*stubs.keys(), *ephemeral, *matched)
    saved = {k: sys.modules.get(k) for k in all_keys}
    before_keys = set(sys.modules.keys())
    orig_path = list(sys.path)
    try:
        sp = str(COMMON_DIR)
        if sp not in sys.path:
            sys.path.insert(0, sp)
        sys.modules.update(stubs)
        for k in (*ephemeral, *matched):
            sys.modules.pop(k, None)
        return fn(stubs, records)
    finally:
        sys.path[:] = orig_path
        for k in list(sys.modules.keys()):
            if k not in before_keys and k not in saved:
                sys.modules.pop(k, None)
        for k, prev in saved.items():
            if prev is None:
                sys.modules.pop(k, None)
            else:
                sys.modules[k] = prev


# ---------------------------------------------------------------------------
# 1. Strict 3px Corner-Locked 9-Slice Geometry & Cairo Painter
# ---------------------------------------------------------------------------

class TestNineSliceMathAndCairoPainter(unittest.TestCase):
    def test_corner_lock_invariants_normal_wide_tall_and_exact_min(self) -> None:
        def _run(_stubs: dict[str, Any], _records: dict[str, Any]) -> None:
            _load_module("aero7_window", COMMON_DIR / "aero7_window.py")
            ctrl = _load_module("aero7_controls", COMMON_DIR / "aero7_controls.py")

            # Normal (120x28), wide (500x24), tall (24x400), native (13x23)
            for dst_w, dst_h in ((120, 28), (500, 24), (24, 400), (13, 23)):
                patches = ctrl.compute_nine_slice_rects(13, 23, dst_w, dst_h, inset=3)
                by_name = {p.name: p for p in patches}
                self.assertEqual(len(patches), 9, f"Expected 9 patches for {dst_w}x{dst_h}")

                # All 4 corners strictly locked at exact 1:1 3x3 pixels (zero distortion!)
                for corner in ("top-left", "top-right", "bottom-left", "bottom-right"):
                    p = by_name[corner]
                    self.assertEqual(p.src[2:], (3.0, 3.0), f"{corner} src must be 3x3")
                    self.assertEqual(p.dst[2:], (3.0, 3.0), f"{corner} dst must be 3x3")

                # Corner positions flush to target boundaries
                self.assertEqual(by_name["top-left"].dst[:2], (0.0, 0.0))
                self.assertEqual(by_name["top-right"].dst[:2], (dst_w - 3.0, 0.0))
                self.assertEqual(by_name["bottom-left"].dst[:2], (0.0, dst_h - 3.0))
                self.assertEqual(by_name["bottom-right"].dst[:2], (dst_w - 3.0, dst_h - 3.0))

                # Top & bottom edges stretch horizontally ONLY (height strictly 3px)
                for edge in ("top", "bottom"):
                    self.assertEqual(by_name[edge].src[2:], (7.0, 3.0))
                    self.assertEqual(by_name[edge].dst[2:], (dst_w - 6.0, 3.0))

                # Left & right edges stretch vertically ONLY (width strictly 3px)
                for edge in ("left", "right"):
                    self.assertEqual(by_name[edge].src[2:], (3.0, 17.0))
                    self.assertEqual(by_name[edge].dst[2:], (3.0, dst_h - 6.0))

                # Center fills interior
                self.assertEqual(by_name["center"].src, (3.0, 3.0, 7.0, 17.0))
                self.assertEqual(by_name["center"].dst, (3.0, 3.0, dst_w - 6.0, dst_h - 6.0))

                # Total covered area matches destination exactly
                area = sum(p.dst[2] * p.dst[3] for p in patches)
                self.assertAlmostEqual(area, float(dst_w * dst_h), places=6)

            # Exact minimum 6x6 target -> 4 exact 3x3 corners, zero degenerate edges
            p6 = ctrl.compute_nine_slice_rects(13, 23, 6, 6, inset=3)
            self.assertEqual({p.name for p in p6}, {"top-left", "top-right", "bottom-left", "bottom-right"})
            self.assertEqual(sum(p.dst[2] * p.dst[3] for p in p6), 36.0)

        _with_isolated_r4_env(_run)

    def test_tiny_degenerate_and_zero_targets(self) -> None:
        def _run(_stubs: dict[str, Any], _records: dict[str, Any]) -> None:
            _load_module("aero7_window", COMMON_DIR / "aero7_window.py")
            ctrl = _load_module("aero7_controls", COMMON_DIR / "aero7_controls.py")

            # Tiny targets: 4x4, 5x5, 1x1, 4x30, 30x4
            for dst_w, dst_h in ((4, 4), (5, 5), (1, 1), (4, 30), (30, 4)):
                patches = ctrl.compute_nine_slice_rects(13, 23, dst_w, dst_h, inset=3)
                self.assertGreater(len(patches), 0)
                total_area = 0.0
                for p in patches:
                    sx, sy, sw, sh = p.src
                    dx, dy, dw, dh = p.dst
                    self.assertGreater(sw, 0.0)
                    self.assertGreater(sh, 0.0)
                    self.assertGreater(dw, 0.0)
                    self.assertGreater(dh, 0.0)
                    self.assertGreaterEqual(sx, 0.0)
                    self.assertGreaterEqual(sy, 0.0)
                    self.assertLessEqual(sx + sw, 13.0)
                    self.assertLessEqual(sy + sh, 23.0)
                    self.assertGreaterEqual(dx, 0.0)
                    self.assertGreaterEqual(dy, 0.0)
                    self.assertLessEqual(dx + dw, float(dst_w))
                    self.assertLessEqual(dy + dh, float(dst_h))
                    total_area += dw * dh
                self.assertAlmostEqual(total_area, float(dst_w * dst_h), places=6)

            # Zero / negative inputs return []
            self.assertEqual(ctrl.compute_nine_slice_rects(0, 23, 80, 24, inset=3), [])
            self.assertEqual(ctrl.compute_nine_slice_rects(13, 23, 0, 24, inset=3), [])
            self.assertEqual(ctrl.compute_nine_slice_rects(13, 23, 80, -4, inset=3), [])

            # inset=0 yields single full-stretch center patch
            p0 = ctrl.compute_nine_slice_rects(13, 23, 80, 24, inset=0)
            self.assertEqual(len(p0), 1)
            self.assertEqual(p0[0].name, "center")
            self.assertEqual(p0[0].dst, (0.0, 0.0, 80.0, 24.0))

            # Tiny 4x4 source stretched to 40x40 preserves 1px center without collapsing
            psmall = ctrl.compute_nine_slice_rects(4, 4, 40, 40, inset=3)
            self.assertAlmostEqual(sum(p.dst[2] * p.dst[3] for p in psmall), 1600.0, places=6)

        _with_isolated_r4_env(_run)

    def test_draw_nine_slice_surface_cairo_unscaled_corners_and_alpha(self) -> None:
        def _run(_stubs: dict[str, Any], _records: dict[str, Any]) -> None:
            _load_module("aero7_window", COMMON_DIR / "aero7_window.py")
            ctrl = _load_module("aero7_controls", COMMON_DIR / "aero7_controls.py")

            surf = _FakeCairoSurface(13, 23, tag="btn-normal.png")
            cr = _RecordingCairoContext()
            ok = ctrl.draw_nine_slice_surface(cr, surf, 120, 28, inset=3, alpha=0.5)
            self.assertTrue(ok)

            # Should draw 9 clipped regions, using paint_with_alpha(0.5) for each
            paints = [op for op in cr.ops if op[0] == "paint_with_alpha"]
            self.assertEqual(len(paints), 9)
            for op in paints:
                self.assertAlmostEqual(op[1], 0.5, places=6)

            # Exactly 5 non-1:1 patches call scale() (top, bottom, left, right, center);
            # the 4 corners NEVER call scale()!
            scales = [op for op in cr.ops if op[0] == "scale"]
            self.assertEqual(len(scales), 5)
            # Top/bottom edges scale X only (sy == 1.0); left/right scale Y only (sx == 1.0)
            horiz_only = [s for s in scales if abs(s[2] - 1.0) < 1e-6 and s[1] > 1.0]
            vert_only = [s for s in scales if abs(s[1] - 1.0) < 1e-6 and s[2] > 1.0]
            self.assertEqual(len(horiz_only), 2)
            self.assertEqual(len(vert_only), 2)

            # Alpha 1.0 calls paint(), alpha 0.0 returns False
            cr_full = _RecordingCairoContext()
            self.assertTrue(ctrl.draw_nine_slice_surface(cr_full, surf, 90, 24, inset=3, alpha=1.0))
            self.assertEqual(len([op for op in cr_full.ops if op[0] == "paint"]), 9)
            self.assertFalse(ctrl.draw_nine_slice_surface(cr_full, surf, 90, 24, inset=3, alpha=0.0))

        _with_isolated_r4_env(_run)


# ---------------------------------------------------------------------------
# 2. Win7 BeginBufferedAnimation Transition Engine
# ---------------------------------------------------------------------------

class TestUxThemeBufferedTransition(unittest.TestCase):
    def test_exact_win7_duration_table_monotonic_progress_and_idle_completion(self) -> None:
        def _run(_stubs: dict[str, Any], _records: dict[str, Any]) -> None:
            _load_module("aero7_window", COMMON_DIR / "aero7_window.py")
            ctrl = _load_module("aero7_controls", COMMON_DIR / "aero7_controls.py")

            lut = ctrl.lookup_pushbutton_transition_ms
            self.assertEqual(lut("normal", "hover"), 225)
            self.assertEqual(lut("hover", "normal"), 1000)
            self.assertEqual(lut("normal", "pressed"), 150)
            self.assertEqual(lut("hover", "pressed"), 150)
            self.assertEqual(lut("defaulted", "pressed"), 150)
            self.assertEqual(lut("pressed", "hover"), 150)
            self.assertEqual(lut("pressed", "normal"), 150)
            self.assertEqual(lut("defaulted", "defaulted-anim"), 2000)
            self.assertEqual(lut("defaulted-anim", "defaulted"), 2000)
            self.assertEqual(lut("normal", "disabled"), 0)

            now = [1000.0]
            tr = ctrl.UxThemeBufferedTransition("normal", clock_ms=lambda: now[0])
            self.assertFalse(tr.is_animating)

            # normal -> hover (225ms)
            self.assertTrue(tr.transition_to("hover"))
            self.assertTrue(tr.is_animating)
            self.assertEqual(tr.duration_ms, 225.0)

            prev_curr_alpha = -1.0
            for dt in (0.0, 45.0, 90.0, 135.0, 180.0, 220.0):
                now[0] = 1000.0 + dt
                f = tr.advance()
                self.assertTrue(f.animating)
                self.assertEqual(f.prev_state, "normal")
                self.assertEqual(f.curr_state, "hover")
                self.assertAlmostEqual(f.prev_alpha + f.curr_alpha, 1.0, places=6)
                self.assertGreaterEqual(f.curr_alpha, prev_curr_alpha)
                prev_curr_alpha = f.curr_alpha

            # Idle completion at t >= 1.0 (dt == 225ms)
            now[0] = 1225.0
            done = tr.advance()
            self.assertFalse(done.animating)
            self.assertFalse(tr.is_animating)
            self.assertEqual(done.curr_state, "hover")
            self.assertEqual(done.prev_alpha, 0.0)
            self.assertEqual(done.curr_alpha, 1.0)

            # hover -> normal slow 1000ms Win7 Aero decay
            self.assertTrue(tr.transition_to("normal"))
            self.assertEqual(tr.duration_ms, 1000.0)
            now[0] = 1725.0  # 500ms into decay
            mid = tr.advance()
            self.assertTrue(mid.animating)
            self.assertEqual(mid.prev_state, "hover")
            self.assertEqual(mid.curr_state, "normal")
            self.assertGreater(mid.curr_alpha, 0.0)
            self.assertLess(mid.curr_alpha, 1.0)
            now[0] = 2225.0  # 1000ms complete
            fin = tr.advance()
            self.assertFalse(fin.animating)
            self.assertFalse(tr.is_animating)

        _with_isolated_r4_env(_run)

    def test_mid_flight_retargeting_zero_pop_and_breathing_pulse(self) -> None:
        def _run(_stubs: dict[str, Any], _records: dict[str, Any]) -> None:
            _load_module("aero7_window", COMMON_DIR / "aero7_window.py")
            ctrl = _load_module("aero7_controls", COMMON_DIR / "aero7_controls.py")

            now = [500.0]
            tr = ctrl.UxThemeBufferedTransition("normal", clock_ms=lambda: now[0])

            # Start normal -> hover (225ms), interrupt at 90ms and reverse back to normal
            tr.transition_to("hover")
            now[0] = 590.0
            before = tr.advance()
            self.assertTrue(before.animating)
            hover_weight_before = before.curr_alpha
            normal_weight_before = before.prev_alpha

            # Seamless CStoryboard reversal: immediately at t=0 after retarget, weights MUST match!
            self.assertTrue(tr.transition_to("normal"))
            after = tr.advance()
            self.assertTrue(after.animating)
            self.assertEqual(after.prev_state, "hover")
            self.assertEqual(after.curr_state, "normal")
            self.assertAlmostEqual(after.prev_alpha, hover_weight_before, places=6)
            self.assertAlmostEqual(after.curr_alpha, normal_weight_before, places=6)

            # Reversal completes monotonically to idle normal
            now[0] += tr.duration_ms + 1.0
            settled = tr.advance()
            self.assertFalse(settled.animating)
            self.assertEqual(settled.curr_state, "normal")

            # Three-way retargeting: normal -> hover -> pressed (150ms)
            tr.transition_to("hover")
            now[0] += 120.0
            self.assertTrue(tr.transition_to("pressed"))
            self.assertEqual(tr.curr_state, "pressed")
            self.assertEqual(tr.duration_ms, 150.0)
            now[0] += 150.0
            self.assertFalse(tr.advance().animating)

            # 2000ms defaulted <-> defaulted-anim breathing pulse
            tr.snap_to("defaulted")
            self.assertFalse(tr.is_animating)
            self.assertTrue(tr.set_pulse_enabled(True))
            self.assertEqual(tr.prev_state, "defaulted")
            self.assertEqual(tr.curr_state, "defaulted-anim")
            self.assertEqual(tr.duration_ms, 2000.0)

            now[0] += 1000.0
            half = tr.advance()
            self.assertTrue(half.animating)
            self.assertAlmostEqual(half.curr_alpha, 0.5, places=3)

            # Complete first 2000ms leg -> automatically reverses to defaulted-anim -> defaulted
            now[0] += 1000.0
            flip = tr.advance()
            self.assertTrue(flip.animating)
            self.assertEqual(tr.prev_state, "defaulted-anim")
            self.assertEqual(tr.curr_state, "defaulted")
            self.assertEqual(tr.duration_ms, 2000.0)

            # Disabling pulse settles immediately (0% idle CPU)
            tr.set_pulse_enabled(False)
            self.assertFalse(tr.is_animating)
            self.assertEqual(tr.curr_state, "defaulted")

        _with_isolated_r4_env(_run)


# ---------------------------------------------------------------------------
# 3. Aero7ThemeSpriteCache Search Priority & Clean-Room Fallback
# ---------------------------------------------------------------------------

class TestAero7ThemeSpriteCacheAndFallback(unittest.TestCase):
    def test_search_path_priority_and_graceful_missing_fallback(self) -> None:
        def _run(_stubs: dict[str, Any], _records: dict[str, Any]) -> None:
            _load_module("aero7_window", COMMON_DIR / "aero7_window.py")
            ctrl = _load_module("aero7_controls", COMMON_DIR / "aero7_controls.py")

            # Verify exact 4-tier priority order
            dirs = ctrl.default_msstyles_search_dirs(home_dir="/home/tester", repo_root="/repo")
            self.assertEqual(len(dirs), 4)
            self.assertEqual(dirs[0], Path("/home/tester/.themes/Aero7-Glass/gtk-4.0/assets/msstyles"))
            self.assertEqual(dirs[1], Path("/usr/share/themes/Aero7-Glass/gtk-4.0/assets/msstyles"))
            self.assertEqual(dirs[2], Path("/repo/local-assets/msstyles/gtk"))
            self.assertEqual(dirs[3], Path("/repo/dist/themes/Aero7-Glass/gtk-4.0/assets/msstyles"))

            # Verify priority shadowing + fallback across temp directories
            with tempfile.TemporaryDirectory(prefix="aero7_r4_sprites_") as td:
                p_high = Path(td) / "high"
                p_low = Path(td) / "low"
                p_high.mkdir()
                p_low.mkdir()
                (p_high / "btn-normal.png").write_bytes(b"PNG_HIGH")
                (p_low / "btn-normal.png").write_bytes(b"PNG_LOW")
                (p_low / "btn-hover.png").write_bytes(b"PNG_HOVER_LOW")
                (p_low / "scrollbar-arrow-bg-up-normal.png").write_bytes(b"PNG_SB_BG")
                (p_low / "scrollbar-arrow-up-normal.png").write_bytes(b"PNG_SB_GLYPH")

                cache = ctrl.Aero7ThemeSpriteCache(search_dirs=(p_high, p_low))
                self.assertEqual(cache.resolve_path("btn-normal.png"), p_high / "btn-normal.png")
                self.assertEqual(cache.resolve_path("btn-hover.png"), p_low / "btn-hover.png")
                self.assertIsNone(cache.resolve_path("btn-disabled.png"))
                # Traversal rejection
                self.assertIsNone(cache.resolve_path("../btn-normal.png"))
                self.assertIsNone(cache.resolve_path("sub/btn-normal.png"))

                # Surface loads cleanly and falls back trackhover -> normal when trackhover missing
                self.assertIsNotNone(cache.get_button_surface("normal"))
                self.assertIsNotNone(cache.get_button_surface("hover"))
                self.assertIsNone(cache.get_button_surface("disabled"))
                self.assertIsNotNone(cache.get_scrollbar_arrow_bg_surface("up", "trackhover"))
                self.assertIsNotNone(cache.get_scrollbar_arrow_glyph_surface("up", "trackhover"))

            # Empty sprite cache -> returns None without error; vector fallbacks paint cleanly
            empty_cache = ctrl.Aero7ThemeSpriteCache(search_dirs=(Path("/nonexistent/aero7/msstyles"),))
            self.assertFalse(empty_cache.has_button_sprites())
            self.assertFalse(empty_cache.has_scrollbar_sprites())
            self.assertIsNone(empty_cache.get_button_surface("normal"))

            cr = _RecordingCairoContext()
            for st in ctrl.PUSHBUTTON_STATES:
                ctrl.draw_win7_pushbutton_fallback(cr, 96, 26, state=st, alpha=0.75)
            self.assertTrue(any(op[0] == "paint_with_alpha" for op in cr.ops))

            cr_sb = _RecordingCairoContext()
            for d in ctrl.SCROLLBAR_DIRECTIONS:
                for st in ctrl.SCROLLBAR_BG_STATES:
                    ctrl.draw_win7_scrollbar_stepper_fallback(cr_sb, 17, 17, direction=d, state=st)
            self.assertTrue(any(op[0] == "fill" for op in cr_sb.ops))

        _with_isolated_r4_env(_run)


# ---------------------------------------------------------------------------
# 4. Aero7NineSliceButton, Idle Timer Teardown, DM_SETDEFID, Mnemonics & Dialogs
# ---------------------------------------------------------------------------

class TestAero7NineSliceButtonAndDialogIntegration(unittest.TestCase):
    def test_caption_button_exclusion_and_idle_timer_lifecycle(self) -> None:
        def _run(stubs: dict[str, Any], records: dict[str, Any]) -> None:
            Gtk = stubs["gi.repository"].Gtk
            _load_module("aero7_window", COMMON_DIR / "aero7_window.py")
            ctrl = _load_module("aero7_controls", COMMON_DIR / "aero7_controls.py")

            # Caption / title / flat buttons MUST be excluded
            for forbidden_cls in ("minimize", "maximize", "close", "aero7-cap-btn", "titlebutton", "flat"):
                cap = Gtk.Button()
                cap.add_css_class(forbidden_cls)
                self.assertTrue(ctrl.Aero7NineSliceController.is_excluded_button(cap))
                self.assertIsNone(ctrl.attach_aero7_nine_slice_button(cap))
                self.assertFalse(cap.has_css_class("aero7-nineslice-btn"))

            # Mapped Aero7NineSliceButton runs 60Hz timer only while animating, stops at t >= 1.0
            now = [100.0]
            empty_cache = ctrl.Aero7ThemeSpriteCache(search_dirs=())
            btn = ctrl.Aero7NineSliceButton("OK", sprite_cache=empty_cache, clock_ms=lambda: now[0])
            ns = btn.nine_slice_controller
            self.assertIsNotNone(ns)
            assert ns is not None
            self.assertIsInstance(btn, Gtk.Button)
            self.assertTrue(btn.has_css_class("aero7-win7-btn"))
            self.assertTrue(btn.has_css_class("aero7-nineslice-btn"))

            # Unmapped default button MUST NOT start breathing timer (0% idle CPU)
            btn.add_css_class("default")
            self.assertFalse(ns.is_timer_active)
            self.assertEqual(len(records["timers"]), 0)

            # Map button -> starts 60Hz (16ms) breathing timer
            btn.emit("map")
            self.assertTrue(ns.is_timer_active)
            self.assertEqual(records["timer_history"][-1][1], 16)

            # Unmap immediately cancels timer
            btn.emit("unmap")
            self.assertFalse(ns.is_timer_active)
            self.assertEqual(len(records["timers"]), 0)

            # Remove default, map again, hover -> 225ms transition ticks then self-terminates!
            btn.remove_css_class("default")
            btn.emit("map")
            self.assertFalse(ns.is_timer_active)

            ns._on_hover_enter()
            self.assertTrue(ns.is_timer_active)
            tid = ns._timer_id
            tick_cb = records["timers"][tid]["callback"]

            # Mid-transition tick returns True (SOURCE_CONTINUE)
            now[0] = 200.0
            self.assertTrue(tick_cb())
            self.assertTrue(ns.is_timer_active)

            # Dual-frame Cairo paint during mid-transition uses push_group + OPERATOR_ADD
            cr = _RecordingCairoContext()
            ns._on_draw(ns.canvas, cr, 90, 26)
            self.assertTrue(any(op[0] == "push_group" for op in cr.ops))
            self.assertTrue(any(op == ("set_operator", stubs["cairo"].OPERATOR_ADD) for op in cr.ops))

            # At t >= 1.0, tick returns False (SOURCE_REMOVE) and stops timer -> 0% idle CPU!
            now[0] = 350.0
            self.assertFalse(tick_cb())
            self.assertFalse(ns.is_timer_active)
            self.assertFalse(ns.transition.is_animating)

            # Disabling a mapped default button immediately stops breathing pulse & timer
            btn.add_css_class("default")
            ns._on_hover_leave()
            now[0] = 2000.0
            ns.transition.advance()
            self.assertTrue(ns.is_timer_active)
            btn.set_sensitive(False)
            self.assertFalse(ns.is_timer_active)
            self.assertEqual(ns.transition.curr_state, "disabled")

        _with_isolated_r4_env(_run)

    def test_dialogs_dm_setdefid_and_uistate_mnemonics_wiring(self) -> None:
        def _run(_stubs: dict[str, Any], _records: dict[str, Any]) -> None:
            aw = _load_module("aero7_window", COMMON_DIR / "aero7_window.py")
            ctrl = _load_module("aero7_controls", COMMON_DIR / "aero7_controls.py")
            dlgs = _load_module("aero7_dialogs", COMMON_DIR / "aero7_dialogs.py")
            fd = _load_module("aero7_file_dialog", COMMON_DIR / "aero7_file_dialog.py")

            # Re-exports verified across aero7_window, aero7_controls, aero7_file_dialog
            for sym in (
                "Aero7ThemeSpriteCache",
                "compute_nine_slice_rects",
                "draw_nine_slice_surface",
                "UxThemeBufferedTransition",
                "Aero7NineSliceButton",
                "attach_aero7_nine_slice_button",
                "Aero7ScrolledWindow",
            ):
                self.assertTrue(hasattr(ctrl, sym), f"aero7_controls missing {sym}")
                self.assertTrue(hasattr(aw, sym), f"aero7_window missing re-export {sym}")

            # 1) Aero7DialogWindow.add_footer_buttons + DM_SETDEFID + WM_UPDATEUISTATE
            dlg = aw.Aero7DialogWindow(None, "Confirm", "dialog-question")
            btn_ok, btn_cancel = dlg.add_footer_buttons(
                [("_OK", lambda: None, True), ("_Cancel", lambda: None, False)]
            )
            self.assertIsInstance(btn_ok, ctrl.Aero7NineSliceButton)
            self.assertIsInstance(btn_cancel, ctrl.Aero7NineSliceButton)
            self.assertEqual(btn_ok.get_label(), "OK")
            self.assertEqual(btn_cancel.get_label(), "Cancel")

            # WM_UPDATEUISTATE show/hide mnemonics preserves overlay and updates inner label!
            dlg.uistate_mnemonics.show_mnemonics()
            self.assertEqual(btn_ok._aero7_nine_slice_label.get_markup(), "<u>O</u>K")
            self.assertEqual(btn_cancel._aero7_nine_slice_label.get_markup(), "<u>C</u>ancel")
            dlg.uistate_mnemonics.hide_mnemonics()
            self.assertIsNone(btn_ok._aero7_nine_slice_label.get_markup())
            self.assertEqual(btn_ok.get_label(), "OK")

            # DM_SETDEFID transfer updates default state & 9-slice controllers
            btn_ok.emit("map")
            btn_cancel.emit("map")
            dlg.set_focus(btn_cancel)
            self.assertTrue(btn_cancel.has_css_class("default"))
            self.assertFalse(btn_ok.has_css_class("default"))
            self.assertIn(btn_cancel.transition.curr_state, ("defaulted", "defaulted-anim"))
            self.assertEqual(btn_ok.transition.curr_state, "normal")

            # 2) Aero7TaskDialog buttons are Aero7NineSliceButton
            td = dlgs.Aero7TaskDialog(
                None,
                title="Delete",
                main_instruction="Delete item?",
                buttons=[("yes", "_Yes"), ("no", "_No")],
                default_response="yes",
            )
            self.assertIsInstance(td._action_buttons["yes"], ctrl.Aero7NineSliceButton)
            self.assertIsInstance(td._action_buttons["no"], ctrl.Aero7NineSliceButton)

            # 3) Aero7FileDialog buttons & scroll containers wired cleanly
            with tempfile.TemporaryDirectory(prefix="aero7_r4_fd_") as tmp:
                fdlg = fd.Aero7FileDialog(None, mode="open", initial_dir=Path(tmp))
                self.assertIsInstance(fdlg.btn_accept, ctrl.Aero7NineSliceButton)
                self.assertIsInstance(fdlg.btn_cancel, ctrl.Aero7NineSliceButton)
                self.assertIsInstance(fdlg.places_scroll, ctrl.Aero7ScrolledWindow)
                self.assertIsInstance(fdlg.list_scroll, ctrl.Aero7ScrolledWindow)
                self.assertIsInstance(fdlg.icon_scroll, ctrl.Aero7ScrolledWindow)
                self.assertFalse(fdlg.list_scroll.scrolled_window._overlay_scrolling)

            aw.teardown_dynamic_glass_sync()

        _with_isolated_r4_env(_run)


# ---------------------------------------------------------------------------
# 5. GTK4 Win7 Scrollbar Stepper Wrapper (Aero7ScrolledWindow)
# ---------------------------------------------------------------------------

class TestAero7ScrolledWindowSteppers(unittest.TestCase):
    def test_step_clamp_math_and_auto_hide_visibility_logic(self) -> None:
        def _run(stubs: dict[str, Any], _records: dict[str, Any]) -> None:
            Gtk = stubs["gi.repository"].Gtk
            _load_module("aero7_window", COMMON_DIR / "aero7_window.py")
            ctrl = _load_module("aero7_controls", COMMON_DIR / "aero7_controls.py")

            step = ctrl.compute_stepper_scroll_value
            # Down / Right step with explicit increment and clamping at upper - page_size
            self.assertEqual(step(0.0, 0.0, 500.0, 200.0, 25.0, "down"), 25.0)
            self.assertEqual(step(290.0, 0.0, 500.0, 200.0, 25.0, "down"), 300.0)
            self.assertEqual(step(300.0, 0.0, 500.0, 200.0, 25.0, "down"), 300.0)
            # Up / Left step and clamping at lower
            self.assertEqual(step(40.0, 0.0, 500.0, 200.0, 25.0, "up"), 15.0)
            self.assertEqual(step(10.0, 0.0, 500.0, 200.0, 25.0, "up"), 0.0)
            self.assertEqual(step(50.0, 20.0, 500.0, 200.0, 40.0, "left"), 20.0)
            # Fallback to 32.0 when step_increment <= 0 or None
            self.assertEqual(step(10.0, 0.0, 500.0, 200.0, 0.0, "right"), 42.0)
            self.assertEqual(step(10.0, 0.0, 500.0, 200.0, None, "down"), 42.0)
            # Non-scrollable (upper <= page_size) clamps to lower
            self.assertEqual(step(0.0, 0.0, 100.0, 200.0, 32.0, "down"), 0.0)

            # Auto-show / auto-hide policy truth table
            show = ctrl.should_show_scrollbar_rail
            self.assertFalse(show(Gtk.PolicyType.NEVER, 0.0, 1000.0, 100.0))
            self.assertTrue(show(Gtk.PolicyType.ALWAYS, 0.0, 100.0, 200.0))
            self.assertFalse(show(Gtk.PolicyType.AUTOMATIC, 0.0, 100.0, 100.0))
            self.assertFalse(show(Gtk.PolicyType.AUTOMATIC, 0.0, 100.5, 100.0))
            self.assertTrue(show(Gtk.PolicyType.AUTOMATIC, 0.0, 100.6, 100.0))

        _with_isolated_r4_env(_run)

    def test_scrolled_window_auto_hide_repeat_timers_trackhover_and_proxies(self) -> None:
        def _run(stubs: dict[str, Any], records: dict[str, Any]) -> None:
            Gtk = stubs["gi.repository"].Gtk
            _load_module("aero7_window", COMMON_DIR / "aero7_window.py")
            ctrl = _load_module("aero7_controls", COMMON_DIR / "aero7_controls.py")

            sw = ctrl.Aero7ScrolledWindow(sprite_cache=ctrl.Aero7ThemeSpriteCache(search_dirs=()))
            self.assertIsInstance(sw.scrolled_window, Gtk.ScrolledWindow)
            self.assertFalse(sw.scrolled_window._overlay_scrolling)

            # Proxy methods forward cleanly
            child = Gtk.ListBox()
            sw.set_child(child)
            self.assertIs(sw.get_child(), child)
            sw.set_min_content_width(180)
            sw.set_min_content_height(240)
            sw.set_propagate_natural_width(True)
            sw.set_propagate_natural_height(True)
            sw.set_hexpand(True)
            sw.set_vexpand(True)
            sw.set_overlay_scrolling(False)
            self.assertEqual(sw.scrolled_window._min_content_w, 180)
            self.assertEqual(sw.scrolled_window._min_content_h, 240)
            self.assertTrue(sw.scrolled_window._prop_nat_w)
            self.assertTrue(sw.scrolled_window._prop_nat_h)

            # Initially non-scrollable -> both rails & corner hidden
            self.assertFalse(sw._v_rail.get_visible())
            self.assertFalse(sw._h_rail.get_visible())
            self.assertFalse(sw._corner.get_visible())

            # Expand vadjustment upper > page_size -> vertical rail auto-shows!
            vadj = sw.get_vadjustment()
            hadj = sw.get_hadjustment()
            vadj.configure(0.0, 0.0, 400.0, 20.0, 100.0, 150.0)
            self.assertTrue(sw._v_rail.get_visible())
            self.assertFalse(sw._h_rail.get_visible())
            self.assertFalse(sw._corner.get_visible())

            # Expand hadjustment too -> both rails + 17x17 corner visible
            hadj.configure(0.0, 0.0, 600.0, 30.0, 100.0, 200.0)
            self.assertTrue(sw._h_rail.get_visible())
            self.assertTrue(sw._corner.get_visible())

            # PolicyType.NEVER hides horizontal rail even when scrollable
            sw.set_policy(Gtk.PolicyType.NEVER, Gtk.PolicyType.AUTOMATIC)
            self.assertFalse(sw._h_rail.get_visible())
            self.assertTrue(sw._v_rail.get_visible())
            self.assertFalse(sw._corner.get_visible())

            # Shrink vadjustment back to upper <= page_size + 0.5 -> auto-hides!
            vadj.configure(0.0, 0.0, 150.5, 20.0, 100.0, 150.0)
            self.assertFalse(sw._v_rail.get_visible())

            # Restore scrollable and test 320ms initial + 45ms repeat auto-scroll
            vadj.configure(0.0, 0.0, 400.0, 20.0, 100.0, 150.0)
            records["timers"].clear()
            records["timer_history"].clear()

            # Rail hover -> trackhover visual state
            self.assertEqual(sw.btn_down.current_visual_state(), "normal")
            sw._set_v_rail_hover(True)
            self.assertEqual(sw.btn_down.current_visual_state(), "trackhover")
            sw.btn_down._on_enter()
            self.assertEqual(sw.btn_down.current_visual_state(), "hover")

            # Press down stepper: immediate step (+20) + 320ms initial timer
            sw.btn_down._on_pressed()
            self.assertEqual(sw.btn_down.current_visual_state(), "pressed")
            self.assertEqual(vadj.get_value(), 20.0)
            self.assertTrue(sw.btn_down.is_repeating)
            init_tid, init_ms = records["timer_history"][-1]
            self.assertEqual(init_ms, 320)

            # Fire initial 320ms timer -> steps to 40 and installs 45ms continuous repeat timer
            init_cb = records["timers"][init_tid]["callback"]
            self.assertFalse(init_cb())
            self.assertEqual(vadj.get_value(), 40.0)
            rep_tid, rep_ms = records["timer_history"][-1]
            self.assertEqual(rep_ms, 45)

            # Fire 45ms repeat timer twice -> steps to 60, 80
            rep_cb = records["timers"][rep_tid]["callback"]
            self.assertTrue(rep_cb())
            self.assertEqual(vadj.get_value(), 60.0)
            self.assertTrue(rep_cb())
            self.assertEqual(vadj.get_value(), 80.0)

            # Release cancels repeat timer cleanly
            sw.btn_down._on_released()
            self.assertFalse(sw.btn_down.is_repeating)
            self.assertIn(rep_tid, records["removed_timers"])

            # Stepper draws cleanly with fallback & with sprite cache
            cr = _RecordingCairoContext()
            sw.btn_down._on_draw(sw.btn_down, cr, 17, 17)
            self.assertTrue(len(cr.ops) > 0)

            sw.emit("destroy")

        _with_isolated_r4_env(_run)


# ---------------------------------------------------------------------------
# 6. CSS, ADR-0003 Typography & Hygiene Guards
# ---------------------------------------------------------------------------

class TestR4UxThemeCssAndHygieneGuards(unittest.TestCase):
    def test_lf_endings_zero_inline_css_and_caption_lock(self) -> None:
        for rel in (
            "aero7_controls.py",
            "aero7_window.py",
            "aero7_dialogs.py",
            "aero7_file_dialog.py",
            "aero7_chrome.css",
        ):
            raw = (COMMON_DIR / rel).read_bytes()
            self.assertNotIn(b"\r\n", raw, f"{rel} must use pure Unix LF line endings")

        for py_name in ("aero7_controls.py", "aero7_dialogs.py", "aero7_file_dialog.py"):
            src = (COMMON_DIR / py_name).read_text(encoding="utf-8")
            self.assertNotIn("CssProvider", src, f"{py_name} must keep zero inline CSS")

        css = (COMMON_DIR / "aero7_chrome.css").read_text(encoding="utf-8")
        cap_lock = ":not(.minimize):not(.maximize):not(.close):not(.aero7-cap-btn)"
        self.assertIn(f"button.aero7-win7-btn.aero7-nineslice-btn{cap_lock}", css)
        self.assertIn("label.aero7-nineslice-label", css)
        self.assertIn("font-size: 9pt;", css)
        self.assertIn(".aero7-scrolled-window", css)
        self.assertIn("drawingarea.aero7-scroll-stepper", css)


if __name__ == "__main__":
    unittest.main()
