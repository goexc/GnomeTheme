#!/usr/bin/env python3
"""
M-DWM-1 (Milestone Alpha) Track A2 Unit Test Suite — ADR-0004 (L14)
Verifies `aero7_dwm_bridge.py`, `Aero7AppWindow`/`Aero7DialogWindow` hooks,
`.aero7-dwm-native-glass` CSS rules, XML-to-Python ABI parity against
`aero7-dwm/protocols/aero_dwm_v1.xml`, GNOME silent no-op isolation,
and all 10 native GTK4 application contracts.
"""

from __future__ import annotations

import ast
import ctypes
import importlib.util
import sys
import unittest
import xml.etree.ElementTree as ET
from pathlib import Path
from typing import Any, Callable

REPO_ROOT = Path(__file__).resolve().parents[1]
SRC_DIR = REPO_ROOT / "src"
COMMON_DIR = SRC_DIR / "apps" / "common"

BRIDGE_PY = COMMON_DIR / "aero7_dwm_bridge.py"
WINDOW_PY = COMMON_DIR / "aero7_window.py"
CHROME_CSS = COMMON_DIR / "aero7_chrome.css"
EXPLORER_PY = SRC_DIR / "explorer" / "aero7_explorer.py"
CONTROLPANEL_PY = SRC_DIR / "apps" / "controlpanel" / "aero7_control_panel.py"
GADGETS_PY = SRC_DIR / "apps" / "gadgets" / "aero7_gadgets.py"
TASKMGR_PY = SRC_DIR / "taskmgr" / "aero7_taskmgr.py"
PROTOCOL_XML = REPO_ROOT / "aero7-dwm" / "protocols" / "aero_dwm_v1.xml"


def _load_bridge_module() -> Any:
    spec = importlib.util.spec_from_file_location("aero7_dwm_bridge_test_mod", BRIDGE_PY)
    assert spec is not None and spec.loader is not None
    mod = importlib.util.module_from_spec(spec)
    sys.modules["aero7_dwm_bridge_test_mod"] = mod
    spec.loader.exec_module(mod)
    return mod


bridge_mod = _load_bridge_module()


class _FakeGdkDisplay:
    def __init__(self, name: str = "wayland-0") -> None:
        self.name = name


class _FakeGdkSurface:
    def __init__(self, display: _FakeGdkDisplay, sid: str = "surf-1") -> None:
        self._display = display
        self.sid = sid

    def get_display(self) -> _FakeGdkDisplay:
        return self._display


class _FakeGtkWindow:
    """Minimal duck-typed GTK4 window for headless controller lifecycle testing."""

    def __init__(self, display: _FakeGdkDisplay | None = None) -> None:
        self._display = display or _FakeGdkDisplay()
        self._surface: _FakeGdkSurface | None = None
        self._maximized: bool = False
        self.css_classes: set[str] = {"aero7-app-window"}
        self._next_hid = 1
        self._signals: dict[int, tuple[str, Callable[..., Any]]] = {}

    def get_display(self) -> _FakeGdkDisplay:
        return self._display

    def get_surface(self) -> _FakeGdkSurface | None:
        return self._surface

    def is_maximized(self) -> bool:
        return self._maximized

    def add_css_class(self, cls: str) -> None:
        self.css_classes.add(cls)

    def remove_css_class(self, cls: str) -> None:
        self.css_classes.discard(cls)

    def connect(self, signal_name: str, handler: Callable[..., Any]) -> int:
        hid = self._next_hid
        self._next_hid += 1
        self._signals[hid] = (signal_name, handler)
        return hid

    def disconnect(self, hid: int) -> None:
        self._signals.pop(hid, None)

    def emit(self, signal_name: str, *args: Any) -> None:
        for sig, fn in list(self._signals.values()):
            if sig == signal_name:
                fn(self, *args)

    def realize_and_map(self, sid: str = "surf-1") -> _FakeGdkSurface:
        self._surface = _FakeGdkSurface(self._display, sid=sid)
        self.emit("realize")
        self.emit("map")
        return self._surface

    def set_maximized(self, value: bool) -> None:
        self._maximized = bool(value)
        self.emit("notify::maximized", None)

    def unmap(self) -> None:
        self.emit("unmap")
        self._surface = None

    def destroy(self) -> None:
        self.emit("destroy")
        self._surface = None


