#!/usr/bin/env python3
"""
M20 Regression & Contract Suite — Taskbar Superbar Depth, Progress/Urgency,
Native 3-Tab Taskbar Properties, Notification Area 3-State Icons, Classic Balloon Tips,
and Wallpaper Slideshow.

Covers all frozen M20 contracts from `docs/M20_TASKBAR_SUPERBAR_CONTRACT.md`:
  - GSettings schema keys, choices, ranges, and defaults (`org.gnome.shell.extensions.aero7-glass`)
  - 5-language `i18n.js` parity & GLib-only dual-context guard
  - M20 St stylesheet selectors (`.aero7-peek-list-*`, `.aero7-peek-mpris-*`,
    `.aero7-balloon-*`, `.aero7-task-badge`) at pure 9pt typography & single box-shadow
  - Track M20-D: `taskbar_props_dialog.py` 5-language parity, zero inline Python CSS,
    ADR-0003 `snap_logical_dimension(4)` sizing, headless `tray_visibility_map` &
    `pinned-sni-ids` & GSettings load/apply roundtrip tests, plus Control Panel
    `home_pages.py` & `aero7_control_panel.py` `--dialog=taskbar-props` / `--page=taskbar` wiring
  - Track M20-A/B/C: Public contracts, GNOME 49 API safety, Node ESM syntax checks,
    and symmetric `destroy()` cleanup across all M20 Shell extension modules.

Pure Python stdlib `unittest` (zero third-party pip deps; runs headlessly on Windows & Linux).
"""

from __future__ import annotations

import ast
import importlib.util
import json
import re
import shutil
import subprocess
import sys
import unittest
import xml.etree.ElementTree as ET
from pathlib import Path
from typing import Any

REPO_ROOT = Path(__file__).resolve().parents[1]
EXT_DIR = REPO_ROOT / "src" / "extension"
EXT_MODS = EXT_DIR / "modules"
EXT_SHARED = EXT_MODS / "shared"
SCHEMA_XML = EXT_DIR / "schemas" / "org.gnome.shell.extensions.aero7-glass.gschema.xml"
STYLESHEET_CSS = EXT_DIR / "stylesheet.css"
I18N_JS = EXT_MODS / "i18n.js"

# Track M20-A files
LAUNCHER_ENTRY_JS = EXT_SHARED / "taskbarLauncherEntry.js"
MPRIS_BAR_JS = EXT_SHARED / "mprisThumbnailBar.js"
ICON_COLOR_JS = EXT_SHARED / "iconDominantColor.js"
AERO_PEEK_JS = EXT_MODS / "aeroPeek.js"

# Track M20-B files
JUMPLIST_JS = EXT_SHARED / "taskbarJumpList.js"

# Track M20-C files
BALLOON_TIP_JS = EXT_SHARED / "balloonTip.js"
SLIDESHOW_JS = EXT_SHARED / "wallpaperSlideshow.js"
ACTION_CENTER_JS = EXT_MODS / "actionCenterFlyout.js"
DESKTOP_ICONS_JS = EXT_MODS / "desktopIcons.js"

# Track M20-D files
CP_DIR = REPO_ROOT / "src" / "apps" / "controlpanel"
TASKBAR_PROPS_PY = CP_DIR / "dialogs" / "taskbar_props_dialog.py"
HOME_PAGES_PY = CP_DIR / "pages" / "home_pages.py"
CP_MAIN_PY = CP_DIR / "aero7_control_panel.py"

LANGS = ("en", "zh-CN", "zh-TW", "ja", "ko")

M20_I18N_KEYS = (
    "taskbar.cascadeWindows",
    "taskbar.stackWindows",
    "taskbar.sideBySideWindows",
    "taskbar.lockTaskbar",
    "taskbar.properties",
    "jumplist.pinned",
    "jumplist.recent",
    "jumplist.tasks",
    "jumplist.pinItem",
    "jumplist.unpinItem",
    "desktop.screenResolution",
    "desktop.nextBackground",
    "desktop.paste",
    "mpris.previous",
    "mpris.playPause",
    "mpris.next",
)

FORBIDDEN_GNOME49_APIS: tuple[tuple[str, str], ...] = (
    (r"\bClutter\.Point\b", "Clutter.Point removed in GNOME 49 (use Graphene.Point)"),
    (r"\bClutter\.Rect\b", "Clutter.Rect removed in Clutter-17"),
    (r"\bClutter\.Size\b", "Clutter.Size removed in Clutter-17"),
    (r"\bClutter\.Vertex\b", "Clutter.Vertex removed in Clutter-17"),
    (r"\bClutter\.Container\b", "Clutter.Container removed in GNOME 46+"),
    (r"\.add_actor\s*\(", "add_actor removed in GNOME 46+ (use add_child)"),
    (r"\.remove_actor\s*\(", "remove_actor removed in GNOME 46+ (use remove_child)"),
    (r"\bMeta\.Rectangle\b", "Meta.Rectangle removed in GNOME 46+"),
    (r"\bSt\.IconType\b", "St.IconType removed in legacy GNOME Shell"),
    (r"\bClutter\.Gravity\b", "Clutter.Gravity removed in legacy Clutter"),
    (r"\bClutter\.Texture\b", "Clutter.Texture removed in legacy Clutter"),
    (r"\bimports\.", "Legacy pre-ESM imports.* forbidden in GNOME 45+"),
    (r"\bExtensionUtils\b", "Legacy ExtensionUtils forbidden in GNOME 45+"),
    (r"\bMainloop\b", "Legacy Mainloop forbidden (use GLib.timeout_add / idle_add)"),
    (r"\bTweener\b", "Legacy Tweener forbidden (use actor.ease)"),
)

