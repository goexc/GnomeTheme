#!/usr/bin/env python3
"""
Track 4 Comprehensive Unit & Contract Suite:
  1. Unified Dual-Compositor `ITaskbarList3` + `Unity.LauncherEntry` & `opaque_blend` /
     `org.aero7.ShellBridge.SetWindowGlassMargins` bridge on BOTH `Aero7AppWindow` & `Aero7DialogWindow`.
  2. `DM_SETDEFID` dynamic default pushbutton focus transfer (`Aero7DialogWindow._install_defid_tracker`),
     `.default`-only 2000ms pulse CSS, and `Aero7TaskDialog` `close-request` -> `RESPONSE_CANCEL`.
  3. Real `WM_UPDATEUISTATE` (`UISF_HIDEACCEL`) `UiStateMnemonicController`, `parse_mnemonic_label`,
     `Win32MenuBarController` integration (incl. `.win10-menu-btn` & `factory=`), `Win32MenuPopover(show_accels=...)`,
     and dialog/TaskMgr menubar wiring.
  4. `HTSYSMENU` double-click close (`<=400ms` monotonic guard bypassing modal popover swallow)
     + Control Panel `attach_titlebar_system_menu_gesture(self.titlebar_handle)`.
  5. Full Win7 `IFileDialog` parity in `Aero7FileDialog`: `Organize ▾`, `Views` split button + `Gtk.Stack`
     (`details`/`list`/`medium`/`large`), clickable breadcrumb sibling-folder chevrons, and editable
     `Win32ComboBox` filename field with live completions + persisted MRU.
  6. Control Panel per-task verb search index (`TASK_SEARCH_CATALOG`, 43 tasks across 8 categories,
     5-language parity, zero unrelated sibling dumps) + TravelLog Back/Forward search history.
  7. Task Manager `Win10Table` 800ms incremental type-ahead row jump (skipping section headers,
     repeated single-char cycling, timeout reset) strictly preserving ADR-0001 L2 Win10 6-tab interior.

Pure Python standard library `unittest` (zero GTK display server, zero third-party pip deps).
"""

from __future__ import annotations

import ast
import importlib.util
import os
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
CP_DIR = SRC_DIR / "apps" / "controlpanel"
TASKMGR_DIR = SRC_DIR / "taskmgr"

LANGS = ("en", "zh-CN", "zh-TW", "ja", "ko")
PLACEHOLDER_RE = re.compile(r"\{([a-zA-Z_][a-zA-Z0-9_]*)(?:[^}]*)\}")


def _load_module(name: str, path: Path) -> Any:
    spec = importlib.util.spec_from_file_location(name, path)
    assert spec and spec.loader
    mod = importlib.util.module_from_spec(spec)
    sys.modules[name] = mod
    spec.loader.exec_module(mod)
    return mod