def _xml_signature_for_message(msg_el: ET.Element) -> str:
    """Build canonical Wayland wire signature string directly from protocol XML <arg> nodes."""
    type_map = {
        "int": "i",
        "uint": "u",
        "fixed": "f",
        "string": "s",
        "object": "o",
        "new_id": "n",
        "array": "a",
        "fd": "h",
    }
    parts: list[str] = []
    for arg in msg_el.findall("arg"):
        t = arg.attrib["type"]
        if arg.attrib.get("allow-null") == "true":
            parts.append("?")
        if t == "new_id" and "interface" not in arg.attrib:
            parts.append("sun")
        else:
            parts.append(type_map[t])
    return "".join(parts)


class TestProtocolXmlAbiParity(unittest.TestCase):
    """Verify exact 1:1 wire ABI parity between `aero_dwm_v1.xml` and `aero7_dwm_bridge.py`."""

    def test_xml_interfaces_opcodes_and_signatures_match_bridge_exactly(self) -> None:
        self.assertTrue(PROTOCOL_XML.is_file(), f"Missing protocol XML: {PROTOCOL_XML}")
        root = ET.fromstring(PROTOCOL_XML.read_text(encoding="utf-8"))
        self.assertEqual(root.attrib["name"], bridge_mod.PROTOCOL_NAME)

        ifaces = {el.attrib["name"]: el for el in root.findall("interface")}
        self.assertIn(bridge_mod.MANAGER_INTERFACE_NAME, ifaces)
        self.assertIn(bridge_mod.SURFACE_INTERFACE_NAME, ifaces)

        mgr_el = ifaces[bridge_mod.MANAGER_INTERFACE_NAME]
        self.assertEqual(int(mgr_el.attrib["version"]), bridge_mod.MANAGER_INTERFACE_VERSION)
        mgr_reqs = tuple(
            (req.attrib["name"], _xml_signature_for_message(req))
            for req in mgr_el.findall("request")
        )
        mgr_evts = tuple(
            (evt.attrib["name"], _xml_signature_for_message(evt))
            for evt in mgr_el.findall("event")
        )
        self.assertEqual(mgr_reqs, bridge_mod.MANAGER_REQUEST_SPECS)
        self.assertEqual(mgr_evts, bridge_mod.MANAGER_EVENT_SPECS)
        self.assertEqual(mgr_reqs[bridge_mod.OP_MANAGER_DESTROY][0], "destroy")
        self.assertEqual(mgr_reqs[bridge_mod.OP_MANAGER_GET_SURFACE_DWM][0], "get_surface_dwm")

        surf_el = ifaces[bridge_mod.SURFACE_INTERFACE_NAME]
        self.assertEqual(int(surf_el.attrib["version"]), bridge_mod.SURFACE_INTERFACE_VERSION)
        surf_reqs = tuple(
            (req.attrib["name"], _xml_signature_for_message(req))
            for req in surf_el.findall("request")
        )
        surf_evts = tuple(
            (evt.attrib["name"], _xml_signature_for_message(evt))
            for evt in surf_el.findall("event")
        )
        self.assertEqual(surf_reqs, bridge_mod.SURFACE_REQUEST_SPECS)
        self.assertEqual(surf_evts, bridge_mod.SURFACE_EVENT_SPECS)
        self.assertEqual(surf_reqs[bridge_mod.OP_SURFACE_DESTROY][0], "destroy")
        self.assertEqual(
            surf_reqs[bridge_mod.OP_SURFACE_EXTEND_FRAME_INTO_CLIENT_AREA][0],
            "extend_frame_into_client_area",
        )
        self.assertEqual(surf_reqs[bridge_mod.OP_SURFACE_SET_BLUR_BEHIND][0], "set_blur_behind")
        self.assertEqual(surf_reqs[bridge_mod.OP_SURFACE_SET_WINDOW_FLAGS][0], "set_window_flags")
        self.assertEqual(
            surf_evts[bridge_mod.EVT_SURFACE_COLORIZATION_CHANGED][0],
            "colorization_changed",
        )

    def test_ctypes_abi_struct_definitions_and_zero_pip_deps(self) -> None:
        # Verify ctypes struct field definitions match Wayland C headers
        self.assertEqual(
            [f[0] for f in bridge_mod._WlMessage._fields_],
            ["name", "signature", "types"],
        )
        self.assertEqual(
            [f[0] for f in bridge_mod._WlInterface._fields_],
            ["name", "version", "method_count", "methods", "event_count", "events"],
        )
        self.assertEqual(
            [f[0] for f in bridge_mod._WlArgument._fields_],
            ["i", "u", "f", "s", "o", "n", "a", "h"],
        )
        self.assertGreaterEqual(ctypes.sizeof(bridge_mod._WlArgument), 8)

        # Verify aero7_dwm_bridge.py uses strictly Python 3 stdlib (optional lazy gi inside funcs only)
        stdlib = set(sys.stdlib_module_names)
        tree = ast.parse(BRIDGE_PY.read_text(encoding="utf-8"), filename=str(BRIDGE_PY))
        for node in ast.walk(tree):
            if isinstance(node, ast.Import):
                for alias in node.names:
                    top = alias.name.split(".", 1)[0]
                    self.assertIn(top, stdlib, f"Unexpected non-stdlib import in bridge: {alias.name}")
            elif isinstance(node, ast.ImportFrom) and node.level == 0 and node.module:
                top = node.module.split(".", 1)[0]
                self.assertIn(
                    top,
                    stdlib | {"gi"},
                    f"Unexpected non-stdlib from-import in bridge: {node.module}",
                )


