"""M5.1 GestureParser, Direction Classification, Mnemonics, Modifiers & Capture Tests."""

from __future__ import annotations

import sys
import unittest
from pathlib import Path
from typing import Any

WG_ROOT = Path(__file__).resolve().parent.parent
for _sub in ("daemon", "ui"):
    _p = str(WG_ROOT / _sub)
    if _p not in sys.path:
        sys.path.insert(0, _p)

from wgestures_daemon.config import default_config
from wgestures_daemon.context_matcher import ContextMatcher, WindowContext
from wgestures_daemon.defaults import build_default_gestures
from wgestures_daemon.gesture_model import (
    Gesture,
    GestureDir,
    GestureIntent,
    GestureModifier,
    TriggerButton,
    check_gesture_conflict,
)
from wgestures_daemon.gesture_parser import (
    GestureParser,
    GestureParserCallbacks,
    GestureSessionInfo,
    vector_to_direction,
)
from wgestures_ui.config_store import format_mnemonic as ui_format_mnemonic


class _RecordingCallbacks(GestureParserCallbacks):
    def __init__(self, modifiers_aware_ids: set[str] | None = None) -> None:
        self.modifiers_aware_ids = modifiers_aware_ids or set()
        self.trails: list[tuple[str, Any]] = []
        self.executed: list[tuple[str, GestureSessionInfo]] = []
        self.mod_events: list[tuple[str, str, int]] = []
        self.captured: list[Gesture] = []

    def on_trail_begin(self, options: dict[str, Any]) -> None:
        self.trails.append(("begin", options))

    def on_trail_feedback(self, feedback: dict[str, Any]) -> None:
        self.trails.append(("feedback", feedback))

    def on_trail_end(self, fade_out: bool, flash_accent: bool) -> None:
        self.trails.append(("end", (fade_out, flash_accent)))

    def on_execute_intent(self, intent: GestureIntent, session: GestureSessionInfo) -> None:
        self.executed.append((intent.id, session))

    def on_modifiers_aware_check(self, intent: GestureIntent) -> bool:
        return intent.id in self.modifiers_aware_ids

    def on_modifiers_recognized(self, intent: GestureIntent, session: GestureSessionInfo) -> None:
        _ = session
        self.mod_events.append(("recognized", intent.id, 0))

    def on_modifiers_event(self, intent: GestureIntent, modifier: int, session: GestureSessionInfo) -> None:
        _ = session
        self.mod_events.append(("modifier", intent.id, modifier))

    def on_modifiers_ended(self, intent: GestureIntent, session: GestureSessionInfo) -> None:
        _ = session
        self.mod_events.append(("ended", intent.id, 0))

    def on_gesture_captured(self, gesture: Gesture) -> None:
        self.captured.append(gesture)


