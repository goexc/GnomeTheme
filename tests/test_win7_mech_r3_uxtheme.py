#!/usr/bin/env python3
"""
Track 3 Regression & Full UxTheme 98% Parity Test Suite:
Covers ALL 9 verified Windows 7 UxTheme mechanisms across `src/tools/msstyles_compiler.py`,
`src/themes/gtk-4.0/gtk.css.tmpl`, and `src/themes/gtk-3.0/gtk.css.tmpl`:

  1. PushButton lowered gradient tint alpha over `btn-*.png` + caption-button exclusion lock
  2. Menu (`MenuPopup` + `MenuBar`: gutter, item hover pill, separator, check plate, submenu arrow, menubar items)
  3. Header & `ItemsView::Header` (`columnview > header > button` / `treeview header button` + sort arrows)
  4. `ItemsView::ListView` (`listview-hover/selected/hot-selected/selected-unfocused.png` + `#3399ff` popover guard)
  5. `SpinButton` (`spin-up/down-*.png` plates + Win7 triangle arrow glyphs, horizontal & vertical + `:disabled`)
  6. `ComboBox` / `DropDown` (`combo-*.png`, editable split `combo-btn-*.png`, Win7 arrow glyph, `#3399ff` focus plate)
  7. `Toolbar` borderless glass pills (`toolbar-btn-*.png` hover/pressed/checked/hotchecked + disabled)
  8. `GroupBox` (`Button:p4` `groupbox-border.png` on GTK4 `frame` directly — zero dead `frame > border` — & GTK3 `frame > border`)
  9. `StatusBar` (`Status:p3` `statusbar-grip.png` bottom-right resize grip + diagonal-grip fallback)

Pure Python standard library unittest (zero external deps).
"""

from __future__ import annotations

import json
import re
import sys
import unittest
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]
SRC_DIR = REPO_ROOT / "src"
TOOLS_DIR = SRC_DIR / "tools"
GTK4_TMPL = SRC_DIR / "themes" / "gtk-4.0" / "gtk.css.tmpl"
GTK3_TMPL = SRC_DIR / "themes" / "gtk-3.0" / "gtk.css.tmpl"
TOKENS_PATH = REPO_ROOT / "tokens" / "aero7-tokens.json"

if str(TOOLS_DIR) not in sys.path:
    sys.path.insert(0, str(TOOLS_DIR))

import msstyles_compiler  # noqa: E402
from win_asset_converter import decode_png_to_rgba, encode_rgba_png  # noqa: E402


def _strip_css_comments(css: str) -> str:
    return re.sub(r"/\*.*?\*/", "", css, flags=re.DOTALL)


def _expand_tokens(tmpl_text: str, tokens: dict) -> str:
    def _repl(match: re.Match[str]) -> str:
        path = match.group(1).strip()
        cur = tokens
        for part in path.split("."):
            if not isinstance(cur, dict) or part not in cur:
                return match.group(0)
            cur = cur[part]
        return str(cur)

    return re.sub(r"\{\{([^{}]+)\}\}", _repl, tmpl_text)


def _full_r3_mock_sprites() -> dict[str, dict]:
    names: list[str] = []
    for _img_id, _fcnt, _margins, frame_names in msstyles_compiler.MSSTYLES_GTK_STRIPS:
        names.extend(frame_names)
    return {n: {} for n in names}


