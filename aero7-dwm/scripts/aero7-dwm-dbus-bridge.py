#!/usr/bin/env python3
"""
Aero7 DWM Track B3 D-Bus Bridge Helper (`aero7-dwm-dbus-bridge.py`).

Pure Python 3.12+ stdlib + optional `gi.repository.Gio`/`GLib` daemon bridging:
  - PipeWire/WirePlumber audio control (`/usr/bin/wpctl`)
  - NetworkManager active connections & Wi-Fi control (`/usr/bin/nmcli`)
  - Power state & ACPI platform profiles (`/sys/class/power_supply/*`,
    `/sys/firmware/acpi/platform_profile`, `/usr/bin/upower`)
  - Aero7 system sound playback (`/usr/bin/canberra-gtk-play`)
  - Session D-Bus `org.kde.StatusNotifierWatcher` (`/StatusNotifierWatcher`)
  - Session D-Bus `org.freedesktop.Notifications` (`/org/freedesktop/Notifications`)
  - Session D-Bus MPRIS2 media player watcher & controller (`org.mpris.MediaPlayer2.*`)

Exchanges UTF-8 NDJSON messages over a Unix domain socket with the `aero7-dwm`
Rust compositor (`--socket <path>` or `AERO7_DWM_DBUS_SOCK`).

CRITICAL COEXISTENCE REDLINE:
  Always requests Session Bus ownership with `Gio.BusNameOwnerFlags.NONE`
  (NEVER `REPLACE` or `ALLOW_REPLACEMENT`), so GNOME 49 services are never
  displaced when testing `aero7-dwm` concurrently on a spare VT or nested window.
"""

from __future__ import annotations

import argparse
import array
import json
import logging
import math
import os
import re
import shutil
import signal
import socket
import subprocess
import sys
import threading
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Callable, Iterator, Sequence

# Optional PyGObject / GIO bindings (present on AlmaLinux 10.3; absent on Windows tests)
try:
    import gi  # type: ignore[import-not-found]

    gi.require_version("Gio", "2.0")
    gi.require_version("GLib", "2.0")
    from gi.repository import Gio, GLib  # type: ignore[import-not-found]

    HAS_GIO = True
except Exception:
    Gio = None  # type: ignore[assignment]
    GLib = None  # type: ignore[assignment]
    HAS_GIO = False


LOG = logging.getLogger("aero7-dwm-dbus-bridge")

# ---------------------------------------------------------------------------
# Constants & AlmaLinux 10.3 System Tool Paths
# ---------------------------------------------------------------------------

DEFAULT_WPCTL_BIN = "/usr/bin/wpctl"
DEFAULT_NMCLI_BIN = "/usr/bin/nmcli"
DEFAULT_UPOWER_BIN = "/usr/bin/upower"
DEFAULT_CANBERRA_BIN = "/usr/bin/canberra-gtk-play"

DEFAULT_POWER_SUPPLY_DIR = "/sys/class/power_supply"
DEFAULT_PLATFORM_PROFILE_PATH = "/sys/firmware/acpi/platform_profile"
DEFAULT_PLATFORM_PROFILE_CHOICES_PATH = "/sys/firmware/acpi/platform_profile_choices"

DEFAULT_POLL_INTERVAL_S = 2.5
DEFAULT_CONNECT_TIMEOUT_S = 15.0
MAX_NDJSON_LINE_BYTES = 262_144  # 256 KiB safety cap

VU_SAMPLE_RATE = 8000
VU_CHANNELS = 1
VU_CHUNK_MS = 80
VU_CHUNK_BYTES = (VU_SAMPLE_RATE * VU_CHANNELS * VU_CHUNK_MS // 1000) * 2  # 1280 bytes (~80ms s16le)
VU_MIN_EMIT_INTERVAL_S = 0.075  # ~12-13 Hz emission ceiling
VU_DELTA_THRESHOLD = 0.015

SNI_BUS_NAME = "org.kde.StatusNotifierWatcher"
SNI_OBJECT_PATH = "/StatusNotifierWatcher"
SNI_ITEM_IFACE = "org.kde.StatusNotifierItem"

NOTIF_BUS_NAME = "org.freedesktop.Notifications"
NOTIF_OBJECT_PATH = "/org/freedesktop/Notifications"

MPRIS_PREFIX = "org.mpris.MediaPlayer2."
MPRIS_OBJECT_PATH = "/org/mpris/MediaPlayer2"
MPRIS_ROOT_IFACE = "org.mpris.MediaPlayer2"
MPRIS_PLAYER_IFACE = "org.mpris.MediaPlayer2.Player"

# Watched GSettings schemas -> keys pushed live via `settings_changed` NDJSON events
# (eliminates 27 per-4s `gsettings` subprocess forks on the Rust compositor main thread).
GSETTINGS_WATCH_SPECS: tuple[tuple[str, tuple[tuple[str, str], ...]], ...] = (
    (
        "org.gnome.shell.extensions.aero7-glass",
        (
            ("theme-language", "theme-language"),
            ("glass-tint-color", "glass-tint-color"),
            ("glass-opacity", "glass-opacity"),
            ("enable-glass-transparency", "enable-glass-transparency"),
            ("streak-intensity", "streak-intensity"),
            ("enable-blur", "enable-blur"),
            ("taskbar-height", "taskbar-height"),
            ("taskbar-combine-mode", "taskbar-combine-mode"),
            ("taskbar-position", "taskbar-position"),
            ("taskbar-small-icons", "taskbar-small-icons"),
            ("taskbar-auto-hide", "taskbar-auto-hide"),
            ("taskbar-locked", "taskbar-locked"),
        ),
    ),
    (
        "org.gnome.desktop.background",
        (
            ("picture-uri", "picture-uri"),
            ("picture-options", "picture-options"),
        ),
    ),
    (
        "org.gnome.desktop.interface",
        (
            ("cursor-theme", "cursor-theme"),
            ("cursor-size", "cursor-size"),
            ("text-scaling-factor", "text-scaling-factor"),
        ),
    ),
    (
        "org.gnome.desktop.peripherals.mouse",
        (
            ("speed", "mouse-speed"),
            ("accel-profile", "mouse-accel-profile"),
            ("left-handed", "mouse-left-handed"),
            ("natural-scroll", "mouse-natural-scroll"),
        ),
    ),
    (
        "org.gnome.desktop.peripherals.touchpad",
        (("tap-to-click", "touchpad-tap-to-click"),),
    ),
    (
        "org.gnome.desktop.peripherals.keyboard",
        (
            ("delay", "kbd-delay"),
            ("repeat-interval", "kbd-repeat-interval"),
        ),
    ),
    (
        "org.gnome.desktop.input-sources",
        (("sources", "input-sources"),),
    ),
    (
        "org.gnome.desktop.session",
        (("idle-delay", "idle-delay"),),
    ),
)

ALLOWED_MPRIS_ACTIONS: frozenset[str] = frozenset(
    {"PlayPause", "Next", "Previous", "Play", "Pause", "Stop"}
)
VALID_POWER_PROFILES: frozenset[str] = frozenset(
    {"balanced", "performance", "power-saver"}
)

# Strictly enforced safe ownership flags (NEVER REPLACE / ALLOW_REPLACEMENT)
SAFE_BUS_NAME_OWNER_FLAGS = Gio.BusNameOwnerFlags.NONE if HAS_GIO else 0

SNI_WATCHER_XML = """\
<node>
  <interface name="org.kde.StatusNotifierWatcher">
    <method name="RegisterStatusNotifierItem">
      <arg name="service" type="s" direction="in"/>
    </method>
    <method name="RegisterStatusNotifierHost">
      <arg name="service" type="s" direction="in"/>
    </method>
    <property name="RegisteredStatusNotifierItems" type="as" access="read"/>
    <property name="IsStatusNotifierHostRegistered" type="b" access="read"/>
    <property name="ProtocolVersion" type="i" access="read"/>
    <signal name="StatusNotifierItemRegistered">
      <arg name="service" type="s"/>
    </signal>
    <signal name="StatusNotifierItemUnregistered">
      <arg name="service" type="s"/>
    </signal>
    <signal name="StatusNotifierHostRegistered"/>
    <signal name="StatusNotifierHostUnregistered"/>
  </interface>
</node>
"""

NOTIFICATIONS_XML = """\
<node>
  <interface name="org.freedesktop.Notifications">
    <method name="GetCapabilities">
      <arg name="capabilities" type="as" direction="out"/>
    </method>
    <method name="Notify">
      <arg name="app_name" type="s" direction="in"/>
      <arg name="replaces_id" type="u" direction="in"/>
      <arg name="app_icon" type="s" direction="in"/>
      <arg name="summary" type="s" direction="in"/>
      <arg name="body" type="s" direction="in"/>
      <arg name="actions" type="as" direction="in"/>
      <arg name="hints" type="a{sv}" direction="in"/>
      <arg name="expire_timeout" type="i" direction="in"/>
      <arg name="id" type="u" direction="out"/>
    </method>
    <method name="CloseNotification">
      <arg name="id" type="u" direction="in"/>
    </method>
    <method name="GetServerInformation">
      <arg name="name" type="s" direction="out"/>
      <arg name="vendor" type="s" direction="out"/>
      <arg name="version" type="s" direction="out"/>
      <arg name="spec_version" type="s" direction="out"/>
    </method>
    <signal name="NotificationClosed">
      <arg name="id" type="u"/>
      <arg name="reason" type="u"/>
    </signal>
    <signal name="ActionInvoked">
      <arg name="id" type="u"/>
      <arg name="action_key" type="s"/>
    </signal>
  </interface>
</node>
"""


# ---------------------------------------------------------------------------
# Pure-Python Parsers (Audio, Network, Power, MPRIS, Sounds, SNI ToolTip)
# ---------------------------------------------------------------------------

_WPCTL_VOL_RE = re.compile(r"Volume:\s*([0-9]+(?:\.[0-9]+)?)", re.IGNORECASE)
_WPCTL_MUTED_RE = re.compile(r"\[\s*MUTED\s*\]", re.IGNORECASE)
_WPCTL_KV_RE = re.compile(r'^\s*\*?\s*([A-Za-z0-9_.-]+)\s*=\s*"?([^"\r\n]*?)"?\s*$')
_SAFE_SOUND_EVENT_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]{0,95}$")


def parse_wpctl_volume(output: str) -> tuple[int, bool]:
    """
    Parse `wpctl get-volume @DEFAULT_AUDIO_SINK@` output.

    Examples:
      - `Volume: 0.65`          -> `(65, False)`
      - `Volume: 0.65 [MUTED]`  -> `(65, True)`
      - `Volume: 1.00`          -> `(100, False)`
    """
    text = output or ""
    muted = bool(_WPCTL_MUTED_RE.search(text))
    match = _WPCTL_VOL_RE.search(text)
    if not match:
        return 0, muted
    try:
        raw_vol = float(match.group(1))
    except ValueError:
        return 0, muted
    pct = max(0, min(100, int(round(raw_vol * 100.0))))
    return pct, muted


def parse_wpctl_inspect_sink_name(output: str, default: str = "Built-in Audio") -> str:
    """
    Extract human-readable sink description from `wpctl inspect @DEFAULT_AUDIO_SINK@`.

    Preference order: `node.description`, `node.nick`, `device.description`, `node.name`.
    """
    if not output:
        return default
    found: dict[str, str] = {}
    for line in output.splitlines():
        m = _WPCTL_KV_RE.match(line)
        if not m:
            continue
        key, val = m.group(1), m.group(2).strip()
        if key in ("node.description", "node.nick", "device.description", "node.name") and val:
            found.setdefault(key, val)
    for key in ("node.description", "node.nick", "device.description", "node.name"):
        if key in found:
            return found[key]
    return default


def compute_pcm16_peak(raw_bytes: bytes) -> float:
    """
    Compute normalized RMS audio level in [0.0, 1.0] from mono signed 16-bit
    little-endian PCM bytes (`s16le`). Pure Python stdlib (`array` + `math`).
    """
    usable = len(raw_bytes) & ~1
    if usable <= 0:
        return 0.0
    samples = array.array("h")
    samples.frombytes(raw_bytes[:usable])
    if sys.byteorder != "little":
        samples.byteswap()
    count = len(samples)
    if count == 0:
        return 0.0
    sum_sq = sum(s * s for s in samples)
    rms = math.sqrt(sum_sq / count) / 32768.0
    if rms <= 0.0:
        return 0.0
    if rms >= 1.0:
        return 1.0
    return rms


