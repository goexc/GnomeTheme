#!/usr/bin/env python3
"""
Aero7 Glass - Shared Native GTK4 Application Base & 5-Language GSettings Bridge

Provides:
  - Aero7AppWindow: pixel-locked Windows 7 4-sided 9px frosted glass bezel
    (7px glass + 1px outer + 1px client, ADR-0003 Win7 125% @ 100% scale),
    36px transparent titlebar (20px color icon + white-halo title + flush-top
    zero-gap 34/34/56x24px Min/Max/Close crystal capsule), etched double-bevel
    client frame, automatic priority-810 shared CSS loading, priority-812 app CSS,
    priority-815 live dynamic glass tint sync, and live 5-language GSettings sync.
  - Pure-Python Aero7 glass palette calculator & live GSettings CSS bridge
    harmonized with src/extension/modules/windowGlass.js.
  - BaseI18n: en, zh-CN, zh-TW, ja, ko dictionary helper synced to Aero7 Glass.
  - Reusable Win32MenuPopover, Aero7PropertySheetDialog, and Win7 dialog/icon builders.
"""

from __future__ import annotations

import colorsys
import html
import importlib
import importlib.util
import locale
import math
import os
import re
import sys
import time
import weakref
from pathlib import Path
from typing import Any, Callable

import gi

gi.require_version("Gtk", "4.0")
gi.require_version("Gdk", "4.0")
gi.require_version("Gio", "2.0")

from gi.repository import Gdk, Gio, GLib, GObject, Gtk, Pango  # noqa: E402

SCHEMA_ID = "org.gnome.shell.extensions.aero7-glass"
DEFAULT_GLASS_TINT = "#246BB2"
DEFAULT_GLASS_OPACITY = 0.26
GLASS_OPACITY_MIN = 0.10
GLASS_OPACITY_MAX = 0.75
GLASS_GSETTINGS_KEYS = ("glass-tint-color", "window-glass-opacity")

# Strict 3-tier Aero7 GTK4 CSS cascade above system theme (800):
#   810: shared tokens + aero7_chrome.css
#   812: app-specific external stylesheet (explorer.css, controlpanel.css, taskmgr.css, ...)
#   815: unified live dynamic glass tint/opacity override (GSettings-synced)
CHROME_CSS_PRIORITY = Gtk.STYLE_PROVIDER_PRIORITY_USER + 10
APP_CSS_PRIORITY = Gtk.STYLE_PROVIDER_PRIORITY_USER + 12
EXTRA_CSS_PRIORITY = APP_CSS_PRIORITY
DYNAMIC_GLASS_CSS_PRIORITY = Gtk.STYLE_PROVIDER_PRIORITY_USER + 15
LEGACY_FRAME_GLASS_CSS_PRIORITY = DYNAMIC_GLASS_CSS_PRIORITY

_CHROME_CSS_LOADED = False
_EXTRA_CSS_LOADED: set[str] = set()
_DYNAMIC_GLASS_PROVIDER: Gtk.CssProvider | None = None
_LEGACY_FRAME_GLASS_PROVIDER: Gtk.CssProvider | None = None
_DYNAMIC_GLASS_DISPLAY: Any = None
_DYNAMIC_GLASS_SETTINGS: Gio.Settings | None = None
_DYNAMIC_GLASS_SIG_IDS: list[int] = []
_LAST_DYNAMIC_GLASS_STATE: tuple[str, float, bool] | None = None
_DWM_COLORIZATION_LISTENER_REGISTERED: bool = False
_LAST_DWM_OPAQUE_BLEND: bool = False
_LIVE_AERO7_WINDOWS: weakref.WeakSet[Any] = weakref.WeakSet()
_SESSION_BUS_CACHE: Any = None

UNITY_LAUNCHER_ENTRY_IFACE = "com.canonical.Unity.LauncherEntry"
UNITY_LAUNCHER_ENTRY_SIGNAL = "Update"
SHELL_BRIDGE_BUS = "org.aero7.ShellBridge"
SHELL_BRIDGE_PATH = "/org/aero7/ShellBridge"
SHELL_BRIDGE_IFACE = "org.aero7.ShellBridge"
HTSYSMENU_DOUBLE_CLICK_SEC = 0.400


def _load_sibling_module(mod_leaf: str) -> Any:
    """Import a sibling module in src/apps/common across package, flat, and spec-loaded topologies."""
    pkg = __package__
    if pkg and pkg in sys.modules:
        full_name = f"{pkg}.{mod_leaf}"
        if full_name in sys.modules:
            return sys.modules[full_name]
        return importlib.import_module(f".{mod_leaf}", pkg)
    if not pkg:
        if mod_leaf in sys.modules:
            return sys.modules[mod_leaf]
        try:
            return importlib.import_module(mod_leaf)
        except ImportError:
            pass
    full_name = f"{pkg}.{mod_leaf}" if pkg else mod_leaf
    if full_name in sys.modules:
        return sys.modules[full_name]
    sibling_path = Path(__file__).resolve().parent / f"{mod_leaf}.py"
    spec = importlib.util.spec_from_file_location(full_name, sibling_path)
    if spec is None or spec.loader is None:
        raise ImportError(f"Unable to locate sibling module {sibling_path}")
    mod = importlib.util.module_from_spec(spec)
    sys.modules[full_name] = mod
    spec.loader.exec_module(mod)
    return mod


try:
    _dwm_bridge_mod: Any = _load_sibling_module("aero7_dwm_bridge")
except Exception:
    _dwm_bridge_mod = None

DWM_FLAG_NONE: int = int(getattr(_dwm_bridge_mod, "DWM_FLAG_NONE", 0))
DWM_FLAG_ALWAYS_ON_TOP: int = int(getattr(_dwm_bridge_mod, "DWM_FLAG_ALWAYS_ON_TOP", 1))
DWM_FLAG_SKIP_TASKBAR: int = int(getattr(_dwm_bridge_mod, "DWM_FLAG_SKIP_TASKBAR", 2))
DWM_FLAG_DISABLE_PEEK: int = int(getattr(_dwm_bridge_mod, "DWM_FLAG_DISABLE_PEEK", 4))
DEFAULT_DWM_MARGINS: tuple[int, int, int, int] = getattr(
    _dwm_bridge_mod,
    "DEFAULT_DWM_MARGINS",
    (9, 9, 36, 9),
)
EXTENDED_NAV_DWM_MARGINS: tuple[int, int, int, int] = getattr(
    _dwm_bridge_mod,
    "EXTENDED_NAV_DWM_MARGINS",
    (9, 9, 75, 9),
)
DEFAULT_DWM_CORNER_RADIUS: int = int(getattr(_dwm_bridge_mod, "DEFAULT_DWM_CORNER_RADIUS", 8))
DWM_NATIVE_GLASS_CSS_CLASS: str = str(
    getattr(_dwm_bridge_mod, "DWM_NATIVE_GLASS_CSS_CLASS", "aero7-dwm-native-glass")
)
DWM_OPAQUE_GLASS_CSS_CLASS: str = str(
    getattr(_dwm_bridge_mod, "DWM_OPAQUE_GLASS_CSS_CLASS", "aero7-opaque-glass")
)
DWM_PROGRESS_NONE: int = int(getattr(_dwm_bridge_mod, "DWM_PROGRESS_NONE", 0))
DWM_PROGRESS_NORMAL: int = int(getattr(_dwm_bridge_mod, "DWM_PROGRESS_NORMAL", 1))
DWM_PROGRESS_PAUSED: int = int(getattr(_dwm_bridge_mod, "DWM_PROGRESS_PAUSED", 2))
DWM_PROGRESS_ERROR: int = int(getattr(_dwm_bridge_mod, "DWM_PROGRESS_ERROR", 3))
DWM_PROGRESS_INDETERMINATE: int = int(getattr(_dwm_bridge_mod, "DWM_PROGRESS_INDETERMINATE", 4))

_VALID_TASKBAR_PROGRESS_STATES: tuple[str, ...] = (
    "none",
    "indeterminate",
    "normal",
    "error",
    "paused",
)
_TASKBAR_PROGRESS_TO_WIRE: dict[str, int] = {
    "none": DWM_PROGRESS_NONE,
    "normal": DWM_PROGRESS_NORMAL,
    "paused": DWM_PROGRESS_PAUSED,
    "error": DWM_PROGRESS_ERROR,
    "indeterminate": DWM_PROGRESS_INDETERMINATE,
}


def get_dwm_bridge() -> Any | None:
    """Return the shared `AeroDwmBridge` singleton (or None if bridge module unavailable)."""
    fn = getattr(_dwm_bridge_mod, "get_dwm_bridge", None)
    return fn() if callable(fn) else None


def is_dwm_available(gdk_display: Any | None = None) -> bool:
    """Return True iff the active Wayland compositor exposes `aero_dwm_manager_v1`."""
    fn = getattr(_dwm_bridge_mod, "is_dwm_available", None)
    return bool(fn(gdk_display)) if callable(fn) else False


def resolve_window_desktop_uri(win: Any) -> str:
    """
    Resolve a window's Unity LauncherEntry `desktop_uri` (`application://<app_id>.desktop`).
    Checks explicit `win._desktop_uri`, then `win.get_application().get_application_id()`,
    then transient parent's desktop URI / application ID, and finally `GLib.get_prgname()`.
    """
    explicit = getattr(win, "_desktop_uri", None)
    if isinstance(explicit, str) and explicit.strip():
        raw = explicit.strip()
        if "://" in raw:
            return raw
        if not raw.endswith(".desktop"):
            raw = f"{raw}.desktop"
        return f"application://{raw}"

    def _app_id_of(obj: Any) -> str:
        try:
            app = obj.get_application() if hasattr(obj, "get_application") else None
            if app is not None and hasattr(app, "get_application_id"):
                aid = app.get_application_id()
                if isinstance(aid, str) and aid.strip():
                    return aid.strip()
        except Exception:
            pass
        return ""

    app_id = _app_id_of(win)
    if not app_id:
        try:
            parent = win.get_transient_for() if hasattr(win, "get_transient_for") else None
            if parent is not None:
                p_uri = getattr(parent, "_desktop_uri", None)
                if isinstance(p_uri, str) and p_uri.strip():
                    return p_uri.strip()
                app_id = _app_id_of(parent)
        except Exception:
            pass
    if not app_id:
        try:
            prg = GLib.get_prgname() if hasattr(GLib, "get_prgname") else None
            if isinstance(prg, str) and prg.strip():
                app_id = prg.strip()
        except Exception:
            pass
    if not app_id:
        return ""
    if app_id.endswith(".desktop"):
        return f"application://{app_id}"
    return f"application://{app_id}.desktop"


def resolve_window_shell_bridge_id(win: Any) -> str:
    """Resolve `wm_class_or_title` identifier for `org.aero7.ShellBridge` D-Bus calls."""
    try:
        app = win.get_application() if hasattr(win, "get_application") else None
        if app is not None and hasattr(app, "get_application_id"):
            aid = app.get_application_id()
            if isinstance(aid, str) and aid.strip():
                return aid.strip()
    except Exception:
        pass
    try:
        title = win.get_title() if hasattr(win, "get_title") else None
        if isinstance(title, str) and title.strip():
            return title.strip()
    except Exception:
        pass
    uri = resolve_window_desktop_uri(win)
    if uri.startswith("application://"):
        stem = uri[len("application://") :]
        if stem.endswith(".desktop"):
            stem = stem[:-8]
        return stem
    return ""


def build_unity_progress_properties(
    state: str,
    fraction: float = 0.0,
) -> tuple[str, int, int, dict[str, Any]]:
    """
    Normalize a Win7 `ITaskbarList3` progress state (`none|indeterminate|normal|error|paused`)
    and fraction `[0.0, 1.0]` into `(state_str, wire_state, permille, unity_props_dict)`.
    """
    raw = str(state or "none").strip().lower()
    if raw == "marquee":
        raw = "indeterminate"
    canon = raw if raw in _VALID_TASKBAR_PROGRESS_STATES else "none"
    wire_state = _TASKBAR_PROGRESS_TO_WIRE[canon]
    try:
        frac = float(fraction)
        if not math.isfinite(frac):
            frac = 0.0
    except Exception:
        frac = 0.0
    frac = max(0.0, min(1.0, frac))
    permille = 0 if canon in ("none", "indeterminate") else int(round(frac * 1000.0))

    if canon == "none":
        props: dict[str, Any] = {
            "progress": 0.0,
            "progress-visible": False,
            "progress-state": "none",
        }
    elif canon == "indeterminate":
        props = {
            "progress": 0.0,
            "progress-visible": True,
            "progress-state": "indeterminate",
        }
    else:
        props = {
            "progress": frac,
            "progress-visible": True,
            "progress-state": canon,
        }
    return (canon, wire_state, permille, props)


def _get_session_bus(bus: Any | None = None) -> Any | None:
    """Obtain the session D-Bus connection via `Gio.bus_get_sync`, fail-safe in headless/Windows tests."""
    global _SESSION_BUS_CACHE
    if bus is not None:
        return bus
    if _SESSION_BUS_CACHE is not None:
        return _SESSION_BUS_CACHE
    try:
        bus_type = getattr(Gio, "BusType", None)
        sess = getattr(bus_type, "SESSION", None) if bus_type is not None else None
        bus_get = getattr(Gio, "bus_get_sync", None)
        if callable(bus_get) and sess is not None:
            conn = bus_get(sess, None)
            if conn is not None:
                _SESSION_BUS_CACHE = conn
                return conn
    except Exception:
        return None
    return None


def _pack_dbus_variant_dict(props: dict[str, Any]) -> dict[str, Any]:
    packed: dict[str, Any] = {}
    for k, v in props.items():
        if isinstance(v, bool):
            packed[str(k)] = GLib.Variant("b", v)
        elif isinstance(v, float):
            packed[str(k)] = GLib.Variant("d", v)
        elif isinstance(v, int):
            packed[str(k)] = GLib.Variant("x", v)
        else:
            packed[str(k)] = GLib.Variant("s", str(v))
    return packed


def emit_unity_launcher_entry_update(
    desktop_uri: str,
    properties: dict[str, Any],
    *,
    bus: Any | None = None,
) -> bool:
    """
    Emit `com.canonical.Unity.LauncherEntry.Update(desktop_uri, properties)` on the session bus.
    Completely fail-safe (returns False without raising) in headless / Windows environments.
    """
    uri = str(desktop_uri or "").strip()
    if not uri or not properties:
        return False
    conn = _get_session_bus(bus)
    if conn is None or not hasattr(conn, "emit_signal"):
        return False
    try:
        safe_id = re.sub(r"[^A-Za-z0-9_]", "_", uri) or "window"
        obj_path = f"/org/aero7/LauncherEntry/{safe_id}"
        payload = GLib.Variant("(sa{sv})", (uri, _pack_dbus_variant_dict(properties)))
        conn.emit_signal(
            None,
            obj_path,
            UNITY_LAUNCHER_ENTRY_IFACE,
            UNITY_LAUNCHER_ENTRY_SIGNAL,
            payload,
        )
        return True
    except Exception:
        return False


def call_shell_bridge_glass_margins(
    title_or_id: str,
    left: int,
    right: int,
    top: int,
    bottom: int,
    *,
    bus: Any | None = None,
) -> bool:
    """
    Asynchronously invoke `org.aero7.ShellBridge.SetWindowGlassMargins` on GNOME Mutter
    so `windowGlass.js` applies live extended glass margins.

    Note: `windowBridgeDbus.js` defines the D-Bus signature as `(siiii)` in CSS/clockwise
    order `(wm_class_or_title, top, right, bottom, left)`, translating from Win32
    `(left, right, top, bottom)`.
    """
    ident = str(title_or_id or "").strip()
    if not ident:
        return False
    conn = _get_session_bus(bus)
    if conn is None or not hasattr(conn, "call"):
        return False
    try:
        flags = getattr(getattr(Gio, "DBusCallFlags", None), "NONE", 0)
        variant = GLib.Variant(
            "(siiii)",
            (ident, int(top), int(right), int(bottom), int(left)),
        )
        conn.call(
            SHELL_BRIDGE_BUS,
            SHELL_BRIDGE_PATH,
            SHELL_BRIDGE_IFACE,
            "SetWindowGlassMargins",
            variant,
            None,
            flags,
            1000,
            None,
            lambda c, res: _finish_shell_bridge_call(c, res),
        )
        return True
    except Exception:
        return False


def _finish_shell_bridge_call(conn: Any, res: Any) -> None:
    try:
        if hasattr(conn, "call_finish"):
            conn.call_finish(res)
    except Exception:
        pass


def apply_opaque_blend_class_to_live_windows(opaque: bool) -> None:
    """Sync `.aero7-opaque-glass` across all live Aero7AppWindow / Aero7DialogWindow instances."""
    global _LAST_DWM_OPAQUE_BLEND
    flag = bool(opaque)
    _LAST_DWM_OPAQUE_BLEND = flag
    for win in list(_LIVE_AERO7_WINDOWS):
        try:
            ctrl = getattr(win, "_dwm_controller", None)
            if ctrl is not None and hasattr(ctrl, "sync_opaque_blend"):
                ctrl.sync_opaque_blend(flag)
            if flag and hasattr(win, "add_css_class"):
                win.add_css_class(DWM_OPAQUE_GLASS_CSS_CLASS)
            elif not flag and hasattr(win, "remove_css_class"):
                win.remove_css_class(DWM_OPAQUE_GLASS_CSS_CLASS)
        except Exception:
            pass


def _on_dwm_colorization_changed(state: Any) -> None:
    """
    Sync live `aero_dwm_v1.colorization_changed` tint AND `opaque_blend` into
    live `.aero7-opaque-glass` window classes and process-wide dynamic border/frame CSS.
    """
    try:
        tint_hex = getattr(state, "tint_hex", None)
        glass_opacity = getattr(state, "glass_opacity", None)
        opaque_blend = bool(getattr(state, "opaque_blend", False))
        apply_opaque_blend_class_to_live_windows(opaque_blend)
        if tint_hex:
            refresh_dynamic_glass_css(
                tint_hex=tint_hex,
                opacity=glass_opacity,
                opaque_blend=opaque_blend,
            )
    except Exception:
        pass


def normalize_lang(code: str | None) -> str:
    if not code or code == "auto":
        env_lang = (
            os.environ.get("LC_ALL")
            or os.environ.get("LC_MESSAGES")
            or os.environ.get("LANG")
            or (locale.getlocale()[0] if locale.getlocale() else "")
            or "en"
        )
        code = env_lang
    low = code.lower().replace("_", "-")
    if low.startswith(("zh-tw", "zh-hk", "zh-hant")):
        return "zh-TW"
    if low.startswith("zh"):
        return "zh-CN"
    if low.startswith("ja"):
        return "ja"
    if low.startswith("ko"):
        return "ko"
    return "en"


def load_aero7_gsettings() -> Gio.Settings | None:
    candidates = [
        Path.home() / ".local/share/gnome-shell/extensions/aero7-glass@aero7-theme/schemas",
        Path("/usr/share/gnome-shell/extensions/aero7-glass@aero7-theme/schemas"),
    ]
    for sdir in candidates:
        if (sdir / "gschemas.compiled").is_file():
            try:
                src = Gio.SettingsSchemaSource.new_from_directory(
                    str(sdir),
                    Gio.SettingsSchemaSource.get_default(),
                    False,
                )
                schema = src.lookup(SCHEMA_ID, True)
                if schema:
                    return Gio.Settings.new_full(schema, None, None)
            except Exception:
                pass
    try:
        default_src = Gio.SettingsSchemaSource.get_default()
        if default_src and default_src.lookup(SCHEMA_ID, True):
            return Gio.Settings.new(SCHEMA_ID)
    except Exception:
        pass
    return None


def detect_theme_language(settings: Gio.Settings | None) -> str:
    if settings is not None:
        try:
            val = settings.get_string("theme-language")
            if val and val != "auto":
                return normalize_lang(val)
        except Exception:
            pass
    return normalize_lang("auto")


class BaseI18n:
    def __init__(self, strings: dict[str, dict[str, str]], settings: Gio.Settings | None = None) -> None:
        self._strings = strings
        self.settings = settings
        self.lang = detect_theme_language(settings)

    def refresh(self) -> str:
        self.lang = detect_theme_language(self.settings)
        return self.lang

    def t(self, key: str, **kwargs: Any) -> str:
        table = self._strings.get(self.lang) or self._strings.get("en", {})
        raw = table.get(key) or self._strings.get("en", {}).get(key) or key
        if kwargs:
            try:
                return raw.format(**kwargs)
            except Exception:
                return raw
        return raw


def _clamp01(value: float) -> float:
    return 0.0 if value < 0.0 else (1.0 if value > 1.0 else value)


def _mix_rgb(
    a: tuple[float, float, float],
    b: tuple[float, float, float],
    t: float,
) -> tuple[float, float, float]:
    w = _clamp01(t)
    inv = 1.0 - w
    return (
        a[0] * inv + b[0] * w,
        a[1] * inv + b[1] * w,
        a[2] * inv + b[2] * w,
    )


def _rgb_to_rgba_css(rgb: tuple[float, float, float], alpha: float) -> str:
    r = int(round(_clamp01(rgb[0]) * 255.0))
    g = int(round(_clamp01(rgb[1]) * 255.0))
    b = int(round(_clamp01(rgb[2]) * 255.0))
    a = _clamp01(alpha)
    return f"rgba({r}, {g}, {b}, {a:.3f})"


def parse_glass_tint_hex(tint_hex: str | None) -> tuple[str, tuple[float, float, float]]:
    """Parse a hex glass tint string (#RRGGBB or #RGB) with fallback to #246BB2."""
    raw = (tint_hex or "").strip().lstrip("#")
    if len(raw) == 3:
        raw = "".join(ch * 2 for ch in raw)
    if len(raw) == 6:
        try:
            r = int(raw[0:2], 16)
            g = int(raw[2:4], 16)
            b = int(raw[4:6], 16)
            return (f"#{raw.upper()}", (r / 255.0, g / 255.0, b / 255.0))
        except ValueError:
            pass
    default_clean = DEFAULT_GLASS_TINT.lstrip("#")
    return (
        DEFAULT_GLASS_TINT,
        (
            int(default_clean[0:2], 16) / 255.0,
            int(default_clean[2:4], 16) / 255.0,
            int(default_clean[4:6], 16) / 255.0,
        ),
    )