ST_BOX_SHADOW_RE = re.compile(r"(?<![a-zA-Z0-9_-])box-shadow\s*:\s*([^;{}]+?)(?:;|(?=\}))", re.IGNORECASE)
CSS_COLOR_FN_RE = re.compile(r"\b(?:rgba?|hsla?)\s*\([^)]*\)", re.IGNORECASE)


def _strip_js_comments(source: str) -> str:
    """Strip JS // and /* */ comments while preserving quoted string literals."""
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


def _extract_method_body(stripped_js: str, method_name: str) -> str | None:
    """Extract balanced-brace body of a class method `method_name(...) { ... }` (supports multiline params)."""
    pattern = re.compile(rf"(?m)^\s+(?:async\s+)?{re.escape(method_name)}\s*\(")
    for m in pattern.finditer(stripped_js):
        i = m.end() - 1  # pointing at '('
        n = len(stripped_js)
        pdepth = 0
        while i < n:
            ch = stripped_js[i]
            if ch == "(":
                pdepth += 1
            elif ch == ")":
                pdepth -= 1
                if pdepth == 0:
                    i += 1
                    break
            i += 1
        if pdepth != 0:
            continue
        while i < n and stripped_js[i].isspace():
            i += 1
        if i >= n or stripped_js[i] != "{":
            continue
        start = i + 1
        bdepth = 1
        i = start
        while i < n and bdepth > 0:
            ch = stripped_js[i]
            if ch == "{":
                bdepth += 1
            elif ch == "}":
                bdepth -= 1
            i += 1
        if bdepth == 0:
            return stripped_js[start : i - 1]
    return None


def _parse_i18n_blocks(text: str) -> dict[str, dict[str, str]]:
    """Parse 5-language key->value maps from `src/extension/modules/i18n.js`."""
    blocks = re.findall(
        r"^\s*'(en|zh-CN|zh-TW|ja|ko)'\s*:\s*\{(.*?)^\s*\},",
        text,
        flags=re.MULTILINE | re.DOTALL,
    )
    out: dict[str, dict[str, str]] = {}
    for lang, body in blocks:
        vals: dict[str, str] = {}
        for m in re.finditer(r"^\s*'([^']+)'\s*:\s*'((?:\\.|[^'\\])*)'", body, flags=re.MULTILINE):
            vals[m.group(1)] = m.group(2)
        for m in re.finditer(r'^\s*\'([^\']+)\'\s*:\s*"((?:\\.|[^"\\])*)"', body, flags=re.MULTILINE):
            vals[m.group(1)] = m.group(2)
        out[lang] = vals
    return out


def _extract_placeholders(text: str) -> set[str]:
    cleaned = text.replace("{{", "").replace("}}", "")
    return {
        re.split(r"[!:\[\.]", m.group(1), maxsplit=1)[0].strip()
        for m in re.finditer(r"\{([^{}]*)\}", cleaned)
    }


def _load_taskbar_props_headless() -> Any:
    """Load `taskbar_props_dialog.py` cleanly in headless pure-Python environments."""
    mod_name = "aero7_m20_taskbar_props_test"
    spec = importlib.util.spec_from_file_location(mod_name, TASKBAR_PROPS_PY)
    assert spec and spec.loader
    mod = importlib.util.module_from_spec(spec)
    sys.modules[mod_name] = mod
    try:
        spec.loader.exec_module(mod)
    finally:
        sys.modules.pop(mod_name, None)
    return mod


class _MockGSettings:
    """In-memory Gio.Settings test double supporting boolean/string/strv and schema checks."""

    def __init__(self, initial: dict[str, Any]) -> None:
        self._data: dict[str, Any] = dict(initial)
        self.writes: list[tuple[str, Any]] = []

    def has_key(self, key: str) -> bool:
        return key in self._data

    def get_boolean(self, key: str) -> bool:
        return bool(self._data[key])

    def set_boolean(self, key: str, value: bool) -> None:
        self._data[key] = bool(value)
        self.writes.append((key, bool(value)))

    def get_string(self, key: str) -> str:
        return str(self._data[key])

    def set_string(self, key: str, value: str) -> None:
        self._data[key] = str(value)
        self.writes.append((key, str(value)))

    def get_strv(self, key: str) -> list[str]:
        return list(self._data[key])

    def set_strv(self, key: str, value: list[str]) -> None:
        self._data[key] = list(value)
        self.writes.append((key, list(value)))