class TestGestureDirectionAndMnemonics(unittest.TestCase):
    """Test 4/8 direction sector geometry, mnemonic parity across daemon & UI, and conflict checks."""

    def test_8dir_and_4dir_sectors_including_cardinal_tolerance(self) -> None:
        # Exact 8 directions (screen coordinates: +x right, +y down)
        vectors = [
            ((0, -40), GestureDir.UP),
            ((40, -40), GestureDir.RIGHT_UP),
            ((40, 0), GestureDir.RIGHT),
            ((40, 40), GestureDir.RIGHT_DOWN),
            ((0, 40), GestureDir.DOWN),
            ((-40, 40), GestureDir.LEFT_DOWN),
            ((-40, 0), GestureDir.LEFT),
            ((-40, -40), GestureDir.LEFT_UP),
        ]
        for (dx, dy), expected in vectors:
            self.assertEqual(vector_to_direction(dx, dy, True), expected)

        # Cardinal forgiveness (±26 deg): ~21 deg off horizontal still maps to RIGHT / LEFT
        self.assertEqual(vector_to_direction(100, -38, True), GestureDir.RIGHT)
        self.assertEqual(vector_to_direction(-100, 38, True), GestureDir.LEFT)
        # 45 deg diagonal stays diagonal in 8-dir, collapses cleanly in 4-dir
        self.assertEqual(vector_to_direction(35, -35, True), GestureDir.RIGHT_UP)
        self.assertEqual(vector_to_direction(40, -30, False), GestureDir.RIGHT)
        self.assertEqual(vector_to_direction(30, -40, False), GestureDir.UP)
        self.assertEqual(vector_to_direction(-30, 40, False), GestureDir.DOWN)
        self.assertEqual(vector_to_direction(-40, 30, False), GestureDir.LEFT)

    def test_daemon_and_ui_mnemonics_match_across_all_buttons_dirs_and_modifiers(self) -> None:
        cases = [
            (TriggerButton.RIGHT, (GestureDir.UP,), GestureModifier.NONE, "◑ ↑"),
            (TriggerButton.SUPER, (GestureDir.DOWN, GestureDir.RIGHT), GestureModifier.NONE, "◑ ↓ →"),
            (TriggerButton.MIDDLE, (GestureDir.LEFT, GestureDir.UP), GestureModifier.NONE, "● ← ↖" if False else "● ← ↑"),
            (TriggerButton.X1, (GestureDir.RIGHT,), GestureModifier.NONE, "X1 →"),
            (TriggerButton.X2, (GestureDir.LEFT_DOWN,), GestureModifier.WHEEL_DOWN, "X2 ↙ ▼"),
            (TriggerButton.RIGHT, (), GestureModifier.WHEEL_UP, "◑ ▲"),
            (TriggerButton.RIGHT, (), GestureModifier.LEFT, "◑ ◐"),
            (TriggerButton.RIGHT, (GestureDir.UP, GestureDir.RIGHT, GestureDir.DOWN), GestureModifier.MIDDLE, "◑ ↑ → ↓ ●"),
            (TriggerButton.MIDDLE, (GestureDir.RIGHT_UP,), GestureModifier.RIGHT, "● ↗ ◑"),
            (TriggerButton.RIGHT, (GestureDir.DOWN,), GestureModifier.X1, "◑ ↓ X1"),
            (TriggerButton.RIGHT, (GestureDir.DOWN,), GestureModifier.X2, "◑ ↓ X2"),
        ]
        for btn, dirs, mod, expected in cases:
            g = Gesture(btn, dirs, mod)
            self.assertEqual(g.mnemonic(), expected)
            self.assertEqual(ui_format_mnemonic(g.to_dict()), expected)

    def test_conflict_detection_aliases_super_to_right(self) -> None:
        g_right = Gesture(TriggerButton.RIGHT, (GestureDir.DOWN, GestureDir.RIGHT), 0)
        g_super = Gesture(TriggerButton.SUPER, (GestureDir.DOWN, GestureDir.RIGHT), 0)
        intent = GestureIntent("i-close", "Close", g_right, {"type": "do_nothing"})
        self.assertIsNotNone(check_gesture_conflict(g_super, [intent]))
        self.assertIsNone(check_gesture_conflict(g_super, [intent], ignore_id="i-close"))


