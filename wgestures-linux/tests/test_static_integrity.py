"""M5.1 Static Integrity & Clean-Room Hygiene Guard Suite for WGestures for Linux.

Enforces Architecture Locks L3, L4, L6 and Frozen Contracts 2 & 3 across the entire
wgestures-linux/ subproject:
- Clean-room audit: zero Windows binaries/images/.wg2/.wgb and SVG-only original assets
- Zero reverse coupling to Aero7 Glass, potplayer-linux, or local test VM credentials
- 100% Unix LF newlines across all text/source/config/unit/udev/spec/SVG files
- Zero third-party pip dependencies (AST check) and clean py_compile across all Python files
- 100% zh-CN / en i18n key & placeholder parity across daemon, UI, and GNOME Shell tray
- GNOME Shell metadata/security audit (strictly ["user"], no "unlock-dialog") and
  enable()/disable() cleanup symmetry
- D-Bus XML interface signature parity against Frozen Contracts 2 & 3
"""

from __future__ import annotations

import ast
import json
import py_compile
import re
import sys
import unittest
import xml.etree.ElementTree as ET
from pathlib import Path

WG_ROOT = Path(__file__).resolve().parent.parent
DAEMON_ROOT = WG_ROOT / "daemon"
UI_ROOT = WG_ROOT / "ui"
SHELL_DIR = WG_ROOT / "shell-extension" / "wgestures-shell@wgestures-linux"
ASSETS_DIR = WG_ROOT / "assets"
INPUTD_DIR = WG_ROOT / "inputd"

for _p in (str(DAEMON_ROOT), str(UI_ROOT)):
    if _p not in sys.path:
        sys.path.insert(0, _p)

SKIP_DIR_NAMES = frozenset({"__pycache__", ".git", "build", "rpmbuild", ".pytest_cache"})
FORBIDDEN_EXTENSIONS = frozenset({
    ".exe", ".dll", ".ico", ".png", ".bmp", ".jpg", ".jpeg", ".gif", ".webp",
    ".wg2", ".wgb", ".msi", ".cab", ".zip", ".7z", ".rar", ".so", ".o", ".a",
})
TEXT_EXTENSIONS = frozenset({
    ".py", ".c", ".h", ".js", ".css", ".json", ".md", ".sh", ".svg",
    ".service", ".in", ".rules", ".tmpl", ".spec", ".txt", ".conf",
})
TEXT_FILENAMES = frozenset({"Makefile", "wgestures-daemon", "wgestures-ui"})
PLACEHOLDER_RE = re.compile(r"\{([a-zA-Z0-9_]+)\}")


def _iter_project_files() -> list[Path]:
    files: list[Path] = []
    for path in sorted(WG_ROOT.rglob("*")):
        if not path.is_file():
            continue
        if any(part in SKIP_DIR_NAMES for part in path.relative_to(WG_ROOT).parts):
            continue
        files.append(path)
    return files