# ---------------------------------------------------------------------------
# 1. Frozen M20 GSettings Schema Keys, Choices, Ranges & Defaults
# ---------------------------------------------------------------------------

class TestM20GSettingsSchema(unittest.TestCase):
    """Verify all frozen M20 GSettings keys, types, choices, ranges, and defaults."""

    @classmethod
    def setUpClass(cls) -> None:
        root = ET.parse(SCHEMA_XML).getroot()
        schema_el = root.find("schema")
        assert schema_el is not None
        cls.schema_id = schema_el.attrib.get("id")
        cls.keys = {el.attrib["name"]: el for el in schema_el.findall("key")}

    def test_schema_id_is_canonical(self) -> None:
        self.assertEqual(self.schema_id, "org.gnome.shell.extensions.aero7-glass")

    def test_m20_taskbar_and_start_menu_schema_keys(self) -> None:
        # taskbar-position: s, choices bottom/top, default 'bottom'
        pos = self.keys["taskbar-position"]
        self.assertEqual(pos.attrib.get("type"), "s")
        self.assertEqual((pos.findtext("default") or "").strip(), "'bottom'")
        pos_choices = [c.attrib.get("value") for c in pos.findall("choices/choice")]
        self.assertEqual(pos_choices, ["bottom", "top"])

        # Boolean taskbar / balloon keys
        bool_defaults = {
            "taskbar-auto-hide": "false",
            "taskbar-small-icons": "false",
            "taskbar-locked": "true",
            "enable-balloon-tips": "true",
            "enable-aero-peek": "true",
            "show-taskbar-flip3d-button": "false",
            "enable-desktop-icons": "true",
        }
        for key, expected_default in bool_defaults.items():
            self.assertIn(key, self.keys, f"Missing boolean key '{key}'")
            el = self.keys[key]
            self.assertEqual(el.attrib.get("type"), "b")
            self.assertEqual((el.findtext("default") or "").strip(), expected_default)

        # taskbar-rows: i, range 1..3, default 1
        rows = self.keys["taskbar-rows"]
        self.assertEqual(rows.attrib.get("type"), "i")
        self.assertEqual((rows.findtext("default") or "").strip(), "1")
        rows_range = rows.find("range")
        self.assertIsNotNone(rows_range)
        assert rows_range is not None
        self.assertEqual(rows_range.attrib.get("min"), "1")
        self.assertEqual(rows_range.attrib.get("max"), "3")

        # start-menu-power-action: s, 6 choices, default 'shutdown'
        pwr = self.keys["start-menu-power-action"]
        self.assertEqual(pwr.attrib.get("type"), "s")
        self.assertEqual((pwr.findtext("default") or "").strip(), "'shutdown'")
        pwr_choices = [c.attrib.get("value") for c in pwr.findall("choices/choice")]
        self.assertEqual(
            pwr_choices,
            ["shutdown", "switch-user", "log-off", "lock", "restart", "sleep"],
        )

        # tray-icon-visibility: s, default '{}'
        tray_vis = self.keys["tray-icon-visibility"]
        self.assertEqual(tray_vis.attrib.get("type"), "s")
        self.assertEqual((tray_vis.findtext("default") or "").strip(), "'{}'")

        # taskbar-combine-mode choices
        comb = self.keys["taskbar-combine-mode"]
        self.assertEqual(comb.attrib.get("type"), "s")
        comb_choices = [c.attrib.get("value") for c in comb.findall("choices/choice")]
        self.assertEqual(comb_choices, ["always", "when-full", "never"])

    def test_m20_wallpaper_slideshow_schema_keys(self) -> None:
        ws_en = self.keys["wallpaper-slideshow-enabled"]
        self.assertEqual(ws_en.attrib.get("type"), "b")
        self.assertEqual((ws_en.findtext("default") or "").strip(), "false")

        ws_int = self.keys["wallpaper-slideshow-interval-sec"]
        self.assertEqual(ws_int.attrib.get("type"), "i")
        self.assertEqual((ws_int.findtext("default") or "").strip(), "1800")
        int_range = ws_int.find("range")
        self.assertIsNotNone(int_range)
        assert int_range is not None
        self.assertEqual(int_range.attrib.get("min"), "10")
        self.assertEqual(int_range.attrib.get("max"), "86400")

        ws_shuf = self.keys["wallpaper-slideshow-shuffle"]
        self.assertEqual(ws_shuf.attrib.get("type"), "b")
        self.assertEqual((ws_shuf.findtext("default") or "").strip(), "false")

        ws_dir = self.keys["wallpaper-slideshow-folder"]
        self.assertEqual(ws_dir.attrib.get("type"), "s")
        self.assertEqual((ws_dir.findtext("default") or "").strip(), "''")


# ---------------------------------------------------------------------------
# 2. 5-Language i18n.js Parity & M20 St Stylesheet Compliance (ADR-0003)
# ---------------------------------------------------------------------------

