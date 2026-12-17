#!/usr/bin/env python3
"""
Aero7 Control Panel - Native Windows 7 Network Adapter Status, Details & IPv4/DNS Properties (`ncpa.cpl`).

Provides:
  - `Aero7AdapterStatusDialog(Aero7DialogWindow)`:
      * Live 1-second RX/TX byte counter polling from `/sys/class/net/<iface>/statistics/{rx,tx}_bytes`
      * Link speed, IPv4/IPv6/MAC/Gateway/DNS readouts
      * `Details...` -> `Aero7AdapterDetailsDialog` (Property / Value table)
      * `Disable` / `Enable` -> async `nmcli device disconnect/connect <iface>`
      * `Diagnose` -> async gateway & DNS reachability diagnostic summary
      * `Properties` -> `Aero7Ipv4PropertiesDialog` (DHCP vs Manual IP/Prefix/Gateway/DNS via `nmcli con mod` + `nmcli con up`)
  - Pure testable helpers: `build_nmcli_ipv4_args`, `build_nmcli_device_toggle_cmd`,
    `parse_ipv4_prefix`, `parse_dns_list`, `format_link_speed`, `read_sysfs_net_counters`,
    `diagnose_adapter_connectivity`.
"""

from __future__ import annotations

import ipaddress
import json
import re
import shutil
import socket
import subprocess
import threading
from pathlib import Path
from typing import Any, Callable, Mapping, Sequence

_HAS_GTK = False

try:
    import gi

    gi.require_version("Gtk", "4.0")
    gi.require_version("Gdk", "4.0")
    gi.require_version("Pango", "1.0")
    from gi.repository import Gdk, GLib, Gtk, Pango  # noqa: E402

    from common.aero7_window import (  # noqa: E402
        Aero7DialogWindow,
        Aero7PropertySheetDialog,
        BaseI18n,
        load_aero7_gsettings,
        make_color_icon,
        normalize_lang,
        show_aero7_info_dialog,
    )
    from .. import ensure_controlpanel_css  # noqa: E402
    from ..cp_i18n import CP_STRINGS  # noqa: E402

    _HAS_GTK = True
except Exception:
    _HAS_GTK = False
    Gdk = None  # type: ignore[assignment]
    GLib = None  # type: ignore[assignment]
    Gtk = None  # type: ignore[assignment]
    Pango = None  # type: ignore[assignment]
    Aero7DialogWindow = object  # type: ignore[assignment,misc]
    Aero7PropertySheetDialog = object  # type: ignore[assignment,misc]
    CP_STRINGS = {}  # type: ignore[assignment]


IFACE_NAME_RE = re.compile(r"^[A-Za-z0-9._:@-]+$")


def is_valid_iface_name(iface: str) -> bool:
    """Validate a Linux network interface name against option/shell injection."""
    name = (iface or "").strip()
    if not name or name.startswith("-") or len(name) > 64:
        return False
    return bool(IFACE_NAME_RE.match(name))


def is_valid_ipv4(addr: str) -> bool:
    """Return True when `addr` is a strict IPv4 address string."""
    raw = (addr or "").strip()
    if not raw:
        return False
    try:
        ipaddress.IPv4Address(raw)
        return True
    except ValueError:
        return False


def parse_ipv4_prefix(prefix: str | int) -> int:
    """
    Parse an IPv4 subnet prefix length (`1..32`) or dotted netmask (`255.255.255.0`).
    Raises `ValueError` on invalid input.
    """
    if isinstance(prefix, bool):
        raise ValueError(f"Invalid IPv4 prefix: {prefix!r}")
    raw = str(prefix).strip()
    if not raw:
        raise ValueError("Subnet prefix cannot be empty")
    if raw.startswith("/"):
        raw = raw[1:].strip()
    if raw.isdigit():
        val = int(raw)
        if 1 <= val <= 32:
            return val
        raise ValueError(f"IPv4 prefix must be between 1 and 32, got {val}")
    try:
        net = ipaddress.IPv4Network(f"0.0.0.0/{raw}", strict=False)
        if net.prefixlen < 1 or net.prefixlen > 32:
            raise ValueError(f"Invalid subnet mask: {raw!r}")
        return int(net.prefixlen)
    except ValueError as exc:
        raise ValueError(f"Invalid IPv4 prefix or subnet mask: {raw!r}") from exc


def parse_dns_list(raw: str | Sequence[str]) -> list[str]:
    """Parse and validate comma/semicolon/whitespace-separated IPv4/IPv6 DNS server addresses."""
    if isinstance(raw, str):
        tokens = [tok.strip() for tok in re.split(r"[\s,;]+", raw.strip()) if tok.strip()]
    else:
        tokens = [str(tok).strip() for tok in raw if str(tok).strip()]
    validated: list[str] = []
    for tok in tokens:
        try:
            ipaddress.ip_address(tok)
        except ValueError as exc:
            raise ValueError(f"Invalid DNS server IP address: {tok!r}") from exc
        if tok not in validated:
            validated.append(tok)
    return validated


def format_bytes_human(num_bytes: int) -> str:
    """Format byte counts cleanly for live adapter RX/TX counters."""
    val = float(max(0, int(num_bytes)))
    for unit in ("B", "KB", "MB", "GB", "TB"):
        if val < 1024.0 or unit == "TB":
            return f"{val:,.0f} {unit}" if unit == "B" else f"{val:,.2f} {unit}"
        val /= 1024.0
    return f"{num_bytes} B"


