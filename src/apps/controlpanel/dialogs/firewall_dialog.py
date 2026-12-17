#!/usr/bin/env python3
"""
Aero7 Control Panel - Native Windows Firewall (`firewall.cpl` / `firewalld`).

Provides:
  - Pure-stdlib `firewall-cmd` backend (`query_firewalld_status`, `parse_firewall_cmd_list_all`,
    `parse_firewall_cmd_active_zones`) with graceful read-only fallback when `firewalld` is
    inactive, missing, or unprivileged.
  - Strict input validation & safe `pkexec` command builders (never forwards user runtime env,
    never uses `shell=True`, never touches protected host services).
  - Clean-room Cairo green/red Windows 7 Firewall shield artwork (`make_firewall_shield_icon`).
  - Native GTK4 modals:
      * `Aero7FirewallAppsDialog(Aero7DialogWindow)` ("Allow a program or feature through Windows Firewall")
      * `Aero7FirewallToggleDialog(Aero7DialogWindow)` ("Turn Windows Firewall on or off")
"""

from __future__ import annotations

import math
import re
import shutil
import subprocess
import threading
from typing import Any, Callable, Sequence

_HAS_GTK = False

try:
    import cairo
    import gi

    gi.require_version("Gtk", "4.0")
    gi.require_version("Pango", "1.0")
    from gi.repository import GLib, Gtk, Pango  # noqa: E402

    from common.aero7_window import (  # noqa: E402
        Aero7DialogWindow,
        BaseI18n,
        load_aero7_gsettings,
        make_dialog_footer,
        show_aero7_info_dialog,
        show_aero7_prompt_dialog,
    )
    from .. import ensure_controlpanel_css  # noqa: E402
    from ..cp_i18n import CP_STRINGS  # noqa: E402

    _HAS_GTK = True
except Exception:
    _HAS_GTK = False
    cairo = None  # type: ignore[assignment]
    GLib = None  # type: ignore[assignment]
    Gtk = None  # type: ignore[assignment]
    Pango = None  # type: ignore[assignment]
    Aero7DialogWindow = object  # type: ignore[assignment,misc]
    CP_STRINGS = {}  # type: ignore[assignment]

    def load_aero7_gsettings() -> Any:
        return None

    class BaseI18n:  # type: ignore[no-redef]
        def __init__(self, strings: dict[str, dict[str, str]], settings: Any = None) -> None:
            self._strings = strings
            self.settings = settings
            self.lang = "en"

        def t(self, key: str, **kwargs: Any) -> str:
            tbl = self._strings.get(self.lang) or self._strings.get("en", {})
            raw = tbl.get(key) or self._strings.get("en", {}).get(key) or key
            if kwargs:
                try:
                    return raw.format(**kwargs)
                except Exception:
                    return raw
            return raw


# ---------------------------------------------------------------------------
# Strict Input Validators & Safe `pkexec` Command Builders (Zero User Env Forwarding)
# ---------------------------------------------------------------------------

_FW_SERVICE_RE = re.compile(r"^[a-zA-Z0-9][a-zA-Z0-9_.-]{0,63}$")
_FW_ZONE_RE = re.compile(r"^[a-zA-Z0-9][a-zA-Z0-9_.-]{0,63}$")
_FW_PORT_RE = re.compile(r"^(\d{1,5})(?:-(\d{1,5}))?/(tcp|udp)$", re.IGNORECASE)

PRIVATE_ZONE_NAMES: frozenset[str] = frozenset({"home", "work", "internal", "trusted", "FedoraWorkstation"})
PUBLIC_ZONE_NAMES: frozenset[str] = frozenset({"public", "external", "dmz", "drop", "block"})


def is_valid_firewall_service(service: str) -> bool:
    """Validate a `firewalld` service identifier against option/shell injection."""
    name = (service or "").strip()
    if not name or name.startswith("-"):
        return False
    return bool(_FW_SERVICE_RE.match(name))


def is_valid_firewall_zone(zone: str) -> bool:
    """Validate a `firewalld` zone identifier."""
    name = (zone or "").strip()
    if not name or name.startswith("-"):
        return False
    return bool(_FW_ZONE_RE.match(name))


def is_valid_firewall_port(port_spec: str) -> bool:
    """Validate `PORT/tcp`, `PORT/udp`, or `START-END/tcp|udp` with ports in 1..65535."""
    raw = (port_spec or "").strip().lower()
    m = _FW_PORT_RE.match(raw)
    if not m:
        return False
    p1 = int(m.group(1))
    p2 = int(m.group(2)) if m.group(2) is not None else p1
    if not (1 <= p1 <= 65535 and 1 <= p2 <= 65535):
        return False
    return p1 <= p2


