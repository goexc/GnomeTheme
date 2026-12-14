#!/usr/bin/env python3
"""
M17 Bare-Metal 2K@125% Visual & Interaction Parity Regression Suite.

Covers:
  - M17.1: 3-tier Win7 Aero cursor schemes (Standard / Large / Extra Large) across
           open-source generator, BYOA converter/override, build, install/uninstall,
           and Control Panel 5-language Mouse Properties.
  - M17.2: 125% Wayland fractional scaling GTK4 text clarity (multiple-of-4 CSD
           shadow radii, snap_logical_dimension grid snapping, GTK 4.16 manual
           hinted font rendering, symmetric settings.ini install/uninstall).
  - M17.3: Taskbar unrunning pinned icon hover 1:1 Win7 calibration (subtle
           vertically-fading left/right borders + Hot-Track glow, no closed box).
  - M17.4: Desktop icon hover/selection box 1:1 Win7 square proportion &
           uniform 4-sided 1px border calibration (no thick top edge).
"""

from __future__ import annotations

import json
import re
import struct
import sys
import tempfile
import unittest
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]
SRC_ASSETS = REPO_ROOT / "src" / "assets"
SRC_TOOLS = REPO_ROOT / "src" / "tools"
SRC_APPS = REPO_ROOT / "src" / "apps"

for p in (SRC_ASSETS, SRC_TOOLS, SRC_APPS):
    if str(p) not in sys.path:
        sys.path.insert(0, str(p))


def _xcursor_chunks(data: bytes) -> dict[int, tuple[int, int, int, int, list[int]]]:
    """Parse XCursor chunks keyed by nominal size -> (w, h, hx, hy, argb_pixels) for first frame."""
    magic, hdr_sz, _ver, ntoc = struct.unpack_from("<4sIII", data, 0)
    assert magic == b"Xcur" and hdr_sz == 16
    out: dict[int, tuple[int, int, int, int, list[int]]] = {}
    for i in range(ntoc):
        ctype, nominal, pos = struct.unpack_from("<III", data, 16 + i * 12)
        if ctype != 0xFFFD0002 or nominal in out:
            continue
        _chdr, _ct2, _nom2, _cver, w, h, hx, hy, _delay = struct.unpack_from("<IIIIIIIII", data, pos)
        px = list(struct.unpack_from(f"<{w * h}I", data, pos + 36))
        out[nominal] = (w, h, hx, hy, px)
    return out


def _opaque_bbox_height(w: int, h: int, px: list[int]) -> int:
    ys = [y for y in range(h) for x in range(w) if ((px[y * w + x] >> 24) & 0xFF) > 24]
    return (max(ys) - min(ys) + 1) if ys else 0