class TestR3MsStylesExtractionAndParser(unittest.TestCase):
    """Verify MSSTYLES_GTK_STRIPS coverage, premultiplied alpha conversion, and local aero.msstyles compilation."""

    def test_msstyles_gtk_strips_covers_all_9_core_parts(self) -> None:
        all_names: set[str] = set()
        all_ids: set[int] = set()
        for img_id, _fcnt, _margins, frame_names in msstyles_compiler.MSSTYLES_GTK_STRIPS:
            all_ids.add(img_id)
            all_names.update(frame_names)

        # Verify verified IMAGE resource IDs from aero.msstyles
        for required_id in (
            516,  # PushButton
            972, 973, 974, 975, 976, 977, 978, 979, 980, 981, 982,  # MenuBar & MenuPopup
            554, 565, 570, 571, 574, 575, 581, 586, 591, 592,  # Header & ItemsView::Header
            742, 734, 744, 736, 746, 738, 747, 739,  # Spin plates & glyphs
            520, 524, 522, 526, 527,  # ComboBox plates, arrows, border, readonly
            849, 852, 853, 855,  # Toolbar buttons & split dropdowns
            515,  # GroupBox (Button:p4)
            819, 818, 729, 730,  # StatusBar bg, pane & grip (Status:p3)
            629, 630, 631, 632,  # ItemsView::ListView
        ):
            self.assertIn(required_id, all_ids, f"MSSTYLES_GTK_STRIPS missing aero.msstyles IMAGE/{required_id}")

        for required_sprite in (
            "btn-normal.png",
            "menubar-bg-active.png",
            "menubar-item-hover.png",
            "menubar-item-pressed.png",
            "menu-gutter.png",
            "menu-item-hover.png",
            "menu-separator.png",
            "menu-check-bg.png",
            "menu-submenu-arrow.png",
            "header-normal.png",
            "header-hover.png",
            "header-pressed.png",
            "header-sorted.png",
            "header-sort-up.png",
            "header-sort-down.png",
            "listview-hover.png",
            "listview-selected.png",
            "listview-selected-unfocused.png",
            "listview-hot-selected.png",
            "spin-up-normal.png",
            "spin-down-normal.png",
            "spin-up-glyph-normal.png",
            "spin-down-glyph-normal.png",
            "combo-normal.png",
            "combo-btn-normal.png",
            "combo-arrow-normal.png",
            "toolbar-btn-hover.png",
            "toolbar-btn-pressed.png",
            "toolbar-btn-checked.png",
            "groupbox-border.png",
            "statusbar-grip.png",
        ):
            self.assertIn(required_sprite, all_names, f"MSSTYLES_GTK_STRIPS missing sprite: {required_sprite}")

    def test_unpremultiply_converts_win32_premult_rgba_and_preserves_straight(self) -> None:
        # Premultiplied white at alpha=185 -> (185, 185, 185, 185) should unpremultiply to (255, 255, 255, 185)
        premult_row = bytes([185, 185, 185, 185, 96, 98, 102, 102])
        png = encode_rgba_png(2, 2, [premult_row, premult_row])
        frames = msstyles_compiler.slice_vertical_strip(png, 2, unpremultiply=True)
        self.assertEqual(len(frames), 2)
        dec = decode_png_to_rgba(frames[0][2])
        self.assertIsNotNone(dec)
        _w, _h, rows = dec
        px0 = tuple(rows[0][0:4])
        px1 = tuple(rows[0][4:8])
        self.assertEqual(px0, (255, 255, 255, 185))
        self.assertEqual(px1, (240, 245, 255, 102))

        # Straight-alpha pixel with R > A -> must NOT be modified
        straight_row = bytes([240, 200, 180, 100, 10, 20, 30, 255])
        png2 = encode_rgba_png(2, 1, [straight_row])
        frames2 = msstyles_compiler.slice_vertical_strip(png2, 1, unpremultiply=True)
        dec2 = decode_png_to_rgba(frames2[0][2])
        self.assertIsNotNone(dec2)
        self.assertEqual(dec2[2][0], straight_row)

    def test_local_aero_msstyles_compiled_outputs_integrity(self) -> None:
        ms = msstyles_compiler.resolve_msstyles_path(REPO_ROOT / "extracted" / "win7-ultimate")
        if ms is None:
            self.skipTest("Local gitignored aero.msstyles not present")
        parser = msstyles_compiler.MsStylesParser(ms)
        self.assertEqual(len([p for p in parser.dwm_parts.values() if "rect" in p]), 71)
        self.assertIn("Spin:p4", parser.transitions)
        self.assertEqual(parser.transitions["Spin:p4"]["normal_to_hot_ms"], 225)
        self.assertEqual(parser.transitions["Spin:p4"]["hot_to_normal_ms"], 1000)

        ms_root = REPO_ROOT / "local-assets" / "msstyles"
        gtk_dir = ms_root / "gtk"
        if not (ms_root / "gtk4-uxtheme.css").is_file():
            self.skipTest("local-assets/msstyles/ not compiled yet")
        for css_name in ("gtk4-uxtheme.css", "gtk3-uxtheme.css"):
            raw = (ms_root / css_name).read_bytes()
            self.assertNotIn(b"\r\n", raw, f"CRLF in compiled {css_name}")
            txt = raw.decode("utf-8")
            urls = sorted(set(re.findall(r'url\("assets/msstyles/([^"]+)"\)', txt)))
            self.assertGreaterEqual(len(urls), 90, f"{css_name} referenced too few msstyles sprites ({len(urls)})")
            missing = [u for u in urls if not (gtk_dir / u).is_file()]
            self.assertEqual(missing, [], f"Broken msstyles sprite URLs in {css_name}: {missing}")


