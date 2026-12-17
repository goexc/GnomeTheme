#!/usr/bin/env python3
"""
Aero7 Control Panel - System, Programs, Network, Power, Region & User Backend + Cairo Artwork.

Zero third-party pip dependencies (Python 3 stdlib + PyGObject GTK4 / Gio / Gdk / Cairo).
"""

from __future__ import annotations

import datetime
import getpass
import html
import json
import math
import os
import platform
import re
import shutil
import socket
import struct
import subprocess
import threading
import time
import xml.etree.ElementTree as ET
from pathlib import Path
from typing import Any

try:
    import grp
    import pwd
except ImportError:  # Non-POSIX syntax/lint host fallback
    grp = None  # type: ignore[assignment]
    pwd = None  # type: ignore[assignment]

import cairo
import gi

gi.require_version("Gtk", "4.0")
gi.require_version("Gdk", "4.0")
gi.require_version("Gio", "2.0")

from gi.repository import Gio, GObject, Gtk  # noqa: E402

from .. import ensure_controlpanel_css  # noqa: E402


APP_ID = "org.aero7.ControlPanel"


VALID_PAGES = (
    "home",
    "system",
    "personalization",
    "desktop_background",
    "window_color",
    "personalization_sound",
    "programs",
    "network",
    "power",
    "region",
    "users",
    "change_picture",
    "sound",
    "display",
    "mouse",
    "default_programs",
    "fonts",
    "firewall",
)


VALID_VIEWS = ("category", "large", "small")


LANG_CODES = ("auto", "en", "zh-CN", "zh-TW", "ja", "ko")


PAGE_ALIASES: dict[str, str] = {
    "personalize": "personalization",
    "wallpaper": "desktop_background",
    "background": "desktop_background",
    "desktop_bg": "desktop_background",
    "wincolor": "window_color",
    "color": "window_color",
    "defaults": "default_programs",
    "default": "default_programs",
    "programs_features": "programs",
    "appwiz": "programs",
    "sysdm": "system",
    "intl": "region",
    "powercfg": "power",
    "ncpa": "network",
    "mmsys": "sound",
    "main": "mouse",
    "desk": "display",
    "user": "users",
    "avatar": "change_picture",
    "picture": "change_picture",
    "windows_firewall": "firewall",
    "wf": "firewall",
}


def resolve_page_alias(raw: str | None) -> str | None:
    """Resolve canonical Control Panel page IDs and Win7/CLI aliases."""
    if not raw:
        return None
    norm = raw.strip().lower()
    if norm.endswith(".cpl"):
        norm = norm[:-4]
    norm = norm.replace("-", "_")
    mapped = PAGE_ALIASES.get(norm, norm)
    return mapped if mapped in VALID_PAGES else None


def highlight_search_markup(text: str, query: str) -> str:
    """Return Pango-safe markup with case-insensitive query tokens bolded."""
    raw = str(text or "")
    q = (query or "").strip()
    if not q:
        return html.escape(raw)
    tokens = sorted({tok for tok in q.split() if tok}, key=len, reverse=True)
    if not tokens:
        return html.escape(raw)
    pattern = re.compile("|".join(re.escape(tok) for tok in tokens), re.IGNORECASE)
    out: list[str] = []
    last = 0
    for m in pattern.finditer(raw):
        if m.start() > last:
            out.append(html.escape(raw[last:m.start()]))
        out.append(f"<b>{html.escape(m.group(0))}</b>")
        last = m.end()
    if last < len(raw):
        out.append(html.escape(raw[last:]))
    return "".join(out)


GLASS_SWATCHES: list[tuple[str, str]] = [
    ("sky", "#246BB2"),
    ("frost", "#5B9BD5"),
    ("twilight", "#1E3A5F"),
    ("emerald", "#1D7A5E"),
    ("ruby", "#9B2335"),
    ("amber", "#B86B1A"),
    ("violet", "#5E3A8C"),
    ("graphite", "#2C3A47"),
]


IDLE_DELAY_OPTIONS: list[tuple[int, str]] = [
    (60, "idle.1m"),
    (120, "idle.2m"),
    (300, "idle.5m"),
    (600, "idle.10m"),
    (900, "idle.15m"),
    (1800, "idle.30m"),
    (3600, "idle.60m"),
    (0, "idle.never"),
]

GNOME_POWER_SCHEMA = "org.gnome.settings-daemon.plugins.power"

SLEEP_TIMEOUT_OPTIONS: tuple[tuple[str, int, str], ...] = (
    ("900", 900, "pwr.sleep.15m"),
    ("1800", 1800, "pwr.sleep.30m"),
    ("3600", 3600, "pwr.sleep.1h"),
    ("7200", 7200, "pwr.sleep.2h"),
    ("10800", 10800, "pwr.sleep.3h"),
    ("0", 0, "idle.never"),
)

POWER_BUTTON_ACTIONS: tuple[tuple[str, str], ...] = (
    ("interactive", "pwr.btn_act.interactive"),
    ("suspend", "pwr.btn_act.suspend"),
    ("hibernate", "pwr.btn_act.hibernate"),
    ("shutdown", "pwr.btn_act.shutdown"),
    ("nothing", "pwr.btn_act.nothing"),
)

_VALID_POWER_BUTTON_ACTIONS = frozenset(aid for aid, _k in POWER_BUTTON_ACTIONS)

SAFE_PACKAGE_ID_RE = re.compile(r"^[A-Za-z0-9._+:~@-]+$")


def is_safe_package_id(pkg_id: str) -> bool:
    """Validate RPM package name or Flatpak application ID against shell/option injection."""
    pid = (pkg_id or "").strip()
    if not pid or pid.startswith("-"):
        return False
    return bool(SAFE_PACKAGE_ID_RE.match(pid))


def build_uninstall_command(pkg: Any) -> list[str]:
    """Build safe argv for uninstalling an RPM (`pkexec dnf remove -y`) or Flatpak package."""
    pid = str(getattr(pkg, "pkg_id", "") or "").strip()
    if not is_safe_package_id(pid):
        raise ValueError(f"Unsafe or empty package identifier: {pid!r}")
    src = str(getattr(pkg, "source", "") or "").strip().lower()
    if src == "flatpak":
        return ["flatpak", "uninstall", "-y", pid]
    return ["pkexec", "dnf", "remove", "-y", pid]


def build_repair_command(pkg: Any, *, system_scope: bool = False) -> list[str]:
    """Build safe argv for repairing/reinstalling an RPM (`pkexec dnf reinstall -y`) or Flatpak package."""
    pid = str(getattr(pkg, "pkg_id", "") or "").strip()
    if not is_safe_package_id(pid):
        raise ValueError(f"Unsafe or empty package identifier: {pid!r}")
    src = str(getattr(pkg, "source", "") or "").strip().lower()
    if src == "flatpak":
        return ["pkexec", "flatpak", "repair"] if system_scope else ["flatpak", "repair", "--user"]
    return ["pkexec", "dnf", "reinstall", "-y", pid]


def map_sleep_timeout_to_gsettings(timeout_sec: int) -> tuple[int, str]:
    """Map selected sleep timeout seconds into `(timeout_sec, sleep_type)` for gsd-power."""
    sec = int(timeout_sec)
    if sec <= 0:
        return (0, "nothing")
    return (sec, "suspend")


def map_gsettings_to_sleep_option_id(timeout_sec: int, sleep_type: str = "suspend") -> str:
    """Map live gsd-power `(timeout, type)` into the closest curated `SLEEP_TIMEOUT_OPTIONS` ID."""
    stype = (sleep_type or "").strip().lower()
    try:
        sec = int(timeout_sec)
    except (TypeError, ValueError):
        return "0"
    if stype == "nothing" or sec <= 0:
        return "0"
    nonzero = [opt_sec for _oid, opt_sec, _lbl in SLEEP_TIMEOUT_OPTIONS if opt_sec > 0]
    if sec in nonzero:
        return str(sec)
    nearest = min(nonzero, key=lambda cand: abs(cand - sec))
    return str(nearest)


def normalize_power_button_action(action: str | None) -> str:
    """Normalize a power-button-action enum string to one of the 5 supported GNOME values."""
    low = (action or "").strip().lower().strip("'\"")
    if low in _VALID_POWER_BUTTON_ACTIONS:
        return low
    return "interactive"


_GNOME_VER_CACHE: str | None = None


def format_bytes(num_bytes: int) -> str:
    val = float(max(0, num_bytes))
    for unit in ("B", "KB", "MB", "GB", "TB"):
        if val < 1024.0 or unit == "TB":
            if unit == "B":
                return f"{int(val)} B"
            return f"{val:.1f} {unit}" if val < 100 else f"{val:.0f} {unit}"
        val /= 1024.0
    return f"{num_bytes} B"


def parse_human_size(text: str) -> int:
    s = (text or "").strip().replace("\u00a0", " ")
    if not s:
        return 0
    parts = s.split()
    try:
        num = float(parts[0].replace(",", "."))
    except ValueError:
        return 0
    unit = parts[1].upper() if len(parts) > 1 else "B"
    mult = {
        "B": 1,
        "KB": 1024,
        "KIB": 1024,
        "K": 1024,
        "MB": 1024 ** 2,
        "MIB": 1024 ** 2,
        "M": 1024 ** 2,
        "GB": 1024 ** 3,
        "GIB": 1024 ** 3,
        "G": 1024 ** 3,
    }.get(unit, 1)
    return int(num * mult)


def clear_box(box: Gtk.Box) -> None:
    child = box.get_first_child()
    while child is not None:
        nxt = child.get_next_sibling()
        box.remove(child)
        child = nxt