def clamp_glass_opacity(opacity: Any) -> float:
    """Clamp window-glass-opacity to the GSettings range [0.10, 0.75] (default 0.26)."""
    if opacity is None or isinstance(opacity, bool):
        return DEFAULT_GLASS_OPACITY
    try:
        val = float(opacity)
    except (TypeError, ValueError):
        return DEFAULT_GLASS_OPACITY
    if not math.isfinite(val):
        return DEFAULT_GLASS_OPACITY
    return round(min(GLASS_OPACITY_MAX, max(GLASS_OPACITY_MIN, val)), 4)


def hex_to_win7_hsl(hex_color: str | None) -> tuple[float, float, float]:
    """
    Convert a `#RRGGBB` / `#RGB` color to Windows 7 Color Mixer HSL `(h_deg, s, l)`:
      - `h_deg` in `[0.0, 360.0)`
      - `s` in `[0.0, 1.0]`
      - `l` in `[0.0, 1.0]` (`l=0.0` black, `l=0.5` vivid chroma, `l=1.0` crisp white)
    """
    _norm, (r, g, b) = parse_glass_tint_hex(hex_color)
    h, l_val, s_val = colorsys.rgb_to_hls(r, g, b)
    return (round((h * 360.0) % 360.0, 4), round(_clamp01(s_val), 6), round(_clamp01(l_val), 6))


def win7_hsl_to_hex(h: float, s: float, l: float) -> str:
    """
    Convert Windows 7 Color Mixer HSL `(h_deg [0..360), s [0..1], l [0..1])` to `#RRGGBB`.
    Matches Win7's real HSL brightness model where `l=1.0` yields `#FFFFFF`, `l=0.5` yields
    vivid pure chroma, and `l=0.0` yields `#000000`.
    """
    h_norm = (float(h) % 360.0) / 360.0
    s_clamped = _clamp01(float(s))
    l_clamped = _clamp01(float(l))
    r, g, b = colorsys.hls_to_rgb(h_norm, l_clamped, s_clamped)
    ri = max(0, min(255, int(round(r * 255.0))))
    gi = max(0, min(255, int(round(g * 255.0))))
    bi = max(0, min(255, int(round(b * 255.0))))
    return f"#{ri:02X}{gi:02X}{bi:02X}"


def compute_win7_colorization_params(
    hex_color: str | None,
    intensity_pct: float = 30.0,
    transparent: bool = True,
) -> dict[str, Any]:
    """
    Compute Windows 7 SP1 4-parameter physical DWM glass colorization parameters
    (`ColorBalance`, `AfterglowBalance`, `BlurBalance`, `ReflectionIntensity`) plus
    synchronized GSettings & `aero7-dwm/config.toml` values.

    Harmonized mathematically with `aero7-dwm`'s `AeroSettings::win7_glass_uniforms()`:
      - `intensity_pct` in `[0.0, 100.0]` (`30.0` = Win7 SP1 factory default Sky Glass:
        `BlurBalance=44%`, `AfterglowBalance=42%`, `ColorBalance=8%`, `ReflectionIntensity=50%`).
      - `transparent=False` transitions cleanly to opaque Win7 Aero glass (`BlurBalance=6%`,
        `AfterglowBalance=14%`, `ColorBalance=74%`).
    """
    norm_hex, (r, g, b) = parse_glass_tint_hex(hex_color)
    try:
        pct = float(intensity_pct)
    except (TypeError, ValueError):
        pct = 30.0
    if not math.isfinite(pct):
        pct = 30.0
    pct = max(0.0, min(100.0, pct))
    t = pct / 100.0
    trans = bool(transparent)

    if not trans:
        blur_bal = 0.06
        after_bal = 0.14
        color_bal = 0.74
        refl = 0.425
    elif t <= 0.30:
        u = t / 0.30
        blur_bal = 0.76 + (0.440 - 0.76) * u
        after_bal = 0.16 + (0.418 - 0.16) * u
        color_bal = 0.02 + (0.075 - 0.02) * u
        refl = 0.50
    else:
        u = (t - 0.30) / 0.70
        blur_bal = 0.440 + (0.12 - 0.440) * u
        after_bal = 0.418 + (0.20 - 0.418) * u
        color_bal = 0.075 + (0.64 - 0.075) * u
        refl = round(0.50 - 0.14 * u, 4)

    glass_opacity = round(0.12 + t * (0.85 - 0.12), 4)
    window_glass_opacity = round(0.10 + t * (0.75 - 0.10), 4)
    streak_intensity = round(_clamp01(refl * 0.56 if trans else refl * 0.38), 4)
    alpha_byte = max(0x18, min(0xF5, int(round((0.18 + t * 0.78) * 255.0))))
    ri = int(round(r * 255.0))
    gi = int(round(g * 255.0))
    bi = int(round(b * 255.0))
    argb_u32 = (alpha_byte << 24) | (ri << 16) | (gi << 8) | bi

    return {
        "hex": norm_hex,
        "intensity_pct": round(pct, 2),
        "transparent": trans,
        "ColorBalance": round(color_bal, 4),
        "AfterglowBalance": round(after_bal, 4),
        "BlurBalance": round(blur_bal, 4),
        "ReflectionIntensity": round(refl, 4),
        "color_balance_pct": int(round(color_bal * 100.0)),
        "afterglow_balance_pct": int(round(after_bal * 100.0)),
        "blur_balance_pct": int(round(blur_bal * 100.0)),
        "reflection_intensity_pct": int(round(refl * 100.0)),
        "glass_opacity": glass_opacity,
        "window_glass_opacity": window_glass_opacity,
        "streak_intensity": streak_intensity,
        "argb_u32": argb_u32,
        "argb_hex": f"0x{argb_u32:08X}",
    }


def read_aero7_glass_settings(settings: Gio.Settings | None) -> tuple[str, float]:
    """Read (glass-tint-color, window-glass-opacity) with graceful #246BB2 / 0.26 fallback."""
    tint_raw: str | None = None
    opacity_raw: Any = None
    if settings is not None:
        try:
            tint_raw = settings.get_string("glass-tint-color")
        except Exception:
            tint_raw = None
        try:
            opacity_raw = settings.get_double("window-glass-opacity")
        except Exception:
            opacity_raw = None
    norm_hex, _ = parse_glass_tint_hex(tint_raw)
    return norm_hex, clamp_glass_opacity(opacity_raw)


def compute_aero7_glass_palette(
    tint_hex: str | None = DEFAULT_GLASS_TINT,
    opacity: float | None = DEFAULT_GLASS_OPACITY,
    *,
    opaque_blend: bool = False,
) -> dict[str, Any]:
    """
    Pure-Python Aero7 glass color calculator harmonized with windowGlass.js.

    Derives translucent 9px outer glass bezel gradients (7px glass + 1px outer + 1px client),
    focused border/shadow, light translucent silver-ice unfocused backdrop glass, and luminous
    titlebar soft glow while leaving all opaque app interior work areas completely untouched.
    When `opaque_blend=True`, computes full-opaque Win7 opaque-frame tint stops (alpha=1.0).
    """
    norm_hex, tint = parse_glass_tint_hex(tint_hex)
    op = clamp_glass_opacity(opacity)
    opaque = bool(opaque_blend)

    # Full-opaque Win7 frame blend colors (honoring DWM `opaque_blend=True`)
    opaque_top_rgb = _mix_rgb(tint, (0.94, 0.97, 1.0), 0.34)
    opaque_upper_rgb = _mix_rgb(tint, (0.86, 0.92, 0.98), 0.24)
    opaque_horizon_rgb = _mix_rgb(tint, (0.72, 0.82, 0.92), 0.14)
    opaque_bezel_rgb = _mix_rgb(tint, (0.80, 0.88, 0.96), 0.18)
    opaque_solid_bg = _rgb_to_rgba_css(opaque_bezel_rgb, 1.0)
    opaque_frame_bg = (
        "linear-gradient(\n"
        "    to bottom,\n"
        f"    {_rgb_to_rgba_css(opaque_top_rgb, 1.0)} 0px,\n"
        f"    {_rgb_to_rgba_css(opaque_upper_rgb, 1.0)} 28px,\n"
        f"    {_rgb_to_rgba_css(opaque_horizon_rgb, 1.0)} 30px,\n"
        f"    {_rgb_to_rgba_css(opaque_bezel_rgb, 1.0)} 100%\n"
        "  )"
    )
    opaque_unfocused_top_rgb = _mix_rgb((0.91, 0.93, 0.96), tint, 0.14)
    opaque_unfocused_bottom_rgb = _mix_rgb((0.83, 0.87, 0.92), tint, 0.16)
    opaque_unfocused_solid_bg = _rgb_to_rgba_css(opaque_unfocused_bottom_rgb, 1.0)
    opaque_unfocused_frame_bg = (
        "linear-gradient(\n"
        "    to bottom,\n"
        f"    {_rgb_to_rgba_css(opaque_unfocused_top_rgb, 1.0)} 0px,\n"
        f"    {_rgb_to_rgba_css(opaque_unfocused_bottom_rgb, 1.0)} 100%\n"
        "  )"
    )

    # Exact windowGlass.js companion bezel formula (for parity & verification)
    wg_active_rgb = (
        0.52 * 0.56 + tint[0] * 0.44,
        0.74 * 0.56 + tint[1] * 0.44,
        0.94 * 0.56 + tint[2] * 0.44,
    )
    wg_inactive_rgb = (0.88, 0.92, 0.96)
    bezel_active_css = _rgb_to_rgba_css(wg_active_rgb, min(0.62, max(0.24, op + 0.14)))
    bezel_inactive_css = _rgb_to_rgba_css(wg_inactive_rgb, min(0.40, max(0.14, op * 0.56 + 0.06)))

    # Focused outer 9px bezel & light luminous specular glaze (avoid double-tinting over Mutter windowGlass.js)
    top_rgb = _mix_rgb((1.0, 1.0, 1.0), tint, 0.06)
    upper_rgb = _mix_rgb(tint, (0.97, 0.99, 1.0), 0.72)
    horizon_rgb = _mix_rgb(tint, (0.90, 0.96, 1.0), 0.44)
    bezel_rgb = _mix_rgb(tint, (0.92, 0.96, 1.0), 0.48)

    top_a = min(0.26, max(0.12, 0.17 + (op - DEFAULT_GLASS_OPACITY) * 0.14))
    upper_a = min(0.24, max(0.05, op * 0.28))
    horizon_a = min(0.32, max(0.06, op * 0.38))
    bezel_a = min(0.36, max(0.08, op * 0.44))

    focused_top_highlight = _rgb_to_rgba_css(top_rgb, top_a)
    focused_upper_sheen = _rgb_to_rgba_css(upper_rgb, upper_a)
    focused_horizon_tint = _rgb_to_rgba_css(horizon_rgb, horizon_a)
    focused_lower_bezel = _rgb_to_rgba_css(bezel_rgb, bezel_a)

    # Extended-header (Explorer 80px / Control Panel 68px @ ADR-0003 Win7 125% UI) airy crystalline glaze
    ext_top = _rgb_to_rgba_css(top_rgb, min(0.28, max(0.14, top_a + 0.04)))
    ext_upper = _rgb_to_rgba_css(upper_rgb, min(0.24, max(0.06, upper_a + 0.02)))
    ext_horizon = _rgb_to_rgba_css(horizon_rgb, min(0.32, max(0.08, horizon_a + 0.02)))
    ext_mid = _rgb_to_rgba_css(bezel_rgb, min(0.34, max(0.09, bezel_a + 0.02)))
    ext_bezel = _rgb_to_rgba_css(bezel_rgb, min(0.32, max(0.08, bezel_a)))

    focused_frame_bg = (
        "linear-gradient(\n"
        "    to bottom,\n"
        f"    {focused_top_highlight} 0px,\n"
        f"    {focused_upper_sheen} 28px,\n"
        f"    {focused_horizon_tint} 30px,\n"
        f"    {focused_lower_bezel} 100%\n"
        "  )"
    )
    focused_frame_bg_taskmgr = (
        "linear-gradient(\n"
        "    to bottom,\n"
        f"    {focused_top_highlight} 0px,\n"
        f"    {focused_upper_sheen} 19px,\n"
        f"    {focused_horizon_tint} 21px,\n"
        f"    {focused_lower_bezel} 36px,\n"
        f"    {focused_lower_bezel} 100%\n"
        "  )"
    )
    focused_frame_bg_cp = (
        "linear-gradient(\n"
        "    to bottom,\n"
        f"    {ext_top} 0px,\n"
        f"    {ext_upper} 28px,\n"
        f"    {ext_horizon} 30px,\n"
        f"    {ext_mid} 68px,\n"
        f"    {ext_bezel} 100%\n"
        "  )"
    )
    focused_frame_bg_explorer = (
        "linear-gradient(\n"
        "    to bottom,\n"
        f"    {ext_top} 0px,\n"
        f"    {ext_upper} 34px,\n"
        f"    {ext_horizon} 36px,\n"
        f"    {ext_mid} 80px,\n"
        f"    {ext_bezel} 100%\n"
        "  )"
    )

    # Focused crisp outer hairline border & deep multi-layered drop shadow
    border_rgb = _mix_rgb((0.02, 0.04, 0.07), tint, 0.42)
    border_a = min(0.94, max(0.80, 0.80 + op * 0.22))
    focused_border = _rgb_to_rgba_css(border_rgb, border_a)
    focused_inner_bevel = "rgba(255, 255, 255, 0.900)"
    shadow_rgb = _mix_rgb((0.01, 0.02, 0.04), tint, 0.14)
    focused_shadow = _rgb_to_rgba_css(shadow_rgb, 0.56)

    # Unfocused / backdrop ultra-clear delicate crystal veil (zero milky gray haze over Mutter blur)
    unfocused_top_rgb = _mix_rgb((0.97, 0.985, 1.0), tint, 0.04)
    unfocused_bottom_rgb = _mix_rgb((0.92, 0.95, 0.98), tint, 0.06)
    unfocused_top_a = min(0.14, max(0.05, op * 0.22 + 0.02))
    unfocused_bottom_a = min(0.11, max(0.04, op * 0.16 + 0.015))
    unfocused_top = _rgb_to_rgba_css(unfocused_top_rgb, unfocused_top_a)
    unfocused_bottom = _rgb_to_rgba_css(unfocused_bottom_rgb, unfocused_bottom_a)
    unfocused_frame_bg = (
        "linear-gradient(\n"
        "    to bottom,\n"
        f"    {unfocused_top} 0px,\n"
        f"    {unfocused_bottom} 100%\n"
        "  )"
    )
    unfocused_border_rgb = _mix_rgb((0.46, 0.52, 0.58), tint, 0.18)
    unfocused_border = _rgb_to_rgba_css(unfocused_border_rgb, 0.62)
    unfocused_inner_bevel = "rgba(255, 255, 255, 0.680)"

    # Titlebar soft luminous glow behind dark title ink (high contrast on any tint)
    title_glow_rgb = _mix_rgb((1.0, 1.0, 1.0), tint, 0.14)
    titlebar_glow = _rgb_to_rgba_css(title_glow_rgb, 0.96)
    titlebar_glow_inner = "rgba(255, 255, 255, 0.980)"
    title_glow_backdrop_rgb = _mix_rgb((1.0, 1.0, 1.0), tint, 0.04)
    titlebar_glow_backdrop = _rgb_to_rgba_css(title_glow_backdrop_rgb, 0.80)

    return {
        "tint_hex": norm_hex,
        "opacity": op,
        "opaque_blend": opaque,
        "tint_rgb": tint,
        "focused_top_highlight": focused_top_highlight,
        "focused_upper_sheen": focused_upper_sheen,
        "focused_horizon_tint": focused_horizon_tint,
        "focused_lower_bezel": focused_lower_bezel,
        "focused_frame_bg": opaque_frame_bg if opaque else focused_frame_bg,
        "focused_frame_bg_taskmgr": opaque_frame_bg if opaque else focused_frame_bg_taskmgr,
        "focused_frame_bg_cp": opaque_frame_bg if opaque else focused_frame_bg_cp,
        "focused_frame_bg_explorer": opaque_frame_bg if opaque else focused_frame_bg_explorer,
        "focused_border": focused_border,
        "focused_inner_bevel": focused_inner_bevel,
        "focused_shadow": focused_shadow,
        "unfocused_top": unfocused_top,
        "unfocused_bottom": unfocused_bottom,
        "unfocused_frame_bg": opaque_unfocused_frame_bg if opaque else unfocused_frame_bg,
        "unfocused_border": unfocused_border,
        "unfocused_inner_bevel": unfocused_inner_bevel,
        "titlebar_glow": titlebar_glow,
        "titlebar_glow_inner": titlebar_glow_inner,
        "titlebar_glow_backdrop": titlebar_glow_backdrop,
        "bezel_active_css": bezel_active_css,
        "bezel_inactive_css": bezel_inactive_css,
        "opaque_solid_bg": opaque_solid_bg,
        "opaque_frame_bg": opaque_frame_bg,
        "opaque_unfocused_solid_bg": opaque_unfocused_solid_bg,
        "opaque_unfocused_frame_bg": opaque_unfocused_frame_bg,
    }


def build_aero7_dynamic_glass_css(
    tint_hex: str | None = DEFAULT_GLASS_TINT,
    opacity: float | None = DEFAULT_GLASS_OPACITY,
    *,
    opaque_blend: bool = False,
) -> str:
    """
    Generate GTK 4.16 CSS (priority 815) for shared Aero7AppWindow / Aero7DialogWindow
    outer 9px glass bezels and titlebar halo glow. Never alters opaque interior widgets.
    Honors `opaque_blend` via `.aero7-opaque-glass` full opaque tint overrides.
    """
    p = compute_aero7_glass_palette(tint_hex, opacity, opaque_blend=opaque_blend)
    return (
        f"/* Aero7 Dynamic Glass Frame (priority 815: tint={p['tint_hex']}, opacity={p['opacity']:.2f}, opaque={int(p['opaque_blend'])}) */\n"
        "window.csd.aero7-app-window:not(.pv-slideshow),\n"
        "window.background.csd.aero7-app-window:not(.pv-slideshow) {\n"
        f"  border-color: {p['focused_border']};\n"
        f"  background-image: {p['focused_frame_bg']};\n"
        "  box-shadow:\n"
        f"    inset 0 0 0 1px {p['focused_inner_bevel']},\n"
        f"    0 18px 48px {p['focused_shadow']},\n"
        "    0 6px 16px rgba(0, 0, 0, 0.34),\n"
        "    0 1px 3px rgba(0, 0, 0, 0.24);\n"
        "}\n\n"
        "window.csd.aero7-app-window:not(.pv-slideshow):backdrop,\n"
        "window.background.csd.aero7-app-window:not(.pv-slideshow):backdrop {\n"
        f"  border-color: {p['unfocused_border']};\n"
        f"  background-image: {p['unfocused_frame_bg']};\n"
        "  box-shadow:\n"
        f"    inset 0 0 0 1px {p['unfocused_inner_bevel']},\n"
        "    0 4px 14px rgba(0, 0, 0, 0.14),\n"
        "    0 1px 3px rgba(0, 0, 0, 0.08);\n"
        "}\n\n"
        "window.csd.aero7-app-window.maximized,\n"
        "window.csd.aero7-app-window.tiled,\n"
        "window.csd.aero7-app-window.fullscreen,\n"
        "window.csd.aero7-app-window.maximized:backdrop,\n"
        "window.csd.aero7-app-window.tiled:backdrop,\n"
        "window.csd.aero7-app-window.fullscreen:backdrop {\n"
        "  border-color: transparent;\n"
        "  box-shadow: none;\n"
        "}\n\n"
        "window.aero7-app-window label.aero7-app-title {\n"
        "  text-shadow:\n"
        f"    0 0 12px {p['titlebar_glow']},\n"
        f"    0 0 6px {p['titlebar_glow_inner']},\n"
        "    0 0 2px rgba(255, 255, 255, 0.960);\n"
        "}\n\n"
        "window.aero7-app-window:backdrop label.aero7-app-title {\n"
        f"  text-shadow: 0 0 6px {p['titlebar_glow_backdrop']};\n"
        "}\n\n"
        "window.csd.aero7-app-window.aero7-dwm-native-glass:not(.pv-slideshow):not(.aero7-opaque-glass),\n"
        "window.background.csd.aero7-app-window.aero7-dwm-native-glass:not(.pv-slideshow):not(.aero7-opaque-glass),\n"
        "window.csd.aero7-app-window.aero7-dwm-native-glass:not(.pv-slideshow):not(.aero7-opaque-glass):backdrop,\n"
        "window.background.csd.aero7-app-window.aero7-dwm-native-glass:not(.pv-slideshow):not(.aero7-opaque-glass):backdrop {\n"
        "  background-color: transparent;\n"
        "  background-image: none;\n"
        "}\n\n"
        "window.csd.aero7-app-window.aero7-opaque-glass:not(.pv-slideshow),\n"
        "window.background.csd.aero7-app-window.aero7-opaque-glass:not(.pv-slideshow),\n"
        "window.csd.aero7-app-window.aero7-dwm-native-glass.aero7-opaque-glass:not(.pv-slideshow),\n"
        "window.background.csd.aero7-app-window.aero7-dwm-native-glass.aero7-opaque-glass:not(.pv-slideshow) {\n"
        f"  background-color: {p['opaque_solid_bg']};\n"
        f"  background-image: {p['opaque_frame_bg']};\n"
        "}\n\n"
        "window.csd.aero7-app-window.aero7-opaque-glass:not(.pv-slideshow):backdrop,\n"
        "window.background.csd.aero7-app-window.aero7-opaque-glass:not(.pv-slideshow):backdrop,\n"
        "window.csd.aero7-app-window.aero7-dwm-native-glass.aero7-opaque-glass:not(.pv-slideshow):backdrop,\n"
        "window.background.csd.aero7-app-window.aero7-dwm-native-glass.aero7-opaque-glass:not(.pv-slideshow):backdrop {\n"
        f"  background-color: {p['opaque_unfocused_solid_bg']};\n"
        f"  background-image: {p['opaque_unfocused_frame_bg']};\n"
        "}\n"
    )


