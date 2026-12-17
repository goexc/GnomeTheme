#!/usr/bin/env python3
"""
Pure-Python backend helpers for Aero7 Desktop Gadgets (org.aero7.Gadgets).

Zero GTK/Cairo dependencies so configuration persistence, XDG autostart desktop
file management, image directory scanning, and slide show playback ordering can
be imported and unit-tested cleanly in headless environments.
"""

from __future__ import annotations

import json
import os
import random
import re
import shutil
import xml.etree.ElementTree as ET
from collections.abc import Sequence
from pathlib import Path
from typing import Any

GADGET_ORDER: tuple[str, ...] = (
    "clock",
    "cpumeter",
    "calendar",
    "notes",
    "slideshow",
    "weather",
    "feeds",
)

GADGET_ALIASES: dict[str, str] = {
    "clock": "clock",
    "time": "clock",
    "cpu": "cpumeter",
    "cpumeter": "cpumeter",
    "meter": "cpumeter",
    "calendar": "calendar",
    "cal": "calendar",
    "notes": "notes",
    "note": "notes",
    "sticky": "notes",
    "stickynote": "notes",
    "stickynotes": "notes",
    "slideshow": "slideshow",
    "slide": "slideshow",
    "slides": "slideshow",
    "photo": "slideshow",
    "photos": "slideshow",
    "picture": "slideshow",
    "pictures": "slideshow",
    "weather": "weather",
    "forecast": "weather",
    "feeds": "feeds",
    "feed": "feeds",
    "rss": "feeds",
    "headlines": "feeds",
    "news": "feeds",
}

CLOCK_FACE_COUNT = 4
CPU_STYLE_COUNT = 3
SLIDESHOW_INTERVALS: tuple[int, ...] = (5, 15, 30, 60)
DEFAULT_SLIDESHOW_INTERVAL = 15

SLIDESHOW_IMAGE_EXTENSIONS: frozenset[str] = frozenset(
    {
        ".png",
        ".jpg",
        ".jpeg",
        ".webp",
        ".gif",
        ".bmp",
        ".tif",
        ".tiff",
        ".svg",
    }
)

DEFAULT_GADGET_POSITIONS: dict[str, dict[str, int]] = {
    "clock": {"x": 36, "y": 36},
    "cpumeter": {"x": 36, "y": 212},
    "calendar": {"x": 36, "y": 370},
    "notes": {"x": 224, "y": 36},
    "slideshow": {"x": 224, "y": 260},
    "weather": {"x": 224, "y": 424},
    "feeds": {"x": 420, "y": 36},
}

GADGETS_CONFIG_PATH = Path.home() / ".config" / "aero7-gadgets.json"
STICKY_NOTES_PATH = Path.home() / ".config" / "aero7-sticky-notes.json"
AUTOSTART_DESKTOP_PATH = Path.home() / ".config" / "autostart" / "aero7-gadgets-restore.desktop"

_NAT_SPLIT_RE = re.compile(r"(\d+)")


# ---------------------------------------------------------------------------
# Atomic File & JSON Helpers
# ---------------------------------------------------------------------------


def load_json_safe(path: Path, default: Any) -> Any:
    try:
        if path.is_file():
            with path.open("r", encoding="utf-8") as fh:
                return json.load(fh)
    except Exception:
        pass
    return default


def save_json_atomic(path: Path, data: Any) -> bool:
    tmp = path.with_suffix(path.suffix + ".tmp")
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        with tmp.open("w", encoding="utf-8", newline="\n") as fh:
            json.dump(data, fh, ensure_ascii=False, indent=2)
            fh.write("\n")
        os.replace(tmp, path)
        return True
    except Exception:
        try:
            if tmp.exists():
                tmp.unlink()
        except Exception:
            pass
        return False


def write_text_atomic(path: Path, content: str) -> bool:
    tmp = path.with_suffix(path.suffix + ".tmp")
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        normalized = content.replace("\r\n", "\n").replace("\r", "\n")
        with tmp.open("w", encoding="utf-8", newline="\n") as fh:
            fh.write(normalized)
        os.replace(tmp, path)
        return True
    except Exception:
        try:
            if tmp.exists():
                tmp.unlink()
        except Exception:
            pass
        return False


# ---------------------------------------------------------------------------
# XDG Autostart Desktop Entry Management (~/.config/autostart/)
# ---------------------------------------------------------------------------