class TestM20I18nAndStylesheet(unittest.TestCase):
    """5-language i18n.js parity and M20 St CSS pure-9pt + single box-shadow guards."""

    def test_m20_i18n_5lang_parity_and_glib_only_guard(self) -> None:
        raw = I18N_JS.read_text(encoding="utf-8")
        imports = re.findall(r"^\s*import\s+.*?from\s+['\"]([^'\"]+)['\"]", raw, flags=re.MULTILINE)
        self.assertEqual(imports, ["gi://GLib"], f"i18n.js must remain strictly GLib-only; got {imports}")

        lang_maps = _parse_i18n_blocks(raw)
        en_map = lang_maps.get("en", {})
        for lang in LANGS:
            self.assertIn(lang, lang_maps, f"Missing locale block '{lang}' in i18n.js")
            for key in M20_I18N_KEYS:
                self.assertIn(key, lang_maps[lang], f"Missing M20 i18n key '{key}' for '{lang}'")
                self.assertTrue(
                    lang_maps[lang][key].strip(),
                    f"Empty M20 i18n string for '{key}' in '{lang}'",
                )
                self.assertEqual(
                    _extract_placeholders(lang_maps[lang][key]),
                    _extract_placeholders(en_map[key]),
                    f"Placeholder mismatch for '{key}' in '{lang}'",
                )

    def test_m20_css_selectors_pure_9pt_and_single_box_shadow(self) -> None:
        raw_bytes = STYLESHEET_CSS.read_bytes()
        self.assertNotIn(b"\r\n", raw_bytes, "src/extension/stylesheet.css must use Unix LF line endings")
        stripped = re.sub(r"/\*.*?\*/", "", raw_bytes.decode("utf-8"), flags=re.DOTALL)

        required_selectors = (
            ".aero7-peek-list-shell",
            ".aero7-peek-list-row",
            ".aero7-peek-list-row:hover",
            ".aero7-peek-list-title",
            ".aero7-peek-mpris-bar",
            ".aero7-peek-mpris-btn",
            ".aero7-peek-mpris-btn:hover",
            ".aero7-task-badge",
            ".aero7-balloon-container",
            ".aero7-balloon-title",
            ".aero7-balloon-body",
            ".aero7-balloon-close",
            ".aero7-balloon-close:hover",
        )
        for sel in required_selectors:
            self.assertIn(sel, stripped, f"Missing frozen M20 CSS selector '{sel}' in stylesheet.css")

        # Pure 9pt typography baseline (ADR-0003 L12): no M20 selector may inflate font-size > 9pt
        m20_block_rx = re.compile(
            r"\.(?:aero7-peek-list-|aero7-peek-mpris-|aero7-balloon-|aero7-task-badge)[^{]*\{([^}]+)\}"
        )
        matched_blocks = list(m20_block_rx.finditer(stripped))
        self.assertGreaterEqual(len(matched_blocks), len(required_selectors))
        for m in matched_blocks:
            block = m.group(1)
            for fm in re.finditer(r"font-size\s*:\s*([0-9.]+)\s*pt", block):
                self.assertLessEqual(
                    float(fm.group(1)),
                    9.0,
                    f"M20 CSS rule must keep font-size <= 9pt; found {fm.group(0)}",
                )

        # GNOME 49 St single box-shadow constraint across entire stylesheet.css
        for m in ST_BOX_SHADOW_RE.finditer(stripped):
            cleaned = CSS_COLOR_FN_RE.sub("COLOR", m.group(1))
            self.assertNotIn(
                ",",
                cleaned,
                f"GNOME 49 St forbids multi-layer box-shadow: box-shadow: {m.group(1).strip()}",
            )


# ---------------------------------------------------------------------------
# 3. Track M20-D: Native 3-Tab Taskbar Properties & Notification Area Dialog
# ---------------------------------------------------------------------------