def build_vu_capture_commands(
    *,
    pw_cat_bin: str | None = None,
    parec_bin: str | None = None,
) -> list[list[str]]:
    """
    Return prioritized PipeWire / PulseAudio sink-monitor PCM capture commands
    discovered via `shutil.which` (or explicit overrides for testing).
    """
    cmds: list[list[str]] = []
    resolved_pw = pw_cat_bin if pw_cat_bin is not None else shutil.which("pw-cat")
    if resolved_pw:
        cmds.append(
            [
                resolved_pw,
                "--record",
                "--target",
                "@DEFAULT_AUDIO_SINK@",
                "--format",
                "s16",
                "--rate",
                str(VU_SAMPLE_RATE),
                "--channels",
                str(VU_CHANNELS),
                "-",
            ]
        )
    resolved_parec = parec_bin if parec_bin is not None else shutil.which("parec")
    if resolved_parec:
        cmds.append(
            [
                resolved_parec,
                "--format=s16le",
                f"--rate={VU_SAMPLE_RATE}",
                f"--channels={VU_CHANNELS}",
                "-d",
                "@DEFAULT_SINK@.monitor",
            ]
        )
    return cmds


def _split_nmcli_terse_line(line: str) -> list[str]:
    """
    Split a single `nmcli -t` line on unescaped `:` while unescaping `\\:` and `\\\\`.
    """
    fields: list[str] = []
    buf: list[str] = []
    i = 0
    n = len(line)
    while i < n:
        ch = line[i]
        if ch == "\\" and i + 1 < n and line[i + 1] in (":", "\\"):
            buf.append(line[i + 1])
            i += 2
            continue
        if ch == ":":
            fields.append("".join(buf))
            buf = []
            i += 1
            continue
        buf.append(ch)
        i += 1
    fields.append("".join(buf))
    return fields


def _classify_nm_type(raw_type: str) -> tuple[str, int]:
    """
    Map NetworkManager connection type string to `(canonical_type, priority)`.
    Lower priority number wins when multiple connections are active.
    """
    t = raw_type.strip().lower()
    if t in ("loopback", "lo"):
        return "loopback", 999
    if t in ("802-3-ethernet", "ethernet"):
        return "ethernet", 10
    if t in ("802-11-wireless", "wifi", "wi-fi"):
        return "wifi", 20
    if t in ("gsm", "cdma", "cellular"):
        return "cellular", 30
    if t in ("bridge", "bond", "vlan"):
        return "ethernet", 40
    if t in ("vpn", "wireguard", "tun", "tap"):
        return "vpn", 50
    if t == "bluetooth":
        return "bluetooth", 60
    return (t or "other"), 80


def parse_nmcli_active(output: str) -> dict[str, Any]:
    """
    Parse `nmcli -t -f NAME,TYPE,DEVICE,STATE connection show --active`.

    Ignores `loopback` (`lo`) entries and selects the highest-priority active
    connection (ethernet > wifi > cellular > bridge > vpn).
    """
    candidates: list[tuple[int, int, str, str, str]] = []
    for raw_line in (output or "").splitlines():
        line = raw_line.strip()
        if not line:
            continue
        parts = _split_nmcli_terse_line(line)
        if len(parts) < 3:
            continue
        name = parts[0].strip()
        raw_type = parts[1].strip()
        device = parts[2].strip()
        state = parts[3].strip().lower() if len(parts) >= 4 else "activated"

        if device == "lo" or name == "lo":
            continue
        conn_type, prio = _classify_nm_type(raw_type)
        if conn_type == "loopback":
            continue
        if state and state not in ("activated", "activating"):
            continue
        state_rank = 0 if state == "activated" else 1
        display_name = name or device
        candidates.append((state_rank, prio, conn_type, display_name, device))

    if not candidates:
        return {
            "connected": False,
            "conn_type": "none",
            "active_name": "",
            "device": "",
        }

    candidates.sort(key=lambda item: (item[0], item[1]))
    _, _, conn_type, active_name, device = candidates[0]
    return {
        "connected": True,
        "conn_type": conn_type,
        "active_name": active_name,
        "device": device,
    }


def parse_nmcli_wifi(output: str) -> list[dict[str, Any]]:
    """
    Parse `nmcli -t -f IN-USE,SSID,SIGNAL,SECURITY device wifi list`.

    Skips hidden (empty) SSIDs, deduplicates multi-BSSID APs by SSID (keeping
    `in_use=True` and highest signal), and sorts active/strongest first.
    """
    by_ssid: dict[str, dict[str, Any]] = {}
    for raw_line in (output or "").splitlines():
        if not raw_line.strip():
            continue
        parts = _split_nmcli_terse_line(raw_line)
        if len(parts) < 3:
            continue
        in_use = parts[0].strip() == "*"
        ssid = parts[1].strip()
        if not ssid:
            continue
        try:
            sig = max(0, min(100, int(parts[2].strip())))
        except ValueError:
            sig = 0
        sec_raw = parts[3].strip() if len(parts) >= 4 else ""
        secured = bool(sec_raw and sec_raw != "--" and sec_raw.lower() != "none")

        prev = by_ssid.get(ssid)
        if prev is None:
            by_ssid[ssid] = {
                "ssid": ssid,
                "signal": sig,
                "in_use": in_use,
                "secured": secured,
            }
        else:
            prev["in_use"] = bool(prev["in_use"] or in_use)
            if sig > prev["signal"]:
                prev["signal"] = sig
            prev["secured"] = bool(prev["secured"] or secured)

    return sorted(
        by_ssid.values(),
        key=lambda item: (not item["in_use"], -int(item["signal"]), str(item["ssid"]).lower()),
    )


def normalize_power_profile(raw: str, default: str = "balanced") -> str:
    """Normalize kernel ACPI or user power profile names to Win7 canonical names."""
    val = (raw or "").strip().lower()
    if val in ("power-saver", "powersaver", "power_saver", "low-power", "low_power", "quiet", "cool"):
        return "power-saver"
    if val in ("performance", "high-performance", "balanced-performance"):
        return "performance"
    if val == "balanced":
        return "balanced"
    return default if default in VALID_POWER_PROFILES else "balanced"


def map_profile_to_acpi(profile: str, choices: Sequence[str] | None = None) -> str:
    """Map canonical profile (`balanced`/`performance`/`power-saver`) to ACPI sysfs string."""
    canon = normalize_power_profile(profile)
    avail = {c.strip().lower() for c in (choices or ()) if c.strip()}
    if canon == "power-saver":
        for candidate in ("low-power", "quiet", "power-saver", "cool"):
            if not avail or candidate in avail:
                return candidate
        return "low-power"
    if canon == "performance":
        for candidate in ("performance", "balanced-performance"):
            if not avail or candidate in avail:
                return candidate
        return "performance"
    return "balanced"


def _read_text_quiet(path: Path) -> str | None:
    try:
        return path.read_text(encoding="utf-8", errors="replace").strip()
    except OSError:
        return None


def parse_upower_info(output: str) -> dict[str, Any]:
    """
    Parse `upower -i /org/freedesktop/UPower/devices/DisplayDevice` output.
    Returns partial dict with `has_battery`, `on_ac`, `battery_pct`, `charging`.
    """
    present = False
    state = ""
    pct: int | None = None
    online: bool | None = None
    on_battery: bool | None = None

    for raw_line in (output or "").splitlines():
        if ":" not in raw_line:
            continue
        key, val = raw_line.split(":", 1)
        k = key.strip().lower()
        v = val.strip().lower()
        if k == "present":
            present = v in ("yes", "true", "1")
        elif k == "state":
            state = v
        elif k == "percentage":
            num = v.rstrip("%").strip()
            try:
                pct = max(0, min(100, int(round(float(num)))))
            except ValueError:
                pass
        elif k == "online":
            online = v in ("yes", "true", "1")
        elif k == "on-battery":
            on_battery = v in ("yes", "true", "1")

    if not present:
        return {
            "has_battery": False,
            "on_ac": True if on_battery is None else (not on_battery),
            "battery_pct": 100,
            "charging": False,
        }

    charging = state in ("charging", "pending-charge")
    if online is not None:
        on_ac = online
    elif on_battery is not None:
        on_ac = not on_battery
    else:
        on_ac = state in ("charging", "fully-charged", "pending-charge")

    return {
        "has_battery": True,
        "on_ac": on_ac,
        "battery_pct": 100 if pct is None else pct,
        "charging": charging,
    }


def read_power_state(
    power_supply_dir: str | Path = DEFAULT_POWER_SUPPLY_DIR,
    platform_profile_path: str | Path = DEFAULT_PLATFORM_PROFILE_PATH,
    upower_output: str | None = None,
    fallback_profile: str = "balanced",
) -> dict[str, Any]:
    """
    Determine system power state from `/sys/class/power_supply/*`, optional
    `/sys/firmware/acpi/platform_profile`, and optional `upower` output.

    Does NOT depend on `powerprofilesctl`.
    Returns:
      `{"has_battery": bool, "on_ac": bool, "battery_pct": int, "charging": bool, "profile": str}`
    """
    ps_root = Path(power_supply_dir)
    batteries: list[tuple[int, str]] = []
    mains_online: list[bool] = []

    if ps_root.is_dir():
        try:
            entries = sorted(ps_root.iterdir(), key=lambda p: p.name)
        except OSError:
            entries = []
        for entry in entries:
            if not entry.is_dir():
                continue
            scope = (_read_text_quiet(entry / "scope") or "").lower()
            if scope == "device":
                # Skip peripheral batteries (wireless mice/keyboards/headsets)
                continue
            ps_type = (_read_text_quiet(entry / "type") or "").lower()
            if ps_type == "battery":
                present = _read_text_quiet(entry / "present")
                if present == "0":
                    continue
                cap: int | None = None
                cap_txt = _read_text_quiet(entry / "capacity")
                if cap_txt is not None:
                    try:
                        cap = max(0, min(100, int(round(float(cap_txt)))))
                    except ValueError:
                        cap = None
                if cap is None:
                    for now_name, full_name in (
                        ("energy_now", "energy_full"),
                        ("charge_now", "charge_full"),
                    ):
                        now_s = _read_text_quiet(entry / now_name)
                        full_s = _read_text_quiet(entry / full_name)
                        if now_s and full_s:
                            try:
                                now_v = float(now_s)
                                full_v = float(full_s)
                                if full_v > 0:
                                    cap = max(0, min(100, int(round((now_v / full_v) * 100.0))))
                                    break
                            except ValueError:
                                pass
                status = (_read_text_quiet(entry / "status") or "unknown").lower()
                batteries.append((100 if cap is None else cap, status))
            elif ps_type in ("mains", "usb", "usb_pd"):
                online_txt = _read_text_quiet(entry / "online")
                if online_txt is not None:
                    mains_online.append(online_txt == "1")

    if batteries:
        has_battery = True
        battery_pct = max(0, min(100, int(round(sum(b[0] for b in batteries) / len(batteries)))))
        charging = any(b[1] == "charging" for b in batteries)
        if mains_online:
            on_ac = any(mains_online)
        else:
            on_ac = any(b[1] in ("charging", "full", "not charging") for b in batteries)
    elif upower_output:
        parsed = parse_upower_info(upower_output)
        has_battery = bool(parsed["has_battery"])
        on_ac = bool(parsed["on_ac"])
        battery_pct = int(parsed["battery_pct"])
        charging = bool(parsed["charging"])
    else:
        has_battery = False
        on_ac = any(mains_online) if mains_online else True
        battery_pct = 100
        charging = False

    acpi_raw = _read_text_quiet(Path(platform_profile_path))
    profile = normalize_power_profile(acpi_raw or "", default=fallback_profile)

    return {
        "has_battery": has_battery,
        "on_ac": on_ac,
        "battery_pct": battery_pct,
        "charging": charging,
        "profile": profile,
    }