def default_gadgets_bin_path(home: Path | None = None) -> str:
    if home is None:
        found = shutil.which("aero7-gadgets")
        if found:
            return Path(found).as_posix()
    base = home if home is not None else Path.home()
    return (base / ".local" / "bin" / "aero7-gadgets").as_posix()


def render_autostart_desktop(exec_bin: str | Path | None = None) -> str:
    """Build the XDG autostart desktop entry restoring active Aero7 gadgets on GNOME login."""
    if exec_bin is None:
        bin_str = default_gadgets_bin_path()
    elif isinstance(exec_bin, Path):
        bin_str = exec_bin.as_posix()
    else:
        bin_str = str(exec_bin).strip() or default_gadgets_bin_path()

    exec_cmd = f'"{bin_str}" --restore' if " " in bin_str else f"{bin_str} --restore"
    lines = [
        "[Desktop Entry]",
        "Type=Application",
        "Version=1.0",
        "Name=Aero7 Desktop Gadgets Restore",
        "Name[zh_CN]=Aero7 桌面小工具开机恢复",
        "Name[zh_TW]=Aero7 桌面小工具開機還原",
        "Name[ja]=Aero7 デスクトップ ガジェット自動復元",
        "Name[ko]=Aero7 바탕 화면 가젯 자동 복원",
        "Comment=Restore active Aero7 Desktop Gadgets automatically at GNOME login",
        "Comment[zh_CN]=在 GNOME 登录时自动恢复上次开启的 Aero7 桌面小工具",
        "Comment[zh_TW]=在 GNOME 登入時自動還原上次開啟的 Aero7 桌面小工具",
        "Comment[ja]=GNOME ログイン時にアクティブな Aero7 デスクトップ ガジェットを自動復元します",
        "Comment[ko]=GNOME 로그인 시 활성 Aero7 바탕 화면 가젯을 자동으로 복원합니다",
        f"Exec={exec_cmd}",
        "Icon=aero7-gadgets",
        "Terminal=false",
        "OnlyShowIn=GNOME;",
        "X-GNOME-Autostart-enabled=true",
        "X-GNOME-Autostart-Delay=2",
        "NoDisplay=true",
    ]
    return "\n".join(lines) + "\n"


def is_autostart_enabled(path: Path = AUTOSTART_DESKTOP_PATH) -> bool:
    """Accurately read whether the GNOME autostart desktop entry exists and is enabled."""
    try:
        if not path.is_file():
            return False
        text = path.read_text(encoding="utf-8", errors="replace")
    except OSError:
        return False

    in_entry = False
    has_exec = False
    for raw_line in text.splitlines():
        line = raw_line.strip()
        if not line or line.startswith("#"):
            continue
        if line.startswith("[") and line.endswith("]"):
            in_entry = line == "[Desktop Entry]"
            continue
        if not in_entry or "=" not in line:
            continue
        key, val = line.split("=", 1)
        key = key.strip()
        val_l = val.strip().lower()
        if key == "Hidden" and val_l == "true":
            return False
        if key == "X-GNOME-Autostart-enabled" and val_l == "false":
            return False
        if key == "Exec" and val.strip():
            has_exec = True
    return has_exec


def set_autostart_enabled(
    enabled: bool,
    path: Path = AUTOSTART_DESKTOP_PATH,
    exec_bin: str | Path | None = None,
) -> bool:
    """Atomically write or remove ~/.config/autostart/aero7-gadgets-restore.desktop."""
    if enabled:
        return write_text_atomic(path, render_autostart_desktop(exec_bin=exec_bin))
    try:
        if path.exists() or path.is_symlink():
            path.unlink()
        return True
    except OSError:
        return False


# ---------------------------------------------------------------------------
# Configuration Persistence (~/.config/aero7-gadgets.json)
# ---------------------------------------------------------------------------


def default_pictures_dir(home: Path | None = None) -> str:
    base = home if home is not None else Path.home()
    return str(base / "Pictures")


def normalize_slideshow_interval(value: Any) -> int:
    try:
        sec = int(value)
    except Exception:
        return DEFAULT_SLIDESHOW_INTERVAL
    if sec in SLIDESHOW_INTERVALS:
        return sec
    return min(SLIDESHOW_INTERVALS, key=lambda candidate: abs(candidate - sec))


