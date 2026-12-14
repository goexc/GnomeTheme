#!/usr/bin/env python3
"""
Regression tests for Explorer & Aero7 mouse window-close reliability:
  1. Aero Peek thumbnail close button (`src/extension/modules/aeroPeek.js`):
     card's `button-press-event` MUST ignore presses targeting `closeBtn` (or its
     children) so GNOME Shell 49 / Clutter 17 `St.Button` ClickGesture completes
     and closes the window instead of destroying the popup on press.
  2. Taskbar button `leave-event` (`src/extension/modules/taskbar.js`):
     MUST guard `tileCanvas` against already-disposed actors during task refreshes
     before calling `this._peekManager.notifyTriggerLeave()`.
  3. GTK4 titlebar chrome (`aero7_explorer.py`, `aero7_window.py`,
     `aero7_control_panel.py`, `aero7_taskmgr.py`):
     `aero7-caption-wrap` MUST be attached to the outer `Gtk.Overlay` (sibling of
     `Gtk.WindowHandle`), never nested inside `Gtk.WindowHandle`, so slight mouse
     drift (>= 8px drag threshold) inside the 56x25px Close button cannot be
     hijacked into a cancelled window drag.
  4. Maximized Fitts's Law corner hit-box (`explorer.css`, `aero7_chrome.css`,
     `controlpanel.css`, `taskmgr.css`):
     `.maximized .aero7-caption-wrap` MUST clear right margin (`margin: 0`) and
     remove right border on `button.close` so clicking `(width-1, 0)` hits Close.
"""

from __future__ import annotations

import ast
import re
import unittest
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]
SRC_DIR = REPO_ROOT / "src"