def format_link_speed(speed_mbps: int | None) -> str:
    """Format `/sys/class/net/<iface>/speed` (Mbps) into Win7-style link speed text."""
    if speed_mbps is None or speed_mbps <= 0:
        return "—"
    if speed_mbps >= 1000:
        gbps = speed_mbps / 1000.0
        return f"{gbps:.1f} Gbps"
    return f"{speed_mbps} Mbps"


def read_sysfs_net_counters(
    iface: str,
    *,
    sys_net_root: Path = Path("/sys/class/net"),
) -> tuple[int, int]:
    """Read `(rx_bytes, tx_bytes)` directly from `/sys/class/net/<iface>/statistics/`."""
    if not is_valid_iface_name(iface):
        return (0, 0)
    stat_dir = sys_net_root / iface / "statistics"
    rx = 0
    tx = 0
    try:
        rx = int((stat_dir / "rx_bytes").read_text(encoding="utf-8").strip())
    except Exception:
        rx = 0
    try:
        tx = int((stat_dir / "tx_bytes").read_text(encoding="utf-8").strip())
    except Exception:
        tx = 0
    return (max(0, rx), max(0, tx))


def read_sysfs_link_speed(
    iface: str,
    *,
    sys_net_root: Path = Path("/sys/class/net"),
) -> int | None:
    """Read link speed in Mbps from `/sys/class/net/<iface>/speed` (None when unavailable)."""
    if not is_valid_iface_name(iface):
        return None
    speed_file = sys_net_root / iface / "speed"
    try:
        raw = int(speed_file.read_text(encoding="utf-8").strip())
        return raw if raw > 0 else None
    except Exception:
        return None


def build_nmcli_device_toggle_cmd(iface: str, enable: bool) -> list[str]:
    """Build safe `nmcli device connect/disconnect <iface>` argv."""
    name = (iface or "").strip()
    if not is_valid_iface_name(name):
        raise ValueError(f"Unsafe network interface name: {iface!r}")
    return ["nmcli", "device", "connect" if enable else "disconnect", name]


def build_nmcli_ipv4_args(
    con_name: str,
    *,
    mode: str,
    address: str = "",
    prefix: str | int = 24,
    gateway: str = "",
    dns: str | Sequence[str] = "",
) -> list[list[str]]:
    """
    Build deterministic `[nmcli con mod ..., nmcli con up ...]` commands for IPv4 & DNS configuration.

    `mode`:
      - `"auto"` / `"dhcp"`: Automatic IPv4 via DHCP (optional custom DNS override if `dns` is non-empty)
      - `"manual"` / `"static"`: Static IPv4 `address/prefix` + optional `gateway` + optional `dns`
    """
    profile = (con_name or "").strip()
    if not profile or profile.startswith("-"):
        raise ValueError(f"Invalid NetworkManager connection profile name: {con_name!r}")

    norm_mode = (mode or "").strip().lower()
    dns_list = parse_dns_list(dns) if dns else []

    if norm_mode in ("auto", "dhcp"):
        mod_cmd = [
            "nmcli",
            "con",
            "mod",
            profile,
            "ipv4.method",
            "auto",
            "ipv4.addresses",
            "",
            "ipv4.gateway",
            "",
        ]
        if dns_list:
            mod_cmd += ["ipv4.ignore-auto-dns", "yes", "ipv4.dns", " ".join(dns_list)]
        else:
            mod_cmd += ["ipv4.ignore-auto-dns", "no", "ipv4.dns", ""]
    elif norm_mode in ("manual", "static"):
        addr = (address or "").strip()
        if not is_valid_ipv4(addr):
            raise ValueError(f"Invalid IPv4 address: {address!r}")
        pref_int = parse_ipv4_prefix(prefix)
        gw = (gateway or "").strip()
        if gw and not is_valid_ipv4(gw):
            raise ValueError(f"Invalid IPv4 default gateway: {gateway!r}")
        mod_cmd = [
            "nmcli",
            "con",
            "mod",
            profile,
            "ipv4.method",
            "manual",
            "ipv4.addresses",
            f"{addr}/{pref_int}",
            "ipv4.gateway",
            gw,
        ]
        if dns_list:
            mod_cmd += ["ipv4.ignore-auto-dns", "yes", "ipv4.dns", " ".join(dns_list)]
        else:
            mod_cmd += ["ipv4.ignore-auto-dns", "no", "ipv4.dns", ""]
    else:
        raise ValueError(f"Unsupported IPv4 mode: {mode!r}")

    up_cmd = ["nmcli", "con", "up", profile]
    return [mod_cmd, up_cmd]


def _read_resolv_conf_dns(resolv_path: Path = Path("/etc/resolv.conf")) -> list[str]:
    servers: list[str] = []
    if not resolv_path.is_file():
        return servers
    try:
        for raw in resolv_path.read_text(encoding="utf-8", errors="replace").splitlines():
            line = raw.strip()
            if not line or line.startswith("#"):
                continue
            parts = line.split()
            if len(parts) >= 2 and parts[0].lower() == "nameserver":
                cand = parts[1].strip()
                if cand and cand not in servers:
                    servers.append(cand)
    except OSError:
        pass
    return servers


