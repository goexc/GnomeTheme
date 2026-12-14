"""SendTextCommand: ASCII/special-key injection via uinput + atomic clipboard UTF-8 paste."""

from __future__ import annotations

import time
from typing import Any

from ..i18n import DEFAULT_LANGUAGE, tr
from ..key_map import (
    KeyStepsToken,
    PasteTextToken,
    SleepToken,
    build_hotkey_steps,
    tokenize_send_text,
)
from .base import AbstractCommand, CommandResult, GestureContext

_CTRL_V_STEPS = build_hotkey_steps(["ctrl"], ["V"])


class SendTextCommand(AbstractCommand):
    """Contract 4.3 'send_text' command (FEATURE_SPEC §4.1)."""

    COMMAND_TYPE = "send_text"
    auto_activate_target = True

    def __init__(
        self,
        text: str = "",
        *,
        paste_settle_sec: float = 0.02,
        paste_restore_delay_sec: float = 0.08,
    ) -> None:
        self.text = str(text)
        self._paste_settle_sec = max(0.0, float(paste_settle_sec))
        self._paste_restore_delay_sec = max(0.0, float(paste_restore_delay_sec))

    def execute(self, ctx: GestureContext) -> CommandResult:
        if not self.text:
            return CommandResult(ok=True)
        tokens = tokenize_send_text(self.text)
        for token in tokens:
            if isinstance(token, KeyStepsToken):
                ok = bool(ctx.services.inputd.send_inject_keys(list(token.steps)))
                if not ok:
                    return CommandResult(ok=False, error="Failed to inject key steps via inputd")
            elif isinstance(token, SleepToken):
                if token.ms > 0:
                    time.sleep(token.ms / 1000.0)
            elif isinstance(token, PasteTextToken):
                if not self._paste_unicode(token.text, ctx):
                    return CommandResult(ok=False, error="Failed to paste Unicode text via clipboard")
        return CommandResult(ok=True)

    def _paste_unicode(self, text: str, ctx: GestureContext) -> bool:
        shell = ctx.services.shell
        old_clipboard = shell.get_clipboard_text()
        try:
            if not shell.set_clipboard_text(text):
                return False
            if self._paste_settle_sec > 0:
                time.sleep(self._paste_settle_sec)
            ok = bool(ctx.services.inputd.send_inject_keys(list(_CTRL_V_STEPS)))
            if self._paste_restore_delay_sec > 0:
                time.sleep(self._paste_restore_delay_sec)
            return ok
        finally:
            try:
                shell.set_clipboard_text(old_clipboard)
            except Exception:
                pass

    def describe(self, lang: str = DEFAULT_LANGUAGE) -> str:
        preview = self.text.replace("\n", "\\n")
        if len(preview) > 28:
            preview = preview[:25] + "..."
        return tr("cmd.send_text.desc", lang, preview=preview)

    def to_dict(self) -> dict[str, Any]:
        return {
            "type": self.COMMAND_TYPE,
            "text": self.text,
        }

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> SendTextCommand:
        return cls(text=str(data.get("text", "")))
