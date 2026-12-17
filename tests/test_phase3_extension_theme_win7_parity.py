#!/usr/bin/env python3
"""
Phase 3 regression tests: GNOME Shell Extension, LogonUI/GDM, and GTK4/GTK3
Windows 7 SP1 mechanism & original-UI-asset parity.

Pure Python standard library `unittest` (plus optional Node math check when `node` is present).
"""

from __future__ import annotations

import importlib.util
import json
import re
import sys
import unittest
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]
SRC_DIR = REPO_ROOT / "src"
EXT_DIR = SRC_DIR / "extension"
EXT_MODS = EXT_DIR / "modules"
EXT_SHARED = EXT_MODS / "shared"
LOGON_DIR = SRC_DIR / "logon"
GDM_TMPL = SRC_DIR / "gdm" / "gdm-overlay.css.tmpl"
GTK4_TMPL = SRC_DIR / "themes" / "gtk-4.0" / "gtk.css.tmpl"
GTK3_TMPL = SRC_DIR / "themes" / "gtk-3.0" / "gtk.css.tmpl"
TOKENS_PATH = REPO_ROOT / "tokens" / "aero7-tokens.json"
BUILD_PY = SRC_DIR / "scripts" / "build.py"


def _load_build_mod():
    spec = importlib.util.spec_from_file_location("aero7_phase3_build_mod", BUILD_PY)
    assert spec and spec.loader
    mod = importlib.util.module_from_spec(spec)
    sys.modules["aero7_phase3_build_mod"] = mod
    spec.loader.exec_module(mod)
    return mod


def _strip_js_comments(source: str) -> str:
    out: list[str] = []
    i = 0
    n = len(source)
    in_str: str | None = None
    while i < n:
        ch = source[i]
        nxt = source[i + 1] if i + 1 < n else ""
        if in_str is not None:
            out.append(ch)
            if ch == "\\" and i + 1 < n:
                out.append(nxt)
                i += 2
                continue
            if ch == in_str:
                in_str = None
            i += 1
            continue
        if ch in ("'", '"', "`"):
            in_str = ch
            out.append(ch)
            i += 1
            continue
        if ch == "/" and nxt == "/":
            i += 2
            while i < n and source[i] != "\n":
                i += 1
            continue
        if ch == "/" and nxt == "*":
            i += 2
            while i < n:
                if source[i] == "*" and i + 1 < n and source[i + 1] == "/":
                    i += 2
                    break
                if source[i] == "\n":
                    out.append("\n")
                i += 1
            continue
        out.append(ch)
        i += 1
    return "".join(out)