class TestR3Gtk4UxThemeCssFullParity(unittest.TestCase):
    """Verify all 9 UxTheme mechanisms in generated GTK 4.16 UxTheme CSS."""

    @classmethod
    def setUpClass(cls) -> None:
        cls.sprites = _full_r3_mock_sprites()
        cls.transitions = {
            "Button:p1": {"normal_to_hot_ms": 225, "hot_to_normal_ms": 1000, "normal_to_pressed_ms": 150},
            "Edit:p7": {"normal_to_hot_ms": 225, "hot_to_normal_ms": 635},
        }
        cls.css = msstyles_compiler._generate_gtk4_uxtheme_css(cls.sprites, cls.transitions)
        cls.stripped = _strip_css_comments(cls.css)

    def test_1_pushbutton_lowered_tint_alpha_and_caption_button_lock(self) -> None:
        # Caption-button exclusion lock must appear on PushButton base, 9slice, suggested-action, and default rules
        cap_lock = ":not(.minimize):not(.maximize):not(.close):not(.aero7-cap-btn)"
        self.assertIn(f"button.aero7-msstyles-9slice:not(.flat):not(.titlebutton){cap_lock}", self.css)
        self.assertIn(f"button.suggested-action:not(.flat):not(.titlebutton){cap_lock}", self.css)
        self.assertIn(f"button.default:not(.flat):not(.titlebutton){cap_lock}", self.css)

        # Extract Section 2 PushButton block and verify ALL gradient rgba alphas over btn-*.png are lowered (<= 0.30)
        sec2 = self.css.split("/* 2. Win7 aero.msstyles PushButton")[1].split("/* 3. Win7 aero.msstyles")[0]
        grad_lines = [ln for ln in sec2.splitlines() if "linear-gradient(" in ln]
        self.assertGreaterEqual(len(grad_lines), 6, "Expected normal/hover/pressed/disabled/pulse gradient layers")
        for ln in grad_lines:
            alphas = [float(a) for a in re.findall(r"rgba\(\s*\d+\s*,\s*\d+\s*,\s*\d+\s*,\s*([0-9.]+)\s*\)", ln)]
            self.assertTrue(alphas, f"No rgba alpha found on PushButton gradient line: {ln}")
            for a in alphas:
                self.assertGreaterEqual(a, 0.15, f"PushButton tint alpha unexpectedly low ({a}): {ln}")
                self.assertLessEqual(a, 0.30, f"PushButton tint alpha too opaque ({a} > 0.30), obscures btn-*.png: {ln}")

    def test_2_to_9_all_remaining_uxtheme_parts_present_in_gtk4_css(self) -> None:
        required_snippets = (
            # 2. Menu (MenuPopup + MenuBar)
            "popover.menu > contents",
            'url("assets/msstyles/menu-gutter.png")',
            "popover.menu modelbutton:hover",
            'url("assets/msstyles/menu-item-hover.png")',
            "popover.menu separator",
            'url("assets/msstyles/menu-separator.png")',
            "popover.menu modelbutton > check:checked",
            'url("assets/msstyles/menu-check-bg.png")',
            "popover.menu modelbutton > arrow.right",
            'url("assets/msstyles/menu-submenu-arrow.png")',
            "menubar {",
            'url("assets/msstyles/menubar-bg-active.png")',
            "menubar > item:hover",
            'url("assets/msstyles/menubar-item-hover.png")',
            'url("assets/msstyles/menubar-item-pressed.png")',
            # 3. Header
            "columnview > header > button",
            'url("assets/msstyles/header-normal.png")',
            'url("assets/msstyles/header-hover.png")',
            'url("assets/msstyles/header-pressed.png")',
            'url("assets/msstyles/header-sorted.png")',
            "columnview > header > button sort-indicator.ascending",
            'url("assets/msstyles/header-sort-up.png")',
            "columnview > header > button sort-indicator.descending",
            'url("assets/msstyles/header-sort-down.png")',
            # 4. ItemsView::ListView
            "listview > row:hover",
            "flowboxchild:hover",
            "listbox > row:hover",
            'url("assets/msstyles/listview-hover.png")',
            'url("assets/msstyles/listview-selected.png")',
            'url("assets/msstyles/listview-hot-selected.png")',
            'url("assets/msstyles/listview-selected-unfocused.png")',
            "listview > row:selected:hover",
            "listview > row:selected:backdrop",
            "dropdown > popover listview > row:selected:hover",
            # 5. SpinButton
            "spinbutton > button.up",
            "spinbutton > button.down",
            "spinbutton.vertical > button.up",
            "spinbutton.vertical > button.down",
            "spinbutton > button.up:disabled",
            'url("assets/msstyles/spin-up-normal.png")',
            'url("assets/msstyles/spin-down-normal.png")',
            'url("assets/msstyles/spin-up-glyph-normal.png")',
            'url("assets/msstyles/spin-down-glyph-normal.png")',
            # 6. ComboBox / DropDown
            "dropdown > button,",
            "combobox > box > button.combo",
            'url("assets/msstyles/combo-normal.png")',
            'url("assets/msstyles/combo-hover.png")',
            'url("assets/msstyles/combo-pressed.png")',
            'url("assets/msstyles/combo-disabled.png")',
            "combobox.linked > button.combo",
            'url("assets/msstyles/combo-btn-normal.png")',
            "dropdown > button arrow",
            'url("assets/msstyles/combo-arrow-normal.png")',
            "background-color: #3399ff;",
            # 7. Toolbar
            ".toolbar button:not(.minimize):not(.maximize):not(.close):not(.aero7-cap-btn)",
            ".toolbar menubutton > button:not(.minimize):not(.maximize):not(.close):not(.aero7-cap-btn)",
            'url("assets/msstyles/toolbar-btn-hover.png")',
            'url("assets/msstyles/toolbar-btn-pressed.png")',
            'url("assets/msstyles/toolbar-btn-checked.png")',
            'url("assets/msstyles/toolbar-btn-hotchecked.png")',
            # 8. GroupBox (GTK4 targets `frame` directly — NO dead `frame > border`)
            "frame:not(.flat):not(.aero7-no-border)",
            "frame.aero7-propsheet-groupbox",
            'url("assets/msstyles/groupbox-border.png")',
            # 9. StatusBar
            "statusbar {",
            'url("assets/msstyles/statusbar-grip.png")',
            "background-position: right bottom",
        )
        for snippet in required_snippets:
            self.assertIn(snippet, self.css, f"GTK4 UxTheme CSS missing required rule/sprite: {snippet}")

        # Must NEVER emit dead GTK3 `frame > border` in GTK4 CSS
        self.assertNotIn("frame > border", self.css)
        # Balanced braces & zero invalid GTK4 properties
        self.assertEqual(self.stripped.count("{"), self.stripped.count("}"))
        self.assertIsNone(
            re.search(
                r"(?<![a-zA-Z0-9_-])(?:backdrop-filter|position|z-index|display|flex-direction|gap|cursor|grid-template)\s*:",
                self.stripped,
            )
        )

    def test_graceful_empty_sprite_guard(self) -> None:
        empty_css = msstyles_compiler._generate_gtk4_uxtheme_css({}, {})
        self.assertNotIn("url(", empty_css)
        stripped = _strip_css_comments(empty_css)
        self.assertEqual(stripped.count("{"), stripped.count("}"))