def extract_sni_tooltip(raw_tooltip: Any) -> str:
    """
    Extract plain tooltip text from SNI `ToolTip` `(sa(iiay)ss)` struct or string.
    """
    if raw_tooltip is None:
        return ""
    if isinstance(raw_tooltip, str):
        return raw_tooltip.strip()
    if isinstance(raw_tooltip, (tuple, list)) and len(raw_tooltip) >= 4:
        title = str(raw_tooltip[2] or "").strip()
        desc = str(raw_tooltip[3] or "").strip()
        if title and desc:
            return title if desc == title else f"{title}: {desc}"
        return title or desc
    return ""


def parse_mpris_state(players: Sequence[dict[str, Any]]) -> dict[str, Any]:
    """
    Select the best active MPRIS2 player (`Playing` > `Paused` > `Stopped`)
    and format the bridge `mpris` wire event.
    """
    valid: list[dict[str, Any]] = []
    for p in players:
        bus_name = str(p.get("bus_name") or "").strip()
        if not bus_name:
            continue
        status = str(p.get("status") or "Stopped").strip() or "Stopped"
        title = str(p.get("title") or "").strip()
        raw_artist = p.get("artist")
        if isinstance(raw_artist, (list, tuple)):
            artist = ", ".join(str(a).strip() for a in raw_artist if str(a).strip())
        else:
            artist = str(raw_artist or "").strip()
        desktop_entry = str(p.get("desktop_entry") or "").strip()
        valid.append(
            {
                "bus_name": bus_name,
                "status": status,
                "title": title,
                "artist": artist,
                "desktop_entry": desktop_entry,
            }
        )

    if not valid:
        return {
            "type": "mpris",
            "active": False,
            "bus_name": "",
            "status": "Stopped",
            "title": "",
            "artist": "",
        }

    def _rank(item: dict[str, Any]) -> tuple[int, int, str]:
        st = item["status"].lower()
        st_rank = 0 if st == "playing" else (1 if st == "paused" else 2)
        has_title = 0 if item["title"] else 1
        return (st_rank, has_title, item["bus_name"].lower())

    valid.sort(key=_rank)
    best = valid[0]
    ev: dict[str, Any] = {
        "type": "mpris",
        "active": True,
        "bus_name": best["bus_name"],
        "status": best["status"],
        "title": best["title"],
        "artist": best["artist"],
    }
    if best["desktop_entry"]:
        ev["desktop_entry"] = best["desktop_entry"]
    return ev


def format_settings_event(values: dict[str, Any]) -> dict[str, Any]:
    """Normalize a flat GSettings value dictionary into a `settings_changed` wire event."""
    clean: dict[str, Any] = {}
    for k, v in values.items():
        if v is None:
            continue
        if isinstance(v, (bool, int, float, str)):
            clean[str(k)] = v
        elif isinstance(v, (list, tuple)):
            # Handle `org.gnome.desktop.input-sources sources` -> [('xkb', 'us+intl'), ...]
            for entry in v:
                if isinstance(entry, (list, tuple)) and len(entry) >= 2 and str(entry[0]) == "xkb":
                    spec = str(entry[1] or "").strip()
                    if spec:
                        clean[str(k)] = f"[('xkb', '{spec}')]"
                        break
    return {"type": "settings_changed", "values": clean}


def sanitize_sound_event(event: str) -> str:
    """Validate a sound event name (no path traversal; strips optional `.wav`)."""
    cleaned = (event or "").strip()
    if cleaned.lower().endswith(".wav"):
        cleaned = cleaned[:-4]
    if not cleaned or not _SAFE_SOUND_EVENT_RE.match(cleaned) or ".." in cleaned:
        return ""
    return cleaned


def default_sound_search_dirs() -> list[Path]:
    """Default Aero7-Sounds stereo WAV search directories on AlmaLinux 10.3."""
    home = Path.home()
    return [
        home / ".local" / "share" / "sounds" / "Aero7-Sounds" / "stereo",
        Path("/usr/share/sounds/Aero7-Sounds/stereo"),
    ]


def resolve_sound_file(
    event: str,
    search_dirs: Sequence[Path] | None = None,
) -> Path | None:
    """Resolve `~/.local/share/sounds/Aero7-Sounds/stereo/<event>.wav` if it exists."""
    safe = sanitize_sound_event(event)
    if not safe:
        return None
    dirs = list(search_dirs) if search_dirs is not None else default_sound_search_dirs()
    for directory in dirs:
        candidate = directory / f"{safe}.wav"
        if candidate.is_file():
            return candidate
    return None


def build_canberra_command(
    event: str,
    search_dirs: Sequence[Path] | None = None,
    canberra_bin: str = DEFAULT_CANBERRA_BIN,
) -> list[str] | None:
    """
    Build `/usr/bin/canberra-gtk-play` argv for a sound event.
    Prefers `-f <wav>` from `Aero7-Sounds/stereo/<name>.wav`, falling back to `-i <event>`.
    """
    safe = sanitize_sound_event(event)
    if not safe:
        return None
    wav_path = resolve_sound_file(safe, search_dirs=search_dirs)
    if wav_path is not None:
        return [canberra_bin, "-f", str(wav_path)]
    return [canberra_bin, "-i", safe]


# ---------------------------------------------------------------------------
# Pure-Python State Stores: NotificationStore & SniRegistry
# ---------------------------------------------------------------------------


class NotificationStore:
    """
    Pure-Python `org.freedesktop.Notifications` state store with immediate
    forwarding callback and bounded memory footprint.
    """

    DEFAULT_TIMEOUT_MS: int = 6000
    SERVER_INFO: tuple[str, str, str, str] = (
        "Aero7 DWM",
        "Aero7 Glass Suite",
        "0.5.0",
        "1.2",
    )
    CAPABILITIES: tuple[str, ...] = (
        "body",
        "body-markup",
        "actions",
        "icon-static",
        "persistence",
    )

    def __init__(
        self,
        *,
        on_notify: Callable[[dict[str, Any]], None] | None = None,
        on_closed: Callable[[int, int], None] | None = None,
        max_entries: int = 200,
    ) -> None:
        self._lock = threading.RLock()
        self._next_id = 1
        self._items: dict[int, dict[str, Any]] = {}
        self._on_notify = on_notify
        self._on_closed = on_closed
        self._max_entries = max(1, int(max_entries))

    def set_callbacks(
        self,
        *,
        on_notify: Callable[[dict[str, Any]], None] | None = None,
        on_closed: Callable[[int, int], None] | None = None,
    ) -> None:
        with self._lock:
            if on_notify is not None:
                self._on_notify = on_notify
            if on_closed is not None:
                self._on_closed = on_closed

    def get_capabilities(self) -> list[str]:
        return list(self.CAPABILITIES)

    def get_server_information(self) -> tuple[str, str, str, str]:
        return self.SERVER_INFO

    def notify(
        self,
        app_name: str,
        replaces_id: int = 0,
        app_icon: str = "",
        summary: str = "",
        body: str = "",
        actions: Sequence[str] | None = None,
        hints: dict[str, Any] | None = None,
        expire_timeout: int = -1,
    ) -> tuple[int, dict[str, Any]]:
        try:
            rep = int(replaces_id)
        except (TypeError, ValueError):
            rep = 0
        try:
            raw_timeout = int(expire_timeout)
        except (TypeError, ValueError):
            raw_timeout = -1

        if raw_timeout < 0:
            timeout_ms = self.DEFAULT_TIMEOUT_MS
        elif raw_timeout == 0:
            timeout_ms = 0
        else:
            timeout_ms = raw_timeout

        with self._lock:
            if rep > 0 and rep in self._items:
                nid = rep
                # Refresh recency order
                del self._items[nid]
            else:
                nid = self._next_id
                self._next_id = 1 if self._next_id >= 0xFFFFFFFF else self._next_id + 1

            wire_event: dict[str, Any] = {
                "type": "notification",
                "id": nid,
                "app_name": str(app_name or ""),
                "summary": str(summary or ""),
                "body": str(body or ""),
                "timeout_ms": timeout_ms,
            }
            self._items[nid] = {
                **wire_event,
                "app_icon": str(app_icon or ""),
                "actions": list(actions) if actions else [],
                "hints": dict(hints) if hints else {},
            }
            while len(self._items) > self._max_entries:
                oldest_key = next(iter(self._items))
                del self._items[oldest_key]
            notify_cb = self._on_notify

        if notify_cb is not None:
            notify_cb(dict(wire_event))
        return nid, wire_event

    def close(self, notification_id: int, reason: int = 3) -> bool:
        try:
            nid = int(notification_id)
            rsn = int(reason)
        except (TypeError, ValueError):
            return False

        with self._lock:
            existed = nid in self._items
            if existed:
                del self._items[nid]
            closed_cb = self._on_closed

        if existed and closed_cb is not None:
            closed_cb(nid, rsn)
        return existed

    def get(self, notification_id: int) -> dict[str, Any] | None:
        with self._lock:
            item = self._items.get(int(notification_id))
            return dict(item) if item is not None else None

    def list_active(self) -> list[dict[str, Any]]:
        with self._lock:
            return [dict(v) for v in self._items.values()]


@dataclass
class SniItem:
    """In-memory representation of a registered StatusNotifierItem."""

    id: str
    service: str
    path: str
    owner: str = ""
    title: str = ""
    icon_name: str = ""
    tooltip: str = ""
    menu: str = ""
    item_is_menu: bool = False

    def to_wire_dict(self) -> dict[str, str]:
        return {
            "id": self.id,
            "service": self.service,
            "path": self.path,
            "title": self.title,
            "icon_name": self.icon_name,
            "tooltip": self.tooltip,
        }


class SniRegistry:
    """
    Pure-Python `org.kde.StatusNotifierWatcher` item & host registry.

    Handles both SNI registration conventions:
      - Bus name format (`org.kde.StatusNotifierItem-1234-1` -> path `/StatusNotifierItem`)
      - Object path format (`/org/ayatana/NotificationItem/app` + caller `sender=":1.42"`)
    """

    PROTOCOL_VERSION: int = 0
    BUILTIN_HOST: str = "org.aero7.dwm.StatusNotifierHost"

    def __init__(self, *, register_builtin_host: bool = True) -> None:
        self._lock = threading.RLock()
        self._items: dict[str, SniItem] = {}
        self._hosts: set[str] = {self.BUILTIN_HOST} if register_builtin_host else set()

    @property
    def registered_items(self) -> list[str]:
        with self._lock:
            return list(self._items.keys())

    @property
    def is_host_registered(self) -> bool:
        with self._lock:
            return bool(self._hosts)

    @property
    def registered_hosts(self) -> list[str]:
        with self._lock:
            return sorted(self._hosts)

    def register_host(self, host: str) -> bool:
        cleaned = (host or "").strip()
        if not cleaned:
            return False
        with self._lock:
            is_new = cleaned not in self._hosts
            self._hosts.add(cleaned)
            return is_new

    def register_item(self, service_arg: str, sender: str = "") -> tuple[str, bool]:
        raw = (service_arg or "").strip()
        snd = (sender or "").strip()

        if raw.startswith("/"):
            bus_name = snd
            path = raw
        elif "/" in raw:
            bus_name, rest = raw.split("/", 1)
            bus_name = bus_name.strip() or snd
            path = "/" + rest.lstrip("/")
        else:
            bus_name = raw or snd
            path = "/StatusNotifierItem"

        if not bus_name:
            raise ValueError("SNI registration requires a non-empty service or sender")

        if len(path) > 1:
            path = path.rstrip("/")
        if not path.startswith("/"):
            path = "/" + path

        item_id = f"{bus_name}{path}"
        fallback_title = path.rsplit("/", 1)[-1]
        if fallback_title in ("", "StatusNotifierItem"):
            fallback_title = bus_name

        with self._lock:
            existing = self._items.get(item_id)
            if existing is not None:
                if snd:
                    existing.owner = snd
                return item_id, False
            self._items[item_id] = SniItem(
                id=item_id,
                service=bus_name,
                path=path,
                owner=snd or bus_name,
                title=fallback_title,
            )
            return item_id, True

    def update_item_metadata(
        self,
        item_id: str,
        *,
        title: str | None = None,
        icon_name: str | None = None,
        tooltip: Any = None,
        menu: str | None = None,
        item_is_menu: bool | None = None,
    ) -> bool:
        with self._lock:
            item = self._items.get(item_id)
            if item is None:
                return False
            if title is not None and title.strip():
                item.title = title.strip()
            if icon_name is not None:
                item.icon_name = icon_name.strip()
            if tooltip is not None:
                item.tooltip = extract_sni_tooltip(tooltip)
            if menu is not None:
                item.menu = menu.strip()
            if item_is_menu is not None:
                item.item_is_menu = bool(item_is_menu)
            return True

    def get_item(self, item_id: str) -> SniItem | None:
        with self._lock:
            item = self._items.get(item_id)
            if item is None:
                return None
            return SniItem(**item.__dict__)

    def find_items_by_sender(self, sender: str, object_path: str | None = None) -> list[SniItem]:
        snd = (sender or "").strip()
        if not snd:
            return []
        with self._lock:
            matches = [
                SniItem(**item.__dict__)
                for item in self._items.values()
                if (item.owner == snd or item.service == snd)
                and (object_path is None or item.path == object_path)
            ]
            return matches

    def unregister_item(self, item_id: str) -> bool:
        with self._lock:
            return self._items.pop(item_id, None) is not None

    def prune_owner(self, bus_name: str) -> list[str]:
        """Remove all SNI items owned by a vanished D-Bus name."""
        target = (bus_name or "").strip()
        if not target:
            return []
        with self._lock:
            to_remove = [
                iid
                for iid, item in self._items.items()
                if item.service == target or item.owner == target
            ]
            for iid in to_remove:
                del self._items[iid]
            if target != self.BUILTIN_HOST:
                self._hosts.discard(target)
            return to_remove

    def resolve_target(
        self,
        *,
        service: str = "",
        path: str = "",
        item_id: str = "",
    ) -> tuple[str, str] | None:
        """Resolve `(service, path)` for an `sni_activate` command."""
        with self._lock:
            if item_id and item_id in self._items:
                item = self._items[item_id]
                return item.service, item.path
            svc = (service or "").strip()
            pth = (path or "").strip()
            if svc:
                candidate_id = f"{svc}{pth or '/StatusNotifierItem'}"
                if candidate_id in self._items:
                    item = self._items[candidate_id]
                    return item.service, item.path
                for item in self._items.values():
                    if item.service == svc and (not pth or item.path == pth):
                        return item.service, item.path
                return svc, (pth or "/StatusNotifierItem")
            return None

    def to_wire_event(self) -> dict[str, Any]:
        with self._lock:
            return {
                "type": "sni_items",
                "items": [item.to_wire_dict() for item in self._items.values()],
            }