class TestM20TrackDTaskbarPropertiesDialog(unittest.TestCase):
    """TB-09 / SM-05 / TB-12: Dialog i18n, zero inline CSS, helpers roundtrip, Control Panel wiring."""

    def test_track_d_python_files_unix_lf_zero_inline_css_and_no_screensaver(self) -> None:
        for path in (TASKBAR_PROPS_PY, HOME_PAGES_PY, CP_MAIN_PY):
            self.assertTrue(path.is_file(), f"Missing Track M20-D file: {path}")
            raw = path.read_bytes()
            self.assertNotIn(b"\r\n", raw, f"{path.name} must use pure Unix LF line endings")

        dlg_src = TASKBAR_PROPS_PY.read_text(encoding="utf-8")
        # Strict ADR-0003 zero inline Python CSS guard
        for forbidden in ("CssProvider", "load_from_data", "load_from_string", "add_provider_for_display"):
            self.assertNotIn(
                forbidden,
                dlg_src,
                f"taskbar_props_dialog.py must have zero inline Python CSS (found `{forbidden}`)",
            )
        # Permanent ADR-0001 no-screensaver lock
        self.assertNotRegex(dlg_src, r"screen.?saver", "Forbidden screensaver reference in taskbar_props_dialog.py")

    def test_taskbar_props_dialog_5lang_i18n_parity_and_placeholders(self) -> None:
        mod = _load_taskbar_props_headless()
        strings = mod.TASKBAR_PROPS_STRINGS
        self.assertIsInstance(strings, dict)
        self.assertEqual(set(strings.keys()), set(LANGS))

        en_keys = set(strings["en"].keys())
        self.assertGreaterEqual(len(en_keys), 50)
        for lang in LANGS:
            lang_map = strings[lang]
            self.assertEqual(
                set(lang_map.keys()),
                en_keys,
                f"TASKBAR_PROPS_STRINGS['{lang}'] key mismatch vs 'en'",
            )
            for k, v in lang_map.items():
                self.assertIsInstance(v, str)
                self.assertTrue(v.strip(), f"Empty translation for '{k}' in '{lang}'")
                self.assertEqual(
                    _extract_placeholders(v),
                    _extract_placeholders(strings["en"][k]),
                    f"Placeholder mismatch for '{k}' in '{lang}'",
                )

    def test_taskbar_props_dialog_class_hierarchy_and_adr0003_sizing(self) -> None:
        src = TASKBAR_PROPS_PY.read_text(encoding="utf-8")
        tree = ast.parse(src, filename=str(TASKBAR_PROPS_PY))

        classes = {n.name: n for n in tree.body if isinstance(n, ast.ClassDef)}
        self.assertIn("Aero7TaskbarPropertiesDialog", classes)
        self.assertIn("Aero7NotificationIconsDialog", classes)

        props_bases = [b.id for b in classes["Aero7TaskbarPropertiesDialog"].bases if isinstance(b, ast.Name)]
        notif_bases = [b.id for b in classes["Aero7NotificationIconsDialog"].bases if isinstance(b, ast.Name)]
        self.assertIn("Aero7PropertySheetDialog", props_bases)
        self.assertIn("Aero7DialogWindow", notif_bases)

        # ADR-0003 snap_logical_dimension(..., 4) and ~520x580 Win7 125% sizing
        self.assertIn("snap_logical_dimension", src)
        mod = _load_taskbar_props_headless()
        self.assertEqual(mod.DIALOG_WIDTH % 4, 0)
        self.assertEqual(mod.DIALOG_HEIGHT % 4, 0)
        self.assertGreaterEqual(mod.DIALOG_WIDTH, 480)
        self.assertLessEqual(mod.DIALOG_WIDTH, 560)
        self.assertGreaterEqual(mod.DIALOG_HEIGHT, 520)
        self.assertLessEqual(mod.DIALOG_HEIGHT, 620)
        self.assertEqual(mod.snap_logical_dimension(521, 4), 524)
        self.assertEqual(mod.snap_logical_dimension(520, 4), 520)

        # Verify every GSettings key in TASKBAR_PROPS_DEFAULTS exists in gschema.xml
        schema_keys = {el.attrib["name"] for el in ET.parse(SCHEMA_XML).getroot().find("schema").findall("key")}
        for gkey in mod.TASKBAR_PROPS_DEFAULTS.keys():
            self.assertIn(gkey, schema_keys, f"taskbar_props_dialog.py references unknown GSettings key '{gkey}'")

    def test_tray_visibility_map_and_pinned_sni_sync_roundtrip(self) -> None:
        mod = _load_taskbar_props_headless()

        # Empty / invalid inputs degrade gracefully to {}
        self.assertEqual(mod.load_tray_visibility_map(None), {})
        self.assertEqual(mod.load_tray_visibility_map(""), {})
        self.assertEqual(mod.load_tray_visibility_map("{not-valid-json"), {})
        self.assertEqual(mod.load_tray_visibility_map('["list", "not", "dict"]'), {})

        # Sanitization & normalization
        raw_input = json.dumps(
            {
                " obs ": "SHOW",
                "telegram": "hide",
                "fcitx": "Notifications-Only",
                "invalid_mode": "always-blink",
                "   ": "show",
                "volume": "show",
            }
        )
        parsed = mod.load_tray_visibility_map(raw_input)
        self.assertEqual(
            parsed,
            {
                "obs": "show",
                "telegram": "hide",
                "fcitx": "notifications-only",
                "volume": "show",
            },
        )

        # Deterministic JSON roundtrip
        serialized = mod.serialize_tray_visibility_map(parsed)
        self.assertEqual(mod.load_tray_visibility_map(serialized), parsed)
        self.assertEqual(serialized, json.dumps(parsed, ensure_ascii=False, sort_keys=True))

        # Sync with pinned-sni-ids: preserves existing order, adds non-builtin 'show', removes hide/notif-only
        synced = mod.sync_pinned_sni_ids_with_visibility(
            ["discord", "telegram", "fcitx", "discord"],
            parsed,
        )
        self.assertEqual(synced, ["discord", "obs"])
        self.assertNotIn("volume", synced)  # built-in tray icon should not pollute pinned-sni-ids

    def test_gsettings_read_and_apply_roundtrip_and_none_fallback(self) -> None:
        mod = _load_taskbar_props_headless()

        # Graceful fallback when Gio.Settings is unavailable (None)
        fallback_state = mod.read_taskbar_gsettings(None)
        self.assertTrue(fallback_state["taskbar-locked"])
        self.assertFalse(fallback_state["taskbar-auto-hide"])
        self.assertEqual(fallback_state["taskbar-position"], "bottom")
        self.assertEqual(fallback_state["start-menu-power-action"], "shutdown")
        self.assertEqual(fallback_state["tray-icon-visibility"], {})
        self.assertEqual(mod.apply_taskbar_gsettings(None, fallback_state), [])

        # Live read -> modify -> apply diff write with mock Gio.Settings
        mock_gs = _MockGSettings(
            {
                "taskbar-locked": True,
                "taskbar-auto-hide": False,
                "taskbar-small-icons": False,
                "taskbar-position": "bottom",
                "taskbar-combine-mode": "always",
                "enable-aero-peek": True,
                "start-menu-power-action": "shutdown",
                "enable-balloon-tips": True,
                "multi-monitor-taskbar-mode": "primary-only",
                "show-taskbar-flip3d-button": False,
                "enable-desktop-icons": True,
                "tray-icon-visibility": "{}",
                "pinned-sni-ids": ["existing-app"],
            }
        )
        state = mod.read_taskbar_gsettings(mock_gs)
        # Re-applying unchanged state writes zero keys
        self.assertEqual(mod.apply_taskbar_gsettings(mock_gs, state), [])
        self.assertEqual(mock_gs.writes, [])

        # Stage edits across all 3 tabs + Notification Area Icons
        state["taskbar-locked"] = False
        state["taskbar-auto-hide"] = True
        state["taskbar-small-icons"] = True
        state["taskbar-position"] = "top"
        state["taskbar-combine-mode"] = "never"
        state["enable-aero-peek"] = False
        state["start-menu-power-action"] = "restart"
        state["enable-balloon-tips"] = False
        state["multi-monitor-taskbar-mode"] = "per-monitor"
        state["show-taskbar-flip3d-button"] = True
        state["enable-desktop-icons"] = False
        state["tray-icon-visibility"] = {"obs": "show", "existing-app": "hide"}

        written = mod.apply_taskbar_gsettings(mock_gs, state)
        self.assertEqual(len(written), 13)
        self.assertEqual(mock_gs.get_string("taskbar-position"), "top")
        self.assertEqual(mock_gs.get_string("start-menu-power-action"), "restart")
        self.assertEqual(mock_gs.get_strv("pinned-sni-ids"), ["obs"])
        self.assertEqual(
            mod.load_tray_visibility_map(mock_gs.get_string("tray-icon-visibility")),
            {"obs": "show", "existing-app": "hide"},
        )

    def test_controlpanel_home_pages_and_cli_taskbar_props_wiring(self) -> None:
        home_src = HOME_PAGES_PY.read_text(encoding="utf-8")
        self.assertIn('("taskbar_dialog", "taskbar")', home_src)
        self.assertIn('pers.sidebar.taskbar_start', home_src)
        self.assertNotIn('("app", "aero7-prefs")', home_src)

        cp_src = CP_MAIN_PY.read_text(encoding="utf-8")
        self.assertIn("open_taskbar_properties_dialog", cp_src)
        self.assertIn("Aero7TaskbarPropertiesDialog", cp_src)
        self.assertIn('"taskbar_dialog"', cp_src)
        self.assertIn('"taskbar-props"', cp_src)
        self.assertIn('"taskbar"', cp_src)

        cp_tree = ast.parse(cp_src, filename=str(CP_MAIN_PY))
        win_cls = next(
            (n for n in cp_tree.body if isinstance(n, ast.ClassDef) and n.name == "Aero7ControlPanelWindow"),
            None,
        )
        self.assertIsNotNone(win_cls)
        assert win_cls is not None
        win_methods = {m.name for m in win_cls.body if isinstance(m, ast.FunctionDef)}
        self.assertIn("open_taskbar_properties_dialog", win_methods)


