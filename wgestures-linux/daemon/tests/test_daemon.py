"""Built-in self-test suite for wgestures-daemon (Track C).

Uses only Python stdlib + MockInputdTransport + MockShellClient so it runs cleanly
both on headless Windows/Linux dev hosts and on AlmaLinux 10.3 (with real liblua-5.4.so).
"""

from __future__ import annotations

import ast
import json
import os
from pathlib import Path
import py_compile
import socket
import sys
import tempfile
import threading
import time
import unittest
from unittest import mock

DAEMON_ROOT = Path(__file__).resolve().parent.parent
if str(DAEMON_ROOT) not in sys.path:
    sys.path.insert(0, str(DAEMON_ROOT))

from wgestures_daemon.app import WGesturesDaemon
from wgestures_daemon.commands import (
    ChangeAudioVolumeCommand,
    CmdCommand,
    DoNothingCommand,
    GestureContext,
    GotoUrlCommand,
    HotKeyCommand,
    OpenFileCommand,
    PauseWGesturesCommand,
    ScriptCommand,
    SendTextCommand,
    TaskSwitcherCommand,
    WebSearchCommand,
    WindowControlCommand,
    create_command,
    list_command_types,
    validate_command_dict,
)
from wgestures_daemon.commands.audio_volume import parse_wpctl_volume
from wgestures_daemon.commands.cmd import (
    build_wg_env,
    extract_cmd_description,
    resolve_working_directory,
)
from wgestures_daemon.commands.web_search import format_search_url
from wgestures_daemon.config import ConfigStore, default_config, validate_config
from wgestures_daemon.context_matcher import ContextMatcher, WindowContext
from wgestures_daemon.defaults import build_default_gestures
from wgestures_daemon.gesture_model import (
    Gesture,
    GestureDir,
    GestureIntent,
    GestureModifier,
    TriggerButton,
    check_gesture_conflict,
    find_gesture_conflicts,
)
from wgestures_daemon.gesture_parser import GestureParser, vector_to_direction
from wgestures_daemon.i18n import TRANSLATIONS, tr, verify_key_parity
from wgestures_daemon.inputd_client import (
    InputdClient,
    MockInputdTransport,
    decode_ndjson_line,
    encode_ndjson,
)
from wgestures_daemon.key_map import (
    KEY_C,
    KEY_ENTER,
    KEY_LEFTALT,
    KEY_LEFTCTRL,
    KEY_LEFTMETA,
    KEY_LEFTSHIFT,
    KEY_PLAYPAUSE,
    KEY_TAB,
    KEY_V,
    KeyStepsToken,
    PasteTextToken,
    SleepToken,
    build_hotkey_steps,
    tokenize_send_text,
)
from wgestures_daemon.lua_runtime import LuaSandbox, LuaTimeoutError, is_lua54_available
from wgestures_daemon.shell_client import (
    GioShellClient,
    MockShellClient,
    UnixShellBridgeClient,
    create_default_shell_client,
    resolve_compositor_shell_socket,
)


class _DummyServices:
    """Minimal DaemonServices harness for direct command unit tests."""

    def __init__(self, lang: str = "zh-CN") -> None:
        self.transport = MockInputdTransport()
        self.inputd = InputdClient(transport=self.transport)
        self.inputd.connect()
        self.transport.sent_messages.clear()
        self.shell = MockShellClient()
        self.language = lang
        self._paused = False
        self.status_reports: list[str] = []
        self.search_box_requests: list[tuple[str, str, str]] = []

    def is_paused(self) -> bool:
        return self._paused

    def set_paused(self, paused: bool) -> None:
        self._paused = bool(paused)

    def report_status(self, text: str) -> None:
        self.status_reports.append(text)

    def emit_open_search_box(self, engine_name: str, url_template: str, browser_cmd: str) -> None:
        self.search_box_requests.append((engine_name, url_template, browser_cmd))

    def activate_window(self, win_id: int) -> bool:
        return self.shell.window_action(win_id, "activate")


class TestStaticIntegrity(unittest.TestCase):
    """Verify Track C DoD static rules: py_compile, zero pip deps, Unix LF, i18n parity."""

    def test_all_python_files_compile_and_stdlib_only(self) -> None:
        stdlib_names = set(sys.stdlib_module_names) | {"gi", "wgestures_daemon"}
        py_files = list(DAEMON_ROOT.rglob("*.py")) + [DAEMON_ROOT / "bin" / "wgestures-daemon"]
        self.assertGreaterEqual(len(py_files), 25)

        for path in py_files:
            # Compile check
            py_compile.compile(str(path), doraise=True)

            # Pure Unix LF check
            raw = path.read_bytes()
            self.assertNotIn(b"\r\n", raw, f"CRLF detected in {path}")

            # AST zero third-party import check
            tree = ast.parse(raw.decode("utf-8"), filename=str(path))
            for node in ast.walk(tree):
                if isinstance(node, ast.Import):
                    for alias in node.names:
                        top = alias.name.split(".")[0]
                        self.assertIn(top, stdlib_names, f"Forbidden import {top!r} in {path}")
                elif isinstance(node, ast.ImportFrom):
                    if node.level == 0 and node.module:
                        top = node.module.split(".")[0]
                        self.assertIn(top, stdlib_names, f"Forbidden import-from {top!r} in {path}")

    def test_service_template_unix_lf(self) -> None:
        svc = DAEMON_ROOT / "wgestures-daemon.service.in"
        raw = svc.read_bytes()
        self.assertNotIn(b"\r\n", raw)
        self.assertIn(b"@DAEMON_EXEC@", raw)

    def test_i18n_100_percent_key_parity_and_non_empty(self) -> None:
        missing_en, missing_zh = verify_key_parity()
        self.assertEqual(missing_en, set(), f"Missing in en: {missing_en}")
        self.assertEqual(missing_zh, set(), f"Missing in zh-CN: {missing_zh}")
        for lang, table in TRANSLATIONS.items():
            for k, v in table.items():
                self.assertTrue(v.strip(), f"Empty translation for {lang}:{k}")