# ---------------------------------------------------------------------------
# Protocol Dispatcher & NDJSON Transport
# ---------------------------------------------------------------------------


def encode_ndjson(payload: dict[str, Any]) -> bytes:
    """Serialize a JSON object to a compact UTF-8 NDJSON line terminated by `\\n`."""
    return (json.dumps(payload, ensure_ascii=False, separators=(",", ":")) + "\n").encode("utf-8")


class BridgeProtocolDispatcher:
    """
    Pure-Python NDJSON command dispatcher & state emitter connecting the
    compositor socket transport to system/D-Bus backends.
    """

    def __init__(
        self,
        *,
        get_audio: Callable[[], dict[str, Any]] | None = None,
        set_volume: Callable[[int], None] | None = None,
        toggle_mute: Callable[[], None] | None = None,
        get_network: Callable[[], dict[str, Any]] | None = None,
        wifi_connect: Callable[[str, str | None], bool] | None = None,
        wifi_disconnect: Callable[[str], bool] | None = None,
        get_power: Callable[[], dict[str, Any]] | None = None,
        set_power_profile: Callable[[str], str] | None = None,
        sni_registry: SniRegistry | None = None,
        sni_activate: Callable[[str, str, int, int], bool] | None = None,
        get_mpris: Callable[[], dict[str, Any]] | None = None,
        mpris_action: Callable[[str, str], bool] | None = None,
        play_sound: Callable[[str], bool] | None = None,
        set_vu_monitoring: Callable[[bool], None] | None = None,
        get_settings: Callable[[], dict[str, Any] | None] | None = None,
        notifications: NotificationStore | None = None,
        on_emit: Callable[[dict[str, Any]], None] | None = None,
        on_quit: Callable[[], None] | None = None,
    ) -> None:
        self._get_audio = get_audio or self._default_audio
        self._set_volume = set_volume or (lambda _pct: None)
        self._toggle_mute = toggle_mute or (lambda: None)
        self._get_network = get_network or self._default_network
        self._wifi_connect = wifi_connect or (lambda _ssid, _pw: False)
        self._wifi_disconnect = wifi_disconnect or (lambda _dev: False)
        self._get_power = get_power or self._default_power
        self._set_power_profile = set_power_profile or (lambda prof: normalize_power_profile(prof))
        self.sni_registry = sni_registry or SniRegistry()
        self._sni_activate = sni_activate or (lambda _s, _p, _x, _y: False)
        self._get_mpris = get_mpris or self._default_mpris
        self._mpris_action = mpris_action or (lambda _bus, _act: False)
        self._play_sound = play_sound or (lambda _ev: False)
        self._set_vu_monitoring = set_vu_monitoring or (lambda _enabled: None)
        self._get_settings = get_settings
        self.notifications = notifications or NotificationStore()
        self._on_emit = on_emit
        self._on_quit = on_quit

        self._emit_lock = threading.Lock()
        self._last_sent: dict[str, str] = {}
        self.quit_requested = False

    @staticmethod
    def _default_audio() -> dict[str, Any]:
        return {"type": "audio", "volume_pct": 0, "muted": False, "sink_name": "Built-in Audio"}

    @staticmethod
    def _default_network() -> dict[str, Any]:
        return {"type": "network", "connected": False, "conn_type": "none", "active_name": "", "wifi": []}

    @staticmethod
    def _default_power() -> dict[str, Any]:
        return {
            "type": "power",
            "has_battery": False,
            "on_ac": True,
            "battery_pct": 100,
            "charging": False,
            "profile": "balanced",
        }

    @staticmethod
    def _default_mpris() -> dict[str, Any]:
        return {
            "type": "mpris",
            "active": False,
            "bus_name": "",
            "status": "Stopped",
            "title": "",
            "artist": "",
        }

    def set_emitter(self, on_emit: Callable[[dict[str, Any]], None] | None) -> None:
        with self._emit_lock:
            self._on_emit = on_emit

    def emit_event(self, payload: dict[str, Any], *, force: bool = True) -> bool:
        """
        Emit an event dict via `on_emit`. When `force=False`, suppresses
        duplicate payloads matching the last emitted event of the same `type`.
        """
        ev_type = str(payload.get("type") or payload.get("event") or "")
        serialized = json.dumps(payload, ensure_ascii=False, separators=(",", ":"), sort_keys=True)
        with self._emit_lock:
            if not force and ev_type and self._last_sent.get(ev_type) == serialized:
                return False
            if ev_type and ev_type not in ("notification", "audio_peak"):
                self._last_sent[ev_type] = serialized
            emitter = self._on_emit

        if emitter is not None:
            emitter(payload)
        return True

    def _safe_fetch(self, fn: Callable[[], dict[str, Any]], fallback: dict[str, Any]) -> dict[str, Any]:
        try:
            res = fn()
            if isinstance(res, dict):
                return res
        except Exception as exc:
            LOG.warning("State fetch failed (%s): %s", fallback.get("type"), exc)
        return dict(fallback)

    def emit_snapshot(self, *, force: bool = True) -> list[dict[str, Any]]:
        """Poll and emit all periodic state domains (`audio`, `network`, `power`, `sni_items`, `mpris`)."""
        emitted: list[dict[str, Any]] = []
        fetchers = (
            (self._get_audio, self._default_audio()),
            (self._get_network, self._default_network()),
            (self._get_power, self._default_power()),
            (self.sni_registry.to_wire_event, {"type": "sni_items", "items": []}),
            (self._get_mpris, self._default_mpris()),
        )
        for fn, fallback in fetchers:
            ev = self._safe_fetch(fn, fallback)
            if self.emit_event(ev, force=force):
                emitted.append(ev)
        if self._get_settings is not None:
            try:
                sev = self._get_settings()
                if isinstance(sev, dict) and sev.get("values"):
                    if self.emit_event(sev, force=force):
                        emitted.append(sev)
            except Exception as exc:
                LOG.warning("State fetch failed (settings_changed): %s", exc)
        return emitted

    def emit_poll_updates(self) -> list[dict[str, Any]]:
        """Emit only state domains whose payload changed since last send."""
        return self.emit_snapshot(force=False)

    def handle_line(self, line: str) -> list[dict[str, Any]]:
        """Parse one NDJSON line and dispatch it cleanly."""
        stripped = (line or "").strip()
        if not stripped:
            return []
        try:
            obj = json.loads(stripped)
        except json.JSONDecodeError as exc:
            LOG.warning("Ignoring malformed NDJSON line: %s", exc)
            return []
        if not isinstance(obj, dict):
            LOG.warning("Ignoring non-object NDJSON message: %r", type(obj).__name__)
            return []
        return self.handle_command(obj)

    def handle_command(self, cmd_obj: dict[str, Any]) -> list[dict[str, Any]]:
        """Execute a compositor command dict and return any emitted event dicts."""
        cmd = str(cmd_obj.get("cmd") or "").strip()
        if not cmd:
            return []

        if cmd == "refresh":
            return self.emit_snapshot(force=True)

        if cmd == "set_volume":
            raw_pct = cmd_obj.get("volume_pct")
            try:
                pct = max(0, min(100, int(round(float(raw_pct)))))  # type: ignore[arg-type]
            except (TypeError, ValueError):
                LOG.warning("Invalid set_volume payload: %r", cmd_obj)
                return []
            try:
                self._set_volume(pct)
            except Exception as exc:
                LOG.warning("set_volume(%d) failed: %s", pct, exc)
            ev = self._safe_fetch(self._get_audio, self._default_audio())
            self.emit_event(ev, force=True)
            return [ev]

        if cmd == "toggle_mute":
            try:
                self._toggle_mute()
            except Exception as exc:
                LOG.warning("toggle_mute() failed: %s", exc)
            ev = self._safe_fetch(self._get_audio, self._default_audio())
            self.emit_event(ev, force=True)
            return [ev]

        if cmd == "wifi_connect":
            ssid = str(cmd_obj.get("ssid") or "").strip()
            password_raw = cmd_obj.get("password")
            password = str(password_raw) if password_raw is not None else None
            if ssid:
                try:
                    self._wifi_connect(ssid, password)
                except Exception as exc:
                    LOG.warning("wifi_connect(%r) failed: %s", ssid, exc)
            ev = self._safe_fetch(self._get_network, self._default_network())
            self.emit_event(ev, force=True)
            return [ev]

        if cmd == "wifi_disconnect":
            device = str(cmd_obj.get("device") or "").strip()
            try:
                self._wifi_disconnect(device)
            except Exception as exc:
                LOG.warning("wifi_disconnect(%r) failed: %s", device, exc)
            ev = self._safe_fetch(self._get_network, self._default_network())
            self.emit_event(ev, force=True)
            return [ev]

        if cmd == "set_power_profile":
            profile = normalize_power_profile(str(cmd_obj.get("profile") or "balanced"))
            try:
                self._set_power_profile(profile)
            except Exception as exc:
                LOG.warning("set_power_profile(%r) failed: %s", profile, exc)
            ev = self._safe_fetch(self._get_power, self._default_power())
            self.emit_event(ev, force=True)
            return [ev]

        if cmd == "sni_activate":
            service = str(cmd_obj.get("service") or "").strip()
            path = str(cmd_obj.get("path") or "").strip()
            item_id = str(cmd_obj.get("id") or "").strip()
            try:
                x = int(cmd_obj.get("x", 0))
                y = int(cmd_obj.get("y", 0))
            except (TypeError, ValueError):
                x, y = 0, 0
            target = self.sni_registry.resolve_target(service=service, path=path, item_id=item_id)
            if target is not None:
                try:
                    self._sni_activate(target[0], target[1], x, y)
                except Exception as exc:
                    LOG.warning("sni_activate(%r, %r) failed: %s", target[0], target[1], exc)
            return []

        if cmd == "mpris_action":
            action = str(cmd_obj.get("action") or "").strip()
            if action not in ALLOWED_MPRIS_ACTIONS:
                LOG.warning("Rejected unsupported mpris_action: %r", action)
                return []
            bus_name = str(cmd_obj.get("bus_name") or "").strip()
            if not bus_name:
                current = self._safe_fetch(self._get_mpris, self._default_mpris())
                bus_name = str(current.get("bus_name") or "").strip()
            if bus_name:
                try:
                    self._mpris_action(bus_name, action)
                except Exception as exc:
                    LOG.warning("mpris_action(%r, %r) failed: %s", bus_name, action, exc)
            ev = self._safe_fetch(self._get_mpris, self._default_mpris())
            self.emit_event(ev, force=True)
            return [ev]

        if cmd == "play_sound":
            event_name = str(cmd_obj.get("event") or "").strip()
            if event_name:
                try:
                    self._play_sound(event_name)
                except Exception as exc:
                    LOG.warning("play_sound(%r) failed: %s", event_name, exc)
            return []

        if cmd == "set_vu_monitoring":
            raw_enabled = cmd_obj.get("enabled")
            if isinstance(raw_enabled, bool):
                enabled = raw_enabled
            elif isinstance(raw_enabled, (int, float)):
                enabled = bool(raw_enabled)
            elif isinstance(raw_enabled, str):
                low = raw_enabled.strip().lower()
                if low in ("1", "true", "yes", "on"):
                    enabled = True
                elif low in ("0", "false", "no", "off"):
                    enabled = False
                else:
                    LOG.warning("Invalid set_vu_monitoring payload: %r", cmd_obj)
                    return []
            else:
                LOG.warning("Invalid set_vu_monitoring payload: %r", cmd_obj)
                return []
            try:
                self._set_vu_monitoring(enabled)
            except Exception as exc:
                LOG.warning("set_vu_monitoring(%r) failed: %s", enabled, exc)
            return []

        if cmd == "close_notification":
            try:
                nid = int(cmd_obj.get("id", 0))
                reason = int(cmd_obj.get("reason", 2))
            except (TypeError, ValueError):
                return []
            if nid > 0:
                self.notifications.close(nid, reason=reason)
            return []

        if cmd == "quit":
            self.quit_requested = True
            try:
                self._set_vu_monitoring(False)
            except Exception as exc:
                LOG.debug("set_vu_monitoring(False) during quit failed: %s", exc)
            if self._on_quit is not None:
                self._on_quit()
            return []

        LOG.debug("Ignoring unknown bridge command: %r", cmd)
        return []