class TestPhase3ExtensionP0FixesAndGlassOptics(unittest.TestCase):
    """Phase 3A.1-3A.3: P0 callback fix, WGestures redline, 4-param Win7 glass optics, maximized/drag/bridge."""

    def test_broken_queue_refresh_replaced_with_schedule_refresh(self) -> None:
        ext_js = (EXT_DIR / "extension.js").read_text(encoding="utf-8")
        tb_js = (EXT_MODS / "taskbar.js").read_text(encoding="utf-8")
        self.assertNotIn("_queueRefresh", ext_js)
        self.assertNotIn("_queueRefresh", tb_js)
        self.assertGreaterEqual(ext_js.count("_scheduleRefresh?.()"), 2)
        self.assertIn("setWindowBridge(bridge)", tb_js)
        m = re.search(r"setWindowBridge\s*\(bridge\)\s*\{[^}]+\}", tb_js)
        self.assertIsNotNone(m)
        assert m is not None
        self.assertIn("_scheduleRefresh?.()", m.group(0))

    def test_window_glass_redline_excludes_wgestures_and_potplayer(self) -> None:
        wg_js = (EXT_MODS / "windowGlass.js").read_text(encoding="utf-8")
        m = re.search(r"const\s+REDLINE_EXCLUDE_RE\s*=\s*/([^/]+)/([a-z]*);", wg_js)
        self.assertIsNotNone(m, "REDLINE_EXCLUDE_RE not found in windowGlass.js")
        assert m is not None
        pattern = re.compile(m.group(1), re.IGNORECASE)
        for sample in ("wgestures", "org.wgestures.Preferences", "org.wgestures.Settings", "potplayer", "org.potplayer.linux"):
            self.assertIsNotNone(pattern.search(sample), f"REDLINE_EXCLUDE_RE must exclude {sample}")

    def test_glass_shader_4param_optics_60deg_diagonal_and_u_maximized(self) -> None:
        gs_js = (EXT_MODS / "glassShader.js").read_text(encoding="utf-8")
        stripped = _strip_js_comments(gs_js)

        # Exported 4-parameter physical glass balance helper
        self.assertIn("export function computeWin7GlassBalances(", stripped)
        self.assertIn("uniform float u_blur_bal;", stripped)
        self.assertIn("uniform float u_after_bal;", stripped)
        self.assertIn("uniform float u_color_bal;", stripped)
        # u_maximized on both Shell/Taskbar and Window shaders
        self.assertGreaterEqual(stripped.count("uniform float u_maximized;"), 2)
        self.assertGreaterEqual(stripped.count("setFloatUniform(this, 'u_maximized'"), 2)

        # Calibrated Win7 SP1 backdrop pale frost transmission
        self.assertIn("vec3(0.9347, 0.9268, 0.9151)", stripped)
        self.assertIn("vec3(0.0456, 0.0534, 0.0651)", stripped)

        # Eliminate hardcoded 40% sky-blue contamination & brightSmoke crush
        self.assertNotIn("brightSmoke", stripped)
        self.assertNotIn("vec3(0.34, 0.64, 0.93)", stripped)
        self.assertNotIn("vec3(0.15, 0.28, 0.42)", stripped)
        self.assertNotIn("vec3(0.11, 0.21, 0.34)", stripped)

        # True Win7 60-degree top-left-to-bottom-right (\) diagonal reflection in all 3 glass shader paths
        self.assertGreaterEqual(stripped.count("* 0.866 -"), 3)
        self.assertNotIn("suv.x * 1.875 + suv.y * 2.0666667", stripped)
        self.assertNotIn("(px.x * 0.00095) + (px.y * 0.0040)", stripped)
        self.assertNotIn("(px.x * 0.00105) + (px.y * 0.0042)", stripped)

        # GNOME 47-49 Cogl guard & brightness=1.0 calibration
        self.assertIn("Cogl.ShaderType?.FRAGMENT ?? Clutter.ShaderType?.FRAGMENT_SHADER ?? 1", stripped)
        self.assertIn("brightness = 1.0,", stripped)

    def test_blur_effect_brightness_calibrated_to_1_0(self) -> None:
        files = [
            EXT_MODS / "glassShader.js",
            EXT_MODS / "windowGlass.js",
            EXT_SHARED / "glassFlyoutBase.js",
            EXT_MODS / "taskbar.js",
            EXT_MODS / "startMenu.js",
            EXT_MODS / "aeroPeek.js",
            EXT_MODS / "altTabSwitcher.js",
            EXT_MODS / "actionCenterFlyout.js",
            EXT_MODS / "networkFlyout.js",
            EXT_MODS / "volumeFlyout.js",
            EXT_SHARED / "taskbarClockFlyout.js",
            EXT_SHARED / "taskbarJumpList.js",
        ]
        for path in files:
            text = _strip_js_comments(path.read_text(encoding="utf-8"))
            self.assertIsNone(
                re.search(r"brightness\s*[:=]\s*0\.9\d", text),
                f"{path.name} still dims Shell.BlurEffect brightness below 1.0",
            )

    def test_window_glass_maximized_and_drag_blur_and_dbus_margins(self) -> None:
        wg_js = (EXT_MODS / "windowGlass.js").read_text(encoding="utf-8")
        bridge_js = (EXT_SHARED / "windowBridgeDbus.js").read_text(encoding="utf-8")
        ext_js = (EXT_DIR / "extension.js").read_text(encoding="utf-8")
        tb_js = (EXT_MODS / "taskbar.js").read_text(encoding="utf-8")

        # Strict BOTH-axis maximized classification (snapped windows keep bezels & corners)
        self.assertIn("const maximized = Boolean(win.maximized_horizontally && win.maximized_vertically);", wg_js)
        self.assertNotIn("win.maximized_horizontally || win.maximized_vertically", wg_js)
        self.assertIn("maximized,", wg_js)
        self.assertIn("setMaximizedChangeCallback(", wg_js)
        self.assertIn("setMonitorMaximizedState(", tb_js)
        self.assertIn("setMonitorMaximizedState", ext_js)

        # Keep live Shell.BlurEffect during drag (MOVING), suspend only on resize
        self.assertIn("function isResizeGrabOp(", wg_js)
        self.assertIn("if (!isResizeGrabOp(op))", wg_js)

        # Dynamic SetWindowGlassMargins D-Bus bridge
        self.assertIn('<method name="SetWindowGlassMargins">', bridge_js)
        self.assertIn("_handleSetWindowGlassMargins(", bridge_js)
        self.assertIn("setWindowGlassMargins(", wg_js)
        self.assertIn("setWindowGlassMargins", ext_js)

    def test_cloned_window_glass_backing_across_switchers(self) -> None:
        gs_js = (EXT_MODS / "glassShader.js").read_text(encoding="utf-8")
        self.assertIn("export function createClonedWindowStack(", gs_js)
        self.assertIn("aero7-clone-glass-backing", gs_js)
        for mod_name in ("flip3d.js", "altTabSwitcher.js", "aeroPeek.js"):
            src = (EXT_MODS / mod_name).read_text(encoding="utf-8")
            self.assertIn("createClonedWindowStack(", src, f"{mod_name} must mount glass backing behind Clutter.Clone")