def _zone_flags(zone: str | None) -> list[str]:
    if not zone:
        return []
    z = zone.strip()
    if not is_valid_firewall_zone(z):
        raise ValueError(f"Invalid firewalld zone: {zone!r}")
    return [f"--zone={z}"]


def build_firewall_add_service_cmds(service: str, zone: str | None = None) -> list[list[str]]:
    """Return safe list-form `pkexec firewall-cmd` commands to allow a service persistently + reload."""
    svc = (service or "").strip()
    if not is_valid_firewall_service(svc):
        raise ValueError(f"Invalid firewalld service name: {service!r}")
    zflags = _zone_flags(zone)
    return [
        ["pkexec", "firewall-cmd", "--permanent", *zflags, f"--add-service={svc}"],
        ["pkexec", "firewall-cmd", "--reload"],
    ]


def build_firewall_remove_service_cmds(service: str, zone: str | None = None) -> list[list[str]]:
    """Return safe list-form `pkexec firewall-cmd` commands to remove a service persistently + reload."""
    svc = (service or "").strip()
    if not is_valid_firewall_service(svc):
        raise ValueError(f"Invalid firewalld service name: {service!r}")
    zflags = _zone_flags(zone)
    return [
        ["pkexec", "firewall-cmd", "--permanent", *zflags, f"--remove-service={svc}"],
        ["pkexec", "firewall-cmd", "--reload"],
    ]


def build_firewall_add_port_cmds(port_spec: str, zone: str | None = None) -> list[list[str]]:
    """Return safe list-form `pkexec firewall-cmd` commands to open a TCP/UDP port persistently + reload."""
    spec = (port_spec or "").strip().lower()
    if not is_valid_firewall_port(spec):
        raise ValueError(f"Invalid firewalld port specification: {port_spec!r}")
    zflags = _zone_flags(zone)
    return [
        ["pkexec", "firewall-cmd", "--permanent", *zflags, f"--add-port={spec}"],
        ["pkexec", "firewall-cmd", "--reload"],
    ]


def build_firewall_remove_port_cmds(port_spec: str, zone: str | None = None) -> list[list[str]]:
    """Return safe list-form `pkexec firewall-cmd` commands to close a TCP/UDP port persistently + reload."""
    spec = (port_spec or "").strip().lower()
    if not is_valid_firewall_port(spec):
        raise ValueError(f"Invalid firewalld port specification: {port_spec!r}")
    zflags = _zone_flags(zone)
    return [
        ["pkexec", "firewall-cmd", "--permanent", *zflags, f"--remove-port={spec}"],
        ["pkexec", "firewall-cmd", "--reload"],
    ]


def build_firewall_toggle_cmd(enable: bool) -> list[str]:
    """Return safe list-form `pkexec systemctl` command to enable/start or disable/stop `firewalld`."""
    action = "enable" if enable else "disable"
    return ["pkexec", "systemctl", action, "--now", "firewalld"]


# ---------------------------------------------------------------------------
# Pure Deterministic `firewall-cmd` Output Parsers & Status Query
# ---------------------------------------------------------------------------

def parse_firewall_cmd_list_all(text: str) -> dict[str, Any]:
    """
    Parse `firewall-cmd --list-all` output into a structured zone summary dict.

    Example input:
      public (active)
        target: default
        icmp-block-inversion: no
        interfaces: enp3s0
        sources:
        services: cockpit dhcpv6-client mdns ssh
        ports: 8080/tcp 5353/udp
        protocols:
        forward: yes
        masquerade: no
    """
    result: dict[str, Any] = {
        "zone": "",
        "active": False,
        "target": "default",
        "interfaces": [],
        "sources": [],
        "services": [],
        "ports": [],
        "protocols": [],
        "masquerade": False,
    }
    lines = [ln.rstrip() for ln in (text or "").splitlines() if ln.strip()]
    if not lines:
        return result

    first = lines[0].strip()
    m = re.match(r"^([A-Za-z0-9_.-]+)(?:\s*\(([^)]*)\))?", first)
    if m and ":" not in first:
        result["zone"] = m.group(1)
        flags = (m.group(2) or "").lower()
        result["active"] = "active" in flags
        body_lines = lines[1:]
    else:
        body_lines = lines

    for raw in body_lines:
        stripped = raw.strip()
        if ":" not in stripped:
            continue
        key, val = stripped.split(":", 1)
        k = key.strip().lower()
        v = val.strip()
        if k == "target":
            result["target"] = v or "default"
        elif k in ("interfaces", "sources", "services", "ports", "protocols"):
            result[k] = [tok for tok in v.split() if tok]
        elif k == "masquerade":
            result["masquerade"] = v.lower() in ("yes", "true", "on", "1")
    return result


