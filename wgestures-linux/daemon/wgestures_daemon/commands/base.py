"""Base command abstractions, execution context, and ModifiersAware protocol."""

from __future__ import annotations

from abc import ABC, abstractmethod
from dataclasses import dataclass, field
from typing import Any, Protocol

from ..context_matcher import WindowContext
from ..i18n import DEFAULT_LANGUAGE


class DaemonServices(Protocol):
    """Service facade exposed to command executors without coupling to app.py."""

    @property
    def inputd(self) -> Any:
        ...

    @property
    def shell(self) -> Any:
        ...

    @property
    def language(self) -> str:
        ...

    def is_paused(self) -> bool:
        ...

    def set_paused(self, paused: bool) -> None:
        ...

    def report_status(self, text: str) -> None:
        ...

    def emit_open_search_box(self, engine_name: str, url_template: str, browser_cmd: str) -> None:
        ...

    def activate_window(self, win_id: int) -> bool:
        ...


@dataclass
class GestureContext:
    """Runtime execution context passed to every command."""

    services: DaemonServices
    window: WindowContext = field(default_factory=WindowContext)
    start_x: int = 0
    start_y: int = 0
    end_x: int = 0
    end_y: int = 0
    gesture_button: int = 1
    gesture_dirs: tuple[int, ...] = ()
    modifier: int = 0

    def activate_target_window(self) -> bool:
        if self.window.win_id > 0 and not self.window.is_desktop:
            return bool(self.services.activate_window(self.window.win_id))
        return False

    def report_status(self, text: str) -> None:
        self.services.report_status(text)


@dataclass
class CommandResult:
    """Outcome returned by command execution or lifecycle hooks."""

    ok: bool = True
    message: str = ""
    error: str = ""


class AbstractCommand(ABC):
    """Base class for all 12 WGestures Linux command types (Contract 4.3)."""

    COMMAND_TYPE: str = "do_nothing"
    auto_activate_target: bool = True

    @property
    def handles_modifiers(self) -> bool:
        """Return True if this command implements on_recognized / on_modifier / on_ended."""
        return False

    @abstractmethod
    def execute(self, ctx: GestureContext) -> CommandResult:
        """Execute the command (invoked on gesture release or execute_on_modifier)."""

    def on_recognized(self, ctx: GestureContext) -> CommandResult:
        """Lifecycle hook when a ModifiersAware command begins."""
        _ = ctx
        return CommandResult(ok=True)

    def on_modifier(self, modifier: int, ctx: GestureContext) -> CommandResult:
        """Lifecycle hook for each modifier event while a ModifiersAware session is active."""
        _ = (modifier, ctx)
        return CommandResult(ok=True)

    def on_ended(self, ctx: GestureContext) -> CommandResult:
        """Lifecycle hook when the trigger button is released or gesture aborted."""
        _ = ctx
        return CommandResult(ok=True)

    @abstractmethod
    def describe(self, lang: str = DEFAULT_LANGUAGE) -> str:
        """Return a short localized description of this command."""

    @abstractmethod
    def to_dict(self) -> dict[str, Any]:
        """Serialize command back to Contract 4.3 JSON schema."""

    def close(self) -> None:
        """Optional resource cleanup hook (e.g. closing persistent Lua state)."""

    @classmethod
    @abstractmethod
    def from_dict(cls, data: dict[str, Any]) -> AbstractCommand:
        """Deserialize and validate command from Contract 4.3 JSON schema."""
