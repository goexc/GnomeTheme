"""M5.1 Commands, SendText, Cmd Env, Multi-App Matching, Lua 5.4 Sandbox & EdgeDetector Tests."""

from __future__ import annotations

import os
import re
import sys
import tempfile
import unittest
from pathlib import Path

WG_ROOT = Path(__file__).resolve().parent.parent
DAEMON_ROOT = WG_ROOT / "daemon"
SHELL_DIR = WG_ROOT / "shell-extension" / "wgestures-shell@wgestures-linux"
if str(DAEMON_ROOT) not in sys.path:
    sys.path.insert(0, str(DAEMON_ROOT))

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
)
from wgestures_daemon.commands.audio_volume import parse_wpctl_volume
from wgestures_daemon.commands.cmd import (
    build_wg_env,
    extract_cmd_description,
    resolve_working_directory,
)
from wgestures_daemon.config import default_config
from wgestures_daemon.context_matcher import ContextMatcher, WindowContext
from wgestures_daemon.gesture_model import Gesture, GestureModifier
from wgestures_daemon.inputd_client import InputdClient, MockInputdTransport
from wgestures_daemon.key_map import (
    KEY_C,
    KEY_ENTER,
    KEY_LEFTALT,
    KEY_LEFTCTRL,
    KEY_LEFTSHIFT,
    KEY_TAB,
    KEY_V,
    KeyStepsToken,
    PasteTextToken,
    SleepToken,
    tokenize_send_text,
)
from wgestures_daemon.lua_runtime import LuaSandbox, LuaTimeoutError, is_lua54_available
from wgestures_daemon.shell_client import MockShellClient


class _HarnessServices:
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


