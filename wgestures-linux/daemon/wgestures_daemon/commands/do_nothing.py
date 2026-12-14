"""DoNothingCommand: explicit no-op command."""

from __future__ import annotations

from typing import Any

from ..i18n import DEFAULT_LANGUAGE, tr
from .base import AbstractCommand, CommandResult, GestureContext


class DoNothingCommand(AbstractCommand):
    """Contract 4.3 'do_nothing' command."""

    COMMAND_TYPE = "do_nothing"
    auto_activate_target = False

    def execute(self, ctx: GestureContext) -> CommandResult:
        _ = ctx
        return CommandResult(ok=True)

    def describe(self, lang: str = DEFAULT_LANGUAGE) -> str:
        return tr("cmd.do_nothing.desc", lang)

    def to_dict(self) -> dict[str, Any]:
        return {"type": self.COMMAND_TYPE}

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> DoNothingCommand:
        _ = data
        return cls()