class TestM17CursorSchemes(unittest.TestCase):
    def test_opensource_generates_all_three_aero_schemes_with_monotonic_sizes(self) -> None:
        from generators.cursors_sounds import (
            AERO7_CURSOR_THEME_IDS,
            generate_all_cursor_themes,
        )

        self.assertEqual(
            AERO7_CURSOR_THEME_IDS,
            ("Aero7-Cursors", "Aero7-Cursors-Large", "Aero7-Cursors-XL"),
        )
        manifest = json.loads((SRC_ASSETS / "icon-manifest.json").read_text(encoding="utf-8"))
        with tempfile.TemporaryDirectory() as td:
            cur_root = Path(td)
            generate_all_cursor_themes(cur_root, manifest)
            heights_32: list[int] = []
            for tid in AERO7_CURSOR_THEME_IDS:
                tdir = cur_root / tid
                idx = tdir / "index.theme"
                cur_t = tdir / "cursor.theme"
                self.assertTrue(idx.is_file(), f"Missing {tid}/index.theme")
                self.assertTrue(cur_t.is_file(), f"Missing {tid}/cursor.theme")
                self.assertNotIn(b"\r\n", idx.read_bytes())
                self.assertNotIn(b"\r\n", cur_t.read_bytes())
                self.assertIn(f"Name={tid}", idx.read_text(encoding="utf-8"))

                lp = tdir / "cursors" / "left_ptr"
                self.assertTrue(lp.is_file(), f"Missing {tid}/cursors/left_ptr")
                chunks = _xcursor_chunks(lp.read_bytes())
                for req_sz in (24, 32, 48, 64):
                    self.assertIn(req_sz, chunks, f"{tid}/left_ptr missing {req_sz}px chunk")
                w, h, _hx, _hy, px = chunks[32]
                heights_32.append(_opaque_bbox_height(w, h, px))

            self.assertLess(
                heights_32[0],
                heights_32[1],
                f"Expected Standard < Large arrow height at 32px, got {heights_32}",
            )
            self.assertLess(
                heights_32[1],
                heights_32[2],
                f"Expected Large < XL arrow height at 32px, got {heights_32}",
            )

    def test_win_asset_converter_supports_all_three_schemes_and_24_64_synthesis(self) -> None:
        import win_asset_converter as wac

        theme_ids = tuple(spec[0] for spec in wac.AERO7_CURSOR_THEME_SPECS)
        self.assertEqual(theme_ids, ("Aero7-Cursors", "Aero7-Cursors-Large", "Aero7-Cursors-XL"))
        self.assertIn(24, wac.DEFAULT_CUR_SIZES)
        self.assertIn(32, wac.DEFAULT_CUR_SIZES)
        self.assertIn(48, wac.DEFAULT_CUR_SIZES)
        self.assertIn(64, wac.DEFAULT_CUR_SIZES)
        self.assertIn("Windows Aero", wac.WINDOWS_CURSOR_MAPS_BY_SCHEME)
        self.assertIn("Windows Aero L", wac.WINDOWS_CURSOR_MAPS_BY_SCHEME)
        self.assertIn("Windows Aero XL)", wac.WINDOWS_CURSOR_MAPS_BY_SCHEME)
        self.assertEqual(wac.WINDOWS_CURSOR_MAPS_BY_SCHEME["Windows Aero"]["left_ptr"][0], "aero_arrow.cur")
        self.assertEqual(wac.WINDOWS_CURSOR_MAPS_BY_SCHEME["Windows Aero L"]["left_ptr"][0], "aero_arrow_l.cur")
        self.assertEqual(wac.WINDOWS_CURSOR_MAPS_BY_SCHEME["Windows Aero XL)"]["left_ptr"][0], "aero_arrow_xl.cur")

        # Verify exact 2x2 downsample (48 -> 24) and upscale (48 -> 64)
        solid_48 = [(255 << 24) | (200 << 16) | (150 << 8) | 100] * (48 * 48)
        w24, h24, hx24, hy24, px24 = wac._resize_xcur_argb(48, 48, 4, 2, solid_48, 24)
        self.assertEqual((w24, h24, hx24, hy24, len(px24)), (24, 24, 2, 1, 24 * 24))
        self.assertEqual(px24[0], solid_48[0])

        w64, h64, _hx64, _hy64, px64 = wac._resize_xcur_argb(48, 48, 3, 3, solid_48, 64)
        self.assertEqual((w64, h64, len(px64)), (64, 64, 64 * 64))
        self.assertEqual(px64[0], solid_48[0])

    def test_cp_i18n_has_all_three_system_scheme_names_in_5_languages(self) -> None:
        from controlpanel.cp_i18n import STRINGS

        keys = (
            "mouse.dlg.scheme_aero7_system",
            "mouse.dlg.scheme_aero7_large_system",
            "mouse.dlg.scheme_aero7_xl_system",
        )
        for lang in ("en", "zh-CN", "zh-TW", "ja", "ko"):
            self.assertIn(lang, STRINGS)
            for k in keys:
                val = STRINGS[lang].get(k, "")
                self.assertTrue(val.strip(), f"Missing/empty i18n key {k} in {lang}")

    def test_install_and_uninstall_cursor_symmetry(self) -> None:
        install_sh = (REPO_ROOT / "src" / "scripts" / "install.sh").read_text(encoding="utf-8")
        uninstall_sh = (REPO_ROOT / "src" / "scripts" / "uninstall.sh").read_text(encoding="utf-8")
        for tid in ("Aero7-Cursors", "Aero7-Cursors-Large", "Aero7-Cursors-XL"):
            self.assertIn(tid, install_sh)
            self.assertIn(f".local/share/icons/{tid}", uninstall_sh)
            self.assertIn(f".icons/{tid}", uninstall_sh)
            self.assertIn(f"/usr/share/icons/{tid}", uninstall_sh)