class TestCleanRoomAndLineEndings(unittest.TestCase):
    """Audit clean-room hygiene, Unix LF enforcement, and zero reverse coupling."""

    def test_no_forbidden_binaries_or_windows_assets(self) -> None:
        violations: list[str] = []
        for path in _iter_project_files():
            if path.suffix.lower() in FORBIDDEN_EXTENSIONS:
                violations.append(str(path.relative_to(WG_ROOT)))
        self.assertEqual(violations, [], f"Forbidden binary/Windows assets found: {violations}")

    def test_assets_are_original_clean_svgs_without_embedded_rasters(self) -> None:
        svg_dirs = [ASSETS_DIR / "icons", ASSETS_DIR / "quickstart"]
        svg_count = 0
        for d in svg_dirs:
            self.assertTrue(d.is_dir(), f"Missing assets directory: {d}")
            for path in sorted(d.iterdir()):
                self.assertEqual(path.suffix.lower(), ".svg", f"Non-SVG asset in {d}: {path.name}")
                content = path.read_text(encoding="utf-8")
                root = ET.fromstring(content)
                self.assertTrue(root.tag.endswith("svg"), f"Invalid SVG root in {path.name}")
                self.assertNotIn("data:image/png", content.lower(), f"Embedded raster in {path.name}")
                self.assertNotIn("data:image/jpeg", content.lower(), f"Embedded raster in {path.name}")
                svg_count += 1
        self.assertGreaterEqual(svg_count, 9)

    def test_all_text_files_use_unix_lf_only(self) -> None:
        crlf_files: list[str] = []
        for path in _iter_project_files():
            if path.suffix.lower() in TEXT_EXTENSIONS or path.name in TEXT_FILENAMES:
                raw = path.read_bytes()
                if b"\r\n" in raw or b"\r" in raw:
                    crlf_files.append(str(path.relative_to(WG_ROOT)))
        self.assertEqual(crlf_files, [], f"CRLF/CR line endings detected in: {crlf_files}")

    def test_zero_reverse_coupling_to_aero7_or_credentials(self) -> None:
        code_dirs = (INPUTD_DIR, SHELL_DIR, DAEMON_ROOT, UI_ROOT, ASSETS_DIR)
        forbidden_tokens = (
            "aero7-glass@aero7-theme",
            "aero7-tokens.json",
            "potplayer-linux",
        )
        forbidden_patterns = (
            re.compile(r"\b192\.168\.\d+\.\d+\b"),
        )
        violations: list[str] = []
        for base in code_dirs:
            for path in sorted(base.rglob("*")):
                if not path.is_file():
                    continue
                if any(part in SKIP_DIR_NAMES for part in path.relative_to(WG_ROOT).parts):
                    continue
                if path.suffix.lower() not in TEXT_EXTENSIONS and path.name not in TEXT_FILENAMES:
                    continue
                text = path.read_text(encoding="utf-8")
                for tok in forbidden_tokens:
                    if tok in text:
                        violations.append(f"{path.relative_to(WG_ROOT)} contains {tok!r}")
                for pat in forbidden_patterns:
                    m = pat.search(text)
                    if m:
                        violations.append(f"{path.relative_to(WG_ROOT)} matches private IP {m.group(0)!r}")
        self.assertEqual(violations, [], f"Reverse coupling / credential leak: {violations}")


class TestPythonZeroExternalDeps(unittest.TestCase):
    """Audit all Python files (daemon + ui + tests) for py_compile and stdlib+gi-only imports."""

    def test_all_python_files_compile_and_have_zero_pip_deps(self) -> None:
        allowed_roots = set(sys.stdlib_module_names) | {
            "gi",
            "wgestures_daemon",
            "wgestures_ui",
        }
        py_files = [
            p for p in _iter_project_files()
            if p.suffix == ".py" or p.name in ("wgestures-daemon", "wgestures-ui")
        ]
        self.assertGreaterEqual(len(py_files), 40)

        for path in py_files:
            py_compile.compile(str(path), doraise=True)
            src = path.read_text(encoding="utf-8")
            tree = ast.parse(src, filename=str(path))
            for node in ast.walk(tree):
                if isinstance(node, ast.Import):
                    for alias in node.names:
                        top = alias.name.split(".")[0]
                        self.assertIn(top, allowed_roots, f"Third-party import {top!r} in {path}")
                elif isinstance(node, ast.ImportFrom):
                    if node.level == 0 and node.module:
                        top = node.module.split(".")[0]
                        self.assertIn(top, allowed_roots, f"Third-party import {top!r} in {path}")


