#!/usr/bin/env python3
"""
Aero7 Control Panel - Personalization, Themes, Slideshow, Avatars, Fonts & Cairo Backend.

Includes:
  - 7 Classic Win7 Aero Themes (`BUILTIN_AERO_THEMES` / `AERO_THEMES`) + custom theme JSON
  - Wallpaper slideshow systemd timer/rotator generator (safe path quoting)
  - Window Color GSettings & HSV swatch math
  - Thread-safe avatar writer (`_AVATAR_WRITE_LOCK` + `tempfile.mkstemp`) & AccountsService sync
  - System font discovery (`fc-list` + Pango fallback) & PangoCairo specimen rendering
  - Permanent Design Lock (ADR-0001): NO Screensaver support.
"""

from __future__ import annotations

import colorsys
import copy
import datetime
import io
import json
import math
import os
import random
import re
import shutil
import subprocess
import tempfile
import threading
import time
import urllib.parse
from pathlib import Path
from typing import Any, Callable

import cairo
import gi

gi.require_version("Gtk", "4.0")
gi.require_version("Gdk", "4.0")
gi.require_version("Gio", "2.0")
gi.require_version("GdkPixbuf", "2.0")
gi.require_version("Pango", "1.0")
gi.require_version("PangoCairo", "1.0")

from gi.repository import Gdk, GdkPixbuf, Gio, GLib, Gtk, Pango, PangoCairo  # noqa: E402

try:
    from common.aero7_pixbuf import pixbuf_to_cairo_surface as _shared_pixbuf_to_surface
except Exception:
    _shared_pixbuf_to_surface = None  # type: ignore[assignment]

try:
    from common.aero7_window import (
        compute_win7_colorization_params,
        hex_to_win7_hsl,
        win7_hsl_to_hex,
    )
except Exception:
    def hex_to_win7_hsl(hex_color: str | None) -> tuple[float, float, float]:
        raw = (hex_color or "#74B8FC").strip().lstrip("#")
        if len(raw) == 6:
            r, g, b = int(raw[0:2], 16) / 255.0, int(raw[2:4], 16) / 255.0, int(raw[4:6], 16) / 255.0
        else:
            r, g, b = 116 / 255.0, 184 / 255.0, 252 / 255.0
        h, l_val, s_val = colorsys.rgb_to_hls(r, g, b)
        return ((h * 360.0) % 360.0, s_val, l_val)

    def win7_hsl_to_hex(h: float, s: float, l: float) -> str:
        r, g, b = colorsys.hls_to_rgb((float(h) % 360.0) / 360.0, max(0.0, min(1.0, float(l))), max(0.0, min(1.0, float(s))))
        return f"#{int(round(r * 255)):02X}{int(round(g * 255)):02X}{int(round(b * 255)):02X}"

    def compute_win7_colorization_params(
        hex_color: str | None,
        intensity_pct: float = 30.0,
        transparent: bool = True,
    ) -> dict[str, Any]:
        t = max(0.0, min(1.0, float(intensity_pct) / 100.0))
        norm = (hex_color or "#74B8FC").strip().upper()
        if not norm.startswith("#"):
            norm = f"#{norm}"
        return {
            "hex": norm,
            "intensity_pct": round(t * 100.0, 2),
            "transparent": bool(transparent),
            "ColorBalance": 0.74 if not transparent else round(0.02 + 0.62 * t, 4),
            "AfterglowBalance": 0.14 if not transparent else round(0.418, 4),
            "BlurBalance": 0.06 if not transparent else round(0.44, 4),
            "ReflectionIntensity": 0.425 if not transparent else 0.50,
            "glass_opacity": round(0.12 + t * (0.85 - 0.12), 4),
            "window_glass_opacity": round(0.10 + t * (0.75 - 0.10), 4),
            "streak_intensity": round(0.28 if transparent else 0.16, 4),
            "argb_u32": 0x6B74B8FC,
            "argb_hex": "0x6B74B8FC",
        }


def find_cp_ui_asset(*rel_parts: str) -> Path | None:
    """Locate optional local BYOA Win7 UI PNG asset (ADR-0005) with clean None fallback."""
    here = Path(__file__).resolve()
    rel = Path(*rel_parts)
    cp_dir = here.parent.parent
    candidates = [
        cp_dir / "assets" / rel,
        cp_dir / "assets" / rel.name,
        cp_dir.parent / "common" / "assets" / rel,
        Path.home() / ".local" / "share" / "aero7-apps" / "controlpanel" / "assets" / rel,
        Path.home() / ".local" / "share" / "aero7-apps" / "controlpanel" / "assets" / rel.name,
        Path.home() / ".local" / "share" / "aero7-apps" / "common" / "assets" / rel,
    ]
    if len(here.parents) > 4:
        candidates.append(here.parents[4] / "local-assets" / "ui" / rel)
    for cand in candidates:
        try:
            if cand.is_file():
                return cand
        except OSError:
            continue
    return None


def _load_cp_png_surface(*rel_parts: str) -> cairo.ImageSurface | None:
    asset = find_cp_ui_asset(*rel_parts)
    if asset is None:
        return None
    try:
        surf = cairo.ImageSurface.create_from_png(str(asset))
        if surf.get_width() > 0 and surf.get_height() > 0:
            return surf
    except Exception:
        return None
    return None

from . import hardware_backend as _hw_backend  # noqa: E402

_AVATAR_WRITE_LOCK = threading.Lock()


IMAGE_EXTS: frozenset[str] = frozenset({".png", ".jpg", ".jpeg", ".webp", ".bmp", ".svg"})


GLASS_SWATCHES: list[tuple[str, str]] = [
    ("sky", "#246BB2"),
    ("frost", "#5B9BD5"),
    ("twilight", "#1E3A5F"),
    ("emerald", "#1D7A5E"),
    ("ruby", "#9B2335"),
    ("amber", "#B86B1A"),
    ("violet", "#5E3A8C"),
    ("graphite", "#2C3A47"),
]


WIN7_GLASS_SWATCHES: list[tuple[str, str]] = [
    ("sky", "#74B8FC"),
    ("twilight", "#0046AD"),
    ("sea", "#0D8596"),
    ("forest", "#2A8B3E"),
    ("lime", "#92C51B"),
    ("sun", "#F0CE20"),
    ("pumpkin", "#E06B1A"),
    ("ruby", "#C91F28"),
    ("fuchsia", "#C6247C"),
    ("blush", "#E67FA2"),
    ("violet", "#6E3BA1"),
    ("lavender", "#8D5A94"),
    ("taupe", "#98844C"),
    ("chocolate", "#7A4824"),
    ("slate", "#555555"),
    ("frost", "#D4E2F0"),
]


BUILTIN_AERO_THEMES: list[dict[str, Any]] = [
    {
        "id": "windows7",
        "name_key": "pers.theme.windows7",
        "glass_tint_color": "#74B8FC",
        "glass_opacity": 0.34,
        "blur_radius": 10,
        "window_glass_opacity": 0.26,
        "window_blur_radius": 6,
        "streak_intensity": 0.30,
        "slideshow": False,
        "interval_minutes": 30,
        "sound_scheme": "Aero7-Sounds",
        "sound_label_key": "pers.snd.default",
        "wallpaper_primary": True,
        "palette": ("#0A3C7E", "#1977CC", "#74B8FC", "#BCE8FF"),
    },
    {
        "id": "architecture",
        "name_key": "pers.theme.architecture",
        "glass_tint_color": "#0046AD",
        "glass_opacity": 0.36,
        "blur_radius": 10,
        "window_glass_opacity": 0.28,
        "window_blur_radius": 6,
        "streak_intensity": 0.32,
        "slideshow": True,
        "interval_minutes": 30,
        "sound_scheme": "Aero7-Sounds-Cityscape",
        "sound_label_key": "pers.snd.cityscape",
        "wallpaper_primary": False,
        "palette": ("#061E4F", "#0046AD", "#4A8AE8", "#BBD8FF"),
    },
    {
        "id": "characters",
        "name_key": "pers.theme.characters",
        "glass_tint_color": "#98844C",
        "glass_opacity": 0.36,
        "blur_radius": 10,
        "window_glass_opacity": 0.28,
        "window_blur_radius": 6,
        "streak_intensity": 0.30,
        "slideshow": True,
        "interval_minutes": 30,
        "sound_scheme": "Aero7-Sounds-Characters",
        "sound_label_key": "pers.snd.characters",
        "wallpaper_primary": False,
        "palette": ("#4A3C1E", "#98844C", "#D4BC7A", "#F6E9C2"),
    },
    {
        "id": "landscapes",
        "name_key": "pers.theme.landscapes",
        "glass_tint_color": "#555555",
        "glass_opacity": 0.38,
        "blur_radius": 10,
        "window_glass_opacity": 0.30,
        "window_blur_radius": 6,
        "streak_intensity": 0.28,
        "slideshow": True,
        "interval_minutes": 30,
        "sound_scheme": "Aero7-Sounds-Landscape",
        "sound_label_key": "pers.snd.landscape",
        "wallpaper_primary": False,
        "palette": ("#1D2228", "#555555", "#8E969E", "#D6DDE4"),
    },
    {
        "id": "nature",
        "name_key": "pers.theme.nature",
        "glass_tint_color": "#8D5A94",
        "glass_opacity": 0.36,
        "blur_radius": 10,
        "window_glass_opacity": 0.28,
        "window_blur_radius": 6,
        "streak_intensity": 0.30,
        "slideshow": True,
        "interval_minutes": 30,
        "sound_scheme": "Aero7-Sounds-Garden",
        "sound_label_key": "pers.snd.garden",
        "wallpaper_primary": False,
        "palette": ("#381D42", "#8D5A94", "#C292C9", "#ECD4F0"),
    },
    {
        "id": "scenes",
        "name_key": "pers.theme.scenes",
        "glass_tint_color": "#6E3BA1",
        "glass_opacity": 0.38,
        "blur_radius": 10,
        "window_glass_opacity": 0.30,
        "window_blur_radius": 6,
        "streak_intensity": 0.32,
        "slideshow": True,
        "interval_minutes": 30,
        "sound_scheme": "Aero7-Sounds-Afternoon",
        "sound_label_key": "pers.snd.afternoon",
        "wallpaper_primary": False,
        "palette": ("#2B134C", "#6E3BA1", "#A874DC", "#DFC6FA"),
    },
    {
        "id": "china",
        "name_key": "pers.theme.china",
        "glass_tint_color": "#D6A172",
        "glass_opacity": 0.36,
        "blur_radius": 10,
        "window_glass_opacity": 0.28,
        "window_blur_radius": 6,
        "streak_intensity": 0.30,
        "slideshow": True,
        "interval_minutes": 30,
        "sound_scheme": "Aero7-Sounds-Calligraphy",
        "sound_label_key": "pers.snd.calligraphy",
        "wallpaper_primary": False,
        "palette": ("#5A2D18", "#B86E42", "#D6A172", "#F7DFC6"),
    },
]


SOUND_SCHEME_LABEL_MAP: dict[str, str] = {
    "": "pers.snd.none",
    "__none__": "pers.snd.none",
    "none": "pers.snd.none",
    "Aero7-Sounds": "pers.snd.default",
    "freedesktop": "pers.snd.default",
    "Aero7-Sounds-Cityscape": "pers.snd.cityscape",
    "Aero7-Sounds-Characters": "pers.snd.characters",
    "Aero7-Sounds-Landscape": "pers.snd.landscape",
    "Aero7-Sounds-Garden": "pers.snd.garden",
    "Aero7-Sounds-Afternoon": "pers.snd.afternoon",
    "Aero7-Sounds-Calligraphy": "pers.snd.calligraphy",
}


SLIDESHOW_INTERVALS: list[tuple[int, str]] = [
    (1, "pers.int.1m"),
    (5, "pers.int.5m"),
    (10, "pers.int.10m"),
    (15, "pers.int.15m"),
    (30, "pers.int.30m"),
    (60, "pers.int.60m"),
    (180, "pers.int.180m"),
    (360, "pers.int.360m"),
    (1440, "pers.int.1440m"),
]


SLIDESHOW_INTERVALS_SEC: list[tuple[int, str]] = [
    (10, "pers.int.10s"),
    (30, "pers.int.30s"),
    (60, "pers.int.1m"),
    (180, "pers.int.3m"),
    (300, "pers.int.5m"),
    (600, "pers.int.10m"),
    (900, "pers.int.15m"),
    (1200, "pers.int.20m"),
    (1800, "pers.int.30m"),
    (3600, "pers.int.60m"),
    (7200, "pers.int.120m"),
    (10800, "pers.int.180m"),
    (14400, "pers.int.240m"),
    (21600, "pers.int.360m"),
    (43200, "pers.int.720m"),
    (86400, "pers.int.1440m"),
]


SOLID_BG_COLORS: list[tuple[str, str]] = [
    ("#000000", "Black"),
    ("#3A6EA5", "Classic Blue"),
    ("#004E98", "Ocean Blue"),
    ("#1E3A5F", "Midnight Blue"),
    ("#246BB2", "Aero Blue"),
    ("#4A86C5", "Sky Blue"),
    ("#008080", "Teal"),
    ("#1D6F63", "Deep Teal"),
    ("#2E7D32", "Forest Green"),
    ("#4E6E3A", "Olive Green"),
    ("#5B4C2A", "Bronze"),
    ("#7A4824", "Chocolate"),
    ("#8B2635", "Burgundy"),
    ("#B83232", "Crimson"),
    ("#C65B1C", "Burnt Orange"),
    ("#B5891A", "Gold"),
    ("#6E3BA1", "Violet"),
    ("#582F68", "Plum"),
    ("#8D5A94", "Lavender"),
    ("#3B444B", "Charcoal"),
    ("#555555", "Slate Gray"),
    ("#7F8C8D", "Steel Gray"),
    ("#B8C4CC", "Silver"),
    ("#E6EEF5", "Ice White"),
]


DESKTOP_ICON_CHECKBOXES: list[tuple[str, str, bool]] = [
    ("desktop-show-computer", "dicons.chk.computer", True),
    ("desktop-show-home", "dicons.chk.home", True),
    ("desktop-show-network", "dicons.chk.network", False),
    ("desktop-show-trash", "dicons.chk.trash", True),
    ("desktop-show-control-panel", "dicons.chk.control_panel", True),
]


DESKTOP_ICON_SLOTS: list[tuple[str, str, str]] = [
    ("computer", "computer", "dicons.slot.computer"),
    ("home", "user-home", ""),
    ("network", "network-workgroup", "dicons.slot.network"),
    ("trash_full", "user-trash-full", "dicons.slot.trash_full"),
    ("trash_empty", "user-trash", "dicons.slot.trash_empty"),
]


DESKTOP_ICON_PICKER_BUILTINS: tuple[str, ...] = (
    "computer",
    "user-home",
    "network-workgroup",
    "user-trash-full",
    "user-trash",
    "preferences-system",
    "folder",
    "folder-open",
    "folder-documents",
    "folder-download",
    "folder-music",
    "folder-pictures",
    "folder-videos",
    "user-desktop",
    "drive-harddisk",
    "drive-optical",
    "drive-removable-media",
    "printer",
    "system-file-manager",
    "utilities-terminal",
    "web-browser",
    "utilities-system-monitor",
    "system-software-install",
    "accessories-screenshot",
    "system-users",
    "preferences-desktop-wallpaper",
    "aero7-photoviewer",
    "aero7-gadgets",
    "system-run",
    "text-x-generic",
    "application-pdf",
    "image-x-generic",
    "audio-x-generic",
    "video-x-generic",
    "application-x-archive",
    "dialog-information",
)


PICTURE_POSITIONS: list[tuple[str, str]] = [
    ("zoom", "pers.pos.zoom"),
    ("scaled", "pers.pos.scaled"),
    ("stretched", "pers.pos.stretched"),
    ("wallpaper", "pers.pos.wallpaper"),
    ("centered", "pers.pos.centered"),
]


PINNED_FONT_FAMILIES: tuple[str, ...] = (
    "Segoe UI",
    "Microsoft YaHei",
    "Selawik",
    "Consolas",
    "Noto Sans",
)


FONT_ANTIALIAS_OPTIONS: list[tuple[str, str]] = [
    ("rgba", "fnt.aa.rgba"),
    ("grayscale", "fnt.aa.grayscale"),
    ("none", "fnt.aa.none"),
]


FONT_HINTING_OPTIONS: list[tuple[str, str]] = [
    ("none", "fnt.hint.none"),
    ("slight", "fnt.hint.slight"),
    ("medium", "fnt.hint.medium"),
    ("full", "fnt.hint.full"),
]


PREVIEW_PT_SIZES: tuple[int, ...] = (10, 12, 16, 22, 30)


SYSTEMD_SERVICE_NAME = "aero7-wallpaper-slideshow.service"


SYSTEMD_TIMER_NAME = "aero7-wallpaper-slideshow.timer"


def _c_env() -> dict[str, str]:
    env = os.environ.copy()
    env["LC_ALL"] = "C"
    env["LANG"] = "C"
    return env


def _run_cmd(cmd: list[str], timeout: float = 4.0, force_c_locale: bool = True) -> tuple[int, str]:
    try:
        proc = subprocess.run(
            cmd,
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=timeout,
            env=_c_env() if force_c_locale else None,
            check=False,
        )
        return proc.returncode, proc.stdout
    except Exception:
        return -1, ""


def _clear_box(box: Gtk.Box) -> None:
    child = box.get_first_child()
    while child is not None:
        nxt = child.get_next_sibling()
        box.remove(child)
        child = nxt


def _clear_flowbox(fb: Gtk.FlowBox) -> None:
    child = fb.get_first_child()
    while child is not None:
        nxt = child.get_next_sibling()
        fb.remove(child)
        child = nxt


def _clear_listbox(lb: Gtk.ListBox) -> None:
    child = lb.get_first_child()
    while child is not None:
        nxt = child.get_next_sibling()
        lb.remove(child)
        child = nxt


def _load_gsettings(schema_id: str) -> Gio.Settings | None:
    try:
        src = Gio.SettingsSchemaSource.get_default()
        if src and src.lookup(schema_id, True):
            return Gio.Settings.new(schema_id)
    except Exception:
        pass
    return None


def _schema_has_key(gs: Gio.Settings | None, key: str) -> bool:
    if gs is None:
        return False
    try:
        schema = gs.get_property("settings-schema")
        if schema is not None:
            return bool(schema.has_key(key))
    except Exception:
        pass
    try:
        return key in gs.list_keys()
    except Exception:
        return False


def _hex_to_rgb(hex_str: str) -> tuple[float, float, float]:
    s = (hex_str or "").strip().lstrip("#")
    if len(s) != 6:
        return (0.14, 0.42, 0.70)
    try:
        return (
            int(s[0:2], 16) / 255.0,
            int(s[2:4], 16) / 255.0,
            int(s[4:6], 16) / 255.0,
        )
    except ValueError:
        return (0.14, 0.42, 0.70)


def _natural_sort_key(text: str) -> list[Any]:
    return [int(tok) if tok.isdigit() else tok.lower() for tok in re.split(r"(\d+)", text)]


def _safe_is_dir(path: Path) -> bool:
    try:
        return path.is_dir()
    except OSError:
        return False


def _safe_is_file(path: Path) -> bool:
    try:
        return path.is_file()
    except OSError:
        return False


def _write_text_lf_atomic(path: Path, text: str, mode: int | None = None) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.parent / f".{path.name}.aero7.tmp.{os.getpid()}"
    payload = text.replace("\r\n", "\n").encode("utf-8")
    try:
        tmp.write_bytes(payload)
        if mode is not None:
            try:
                os.chmod(tmp, mode)
            except OSError:
                pass
        os.replace(tmp, path)
    finally:
        try:
            if tmp.exists():
                tmp.unlink()
        except OSError:
            pass


def _clamp_float(val: Any, lo: float, hi: float, default: float) -> float:
    try:
        f = float(val)
        if math.isnan(f) or math.isinf(f):
            return default
        return max(lo, min(hi, f))
    except (TypeError, ValueError):
        return default


def _clamp_int(val: Any, lo: int, hi: int, default: int) -> int:
    try:
        return max(lo, min(hi, int(round(float(val)))))
    except (TypeError, ValueError):
        return default


def _uri_to_local_path(uri: str) -> Path | None:
    raw = (uri or "").strip().strip("'\"")
    if not raw:
        return None
    if raw.startswith("file://"):
        parsed = urllib.parse.urlparse(raw)
        decoded = urllib.parse.unquote(parsed.path)
        return Path(decoded) if decoded else None
    if raw.startswith("/"):
        return Path(raw)
    return None


def _path_to_file_uri(path: Path) -> str:
    try:
        return path.resolve().as_uri()
    except OSError:
        return "file://" + urllib.parse.quote(str(path))


def _config_root() -> Path:
    return Path.home() / ".config" / "aero7-glass"


def _themes_dir() -> Path:
    return _config_root() / "themes"


def _slideshow_config_path() -> Path:
    return _config_root() / "slideshow.json"


def _slideshow_rotator_path() -> Path:
    return _config_root() / "slideshow_rotator.py"


def _systemd_user_dir() -> Path:
    return Path.home() / ".config" / "systemd" / "user"


def _default_backgrounds_dir() -> Path:
    return Path.home() / ".local" / "share" / "backgrounds"


def _aero7_wallpapers_dir() -> Path:
    return _default_backgrounds_dir() / "aero7-glass"


def _active_theme_state_path() -> Path:
    return _config_root() / "active_theme.json"


