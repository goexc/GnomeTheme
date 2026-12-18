#!/usr/bin/env python3
"""
Regression guards for:
  1. GNOME Shell 49 Shell.BlurMode.BACKGROUND shader compositing (glassShader.js):
     never unpremultiply blurLayer's 2% white trigger fill into opaque solid white/blue
     or emit alpha=1.0 over Shell.BlurEffect(BACKGROUND) on Start Menu, Taskbar, or Windows.
  2. GNOME Shell 49 St.DrawingArea cogl_buffer_unmap segfault guard (src/logon/):
     paintWin7CaretOverlay must never call Clutter layout/allocation queries inside `repaint`,
     and all LogonUI repaints must go through coalesced idle `safeQueueRepaint()`.
  3. Lock Screen i18n argument order (`lockScreenStyle.js` -> `t(lang, key)`),
     `install.sh` user-theme system-schema fallback & GDM stale `disable-user-extensions` reset,
     and `byoa_local_override.py` 2560x1440 logon wallpaper cover-scaling.
"""

from __future__ import annotations

import importlib.util
import re
import struct
import tempfile
import unittest
import zlib
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]
GLASS_SHADER_JS = REPO_ROOT / "src" / "extension" / "modules" / "glassShader.js"
WINDOW_GLASS_JS = REPO_ROOT / "src" / "extension" / "modules" / "windowGlass.js"
LOCK_STYLE_JS = REPO_ROOT / "src" / "extension" / "modules" / "lockScreenStyle.js"
EXT_STYLESHEET_CSS = REPO_ROOT / "src" / "extension" / "stylesheet.css"
LOGON_DIR = REPO_ROOT / "src" / "logon"
INSTALL_SH = REPO_ROOT / "src" / "scripts" / "install.sh"
BYOA_PY = REPO_ROOT / "src" / "tools" / "byoa_local_override.py"
OPTICAL_VERIFIER_PY = REPO_ROOT / ".agents" / "skills" / "aero7-deploy-verify" / "scripts" / "verify_5scenes_optical.py"
COVERAGE_REPORT_PY = REPO_ROOT / ".agents" / "skills" / "aero7-deploy-verify" / "scripts" / "win7_coverage_report.py"
EVAL_STANDARD_MD = REPO_ROOT / "docs" / "EVALUATION_STANDARD.md"


def _write_test_png_rgb(path: Path, width: int, height: int, fill_fn) -> None:
    """Minimal stdlib PNG encoder (8-bit RGB, filter 0) for optical guardrail tests."""
    raw_rows = bytearray()
    for y in range(height):
        raw_rows.append(0)
        row = fill_fn(y, width)
        raw_rows.extend(row)

    def _chunk(ctype: bytes, payload: bytes) -> bytes:
        crc = zlib.crc32(ctype + payload) & 0xFFFFFFFF
        return struct.pack(">I4s", len(payload), ctype) + payload + struct.pack(">I", crc)

    ihdr = struct.pack(">IIBBBBB", width, height, 8, 2, 0, 0, 0)
    idat = zlib.compress(bytes(raw_rows), level=1)
    path.write_bytes(b"\x89PNG\r\n\x1a\n" + _chunk(b"IHDR", ihdr) + _chunk(b"IDAT", idat) + _chunk(b"IEND", b""))


def _strip_js_comments(src: str) -> str:
    no_block = re.sub(r"/\*[\s\S]*?\*/", "", src)
    return re.sub(r"//[^\n]*", "", no_block)