class NdjsonSocketTransport:
    """Thread-safe NDJSON framing transport over any connected `socket.socket`."""

    def __init__(self, sock: socket.socket) -> None:
        self._sock = sock
        self._send_lock = threading.Lock()
        self._closed = False

    def send(self, payload: dict[str, Any]) -> bool:
        data = encode_ndjson(payload)
        with self._send_lock:
            if self._closed:
                return False
            try:
                self._sock.sendall(data)
                return True
            except OSError as exc:
                LOG.debug("Socket send failed: %s", exc)
                return False

    def iter_lines(self) -> Iterator[str]:
        buf = bytearray()
        while True:
            try:
                chunk = self._sock.recv(4096)
            except TimeoutError:
                continue
            except OSError:
                break
            if not chunk:
                break
            buf.extend(chunk)
            while True:
                nl_idx = buf.find(b"\n")
                if nl_idx == -1:
                    if len(buf) > MAX_NDJSON_LINE_BYTES:
                        LOG.warning("Discarding oversized NDJSON line (>%d bytes)", MAX_NDJSON_LINE_BYTES)
                        buf.clear()
                    break
                raw_line = bytes(buf[:nl_idx])
                del buf[: nl_idx + 1]
                yield raw_line.decode("utf-8", errors="replace")
        if buf:
            yield bytes(buf).decode("utf-8", errors="replace")

    def close(self) -> None:
        with self._send_lock:
            if self._closed:
                return
            self._closed = True
            try:
                self._sock.shutdown(socket.SHUT_RDWR)
            except OSError:
                pass
            try:
                self._sock.close()
            except OSError:
                pass


def connect_unix_socket(
    socket_path: str,
    *,
    retry_timeout_s: float = DEFAULT_CONNECT_TIMEOUT_S,
    initial_backoff_s: float = 0.05,
    max_backoff_s: float = 1.0,
    stop_event: threading.Event | None = None,
) -> socket.socket:
    """Connect to an `AF_UNIX` stream socket with exponential retry backoff."""
    if not hasattr(socket, "AF_UNIX"):
        raise OSError("AF_UNIX sockets are not supported on this Python build")
    deadline = time.monotonic() + max(0.0, retry_timeout_s)
    backoff = max(0.01, initial_backoff_s)
    last_exc: OSError | None = None

    while True:
        if stop_event is not None and stop_event.is_set():
            raise InterruptedError("Socket connection cancelled")
        sock = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
        try:
            sock.connect(socket_path)
            return sock
        except OSError as exc:
            sock.close()
            last_exc = exc
            remaining = deadline - time.monotonic()
            if remaining <= 0:
                raise OSError(f"Failed to connect to Unix socket {socket_path!r}: {last_exc}") from last_exc
            sleep_for = min(backoff, max_backoff_s, remaining)
            if stop_event is not None:
                if stop_event.wait(sleep_for):
                    raise InterruptedError("Socket connection cancelled") from last_exc
            else:
                time.sleep(sleep_for)
            backoff = min(backoff * 2.0, max_backoff_s)


def run_transport_loop(
    transport: NdjsonSocketTransport,
    dispatcher: BridgeProtocolDispatcher,
    *,
    send_initial_snapshot: bool = True,
) -> None:
    """
    Bind `dispatcher` to `transport`, optionally send initial full snapshot,
    and process incoming NDJSON command lines until EOF or `quit`.
    """
    dispatcher.set_emitter(transport.send)
    if send_initial_snapshot:
        dispatcher.emit_snapshot(force=True)
    for line in transport.iter_lines():
        dispatcher.handle_line(line)
        if dispatcher.quit_requested:
            break


# ---------------------------------------------------------------------------
# AlmaLinux 10.3 System Tool Backend (wpctl, nmcli, upower/sysfs, canberra)
# ---------------------------------------------------------------------------


class SystemBridgeBackend:
    """Subprocess/sysfs adapter targeting AlmaLinux 10.3 host utilities."""

    def __init__(
        self,
        *,
        wpctl_bin: str = DEFAULT_WPCTL_BIN,
        nmcli_bin: str = DEFAULT_NMCLI_BIN,
        upower_bin: str = DEFAULT_UPOWER_BIN,
        canberra_bin: str = DEFAULT_CANBERRA_BIN,
        power_supply_dir: str | Path = DEFAULT_POWER_SUPPLY_DIR,
        platform_profile_path: str | Path = DEFAULT_PLATFORM_PROFILE_PATH,
        platform_profile_choices_path: str | Path = DEFAULT_PLATFORM_PROFILE_CHOICES_PATH,
        sound_search_dirs: Sequence[Path] | None = None,
    ) -> None:
        self._wpctl = self._resolve_bin(wpctl_bin, "wpctl")
        self._nmcli = self._resolve_bin(nmcli_bin, "nmcli")
        self._upower = self._resolve_bin(upower_bin, "upower")
        self._canberra = self._resolve_bin(canberra_bin, "canberra-gtk-play")
        self._power_supply_dir = Path(power_supply_dir)
        self._platform_profile_path = Path(platform_profile_path)
        self._platform_profile_choices_path = Path(platform_profile_choices_path)
        self._sound_search_dirs = sound_search_dirs
        self._selected_profile = "balanced"
        self._spawned_lock = threading.Lock()
        self._spawned_procs: list[subprocess.Popen[Any]] = []

    @staticmethod
    def _resolve_bin(preferred: str, fallback_name: str) -> str:
        if os.path.isfile(preferred) and os.access(preferred, os.X_OK):
            return preferred
        return shutil.which(fallback_name) or preferred

    @staticmethod
    def _run_cmd(argv: Sequence[str], *, timeout_s: float = 4.0) -> tuple[int, str]:
        try:
            proc = subprocess.run(
                list(argv),
                capture_output=True,
                text=True,
                encoding="utf-8",
                errors="replace",
                timeout=timeout_s,
                check=False,
            )
            return proc.returncode, proc.stdout
        except (OSError, subprocess.TimeoutExpired) as exc:
            LOG.debug("Command %r failed: %s", argv, exc)
            return -1, ""

    def _reap_spawned(self) -> None:
        with self._spawned_lock:
            still_running: list[subprocess.Popen[Any]] = []
            for p in self._spawned_procs:
                if p.poll() is None:
                    still_running.append(p)
            self._spawned_procs = still_running

    # -- Audio (wpctl) -----------------------------------------------------

    def get_audio(self) -> dict[str, Any]:
        rc, vol_out = self._run_cmd([self._wpctl, "get-volume", "@DEFAULT_AUDIO_SINK@"], timeout_s=2.0)
        vol_pct, muted = parse_wpctl_volume(vol_out) if rc == 0 else (0, False)
        rc_ins, ins_out = self._run_cmd([self._wpctl, "inspect", "@DEFAULT_AUDIO_SINK@"], timeout_s=2.0)
        sink_name = parse_wpctl_inspect_sink_name(ins_out) if rc_ins == 0 else "Built-in Audio"
        return {
            "type": "audio",
            "volume_pct": vol_pct,
            "muted": muted,
            "sink_name": sink_name,
        }

    def set_volume(self, volume_pct: int) -> None:
        clamped = max(0, min(100, int(volume_pct)))
        level = f"{clamped / 100.0:.2f}"
        self._run_cmd(
            [self._wpctl, "set-volume", "-l", "1.0", "@DEFAULT_AUDIO_SINK@", level],
            timeout_s=2.0,
        )

    def toggle_mute(self) -> None:
        self._run_cmd([self._wpctl, "set-mute", "@DEFAULT_AUDIO_SINK@", "toggle"], timeout_s=2.0)

    # -- Network (nmcli) ---------------------------------------------------

    def get_network(self) -> dict[str, Any]:
        rc_act, act_out = self._run_cmd(
            [self._nmcli, "-t", "-f", "NAME,TYPE,DEVICE,STATE", "connection", "show", "--active"],
            timeout_s=3.0,
        )
        active = (
            parse_nmcli_active(act_out)
            if rc_act == 0
            else {"connected": False, "conn_type": "none", "active_name": "", "device": ""}
        )
        rc_wifi, wifi_out = self._run_cmd(
            [self._nmcli, "-t", "-f", "IN-USE,SSID,SIGNAL,SECURITY", "device", "wifi", "list"],
            timeout_s=4.0,
        )
        wifi_list = parse_nmcli_wifi(wifi_out) if rc_wifi == 0 else []
        return {
            "type": "network",
            "connected": active["connected"],
            "conn_type": active["conn_type"],
            "active_name": active["active_name"],
            "device": active["device"],
            "wifi": wifi_list,
        }

    def wifi_connect(self, ssid: str, password: str | None = None) -> bool:
        argv = [self._nmcli, "device", "wifi", "connect", ssid]
        if password:
            argv.extend(["password", password])
        rc, _ = self._run_cmd(argv, timeout_s=15.0)
        return rc == 0

    def wifi_disconnect(self, device: str) -> bool:
        target = (device or "").strip()
        if not target:
            rc_act, act_out = self._run_cmd(
                [self._nmcli, "-t", "-f", "NAME,TYPE,DEVICE,STATE", "connection", "show", "--active"],
                timeout_s=3.0,
            )
            if rc_act == 0:
                for raw_line in act_out.splitlines():
                    parts = _split_nmcli_terse_line(raw_line.strip())
                    if len(parts) >= 3:
                        conn_type, _ = _classify_nm_type(parts[1])
                        if conn_type == "wifi" and parts[2].strip():
                            target = parts[2].strip()
                            break
        if not target:
            return False
        rc, _ = self._run_cmd([self._nmcli, "device", "disconnect", target], timeout_s=6.0)
        return rc == 0

    # -- Power (sysfs + upower, no powerprofilesctl) -----------------------

    def get_power(self) -> dict[str, Any]:
        upower_out: str | None = None
        has_sysfs_entries = False
        if self._power_supply_dir.is_dir():
            try:
                has_sysfs_entries = any(self._power_supply_dir.iterdir())
            except OSError:
                has_sysfs_entries = False
        if not has_sysfs_entries:
            rc, out = self._run_cmd(
                [self._upower, "-i", "/org/freedesktop/UPower/devices/DisplayDevice"],
                timeout_s=2.0,
            )
            if rc == 0 and out:
                upower_out = out
        state = read_power_state(
            power_supply_dir=self._power_supply_dir,
            platform_profile_path=self._platform_profile_path,
            upower_output=upower_out,
            fallback_profile=self._selected_profile,
        )
        return {"type": "power", **state}

    def set_power_profile(self, profile: str) -> str:
        canon = normalize_power_profile(profile)
        self._selected_profile = canon
        if self._platform_profile_path.is_file():
            choices_txt = _read_text_quiet(self._platform_profile_choices_path) or ""
            acpi_val = map_profile_to_acpi(canon, choices_txt.split())
            try:
                self._platform_profile_path.write_text(acpi_val + "\n", encoding="utf-8")
            except OSError as exc:
                LOG.debug("ACPI platform_profile write skipped (using software profile): %s", exc)
        return canon

    # -- Sound (canberra-gtk-play, detached non-blocking) ------------------

    def play_sound(self, event: str) -> bool:
        self._reap_spawned()
        argv = build_canberra_command(
            event,
            search_dirs=self._sound_search_dirs,
            canberra_bin=self._canberra,
        )
        if not argv:
            return False
        try:
            proc = subprocess.Popen(
                argv,
                stdin=subprocess.DEVNULL,
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
                start_new_session=True,
            )
            with self._spawned_lock:
                self._spawned_procs.append(proc)
            return True
        except OSError as exc:
            LOG.debug("canberra-gtk-play launch failed: %s", exc)
            return False


