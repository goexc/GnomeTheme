"""HotKeyCommand: inject keyboard shortcut combinations via inputd uinput."""

from __future__ import annotations

from typing import Any

from ..i18n import DEFAULT_LANGUAGE, tr
from ..key_map import build_hotkey_steps
from .base import AbstractCommand, CommandResult, GestureContext


class HotKeyCommand(AbstractCommand):
    """Contract 4.3 'hotkey' command."""

    COMMAND_TYPE = "hotkey"
    auto_activate_target = True

    def __init__(self, mods: list[str] | None = None, keys: list[str] | None = None) -> None:
        self.mods: list[str] = [str(m).strip().lower() for m in (mods or []) if str(m).strip()]
        self.keys: list[str] = [str(k).strip() for k in (keys or []) if str(k).strip()]

    def execute(self, ctx: GestureContext) -> CommandResult:
        steps = build_hotkey_steps(self.mods, self.keys)
        if not steps:
            return CommandResult(ok=False, error="No valid keys configured for HotKeyCommand")
        ok = bool(ctx.services.inputd.send_inject_keys(steps))
        return CommandResult(ok=ok, error="" if ok else "Failed to inject hotkey via inputd")

    def describe(self, lang: str = DEFAULT_LANGUAGE) -> str:
        parts = [m.capitalize() for m in self.mods] + list(self.keys)
        combo = "+".join(parts) if parts else "-"
        return tr("cmd.hotkey.desc", lang, combo=combo)

    def to_dict(self) -> dict[str, Any]:
        return {
            "type": self.COMMAND_TYPE,
            "mods": list(self.mods),
            "keys": list(self.keys),
        }

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> HotKeyCommand:
        mods = data.get("mods", [])
        keys = data.get("keys", [])
        return cls(
            mods=mods if isinstance(mods, list) else [],
            keys=keys if isinstance(keys, list) else [],
        )