def resolve_slideshow_dir(raw_folder: str | Path | None, home: Path | None = None) -> Path:
    text = str(raw_folder or "").strip()
    if not text:
        return (home if home is not None else Path.home()) / "Pictures"
    expanded = os.path.expandvars(text)
    if expanded == "~" or expanded.startswith("~/") or expanded.startswith("~\\"):
        base = home if home is not None else Path.home()
        rel = expanded[2:] if len(expanded) > 2 else ""
        return base / rel if rel else base
    return Path(expanded).expanduser()


def _sanitize_pos_entry(entry: Any) -> dict[str, int] | None:
    if isinstance(entry, dict):
        x_val = entry.get("x")
        y_val = entry.get("y")
    elif isinstance(entry, (list, tuple)) and len(entry) >= 2:
        x_val, y_val = entry[0], entry[1]
    else:
        return None
    try:
        xi = int(round(float(x_val)))
        yi = int(round(float(y_val)))
    except Exception:
        return None
    xi = max(-10000, min(10000, xi))
    yi = max(-10000, min(10000, yi))
    return {"x": xi, "y": yi}


class GadgetsConfig:
    """Persistent configuration manager for ~/.config/aero7-gadgets.json."""

    def __init__(self, path: Path = GADGETS_CONFIG_PATH, home: Path | None = None) -> None:
        self.path = path
        self._home = home
        self.active_gadgets: list[str] = []
        self.clock_face: int = 0
        self.cpu_style: int = 0
        self.calendar_expanded: bool = False
        self.slideshow_folder: str = default_pictures_dir(home)
        self.slideshow_interval: int = DEFAULT_SLIDESHOW_INTERVAL
        self.slideshow_shuffle: bool = False
        self.positions: dict[str, dict[str, int]] = {}
        self.load()

    def load(self) -> None:
        raw = load_json_safe(self.path, {})
        if not isinstance(raw, dict):
            return

        act = raw.get("active_gadgets")
        if isinstance(act, list):
            clean: list[str] = []
            for item in act:
                k = GADGET_ALIASES.get(str(item).strip().lower())
                if k and k not in clean:
                    clean.append(k)
            self.active_gadgets = clean

        try:
            self.clock_face = int(raw.get("clock_face", 0)) % CLOCK_FACE_COUNT
        except Exception:
            self.clock_face = 0

        try:
            self.cpu_style = int(raw.get("cpu_style", 0)) % CPU_STYLE_COUNT
        except Exception:
            self.cpu_style = 0

        self.calendar_expanded = bool(raw.get("calendar_expanded", False))

        # Slide Show settings (supports nested "slideshow" dict and flat fallback keys)
        slide_raw = raw.get("slideshow")
        if not isinstance(slide_raw, dict):
            slide_raw = {}
        folder_raw = (
            slide_raw.get("folder")
            or slide_raw.get("dir")
            or raw.get("slideshow_folder")
            or raw.get("slideshow_dir")
        )
        folder_str = str(folder_raw).strip() if folder_raw is not None else ""
        self.slideshow_folder = folder_str or default_pictures_dir(self._home)

        interval_raw = slide_raw.get("interval", raw.get("slideshow_interval", DEFAULT_SLIDESHOW_INTERVAL))
        self.slideshow_interval = normalize_slideshow_interval(interval_raw)

        shuffle_raw = slide_raw.get("shuffle", raw.get("slideshow_shuffle", False))
        self.slideshow_shuffle = bool(shuffle_raw)

        # Saved per-gadget window coordinates
        positions: dict[str, dict[str, int]] = {}
        pos_raw = raw.get("positions")
        if isinstance(pos_raw, dict):
            for key, entry in pos_raw.items():
                key_str = str(key).strip()
                if not key_str:
                    continue
                sanitized = _sanitize_pos_entry(entry)
                if sanitized is not None:
                    positions[key_str] = sanitized
        # Backward-compatible fallback if slideshow coordinates were nested inside "slideshow"
        if "slideshow" not in positions and ("x" in slide_raw and "y" in slide_raw):
            sanitized = _sanitize_pos_entry(slide_raw)
            if sanitized is not None:
                positions["slideshow"] = sanitized
        self.positions = positions

    def get_position(self, instance_key: str) -> tuple[int, int]:
        entry = self.positions.get(instance_key)
        if entry is not None:
            return (entry["x"], entry["y"])
        base_kind = instance_key.split(":", 1)[0]
        default_entry = DEFAULT_GADGET_POSITIONS.get(base_kind, {"x": 36, "y": 36})
        return (default_entry["x"], default_entry["y"])

    def set_position(self, instance_key: str, x: int, y: int) -> None:
        sanitized = _sanitize_pos_entry({"x": x, "y": y})
        if sanitized is not None:
            self.positions[instance_key] = sanitized

    def ensure_position(self, instance_key: str) -> tuple[int, int]:
        if instance_key not in self.positions:
            x, y = self.get_position(instance_key)
            self.positions[instance_key] = {"x": x, "y": y}
        entry = self.positions[instance_key]
        return (entry["x"], entry["y"])

    def to_dict(self) -> dict[str, Any]:
        return {
            "active_gadgets": list(self.active_gadgets),
            "clock_face": self.clock_face,
            "cpu_style": self.cpu_style,
            "calendar_expanded": self.calendar_expanded,
            "slideshow": {
                "folder": self.slideshow_folder,
                "interval": self.slideshow_interval,
                "shuffle": self.slideshow_shuffle,
            },
            "positions": {k: {"x": v["x"], "y": v["y"]} for k, v in self.positions.items()},
        }

    def save(self) -> bool:
        return save_json_atomic(self.path, self.to_dict())


