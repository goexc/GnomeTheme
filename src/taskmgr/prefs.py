#!/usr/bin/env python3
"""
Aero7 Task Manager - Atomic JSON Preference Persistence

Stores user preferences atomically in ~/.config/aero7-taskmgr/prefs.json
(honoring XDG_CONFIG_HOME when set) using zero third-party dependencies:
  - Window dimensions & maximized state
  - Compact ("Fewer details") vs Detailed mode
  - Active tab & optional default startup tab (processes / performance / startup / users / details / services)
  - Per-table column widths & per-table column visibility
  - Update speed (high / normal / low / paused)
  - Always on top, Minimize on use, Hide when minimized
  - Performance CPU view mode (overall / logical), Show kernel times, selected card
  - Processes grouping (group_by_type) and independent resource display units (mem/disk/net_as_percent)
"""

from __future__ import annotations

import dataclasses
import json
import os
import tempfile
from pathlib import Path
from typing import Any


PREFS_VERSION = 1
VALID_TABS = ("processes", "performance", "startup", "users", "details", "services")
VALID_SPEEDS = ("high", "normal", "low", "paused")
VALID_TABLES = ("processes", "startup", "users", "details", "services")
VALID_CPU_VIEWS = ("overall", "logical")


@dataclasses.dataclass
class TaskMgrPrefs:
    window_width: int = 940
    window_height: int = 640
    maximized: bool = False
    compact_mode: bool = False
    active_tab: str = "processes"
    default_tab: str = ""
    column_widths: dict[str, dict[str, int]] = dataclasses.field(default_factory=dict)
    column_visibility: dict[str, dict[str, bool]] = dataclasses.field(default_factory=dict)
    update_speed: str = "normal"
    always_on_top: bool = False
    minimize_on_use: bool = False
    hide_when_minimized: bool = False
    cpu_show_kernel: bool = False
    cpu_logical_view: bool = False
    group_by_type: bool = True
    mem_as_percent: bool = False
    disk_as_percent: bool = False
    net_as_percent: bool = False
    selected_perf_key: str = "cpu"

    def to_dict(self) -> dict[str, Any]:
        clean_cols: dict[str, dict[str, int]] = {}
        for tname, cmap in self.column_widths.items():
            if tname in VALID_TABLES and isinstance(cmap, dict):
                entry = {
                    str(k): _clamp_int(v, 40, 1600, 80)
                    for k, v in cmap.items()
                    if isinstance(k, str) and isinstance(v, (int, float))
                }
                if entry:
                    clean_cols[tname] = entry

        clean_vis: dict[str, dict[str, bool]] = {}
        for tname, vmap in self.column_visibility.items():
            if tname in VALID_TABLES and isinstance(vmap, dict):
                ventry = {
                    str(k): bool(v)
                    for k, v in vmap.items()
                    if isinstance(k, str) and isinstance(v, bool)
                }
                if ventry:
                    clean_vis[tname] = ventry

        return {
            "version": PREFS_VERSION,
            "window_width": _clamp_int(self.window_width, 360, 4096, 940),
            "window_height": _clamp_int(self.window_height, 240, 2560, 640),
            "maximized": bool(self.maximized),
            "compact_mode": bool(self.compact_mode),
            "active_tab": self.active_tab if self.active_tab in VALID_TABS else "processes",
            "default_tab": self.default_tab if self.default_tab in VALID_TABS else "",
            "column_widths": clean_cols,
            "column_visibility": clean_vis,
            "update_speed": self.update_speed if self.update_speed in VALID_SPEEDS else "normal",
            "always_on_top": bool(self.always_on_top),
            "minimize_on_use": bool(self.minimize_on_use),
            "hide_when_minimized": bool(self.hide_when_minimized),
            "cpu_show_kernel": bool(self.cpu_show_kernel),
            "cpu_view_mode": "logical" if self.cpu_logical_view else "overall",
            "group_by_type": bool(self.group_by_type),
            "mem_as_percent": bool(self.mem_as_percent),
            "disk_as_percent": bool(self.disk_as_percent),
            "net_as_percent": bool(self.net_as_percent),
            "selected_perf_key": str(self.selected_perf_key or "cpu"),
        }

    @classmethod
    def from_dict(cls, data: Any) -> "TaskMgrPrefs":
        if not isinstance(data, dict):
            return cls()

        active_tab = data.get("active_tab", "processes")
        if not isinstance(active_tab, str) or active_tab not in VALID_TABS:
            active_tab = "processes"

        raw_default_tab = data.get("default_tab", "")
        default_tab = raw_default_tab if isinstance(raw_default_tab, str) and raw_default_tab in VALID_TABS else ""

        speed = data.get("update_speed", "normal")
        if not isinstance(speed, str) or speed not in VALID_SPEEDS:
            speed = "normal"

        # Support both string "cpu_view_mode" ("overall"|"logical") and legacy bool "cpu_logical_view"
        cpu_view = data.get("cpu_view_mode")
        if isinstance(cpu_view, str) and cpu_view in VALID_CPU_VIEWS:
            cpu_logical = cpu_view == "logical"
        else:
            cpu_logical = _as_bool(data.get("cpu_logical_view"), False)

        raw_cols = data.get("column_widths")
        col_widths: dict[str, dict[str, int]] = {}
        if isinstance(raw_cols, dict):
            for tname, cmap in raw_cols.items():
                if tname in VALID_TABLES and isinstance(cmap, dict):
                    parsed: dict[str, int] = {}
                    for k, v in cmap.items():
                        if isinstance(k, str) and isinstance(v, (int, float)) and not isinstance(v, bool):
                            parsed[k] = _clamp_int(v, 40, 1600, 80)
                    if parsed:
                        col_widths[tname] = parsed

        raw_vis = data.get("column_visibility")
        col_visibility: dict[str, dict[str, bool]] = {}
        if isinstance(raw_vis, dict):
            for tname, vmap in raw_vis.items():
                if tname in VALID_TABLES and isinstance(vmap, dict):
                    vparsed: dict[str, bool] = {}
                    for k, v in vmap.items():
                        if isinstance(k, str) and isinstance(v, bool):
                            vparsed[k] = v
                    if vparsed:
                        col_visibility[tname] = vparsed

        sel_perf = data.get("selected_perf_key", "cpu")
        if not isinstance(sel_perf, str) or not sel_perf.strip():
            sel_perf = "cpu"

        return cls(
            window_width=_clamp_int(data.get("window_width"), 360, 4096, 940),
            window_height=_clamp_int(data.get("window_height"), 240, 2560, 640),
            maximized=_as_bool(data.get("maximized"), False),
            compact_mode=_as_bool(data.get("compact_mode"), False),
            active_tab=active_tab,
            default_tab=default_tab,
            column_widths=col_widths,
            column_visibility=col_visibility,
            update_speed=speed,
            always_on_top=_as_bool(data.get("always_on_top"), False),
            minimize_on_use=_as_bool(data.get("minimize_on_use"), False),
            hide_when_minimized=_as_bool(data.get("hide_when_minimized"), False),
            cpu_show_kernel=_as_bool(data.get("cpu_show_kernel"), False),
            cpu_logical_view=cpu_logical,
            group_by_type=_as_bool(data.get("group_by_type"), True),
            mem_as_percent=_as_bool(data.get("mem_as_percent"), False),
            disk_as_percent=_as_bool(data.get("disk_as_percent"), False),
            net_as_percent=_as_bool(data.get("net_as_percent"), False),
            selected_perf_key=sel_perf,
        )


def _clamp_int(val: Any, lo: int, hi: int, default: int) -> int:
    if isinstance(val, bool) or not isinstance(val, (int, float)):
        return default
    iv = int(round(val))
    return max(lo, min(hi, iv))


def _as_bool(val: Any, default: bool) -> bool:
    if isinstance(val, bool):
        return val
    return default


def default_prefs_path() -> Path:
    xdg = os.environ.get("XDG_CONFIG_HOME", "").strip()
    base = Path(xdg) if xdg else (Path.home() / ".config")
    return base / "aero7-taskmgr" / "prefs.json"


def load_prefs(path: Path | None = None) -> TaskMgrPrefs:
    target = path or default_prefs_path()
    try:
        raw = target.read_text(encoding="utf-8")
        if not raw.strip():
            return TaskMgrPrefs()
        return TaskMgrPrefs.from_dict(json.loads(raw))
    except Exception:
        return TaskMgrPrefs()


def save_prefs(prefs: TaskMgrPrefs, path: Path | None = None) -> bool:
    """Atomically write preferences JSON via temp file + fsync + os.replace."""
    target = path or default_prefs_path()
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
