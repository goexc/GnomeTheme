#!/usr/bin/env python3
"""
Aero7 Glass Suite — Native Wayland `aero_dwm_v1` Client Protocol Bridge (ADR-0004 L14)

Zero third-party pip dependencies (ADR-0001 L4): uses strictly Python 3 stdlib (`ctypes`)
and system Wayland/GTK4 libraries (`libwayland-client.so.0`, `libgtk-4.so.1`,
`libgobject-2.0.so.0`) when running inside an `aero7-dwm` Wayland session.

SPI-First Architecture:
  - `WaylandDwmBackend`: semantic backend interface for `aero_dwm_v1` operations
  - `CtypesWaylandDwmBackend`: real Linux Wayland + GDK4 `ctypes` client implementation
    matching `aero7-dwm/protocols/aero_dwm_v1.xml` v1 wire ABI
  - `MockDwmBackend`: deterministic headless backend for unit testing on Windows & Linux
  - `AeroDwmBridge` / `AeroDwmSurfaceHandle` / `AeroDwmWindowController`: safe lifecycle,
    maximized margin folding, `colorization_changed` ARGB -> `#RRGGBB` + opacity dispatch
    via `GLib.idle_add`, and 100% silent no-op fallback on GNOME 49 / X11 / Windows.
"""

from __future__ import annotations

import ctypes
import ctypes.util
import sys
import weakref
from abc import ABC, abstractmethod
from dataclasses import dataclass
from typing import Any, Callable

# ---------------------------------------------------------------------------
# Protocol Constants & Wire Specifications (1:1 aero7-dwm/protocols/aero_dwm_v1.xml)
# ---------------------------------------------------------------------------

PROTOCOL_NAME = "aero_dwm_v1"

MANAGER_INTERFACE_NAME = "aero_dwm_manager_v1"
MANAGER_INTERFACE_VERSION = 2

SURFACE_INTERFACE_NAME = "aero_dwm_surface_v1"
SURFACE_INTERFACE_VERSION = 2

# Wayland core opcodes & marshal flags
WL_DISPLAY_GET_REGISTRY = 1
WL_REGISTRY_BIND = 0
WL_MARSHAL_FLAG_DESTROY = 1 << 0

# aero_dwm_manager_v1 request opcodes
OP_MANAGER_DESTROY = 0
OP_MANAGER_GET_SURFACE_DWM = 1

# aero_dwm_surface_v1 request opcodes & event opcodes (v1 + backward-compatible v2)
OP_SURFACE_DESTROY = 0
OP_SURFACE_EXTEND_FRAME_INTO_CLIENT_AREA = 1
OP_SURFACE_SET_BLUR_BEHIND = 2
OP_SURFACE_SET_WINDOW_FLAGS = 3
OP_SURFACE_SET_CAPTION_BUTTON_MASK = 4
OP_SURFACE_SET_WINDOW_ICON = 5
OP_SURFACE_SET_TASKBAR_PROGRESS = 6
OP_SURFACE_SET_OVERLAY_ICON = 7
OP_SURFACE_FLASH_WINDOW = 8
OP_SURFACE_SET_THUMBNAIL_CLIP = 9
EVT_SURFACE_COLORIZATION_CHANGED = 0

# Exact interface message tables (verified against protocols/aero_dwm_v1.xml in tests)
MANAGER_REQUEST_SPECS: tuple[tuple[str, str], ...] = (
    ("destroy", ""),
    ("get_surface_dwm", "no"),
)
MANAGER_EVENT_SPECS: tuple[tuple[str, str], ...] = ()

SURFACE_REQUEST_SPECS: tuple[tuple[str, str], ...] = (
    ("destroy", ""),
    ("extend_frame_into_client_area", "iiii"),
    ("set_blur_behind", "u?o"),
    ("set_window_flags", "ui"),
    ("set_caption_button_mask", "u"),
    ("set_window_icon", "s"),
    ("set_taskbar_progress", "uu"),
    ("set_overlay_icon", "su"),
    ("flash_window", "uu"),
    ("set_thumbnail_clip", "iiii"),
)
SURFACE_EVENT_SPECS: tuple[tuple[str, str], ...] = (
    ("colorization_changed", "uuu"),
)

# Window flag bitmasks for aero_dwm_surface_v1.set_window_flags
DWM_FLAG_NONE = 0
DWM_FLAG_ALWAYS_ON_TOP = 1 << 0  # bit 0
DWM_FLAG_SKIP_TASKBAR = 1 << 1   # bit 1
DWM_FLAG_DISABLE_PEEK = 1 << 2   # bit 2

# Caption button bitmasks for aero_dwm_surface_v1.set_caption_button_mask (v2 — DWM2-10)
DWM_CAPTION_MIN = 1 << 0
DWM_CAPTION_MAX = 1 << 1
DWM_CAPTION_CLOSE = 1 << 2
DWM_CAPTION_HELP = 1 << 3
DWM_CAPTION_ALL = DWM_CAPTION_MIN | DWM_CAPTION_MAX | DWM_CAPTION_CLOSE

# Taskbar progress states for aero_dwm_surface_v1.set_taskbar_progress (v2 — TB2-19)
DWM_PROGRESS_NONE = 0
DWM_PROGRESS_NORMAL = 1
DWM_PROGRESS_PAUSED = 2
DWM_PROGRESS_ERROR = 3
DWM_PROGRESS_INDETERMINATE = 4

# Canonical ADR-0003 Win7 125% @ 1.0x logical glass frame margins (left, right, top, bottom)
DEFAULT_DWM_MARGINS: tuple[int, int, int, int] = (9, 9, 36, 9)
EXTENDED_NAV_DWM_MARGINS: tuple[int, int, int, int] = (9, 9, 75, 9)
SHEET_OF_GLASS_MARGINS: tuple[int, int, int, int] = (-1, -1, -1, -1)
DEFAULT_DWM_CORNER_RADIUS: int = 8

DWM_NATIVE_GLASS_CSS_CLASS = "aero7-dwm-native-glass"
DWM_OPAQUE_GLASS_CSS_CLASS = "aero7-opaque-glass"

TASKBAR_PROGRESS_STATE_TO_WIRE: dict[str, int] = {
    "none": DWM_PROGRESS_NONE,
    "normal": DWM_PROGRESS_NORMAL,
    "paused": DWM_PROGRESS_PAUSED,
    "error": DWM_PROGRESS_ERROR,
    "indeterminate": DWM_PROGRESS_INDETERMINATE,
}
TASKBAR_PROGRESS_WIRE_TO_STATE: dict[int, str] = {
    v: k for k, v in TASKBAR_PROGRESS_STATE_TO_WIRE.items()
}


def normalize_taskbar_progress(
    state: str | int,
    fraction: float = 0.0,
) -> tuple[str, int, int]:
    """
    Normalize a taskbar progress state (`none|normal|paused|error|indeterminate` or wire int)
    and `[0.0, 1.0]` fraction into `(canonical_state, wire_state, value_permille)`.
    """
    if isinstance(state, int) and not isinstance(state, bool):
        wire_state = state if state in TASKBAR_PROGRESS_WIRE_TO_STATE else DWM_PROGRESS_NONE
        canonical = TASKBAR_PROGRESS_WIRE_TO_STATE[wire_state]
    else:
        raw = str(state or "none").strip().lower()
        if raw in TASKBAR_PROGRESS_STATE_TO_WIRE:
            canonical = raw
        elif raw == "marquee":
            canonical = "indeterminate"
        else:
            canonical = "none"
        wire_state = TASKBAR_PROGRESS_STATE_TO_WIRE[canonical]
    try:
        frac = float(fraction)
        if frac != frac or frac == float("inf") or frac == float("-inf"):
            frac = 0.0
    except Exception:
        frac = 0.0
    frac = max(0.0, min(1.0, frac))
    permille = 0 if canonical in ("none", "indeterminate") else int(round(frac * 1000.0))
    return (canonical, wire_state, permille)

GLASS_OPACITY_MIN = 0.10
GLASS_OPACITY_MAX = 0.75


# ---------------------------------------------------------------------------
# Colorization & Bitmask Pure Helpers
# ---------------------------------------------------------------------------

@dataclass(frozen=True)
class DwmColorizationState:
    """Decoded `aero_dwm_surface_v1.colorization_changed` payload."""

    argb: int
    opaque_blend: bool
    intensity_pct: int
    tint_hex: str
    alpha: float
    opacity: float
    glass_opacity: float


def parse_argb_colorization(
    argb: int,
    opaque_blend: int | bool = 0,
    intensity_pct: int = 62,
) -> DwmColorizationState:
    """
    Convert a `0xAARRGGBB` DWM colorization uint32 + blend/intensity parameters into
    a normalized `#RRGGBB` hex tint, normalized alpha/opacity, and Aero7 glass opacity.
    """
    val = int(argb) & 0xFFFFFFFF
    a = (val >> 24) & 0xFF
    r = (val >> 16) & 0xFF
    g = (val >> 8) & 0xFF
    b = val & 0xFF

    opaque = bool(opaque_blend)
    pct = max(0, min(100, int(intensity_pct)))
    tint_hex = f"#{r:02X}{g:02X}{b:02X}"
    alpha = round(a / 255.0, 4)
    opacity = 1.0 if opaque else alpha
    if opaque:
        glass_opacity = GLASS_OPACITY_MAX
    else:
        glass_opacity = round(
            GLASS_OPACITY_MIN + (pct / 100.0) * (GLASS_OPACITY_MAX - GLASS_OPACITY_MIN),
            4,
        )
    return DwmColorizationState(
        argb=val,
        opaque_blend=opaque,
        intensity_pct=pct,
        tint_hex=tint_hex,
        alpha=alpha,
        opacity=opacity,
        glass_opacity=glass_opacity,
    )