# ---------------------------------------------------------------------------
# Image Folder Scanner & Slide Show Deck State Machine
# ---------------------------------------------------------------------------


def natural_sort_key(path: Path) -> list[tuple[int, Any]]:
    parts = _NAT_SPLIT_RE.split(path.name.lower())
    out: list[tuple[int, Any]] = []
    for part in parts:
        if not part:
            continue
        if part.isdigit():
            out.append((0, int(part)))
        else:
            out.append((1, part))
    out.append((1, str(path).lower()))
    return out


def _scan_single_dir(directory: Path, max_images: int) -> list[Path]:
    found: list[Path] = []
    try:
        with os.scandir(directory) as it:
            for entry in it:
                if entry.name.startswith("."):
                    continue
                try:
                    if not entry.is_file(follow_symlinks=True):
                        continue
                except OSError:
                    continue
                p = Path(entry.path)
                if p.suffix.lower() in SLIDESHOW_IMAGE_EXTENSIONS:
                    found.append(p)
                    if len(found) >= max_images:
                        break
    except OSError:
        return []
    found.sort(key=natural_sort_key)
    return found


def scan_image_folder(
    folder: str | Path | None,
    *,
    home: Path | None = None,
    max_images: int = 2000,
    shallow_subdir_fallback: bool = True,
) -> list[Path]:
    """
    Scan a directory for supported image files sorted in natural order.
    Never raises on missing directories or permission errors.

    If the top-level folder has no direct images and `shallow_subdir_fallback`
    is True, scans immediate non-hidden subdirectories (e.g. ~/Pictures/Screenshots).
    """
    target = resolve_slideshow_dir(folder, home=home)
    try:
        if not target.is_dir():
            return []
    except OSError:
        return []

    direct = _scan_single_dir(target, max_images)
    if direct or not shallow_subdir_fallback:
        return direct

    nested: list[Path] = []
    try:
        subdirs: list[Path] = []
        with os.scandir(target) as it:
            for entry in it:
                if entry.name.startswith("."):
                    continue
                try:
                    if entry.is_dir(follow_symlinks=False):
                        subdirs.append(Path(entry.path))
                except OSError:
                    continue
        subdirs.sort(key=natural_sort_key)
        for sub in subdirs:
            remaining = max_images - len(nested)
            if remaining <= 0:
                break
            nested.extend(_scan_single_dir(sub, remaining))
    except OSError:
        return []
    nested.sort(key=natural_sort_key)
    return nested[:max_images]


