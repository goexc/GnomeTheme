"""GotoUrlCommand: open URL via Gio.AppInfo or xdg-open."""

from __future__ import annotations

import subprocess
from typing import Any, Callable

try:
    from gi.repository import Gio  # type: ignore[import-not-found]
except Exception:  # pragma: no cover
    Gio = None  # type: ignore[assignment]

from ..i18n import DEFAULT_LANGUAGE, tr
from .base import AbstractCommand, CommandResult, GestureContext

UriLauncher = Callable[[str], bool]


def normalize_url(raw: str) -> str:
    url = raw.strip()
    if not url:
        return ""
    if "://" not in url and not url.startswith(("mailto:", "file:", "tel:")):
        return "https://" + url
    return url


def _default_open_uri(url: str) -> bool:
    if Gio is not None:
        try:
            if Gio.AppInfo.launch_default_for_uri(url, None):
                return True
        except Exception:
            pass
    try:
        subprocess.Popen(["xdg-open", url], start_new_session=True)
        return True
    except OSError:
        return False


class GotoUrlCommand(AbstractCommand):
    """Contract 4.3 'goto_url' command."""

    COMMAND_TYPE = "goto_url"
    auto_activate_target = False

    def __init__(self, url: str = "", *, launcher: UriLauncher | None = None) -> None:
        self.url = str(url).strip()
        self._launcher: UriLauncher = launcher or _default_open_uri

    def execute(self, ctx: GestureContext) -> CommandResult:
        _ = ctx
        target = normalize_url(self.url)
        if not target:
            return CommandResult(ok=False, error="Empty URL")
        ok = bool(self._launcher(target))
        return CommandResult(ok=ok, message=target, error="" if ok else f"Failed to open URL: {target}")

    def describe(self, lang: str = DEFAULT_LANGUAGE) -> str:
        return tr("cmd.goto_url.desc", lang, url=self.url or "-")

    def to_dict(self) -> dict[str, Any]:
        return {
            "type": self.COMMAND_TYPE,
            "url": self.url,
        }

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> GotoUrlCommand:
        return cls(url=str(data.get("url", "")))
