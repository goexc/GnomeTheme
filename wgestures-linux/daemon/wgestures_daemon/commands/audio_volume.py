"""ChangeAudioVolumeCommand: PipeWire wpctl volume/mute control with live HUD feedback."""

from __future__ import annotations

import re
import subprocess
from typing import Any, Callable

from ..gesture_model import GestureModifier
from ..i18n import DEFAULT_LANGUAGE, tr
from .base import AbstractCommand, CommandResult, GestureContext

_VOLUME_RE = re.compile(r"Volume:\s*([0-9]+(?:\.[0-9]+)?)")
DEFAULT_SINK = "@DEFAULT_AUDIO_SINK@"

CommandRunner = Callable[[list[str]], tuple[int, str]]


def _default_wpctl_runner(argv: list[str]) -> tuple[int, str]:
    try:
        proc = subprocess.run(
            argv,
            capture_output=True,
            text=True,
            timeout=2.0,
            check=False,
        )
        return (proc.returncode, (proc.stdout or "").strip())
    except (OSError, subprocess.SubprocessError) as exc:
        return (1, str(exc))


def parse_wpctl_volume(output: str) -> tuple[int, bool] | None:
    """Parse `wpctl get-volume @DEFAULT_AUDIO_SINK@` output -> (percent, is_muted)."""
    m = _VOLUME_RE.search(output or "")
    if not m:
        return None
    percent = max(0, min(150, int(round(float(m.group(1)) * 100.0))))
    muted = "[MUTED]" in output.upper()
    return (percent, muted)


class ChangeAudioVolumeCommand(AbstractCommand):
    """Contract 4.3 'audio_volume' command using PipeWire wpctl."""

    COMMAND_TYPE = "audio_volume"
    auto_activate_target = False

    def __init__(
        self,
        delta: int = 4,
        *,
        runner: CommandRunner | None = None,
    ) -> None:
        try:
            d = int(delta)
        except (TypeError, ValueError):
            d = 4
        self.delta = max(1, min(50, d))
        self._runner: CommandRunner = runner or _default_wpctl_runner

    @property
    def handles_modifiers(self) -> bool:
        return True

    def _query_and_report(self, ctx: GestureContext) -> CommandResult:
        rc, out = self._runner(["wpctl", "get-volume", DEFAULT_SINK])
        if rc != 0:
            return CommandResult(ok=False, error=out or "wpctl get-volume failed")
        parsed = parse_wpctl_volume(out)
        if parsed is None:
            return CommandResult(ok=True, message=out)
        percent, muted = parsed
        lang = ctx.services.language
        status = tr("status.muted", lang) if muted else tr("status.volume", lang, percent=percent)
        ctx.report_status(status)
        return CommandResult(ok=True, message=status)

    def execute(self, ctx: GestureContext) -> CommandResult:
        """Non-modifier invocation (e.g. ◑ ↑ → ↓): toggle mute."""
        rc, out = self._runner(["wpctl", "set-mute", DEFAULT_SINK, "toggle"])
        if rc != 0:
            return CommandResult(ok=False, error=out or "wpctl set-mute failed")
        return self._query_and_report(ctx)

    def on_recognized(self, ctx: GestureContext) -> CommandResult:
        _ = ctx
        return CommandResult(ok=True)

    def on_modifier(self, modifier: int, ctx: GestureContext) -> CommandResult:
        mod = int(modifier)
        if mod == int(GestureModifier.WHEEL_UP):
            self._runner(["wpctl", "set-mute", DEFAULT_SINK, "0"])
            rc, out = self._runner([
                "wpctl", "set-volume", "-l", "1.0", DEFAULT_SINK, f"{self.delta}%+",
            ])
        elif mod == int(GestureModifier.WHEEL_DOWN):
            rc, out = self._runner([
                "wpctl", "set-volume", DEFAULT_SINK, f"{self.delta}%-",
            ])
        elif mod in (int(GestureModifier.MIDDLE), int(GestureModifier.LEFT)):
            rc, out = self._runner(["wpctl", "set-mute", DEFAULT_SINK, "toggle"])
        else:
            return CommandResult(ok=True)

        if rc != 0:
            return CommandResult(ok=False, error=out or "wpctl volume adjustment failed")
        return self._query_and_report(ctx)

    def on_ended(self, ctx: GestureContext) -> CommandResult:
        _ = ctx
        return CommandResult(ok=True)

    def describe(self, lang: str = DEFAULT_LANGUAGE) -> str:
        return tr("cmd.audio_volume.desc", lang, delta=self.delta)

    def to_dict(self) -> dict[str, Any]:
        return {
            "type": self.COMMAND_TYPE,
            "delta": self.delta,
        }

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> ChangeAudioVolumeCommand:
        return cls(delta=int(data.get("delta", 4)))