# ---------------------------------------------------------------------------
# 4. GNOME 49 Safety & Node ESM Syntax Checks Across Track M20-A/B/C Modules
# ---------------------------------------------------------------------------

class TestM20Gnome49SafetyAndSyntax(unittest.TestCase):
    """GNOME 49 / Clutter-17 API safety, LF endings, and ESM syntax checks for all M20 JS modules."""

    M20_JS_MODULES = (
        LAUNCHER_ENTRY_JS,
        MPRIS_BAR_JS,
        ICON_COLOR_JS,
        AERO_PEEK_JS,
        JUMPLIST_JS,
        BALLOON_TIP_JS,
        SLIDESHOW_JS,
        ACTION_CENTER_JS,
        DESKTOP_ICONS_JS,
    )

    def test_m20_js_modules_have_no_removed_gnome49_apis_or_crlf(self) -> None:
        violations: list[str] = []
        for jf in self.M20_JS_MODULES:
            self.assertTrue(jf.is_file(), f"Missing M20 extension module: {jf}")
            raw = jf.read_bytes()
            rel = jf.relative_to(REPO_ROOT).as_posix()
            if b"\r\n" in raw:
                violations.append(f"{rel}: contains CRLF line endings (must be Unix LF)")
            stripped = _strip_js_comments(raw.decode("utf-8"))
            for pat, reason in FORBIDDEN_GNOME49_APIS:
                for m in re.finditer(pat, stripped):
                    lineno = stripped[: m.start()].count("\n") + 1
                    violations.append(f"{rel}:{lineno}: {reason} (matched `{m.group(0)}`)")
            if re.search(r"background-size\s*:\s*cover\b", stripped):
                violations.append(f"{rel}: unsupported St CSS `background-size: cover`")

        self.assertEqual(violations, [], "GNOME 49 safety violations:\n  - " + "\n  - ".join(violations))

    def test_m20_js_modules_pass_node_esm_syntax_check(self) -> None:
        node = shutil.which("node")
        if not node:
            self.skipTest("node executable not installed in PATH")
        for jf in self.M20_JS_MODULES:
            proc = subprocess.run(
                [node, "--input-type=module", "--check"],
                input=jf.read_text(encoding="utf-8"),
                text=True,
                encoding="utf-8",
                capture_output=True,
                timeout=15,
            )
            self.assertEqual(
                proc.returncode,
                0,
                f"ESM syntax error in {jf.relative_to(REPO_ROOT)}:\n{proc.stderr}",
            )