class SlideShowDeck:
    """Deterministic sequential / shuffle playback queue for SlideShowGadget."""

    def __init__(
        self,
        images: list[Path] | None = None,
        *,
        shuffle: bool = False,
        rng: random.Random | None = None,
    ) -> None:
        self._rng = rng if rng is not None else random.Random()
        self.shuffle = bool(shuffle)
        self.images: list[Path] = []
        self._order: list[int] = []
        self._cursor: int = -1
        if images:
            self.set_images(images)

    def _build_order(self, count: int, *, first_idx: int | None = None, avoid_first_idx: int | None = None) -> list[int]:
        if count <= 0:
            return []
        indices = list(range(count))
        if not self.shuffle:
            return indices
        if first_idx is not None and 0 <= first_idx < count:
            rest = [i for i in indices if i != first_idx]
            self._rng.shuffle(rest)
            return [first_idx] + rest
        self._rng.shuffle(indices)
        if avoid_first_idx is not None and count > 1 and indices[0] == avoid_first_idx:
            swap_pos = self._rng.randrange(1, count)
            indices[0], indices[swap_pos] = indices[swap_pos], indices[0]
        return indices

    def set_images(self, images: list[Path], *, preserve_current: Path | None = None) -> None:
        prev = preserve_current if preserve_current is not None else self.current()
        self.images = list(images)
        n = len(self.images)
        if n == 0:
            self._order = []
            self._cursor = -1
            return

        keep_idx: int | None = None
        if prev is not None:
            try:
                keep_idx = self.images.index(prev)
            except ValueError:
                keep_idx = None

        if self.shuffle:
            self._order = self._build_order(n, first_idx=keep_idx)
            self._cursor = 0
        else:
            self._order = list(range(n))
            self._cursor = keep_idx if keep_idx is not None else 0

    def set_shuffle(self, enabled: bool) -> None:
        enabled = bool(enabled)
        if enabled == self.shuffle:
            return
        cur_path = self.current()
        self.shuffle = enabled
        n = len(self.images)
        if n == 0:
            self._order = []
            self._cursor = -1
            return
        cur_idx: int | None = None
        if cur_path is not None:
            try:
                cur_idx = self.images.index(cur_path)
            except ValueError:
                cur_idx = None
        if self.shuffle:
            self._order = self._build_order(n, first_idx=cur_idx)
            self._cursor = 0
        else:
            self._order = list(range(n))
            self._cursor = cur_idx if cur_idx is not None else 0

    def count(self) -> int:
        return len(self.images)

    def current_position(self) -> int:
        if not self._order or self._cursor < 0:
            return 0
        return self._cursor + 1

    def current(self) -> Path | None:
        if not self._order or self._cursor < 0 or self._cursor >= len(self._order):
            return None
        return self.images[self._order[self._cursor]]

    def next_image(self) -> Path | None:
        n = len(self._order)
        if n == 0:
            return None
        if n == 1:
            self._cursor = 0
            return self.images[self._order[0]]
        if self._cursor + 1 < n:
            self._cursor += 1
        else:
            last_idx = self._order[self._cursor] if 0 <= self._cursor < n else None
            if self.shuffle:
                self._order = self._build_order(n, avoid_first_idx=last_idx)
            self._cursor = 0
        return self.images[self._order[self._cursor]]

    def prev_image(self) -> Path | None:
        n = len(self._order)
        if n == 0:
            return None
        if n == 1:
            self._cursor = 0
            return self.images[self._order[0]]
        self._cursor = (self._cursor - 1) % n
        return self.images[self._order[self._cursor]]


# ---------------------------------------------------------------------------
# Pure-Python CLI Argument Parser (--launch-gadget / --gadget / --gallery ...)
# ---------------------------------------------------------------------------


def parse_gadgets_cli_args(argv: list[str]) -> dict[str, Any]:
    """Parse CLI arguments for aero7-gadgets without requiring GTK."""
    open_gallery = False
    open_showcase = False
    restore = False
    close_all = False
    requested_gadgets: list[str] = []

    def _collect_tokens(raw_val: str) -> None:
        for tok in raw_val.split(","):
            tok = tok.strip().lower()
            if tok:
                requested_gadgets.append(tok)

    i = 0
    while i < len(argv):
        arg = argv[i]
        if arg in ("--gallery", "-g"):
            open_gallery = True
        elif arg in ("--showcase", "-s"):
            open_showcase = True
        elif arg == "--restore":
            restore = True
        elif arg == "--close-all":
            close_all = True
        elif arg.startswith("--launch-gadget="):
            _collect_tokens(arg.split("=", 1)[1])
        elif arg == "--launch-gadget" and i + 1 < len(argv):
            i += 1
            _collect_tokens(argv[i])
        elif arg.startswith("--gadget="):
            _collect_tokens(arg.split("=", 1)[1])
        elif arg == "--gadget" and i + 1 < len(argv):
            i += 1
            _collect_tokens(argv[i])
        i += 1

    return {
        "open_gallery": open_gallery,
        "open_showcase": open_showcase,
        "restore": restore,
        "close_all": close_all,
        "requested_gadgets": requested_gadgets,
    }