class TestSendTextAndCommands(unittest.TestCase):
    """Verify SendText DSL, Cmd 6 WG_* env vars, and all 12 built-in commands."""

    def test_send_text_parser_and_utf8_clipboard_restore(self) -> None:
        tokens = tokenize_send_text("^c{sleep 80}中文测试+%{f4}{enter}")
        self.assertEqual(len(tokens), 4)
        self.assertIsInstance(tokens[0], KeyStepsToken)
        self.assertEqual(tokens[1], SleepToken(ms=80))
        self.assertEqual(tokens[2], PasteTextToken(text="中文测试"))
        self.assertIsInstance(tokens[3], KeyStepsToken)

        # Sleep upper bound clamp to 10000ms
        clamped = tokenize_send_text("{sleep 50000}")
        self.assertEqual(clamped, [SleepToken(ms=10000)])

        svc = _HarnessServices()
        svc.shell.clipboard_text = "KEEP_ME"
        cmd = SendTextCommand("ok你好{enter}", paste_settle_sec=0.0, paste_restore_delay_sec=0.0)
        res = cmd.execute(GestureContext(services=svc))
        self.assertTrue(res.ok)
        self.assertEqual(svc.shell.clipboard_text, "KEEP_ME")
        self.assertEqual(svc.shell.clipboard_history, ["你好", "KEEP_ME"])
        injects = [m for m in svc.transport.sent_messages if m["type"] == "inject_keys"]
        self.assertEqual(len(injects), 3)
        # Middle inject is Ctrl+V
        self.assertEqual(
            injects[1]["steps"],
            [
                {"op": "down", "code": KEY_LEFTCTRL},
                {"op": "tap", "code": KEY_V},
                {"op": "up", "code": KEY_LEFTCTRL},
            ],
        )
        self.assertEqual(injects[2]["steps"], [{"op": "tap", "code": KEY_ENTER}])

    def test_cmd_6_env_vars_comment_extraction_and_auto_cwd(self) -> None:
        self.assertEqual(extract_cmd_description("# 系统监视器\ngnome-system-monitor"), "系统监视器")
        self.assertEqual(extract_cmd_description(":: Legacy batch remark\necho hi"), "Legacy batch remark")
        self.assertEqual(extract_cmd_description("#!/usr/bin/env bash\n# Build\nmake"), "Build")

        svc = _HarnessServices()
        gctx = GestureContext(
            services=svc,
            window=WindowContext(win_id=9001, pid=4321),
            start_x=111,
            start_y=222,
            end_x=333,
            end_y=444,
        )
        env = build_wg_env(gctx, base_env={})
        self.assertEqual(
            env,
            {
                "WG_PROCID": "4321",
                "WG_WINID": "9001",
                "WG_STARTPOINT_X": "111",
                "WG_STARTPOINT_Y": "222",
                "WG_ENDPOINT_X": "333",
                "WG_ENDPOINT_Y": "444",
            },
        )

        captured: list[tuple[list[str], str, dict[str, str]]] = []
        cmd = CmdCommand(
            code="# Echo\necho $WG_WINID",
            show_window=False,
            auto_working_dir=False,
            spawner=lambda argv, cwd, e: captured.append((argv, cwd, e)) or True,
        )
        self.assertTrue(cmd.execute(gctx).ok)
        self.assertEqual(captured[0][0], ["/bin/bash", "-c", "# Echo\necho $WG_WINID"])
        self.assertEqual(captured[0][2]["WG_WINID"], "9001")

        # Resolve child shell cwd from synthetic /proc tree (when symlinks allowed)
        with tempfile.TemporaryDirectory() as tmp:
            proc_root = Path(tmp) / "proc"
            cwd_dir = Path(tmp) / "project"
            cwd_dir.mkdir()
            (proc_root / "500" / "task" / "500").mkdir(parents=True)
            (proc_root / "500" / "task" / "500" / "children").write_text("501\n", encoding="utf-8")
            (proc_root / "501").mkdir(parents=True)
            (proc_root / "501" / "comm").write_text("zsh\n", encoding="utf-8")
            try:
                os.symlink(str(cwd_dir), str(proc_root / "501" / "cwd"))
                self.assertTrue(os.path.samefile(resolve_working_directory(500, proc_root=proc_root), cwd_dir))
            except OSError:
                pass

    def test_window_control_task_switcher_volume_web_search_and_misc(self) -> None:
        svc = _HarnessServices(lang="en")
        gctx = GestureContext(services=svc, window=WindowContext(win_id=77))

        for op in ("maximize_restore", "minimize", "close", "toggle_top_most", "dock_left", "dock_right"):
            self.assertTrue(WindowControlCommand(op).execute(gctx).ok)
        self.assertEqual(len(svc.shell.window_actions), 6)

        # HotKey
        self.assertTrue(HotKeyCommand(["ctrl"], ["C"]).execute(gctx).ok)

        # TaskSwitcher holds Alt, steps with wheel, releases Alt on ended
        svc.transport.sent_messages.clear()
        ts = TaskSwitcherCommand()
        ts.on_recognized(gctx)
        ts.on_modifier(int(GestureModifier.WHEEL_UP), gctx)  # opening tick ignored
        ts.on_modifier(int(GestureModifier.WHEEL_DOWN), gctx)
        ts.on_modifier(int(GestureModifier.WHEEL_UP), gctx)
        ts.on_ended(gctx)
        injected = [m["steps"] for m in svc.transport.sent_messages if m["type"] == "inject_keys"]
        self.assertEqual(injected[0], [{"op": "down", "code": KEY_LEFTALT}, {"op": "tap", "code": KEY_TAB}])
        self.assertEqual(injected[1], [{"op": "tap", "code": KEY_TAB}])
        self.assertEqual(
            injected[2],
            [{"op": "down", "code": KEY_LEFTSHIFT}, {"op": "tap", "code": KEY_TAB}, {"op": "up", "code": KEY_LEFTSHIFT}],
        )
        self.assertEqual(injected[3], [{"op": "up", "code": KEY_LEFTALT}])

        # Volume control via wpctl mock
        self.assertEqual(parse_wpctl_volume("Volume: 0.72"), (72, False))
        self.assertEqual(parse_wpctl_volume("Volume: 0.00 [MUTED]"), (0, True))
        vol_state = {"v": 0.50, "m": False}

        def fake_wpctl(argv: list[str]) -> tuple[int, str]:
            if argv[1] == "set-volume":
                vol_state["v"] += 0.05 if argv[-1].endswith("+") else -0.05
            elif argv[1] == "set-mute":
                vol_state["m"] = not vol_state["m"] if argv[3] == "toggle" else (argv[3] == "1")
            elif argv[1] == "get-volume":
                return (0, f"Volume: {vol_state['v']:.2f}{' [MUTED]' if vol_state['m'] else ''}")
            return (0, "")

        vc = ChangeAudioVolumeCommand(delta=5, runner=fake_wpctl)
        vc.on_recognized(gctx)
        vc.on_modifier(int(GestureModifier.WHEEL_UP), gctx)
        self.assertEqual(svc.status_reports[-1], "Volume 55%")
        vc.execute(gctx)
        self.assertEqual(svc.status_reports[-1], "Muted")

        # WebSearch: selected text -> opens browser; empty selection -> SearchBox
        svc.shell.clipboard_text = "OLD"
        opened: list[tuple[str, str]] = []

        def simulate_copy() -> None:
            if any(
                m["type"] == "inject_keys" and any(s.get("code") == KEY_C for s in m["steps"])
                for m in svc.transport.sent_messages
            ):
                svc.shell.clipboard_text = "GNOME 49"

        svc.transport.sent_messages.clear()
        svc.shell.on_clipboard_read_hook = simulate_copy
        ws = WebSearchCommand(
            engine_name="Bing",
            url_template="https://www.bing.com/search?q={0}",
            copy_wait_sec=0.0,
            launcher=lambda u, b: opened.append((u, b)) or True,
        )
        self.assertTrue(ws.execute(gctx).ok)
        self.assertEqual(opened, [("https://www.bing.com/search?q=GNOME+49", "")])
        self.assertEqual(svc.shell.clipboard_text, "OLD")

        svc.shell.on_clipboard_read_hook = None
        svc.transport.sent_messages.clear()
        self.assertTrue(ws.execute(gctx).ok)
        self.assertEqual(svc.search_box_requests, [("Bing", "https://www.bing.com/search?q={0}", "")])

        # GotoUrl, OpenFile, Pause, DoNothing
        urls: list[str] = []
        paths: list[str] = []
        self.assertTrue(GotoUrlCommand("almalinux.org", launcher=lambda u: urls.append(u) or True).execute(gctx).ok)
        self.assertEqual(urls, ["https://almalinux.org"])
        self.assertTrue(OpenFileCommand("/tmp", launcher=lambda p: paths.append(p) or True).execute(gctx).ok)
        self.assertEqual(paths, ["/tmp"])
        self.assertTrue(PauseWGesturesCommand().execute(gctx).ok)
        self.assertTrue(svc.is_paused())
        self.assertTrue(DoNothingCommand().execute(gctx).ok)