class TestM17FractionalScalingSharpness(unittest.TestCase):
    def test_snap_logical_dimension_formula(self) -> None:
        # Pure arithmetic check via regex/AST or source import without requiring GTK display
        src = (REPO_ROOT / "src" / "apps" / "common" / "aero7_window.py").read_text(encoding="utf-8")
        self.assertIn("def snap_logical_dimension(", src)
        self.assertIn("def configure_crisp_gtk4_font_rendering(", src)
        self.assertIn("Gtk.FontRendering.MANUAL", src)
        self.assertIn("_on_dialog_realize_snap_grid", src)
        self.assertIn("_on_dialog_map_snap_grid", src)

        # Evaluate snap_logical_dimension standalone
        ns: dict[str, object] = {}
        m = re.search(r"(def snap_logical_dimension\([^\n]+\n(?:    .*\n|\n)+)", src)
        self.assertIsNotNone(m)
        exec(m.group(1), ns)  # noqa: S102
        snap = ns["snap_logical_dimension"]
        self.assertEqual(snap(418), 420)
        self.assertEqual(snap(599), 600)
        self.assertEqual(snap(896), 896)
        self.assertEqual(snap(576), 576)
        self.assertEqual(snap(547), 548)
        self.assertEqual(snap(-1), -1)
        self.assertEqual(snap(0), 0)

    def test_all_gtk4_csd_window_shadows_avoid_mod4_eq_2_blur_radii(self) -> None:
        files = [
            REPO_ROOT / "tokens" / "aero7-tokens.json",
            REPO_ROOT / "src" / "apps" / "common" / "aero7_chrome.css",
            REPO_ROOT / "src" / "apps" / "common" / "aero7_window.py",
            REPO_ROOT / "src" / "apps" / "controlpanel" / "controlpanel.css",
            REPO_ROOT / "src" / "explorer" / "explorer.css",
            REPO_ROOT / "src" / "taskmgr" / "taskmgr.css",
        ]
        for f in files:
            txt = f.read_text(encoding="utf-8")
            self.assertNotIn("0 18px 46px", txt, f"{f.name} still uses non-mult-4 CSD shadow 0 18px 46px")
            self.assertNotIn("0 14px 36px", txt, f"{f.name} still uses non-mult-4 CSD shadow 0 14px 36px")
            self.assertNotIn("0 4px 12px", txt, f"{f.name} still uses non-mult-4 backdrop shadow 0 4px 12px")

    def test_install_and_uninstall_gtk4_settings_ini_symmetry(self) -> None:
        install_sh = (REPO_ROOT / "src" / "scripts" / "install.sh").read_text(encoding="utf-8")
        uninstall_sh = (REPO_ROOT / "src" / "scripts" / "uninstall.sh").read_text(encoding="utf-8")
        self.assertIn(".config/gtk-4.0/settings.ini.aero7-backup", install_sh)
        self.assertIn("gtk-font-rendering=manual", install_sh)
        self.assertIn("gtk-hint-font-metrics=true", install_sh)
        self.assertIn("font-hinting 'full'", install_sh)
        self.assertIn(".config/gtk-4.0/settings.ini.aero7-backup", uninstall_sh)
        self.assertIn('rm -f "${TARGET_HOME}/.config/gtk-4.0/settings.ini"', uninstall_sh)


class TestM17TaskbarHoverCalibration(unittest.TestCase):
    def test_unrunning_pinned_hover_draws_etched_side_borders_without_closed_tile(self) -> None:
        js = (REPO_ROOT / "src" / "extension" / "modules" / "taskbar.js").read_text(encoding="utf-8")
        m = re.search(
            r"if\s*\(\s*!state\.isRunning\s*&&\s*hoverActive\s*\)\s*\{(?P<branch>.*?)\}\s*else if\s*\(\s*state\.isRunning\s*\)",
            js,
            flags=re.DOTALL,
        )
        self.assertIsNotNone(m, "taskbar.js must branch `if (!state.isRunning && hoverActive)` before `else if (state.isRunning)`")
        branch = m.group("branch")
        # Must NOT draw a closed 4-sided rounded glass tile box for unrunning pinned hover
        self.assertNotIn("drawRoundedRect", branch)
        # Must draw vertically-fading dark + light etched left/right side borders
        self.assertIn("darkEdge", branch)
        self.assertIn("lightEdge", branch)
        self.assertIn("moveTo(0.5, edgeTop)", branch)
        self.assertIn("moveTo(tileW - 0.5, edgeTop)", branch)
        # Must preserve Hot-Track GPU sprite with radial gradient & translation_x
        self.assertIn("hotTrackSprite", js)
        self.assertIn("this._hotTrackEnabled", js)
        self.assertIn("RadialGradient", js)
        self.assertIn("hotTrackSprite.translation_x", js)


