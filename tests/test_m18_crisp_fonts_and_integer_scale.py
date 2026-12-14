#!/usr/bin/env python3
"""
M18 / ADR-0003 Regression Guard Suite:
  - L10: 100% integer Wayland screen scale lock (fractional scaling disabled)
  - L11: Win7 125% Aero Glass UI geometry as 100%-scale logical baseline
  - L12: Decoupled curated integer-DPI/integer-pixel text sizing (no continuous slider/spinbutton)
         + Segoe UI / Microsoft YaHei BYOA fontconfig profile & install/uninstall symmetry
"""

from __future__ import annotations

import json
import re
import sys
import types
import unittest
import xml.etree.ElementTree as ET
from pathlib import Path
from typing import Any
from unittest import mock

REPO_ROOT = Path(__file__).resolve().parent.parent
CP_APPS_DIR = REPO_ROOT / "src" / "apps"
if str(CP_APPS_DIR) not in sys.path:
    sys.path.insert(0, str(CP_APPS_DIR))


def _load_hardware_backend():
    class _Dummy:
        def __init__(self, *args: Any, **kwargs: Any) -> None:
            pass

        def __getattr__(self, _name: str) -> Any:
            return lambda *a, **kw: None

    gtk_mod = types.SimpleNamespace(
        Application=_Dummy,
        ApplicationWindow=_Dummy,
        Window=_Dummy,
        Dialog=_Dummy,
        Popover=_Dummy,
        Box=_Dummy,
        Grid=_Dummy,
        Frame=_Dummy,
        Notebook=_Dummy,
        DrawingArea=_Dummy,
        CheckButton=_Dummy,
        Button=_Dummy,
        ToggleButton=_Dummy,
        Label=_Dummy,
        Image=_Dummy,
        Picture=_Dummy,
        Entry=_Dummy,
        ScrolledWindow=_Dummy,
        Overlay=_Dummy,
        DropDown=_Dummy,
        Scale=_Dummy,
        Separator=_Dummy,
        Widget=_Dummy,
        CssProvider=_Dummy,
        STYLE_PROVIDER_PRIORITY_USER=800,
        StyleContext=types.SimpleNamespace(add_provider_for_display=lambda *a, **k: None),
        Orientation=types.SimpleNamespace(HORIZONTAL=0, VERTICAL=1),
        Align=types.SimpleNamespace(START=0, END=1, CENTER=2, FILL=3),
    )
    gdk_mod = types.SimpleNamespace(
        Display=types.SimpleNamespace(get_default=lambda: None),
        RGBA=_Dummy,
    )
    gio_mod = types.SimpleNamespace(
        Settings=_Dummy,
        SettingsSchemaSource=types.SimpleNamespace(get_default=lambda: None),
    )
    glib_mod = types.SimpleNamespace(idle_add=lambda *a, **k: 0, timeout_add=lambda *a, **k: 0, source_remove=lambda *a, **k: True)
    gobject_mod = types.SimpleNamespace(SignalFlags=types.SimpleNamespace(RUN_FIRST=1))
    pango_mod = types.SimpleNamespace(EllipsizeMode=types.SimpleNamespace(END=3))
    gdkpixbuf_mod = types.SimpleNamespace(Pixbuf=_Dummy, InterpType=types.SimpleNamespace(BILINEAR=2))
    gi_repo = types.ModuleType("gi.repository")
    gi_repo.Gtk = gtk_mod
    gi_repo.Gdk = gdk_mod
    gi_repo.Gio = gio_mod
    gi_repo.GLib = glib_mod
    gi_repo.GObject = gobject_mod
    gi_repo.Pango = pango_mod
    gi_repo.GdkPixbuf = gdkpixbuf_mod
    gi_mod = types.ModuleType("gi")
    gi_mod.require_version = lambda *a, **k: None
    gi_mod.repository = gi_repo
    cairo_mod = types.ModuleType("cairo")
    cairo_mod.ImageSurface = _Dummy
    cairo_mod.Context = _Dummy
    cairo_mod.FORMAT_ARGB32 = 0

    stubs = {
        "gi": gi_mod,
        "gi.repository": gi_repo,
        "cairo": cairo_mod,
    }
    saved = {
        k: sys.modules[k]
        for k in list(sys.modules)
        if k.startswith("controlpanel") or k.startswith("common")
    }
    with mock.patch.dict(sys.modules, stubs):
        try:
            for k in list(saved):
                sys.modules.pop(k, None)
            from controlpanel.backend import hardware_backend as hb
            return hb
        finally:
            for k in list(sys.modules):
                if k.startswith("controlpanel") or k.startswith("common"):
                    sys.modules.pop(k, None)
            sys.modules.update(saved)


