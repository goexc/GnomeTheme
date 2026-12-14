"""4/8-direction gesture recognition state machine, modifier handling, and capture mode.

Implements FEATURE_SPEC.md §1.2 and ROADMAP M1.2.
"""

from __future__ import annotations

from dataclasses import dataclass
import math
from typing import Any

from .context_matcher import ContextMatcher, WindowContext
from .gesture_model import (
    Gesture,
    GestureDir,
    GestureIntent,
    GestureModifier,
    TriggerButton,
    canonical_trigger_button,
)
from .i18n import DEFAULT_LANGUAGE, tr


def vector_to_direction(dx: float, dy: float, enable_8_dir: bool = True) -> GestureDir:
    """Convert a screen-space vector (dx, dy) (Y-down) into a GestureDir.

    In 4-direction mode: 90-degree quadrants (±45°).
    In 8-direction mode: ±26° cardinal sectors, ±19° diagonal sectors
    (per FEATURE_SPEC.md §1.2 to prevent accidental diagonal misclassifications).
    """
    angle = math.degrees(math.atan2(-dy, dx))  # [-180, 180], +90=Up, 0=Right, -90=Down

    if not enable_8_dir:
        if -45.0 <= angle < 45.0:
            return GestureDir.RIGHT
        if 45.0 <= angle < 135.0:
            return GestureDir.UP
        if -135.0 <= angle < -45.0:
            return GestureDir.DOWN
        return GestureDir.LEFT

    # 8-direction mode: cardinal ±26°, diagonal ±19° (4*52 + 4*38 = 360°)
    if -26.0 <= angle <= 26.0:
        return GestureDir.RIGHT
    if 26.0 < angle < 64.0:
        return GestureDir.RIGHT_UP
    if 64.0 <= angle <= 116.0:
        return GestureDir.UP
    if 116.0 < angle < 154.0:
        return GestureDir.LEFT_UP
    if angle >= 154.0 or angle <= -154.0:
        return GestureDir.LEFT
    if -154.0 < angle < -116.0:
        return GestureDir.LEFT_DOWN
    if -116.0 <= angle <= -64.0:
        return GestureDir.DOWN
    return GestureDir.RIGHT_DOWN


def color_for_trigger(button: int, view_cfg: dict[str, Any]) -> str:
    """Select recognized trail color for the given trigger button."""
    canon = canonical_trigger_button(button)
    if canon == int(TriggerButton.MIDDLE):
        return str(view_cfg.get("middle_btn_path_color", "#2DDD00"))
    if canon in (int(TriggerButton.X1), int(TriggerButton.X2)):
        return str(view_cfg.get("x_btn_path_color", "#FF8040"))
    return str(view_cfg.get("main_path_color", "#27D9F8"))


@dataclass
class GestureSessionInfo:
    """Snapshot of the active/completed gesture passed to command execution."""

    button: int
    dirs: tuple[int, ...]
    modifier: int
    start_x: int
    start_y: int
    end_x: int
    end_y: int
    window: WindowContext


class GestureParserCallbacks:
    """Hook interface implemented by the daemon app (or mocked in unit tests)."""

    def on_trail_begin(self, options: dict[str, Any]) -> None:
        pass

    def on_trail_feedback(self, feedback: dict[str, Any]) -> None:
        pass

    def on_trail_end(self, fade_out: bool, flash_accent: bool) -> None:
        pass

    def on_execute_intent(self, intent: GestureIntent, session: GestureSessionInfo) -> None:
        pass

    def on_modifiers_aware_check(self, intent: GestureIntent) -> bool:
        """Return True if the intent's command implements ModifiersAware lifecycle."""
        cmd_type = intent.command.get("type", "")
        if cmd_type in ("task_switcher", "audio_volume"):
            return True
        if cmd_type == "lua_script" and bool(intent.command.get("handle_modifiers", False)):
            return True
        return False

    def on_modifiers_recognized(self, intent: GestureIntent, session: GestureSessionInfo) -> None:
        pass

    def on_modifiers_event(self, intent: GestureIntent, modifier: int, session: GestureSessionInfo) -> None:
        pass

    def on_modifiers_ended(self, intent: GestureIntent, session: GestureSessionInfo) -> None:
        pass

    def on_gesture_captured(self, gesture: Gesture) -> None:
        pass