class TestPhase3ExtensionTrayTopAnchorAndParity(unittest.TestCase):
    """Phase 3A.4-3A.5: Dynamic multi-state BYOA tray sprites, top-taskbar anchoring, Win7 state-machine parity."""

    def test_dynamic_multistate_byoa_tray_sprites_unlocked(self) -> None:
        tb_js = (EXT_MODS / "taskbar.js").read_text(encoding="utf-8")
        power_js = (EXT_SHARED / "trayPowerIme.js").read_text(encoding="utf-8")

        # Static lockouts removed
        self.assertNotIn("!this._assets.trayVolume", tb_js)
        self.assertNotIn("!this._assets.trayNetwork", tb_js)

        # Multi-state sprite probes present
        for fname in (
            "tray-vol-muted.png",
            "tray-vol-0.png",
            "tray-vol-3.png",
            "tray-net-wired.png",
            "tray-net-wifi-0.png",
            "tray-net-wifi-4.png",
            "tray-net-offline.png",
            "tray-net-warn.png",
            "tray-bat-${idxStr}.png",
            "tray-ac-ok.png",
            "tray-ac-err.png",
            "tray-ac-warn.png",
            "tray-ac-snooze.png",
        ):
            self.assertIn(fname, tb_js, f"taskbar.js missing multi-state BYOA probe for {fname}")

        self.assertIn("export function computeBatterySpriteFrameIndex(", power_js)
        self.assertIn("computeBatterySpriteFrameIndex", tb_js)

    def test_top_taskbar_anchoring_flyouts_startmenu_and_static_blur(self) -> None:
        flyout_js = (EXT_SHARED / "glassFlyoutBase.js").read_text(encoding="utf-8")
        sm_js = (EXT_MODS / "startMenu.js").read_text(encoding="utf-8")
        tb_js = (EXT_MODS / "taskbar.js").read_text(encoding="utf-8")

        self.assertIn("getTaskbarPosition", flyout_js)
        self.assertIn("taskbar-position", flyout_js)
        self.assertIn("isTop ? monitor.y + barH : monitor.y", flyout_js)
        self.assertIn("mon.y + barH + bottomGap", flyout_js)

        self.assertIn("taskbar-position", sm_js)
        self.assertIn("monitor.y + barH", sm_js)

        m_wall = re.search(r"_resolveWallpaperSpecForMonitor\s*\([^)]*\)\s*\{[\s\S]*?const barRelY[^;]+;", tb_js)
        self.assertIsNotNone(m_wall)
        assert m_wall is not None
        self.assertIn("this._getTaskbarPosition() === 'top'", m_wall.group(0))
        self.assertIn("isTop ? 0 :", m_wall.group(0))

    def test_aero_peek_target_switch_dynamic_cap_hover_close_and_taskbar_timing(self) -> None:
        peek_js = (EXT_MODS / "aeroPeek.js").read_text(encoding="utf-8")
        tb_js = (EXT_MODS / "taskbar.js").read_text(encoding="utf-8")

        # In-place target diff (no synchronous endAeroPeek(true) inside startAeroPeek)
        m_start = re.search(r"startAeroPeek\s*\([^)]*\)\s*\{[\s\S]*?^\s{4}endAeroPeek\(", peek_js, flags=re.MULTILINE)
        self.assertIsNotNone(m_start)
        assert m_start is not None
        self.assertNotIn("this.endAeroPeek(true)", m_start.group(0))
        self.assertIn("_restoreHiddenActorForPeek(", m_start.group(0))
        self.assertIn("_hideWindowActorForPeek(", m_start.group(0))

        # Dynamic max thumbnail cards from monitor width
        self.assertIn("Math.max(6, Math.floor((w - 120) / 218))", peek_js)
        self.assertIn("get isPopupVisible()", peek_js)
        # Hover-reveal close button
        self.assertIn("closeBtn.opacity = 0;", peek_js)
        self.assertIn("card.connect('notify::hover', syncCloseVisibility)", peek_js)

        # Taskbar 380ms initial hover delay (0ms on group switch) + multi-window click toggle / Ctrl+Click cycle
        self.assertIn("WIN7_TASKBAR_HOVER_DELAY_MS = 380", tb_js)
        self.assertIn("this._peekManager.isPopupVisible", tb_js)
        self.assertIn("Clutter.ModifierType.CONTROL_MASK", tb_js)
        self.assertIn("this._cancelPeekHoverTimer()", tb_js)

    def test_desktop_icons_flip3d_alttab_effects_and_mpris_tooltip(self) -> None:
        desk_js = (EXT_MODS / "desktopIcons.js").read_text(encoding="utf-8")
        flip_js = (EXT_MODS / "flip3d.js").read_text(encoding="utf-8")
        alttab_js = (EXT_MODS / "altTabSwitcher.js").read_text(encoding="utf-8")
        fx_js = (EXT_MODS / "aeroEffects.js").read_text(encoding="utf-8")
        mpris_js = (EXT_SHARED / "mprisThumbnailBar.js").read_text(encoding="utf-8")

        # Desktop icons: shortcut-arrow.png Gio.FileIcon + fallback + keyboard arrows
        self.assertIn("shortcut-arrow.png", desk_js)
        self.assertIn("Gio.FileIcon.new(", desk_js)
        self.assertIn("text: '↗'", desk_js)
        for key_name in ("KEY_Up", "KEY_Down", "KEY_Left", "KEY_Right"):
            self.assertIn(f"Clutter.{key_name}", desk_js)

        # Flip 3D: no dark 0.30 backdrop scrim & no fabricated per-card header
        self.assertNotIn("rgba(6, 18, 34, 0.30)", flip_js)
        self.assertNotIn("aero7-flip3d-card-header", flip_js)

        # Alt+Tab: no extra per-card header strip, preserves single header & bottom-right badge
        self.assertNotIn("aero7-alttab-card-header", alttab_js)
        self.assertIn("aero7-alttab-active-title", alttab_js)
        self.assertIn("aero7-alttab-thumb-badge", alttab_js)

        # Aero Effects: 3D X-axis perspective tilt & horizontal dominance guard on Aero Shake
        self.assertIn("rotation_angle_x", fx_js)
        self.assertIn("new Graphene.Point({ x: 0.5, y: 1.0 })", fx_js)
        self.assertIn("Math.abs(dx) > 2 * Math.abs(dy)", fx_js)

        # MPRIS tooltip: Win7 Aero gradient instead of WinXP #ffffe1
        self.assertNotIn("#ffffe1", mpris_js.lower())
        self.assertIn("#e4e5f0", mpris_js.lower())
        self.assertIn("font-size: 9pt;", mpris_js)


