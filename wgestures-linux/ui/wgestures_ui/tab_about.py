"""Tab 4 (About): Original SVG logo, version, live inputd/daemon/shell diagnostics, Quick Start & changelog."""

from __future__ import annotations

from typing import Any, Callable

import gi

gi.require_version("Gtk", "4.0")
from gi.repository import Gtk

from . import __version__, asset_path
from .dbus_client import WGesturesDBusClient
from .i18n import t


class TabAbout(Gtk.ScrolledWindow):
    """About & live architecture health diagnostics tab matching FEATURE_SPEC §5.2 item 4."""

    def __init__(
        self,
        dbus: WGesturesDBusClient,
        on_open_quickstart: Callable[[], None] | None = None,
    ) -> None:
        super().__init__()
        self.add_css_class("wg-content")
        self.set_policy(Gtk.PolicyType.NEVER, Gtk.PolicyType.AUTOMATIC)
        self._dbus = dbus
        self._on_open_quickstart = on_open_quickstart
        self._last_status: dict[str, Any] = {}
        self._last_shell_ping: tuple[bool, str] = (False, "")

        root = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=12)
        root.set_margin_top(16)
        root.set_margin_bottom(16)
        root.set_margin_start(18)
        root.set_margin_end(18)

        # Header banner with original SVG Logo
        hdr = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=14)
        logo_file = asset_path("icons", "wgestures-logo.svg")
        if logo_file.is_file():
            logo = Gtk.Image.new_from_file(str(logo_file))
        else:
            logo = Gtk.Image.new_from_icon_name("input-mouse")
        logo.set_pixel_size(60)
        hdr.append(logo)

        title_col = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=3)
        title_col.set_hexpand(True)
        title_row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
        self._app_name_lbl = Gtk.Label(xalign=0.0)
        self._app_name_lbl.add_css_class("wg-title-md")
        self._ver_badge = Gtk.Label()
        self._ver_badge.add_css_class("wg-badge")
        title_row.append(self._app_name_lbl)
        title_row.append(self._ver_badge)

        self._sub_lbl = Gtk.Label(xalign=0.0, wrap=True)
        self._sub_lbl.add_css_class("wg-muted")
        title_col.append(title_row)
        title_col.append(self._sub_lbl)
        hdr.append(title_col)

        btn_col = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=6)
        btn_col.set_valign(Gtk.Align.CENTER)
        self._btn_qs = Gtk.Button()
        self._btn_qs.add_css_class("wg-btn-primary")
        self._btn_qs.connect("clicked", lambda _b: self._on_open_quickstart() if self._on_open_quickstart else None)
        self._btn_refresh = Gtk.Button()
        self._btn_refresh.add_css_class("wg-btn")
        self._btn_refresh.connect("clicked", lambda _b: self.refresh_diagnostics())
        btn_col.append(self._btn_qs)
        btn_col.append(self._btn_refresh)
        hdr.append(btn_col)
        root.append(hdr)

        # Runtime Diagnostics Box
        diag_box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=7)
        diag_box.add_css_class("wg-diag-box")

        self._diag_hdr = Gtk.Box()
        self._diag_hdr.add_css_class("wg-section-header")
        self._diag_hdr.append(Gtk.Label(xalign=0.0))
        diag_box.append(self._diag_hdr)

        diag_grid = Gtk.Grid(column_spacing=12, row_spacing=6)
        self._lbl_daemon = Gtk.Label(xalign=0.0)
        self._lbl_daemon.set_hexpand(True)
        self._pill_daemon = Gtk.Label()
        diag_grid.attach(self._lbl_daemon, 0, 0, 1, 1)
        diag_grid.attach(self._pill_daemon, 1, 0, 1, 1)

        self._lbl_inputd = Gtk.Label(xalign=0.0)
        self._lbl_inputd.set_hexpand(True)
        self._pill_inputd = Gtk.Label()
        diag_grid.attach(self._lbl_inputd, 0, 1, 1, 1)
        diag_grid.attach(self._pill_inputd, 1, 1, 1, 1)

        self._lbl_shell = Gtk.Label(xalign=0.0)
        self._lbl_shell.set_hexpand(True)
        self._pill_shell = Gtk.Label()
        diag_grid.attach(self._lbl_shell, 0, 2, 1, 1)
        diag_grid.attach(self._pill_shell, 1, 2, 1, 1)

        self._lbl_active = Gtk.Label(xalign=0.0)
        self._lbl_active.set_hexpand(True)
        self._val_active = Gtk.Label(xalign=1.0)
        self._val_active.add_css_class("wg-muted")
        diag_grid.attach(self._lbl_active, 0, 3, 1, 1)
        diag_grid.attach(self._val_active, 1, 3, 1, 1)

        diag_box.append(diag_grid)

        self._offline_hint = Gtk.Label(xalign=0.0, wrap=True)
        self._offline_hint.add_css_class("wg-info-banner")
        self._offline_hint.set_visible(False)
        diag_box.append(self._offline_hint)
        root.append(diag_box)

        # Changelog Section
        self._cl_hdr = Gtk.Box()
        self._cl_hdr.add_css_class("wg-section-header")
        self._cl_hdr.append(Gtk.Label(xalign=0.0))
        root.append(self._cl_hdr)

        self._cl_body = Gtk.Label(xalign=0.0, wrap=True)
        self._cl_body.set_selectable(True)
        self._cl_body.add_css_class("wg-muted")
        root.append(self._cl_body)

        self.set_child(root)
        self.retranslate()
        self.refresh_diagnostics()

    def refresh_diagnostics(self) -> None:
        self._last_status = self._dbus.get_status()
        self._last_shell_ping = self._dbus.ping_shell()
        self._render_status()

    def apply_status_signal(self, status: dict[str, Any]) -> None:
        self._last_status = dict(status)
        self._render_status()

    @staticmethod
    def _set_pill(lbl: Gtk.Label, text: str, style: str) -> None:
        for cls in ("wg-status-ok", "wg-status-warn", "wg-status-off"):
            lbl.remove_css_class(cls)
        lbl.add_css_class(style)
        lbl.set_text(text)

    def _render_status(self) -> None:
        st = self._last_status
        daemon_up = bool(st.get("daemon_connected", False))
        paused = bool(st.get("paused", False))
        inputd_up = bool(st.get("inputd_connected", False))
        shell_ping_ok, shell_ver = self._last_shell_ping
        shell_up = bool(st.get("shell_connected", False)) or shell_ping_ok

        if daemon_up:
            ver_suffix = f" ({st['version']})" if st.get("version") else ""
            if paused:
                self._set_pill(self._pill_daemon, t("about.status_paused") + ver_suffix, "wg-status-warn")
            else:
                self._set_pill(self._pill_daemon, t("about.status_running") + ver_suffix, "wg-status-ok")
        else:
            self._set_pill(self._pill_daemon, t("about.status_offline"), "wg-status-off")

        if inputd_up:
            self._set_pill(self._pill_inputd, t("about.status_connected"), "wg-status-ok")
        else:
            self._set_pill(self._pill_inputd, t("about.status_offline"), "wg-status-off")

        if shell_up:
            sv = f" (v{shell_ver})" if shell_ver else ""
            self._set_pill(self._pill_shell, t("about.status_connected") + sv, "wg-status-ok")
        else:
            self._set_pill(self._pill_shell, t("about.status_offline"), "wg-status-off")

        active = str(st.get("active_app", "")).strip() or "—"
        self._val_active.set_text(active)
        self._offline_hint.set_visible(not (daemon_up and inputd_up and shell_up))

    def retranslate(self) -> None:
        self._app_name_lbl.set_text(t("app.name"))
        self._ver_badge.set_text(t("about.version", version=__version__))
        self._sub_lbl.set_text(t("app.subtitle"))
        self._btn_qs.set_label(t("about.open_quickstart"))
        self._btn_refresh.set_label(t("common.refresh"))
        self._diag_hdr.get_first_child().set_text(t("about.diag_title"))  # type: ignore[union-attr]
        self._lbl_daemon.set_text(t("about.diag_daemon"))
        self._lbl_inputd.set_text(t("about.diag_inputd"))
        self._lbl_shell.set_text(t("about.diag_shell"))
        self._lbl_active.set_text(t("about.diag_active_app"))
        self._offline_hint.set_text(t("about.offline_hint"))
        self._cl_hdr.get_first_child().set_text(t("about.changelog_title"))  # type: ignore[union-attr]
        self._cl_body.set_text(t("about.changelog_body"))
        self._render_status()
