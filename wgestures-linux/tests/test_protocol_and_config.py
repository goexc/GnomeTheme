"""M5.1 Frozen Contracts 1–4 & Cross-Track Config/Schema Alignment Tests.

Verifies:
- Contract 1 NDJSON framing, 8192-byte limit, C protocol.h <-> Python bitmask parity
- Contract 4 config.json & gestures.json defaults, completion, atomic LF writes, corrupt recovery
- Exact 1:1 parity between daemon/defaults.py and ui/config_store.py default presets (zh-CN & en)
- All 12 command schema round-trips across both daemon registry and UI config_store
- Native JSON backup export/import (merge + replace) and strict .wg2/.wgb rejection (Lock L4)
- Autostart fallback generation & cleanup under isolated XDG_CONFIG_HOME
"""

from __future__ import annotations

import json
import os
import re
import sys
import tempfile
import unittest
from pathlib import Path

WG_ROOT = Path(__file__).resolve().parent.parent
for _sub in ("daemon", "ui"):
    _p = str(WG_ROOT / _sub)
    if _p not in sys.path:
        sys.path.insert(0, _p)

from wgestures_daemon.commands import list_command_types, validate_command_dict
from wgestures_daemon.config import (
    ConfigStore as DaemonConfigStore,
    default_config as daemon_default_config,
    validate_config,
    validate_gestures,
)
from wgestures_daemon.defaults import build_default_gestures
from wgestures_daemon.gesture_model import (
    GestureIntent,
    GestureModifier,
    TriggerButton,
    find_gesture_conflicts,
)
from wgestures_daemon.inputd_client import (
    MAX_FRAME_BYTES,
    InputdClient,
    MockInputdTransport,
    decode_ndjson_line,
    encode_ndjson,
)
from wgestures_ui.config_store import (
    ALL_COMMAND_TYPES,
    ConfigStore as UiConfigStore,
    default_command_for_type,
    default_config as ui_default_config,
    default_gestures as ui_default_gestures,
    normalize_command as ui_normalize_command,
)


