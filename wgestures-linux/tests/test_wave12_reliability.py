"""Wave 12 Phase 2 Reliability, Performance & Packaging Hardening Tests for WGestures for Linux.

Covers:
- POSIX flock locking (with Windows fallback) in daemon & UI config stores + $WGESTURES_CONFIG_DIR parity
- CmdCommand WG_* environment variable passthrough via `env` for single-instance terminals (ptyxis/gnome-terminal)
- edgeDetector.js isPhysicalOuterCorner multi-monitor seam exclusion + adaptive polling + stage motion cleanup
- trailOverlay.js active-monitor sizing + single-pass cr.strokePreserve() + cached PangoLayout
- EditGestureDialog guaranteed capture_mode=False cleanup on destroy/close-request/unmap/exception
- systemd DevicePolicy=closed + DeviceAllow, custom --prefix launchers in install.sh, opt-in WERROR in Makefile
"""

from __future__ import annotations

import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import threading
import types
import unittest
from pathlib import Path
from unittest import mock

WG_ROOT = Path(__file__).resolve().parent.parent
DAEMON_ROOT = WG_ROOT / "daemon"
UI_ROOT = WG_ROOT / "ui"
SHELL_DIR = WG_ROOT / "shell-extension" / "wgestures-shell@wgestures-linux"

for _p in (str(DAEMON_ROOT), str(UI_ROOT)):
    if _p not in sys.path:
        sys.path.insert(0, _p)

from wgestures_daemon import config as daemon_config
from wgestures_daemon.commands.base import GestureContext
from wgestures_daemon.commands.cmd import CmdCommand, build_terminal_argv
from wgestures_daemon.context_matcher import WindowContext
from wgestures_ui import config_store as ui_config


def _run_node_eval(js_code: str) -> str:
    node_bin = shutil.which("node")
    if not node_bin:
        raise unittest.SkipTest("node not installed")
    proc = subprocess.run(
        [node_bin, "--input-type=module", "-e", js_code],
        capture_output=True,
        text=True,
        check=False,
    )
    if proc.returncode != 0:
        raise AssertionError(f"Node eval failed: {proc.stderr}")
    return proc.stdout.strip()