class TestM174DesktopIconSquareAndUniformBorder(unittest.TestCase):
    EXPECTED_PRESETS = {
        "small": (32, 88, 76, 92, 96, 104),
        "medium": (48, 96, 88, 108, 104, 124),
        "large": (64, 116, 108, 128, 124, 144),
    }

    def test_presets_define_near_square_tileMinH_and_two_line_room(self) -> None:
        dm_path = REPO_ROOT / "src" / "extension" / "modules" / "displayMetrics.js"
        di_path = REPO_ROOT / "src" / "extension" / "modules" / "desktopIcons.js"
        dm_raw = dm_path.read_bytes()
        di_raw = di_path.read_bytes()
        self.assertNotIn(b"\r\n", dm_raw, "displayMetrics.js must use pure Unix LF")
        self.assertNotIn(b"\r\n", di_raw, "desktopIcons.js must use pure Unix LF")
        dm_src = dm_raw.decode("utf-8")
        di_src = di_raw.decode("utf-8")

        self.assertIn("tileMinH: toStage(Math.round(baseTileMinH * dScale))", dm_src)

        for key, expected in self.EXPECTED_PRESETS.items():
            m_dm = re.search(
                rf"{key}\s*:\s*buildDeskPreset\(\s*(\d+)\s*,\s*(\d+)\s*,\s*(\d+)\s*,\s*(\d+)\s*,\s*(\d+)\s*,\s*(\d+)\s*,",
                dm_src,
            )
            self.assertIsNotNone(m_dm, f"displayMetrics.js missing calibrated buildDeskPreset for '{key}'")
            vals = tuple(int(m_dm.group(i)) for i in range(1, 7))
            self.assertEqual(vals, expected, f"displayMetrics.js '{key}' preset drifted: {vals} != {expected}")
            _icon, tile_w, tile_min_h, tile_h, cell_w, cell_h = vals
            ratio = tile_min_h / tile_w
            self.assertGreaterEqual(ratio, 0.82, f"{key} tileMinH/tileW ratio too flat: {ratio:.3f}")
            self.assertLessEqual(ratio, 1.05, f"{key} tileMinH/tileW ratio too tall: {ratio:.3f}")
            self.assertLess(tile_min_h, tile_h, f"{key} must allow 2-line expansion above tileMinH")
            self.assertLess(tile_h, cell_h, f"{key} 2-line tileH must fit inside cellH")
            self.assertLess(tile_w, cell_w, f"{key} tileW must fit inside cellW")

            m_di = re.search(
                rf"{key}\s*:\s*\{{(?P<body>[^}}]+)\}}",
                di_src,
                flags=re.DOTALL,
            )
            self.assertIsNotNone(m_di, f"desktopIcons.js ICON_METRICS missing '{key}'")
            body = m_di.group("body")
            parsed: dict[str, int] = {}
            for field in ("iconSize", "tileW", "tileMinH", "tileH", "cellW", "cellH"):
                mf = re.search(rf"\b{field}\s*:\s*(\d+)", body)
                self.assertIsNotNone(mf, f"desktopIcons.js ICON_METRICS.{key} missing '{field}'")
                parsed[field] = int(mf.group(1))
            di_vals = (
                parsed["iconSize"],
                parsed["tileW"],
                parsed["tileMinH"],
                parsed["tileH"],
                parsed["cellW"],
                parsed["cellH"],
            )
            self.assertEqual(di_vals, expected, f"desktopIcons.js ICON_METRICS.{key} drifted from displayMetrics.js")

    def test_create_tile_and_interaction_bounds_use_dynamic_tile_height(self) -> None:
        di_src = (REPO_ROOT / "src" / "extension" / "modules" / "desktopIcons.js").read_text(encoding="utf-8")

        m_create = re.search(
            r"_createTile\(item\)\s*\{(?P<body>.*?)\n    \}\n\n    // === Grid Math",
            di_src,
            flags=re.DOTALL,
        )
        self.assertIsNotNone(m_create, "Could not locate _createTile(item) in desktopIcons.js")
        create_body = m_create.group("body")
        self.assertNotIn(
            "height: metrics.tileH",
            create_body,
            "_createTile must NOT lock fixed height: metrics.tileH",
        )
        self.assertIn("width: metrics.tileW", create_body)
        self.assertIn("y_align: Clutter.ActorAlign.START", create_body)
        self.assertIn("min-height: ${tileMinH}px; max-height: ${metrics.tileH}px;", create_body)
        self.assertIn("line_wrap = true", create_body)
        self.assertIn("Pango.WrapMode.WORD_CHAR", create_body)
        self.assertIn("Pango.EllipsizeMode.END", create_body)

        self.assertIn("_getTileHeight(tileObj)", di_src)
        self.assertIn("tileObj?.actor?.height || metrics.tileMinH || metrics.tileH", di_src)

        for method_sig, next_sig in (
            (r"\n    _beginVisualDrag\(\)", r"\n    _findDropTargetAt\("),
            (r"\n    _findDropTargetAt\(", r"\n    _setDropTargetHighlight\("),
            (r"\n    _updateIconDrag\(", r"\n    _buildOccupiedSetExcluding\("),
            (r"\n    _updateMarquee\(", r"\n    _finishMarquee\("),
        ):
            mm = re.search(rf"{method_sig}.*?(?={next_sig})", di_src, flags=re.DOTALL)
            self.assertIsNotNone(mm, f"Could not locate {method_sig} in desktopIcons.js")
            block = mm.group(0)
            self.assertIn("_getTileHeight(", block, f"{method_sig} must query actual tile height via _getTileHeight()")
            self.assertNotIn("metrics.tileH", block, f"{method_sig} must not hardcode metrics.tileH")

    def test_desktop_tile_css_has_uniform_four_sided_border_without_thick_top_edge(self) -> None:
        css_path = REPO_ROOT / "src" / "extension" / "stylesheet.css"
        raw = css_path.read_bytes()
        self.assertNotIn(b"\r\n", raw, "src/extension/stylesheet.css must use pure Unix LF")
        self.assertNotIn(b"\r", raw, "src/extension/stylesheet.css must not contain CR bytes")
        css = raw.decode("utf-8")

        m_base = re.search(r"\.aero7-desktop-tile\s*\{(?P<body>[^}]+)\}", css)
        self.assertIsNotNone(m_base, "Missing .aero7-desktop-tile rule")
        self.assertIn("padding: 5px 4px 5px 4px;", m_base.group("body"))

        target_selectors = (
            r"\.aero7-desktop-tile:hover",
            r"\.aero7-desktop-tile\.selected",
            r"\.aero7-desktop-tile\.selected:hover",
            r"\.aero7-desktop-tile\.drop-target",
            r"\.aero7-desktop-snap-preview",
        )
        for sel in target_selectors:
            m_rule = re.search(rf"{sel}\s*\{{(?P<body>[^}}]+)\}}", css)
            self.assertIsNotNone(m_rule, f"Missing CSS rule {sel}")
            body = m_rule.group("body")
            self.assertNotIn(
                "border-top-color",
                body,
                f"{sel} must NOT override border-top-color (causes thick top edge)",
            )
            self.assertNotIn(
                "inset 0 1px 0",
                body,
                f"{sel} must NOT use top-only inset 0 1px 0 shadow (doubles top edge thickness)",
            )
            self.assertRegex(
                body,
                r"border:\s*1px\s+solid\s+rgba\(",
                f"{sel} must define a uniform 4-sided 1px solid border",
            )
            m_bs = re.search(r"box-shadow\s*:\s*([^;]+);", body)
            self.assertIsNotNone(m_bs, f"{sel} must define a uniform 4-sided inset box-shadow")
            bs_val = m_bs.group(1).strip()
            self.assertIn("inset 0 0 0 1px rgba(255, 255, 255,", bs_val)
            # Enforce St CSS single box-shadow constraint (no commas outside rgba(...))
            cleaned = re.sub(r"rgba?\([^)]*\)", "COLOR", bs_val)
            self.assertNotIn(",", cleaned, f"{sel} violates St CSS single box-shadow rule: {bs_val}")

        # Verify ADR-0003 L12 anti-double-scaling on desktop labels stays intact
        for sel in (r"\.aero7-desktop-label", r"\.aero7-desktop-label-125"):
            m_lbl = re.search(rf"{sel}\s*\{{(?P<body>[^}}]+)\}}", css)
            self.assertIsNotNone(m_lbl)
            self.assertIn("font-size: 9pt;", m_lbl.group("body"))


if __name__ == "__main__":
    unittest.main()