def parse_firewall_cmd_active_zones(text: str) -> dict[str, dict[str, list[str]]]:
    """
    Parse `firewall-cmd --get-active-zones` output into `{zone: {"interfaces": [...], "sources": [...]}}`.
    """
    zones: dict[str, dict[str, list[str]]] = {}
    current_zone: str | None = None
    for raw in (text or "").splitlines():
        if not raw.strip():
            continue
        if not raw[0].isspace():
            zname = raw.strip().split()[0]
            current_zone = zname
            zones.setdefault(zname, {"interfaces": [], "sources": []})
        elif current_zone is not None and ":" in raw:
            k, v = raw.strip().split(":", 1)
            kl = k.strip().lower()
            if kl in ("interfaces", "sources"):
                zones[current_zone][kl] = [tok for tok in v.split() if tok]
    return zones


def _default_run_cmd(argv: Sequence[str], timeout: float = 5.0) -> tuple[int, str, str]:
    try:
        res = subprocess.run(
            list(argv),
            capture_output=True,
            text=True,
            timeout=timeout,
            check=False,
        )
        return int(res.returncode), res.stdout or "", res.stderr or ""
    except (OSError, subprocess.SubprocessError) as exc:
        return 127, "", str(exc)


def query_firewalld_status(
    *,
    which_fn: Callable[[str], str | None] = shutil.which,
    run_fn: Callable[[Sequence[str]], tuple[int, str, str]] | None = None,
) -> dict[str, Any]:
    """
    Query `firewalld` status, default zone, active zones, interfaces, allowed services,
    and allowed TCP/UDP ports with graceful read-only fallback when inactive or unprivileged.
    """
    runner = run_fn or (lambda argv: _default_run_cmd(argv, timeout=5.0))
    status: dict[str, Any] = {
        "state": "unavailable",
        "active": False,
        "default_zone": "",
        "active_zones": {},
        "interfaces": [],
        "services": [],
        "ports": [],
        "private_connected": False,
        "public_connected": False,
        "private_interfaces": [],
        "public_interfaces": [],
        "read_only": False,
        "error": "",
    }

    fw_bin = which_fn("firewall-cmd")
    sys_bin = which_fn("systemctl")

    if not fw_bin:
        # Probe systemd unit state even if firewall-cmd CLI is missing
        if sys_bin:
            rc, out, _ = runner(["systemctl", "is-active", "firewalld"])
            st = out.strip().lower()
            if rc == 0 and st == "active":
                status["state"] = "running"
                status["active"] = True
                status["read_only"] = True
            elif st in ("inactive", "dead", "failed"):
                status["state"] = "not running"
                status["active"] = False
        status["read_only"] = True
        status["error"] = "firewall-cmd not installed"
        return status

    rc_st, out_st, err_st = runner(["firewall-cmd", "--state"])
    st_text = (out_st or "").strip().lower()
    err_low = (err_st or "").strip().lower()

    if rc_st == 0 and st_text == "running":
        status["state"] = "running"
        status["active"] = True
    elif "not running" in st_text or "not running" in err_low:
        status["state"] = "not running"
        status["active"] = False
        return status
    else:
        # Unprivileged / D-Bus auth error fallback via `systemctl is-active firewalld`
        if sys_bin:
            rc_u, out_u, _ = runner(["systemctl", "is-active", "firewalld"])
            u_st = (out_u or "").strip().lower()
            if rc_u == 0 and u_st == "active":
                status["state"] = "running"
                status["active"] = True
                status["read_only"] = True
                status["error"] = (err_st or "Authorization required for firewall-cmd").strip()
                return status
            if u_st in ("inactive", "dead", "failed"):
                status["state"] = "not running"
                status["active"] = False
                status["read_only"] = True
                return status
        status["state"] = "unavailable"
        status["active"] = False
        status["read_only"] = True
        status["error"] = (err_st or st_text or "firewalld unavailable").strip()
        return status

    # Running: query default zone, active zones, and full list-all
    rc_dz, out_dz, _ = runner(["firewall-cmd", "--get-default-zone"])
    if rc_dz == 0 and out_dz.strip():
        status["default_zone"] = out_dz.strip().splitlines()[0].strip()

    rc_az, out_az, _ = runner(["firewall-cmd", "--get-active-zones"])
    if rc_az == 0 and out_az.strip():
        status["active_zones"] = parse_firewall_cmd_active_zones(out_az)

    rc_la, out_la, err_la = runner(["firewall-cmd", "--list-all"])
    if rc_la == 0 and out_la.strip():
        parsed = parse_firewall_cmd_list_all(out_la)
        if not status["default_zone"] and parsed["zone"]:
            status["default_zone"] = parsed["zone"]
        status["interfaces"] = list(parsed["interfaces"])
        status["services"] = sorted(set(parsed["services"]))
        status["ports"] = sorted(set(parsed["ports"]))
    elif err_la.strip():
        status["read_only"] = True
        status["error"] = err_la.strip()

    # Classify interfaces across private vs public zones for the two Win7 shield cards
    priv_ifaces: list[str] = []
    pub_ifaces: list[str] = []
    if status["active_zones"]:
        for zname, zdata in status["active_zones"].items():
            z_ifs = list(zdata.get("interfaces") or [])
            if zname in PRIVATE_ZONE_NAMES:
                priv_ifaces.extend(z_ifs)
            else:
                pub_ifaces.extend(z_ifs)
    elif status["interfaces"]:
        if status["default_zone"] in PRIVATE_ZONE_NAMES:
            priv_ifaces.extend(status["interfaces"])
        else:
            pub_ifaces.extend(status["interfaces"])

    status["private_interfaces"] = sorted(set(priv_ifaces))
    status["public_interfaces"] = sorted(set(pub_ifaces))
    status["private_connected"] = bool(priv_ifaces)
    status["public_connected"] = bool(pub_ifaces)
    return status


