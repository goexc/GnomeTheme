"""Native Linux JSON configuration store (Schema v1, Contract 4).

Manages $XDG_CONFIG_HOME/wgestures-linux/{config,gestures}.json with atomic
Unix-LF writes, missing-field defaults completion, and schema validation.
"""

from __future__ import annotations

from contextlib import contextmanager
import copy
import json
import logging
import os
import re
import tempfile
import threading
import time
from pathlib import Path
from typing import Any, Iterator

try:
    import fcntl as _fcntl
except ImportError:  # Windows unit tests
    _fcntl = None  # type: ignore[assignment]

try:
    import msvcrt as _msvcrt
except ImportError:
    _msvcrt = None  # type: ignore[assignment]

_FALLBACK_LOCK_GUARD = threading.Lock()
_FALLBACK_LOCKS: dict[str, threading.RLock] = {}

from .defaults import build_default_gestures
from .i18n import DEFAULT_LANGUAGE, normalize_language

logger = logging.getLogger(__name__)

SCHEMA_VERSION = 1
HEX_COLOR_RE = re.compile(r"^#(?:[0-9A-Fa-f]{6}|[0-9A-Fa-f]{8})$")

HOT_CORNER_KEYS: tuple[str, ...] = ("left_bottom", "left_top", "right_top", "right_bottom")
RUB_EDGE_KEYS: tuple[str, ...] = ("left", "top", "right", "bottom")

VALID_COMMAND_TYPES: frozenset[str] = frozenset({
    "hotkey",
    "send_text",
    "window_control",
    "task_switcher",
    "audio_volume",
    "web_search",
    "goto_url",
    "open_file",
    "cmd",
    "lua_script",
    "pause",
    "do_nothing",
})


def default_config() -> dict[str, Any]:
    """Return a fresh copy of Contract 4.1 default config.json."""
    return {
        "schema_version": SCHEMA_VERSION,
        "language": DEFAULT_LANGUAGE,
        "first_run": True,
        "auto_start": True,
        "tray_icon_visible": True,
        "trigger_buttons": 15,
        "enable_super_trigger": False,
        "enable_8_dir": True,
        "max_gesture_steps": 12,
        "initial_valid_move": 5,
        "effective_move": 20,
        "step_size": 3,
        "initial_stay_timeout": True,
        "initial_stay_timeout_ms": 200,
        "stay_timeout": False,
        "stay_timeout_ms": 500,
        "perform_normal_on_timeout": False,
        "prefer_cursor_window": True,
        "disable_in_fullscreen": False,
        "enable_hot_corners": True,
        "enable_rub_edges": True,
        "override_gnome_top_left_corner": False,
        "pause_hotkey": {"mods": ["ctrl", "alt", "shift"], "key": "W"},
        "view": {
            "show_path": True,
            "show_command_name": True,
            "fade_out": True,
            "main_path_color": "#27D9F8",
            "middle_btn_path_color": "#2DDD00",
            "x_btn_path_color": "#FF8040",
            "unrecognized_path_color": "#667999",
            "path_border_color": "#FFFFFF",
            "path_width": 4.0,
            "path_border_width": 2.0,
            "path_shadow_width": 4.0,
        },
    }


def resolve_config_dir(override: str | os.PathLike[str] | None = None) -> Path:
    """Resolve configuration directory ($WGESTURES_CONFIG_DIR or $XDG_CONFIG_HOME/wgestures-linux)."""
    if override is not None:
        return Path(override).expanduser()
    env_override = os.environ.get("WGESTURES_CONFIG_DIR")
    if env_override:
        return Path(env_override).expanduser()
    xdg = os.environ.get("XDG_CONFIG_HOME")
    if xdg:
        return Path(xdg).expanduser() / "wgestures-linux"
    return Path.home() / ".config" / "wgestures-linux"


def _clamp_int(value: Any, default: int, lo: int, hi: int) -> int:
    try:
        num = int(value)
    except (TypeError, ValueError):
        return default
    return max(lo, min(hi, num))


def _clamp_float(value: Any, default: float, lo: float, hi: float) -> float:
    try:
        num = float(value)
    except (TypeError, ValueError):
        return default
    return max(lo, min(hi, num))


def _valid_color(value: Any, default: str) -> str:
    if isinstance(value, str) and HEX_COLOR_RE.match(value.strip()):
        return value.strip().upper()
    return default