class TestMockDwmBackendEndToEnd(unittest.TestCase):
    """End-to-end tests of `AeroDwmBridge`, `AeroDwmSurfaceHandle`, and `AeroDwmWindowController`."""

    def tearDown(self) -> None:
        bridge_mod.set_dwm_backend(None)

    def test_extended_margins_maximized_collapse_and_restore(self) -> None:
        queued_idle: list[Callable[[], None]] = []
        mock_backend = bridge_mod.MockDwmBackend(available=True)
        bridge = bridge_mod.set_dwm_backend(mock_backend, dispatch_fn=queued_idle.append)

        win = _FakeGtkWindow()
        ctrl = bridge_mod.AeroDwmWindowController(
            win,
            extended_margins=(9, 9, 75, 9),
            blur_behind=False,
            window_flags=0,
            corner_radius=8,
            apply_native_glass_css=True,
            bridge=bridge,
        )

        # Realize + map attaches once without duplicate wire spam
        win.realize_and_map("explorer-surf-1")
        self.assertTrue(ctrl.is_bound)
        self.assertIn(bridge_mod.DWM_NATIVE_GLASS_CSS_CLASS, win.css_classes)
        token = ctrl.handle.token
        self.assertEqual(mock_backend.surfaces[token].margins, (9, 9, 75, 9))
        self.assertEqual(mock_backend.surfaces[token].corner_radius_px, 8)
        extend_calls = [c for c in mock_backend.calls if c[0] == "extend_frame_into_client_area"]
        self.assertEqual(len(extend_calls), 1)

        # Maximizing folds horizontal & bottom bezels to 0 while keeping top 75px band and corner radius 0
        win.set_maximized(True)
        self.assertEqual(mock_backend.surfaces[token].margins, (0, 0, 75, 0))
        self.assertEqual(mock_backend.surfaces[token].corner_radius_px, 0)

        # Unmaximizing restores (9, 9, 75, 9) and corner radius 8
        win.set_maximized(False)
        self.assertEqual(mock_backend.surfaces[token].margins, (9, 9, 75, 9))
        self.assertEqual(mock_backend.surfaces[token].corner_radius_px, 8)

        # Dynamic margin update
        self.assertTrue(ctrl.set_extended_margins(9, 9, 36, 9))
        self.assertEqual(mock_backend.surfaces[token].margins, (9, 9, 36, 9))

        # Sheet of glass (-1, -1, -1, -1) stays (-1, -1, -1, -1) even when maximized
        self.assertEqual(
            bridge_mod.compute_effective_margins((-1, -1, -1, -1), maximized=True),
            (-1, -1, -1, -1),
        )

        # Clean destroy tears down proxy and removes CSS class
        win.destroy()
        self.assertFalse(ctrl.is_bound)
        self.assertTrue(mock_backend.surfaces[token].destroyed)
        self.assertNotIn(bridge_mod.DWM_NATIVE_GLASS_CSS_CLASS, win.css_classes)
        self.assertEqual(win._signals, {})

    def test_blur_behind_flags_bitmasks_and_unmap_remap_lifecycle(self) -> None:
        mock_backend = bridge_mod.MockDwmBackend(available=True)
        bridge = bridge_mod.set_dwm_backend(mock_backend, dispatch_fn=lambda fn: fn())

        win = _FakeGtkWindow()
        initial_flags = bridge_mod.build_window_flags(
            always_on_top=True,
            skip_taskbar=True,
            disable_peek=True,
        )
        self.assertEqual(initial_flags, 0b111)

        ctrl = bridge_mod.AeroDwmWindowController(
            win,
            extended_margins=None,
            blur_behind=True,
            window_flags=initial_flags,
            corner_radius=-1,
            apply_native_glass_css=True,
            bridge=bridge,
        )
        win.realize_and_map("gadget-surf-1")
        tok1 = ctrl.handle.token
        rec1 = mock_backend.surfaces[tok1]
        self.assertIsNone(rec1.margins)
        self.assertTrue(rec1.blur_behind)
        self.assertEqual(rec1.flags, 0b111)
        self.assertEqual(rec1.corner_radius_px, -1)

        # Selective bit update: toggle always_on_top False while preserving skip_taskbar & disable_peek
        self.assertTrue(ctrl.set_window_flags(always_on_top=False))
        self.assertEqual(rec1.flags, bridge_mod.DWM_FLAG_SKIP_TASKBAR | bridge_mod.DWM_FLAG_DISABLE_PEEK)

        # Toggle blur behind off & back on
        self.assertTrue(ctrl.set_blur_behind(False))
        self.assertFalse(rec1.blur_behind)
        self.assertTrue(ctrl.set_blur_behind(True))
        self.assertTrue(rec1.blur_behind)

        # Unmap destroys surface proxy (e.g. hide-to-tray); remap binds fresh surface with preserved flags
        win.unmap()
        self.assertTrue(rec1.destroyed)
        self.assertFalse(ctrl.is_bound)

        win.realize_and_map("gadget-surf-2")
        self.assertTrue(ctrl.is_bound)
        tok2 = ctrl.handle.token
        self.assertNotEqual(tok1, tok2)
        rec2 = mock_backend.surfaces[tok2]
        self.assertFalse(rec2.destroyed)
        self.assertTrue(rec2.blur_behind)
        self.assertEqual(rec2.flags, bridge_mod.DWM_FLAG_SKIP_TASKBAR | bridge_mod.DWM_FLAG_DISABLE_PEEK)

    def test_colorization_changed_argb_parsing_and_idle_dispatch(self) -> None:
        idle_queue: list[Callable[[], None]] = []
        mock_backend = bridge_mod.MockDwmBackend(
            available=True,
            initial_colorization=(0xC43360C8, 0, 62),
        )
        bridge = bridge_mod.set_dwm_backend(mock_backend, dispatch_fn=idle_queue.append)

        received: list[Any] = []
        bridge.add_colorization_listener(received.append)

        win = _FakeGtkWindow()
        ctrl = bridge_mod.AeroDwmWindowController(win, bridge=bridge)
        win.realize_and_map("color-surf")
        self.assertTrue(ctrl.is_bound)

        # Latest colorization stored immediately, callback deferred to idle dispatcher (never raw dispatch)
        self.assertIsNotNone(bridge.latest_colorization)
        self.assertEqual(bridge.latest_colorization.tint_hex, "#3360C8")
        self.assertAlmostEqual(bridge.latest_colorization.alpha, round(0xC4 / 255.0, 4), places=4)
        self.assertFalse(bridge.latest_colorization.opaque_blend)
        self.assertEqual(bridge.latest_colorization.intensity_pct, 62)
        self.assertEqual(received, [], "Colorization callback must defer via idle dispatcher")
        self.assertEqual(len(idle_queue), 1)

        # Flush idle queue
        idle_queue.pop(0)()
        self.assertEqual(len(received), 1)
        self.assertEqual(received[0].tint_hex, "#3360C8")

        # Live runtime broadcast with opaque_blend=1 and custom emerald tint
        mock_backend.emit_colorization_changed(0x801A8F5C, opaque_blend=1, intensity_pct=80)
        self.assertEqual(len(idle_queue), 1)
        idle_queue.pop(0)()
        self.assertEqual(len(received), 2)
        self.assertEqual(received[1].tint_hex, "#1A8F5C")
        self.assertTrue(received[1].opaque_blend)
        self.assertEqual(received[1].opacity, 1.0)
        self.assertEqual(received[1].glass_opacity, bridge_mod.GLASS_OPACITY_MAX)

        bridge.remove_colorization_listener(received.append)
        mock_backend.emit_colorization_changed(0xFF000000, opaque_blend=0, intensity_pct=10)
        self.assertEqual(len(idle_queue), 0)

    def test_gnome_absent_compositor_and_windows_silent_noop(self) -> None:
        mock_gnome = bridge_mod.MockDwmBackend(available=False)
        bridge = bridge_mod.set_dwm_backend(mock_gnome, dispatch_fn=lambda fn: fn())

        self.assertFalse(bridge.probe(_FakeGdkDisplay("wayland-gnome")))
        self.assertFalse(bridge.is_available())

        win = _FakeGtkWindow()
        ctrl = bridge_mod.AeroDwmWindowController(
            win,
            extended_margins=(9, 9, 75, 9),
            blur_behind=True,
            window_flags=bridge_mod.DWM_FLAG_ALWAYS_ON_TOP,
            apply_native_glass_css=True,
            bridge=bridge,
        )
        win.realize_and_map("gnome-surf")
        self.assertFalse(ctrl.is_bound)
        self.assertIsNone(ctrl.handle)
        self.assertNotIn(bridge_mod.DWM_NATIVE_GLASS_CSS_CLASS, win.css_classes)
        self.assertEqual(mock_gnome.surfaces, {})
        self.assertFalse(ctrl.set_extended_margins(9, 9, 36, 9))
        self.assertFalse(ctrl.set_window_flags(always_on_top=False))
        self.assertFalse(ctrl.set_blur_behind(False))
        win.set_maximized(True)
        win.destroy()

        # Real CtypesWaylandDwmBackend on non-Wayland / fake display degrades silently with zero exceptions
        real_backend = bridge_mod.CtypesWaylandDwmBackend()
        self.assertFalse(real_backend.probe(_FakeGdkDisplay("x11-0")))
        self.assertFalse(real_backend.is_available())
        self.assertIsNone(real_backend.create_surface(_FakeGdkSurface(_FakeGdkDisplay("x11-0"))))
        real_backend.shutdown()