class GestureParser:
    """Stateful gesture recognizer driven by inputd events + ShellBridge StrokeSample."""

    def __init__(
        self,
        matcher: ContextMatcher,
        config: dict[str, Any],
        callbacks: GestureParserCallbacks | None = None,
    ) -> None:
        self.matcher = matcher
        self.config = config
        self.callbacks = callbacks or GestureParserCallbacks()

        # Mode flags
        self._capture_mode: bool = False

        # Per-gesture transient state
        self._trigger_down: bool = False
        self._tracking: bool = False
        self._button: int = 0
        self._dirs: list[int] = []
        self._pending_modifier: int = 0
        self._start_x: int = 0
        self._start_y: int = 0
        self._end_x: int = 0
        self._end_y: int = 0
        self._ref_x: float = 0.0
        self._ref_y: float = 0.0
        self._last_sample_x: float = 0.0
        self._last_sample_y: float = 0.0
        self._has_origin: bool = False
        self._window_ctx: WindowContext = WindowContext()

        # Modifier-execution tracking
        self._executed_during_gesture: bool = False
        self._active_mod_intent: GestureIntent | None = None
        self._last_feedback_sig: tuple[Any, ...] | None = None

    @property
    def capture_mode(self) -> bool:
        return self._capture_mode

    @property
    def is_tracking(self) -> bool:
        return self._tracking

    @property
    def current_dirs(self) -> tuple[int, ...]:
        return tuple(self._dirs)

    def update_config(self, config: dict[str, Any]) -> None:
        self.config = config

    def set_capture_mode(self, enabled: bool) -> None:
        self._capture_mode = bool(enabled)
        if self._tracking:
            self.abort(fade_out=False)

    def _reset_session(self) -> None:
        self._trigger_down = False
        self._tracking = False
        self._button = 0
        self._dirs.clear()
        self._pending_modifier = 0
        self._has_origin = False
        self._executed_during_gesture = False
        self._active_mod_intent = None
        self._last_feedback_sig = None

    def _make_session(self, modifier: int | None = None) -> GestureSessionInfo:
        return GestureSessionInfo(
            button=self._button,
            dirs=tuple(self._dirs),
            modifier=self._pending_modifier if modifier is None else int(modifier),
            start_x=self._start_x,
            start_y=self._start_y,
            end_x=self._end_x,
            end_y=self._end_y,
            window=self._window_ctx,
        )

    def _view_cfg(self) -> dict[str, Any]:
        view = self.config.get("view")
        return view if isinstance(view, dict) else {}

    def _lang(self) -> str:
        return str(self.config.get("language", DEFAULT_LANGUAGE))

    def _begin_tracking(self, btn: int, window_ctx: WindowContext | None = None) -> None:
        if self._tracking:
            return
        self._tracking = True
        self._trigger_down = True
        self._button = int(btn)
        if window_ctx is not None:
            self._window_ctx = window_ctx
            if not self._has_origin and (window_ctx.x != 0 or window_ctx.y != 0):
                self._start_x = window_ctx.x
                self._start_y = window_ctx.y
                self._end_x = window_ctx.x
                self._end_y = window_ctx.y
                self._ref_x = float(window_ctx.x)
                self._ref_y = float(window_ctx.y)
                self._last_sample_x = float(window_ctx.x)
                self._last_sample_y = float(window_ctx.y)
                self._has_origin = True

        view = self._view_cfg()
        initial_color = (
            color_for_trigger(self._button, view)
            if self._capture_mode
            else str(view.get("unrecognized_path_color", "#667999"))
        )
        options = {
            "color": initial_color,
            "border_color": str(view.get("path_border_color", "#FFFFFF")),
            "width": float(view.get("path_width", 4.0)),
            "show_path": bool(view.get("show_path", True)),
            "show_label": bool(view.get("show_command_name", True)),
            "fade_out": bool(view.get("fade_out", True)),
            "start_x": int(self._start_x),
            "start_y": int(self._start_y),
        }
        self.callbacks.on_trail_begin(options)

    def _emit_feedback(
        self,
        *,
        gesture: Gesture,
        intent: GestureIntent | None,
        status_text: str = "",
    ) -> None:
        view = self._view_cfg()
        accent = color_for_trigger(self._button, view)
        if self._capture_mode:
            feedback = {
                "color": accent,
                "label": tr("status.recording", self._lang()),
                "mnemonic": gesture.mnemonic(),
                "recognized": True,
                "status_text": status_text,
                "accent_color": accent,
            }
        elif intent is not None:
            feedback = {
                "color": accent,
                "label": intent.name,
                "mnemonic": gesture.mnemonic(),
                "recognized": True,
                "status_text": status_text,
                "accent_color": accent,
            }
        else:
            unrec = str(view.get("unrecognized_path_color", "#667999"))
            feedback = {
                "color": unrec,
                "label": "",
                "mnemonic": gesture.mnemonic(),
                "recognized": False,
                "status_text": status_text,
                "accent_color": accent,
            }

        sig = (
            feedback["color"],
            feedback["label"],
            feedback["mnemonic"],
            feedback["recognized"],
            feedback["status_text"],
        )
        if sig != self._last_feedback_sig:
            self._last_feedback_sig = sig
            self.callbacks.on_trail_feedback(feedback)

    def on_trigger_down(self, btn: int, window_ctx: WindowContext) -> None:
        """Handle inputd trigger_down (trigger withheld, not yet tracking trail)."""
        if self._tracking:
            self.abort(fade_out=False)
        self._reset_session()
        self._trigger_down = True
        self._button = int(btn)
        self._window_ctx = window_ctx
        self._start_x = window_ctx.x
        self._start_y = window_ctx.y
        self._end_x = window_ctx.x
        self._end_y = window_ctx.y
        self._ref_x = float(window_ctx.x)
        self._ref_y = float(window_ctx.y)
        self._last_sample_x = float(window_ctx.x)
        self._last_sample_y = float(window_ctx.y)
        self._has_origin = window_ctx.x != 0 or window_ctx.y != 0

    def on_gesture_start(self, btn: int, window_ctx: WindowContext | None = None) -> None:
        """Handle inputd gesture_start (exceeded initial_valid_move)."""
        if not self._trigger_down:
            self._reset_session()
        self._begin_tracking(btn, window_ctx=window_ctx)
        if self._capture_mode:
            g = Gesture(button=self._button, dirs=tuple(self._dirs), modifier=self._pending_modifier)
            self._emit_feedback(gesture=g, intent=None)

    def on_point(self, x: int, y: int, ts_ms: int = 0) -> None:
        """Handle ShellBridge StrokeSample(x, y, ts_ms) during active tracking."""
        _ = ts_ms
        if not self._tracking:
            return

        self._end_x = int(x)
        self._end_y = int(y)

        # Once a ModifiersAware session (e.g. AudioVolume / TaskSwitcher) is active,
        # freeze direction recognition so small hand jitter during scrolling never alters dirs.
        if self._active_mod_intent is not None:
            return

        if not self._has_origin:
            self._has_origin = True
            self._start_x = int(x)
            self._start_y = int(y)
            self._ref_x = float(x)
            self._ref_y = float(y)
            self._last_sample_x = float(x)
            self._last_sample_y = float(y)
            return

        step_size = max(1, int(self.config.get("step_size", 3)))
        if math.hypot(x - self._last_sample_x, y - self._last_sample_y) < step_size:
            return
        self._last_sample_x = float(x)
        self._last_sample_y = float(y)

        effective_move = max(5, int(self.config.get("effective_move", 20)))
        dx = float(x) - self._ref_x
        dy = float(y) - self._ref_y
        if math.hypot(dx, dy) < effective_move:
            return

        enable_8_dir = bool(self.config.get("enable_8_dir", True))
        max_steps = max(1, int(self.config.get("max_gesture_steps", 12)))
        new_dir = int(vector_to_direction(dx, dy, enable_8_dir=enable_8_dir))

        # Always advance reference point once effective_move is crossed
        self._ref_x = float(x)
        self._ref_y = float(y)

        if (not self._dirs or self._dirs[-1] != new_dir) and len(self._dirs) < max_steps:
            self._dirs.append(new_dir)
            # Direction moved after a non-executed modifier resets pending modifier
            if not self._executed_during_gesture:
                self._pending_modifier = 0
            gesture = Gesture(button=self._button, dirs=tuple(self._dirs), modifier=self._pending_modifier)
            intent = None if self._capture_mode else self.matcher.resolve_intent(gesture, self._window_ctx)
            self._emit_feedback(gesture=gesture, intent=intent)

    def on_modifier(self, btn: int, mod: int, window_ctx: WindowContext | None = None) -> None:
        """Handle inputd modifier event (wheel / mouse button pressed during trigger hold)."""
        mod_val = int(mod)
        if mod_val == int(GestureModifier.NONE):
            return

        # Pure modifier gesture: promote directly into tracking even without mouse movement
        if not self._tracking:
            self._begin_tracking(btn, window_ctx=window_ctx)

        if self._capture_mode:
            self._pending_modifier = mod_val
            gesture = Gesture(button=self._button, dirs=tuple(self._dirs), modifier=mod_val)
            self._emit_feedback(gesture=gesture, intent=None)
            return

        # If a ModifiersAware command is already active, route every subsequent modifier directly to it
        if self._active_mod_intent is not None:
            self._executed_during_gesture = True
            self._pending_modifier = mod_val
            session = self._make_session(modifier=mod_val)
            self.callbacks.on_modifiers_event(self._active_mod_intent, mod_val, session)
            return

        gesture = Gesture(button=self._button, dirs=tuple(self._dirs), modifier=mod_val)
        intent = self.matcher.resolve_intent(gesture, self._window_ctx)
        self._emit_feedback(gesture=gesture, intent=intent)

        if intent is None:
            if not self._executed_during_gesture:
                self._pending_modifier = mod_val
            return

        session = self._make_session(modifier=mod_val)
        if self.callbacks.on_modifiers_aware_check(intent):
            self._active_mod_intent = intent
            self._executed_during_gesture = True
            self._pending_modifier = mod_val
            self.callbacks.on_modifiers_recognized(intent, session)
            self.callbacks.on_modifiers_event(intent, mod_val, session)
            return

        if intent.execute_on_modifier:
            self._executed_during_gesture = True
            self._pending_modifier = 0
            self.callbacks.on_execute_intent(intent, session)
            return

        # Normal modifier gesture: execute on trigger release
        self._pending_modifier = mod_val

    def on_trigger_up(self, btn: int, was_gesture: bool) -> None:
        """Handle inputd trigger_up: finish tracking, emit capture or execute matched intent."""
        _ = btn
        if not self._tracking:
            # Short normal click already replayed by inputd
            self._reset_session()
            return

        view = self._view_cfg()
        fade_out = bool(view.get("fade_out", True))

        if self._capture_mode:
            gesture = Gesture(
                button=self._button,
                dirs=tuple(self._dirs),
                modifier=self._pending_modifier,
            )
            self.callbacks.on_trail_end(fade_out=False, flash_accent=False)
            self._reset_session()
            if gesture.is_valid():
                self.callbacks.on_gesture_captured(gesture)
            return

        if self._active_mod_intent is not None:
            active_intent = self._active_mod_intent
            session = self._make_session()
            self.callbacks.on_modifiers_ended(active_intent, session)
            self.callbacks.on_trail_end(fade_out=fade_out, flash_accent=True)
            self._reset_session()
            return

        if self._executed_during_gesture:
            self.callbacks.on_trail_end(fade_out=fade_out, flash_accent=True)
            self._reset_session()
            return

        if not was_gesture and not self._dirs and self._pending_modifier == 0:
            self.callbacks.on_trail_end(fade_out=False, flash_accent=False)
            self._reset_session()
            return

        gesture = Gesture(
            button=self._button,
            dirs=tuple(self._dirs),
            modifier=self._pending_modifier,
        )
        intent = self.matcher.resolve_intent(gesture, self._window_ctx) if gesture.is_valid() else None
        if intent is not None:
            session = self._make_session()
            self.callbacks.on_trail_end(fade_out=fade_out, flash_accent=True)
            self._reset_session()
            self.callbacks.on_execute_intent(intent, session)
        else:
            self.callbacks.on_trail_end(fade_out=fade_out, flash_accent=False)
            self._reset_session()

    def on_stay_timeout(self, kind: str) -> None:
        """Handle inputd stay_timeout ('initial' native drag or 'mid' cancel)."""
        _ = kind
        self.abort(fade_out=False)

    def abort(self, fade_out: bool = False) -> None:
        """Immediately abort any active gesture, safely closing ModifiersAware commands."""
        if self._active_mod_intent is not None:
            active_intent = self._active_mod_intent
            session = self._make_session()
            self._active_mod_intent = None
            try:
                self.callbacks.on_modifiers_ended(active_intent, session)
            except Exception:
                pass
        if self._tracking:
            self.callbacks.on_trail_end(fade_out=fade_out, flash_accent=False)
        self._reset_session()