class AudioVuMonitor:
    """
    On-demand PipeWire / PulseAudio default-sink monitor VU peak meter
    aligned with Windows 7 `IAudioMeterInformation`.

    Invariants:
      - Zero background threads & zero subprocesses when disabled (`enabled=False`).
      - When enabled, streams mono 8kHz s16le PCM in ~80ms chunks (~12Hz) and
        emits `{"type": "audio_peak", "event": "audio_peak", "peak": <float>}`
        only when the peak changes meaningfully (`>= 0.015` delta) or decays to `0.0`.
      - Terminates and reaps the monitor child subprocess immediately on disable
        or bridge exit (zero zombie/orphan processes).
    """

    def __init__(
        self,
        on_peak: Callable[[dict[str, Any]], None] | None = None,
        *,
        command_resolver: Callable[[], list[list[str]]] | None = None,
        popen_factory: Callable[..., subprocess.Popen[bytes]] | None = None,
        chunk_bytes: int = VU_CHUNK_BYTES,
        delta_threshold: float = VU_DELTA_THRESHOLD,
        min_emit_interval_s: float = VU_MIN_EMIT_INTERVAL_S,
    ) -> None:
        self._on_peak = on_peak
        self._command_resolver = command_resolver or build_vu_capture_commands
        self._popen_factory = popen_factory or subprocess.Popen
        self._chunk_bytes = max(2, int(chunk_bytes) & ~1)
        self._delta_threshold = max(0.0, float(delta_threshold))
        self._min_emit_interval_s = max(0.0, float(min_emit_interval_s))

        self._lock = threading.Lock()
        self._enabled = False
        self._stop_event = threading.Event()
        self._proc: subprocess.Popen[bytes] | None = None
        self._thread: threading.Thread | None = None
        self._last_emitted_peak: float = 0.0

    @property
    def enabled(self) -> bool:
        with self._lock:
            return self._enabled

    def set_callback(self, on_peak: Callable[[dict[str, Any]], None] | None) -> None:
        with self._lock:
            self._on_peak = on_peak

    def set_enabled(self, enabled: bool) -> None:
        if enabled:
            self.start()
        else:
            self.stop()

    def start(self) -> None:
        with self._lock:
            if self._enabled:
                return
            self._enabled = True
            self._stop_event = threading.Event()
            self._last_emitted_peak = 0.0
            stop_ev = self._stop_event
            thread = threading.Thread(
                target=self._worker_loop,
                args=(stop_ev,),
                name="audio-vu-monitor",
                daemon=True,
            )
            self._thread = thread
            thread.start()

    def stop(self) -> None:
        with self._lock:
            was_enabled = self._enabled
            had_nonzero = self._last_emitted_peak > 0.0
            self._enabled = False
            self._last_emitted_peak = 0.0
            self._stop_event.set()
            proc = self._proc
            self._proc = None
            thread = self._thread
            self._thread = None
            cb = self._on_peak

        if proc is not None:
            self._terminate_and_reap(proc)

        if thread is not None and thread is not threading.current_thread():
            thread.join(timeout=1.5)

        # Defensive sweep in case a spawn raced with stop()
        with self._lock:
            stray = self._proc
            self._proc = None
        if stray is not None:
            self._terminate_and_reap(stray)

        if was_enabled and had_nonzero and cb is not None:
            try:
                cb({"type": "audio_peak", "event": "audio_peak", "peak": 0.0})
            except Exception as exc:
                LOG.debug("Failed to emit zero-decay audio_peak on stop: %s", exc)

    @staticmethod
    def _terminate_and_reap(proc: subprocess.Popen[bytes]) -> None:
        stdout = getattr(proc, "stdout", None)
        if stdout is not None:
            try:
                stdout.close()
            except Exception:
                pass
        try:
            if proc.poll() is None:
                proc.terminate()
                try:
                    proc.wait(timeout=0.5)
                except subprocess.TimeoutExpired:
                    proc.kill()
                    try:
                        proc.wait(timeout=1.0)
                    except subprocess.TimeoutExpired:
                        pass
            else:
                try:
                    proc.wait(timeout=0.1)
                except subprocess.TimeoutExpired:
                    pass
        except (OSError, ProcessLookupError) as exc:
            LOG.debug("VU subprocess cleanup ignored: %s", exc)

    @staticmethod
    def _read_chunk(stdout: Any, size: int, stop_ev: threading.Event) -> bytes:
        buf = bytearray()
        while len(buf) < size and not stop_ev.is_set():
            try:
                part = stdout.read(size - len(buf))
            except (OSError, ValueError):
                break
            if not part:
                break
            buf.extend(part)
        return bytes(buf)

    def _emit_peak_if_needed(self, peak: float, last_emit_ts: float, now_ts: float) -> float:
        rounded = round(max(0.0, min(1.0, float(peak))), 4)
        with self._lock:
            if not self._enabled:
                return last_emit_ts
            last_val = self._last_emitted_peak
            delta = abs(rounded - last_val)
            is_decay_to_zero = rounded == 0.0 and last_val > 0.0
            if delta < self._delta_threshold and not is_decay_to_zero:
                return last_emit_ts
            if (
                not is_decay_to_zero
                and self._min_emit_interval_s > 0.0
                and last_emit_ts > 0.0
                and (now_ts - last_emit_ts) < self._min_emit_interval_s
            ):
                return last_emit_ts
            self._last_emitted_peak = rounded
            cb = self._on_peak
        if cb is not None:
            try:
                cb({"type": "audio_peak", "event": "audio_peak", "peak": rounded})
            except Exception as exc:
                LOG.debug("Failed to emit audio_peak: %s", exc)
        return now_ts

    def _worker_loop(self, stop_ev: threading.Event) -> None:
        try:
            commands = self._command_resolver()
        except Exception as exc:
            LOG.warning("Audio VU command discovery failed: %s", exc)
            commands = []
        if not commands:
            LOG.debug("Neither pw-cat nor parec available; audio VU monitoring inactive")
            return

        last_emit_ts = 0.0
        for cmd in commands:
            if stop_ev.is_set():
                break
            proc: subprocess.Popen[bytes] | None = None
            got_any_audio = False
            try:
                proc = self._popen_factory(
                    cmd,
                    stdin=subprocess.DEVNULL,
                    stdout=subprocess.PIPE,
                    stderr=subprocess.DEVNULL,
                )
            except OSError as exc:
                LOG.debug("Failed to launch VU monitor %r: %s", cmd[0], exc)
                continue

            with self._lock:
                if stop_ev.is_set() or not self._enabled:
                    self._proc = None
                    should_abort = True
                else:
                    self._proc = proc
                    should_abort = False

            if should_abort:
                self._terminate_and_reap(proc)
                break

            try:
                stdout = proc.stdout
                if stdout is None:
                    continue
                while not stop_ev.is_set():
                    raw = self._read_chunk(stdout, self._chunk_bytes, stop_ev)
                    if not raw:
                        break
                    got_any_audio = True
                    peak = compute_pcm16_peak(raw)
                    last_emit_ts = self._emit_peak_if_needed(
                        peak, last_emit_ts, time.monotonic()
                    )
            finally:
                with self._lock:
                    if self._proc is proc:
                        self._proc = None
                self._terminate_and_reap(proc)

            if got_any_audio or stop_ev.is_set():
                break


# ---------------------------------------------------------------------------
# Session D-Bus Service (SNI Watcher, Notifications, MPRIS2 Watcher)
# ---------------------------------------------------------------------------


