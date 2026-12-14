"""Multi-dimensional window/app matching, global inheritance, and passthrough rules."""

from __future__ import annotations

from dataclasses import dataclass, field
import os
from typing import Any

from .gesture_model import Gesture, GestureIntent


@dataclass(frozen=True)
class WindowContext:
    """Snapshot of a window & pointer context (Contract 2.3)."""

    x: int = 0
    y: int = 0
    monitor: int = 0
    win_id: int = 0
    pid: int = 0
    app_id: str = ""
    wm_class: str = ""
    exe_path: str = ""
    display_name: str = ""
    icon_name: str = ""
    title: str = ""
    is_fullscreen: bool = False
    is_above: bool = False
    is_maximized: bool = False
    is_desktop: bool = False

    @classmethod
    def from_dict(cls, data: dict[str, Any] | None) -> WindowContext:
        if not isinstance(data, dict):
            return cls()
        return cls(
            x=int(data.get("x", 0) or 0),
            y=int(data.get("y", 0) or 0),
            monitor=int(data.get("monitor", 0) or 0),
            win_id=int(data.get("win_id", 0) or 0),
            pid=int(data.get("pid", 0) or 0),
            app_id=str(data.get("app_id") or ""),
            wm_class=str(data.get("wm_class") or ""),
            exe_path=str(data.get("exe_path") or ""),
            display_name=str(data.get("display_name") or ""),
            icon_name=str(data.get("icon_name") or ""),
            title=str(data.get("title") or ""),
            is_fullscreen=bool(data.get("is_fullscreen", False)),
            is_above=bool(data.get("is_above", False)),
            is_maximized=bool(data.get("is_maximized", False)),
            is_desktop=bool(data.get("is_desktop", False)),
        )

    def to_dict(self) -> dict[str, Any]:
        return {
            "x": self.x,
            "y": self.y,
            "monitor": self.monitor,
            "win_id": self.win_id,
            "pid": self.pid,
            "app_id": self.app_id,
            "wm_class": self.wm_class,
            "exe_path": self.exe_path,
            "display_name": self.display_name,
            "icon_name": self.icon_name,
            "title": self.title,
            "is_fullscreen": self.is_fullscreen,
            "is_above": self.is_above,
            "is_maximized": self.is_maximized,
            "is_desktop": self.is_desktop,
        }


@dataclass
class AppRule:
    """Compiled per-application gesture rule from gestures.json."""

    id: str
    name: str
    icon_name: str
    app_id: str
    wm_class: str
    exe_path: str
    enabled: bool = True
    inherit_global: bool = True
    intents: list[GestureIntent] = field(default_factory=list)
    _intent_index: dict[tuple[int, tuple[int, ...], int], GestureIntent] = field(
        default_factory=dict, init=False, repr=False
    )

    def __post_init__(self) -> None:
        self._intent_index = {}
        for intent in self.intents:
            key = intent.gesture.canonical_key()
            if key not in self._intent_index:
                self._intent_index[key] = intent

    def lookup(self, gesture: Gesture) -> GestureIntent | None:
        return self._intent_index.get(gesture.canonical_key())


def _norm_app_id(value: str) -> str:
    s = value.strip().lower()
    if s.endswith(".desktop"):
        s = s[:-8]
    return s


def _norm_path(value: str) -> str:
    s = value.strip()
    if not s:
        return ""
    if "/" in s or "\\" in s:
        return os.path.normpath(s).replace("\\", "/").lower()
    return s.lower()


def _match_score(rule: AppRule, ctx: WindowContext) -> int:
    """Return specificity score for matching an AppRule against a WindowContext.

    Priority order:
      300: exact app_id match (ignoring optional '.desktop' suffix)
      200: exact full exe_path match
      150: exact wm_class match (case-insensitive)
      100: exe_path basename match (case-insensitive)
        0: no match
    """
    best = 0

    if rule.app_id and ctx.app_id:
        if _norm_app_id(rule.app_id) == _norm_app_id(ctx.app_id):
            best = max(best, 300)

    if rule.exe_path and ctx.exe_path:
        r_exe = _norm_path(rule.exe_path)
        c_exe = _norm_path(ctx.exe_path)
        if "/" in r_exe:
            if r_exe == c_exe:
                best = max(best, 200)
        else:
            c_base = os.path.basename(c_exe)
            if r_exe == c_base:
                best = max(best, 100)

    if rule.wm_class and ctx.wm_class:
        if rule.wm_class.strip().lower() == ctx.wm_class.strip().lower():
            best = max(best, 150)

    return best