class TestMouseWindowCloseRegressions(unittest.TestCase):
    def test_aeropeek_card_press_skips_close_button_source(self) -> None:
        src = (SRC_DIR / "extension" / "modules" / "aeroPeek.js").read_text(encoding="utf-8")
        # GNOME Shell 49+ (Clutter 17): card MUST use Clutter.ClickGesture (not raw button-press-event
        # with deprecated event.get_source() which returns null in Clutter 17) so child St.Button's
        # ClickGesture takes precedence and fires 'clicked' -> win.delete(...).
        self.assertIn("typeof Clutter.ClickGesture === 'function'", src)
        self.assertIn("new Clutter.ClickGesture({", src)
        self.assertIn("required_button: Clutter.BUTTON_PRIMARY", src)
        self.assertIn("required_button: Clutter.BUTTON_MIDDLE", src)
        self.assertIn("card.add_action(leftClick)", src)
        self.assertIn("card.add_action(midClick)", src)
        # GNOME 47-48 fallback must still guard closeBtn via get_event_actor / hover before activating
        m = re.search(
            r"card\.connect\('button-press-event',\s*\(_actor,\s*event\)\s*=>\s*\{(.*?)\n\s*\}\);",
            src,
            re.S,
        )
        self.assertIsNotNone(m, "GNOME 47-48 fallback card button-press-event handler not found in aeroPeek.js")
        body = m.group(1)
        self.assertIn("get_event_actor", body)
        self.assertIn("closeBtn.hover", body)
        self.assertIn("closeBtn.contains(src)", body)
        src_pos = body.find("closeBtn.contains(src)")
        activate_pos = body.find("Main.activateWindow")
        self.assertGreater(activate_pos, src_pos, "closeBtn source guard must run before activateWindow/hide")

    def test_aeropeek_close_button_uses_centered_win7_cairo_and_aligned_header(self) -> None:
        js = (SRC_DIR / "extension" / "modules" / "aeroPeek.js").read_text(encoding="utf-8")
        css = (SRC_DIR / "extension" / "stylesheet.css").read_text(encoding="utf-8")

        # Must use Cairo drawPeekCloseButton on St.DrawingArea instead of font-drifting label: '×'
        self.assertIn("export function drawPeekCloseButton(", js)
        self.assertNotIn("label: '×'", js)
        self.assertIn("child: closeCanvas", js)
        self.assertIn("width: thumbMaxW", js)
        self.assertIn("icon.y_align = Clutter.ActorAlign.CENTER", js)
        self.assertIn("x_align: Clutter.ActorAlign.END", js)
        # Authentic Win7 IMAGE_936 split-horizon + golden hover bottom glow stops
        self.assertIn("210 / 255,  35 / 255,   2 / 255", js)
        self.assertIn("250 / 255, 238 / 255, 107 / 255", js)
        # Symmetrical 12-vertex '×' centered on (w * 0.5, h * 0.5)
        self.assertIn("const cx = w * 0.5;", js)
        self.assertIn("const cy = h * 0.5", js)

        # CSS: no stale hardcoded max-width on header; close button has zero padding/border bloat
        hdr_m = re.search(r"\.aero7-peek-card-header\s*\{([^}]*)\}", css)
        self.assertIsNotNone(hdr_m)
        self.assertNotIn("max-width", hdr_m.group(1))
        btn_m = re.search(r"\.aero7-peek-close-btn\s*\{([^}]*)\}", css)
        self.assertIsNotNone(btn_m)
        self.assertIn("padding: 0;", btn_m.group(1))
        self.assertIn("border: none;", btn_m.group(1))
        self.assertIn("background-color: transparent;", btn_m.group(1))

    def test_taskbar_leave_event_guards_disposed_tile_canvas(self) -> None:
        src = (SRC_DIR / "extension" / "modules" / "taskbar.js").read_text(encoding="utf-8")
        m = re.search(
            r"container\.connect\('leave-event',\s*\(\)\s*=>\s*\{(.*?)\n\s*\}\);",
            src,
            re.S,
        )
        self.assertIsNotNone(m, "container leave-event handler not found in taskbar.js")
        body = m.group(1)
        guard_pos = body.find("!tileCanvas.is_finalized?.()")
        visible_pos = body.find("tileCanvas.visible =")
        self.assertNotEqual(guard_pos, -1, "leave-event must guard finalized tileCanvas")
        self.assertLess(guard_pos, visible_pos, "is_finalized guard must precede tileCanvas.visible assignment")
        self.assertIn("notifyTriggerLeave", body)

    def test_caption_wrap_is_outside_window_handle_in_gtk4_apps(self) -> None:
        targets = [
            SRC_DIR / "explorer" / "aero7_explorer.py",
            SRC_DIR / "apps" / "common" / "aero7_window.py",
            SRC_DIR / "apps" / "controlpanel" / "aero7_control_panel.py",
            SRC_DIR / "taskmgr" / "aero7_taskmgr.py",
        ]
        for path in targets:
            src = path.read_text(encoding="utf-8")
            tree = ast.parse(src, filename=str(path))
            # Verify no code nests title_overlay inside self.titlebar_handle / titlebar WindowHandle
            self.assertNotRegex(
                src,
                r"titlebar_handle\.set_child\(\s*title_overlay\s*\)",
                f"{path.name} must not nest title_overlay inside Gtk.WindowHandle",
            )
            self.assertNotRegex(
                src,
                r"titlebar\.set_child\(\s*overlay\s*\)",
                f"{path.name} must not nest overlay inside Gtk.WindowHandle",
            )
            self.assertIn(
                "self.titlebar_overlay.add_overlay(",
                src,
                f"{path.name} must attach caption_wrap to outer self.titlebar_overlay",
            )
            self.assertIn(
                "self.set_titlebar(self.titlebar_overlay)",
                src,
                f"{path.name} must pass outer self.titlebar_overlay to set_titlebar()",
            )
            self.assertIsInstance(tree, ast.Module)

    def test_maximized_caption_wrap_clears_corner_dead_zone_css(self) -> None:
        css_files = [
            SRC_DIR / "explorer" / "explorer.css",
            SRC_DIR / "apps" / "common" / "aero7_chrome.css",
            SRC_DIR / "apps" / "controlpanel" / "controlpanel.css",
            SRC_DIR / "taskmgr" / "taskmgr.css",
        ]
        for path in css_files:
            css = path.read_text(encoding="utf-8")
            self.assertRegex(
                css,
                r"\.maximized\s+\.aero7-caption-wrap[^{]*\{[^}]*margin:\s*0;",
                f"{path.name} must clear margin on maximized .aero7-caption-wrap for Fitts's Law corner click",
            )
            self.assertRegex(
                css,
                r"\.maximized\s+\.aero7-caption-wrap[^{]*button\.close[^{]*\{[^}]*border-right-width:\s*0;",
                f"{path.name} must clear right border on maximized close button",
            )


if __name__ == "__main__":
    unittest.main()
