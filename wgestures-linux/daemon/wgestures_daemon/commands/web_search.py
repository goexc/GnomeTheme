"""WebSearchCommand: copy selection -> search in browser, or request SearchBox popup."""

from __future__ import annotations

import shlex
import subprocess
import time
from typing import Any, Callable
import urllib.parse

from ..i18n import DEFAULT_LANGUAGE, tr
from ..key_map import build_hotkey_steps
from .base import AbstractCommand, CommandResult, GestureContext

BUILTIN_SEARCH_ENGINES: dict[str, str] = {
    "Bing": "https://www.bing.com/search?q={0}",
    "必应": "https://www.bing.com/search?q={0}",
    "Google": "https://www.google.com/search?q={0}",
    "Baidu": "https://www.baidu.com/s?wd={0}",
    "百度": "https://www.baidu.com/s?wd={0}",
}

DEFAULT_URL_TEMPLATE = "https://www.bing.com/search?q={0}"
_CTRL_C_STEPS = build_hotkey_steps(["ctrl"], ["C"])

UrlLauncher = Callable[[str, str], bool]


def _default_launch_browser(url: str, browser_cmd: str) -> bool:
    try:
        if browser_cmd.strip():
            argv = shlex.split(browser_cmd.strip())
            if "{0}" in argv:
                argv = [url if arg == "{0}" else arg for arg in argv]
            elif any("{0}" in arg for arg in argv):
                argv = [arg.replace("{0}", url) for arg in argv]
            else:
                argv.append(url)
            subprocess.Popen(argv, start_new_session=True)
        else:
            subprocess.Popen(["xdg-open", url], start_new_session=True)
        return True
    except (OSError, ValueError):
        return False


def format_search_url(url_template: str, query: str) -> str:
    """Substitute URL-encoded query into url_template."""
    tmpl = url_template.strip() or DEFAULT_URL_TEMPLATE
    encoded = urllib.parse.quote_plus(query.strip())
    if "{0}" in tmpl:
        return tmpl.replace("{0}", encoded)
    return tmpl + encoded


class WebSearchCommand(AbstractCommand):
    """Contract 4.3 'web_search' command (FEATURE_SPEC §4.1)."""

    COMMAND_TYPE = "web_search"
    auto_activate_target = True

    def __init__(
        self,
        engine_name: str = "Bing",
        url_template: str = DEFAULT_URL_TEMPLATE,
        browser_cmd: str = "",
        *,
        copy_wait_sec: float = 0.12,
        launcher: UrlLauncher | None = None,
    ) -> None:
        self.engine_name = str(engine_name).strip() or "Bing"
        self.url_template = str(url_template).strip() or DEFAULT_URL_TEMPLATE
        self.browser_cmd = str(browser_cmd).strip()
        self._copy_wait_sec = max(0.0, float(copy_wait_sec))
        self._launcher: UrlLauncher = launcher or _default_launch_browser

    def execute(self, ctx: GestureContext) -> CommandResult:
        shell = ctx.services.shell
        old_clip = shell.get_clipboard_text()
        selected = ""
        try:
            # Clear clipboard briefly so selecting the same text already on clipboard still triggers
            if old_clip:
                shell.set_clipboard_text("")
            ctx.services.inputd.send_inject_keys(list(_CTRL_C_STEPS))
            if self._copy_wait_sec > 0:
                time.sleep(self._copy_wait_sec)
            selected = (shell.get_clipboard_text() or "").strip()
        finally:
            try:
                shell.set_clipboard_text(old_clip)
            except Exception:
                pass

        if selected:
            url = format_search_url(self.url_template, selected)
            ok = bool(self._launcher(url, self.browser_cmd))
            return CommandResult(ok=ok, message=url, error="" if ok else "Failed to launch browser")

        ctx.services.emit_open_search_box(self.engine_name, self.url_template, self.browser_cmd)
        return CommandResult(ok=True, message="search_box_requested")

    def describe(self, lang: str = DEFAULT_LANGUAGE) -> str:
        return tr("cmd.web_search.desc", lang, engine=self.engine_name)

    def to_dict(self) -> dict[str, Any]:
        return {
            "type": self.COMMAND_TYPE,
            "engine_name": self.engine_name,
            "url_template": self.url_template,
            "browser_cmd": self.browser_cmd,
        }

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> WebSearchCommand:
        return cls(
            engine_name=str(data.get("engine_name", "Bing")),
            url_template=str(data.get("url_template", DEFAULT_URL_TEMPLATE)),
            browser_cmd=str(data.get("browser_cmd", "")),
        )