def build_aero7_legacy_frame_glass_css(
    tint_hex: str | None = DEFAULT_GLASS_TINT,
    opacity: float | None = DEFAULT_GLASS_OPACITY,
    *,
    opaque_blend: bool = False,
) -> str:
    """
    Generate outer-frame-only GTK 4.16 CSS (priority 815) for the three custom-chrome
    windows whose stylesheets define static frames at 812 (Explorer, Control Panel,
    and Win10 Task Manager). Strictly limited to 9px outer glass bezels & titlebar halo.
    """
    p = compute_aero7_glass_palette(tint_hex, opacity, opaque_blend=opaque_blend)
    return (
        f"/* Aero7 Dynamic Glass Companion (priority 815: tint={p['tint_hex']}, opacity={p['opacity']:.2f}, opaque={int(p['opaque_blend'])}) */\n"
        "window.csd.aero7-explorer-window,\n"
        "window.background.csd.aero7-explorer-window {\n"
        f"  border-color: {p['focused_border']};\n"
        f"  background-image: {p['focused_frame_bg_explorer']};\n"
        "  box-shadow:\n"
        "    inset 0 0 0 1px rgba(255, 255, 255, 0.880),\n"
        f"    0 18px 48px {p['focused_shadow']},\n"
        "    0 6px 16px rgba(0, 0, 0, 0.34),\n"
        "    0 1px 3px rgba(0, 0, 0, 0.24);\n"
        "}\n\n"
        "window.csd.aero7-cp-window,\n"
        "window.background.csd.aero7-cp-window {\n"
        f"  border-color: {p['focused_border']};\n"
        f"  background-image: {p['focused_frame_bg_cp']};\n"
        "  box-shadow:\n"
        "    inset 0 0 0 1px rgba(255, 255, 255, 0.880),\n"
        f"    0 18px 48px {p['focused_shadow']},\n"
        "    0 6px 16px rgba(0, 0, 0, 0.34),\n"
        "    0 1px 3px rgba(0, 0, 0, 0.24);\n"
        "}\n\n"
        "window.csd.aero7-taskmgr-window,\n"
        "window.background.csd.aero7-taskmgr-window {\n"
        f"  border-color: {p['focused_border']};\n"
        f"  background-image: {p['focused_frame_bg_taskmgr']};\n"
        "  box-shadow:\n"
        f"    inset 0 0 0 1px {p['focused_inner_bevel']},\n"
        f"    0 18px 48px {p['focused_shadow']},\n"
        "    0 6px 16px rgba(0, 0, 0, 0.34),\n"
        "    0 1px 3px rgba(0, 0, 0, 0.24);\n"
        "}\n\n"
        "window.csd.aero7-explorer-window:backdrop,\n"
        "window.background.csd.aero7-explorer-window:backdrop,\n"
        "window.csd.aero7-cp-window:backdrop,\n"
        "window.background.csd.aero7-cp-window:backdrop,\n"
        "window.csd.aero7-taskmgr-window:backdrop,\n"
        "window.background.csd.aero7-taskmgr-window:backdrop {\n"
        f"  border-color: {p['unfocused_border']};\n"
        f"  background-image: {p['unfocused_frame_bg']};\n"
        "  box-shadow:\n"
        f"    inset 0 0 0 1px {p['unfocused_inner_bevel']},\n"
        "    0 4px 14px rgba(0, 0, 0, 0.14),\n"
        "    0 1px 3px rgba(0, 0, 0, 0.08);\n"
        "}\n\n"
        "window.csd.aero7-explorer-window.maximized,\n"
        "window.csd.aero7-explorer-window.tiled,\n"
        "window.csd.aero7-explorer-window.fullscreen,\n"
        "window.csd.aero7-explorer-window.maximized:backdrop,\n"
        "window.csd.aero7-explorer-window.tiled:backdrop,\n"
        "window.csd.aero7-explorer-window.fullscreen:backdrop,\n"
        "window.csd.aero7-cp-window.maximized,\n"
        "window.csd.aero7-cp-window.tiled,\n"
        "window.csd.aero7-cp-window.fullscreen,\n"
        "window.csd.aero7-cp-window.maximized:backdrop,\n"
        "window.csd.aero7-cp-window.tiled:backdrop,\n"
        "window.csd.aero7-cp-window.fullscreen:backdrop,\n"
        "window.csd.aero7-taskmgr-window.maximized,\n"
        "window.csd.aero7-taskmgr-window.tiled,\n"
        "window.csd.aero7-taskmgr-window.fullscreen,\n"
        "window.csd.aero7-taskmgr-window.maximized:backdrop,\n"
        "window.csd.aero7-taskmgr-window.tiled:backdrop,\n"
        "window.csd.aero7-taskmgr-window.fullscreen:backdrop {\n"
        "  border-color: transparent;\n"
        "  box-shadow: none;\n"
        "}\n\n"
        "window.aero7-taskmgr-window .aero7-tm-title-label {\n"
        "  text-shadow:\n"
        f"    0 0 12px {p['titlebar_glow']},\n"
        f"    0 0 6px {p['titlebar_glow_inner']},\n"
        "    0 0 2px rgba(255, 255, 255, 1.000);\n"
        "}\n\n"
        "window.aero7-taskmgr-window:backdrop .aero7-tm-title-label {\n"
        "  text-shadow:\n"
        f"    0 0 10px {p['titlebar_glow_backdrop']},\n"
        "    0 0 5px rgba(255, 255, 255, 0.850);\n"
        "}\n\n"
        "window.csd.aero7-explorer-window.aero7-dwm-native-glass:not(.aero7-opaque-glass),\n"
        "window.background.csd.aero7-explorer-window.aero7-dwm-native-glass:not(.aero7-opaque-glass),\n"
        "window.csd.aero7-explorer-window.aero7-dwm-native-glass:not(.aero7-opaque-glass):backdrop,\n"
        "window.background.csd.aero7-explorer-window.aero7-dwm-native-glass:not(.aero7-opaque-glass):backdrop,\n"
        "window.csd.aero7-cp-window.aero7-dwm-native-glass:not(.aero7-opaque-glass),\n"
        "window.background.csd.aero7-cp-window.aero7-dwm-native-glass:not(.aero7-opaque-glass),\n"
        "window.csd.aero7-cp-window.aero7-dwm-native-glass:not(.aero7-opaque-glass):backdrop,\n"
        "window.background.csd.aero7-cp-window.aero7-dwm-native-glass:not(.aero7-opaque-glass):backdrop,\n"
        "window.csd.aero7-taskmgr-window.aero7-dwm-native-glass:not(.aero7-opaque-glass),\n"
        "window.background.csd.aero7-taskmgr-window.aero7-dwm-native-glass:not(.aero7-opaque-glass),\n"
        "window.csd.aero7-taskmgr-window.aero7-dwm-native-glass:not(.aero7-opaque-glass):backdrop,\n"
        "window.background.csd.aero7-taskmgr-window.aero7-dwm-native-glass:not(.aero7-opaque-glass):backdrop {\n"
        "  background-color: transparent;\n"
        "  background-image: none;\n"
        "}\n\n"
        "window.csd.aero7-explorer-window.aero7-opaque-glass,\n"
        "window.background.csd.aero7-explorer-window.aero7-opaque-glass,\n"
        "window.csd.aero7-cp-window.aero7-opaque-glass,\n"
        "window.background.csd.aero7-cp-window.aero7-opaque-glass,\n"
        "window.csd.aero7-taskmgr-window.aero7-opaque-glass,\n"
        "window.background.csd.aero7-taskmgr-window.aero7-opaque-glass {\n"
        f"  background-color: {p['opaque_solid_bg']};\n"
        f"  background-image: {p['opaque_frame_bg']};\n"
        "}\n\n"
        "window.csd.aero7-explorer-window.aero7-opaque-glass:backdrop,\n"
        "window.background.csd.aero7-explorer-window.aero7-opaque-glass:backdrop,\n"
        "window.csd.aero7-cp-window.aero7-opaque-glass:backdrop,\n"
        "window.background.csd.aero7-cp-window.aero7-opaque-glass:backdrop,\n"
        "window.csd.aero7-taskmgr-window.aero7-opaque-glass:backdrop,\n"
        "window.background.csd.aero7-taskmgr-window.aero7-opaque-glass:backdrop {\n"
        f"  background-color: {p['opaque_unfocused_solid_bg']};\n"
        f"  background-image: {p['opaque_unfocused_frame_bg']};\n"
        "}\n"
    )


def _load_css_string(provider: Gtk.CssProvider, css: str) -> None:
    if hasattr(provider, "load_from_string"):
        provider.load_from_string(css)
    else:
        provider.load_from_data(css.encode("utf-8"))


def _safe_disconnect_gsettings(settings: Any, handler_id: int) -> bool:
    if settings is None or not handler_id:
        return False
    try:
        is_connected = getattr(GObject, "signal_handler_is_connected", None)
        if callable(is_connected) and not is_connected(settings, handler_id):
            return False
    except Exception:
        pass
    try:
        settings.disconnect(handler_id)
        return True
    except Exception:
        return False


def _on_process_glass_gsettings_changed(settings: Gio.Settings, _key: str = "") -> None:
    refresh_dynamic_glass_css(settings=settings)


def ensure_dynamic_glass_sync(settings: Gio.Settings | None = None) -> None:
    """
    Register the single process-wide dynamic glass Gtk.CssProvider (priority 815,
    unified across standard Aero7AppWindow and flagship extended-header frames) and
    subscribe to GSettings live changes. Falls back gracefully to #246BB2 / 0.26.
    """
    global _DYNAMIC_GLASS_PROVIDER, _LEGACY_FRAME_GLASS_PROVIDER
    global _DYNAMIC_GLASS_DISPLAY, _DYNAMIC_GLASS_SETTINGS, _DYNAMIC_GLASS_SIG_IDS
    global _LAST_DYNAMIC_GLASS_STATE, _DWM_COLORIZATION_LISTENER_REGISTERED

    display = Gdk.Display.get_default()
    if display is not None and (
        _DYNAMIC_GLASS_PROVIDER is None or _DYNAMIC_GLASS_DISPLAY is not display
    ):
        if _DYNAMIC_GLASS_DISPLAY is not None and _DYNAMIC_GLASS_DISPLAY is not display:
            for old_prov in (_DYNAMIC_GLASS_PROVIDER, _LEGACY_FRAME_GLASS_PROVIDER):
                if old_prov is not None:
                    try:
                        Gtk.StyleContext.remove_provider_for_display(_DYNAMIC_GLASS_DISPLAY, old_prov)
                    except Exception:
                        pass
        _DYNAMIC_GLASS_PROVIDER = Gtk.CssProvider()
        Gtk.StyleContext.add_provider_for_display(
            display,
            _DYNAMIC_GLASS_PROVIDER,
            DYNAMIC_GLASS_CSS_PRIORITY,
        )
        _LEGACY_FRAME_GLASS_PROVIDER = None
        _DYNAMIC_GLASS_DISPLAY = display
        _LAST_DYNAMIC_GLASS_STATE = None

    if _DYNAMIC_GLASS_SETTINGS is None:
        gs = settings if settings is not None else load_aero7_gsettings()
        if gs is not None:
            _DYNAMIC_GLASS_SETTINGS = gs
            _DYNAMIC_GLASS_SIG_IDS = []
            for key in GLASS_GSETTINGS_KEYS:
                try:
                    hid = gs.connect(f"changed::{key}", _on_process_glass_gsettings_changed)
                    if hid:
                        _DYNAMIC_GLASS_SIG_IDS.append(int(hid))
                except Exception:
                    pass

    if not _DWM_COLORIZATION_LISTENER_REGISTERED:
        bridge = get_dwm_bridge()
        if bridge is not None:
            try:
                bridge.add_colorization_listener(_on_dwm_colorization_changed)
                _DWM_COLORIZATION_LISTENER_REGISTERED = True
            except Exception:
                pass

    refresh_dynamic_glass_css(settings=settings if settings is not None else _DYNAMIC_GLASS_SETTINGS)


def refresh_dynamic_glass_css(
    tint_hex: str | None = None,
    opacity: float | None = None,
    *,
    settings: Gio.Settings | None = None,
    opaque_blend: bool | None = None,
    force: bool = False,
) -> dict[str, Any]:
    """Recompute dynamic glass palette and update the unified process-wide CSS provider in place."""
    global _LAST_DYNAMIC_GLASS_STATE, _LAST_DWM_OPAQUE_BLEND

    if tint_hex is None or opacity is None:
        gs = settings if settings is not None else _DYNAMIC_GLASS_SETTINGS
        gs_tint, gs_opacity = read_aero7_glass_settings(gs)
        if tint_hex is None:
            tint_hex = gs_tint
        if opacity is None:
            opacity = gs_opacity

    resolved_opaque = _LAST_DWM_OPAQUE_BLEND if opaque_blend is None else bool(opaque_blend)
    palette = compute_aero7_glass_palette(tint_hex, opacity, opaque_blend=resolved_opaque)
    state_key = (palette["tint_hex"], palette["opacity"], resolved_opaque)
    if not force and _LAST_DYNAMIC_GLASS_STATE == state_key:
        return palette

    if _DYNAMIC_GLASS_PROVIDER is not None:
        try:
            combined_css = (
                build_aero7_dynamic_glass_css(
                    palette["tint_hex"],
                    palette["opacity"],
                    opaque_blend=resolved_opaque,
                )
                + "\n"
                + build_aero7_legacy_frame_glass_css(
                    palette["tint_hex"],
                    palette["opacity"],
                    opaque_blend=resolved_opaque,
                )
            )
            _load_css_string(_DYNAMIC_GLASS_PROVIDER, combined_css)
        except Exception:
            pass
    if _LEGACY_FRAME_GLASS_PROVIDER is not None:
        try:
            _load_css_string(
                _LEGACY_FRAME_GLASS_PROVIDER,
                build_aero7_legacy_frame_glass_css(
                    palette["tint_hex"],
                    palette["opacity"],
                    opaque_blend=resolved_opaque,
                ),
            )
        except Exception:
            pass
    _LAST_DYNAMIC_GLASS_STATE = state_key
    return palette


def teardown_dynamic_glass_sync() -> int:
    """Disconnect process-wide GSettings glass listeners, remove display CSS providers, and reset state."""
    global _DYNAMIC_GLASS_PROVIDER, _LEGACY_FRAME_GLASS_PROVIDER
    global _DYNAMIC_GLASS_DISPLAY, _DYNAMIC_GLASS_SETTINGS, _DYNAMIC_GLASS_SIG_IDS
    global _LAST_DYNAMIC_GLASS_STATE, _DWM_COLORIZATION_LISTENER_REGISTERED

    disconnected = 0
    if _DWM_COLORIZATION_LISTENER_REGISTERED:
        bridge = get_dwm_bridge()
        if bridge is not None:
            try:
                bridge.remove_colorization_listener(_on_dwm_colorization_changed)
            except Exception:
                pass
        _DWM_COLORIZATION_LISTENER_REGISTERED = False
    if _DYNAMIC_GLASS_SETTINGS is not None:
        for hid in _DYNAMIC_GLASS_SIG_IDS:
            if _safe_disconnect_gsettings(_DYNAMIC_GLASS_SETTINGS, hid):
                disconnected += 1
    display = _DYNAMIC_GLASS_DISPLAY if _DYNAMIC_GLASS_DISPLAY is not None else Gdk.Display.get_default()
    if display is not None:
        for prov in (_DYNAMIC_GLASS_PROVIDER, _LEGACY_FRAME_GLASS_PROVIDER):
            if prov is not None:
                try:
                    Gtk.StyleContext.remove_provider_for_display(display, prov)
                except Exception:
                    pass
    _DYNAMIC_GLASS_SIG_IDS = []
    _DYNAMIC_GLASS_SETTINGS = None
    _DYNAMIC_GLASS_PROVIDER = None
    _LEGACY_FRAME_GLASS_PROVIDER = None
    _DYNAMIC_GLASS_DISPLAY = None
    _LAST_DYNAMIC_GLASS_STATE = None
    return disconnected


def load_app_css(css_path: Path | None) -> bool:
    """Register an application-specific external stylesheet at the canonical APP_CSS_PRIORITY (812)."""
    if css_path is None or not css_path.is_file():
        return False
    display = Gdk.Display.get_default()
    if display is None:
        return False
    key = str(css_path.resolve())
    if key in _EXTRA_CSS_LOADED:
        return True
    prov = Gtk.CssProvider()
    prov.load_from_path(key)
    Gtk.StyleContext.add_provider_for_display(display, prov, APP_CSS_PRIORITY)
    _EXTRA_CSS_LOADED.add(key)
    return True


def snap_logical_dimension(value: int, quantum: int = 4) -> int:
    """
    Round positive logical window dimensions up to a multiple of 4 (`quantum=4`).

    Under Wayland `scale-monitor-framebuffer` fractional scaling (125% = 5/4, 150% = 3/2,
    175% = 7/4), pairing a multiple-of-4 content box with a multiple-of-4 CSD shadow extent
    guarantees `wp_viewport.set_destination(W, H) * scale == integer buffer pixels`,
    eliminating whole-window Mutter bilinear texture resampling blur.
    """
    iv = int(value)
    if iv <= 0 or quantum <= 1:
        return iv
    rem = iv % quantum
    return iv if rem == 0 else (iv + (quantum - rem))


def configure_crisp_gtk4_font_rendering() -> None:
    """
    Opt GTK 4.16+ Aero7 windows into manual hinted font rendering so fractional scaling
    (125%/150%) honors full FreeType/ClearType stem hinting instead of unhinted automatic blur.
    """
    try:
        gtk_settings = Gtk.Settings.get_default()
        if gtk_settings is None:
            return
        if hasattr(Gtk, "FontRendering"):
            try:
                gtk_settings.set_property("gtk-font-rendering", Gtk.FontRendering.MANUAL)
            except Exception:
                pass
        try:
            gtk_settings.set_property("gtk-hint-font-metrics", True)
        except Exception:
            pass
    except Exception:
        pass


def ensure_aero7_css(extra_css_path: Path | None = None) -> None:
    """Load shared Aero7 tokens & chrome CSS (810), app CSS (812), and live dynamic glass CSS (815)."""
    global _CHROME_CSS_LOADED
    display = Gdk.Display.get_default()
    if display is None:
        return
    if not _CHROME_CSS_LOADED:
        configure_crisp_gtk4_font_rendering()
        common_dir = Path(__file__).resolve().parent
        tokens_css = common_dir / "aero7_tokens.css"
        if tokens_css.is_file():
            tok_prov = Gtk.CssProvider()
            tok_prov.load_from_path(str(tokens_css))
            Gtk.StyleContext.add_provider_for_display(
                display,
                tok_prov,
                CHROME_CSS_PRIORITY,
            )
        chrome = common_dir / "aero7_chrome.css"
        if chrome.is_file():
            prov = Gtk.CssProvider()
            prov.load_from_path(str(chrome))
            Gtk.StyleContext.add_provider_for_display(
                display,
                prov,
                CHROME_CSS_PRIORITY,
            )
            _CHROME_CSS_LOADED = True

    if extra_css_path is not None:
        load_app_css(extra_css_path)

    ensure_dynamic_glass_sync()


def make_color_icon(
    icon_name: str,
    pixel_size: int = 16,
    css_class: str = "aero7-app-icon",
    fallback: str | None = None,
) -> Gtk.Image:
    chosen = icon_name
    if fallback:
        display = Gdk.Display.get_default()
        if display is not None:
            theme = Gtk.IconTheme.get_for_display(display)
            if not theme.has_icon(icon_name):
                chosen = fallback
    img = Gtk.Image.new_from_icon_name(chosen)
    img.set_pixel_size(pixel_size)
    img.add_css_class(css_class)
    return img


def _create_uistate_controller(window: Any) -> Any | None:
    """Instantiate `UiStateMnemonicController` on `window` (lazy-resolving sibling module)."""
    cls = globals().get("UiStateMnemonicController")
    if cls is None:
        try:
            ctrl_mod = _load_sibling_module("aero7_controls")
            cls = getattr(ctrl_mod, "UiStateMnemonicController", None)
        except Exception:
            cls = None
    if cls is None:
        return None
    try:
        return cls(window)
    except Exception:
        return None


def _is_point_in_title_icon(win: Any, source_widget: Any, x: float, y: float) -> bool:
    """Return True if `(x, y)` in `source_widget` coordinates falls within `win.title_icon`."""
    icon = getattr(win, "title_icon", None)
    if icon is None or source_widget is None:
        return False
    if source_widget is icon:
        return True
    try:
        if hasattr(icon, "compute_bounds"):
            res = icon.compute_bounds(source_widget)
            if isinstance(res, tuple) and len(res) == 2 and res[0]:
                rect = res[1]
                rx = float(rect.get_x())
                ry = float(rect.get_y())
                rw = float(rect.get_width())
                rh = float(rect.get_height())
                if rw > 0.0 and rh > 0.0:
                    return rx <= float(x) <= (rx + rw) and ry <= float(y) <= (ry + rh)
    except Exception:
        pass
    try:
        if hasattr(source_widget, "translate_coordinates"):
            tr = source_widget.translate_coordinates(icon, float(x), float(y))
            if isinstance(tr, tuple) and len(tr) == 2:
                ix, iy = float(tr[0]), float(tr[1])
                iw = float(icon.get_width()) if hasattr(icon, "get_width") else 20.0
                ih = float(icon.get_height()) if hasattr(icon, "get_height") else 20.0
                if iw <= 0.0:
                    iw = 20.0
                if ih <= 0.0:
                    ih = 20.0
                return 0.0 <= ix <= iw and 0.0 <= iy <= ih
    except Exception:
        pass
    try:
        if hasattr(source_widget, "pick") and hasattr(Gtk, "PickFlags"):
            hit = source_widget.pick(float(x), float(y), Gtk.PickFlags.DEFAULT)
            cur = hit
            while cur is not None:
                if cur is icon:
                    return True
                if cur is source_widget:
                    break
                cur = cur.get_parent() if hasattr(cur, "get_parent") else None
    except Exception:
        pass
    return False