class _FakeGs:
    def __init__(self, values: dict[str, object]) -> None:
        self.values = dict(values)

    def get_double(self, key: str) -> float:
        return float(self.values[key])

    def set_double(self, key: str, val: float) -> None:
        self.values[key] = float(val)

    def get_strv(self, key: str) -> list[str]:
        return list(self.values.get(key, []))

    def set_strv(self, key: str, val: list[str]) -> None:
        self.values[key] = list(val)


class TestAdr0003IntegerScaleAndCuratedText(unittest.TestCase):
    def test_curated_text_presets_hit_exact_integer_dpi_and_9pt_pixels(self) -> None:
        hb = _load_hardware_backend()

        self.assertEqual(len(hb.CURATED_TEXT_SCALE_PRESETS), 5)
        self.assertAlmostEqual(hb.DEFAULT_RECOMMENDED_TEXT_SCALE, 1.25, places=4)

        expected = [
            (1.00, 96, 12),
            (1.166667, 112, 14),
            (1.25, 120, 15),
            (1.333333, 128, 16),
            (1.50, 144, 18),
        ]
        for (fac, dpi, px_h, _tk, _dk), (efac, edpi, epx) in zip(hb.CURATED_TEXT_SCALE_PRESETS, expected):
            self.assertAlmostEqual(fac, efac, places=5)
            self.assertEqual(dpi, edpi)
            self.assertEqual(px_h, epx)
            # GTK xft-dpi formula: round(96 * 1024 * factor) must land on an exact integer DPI
            xft_dpi_scaled = round(96.0 * 1024.0 * fac)
            self.assertEqual(xft_dpi_scaled, dpi * 1024)
            # Base 9pt pixel height at Xft DPI must be an exact integer
            self.assertEqual((dpi * 9) % 72, 0)
            self.assertEqual((dpi * 9) // 72, px_h)

    def test_snap_and_decoupled_apply_never_write_blurry_intermediate_scales(self) -> None:
        hb = _load_hardware_backend()

        self.assertAlmostEqual(hb.snap_to_curated_text_scale(1.03), 1.00, places=4)
        self.assertAlmostEqual(hb.snap_to_curated_text_scale(1.14), 1.166667, places=4)
        self.assertAlmostEqual(hb.snap_to_curated_text_scale(1.23), 1.25, places=4)
        self.assertAlmostEqual(hb.snap_to_curated_text_scale(1.36), 1.333333, places=4)
        self.assertAlmostEqual(hb.snap_to_curated_text_scale(1.80), 1.50, places=4)

        iface_gs = _FakeGs({"text-scaling-factor": 1.0})
        orig_has_key = hb._schema_has_key
        hb._schema_has_key = lambda gs, k: gs is not None and k in getattr(gs, "values", {})
        try:
            snapped = hb.apply_decoupled_text_scale(1.22, iface_gs)
            self.assertAlmostEqual(snapped, 1.25, places=4)
            self.assertAlmostEqual(iface_gs.values["text-scaling-factor"], 1.25, places=4)
            self.assertAlmostEqual(hb.resolve_decoupled_text_scale(iface_gs), 1.25, places=4)
        finally:
            hb._schema_has_key = orig_has_key

    def test_enforce_integer_100_lock_preserves_decoupled_text_scale(self) -> None:
        hb = _load_hardware_backend()

        aero_gs = _FakeGs({"ui-scale-factor": 1.0})
        iface_gs = _FakeGs({"text-scaling-factor": 1.333333})
        mutter_gs = _FakeGs({"experimental-features": ["scale-monitor-framebuffer", "xwayland-native-scaling", "kms-modifiers"]})
        dinfo = {
            "fractional": True,
            "monitors": [
                {
                    "connector": "HDMI-A-1",
                    "primary": True,
                    "scale": 1.25,
                    "supported_scales": [1.0, 1.25, 1.5, 2.0],
                    "transform": 0,
                    "x": 0,
                    "y": 0,
                }
            ],
        }
        invoked: list[list[str]] = []
        orig_has_key = hb._schema_has_key
        orig_load = hb.load_gsettings_schema
        hb._schema_has_key = lambda gs, k: gs is not None and k in getattr(gs, "values", {})
        hb.load_gsettings_schema = lambda sid: mutter_gs if sid == "org.gnome.mutter" else None
        try:
            comp_changed, frac_disabled = hb.enforce_integer_100_screen_scale(
                dinfo,
                aero_gs,
                _which_fn=lambda name: "/usr/bin/gdctl" if name == "gdctl" else None,
                _run_cmd_fn=lambda argv, timeout=3.0: (invoked.append(list(argv)), (0, ""))[1],
            )
            self.assertTrue(comp_changed)
            self.assertTrue(frac_disabled)
            self.assertEqual(mutter_gs.values["experimental-features"], ["kms-modifiers"])
            self.assertEqual(len(invoked), 1)
            self.assertIn("--scale", invoked[0])
            self.assertIn("1", invoked[0])
            self.assertAlmostEqual(aero_gs.values["ui-scale-factor"], 1.25, places=4)
            # Decoupled text scale must remain completely untouched
            self.assertAlmostEqual(iface_gs.values["text-scaling-factor"], 1.333333, places=4)
        finally:
            hb._schema_has_key = orig_has_key
            hb.load_gsettings_schema = orig_load

    def test_controlpanel_display_and_fonts_have_no_arbitrary_text_slider_or_spinbutton(self) -> None:
        hw_src = (REPO_ROOT / "src" / "apps" / "controlpanel" / "pages" / "hardware_pages.py").read_text(encoding="utf-8")
        self.assertNotIn("scale_slider", hw_src)
        self.assertNotIn("disp.enable_fractional_chk", hw_src)
        self.assertIn("CURATED_TEXT_SCALE_PRESETS", hw_src)
        self.assertIn("enforce_integer_100_screen_scale", hw_src)

        fnt_src = (REPO_ROOT / "src" / "apps" / "controlpanel" / "pages" / "accounts_fonts_pages.py").read_text(encoding="utf-8")
        self.assertNotIn("Gtk.SpinButton", fnt_src)
        self.assertIn("CURATED_TEXT_SCALE_PRESETS", fnt_src)
        self.assertIn("CURATED_MONO_FONT_SIZES", fnt_src)
        self.assertIn("apply_decoupled_text_scale", fnt_src)


class TestAdr0003Win7125UiAndFontconfig(unittest.TestCase):
    def test_tokens_and_schema_lock_win7_125_ui_with_9pt_base_and_yahei(self) -> None:
        tokens = json.loads((REPO_ROOT / "tokens" / "aero7-tokens.json").read_text(encoding="utf-8"))
        m = tokens["metrics"]
        self.assertEqual(m["taskbar_height"], "50px")
        self.assertEqual(m["start_orb_size"], "48px")
        self.assertEqual(m["window_bezel_width"], "7px")
        self.assertEqual(m["headerbar_cutout_height"], "53px")
        self.assertEqual(m["caption_btn_width"], "34px")
        self.assertEqual(m["caption_close_width"], "56px")
        self.assertEqual(m["caption_btn_height"], "24px")
        self.assertEqual(m["win32_btn_min_height"], "24px")
        self.assertEqual(m["explorer_cmdbar_height"], "39px")
        self.assertEqual(m["explorer_details_pane_height"], "66px")
        self.assertEqual(tokens["lockscreen"]["avatar_canvas_size"], "238px")

        f = tokens["fonts"]
        self.assertEqual(f["ui_size"], "9pt")
        self.assertIn("Segoe UI, Microsoft YaHei,", f["ui_sans"])
        self.assertIn("Consolas, Microsoft YaHei,", f["mono"])

        schema_xml = (REPO_ROOT / "src" / "extension" / "schemas" / "org.gnome.shell.extensions.aero7-glass.gschema.xml").read_text(encoding="utf-8")
        self.assertRegex(schema_xml, r'<key name="taskbar-height"[^>]*>\s*<default>50</default>')
        self.assertRegex(schema_xml, r'<key name="ui-scale-factor"[^>]*>\s*<default>1\.25</default>')

    def test_shell_125_classes_do_not_double_scale_font_sizes(self) -> None:
        css = (REPO_ROOT / "src" / "extension" / "stylesheet.css").read_text(encoding="utf-8")
        for block_re in (
            r"\.aero7-task-btn-label-125\s*\{([^}]+)\}",
            r"\.aero7-clock-box-125\s+\.aero7-clock-date\s*\{([^}]+)\}",
            r"\.aero7-start-menu-125\s+\.aero7-start-app-label\s*\{([^}]+)\}",
            r"\.aero7-start-menu-125\s+\.aero7-start-place-label\s*\{([^}]+)\}",
            r"\.aero7-desktop-label-125\s*\{([^}]+)\}",
        ):
            m = re.search(block_re, css, re.S)
            self.assertIsNotNone(m, f"Missing expected -125 selector: {block_re}")
            fsize = re.search(r"font-size:\s*([0-9.]+)pt", m.group(1))
            self.assertIsNotNone(fsize)
            self.assertLessEqual(float(fsize.group(1)), 9.0, f"Selector {block_re} must not inflate font-size above 9pt")

    def test_fontconfig_xml_valid_and_install_uninstall_symmetric(self) -> None:
        fc_path = REPO_ROOT / "src" / "themes" / "fontconfig" / "65-aero7-win7-fonts.conf"
        self.assertTrue(fc_path.is_file())
        tree = ET.parse(fc_path)
        root = tree.getroot()
        self.assertEqual(root.tag, "fontconfig")
        raw = fc_path.read_text(encoding="utf-8")
        self.assertIn("<string>Segoe UI</string>", raw)
        self.assertIn("<string>Microsoft YaHei</string>", raw)
        self.assertIn("<const>hintfull</const>", raw)
        self.assertIn("<const>hintslight</const>", raw)
        self.assertIn("<const>lcddefault</const>", raw)

        inst = (REPO_ROOT / "src" / "scripts" / "install.sh").read_text(encoding="utf-8")
        uninst = (REPO_ROOT / "src" / "scripts" / "uninstall.sh").read_text(encoding="utf-8")
        for marker in (
            "65-aero7-win7-fonts.conf",
            "90-aero7-fonts.conf",
            "/usr/local/share/fonts/aero7-win7",
            "/etc/fonts/conf.d/65-aero7-win7-fonts.conf",
        ):
            self.assertIn(marker, inst)
            self.assertIn(marker, uninst)
        self.assertIn("text-scaling-factor 1.25", inst)
        self.assertIn("gsettings reset org.gnome.desktop.interface text-scaling-factor", uninst)
        self.assertIn("FREETYPE_PROPERTIES=truetype:interpreter-version=40", inst)
        self.assertIn("for _fext in ttf ttc", inst)


if __name__ == "__main__":
    unittest.main()
