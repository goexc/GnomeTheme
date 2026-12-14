"""Wave 12 P0-E Security, GNOME 49 Compatibility & Anti-Lockout Hardening Tests.

Verifies:
- windowTracker.js: pickWindow() Main.popModal(grab) cleanup on error, GNOME 47-49 cursor
  fallback (_setCrosshairCursor), and GNOME 49-safe is_maximized / 0-arg maximize/unmaximize.
- inputd C11 hardening: protocol.c NUL bounds on \\uXXXX, int64 float range guard, and
  > WG_MAX_INJECT_STEPS rejection; ipc_server.c LOCKED_HINT=yes + STATE=active + lock-screen
  rejection; main.c handshake_done enforcement & ungrab/disconnect batch break; evdev_mgr.c
  EVIOCGKEY grab deferral & bounded inotify IN_DELETE state-machine cleanup.
- daemon Python hardening: lua_runtime.py 504<=ver<505 ABI lock, sandbox stripping of
  os.execute/os.exit/io/package/debug/dofile/loadfile/collectgarbage from _G & _LOADED,
  NUL-safe push_str via c_void_p, and lua_checkstack; inputd_client.py WGESTURES_INPUTD_SOCKET
  resolution, HUP drain-before-disconnect, and GLib watch single-removal; app.py/shell_client.py
  <=250ms hot-path D-Bus timeout with cached-context fallback.
"""

from __future__ import annotations

import ctypes
import os
import re
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

WG_ROOT = Path(__file__).resolve().parent.parent
DAEMON_ROOT = WG_ROOT / "daemon"
SHELL_DIR = WG_ROOT / "shell-extension" / "wgestures-shell@wgestures-linux"
INPUTD_SRC = WG_ROOT / "inputd" / "src"

if str(DAEMON_ROOT) not in sys.path:
    sys.path.insert(0, str(DAEMON_ROOT))

from wgestures_daemon.app import WGesturesDaemon
from wgestures_daemon.context_matcher import WindowContext
from wgestures_daemon.inputd_client import (
    DEFAULT_SOCKET_PATH,
    InputdClient,
    MockInputdTransport,
    UnixSocketInputdTransport,
    resolve_socket_path,
)
from wgestures_daemon.lua_runtime import (
    _BOOTSTRAP_LUA,
    LuaRuntimeUnavailableError,
    _Lua54Bindings,
    load_lua54_bindings,
)
from wgestures_daemon.shell_client import HOT_PATH_DBUS_TIMEOUT_MS, MockShellClient


class TestWindowTrackerGnome49Hardening(unittest.TestCase):
    """Verify GNOME 49 anti-lockout modal cleanup, cursor fallback, and maximize/unmaximize."""

    def setUp(self) -> None:
        self.wt_path = SHELL_DIR / "windowTracker.js"
        self.wt_js = self.wt_path.read_text(encoding="utf-8")

    def test_node_syntax_check_passes(self) -> None:
        node_bin = shutil.which("node")
        if not node_bin:
            self.skipTest("node not installed")
        proc = subprocess.run(
            [node_bin, "--check", str(self.wt_path)],
            capture_output=True,
            text=True,
            check=False,
        )
        self.assertEqual(proc.returncode, 0, f"node --check failed: {proc.stderr}")

    def test_pick_window_pops_modal_on_error_and_uses_safe_cursor_helper(self) -> None:
        # Must define _setCrosshairCursor with GNOME 49 Clutter.CursorType primary and Meta.Cursor fallback
        self.assertIn("_setCrosshairCursor(enabled)", self.wt_js)
        self.assertIn("global.stage?.set_cursor_type", self.wt_js)
        self.assertIn("Clutter.CursorType.CROSSHAIR", self.wt_js)
        self.assertIn("Clutter.CursorType.DEFAULT", self.wt_js)
        self.assertIn("global.display?.set_cursor", self.wt_js)
        self.assertIn("Meta.Cursor.CROSSHAIR", self.wt_js)
        self.assertIn("Meta.Cursor.DEFAULT", self.wt_js)

        # Extract pickWindow() catch block and assert Main.popModal(grab) is called when grab is non-null
        m = re.search(
            r"grab\s*=\s*Main\.pushModal\([^\n]+\);\s*.*?\}\s*catch\s*\(e\)\s*\{(.*?)resolve\('\{\"cancelled\":true\}'\);",
            self.wt_js,
            re.DOTALL,
        )
        self.assertIsNotNone(m, "Could not locate pickWindow pushModal try/catch block")
        assert m is not None
        catch_body = m.group(1)
        self.assertIn("if (grab)", catch_body)
        self.assertIn("Main.popModal(grab)", catch_body)
        self.assertIn("this._setCrosshairCursor(false)", catch_body)

    def test_gnome49_maximize_unmaximize_and_is_maximized_probing(self) -> None:
        # Must NOT rely on non-existent set_maximize_flags / set_unmaximize_flags
        self.assertNotIn("set_maximize_flags", self.wt_js)
        self.assertNotIn("set_unmaximize_flags", self.wt_js)

        # Must probe typeof win.is_maximized === 'function' and guard Meta.MaximizeFlags
        self.assertIn("typeof win.is_maximized === 'function'", self.wt_js)
        self.assertIn("win.maximize()", self.wt_js)
        self.assertIn("win.unmaximize()", self.wt_js)
        self.assertIn("win.maximize(Meta.MaximizeFlags.BOTH)", self.wt_js)
        self.assertIn("win.unmaximize(Meta.MaximizeFlags.BOTH)", self.wt_js)
        self.assertIn("instanceof TypeError", self.wt_js)