# ---------------------------------------------------------------------------
# Magnetic Screen-Edge & Sibling-Gadget Snap Math (Pure Win7 Sidebar Snap)
# ---------------------------------------------------------------------------


def snap_gadget_position(
    x: int,
    y: int,
    w: int,
    h: int,
    work_rect: tuple[int, int, int, int],
    siblings: Sequence[tuple[int, int, int, int]] = (),
    threshold: int = 14,
) -> tuple[int, int]:
    """
    Compute Windows 7 sidebar-style magnetic snapping for a dragged gadget `(x, y, w, h)`
    against both screen work-area edges `work_rect=(wx, wy, ww, wh)` and sibling gadgets
    `siblings=[(sx, sy, sw, sh), ...]` within `threshold` logical pixels.
    """
    nx = int(round(x))
    ny = int(round(y))
    gw = max(1, int(round(w)))
    gh = max(1, int(round(h)))
    wx, wy, ww, wh = (int(v) for v in work_rect)
    thr = max(0, int(threshold))

    best_dx: int | None = None
    best_dy: int | None = None

    def _offer_x(target_x: int) -> None:
        nonlocal best_dx
        delta = target_x - nx
        if abs(delta) <= thr and (best_dx is None or abs(delta) < abs(best_dx)):
            best_dx = delta

    def _offer_y(target_y: int) -> None:
        nonlocal best_dy
        delta = target_y - ny
        if abs(delta) <= thr and (best_dy is None or abs(delta) < abs(best_dy)):
            best_dy = delta

    # 1. Screen work-area edges
    if ww > 0 and wh > 0:
        _offer_x(wx)
        _offer_x(wx + ww - gw)
        _offer_y(wy)
        _offer_y(wy + wh - gh)

    # 2. Sibling gadget edges & alignments
    for sx, sy, sw, sh in siblings:
        sxi, syi, swi, shi = int(sx), int(sy), max(1, int(sw)), max(1, int(sh))
        vert_near = not (ny + gh + thr < syi or syi + shi + thr < ny)
        horiz_near = not (nx + gw + thr < sxi or sxi + swi + thr < nx)
        if vert_near:
            _offer_x(sxi + swi)       # snap left edge to sibling right edge
            _offer_x(sxi - gw)        # snap right edge to sibling left edge
            _offer_x(sxi)             # align left edges
            _offer_x(sxi + swi - gw)  # align right edges
        if horiz_near:
            _offer_y(syi + shi)       # snap top edge to sibling bottom edge
            _offer_y(syi - gh)        # snap bottom edge to sibling top edge
            _offer_y(syi)             # align top edges
            _offer_y(syi + shi - gh)  # align bottom edges

    if best_dx is not None:
        nx += best_dx
    if best_dy is not None:
        ny += best_dy

    if ww >= gw:
        nx = max(wx, min(wx + ww - gw, nx))
    if wh >= gh:
        ny = max(wy, min(wy + wh - gh, ny))
    return (nx, ny)


# ---------------------------------------------------------------------------
# Weather & Feed Headlines Pure Offline-Safe Helpers (Zero Pip Dependencies)
# ---------------------------------------------------------------------------

DEFAULT_WEATHER_PRESETS: tuple[dict[str, Any], ...] = (
    {
        "city": "Redmond, WA",
        "temp_c": 21,
        "high_c": 24,
        "low_c": 14,
        "humidity": 52,
        "condition": "partly_cloudy",
        "days": [
            {"label": "Today", "high_c": 24, "low_c": 14, "condition": "partly_cloudy"},
            {"label": "Tue", "high_c": 26, "low_c": 15, "condition": "sunny"},
            {"label": "Wed", "high_c": 19, "low_c": 12, "condition": "rain"},
        ],
    },
    {
        "city": "Beijing",
        "temp_c": 24,
        "high_c": 27,
        "low_c": 16,
        "humidity": 44,
        "condition": "sunny",
        "days": [
            {"label": "Today", "high_c": 27, "low_c": 16, "condition": "sunny"},
            {"label": "Tue", "high_c": 25, "low_c": 15, "condition": "partly_cloudy"},
            {"label": "Wed", "high_c": 22, "low_c": 13, "condition": "cloudy"},
        ],
    },
    {
        "city": "Tokyo",
        "temp_c": 19,
        "high_c": 22,
        "low_c": 14,
        "humidity": 65,
        "condition": "rain",
        "days": [
            {"label": "Today", "high_c": 22, "low_c": 14, "condition": "rain"},
            {"label": "Tue", "high_c": 23, "low_c": 15, "condition": "partly_cloudy"},
            {"label": "Wed", "high_c": 25, "low_c": 16, "condition": "sunny"},
        ],
    },
)

