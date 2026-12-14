"""PauseWGesturesCommand: toggle WGestures paused state."""

from __future__ import annotations

from typing import Any

from ..i18n import DEFAULT_LANGUAGE, tr
from .base import AbstractCommand, CommandResult, GestureContext


class PauseWGesturesCommand(AbstractCommand):
    """Contract 4.3 'pause' command."""

    COMMAND_TYPE = "pause"
    auto_activate_target = False

    def execute(self, ctx: GestureContext) -> CommandResult:
        new_paused = not ctx.services.is_paused()
        ctx.services.set_paused(new_paused)
        key = "status.paused" if new_paused else "status.resumed"
        msg = tr(key, ctx.services.language)
        ctx.report_status(msg)
        return CommandResult(ok=True, message=msg)

    def describe(self, lang: str = DEFAULT_LANGUAGE) -> str:
        return tr("cmd.pause.desc", lang)

    def to_dict(self) -> dict[str, Any]:
        return {"type": self.COMMAND_TYPE}

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> PauseWGesturesCommand:
        _ = data
        return cls()