def build_window_flags(
    *,
    always_on_top: bool = False,
    skip_taskbar: bool = False,
    disable_peek: bool = False,
) -> int:
    """Pack boolean window flags into the `aero_dwm_surface_v1.set_window_flags` bitmask."""
    mask = DWM_FLAG_NONE
    if always_on_top:
        mask |= DWM_FLAG_ALWAYS_ON_TOP
    if skip_taskbar:
        mask |= DWM_FLAG_SKIP_TASKBAR
    if disable_peek:
        mask |= DWM_FLAG_DISABLE_PEEK
    return mask


def update_window_flags(
    current_flags: int,
    *,
    always_on_top: bool | None = None,
    skip_taskbar: bool | None = None,
    disable_peek: bool | None = None,
) -> int:
    """Update individual flag bits in `current_flags` while preserving unspecified bits."""
    mask = int(current_flags) & 0xFFFFFFFF
    if always_on_top is not None:
        if always_on_top:
            mask |= DWM_FLAG_ALWAYS_ON_TOP
        else:
            mask &= ~DWM_FLAG_ALWAYS_ON_TOP
    if skip_taskbar is not None:
        if skip_taskbar:
            mask |= DWM_FLAG_SKIP_TASKBAR
        else:
            mask &= ~DWM_FLAG_SKIP_TASKBAR
    if disable_peek is not None:
        if disable_peek:
            mask |= DWM_FLAG_DISABLE_PEEK
        else:
            mask &= ~DWM_FLAG_DISABLE_PEEK
    return mask


def build_caption_button_mask(
    *,
    minimize: bool = True,
    maximize: bool = True,
    close: bool = True,
    help_button: bool = False,
) -> int:
    """Pack Win7 SSD caption button visibility into `set_caption_button_mask` bitmask (v2)."""
    mask = 0
    if minimize:
        mask |= DWM_CAPTION_MIN
    if maximize:
        mask |= DWM_CAPTION_MAX
    if close:
        mask |= DWM_CAPTION_CLOSE
    if help_button:
        mask |= DWM_CAPTION_HELP
    return mask


def compute_effective_margins(
    base_margins: tuple[int, int, int, int] | None,
    *,
    maximized: bool = False,
) -> tuple[int, int, int, int] | None:
    """
    Resolve effective `extend_frame_into_client_area` margins for normal vs maximized state.
    When maximized, horizontal & bezel-only bottom margins collapse to 0 while preserving the top band
    and tall extended bottom glass bars (e.g. Photo Viewer 56px bottom frosted bar -> `(0, 0, 36, 56)`).
    Sheet-of-glass `(-1, ...)` stays untouched.
    """
    if base_margins is None:
        return None
    left, right, top, bottom = (int(v) for v in base_margins)
    if left < 0 or right < 0 or top < 0 or bottom < 0:
        return (left, right, top, bottom)
    if maximized:
        return (0, 0, top, bottom if bottom > 16 else 0)
    return (left, right, top, bottom)


# ---------------------------------------------------------------------------
# Wayland C-ABI Struct Definitions (wayland-util.h / wayland-client-core.h)
# ---------------------------------------------------------------------------

class _WlInterface(ctypes.Structure):
    pass


_WlInterfacePtr = ctypes.POINTER(_WlInterface)
_WlInterfacePtrPtr = ctypes.POINTER(_WlInterfacePtr)


class _WlMessage(ctypes.Structure):
    _fields_ = [
        ("name", ctypes.c_char_p),
        ("signature", ctypes.c_char_p),
        ("types", _WlInterfacePtrPtr),
    ]


_WlInterface._fields_ = [
    ("name", ctypes.c_char_p),
    ("version", ctypes.c_int),
    ("method_count", ctypes.c_int),
    ("methods", ctypes.POINTER(_WlMessage)),
    ("event_count", ctypes.c_int),
    ("events", ctypes.POINTER(_WlMessage)),
]


class _WlArgument(ctypes.Union):
    _fields_ = [
        ("i", ctypes.c_int32),
        ("u", ctypes.c_uint32),
        ("f", ctypes.c_int32),
        ("s", ctypes.c_char_p),
        ("o", ctypes.c_void_p),
        ("n", ctypes.c_uint32),
        ("a", ctypes.c_void_p),
        ("h", ctypes.c_int32),
    ]


_REGISTRY_GLOBAL_CB = ctypes.CFUNCTYPE(
    None,
    ctypes.c_void_p,
    ctypes.c_void_p,
    ctypes.c_uint32,
    ctypes.c_char_p,
    ctypes.c_uint32,
)
_REGISTRY_GLOBAL_REMOVE_CB = ctypes.CFUNCTYPE(
    None,
    ctypes.c_void_p,
    ctypes.c_void_p,
    ctypes.c_uint32,
)


class _WlRegistryListener(ctypes.Structure):
    _fields_ = [
        ("global_", _REGISTRY_GLOBAL_CB),
        ("global_remove", _REGISTRY_GLOBAL_REMOVE_CB),
    ]


_SURFACE_COLORIZATION_CB = ctypes.CFUNCTYPE(
    None,
    ctypes.c_void_p,
    ctypes.c_void_p,
    ctypes.c_uint32,
    ctypes.c_uint32,
    ctypes.c_uint32,
)


class _AeroDwmSurfaceListener(ctypes.Structure):
    _fields_ = [
        ("colorization_changed", _SURFACE_COLORIZATION_CB),
    ]


# ---------------------------------------------------------------------------
# Safe PyGObject -> C GObject* Extraction
# ---------------------------------------------------------------------------

def _extract_pygobject_c_pointer(obj: Any) -> int | None:
    """
    Safely extract the underlying C `GObject*` pointer from a PyGObject wrapper.

    Primary path: official CPython `PyCapsule_GetPointer` on `obj.__gpointer__`
    (zero struct-offset assumptions).
    Fallback path: `ctypes.c_void_p.from_address(id(obj) + object.__basicsize__)`
    (only if the object is a verified `GObject.Object` instance).
    Caller MUST still validate the pointer via `g_type_check_instance_is_a`.
    """
    if obj is None:
        return None

    cap = getattr(obj, "__gpointer__", None)
    if cap is not None and type(cap).__name__ == "PyCapsule":
        try:
            pyapi = ctypes.pythonapi
            get_name = pyapi.PyCapsule_GetName
            get_name.argtypes = [ctypes.py_object]
            get_name.restype = ctypes.c_char_p
            get_ptr = pyapi.PyCapsule_GetPointer
            get_ptr.argtypes = [ctypes.py_object, ctypes.c_char_p]
            get_ptr.restype = ctypes.c_void_p
            cap_name = get_name(cap)
            ptr = get_ptr(cap, cap_name)
            if ptr and ptr > 0x10000 and (ptr & 0x3) == 0:
                return int(ptr)
        except Exception:
            pass

    # Strict fallback for PyGObject builds where __gpointer__ is absent
    try:
        from gi.repository import GObject  # type: ignore[import-not-found]

        if not isinstance(obj, GObject.Object):
            return None
        ptr = ctypes.c_void_p.from_address(id(obj) + object.__basicsize__).value
        if ptr and ptr > 0x10000 and (ptr & 0x7) == 0:
            return int(ptr)
    except Exception:
        return None
    return None


def _dispatch_on_glib_idle(
    fn: Callable[[], None],
    dispatch_fn: Callable[[Callable[[], None]], None] | None = None,
) -> None:
    """Invoke `fn` via custom dispatcher or `GLib.idle_add`, falling back safely if headless."""
    if dispatch_fn is not None:
        dispatch_fn(fn)
        return
    try:
        from gi.repository import GLib  # type: ignore[import-not-found]

        def _idle_cb() -> bool:
            try:
                fn()
            except Exception:
                pass
            return False

        GLib.idle_add(_idle_cb)
        return
    except Exception:
        pass
    try:
        fn()
    except Exception:
        pass


# ---------------------------------------------------------------------------
# SPI Interface: WaylandDwmBackend
# ---------------------------------------------------------------------------