def clear_flowbox(fb: Gtk.FlowBox) -> None:
    if hasattr(fb, "remove_all"):
        fb.remove_all()
        return
    child = fb.get_first_child()
    while child is not None:
        nxt = child.get_next_sibling()
        fb.remove(child)
        child = nxt


def resolve_executable(candidates: tuple[str, ...]) -> str | None:
    for cand in candidates:
        expanded = os.path.expanduser(cand)
        if os.path.sep in expanded or expanded.startswith("."):
            if os.path.isfile(expanded) and os.access(expanded, os.X_OK):
                return expanded
        else:
            found = shutil.which(expanded)
            if found:
                return found
    return None


def spawn_detached(candidates: tuple[str, ...], args: tuple[str, ...] = ()) -> tuple[bool, str]:
    exe = resolve_executable(candidates)
    if not exe:
        return False, candidates[0]
    try:
        subprocess.Popen(
            [exe, *args],
            start_new_session=True,
            stdin=subprocess.DEVNULL,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
        )
        return True, exe
    except Exception:
        return False, candidates[0]


def get_gnome_version() -> str:
    global _GNOME_VER_CACHE
    if _GNOME_VER_CACHE is not None:
        return _GNOME_VER_CACHE

    xml_path = Path("/usr/share/gnome/gnome-version.xml")
    if xml_path.is_file():
        try:
            root = ET.parse(xml_path).getroot()
            plat = (root.findtext("platform") or "").strip()
            minor = (root.findtext("minor") or "").strip()
            micro = (root.findtext("micro") or "").strip()
            ver = ".".join(p for p in (plat, minor, micro) if p)
            if ver:
                _GNOME_VER_CACHE = f"GNOME {ver}"
                return _GNOME_VER_CACHE
        except Exception:
            pass

    if shutil.which("gnome-shell"):
        try:
            res = subprocess.run(
                ["gnome-shell", "--version"],
                capture_output=True,
                text=True,
                timeout=3,
                check=False,
            )
            out = (res.stdout or "").strip()
            if out:
                _GNOME_VER_CACHE = out
                return _GNOME_VER_CACHE
        except Exception:
            pass

    desk = os.environ.get("XDG_CURRENT_DESKTOP") or "GNOME"
    _GNOME_VER_CACHE = desk
    return _GNOME_VER_CACHE