class TestContract1ProtocolAlignment(unittest.TestCase):
    """Verify Contract 1 NDJSON codec and C <-> Python bitmask enum parity."""

    def test_c_protocol_header_bitmasks_match_python_enums(self) -> None:
        header = (WG_ROOT / "inputd" / "src" / "protocol.h").read_text(encoding="utf-8")

        def _extract_define_or_enum(name: str) -> int:
            m = re.search(rf"\b{name}\s*=\s*(0x[0-9A-Fa-f]+|\d+)", header)
            if not m:
                m = re.search(rf"#define\s+{name}\s+(0x[0-9A-Fa-f]+|\d+)", header)
            self.assertIsNotNone(m, f"Missing constant {name} in inputd/src/protocol.h")
            assert m is not None
            return int(m.group(1), 0)

        self.assertEqual(_extract_define_or_enum("WG_TRIG_NONE"), int(TriggerButton.NONE))
        self.assertEqual(_extract_define_or_enum("WG_TRIG_RIGHT"), int(TriggerButton.RIGHT))
        self.assertEqual(_extract_define_or_enum("WG_TRIG_MIDDLE"), int(TriggerButton.MIDDLE))
        self.assertEqual(_extract_define_or_enum("WG_TRIG_X1"), int(TriggerButton.X1))
        self.assertEqual(_extract_define_or_enum("WG_TRIG_X2"), int(TriggerButton.X2))
        self.assertEqual(_extract_define_or_enum("WG_TRIG_SUPER"), int(TriggerButton.SUPER))

        self.assertEqual(_extract_define_or_enum("WG_MOD_NONE"), int(GestureModifier.NONE))
        self.assertEqual(_extract_define_or_enum("WG_MOD_WHEEL_UP"), int(GestureModifier.WHEEL_UP))
        self.assertEqual(_extract_define_or_enum("WG_MOD_WHEEL_DOWN"), int(GestureModifier.WHEEL_DOWN))
        self.assertEqual(_extract_define_or_enum("WG_MOD_MIDDLE"), int(GestureModifier.MIDDLE))
        self.assertEqual(_extract_define_or_enum("WG_MOD_LEFT"), int(GestureModifier.LEFT))
        self.assertEqual(_extract_define_or_enum("WG_MOD_RIGHT"), int(GestureModifier.RIGHT))
        self.assertEqual(_extract_define_or_enum("WG_MOD_X1"), int(GestureModifier.X1))
        self.assertEqual(_extract_define_or_enum("WG_MOD_X2"), int(GestureModifier.X2))

        self.assertEqual(_extract_define_or_enum("WG_PROTO_MAX_LINE"), MAX_FRAME_BYTES)

    def test_ndjson_roundtrip_all_contract1_frames(self) -> None:
        frames = [
            {"type": "hello", "version": 1},
            {
                "type": "config",
                "trigger_mask": 31,
                "enable_super_trigger": True,
                "initial_valid_move": 5,
                "initial_stay_timeout": True,
                "initial_stay_timeout_ms": 200,
                "stay_timeout": False,
                "stay_timeout_ms": 500,
                "perform_normal_on_timeout": False,
                "left_handed": False,
                "pause_hotkey": {"mods": ["ctrl", "alt", "shift"], "key": "W"},
            },
            {"type": "state", "paused": False, "passthrough": True, "reason": "locked"},
            {"type": "gesture_cancel", "replay_normal": True},
            {
                "type": "inject_keys",
                "steps": [
                    {"op": "down", "code": 29},
                    {"op": "tap", "code": 46},
                    {"op": "sleep", "ms": 20},
                    {"op": "up", "code": 29},
                ],
            },
            {"type": "inject_mouse", "op": "click", "btn": 1, "delta": 0},
            {"type": "ping", "seq": 42},
            {"type": "hello_ack", "version": 1, "devices": [{"path": "/dev/input/event4", "name": "Mouse", "has_x1": True, "has_x2": True}]},
            {"type": "trigger_down", "btn": 1, "ts": 1734076800123},
            {"type": "gesture_start", "btn": 1, "dist": 6, "ts": 1734076800130},
            {"type": "modifier", "btn": 1, "mod": 1, "ts": 1734076800180},
            {"type": "trigger_up", "btn": 1, "was_gesture": True, "ts": 1734076800250},
            {"type": "stay_timeout", "kind": "initial", "btn": 1, "ts": 1734076800323},
            {"type": "hotkey_pause", "ts": 1734076800400},
            {"type": "tray_toggle", "ts": 1734076800450},
            {"type": "pong", "seq": 42},
        ]
        for msg in frames:
            raw = encode_ndjson(msg)
            self.assertTrue(raw.endswith(b"\n"))
            self.assertNotIn(b"\r", raw)
            self.assertEqual(raw.count(b"\n"), 1)
            self.assertEqual(decode_ndjson_line(raw), msg)

    def test_ndjson_oversized_and_malformed_rejection(self) -> None:
        oversized = {"type": "ping", "pad": "x" * MAX_FRAME_BYTES}
        with self.assertRaises(ValueError):
            encode_ndjson(oversized)
        self.assertIsNone(decode_ndjson_line(b""))
        self.assertIsNone(decode_ndjson_line(b"   \n"))
        self.assertIsNone(decode_ndjson_line(b"{broken json\n"))
        self.assertIsNone(decode_ndjson_line(b"[1,2,3]\n"))
        self.assertIsNone(decode_ndjson_line(b"x" * (MAX_FRAME_BYTES + 10) + b"\n"))

    def test_inputd_client_inject_keys_chunking_and_state_dedup(self) -> None:
        transport = MockInputdTransport()
        client = InputdClient(transport=transport)
        self.assertTrue(client.connect())
        transport.sent_messages.clear()

        # State dedup suppresses identical state unless force=True
        self.assertTrue(client.send_state(paused=False, passthrough=True, reason="fullscreen"))
        self.assertTrue(client.send_state(paused=False, passthrough=True, reason="fullscreen"))
        self.assertEqual(len(transport.sent_messages), 1)
        self.assertTrue(client.send_state(paused=False, passthrough=True, reason="fullscreen", force=True))
        self.assertEqual(len(transport.sent_messages), 2)

        # Large step list gets chunked under 8192 bytes per frame
        transport.sent_messages.clear()
        steps = [{"op": "tap", "code": 30} for _ in range(260)]
        self.assertTrue(client.send_inject_keys(steps))
        self.assertEqual(len(transport.sent_messages), 3)
        self.assertEqual(sum(len(m["steps"]) for m in transport.sent_messages), 260)