class WaylandDwmBackend(ABC):
    """Service Provider Interface (SPI) for `aero_dwm_v1` client communication."""

    @abstractmethod
    def probe(self, gdk_display: Any | None = None) -> bool:
        """Probe the active compositor for `aero_dwm_manager_v1` v1. Must never raise."""

    @abstractmethod
    def is_available(self) -> bool:
        """Return True iff `aero_dwm_manager_v1` has been probed and bound."""

    @abstractmethod
    def create_surface(
        self,
        gdk_surface: Any,
        on_colorization: Callable[[DwmColorizationState], None] | None = None,
    ) -> Any | None:
        """Bind `aero_dwm_surface_v1` for `gdk_surface` and return an opaque surface token."""

    @abstractmethod
    def extend_frame_into_client_area(
        self,
        handle_token: Any,
        left: int,
        right: int,
        top: int,
        bottom: int,
    ) -> bool:
        """Send `aero_dwm_surface_v1.extend_frame_into_client_area(l, r, t, b)`."""

    @abstractmethod
    def set_blur_behind(
        self,
        handle_token: Any,
        enable: bool,
        region: Any | None = None,
    ) -> bool:
        """Send `aero_dwm_surface_v1.set_blur_behind(enable, region)`."""

    @abstractmethod
    def set_window_flags(
        self,
        handle_token: Any,
        flags: int,
        corner_radius_px: int = -1,
    ) -> bool:
        """Send `aero_dwm_surface_v1.set_window_flags(flags, corner_radius_px)`."""

    def set_caption_button_mask(self, handle_token: Any, mask: int) -> bool:
        """Send `aero_dwm_surface_v1.set_caption_button_mask(mask)` (v2 optional)."""
        return False

    def set_window_icon(self, handle_token: Any, icon_name: str) -> bool:
        """Send `aero_dwm_surface_v1.set_window_icon(icon_name)` (v2 optional)."""
        return False

    def set_taskbar_progress(self, handle_token: Any, state: int, value_permille: int) -> bool:
        """Send `aero_dwm_surface_v1.set_taskbar_progress(state, value_permille)` (v2 optional)."""
        return False

    def set_overlay_icon(self, handle_token: Any, icon_name: str, badge_count: int = 0) -> bool:
        """Send `aero_dwm_surface_v1.set_overlay_icon(icon_name, badge_count)` (v2 optional)."""
        return False

    def flash_window(self, handle_token: Any, count: int = 3, continuous: bool = False) -> bool:
        """Send `aero_dwm_surface_v1.flash_window(count, continuous)` (v2 optional)."""
        return False

    def set_thumbnail_clip(self, handle_token: Any, x: int, y: int, width: int, height: int) -> bool:
        """Send `aero_dwm_surface_v1.set_thumbnail_clip(x, y, w, h)` (v2 optional)."""
        return False

    @abstractmethod
    def destroy_surface(self, handle_token: Any) -> None:
        """Send `aero_dwm_surface_v1.destroy` and release listener resources."""

    @abstractmethod
    def shutdown(self) -> None:
        """Cleanly destroy all active surfaces and the manager global."""


# ---------------------------------------------------------------------------
# Real Linux Wayland + GDK4 Ctypes Backend
# ---------------------------------------------------------------------------