class TestGestureParserStateFlows(unittest.TestCase):
    """Test GestureParser stroke segmentation, modifiers, immediate execution, timeouts & capture."""

    def _make_parser(self, *, mods_aware: set[str] | None = None, **cfg_overrides: Any) -> tuple[GestureParser, _RecordingCallbacks]:
        cfg = default_config()
        cfg.update(cfg_overrides)
        gestures = build_default_gestures("en")
        matcher = ContextMatcher(gestures, cfg)
        cb = _RecordingCallbacks(modifiers_aware_ids=mods_aware)
        return GestureParser(matcher, cfg, callbacks=cb), cb

    def test_stroke_recognition_dedup_and_max_steps_cap(self) -> None:
        parser, cb = self._make_parser(max_gesture_steps=2, step_size=3, effective_move=20)
        win = WindowContext(x=200, y=200, win_id=7)

        parser.on_trigger_down(1, win)
        parser.on_gesture_start(1)
        # Micro jitter (< step_size=3) ignored
        parser.on_point(201, 201, 10)
        self.assertEqual(parser.current_dirs, ())

        # Move DOWN twice -> adjacent dedup keeps single DOWN
        parser.on_point(200, 230, 20)
        parser.on_point(200, 260, 30)
        self.assertEqual(parser.current_dirs, (int(GestureDir.DOWN),))

        # Move RIGHT -> DOWN, RIGHT matches global-close-tab-window
        parser.on_point(235, 260, 40)
        self.assertEqual(parser.current_dirs, (int(GestureDir.DOWN), int(GestureDir.RIGHT)))

        # Move UP -> capped by max_gesture_steps=2
        parser.on_point(235, 220, 50)
        self.assertEqual(parser.current_dirs, (int(GestureDir.DOWN), int(GestureDir.RIGHT)))

        parser.on_trigger_up(1, was_gesture=True)
        self.assertEqual([eid for eid, _ in cb.executed], ["global-close-tab-window"])
        self.assertEqual(cb.trails[0][0], "begin")
        self.assertEqual(cb.trails[-1], ("end", (True, True)))

    def test_pure_modifier_execute_on_modifier_repeats_without_ending(self) -> None:
        parser, cb = self._make_parser()
        win = WindowContext(x=300, y=300, win_id=9)

        parser.on_trigger_down(1, win)
        # Right + WheelUp x3 -> global-prev-tab fires 3 times immediately
        parser.on_modifier(1, int(GestureModifier.WHEEL_UP))
        parser.on_modifier(1, int(GestureModifier.WHEEL_UP))
        parser.on_modifier(1, int(GestureModifier.WHEEL_UP))
        self.assertEqual(
            [eid for eid, _ in cb.executed],
            ["global-prev-tab", "global-prev-tab", "global-prev-tab"],
        )

        # Releasing trigger must NOT re-execute an already-fired immediate intent
        parser.on_trigger_up(1, was_gesture=True)
        self.assertEqual(len(cb.executed), 3)

    def test_modifiers_aware_lifecycle_recognized_modifier_ended(self) -> None:
        parser, cb = self._make_parser(mods_aware={"global-volume-up", "global-volume-down"})
        win = WindowContext(x=400, y=400, win_id=12)

        # Draw ↑ → ↓ then scroll up & down
        parser.on_trigger_down(1, win)
        parser.on_gesture_start(1)
        parser.on_point(400, 360, 10)  # UP
        parser.on_point(440, 360, 20)  # RIGHT
        parser.on_point(440, 400, 30)  # DOWN
        parser.on_modifier(1, int(GestureModifier.WHEEL_UP))
        parser.on_modifier(1, int(GestureModifier.WHEEL_UP))
        parser.on_modifier(1, int(GestureModifier.WHEEL_DOWN))
        parser.on_trigger_up(1, was_gesture=True)

        self.assertEqual(cb.executed, [])
        self.assertEqual(
            cb.mod_events,
            [
                ("recognized", "global-volume-up", 0),
                ("modifier", "global-volume-up", int(GestureModifier.WHEEL_UP)),
                ("modifier", "global-volume-up", int(GestureModifier.WHEEL_UP)),
                ("modifier", "global-volume-up", int(GestureModifier.WHEEL_DOWN)),
                ("ended", "global-volume-up", 0),
            ],
        )

    def test_capture_mode_emits_gesture_without_executing(self) -> None:
        parser, cb = self._make_parser()
        parser.set_capture_mode(True)
        win = WindowContext(x=100, y=100, win_id=3)

        parser.on_trigger_down(1, win)
        parser.on_gesture_start(1)
        parser.on_point(100, 60, 10)   # UP
        parser.on_point(140, 60, 20)   # RIGHT
        parser.on_trigger_up(1, was_gesture=True)

        self.assertEqual(cb.executed, [])
        self.assertEqual(len(cb.captured), 1)
        self.assertEqual(cb.captured[0].button, TriggerButton.RIGHT)
        self.assertEqual(cb.captured[0].dirs, (GestureDir.UP, GestureDir.RIGHT))
        self.assertEqual(cb.captured[0].modifier, GestureModifier.NONE)

    def test_stay_timeout_cancels_active_gesture(self) -> None:
        parser, cb = self._make_parser()
        win = WindowContext(x=200, y=200, win_id=4)

        parser.on_trigger_down(1, win)
        parser.on_gesture_start(1)
        parser.on_point(200, 160, 10)  # UP (would match Copy)
        parser.on_stay_timeout("mid")
        self.assertFalse(parser.is_tracking)
        parser.on_trigger_up(1, was_gesture=True)
        self.assertEqual(cb.executed, [])


if __name__ == "__main__":
    unittest.main()