class TestContextMatcherAndLua(unittest.TestCase):
    """Verify multi-dimensional app matching priority and Lua 5.4 sandbox & 5s watchdog."""

    def test_multi_dimensional_app_matching_and_passthrough_precedence(self) -> None:
        cfg = default_config()
        cfg["disable_in_fullscreen"] = True
        gestures = {
            "schema_version": 1,
            "global": {
                "enabled": True,
                "intents": [
                    {
                        "id": "g-copy",
                        "name": "Copy",
                        "gesture": {"button": 1, "dirs": [0], "modifier": 0},
                        "execute_on_modifier": False,
                        "command": {"type": "hotkey", "mods": ["ctrl"], "keys": ["C"]},
                    },
                ],
            },
            "apps": [
                {
                    "id": "app-exe",
                    "name": "By Exe",
                    "icon_name": "",
                    "match": {"app_id": "", "wm_class": "", "exe_path": "code"},
                    "enabled": True,
                    "inherit_global": False,
                    "intents": [],
                },
                {
                    "id": "app-wm",
                    "name": "By WMClass",
                    "icon_name": "",
                    "match": {"app_id": "", "wm_class": "firefox", "exe_path": ""},
                    "enabled": True,
                    "inherit_global": True,
                    "intents": [],
                },
                {
                    "id": "app-id",
                    "name": "By AppId",
                    "icon_name": "",
                    "match": {"app_id": "org.mozilla.firefox", "wm_class": "", "exe_path": ""},
                    "enabled": False,
                    "inherit_global": True,
                    "intents": [],
                },
            ],
            "hot_corners": {},
            "rub_edges": {},
        }
        matcher = ContextMatcher(gestures, cfg)

        # app_id priority > wm_class priority > exe_path priority
        ctx_ff = WindowContext(app_id="org.mozilla.firefox.desktop", wm_class="firefox", exe_path="/usr/bin/code")
        matched = matcher.match_app(ctx_ff)
        self.assertIsNotNone(matched)
        assert matched is not None
        self.assertEqual(matched.id, "app-id")
        self.assertEqual(matcher.compute_passthrough_state(ctx_ff), (False, True, "blacklisted"))

        # exe basename match with inherit_global=False blocks global copy
        ctx_code = WindowContext(exe_path="/usr/share/code/code")
        self.assertIsNone(matcher.resolve_intent(Gesture(1, (0,), 0), ctx_code))

        # Precedence: locked > capture_ui > paused > blacklisted > fullscreen > ok
        ctx_fs = WindowContext(is_fullscreen=True)
        self.assertEqual(matcher.compute_passthrough_state(ctx_fs), (False, True, "fullscreen"))
        self.assertEqual(
            matcher.compute_passthrough_state(ctx_ff, paused=True, capture_mode=True, screen_locked=True),
            (False, True, "locked"),
        )
        self.assertEqual(
            matcher.compute_passthrough_state(ctx_ff, paused=True, capture_mode=True, screen_locked=False),
            (False, False, "capture_ui"),
        )

    def test_lua_54_sandbox_persistence_hooks_and_timeout_breaker(self) -> None:
        svc = _HarnessServices()
        gctx = GestureContext(
            services=svc,
            window=WindowContext(win_id=88, pid=1234, app_id="org.gnome.Ptyxis", title="Shell"),
            start_x=10,
            start_y=20,
            end_x=50,
            end_y=60,
            gesture_button=1,
        )
        if not is_lua54_available():
            cmd = ScriptCommand(script="return 1")
            res = cmd.execute(gctx)
            self.assertFalse(res.ok)
            self.assertIn("liblua", res.error)
            return

        # Persistent Lua 5.4 state + Context & WG bindings
        cmd = ScriptCommand(
            init_script="n = 0",
            script="n = n + 1; WG.ReportStatus(Context.AppId .. '#' .. tostring(n)); return n",
        )
        r1 = cmd.execute(gctx)
        r2 = cmd.execute(gctx)
        self.assertTrue(r1.ok and r2.ok)
        self.assertEqual((r1.message, r2.message), ("1", "2"))
        self.assertEqual(svc.status_reports[-1], "org.gnome.Ptyxis#2")
        cmd.close()

        # Timeout watchdog melts infinite loop, nested pcall loop, and long WG.Sleep
        sb = LuaSandbox(timeout_sec=0.15)
        try:
            with self.assertRaises(LuaTimeoutError):
                sb.execute("while true do end")
            with self.assertRaises(LuaTimeoutError):
                sb.execute("while true do pcall(function() while true do end end) end")
            with self.assertRaises(LuaTimeoutError):
                sb.execute("WG.Sleep(5000)")
            # Still usable afterwards
            self.assertEqual(sb.execute("return 21 * 2"), 42)
        finally:
            sb.close()