class CtypesWaylandDwmBackend(WaylandDwmBackend):
    """
    Production `aero_dwm_v1` client using stdlib `ctypes` against system
    `libwayland-client.so.0`, `libgtk-4.so.1`, and `libgobject-2.0.so.0`.

    Silently disables itself (`is_available() == False`) on Windows, macOS, X11,
    missing libraries, or any Wayland compositor that does not advertise
    `aero_dwm_manager_v1` (such as GNOME 49 Mutter).
    """

    def __init__(self) -> None:
        self._libs_attempted: bool = False
        self._libs_loaded: bool = False
        self._libwl: ctypes.CDLL | None = None
        self._libgtk: ctypes.CDLL | None = None
        self._libgobj: ctypes.CDLL | None = None

        self._wayland_display_gtype: int = 0
        self._wayland_surface_gtype: int = 0

        self._wl_registry_iface: _WlInterface | None = None
        self._manager_iface: _WlInterface | None = None
        self._surface_iface: _WlInterface | None = None
        self._keepalive: list[Any] = []

        self._probed_displays: dict[int, bool] = {}
        self._wl_display: int | None = None
        self._manager_proxy: int | None = None
        self._bound_version: int = 1
        self._available: bool = False

        self._next_token: int = 1
        self._surface_proxies: dict[int, int] = {}
        self._surface_listeners: dict[int, tuple[Any, ...]] = {}

    def _load_shared_libraries(self) -> bool:
        if self._libs_attempted:
            return self._libs_loaded
        self._libs_attempted = True

        if not sys.platform.startswith("linux"):
            return False

        try:
            wl_name = "libwayland-client.so.0"
            gtk_name = "libgtk-4.so.1"
            gobj_name = "libgobject-2.0.so.0"

            libwl = self._open_cdll(wl_name, "wayland-client")
            libgtk = self._open_cdll(gtk_name, "gtk-4")
            libgobj = self._open_cdll(gobj_name, "gobject-2.0")
            if libwl is None or libgtk is None or libgobj is None:
                return False

            # Configure exact 64-bit-safe C signatures
            libgobj.g_type_check_instance_is_a.argtypes = [ctypes.c_void_p, ctypes.c_size_t]
            libgobj.g_type_check_instance_is_a.restype = ctypes.c_int

            libgtk.gdk_wayland_display_get_type.argtypes = []
            libgtk.gdk_wayland_display_get_type.restype = ctypes.c_size_t
            libgtk.gdk_wayland_display_get_wl_display.argtypes = [ctypes.c_void_p]
            libgtk.gdk_wayland_display_get_wl_display.restype = ctypes.c_void_p
            libgtk.gdk_display_get_name.argtypes = [ctypes.c_void_p]
            libgtk.gdk_display_get_name.restype = ctypes.c_char_p
            libgtk.gdk_wayland_surface_get_type.argtypes = []
            libgtk.gdk_wayland_surface_get_type.restype = ctypes.c_size_t
            libgtk.gdk_wayland_surface_get_wl_surface.argtypes = [ctypes.c_void_p]
            libgtk.gdk_wayland_surface_get_wl_surface.restype = ctypes.c_void_p

            libwl.wl_display_roundtrip.argtypes = [ctypes.c_void_p]
            libwl.wl_display_roundtrip.restype = ctypes.c_int
            libwl.wl_display_flush.argtypes = [ctypes.c_void_p]
            libwl.wl_display_flush.restype = ctypes.c_int
            libwl.wl_proxy_get_version.argtypes = [ctypes.c_void_p]
            libwl.wl_proxy_get_version.restype = ctypes.c_uint32
            libwl.wl_proxy_add_listener.argtypes = [ctypes.c_void_p, ctypes.c_void_p, ctypes.c_void_p]
            libwl.wl_proxy_add_listener.restype = ctypes.c_int
            libwl.wl_proxy_marshal_array_flags.argtypes = [
                ctypes.c_void_p,
                ctypes.c_uint32,
                _WlInterfacePtr,
                ctypes.c_uint32,
                ctypes.c_uint32,
                ctypes.POINTER(_WlArgument),
            ]
            libwl.wl_proxy_marshal_array_flags.restype = ctypes.c_void_p
            libwl.wl_proxy_destroy.argtypes = [ctypes.c_void_p]
            libwl.wl_proxy_destroy.restype = None

            # Optional isolated queue helpers (Wayland >= 1.11)
            for fn_name, argtypes, restype in (
                ("wl_display_create_queue", [ctypes.c_void_p], ctypes.c_void_p),
                ("wl_event_queue_destroy", [ctypes.c_void_p], None),
                ("wl_display_roundtrip_queue", [ctypes.c_void_p, ctypes.c_void_p], ctypes.c_int),
                ("wl_proxy_create_wrapper", [ctypes.c_void_p], ctypes.c_void_p),
                ("wl_proxy_wrapper_destroy", [ctypes.c_void_p], None),
                ("wl_proxy_set_queue", [ctypes.c_void_p, ctypes.c_void_p], None),
            ):
                fn = getattr(libwl, fn_name, None)
                if fn is not None:
                    fn.argtypes = argtypes
                    fn.restype = restype

            if not self._build_wl_interfaces(libwl):
                return False

            self._libwl = libwl
            self._libgtk = libgtk
            self._libgobj = libgobj
            self._wayland_display_gtype = int(libgtk.gdk_wayland_display_get_type())
            self._wayland_surface_gtype = int(libgtk.gdk_wayland_surface_get_type())
            self._libs_loaded = bool(
                self._wayland_display_gtype and self._wayland_surface_gtype
            )
            return self._libs_loaded
        except Exception:
            return False

    @staticmethod
    def _open_cdll(soname: str, fallback_name: str) -> ctypes.CDLL | None:
        try:
            return ctypes.CDLL(soname)
        except OSError:
            resolved = ctypes.util.find_library(fallback_name)
            if not resolved:
                return None
            try:
                return ctypes.CDLL(resolved)
            except OSError:
                return None

    def _build_wl_interfaces(self, libwl: ctypes.CDLL) -> bool:
        try:
            wl_registry_iface = _WlInterface.in_dll(libwl, "wl_registry_interface")
            wl_surface_iface = _WlInterface.in_dll(libwl, "wl_surface_interface")
            wl_region_iface = _WlInterface.in_dll(libwl, "wl_region_interface")
            if (
                wl_registry_iface.name != b"wl_registry"
                or wl_surface_iface.name != b"wl_surface"
                or wl_region_iface.name != b"wl_region"
            ):
                return False

            manager_iface = _WlInterface()
            surface_iface = _WlInterface()
            null_ptr = _WlInterfacePtr()

            types_0 = (_WlInterfacePtr * 1)(null_ptr)
            types_2_null = (_WlInterfacePtr * 2)(null_ptr, null_ptr)
            types_3_null = (_WlInterfacePtr * 3)(null_ptr, null_ptr, null_ptr)
            types_4_null = (_WlInterfacePtr * 4)(null_ptr, null_ptr, null_ptr, null_ptr)

            mgr_get_surface_types = (_WlInterfacePtr * 2)(
                ctypes.pointer(surface_iface),
                ctypes.pointer(wl_surface_iface),
            )
            surf_blur_types = (_WlInterfacePtr * 2)(
                null_ptr,
                ctypes.pointer(wl_region_iface),
            )

            mgr_methods = (_WlMessage * len(MANAGER_REQUEST_SPECS))(
                _WlMessage(
                    MANAGER_REQUEST_SPECS[0][0].encode("ascii"),
                    MANAGER_REQUEST_SPECS[0][1].encode("ascii"),
                    types_0,
                ),
                _WlMessage(
                    MANAGER_REQUEST_SPECS[1][0].encode("ascii"),
                    MANAGER_REQUEST_SPECS[1][1].encode("ascii"),
                    mgr_get_surface_types,
                ),
            )

            manager_iface.name = MANAGER_INTERFACE_NAME.encode("ascii")
            manager_iface.version = MANAGER_INTERFACE_VERSION
            manager_iface.method_count = len(MANAGER_REQUEST_SPECS)
            manager_iface.methods = mgr_methods
            manager_iface.event_count = len(MANAGER_EVENT_SPECS)
            manager_iface.events = None

            surf_methods = (_WlMessage * len(SURFACE_REQUEST_SPECS))(
                _WlMessage(
                    SURFACE_REQUEST_SPECS[0][0].encode("ascii"),
                    SURFACE_REQUEST_SPECS[0][1].encode("ascii"),
                    types_0,
                ),
                _WlMessage(
                    SURFACE_REQUEST_SPECS[1][0].encode("ascii"),
                    SURFACE_REQUEST_SPECS[1][1].encode("ascii"),
                    types_4_null,
                ),
                _WlMessage(
                    SURFACE_REQUEST_SPECS[2][0].encode("ascii"),
                    SURFACE_REQUEST_SPECS[2][1].encode("ascii"),
                    surf_blur_types,
                ),
                _WlMessage(
                    SURFACE_REQUEST_SPECS[3][0].encode("ascii"),
                    SURFACE_REQUEST_SPECS[3][1].encode("ascii"),
                    types_2_null,
                ),
                _WlMessage(
                    SURFACE_REQUEST_SPECS[4][0].encode("ascii"),
                    ("2" + SURFACE_REQUEST_SPECS[4][1]).encode("ascii"),
                    types_0,
                ),
                _WlMessage(
                    SURFACE_REQUEST_SPECS[5][0].encode("ascii"),
                    ("2" + SURFACE_REQUEST_SPECS[5][1]).encode("ascii"),
                    types_0,
                ),
                _WlMessage(
                    SURFACE_REQUEST_SPECS[6][0].encode("ascii"),
                    ("2" + SURFACE_REQUEST_SPECS[6][1]).encode("ascii"),
                    types_2_null,
                ),
                _WlMessage(
                    SURFACE_REQUEST_SPECS[7][0].encode("ascii"),
                    ("2" + SURFACE_REQUEST_SPECS[7][1]).encode("ascii"),
                    types_2_null,
                ),
                _WlMessage(
                    SURFACE_REQUEST_SPECS[8][0].encode("ascii"),
                    ("2" + SURFACE_REQUEST_SPECS[8][1]).encode("ascii"),
                    types_2_null,
                ),
                _WlMessage(
                    SURFACE_REQUEST_SPECS[9][0].encode("ascii"),
                    ("2" + SURFACE_REQUEST_SPECS[9][1]).encode("ascii"),
                    types_4_null,
                ),
            )
            surf_events = (_WlMessage * len(SURFACE_EVENT_SPECS))(
                _WlMessage(
                    SURFACE_EVENT_SPECS[0][0].encode("ascii"),
                    SURFACE_EVENT_SPECS[0][1].encode("ascii"),
                    types_3_null,
                ),
            )

            surface_iface.name = SURFACE_INTERFACE_NAME.encode("ascii")
            surface_iface.version = SURFACE_INTERFACE_VERSION
            surface_iface.method_count = len(SURFACE_REQUEST_SPECS)
            surface_iface.methods = surf_methods
            surface_iface.event_count = len(SURFACE_EVENT_SPECS)
            surface_iface.events = surf_events

            self._wl_registry_iface = wl_registry_iface
            self._manager_iface = manager_iface
            self._surface_iface = surface_iface
            # Keep every C struct / array / pointer table alive for the process lifetime
            self._keepalive = [
                wl_registry_iface,
                wl_surface_iface,
                wl_region_iface,
                manager_iface,
                surface_iface,
                null_ptr,
                types_0,
                types_2_null,
                types_3_null,
                types_4_null,
                mgr_get_surface_types,
                surf_blur_types,
                mgr_methods,
                surf_methods,
                surf_events,
            ]
            return True
        except Exception:
            return False

    def _get_wl_display(self, gdk_display: Any) -> int | None:
        if gdk_display is None or not self._load_shared_libraries():
            return None
        if "Wayland" not in type(gdk_display).__name__:
            return None
        assert self._libgtk is not None and self._libgobj is not None
        gobj_ptr = _extract_pygobject_c_pointer(gdk_display)
        if not gobj_ptr:
            return None
        try:
            if not self._libgobj.g_type_check_instance_is_a(gobj_ptr, self._wayland_display_gtype):
                return None
            # Cross-verify GdkDisplay pointer integrity before Wayland cast
            if not self._libgtk.gdk_display_get_name(gobj_ptr):
                return None
            wl_disp = self._libgtk.gdk_wayland_display_get_wl_display(gobj_ptr)
            return int(wl_disp) if wl_disp else None
        except Exception:
            return None

    def _get_wl_surface(self, gdk_surface: Any) -> int | None:
        if gdk_surface is None or not self._libs_loaded:
            return None
        if "Wayland" not in type(gdk_surface).__name__:
            return None
        assert self._libgtk is not None and self._libgobj is not None
        gobj_ptr = _extract_pygobject_c_pointer(gdk_surface)
        if not gobj_ptr:
            return None
        try:
            if not self._libgobj.g_type_check_instance_is_a(gobj_ptr, self._wayland_surface_gtype):
                return None
            wl_surf = self._libgtk.gdk_wayland_surface_get_wl_surface(gobj_ptr)
            return int(wl_surf) if wl_surf else None
        except Exception:
            return None

    def probe(self, gdk_display: Any | None = None) -> bool:
        if self._available and self._manager_proxy:
            return True
        if gdk_display is None:
            try:
                from gi.repository import Gdk  # type: ignore[import-not-found]

                gdk_display = Gdk.Display.get_default()
            except Exception:
                return False
        if gdk_display is None:
            return False

        wl_display = self._get_wl_display(gdk_display)
        if not wl_display:
            return False

        cached = self._probed_displays.get(wl_display)
        if cached is not None:
            return cached

        assert self._libwl is not None
        assert self._wl_registry_iface is not None and self._manager_iface is not None
        libwl = self._libwl

        temp_queue: int | None = None
        display_wrapper: int | None = None
        registry_proxy: int | None = None

        use_isolated_queue = all(
            hasattr(libwl, fn)
            for fn in (
                "wl_display_create_queue",
                "wl_event_queue_destroy",
                "wl_display_roundtrip_queue",
                "wl_proxy_create_wrapper",
                "wl_proxy_wrapper_destroy",
                "wl_proxy_set_queue",
            )
        )

        found_name: int | None = None
        found_version: int = 0

        def _on_global(
            _data: int,
            _reg: int,
            name: int,
            iface_bytes: bytes | None,
            version: int,
        ) -> None:
            nonlocal found_name, found_version
            try:
                if iface_bytes == MANAGER_INTERFACE_NAME.encode("ascii"):
                    found_name = int(name)
                    found_version = int(version)
            except Exception:
                pass

        def _on_global_remove(_data: int, _reg: int, _name: int) -> None:
            return

        global_cb = _REGISTRY_GLOBAL_CB(_on_global)
        remove_cb = _REGISTRY_GLOBAL_REMOVE_CB(_on_global_remove)
        reg_listener = _WlRegistryListener(global_cb, remove_cb)

        try:
            target_display = wl_display
            if use_isolated_queue:
                temp_queue = libwl.wl_display_create_queue(wl_display)
                if temp_queue:
                    display_wrapper = libwl.wl_proxy_create_wrapper(wl_display)
                    if display_wrapper:
                        libwl.wl_proxy_set_queue(display_wrapper, temp_queue)
                        target_display = display_wrapper
                    else:
                        libwl.wl_event_queue_destroy(temp_queue)
                        temp_queue = None

            reg_args = (_WlArgument * 1)()
            reg_args[0].n = 0
            disp_ver = int(libwl.wl_proxy_get_version(target_display) or 1)
            registry_proxy = libwl.wl_proxy_marshal_array_flags(
                target_display,
                WL_DISPLAY_GET_REGISTRY,
                ctypes.pointer(self._wl_registry_iface),
                disp_ver,
                0,
                reg_args,
            )
            if not registry_proxy:
                self._probed_displays[wl_display] = False
                return False

            if libwl.wl_proxy_add_listener(registry_proxy, ctypes.byref(reg_listener), None) != 0:
                self._probed_displays[wl_display] = False
                return False

            if temp_queue:
                rc = libwl.wl_display_roundtrip_queue(wl_display, temp_queue)
            else:
                rc = libwl.wl_display_roundtrip(wl_display)

            if rc < 0 or found_name is None or found_version < 1:
                self._probed_displays[wl_display] = False
                return False

            bind_ver = min(found_version, MANAGER_INTERFACE_VERSION)
            bind_args = (_WlArgument * 4)()
            bind_args[0].u = found_name
            bind_args[1].s = MANAGER_INTERFACE_NAME.encode("ascii")
            bind_args[2].u = bind_ver
            bind_args[3].n = 0
            mgr_proxy = libwl.wl_proxy_marshal_array_flags(
                registry_proxy,
                WL_REGISTRY_BIND,
                ctypes.pointer(self._manager_iface),
                bind_ver,
                0,
                bind_args,
            )
            if not mgr_proxy:
                self._probed_displays[wl_display] = False
                return False

            # Move manager proxy to default queue so child surface events dispatch on GTK4's main loop
            if temp_queue and hasattr(libwl, "wl_proxy_set_queue"):
                libwl.wl_proxy_set_queue(mgr_proxy, None)
            libwl.wl_display_flush(wl_display)

            self._wl_display = wl_display
            self._manager_proxy = int(mgr_proxy)
            self._bound_version = int(bind_ver)
            self._available = True
            self._probed_displays[wl_display] = True
            return True
        except Exception:
            self._probed_displays[wl_display] = False
            return False
        finally:
            try:
                if registry_proxy:
                    libwl.wl_proxy_destroy(registry_proxy)
            except Exception:
                pass
            try:
                if display_wrapper:
                    libwl.wl_proxy_wrapper_destroy(display_wrapper)
            except Exception:
                pass
            try:
                if temp_queue:
                    libwl.wl_event_queue_destroy(temp_queue)
            except Exception:
                pass

    def is_available(self) -> bool:
        return bool(self._available and self._manager_proxy)

    def create_surface(
        self,
        gdk_surface: Any,
        on_colorization: Callable[[DwmColorizationState], None] | None = None,
    ) -> int | None:
        if not self.is_available() or self._libwl is None or self._surface_iface is None:
            return None
        wl_surface = self._get_wl_surface(gdk_surface)
        if not wl_surface:
            return None

        libwl = self._libwl
        try:
            args = (_WlArgument * 2)()
            args[0].n = 0
            args[1].o = wl_surface
            surf_proxy = libwl.wl_proxy_marshal_array_flags(
                self._manager_proxy,
                OP_MANAGER_GET_SURFACE_DWM,
                ctypes.pointer(self._surface_iface),
                self._bound_version,
                0,
                args,
            )
            if not surf_proxy:
                return None

            def _on_colorization(
                _data: int,
                _proxy: int,
                argb: int,
                opaque_blend: int,
                intensity_pct: int,
            ) -> None:
                try:
                    state = parse_argb_colorization(argb, opaque_blend, intensity_pct)
                    if on_colorization is not None:
                        on_colorization(state)
                except Exception:
                    pass

            color_cb = _SURFACE_COLORIZATION_CB(_on_colorization)
            listener = _AeroDwmSurfaceListener(color_cb)
            if libwl.wl_proxy_add_listener(surf_proxy, ctypes.byref(listener), None) != 0:
                libwl.wl_proxy_marshal_array_flags(
                    surf_proxy,
                    OP_SURFACE_DESTROY,
                    None,
                    self._bound_version,
                    WL_MARSHAL_FLAG_DESTROY,
                    None,
                )
                return None

            token = self._next_token
            self._next_token += 1
            self._surface_proxies[token] = int(surf_proxy)
            self._surface_listeners[token] = (_on_colorization, color_cb, listener)
            if self._wl_display:
                libwl.wl_display_flush(self._wl_display)
            return token
        except Exception:
            return None

    def extend_frame_into_client_area(
        self,
        handle_token: Any,
        left: int,
        right: int,
        top: int,
        bottom: int,
    ) -> bool:
        proxy = self._surface_proxies.get(handle_token)
        if not proxy or self._libwl is None:
            return False
        try:
            args = (_WlArgument * 4)()
            args[0].i = int(left)
            args[1].i = int(right)
            args[2].i = int(top)
            args[3].i = int(bottom)
            self._libwl.wl_proxy_marshal_array_flags(
                proxy,
                OP_SURFACE_EXTEND_FRAME_INTO_CLIENT_AREA,
                None,
                self._bound_version,
                0,
                args,
            )
            if self._wl_display:
                self._libwl.wl_display_flush(self._wl_display)
            return True
        except Exception:
            return False

    def set_blur_behind(
        self,
        handle_token: Any,
        enable: bool,
        region: Any | None = None,
    ) -> bool:
        proxy = self._surface_proxies.get(handle_token)
        if not proxy or self._libwl is None:
            return False
        try:
            args = (_WlArgument * 2)()
            args[0].u = 1 if enable else 0
            args[1].o = int(region) if isinstance(region, int) and region > 0 else 0
            self._libwl.wl_proxy_marshal_array_flags(
                proxy,
                OP_SURFACE_SET_BLUR_BEHIND,
                None,
                self._bound_version,
                0,
                args,
            )
            if self._wl_display:
                self._libwl.wl_display_flush(self._wl_display)
            return True
        except Exception:
            return False

    def set_window_flags(
        self,
        handle_token: Any,
        flags: int,
        corner_radius_px: int = -1,
    ) -> bool:
        proxy = self._surface_proxies.get(handle_token)
        if not proxy or self._libwl is None:
            return False
        try:
            args = (_WlArgument * 2)()
            args[0].u = int(flags) & 0xFFFFFFFF
            args[1].i = int(corner_radius_px)
            self._libwl.wl_proxy_marshal_array_flags(
                proxy,
                OP_SURFACE_SET_WINDOW_FLAGS,
                None,
                self._bound_version,
                0,
                args,
            )
            if self._wl_display:
                self._libwl.wl_display_flush(self._wl_display)
            return True
        except Exception:
            return False

    def set_caption_button_mask(self, handle_token: Any, mask: int) -> bool:
        proxy = self._surface_proxies.get(handle_token)
        if not proxy or self._libwl is None or self._bound_version < 2:
            return False
        try:
            args = (_WlArgument * 1)()
            args[0].u = int(mask) & 0xFFFFFFFF
            self._libwl.wl_proxy_marshal_array_flags(
                proxy, OP_SURFACE_SET_CAPTION_BUTTON_MASK, None, self._bound_version, 0, args
            )
            if self._wl_display:
                self._libwl.wl_display_flush(self._wl_display)
            return True
        except Exception:
            return False

    def set_window_icon(self, handle_token: Any, icon_name: str) -> bool:
        proxy = self._surface_proxies.get(handle_token)
        if not proxy or self._libwl is None or self._bound_version < 2:
            return False
        try:
            raw = str(icon_name or "").encode("utf-8")
            args = (_WlArgument * 1)()
            args[0].s = raw
            self._libwl.wl_proxy_marshal_array_flags(
                proxy, OP_SURFACE_SET_WINDOW_ICON, None, self._bound_version, 0, args
            )
            if self._wl_display:
                self._libwl.wl_display_flush(self._wl_display)
            return True
        except Exception:
            return False

    def set_taskbar_progress(self, handle_token: Any, state: int, value_permille: int) -> bool:
        proxy = self._surface_proxies.get(handle_token)
        if not proxy or self._libwl is None or self._bound_version < 2:
            return False
        try:
            args = (_WlArgument * 2)()
            args[0].u = max(0, min(4, int(state)))
            args[1].u = max(0, min(1000, int(value_permille)))
            self._libwl.wl_proxy_marshal_array_flags(
                proxy, OP_SURFACE_SET_TASKBAR_PROGRESS, None, self._bound_version, 0, args
            )
            if self._wl_display:
                self._libwl.wl_display_flush(self._wl_display)
            return True
        except Exception:
            return False

    def set_overlay_icon(self, handle_token: Any, icon_name: str, badge_count: int = 0) -> bool:
        proxy = self._surface_proxies.get(handle_token)
        if not proxy or self._libwl is None or self._bound_version < 2:
            return False
        try:
            raw = str(icon_name or "").encode("utf-8")
            args = (_WlArgument * 2)()
            args[0].s = raw
            args[1].u = max(0, int(badge_count))
            self._libwl.wl_proxy_marshal_array_flags(
                proxy, OP_SURFACE_SET_OVERLAY_ICON, None, self._bound_version, 0, args
            )
            if self._wl_display:
                self._libwl.wl_display_flush(self._wl_display)
            return True
        except Exception:
            return False

    def flash_window(self, handle_token: Any, count: int = 3, continuous: bool = False) -> bool:
        proxy = self._surface_proxies.get(handle_token)
        if not proxy or self._libwl is None or self._bound_version < 2:
            return False
        try:
            args = (_WlArgument * 2)()
            args[0].u = max(0, int(count))
            args[1].u = 1 if continuous else 0
            self._libwl.wl_proxy_marshal_array_flags(
                proxy, OP_SURFACE_FLASH_WINDOW, None, self._bound_version, 0, args
            )
            if self._wl_display:
                self._libwl.wl_display_flush(self._wl_display)
            return True
        except Exception:
            return False

    def set_thumbnail_clip(self, handle_token: Any, x: int, y: int, width: int, height: int) -> bool:
        proxy = self._surface_proxies.get(handle_token)
        if not proxy or self._libwl is None or self._bound_version < 2:
            return False
        try:
            args = (_WlArgument * 4)()
            args[0].i = int(x)
            args[1].i = int(y)
            args[2].i = int(width)
            args[3].i = int(height)
            self._libwl.wl_proxy_marshal_array_flags(
                proxy, OP_SURFACE_SET_THUMBNAIL_CLIP, None, self._bound_version, 0, args
            )
            if self._wl_display:
                self._libwl.wl_display_flush(self._wl_display)
            return True
        except Exception:
            return False

    def destroy_surface(self, handle_token: Any) -> None:
        proxy = self._surface_proxies.pop(handle_token, None)
        self._surface_listeners.pop(handle_token, None)
        if not proxy or self._libwl is None:
            return
        try:
            self._libwl.wl_proxy_marshal_array_flags(
                proxy,
                OP_SURFACE_DESTROY,
                None,
                self._bound_version,
                WL_MARSHAL_FLAG_DESTROY,
                None,
            )
            if self._wl_display:
                self._libwl.wl_display_flush(self._wl_display)
        except Exception:
            pass

    def shutdown(self) -> None:
        for token in list(self._surface_proxies.keys()):
            self.destroy_surface(token)
        mgr = self._manager_proxy
        self._manager_proxy = None
        self._available = False
        if mgr and self._libwl is not None:
            try:
                self._libwl.wl_proxy_marshal_array_flags(
                    mgr,
                    OP_MANAGER_DESTROY,
                    None,
                    self._bound_version,
                    WL_MARSHAL_FLAG_DESTROY,
                    None,
                )
                if self._wl_display:
                    self._libwl.wl_display_flush(self._wl_display)
            except Exception:
                pass
        self._wl_display = None
        self._probed_displays.clear()