class TestConfigFlockAndEnvParity(unittest.TestCase):
    """Verify flock locking and $WGESTURES_CONFIG_DIR consistency between daemon and UI."""

    def test_wgestures_config_dir_env_matches_between_daemon_and_ui(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            custom_dir = Path(td) / "custom-wg-cfg"
            with mock.patch.dict(os.environ, {"WGESTURES_CONFIG_DIR": str(custom_dir)}, clear=False):
                self.assertEqual(daemon_config.resolve_config_dir(), custom_dir)
                self.assertEqual(ui_config.get_config_dir(), custom_dir)

            xdg_dir = Path(td) / "xdg-root"
            with mock.patch.dict(os.environ, {"XDG_CONFIG_HOME": str(xdg_dir)}, clear=False):
                os.environ.pop("WGESTURES_CONFIG_DIR", None)
                self.assertEqual(daemon_config.resolve_config_dir(), xdg_dir / "wgestures-linux")
                self.assertEqual(ui_config.get_config_dir(), xdg_dir / "wgestures-linux")

    def test_daemon_and_ui_config_stores_use_posix_flock_when_available(self) -> None:
        events: list[tuple[str, int]] = []

        class _FakeFcntl:
            LOCK_SH = 1
            LOCK_EX = 2
            LOCK_UN = 8

            @staticmethod
            def flock(_fd: int, op: int) -> None:
                events.append(("flock", op))

        with tempfile.TemporaryDirectory() as td:
            cfg_dir = Path(td)
            with (
                mock.patch.object(daemon_config, "_fcntl", _FakeFcntl),
                mock.patch.object(ui_config, "_fcntl", _FakeFcntl),
            ):
                d_store = daemon_config.ConfigStore(config_dir=cfg_dir)
                d_store.save_config()
                self.assertIn(("flock", _FakeFcntl.LOCK_EX), events)
                self.assertIn(("flock", _FakeFcntl.LOCK_UN), events)

                events.clear()
                u_store = ui_config.ConfigStore(config_dir=cfg_dir)
                u_store.load()
                self.assertIn(("flock", _FakeFcntl.LOCK_SH), events)
                self.assertIn(("flock", _FakeFcntl.LOCK_UN), events)

                events.clear()
                u_store.config["language"] = "en"
                u_store.save_config(notify=False)
                self.assertIn(("flock", _FakeFcntl.LOCK_EX), events)
                self.assertIn(("flock", _FakeFcntl.LOCK_UN), events)
                self.assertTrue((cfg_dir / ".config.lock").exists())

    def test_concurrent_daemon_and_ui_writes_never_corrupt_json(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            cfg_dir = Path(td)
            d_store = daemon_config.ConfigStore(config_dir=cfg_dir)
            u_store = ui_config.ConfigStore(config_dir=cfg_dir)
            d_store.save_config()
            u_store.load()

            errors: list[BaseException] = []

            def _writer(store, is_ui: bool) -> None:
                try:
                    for i in range(25):
                        if is_ui:
                            store.config["max_gesture_steps"] = 10 + (i % 5)
                            store.save_config(notify=False)
                            store.load()
                        else:
                            store.config["effective_move"] = 20 + (i % 10)
                            store.save_config()
                            store.load(create_missing=False)
                except BaseException as exc:  # pragma: no cover
                    errors.append(exc)

            t1 = threading.Thread(target=_writer, args=(d_store, False))
            t2 = threading.Thread(target=_writer, args=(u_store, True))
            t1.start()
            t2.start()
            t1.join(timeout=10.0)
            t2.join(timeout=10.0)

            self.assertEqual(errors, [])
            parsed = json.loads((cfg_dir / "config.json").read_text(encoding="utf-8"))
            self.assertEqual(parsed["schema_version"], 1)


class TestCmdTerminalEnvPassthrough(unittest.TestCase):
    """Verify single-instance terminals receive WG_* variables explicitly via `env`."""

    def test_ptyxis_and_gnome_terminal_pass_wg_env_vars_explicitly(self) -> None:
        gctx = GestureContext(
            services=None,
            window=WindowContext(win_id=4242, pid=7777),
            start_x=100,
            start_y=200,
            end_x=300,
            end_y=400,
        )
        for term in ("ptyxis", "gnome-terminal"):
            captured: list[tuple[list[str], str, dict[str, str]]] = []
            cmd = CmdCommand(
                code="# Test\necho $WG_PROCID",
                show_window=True,
                auto_working_dir=False,
                spawner=lambda argv, cwd, env: captured.append((argv, cwd, env)) or True,
            )
            with mock.patch(
                "wgestures_daemon.commands.cmd.shutil.which",
                side_effect=lambda name, t=term: f"/usr/bin/{t}" if name == t else None,
            ):
                res = cmd.execute(gctx)
            self.assertTrue(res.ok)
            argv = captured[0][0]
            self.assertEqual(argv[0], term)
            self.assertIn("--", argv)
            dash_idx = argv.index("--")
            inner = argv[dash_idx + 1 :]
            self.assertEqual(inner[0], "env")
            for pair in (
                "WG_PROCID=7777",
                "WG_WINID=4242",
                "WG_STARTPOINT_X=100",
                "WG_STARTPOINT_Y=200",
                "WG_ENDPOINT_X=300",
                "WG_ENDPOINT_Y=400",
            ):
                self.assertIn(pair, inner)
            self.assertIn("/bin/bash", inner)

        # Backward compatibility when wg_env is omitted
        with mock.patch(
            "wgestures_daemon.commands.cmd.shutil.which",
            side_effect=lambda name: "/usr/bin/ptyxis" if name == "ptyxis" else None,
        ):
            argv_plain = build_terminal_argv("echo hi", "/tmp")
            self.assertEqual(argv_plain[:3], ["ptyxis", "--working-directory=/tmp", "--"])
            self.assertEqual(argv_plain[3], "/bin/bash")


class TestShellExtensionPerfAndMultiMonitor(unittest.TestCase):
    """Verify trailOverlay.js and edgeDetector.js multi-monitor & performance upgrades."""

    def test_trail_overlay_active_monitor_sizing_stroke_preserve_and_pango_cache(self) -> None:
        js_path = SHELL_DIR / "trailOverlay.js"
        src = js_path.read_text(encoding="utf-8")

        # 1. Node syntax check
        node_bin = shutil.which("node")
        if node_bin:
            proc = subprocess.run([node_bin, "--check", str(js_path)], capture_output=True, text=True, check=False)
            self.assertEqual(proc.returncode, 0, proc.stderr)

        # 2. Must use computeActiveMonitorGeometry (NOT bounding-box minX/maxX union loop)
        self.assertIn("export function computeActiveMonitorGeometry(", src)
        self.assertNotIn("minX = Infinity", src)

        # 3. Execute actual computeActiveMonitorGeometry on dual-4K monitors in Node
        fn_match = re.search(
            r"export function computeActiveMonitorGeometry\([^)]+\)\s*\{.*?\n\}",
            src,
            re.DOTALL,
        )
        self.assertIsNotNone(fn_match)
        assert fn_match is not None
        out = _run_node_eval(
            fn_match.group(0).replace("export ", "")
            + """
const dual4k = [
    {x: 0, y: 0, width: 3840, height: 2160},
    {x: 3840, y: 0, width: 3840, height: 2160},
];
const g0 = computeActiveMonitorGeometry(dual4k, 0, 0, 7680, 2160);
const g1 = computeActiveMonitorGeometry(dual4k, 1, 0, 7680, 2160);
console.log(JSON.stringify({g0, g1}));
"""
        )
        parsed = json.loads(out)
        self.assertEqual(parsed["g0"], {"x": 0, "y": 0, "width": 3840, "height": 2160})
        self.assertEqual(parsed["g1"], {"x": 3840, "y": 0, "width": 3840, "height": 2160})

        # 4. _drawTrailPath builds Bezier path ONCE and uses cr.strokePreserve()
        draw_match = re.search(r"_drawTrailPath\(cr\)\s*\{.*?\n    \}", src, re.DOTALL)
        self.assertIsNotNone(draw_match)
        assert draw_match is not None
        draw_body = draw_match.group(0)
        self.assertEqual(draw_body.count("this._buildSmoothPath(cr)"), 1)
        self.assertGreaterEqual(draw_body.count("cr.strokePreserve()"), 2)

        # 5. PangoLayout & FontDescription cached across repaints and cleared in destroy()
        self.assertIn("this._primaryLayout", src)
        self.assertIn("this._secondaryLayout", src)
        self.assertIn("PangoCairo.update_layout(cr, this._primaryLayout)", src)
        self.assertIn("PangoCairo.update_layout(cr, this._secondaryLayout)", src)
        self.assertIn("this._primaryLayout = null;", src)
        self.assertIn("this._secondaryLayout = null;", src)

    def test_edge_detector_hot_corner_seam_exclusion_and_adaptive_polling(self) -> None:
        js_path = SHELL_DIR / "edgeDetector.js"
        src = js_path.read_text(encoding="utf-8")

        node_bin = shutil.which("node")
        if node_bin:
            proc = subprocess.run([node_bin, "--check", str(js_path)], capture_output=True, text=True, check=False)
            self.assertEqual(proc.returncode, 0, proc.stderr)

        # 1. Must call isPhysicalOuterCorner in both _processHotCorners and _isNearAnyActiveZone
        self.assertIn("export function isPhysicalOuterCorner(", src)
        hc_match = re.search(r"_processHotCorners\([^)]+\)\s*\{.*?\n    \}", src, re.DOTALL)
        self.assertIsNotNone(hc_match)
        assert hc_match is not None
        self.assertIn("isPhysicalOuterCorner(monitors, monIdx, hitCorner", hc_match.group(0))

        near_match = re.search(r"_isNearAnyActiveZone\([^)]+\)\s*\{.*?\n    \}", src, re.DOTALL)
        self.assertIsNotNone(near_match)
        assert near_match is not None
        self.assertIn("isPhysicalOuterCorner(monitors, monIdx, corner", near_match.group(0))

        # 2. Execute real isPhysicalOuterEdge + isPhysicalOuterCorner in Node on asymmetric dual-monitor layout
        edge_fn = re.search(r"export function isPhysicalOuterEdge\([^)]+\)\s*\{.*?\n\}", src, re.DOTALL)
        anchor_fn = re.search(r"function cornerAnchorPoint\([^)]+\)\s*\{.*?\n\}", src, re.DOTALL)
        corner_fn = re.search(r"export function isPhysicalOuterCorner\([^)]+\)\s*\{.*?\n\}", src, re.DOTALL)
        self.assertIsNotNone(edge_fn)
        self.assertIsNotNone(anchor_fn)
        self.assertIsNotNone(corner_fn)
        assert edge_fn and anchor_fn and corner_fn
        js_eval = (
            "const SEAM_TOLERANCE_PX = 2;\n"
            "const CORNER_EDGES = {left_top:['left','top'], right_top:['right','top'], left_bottom:['left','bottom'], right_bottom:['right','bottom']};\n"
            + edge_fn.group(0).replace("export ", "")
            + "\n"
            + anchor_fn.group(0)
            + "\n"
            + corner_fn.group(0).replace("export ", "")
            + """
const mons = [
    {x: 0, y: 0, width: 1920, height: 1080},
    {x: 1920, y: 0, width: 2560, height: 1440},
];
console.log(JSON.stringify({
    m0_lt: isPhysicalOuterCorner(mons, 0, 'left_top', 0, 0),
    m0_rt_seam: isPhysicalOuterCorner(mons, 0, 'right_top', 1919, 0),
    m0_rb_seam: isPhysicalOuterCorner(mons, 0, 'right_bottom', 1919, 1079),
    m1_lt_seam: isPhysicalOuterCorner(mons, 1, 'left_top', 1920, 0),
    m1_lb_outer: isPhysicalOuterCorner(mons, 1, 'left_bottom', 1920, 1439),
    m1_rt_outer: isPhysicalOuterCorner(mons, 1, 'right_top', 4479, 0),
}));
"""
        )
        res = json.loads(_run_node_eval(js_eval))
        self.assertTrue(res["m0_lt"])
        self.assertFalse(res["m0_rt_seam"])
        self.assertFalse(res["m0_rb_seam"])
        self.assertFalse(res["m1_lt_seam"])
        self.assertTrue(res["m1_lb_outer"])
        self.assertTrue(res["m1_rt_outer"])

        # 3. Adaptive polling (lower idle cadence + stationary backoff + stage motion wake & disconnect)
        self.assertIn("STATIONARY_POLL_MS", src)
        self.assertIn("NEAR_IDLE_POLL_MS", src)
        self.assertIn("_connectStageMotion()", src)
        self.assertIn("_disconnectStageMotion()", src)
        self.assertIn("global.stage.disconnect(this._stageMotionId)", src)


class TestEditGestureDialogCaptureCleanup(unittest.TestCase):
    """Verify EditGestureDialog always resets capture_mode=False on abnormal close, destroy, or error."""

    def test_edit_gesture_dialog_wires_destroy_unmap_close_request_and_finally_cleanup(self) -> None:
        dlg_path = UI_ROOT / "wgestures_ui" / "dialogs.py"
        src = dlg_path.read_text(encoding="utf-8")
        self.assertIn('self.connect("close-request", self._on_close_request)', src)
        self.assertIn('self.connect("destroy", self._on_destroy)', src)
        self.assertIn('self.connect("unmap", self._on_unmap)', src)

        # Headlessly test EditGestureDialog cleanup logic via minimal gi stub
        gi_mod = types.ModuleType("gi")
        gi_mod.require_version = lambda *_a: None
        gi_repo = types.ModuleType("gi.repository")

        class _FakeWindow:
            def __init__(self, **_kw) -> None:
                self.closed = False

            def close(self) -> None:
                self.closed = True

        gi_repo.Gtk = types.SimpleNamespace(Window=_FakeWindow)
        gi_repo.Gdk = types.SimpleNamespace(KEY_Escape=0xFF1B, ModifierType=int)
        gi_repo.Gio = types.SimpleNamespace(AsyncResult=object, AppInfo=object, ThemedIcon=object, DesktopAppInfo=object)
        gi_repo.GLib = types.SimpleNamespace(Error=Exception)
        gi_mod.repository = gi_repo

        with mock.patch.dict(sys.modules, {"gi": gi_mod, "gi.repository": gi_repo}):
            sys.modules.pop("wgestures_ui.dialogs", None)
            import importlib

            mod = importlib.import_module("wgestures_ui.dialogs")
            try:
                # 1. Abnormal destroy when _unsub_capture raises -> stop_capture_mode MUST still execute once
                dbus = mock.MagicMock()
                dlg = object.__new__(mod.EditGestureDialog)
                dlg._dbus = dbus
                dlg._capture_active = True
                dlg._unsub_capture = mock.MagicMock(side_effect=RuntimeError("signal gone"))
                with self.assertRaises(RuntimeError):
                    dlg._on_destroy(dlg)
                dbus.stop_capture_mode.assert_called_once()
                self.assertFalse(dlg._capture_active)

                # 2. Idempotent second cleanup on close-request / unmap does NOT double-call stop_capture_mode
                dlg._on_close_request(dlg)
                dlg._on_unmap(dlg)
                dbus.stop_capture_mode.assert_called_once()

                # 3. _on_ok_clicked when _on_accept raises still resets capture_mode & closes in finally
                dbus2 = mock.MagicMock()
                dlg2 = object.__new__(mod.EditGestureDialog)
                dlg2.closed = False
                dlg2._dbus = dbus2
                dlg2._capture_active = True
                dlg2._unsub_capture = mock.MagicMock()
                dlg2._gesture = {"button": 1, "dirs": [0], "modifier": 0}
                dlg2._ok_btn = mock.MagicMock(get_sensitive=lambda: True)
                dlg2._name_entry = mock.MagicMock(get_text=lambda: "Copy")
                dlg2._on_accept = mock.MagicMock(side_effect=ValueError("boom"))
                with self.assertRaises(ValueError):
                    dlg2._on_ok_clicked(None)
                dbus2.stop_capture_mode.assert_called_once()
                self.assertFalse(dlg2._capture_active)
                self.assertTrue(dlg2.closed)
            finally:
                sys.modules.pop("wgestures_ui.dialogs", None)


class TestPackagingHardening(unittest.TestCase):
    """Verify systemd DevicePolicy, custom --prefix launcher wrappers, and opt-in -Werror."""

    def test_inputd_systemd_service_enforces_closed_device_policy(self) -> None:
        unit = (WG_ROOT / "inputd" / "wgestures-inputd.service").read_text(encoding="utf-8")
        self.assertIn("DevicePolicy=closed", unit)
        self.assertIn("DeviceAllow=char-input r", unit)
        self.assertNotIn("DeviceAllow=/dev/input/*", unit)
        self.assertIn("DeviceAllow=/dev/uinput rw", unit)

    def test_install_sh_and_launchers_honor_custom_prefix(self) -> None:
        inst = (WG_ROOT / "install.sh").read_text(encoding="utf-8")
        self.assertIn("_INSTALLED_DAEMON_DIR", inst)
        self.assertIn("${SHARE_DIR}/daemon", inst)
        self.assertIn("_INSTALLED_UI_DIR", inst)
        self.assertIn("${SHARE_DIR}/ui", inst)

        daemon_bin = (DAEMON_ROOT / "bin" / "wgestures-daemon").read_text(encoding="utf-8")
        ui_bin = (UI_ROOT / "bin" / "wgestures-ui").read_text(encoding="utf-8")
        self.assertIn('_INSTALLED_DAEMON_DIR = ""', daemon_bin)
        self.assertIn('os.path.join(_PREFIX_DIR, "share", "wgestures-linux", "daemon")', daemon_bin)
        self.assertIn('_INSTALLED_UI_DIR = ""', ui_bin)
        self.assertIn('prefix / "share" / "wgestures-linux" / "ui"', ui_bin)

    def test_inputd_makefile_makes_werror_opt_in(self) -> None:
        mk = (WG_ROOT / "inputd" / "Makefile").read_text(encoding="utf-8")
        self.assertIn("WERROR ?= 0", mk)
        self.assertIn("ifeq ($(WERROR),1)", mk)
        # Ensure WARN_FLAGS base line does not unconditionally hardcode -Werror
        base_line = next(line for line in mk.splitlines() if line.startswith("WARN_FLAGS :="))
        self.assertNotIn("-Werror", base_line)


if __name__ == "__main__":
    unittest.main()
