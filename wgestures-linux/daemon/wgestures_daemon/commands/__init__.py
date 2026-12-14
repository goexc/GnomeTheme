"""All 12 built-in WGestures for Linux command executors."""

from .audio_volume import ChangeAudioVolumeCommand
from .base import AbstractCommand, CommandResult, DaemonServices, GestureContext
from .cmd import CmdCommand
from .do_nothing import DoNothingCommand
from .goto_url import GotoUrlCommand
from .hotkey import HotKeyCommand
from .lua_script import ScriptCommand
from .open_file import OpenFileCommand
from .pause import PauseWGesturesCommand
from .registry import COMMAND_CLASSES, create_command, list_command_types, validate_command_dict
from .send_text import SendTextCommand
from .task_switcher import TaskSwitcherCommand
from .web_search import WebSearchCommand
from .window_control import WindowControlCommand

__all__ = [
    "AbstractCommand",
    "ChangeAudioVolumeCommand",
    "CmdCommand",
    "COMMAND_CLASSES",
    "CommandResult",
    "DaemonServices",
    "DoNothingCommand",
    "GestureContext",
    "GotoUrlCommand",
    "HotKeyCommand",
    "OpenFileCommand",
    "PauseWGesturesCommand",
    "ScriptCommand",
    "SendTextCommand",
    "TaskSwitcherCommand",
    "WebSearchCommand",
    "WindowControlCommand",
    "create_command",
    "list_command_types",
    "validate_command_dict",
]