# ---------------------------------------------------------------------------
# Headless Deterministic Mock Backend (Unit Testing on Windows & Linux)
# ---------------------------------------------------------------------------

@dataclass
class MockDwmSurfaceRecord:
    token: int
    gdk_surface: Any
    margins: tuple[int, int, int, int] | None = None
    blur_behind: bool = False
    blur_region: Any | None = None
    flags: int = 0
    corner_radius_px: int = -1
    caption_mask: int | None = None
    window_icon: str | None = None
    taskbar_progress: tuple[int, int] | None = None
    overlay_icon: tuple[str, int] | None = None
    flash_state: tuple[int, bool] | None = None
    thumbnail_clip: tuple[int, int, int, int] | None = None
    destroyed: bool = False
    on_colorization: Callable[[DwmColorizationState], None] | None = None


class MockDwmBackend(WaylandDwmBackend):
    """Deterministic in-memory `aero_dwm_v1` backend for cross-platform unit tests."""

    def __init__(
        self,
        *,
        available: bool = True,
        initial_colorization: tuple[int, int, int] | None = (0xC43360C8, 0, 62),
    ) -> None:
        self._configured_available = bool(available)
        self._probed = False
        self._active = False
        self._initial_colorization = initial_colorization
        self._next_token = 1
        self.surfaces: dict[int, MockDwmSurfaceRecord] = {}
        self.calls: list[tuple[Any, ...]] = []

    def probe(self, gdk_display: Any | None = None) -> bool:
        self._probed = True
        self._active = self._configured_available
        self.calls.append(("probe", gdk_display, self._active))
        return self._active

    def is_available(self) -> bool:
        return bool(self._active)

    def create_surface(
        self,
        gdk_surface: Any,
        on_colorization: Callable[[DwmColorizationState], None] | None = None,
    ) -> int | None:
        if not self._active or gdk_surface is None:
            return None
        token = self._next_token
        self._next_token += 1
        rec = MockDwmSurfaceRecord(
            token=token,
            gdk_surface=gdk_surface,
            on_colorization=on_colorization,
        )
        self.surfaces[token] = rec
        self.calls.append(("get_surface_dwm", token))
        if self._initial_colorization is not None and on_colorization is not None:
            argb, opaque_blend, intensity_pct = self._initial_colorization
            on_colorization(parse_argb_colorization(argb, opaque_blend, intensity_pct))
        return token

    def extend_frame_into_client_area(
        self,
        handle_token: Any,
        left: int,
        right: int,
        top: int,
        bottom: int,
    ) -> bool:
        rec = self.surfaces.get(handle_token)
        if rec is None or rec.destroyed:
            return False
        rec.margins = (int(left), int(right), int(top), int(bottom))
        self.calls.append(("extend_frame_into_client_area", handle_token, *rec.margins))
        return True

    def set_blur_behind(
        self,
        handle_token: Any,
        enable: bool,
        region: Any | None = None,
    ) -> bool:
        rec = self.surfaces.get(handle_token)
        if rec is None or rec.destroyed:
            return False
        rec.blur_behind = bool(enable)
        rec.blur_region = region
        self.calls.append(("set_blur_behind", handle_token, rec.blur_behind, region))
        return True

    def set_window_flags(
        self,
        handle_token: Any,
        flags: int,
        corner_radius_px: int = -1,
    ) -> bool:
        rec = self.surfaces.get(handle_token)
        if rec is None or rec.destroyed:
            return False
        rec.flags = int(flags) & 0xFFFFFFFF
        rec.corner_radius_px = int(corner_radius_px)
        self.calls.append(("set_window_flags", handle_token, rec.flags, rec.corner_radius_px))
        return True

    def set_caption_button_mask(self, handle_token: Any, mask: int) -> bool:
        rec = self.surfaces.get(handle_token)
        if rec is None or rec.destroyed:
            return False
        rec.caption_mask = int(mask) & 0xFFFFFFFF
        self.calls.append(("set_caption_button_mask", handle_token, rec.caption_mask))
        return True

    def set_window_icon(self, handle_token: Any, icon_name: str) -> bool:
        rec = self.surfaces.get(handle_token)
        if rec is None or rec.destroyed:
            return False
        rec.window_icon = str(icon_name)
        self.calls.append(("set_window_icon", handle_token, rec.window_icon))
        return True

    def set_taskbar_progress(self, handle_token: Any, state: int, value_permille: int) -> bool:
        rec = self.surfaces.get(handle_token)
        if rec is None or rec.destroyed:
            return False
        rec.taskbar_progress = (int(state), int(value_permille))
        self.calls.append(("set_taskbar_progress", handle_token, int(state), int(value_permille)))
        return True

    def set_overlay_icon(self, handle_token: Any, icon_name: str, badge_count: int = 0) -> bool:
        rec = self.surfaces.get(handle_token)
        if rec is None or rec.destroyed:
            return False
        rec.overlay_icon = (str(icon_name), int(badge_count))
        self.calls.append(("set_overlay_icon", handle_token, str(icon_name), int(badge_count)))
        return True

    def flash_window(self, handle_token: Any, count: int = 3, continuous: bool = False) -> bool:
        rec = self.surfaces.get(handle_token)
        if rec is None or rec.destroyed:
            return False
        rec.flash_state = (int(count), bool(continuous))
        self.calls.append(("flash_window", handle_token, int(count), bool(continuous)))
        return True

    def set_thumbnail_clip(self, handle_token: Any, x: int, y: int, width: int, height: int) -> bool:
        rec = self.surfaces.get(handle_token)
        if rec is None or rec.destroyed:
            return False
        rec.thumbnail_clip = (int(x), int(y), int(width), int(height))
        self.calls.append(("set_thumbnail_clip", handle_token, int(x), int(y), int(width), int(height)))
        return True

    def destroy_surface(self, handle_token: Any) -> None:
        rec = self.surfaces.get(handle_token)
        if rec is None or rec.destroyed:
            return
        rec.destroyed = True
        self.calls.append(("destroy_surface", handle_token))

    def shutdown(self) -> None:
        for token in list(self.surfaces.keys()):
            self.destroy_surface(token)
        self._active = False
        self.calls.append(("shutdown",))

    def emit_colorization_changed(
        self,
        argb: int,
        opaque_blend: int | bool = 0,
        intensity_pct: int = 62,
        *,
        token: int | None = None,
    ) -> DwmColorizationState:
        """Simulate a compositor `colorization_changed` broadcast to active surfaces."""
        state = parse_argb_colorization(argb, opaque_blend, intensity_pct)
        targets = (
            [self.surfaces[token]]
            if token is not None and token in self.surfaces
            else [rec for rec in self.surfaces.values() if not rec.destroyed]
        )
        for rec in targets:
            if not rec.destroyed and rec.on_colorization is not None:
                rec.on_colorization(state)
        return state