# ---------------------------------------------------------------------------
# Clean-Room Cairo Windows 7 Firewall Green / Red Shield Icon
# ---------------------------------------------------------------------------

def make_firewall_shield_icon(active: bool, size: int = 34) -> Gtk.DrawingArea:
    """Draw a clean-room glossy Windows 7 green-check or red-X Firewall shield."""
    da = Gtk.DrawingArea()
    da.set_content_width(size)
    da.set_content_height(size)
    da.set_valign(Gtk.Align.CENTER)

    def _draw(_area: Gtk.DrawingArea, cr: Any, w: int, h: int) -> None:
        s = float(min(w, h))
        cx = w / 2.0
        pad = s * 0.08
        top = pad
        mid_y = s * 0.56
        bot = s - pad
        half_w = s * 0.38

        # Shield outline path
        cr.new_path()
        cr.move_to(cx, top)
        cr.line_to(cx + half_w, top + s * 0.14)
        cr.line_to(cx + half_w * 0.92, mid_y)
        cr.curve_to(cx + half_w * 0.80, s * 0.78, cx + s * 0.14, s * 0.88, cx, bot)
        cr.curve_to(cx - s * 0.14, s * 0.88, cx - half_w * 0.80, s * 0.78, cx - half_w * 0.92, mid_y)
        cr.line_to(cx - half_w, top + s * 0.14)
        cr.close_path()

        grad = cairo.LinearGradient(0.0, top, 0.0, bot)
        if active:
            grad.add_color_stop_rgb(0.0, 0.42, 0.82, 0.36)
            grad.add_color_stop_rgb(0.55, 0.18, 0.62, 0.22)
            grad.add_color_stop_rgb(1.0, 0.10, 0.44, 0.14)
        else:
            grad.add_color_stop_rgb(0.0, 0.92, 0.36, 0.32)
            grad.add_color_stop_rgb(0.55, 0.78, 0.14, 0.14)
            grad.add_color_stop_rgb(1.0, 0.56, 0.08, 0.08)
        cr.set_source(grad)
        cr.fill_preserve()

        cr.set_source_rgba(1.0, 1.0, 1.0, 0.72)
        cr.set_line_width(max(1.0, s * 0.045))
        cr.stroke()

        # White checkmark (On) or crisp X (Off)
        cr.set_source_rgb(1.0, 1.0, 1.0)
        cr.set_line_cap(cairo.LINE_CAP_ROUND)
        cr.set_line_join(cairo.LINE_JOIN_ROUND)
        cr.set_line_width(max(2.0, s * 0.10))
        if active:
            cr.move_to(cx - s * 0.18, s * 0.50)
            cr.line_to(cx - s * 0.04, s * 0.64)
            cr.line_to(cx + s * 0.20, s * 0.36)
            cr.stroke()
        else:
            r = s * 0.15
            cy = s * 0.49
            cr.move_to(cx - r, cy - r)
            cr.line_to(cx + r, cy + r)
            cr.move_to(cx + r, cy - r)
            cr.line_to(cx - r, cy + r)
            cr.stroke()

    da.set_draw_func(_draw)
    return da