class TestTenNativeAppsContractsAndHygiene(unittest.TestCase):
    """Verify all 10 native GTK4 app integrations, CSS rules, build packaging, and Unix LF."""

    def test_shared_window_and_chrome_css_contracts(self) -> None:
        win_src = WINDOW_PY.read_text(encoding="utf-8")
        tree = ast.parse(win_src, filename=str(WINDOW_PY))

        for cls_name in ("Aero7AppWindow", "Aero7DialogWindow"):
            cls_node = next(
                (n for n in tree.body if isinstance(n, ast.ClassDef) and n.name == cls_name),
                None,
            )
            self.assertIsNotNone(cls_node, f"Missing {cls_name} in aero7_window.py")
            assert cls_node is not None
            methods = {n.name: n for n in cls_node.body if isinstance(n, ast.FunctionDef)}
            init_fn = methods["__init__"]
            kwonly_names = {arg.arg for arg in init_fn.args.kwonlyargs}
            for expected_kw in (
                "dwm_extended_margins",
                "dwm_blur_behind",
                "dwm_window_flags",
                "dwm_corner_radius",
            ):
                self.assertIn(expected_kw, kwonly_names, f"{cls_name}.__init__ missing kwarg {expected_kw}")
            for helper in (
                "set_dwm_extended_margins",
                "set_dwm_window_flags",
                "set_dwm_blur_behind",
                "is_dwm_native_glass_active",
            ):
                self.assertIn(helper, methods, f"{cls_name} missing helper {helper}()")

        # Verify aero7_chrome.css defines .aero7-dwm-native-glass transparent non-double-tint rules
        css_src = CHROME_CSS.read_text(encoding="utf-8")
        self.assertIn(".aero7-dwm-native-glass", css_src)
        self.assertIn("window.csd.aero7-explorer-window.aero7-dwm-native-glass", css_src)
        self.assertIn("window.csd.aero7-cp-window.aero7-dwm-native-glass", css_src)
        self.assertIn("window.csd.aero7-taskmgr-window.aero7-dwm-native-glass", css_src)

    def test_explorer_controlpanel_gadgets_taskmgr_and_standard_apps_contracts(self) -> None:
        # 1 & 2. Explorer & Control Panel pass dwm_extended_margins=(9, 9, 75, 9)
        for path, cls_name in (
            (EXPLORER_PY, "Aero7ExplorerWindow"),
            (CONTROLPANEL_PY, "Aero7ControlPanelWindow"),
        ):
            src = path.read_text(encoding="utf-8")
            self.assertIn(
                "dwm_extended_margins=(9, 9, 75, 9)",
                src,
                f"{cls_name} ({path.name}) must pass dwm_extended_margins=(9, 9, 75, 9)",
            )

        # 3. Gadgets opts in blur_behind + skip_taskbar + disable_peek + live always_on_top sync
        gad_src = GADGETS_PY.read_text(encoding="utf-8")
        self.assertIn("AeroDwmWindowController", gad_src)
        self.assertIn("blur_behind=True", gad_src)
        self.assertIn("skip_taskbar=True", gad_src)
        self.assertIn("disable_peek=True", gad_src)
        self.assertIn("set_window_flags(always_on_top=bool(above))", gad_src)
        self.assertIn("_attach_floating_dwm_bridge", gad_src)

        # 4. TaskMgr forwards always_on_top + skip_taskbar, keeps ShellBridge fallback & Win10 6-tab lock
        tm_src = TASKMGR_PY.read_text(encoding="utf-8")
        self.assertIn("set_dwm_window_flags(always_on_top=bool(self.always_on_top))", tm_src)
        self.assertIn("is_dwm_native_glass_active()", tm_src)
        self.assertIn('self._call_shell_bridge("SetWindowAbove"', tm_src)
        self.assertIn('self._call_shell_bridge("SetWindowSkipTaskbar"', tm_src)
        # Preserve permanent Win10 6-tab interior lock (ADR-0001)
        prefs_src = (SRC_DIR / "taskmgr" / "prefs.py").read_text(encoding="utf-8")
        for tab in ("processes", "performance", "startup", "users", "details", "services"):
            self.assertIn(f'"{tab}"', prefs_src, f"TaskMgr lost Win10 tab '{tab}'")

        # 5-10. Standard classic apps inherit Aero7AppWindow / Aero7DialogWindow -> default (9, 9, 36, 9)
        standard_apps = (
            (SRC_DIR / "apps" / "calc" / "aero7_calc.py", "Aero7CalculatorWindow", "Aero7AppWindow"),
            (SRC_DIR / "apps" / "notepad" / "aero7_notepad.py", "Aero7NotepadWindow", "Aero7AppWindow"),
            (SRC_DIR / "apps" / "photoviewer" / "aero7_photoviewer.py", "Aero7PhotoViewerWindow", "Aero7AppWindow"),
            (SRC_DIR / "apps" / "run" / "aero7_run.py", "Aero7RunWindow", "Aero7AppWindow"),
            (SRC_DIR / "apps" / "snipping" / "aero7_snipping.py", "Aero7SnippingWindow", "Aero7AppWindow"),
            (SRC_DIR / "apps" / "shutdown" / "aero7_shutdown.py", "Aero7ShutdownWindow", "Aero7DialogWindow"),
        )
        for app_path, cls_name, expected_base in standard_apps:
            tree = ast.parse(app_path.read_text(encoding="utf-8"), filename=str(app_path))
            cls_node = next(
                (n for n in tree.body if isinstance(n, ast.ClassDef) and n.name == cls_name),
                None,
            )
            self.assertIsNotNone(cls_node, f"Missing {cls_name} in {app_path.name}")
            assert cls_node is not None
            bases = [b.id for b in cls_node.bases if isinstance(b, ast.Name)]
            self.assertIn(expected_base, bases, f"{cls_name} must inherit {expected_base}")

    def test_build_py_packages_bridge_automatically_and_all_edited_files_are_unix_lf(self) -> None:
        build_src = (SRC_DIR / "scripts" / "build.py").read_text(encoding="utf-8")
        self.assertIn('for subdir in ("explorer", "apps"):', build_src)
        self.assertIn('app_src.rglob("*")', build_src)

        edited_files = (
            BRIDGE_PY,
            WINDOW_PY,
            CHROME_CSS,
            EXPLORER_PY,
            CONTROLPANEL_PY,
            GADGETS_PY,
            TASKMGR_PY,
            Path(__file__).resolve(),
        )
        for path in edited_files:
            self.assertTrue(path.is_file(), f"Missing expected file: {path}")
            raw = path.read_bytes()
            self.assertNotIn(b"\r\n", raw, f"{path.relative_to(REPO_ROOT)} must use pure Unix LF")


if __name__ == "__main__":
    unittest.main()
