#!/usr/bin/env python3
"""
Unit test suite for `aero7-dwm/scripts/aero7-dwm-dbus-bridge.py` (Track B3).

Covers:
  - Zero third-party deps, Unix LF endings, executable shebang, Windows importability
  - Strict D-Bus coexistence redline (`Gio.BusNameOwnerFlags.NONE` only) & introspection XML
  - `parse_wpctl_volume` & `parse_wpctl_inspect_sink_name`
  - `parse_nmcli_active` & `parse_nmcli_wifi` (escaped colons, loopback skip, mesh dedup)
  - `read_power_state` (desktop, laptop charging/discharging, energy fallback, ACPI profiles, upower)
  - `resolve_sound_file` & `build_canberra_command` (WAV lookup, event-id fallback, traversal block)
  - `SniRegistry` (both bus-name & object-path registration, tooltip extraction, owner vanish pruning)
  - `NotificationStore` (monotonic IDs, replaces_id, timeout rules, immediate forwarding, close, cap)
  - `parse_mpris_state` (Playing > Paused > Stopped, artist formatting)
  - `BridgeProtocolDispatcher` (all 10 compositor commands, malformed JSON resilience, poll dedup)
  - Full NDJSON roundtrip over `socket.socketpair()` and real `AF_UNIX` delayed-bind backoff
"""

from __future__ import annotations

import ast
import importlib.util
import io
import json
import math
import os
import queue
import socket
import struct
import subprocess
import sys
import tempfile
import threading
import time
import unittest
from unittest import mock
import xml.etree.ElementTree as ET
from pathlib import Path
from typing import Any

DWM_ROOT = Path(__file__).resolve().parents[1]
BRIDGE_SCRIPT = DWM_ROOT / "scripts" / "aero7-dwm-dbus-bridge.py"


def _load_bridge_module() -> Any:
    spec = importlib.util.spec_from_file_location("aero7_dwm_dbus_bridge", BRIDGE_SCRIPT)
    assert spec is not None and spec.loader is not None
    mod = importlib.util.module_from_spec(spec)
    sys.modules["aero7_dwm_dbus_bridge"] = mod
    spec.loader.exec_module(mod)
    return mod


bridge = _load_bridge_module()


def _read_ndjson_until(
    sock: socket.socket,
    predicate: Any,
    *,
    timeout_s: float = 3.0,
) -> list[dict[str, Any]]:
    """Read newline-delimited JSON objects from `sock` until `predicate(items)` holds."""
    sock.settimeout(timeout_s)
    collected: list[dict[str, Any]] = []
    buf = bytearray()
    deadline = time.monotonic() + timeout_s
    while not predicate(collected):
        remaining = deadline - time.monotonic()
        if remaining <= 0:
            break
        sock.settimeout(max(0.05, remaining))
        try:
            chunk = sock.recv(4096)
        except TimeoutError:
            break
        if not chunk:
            break
        buf.extend(chunk)
        while True:
            idx = buf.find(b"\n")
            if idx == -1:
                break
            raw = bytes(buf[:idx]).decode("utf-8")
            del buf[: idx + 1]
            if raw.strip():
                collected.append(json.loads(raw))
    return collected


class TestScriptContractsAndCoexistence(unittest.TestCase):
    def test_shebang_lf_and_zero_third_party_imports(self) -> None:
        for file_path in (BRIDGE_SCRIPT, Path(__file__).resolve()):
            raw = file_path.read_bytes()
            self.assertFalse(raw.startswith(b"\xef\xbb\xbf"), f"{file_path.name} must not have UTF-8 BOM")
            self.assertNotIn(b"\r\n", raw, f"{file_path.name} must use Unix LF line endings")
        text = BRIDGE_SCRIPT.read_text(encoding="utf-8")
        self.assertTrue(text.startswith("#!/usr/bin/env python3\n"))

        tree = ast.parse(text, filename=str(BRIDGE_SCRIPT))
        allowed_stdlib = set(sys.stdlib_module_names) | {"gi"}
        for node in ast.walk(tree):
            if isinstance(node, ast.Import):
                for alias in node.names:
                    top = alias.name.split(".")[0]
                    self.assertIn(top, allowed_stdlib, f"Disallowed third-party import: {top}")
            elif isinstance(node, ast.ImportFrom) and node.module:
                top = node.module.split(".")[0]
                self.assertIn(top, allowed_stdlib, f"Disallowed third-party import: {top}")

    def test_dbus_coexistence_redline_and_xml_schemas(self) -> None:
        text = BRIDGE_SCRIPT.read_text(encoding="utf-8")
        tree = ast.parse(text, filename=str(BRIDGE_SCRIPT))

        # Verify no attribute access references BusNameOwnerFlags.REPLACE or ALLOW_REPLACEMENT
        for node in ast.walk(tree):
            if isinstance(node, ast.Attribute) and node.attr in ("REPLACE", "ALLOW_REPLACEMENT"):
                self.fail(f"Forbidden D-Bus ownership flag referenced in code: {node.attr}")

        # Verify SAFE_BUS_NAME_OWNER_FLAGS uses NONE
        self.assertIn("Gio.BusNameOwnerFlags.NONE", text)
        self.assertEqual(bridge.SAFE_BUS_NAME_OWNER_FLAGS, 0 if not bridge.HAS_GIO else bridge.Gio.BusNameOwnerFlags.NONE)

        # Verify SNI Watcher XML contract
        sni_root = ET.fromstring(bridge.SNI_WATCHER_XML)
        sni_iface = sni_root.find("interface")
        self.assertIsNotNone(sni_iface)
        assert sni_iface is not None
        self.assertEqual(sni_iface.attrib["name"], "org.kde.StatusNotifierWatcher")
        sni_methods = {m.attrib["name"] for m in sni_iface.findall("method")}
        self.assertTrue({"RegisterStatusNotifierItem", "RegisterStatusNotifierHost"}.issubset(sni_methods))
        sni_props = {p.attrib["name"]: p.attrib["type"] for p in sni_iface.findall("property")}
        self.assertEqual(sni_props["RegisteredStatusNotifierItems"], "as")
        self.assertEqual(sni_props["IsStatusNotifierHostRegistered"], "b")
        self.assertEqual(sni_props["ProtocolVersion"], "i")
        sni_signals = {s.attrib["name"] for s in sni_iface.findall("signal")}
        self.assertTrue({"StatusNotifierItemRegistered", "StatusNotifierItemUnregistered"}.issubset(sni_signals))

        # Verify Notifications XML contract
        notif_root = ET.fromstring(bridge.NOTIFICATIONS_XML)
        notif_iface = notif_root.find("interface")
        self.assertIsNotNone(notif_iface)
        assert notif_iface is not None
        self.assertEqual(notif_iface.attrib["name"], "org.freedesktop.Notifications")
        notif_methods = {m.attrib["name"] for m in notif_iface.findall("method")}
        self.assertEqual(
            notif_methods,
            {"GetCapabilities", "Notify", "CloseNotification", "GetServerInformation"},
        )
        notif_signals = {s.attrib["name"] for s in notif_iface.findall("signal")}
        self.assertEqual(notif_signals, {"NotificationClosed", "ActionInvoked"})