def collect_adapter_extended_info(
    iface: str,
    base_info: Mapping[str, Any] | None = None,
    *,
    sys_net_root: Path = Path("/sys/class/net"),
) -> dict[str, Any]:
    """Gather extended live metadata (speed, gateway, DNS, NM profile, RX/TX) for a single adapter."""
    info: dict[str, Any] = dict(base_info or {})
    info["name"] = iface
    rx_b, tx_b = read_sysfs_net_counters(iface, sys_net_root=sys_net_root)
    if rx_b or tx_b or "rx_bytes" not in info:
        info["rx_bytes"] = rx_b
        info["tx_bytes"] = tx_b

    speed_mbps = read_sysfs_link_speed(iface, sys_net_root=sys_net_root)
    info["speed_mbps"] = speed_mbps
    info["speed_str"] = format_link_speed(speed_mbps)

    sys_dir = sys_net_root / iface
    if (sys_dir / "operstate").is_file():
        try:
            oper = (sys_dir / "operstate").read_text(encoding="utf-8").strip().upper()
            info["operstate"] = oper
            info["is_up"] = oper == "UP" or (oper != "DOWN" and bool(info.get("ipv4")))
        except OSError:
            pass

    gateway = str(info.get("gateway") or "")
    dns_list: list[str] = list(info.get("dns") or [])
    con_name = str(info.get("connection_name") or "")
    ipv4_method = str(info.get("ipv4_method") or "auto")

    ip_bin = (
        shutil.which("ip")
        or ("/usr/sbin/ip" if Path("/usr/sbin/ip").is_file() else None)
        or ("/sbin/ip" if Path("/sbin/ip").is_file() else None)
    )
    if ip_bin and is_valid_iface_name(iface):
        try:
            rt = subprocess.run(
                [ip_bin, "-j", "route", "show", "default", "dev", iface],
                capture_output=True,
                text=True,
                timeout=3,
                check=False,
            )
            routes = json.loads(rt.stdout or "[]")
            for entry in routes:
                gw = str(entry.get("gateway") or "").strip()
                if gw:
                    gateway = gw
                    break
        except Exception:
            pass

    nmcli_bin = shutil.which("nmcli")
    if nmcli_bin and is_valid_iface_name(iface):
        try:
            proc = subprocess.run(
                [
                    nmcli_bin,
                    "-t",
                    "-f",
                    "GENERAL.CONNECTION,IP4.GATEWAY,IP4.DNS",
                    "device",
                    "show",
                    iface,
                ],
                capture_output=True,
                text=True,
                timeout=3,
                check=False,
            )
            for line in proc.stdout.splitlines():
                if ":" not in line:
                    continue
                key, val = line.split(":", 1)
                key = key.strip()
                val = val.strip()
                if not val or val == "--":
                    continue
                if key == "GENERAL.CONNECTION":
                    con_name = val
                elif key == "IP4.GATEWAY" and not gateway:
                    gateway = val
                elif key.startswith("IP4.DNS") and val not in dns_list:
                    dns_list.append(val)
        except Exception:
            pass

        if con_name:
            try:
                m_proc = subprocess.run(
                    [nmcli_bin, "-t", "-f", "ipv4.method", "con", "show", con_name],
                    capture_output=True,
                    text=True,
                    timeout=3,
                    check=False,
                )
                for line in m_proc.stdout.splitlines():
                    if ":" in line:
                        mval = line.split(":", 1)[1].strip().lower()
                        if mval in ("auto", "manual"):
                            ipv4_method = mval
                            break
            except Exception:
                pass

    if not dns_list:
        dns_list = _read_resolv_conf_dns()

    info["gateway"] = gateway
    info["dns"] = dns_list
    info["connection_name"] = con_name or iface
    info["ipv4_method"] = ipv4_method
    info.setdefault("ipv4", [])
    info.setdefault("ipv6", [])
    info.setdefault("mac", "—")
    info.setdefault("operstate", "UNKNOWN")
    info.setdefault("is_up", False)
    return info


def diagnose_adapter_connectivity(
    iface: str,
    *,
    gateway: str = "",
    dns_servers: Sequence[str] = (),
    is_up: bool = True,
    has_ipv4: bool = True,
) -> dict[str, Any]:
    """Run non-destructive gateway ping & DNS reachability checks for `Diagnose`."""
    gw_ok = False
    gw_detail = ""
    dns_ok = False
    dns_detail = ""

    if not is_up:
        return {
            "ok": False,
            "link_up": False,
            "gateway_ok": False,
            "gateway_detail": "Adapter is disconnected",
            "dns_ok": False,
            "dns_detail": "Skipped (link down)",
        }

    if gateway:
        ping_bin = shutil.which("ping")
        if ping_bin:
            try:
                args = [ping_bin, "-c", "1", "-W", "2", gateway]
                if is_valid_iface_name(iface):
                    args = [ping_bin, "-I", iface, "-c", "1", "-W", "2", gateway]
                proc = subprocess.run(args, capture_output=True, text=True, timeout=4, check=False)
                gw_ok = proc.returncode == 0
                gw_detail = gateway if gw_ok else f"{gateway} unreachable"
            except Exception as exc:
                gw_ok = False
                gw_detail = str(exc)
        else:
            gw_ok = has_ipv4
            gw_detail = gateway
    else:
        gw_detail = "No default gateway configured"

    # DNS reachability check: resolve well-known hostname or TCP/53 probe first DNS server
    try:
        socket.getaddrinfo("almalinux.org", 443, type=socket.SOCK_STREAM)
        dns_ok = True
        dns_detail = ", ".join(dns_servers) if dns_servers else "System resolver OK"
    except OSError as exc:
        if dns_servers:
            first_dns = str(dns_servers[0])
            try:
                with socket.create_connection((first_dns, 53), timeout=2.0):
                    dns_ok = True
                    dns_detail = f"{first_dns}:53 reachable"
            except OSError:
                dns_ok = False
                dns_detail = f"{first_dns}: {exc}"
        else:
            dns_ok = False
            dns_detail = str(exc)

    return {
        "ok": bool(is_up and (gw_ok or not gateway) and dns_ok),
        "link_up": bool(is_up),
        "gateway_ok": gw_ok,
        "gateway_detail": gw_detail,
        "dns_ok": dns_ok,
        "dns_detail": dns_detail,
    }