class TestBilingualI18nParity(unittest.TestCase):
    """Audit 100% zh-CN / en key and format-placeholder parity across all layers."""

    def _assert_table_parity(self, table: dict[str, dict[str, str]], label: str) -> None:
        self.assertIn("zh-CN", table, f"{label} missing zh-CN")
        self.assertIn("en", table, f"{label} missing en")
        zh_keys = set(table["zh-CN"].keys())
        en_keys = set(table["en"].keys())
        self.assertEqual(zh_keys - en_keys, set(), f"{label} keys missing in en")
        self.assertEqual(en_keys - zh_keys, set(), f"{label} keys missing in zh-CN")
        for key in sorted(zh_keys):
            zh_val = table["zh-CN"][key]
            en_val = table["en"][key]
            self.assertTrue(zh_val.strip(), f"{label} empty zh-CN value for {key}")
            self.assertTrue(en_val.strip(), f"{label} empty en value for {key}")
            zh_ph = set(PLACEHOLDER_RE.findall(zh_val))
            en_ph = set(PLACEHOLDER_RE.findall(en_val))
            self.assertEqual(
                zh_ph,
                en_ph,
                f"{label} placeholder mismatch on {key}: zh={zh_ph} vs en={en_ph}",
            )

    def test_daemon_i18n_parity(self) -> None:
        from wgestures_daemon.i18n import TRANSLATIONS, verify_key_parity

        missing_en, missing_zh = verify_key_parity()
        self.assertEqual(missing_en, set())
        self.assertEqual(missing_zh, set())
        self._assert_table_parity(TRANSLATIONS, "daemon.i18n")

    def test_ui_i18n_parity(self) -> None:
        from wgestures_ui.i18n import TRANSLATIONS

        self._assert_table_parity(TRANSLATIONS, "ui.i18n")
        self.assertGreaterEqual(len(TRANSLATIONS["zh-CN"]), 250)

    def test_shell_tray_i18n_parity(self) -> None:
        tray_js = (SHELL_DIR / "trayIndicator.js").read_text(encoding="utf-8")
        zh_block = re.search(r"'zh-CN'\s*:\s*\{([^}]+)\}", tray_js)
        en_block = re.search(r"\ben\s*:\s*\{([^}]+)\}", tray_js)
        self.assertIsNotNone(zh_block, "trayIndicator.js missing zh-CN block")
        self.assertIsNotNone(en_block, "trayIndicator.js missing en block")
        assert zh_block is not None and en_block is not None
        zh_keys = set(re.findall(r"^\s*([a-zA-Z0-9_]+)\s*:", zh_block.group(1), re.MULTILINE))
        en_keys = set(re.findall(r"^\s*([a-zA-Z0-9_]+)\s*:", en_block.group(1), re.MULTILINE))
        self.assertEqual(zh_keys, en_keys)
        self.assertGreaterEqual(len(zh_keys), 7)