# ---------------------------------------------------------------------------
# Helpers for Modal Dialogs
# ---------------------------------------------------------------------------

def _resolve_cp_i18n(parent: Any | None = None, i18n: Any | None = None) -> BaseI18n:
    if i18n is not None and hasattr(i18n, "t"):
        return i18n
    parent_i18n = getattr(parent, "i18n", None)
    if parent_i18n is not None and hasattr(parent_i18n, "t"):
        return parent_i18n
    gs = getattr(parent, "gsettings", None) if parent is not None else load_aero7_gsettings()
    return BaseI18n(CP_STRINGS, gs)


def _run_cmd_sequence(cmds: Sequence[Sequence[str]]) -> tuple[bool, str]:
    for argv in cmds:
        rc, out, err = _default_run_cmd(argv, timeout=30.0)
        if rc != 0:
            msg = (err or out or f"Exit status {rc}").strip()
            return False, msg
    return True, ""


# ---------------------------------------------------------------------------
# Modal 1: "Allow a program or feature through Windows Firewall"
# ---------------------------------------------------------------------------

class Aero7FirewallAppsDialog(Aero7DialogWindow):
    """Win7 'Allowed Programs' modal backed by `pkexec firewall-cmd`."""

    def __init__(
        self,
        parent: Any | None,
        *,
        i18n: Any | None = None,
        status: dict[str, Any] | None = None,
        on_changed: Callable[[], None] | None = None,
    ) -> None:
        if not _HAS_GTK:
            raise RuntimeError("GTK4 / PyGObject is required to instantiate Aero7FirewallAppsDialog")
        ensure_controlpanel_css()
        self.i18n = _resolve_cp_i18n(parent, i18n)
        self._on_changed = on_changed
        self._destroyed = False
        self._busy = False
        self._status = dict(status) if status is not None else query_firewalld_status()
        self._row_meta: dict[Any, tuple[str, str]] = {}
        self._selected: tuple[str, str] | None = None
        t = self.i18n.t

        super().__init__(
            parent,
            title=t("fw.apps.title"),
            icon_name="security-high",
            width=560,
            height=460,
            modal=True,
            resizable=True,
            white_client=False,
        )
        self.add_css_class("cp-fw-apps-dialog")
        self._build_ui()
        self._populate_rows()
        self.connect("destroy", self._on_destroy)

    def _build_ui(self) -> None:
        t = self.i18n.t
        body = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8)
        body.set_margin_top(12)
        body.set_margin_bottom(8)
        body.set_margin_start(14)
        body.set_margin_end(14)
        body.set_vexpand(True)

        heading = Gtk.Label(label=t("fw.apps.heading"), xalign=0.0)
        heading.add_css_class("cp-page-title")
        heading.set_wrap(True)
        body.append(heading)

        desc = Gtk.Label(label=t("fw.apps.desc"), xalign=0.0)
        desc.add_css_class("cp-page-subtitle")
        desc.set_wrap(True)
        body.append(desc)

        # Sunken rule table
        sunken = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=0)
        sunken.add_css_class("cp-mmc-sunken")
        sunken.set_vexpand(True)

        hdr = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
        hdr.add_css_class("cp-disk-table-hdr")
        h1 = Gtk.Label(label=t("fw.apps.col_name"), xalign=0.0)
        h1.set_hexpand(True)
        h2 = Gtk.Label(label=t("fw.apps.col_type"), xalign=0.0)
        h2.set_size_request(96, -1)
        h3 = Gtk.Label(label=t("fw.apps.col_zone"), xalign=0.0)
        h3.set_size_request(110, -1)
        hdr.append(h1)
        hdr.append(h2)
        hdr.append(h3)
        sunken.append(hdr)

        sw = Gtk.ScrolledWindow()
        sw.set_policy(Gtk.PolicyType.AUTOMATIC, Gtk.PolicyType.AUTOMATIC)
        sw.set_vexpand(True)

        self.rule_list = Gtk.ListBox()
        self.rule_list.add_css_class("cp-mmc-tree")
        self.rule_list.set_selection_mode(Gtk.SelectionMode.SINGLE)
        self.rule_list.connect("row-selected", self._on_row_selected)
        sw.set_child(self.rule_list)
        sunken.append(sw)
        body.append(sunken)

        # Action buttons (`Add Service...`, `Add Port...`, `Remove`)
        act_row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
        self.btn_add_svc = Gtk.Button(label=t("fw.apps.add_service"))
        self.btn_add_svc.add_css_class("aero7-win7-btn")
        self.btn_add_svc.connect("clicked", lambda _b: self._prompt_add_service())

        self.btn_add_port = Gtk.Button(label=t("fw.apps.add_port"))
        self.btn_add_port.add_css_class("aero7-win7-btn")
        self.btn_add_port.connect("clicked", lambda _b: self._prompt_add_port())

        self.btn_remove = Gtk.Button(label=t("fw.apps.remove"))
        self.btn_remove.add_css_class("aero7-win7-btn")
        self.btn_remove.set_sensitive(False)
        self.btn_remove.connect("clicked", lambda _b: self._on_remove_selected())

        act_row.append(self.btn_add_svc)
        act_row.append(self.btn_add_port)
        act_row.append(self.btn_remove)
        body.append(act_row)

        self.lbl_feedback = Gtk.Label(label="", xalign=0.0)
        self.lbl_feedback.add_css_class("cp-page-subtitle")
        self.lbl_feedback.set_wrap(True)
        body.append(self.lbl_feedback)

        self.client_box.append(body)
        footer, _ = make_dialog_footer([(t("fw.apps.close"), lambda _b: self.close(), True)])
        self.client_box.append(footer)

    def _populate_rows(self) -> None:
        t = self.i18n.t
        while True:
            ch = self.rule_list.get_first_child()
            if ch is None:
                break
            self.rule_list.remove(ch)
        self._row_meta.clear()
        self._selected = None
        self.btn_remove.set_sensitive(False)

        zone = str(self._status.get("default_zone") or "public")
        can_edit = self._status.get("state") == "running"
        self.btn_add_svc.set_sensitive(can_edit and not self._busy)
        self.btn_add_port.set_sensitive(can_edit and not self._busy)

        for svc in self._status.get("services") or []:
            self._append_rule_row("service", str(svc), t("fw.apps.type_service"), zone)
        for port in self._status.get("ports") or []:
            self._append_rule_row("port", str(port), t("fw.apps.type_port"), zone)

    def _append_rule_row(self, kind: str, name: str, kind_lbl: str, zone: str) -> None:
        row = Gtk.ListBoxRow()
        box = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
        box.set_margin_start(6)
        box.set_margin_end(6)

        l1 = Gtk.Label(label=f"☑  {name}", xalign=0.0)
        l1.set_hexpand(True)
        l1.set_ellipsize(Pango.EllipsizeMode.END)
        l2 = Gtk.Label(label=kind_lbl, xalign=0.0)
        l2.set_size_request(96, -1)
        l3 = Gtk.Label(label=zone, xalign=0.0)
        l3.set_size_request(110, -1)
        box.append(l1)
        box.append(l2)
        box.append(l3)
        row.set_child(box)
        self._row_meta[row] = (kind, name)
        self.rule_list.append(row)

    def _on_row_selected(self, _lb: Gtk.ListBox, row: Gtk.ListBoxRow | None) -> None:
        self._selected = self._row_meta.get(row) if row is not None else None
        self.btn_remove.set_sensitive(
            self._selected is not None and not self._busy and self._status.get("state") == "running"
        )

    def _apply_cmds_async(self, cmds: list[list[str]]) -> None:
        if self._busy or self._destroyed:
            return
        self._busy = True
        self.btn_add_svc.set_sensitive(False)
        self.btn_add_port.set_sensitive(False)
        self.btn_remove.set_sensitive(False)
        self.lbl_feedback.set_text(self.i18n.t("fw.apps.applying"))

        def _worker() -> None:
            ok, err = _run_cmd_sequence(cmds)
            fresh = query_firewalld_status()

            def _done() -> bool:
                self._busy = False
                if self._destroyed:
                    return False
                self._status = fresh
                self._populate_rows()
                if ok:
                    self.lbl_feedback.set_text("")
                    if callable(self._on_changed):
                        self._on_changed()
                else:
                    self.lbl_feedback.set_text(self.i18n.t("fw.err_apply", error=err))
                return False

            GLib.idle_add(_done)

        threading.Thread(target=_worker, daemon=True, name="aero7-fw-rule").start()

    def _prompt_add_service(self) -> None:
        t = self.i18n.t
        zone = str(self._status.get("default_zone") or "") or None

        def _on_submit(val: str | None) -> None:
            if val is None:
                return
            svc = val.strip()
            if not is_valid_firewall_service(svc):
                show_aero7_info_dialog(self, t("fw.apps.title"), t("fw.apps.invalid_service"))
                return
            self._apply_cmds_async(build_firewall_add_service_cmds(svc, zone=zone))

        show_aero7_prompt_dialog(
            self,
            t("fw.apps.add_service"),
            t("fw.apps.prompt_service"),
            initial_text="",
            on_response=_on_submit,
            select_stem=False,
        )

    def _prompt_add_port(self) -> None:
        t = self.i18n.t
        zone = str(self._status.get("default_zone") or "") or None

        def _on_submit(val: str | None) -> None:
            if val is None:
                return
            spec = val.strip().lower()
            if not is_valid_firewall_port(spec):
                show_aero7_info_dialog(self, t("fw.apps.title"), t("fw.apps.invalid_port"))
                return
            self._apply_cmds_async(build_firewall_add_port_cmds(spec, zone=zone))

        show_aero7_prompt_dialog(
            self,
            t("fw.apps.add_port"),
            t("fw.apps.prompt_port"),
            initial_text="8080/tcp",
            on_response=_on_submit,
            select_stem=False,
        )

    def _on_remove_selected(self) -> None:
        if not self._selected:
            return
        kind, name = self._selected
        zone = str(self._status.get("default_zone") or "") or None
        if kind == "service":
            cmds = build_firewall_remove_service_cmds(name, zone=zone)
        else:
            cmds = build_firewall_remove_port_cmds(name, zone=zone)
        self._apply_cmds_async(cmds)

    def _on_destroy(self, *_args: Any) -> None:
        self._destroyed = True


