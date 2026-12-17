#!/usr/bin/env python3
"""
Aero7 Explorer - 1:1 Native GTK4 Windows 7 Ultimate File Explorer for AlmaLinux 10

Architecture:
  - Native GTK 4.16 + PyGObject + Gio (zero third-party pip dependencies)
  - Inherits shared Aero7AppWindow (custom extended-header titlebar + opaque client)
    with canonical priority-812 explorer.css and priority-815 live dynamic glass sync
  - Authentic Win7 regions: Fused Aqua Back/Forward Orbs + History Chevron,
    Crystal Breadcrumb Address Bar + Side-by-Side Instant Search Box,
    Ice-Blue Gloss Dynamic Command Bar + Vertical View-Mode Slider,
    Collapsible Color-Icon Tree Navigation Pane, Multi-View File Canvas with
    Cairo Rubber-Band Marquee Selection + Drag-and-Drop + Computer Drive Capacity Bars,
    Toggleable 16KB-Capped Live Preview Pane, and Ice-Blue Gloss Bottom Details Pane.
  - Modularized across explorer_menus.py, explorer_preview.py, and explorer_views.py.
"""

from __future__ import annotations

import collections
import dataclasses
import datetime
import importlib
import json
import os
import re
import shutil
import stat
import sys
import tempfile
import threading
import time
import urllib.parse
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from typing import Any, Callable, Sequence

try:
    import cairo
except Exception:
    cairo = None  # type: ignore[assignment]

import gi

gi.require_version("Gtk", "4.0")
gi.require_version("Gdk", "4.0")
gi.require_version("Gio", "2.0")
gi.require_version("GdkPixbuf", "2.0")

from gi.repository import Gdk, Gio, GLib, Gtk, Pango  # noqa: E402


def _bootstrap_common_path() -> None:
    here = Path(__file__).resolve().parent
    candidates = (
        here.parent / "apps" / "common",
        Path.home() / ".local" / "share" / "aero7-apps" / "common",
        Path("/usr/share/aero7-glass-suite/apps/common"),
        here,
    )
    for cand in reversed(candidates):
        if cand.is_dir():
            s = str(cand)
            if s not in sys.path:
                sys.path.insert(0, s)


_bootstrap_common_path()

import archive_helper as arch  # noqa: E402
import fs_backend as fs  # noqa: E402
from folder_options_dialog import (  # noqa: E402
    Aero7FolderOptionsDialog,
    FolderOptionsState,
    default_folder_options,
)
from i18n import I18n, load_aero7_gsettings  # noqa: E402
from progress_dialog import (  # noqa: E402
    Aero7ProgressDialog,
    OperationResult,
    copy_move_worker,
    delete_worker,
)
from properties_dialog import Aero7PropertiesDialog  # noqa: E402
from thumbnailer import AsyncThumbnailer  # noqa: E402

from aero7_nav_bar import Win7NavBar  # noqa: E402
from aero7_window import (  # noqa: E402
    Aero7AppWindow,
    Aero7DialogWindow,
    Win32MenuPopover,
    ensure_aero7_css,
    load_app_css,
    make_color_icon as _shared_make_color_icon,
    show_aero7_confirm_dialog,
    show_aero7_info_dialog,
    show_aero7_prompt_dialog,
)

try:
    from aero7_file_dialog import select_folder_dialog  # noqa: E402
except Exception:
    select_folder_dialog = None  # type: ignore[assignment]

# Load sibling Explorer submodules dynamically via importlib (keeps local path
# resolution uniform across src/, dist/, user, and system RPM layouts).
_menus = importlib.import_module("explorer_menus")
_preview = importlib.import_module("explorer_preview")
_views = importlib.import_module("explorer_views")
_grouping = importlib.import_module("explorer_grouping")
_search_idx_mod = importlib.import_module("search_index")
_open_with = importlib.import_module("open_with_dialog")
show_open_with_dialog = _open_with.show_open_with_dialog


APP_ID = "org.aero7.Explorer"
VIEW_MODES = [
    ("extra_large", 256, "view.extra_large"),
    ("large", 96, "view.large"),
    ("medium", 48, "view.medium"),
    ("small", 16, "view.small"),
    ("list", 16, "view.list"),
    ("details", 16, "view.details"),
    ("tiles", 48, "view.tiles"),
    ("content", 32, "view.content"),
]

VIEW_MODE_ICONS: dict[str, str] = {
    "extra_large": "aero7-view-extra-large",
    "large": "aero7-view-large",
    "medium": "aero7-view-medium",
    "small": "aero7-view-small",
    "list": "aero7-view-small",
    "details": "aero7-view-details",
    "tiles": "aero7-view-tiles",
    "content": "aero7-view-tiles",
}

# Shared in-app Cut/Copy clipboard state
_CLIPBOARD_URIS: list[str] = []
_CLIPBOARD_IS_CUT: bool = False

# ---------------------------------------------------------------------------
# Preferences Persistence (Atomic JSON: ~/.config/aero7-explorer/prefs.json)
# ---------------------------------------------------------------------------

EXPLORER_PREFS_VERSION = 1
VALID_VIEW_MODES: tuple[str, ...] = tuple(m[0] for m in VIEW_MODES)
VALID_SORT_COLS: tuple[str, ...] = ("name", "mtime", "type", "size")
VALID_VISIBLE_COLS: tuple[str, ...] = ("name", "mtime", "type", "size", "perms")
TRASH_VISIBLE_COLS: tuple[str, ...] = ("name", "orig_loc", "del_date", "size", "type")
VALID_GROUP_BY: tuple[str, ...] = ("none", "name", "date", "mtime", "type", "size")
DEFAULT_COL_WIDTHS: dict[str, int] = {
    "name": 210,
    "orig_loc": 200,
    "del_date": 138,
    "mtime": 128,
    "type": 118,
    "size": 80,
    "perms": 78,
}


def _clamp_int(val: Any, lo: int, hi: int, default: int) -> int:
    if isinstance(val, bool) or not isinstance(val, (int, float)):
        return default
    return max(lo, min(hi, int(round(val))))


def _as_bool(val: Any, default: bool) -> bool:
    return val if isinstance(val, bool) else default


@dataclasses.dataclass
class ExplorerPrefs:
    """Persisted user preferences for Aero7 Explorer."""

    view_mode: str = "large"
    show_hidden: bool = False
    hide_extensions: bool = False
    show_nav_pane: bool = True
    show_preview_pane: bool = False
    show_details_pane: bool = True
    show_status_bar: bool = False
    show_menu_bar: bool = False
    window_width: int = 1160
    window_height: int = 740
    details_column_widths: dict[str, int] = dataclasses.field(
        default_factory=lambda: dict(DEFAULT_COL_WIDTHS)
    )
    sort_col: str = "name"
    sort_asc: bool = True
    single_click_open: bool = False
    show_file_icon_on_thumb: bool = True
    open_in_new_window: bool = False
    visible_cols: list[str] = dataclasses.field(
        default_factory=lambda: ["name", "mtime", "type", "size"]
    )
    group_by: str = "none"
    collapsed_groups: list[str] = dataclasses.field(default_factory=list)
    folder_type_views: dict[str, dict[str, Any]] = dataclasses.field(default_factory=dict)
    search_filenames_only: bool = True
    search_include_subfolders: bool = True
    search_partial_matches: bool = True
    search_use_natural_language: bool = False
    search_include_system_dirs: bool = False
    search_include_compressed: bool = False

    def to_dict(self) -> dict[str, Any]:
        clean_widths: dict[str, int] = dict(DEFAULT_COL_WIDTHS)
        for k, v in (self.details_column_widths or {}).items():
            if k in DEFAULT_COL_WIDTHS:
                clean_widths[k] = _clamp_int(v, 64, 620, DEFAULT_COL_WIDTHS[k])
        clean_cols = [c for c in (self.visible_cols or []) if c in VALID_VISIBLE_COLS]
        if "name" not in clean_cols:
            clean_cols.insert(0, "name")
        clean_ftv: dict[str, dict[str, Any]] = {}
        for fkind, fcfg in (self.folder_type_views or {}).items():
            if fkind not in ("folder", "pictures", "music", "videos", "documents") or not isinstance(fcfg, dict):
                continue
            fvm = fcfg.get("view_mode", "large")
            fsc = fcfg.get("sort_col", "name")
            fgb = fcfg.get("group_by", "none")
            clean_ftv[fkind] = {
                "view_mode": fvm if fvm in VALID_VIEW_MODES else "large",
                "sort_col": fsc if fsc in VALID_SORT_COLS else "name",
                "sort_asc": bool(fcfg.get("sort_asc", True)),
                "group_by": fgb if fgb in VALID_GROUP_BY else "none",
            }
        return {
            "version": EXPLORER_PREFS_VERSION,
            "view_mode": self.view_mode if self.view_mode in VALID_VIEW_MODES else "large",
            "show_hidden": bool(self.show_hidden),
            "hide_extensions": bool(self.hide_extensions),
            "show_nav_pane": bool(self.show_nav_pane),
            "show_preview_pane": bool(self.show_preview_pane),
            "show_details_pane": bool(self.show_details_pane),
            "show_status_bar": bool(self.show_status_bar),
            "show_menu_bar": bool(self.show_menu_bar),
            "window_width": _clamp_int(self.window_width, 780, 4096, 1160),
            "window_height": _clamp_int(self.window_height, 500, 2560, 740),
            "details_column_widths": clean_widths,
            "sort_col": self.sort_col if self.sort_col in VALID_SORT_COLS else "name",
            "sort_asc": bool(self.sort_asc),
            "single_click_open": bool(self.single_click_open),
            "show_file_icon_on_thumb": bool(self.show_file_icon_on_thumb),
            "open_in_new_window": bool(self.open_in_new_window),
            "visible_cols": clean_cols,
            "group_by": self.group_by if self.group_by in VALID_GROUP_BY else "none",
            "collapsed_groups": sorted({str(g) for g in (self.collapsed_groups or []) if isinstance(g, str) and g})[:256],
            "folder_type_views": clean_ftv,
            "search_filenames_only": bool(self.search_filenames_only),
            "search_include_subfolders": bool(self.search_include_subfolders),
            "search_partial_matches": bool(self.search_partial_matches),
            "search_use_natural_language": bool(self.search_use_natural_language),
            "search_include_system_dirs": bool(self.search_include_system_dirs),
            "search_include_compressed": bool(self.search_include_compressed),
        }

    @classmethod
    def from_dict(cls, data: Any) -> "ExplorerPrefs":
        if not isinstance(data, dict):
            return cls()
        vm = data.get("view_mode", "large")
        if not isinstance(vm, str) or vm not in VALID_VIEW_MODES:
            vm = "large"
        sc = data.get("sort_col", "name")
        if not isinstance(sc, str) or sc not in VALID_SORT_COLS:
            sc = "name"
        gb = data.get("group_by", "none")
        if not isinstance(gb, str) or gb not in VALID_GROUP_BY:
            gb = "none"
        raw_widths = data.get("details_column_widths")
        widths = dict(DEFAULT_COL_WIDTHS)
        if isinstance(raw_widths, dict):
            for k, v in raw_widths.items():
                if k in DEFAULT_COL_WIDTHS:
                    widths[k] = _clamp_int(v, 64, 620, DEFAULT_COL_WIDTHS[k])
        raw_cols = data.get("visible_cols")
        if isinstance(raw_cols, list):
            vcols = [c for c in raw_cols if isinstance(c, str) and c in VALID_VISIBLE_COLS]
            if "name" not in vcols:
                vcols.insert(0, "name")
        else:
            vcols = ["name", "mtime", "type", "size"]
        raw_cg = data.get("collapsed_groups")
        cg: list[str] = (
            sorted({str(g) for g in raw_cg if isinstance(g, str) and g})[:256]
            if isinstance(raw_cg, list)
            else []
        )
        raw_ftv = data.get("folder_type_views")
        ftv: dict[str, dict[str, Any]] = {}
        if isinstance(raw_ftv, dict):
            for fkind, fcfg in raw_ftv.items():
                if fkind not in ("folder", "pictures", "music", "videos", "documents") or not isinstance(fcfg, dict):
                    continue
                fvm = fcfg.get("view_mode", "large")
                fsc = fcfg.get("sort_col", "name")
                fgb = fcfg.get("group_by", "none")
                ftv[fkind] = {
                    "view_mode": fvm if isinstance(fvm, str) and fvm in VALID_VIEW_MODES else "large",
                    "sort_col": fsc if isinstance(fsc, str) and fsc in VALID_SORT_COLS else "name",
                    "sort_asc": _as_bool(fcfg.get("sort_asc"), True),
                    "group_by": fgb if isinstance(fgb, str) and fgb in VALID_GROUP_BY else "none",
                }
        return cls(
            view_mode=vm,
            show_hidden=_as_bool(data.get("show_hidden"), False),
            hide_extensions=_as_bool(data.get("hide_extensions"), False),
            show_nav_pane=_as_bool(data.get("show_nav_pane"), True),
            show_preview_pane=_as_bool(data.get("show_preview_pane"), False),
            show_details_pane=_as_bool(data.get("show_details_pane"), True),
            show_status_bar=_as_bool(data.get("show_status_bar"), False),
            show_menu_bar=_as_bool(data.get("show_menu_bar"), False),
            window_width=_clamp_int(data.get("window_width"), 780, 4096, 1160),
            window_height=_clamp_int(data.get("window_height"), 500, 2560, 740),
            details_column_widths=widths,
            sort_col=sc,
            sort_asc=_as_bool(data.get("sort_asc"), True),
            single_click_open=_as_bool(data.get("single_click_open"), False),
            show_file_icon_on_thumb=_as_bool(data.get("show_file_icon_on_thumb"), True),
            open_in_new_window=_as_bool(data.get("open_in_new_window"), False),
            visible_cols=vcols,
            group_by=gb,
            collapsed_groups=cg,
            folder_type_views=ftv,
            search_filenames_only=_as_bool(data.get("search_filenames_only"), True),
            search_include_subfolders=_as_bool(data.get("search_include_subfolders"), True),
            search_partial_matches=_as_bool(data.get("search_partial_matches"), True),
            search_use_natural_language=_as_bool(data.get("search_use_natural_language"), False),
            search_include_system_dirs=_as_bool(data.get("search_include_system_dirs"), False),
            search_include_compressed=_as_bool(data.get("search_include_compressed"), False),
        )


def default_explorer_prefs_path() -> Path:
    xdg = os.environ.get("XDG_CONFIG_HOME", "").strip()
    base = Path(xdg) if xdg else (Path.home() / ".config")
    return base / "aero7-explorer" / "prefs.json"


def load_explorer_prefs(path: Path | None = None) -> ExplorerPrefs:
    target = path or default_explorer_prefs_path()
    try:
        raw = target.read_text(encoding="utf-8")
        if not raw.strip():
            return ExplorerPrefs()
        return ExplorerPrefs.from_dict(json.loads(raw))
    except Exception:
        return ExplorerPrefs()


def save_explorer_prefs(prefs: ExplorerPrefs, path: Path | None = None) -> bool:
    """Atomically write Explorer preferences JSON via temp file + fsync + os.replace."""
    target = path or default_explorer_prefs_path()
    tmp_path: Path | None = None
    try:
        target.parent.mkdir(parents=True, exist_ok=True)
        payload = json.dumps(prefs.to_dict(), indent=2, ensure_ascii=False, sort_keys=True) + "\n"
        fd, tmp_name = tempfile.mkstemp(
            prefix=".prefs.",
            suffix=".tmp",
            dir=str(target.parent),
            text=True,
        )
        tmp_path = Path(tmp_name)
        with os.fdopen(fd, "w", encoding="utf-8", newline="\n") as fh:
            fh.write(payload)
            fh.flush()
            try:
                os.fsync(fh.fileno())
            except OSError:
                pass
        os.replace(tmp_path, target)
        tmp_path = None
        return True
    except Exception:
        if tmp_path is not None:
            try:
                tmp_path.unlink(missing_ok=True)
            except OSError:
                pass
        return False


def step_view_mode(current_mode: str, delta: int) -> str:
    """Step through Win7 VIEW_MODES on Ctrl+MouseWheel (delta<0 zooms larger, delta>0 zooms smaller)."""
    order = list(VALID_VIEW_MODES)
    idx = order.index(current_mode) if current_mode in order else 1
    step = -1 if delta < 0 else (1 if delta > 0 else 0)
    nxt = max(0, min(len(order) - 1, idx + step))
    return order[nxt]


# ---------------------------------------------------------------------------
# File Operations Undo / Redo Stack (Rename / Move / New Folder / Trash)
# ---------------------------------------------------------------------------

@dataclasses.dataclass(frozen=True)
class UndoRecord:
    """Immutable journal entry representing one reversible Explorer filesystem action."""

    kind: str  # "rename" | "move" | "copy" | "new_folder" | "trash"
    pairs: tuple[tuple[str, str], ...]
    label: str = ""