class TestPhase3LogonUiAndGdmParity(unittest.TestCase):
    """Phase 3B: LogonUI 9-slice btn-blue sprites, network status button, floating Caps Lock, zero cover/contain."""

    def test_btn_blue_sprites_registered_and_5lang_network_i18n_complete(self) -> None:
        const_js = (LOGON_DIR / "logonConstants.js").read_text(encoding="utf-8")
        for state in ("normal", "hover", "pressed", "focus", "disabled"):
            self.assertIn(f"btn-blue-{state}.png", const_js)

        for key in ("networkTitle", "networkConnectedWired", "networkConnectedWifi", "networkOffline", "networkGdmNotice"):
            self.assertEqual(
                const_js.count(f"{key}:"),
                5,
                f"LOGON_STRINGS key '{key}' must exist in all 5 languages",
            )

    def test_ime_session_and_network_buttons_use_9slice_and_network_button_mounted(self) -> None:
        chrome_js = (LOGON_DIR / "logonChrome.js").read_text(encoding="utf-8")
        self.assertIn("LOGON_SPRITE_IDS.btnBlueNormal", chrome_js)
        self.assertIn("LOGON_SPRITE_IDS.btnGlassNormal", chrome_js)
        self.assertIn("aero7-lock-net-btn", chrome_js)
        self.assertIn("probeLogonNetworkStatus(", chrome_js)
        self.assertIn("toggleNetworkStatusPopup(", chrome_js)
        self.assertIn("gi://NM", chrome_js)
        self.assertIn("org.freedesktop.NetworkManager", chrome_js)
        # Network button mounted in rightZone before powerSplitWrap
        net_pos = chrome_js.find("rightZone.add_child(netBtn)")
        pwr_pos = chrome_js.find("rightZone.add_child(powerSplitWrap)")
        self.assertGreater(net_pos, 0)
        self.assertGreater(pwr_pos, net_pos, "Network button must sit left of crimson Power split button")

    def test_capslock_balloon_floats_without_shifting_switch_user(self) -> None:
        auth_js = (LOGON_DIR / "logonAuthPrompt.js").read_text(encoding="utf-8")
        self.assertIn("aero7-logon-capslock-overlay", auth_js)
        self.assertIn("positionFloatingCapsLockBalloon(", auth_js)
        m_sync = re.search(r"export function syncCapsLockBalloon[\s\S]*?^\}", auth_js, flags=re.MULTILINE)
        self.assertIsNotNone(m_sync)
        assert m_sync is not None
        self.assertNotIn("switchGapCapsTop", m_sync.group(0))
        self.assertNotIn("_switchUserRow.set_style", m_sync.group(0))

    def test_zero_st_css_background_size_cover_or_contain_in_logon_and_gdm(self) -> None:
        targets = [*sorted(LOGON_DIR.glob("*.js")), GDM_TMPL]
        for path in targets:
            text = path.read_text(encoding="utf-8")
            if path.suffix == ".js":
                text = _strip_js_comments(text)
            else:
                text = re.sub(r"/\*.*?\*/", "", text, flags=re.DOTALL)
            self.assertIsNone(
                re.search(r"background-size\s*:\s*(?:cover|contain)\b", text, flags=re.IGNORECASE),
                f"{path.relative_to(REPO_ROOT).as_posix()} still contains unsupported St CSS background-size: cover/contain",
            )
            self.assertIsNone(
                re.search(r"background-position\s*:", text, flags=re.IGNORECASE),
                f"{path.relative_to(REPO_ROOT).as_posix()} still contains unsupported St CSS background-position",
            )