class TestR3Gtk3UxThemeCssFullParityAndPurity(unittest.TestCase):
    """Verify all 9 UxTheme mechanisms in dedicated GTK 3.24 CSS with zero GTK4-only selectors."""

    @classmethod
    def setUpClass(cls) -> None:
        cls.sprites = _full_r3_mock_sprites()
        cls.transitions = {
            "Button:p1": {"normal_to_hot_ms": 225, "hot_to_normal_ms": 1000, "normal_to_pressed_ms": 150},
            "Edit:p7": {"normal_to_hot_ms": 225, "hot_to_normal_ms": 635},
        }
        cls.css = msstyles_compiler._generate_gtk3_uxtheme_css(cls.sprites, cls.transitions)
        cls.stripped = _strip_css_comments(cls.css)

    def test_all_9_uxtheme_parts_present_in_gtk3_css(self) -> None:
        # 1. PushButton lowered tint alpha & caption lock
        self.assertIn(":not(.minimize):not(.maximize):not(.close)", self.css)
        sec2 = self.css.split("/* 2. Win7 aero.msstyles PushButton")[1].split("/* 3. Win7 aero.msstyles")[0]
        for ln in [ln for ln in sec2.splitlines() if "linear-gradient(" in ln]:
            for a in [float(x) for x in re.findall(r"rgba\(\s*\d+\s*,\s*\d+\s*,\s*\d+\s*,\s*([0-9.]+)\s*\)", ln)]:
                self.assertLessEqual(a, 0.30, f"GTK3 PushButton tint alpha too opaque ({a}): {ln}")

        required_snippets = (
            # 2. Menu (MenuPopup + MenuBar + ComboBox popup re-assertion)
            'url("assets/msstyles/menu-gutter.png")',
            "menu menuitem:hover",
            'url("assets/msstyles/menu-item-hover.png")',
            "menu separator",
            'url("assets/msstyles/menu-separator.png")',
            "menu menuitem check:checked",
            'url("assets/msstyles/menu-check-bg.png")',
            "menu menuitem arrow",
            'url("assets/msstyles/menu-submenu-arrow.png")',
            "menubar > menuitem:hover",
            'url("assets/msstyles/menubar-bg-active.png")',
            'url("assets/msstyles/menubar-item-hover.png")',
            "combobox menu menuitem:selected",
            # 3. Header (GTK3 `treeview header button`)
            "treeview header button,",
            'url("assets/msstyles/header-normal.png")',
            'url("assets/msstyles/header-hover.png")',
            'url("assets/msstyles/header-pressed.png")',
            'url("assets/msstyles/header-sorted.png")',
            "treeview header button.ascending image",
            'url("assets/msstyles/header-sort-up.png")',
            'url("assets/msstyles/header-sort-down.png")',
            # 4. ItemsView::ListView (valid GTK3 `treeview.view`, `iconview`, `listbox row`)
            "treeview.view:hover",
            "iconview:hover",
            "listbox row:hover",
            "treeview.view:selected:hover",
            "treeview.view:selected:backdrop",
            'url("assets/msstyles/listview-hover.png")',
            'url("assets/msstyles/listview-selected.png")',
            'url("assets/msstyles/listview-hot-selected.png")',
            'url("assets/msstyles/listview-selected-unfocused.png")',
            # 5. SpinButton
            "spinbutton button.up",
            "spinbutton button.down",
            "spinbutton.vertical button.up",
            "spinbutton.vertical button.down",
            "spinbutton button.up:disabled",
            'url("assets/msstyles/spin-up-normal.png")',
            'url("assets/msstyles/spin-down-normal.png")',
            'url("assets/msstyles/spin-up-glyph-normal.png")',
            'url("assets/msstyles/spin-down-glyph-normal.png")',
            # 6. ComboBox
            "combobox > box > button.combo",
            'url("assets/msstyles/combo-normal.png")',
            "combobox.linked > button.combo",
            'url("assets/msstyles/combo-btn-normal.png")',
            'url("assets/msstyles/combo-arrow-normal.png")',
            "combobox:not(.linked) > box > button.combo:focus cellview",
            "background-color: #3399ff;",
            # 7. Toolbar
            "toolbar button:not(.minimize):not(.maximize):not(.close)",
            ".toolbar button:not(.minimize):not(.maximize):not(.close)",
            'url("assets/msstyles/toolbar-btn-hover.png")',
            'url("assets/msstyles/toolbar-btn-pressed.png")',
            'url("assets/msstyles/toolbar-btn-checked.png")',
            # 8. GroupBox (GTK3 `frame > border`)
            "frame > border {",
            'url("assets/msstyles/groupbox-border.png")',
            # 9. StatusBar
            "statusbar {",
            'url("assets/msstyles/statusbar-grip.png")',
        )
        for snippet in required_snippets:
            self.assertIn(snippet, self.css, f"GTK3 UxTheme CSS missing required rule/sprite: {snippet}")

    def test_zero_gtk4_selectors_in_gtk3_css_and_empty_guard(self) -> None:
        # Zero GTK4-only selectors anywhere in gtk3-uxtheme.css
        for forbidden in (
            ":focus-within",
            ":focus-visible",
            "dropdown",
            "treeexpander",
            "checkbutton > radio",
            "> range > trough > slider",
            "sort-indicator",
            "columnview",
            "flowboxchild",
            "gridview",
            "modelbutton",
        ):
            self.assertNotIn(forbidden, self.css.lower(), f"GTK4-only token '{forbidden}' leaked into GTK3 CSS")

        # `listview` must NEVER appear as a CSS selector in GTK3 (only inside url("assets/msstyles/listview-*.png"))
        no_urls = re.sub(r'url\("[^"]*"\)', "", self.stripped)
        self.assertNotIn("listview", no_urls.lower(), "GTK4 'listview' selector leaked into GTK3 CSS")

        self.assertEqual(self.stripped.count("{"), self.stripped.count("}"))
        self.assertIsNone(
            re.search(
                r"(?<![a-zA-Z0-9_-])(?:backdrop-filter|position|z-index|display|flex-direction|gap|cursor|grid-template)\s*:",
                self.stripped,
            )
        )

        empty_css = msstyles_compiler._generate_gtk3_uxtheme_css({}, {})
        self.assertNotIn("url(", empty_css)
        stripped_empty = _strip_css_comments(empty_css)
        self.assertEqual(stripped_empty.count("{"), stripped_empty.count("}"))