class FileUndoStack:
    """
    Bounded undo/redo stack tracking rename, move, new folder, and trash operations.

    Uses pure Python stdlib filesystem calls for rename/move/new_folder and pluggable
    `trash_fn` / `restore_trash_fn` hooks for Recycle Bin integration.
    """

    def __init__(
        self,
        *,
        max_depth: int = 50,
        trash_fn: Callable[[Path], bool] | None = None,
        restore_trash_fn: Callable[[str], bool] | None = None,
    ) -> None:
        self._max_depth = max(1, int(max_depth))
        self._undo: list[UndoRecord] = []
        self._redo: list[UndoRecord] = []
        self._trash_fn = trash_fn
        self._restore_trash_fn = restore_trash_fn

    @property
    def can_undo(self) -> bool:
        return bool(self._undo)

    @property
    def can_redo(self) -> bool:
        return bool(self._redo)

    def peek_undo(self) -> UndoRecord | None:
        return self._undo[-1] if self._undo else None

    def peek_redo(self) -> UndoRecord | None:
        return self._redo[-1] if self._redo else None

    def clear(self) -> None:
        self._undo.clear()
        self._redo.clear()

    def push(self, record: UndoRecord) -> None:
        if not record.pairs:
            return
        self._undo.append(record)
        if len(self._undo) > self._max_depth:
            del self._undo[:-self._max_depth]
        self._redo.clear()

    def record_rename(self, old_path: str | Path, new_path: str | Path) -> None:
        op, np = str(old_path), str(new_path)
        if op and np and op != np:
            self.push(UndoRecord(kind="rename", pairs=((op, np),), label=Path(np).name))

    def record_move(self, moves: Sequence[tuple[str | Path, str | Path]]) -> None:
        clean = tuple((str(s), str(d)) for s, d in moves if s and d and str(s) != str(d))
        if clean:
            self.push(UndoRecord(kind="move", pairs=clean, label=Path(clean[0][1]).name))

    def record_copy(self, copies: Sequence[tuple[str | Path, str | Path]]) -> None:
        clean = tuple((str(s), str(d)) for s, d in copies if s and d and str(s) != str(d))
        if clean:
            self.push(UndoRecord(kind="copy", pairs=clean, label=Path(clean[0][1]).name))

    def record_new_folder(self, created_path: str | Path) -> None:
        cp = str(created_path)
        if cp:
            self.push(UndoRecord(kind="new_folder", pairs=(("", cp),), label=Path(cp).name))

    def record_trash(self, orig_paths: Sequence[str | Path]) -> None:
        clean = tuple((str(p), "") for p in orig_paths if p)
        if clean:
            self.push(UndoRecord(kind="trash", pairs=clean, label=Path(clean[0][0]).name))

    def undo(self) -> tuple[bool, str]:
        if not self._undo:
            return False, ""
        rec = self._undo.pop()
        try:
            if rec.kind == "rename":
                old_p, new_p = Path(rec.pairs[0][0]), Path(rec.pairs[0][1])
                if not new_p.exists() and not new_p.is_symlink():
                    return False, f"Not found: {new_p.name}"
                if old_p.exists() or old_p.is_symlink():
                    return False, f"Already exists: {old_p.name}"
                os.rename(new_p, old_p)
            elif rec.kind == "move":
                moved_back = 0
                for src_s, dst_s in reversed(rec.pairs):
                    src_p, dst_p = Path(src_s), Path(dst_s)
                    if not dst_p.exists() and not dst_p.is_symlink():
                        continue
                    if src_p.exists() or src_p.is_symlink():
                        return False, f"Already exists: {src_p.name}"
                    src_p.parent.mkdir(parents=True, exist_ok=True)
                    shutil.move(str(dst_p), str(src_p))
                    moved_back += 1
                if moved_back == 0:
                    return False, "Moved items no longer exist"
            elif rec.kind == "copy":
                removed = 0
                for src_s, dst_s in reversed(rec.pairs):
                    src_p, dst_p = Path(src_s), Path(dst_s)
                    if str(src_p) == str(dst_p):
                        continue
                    if not dst_p.exists() and not dst_p.is_symlink():
                        continue
                    if self._trash_fn is not None and self._trash_fn(dst_p):
                        removed += 1
                    elif dst_p.is_symlink() or dst_p.is_file():
                        dst_p.unlink()
                        removed += 1
                    elif dst_p.is_dir():
                        shutil.rmtree(dst_p)
                        removed += 1
                if removed == 0:
                    return False, "Copied items no longer exist"
            elif rec.kind == "new_folder":
                folder_p = Path(rec.pairs[0][1])
                if not folder_p.exists():
                    return False, f"Not found: {folder_p.name}"
                if not folder_p.is_dir():
                    return False, f"Not a directory: {folder_p.name}"
                try:
                    folder_p.rmdir()
                except OSError:
                    if self._trash_fn is not None and self._trash_fn(folder_p):
                        pass
                    else:
                        return False, f"Folder is not empty: {folder_p.name}"
            elif rec.kind == "trash":
                if self._restore_trash_fn is None:
                    return False, "Trash restore handler unavailable"
                restored = 0
                for orig_s, _u in reversed(rec.pairs):
                    if self._restore_trash_fn(orig_s):
                        restored += 1
                if restored == 0:
                    return False, "Could not restore trashed items"
            else:
                return False, f"Unsupported undo kind: {rec.kind}"
        except Exception as exc:
            return False, str(exc)

        self._redo.append(rec)
        return True, ""

    def redo(self) -> tuple[bool, str]:
        if not self._redo:
            return False, ""
        rec = self._redo.pop()
        try:
            if rec.kind == "rename":
                old_p, new_p = Path(rec.pairs[0][0]), Path(rec.pairs[0][1])
                if not old_p.exists() and not old_p.is_symlink():
                    return False, f"Not found: {old_p.name}"
                if new_p.exists() or new_p.is_symlink():
                    return False, f"Already exists: {new_p.name}"
                os.rename(old_p, new_p)
            elif rec.kind == "move":
                moved_fwd = 0
                for src_s, dst_s in rec.pairs:
                    src_p, dst_p = Path(src_s), Path(dst_s)
                    if not src_p.exists() and not src_p.is_symlink():
                        continue
                    if dst_p.exists() or dst_p.is_symlink():
                        return False, f"Already exists: {dst_p.name}"
                    dst_p.parent.mkdir(parents=True, exist_ok=True)
                    shutil.move(str(src_p), str(dst_p))
                    moved_fwd += 1
                if moved_fwd == 0:
                    return False, "Source items no longer exist"
            elif rec.kind == "copy":
                copied = 0
                for src_s, dst_s in rec.pairs:
                    src_p, dst_p = Path(src_s), Path(dst_s)
                    if not src_p.exists() and not src_p.is_symlink():
                        continue
                    if dst_p.exists() or dst_p.is_symlink():
                        return False, f"Already exists: {dst_p.name}"
                    dst_p.parent.mkdir(parents=True, exist_ok=True)
                    if src_p.is_dir() and not src_p.is_symlink():
                        shutil.copytree(src_p, dst_p, symlinks=True)
                    else:
                        shutil.copy2(src_p, dst_p, follow_symlinks=False)
                    copied += 1
                if copied == 0:
                    return False, "Source items no longer exist"
            elif rec.kind == "new_folder":
                folder_p = Path(rec.pairs[0][1])
                if folder_p.exists():
                    return False, f"Already exists: {folder_p.name}"
                folder_p.mkdir(parents=False, exist_ok=False)
            elif rec.kind == "trash":
                if self._trash_fn is None:
                    return False, "Trash handler unavailable"
                trashed = 0
                for orig_s, _u in rec.pairs:
                    p = Path(orig_s)
                    if (p.exists() or p.is_symlink()) and self._trash_fn(p):
                        trashed += 1
                if trashed == 0:
                    return False, "Could not recycle items"
            else:
                return False, f"Unsupported redo kind: {rec.kind}"
        except Exception as exc:
            return False, str(exc)

        self._undo.append(rec)
        return True, ""


# ---------------------------------------------------------------------------
# Win7 Search Query Parser (ext:, kind:, size:) & Async Recursive Scanner
# ---------------------------------------------------------------------------

_SIZE_UNIT_MULT: dict[str, int] = {
    "": 1,
    "b": 1,
    "k": 1024,
    "kb": 1024,
    "m": 1024 ** 2,
    "mb": 1024 ** 2,
    "g": 1024 ** 3,
    "gb": 1024 ** 3,
    "t": 1024 ** 4,
    "tb": 1024 ** 4,
}

_SIZE_PRESETS: dict[str, tuple[int | None, int | None, bool, bool]] = {
    "empty": (0, 0, True, True),
    "tiny": (1, 10 * 1024, True, True),
    "small": (10 * 1024, 100 * 1024, False, True),
    "medium": (100 * 1024, 1024 * 1024, False, True),
    "large": (1024 * 1024, 16 * 1024 * 1024, False, True),
    "huge": (16 * 1024 * 1024, 128 * 1024 * 1024, False, True),
    "gigantic": (128 * 1024 * 1024, None, False, True),
}

_KIND_ALIASES: dict[str, str] = {
    "folder": "folder",
    "folders": "folder",
    "dir": "folder",
    "directory": "folder",
    "picture": "image",
    "pictures": "image",
    "photo": "image",
    "photos": "image",
    "image": "image",
    "images": "image",
    "music": "audio",
    "audio": "audio",
    "song": "audio",
    "songs": "audio",
    "video": "video",
    "videos": "video",
    "movie": "video",
    "movies": "video",
    "document": "document",
    "documents": "document",
    "doc": "document",
    "docs": "document",
    "text": "document",
    "archive": "archive",
    "archives": "archive",
    "zip": "archive",
    "compressed": "archive",
    "script": "script",
    "scripts": "script",
    "program": "script",
    "programs": "script",
    "executable": "script",
}

_SIZE_NUM_RE = re.compile(r"^(\d+(?:\.\d+)?)\s*(b|kb|k|mb|m|gb|g|tb|t)?$", re.IGNORECASE)
_QUERY_TOKEN_RE = re.compile(r'([a-zA-Z]+:"[^"]*")|"([^"]*)"|(\S+)')
_SEARCH_SKIP_ROOT_DIRS = frozenset({"/proc", "/sys", "/dev", "/run"})
_ISO_DATE_RE = re.compile(r"^(\d{4})-(\d{1,2})-(\d{1,2})$")


@dataclasses.dataclass(frozen=True)
class DateFilter:
    min_ts: float | None = None
    max_ts: float | None = None

    def matches(self, mtime: float) -> bool:
        if mtime <= 0:
            return False
        if self.min_ts is not None and mtime < self.min_ts:
            return False
        if self.max_ts is not None and mtime > self.max_ts:
            return False
        return True


def _parse_iso_day_bounds(raw: str) -> tuple[float, float] | None:
    m = _ISO_DATE_RE.match(raw.strip())
    if not m:
        return None
    try:
        y, mo, d = int(m.group(1)), int(m.group(2)), int(m.group(3))
        start = datetime.datetime(y, mo, d, 0, 0, 0).timestamp()
        end = datetime.datetime(y, mo, d, 23, 59, 59, 999999).timestamp()
        return start, end
    except ValueError:
        return None


def _parse_date_token(val: str, *, now: datetime.datetime | None = None) -> DateFilter | None:
    low = (val or "").strip().lower().replace(" ", "")
    if not low:
        return None
    cur = now if now is not None else datetime.datetime.now()
    today_start = datetime.datetime(cur.year, cur.month, cur.day, 0, 0, 0)
    today_end = datetime.datetime(cur.year, cur.month, cur.day, 23, 59, 59, 999999)

    if low == "today":
        return DateFilter(min_ts=today_start.timestamp(), max_ts=today_end.timestamp())
    if low == "yesterday":
        y0 = today_start - datetime.timedelta(days=1)
        y1 = today_end - datetime.timedelta(days=1)
        return DateFilter(min_ts=y0.timestamp(), max_ts=y1.timestamp())
    if low in ("thisweek", "week"):
        w0 = today_start - datetime.timedelta(days=cur.weekday())
        return DateFilter(min_ts=w0.timestamp(), max_ts=today_end.timestamp())
    if low == "lastweek":
        this_mon = today_start - datetime.timedelta(days=cur.weekday())
        prev_mon = this_mon - datetime.timedelta(days=7)
        prev_sun = this_mon - datetime.timedelta(microseconds=1)
        return DateFilter(min_ts=prev_mon.timestamp(), max_ts=prev_sun.timestamp())
    if low in ("thismonth", "month"):
        m0 = datetime.datetime(cur.year, cur.month, 1, 0, 0, 0)
        return DateFilter(min_ts=m0.timestamp(), max_ts=today_end.timestamp())
    if low in ("thisyear", "year"):
        y0 = datetime.datetime(cur.year, 1, 1, 0, 0, 0)
        return DateFilter(min_ts=y0.timestamp(), max_ts=today_end.timestamp())
    if ".." in low:
        lhs, rhs = low.split("..", 1)
        lo_b = _parse_iso_day_bounds(lhs) if lhs.strip() else None
        hi_b = _parse_iso_day_bounds(rhs) if rhs.strip() else None
        if lo_b is not None or hi_b is not None:
            return DateFilter(
                min_ts=lo_b[0] if lo_b is not None else None,
                max_ts=hi_b[1] if hi_b is not None else None,
            )
        return None
    for op in (">=", "<=", ">", "<", "="):
        if low.startswith(op):
            bounds = _parse_iso_day_bounds(low[len(op) :])
            if bounds is None:
                return None
            if op == ">=":
                return DateFilter(min_ts=bounds[0])
            if op == ">":
                return DateFilter(min_ts=bounds[1] + 0.001)
            if op == "<=":
                return DateFilter(max_ts=bounds[1])
            if op == "<":
                return DateFilter(max_ts=bounds[0] - 0.001)
            return DateFilter(min_ts=bounds[0], max_ts=bounds[1])
    bounds = _parse_iso_day_bounds(low)
    if bounds is not None:
        return DateFilter(min_ts=bounds[0], max_ts=bounds[1])
    return None


@dataclasses.dataclass(frozen=True)
class SizeFilter:
    min_bytes: int | None = None
    max_bytes: int | None = None
    min_inclusive: bool = True
    max_inclusive: bool = True

    def matches(self, size_bytes: int) -> bool:
        if self.min_bytes is not None:
            if self.min_inclusive:
                if size_bytes < self.min_bytes:
                    return False
            elif size_bytes <= self.min_bytes:
                return False
        if self.max_bytes is not None:
            if self.max_inclusive:
                if size_bytes > self.max_bytes:
                    return False
            elif size_bytes >= self.max_bytes:
                return False
        return True


@dataclasses.dataclass(frozen=True)
class SearchQuery:
    raw: str = ""
    text_terms: tuple[str, ...] = ()
    extensions: frozenset[str] = frozenset()
    kinds: frozenset[str] = frozenset()
    size_filters: tuple[SizeFilter, ...] = ()
    date_filters: tuple[DateFilter, ...] = ()
    content_terms: tuple[str, ...] = ()

    @property
    def is_empty(self) -> bool:
        return not (
            self.text_terms
            or self.extensions
            or self.kinds
            or self.size_filters
            or self.date_filters
            or self.content_terms
        )

    @property
    def has_filters(self) -> bool:
        return bool(
            self.extensions
            or self.kinds
            or self.size_filters
            or self.date_filters
            or self.content_terms
        )


def _parse_size_scalar(expr: str) -> int | None:
    m = _SIZE_NUM_RE.match(expr.strip())
    if not m:
        return None
    val = float(m.group(1))
    unit = (m.group(2) or "").lower()
    mult = _SIZE_UNIT_MULT.get(unit, 1)
    return int(round(val * mult))


def _parse_size_token(val: str) -> SizeFilter | None:
    low = val.strip().lower()
    if not low:
        return None
    if low in _SIZE_PRESETS:
        lo, hi, lo_inc, hi_inc = _SIZE_PRESETS[low]
        return SizeFilter(min_bytes=lo, max_bytes=hi, min_inclusive=lo_inc, max_inclusive=hi_inc)
    if ".." in low:
        left_s, right_s = low.split("..", 1)
        lo = _parse_size_scalar(left_s) if left_s.strip() else None
        hi = _parse_size_scalar(right_s) if right_s.strip() else None
        if lo is not None or hi is not None:
            return SizeFilter(min_bytes=lo, max_bytes=hi, min_inclusive=True, max_inclusive=True)
        return None
    for op in (">=", "<=", ">", "<", "="):
        if low.startswith(op):
            num = _parse_size_scalar(low[len(op) :])
            if num is None:
                return None
            if op == ">=":
                return SizeFilter(min_bytes=num, min_inclusive=True)
            if op == ">":
                return SizeFilter(min_bytes=num, min_inclusive=False)
            if op == "<=":
                return SizeFilter(max_bytes=num, max_inclusive=True)
            if op == "<":
                return SizeFilter(max_bytes=num, max_inclusive=False)
            return SizeFilter(min_bytes=num, max_bytes=num, min_inclusive=True, max_inclusive=True)
    exact = _parse_size_scalar(low)
    if exact is not None:
        return SizeFilter(min_bytes=exact, max_bytes=exact, min_inclusive=True, max_inclusive=True)
    return None


def parse_search_query(raw: str) -> SearchQuery:
    """
    Parse a Windows 7 Explorer search string supporting free-text terms, quoted
    phrases, and Win7 filter tokens: `ext:`, `kind:`, `size:`, `datemodified:`, and `content:`.
    """
    text_terms: list[str] = []
    exts: set[str] = set()
    kinds: set[str] = set()
    sizes: list[SizeFilter] = []
    dates: list[DateFilter] = []
    contents: list[str] = []

    for m in _QUERY_TOKEN_RE.finditer(raw or ""):
        kv_quoted, quoted, bare = m.group(1), m.group(2), m.group(3)
        if quoted is not None:
            q = quoted.strip().lower()
            if q:
                text_terms.append(q)
            continue
        tok = (kv_quoted if kv_quoted is not None else (bare or "")).strip()
        if not tok:
            continue
        low = tok.lower()
        if low.startswith("ext:"):
            rhs = low[4:].strip().strip('"')
            for part in rhs.split(","):
                cleaned = part.strip().lstrip("*").lstrip(".")
                if cleaned:
                    exts.add(cleaned)
        elif low.startswith("kind:"):
            rhs = low[5:].strip().strip('"')
            for part in rhs.split(","):
                mapped = _KIND_ALIASES.get(part.strip())
                if mapped:
                    kinds.add(mapped)
        elif low.startswith("size:"):
            sf = _parse_size_token(low[5:].strip().strip('"'))
            if sf is not None:
                sizes.append(sf)
        elif low.startswith(("datemodified:", "modified:")):
            rhs = low.split(":", 1)[1].strip().strip('"')
            df = _parse_date_token(rhs)
            if df is not None:
                dates.append(df)
        elif low.startswith("content:"):
            rhs = low[8:].strip().strip('"')
            if rhs:
                contents.append(rhs)
        else:
            text_terms.append(low)

    return SearchQuery(
        raw=raw or "",
        text_terms=tuple(text_terms),
        extensions=frozenset(exts),
        kinds=frozenset(kinds),
        size_filters=tuple(sizes),
        date_filters=tuple(dates),
        content_terms=tuple(contents),
    )


def _entry_kind(entry: Any) -> str:
    if bool(getattr(entry, "is_dir", False)):
        return "folder"
    tk = str(getattr(entry, "type_key", "") or "").lower()
    if tk == "type.image":
        return "image"
    if tk == "type.audio":
        return "audio"
    if tk == "type.video":
        return "video"
    if tk == "type.document":
        return "document"
    if tk == "type.archive":
        return "archive"
    if tk == "type.script":
        return "script"
    ct = str(getattr(entry, "content_type", "") or "").lower()
    if ct.startswith("image/"):
        return "image"
    if ct.startswith("audio/"):
        return "audio"
    if ct.startswith("video/"):
        return "video"
    name = str(getattr(entry, "name", "") or getattr(entry, "display_name", "") or "")
    ext = Path(name).suffix.lower()
    if ext in fs.IMAGE_EXTS:
        return "image"
    if ext in fs.AUDIO_EXTS:
        return "audio"
    if ext in fs.VIDEO_EXTS:
        return "video"
    if ext in fs.ARCHIVE_EXTS:
        return "archive"
    if ext in fs.SCRIPT_EXTS:
        return "script"
    if ext in fs.TEXT_EXTS or ext in {".pdf", ".doc", ".docx", ".odt", ".rtf", ".xls", ".xlsx", ".ppt", ".pptx"}:
        return "document"
    return "file"


def _file_matches_content_terms(path_str: str | None, content_terms: tuple[str, ...]) -> bool:
    """Case-insensitive substring search in the first 128 KiB of a local file."""
    if not content_terms:
        return True
    if not path_str:
        return False
    try:
        with open(path_str, "rb") as fh:
            raw = fh.read(131072)
    except OSError:
        return False
    if b"\x00" in raw[:2048]:
        return False
    text = raw.decode("utf-8", errors="ignore").lower()
    return all(term in text for term in content_terms)


def suggest_path_completions(
    raw_text: str,
    *,
    show_hidden: bool = False,
    limit: int = 12,
) -> list[str]:
    """Return Win7 Address Bar path autocomplete suggestions for local directories and virtual URIs."""
    s = (raw_text or "").strip()
    if not s:
        return []
    low = s.lower()
    virtuals = [
        "aero7://computer",
        "aero7://libraries",
        "aero7://network",
        "aero7://controlpanel",
        "trash:///",
        "control",
    ]
    if low.startswith(("aero7:", "trash:", "control")):
        return [v for v in virtuals if v.startswith(low)][:limit]

    expanded = os.path.expanduser(s)
    p = Path(expanded)
    if expanded.endswith(("/", os.sep)) and p.is_dir():
        parent = p
        prefix = ""
    else:
        parent = p.parent
        prefix = p.name.lower()
    if not parent.is_dir():
        return []

    hits: list[str] = []
    try:
        with os.scandir(parent) as it:
            for de in it:
                name = de.name
                if not show_hidden and name.startswith(".") and not prefix.startswith("."):
                    continue
                if prefix and not name.lower().startswith(prefix):
                    continue
                try:
                    if de.is_dir(follow_symlinks=True):
                        hits.append(str(Path(de.path)))
                except OSError:
                    continue
    except OSError:
        return []
    hits.sort(key=str.lower)
    return hits[:limit]


def matches_search_query(entry: Any, query: SearchQuery) -> bool:
    """Return True if a FileEntry (or duck-typed entry) matches all criteria in `query`."""
    if query.is_empty:
        return True
    name = str(getattr(entry, "display_name", "") or getattr(entry, "name", "") or "")
    name_low = name.lower()
    for term in query.text_terms:
        if term not in name_low:
            return False

    is_dir = bool(getattr(entry, "is_dir", False))
    if query.extensions:
        if is_dir:
            return False
        ext = Path(str(getattr(entry, "name", "") or name)).suffix.lower().lstrip(".")
        if ext not in query.extensions:
            return False

    if query.kinds:
        if _entry_kind(entry) not in query.kinds:
            return False

    if query.size_filters:
        if is_dir and "folder" not in query.kinds:
            return False
        sz = max(0, int(getattr(entry, "size", 0) or 0))
        for sf in query.size_filters:
            if not sf.matches(sz):
                return False

    if query.date_filters:
        mt = float(getattr(entry, "mtime", 0.0) or 0.0)
        for df in query.date_filters:
            if not df.matches(mt):
                return False

    if query.content_terms:
        if is_dir:
            return False
        if not _file_matches_content_terms(getattr(entry, "path", None), query.content_terms):
            return False

    return True


def _indexed_entry_to_file_entry(hit: Any, xdg: dict[str, Path]) -> fs.FileEntry:
    """Convert a SQLite `IndexedEntry` into a live `fs.FileEntry` for Explorer rendering."""
    p = Path(hit.path)
    is_dir = bool(hit.is_dir)
    name = str(hit.name)
    if is_dir:
        try:
            icon_name = fs.special_folder_icon(p, xdg)
        except Exception:
            icon_name = "folder"
        type_key = "type.folder"
        content_type = "inode/directory"
        size = 0
    else:
        try:
            icon_name, type_key = fs.classify_file_icon(name, False, p, xdg, "")
        except Exception:
            icon_name, type_key = "text-x-generic", "type.file"
        content_type = ""
        size = max(0, int(hit.size))
    try:
        uri = p.as_uri()
    except ValueError:
        uri = f"file://{hit.path}"
    return fs.FileEntry(
        name=name,
        display_name=name,
        uri=uri,
        path=str(hit.path),
        is_dir=is_dir,
        is_hidden=name.startswith("."),
        size=size,
        mtime=float(hit.mtime),
        content_type=content_type,
        icon_name=icon_name,
        type_key=type_key,
    )


