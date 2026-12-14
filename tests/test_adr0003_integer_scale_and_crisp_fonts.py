#!/usr/bin/env python3
"""
M18.2 / ADR-0003 regression guard suite:
  - L10: 100% integer Wayland physical scale lock (disabling scale-monitor-framebuffer)
         with symmetric install.sh / uninstall.sh rollback.
  - L11: Windows 7 125% Aero Glass UI geometry as the 100% logical pixel baseline across
         design tokens, GSettings schema, shared GTK4 chrome, and native apps.
  - L12: Decoupled 5-tier exact-integer DPI / pixel height text-scaling presets,
         anti-double-scaling `9pt` CSS contract, FreeType v40, and open-source
         differentiated Fontconfig profile (`65-aero7-win7-fonts.conf`).
"""

from __future__ import annotations

import ast
import json
import re
import unittest
import xml.etree.ElementTree as ET
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]
TOKENS_JSON = REPO_ROOT / "tokens" / "aero7-tokens.json"
GSCHEMA_XML = (
    REPO_ROOT
    / "src"
    / "extension"
    / "schemas"
    / "org.gnome.shell.extensions.aero7-glass.gschema.xml"
)
EXT_CSS = REPO_ROOT / "src" / "extension" / "stylesheet.css"
CHROME_CSS = REPO_ROOT / "src" / "apps" / "common" / "aero7_chrome.css"
FONTCONFIG_XML = REPO_ROOT / "src" / "themes" / "fontconfig" / "65-aero7-win7-fonts.conf"
INSTALL_SH = REPO_ROOT / "src" / "scripts" / "install.sh"
UNINSTALL_SH = REPO_ROOT / "src" / "scripts" / "uninstall.sh"
ADR_0003 = REPO_ROOT / "docs" / "adr" / "0003-integer-100-scale-win7-125-ui-and-decoupled-crisp-fonts.md"


class TestAdr0003IntegerScaleAndBaseline(unittest.TestCase):
    """ADR-0003 L10 & L11: 100% integer scale lock + Win7 125% UI geometry baseline."""

    def test_adr_0003_document_and_locks_exist(self) -> None:
        self.assertTrue(ADR_0003.is_file(), "ADR-0003 document must exist")
        raw = ADR_0003.read_bytes()
        self.assertNotIn(b"\r\n", raw, "ADR-0003 must use Unix LF line endings")
        text = raw.decode("utf-8")
        for marker in ("L10", "L11", "L12", "text-scaling-factor", "65-aero7-win7-fonts.conf", "interpreter-version=40"):
            self.assertIn(marker, text)

    def test_install_and_uninstall_enforce_l10_integer_scale_and_font_env_symmetry(self) -> None:
        inst = INSTALL_SH.read_text(encoding="utf-8")
        uninst = UNINSTALL_SH.read_text(encoding="utf-8")

        # L10: install strips fractional scaling flags from Mutter experimental-features
        self.assertIn('("scale-monitor-framebuffer", "xwayland-native-scaling")', inst)
        self.assertIn("gsettings set org.gnome.desktop.interface text-scaling-factor 1.25", inst)
        self.assertIn("set org.gnome.shell.extensions.aero7-glass taskbar-height 50", inst)
        self.assertIn("set org.gnome.shell.extensions.aero7-glass ui-scale-factor 1.25", inst)
        self.assertIn("65-aero7-win7-fonts.conf", inst)
        self.assertIn("90-aero7-fonts.conf", inst)
        self.assertIn("FREETYPE_PROPERTIES=truetype:interpreter-version=40", inst)

        # Symmetric uninstall rollback
        self.assertIn("gsettings reset org.gnome.mutter experimental-features", uninst)
        self.assertIn("gsettings reset org.gnome.desktop.interface text-scaling-factor", uninst)
        self.assertIn("reset org.gnome.shell.extensions.aero7-glass taskbar-height", uninst)
        self.assertIn("reset org.gnome.shell.extensions.aero7-glass ui-scale-factor", uninst)
        self.assertIn("65-aero7-win7-fonts.conf.aero7-backup", uninst)
        self.assertIn("90-aero7-fonts.conf", uninst)
        self.assertIn("fc-cache -f", uninst)

    def test_tokens_schema_and_chrome_lock_win7_125_geometry_baseline(self) -> None:
        tokens = json.loads(TOKENS_JSON.read_text(encoding="utf-8"))
        metrics = tokens["metrics"]
        expected = {
            "taskbar_height": "50px",
            "window_bezel_width": "7px",
            "headerbar_min_height": "52px",
            "caption_btn_width": "34px",
            "caption_close_width": "56px",
            "caption_btn_height": "24px",
            "checkbox_size": "16px",
            "win32_control_height": "24px",
            "win32_btn_min_height": "24px",
        }
        for key, want in expected.items():
            self.assertEqual(metrics.get(key), want, f"tokens metrics.{key} drifted from ADR-0003 Win7 125% baseline")

        # GSettings defaults match Win7 125% baseline
        tree = ET.parse(GSCHEMA_XML)
        defaults = {
            k.attrib["name"]: (k.findtext("default") or "").strip()
            for k in tree.findall(".//key")
        }
        self.assertEqual(defaults.get("taskbar-height"), "50")
        self.assertEqual(defaults.get("ui-scale-factor"), "1.25")

        # Shared GTK4 chrome CSS locks Win7 125% frame & titlebar metrics
        chrome = CHROME_CSS.read_text(encoding="utf-8")
        self.assertIn("padding: 0 7px 7px 7px;", chrome)
        self.assertIn("min-height: 36px;", chrome)
        self.assertIn("min-height: 75px;", chrome)