# ---------------------------------------------------------------------------
# 5. Track M20-A / M20-B / M20-C Public Contracts & Symmetric destroy()
# ---------------------------------------------------------------------------

class TestM20TrackAContracts(unittest.TestCase):
    """Track M20-A (`TB-03 / TB-06 / TB-07`): LauncherEntry, MPRIS bar, icon color, Aero Peek list."""

    def test_launcher_entry_watcher_contract_and_symmetric_destroy(self) -> None:
        src = _strip_js_comments(LAUNCHER_ENTRY_JS.read_text(encoding="utf-8"))
        self.assertIn("export class AeroLauncherEntryWatcher", src)
        for method in ("constructor", "enable", "getStateForApp", "setWindowUrgent", "destroy"):
            self.assertIsNotNone(
                _extract_method_body(src, method),
                f"AeroLauncherEntryWatcher missing required method `{method}()`",
            )
        self.assertIn("com.canonical.Unity.LauncherEntry", src)
        self.assertIn("Update", src)
        self.assertIn("window-demands-attention", src)
        self.assertIn("window-marked-urgent", src)

        destroy_body = _extract_method_body(src, "destroy")
        assert destroy_body is not None
        self.assertIn("signal_unsubscribe", destroy_body)
        self.assertIn("disconnect", destroy_body)

    def test_mpris_thumbnail_controller_contract_and_symmetric_destroy(self) -> None:
        src = _strip_js_comments(MPRIS_BAR_JS.read_text(encoding="utf-8"))
        self.assertIn("export class AeroMprisThumbnailController", src)
        for method in ("constructor", "enable", "getPlayerForApp", "sendCommand", "buildToolbarWidget", "destroy"):
            self.assertIsNotNone(
                _extract_method_body(src, method),
                f"AeroMprisThumbnailController missing required method `{method}()`",
            )
        self.assertIn("org.mpris.MediaPlayer2.Player", src)
        for cmd in ("Previous", "PlayPause", "Next"):
            self.assertIn(cmd, src)
        self.assertIn("aero7-peek-mpris-bar", src)
        self.assertIn("aero7-peek-mpris-btn", src)

        destroy_body = _extract_method_body(src, "destroy")
        assert destroy_body is not None
        self.assertIn("signal_unsubscribe", destroy_body)
        self.assertRegex(destroy_body, r"cancel\(")

    def test_icon_dominant_color_contract(self) -> None:
        src = _strip_js_comments(ICON_COLOR_JS.read_text(encoding="utf-8"))
        self.assertRegex(src, r"export\s+function\s+extractIconDominantRgb\s*\(")
        self.assertIn("GdkPixbuf", src)
        self.assertIn("new Map", src)

    def test_aero_peek_compact_list_fallback_mpris_and_symmetric_destroy(self) -> None:
        src = _strip_js_comments(AERO_PEEK_JS.read_text(encoding="utf-8"))
        self.assertIn("export class AeroPeekManager", src)
        self.assertIn("aero7-peek-list-shell", src)
        self.assertIn("aero7-peek-list-row", src)
        self.assertIn("aero7-peek-list-title", src)
        self.assertIn("buildToolbarWidget", src)

        destroy_body = _extract_method_body(src, "destroy")
        self.assertIsNotNone(destroy_body)
        assert destroy_body is not None
        self.assertIn("_cancelHideTimer", destroy_body)
        self.assertIn("endAeroPeek", destroy_body)
        self.assertRegex(destroy_body, r"_destroyPooledPopup|_destroyPopupOnly")