def _resolve_net_i18n(i18n: Any | None = None) -> Any:
    if i18n is not None and hasattr(i18n, "t"):
        return i18n
    return BaseI18n(CP_STRINGS, load_aero7_gsettings())


# ---------------------------------------------------------------------------
# 1. Network Connection Details Modal (`Aero7AdapterDetailsDialog`)
# ---------------------------------------------------------------------------

class Aero7AdapterDetailsDialog(Aero7DialogWindow):
    """Classic Windows 7 Network Connection Details modal showing full Property/Value table."""

    def __init__(
        self,
        parent: Any | None,
        adapter_info: Mapping[str, Any],
        *,
        i18n: Any | None = None,
    ) -> None:
        if not _HAS_GTK:
            raise RuntimeError("GTK4 / PyGObject is required to instantiate Aero7AdapterDetailsDialog")
        ensure_controlpanel_css()
        self.i18n = _resolve_net_i18n(i18n or getattr(parent, "i18n", None))
        t = self.i18n.t
        info = dict(adapter_info)

        super().__init__(
            parent,
            title=t("net.dlg.details_title"),
            icon_name="network-wired",
            width=462,
            height=414,
            modal=True,
            resizable=True,
            white_client=False,
            close_on_escape=True,
        )
        self.add_css_class("cp-net-details-dialog")

        body = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8)
        body.add_css_class("aero7-dialog-body")
        body.add_css_class("gray-bg")
        body.set_vexpand(True)

        lbl = Gtk.Label(label=t("net.dlg.details_heading"), xalign=0.0)
        lbl.add_css_class("cp-field-key")
        body.append(lbl)

        none_txt = t("net.none")
        rows_data: list[tuple[str, str]] = [
            (t("net.dlg.prop_profile"), str(info.get("connection_name") or info.get("name") or none_txt)),
            (t("net.dlg.prop_iface"), str(info.get("name") or none_txt)),
            (t("net.dlg.prop_state"), str(info.get("operstate") or "UNKNOWN")),
            (t("net.dlg.prop_mac"), str(info.get("mac") or none_txt)),
            (t("net.dlg.prop_speed"), str(info.get("speed_str") or "—")),
            (t("net.dlg.prop_dhcp"), t("net.dlg.dhcp_yes") if info.get("ipv4_method") == "auto" else t("net.dlg.dhcp_no")),
            (t("net.ipv4"), ", ".join(info.get("ipv4") or []) or none_txt),
            (t("net.dlg.prop_gateway"), str(info.get("gateway") or none_txt)),
            (t("net.ipv6"), ", ".join(info.get("ipv6") or []) or none_txt),
            (t("net.dlg.prop_dns"), ", ".join(info.get("dns") or []) or none_txt),
            (t("net.dlg.bytes_rx"), format_bytes_human(int(info.get("rx_bytes") or 0))),
            (t("net.dlg.bytes_tx"), format_bytes_human(int(info.get("tx_bytes") or 0))),
        ]
        self._plain_rows = rows_data

        sunken = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=0)
        sunken.add_css_class("cp-win7-sunken-list")
        sunken.set_vexpand(True)

        hdr = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
        hdr.add_css_class("cp-net-details-hdr")
        h1 = Gtk.Label(label=t("net.dlg.col_property"), xalign=0.0)
        h1.add_css_class("cp-field-key")
        h1.set_size_request(164, -1)
        h2 = Gtk.Label(label=t("net.dlg.col_value"), xalign=0.0)
        h2.add_css_class("cp-field-key")
        h2.set_hexpand(True)
        hdr.append(h1)
        hdr.append(h2)
        sunken.append(hdr)

        sw = Gtk.ScrolledWindow()
        sw.set_policy(Gtk.PolicyType.AUTOMATIC, Gtk.PolicyType.AUTOMATIC)
        sw.set_vexpand(True)

        lb = Gtk.ListBox()
        lb.set_selection_mode(Gtk.SelectionMode.SINGLE)
        for k, v in rows_data:
            rbox = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
            rbox.set_margin_top(3)
            rbox.set_margin_bottom(3)
            rbox.set_margin_start(6)
            rbox.set_margin_end(6)
            kl = Gtk.Label(label=k, xalign=0.0)
            kl.set_size_request(164, -1)
            kl.set_ellipsize(Pango.EllipsizeMode.END)
            vl = Gtk.Label(label=v, xalign=0.0)
            vl.set_hexpand(True)
            vl.set_selectable(True)
            vl.set_ellipsize(Pango.EllipsizeMode.END)
            vl.set_tooltip_text(v)
            rbox.append(kl)
            rbox.append(vl)
            row = Gtk.ListBoxRow()
            row.set_child(rbox)
            lb.append(row)
        sw.set_child(lb)
        sunken.append(sw)
        body.append(sunken)
        self.client_box.append(body)

        self.add_footer_buttons(
            [
                (t("net.dlg.btn_copy"), self._copy_all, False),
                (t("net.dlg.btn_close"), self.close, True),
            ]
        )

    def _copy_all(self) -> None:
        text = "\n".join(f"{k}\t{v}" for k, v in self._plain_rows)
        try:
            disp = Gdk.Display.get_default()
            if disp is not None:
                disp.get_clipboard().set(text)
        except Exception:
            pass