# ---------------------------------------------------------------------------
# Modal 2: "Turn Windows Firewall on or off"
# ---------------------------------------------------------------------------

class Aero7FirewallToggleDialog(Aero7DialogWindow):
    """Win7 'Turn Windows Firewall on or off' modal backed by `pkexec systemctl`."""

    def __init__(
        self,
        parent: Any | None,
        *,
        i18n: Any | None = None,
        status: dict[str, Any] | None = None,
        on_changed: Callable[[], None] | None = None,
    ) -> None:
        if not _HAS_GTK:
            raise RuntimeError("GTK4 / PyGObject is required to instantiate Aero7FirewallToggleDialog")
        ensure_controlpanel_css()
        self.i18n = _resolve_cp_i18n(parent, i18n)
        self._on_changed = on_changed
        self._destroyed = False
        self._status = dict(status) if status is not None else query_firewalld_status()
        is_on = bool(self._status.get("active"))
        t = self.i18n.t

        super().__init__(
            parent,
            title=t("fw.toggle.title"),
            icon_name="security-high",
            width=500,
            height=-1,
            modal=True,
            resizable=False,
            white_client=False,
        )
        self.add_css_class("cp-fw-toggle-dialog")

        body = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=10)
        body.set_margin_top(12)
        body.set_margin_bottom(8)
        body.set_margin_start(14)
        body.set_margin_end(14)

        heading = Gtk.Label(label=t("fw.toggle.heading"), xalign=0.0)
        heading.add_css_class("cp-page-title")
        heading.set_wrap(True)
        body.append(heading)

        desc = Gtk.Label(label=t("fw.toggle.desc"), xalign=0.0)
        desc.add_css_class("cp-page-subtitle")
        desc.set_wrap(True)
        body.append(desc)

        self.rad_priv_on, self.rad_priv_off = self._add_profile_group(
            body, t("fw.toggle.private_group"), is_on
        )
        self.rad_pub_on, self.rad_pub_off = self._add_profile_group(
            body, t("fw.toggle.public_group"), is_on
        )

        # Keep both profiles synchronized because Linux `firewalld` is a single system daemon
        self._syncing = False

        def _sync_from_priv(_btn: Gtk.CheckButton) -> None:
            if self._syncing:
                return
            self._syncing = True
            self.rad_pub_on.set_active(self.rad_priv_on.get_active())
            self.rad_pub_off.set_active(self.rad_priv_off.get_active())
            self._syncing = False

        def _sync_from_pub(_btn: Gtk.CheckButton) -> None:
            if self._syncing:
                return
            self._syncing = True
            self.rad_priv_on.set_active(self.rad_pub_on.get_active())
            self.rad_priv_off.set_active(self.rad_pub_off.get_active())
            self._syncing = False

        self.rad_priv_on.connect("toggled", _sync_from_priv)
        self.rad_pub_on.connect("toggled", _sync_from_pub)

        self.client_box.append(body)
        footer, btns = make_dialog_footer(
            [
                (t("fw.toggle.ok"), lambda _b: self._on_ok(), True),
                (t("fw.toggle.cancel"), lambda _b: self.close(), False),
            ]
        )
        self.btn_ok = btns[0]
        self.client_box.append(footer)
        self.connect("destroy", self._on_destroy)

    def _add_profile_group(
        self,
        parent_box: Gtk.Box,
        title: str,
        initial_on: bool,
    ) -> tuple[Gtk.CheckButton, Gtk.CheckButton]:
        t = self.i18n.t
        frame = Gtk.Frame(label=title)
        frame.add_css_class("aero7-propsheet-groupbox")
        inner = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=6)
        inner.set_margin_top(8)
        inner.set_margin_bottom(8)
        inner.set_margin_start(10)
        inner.set_margin_end(10)

        row_on = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
        row_on.append(make_firewall_shield_icon(True, size=22))
        rad_on = Gtk.CheckButton(label=t("fw.toggle.turn_on"))
        row_on.append(rad_on)
        inner.append(row_on)

        row_off = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
        row_off.append(make_firewall_shield_icon(False, size=22))
        rad_off = Gtk.CheckButton(label=t("fw.toggle.turn_off"))
        rad_off.set_group(rad_on)
        row_off.append(rad_off)
        inner.append(row_off)

        rad_on.set_active(initial_on)
        rad_off.set_active(not initial_on)

        frame.set_child(inner)
        parent_box.append(frame)
        return rad_on, rad_off

    def _on_ok(self) -> None:
        want_on = bool(self.rad_priv_on.get_active())
        currently_on = bool(self._status.get("active"))
        if want_on == currently_on and self._status.get("state") != "unavailable":
            self.close()
            return

        self.btn_ok.set_sensitive(False)
        cmd = build_firewall_toggle_cmd(want_on)

        def _worker() -> None:
            ok, err = _run_cmd_sequence([cmd])

            def _done() -> bool:
                if self._destroyed:
                    return False
                self.btn_ok.set_sensitive(True)
                if ok:
                    if callable(self._on_changed):
                        self._on_changed()
                    self.close()
                else:
                    show_aero7_info_dialog(
                        self,
                        self.i18n.t("fw.toggle.title"),
                        self.i18n.t("fw.err_apply", error=err),
                    )
                return False

            GLib.idle_add(_done)

        threading.Thread(target=_worker, daemon=True, name="aero7-fw-toggle").start()

    def _on_destroy(self, *_args: Any) -> None:
        self._destroyed = True