# ---------------------------------------------------------------------------
# High-Level Surface Handle & Singleton Bridge
# ---------------------------------------------------------------------------

class AeroDwmSurfaceHandle:
    """Managed per-`wl_surface` handle wrapping `aero_dwm_surface_v1` requests."""

    def __init__(self, bridge: "AeroDwmBridge", token: Any) -> None:
        self._bridge = bridge
        self._token = token
        self._alive = True
        self.margins: tuple[int, int, int, int] | None = None
        self.blur_behind: bool = False
        self.flags: int = DWM_FLAG_NONE
        self.corner_radius_px: int = -1
        self.caption_mask: int | None = None
        self.window_icon: str | None = None

    @property
    def is_alive(self) -> bool:
        return self._alive

    @property
    def token(self) -> Any:
        return self._token

    def extend_frame(self, left: int, right: int, top: int, bottom: int) -> bool:
        if not self._alive:
            return False
        margins = (int(left), int(right), int(top), int(bottom))
        ok = self._bridge._backend.extend_frame_into_client_area(self._token, *margins)
        if ok:
            self.margins = margins
        return ok

    def set_blur_behind(self, enabled: bool, region: Any | None = None) -> bool:
        if not self._alive:
            return False
        flag = bool(enabled)
        ok = self._bridge._backend.set_blur_behind(self._token, flag, region)
        if ok:
            self.blur_behind = flag
        return ok

    def set_window_flags(
        self,
        flags: int | None = None,
        *,
        always_on_top: bool | None = None,
        skip_taskbar: bool | None = None,
        disable_peek: bool | None = None,
        corner_radius_px: int | None = None,
    ) -> bool:
        if not self._alive:
            return False
        base = self.flags if flags is None else (int(flags) & 0xFFFFFFFF)
        resolved_flags = update_window_flags(
            base,
            always_on_top=always_on_top,
            skip_taskbar=skip_taskbar,
            disable_peek=disable_peek,
        )
        radius = self.corner_radius_px if corner_radius_px is None else int(corner_radius_px)
        ok = self._bridge._backend.set_window_flags(self._token, resolved_flags, radius)
        if ok:
            self.flags = resolved_flags
            self.corner_radius_px = radius
        return ok

    def set_caption_button_mask(self, mask: int) -> bool:
        if not self._alive:
            return False
        m = int(mask) & 0xFFFFFFFF
        ok = self._bridge._backend.set_caption_button_mask(self._token, m)
        if ok:
            self.caption_mask = m
        return ok

    def set_window_icon(self, icon_name: str) -> bool:
        if not self._alive:
            return False
        ok = self._bridge._backend.set_window_icon(self._token, str(icon_name))
        if ok:
            self.window_icon = str(icon_name)
        return ok

    def set_taskbar_progress(self, state: int, value_permille: int) -> bool:
        if not self._alive:
            return False
        return self._bridge._backend.set_taskbar_progress(self._token, int(state), int(value_permille))

    def set_overlay_icon(self, icon_name: str, badge_count: int = 0) -> bool:
        if not self._alive:
            return False
        return self._bridge._backend.set_overlay_icon(self._token, str(icon_name), int(badge_count))

    def flash_window(self, count: int = 3, continuous: bool = False) -> bool:
        if not self._alive:
            return False
        return self._bridge._backend.flash_window(self._token, int(count), bool(continuous))

    def set_thumbnail_clip(self, x: int, y: int, width: int, height: int) -> bool:
        if not self._alive:
            return False
        return self._bridge._backend.set_thumbnail_clip(self._token, int(x), int(y), int(width), int(height))

    def destroy(self) -> None:
        if not self._alive:
            return
        self._alive = False
        try:
            self._bridge._backend.destroy_surface(self._token)
        except Exception:
            pass


