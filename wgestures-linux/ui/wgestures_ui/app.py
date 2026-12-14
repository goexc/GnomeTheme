"""Single-instance Gtk.Application (org.wgestures.Settings) hosting Settings, QuickStart, and SearchBox."""

from __future__ import annotations

import argparse
import sys
import time
from pathlib import Path
from typing import Sequence

import gi

gi.require_version("Gtk", "4.0")
gi.require_version("Gdk", "4.0")
from gi.repository import Gdk, Gio, GLib, Gtk

from . import APP_ID
from .config_store import ConfigStore
from .dbus_client import WGesturesDBusClient
from .i18n import set_language
from .quick_start import QuickStartWindow
from .search_box import SearchBoxWindow
from .settings_window import SettingsWindow


def _parse_cli_args(argv: Sequence[str]) -> argparse.Namespace:
    parser = argparse.ArgumentParser(prog="wgestures-ui", add_help=True)
    parser.add_argument("--settings", action="store_true", help="Open the Settings window (default)")
    parser.add_argument("--quickstart", action="store_true", help="Open the interactive Quick Start guide")
    parser.add_argument("--search-box", action="store_true", help="Open the frameless Web Search box")
    parser.add_argument("--engine", default="Bing", help="Search engine display name for --search-box")
    parser.add_argument(
        "--url-template",
        default="https://www.bing.com/search?q={0}",
        help="Search URL template containing {0} for --search-box",
    )
    parser.add_argument("--browser-cmd", default="", help="Optional custom browser command for --search-box")
    parser.add_argument(
        "--tab",
        choices=("gestures", "hotzones", "general", "about"),
        default=None,
        help="Select a specific tab in Settings",
    )
    args, _unknown = parser.parse_known_args(list(argv[1:]))
    return args


class WGesturesUIApp(Gtk.Application):
    """Single-instance GTK 4.16 UI controller enforcing light-flat styling and D-Bus integration."""

    def __init__(self) -> None:
        super().__init__(
            application_id=APP_ID,
            flags=Gio.ApplicationFlags.HANDLES_COMMAND_LINE,
        )
        self.store = ConfigStore()
        self.dbus = WGesturesDBusClient()
        self._settings_win: SettingsWindow | None = None
        self._quickstart_win: QuickStartWindow | None = None
        self._searchbox_win: SearchBoxWindow | None = None
        self._css_provider: Gtk.CssProvider | None = None
        self._unsub_search: object = None
        self._unsub_reload: object = None
        self._suppress_reload_until: float = 0.0

    def do_startup(self) -> None:
        Gtk.Application.do_startup(self)
        self._apply_light_flat_theme()

        cfg, _gestures = self.store.load()
        set_language(str(cfg.get("language", "zh-CN")))
        self.store.set_on_saved(self._on_store_saved)

        self._unsub_search = self.dbus.on_search_box_requested(self._on_search_box_signal)
        self._unsub_reload = self.dbus.on_config_reloaded(self._on_external_config_reloaded)

    def do_shutdown(self) -> None:
        self.dbus.close()
        Gtk.Application.do_shutdown(self)

    def _apply_light_flat_theme(self) -> None:
        settings = Gtk.Settings.get_default()
        if settings is not None:
            try:
                settings.set_property("gtk-application-prefer-dark-theme", False)
            except Exception:
                pass

        css_file = Path(__file__).resolve().parent / "style.css"
        display = Gdk.Display.get_default()
        if display is not None and css_file.is_file():
            provider = Gtk.CssProvider()
            provider.load_from_path(str(css_file))
            Gtk.StyleContext.add_provider_for_display(
                display,
                provider,
                Gtk.STYLE_PROVIDER_PRIORITY_USER,
            )
            self._css_provider = provider

    def _on_store_saved(self) -> None:
        self._suppress_reload_until = time.monotonic() + 1.2
        self.dbus.reload_config_async()

    def _on_external_config_reloaded(self) -> None:
        if time.monotonic() < self._suppress_reload_until:
            return
        cfg, _ = self.store.load()
        set_language(str(cfg.get("language", "zh-CN")))
        if self._settings_win is not None:
            self._settings_win.reload_all_tabs()

    def _on_search_box_signal(self, engine_name: str, url_template: str, browser_cmd: str) -> None:
        self.show_search_box(engine_name, url_template, browser_cmd)

    def do_activate(self) -> None:
        self.show_settings()

    def do_command_line(self, command_line: Gio.ApplicationCommandLine) -> int:
        argv = command_line.get_arguments()
        try:
            args = _parse_cli_args(argv)
        except SystemExit as exc:
            return int(exc.code) if isinstance(exc.code, int) else 0

        if args.search_box:
            self.show_search_box(args.engine, args.url_template, args.browser_cmd)
        elif args.quickstart:
            self.show_quickstart()
        else:
            self.show_settings(tab_id=args.tab)
        return 0

    def show_settings(self, tab_id: str | None = None) -> SettingsWindow:
        if self._settings_win is None:
            self._settings_win = SettingsWindow(
                self,
                self.store,
                self.dbus,
                on_open_quickstart=self.show_quickstart,
            )
            self._settings_win.connect("destroy", self._on_settings_destroyed)
        if tab_id:
            self._settings_win.select_tab(tab_id)
        self._settings_win.present()
        return self._settings_win

    def _on_settings_destroyed(self, _w: Gtk.Widget) -> None:
        self._settings_win = None

    def show_quickstart(self) -> QuickStartWindow:
        if self._quickstart_win is None:
            self._quickstart_win = QuickStartWindow(
                self,
                self.store,
                on_open_settings=self.show_settings,
            )
            self._quickstart_win.connect("destroy", self._on_quickstart_destroyed)
        self._quickstart_win.present()
        return self._quickstart_win

    def _on_quickstart_destroyed(self, _w: Gtk.Widget) -> None:
        self._quickstart_win = None

    def show_search_box(
        self,
        engine_name: str = "Bing",
        url_template: str = "https://www.bing.com/search?q={0}",
        browser_cmd: str = "",
    ) -> SearchBoxWindow:
        if self._searchbox_win is None:
            self._searchbox_win = SearchBoxWindow(self, engine_name, url_template, browser_cmd)
            self._searchbox_win.connect("destroy", self._on_searchbox_destroyed)
        else:
            self._searchbox_win.configure(engine_name, url_template, browser_cmd)
        self._searchbox_win.present_and_focus()
        return self._searchbox_win

    def _on_searchbox_destroyed(self, _w: Gtk.Widget) -> None:
        self._searchbox_win = None


def main(argv: list[str] | None = None) -> int:
    GLib.set_prgname("wgestures-ui")
    GLib.set_application_name("WGestures")
    app = WGesturesUIApp()
    return app.run(sys.argv if argv is None else argv)