# ---------------------------------------------------------------------------
# 2. IPv4 / DNS Properties Editor (`Aero7Ipv4PropertiesDialog`)
# ---------------------------------------------------------------------------

class Aero7Ipv4PropertiesDialog(Aero7DialogWindow):
    """
    Authentic Windows 7 Internet Protocol Version 4 (TCP/IPv4) & DNS Properties editor
    applying changes asynchronously via `nmcli con mod` + `nmcli con up`.
    """

    def __init__(
        self,
        parent: Any | None,
        adapter_info: Mapping[str, Any],
        *,
        i18n: Any | None = None,
        on_applied: Callable[[], Any] | None = None,
    ) -> None:
        if not _HAS_GTK:
            raise RuntimeError("GTK4 / PyGObject is required to instantiate Aero7Ipv4PropertiesDialog")
        ensure_controlpanel_css()
        self.i18n = _resolve_net_i18n(i18n or getattr(parent, "i18n", None))
        self._info = dict(adapter_info)
        self._on_applied = on_applied
        self._con_name = str(self._info.get("connection_name") or self._info.get("name") or "")
        t = self.i18n.t

        super().__init__(
            parent,
            title=t("net.dlg.ipv4_title"),
            icon_name="network-wired",
            width=442,
            height=-1,
            modal=True,
            resizable=False,
            white_client=False,
            close_on_escape=True,
        )
        self.add_css_class("cp-net-ipv4-dialog")

        body = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=10)
        body.add_css_class("aero7-dialog-body")
        body.add_css_class("gray-bg")

        sub = Gtk.Label(
            label=t("net.dlg.ipv4_profile_fmt", profile=self._con_name, iface=self._info.get("name", "")),
            xalign=0.0,
        )
        sub.add_css_class("aero7-dialog-sub")
        sub.set_wrap(True)
        body.append(sub)

        # IPv4 Address GroupBox
        ip_grp, ip_in = Aero7PropertySheetDialog.make_groupbox(t("net.dlg.ipv4_grp_addr"))
        self.rad_dhcp = Gtk.CheckButton(label=t("net.dlg.ipv4_dhcp"))
        self.rad_manual = Gtk.CheckButton(label=t("net.dlg.ipv4_manual"))
        self.rad_manual.set_group(self.rad_dhcp)

        is_manual = str(self._info.get("ipv4_method") or "auto").lower() == "manual"
        if is_manual:
            self.rad_manual.set_active(True)
        else:
            self.rad_dhcp.set_active(True)
        ip_in.append(self.rad_dhcp)
        ip_in.append(self.rad_manual)

        cur_ip = ""
        cur_pref = "24"
        ipv4_list = self._info.get("ipv4") or []
        if ipv4_list:
            first_v4 = str(ipv4_list[0])
            if "/" in first_v4:
                cur_ip, cur_pref = first_v4.split("/", 1)
            else:
                cur_ip = first_v4

        def _entry_row(lbl_key: str, init_val: str, placeholder: str = "") -> tuple[Gtk.Box, Gtk.Entry]:
            r = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
            r.set_margin_start(20)
            lb = Gtk.Label(label=t(lbl_key), xalign=0.0)
            lb.set_size_request(146, -1)
            ent = Gtk.Entry()
            ent.set_hexpand(True)
            ent.set_text(init_val)
            if placeholder:
                ent.set_placeholder_text(placeholder)
            r.append(lb)
            r.append(ent)
            return r, ent

        r_ip, self.ent_ip = _entry_row("net.dlg.ipv4_addr", cur_ip, "192.168.10.200")
        r_pref, self.ent_prefix = _entry_row("net.dlg.ipv4_prefix", cur_pref, "24 / 255.255.255.0")
        r_gw, self.ent_gw = _entry_row("net.dlg.ipv4_gw", str(self._info.get("gateway") or ""), "192.168.10.1")
        ip_in.append(r_ip)
        ip_in.append(r_pref)
        ip_in.append(r_gw)
        body.append(ip_grp)

        # DNS Server GroupBox
        dns_grp, dns_in = Aero7PropertySheetDialog.make_groupbox(t("net.dlg.ipv4_grp_dns"))
        self.rad_dns_auto = Gtk.CheckButton(label=t("net.dlg.dns_auto"))
        self.rad_dns_manual = Gtk.CheckButton(label=t("net.dlg.dns_manual"))
        self.rad_dns_manual.set_group(self.rad_dns_auto)
        if is_manual and self._info.get("dns"):
            self.rad_dns_manual.set_active(True)
        else:
            self.rad_dns_auto.set_active(True)
        dns_in.append(self.rad_dns_auto)
        dns_in.append(self.rad_dns_manual)

        r_dns, self.ent_dns = _entry_row(
            "net.dlg.dns_servers",
            ", ".join(self._info.get("dns") or []),
            "1.1.1.1, 8.8.8.8",
        )
        dns_in.append(r_dns)
        body.append(dns_grp)

        self._lbl_err = Gtk.Label(label="", xalign=0.0)
        self._lbl_err.add_css_class("cp-form-error")
        self._lbl_err.set_wrap(True)
        self._lbl_err.set_visible(False)
        body.append(self._lbl_err)

        self.client_box.append(body)

        btns = self.add_footer_buttons(
            [
                (t("reg.dialog_ok"), self._on_apply, True),
                (t("reg.dialog_cancel"), self.close, False),
            ]
        )
        self._btn_ok = btns[0]

        self.rad_dhcp.connect("toggled", lambda _b: self._sync_sensitivity())
        self.rad_manual.connect("toggled", lambda _b: self._sync_sensitivity())
        self.rad_dns_auto.connect("toggled", lambda _b: self._sync_sensitivity())
        self.rad_dns_manual.connect("toggled", lambda _b: self._sync_sensitivity())
        self._sync_sensitivity()

    def _sync_sensitivity(self) -> None:
        manual_ip = self.rad_manual.get_active()
        for ent in (self.ent_ip, self.ent_prefix, self.ent_gw):
            ent.set_sensitive(manual_ip)
        self.ent_dns.set_sensitive(self.rad_dns_manual.get_active())

    def _show_error(self, text: str) -> None:
        self._lbl_err.set_text(text)
        self._lbl_err.set_visible(bool(text))

    def _on_apply(self) -> None:
        t = self.i18n.t
        self._show_error("")
        mode = "manual" if self.rad_manual.get_active() else "auto"
        dns_raw = self.ent_dns.get_text().strip() if self.rad_dns_manual.get_active() else ""
        try:
            cmds = build_nmcli_ipv4_args(
                self._con_name,
                mode=mode,
                address=self.ent_ip.get_text().strip(),
                prefix=self.ent_prefix.get_text().strip(),
                gateway=self.ent_gw.get_text().strip(),
                dns=dns_raw,
            )
        except ValueError as exc:
            self._show_error(str(exc))
            return

        if not shutil.which("nmcli"):
            self._show_error(t("net.dlg.nmcli_missing"))
            return

        self._btn_ok.set_sensitive(False)

        def _worker() -> None:
            ok = True
            err = ""
            for cmd in cmds:
                try:
                    proc = subprocess.run(cmd, capture_output=True, text=True, timeout=15, check=False)
                    if proc.returncode != 0:
                        ok = False
                        err = (proc.stderr or proc.stdout or f"exit {proc.returncode}").strip()
                        break
                except Exception as exc:
                    ok = False
                    err = str(exc)
                    break

            def _done() -> bool:
                self._btn_ok.set_sensitive(True)
                if not ok:
                    self._show_error(t("net.dlg.apply_failed", error=err))
                    return False
                if self._on_applied is not None:
                    try:
                        self._on_applied()
                    except Exception:
                        pass
                self.close()
                return False

            GLib.idle_add(_done)

        threading.Thread(target=_worker, name="aero7-net-ipv4-apply", daemon=True).start()


