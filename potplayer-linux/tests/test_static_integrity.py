"""Static integrity checks: AST compilation, PySide6 enum safety, LF shell scripts, valid SVG & desktop template."""

from __future__ import annotations

import ast
import re
import unittest
import xml.etree.ElementTree as ET
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parents[1]

# Common Qt5 unscoped enum mistakes that fail or warn in PySide6 6.x
FORBIDDEN_QT5_ENUM_PATTERNS = (
    r"\bQt\.AlignCenter\b",
    r"\bQt\.AlignLeft\b",
    r"\bQt\.AlignRight\b",
    r"\bQt\.FramelessWindowHint\b",
    r"\bQt\.WA_TranslucentBackground\b",
    r"\bQt\.PointingHandCursor\b",
    r"\bQt\.Horizontal\b",
    r"\bQt\.Vertical\b",
    r"\bQt\.Key_Space\b",
    r"\bQt\.LeftButton\b",
    r"\bQt\.RightButton\b",
)


class StaticIntegrityTests(unittest.TestCase):
    def test_all_python_files_parse_and_compile(self) -> None:
        py_files = sorted(PROJECT_ROOT.rglob("*.py"))
        self.assertGreaterEqual(len(py_files), 20)
        for p in py_files:
            src = p.read_text(encoding="utf-8")
            tree = ast.parse(src, filename=str(p))
            compile(tree, str(p), "exec")

    def test_no_deprecated_qt5_unscoped_enums(self) -> None:
        ui_dir = PROJECT_ROOT / "src" / "potplayer"
        for p in sorted(ui_dir.rglob("*.py")):
            src = p.read_text(encoding="utf-8")
            for pat in FORBIDDEN_QT5_ENUM_PATTERNS:
                self.assertIsNone(
                    re.search(pat, src),
                    f"Found deprecated Qt5 enum pattern '{pat}' in {p.relative_to(PROJECT_ROOT)}",
                )

    def test_no_clicked_connected_directly_to_zero_arg_emit(self) -> None:
        ui_dir = PROJECT_ROOT / "src" / "potplayer" / "ui"
        bad = re.compile(r"\.clicked\.connect\(self\.[a-zA-Z0-9_]+\.emit\)")
        for p in sorted(ui_dir.rglob("*.py")):
            src = p.read_text(encoding="utf-8")
            self.assertIsNone(
                bad.search(src),
                f"Direct .clicked.connect(signal.emit) risks bool arity mismatch in {p.name}",
            )

    def test_sharp_zero_radius_corners_enforced(self) -> None:
        ui_dir = PROJECT_ROOT / "src" / "potplayer" / "ui"
        rounded = re.compile(r"border-radius:\s*[1-9]")
        for p in sorted(ui_dir.rglob("*.py")):
            src = p.read_text(encoding="utf-8")
            self.assertIsNone(
                rounded.search(src),
                f"Expected sharp 0px corners, found rounded border-radius in {p.name}",
            )

    def test_shell_scripts_use_unix_lf_only(self) -> None:
        for script_name in ("install.sh", "uninstall.sh"):
            raw = (PROJECT_ROOT / script_name).read_bytes()
            self.assertNotIn(b"\r\n", raw, f"{script_name} must use Unix LF line endings")
            self.assertTrue(raw.startswith(b"#!/usr/bin/env bash\n"))

    def test_svg_and_desktop_assets_valid(self) -> None:
        svg_path = PROJECT_ROOT / "assets" / "potplayer-linux.svg"
        root = ET.fromstring(svg_path.read_text(encoding="utf-8"))
        self.assertTrue(root.tag.endswith("svg"))

        desktop_path = PROJECT_ROOT / "assets" / "org.potplayer.Linux.desktop.tmpl"
        txt = desktop_path.read_text(encoding="utf-8")
        self.assertIn("[Desktop Entry]", txt)
        self.assertIn("Exec={{BIN_PATH}} %F", txt)
        self.assertIn("MimeType=", txt)


if __name__ == "__main__":
    unittest.main()