class AeroDwmBridge:
    """Process-wide `aero_dwm_v1` bridge with safe `GLib.idle_add` colorization fan-out."""

    def __init__(
        self,
        backend: WaylandDwmBackend | None = None,
        *,
        dispatch_fn: Callable[[Callable[[], None]], None] | None = None,
    ) -> None:
        self._backend: WaylandDwmBackend = backend if backend is not None else CtypesWaylandDwmBackend()
        self._dispatch_fn = dispatch_fn
        self._latest_colorization: DwmColorizationState | None = None
        self._colorization_listeners: list[Callable[[DwmColorizationState], None]] = []

    @property
    def backend(self) -> WaylandDwmBackend:
        return self._backend

    @property
    def latest_colorization(self) -> DwmColorizationState | None:
        return self._latest_colorization

    def probe(self, gdk_display: Any | None = None) -> bool:
        try:
            return bool(self._backend.probe(gdk_display))
        except Exception:
            return False

    def is_available(self, gdk_display: Any | None = None) -> bool:
        if self._backend.is_available():
            return True
        if gdk_display is not None:
            return self.probe(gdk_display)
        return False

    def add_colorization_listener(
        self,
        callback: Callable[[DwmColorizationState], None],
    ) -> None:
        if callback not in self._colorization_listeners:
            self._colorization_listeners.append(callback)

    def remove_colorization_listener(
        self,
        callback: Callable[[DwmColorizationState], None],
    ) -> None:
        try:
            self._colorization_listeners.remove(callback)
        except ValueError:
            pass

    def _handle_colorization_event(self, state: DwmColorizationState) -> None:
        self._latest_colorization = state
        listeners = list(self._colorization_listeners)
        if not listeners:
            return

        def _deliver() -> None:
            for cb in listeners:
                try:
                    cb(state)
                except Exception:
                    pass

        _dispatch_on_glib_idle(_deliver, dispatch_fn=self._dispatch_fn)

    def attach_surface(
        self,
        gdk_surface: Any,
        *,
        gdk_display: Any | None = None,
    ) -> AeroDwmSurfaceHandle | None:
        if gdk_surface is None:
            return None
        if not self._backend.is_available():
            disp = gdk_display
            if disp is None and hasattr(gdk_surface, "get_display"):
                try:
                    disp = gdk_surface.get_display()
                except Exception:
                    disp = None
            if not self.probe(disp):
                return None
        token = self._backend.create_surface(gdk_surface, on_colorization=self._handle_colorization_event)
        if token is None:
            return None
        return AeroDwmSurfaceHandle(self, token)

    def shutdown(self) -> None:
        try:
            self._backend.shutdown()
        except Exception:
            pass


# ---------------------------------------------------------------------------
# Reusable GTK4 Window Lifecycle Controller (Aero7AppWindow / Dialog / Gadgets)
# ---------------------------------------------------------------------------