class TestContract4ConfigAndDefaultsParity(unittest.TestCase):
    """Verify exact daemon <-> UI parity on config.json, gestures.json, and all 12 commands."""

    def test_daemon_and_ui_default_config_are_identical(self) -> None:
        d_cfg = daemon_default_config()
        u_cfg = ui_default_config()
        self.assertEqual(d_cfg, u_cfg)
        self.assertEqual(len(d_cfg), 24)
        self.assertEqual(len(d_cfg["view"]), 11)

    def test_daemon_and_ui_default_gestures_are_identical_both_languages(self) -> None:
        for lang in ("zh-CN", "en"):
            d_ges = build_default_gestures(lang)
            u_ges = ui_default_gestures(lang)
            self.assertEqual(
                d_ges,
                u_ges,
                f"Default gestures mismatch between daemon/defaults.py and ui/config_store.py ({lang})",
            )
            self.assertEqual(len(d_ges["global"]["intents"]), 46)
            self.assertEqual(len(d_ges["apps"]), 3)
            intents = [GestureIntent.from_dict(it) for it in d_ges["global"]["intents"]]
            self.assertEqual(find_gesture_conflicts(intents), [])

    def test_all_12_command_schemas_roundtrip_daemon_and_ui(self) -> None:
        self.assertEqual(set(list_command_types()), set(ALL_COMMAND_TYPES))
        self.assertEqual(len(ALL_COMMAND_TYPES), 12)

        samples = [
            {"type": "hotkey", "mods": ["ctrl", "shift"], "keys": ["T"]},
            {"type": "send_text", "text": "^v{sleep 50}你好{enter}"},
            {"type": "window_control", "op": "toggle_top_most"},
            {"type": "task_switcher"},
            {"type": "audio_volume", "delta": 6},
            {"type": "web_search", "engine_name": "Bing", "url_template": "https://www.bing.com/search?q={0}", "browser_cmd": ""},
            {"type": "goto_url", "url": "https://almalinux.org"},
            {"type": "open_file", "path": "/usr/share/applications/org.gnome.Nautilus.desktop"},
            {"type": "cmd", "code": "# Test\necho $WG_PROCID", "show_window": True, "auto_working_dir": True},
            {
                "type": "lua_script",
                "init_script": "x = 1",
                "script": "return x + 1",
                "handle_modifiers": True,
                "on_recognized": "x = 2",
                "on_modifier": "x = x + Modifier",
                "on_ended": "WG.ReportStatus(tostring(x))",
            },
            {"type": "pause"},
            {"type": "do_nothing"},
        ]
        for sample in samples:
            self.assertEqual(validate_command_dict(sample), sample)
            self.assertEqual(ui_normalize_command(sample), sample)

        # Unknown command type gracefully degrades to do_nothing in both layers
        self.assertEqual(ui_normalize_command({"type": "unknown_xyz"}), {"type": "do_nothing"})
        for ctype in ALL_COMMAND_TYPES:
            default_cmd = default_command_for_type(ctype)
            self.assertEqual(validate_command_dict(default_cmd)["type"], ctype)

    def test_daemon_and_ui_config_store_interop_and_backup_import_export(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            tmp_path = Path(tmp)
            d_store = DaemonConfigStore(config_dir=tmp_path)
            cfg, ges = d_store.load(create_missing=True)
            self.assertEqual(cfg["schema_version"], 1)
            self.assertEqual(ges["schema_version"], 1)

            # UI store reads daemon-written files seamlessly
            u_store = UiConfigStore(config_dir=tmp_path)
            u_cfg, u_ges = u_store.load()
            self.assertEqual(u_cfg, cfg)
            self.assertEqual(u_ges, ges)

            # Export native JSON backup
            backup_file = tmp_path / "backup.json"
            u_store.config["language"] = "en"
            u_store.gestures["global"]["intents"].append({
                "id": "custom-1",
                "name": "Custom",
                "gesture": {"button": 2, "dirs": [0, 4], "modifier": 0},
                "execute_on_modifier": False,
                "command": {"type": "goto_url", "url": "https://example.org"},
            })
            u_store.export_native_json(backup_file)
            self.assertNotIn(b"\r\n", backup_file.read_bytes())

            # Import merge into a fresh store preserves existing & adds custom
            tmp2 = tmp_path / "store2"
            u_store2 = UiConfigStore(config_dir=tmp2)
            u_store2.load()
            before_count = len(u_store2.gestures["global"]["intents"])
            u_store2.import_native_json(backup_file, mode="merge", notify=False)
            self.assertEqual(len(u_store2.gestures["global"]["intents"]), before_count + 1)

            # Import replace restores exported language & intents
            u_store2.import_native_json(backup_file, mode="replace", notify=False)
            self.assertEqual(u_store2.config["language"], "en")

            # Strict Architecture Lock L4: reject legacy Windows .wg2 / .wgb files
            for bad_ext in (".wg2", ".wgb"):
                legacy = tmp_path / f"legacy{bad_ext}"
                legacy.write_text("{}", encoding="utf-8")
                with self.assertRaises(ValueError):
                    u_store2.import_native_json(legacy, mode="merge", notify=False)

    def test_partial_config_completion_and_corrupt_recovery(self) -> None:
        normalized = validate_config({
            "language": "en_GB.UTF-8",
            "initial_valid_move": -5,
            "effective_move": 999,
            "view": {"main_path_color": "not-a-color", "path_width": 99.0},
        })
        self.assertEqual(normalized["language"], "en")
        self.assertEqual(normalized["initial_valid_move"], 1)
        self.assertEqual(normalized["effective_move"], 300)
        self.assertEqual(normalized["view"]["main_path_color"], "#27D9F8")
        self.assertEqual(normalized["view"]["path_width"], 20.0)

        g_norm = validate_gestures({"global": {"enabled": True, "intents": "bad"}}, lang="en")
        self.assertEqual(g_norm["global"]["intents"], [])
        self.assertEqual(len(g_norm["apps"]), 3)

    def test_sync_autostart_xdg_fallback_in_isolated_config_dir(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            old_xdg = os.environ.get("XDG_CONFIG_HOME")
            os.environ["XDG_CONFIG_HOME"] = tmp
            try:
                u_store = UiConfigStore(config_dir=Path(tmp) / "wgestures-linux")
                u_store.sync_autostart(True)
                desktop = Path(tmp) / "autostart" / "wgestures-linux.desktop"
                self.assertTrue(desktop.is_file())
                raw = desktop.read_bytes()
                self.assertNotIn(b"\r\n", raw)
                text = raw.decode("utf-8")
                self.assertNotIn("@WGESTURES_DAEMON_BIN@", text)
                self.assertNotIn("@WGESTURES_ICON@", text)
                self.assertIn("Exec=", text)

                u_store.sync_autostart(False)
                self.assertFalse(desktop.exists())
            finally:
                if old_xdg is None:
                    os.environ.pop("XDG_CONFIG_HOME", None)
                else:
                    os.environ["XDG_CONFIG_HOME"] = old_xdg


if __name__ == "__main__":
    unittest.main()