def validate_config(raw: Any) -> dict[str, Any]:
    """Validate and normalize a config.json dict, filling any missing fields."""
    base = default_config()
    if not isinstance(raw, dict):
        return base

    out = copy.deepcopy(base)
    out["schema_version"] = SCHEMA_VERSION
    out["language"] = normalize_language(str(raw.get("language", base["language"])))

    for bool_key in (
        "first_run",
        "auto_start",
        "tray_icon_visible",
        "enable_super_trigger",
        "enable_8_dir",
        "initial_stay_timeout",
        "stay_timeout",
        "perform_normal_on_timeout",
        "prefer_cursor_window",
        "disable_in_fullscreen",
        "enable_hot_corners",
        "enable_rub_edges",
        "override_gnome_top_left_corner",
    ):
        if bool_key in raw:
            out[bool_key] = bool(raw[bool_key])

    out["trigger_buttons"] = _clamp_int(raw.get("trigger_buttons"), 15, 0, 31)
    out["max_gesture_steps"] = _clamp_int(raw.get("max_gesture_steps"), 12, 1, 32)
    out["initial_valid_move"] = _clamp_int(raw.get("initial_valid_move"), 5, 1, 200)
    out["effective_move"] = _clamp_int(raw.get("effective_move"), 20, 5, 300)
    out["step_size"] = _clamp_int(raw.get("step_size"), 3, 1, 50)
    out["initial_stay_timeout_ms"] = _clamp_int(raw.get("initial_stay_timeout_ms"), 200, 50, 5000)
    out["stay_timeout_ms"] = _clamp_int(raw.get("stay_timeout_ms"), 500, 100, 10000)

    raw_hotkey = raw.get("pause_hotkey")
    if isinstance(raw_hotkey, dict):
        mods_raw = raw_hotkey.get("mods", ["ctrl", "alt", "shift"])
        mods = [str(m).strip().lower() for m in mods_raw if isinstance(m, str) and m.strip()] if isinstance(mods_raw, list) else ["ctrl", "alt", "shift"]
        key = str(raw_hotkey.get("key", "W")).strip() or "W"
        out["pause_hotkey"] = {"mods": mods, "key": key}

    raw_view = raw.get("view")
    if isinstance(raw_view, dict):
        vbase = base["view"]
        vout = out["view"]
        for bk in ("show_path", "show_command_name", "fade_out"):
            if bk in raw_view:
                vout[bk] = bool(raw_view[bk])
        for ck in (
            "main_path_color",
            "middle_btn_path_color",
            "x_btn_path_color",
            "unrecognized_path_color",
            "path_border_color",
        ):
            vout[ck] = _valid_color(raw_view.get(ck), vbase[ck])
        vout["path_width"] = _clamp_float(raw_view.get("path_width"), vbase["path_width"], 1.0, 20.0)
        vout["path_border_width"] = _clamp_float(raw_view.get("path_border_width"), vbase["path_border_width"], 0.0, 12.0)
        vout["path_shadow_width"] = _clamp_float(raw_view.get("path_shadow_width"), vbase["path_shadow_width"], 0.0, 24.0)

    return out


def _normalize_command_dict(raw: Any) -> dict[str, Any]:
    if not isinstance(raw, dict):
        return {"type": "do_nothing"}
    cmd_type = str(raw.get("type", "do_nothing")).strip()
    if cmd_type not in VALID_COMMAND_TYPES:
        return {"type": "do_nothing"}
    out = dict(raw)
    out["type"] = cmd_type
    return out


def _normalize_intent_list(raw_list: Any, prefix: str) -> list[dict[str, Any]]:
    if not isinstance(raw_list, list):
        return []
    result: list[dict[str, Any]] = []
    for idx, item in enumerate(raw_list):
        if not isinstance(item, dict):
            continue
        raw_g = item.get("gesture")
        if not isinstance(raw_g, dict):
            continue
        btn = _clamp_int(raw_g.get("button"), 1, 0, 31)
        dirs_raw = raw_g.get("dirs", [])
        dirs = [
            int(d)
            for d in (dirs_raw if isinstance(dirs_raw, list) else [])
            if isinstance(d, (int, float)) and 0 <= int(d) <= 7
        ]
        mod = _clamp_int(raw_g.get("modifier"), 0, 0, 127)
        result.append({
            "id": str(item.get("id") or f"{prefix}-{idx}"),
            "name": str(item.get("name") or ""),
            "gesture": {"button": btn, "dirs": dirs, "modifier": mod},
            "execute_on_modifier": bool(item.get("execute_on_modifier", False)),
            "command": _normalize_command_dict(item.get("command")),
        })
    return result