class TestM20TrackBContracts(unittest.TestCase):
    """Track M20-B (`TB-08 / TB-09` menu side): Jump List recent/tasks/pins + taskbar context menu."""

    def test_jumplist_recent_tasks_pins_and_context_menu_contract(self) -> None:
        src = _strip_js_comments(JUMPLIST_JS.read_text(encoding="utf-8"))
        self.assertIn("export class AeroTaskbarMenuHost", src)
        for method in ("openJumpList", "openTaskbarContextMenu", "close", "destroy"):
            self.assertIsNotNone(
                _extract_method_body(src, method),
                f"AeroTaskbarMenuHost missing required method `{method}()`",
            )
        # TB-08 Jump List: recently-used.xbel + desktop actions + persistent pins
        self.assertIn("recently-used.xbel", src)
        self.assertIn("list_actions", src)
        self.assertIn("jumplist-pins.json", src)
        for key in ("jumplist.pinned", "jumplist.recent", "jumplist.tasks"):
            self.assertIn(key, src)

        # TB-09 Context Menu: cascade / stacked / side-by-side / lock / properties
        for mode in ("cascade", "stacked", "side-by-side"):
            self.assertIn(mode, src)
        self.assertIn("taskbar-locked", src)
        self.assertIn("--dialog=taskbar-props", src)
        self.assertIn("aero7-control-panel", src)

        destroy_body = _extract_method_body(src, "destroy")
        assert destroy_body is not None
        self.assertIn("this.close(", destroy_body)
        self.assertRegex(destroy_body, r"_disconnectMonitorsChanged|disconnect")


class TestM20TrackCContracts(unittest.TestCase):
    """Track M20-C (`TB-12 / SM-07`): Balloon Tips, Wallpaper Slideshow, Action Center & Desktop Menu."""

    def test_balloon_tip_manager_contract_and_symmetric_destroy(self) -> None:
        src = _strip_js_comments(BALLOON_TIP_JS.read_text(encoding="utf-8"))
        self.assertIn("export class AeroBalloonTipManager", src)
        for method in ("constructor", "enable", "showBalloon", "dismiss", "updateSettings", "destroy"):
            self.assertIsNotNone(
                _extract_method_body(src, method),
                f"AeroBalloonTipManager missing required method `{method}()`",
            )
        self.assertIn("St.DrawingArea", src)
        self.assertIn("LinearGradient", src)
        self.assertIn("enable-balloon-tips", src)
        self.assertIn("show-banners", src)
        for cls_name in (
            "aero7-balloon-container",
            "aero7-balloon-title",
            "aero7-balloon-body",
            "aero7-balloon-close",
        ):
            self.assertIn(cls_name, src)

        destroy_body = _extract_method_body(src, "destroy")
        assert destroy_body is not None
        self.assertIn("this.dismiss(", destroy_body)
        self.assertIn("disconnect", destroy_body)

    def test_wallpaper_slideshow_contract_and_symmetric_destroy(self) -> None:
        src = _strip_js_comments(SLIDESHOW_JS.read_text(encoding="utf-8"))
        self.assertIn("export class AeroWallpaperSlideshow", src)
        for method in ("constructor", "enable", "nextWallpaper", "updateSettings", "destroy"):
            self.assertIsNotNone(
                _extract_method_body(src, method),
                f"AeroWallpaperSlideshow missing required method `{method}()`",
            )
        for key in (
            "wallpaper-slideshow-enabled",
            "wallpaper-slideshow-interval-sec",
            "wallpaper-slideshow-shuffle",
            "wallpaper-slideshow-folder",
        ):
            self.assertIn(key, src)

        destroy_body = _extract_method_body(src, "destroy")
        assert destroy_body is not None
        self.assertRegex(destroy_body, r"_clearTimer|Source\.remove")
        self.assertRegex(destroy_body, r"cancel\(")
        self.assertIn("disconnect", destroy_body)

    def test_action_center_balloon_wiring_and_desktop_context_menu_contract(self) -> None:
        ac_src = _strip_js_comments(ACTION_CENTER_JS.read_text(encoding="utf-8"))
        self.assertIn("showBalloon", ac_src)
        self.assertIsNotNone(_extract_method_body(ac_src, "setBalloonManager"))
        ac_destroy = _extract_method_body(ac_src, "destroy")
        self.assertIsNotNone(ac_destroy)
        assert ac_destroy is not None
        self.assertIn("disconnect", ac_destroy)

        di_src = _strip_js_comments(DESKTOP_ICONS_JS.read_text(encoding="utf-8"))
        self.assertIn("desktop.paste", di_src)
        self.assertIn("desktop.nextBackground", di_src)
        self.assertIn("desktop.screenResolution", di_src)
        self.assertIn("--page=display", di_src)
        self.assertRegex(di_src, r"nextWallpaper|cycleNextWallpaperOnce")
        di_destroy = _extract_method_body(di_src, "destroy")
        self.assertIsNotNone(di_destroy)
        assert di_destroy is not None
        self.assertIn("disconnect", di_destroy)


if __name__ == "__main__":
    unittest.main()