class SessionDbusService:
    """
    GIO Session Bus host implementing:
      1. `org.kde.StatusNotifierWatcher` (`/StatusNotifierWatcher`)
      2. `org.freedesktop.Notifications` (`/org/freedesktop/Notifications`)
      3. `org.mpris.MediaPlayer2.*` live watcher + actions

    Coexistence guarantee: ALWAYS passes `Gio.BusNameOwnerFlags.NONE`.
    If GNOME already owns a bus name, logs cleanly and stays active.
    """

    def __init__(
        self,
        *,
        sni_registry: SniRegistry,
        notifications: NotificationStore,
        on_sni_changed: Callable[[], None],
        on_mpris_changed: Callable[[], None],
    ) -> None:
        self.sni_registry = sni_registry
        self.notifications = notifications
        self._on_sni_changed = on_sni_changed
        self._on_mpris_changed = on_mpris_changed

        self._conn: Any = None
        self._reg_ids: list[int] = []
        self._own_ids: list[int] = []
        self._sub_ids: list[int] = []
        self.owned_names: set[str] = set()
        self._started = False

    def start(self) -> bool:
        if not HAS_GIO:
            LOG.info("PyGObject Gio/GLib unavailable; running without Session D-Bus host")
            return False
        try:
            self._conn = Gio.bus_get_sync(Gio.BusType.SESSION, None)
        except Exception as exc:
            LOG.warning("Session D-Bus unavailable (continuing in local tool mode): %s", exc)
            return False

        # Export objects BEFORE requesting bus names to prevent any registration race
        sni_info = Gio.DBusNodeInfo.new_for_xml(SNI_WATCHER_XML).interfaces[0]
        self._reg_ids.append(
            self._conn.register_object(
                SNI_OBJECT_PATH,
                sni_info,
                self._handle_sni_method,
                self._handle_sni_get_property,
                None,
            )
        )

        notif_info = Gio.DBusNodeInfo.new_for_xml(NOTIFICATIONS_XML).interfaces[0]
        self._reg_ids.append(
            self._conn.register_object(
                NOTIF_OBJECT_PATH,
                notif_info,
                self._handle_notif_method,
                None,
                None,
            )
        )

        # Wire NotificationStore close callback to D-Bus NotificationClosed signal
        self.notifications.set_callbacks(on_closed=self.emit_notification_closed)

        # Acquire each name independently with STRICT Gio.BusNameOwnerFlags.NONE
        for bus_name in (SNI_BUS_NAME, NOTIF_BUS_NAME):
            own_id = Gio.bus_own_name_on_connection(
                self._conn,
                bus_name,
                SAFE_BUS_NAME_OWNER_FLAGS,
                self._on_name_acquired,
                self._on_name_lost,
            )
            self._own_ids.append(own_id)

        # Watch bus name vanishes/appearances for SNI auto-pruning & MPRIS live tracking
        self._sub_ids.append(
            self._conn.signal_subscribe(
                "org.freedesktop.DBus",
                "org.freedesktop.DBus",
                "NameOwnerChanged",
                "/org/freedesktop/DBus",
                None,
                Gio.DBusSignalFlags.NONE,
                self._on_name_owner_changed,
            )
        )

        # Watch MPRIS PropertiesChanged for immediate playback/title updates
        self._sub_ids.append(
            self._conn.signal_subscribe(
                None,
                "org.freedesktop.DBus.Properties",
                "PropertiesChanged",
                MPRIS_OBJECT_PATH,
                MPRIS_PLAYER_IFACE,
                Gio.DBusSignalFlags.NONE,
                self._on_mpris_properties_changed,
            )
        )

        # Watch SNI item visual/tooltip updates
        self._sub_ids.append(
            self._conn.signal_subscribe(
                None,
                SNI_ITEM_IFACE,
                None,
                None,
                None,
                Gio.DBusSignalFlags.NONE,
                self._on_sni_item_signal,
            )
        )

        self._started = True
        return True

    def stop(self) -> None:
        if not HAS_GIO or self._conn is None:
            return
        for sub_id in self._sub_ids:
            try:
                self._conn.signal_unsubscribe(sub_id)
            except Exception:
                pass
        self._sub_ids.clear()

        for own_id in self._own_ids:
            try:
                Gio.bus_unown_name(own_id)
            except Exception:
                pass
        self._own_ids.clear()

        for reg_id in self._reg_ids:
            try:
                self._conn.unregister_object(reg_id)
            except Exception:
                pass
        self._reg_ids.clear()
        self.owned_names.clear()
        self._started = False

    def _on_name_acquired(self, _conn: Any, name: str) -> None:
        self.owned_names.add(name)
        LOG.info("Acquired Session D-Bus name %s (flags=NONE)", name)

    def _on_name_lost(self, _conn: Any, name: str) -> None:
        self.owned_names.discard(name)
        LOG.info(
            "D-Bus name %s not owned (likely held by GNOME session); staying active in coexistence mode",
            name,
        )

    # -- org.kde.StatusNotifierWatcher ------------------------------------

    def _handle_sni_method(
        self,
        _conn: Any,
        sender: str,
        _object_path: str,
        _iface: str,
        method_name: str,
        parameters: Any,
        invocation: Any,
    ) -> None:
        args = parameters.unpack() if parameters is not None else ()
        if method_name == "RegisterStatusNotifierItem":
            service_arg = str(args[0]) if args else ""
            try:
                item_id, is_new = self.sni_registry.register_item(service_arg, sender=sender or "")
            except ValueError as exc:
                invocation.return_dbus_error("org.freedesktop.DBus.Error.InvalidArgs", str(exc))
                return
            invocation.return_value(None)
            if is_new:
                self._emit_sni_signal("StatusNotifierItemRegistered", item_id)
            item = self.sni_registry.get_item(item_id)
            if item is not None:
                self._query_sni_item_async(item.id, item.service, item.path)
            self._on_sni_changed()
            return

        if method_name == "RegisterStatusNotifierHost":
            host = str(args[0]) if args else (sender or "")
            if self.sni_registry.register_host(host):
                self._emit_sni_host_signal("StatusNotifierHostRegistered")
            invocation.return_value(None)
            return

        invocation.return_dbus_error(
            "org.freedesktop.DBus.Error.UnknownMethod",
            f"Unknown method: {method_name}",
        )

    def _handle_sni_get_property(
        self,
        _conn: Any,
        _sender: str,
        _object_path: str,
        _iface: str,
        prop_name: str,
    ) -> Any:
        if prop_name == "RegisteredStatusNotifierItems":
            return GLib.Variant("as", self.sni_registry.registered_items)
        if prop_name == "IsStatusNotifierHostRegistered":
            return GLib.Variant("b", self.sni_registry.is_host_registered)
        if prop_name == "ProtocolVersion":
            return GLib.Variant("i", SniRegistry.PROTOCOL_VERSION)
        return None

    def _emit_sni_signal(self, signal_name: str, item_id: str) -> None:
        if self._conn is None or SNI_BUS_NAME not in self.owned_names:
            return
        try:
            self._conn.emit_signal(
                None,
                SNI_OBJECT_PATH,
                SNI_BUS_NAME,
                signal_name,
                GLib.Variant("(s)", (item_id,)),
            )
        except Exception as exc:
            LOG.debug("Failed emitting %s: %s", signal_name, exc)

    def _emit_sni_host_signal(self, signal_name: str) -> None:
        if self._conn is None or SNI_BUS_NAME not in self.owned_names:
            return
        try:
            self._conn.emit_signal(
                None,
                SNI_OBJECT_PATH,
                SNI_BUS_NAME,
                signal_name,
                None,
            )
        except Exception as exc:
            LOG.debug("Failed emitting %s: %s", signal_name, exc)

    def _query_sni_item_async(self, item_id: str, service: str, path: str) -> None:
        if self._conn is None:
            return

        def _on_done(conn: Any, res: Any) -> None:
            try:
                variant = conn.call_finish(res)
                props = variant.unpack()[0]
                if isinstance(props, dict):
                    title = str(props.get("Title") or props.get("Id") or "")
                    icon_name = str(props.get("IconName") or "")
                    tooltip = props.get("ToolTip")
                    menu = str(props.get("Menu") or "")
                    item_is_menu = bool(props.get("ItemIsMenu", False))
                    if self.sni_registry.update_item_metadata(
                        item_id,
                        title=title,
                        icon_name=icon_name,
                        tooltip=tooltip,
                        menu=menu,
                        item_is_menu=item_is_menu,
                    ):
                        self._on_sni_changed()
            except Exception as exc:
                LOG.debug("SNI GetAll failed for %s (%s): %s", item_id, service, exc)

        try:
            self._conn.call(
                service,
                path,
                "org.freedesktop.DBus.Properties",
                "GetAll",
                GLib.Variant("(s)", (SNI_ITEM_IFACE,)),
                GLib.VariantType.new("(a{sv})"),
                Gio.DBusCallFlags.NONE,
                1500,
                None,
                _on_done,
            )
        except Exception as exc:
            LOG.debug("SNI async call error for %s: %s", item_id, exc)

    def _on_sni_item_signal(
        self,
        _conn: Any,
        sender_name: str,
        object_path: str,
        _iface: str,
        signal_name: str,
        _parameters: Any,
    ) -> None:
        if signal_name not in ("NewTitle", "NewIcon", "NewToolTip", "NewStatus", "NewAttentionIcon"):
            return
        for item in self.sni_registry.find_items_by_sender(sender_name or "", object_path):
            self._query_sni_item_async(item.id, item.service, item.path)

    def invoke_sni_activate(self, service: str, path: str, x: int, y: int) -> bool:
        if self._conn is None:
            return False
        item = self.sni_registry.get_item(f"{service}{path}")
        primary_method = "ContextMenu" if (item is not None and item.item_is_menu) else "Activate"
        fallback_method = "Activate" if primary_method == "ContextMenu" else "ContextMenu"

        def _on_activate_done(conn: Any, res: Any) -> None:
            try:
                conn.call_finish(res)
            except Exception as exc:
                LOG.debug(
                    "SNI %s(%s%s) failed (%s); trying %s",
                    primary_method,
                    service,
                    path,
                    exc,
                    fallback_method,
                )
                try:
                    conn.call(
                        service,
                        path,
                        SNI_ITEM_IFACE,
                        fallback_method,
                        GLib.Variant("(ii)", (int(x), int(y))),
                        None,
                        Gio.DBusCallFlags.NONE,
                        1500,
                        None,
                        None,
                    )
                except Exception:
                    pass

        try:
            self._conn.call(
                service,
                path,
                SNI_ITEM_IFACE,
                primary_method,
                GLib.Variant("(ii)", (int(x), int(y))),
                None,
                Gio.DBusCallFlags.NONE,
                1500,
                None,
                _on_activate_done,
            )
            return True
        except Exception as exc:
            LOG.debug("SNI %s dispatch failed: %s", primary_method, exc)
            return False

    # -- org.freedesktop.Notifications ------------------------------------

    def _handle_notif_method(
        self,
        _conn: Any,
        _sender: str,
        _object_path: str,
        _iface: str,
        method_name: str,
        parameters: Any,
        invocation: Any,
    ) -> None:
        args = parameters.unpack() if parameters is not None else ()
        if method_name == "GetCapabilities":
            invocation.return_value(GLib.Variant("(as)", (self.notifications.get_capabilities(),)))
            return
        if method_name == "GetServerInformation":
            invocation.return_value(GLib.Variant("(ssss)", self.notifications.get_server_information()))
            return
        if method_name == "Notify":
            if len(args) < 8:
                invocation.return_dbus_error(
                    "org.freedesktop.DBus.Error.InvalidArgs",
                    "Notify expects 8 arguments",
                )
                return
            nid, _event = self.notifications.notify(
                app_name=str(args[0] or ""),
                replaces_id=int(args[1]),
                app_icon=str(args[2] or ""),
                summary=str(args[3] or ""),
                body=str(args[4] or ""),
                actions=list(args[5]) if args[5] else [],
                hints=dict(args[6]) if isinstance(args[6], dict) else {},
                expire_timeout=int(args[7]),
            )
            invocation.return_value(GLib.Variant("(u)", (nid,)))
            return
        if method_name == "CloseNotification":
            nid = int(args[0]) if args else 0
            self.notifications.close(nid, reason=3)
            invocation.return_value(None)
            return

        invocation.return_dbus_error(
            "org.freedesktop.DBus.Error.UnknownMethod",
            f"Unknown method: {method_name}",
        )

    def emit_notification_closed(self, notification_id: int, reason: int) -> None:
        if self._conn is None or NOTIF_BUS_NAME not in self.owned_names:
            return
        try:
            self._conn.emit_signal(
                None,
                NOTIF_OBJECT_PATH,
                NOTIF_BUS_NAME,
                "NotificationClosed",
                GLib.Variant("(uu)", (int(notification_id), int(reason))),
            )
        except Exception as exc:
            LOG.debug("Failed emitting NotificationClosed: %s", exc)

    def emit_action_invoked(self, notification_id: int, action_key: str) -> None:
        if self._conn is None or NOTIF_BUS_NAME not in self.owned_names:
            return
        try:
            self._conn.emit_signal(
                None,
                NOTIF_OBJECT_PATH,
                NOTIF_BUS_NAME,
                "ActionInvoked",
                GLib.Variant("(us)", (int(notification_id), str(action_key))),
            )
        except Exception as exc:
            LOG.debug("Failed emitting ActionInvoked: %s", exc)

    # -- NameOwnerChanged & MPRIS2 Watcher --------------------------------

    def _on_name_owner_changed(
        self,
        _conn: Any,
        _sender: str,
        _object_path: str,
        _iface: str,
        _signal_name: str,
        parameters: Any,
    ) -> None:
        try:
            name, old_owner, new_owner = parameters.unpack()
        except Exception:
            return

        if not new_owner:
            removed = self.sni_registry.prune_owner(str(name))
            if old_owner and old_owner != name:
                removed.extend(self.sni_registry.prune_owner(str(old_owner)))
            if removed:
                for item_id in removed:
                    self._emit_sni_signal("StatusNotifierItemUnregistered", item_id)
                self._on_sni_changed()

        if str(name).startswith(MPRIS_PREFIX):
            self._on_mpris_changed()

    def _on_mpris_properties_changed(
        self,
        _conn: Any,
        _sender: str,
        _object_path: str,
        _iface: str,
        _signal_name: str,
        _parameters: Any,
    ) -> None:
        self._on_mpris_changed()

    def get_mpris_state(self) -> dict[str, Any]:
        if self._conn is None:
            return parse_mpris_state([])
        try:
            names_res = self._conn.call_sync(
                "org.freedesktop.DBus",
                "/org/freedesktop/DBus",
                "org.freedesktop.DBus",
                "ListNames",
                None,
                GLib.VariantType.new("(as)"),
                Gio.DBusCallFlags.NONE,
                1000,
                None,
            )
            names = [n for n in names_res.unpack()[0] if str(n).startswith(MPRIS_PREFIX)]
        except Exception as exc:
            LOG.debug("MPRIS ListNames failed: %s", exc)
            return parse_mpris_state([])

        players: list[dict[str, Any]] = []
        for bus_name in names:
            try:
                props_res = self._conn.call_sync(
                    bus_name,
                    MPRIS_OBJECT_PATH,
                    "org.freedesktop.DBus.Properties",
                    "GetAll",
                    GLib.Variant("(s)", (MPRIS_PLAYER_IFACE,)),
                    GLib.VariantType.new("(a{sv})"),
                    Gio.DBusCallFlags.NONE,
                    800,
                    None,
                )
                props = props_res.unpack()[0]
                if not isinstance(props, dict):
                    continue
                status = str(props.get("PlaybackStatus") or "Stopped")
                meta = props.get("Metadata") or {}
                if not isinstance(meta, dict):
                    meta = {}
                desktop_entry = ""
                try:
                    root_res = self._conn.call_sync(
                        bus_name,
                        MPRIS_OBJECT_PATH,
                        "org.freedesktop.DBus.Properties",
                        "GetAll",
                        GLib.Variant("(s)", (MPRIS_ROOT_IFACE,)),
                        GLib.VariantType.new("(a{sv})"),
                        Gio.DBusCallFlags.NONE,
                        500,
                        None,
                    )
                    root_props = root_res.unpack()[0]
                    if isinstance(root_props, dict):
                        desktop_entry = str(
                            root_props.get("DesktopEntry") or root_props.get("Identity") or ""
                        ).strip()
                except Exception:
                    pass
                players.append(
                    {
                        "bus_name": str(bus_name),
                        "status": status,
                        "title": meta.get("xesam:title", ""),
                        "artist": meta.get("xesam:artist", ""),
                        "desktop_entry": desktop_entry,
                    }
                )
            except Exception as exc:
                LOG.debug("MPRIS property query failed for %s: %s", bus_name, exc)

        return parse_mpris_state(players)

    def invoke_mpris_action(self, bus_name: str, action: str) -> bool:
        if self._conn is None or action not in ALLOWED_MPRIS_ACTIONS or not bus_name:
            return False
        try:
            self._conn.call_sync(
                bus_name,
                MPRIS_OBJECT_PATH,
                MPRIS_PLAYER_IFACE,
                action,
                None,
                None,
                Gio.DBusCallFlags.NONE,
                1000,
                None,
            )
            return True
        except Exception as exc:
            LOG.debug("MPRIS %s(%s) failed: %s", action, bus_name, exc)
            return False