def _is_click_inside_text_entry(widget: Any, x: float, y: float) -> bool:
    """Return True if a titlebar right-click landed inside an editable text entry (so Copy/Paste works)."""
    if widget is None or not hasattr(widget, "pick") or not hasattr(Gtk, "PickFlags"):
        return False
    try:
        hit = widget.pick(float(x), float(y), Gtk.PickFlags.DEFAULT)
        cur = hit
        while cur is not None and cur is not widget:
            if isinstance(cur, (Gtk.Entry, Gtk.Text)):
                return True
            cur = cur.get_parent() if hasattr(cur, "get_parent") else None
    except Exception:
        return False
    return False


def _attach_sysmenu_popover_dblclick_guard(win: Any, pop: Any) -> None:
    """
    Attach a CAPTURE click controller on the open System Menu popover so a 2nd left-click
    hitting `title_icon` within 400ms (HTSYSMENU double-click) dismisses the menu and closes
    the window instead of being swallowed by GTK4's modal autohide grab.
    """
    try:
        gc = Gtk.GestureClick()
        gc.set_button(1)
        if hasattr(Gtk, "PropagationPhase"):
            gc.set_propagation_phase(Gtk.PropagationPhase.CAPTURE)

        def _on_pop_press(gest: Any, _n_press: int, px: float, py: float) -> None:
            last_ts = float(getattr(win, "_sysmenu_icon_press_monotonic", 0.0))
            if last_ts <= 0.0:
                return
            now = float(getattr(win, "_monotonic_fn", time.monotonic)())
            if (now - last_ts) > HTSYSMENU_DOUBLE_CLICK_SEC:
                return
            if _is_point_in_title_icon(win, pop, px, py):
                if hasattr(Gtk, "EventSequenceState"):
                    try:
                        gest.set_state(Gtk.EventSequenceState.CLAIMED)
                    except Exception:
                        pass
                win._sysmenu_icon_press_monotonic = 0.0
                win.close_system_menu()
                if getattr(win, "_show_close_button", True):
                    win.close()

        gc.connect("pressed", _on_pop_press)
        pop.add_controller(gc)
    except Exception:
        pass


_DEFID_EXCLUDED_CLASSES: frozenset[str] = frozenset(
    {
        "aero7-cap-btn",
        "close",
        "minimize",
        "maximize",
        "aero7-filedlg-crumb-btn",
        "aero7-filedlg-crumb-chevron",
        "aero7-filedlg-inline-btn",
        "aero7-filedlg-col-btn",
        "aero7-filedlg-place-btn",
        "aero7-filedlg-cmd-btn",
        "aero7-win32-combo-btn",
        "aero7-win32-combo-drop-btn",
        "aero7-split-drop",
        "aero7-split-btn-arrow",
        "aero7-split-btn-drop",
        "cp-win7-link",
        "aero7-taskdialog-expando-btn",
        "aero7-nav-btn",
        "aero7-win32-menu-row",
        "aero7-menu-row",
        "flat",
        "circular",
        "image-button",
    }
)


def _is_defid_pushbutton_widget(dialog: Any, widget: Any) -> bool:
    """
    Return True iff `widget` is a standard Win32 pushbutton eligible for `DM_SETDEFID`
    default-button transfer (excluding caption buttons, toggles, checkbuttons, links, icon buttons).
    """
    if widget is None:
        return False
    if widget is getattr(dialog, "close_button", None):
        return False
    # Exclude non-pushbutton subclasses (ToggleButton / CheckButton / MenuButton / LinkButton / SpinButton)
    excluded_types = tuple(
        t
        for t in (
            getattr(Gtk, "ToggleButton", None),
            getattr(Gtk, "CheckButton", None),
            getattr(Gtk, "MenuButton", None),
            getattr(Gtk, "LinkButton", None),
            getattr(Gtk, "SpinButton", None),
        )
        if isinstance(t, type)
    )
    if excluded_types and isinstance(widget, excluded_types):
        return False
    if not isinstance(widget, Gtk.Button):
        return False
    try:
        if hasattr(widget, "get_sensitive") and widget.get_sensitive() is False:
            return False
        if hasattr(widget, "get_visible") and widget.get_visible() is False:
            return False
    except Exception:
        pass
    # Exclude titlebar descendants
    titlebar_overlay = getattr(dialog, "titlebar_overlay", None)
    caption_wrap = getattr(dialog, "caption_wrap", None)
    try:
        cur = widget
        while cur is not None and cur is not dialog:
            if cur is titlebar_overlay or cur is caption_wrap:
                return False
            cur = cur.get_parent() if hasattr(cur, "get_parent") else None
    except Exception:
        pass
    # Exclude chrome / icon / link CSS classes
    try:
        if hasattr(widget, "has_css_class"):
            for cls in _DEFID_EXCLUDED_CLASSES:
                if widget.has_css_class(cls) is True:
                    return False
        elif hasattr(widget, "get_css_classes"):
            classes = set(widget.get_css_classes() or ())
            if classes & _DEFID_EXCLUDED_CLASSES:
                return False
    except Exception:
        pass
    return True


def _parse_menu_label_uistate(label: str, use_underline: bool = True) -> tuple[str, str, str | None, bool]:
    """Return `(plain_text, underlined_markup, mnemonic_char, has_mnemonic)` for `Win32MenuPopover`."""
    raw = str(label or "")
    if not use_underline:
        return (raw, html.escape(raw, quote=False), None, False)
    parse_fn = globals().get("parse_mnemonic_label")
    if callable(parse_fn):
        plain, markup, accel = parse_fn(raw)
        return (plain, markup, accel, accel is not None)
    disp, mnem, has_ul = parse_win32_mnemonic(raw)
    if not has_ul or not mnem:
        return (raw, html.escape(raw, quote=False), None, False)
    # Build plain & Pango underlined markup from GTK `_X` representation
    plain_parts: list[str] = []
    markup_parts: list[str] = []
    done = False
    i = 0
    n = len(disp)
    while i < n:
        if disp[i] == "_":
            if i + 1 < n and disp[i + 1] == "_":
                plain_parts.append("_")
                markup_parts.append("_")
                i += 2
                continue
            if not done and i + 1 < n and disp[i + 1].isalnum():
                ch = disp[i + 1]
                plain_parts.append(ch)
                markup_parts.append(f"<u>{html.escape(ch, quote=False)}</u>")
                done = True
                i += 2
                continue
        plain_parts.append(disp[i])
        markup_parts.append(html.escape(disp[i], quote=False))
        i += 1
    return ("".join(plain_parts), "".join(markup_parts), mnem, done)


class Aero7AppWindow(Gtk.ApplicationWindow):
    """
    Base GTK4 window giving every Aero7 utility authentic Windows 7 Ultimate chrome:
      - 9px 4-sided transparent glass bezel (7px glass + 1px outer + 1px client, ADR-0003 Win7 125% @ 100% scale)
      - 36px transparent WindowHandle titlebar with 20px color icon + luminous title
      - Flush-top zero-gap 34/34/56x24px Min/Max/Close crystal caption capsule
      - Etched double-bevel opaque client container (`self.client_box`)
    """

    def __init__(
        self,
        app: Gtk.Application,
        title: str,
        icon_name: str,
        width: int = 640,
        height: int = 480,
        show_min: bool = True,
        show_max: bool = True,
        white_client: bool = False,
        extra_css: Path | None = None,
        *,
        custom_titlebar: bool = False,
        custom_client: bool = False,
        window_css_class: str | None = None,
        add_default_window_class: bool = True,
        dwm_extended_margins: tuple[int, int, int, int] = DEFAULT_DWM_MARGINS,
        extended_glass_margins: tuple[int, int, int, int] | None = None,
        dwm_blur_behind: bool = False,
        dwm_window_flags: int = DWM_FLAG_NONE,
        dwm_corner_radius: int = DEFAULT_DWM_CORNER_RADIUS,
    ) -> None:
        ensure_aero7_css(extra_css)
        super().__init__(application=app)
        self.set_default_size(snap_logical_dimension(width), snap_logical_dimension(height))
        if add_default_window_class:
            self.add_css_class("aero7-app-window")
        if window_css_class:
            self.add_css_class(window_css_class)
        self.set_title(title)

        resolved_margins = (
            tuple(int(v) for v in extended_glass_margins)
            if extended_glass_margins is not None
            else tuple(int(v) for v in dwm_extended_margins)
        )
        self._dwm_extended_margins: tuple[int, int, int, int] = resolved_margins
        self._custom_glass_margins_specified: bool = (
            extended_glass_margins is not None or resolved_margins != DEFAULT_DWM_MARGINS
        )
        self._desktop_uri: str | None = None
        self._taskbar_urgent_active: bool = False
        self._sysmenu_icon_press_monotonic: float = 0.0
        self._monotonic_fn: Callable[[], float] = time.monotonic
        self._sysmenu_gesture_widgets: set[Any] = set()

        # Optional aero_dwm_v1 Wayland native glass hook (100% silent no-op on GNOME 49 / X11 / Windows)
        self._dwm_controller: Any = None
        ctrl_cls = getattr(_dwm_bridge_mod, "AeroDwmWindowController", None)
        mask_fn = getattr(_dwm_bridge_mod, "build_caption_button_mask", None)
        cap_mask = (
            mask_fn(minimize=bool(show_min), maximize=bool(show_max), close=True)
            if callable(mask_fn)
            else None
        )
        if ctrl_cls is not None:
            self._dwm_controller = ctrl_cls(
                self,
                extended_margins=resolved_margins,
                blur_behind=dwm_blur_behind,
                window_flags=dwm_window_flags,
                corner_radius=dwm_corner_radius,
                caption_button_mask=cap_mask,
                window_icon=icon_name,
                apply_native_glass_css=True,
            )

        _LIVE_AERO7_WINDOWS.add(self)
        if _LAST_DWM_OPAQUE_BLEND:
            try:
                self.add_css_class(DWM_OPAQUE_GLASS_CSS_CLASS)
            except Exception:
                pass

        # Reuse the process-wide GSettings instance owned by ensure_dynamic_glass_sync();
        # dynamic glass tint/opacity changes are already handled globally without duplicate per-window listeners.
        self.gsettings = _DYNAMIC_GLASS_SETTINGS if _DYNAMIC_GLASS_SETTINGS is not None else load_aero7_gsettings()
        self._gsettings_signal_ids: list[tuple[Any, int]] = []
        self._active_popover: Gtk.Popover | None = None
        self._system_menu_popover: Win32MenuPopover | None = None
        self._show_min = bool(show_min)
        self._show_max = bool(show_max)
        self._show_close_button = True
        if _DYNAMIC_GLASS_SETTINGS is None and self.gsettings is not None:
            ensure_dynamic_glass_sync(self.gsettings)
        self.connect("destroy", self._on_aero7_base_destroy)
        self.connect("notify::is-active", self._on_taskbar_active_changed)
        self.connect("map", self._on_window_map_sync_glass_margins)

        # Real Win32 WM_UPDATEUISTATE (UISF_HIDEACCEL) mnemonic controller
        self.uistate_mnemonics: Any = _create_uistate_controller(self)

        # Window-level CAPTURE gesture to catch HTSYSMENU double-click on title_icon
        # even if GTK4's modal Win32MenuPopover autohide intercepts click #2
        self._sysmenu_dblclick_gesture = Gtk.GestureClick()
        self._sysmenu_dblclick_gesture.set_button(1)
        if hasattr(Gtk, "PropagationPhase"):
            self._sysmenu_dblclick_gesture.set_propagation_phase(Gtk.PropagationPhase.CAPTURE)
        self._sysmenu_dblclick_gesture.connect("pressed", self._on_window_sysmenu_dblclick_press)
        self.add_controller(self._sysmenu_dblclick_gesture)

        # Classic Win32 Alt+Space system window menu keyboard trigger
        self._sysmenu_key_ctrl = Gtk.EventControllerKey()
        self._sysmenu_key_ctrl.connect("key-pressed", self._on_system_menu_key)
        self.add_controller(self._sysmenu_key_ctrl)

        if not custom_titlebar:
            # Top 36px transparent Aero glass titlebar (keep caption capsule outside
            # Gtk.WindowHandle so WindowHandle's 8px drag gesture never swallows Close clicks)
            self.titlebar_overlay = Gtk.Overlay()
            self.titlebar_overlay.add_css_class("aero7-app-titlebar")

            self.titlebar_handle = Gtk.WindowHandle()
            self.titlebar_handle.set_hexpand(True)
            self.titlebar_handle.set_vexpand(True)
            self.attach_titlebar_system_menu_gesture(self.titlebar_handle)
            self.titlebar_overlay.set_child(self.titlebar_handle)

            left_box = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=6)
            left_box.add_css_class("aero7-app-title-left")
            left_box.set_valign(Gtk.Align.CENTER)
            left_box.set_hexpand(True)

            self.title_icon = make_color_icon(icon_name, 20, "aero7-app-icon")
            self._title_icon_click = Gtk.GestureClick()
            self._title_icon_click.set_button(0)
            if hasattr(Gtk, "PropagationPhase"):
                self._title_icon_click.set_propagation_phase(Gtk.PropagationPhase.CAPTURE)
            self._title_icon_click.connect("pressed", self._on_title_icon_pressed)
            self.title_icon.add_controller(self._title_icon_click)
            left_box.append(self.title_icon)

            self.title_label = Gtk.Label(label=title, xalign=0.0)
            self.title_label.add_css_class("aero7-app-title")
            self.title_label.set_ellipsize(Pango.EllipsizeMode.END)
            left_box.append(self.title_label)
            self.titlebar_handle.set_child(left_box)

            cap_wrap = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=0)
            cap_wrap.add_css_class("aero7-caption-wrap")
            cap_wrap.set_halign(Gtk.Align.END)
            cap_wrap.set_valign(Gtk.Align.START)
            self.caption_wrap = cap_wrap
            self.close_button: Gtk.Button | None = None

            if show_min and show_max:
                self.win_controls = Gtk.WindowControls(side=Gtk.PackType.END)
                cap_wrap.append(self.win_controls)
            else:
                btns: list[Gtk.Button] = []
                if show_min:
                    b_min = Gtk.Button()
                    b_min.add_css_class("aero7-cap-btn")
                    b_min.set_child(Gtk.Image.new_from_icon_name("window-minimize-symbolic"))
                    b_min.connect("clicked", lambda _b: self.minimize())
                    btns.append(b_min)
                if show_max:
                    b_max = Gtk.Button()
                    b_max.add_css_class("aero7-cap-btn")
                    b_max.set_child(Gtk.Image.new_from_icon_name("window-maximize-symbolic"))
                    b_max.connect("clicked", lambda _b: self.unmaximize() if self.is_maximized() else self.maximize())
                    btns.append(b_max)
                b_close = Gtk.Button()
                b_close.add_css_class("aero7-cap-btn")
                b_close.add_css_class("close")
                b_close.set_child(Gtk.Image.new_from_icon_name("window-close-symbolic"))
                b_close.connect("clicked", lambda _b: self.close())
                self.close_button = b_close
                btns.append(b_close)

                for i, b in enumerate(btns):
                    if i == 0:
                        b.add_css_class("first")
                    if i == len(btns) - 1:
                        b.add_css_class("last")
                    else:
                        b.add_css_class("mid")
                    cap_wrap.append(b)

            self.titlebar_overlay.add_overlay(cap_wrap)
            self.set_titlebar(self.titlebar_overlay)

        if not custom_client:
            # Solid etched double-bevel client interior
            self.client_box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=0)
            self.client_box.add_css_class("aero7-app-client")
            if white_client:
                self.client_box.add_css_class("white-bg")
            self.client_box.set_hexpand(True)
            self.client_box.set_vexpand(True)
            self.set_child(self.client_box)

    def connect_gsettings_signal(
        self,
        signal_name: str,
        callback: Callable[..., Any],
        settings: Gio.Settings | None = None,
    ) -> int | None:
        """Connect a GSettings signal and track its handle for zero-leak auto-disconnect."""
        gs = settings if settings is not None else self.gsettings
        if gs is None:
            return None
        try:
            hid = gs.connect(signal_name, callback)
        except Exception:
            return None
        if hid:
            self._gsettings_signal_ids.append((gs, int(hid)))
            return int(hid)
        return None

    def disconnect_gsettings_signals(self) -> int:
        """Disconnect every GSettings signal handle registered by this window (idempotent)."""
        disconnected = 0
        handles = self._gsettings_signal_ids
        self._gsettings_signal_ids = []
        for gs, hid in handles:
            if _safe_disconnect_gsettings(gs, hid):
                disconnected += 1
        return disconnected

    def _on_aero7_glass_setting_changed(self, settings: Gio.Settings, _key: str = "") -> None:
        refresh_dynamic_glass_css(settings=settings)

    def _on_window_map_sync_glass_margins(self, *_args: Any) -> None:
        if not self._custom_glass_margins_specified or self.is_dwm_native_glass_active():
            return
        ident = resolve_window_shell_bridge_id(self)
        if ident:
            l, r, t, b = self._dwm_extended_margins
            call_shell_bridge_glass_margins(ident, l, r, t, b)

    def _on_taskbar_active_changed(self, *_args: Any) -> None:
        try:
            active = bool(self.is_active())
        except Exception:
            active = False
        if active and self._taskbar_urgent_active:
            self._taskbar_urgent_active = False
            uri = resolve_window_desktop_uri(self)
            if uri:
                emit_unity_launcher_entry_update(uri, {"urgent": False})

    def set_dwm_extended_margins(self, left: int, right: int, top: int, bottom: int) -> bool:
        """
        Update extended glass margins via `aero_dwm_v1.extend_frame_into_client_area` on aero7-dwm,
        or asynchronously via `org.aero7.ShellBridge.SetWindowGlassMargins` on GNOME Mutter.
        """
        self._dwm_extended_margins = (int(left), int(right), int(top), int(bottom))
        self._custom_glass_margins_specified = True
        dwm_ok = False
        if self._dwm_controller is not None:
            dwm_ok = bool(self._dwm_controller.set_extended_margins(left, right, top, bottom))
        if not self.is_dwm_native_glass_active():
            ident = resolve_window_shell_bridge_id(self)
            if ident:
                call_shell_bridge_glass_margins(ident, int(left), int(right), int(top), int(bottom))
        return dwm_ok

    def set_dwm_window_flags(
        self,
        *,
        always_on_top: bool | None = None,
        skip_taskbar: bool | None = None,
        disable_peek: bool | None = None,
        corner_radius: int | None = None,
    ) -> bool:
        """Update `aero_dwm_v1.set_window_flags` bitmask (no-op outside aero7-dwm)."""
        if self._dwm_controller is None:
            return False
        return bool(
            self._dwm_controller.set_window_flags(
                always_on_top=always_on_top,
                skip_taskbar=skip_taskbar,
                disable_peek=disable_peek,
                corner_radius=corner_radius,
            )
        )

    def set_dwm_blur_behind(self, enabled: bool) -> bool:
        """Toggle `aero_dwm_v1.set_blur_behind` on this window (no-op outside aero7-dwm)."""
        if self._dwm_controller is None:
            return False
        return bool(self._dwm_controller.set_blur_behind(enabled))

    def set_dwm_taskbar_progress(self, state: int, value_permille: int) -> bool:
        """Update `aero_dwm_v1(v2).set_taskbar_progress` (no-op outside aero7-dwm v2)."""
        if self._dwm_controller is None:
            return False
        return bool(self._dwm_controller.set_taskbar_progress(state, value_permille))

    def set_taskbar_progress(self, state: str, fraction: float = 0.0) -> None:
        """
        Unified dual-compositor `ITaskbarList3` progress bridge:
          - Forwards `set_progress` to `aero_dwm_v1` when running on `aero7-dwm`
          - Emits `com.canonical.Unity.LauncherEntry` `Update(desktop_uri, properties)` on session D-Bus
        """
        _canon, wire_state, permille, unity_props = build_unity_progress_properties(state, fraction)
        if self._dwm_controller is not None:
            try:
                if hasattr(self._dwm_controller, "set_progress"):
                    self._dwm_controller.set_progress(_canon, fraction)
                else:
                    self._dwm_controller.set_taskbar_progress(wire_state, permille)
            except Exception:
                pass
        uri = resolve_window_desktop_uri(self)
        if uri:
            emit_unity_launcher_entry_update(uri, unity_props)

    def flash_taskbar_window(self, count: int = 3, continuous: bool = False) -> None:
        """
        Unified dual-compositor Win32 `FlashWindowEx` bridge:
          - Forwards `flash_window(count, continuous)` to `aero_dwm_v1`
          - Emits `com.canonical.Unity.LauncherEntry` `urgent` (auto-cleared on `is-active` focus)
        """
        cnt = max(0, int(count))
        cont = bool(continuous)
        if self._dwm_controller is not None:
            try:
                self._dwm_controller.flash_window(cnt, cont)
            except Exception:
                pass
        urgent = bool(cnt > 0 or cont)
        self._taskbar_urgent_active = urgent
        uri = resolve_window_desktop_uri(self)
        if uri:
            emit_unity_launcher_entry_update(uri, {"urgent": urgent})

    def set_dwm_caption_button_mask(
        self,
        show_min: bool = True,
        show_max: bool = True,
        show_close: bool = True,
    ) -> None:
        """Forward Win7 caption button visibility bitmask (`0x01|0x02|0x04`) to `aero7_dwm_bridge`."""
        self._show_min = bool(show_min)
        self._show_max = bool(show_max)
        self._show_close_button = bool(show_close)
        mask = (0x01 if show_min else 0) | (0x02 if show_max else 0) | (0x04 if show_close else 0)
        if self._dwm_controller is not None:
            try:
                self._dwm_controller.set_caption_button_mask(mask)
            except Exception:
                pass

    def set_dwm_overlay_icon(
        self,
        icon_name: str = "",
        badge_text: str | int = "",
        *,
        badge_count: int | None = None,
    ) -> None:
        """Update taskbar overlay icon & badge count on `aero_dwm_v1` and Unity LauncherEntry."""
        if badge_count is not None:
            count_val = max(0, int(badge_count))
        elif isinstance(badge_text, int) and not isinstance(badge_text, bool):
            count_val = max(0, int(badge_text))
        else:
            raw_b = str(badge_text or "").strip()
            try:
                count_val = max(0, int(raw_b)) if raw_b else 0
            except ValueError:
                count_val = 0
        if self._dwm_controller is not None:
            try:
                self._dwm_controller.set_overlay_icon(str(icon_name or ""), count_val)
            except Exception:
                pass
        uri = resolve_window_desktop_uri(self)
        if uri:
            emit_unity_launcher_entry_update(
                uri,
                {"count": count_val, "count-visible": count_val > 0},
            )

    def set_dwm_thumbnail_clip(self, x: int, y: int, width: int, height: int) -> None:
        """Forward taskbar thumbnail clip rect to `aero_dwm_v1(v2).set_thumbnail_clip`."""
        if self._dwm_controller is not None:
            try:
                self._dwm_controller.set_thumbnail_clip(int(x), int(y), int(width), int(height))
            except Exception:
                pass

    def flash_dwm_window(self, count: int = 3, continuous: bool = False) -> bool:
        """Pulse Superbar tile via `aero_dwm_v1(v2).flash_window` (no-op outside aero7-dwm v2)."""
        if self._dwm_controller is None:
            return False
        return bool(self._dwm_controller.flash_window(count, continuous))

    def attach_titlebar_system_menu_gesture(self, widget: Gtk.Widget) -> None:
        """Attach right-click Win32 System Menu gesture cleanly to any custom `titlebar_handle`."""
        if widget is None or widget in self._sysmenu_gesture_widgets:
            return
        self._sysmenu_gesture_widgets.add(widget)
        gest = Gtk.GestureClick()
        gest.set_button(3)
        if hasattr(Gtk, "PropagationPhase"):
            gest.set_propagation_phase(Gtk.PropagationPhase.CAPTURE)
        gest.connect("pressed", self._on_titlebar_right_clicked)
        widget.add_controller(gest)
        self._titlebar_rclick = gest

    def is_dwm_native_glass_active(self) -> bool:
        """Return True iff this window is actively bound to `aero7-dwm` via `aero_dwm_v1`."""
        return bool(self._dwm_controller is not None and self._dwm_controller.is_bound)

    def _on_aero7_base_destroy(self, *_args: Any) -> None:
        if self._dwm_controller is not None:
            self._dwm_controller.detach()
        if getattr(self, "uistate_mnemonics", None) is not None:
            try:
                self.uistate_mnemonics.destroy()
            except Exception:
                pass
        self.disconnect_gsettings_signals()
        self.close_system_menu()
        if self._active_popover is not None:
            try:
                self._active_popover.popdown()
                self._active_popover.unparent()
            except Exception:
                pass
            self._active_popover = None

    def _on_window_sysmenu_dblclick_press(
        self,
        gesture: Gtk.GestureClick,
        _n_press: int,
        x: float,
        y: float,
    ) -> None:
        if self._system_menu_popover is None or self._sysmenu_icon_press_monotonic <= 0.0:
            return
        now = float(self._monotonic_fn())
        if (now - self._sysmenu_icon_press_monotonic) > HTSYSMENU_DOUBLE_CLICK_SEC:
            return
        if _is_point_in_title_icon(self, self, x, y):
            if hasattr(Gtk, "EventSequenceState"):
                try:
                    gesture.set_state(Gtk.EventSequenceState.CLAIMED)
                except Exception:
                    pass
            self._sysmenu_icon_press_monotonic = 0.0
            self.close_system_menu()
            self.close()

    def _on_title_icon_pressed(
        self,
        gesture: Gtk.GestureClick,
        n_press: int,
        _x: float,
        _y: float,
    ) -> None:
        """Classic Win32 HTSYSMENU titlebar icon: single click toggles system menu, double-click (<=400ms) closes."""
        try:
            button = int(gesture.get_current_button())
        except Exception:
            button = 1
        now = float(self._monotonic_fn())
        elapsed = now - self._sysmenu_icon_press_monotonic
        is_dbl = button == 1 and (
            n_press >= 2
            or (self._sysmenu_icon_press_monotonic > 0.0 and elapsed <= HTSYSMENU_DOUBLE_CLICK_SEC)
        )
        if is_dbl:
            if hasattr(Gtk, "EventSequenceState"):
                try:
                    gesture.set_state(Gtk.EventSequenceState.CLAIMED)
                except Exception:
                    pass
            self._sysmenu_icon_press_monotonic = 0.0
            self.close_system_menu()
            self.close()
        elif button == 1 and n_press == 1:
            if hasattr(Gtk, "EventSequenceState"):
                try:
                    gesture.set_state(Gtk.EventSequenceState.CLAIMED)
                except Exception:
                    pass
            if self._system_menu_popover is not None:
                self._sysmenu_icon_press_monotonic = 0.0
                self.close_system_menu()
            else:
                self._sysmenu_icon_press_monotonic = now
                self.open_system_menu(focus_first=False)
        elif button == 3 and n_press == 1:
            if hasattr(Gtk, "EventSequenceState"):
                try:
                    gesture.set_state(Gtk.EventSequenceState.CLAIMED)
                except Exception:
                    pass
            self._sysmenu_icon_press_monotonic = 0.0
            self.open_system_menu(focus_first=False)

    def _on_titlebar_right_clicked(
        self,
        gesture: Gtk.GestureClick,
        n_press: int,
        x: float,
        y: float,
    ) -> None:
        """Classic Win32 right-click on titlebar opens the window system menu (preserving text entry right-click)."""
        if n_press != 1:
            return
        try:
            target_w = gesture.get_widget() if hasattr(gesture, "get_widget") else None
        except Exception:
            target_w = None
        if _is_click_inside_text_entry(target_w, x, y):
            return
        if hasattr(Gtk, "EventSequenceState"):
            try:
                gesture.set_state(Gtk.EventSequenceState.CLAIMED)
            except Exception:
                pass
        self.open_system_menu(focus_first=False, point=(x, y))

    def _on_system_menu_key(
        self,
        _ctrl: Gtk.EventControllerKey,
        keyval: int,
        _keycode: int,
        state: Gdk.ModifierType,
    ) -> bool:
        """Open the classic Win32 system window menu on Alt+Space."""
        key_space = getattr(Gdk, "KEY_space", 0x020)
        if keyval != key_space:
            return False
        mod_type = getattr(Gdk, "ModifierType", None)
        if mod_type is None:
            return False
        alt_mask = int(getattr(mod_type, "ALT_MASK", 0))
        ctrl_mask = int(getattr(mod_type, "CONTROL_MASK", 0))
        super_mask = int(getattr(mod_type, "SUPER_MASK", 0))
        state_i = int(state)
        if (state_i & alt_mask) and not (state_i & (ctrl_mask | super_mask)):
            self.open_system_menu(focus_first=True)
            return True
        return False

    def _begin_system_window_move(self) -> None:
        """Best-effort native window move trigger from the system menu."""
        try:
            surface = self.get_surface()
            display = self.get_display()
            seat = display.get_default_seat() if display is not None else None
            pointer = seat.get_pointer() if seat is not None else None
            if surface is not None and pointer is not None and hasattr(surface, "begin_move"):
                surface.begin_move(pointer, 1, 24.0, 16.0, Gdk.CURRENT_TIME)
        except Exception:
            pass

    def _begin_system_window_resize(self) -> None:
        """Best-effort native window resize trigger from the system menu."""
        try:
            surface = self.get_surface()
            display = self.get_display()
            seat = display.get_default_seat() if display is not None else None
            pointer = seat.get_pointer() if seat is not None else None
            if surface is not None and pointer is not None and hasattr(surface, "begin_resize"):
                edge = getattr(Gdk.SurfaceEdge, "SOUTH_EAST", None)
                if edge is not None:
                    surface.begin_resize(edge, pointer, 1, float(self.get_width()), float(self.get_height()), Gdk.CURRENT_TIME)
        except Exception:
            pass

    def close_system_menu(self) -> None:
        """Dismiss and unparent any open Alt+Space system window menu."""
        pop = self._system_menu_popover
        self._system_menu_popover = None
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

    def open_system_menu(
        self,
        *,
        focus_first: bool = True,
        point: tuple[float, float] | None = None,
    ) -> Win32MenuPopover:
        """Open the classic Windows 7 Alt+Space system window menu anchored at top-left titlebar or pointer."""
        self.close_system_menu()
        lang = detect_theme_language(self.gsettings)
        labels = _SYSTEM_MENU_LABELS.get(lang, _SYSTEM_MENU_LABELS["en"])

        anchor: Gtk.Widget | None = getattr(self, "title_icon", None)
        use_point = point is not None
        if use_point:
            anchor = getattr(self, "titlebar_handle", None) or getattr(self, "titlebar_overlay", None) or self.get_titlebar() or self
        elif anchor is None:
            anchor = getattr(self, "titlebar_overlay", None) or self.get_titlebar() or self.get_child() or self
            use_point = True

        pop = Win32MenuPopover(
            anchor,
            extra_class="aero7-system-window-menu",
            min_width=176,
            show_accels=bool(focus_first),
        )
        _attach_sysmenu_popover_dblclick_guard(self, pop)
        pop.set_position(Gtk.PositionType.BOTTOM)
        pop.set_halign(Gtk.Align.START)

        try:
            is_max = bool(self.is_maximized())
        except Exception:
            is_max = False
        try:
            is_fs = bool(self.is_fullscreen())
        except Exception:
            is_fs = False
        try:
            is_resizable = bool(self.get_resizable())
        except Exception:
            is_resizable = True

        def _do_restore() -> None:
            if is_fs:
                self.unfullscreen()
            if is_max:
                self.unmaximize()

        pop.add_item(
            labels["restore"],
            _do_restore,
            icon_name="window-restore-symbolic",
            sensitive=(is_max or is_fs),
        )
        pop.add_item(
            labels["move"],
            self._begin_system_window_move,
            sensitive=(not is_max and not is_fs),
        )
        pop.add_item(
            labels["size"],
            self._begin_system_window_resize,
            sensitive=(not is_max and not is_fs and is_resizable),
        )
        pop.add_item(
            labels["minimize"],
            self.minimize,
            icon_name="window-minimize-symbolic",
            sensitive=self._show_min,
        )
        pop.add_item(
            labels["maximize"],
            self.maximize,
            icon_name="window-maximize-symbolic",
            sensitive=(self._show_max and not is_max and not is_fs),
        )
        pop.add_separator()
        pop.add_item(
            labels["close"],
            self.close,
            icon_name="window-close-symbolic",
            shortcut="Alt+F4",
            bold=True,
        )
        self.populate_system_menu_extras(pop)

        self._system_menu_popover = pop

        def _on_sys_closed(_p: Gtk.Popover) -> None:
            if self._system_menu_popover is pop:
                self._system_menu_popover = None
            try:
                if pop.get_parent() is not None:
                    pop.unparent()
            except Exception:
                pass

        pop.connect("closed", _on_sys_closed)
        if use_point:
            px, py = point if point is not None else (8.0, 34.0)
            pop.popup_at(px, py)
        else:
            pop.popup()
        if focus_first:
            pop.focus_first_item()
        return pop

    def populate_system_menu_extras(self, pop: Win32MenuPopover) -> None:
        """Virtual hook for subclasses (e.g., Command Prompt) to append Win32 system menu entries."""
        _ = pop

    def set_aero_title(self, title: str) -> None:
        self.set_title(title)
        lbl = getattr(self, "title_label", None)
        if lbl is not None:
            lbl.set_text(title)

    def make_popover(self, parent: Gtk.Widget) -> Gtk.Popover:
        if self._active_popover is not None:
            try:
                self._active_popover.popdown()
                self._active_popover.unparent()
            except Exception:
                pass
        pop = Gtk.Popover()
        pop.add_css_class("aero7-popover")
        pop.set_has_arrow(False)
        pop.set_parent(parent)
        self._active_popover = pop
        return pop

    def add_menu_row(
        self,
        box: Gtk.Box,
        label: str,
        callback: Callable[[], Any],
        pop: Gtk.Popover,
        active: bool = False,
        shortcut: str = "",
        checked: bool | None = None,
    ) -> None:
        btn = Gtk.Button()
        btn.add_css_class("aero7-menu-row")
        if active:
            btn.add_css_class("active-mode")
        row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
        prefix = ""
        if checked is True:
            prefix = "✓ "
        elif checked is False:
            prefix = "   "
        lbl = Gtk.Label(label=f"{prefix}{label}", xalign=0.0)
        lbl.set_hexpand(True)
        row.append(lbl)
        if shortcut:
            sl = Gtk.Label(label=shortcut, xalign=1.0)
            sl.add_css_class("aero7-menu-shortcut")
            row.append(sl)
        btn.set_child(row)
        btn.connect("clicked", lambda _b: (pop.popdown(), callback()))
        box.append(btn)