class TestPhase3Gtk4AndGtk3ThemeParity(unittest.TestCase):
    """Phase 3C: Asymmetric UxTheme transitions, maximized dark-glass, tiled bevels, WGestures guard, radio & tooltip."""

    @classmethod
    def setUpClass(cls) -> None:
        cls.tokens = json.loads(TOKENS_PATH.read_text(encoding="utf-8"))
        cls.build_mod = _load_build_mod()
        cls.gtk4_css = cls.build_mod.render_template(
            GTK4_TMPL.read_text(encoding="utf-8"), cls.tokens, str(GTK4_TMPL)
        )
        cls.gtk3_css = cls.build_mod.render_template(
            GTK3_TMPL.read_text(encoding="utf-8"), cls.tokens, str(GTK3_TMPL)
        )

    def test_asymmetric_uxtheme_transitions_in_gtk4_and_gtk3(self) -> None:
        for label, css in (("gtk-4.0", self.gtk4_css), ("gtk-3.0", self.gtk3_css)):
            self.assertIn("transition: all 1000ms ease-out;", css, f"{label} missing 1000ms base fade-out")
            self.assertIn("transition: all 225ms ease-out;", css, f"{label} missing 225ms hover fade-in")
            self.assertIn("transition: all 150ms ease-out;", css, f"{label} missing 150ms active press")
            self.assertIn(
                "transition: border-color 635ms ease-out, box-shadow 635ms ease-out;",
                css,
                f"{label} missing 635ms Entry base fade-out",
            )
            self.assertIn(
                "transition: border-color 225ms ease-out, box-shadow 225ms ease-out;",
                css,
                f"{label} missing 225ms Entry hover/focus fade-in",
            )

    def test_maximized_dark_glass_and_tiled_bevel_distinction(self) -> None:
        for label, css in (("gtk-4.0", self.gtk4_css), ("gtk-3.0", self.gtk3_css)):
            self.assertRegex(
                css,
                r"\.maximized[^\n{]*headerbar",
                f"{label} missing .maximized headerbar dark-glass transition rule",
            )
            self.assertIn(".tiled:not(.maximized):not(.fullscreen)", css, f"{label} must distinguish .tiled from .maximized")

        # GTK4 edge-specific tiled rules preserve interior bevels
        for edge in ("tiled-left", "tiled-right", "tiled-top", "tiled-bottom"):
            self.assertIn(f"window.csd.{edge}", self.gtk4_css)

    def test_gtk4_wgestures_guard_dropdown_arrow_pulse_tooltip_and_radio(self) -> None:
        # Every window.csd:not(.desktop-window) rule in GTK4 guards WGestures classes
        unguarded = re.findall(
            r"window\.csd:not\(\.desktop-window\)(?!:not\(\.wg-window\))",
            self.gtk4_css,
        )
        self.assertEqual(unguarded, [], f"Unguarded window.csd selectors found: {unguarded}")
        for wg_cls in (".wg-window", ".wg-dialog", ".wg-search-window", ".wg-quickstart-window"):
            self.assertIn(f":not({wg_cls})", self.gtk4_css)

        # Hide dropdown > popover > arrow (GTK4 valid zero-size, no unsupported display:none)
        m_arrow = re.search(r"dropdown\s*>\s*popover\s*>\s*arrow[^{]*\{([^}]+)\}", self.gtk4_css)
        self.assertIsNotNone(m_arrow)
        assert m_arrow is not None
        self.assertIn("min-width: 0;", m_arrow.group(1))
        self.assertIn("min-height: 0;", m_arrow.group(1))
        self.assertIn("border: none;", m_arrow.group(1))

        # Indeterminate progressbar pulse styling in both GTK4 and GTK3
        self.assertIn("progressbar > trough > progress.pulse", self.gtk4_css)
        self.assertIn("progressbar > trough > progress.pulse", self.gtk3_css)

        # Tooltips strictly use pure 9pt ({{fonts.ui_size}}) with zero 8.5pt
        for label, raw_tmpl, compiled in (
            ("gtk-4.0", GTK4_TMPL.read_text(encoding="utf-8"), self.gtk4_css),
            ("gtk-3.0", GTK3_TMPL.read_text(encoding="utf-8"), self.gtk3_css),
        ):
            self.assertNotIn("font-size: 8.5pt;", raw_tmpl, f"{label} still has hardcoded 8.5pt tooltip")
            m_tip = re.search(r"tooltip,\s*tooltip\.background\s*\{([^}]+)\}", compiled)
            self.assertIsNotNone(m_tip)
            assert m_tip is not None
            self.assertIn("font-size: 9pt;", m_tip.group(1))

        # GTK4 radio buttons suppress default GTK symbolic circle
        m_radio = re.search(r"checkbutton\s*>\s*radio\s*\{([^}]+)\}", self.gtk4_css)
        self.assertIsNotNone(m_radio)
        assert m_radio is not None
        self.assertIn("-gtk-icon-source: none;", m_radio.group(1))

    def test_all_modified_phase3_files_use_pure_unix_lf(self) -> None:
        paths = [
            EXT_DIR / "extension.js",
            EXT_MODS / "glassShader.js",
            EXT_MODS / "windowGlass.js",
            EXT_MODS / "flip3d.js",
            EXT_MODS / "altTabSwitcher.js",
            EXT_MODS / "aeroPeek.js",
            EXT_MODS / "aeroEffects.js",
            EXT_MODS / "desktopIcons.js",
            EXT_MODS / "taskbar.js",
            EXT_MODS / "startMenu.js",
            EXT_SHARED / "windowBridgeDbus.js",
            EXT_SHARED / "glassFlyoutBase.js",
            EXT_SHARED / "mprisThumbnailBar.js",
            EXT_SHARED / "trayPowerIme.js",
            LOGON_DIR / "logonConstants.js",
            LOGON_DIR / "logonCore.js",
            LOGON_DIR / "logonChrome.js",
            LOGON_DIR / "logonAuthPrompt.js",
            LOGON_DIR / "logonSprites.js",
            GDM_TMPL,
            GTK4_TMPL,
            GTK3_TMPL,
        ]
        for p in paths:
            self.assertNotIn(b"\r\n", p.read_bytes(), f"{p.relative_to(REPO_ROOT).as_posix()} must use Unix LF")


if __name__ == "__main__":
    unittest.main()