class GSettingsBridgeWatcher:
    """
    In-process GIO `Gio.Settings` live watcher pushing `settings_changed` NDJSON events
    directly over the bridge socket whenever Aero7 or GNOME desktop keys change.
    """

    def __init__(self, *, on_changed: Callable[[dict[str, Any]], None]) -> None:
        self._on_changed = on_changed
        self._handles: list[tuple[Any, tuple[tuple[str, str], ...], int]] = []
        self._lock = threading.Lock()

    def _build_schema_source(self) -> Any:
        source = Gio.SettingsSchemaSource.get_default()
        home = Path.home()
        extra_dirs = (
            home / ".local/share/gnome-shell/extensions/aero7-glass@aero7.theme/schemas",
            home / ".local/share/glib-2.0/schemas",
            Path("/usr/local/share/glib-2.0/schemas"),
        )
        for d in extra_dirs:
            if (d / "gschemas.compiled").is_file():
                try:
                    source = Gio.SettingsSchemaSource.new_from_directory(str(d), source, False)
                except Exception as exc:
                    LOG.debug("Skipping schema dir %s: %s", d, exc)
        return source

    def start(self) -> int:
        if not HAS_GIO:
            return 0
        source = self._build_schema_source()
        if source is None:
            return 0
        loaded = 0
        for schema_id, key_map in GSETTINGS_WATCH_SPECS:
            try:
                schema = source.lookup(schema_id, True)
                if schema is None:
                    continue
                gs = Gio.Settings.new_full(schema, None, None)
                sig_id = gs.connect("changed", self._handle_changed)
                with self._lock:
                    self._handles.append((gs, key_map, sig_id))
                loaded += 1
            except Exception as exc:
                LOG.debug("Skipping GSettings schema %s: %s", schema_id, exc)
        LOG.info("GSettingsBridgeWatcher active on %d schemas (zero-subprocess signal push)", loaded)
        return loaded

    def stop(self) -> None:
        with self._lock:
            handles = list(self._handles)
            self._handles.clear()
        for gs, _key_map, sig_id in handles:
            try:
                gs.disconnect(sig_id)
            except Exception:
                pass

    def read_all(self) -> dict[str, Any]:
        values: dict[str, Any] = {}
        with self._lock:
            handles = list(self._handles)
        for gs, key_map, _sig_id in handles:
            try:
                schema = gs.props.settings_schema
            except Exception:
                schema = None
            for gkey, wire_key in key_map:
                try:
                    if schema is not None and not schema.has_key(gkey):
                        continue
                    v = gs.get_value(gkey)
                    if v is not None:
                        values[wire_key] = v.unpack()
                except Exception:
                    continue
        return values

    def snapshot_event(self) -> dict[str, Any] | None:
        vals = self.read_all()
        if not vals:
            return None
        return format_settings_event(vals)

    def _handle_changed(self, _settings: Any, _key: str) -> None:
        ev = self.snapshot_event()
        if ev is not None:
            self._on_changed(ev)


# ---------------------------------------------------------------------------
# Main Daemon Runtime
# ---------------------------------------------------------------------------


def _build_arg_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="aero7-dwm-dbus-bridge",
        description="Aero7 DWM D-Bus & system telemetry bridge (Track B3).",
    )
    parser.add_argument(
        "--socket",
        default=os.environ.get("AERO7_DWM_DBUS_SOCK", ""),
        help="Compositor Unix socket path (default: $AERO7_DWM_DBUS_SOCK)",
    )
    parser.add_argument(
        "--poll-interval",
        type=float,
        default=DEFAULT_POLL_INTERVAL_S,
        help="Periodic telemetry poll interval in seconds (default: 2.5)",
    )
    parser.add_argument(
        "--connect-timeout",
        type=float,
        default=DEFAULT_CONNECT_TIMEOUT_S,
        help="Max seconds to retry initial socket connect (default: 15.0)",
    )
    parser.add_argument(
        "-v",
        "--verbose",
        action="store_true",
        help="Enable debug logging to stderr",
    )
    return parser


def run_daemon(
    socket_path: str,
    *,
    poll_interval_s: float = DEFAULT_POLL_INTERVAL_S,
    connect_timeout_s: float = DEFAULT_CONNECT_TIMEOUT_S,
) -> int:
    stop_event = threading.Event()
    main_loop: Any = GLib.MainLoop() if HAS_GIO else None
    transport_ref: list[NdjsonSocketTransport | None] = [None]

    def _request_shutdown() -> None:
        stop_event.set()
        tr = transport_ref[0]
        if tr is not None:
            tr.close()
        if main_loop is not None and HAS_GIO:
            try:
                GLib.idle_add(main_loop.quit)
            except Exception:
                pass

    def _sig_handler(_signum: int, _frame: Any) -> None:
        _request_shutdown()

    for sig_name in ("SIGINT", "SIGTERM"):
        sig = getattr(signal, sig_name, None)
        if sig is not None:
            try:
                signal.signal(sig, _sig_handler)
            except (ValueError, OSError):
                pass

    system_backend = SystemBridgeBackend()
    sni_registry = SniRegistry()
    notifications = NotificationStore()
    dispatcher_ref: list[BridgeProtocolDispatcher | None] = [None]

    def _on_sni_changed() -> None:
        disp = dispatcher_ref[0]
        if disp is not None:
            disp.emit_event(sni_registry.to_wire_event(), force=True)

    mpris_refresh_lock = threading.Lock()
    mpris_refresh_inflight = False

    def _on_mpris_changed() -> None:
        nonlocal mpris_refresh_inflight
        with mpris_refresh_lock:
            if mpris_refresh_inflight:
                return
            mpris_refresh_inflight = True

        def _refresh_bg() -> None:
            nonlocal mpris_refresh_inflight
            try:
                disp = dispatcher_ref[0]
                if disp is not None and not stop_event.is_set():
                    disp.emit_event(dbus_service.get_mpris_state(), force=False)
            finally:
                with mpris_refresh_lock:
                    mpris_refresh_inflight = False

        threading.Thread(target=_refresh_bg, name="mpris-refresh", daemon=True).start()

    dbus_service = SessionDbusService(
        sni_registry=sni_registry,
        notifications=notifications,
        on_sni_changed=_on_sni_changed,
        on_mpris_changed=_on_mpris_changed,
    )

    def _on_settings_changed(ev: dict[str, Any]) -> None:
        disp = dispatcher_ref[0]
        if disp is not None:
            disp.emit_event(ev, force=False)

    gsettings_watcher = GSettingsBridgeWatcher(on_changed=_on_settings_changed)
    vu_monitor = AudioVuMonitor()

    dispatcher = BridgeProtocolDispatcher(
        get_audio=system_backend.get_audio,
        set_volume=system_backend.set_volume,
        toggle_mute=system_backend.toggle_mute,
        get_network=system_backend.get_network,
        wifi_connect=system_backend.wifi_connect,
        wifi_disconnect=system_backend.wifi_disconnect,
        get_power=system_backend.get_power,
        set_power_profile=system_backend.set_power_profile,
        sni_registry=sni_registry,
        sni_activate=dbus_service.invoke_sni_activate,
        get_mpris=dbus_service.get_mpris_state,
        mpris_action=dbus_service.invoke_mpris_action,
        play_sound=system_backend.play_sound,
        set_vu_monitoring=vu_monitor.set_enabled,
        get_settings=gsettings_watcher.snapshot_event if HAS_GIO else None,
        notifications=notifications,
        on_quit=_request_shutdown,
    )
    dispatcher_ref[0] = dispatcher
    vu_monitor.set_callback(lambda ev: dispatcher.emit_event(ev, force=True))

    # Forward every D-Bus Notify(...) immediately to compositor over NDJSON
    notifications.set_callbacks(
        on_notify=lambda ev: dispatcher.emit_event(ev, force=True),
    )

    try:
        sock = connect_unix_socket(
            socket_path,
            retry_timeout_s=connect_timeout_s,
            stop_event=stop_event,
        )
    except (OSError, InterruptedError) as exc:
        LOG.error("%s", exc)
        return 1

    transport = NdjsonSocketTransport(sock)
    transport_ref[0] = transport
    dispatcher.set_emitter(transport.send)

    # Start D-Bus services & GSettings watcher after socket is connected
    dbus_service.start()
    gsettings_watcher.start()

    def _socket_worker() -> None:
        try:
            run_transport_loop(transport, dispatcher, send_initial_snapshot=True)
        finally:
            _request_shutdown()

    def _poll_worker() -> None:
        interval = max(0.5, float(poll_interval_s))
        while not stop_event.wait(interval):
            dispatcher.emit_poll_updates()

    sock_thread = threading.Thread(target=_socket_worker, name="ndjson-reader", daemon=True)
    poll_thread = threading.Thread(target=_poll_worker, name="telemetry-poller", daemon=True)
    sock_thread.start()
    poll_thread.start()

    try:
        if main_loop is not None:
            main_loop.run()
        else:
            while not stop_event.wait(0.25):
                pass
    finally:
        stop_event.set()
        vu_monitor.stop()
        transport.close()
        gsettings_watcher.stop()
        dbus_service.stop()
        system_backend._reap_spawned()
        sock_thread.join(timeout=1.0)
        poll_thread.join(timeout=1.0)

    return 0


def main(argv: Sequence[str] | None = None) -> int:
    parser = _build_arg_parser()
    args = parser.parse_args(argv)
    logging.basicConfig(
        level=logging.DEBUG if args.verbose else logging.INFO,
        format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
        stream=sys.stderr,
    )
    if not args.socket:
        LOG.error("Missing compositor socket path: pass --socket <path> or set AERO7_DWM_DBUS_SOCK")
        return 2
    return run_daemon(
        args.socket,
        poll_interval_s=args.poll_interval,
        connect_timeout_s=args.connect_timeout,
    )


if __name__ == "__main__":
    raise SystemExit(main())
