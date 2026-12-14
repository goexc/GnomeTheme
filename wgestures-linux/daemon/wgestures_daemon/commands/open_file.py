"""OpenFileCommand: launch .desktop files, executables, or open files/folders via xdg-open."""

from __future__ import annotations

import os
import shlex
import shutil
import subprocess
from typing import Any, Callable

try:
    from gi.repository import Gio  # type: ignore[import-not-found]
except Exception:  # pragma: no cover
    Gio = None  # type: ignore[assignment]

from ..i18n import DEFAULT_LANGUAGE, tr
from .base import AbstractCommand, CommandResult, GestureContext

PathLauncher = Callable[[str], bool]


def _launch_desktop_file(path: str) -> bool:
    if Gio is not None and hasattr(Gio, "DesktopAppInfo"):
        try:
            app_info = Gio.DesktopAppInfo.new_from_filename(path)
            if app_info is not None:
                return bool(app_info.launch([], None))
        except Exception:
            pass
    desktop_id = os.path.basename(path)
    if shutil.which("gtk-launch"):
        try:
            subprocess.Popen(["gtk-launch", desktop_id], start_new_session=True)
            return True
        except OSError:
            pass
    try:
        subprocess.Popen(["xdg-open", path], start_new_session=True)
        return True
    except OSError:
        return False


def _default_open_path(raw_path: str) -> bool:
    expanded = os.path.expanduser(os.path.expandvars(raw_path.strip()))
    if not expanded:
        return False

    if expanded.endswith(".desktop") and os.path.isfile(expanded):
        return _launch_desktop_file(expanded)

    if os.path.isdir(expanded):
        try:
            subprocess.Popen(["xdg-open", expanded], start_new_session=True)
            return True
        except OSError:
            return False

    if os.path.isfile(expanded):
        # Launch directly if it is a native executable (without typical doc extension)
        if os.access(expanded, os.X_OK) and "." not in os.path.basename(expanded):
            try:
                subprocess.Popen([expanded], start_new_session=True)
                return True
            except OSError:
                pass
        try:
            subprocess.Popen(["xdg-open", expanded], start_new_session=True)
            return True
        except OSError:
            return False

    # Fallback: executable name or command line in PATH
    try:
        argv = shlex.split(expanded)
    except ValueError:
        argv = [expanded]
    if argv and shutil.which(argv[0]):
        try:
            subprocess.Popen(argv, start_new_session=True)
            return True
        except OSError:
            return False

    # Final fallback: hand off to xdg-open
    try:
        subprocess.Popen(["xdg-open", expanded], start_new_session=True)
        return True
    except OSError:
        return False


class OpenFileCommand(AbstractCommand):
    """Contract 4.3 'open_file' command."""

    COMMAND_TYPE = "open_file"
    auto_activate_target = False

    def __init__(self, path: str = "", *, launcher: PathLauncher | None = None) -> None:
        self.path = str(path).strip()
        self._launcher: PathLauncher = launcher or _default_open_path

    def execute(self, ctx: GestureContext) -> CommandResult:
        _ = ctx
        if not self.path:
            return CommandResult(ok=False, error="Empty file path")
        ok = bool(self._launcher(self.path))
        return CommandResult(ok=ok, message=self.path, error="" if ok else f"Failed to open: {self.path}")

    def describe(self, lang: str = DEFAULT_LANGUAGE) -> str:
        return tr("cmd.open_file.desc", lang, path=self.path or "-")

    def to_dict(self) -> dict[str, Any]:
        return {
            "type": self.COMMAND_TYPE,
            "path": self.path,
        }

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> OpenFileCommand:
        return cls(path=str(data.get("path", "")))