def _merge_search_entries(
    primary: Sequence[fs.FileEntry],
    secondary: Sequence[fs.FileEntry],
    *,
    verify_primary_exists: bool = False,
    limit: int = 500,
) -> list[fs.FileEntry]:
    """Deduplicate and merge SQLite indexed hits with live recursive scan entries."""
    merged: list[fs.FileEntry] = []
    seen: set[str] = set()

    def _key(entry: fs.FileEntry) -> str:
        return os.path.normpath(entry.path) if entry.path else entry.uri

    for item in secondary:
        k = _key(item)
        if k not in seen:
            seen.add(k)
            merged.append(item)
            if len(merged) >= limit:
                return merged

    for item in primary:
        k = _key(item)
        if k in seen:
            continue
        if verify_primary_exists and item.path and not os.path.lexists(item.path):
            continue
        seen.add(k)
        merged.append(item)
        if len(merged) >= limit:
            return merged
    return merged


def _build_local_file_entry(de: os.DirEntry[str], xdg: dict[str, Path]) -> fs.FileEntry | None:
    try:
        st = de.stat(follow_symlinks=False)
    except OSError:
        return None
    is_dir = stat.S_ISDIR(st.st_mode)
    name = de.name
    p = Path(de.path)
    if is_dir:
        try:
            icon_name = fs.special_folder_icon(p, xdg)
        except Exception:
            icon_name = "folder"
        type_key = "type.folder"
        content_type = "inode/directory"
        size = 0
    else:
        try:
            icon_name, type_key = fs.classify_file_icon(name, False, p, xdg, "")
        except Exception:
            icon_name, type_key = "text-x-generic", "type.file"
        content_type = ""
        size = st.st_size
    try:
        uri = p.as_uri()
    except ValueError:
        uri = f"file://{de.path}"
    return fs.FileEntry(
        name=name,
        display_name=name,
        uri=uri,
        path=de.path,
        is_dir=is_dir,
        is_hidden=name.startswith("."),
        size=size,
        mtime=st.st_mtime,
        content_type=content_type,
        icon_name=icon_name,
        type_key=type_key,
    )


def scan_directory_recursive(
    root_dir: str | Path,
    query: SearchQuery,
    *,
    show_hidden: bool = False,
    xdg: dict[str, Path] | None = None,
    max_results: int = 500,
    max_visited: int = 25000,
    max_depth: int = 12,
    cancel_event: threading.Event | None = None,
    on_batch: Callable[[list[fs.FileEntry], int, bool], None] | None = None,
    batch_interval: float = 0.12,
) -> list[fs.FileEntry]:
    """
    BFS recursive subfolder search with result/visited/depth caps and cooperative
    cancellation. Streams incremental result batches via `on_batch(results, visited, done)`.
    """
    root_path = Path(root_dir)
    if not root_path.is_dir():
        if on_batch is not None:
            on_batch([], 0, True)
        return []

    xdg_dirs = xdg if xdg is not None else fs.get_xdg_dirs()
    results: list[fs.FileEntry] = []
    visited = 0
    last_emit = time.monotonic()
    queue: collections.deque[tuple[Path, int]] = collections.deque([(root_path, 0)])

    while queue:
        if cancel_event is not None and cancel_event.is_set():
            return results
        cur_dir, depth = queue.popleft()
        cur_str = str(cur_dir)
        if depth > 0 and cur_str in _SEARCH_SKIP_ROOT_DIRS:
            continue
        try:
            with os.scandir(cur_dir) as it:
                for de in it:
                    if cancel_event is not None and cancel_event.is_set():
                        return results
                    if not show_hidden and de.name.startswith("."):
                        continue
                    visited += 1
                    entry = _build_local_file_entry(de, xdg_dirs)
                    if entry is not None:
                        if matches_search_query(entry, query):
                            results.append(entry)
                            if len(results) >= max_results:
                                if on_batch is not None:
                                    on_batch(list(results), visited, True)
                                return results
                        if entry.is_dir and depth < max_depth:
                            try:
                                if not de.is_symlink():
                                    queue.append((Path(de.path), depth + 1))
                            except OSError:
                                pass
                    if visited >= max_visited:
                        if on_batch is not None:
                            on_batch(list(results), visited, True)
                        return results
                    if on_batch is not None:
                        now = time.monotonic()
                        if now - last_emit >= batch_interval:
                            last_emit = now
                            on_batch(list(results), visited, False)
        except OSError:
            continue

    if on_batch is not None and (cancel_event is None or not cancel_event.is_set()):
        on_batch(list(results), visited, True)
    return results


def make_color_icon(
    icon_name: str,
    pixel_size: int,
    css_class: str = "aero7-file-icon",
    fallback: str | None = None,
) -> Gtk.Image:
    return _shared_make_color_icon(icon_name, pixel_size, css_class=css_class, fallback=fallback)


def resolve_monitor_uris(
    uri: str,
    *,
    xdg: dict[str, Path] | None = None,
    config_path: Path | None = None,
) -> list[str]:
    """Return the deduplicated list of directory URIs to attach Gio.FileMonitor watches to."""
    if not uri:
        return []
    if fs.is_library_uri(uri):
        lib_id = fs.library_id_from_uri(uri)
        if not lib_id:
            return []
        lib = fs.get_library(lib_id, xdg=xdg, config_path=config_path)
        if lib is None:
            return []
        out: list[str] = []
        seen: set[str] = set()
        for loc in lib.locations:
            if not loc:
                continue
            p = Path(loc).expanduser()
            if not p.is_dir():
                continue
            try:
                loc_uri = p.resolve().as_uri()
            except OSError:
                try:
                    loc_uri = p.as_uri()
                except ValueError:
                    continue
            if loc_uri not in seen:
                seen.add(loc_uri)
                out.append(loc_uri)
        return out
    if uri.startswith(("file://", "trash:")):
        return [uri]
    return []


def extract_wizard_default_dest(
    archive_path: str | Path,
    current_dir: str | Path | None = None,
) -> Path:
    """Compute Win7 'Extract Compressed (Zipped) Folders' default destination path."""
    arc_p = Path(archive_path)
    base_dir = Path(current_dir) if current_dir else arc_p.parent
    return base_dir / arch.archive_extract_folder_name(arc_p)


def _path_to_file_uri(p: Path) -> str:
    try:
        return p.as_uri()
    except ValueError:
        raw = p.as_posix()
        if not raw.startswith("/"):
            raw = "/" + raw
        return "file://" + urllib.parse.quote(raw, safe="/:@-._~!$&'()*+,;=")


def resolve_select_target(raw_target: str) -> tuple[str | None, str | None]:
    """Resolve `--select <path|file://uri>` into `(parent_dir_uri, target_item_uri)`."""
    raw = (raw_target or "").strip()
    if not raw:
        return None, None
    if raw.startswith("file://"):
        parsed = urllib.parse.urlparse(raw)
        path_str = urllib.parse.unquote(parsed.path)
        if not path_str:
            return None, None
        if os.name == "nt" and len(path_str) >= 3 and path_str[0] == "/" and path_str[2] == ":":
            path_str = path_str[1:]
        p = Path(path_str)
    else:
        p = Path(raw).expanduser()
    try:
        resolved = p.resolve() if p.exists() else Path(os.path.abspath(str(p)))
    except OSError:
        resolved = Path(os.path.abspath(str(p)))
    # Preserve pure POSIX paths cleanly when running headless tests on non-POSIX hosts
    if os.name == "nt" and raw.startswith("/") and not raw.startswith("//"):
        from pathlib import PurePosixPath

        pp = PurePosixPath(raw)
        if pp.parent == pp:
            return "file://" + urllib.parse.quote(str(pp), safe="/"), None
        return (
            "file://" + urllib.parse.quote(str(pp.parent), safe="/"),
            "file://" + urllib.parse.quote(str(pp), safe="/"),
        )
    parent = resolved.parent
    if parent == resolved:
        return _path_to_file_uri(resolved), None
    return _path_to_file_uri(parent), _path_to_file_uri(resolved)


def parse_explorer_cli_args(argv: Sequence[str]) -> dict[str, Any]:
    """Parse Aero7 Explorer CLI flags including `--select <path>` and `--select=<path>`."""
    target_uri: str | None = None
    select_target: str | None = None
    view_mode: str | None = None
    show_preview: bool | None = None
    show_menu_bar = False
    show_status_bar = False

    idx = 0
    args = list(argv)
    while idx < len(args):
        arg = args[idx]
        if arg.startswith("--view="):
            view_mode = arg.split("=", 1)[1].strip()
        elif arg == "--view" and idx + 1 < len(args):
            view_mode = args[idx + 1].strip()
            idx += 1
        elif arg.startswith("--select="):
            select_target = arg.split("=", 1)[1].strip()
        elif arg == "--select" and idx + 1 < len(args):
            select_target = args[idx + 1].strip()
            idx += 1
        elif arg.startswith("--path="):
            target_uri = arg.split("=", 1)[1].strip()
        elif arg == "--path" and idx + 1 < len(args):
            target_uri = args[idx + 1].strip()
            idx += 1
        elif arg == "--preview":
            show_preview = True
        elif arg == "--menu-bar":
            show_menu_bar = True
        elif arg == "--status-bar":
            show_status_bar = True
        elif not arg.startswith("-"):
            target_uri = arg
        idx += 1

    select_uri: str | None = None
    if select_target:
        parent_uri, resolved_select_uri = resolve_select_target(select_target)
        if parent_uri:
            target_uri = parent_uri
            select_uri = resolved_select_uri

    if target_uri and target_uri.strip().lower().rstrip("/") in ("computer:", "computer:/", "computer://"):
        target_uri = fs.COMPUTER_URI

    return {
        "target_uri": target_uri,
        "select_uri": select_uri,
        "view_mode": view_mode,
        "show_preview": show_preview,
        "show_menu_bar": show_menu_bar,
        "show_status_bar": show_status_bar,
    }


class Aero7ExtractWizardDialog(Aero7DialogWindow):
    """Authentic Windows 7 'Extract Compressed (Zipped) Folders' destination wizard."""

    def __init__(
        self,
        parent: Gtk.Window,
        archive_path: str | Path,
        i18n: I18n,
        *,
        default_dest: str | Path | None = None,
        on_extract: Callable[[Path, bool], None] | None = None,
    ) -> None:
        self.archive_path = Path(archive_path)
        self.i18n = i18n
        self._on_extract = on_extract
        dest_init = Path(default_dest) if default_dest is not None else extract_wizard_default_dest(self.archive_path)
        t = i18n.t

        super().__init__(
            parent,
            title=t("extract.wizard_title"),
            icon_name="application-x-archive",
            width=520,
            height=248,
            modal=True,
            resizable=False,
            white_client=False,
        )

        body = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=12)
        body.set_margin_start(16)
        body.set_margin_end(16)
        body.set_margin_top(14)
        body.set_margin_bottom(10)
        body.set_vexpand(True)

        hdr_row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=12)
        hdr_row.set_valign(Gtk.Align.CENTER)
        hdr_row.append(make_color_icon("application-x-archive", 32, "aero7-dialog-icon"))

        hdr_text = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=3)
        heading_lbl = Gtk.Label(label=t("extract.wizard_heading"), xalign=0.0)
        heading_lbl.add_css_class("aero7-dialog-heading")
        hdr_text.append(heading_lbl)

        sub_lbl = Gtk.Label(label=t("extract.wizard_sub"), xalign=0.0)
        sub_lbl.add_css_class("aero7-dialog-message")
        hdr_text.append(sub_lbl)
        hdr_row.append(hdr_text)
        body.append(hdr_row)

        path_row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
        self.dest_entry = Gtk.Entry()
        self.dest_entry.set_text(str(dest_init))
        self.dest_entry.set_hexpand(True)
        self.dest_entry.add_css_class("aero7-win7-entry")
        path_row.append(self.dest_entry)

        self.btn_browse = Gtk.Button(label=t("extract.browse"))
        self.btn_browse.add_css_class("aero7-win7-btn")
        self.btn_browse.set_size_request(92, -1)
        self.btn_browse.connect("clicked", self._on_browse_clicked)
        path_row.append(self.btn_browse)
        body.append(path_row)

        self.chk_show_files = Gtk.CheckButton(label=t("extract.show_files"))
        self.chk_show_files.set_active(True)
        body.append(self.chk_show_files)

        self.client_box.append(body)

        footer = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
        footer.add_css_class("aero7-dialog-footer")
        footer.set_halign(Gtk.Align.END)

        self.btn_extract = Gtk.Button(label=t("extract.btn_extract"))
        self.btn_extract.add_css_class("aero7-win7-btn")
        self.btn_extract.add_css_class("primary")
        self.btn_extract.set_size_request(86, -1)
        self.btn_extract.connect("clicked", self._on_extract_clicked)
        footer.append(self.btn_extract)

        self.btn_cancel = Gtk.Button(label=t("dlg.cancel"))
        self.btn_cancel.add_css_class("aero7-win7-btn")
        self.btn_cancel.set_size_request(86, -1)
        self.btn_cancel.connect("clicked", lambda _b: self.close())
        footer.append(self.btn_cancel)

        self.client_box.append(footer)

        self.dest_entry.connect("changed", self._sync_extract_sensitivity)
        self.dest_entry.connect("activate", self._on_extract_clicked)
        key_ctrl = Gtk.EventControllerKey()
        key_ctrl.connect("key-pressed", self._on_key_pressed)
        self.add_controller(key_ctrl)
        self._sync_extract_sensitivity()

    def _sync_extract_sensitivity(self, *_args: Any) -> None:
        self.btn_extract.set_sensitive(bool(self.dest_entry.get_text().strip()))

    def _on_key_pressed(self, _ctrl: Any, keyval: int, _keycode: int, _state: Any) -> bool:
        if keyval == Gdk.KEY_Escape:
            self.close()
            return True
        return False

    def _on_browse_clicked(self, _btn: Gtk.Button) -> None:
        cur_text = self.dest_entry.get_text().strip()
        init_dir = Path(cur_text).expanduser() if cur_text else self.archive_path.parent
        while init_dir and not init_dir.is_dir() and init_dir.parent != init_dir:
            init_dir = init_dir.parent
        if not init_dir.is_dir():
            init_dir = Path.home()

        def _picked(folder_path: Any) -> None:
            if folder_path:
                self.dest_entry.set_text(str(folder_path))

        if select_folder_dialog is not None:
            select_folder_dialog(
                self,
                title=self.i18n.t("extract.browse_title"),
                initial_dir=str(init_dir),
                on_select=_picked,
                i18n=self.i18n,
            )

    def _on_extract_clicked(self, *_args: Any) -> None:
        raw = self.dest_entry.get_text().strip()
        if not raw:
            return
        dest_path = Path(raw).expanduser()
        show_when_done = bool(self.chk_show_files.get_active())
        cb = self._on_extract
        self.close()
        if cb is not None:
            cb(dest_path, show_when_done)