class ContextMatcher:
    """Resolves active app rule, intent bindings, and inputd passthrough state."""

    def __init__(self, gestures_data: dict[str, Any], config_data: dict[str, Any]) -> None:
        self._global_enabled: bool = True
        self._global_intents: list[GestureIntent] = []
        self._global_index: dict[tuple[int, tuple[int, ...], int], GestureIntent] = {}
        self._apps: list[AppRule] = []
        self._disable_in_fullscreen: bool = False
        self.reload(gestures_data, config_data)

    def reload(self, gestures_data: dict[str, Any], config_data: dict[str, Any]) -> None:
        """Rebuild compiled matching indices from validated gestures and config dicts."""
        self._disable_in_fullscreen = bool(config_data.get("disable_in_fullscreen", False))

        g_sec = gestures_data.get("global", {}) if isinstance(gestures_data, dict) else {}
        self._global_enabled = bool(g_sec.get("enabled", True))
        self._global_intents = []
        self._global_index = {}
        for idx, raw_intent in enumerate(g_sec.get("intents", [])):
            intent = GestureIntent.from_dict(raw_intent, fallback_id=f"global-{idx}")
            self._global_intents.append(intent)
            key = intent.gesture.canonical_key()
            if key not in self._global_index:
                self._global_index[key] = intent

        self._apps = []
        for idx, raw_app in enumerate(gestures_data.get("apps", [])):
            if not isinstance(raw_app, dict):
                continue
            match_d = raw_app.get("match") if isinstance(raw_app.get("match"), dict) else {}
            intents = [
                GestureIntent.from_dict(ri, fallback_id=f"app-{idx}-{j}")
                for j, ri in enumerate(raw_app.get("intents", []))
            ]
            self._apps.append(
                AppRule(
                    id=str(raw_app.get("id") or f"app-{idx}"),
                    name=str(raw_app.get("name") or f"App {idx + 1}"),
                    icon_name=str(raw_app.get("icon_name") or ""),
                    app_id=str(match_d.get("app_id") or ""),
                    wm_class=str(match_d.get("wm_class") or ""),
                    exe_path=str(match_d.get("exe_path") or ""),
                    enabled=bool(raw_app.get("enabled", True)),
                    inherit_global=bool(raw_app.get("inherit_global", True)),
                    intents=intents,
                )
            )

    @property
    def global_enabled(self) -> bool:
        return self._global_enabled

    @property
    def global_intents(self) -> list[GestureIntent]:
        return list(self._global_intents)

    @property
    def app_rules(self) -> list[AppRule]:
        return list(self._apps)

    def match_app(self, ctx: WindowContext | None) -> AppRule | None:
        """Find the highest-priority AppRule matching the given WindowContext."""
        if ctx is None:
            return None
        best_rule: AppRule | None = None
        best_score = 0
        for rule in self._apps:
            score = _match_score(rule, ctx)
            if score > best_score:
                best_score = score
                best_rule = rule
        return best_rule

    def compute_passthrough_state(
        self,
        ctx: WindowContext | None,
        *,
        paused: bool = False,
        screen_locked: bool = False,
        capture_mode: bool = False,
    ) -> tuple[bool, bool, str]:
        """Compute (paused, passthrough, reason) for Contract 1.3 'state' message.

        Priority:
          1. screen_locked -> passthrough=True, reason="locked"
          2. capture_mode  -> passthrough=False, reason="capture_ui"
          3. paused        -> paused=True, passthrough=True, reason="paused"
          4. blacklisted   -> passthrough=True, reason="blacklisted"
          5. fullscreen    -> passthrough=True, reason="fullscreen"
          6. normal        -> passthrough=False, reason="ok"
        """
        if screen_locked:
            return (False, True, "locked")
        if capture_mode:
            return (False, False, "capture_ui")
        if paused:
            return (True, True, "paused")

        if ctx is not None:
            app_rule = self.match_app(ctx)
            if app_rule is not None and not app_rule.enabled:
                return (False, True, "blacklisted")
            if self._disable_in_fullscreen and ctx.is_fullscreen:
                return (False, True, "fullscreen")
            if app_rule is None and not self._global_enabled:
                return (False, True, "blacklisted")
        elif not self._global_enabled:
            return (False, True, "blacklisted")

        return (False, False, "ok")

    def resolve_intent(
        self,
        gesture: Gesture,
        ctx: WindowContext | None,
    ) -> GestureIntent | None:
        """Look up the winning GestureIntent for a gesture under the given context."""
        if ctx is not None and self._disable_in_fullscreen and ctx.is_fullscreen:
            return None

        app_rule = self.match_app(ctx)
        if app_rule is not None:
            if not app_rule.enabled:
                return None
            hit = app_rule.lookup(gesture)
            if hit is not None:
                return hit
            if not app_rule.inherit_global:
                return None

        if self._global_enabled:
            return self._global_index.get(gesture.canonical_key())
        return None