_PROPSHEET_BUTTON_LABELS: dict[str, dict[str, str]] = {
    "en": {
        "ok": "OK",
        "cancel": "Cancel",
        "apply": "_Apply",
    },
    "zh-CN": {
        "ok": "确定",
        "cancel": "取消",
        "apply": "应用(A)",
    },
    "zh-TW": {
        "ok": "確定",
        "cancel": "取消",
        "apply": "套用(A)",
    },
    "ja": {
        "ok": "OK",
        "cancel": "キャンセル",
        "apply": "適用(A)",
    },
    "ko": {
        "ok": "확인",
        "cancel": "취소",
        "apply": "적용(A)",
    },
}


_SYSTEM_MENU_LABELS: dict[str, dict[str, str]] = {
    "en": {
        "restore": "_Restore",
        "move": "_Move",
        "size": "_Size",
        "minimize": "Mi_nimize",
        "maximize": "Ma_ximize",
        "close": "_Close",
    },
    "zh-CN": {
        "restore": "还原(_R)",
        "move": "移动(_M)",
        "size": "大小(_S)",
        "minimize": "最小化(_N)",
        "maximize": "最大化(_X)",
        "close": "关闭(_C)",
    },
    "zh-TW": {
        "restore": "還原(_R)",
        "move": "移動(_M)",
        "size": "大小(_S)",
        "minimize": "最小化(_N)",
        "maximize": "最大化(_X)",
        "close": "關閉(_C)",
    },
    "ja": {
        "restore": "元のサイズに戻す(_R)",
        "move": "移動(_M)",
        "size": "サイズ変更(_S)",
        "minimize": "最小化(_N)",
        "maximize": "最大化(_X)",
        "close": "閉じる(_C)",
    },
    "ko": {
        "restore": "이전 크기로(_R)",
        "move": "이동(_M)",
        "size": "크기 조정(_S)",
        "minimize": "최소화(_N)",
        "maximize": "최대화(_X)",
        "close": "닫기(_C)",
    },
}

_WIN32_PAREN_MNEMONIC_RE = re.compile(r"\(([A-Za-z0-9])\)(?=\s*(?:\.\.\.|…)?\s*$)")


def parse_win32_mnemonic(label: str) -> tuple[str, str | None, bool]:
    """
    Parse a Win32 or GTK menu label for an underlined mnemonic letter.

    Supports both `_X` (`_Open`, `E_xit`, `打开(_O)`) and parenthesized `(X)`
    (`Close (C)`, `退出(X)`, `另存为(A)...`), honoring `__` as a literal `_`.
    Returns `(display_label, lowercase_mnemonic_or_None, use_underline)`.
    """
    if not label:
        return ("", None, False)
    i = 0
    n = len(label)
    while i < n:
        if label[i] == "_":
            if i + 1 < n and label[i + 1] == "_":
                i += 2
                continue
            if i + 1 < n and label[i + 1].isalnum():
                return (label, label[i + 1].lower(), True)
        i += 1

    m = _WIN32_PAREN_MNEMONIC_RE.search(label)
    if m:
        ch = m.group(1)
        prefix = label[: m.start()].replace("_", "__")
        suffix = label[m.end() :].replace("_", "__")
        return (f"{prefix}(_{ch}){suffix}", ch.lower(), True)

    return (label, None, False)


def _keyval_to_mnemonic_char(keyval: int) -> str:
    """Convert a GDK keyval into a lowercase alphanumeric mnemonic key, or ''."""
    try:
        uni = int(Gdk.keyval_to_unicode(keyval))
        if uni > 0:
            ch = chr(uni)
            if ch.isalnum():
                return ch.lower()
    except Exception:
        pass
    if 0x30 <= keyval <= 0x39 or 0x41 <= keyval <= 0x5A or 0x61 <= keyval <= 0x7A:
        return chr(keyval).lower()
    return ""