class TestEdgeInteractDetectorSpecAndLogic(unittest.TestCase):
    """Verify edgeDetector.js spec constants, multi-monitor seam filtering, and rub reversals."""

    def test_edge_detector_js_constants_match_feature_spec(self) -> None:
        js = (SHELL_DIR / "edgeDetector.js").read_text(encoding="utf-8")
        expected_consts = {
            "CORNER_HIT_PX": 3,
            "CORNER_DWELL_MS": 30,
            "CORNER_REARM_MARGIN_PX": 24,
            "CORNER_COOLDOWN_MS": 400,
            "EDGE_BAND_PX": 4,
            "RUB_WINDOW_MS": 700,
            "RUB_MIN_LEG_PX": 40,
            "RUB_REQUIRED_REVERSALS": 2,
            "RUB_COOLDOWN_MS": 800,
        }
        for name, val in expected_consts.items():
            m = re.search(rf"const\s+{name}\s*=\s*(\d+)", js)
            self.assertIsNotNone(m, f"Missing {name} in edgeDetector.js")
            assert m is not None
            self.assertEqual(int(m.group(1)), val, f"{name} mismatch in edgeDetector.js")

    def test_multimonitor_seam_exclusion_and_rub_reversal_model(self) -> None:
        # Mirror of isPhysicalOuterEdge + _processRubEdges from edgeDetector.js
        monitors = [
            {"x": 0, "y": 0, "width": 1920, "height": 1080},
            {"x": 1920, "y": 0, "width": 2560, "height": 1440},
        ]

        def is_outer(mon_idx: int, edge: str, x: int, y: int) -> bool:
            mon = monitors[mon_idx]
            for j, other in enumerate(monitors):
                if j == mon_idx:
                    continue
                if edge == "right" and abs(other["x"] - (mon["x"] + mon["width"])) <= 2:
                    if other["y"] - 2 <= y < other["y"] + other["height"] + 2:
                        return False
                if edge == "left" and abs((other["x"] + other["width"]) - mon["x"]) <= 2:
                    if other["y"] - 2 <= y < other["y"] + other["height"] + 2:
                        return False
            return True

        # Shared inner seam at x=1920 for y=500 must NOT trigger on either monitor
        self.assertFalse(is_outer(0, "right", 1919, 500))
        self.assertFalse(is_outer(1, "left", 1920, 500))
        # Outer left of mon0 and outer right of mon1 ARE physical outer edges
        self.assertTrue(is_outer(0, "left", 0, 500))
        self.assertTrue(is_outer(1, "right", 4479, 500))
        # Lower non-overlapping segment of mon1's left edge (y=1300 > 1080) IS an outer edge
        self.assertTrue(is_outer(1, "left", 1920, 1300))

        # Reversal sequence along right edge (Y axis): >= 40px leg + 2 reversals within 700ms
        reversals: list[int] = []
        anchor = 500
        extreme = 500
        direction = 0
        triggered = False
        samples = [
            (500, 100),
            (550, 150),  # +50px -> dir=+1
            (505, 250),  # -45px -> reversal #1, dir=-1
            (555, 380),  # +50px -> reversal #2, dir=+1 -> TRIGGER!
        ]
        for coord, now_ms in samples:
            cutoff = now_ms - 700
            reversals = [t for t in reversals if t >= cutoff]
            if direction == 0:
                if abs(coord - anchor) >= 40:
                    direction = 1 if (coord - anchor) > 0 else -1
                    extreme = coord
            elif (coord - extreme) * direction > 0:
                extreme = coord
            elif (extreme - coord) * direction >= 40:
                reversals.append(now_ms)
                direction = -direction
                anchor = extreme
                extreme = coord
                if len(reversals) >= 2:
                    triggered = True
                    break
        self.assertTrue(triggered)


if __name__ == "__main__":
    unittest.main()