class Aero7ExplorerWindow(Aero7AppWindow):
    VIEW_MODES = VIEW_MODES
    VIEW_MODE_ICONS = VIEW_MODE_ICONS

    def __init__(
        self,
        app: Gtk.Application,
        initial_uri: str | None = None,
        initial_view: str | None = None,
        show_preview: bool | None = None,
        open_in_new_window: bool | None = None,
        initial_select_uri: str | None = None,
    ) -> None:
        self._prefs = load_explorer_prefs()
        super().__init__(
            app,
            title="Explorer",
            icon_name="system-file-manager",
            width=self._prefs.window_width,
            height=self._prefs.window_height,
            extra_css=Path(__file__).resolve().parent / "explorer.css",
            custom_titlebar=True,
            custom_client=True,
            window_css_class="aero7-explorer-window",
            add_default_window_class=False,
            dwm_extended_margins=(9, 9, 75, 9),
        )
        self._destroyed: bool = False
        self.set_size_request(780, 500)

        if self.gsettings is None:
            self.gsettings = load_aero7_gsettings()
        self.i18n = I18n(self.gsettings)
        self.connect_gsettings_signal("changed::theme-language", self._on_lang_changed)

        self.xdg = fs.get_xdg_dirs()
        self.current_uri: str = initial_uri or self.xdg["home"].as_uri()
        self.history: list[str] = []
        self.history_idx: int = -1
        chosen_view = initial_view if (initial_view and any(m[0] == initial_view for m in VIEW_MODES)) else self._prefs.view_mode
        self.view_mode: str = chosen_view if any(m[0] == chosen_view for m in VIEW_MODES) else "large"
        self.sort_by: str = self._prefs.sort_col
        self.sort_asc: bool = self._prefs.sort_asc
        self.group_by: str = self._prefs.group_by

        self.show_hidden: bool = self._prefs.show_hidden
        self.hide_extensions: bool = self._prefs.hide_extensions
        self.show_menu_bar: bool = self._prefs.show_menu_bar
        self._menu_bar_temp_visible: bool = False
        self._alt_only_pressed: bool = False
        self.show_status_bar: bool = self._prefs.show_status_bar
        self.show_nav_pane: bool = self._prefs.show_nav_pane
        self.show_preview_pane: bool = self._prefs.show_preview_pane if show_preview is None else bool(show_preview)
        self.show_details_pane: bool = self._prefs.show_details_pane
        self.single_click_open: bool = self._prefs.single_click_open
        self.show_file_icon_on_thumb: bool = self._prefs.show_file_icon_on_thumb
        self.open_in_new_window: bool = self._prefs.open_in_new_window if open_in_new_window is None else bool(open_in_new_window)
        self.search_query: str = ""
        self._parsed_search: SearchQuery = SearchQuery()
        self._search_results: list[fs.FileEntry] | None = None
        self._search_cancel_event: threading.Event | None = None
        self._search_gen: int = 0
        self._reload_generation: int = 0
        self._reload_active: bool = False
        self._reload_cancel_event: threading.Event | None = None
        self._path_ac_popover: Gtk.Popover | None = None
        self._search_filter_popover: Gtk.Popover | None = None
        self._menubar_ctrl: Any | None = None
        self._nav_expanded_paths: set[str] = set()
        self._folder_type_views: dict[str, dict[str, Any]] = dict(self._prefs.folder_type_views)
        self.search_filenames_only: bool = self._prefs.search_filenames_only
        self.search_include_subfolders: bool = self._prefs.search_include_subfolders
        self.search_partial_matches: bool = self._prefs.search_partial_matches
        self.search_use_natural_language: bool = self._prefs.search_use_natural_language
        self.search_include_system_dirs: bool = self._prefs.search_include_system_dirs
        self.search_include_compressed: bool = self._prefs.search_include_compressed
        self._cmdbar_bg_surface: Any | None = self._load_cmdbar_bg_surface()
        self._addr_scan_active: bool = False
        self._addr_scan_fading: bool = False
        self._addr_scan_phase: float = 0.0
        self._addr_scan_fraction: float = 0.0
        self._addr_scan_alpha: float = 0.0
        self._addr_scan_timer_id: int = 0
        self._prefs_save_timer_id: int = 0

        self.undo_stack = FileUndoStack(
            trash_fn=self._undo_trash_path,
            restore_trash_fn=self._undo_restore_trash_path,
        )

        self.entries: list[fs.FileEntry] = []
        self.filtered_entries: list[fs.FileEntry] = []
        self.selected_entries: list[fs.FileEntry] = []
        self.selected_drive: fs.DriveEntry | None = None
        self._entry_by_widget: dict[Gtk.Widget, fs.FileEntry] = {}
        self._widget_by_uri: dict[str, Gtk.Widget] = {}
        self._label_by_uri: dict[str, Gtk.Label] = {}
        self._inline_rename_state: dict[str, Any] | None = None
        self._slow_rename_timer_id: int = 0
        self._slow_rename_uri: str | None = None
        self._slow_rename_armed_uri: str | None = None
        self._type_ahead = _views.TypeAheadBuffer()
        self._library_arrange_by: str = "folder"
        self._active_flow: Gtk.FlowBox | None = None
        self._active_listbox: Gtk.ListBox | None = None
        self._active_group_flows: list[Gtk.FlowBox] = []
        self._active_group_lists: list[Gtk.ListBox] = []
        self._drive_cards: list[tuple[fs.DriveEntry, Gtk.Widget]] = []
        self._file_monitors: list[Gio.FileMonitor] = []
        self._saved_normal_cols: list[str] | None = None
        self._saved_normal_sort: tuple[str, bool] | None = None
        self._reload_timer_id: int = 0
        self._search_debounce_id: int = 0
        self._details_count_seq: int = 0
        self._preview_count_seq: int = 0
        self._dir_count_executor = ThreadPoolExecutor(
            max_workers=1,
            thread_name_prefix="aero7-exp-count",
        )
        self._active_op_dialogs: list[Aero7ProgressDialog] = []
        self.thumbnailer = AsyncThumbnailer()
        self._grid_thumb_gen: int = 0
        self._details_height: int = 66
        self._details_drag_start_h: int = 66
        self.visible_cols: list[str] = list(self._prefs.visible_cols)
        self.col_widths: dict[str, int] = dict(self._prefs.details_column_widths)
        self._computer_summary: dict[str, str] = fs.get_computer_summary()

        # Tree & content group expanded state
        self.group_expanded = {
            "favorites": True,
            "libraries": True,
            "computer": True,
        }
        self._computer_group_expanded = {
            "hard": True,
            "removable": True,
        }
        self._group_collapsed: set[str] = set(self._prefs.collapsed_groups)

        # Persistent incremental SQLite search index + throttled user-library warmup
        self.search_index: Any = None
        try:
            self.search_index = _search_idx_mod.SearchIndex()
            self.search_index.start_background_warmup(xdg=self.xdg)
        except Exception:
            self.search_index = None

        # Rubber-band marquee drag state
        self._drag_active: bool = False
        self._drag_start: tuple[float, float] = (0.0, 0.0)
        self._drag_cur: tuple[float, float] = (0.0, 0.0)

        self.connect("close-request", self._on_window_close)
        self.connect("destroy", self._on_window_destroy)
        self.connect("notify::is-active", self._on_window_active_changed)
        self._build_ui()
        self._install_shortcuts()
        self.navigate(self.current_uri, record_history=True, select_uri=initial_select_uri)

    def _on_window_active_changed(self, *_args: Any) -> None:
        if hasattr(self, "nav_bar") and hasattr(self.nav_bar, "set_backdrop"):
            try:
                self.nav_bar.set_backdrop(not self.is_active())
            except Exception:
                pass

    def _collect_current_prefs(self) -> ExplorerPrefs:
        w = self._prefs.window_width
        h = self._prefs.window_height
        try:
            if not self.is_maximized() and not self.is_fullscreen():
                cur_w = int(self.get_width())
                cur_h = int(self.get_height())
                if cur_w >= 780 and cur_h >= 500:
                    w, h = cur_w, cur_h
        except Exception:
            pass
        saved_cols = list(self._saved_normal_cols) if self._saved_normal_cols is not None else list(self.visible_cols)
        if self.sort_by in ("orig_loc", "del_date") and self._saved_normal_sort is not None:
            saved_sort_col, saved_sort_asc = self._saved_normal_sort
        else:
            saved_sort_col = self.sort_by if self.sort_by in VALID_SORT_COLS else "name"
            saved_sort_asc = self.sort_asc
        return ExplorerPrefs(
            view_mode=self.view_mode,
            show_hidden=self.show_hidden,
            hide_extensions=self.hide_extensions,
            show_nav_pane=self.show_nav_pane,
            show_preview_pane=self.show_preview_pane,
            show_details_pane=self.show_details_pane,
            show_status_bar=self.show_status_bar,
            show_menu_bar=self.show_menu_bar,
            window_width=w,
            window_height=h,
            details_column_widths=dict(self.col_widths),
            sort_col=saved_sort_col,
            sort_asc=saved_sort_asc,
            single_click_open=self.single_click_open,
            show_file_icon_on_thumb=self.show_file_icon_on_thumb,
            open_in_new_window=self.open_in_new_window,
            visible_cols=saved_cols,
            group_by=self.group_by,
            collapsed_groups=sorted(self._group_collapsed),
            folder_type_views=dict(self._folder_type_views),
            search_filenames_only=self.search_filenames_only,
            search_include_subfolders=self.search_include_subfolders,
            search_partial_matches=self.search_partial_matches,
            search_use_natural_language=self.search_use_natural_language,
            search_include_system_dirs=self.search_include_system_dirs,
            search_include_compressed=self.search_include_compressed,
        )

    def _save_prefs_now(self) -> None:
        if self._prefs_save_timer_id:
            try:
                GLib.source_remove(self._prefs_save_timer_id)
            except Exception:
                pass
            self._prefs_save_timer_id = 0
        self._prefs = self._collect_current_prefs()
        save_explorer_prefs(self._prefs)

    def _schedule_save_prefs(self) -> None:
        if self._destroyed:
            return
        if self._prefs_save_timer_id:
            try:
                GLib.source_remove(self._prefs_save_timer_id)
            except Exception:
                pass
        self._prefs_save_timer_id = GLib.timeout_add(300, self._on_prefs_save_timer)

    def _on_prefs_save_timer(self) -> bool:
        self._prefs_save_timer_id = 0
        if not self._destroyed:
            self._prefs = self._collect_current_prefs()
            save_explorer_prefs(self._prefs)
        return False

    def _cleanup_resources(self) -> None:
        self._destroyed = True
        _views.cancel_slow_rename_timer(self)
        self._cancel_active_reload()
        self._cancel_active_search()
        self._close_path_autocomplete()
        if self._search_filter_popover is not None:
            try:
                self._search_filter_popover.popdown()
                self._search_filter_popover.unparent()
            except Exception:
                pass
            self._search_filter_popover = None
        if self._menubar_ctrl is not None:
            try:
                self._menubar_ctrl.destroy()
            except Exception:
                pass
            self._menubar_ctrl = None
        for attr in ("_reload_timer_id", "_search_debounce_id", "_addr_scan_timer_id", "_prefs_save_timer_id"):
            sid = getattr(self, attr, 0)
            if sid:
                try:
                    GLib.source_remove(sid)
                except Exception:
                    pass
                setattr(self, attr, 0)
        self._cancel_file_monitors()
        self.disconnect_gsettings_signals()
        try:
            self._dir_count_executor.shutdown(wait=False, cancel_futures=True)
        except Exception:
            pass
        try:
            self.thumbnailer.shutdown()
        except Exception:
            pass
        if getattr(self, "search_index", None) is not None:
            try:
                self.search_index.close()
            except Exception:
                pass
            self.search_index = None

    def _on_window_close(self, *_args: Any) -> bool:
        self._save_prefs_now()
        self._cleanup_resources()
        return False

    def _on_window_destroy(self, *_args: Any) -> None:
        self._cleanup_resources()

    # ------------------------------------------------------------------
    # UI CONSTRUCTION
    # ------------------------------------------------------------------

    def _build_ui(self) -> None:
        # 1. Top 75px/80px Extended Translucent Aero Glass Titlebar (ADR-0003 Win7 125%)
        # Keep caption_wrap OUTSIDE Gtk.WindowHandle so WindowHandle's 8px drag
        # gesture never hijacks Min/Max/Close clicks on slight pointer drift.
        self.titlebar_overlay = Gtk.Overlay()
        self.titlebar_overlay.add_css_class("aero7-titlebar")

        self.titlebar_handle = Gtk.WindowHandle()
        self.titlebar_handle.set_hexpand(True)
        self.titlebar_handle.set_vexpand(True)
        attach_sysmenu = getattr(self, "attach_titlebar_system_menu_gesture", None)
        if callable(attach_sysmenu):
            try:
                attach_sysmenu(self.titlebar_handle)
            except Exception:
                pass
        self.titlebar_overlay.set_child(self.titlebar_handle)

        # Navigation Row: [←][→][▾]  [Crystal Address Bar]  [Crystal Search Box]
        nav_row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=0)
        nav_row.add_css_class("aero7-nav-row")
        nav_row.set_hexpand(True)
        nav_row.set_valign(Gtk.Align.END)
        self.titlebar_handle.set_child(nav_row)

        # Fused Windows 7 ExplorerFrame Back / Forward Orbs + Integrated History Dropdown
        self.nav_bar = Win7NavBar(
            on_back=self.go_back,
            on_forward=self.go_forward,
            on_history=self._show_history_popover,
            show_history=True,
            large=True,
        )
        self.btn_back = self.nav_bar.btn_back
        self.btn_forward = self.nav_bar.btn_forward
        self.btn_history = self.nav_bar.btn_history
        nav_row.append(self.nav_bar)

        # Recessed Translucent Crystal-White Breadcrumb Address Bar (25px @ Win7 125%)
        # Wrapped in Gtk.Overlay for animated Win7 green scan progress sweep (zero inline CSS)
        self.addr_overlay = Gtk.Overlay()
        self.addr_overlay.set_hexpand(True)
        self.addr_overlay.set_valign(Gtk.Align.CENTER)

        self.addr_box = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=0)
        self.addr_box.add_css_class("aero7-address-box")
        self.addr_box.set_hexpand(True)
        self.addr_box.set_valign(Gtk.Align.CENTER)
        self.addr_overlay.set_child(self.addr_box)

        self.addr_progress_area = Gtk.DrawingArea()
        self.addr_progress_area.set_can_target(False)
        self.addr_progress_area.set_hexpand(True)
        self.addr_progress_area.set_vexpand(True)
        self.addr_progress_area.set_draw_func(self._draw_addr_scan_progress)
        self.addr_overlay.add_overlay(self.addr_progress_area)

        self.addr_icon = make_color_icon("folder", 16, "aero7-address-icon")
        self.addr_icon.set_valign(Gtk.Align.CENTER)
        self.addr_box.append(self.addr_icon)

        self.addr_stack = Gtk.Stack()
        self.addr_stack.set_hexpand(True)
        self.addr_stack.set_transition_type(Gtk.StackTransitionType.NONE)

        self.crumb_box = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=0)
        self.crumb_box.set_hexpand(True)
        crumb_click = Gtk.GestureClick()
        crumb_click.connect("released", self._on_addr_blank_click)
        self.crumb_box.add_controller(crumb_click)
        self.addr_stack.add_named(self.crumb_box, "crumbs")

        self.path_entry = Gtk.Entry()
        self.path_entry.add_css_class("aero7-path-entry")
        self.path_entry.set_hexpand(True)
        self.path_entry.connect("activate", self._on_path_entry_activate)
        self.path_entry.connect("changed", self._on_path_entry_changed)
        path_key = Gtk.EventControllerKey()
        path_key.connect("key-pressed", self._on_path_entry_key)
        self.path_entry.add_controller(path_key)
        path_focus = Gtk.EventControllerFocus()
        path_focus.connect("leave", self._on_path_entry_focus_leave)
        self.path_entry.add_controller(path_focus)
        self.addr_stack.add_named(self.path_entry, "entry")
        self.addr_stack.set_visible_child_name("crumbs")
        self.addr_box.append(self.addr_stack)

        # Authentic Windows 7 Address Bar right-side Previous Locations dropdown & Refresh/Stop toggle
        self.btn_addr_drop = Gtk.Button()
        self.btn_addr_drop.add_css_class("aero7-addr-action")
        self.btn_addr_drop.add_css_class("aero7-addr-drop")
        self.btn_addr_drop.set_child(make_color_icon("aero7-addr-dropdown", 12, "aero7-bar-icon"))
        self.btn_addr_drop.connect("clicked", self._show_address_dropdown)
        self.addr_box.append(self.btn_addr_drop)

        self.btn_refresh = Gtk.Button()
        self.btn_refresh.add_css_class("aero7-addr-action")
        self.btn_refresh.set_child(make_color_icon("aero7-addr-refresh", 16, "aero7-bar-icon"))
        self.btn_refresh.connect("clicked", self._on_refresh_or_stop_clicked)
        self.addr_box.append(self.btn_refresh)
        nav_row.append(self.addr_overlay)

        # Recessed Translucent Crystal-White Instant Search Box (side-by-side, 240px default width)
        search_box = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=0)
        search_box.add_css_class("aero7-search-box")
        search_box.set_size_request(240, -1)
        search_box.set_valign(Gtk.Align.CENTER)

        self.search_entry = Gtk.Entry()
        self.search_entry.add_css_class("aero7-search-entry")
        self.search_entry.set_hexpand(True)
        self.search_entry.set_width_chars(18)
        self.search_entry.connect("changed", self._on_search_changed)
        search_key = Gtk.EventControllerKey()
        search_key.connect("key-pressed", self._on_search_entry_key)
        self.search_entry.add_controller(search_key)
        search_focus = Gtk.EventControllerFocus()
        search_focus.connect("enter", self._on_search_focus_enter)
        search_focus.connect("leave", self._on_search_focus_leave)
        self.search_entry.add_controller(search_focus)
        search_box.append(self.search_entry)

        self.btn_search_icon = Gtk.Button()
        self.btn_search_icon.add_css_class("aero7-search-icon-btn")
        self.btn_search_icon.set_child(make_color_icon("aero7-search-lens", 16, "aero7-bar-icon"))
        self.btn_search_icon.connect("clicked", self._on_search_icon_clicked)
        search_box.append(self.btn_search_icon)
        nav_row.append(search_box)

        # Flush-top Zero-Gap Win7 Crystal Caption Capsule (— □ ×) at y=0 top-right
        caption_wrap = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL)
        caption_wrap.add_css_class("aero7-caption-wrap")
        caption_wrap.set_halign(Gtk.Align.END)
        caption_wrap.set_valign(Gtk.Align.START)
        self.win_controls = Gtk.WindowControls(side=Gtk.PackType.END)
        caption_wrap.append(self.win_controls)
        self.titlebar_overlay.add_overlay(caption_wrap)

        self.set_titlebar(self.titlebar_overlay)

        # 2. Etched Double-Bevel Solid Opaque Client Frame
        self.client_frame = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=0)
        self.client_frame.add_css_class("aero7-client-frame")
        self.client_frame.set_vexpand(True)
        self.client_frame.set_hexpand(True)
        self.set_child(self.client_frame)

        # 2a-0. Classic Windows 7 Menu Bar (hidden by default; Organize -> Layout -> Menu bar or Alt)
        self.menu_bar = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=0)
        self.menu_bar.add_css_class("aero7-menu-bar")
        self.menu_bar.set_visible(False)
        self.client_frame.append(self.menu_bar)
        self._rebuild_menu_bar()

        # 2a. Iconic Windows 7 Ice-Blue Gloss Command Bar (with optional BYOA shellstyle/msstyles shine)
        self.command_bar_overlay = Gtk.Overlay()
        self.command_bar = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=2)
        self.command_bar.add_css_class("aero7-command-bar")
        self.command_bar_overlay.set_child(self.command_bar)
        if self._cmdbar_bg_surface is not None:
            cmd_shine = Gtk.DrawingArea()
            cmd_shine.set_can_target(False)
            cmd_shine.set_hexpand(True)
            cmd_shine.set_vexpand(True)
            cmd_shine.set_draw_func(self._draw_cmdbar_shine)
            self.command_bar_overlay.add_overlay(cmd_shine)
        self.client_frame.append(self.command_bar_overlay)

        self.cmd_left_box = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=2)
        self.cmd_left_box.set_hexpand(True)
        self.command_bar.append(self.cmd_left_box)

        self.cmd_right_box = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=2)
        self.command_bar.append(self.cmd_right_box)
        self._build_command_bar_right()

        # 2b. Main Split Area: Left Nav Tree | Center File View (+ Marquee & Drop) | Right Preview Pane
        _views.build_main_paned(self)

        # 2c. Bottom Ice-Blue Gloss Details Pane & 2d. Classic Win7 Status Bar
        _preview.build_details_and_status_panes(self)

        self._apply_tooltips()
        self._sync_menu_bar_visibility()
        self.nav_scroll.set_visible(self.show_nav_pane)
        self.status_bar.set_visible(self.show_status_bar)
        self._rebuild_nav_tree()
        self._rebuild_command_bar_left()
        self._update_preview_pane()

    def _apply_tooltips(self) -> None:
        t = self.i18n.t
        self.btn_back.set_tooltip_text(t("tip.back"))
        self.btn_forward.set_tooltip_text(t("tip.forward"))
        self.btn_history.set_tooltip_text(t("tip.recent_pages"))
        self.btn_addr_drop.set_tooltip_text(t("tip.recent_pages"))
        self.btn_refresh.set_tooltip_text(t("tip.refresh"))
        self.btn_views.set_tooltip_text(t("tip.views"))
        self.btn_views_drop.set_tooltip_text(t("tip.views"))
        self.btn_preview.set_tooltip_text(t("tip.preview"))
        self.btn_help.set_tooltip_text(t("tip.help"))

    def _sync_view_mode_icon(self) -> None:
        icon_name = VIEW_MODE_ICONS.get(self.view_mode, "aero7-view-large")
        self.btn_views.set_child(make_color_icon(icon_name, 16, "aero7-bar-icon", fallback="aero7-view-large"))

    def _sync_preview_icon(self) -> None:
        icon_name = "aero7-preview-pane" if self.show_preview_pane else "aero7-preview-pane-off"
        self.btn_preview.set_child(make_color_icon(icon_name, 16, "aero7-bar-icon"))

    def _sync_menu_bar_visibility(self) -> None:
        self.menu_bar.set_visible(self.show_menu_bar or self._menu_bar_temp_visible)

    def _dismiss_temp_menu_bar(self) -> None:
        if self._menu_bar_temp_visible and not self.show_menu_bar:
            self._menu_bar_temp_visible = False
            self._sync_menu_bar_visibility()

    def _rebuild_menu_bar(self) -> None:
        _menus.rebuild_menu_bar(self)

    def _build_command_bar_right(self) -> None:
        _menus.build_command_bar_right(self)

    def _rebuild_command_bar_left(self) -> None:
        _menus.rebuild_command_bar_left(self)

    def _rebuild_nav_tree(self) -> None:
        _views.rebuild_nav_tree(self)

    def _toggle_nav_group(self, key: str) -> None:
        self.group_expanded[key] = not self.group_expanded.get(key, True)
        self._rebuild_nav_tree()

    # ------------------------------------------------------------------
    # NAVIGATION, BREADCRUMBS & FILE MONITOR
    # ------------------------------------------------------------------

    def _current_local_path(self) -> str | None:
        if self.current_uri.startswith("file://"):
            return Gio.File.new_for_uri(self.current_uri).get_path()
        return None

    def _load_cmdbar_bg_surface(self) -> Any | None:
        """Load optional local BYOA Win7 `shellstyle-bmp-10.png` or `msstyles/commandbar-shine.png`."""
        if cairo is None or not hasattr(cairo, "ImageSurface"):
            return None
        for rel in (
            ("msstyles", "commandbar-shine.png"),
            ("shellstyle", "shellstyle-bmp-10.png"),
        ):
            asset = _views._find_explorer_ui_asset(*rel)
            if asset is None:
                continue
            try:
                surf = cairo.ImageSurface.create_from_png(str(asset))
                if surf.get_width() > 0 and surf.get_height() > 0:
                    return surf
            except Exception:
                continue
        return None

    def _draw_cmdbar_shine(self, _area: Any, cr: Any, w: int, h: int) -> None:
        surf = self._cmdbar_bg_surface
        if surf is None or w <= 0 or h <= 0:
            return
        try:
            sw = float(surf.get_width())
            sh = float(surf.get_height())
            if sw > 0 and sh > 0:
                cr.save()
                cr.scale(float(w) / sw, float(h) / sh)
                cr.set_source_surface(surf, 0.0, 0.0)
                cr.paint_with_alpha(0.32)
                cr.restore()
        except Exception:
            pass

    def _library_display_name(self, lib: fs.LibraryDef) -> str:
        t = self.i18n.t
        builtin_map = {
            "documents": "place.documents",
            "music": "place.music",
            "pictures": "place.pictures",
            "videos": "place.videos",
        }
        key = builtin_map.get(lib.lib_id.lower())
        if key:
            return t(key)
        return lib.name

    def _current_write_local_path(self) -> str | None:
        cur = self._current_local_path()
        if cur:
            return cur
        if fs.is_library_uri(self.current_uri):
            lid = fs.library_id_from_uri(self.current_uri)
            lib = fs.get_library(lid, xdg=self.xdg) if lid else None
            if lib is not None:
                cand = lib.default_save_location or (lib.locations[0] if lib.locations else None)
                if cand and Path(cand).expanduser().is_dir():
                    return str(Path(cand).expanduser())
        return None

    def _display_name_for_uri(self, uri: str) -> str:
        t = self.i18n.t
        if uri == fs.COMPUTER_URI:
            return t("nav.computer")
        if uri == fs.LIBRARIES_URI:
            return t("nav.libraries")
        if fs.is_library_uri(uri):
            lid = fs.library_id_from_uri(uri)
            lib = fs.get_library(lid, xdg=self.xdg) if lid else None
            if lib is not None:
                return self._library_display_name(lib)
            return lid.title() if lid else t("nav.libraries")
        if uri == fs.CONTROL_PANEL_URI:
            return t("cmd.control_panel")
        if uri == fs.RECENT_URI:
            return t("place.recent")
        if uri == fs.NETWORK_URI:
            return t("nav.network")
        if uri == fs.TRASH_URI:
            return t("nav.trash")
        p = Gio.File.new_for_uri(uri).get_path()
        if not p:
            return uri
        rp = Path(p)
        if rp == Path("/"):
            return t("place.root")
        try:
            resolved = rp.resolve()
            if resolved == self.xdg["home"].resolve():
                return t("place.home")
        except OSError:
            pass
        return rp.name or p

    def _icon_for_uri(self, uri: str) -> str:
        if uri == fs.COMPUTER_URI:
            return "computer"
        if uri == fs.LIBRARIES_URI:
            return "aero7-libraries"
        if fs.is_library_uri(uri):
            lid = fs.library_id_from_uri(uri)
            lib = fs.get_library(lid, xdg=self.xdg) if lid else None
            return lib.icon_name if lib is not None else "aero7-libraries"
        if uri == fs.CONTROL_PANEL_URI:
            return "preferences-system"
        if uri == fs.RECENT_URI:
            return "folder-saved-search"
        if uri == fs.NETWORK_URI:
            return "network-workgroup"
        if uri == fs.TRASH_URI:
            return "user-trash-full" if fs.is_trash_full() else "user-trash"
        p = Gio.File.new_for_uri(uri).get_path()
        if p:
            if p == "/":
                return "drive-harddisk-system"
            return fs.special_folder_icon(Path(p), self.xdg)
        return "folder"

    def _sync_trash_columns(self, target_uri: str) -> None:
        """Switch Details columns to Win7 Recycle Bin schema in trash:/// and restore on exit."""
        if target_uri == fs.TRASH_URI:
            if self._saved_normal_cols is None:
                self._saved_normal_cols = list(self.visible_cols)
            if self._saved_normal_sort is None:
                self._saved_normal_sort = (self.sort_by, self.sort_asc)
            self.visible_cols = list(TRASH_VISIBLE_COLS)
        else:
            if self._saved_normal_cols is not None:
                self.visible_cols = list(self._saved_normal_cols)
                self._saved_normal_cols = None
            if self.sort_by in ("orig_loc", "del_date"):
                if self._saved_normal_sort is not None:
                    self.sort_by, self.sort_asc = self._saved_normal_sort
                else:
                    self.sort_by = "name"
                    self.sort_asc = True
            self._saved_normal_sort = None

    def navigate(
        self,
        uri: str,
        record_history: bool = True,
        *,
        select_uri: str | None = None,
    ) -> None:
        if uri == fs.CONTROL_PANEL_URI or uri.strip().lower() in ("control", "control panel"):
            fs.open_control_panel()
            return
        if uri.startswith("/"):
            uri = Path(uri).as_uri()
        elif uri.startswith("~"):
            uri = Path(uri).expanduser().as_uri()

        if record_history:
            if self.history_idx < len(self.history) - 1:
                self.history = self.history[: self.history_idx + 1]
            if not self.history or self.history[-1] != uri:
                self.history.append(uri)
                self.history_idx = len(self.history) - 1

        self._cancel_active_reload()
        self._cancel_active_search()
        _views.cancel_slow_rename_timer(self)
        self._type_ahead.reset()
        self.current_uri = uri
        self._sync_trash_columns(uri)
        self.selected_entries = []
        self.selected_drive = None

        if fs.is_library_uri(uri) and self._library_arrange_by == "folder":
            self.group_by = "folder"
        elif not fs.is_library_uri(uri) and self.group_by == "folder":
            self.group_by = "none"

        # Restore saved per-folder-type view if configured via Folder Options -> Apply to Folders
        cur_p = self._current_local_path()
        if cur_p and self._folder_type_views:
            fkind = fs.classify_folder_kind(cur_p, self.xdg)
            saved_view = self._folder_type_views.get(fkind)
            if isinstance(saved_view, dict):
                self.view_mode = saved_view.get("view_mode", self.view_mode)
                self.sort_by = saved_view.get("sort_col", self.sort_by)
                self.sort_asc = bool(saved_view.get("sort_asc", self.sort_asc))
                self.group_by = saved_view.get("group_by", self.group_by)
                self._sync_view_mode_icon()

        if self.search_entry.get_text():
            self.search_entry.set_text("")
        self.search_query = ""
        self._parsed_search = SearchQuery()
        self._search_results = None

        self._setup_file_monitor()
        self.reload(select_uri=select_uri)

    def go_back(self) -> None:
        if self.history_idx > 0:
            self.history_idx -= 1
            self.navigate(self.history[self.history_idx], record_history=False)

    def go_forward(self) -> None:
        if self.history_idx < len(self.history) - 1:
            self.history_idx += 1
            self.navigate(self.history[self.history_idx], record_history=False)

    def go_up(self) -> None:
        if fs.is_library_uri(self.current_uri):
            self.navigate(fs.LIBRARIES_URI)
            return
        if self.current_uri in (fs.COMPUTER_URI, fs.LIBRARIES_URI, fs.RECENT_URI, fs.NETWORK_URI, fs.TRASH_URI):
            if self.current_uri != fs.COMPUTER_URI:
                self.navigate(fs.COMPUTER_URI)
            return
        p = self._current_local_path()
        if not p:
            return
        rp = Path(p)
        if rp == Path("/"):
            self.navigate(fs.COMPUTER_URI)
        else:
            self.navigate(rp.parent.as_uri())

    def _jump_history(self, idx: int) -> None:
        if 0 <= idx < len(self.history):
            self.history_idx = idx
            self.navigate(self.history[idx], record_history=False)

    def _cancel_file_monitors(self) -> None:
        monitors = getattr(self, "_file_monitors", None) or []
        for mon in monitors:
            try:
                mon.cancel()
            except Exception:
                pass
        self._file_monitors = []

    def _setup_file_monitor(self) -> None:
        self._cancel_file_monitors()
        for m_uri in resolve_monitor_uris(self.current_uri, xdg=getattr(self, "xdg", None)):
            try:
                gfile = Gio.File.new_for_uri(m_uri)
                mon = gfile.monitor_directory(Gio.FileMonitorFlags.NONE, None)
                mon.connect("changed", self._on_fs_changed)
                self._file_monitors.append(mon)
            except Exception:
                pass

    def _on_fs_changed(self, *args: Any) -> None:
        idx = getattr(self, "search_index", None)
        if idx is not None and len(args) >= 4:
            try:
                f1, f2, ev = args[1], args[2], args[3]
                p1 = f1.get_path() if f1 is not None and hasattr(f1, "get_path") else None
                p2 = f2.get_path() if f2 is not None and hasattr(f2, "get_path") else None
                ev_name = getattr(ev, "value_nick", None) or str(ev)
                if p1:
                    idx.handle_fs_event(str(ev_name), p1, p2)
            except Exception:
                pass
        if self._reload_timer_id:
            return
        self._reload_timer_id = GLib.timeout_add(180, self._deferred_reload)

    def _deferred_reload(self) -> bool:
        self._reload_timer_id = 0
        if self._destroyed:
            return GLib.SOURCE_REMOVE
        self.reload(preserve_selection=True)
        return GLib.SOURCE_REMOVE

    def _sync_refresh_stop_button(self) -> None:
        """Toggle the address-bar Refresh icon to Stop (×) while async load or search runs."""
        if not hasattr(self, "btn_refresh"):
            return
        busy = bool(self._reload_active or self._search_cancel_event is not None)
        if busy:
            self.btn_refresh.set_child(make_color_icon("process-stop-symbolic", 14, "aero7-bar-icon"))
            self.btn_refresh.set_tooltip_text(_menus._tr(self.i18n, "tip.stop"))
        else:
            self.btn_refresh.set_child(make_color_icon("aero7-addr-refresh", 16, "aero7-bar-icon"))
            self.btn_refresh.set_tooltip_text(self.i18n.t("tip.refresh"))

    def _on_refresh_or_stop_clicked(self, _btn: Gtk.Button) -> None:
        if self._reload_active or self._search_cancel_event is not None:
            self._cancel_active_reload()
            self._cancel_active_search()
            self._sync_refresh_stop_button()
        else:
            self.reload()

    def _cancel_active_reload(self) -> None:
        self._reload_generation += 1
        self._reload_active = False
        if self._reload_cancel_event is not None:
            self._reload_cancel_event.set()
            self._reload_cancel_event = None
        if self._search_cancel_event is None:
            self._stop_addr_scan_progress()
        self._sync_refresh_stop_button()

    def reload(
        self,
        *,
        select_uri: str | None = None,
        preserve_selection: bool = False,
        on_loaded: Callable[[], Any] | None = None,
    ) -> None:
        if self._destroyed:
            return
        prev_selected_uris = [e.uri for e in self.selected_entries] if (preserve_selection and not select_uri) else []

        self.btn_back.set_sensitive(self.history_idx > 0)
        self.btn_forward.set_sensitive(self.history_idx < len(self.history) - 1)
        self.btn_history.set_sensitive(len(self.history) >= 1)

        title = self._display_name_for_uri(self.current_uri)
        self.set_title(title)
        self.search_entry.set_placeholder_text(self.i18n.t("search.placeholder", folder=title))
        self.addr_icon.set_from_icon_name(self._icon_for_uri(self.current_uri))

        self._rebuild_breadcrumbs()
        self._rebuild_nav_tree()

        if self.current_uri == fs.COMPUTER_URI:
            self._cancel_active_reload()
            self._cancel_active_search()
            _views.update_library_header_pane(self)
            self.entries = []
            self.filtered_entries = []
            self._render_computer_view()
            self._rebuild_command_bar_left()
            self._update_details_pane()
            self._update_preview_pane()
            return

        # Cancellable generation-tagged asynchronous directory listing off the GTK main thread
        self._cancel_active_reload()
        gen = self._reload_generation
        cancel_ev = threading.Event()
        self._reload_cancel_event = cancel_ev
        self._reload_active = True
        self._start_addr_scan_progress()
        self._sync_refresh_stop_button()

        target_uri = self.current_uri
        show_hid = self.show_hidden

        def _deliver(loaded_entries: list[fs.FileEntry]) -> bool:
            if self._destroyed or self._reload_generation != gen or cancel_ev.is_set():
                return False
            self._reload_active = False
            self._reload_cancel_event = None
            self.entries = loaded_entries
            if self.search_query and self._current_local_path():
                self._start_recursive_search()
            else:
                self._finish_addr_scan_progress()
                self._apply_filter_and_sort()
                self._render_file_view()
                if select_uri:
                    self._select_and_scroll_to_uri(select_uri)
                elif prev_selected_uris:
                    self._restore_selection_uris(prev_selected_uris)
                if on_loaded is not None:
                    GLib.idle_add(on_loaded)
            self._sync_refresh_stop_button()
            self._rebuild_command_bar_left()
            self._update_details_pane()
            self._update_preview_pane()
            return False

        def _worker() -> None:
            try:
                loaded = fs.list_directory(target_uri, show_hidden=show_hid)
            except Exception:
                loaded = []
            idx = getattr(self, "search_index", None)
            if idx is not None and not cancel_ev.is_set() and not self._destroyed:
                try:
                    local_dir = Gio.File.new_for_uri(target_uri).get_path() if target_uri.startswith("file://") else None
                    if local_dir:
                        idx.upsert_directory_entries(
                            local_dir,
                            loaded,
                            prune_missing=show_hid,
                        )
                except Exception:
                    pass
            if not cancel_ev.is_set() and not self._destroyed:
                GLib.idle_add(_deliver, loaded)

        threading.Thread(target=_worker, name=f"aero7-exp-load-{gen}", daemon=True).start()

    def _rebuild_breadcrumbs(self) -> None:
        _views.rebuild_breadcrumbs(self)

    def _on_addr_blank_click(self, _gesture: Any, _n_press: int, _x: float, _y: float) -> None:
        p = self._current_local_path() or self.current_uri
        self.path_entry.set_text(p)
        self.addr_stack.set_visible_child_name("entry")
        self.path_entry.grab_focus()
        self.path_entry.select_region(0, -1)

    def _close_path_autocomplete(self) -> None:
        pop = getattr(self, "_path_ac_popover", None)
        self._path_ac_popover = None
        if pop is not None:
            try:
                pop.popdown()
                if pop.get_parent() is not None:
                    pop.unparent()
            except Exception:
                pass

    def _on_path_entry_focus_leave(self, *_args: Any) -> None:
        self._close_path_autocomplete()
        self.addr_stack.set_visible_child_name("crumbs")

    def _on_path_entry_changed(self, entry: Gtk.Entry) -> None:
        if self.addr_stack.get_visible_child_name() != "entry":
            return
        text = entry.get_text()
        matches = suggest_path_completions(text, show_hidden=self.show_hidden, limit=10)
        if not matches:
            self._close_path_autocomplete()
            return
        self._close_path_autocomplete()
        pop = Gtk.Popover()
        pop.add_css_class("aero7-win32-combo-popover")
        pop.set_has_arrow(False)
        pop.set_autohide(False)
        pop.set_position(Gtk.PositionType.BOTTOM)
        pop.set_halign(Gtk.Align.START)
        pop.set_parent(self.addr_box)
        try:
            pop.set_size_request(max(240, int(self.addr_box.get_width())), -1)
        except Exception:
            pop.set_size_request(280, -1)

        lb = Gtk.ListBox()
        lb.add_css_class("aero7-win32-combo-list")
        lb.set_selection_mode(Gtk.SelectionMode.SINGLE)
        lb.set_activate_on_single_click(True)
        lb.set_can_focus(False)
        for cand in matches:
            lbl = Gtk.Label(label=cand, xalign=0.0)
            lbl.add_css_class("aero7-win32-combo-item-label")
            lbl.set_ellipsize(Pango.EllipsizeMode.START)
            row = Gtk.ListBoxRow()
            row.add_css_class("aero7-win32-combo-row")
            row.set_can_focus(False)
            row.set_child(lbl)
            lb.append(row)

        def _pick(_l: Gtk.ListBox, row: Gtk.ListBoxRow) -> None:
            idx = row.get_index()
            if 0 <= idx < len(matches):
                chosen = matches[idx]
                self._close_path_autocomplete()
                self.addr_stack.set_visible_child_name("crumbs")
                self.navigate(chosen)

        lb.connect("row-activated", _pick)
        pop.set_child(lb)
        self._path_ac_popover = pop
        pop.popup()

    def _on_path_entry_activate(self, entry: Gtk.Entry) -> None:
        raw = entry.get_text().strip()
        self._close_path_autocomplete()
        self.addr_stack.set_visible_child_name("crumbs")
        if not raw:
            return
        if raw.lower() in ("control", "control panel") or raw == fs.CONTROL_PANEL_URI:
            fs.open_control_panel()
            return
        if raw.startswith(("file://", "trash://", "aero7://")):
            self.navigate(raw)
        else:
            p = Path(raw).expanduser()
            if p.is_dir():
                self.navigate(p.as_uri())

    def _on_path_entry_key(self, _ctrl: Any, keyval: int, _keycode: int, _state: Any) -> bool:
        if keyval == Gdk.KEY_Escape:
            self._close_path_autocomplete()
            self.addr_stack.set_visible_child_name("crumbs")
            return True
        return False

    # ------------------------------------------------------------------
    # SEARCH, FILTER, SORT & GREEN ADDRESS-BAR SCAN PROGRESS
    # ------------------------------------------------------------------

    def _draw_addr_scan_progress(self, _area: Any, cr: Any, w: int, h: int) -> None:
        if (not self._addr_scan_active and not self._addr_scan_fading) or self._addr_scan_alpha <= 0.01:
            return
        if w <= 2 or h <= 2:
            return
        fill_w = max(2.0, min(float(w - 2), float(w - 2) * self._addr_scan_fraction))
        a = max(0.0, min(1.0, self._addr_scan_alpha))
        x0, y0, bh = 1.0, 1.0, float(h - 2)

        # Classic Win7 translucent emerald glass fill across address bar
        if cairo is not None:
            grad = cairo.LinearGradient(0.0, y0, 0.0, y0 + bh)
            grad.add_color_stop_rgba(0.0, 0.42, 0.90, 0.48, 0.34 * a)
            grad.add_color_stop_rgba(0.48, 0.20, 0.78, 0.28, 0.28 * a)
            grad.add_color_stop_rgba(0.52, 0.08, 0.68, 0.16, 0.32 * a)
            grad.add_color_stop_rgba(1.0, 0.28, 0.84, 0.34, 0.24 * a)
            cr.set_source(grad)
        else:
            cr.set_source_rgba(0.18, 0.78, 0.28, 0.30 * a)
        cr.rectangle(x0, y0, fill_w, bh)
        cr.fill()

        # Leading luminous highlight sweep band
        if self._addr_scan_active and fill_w > 16.0:
            sheen_w = min(76.0, fill_w * 0.45)
            sx = x0 + (fill_w + sheen_w) * self._addr_scan_phase - sheen_w
            cr.save()
            cr.rectangle(x0, y0, fill_w, bh)
            cr.clip()
            if cairo is not None:
                sg = cairo.LinearGradient(sx, 0.0, sx + sheen_w, 0.0)
                sg.add_color_stop_rgba(0.0, 0.72, 1.0, 0.76, 0.0)
                sg.add_color_stop_rgba(0.5, 0.82, 1.0, 0.86, 0.42 * a)
                sg.add_color_stop_rgba(1.0, 0.72, 1.0, 0.76, 0.0)
                cr.set_source(sg)
            else:
                cr.set_source_rgba(0.75, 1.0, 0.80, 0.32 * a)
            cr.rectangle(sx, y0, sheen_w, bh)
            cr.fill()
            cr.restore()

        # Subtle right-edge green glow line
        cr.set_source_rgba(0.10, 0.68, 0.18, 0.55 * a)
        cr.set_line_width(1.0)
        cr.move_to(x0 + fill_w - 0.5, y0)
        cr.line_to(x0 + fill_w - 0.5, y0 + bh)
        cr.stroke()

    def _start_addr_scan_progress(self) -> None:
        self._addr_scan_active = True
        self._addr_scan_fading = False
        self._addr_scan_phase = 0.0
        self._addr_scan_fraction = 0.08
        self._addr_scan_alpha = 1.0
        if not self._addr_scan_timer_id and not self._destroyed:
            self._addr_scan_timer_id = GLib.timeout_add(33, self._on_addr_scan_tick)
        if hasattr(self, "addr_progress_area"):
            self.addr_progress_area.queue_draw()

    def _finish_addr_scan_progress(self) -> None:
        if not self._addr_scan_active and not self._addr_scan_fading:
            return
        self._addr_scan_active = False
        self._addr_scan_fading = True
        self._addr_scan_fraction = 1.0
        if not self._addr_scan_timer_id and not self._destroyed:
            self._addr_scan_timer_id = GLib.timeout_add(33, self._on_addr_scan_tick)
        if hasattr(self, "addr_progress_area"):
            self.addr_progress_area.queue_draw()

    def _stop_addr_scan_progress(self) -> None:
        self._addr_scan_active = False
        self._addr_scan_fading = False
        self._addr_scan_alpha = 0.0
        self._addr_scan_fraction = 0.0
        if self._addr_scan_timer_id:
            try:
                GLib.source_remove(self._addr_scan_timer_id)
            except Exception:
                pass
            self._addr_scan_timer_id = 0
        if hasattr(self, "addr_progress_area"):
            self.addr_progress_area.queue_draw()

    def _on_addr_scan_tick(self) -> bool:
        if self._destroyed:
            self._addr_scan_timer_id = 0
            return False
        if self._addr_scan_active:
            self._addr_scan_phase = (self._addr_scan_phase + 0.032) % 1.0
            self._addr_scan_fraction += (0.92 - self._addr_scan_fraction) * 0.06
            if hasattr(self, "addr_progress_area"):
                self.addr_progress_area.queue_draw()
            return True
        if self._addr_scan_fading:
            self._addr_scan_alpha = max(0.0, self._addr_scan_alpha - 0.18)
            if hasattr(self, "addr_progress_area"):
                self.addr_progress_area.queue_draw()
            if self._addr_scan_alpha > 0.01:
                return True
            self._addr_scan_fading = False
        self._addr_scan_timer_id = 0
        return False

    def _cancel_active_search(self) -> None:
        self._search_gen += 1
        if self._search_cancel_event is not None:
            self._search_cancel_event.set()
            self._search_cancel_event = None
        if not self._reload_active:
            self._stop_addr_scan_progress()
        self._sync_refresh_stop_button()

    def _start_recursive_search(self) -> None:
        self._cancel_active_search()
        cur_p = self._current_local_path()
        query = self._parsed_search
        if not cur_p or query.is_empty:
            self._search_results = None
            self._apply_filter_and_sort()
            self._render_file_view()
            self._update_details_pane()
            return

        gen = self._search_gen
        cancel_ev = threading.Event()
        self._search_cancel_event = cancel_ev
        show_hid = self.show_hidden
        xdg_snap = dict(self.xdg)
        idx = getattr(self, "search_index", None)

        # Phase 1 (<50ms): Instant SQLite indexed hits merged with direct folder matches
        immediate_local = [e for e in self.entries if matches_search_query(e, query)]
        indexed_entries: list[fs.FileEntry] = []
        if idx is not None:
            try:
                hits = idx.query(
                    query.raw,
                    root_dir=cur_p,
                    show_hidden=show_hid,
                    limit=500,
                )
                indexed_entries = [_indexed_entry_to_file_entry(h, xdg_snap) for h in hits]
            except Exception:
                indexed_entries = []

        self._search_results = _merge_search_entries(
            indexed_entries,
            immediate_local,
            verify_primary_exists=False,
            limit=500,
        )
        self._apply_filter_and_sort()
        self._render_file_view()
        self._update_details_pane()
        self._start_addr_scan_progress()
        self._sync_refresh_stop_button()

        def _deliver(batch: list[fs.FileEntry], _visited: int, done: bool) -> bool:
            if self._destroyed or self._search_gen != gen or cancel_ev.is_set():
                return False
            self._search_results = _merge_search_entries(
                indexed_entries,
                batch,
                verify_primary_exists=done,
                limit=500,
            )
            self._apply_filter_and_sort()
            self._render_file_view()
            self._update_details_pane()
            if done:
                self._search_cancel_event = None
                self._finish_addr_scan_progress()
                self._sync_refresh_stop_button()
            return False

        def _worker() -> None:
            live_hits = scan_directory_recursive(
                cur_p,
                query,
                show_hidden=show_hid,
                xdg=xdg_snap,
                cancel_event=cancel_ev,
                on_batch=lambda items, vis, done: GLib.idle_add(_deliver, items, vis, done),
            )
            if idx is not None and not cancel_ev.is_set() and not self._destroyed:
                try:
                    for item in live_hits[:200]:
                        if item.path:
                            idx.upsert_entry(
                                item.path,
                                name=item.name,
                                size=item.size,
                                mtime=item.mtime,
                                is_dir=item.is_dir,
                            )
                except Exception:
                    pass

        threading.Thread(target=_worker, name="aero7-exp-search", daemon=True).start()

    def _on_search_changed(self, entry: Gtk.Entry) -> None:
        raw = entry.get_text()
        self.search_query = raw.strip().lower()
        self._parsed_search = parse_search_query(raw)
        has_text = bool(raw)
        self.btn_search_icon.set_child(
            make_color_icon("aero7-search-clear" if has_text else "aero7-search-lens", 14, "aero7-bar-icon")
        )
        self.btn_search_icon.set_tooltip_text(self.i18n.t("tip.clear_search") if has_text else "")
        if self._search_debounce_id:
            try:
                GLib.source_remove(self._search_debounce_id)
            except Exception:
                pass
            self._search_debounce_id = 0
        if not has_text:
            self._cancel_active_search()
            self._search_results = None
        if self.current_uri != fs.COMPUTER_URI and not self._destroyed:
            self._search_debounce_id = GLib.timeout_add(160, self._on_search_debounce_fire)

    def _on_search_debounce_fire(self) -> bool:
        self._search_debounce_id = 0
        if self._destroyed:
            return False
        if self.current_uri != fs.COMPUTER_URI:
            if not self._parsed_search.is_empty and self._current_local_path():
                self._start_recursive_search()
            else:
                self._cancel_active_search()
                self._search_results = None
                self._apply_filter_and_sort()
                self._render_file_view()
                self._update_details_pane()
        return False

    def _on_search_focus_enter(self, *_args: Any) -> None:
        if self._destroyed or self.current_uri == fs.COMPUTER_URI:
            return
        if not self.search_entry.get_text().strip():
            _menus.show_search_filter_popover(self, self.search_entry)

    def _on_search_focus_leave(self, *_args: Any) -> None:
        pop = getattr(self, "_search_filter_popover", None)
        if pop is not None:
            GLib.timeout_add(140, self._dismiss_search_filter_popover_if_unfocused)

    def _dismiss_search_filter_popover_if_unfocused(self) -> bool:
        if self._destroyed:
            return False
        if not self.search_entry.has_focus():
            pop = getattr(self, "_search_filter_popover", None)
            if pop is not None:
                try:
                    pop.popdown()
                except Exception:
                    pass
        return False

    def _on_search_entry_key(self, _ctrl: Any, keyval: int, _keycode: int, _state: Gdk.ModifierType) -> bool:
        if keyval == Gdk.KEY_Escape:
            pop = getattr(self, "_search_filter_popover", None)
            if pop is not None:
                try:
                    pop.popdown()
                except Exception:
                    pass
            if self.search_entry.get_text():
                self.search_entry.set_text("")
                return True
        return False

    def _on_search_icon_clicked(self, _btn: Any) -> None:
        if self.search_entry.get_text():
            self.search_entry.set_text("")
        else:
            self.search_entry.grab_focus()

    def _apply_filter_and_sort(self) -> None:
        query = self._parsed_search
        if not query.is_empty and self._search_results is not None:
            items = list(self._search_results)
        elif not query.is_empty:
            items = [e for e in self.entries if matches_search_query(e, query)]
        else:
            items = list(self.entries)

        def sort_val(e: fs.FileEntry) -> Any:
            if self.sort_by == "orig_loc":
                return fs.format_trash_original_location(e.trash_orig_path).lower()
            if self.sort_by == "del_date":
                return e.trash_deletion_date or ""
            if self.sort_by == "mtime":
                return e.mtime
            if self.sort_by == "size":
                return e.size
            if self.sort_by == "type":
                return self.i18n.t(e.type_key).lower()
            return e.display_name.lower()

        items.sort(key=sort_val, reverse=not self.sort_asc)
        folders = [e for e in items if e.is_dir]
        files = [e for e in items if not e.is_dir]
        self.filtered_entries = folders + files

    # ------------------------------------------------------------------
    # DELEGATES TO MODULARIZED VIEWS / PREVIEW / MENUS SUBMODULES
    # ------------------------------------------------------------------

    def _entry_label(self, entry: fs.FileEntry) -> str:
        return fs.format_display_label(entry, hide_extensions=self.hide_extensions)

    def _render_computer_view(self) -> None:
        _views.render_computer_view(self)

    def _render_file_view(self) -> None:
        _views.render_file_view(self)

    def _make_thumb_frame(self, tex: Gdk.Texture, target_px: int, **kwargs: Any) -> Gtk.Widget:
        return _views.make_thumb_frame(self, tex, target_px, **kwargs)

    def _make_entry_visual(self, entry: fs.FileEntry, icon_px: int, **kwargs: Any) -> Gtk.Widget:
        return _views.make_entry_visual(self, entry, icon_px, **kwargs)

    def _reset_column_widths(self) -> None:
        self.col_widths = {
            "name": 260,
            "orig_loc": 220,
            "del_date": 150,
            "mtime": 158,
            "type": 146,
            "size": 98,
            "perms": 96,
        }
        self._schedule_save_prefs()
        if self.view_mode == "details" and self.current_uri != fs.COMPUTER_URI:
            self._render_file_view()

    def _toggle_sort(self, col_key: str) -> None:
        if self.sort_by == col_key:
            self.sort_asc = not self.sort_asc
        else:
            self.sort_by = col_key
            self.sort_asc = True
        self._schedule_save_prefs()
        _views.refresh_file_view_preserving_selection(self, resort=True, update_preview=True)

    def _on_flow_selection_changed(self, flow: Gtk.FlowBox) -> None:
        _views.on_flow_selection_changed(self, flow)

    def _on_flow_activated(self, _flow: Gtk.FlowBox, child: Gtk.FlowBoxChild) -> None:
        entry = self._entry_by_widget.get(child)
        if entry:
            self._activate_entry(entry)

    def _on_details_selection_changed(self, lb: Gtk.ListBox) -> None:
        _views.on_details_selection_changed(self, lb)

    def _on_details_activated(self, _lb: Gtk.ListBox, row: Gtk.ListBoxRow) -> None:
        entry = self._entry_by_widget.get(row)
        if entry:
            self._activate_entry(entry)

    def _activate_entry(self, entry: fs.FileEntry) -> None:
        _views.cancel_slow_rename_timer(self)
        if entry.is_dir and self.current_uri != fs.TRASH_URI:
            if self.open_in_new_window:
                self._open_in_new_window(entry.uri)
            else:
                self.navigate(entry.uri)
        elif self.current_uri != fs.TRASH_URI:
            fs.open_entry_default(entry.uri)

    def _open_selected(self) -> None:
        for e in self.selected_entries[:4]:
            self._activate_entry(e)

    def _select_and_scroll_to_uri(self, target_uri: str) -> fs.FileEntry | None:
        return _views.select_and_scroll_to_uri(self, target_uri)

    def _restore_selection_uris(self, uris: list[str]) -> None:
        _views.restore_selection_uris(self, uris)

    def _select_all(self) -> None:
        _views.select_all(self)

    def _invert_selection(self) -> None:
        _views.invert_selection(self)

    def _update_status_bar(self) -> None:
        _preview.update_status_bar(self)

    def _update_details_pane(self) -> None:
        _preview.update_details_pane(self)

    def _on_preview_toggled(self, btn: Gtk.ToggleButton) -> None:
        _preview.on_preview_toggled(self, btn)
        self._schedule_save_prefs()

    def _update_preview_pane(self) -> None:
        _preview.update_preview_pane(self)

    def _new_win32_menu(self, parent: Gtk.Widget, *, extra_class: str = "", min_width: int = 180) -> Win32MenuPopover:
        return _menus.new_win32_menu(self, parent, extra_class=extra_class, min_width=min_width)

    def _show_root_crumb_dropdown(self, anchor: Gtk.Widget) -> None:
        _menus.show_root_crumb_dropdown(self, anchor)

    def _show_crumb_dropdown(
        self,
        anchor: Gtk.Widget,
        local_path: str | None,
        uri: str,
        *,
        active_uri: str | None = None,
    ) -> None:
        _menus.show_crumb_dropdown(self, anchor, local_path, uri, active_uri=active_uri)

    def _show_columns_menu(self, anchor: Gtk.Widget, x: float, y: float) -> None:
        _menus.show_columns_menu(self, anchor, x, y)

    def _show_history_popover(self, anchor: Gtk.Widget) -> None:
        _menus.show_history_popover(self, anchor)

    def _show_address_dropdown(self, anchor: Gtk.Widget) -> None:
        _menus.show_address_dropdown(self, anchor)

    def _show_organize_popover(self, anchor: Gtk.Widget) -> None:
        _menus.show_organize_popover(self, anchor)

    def _show_view_slider_popover(self, anchor: Gtk.Widget) -> None:
        _menus.show_view_slider_popover(self, anchor)

    def _set_view_mode(self, mode: str) -> None:
        if mode == self.view_mode:
            return
        self.view_mode = mode
        self._sync_view_mode_icon()
        self._schedule_save_prefs()
        _views.refresh_file_view_preserving_selection(self, resort=False, update_preview=True)

    def _on_content_ctrl_scroll(self, ctrl: Any, _dx: float, dy: float) -> bool:
        try:
            state = ctrl.get_current_event_state()
        except Exception:
            state = 0
        if not (state & Gdk.ModifierType.CONTROL_MASK):
            return False
        if self.current_uri == fs.COMPUTER_URI or dy == 0:
            return False
        next_mode = step_view_mode(self.view_mode, 1 if dy > 0 else -1)
        if next_mode != self.view_mode:
            self._set_view_mode(next_mode)
        return True

    def _show_drive_context_menu(self, anchor: Gtk.Widget, x: float, y: float, drv: fs.DriveEntry) -> None:
        _menus.show_drive_context_menu(self, anchor, x, y, drv)

    def _cycle_view_mode(self) -> None:
        order = [m[0] for m in VIEW_MODES]
        idx = (order.index(self.view_mode) + 1) % len(order) if self.view_mode in order else 0
        self._set_view_mode(order[idx])

    def _on_item_right_click(self, gesture: Any, _n: int, x: float, y: float, _entry: fs.FileEntry, flow: Gtk.FlowBox, child: Gtk.FlowBoxChild) -> None:
        gesture.set_state(Gtk.EventSequenceState.CLAIMED)
        if not child.is_selected():
            flow.unselect_all()
            flow.select_child(child)
        self._show_context_menu(child, x, y, on_item=True)

    def _on_details_right_click(self, gesture: Any, _n: int, x: float, y: float, _entry: fs.FileEntry, lb: Gtk.ListBox, row: Gtk.ListBoxRow) -> None:
        gesture.set_state(Gtk.EventSequenceState.CLAIMED)
        if not row.is_selected():
            lb.unselect_all()
            lb.select_row(row)
        self._show_context_menu(row, x, y, on_item=True)

    def _on_background_right_click(self, _gesture: Any, _n: int, x: float, y: float) -> None:
        self._show_context_menu(self.content_scroll, x, y, on_item=False)

    def _show_context_menu(self, anchor: Gtk.Widget, x: float, y: float, on_item: bool) -> None:
        _menus.show_context_menu(self, anchor, x, y, on_item=on_item)

    # ------------------------------------------------------------------
    # VIEW TOGGLES, FILE OPERATIONS, DRAG-AND-DROP & WIN7 DIALOGS
    # ------------------------------------------------------------------

    def _toggle_menu_bar(self) -> None:
        self.show_menu_bar = not self.show_menu_bar
        self._menu_bar_temp_visible = False
        self._sync_menu_bar_visibility()
        self._schedule_save_prefs()

    def _toggle_status_bar(self) -> None:
        self.show_status_bar = not self.show_status_bar
        self.status_bar.set_visible(self.show_status_bar)
        if self.show_status_bar:
            self._update_status_bar()
        self._schedule_save_prefs()

    def _toggle_nav_pane(self) -> None:
        self.show_nav_pane = not self.show_nav_pane
        self.nav_scroll.set_visible(self.show_nav_pane)
        self._schedule_save_prefs()

    def _toggle_details_pane(self) -> None:
        self.show_details_pane = not self.show_details_pane
        self._update_details_pane()
        self._schedule_save_prefs()

    def _toggle_hidden(self) -> None:
        self.show_hidden = not self.show_hidden
        self._schedule_save_prefs()
        self.reload()

    def _set_sort_field(self, col_key: str) -> None:
        if self.sort_by == col_key:
            return
        self.sort_by = col_key
        self._schedule_save_prefs()
        _views.refresh_file_view_preserving_selection(self, resort=True)

    def _set_sort_order(self, asc: bool) -> None:
        if self.sort_asc == asc:
            return
        self.sort_asc = asc
        self._schedule_save_prefs()
        _views.refresh_file_view_preserving_selection(self, resort=True)

    def _set_group_by(self, group_key: str) -> None:
        norm_key = _grouping.normalize_group_by(group_key)
        cur_norm = _grouping.normalize_group_by(self.group_by)
        if cur_norm == norm_key and self.group_by == norm_key:
            return
        self.group_by = norm_key
        self._schedule_save_prefs()
        _views.refresh_file_view_preserving_selection(self, resort=False)

    def _show_group_by_menu(self, anchor: Gtk.Widget) -> None:
        _menus.show_group_by_popover(self, anchor)

    def _copy_text_to_clipboard(self, text: str) -> None:
        display = Gdk.Display.get_default()
        if display is not None:
            try:
                display.get_clipboard().set(text)
            except Exception:
                pass

    def _copy_selected_paths(self) -> None:
        if self.selected_entries:
            paths = [e.path or e.uri for e in self.selected_entries]
            self._copy_text_to_clipboard("\n".join(paths))
        else:
            cur_p = self._current_local_path() or self.current_uri
            self._copy_text_to_clipboard(cur_p)

    def _open_in_new_window(self, uri: str | None = None) -> None:
        target = uri or (
            self.selected_entries[0].uri
            if len(self.selected_entries) == 1 and self.selected_entries[0].is_dir
            else self.current_uri
        )
        app = self.get_application()
        if app is not None:
            win = Aero7ExplorerWindow(
                app,
                initial_uri=target,
                initial_view=self.view_mode,
                show_preview=self.show_preview_pane,
                open_in_new_window=self.open_in_new_window,
            )
            win.show_hidden = self.show_hidden
            win.hide_extensions = self.hide_extensions
            win.single_click_open = self.single_click_open
            win.show_file_icon_on_thumb = self.show_file_icon_on_thumb
            win.present()

    def _show_library_locations_dialog(self, lib: fs.LibraryDef) -> None:
        _menus.show_library_locations_dialog(self, lib)

    def _set_library_arrange_by(self, mode: str) -> None:
        if mode not in ("folder", "mtime", "type", "name"):
            return
        self._library_arrange_by = mode
        if mode == "folder":
            self.group_by = "folder"
            self.sort_by = "name"
            self.sort_asc = True
        elif mode == "mtime":
            self.group_by = "mtime"
            self.sort_by = "mtime"
            self.sort_asc = False
        elif mode == "type":
            self.group_by = "type"
            self.sort_by = "type"
            self.sort_asc = True
        elif mode == "name":
            self.group_by = "name"
            self.sort_by = "name"
            self.sort_asc = True
        _views.refresh_file_view_preserving_selection(self, resort=True, update_preview=True)

    def _prompt_new_library(self) -> None:
        t = self.i18n.t

        def _create(name: str) -> None:
            clean = (name or "").strip()
            if not clean:
                return
            new_lib = fs.create_library(clean, xdg=self.xdg)
            self._rebuild_nav_tree()
            self.navigate(new_lib.uri)

        self._prompt_text_dialog(
            t("lib.new_title"),
            t("lib.new_default"),
            _create,
            icon_name="aero7-libraries",
        )

    def _extract_selected_archive(self) -> None:
        for e in self.selected_entries:
            if e.path and _menus._is_archive_entry(e):
                self._show_extract_wizard(e.path)
                return

    def _show_extract_wizard(self, archive_path_str: str) -> Aero7ExtractWizardDialog | None:
        arc_p = Path(archive_path_str)
        if not arc_p.is_file():
            return None
        cur_p = self._current_local_path()
        default_dest = extract_wizard_default_dest(arc_p, Path(cur_p) if cur_p else None)

        def _on_extract(dest_dir: Path, show_when_complete: bool) -> None:
            self._extract_archive(
                str(arc_p),
                to_subfolder=False,
                dest_dir=dest_dir,
                show_when_complete=show_when_complete,
            )

        dlg = Aero7ExtractWizardDialog(
            self,
            arc_p,
            self.i18n,
            default_dest=default_dest,
            on_extract=_on_extract,
        )
        dlg.present()
        return dlg

    def _preview_selected_image(self) -> None:
        for e in self.selected_entries:
            if e.path and _menus._is_image_entry(e):
                fs.open_image_preview(e.path)
                return

    def _set_selected_as_wallpaper(self) -> None:
        t = self.i18n.t
        for e in self.selected_entries:
            if e.path and _menus._is_image_entry(e):
                if fs.set_desktop_background(e.path):
                    show_aero7_info_dialog(
                        self,
                        title=t("cmd.set_background"),
                        message=t("cmd.wallpaper_set", name=e.display_name),
                        icon_name="preferences-desktop-wallpaper",
                        ok_label=t("dlg.ok"),
                    )
                return

    def _run_slideshow(self) -> None:
        cur_p = self._current_local_path() or ""
        sel_paths = [e.path for e in self.selected_entries if e.path and not e.is_dir]
        if not fs.open_slideshow_in(cur_p, sel_paths or None):
            t = self.i18n.t
            show_aero7_info_dialog(self, title=t("cmd.slideshow"), message=t("details.no_media"), icon_name="image-x-generic", ok_label=t("dlg.ok"))

    def _run_play_all(self) -> None:
        cur_p = self._current_local_path() or ""
        sel_paths = [e.path for e in self.selected_entries if e.path and not e.is_dir]
        if not fs.play_all_media_in(cur_p, sel_paths or None):
            t = self.i18n.t
            show_aero7_info_dialog(self, title=t("cmd.play_all"), message=t("details.no_media"), icon_name="audio-x-generic", ok_label=t("dlg.ok"))

    def _prompt_map_network_drive(self) -> None:
        _menus.prompt_map_network_drive(self)

    def _show_current_folder_properties(self, local_path: str) -> None:
        p = Path(local_path)
        try:
            st = p.stat()
            mtime = st.st_mtime
        except OSError:
            mtime = 0.0
        entry = fs.FileEntry(
            name=p.name or local_path,
            display_name=p.name or local_path,
            uri=p.as_uri(),
            path=local_path,
            is_dir=True,
            is_hidden=p.name.startswith("."),
            size=0,
            mtime=mtime,
            content_type="inode/directory",
            icon_name=fs.special_folder_icon(p, self.xdg),
            type_key="type.folder",
        )
        self._show_properties_dialog(entry)

    def _has_pasteable_clipboard(self) -> bool:
        if _CLIPBOARD_URIS:
            return True
        try:
            display = Gdk.Display.get_default()
            if display is None:
                return False
            fmts = display.get_clipboard().get_formats()
            return bool(
                fmts.contain_mime_type("x-special/gnome-copied-files")
                or fmts.contain_mime_type("text/uri-list")
            )
        except Exception:
            return False

    def _write_system_clipboard_uris(self, uris: list[str], cut: bool) -> None:
        display = Gdk.Display.get_default()
        if display is None or not uris:
            return
        clipboard = display.get_clipboard()
        uri_bytes = ("\r\n".join(uris) + "\r\n").encode("utf-8")
        gnome_bytes = (("cut\n" if cut else "copy\n") + "\n".join(uris)).encode("utf-8")
        plain_text = "\n".join(uris)
        try:
            providers = [
                Gdk.ContentProvider.new_for_bytes("x-special/gnome-copied-files", GLib.Bytes.new(gnome_bytes)),
                Gdk.ContentProvider.new_for_bytes("text/uri-list", GLib.Bytes.new(uri_bytes)),
                Gdk.ContentProvider.new_for_value(plain_text),
            ]
            clipboard.set_content(Gdk.ContentProvider.new_union(providers))
            return
        except Exception:
            pass
        try:
            clipboard.set_content(Gdk.ContentProvider.new_for_bytes("text/uri-list", GLib.Bytes.new(uri_bytes)))
            return
        except Exception:
            pass
        try:
            clipboard.set(plain_text)
        except Exception:
            pass

    @staticmethod
    def _parse_clipboard_payload(raw_text: str, mime_type: str) -> tuple[list[str], bool]:
        lines = [ln.strip() for ln in raw_text.splitlines() if ln.strip()]
        is_cut = False
        if mime_type == "x-special/gnome-copied-files" and lines:
            head = lines[0].lower()
            if head in ("cut", "copy"):
                is_cut = head == "cut"
                lines = lines[1:]
        uris: list[str] = []
        for ln in lines:
            if ln.startswith("#"):
                continue
            if ln.startswith("file://"):
                uris.append(ln)
            elif ln.startswith("/"):
                p = Path(ln)
                if p.exists() or p.is_symlink():
                    uris.append(p.as_uri())
        return uris, is_cut

    def _copy_selected(self, cut: bool) -> None:
        global _CLIPBOARD_URIS, _CLIPBOARD_IS_CUT
        if not self.selected_entries:
            return
        _CLIPBOARD_URIS = [e.uri for e in self.selected_entries]
        _CLIPBOARD_IS_CUT = cut
        self._write_system_clipboard_uris(_CLIPBOARD_URIS, cut)

    def _launch_progress_op(
        self,
        op_kind: str,
        worker_fn: Callable[[Any], Any],
        *,
        src_label: str = "",
        dst_label: str = "",
        on_complete: Callable[[OperationResult], None] | None = None,
    ) -> Aero7ProgressDialog:
        dlg = Aero7ProgressDialog(
            self,
            op_kind=op_kind,
            i18n=self.i18n,
            worker_fn=worker_fn,
            src_label=src_label,
            dst_label=dst_label,
            on_complete=on_complete,
        )
        self._active_op_dialogs.append(dlg)

        def _cleanup(_w: Any) -> None:
            try:
                self._active_op_dialogs.remove(dlg)
            except ValueError:
                pass

        dlg.connect("destroy", _cleanup)
        dlg.start()
        return dlg

    def _execute_drop_uris(
        self,
        uris: list[str],
        dest_uri: str,
        *,
        offered_actions: Any = None,
    ) -> bool:
        return _views.execute_drop_uris(self, uris, dest_uri, offered_actions=offered_actions)

    def _execute_paste_uris(self, uris_snap: list[str], is_cut: bool, *, from_internal: bool = True) -> None:
        cur_p = self._current_local_path()
        if not cur_p or not uris_snap:
            return
        dest_dir = Path(cur_p)
        if not dest_dir.is_dir():
            return

        src_items: list[tuple[str, Path]] = []
        for uri in uris_snap:
            src_path_str = Gio.File.new_for_uri(uri).get_path()
            if src_path_str:
                src_items.append((uri, Path(src_path_str)))
        if not src_items:
            return

        src_label = src_items[0][1].parent.name or str(src_items[0][1].parent)
        dst_label = dest_dir.name or str(dest_dir)
        move_pairs = [(str(sp), str(dest_dir / sp.name)) for _u, sp in src_items] if is_cut else []
        copy_pairs = [(str(sp), str(dest_dir / sp.name)) for _u, sp in src_items] if not is_cut else []

        def _on_done(result: OperationResult) -> None:
            global _CLIPBOARD_URIS, _CLIPBOARD_IS_CUT
            if from_internal and is_cut and result.moved_uris:
                moved_set = set(result.moved_uris)
                _CLIPBOARD_URIS = [u for u in _CLIPBOARD_URIS if u not in moved_set]
                if not _CLIPBOARD_URIS:
                    _CLIPBOARD_IS_CUT = False
            if is_cut and move_pairs:
                self._record_undo_move_completed(move_pairs)
            elif not is_cut and copy_pairs:
                done_copies = [
                    (s, d) for s, d in copy_pairs if s != d and (Path(d).exists() or Path(d).is_symlink())
                ]
                if done_copies:
                    self.undo_stack.record_copy(done_copies)
            if not self._destroyed:
                self.reload()

        self._launch_progress_op(
            "move" if is_cut else "copy",
            lambda ctx: copy_move_worker(src_items, dest_dir, is_cut, ctx),
            src_label=src_label,
            dst_label=dst_label,
            on_complete=_on_done,
        )

    def _paste_here(self) -> None:
        cur_p = self._current_local_path()
        if not cur_p:
            return
        if _CLIPBOARD_URIS:
            self._execute_paste_uris(list(_CLIPBOARD_URIS), _CLIPBOARD_IS_CUT, from_internal=True)
            return

        display = Gdk.Display.get_default()
        if display is None:
            return
        clipboard = display.get_clipboard()

        def _on_clip_ready(cb: Gdk.Clipboard, res: Gio.AsyncResult) -> None:
            if self._destroyed:
                return
            try:
                stream, mime = cb.read_finish(res)
                if stream is None:
                    return
                chunks: list[bytes] = []
                try:
                    while True:
                        gbytes = stream.read_bytes(65536, None)
                        data = gbytes.get_data() if gbytes is not None else b""
                        if not data:
                            break
                        chunks.append(data)
                        if sum(len(c) for c in chunks) > 1024 * 1024:
                            break
                finally:
                    try:
                        stream.close(None)
                    except Exception:
                        pass
                raw_text = b"".join(chunks).decode("utf-8", errors="replace")
                uris, is_cut = self._parse_clipboard_payload(raw_text, mime or "")
                if uris:
                    self._execute_paste_uris(uris, is_cut, from_internal=False)
            except Exception:
                pass

        try:
            clipboard.read_async(
                ["x-special/gnome-copied-files", "text/uri-list", "text/plain;charset=utf-8", "text/plain"],
                GLib.PRIORITY_DEFAULT,
                None,
                _on_clip_ready,
            )
        except Exception:
            pass

    def _delete_selected(self, permanent: bool) -> None:
        if not self.selected_entries:
            return
        targets = list(self.selected_entries)
        src_label = self._display_name_for_uri(self.current_uri)

        def _run_delete(is_perm: bool) -> None:
            specs = [(e.uri, e.path, e.display_name, e.is_dir) for e in targets]
            local_paths = [e.path for e in targets if e.path] if not is_perm else []

            def _on_del_done(_res: Any) -> None:
                if not is_perm and local_paths:
                    self._record_undo_trash_completed(local_paths)
                if not self._destroyed:
                    self.reload()

            self._launch_progress_op(
                "delete" if is_perm else "trash",
                lambda ctx: delete_worker(specs, is_perm, ctx),
                src_label=src_label,
                dst_label="" if is_perm else self.i18n.t("nav.trash"),
                on_complete=_on_del_done,
            )

        if permanent or self.current_uri == fs.TRASH_URI:
            t = self.i18n.t
            self._confirm_dialog(
                t("cmd.delete_perm"),
                t("dlg.perm_delete_detail"),
                lambda: _run_delete(True),
                heading=t("dlg.confirm_perm_delete", n=len(targets)),
                icon_name="dialog-warning",
                title_icon="user-trash-full" if self.current_uri == fs.TRASH_URI else "dialog-warning",
            )
        else:
            _run_delete(False)

    def _confirm_empty_trash(self) -> None:
        t = self.i18n.t
        count = len(self.entries) if self.current_uri == fs.TRASH_URI else 0
        if count == 1:
            heading = t("dlg.confirm_empty_trash_1")
        elif count > 1:
            heading = t("dlg.confirm_empty_trash_n", n=count)
        else:
            heading = t("dlg.confirm_empty_trash")

        def _do_empty_trash() -> None:
            def _worker(ctx: Any) -> None:
                ctx.set_phase_scanning()
                items = fs.list_directory(fs.TRASH_URI, show_hidden=True)
                specs = [(e.uri, e.path, e.display_name, e.is_dir) for e in items]
                delete_worker(specs, True, ctx)

            self._launch_progress_op(
                "delete",
                _worker,
                src_label=t("nav.trash"),
                dst_label="",
                on_complete=lambda _res: self.reload(),
            )

        self._confirm_dialog(
            t("cmd.empty_trash"),
            t("dlg.empty_trash_detail"),
            _do_empty_trash,
            heading=heading,
            icon_name="user-trash-full",
            title_icon="user-trash-full",
        )

    def _compress_selected_to_zip(self) -> None:
        src_paths = [Path(e.path) for e in self.selected_entries if e.path]
        if not src_paths:
            return
        cur_p = self._current_local_path()
        dest_dir = Path(cur_p) if cur_p else src_paths[0].parent
        zip_out = arch.default_zip_target(src_paths, dest_dir)
        zip_uri = zip_out.as_uri()

        def _on_zip_complete(res: OperationResult) -> None:
            if self._destroyed:
                return
            if getattr(res, "cancelled", False) or not zip_out.exists():
                self.reload()
                return

            def _begin_zip_inline_rename() -> bool:
                if self._destroyed:
                    return False
                entry = self._select_and_scroll_to_uri(zip_uri)
                if entry is not None:
                    self._prompt_rename(entry)
                return False

            self.reload(select_uri=zip_uri, on_loaded=_begin_zip_inline_rename)

        self._launch_progress_op(
            "compress",
            lambda ctx: arch.compress_to_zip_worker(src_paths, zip_out, ctx),
            src_label=dest_dir.name or str(dest_dir),
            dst_label=zip_out.name,
            on_complete=_on_zip_complete,
        )

    def _extract_archive(
        self,
        archive_path_str: str,
        to_subfolder: bool,
        *,
        dest_dir: Path | None = None,
        show_when_complete: bool = False,
    ) -> None:
        arc_p = Path(archive_path_str)
        if not arc_p.is_file():
            return
        cur_p = self._current_local_path()
        base_dir = Path(dest_dir) if dest_dir is not None else (Path(cur_p) if cur_p else arc_p.parent)
        dst_lbl = (
            arch.archive_extract_folder_name(arc_p)
            if to_subfolder
            else (base_dir.name or str(base_dir))
        )
        extracted_dest_ref: list[Path] = [base_dir]

        def _worker(ctx: Any) -> Path:
            actual = arch.extract_archive_worker(arc_p, base_dir, to_subfolder, ctx)
            extracted_dest_ref[0] = actual
            return actual

        def _on_complete(res: OperationResult) -> None:
            if self._destroyed:
                return
            target_dir = extracted_dest_ref[0]
            if show_when_complete and not getattr(res, "cancelled", False) and target_dir.is_dir():
                self.navigate(target_dir.as_uri())
            else:
                self.reload()

        self._launch_progress_op(
            "extract",
            _worker,
            src_label=arc_p.name,
            dst_label=dst_lbl,
            on_complete=_on_complete,
        )

    def _restore_trash_action(self) -> None:
        targets = list(self.selected_entries) if self.selected_entries else list(self.filtered_entries)
        if not targets or self._destroyed:
            return

        def _worker() -> None:
            _count, errors = fs.restore_from_trash_detailed(targets)

            def _finish() -> bool:
                if self._destroyed:
                    return False
                self.reload()
                if errors:
                    t = self.i18n.t
                    show_aero7_info_dialog(
                        self,
                        title=t("cmd.restore"),
                        message="\n".join(errors[:20]),
                        icon_name="dialog-error",
                        ok_label=t("dlg.ok"),
                    )
                return False

            GLib.idle_add(_finish)

        threading.Thread(target=_worker, name="aero7-exp-restore", daemon=True).start()

    def _prompt_text_dialog(
        self,
        title: str,
        default_text: str,
        on_ok: Callable[[str], None],
        icon_name: str = "document-edit",
    ) -> None:
        t = self.i18n.t
        show_aero7_prompt_dialog(
            self,
            title=title,
            default_text=default_text,
            on_ok=on_ok,
            prompt_label=t("dlg.name_label"),
            icon_name=icon_name,
            ok_label=t("dlg.ok"),
            cancel_label=t("dlg.cancel"),
        )

    def _confirm_dialog(
        self,
        title: str,
        message: str,
        on_yes: Callable[[], None],
        *,
        heading: str | None = None,
        icon_name: str = "dialog-warning",
        title_icon: str | None = None,
    ) -> None:
        t = self.i18n.t
        show_aero7_confirm_dialog(
            self,
            title=title,
            heading=heading,
            message=message,
            on_confirm=on_yes,
            icon_name=icon_name,
            title_icon=title_icon or icon_name,
            confirm_label=t("dlg.yes"),
            cancel_label=t("dlg.no"),
        )

    def _finish_create_and_rename(self, created_path: Path) -> None:
        """Refresh view, locate & select newly created item, and trigger Win7 rename."""
        if self._reload_timer_id:
            try:
                GLib.source_remove(self._reload_timer_id)
            except Exception:
                pass
            self._reload_timer_id = 0

        if self._search_debounce_id:
            try:
                GLib.source_remove(self._search_debounce_id)
            except Exception:
                pass
            self._search_debounce_id = 0
        if self.search_query:
            self.search_entry.set_text("")
            self.search_query = ""
            if self._search_debounce_id:
                try:
                    GLib.source_remove(self._search_debounce_id)
                except Exception:
                    pass
                self._search_debounce_id = 0

        target_uri = created_path.as_uri()
        self.reload(select_uri=target_uri)
        GLib.idle_add(self._trigger_rename_for_uri, target_uri)

    def _trigger_rename_for_uri(self, target_uri: str) -> bool:
        if self._destroyed:
            return False
        entry = self._select_and_scroll_to_uri(target_uri)
        if entry is not None:
            self._rebuild_command_bar_left()
            self._update_details_pane()
            self._update_preview_pane()
            self._prompt_rename(entry)
        return False

    def _create_new_builtin(self, kind: str) -> None:
        cur_p = self._current_write_local_path()
        if not cur_p:
            return
        t = self.i18n.t
        default_keys = {
            "folder": "new.default_folder",
            "txt": "new.default_txt",
            "md": "new.default_md",
            "sh": "new.default_sh",
            "desktop": "new.default_desktop",
        }
        default_name = t(default_keys.get(kind, "new.default_txt"))
        try:
            created = fs.create_builtin_item(cur_p, kind, default_name)
        except Exception as exc:
            show_aero7_info_dialog(
                self,
                title=t("dlg.create_error_title"),
                message=t("dlg.create_error_msg", error=str(exc)),
                icon_name="dialog-error",
                ok_label=t("dlg.ok"),
            )
            return
        if kind == "folder":
            self.undo_stack.record_new_folder(created)
        self._finish_create_and_rename(created)

    def _create_new_from_template(self, template_path: Path) -> None:
        cur_p = self._current_local_path()
        if not cur_p:
            return
        t = self.i18n.t
        try:
            created = fs.create_from_template(cur_p, template_path)
        except Exception as exc:
            show_aero7_info_dialog(
                self,
                title=t("dlg.create_error_title"),
                message=t("dlg.create_error_msg", error=str(exc)),
                icon_name="dialog-error",
                ok_label=t("dlg.ok"),
            )
            return
        self._finish_create_and_rename(created)

    def _prompt_new_folder(self) -> None:
        self._create_new_builtin("folder")

    def _prompt_new_file(self) -> None:
        self._create_new_builtin("txt")

    def _undo_trash_path(self, path: Path) -> bool:
        try:
            Gio.File.new_for_path(str(path)).trash(None)
            return True
        except Exception:
            return False

    def _undo_restore_trash_path(self, orig_path: str) -> bool:
        try:
            trash_root = Gio.File.new_for_uri(fs.TRASH_URI)
            enum = trash_root.enumerate_children(
                "standard::name,trash::orig-path",
                Gio.FileQueryInfoFlags.NOFOLLOW_SYMLINKS,
                None,
            )
            match_child = None
            try:
                while True:
                    info = enum.next_file(None)
                    if info is None:
                        break
                    if info.get_attribute_byte_string("trash::orig-path") == orig_path:
                        match_child = enum.get_child(info)
            finally:
                try:
                    enum.close(None)
                except Exception:
                    pass
            if match_child is None:
                return False
            dest = Path(orig_path)
            dest.parent.mkdir(parents=True, exist_ok=True)
            match_child.move(
                Gio.File.new_for_path(str(dest)),
                Gio.FileCopyFlags.NOFOLLOW_SYMLINKS,
                None,
                None,
                None,
            )
            return True
        except Exception:
            return False

    def _record_undo_move_completed(self, candidate_pairs: list[tuple[str, str]]) -> None:
        done = [
            (src_s, dst_s)
            for src_s, dst_s in candidate_pairs
            if (not Path(src_s).exists() and not Path(src_s).is_symlink())
            and (Path(dst_s).exists() or Path(dst_s).is_symlink())
        ]
        if done:
            self.undo_stack.record_move(done)

    def _record_undo_trash_completed(self, candidate_paths: list[str]) -> None:
        done = [p for p in candidate_paths if not Path(p).exists() and not Path(p).is_symlink()]
        if done:
            self.undo_stack.record_trash(done)

    def _undo_action(self) -> None:
        if not self.undo_stack.can_undo:
            return
        ok, err = self.undo_stack.undo()
        if not ok and err:
            show_aero7_info_dialog(
                self,
                title=_menus._tr(self.i18n, "undo.error_title"),
                message=err,
                icon_name="dialog-error",
                ok_label=self.i18n.t("dlg.ok"),
            )
        if not self._destroyed:
            self.reload()

    def _redo_action(self) -> None:
        if not self.undo_stack.can_redo:
            return
        ok, err = self.undo_stack.redo()
        if not ok and err:
            show_aero7_info_dialog(
                self,
                title=_menus._tr(self.i18n, "undo.error_title"),
                message=err,
                icon_name="dialog-error",
                ok_label=self.i18n.t("dlg.ok"),
            )
        if not self._destroyed:
            self.reload()

    def _show_open_with_dialog(self, entry: fs.FileEntry) -> None:
        target = entry.path or entry.uri
        if not target:
            return
        show_open_with_dialog(
            self,
            target,
            mime_type=entry.content_type or None,
            i18n=self.i18n,
        )

    def _create_shortcut_in_dir(self, entries: list[fs.FileEntry], dest_dir: Path) -> Path | None:
        last_created: Path | None = None
        try:
            dest_dir.mkdir(parents=True, exist_ok=True)
        except OSError:
            return None
        for entry in entries:
            if not entry.path:
                continue
            src = Path(entry.path)
            if not src.exists() and not src.is_symlink():
                continue
            base_name = (
                f"{src.name} - Shortcut"
                if entry.is_dir or not src.suffix
                else f"{src.stem} - Shortcut{src.suffix}"
            )
            link_path = fs.unique_dest_path(dest_dir, base_name)
            try:
                os.symlink(str(src), str(link_path))
                last_created = link_path
            except OSError:
                # Fallback to XDG .desktop Link file on filesystems without symlink support
                try:
                    desk_path = fs.unique_dest_path(dest_dir, f"{src.name}.desktop")
                    desk_body = (
                        "[Desktop Entry]\n"
                        "Version=1.0\n"
                        "Type=Link\n"
                        f"Name={src.name}\n"
                        f"URL={src.resolve().as_uri()}\n"
                        f"Icon={entry.icon_name or 'folder'}\n"
                    )
                    desk_path.write_bytes(desk_body.encode("utf-8"))
                    last_created = desk_path
                except Exception as exc:
                    show_aero7_info_dialog(
                        self,
                        title=_menus._tr(self.i18n, "cmd.shortcut_error_title"),
                        message=_menus._tr(self.i18n, "cmd.shortcut_error_msg", name=entry.display_name, error=str(exc)),
                        icon_name="dialog-error",
                        ok_label=self.i18n.t("dlg.ok"),
                    )
        return last_created

    def _create_shortcut_for_selected(self) -> None:
        cur_p = self._current_local_path()
        if not cur_p or not self.selected_entries:
            return
        created = self._create_shortcut_in_dir(list(self.selected_entries), Path(cur_p))
        if created is not None:
            self.reload(select_uri=created.as_uri())

    def _send_selected_to_desktop_shortcut(self) -> None:
        if not self.selected_entries:
            return
        desktop_dir = self.xdg.get("desktop") or (Path.home() / "Desktop")
        created = self._create_shortcut_in_dir(list(self.selected_entries), desktop_dir)
        cur_p = self._current_local_path()
        if created is not None and cur_p:
            try:
                if Path(cur_p).resolve() == desktop_dir.resolve():
                    self.reload(select_uri=created.as_uri())
            except OSError:
                pass

    def _eject_drive(self, drv: fs.DriveEntry) -> None:
        try:
            vm = Gio.VolumeMonitor.get()
            target_mount = None
            for m in vm.get_mounts():
                root = m.get_root()
                if root is not None and root.get_path() == drv.mount_path:
                    target_mount = m
                    break
            if target_mount is None:
                return

            def _on_done(obj: Any, res: Any, is_eject: bool) -> None:
                try:
                    if is_eject:
                        obj.eject_with_operation_finish(res)
                    else:
                        obj.unmount_with_operation_finish(res)
                    if not self._destroyed:
                        self.selected_drive = None
                        self.reload()
                except Exception as exc:
                    if not self._destroyed:
                        show_aero7_info_dialog(
                            self,
                            title=_menus._tr(self.i18n, "cmd.eject_error_title"),
                            message=_menus._tr(self.i18n, "cmd.eject_error_msg", name=drv.name, error=str(exc)),
                            icon_name="dialog-error",
                            ok_label=self.i18n.t("dlg.ok"),
                        )

            if target_mount.can_eject():
                target_mount.eject_with_operation(
                    Gio.MountUnmountFlags.NONE, None, None, lambda o, r: _on_done(o, r, True)
                )
            elif target_mount.can_unmount():
                target_mount.unmount_with_operation(
                    Gio.MountUnmountFlags.NONE, None, None, lambda o, r: _on_done(o, r, False)
                )
        except Exception as exc:
            show_aero7_info_dialog(
                self,
                title=_menus._tr(self.i18n, "cmd.eject_error_title"),
                message=_menus._tr(self.i18n, "cmd.eject_error_msg", name=drv.name, error=str(exc)),
                icon_name="dialog-error",
                ok_label=self.i18n.t("dlg.ok"),
            )

    def _show_drive_properties(self, drv: fs.DriveEntry) -> None:
        p = Path(drv.mount_path)
        try:
            mtime = p.stat().st_mtime
        except OSError:
            mtime = 0.0
        entry = fs.FileEntry(
            name=drv.name,
            display_name=drv.name,
            uri=drv.uri,
            path=drv.mount_path,
            is_dir=True,
            is_hidden=False,
            size=drv.used_bytes,
            mtime=mtime,
            content_type="inode/directory",
            icon_name=drv.icon_name,
            type_key="type.removable" if drv.is_removable else "type.drive",
        )
        self._show_properties_dialog(entry)

    def _prompt_rename(self, entry: fs.FileEntry | None = None) -> None:
        if entry is None:
            if len(self.selected_entries) != 1:
                return
            target = self.selected_entries[0]
        else:
            target = entry
        if self.current_uri == fs.TRASH_URI:
            return
        t = self.i18n.t
        old_path = target.path

        def _do_rename(new_name: str) -> None:
            try:
                new_uri = fs.rename_entry(target, new_name)
            except Exception as exc:
                show_aero7_info_dialog(
                    self,
                    title=t("dlg.rename_error_title"),
                    message=t("dlg.rename_error_msg", name=target.display_name, error=str(exc)),
                    icon_name="dialog-error",
                    ok_label=t("dlg.ok"),
                )
                return
            if old_path:
                self.thumbnailer.invalidate_path(old_path)
                new_local = Gio.File.new_for_uri(new_uri).get_path() if new_uri else str(Path(old_path).parent / new_name)
                if new_local:
                    self.undo_stack.record_rename(old_path, new_local)
            self.reload(select_uri=new_uri or target.uri)

        # Prefer authentic Win7 in-place inline Gtk.Entry rename; fall back cleanly if widget unavailable
        if _views.begin_inline_rename(self, target, _do_rename):
            return

        self._prompt_text_dialog(
            t("dlg.rename_title"),
            target.display_name,
            _do_rename,
            icon_name=target.icon_name or "document-edit",
        )

    def _show_properties_dialog(
        self,
        entry_or_entries: fs.FileEntry | str | Path | Sequence[fs.FileEntry | str | Path],
    ) -> None:
        if isinstance(entry_or_entries, (list, tuple)):
            items = list(entry_or_entries)
            if not items:
                return
            payload: Any = items[0] if len(items) == 1 else items
        else:
            payload = entry_or_entries
        Aero7PropertiesDialog(self, payload, self.i18n, on_changed=self.reload)

    def _get_folder_options_state(self) -> FolderOptionsState:
        return FolderOptionsState(
            show_hidden=self.show_hidden,
            hide_extensions=self.hide_extensions,
            show_menu_bar=self.show_menu_bar,
            show_status_bar=self.show_status_bar,
            show_nav_pane=self.show_nav_pane,
            show_details_pane=self.show_details_pane,
            show_preview_pane=self.show_preview_pane,
            single_click_open=self.single_click_open,
            show_file_icon_on_thumb=self.show_file_icon_on_thumb,
            open_in_new_window=self.open_in_new_window,
            search_filenames_only=self.search_filenames_only,
            search_include_subfolders=self.search_include_subfolders,
            search_partial_matches=self.search_partial_matches,
            search_use_natural_language=self.search_use_natural_language,
            search_include_system_dirs=self.search_include_system_dirs,
            search_include_compressed=self.search_include_compressed,
        )

    def _apply_folder_options(self, state: FolderOptionsState) -> None:
        need_reload = state.show_hidden != self.show_hidden
        need_rerender = (
            state.hide_extensions != self.hide_extensions
            or state.single_click_open != self.single_click_open
            or state.show_file_icon_on_thumb != self.show_file_icon_on_thumb
        )
        self.show_hidden = bool(state.show_hidden)
        self.hide_extensions = bool(state.hide_extensions)
        self.single_click_open = bool(state.single_click_open)
        self.show_file_icon_on_thumb = bool(state.show_file_icon_on_thumb)
        self.open_in_new_window = bool(state.open_in_new_window)
        self.search_filenames_only = bool(getattr(state, "search_filenames_only", True))
        self.search_include_subfolders = bool(getattr(state, "search_include_subfolders", True))
        self.search_partial_matches = bool(getattr(state, "search_partial_matches", True))
        self.search_use_natural_language = bool(getattr(state, "search_use_natural_language", False))
        self.search_include_system_dirs = bool(getattr(state, "search_include_system_dirs", False))
        self.search_include_compressed = bool(getattr(state, "search_include_compressed", False))

        if bool(state.show_menu_bar) != self.show_menu_bar:
            self.show_menu_bar = bool(state.show_menu_bar)
            self._menu_bar_temp_visible = False
            self._sync_menu_bar_visibility()
        if bool(state.show_status_bar) != self.show_status_bar:
            self.show_status_bar = bool(state.show_status_bar)
            self.status_bar.set_visible(self.show_status_bar)
            if self.show_status_bar:
                self._update_status_bar()
        if bool(state.show_nav_pane) != self.show_nav_pane:
            self._toggle_nav_pane()
        if bool(state.show_preview_pane) != self.show_preview_pane:
            self.btn_preview.set_active(bool(state.show_preview_pane))
        if bool(state.show_details_pane) != self.show_details_pane:
            self._toggle_details_pane()

        if need_reload:
            self.reload(preserve_selection=True)
        elif need_rerender:
            if self.current_uri == fs.COMPUTER_URI:
                self._render_computer_view()
            else:
                prev_uris = [e.uri for e in self.selected_entries]
                self._render_file_view()
                if prev_uris:
                    self._restore_selection_uris(prev_uris)
            self._update_details_pane()
            self._update_preview_pane()
        self._schedule_save_prefs()

    def _apply_view_to_folder_type(self) -> None:
        cur_p = self._current_local_path()
        fkind = fs.classify_folder_kind(cur_p, self.xdg, self.entries)
        self._folder_type_views[fkind] = {
            "view_mode": self.view_mode,
            "sort_col": self.sort_by,
            "sort_asc": bool(self.sort_asc),
            "group_by": self.group_by,
        }
        self._save_prefs_now()

    def _reset_folder_type_views(self) -> None:
        self._folder_type_views.clear()
        self.view_mode = "large"
        self.sort_by = "name"
        self.sort_asc = True
        self.group_by = "none"
        self._sync_view_mode_icon()
        self._save_prefs_now()
        self.reload()

    def _show_folder_options_dialog(self) -> None:
        Aero7FolderOptionsDialog(
            self,
            self._get_folder_options_state(),
            self.i18n,
            on_apply=self._apply_folder_options,
            on_apply_to_folders=self._apply_view_to_folder_type,
            on_reset_folders=self._reset_folder_type_views,
        )

    def _show_about_dialog(self) -> None:
        _menus.show_about_dialog(self)

    # ------------------------------------------------------------------
    # KEYBOARD SHORTCUTS & LIVE LANGUAGE REFRESH
    # ------------------------------------------------------------------

    def _install_shortcuts(self) -> None:
        key_ctrl = Gtk.EventControllerKey()
        key_ctrl.connect("key-pressed", self._on_window_key)
        key_ctrl.connect("key-released", self._on_window_key_release)
        self.add_controller(key_ctrl)

    def _on_window_key_release(self, _ctrl: Any, keyval: int, _keycode: int, _state: Gdk.ModifierType) -> None:
        if keyval in (Gdk.KEY_Alt_L, Gdk.KEY_Alt_R) and self._alt_only_pressed:
            self._alt_only_pressed = False
            if not self.show_menu_bar:
                self._menu_bar_temp_visible = not self._menu_bar_temp_visible
                self._sync_menu_bar_visibility()

    def _toggle_fullscreen(self) -> None:
        try:
            if self.is_fullscreen():
                self.unfullscreen()
            else:
                self.fullscreen()
        except Exception:
            pass

    def _cycle_focus_pane(self, *, reverse: bool = False) -> None:
        """Cycle keyboard focus across Explorer panes (F6 / Shift+F6)."""
        canvas_target: Gtk.Widget | None = (
            self._active_listbox
            or self._active_flow
            or (self._active_group_lists[0] if self._active_group_lists else None)
            or (self._active_group_flows[0] if self._active_group_flows else None)
            or self.content_scroll
        )
        candidates: list[tuple[Gtk.Widget, Gtk.Widget]] = []
        if self.show_nav_pane:
            candidates.append((self.nav_scroll, self.nav_box))
        if canvas_target is not None:
            candidates.append((self.content_scroll, canvas_target))
        candidates.append((self.addr_box, self.btn_addr_drop))
        candidates.append((self.search_entry, self.search_entry))
        if self.cmd_left_box.get_first_child() is not None:
            candidates.append((self.cmd_left_box, self.cmd_left_box.get_first_child()))

        if not candidates:
            return
        focus = self.get_focus()
        cur_idx = -1
        for idx, (container, _target) in enumerate(candidates):
            if focus is not None and (focus is container or focus.is_ancestor(container)):
                cur_idx = idx
                break
        step = -1 if reverse else 1
        nxt_idx = (cur_idx + step) % len(candidates) if cur_idx >= 0 else 0
        target = candidates[nxt_idx][1]
        if target is self.nav_box:
            try:
                if self.nav_box.child_focus(Gtk.DirectionType.TAB_FORWARD):
                    return
            except Exception:
                pass
        try:
            target.grab_focus()
        except Exception:
            pass

    def _open_keyboard_context_menu(self) -> None:
        """Open Win7 context menu via Shift+F10 or Menu key."""
        if self.current_uri == fs.COMPUTER_URI:
            if self.selected_drive is not None:
                for drv, card in self._drive_cards:
                    if drv.uri == self.selected_drive.uri:
                        self._show_drive_context_menu(card, 24.0, 24.0, drv)
                        return
            self._show_context_menu(self.content_scroll, 32.0, 32.0, on_item=False)
            return

        if self.selected_entries:
            anchor = self._widget_by_uri.get(self.selected_entries[0].uri)
            if anchor is not None:
                self._show_context_menu(anchor, 24.0, 16.0, on_item=True)
                return
        self._show_context_menu(self.content_scroll, 32.0, 32.0, on_item=False)

    def _on_window_key(self, _ctrl: Any, keyval: int, _keycode: int, state: Gdk.ModifierType) -> bool:
        if keyval in (Gdk.KEY_Alt_L, Gdk.KEY_Alt_R):
            self._alt_only_pressed = True
            return False
        self._alt_only_pressed = False

        focus = self.get_focus()
        in_text = isinstance(focus, (Gtk.Entry, Gtk.Text, Gtk.TextView))
        ctrl = bool(state & Gdk.ModifierType.CONTROL_MASK)
        alt = bool(state & Gdk.ModifierType.ALT_MASK)
        shift = bool(state & Gdk.ModifierType.SHIFT_MASK)

        if keyval == Gdk.KEY_Escape and self._menu_bar_temp_visible and not self.show_menu_bar:
            self._dismiss_temp_menu_bar()
            return True
        if ctrl and keyval in (Gdk.KEY_w, Gdk.KEY_W):
            self.close()
            return True
        if keyval == Gdk.KEY_F11:
            self._toggle_fullscreen()
            return True
        if alt and keyval == Gdk.KEY_Left:
            self.go_back()
            return True
        if alt and keyval == Gdk.KEY_Right:
            self.go_forward()
            return True
        if alt and keyval == Gdk.KEY_Up:
            self.go_up()
            return True
        if keyval == Gdk.KEY_F5 or (ctrl and keyval in (Gdk.KEY_r, Gdk.KEY_R)):
            self.reload()
            return True
        if (ctrl and keyval in (Gdk.KEY_l, Gdk.KEY_L)) or (alt and keyval in (Gdk.KEY_d, Gdk.KEY_D)):
            self._on_addr_blank_click(None, 1, 0, 0)
            return True
        if keyval == Gdk.KEY_F4 and not alt:
            self._show_address_dropdown(self.btn_addr_drop)
            return True
        if keyval == Gdk.KEY_F3 or (ctrl and keyval in (Gdk.KEY_f, Gdk.KEY_F, Gdk.KEY_e, Gdk.KEY_E)):
            self.search_entry.grab_focus()
            if self.search_entry.get_text():
                self.search_entry.select_region(0, -1)
            return True
        if keyval == Gdk.KEY_F6:
            self._cycle_focus_pane(reverse=shift)
            return True
        if alt and keyval in (Gdk.KEY_p, Gdk.KEY_P):
            self.btn_preview.set_active(not self.show_preview_pane)
            return True
        if ctrl and shift and keyval in (Gdk.KEY_n, Gdk.KEY_N):
            self._create_new_builtin("folder")
            return True
        if ctrl and not shift and keyval in (Gdk.KEY_n, Gdk.KEY_N):
            self._open_in_new_window(self.current_uri)
            return True
        if ctrl and keyval in (Gdk.KEY_h, Gdk.KEY_H):
            self._toggle_hidden()
            return True

        if in_text:
            return False

        if keyval == Gdk.KEY_Menu or (shift and keyval == Gdk.KEY_F10):
            self._open_keyboard_context_menu()
            return True
        if ctrl and shift and keyval in (Gdk.KEY_z, Gdk.KEY_Z):
            self._redo_action()
            return True
        if ctrl and not shift and keyval in (Gdk.KEY_z, Gdk.KEY_Z):
            self._undo_action()
            return True
        if ctrl and not shift and keyval in (Gdk.KEY_y, Gdk.KEY_Y):
            self._redo_action()
            return True
        if keyval == Gdk.KEY_BackSpace:
            self.go_back()
            return True
        if keyval == Gdk.KEY_F2:
            self._prompt_rename()
            return True
        if keyval == Gdk.KEY_Delete:
            self._delete_selected(permanent=shift)
            return True
        if alt and keyval in (Gdk.KEY_Return, Gdk.KEY_KP_Enter):
            if self.current_uri == fs.COMPUTER_URI and self.selected_drive is not None:
                self._show_drive_properties(self.selected_drive)
            elif self.selected_entries:
                self._show_properties_dialog(self.selected_entries)
            return True
        if ctrl and keyval in (Gdk.KEY_c, Gdk.KEY_C):
            self._copy_selected(cut=False)
            return True
        if ctrl and keyval in (Gdk.KEY_x, Gdk.KEY_X):
            self._copy_selected(cut=True)
            return True
        if ctrl and keyval in (Gdk.KEY_v, Gdk.KEY_V):
            self._paste_here()
            return True
        if ctrl and keyval in (Gdk.KEY_a, Gdk.KEY_A):
            self._select_all()
            return True

        # Win7 800ms incremental type-ahead jump when file view has focus
        if (
            not ctrl
            and not alt
            and not (state & getattr(Gdk.ModifierType, "SUPER_MASK", 0))
            and self.current_uri != fs.COMPUTER_URI
            and self.filtered_entries
            and self._is_file_view_focused(focus)
        ):
            uc = Gdk.keyval_to_unicode(keyval)
            ch = chr(uc) if uc and uc >= 32 else ""
            if ch and ch.isprintable() and (ch != " " or bool(self._type_ahead.buffer)):
                items = [(self._entry_label(e), e.uri) for e in self.filtered_entries]
                cur_uri = self.selected_entries[0].uri if self.selected_entries else None
                hit_uri = self._type_ahead.push(ch, items, current_uri=cur_uri)
                if hit_uri:
                    self._select_and_scroll_to_uri(hit_uri)
                    self._rebuild_command_bar_left()
                    self._update_details_pane()
                    self._update_preview_pane()
                    return True
        return False

    def _is_file_view_focused(self, focus: Gtk.Widget | None) -> bool:
        if focus is None:
            return True
        for non_canvas in (
            getattr(self, "nav_scroll", None),
            getattr(self, "menu_bar", None),
            getattr(self, "command_bar", None),
            getattr(self, "addr_box", None),
            getattr(self, "search_entry", None),
        ):
            if non_canvas is not None:
                try:
                    if focus is non_canvas or focus.is_ancestor(non_canvas):
                        return False
                except Exception:
                    pass
        content_scroll = getattr(self, "content_scroll", None)
        if content_scroll is not None:
            try:
                if focus is content_scroll or focus.is_ancestor(content_scroll):
                    return True
            except Exception:
                pass
        return True

    def _on_lang_changed(self, *_args: Any) -> None:
        if self._destroyed:
            return
        self.i18n.refresh()
        self._apply_tooltips()
        self._rebuild_menu_bar()
        self.reload()