class Win32MenuPopover(Gtk.Popover):
    """
    Reusable authentic Windows 7 Win32 context / dropdown menu popover:
      - Arrowless, 0px outer corner radius, #F0F0F0 surface, 1px solid #979797 frame
      - Fixed 24px left icon/check/radio gutter + #E2E3E3 / #FFFFFF double-etched vertical rule
      - Ice-blue hover capsule (#DCECFD -> #C2DCFD, 1px #7DA2CE border + inner white bevel)
      - Full keyboard navigation: Up/Down/Home/End across enabled items (skipping separators
        and disabled rows), Right opens submenu, Left/Escape closes submenu, underlined `_X`
        and `(X)` mnemonic activation
      - Diagonal hover grace timer (220ms GLib.timeout_add, tracked & cleaned on close/destroy)
        preventing open submenus from collapsing when moving pointer diagonally across siblings
    """

    SUBMENU_HOVER_GRACE_MS = 220

    def __init__(
        self,
        anchor: Gtk.Widget,
        *,
        extra_class: str = "",
        min_width: int = 160,
        show_accels: bool = False,
    ) -> None:
        super().__init__()
        self._anchor = anchor
        self._min_width = max(0, int(min_width))
        self._show_accels: bool = bool(show_accels)
        self._parent_menu: Win32MenuPopover | None = None
        self._active_submenu: Win32MenuPopover | None = None
        self._active_submenu_btn: Gtk.Button | None = None
        self._menu_entries: list[dict[str, Any]] = []
        self._focused_btn: Gtk.Button | None = None
        self._submenu_close_timer_id: int = 0
        self._pointer_inside: bool = False
        self._on_navigate_left: Callable[[], bool] | None = None
        self._on_navigate_right: Callable[[], bool] | None = None

        self.set_has_arrow(False)
        self.set_halign(Gtk.Align.START)
        self.add_css_class("aero7-popover")
        self.add_css_class("aero7-win32-menu")
        for cls in (extra_class or "").split():
            self.add_css_class(cls)

        self.menu_box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=0)
        self.menu_box.add_css_class("aero7-win32-menu-box")
        if self._min_width > 0:
            self.menu_box.set_size_request(self._min_width, -1)
        self.set_child(self.menu_box)

        # Track pointer presence inside this popover for diagonal submenu hover grace
        pop_mot = Gtk.EventControllerMotion()
        pop_mot.connect("enter", self._on_popover_pointer_enter)
        pop_mot.connect("leave", self._on_popover_pointer_leave)
        self.add_controller(pop_mot)

        # Full Win32 keyboard navigation & mnemonic controller
        self._key_ctrl = Gtk.EventControllerKey()
        self._key_ctrl.connect("key-pressed", self._on_key_pressed)
        self.add_controller(self._key_ctrl)

        if anchor is not None:
            self.set_parent(anchor)

        self.connect("closed", self._on_closed)
        self.connect("destroy", self._on_destroy)

    @property
    def show_accels(self) -> bool:
        return self._show_accels

    def set_show_accels(self, visible: bool) -> None:
        """Toggle Win32 `UISF_HIDEACCEL` mnemonic underlines across all items & open submenus."""
        flag = bool(visible)
        self._show_accels = flag
        for entry in self._menu_entries:
            lbl = entry.get("label_widget")
            if lbl is None:
                continue
            try:
                if flag and entry.get("has_underline"):
                    lbl.set_markup(entry["underlined_markup"])
                else:
                    lbl.set_text(entry["plain_text"])
            except Exception:
                pass
        if self._active_submenu is not None:
            self._active_submenu.set_show_accels(flag)

    def set_horizontal_nav_callbacks(
        self,
        on_left: Callable[[], bool] | None,
        on_right: Callable[[], bool] | None,
    ) -> None:
        """Register optional sibling menu bar Left/Right callbacks (used by Win32MenuBarController)."""
        self._on_navigate_left = on_left
        self._on_navigate_right = on_right

    def _on_popover_pointer_enter(self, *_args: Any) -> None:
        self._pointer_inside = True
        self._cancel_ancestor_grace_timers()

    def _on_popover_pointer_leave(self, *_args: Any) -> None:
        self._pointer_inside = False

    def _is_pointer_inside_tree(self) -> bool:
        if self._pointer_inside:
            return True
        if self._active_submenu is not None:
            return self._active_submenu._is_pointer_inside_tree()
        return False

    def _cancel_submenu_grace_timer(self) -> None:
        if self._submenu_close_timer_id:
            try:
                GLib.source_remove(self._submenu_close_timer_id)
            except Exception:
                pass
            self._submenu_close_timer_id = 0

    def _cancel_ancestor_grace_timers(self) -> None:
        cur: Win32MenuPopover | None = self._parent_menu
        while cur is not None:
            cur._cancel_submenu_grace_timer()
            cur = cur._parent_menu

    def _schedule_submenu_close(
        self,
        after_close: Callable[[], Any] | None = None,
    ) -> None:
        """Defer collapsing an open submenu by 220ms so diagonal pointer motion lands safely."""
        self._cancel_submenu_grace_timer()

        def _on_grace_timeout() -> bool:
            self._submenu_close_timer_id = 0
            sub = self._active_submenu
            if sub is not None and sub._is_pointer_inside_tree():
                return False
            self.close_submenus()
            if after_close is not None:
                after_close()
            return False

        self._submenu_close_timer_id = int(
            GLib.timeout_add(self.SUBMENU_HOVER_GRACE_MS, _on_grace_timeout)
        )

    def _enabled_entries(self) -> list[dict[str, Any]]:
        out: list[dict[str, Any]] = []
        for entry in self._menu_entries:
            btn = entry["button"]
            try:
                if not btn.get_sensitive() or not btn.get_visible():
                    continue
            except Exception:
                if not entry.get("sensitive", True):
                    continue
            out.append(entry)
        return out

    def get_enabled_items(self) -> list[Gtk.Button]:
        """Return enabled, visible menu item buttons (excluding separators and disabled items)."""
        return [entry["button"] for entry in self._enabled_entries()]

    def _current_focused_entry(self) -> dict[str, Any] | None:
        enabled = self._enabled_entries()
        if self._focused_btn is not None:
            for entry in enabled:
                if entry["button"] is self._focused_btn:
                    return entry
        for entry in enabled:
            try:
                if entry["button"].has_focus():
                    self._focused_btn = entry["button"]
                    return entry
            except Exception:
                pass
        return None

    def _focus_entry(self, entry: dict[str, Any]) -> bool:
        btn = entry["button"]
        self._focused_btn = btn
        try:
            btn.grab_focus()
        except Exception:
            pass
        return True

    def focus_first_item(self) -> bool:
        """Move keyboard focus to the first enabled item in the menu."""
        enabled = self._enabled_entries()
        if not enabled:
            return False
        return self._focus_entry(enabled[0])

    def focus_last_item(self) -> bool:
        """Move keyboard focus to the last enabled item in the menu."""
        enabled = self._enabled_entries()
        if not enabled:
            return False
        return self._focus_entry(enabled[-1])

    def move_focus(self, delta: int) -> bool:
        """Move focus up/down across enabled items, wrapping cleanly and skipping separators/disabled."""
        enabled = self._enabled_entries()
        if not enabled:
            return False
        cur = self._current_focused_entry()
        if cur is None:
            target = enabled[0] if delta >= 0 else enabled[-1]
            return self._focus_entry(target)
        idx = enabled.index(cur)
        nxt = (idx + delta) % len(enabled)
        return self._focus_entry(enabled[nxt])

    def _activate_entry(self, entry: dict[str, Any]) -> bool:
        if entry["is_submenu"] and entry["open_submenu"] is not None:
            entry["open_submenu"](True)
            return True
        cb = entry.get("callback")
        self._dismiss_hierarchy()
        if cb is not None:
            cb()
        return True

    def activate_mnemonic(self, char: str) -> bool:
        """Activate (or cycle through) enabled menu rows matching underlined mnemonic `char`."""
        ch = (char or "").strip().lower()
        if not ch:
            return False
        enabled = self._enabled_entries()
        matches = [e for e in enabled if e.get("mnemonic") == ch]
        if not matches:
            return False
        if len(matches) == 1:
            self._focus_entry(matches[0])
            return self._activate_entry(matches[0])
        cur = self._current_focused_entry()
        if cur in matches:
            nxt_idx = (matches.index(cur) + 1) % len(matches)
            return self._focus_entry(matches[nxt_idx])
        return self._focus_entry(matches[0])

    def _close_self_submenu_and_restore_focus(self) -> bool:
        parent = self._parent_menu
        if parent is None:
            return False
        trigger_btn = parent._active_submenu_btn
        parent.close_submenus()
        if trigger_btn is not None:
            parent._focused_btn = trigger_btn
            try:
                trigger_btn.grab_focus()
            except Exception:
                pass
        return True

    def _on_key_pressed(
        self,
        _ctrl: Gtk.EventControllerKey,
        keyval: int,
        _keycode: int,
        state: Gdk.ModifierType,
    ) -> bool:
        key_down = getattr(Gdk, "KEY_Down", 0xFF54)
        key_kp_down = getattr(Gdk, "KEY_KP_Down", 0xFF99)
        key_up = getattr(Gdk, "KEY_Up", 0xFF52)
        key_kp_up = getattr(Gdk, "KEY_KP_Up", 0xFF97)
        key_home = getattr(Gdk, "KEY_Home", 0xFF50)
        key_kp_home = getattr(Gdk, "KEY_KP_Home", 0xFF95)
        key_end = getattr(Gdk, "KEY_End", 0xFF57)
        key_kp_end = getattr(Gdk, "KEY_KP_End", 0xFF9C)
        key_right = getattr(Gdk, "KEY_Right", 0xFF53)
        key_kp_right = getattr(Gdk, "KEY_KP_Right", 0xFF98)
        key_left = getattr(Gdk, "KEY_Left", 0xFF51)
        key_kp_left = getattr(Gdk, "KEY_KP_Left", 0xFF96)
        key_escape = getattr(Gdk, "KEY_Escape", 0xFF1B)
        key_return = getattr(Gdk, "KEY_Return", 0xFF0D)
        key_kp_enter = getattr(Gdk, "KEY_KP_Enter", 0xFF8D)
        key_space = getattr(Gdk, "KEY_space", 0x020)

        if keyval in (key_down, key_kp_down):
            return self.move_focus(1)
        if keyval in (key_up, key_kp_up):
            return self.move_focus(-1)
        if keyval in (key_home, key_kp_home):
            return self.focus_first_item()
        if keyval in (key_end, key_kp_end):
            return self.focus_last_item()

        if keyval in (key_right, key_kp_right):
            cur = self._current_focused_entry()
            if cur is not None and cur["is_submenu"] and cur["open_submenu"] is not None:
                cur["open_submenu"](True)
                return True
            if self._on_navigate_right is not None:
                return bool(self._on_navigate_right())
            return False

        if keyval in (key_left, key_kp_left):
            if self._parent_menu is not None:
                return self._close_self_submenu_and_restore_focus()
            if self._on_navigate_left is not None:
                return bool(self._on_navigate_left())
            return False

        if keyval == key_escape:
            if self._parent_menu is not None:
                return self._close_self_submenu_and_restore_focus()
            self.close_submenus()
            self.popdown()
            return True

        if keyval in (key_return, key_kp_enter, key_space):
            cur = self._current_focused_entry()
            if cur is not None:
                return self._activate_entry(cur)
            return False

        # Underlined mnemonic letter activation (bare key or Alt+key; ignore Ctrl/Super)
        mod_type = getattr(Gdk, "ModifierType", None)
        ctrl_mask = int(getattr(mod_type, "CONTROL_MASK", 0)) if mod_type else 0
        super_mask = int(getattr(mod_type, "SUPER_MASK", 0)) if mod_type else 0
        if not (int(state) & (ctrl_mask | super_mask)):
            ch = _keyval_to_mnemonic_char(keyval)
            if ch and self.activate_mnemonic(ch):
                return True

        return False

    def _build_gutter(
        self,
        *,
        icon_name: str | None = None,
        checked: bool = False,
        radio: bool = False,
    ) -> Gtk.Box:
        gutter = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=0)
        gutter.add_css_class("aero7-menu-gutter")
        gutter.set_size_request(25, 22)
        gutter.set_hexpand(False)
        gutter.set_halign(Gtk.Align.START)
        gutter.set_valign(Gtk.Align.CENTER)

        if checked:
            badge = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=0)
            badge.add_css_class("aero7-menu-check-badge")
            badge.set_size_request(20, 20)
            badge.set_hexpand(True)
            badge.set_halign(Gtk.Align.CENTER)
            badge.set_valign(Gtk.Align.CENTER)
            if icon_name:
                ico = make_color_icon(icon_name, 16, "aero7-menu-icon")
                ico.set_hexpand(True)
                ico.set_vexpand(True)
                ico.set_halign(Gtk.Align.CENTER)
                ico.set_valign(Gtk.Align.CENTER)
                badge.append(ico)
            else:
                glyph = Gtk.Label(label="●" if radio else "✓")
                glyph.add_css_class("aero7-menu-radio-glyph" if radio else "aero7-menu-check-glyph")
                glyph.set_hexpand(True)
                glyph.set_vexpand(True)
                glyph.set_xalign(0.5)
                glyph.set_halign(Gtk.Align.CENTER)
                glyph.set_valign(Gtk.Align.CENTER)
                badge.append(glyph)
            gutter.append(badge)
        elif icon_name:
            ico = make_color_icon(icon_name, 16, "aero7-menu-icon")
            ico.set_hexpand(True)
            ico.set_halign(Gtk.Align.CENTER)
            ico.set_valign(Gtk.Align.CENTER)
            gutter.append(ico)

        return gutter

    def add_item(
        self,
        label: str,
        callback: Callable[[], Any] | None = None,
        *,
        icon_name: str | None = None,
        shortcut: str = "",
        sensitive: bool = True,
        checked: bool = False,
        radio: bool = False,
        bold: bool = False,
        on_hover: Callable[[], Any] | None = None,
        use_underline: bool = True,
    ) -> Gtk.Button:
        plain_text, underlined_markup, mnemonic, has_underline = _parse_menu_label_uistate(
            label,
            use_underline=use_underline,
        )

        btn = Gtk.Button()
        btn.add_css_class("aero7-menu-row")
        btn.add_css_class("aero7-win32-menu-row")
        if bold:
            btn.add_css_class("active-mode")
            btn.add_css_class("is-bold")
        btn.set_sensitive(bool(sensitive))
        btn.set_focus_on_click(False)

        row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=0)
        row.append(self._build_gutter(icon_name=icon_name, checked=checked, radio=radio))

        lbl = Gtk.Label(xalign=0.0)
        if self._show_accels and has_underline:
            lbl.set_markup(underlined_markup)
        else:
            lbl.set_text(plain_text)
        lbl.add_css_class("aero7-menu-label")
        lbl.set_hexpand(True)
        row.append(lbl)

        if shortcut:
            sl = Gtk.Label(label=shortcut, xalign=1.0)
            sl.add_css_class("aero7-menu-shortcut")
            row.append(sl)

        btn.set_child(row)

        mot = Gtk.EventControllerMotion()

        def _on_enter(*_args: Any) -> None:
            self._pointer_inside = True
            self._cancel_ancestor_grace_timers()
            if btn.get_sensitive():
                self._focused_btn = btn
            if self._active_submenu is not None:
                self._schedule_submenu_close(after_close=on_hover)
            else:
                self._cancel_submenu_grace_timer()
                if on_hover is not None:
                    on_hover()

        mot.connect("enter", _on_enter)
        btn.add_controller(mot)

        if sensitive and callback is not None:
            def _on_clicked(_btn: Gtk.Button, cb: Callable[[], Any] = callback) -> None:
                self._dismiss_hierarchy()
                cb()

            btn.connect("clicked", _on_clicked)

        self._menu_entries.append(
            {
                "button": btn,
                "label": label,
                "label_widget": lbl,
                "plain_text": plain_text,
                "underlined_markup": underlined_markup,
                "has_underline": has_underline,
                "mnemonic": mnemonic,
                "sensitive": bool(sensitive),
                "is_submenu": False,
                "open_submenu": None,
                "callback": callback if sensitive else None,
            }
        )
        self.menu_box.append(btn)
        return btn

    def add_submenu(
        self,
        label: str,
        builder: Callable[[Win32MenuPopover], None],
        *,
        icon_name: str | None = None,
        sensitive: bool = True,
        use_underline: bool = True,
    ) -> Gtk.Button:
        plain_text, underlined_markup, mnemonic, has_underline = _parse_menu_label_uistate(
            label,
            use_underline=use_underline,
        )

        btn = Gtk.Button()
        btn.add_css_class("aero7-menu-row")
        btn.add_css_class("aero7-win32-menu-row")
        btn.add_css_class("aero7-win32-submenu-trigger")
        btn.set_sensitive(bool(sensitive))
        btn.set_focus_on_click(False)

        row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=0)
        row.append(self._build_gutter(icon_name=icon_name))

        lbl = Gtk.Label(xalign=0.0)
        if self._show_accels and has_underline:
            lbl.set_markup(underlined_markup)
        else:
            lbl.set_text(plain_text)
        lbl.add_css_class("aero7-menu-label")
        lbl.set_hexpand(True)
        row.append(lbl)

        arr = Gtk.Label(label="▸", xalign=1.0)
        arr.add_css_class("aero7-menu-subarrow")
        row.append(arr)

        btn.set_child(row)

        def _open_submenu(focus_first: bool = False) -> None:
            if not btn.get_sensitive():
                return
            self._cancel_submenu_grace_timer()
            if self._active_submenu_btn is btn and self._active_submenu is not None:
                if focus_first:
                    self._active_submenu.focus_first_item()
                return
            self.close_submenus()
            sub_min_w = max(140, self._min_width - 16) if self._min_width > 0 else 140
            sub = Win32MenuPopover(
                btn,
                extra_class="aero7-submenu-popover",
                min_width=sub_min_w,
                show_accels=bool(self._show_accels or focus_first),
            )
            sub._parent_menu = self
            sub.set_autohide(False)
            sub.set_position(Gtk.PositionType.RIGHT)

            try:
                builder(sub)
            except Exception:
                try:
                    if sub.get_parent() is not None:
                        sub.unparent()
                except Exception:
                    pass
                raise

            self._active_submenu = sub
            self._active_submenu_btn = btn
            btn.add_css_class("submenu-open")
            sub.popup()
            if focus_first:
                sub.focus_first_item()

        mot = Gtk.EventControllerMotion()

        def _on_sub_enter(*_args: Any) -> None:
            self._pointer_inside = True
            self._cancel_ancestor_grace_timers()
            if btn.get_sensitive():
                self._focused_btn = btn
            if self._active_submenu_btn is btn and self._active_submenu is not None:
                self._cancel_submenu_grace_timer()
                return
            if self._active_submenu is not None:
                self._schedule_submenu_close(after_close=lambda: _open_submenu(False))
            else:
                _open_submenu(False)

        mot.connect("enter", _on_sub_enter)
        btn.add_controller(mot)
        if sensitive:
            btn.connect("clicked", lambda _b: _open_submenu(False))

        self._menu_entries.append(
            {
                "button": btn,
                "label": label,
                "label_widget": lbl,
                "plain_text": plain_text,
                "underlined_markup": underlined_markup,
                "has_underline": has_underline,
                "mnemonic": mnemonic,
                "sensitive": bool(sensitive),
                "is_submenu": True,
                "open_submenu": _open_submenu,
                "callback": None,
            }
        )
        self.menu_box.append(btn)
        return btn

    def add_separator(self) -> None:
        sep = Gtk.Separator(orientation=Gtk.Orientation.HORIZONTAL)
        sep.add_css_class("aero7-menu-sep")
        sep.add_css_class("aero7-win32-menu-sep")
        self.menu_box.append(sep)

    def close_submenus(self) -> None:
        self._cancel_submenu_grace_timer()
        sub = self._active_submenu
        btn = self._active_submenu_btn
        self._active_submenu = None
        self._active_submenu_btn = None
        if btn is not None:
            try:
                btn.remove_css_class("submenu-open")
            except Exception:
                pass
        if sub is not None:
            sub.close_submenus()
            try:
                sub.popdown()
            except Exception:
                pass
            try:
                if sub.get_parent() is not None:
                    sub.unparent()
            except Exception:
                pass

    def _dismiss_hierarchy(self) -> None:
        root: Win32MenuPopover = self
        while root._parent_menu is not None:
            root = root._parent_menu
        root.close_submenus()
        try:
            root.popdown()
        except Exception:
            pass

    def _on_closed(self, *_args: Any) -> None:
        self._pointer_inside = False
        self._focused_btn = None
        self.close_submenus()

    def _on_destroy(self, *_args: Any) -> None:
        self._pointer_inside = False
        self._cancel_submenu_grace_timer()
        self.close_submenus()

    def popup_at(self, x: float | None = None, y: float | None = None) -> None:
        self._focused_btn = None
        if x is not None and y is not None:
            rect = Gdk.Rectangle()
            rect.x = int(round(x))
            rect.y = int(round(y))
            rect.width = 1
            rect.height = 1
            self.set_pointing_to(rect)
        else:
            self.set_pointing_to(None)
        self.popup()


def _create_win7_pushbutton(button_class: str = "aero7-win7-btn") -> Gtk.Button:
    """Create a Win7 PushButton upgraded with 3px corner-locked 9-slice + dual-frame animation."""
    ns_cls = globals().get("Aero7NineSliceButton")
    attach_fn = globals().get("attach_aero7_nine_slice_button")
    if ns_cls is None and attach_fn is None:
        try:
            ctrl_mod = _load_sibling_module("aero7_controls")
            ns_cls = getattr(ctrl_mod, "Aero7NineSliceButton", None)
            attach_fn = getattr(ctrl_mod, "attach_aero7_nine_slice_button", None)
        except Exception:
            ns_cls = None
            attach_fn = None

    if ns_cls is not None and button_class not in (
        "minimize",
        "maximize",
        "close",
        "aero7-cap-btn",
        "titlebutton",
        "flat",
    ):
        try:
            return ns_cls(button_class=button_class)
        except Exception:
            pass

    btn = Gtk.Button()
    if button_class:
        btn.add_css_class(button_class)
    if callable(attach_fn):
        try:
            attach_fn(btn)
        except Exception:
            pass
    return btn


def make_dialog_footer(
    buttons: list[tuple[str, Callable[[], Any], bool]],
    *,
    footer_class: str = "aero7-dialog-footer",
    button_class: str = "aero7-win7-btn",
    uistate_mnemonics: Any | None = None,
) -> tuple[Gtk.Box, list[Gtk.Button]]:
    """Build a full-width Windows 7 bottom dialog action strip with right-aligned glossy buttons."""
    footer = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=6)
    footer.add_css_class(footer_class)
    footer.set_hexpand(True)
    footer.set_halign(Gtk.Align.FILL)

    spacer = Gtk.Box()
    spacer.set_hexpand(True)
    footer.append(spacer)

    created: list[Gtk.Button] = []
    for label, callback, is_primary in buttons:
        btn = _create_win7_pushbutton(button_class=button_class)
        if uistate_mnemonics is not None and hasattr(uistate_mnemonics, "register_button"):
            uistate_mnemonics.register_button(btn, label)
        else:
            plain, _markup, _accel, _has = _parse_menu_label_uistate(label, use_underline=True)
            btn.set_label(plain)
        if button_class and not (hasattr(btn, "has_css_class") and btn.has_css_class(button_class)):
            btn.add_css_class(button_class)
        if is_primary:
            btn.add_css_class("primary")
            btn.add_css_class("default")
        btn.connect("clicked", lambda _b, cb=callback: cb())
        footer.append(btn)
        created.append(btn)

    return footer, created