class TestAudioParsers(unittest.TestCase):
    def test_parse_wpctl_volume_variants(self) -> None:
        self.assertEqual(bridge.parse_wpctl_volume("Volume: 0.65\n"), (65, False))
        self.assertEqual(bridge.parse_wpctl_volume("Volume: 0.65 [MUTED]\n"), (65, True))
        self.assertEqual(bridge.parse_wpctl_volume("Volume: 0.00 [MUTED]"), (0, True))
        self.assertEqual(bridge.parse_wpctl_volume("Volume: 1.00"), (100, False))
        self.assertEqual(bridge.parse_wpctl_volume("Volume: 1.35 [muted]"), (100, True))
        self.assertEqual(bridge.parse_wpctl_volume("garbage"), (0, False))
        self.assertEqual(bridge.parse_wpctl_volume(""), (0, False))

    def test_parse_wpctl_inspect_sink_name(self) -> None:
        sample = """\
id 47, type PipeWire:Interface:Node
    alsa.card = "0"
  * node.description = "Built-in Audio Analog Stereo"
    node.name = "alsa_output.pci-0000_00_1b.0.analog-stereo"
  * node.nick = "ALC887-VD Analog"
"""
        self.assertEqual(bridge.parse_wpctl_inspect_sink_name(sample), "Built-in Audio Analog Stereo")
        nick_only = '  * node.nick = "HDMI Audio"\n    node.name = "alsa_output.hdmi"\n'
        self.assertEqual(bridge.parse_wpctl_inspect_sink_name(nick_only), "HDMI Audio")
        self.assertEqual(bridge.parse_wpctl_inspect_sink_name("", default="Fallback"), "Fallback")


class TestNetworkParsers(unittest.TestCase):
    def test_parse_nmcli_active_skips_loopback_and_prioritizes_ethernet(self) -> None:
        output = (
            "lo:loopback:lo:activated\n"
            "My\\:Home:802-11-wireless:wlan0:activated\n"
            "enp2s0:802-3-ethernet:enp2s0:activated\n"
            "wg0:wireguard:wg0:activated\n"
        )
        res = bridge.parse_nmcli_active(output)
        self.assertEqual(
            res,
            {
                "connected": True,
                "conn_type": "ethernet",
                "active_name": "enp2s0",
                "device": "enp2s0",
            },
        )

    def test_parse_nmcli_active_wifi_with_escaped_colon_and_disconnected(self) -> None:
        wifi_only = "lo:loopback:lo:activated\nOffice\\:5G:802-11-wireless:wlp3s0:activated\n"
        res = bridge.parse_nmcli_active(wifi_only)
        self.assertTrue(res["connected"])
        self.assertEqual(res["conn_type"], "wifi")
        self.assertEqual(res["active_name"], "Office:5G")
        self.assertEqual(res["device"], "wlp3s0")

        only_lo = "lo:loopback:lo:activated\n"
        disc = bridge.parse_nmcli_active(only_lo)
        self.assertEqual(
            disc,
            {"connected": False, "conn_type": "none", "active_name": "", "device": ""},
        )

    def test_parse_nmcli_wifi_dedup_escape_sort_and_security(self) -> None:
        output = (
            " :Home:60:WPA2\n"
            " :Home:85:WPA2\n"
            "*:Cafe\\:Guest:52:--\n"
            " ::90:WPA2\n"
            " :OpenNet:74:\n"
            " :CorpNet:95:WPA2 802.1X\n"
        )
        items = bridge.parse_nmcli_wifi(output)
        self.assertEqual(
            items,
            [
                {"ssid": "Cafe:Guest", "signal": 52, "in_use": True, "secured": False},
                {"ssid": "CorpNet", "signal": 95, "in_use": False, "secured": True},
                {"ssid": "Home", "signal": 85, "in_use": False, "secured": True},
                {"ssid": "OpenNet", "signal": 74, "in_use": False, "secured": False},
            ],
        )


