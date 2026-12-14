"""WindowControlCommand: maps 6 window actions to ShellBridge.WindowAction."""

from __future__ import annotations

from typing import Any

from ..i18n import DEFAULT_LANGUAGE, tr
from .base import AbstractCommand, CommandResult, GestureContext

VALID_WINDOW_OPS: tuple[str, ...] = (
    "maximize_restore",
    "minimize",
    "close",
    "toggle_top_most",
    "dock_left",
    "dock_right",
)


class WindowControlCommand(AbstractCommand):
    """Contract 4.3 'window_control' command."""

    COMMAND_TYPE = "window_control"
    auto_activate_target = False

    def __init__(self, op: str = "maximize_restore") -> None:
        clean_op = str(op).strip()
        if clean_op not in VALID_WINDOW_OPS:
            clean_op = "maximize_restore"
        self.op = clean_op

    def execute(self, ctx: GestureContext) -> CommandResult:
        win_id = ctx.window.win_id
        if win_id <= 0:
            focused = ctx.services.shell.get_focused_context()
            win_id = focused.win_id
        if win_id <= 0:
            return CommandResult(ok=False, error="No target window available")
        ok = bool(ctx.services.shell.window_action(win_id, self.op))
        return CommandResult(ok=ok, error="" if ok else f"WindowAction({self.op}) failed")

    def describe(self, lang: str = DEFAULT_LANGUAGE) -> str:
        return tr(f"cmd.window_control.{self.op}", lang)

    def to_dict(self) -> dict[str, Any]:
        return {
            "type": self.COMMAND_TYPE,
            "op": self.op,
        }

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> WindowControlCommand:
        return cls(op=str(data.get("op", "maximize_restore")))
