"""Command factory and Contract 4.3 schema validator for all 12 command types."""

from __future__ import annotations

from typing import Any

from .audio_volume import ChangeAudioVolumeCommand
from .base import AbstractCommand
from .cmd import CmdCommand
from .do_nothing import DoNothingCommand
from .goto_url import GotoUrlCommand
from .hotkey import HotKeyCommand
from .lua_script import ScriptCommand
from .open_file import OpenFileCommand
from .pause import PauseWGesturesCommand
from .send_text import SendTextCommand
from .task_switcher import TaskSwitcherCommand
from .web_search import WebSearchCommand
from .window_control import WindowControlCommand

COMMAND_CLASSES: dict[str, type[AbstractCommand]] = {
    HotKeyCommand.COMMAND_TYPE: HotKeyCommand,
    SendTextCommand.COMMAND_TYPE: SendTextCommand,
    WindowControlCommand.COMMAND_TYPE: WindowControlCommand,
    TaskSwitcherCommand.COMMAND_TYPE: TaskSwitcherCommand,
    ChangeAudioVolumeCommand.COMMAND_TYPE: ChangeAudioVolumeCommand,
    WebSearchCommand.COMMAND_TYPE: WebSearchCommand,
    GotoUrlCommand.COMMAND_TYPE: GotoUrlCommand,
    OpenFileCommand.COMMAND_TYPE: OpenFileCommand,
    CmdCommand.COMMAND_TYPE: CmdCommand,
    ScriptCommand.COMMAND_TYPE: ScriptCommand,
    PauseWGesturesCommand.COMMAND_TYPE: PauseWGesturesCommand,
    DoNothingCommand.COMMAND_TYPE: DoNothingCommand,
}


def list_command_types() -> tuple[str, ...]:
    """Return all 12 registered command type identifiers."""
    return tuple(COMMAND_CLASSES.keys())


def create_command(data: dict[str, Any] | None) -> AbstractCommand:
    """Instantiate a validated AbstractCommand from a Contract 4.3 dict."""
    if not isinstance(data, dict):
        raise ValueError("Command payload must be a JSON object")
    cmd_type = str(data.get("type", "")).strip()
    cls = COMMAND_CLASSES.get(cmd_type)
    if cls is None:
        raise ValueError(f"Unknown command type: {cmd_type!r}")
    return cls.from_dict(data)


def validate_command_dict(data: dict[str, Any]) -> dict[str, Any]:
    """Validate and canonicalize a Contract 4.3 command dict via round-trip."""
    cmd = create_command(data)
    return cmd.to_dict()