class Aero7DialogWindow(Gtk.Window):
    """
    Unified Windows 7 Ultimate Aero Glass child/modal dialog window:
      - 9px 4-sided transparent crystal glass bezel (7px glass + 1px outer + 1px client, ADR-0003 Win7 125% @ 100% scale)
      - 36px transparent WindowHandle titlebar with 20px color icon + luminous white-halo title
        + optional flush-top single crimson crystal Close button (`show_close_button=True`)
      - Exposes `self.caption_wrap` and `self.close_button` for dialogs (e.g. Shut Down Windows)
        that omit or toggle the top-right close button
      - Etched double-bevel opaque client interior (`self.client_box`)
      - Automatic priority-810 `aero7_chrome.css` loading & Escape-to-close handling
    """

    def __init__(
        self,
        parent: Gtk.Window | None,
        title: str,
        icon_name: str = "dialog-information",
        width: int = 340,
        height: int = -1,
        modal: bool = True,
        resizable: bool = False,
        white_client: bool = True,
        extra_css: Path | None = None,
        close_on_escape: bool = True,
        show_close_button: bool = True,
        *,
        dwm_extended_margins: tuple[int, int, int, int] = DEFAULT_DWM_MARGINS,
        extended_glass_margins: tuple[int, int, int, int] | None = None,
        dwm_blur_behind: bool = False,
        dwm_window_flags: int = DWM_FLAG_NONE,
        dwm_corner_radius: int = DEFAULT_DWM_CORNER_RADIUS,
    ) -> None:
        ensure_aero7_css(extra_css)
        super().__init__()
        if parent is not None:
            self.set_transient_for(parent)
            self.set_destroy_with_parent(True)
        self.set_modal(modal)
        self.set_resizable(resizable)
        self._requested_width = snap_logical_dimension(width)
        self._requested_height = snap_logical_dimension(height)
        self._fractional_grid_snapped = False
        self.set_default_size(self._requested_width, self._requested_height)
        self.add_css_class("aero7-app-window")
        self.add_css_class("aero7-dialog-window")
        self.set_title(title)

        resolved_margins = (
            tuple(int(v) for v in extended_glass_margins)
            if extended_glass_margins is not None
            else tuple(int(v) for v in dwm_extended_margins)
        )
        self._dwm_extended_margins: tuple[int, int, int, int] = resolved_margins
        self._custom_glass_margins_specified: bool = (
            extended_glass_margins is not None or resolved_margins != DEFAULT_DWM_MARGINS
        )
        self._desktop_uri: str | None = None
        self._taskbar_urgent_active: bool = False
        self._sysmenu_icon_press_monotonic: float = 0.0
        self._monotonic_fn: Callable[[], float] = time.monotonic
        self._sysmenu_gesture_widgets: set[Any] = set()
        self._orig_default_btn: Gtk.Widget | None = None
        self._current_default_btn: Gtk.Widget | None = None
        self._defid_updating: bool = False
        self._show_min: bool = False
        self._show_max: bool = False

        # Optional aero_dwm_v1 Wayland native glass hook (100% silent no-op on GNOME 49 / X11 / Windows)
        self._dwm_controller: Any = None
        ctrl_cls = getattr(_dwm_bridge_mod, "AeroDwmWindowController", None)
        mask_fn = getattr(_dwm_bridge_mod, "build_caption_button_mask", None)
        dlg_mask = (
            mask_fn(minimize=False, maximize=False, close=bool(show_close_button))
            if callable(mask_fn)
            else None
        )
        if ctrl_cls is not None:
            self._dwm_controller = ctrl_cls(
                self,
                extended_margins=resolved_margins,
                blur_behind=dwm_blur_behind,
                window_flags=dwm_window_flags,
                corner_radius=dwm_corner_radius,
                caption_button_mask=dlg_mask,
                window_icon=icon_name,
                apply_native_glass_css=True,
            )

        _LIVE_AERO7_WINDOWS.add(self)
        if _LAST_DWM_OPAQUE_BLEND:
            try:
                self.add_css_class(DWM_OPAQUE_GLASS_CSS_CLASS)
            except Exception:
                pass

        self.connect("realize", self._on_dialog_realize_snap_grid)
        self.connect("map", self._on_dialog_map_snap_grid)
        self.connect("map", self._on_window_map_sync_glass_margins)
        self.connect("notify::is-active", self._on_taskbar_active_changed)

        # Reuse parent/process-wide GSettings; dynamic glass tint/opacity changes are already
        # synchronized process-wide by ensure_dynamic_glass_sync().
        self._gsettings_signal_ids: list[tuple[Any, int]] = []
        parent_gs = getattr(parent, "gsettings", None) if parent is not None else None
        self._glass_gsettings: Gio.Settings | None = (
            parent_gs
            if parent_gs is not None
            else (_DYNAMIC_GLASS_SETTINGS if _DYNAMIC_GLASS_SETTINGS is not None else load_aero7_gsettings())
        )
        if _DYNAMIC_GLASS_SETTINGS is None and self._glass_gsettings is not None:
            ensure_dynamic_glass_sync(self._glass_gsettings)
        self.connect("destroy", self._on_aero7_base_destroy)
        self._system_menu_popover: Win32MenuPopover | None = None
        self._show_close_button = bool(show_close_button)

        # Real Win32 WM_UPDATEUISTATE (UISF_HIDEACCEL) mnemonic controller
        self.uistate_mnemonics: Any = _create_uistate_controller(self)

        # Win32 DM_SETDEFID dynamic default pushbutton transfer tracker
        self._install_defid_tracker()

        # Window-level CAPTURE gesture to catch HTSYSMENU double-click on title_icon
        self._sysmenu_dblclick_gesture = Gtk.GestureClick()
        self._sysmenu_dblclick_gesture.set_button(1)
        if hasattr(Gtk, "PropagationPhase"):
            self._sysmenu_dblclick_gesture.set_propagation_phase(Gtk.PropagationPhase.CAPTURE)
        self._sysmenu_dblclick_gesture.connect("pressed", self._on_window_sysmenu_dblclick_press)
        self.add_controller(self._sysmenu_dblclick_gesture)

        self._sysmenu_key_ctrl = Gtk.EventControllerKey()
        self._sysmenu_key_ctrl.connect("key-pressed", self._on_system_menu_key)
        self.add_controller(self._sysmenu_key_ctrl)

        self.titlebar_overlay = Gtk.Overlay()
        self.titlebar_overlay.add_css_class("aero7-app-titlebar")
        titlebar = Gtk.WindowHandle()
        titlebar.set_hexpand(True)
        titlebar.set_vexpand(True)
        self.titlebar_handle = titlebar
        self.attach_titlebar_system_menu_gesture(titlebar)
        self.titlebar_overlay.set_child(titlebar)

        left_box = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=6)
        left_box.add_css_class("aero7-app-title-left")
        left_box.set_valign(Gtk.Align.CENTER)
        left_box.set_hexpand(True)

        self.title_icon = make_color_icon(icon_name, 20, "aero7-app-icon")
        self._title_icon_click = Gtk.GestureClick()
        self._title_icon_click.set_button(0)
        if hasattr(Gtk, "PropagationPhase"):
            self._title_icon_click.set_propagation_phase(Gtk.PropagationPhase.CAPTURE)
        self._title_icon_click.connect("pressed", self._on_title_icon_pressed)
        self.title_icon.add_controller(self._title_icon_click)
        left_box.append(self.title_icon)

        self.title_label = Gtk.Label(label=title, xalign=0.0)
        self.title_label.add_css_class("aero7-app-title")
        self.title_label.set_ellipsize(Pango.EllipsizeMode.END)
        left_box.append(self.title_label)
        titlebar.set_child(left_box)

        cap_wrap = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=0)
        cap_wrap.add_css_class("aero7-caption-wrap")
        cap_wrap.set_halign(Gtk.Align.END)
        cap_wrap.set_valign(Gtk.Align.START)
        self.caption_wrap = cap_wrap
        self.close_button: Gtk.Button | None = None

        if show_close_button:
            close_btn = Gtk.Button()
            close_btn.add_css_class("aero7-cap-btn")
            close_btn.add_css_class("close")
            close_btn.add_css_class("first")
            close_btn.add_css_class("last")
            close_btn.set_child(Gtk.Image.new_from_icon_name("window-close-symbolic"))
            close_btn.connect("clicked", lambda _b: self.close())
            cap_wrap.append(close_btn)
            self.close_button = close_btn
        else:
            cap_wrap.set_visible(False)

        self.titlebar_overlay.add_overlay(cap_wrap)
        self.set_titlebar(self.titlebar_overlay)

        self.client_box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=0)
        self.client_box.add_css_class("aero7-app-client")
        self.client_box.add_css_class("aero7-dialog-client")
        if white_client:
            self.client_box.add_css_class("white-bg")
        self.client_box.set_hexpand(True)
        self.client_box.set_vexpand(True)
        self.set_child(self.client_box)

        if close_on_escape:
            esc_ctrl = Gtk.EventControllerKey()
            esc_ctrl.connect("key-pressed", self._on_escape_key)
            self.add_controller(esc_ctrl)

    def connect_gsettings_signal(
        self,
        signal_name: str,
        callback: Callable[..., Any],
        settings: Gio.Settings | None = None,
    ) -> int | None:
        """Connect a GSettings signal and track its handle for zero-leak auto-disconnect."""
        gs = settings if settings is not None else self._glass_gsettings
        if gs is None:
            return None
        try:
            hid = gs.connect(signal_name, callback)
        except Exception:
            return None
        if hid:
            self._gsettings_signal_ids.append((gs, int(hid)))
            return int(hid)
        return None

    def disconnect_gsettings_signals(self) -> int:
        """Disconnect every GSettings signal handle registered by this dialog (idempotent)."""
        disconnected = 0
        handles = self._gsettings_signal_ids
        self._gsettings_signal_ids = []
        for gs, hid in handles:
            if _safe_disconnect_gsettings(gs, hid):
                disconnected += 1
        return disconnected

    def _on_aero7_glass_setting_changed(self, settings: Gio.Settings, _key: str = "") -> None:
        refresh_dynamic_glass_css(settings=settings)

    def _on_dialog_realize_snap_grid(self, *_args: Any) -> None:
        """Snap auto-height / non-resizable dialog surfaces to multiple-of-4 logical pixels."""
        if self.get_resizable() and self._requested_height > 0:
            return
        try:
            min_w, nat_w, _mbw, _nbw = self.measure(Gtk.Orientation.HORIZONTAL, -1)
            base_w = max(self._requested_width, int(min_w)) if self._requested_width > 0 else int(nat_w)
            target_w = snap_logical_dimension(base_w)
            min_h, nat_h, _mbh, _nbh = self.measure(Gtk.Orientation.VERTICAL, target_w)
            base_h = max(self._requested_height, int(nat_h), int(min_h))
            target_h = snap_logical_dimension(base_h)
            if target_w > 0 and target_h > 0:
                self.set_default_size(target_w, target_h)
                if not self.get_resizable():
                    self.set_size_request(target_w, target_h)
        except Exception:
            pass

    def _on_dialog_map_snap_grid(self, *_args: Any) -> None:
        if self._fractional_grid_snapped:
            return

        def _post_map_snap() -> bool:
            if self._fractional_grid_snapped:
                return False
            self._fractional_grid_snapped = True
            try:
                cur_w = int(self.get_width())
                cur_h = int(self.get_height())
                if cur_w > 0 and cur_h > 0 and (cur_w % 4 != 0 or cur_h % 4 != 0):
                    sw = snap_logical_dimension(cur_w)
                    sh = snap_logical_dimension(cur_h)
                    self.set_default_size(sw, sh)
                    if not self.get_resizable():
                        self.set_size_request(sw, sh)
            except Exception:
                pass
            return False

        GLib.idle_add(_post_map_snap)

    def _install_defid_tracker(self) -> None:
        """Install Win32 `DM_SETDEFID` dynamic default-pushbutton focus transfer listener."""
        try:
            self.connect("notify::focus-widget", self._on_defid_focus_changed)
        except Exception:
            pass

    def _apply_default_button_visual(self, target: Gtk.Widget | None) -> None:
        prev = self._current_default_btn
        if prev is not None and prev is not target:
            try:
                prev.remove_css_class("default")
            except Exception:
                pass
            prev_ctrl = getattr(prev, "_aero7_nine_slice_controller", None)
            if prev_ctrl is not None and hasattr(prev_ctrl, "sync_widget_state"):
                try:
                    prev_ctrl.sync_widget_state()
                except Exception:
                    pass
        if target is not None:
            try:
                target.add_css_class("default")
            except Exception:
                pass
            tgt_ctrl = getattr(target, "_aero7_nine_slice_controller", None)
            if tgt_ctrl is not None and hasattr(tgt_ctrl, "sync_widget_state"):
                try:
                    tgt_ctrl.sync_widget_state()
                except Exception:
                    pass
        self._current_default_btn = target
        self._defid_updating = True
        try:
            super().set_default_widget(target)
        finally:
            self._defid_updating = False

    def set_default_widget(self, widget: Gtk.Widget | None) -> None:
        """Set dialog default pushbutton, recording `_orig_default_btn` for DM_SETDEFID restore."""
        if not self._defid_updating:
            self._orig_default_btn = widget
        self._apply_default_button_visual(widget)

    def _on_defid_focus_changed(self, *_args: Any) -> None:
        if self._defid_updating:
            return
        try:
            focused = self.get_focus() if hasattr(self, "get_focus") else None
        except Exception:
            focused = None
        if _is_defid_pushbutton_widget(self, focused):
            self._apply_default_button_visual(focused)
        else:
            self._apply_default_button_visual(self._orig_default_btn)

    def _on_window_map_sync_glass_margins(self, *_args: Any) -> None:
        if not self._custom_glass_margins_specified or self.is_dwm_native_glass_active():
            return
        ident = resolve_window_shell_bridge_id(self)
        if ident:
            l, r, t, b = self._dwm_extended_margins
            call_shell_bridge_glass_margins(ident, l, r, t, b)

    def _on_taskbar_active_changed(self, *_args: Any) -> None:
        try:
            active = bool(self.is_active())
        except Exception:
            active = False
        if active and self._taskbar_urgent_active:
            self._taskbar_urgent_active = False
            uri = resolve_window_desktop_uri(self)
            if uri:
                emit_unity_launcher_entry_update(uri, {"urgent": False})

    def set_dwm_extended_margins(self, left: int, right: int, top: int, bottom: int) -> bool:
        """
        Update extended glass margins via `aero_dwm_v1.extend_frame_into_client_area` on aero7-dwm,
        or asynchronously via `org.aero7.ShellBridge.SetWindowGlassMargins` on GNOME Mutter.
        """
        self._dwm_extended_margins = (int(left), int(right), int(top), int(bottom))
        self._custom_glass_margins_specified = True
        dwm_ok = False
        if self._dwm_controller is not None:
            dwm_ok = bool(self._dwm_controller.set_extended_margins(left, right, top, bottom))
        if not self.is_dwm_native_glass_active():
            ident = resolve_window_shell_bridge_id(self)
            if ident:
                call_shell_bridge_glass_margins(ident, int(left), int(right), int(top), int(bottom))
        return dwm_ok

    def set_dwm_window_flags(
        self,
        *,
        always_on_top: bool | None = None,
        skip_taskbar: bool | None = None,
        disable_peek: bool | None = None,
        corner_radius: int | None = None,
    ) -> bool:
        """Update `aero_dwm_v1.set_window_flags` bitmask (no-op outside aero7-dwm)."""
        if self._dwm_controller is None:
            return False
        return bool(
            self._dwm_controller.set_window_flags(
                always_on_top=always_on_top,
                skip_taskbar=skip_taskbar,
                disable_peek=disable_peek,
                corner_radius=corner_radius,
            )
        )

    def set_dwm_blur_behind(self, enabled: bool) -> bool:
        """Toggle `aero_dwm_v1.set_blur_behind` on this dialog (no-op outside aero7-dwm)."""
        if self._dwm_controller is None:
            return False
        return bool(self._dwm_controller.set_blur_behind(enabled))

    def set_dwm_taskbar_progress(self, state: int, value_permille: int) -> bool:
        """Update `aero_dwm_v1(v2).set_taskbar_progress` (no-op outside aero7-dwm v2)."""
        if self._dwm_controller is None:
            return False
        return bool(self._dwm_controller.set_taskbar_progress(state, value_permille))

    def set_taskbar_progress(self, state: str, fraction: float = 0.0) -> None:
        """
        Unified dual-compositor `ITaskbarList3` progress bridge:
          - Forwards `set_progress` to `aero_dwm_v1` when running on `aero7-dwm`
          - Emits `com.canonical.Unity.LauncherEntry` `Update(desktop_uri, properties)` on session D-Bus
        """
        _canon, wire_state, permille, unity_props = build_unity_progress_properties(state, fraction)
        if self._dwm_controller is not None:
            try:
                if hasattr(self._dwm_controller, "set_progress"):
                    self._dwm_controller.set_progress(_canon, fraction)
                else:
                    self._dwm_controller.set_taskbar_progress(wire_state, permille)
            except Exception:
                pass
        uri = resolve_window_desktop_uri(self)
        if uri:
            emit_unity_launcher_entry_update(uri, unity_props)

    def flash_taskbar_window(self, count: int = 3, continuous: bool = False) -> None:
        """
        Unified dual-compositor Win32 `FlashWindowEx` bridge:
          - Forwards `flash_window(count, continuous)` to `aero_dwm_v1`
          - Emits `com.canonical.Unity.LauncherEntry` `urgent` (auto-cleared on `is-active` focus)
        """
        cnt = max(0, int(count))
        cont = bool(continuous)
        if self._dwm_controller is not None:
            try:
                self._dwm_controller.flash_window(cnt, cont)
            except Exception:
                pass
        urgent = bool(cnt > 0 or cont)
        self._taskbar_urgent_active = urgent
        uri = resolve_window_desktop_uri(self)
        if uri:
            emit_unity_launcher_entry_update(uri, {"urgent": urgent})

    def set_dwm_caption_button_mask(
        self,
        show_min: bool = True,
        show_max: bool = True,
        show_close: bool = True,
    ) -> None:
        """Forward Win7 caption button visibility bitmask (`0x01|0x02|0x04`) to `aero7_dwm_bridge`."""
        self._show_min = bool(show_min)
        self._show_max = bool(show_max)
        self._show_close_button = bool(show_close)
        mask = (0x01 if show_min else 0) | (0x02 if show_max else 0) | (0x04 if show_close else 0)
        if self._dwm_controller is not None:
            try:
                self._dwm_controller.set_caption_button_mask(mask)
            except Exception:
                pass

    def set_dwm_overlay_icon(
        self,
        icon_name: str = "",
        badge_text: str | int = "",
        *,
        badge_count: int | None = None,
    ) -> None:
        """Update taskbar overlay icon & badge count on `aero_dwm_v1` and Unity LauncherEntry."""
        if badge_count is not None:
            count_val = max(0, int(badge_count))
        elif isinstance(badge_text, int) and not isinstance(badge_text, bool):
            count_val = max(0, int(badge_text))
        else:
            raw_b = str(badge_text or "").strip()
            try:
                count_val = max(0, int(raw_b)) if raw_b else 0
            except ValueError:
                count_val = 0
        if self._dwm_controller is not None:
            try:
                self._dwm_controller.set_overlay_icon(str(icon_name or ""), count_val)
            except Exception:
                pass
        uri = resolve_window_desktop_uri(self)
        if uri:
            emit_unity_launcher_entry_update(
                uri,
                {"count": count_val, "count-visible": count_val > 0},
            )

    def set_dwm_thumbnail_clip(self, x: int, y: int, width: int, height: int) -> None:
        """Forward taskbar thumbnail clip rect to `aero_dwm_v1(v2).set_thumbnail_clip`."""
        if self._dwm_controller is not None:
            try:
                self._dwm_controller.set_thumbnail_clip(int(x), int(y), int(width), int(height))
            except Exception:
                pass

    def flash_dwm_window(self, count: int = 3, continuous: bool = False) -> bool:
        """Pulse Superbar tile via `aero_dwm_v1(v2).flash_window` (no-op outside aero7-dwm v2)."""
        if self._dwm_controller is None:
            return False
        return bool(self._dwm_controller.flash_window(count, continuous))

    def attach_titlebar_system_menu_gesture(self, widget: Gtk.Widget) -> None:
        """Attach right-click Win32 System Menu gesture cleanly to any custom `titlebar_handle`."""
        if widget is None or widget in self._sysmenu_gesture_widgets:
            return
        self._sysmenu_gesture_widgets.add(widget)
        gest = Gtk.GestureClick()
        gest.set_button(3)
        if hasattr(Gtk, "PropagationPhase"):
            gest.set_propagation_phase(Gtk.PropagationPhase.CAPTURE)
        gest.connect("pressed", self._on_titlebar_right_clicked)
        widget.add_controller(gest)
        self._titlebar_rclick = gest

    def is_dwm_native_glass_active(self) -> bool:
        """Return True iff this dialog is actively bound to `aero7-dwm` via `aero_dwm_v1`."""
        return bool(self._dwm_controller is not None and self._dwm_controller.is_bound)

    def _on_aero7_base_destroy(self, *_args: Any) -> None:
        if self._dwm_controller is not None:
            self._dwm_controller.detach()
        if getattr(self, "uistate_mnemonics", None) is not None:
            try:
                self.uistate_mnemonics.destroy()
            except Exception:
                pass
        self.disconnect_gsettings_signals()
        self.close_system_menu()
        self._glass_gsettings = None

    def _on_window_sysmenu_dblclick_press(
        self,
        gesture: Gtk.GestureClick,
        _n_press: int,
        x: float,
        y: float,
    ) -> None:
        if self._system_menu_popover is None or self._sysmenu_icon_press_monotonic <= 0.0:
            return
        now = float(self._monotonic_fn())
        if (now - self._sysmenu_icon_press_monotonic) > HTSYSMENU_DOUBLE_CLICK_SEC:
            return
        if _is_point_in_title_icon(self, self, x, y):
            if hasattr(Gtk, "EventSequenceState"):
                try:
                    gesture.set_state(Gtk.EventSequenceState.CLAIMED)
                except Exception:
                    pass
            self._sysmenu_icon_press_monotonic = 0.0
            self.close_system_menu()
            if self._show_close_button:
                self.close()

    def _on_title_icon_pressed(
        self,
        gesture: Gtk.GestureClick,
        n_press: int,
        _x: float,
        _y: float,
    ) -> None:
        try:
            button = int(gesture.get_current_button())
        except Exception:
            button = 1
        now = float(self._monotonic_fn())
        elapsed = now - self._sysmenu_icon_press_monotonic
        is_dbl = button == 1 and (
            n_press >= 2
            or (self._sysmenu_icon_press_monotonic > 0.0 and elapsed <= HTSYSMENU_DOUBLE_CLICK_SEC)
        )
        if is_dbl:
            if hasattr(Gtk, "EventSequenceState"):
                try:
                    gesture.set_state(Gtk.EventSequenceState.CLAIMED)
                except Exception:
                    pass
            self._sysmenu_icon_press_monotonic = 0.0
            self.close_system_menu()
            if self._show_close_button:
                self.close()
        elif button == 1 and n_press == 1:
            if hasattr(Gtk, "EventSequenceState"):
                try:
                    gesture.set_state(Gtk.EventSequenceState.CLAIMED)
                except Exception:
                    pass
            if self._system_menu_popover is not None:
                self._sysmenu_icon_press_monotonic = 0.0
                self.close_system_menu()
            else:
                self._sysmenu_icon_press_monotonic = now
                self.open_system_menu(focus_first=False)
        elif button == 3 and n_press == 1:
            if hasattr(Gtk, "EventSequenceState"):
                try:
                    gesture.set_state(Gtk.EventSequenceState.CLAIMED)
                except Exception:
                    pass
            self._sysmenu_icon_press_monotonic = 0.0
            self.open_system_menu(focus_first=False)

    def _on_titlebar_right_clicked(
        self,
        gesture: Gtk.GestureClick,
        n_press: int,
        x: float,
        y: float,
    ) -> None:
        if n_press != 1:
            return
        try:
            target_w = gesture.get_widget() if hasattr(gesture, "get_widget") else None
        except Exception:
            target_w = None
        if _is_click_inside_text_entry(target_w, x, y):
            return
        if hasattr(Gtk, "EventSequenceState"):
            try:
                gesture.set_state(Gtk.EventSequenceState.CLAIMED)
            except Exception:
                pass
        self.open_system_menu(focus_first=False, point=(x, y))

    def _on_system_menu_key(
        self,
        _ctrl: Gtk.EventControllerKey,
        keyval: int,
        _keycode: int,
        state: Gdk.ModifierType,
    ) -> bool:
        """Open the classic Win32 dialog system menu on Alt+Space."""
        key_space = getattr(Gdk, "KEY_space", 0x020)
        if keyval != key_space:
            return False
        mod_type = getattr(Gdk, "ModifierType", None)
        if mod_type is None:
            return False
        alt_mask = int(getattr(mod_type, "ALT_MASK", 0))
        ctrl_mask = int(getattr(mod_type, "CONTROL_MASK", 0))
        super_mask = int(getattr(mod_type, "SUPER_MASK", 0))
        state_i = int(state)
        if (state_i & alt_mask) and not (state_i & (ctrl_mask | super_mask)):
            self.open_system_menu(focus_first=True)
            return True
        return False

    def _begin_system_window_move(self) -> None:
        try:
            surface = self.get_surface()
            display = self.get_display()
            seat = display.get_default_seat() if display is not None else None
            pointer = seat.get_pointer() if seat is not None else None
            if surface is not None and pointer is not None and hasattr(surface, "begin_move"):
                surface.begin_move(pointer, 1, 24.0, 16.0, Gdk.CURRENT_TIME)
        except Exception:
            pass

    def _begin_system_window_resize(self) -> None:
        try:
            surface = self.get_surface()
            display = self.get_display()
            seat = display.get_default_seat() if display is not None else None
            pointer = seat.get_pointer() if seat is not None else None
            if surface is not None and pointer is not None and hasattr(surface, "begin_resize"):
                edge = getattr(Gdk.SurfaceEdge, "SOUTH_EAST", None)
                if edge is not None:
                    surface.begin_resize(edge, pointer, 1, float(self.get_width()), float(self.get_height()), Gdk.CURRENT_TIME)
        except Exception:
            pass

    def close_system_menu(self) -> None:
        pop = self._system_menu_popover
        self._system_menu_popover = None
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

    def open_system_menu(
        self,
        *,
        focus_first: bool = True,
        point: tuple[float, float] | None = None,
    ) -> Win32MenuPopover:
        """Open the classic Windows 7 Alt+Space dialog system menu (Move, Size, Close)."""
        self.close_system_menu()
        lang = detect_theme_language(self._glass_gsettings)
        labels = _SYSTEM_MENU_LABELS.get(lang, _SYSTEM_MENU_LABELS["en"])

        use_point = point is not None
        if use_point:
            anchor: Gtk.Widget = getattr(self, "titlebar_handle", None) or getattr(self, "titlebar_overlay", None) or self
        else:
            anchor = getattr(self, "title_icon", None) or getattr(self, "titlebar_overlay", None) or self
            if anchor is self:
                use_point = True

        pop = Win32MenuPopover(
            anchor,
            extra_class="aero7-system-window-menu",
            min_width=168,
            show_accels=bool(focus_first),
        )
        _attach_sysmenu_popover_dblclick_guard(self, pop)
        pop.set_position(Gtk.PositionType.BOTTOM)
        pop.set_halign(Gtk.Align.START)

        try:
            is_resizable = bool(self.get_resizable())
        except Exception:
            is_resizable = False

        pop.add_item(labels["move"], self._begin_system_window_move, sensitive=True)
        pop.add_item(labels["size"], self._begin_system_window_resize, sensitive=is_resizable)
        pop.add_separator()
        pop.add_item(
            labels["close"],
            self.close,
            icon_name="window-close-symbolic",
            shortcut="Alt+F4",
            bold=True,
            sensitive=self._show_close_button,
        )

        self._system_menu_popover = pop

        def _on_sys_closed(_p: Gtk.Popover) -> None:
            if self._system_menu_popover is pop:
                self._system_menu_popover = None
            try:
                if pop.get_parent() is not None:
                    pop.unparent()
            except Exception:
                pass

        pop.connect("closed", _on_sys_closed)
        if use_point:
            px, py = point if point is not None else (8.0, 34.0)
            pop.popup_at(px, py)
        else:
            pop.popup()
        if focus_first:
            pop.focus_first_item()
        return pop

    def _on_escape_key(
        self,
        _ctrl: Gtk.EventControllerKey,
        keyval: int,
        _keycode: int,
        _state: Gdk.ModifierType,
    ) -> bool:
        if keyval == Gdk.KEY_Escape:
            self.close()
            return True
        return False

    def set_dialog_title(self, title: str) -> None:
        self.set_title(title)
        lbl = getattr(self, "title_label", None)
        if lbl is not None:
            lbl.set_text(title)

    def add_footer_buttons(
        self,
        buttons: list[tuple[str, Callable[[], Any], bool]],
        *,
        footer_class: str = "aero7-dialog-footer",
        button_class: str = "aero7-win7-btn",
    ) -> list[Gtk.Button]:
        """Append a full-width Windows 7 action footer and return created buttons."""
        footer, created = make_dialog_footer(
            buttons,
            footer_class=footer_class,
            button_class=button_class,
            uistate_mnemonics=self.uistate_mnemonics,
        )
        self.client_box.append(footer)
        for (_, _, is_primary), btn in zip(buttons, created):
            if is_primary:
                self.set_default_widget(btn)
                break
        return created