class AeroDwmWindowController:
    """
    Attaches `aero_dwm_v1` optical & window-flag controls to any GTK4 `Gtk.Window`
    (or duck-typed test double).

    - Completely silent no-op when `aero_dwm_manager_v1` is absent (GNOME 49 / X11 / Windows).
    - Automatically folds maximized margins `(l, r, t, b) -> (0, 0, t, 0)` and corner radius `-> 0`.
    - Cleanly tears down and re-binds across GTK4 `unmap` / `map` transitions (e.g. hide-to-tray).
    """

    def __init__(
        self,
        window: Any,
        *,
        extended_margins: tuple[int, int, int, int] | None = DEFAULT_DWM_MARGINS,
        blur_behind: bool = False,
        window_flags: int = DWM_FLAG_NONE,
        corner_radius: int = DEFAULT_DWM_CORNER_RADIUS,
        caption_button_mask: int | None = None,
        window_icon: str | None = None,
        apply_native_glass_css: bool = True,
        bridge: AeroDwmBridge | None = None,
    ) -> None:
        self._window_ref = weakref.ref(window) if window is not None else (lambda: None)
        self._explicit_bridge = bridge
        self._extended_margins: tuple[int, int, int, int] | None = (
            tuple(int(v) for v in extended_margins) if extended_margins is not None else None
        )
        self._blur_behind: bool = bool(blur_behind)
        self._window_flags: int = int(window_flags) & 0xFFFFFFFF
        self._corner_radius: int = int(corner_radius)
        self._caption_button_mask: int | None = (
            int(caption_button_mask) & 0xFFFFFFFF if caption_button_mask is not None else None
        )
        self._window_icon: str | None = str(window_icon) if window_icon else None
        self._apply_native_glass_css: bool = bool(apply_native_glass_css)

        self._handle: AeroDwmSurfaceHandle | None = None
        self._bound_surface: Any = None
        self._css_applied: bool = False
        self._opaque_css_applied: bool = False
        self._sig_ids: list[int] = []

        if window is not None and hasattr(window, "connect"):
            for sig, handler in (
                ("realize", self._on_realize_or_map),
                ("map", self._on_realize_or_map),
                ("notify::maximized", self._on_maximized_changed),
                ("unmap", self._on_unmap_or_destroy),
                ("destroy", self._on_destroy),
            ):
                try:
                    hid = window.connect(sig, handler)
                    if hid:
                        self._sig_ids.append(int(hid))
                except Exception:
                    pass

    @property
    def handle(self) -> AeroDwmSurfaceHandle | None:
        return self._handle

    @property
    def extended_margins(self) -> tuple[int, int, int, int] | None:
        return self._extended_margins

    @property
    def blur_behind(self) -> bool:
        return self._blur_behind

    @property
    def window_flags(self) -> int:
        return self._window_flags

    @property
    def corner_radius(self) -> int:
        return self._corner_radius

    @property
    def is_bound(self) -> bool:
        return self._handle is not None and self._handle.is_alive

    def _get_bridge(self) -> AeroDwmBridge:
        return self._explicit_bridge if self._explicit_bridge is not None else get_dwm_bridge()

    def _is_window_maximized(self, win: Any) -> bool:
        try:
            if hasattr(win, "is_maximized"):
                return bool(win.is_maximized())
        except Exception:
            pass
        return False

    def _sync_css_class(self, win: Any, active: bool) -> None:
        if not self._apply_native_glass_css or win is None:
            return
        if active and not self._css_applied:
            try:
                if hasattr(win, "add_css_class"):
                    win.add_css_class(DWM_NATIVE_GLASS_CSS_CLASS)
                    self._css_applied = True
            except Exception:
                pass
        elif not active and self._css_applied:
            try:
                if hasattr(win, "remove_css_class"):
                    win.remove_css_class(DWM_NATIVE_GLASS_CSS_CLASS)
            except Exception:
                pass
            self._css_applied = False

    def _sync_opaque_css_class(self, win: Any, opaque: bool) -> None:
        if not self._apply_native_glass_css or win is None:
            return
        if opaque and not self._opaque_css_applied:
            try:
                if hasattr(win, "add_css_class"):
                    win.add_css_class(DWM_OPAQUE_GLASS_CSS_CLASS)
                    self._opaque_css_applied = True
            except Exception:
                pass
        elif not opaque and self._opaque_css_applied:
            try:
                if hasattr(win, "remove_css_class"):
                    win.remove_css_class(DWM_OPAQUE_GLASS_CSS_CLASS)
            except Exception:
                pass
            self._opaque_css_applied = False

    def sync_opaque_blend(self, opaque: bool) -> None:
        """Toggle `.aero7-opaque-glass` on the controlled window in sync with DWM `opaque_blend`."""
        win = self._window_ref()
        if win is not None:
            self._sync_opaque_css_class(win, bool(opaque))

    def _apply_current_state(self, win: Any, *, force: bool = False) -> bool:
        if self._handle is None or not self._handle.is_alive:
            return False
        maximized = self._is_window_maximized(win)
        eff_margins = compute_effective_margins(self._extended_margins, maximized=maximized)
        if eff_margins is not None and (force or self._handle.margins != eff_margins):
            self._handle.extend_frame(*eff_margins)
        if self._blur_behind and (force or not self._handle.blur_behind):
            self._handle.set_blur_behind(True)
        elif not self._blur_behind and self._handle.blur_behind:
            self._handle.set_blur_behind(False)
        eff_radius = 0 if (maximized and self._corner_radius > 0) else self._corner_radius
        needs_flags = self._window_flags != DWM_FLAG_NONE or eff_radius >= 0
        if needs_flags and (
            force
            or self._handle.flags != self._window_flags
            or self._handle.corner_radius_px != eff_radius
        ):
            self._handle.set_window_flags(self._window_flags, corner_radius_px=eff_radius)
        if self._caption_button_mask is not None and (
            force or self._handle.caption_mask != self._caption_button_mask
        ):
            self._handle.set_caption_button_mask(self._caption_button_mask)
        if self._window_icon and (force or self._handle.window_icon != self._window_icon):
            self._handle.set_window_icon(self._window_icon)
        return True

    def attach(self) -> bool:
        win = self._window_ref()
        if win is None:
            return False

        display = None
        if hasattr(win, "get_display"):
            try:
                display = win.get_display()
            except Exception:
                display = None

        bridge = self._get_bridge()
        if not bridge.probe(display):
            return False

        surface = None
        if hasattr(win, "get_surface"):
            try:
                surface = win.get_surface()
            except Exception:
                surface = None
        if surface is None:
            return False

        if self._handle is not None and self._handle.is_alive and self._bound_surface is surface:
            self._apply_current_state(win, force=False)
            return True

        # Surface changed (e.g. remapped after hide-to-tray): tear down stale proxy first
        if self._handle is not None:
            self._handle.destroy()
            self._handle = None
            self._bound_surface = None

        handle = bridge.attach_surface(surface, gdk_display=display)
        if handle is None:
            return False

        self._handle = handle
        self._bound_surface = surface
        self._sync_css_class(win, True)
        latest = bridge.latest_colorization
        if latest is not None:
            self._sync_opaque_css_class(win, bool(latest.opaque_blend))
        self._apply_current_state(win, force=True)
        return True

    def detach(self) -> None:
        if self._handle is not None:
            self._handle.destroy()
            self._handle = None
        self._bound_surface = None
        win = self._window_ref()
        if win is not None:
            self._sync_opaque_css_class(win, False)
            self._sync_css_class(win, False)

    def set_extended_margins(self, left: int, right: int, top: int, bottom: int) -> bool:
        self._extended_margins = (int(left), int(right), int(top), int(bottom))
        win = self._window_ref()
        if self._handle is None or not self._handle.is_alive or win is None:
            return False
        eff = compute_effective_margins(
            self._extended_margins,
            maximized=self._is_window_maximized(win),
        )
        if eff is None:
            return False
        return self._handle.extend_frame(*eff)

    def set_blur_behind(self, enabled: bool, region: Any | None = None) -> bool:
        self._blur_behind = bool(enabled)
        if self._handle is None or not self._handle.is_alive:
            return False
        return self._handle.set_blur_behind(self._blur_behind, region)

    def set_window_flags(
        self,
        flags: int | None = None,
        *,
        always_on_top: bool | None = None,
        skip_taskbar: bool | None = None,
        disable_peek: bool | None = None,
        corner_radius: int | None = None,
    ) -> bool:
        base = self._window_flags if flags is None else (int(flags) & 0xFFFFFFFF)
        self._window_flags = update_window_flags(
            base,
            always_on_top=always_on_top,
            skip_taskbar=skip_taskbar,
            disable_peek=disable_peek,
        )
        if corner_radius is not None:
            self._corner_radius = int(corner_radius)
        win = self._window_ref()
        if self._handle is None or not self._handle.is_alive or win is None:
            return False
        maximized = self._is_window_maximized(win)
        eff_radius = 0 if (maximized and self._corner_radius > 0) else self._corner_radius
        return self._handle.set_window_flags(self._window_flags, corner_radius_px=eff_radius)

    def set_caption_button_mask(self, mask: int) -> bool:
        self._caption_button_mask = int(mask) & 0xFFFFFFFF
        if self._handle is None or not self._handle.is_alive:
            return False
        return self._handle.set_caption_button_mask(self._caption_button_mask)

    def set_window_icon(self, icon_name: str) -> bool:
        self._window_icon = str(icon_name) if icon_name else None
        if self._handle is None or not self._handle.is_alive or not self._window_icon:
            return False
        return self._handle.set_window_icon(self._window_icon)

    def set_taskbar_progress(self, state: int, value_permille: int) -> bool:
        if self._handle is None or not self._handle.is_alive:
            return False
        return self._handle.set_taskbar_progress(state, value_permille)

    def set_progress(self, state: str | int, fraction: float = 0.0) -> bool:
        """High-level wrapper normalizing string/int progress state and `[0.0, 1.0]` fraction."""
        _canon, wire_state, permille = normalize_taskbar_progress(state, fraction)
        return self.set_taskbar_progress(wire_state, permille)

    def set_overlay_icon(self, icon_name: str, badge_count: int | str = 0) -> bool:
        if self._handle is None or not self._handle.is_alive:
            return False
        if isinstance(badge_count, str):
            try:
                resolved = max(0, int(badge_count.strip())) if badge_count.strip() else 0
            except ValueError:
                resolved = 0
        else:
            resolved = max(0, int(badge_count))
        return self._handle.set_overlay_icon(icon_name, resolved)

    def flash_window(self, count: int = 3, continuous: bool = False) -> bool:
        if self._handle is None or not self._handle.is_alive:
            return False
        return self._handle.flash_window(count, continuous)

    def set_thumbnail_clip(self, x: int, y: int, width: int, height: int) -> bool:
        if self._handle is None or not self._handle.is_alive:
            return False
        return self._handle.set_thumbnail_clip(x, y, width, height)

    def _on_realize_or_map(self, *_args: Any) -> None:
        self.attach()

    def _on_maximized_changed(self, *_args: Any) -> None:
        win = self._window_ref()
        if win is not None and self._handle is not None and self._handle.is_alive:
            self._apply_current_state(win)

    def _on_unmap_or_destroy(self, *_args: Any) -> None:
        self.detach()

    def _on_destroy(self, *_args: Any) -> None:
        self.detach()
        win = self._window_ref()
        sig_ids = self._sig_ids
        self._sig_ids = []
        if win is not None and hasattr(win, "disconnect"):
            for hid in sig_ids:
                try:
                    win.disconnect(hid)
                except Exception:
                    pass


# ---------------------------------------------------------------------------
# Module-Level Singleton & Helpers
# ---------------------------------------------------------------------------

_BRIDGE_SINGLETON: AeroDwmBridge | None = None


def get_dwm_bridge() -> AeroDwmBridge:
    """Return the process-wide `AeroDwmBridge` singleton."""
    global _BRIDGE_SINGLETON
    if _BRIDGE_SINGLETON is None:
        _BRIDGE_SINGLETON = AeroDwmBridge()
    return _BRIDGE_SINGLETON


def set_dwm_backend(
    backend: WaylandDwmBackend | None,
    *,
    dispatch_fn: Callable[[Callable[[], None]], None] | None = None,
) -> AeroDwmBridge:
    """
    Swap the process-wide `AeroDwmBridge` backend (primarily for unit tests / DI).
    Passing `backend=None` resets cleanly to a fresh `CtypesWaylandDwmBackend`.
    """
    global _BRIDGE_SINGLETON
    if _BRIDGE_SINGLETON is not None:
        _BRIDGE_SINGLETON.shutdown()
    _BRIDGE_SINGLETON = AeroDwmBridge(backend=backend, dispatch_fn=dispatch_fn)
    return _BRIDGE_SINGLETON


def is_dwm_available(gdk_display: Any | None = None) -> bool:
    """Return True iff the active session exposes `aero_dwm_manager_v1` v1."""
    return get_dwm_bridge().is_available(gdk_display=gdk_display)
