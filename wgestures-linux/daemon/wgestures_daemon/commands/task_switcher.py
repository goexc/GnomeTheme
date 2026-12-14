"""TaskSwitcherCommand: interactive Alt+Tab task switching driven by wheel modifiers."""

from __future__ import annotations

import threading
from typing import Any

from ..gesture_model import GestureModifier
from ..i18n import DEFAULT_LANGUAGE, tr
from ..key_map import KEY_ESC, KEY_LEFTALT, KEY_LEFTSHIFT, KEY_TAB
from .base import AbstractCommand, CommandResult, GestureContext


class TaskSwitcherCommand(AbstractCommand):
    """Contract 4.3 'task_switcher' command implementing ModifiersAware lifecycle."""

    COMMAND_TYPE = "task_switcher"
    auto_activate_target = False

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._alt_held: bool = False
        self._consume_first_tick: bool = False

    @property
    def handles_modifiers(self) -> bool:
        return True

    def execute(self, ctx: GestureContext) -> CommandResult:
        """Non-modifier fallback (e.g. TestCommand): single Alt+Tab switch."""
        steps = [
            {"op": "down", "code": KEY_LEFTALT},
            {"op": "tap", "code": KEY_TAB},
            {"op": "up", "code": KEY_LEFTALT},
        ]
        ok = bool(ctx.services.inputd.send_inject_keys(steps))
        return CommandResult(ok=ok, error="" if ok else "Failed to inject Alt+Tab")

    def on_recognized(self, ctx: GestureContext) -> CommandResult:
        with self._lock:
            self._alt_held = True
            self._consume_first_tick = True
        steps = [
            {"op": "down", "code": KEY_LEFTALT},
            {"op": "tap", "code": KEY_TAB},
        ]
        ok = bool(ctx.services.inputd.send_inject_keys(steps))
        return CommandResult(ok=ok, error="" if ok else "Failed to hold Alt+Tab")

    def on_modifier(self, modifier: int, ctx: GestureContext) -> CommandResult:
        with self._lock:
            if not self._alt_held:
                return CommandResult(ok=False, error="TaskSwitcher session not active")
            if self._consume_first_tick:
                # The gesture-opening wheel tick already triggered Alt+Tab in on_recognized
                self._consume_first_tick = False
                return CommandResult(ok=True)

        mod = int(modifier)
        if mod == int(GestureModifier.WHEEL_UP):
            steps = [
                {"op": "down", "code": KEY_LEFTSHIFT},
                {"op": "tap", "code": KEY_TAB},
                {"op": "up", "code": KEY_LEFTSHIFT},
            ]
        elif mod == int(GestureModifier.WHEEL_DOWN):
            steps = [{"op": "tap", "code": KEY_TAB}]
        elif mod == int(GestureModifier.LEFT):
            steps = [{"op": "tap", "code": KEY_ESC}]
        else:
            return CommandResult(ok=True)

        ok = bool(ctx.services.inputd.send_inject_keys(steps))
        return CommandResult(ok=ok, error="" if ok else "Failed to step TaskSwitcher")

    def on_ended(self, ctx: GestureContext) -> CommandResult:
        with self._lock:
            was_held = self._alt_held
            self._alt_held = False
            self._consume_first_tick = False
        if not was_held:
            return CommandResult(ok=True)
        ok = bool(ctx.services.inputd.send_inject_keys([{"op": "up", "code": KEY_LEFTALT}]))
        return CommandResult(ok=ok, error="" if ok else "Failed to release Alt key")

    def describe(self, lang: str = DEFAULT_LANGUAGE) -> str:
        return tr("cmd.task_switcher.desc", lang)

    def to_dict(self) -> dict[str, Any]:
        return {"type": self.COMMAND_TYPE}

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> TaskSwitcherCommand:
        _ = data
        return cls()