class TestInputdC11Hardening(unittest.TestCase):
    """Verify C11 inputd security, bounds, handshake, and grab safety fixes."""

    def test_protocol_c_nul_bounds_int64_range_and_max_steps_rejection(self) -> None:
        src = (INPUTD_SRC / "protocol.c").read_text(encoding="utf-8")

        # \uXXXX NUL-bounds check before hex_val
        u_match = re.search(r"case 'u':\s*\{(.*?)break;", src, re.DOTALL)
        self.assertIsNotNone(u_match)
        assert u_match is not None
        u_body = u_match.group(1)
        self.assertIn("c->p[0] == '\\0'", u_body)
        self.assertIn("c->p[3] == '\\0'", u_body)
        self.assertLess(u_body.index("c->p[3] == '\\0'"), u_body.index("hex_val(c->p[0])"))

        # (int64_t)d UB guard via isfinite + [-2^63, 2^63)
        self.assertIn("#include <math.h>", src)
        self.assertIn("isfinite(d)", src)
        self.assertIn("-9223372036854775808.0", src)
        self.assertIn("9223372036854775808.0", src)

        # parse_inject_steps must return -1 when *out_count >= max_steps (never silently drop trailing up)
        steps_match = re.search(
            r"static int parse_inject_steps\([^\)]+\)\s*\{(.*?)\n\}",
            src,
            re.DOTALL,
        )
        self.assertIsNotNone(steps_match)
        assert steps_match is not None
        steps_body = steps_match.group(1)
        self.assertRegex(steps_body, r"if\s*\(\*out_count\s*>=\s*max_steps\)\s*\{\s*return\s+-1;")

    def test_ipc_server_c_rejects_locked_hint_lock_screen_and_missing_state(self) -> None:
        src = (INPUTD_SRC / "ipc_server.c").read_text(encoding="utf-8")
        fn_match = re.search(
            r"bool wg_ipc_verify_peer_uid\([^\)]+\)\s*\{(.*?)\n\}",
            src,
            re.DOTALL,
        )
        self.assertIsNotNone(fn_match)
        assert fn_match is not None
        body = fn_match.group(1)

        # Require explicit STATE=active (do NOT default state_ok = true)
        self.assertIn("bool state_ok = false;", body)
        self.assertNotIn("bool state_ok = true;", body)
        # Reject lock-screen class and LOCKED_HINT=yes
        self.assertIn("lock-screen", body)
        self.assertIn("LOCKED_HINT=", body)
        self.assertIn("!locked", body)

    def test_main_c_enforces_handshake_and_breaks_batch_on_ungrab_or_disconnect(self) -> None:
        src = (INPUTD_SRC / "main.c").read_text(encoding="utf-8")

        # handle_ipc_line must gate non-hello/ping messages on app->ipc.handshake_done
        ipc_match = re.search(
            r"static void handle_ipc_line\([^\)]+\)\s*\{(.*?)\n\}",
            src,
            re.DOTALL,
        )
        self.assertIsNotNone(ipc_match)
        assert ipc_match is not None
        ipc_body = ipc_match.group(1)
        self.assertIn("!app->ipc.handshake_done", ipc_body)
        self.assertIn("WG_IN_MSG_HELLO", ipc_body)
        self.assertIn("WG_IN_MSG_PING", ipc_body)
        self.assertIn("WG_OUT_EV_ERROR", ipc_body)

        # read_evdev_device must stop batch loop when ungrabbed or disconnected
        rd_match = re.search(
            r"static void read_evdev_device\([^\)]+\)\s*\{(.*?)\n\}",
            src,
            re.DOTALL,
        )
        self.assertIsNotNone(rd_match)
        assert rd_match is not None
        rd_body = rd_match.group(1)
        self.assertIn("was_grabbed && !dev->grabbed", rd_body)
        self.assertIn("app->ipc.client_fd < 0", rd_body)
        self.assertIn("break;", rd_body)

        # inotify handler must forward IN_DELETE removal to wg_sm_on_device_removed
        self.assertIn("wg_evdev_handle_inotify(&app.evdev, &removed_mouse, &removed_kbd)", src)
        self.assertIn("wg_sm_on_device_removed(&app.sm, removed_mouse, removed_kbd)", src)

    def test_evdev_mgr_c_bounds_checks_inotify_and_defers_grab_when_keys_held(self) -> None:
        src = (INPUTD_SRC / "evdev_mgr.c").read_text(encoding="utf-8")
        self.assertIn("EVIOCGKEY", src)
        self.assertIn("EVIOCGBIT(EV_KEY", src)
        self.assertIn("device_has_pressed_keys", src)
        self.assertIn("sizeof(struct inotify_event)", src)
        self.assertIn("ie->len > (size_t)(end - payload)", src)
        self.assertIn("out_removed_mouse", src)
        self.assertIn("out_removed_kbd", src)