def _make_stateful_gi_cairo_stubs() -> tuple[dict[str, types.ModuleType], dict[str, Any]]:
    """Rich stateful headless PyGObject + Cairo stubs for testing interactive GTK4/Gio logic."""
    bus_records: dict[str, Any] = {
        "signals": [],
        "calls": [],
        "css_loaded": [],
        "bus_raises": False,
    }

    class _FakeBus:
        def emit_signal(
            self,
            dest: Any,
            obj_path: str,
            iface: str,
            signal_name: str,
            parameters: Any,
        ) -> None:
            bus_records["signals"].append((dest, obj_path, iface, signal_name, parameters))

        def call(
            self,
            bus_name: str,
            obj_path: str,
            iface: str,
            method: str,
            parameters: Any,
            reply_type: Any,
            flags: Any,
            timeout_ms: int,
            cancellable: Any,
            callback: Any = None,
        ) -> None:
            bus_records["calls"].append((bus_name, obj_path, iface, method, parameters))
            if callable(callback):
                callback(self, None)

        def call_finish(self, _res: Any) -> Any:
            return None

    fake_bus = _FakeBus()

    class _FakeVariant:
        def __init__(self, fmt: str, value: Any) -> None:
            self.fmt = fmt
            self.value = value

        def unpack(self) -> Any:
            return self.value

        def recursiveUnpack(self) -> Any:
            if isinstance(self.value, dict):
                return {k: (v.unpack() if isinstance(v, _FakeVariant) else v) for k, v in self.value.items()}
            if isinstance(self.value, tuple):
                return tuple(
                    (
                        {k: (vv.unpack() if isinstance(vv, _FakeVariant) else vv) for k, vv in item.items()}
                        if isinstance(item, dict)
                        else (item.unpack() if isinstance(item, _FakeVariant) else item)
                    )
                    for item in self.value
                )
            return self.value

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
            self._child: Any = None
            self._parent: Any = None
            self._controllers: list[Any] = []
            self._sensitive: bool = True
            self._visible: bool = True
            self._title: str = ""
            self._text: str = str(kwargs.get("label", ""))
            self._markup: str | None = None
            self._use_underline: bool = False
            self._application: Any = kwargs.get("application")
            self._transient_for: Any = None
            self._active: bool = False
            self._maximized: bool = False
            self._resizable: bool = True
            self._focus_widget: Any = None
            self._default_widget: Any = None
            self._closed: bool = False
            self._popped_up: bool = False
            self._visible_child_name: str = ""
            self._named_children: dict[str, Any] = {}
            self._selected_row: Any = None
            self._selected_children: list[Any] = []
            self._active_check: bool = False
            self._tooltip: str = ""
            self._bounds: tuple[float, float, float, float] | None = None
            self._surface: Any = None
            self._width: int = 800
            self._height: int = 600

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

        def set_parent(self, parent: Any) -> None:
            self._parent = parent

        def unparent(self) -> None:
            self._parent = None

        def add_named(self, child: Any, name: str) -> None:
            self._named_children[name] = child
            child._parent = self

        def set_visible_child_name(self, name: str) -> None:
            self._visible_child_name = name

        def get_visible_child_name(self) -> str:
            return self._visible_child_name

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

        def get_use_underline(self) -> bool:
            return self._use_underline

        def set_sensitive(self, val: bool) -> None:
            self._sensitive = bool(val)

        def get_sensitive(self) -> bool:
            return self._sensitive

        def set_visible(self, val: bool) -> None:
            self._visible = bool(val)

        def get_visible(self) -> bool:
            return self._visible

        def set_title(self, title: str) -> None:
            self._title = str(title)

        def get_title(self) -> str:
            return self._title

        def get_application(self) -> Any:
            return self._application

        def set_transient_for(self, parent: Any) -> None:
            self._transient_for = parent

        def get_transient_for(self) -> Any:
            return self._transient_for

        def is_active(self) -> bool:
            return self._active

        def is_maximized(self) -> bool:
            return self._maximized

        def is_fullscreen(self) -> bool:
            return False

        def set_resizable(self, val: bool) -> None:
            self._resizable = bool(val)

        def get_resizable(self) -> bool:
            return self._resizable

        def get_focus(self) -> Any:
            return self._focus_widget

        def set_focus(self, widget: Any) -> None:
            self._focus_widget = widget
            self.emit("notify::focus-widget", None)

        def set_default_widget(self, widget: Any) -> None:
            self._default_widget = widget

        def get_default_widget(self) -> Any:
            return self._default_widget

        def grab_focus(self) -> bool:
            return True

        def activate(self) -> bool:
            self.emit("clicked")
            return True

        def close(self) -> None:
            self._closed = True
            self.emit("close-request")

        def popup(self) -> None:
            self._popped_up = True

        def popdown(self) -> None:
            if self._popped_up:
                self._popped_up = False
                self.emit("closed")

        def set_active(self, val: bool) -> None:
            self._active_check = bool(val)

        def get_active(self) -> bool:
            return self._active_check

        def set_tooltip_text(self, txt: str) -> None:
            self._tooltip = str(txt)

        def get_selected_row(self) -> Any:
            return self._selected_row

        def select_row(self, row: Any) -> None:
            self._selected_row = row
            self.emit("row-selected", row)

        def get_row_at_index(self, idx: int) -> Any:
            return self._children[idx] if 0 <= idx < len(self._children) else None

        def get_selected_children(self) -> list[Any]:
            return list(self._selected_children)

        def select_child(self, child: Any) -> None:
            self._selected_children = [child] if child is not None else []
            self.emit("selected-children-changed")

        def get_child_at_index(self, idx: int) -> Any:
            return self._children[idx] if 0 <= idx < len(self._children) else None

        def get_surface(self) -> Any:
            return self._surface

        def get_display(self) -> Any:
            return gdk_mod.Display.get_default()

        def get_width(self) -> int:
            return self._width

        def get_height(self) -> int:
            return self._height

        def get_root(self) -> Any:
            cur = self
            while cur._parent is not None:
                cur = cur._parent
            return cur

        def compute_bounds(self, _other: Any) -> tuple[bool, Any]:
            if self._bounds is None:
                return (False, None)
            x, y, w, h = self._bounds
            rect = types.SimpleNamespace(
                get_x=lambda: x,
                get_y=lambda: y,
                get_width=lambda: w,
                get_height=lambda: h,
            )
            return (True, rect)

        def __getattr__(self, _name: str) -> Any:
            return lambda *_a, **_kw: None

    class _StubController(_StubWidget):
        def __init__(self, *args: Any, **kwargs: Any) -> None:
            super().__init__(*args, **kwargs)
            self._button: int = 1
            self._widget: Any = None
            self._state: Any = None

        def set_button(self, b: int) -> None:
            self._button = int(b)

        def get_current_button(self) -> int:
            return self._button

        def get_widget(self) -> Any:
            return self._widget

        def set_state(self, st: Any) -> None:
            self._state = st

    class _StubCssProvider(_StubWidget):
        def load_from_string(self, css: str) -> None:
            bus_records["css_loaded"].append(css)

        def load_from_data(self, data: bytes) -> None:
            bus_records["css_loaded"].append(data.decode("utf-8"))

        def load_from_path(self, _path: str) -> None:
            pass

    class _StubAdjustment(_StubWidget):
        def __init__(self, value: float = 0.0, lower: float = 0.0, upper: float = 100.0, **_kw: Any) -> None:
            super().__init__()
            self._value = float(value)
            self._lower = float(lower)
            self._upper = float(upper)
            self._page_size = float(_kw.get("page_size", 100.0))

        def get_value(self) -> float:
            return self._value

        def set_value(self, v: float) -> None:
            self._value = float(v)

        def get_page_size(self) -> float:
            return self._page_size

        def configure(self, val: float, lower: float, upper: float, _si: float, _pi: float, ps: float) -> None:
            self._value = float(val)
            self._lower = float(lower)
            self._upper = float(upper)
            self._page_size = float(ps)

    gtk_mod = types.ModuleType("Gtk")
    base_map: dict[str, type] = {
        "Widget": _StubWidget,
        "Window": type("Window", (_StubWidget,), {}),
        "ApplicationWindow": None,  # filled below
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
        "ScrolledWindow": type("ScrolledWindow", (_StubWidget,), {}),
        "FlowBox": type("FlowBox", (_StubWidget,), {}),
        "FlowBoxChild": type("FlowBoxChild", (_StubWidget,), {}),
        "ListBox": type("ListBox", (_StubWidget,), {}),
        "ListBoxRow": type("ListBoxRow", (_StubWidget,), {}),
        "Popover": type("Popover", (_StubWidget,), {}),
        "Notebook": type("Notebook", (_StubWidget,), {}),
        "Scale": type("Scale", (_StubWidget,), {}),
        "Separator": type("Separator", (_StubWidget,), {}),
        "SpinButton": type("SpinButton", (_StubWidget,), {}),
        "DropDown": type("DropDown", (_StubWidget,), {}),
        "DrawingArea": type("DrawingArea", (_StubWidget,), {}),
        "Picture": type("Picture", (_StubWidget,), {}),
        "ProgressBar": type("ProgressBar", (_StubWidget,), {}),
        "Expander": type("Expander", (_StubWidget,), {}),
        "TextView": type("TextView", (_StubWidget,), {}),
        "WindowControls": type("WindowControls", (_StubWidget,), {}),
        "Scrollbar": type("Scrollbar", (_StubWidget,), {}),
        "Application": type("Application", (_StubWidget,), {}),
        "EventControllerKey": _StubController,
        "EventControllerFocus": _StubController,
        "EventControllerMotion": _StubController,
        "EventControllerScroll": _StubController,
        "GestureClick": _StubController,
        "GestureDrag": _StubController,
        "DragSource": _StubController,
        "DropTarget": _StubController,
        "CssProvider": _StubCssProvider,
        "IconTheme": type("IconTheme", (_StubWidget,), {"get_for_display": staticmethod(lambda _d: _StubWidget())}),
        "Adjustment": _StubAdjustment,
        "StringList": type("StringList", (_StubWidget,), {}),
    }
    base_map["ApplicationWindow"] = type("ApplicationWindow", (base_map["Window"],), {})
    base_map["ToggleButton"] = type("ToggleButton", (base_map["Button"],), {})
    base_map["CheckButton"] = type("CheckButton", (_StubWidget,), {})
    base_map["MenuButton"] = type("MenuButton", (_StubWidget,), {})
    base_map["LinkButton"] = type("LinkButton", (base_map["Button"],), {})
    for name, cls in base_map.items():
        setattr(gtk_mod, name, cls)

    for enum_name in (
        "Orientation", "Align", "PolicyType", "SelectionMode", "StackTransitionType",
        "PositionType", "PackType", "ContentFit", "Justification", "EventSequenceState",
        "EventControllerScrollFlags", "PropagationPhase", "DirectionType", "IconLookupFlags",
        "TextDirection", "EntryIconPosition", "PickFlags",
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
    gdk_mod.Texture = _StubWidget  # type: ignore[attr-defined]
    gdk_mod.ContentProvider = _StubWidget  # type: ignore[attr-defined]
    gdk_mod.Clipboard = _StubWidget  # type: ignore[attr-defined]
    gdk_mod.Rectangle = lambda: types.SimpleNamespace(x=0, y=0, width=0, height=0)  # type: ignore[attr-defined]
    gdk_mod.ModifierType = _StubEnum({  # type: ignore[attr-defined]
        "SHIFT_MASK": 1,
        "CONTROL_MASK": 4,
        "ALT_MASK": 8,
        "SUPER_MASK": 64,
    })
    gdk_mod.DragAction = _StubEnum()  # type: ignore[attr-defined]
    gdk_mod.ToplevelState = _StubEnum()  # type: ignore[attr-defined]
    gdk_mod.CURRENT_TIME = 0  # type: ignore[attr-defined]
    gdk_mod.keyval_to_unicode = lambda kv: kv if 0x20 <= kv <= 0x7E else 0  # type: ignore[attr-defined]
    special_keys = {
        "Escape": 0xFF1B, "Return": 0xFF0D, "KP_Enter": 0xFF8D, "BackSpace": 0xFF08,
        "Delete": 0xFFFF, "Menu": 0xFF67, "Tab": 0xFF09, "ISO_Left_Tab": 0xFE20,
        "Page_Up": 0xFF55, "Page_Down": 0xFF56, "Home": 0xFF50, "End": 0xFF57,
        "space": 0x020, "Left": 0xFF51, "Up": 0xFF52, "Right": 0xFF53, "Down": 0xFF54,
        "Alt_L": 0xFFE9, "Alt_R": 0xFFEA, "Control_L": 0xFFE3, "Control_R": 0xFFE4,
        "F1": 0xFFBE, "F2": 0xFFBF, "F3": 0xFFC0, "F4": 0xFFC1, "F5": 0xFFC2,
        "F6": 0xFFC3, "F10": 0xFFC7, "F11": 0xFFC8,
    }
    for k, v in special_keys.items():
        setattr(gdk_mod, f"KEY_{k}", v)
    for code in range(ord("a"), ord("z") + 1):
        setattr(gdk_mod, f"KEY_{chr(code)}", code)
        setattr(gdk_mod, f"KEY_{chr(code).upper()}", code - 32)

    gio_mod = types.ModuleType("Gio")
    for name in (
        "File", "FileMonitor", "Settings", "SettingsSchemaSource",
        "ApplicationCommandLine", "AsyncResult", "AppInfo", "VolumeMonitor",
        "DBusConnection", "DBusInterfaceInfo", "DBusMethodInvocation",
        "DBusNodeInfo", "ListStore",
    ):
        setattr(gio_mod, name, _StubWidget)
    for ename in (
        "ApplicationFlags", "FileMonitorFlags", "FileQueryInfoFlags",
        "FileCopyFlags", "MountUnmountFlags", "FileType", "DBusCallFlags", "BusType",
    ):
        setattr(gio_mod, ename, _StubEnum())

    def _bus_get_sync(_bus_type: Any, _cancellable: Any = None) -> Any:
        if bus_records["bus_raises"]:
            raise RuntimeError("No session D-Bus available")
        return fake_bus

    gio_mod.bus_get_sync = _bus_get_sync  # type: ignore[attr-defined]

    glib_mod = types.ModuleType("GLib")
    glib_mod.PRIORITY_DEFAULT = 0  # type: ignore[attr-defined]
    glib_mod.SOURCE_REMOVE = False  # type: ignore[attr-defined]
    glib_mod.Bytes = _StubWidget  # type: ignore[attr-defined]
    glib_mod.Variant = _FakeVariant  # type: ignore[attr-defined]
    glib_mod.UserDirectory = _StubEnum()  # type: ignore[attr-defined]
    glib_mod.get_user_special_dir = lambda *_a: None  # type: ignore[attr-defined]
    glib_mod.get_prgname = lambda: "aero7-test"  # type: ignore[attr-defined]
    glib_mod.idle_add = lambda *_a, **_kw: 1  # type: ignore[attr-defined]
    glib_mod.timeout_add = lambda *_a, **_kw: 1  # type: ignore[attr-defined]
    glib_mod.timeout_add_seconds = lambda *_a, **_kw: 1  # type: ignore[attr-defined]
    glib_mod.source_remove = lambda *_a: True  # type: ignore[attr-defined]
    glib_mod.markup_escape_text = lambda s: str(s).replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")  # type: ignore[attr-defined]

    pango_mod = types.ModuleType("Pango")
    for ename in ("EllipsizeMode", "WrapMode", "Alignment", "Weight", "Style"):
        setattr(pango_mod, ename, _StubEnum())
    pango_mod.FontDescription = _StubWidget  # type: ignore[attr-defined]

    pangocairo_mod = types.ModuleType("PangoCairo")
    pangocairo_mod.create_layout = lambda *_a: _StubWidget()  # type: ignore[attr-defined]
    pangocairo_mod.show_layout = lambda *_a: None  # type: ignore[attr-defined]

    gobject_mod = types.ModuleType("GObject")
    gobject_mod.Object = _StubWidget  # type: ignore[attr-defined]
    gobject_mod.SignalFlags = _StubEnum()  # type: ignore[attr-defined]

    pixbuf_mod = types.ModuleType("GdkPixbuf")
    pixbuf_mod.Pixbuf = _StubWidget  # type: ignore[attr-defined]

    gi_repo = types.ModuleType("gi.repository")
    gi_repo.Gtk = gtk_mod  # type: ignore[attr-defined]
    gi_repo.Gdk = gdk_mod  # type: ignore[attr-defined]
    gi_repo.Gio = gio_mod  # type: ignore[attr-defined]
    gi_repo.GLib = glib_mod  # type: ignore[attr-defined]
    gi_repo.GObject = gobject_mod  # type: ignore[attr-defined]
    gi_repo.Pango = pango_mod  # type: ignore[attr-defined]
    gi_repo.PangoCairo = pangocairo_mod  # type: ignore[attr-defined]
    gi_repo.GdkPixbuf = pixbuf_mod  # type: ignore[attr-defined]

    gi_mod = types.ModuleType("gi")
    gi_mod.require_version = lambda *_a, **_kw: None  # type: ignore[attr-defined]
    gi_mod.repository = gi_repo  # type: ignore[attr-defined]

    cairo_mod = types.ModuleType("cairo")
    cairo_mod.FORMAT_ARGB32 = 0  # type: ignore[attr-defined]
    cairo_mod.__getattr__ = lambda _name: _StubWidget  # type: ignore[attr-defined]

    return (
        {
            "gi": gi_mod,
            "gi.repository": gi_repo,
            "gi.repository.Gtk": gtk_mod,
            "gi.repository.Gdk": gdk_mod,
            "gi.repository.Gio": gio_mod,
            "gi.repository.GLib": glib_mod,
            "gi.repository.GObject": gobject_mod,
            "gi.repository.Pango": pango_mod,
            "gi.repository.PangoCairo": pangocairo_mod,
            "gi.repository.GdkPixbuf": pixbuf_mod,
            "cairo": cairo_mod,
        },
        bus_records,
    )


def _with_stateful_stubs(
    loader: Any,
    *,
    extra_paths: tuple[Path, ...] = (),
    ephemeral: tuple[str, ...] = (),
) -> tuple[Any, dict[str, Any]]:
    stubs, records = _make_stateful_gi_cairo_stubs()
    # Also isolate any pre-loaded package aliases (e.g. `common.aero7_window`,
    # `apps.common.aero7_window`, `src.apps.common.aero7_window`) left in sys.modules
    # by earlier tests during `unittest discover`.
    matched_ephemeral = [
        k for k in list(sys.modules.keys())
        if any(k == e or k.endswith(f".{e}") for e in ephemeral)
    ]
    all_keys = (*stubs.keys(), *ephemeral, *matched_ephemeral)
    saved = {k: sys.modules.get(k) for k in all_keys}
    before_keys = set(sys.modules.keys())
    orig_path = list(sys.path)
    try:
        for p in extra_paths:
            sp = str(p)
            if sp not in sys.path:
                sys.path.insert(0, sp)
        sys.modules.update(stubs)
        for k in (*ephemeral, *matched_ephemeral):
            sys.modules.pop(k, None)
        res = loader(stubs, records)
        return res, records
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


def _assert_5lang_table(tc: unittest.TestCase, table: dict[str, dict[str, str]], label: str) -> None:
    tc.assertEqual(set(table.keys()), set(LANGS), f"{label} missing languages")
    en_keys = set(table["en"].keys())
    tc.assertGreater(len(en_keys), 0, f"{label} is empty")
    for lg in LANGS:
        tc.assertEqual(set(table[lg].keys()), en_keys, f"{label}[{lg!r}] keys drifted from 'en'")
        for k in en_keys:
            val = table[lg][k]
            tc.assertIsInstance(val, str)
            tc.assertTrue(val.strip(), f"{label}[{lg!r}][{k!r}] is blank")
            en_ph = set(PLACEHOLDER_RE.findall(table["en"][k]))
            lg_ph = set(PLACEHOLDER_RE.findall(val))
            tc.assertEqual(lg_ph, en_ph, f"{label}[{lg!r}][{k!r}] placeholder mismatch")


# ---------------------------------------------------------------------------
# Mechanism 1: Unified Dual-Compositor ITaskbarList3 + Unity.LauncherEntry +
#              opaque_blend + org.aero7.ShellBridge.SetWindowGlassMargins
# ---------------------------------------------------------------------------

class TestMech1DualCompositorDwmTaskbarAndShellBridge(unittest.TestCase):
    def test_both_app_and_dialog_expose_all_required_methods_in_ast(self) -> None:
        win_src = (COMMON_DIR / "aero7_window.py").read_text(encoding="utf-8")
        tree = ast.parse(win_src)
        required = (
            "set_taskbar_progress",
            "flash_taskbar_window",
            "set_dwm_caption_button_mask",
            "set_dwm_overlay_icon",
            "set_dwm_thumbnail_clip",
            "attach_titlebar_system_menu_gesture",
        )
        for cls_name in ("Aero7AppWindow", "Aero7DialogWindow"):
            cls_node = next(n for n in tree.body if isinstance(n, ast.ClassDef) and n.name == cls_name)
            methods = {n.name for n in cls_node.body if isinstance(n, ast.FunctionDef)}
            for m in required:
                self.assertIn(m, methods, f"{cls_name} missing public method {m}")

    def test_taskbar_progress_flash_caption_overlay_clip_opaque_and_shellbridge(self) -> None:
        def _run(stubs: dict[str, Any], records: dict[str, Any]) -> None:
            dwm_mod = _load_module("aero7_dwm_bridge", COMMON_DIR / "aero7_dwm_bridge.py")
            aw = _load_module("aero7_window", COMMON_DIR / "aero7_window.py")
            aw._SESSION_BUS_CACHE = None

            # 1) Active aero7-dwm compositor via MockDwmBackend
            mock_dwm = dwm_mod.MockDwmBackend(available=True, initial_colorization=(0xC4246BB2, 0, 50))
            dwm_mod.set_dwm_backend(mock_dwm, dispatch_fn=lambda fn: fn())

            fake_app = types.SimpleNamespace(get_application_id=lambda: "org.aero7.Explorer")
            app_win = aw.Aero7AppWindow(fake_app, "Explorer", "system-file-manager")
            app_win._surface = types.SimpleNamespace(id="app-surf")
            app_win.emit("realize")
            app_win.emit("map")
            self.assertTrue(app_win.is_dwm_native_glass_active())

            dlg_win = aw.Aero7DialogWindow(app_win, "Copy Progress", "document-save")
            dlg_win._desktop_uri = "application://org.aero7.CopyDialog.desktop"
            dlg_win._surface = types.SimpleNamespace(id="dlg-surf")
            dlg_win.emit("realize")
            dlg_win.emit("map")
            self.assertTrue(dlg_win.is_dwm_native_glass_active())

            # Test set_taskbar_progress on BOTH AppWindow and DialogWindow
            records["signals"].clear()
            app_win.set_taskbar_progress("normal", 0.65)
            dlg_win.set_taskbar_progress("paused", 0.40)
            dlg_win.set_taskbar_progress("indeterminate", 0.0)
            dlg_win.set_taskbar_progress("error", 1.5)  # clamped to 1.0
            dlg_win.set_taskbar_progress("none", 0.5)

            app_prog_calls = [c for c in mock_dwm.calls if c[0] == "set_taskbar_progress"]
            self.assertIn(("set_taskbar_progress", app_win._dwm_controller.handle.token, dwm_mod.DWM_PROGRESS_NORMAL, 650), app_prog_calls)
            self.assertIn(("set_taskbar_progress", dlg_win._dwm_controller.handle.token, dwm_mod.DWM_PROGRESS_PAUSED, 400), app_prog_calls)
            self.assertIn(("set_taskbar_progress", dlg_win._dwm_controller.handle.token, dwm_mod.DWM_PROGRESS_INDETERMINATE, 0), app_prog_calls)
            self.assertIn(("set_taskbar_progress", dlg_win._dwm_controller.handle.token, dwm_mod.DWM_PROGRESS_ERROR, 1000), app_prog_calls)
            self.assertIn(("set_taskbar_progress", dlg_win._dwm_controller.handle.token, dwm_mod.DWM_PROGRESS_NONE, 0), app_prog_calls)

            # Verify Unity.LauncherEntry signals emitted for every call
            self.assertEqual(len(records["signals"]), 5)
            uri0, props0 = records["signals"][0][4].recursiveUnpack()
            self.assertEqual(uri0, "application://org.aero7.Explorer.desktop")
            self.assertAlmostEqual(props0["progress"], 0.65, places=3)
            self.assertTrue(props0["progress-visible"])
            self.assertEqual(props0["progress-state"], "normal")

            uri4, props4 = records["signals"][4][4].recursiveUnpack()
            self.assertEqual(uri4, "application://org.aero7.CopyDialog.desktop")
            self.assertFalse(props4["progress-visible"])
            self.assertEqual(props4["progress-state"], "none")

            # Test flash_taskbar_window + auto-clear urgent on notify::is-active
            records["signals"].clear()
            app_win.flash_taskbar_window(count=3, continuous=False)
            self.assertTrue(any(c[0] == "flash_window" and c[2] == 3 and c[3] is False for c in mock_dwm.calls))
            _u, p_urg = records["signals"][-1][4].recursiveUnpack()
            self.assertTrue(p_urg["urgent"])

            # Focusing the window must auto-clear urgent: False
            app_win._active = True
            app_win.emit("notify::is-active", None)
            _u2, p_clr = records["signals"][-1][4].recursiveUnpack()
            self.assertFalse(p_clr["urgent"])

            # Test set_dwm_caption_button_mask, set_dwm_overlay_icon, set_dwm_thumbnail_clip
            app_win.set_dwm_caption_button_mask(show_min=True, show_max=False, show_close=True)
            self.assertTrue(any(c[0] == "set_caption_button_mask" and c[2] == 0x05 for c in mock_dwm.calls))

            app_win.set_dwm_overlay_icon("emblem-ok", "7")
            self.assertTrue(any(c[0] == "set_overlay_icon" and c[2] == "emblem-ok" and c[3] == 7 for c in mock_dwm.calls))

            dlg_win.set_dwm_thumbnail_clip(12, 24, 320, 180)
            self.assertTrue(any(c[0] == "set_thumbnail_clip" and c[2:] == (12, 24, 320, 180) for c in mock_dwm.calls))

            # Test opaque_blend=True in _on_dwm_colorization_changed
            records["css_loaded"].clear()
            mock_dwm.emit_colorization_changed(0xCC1E5AA8, opaque_blend=1, intensity_pct=70)
            self.assertTrue(app_win.has_css_class("aero7-opaque-glass"))
            self.assertTrue(dlg_win.has_css_class("aero7-opaque-glass"))
            self.assertTrue(records["css_loaded"], "Dynamic glass CSS must refresh on colorization_changed")
            latest_css = records["css_loaded"][-1]
            self.assertIn(".aero7-opaque-glass", latest_css)
            self.assertIn("1.000)", latest_css)
            self.assertIn(":not(.aero7-opaque-glass)", latest_css)

            mock_dwm.emit_colorization_changed(0xCC1E5AA8, opaque_blend=0, intensity_pct=40)
            self.assertFalse(app_win.has_css_class("aero7-opaque-glass"))
            self.assertFalse(dlg_win.has_css_class("aero7-opaque-glass"))

            # 2) GNOME Mutter session (aero7-dwm absent): custom margins -> org.aero7.ShellBridge.SetWindowGlassMargins
            mock_gnome = dwm_mod.MockDwmBackend(available=False)
            dwm_mod.set_dwm_backend(mock_gnome, dispatch_fn=lambda fn: fn())
            records["calls"].clear()

            cp_like = aw.Aero7AppWindow(
                types.SimpleNamespace(get_application_id=lambda: "org.aero7.ControlPanel"),
                "Control Panel",
                "preferences-system",
                dwm_extended_margins=(9, 9, 75, 9),
            )
            cp_like.emit("map")
            self.assertFalse(cp_like.is_dwm_native_glass_active())
            margin_calls = [c for c in records["calls"] if c[3] == "SetWindowGlassMargins"]
            self.assertEqual(len(margin_calls), 1)
            bus_name, obj_path, iface, method, variant = margin_calls[0]
            self.assertEqual((bus_name, obj_path, iface, method), ("org.aero7.ShellBridge", "/org/aero7/ShellBridge", "org.aero7.ShellBridge", "SetWindowGlassMargins"))
            # Matches windowBridgeDbus.js `(wm_class_or_title, top, right, bottom, left)`
            self.assertEqual(variant.unpack(), ("org.aero7.ControlPanel", 75, 9, 9, 9))

            # Dynamic update via set_dwm_extended_margins on GNOME also forwards
            cp_like.set_dwm_extended_margins(9, 9, 36, 56)
            margin_calls = [c for c in records["calls"] if c[3] == "SetWindowGlassMargins"]
            self.assertEqual(margin_calls[-1][4].unpack(), ("org.aero7.ControlPanel", 36, 9, 56, 9))

            # 3) Headless bus failure never crashes
            aw._SESSION_BUS_CACHE = None
            records["bus_raises"] = True
            cp_like.set_taskbar_progress("normal", 0.5)
            cp_like.flash_taskbar_window(2, False)

            aw.teardown_dynamic_glass_sync()
            dwm_mod.set_dwm_backend(None)

        _with_stateful_stubs(
            _run,
            extra_paths=(COMMON_DIR,),
            ephemeral=(
                "aero7_dwm_bridge", "aero7_window", "aero7_controls",
                "aero7_dialogs", "aero7_file_dialog", "aero7_nav_bar",
            ),
        )


# ---------------------------------------------------------------------------
# Mechanism 2: DM_SETDEFID Dynamic Default Pushbutton Transfer & TaskDialog Close
# ---------------------------------------------------------------------------

class TestMech2DmSetDefIdAndTaskDialogClose(unittest.TestCase):
    def test_dm_setdefid_focus_transfer_and_restore(self) -> None:
        def _run(stubs: dict[str, Any], _records: dict[str, Any]) -> None:
            Gtk = stubs["gi.repository"].Gtk
            aw = _load_module("aero7_window", COMMON_DIR / "aero7_window.py")
            dlgs = _load_module("aero7_dialogs", COMMON_DIR / "aero7_dialogs.py")

            dlg = aw.Aero7DialogWindow(None, "Confirm Action", "dialog-question")
            btns = dlg.add_footer_buttons([("OK", lambda: None, True), ("Cancel", lambda: None, False)])
            btn_ok, btn_cancel = btns

            self.assertIs(dlg._orig_default_btn, btn_ok)
            self.assertIs(dlg.get_default_widget(), btn_ok)
            self.assertTrue(btn_ok.has_css_class("default"))
            self.assertFalse(btn_cancel.has_css_class("default"))

            # Move focus to Cancel pushbutton -> .default & default_widget transfer dynamically
            dlg.set_focus(btn_cancel)
            self.assertIs(dlg.get_default_widget(), btn_cancel)
            self.assertTrue(btn_cancel.has_css_class("default"))
            self.assertFalse(btn_ok.has_css_class("default"))
            # Original default preserved
            self.assertIs(dlg._orig_default_btn, btn_ok)

            # Move focus to non-pushbutton widgets (Entry, CheckButton, ListBox, ToggleButton, Close caption) -> restore OK
            for non_push in (Gtk.Entry(), Gtk.CheckButton(), Gtk.ListBox(), Gtk.ToggleButton(), dlg.close_button):
                dlg.set_focus(btn_cancel)
                self.assertIs(dlg.get_default_widget(), btn_cancel)
                dlg.set_focus(non_push)
                self.assertIs(dlg.get_default_widget(), btn_ok, f"Focus on {type(non_push).__name__} must restore original default")
                self.assertTrue(btn_ok.has_css_class("default"))
                self.assertFalse(btn_cancel.has_css_class("default"))

            # TaskDialog close-request invokes RESPONSE_CANCEL exactly once
            got: list[str] = []
            td = dlgs.Aero7TaskDialog(
                None,
                title="Delete",
                main_instruction="Delete file?",
                buttons=[("yes", "Yes"), ("no", "No")],
                default_response="yes",
                on_response=got.append,
            )
            td.emit("close-request")
            self.assertEqual(got, [dlgs.RESPONSE_CANCEL])
            self.assertEqual(td.get_response(), dlgs.RESPONSE_CANCEL)
            # Second close-request is idempotent
            td.emit("close-request")
            self.assertEqual(got, [dlgs.RESPONSE_CANCEL])

            # If button already responded, close-request does not override response
            got2: list[str] = []
            td2 = dlgs.Aero7TaskDialog(
                None,
                title="Save",
                buttons=[("yes", "Yes"), ("no", "No")],
                on_response=got2.append,
            )
            td2._emit_response("yes")
            self.assertEqual(got2, ["yes"])
            self.assertEqual(td2.get_response(), "yes")

            aw.teardown_dynamic_glass_sync()

        _with_stateful_stubs(
            _run,
            extra_paths=(COMMON_DIR,),
            ephemeral=("aero7_dwm_bridge", "aero7_window", "aero7_controls", "aero7_dialogs", "aero7_file_dialog"),
        )

    def test_chrome_css_pulses_only_active_default_not_stuck_primary(self) -> None:
        css = (COMMON_DIR / "aero7_chrome.css").read_text(encoding="utf-8")
        # Strip comments
        clean = re.sub(r"/\*.*?\*/", "", css, flags=re.S)
        # Verify pulse rule applies to .default and NOT button.aero7-win7-btn.primary
        pulse_blocks = re.findall(r"([^{]+)\{[^}]*aero7-default-btn-pulse\s+2(?:\.0)?s[^}]*\}", clean)
        self.assertTrue(pulse_blocks, "Missing 2.0s aero7-default-btn-pulse rule")
        for sel in pulse_blocks:
            self.assertIn(".default", sel)
            self.assertNotIn(".primary", sel, f"Pulse must not be stuck on .primary: {sel}")


# ---------------------------------------------------------------------------
# Mechanism 3: Real WM_UPDATEUISTATE (UISF_HIDEACCEL) Mnemonic Controller
# ---------------------------------------------------------------------------

class TestMech3UiStateMnemonicController(unittest.TestCase):
    def test_parse_mnemonic_label_all_formats(self) -> None:
        def _run(_stubs: dict[str, Any], _records: dict[str, Any]) -> None:
            _load_module("aero7_window", COMMON_DIR / "aero7_window.py")
            ctrl = _load_module("aero7_controls", COMMON_DIR / "aero7_controls.py")
            p = ctrl.parse_mnemonic_label

            self.assertEqual(p("_File"), ("File", "<u>F</u>ile", "f"))
            self.assertEqual(p("E_xit"), ("Exit", "E<u>x</u>it", "x"))
            self.assertEqual(p("&Apply"), ("Apply", "<u>A</u>pply", "a"))
            self.assertEqual(p("文件(&F)"), ("文件(F)", "文件(<u>F</u>)", "f"))
            self.assertEqual(p("文件(_F)"), ("文件(F)", "文件(<u>F</u>)", "f"))
            self.assertEqual(p("应用(A)"), ("应用(A)", "应用(<u>A</u>)", "a"))
            self.assertEqual(p("另存为(A)..."), ("另存为(A)...", "另存为(<u>A</u>)...", "a"))
            self.assertEqual(p("Save & Exit"), ("Save & Exit", "Save &amp; Exit", None))
            self.assertEqual(p("Save && &Exit"), ("Save & Exit", "Save &amp; <u>E</u>xit", "e"))
            self.assertEqual(p("foo__bar _Open"), ("foo_bar Open", "foo_bar <u>O</u>pen", "o"))
            self.assertEqual(p("<None>"), ("<None>", "&lt;None&gt;", None))

        _with_stateful_stubs(
            _run,
            extra_paths=(COMMON_DIR,),
            ephemeral=("aero7_dwm_bridge", "aero7_window", "aero7_controls", "aero7_dialogs", "aero7_file_dialog"),
        )

    def test_uistate_hide_show_menubar_and_popover_show_accels(self) -> None:
        def _run(stubs: dict[str, Any], _records: dict[str, Any]) -> None:
            Gtk = stubs["gi.repository"].Gtk
            aw = _load_module("aero7_window", COMMON_DIR / "aero7_window.py")
            ctrl = _load_module("aero7_controls", COMMON_DIR / "aero7_controls.py")

            win = aw.Aero7AppWindow(None, "Test App", "utilities-system-monitor")
            self.assertIsNotNone(win.uistate_mnemonics)
            self.assertFalse(win.uistate_mnemonics.is_visible)

            b_file = Gtk.Button()
            b_opt = Gtk.Button()
            b_view = Gtk.Button()
            lbl_file = win.uistate_mnemonics.register_button(b_file, "_File")
            lbl_opt = win.uistate_mnemonics.register_button(b_opt, "选项(&O)")
            lbl_view = win.uistate_mnemonics.register_button(b_view, "查看(V)")

            # Default UISF_HIDEACCEL: plain text, zero <u> markup
            self.assertEqual(lbl_file.get_text(), "File")
            self.assertIsNone(lbl_file.get_markup())
            self.assertEqual(lbl_opt.get_text(), "选项(O)")
            self.assertIsNone(lbl_opt.get_markup())
            self.assertEqual(lbl_view.get_text(), "查看(V)")
            self.assertIsNone(lbl_view.get_markup())

            # Show mnemonics -> Pango <u> markup active + .aero7-show-mnemonics on window
            win.uistate_mnemonics.show_mnemonics()
            self.assertTrue(win.uistate_mnemonics.is_visible)
            self.assertTrue(win.has_css_class("aero7-show-mnemonics"))
            self.assertEqual(lbl_file.get_markup(), "<u>F</u>ile")
            self.assertEqual(lbl_opt.get_markup(), "选项(<u>O</u>)")
            self.assertEqual(lbl_view.get_markup(), "查看(<u>V</u>)")

            # Hide mnemonics -> back to crisp plain text
            win.uistate_mnemonics.hide_mnemonics()
            self.assertFalse(win.uistate_mnemonics.is_visible)
            self.assertFalse(win.has_css_class("aero7-show-mnemonics"))
            self.assertEqual(lbl_file.get_text(), "File")
            self.assertIsNone(lbl_file.get_markup())

            # Win32MenuPopover: show_accels=False (mouse) vs True (keyboard)
            pop_mouse = aw.Win32MenuPopover(b_file, show_accels=False)
            pop_mouse.add_item("_Open", lambda: None)
            self.assertEqual(pop_mouse._menu_entries[0]["label_widget"].get_text(), "Open")
            self.assertIsNone(pop_mouse._menu_entries[0]["label_widget"].get_markup())

            pop_kbd = aw.Win32MenuPopover(b_file, show_accels=True)
            pop_kbd.add_item("_Open", lambda: None)
            self.assertEqual(pop_kbd._menu_entries[0]["label_widget"].get_markup(), "<u>O</u>pen")

            # Live toggle via set_show_accels
            pop_mouse.set_show_accels(True)
            self.assertEqual(pop_mouse._menu_entries[0]["label_widget"].get_markup(), "<u>O</u>pen")
            pop_mouse.set_show_accels(False)
            self.assertIsNone(pop_mouse._menu_entries[0]["label_widget"].get_markup())

            # Win32MenuBarController integrates with window.uistate_mnemonics & supports factory=
            menubar = Gtk.Box()
            mb = ctrl.Win32MenuBarController(menubar=menubar, window=win)
            created_pops: list[Any] = []

            def _factory(btn: Any) -> Any:
                p = aw.Win32MenuPopover(btn, show_accels=False)
                p.add_item("_Run new task", lambda: None)
                created_pops.append(p)
                return p

            mb.register(b_file, factory=_factory, underline_text="_File")
            mb.register(b_opt, factory=_factory, underline_text="选项(&O)")

            # Mouse open (focus_first=False, mnemonics hidden) -> popover hides accels
            mb.open_index(0, focus_first=False)
            self.assertFalse(created_pops[-1].show_accels)
            mb.close_all()

            # Keyboard open (focus_first=True) -> popover reveals accels
            mb.activate_menubar_focus()
            self.assertTrue(win.uistate_mnemonics.is_visible)
            mb.open_index(1, focus_first=True)
            self.assertTrue(created_pops[-1].show_accels)
            self.assertEqual(created_pops[-1]._menu_entries[0]["label_widget"].get_markup(), "<u>R</u>un new task")

            aw.teardown_dynamic_glass_sync()

        _with_stateful_stubs(
            _run,
            extra_paths=(COMMON_DIR,),
            ephemeral=("aero7_dwm_bridge", "aero7_window", "aero7_controls", "aero7_dialogs", "aero7_file_dialog"),
        )

    def test_taskmgr_menubar_and_css_wired_to_uistate_mnemonics(self) -> None:
        chrome_css = (COMMON_DIR / "aero7_chrome.css").read_text(encoding="utf-8")
        tm_css = (TASKMGR_DIR / "taskmgr.css").read_text(encoding="utf-8")
        tm_src = (TASKMGR_DIR / "aero7_taskmgr.py").read_text(encoding="utf-8")
        self.assertIn(".aero7-show-mnemonics button.win10-menu-btn:focus-visible", chrome_css)
        self.assertIn("aero7-show-mnemonics button.win10-menu-btn:focus-visible", tm_css)
        self.assertIn("uistate_mnemonics", tm_src)
        self.assertIn("register_button", tm_src)


# ---------------------------------------------------------------------------
# Mechanism 4: HTSYSMENU Double-Click Close + Control Panel Titlebar Gesture
# ---------------------------------------------------------------------------

class TestMech4HtsysmenuDoubleClickAndCpTitlebar(unittest.TestCase):
    def test_htsysmenu_400ms_double_click_closes_even_with_open_popover(self) -> None:
        def _run(_stubs: dict[str, Any], _records: dict[str, Any]) -> None:
            aw = _load_module("aero7_window", COMMON_DIR / "aero7_window.py")

            clock = [100.0]
            win = aw.Aero7AppWindow(None, "Notepad", "accessories-text-editor")
            win._monotonic_fn = lambda: clock[0]
            win.title_icon._bounds = (10.0, 8.0, 20.0, 20.0)

            fake_gest = types.SimpleNamespace(get_current_button=lambda: 1, set_state=lambda _s: None)

            # Click #1 opens System Menu & records timestamp
            win._on_title_icon_pressed(fake_gest, 1, 12.0, 12.0)
            self.assertIsNotNone(win._system_menu_popover)
            self.assertFalse(win._closed)
            self.assertEqual(win._sysmenu_icon_press_monotonic, 100.0)

            # Click #2 > 400ms later (at 100.55s) only closes System Menu, NOT the window
            clock[0] = 100.55
            win._on_title_icon_pressed(fake_gest, 1, 12.0, 12.0)
            self.assertIsNone(win._system_menu_popover)
            self.assertFalse(win._closed)

            # Click #1 again at 101.0s, then Click #2 within 250ms (as n_press=1 reset by modal popover!)
            clock[0] = 101.0
            win._on_title_icon_pressed(fake_gest, 1, 12.0, 12.0)
            self.assertIsNotNone(win._system_menu_popover)
            clock[0] = 101.25
            win._on_title_icon_pressed(fake_gest, 1, 12.0, 12.0)
            self.assertTrue(win._closed, "2nd press on title_icon within 400ms must close window")
            self.assertIsNone(win._system_menu_popover)

            # Test window CAPTURE guard when popover is open & click hits icon rect vs outside icon rect
            win2 = aw.Aero7DialogWindow(None, "Properties", "dialog-information")
            win2._monotonic_fn = lambda: clock[0]
            win2.title_icon._bounds = (10.0, 8.0, 20.0, 20.0)
            clock[0] = 200.0
            win2._on_title_icon_pressed(fake_gest, 1, 15.0, 15.0)
            self.assertIsNotNone(win2._system_menu_popover)

            # Click OUTSIDE icon rect within 200ms does NOT close window
            clock[0] = 200.15
            win2._on_window_sysmenu_dblclick_press(fake_gest, 1, 180.0, 180.0)
            self.assertFalse(win2._closed)

            # Click INSIDE icon rect within 250ms dismisses menu and closes dialog
            clock[0] = 200.25
            win2._on_window_sysmenu_dblclick_press(fake_gest, 1, 15.0, 15.0)
            self.assertTrue(win2._closed)
            self.assertIsNone(win2._system_menu_popover)

            aw.teardown_dynamic_glass_sync()

        _with_stateful_stubs(
            _run,
            extra_paths=(COMMON_DIR,),
            ephemeral=("aero7_dwm_bridge", "aero7_window", "aero7_controls", "aero7_dialogs", "aero7_file_dialog"),
        )

    def test_control_panel_attaches_titlebar_system_menu_gesture(self) -> None:
        cp_src = (CP_DIR / "aero7_control_panel.py").read_text(encoding="utf-8")
        self.assertIn("self.attach_titlebar_system_menu_gesture(self.titlebar_handle)", cp_src)


# ---------------------------------------------------------------------------
# Mechanism 5: Aero7FileDialog Full Win7 IFileDialog Parity
# ---------------------------------------------------------------------------

class TestMech5FileDialogFullWin7Parity(unittest.TestCase):
    def test_file_dialog_mru_siblings_views_organize_crumbs_and_editable_combo(self) -> None:
        def _run(stubs: dict[str, Any], _records: dict[str, Any]) -> None:
            Gtk = stubs["gi.repository"].Gtk
            aw = _load_module("aero7_window", COMMON_DIR / "aero7_window.py")
            ctrl = _load_module("aero7_controls", COMMON_DIR / "aero7_controls.py")
            _load_module("aero7_dialogs", COMMON_DIR / "aero7_dialogs.py")
            fd = _load_module("aero7_file_dialog", COMMON_DIR / "aero7_file_dialog.py")

            # Strict 5-language parity on expanded FILE_DIALOG_STRINGS
            _assert_5lang_table(self, fd.FILE_DIALOG_STRINGS, "FILE_DIALOG_STRINGS")
            for k in (
                "fd.cmd.organize", "fd.cmd.views", "fd.org.cut", "fd.org.copy", "fd.org.paste",
                "fd.org.delete", "fd.org.rename", "fd.org.select_all", "fd.org.folder_options",
                "fd.view.details", "fd.view.list", "fd.view.medium", "fd.view.large",
            ):
                self.assertIn(k, fd.FILE_DIALOG_STRINGS["en"])

            # Pure MRU persistence & sibling subfolder & collision-safe paste helpers
            with tempfile.TemporaryDirectory(prefix="aero7_mech5_") as td:
                root = Path(td)
                sub_a = root / "Alpha"
                sub_b = root / "Beta"
                sub_hid = root / ".hidden"
                sub_a.mkdir()
                sub_b.mkdir()
                sub_hid.mkdir()
                (root / "report.txt").write_text("hello", encoding="utf-8")
                (root / "readme.md").write_text("docs", encoding="utf-8")

                mru_file = root / "mru.json"
                self.assertEqual(fd.load_file_dialog_mru(mru_file), [])
                fd.record_file_dialog_mru("first.txt", mru_file)
                fd.record_file_dialog_mru("second.txt", mru_file)
                fd.record_file_dialog_mru("first.txt", mru_file)
                self.assertEqual(fd.load_file_dialog_mru(mru_file), ["first.txt", "second.txt"])

                subs_vis = [p.name for p in fd.list_sibling_subfolders(root, show_hidden=False)]
                self.assertEqual(subs_vis, ["Alpha", "Beta"])
                subs_all = [p.name for p in fd.list_sibling_subfolders(root, show_hidden=True)]
                self.assertEqual(subs_all, [".hidden", "Alpha", "Beta"])

                self.assertEqual(fd.next_unique_paste_path(root, "report.txt").name, "report (2).txt")

                # Instantiate Aero7FileDialog on temp directory
                dlg = fd.Aero7FileDialog(None, mode="open", initial_dir=root)
                dlg._mru_path = mru_file

                # 1) Editable Win32ComboBox filename entry + completions + backwards-compat accessors
                self.assertIsInstance(dlg.filename_entry, ctrl.Win32ComboBox)
                self.assertTrue(dlg.filename_entry.is_editable)
                completions = dlg.filename_entry.get_completions()
                self.assertIn("report.txt", completions)
                self.assertIn("readme.md", completions)
                dlg.set_text("report.txt")
                self.assertEqual(dlg.get_text(), "report.txt")
                self.assertEqual(dlg.filename_entry.get_text(), "report.txt")

                # 2) Command bar Organize ▾ + Views split button + Gtk.Stack view switching
                self.assertIsNotNone(dlg.btn_organize)
                self.assertIsInstance(dlg.btn_views, ctrl.Win32SplitButton)
                self.assertIsInstance(dlg.view_stack, Gtk.Stack)
                self.assertEqual(dlg.get_view_mode(), "details")
                self.assertEqual(dlg.view_stack.get_visible_child_name(), "details")

                for mode in ("list", "medium", "large"):
                    dlg.set_view_mode(mode)
                    self.assertEqual(dlg.get_view_mode(), mode)
                    self.assertEqual(dlg.view_stack.get_visible_child_name(), "icons")
                    self.assertGreater(len(dlg._flow_entry_map), 0)

                dlg.set_view_mode("details")
                self.assertEqual(dlg.view_stack.get_visible_child_name(), "details")

                # Organize menu builds all 7 items
                dlg._show_organize_menu(dlg.btn_organize)
                self.assertIsNotNone(dlg._organize_popover)
                self.assertEqual(len(dlg._organize_popover._menu_entries), 7)

                # 3) Clickable breadcrumb chevron buttons (zero static Gtk.Label '▸')
                chevrons = [
                    ch for ch in dlg.crumb_box._children
                    if isinstance(ch, Gtk.Button) and ch.has_css_class("aero7-filedlg-crumb-chevron")
                ]
                static_seps = [
                    ch for ch in dlg.crumb_box._children
                    if isinstance(ch, Gtk.Label) and ch.get_text() == "▸"
                ]
                self.assertGreater(len(chevrons), 0, "Expected clickable breadcrumb chevron buttons")
                self.assertEqual(len(static_seps), 0, "Static breadcrumb '▸' labels must be replaced by buttons")

                # Clicking chevron opens Win32MenuPopover listing sibling subfolders
                dlg._show_breadcrumb_siblings_menu(chevrons[-1], root, sub_a)
                self.assertIsNotNone(dlg._crumb_popover)
                crumb_labels = [e["plain_text"] for e in dlg._crumb_popover._menu_entries]
                self.assertEqual(crumb_labels, ["Alpha", "Beta"])

            # Zero inline CssProvider in aero7_file_dialog.py
            fd_src = (COMMON_DIR / "aero7_file_dialog.py").read_text(encoding="utf-8")
            self.assertNotIn("CssProvider", fd_src)

            aw.teardown_dynamic_glass_sync()

        _with_stateful_stubs(
            _run,
            extra_paths=(COMMON_DIR,),
            ephemeral=(
                "aero7_dwm_bridge", "aero7_window", "aero7_controls",
                "aero7_dialogs", "aero7_file_dialog", "aero7_nav_bar",
            ),
        )


# ---------------------------------------------------------------------------
# Mechanism 6: Control Panel TASK_SEARCH_CATALOG + TravelLog Back History
# ---------------------------------------------------------------------------

class TestMech6ControlPanelTaskSearchAndTravelLog(unittest.TestCase):
    def test_task_search_catalog_coverage_precision_and_5lang_parity(self) -> None:
        def _run(_stubs: dict[str, Any], _records: dict[str, Any]) -> None:
            aw = _load_module("common.aero7_window", COMMON_DIR / "aero7_window.py")
            pkg_common = types.ModuleType("common")
            pkg_common.__path__ = [str(COMMON_DIR)]  # type: ignore[attr-defined]
            pkg_common.aero7_window = aw  # type: ignore[attr-defined]
            sys.modules["common"] = pkg_common

            cp_pkg = _load_module("controlpanel", CP_DIR / "__init__.py")
            cp_pkg.__path__ = [str(CP_DIR)]  # type: ignore[attr-defined]
            cp_i18n = _load_module("controlpanel.cp_i18n", CP_DIR / "cp_i18n.py")
            home_mod = _load_module("controlpanel.pages.home_pages", CP_DIR / "pages" / "home_pages.py")

            # Strict 5-language parity on TASK_SEARCH_STRINGS & merged ALL_STRINGS
            _assert_5lang_table(self, cp_i18n.TASK_SEARCH_STRINGS, "cp_i18n.TASK_SEARCH_STRINGS")
            _assert_5lang_table(self, cp_i18n.ALL_STRINGS, "cp_i18n.ALL_STRINGS")

            catalog = home_mod.TASK_SEARCH_CATALOG
            self.assertGreaterEqual(len(catalog), 35, "TASK_SEARCH_CATALOG must have >= 35 granular task verbs")

            # Must span all 8 categories
            cats = {entry["category_id"] for entry in catalog}
            self.assertEqual(
                cats,
                {
                    "cat_system", "cat_network", "cat_hardware", "cat_programs",
                    "cat_users", "cat_appearance", "cat_clock", "cat_ease",
                },
            )

            # ADR-0001 lock: ZERO screensaver entries
            for entry in catalog:
                blob = " ".join(entry["labels"].values()) + " " + entry["synonyms"]
                self.assertNotIn("screensaver", blob.lower())
                self.assertNotIn("screen saver", blob.lower())

            # Every required Win7 keyword must yield matching task verbs
            required_keywords = (
                "sleep", "power", "firewall", "defender", "cursor", "mouse", "pointer",
                "resolution", "dpi", "font", "wallpaper", "theme", "color", "sound",
                "volume", "keyboard", "language", "region", "date", "time", "network",
                "wifi", "vpn", "proxy", "user", "account", "password", "uac", "system",
                "device", "program", "uninstall", "default", "folder", "taskbar",
                "start menu", "backup", "update",
            )
            for kw in required_keywords:
                groups = home_mod.search_control_panel_tasks(kw, lang="en")
                self.assertGreater(len(groups), 0, f"Keyword {kw!r} returned zero search results")

            # Precision: searching "sleep" returns ONLY sleep task under Power Options (NO unrelated siblings!)
            sleep_groups = home_mod.search_control_panel_tasks("sleep", lang="en")
            sleep_task_ids = [t["id"] for g in sleep_groups for t in g["tasks"]]
            self.assertEqual(sleep_task_ids, ["power_sleep"])

            # Precision: searching "wallpaper" returns ONLY wallpaper task (NO fonts / folder options!)
            wp_groups = home_mod.search_control_panel_tasks("wallpaper", lang="en")
            wp_task_ids = [t["id"] for g in wp_groups for t in g["tasks"]]
            self.assertEqual(wp_task_ids, ["app_wallpaper"])

            # Localized search across CJK languages
            for lg, q, expected_id in (
                ("zh-CN", "睡眠", "power_sleep"),
                ("zh-TW", "防火牆", "firewall_status"),
                ("ja", "フォント", "app_fonts"),
                ("ko", "작업 표시줄", "app_taskbar"),
            ):
                res = home_mod.search_control_panel_tasks(q, lang=lg)
                ids = [t["id"] for g in res for t in g["tasks"]]
                self.assertIn(expected_id, ids, f"Localized query ({lg}, {q!r}) missed {expected_id}")

            # Verify home_pages.py never dumps unrelated sibling tasks via `else cat["tasks"]`
            home_src = (CP_DIR / "pages" / "home_pages.py").read_text(encoding="utf-8")
            self.assertNotIn('else cat["tasks"]', home_src)

            aw.teardown_dynamic_glass_sync()

        _with_stateful_stubs(
            _run,
            extra_paths=(SRC_DIR / "apps", CP_DIR, COMMON_DIR),
            ephemeral=(
                "common", "common.aero7_window", "common.aero7_controls", "common.aero7_dialogs",
                "common.aero7_file_dialog", "aero7_dwm_bridge", "aero7_window",
                "controlpanel", "controlpanel.cp_i18n", "controlpanel.pages.home_pages",
                "controlpanel.backend.system_backend",
            ),
        )

    def test_travellog_back_returns_to_origin_subpage_after_search(self) -> None:
        def _run(_stubs: dict[str, Any], _records: dict[str, Any]) -> None:
            aw = _load_module("common.aero7_window", COMMON_DIR / "aero7_window.py")
            pkg_common = types.ModuleType("common")
            pkg_common.__path__ = [str(COMMON_DIR)]  # type: ignore[attr-defined]
            pkg_common.aero7_window = aw  # type: ignore[attr-defined]
            sys.modules["common"] = pkg_common

            cp_pkg = _load_module("controlpanel", CP_DIR / "__init__.py")
            cp_pkg.__path__ = [str(CP_DIR)]  # type: ignore[attr-defined]
            cp_main = _load_module("aero7_control_panel", CP_DIR / "aero7_control_panel.py")

            # Construct lightweight TravelLog harness bound directly to real ControlPanelWindow methods
            win = object.__new__(cp_main.Aero7ControlPanelWindow)
            win.current_page = "home"
            win.view_mode = "category"
            win.search_query = ""
            win.history = [("home", "category"), ("display", "category")]
            win._history_queries = ["", ""]
            win.history_idx = 1
            win.current_page = "display"
            win._syncing = False
            win._wc_sync_fn = None
            win._change_picture_return_page = "home"
            win._built_pages = set()
            win._page_containers = {}
            win.search_entry = _stubs["gi.repository"].Gtk.Entry()
            win.page_stack = _stubs["gi.repository"].Gtk.Stack()
            win.addr_icon = _stubs["gi.repository"].Gtk.Image()
            win.btn_back = _stubs["gi.repository"].Gtk.Button()
            win.btn_forward = _stubs["gi.repository"].Gtk.Button()
            win.btn_history = _stubs["gi.repository"].Gtk.Button()
            win.btn_addr_drop = _stubs["gi.repository"].Gtk.Button()
            win.btn_refresh = _stubs["gi.repository"].Gtk.Button()
            win.btn_search_icon = _stubs["gi.repository"].Gtk.Button()
            win.i18n = aw.BaseI18n({"en": {k: k for k in ("nav.back", "nav.forward", "nav.recent", "nav.addr_history", "nav.refresh", "search.placeholder", "search.placeholder_programs", "search.clear", "app.title", "app.display")}})

            nav_log: list[tuple[str, str, str]] = []
            win._rebuild_breadcrumbs = lambda: None
            win._render_home_content = lambda: None
            win._ensure_clock_timer = lambda _on: None
            win._update_search_chrome = lambda: None
            orig_rebuild_display = cp_main.rebuild_display_page
            cp_main.rebuild_display_page = lambda w: nav_log.append(("display", w.view_mode, w.search_query))
            win.set_title = lambda _t: None
            win._page_title = lambda p: p
            win._page_icon = lambda _p: "preferences-system"

            try:
                # User starts searching "sleep" while on sub-page "display"
                win.search_entry.set_text("s")
                win._on_search_changed(win.search_entry)
                win.search_entry.set_text("sleep")
                win._on_search_changed(win.search_entry)

                self.assertEqual(win.current_page, "home")
                self.assertEqual(win.search_query, "sleep")
                self.assertEqual(win.history_idx, 2)
                self.assertEqual(win.history[1], ("display", "category"))
                self.assertEqual(win._history_queries[2], "sleep")
                self.assertTrue(win.btn_back.get_sensitive())

                # Clicking Back returns cleanly to origin page "display" with cleared search
                win.go_back()
                self.assertEqual(win.current_page, "display")
                self.assertEqual(win.search_query, "")
                self.assertEqual(win.search_entry.get_text(), "")
                self.assertEqual(win.history_idx, 1)
                self.assertEqual(nav_log[-1], ("display", "category", ""))

                # Clicking Forward restores the "sleep" search results
                win.go_forward()
                self.assertEqual(win.current_page, "home")
                self.assertEqual(win.search_query, "sleep")
                self.assertEqual(win.search_entry.get_text(), "sleep")
                self.assertEqual(win.history_idx, 2)
            finally:
                cp_main.rebuild_display_page = orig_rebuild_display

            aw.teardown_dynamic_glass_sync()

        _with_stateful_stubs(
            _run,
            extra_paths=(SRC_DIR / "apps", CP_DIR, COMMON_DIR),
            ephemeral=(
                "common", "common.aero7_window", "common.aero7_nav_bar", "common.aero7_controls",
                "common.aero7_dialogs", "common.aero7_file_dialog", "aero7_dwm_bridge", "aero7_window",
                "controlpanel", "controlpanel.cp_i18n", "controlpanel.pages.home_pages",
                "controlpanel.backend.system_backend", "controlpanel.backend.personalize_backend",
                "controlpanel.backend.hardware_backend", "aero7_control_panel",
            ),
        )


# ---------------------------------------------------------------------------
# Mechanism 7: Task Manager Win10Table 800ms Incremental Type-Ahead Row Jump
# ---------------------------------------------------------------------------

class TestMech7Win10TableTypeAheadAndAdr0001(unittest.TestCase):
    def test_win10_table_800ms_incremental_typeahead_and_single_char_cycling(self) -> None:
        def _run(stubs: dict[str, Any], _records: dict[str, Any]) -> None:
            Gdk = stubs["gi.repository"].Gdk
            wt = _load_module("win10_table", TASKMGR_DIR / "win10_table.py")

            cols = [
                wt.ColumnDef("name", "Name", width=220),
                wt.ColumnDef("cpu", "CPU", width=80, align="right", is_heatmap=True),
            ]
            tbl = wt.Win10Table(cols)
            clock = [50.0]
            tbl._monotonic_fn = lambda: clock[0]

            rows = [
                wt.TableRow("sec_apps", kind="section", cells={"name": "Apps (3)"}),
                wt.TableRow("r_bash", kind="row", cells={"name": "bash"}),
                wt.TableRow("r_chrome", kind="row", cells={"name": "chrome"}),
                wt.TableRow("r_code", kind="row", cells={"name": "code"}),
                wt.TableRow("sec_bg", kind="section", cells={"name": "Background processes (3)"}),
                wt.TableRow("r_cupsd", kind="row", cells={"name": "cupsd"}),
                wt.TableRow("r_firefox", kind="row", cells={"name": "firefox"}),
                wt.TableRow("r_firewalld", kind="row", cells={"name": "firewalld"}),
            ]
            tbl.set_rows(rows)

            scrolled_calls: list[tuple[str | None, bool]] = []
            orig_select = tbl.select_row_id

            def _tracked_select(row_id: str | None, scroll_into_view: bool = False) -> None:
                scrolled_calls.append((row_id, scroll_into_view))
                orig_select(row_id, scroll_into_view=scroll_into_view)

            tbl.select_row_id = _tracked_select  # type: ignore[method-assign]

            # 1) Typing 'a' must NOT select section header "Apps (3)"
            handled_a = tbl._on_body_key(None, ord("a"), 0, 0)
            self.assertFalse(handled_a)
            self.assertIsNone(tbl.selected_id)

            # 2) Incremental multi-char prefix within 800ms: f -> i -> r -> e -> w narrows firefox -> firewalld
            for ch, expected in (
                ("f", "r_firefox"),
                ("i", "r_firefox"),
                ("r", "r_firefox"),
                ("e", "r_firefox"),
                ("w", "r_firewalld"),
            ):
                clock[0] += 0.12
                self.assertTrue(tbl._on_body_key(None, ord(ch), 0, 0))
                self.assertEqual(tbl.selected_id, expected)
            self.assertTrue(scrolled_calls[-1][1], "Type-ahead must pass scroll_into_view=True")

            # 3) After >800ms timeout, buffer resets; repeated single char 'c' cycles chrome -> code -> cupsd -> chrome
            clock[0] += 0.90
            self.assertTrue(tbl._on_body_key(None, ord("c"), 0, 0))
            self.assertEqual(tbl.selected_id, "r_chrome")

            clock[0] += 0.20
            self.assertTrue(tbl._on_body_key(None, ord("c"), 0, 0))
            self.assertEqual(tbl.selected_id, "r_code")

            clock[0] += 0.20
            self.assertTrue(tbl._on_body_key(None, ord("c"), 0, 0))
            self.assertEqual(tbl.selected_id, "r_cupsd")

            clock[0] += 0.20
            self.assertTrue(tbl._on_body_key(None, ord("c"), 0, 0))
            self.assertEqual(tbl.selected_id, "r_chrome")

            # 4) After >800ms timeout, typing 'b' jumps to bash (skipping "Background processes" section header!)
            clock[0] += 0.85
            self.assertTrue(tbl._on_body_key(None, ord("b"), 0, 0))
            self.assertEqual(tbl.selected_id, "r_bash")

            # 5) Ctrl+F must NOT be consumed by type-ahead
            self.assertFalse(tbl._on_body_key(None, ord("f"), 0, Gdk.ModifierType.CONTROL_MASK))

        _with_stateful_stubs(
            _run,
            extra_paths=(TASKMGR_DIR, COMMON_DIR),
            ephemeral=("win10_table",),
        )

    def test_adr0001_taskmgr_win10_6tab_lock_and_unix_lf_hygiene(self) -> None:
        # ADR-0001 L2 permanent lock intact (VALID_TABS imported from prefs into aero7_taskmgr)
        prefs_mod = _load_module("taskmgr_prefs_check", TASKMGR_DIR / "prefs.py")
        self.assertEqual(
            prefs_mod.VALID_TABS,
            ("processes", "performance", "startup", "users", "details", "services"),
        )
        tm_src = (TASKMGR_DIR / "aero7_taskmgr.py").read_text(encoding="utf-8")
        self.assertIn("VALID_TABS", tm_src)

        # Pure Unix LF across all touched Track 4 files & this test file
        touched = (
            COMMON_DIR / "aero7_dwm_bridge.py",
            COMMON_DIR / "aero7_window.py",
            COMMON_DIR / "aero7_controls.py",
            COMMON_DIR / "aero7_dialogs.py",
            COMMON_DIR / "aero7_file_dialog.py",
            COMMON_DIR / "aero7_chrome.css",
            CP_DIR / "aero7_control_panel.py",
            CP_DIR / "cp_i18n.py",
            CP_DIR / "pages" / "home_pages.py",
            TASKMGR_DIR / "aero7_taskmgr.py",
            TASKMGR_DIR / "taskmgr.css",
            TASKMGR_DIR / "win10_table.py",
            Path(__file__).resolve(),
        )
        for p in touched:
            self.assertNotIn(b"\r\n", p.read_bytes(), f"{p.relative_to(REPO_ROOT)} must use pure Unix LF")


if __name__ == "__main__":
    unittest.main()