def _rgb_to_hex(r: float, g: float, b: float) -> str:
    ri = max(0, min(255, int(round(r * 255.0))))
    gi = max(0, min(255, int(round(g * 255.0))))
    bi = max(0, min(255, int(round(b * 255.0))))
    return f"#{ri:02X}{gi:02X}{bi:02X}"


def _hex_to_hsv(hex_str: str) -> tuple[float, float, float]:
    """Convert #RRGGBB to (h_deg [0..360], s_pct [0..100], v_pct [0..100])."""
    r, g, b = _hex_to_rgb(hex_str)
    h, s, v = colorsys.rgb_to_hsv(r, g, b)
    return (h * 360.0, s * 100.0, v * 100.0)


def _hsv_to_hex(h_deg: float, s_pct: float, v_pct: float) -> str:
    """Convert (h_deg [0..360], s_pct [0..100], v_pct [0..100]) to #RRGGBB."""
    h = (float(h_deg) % 360.0) / 360.0
    s = max(0.0, min(1.0, float(s_pct) / 100.0))
    v = max(0.0, min(1.0, float(v_pct) / 100.0))
    r, g, b = colorsys.hsv_to_rgb(h, s, v)
    return _rgb_to_hex(r, g, b)


def _hex_to_hsl(hex_str: str) -> tuple[float, float, float]:
    """Convert #RRGGBB to Win7 Color Mixer HSL (h_deg [0..360], s_pct [0..100], l_pct [0..100])."""
    h_deg, s01, l01 = hex_to_win7_hsl(hex_str)
    return (h_deg, s01 * 100.0, l01 * 100.0)


def _hsl_to_hex(h_deg: float, s_pct: float, l_pct: float) -> str:
    """Convert Win7 Color Mixer HSL (h_deg [0..360], s_pct [0..100], l_pct [0..100]) to #RRGGBB."""
    return win7_hsl_to_hex(h_deg, float(s_pct) / 100.0, float(l_pct) / 100.0)


def default_dwm_config_toml_path() -> Path:
    xdg = os.environ.get("XDG_CONFIG_HOME", "").strip()
    base = Path(xdg) if xdg else (Path.home() / ".config")
    return base / "aero7-dwm" / "config.toml"


def mirror_colorization_to_dwm_config_toml(
    hex_color: str,
    intensity_pct: float,
    transparent: bool = True,
    *,
    config_path: Path | None = None,
) -> dict[str, Any]:
    """
    Compute full 4-parameter Win7 colorization and mirror keys into
    `~/.config/aero7-dwm/config.toml` while preserving all existing unrelated keys.
    """
    params = compute_win7_colorization_params(hex_color, intensity_pct, transparent)
    target = config_path if config_path is not None else default_dwm_config_toml_path()

    updates: dict[str, str] = {
        "glass_tint_hex": f'"{params["hex"]}"',
        "glass_opacity": f'{params["glass_opacity"]:.4f}',
        "glass_transparency": "true" if params["transparent"] else "false",
        "reflection_intensity": f'{params["ReflectionIntensity"]:.4f}',
        "enable_blur": "true" if params["transparent"] else "false",
    }

    existing_lines: list[str] = []
    try:
        if target.is_file():
            existing_lines = target.read_text(encoding="utf-8", errors="replace").splitlines()
    except OSError:
        existing_lines = []

    seen: set[str] = set()
    out_lines: list[str] = []
    key_re = re.compile(r"^(\s*)([A-Za-z0-9_-]+)(\s*=\s*)(.*)$")
    for raw in existing_lines:
        m = key_re.match(raw)
        if m and m.group(2) in updates:
            k = m.group(2)
            if k not in seen:
                out_lines.append(f"{m.group(1)}{k} = {updates[k]}")
                seen.add(k)
            continue
        out_lines.append(raw)

    for k, val_str in updates.items():
        if k not in seen:
            out_lines.append(f"{k} = {val_str}")

    payload = "\n".join(out_lines).rstrip("\n") + "\n"
    try:
        target.parent.mkdir(parents=True, exist_ok=True)
        fd, tmp_name = tempfile.mkstemp(prefix=".config.", suffix=".tmp", dir=str(target.parent), text=True)
        tmp_path = Path(tmp_name)
        try:
            with os.fdopen(fd, "w", encoding="utf-8", newline="\n") as fh:
                fh.write(payload)
                fh.flush()
            os.replace(tmp_path, target)
        finally:
            if tmp_path.exists():
                try:
                    tmp_path.unlink()
                except OSError:
                    pass
    except Exception:
        pass
    return params


_WIN7_STYLE_TO_GNOME: dict[str, str] = {
    "10": "zoom",       # Fill
    "6": "scaled",      # Fit
    "2": "stretched",   # Stretch
    "0": "centered",    # Center (or wallpaper when TileWallpaper=1)
    "22": "spanned",
}

_GNOME_TO_WIN7_STYLE: dict[str, tuple[str, str]] = {
    "zoom": ("10", "0"),
    "scaled": ("6", "0"),
    "stretched": ("2", "0"),
    "wallpaper": ("0", "1"),
    "centered": ("0", "0"),
    "spanned": ("22", "0"),
}


def parse_win7_theme_ini(text: str) -> dict[str, Any]:
    """
    Parse a real Windows 7 `.theme` INI file supporting `[Theme]`,
    `[Control Panel\\Desktop]`, `[VisualStyles]`, `[Slideshow]`, and `[Sounds]`.
    """
    sections: dict[str, dict[str, str]] = {}
    cur_sec = ""
    for raw_line in (text or "").splitlines():
        line = raw_line.strip()
        if not line or line.startswith((";", "#")):
            continue
        if line.startswith("[") and line.endswith("]"):
            cur_sec = line[1:-1].strip().lower()
            sections.setdefault(cur_sec, {})
            continue
        if "=" in line and cur_sec:
            k, v = line.split("=", 1)
            sections[cur_sec][k.strip().lower()] = v.strip()

    theme_sec = sections.get("theme", {})
    desk_sec = sections.get("control panel\\desktop", {})
    vs_sec = sections.get("visualstyles", {})
    slide_sec = sections.get("slideshow", {})
    snd_sec = sections.get("sounds", {})

    display_name = theme_sec.get("displayname", "").strip() or "Imported Windows 7 Theme"
    wallpaper = desk_sec.get("wallpaper", "").strip()
    tile_wp = desk_sec.get("tilewallpaper", "0").strip() == "1"
    wp_style = desk_sec.get("wallpaperstyle", "10").strip()
    if tile_wp and wp_style == "0":
        picture_options = "wallpaper"
    else:
        picture_options = _WIN7_STYLE_TO_GNOME.get(wp_style, "zoom")

    # Parse [VisualStyles] ColorizationColor=0xAARRGGBB or #RRGGBB
    tint_hex = "#74B8FC"
    glass_opacity = 0.34
    raw_color = vs_sec.get("colorizationcolor", "").strip()
    if raw_color:
        cleaned = raw_color.lower().removeprefix("0x").lstrip("#")
        if len(cleaned) == 8:
            try:
                alpha_b = int(cleaned[0:2], 16)
                tint_hex = f"#{cleaned[2:8].upper()}"
                glass_opacity = round(max(0.12, min(0.85, alpha_b / 255.0)), 3)
            except ValueError:
                pass
        elif len(cleaned) == 6:
            try:
                int(cleaned, 16)
                tint_hex = f"#{cleaned.upper()}"
            except ValueError:
                pass

    transparency = vs_sec.get("transparency", "1").strip().lower() not in ("0", "false", "no")

    # Parse [Slideshow]
    interval_ms_raw = slide_sec.get("interval", "")
    slideshow_interval_mins = 30
    if interval_ms_raw:
        try:
            ms_val = int(interval_ms_raw)
            if ms_val > 0:
                slideshow_interval_mins = max(1, int(round(ms_val / 60000.0)))
        except ValueError:
            pass
    slideshow_shuffle = slide_sec.get("shuffle", "0").strip() in ("1", "true", "yes")
    images_root = slide_sec.get("imagesrootpath", "").strip()
    slide_items: list[str] = []
    for k, v in sorted(slide_sec.items()):
        if re.fullmatch(r"item\d+path", k) and v.strip():
            slide_items.append(v.strip())
    if wallpaper and not slide_items:
        slide_items = [wallpaper]

    sound_scheme = snd_sec.get("schemename", "").strip() or "Aero7-Sounds"

    return {
        "name": display_name,
        "display_name": display_name,
        "wallpaper": wallpaper,
        "picture_options": picture_options,
        "tint": tint_hex,
        "glass_opacity": glass_opacity,
        "transparency": transparency,
        "visual_style_path": vs_sec.get("path", ""),
        "color_style": vs_sec.get("colorstyle", "NormalColor"),
        "slideshow_enabled": bool(slide_sec),
        "slideshow_interval_mins": slideshow_interval_mins,
        "slideshow_shuffle": slideshow_shuffle,
        "slideshow_root": images_root,
        "wallpapers": slide_items,
        "sound_scheme": sound_scheme,
    }


def export_win7_theme_ini(theme_dict: dict[str, Any]) -> str:
    """
    Serialize an Aero7 theme dict to authentic Windows 7 `.theme` INI text
    supporting `[Theme]`, `[Control Panel\\Desktop]`, `[VisualStyles]`,
    `[Slideshow]`, and `[Sounds]`.
    """
    name = str(theme_dict.get("name") or theme_dict.get("display_name") or "Aero7 Custom Theme").strip()
    wallpaper = str(theme_dict.get("wallpaper") or "").strip()
    wallpapers = [str(w).strip() for w in (theme_dict.get("wallpapers") or []) if str(w).strip()]
    if not wallpaper and wallpapers:
        wallpaper = wallpapers[0]
    pic_opt = str(theme_dict.get("picture_options") or "zoom").strip().lower()
    wp_style, tile_wp = _GNOME_TO_WIN7_STYLE.get(pic_opt, ("10", "0"))

    tint_raw = str(theme_dict.get("tint") or "#74B8FC").strip().lstrip("#").upper()
    if len(tint_raw) != 6:
        tint_raw = "74B8FC"
    try:
        gop = float(theme_dict.get("glass_opacity", 0.34))
    except (TypeError, ValueError):
        gop = 0.34
    alpha_b = max(0x1F, min(0xFF, int(round(max(0.12, min(0.95, gop)) * 255.0))))
    colorization_hex = f"0X{alpha_b:02X}{tint_raw}"
    transparent = bool(theme_dict.get("transparency", True))
    sound_scheme = str(theme_dict.get("sound_scheme") or "Aero7-Sounds").strip()

    lines = [
        "; Aero7 Glass Suite - Windows 7 Theme Package",
        "[Theme]",
        f"DisplayName={name}",
        "",
        "[Control Panel\\Desktop]",
        f"Wallpaper={wallpaper}",
        f"TileWallpaper={tile_wp}",
        f"WallpaperStyle={wp_style}",
        "",
        "[VisualStyles]",
        "Path=%ResourceDir%\\Themes\\Aero\\Aero.msstyles",
        "ColorStyle=NormalColor",
        "Size=NormalSize",
        f"ColorizationColor={colorization_hex}",
        f"Transparency={'1' if transparent else '0'}",
        "AutoColorization=0",
        "",
    ]

    if wallpapers or theme_dict.get("slideshow_enabled"):
        try:
            mins = max(1, int(theme_dict.get("slideshow_interval_mins", 30)))
        except (TypeError, ValueError):
            mins = 30
        shuffle = "1" if theme_dict.get("slideshow_shuffle") else "0"
        root_dir = str(theme_dict.get("slideshow_root") or (str(Path(wallpapers[0]).parent) if wallpapers else ""))
        lines.extend(
            [
                "[Slideshow]",
                f"Interval={mins * 60000}",
                f"Shuffle={shuffle}",
                f"ImagesRootPath={root_dir}",
            ]
        )
        for idx, wp_item in enumerate(wallpapers):
            lines.append(f"Item{idx}Path={wp_item}")
        lines.append("")

    lines.extend(
        [
            "[Sounds]",
            f"SchemeName={sound_scheme}",
            "",
        ]
    )
    return "\n".join(lines)


def _find_win7_swatch_name(hex_str: str, t_fn: Callable[..., str]) -> str:
    norm = (hex_str or "").strip().upper()
    for sw_key, sw_hex in WIN7_GLASS_SWATCHES:
        if sw_hex.upper() == norm:
            return t_fn(f"wswatch.{sw_key}")
    return t_fn("pers.bottom.color_custom", hex=norm or "#74B8FC")


def _find_matching_win7_swatch_hex(hex_str: str) -> str:
    """Return exact matching Win7 swatch hex or the perceptually closest HSV/RGB swatch."""
    norm = (hex_str or "#74B8FC").strip().upper()
    for _sw_key, sw_hex in WIN7_GLASS_SWATCHES:
        if sw_hex.upper() == norm:
            return sw_hex.upper()
    r0, g0, b0 = _hex_to_rgb(norm)
    h0, s0, v0 = colorsys.rgb_to_hsv(r0, g0, b0)
    best_hex = WIN7_GLASS_SWATCHES[0][1].upper()
    best_dist = 1e9
    for _sw_key, sw_hex in WIN7_GLASS_SWATCHES:
        r1, g1, b1 = _hex_to_rgb(sw_hex)
        if s0 < 0.14:
            # Neutral / grey tints: compare directly in RGB space
            dist = (r0 - r1) ** 2 + (g0 - g1) ** 2 + (b0 - b1) ** 2
        else:
            h1, s1, v1 = colorsys.rgb_to_hsv(r1, g1, b1)
            dh = abs(h0 - h1)
            if dh > 0.5:
                dh = 1.0 - dh
            # Strongly weight hue affinity so blues always map to Sky/Twilight/Sea, never Lavender
            hue_pen = (dh * 4.4) ** 2 if s1 >= 0.14 else 1.8
            dist = hue_pen + 0.55 * (s0 - s1) ** 2 + 0.35 * (v0 - v1) ** 2
        if dist < best_dist:
            best_dist = dist
            best_hex = sw_hex.upper()
    return best_hex


def _read_transparency_enabled(aero_gs: Gio.Settings | None) -> bool:
    """Read enable-glass-transparency safely, falling back to opacity threshold on old schemas."""
    if aero_gs is None:
        return True
    try:
        if _schema_has_key(aero_gs, "enable-glass-transparency"):
            return bool(aero_gs.get_boolean("enable-glass-transparency"))
        g_op = float(aero_gs.get_double("glass-opacity")) if _schema_has_key(aero_gs, "glass-opacity") else 0.34
        w_op = (
            float(aero_gs.get_double("window-glass-opacity"))
            if _schema_has_key(aero_gs, "window-glass-opacity")
            else 0.26
        )
        return not (g_op >= 0.82 and w_op >= 0.72)
    except Exception:
        return True


def _write_transparency_enabled(
    aero_gs: Gio.Settings | None,
    enabled: bool,
    fallback_intensity: float = 0.30,
    fallback_blur: tuple[int, int] = (26, 22),
) -> None:
    """Write enable-glass-transparency, or fall back smoothly to opacity/blur on older schemas."""
    if aero_gs is None:
        return
    try:
        if _schema_has_key(aero_gs, "enable-glass-transparency"):
            aero_gs.set_boolean("enable-glass-transparency", bool(enabled))
            return
        if not enabled:
            if _schema_has_key(aero_gs, "glass-opacity"):
                aero_gs.set_double("glass-opacity", 0.85)
            if _schema_has_key(aero_gs, "window-glass-opacity"):
                aero_gs.set_double("window-glass-opacity", 0.75)
            if _schema_has_key(aero_gs, "blur-radius"):
                aero_gs.set_int("blur-radius", 0)
            if _schema_has_key(aero_gs, "window-blur-radius"):
                aero_gs.set_int("window-blur-radius", 0)
        else:
            t_val = _clamp_float(fallback_intensity, 0.0, 1.0, 0.30)
            g_op = round(0.12 + t_val * (0.80 - 0.12), 2)
            w_op = round(0.10 + t_val * (0.70 - 0.10), 2)
            if _schema_has_key(aero_gs, "glass-opacity"):
                aero_gs.set_double("glass-opacity", _clamp_float(g_op, 0.12, 0.85, 0.34))
            if _schema_has_key(aero_gs, "window-glass-opacity"):
                aero_gs.set_double("window-glass-opacity", _clamp_float(w_op, 0.10, 0.75, 0.26))
            if _schema_has_key(aero_gs, "blur-radius"):
                aero_gs.set_int("blur-radius", _clamp_int(fallback_blur[0], 0, 64, 10))
            if _schema_has_key(aero_gs, "window-blur-radius"):
                aero_gs.set_int("window-blur-radius", _clamp_int(fallback_blur[1], 0, 48, 6))
    except Exception:
        pass


def get_active_sound_scheme_id() -> str:
    """Read current active sound scheme ID via Track C helper or org.gnome.desktop.sound."""
    fn = getattr(_hw_backend, "get_active_sound_scheme_summary", None)
    if callable(fn):
        try:
            res = fn()
            if isinstance(res, tuple) and len(res) >= 1 and isinstance(res[0], str) and res[0].strip():
                return res[0].strip()
        except Exception:
            pass
    snd_gs = _load_gsettings("org.gnome.desktop.sound")
    if snd_gs is None:
        return "Aero7-Sounds"
    try:
        if _schema_has_key(snd_gs, "event-sounds") and not snd_gs.get_boolean("event-sounds"):
            return "__none__"
        if _schema_has_key(snd_gs, "theme-name"):
            return (snd_gs.get_string("theme-name") or "").strip() or "Aero7-Sounds"
    except Exception:
        pass
    return "Aero7-Sounds"


def get_active_sound_scheme_summary(t_fn: Callable[..., str]) -> str:
    """Resolve human-readable sound scheme summary via Track C helper or GSettings fallback."""
    fn = getattr(_hw_backend, "get_active_sound_scheme_summary", None)
    if callable(fn):
        try:
            res = fn()
            if isinstance(res, tuple) and len(res) >= 2:
                sid = str(res[0] or "").strip()
                lbl = str(res[1] or "").strip()
                if lbl:
                    return lbl
                if sid in SOUND_SCHEME_LABEL_MAP:
                    return t_fn(SOUND_SCHEME_LABEL_MAP[sid])
            elif isinstance(res, str) and res.strip():
                return res.strip()
        except Exception:
            pass
    scheme_id = get_active_sound_scheme_id()
    lbl_key = SOUND_SCHEME_LABEL_MAP.get(scheme_id)
    if lbl_key:
        return t_fn(lbl_key)
    return scheme_id or t_fn("pers.snd.default")


def apply_sound_scheme(scheme_id: str) -> bool:
    """Apply a Win7/Aero7 sound scheme via Track C helper or org.gnome.desktop.sound fallback."""
    fn = getattr(_hw_backend, "apply_sound_scheme", None)
    if callable(fn):
        try:
            fn(scheme_id)
            return True
        except Exception:
            pass
    snd_gs = _load_gsettings("org.gnome.desktop.sound")
    if snd_gs is None:
        return False
    try:
        is_silent = (not scheme_id) or (scheme_id in ("__none__", "none"))
        if _schema_has_key(snd_gs, "event-sounds"):
            snd_gs.set_boolean("event-sounds", not is_silent)
        if _schema_has_key(snd_gs, "theme-name"):
            snd_gs.set_string("theme-name", "" if is_silent else str(scheme_id))
        return True
    except Exception:
        return False


def _read_desktop_custom_icons(aero_gs: Gio.Settings | None) -> dict[str, str]:
    """Read desktop-custom-icons JSON map safely from GSettings."""
    if aero_gs is None or not _schema_has_key(aero_gs, "desktop-custom-icons"):
        return {}
    try:
        raw = aero_gs.get_string("desktop-custom-icons") or ""
        if not raw.strip():
            return {}
        parsed = json.loads(raw)
        if isinstance(parsed, dict):
            return {
                str(k): str(v).strip()
                for k, v in parsed.items()
                if isinstance(k, str) and isinstance(v, str) and str(v).strip()
            }
    except Exception:
        pass
    return {}


def load_active_theme_state() -> dict[str, Any]:
    path = _active_theme_state_path()
    if not _safe_is_file(path):
        return {}
    try:
        raw = json.loads(path.read_text(encoding="utf-8"))
        return raw if isinstance(raw, dict) else {}
    except (OSError, ValueError, TypeError):
        return {}


def save_active_theme_state(state: dict[str, Any]) -> None:
    try:
        _write_text_lf_atomic(
            _active_theme_state_path(),
            json.dumps(state, indent=2, ensure_ascii=False) + "\n",
        )
    except OSError:
        pass


def cleanup_personalize_timers(win: Any) -> None:
    """Cancel any pending timers owned by pages_personalize on window close."""
    timers: dict[str, int] | None = getattr(win, "_pers_timers", None)
    if not timers:
        return
    for tid in list(timers.values()):
        if tid:
            try:
                GLib.source_remove(tid)
            except Exception:
                pass
    timers.clear()


def _avatar_search_dirs() -> list[Path]:
    home = Path.home()
    here = Path(__file__).resolve()
    cands = [
        home / ".local" / "share" / "aero7-avatars",
        Path("/usr/share/aero7-avatars"),
        Path("/usr/local/share/aero7-avatars"),
        here.parents[3] / "dist" / "avatars" if len(here.parents) >= 4 else here.parent,
    ]
    out: list[Path] = []
    seen: set[str] = set()
    for d in cands:
        key = str(d)
        if key not in seen:
            seen.add(key)
            out.append(d)
    return out