def open_firewall_apps_dialog(
    parent: Any | None,
    *,
    status: dict[str, Any] | None = None,
    on_changed: Callable[[], None] | None = None,
) -> Aero7FirewallAppsDialog:
    dlg = Aero7FirewallAppsDialog(parent, status=status, on_changed=on_changed)
    dlg.present()
    return dlg


def open_firewall_toggle_dialog(
    parent: Any | None,
    *,
    status: dict[str, Any] | None = None,
    on_changed: Callable[[], None] | None = None,
) -> Aero7FirewallToggleDialog:
    dlg = Aero7FirewallToggleDialog(parent, status=status, on_changed=on_changed)
    dlg.present()
    return dlg


__all__ = [
    "PRIVATE_ZONE_NAMES",
    "PUBLIC_ZONE_NAMES",
    "is_valid_firewall_service",
    "is_valid_firewall_zone",
    "is_valid_firewall_port",
    "build_firewall_add_service_cmds",
    "build_firewall_remove_service_cmds",
    "build_firewall_add_port_cmds",
    "build_firewall_remove_port_cmds",
    "build_firewall_toggle_cmd",
    "parse_firewall_cmd_list_all",
    "parse_firewall_cmd_active_zones",
    "query_firewalld_status",
    "make_firewall_shield_icon",
    "Aero7FirewallAppsDialog",
    "Aero7FirewallToggleDialog",
    "open_firewall_apps_dialog",
    "open_firewall_toggle_dialog",
]