class TestAdr0003CuratedFontsAndAntiDoubleScaling(unittest.TestCase):
    """ADR-0003 L12: Exact-integer 5-tier text presets, fontconfig profile, and 9pt anti-double-scaling."""

    def test_curated_text_scale_presets_yield_exact_integer_dpi_and_9pt_pixels(self) -> None:
        hw_path = REPO_ROOT / "src" / "apps" / "controlpanel" / "backend" / "hardware_backend.py"
        tree = ast.parse(hw_path.read_text(encoding="utf-8"), filename=str(hw_path))
        consts: dict[str, object] = {}
        for node in tree.body:
            if isinstance(node, ast.AnnAssign) and isinstance(node.target, ast.Name) and node.value is not None:
                if node.target.id in (
                    "CURATED_TEXT_SCALE_PRESETS",
                    "DEFAULT_RECOMMENDED_TEXT_SCALE",
                    "DEFAULT_UI_GEOMETRY_SCALE",
                ):
                    consts[node.target.id] = ast.literal_eval(node.value)
            elif isinstance(node, ast.Assign) and len(node.targets) == 1 and isinstance(node.targets[0], ast.Name):
                if node.targets[0].id in (
                    "CURATED_TEXT_SCALE_PRESETS",
                    "DEFAULT_RECOMMENDED_TEXT_SCALE",
                    "DEFAULT_UI_GEOMETRY_SCALE",
                ):
                    consts[node.targets[0].id] = ast.literal_eval(node.value)

        presets = consts["CURATED_TEXT_SCALE_PRESETS"]
        assert isinstance(presets, tuple)
        self.assertEqual(len(presets), 5)
        self.assertAlmostEqual(float(consts["DEFAULT_RECOMMENDED_TEXT_SCALE"]), 1.25, places=4)
        self.assertAlmostEqual(float(consts["DEFAULT_UI_GEOMETRY_SCALE"]), 1.25, places=4)

        expected_pairs = [(96, 12), (112, 14), (120, 15), (128, 16), (144, 18)]
        actual_pairs: list[tuple[int, int]] = []
        for factor, dpi, px_h, _title_key, _desc_key in presets:
            self.assertAlmostEqual(96.0 * factor, dpi, delta=0.01, msg=f"factor {factor} does not hit integer DPI {dpi}")
            self.assertAlmostEqual(12.0 * factor, px_h, delta=0.01, msg=f"factor {factor} does not hit integer 9pt px {px_h}")
            actual_pairs.append((dpi, px_h))
        self.assertEqual(actual_pairs, expected_pairs)

    def test_fontconfig_profile_valid_lf_xml_with_differentiated_hinting(self) -> None:
        self.assertTrue(FONTCONFIG_XML.is_file(), "65-aero7-win7-fonts.conf must exist")
        raw = FONTCONFIG_XML.read_bytes()
        self.assertNotIn(b"\r\n", raw, "65-aero7-win7-fonts.conf must use Unix LF line endings")
        root = ET.fromstring(raw.decode("utf-8"))
        self.assertEqual(root.tag, "fontconfig")

        text = raw.decode("utf-8")
        # Global baseline uses hintslight (protects unhinted Noto Sans CJK fallback strokes)
        self.assertIn("<const>hintslight</const>", text)
        # TrueType bytecode-hinted Win7 fonts receive hintfull + disabled embeddedbitmap
        for fam in ("Segoe UI", "Microsoft YaHei", "Consolas", "Tahoma"):
            self.assertIn(f"<string>{fam}</string>", text)
        self.assertIn("<const>hintfull</const>", text)
        self.assertIn("<const>lcddefault</const>", text)
        self.assertIn("<string>Noto Sans CJK SC</string>", text)

    def test_anti_double_scaling_css_rules_preserve_pure_9pt_baseline(self) -> None:
        chrome = CHROME_CSS.read_text(encoding="utf-8")
        m_title = re.search(r"label\.aero7-app-title\s*\{([^}]*)\}", chrome, flags=re.DOTALL)
        self.assertIsNotNone(m_title, "aero7_chrome.css missing label.aero7-app-title")
        assert m_title is not None
        self.assertIn("font-size: 9pt;", m_title.group(1))

        ext_css = EXT_CSS.read_text(encoding="utf-8")
        m_task_lbl = re.search(r"\.aero7-task-btn-label\s*\{([^}]*)\}", ext_css, flags=re.DOTALL)
        self.assertIsNotNone(m_task_lbl, "stylesheet.css missing .aero7-task-btn-label")
        assert m_task_lbl is not None
        self.assertIn("font-size: 9pt;", m_task_lbl.group(1))

        # No `-125` Shell density override block may pre-multiply font-size above 9.5pt (prevents 1.25 x 1.25 double-scaling)
        ext_no_comments = re.sub(r"/\*.*?\*/", "", ext_css, flags=re.DOTALL)
        for m in re.finditer(r"([^{}\n]*-125[^{]*)\{([^}]*)\}", ext_no_comments, flags=re.DOTALL):
            selector = " ".join(m.group(1).split())
            body = m.group(2)
            for fm in re.finditer(r"font-size\s*:\s*([0-9.]+)\s*(pt|px)", body):
                val = float(fm.group(1))
                unit = fm.group(2)
                if unit == "pt":
                    self.assertLessEqual(
                        val,
                        10.0,
                        f"Shell density rule `{selector}` pre-multiplies font-size ({val}pt > 10.0pt)",
                    )
                else:
                    self.assertLessEqual(
                        val,
                        12.5,
                        f"Shell density rule `{selector}` pre-multiplies font-size ({val}px > 12.5px)",
                    )


if __name__ == "__main__":
    unittest.main()