class TestShellExtensionSecurityAndContracts(unittest.TestCase):
    """Audit GNOME Shell extension lock-screen isolation, cleanup symmetry, and D-Bus contracts."""

    def test_metadata_session_modes_user_only(self) -> None:
        meta = json.loads((SHELL_DIR / "metadata.json").read_text(encoding="utf-8"))
        self.assertEqual(meta["uuid"], "wgestures-shell@wgestures-linux")
        self.assertEqual(meta["session-modes"], ["user"])
        for ver in ("47", "48", "49"):
            self.assertIn(ver, meta["shell-version"])

        # Strictly forbid unlock-dialog anywhere in shell-extension/
        for path in SHELL_DIR.glob("*"):
            if path.is_file():
                self.assertNotIn(
                    "unlock-dialog",
                    path.read_text(encoding="utf-8"),
                    f"Forbidden unlock-dialog reference in {path.name}",
                )

    def test_shell_enable_disable_cleanup_and_gnome49_apis(self) -> None:
        ext_js = (SHELL_DIR / "extension.js").read_text(encoding="utf-8")
        # Every submodule instantiated in enable() must be destroyed in disable()
        for field in (
            "_windowTracker",
            "_trailOverlay",
            "_edgeDetector",
            "_trayIndicator",
            "_bridge",
        ):
            self.assertIn(f"this.{field} =", ext_js)
            self.assertIn(f"this.{field}.destroy()", ext_js)
        self.assertIn("Main.layoutManager.disconnect(this._monitorsChangedId)", ext_js)
        self.assertIn("this._mouseSettings.disconnect(this._leftHandedId)", ext_js)

        # Verify zero deprecated Clutter.Point usage and symmetric timers/modals across all JS files
        for js_file in sorted(SHELL_DIR.glob("*.js")):
            text = js_file.read_text(encoding="utf-8")
            self.assertNotIn("Clutter.Point", text, f"Deprecated Clutter.Point in {js_file.name}")
            if "GLib.timeout_add" in text:
                self.assertIn("GLib.Source.remove", text, f"Missing GLib.Source.remove in {js_file.name}")
            if "Main.pushModal" in text:
                self.assertIn("Main.popModal", text, f"Missing Main.popModal in {js_file.name}")

    def test_contract2_shell_bridge_dbus_xml_exact_alignment(self) -> None:
        dbus_js = (SHELL_DIR / "dbusInterface.js").read_text(encoding="utf-8")
        m = re.search(r"SHELL_BRIDGE_XML\s*=\s*`([^`]+)`", dbus_js, re.DOTALL)
        self.assertIsNotNone(m)
        assert m is not None
        xml_str = m.group(1).replace("${INTERFACE_NAME}", "org.wgestures.ShellBridge")
        root = ET.fromstring(xml_str)
        iface = root.find("interface")
        self.assertIsNotNone(iface)
        assert iface is not None
        self.assertEqual(iface.attrib["name"], "org.wgestures.ShellBridge")

        methods: dict[str, tuple[str, str]] = {}
        for meth in iface.findall("method"):
            in_sig = "".join(a.attrib["type"] for a in meth.findall("arg") if a.attrib.get("direction", "in") == "in")
            out_sig = "".join(a.attrib["type"] for a in meth.findall("arg") if a.attrib.get("direction") == "out")
            methods[meth.attrib["name"]] = (in_sig, out_sig)

        expected_methods = {
            "Ping": ("", "s"),
            "GetContextAtPointer": ("", "s"),
            "GetFocusedContext": ("", "s"),
            "GetMonitorInfo": ("", "s"),
            "BeginTrail": ("s", "b"),
            "SetTrailFeedback": ("s", "b"),
            "EndTrail": ("bb", "b"),
            "WindowAction": ("us", "b"),
            "PickWindow": ("", "s"),
            "GetClipboardText": ("", "s"),
            "SetClipboardText": ("s", "b"),
            "SetHotZoneConfig": ("s", "b"),
            "SetTrayState": ("bbs", "b"),
        }
        self.assertEqual(methods, expected_methods)

        signals: dict[str, str] = {}
        for sig in iface.findall("signal"):
            signals[sig.attrib["name"]] = "".join(a.attrib["type"] for a in sig.findall("arg"))

        expected_signals = {
            "ActiveContextChanged": "s",
            "StrokeSample": "iit",
            "HotCornerTriggered": "si",
            "EdgeRubbed": "si",
            "TrayAction": "s",
            "LeftHandedChanged": "b",
        }
        self.assertEqual(signals, expected_signals)

    def test_contract3_daemon_dbus_xml_exact_alignment(self) -> None:
        from wgestures_daemon.app import DAEMON_DBUS_XML

        root = ET.fromstring(DAEMON_DBUS_XML)
        iface = root.find("interface")
        self.assertIsNotNone(iface)
        assert iface is not None
        self.assertEqual(iface.attrib["name"], "org.wgestures.Daemon")

        methods: dict[str, tuple[str, str]] = {}
        for meth in iface.findall("method"):
            in_sig = "".join(a.attrib["type"] for a in meth.findall("arg") if a.attrib.get("direction", "in") == "in")
            out_sig = "".join(a.attrib["type"] for a in meth.findall("arg") if a.attrib.get("direction") == "out")
            methods[meth.attrib["name"]] = (in_sig, out_sig)

        expected_methods = {
            "GetStatus": ("", "s"),
            "SetPaused": ("b", "b"),
            "ReloadConfig": ("", "bs"),
            "StartCaptureMode": ("", "b"),
            "StopCaptureMode": ("", "b"),
            "ResetDefaultGestures": ("", "b"),
            "TestCommand": ("s", "bs"),
            "OpenSettings": ("", "b"),
            "OpenQuickStart": ("", "b"),
            "Quit": ("", "b"),
        }
        self.assertEqual(methods, expected_methods)

        signals = {
            sig.attrib["name"]: "".join(a.attrib["type"] for a in sig.findall("arg"))
            for sig in iface.findall("signal")
        }
        expected_signals = {
            "StatusChanged": "s",
            "GestureCaptured": "s",
            "ConfigReloaded": "",
            "OpenSearchBoxRequested": "sss",
        }
        self.assertEqual(signals, expected_signals)


if __name__ == "__main__":
    unittest.main()