def validate_gestures(raw: Any, lang: str = DEFAULT_LANGUAGE) -> dict[str, Any]:
    """Validate and normalize a gestures.json dict, filling missing sections."""
    defaults = build_default_gestures(lang)
    if not isinstance(raw, dict):
        return defaults

    raw_global = raw.get("global")
    if isinstance(raw_global, dict):
        global_section = {
            "enabled": bool(raw_global.get("enabled", True)),
            "intents": _normalize_intent_list(raw_global.get("intents", []), "global"),
        }
    else:
        global_section = defaults["global"]

    apps_section: list[dict[str, Any]] = []
    raw_apps = raw.get("apps")
    if isinstance(raw_apps, list):
        for idx, app_item in enumerate(raw_apps):
            if not isinstance(app_item, dict):
                continue
            raw_match = app_item.get("match")
            match_dict = raw_match if isinstance(raw_match, dict) else {}
            apps_section.append({
                "id": str(app_item.get("id") or f"app-{idx}"),
                "name": str(app_item.get("name") or f"App {idx + 1}"),
                "icon_name": str(app_item.get("icon_name") or ""),
                "match": {
                    "app_id": str(match_dict.get("app_id") or ""),
                    "wm_class": str(match_dict.get("wm_class") or ""),
                    "exe_path": str(match_dict.get("exe_path") or ""),
                },
                "enabled": bool(app_item.get("enabled", True)),
                "inherit_global": bool(app_item.get("inherit_global", True)),
                "intents": _normalize_intent_list(app_item.get("intents", []), f"app-{idx}"),
            })
    elif raw_apps is None:
        apps_section = defaults["apps"]

    raw_hc = raw.get("hot_corners") if isinstance(raw.get("hot_corners"), dict) else {}
    hot_corners: dict[str, dict[str, Any]] = {}
    for key in HOT_CORNER_KEYS:
        if key in raw_hc:
            hot_corners[key] = _normalize_command_dict(raw_hc[key])
        else:
            hot_corners[key] = {"type": "do_nothing"}

    raw_re = raw.get("rub_edges") if isinstance(raw.get("rub_edges"), dict) else {}
    rub_edges: dict[str, dict[str, Any]] = {}
    for key in RUB_EDGE_KEYS:
        if key in raw_re:
            rub_edges[key] = _normalize_command_dict(raw_re[key])
        else:
            rub_edges[key] = {"type": "do_nothing"}

    return {
        "schema_version": SCHEMA_VERSION,
        "global": global_section,
        "apps": apps_section,
        "hot_corners": hot_corners,
        "rub_edges": rub_edges,
    }


@contextmanager
def config_file_lock(config_dir: Path, exclusive: bool = True) -> Iterator[None]:
    """Acquire an inter-process POSIX flock (with safe Windows thread-lock fallback) on config_dir."""
    config_dir.mkdir(parents=True, exist_ok=True)
    lock_path = config_dir / ".config.lock"
    key = str(lock_path.resolve())
    with _FALLBACK_LOCK_GUARD:
        tlock = _FALLBACK_LOCKS.setdefault(key, threading.RLock())

    with tlock:
        if _fcntl is not None:
            fh = open(lock_path, "a+b")
            try:
                mode = _fcntl.LOCK_EX if exclusive else _fcntl.LOCK_SH
                _fcntl.flock(fh.fileno(), mode)
                try:
                    yield
                finally:
                    try:
                        _fcntl.flock(fh.fileno(), _fcntl.LOCK_UN)
                    except OSError:
                        pass
            finally:
                fh.close()
            return

        if _msvcrt is not None:
            fh = open(lock_path, "a+b")
            try:
                if fh.tell() == 0:
                    fh.write(b"\0")
                    fh.flush()
                fh.seek(0)
                _msvcrt.locking(fh.fileno(), _msvcrt.LK_LOCK, 1)
                try:
                    yield
                finally:
                    try:
                        fh.seek(0)
                        _msvcrt.locking(fh.fileno(), _msvcrt.LK_UNLCK, 1)
                    except OSError:
                        pass
            finally:
                fh.close()
            return

        yield


def atomic_write_json(path: Path, data: dict[str, Any]) -> None:
    """Atomically write JSON with UTF-8 encoding, Unix LF newlines, and flock serialization."""
    path.parent.mkdir(parents=True, exist_ok=True)
    serialized = json.dumps(data, ensure_ascii=False, indent=2) + "\n"
    payload = serialized.replace("\r\n", "\n").encode("utf-8")

    with config_file_lock(path.parent, exclusive=True):
        fd, tmp_name = tempfile.mkstemp(prefix=f".{path.name}.", suffix=".tmp", dir=str(path.parent))
        tmp_path = Path(tmp_name)
        try:
            with os.fdopen(fd, "wb") as fh:
                fh.write(payload)
                fh.flush()
                os.fsync(fh.fileno())
            os.replace(tmp_path, path)
        except Exception:
            try:
                tmp_path.unlink(missing_ok=True)
            except OSError:
                pass
            raise