class TestConfigAndDefaults(unittest.TestCase):
    """Verify Contract 4 config/gestures persistence, defaults, and schema validation."""

    def test_default_gestures_conflict_free_both_languages(self) -> None:
        for lang in ("zh-CN", "en"):
            g = build_default_gestures(lang)
            self.assertEqual(g["schema_version"], 1)
            intents = [GestureIntent.from_dict(it) for it in g["global"]["intents"]]
            self.assertGreaterEqual(len(intents), 44)
            conflicts = find_gesture_conflicts(intents)
            self.assertEqual(conflicts, [], f"Conflicts in default gestures ({lang}): {conflicts}")
            for intent in intents:
                self.assertTrue(intent.gesture.is_valid(), f"Invalid gesture: {intent}")
                cmd = create_command(intent.command)
                self.assertEqual(cmd.to_dict()["type"], intent.command["type"])

    def test_config_store_atomic_load_validate_and_corrupt_recovery(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            store = ConfigStore(config_dir=tmp)
            cfg, gestures = store.load(create_missing=True)
            self.assertEqual(cfg["schema_version"], 1)
            self.assertTrue(store.config_path.exists())
            self.assertTrue(store.gestures_path.exists())
            self.assertNotIn(b"\r\n", store.config_path.read_bytes())
            self.assertNotIn(b"\r\n", store.gestures_path.read_bytes())

            # Partial / out-of-range config completion
            partial = {"language": "en_US.UTF-8", "effective_move": 9999, "view": {"main_path_color": "invalid"}}
            validated = validate_config(partial)
            self.assertEqual(validated["language"], "en")
            self.assertEqual(validated["effective_move"], 300)
            self.assertEqual(validated["view"]["main_path_color"], "#27D9F8")

            # Corrupt JSON recovery
            store.config_path.write_text("{not valid json", encoding="utf-8")
            recovered_cfg, _ = store.load(create_missing=True)
            self.assertEqual(recovered_cfg["schema_version"], 1)
            backups = list(Path(tmp).glob("config.json.corrupt.*"))
            self.assertEqual(len(backups), 1)

    def test_inputd_and_hotzone_payload_builders(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            store = ConfigStore(config_dir=tmp)
            store.load(create_missing=True)
            store.config["enable_super_trigger"] = True
            store.config["override_gnome_top_left_corner"] = True
            icfg = store.build_inputd_config(left_handed=True)
            self.assertEqual(icfg["type"], "config")
            self.assertEqual(icfg["trigger_mask"], 31)
            self.assertTrue(icfg["left_handed"])
            hz = store.build_hotzone_config()
            self.assertTrue(hz["override_gnome_top_left"])
            self.assertEqual(hz["active_corners"], ["left_bottom", "left_top", "right_top", "right_bottom"])
            self.assertEqual(hz["active_edges"], ["left", "top", "right"])


class TestGestureModelAndParser(unittest.TestCase):
    """Verify M1.2 mnemonics, conflicts, 4/8-dir recognition, modifiers, and capture mode."""

    def test_mnemonics_and_super_aliasing(self) -> None:
        g1 = Gesture(TriggerButton.RIGHT, (GestureDir.DOWN, GestureDir.RIGHT), 0)
        self.assertEqual(g1.mnemonic(), "◑ ↓ →")
        g2 = Gesture(TriggerButton.SUPER, (GestureDir.DOWN, GestureDir.RIGHT), 0)
        self.assertEqual(g2.mnemonic(), "◑ ↓ →")
        self.assertEqual(g1.canonical_key(), g2.canonical_key())

        g3 = Gesture(TriggerButton.RIGHT, (GestureDir.UP, GestureDir.RIGHT, GestureDir.DOWN), GestureModifier.WHEEL_UP)
        self.assertEqual(g3.mnemonic(), "◑ ↑ → ↓ ▲")

        g4 = Gesture(TriggerButton.X1, (GestureDir.RIGHT,), 0)
        self.assertEqual(g4.mnemonic(), "X1 →")

        intent = GestureIntent("i1", "Close", g1, {"type": "do_nothing"})
        self.assertIsNotNone(check_gesture_conflict(g2, [intent]))
        self.assertIsNone(check_gesture_conflict(g2, [intent], ignore_id="i1"))

    def test_vector_to_direction_4dir_and_8dir(self) -> None:
        # 8-dir cardinal & diagonal
        self.assertEqual(vector_to_direction(0, -30, True), GestureDir.UP)
        self.assertEqual(vector_to_direction(30, -30, True), GestureDir.RIGHT_UP)
        self.assertEqual(vector_to_direction(30, 0, True), GestureDir.RIGHT)
        self.assertEqual(vector_to_direction(30, 30, True), GestureDir.RIGHT_DOWN)
        self.assertEqual(vector_to_direction(0, 30, True), GestureDir.DOWN)
        self.assertEqual(vector_to_direction(-30, 30, True), GestureDir.LEFT_DOWN)
        self.assertEqual(vector_to_direction(-30, 0, True), GestureDir.LEFT)
        self.assertEqual(vector_to_direction(-30, -30, True), GestureDir.LEFT_UP)
        # Cardinal tolerance: ~20 deg above horizontal stays RIGHT in 8-dir mode
        self.assertEqual(vector_to_direction(100, -36, True), GestureDir.RIGHT)
        # 4-dir collapses diagonals to nearest cardinal
        self.assertEqual(vector_to_direction(30, -25, False), GestureDir.RIGHT)
        self.assertEqual(vector_to_direction(25, -30, False), GestureDir.UP)

    def test_parser_stroke_dedup_jitter_and_max_steps(self) -> None:
        cfg = default_config()
        cfg["max_gesture_steps"] = 3
        gestures = build_default_gestures("en")
        matcher = ContextMatcher(gestures, cfg)
        parser = GestureParser(matcher, cfg)

        win = WindowContext(x=100, y=100, win_id=1)
        parser.on_trigger_down(1, win)
        parser.on_gesture_start(1)
        # Sub-step jitter ignored
        parser.on_point(101, 101)
        self.assertEqual(parser.current_dirs, ())
        # Move down twice -> deduplicated to single DOWN
        parser.on_point(100, 125)
        parser.on_point(100, 155)
        self.assertEqual(parser.current_dirs, (int(GestureDir.DOWN),))
        # Move right, then up, then left (4th step capped by max_gesture_steps=3)
        parser.on_point(130, 155)
        parser.on_point(130, 125)
        parser.on_point(100, 125)
        self.assertEqual(
            parser.current_dirs,
            (int(GestureDir.DOWN), int(GestureDir.RIGHT), int(GestureDir.UP)),
        )


class TestContextMatcher(unittest.TestCase):
    """Verify M3.2 multi-dimensional app matching priority and passthrough rules."""

    def test_matching_priority_and_inheritance(self) -> None:
        cfg = default_config()
        cfg["disable_in_fullscreen"] = True
        gestures = {
            "schema_version": 1,
            "global": {
                "enabled": True,
                "intents": [
                    {
                        "id": "g-up",
                        "name": "Global Copy",
                        "gesture": {"button": 1, "dirs": [0], "modifier": 0},
                        "execute_on_modifier": False,
                        "command": {"type": "hotkey", "mods": ["ctrl"], "keys": ["C"]},
                    },
                    {
                        "id": "g-down",
                        "name": "Global Paste",
                        "gesture": {"button": 1, "dirs": [4], "modifier": 0},
                        "execute_on_modifier": False,
                        "command": {"type": "hotkey", "mods": ["ctrl"], "keys": ["V"]},
                    },
                ],
            },
            "apps": [
                {
                    "id": "app-wm",
                    "name": "By WMClass",
                    "icon_name": "",
                    "match": {"app_id": "", "wm_class": "demoapp", "exe_path": ""},
                    "enabled": True,
                    "inherit_global": False,
                    "intents": [],
                },
                {
                    "id": "app-appid",
                    "name": "By AppId",
                    "icon_name": "",
                    "match": {"app_id": "org.example.Demo", "wm_class": "", "exe_path": ""},
                    "enabled": True,
                    "inherit_global": True,
                    "intents": [
                        {
                            "id": "demo-up",
                            "name": "Demo Copy",
                            "gesture": {"button": 1, "dirs": [0], "modifier": 0},
                            "execute_on_modifier": False,
                            "command": {"type": "hotkey", "mods": ["ctrl", "shift"], "keys": ["C"]},
                        }
                    ],
                },
                {
                    "id": "app-blocked",
                    "name": "Blocked Game",
                    "icon_name": "",
                    "match": {"app_id": "", "wm_class": "", "exe_path": "game.bin"},
                    "enabled": False,
                    "inherit_global": True,
                    "intents": [],
                },
            ],
            "hot_corners": {},
            "rub_edges": {},
        }
        matcher = ContextMatcher(gestures, cfg)

        # app_id (.desktop stripped) beats wm_class
        ctx = WindowContext(app_id="org.example.Demo.desktop", wm_class="demoapp")
        matched = matcher.match_app(ctx)
        self.assertIsNotNone(matched)
        assert matched is not None
        self.assertEqual(matched.id, "app-appid")

        up_intent = matcher.resolve_intent(Gesture(1, (0,), 0), ctx)
        self.assertIsNotNone(up_intent)
        assert up_intent is not None
        self.assertEqual(up_intent.id, "demo-up")
        # Inherits global Paste
        down_intent = matcher.resolve_intent(Gesture(1, (4,), 0), ctx)
        self.assertIsNotNone(down_intent)
        assert down_intent is not None
        self.assertEqual(down_intent.id, "g-down")

        # wm_class only with inherit_global=False does NOT inherit global
        ctx_wm = WindowContext(wm_class="demoapp")
        self.assertIsNone(matcher.resolve_intent(Gesture(1, (4,), 0), ctx_wm))

        # Blacklisted by exe basename
        ctx_game = WindowContext(exe_path="/opt/games/game.bin")
        self.assertEqual(matcher.compute_passthrough_state(ctx_game), (False, True, "blacklisted"))

        # Fullscreen
        ctx_fs = WindowContext(app_id="org.mozilla.firefox", is_fullscreen=True)
        self.assertEqual(matcher.compute_passthrough_state(ctx_fs), (False, True, "fullscreen"))

        # Priority: locked > capture_ui > paused
        self.assertEqual(
            matcher.compute_passthrough_state(ctx_game, paused=True, capture_mode=True, screen_locked=True),
            (False, True, "locked"),
        )
        self.assertEqual(
            matcher.compute_passthrough_state(ctx_game, paused=True, capture_mode=True, screen_locked=False),
            (False, False, "capture_ui"),
        )
        self.assertEqual(
            matcher.compute_passthrough_state(ctx, paused=True),
            (True, True, "paused"),
        )


class TestKeyMapAndSendText(unittest.TestCase):
    """Verify evdev key mapping and SendText DSL lexer."""

    def test_hotkey_steps(self) -> None:
        self.assertEqual(build_hotkey_steps(["super"], []), [{"op": "tap", "code": KEY_LEFTMETA}])
        steps = build_hotkey_steps(["ctrl", "shift"], ["Tab"])
        self.assertEqual(
            steps,
            [
                {"op": "down", "code": KEY_LEFTCTRL},
                {"op": "down", "code": KEY_LEFTSHIFT},
                {"op": "tap", "code": KEY_TAB},
                {"op": "up", "code": KEY_LEFTSHIFT},
                {"op": "up", "code": KEY_LEFTCTRL},
            ],
        )
        media = build_hotkey_steps([], ["XF86AudioPlay"])
        self.assertEqual(media, [{"op": "tap", "code": KEY_PLAYPAUSE}])

    def test_send_text_lexer_mixed_ascii_sleep_and_chinese(self) -> None:
        tokens = tokenize_send_text("^v{sleep 150}你好世界{enter}")
        self.assertEqual(len(tokens), 4)
        self.assertIsInstance(tokens[0], KeyStepsToken)
        assert isinstance(tokens[0], KeyStepsToken)
        self.assertEqual(
            list(tokens[0].steps),
            [
                {"op": "down", "code": KEY_LEFTCTRL},
                {"op": "tap", "code": KEY_V},
                {"op": "up", "code": KEY_LEFTCTRL},
            ],
        )
        self.assertEqual(tokens[1], SleepToken(ms=150))
        self.assertEqual(tokens[2], PasteTextToken(text="你好世界"))
        self.assertIsInstance(tokens[3], KeyStepsToken)
        assert isinstance(tokens[3], KeyStepsToken)
        self.assertEqual(list(tokens[3].steps), [{"op": "tap", "code": KEY_ENTER}])

        # Sleep clamp to 10000ms & escaped literal braces
        clamped = tokenize_send_text("{sleep 99999}{{}{}}")
        self.assertEqual(clamped[0], SleepToken(ms=10000))
        self.assertIsInstance(clamped[1], KeyStepsToken)


class TestAllTwelveCommands(unittest.TestCase):
    """Verify schema round-trip and runtime behavior for all 12 command types."""

    def test_all_12_command_types_registered_and_roundtrip(self) -> None:
        self.assertEqual(len(list_command_types()), 12)
        samples = [
            {"type": "hotkey", "mods": ["ctrl"], "keys": ["C"]},
            {"type": "send_text", "text": "^v{enter}"},
            {"type": "window_control", "op": "toggle_top_most"},
            {"type": "task_switcher"},
            {"type": "audio_volume", "delta": 5},
            {"type": "web_search", "engine_name": "Bing", "url_template": "https://www.bing.com/search?q={0}", "browser_cmd": ""},
            {"type": "goto_url", "url": "https://almalinux.org"},
            {"type": "open_file", "path": "/tmp/demo.txt"},
            {"type": "cmd", "code": "# Hi\necho ok", "show_window": False, "auto_working_dir": True},
            {
                "type": "lua_script",
                "init_script": "x = 0",
                "script": "x = x + 1",
                "handle_modifiers": True,
                "on_recognized": "",
                "on_modifier": "",
                "on_ended": "",
            },
            {"type": "pause"},
            {"type": "do_nothing"},
        ]
        for payload in samples:
            rt = validate_command_dict(payload)
            self.assertEqual(rt, payload)

    def test_send_text_command_restores_clipboard(self) -> None:
        svc = _DummyServices()
        svc.shell.clipboard_text = "ORIGINAL"
        cmd = SendTextCommand(text="ab你好{enter}", paste_settle_sec=0.0, paste_restore_delay_sec=0.0)
        res = cmd.execute(GestureContext(services=svc))
        self.assertTrue(res.ok)
        self.assertEqual(svc.shell.clipboard_text, "ORIGINAL")
        self.assertEqual(svc.shell.clipboard_history, ["你好", "ORIGINAL"])
        # 3 inject_keys calls: "ab", Ctrl+V, Enter
        injects = [m for m in svc.transport.sent_messages if m["type"] == "inject_keys"]
        self.assertEqual(len(injects), 3)

    def test_window_control_and_pause_and_do_nothing(self) -> None:
        svc = _DummyServices()
        gctx = GestureContext(services=svc, window=WindowContext(win_id=42))
        self.assertTrue(WindowControlCommand("dock_left").execute(gctx).ok)
        self.assertEqual(svc.shell.window_actions, [(42, "dock_left")])
        self.assertTrue(PauseWGesturesCommand().execute(gctx).ok)
        self.assertTrue(svc.is_paused())
        self.assertTrue(DoNothingCommand().execute(gctx).ok)

    def test_task_switcher_lifecycle_no_stuck_alt(self) -> None:
        svc = _DummyServices()
        gctx = GestureContext(services=svc)
        cmd = TaskSwitcherCommand()
        self.assertTrue(cmd.handles_modifiers)
        cmd.on_recognized(gctx)
        # Opening tick consumed without bouncing back
        cmd.on_modifier(int(GestureModifier.WHEEL_UP), gctx)
        # Subsequent wheel ticks step Backward (Shift+Tab) and Forward (Tab)
        cmd.on_modifier(int(GestureModifier.WHEEL_UP), gctx)
        cmd.on_modifier(int(GestureModifier.WHEEL_DOWN), gctx)
        cmd.on_ended(gctx)

        steps_list = [m["steps"] for m in svc.transport.sent_messages if m["type"] == "inject_keys"]
        self.assertEqual(steps_list[0], [{"op": "down", "code": KEY_LEFTALT}, {"op": "tap", "code": KEY_TAB}])
        self.assertEqual(
            steps_list[1],
            [
                {"op": "down", "code": KEY_LEFTSHIFT},
                {"op": "tap", "code": KEY_TAB},
                {"op": "up", "code": KEY_LEFTSHIFT},
            ],
        )
        self.assertEqual(steps_list[2], [{"op": "tap", "code": KEY_TAB}])
        self.assertEqual(steps_list[3], [{"op": "up", "code": KEY_LEFTALT}])

    def test_audio_volume_wpctl_mock_and_hud_feedback(self) -> None:
        self.assertEqual(parse_wpctl_volume("Volume: 0.64"), (64, False))
        self.assertEqual(parse_wpctl_volume("Volume: 0.40 [MUTED]"), (40, True))

        calls: list[list[str]] = []
        state = {"vol": 0.60, "muted": False}

        def fake_wpctl(argv: list[str]) -> tuple[int, str]:
            calls.append(argv)
            if argv[1] == "set-mute":
                if argv[3] == "toggle":
                    state["muted"] = not state["muted"]
                else:
                    state["muted"] = argv[3] == "1"
                return (0, "")
            if argv[1] == "set-volume":
                if argv[-1].endswith("+"):
                    state["vol"] += 0.04
                else:
                    state["vol"] -= 0.04
                return (0, "")
            if argv[1] == "get-volume":
                suffix = " [MUTED]" if state["muted"] else ""
                return (0, f"Volume: {state['vol']:.2f}{suffix}")
            return (1, "err")

        svc = _DummyServices(lang="zh-CN")
        gctx = GestureContext(services=svc)
        cmd = ChangeAudioVolumeCommand(delta=4, runner=fake_wpctl)
        cmd.on_recognized(gctx)
        cmd.on_modifier(int(GestureModifier.WHEEL_UP), gctx)
        self.assertEqual(svc.status_reports[-1], "音量 64%")
        cmd.execute(gctx)  # mute toggle
        self.assertEqual(svc.status_reports[-1], "已静音")

    def test_web_search_selected_vs_empty_searchbox(self) -> None:
        self.assertEqual(
            format_search_url("https://www.bing.com/search?q={0}", "AlmaLinux 10"),
            "https://www.bing.com/search?q=AlmaLinux+10",
        )
        launched: list[tuple[str, str]] = []
        svc = _DummyServices()
        svc.shell.clipboard_text = "PRIOR"

        # Case 1: Ctrl+C copies selected text
        def on_read() -> None:
            # After Ctrl+C was injected, simulate copied selection
            if any(
                m["type"] == "inject_keys"
                and any(s.get("code") == KEY_C for s in m["steps"])
                for m in svc.transport.sent_messages
            ):
                svc.shell.clipboard_text = "Wayland"

        svc.shell.on_clipboard_read_hook = on_read
        cmd = WebSearchCommand(
            engine_name="Bing",
            url_template="https://www.bing.com/search?q={0}",
            copy_wait_sec=0.0,
            launcher=lambda u, b: launched.append((u, b)) or True,
        )
        res = cmd.execute(GestureContext(services=svc))
        self.assertTrue(res.ok)
        self.assertEqual(launched, [("https://www.bing.com/search?q=Wayland", "")])
        self.assertEqual(svc.shell.clipboard_text, "PRIOR")

        # Case 2: Nothing selected -> emits OpenSearchBoxRequested
        svc.shell.on_clipboard_read_hook = None
        svc.transport.sent_messages.clear()
        res2 = cmd.execute(GestureContext(services=svc))
        self.assertTrue(res2.ok)
        self.assertEqual(svc.search_box_requests, [("Bing", "https://www.bing.com/search?q={0}", "")])
        self.assertEqual(svc.shell.clipboard_text, "PRIOR")

    def test_goto_url_and_open_file(self) -> None:
        opened_urls: list[str] = []
        res = GotoUrlCommand("almalinux.org", launcher=lambda u: opened_urls.append(u) or True).execute(
            GestureContext(services=_DummyServices())
        )
        self.assertTrue(res.ok)
        self.assertEqual(opened_urls, ["https://almalinux.org"])

        opened_paths: list[str] = []
        res2 = OpenFileCommand("~/Documents", launcher=lambda p: opened_paths.append(p) or True).execute(
            GestureContext(services=_DummyServices())
        )
        self.assertTrue(res2.ok)
        self.assertEqual(opened_paths, ["~/Documents"])

    def test_cmd_env_vars_comment_extraction_and_auto_cwd(self) -> None:
        self.assertEqual(extract_cmd_description("# 锁屏\nloginctl lock-session"), "锁屏")
        self.assertEqual(extract_cmd_description(":: Legacy remark\necho hi"), "Legacy remark")
        self.assertEqual(extract_cmd_description("#!/bin/bash\n# Real summary\nls"), "Real summary")

        svc = _DummyServices()
        gctx = GestureContext(
            services=svc,
            window=WindowContext(win_id=777, pid=8888),
            start_x=10,
            start_y=20,
            end_x=300,
            end_y=400,
        )
        env = build_wg_env(gctx, base_env={})
        self.assertEqual(
            env,
            {
                "WG_PROCID": "8888",
                "WG_WINID": "777",
                "WG_STARTPOINT_X": "10",
                "WG_STARTPOINT_Y": "20",
                "WG_ENDPOINT_X": "300",
                "WG_ENDPOINT_Y": "400",
            },
        )

        spawned: list[tuple[list[str], str, dict[str, str]]] = []
        cmd = CmdCommand(
            code="# Greet\necho hello",
            show_window=False,
            auto_working_dir=False,
            spawner=lambda argv, cwd, e: spawned.append((argv, cwd, e)) or True,
        )
        self.assertTrue(cmd.execute(gctx).ok)
        self.assertEqual(spawned[0][0], ["/bin/bash", "-c", "# Greet\necho hello"])
        self.assertEqual(spawned[0][2]["WG_PROCID"], "8888")

        # Fake /proc tree test (only if symlink creation is permitted)
        with tempfile.TemporaryDirectory() as tmp:
            proc_root = Path(tmp) / "proc"
            target_dir = Path(tmp) / "work"
            target_dir.mkdir()
            (proc_root / "100" / "task" / "100").mkdir(parents=True)
            (proc_root / "100" / "task" / "100" / "children").write_text("200\n", encoding="utf-8")
            (proc_root / "200").mkdir(parents=True)
            (proc_root / "200" / "comm").write_text("bash\n", encoding="utf-8")
            try:
                os.symlink(str(target_dir), str(proc_root / "200" / "cwd"))
                resolved = resolve_working_directory(100, proc_root=proc_root)
                self.assertTrue(os.path.samefile(resolved, target_dir))
            except OSError:
                # Windows without developer-mode symlink privileges
                pass

    def test_lua_script_command_runtime_or_graceful_fallback(self) -> None:
        svc = _DummyServices()
        gctx = GestureContext(
            services=svc,
            window=WindowContext(win_id=55, pid=999, app_id="org.test.App", title="Hello"),
            start_x=10,
            start_y=20,
            end_x=80,
            end_y=90,
            gesture_button=1,
        )
        if not is_lua54_available():
            # On non-Linux dev hosts without liblua-5.4.so, verify clean error without crash
            cmd = ScriptCommand(script="WG.ReportStatus('hi')")
            res = cmd.execute(gctx)
            self.assertFalse(res.ok)
            self.assertIn("liblua", res.error)
            return

        # Real liblua-5.4.so tests (runs on AlmaLinux 10.3!)
        cmd = ScriptCommand(
            init_script="counter = 10",
            script=(
                "counter = counter + 1\n"
                "WG.SetClipboard(Context.AppId .. ':' .. tostring(counter))\n"
                "WG.ReportStatus('count=' .. tostring(counter))\n"
                "WG.HotKey({'ctrl'}, {'C'})\n"
                "WG.WindowAction('maximize_restore')\n"
                "return counter"
            ),
        )
        res1 = cmd.execute(gctx)
        self.assertTrue(res1.ok, res1.error)
        self.assertEqual(res1.message, "11")
        self.assertEqual(svc.shell.clipboard_text, "org.test.App:11")
        self.assertEqual(svc.status_reports[-1], "count=11")
        self.assertIn((55, "maximize_restore"), svc.shell.window_actions)

        # Persistent Lua state across second call
        res2 = cmd.execute(gctx)
        self.assertTrue(res2.ok)
        self.assertEqual(res2.message, "12")
        cmd.close()

        # ModifiersAware Lua script (on_recognized -> on_modifier -> on_ended)
        mod_cmd = ScriptCommand(
            init_script="ticks = 0",
            handle_modifiers=True,
            on_recognized="WG.ReportStatus('lua_start')",
            on_modifier="ticks = ticks + 1; WG.ReportStatus('mod=' .. tostring(Modifier) .. '#' .. tostring(ticks))",
            on_ended="WG.ReportStatus('lua_end:' .. tostring(ticks))",
        )
        self.assertTrue(mod_cmd.handles_modifiers)
        self.assertTrue(mod_cmd.on_recognized(gctx).ok)
        self.assertEqual(svc.status_reports[-1], "lua_start")
        self.assertTrue(mod_cmd.on_modifier(int(GestureModifier.WHEEL_UP), gctx).ok)
        self.assertEqual(svc.status_reports[-1], "mod=1#1")
        self.assertTrue(mod_cmd.on_modifier(int(GestureModifier.WHEEL_DOWN), gctx).ok)
        self.assertEqual(svc.status_reports[-1], "mod=2#2")
        self.assertTrue(mod_cmd.on_ended(gctx).ok)
        self.assertEqual(svc.status_reports[-1], "lua_end:2")
        mod_cmd.close()

        # Timeout watchdog breaker (both infinite loop, nested pcall loop, and WG.Sleep)
        sb = LuaSandbox(timeout_sec=0.15)
        try:
            with self.assertRaises(LuaTimeoutError):
                sb.execute("while true do end")
            with self.assertRaises(LuaTimeoutError):
                sb.execute("while true do pcall(function() while true do end end) end")
            with self.assertRaises(LuaTimeoutError):
                sb.execute("WG.Sleep(5000)")
            # Sandbox stays healthy after timeouts!
            self.assertEqual(sb.execute("return 40 + 2"), 42)
        finally:
            sb.close()


class TestEndToEndDaemonCoordination(unittest.TestCase):
    """End-to-end daemon tests with MockInputdTransport + MockShellClient."""

    def test_full_gesture_flow_cursor_window_activation_and_modifiers(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            transport = MockInputdTransport()
            inputd = InputdClient(transport=transport)
            shell = MockShellClient()
            daemon = WGesturesDaemon(
                config_dir=tmp,
                inputd_client=inputd,
                shell_client=shell,
                synchronous_commands=True,
                enable_dbus=False,
            )
            daemon.start()
            try:
                # 1. Handshake & initial sync
                self.assertEqual(transport.sent_messages[0], {"type": "hello", "version": 1})
                transport.simulate_receive({"type": "hello_ack", "version": 1, "devices": [{"path": "/dev/input/event4", "name": "Mouse"}]})
                self.assertEqual(daemon.get_status()["devices"][0]["name"], "Mouse")

                # 2. Gesture over background window under cursor (win_id=202 != focused win_id=101)
                shell.focused_context = WindowContext(x=100, y=100, win_id=101, app_id="org.mozilla.firefox")
                shell.pointer_context = WindowContext(x=500, y=500, win_id=202, app_id="org.gnome.Ptyxis")
                shell.emit_active_context_changed(shell.focused_context)
                transport.sent_messages.clear()

                # Draw Right + UP (◑ ↑) over Ptyxis -> should activate win 202 and send Ctrl+Shift+C!
                transport.simulate_receive({"type": "trigger_down", "btn": 1, "ts": 1000})
                transport.simulate_receive({"type": "gesture_start", "btn": 1, "dist": 6, "ts": 1010})
                shell.emit_stroke_sample(500, 470, 1020)
                transport.simulate_receive({"type": "trigger_up", "btn": 1, "was_gesture": True, "ts": 1050})

                self.assertIn((202, "activate"), shell.window_actions)
                injects = [m["steps"] for m in transport.sent_messages if m["type"] == "inject_keys"]
                self.assertEqual(len(injects), 1)
                self.assertEqual(
                    injects[0],
                    [
                        {"op": "down", "code": KEY_LEFTCTRL},
                        {"op": "down", "code": KEY_LEFTSHIFT},
                        {"op": "tap", "code": KEY_C},
                        {"op": "up", "code": KEY_LEFTSHIFT},
                        {"op": "up", "code": KEY_LEFTCTRL},
                    ],
                )

                # 3. Pure modifier immediate execution: Right + WheelUp twice (◑ ▲) -> Ctrl+Shift+Tab x2
                transport.sent_messages.clear()
                transport.simulate_receive({"type": "trigger_down", "btn": 1, "ts": 2000})
                transport.simulate_receive({"type": "modifier", "btn": 1, "mod": 1, "ts": 2010})
                transport.simulate_receive({"type": "modifier", "btn": 1, "mod": 1, "ts": 2020})
                transport.simulate_receive({"type": "trigger_up", "btn": 1, "was_gesture": True, "ts": 2050})
                injects = [m for m in transport.sent_messages if m["type"] == "inject_keys"]
                self.assertEqual(len(injects), 2)

                # 4. Capture mode emits GestureCaptured without executing command
                captured: list[dict] = []
                daemon.on_gesture_captured_listeners.append(captured.append)
                daemon.start_capture_mode()
                self.assertEqual(
                    transport.sent_messages[-1],
                    {"type": "state", "paused": False, "passthrough": False, "reason": "capture_ui"},
                )
                transport.sent_messages.clear()
                transport.simulate_receive({"type": "trigger_down", "btn": 1, "ts": 3000})
                transport.simulate_receive({"type": "gesture_start", "btn": 1, "dist": 6, "ts": 3010})
                shell.emit_stroke_sample(500, 530, 3020)  # Down
                shell.emit_stroke_sample(530, 530, 3030)  # Right
                transport.simulate_receive({"type": "trigger_up", "btn": 1, "was_gesture": True, "ts": 3050})
                self.assertEqual(captured, [{"button": 1, "dirs": [4, 2], "modifier": 0}])
                self.assertEqual([m for m in transport.sent_messages if m["type"] == "inject_keys"], [])
                daemon.stop_capture_mode()

                # 5. Lock screen forces passthrough=True reason="locked"
                daemon.on_screen_lock_changed(True)
                self.assertEqual(
                    transport.sent_messages[-1],
                    {"type": "state", "paused": False, "passthrough": True, "reason": "locked"},
                )
                daemon.on_screen_lock_changed(False)
                self.assertEqual(
                    transport.sent_messages[-1],
                    {"type": "state", "paused": False, "passthrough": False, "reason": "ok"},
                )

                # 6. Hot corner triggers bound command (left_bottom -> Super tap)
                transport.sent_messages.clear()
                shell.emit_hot_corner("left_bottom", 0)
                injects = [m["steps"] for m in transport.sent_messages if m["type"] == "inject_keys"]
                self.assertEqual(injects, [[{"op": "tap", "code": KEY_LEFTMETA}]])

                # 7. Pause hotkey & LeftHandedChanged sync
                transport.simulate_receive({"type": "hotkey_pause", "ts": 4000})
                self.assertTrue(daemon.is_paused())
                shell.emit_left_handed_changed(True)
                cfg_msgs = [m for m in transport.sent_messages if m["type"] == "config"]
                self.assertTrue(cfg_msgs[-1]["left_handed"])

                # 8. TestCommand API
                ok, err = daemon.test_command(json.dumps({"type": "do_nothing"}))
                self.assertTrue(ok)
                self.assertEqual(err, "")
                ok_bad, err_bad = daemon.test_command(json.dumps({"type": "invalid_cmd"}))
                self.assertFalse(ok_bad)
                self.assertTrue(err_bad)

                # 9. tray_toggle persists config & updates shell tray state
                shell.tray_states.clear()
                transport.simulate_receive({"type": "tray_toggle", "ts": 4100})
                self.assertFalse(daemon.config["tray_icon_visible"])
                self.assertEqual(shell.tray_states[-1][1], False)

                # 10. TrayAction toggle_pause resumes daemon
                shell.emit_tray_action("toggle_pause")
                self.assertFalse(daemon.is_paused())

                # 11. Blacklisted window under cursor triggers immediate gesture_cancel
                daemon.gestures["apps"].append({
                    "id": "app-blocked",
                    "name": "Blocked",
                    "icon_name": "",
                    "match": {"app_id": "org.blocked.Game", "wm_class": "", "exe_path": ""},
                    "enabled": False,
                    "inherit_global": True,
                    "intents": [],
                })
                daemon.store.save_gestures(daemon.gestures)
                reloaded_events: list[bool] = []
                daemon.on_config_reloaded_listeners.append(lambda: reloaded_events.append(True))
                ok_rl, err_rl = daemon.reload_config()
                self.assertTrue(ok_rl, err_rl)
                self.assertEqual(reloaded_events, [True])

                shell.pointer_context = WindowContext(x=300, y=300, win_id=909, app_id="org.blocked.Game")
                transport.sent_messages.clear()
                transport.simulate_receive({"type": "trigger_down", "btn": 1, "ts": 5000})
                self.assertIn({"type": "gesture_cancel", "replay_normal": True}, transport.sent_messages)

                # 12. stay_timeout aborts active ModifiersAware TaskSwitcher & releases Alt
                shell.pointer_context = WindowContext(x=500, y=500, win_id=101, app_id="org.mozilla.firefox")
                transport.sent_messages.clear()
                transport.simulate_receive({"type": "trigger_down", "btn": 1, "ts": 6000})
                transport.simulate_receive({"type": "gesture_start", "btn": 1, "dist": 6, "ts": 6010})
                shell.emit_stroke_sample(530, 500, 6020)  # Right
                shell.emit_stroke_sample(530, 530, 6030)  # Down
                shell.emit_stroke_sample(560, 530, 6040)  # Right -> → ↓ →
                transport.simulate_receive({"type": "modifier", "btn": 1, "mod": 1, "ts": 6050})
                transport.simulate_receive({"type": "stay_timeout", "kind": "mid", "btn": 1, "ts": 6600})
                injects = [m["steps"] for m in transport.sent_messages if m["type"] == "inject_keys"]
                self.assertEqual(injects[-1], [{"op": "up", "code": KEY_LEFTALT}])

                # 13. ResetDefaultGestures restores defaults cleanly
                self.assertTrue(daemon.reset_default_gestures())
                self.assertFalse(any(a["id"] == "app-blocked" for a in daemon.gestures["apps"]))
            finally:
                daemon.shutdown()


class _FakeUnixShellServer:
    """In-process NDJSON Contract 2 mock server backed by socket.socketpair()."""

    def __init__(self) -> None:
        self.client_sock, self.server_sock = socket.socketpair()
        self.server_sock.settimeout(0.1)
        self.received_requests: list[dict] = []
        self.clipboard_text: str = "init-clip"
        self.pointer_context: dict = {
            "x": 640,
            "y": 480,
            "monitor": 0,
            "win_id": 303,
            "pid": 4321,
            "app_id": "org.gnome.Ptyxis",
            "wm_class": "ptyxis",
            "exe_path": "/usr/bin/ptyxis",
            "display_name": "Ptyxis",
            "icon_name": "org.gnome.Ptyxis",
            "title": "终端 - Aero7DWM",
            "is_fullscreen": False,
            "is_above": False,
            "is_maximized": False,
            "is_desktop": False,
        }
        self.focused_context: dict = {
            "x": 120,
            "y": 90,
            "monitor": 0,
            "win_id": 101,
            "pid": 1111,
            "app_id": "org.mozilla.firefox",
            "wm_class": "firefox",
            "title": "Firefox",
        }
        self.monitors: list[dict] = [
            {"index": 0, "x": 0, "y": 0, "width": 2560, "height": 1440, "scale": 1.0, "primary": True}
        ]
        self.custom_handler = None
        self._send_lock = threading.Lock()
        self._stop = threading.Event()
        self._thread = threading.Thread(target=self._serve, name="fake-shell-srv", daemon=True)

    def start(self) -> None:
        self._thread.start()

    def push_raw(self, raw: bytes) -> None:
        with self._send_lock:
            self.server_sock.sendall(raw)

    def push_json(self, obj: dict) -> None:
        raw = (json.dumps(obj, ensure_ascii=False, separators=(",", ":")) + "\n").encode("utf-8")
        self.push_raw(raw)

    def close_peer(self) -> None:
        self._stop.set()
        try:
            self.server_sock.shutdown(socket.SHUT_RDWR)
        except OSError:
            pass
        try:
            self.server_sock.close()
        except OSError:
            pass

    def stop(self) -> None:
        self.close_peer()
        self._thread.join(timeout=2.0)
        try:
            self.client_sock.close()
        except OSError:
            pass

    def _default_response(self, req: dict) -> dict:
        req_id = req["id"]
        method = req["method"]
        params = req.get("params") or {}
        if method == "Ping":
            return {"id": req_id, "ok": True, "result": "0.5.0-aero7-dwm"}
        if method == "GetContextAtPointer":
            return {"id": req_id, "ok": True, "result": self.pointer_context}
        if method == "GetFocusedContext":
            return {"id": req_id, "ok": True, "result": self.focused_context}
        if method == "GetMonitorInfo":
            return {"id": req_id, "ok": True, "result": self.monitors}
        if method in ("BeginTrail", "SetTrailFeedback", "EndTrail", "WindowAction", "SetHotZoneConfig", "SetTrayState"):
            return {"id": req_id, "ok": True, "result": True}
        if method == "PickWindow":
            return {"id": req_id, "ok": True, "result": dict(self.pointer_context)}
        if method == "GetClipboardText":
            return {"id": req_id, "ok": True, "result": self.clipboard_text}
        if method == "SetClipboardText":
            self.clipboard_text = str(params.get("text", ""))
            return {"id": req_id, "ok": True, "result": True}
        return {"id": req_id, "ok": False, "error": f"unknown method {method}"}

    def _serve(self) -> None:
        buf = bytearray()
        while not self._stop.is_set():
            try:
                chunk = self.server_sock.recv(4096)
            except (TimeoutError, socket.timeout):
                continue
            except OSError:
                break
            if not chunk:
                break
            buf.extend(chunk)
            while True:
                nl = buf.find(b"\n")
                if nl == -1:
                    break
                line = bytes(buf[:nl])
                del buf[: nl + 1]
                if not line.strip():
                    continue
                req = json.loads(line.decode("utf-8"))
                self.received_requests.append(req)
                if self.custom_handler is not None:
                    resp = self.custom_handler(req, self)
                else:
                    resp = self._default_response(req)
                if resp is not None:
                    try:
                        self.push_json(resp)
                    except OSError:
                        return


class TestUnixShellBridgeClient(unittest.TestCase):
    """Verify Track B4 NDJSON UnixShellBridgeClient and zero-reverse-coupling auto-discovery."""

    def test_all_contract2_rpc_methods_roundtrip(self) -> None:
        srv = _FakeUnixShellServer()
        srv.start()
        conn_events: list[bool] = []
        client = UnixShellBridgeClient(sock_factory=lambda: srv.client_sock, dispatch_via_glib=False)
        client.on_connection_changed = conn_events.append
        client.start()
        try:
            self.assertTrue(client.is_connected)
            self.assertEqual(conn_events, [True])

            self.assertEqual(client.ping(), "0.5.0-aero7-dwm")
            self.assertFalse(client.last_call_failed)

            ptr = client.get_context_at_pointer()
            self.assertEqual(ptr.win_id, 303)
            self.assertEqual(ptr.app_id, "org.gnome.Ptyxis")
            self.assertEqual(ptr.title, "终端 - Aero7DWM")
            self.assertFalse(client.last_call_failed)

            foc = client.get_focused_context()
            self.assertEqual(foc.win_id, 101)
            self.assertEqual(foc.app_id, "org.mozilla.firefox")

            mons = client.get_monitor_info()
            self.assertEqual(len(mons), 1)
            self.assertEqual(mons[0]["width"], 2560)
            self.assertEqual(mons[0]["height"], 1440)

            self.assertTrue(client.begin_trail({"color": "#27D9F8", "show_path": True, "start_x": 10, "start_y": 20}))
            self.assertTrue(client.set_trail_feedback({"color": "#27D9F8", "label": "复制", "recognized": True}))
            self.assertTrue(client.end_trail(True, False))
            self.assertTrue(client.window_action(303, "dock_left"))

            picked = client.pick_window()
            self.assertEqual(picked["win_id"], 303)

            self.assertTrue(client.set_clipboard_text("你好 Aero7"))
            self.assertEqual(client.get_clipboard_text(), "你好 Aero7")

            self.assertTrue(client.set_hot_zone_config({"enable_hot_corners": True, "active_corners": ["left_top"]}))
            self.assertTrue(client.set_tray_state(True, False, "en"))

            # Verify exact Contract 2 NDJSON wire payloads sent to server
            by_method = {req["method"]: req["params"] for req in srv.received_requests}
            self.assertEqual(by_method["BeginTrail"], {"options": {"color": "#27D9F8", "show_path": True, "start_x": 10, "start_y": 20}})
            self.assertEqual(by_method["SetTrailFeedback"], {"feedback": {"color": "#27D9F8", "label": "复制", "recognized": True}})
            self.assertEqual(by_method["EndTrail"], {"fade_out": True, "flash_accent": False})
            self.assertEqual(by_method["WindowAction"], {"win_id": 303, "op": "dock_left"})
            self.assertEqual(by_method["SetClipboardText"], {"text": "你好 Aero7"})
            self.assertEqual(by_method["SetHotZoneConfig"], {"config": {"enable_hot_corners": True, "active_corners": ["left_top"]}})
            self.assertEqual(by_method["SetTrayState"], {"paused": True, "visible": False, "lang": "en"})
        finally:
            client.stop()
            srv.stop()
        self.assertFalse(client.is_connected)
        self.assertEqual(conn_events, [True, False])

    def test_async_push_events_and_reentrant_rpc_no_deadlock(self) -> None:
        srv = _FakeUnixShellServer()
        srv.start()
        client = UnixShellBridgeClient(sock_factory=lambda: srv.client_sock, dispatch_via_glib=False)

        active_ctxs: list[WindowContext] = []
        strokes: list[tuple[int, int, int]] = []
        corners: list[tuple[str, int]] = []
        edges: list[tuple[str, int]] = []
        tray_actions: list[str] = []
        left_handed_vals: list[bool] = []
        reentrant_ok = threading.Event()
        all_done = threading.Event()

        def on_stroke(x: int, y: int, ts_ms: int) -> None:
            strokes.append((x, y, ts_ms))
            # Re-entrant synchronous RPC inside push-event callback must NEVER deadlock!
            if client.set_trail_feedback({"label": "UP", "recognized": True}):
                reentrant_ok.set()

        def on_left_handed(val: bool) -> None:
            left_handed_vals.append(val)
            all_done.set()

        client.on_active_context_changed = active_ctxs.append
        client.on_stroke_sample = on_stroke
        client.on_hot_corner_triggered = lambda c, m: corners.append((c, m))
        client.on_edge_rubbed = lambda e, m: edges.append((e, m))
        client.on_tray_action = tray_actions.append
        client.on_left_handed_changed = on_left_handed

        client.start()
        try:
            # Also inject empty & malformed frames to verify reader resilience
            srv.push_raw(b"\nnot-json\n")
            srv.push_json({
                "event": "ActiveContextChanged",
                "data": {"win_id": 888, "app_id": "org.kde.kate", "title": "notes.txt", "is_fullscreen": True},
            })
            srv.push_json({"event": "StrokeSample", "x": 512, "y": 384, "ts_ms": 1734076800123})
            srv.push_json({"event": "HotCornerTriggered", "corner": "left_bottom", "monitor_idx": 1})
            srv.push_json({"event": "EdgeRubbed", "edge": "right", "monitor_idx": 0})
            srv.push_json({"event": "TrayAction", "action": "toggle_pause"})
            srv.push_json({"event": "LeftHandedChanged", "left_handed": True})

            self.assertTrue(all_done.wait(timeout=2.0), "Timed out waiting for async push events")
            self.assertTrue(reentrant_ok.wait(timeout=2.0), "Re-entrant SetTrailFeedback deadlocked or failed")

            self.assertEqual(len(active_ctxs), 1)
            self.assertEqual(active_ctxs[0].win_id, 888)
            self.assertEqual(active_ctxs[0].app_id, "org.kde.kate")
            self.assertTrue(active_ctxs[0].is_fullscreen)
            self.assertEqual(strokes, [(512, 384, 1734076800123)])
            self.assertEqual(corners, [("left_bottom", 1)])
            self.assertEqual(edges, [("right", 0)])
            self.assertEqual(tray_actions, ["toggle_pause"])
            self.assertEqual(left_handed_vals, [True])
        finally:
            client.stop()
            srv.stop()

    def test_concurrent_out_of_order_responses_correlation(self) -> None:
        srv = _FakeUnixShellServer()
        held: list[dict] = []

        def out_of_order_handler(req: dict, s: _FakeUnixShellServer) -> dict | None:
            held.append(req)
            if len(held) < 2:
                return None
            # Reply to 2nd request first, then 1st request
            second, first = held[1], held[0]
            s.push_json(s._default_response(second))
            s.push_json(s._default_response(first))
            return None

        srv.custom_handler = out_of_order_handler
        srv.start()
        client = UnixShellBridgeClient(sock_factory=lambda: srv.client_sock, dispatch_via_glib=False)
        client.start()
        try:
            results: dict[str, object] = {}

            def call_ping() -> None:
                results["ping"] = client.ping()

            def call_clip() -> None:
                results["clip"] = client.get_clipboard_text()

            t1 = threading.Thread(target=call_ping)
            t2 = threading.Thread(target=call_clip)
            t1.start()
            t2.start()
            t1.join(timeout=2.0)
            t2.join(timeout=2.0)
            self.assertEqual(results["ping"], "0.5.0-aero7-dwm")
            self.assertEqual(results["clip"], "init-clip")
        finally:
            client.stop()
            srv.stop()

    def test_timeout_error_and_disconnect_handling(self) -> None:
        srv = _FakeUnixShellServer()

        def flaky_handler(req: dict, s: _FakeUnixShellServer) -> dict | None:
            if req["method"] == "GetContextAtPointer":
                return None  # simulate hang -> client timeout
            if req["method"] == "WindowAction":
                return {"id": req["id"], "ok": False, "error": "window not found"}
            if req["method"] == "PickWindow":
                # Drop connection while RPC is in flight
                threading.Timer(0.03, s.close_peer).start()
                return None
            return s._default_response(req)

        srv.custom_handler = flaky_handler
        srv.start()

        disconnected = threading.Event()
        conn_events: list[bool] = []

        def on_conn(state: bool) -> None:
            conn_events.append(state)
            if not state:
                disconnected.set()

        client = UnixShellBridgeClient(sock_factory=lambda: srv.client_sock, dispatch_via_glib=False)
        client.on_connection_changed = on_conn
        client.start()
        try:
            # 1. Timeout marks last_call_failed=True and keeps connection healthy
            ctx = client.get_context_at_pointer(timeout_ms=60)
            self.assertEqual(ctx, WindowContext())
            self.assertTrue(client.last_call_failed)
            self.assertTrue(client.is_connected)

            # 2. Subsequent healthy call resets last_call_failed=False
            self.assertEqual(client.ping(), "0.5.0-aero7-dwm")
            self.assertFalse(client.last_call_failed)

            # 3. Server ok=False marks last_call_failed=True and returns False
            self.assertFalse(client.window_action(999, "close"))
            self.assertTrue(client.last_call_failed)

            # 4. Abrupt peer disconnect aborts in-flight 60s PickWindow immediately
            t0 = time.monotonic()
            picked = client.pick_window()
            elapsed = time.monotonic() - t0
            self.assertEqual(picked, {"cancelled": True})
            self.assertTrue(client.last_call_failed)
            self.assertLess(elapsed, 2.0)
            self.assertTrue(disconnected.wait(timeout=2.0))
            self.assertFalse(client.is_connected)
            self.assertEqual(conn_events, [True, False])

            # 5. Calls while disconnected fail cleanly without hanging
            self.assertEqual(client.ping(), "")
            self.assertTrue(client.last_call_failed)
        finally:
            client.stop()
            srv.stop()

    def test_create_default_shell_client_selection_logic(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            sock_file = Path(tmp) / "aero7-dwm-wgestures.sock"

            # 1. Stock GNOME 49 default (no env override, not Aero7DWM) -> GioShellClient
            gnome_env = {"XDG_CURRENT_DESKTOP": "GNOME", "XDG_RUNTIME_DIR": tmp}
            self.assertIsNone(resolve_compositor_shell_socket(gnome_env))
            self.assertIsInstance(create_default_shell_client(gnome_env), GioShellClient)

            # 2. Even if socket file exists, GNOME desktop MUST stay on GioShellClient
            sock_file.write_text("", encoding="utf-8")
            self.assertIsNone(resolve_compositor_shell_socket(gnome_env))
            self.assertIsInstance(create_default_shell_client(gnome_env), GioShellClient)

            # 3. Aero7DWM desktop + existing socket -> UnixShellBridgeClient
            dwm_env = {"XDG_CURRENT_DESKTOP": "Aero7DWM", "XDG_RUNTIME_DIR": tmp}
            resolved = resolve_compositor_shell_socket(dwm_env)
            self.assertEqual(resolved, str(sock_file))
            dwm_client = create_default_shell_client(dwm_env)
            self.assertIsInstance(dwm_client, UnixShellBridgeClient)
            assert isinstance(dwm_client, UnixShellBridgeClient)
            self.assertEqual(dwm_client.socket_path, str(sock_file))

            # 4. Aero7DWM desktop when socket does NOT exist -> safe fallback to GioShellClient
            sock_file.unlink()
            self.assertIsNone(resolve_compositor_shell_socket(dwm_env))
            self.assertIsInstance(create_default_shell_client(dwm_env), GioShellClient)

            # 5. Explicit WGESTURES_SHELL_SOCKET overrides everything (even on GNOME)
            override_env = {
                "WGESTURES_SHELL_SOCKET": "/run/user/1000/custom-shell.sock",
                "XDG_CURRENT_DESKTOP": "GNOME",
            }
            self.assertEqual(
                resolve_compositor_shell_socket(override_env),
                "/run/user/1000/custom-shell.sock",
            )
            override_client = create_default_shell_client(override_env)
            self.assertIsInstance(override_client, UnixShellBridgeClient)
            assert isinstance(override_client, UnixShellBridgeClient)
            self.assertEqual(override_client.socket_path, "/run/user/1000/custom-shell.sock")

            # 6. Whitespace-only WGESTURES_SHELL_SOCKET ignored
            ws_env = {"WGESTURES_SHELL_SOCKET": "   ", "XDG_CURRENT_DESKTOP": "GNOME"}
            self.assertIsNone(resolve_compositor_shell_socket(ws_env))
            self.assertIsInstance(create_default_shell_client(ws_env), GioShellClient)

            # 7. WGesturesDaemon default shell_client uses create_default_shell_client()
            with mock.patch.dict(os.environ, override_env, clear=True):
                daemon = WGesturesDaemon(
                    config_dir=tmp,
                    inputd_client=InputdClient(transport=MockInputdTransport()),
                    enable_dbus=False,
                )
                try:
                    self.assertIsInstance(daemon.shell, UnixShellBridgeClient)
                    assert isinstance(daemon.shell, UnixShellBridgeClient)
                    self.assertEqual(daemon.shell.socket_path, "/run/user/1000/custom-shell.sock")
                finally:
                    daemon.shutdown()

    def test_daemon_end_to_end_with_unix_shell_bridge_client(self) -> None:
        srv = _FakeUnixShellServer()
        srv.start()
        with tempfile.TemporaryDirectory() as tmp:
            transport = MockInputdTransport()
            inputd = InputdClient(transport=transport)
            shell = UnixShellBridgeClient(sock_factory=lambda: srv.client_sock, dispatch_via_glib=False)
            daemon = WGesturesDaemon(
                config_dir=tmp,
                inputd_client=inputd,
                shell_client=shell,
                synchronous_commands=True,
                enable_dbus=False,
            )
            daemon.start()
            try:
                transport.sent_messages.clear()
                transport.simulate_receive({"type": "trigger_down", "btn": 1, "ts": 1000})
                transport.simulate_receive({"type": "gesture_start", "btn": 1, "dist": 6, "ts": 1010})
                srv.push_json({"event": "StrokeSample", "x": 640, "y": 450, "ts_ms": 1020})

                # Wait briefly for async StrokeSample dispatch -> parser.on_point -> SetTrailFeedback
                deadline = time.monotonic() + 2.0
                while time.monotonic() < deadline:
                    if any(r["method"] == "SetTrailFeedback" for r in srv.received_requests):
                        break
                    time.sleep(0.01)
                self.assertTrue(
                    any(r["method"] == "SetTrailFeedback" for r in srv.received_requests),
                    "Expected SetTrailFeedback after StrokeSample",
                )

                transport.simulate_receive({"type": "trigger_up", "btn": 1, "was_gesture": True, "ts": 1050})
                win_actions = [
                    r["params"] for r in srv.received_requests if r["method"] == "WindowAction"
                ]
                self.assertIn({"win_id": 303, "op": "activate"}, win_actions)
                injects = [m["steps"] for m in transport.sent_messages if m["type"] == "inject_keys"]
                self.assertEqual(len(injects), 1)
            finally:
                daemon.shutdown()
                srv.stop()


if __name__ == "__main__":
    unittest.main(verbosity=2)