class TestGlassBlurAndLogonRepaintSafety(unittest.TestCase):
    def test_glass_shaders_distinguish_static_bg_from_background_blur(self) -> None:
        src = _strip_js_comments(GLASS_SHADER_JS.read_text(encoding="utf-8"))

        # Both Shell/Taskbar/StartMenu and Window shaders must check bg.a > 0.5
        # before treating texture2D(tex, uv) as an opaque blurred backdrop
        self.assertGreaterEqual(
            src.count("float hasStaticBg = (useBlur > 0.5) ? smoothstep(0.45, 0.55, bg.a) : 0.0;"),
            2,
            "Both AERO_GLASS_FRAGMENT_SHADER and AERO_WINDOW_GLASS_FRAGMENT_SHADER must guard hasStaticBg",
        )
        # Never unconditionally unpremultiply blurLayer's 0.02 white trigger fill on useBlur
        self.assertNotIn(
            "vec3 blurredBg = (useBlur > 0.5)\n            ? ((bg.a > 0.001) ? clamp(bg.rgb / bg.a, 0.0, 1.0) : bg.rgb)",
            src,
        )
        # Never unconditionally output opaque alpha=1.0 on Shell.BlurMode.BACKGROUND
        self.assertNotIn(
            "if (useBlur > 0.5) {\n                cogl_color_out = vec4(rgb, 1.0) * shapeAlpha * cogl_color_in;",
            src,
        )
        self.assertNotIn(
            "if (useBlur > 0.5) {\n            cogl_color_out = vec4(rgb, 1.0) * shapeAlpha * cogl_color_in;",
            src,
        )

    def test_logon_repaint_safety_no_layout_queries_in_caret_repaint(self) -> None:
        auth_src = _strip_js_comments((LOGON_DIR / "logonAuthPrompt.js").read_text(encoding="utf-8"))
        sprites_src = _strip_js_comments((LOGON_DIR / "logonSprites.js").read_text(encoding="utf-8"))
        chrome_src = _strip_js_comments((LOGON_DIR / "logonChrome.js").read_text(encoding="utf-8"))

        self.assertIn("export function safeQueueRepaint(", sprites_src)
        self.assertIn("area._aero7InRepaint", sprites_src)
        self.assertIn("GLib.idle_add(GLib.PRIORITY_DEFAULT_IDLE", sprites_src)

        # Extract paintWin7CaretOverlay body and verify zero layout-forcing Clutter queries inside repaint
        m = re.search(
            r"export function paintWin7CaretOverlay\s*\([^)]*\)\s*\{([\s\S]*?)^\}",
            auth_src,
            flags=re.MULTILINE,
        )
        self.assertIsNotNone(m, "paintWin7CaretOverlay not found")
        assert m is not None
        body = m.group(1)
        for forbidden in ("get_allocation_box", "get_cursor_rect", "position_to_coords", "get_transformed_position"):
            self.assertNotIn(
                forbidden,
                body,
                f"paintWin7CaretOverlay must not call {forbidden}() inside St.DrawingArea repaint",
            )

        # All LogonUI modules except safeQueueRepaint itself must route repaints via safeQueueRepaint
        for name, text in (("logonAuthPrompt.js", auth_src), ("logonChrome.js", chrome_src)):
            self.assertNotIn(".queue_repaint()", text, f"{name} must use safeQueueRepaint() instead of raw queue_repaint()")

    def test_lockscreen_translate_arg_order_and_install_gdm_guards(self) -> None:
        lock_src = _strip_js_comments(LOCK_STYLE_JS.read_text(encoding="utf-8"))
        self.assertNotIn("t(key, lang)", lock_src, "i18n.js t() takes (lang, key), not (key, lang)")
        self.assertGreaterEqual(lock_src.count("translate: (key, lang) => t(lang, key)"), 3)

        logon_core = _strip_js_comments((LOGON_DIR / "logonCore.js").read_text(encoding="utf-8"))
        self.assertIn("res !== lang", logon_core)

        install_src = INSTALL_SH.read_text(encoding="utf-8")
        # System-schema fallback for user-theme (AlmaLinux 10.3 installs schema in /usr/share/glib-2.0/schemas)
        self.assertIn("gsettings set org.gnome.shell.extensions.user-theme name 'Aero7-Glass'", install_src)
        # Clear stale crash-recovery disable-user-extensions=true from GDM user-db
        self.assertIn("dconf reset /org/gnome/shell/disable-user-extensions", install_src)

        byoa_src = BYOA_PY.read_text(encoding="utf-8")
        self.assertIn("def _cover_scale_png(", byoa_src)
        self.assertIn('_cover_scale_png(item, target, 2560, 1440)', byoa_src)

        ext_css = EXT_STYLESHEET_CSS.read_text(encoding="utf-8")
        self.assertNotIn(
            ".aero7-unlock-dialog .login-dialog-prompt-entry,\n.aero7-unlock-dialog .unlock-dialog-clock-time",
            ext_css,
            "Extension stylesheet must not apply dark clock text-shadow onto the white password entry",
        )
        self.assertIn(".aero7-unlock-dialog .login-dialog-prompt-entry StLabel.hint-text", ext_css)

        # Batch 1 & 2 guards: rounded headerLayer blur clip + GDM AccountsService avatar sync
        wg_src = WINDOW_GLASS_JS.read_text(encoding="utf-8")
        self.assertIn("border-radius: 8px 8px 0 0;", wg_src)
        self.assertIn("entry.lastHeaderRadCss", wg_src)
        self.assertIn("/var/lib/AccountsService/icons/${TARGET_USER}", install_src)
        self.assertIn("/usr/share/backgrounds/aero7-glass/logon/default-avatar.png", install_src)

    def test_5scene_optical_guardrail_passes_calibrated_and_catches_regressions(self) -> None:
        spec = importlib.util.spec_from_file_location("verify_5scenes_optical", OPTICAL_VERIFIER_PY)
        assert spec is not None and spec.loader is not None
        mod = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(mod)

        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            w, h = 2560, 1440

            def _desktop_row(y: int, width: int) -> bytes:
                if y >= 1390:
                    # Calibrated Win7 smoky taskbar RGB(34, 106, 155) + ShowDesktop RGB(42, 74, 110)
                    return bytes([34, 106, 155]) * (width - 18) + bytes([42, 74, 110]) * 18
                return bytes([35, 171, 250]) * width

            def _start_row(y: int, width: int) -> bytes:
                if y >= 1390:
                    return _desktop_row(y, width)
                if 800 <= y < 1390:
                    # Left white pane + right smoky sapphire glass (top L~110, bot L~98)
                    right_rgb = bytes([80, 120, 140]) if y < 1080 else bytes([72, 104, 120])
                    return bytes([250, 250, 250]) * 310 + right_rgb * 200 + bytes([35, 171, 250]) * (width - 510)
                return bytes([35, 171, 250]) * width

            def _win_row(y: int, width: int) -> bytes:
                if 290 <= y < 370:
                    # Translucent crystal window header with diagonal highlight variance
                    row = bytearray(bytes([35, 171, 250]) * width)
                    for x in range(800, 1600):
                        boost = 35 if ((x + y) // 40) % 2 == 0 else 0
                        row[x * 3 : x * 3 + 3] = bytes([110 + boost, 175 + boost, 220 + min(35, boost)])
                    return bytes(row)
                return _desktop_row(y, width)

            def _logon_row(y: int, width: int) -> bytes:
                # Full-bleed Win7 aurora blue gradient (non-zero edge std) + crisp white password field
                c = max(0, min(255, int(10 + (y % 90) * 0.4)))
                base = bytearray(bytes([c, 130 + (c // 2), 230]) * width)
                if 760 <= y <= 795:
                    base[1200 * 3 : 1400 * 3] = bytes([250, 250, 250]) * 200
                return bytes(base)

            p_d = root / "d.png"
            p_s = root / "s.png"
            p_w = root / "w.png"
            p_l = root / "l.png"
            p_g = root / "g.png"
            _write_test_png_rgb(p_d, w, h, _desktop_row)
            _write_test_png_rgb(p_s, w, h, _start_row)
            _write_test_png_rgb(p_w, w, h, _win_row)
            _write_test_png_rgb(p_l, w, h, _logon_row)
            _write_test_png_rgb(p_g, w, h, _logon_row)

            ok_rep = mod.evaluate_5scenes(p_d, p_s, p_w, p_l, p_g, win7_desktop=p_d, win7_startmenu=p_s)
            self.assertTrue(ok_rep["passed"], f"Expected calibrated synthetic 5-scene PASS, got: {ok_rep}")

            # Regression check: opaque taskbar jump when Start Menu opens + Adwaita dark gray GDM fallback
            p_s_bad = root / "s_bad.png"
            p_g_bad = root / "g_bad.png"
            _write_test_png_rgb(
                p_s_bad,
                w,
                h,
                lambda y, width: bytes([185, 215, 240]) * width if y >= 1390 else _start_row(y, width),
            )
            _write_test_png_rgb(p_g_bad, w, h, lambda y, width: bytes([42, 42, 42]) * width)
            bad_rep = mod.evaluate_5scenes(p_d, p_s_bad, p_w, p_l, p_g_bad, win7_desktop=p_d, win7_startmenu=p_s)
            self.assertFalse(bad_rep["passed"])
            failed_names = {c["name"] for c in bad_rep["checks"] if not c["passed"]}
            self.assertIn("taskbar_startmenu_zero_jump", failed_names)
            self.assertIn("gdm_win7_logonui_integrity", failed_names)

            # Dual-dimension scorecard (docs/EVALUATION_STANDARD.md): M x R + Bucket min(M, R) + P0 Veto
            self.assertTrue(EVAL_STANDARD_MD.is_file(), "docs/EVALUATION_STANDARD.md must exist")
            std_text = EVAL_STANDARD_MD.read_text(encoding="utf-8")
            for marker in ("M1", "M2", "M3", "M4", "R1", "R2", "R3", "R4", "V1", "V6", "GNOME 49", "aero7-dwm"):
                self.assertIn(marker, std_text)

            sc_ok = mod.compute_dual_scorecard(
                ok_rep,
                session="gnome49",
                preflight_passed=True,
                tests_passed=True,
                verify_passed=True,
                coredumps=0,
                pointer_offset_px=0.0,
            )
            self.assertTrue(sc_ok["passed"])
            self.assertEqual(sc_ok["grade"], "A")
            self.assertEqual(sc_ok["quadrant"], "RELEASE_READY")
            self.assertEqual(sc_ok["veto_count"], 0)
            self.assertEqual(sc_ok["mechanism"]["score"], 100.0)
            self.assertEqual(sc_ok["reality"]["score"], 100.0)
            self.assertEqual(sc_ok["effective_score"], 100.0)

            # Anti-gaming cap: regex-only tests cap (M1+M2) at 40% (=22/55) => FRAGILE_LOW_M_HIGH_R FAIL
            sc_regex = mod.compute_dual_scorecard(
                ok_rep,
                session="gnome49",
                preflight_passed=True,
                tests_passed=True,
                regex_only_tests=True,
                verify_passed=True,
            )
            self.assertTrue(sc_regex["mechanism"]["anti_gaming_capped"])
            self.assertLessEqual(
                sc_regex["mechanism"]["subscores"]["M1"] + sc_regex["mechanism"]["subscores"]["M2"],
                22.01,
            )
            self.assertEqual(sc_regex["effective_score"], min(sc_regex["mechanism"]["score"], sc_regex["reality"]["score"]))
            self.assertEqual(sc_regex["quadrant"], "FRAGILE_LOW_M_HIGH_R")
            self.assertEqual(sc_regex["grade"], "FAIL")

            # P0 Veto V4: pointer hit-test offset > 2px (e.g., aero7-dwm CSD 36px shadow offset) forces FAIL
            sc_ptr = mod.compute_dual_scorecard(
                ok_rep,
                session="aero7-dwm",
                preflight_passed=True,
                tests_passed=True,
                verify_passed=True,
                pointer_offset_px=36.0,
            )
            self.assertFalse(sc_ptr["passed"])
            self.assertEqual(sc_ptr["grade"], "FAIL")
            self.assertIn("V4", {v["code"] for v in sc_ptr["vetoes"]})

            # P0 Vetoes V1/V3/V5/V6 all force FAIL
            sc_bad = mod.compute_dual_scorecard(
                bad_rep,
                session="gnome49",
                preflight_passed=True,
                tests_passed=True,
                verify_passed=True,
                coredumps=1,
                cross_session_substituted=True,
                services_intact=False,
            )
            self.assertFalse(sc_bad["passed"])
            self.assertEqual(sc_bad["grade"], "FAIL")
            veto_codes = {v["code"] for v in sc_bad["vetoes"]}
            self.assertTrue({"V1", "V3", "V5", "V6"}.issubset(veto_codes))
            self.assertEqual(sc_bad["effective_score"], min(sc_bad["mechanism"]["score"], sc_bad["reality"]["score"]))

    def test_win7_coverage_report_emits_dual_dimension_fields(self) -> None:
        spec = importlib.util.spec_from_file_location("win7_coverage_report", COVERAGE_REPORT_PY)
        assert spec is not None and spec.loader is not None
        cov = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(cov)

        data = cov.load_matrix(REPO_ROOT / "docs" / "win7_aero_matrix_v2.json")
        summary = cov.compute_summary(data)
        self.assertIn("dual_dimension", summary)
        dd = summary["dual_dimension"]
        self.assertEqual(dd["mechanism_coverage_pct"], summary["effective_coverage_pct"])
        self.assertIsNone(dd["reality_coverage_pct"])
        self.assertIsNotNone(dd["warning"])

        # Synthetic matrix with reality_score verifies min(M, R) bucket cap
        sample = {
            "baseline_version": "test",
            "target_coverage_pct": 90.0,
            "domains": [{"id": "d1", "name": "D1", "weight_pct": 100.0}],
            "milestones": [{"id": "M1", "title": "M1"}],
            "items": [
                {
                    "id": "T1",
                    "domain": "d1",
                    "title": "Item 1",
                    "status": "implemented",
                    "score": 1.0,
                    "reality_score": 0.6,
                    "weight": 10,
                    "capture_mode": "static",
                    "target_milestone": "done",
                }
            ],
        }
        self.assertEqual(cov.validate_matrix(sample), [])
        s2 = cov.compute_summary(sample)
        self.assertEqual(s2["dual_dimension"]["mechanism_coverage_pct"], 100.0)
        self.assertEqual(s2["dual_dimension"]["reality_coverage_pct"], 60.0)
        self.assertEqual(s2["dual_dimension"]["effective_dual_pct"], 60.0)


if __name__ == "__main__":
    unittest.main()
