"""Frameless single-line Web Search popup (SearchBoxWindow) matching FEATURE_SPEC §5.3."""

from __future__ import annotations

import shlex
import subprocess
import urllib.parse
from typing import Callable

import gi

gi.require_version("Gtk", "4.0")
gi.require_version("Gdk", "4.0")
from gi.repository import Gdk, Gio, GLib, Gtk

from .i18n import subscribe as subscribe_i18n
from .i18n import t


def build_search_url(url_template: str, query: str) -> str:
    """Safely encode query into url_template containing {0}."""
    encoded = urllib.parse.quote_plus(query.strip())
    tmpl = (url_template or "https://www.bing.com/search?q={0}").strip()
    if "{0}" in tmpl:
        return tmpl.replace("{0}", encoded)
    return tmpl + encoded


def launch_browser_url(url: str, browser_cmd: str = "") -> bool:
    """Open URL with optional custom browser command or system default handler."""
    cmd_str = (browser_cmd or "").strip()
    if cmd_str:
        try:
            argv = shlex.split(cmd_str)
            if argv:
                argv.append(url)
                subprocess.Popen(
                    argv,
                    stdin=subprocess.DEVNULL,
                    stdout=subprocess.DEVNULL,
                    stderr=subprocess.DEVNULL,
                    start_new_session=True,
                )
                return True
        except Exception:
            pass

    try:
        Gio.AppInfo.launch_default_for_uri(url, None)
        return True
    except Exception:
        try:
            subprocess.Popen(
                ["xdg-open", url],
                stdin=subprocess.DEVNULL,
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
                start_new_session=True,
            )
            return True
        except Exception:
            return False


class SearchBoxWindow(Gtk.ApplicationWindow):
    """Minimalist frameless single-row web search box launched when WebSearch has no selection."""

    def __init__(
        self,
        app: Gtk.Application | None = None,
        engine_name: str = "Bing",
        url_template: str = "https://www.bing.com/search?q={0}",
        browser_cmd: str = "",
    ) -> None:
        super().__init__(application=app)
        self.add_css_class("wg-search-window")
        self.set_decorated(False)
        self.set_resizable(False)
        self.set_default_size(460, 50)

        self._engine_name = engine_name or "Bing"
        self._url_template = url_template or "https://www.bing.com/search?q={0}"
        self._browser_cmd = browser_cmd or ""
        self._armed_for_focus_close = False
        self._arm_timer_id: int = 0

        row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
        row.set_margin_top(8)
        row.set_margin_bottom(8)
        row.set_margin_start(10)
        row.set_margin_end(10)

        self._chip = Gtk.Label()
        self._chip.add_css_class("wg-search-chip")
        row.append(self._chip)

        self._entry = Gtk.Entry()
        self._entry.set_hexpand(True)
        self._entry.connect("activate", self._on_submit)
        row.append(self._entry)

        self._btn_search = Gtk.Button()
        self._btn_search.add_css_class("wg-btn-primary")
        self._btn_search.connect("clicked", self._on_submit)
        row.append(self._btn_search)

        self.set_child(row)

        key_ctrl = Gtk.EventControllerKey()
        key_ctrl.connect("key-pressed", self._on_key_pressed)
        self.add_controller(key_ctrl)

        self.connect("notify::is-active", self._on_active_changed)
        self._unsub_i18n: Callable[[], None] | None = subscribe_i18n(lambda _l: self.retranslate())
        self.connect("destroy", self._on_destroy)

        self.configure(self._engine_name, self._url_template, self._browser_cmd)

    def configure(self, engine_name: str, url_template: str, browser_cmd: str) -> None:
        self._engine_name = engine_name or "Bing"
        self._url_template = url_template or "https://www.bing.com/search?q={0}"
        self._browser_cmd = browser_cmd or ""
        self._entry.set_text("")
        self.retranslate()

    def present_and_focus(self) -> None:
        self._armed_for_focus_close = False
        if self._arm_timer_id:
            GLib.source_remove(self._arm_timer_id)
        self.present()
        self._entry.grab_focus()
        # Brief grace period so initial Wayland focus settle does not immediately close the popup
        self._arm_timer_id = GLib.timeout_add(350, self._arm_focus_close)

    def _arm_focus_close(self) -> bool:
        self._arm_timer_id = 0
        self._armed_for_focus_close = True
        return False

    def _on_active_changed(self, _win: Gtk.Window, _pspec: object) -> None:
        if self._armed_for_focus_close and not self.is_active():
            self.close()

    def _on_key_pressed(
        self,
        _ctrl: Gtk.EventControllerKey,
        keyval: int,
        _keycode: int,
        _state: Gdk.ModifierType,
    ) -> bool:
        if keyval == Gdk.KEY_Escape:
            self.close()
            return True
        return False

    def _on_submit(self, _widget: object) -> None:
        query = self._entry.get_text().strip()
        if not query:
            self.close()
            return
        url = build_search_url(self._url_template, query)
        launch_browser_url(url, self._browser_cmd)
        self.close()

    def retranslate(self) -> None:
        self.set_title(t("searchbox.title"))
        self._chip.set_text(self._engine_name)
        self._entry.set_placeholder_text(t("searchbox.placeholder", engine=self._engine_name))
        self._btn_search.set_label(t("searchbox.search_btn"))

    def _on_destroy(self, _w: Gtk.Widget) -> None:
        if self._arm_timer_id:
            GLib.source_remove(self._arm_timer_id)
            self._arm_timer_id = 0
        if self._unsub_i18n:
            self._unsub_i18n()
            self._unsub_i18n = None