class TestDaemonPythonHardening(unittest.TestCase):
    """Verify Lua sandbox hardening, inputd socket/watch safety, and hot-path D-Bus timeout."""

    def test_lua_bootstrap_strips_all_dangerous_globals_and_registry_loaded(self) -> None:
        for dangerous_cleanup in (
            'reg["_LOADED"]',
            "loaded.io = nil",
            "loaded.os = nil",
            "loaded.package = nil",
            "loaded.debug = nil",
            "package.loadlib = nil",
            "os.execute = nil",
            "os.exit = nil",
            "os.remove = nil",
            "os.rename = nil",
            "os.tmpname = nil",
            "io = nil",
            "package = nil",
            "debug = nil",
            "dofile = nil",
            "loadfile = nil",
            "require = nil",
            "collectgarbage = nil",
        ):
            self.assertIn(dangerous_cleanup, _BOOTSTRAP_LUA)

    def test_load_lua54_bindings_rejects_lua_55_abi(self) -> None:
        class _FakeLua55Lib:
            class _VersionFn:
                argtypes: list[object] = []
                restype: object = None

                def __call__(self, _state: object) -> float:
                    return 505.0

            lua_version = _VersionFn()

        with mock.patch("wgestures_daemon.lua_runtime._cached_bindings", None):
            with mock.patch("ctypes.CDLL", return_value=_FakeLua55Lib()):
                with self.assertRaises(LuaRuntimeUnavailableError) as ctx:
                    load_lua54_bindings(force_reload=True)
                self.assertIn("not in [504, 505)", str(ctx.exception))

    def test_lua_push_str_sanitizes_embedded_nul_bytes_via_void_pointer(self) -> None:
        captured: list[tuple[int, bytes, int]] = []

        class _DummyFn:
            argtypes: list[object] = []
            restype: object = None

            def __call__(self, *args: object) -> int:
                return 1

        class _PushLStringFn:
            argtypes: list[object] = []
            restype: object = None

            def __call__(self, state: int, ptr: ctypes.c_void_p, length: int) -> int:
                raw = ctypes.string_at(ptr.value, length) if length > 0 else b""
                captured.append((state, raw, length))
                return 0

        class _FakeLib:
            def __init__(self) -> None:
                self.lua_pushlstring = _PushLStringFn()

            def __getattr__(self, _name: str) -> _DummyFn:
                return _DummyFn()

        fake_lib = _FakeLib()
        bindings = _Lua54Bindings(fake_lib, "fake-liblua-5.4.so")  # type: ignore[arg-type]
        # Verify c_void_p argtype (NOT c_char_p)
        self.assertIs(fake_lib.lua_pushlstring.argtypes[1], ctypes.c_void_p)
        bindings.push_str(1234, "hello\x00world\x00!")
        self.assertEqual(captured, [(1234, b"helloworld!", 11)])

    def test_lua_update_context_table_guards_stack_with_lua_checkstack(self) -> None:
        src = (DAEMON_ROOT / "wgestures_daemon" / "lua_runtime.py").read_text(encoding="utf-8")
        m = re.search(r"def _update_context_table\([^\)]+\).*?(?=\n    def )", src, re.DOTALL)
        self.assertIsNotNone(m)
        assert m is not None
        self.assertIn("lua_checkstack", m.group(0))

    def test_resolve_socket_path_honors_wgestures_inputd_socket_and_legacy_fallback(self) -> None:
        with mock.patch.dict(
            os.environ,
            {"WGESTURES_INPUTD_SOCKET": "/tmp/primary.sock", "WGESTURES_INPUTD_SOCK": "/tmp/legacy.sock"},
            clear=False,
        ):
            self.assertEqual(resolve_socket_path(), "/tmp/primary.sock")
            self.assertEqual(resolve_socket_path("/tmp/override.sock"), "/tmp/override.sock")

        with mock.patch.dict(os.environ, {"WGESTURES_INPUTD_SOCK": "/tmp/legacy.sock"}, clear=False):
            os.environ.pop("WGESTURES_INPUTD_SOCKET", None)
            self.assertEqual(resolve_socket_path(), "/tmp/legacy.sock")

        with mock.patch.dict(os.environ, {}, clear=False):
            os.environ.pop("WGESTURES_INPUTD_SOCKET", None)
            os.environ.pop("WGESTURES_INPUTD_SOCK", None)
            self.assertEqual(resolve_socket_path(), DEFAULT_SOCKET_PATH)

    def test_unix_transport_drains_before_hup_without_double_removing_glib_watch(self) -> None:
        class _FakeIOCondition:
            IN = 1
            OUT = 2
            ERR = 4
            HUP = 8

        class _FakeGLib:
            IOCondition = _FakeIOCondition
            PRIORITY_HIGH = -100
            removed_ids: list[int] = []

            @classmethod
            def source_remove(cls, sid: int) -> bool:
                cls.removed_ids.append(sid)
                return True

            @classmethod
            def idle_add(cls, fn, *args) -> int:
                fn(*args)
                return 99

        class _FakeSocket:
            def __init__(self) -> None:
                self._chunks = [b'{"type":"error","code":"handshake_required"}\n', b""]
                self.closed = False

            def recv(self, _n: int) -> bytes:
                return self._chunks.pop(0) if self._chunks else b""

            def close(self) -> None:
                self.closed = True

        received: list[dict] = []
        disconnected: list[str] = []
        transport = UnixSocketInputdTransport("/tmp/unused.sock")
        transport._sock = _FakeSocket()  # type: ignore[assignment]
        transport._connected = True
        transport._read_watch_id = 42
        transport._on_message = received.append
        transport._on_disconnect = disconnected.append

        _FakeGLib.removed_ids.clear()
        with mock.patch("wgestures_daemon.inputd_client.GLib", _FakeGLib):
            keep = transport._on_io_readable(10, _FakeIOCondition.IN | _FakeIOCondition.HUP)

        # Must have drained the trailing error frame BEFORE disconnecting
        self.assertFalse(keep)
        self.assertEqual(received, [{"type": "error", "code": "handshake_required"}])
        self.assertEqual(len(disconnected), 1)
        # Watch 42 is removed by GLib because callback returned False — NEVER via GLib.source_remove(42)
        self.assertNotIn(42, _FakeGLib.removed_ids)

    def test_hot_path_dbus_timeout_and_cached_context_fallback(self) -> None:
        # Must stay well below inputd's 500ms watchdog
        self.assertLessEqual(HOT_PATH_DBUS_TIMEOUT_MS, 250)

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
                cached = WindowContext(x=200, y=300, win_id=777, app_id="org.cached.App")
                shell.emit_active_context_changed(cached)
                shell.focused_context_calls = 0
                shell.simulate_pointer_timeout = True

                resolved = daemon._resolve_target_context()
                self.assertEqual(resolved, cached)
                self.assertEqual(shell.last_context_timeout_ms, HOT_PATH_DBUS_TIMEOUT_MS)
                # Must NOT chain a second blocking get_focused_context() call after pointer timeout
                self.assertEqual(shell.focused_context_calls, 0)
            finally:
                daemon.shutdown()


if __name__ == "__main__":
    unittest.main()