class TestPowerAndSound(unittest.TestCase):
    def test_read_power_state_desktop_and_peripheral_battery_ignored(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            ps_dir = Path(tmp) / "power_supply"
            mouse = ps_dir / "hidpp_battery_0"
            mouse.mkdir(parents=True)
            (mouse / "type").write_text("Battery\n", encoding="utf-8")
            (mouse / "scope").write_text("Device\n", encoding="utf-8")
            (mouse / "capacity").write_text("25\n", encoding="utf-8")
            (mouse / "status").write_text("Discharging\n", encoding="utf-8")

            state = bridge.read_power_state(
                power_supply_dir=ps_dir,
                platform_profile_path=Path(tmp) / "missing_profile",
            )
            self.assertEqual(
                state,
                {
                    "has_battery": False,
                    "on_ac": True,
                    "battery_pct": 100,
                    "charging": False,
                    "profile": "balanced",
                },
            )

    def test_read_power_state_laptop_sysfs_and_acpi_profile(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            ps_dir = Path(tmp) / "power_supply"
            bat = ps_dir / "BAT0"
            ac = ps_dir / "AC"
            bat.mkdir(parents=True)
            ac.mkdir(parents=True)
            (bat / "type").write_text("Battery\n", encoding="utf-8")
            (bat / "present").write_text("1\n", encoding="utf-8")
            (bat / "energy_now").write_text("36000000\n", encoding="utf-8")
            (bat / "energy_full").write_text("50000000\n", encoding="utf-8")
            (bat / "status").write_text("Discharging\n", encoding="utf-8")
            (ac / "type").write_text("Mains\n", encoding="utf-8")
            (ac / "online").write_text("0\n", encoding="utf-8")

            prof_file = Path(tmp) / "platform_profile"
            prof_file.write_text("low-power\n", encoding="utf-8")

            state = bridge.read_power_state(power_supply_dir=ps_dir, platform_profile_path=prof_file)
            self.assertEqual(
                state,
                {
                    "has_battery": True,
                    "on_ac": False,
                    "battery_pct": 72,
                    "charging": False,
                    "profile": "power-saver",
                },
            )

            # Switch to AC charging + performance profile
            (bat / "capacity").write_text("88\n", encoding="utf-8")
            (bat / "status").write_text("Charging\n", encoding="utf-8")
            (ac / "online").write_text("1\n", encoding="utf-8")
            prof_file.write_text("performance\n", encoding="utf-8")
            state2 = bridge.read_power_state(power_supply_dir=ps_dir, platform_profile_path=prof_file)
            self.assertEqual(
                state2,
                {
                    "has_battery": True,
                    "on_ac": True,
                    "battery_pct": 88,
                    "charging": True,
                    "profile": "performance",
                },
            )

    def test_read_power_state_upower_fallback(self) -> None:
        upower_discharging = """\
  Device: /org/freedesktop/UPower/devices/DisplayDevice
  power supply:         yes
  present:              yes
  state:                discharging
  percentage:           64%
"""
        with tempfile.TemporaryDirectory() as tmp:
            state = bridge.read_power_state(
                power_supply_dir=Path(tmp) / "empty_sysfs",
                platform_profile_path=Path(tmp) / "no_acpi",
                upower_output=upower_discharging,
            )
            self.assertEqual(
                state,
                {
                    "has_battery": True,
                    "on_ac": False,
                    "battery_pct": 64,
                    "charging": False,
                    "profile": "balanced",
                },
            )

    def test_canberra_sound_resolution_and_traversal_guard(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            stereo = Path(tmp) / "stereo"
            stereo.mkdir(parents=True)
            wav = stereo / "audio-volume-change.wav"
            wav.write_bytes(b"RIFF....WAVE")

            cmd_wav = bridge.build_canberra_command("audio-volume-change", search_dirs=[stereo])
            self.assertEqual(cmd_wav, ["/usr/bin/canberra-gtk-play", "-f", str(wav)])

            cmd_fallback = bridge.build_canberra_command("dialog-warning", search_dirs=[stereo])
            self.assertEqual(cmd_fallback, ["/usr/bin/canberra-gtk-play", "-i", "dialog-warning"])

            # Path traversal rejected
            self.assertIsNone(bridge.build_canberra_command("../../etc/passwd", search_dirs=[stereo]))
            self.assertIsNone(bridge.build_canberra_command("", search_dirs=[stereo]))


class TestSniNotificationAndMprisStores(unittest.TestCase):
    def test_sni_registry_formats_metadata_and_owner_pruning(self) -> None:
        reg = bridge.SniRegistry()
        self.assertTrue(reg.is_host_registered)
        self.assertEqual(reg.PROTOCOL_VERSION, 0)

        # Format A: well-known bus name
        id1, new1 = reg.register_item("org.kde.StatusNotifierItem-2001-1", sender=":1.50")
        self.assertTrue(new1)
        self.assertEqual(id1, "org.kde.StatusNotifierItem-2001-1/StatusNotifierItem")

        # Duplicate registration returns is_new=False
        id1_dup, new1_dup = reg.register_item("org.kde.StatusNotifierItem-2001-1", sender=":1.50")
        self.assertFalse(new1_dup)
        self.assertEqual(id1_dup, id1)

        # Format B: Ayatana/Electron object path + sender
        id2, new2 = reg.register_item("/org/ayatana/NotificationItem/nm_applet", sender=":1.88")
        self.assertTrue(new2)
        self.assertEqual(id2, ":1.88/org/ayatana/NotificationItem/nm_applet")

        reg.update_item_metadata(
            id1,
            title="PotPlayer",
            icon_name="potplayer-linux",
            tooltip=("potplayer-linux", [], "PotPlayer", "Playing track"),
            menu="/MenuBar",
        )
        reg.update_item_metadata(
            id2,
            title="Network",
            icon_name="network-wired",
            tooltip="Connected to enp2s0",
        )

        wire = reg.to_wire_event()
        self.assertEqual(wire["type"], "sni_items")
        self.assertEqual(len(wire["items"]), 2)
        self.assertEqual(
            wire["items"][0],
            {
                "id": id1,
                "service": "org.kde.StatusNotifierItem-2001-1",
                "path": "/StatusNotifierItem",
                "title": "PotPlayer",
                "icon_name": "potplayer-linux",
                "tooltip": "PotPlayer: Playing track",
            },
        )
        self.assertEqual(wire["items"][1]["tooltip"], "Connected to enp2s0")

        # Owner vanish auto-pruning by unique bus sender
        removed = reg.prune_owner(":1.50")
        self.assertEqual(removed, [id1])
        self.assertEqual(reg.registered_items, [id2])

    def test_notification_store_lifecycle_and_eviction(self) -> None:
        forwarded: list[dict[str, Any]] = []
        closed_events: list[tuple[int, int]] = []
        store = bridge.NotificationStore(
            on_notify=forwarded.append,
            on_closed=lambda nid, rsn: closed_events.append((nid, rsn)),
            max_entries=3,
        )

        self.assertEqual(
            store.get_server_information(),
            ("Aero7 DWM", "Aero7 Glass Suite", "0.5.0", "1.2"),
        )
        self.assertIn("body", store.get_capabilities())

        nid1, ev1 = store.notify("Firefox", summary="Download Complete", body="iso ready", expire_timeout=-1)
        self.assertEqual(nid1, 1)
        self.assertEqual(
            ev1,
            {
                "type": "notification",
                "id": 1,
                "app_name": "Firefox",
                "summary": "Download Complete",
                "body": "iso ready",
                "timeout_ms": 6000,
            },
        )
        self.assertEqual(forwarded[-1], ev1)

        # Replace existing notification ID
        nid1_rep, ev1_rep = store.notify("Firefox", replaces_id=1, summary="Updated", body="done", expire_timeout=0)
        self.assertEqual(nid1_rep, 1)
        self.assertEqual(ev1_rep["timeout_ms"], 0)
        self.assertEqual(ev1_rep["summary"], "Updated")

        # Allocate additional IDs and verify bounded max_entries=3 eviction
        nid2, _ = store.notify("Mail", summary="2", expire_timeout=4500)
        nid3, _ = store.notify("Mail", summary="3", expire_timeout=4500)
        nid4, _ = store.notify("Mail", summary="4", expire_timeout=4500)
        self.assertEqual((nid2, nid3, nid4), (2, 3, 4))
        self.assertIsNone(store.get(1))
        self.assertEqual([item["id"] for item in store.list_active()], [2, 3, 4])

        # CloseNotification removes and fires callback
        self.assertTrue(store.close(3, reason=3))
        self.assertFalse(store.close(3, reason=3))
        self.assertEqual(closed_events, [(3, 3)])

    def test_parse_mpris_state_priority(self) -> None:
        empty = bridge.parse_mpris_state([])
        self.assertEqual(
            empty,
            {
                "type": "mpris",
                "active": False,
                "bus_name": "",
                "status": "Stopped",
                "title": "",
                "artist": "",
            },
        )

        players = [
            {
                "bus_name": "org.mpris.MediaPlayer2.vlc",
                "status": "Paused",
                "title": "Movie",
                "artist": ["Director"],
            },
            {
                "bus_name": "org.mpris.MediaPlayer2.potplayer",
                "status": "Playing",
                "title": "Crystal Aero",
                "artist": ["Artist A", "Artist B"],
            },
        ]
        chosen = bridge.parse_mpris_state(players)
        self.assertEqual(
            chosen,
            {
                "type": "mpris",
                "active": True,
                "bus_name": "org.mpris.MediaPlayer2.potplayer",
                "status": "Playing",
                "title": "Crystal Aero",
                "artist": "Artist A, Artist B",
            },
        )


class TestDispatcherAndNdjsonRoundtrip(unittest.TestCase):
    def _make_mock_dispatcher(self) -> tuple[Any, dict[str, Any], list[dict[str, Any]]]:
        state: dict[str, Any] = {
            "volume_pct": 65,
            "muted": False,
            "profile": "balanced",
            "wifi_connected": None,
            "wifi_disconnected": None,
            "sni_activated": [],
            "mpris_actions": [],
            "sounds": [],
            "mpris_status": "Playing",
            "quit_called": False,
        }
        emitted: list[dict[str, Any]] = []
        sni = bridge.SniRegistry()
        iid, _ = sni.register_item("org.kde.StatusNotifierItem-100-1", sender=":1.10")
        sni.update_item_metadata(iid, title="TrayApp", icon_name="app-icon", tooltip="Running")

        notif_store = bridge.NotificationStore()

        def _set_vol(pct: int) -> None:
            state["volume_pct"] = pct

        def _toggle_mute() -> None:
            state["muted"] = not state["muted"]

        def _wifi_connect(ssid: str, password: str | None) -> bool:
            state["wifi_connected"] = (ssid, password)
            return True

        def _wifi_disconnect(dev: str) -> bool:
            state["wifi_disconnected"] = dev
            return True

        def _set_profile(prof: str) -> str:
            state["profile"] = prof
            return prof

        def _sni_activate(svc: str, path: str, x: int, y: int) -> bool:
            state["sni_activated"].append((svc, path, x, y))
            return True

        def _mpris_action(bus: str, act: str) -> bool:
            state["mpris_actions"].append((bus, act))
            if act == "PlayPause":
                state["mpris_status"] = "Paused" if state["mpris_status"] == "Playing" else "Playing"
            return True

        def _play_sound(ev: str) -> bool:
            state["sounds"].append(ev)
            return True

        def _on_quit() -> None:
            state["quit_called"] = True

        disp = bridge.BridgeProtocolDispatcher(
            get_audio=lambda: {
                "type": "audio",
                "volume_pct": state["volume_pct"],
                "muted": state["muted"],
                "sink_name": "Built-in Audio",
            },
            set_volume=_set_vol,
            toggle_mute=_toggle_mute,
            get_network=lambda: {
                "type": "network",
                "connected": True,
                "conn_type": "ethernet",
                "active_name": "enp2s0",
                "wifi": [{"ssid": "Home", "signal": 85, "in_use": False, "secured": True}],
            },
            wifi_connect=_wifi_connect,
            wifi_disconnect=_wifi_disconnect,
            get_power=lambda: {
                "type": "power",
                "has_battery": False,
                "on_ac": True,
                "battery_pct": 100,
                "charging": False,
                "profile": state["profile"],
            },
            set_power_profile=_set_profile,
            sni_registry=sni,
            sni_activate=_sni_activate,
            get_mpris=lambda: {
                "type": "mpris",
                "active": True,
                "bus_name": "org.mpris.MediaPlayer2.potplayer",
                "status": state["mpris_status"],
                "title": "Song",
                "artist": "Band",
            },
            mpris_action=_mpris_action,
            play_sound=_play_sound,
            notifications=notif_store,
            on_emit=emitted.append,
            on_quit=_on_quit,
        )
        notif_store.set_callbacks(on_notify=lambda ev: disp.emit_event(ev, force=True))
        return disp, state, emitted

    def test_dispatcher_handles_all_commands(self) -> None:
        disp, state, emitted = self._make_mock_dispatcher()

        # refresh emits all 5 domains
        evs = disp.handle_command({"cmd": "refresh"})
        self.assertEqual([e["type"] for e in evs], ["audio", "network", "power", "sni_items", "mpris"])

        # set_volume (clamps >100) + toggle_mute
        disp.handle_command({"cmd": "set_volume", "volume_pct": 140})
        self.assertEqual(state["volume_pct"], 100)
        self.assertEqual(emitted[-1]["volume_pct"], 100)

        disp.handle_command({"cmd": "toggle_mute"})
        self.assertTrue(state["muted"])
        self.assertTrue(emitted[-1]["muted"])

        # wifi_connect & wifi_disconnect
        disp.handle_command({"cmd": "wifi_connect", "ssid": "Home"})
        self.assertEqual(state["wifi_connected"], ("Home", None))
        disp.handle_command({"cmd": "wifi_disconnect", "device": "wlan0"})
        self.assertEqual(state["wifi_disconnected"], "wlan0")

        # set_power_profile
        disp.handle_command({"cmd": "set_power_profile", "profile": "performance"})
        self.assertEqual(state["profile"], "performance")
        self.assertEqual(emitted[-1]["profile"], "performance")

        # sni_activate
        disp.handle_command(
            {
                "cmd": "sni_activate",
                "service": "org.kde.StatusNotifierItem-100-1",
                "path": "/StatusNotifierItem",
                "x": 2410,
                "y": 1415,
            }
        )
        self.assertEqual(
            state["sni_activated"],
            [("org.kde.StatusNotifierItem-100-1", "/StatusNotifierItem", 2410, 1415)],
        )

        # mpris_action (valid + default bus_name + rejected invalid action)
        disp.handle_command({"cmd": "mpris_action", "bus_name": "", "action": "PlayPause"})
        self.assertEqual(state["mpris_actions"], [("org.mpris.MediaPlayer2.potplayer", "PlayPause")])
        self.assertEqual(emitted[-1]["status"], "Paused")

        with self.assertLogs(bridge.LOG, level="WARNING"):
            disp.handle_command(
                {"cmd": "mpris_action", "bus_name": "org.mpris.MediaPlayer2.potplayer", "action": "DropAll"}
            )
        self.assertEqual(len(state["mpris_actions"]), 1)

        # play_sound
        disp.handle_command({"cmd": "play_sound", "event": "audio-volume-change"})
        self.assertEqual(state["sounds"], ["audio-volume-change"])

        # quit
        disp.handle_command({"cmd": "quit"})
        self.assertTrue(disp.quit_requested)
        self.assertTrue(state["quit_called"])

    def test_dispatcher_resilience_and_poll_dedup(self) -> None:
        disp, state, emitted = self._make_mock_dispatcher()

        # Malformed / non-dict / unknown lines never raise
        self.assertEqual(disp.handle_line(""), [])
        with self.assertLogs(bridge.LOG, level="WARNING"):
            self.assertEqual(disp.handle_line("{bad json"), [])
            self.assertEqual(disp.handle_line("[1, 2, 3]"), [])
            self.assertEqual(disp.handle_line('{"cmd":"set_volume","volume_pct":"NaN_str"}'), [])
        self.assertEqual(disp.handle_line('{"cmd":"unknown_op"}'), [])

        # First poll emits all 5; unchanged second poll emits 0; changing audio emits only audio
        first = disp.emit_poll_updates()
        self.assertEqual(len(first), 5)
        second = disp.emit_poll_updates()
        self.assertEqual(second, [])

        state["volume_pct"] = 42
        third = disp.emit_poll_updates()
        self.assertEqual(len(third), 1)
        self.assertEqual(third[0]["type"], "audio")
        self.assertEqual(third[0]["volume_pct"], 42)
        self.assertEqual(emitted[-1]["volume_pct"], 42)

    def test_ndjson_socketpair_full_roundtrip(self) -> None:
        disp, state, _ = self._make_mock_dispatcher()
        peer_comp, peer_bridge = socket.socketpair()
        transport = bridge.NdjsonSocketTransport(peer_bridge)

        worker = threading.Thread(
            target=bridge.run_transport_loop,
            args=(transport, disp),
            kwargs={"send_initial_snapshot": True},
            daemon=True,
        )
        worker.start()

        try:
            # 1. Verify initial 5-domain snapshot over the wire
            initial = _read_ndjson_until(peer_comp, lambda items: len(items) >= 5)
            self.assertEqual([e["type"] for e in initial[:5]], ["audio", "network", "power", "sni_items", "mpris"])

            # 2. Send fragmented UTF-8 command + pipelined commands
            payload = (
                '{"cmd":"set_volume","volume_pct":70}\n'
                '{"cmd":"mpris_action","bus_name":"org.mpris.MediaPlayer2.potplayer","action":"Next"}\n'
                '{"cmd":"play_sound","event":"audio-volume-change"}\n'
            ).encode("utf-8")
            peer_comp.sendall(payload[:17])
            time.sleep(0.02)
            peer_comp.sendall(payload[17:])

            replies = _read_ndjson_until(peer_comp, lambda items: len(items) >= 2)
            self.assertEqual(replies[0]["type"], "audio")
            self.assertEqual(replies[0]["volume_pct"], 70)
            self.assertEqual(replies[1]["type"], "mpris")
            self.assertEqual(state["mpris_actions"], [("org.mpris.MediaPlayer2.potplayer", "Next")])

            # 3. Out-of-band D-Bus notification forwards immediately over NDJSON (UTF-8 CJK)
            disp.notifications.notify("Aero7", summary="系统通知", body="网络已连接", expire_timeout=-1)
            notif_msgs = _read_ndjson_until(
                peer_comp,
                lambda items: any(m.get("type") == "notification" for m in items),
            )
            notif = next(m for m in notif_msgs if m.get("type") == "notification")
            self.assertEqual(notif["summary"], "系统通知")
            self.assertEqual(notif["body"], "网络已连接")
            self.assertEqual(notif["timeout_ms"], 6000)

            # 4. Clean quit stops worker loop
            peer_comp.sendall(b'{"cmd":"quit"}\n')
            worker.join(timeout=2.0)
            self.assertFalse(worker.is_alive())
            self.assertTrue(disp.quit_requested)
            self.assertEqual(state["sounds"], ["audio-volume-change"])
        finally:
            transport.close()
            peer_comp.close()

    def test_system_backend_wpctl_nmcli_and_safe_wifi_disconnect(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            prof = Path(tmp) / "platform_profile"
            choices = Path(tmp) / "platform_profile_choices"
            prof.write_text("balanced\n", encoding="utf-8")
            choices.write_text("low-power balanced performance\n", encoding="utf-8")

            backend = bridge.SystemBridgeBackend(
                wpctl_bin="/usr/bin/wpctl",
                nmcli_bin="/usr/bin/nmcli",
                upower_bin="/usr/bin/upower",
                canberra_bin="/usr/bin/canberra-gtk-play",
                power_supply_dir=Path(tmp) / "ps",
                platform_profile_path=prof,
                platform_profile_choices_path=choices,
            )
            calls: list[list[str]] = []

            def _fake_run(argv: list[str], *, timeout_s: float = 4.0) -> tuple[int, str]:
                calls.append(list(argv))
                if argv[1:3] == ["get-volume", "@DEFAULT_AUDIO_SINK@"]:
                    return 0, "Volume: 0.72\n"
                if argv[1:3] == ["inspect", "@DEFAULT_AUDIO_SINK@"]:
                    return 0, '  * node.description = "HDMI Stereo"\n'
                if argv[-2:] == ["show", "--active"]:
                    # Ethernet only: wifi_disconnect("") must NOT disconnect enp2s0!
                    return 0, "enp2s0:802-3-ethernet:enp2s0:activated\nlo:loopback:lo:activated\n"
                return 0, ""

            with mock.patch.object(backend, "_run_cmd", side_effect=_fake_run):
                audio = backend.get_audio()
                self.assertEqual(
                    audio,
                    {"type": "audio", "volume_pct": 72, "muted": False, "sink_name": "HDMI Stereo"},
                )
                backend.set_volume(65)
                backend.toggle_mute()
                self.assertIn(["/usr/bin/wpctl", "set-volume", "-l", "1.0", "@DEFAULT_AUDIO_SINK@", "0.65"], calls)
                self.assertIn(["/usr/bin/wpctl", "set-mute", "@DEFAULT_AUDIO_SINK@", "toggle"], calls)

                # Safety check: empty wifi_disconnect refuses to touch ethernet enp2s0
                self.assertFalse(backend.wifi_disconnect(""))
                self.assertFalse(any("disconnect" in c for c in calls))

                # Explicit wifi_connect passes SSID cleanly without shell
                self.assertTrue(backend.wifi_connect("Home5G"))
                self.assertIn(["/usr/bin/nmcli", "device", "wifi", "connect", "Home5G"], calls)

            # ACPI platform_profile mapping (`power-saver` -> `low-power`)
            self.assertEqual(backend.set_power_profile("power-saver"), "power-saver")
            self.assertEqual(prof.read_text(encoding="utf-8").strip(), "low-power")

    def test_connect_unix_socket_retry_backoff_and_cancel(self) -> None:
        attempts = {"n": 0}

        class _FakeUnixSocket:
            def __init__(self, *_args: Any, **_kwargs: Any) -> None:
                self.closed = False

            def connect(self, _path: str) -> None:
                attempts["n"] += 1
                if attempts["n"] < 3:
                    raise FileNotFoundError("not bound yet")

            def close(self) -> None:
                self.closed = True

        with (
            mock.patch.object(bridge.socket, "AF_UNIX", 1, create=True),
            mock.patch.object(bridge.socket, "socket", side_effect=lambda *a, **kw: _FakeUnixSocket()),
        ):
            sock = bridge.connect_unix_socket(
                "/tmp/fake.sock",
                retry_timeout_s=2.0,
                initial_backoff_s=0.01,
                max_backoff_s=0.02,
            )
            self.assertIsInstance(sock, _FakeUnixSocket)
            self.assertEqual(attempts["n"], 3)

            # Cancelled immediately when stop_event is already set
            stop = threading.Event()
            stop.set()
            with self.assertRaises(InterruptedError):
                bridge.connect_unix_socket("/tmp/fake.sock", stop_event=stop)

    @unittest.skipUnless(hasattr(socket, "AF_UNIX"), "AF_UNIX unavailable on this platform")
    def test_unix_socket_connect_with_retry_backoff_and_roundtrip(self) -> None:
        disp, _state, _ = self._make_mock_dispatcher()
        with tempfile.TemporaryDirectory() as tmp:
            sock_path = os.path.join(tmp, "aero7-bridge.sock")
            server_ready = threading.Event()
            accepted_holder: list[socket.socket] = []

            def _delayed_server() -> None:
                # Delay bind to verify client retry backoff handles startup race
                time.sleep(0.12)
                srv = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
                try:
                    srv.bind(sock_path)
                    srv.listen(1)
                    server_ready.set()
                    srv.settimeout(3.0)
                    conn, _ = srv.accept()
                    accepted_holder.append(conn)
                finally:
                    srv.close()

            srv_thread = threading.Thread(target=_delayed_server, daemon=True)
            srv_thread.start()

            client_sock = bridge.connect_unix_socket(
                sock_path,
                retry_timeout_s=3.0,
                initial_backoff_s=0.02,
                max_backoff_s=0.1,
            )
            transport = bridge.NdjsonSocketTransport(client_sock)
            bridge_thread = threading.Thread(
                target=bridge.run_transport_loop,
                args=(transport, disp),
                kwargs={"send_initial_snapshot": False},
                daemon=True,
            )
            bridge_thread.start()
            srv_thread.join(timeout=3.0)

            self.assertTrue(server_ready.is_set())
            self.assertEqual(len(accepted_holder), 1)
            conn = accepted_holder[0]
            try:
                conn.sendall(b'{"cmd":"refresh"}\n')
                msgs = _read_ndjson_until(conn, lambda items: len(items) >= 5)
                self.assertEqual(
                    [m["type"] for m in msgs[:5]],
                    ["audio", "network", "power", "sni_items", "mpris"],
                )
                conn.sendall(b'{"cmd":"quit"}\n')
                bridge_thread.join(timeout=2.0)
                self.assertFalse(bridge_thread.is_alive())
            finally:
                transport.close()
                conn.close()

    def test_settings_changed_event_and_mpris_desktop_entry(self) -> None:
        ev = bridge.format_settings_event(
            {"glass-tint-color": "#74B8FC", "enable-blur": True}
        )
        self.assertEqual(ev["type"], "settings_changed")
        self.assertEqual(ev["values"]["glass-tint-color"], "#74B8FC")
        self.assertIs(ev["values"]["enable-blur"], True)

        mpris = bridge.parse_mpris_state(
            [
                {
                    "bus_name": "org.mpris.MediaPlayer2.potplayer",
                    "status": "Playing",
                    "title": "Aero7 Demo",
                    "artist": ["Studio"],
                    "desktop_entry": "potplayer-linux",
                }
            ]
        )
        self.assertEqual(mpris["desktop_entry"], "potplayer-linux")
        self.assertTrue(mpris["active"])

        # Dispatcher with get_settings includes settings_changed on emit_snapshot
        disp = bridge.BridgeProtocolDispatcher(
            get_audio=lambda: {"type": "audio", "volume_pct": 50, "muted": False, "sink_name": "HDMI"},
            get_network=lambda: {"type": "network", "connected": True, "conn_type": "ethernet", "active_name": "eth0", "wifi": []},
            get_power=lambda: {"type": "power", "has_battery": False, "on_ac": True, "battery_pct": 100, "charging": False, "profile": "balanced"},
            get_mpris=lambda: {"type": "mpris", "active": False},
            get_settings=lambda: bridge.format_settings_event({"enable-blur": True}),
        )
        snap = disp.emit_snapshot(force=True)
        self.assertEqual(snap[-1]["type"], "settings_changed")
        self.assertIs(snap[-1]["values"]["enable-blur"], True)


class TestAudioVuMonitoring(unittest.TestCase):
    @staticmethod
    def _make_pcm_chunk(sample_val: int, count: int = 640) -> bytes:
        return struct.pack(f"<{count}h", *([sample_val] * count))

    def test_compute_pcm16_peak_values_and_edge_cases(self) -> None:
        self.assertEqual(bridge.compute_pcm16_peak(b""), 0.0)
        self.assertEqual(bridge.compute_pcm16_peak(b"\x7f"), 0.0)
        self.assertEqual(bridge.compute_pcm16_peak(b"\x00\x00" * 640), 0.0)

        # Half-scale constant -> exact 0.5
        half_pcm = self._make_pcm_chunk(16384, 640)
        self.assertAlmostEqual(bridge.compute_pcm16_peak(half_pcm), 0.5, places=6)

        # Odd trailing byte is ignored cleanly without raising
        self.assertAlmostEqual(bridge.compute_pcm16_peak(half_pcm + b"\xff"), 0.5, places=6)

        # Full-scale negative & positive
        self.assertEqual(bridge.compute_pcm16_peak(self._make_pcm_chunk(-32768, 64)), 1.0)
        pos_full = bridge.compute_pcm16_peak(self._make_pcm_chunk(32767, 64))
        self.assertGreater(pos_full, 0.9999)
        self.assertLessEqual(pos_full, 1.0)

        # Full-scale 400Hz sine wave @ 8kHz (640 samples = 80ms) -> RMS ~ 1/sqrt(2) = 0.7071
        sine_samples = [
            int(round(32767 * math.sin(2.0 * math.pi * 400.0 * i / 8000.0)))
            for i in range(640)
        ]
        sine_pcm = struct.pack("<640h", *sine_samples)
        self.assertAlmostEqual(bridge.compute_pcm16_peak(sine_pcm), math.sqrt(0.5), places=3)

        # Strictly monotonic across quiet < medium < loud
        quiet = bridge.compute_pcm16_peak(self._make_pcm_chunk(2000, 128))
        med = bridge.compute_pcm16_peak(self._make_pcm_chunk(12000, 128))
        loud = bridge.compute_pcm16_peak(self._make_pcm_chunk(28000, 128))
        self.assertTrue(0.0 < quiet < med < loud <= 1.0)

    def test_build_vu_capture_commands_discovery(self) -> None:
        with mock.patch.object(
            bridge.shutil,
            "which",
            side_effect=lambda name: f"/usr/bin/{name}" if name in ("pw-cat", "parec") else None,
        ):
            cmds = bridge.build_vu_capture_commands()
        self.assertEqual(len(cmds), 2)
        self.assertEqual(
            cmds[0],
            [
                "/usr/bin/pw-cat",
                "--record",
                "--target",
                "@DEFAULT_AUDIO_SINK@",
                "--format",
                "s16",
                "--rate",
                "8000",
                "--channels",
                "1",
                "-",
            ],
        )
        self.assertEqual(
            cmds[1],
            [
                "/usr/bin/parec",
                "--format=s16le",
                "--rate=8000",
                "--channels=1",
                "-d",
                "@DEFAULT_SINK@.monitor",
            ],
        )

        with mock.patch.object(bridge.shutil, "which", return_value=None):
            self.assertEqual(bridge.build_vu_capture_commands(), [])

    def test_vu_monitor_delta_threshold_decay_and_zero_overhead_when_disabled(self) -> None:
        spawned: list[Any] = []
        emitted: list[dict[str, Any]] = []
        done_ev = threading.Event()

        class _QueuedStdout:
            def __init__(self, chunks: list[bytes]) -> None:
                self._q: queue.Queue[bytes] = queue.Queue()
                for c in chunks:
                    self._q.put(c)
                self._q.put(b"")
                self.closed = False

            def read(self, _n: int) -> bytes:
                if self.closed:
                    return b""
                item = self._q.get()
                return item

            def close(self) -> None:
                self.closed = True
                self._q.put(b"")

        class _FakeProc:
            def __init__(self, chunks: list[bytes]) -> None:
                self.stdout = _QueuedStdout(chunks)
                self.terminated = False
                self.killed = False
                self.waited = 0
                self._rc: int | None = None

            def poll(self) -> int | None:
                return self._rc

            def terminate(self) -> None:
                self.terminated = True
                self._rc = -15
                self.stdout.close()

            def kill(self) -> None:
                self.killed = True
                self._rc = -9
                self.stdout.close()

            def wait(self, timeout: float | None = None) -> int:
                _ = timeout
                self.waited += 1
                if self._rc is None:
                    self._rc = 0
                return self._rc

        # Sequence: silence -> 0.50 (emit) -> 0.506 (<0.015 skip) -> 0.010 (>=0.015 emit) -> 0.0 (decay emit!)
        chunks = [
            self._make_pcm_chunk(0, 640),
            self._make_pcm_chunk(16384, 640),
            self._make_pcm_chunk(16580, 640),
            self._make_pcm_chunk(328, 640),
            self._make_pcm_chunk(0, 640),
        ]

        def _fake_popen(_cmd: list[str], **_kw: Any) -> Any:
            proc = _FakeProc(chunks)
            spawned.append(proc)
            return proc

        def _on_peak(ev: dict[str, Any]) -> None:
            emitted.append(ev)
            if len(emitted) >= 3:
                done_ev.set()

        mon = bridge.AudioVuMonitor(
            on_peak=_on_peak,
            command_resolver=lambda: [["/usr/bin/pw-cat", "--record"]],
            popen_factory=_fake_popen,
            chunk_bytes=1280,
            delta_threshold=0.015,
            min_emit_interval_s=0.0,
        )
        # Disabled by default -> zero spawns, zero threads
        self.assertFalse(mon.enabled)
        self.assertEqual(spawned, [])
        self.assertIsNone(mon._thread)

        mon.set_enabled(True)
        self.assertTrue(mon.enabled)
        self.assertTrue(done_ev.wait(timeout=2.0), f"Expected 3 audio_peak events, got {emitted}")

        mon.set_enabled(False)
        self.assertFalse(mon.enabled)
        self.assertEqual(len(spawned), 1)
        self.assertGreaterEqual(spawned[0].waited, 1)

        peaks = [e["peak"] for e in emitted]
        self.assertEqual(len(peaks), 3)
        self.assertAlmostEqual(peaks[0], 0.5, places=3)
        self.assertAlmostEqual(peaks[1], 0.01, places=3)
        self.assertEqual(peaks[2], 0.0)
        for ev in emitted:
            self.assertEqual(ev["event"], "audio_peak")
            self.assertEqual(ev["type"], "audio_peak")

    def test_vu_monitor_force_kill_fallback_and_real_subprocess_zero_zombie_cleanup(self) -> None:
        # 1. Verify TimeoutExpired on terminate() escalates to kill() + wait()
        class _StubbornProc:
            def __init__(self) -> None:
                self.stdout = io.BytesIO(b"")
                self.terminated = False
                self.killed = False
                self.wait_calls = 0

            def poll(self) -> int | None:
                return None if not self.killed else -9

            def terminate(self) -> None:
                self.terminated = True

            def kill(self) -> None:
                self.killed = True

            def wait(self, timeout: float | None = None) -> int:
                self.wait_calls += 1
                if self.wait_calls == 1:
                    raise subprocess.TimeoutExpired(cmd=["pw-cat"], timeout=timeout or 0.5)
                return -9

        stubborn = _StubbornProc()
        bridge.AudioVuMonitor._terminate_and_reap(stubborn)  # type: ignore[arg-type]
        self.assertTrue(stubborn.terminated)
        self.assertTrue(stubborn.killed)
        self.assertEqual(stubborn.wait_calls, 2)

        # 2. Real child subprocess over full NDJSON socketpair roundtrip: enable -> audio_peak -> disable/quit -> reaped!
        helper_code = (
            "import struct, sys, time\n"
            "chunk = struct.pack('<640h', *([16384] * 640))\n"
            "out = sys.stdout.buffer\n"
            "while True:\n"
            "    try:\n"
            "        out.write(chunk)\n"
            "        out.flush()\n"
            "        time.sleep(0.05)\n"
            "    except (BrokenPipeError, OSError):\n"
            "        break\n"
        )
        real_procs: list[subprocess.Popen[bytes]] = []

        def _real_popen(cmd: list[str], **kw: Any) -> subprocess.Popen[bytes]:
            p = subprocess.Popen(cmd, **kw)
            real_procs.append(p)
            return p

        mon = bridge.AudioVuMonitor(
            command_resolver=lambda: [[sys.executable, "-u", "-c", helper_code]],
            popen_factory=_real_popen,
            chunk_bytes=1280,
            delta_threshold=0.015,
            min_emit_interval_s=0.0,
        )
        disp = bridge.BridgeProtocolDispatcher(
            set_vu_monitoring=mon.set_enabled,
        )
        mon.set_callback(lambda ev: disp.emit_event(ev, force=True))

        peer_comp, peer_bridge = socket.socketpair()
        transport = bridge.NdjsonSocketTransport(peer_bridge)
        worker = threading.Thread(
            target=bridge.run_transport_loop,
            args=(transport, disp),
            kwargs={"send_initial_snapshot": False},
            daemon=True,
        )
        worker.start()
        try:
            # Invalid payload logged & ignored without spawning
            with self.assertLogs(bridge.LOG, level="WARNING"):
                disp.handle_command({"cmd": "set_vu_monitoring", "enabled": "invalid_bool"})
            self.assertEqual(real_procs, [])

            # Enable VU monitoring over NDJSON socketpair -> receive real audio_peak ~ 0.5
            peer_comp.sendall(b'{"cmd":"set_vu_monitoring","enabled":true}\n')
            msgs = _read_ndjson_until(
                peer_comp,
                lambda items: any(m.get("event") == "audio_peak" and m.get("peak", 0.0) > 0.4 for m in items),
                timeout_s=4.0,
            )
            vu_evs = [m for m in msgs if m.get("event") == "audio_peak"]
            self.assertTrue(vu_evs, f"Expected audio_peak NDJSON event, got {msgs}")
            self.assertAlmostEqual(vu_evs[0]["peak"], 0.5, places=3)
            self.assertEqual(len(real_procs), 1)

            # Disable VU monitoring -> child immediately terminated & reaped + decay-to-zero emitted
            peer_comp.sendall(b'{"cmd":"set_vu_monitoring","enabled":false}\n')
            decay_msgs = _read_ndjson_until(
                peer_comp,
                lambda items: any(m.get("event") == "audio_peak" and m.get("peak") == 0.0 for m in items),
                timeout_s=3.0,
            )
            self.assertTrue(
                any(m.get("event") == "audio_peak" and m.get("peak") == 0.0 for m in decay_msgs),
                f"Expected zero-decay event on disable, got {decay_msgs}",
            )
            self.assertIsNotNone(real_procs[0].poll(), "Child VU subprocess must be terminated & reaped")

            # Re-enable, then send `quit` -> must terminate & reap child on bridge exit too!
            peer_comp.sendall(b'{"cmd":"set_vu_monitoring","enabled":true}\n')
            _read_ndjson_until(
                peer_comp,
                lambda items: any(m.get("event") == "audio_peak" and m.get("peak", 0.0) > 0.4 for m in items),
                timeout_s=4.0,
            )
            self.assertEqual(len(real_procs), 2)
            peer_comp.sendall(b'{"cmd":"quit"}\n')
            worker.join(timeout=3.0)
            self.assertFalse(worker.is_alive())
            self.assertIsNotNone(real_procs[1].poll(), "Child VU subprocess must be reaped on quit")
        finally:
            mon.stop()
            transport.close()
            peer_comp.close()


if __name__ == "__main__":
    unittest.main(verbosity=2)