# ---------------------------------------------------------------------------
# 3. Native Win7 Adapter Status Modal (`Aero7AdapterStatusDialog`)
# ---------------------------------------------------------------------------

class Aero7AdapterStatusDialog(Aero7DialogWindow):
    """
    Authentic Windows 7 `{iface} Status` dialog (`ncpa.cpl`) with live 1-second RX/TX
    counters, link speed, IPv4/IPv6/MAC/Gateway/DNS readouts, and working Details,
    Properties, Disable/Enable, and Diagnose actions.
    """

    def __init__(
        self,
        parent: Any | None,
        adapter_info: Mapping[str, Any],
        *,
        i18n: Any | None = None,
        on_changed: Callable[[], Any] | None = None,
    ) -> None:
        if not _HAS_GTK:
            raise RuntimeError("GTK4 / PyGObject is required to instantiate Aero7AdapterStatusDialog")
        ensure_controlpanel_css()
        self.i18n = _resolve_net_i18n(i18n or getattr(parent, "i18n", None))
        self._iface = str(adapter_info.get("name") or "")
        self._info = collect_adapter_extended_info(self._iface, adapter_info)
        self._on_changed = on_changed
        self._timer_id: int = 0
        self._closed: bool = False
        t = self.i18n.t

        super().__init__(
            parent,
            title=t("net.conn_status_title", iface=self._iface),
            icon_name="network-workgroup",
            width=438,
            height=-1,
            modal=True,
            resizable=False,
            white_client=False,
            close_on_escape=True,
        )
        self.add_css_class("cp-net-status-dialog")

        body = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=10)
        body.add_css_class("aero7-dialog-body")
        body.add_css_class("gray-bg")

        # Connection GroupBox
        conn_grp, conn_in = Aero7PropertySheetDialog.make_groupbox(t("net.dlg.grp_connection"))
        conn_in.set_spacing(4)

        def _kv(key_text: str, val_text: str) -> Gtk.Label:
            row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=10)
            kl = Gtk.Label(label=key_text, xalign=0.0)
            kl.add_css_class("cp-field-key")
            kl.set_size_request(132, -1)
            vl = Gtk.Label(label=val_text, xalign=0.0)
            vl.add_css_class("cp-field-val")
            vl.set_hexpand(True)
            vl.set_ellipsize(Pango.EllipsizeMode.END)
            vl.set_selectable(True)
            row.append(kl)
            row.append(vl)
            conn_in.append(row)
            return vl

        self._lbl_state = _kv(t("net.dlg.prop_state"), "")
        self._lbl_speed = _kv(t("net.dlg.prop_speed"), "")
        self._lbl_ipv4 = _kv(t("net.ipv4"), "")
        self._lbl_ipv6 = _kv(t("net.ipv6"), "")
        self._lbl_gw = _kv(t("net.dlg.prop_gateway"), "")
        self._lbl_dns = _kv(t("net.dlg.prop_dns"), "")
        self._lbl_mac = _kv(t("net.mac"), "")

        det_row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL)
        det_row.set_halign(Gtk.Align.END)
        det_row.set_margin_top(4)
        self.btn_details = Gtk.Button(label=t("net.dlg.btn_details"))
        self.btn_details.add_css_class("aero7-win7-btn")
        self.btn_details.connect("clicked", lambda _b: self._open_details())
        det_row.append(self.btn_details)
        conn_in.append(det_row)
        body.append(conn_grp)

        # Activity GroupBox (live 1-second RX / TX counters)
        act_grp, act_in = Aero7PropertySheetDialog.make_groupbox(t("net.dlg.grp_activity"))
        act_in.set_spacing(6)

        act_hdr = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=10)
        act_hdr.append(make_color_icon("network-wired", 24, "aero7-app-icon"))
        sp_lbl = Gtk.Label(label=t("net.dlg.col_sent"), xalign=1.0)
        sp_lbl.add_css_class("cp-field-key")
        sp_lbl.set_hexpand(True)
        rp_lbl = Gtk.Label(label=t("net.dlg.col_received"), xalign=1.0)
        rp_lbl.add_css_class("cp-field-key")
        rp_lbl.set_hexpand(True)
        act_hdr.append(sp_lbl)
        act_hdr.append(rp_lbl)
        act_in.append(act_hdr)

        bytes_row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=10)
        b_lbl = Gtk.Label(label=t("net.dlg.row_bytes"), xalign=0.0)
        b_lbl.add_css_class("cp-field-key")
        b_lbl.set_size_request(86, -1)
        self._lbl_tx = Gtk.Label(label="", xalign=1.0)
        self._lbl_tx.add_css_class("cp-field-val-strong")
        self._lbl_tx.set_hexpand(True)
        self._lbl_rx = Gtk.Label(label="", xalign=1.0)
        self._lbl_rx.add_css_class("cp-field-val-strong")
        self._lbl_rx.set_hexpand(True)
        bytes_row.append(b_lbl)
        bytes_row.append(self._lbl_tx)
        bytes_row.append(self._lbl_rx)
        act_in.append(bytes_row)

        btn_bar = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
        btn_bar.set_margin_top(6)
        self.btn_properties = Gtk.Button(label=t("net.dlg.btn_properties"))
        self.btn_properties.add_css_class("aero7-win7-btn")
        self.btn_properties.connect("clicked", lambda _b: self._open_properties())
        btn_bar.append(self.btn_properties)

        self.btn_toggle = Gtk.Button(label=t("net.dlg.btn_disable"))
        self.btn_toggle.add_css_class("aero7-win7-btn")
        self.btn_toggle.connect("clicked", lambda _b: self._toggle_device_async())
        btn_bar.append(self.btn_toggle)

        self.btn_diagnose = Gtk.Button(label=t("net.dlg.btn_diagnose"))
        self.btn_diagnose.add_css_class("aero7-win7-btn")
        self.btn_diagnose.connect("clicked", lambda _b: self._run_diagnose_async())
        btn_bar.append(self.btn_diagnose)
        act_in.append(btn_bar)
        body.append(act_grp)

        self.client_box.append(body)
        self.add_footer_buttons(
            [
                (t("net.dlg.btn_close"), self.close, True),
            ]
        )

        self.connect("close-request", self._on_close_cleanup)
        self.connect("destroy", self._on_close_cleanup)

        self._render_info()
        self._timer_id = GLib.timeout_add(1000, self._tick_counters)

    def _on_close_cleanup(self, *_args: Any) -> bool:
        self._closed = True
        if self._timer_id:
            try:
                GLib.source_remove(self._timer_id)
            except Exception:
                pass
            self._timer_id = 0
        return False

    def _render_info(self) -> None:
        t = self.i18n.t
        none_txt = t("net.none")
        is_up = bool(self._info.get("is_up"))
        state_txt = (
            f"{t('net.connected')} ({self._info.get('operstate', 'UP')})"
            if is_up
            else f"{t('net.disconnected')} ({self._info.get('operstate', 'DOWN')})"
        )
        self._lbl_state.set_text(state_txt)
        self._lbl_speed.set_text(str(self._info.get("speed_str") or "—"))
        self._lbl_ipv4.set_text(", ".join(self._info.get("ipv4") or []) or none_txt)
        self._lbl_ipv6.set_text(", ".join(self._info.get("ipv6") or []) or none_txt)
        self._lbl_gw.set_text(str(self._info.get("gateway") or none_txt))
        self._lbl_dns.set_text(", ".join(self._info.get("dns") or []) or none_txt)
        self._lbl_mac.set_text(str(self._info.get("mac") or none_txt))
        self._lbl_tx.set_text(format_bytes_human(int(self._info.get("tx_bytes") or 0)))
        self._lbl_rx.set_text(format_bytes_human(int(self._info.get("rx_bytes") or 0)))
        self.btn_toggle.set_label(t("net.dlg.btn_disable") if is_up else t("net.dlg.btn_enable"))

    def _tick_counters(self) -> bool:
        if self._closed:
            self._timer_id = 0
            return False
        rx_b, tx_b = read_sysfs_net_counters(self._iface)
        if rx_b or tx_b:
            self._info["rx_bytes"] = rx_b
            self._info["tx_bytes"] = tx_b
        self._lbl_tx.set_text(format_bytes_human(int(self._info.get("tx_bytes") or 0)))
        self._lbl_rx.set_text(format_bytes_human(int(self._info.get("rx_bytes") or 0)))
        return True

    def _refresh_full_async(self) -> None:
        def _worker() -> None:
            fresh = collect_adapter_extended_info(self._iface, self._info)

            def _apply() -> bool:
                if self._closed:
                    return False
                self._info = fresh
                self._render_info()
                if self._on_changed is not None:
                    try:
                        self._on_changed()
                    except Exception:
                        pass
                return False

            GLib.idle_add(_apply)

        threading.Thread(target=_worker, name="aero7-net-refresh", daemon=True).start()

    def _open_details(self) -> None:
        dlg = Aero7AdapterDetailsDialog(self, self._info, i18n=self.i18n)
        dlg.present()

    def _open_properties(self) -> None:
        dlg = Aero7Ipv4PropertiesDialog(
            self,
            self._info,
            i18n=self.i18n,
            on_applied=self._refresh_full_async,
        )
        dlg.present()

    def _toggle_device_async(self) -> None:
        t = self.i18n.t
        enable = not bool(self._info.get("is_up"))
        try:
            cmd = build_nmcli_device_toggle_cmd(self._iface, enable)
        except ValueError as exc:
            show_aero7_info_dialog(
                self,
                title=t("net.conn_status_title", iface=self._iface),
                message=str(exc),
                icon_name="dialog-error",
                ok_label=t("reg.dialog_ok"),
            )
            return

        if not shutil.which("nmcli"):
            show_aero7_info_dialog(
                self,
                title=t("net.conn_status_title", iface=self._iface),
                message=t("net.dlg.nmcli_missing"),
                icon_name="dialog-warning",
                ok_label=t("reg.dialog_ok"),
            )
            return

        self.btn_toggle.set_sensitive(False)

        def _worker() -> None:
            ok = True
            err = ""
            try:
                proc = subprocess.run(cmd, capture_output=True, text=True, timeout=15, check=False)
                if proc.returncode != 0:
                    ok = False
                    err = (proc.stderr or proc.stdout or f"exit {proc.returncode}").strip()
            except Exception as exc:
                ok = False
                err = str(exc)

            fresh = collect_adapter_extended_info(self._iface, self._info)

            def _done() -> bool:
                if self._closed:
                    return False
                self.btn_toggle.set_sensitive(True)
                self._info = fresh
                self._render_info()
                if not ok:
                    show_aero7_info_dialog(
                        self,
                        title=t("net.conn_status_title", iface=self._iface),
                        message=t("net.dlg.toggle_failed", error=err),
                        icon_name="dialog-error",
                        ok_label=t("reg.dialog_ok"),
                    )
                elif self._on_changed is not None:
                    try:
                        self._on_changed()
                    except Exception:
                        pass
                return False

            GLib.idle_add(_done)

        threading.Thread(target=_worker, name="aero7-net-toggle", daemon=True).start()

    def _run_diagnose_async(self) -> None:
        t = self.i18n.t
        self.btn_diagnose.set_sensitive(False)

        def _worker() -> None:
            res = diagnose_adapter_connectivity(
                self._iface,
                gateway=str(self._info.get("gateway") or ""),
                dns_servers=self._info.get("dns") or (),
                is_up=bool(self._info.get("is_up")),
                has_ipv4=bool(self._info.get("ipv4")),
            )

            def _done() -> bool:
                if self._closed:
                    return False
                self.btn_diagnose.set_sensitive(True)
                gw_status = t("net.dlg.diag_pass") if res["gateway_ok"] else t("net.dlg.diag_fail")
                dns_status = t("net.dlg.diag_pass") if res["dns_ok"] else t("net.dlg.diag_fail")
                msg = t(
                    "net.dlg.diag_summary",
                    iface=self._iface,
                    gw_status=gw_status,
                    gw_detail=res["gateway_detail"],
                    dns_status=dns_status,
                    dns_detail=res["dns_detail"],
                )
                show_aero7_info_dialog(
                    self,
                    title=t("net.dlg.diag_title"),
                    heading=t("net.dlg.diag_heading_ok" if res["ok"] else "net.dlg.diag_heading_issue"),
                    message=msg,
                    icon_name="dialog-information" if res["ok"] else "dialog-warning",
                    ok_label=t("reg.dialog_ok"),
                    width=430,
                )
                return False

            GLib.idle_add(_done)

        threading.Thread(target=_worker, name="aero7-net-diagnose", daemon=True).start()


def open_adapter_status_dialog(
    parent: Any | None,
    adapter_info: Mapping[str, Any],
    *,
    on_changed: Callable[[], Any] | None = None,
) -> Aero7AdapterStatusDialog:
    """Open and present the native Windows 7 Network Adapter Status dialog."""
    dlg = Aero7AdapterStatusDialog(
        parent,
        adapter_info,
        i18n=getattr(parent, "i18n", None),
        on_changed=on_changed,
    )
    dlg.present()
    return dlg


__all__ = [
    "IFACE_NAME_RE",
    "is_valid_iface_name",
    "is_valid_ipv4",
    "parse_ipv4_prefix",
    "parse_dns_list",
    "format_bytes_human",
    "format_link_speed",
    "read_sysfs_net_counters",
    "read_sysfs_link_speed",
    "build_nmcli_device_toggle_cmd",
    "build_nmcli_ipv4_args",
    "collect_adapter_extended_info",
    "diagnose_adapter_connectivity",
    "Aero7AdapterDetailsDialog",
    "Aero7Ipv4PropertiesDialog",
    "Aero7AdapterStatusDialog",
    "open_adapter_status_dialog",
]
