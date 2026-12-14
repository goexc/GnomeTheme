"""Main 780x560 light-flat 4-tab Settings Window matching FEATURE_SPEC §5.1–§5.2."""

from __future__ import annotations

from typing import Any, Callable

import gi

gi.require_version("Gtk", "4.0")
from gi.repository import Gtk

from .config_store import ConfigStore
from .dbus_client import WGesturesDBusClient
from .i18n import subscribe as subscribe_i18n
from .i18n import t
from .tab_about import TabAbout
from .tab_general import TabGeneral
from .tab_gestures import TabGestures
from .tab_hotzones import TabHotZones


class SettingsWindow(Gtk.ApplicationWindow):
    """WGestures 1.8.5.0-faithful light-flat 4-tab settings window."""

    _TABS: tuple[tuple[str, str], ...] = (
        ("gestures", "tab.gestures"),
        ("hotzones", "tab.hotzones"),
        ("general", "tab.general"),
        ("about", "tab.about"),
    )

    def __init__(
        self,
        app: Gtk.Application,
        store: ConfigStore,
        dbus: WGesturesDBusClient,
        on_open_quickstart: Callable[[], None] | None = None,
    ) -> None:
        super().__init__(application=app)
        self.add_css_class("wg-window")
        self.set_default_size(780, 560)
        self.set_size_request(720, 500)

        self._store = store
        self._dbus = dbus
        self._on_open_quickstart = on_open_quickstart

        root = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=0)

        # Flat Top 4-Tab Bar
        tabbar = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=2)
        tabbar.add_css_class("wg-tabbar")
        self._tab_btns: dict[str, Gtk.ToggleButton] = {}
        first_btn: Gtk.ToggleButton | None = None
        for tab_id, _label_key in self._TABS:
            btn = Gtk.ToggleButton()
            btn.add_css_class("wg-tab-btn")
            if first_btn is None:
                first_btn = btn
                btn.set_active(True)
            else:
                btn.set_group(first_btn)
            btn.connect("toggled", self._on_tab_toggled, tab_id)
            tabbar.append(btn)
            self._tab_btns[tab_id] = btn
        root.append(tabbar)

        # Tab Stack
        self._stack = Gtk.Stack()
        self._stack.set_vexpand(True)
        self._stack.set_hexpand(True)
        self._stack.set_transition_type(Gtk.StackTransitionType.NONE)

        self.tab_hotzones = TabHotZones(store, dbus)
        self.tab_general = TabGeneral(store, dbus)
        self.tab_about = TabAbout(dbus, on_open_quickstart=on_open_quickstart)
        self.tab_gestures = TabGestures(
            store, dbus, on_gestures_reset=self._on_external_gestures_change
        )

        self._stack.add_named(self.tab_gestures, "gestures")
        self._stack.add_named(self.tab_hotzones, "hotzones")
        self._stack.add_named(self.tab_general, "general")
        self._stack.add_named(self.tab_about, "about")
        self._stack.set_visible_child_name("gestures")
        root.append(self._stack)

        self.set_child(root)

        self._unsub_i18n = subscribe_i18n(self._on_language_changed)
        self._unsub_status = dbus.on_status_changed(self._on_status_changed)
        self.connect("destroy", self._on_destroy)

        self.retranslate()

    def _on_tab_toggled(self, btn: Gtk.ToggleButton, tab_id: str) -> None:
        if not btn.get_active():
            return
        self._stack.set_visible_child_name(tab_id)
        if tab_id == "about":
            self.tab_about.refresh_diagnostics()
        elif tab_id == "hotzones":
            self.tab_hotzones.reload_from_store()

    def select_tab(self, tab_id: str) -> None:
        btn = self._tab_btns.get(tab_id)
        if btn is not None:
            btn.set_active(True)

    def _on_external_gestures_change(self) -> None:
        self.tab_hotzones.reload_from_store()
        self.tab_general.reload_from_store()

    def reload_all_tabs(self) -> None:
        self.tab_gestures.reload_from_store()
        self.tab_hotzones.reload_from_store()
        self.tab_general.reload_from_store()
        self.tab_about.refresh_diagnostics()

    def _on_status_changed(self, status: dict[str, Any]) -> None:
        self.tab_about.apply_status_signal(status)

    def _on_language_changed(self, _lang: str) -> None:
        self.retranslate()

    def retranslate(self) -> None:
        self.set_title(t("app.title"))
        for tab_id, label_key in self._TABS:
            self._tab_btns[tab_id].set_label(t(label_key))
        self.tab_gestures.retranslate()
        self.tab_hotzones.retranslate()
        self.tab_general.retranslate()
        self.tab_about.retranslate()

    def _on_destroy(self, _win: Gtk.Widget) -> None:
        if self._unsub_i18n:
            self._unsub_i18n()
            self._unsub_i18n = None
        if self._unsub_status:
            self._unsub_status()
            self._unsub_status = None