def format_avatar_label(path: Path) -> str:
    stem = path.stem
    low = stem.lower()
    if low == "user":
        return "Default User"
    if low == "guest":
        return "Guest"
    m = re.fullmatch(r"usertile(\d+)", low)
    if m:
        return f"Win7 Tile #{int(m.group(1))}"
    if low.startswith("aero7-"):
        words = [w.capitalize() for w in stem[6:].replace("_", "-").split("-") if w]
        return " ".join(words) if words else stem
    words = [w.capitalize() for w in re.split(r"[-_\s]+", stem) if w]
    return " ".join(words) if words else stem


def discover_avatars() -> list[dict[str, Any]]:
    """
    Scan ~/.local/share/aero7-avatars/ (and fallbacks) safely.
    Returns list of dicts: {path, name, label, group ('aero7'|'win7')}.
    """
    found: list[dict[str, Any]] = []
    seen_names: set[str] = set()

    for base_dir in _avatar_search_dirs():
        if not _safe_is_dir(base_dir):
            continue
        try:
            entries = list(base_dir.iterdir())
        except OSError:
            continue
        for entry in entries:
            try:
                if not entry.is_file():
                    continue
                if entry.suffix.lower() not in IMAGE_EXTS:
                    continue
                fname = entry.name
                if fname.startswith(".") or fname.lower() in seen_names:
                    continue
                seen_names.add(fname.lower())
                group = "aero7" if fname.lower().startswith("aero7-") else "win7"
                found.append(
                    {
                        "path": entry,
                        "name": fname,
                        "label": format_avatar_label(entry),
                        "group": group,
                    }
                )
            except OSError:
                continue
        if found:
            break

    # Final fallback: single bundled user-avatar.png if library directory is absent
    if not found:
        for fb in (
            Path(__file__).resolve().parent.parent / "common" / "assets" / "user-avatar.png",
            Path.home() / ".local" / "share" / "aero7-apps" / "common" / "assets" / "user-avatar.png",
            Path.home()
            / ".local"
            / "share"
            / "gnome-shell"
            / "extensions"
            / "aero7-glass@aero7-theme"
            / "assets"
            / "user-avatar.png",
        ):
            if _safe_is_file(fb):
                found.append(
                    {
                        "path": fb,
                        "name": fb.name,
                        "label": format_avatar_label(fb),
                        "group": "aero7",
                    }
                )
                break

    # Sort: Aero7 Glass open-source tiles and Classic Win7 tiles in natural numeric order
    def _sort_key(item: dict[str, Any]) -> tuple[int, list[Any]]:
        grp_ord = 0 if item["group"] == "win7" else 1
        name_low = item["name"].lower()
        if name_low == "user.png":
            return (0, [0, "user"])
        if name_low == "guest.png":
            return (0, [1, "guest"])
        return (grp_ord, [2, *_natural_sort_key(item["name"])])

    found.sort(key=_sort_key)
    return found