class Aero7PropertySheetDialog(Aero7DialogWindow):
    """
    Reusable Windows 7 Win32 multi-tab Property Sheet dialog base class:
      - #F0F0F0 sheet interior (white_client=False), non-resizable, single Close (×) caption pill
      - Built-in flush white-surface Gtk.Notebook (`aero7-tabs aero7-propsheet-tabs`)
      - Right-aligned bottom OK / Cancel / Apply(A) buttons with dirty-state sensitivity management
      - Helpers: `add_tab()`, `make_groupbox()` (#003399 blue title + #D5DFE5 border), `set_dirty()`,
        and overridable `on_apply_changes() -> bool`
    """

    def __init__(
        self,
        parent: Gtk.Window | None,
        title: str,
        icon_name: str = "dialog-information",
        width: int = 460,
        height: int = -1,
        modal: bool = True,
        resizable: bool = False,
        white_client: bool = False,
        extra_css: Path | None = None,
        close_on_escape: bool = True,
        show_close_button: bool = True,
        *,
        ok_label: str | None = None,
        cancel_label: str | None = None,
        apply_label: str | None = None,
        show_apply: bool = True,
    ) -> None:
        super().__init__(
            parent,
            title=title,
            icon_name=icon_name,
            width=width,
            height=height,
            modal=modal,
            resizable=resizable,
            white_client=white_client,
            extra_css=extra_css,
            close_on_escape=close_on_escape,
            show_close_button=show_close_button,
        )
        self.add_css_class("aero7-propsheet-dialog")
        self.client_box.add_css_class("aero7-win7-propsheet")

        self._dirty = False

        self.notebook = Gtk.Notebook()
        self.notebook.add_css_class("aero7-tabs")
        self.notebook.add_css_class("aero7-propsheet-tabs")
        self.notebook.set_hexpand(True)
        self.notebook.set_vexpand(True)
        self.client_box.append(self.notebook)

        lang = detect_theme_language(self._glass_gsettings)
        defaults = _PROPSHEET_BUTTON_LABELS.get(lang, _PROPSHEET_BUTTON_LABELS["en"])
        lbl_ok = ok_label if ok_label is not None else defaults["ok"]
        lbl_cancel = cancel_label if cancel_label is not None else defaults["cancel"]
        lbl_apply = apply_label if apply_label is not None else defaults["apply"]

        footer, btns = make_dialog_footer(
            [
                (lbl_ok, self._handle_ok, True),
                (lbl_cancel, self._handle_cancel, False),
                (lbl_apply, self._handle_apply, False),
            ],
            footer_class="aero7-propsheet-footer",
            uistate_mnemonics=self.uistate_mnemonics,
        )
        self.propsheet_footer = footer
        self.btn_ok, self.btn_cancel, self.btn_apply = btns[0], btns[1], btns[2]
        self.btn_apply.set_sensitive(False)
        if not show_apply:
            self.btn_apply.set_visible(False)
        self.client_box.append(footer)
        self.set_default_widget(self.btn_ok)

        # Classic Win32 PropertySheet Ctrl+Tab / Ctrl+Shift+Tab tab cycling
        self._tab_cycle_ctrl = Gtk.EventControllerKey()
        if hasattr(Gtk, "PropagationPhase"):
            self._tab_cycle_ctrl.set_propagation_phase(Gtk.PropagationPhase.CAPTURE)
        self._tab_cycle_ctrl.connect("key-pressed", self._on_propsheet_key_pressed)
        self.add_controller(self._tab_cycle_ctrl)

    def cycle_tab(self, delta: int = 1) -> int:
        """Cycle the active Gtk.Notebook page by `delta` (+1 / -1) wrapping around."""
        n = int(self.notebook.get_n_pages())
        if n <= 1:
            return max(0, int(self.notebook.get_current_page()))
        cur = int(self.notebook.get_current_page())
        nxt = (cur + int(delta)) % n
        self.notebook.set_current_page(nxt)
        return nxt

    def _on_propsheet_key_pressed(
        self,
        _ctrl: Gtk.EventControllerKey,
        keyval: int,
        _keycode: int,
        state: Gdk.ModifierType,
    ) -> bool:
        mod_type = getattr(Gdk, "ModifierType", None)
        ctrl_mask = int(getattr(mod_type, "CONTROL_MASK", 0)) if mod_type else 0
        shift_mask = int(getattr(mod_type, "SHIFT_MASK", 0)) if mod_type else 0
        alt_mask = int(getattr(mod_type, "ALT_MASK", 0)) if mod_type else 0
        st = int(state)
        if not (st & ctrl_mask) or (st & alt_mask):
            return False
        key_tab = getattr(Gdk, "KEY_Tab", 0xFF09)
        key_iso_left_tab = getattr(Gdk, "KEY_ISO_Left_Tab", 0xFE20)
        key_pgdn = getattr(Gdk, "KEY_Page_Down", 0xFF56)
        key_pgup = getattr(Gdk, "KEY_Page_Up", 0xFF55)
        if keyval == key_iso_left_tab or (keyval == key_tab and (st & shift_mask)):
            self.cycle_tab(-1)
            return True
        if keyval == key_tab:
            self.cycle_tab(1)
            return True
        if keyval == key_pgdn:
            self.cycle_tab(1)
            return True
        if keyval == key_pgup:
            self.cycle_tab(-1)
            return True
        return False

    def add_tab(self, title: str, content: Gtk.Widget) -> int:
        """Append a white-surface tab page to the property sheet notebook and return its index."""
        content.add_css_class("aero7-propsheet-page")
        tab_lbl = Gtk.Label(label=title)
        return int(self.notebook.append_page(content, tab_lbl))

    @staticmethod
    def make_groupbox(title: str) -> tuple[Gtk.Box, Gtk.Box]:
        """
        Build a classic Windows 7 Win32 GroupBox (#003399 blue title + #D5DFE5 border).

        Returns `(outer_box, content_box)` so callers append `outer_box` to a tab page
        and pack child controls into `content_box`.
        """
        outer = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=0)
        outer.add_css_class("aero7-propsheet-groupbox-wrap")
        outer.set_hexpand(True)

        frame = Gtk.Frame()
        frame.add_css_class("cp-win7-groupbox")
        frame.add_css_class("aero7-propsheet-groupbox")
        frame.set_hexpand(True)

        title_lbl = Gtk.Label(label=f" {title} ", xalign=0.0)
        title_lbl.add_css_class("cp-win7-group-title")
        title_lbl.add_css_class("aero7-propsheet-group-title")
        frame.set_label_widget(title_lbl)

        inner = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=5)
        inner.add_css_class("aero7-propsheet-group-inner")
        inner.set_hexpand(True)
        frame.set_child(inner)

        outer.append(frame)
        return outer, inner

    def set_dirty(self, dirty: bool) -> None:
        """Mark property sheet changes dirty/clean and synchronize the Apply button sensitivity."""
        self._dirty = bool(dirty)
        self.btn_apply.set_sensitive(self._dirty)

    def is_dirty(self) -> bool:
        """Return whether staged property sheet edits are pending application."""
        return self._dirty

    def on_apply_changes(self) -> bool:
        """Virtual hook invoked on Apply or OK (when dirty). Return False to keep dialog open."""
        return True

    def _handle_apply(self) -> bool:
        if not self._dirty:
            return True
        applied = bool(self.on_apply_changes())
        if applied:
            self.set_dirty(False)
        return applied

    def _handle_ok(self) -> None:
        if self._dirty:
            if not self._handle_apply():
                return
        self.close()

    def _handle_cancel(self) -> None:
        self.close()


def show_aero7_confirm_dialog(
    parent: Gtk.Window | None,
    title: str,
    message: str,
    on_confirm: Callable[[], Any],
    *,
    heading: str | None = None,
    icon_name: str = "dialog-warning",
    title_icon: str | None = None,
    confirm_label: str = "Yes",
    cancel_label: str = "No",
    default_cancel: bool = False,
    enable_yn_keys: bool = True,
    width: int = 440,
) -> Aero7DialogWindow:
    """Present an authentic Windows 7 Aero Glass TaskDialog confirmation window."""
    td_cls = globals().get("Aero7TaskDialog")
    if td_cls is not None:
        done = [False]

        def _handle_resp(resp: str) -> None:
            if done[0]:
                return
            done[0] = True
            if resp == "yes":
                on_confirm()

        dlg = td_cls(
            parent,
            title=title,
            main_instruction=heading or "",
            content=message or "",
            icon=icon_name,
            title_icon=title_icon or icon_name,
            buttons=[("yes", confirm_label), ("no", cancel_label)],
            default_response="no" if default_cancel else "yes",
            on_response=_handle_resp,
            width=width,
            modal=True,
            resizable=False,
        )
        if enable_yn_keys:
            key_ctrl = Gtk.EventControllerKey()

            def _on_key(
                _c: Gtk.EventControllerKey,
                keyval: int,
                _keycode: int,
                state: Gdk.ModifierType,
            ) -> bool:
                mods = state & (Gdk.ModifierType.CONTROL_MASK | Gdk.ModifierType.ALT_MASK | Gdk.ModifierType.SUPER_MASK)
                if mods:
                    return False
                if keyval in (Gdk.KEY_y, Gdk.KEY_Y):
                    dlg._emit_response("yes")
                    return True
                if keyval in (Gdk.KEY_n, Gdk.KEY_N):
                    dlg._emit_response("no")
                    return True
                return False

            key_ctrl.connect("key-pressed", _on_key)
            dlg.add_controller(key_ctrl)

        dlg.present()
        focus_key = "no" if default_cancel else "yes"
        focus_btn = dlg._action_buttons.get(focus_key)
        if focus_btn is not None:
            focus_btn.grab_focus()
        return dlg

    dlg = Aero7DialogWindow(
        parent,
        title=title,
        icon_name=title_icon or icon_name,
        width=width,
        modal=True,
        resizable=False,
        white_client=True,
    )

    body = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=14)
    body.add_css_class("aero7-dialog-body")
    body.set_vexpand(True)

    icon = make_color_icon(icon_name, 42, "aero7-app-icon")
    icon.set_valign(Gtk.Align.START)
    body.append(icon)

    text_col = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=6)
    text_col.set_hexpand(True)
    text_col.set_valign(Gtk.Align.CENTER)

    if heading:
        hdr_lbl = Gtk.Label(label=heading, xalign=0.0)
        hdr_lbl.add_css_class("aero7-dialog-heading")
        hdr_lbl.set_wrap(True)
        hdr_lbl.set_max_width_chars(44)
        text_col.append(hdr_lbl)

    if message:
        msg_lbl = Gtk.Label(label=message, xalign=0.0)
        msg_lbl.add_css_class("aero7-dialog-sub" if heading else "aero7-dialog-message")
        msg_lbl.set_wrap(True)
        msg_lbl.set_max_width_chars(46)
        text_col.append(msg_lbl)

    body.append(text_col)
    dlg.client_box.append(body)

    done = [False]

    def _do_confirm() -> None:
        if done[0]:
            return
        done[0] = True
        dlg.close()
        on_confirm()

    def _do_cancel() -> None:
        if done[0]:
            return
        done[0] = True
        dlg.close()

    btns = dlg.add_footer_buttons(
        [
            (confirm_label, _do_confirm, not default_cancel),
            (cancel_label, _do_cancel, default_cancel),
        ]
    )

    if enable_yn_keys:
        key_ctrl = Gtk.EventControllerKey()

        def _on_key(
            _c: Gtk.EventControllerKey,
            keyval: int,
            _keycode: int,
            state: Gdk.ModifierType,
        ) -> bool:
            mods = state & (Gdk.ModifierType.CONTROL_MASK | Gdk.ModifierType.ALT_MASK | Gdk.ModifierType.SUPER_MASK)
            if mods:
                return False
            if keyval in (Gdk.KEY_y, Gdk.KEY_Y):
                _do_confirm()
                return True
            if keyval in (Gdk.KEY_n, Gdk.KEY_N):
                _do_cancel()
                return True
            return False

        key_ctrl.connect("key-pressed", _on_key)
        dlg.add_controller(key_ctrl)

    dlg.present()
    focus_btn = btns[1] if default_cancel else btns[0]
    focus_btn.grab_focus()
    return dlg


def show_aero7_info_dialog(
    parent: Gtk.Window | None,
    title: str,
    message: str,
    *,
    heading: str | None = None,
    icon_name: str = "dialog-information",
    title_icon: str | None = None,
    ok_label: str = "OK",
    width: int = 420,
) -> Aero7DialogWindow:
    """Present an authentic Windows 7 Aero Glass TaskDialog informational / error dialog."""
    td_cls = globals().get("Aero7TaskDialog")
    if td_cls is not None:
        dlg = td_cls(
            parent,
            title=title,
            main_instruction=heading or "",
            content=message or "",
            icon=icon_name,
            title_icon=title_icon or icon_name,
            buttons=[("ok", ok_label)],
            default_response="ok",
            width=width,
            modal=True,
            resizable=False,
        )
        dlg.present()
        ok_btn = dlg._action_buttons.get("ok")
        if ok_btn is not None:
            ok_btn.grab_focus()
        return dlg

    dlg = Aero7DialogWindow(
        parent,
        title=title,
        icon_name=title_icon or icon_name,
        width=width,
        modal=True,
        resizable=False,
        white_client=True,
    )

    body = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=14)
    body.add_css_class("aero7-dialog-body")
    body.set_vexpand(True)

    icon = make_color_icon(icon_name, 36, "aero7-app-icon")
    icon.set_valign(Gtk.Align.START)
    body.append(icon)

    text_col = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=6)
    text_col.set_hexpand(True)
    text_col.set_valign(Gtk.Align.CENTER)

    if heading:
        hdr_lbl = Gtk.Label(label=heading, xalign=0.0)
        hdr_lbl.add_css_class("aero7-dialog-heading")
        hdr_lbl.set_wrap(True)
        hdr_lbl.set_max_width_chars(42)
        text_col.append(hdr_lbl)

    lbl = Gtk.Label(label=message, xalign=0.0)
    lbl.add_css_class("aero7-dialog-sub" if heading else "aero7-dialog-message")
    lbl.set_wrap(True)
    lbl.set_max_width_chars(44)
    text_col.append(lbl)

    body.append(text_col)
    dlg.client_box.append(body)

    btns = dlg.add_footer_buttons([(ok_label, dlg.close, True)])
    dlg.present()
    btns[0].grab_focus()
    return dlg


def show_aero7_prompt_dialog(
    parent: Gtk.Window | None,
    title: str,
    default_text: str,
    on_ok: Callable[[str], Any],
    *,
    prompt_label: str | None = None,
    icon_name: str = "document-edit",
    ok_label: str = "OK",
    cancel_label: str = "Cancel",
    select_stem: bool = True,
    width: int = 400,
) -> Aero7DialogWindow:
    """Present an authentic Windows 7 Aero Glass text-input prompt dialog."""
    dlg = Aero7DialogWindow(
        parent,
        title=title,
        icon_name=icon_name,
        width=width,
        modal=True,
        resizable=False,
        white_client=True,
    )

    body = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=6)
    body.add_css_class("aero7-dialog-body")
    body.set_vexpand(True)

    if prompt_label:
        plbl = Gtk.Label(label=prompt_label, xalign=0.0)
        plbl.add_css_class("aero7-dialog-message")
        plbl.set_wrap(True)
        body.append(plbl)

    entry = Gtk.Entry()
    entry.add_css_class("aero7-dialog-entry")
    entry.set_text(default_text)
    if select_stem and "." in default_text and not default_text.startswith("."):
        sel_end = len(Path(default_text).stem)
    else:
        sel_end = -1
    entry.select_region(0, sel_end)
    body.append(entry)
    dlg.client_box.append(body)

    submitted = [False]

    def _submit(*_args: Any) -> None:
        if submitted[0]:
            return
        val = entry.get_text().strip()
        if not val:
            entry.grab_focus()
            return
        submitted[0] = True
        dlg.close()
        on_ok(val)

    entry.connect("activate", _submit)
    dlg.add_footer_buttons(
        [
            (ok_label, _submit, True),
            (cancel_label, dlg.close, False),
        ]
    )
    dlg.present()
    if hasattr(entry, "grab_focus_without_selecting"):
        entry.grab_focus_without_selecting()
        entry.select_region(0, sel_end)
    else:
        entry.grab_focus()

        def _restore_selection() -> bool:
            if entry.get_root() is not None:
                entry.select_region(0, sel_end)
            return False

        GLib.idle_add(_restore_selection)
    return dlg


# ---------------------------------------------------------------------------
# Re-exports of Shared M21 Dialog & Control Primitives (100% Backward-Compat)
# ---------------------------------------------------------------------------

_dialogs_mod = _load_sibling_module("aero7_dialogs")
if hasattr(_dialogs_mod, "Aero7TaskDialog"):
    Aero7TaskDialog = _dialogs_mod.Aero7TaskDialog
    Aero7AboutWindowsDialog = _dialogs_mod.Aero7AboutWindowsDialog
    show_about_windows_dialog = _dialogs_mod.show_about_windows_dialog

_controls_mod = _load_sibling_module("aero7_controls")
if hasattr(_controls_mod, "Win32SplitButton"):
    Win32SplitButton = _controls_mod.Win32SplitButton
    Win32ComboBox = _controls_mod.Win32ComboBox
    Win32MenuBarController = _controls_mod.Win32MenuBarController
if hasattr(_controls_mod, "UiStateMnemonicController"):
    UiStateMnemonicController = _controls_mod.UiStateMnemonicController
if hasattr(_controls_mod, "parse_mnemonic_label"):
    parse_mnemonic_label = _controls_mod.parse_mnemonic_label
for _r4_sym in (
    "PUSHBUTTON_STATES",
    "SCROLLBAR_DIRECTIONS",
    "SCROLLBAR_STEPPER_SIZE",
    "STEPPER_REPEAT_INITIAL_MS",
    "STEPPER_REPEAT_INTERVAL_MS",
    "STEPPER_DEFAULT_INCREMENT",
    "UXTHEME_PUSHBUTTON_TRANSITIONS_MS",
    "NineSlicePatch",
    "TransitionFrame",
    "default_msstyles_search_dirs",
    "Aero7ThemeSpriteCache",
    "get_theme_sprite_cache",
    "compute_nine_slice_rects",
    "draw_nine_slice_surface",
    "draw_win7_pushbutton_fallback",
    "draw_win7_scrollbar_stepper_fallback",
    "lookup_pushbutton_transition_ms",
    "UxThemeBufferedTransition",
    "Aero7NineSliceController",
    "attach_aero7_nine_slice_button",
    "Aero7NineSliceButton",
    "should_show_scrollbar_rail",
    "compute_stepper_scroll_value",
    "Aero7ScrolledWindow",
):
    if hasattr(_controls_mod, _r4_sym):
        globals()[_r4_sym] = getattr(_controls_mod, _r4_sym)

_file_dialog_mod = _load_sibling_module("aero7_file_dialog")
if hasattr(_file_dialog_mod, "Aero7FileDialog"):
    Aero7FileDialog = _file_dialog_mod.Aero7FileDialog
    open_file_dialog = _file_dialog_mod.open_file_dialog
    save_file_dialog = _file_dialog_mod.save_file_dialog
    select_folder_dialog = _file_dialog_mod.select_folder_dialog