class ConfigStore:
    """Loads, validates, persists, and resets config.json and gestures.json."""

    def __init__(self, config_dir: str | os.PathLike[str] | None = None) -> None:
        self.config_dir = resolve_config_dir(config_dir)
        self.config_path = self.config_dir / "config.json"
        self.gestures_path = self.config_dir / "gestures.json"
        self.config: dict[str, Any] = default_config()
        self.gestures: dict[str, Any] = build_default_gestures(self.config["language"])

    def _backup_corrupt(self, path: Path) -> None:
        try:
            backup = path.with_suffix(f"{path.suffix}.corrupt.{int(time.time())}")
            os.replace(path, backup)
            logger.warning("Backed up corrupt config file %s -> %s", path, backup)
        except OSError as exc:
            logger.warning("Failed to back up corrupt config %s: %s", path, exc)

    def _read_json_file(self, path: Path) -> Any | None:
        if not path.exists():
            return None
        try:
            with config_file_lock(path.parent, exclusive=False):
                if not path.exists():
                    return None
                text = path.read_text(encoding="utf-8")
            return json.loads(text)
        except (OSError, json.JSONDecodeError) as exc:
            logger.error("Failed to read/parse %s: %s", path, exc)
            self._backup_corrupt(path)
            return None

    def load(self, create_missing: bool = True) -> tuple[dict[str, Any], dict[str, Any]]:
        """Load and validate both config.json and gestures.json; write defaults if missing."""
        raw_cfg = self._read_json_file(self.config_path)
        if raw_cfg is None:
            self.config = default_config()
            if create_missing:
                atomic_write_json(self.config_path, self.config)
        else:
            self.config = validate_config(raw_cfg)

        lang = self.config["language"]
        raw_gestures = self._read_json_file(self.gestures_path)
        if raw_gestures is None:
            self.gestures = build_default_gestures(lang)
            if create_missing:
                atomic_write_json(self.gestures_path, self.gestures)
        else:
            self.gestures = validate_gestures(raw_gestures, lang=lang)

        return self.config, self.gestures

    def save_config(self, cfg: dict[str, Any] | None = None) -> dict[str, Any]:
        if cfg is not None:
            self.config = validate_config(cfg)
        atomic_write_json(self.config_path, self.config)
        return self.config

    def save_gestures(self, gestures: dict[str, Any] | None = None) -> dict[str, Any]:
        if gestures is not None:
            self.gestures = validate_gestures(gestures, lang=self.config["language"])
        atomic_write_json(self.gestures_path, self.gestures)
        return self.gestures

    def reset_default_gestures(self) -> dict[str, Any]:
        """Restore out-of-the-box Linux default gestures in the active language."""
        self.gestures = build_default_gestures(self.config["language"])
        atomic_write_json(self.gestures_path, self.gestures)
        return self.gestures

    def build_inputd_config(self, left_handed: bool = False) -> dict[str, Any]:
        """Build Contract 1.3 'config' message payload for wgestures-inputd."""
        c = self.config
        trigger_mask = int(c["trigger_buttons"])
        if c["enable_super_trigger"]:
            trigger_mask |= 16
        else:
            trigger_mask &= ~16
        return {
            "type": "config",
            "trigger_mask": trigger_mask,
            "enable_super_trigger": bool(c["enable_super_trigger"]),
            "initial_valid_move": int(c["initial_valid_move"]),
            "initial_stay_timeout": bool(c["initial_stay_timeout"]),
            "initial_stay_timeout_ms": int(c["initial_stay_timeout_ms"]),
            "stay_timeout": bool(c["stay_timeout"]),
            "stay_timeout_ms": int(c["stay_timeout_ms"]),
            "perform_normal_on_timeout": bool(c["perform_normal_on_timeout"]),
            "left_handed": bool(left_handed),
            "pause_hotkey": dict(c["pause_hotkey"]),
        }

    def build_hotzone_config(self) -> dict[str, Any]:
        """Build Contract 2.1 SetHotZoneConfig JSON payload for ShellBridge."""
        c = self.config
        hc = self.gestures.get("hot_corners", {})
        re_map = self.gestures.get("rub_edges", {})
        active_corners = [
            k for k in HOT_CORNER_KEYS
            if isinstance(hc.get(k), dict) and hc[k].get("type", "do_nothing") != "do_nothing"
        ]
        active_edges = [
            k for k in RUB_EDGE_KEYS
            if isinstance(re_map.get(k), dict) and re_map[k].get("type", "do_nothing") != "do_nothing"
        ]
        return {
            "enable_hot_corners": bool(c["enable_hot_corners"]),
            "enable_rub_edges": bool(c["enable_rub_edges"]),
            "active_corners": active_corners,
            "active_edges": active_edges,
            "disable_in_fullscreen": bool(c["disable_in_fullscreen"]),
            "override_gnome_top_left": bool(c["override_gnome_top_left_corner"]),
        }