class Aero7ExplorerApp(Gtk.Application):
    def __init__(self) -> None:
        super().__init__(
            application_id=APP_ID,
            flags=Gio.ApplicationFlags.HANDLES_COMMAND_LINE,
        )
        self._css_loaded = False

    def _ensure_css(self) -> None:
        if self._css_loaded:
            return
        self._css_loaded = True
        css_path = Path(__file__).resolve().parent / "explorer.css"
        ensure_aero7_css(css_path if css_path.is_file() else None)
        if css_path.is_file():
            load_app_css(css_path)

    def do_activate(self) -> None:
        self._ensure_css()
        win = Aero7ExplorerWindow(self)
        win.present()

    def do_command_line(self, command_line: Gio.ApplicationCommandLine) -> int:
        self._ensure_css()
        argv = command_line.get_arguments()[1:]
        parsed = parse_explorer_cli_args(argv)

        win = Aero7ExplorerWindow(
            self,
            initial_uri=parsed["target_uri"],
            initial_view=parsed["view_mode"],
            show_preview=parsed["show_preview"],
            initial_select_uri=parsed["select_uri"],
        )
        if parsed["show_menu_bar"] and not win.show_menu_bar:
            win._toggle_menu_bar()
        if parsed["show_status_bar"] and not win.show_status_bar:
            win._toggle_status_bar()
        win.present()
        return 0


def main() -> int:
    app = Aero7ExplorerApp()
    return app.run(sys.argv)


if __name__ == "__main__":
    raise SystemExit(main())