class TestR3ThemeTemplatesStructuralFixesAndTokens(unittest.TestCase):
    """Verify structural fixes, token compilation, pure LF, ADR-0003 9pt, and GTK3/GTK4 purity in CSS templates."""

    @classmethod
    def setUpClass(cls) -> None:
        cls.tokens = json.loads(TOKENS_PATH.read_text(encoding="utf-8"))
        cls.gtk4_raw = GTK4_TMPL.read_bytes()
        cls.gtk3_raw = GTK3_TMPL.read_bytes()
        cls.gtk4_tmpl = cls.gtk4_raw.decode("utf-8")
        cls.gtk3_tmpl = cls.gtk3_raw.decode("utf-8")
        cls.gtk4_compiled = _expand_tokens(cls.gtk4_tmpl, cls.tokens)
        cls.gtk3_compiled = _expand_tokens(cls.gtk3_tmpl, cls.tokens)

    def test_pure_unix_lf_token_compilation_and_adr0003_9pt(self) -> None:
        for path in (TOOLS_DIR / "msstyles_compiler.py", GTK4_TMPL, GTK3_TMPL, Path(__file__)):
            self.assertNotIn(b"\r\n", path.read_bytes(), f"CRLF detected in {path.name}")

        for label, compiled in (("gtk-4.0/gtk.css", self.gtk4_compiled), ("gtk-3.0/gtk.css", self.gtk3_compiled)):
            self.assertNotIn("{{", compiled, f"Unresolved token marker in {label}")
            self.assertNotIn("}}", compiled, f"Unresolved token marker in {label}")
            stripped = _strip_css_comments(compiled)
            self.assertEqual(stripped.count("{"), stripped.count("}"), f"Unbalanced braces in {label}")
            self.assertIsNone(
                re.search(
                    r"(?<![a-zA-Z0-9_-])(?:backdrop-filter|position|z-index|display|flex-direction|gap|cursor|grid-template)\s*:",
                    stripped,
                ),
                f"Forbidden web CSS property in {label}",
            )
            # ADR-0003 pure 9pt rule: never pre-scale 9pt by 1.25x (11.25pt)
            self.assertNotIn("11.25pt", stripped, f"ADR-0003 double-scaled font size in {label}")

    def test_gtk4_template_structural_fixes(self) -> None:
        # 1. Zero dead GTK3 `frame > border` subnodes in GTK4 template
        self.assertNotIn("frame > border", self.gtk4_compiled)
        self.assertNotIn("frame.aero7-propsheet-groupbox > border", self.gtk4_compiled)
        self.assertIn("frame:not(.flat) {", self.gtk4_compiled)
        self.assertIn("frame.aero7-propsheet-groupbox {", self.gtk4_compiled)
        self.assertIn("inset 0 0 0 1px rgba(255, 255, 255, 0.92)", self.gtk4_compiled)

        # 2. Deduplicated `columnview > header > button` (single base rule!) + :active + sort-indicator
        base_header_rules = re.findall(r"^columnview > header > button\s*\{", self.gtk4_compiled, flags=re.MULTILINE)
        self.assertEqual(len(base_header_rules), 1, f"Expected exactly 1 deduplicated columnview header rule, got {len(base_header_rules)}")
        self.assertIn("columnview > header > button:active {", self.gtk4_compiled)
        self.assertIn("columnview > header > button sort-indicator {", self.gtk4_compiled)
        self.assertIn("columnview > header > button sort-indicator.ascending", self.gtk4_compiled)

        # 3. `:selected:hover` on listview / gridview / flowboxchild / listbox selections
        self.assertIn("listview > row:selected:hover,", self.gtk4_compiled)
        self.assertIn("flowboxchild:selected:hover,", self.gtk4_compiled)
        self.assertIn("listbox > row:selected:hover {", self.gtk4_compiled)

        # 4. Toolbar hover/active/checked/disabled for both button and menubutton > button
        for sel in (
            ".toolbar menubutton > button:hover",
            ".toolbar button:checked",
            ".toolbar button:active",
            ".toolbar menubutton > button:checked",
            ".toolbar menubutton > button:active",
            ".toolbar button:disabled",
        ):
            self.assertIn(sel, self.gtk4_compiled, f"GTK4 template missing toolbar rule: {sel}")

        # 5. SpinButton vertical & disabled states
        for sel in (
            "spinbutton.vertical {",
            "spinbutton.vertical > button {",
            "spinbutton.vertical > button:hover {",
            "spinbutton.vertical > button:active {",
            "spinbutton:not(.vertical) > button:disabled,",
            "spinbutton:disabled {",
        ):
            self.assertIn(sel, self.gtk4_compiled, f"GTK4 template missing spinbutton rule: {sel}")

        # 6. StatusBar with diagonal resize grip + MenuBar
        self.assertIn("statusbar {", self.gtk4_compiled)
        self.assertIn("linear-gradient(\n    135deg,", self.gtk4_compiled)
        self.assertIn("background-position: right bottom;", self.gtk4_compiled)
        self.assertIn("menubar > item:hover {", self.gtk4_compiled)

    def test_gtk3_template_structural_additions_and_purity(self) -> None:
        for sel in (
            "treeview header button {",
            "treeview header button:hover {",
            "treeview header button:active {",
            "treeview header button.sorted,",
            "toolbar button:not(.minimize):not(.maximize):not(.close):hover,",
            ".toolbar button:not(.minimize):not(.maximize):not(.close):active,",
            "treeview.view:selected:hover,",
            "treeview.view:selected:backdrop,",
            "listbox row:selected:hover {",
            "listbox row:selected:backdrop {",
            "statusbar {",
            "menubar > menuitem:hover {",
            "frame > border {",
        ):
            self.assertIn(sel, self.gtk3_compiled, f"GTK3 template missing required rule: {sel}")

        # Zero GTK4-only selectors in compiled GTK3 CSS
        stripped3 = _strip_css_comments(self.gtk3_compiled)
        for forbidden in (
            ":focus-within",
            ":focus-visible",
            "dropdown",
            "treeexpander",
            "listview",
            "checkbutton > radio",
            "> range > trough > slider",
            "sort-indicator",
            "columnview",
        ):
            self.assertNotIn(forbidden, stripped3.lower(), f"GTK4-only selector '{forbidden}' leaked into compiled GTK3 CSS")

    def test_listview_and_flowboxchild_hover_never_changes_border_width_or_stretches_theme_gallery(self) -> None:
        """
        Regression test for Personalization Aero Themes FlowBox stretching on hover:
        1. Compiled GTK4 & GTK3 msstyles Section 13 rules MUST keep border-width identical (1px)
           across base, :hover, :selected, :selected:hover, and :selected:backdrop states so
           homogeneous GtkFlowBox / ListView / GridView / ListBox never reflow or elongate on hover.
        2. Control Panel CSS MUST neutralize implicit FlowBoxChild hover/selection chrome in
           SelectionMode.NONE tile galleries (e.g. Personalization Aero Themes) so tiles never
           double-frame or shift size on hover.
        """
        fake_sprites = {
            name: {"width": 16, "height": 16, "margins": (3, 3, 3, 3)}
            for name in (
                "listview-hover.png",
                "listview-selected.png",
                "listview-hot-selected.png",
                "listview-selected-unfocused.png",
            )
        }
        gtk4_ux = _strip_css_comments(msstyles_compiler._generate_gtk4_uxtheme_css(fake_sprites, {}))
        gtk3_ux = _strip_css_comments(msstyles_compiler._generate_gtk3_uxtheme_css(fake_sprites, {}))

        def _extract_border_widths_for_selector(css_text: str, needle: str) -> list[str]:
            widths: list[str] = []
            for m in re.finditer(r"([^{}]+)\{([^{}]*)\}", css_text):
                sels = [s.strip() for s in m.group(1).split(",")]
                if needle in sels:
                    bm = re.search(r"\bborder\s*:\s*([^;]+);", m.group(2))
                    if bm:
                        widths.append(bm.group(1).strip())
            return widths

        # GTK4: base & every interactive state of flowboxchild/listview/gridview/listbox must match 1px!
        for base_sel in ("flowboxchild", "listview > row", "gridview > child", "listbox > row"):
            base_borders = _extract_border_widths_for_selector(gtk4_ux, base_sel)
            self.assertEqual(base_borders, ["1px solid transparent"], f"Missing 1px base border for {base_sel}")
            for state in (":hover", ":selected", ":selected:hover", ":selected:backdrop"):
                state_borders = _extract_border_widths_for_selector(gtk4_ux, f"{base_sel}{state}")
                self.assertEqual(
                    state_borders,
                    base_borders,
                    f"Border width changed on {base_sel}{state}: {state_borders} != {base_borders}",
                )

        # GTK3: list row / listbox row base & interactive states must stay 1px (never jump to 3px)
        for base_sel in ("list row", "listbox row"):
            base_borders = _extract_border_widths_for_selector(gtk3_ux, base_sel)
            self.assertEqual(base_borders, ["1px solid transparent"])
            for state in (":hover", ":selected", ":selected:hover", ":selected:backdrop"):
                self.assertEqual(_extract_border_widths_for_selector(gtk3_ux, f"{base_sel}{state}"), base_borders)

        # Control Panel CSS neutralizes FlowBoxChild wrapper in SelectionMode.NONE tile galleries
        cp_css = _strip_css_comments(
            (REPO_ROOT / "src" / "apps" / "controlpanel" / "controlpanel.css").read_text(encoding="utf-8")
        )
        cp_dlg_css = _strip_css_comments(
            (REPO_ROOT / "src" / "apps" / "controlpanel" / "controlpanel_dialogs.css").read_text(encoding="utf-8")
        )
        for sel in (
            "window.aero7-cp-window flowbox > flowboxchild",
            "window.aero7-cp-window flowbox > flowboxchild:hover",
        ):
            self.assertEqual(_extract_border_widths_for_selector(cp_css, sel), ["none"])
        for sel in (
            ".cp-dicons-list-scroll flowbox > flowboxchild",
            ".cp-dicons-list-scroll flowbox > flowboxchild:hover",
        ):
            self.assertEqual(_extract_border_widths_for_selector(cp_dlg_css, sel), ["none"])


if __name__ == "__main__":
    unittest.main()