DEFAULT_WEATHER_FORECAST: dict[str, Any] = dict(DEFAULT_WEATHER_PRESETS[0])


def format_weather_temp(temp_c: float, unit: str = "C") -> str:
    """Format Celsius temperature in `°C` or `°F`."""
    if str(unit).upper() == "F":
        val = int(round((float(temp_c) * 9.0 / 5.0) + 32.0))
        return f"{val}°F"
    return f"{int(round(float(temp_c)))}°C"


DEFAULT_FEED_HEADLINES: tuple[dict[str, str], ...] = (
    {
        "title": "Aero7 Glass Desktop Suite Ready",
        "link": "",
        "published": "Today",
        "source": "Aero7 Feeds",
    },
    {
        "title": "AlmaLinux 10.3 Wayland Session Active",
        "link": "",
        "published": "Today",
        "source": "System Feed",
    },
    {
        "title": "Add RSS or Atom XML feed files to ~/.config/aero7-feeds.xml",
        "link": "",
        "published": "Tip",
        "source": "Feed Headlines",
    },
)

_HTML_TAG_RE = re.compile(r"<[^>]+>")


def _clean_xml_text(raw: str | None) -> str:
    if not raw:
        return ""
    stripped = _HTML_TAG_RE.sub("", raw)
    return " ".join(stripped.split()).strip()


def _local_tag(tag: str) -> str:
    if "}" in tag:
        return tag.rsplit("}", 1)[1].lower()
    return tag.lower()


def parse_rss_feed_xml(xml_text: str, *, max_items: int = 8) -> list[dict[str, str]]:
    """
    Parse RSS 2.0 (`<rss><channel><item>`) or Atom (`<feed><entry>`) XML using Python stdlib
    `xml.etree.ElementTree`. Never raises on malformed XML; returns a clean list of dicts
    with keys `title`, `link`, `published`, `source`.
    """
    if not xml_text or not xml_text.strip():
        return []
    try:
        root = ET.fromstring(xml_text.strip())
    except ET.ParseError:
        return []

    cap = max(1, int(max_items))
    items: list[dict[str, str]] = []
    root_name = _local_tag(root.tag)

    if root_name == "feed":
        feed_title = ""
        for child in root:
            if _local_tag(child.tag) == "title":
                feed_title = _clean_xml_text(child.text)
                break
        for child in root:
            if _local_tag(child.tag) != "entry":
                continue
            title = ""
            link = ""
            published = ""
            for sub in child:
                st = _local_tag(sub.tag)
                if st == "title" and not title:
                    title = _clean_xml_text(sub.text)
                elif st == "link" and not link:
                    link = (sub.attrib.get("href") or _clean_xml_text(sub.text)).strip()
                elif st in ("updated", "published") and not published:
                    published = _clean_xml_text(sub.text)
            if title:
                items.append(
                    {
                        "title": title,
                        "link": link,
                        "published": published,
                        "source": feed_title or "Atom Feed",
                    }
                )
                if len(items) >= cap:
                    break
        return items

    # RSS 2.0 / RDF channel items
    channel = None
    for child in root:
        if _local_tag(child.tag) == "channel":
            channel = child
            break
    container = channel if channel is not None else root
    channel_title = ""
    for child in container:
        if _local_tag(child.tag) == "title":
            channel_title = _clean_xml_text(child.text)
            break
    for child in container:
        if _local_tag(child.tag) != "item":
            continue
        title = ""
        link = ""
        published = ""
        for sub in child:
            st = _local_tag(sub.tag)
            if st == "title" and not title:
                title = _clean_xml_text(sub.text)
            elif st == "link" and not link:
                link = _clean_xml_text(sub.text)
            elif st in ("pubdate", "date") and not published:
                published = _clean_xml_text(sub.text)
        if title:
            items.append(
                {
                    "title": title,
                    "link": link,
                    "published": published,
                    "source": channel_title or "RSS Feed",
                }
            )
            if len(items) >= cap:
                break
    return items