def collect_system_info() -> dict[str, Any]:
    os_pretty = f"{platform.system()} {platform.release()}"
    os_release = Path("/etc/os-release")
    if os_release.is_file():
        try:
            for line in os_release.read_text(encoding="utf-8", errors="replace").splitlines():
                if line.startswith("PRETTY_NAME="):
                    os_pretty = line.split("=", 1)[1].strip().strip('"').strip("'")
                    break
        except Exception:
            pass

    cpu_model = platform.processor() or platform.machine() or "Unknown CPU"
    cpu_cores = os.cpu_count() or 1
    cpuinfo = Path("/proc/cpuinfo")
    if cpuinfo.is_file():
        try:
            for line in cpuinfo.read_text(encoding="utf-8", errors="replace").splitlines():
                if line.lower().startswith("model name") and ":" in line:
                    cpu_model = line.split(":", 1)[1].strip()
                    break
        except Exception:
            pass

    mem_total_kb = 0
    mem_avail_kb = 0
    meminfo = Path("/proc/meminfo")
    if meminfo.is_file():
        try:
            for line in meminfo.read_text(encoding="utf-8", errors="replace").splitlines():
                if line.startswith("MemTotal:"):
                    mem_total_kb = int(line.split()[1])
                elif line.startswith("MemAvailable:"):
                    mem_avail_kb = int(line.split()[1])
        except Exception:
            pass

    uptime_sec = 0.0
    uptime_path = Path("/proc/uptime")
    if uptime_path.is_file():
        try:
            uptime_sec = float(uptime_path.read_text(encoding="utf-8").split()[0])
        except Exception:
            pass

    up_days = int(uptime_sec // 86400)
    up_hours = int((uptime_sec % 86400) // 3600)
    up_mins = int((uptime_sec % 3600) // 60)

    try:
        hostname = socket.gethostname()
    except Exception:
        hostname = "localhost"

    try:
        username = getpass.getuser()
    except Exception:
        username = os.environ.get("USER", "user")

    xdg_sess = (os.environ.get("XDG_SESSION_TYPE") or "").strip().lower()
    if os.environ.get("WAYLAND_DISPLAY") or xdg_sess == "wayland":
        session_type = "Wayland"
    elif os.environ.get("DISPLAY") or xdg_sess == "x11":
        session_type = "X11"
    elif xdg_sess:
        session_type = xdg_sess.capitalize()
    else:
        session_type = "Wayland"

    return {
        "os_pretty": os_pretty,
        "kernel": platform.release(),
        "desktop": get_gnome_version(),
        "session": session_type,
        "cpu_model": cpu_model,
        "cpu_cores": cpu_cores,
        "mem_total_gb": mem_total_kb / (1024.0 * 1024.0) if mem_total_kb else 0.0,
        "mem_avail_gb": mem_avail_kb / (1024.0 * 1024.0) if mem_avail_kb else 0.0,
        "bits": struct.calcsize("P") * 8,
        "arch": platform.machine() or "x86_64",
        "hostname": hostname,
        "username": username,
        "up_days": up_days,
        "up_hours": up_hours,
        "up_mins": up_mins,
    }


def collect_packages_raw() -> list[dict[str, Any]]:
    rows: list[dict[str, Any]] = []

    if shutil.which("rpm"):
        try:
            res = subprocess.run(
                [
                    "rpm",
                    "-qa",
                    "--qf",
                    "%{NAME}\t%{VERSION}-%{RELEASE}\t%{SIZE}\t%{INSTALLTIME}\t%{VENDOR}\t%{SUMMARY}\n",
                ],
                capture_output=True,
                text=True,
                timeout=25,
                check=False,
            )
            for line in res.stdout.splitlines():
                parts = line.split("\t")
                if len(parts) < 6:
                    continue
                name, ver, sz_s, ts_s, vendor, summary = (p.strip() for p in parts[:6])
                if not vendor or vendor == "(none)":
                    vendor = "AlmaLinux"
                try:
                    sz = int(sz_s)
                except ValueError:
                    sz = 0
                try:
                    ts = int(ts_s)
                    date_str = datetime.datetime.fromtimestamp(ts).strftime("%Y-%m-%d")
                except Exception:
                    ts = 0
                    date_str = "—"
                rows.append(
                    {
                        "name": name,
                        "pkg_id": name,
                        "version": ver,
                        "size_bytes": sz,
                        "size_str": format_bytes(sz),
                        "install_ts": ts,
                        "install_date": date_str,
                        "publisher": vendor,
                        "summary": summary,
                        "source": "RPM",
                    }
                )
        except Exception:
            pass

    if shutil.which("flatpak"):
        try:
            c_env = os.environ.copy()
            c_env["LC_ALL"] = "C"
            res = subprocess.run(
                [
                    "flatpak",
                    "list",
                    "--app",
                    "--columns=name,application,version,size,description",
                ],
                capture_output=True,
                text=True,
                timeout=12,
                check=False,
                env=c_env,
            )
            for line in res.stdout.splitlines():
                parts = line.split("\t")
                if not parts or not parts[0].strip():
                    continue
                fp_name = parts[0].strip()
                fp_id = parts[1].strip() if len(parts) > 1 else ""
                fp_ver = (parts[2].strip() if len(parts) > 2 else "") or "—"
                fp_sz_raw = parts[3].strip() if len(parts) > 3 else ""
                fp_desc = (parts[4].strip() if len(parts) > 4 else "") or fp_id
                sz_bytes = parse_human_size(fp_sz_raw)
                id_parts = [p for p in fp_id.split(".") if p]
                fp_pub = id_parts[1].capitalize() if len(id_parts) >= 2 else "Flatpak"
                rows.append(
                    {
                        "name": fp_name,
                        "pkg_id": fp_id or fp_name,
                        "version": fp_ver,
                        "size_bytes": sz_bytes,
                        "size_str": fp_sz_raw or format_bytes(sz_bytes),
                        "install_ts": 0,
                        "install_date": "—",
                        "publisher": f"{fp_pub} (Flatpak)",
                        "summary": fp_desc,
                        "source": "Flatpak",
                    }
                )
        except Exception:
            pass

    rows.sort(key=lambda r: r["name"].lower())
    return rows


def collect_network_info() -> dict[str, Any]:
    adapters: list[dict[str, Any]] = []
    has_default_route = False

    ip_bin = (
        shutil.which("ip")
        or ("/usr/sbin/ip" if Path("/usr/sbin/ip").is_file() else None)
        or ("/sbin/ip" if Path("/sbin/ip").is_file() else None)
    )
    if ip_bin:
        try:
            rt = subprocess.run(
                [ip_bin, "-j", "route", "show", "default"],
                capture_output=True,
                text=True,
                timeout=3,
                check=False,
            )
            parsed_rt = json.loads(rt.stdout or "[]")
            has_default_route = bool(parsed_rt)
        except Exception:
            has_default_route = False

        try:
            res = subprocess.run(
                [ip_bin, "-j", "addr"],
                capture_output=True,
                text=True,
                timeout=4,
                check=False,
            )
            data = json.loads(res.stdout or "[]")
            for item in data:
                ifname = str(item.get("ifname") or "")
                if not ifname:
                    continue
                sys_dir = Path("/sys/class/net") / ifname
                oper = str(item.get("operstate") or "UNKNOWN").upper()
                if (sys_dir / "operstate").is_file():
                    try:
                        oper = (sys_dir / "operstate").read_text(encoding="utf-8").strip().upper()
                    except Exception:
                        pass
                mac = str(item.get("address") or "")
                if not mac and (sys_dir / "address").is_file():
                    try:
                        mac = (sys_dir / "address").read_text(encoding="utf-8").strip()
                    except Exception:
                        pass

                rx_bytes = 0
                tx_bytes = 0
                try:
                    rx_bytes = int((sys_dir / "statistics" / "rx_bytes").read_text(encoding="utf-8").strip())
                    tx_bytes = int((sys_dir / "statistics" / "tx_bytes").read_text(encoding="utf-8").strip())
                except Exception:
                    pass

                ipv4_list: list[str] = []
                ipv6_list: list[str] = []
                for ai in item.get("addr_info") or []:
                    fam = ai.get("family")
                    local = ai.get("local")
                    pref = ai.get("prefixlen")
                    if not local:
                        continue
                    addr_s = f"{local}/{pref}" if pref is not None else str(local)
                    if fam == "inet":
                        ipv4_list.append(addr_s)
                    elif fam == "inet6":
                        ipv6_list.append(addr_s)

                is_up = oper == "UP" or ("UP" in (item.get("flags") or []) and oper != "DOWN" and bool(ipv4_list))
                adapters.append(
                    {
                        "name": ifname,
                        "is_loopback": ifname == "lo" or "LOOPBACK" in (item.get("flags") or []),
                        "operstate": oper,
                        "is_up": is_up,
                        "mac": mac or "—",
                        "ipv4": ipv4_list,
                        "ipv6": ipv6_list,
                        "rx_bytes": rx_bytes,
                        "tx_bytes": tx_bytes,
                    }
                )
        except Exception:
            pass

    # Fallback directly from /sys/class/net if ip -j addr unavailable
    if not adapters and Path("/sys/class/net").is_dir():
        for entry in sorted(Path("/sys/class/net").iterdir()):
            ifname = entry.name
            try:
                oper = (entry / "operstate").read_text(encoding="utf-8").strip().upper()
            except Exception:
                oper = "UNKNOWN"
            try:
                mac = (entry / "address").read_text(encoding="utf-8").strip()
            except Exception:
                mac = "—"
            try:
                rx_bytes = int((entry / "statistics" / "rx_bytes").read_text(encoding="utf-8").strip())
                tx_bytes = int((entry / "statistics" / "tx_bytes").read_text(encoding="utf-8").strip())
            except Exception:
                rx_bytes = 0
                tx_bytes = 0
            adapters.append(
                {
                    "name": ifname,
                    "is_loopback": ifname == "lo",
                    "operstate": oper,
                    "is_up": oper == "UP",
                    "mac": mac,
                    "ipv4": [],
                    "ipv6": [],
                    "rx_bytes": rx_bytes,
                    "tx_bytes": tx_bytes,
                }
            )

    adapters.sort(key=lambda a: (a["is_loopback"], not a["is_up"], a["name"]))
    non_lo_up = [a for a in adapters if not a["is_loopback"] and a["is_up"]]
    primary = non_lo_up[0]["name"] if non_lo_up else ""
    has_net = bool(non_lo_up)
    has_inet = has_net and (has_default_route or any(a["ipv4"] for a in non_lo_up))

    return {
        "hostname": socket.gethostname(),
        "adapters": adapters,
        "has_network": has_net,
        "has_internet": has_inet,
        "primary_iface": primary,
    }


def collect_power_profiles() -> dict[str, Any]:
    exe = shutil.which("powerprofilesctl")
    if not exe:
        return {"available": False, "active": "balanced", "profiles": []}

    active = ""
    profiles: list[str] = []
    try:
        res = subprocess.run([exe, "list"], capture_output=True, text=True, timeout=3, check=False)
        for line in res.stdout.splitlines():
            stripped = line.strip()
            for p in ("performance", "balanced", "power-saver"):
                if stripped.startswith(f"* {p}:") or stripped.startswith(f"{p}:"):
                    if p not in profiles:
                        profiles.append(p)
                    if stripped.startswith("*"):
                        active = p
        if not active:
            g = subprocess.run([exe, "get"], capture_output=True, text=True, timeout=3, check=False)
            active = (g.stdout or "").strip()
    except Exception:
        return {"available": False, "active": "balanced", "profiles": []}

    return {
        "available": bool(profiles),
        "active": active or "balanced",
        "profiles": profiles,
    }


def collect_region_info() -> dict[str, Any]:
    tz = ""
    ntp_synced = False
    if shutil.which("timedatectl"):
        try:
            res = subprocess.run(
                ["timedatectl", "show", "-p", "Timezone", "-p", "NTPSynchronized"],
                capture_output=True,
                text=True,
                timeout=3,
                check=False,
            )
            for line in res.stdout.splitlines():
                if line.startswith("Timezone="):
                    tz = line.split("=", 1)[1].strip()
                elif line.startswith("NTPSynchronized="):
                    ntp_synced = line.split("=", 1)[1].strip().lower() == "yes"
        except Exception:
            pass

    if not tz:
        tz_file = Path("/etc/timezone")
        if tz_file.is_file():
            try:
                tz = tz_file.read_text(encoding="utf-8").strip()
            except Exception:
                pass
    if not tz:
        tz = time.tzname[0] if time.tzname else "UTC"

    return {"timezone": tz, "ntp_synced": ntp_synced}


def collect_user_info() -> dict[str, Any]:
    username = getpass.getuser()
    fullname = username
    uid = os.getuid() if hasattr(os, "getuid") else 1000
    gid = os.getgid() if hasattr(os, "getgid") else 1000
    home = str(Path.home())
    shell = os.environ.get("SHELL", "/bin/bash")
    groups: list[str] = []
    is_admin = uid == 0

    if pwd is not None:
        try:
            pw = pwd.getpwuid(uid)
            username = pw.pw_name
            gecos = (pw.pw_gecos or "").split(",")[0].strip()
            fullname = gecos or username
            gid = pw.pw_gid
            home = pw.pw_dir
            shell = pw.pw_shell
        except Exception:
            pass

    if grp is not None:
        try:
            user_gids = set(os.getgroups()) if hasattr(os, "getgroups") else set()
            user_gids.add(gid)
            for g in grp.getgrall():
                if g.gr_gid in user_gids or username in g.gr_mem:
                    if g.gr_name not in groups:
                        groups.append(g.gr_name)
            if any(ag in groups for ag in ("wheel", "sudo", "admin", "root")):
                is_admin = True
        except Exception:
            pass

    avatar_path: Path | None = None
    for cand in (
        Path(home) / ".face",
        Path(home) / ".face.icon",
        Path(f"/var/lib/AccountsService/icons/{username}"),
    ):
        try:
            if cand.is_file():
                avatar_path = cand
                break
        except OSError:
            continue

    return {
        "username": username,
        "fullname": fullname,
        "uid": uid,
        "gid": gid,
        "home": home,
        "shell": shell,
        "groups": sorted(groups),
        "is_admin": is_admin,
        "avatar_path": avatar_path,
    }


def load_gnome_session_gsettings() -> Gio.Settings | None:
    try:
        src = Gio.SettingsSchemaSource.get_default()
        if src and src.lookup("org.gnome.desktop.session", True):
            return Gio.Settings.new("org.gnome.desktop.session")
    except Exception:
        pass
    return None


def _gsettings_schema_has_key(gs: Any, key: str) -> bool:
    if gs is None:
        return False
    try:
        props = getattr(gs, "props", None)
        schema = getattr(props, "settings_schema", None) if props is not None else None
        if schema is not None and hasattr(schema, "has_key"):
            return bool(schema.has_key(key))
    except Exception:
        return False
    has_key_fn = getattr(gs, "has_key", None)
    if callable(has_key_fn):
        try:
            return bool(has_key_fn(key))
        except Exception:
            return False
    return True


def load_gnome_power_gsettings() -> Gio.Settings | None:
    try:
        src = Gio.SettingsSchemaSource.get_default()
        if src and src.lookup(GNOME_POWER_SCHEMA, True):
            return Gio.Settings.new(GNOME_POWER_SCHEMA)
    except Exception:
        pass
    return None


def _gsettings_cli_get(schema: str, key: str) -> str | None:
    exe = shutil.which("gsettings")
    if not exe:
        return None
    try:
        res = subprocess.run(
            [exe, "get", schema, key],
            capture_output=True,
            text=True,
            timeout=3,
            check=False,
        )
        if res.returncode == 0:
            return (res.stdout or "").strip()
    except Exception:
        pass
    return None


def _gsettings_cli_set(schema: str, key: str, value: str) -> bool:
    exe = shutil.which("gsettings")
    if not exe:
        return False
    try:
        res = subprocess.run(
            [exe, "set", schema, key, value],
            capture_output=True,
            text=True,
            timeout=3,
            check=False,
        )
        return res.returncode == 0
    except Exception:
        return False


def read_power_sleep_and_button_settings(
    power_gs: Any | None = None,
    *,
    allow_cli: bool = True,
) -> dict[str, Any]:
    """Read AC/Battery sleep timeouts & power-button-action from org.gnome.settings-daemon.plugins.power."""
    gs = power_gs if power_gs is not None else load_gnome_power_gsettings()
    available = gs is not None

    ac_timeout = 3600
    ac_type = "suspend"
    bat_timeout = 900
    bat_type = "suspend"
    btn_action = "suspend"

    if gs is not None:
        try:
            if _gsettings_schema_has_key(gs, "sleep-inactive-ac-timeout"):
                ac_timeout = int(gs.get_int("sleep-inactive-ac-timeout"))
            if _gsettings_schema_has_key(gs, "sleep-inactive-ac-type"):
                ac_type = str(gs.get_string("sleep-inactive-ac-type"))
            if _gsettings_schema_has_key(gs, "sleep-inactive-battery-timeout"):
                bat_timeout = int(gs.get_int("sleep-inactive-battery-timeout"))
            if _gsettings_schema_has_key(gs, "sleep-inactive-battery-type"):
                bat_type = str(gs.get_string("sleep-inactive-battery-type"))
            if _gsettings_schema_has_key(gs, "power-button-action"):
                btn_action = str(gs.get_string("power-button-action"))
        except Exception:
            pass
    elif allow_cli:
        raw_ac_t = _gsettings_cli_get(GNOME_POWER_SCHEMA, "sleep-inactive-ac-timeout")
        raw_ac_ty = _gsettings_cli_get(GNOME_POWER_SCHEMA, "sleep-inactive-ac-type")
        raw_bat_t = _gsettings_cli_get(GNOME_POWER_SCHEMA, "sleep-inactive-battery-timeout")
        raw_bat_ty = _gsettings_cli_get(GNOME_POWER_SCHEMA, "sleep-inactive-battery-type")
        raw_btn = _gsettings_cli_get(GNOME_POWER_SCHEMA, "power-button-action")
        if any(v is not None for v in (raw_ac_t, raw_ac_ty, raw_bat_t, raw_bat_ty, raw_btn)):
            available = True
        if raw_ac_t is not None:
            try:
                ac_timeout = int(raw_ac_t.split()[-1])
            except ValueError:
                pass
        if raw_ac_ty is not None:
            ac_type = raw_ac_ty.strip("'\"")
        if raw_bat_t is not None:
            try:
                bat_timeout = int(raw_bat_t.split()[-1])
            except ValueError:
                pass
        if raw_bat_ty is not None:
            bat_type = raw_bat_ty.strip("'\"")
        if raw_btn is not None:
            btn_action = raw_btn.strip("'\"")

    return {
        "available": available,
        "ac_timeout": ac_timeout,
        "ac_type": ac_type,
        "ac_option_id": map_gsettings_to_sleep_option_id(ac_timeout, ac_type),
        "battery_timeout": bat_timeout,
        "battery_type": bat_type,
        "battery_option_id": map_gsettings_to_sleep_option_id(bat_timeout, bat_type),
        "power_button_action": normalize_power_button_action(btn_action),
    }


def write_power_sleep_setting(
    power_gs: Any | None,
    target: str,
    timeout_sec: int,
    *,
    allow_cli: bool = True,
) -> bool:
    """Persist AC or Battery sleep timeout & sleep type to org.gnome.settings-daemon.plugins.power."""
    tgt = (target or "").strip().lower()
    if tgt not in ("ac", "battery"):
        raise ValueError(f"Unsupported sleep target: {target!r} (expected 'ac' or 'battery')")
    sec, stype = map_sleep_timeout_to_gsettings(timeout_sec)
    t_key = f"sleep-inactive-{tgt}-timeout"
    ty_key = f"sleep-inactive-{tgt}-type"

    gs = power_gs if power_gs is not None else load_gnome_power_gsettings()
    if gs is not None:
        ok = False
        try:
            if _gsettings_schema_has_key(gs, t_key):
                gs.set_int(t_key, sec)
                ok = True
            if _gsettings_schema_has_key(gs, ty_key):
                gs.set_string(ty_key, stype)
                ok = True
        except Exception:
            return False
        return ok
    if allow_cli:
        ok1 = _gsettings_cli_set(GNOME_POWER_SCHEMA, t_key, str(sec))
        ok2 = _gsettings_cli_set(GNOME_POWER_SCHEMA, ty_key, stype)
        return ok1 and ok2
    return False


def write_power_button_action(
    power_gs: Any | None,
    action: str,
    *,
    allow_cli: bool = True,
) -> bool:
    """Persist power-button-action to org.gnome.settings-daemon.plugins.power."""
    norm = normalize_power_button_action(action)
    gs = power_gs if power_gs is not None else load_gnome_power_gsettings()
    if gs is not None:
        try:
            if _gsettings_schema_has_key(gs, "power-button-action"):
                gs.set_string("power-button-action", norm)
                return True
        except Exception:
            return False
        return False
    if allow_cli:
        return _gsettings_cli_set(GNOME_POWER_SCHEMA, "power-button-action", norm)
    return False


def collect_backlight_info() -> dict[str, Any]:
    """Inspect /sys/class/backlight for hardware display brightness support."""
    root = Path("/sys/class/backlight")
    if root.is_dir():
        try:
            for dev in sorted(root.iterdir()):
                cur_p = dev / "brightness"
                max_p = dev / "max_brightness"
                if cur_p.is_file() and max_p.is_file():
                    cur = int(cur_p.read_text(encoding="utf-8").strip())
                    mx = max(1, int(max_p.read_text(encoding="utf-8").strip()))
                    pct = max(5, min(100, int(round(cur * 100.0 / mx))))
                    writable = os.access(cur_p, os.W_OK) or bool(shutil.which("brightnessctl"))
                    return {
                        "available": True,
                        "writable": writable,
                        "pct": pct,
                        "max_val": mx,
                        "device_path": dev,
                    }
        except Exception:
            pass
    return {"available": False, "writable": False, "pct": 80, "max_val": 100, "device_path": None}


def set_backlight_percent_async(info: dict[str, Any], pct: int) -> None:
    """Apply display brightness via brightnessctl or sysfs without blocking UI."""
    clamped = max(5, min(100, int(pct)))
    bctl = shutil.which("brightnessctl")
    dev_path: Path | None = info.get("device_path")
    max_val = max(1, int(info.get("max_val") or 100))

    def _run() -> None:
        if bctl:
            try:
                subprocess.run([bctl, "set", f"{clamped}%"], timeout=3, check=False)
                return
            except Exception:
                pass
        if dev_path is not None:
            try:
                target = max(1, int(round(max_val * clamped / 100.0)))
                (dev_path / "brightness").write_text(str(target), encoding="utf-8")
            except Exception:
                pass

    threading.Thread(target=_run, daemon=True).start()


def make_sys_aurora_background() -> Gtk.DrawingArea:
    """Iconic Windows 7 System Properties sky-blue-to-cyan Aurora glass banner."""
    area = Gtk.DrawingArea()
    area.set_content_height(78)
    area.set_hexpand(True)

    def _draw(_a: Gtk.DrawingArea, cr: cairo.Context, w: int, h: int) -> None:
        if w <= 0 or h <= 0:
            return
        # Base sky-blue to turquoise horizontal gradient
        bg = cairo.LinearGradient(0, 0, w, h * 0.4)
        bg.add_color_stop_rgb(0.0, 0.08, 0.34, 0.68)
        bg.add_color_stop_rgb(0.42, 0.15, 0.54, 0.86)
        bg.add_color_stop_rgb(0.78, 0.18, 0.68, 0.88)
        bg.add_color_stop_rgb(1.0, 0.10, 0.46, 0.78)
        cr.rectangle(0, 0, w, h)
        cr.set_source(bg)
        cr.fill()

        # Flowing Win7 Aurora translucent cyan wave ribbon 1
        cr.save()
        cr.move_to(0, h * 0.72)
        cr.curve_to(w * 0.25, h * 0.12, w * 0.58, h * 1.05, w, h * 0.28)
        cr.line_to(w, h)
        cr.line_to(0, h)
        cr.close_path()
        w1 = cairo.LinearGradient(0, 0, w, 0)
        w1.add_color_stop_rgba(0.0, 0.58, 0.92, 1.0, 0.18)
        w1.add_color_stop_rgba(0.5, 0.42, 0.88, 0.98, 0.30)
        w1.add_color_stop_rgba(1.0, 0.72, 0.96, 1.0, 0.20)
        cr.set_source(w1)
        cr.fill()
        cr.restore()

        # Flowing luminous specular ribbon 2
        cr.save()
        cr.move_to(0, h * 0.35)
        cr.curve_to(w * 0.30, h * 0.78, w * 0.68, -h * 0.10, w, h * 0.56)
        cr.set_line_width(2.0)
        cr.set_source_rgba(1.0, 1.0, 1.0, 0.34)
        cr.stroke()
        cr.restore()

        # Top glass highlight bevel
        gloss = cairo.LinearGradient(0, 0, 0, h * 0.48)
        gloss.add_color_stop_rgba(0.0, 1.0, 1.0, 1.0, 0.34)
        gloss.add_color_stop_rgba(1.0, 1.0, 1.0, 1.0, 0.02)
        cr.rectangle(0, 0, w, h * 0.48)
        cr.set_source(gloss)
        cr.fill()

    area.set_draw_func(_draw)
    return area


def _hex_to_rgb(hex_color: str) -> tuple[float, float, float]:
    clean = hex_color.strip().lstrip("#")
    if len(clean) != 6:
        return (0.14, 0.42, 0.70)
    try:
        return (
            int(clean[0:2], 16) / 255.0,
            int(clean[2:4], 16) / 255.0,
            int(clean[4:6], 16) / 255.0,
        )
    except ValueError:
        return (0.14, 0.42, 0.70)


def make_glass_swatch_tile(hex_color: str) -> Gtk.DrawingArea:
    """Glossy 3D Windows 7 Aero Glass color swatch tile."""
    r, g, b = _hex_to_rgb(hex_color)
    da = Gtk.DrawingArea()
    da.set_content_width(48)
    da.set_content_height(30)
    da.set_halign(Gtk.Align.CENTER)
    da.set_valign(Gtk.Align.CENTER)

    def _draw(_a: Gtk.DrawingArea, cr: cairo.Context, w: int, h: int) -> None:
        # Base 4-stop glossy bevel gradient
        grad = cairo.LinearGradient(0, 0, 0, h)
        grad.add_color_stop_rgb(0.0, min(1.0, r + 0.38), min(1.0, g + 0.38), min(1.0, b + 0.38))
        grad.add_color_stop_rgb(0.46, min(1.0, r + 0.08), min(1.0, g + 0.08), min(1.0, b + 0.08))
        grad.add_color_stop_rgb(0.50, r * 0.72, g * 0.72, b * 0.72)
        grad.add_color_stop_rgb(1.0, min(1.0, r + 0.18), min(1.0, g + 0.18), min(1.0, b + 0.18))
        cr.rectangle(1, 1, w - 2, h - 2)
        cr.set_source(grad)
        cr.fill()

        # Signature Aero diagonal reflection streak
        cr.save()
        cr.move_to(w * 0.18, 1)
        cr.line_to(w * 0.48, 1)
        cr.line_to(w * 0.28, h - 1)
        cr.line_to(w * 0.04, h - 1)
        cr.close_path()
        cr.set_source_rgba(1.0, 1.0, 1.0, 0.24)
        cr.fill()
        cr.restore()

        # Inner white specular highlight
        cr.rectangle(1.5, 1.5, w - 3, h - 3)
        cr.set_source_rgba(1.0, 1.0, 1.0, 0.65)
        cr.set_line_width(1.0)
        cr.stroke()

        # Outer crisp border
        cr.rectangle(0.5, 0.5, w - 1, h - 1)
        cr.set_source_rgba(0.08, 0.16, 0.28, 0.72)
        cr.set_line_width(1.0)
        cr.stroke()

    da.set_draw_func(_draw)
    return da


def make_uac_shield_icon(size: int = 15) -> Gtk.DrawingArea:
    """Clean-room glossy Windows 7 4-quadrant UAC security shield mini-icon."""
    da = Gtk.DrawingArea()
    da.set_content_width(size)
    da.set_content_height(size)
    da.set_halign(Gtk.Align.CENTER)
    da.set_valign(Gtk.Align.CENTER)

    def _draw(_a: Gtk.DrawingArea, cr: cairo.Context, w: int, h: int) -> None:
        if w <= 0 or h <= 0:
            return
        cx = w * 0.5
        pad = 1.1
        top_y = pad + 0.6
        mid_y = h * 0.54
        bot_y = h - pad
        left_x = pad + 0.8
        right_x = w - pad - 0.8

        def _shield_path() -> None:
            cr.move_to(cx, top_y)
            cr.curve_to(cx + (right_x - cx) * 0.55, top_y + 0.6, right_x, top_y + 1.4, right_x, top_y + 2.2)
            cr.line_to(right_x, mid_y)
            cr.curve_to(right_x, h * 0.78, cx + 2.2, bot_y - 0.8, cx, bot_y)
            cr.curve_to(cx - 2.2, bot_y - 0.8, left_x, h * 0.78, left_x, mid_y)
            cr.line_to(left_x, top_y + 2.2)
            cr.curve_to(left_x, top_y + 1.4, cx - (cx - left_x) * 0.55, top_y + 0.6, cx, top_y)
            cr.close_path()

        cr.save()
        _shield_path()
        cr.clip()

        # Classic 4-quadrant blue & gold UAC shield faces
        # Top-left: sapphire blue
        g_tl = cairo.LinearGradient(left_x, top_y, cx, mid_y)
        g_tl.add_color_stop_rgb(0.0, 0.25, 0.58, 0.94)
        g_tl.add_color_stop_rgb(1.0, 0.08, 0.34, 0.74)
        cr.rectangle(0, 0, cx, mid_y)
        cr.set_source(g_tl)
        cr.fill()

        # Top-right: warm gold
        g_tr = cairo.LinearGradient(cx, top_y, right_x, mid_y)
        g_tr.add_color_stop_rgb(0.0, 1.00, 0.86, 0.28)
        g_tr.add_color_stop_rgb(1.0, 0.92, 0.66, 0.08)
        cr.rectangle(cx, 0, w - cx, mid_y)
        cr.set_source(g_tr)
        cr.fill()

        # Bottom-left: warm gold
        g_bl = cairo.LinearGradient(left_x, mid_y, cx, bot_y)
        g_bl.add_color_stop_rgb(0.0, 0.98, 0.80, 0.22)
        g_bl.add_color_stop_rgb(1.0, 0.84, 0.56, 0.06)
        cr.rectangle(0, mid_y, cx, h - mid_y)
        cr.set_source(g_bl)
        cr.fill()

        # Bottom-right: sapphire blue
        g_br = cairo.LinearGradient(cx, mid_y, right_x, bot_y)
        g_br.add_color_stop_rgb(0.0, 0.16, 0.48, 0.88)
        g_br.add_color_stop_rgb(1.0, 0.05, 0.26, 0.62)
        cr.rectangle(cx, mid_y, w - cx, h - mid_y)
        cr.set_source(g_br)
        cr.fill()

        # Crisp internal quadrant divider cross
        cr.set_source_rgba(1.0, 1.0, 1.0, 0.62)
        cr.set_line_width(0.8)
        cr.move_to(cx, top_y)
        cr.line_to(cx, bot_y)
        cr.move_to(left_x, mid_y)
        cr.line_to(right_x, mid_y)
        cr.stroke()

        # Upper glossy glass highlight
        gloss = cairo.LinearGradient(0, top_y, 0, mid_y)
        gloss.add_color_stop_rgba(0.0, 1.0, 1.0, 1.0, 0.52)
        gloss.add_color_stop_rgba(1.0, 1.0, 1.0, 1.0, 0.05)
        cr.rectangle(0, top_y, w, (mid_y - top_y) * 0.85)
        cr.set_source(gloss)
        cr.fill()
        cr.restore()

        # Crisp silver-steel outer rim
        _shield_path()
        cr.set_source_rgba(0.28, 0.36, 0.46, 0.88)
        cr.set_line_width(1.0)
        cr.stroke()

    da.set_draw_func(_draw)
    return da


def make_sys_sidebar_aurora() -> Gtk.DrawingArea:
    """Authentic Win7 System Properties vertical #F1F5FB pane with sweeping bottom aurora waves."""
    area = Gtk.DrawingArea()
    area.set_hexpand(True)
    area.set_vexpand(True)

    def _draw(_a: Gtk.DrawingArea, cr: cairo.Context, w: int, h: int) -> None:
        if w <= 0 or h <= 0:
            return
        # Base vertical #F1F5FB ice-blue Win7 sidebar gradient
        bg = cairo.LinearGradient(0, 0, 0, h)
        bg.add_color_stop_rgb(0.0, 0.945, 0.961, 0.984)   # #F1F5FB
        bg.add_color_stop_rgb(0.55, 0.922, 0.951, 0.988)
        bg.add_color_stop_rgb(0.84, 0.863, 0.925, 0.980)
        bg.add_color_stop_rgb(1.0, 0.788, 0.892, 0.969)
        cr.rectangle(0, 0, w, h)
        cr.set_source(bg)
        cr.fill()

        # Bottom-left turquoise-cyan Win7 aurora luminous bloom
        glow = cairo.RadialGradient(w * 0.14, h * 0.94, 4.0, w * 0.24, h * 0.86, max(w, h) * 0.58)
        glow.add_color_stop_rgba(0.0, 0.18, 0.68, 0.90, 0.34)
        glow.add_color_stop_rgba(0.42, 0.32, 0.76, 0.94, 0.18)
        glow.add_color_stop_rgba(1.0, 0.52, 0.84, 0.98, 0.0)
        cr.rectangle(0, 0, w, h)
        cr.set_source(glow)
        cr.fill()

        # Primary diagonal sweeping aurora wave band (lower half)
        cr.save()
        cr.move_to(0, h * 0.56)
        cr.curve_to(w * 0.36, h * 0.44, w * 0.66, h * 0.76, w, h * 0.62)
        cr.line_to(w, h)
        cr.line_to(0, h)
        cr.close_path()
        ribbon1 = cairo.LinearGradient(0, h * 0.48, w, h)
        ribbon1.add_color_stop_rgba(0.0, 0.44, 0.80, 0.96, 0.26)
        ribbon1.add_color_stop_rgba(0.52, 0.24, 0.64, 0.90, 0.22)
        ribbon1.add_color_stop_rgba(1.0, 0.78, 0.92, 0.99, 0.16)
        cr.set_source(ribbon1)
        cr.fill()
        cr.restore()

        # Secondary lower sweeping wave crest (classic Win7 curved aurora fold)
        cr.save()
        cr.move_to(0, h * 0.76)
        cr.curve_to(w * 0.32, h * 0.68, w * 0.72, h * 0.88, w, h * 0.73)
        cr.line_to(w, h)
        cr.line_to(0, h)
        cr.close_path()
        ribbon2 = cairo.LinearGradient(0, h * 0.70, w, h)
        ribbon2.add_color_stop_rgba(0.0, 0.20, 0.64, 0.88, 0.20)
        ribbon2.add_color_stop_rgba(0.60, 0.38, 0.78, 0.95, 0.24)
        ribbon2.add_color_stop_rgba(1.0, 0.92, 0.97, 1.0, 0.14)
        cr.set_source(ribbon2)
        cr.fill()
        cr.restore()

        # Crisp white-ice specular silk arcs sweeping diagonally
        cr.save()
        cr.move_to(0, h * 0.56)
        cr.curve_to(w * 0.36, h * 0.44, w * 0.66, h * 0.76, w, h * 0.62)
        cr.set_line_width(1.6)
        cr.set_source_rgba(1.0, 1.0, 1.0, 0.68)
        cr.stroke()

        cr.move_to(w * 0.08, h * 0.98)
        cr.curve_to(w * 0.34, h * 0.66, w * 0.70, h * 0.56, w, h * 0.34)
        cr.set_line_width(1.4)
        cr.set_source_rgba(1.0, 1.0, 1.0, 0.56)
        cr.stroke()
        cr.restore()

        # Crisp inner right highlight beside the separator border
        cr.set_source_rgba(1.0, 1.0, 1.0, 0.82)
        cr.set_line_width(1.0)
        cr.move_to(w - 0.5, 0)
        cr.line_to(w - 0.5, h)
        cr.stroke()

    area.set_draw_func(_draw)
    return area


def _find_system_ui_asset(*rel_parts: str) -> Path | None:
    """Locate optional local BYOA Win7 branding/UI PNG asset (ADR-0005) with safe None fallback."""
    here = Path(__file__).resolve()
    rel = Path(*rel_parts)
    cp_dir = here.parent.parent
    candidates = [
        cp_dir / "assets" / rel,
        cp_dir / "assets" / rel.name,
        cp_dir.parent / "common" / "assets" / rel,
        Path.home() / ".local" / "share" / "aero7-apps" / "controlpanel" / "assets" / rel,
        Path.home() / ".local" / "share" / "aero7-apps" / "common" / "assets" / rel,
    ]
    if len(here.parents) > 4:
        candidates.append(here.parents[4] / "local-assets" / "ui" / rel)
    for cand in candidates:
        try:
            if cand.is_file():
                return cand
        except OSError:
            continue
    return None


def collect_sysdm_info() -> dict[str, Any]:
    """
    Collect real Linux system properties for the native 5-tab `sysdm.cpl` dialog
    (Computer Name / Hardware / Advanced / System Protection / Remote).
    Uses fast file reads and guarded short-timeout probes with safe headless fallback.
    """
    base = collect_system_info()
    hostname = base.get("hostname", socket.gethostname() or "localhost")
    chassis = ""
    hardware_vendor = ""
    hardware_model = ""
    default_target = "graphical.target"

    # 1. hostnamectl JSON probe (falls back gracefully on Windows/minimal containers)
    if shutil.which("hostnamectl"):
        try:
            proc = subprocess.run(
                ["hostnamectl", "--json=short"],
                capture_output=True,
                text=True,
                timeout=1.5,
                check=False,
            )
            if proc.returncode == 0 and proc.stdout.strip():
                j = json.loads(proc.stdout)
                hostname = str(j.get("StaticHostname") or j.get("Hostname") or hostname)
                chassis = str(j.get("Chassis") or "")
                hardware_vendor = str(j.get("HardwareVendor") or "")
                hardware_model = str(j.get("HardwareModel") or "")
        except Exception:
            pass

    # DMI sysfs fallback for motherboard/vendor
    for attr_name, dmi_path in (
        ("vendor", Path("/sys/class/dmi/id/sys_vendor")),
        ("model", Path("/sys/class/dmi/id/product_name")),
    ):
        if attr_name == "vendor" and not hardware_vendor and dmi_path.is_file():
            try:
                hardware_vendor = dmi_path.read_text(encoding="utf-8", errors="ignore").strip()
            except OSError:
                pass
        if attr_name == "model" and not hardware_model and dmi_path.is_file():
            try:
                hardware_model = dmi_path.read_text(encoding="utf-8", errors="ignore").strip()
            except OSError:
                pass

    # 2. PCI hardware devices summary
    pci_devices: list[str] = []
    if shutil.which("lspci"):
        try:
            proc = subprocess.run(["lspci"], capture_output=True, text=True, timeout=1.5, check=False)
            if proc.returncode == 0:
                for line in proc.stdout.splitlines():
                    parts = line.split(" ", 1)
                    if len(parts) == 2 and parts[1].strip():
                        pci_devices.append(parts[1].strip())
                    if len(pci_devices) >= 18:
                        break
        except Exception:
            pass

    # 3. Swap / virtual memory + systemd default target
    swap_total_mb = 0
    swap_free_mb = 0
    meminfo = Path("/proc/meminfo")
    if meminfo.is_file():
        try:
            for line in meminfo.read_text(encoding="utf-8", errors="ignore").splitlines():
                if line.startswith("SwapTotal:"):
                    swap_total_mb = int(line.split()[1]) // 1024
                elif line.startswith("SwapFree:"):
                    swap_free_mb = int(line.split()[1]) // 1024
        except Exception:
            pass

    if shutil.which("systemctl"):
        try:
            proc = subprocess.run(
                ["systemctl", "get-default"],
                capture_output=True,
                text=True,
                timeout=1.0,
                check=False,
            )
            if proc.returncode == 0 and proc.stdout.strip():
                default_target = proc.stdout.strip()
        except Exception:
            pass

    # 4. System Protection volumes + snapshot tools
    volumes: list[dict[str, Any]] = []
    try:
        du = shutil.disk_usage(os.path.abspath(os.sep))
        volumes.append(
            {
                "mount": os.path.abspath(os.sep),
                "total_gb": round(du.total / (1024 ** 3), 1),
                "used_gb": round(du.used / (1024 ** 3), 1),
                "free_gb": round(du.free / (1024 ** 3), 1),
            }
        )
    except OSError:
        pass

    snapshot_tools = [tool for tool in ("snapper", "timeshift", "btrfs") if shutil.which(tool)]

    # 5. Remote services status (sshd & gnome-remote-desktop)
    def _svc_state(unit: str, user_bus: bool = False) -> str:
        if not shutil.which("systemctl"):
            return "unknown"
        cmd = ["systemctl"] + (["--user"] if user_bus else []) + ["is-active", unit]
        try:
            proc = subprocess.run(cmd, capture_output=True, text=True, timeout=1.0, check=False)
            return (proc.stdout.strip() or "inactive")
        except Exception:
            return "unknown"

    sshd_state = _svc_state("sshd.service", user_bus=False)
    grd_state = _svc_state("gnome-remote-desktop.service", user_bus=True)

    return {
        "hostname": hostname,
        "workgroup": "WORKGROUP",
        "os_pretty": base.get("os_pretty", platform.platform()),
        "kernel": base.get("kernel", platform.release()),
        "arch": base.get("arch", platform.machine()),
        "bits": base.get("bits", "64"),
        "desktop": base.get("desktop", "GNOME"),
        "session": base.get("session", "Wayland"),
        "cpu_model": base.get("cpu_model", platform.processor() or "CPU"),
        "cpu_cores": base.get("cpu_cores", os.cpu_count() or 1),
        "mem_total_gb": base.get("mem_total_gb", 0.0),
        "mem_avail_gb": base.get("mem_avail_gb", 0.0),
        "swap_total_mb": swap_total_mb,
        "swap_free_mb": swap_free_mb,
        "chassis": chassis or "desktop",
        "hardware_vendor": hardware_vendor or "Generic PC",
        "hardware_model": hardware_model or base.get("arch", "x86_64"),
        "pci_devices": pci_devices,
        "default_target": default_target,
        "volumes": volumes,
        "snapshot_tools": snapshot_tools,
        "sshd_state": sshd_state,
        "grd_state": grd_state,
        "username": base.get("username", getpass.getuser()),
        "home_dir": str(Path.home()),
    }


def make_sys_edition_orb() -> Gtk.DrawingArea:
    """Win7 System edition graphic: loads local BYOA `branding/system-win7-logo.png` if present, else clean-room Cairo orb."""
    logo_surf: cairo.ImageSurface | None = None
    for rel in (("branding", "system-win7-logo.png"), ("branding", "system-win7-logo-100.png")):
        asset = _find_system_ui_asset(*rel)
        if asset is not None:
            try:
                surf = cairo.ImageSurface.create_from_png(str(asset))
                if surf.get_width() > 0 and surf.get_height() > 0:
                    logo_surf = surf
                    break
            except Exception:
                continue

    da = Gtk.DrawingArea()
    da.set_content_width(140 if logo_surf is not None else 96)
    da.set_content_height(96)
    da.set_halign(Gtk.Align.END)
    da.set_valign(Gtk.Align.START)

    def _draw(_a: Gtk.DrawingArea, cr: cairo.Context, w: int, h: int) -> None:
        if logo_surf is not None and w > 0 and h > 0:
            sw, sh = float(logo_surf.get_width()), float(logo_surf.get_height())
            if sw > 0 and sh > 0:
                sc = min(float(w) / sw, float(h) / sh, 1.0)
                dx = float(w) - sw * sc
                dy = (float(h) - sh * sc) * 0.5
                cr.save()
                cr.translate(dx, dy)
                cr.scale(sc, sc)
                cr.set_source_surface(logo_surf, 0.0, 0.0)
                if hasattr(cairo, "FILTER_BEST"):
                    cr.get_source().set_filter(cairo.FILTER_BEST)
                cr.paint()
                cr.restore()
                return
        cx, cy = w / 2.0, h / 2.0
        r = min(w, h) / 2.0 - 4.0

        # Soft ambient drop shadow
        sh = cairo.RadialGradient(cx, cy + 3.5, r * 0.52, cx, cy + 3.5, r + 4.0)
        sh.add_color_stop_rgba(0.0, 0.04, 0.14, 0.30, 0.36)
        sh.add_color_stop_rgba(1.0, 0.04, 0.14, 0.30, 0.0)
        cr.arc(cx, cy + 3.5, r + 4.0, 0, 2 * math.pi)
        cr.set_source(sh)
        cr.fill()

        # Deep sapphire-to-cyan glossy glass sphere base
        sph = cairo.RadialGradient(cx - r * 0.22, cy - r * 0.28, r * 0.08, cx, cy, r)
        sph.add_color_stop_rgb(0.0, 0.34, 0.70, 0.98)
        sph.add_color_stop_rgb(0.52, 0.08, 0.30, 0.64)
        sph.add_color_stop_rgb(0.86, 0.03, 0.14, 0.34)
        sph.add_color_stop_rgb(1.0, 0.14, 0.44, 0.74)
        cr.arc(cx, cy, r, 0, 2 * math.pi)
        cr.set_source(sph)
        cr.fill()

        # Bottom cyan inner refraction glow
        glow = cairo.RadialGradient(cx, cy + r * 0.64, 2.0, cx, cy + r * 0.56, r * 0.68)
        glow.add_color_stop_rgba(0.0, 0.48, 0.94, 1.0, 0.76)
        glow.add_color_stop_rgba(1.0, 0.20, 0.72, 0.98, 0.0)
        cr.save()
        cr.arc(cx, cy, r - 1.5, 0, 2 * math.pi)
        cr.clip()
        cr.rectangle(0, 0, w, h)
        cr.set_source(glow)
        cr.fill()

        # 4-pane luminous clean-room Aero7 diamond-wave crystal jewel
        panes = [
            (-1, -1, (0.95, 0.34, 0.18), (1.00, 0.62, 0.40)),  # Coral
            (1, -1, (0.46, 0.80, 0.20), (0.72, 0.94, 0.42)),   # Meadow
            (-1, 1, (0.14, 0.64, 0.98), (0.48, 0.86, 1.00)),   # Sky
            (1, 1, (0.98, 0.76, 0.12), (1.00, 0.90, 0.46)),    # Sun
        ]
        gap = 2.8
        pw = r * 0.44
        ph = r * 0.40
        for sx, sy, c_dark, c_light in panes:
            x0 = cx + (gap if sx > 0 else -gap - pw)
            y0 = cy + (gap if sy > 0 else -gap - ph) - 1.0
            wave = -2.4 if sx < 0 else 2.4
            cr.move_to(x0, y0 + wave)
            cr.curve_to(x0 + pw * 0.4, y0 - wave, x0 + pw * 0.6, y0 + wave, x0 + pw, y0 - wave * 0.4)
            cr.line_to(x0 + pw - 1.6, y0 + ph - wave * 0.4)
            cr.curve_to(x0 + pw * 0.6, y0 + ph + wave, x0 + pw * 0.4, y0 + ph - wave, x0 - 1.6, y0 + ph + wave)
            cr.close_path()
            pg = cairo.LinearGradient(x0, y0, x0 + pw, y0 + ph)
            pg.add_color_stop_rgba(0.0, *c_light, 0.96)
            pg.add_color_stop_rgba(1.0, *c_dark, 0.96)
            cr.set_source(pg)
            cr.fill()

        # Curved upper glass dome highlight
        cr.arc(cx, cy - r * 0.56, r * 0.92, 0.15 * math.pi, 0.85 * math.pi)
        gloss = cairo.LinearGradient(0, cy - r, 0, cy + 2.0)
        gloss.add_color_stop_rgba(0.0, 1.0, 1.0, 1.0, 0.72)
        gloss.add_color_stop_rgba(0.65, 1.0, 1.0, 1.0, 0.20)
        gloss.add_color_stop_rgba(1.0, 1.0, 1.0, 1.0, 0.0)
        cr.set_source(gloss)
        cr.fill()
        cr.restore()

        # Outer silver-blue glass rim
        cr.arc(cx, cy, r, 0, 2 * math.pi)
        cr.set_source_rgba(0.54, 0.76, 0.96, 0.88)
        cr.set_line_width(1.6)
        cr.stroke()

    da.set_draw_func(_draw)
    return da


def make_sys_genuine_badge() -> Gtk.DrawingArea:
    """100% original clean-room 96x34px metallic Aero7 Glass genuine seal plaque."""
    da = Gtk.DrawingArea()
    da.set_content_width(96)
    da.set_content_height(34)
    da.set_halign(Gtk.Align.END)
    da.set_valign(Gtk.Align.CENTER)

    def _draw(_a: Gtk.DrawingArea, cr: cairo.Context, w: int, h: int) -> None:
        rad = 3.0
        # Rounded rectangle path
        cr.new_sub_path()
        cr.arc(w - rad - 0.8, rad + 0.8, rad, -math.pi / 2, 0)
        cr.arc(w - rad - 0.8, h - rad - 0.8, rad, 0, math.pi / 2)
        cr.arc(rad + 0.8, h - rad - 0.8, rad, math.pi / 2, math.pi)
        cr.arc(rad + 0.8, rad + 0.8, rad, math.pi, 3 * math.pi / 2)
        cr.close_path()

        bg = cairo.LinearGradient(0, 0, w, h)
        bg.add_color_stop_rgb(0.0, 0.14, 0.44, 0.80)
        bg.add_color_stop_rgb(0.48, 0.08, 0.28, 0.60)
        bg.add_color_stop_rgb(1.0, 0.04, 0.16, 0.40)
        cr.set_source(bg)
        cr.fill_preserve()

        # Subtle metallic border
        cr.set_source_rgba(0.60, 0.82, 0.98, 0.90)
        cr.set_line_width(1.0)
        cr.stroke()

        # Upper glass reflection strip
        gloss = cairo.LinearGradient(0, 1, 0, h * 0.50)
        gloss.add_color_stop_rgba(0.0, 1.0, 1.0, 1.0, 0.40)
        gloss.add_color_stop_rgba(1.0, 1.0, 1.0, 1.0, 0.04)
        cr.rectangle(2, 1.5, w - 4, h * 0.46)
        cr.set_source(gloss)
        cr.fill()

        # Luminous cyan star seal on top-right
        sx, sy = w - 12.0, 10.5
        cr.save()
        cr.set_source_rgba(0.88, 0.98, 1.0, 0.96)
        for i in range(5):
            ang = i * (2 * math.pi / 5.0) - math.pi / 2.0
            ang2 = ang + math.pi / 5.0
            ox, oy = sx + math.cos(ang) * 5.0, sy + math.sin(ang) * 5.0
            ix, iy = sx + math.cos(ang2) * 2.1, sy + math.sin(ang2) * 2.1
            if i == 0:
                cr.move_to(ox, oy)
            else:
                cr.line_to(ox, oy)
            cr.line_to(ix, iy)
        cr.close_path()
        cr.fill()
        cr.restore()

        # Clean-room seal caption
        cr.select_font_face("Sans", cairo.FONT_SLANT_NORMAL, cairo.FONT_WEIGHT_BOLD)
        cr.set_font_size(9.4)
        cr.set_source_rgb(1.0, 1.0, 1.0)
        cr.move_to(7, 15.5)
        cr.show_text("Aero7 Glass")
        cr.select_font_face("Sans", cairo.FONT_SLANT_NORMAL, cairo.FONT_WEIGHT_NORMAL)
        cr.set_font_size(6.6)
        cr.set_source_rgba(0.82, 0.94, 1.0, 0.94)
        cr.move_to(7, 26.5)
        cr.show_text("VERIFIED · GENUINE")

    da.set_draw_func(_draw)
    return da


def make_net_connector(connected: bool, height: int = 38) -> Gtk.DrawingArea:
    """Authentic Win7 thin horizontal steel-blue connector line between Network Map nodes."""
    da = Gtk.DrawingArea()
    da.set_content_width(88)
    da.set_content_height(height)
    da.set_hexpand(True)
    da.set_valign(Gtk.Align.START)

    def _draw(_a: Gtk.DrawingArea, cr: cairo.Context, w: int, h: int) -> None:
        # Align cleanly with the vertical midpoint of the 36-40px node icon
        cy = min(20.0, h * 0.5)
        if connected:
            cr.set_source_rgba(0.55, 0.67, 0.78, 0.95)
            cr.set_line_width(1.6)
            cr.move_to(6, cy)
            cr.line_to(w - 6, cy)
            cr.stroke()
            # Delicate 1px ice highlight underneath for crisp Win7 render
            cr.set_source_rgba(0.84, 0.91, 0.97, 0.75)
            cr.set_line_width(1.0)
            cr.move_to(6, cy + 1.2)
            cr.line_to(w - 6, cy + 1.2)
            cr.stroke()
        else:
            cr.set_source_rgba(0.68, 0.73, 0.78, 0.90)
            cr.set_line_width(1.5)
            cr.move_to(6, cy)
            cr.line_to(w - 6, cy)
            cr.stroke()

            # Classic Win7 crisp red circular X badge at midpoint
            cx = w / 2.0
            cr.arc(cx, cy, 8.0, 0, 2 * math.pi)
            cr.set_source_rgb(0.84, 0.18, 0.16)
            cr.fill()
            cr.arc(cx, cy, 8.0, 0, 2 * math.pi)
            cr.set_source_rgb(0.62, 0.10, 0.08)
            cr.set_line_width(1.0)
            cr.stroke()
            cr.set_source_rgb(1.0, 1.0, 1.0)
            cr.set_line_width(1.8)
            cr.move_to(cx - 3.2, cy - 3.2)
            cr.line_to(cx + 3.2, cy + 3.2)
            cr.move_to(cx + 3.2, cy - 3.2)
            cr.line_to(cx - 3.2, cy + 3.2)
            cr.stroke()

    da.set_draw_func(_draw)
    return da


def make_analog_clock_widget(size: int = 88) -> Gtk.DrawingArea:
    """Authentic Windows 7 Control Panel porcelain-and-aqua analog clock face."""
    da = Gtk.DrawingArea()
    da.set_content_width(size)
    da.set_content_height(size)
    da.set_valign(Gtk.Align.CENTER)
    da.set_halign(Gtk.Align.CENTER)

    def _draw(_a: Gtk.DrawingArea, cr: cairo.Context, w: int, h: int) -> None:
        cx, cy = w / 2.0, h / 2.0
        radius = min(w, h) / 2.0 - 3.0

        # Outer aqua-silver rim
        rim = cairo.LinearGradient(0, 2, 0, h - 2)
        rim.add_color_stop_rgb(0.0, 0.76, 0.88, 0.98)
        rim.add_color_stop_rgb(0.5, 0.44, 0.64, 0.84)
        rim.add_color_stop_rgb(1.0, 0.68, 0.82, 0.94)
        cr.arc(cx, cy, radius, 0, 2 * math.pi)
        cr.set_source(rim)
        cr.fill()

        # Inner porcelain clock face
        face = cairo.RadialGradient(cx - 8, cy - 10, 4, cx, cy, radius - 4)
        face.add_color_stop_rgb(0.0, 1.0, 1.0, 1.0)
        face.add_color_stop_rgb(0.82, 0.94, 0.97, 1.0)
        face.add_color_stop_rgb(1.0, 0.82, 0.89, 0.96)
        cr.arc(cx, cy, radius - 4.0, 0, 2 * math.pi)
        cr.set_source(face)
        cr.fill()

        cr.arc(cx, cy, radius, 0, 2 * math.pi)
        cr.set_source_rgba(0.16, 0.36, 0.58, 0.78)
        cr.set_line_width(1.2)
        cr.stroke()

        # 12 hour markers
        for i in range(12):
            ang = i * (math.pi / 6.0) - math.pi / 2.0
            r_outer = radius - 7.0
            r_inner = radius - (13.0 if i % 3 == 0 else 10.0)
            cr.set_line_width(2.0 if i % 3 == 0 else 1.1)
            cr.set_source_rgb(0.16, 0.32, 0.50)
            cr.move_to(cx + math.cos(ang) * r_inner, cy + math.sin(ang) * r_inner)
            cr.line_to(cx + math.cos(ang) * r_outer, cy + math.sin(ang) * r_outer)
            cr.stroke()

        now = datetime.datetime.now()
        sec_ang = (now.second / 60.0) * 2 * math.pi - math.pi / 2.0
        min_ang = ((now.minute + now.second / 60.0) / 60.0) * 2 * math.pi - math.pi / 2.0
        hr_ang = (((now.hour % 12) + now.minute / 60.0) / 12.0) * 2 * math.pi - math.pi / 2.0

        # Hour hand
        cr.set_line_cap(cairo.LINE_CAP_ROUND)
        cr.set_source_rgb(0.10, 0.22, 0.38)
        cr.set_line_width(3.0)
        cr.move_to(cx, cy)
        cr.line_to(cx + math.cos(hr_ang) * (radius * 0.48), cy + math.sin(hr_ang) * (radius * 0.48))
        cr.stroke()

        # Minute hand
        cr.set_source_rgb(0.12, 0.30, 0.50)
        cr.set_line_width(2.1)
        cr.move_to(cx, cy)
        cr.line_to(cx + math.cos(min_ang) * (radius * 0.68), cy + math.sin(min_ang) * (radius * 0.68))
        cr.stroke()

        # Second hand (Aero cyan-blue)
        cr.set_source_rgb(0.10, 0.54, 0.88)
        cr.set_line_width(1.2)
        cr.move_to(cx - math.cos(sec_ang) * 7.0, cy - math.sin(sec_ang) * 7.0)
        cr.line_to(cx + math.cos(sec_ang) * (radius * 0.74), cy + math.sin(sec_ang) * (radius * 0.74))
        cr.stroke()

        # Center jewel pivot
        cr.arc(cx, cy, 3.0, 0, 2 * math.pi)
        cr.set_source_rgb(0.10, 0.44, 0.78)
        cr.fill()

    da.set_draw_func(_draw)
    return da


class PackageItem(GObject.Object):
    __gtype_name__ = "Aero7ControlPanelPackageItem"

    def __init__(
        self,
        name: str,
        version: str,
        size_bytes: int,
        size_str: str,
        install_ts: int,
        install_date: str,
        summary: str,
        source: str,
        publisher: str = "",
        pkg_id: str | None = None,
    ) -> None:
        super().__init__()
        self.name = name
        self.pkg_id = name if pkg_id is None else str(pkg_id)
        self.version = version
        self.size_bytes = size_bytes
        self.size_str = size_str
        self.install_ts = install_ts
        self.install_date = install_date
        self.summary = summary
        self.source = source
        self.publisher = publisher or source


_REGION_SHORT_DATE_PATTERNS = (
    "yyyy/M/d",
    "yyyy-MM-dd",
    "M/d/yyyy",
    "dd/MM/yyyy",
)


_REGION_LONG_DATE_PATTERNS = (
    "yyyy'年'M'月'd'日'",
    "yyyy'年'M'月'd'日' dddd",
    "dddd, MMMM d, yyyy",
)


_REGION_SHORT_TIME_PATTERNS = (
    "H:mm",
    "HH:mm",
    "h:mm tt",
)


_REGION_LONG_TIME_PATTERNS = (
    "H:mm:ss",
    "HH:mm:ss",
    "h:mm:ss tt",
)


_REGION_LOCATIONS = (
    ("CN", "China / 中国"),
    ("US", "United States / 美国"),
    ("TW", "Taiwan / 中国台湾"),
    ("JP", "Japan / 日本"),
    ("KR", "South Korea / 韩国"),
    ("GB", "United Kingdom / 英国"),
    ("DE", "Germany / 德国"),
    ("FR", "France / 法国"),
    ("CA", "Canada / 加拿大"),
    ("AU", "Australia / 澳大利亚"),
)


def format_region_preview(
    lang: str,
    now: datetime.datetime,
    *,
    short_date_pat: str = "yyyy/M/d",
    long_date_pat: str = "yyyy'年'M'月'd'日'",
    short_time_pat: str = "H:mm",
    long_time_pat: str = "H:mm:ss",
) -> dict[str, str]:
    """Render authentic Windows 7 Region & Language format preview samples."""
    if short_date_pat == "yyyy-MM-dd":
        sd = now.strftime("%Y-%m-%d")
    elif short_date_pat == "M/d/yyyy":
        sd = f"{now.month}/{now.day}/{now.year}"
    elif short_date_pat == "dd/MM/yyyy":
        sd = now.strftime("%d/%m/%Y")
    else:
        sd = f"{now.year}/{now.month}/{now.day}"

    if lang in ("zh-CN", "zh-TW"):
        wk = ("星期一", "星期二", "星期三", "星期四", "星期五", "星期六", "星期日")[now.weekday()]
        if "dddd" in long_date_pat:
            ld = f"{now.year}年{now.month}月{now.day}日 {wk}"
        elif "MMMM" in long_date_pat:
            ld = now.strftime("%A, %B %d, %Y")
        else:
            ld = f"{now.year}年{now.month}月{now.day}日"
    elif lang == "ja":
        wk = ("月", "火", "水", "木", "金", "土", "日")[now.weekday()]
        if "dddd" in long_date_pat:
            ld = f"{now.year}年{now.month}月{now.day}日 ({wk})"
        elif "MMMM" in long_date_pat:
            ld = now.strftime("%A, %B %d, %Y")
        else:
            ld = f"{now.year}年{now.month}月{now.day}日"
    elif lang == "ko":
        wk = ("월요일", "화요일", "수요일", "목요일", "금요일", "토요일", "일요일")[now.weekday()]
        if "MMMM" in long_date_pat:
            ld = now.strftime("%A, %B %d, %Y")
        elif "dddd" in long_date_pat:
            ld = f"{now.year}년 {now.month}월 {now.day}일 {wk}"
        else:
            ld = f"{now.year}년 {now.month}월 {now.day}일"
    else:
        if "年" in long_date_pat:
            ld = f"{now.year}年{now.month}月{now.day}日"
        else:
            ld = now.strftime("%A, %B %d, %Y")

    hr12 = now.hour % 12 or 12
    ampm = "AM" if now.hour < 12 else "PM"
    if short_time_pat == "HH:mm":
        st = now.strftime("%H:%M")
    elif short_time_pat == "h:mm tt":
        st = f"{hr12}:{now.minute:02d} {ampm}"
    else:
        st = f"{now.hour}:{now.minute:02d}"

    if long_time_pat == "HH:mm:ss":
        lt = now.strftime("%H:%M:%S")
    elif long_time_pat == "h:mm:ss tt":
        lt = f"{hr12}:{now.minute:02d}:{now.second:02d} {ampm}"
    else:
        lt = f"{now.hour}:{now.minute:02d}:{now.second:02d}"

    return {
        "short_date": sd,
        "long_date": ld,
        "short_time": st,
        "long_time": lt,
    }