def _load_square_cropped_pixbuf(src_path: Path, size: int) -> GdkPixbuf.Pixbuf | None:
    """Load an image, respect EXIF orientation, center-crop to square, and scale."""
    try:
        pb = GdkPixbuf.Pixbuf.new_from_file(str(src_path))
    except Exception:
        return None
    if pb is None:
        return None
    try:
        oriented = pb.apply_embedded_orientation()
        if oriented is not None:
            pb = oriented
    except Exception:
        pass
    w = pb.get_width()
    h = pb.get_height()
    if w <= 0 or h <= 0:
        return None
    side = min(w, h)
    x = max(0, (w - side) // 2)
    y = max(0, (h - side) // 2)
    try:
        square = pb.new_subpixbuf(x, y, side, side) if (w != h) else pb
        if square.get_width() == size and square.get_height() == size:
            return square
        return square.scale_simple(size, size, GdkPixbuf.InterpType.HYPER)
    except Exception:
        return None


def save_avatar_as_face(src_path: Path, target_path: Path | None = None) -> tuple[bool, str]:
    """
    Center-crop and scale `src_path` to a 128x128 PNG and atomically save as `~/.face`
    (also refreshes `~/.face.icon` if present so legacy greeter lookups never read stale data).
    Returns `(ok, error_message)`.
    """
    face_path = target_path or (Path.home() / ".face")
    if not _safe_is_file(src_path):
        return False, f"File not found: {src_path}"

    scaled = _load_square_cropped_pixbuf(src_path, 128)
    if scaled is None:
        return False, f"Unsupported or unreadable image: {src_path.name}"

    tmp_path: Path | None = None
    with _AVATAR_WRITE_LOCK:
        try:
            face_path.parent.mkdir(parents=True, exist_ok=True)
            fd, tmp_name = tempfile.mkstemp(prefix=".face.aero7.", suffix=".tmp", dir=str(face_path.parent))
            os.close(fd)
            tmp_path = Path(tmp_name)
            scaled.savev(str(tmp_path), "png", [], [])
            try:
                os.chmod(tmp_path, 0o644)
            except OSError:
                pass
            os.replace(tmp_path, face_path)
            tmp_path = None

            # Keep pre-existing ~/.face.icon in lockstep so no stale dotfile shadows ~/.face
            if face_path.name == ".face":
                face_icon_path = face_path.parent / ".face.icon"
                if _safe_is_file(face_icon_path) and not face_icon_path.is_symlink():
                    tmp_icon: Path | None = None
                    try:
                        fd_i, tmp_i_name = tempfile.mkstemp(
                            prefix=".face.icon.aero7.",
                            suffix=".tmp",
                            dir=str(face_path.parent),
                        )
                        os.close(fd_i)
                        tmp_icon = Path(tmp_i_name)
                        shutil.copy2(face_path, tmp_icon)
                        try:
                            os.chmod(tmp_icon, 0o644)
                        except OSError:
                            pass
                        os.replace(tmp_icon, face_icon_path)
                        tmp_icon = None
                    except OSError:
                        pass
                    finally:
                        if tmp_icon is not None:
                            try:
                                if tmp_icon.exists():
                                    tmp_icon.unlink()
                            except OSError:
                                pass
            return True, ""
        except (OSError, GLib.Error) as exc:
            return False, str(exc)
        except Exception as exc:
            return False, str(exc)
        finally:
            if tmp_path is not None:
                try:
                    if tmp_path.exists():
                        tmp_path.unlink()
                except OSError:
                    pass


def _resolve_accounts_user_obj_path(
    conn: Any,
    uid: int,
    username: str | None = None,
) -> str:
    """Resolve `/org/freedesktop/Accounts/User<uid>` via system D-Bus FindUserById/Name."""
    fallback = f"/org/freedesktop/Accounts/User{uid}"
    if conn is None:
        return fallback
    try:
        res = conn.call_sync(
            "org.freedesktop.Accounts",
            "/org/freedesktop/Accounts",
            "org.freedesktop.Accounts",
            "FindUserById",
            GLib.Variant("(x)", (int(uid),)),
            GLib.VariantType("(o)"),
            Gio.DBusCallFlags.NONE,
            4000,
            None,
        )
        if res is not None:
            obj_path = str(res.unpack()[0])
            if obj_path.startswith("/org/freedesktop/Accounts/"):
                return obj_path
    except Exception:
        pass
    if username:
        try:
            res = conn.call_sync(
                "org.freedesktop.Accounts",
                "/org/freedesktop/Accounts",
                "org.freedesktop.Accounts",
                "FindUserByName",
                GLib.Variant("(s)", (str(username),)),
                GLib.VariantType("(o)"),
                Gio.DBusCallFlags.NONE,
                4000,
                None,
            )
            if res is not None:
                obj_path = str(res.unpack()[0])
                if obj_path.startswith("/org/freedesktop/Accounts/"):
                    return obj_path
        except Exception:
            pass
    return fallback


def _get_accounts_icon_file(conn: Any, obj_path: str) -> str:
    """Query `org.freedesktop.Accounts.User.IconFile` property over system D-Bus."""
    if conn is None:
        return ""
    try:
        res = conn.call_sync(
            "org.freedesktop.Accounts",
            obj_path,
            "org.freedesktop.DBus.Properties",
            "Get",
            GLib.Variant("(ss)", ("org.freedesktop.Accounts.User", "IconFile")),
            GLib.VariantType("(v)"),
            Gio.DBusCallFlags.NONE,
            3000,
            None,
        )
        if res is not None:
            val = res.unpack()[0]
            return str(val or "")
    except Exception:
        pass
    return ""


def _call_set_icon_file_dbus(conn: Any, obj_path: str, icon_path: str) -> bool:
    """Invoke `org.freedesktop.Accounts.User.SetIconFile` via Gio, busctl, or gdbus."""
    if conn is not None:
        try:
            conn.call_sync(
                "org.freedesktop.Accounts",
                obj_path,
                "org.freedesktop.Accounts.User",
                "SetIconFile",
                GLib.Variant("(s)", (icon_path,)),
                None,
                Gio.DBusCallFlags.NONE,
                4000,
                None,
            )
            return True
        except Exception:
            pass

    if shutil.which("busctl"):
        rc, _ = _run_cmd(
            [
                "busctl",
                "--system",
                "call",
                "org.freedesktop.Accounts",
                obj_path,
                "org.freedesktop.Accounts.User",
                "SetIconFile",
                "s",
                icon_path,
            ],
            timeout=4.0,
        )
        if rc == 0:
            return True

    if shutil.which("gdbus"):
        gvar = "'" + icon_path.replace("\\", "\\\\").replace("'", "\\'") + "'"
        rc, _ = _run_cmd(
            [
                "gdbus",
                "--system",
                "call",
                "--dest",
                "org.freedesktop.Accounts",
                "--object-path",
                obj_path,
                "--method",
                "org.freedesktop.Accounts.User.SetIconFile",
                gvar,
            ],
            timeout=4.0,
        )
        if rc == 0:
            return True

    return False


def _sync_accounts_service_direct_file(face_path: Path, username: str) -> bool:
    """
    Direct file fallback when running with write access to `/var/lib/AccountsService/icons/`
    (ensures 0644 world-readable portrait and matching `Icon=` key for GDM cold-start).
    """
    if not username or "/" in username or "\\" in username or ".." in username:
        return False
    icons_dir = Path("/var/lib/AccountsService/icons")
    users_dir = Path("/var/lib/AccountsService/users")
    if not icons_dir.is_dir():
        return False
    dst_icon = icons_dir / username
    tmp_icon: Path | None = None
    with _AVATAR_WRITE_LOCK:
        try:
            fd, tmp_name = tempfile.mkstemp(
                prefix=f".{username}.aero7.",
                suffix=".tmp",
                dir=str(icons_dir),
            )
            os.close(fd)
            tmp_icon = Path(tmp_name)
            shutil.copy2(face_path, tmp_icon)
            os.chmod(tmp_icon, 0o644)
            os.replace(tmp_icon, dst_icon)
            tmp_icon = None
        except OSError:
            return False
        finally:
            if tmp_icon is not None:
                try:
                    if tmp_icon.exists():
                        tmp_icon.unlink()
                except OSError:
                    pass

    if users_dir.is_dir():
        user_cfg = users_dir / username
        try:
            existing = user_cfg.read_text(encoding="utf-8") if user_cfg.is_file() else ""
            lines = existing.splitlines()
            icon_line = f"Icon={dst_icon}"
            in_user_sec = False
            replaced = False
            has_user_sec = False
            out_lines: list[str] = []
            for line in lines:
                stripped = line.strip()
                if stripped.startswith("[") and stripped.endswith("]"):
                    if in_user_sec and not replaced:
                        out_lines.append(icon_line)
                        replaced = True
                    in_user_sec = stripped == "[User]"
                    if in_user_sec:
                        has_user_sec = True
                    out_lines.append(line)
                    continue
                if in_user_sec and stripped.startswith("Icon="):
                    out_lines.append(icon_line)
                    replaced = True
                else:
                    out_lines.append(line)
            if not has_user_sec:
                if out_lines and out_lines[-1] != "":
                    out_lines.append("")
                out_lines.extend(["[User]", icon_line])
            elif not replaced:
                out_lines.append(icon_line)
            user_cfg.write_bytes(("\n".join(out_lines) + "\n").encode("utf-8"))
            os.chmod(user_cfg, 0o644)
        except OSError:
            pass
    return True


def sync_accounts_service_avatar(
    face_path: Path,
    username: str | None = None,
) -> bool:
    """
    Synchronize `~/.face` into AccountsService (`/var/lib/AccountsService/icons/<user>`)
    so GDM cold-boot login screen displays the updated user avatar even when `$HOME` is 0700.

    Strategy:
      1. Resolve `org.freedesktop.Accounts` user object path via native `Gio.DBus` (`FindUserById`/`FindUserByName`).
      2. Call `SetIconFile` with `~/.face` (fallback to `busctl`/`gdbus`).
      3. If `accounts-daemon` cannot read hidden `~/.face` (e.g. strict 0700/SELinux) or kept a stale path,
         retry via a temporary `0644` non-hidden PNG in `/tmp` so `accounts-daemon` copies it into
         `/var/lib/AccountsService/icons/<username>`, verifying the resulting `IconFile` before cleanup.
      4. Final fallback: direct atomic write to `/var/lib/AccountsService/icons/<username>` if writable.
    """
    if not _safe_is_file(face_path):
        return False

    uid = os.getuid() if hasattr(os, "getuid") else -1
    if uid < 0:
        return False

    resolved_user = username
    if not resolved_user:
        try:
            import pwd

            resolved_user = pwd.getpwuid(uid).pw_name
        except Exception:
            resolved_user = os.environ.get("USER") or ""

    conn = None
    try:
        conn = Gio.bus_get_sync(Gio.BusType.SYSTEM, None)
    except Exception:
        conn = None

    obj_path = _resolve_accounts_user_obj_path(conn, uid, resolved_user)
    abs_face = str(face_path.resolve())

    # 1. Primary call with permanent ~/.face path
    synced = _call_set_icon_file_dbus(conn, obj_path, abs_face)
    current_icon = _get_accounts_icon_file(conn, obj_path) if synced else ""
    copied_to_sys = current_icon.startswith("/var/lib/AccountsService/icons/")

    # 2. If direct ~/.face failed (or accounts-daemon did not copy into system icon store),
    # stage a world-readable non-hidden PNG in /tmp so accounts-daemon copies fresh bytes to
    # /var/lib/AccountsService/icons/<username> (readable by `gdm` on cold boot).
    if not synced or (current_icon and not copied_to_sys):
        import tempfile

        stage_dir: Path | None = None
        try:
            raw_bytes = face_path.read_bytes()
            stage_dir = Path(tempfile.mkdtemp(prefix="aero7-avatar-"))
            stage_path = stage_dir / "avatar.png"
            open_flags = (
                os.O_WRONLY
                | os.O_CREAT
                | os.O_EXCL
                | getattr(os, "O_NOFOLLOW", 0)
                | getattr(os, "O_BINARY", 0)
            )
            fd = os.open(str(stage_path), open_flags, 0o644)
            try:
                out_f = os.fdopen(fd, "wb")
            except Exception:
                os.close(fd)
                raise
            with out_f:
                out_f.write(raw_bytes)
            try:
                os.chmod(stage_path, 0o644)
                os.chmod(stage_dir, 0o755)
            except OSError:
                pass
            stage_str = str(stage_path.resolve())
            if _call_set_icon_file_dbus(conn, obj_path, stage_str):
                after_icon = _get_accounts_icon_file(conn, obj_path)
                if after_icon == stage_str:
                    # Guard against any daemon that stored the temp path literally without copying
                    _call_set_icon_file_dbus(conn, obj_path, abs_face)
                else:
                    synced = True
        except OSError:
            pass
        finally:
            if stage_dir is not None:
                shutil.rmtree(stage_dir, ignore_errors=True)

    # 3. Privileged direct write fallback if D-Bus failed
    if not synced and resolved_user:
        synced = _sync_accounts_service_direct_file(face_path, resolved_user)

    return synced


def sync_accounts_service_avatar_async(
    face_path: Path,
    on_done: Callable[[bool], None] | None = None,
    username: str | None = None,
) -> None:
    """
    Best-effort async AccountsService (`SetIconFile`) avatar sync so GDM cold-start
    and lock screen both display the updated portrait. Fails silently if unavailable.
    """
    def _worker() -> None:
        synced = False
        try:
            synced = sync_accounts_service_avatar(face_path, username=username)
        except Exception:
            synced = False

        if on_done is not None:
            GLib.idle_add(lambda: (on_done(synced), False)[1])

    threading.Thread(target=_worker, daemon=True).start()


def _draw_aurora_wallpaper(
    cr: cairo.Context,
    w: float,
    h: float,
    palette: tuple[str, str, str, str],
    variant: int = 0,
) -> None:
    """Render an authentic Win7-inspired Aurora glass wallpaper backdrop on any Cairo surface."""
    c0 = _hex_to_rgb(palette[0])
    c1 = _hex_to_rgb(palette[1])
    c2 = _hex_to_rgb(palette[2])
    c3 = _hex_to_rgb(palette[3])

    v = int(variant) % 3
    if v == 1:
        c0, c1 = c1, (c0[0] * 0.85 + c2[0] * 0.15, c0[1] * 0.85 + c2[1] * 0.15, c0[2] * 0.85 + c2[2] * 0.15)
    elif v == 2:
        c2 = (
            min(1.0, c2[0] * 0.72 + c3[0] * 0.28),
            min(1.0, c2[1] * 0.72 + c3[1] * 0.28),
            min(1.0, c2[2] * 0.72 + c3[2] * 0.28),
        )

    # Deep diagonal sky backdrop
    if v == 1:
        bg = cairo.LinearGradient(w, 0.0, 0.0, h)
    elif v == 2:
        bg = cairo.LinearGradient(0.0, h * 0.15, w, h * 0.85)
    else:
        bg = cairo.LinearGradient(0.0, 0.0, w, h)
    bg.add_color_stop_rgb(0.0, *c0)
    bg.add_color_stop_rgb(0.52, *c1)
    bg.add_color_stop_rgb(1.0, c0[0] * 0.78, c0[1] * 0.82, c0[2] * 0.88)
    cr.set_source(bg)
    cr.rectangle(0, 0, w, h)
    cr.fill()

    # Soft central radial aurora bloom
    bx = (0.54, 0.36, 0.68)[v]
    by = (0.44, 0.56, 0.34)[v]
    rad = cairo.RadialGradient(w * bx, h * by, w * 0.02, w * bx, h * by, w * 0.62)
    rad.add_color_stop_rgba(0.0, c3[0], c3[1], c3[2], 0.46)
    rad.add_color_stop_rgba(0.45, c2[0], c2[1], c2[2], 0.25)
    rad.add_color_stop_rgba(1.0, c0[0], c0[1], c0[2], 0.0)
    cr.set_source(rad)
    cr.rectangle(0, 0, w, h)
    cr.fill()

    # Flowing ribbon 1
    dy = (0.0, -0.10, 0.08)[v]
    cr.save()
    cr.move_to(-w * 0.05, h * (0.68 + dy))
    cr.curve_to(w * 0.24, h * (0.34 - dy), w * 0.62, h * (0.74 + dy), w * 1.05, h * (0.24 - dy))
    cr.line_to(w * 1.05, h * (0.56 - dy))
    cr.curve_to(w * 0.66, h * (0.94 + dy), w * 0.26, h * (0.58 - dy), -w * 0.05, h * (0.92 + dy))
    cr.close_path()
    r1 = cairo.LinearGradient(0.0, h * 0.25, w, h * 0.85)
    r1.add_color_stop_rgba(0.0, c2[0], c2[1], c2[2], 0.04)
    r1.add_color_stop_rgba(0.45, c3[0], c3[1], c3[2], 0.42)
    r1.add_color_stop_rgba(0.75, c2[0], c2[1], c2[2], 0.22)
    r1.add_color_stop_rgba(1.0, c1[0], c1[1], c1[2], 0.0)
    cr.set_source(r1)
    cr.fill()
    cr.restore()

    # Flowing ribbon 2 (crisp specular crystal veil)
    cr.save()
    cr.move_to(-w * 0.05, h * (0.32 - dy * 0.5))
    cr.curve_to(w * 0.30, h * (0.08 + dy), w * 0.68, h * (0.46 - dy), w * 1.05, h * (0.14 + dy))
    cr.line_to(w * 1.05, h * (0.28 + dy))
    cr.curve_to(w * 0.64, h * (0.58 - dy), w * 0.30, h * (0.24 + dy), -w * 0.05, h * (0.48 - dy * 0.5))
    cr.close_path()
    r2 = cairo.LinearGradient(0.0, 0.0, w, h * 0.5)
    r2.add_color_stop_rgba(0.0, 1.0, 1.0, 1.0, 0.0)
    r2.add_color_stop_rgba(0.5, 1.0, 1.0, 1.0, 0.22)
    r2.add_color_stop_rgba(1.0, c3[0], c3[1], c3[2], 0.04)
    cr.set_source(r2)
    cr.fill()
    cr.restore()

    # Subtle diagonal light shaft
    shaft = cairo.LinearGradient(w * (0.15 + 0.08 * v), 0.0, w * (0.72 + 0.05 * v), h)
    shaft.add_color_stop_rgba(0.0, 1.0, 1.0, 1.0, 0.0)
    shaft.add_color_stop_rgba(0.42, 1.0, 1.0, 1.0, 0.11)
    shaft.add_color_stop_rgba(0.54, 1.0, 1.0, 1.0, 0.03)
    shaft.add_color_stop_rgba(1.0, 1.0, 1.0, 1.0, 0.0)
    cr.set_source(shaft)
    cr.rectangle(0, 0, w, h)
    cr.fill()


def _theme_wallpaper_search_dirs(theme_id: str) -> list[Path]:
    """Frozen Track D wallpaper directory search order for a Win7 Aero theme."""
    return [
        _aero7_wallpapers_dir() / "themes" / theme_id,
        Path("/usr/share/backgrounds/aero7-glass/themes") / theme_id,
        Path("/usr/local/share/backgrounds/aero7-glass/themes") / theme_id,
    ]


def _scan_flat_images(directory: Path, limit: int = 120) -> list[Path]:
    if not _safe_is_dir(directory):
        return []
    out: list[Path] = []
    try:
        entries = sorted(directory.iterdir(), key=lambda p: _natural_sort_key(p.name))
    except OSError:
        return []
    for entry in entries:
        if len(out) >= limit:
            break
        try:
            if entry.name.startswith(".") or not entry.is_file():
                continue
            if entry.suffix.lower() not in IMAGE_EXTS:
                continue
            if entry.stem.lower() == "aero7-logon":
                continue
            out.append(entry)
        except OSError:
            continue
    return out


def _generate_procedural_theme_wallpapers(theme: dict[str, Any]) -> list[Path]:
    """
    Generate on-demand HD procedural Aurora fallback wallpapers in a dedicated
    fallback-themes/<theme_id>/ directory so Track D's themes/<theme_id>/ stays clean.
    """
    theme_id = str(theme.get("id", "windows7"))
    is_slide = bool(theme.get("slideshow", False))
    count = 3 if is_slide else 1
    out_dir = _aero7_wallpapers_dir() / "fallback-themes" / theme_id
    palette = theme.get("palette") or ("#0A3C7E", "#1977CC", "#74B8FC", "#BCE8FF")
    results: list[Path] = []
    try:
        out_dir.mkdir(parents=True, exist_ok=True)
    except OSError:
        return []

    for idx in range(count):
        target = out_dir / f"aero7-{theme_id}-{idx + 1:02d}.png"
        if _safe_is_file(target):
            results.append(target)
            continue
        tmp = out_dir / f".{target.name}.tmp.{os.getpid()}"
        try:
            surf = cairo.ImageSurface(cairo.FORMAT_ARGB32, 1920, 1080)
            cr = cairo.Context(surf)
            _draw_aurora_wallpaper(cr, 1920.0, 1080.0, palette, variant=idx)
            surf.write_to_png(str(tmp))
            os.replace(tmp, target)
            results.append(target)
        except Exception:
            try:
                if tmp.exists():
                    tmp.unlink()
            except OSError:
                pass
    return results


def resolve_theme_wallpapers(theme: dict[str, Any], ensure_fallback: bool = True) -> list[Path]:
    """
    Resolve all wallpapers for one of the 7 Win7 Aero themes:
      1. ~/.local/share/backgrounds/aero7-glass/themes/<theme_id>/
      2. /usr/share/backgrounds/aero7-glass/themes/<theme_id>/
      3. /usr/local/share/backgrounds/aero7-glass/themes/<theme_id>/
      4. (for windows7) installed primary aero7-desktop.(png|jpg|svg)
      5. Procedural HD Aurora fallback wallpaper(s) in fallback-themes/<theme_id>/
    """
    theme_id = str(theme.get("id", "windows7"))
    for d in _theme_wallpaper_search_dirs(theme_id):
        imgs = _scan_flat_images(d)
        if imgs:
            return imgs

    if theme.get("wallpaper_primary") or theme_id == "windows7":
        for base in (_aero7_wallpapers_dir(), Path("/usr/share/backgrounds/aero7-glass")):
            for name in ("aero7-desktop.png", "aero7-desktop.jpg", "aero7-desktop.svg"):
                cand = base / name
                if _safe_is_file(cand):
                    return [cand]

    fb_dir = _aero7_wallpapers_dir() / "fallback-themes" / theme_id
    existing_fb = _scan_flat_images(fb_dir)
    if existing_fb:
        return existing_fb
    if ensure_fallback:
        return _generate_procedural_theme_wallpapers(theme)
    return []


def ensure_builtin_theme_wallpaper(theme: dict[str, Any]) -> Path | None:
    """Resolve or generate on-demand the primary wallpaper for a built-in Aero theme."""
    wps = resolve_theme_wallpapers(theme, ensure_fallback=True)
    return wps[0] if wps else None


def set_gnome_wallpaper(path_or_uri: Path | str, picture_options: str | None = None) -> bool:
    """Write org.gnome.desktop.background picture-uri & picture-uri-dark live."""
    bg_gs = _load_gsettings("org.gnome.desktop.background")
    if bg_gs is None:
        return False
    uri = (
        path_or_uri
        if isinstance(path_or_uri, str) and path_or_uri.startswith("file://")
        else _path_to_file_uri(Path(path_or_uri))
    )
    ok = False
    try:
        if _schema_has_key(bg_gs, "picture-uri"):
            bg_gs.set_string("picture-uri", uri)
            ok = True
        if _schema_has_key(bg_gs, "picture-uri-dark"):
            bg_gs.set_string("picture-uri-dark", uri)
        if picture_options and _schema_has_key(bg_gs, "picture-options"):
            bg_gs.set_string("picture-options", picture_options)
    except Exception:
        return False
    return ok


def set_gnome_solid_background(hex_color: str) -> bool:
    """Apply a solid color desktop background via org.gnome.desktop.background."""
    bg_gs = _load_gsettings("org.gnome.desktop.background")
    if bg_gs is None:
        return False
    clean = (hex_color or "#3A6EA5").strip().upper()
    if not re.fullmatch(r"#[0-9A-F]{6}", clean):
        clean = "#3A6EA5"
    try:
        if _schema_has_key(bg_gs, "picture-options"):
            bg_gs.set_string("picture-options", "none")
        if _schema_has_key(bg_gs, "color-shading-type"):
            bg_gs.set_string("color-shading-type", "solid")
        if _schema_has_key(bg_gs, "primary-color"):
            bg_gs.set_string("primary-color", clean)
        if _schema_has_key(bg_gs, "secondary-color"):
            bg_gs.set_string("secondary-color", clean)
        return True
    except Exception:
        return False


def snapshot_gnome_background() -> dict[str, str]:
    """Capture current org.gnome.desktop.background keys for lossless Cancel rollback."""
    snap: dict[str, str] = {}
    bg_gs = _load_gsettings("org.gnome.desktop.background")
    if bg_gs is None:
        return snap
    for key in ("picture-uri", "picture-uri-dark", "picture-options", "primary-color", "secondary-color", "color-shading-type"):
        if _schema_has_key(bg_gs, key):
            try:
                snap[key] = bg_gs.get_string(key) or ""
            except Exception:
                pass
    return snap


def restore_gnome_background(snap: dict[str, str]) -> None:
    """Restore a snapshot captured by snapshot_gnome_background()."""
    if not snap:
        return
    bg_gs = _load_gsettings("org.gnome.desktop.background")
    if bg_gs is None:
        return
    for key, val in snap.items():
        if _schema_has_key(bg_gs, key):
            try:
                bg_gs.set_string(key, val)
            except Exception:
                pass


def get_current_gnome_wallpaper_uri() -> str:
    bg_gs = _load_gsettings("org.gnome.desktop.background")
    if bg_gs is None:
        return ""
    try:
        if _schema_has_key(bg_gs, "picture-uri"):
            return bg_gs.get_string("picture-uri") or ""
    except Exception:
        pass
    return ""


def _slugify_theme_name(name: str) -> str:
    cleaned = re.sub(r"[^a-zA-Z0-9_-]+", "-", name.strip().lower()).strip("-_")
    if not cleaned:
        cleaned = f"custom-{datetime.datetime.now().strftime('%Y%m%d-%H%M%S')}"
    return cleaned[:48]


def load_custom_themes() -> list[dict[str, Any]]:
    """Load saved custom Aero7 theme JSON files from ~/.config/aero7-glass/themes/."""
    tdir = _themes_dir()
    if not _safe_is_dir(tdir):
        return []
    themes: list[dict[str, Any]] = []
    try:
        files = sorted(tdir.iterdir(), key=lambda p: p.name.lower())
    except OSError:
        return []

    for fpath in files:
        try:
            if not fpath.is_file() or fpath.suffix.lower() != ".json":
                continue
            raw = json.loads(fpath.read_text(encoding="utf-8"))
            if not isinstance(raw, dict):
                continue
            name = str(raw.get("name") or fpath.stem).strip() or fpath.stem
            tint = str(raw.get("glass_tint_color") or "#74B8FC").strip()
            if not re.fullmatch(r"#[0-9a-fA-F]{6}", tint):
                tint = "#74B8FC"
            themes.append(
                {
                    "id": str(raw.get("id") or fpath.stem),
                    "name": name,
                    "path": fpath,
                    "created_at": str(raw.get("created_at") or ""),
                    "glass_tint_color": tint.upper(),
                    "glass_opacity": _clamp_float(raw.get("glass_opacity"), 0.12, 0.85, 0.34),
                    "blur_radius": _clamp_int(raw.get("blur_radius"), 0, 64, 10),
                    "window_glass_opacity": _clamp_float(
                        raw.get("window_glass_opacity"), 0.10, 0.75, 0.26
                    ),
                    "window_blur_radius": _clamp_int(raw.get("window_blur_radius"), 0, 48, 6),
                    "streak_intensity": _clamp_float(raw.get("streak_intensity"), 0.0, 1.0, 0.30),
                    "enable_glass_transparency": bool(raw.get("enable_glass_transparency", True)),
                    "wallpaper_uri": str(raw.get("wallpaper_uri") or ""),
                    "picture_options": str(raw.get("picture_options") or "zoom"),
                    "primary_color": str(raw.get("primary_color") or "#3A6EA5"),
                    "sound_scheme": str(raw.get("sound_scheme") or "Aero7-Sounds"),
                    "slideshow": raw.get("slideshow") if isinstance(raw.get("slideshow"), dict) else None,
                    "effects": raw.get("effects") if isinstance(raw.get("effects"), dict) else {},
                }
            )
        except (OSError, ValueError, TypeError):
            continue

    themes.sort(key=lambda d: d.get("created_at", ""), reverse=True)
    return themes


def save_current_custom_theme(
    name: str,
    aero_gs: Gio.Settings | None,
) -> tuple[bool, Path | None, str]:
    """Snapshot current Aero7 GSettings + GNOME wallpaper + slideshow + sound scheme."""
    clean_name = name.strip()
    if not clean_name:
        return False, None, "Empty theme name"

    tint = "#74B8FC"
    g_op = 0.34
    blur = 26
    w_op = 0.26
    w_blur = 22
    streak = 0.30
    trans = _read_transparency_enabled(aero_gs)
    effects: dict[str, bool] = {}

    if aero_gs is not None:
        try:
            tint = aero_gs.get_string("glass-tint-color") or tint
            g_op = round(aero_gs.get_double("glass-opacity"), 2)
            blur = aero_gs.get_int("blur-radius")
            w_op = round(aero_gs.get_double("window-glass-opacity"), 2)
            w_blur = aero_gs.get_int("window-blur-radius")
            if _schema_has_key(aero_gs, "streak-intensity"):
                streak = round(aero_gs.get_double("streak-intensity"), 2)
            for ek in (
                "enable-aero-peek",
                "enable-flip3d",
                "enable-hot-track-glow",
                "enable-window-glass",
            ):
                if _schema_has_key(aero_gs, ek):
                    effects[ek] = bool(aero_gs.get_boolean(ek))
        except Exception:
            pass

    bg_snap = snapshot_gnome_background()
    wp_uri = bg_snap.get("picture-uri", "")
    pic_opt = bg_snap.get("picture-options", "zoom") or "zoom"
    primary_color = bg_snap.get("primary-color", "#3A6EA5") or "#3A6EA5"
    slide_cfg = load_slideshow_config()
    sound_scheme = get_active_sound_scheme_id()

    tdir = _themes_dir()
    slug = _slugify_theme_name(clean_name)
    target = tdir / f"{slug}.json"
    counter = 2
    while _safe_is_file(target):
        target = tdir / f"{slug}-{counter}.json"
        counter += 1

    payload = {
        "schema_version": 2,
        "id": target.stem,
        "name": clean_name,
        "created_at": datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "glass_tint_color": tint.upper(),
        "glass_opacity": _clamp_float(g_op, 0.12, 0.85, 0.34),
        "blur_radius": _clamp_int(blur, 0, 64, 10),
        "window_glass_opacity": _clamp_float(w_op, 0.10, 0.75, 0.26),
        "window_blur_radius": _clamp_int(w_blur, 0, 48, 6),
        "streak_intensity": _clamp_float(streak, 0.0, 1.0, 0.30),
        "enable_glass_transparency": trans,
        "wallpaper_uri": wp_uri,
        "picture_options": pic_opt,
        "primary_color": primary_color,
        "sound_scheme": sound_scheme,
        "slideshow": {
            "enabled": bool(slide_cfg.get("enabled", False)),
            "folders": list(slide_cfg.get("folders", [])),
            "selected_wallpapers": list(slide_cfg.get("selected_wallpapers", [])),
            "interval_seconds": int(slide_cfg.get("interval_seconds", 1800)),
            "interval_minutes": int(slide_cfg.get("interval_minutes", 30)),
            "shuffle": bool(slide_cfg.get("shuffle", False)),
            "picture_options": pic_opt,
            "theme_id": str(slide_cfg.get("theme_id") or ""),
        },
        "effects": effects,
    }
    try:
        _write_text_lf_atomic(target, json.dumps(payload, indent=2, ensure_ascii=False) + "\n")
        save_active_theme_state({"kind": "custom", "id": target.stem})
        return True, target, ""
    except OSError as exc:
        return False, None, str(exc)


def delete_custom_theme(theme_path: Path) -> bool:
    """Safely delete a saved custom theme JSON file inside ~/.config/aero7-glass/themes/."""
    try:
        base = _themes_dir().resolve()
        resolved = theme_path.resolve()
        if resolved.parent != base or resolved.suffix.lower() != ".json":
            return False
        if resolved.is_file():
            resolved.unlink()
            return True
    except OSError:
        return False
    return False


def _collect_live_theme_fingerprint(aero_gs: Gio.Settings | None) -> dict[str, Any]:
    """Read live glass, wallpaper, slideshow & sound state for Unsaved Theme detection."""
    tint = "#74B8FC"
    if aero_gs is not None and _schema_has_key(aero_gs, "glass-tint-color"):
        try:
            tint = (aero_gs.get_string("glass-tint-color") or tint).strip().upper()
        except Exception:
            pass
    bg = snapshot_gnome_background()
    slide = load_slideshow_config()
    return {
        "tint": tint,
        "transparency": _read_transparency_enabled(aero_gs),
        "picture_uri": bg.get("picture-uri", ""),
        "picture_options": bg.get("picture-options", "zoom") or "zoom",
        "primary_color": (bg.get("primary-color", "") or "").strip().upper(),
        "slideshow": slide,
        "sound_scheme": get_active_sound_scheme_id(),
    }


def _theme_matches_live(theme: dict[str, Any], live: dict[str, Any], is_custom: bool) -> bool:
    if str(theme.get("glass_tint_color") or "").upper() != live["tint"]:
        return False
    expected_trans = bool(theme.get("enable_glass_transparency", True)) if is_custom else True
    if bool(live["transparency"]) != expected_trans:
        return False

    expected_snd = str(theme.get("sound_scheme") or "")
    live_snd = str(live.get("sound_scheme") or "")
    if expected_snd and live_snd and expected_snd != live_snd:
        # Treat freedesktop/Aero7-Sounds as compatible for default Windows 7 sound scheme
        if not (expected_snd == "Aero7-Sounds" and live_snd in ("Aero7-Sounds", "freedesktop")):
            return False

    live_slide = live["slideshow"]
    live_is_solid = live["picture_options"] == "none"

    if is_custom:
        saved_opt = str(theme.get("picture_options") or "zoom")
        if saved_opt == "none":
            if not live_is_solid:
                return False
            saved_pc = str(theme.get("primary_color") or "").upper()
            return (not saved_pc) or (saved_pc == live["primary_color"])
        if live_is_solid:
            return False
        saved_slide = theme.get("slideshow") if isinstance(theme.get("slideshow"), dict) else {}
        saved_en = bool(saved_slide.get("enabled", False))
        if bool(live_slide.get("enabled", False)) != saved_en:
            return False
        if saved_en:
            saved_sel = saved_slide.get("selected_wallpapers") or []
            live_sel = live_slide.get("selected_wallpapers") or []
            if saved_sel and live_sel and set(saved_sel) != set(live_sel):
                return False
            return True
        saved_uri = str(theme.get("wallpaper_uri") or "")
        if saved_uri and live["picture_uri"] and saved_uri != live["picture_uri"]:
            return False
        return True

    # Built-in 7 Aero themes
    if live_is_solid:
        return False
    theme_id = str(theme.get("id") or "")
    wants_slide = bool(theme.get("slideshow", False))
    if wants_slide:
        if not bool(live_slide.get("enabled", False)):
            return False
        if str(live_slide.get("theme_id") or "") == theme_id:
            return True
        cur_p = _uri_to_local_path(live["picture_uri"])
        if cur_p is not None:
            for d in (*_theme_wallpaper_search_dirs(theme_id), _aero7_wallpapers_dir() / "fallback-themes" / theme_id):
                try:
                    if cur_p.resolve().parent == d.resolve():
                        return True
                except OSError:
                    continue
        return False

    # Single wallpaper theme (Windows 7)
    if bool(live_slide.get("enabled", False)):
        return False
    cur_p = _uri_to_local_path(live["picture_uri"])
    if cur_p is None:
        return True
    name_low = cur_p.name.lower()
    if "aero7-desktop" in name_low or "windows7" in str(cur_p).lower():
        return True
    for d in _theme_wallpaper_search_dirs("windows7"):
        try:
            if cur_p.resolve().parent == d.resolve():
                return True
        except OSError:
            continue
    return False


def detect_active_theme(
    aero_gs: Gio.Settings | None,
    custom_themes: list[dict[str, Any]],
) -> tuple[str | None, str | None, dict[str, Any]]:
    """
    Determine whether current desktop state matches a saved custom theme, one of the
    7 built-in Win7 Aero themes, or is an Unsaved Theme.
    Returns (kind: 'custom'|'builtin'|'unsaved', theme_id_or_None, live_fingerprint).
    """
    live = _collect_live_theme_fingerprint(aero_gs)
    saved_state = load_active_theme_state()
    pref_kind = saved_state.get("kind")
    pref_id = saved_state.get("id")

    if pref_kind == "custom" and pref_id:
        for ct in custom_themes:
            if ct["id"] == pref_id and _theme_matches_live(ct, live, is_custom=True):
                return ("custom", ct["id"], live)
    if pref_kind == "builtin" and pref_id:
        for bt in BUILTIN_AERO_THEMES:
            if bt["id"] == pref_id and _theme_matches_live(bt, live, is_custom=False):
                return ("builtin", bt["id"], live)

    for ct in custom_themes:
        if _theme_matches_live(ct, live, is_custom=True):
            return ("custom", ct["id"], live)
    for bt in BUILTIN_AERO_THEMES:
        if _theme_matches_live(bt, live, is_custom=False):
            return ("builtin", bt["id"], live)

    return ("unsaved", None, live)


def default_slideshow_config() -> dict[str, Any]:
    return {
        "enabled": False,
        "folders": [str(_default_backgrounds_dir())],
        "selected_wallpapers": [],
        "interval_seconds": 1800,
        "interval_minutes": 30,
        "shuffle": False,
        "picture_options": "zoom",
        "current_index": 0,
        "last_wallpaper": "",
        "theme_id": "",
    }


def load_slideshow_config() -> dict[str, Any]:
    cfg = default_slideshow_config()
    path = _slideshow_config_path()
    if not _safe_is_file(path):
        return cfg
    try:
        raw = json.loads(path.read_text(encoding="utf-8"))
        if not isinstance(raw, dict):
            return cfg
        cfg["enabled"] = bool(raw.get("enabled", False))
        raw_folders = raw.get("folders")
        if isinstance(raw_folders, list):
            folders = [str(f).strip() for f in raw_folders if isinstance(f, str) and str(f).strip()]
            if folders:
                cfg["folders"] = list(dict.fromkeys(folders))
        raw_sel = raw.get("selected_wallpapers")
        if isinstance(raw_sel, list):
            cfg["selected_wallpapers"] = list(
                dict.fromkeys(str(p).strip() for p in raw_sel if isinstance(p, str) and str(p).strip())
            )
        mins = _clamp_int(raw.get("interval_minutes"), 1, 1440, 30)
        secs_raw = raw.get("interval_seconds")
        if secs_raw is not None:
            secs = _clamp_int(secs_raw, 10, 86400, mins * 60)
        else:
            secs = mins * 60
        cfg["interval_seconds"] = secs
        cfg["interval_minutes"] = max(1, (secs + 59) // 60)
        cfg["shuffle"] = bool(raw.get("shuffle", False))
        pos = str(raw.get("picture_options") or "zoom")
        valid_pos = {p for p, _ in PICTURE_POSITIONS}
        cfg["picture_options"] = pos if pos in valid_pos else "zoom"
        cfg["current_index"] = _clamp_int(raw.get("current_index"), 0, 1000000, 0)
        cfg["last_wallpaper"] = str(raw.get("last_wallpaper") or "")
        cfg["theme_id"] = str(raw.get("theme_id") or "")
    except (OSError, ValueError, TypeError):
        pass
    return cfg


def save_slideshow_config(cfg: dict[str, Any]) -> bool:
    secs_raw = cfg.get("interval_seconds")
    mins_raw = _clamp_int(cfg.get("interval_minutes"), 1, 1440, 30)
    secs = _clamp_int(secs_raw, 10, 86400, mins_raw * 60) if secs_raw is not None else mins_raw * 60
    payload = {
        "enabled": bool(cfg.get("enabled", False)),
        "folders": list(dict.fromkeys(str(f) for f in cfg.get("folders", []) if str(f).strip())),
        "selected_wallpapers": list(
            dict.fromkeys(str(p) for p in cfg.get("selected_wallpapers", []) if str(p).strip())
        ),
        "interval_seconds": secs,
        "interval_minutes": max(1, (secs + 59) // 60),
        "shuffle": bool(cfg.get("shuffle", False)),
        "picture_options": str(cfg.get("picture_options") or "zoom"),
        "current_index": _clamp_int(cfg.get("current_index"), 0, 1000000, 0),
        "last_wallpaper": str(cfg.get("last_wallpaper") or ""),
        "theme_id": str(cfg.get("theme_id") or ""),
        "updated_at": datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
    }
    if not payload["folders"]:
        payload["folders"] = [str(_default_backgrounds_dir())]
    try:
        _write_text_lf_atomic(
            _slideshow_config_path(),
            json.dumps(payload, indent=2, ensure_ascii=False) + "\n",
        )
        return True
    except OSError:
        return False


def discover_wallpapers(folders: list[str], limit: int = 300) -> list[Path]:
    """
    Scan configured folders recursively (depth <= 2) for wallpaper images.
    All filesystem probes catch OSError safely.
    """
    found: list[Path] = []
    fallback_logon: list[Path] = []
    seen: set[str] = set()

    def _scan_dir(directory: Path, depth: int) -> None:
        if len(found) >= limit or depth > 2:
            return
        if not _safe_is_dir(directory):
            return
        try:
            entries = sorted(directory.iterdir(), key=lambda p: _natural_sort_key(p.name))
        except OSError:
            return
        for entry in entries:
            if len(found) >= limit:
                return
            try:
                if entry.name.startswith("."):
                    continue
                if entry.is_dir():
                    _scan_dir(entry, depth + 1)
                elif entry.is_file() and entry.suffix.lower() in IMAGE_EXTS:
                    try:
                        rkey = str(entry.resolve())
                    except OSError:
                        rkey = str(entry)
                    if rkey in seen:
                        continue
                    seen.add(rkey)
                    if entry.stem.lower() == "aero7-logon":
                        fallback_logon.append(entry)
                    else:
                        found.append(entry)
            except OSError:
                continue

    for folder_str in folders:
        if folder_str:
            _scan_dir(Path(os.path.expanduser(folder_str)), 0)

    return found if found else fallback_logon


def pick_next_wallpaper(
    wallpapers: list[Path],
    cfg: dict[str, Any],
) -> tuple[Path | None, int]:
    """Choose the next wallpaper respecting shuffle and current_index."""
    if not wallpapers:
        return None, 0
    last = str(cfg.get("last_wallpaper") or "")
    if cfg.get("shuffle"):
        pool = [p for p in wallpapers if str(p) != last] if len(wallpapers) > 1 else wallpapers
        chosen = random.choice(pool)
        try:
            idx = wallpapers.index(chosen)
        except ValueError:
            idx = 0
        return chosen, idx

    cur_idx = _clamp_int(cfg.get("current_index"), 0, max(0, len(wallpapers) - 1), 0)
    if last:
        for i, wp in enumerate(wallpapers):
            if str(wp) == last:
                cur_idx = i
                break
    nxt = (cur_idx + 1) % len(wallpapers)
    return wallpapers[nxt], nxt


_ROTATOR_SCRIPT_SOURCE = """#!/usr/bin/env python3
\"\"\"Aero7 Glass lightweight wallpaper slideshow step script (stdlib-only).\"\"\"

from __future__ import annotations

import json
import os
import random
import re
import subprocess
import sys
import urllib.parse
from pathlib import Path

IMAGE_EXTS = {".png", ".jpg", ".jpeg", ".webp", ".bmp", ".svg"}
CFG_PATH = Path.home() / ".config" / "aero7-glass" / "slideshow.json"


def _nat_key(name: str):
    return [int(t) if t.isdigit() else t.lower() for t in re.split(r"(\\d+)", name)]


def _scan(folders: list[str], limit: int = 300) -> list[Path]:
    found: list[Path] = []
    logon: list[Path] = []
    seen: set[str] = set()

    def _walk(d: Path, depth: int) -> None:
        if len(found) >= limit or depth > 2:
            return
        try:
            if not d.is_dir():
                return
            entries = sorted(d.iterdir(), key=lambda p: _nat_key(p.name))
        except OSError:
            return
        for ent in entries:
            if len(found) >= limit:
                return
            try:
                if ent.name.startswith("."):
                    continue
                if ent.is_dir():
                    _walk(ent, depth + 1)
                elif ent.is_file() and ent.suffix.lower() in IMAGE_EXTS:
                    key = str(ent.resolve())
                    if key in seen:
                        continue
                    seen.add(key)
                    if ent.stem.lower() == "aero7-logon":
                        logon.append(ent)
                    else:
                        found.append(ent)
            except OSError:
                continue

    for f in folders:
        if f:
            _walk(Path(os.path.expanduser(f)), 0)
    return found if found else logon


def main() -> int:
    force = "--force" in sys.argv[1:]
    try:
        cfg = json.loads(CFG_PATH.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return 0
    if not isinstance(cfg, dict) or (not cfg.get("enabled") and not force):
        return 0

    raw_sel = cfg.get("selected_wallpapers")
    wallpapers: list[Path] = []
    if isinstance(raw_sel, list) and raw_sel:
        for item in raw_sel:
            try:
                p = Path(os.path.expanduser(str(item)))
                if p.is_file() and p.suffix.lower() in IMAGE_EXTS:
                    wallpapers.append(p)
            except OSError:
                continue
    if not wallpapers:
        folders = cfg.get("folders") or [str(Path.home() / ".local" / "share" / "backgrounds")]
        wallpapers = _scan([str(x) for x in folders])
    if not wallpapers:
        return 0

    last = str(cfg.get("last_wallpaper") or "")
    if cfg.get("shuffle"):
        pool = [p for p in wallpapers if str(p) != last] if len(wallpapers) > 1 else wallpapers
        chosen = random.choice(pool)
        idx = wallpapers.index(chosen)
    else:
        idx = int(cfg.get("current_index", 0) or 0)
        for i, p in enumerate(wallpapers):
            if str(p) == last:
                idx = i
                break
        idx = (idx + 1) % len(wallpapers)
        chosen = wallpapers[idx]

    try:
        uri = chosen.resolve().as_uri()
    except OSError:
        uri = "file://" + urllib.parse.quote(str(chosen))

    env = os.environ.copy()
    uid = os.getuid() if hasattr(os, "getuid") else 1000
    env.setdefault("XDG_RUNTIME_DIR", f"/run/user/{uid}")
    env.setdefault("DBUS_SESSION_BUS_ADDRESS", f"unix:path=/run/user/{uid}/bus")
    pos = str(cfg.get("picture_options") or "zoom")

    for key, val in (
        ("picture-uri", uri),
        ("picture-uri-dark", uri),
        ("picture-options", pos),
    ):
        try:
            subprocess.run(
                ["gsettings", "set", "org.gnome.desktop.background", key, val],
                env=env,
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
                timeout=4.0,
                check=False,
            )
        except Exception:
            pass

    cfg["current_index"] = idx
    cfg["last_wallpaper"] = str(chosen)
    try:
        tmp = CFG_PATH.parent / f".slideshow.json.tmp.{os.getpid()}"
        tmp.write_bytes((json.dumps(cfg, indent=2, ensure_ascii=False) + "\\n").encode("utf-8"))
        os.replace(tmp, CFG_PATH)
    except OSError:
        pass
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
"""


def _systemd_quote(arg: str | Path) -> str:
    """Quote a path/argument safely per systemd ExecStart= double-quoting rules."""
    escaped = str(arg).replace("\\", "\\\\").replace('"', '\\"')
    return f'"{escaped}"'


def _render_systemd_units(
    interval_minutes: int,
    interval_seconds: int | None = None,
    *,
    _rotator_path_fn: Callable[[], Path] | None = None,
) -> tuple[str, str]:
    secs = (
        max(10, int(interval_seconds))
        if interval_seconds is not None
        else max(60, int(interval_minutes) * 60)
    )
    if secs < 60:
        spec = f"{secs}s"
        acc = "2s"
    else:
        spec = f"{max(1, secs // 60)}min"
        acc = "15s"
    rotator = (_rotator_path_fn or _slideshow_rotator_path)()
    py_exe = shutil.which("python3") or "/usr/bin/python3"
    service = (
        "[Unit]\n"
        "Description=Aero7 Glass Desktop Wallpaper Slideshow Step\n"
        "\n"
        "[Service]\n"
        "Type=oneshot\n"
        f"ExecStart={_systemd_quote(py_exe)} {_systemd_quote(rotator)}\n"
    )
    timer = (
        "[Unit]\n"
        "Description=Aero7 Glass Desktop Wallpaper Slideshow Timer\n"
        "\n"
        "[Timer]\n"
        f"OnActiveSec={spec}\n"
        f"OnUnitActiveSec={spec}\n"
        f"AccuracySec={acc}\n"
        "Persistent=false\n"
        "\n"
        "[Install]\n"
        "WantedBy=timers.target\n"
    )
    return service, timer


def sync_slideshow_systemd_async(
    cfg: dict[str, Any],
    on_done: Callable[[str], None] | None = None,
) -> None:
    """
    Persist slideshow.json, install lightweight rotator script + user systemd timer/service,
    and enable/disable `aero7-wallpaper-slideshow.timer` asynchronously.
    `on_done` receives status code: 'systemd', 'saved', or 'off'.
    """
    enabled = bool(cfg.get("enabled", False))
    interval_min = _clamp_int(cfg.get("interval_minutes"), 1, 1440, 30)
    interval_sec = _clamp_int(cfg.get("interval_seconds"), 10, 86400, interval_min * 60)

    def _worker() -> None:
        status = "off" if not enabled else "saved"
        try:
            save_slideshow_config(cfg)
            unit_dir = _systemd_user_dir()
            svc_path = unit_dir / SYSTEMD_SERVICE_NAME
            tmr_path = unit_dir / SYSTEMD_TIMER_NAME

            if enabled:
                _write_text_lf_atomic(_slideshow_rotator_path(), _ROTATOR_SCRIPT_SOURCE, mode=0o755)
                svc_txt, tmr_txt = _render_systemd_units(interval_min, interval_seconds=interval_sec)
                _write_text_lf_atomic(svc_path, svc_txt)
                _write_text_lf_atomic(tmr_path, tmr_txt)
                if shutil.which("systemctl"):
                    _run_cmd(["systemctl", "--user", "daemon-reload"], timeout=4.0)
                    rc, _ = _run_cmd(
                        ["systemctl", "--user", "enable", "--now", SYSTEMD_TIMER_NAME],
                        timeout=4.0,
                    )
                    if rc == 0:
                        _run_cmd(["systemctl", "--user", "restart", SYSTEMD_TIMER_NAME], timeout=4.0)
                        status = "systemd"
            else:
                if shutil.which("systemctl"):
                    _run_cmd(
                        ["systemctl", "--user", "disable", "--now", SYSTEMD_TIMER_NAME],
                        timeout=4.0,
                    )
                for up in (tmr_path, svc_path):
                    try:
                        if up.is_file():
                            up.unlink()
                    except OSError:
                        pass
                if shutil.which("systemctl"):
                    _run_cmd(["systemctl", "--user", "daemon-reload"], timeout=4.0)
                status = "off"
        except Exception:
            status = "off" if not enabled else "saved"

        global _SLIDESHOW_STATUS_CACHE
        _SLIDESHOW_STATUS_CACHE = (time.monotonic(), status)
        if on_done is not None:
            GLib.idle_add(lambda: (on_done(status), False)[1])

    threading.Thread(target=_worker, daemon=True).start()


_SLIDESHOW_STATUS_CACHE: tuple[float, str] = (0.0, "")


_SLIDESHOW_STATUS_INFLIGHT: bool = False


def probe_slideshow_timer_status_async(
    on_done: Callable[[str], None] | None = None,
) -> None:
    """Probe `systemctl --user is-active` on a daemon thread and refresh the module cache."""
    global _SLIDESHOW_STATUS_INFLIGHT
    if _SLIDESHOW_STATUS_INFLIGHT and on_done is None:
        return
    _SLIDESHOW_STATUS_INFLIGHT = True

    def _worker() -> None:
        global _SLIDESHOW_STATUS_CACHE, _SLIDESHOW_STATUS_INFLIGHT
        status = "saved"
        try:
            cfg = load_slideshow_config()
            if not cfg.get("enabled"):
                status = "off"
            elif shutil.which("systemctl"):
                rc, out = _run_cmd(
                    ["systemctl", "--user", "is-active", SYSTEMD_TIMER_NAME],
                    timeout=2.0,
                )
                if rc == 0 and out.strip() == "active":
                    status = "systemd"
        except Exception:
            status = "saved"
        finally:
            _SLIDESHOW_STATUS_CACHE = (time.monotonic(), status)
            _SLIDESHOW_STATUS_INFLIGHT = False
        if on_done is not None:
            GLib.idle_add(lambda s=status: (on_done(s), False)[1])

    threading.Thread(target=_worker, name="aero7-slideshow-probe", daemon=True).start()


def probe_slideshow_timer_status() -> str:
    """Non-blocking cached slideshow timer status probe (refreshes systemd status asynchronously)."""
    cfg = load_slideshow_config()
    if not cfg.get("enabled"):
        return "off"
    ts, cached = _SLIDESHOW_STATUS_CACHE
    if cached in ("systemd", "saved") and (time.monotonic() - ts) < 10.0:
        return cached
    probe_slideshow_timer_status_async()
    return cached if cached in ("systemd", "saved") else "saved"


def parse_font_desc(font_str: str, default_family: str = "Sans", default_size: int = 10) -> tuple[str, int]:
    """Parse GNOME font string like 'Segoe UI 10' or 'Noto Sans CJK SC 11' -> (family, size_pt)."""
    raw = (font_str or "").strip()
    if not raw:
        return default_family, default_size
    m = re.match(r"^(.*?)\s+(\d+(?:\.\d+)?)$", raw)
    if m:
        fam = m.group(1).strip() or default_family
        sz = _clamp_int(float(m.group(2)), 6, 48, default_size)
        return fam, sz
    return raw, default_size


def format_font_desc(family: str, size_pt: int) -> str:
    fam = (family or "Sans").strip()
    sz = _clamp_int(size_pt, 6, 48, 10)
    return f"{fam} {sz}"


def parse_fc_list_output(output: str) -> list[dict[str, Any]]:
    """
    Parse `fc-list --format=%{family}\\t%{style}\\t%{spacing}\\t%{file}\\n` output into
    deduplicated font family records with pinned priority (`Segoe UI`, `Selawik`,
    `Consolas`, `Noto Sans`) sorted first.
    """
    pinned_lookup = {name.lower(): idx for idx, name in enumerate(PINNED_FONT_FAMILIES)}
    grouped: dict[str, dict[str, Any]] = {}

    for line in output.splitlines():
        if not line.strip():
            continue
        parts = line.split("\t")
        if len(parts) < 1:
            continue
        raw_fam = parts[0].strip()
        if not raw_fam:
            continue
        fam_candidates = [c.strip() for c in raw_fam.split(",") if c.strip()]
        if not fam_candidates:
            continue

        # Prefer canonical pinned match or first ASCII family name
        canonical = fam_candidates[0]
        for cand in fam_candidates:
            if cand.lower() in pinned_lookup:
                canonical = cand
                break
        else:
            for cand in fam_candidates:
                if cand.isascii():
                    canonical = cand
                    break

        raw_style = parts[1].strip() if len(parts) > 1 else ""
        style_first = raw_style.split(",")[0].strip() if raw_style else "Regular"
        spacing = parts[2].strip() if len(parts) > 2 else ""
        fpath = parts[3].strip() if len(parts) > 3 else ""

        key = canonical.lower()
        low_fam = key
        is_mono = (
            spacing in ("90", "100", "110")
            or "mono" in low_fam
            or "consolas" in low_fam
            or "courier" in low_fam
            or "code" in low_fam
            or "fixed" in low_fam
            or "terminal" in low_fam
        )

        rec = grouped.get(key)
        if rec is None:
            pin_rank = pinned_lookup.get(key, 99)
            rec = {
                "family": canonical,
                "styles": set(),
                "is_monospace": is_mono,
                "is_pinned": pin_rank < 99,
                "pin_rank": pin_rank,
                "sample_file": fpath,
            }
            grouped[key] = rec
        else:
            if is_mono:
                rec["is_monospace"] = True
            if not rec["sample_file"] and fpath:
                rec["sample_file"] = fpath

        if style_first:
            rec["styles"].add(style_first)

    result: list[dict[str, Any]] = []
    for rec in grouped.values():
        styles = sorted(rec["styles"]) if rec["styles"] else ["Regular"]
        result.append(
            {
                "family": rec["family"],
                "styles": styles,
                "style_count": len(styles),
                "is_monospace": rec["is_monospace"],
                "is_pinned": rec["is_pinned"],
                "pin_rank": rec["pin_rank"],
                "sample_file": rec["sample_file"],
            }
        )

    result.sort(key=lambda r: (r["pin_rank"], r["family"].lower()))
    return result


def collect_system_fonts() -> list[dict[str, Any]]:
    """Run `fc-list` to discover installed system font families."""
    if shutil.which("fc-list"):
        rc, out = _run_cmd(
            ["fc-list", "--format=%{family}\t%{style}\t%{spacing}\t%{file}\n"],
            timeout=6.0,
            force_c_locale=True,
        )
        if rc == 0 and out.strip():
            return parse_fc_list_output(out)
    return []


def collect_pango_fallback_fonts(widget: Gtk.Widget) -> list[dict[str, Any]]:
    """Fallback font list using GTK/Pango when fc-list is unavailable."""
    pinned_lookup = {name.lower(): idx for idx, name in enumerate(PINNED_FONT_FAMILIES)}
    out: list[dict[str, Any]] = []
    try:
        ctx = widget.get_pango_context()
        if ctx is None:
            return []
        for fam in ctx.list_families():
            name = fam.get_name()
            if not name:
                continue
            key = name.lower()
            pin_rank = pinned_lookup.get(key, 99)
            out.append(
                {
                    "family": name,
                    "styles": ["Regular"],
                    "style_count": 1,
                    "is_monospace": bool(fam.is_monospace()),
                    "is_pinned": pin_rank < 99,
                    "pin_rank": pin_rank,
                    "sample_file": "",
                }
            )
    except Exception:
        return []
    out.sort(key=lambda r: (r["pin_rank"], r["family"].lower()))
    return out


_THUMB_PIXBUF_CACHE: dict[tuple[str, int, int, int], GdkPixbuf.Pixbuf] = {}


_THUMB_PIXBUF_CACHE_LOCK = threading.Lock()


_THUMB_CACHE_MAX = 160


def _load_cached_thumb_pixbuf(path: Path, width: int, height: int) -> GdkPixbuf.Pixbuf | None:
    """Thread-safe decoded thumbnail cache keyed by (path, mtime_ns, w, h)."""
    try:
        st = path.stat()
        mtime = int(getattr(st, "st_mtime_ns", int(st.st_mtime)))
    except OSError:
        return None
    key = (str(path), mtime, width, height)
    with _THUMB_PIXBUF_CACHE_LOCK:
        cached = _THUMB_PIXBUF_CACHE.get(key)
    if cached is not None:
        return cached
    try:
        pb = GdkPixbuf.Pixbuf.new_from_file_at_scale(str(path), width, height, False)
    except Exception:
        return None
    if pb is None:
        return None
    with _THUMB_PIXBUF_CACHE_LOCK:
        existing = _THUMB_PIXBUF_CACHE.get(key)
        if existing is not None:
            return existing
        while len(_THUMB_PIXBUF_CACHE) >= _THUMB_CACHE_MAX:
            try:
                _THUMB_PIXBUF_CACHE.pop(next(iter(_THUMB_PIXBUF_CACHE)))
            except StopIteration:
                break
        _THUMB_PIXBUF_CACHE[key] = pb
    return pb


def _pixbuf_to_surface(pb: GdkPixbuf.Pixbuf | None) -> cairo.ImageSurface | None:
    """Convert a GdkPixbuf to an ARGB32 Cairo surface via shared zero-copy helper (PNG fallback)."""
    if pb is None:
        return None
    if _shared_pixbuf_to_surface is not None:
        try:
            surf = _shared_pixbuf_to_surface(pb)
            if surf is not None:
                return surf
        except Exception:
            pass
    try:
        ok, png_bytes = pb.save_to_bufferv("png", [], [])
        if ok and png_bytes:
            return cairo.ImageSurface.create_from_png(io.BytesIO(png_bytes))
    except Exception:
        return None
    return None


def _draw_aero_glass_square(
    cr: cairo.Context,
    x: float,
    y: float,
    rw: float,
    rh: float,
    tint_hex: str,
    transparent: bool = True,
    opacity: float = 0.36,
    radius: float = 4.0,
    window_corner: bool = False,
) -> None:
    """Draw the iconic Windows 7 beveled translucent Aero Glass color tile or theme corner pane."""
    tr, tg, tb = _hex_to_rgb(tint_hex)

    def _mix_white(c: float, w: float) -> float:
        return c + (1.0 - c) * w

    def _rrect(rx: float, ry: float, w: float, h: float, r: float) -> None:
        cr.new_sub_path()
        cr.arc(rx + w - r, ry + r, r, -math.pi / 2, 0)
        cr.arc(rx + w - r, ry + h - r, r, 0, math.pi / 2)
        cr.arc(rx + r, ry + h - r, r, math.pi / 2, math.pi)
        cr.arc(rx + r, ry + r, r, math.pi, 3 * math.pi / 2)
        cr.close_path()

    # Delicate Win7 glass drop shadow
    _rrect(x + 1.2, y + 1.8, rw, rh, radius)
    cr.set_source_rgba(0.02, 0.08, 0.18, 0.26 if window_corner else 0.22)
    cr.fill()

    if window_corner:
        alpha = 0.94 if not transparent else max(0.46, min(0.74, opacity + 0.22))
    else:
        alpha = 0.96 if not transparent else max(0.60, min(0.88, opacity + 0.36))

    cr.save()
    _rrect(x, y, rw, rh, radius)
    cr.clip()

    # Luminous base crystal gradient (airy top-left -> vivid glass core -> glowing bottom edge)
    grad = cairo.LinearGradient(x, y, x + rw * 0.24, y + rh)
    grad.add_color_stop_rgba(0.0, _mix_white(tr, 0.68), _mix_white(tg, 0.68), _mix_white(tb, 0.68), alpha * 0.88)
    grad.add_color_stop_rgba(0.40, _mix_white(tr, 0.28), _mix_white(tg, 0.28), _mix_white(tb, 0.28), alpha)
    grad.add_color_stop_rgba(0.52, tr * 0.92, tg * 0.92, tb * 0.92, min(0.96, alpha + 0.08))
    grad.add_color_stop_rgba(0.86, _mix_white(tr, 0.14), _mix_white(tg, 0.14), _mix_white(tb, 0.14), min(0.94, alpha + 0.04))
    grad.add_color_stop_rgba(1.0, _mix_white(tr, 0.36), _mix_white(tg, 0.36), _mix_white(tb, 0.36), alpha)
    cr.set_source(grad)
    cr.rectangle(x, y, rw, rh)
    cr.fill()

    # Signature Win7 top-left diagonal glass glare cut
    cr.save()
    cr.move_to(x, y)
    cr.line_to(x + rw * 0.94, y)
    cr.line_to(x + rw * 0.30, y + rh * 0.56)
    cr.line_to(x, y + rh * 0.74)
    cr.close_path()
    sheen = cairo.LinearGradient(x, y, x + rw * 0.38, y + rh * 0.64)
    sheen.add_color_stop_rgba(0.0, 1.0, 1.0, 1.0, 0.72 if transparent else 0.40)
    sheen.add_color_stop_rgba(0.62, 1.0, 1.0, 1.0, 0.30 if transparent else 0.14)
    sheen.add_color_stop_rgba(1.0, 1.0, 1.0, 1.0, 0.04)
    cr.set_source(sheen)
    cr.fill()
    cr.restore()

    # Crisp twin Aero diagonal reflection ribbons
    if transparent:
        cr.move_to(x + rw * 0.16, y)
        cr.line_to(x + rw * 0.42, y)
        cr.line_to(x + rw * 0.14, y + rh)
        cr.line_to(x - rw * 0.08, y + rh)
        cr.close_path()
        cr.set_source_rgba(1.0, 1.0, 1.0, 0.24)
        cr.fill()

        cr.move_to(x + rw * 0.58, y)
        cr.line_to(x + rw * 0.74, y)
        cr.line_to(x + rw * 0.46, y + rh)
        cr.line_to(x + rw * 0.34, y + rh)
        cr.close_path()
        cr.set_source_rgba(1.0, 1.0, 1.0, 0.16)
        cr.fill()

    # Authentic Win7 theme-card corner window subtle inner frosted bevel hint
    if window_corner:
        # Soft bright upper titlebar frost glaze
        top_frost = cairo.LinearGradient(x, y, x, y + rh * 0.34)
        top_frost.add_color_stop_rgba(0.0, 1.0, 1.0, 1.0, 0.38)
        top_frost.add_color_stop_rgba(1.0, 1.0, 1.0, 1.0, 0.0)
        cr.set_source(top_frost)
        cr.rectangle(x, y, rw, rh * 0.34)
        cr.fill()

        # Recessed subtle inner client-corner plane (mimics Win7 themeui glass corner frame)
        ix, iy, iw, ih = x + 6.5, y + 11.5, rw - 13.0, rh - 17.5
        if iw > 8.0 and ih > 8.0:
            cr.set_source_rgba(1.0, 1.0, 1.0, 0.22 if transparent else 0.18)
            cr.rectangle(ix, iy, iw, ih)
            cr.fill()
            cr.set_source_rgba(0.18, 0.32, 0.48, 0.24)
            cr.set_line_width(0.8)
            cr.rectangle(ix + 0.4, iy + 0.4, iw - 0.8, ih - 0.8)
            cr.stroke()

    # Subtle bottom-rim luminous bounce
    bounce = cairo.LinearGradient(x, y + rh * 0.78, x, y + rh)
    bounce.add_color_stop_rgba(0.0, 1.0, 1.0, 1.0, 0.0)
    bounce.add_color_stop_rgba(1.0, 1.0, 1.0, 1.0, 0.32)
    cr.set_source(bounce)
    cr.rectangle(x, y + rh * 0.78, rw, rh * 0.22)
    cr.fill()

    cr.restore()

    # Inner bright white specular rim + delicate outer Win7 silver-slate border
    _rrect(x + 1.5, y + 1.5, rw - 3.0, rh - 3.0, max(1.0, radius - 1.0))
    cr.set_line_width(1.0)
    cr.set_source_rgba(1.0, 1.0, 1.0, 0.88)
    cr.stroke()

    _rrect(x + 0.5, y + 0.5, rw - 1.0, rh - 1.0, radius)
    cr.set_line_width(1.0)
    cr.set_source_rgba(0.22, 0.34, 0.48, 0.68 if transparent else 0.80)
    cr.stroke()


def _make_win7_theme_card_preview(
    tint_hex: str,
    glass_opacity: float,
    palette: tuple[str, str, str, str] | None = None,
    wallpaper_paths: list[Path] | None = None,
    stacked: bool = False,
    transparent: bool = True,
    solid_color: str | None = None,
) -> Gtk.DrawingArea:
    """
    1:1 Windows 7 Personalization Theme Tile preview (116x78):
      - Crisp single wallpaper or 3-layer Win7 fanned collage with white rims & layered drop shadows
      - Bottom-left overlapping 52x44 beveled translucent Aero Glass corner window block
      - Asynchronous background thumbnail decoding via _pixbuf_to_surface()
    """
    da = Gtk.DrawingArea()
    da.set_content_width(106)
    da.set_content_height(72)
    da.set_halign(Gtk.Align.CENTER)

    tr, tg, tb = _hex_to_rgb(tint_hex)
    if palette is None:
        palette = (
            f"#{int(tr * 105):02X}{int(tg * 105):02X}{int(tb * 105):02X}",
            tint_hex,
            f"#{min(255, int(tr * 255 + 70)):02X}{min(255, int(tg * 255 + 70)):02X}{min(255, int(tb * 255 + 70)):02X}",
            "#E6F6FF",
        )

    surfaces: list[cairo.ImageSurface | None] = [None, None, None]
    paths = [p for p in (wallpaper_paths or []) if _safe_is_file(p)][:3]

    if paths and not solid_color:
        def _decode_worker() -> None:
            decoded: list[GdkPixbuf.Pixbuf | None] = []
            for p in paths:
                decoded.append(_load_cached_thumb_pixbuf(p, 96, 62))

            def _apply() -> bool:
                root = da.get_root()
                if root is None or getattr(root, "_destroyed", False):
                    return False
                changed = False
                for idx, pb in enumerate(decoded[:3]):
                    if pb is not None:
                        s = _pixbuf_to_surface(pb)
                        if s is not None:
                            surfaces[idx] = s
                            changed = True
                if changed:
                    da.queue_draw()
                return False

            GLib.idle_add(_apply)

        threading.Thread(target=_decode_worker, daemon=True).start()

    def _draw_photo_card(
        cr: cairo.Context,
        x: float,
        y: float,
        cw: float,
        ch: float,
        surf: cairo.ImageSurface | None,
        variant: int,
        angle_deg: float = 0.0,
        white_rim: bool = True,
    ) -> None:
        cr.save()
        if abs(angle_deg) > 0.01:
            cx, cy = x + cw * 0.5, y + ch * 0.5
            cr.translate(cx, cy)
            cr.rotate(math.radians(angle_deg))
            cr.translate(-cx, -cy)

        # Layered drop shadow
        cr.set_source_rgba(0.03, 0.09, 0.18, 0.26)
        cr.rectangle(x + 1.5, y + 2.0, cw, ch)
        cr.fill()

        # Crisp Win7 white photo border separating stacked fan layers
        rim = 2.0 if white_rim else 1.0
        if white_rim:
            cr.set_source_rgb(0.985, 0.99, 1.0)
            cr.rectangle(x, y, cw, ch)
            cr.fill()

        ix, iy, iw, ih = x + rim, y + rim, cw - 2.0 * rim, ch - 2.0 * rim
        cr.save()
        cr.rectangle(ix, iy, iw, ih)
        cr.clip()
        if solid_color:
            sr, sg, sb = _hex_to_rgb(solid_color)
            cr.set_source_rgb(sr, sg, sb)
            cr.rectangle(ix, iy, iw, ih)
            cr.fill()
        elif surf is not None:
            sw = surf.get_width()
            sh = surf.get_height()
            if sw > 0 and sh > 0:
                cr.translate(ix, iy)
                cr.scale(iw / float(sw), ih / float(sh))
                cr.set_source_surface(surf, 0, 0)
                cr.paint()
        else:
            cr.translate(ix, iy)
            _draw_aurora_wallpaper(cr, iw, ih, palette, variant=variant)
        cr.restore()

        cr.set_source_rgba(0.32, 0.40, 0.50, 0.64)
        cr.set_line_width(1.0)
        cr.rectangle(x + 0.5, y + 0.5, cw - 1.0, ch - 1.0)
        cr.stroke()
        cr.restore()

    def _draw(_area: Gtk.DrawingArea, cr: cairo.Context, w: int, h: int) -> None:
        cr.save()
        if w > 0 and h > 0:
            cr.scale(float(w) / 116.0, float(h) / 78.0)
        if stacked and not solid_color:
            # Classic Win7 3-layer fanned wallpaper stack with crisp white rims (back -> mid -> front)
            _draw_photo_card(cr, 37.0, 4.0, 69.0, 45.0, surfaces[2], variant=2, angle_deg=6.0, white_rim=True)
            _draw_photo_card(cr, 30.0, 9.0, 69.0, 45.0, surfaces[1], variant=1, angle_deg=-5.0, white_rim=True)
            _draw_photo_card(cr, 23.0, 14.0, 72.0, 46.0, surfaces[0], variant=0, angle_deg=0.0, white_rim=True)
        else:
            _draw_photo_card(cr, 23.0, 7.0, 86.0, 54.0, surfaces[0], variant=0, angle_deg=0.0, white_rim=False)

        # Signature bottom-left overlapping 52x44 translucent Aero Glass corner window block
        _draw_aero_glass_square(
            cr,
            2.0,
            78.0 - 46.0,
            52.0,
            44.0,
            tint_hex,
            transparent=transparent,
            opacity=glass_opacity,
            radius=4.5,
            window_corner=True,
        )
        cr.restore()

    da.set_draw_func(_draw)
    return da


def _make_bottom_tile_bg_icon(
    wallpaper_path: Path | None,
    solid_color: str | None = None,
    tint_hex: str = "#74B8FC",
) -> Gtk.DrawingArea:
    """Authentic Win7 48px-tall crisp framed Desktop Background thumbnail (56x48) for Personalization bottom bar."""
    da = Gtk.DrawingArea()
    da.set_content_width(56)
    da.set_content_height(48)
    da.set_halign(Gtk.Align.CENTER)
    da.set_valign(Gtk.Align.CENTER)

    surf_holder: list[cairo.ImageSurface | None] = [None]
    if wallpaper_path is not None and _safe_is_file(wallpaper_path) and not solid_color:
        def _worker() -> None:
            pb = _load_cached_thumb_pixbuf(wallpaper_path, 52, 36)
            if pb is not None:
                def _apply() -> bool:
                    root = da.get_root()
                    if root is None or getattr(root, "_destroyed", False):
                        return False
                    surf_holder[0] = _pixbuf_to_surface(pb)
                    da.queue_draw()
                    return False
                GLib.idle_add(_apply)
        threading.Thread(target=_worker, daemon=True).start()

    def _draw(_a: Gtk.DrawingArea, cr: cairo.Context, w: int, h: int) -> None:
        # Centered 52x36 crisp Win7 desktop thumbnail inside 56x48 icon slot
        fx, fy, fw, fh = 2.0, 6.0, w - 4.0, h - 12.0

        # Subtle drop shadow
        cr.set_source_rgba(0.04, 0.10, 0.20, 0.22)
        cr.rectangle(fx + 1.0, fy + 1.5, fw, fh)
        cr.fill()

        # Wallpaper interior
        sx, sy, sw, sh = fx + 1.0, fy + 1.0, fw - 2.0, fh - 2.0
        cr.save()
        cr.rectangle(sx, sy, sw, sh)
        cr.clip()
        if solid_color:
            sr, sg, sb = _hex_to_rgb(solid_color)
            cr.set_source_rgb(sr, sg, sb)
            cr.rectangle(sx, sy, sw, sh)
            cr.fill()
        elif surf_holder[0] is not None:
            iw, ih = surf_holder[0].get_width(), surf_holder[0].get_height()
            if iw > 0 and ih > 0:
                cr.translate(sx, sy)
                cr.scale(sw / float(iw), sh / float(ih))
                cr.set_source_surface(surf_holder[0], 0, 0)
                cr.paint()
        else:
            tr, tg, tb = _hex_to_rgb(tint_hex)
            grad = cairo.LinearGradient(sx, sy, sx + sw, sy + sh)
            grad.add_color_stop_rgb(0.0, tr * 0.42, tg * 0.54, min(1.0, tb * 0.84 + 0.14))
            grad.add_color_stop_rgb(1.0, min(1.0, tr + 0.25), min(1.0, tg + 0.28), min(1.0, tb + 0.30))
            cr.set_source(grad)
            cr.rectangle(sx, sy, sw, sh)
            cr.fill()
        cr.restore()

        # Fine inner specular highlight + crisp outer dark-slate frame
        cr.set_source_rgba(1.0, 1.0, 1.0, 0.55)
        cr.set_line_width(1.0)
        cr.rectangle(fx + 1.5, fy + 1.5, fw - 3.0, fh - 3.0)
        cr.stroke()

        cr.set_source_rgba(0.28, 0.36, 0.46, 0.78)
        cr.set_line_width(1.0)
        cr.rectangle(fx + 0.5, fy + 0.5, fw - 1.0, fh - 1.0)
        cr.stroke()

    da.set_draw_func(_draw)
    return da


def _make_bottom_tile_color_icon(state: dict[str, Any]) -> Gtk.DrawingArea:
    """Authentic Win7 38x38 luminous beveled Aero Glass refraction square (in 56x48 slot)."""
    da = Gtk.DrawingArea()
    da.set_content_width(56)
    da.set_content_height(48)
    da.set_halign(Gtk.Align.CENTER)
    da.set_valign(Gtk.Align.CENTER)

    def _draw(_a: Gtk.DrawingArea, cr: cairo.Context, w: int, h: int) -> None:
        hx = str(state.get("tint") or "#74B8FC")
        trans = bool(state.get("transparency", True))
        op = float(state.get("opacity", 0.36))
        box_sz = 38.0
        ox = round((w - box_sz) * 0.5)
        oy = round((h - box_sz) * 0.5)
        _draw_aero_glass_square(cr, ox, oy, box_sz, box_sz, hx, transparent=trans, opacity=op, radius=4.5)

    da.set_draw_func(_draw)
    return da


def _make_bottom_tile_sound_icon() -> Gtk.DrawingArea:
    """Authentic Win7 Sounds icon (56x48): uses local BYOA `controlpanel/mmsys-200.png` if present, else Cairo fallback."""
    da = Gtk.DrawingArea()
    da.set_content_width(56)
    da.set_content_height(48)
    da.set_halign(Gtk.Align.CENTER)
    da.set_valign(Gtk.Align.CENTER)
    sprite_surf = _load_cp_png_surface("controlpanel", "mmsys-200.png")

    def _draw(_a: Gtk.DrawingArea, cr: cairo.Context, w: int, h: int) -> None:
        if sprite_surf is not None and w > 0 and h > 0:
            sw, sh = float(sprite_surf.get_width()), float(sprite_surf.get_height())
            if sw > 0 and sh > 0:
                sc = min(float(w) / sw, float(h) / sh)
                dx = (float(w) - sw * sc) * 0.5
                dy = (float(h) - sh * sc) * 0.5
                cr.save()
                cr.translate(dx, dy)
                cr.scale(sc, sc)
                cr.set_source_surface(sprite_surf, 0.0, 0.0)
                if hasattr(cairo, "FILTER_BEST"):
                    cr.get_source().set_filter(cairo.FILTER_BEST)
                cr.paint()
                cr.restore()
                return
        # 1. Soft floor shadow under angled speaker
        cr.save()
        cr.translate(29.0, 42.5)
        cr.scale(1.0, 0.32)
        sh_grad = cairo.RadialGradient(0, 0, 2.0, 0, 0, 19.0)
        sh_grad.add_color_stop_rgba(0.0, 0.04, 0.10, 0.20, 0.36)
        sh_grad.add_color_stop_rgba(1.0, 0.04, 0.10, 0.20, 0.0)
        cr.set_source(sh_grad)
        cr.arc(0, 0, 19.0, 0, 2 * math.pi)
        cr.fill()
        cr.restore()

        # 2. Angled glossy Win7 acoustic speaker body (perspective cabinet)
        cr.save()
        # Lower dark chassis base
        cr.move_to(13.0, 32.5)
        cr.line_to(28.0, 24.5)
        cr.line_to(44.0, 31.0)
        cr.line_to(43.5, 36.2)
        cr.line_to(29.0, 44.2)
        cr.line_to(13.5, 37.8)
        cr.close_path()
        base_grad = cairo.LinearGradient(13.0, 28.0, 44.0, 42.0)
        base_grad.add_color_stop_rgb(0.0, 0.22, 0.26, 0.31)
        base_grad.add_color_stop_rgb(0.50, 0.09, 0.11, 0.15)
        base_grad.add_color_stop_rgb(1.0, 0.18, 0.22, 0.28)
        cr.set_source(base_grad)
        cr.fill_preserve()
        cr.set_source_rgba(0.05, 0.07, 0.11, 0.90)
        cr.set_line_width(1.0)
        cr.stroke()

        # Glossy top face plate (tilted silver-graphite bevel)
        cr.move_to(12.5, 31.8)
        cr.line_to(28.0, 23.6)
        cr.line_to(44.2, 30.2)
        cr.line_to(29.0, 39.0)
        cr.close_path()
        top_grad = cairo.LinearGradient(13.0, 23.6, 44.0, 39.0)
        top_grad.add_color_stop_rgb(0.0, 0.78, 0.83, 0.88)
        top_grad.add_color_stop_rgb(0.32, 0.44, 0.49, 0.56)
        top_grad.add_color_stop_rgb(0.62, 0.16, 0.19, 0.24)
        top_grad.add_color_stop_rgb(1.0, 0.36, 0.41, 0.48)
        cr.set_source(top_grad)
        cr.fill_preserve()
        cr.set_source_rgba(0.90, 0.94, 0.98, 0.72)
        cr.set_line_width(0.9)
        cr.stroke()

        # Recessed woofer acoustic cone ellipse
        cr.save()
        cr.translate(28.4, 31.2)
        cr.rotate(math.radians(-6.0))
        cr.scale(1.0, 0.56)
        cone_grad = cairo.RadialGradient(-1.5, -1.5, 1.0, 0.0, 0.0, 9.8)
        cone_grad.add_color_stop_rgb(0.0, 0.28, 0.32, 0.38)
        cone_grad.add_color_stop_rgb(0.65, 0.08, 0.10, 0.14)
        cone_grad.add_color_stop_rgb(1.0, 0.56, 0.62, 0.68)
        cr.set_source(cone_grad)
        cr.arc(0, 0, 9.8, 0, 2 * math.pi)
        cr.fill()
        cr.set_source_rgba(0.84, 0.89, 0.95, 0.68)
        cr.set_line_width(1.1)
        cr.arc(0, 0, 9.5, 0, 2 * math.pi)
        cr.stroke()

        # Metallic center dust cap
        cap_grad = cairo.RadialGradient(-1.2, -1.2, 0.4, 0.0, 0.0, 3.8)
        cap_grad.add_color_stop_rgb(0.0, 0.96, 0.98, 1.0)
        cap_grad.add_color_stop_rgb(0.55, 0.56, 0.64, 0.74)
        cap_grad.add_color_stop_rgb(1.0, 0.18, 0.22, 0.28)
        cr.set_source(cap_grad)
        cr.arc(0, 0, 3.8, 0, 2 * math.pi)
        cr.fill()
        cr.restore()
        cr.restore()

        # 3. Three vivid Win7 cobalt-to-aqua floating musical notes above the speaker
        def _note_head(cx: float, cy: float, rx: float = 3.2, ry: float = 2.3) -> None:
            cr.save()
            cr.translate(cx, cy)
            cr.rotate(math.radians(-22.0))
            cr.scale(rx, ry)
            ng = cairo.RadialGradient(-0.3, -0.3, 0.1, 0.0, 0.0, 1.1)
            ng.add_color_stop_rgb(0.0, 0.52, 0.86, 1.0)
            ng.add_color_stop_rgb(0.52, 0.10, 0.48, 0.88)
            ng.add_color_stop_rgb(1.0, 0.04, 0.24, 0.58)
            cr.set_source(ng)
            cr.arc(0, 0, 1.0, 0, 2 * math.pi)
            cr.fill()
            cr.set_source_rgba(0.04, 0.20, 0.48, 0.78)
            cr.set_line_width(0.28)
            cr.arc(0, 0, 1.0, 0, 2 * math.pi)
            cr.stroke()
            cr.restore()

        # Left single eighth note (♪)
        cr.set_line_cap(cairo.LINE_CAP_ROUND)
        cr.set_source_rgb(0.08, 0.42, 0.82)
        cr.set_line_width(1.9)
        cr.move_to(17.5, 22.8)
        cr.line_to(17.5, 10.6)
        cr.stroke()
        cr.move_to(17.5, 10.8)
        cr.curve_to(22.2, 11.4, 23.4, 14.5, 21.6, 17.4)
        cr.set_line_width(2.0)
        cr.stroke()
        _note_head(15.2, 23.2, 3.1, 2.2)

        # Center-right beamed pair of eighth notes (♫)
        beam_grad = cairo.LinearGradient(28.0, 5.5, 42.0, 14.0)
        beam_grad.add_color_stop_rgb(0.0, 0.26, 0.68, 0.98)
        beam_grad.add_color_stop_rgb(0.60, 0.08, 0.44, 0.86)
        beam_grad.add_color_stop_rgb(1.0, 0.05, 0.28, 0.66)

        # Stems
        cr.set_source(beam_grad)
        cr.set_line_width(1.9)
        cr.move_to(30.4, 19.6)
        cr.line_to(30.4, 7.6)
        cr.move_to(41.8, 22.4)
        cr.line_to(41.8, 10.4)
        cr.stroke()

        # Glossy angled top beam
        cr.move_to(29.8, 6.4)
        cr.line_to(42.5, 9.2)
        cr.line_to(42.5, 12.2)
        cr.line_to(29.8, 9.4)
        cr.close_path()
        cr.set_source(beam_grad)
        cr.fill()
        cr.set_source_rgba(0.86, 0.96, 1.0, 0.72)
        cr.set_line_width(0.8)
        cr.move_to(30.4, 7.1)
        cr.line_to(41.9, 9.6)
        cr.stroke()

        _note_head(28.0, 20.0, 3.2, 2.3)
        _note_head(39.4, 22.8, 3.2, 2.3)

    da.set_draw_func(_draw)
    return da


def _make_win7_swatch_gem(hex_color: str, width: int = 52, height: int = 52) -> Gtk.DrawingArea:
    """Authentic Windows 7 Window Color 52x52 beveled crystal glass swatch square."""
    da = Gtk.DrawingArea()
    da.set_content_width(width)
    da.set_content_height(height)
    da.set_halign(Gtk.Align.CENTER)
    da.set_valign(Gtk.Align.CENTER)

    def _draw(_a: Gtk.DrawingArea, cr: cairo.Context, w: int, h: int) -> None:
        _draw_aero_glass_square(
            cr,
            1.0,
            1.0,
            w - 2.0,
            h - 2.0,
            hex_color,
            transparent=True,
            opacity=0.46,
            radius=3.5,
        )

    da.set_draw_func(_draw)
    return da


def _make_win7_info_badge(size: int = 16) -> Gtk.DrawingArea:
    """Crisp Win7 circular information icon ('i'): uses BYOA `controlpanel/info-badge.png` if present, else Cairo fallback."""
    da = Gtk.DrawingArea()
    da.set_content_width(size)
    da.set_content_height(size)
    da.set_valign(Gtk.Align.CENTER)
    sprite_surf = _load_cp_png_surface("controlpanel", "info-badge.png")

    def _draw(_a: Gtk.DrawingArea, cr: cairo.Context, w: int, h: int) -> None:
        if sprite_surf is not None and w > 0 and h > 0:
            sw, sh = float(sprite_surf.get_width()), float(sprite_surf.get_height())
            if sw > 0 and sh > 0:
                sc = min(float(w) / sw, float(h) / sh)
                cr.save()
                cr.translate((float(w) - sw * sc) * 0.5, (float(h) - sh * sc) * 0.5)
                cr.scale(sc, sc)
                cr.set_source_surface(sprite_surf, 0.0, 0.0)
                if hasattr(cairo, "FILTER_BEST"):
                    cr.get_source().set_filter(cairo.FILTER_BEST)
                cr.paint()
                cr.restore()
                return
        cx, cy = w * 0.5, h * 0.5
        r = min(w, h) * 0.5 - 1.0
        bg = cairo.RadialGradient(cx - r * 0.25, cy - r * 0.35, r * 0.1, cx, cy, r)
        bg.add_color_stop_rgb(0.0, 0.54, 0.80, 1.0)
        bg.add_color_stop_rgb(0.55, 0.14, 0.45, 0.84)
        bg.add_color_stop_rgb(1.0, 0.08, 0.28, 0.62)
        cr.set_source(bg)
        cr.arc(cx, cy, r, 0, 2 * math.pi)
        cr.fill()

        cr.set_source_rgba(0.08, 0.26, 0.54, 0.88)
        cr.set_line_width(0.9)
        cr.arc(cx, cy, r, 0, 2 * math.pi)
        cr.stroke()

        # Crisp white 'i' glyph
        cr.set_source_rgb(1.0, 1.0, 1.0)
        cr.arc(cx, cy - r * 0.44, 1.25, 0, 2 * math.pi)
        cr.fill()
        cr.set_line_width(1.9)
        cr.set_line_cap(cairo.LINE_CAP_ROUND)
        cr.move_to(cx, cy - r * 0.12)
        cr.line_to(cx, cy + r * 0.48)
        cr.stroke()

    da.set_draw_func(_draw)
    return da


def _make_win7_disclosure_orb(expanded_ref: list[bool], hovered_ref: list[bool]) -> Gtk.DrawingArea:
    """Authentic 18x18 Windows 7 circular beveled disclosure button with crisp chevron (⌄/⌃)."""
    da = Gtk.DrawingArea()
    da.set_content_width(18)
    da.set_content_height(18)
    da.set_valign(Gtk.Align.CENTER)

    def _draw(_a: Gtk.DrawingArea, cr: cairo.Context, w: int, h: int) -> None:
        cx, cy = w * 0.5, h * 0.5
        r = min(w, h) * 0.5 - 1.0
        hov = bool(hovered_ref[0])
        exp = bool(expanded_ref[0])

        bg = cairo.LinearGradient(0, cy - r, 0, cy + r)
        if hov:
            bg.add_color_stop_rgb(0.0, 0.96, 0.99, 1.0)
            bg.add_color_stop_rgb(0.48, 0.86, 0.95, 1.0)
            bg.add_color_stop_rgb(0.52, 0.74, 0.90, 0.99)
            bg.add_color_stop_rgb(1.0, 0.86, 0.95, 1.0)
        else:
            bg.add_color_stop_rgb(0.0, 1.0, 1.0, 1.0)
            bg.add_color_stop_rgb(0.48, 0.94, 0.96, 0.98)
            bg.add_color_stop_rgb(0.52, 0.87, 0.90, 0.94)
            bg.add_color_stop_rgb(1.0, 0.95, 0.97, 0.99)
        cr.set_source(bg)
        cr.arc(cx, cy, r, 0, 2 * math.pi)
        cr.fill()

        # Inner highlight ring
        cr.set_source_rgba(1.0, 1.0, 1.0, 0.88)
        cr.set_line_width(0.9)
        cr.arc(cx, cy, r - 1.0, 0, 2 * math.pi)
        cr.stroke()

        # Outer silver / ice-blue rim
        if hov:
            cr.set_source_rgb(0.24, 0.50, 0.70)
        else:
            cr.set_source_rgb(0.56, 0.62, 0.69)
        cr.set_line_width(1.0)
        cr.arc(cx, cy, r, 0, 2 * math.pi)
        cr.stroke()

        # Crisp anti-aliased Win7 V-chevron
        cr.set_source_rgb(0.11, 0.24, 0.42)
        cr.set_line_width(1.6)
        cr.set_line_cap(cairo.LINE_CAP_ROUND)
        cr.set_line_join(cairo.LINE_JOIN_ROUND)
        if exp:
            cr.move_to(cx - 3.6, cy + 1.6)
            cr.line_to(cx, cy - 2.0)
            cr.line_to(cx + 3.6, cy + 1.6)
        else:
            cr.move_to(cx - 3.6, cy - 1.6)
            cr.line_to(cx, cy + 2.0)
            cr.line_to(cx + 3.6, cy - 1.6)
        cr.stroke()

    da.set_draw_func(_draw)
    return da


def _make_win7_uac_shield_icon(size: int = 16) -> Gtk.DrawingArea:
    """Crisp Win7 UAC shield icon: uses BYOA `controlpanel/uac-shield.png` if present, else Cairo fallback."""
    da = Gtk.DrawingArea()
    da.set_content_width(size)
    da.set_content_height(size)
    da.set_valign(Gtk.Align.CENTER)
    sprite_surf = _load_cp_png_surface("controlpanel", "uac-shield.png")

    def _draw(_a: Gtk.DrawingArea, cr: cairo.Context, w: int, h: int) -> None:
        if sprite_surf is not None and w > 0 and h > 0:
            sw, sh = float(sprite_surf.get_width()), float(sprite_surf.get_height())
            if sw > 0 and sh > 0:
                sc = min(float(w) / sw, float(h) / sh)
                cr.save()
                cr.translate((float(w) - sw * sc) * 0.5, (float(h) - sh * sc) * 0.5)
                cr.scale(sc, sc)
                cr.set_source_surface(sprite_surf, 0.0, 0.0)
                if hasattr(cairo, "FILTER_BEST"):
                    cr.get_source().set_filter(cairo.FILTER_BEST)
                cr.paint()
                cr.restore()
                return
        def _shield_path(inset: float) -> None:
            x0, y0 = 2.0 + inset, 1.2 + inset
            x1 = w - 2.0 - inset
            cx = w * 0.5
            ym = h * 0.56
            yb = h - 1.4 - inset
            cr.new_sub_path()
            cr.move_to(cx, y0)
            cr.line_to(x1, y0 + 1.8)
            cr.curve_to(x1, ym, cx + 3.2, yb - 1.6, cx, yb)
            cr.curve_to(cx - 3.2, yb - 1.6, x0, ym, x0, y0 + 1.8)
            cr.close_path()

        cr.save()
        _shield_path(0.6)
        cr.clip()
        cx, cy = w * 0.5, h * 0.50
        # Top-left: Win7 royal blue
        cr.set_source_rgb(0.16, 0.49, 0.86)
        cr.rectangle(0, 0, cx, cy)
        cr.fill()
        # Top-right: Win7 warm amber-gold
        cr.set_source_rgb(0.95, 0.78, 0.14)
        cr.rectangle(cx, 0, w - cx, cy)
        cr.fill()
        # Bottom-left: Win7 warm gold
        cr.set_source_rgb(0.92, 0.72, 0.10)
        cr.rectangle(0, cy, cx, h - cy)
        cr.fill()
        # Bottom-right: Win7 royal blue
        cr.set_source_rgb(0.12, 0.44, 0.80)
        cr.rectangle(cx, cy, w - cx, h - cy)
        cr.fill()

        # Glossy top highlight sheen
        sheen = cairo.LinearGradient(0, 1.0, 0, cy)
        sheen.add_color_stop_rgba(0.0, 1.0, 1.0, 1.0, 0.45)
        sheen.add_color_stop_rgba(1.0, 1.0, 1.0, 1.0, 0.0)
        cr.set_source(sheen)
        cr.rectangle(0, 0, w, cy)
        cr.fill()
        cr.restore()

        # Metallic outer silver-slate rim
        _shield_path(0.4)
        cr.set_source_rgba(0.28, 0.34, 0.42, 0.90)
        cr.set_line_width(1.0)
        cr.stroke()

    da.set_draw_func(_draw)
    return da


def _make_bg_position_preview(
    mode_getter: Callable[[], str],
    surface_holder: list[cairo.ImageSurface | None],
    solid_hex_holder: list[str],
) -> Gtk.DrawingArea:
    """
    Authentic Win7 44x32 miniature desktop-fit preview for the Picture Position combo button
    and dropdown items (Fill / Fit / Stretch / Tile / Center).
    """
    da = Gtk.DrawingArea()
    da.set_content_width(44)
    da.set_content_height(32)
    da.set_valign(Gtk.Align.CENTER)

    def _draw(_a: Gtk.DrawingArea, cr: cairo.Context, w: int, h: int) -> None:
        mode = mode_getter()
        surf = surface_holder[0]
        bg_r, bg_g, bg_b = _hex_to_rgb(solid_hex_holder[0] or "#1E3A5F")

        # Recessed thin Win7 desktop screen background
        ix, iy, iw, ih = 1.5, 1.5, w - 3.0, h - 3.0
        cr.save()
        cr.rectangle(ix, iy, iw, ih)
        cr.clip()

        # Screen backdrop (visible for Fit / Center letterbox margins)
        cr.set_source_rgb(bg_r * 0.45, bg_g * 0.48, bg_b * 0.56)
        cr.rectangle(ix, iy, iw, ih)
        cr.fill()

        def _paint_photo_box(bx: float, by: float, bw: float, bh: float, cover: bool = False) -> None:
            cr.save()
            cr.rectangle(bx, by, bw, bh)
            cr.clip()
            if surf is not None:
                sw, sh = float(surf.get_width()), float(surf.get_height())
                if sw > 0 and sh > 0:
                    if cover:
                        scale = max(bw / sw, bh / sh)
                        dw, dh = sw * scale, sh * scale
                        cr.translate(bx + (bw - dw) * 0.5, by + (bh - dh) * 0.5)
                        cr.scale(scale, scale)
                    else:
                        cr.translate(bx, by)
                        cr.scale(bw / sw, bh / sh)
                    cr.set_source_surface(surf, 0, 0)
                    cr.paint()
            else:
                grad = cairo.LinearGradient(bx, by, bx + bw, by + bh)
                grad.add_color_stop_rgb(0.0, 0.14, 0.46, 0.82)
                grad.add_color_stop_rgb(0.60, 0.24, 0.68, 0.94)
                grad.add_color_stop_rgb(1.0, 0.46, 0.84, 0.68)
                cr.set_source(grad)
                cr.rectangle(bx, by, bw, bh)
                cr.fill()
            cr.restore()

        if mode == "zoom":
            # Fill: full edge-to-edge cover crop
            _paint_photo_box(ix, iy, iw, ih, cover=True)
        elif mode == "scaled":
            # Fit: clear left/right letterbox bars showing preserved aspect ratio
            pad_x = 5.0
            _paint_photo_box(ix + pad_x, iy, iw - 2.0 * pad_x, ih, cover=False)
        elif mode == "stretched":
            # Stretch: full stretch across entire frame with subtle side guide lines
            _paint_photo_box(ix, iy, iw, ih, cover=False)
        elif mode == "wallpaper":
            # Tile: crisp 2x2 mosaic
            hw, hh = iw * 0.5, ih * 0.5
            for gy in range(2):
                for gx in range(2):
                    _paint_photo_box(ix + gx * hw, iy + gy * hh, hw - 0.5, hh - 0.5, cover=True)
        else:
            # Center: centered inset image surrounded by desktop color
            cw, ch = iw * 0.58, ih * 0.58
            cx, cy = ix + (iw - cw) * 0.5, iy + (ih - ch) * 0.5
            _paint_photo_box(cx, cy, cw, ch, cover=True)

        cr.restore()

        # Crisp Win7 outer monitor frame
        cr.set_source_rgba(0.28, 0.36, 0.46, 0.82)
        cr.set_line_width(1.0)
        cr.rectangle(0.5, 0.5, w - 1.0, h - 1.0)
        cr.stroke()

    da.set_draw_func(_draw)
    return da


def _make_hsv_gradient_bar(mode: str, hsl_state: dict[str, Any]) -> Gtk.DrawingArea:
    """Live Cairo Win7 HSL gradient strip for Hue / Saturation / Brightness (Lightness) mixer sliders."""
    da = Gtk.DrawingArea()
    da.set_hexpand(True)
    da.set_content_height(10)

    def _draw(_a: Gtk.DrawingArea, cr: cairo.Context, w: int, h: int) -> None:
        h_deg = float(hsl_state.get("h", 210.0))
        s_pct = float(hsl_state.get("s", 80.0))
        l_pct = float(hsl_state.get("l", hsl_state.get("v", 55.0)))
        h_norm = (h_deg % 360.0) / 360.0
        s01 = max(0.0, min(1.0, s_pct / 100.0))
        l01 = max(0.0, min(1.0, l_pct / 100.0))
        grad = cairo.LinearGradient(0.0, 0.0, float(w), 0.0)
        if mode == "h":
            for i in range(7):
                frac = i / 6.0
                r, g, b = colorsys.hls_to_rgb(frac, 0.50, 0.90)
                grad.add_color_stop_rgb(frac, r, g, b)
        elif mode == "s":
            l_eff = max(0.18, min(0.82, l01))
            r0, g0, b0 = colorsys.hls_to_rgb(h_norm, l_eff, 0.0)
            r1, g1, b1 = colorsys.hls_to_rgb(h_norm, l_eff, 1.0)
            grad.add_color_stop_rgb(0.0, r0, g0, b0)
            grad.add_color_stop_rgb(1.0, r1, g1, b1)
        else:
            # Authentic Win7 HSL Brightness/Lightness bar: 0% black -> 50% vivid chroma -> 100% crisp white
            r_mid, g_mid, b_mid = colorsys.hls_to_rgb(h_norm, 0.5, s01)
            grad.add_color_stop_rgb(0.0, 0.0, 0.0, 0.0)
            grad.add_color_stop_rgb(0.5, r_mid, g_mid, b_mid)
            grad.add_color_stop_rgb(1.0, 1.0, 1.0, 1.0)
        cr.set_source(grad)
        cr.rectangle(0.5, 0.5, max(1.0, w - 1.0), max(1.0, h - 1.0))
        cr.fill()
        cr.set_source_rgba(0.45, 0.54, 0.64, 0.72)
        cr.set_line_width(1.0)
        cr.rectangle(0.5, 0.5, max(1.0, w - 1.0), max(1.0, h - 1.0))
        cr.stroke()

    da.set_draw_func(_draw)
    return da


def _make_theme_preview_widget(
    tint_hex: str,
    glass_opacity: float,
    palette: tuple[str, str, str, str] | None = None,
    wallpaper_path: Path | None = None,
) -> Gtk.DrawingArea:
    """
    Render a miniature 156x88 Windows 7 Personalization theme preview:
    aurora or real wallpaper backdrop + frosted translucent Aero window + bottom Superbar.
    """
    da = Gtk.DrawingArea()
    da.set_content_width(156)
    da.set_content_height(88)
    da.set_halign(Gtk.Align.CENTER)

    thumb_surface: list[cairo.ImageSurface | None] = [None]
    if wallpaper_path is not None and _safe_is_file(wallpaper_path):
        try:
            pb = GdkPixbuf.Pixbuf.new_from_file_at_scale(str(wallpaper_path), 156, 88, False)
            if pb is not None:
                thumb_surface[0] = _pixbuf_to_surface(pb)
        except Exception:
            thumb_surface[0] = None

    tr, tg, tb = _hex_to_rgb(tint_hex)
    if palette is None:
        palette = (
            f"#{int(tr * 110):02X}{int(tg * 110):02X}{int(tb * 110):02X}",
            tint_hex,
            f"#{min(255, int(tr * 255 + 75)):02X}{min(255, int(tg * 255 + 75)):02X}{min(255, int(tb * 255 + 75)):02X}",
            "#E2F6FF",
        )

    def _draw(_area: Gtk.DrawingArea, cr: cairo.Context, w: int, h: int) -> None:
        rad = 4.0

        def _rrect(x: float, y: float, rw: float, rh: float, r: float) -> None:
            cr.new_sub_path()
            cr.arc(x + rw - r, y + r, r, -math.pi / 2, 0)
            cr.arc(x + rw - r, y + rh - r, r, 0, math.pi / 2)
            cr.arc(x + r, y + rh - r, r, math.pi / 2, math.pi)
            cr.arc(x + r, y + r, r, math.pi, 3 * math.pi / 2)
            cr.close_path()

        cr.save()
        _rrect(0.5, 0.5, w - 1.0, h - 1.0, rad)
        cr.clip()

        # 1. Miniature wallpaper background
        if thumb_surface[0] is not None:
            sw = thumb_surface[0].get_width()
            sh = thumb_surface[0].get_height()
            if sw > 0 and sh > 0:
                cr.save()
                cr.scale(w / float(sw), h / float(sh))
                cr.set_source_surface(thumb_surface[0], 0, 0)
                cr.paint()
                cr.restore()
        else:
            _draw_aurora_wallpaper(cr, float(w), float(h), palette)

        # 2. Miniature Win7 Aero Glass window floating in center-right
        wx, wy, ww, wh = 20.0, 12.0, w - 34.0, h - 28.0
        # Drop shadow
        _rrect(wx + 1.5, wy + 2.5, ww, wh, 4.0)
        cr.set_source_rgba(0.0, 0.05, 0.14, 0.42)
        cr.fill()

        # Frosted glass outer frame
        alpha = max(0.30, min(0.84, glass_opacity + 0.18))
        _rrect(wx, wy, ww, wh, 4.0)
        g_grad = cairo.LinearGradient(wx, wy, wx, wy + wh)
        g_grad.add_color_stop_rgba(0.0, min(1.0, tr + 0.25), min(1.0, tg + 0.25), min(1.0, tb + 0.25), alpha)
        g_grad.add_color_stop_rgba(0.35, tr, tg, tb, alpha + 0.08)
        g_grad.add_color_stop_rgba(1.0, tr * 0.72, tg * 0.72, tb * 0.72, alpha + 0.12)
        cr.set_source(g_grad)
        cr.fill()

        # Specular glass top sheen + diagonal streak
        cr.save()
        _rrect(wx, wy, ww, wh, 4.0)
        cr.clip()
        sheen = cairo.LinearGradient(wx, wy, wx, wy + 15.0)
        sheen.add_color_stop_rgba(0.0, 1.0, 1.0, 1.0, 0.56)
        sheen.add_color_stop_rgba(1.0, 1.0, 1.0, 1.0, 0.08)
        cr.set_source(sheen)
        cr.rectangle(wx, wy, ww, 15.0)
        cr.fill()

        cr.move_to(wx + ww * 0.18, wy)
        cr.line_to(wx + ww * 0.40, wy)
        cr.line_to(wx + ww * 0.22, wy + wh)
        cr.line_to(wx + ww * 0.04, wy + wh)
        cr.close_path()
        cr.set_source_rgba(1.0, 1.0, 1.0, 0.18)
        cr.fill()
        cr.restore()

        # Mini caption buttons (Min, Max, Red Close)
        cr.set_source_rgba(0.88, 0.95, 1.0, 0.65)
        cr.rectangle(wx + ww - 30.0, wy + 1.0, 8.0, 7.0)
        cr.rectangle(wx + ww - 21.0, wy + 1.0, 8.0, 7.0)
        cr.fill()
        cr.set_source_rgba(0.84, 0.24, 0.22, 0.90)
        cr.rectangle(wx + ww - 12.0, wy + 1.0, 10.0, 7.0)
        cr.fill()

        # Solid crisp white client area inside mini window
        cr.rectangle(wx + 4.5, wy + 14.0, ww - 9.0, wh - 18.5)
        cr.set_source_rgb(0.985, 0.992, 1.0)
        cr.fill()
        # Mini ice-blue sidebar strip inside window
        cr.rectangle(wx + 4.5, wy + 14.0, 22.0, wh - 18.5)
        cr.set_source_rgb(0.91, 0.95, 0.99)
        cr.fill()

        # Mini window border + inner white bevel
        _rrect(wx + 0.5, wy + 0.5, ww - 1.0, wh - 1.0, 3.5)
        cr.set_line_width(1.0)
        cr.set_source_rgba(0.06, 0.14, 0.24, 0.72)
        cr.stroke()
        _rrect(wx + 1.5, wy + 1.5, ww - 3.0, wh - 3.0, 2.8)
        cr.set_source_rgba(1.0, 1.0, 1.0, 0.62)
        cr.stroke()

        # 3. Miniature bottom Aero Superbar + glossy Start Orb
        bar_h = 12.0
        bar_y = h - bar_h
        bgrad = cairo.LinearGradient(0, bar_y, 0, h)
        bgrad.add_color_stop_rgba(0.0, min(1.0, tr + 0.15), min(1.0, tg + 0.15), min(1.0, tb + 0.15), min(0.92, alpha + 0.18))
        bgrad.add_color_stop_rgba(1.0, tr * 0.55, tg * 0.55, tb * 0.55, min(0.95, alpha + 0.26))
        cr.set_source(bgrad)
        cr.rectangle(0, bar_y, w, bar_h)
        cr.fill()
        cr.set_source_rgba(1.0, 1.0, 1.0, 0.55)
        cr.rectangle(0, bar_y, w, 1.0)
        cr.fill()

        # Start orb dot
        orb = cairo.RadialGradient(9.0, bar_y + 5.5, 1.0, 9.0, bar_y + 6.0, 5.5)
        orb.add_color_stop_rgba(0.0, 0.65, 0.95, 1.0, 0.98)
        orb.add_color_stop_rgba(0.65, 0.10, 0.52, 0.88, 0.96)
        orb.add_color_stop_rgba(1.0, 0.04, 0.20, 0.45, 0.95)
        cr.arc(9.0, bar_y + 6.0, 5.0, 0, 2 * math.pi)
        cr.set_source(orb)
        cr.fill()

        cr.restore()

        # Crisp outer border around preview tile
        _rrect(0.5, 0.5, w - 1.0, h - 1.0, rad)
        cr.set_line_width(1.0)
        cr.set_source_rgba(0.18, 0.34, 0.52, 0.55)
        cr.stroke()

    da.set_draw_func(_draw)
    return da


def _make_font_specimen_canvas(state: dict[str, Any]) -> Gtk.DrawingArea:
    """
    Live multi-size PangoCairo font preview canvas (10, 12, 16, 22, 30 pt) styled
    after the Windows 7 pure-white Font Viewer specimen sheet.
    Reads `state["family"]`, `state["sample_text"]`, and `state["alphabet"]` on redraw.
    """
    da = Gtk.DrawingArea()
    da.set_hexpand(True)
    da.set_content_height(262)
    da.add_css_class("cp-font-canvas")

    def _draw(_area: Gtk.DrawingArea, cr: cairo.Context, w: int, h: int) -> None:
        cr.set_source_rgb(1.0, 1.0, 1.0)
        cr.rectangle(0, 0, w, h)
        cr.fill()

        family = str(state.get("family") or "Sans")
        sample = str(state.get("sample_text") or "The quick brown fox jumps over the lazy dog. 0123456789")
        alphabet = str(
            state.get("alphabet")
            or "abcdefghijklmnopqrstuvwxyz ABCDEFGHIJKLMNOPQRSTUVWXYZ 1234567890.:,;'\"(!?)"
        )

        # Crisp Win7 Font Viewer header block (family name + alphabet line + hairline rule)
        hdr_layout = PangoCairo.create_layout(cr)
        hdr_desc = Pango.FontDescription.new()
        hdr_desc.set_family(family)
        hdr_desc.set_weight(Pango.Weight.SEMIBOLD)
        hdr_desc.set_size(int(13 * Pango.SCALE))
        hdr_layout.set_font_description(hdr_desc)
        hdr_layout.set_text(family, -1)
        hdr_layout.set_width(int(max(60, w - 24) * Pango.SCALE))
        hdr_layout.set_ellipsize(Pango.EllipsizeMode.END)
        cr.set_source_rgb(0.0, 0.20, 0.60)
        cr.move_to(12, 7)
        PangoCairo.show_layout(cr, hdr_layout)

        alpha_layout = PangoCairo.create_layout(cr)
        alpha_desc = Pango.FontDescription.new()
        alpha_desc.set_family(family)
        alpha_desc.set_size(int(9.2 * Pango.SCALE))
        alpha_layout.set_font_description(alpha_desc)
        alpha_layout.set_single_paragraph_mode(True)
        alpha_layout.set_ellipsize(Pango.EllipsizeMode.END)
        alpha_layout.set_width(int(max(60, w - 24) * Pango.SCALE))
        alpha_layout.set_text(alphabet, -1)
        cr.set_source_rgb(0.24, 0.30, 0.38)
        cr.move_to(12, 29)
        PangoCairo.show_layout(cr, alpha_layout)

        cr.set_source_rgb(0.835, 0.875, 0.90)
        cr.set_line_width(1.0)
        cr.move_to(10, 48.5)
        cr.line_to(w - 10, 48.5)
        cr.stroke()

        y = 54.0
        left_col = 48.0
        text_width = max(80.0, float(w) - left_col - 14.0)

        for pt in PREVIEW_PT_SIZES:
            if y > h - 10:
                break
            tag_layout = PangoCairo.create_layout(cr)
            tag_desc = Pango.FontDescription.new()
            tag_desc.set_family("Monospace")
            tag_desc.set_size(int(8.2 * Pango.SCALE))
            tag_layout.set_font_description(tag_desc)
            tag_layout.set_text(f"{pt}", -1)
            cr.set_source_rgb(0.38, 0.46, 0.56)
            cr.move_to(14, y + max(1.5, pt * 0.20))
            PangoCairo.show_layout(cr, tag_layout)

            layout = PangoCairo.create_layout(cr)
            desc = Pango.FontDescription.new()
            desc.set_family(family)
            desc.set_size(int(pt * Pango.SCALE))
            layout.set_font_description(desc)
            layout.set_single_paragraph_mode(True)
            layout.set_ellipsize(Pango.EllipsizeMode.END)
            layout.set_width(int(text_width * Pango.SCALE))
            layout.set_text(sample, -1)

            _, logical = layout.get_pixel_extents()
            line_h = max(int(pt * 1.35), logical.height)

            cr.set_source_rgb(0.06, 0.09, 0.14)
            cr.move_to(left_col, y)
            PangoCairo.show_layout(cr, layout)

            y += line_h + 4.5
            if y < h - 4:
                cr.set_source_rgba(0.82, 0.87, 0.92, 0.55)
                cr.set_line_width(1.0)
                cr.move_to(10, math.floor(y - 2.0) + 0.5)
                cr.line_to(w - 10, math.floor(y - 2.0) + 0.5)
                cr.stroke()

    da.set_draw_func(_draw)
    return da


def _make_avatar_picture(path: Path, size: int) -> Gtk.Widget | None:
    pb = _load_square_cropped_pixbuf(path, size)
    if pb is None:
        return None
    try:
        pic = Gtk.Picture.new_for_paintable(Gdk.Texture.new_for_pixbuf(pb))
        pic.set_size_request(size, size)
        pic.set_can_shrink(True)
        return pic
    except Exception:
        return None


def _load_current_user_avatar_pixbuf(
    uinfo: dict[str, Any],
    avatars: list[dict[str, Any]] | None = None,
    size: int = 128,
) -> GdkPixbuf.Pixbuf | None:
    """Resolve and square-crop the active user's portrait (~/.face -> installed -> library)."""
    cands: list[Path] = []
    home_str = str(uinfo.get("home") or Path.home())
    cands.append(Path(home_str) / ".face")
    if uinfo.get("avatar_path") is not None:
        cands.append(Path(str(uinfo["avatar_path"])))
    cands.extend(
        [
            Path(__file__).resolve().parent.parent / "common" / "assets" / "user-avatar.png",
            Path.home() / ".local" / "share" / "aero7-apps" / "common" / "assets" / "user-avatar.png",
            Path.home()
            / ".local"
            / "share"
            / "gnome-shell"
            / "extensions"
            / "aero7-glass@aero7-theme"
            / "assets"
            / "user-avatar.png",
            Path.home() / ".local" / "share" / "aero7-avatars" / "aero7-daisy.png",
            Path("/usr/share/aero7-avatars/aero7-daisy.png"),
        ]
    )
    av_list = avatars if avatars is not None else discover_avatars()
    if av_list:
        for item in av_list:
            low_n = item["path"].name.lower()
            if "daisy" in low_n or "flower" in low_n or "user" in low_n:
                cands.append(item["path"])
        cands.append(av_list[0]["path"])

    for cand in cands:
        if _safe_is_file(cand):
            pb = _load_square_cropped_pixbuf(cand, size)
            if pb is not None:
                return pb
    return None


def _make_crystal_avatar_preview(
    pixbuf_holder: list[GdkPixbuf.Pixbuf | None],
    size: int = 78,
) -> Gtk.DrawingArea:
    """
    Render the authentic Windows 7 double-layer crystal glass portrait frame (`size x size`,
    default 78x78 for wizard or 68x68 with 56x56 portrait for User Accounts card) wrapping
    the live portrait image with cached _pixbuf_to_surface() conversion and crisp glass sheen.
    """
    da = Gtk.DrawingArea()
    da.set_content_width(size)
    da.set_content_height(size)
    da.set_valign(Gtk.Align.CENTER)

    surf_cache: dict[str, Any] = {"pb_id": None, "surf": None}
    pad = 6.0 if size <= 70 else 8.0

    def _rrect(cr: cairo.Context, x: float, y: float, w: float, h: float, r: float) -> None:
        cr.new_sub_path()
        cr.arc(x + w - r, y + r, r, -math.pi / 2, 0)
        cr.arc(x + w - r, y + h - r, r, 0, math.pi / 2)
        cr.arc(x + r, y + h - r, r, math.pi / 2, math.pi)
        cr.arc(x + r, y + r, r, math.pi, 3 * math.pi / 2)
        cr.close_path()

    def _draw(_a: Gtk.DrawingArea, cr: cairo.Context, w: int, h: int) -> None:
        # Outer subtle drop shadow
        _rrect(cr, 2.5, 3.5, w - 4.5, h - 4.5, 6.5)
        cr.set_source_rgba(0.06, 0.16, 0.30, 0.22)
        cr.fill()

        # Translucent crystal glass outer bezel
        _rrect(cr, 1.5, 1.5, w - 4.0, h - 4.0, 6.0)
        frame_grad = cairo.LinearGradient(0, 1.5, 0, h - 2.5)
        frame_grad.add_color_stop_rgba(0.0, 0.96, 0.99, 1.0, 0.98)
        frame_grad.add_color_stop_rgba(0.45, 0.80, 0.91, 0.99, 0.96)
        frame_grad.add_color_stop_rgba(0.55, 0.69, 0.84, 0.96, 0.96)
        frame_grad.add_color_stop_rgba(1.0, 0.86, 0.94, 1.0, 0.98)
        cr.set_source(frame_grad)
        cr.fill()

        # Portrait inset area (56x56 at size=68, 61x61 at size=78)
        ix, iy, isz = pad, pad, float(w) - 2.0 * pad - 1.0
        pb = pixbuf_holder[0]
        pb_id = id(pb) if pb is not None else None
        if pb_id != surf_cache["pb_id"]:
            surf_cache["pb_id"] = pb_id
            surf_cache["surf"] = _pixbuf_to_surface(pb) if pb is not None else None
        surf = surf_cache["surf"]

        cr.save()
        _rrect(cr, ix, iy, isz, isz, 2.5)
        cr.clip()
        if surf is not None:
            pw, ph = surf.get_width(), surf.get_height()
            if pw > 0 and ph > 0:
                cr.translate(ix, iy)
                cr.scale(isz / float(pw), isz / float(ph))
                cr.set_source_surface(surf, 0, 0)
                cr.paint()
        else:
            bg = cairo.LinearGradient(ix, iy, ix, iy + isz)
            bg.add_color_stop_rgb(0.0, 0.52, 0.76, 0.94)
            bg.add_color_stop_rgb(1.0, 0.20, 0.48, 0.78)
            cr.set_source(bg)
            cr.rectangle(ix, iy, isz, isz)
            cr.fill()
        cr.restore()

        # Crisp inner portrait border
        _rrect(cr, ix + 0.5, iy + 0.5, isz - 1.0, isz - 1.0, 2.0)
        cr.set_line_width(1.0)
        cr.set_source_rgba(0.24, 0.40, 0.58, 0.62)
        cr.stroke()

        # Restrained top glass reflection sheen (preserves vivid portrait clarity)
        cr.save()
        _rrect(cr, 2.0, 2.0, w - 5.0, h - 5.0, 5.5)
        cr.clip()
        sheen = cairo.LinearGradient(0, 2.0, 0, h * 0.36)
        sheen.add_color_stop_rgba(0.0, 1.0, 1.0, 1.0, 0.24)
        sheen.add_color_stop_rgba(1.0, 1.0, 1.0, 1.0, 0.0)
        cr.set_source(sheen)
        cr.rectangle(2.0, 2.0, w - 5.0, h * 0.34)
        cr.fill()
        cr.restore()

        # Crisp inner white bevel + outer crystal rim
        _rrect(cr, 2.5, 2.5, w - 6.0, h - 6.0, 5.0)
        cr.set_line_width(1.0)
        cr.set_source_rgba(1.0, 1.0, 1.0, 0.88)
        cr.stroke()

        _rrect(cr, 1.5, 1.5, w - 4.0, h - 4.0, 6.0)
        cr.set_line_width(1.0)
        cr.set_source_rgba(0.34, 0.52, 0.70, 0.86)
        cr.stroke()

    da.set_draw_func(_draw)
    return da


def _apply_aero_theme_settings(win: Any, theme: dict[str, Any]) -> None:
    """Apply glass color, opacity, blur radius, transparency, streak intensity & effects live."""
    gs = win.gsettings
    if gs is None:
        return
    prev_sync = win._syncing
    win._syncing = True
    try:
        tint = str(theme.get("glass_tint_color") or "#74B8FC")
        if _schema_has_key(gs, "glass-tint-color"):
            gs.set_string("glass-tint-color", tint)
        trans = bool(theme.get("enable_glass_transparency", True))
        if _schema_has_key(gs, "enable-glass-transparency"):
            gs.set_boolean("enable-glass-transparency", trans)
        if not trans and not _schema_has_key(gs, "enable-glass-transparency"):
            _write_transparency_enabled(gs, False)
        else:
            if _schema_has_key(gs, "glass-opacity"):
                gs.set_double("glass-opacity", _clamp_float(theme.get("glass_opacity"), 0.12, 0.85, 0.34))
            if _schema_has_key(gs, "blur-radius"):
                gs.set_int("blur-radius", _clamp_int(theme.get("blur_radius"), 0, 64, 10))
            if _schema_has_key(gs, "window-glass-opacity"):
                gs.set_double(
                    "window-glass-opacity",
                    _clamp_float(theme.get("window_glass_opacity"), 0.10, 0.75, 0.26),
                )
            if _schema_has_key(gs, "window-blur-radius"):
                gs.set_int("window-blur-radius", _clamp_int(theme.get("window_blur_radius"), 0, 48, 6))
        if "streak_intensity" in theme and _schema_has_key(gs, "streak-intensity"):
            gs.set_double(
                "streak-intensity",
                _clamp_float(theme.get("streak_intensity"), 0.0, 1.0, 0.30),
            )
        effects = theme.get("effects")
        if isinstance(effects, dict):
            for ek, ev in effects.items():
                if _schema_has_key(gs, ek):
                    gs.set_boolean(ek, bool(ev))
    except Exception:
        pass
    finally:
        win._syncing = prev_sync

    sync_personalization_from_gsettings(win)


def sync_personalization_from_gsettings(win: Any) -> None:
    """Synchronize Personalization Hub summaries & Window Color sub-page with live GSettings."""
    wc_sync = getattr(win, "_wc_sync_fn", None)
    if callable(wc_sync) and getattr(win, "current_page", "") == "window_color":
        try:
            wc_sync()
        except Exception:
            pass

    widgets = getattr(win, "_pers_widgets", None)
    if not widgets:
        return
    refresh_hub = widgets.get("refresh_hub_live")
    if callable(refresh_hub):
        try:
            refresh_hub()
        except Exception:
            pass


def _describe_desktop_background_summary(live: dict[str, Any], t_fn: Callable[..., str]) -> str:
    """Format the 1-line Desktop Background subtitle for the Personalization bottom bar."""
    if live.get("picture_options") == "none":
        return t_fn("pers.bottom.bg_solid")
    slide = live.get("slideshow") or {}
    if slide.get("enabled"):
        tid = str(slide.get("theme_id") or "")
        for bt in BUILTIN_AERO_THEMES:
            if bt["id"] == tid:
                return t_fn("pers.bottom.bg_slideshow_fmt", name=t_fn(bt["name_key"]))
        sel = slide.get("selected_wallpapers") or []
        if len(sel) >= 2:
            return t_fn("pers.bottom.bg_multi_fmt", n=len(sel))
        wps = discover_wallpapers(slide.get("folders") or [], limit=60)
        return t_fn("pers.bottom.bg_multi_fmt", n=max(2, len(wps)))

    cur_p = _uri_to_local_path(live.get("picture_uri", ""))
    if cur_p is not None:
        low = str(cur_p).lower()
        if "aero7-desktop" in low or "windows7" in low:
            return t_fn("pers.bottom.bg_default")
        for bt in BUILTIN_AERO_THEMES:
            if f"/{bt['id']}/" in low.replace("\\", "/"):
                return t_fn(bt["name_key"])
        return cur_p.stem
    return t_fn("pers.bottom.bg_default")

AERO_THEMES = BUILTIN_AERO_THEMES
