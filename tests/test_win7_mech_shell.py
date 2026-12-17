#!/usr/bin/env python3
"""
Regression tests for all 9 verified Windows 7 deep mechanism alignments in
the GNOME Shell 47-49 extension (`src/extension/`).

Pure Python standard library `unittest` (plus `js_outline.py --check` syntax verification).
"""

from __future__ import annotations

import re
import subprocess
import sys
import unittest
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]
EXT_DIR = REPO_ROOT / "src" / "extension"
EXT_MODS = EXT_DIR / "modules"
EXT_SHARED = EXT_MODS / "shared"
JS_OUTLINE = REPO_ROOT / ".agents" / "skills" / "aero7-shell-extension" / "scripts" / "js_outline.py"

LANGS = ("en", "zh-CN", "zh-TW", "ja", "ko")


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


class TestWin7DeepShellMechanisms(unittest.TestCase):
    """Verify all 9 Win7 uDWM / explorer.exe mechanism alignments in src/extension/."""

    def test_00_js_outline_syntax_and_pure_unix_lf(self) -> None:
        proc = subprocess.run(
            [sys.executable, str(JS_OUTLINE), "--check"],
            cwd=str(REPO_ROOT),
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
        )
        self.assertEqual(
            proc.returncode,
            0,
            f"js_outline.py --check failed:\n{proc.stdout}\n{proc.stderr}",
        )

        touched = [
            EXT_DIR / "extension.js",
            EXT_DIR / "stylesheet.css",
            EXT_MODS / "glassShader.js",
            EXT_MODS / "windowGlass.js",
            EXT_MODS / "aeroEffects.js",
            EXT_MODS / "aeroPeek.js",
            EXT_MODS / "taskbar.js",
            EXT_MODS / "startMenu.js",
            EXT_MODS / "desktopIcons.js",
            EXT_MODS / "altTabSwitcher.js",
            EXT_MODS / "win7Shortcuts.js",
            EXT_MODS / "i18n.js",
            EXT_SHARED / "taskbarJumpList.js",
            EXT_SHARED / "windowBridgeDbus.js",
        ]
        for path in touched:
            raw = path.read_bytes()
            self.assertNotIn(b"\r\n", raw, f"{path.relative_to(REPO_ROOT).as_posix()} must use pure Unix LF")

    def test_01_decoupled_afterglow_and_tinted_backdrop_glass(self) -> None:
        src = _strip_js_comments((EXT_MODS / "glassShader.js").read_text(encoding="utf-8"))

        # Exported independent Afterglow color derivation & decoupled balance output
        self.assertIn("export function computeWin7AfterglowColor(", src)
        self.assertIn("afterglowHex = null", src)
        self.assertIn("return { chroma, afterglow, blurBal, afterBal, colorBal };", src)

        # Independent u_after_r/g/b uniforms declared and uploaded in BOTH Shell & Window shaders
        for uni in ("u_after_r", "u_after_g", "u_after_b"):
            self.assertGreaterEqual(src.count(f"uniform float {uni};"), 2, f"Missing {uni} uniform in both shaders")
            self.assertGreaterEqual(
                src.count(f"setFloatUniform(this, '{uni}'"),
                2,
                f"Missing {uni} upload in both ShaderEffect classes",
            )
        self.assertGreaterEqual(src.count("vec3 afterglow = vec3(u_after_r, u_after_g, u_after_b);"), 2)
        self.assertIn("(luma * afterglow) * u_after_bal", src)

        # Inactive backdrop glass blends calibrated pale frost with ~0.35x attenuated user chroma + afterglow
        self.assertIn("float backdropAtten = 0.35;", src)
        self.assertIn("(luma * afterglow) * (u_after_bal * backdropAtten)", src)
        self.assertIn("chroma * (u_color_bal * backdropAtten)", src)
        self.assertNotIn(
            "vec3 rgbBackdrop = blurredBg * vec3(0.9347, 0.9268, 0.9151) + vec3(0.0456, 0.0534, 0.0651);",
            src,
        )

    def test_02_window_glass_resize_blur_3d_rotation_close_and_extended_margins(self) -> None:
        src = _strip_js_comments((EXT_MODS / "windowGlass.js").read_text(encoding="utf-8"))

        # Keep blur live during interactive resize with lightweight frame-throttling
        self.assertIn("RESIZE_SYNC_THROTTLE_MS", src)
        self.assertNotIn("const hasBlur = wantBlur && !isGrabbed;", src)
        self.assertIn("const hasBlur = wantBlur;", src)
        self.assertIn("_clearResizeThrottle(", src)

        # Mirror 3D X-axis rotation onto glass container
        self.assertIn("'notify::rotation-angle-x'", src)
        self.assertIn("container.rotation_angle_x = rotX;", src)

        # Align closing glass transform strictly with aeroEffects.js
        m_untrack = re.search(r"_untrackActor\s*\([^)]*\)\s*\{[\s\S]*?^\s{4}_clearAllEntries\(", src, flags=re.MULTILINE)
        self.assertIsNotNone(m_untrack)
        assert m_untrack is not None
        untrack_body = m_untrack.group(0)
        self.assertIn("new Graphene.Point({ x: 0.5, y: pvY })", untrack_body)
        self.assertIn("scale_x: 0.93", untrack_body)
        self.assertIn("scale_y: 0.93", untrack_body)
        self.assertIn("rotation_angle_x: -7.5", untrack_body)

        # Extended customMargins routed through blurred/shaded actors instead of flat CSS strips
        self.assertIn("_syncExtendedStripGlass(", src)
        self.assertIn("aero7-win-ext-blur-", src)
        self.assertIn("aero7-win-ext-shader-", src)
        self.assertIn("extBottom", src)

    def test_03_interruptible_generation_token_window_animations(self) -> None:
        src = _strip_js_comments((EXT_MODS / "aeroEffects.js").read_text(encoding="utf-8"))

        self.assertIn("this._animState = new Map();", src)
        self.assertIn("_beginActorAnimation(actor)", src)
        self.assertIn("_finishActorAnimation(actor, myGen", src)
        self.assertIn("origPivot: this._readActorPivot(actor)", src)
        self.assertIn("existing.gen += 1;", src)
        self.assertIn("actor.remove_all_transitions?.();", src)
        self.assertIn("if (!entry || entry.gen !== myGen)", src)
        # All 5 lifecycle signals invoke generation-token animation guards
        self.assertGreaterEqual(src.count("this._beginActorAnimation(actor)"), 5)
        self.assertGreaterEqual(src.count("this._finishActorAnimation(actor, myGen"), 5)
        # Smooth interpolation when interrupting an in-flight transition (no hard-snap)
        self.assertGreaterEqual(src.count("if (!wasInFlight)"), 2)

    def test_04_aero_peek_zorder_leave_cleanup_dwell_and_sysmenu(self) -> None:
        peek_src = _strip_js_comments((EXT_MODS / "aeroPeek.js").read_text(encoding="utf-8"))

        # Live target window clone (+ glass backing) inserted strictly ABOVE _wireframeLayer
        self.assertIn("_showTargetWindowPeekOverlay(", peek_src)
        self.assertIn("_destroyTargetWindowPeekOverlay(", peek_src)
        self.assertIn("Main.uiGroup.insert_child_above(overlay, this._wireframeLayer)", peek_src)
        self.assertIn("aero7-win-glass-backdrop", peek_src)

        # Calibrated 480ms hover dwell + 180ms card-leave grace cancel calling endAeroPeek()
        self.assertIn("WIN7_PEEK_DWELL_MS = 480", peek_src)
        self.assertIn("WIN7_PEEK_LEAVE_GRACE_MS = 180", peek_src)
        self.assertIn("_schedulePeekLeaveEnd()", peek_src)
        self.assertIn("if (!this._hoveredPeekCard && !this._desktopPeekActive)", peek_src)
        self.assertIn("this.endAeroPeek();", peek_src)

        # Right-click on Peek card & list row opens shared Win32 Window System Menu
        self.assertGreaterEqual(peek_src.count("openWindowSystemMenu(win,"), 4)
        self.assertIn("Clutter.BUTTON_SECONDARY", peek_src)

    def test_05_taskbar_shift_actions_autohide_urgency_flash_and_show_desktop(self) -> None:
        tb_src = _strip_js_comments((EXT_MODS / "taskbar.js").read_text(encoding="utf-8"))
        jl_src = _strip_js_comments((EXT_SHARED / "taskbarJumpList.js").read_text(encoding="utf-8"))

        # Shared Win32 Window System Menu exported from taskbarJumpList.js with all 6 actions
        self.assertIn("export function openWindowSystemMenu(", jl_src)
        for key in ("sysmenu.restore", "sysmenu.move", "sysmenu.size", "sysmenu.minimize", "sysmenu.maximize", "sysmenu.close"):
            self.assertIn(key, jl_src)

        # Taskbar Shift+Click (new instance) & Shift+Right-Click (Win32 System Menu)
        self.assertIn("Clutter.ModifierType.SHIFT_MASK", tb_src)
        self.assertIn("openWindowSystemMenu(targetWin,", tb_src)
        self.assertIn("app.open_new_window(-1)", tb_src)

        # Auto-hide struts toggle & pin-open on urgency / flyout / Peek / Jump List / Start Menu
        self.assertIn("affectsStruts: !autoHide", tb_src)
        self.assertIn("_applyBarChromeStruts(", tb_src)
        self.assertIn("_shouldPinAutoHiddenBar()", tb_src)
        self.assertIn("this._hasUrgentWindow()", tb_src)
        self.assertIn("window-demands-attention", tb_src)
        self.assertIn("window-marked-urgent", tb_src)

        # Smooth Win7 FlashWindowEx timed amber flash pulse cadence
        self.assertIn("WIN7_FLASH_PULSE_CYCLES", tb_src)
        self.assertIn("Math.cos(phase)", tb_src)
        self.assertIn("syncUrgentFlashPulse", tb_src)

        # Calibrated 500ms Show Desktop hover Peek dwell
        self.assertIn("WIN7_SHOW_DESKTOP_PEEK_DELAY_MS = 500", tb_src)
        self.assertGreaterEqual(tb_src.count("WIN7_SHOW_DESKTOP_PEEK_DELAY_MS"), 3)

    def test_06_start_menu_inline_jumplist_and_5region_focus_machine(self) -> None:
        sm_src = _strip_js_comments((EXT_MODS / "startMenu.js").read_text(encoding="utf-8"))

        # Inline right-pane Jump List with chevron, 380ms hover dwell, and Pinned/Recent/Tasks
        self.assertIn("WIN7_START_JUMPLIST_HOVER_MS = 380", sm_src)
        self.assertIn("getAppJumpListData(", sm_src)
        self.assertIn("aero7-start-jl-chevron", sm_src)
        self.assertIn("text: '▸'", sm_src)
        self.assertIn("_openInlineJumpList(", sm_src)
        self.assertIn("_closeInlineJumpList(", sm_src)
        for sec_key in ("jumplist.pinned", "jumplist.recent", "jumplist.tasks"):
            self.assertIn(sec_key, sm_src)

        # Explicit 5-region keyboard focus-region state machine across all 7 named states
        self.assertIn("_setFocusRegion(", sm_src)
        self.assertIn("_cycleFocusRegion(", sm_src)
        self.assertIn("_handleStartMenuKeyNavigation(", sm_src)
        for region in ("'search'", "'left'", "'allprog'", "'right'", "'power'", "'powerArrow'", "'jumplist'"):
            self.assertIn(region, sm_src, f"Start Menu focus machine missing region {region}")
        for sym in ("KEY_Tab", "KEY_ISO_Left_Tab", "KEY_Left", "KEY_Right", "KEY_Up", "KEY_Down", "KEY_Return", "KEY_Escape"):
            self.assertIn(f"Clutter.{sym}", sm_src)

    def test_07_desktop_icons_defview_parity(self) -> None:
        di_src = _strip_js_comments((EXT_MODS / "desktopIcons.js").read_text(encoding="utf-8"))

        # Shift+Click anchor-based range selection
        self.assertIn("_selectionAnchorId", di_src)
        self.assertIn("_selectRangeTo(", di_src)
        self.assertIn("Clutter.ModifierType.SHIFT_MASK", di_src)

        # 900ms incremental type-ahead prefix jump
        self.assertIn("TYPEAHEAD_RESET_MS = 900", di_src)
        self.assertIn("_handleTypeAheadKey(", di_src)

        # Ctrl+X/C/V, Shift+Delete confirmation, Alt+Enter Properties, Cut dim class, dual-MIME clipboard
        self.assertIn("aero7-desktop-tile-cut", di_src)
        self.assertIn("tileObj.actor.opacity = 128;", di_src)
        self.assertIn("x-special/gnome-copied-files", di_src)
        self.assertIn("text/uri-list", di_src)
        self.assertIn("_cutSelectedFiles(", di_src)
        self.assertIn("_copySelectedFiles(", di_src)
        self.assertIn("_confirmPermanentDeleteSelected(", di_src)
        self.assertIn("_openPropertiesForSelected(", di_src)
        self.assertIn("'--properties'", di_src)

        # Context menu entries for Cut, Copy, Properties
        m_ctx = re.search(r"_openIconContextMenu\s*\([^)]*\)\s*\{[\s\S]*?^\s{4}_closeRenameDialog\(", di_src, flags=re.MULTILINE)
        self.assertIsNotNone(m_ctx)
        assert m_ctx is not None
        ctx_body = m_ctx.group(0)
        for k in ("desktop.cut", "desktop.copy", "desktop.properties"):
            self.assertIn(k, ctx_body)

        # Ctrl+Scroll cycles icon size (small <-> medium <-> large)
        self.assertIn("scroll-event", di_src)
        self.assertIn("_onDesktopScroll(", di_src)
        self.assertIn("ICON_SIZE_CYCLE = ['small', 'medium', 'large']", di_src)

    def test_08_alttab_clutter17_sticky_and_wint_keyboard_navigation(self) -> None:
        at_src = _strip_js_comments((EXT_MODS / "altTabSwitcher.js").read_text(encoding="utf-8"))
        tb_src = _strip_js_comments((EXT_MODS / "taskbar.js").read_text(encoding="utf-8"))
        sc_src = _strip_js_comments((EXT_MODS / "win7Shortcuts.js").read_text(encoding="utf-8"))

        # Clutter-17 event actor guard in Alt+Tab overlay click handler
        self.assertIn("global.stage.get_event_actor?.(event) ?? event.get_source?.()", at_src)
        self.assertNotIn("const src = event.get_source();", at_src)

        # Ctrl+Alt+Tab sticky mode (stays open across modifier release)
        self.assertIn("STICKY_SWITCHER_ACTIONS", at_src)
        self.assertIn("'switch-panels'", at_src)
        self.assertIn("this._stickyMode", at_src)
        self.assertIn("if (!this._isOpen || this._stickyMode || !this._modifierMask)", at_src)
        self.assertIn("openSticky(", at_src)

        # Win+T keyboard navigation across taskbar tiles & Aero Peek thumbnails
        self.assertIn("_ensureWinTKeyNav()", tb_src)
        self.assertIn("_focusWinTSlot(", tb_src)
        self.assertIn("_stopWinTKeyNav(", tb_src)
        for sym in ("KEY_Left", "KEY_Right", "KEY_Up", "KEY_Down", "KEY_Return", "KEY_Escape"):
            self.assertIn(f"Clutter.{sym}", tb_src)
        self.assertIn("cycleTaskbarPreview?.(backward)", sc_src)

    def test_09_dbus_list_window_rects(self) -> None:
        br_src = _strip_js_comments((EXT_SHARED / "windowBridgeDbus.js").read_text(encoding="utf-8"))

        self.assertIn('<method name="ListWindowRects">', br_src)
        self.assertIn('<arg type="s" direction="out" name="windowsJson"/>', br_src)
        self.assertIn("ListWindowRects: () =>", br_src)
        self.assertIn("_handleListWindowRects()", br_src)
        for field in ("id:", "title:", "app_id:", "x:", "y:", "w:", "h:", "focused:", "minimized: false"):
            self.assertIn(field, br_src)

    def test_10_five_language_i18n_parity_and_css_locks(self) -> None:
        i18n_src = (EXT_MODS / "i18n.js").read_text(encoding="utf-8")
        new_keys = (
            "desktop.cut",
            "desktop.copy",
            "desktop.permDeleteTitle",
            "desktop.permDeleteConfirm",
            "desktop.permDeleteMultiConfirm",
            "desktop.permDeleteBtn",
            "sysmenu.restore",
            "sysmenu.move",
            "sysmenu.size",
            "sysmenu.minimize",
            "sysmenu.maximize",
            "sysmenu.close",
        )
        for key in new_keys:
            self.assertEqual(
                i18n_src.count(f"'{key}':"),
                len(LANGS),
                f"i18n.js key '{key}' must exist in all 5 languages",
            )
        self.assertEqual(len(re.findall(r"'desktop\.permDeleteConfirm':[^\n]+\{name\}", i18n_src)), 5)
        self.assertEqual(len(re.findall(r"'desktop\.permDeleteMultiConfirm':[^\n]+\{count\}", i18n_src)), 5)

        css = (EXT_DIR / "stylesheet.css").read_text(encoding="utf-8")
        self.assertIn(".aero7-desktop-tile-cut", css)
        self.assertIn(".aero7-start-inline-jumplist", css)
        self.assertIn(".aero7-start-kbd-focus", css)
        self.assertIn(".aero7-sysmenu-card", css)


if __name__ == "__main__":
    unittest.main()
