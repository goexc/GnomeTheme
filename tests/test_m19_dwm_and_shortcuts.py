#!/usr/bin/env python3
"""
M19 Regression & Contract Suite — DWM Effects, Full Win7 Shortcuts, and Win+P Display Switch Flyout.

Covers all 7 frozen M19 items from `docs/M19_DWM_SHORTCUTS_CONTRACT.md`:
  - DWM-03: Maximize / Unmaximize `size-change` elastic DWM glass transitions (`aeroEffects.js`, `windowGlass.js`)
  - DWM-04: Aero Stretch vertical maximize + two-stage `Win+Down` + `Win+Home` (`aeroEffects.js`)
  - DWM-06: `Win+Space` Aero Peek desktop preview + minimized thumbnail live preview (`aeroPeek.js`)
  - DWM-07: Flip 3D hold-`Super+Tab` release commit + `Win+Ctrl+Tab` sticky mode (`flip3d.js`)
  - DWM-08: `Alt+Esc` / `Shift+Alt+Esc` instant Z-Order window cycling (`altTabSwitcher.js`)
  - DWM-09: `Win+P` 1:1 Win7 frosted glass Display Switch flyout + Mutter DisplayConfig (`displaySwitchFlyout.js`)
  - DWM-10: Extended Win7 global shortcuts bus (`win7Shortcuts.js`)

Pure Python stdlib `unittest` (headless; zero third-party pip deps). Follows ADR-0002 L8:
validates real behavioral contracts, GSettings schema integrity, 5-language i18n parity,
GNOME 49 API safety, symmetric `destroy()` cleanup, and executes headless Node ESM runtime
tests against `displaySwitchFlyout.js` when Node.js with `module.registerHooks` is available.
"""

from __future__ import annotations

import json
import os
import re
import shutil
import subprocess
import unittest
import xml.etree.ElementTree as ET
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]
EXT_DIR = REPO_ROOT / "src" / "extension"
EXT_MODS = EXT_DIR / "modules"
SCHEMA_XML = EXT_DIR / "schemas" / "org.gnome.shell.extensions.aero7-glass.gschema.xml"
STYLESHEET_CSS = EXT_DIR / "stylesheet.css"
I18N_JS = EXT_MODS / "i18n.js"
DISPLAY_SWITCH_JS = EXT_MODS / "displaySwitchFlyout.js"
WIN7_SHORTCUTS_JS = EXT_MODS / "win7Shortcuts.js"
AERO_EFFECTS_JS = EXT_MODS / "aeroEffects.js"
AERO_PEEK_JS = EXT_MODS / "aeroPeek.js"
WINDOW_GLASS_JS = EXT_MODS / "windowGlass.js"
FLIP3D_JS = EXT_MODS / "flip3d.js"
ALTTAB_JS = EXT_MODS / "altTabSwitcher.js"

LANGS = ("en", "zh-CN", "zh-TW", "ja", "ko")

WINP_I18N_KEYS = (
    "winp.title",
    "winp.pcOnly",
    "winp.duplicate",
    "winp.extend",
    "winp.projectorOnly",
    "winp.singleMonitorHint",
    "winp.hint",
)

M19_BOOL_SCHEMA_KEYS = (
    "enable-vertical-maximize",
    "enable-win-p-switcher",
    "enable-win7-shortcuts",
)

M19_SHORTCUT_SCHEMA_DEFAULTS: dict[str, str] = {
    "flip3d-sticky-shortcut": "<Super><Primary>Tab",
    "aero-peek-shortcut": "<Super>space",
    "display-switch-shortcut": "<Super>p",
    "show-desktop-shortcut": "<Super>d",
    "minimize-all-shortcut": "<Super>m",
    "restore-all-shortcut": "<Super><Shift>m",
    "aero-home-shortcut": "<Super>Home",
    "taskbar-cycle-shortcut": "<Super>t",
    "tray-focus-shortcut": "<Super>b",
    "system-props-shortcut": "<Super>Pause",
    "gadgets-front-shortcut": "<Super>g",
    **{f"taskbar-slot-shift-{n}": f"<Super><Shift>{n}" for n in range(1, 10)},
    **{f"taskbar-slot-alt-{n}": f"<Super><Alt>{n}" for n in range(1, 10)},
}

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
    """Extract balanced-brace body of a class method `method_name(...) { ... }`."""
    m = re.search(rf"(?m)^\s+{re.escape(method_name)}\s*\([^)]*\)\s*\{{", stripped_js)
    if not m:
        return None
    start = m.end()
    depth = 1
    i = start
    n = len(stripped_js)
    while i < n and depth > 0:
        ch = stripped_js[i]
        if ch == "{":
            depth += 1
        elif ch == "}":
            depth -= 1
        i += 1
    return stripped_js[start : i - 1] if depth == 0 else None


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


def _node_supports_register_hooks() -> str | None:
    node = shutil.which("node")
    if not node:
        return None
    try:
        proc = subprocess.run(
            [node, "-e", "import('node:module').then(m => process.exit(typeof m.registerHooks === 'function' ? 0 : 1))"],
            capture_output=True,
            timeout=10,
        )
        return node if proc.returncode == 0 else None
    except Exception:
        return None


class TestM19GSettingsSchemaAndI18n(unittest.TestCase):
    """Frozen M19 GSettings keys, 5-language `winp.*` i18n parity, and `.aero7-winp-*` CSS rules."""

    def test_m19_gsettings_schema_keys_types_and_defaults(self) -> None:
        root = ET.parse(SCHEMA_XML).getroot()
        schema_el = root.find("schema")
        self.assertIsNotNone(schema_el)
        assert schema_el is not None
        self.assertEqual(schema_el.attrib.get("id"), "org.gnome.shell.extensions.aero7-glass")

        keys = {el.attrib["name"]: el for el in schema_el.findall("key")}

        for bool_key in M19_BOOL_SCHEMA_KEYS:
            self.assertIn(bool_key, keys, f"Missing M19 boolean GSettings key '{bool_key}'")
            el = keys[bool_key]
            self.assertEqual(el.attrib.get("type"), "b", f"Key '{bool_key}' must have type 'b'")
            default_el = el.find("default")
            self.assertIsNotNone(default_el)
            assert default_el is not None
            self.assertEqual((default_el.text or "").strip(), "true")

        for sc_key, expected_accel in M19_SHORTCUT_SCHEMA_DEFAULTS.items():
            self.assertIn(sc_key, keys, f"Missing M19 shortcut GSettings key '{sc_key}'")
            el = keys[sc_key]
            self.assertEqual(el.attrib.get("type"), "as", f"Key '{sc_key}' must have type 'as'")
            default_el = el.find("default")
            self.assertIsNotNone(default_el)
            assert default_el is not None
            self.assertIn(
                expected_accel,
                (default_el.text or ""),
                f"Shortcut key '{sc_key}' default must include '{expected_accel}'",
            )

    def test_winp_i18n_5lang_parity_and_glib_only_guard(self) -> None:
        raw = I18N_JS.read_text(encoding="utf-8")
        # Dual-context guard: i18n.js is imported by both GNOME Shell and GTK4 prefs.js
        imports = re.findall(r"^\s*import\s+.*?from\s+['\"]([^'\"]+)['\"]", raw, flags=re.MULTILINE)
        self.assertEqual(imports, ["gi://GLib"], f"i18n.js must stay strictly GLib-only; got {imports}")

        lang_maps = _parse_i18n_blocks(raw)
        for lang in LANGS:
            self.assertIn(lang, lang_maps, f"Missing language block '{lang}' in i18n.js")
            for key in WINP_I18N_KEYS:
                self.assertIn(key, lang_maps[lang], f"Missing i18n key '{key}' for locale '{lang}'")
                self.assertTrue(
                    lang_maps[lang][key].strip(),
                    f"Empty i18n value for key '{key}' in locale '{lang}'",
                )

    def test_winp_css_classes_pure_9pt_and_single_box_shadow(self) -> None:
        raw_bytes = STYLESHEET_CSS.read_bytes()
        self.assertNotIn(b"\r\n", raw_bytes, "src/extension/stylesheet.css must use Unix LF line endings")
        css = raw_bytes.decode("utf-8")
        stripped = re.sub(r"/\*.*?\*/", "", css, flags=re.DOTALL)

        required_selectors = (
            ".aero7-winp-shell",
            ".aero7-winp-inner",
            ".aero7-winp-cards-row",
            ".aero7-winp-card",
            ".aero7-winp-card.selected",
            ".aero7-winp-card.active-mode",
            ".aero7-winp-card-label",
            ".aero7-winp-status-hint",
        )
        for sel in required_selectors:
            self.assertIn(sel, stripped, f"Missing frozen Win+P CSS selector '{sel}' in stylesheet.css")

        # Pure 9pt typography baseline (ADR-0003 L12): no Win+P selector may inflate font-size > 9pt
        for m in re.finditer(r"\.aero7-winp-[^{]+\{([^}]+)\}", stripped):
            block = m.group(1)
            for fm in re.finditer(r"font-size\s*:\s*([0-9.]+)\s*pt", block):
                self.assertLessEqual(
                    float(fm.group(1)),
                    9.0,
                    f"Win+P CSS rule must keep font-size <= 9pt; found {fm.group(0)}",
                )

        # GNOME 49 St single box-shadow constraint across entire stylesheet.css
        for m in ST_BOX_SHADOW_RE.finditer(stripped):
            cleaned = CSS_COLOR_FN_RE.sub("COLOR", m.group(1))
            self.assertNotIn(
                ",",
                cleaned,
                f"GNOME 49 St forbids multi-layer box-shadow: box-shadow: {m.group(1).strip()}",
            )


class TestM19Gnome49SafetyAndSyntax(unittest.TestCase):
    """GNOME 49 / Clutter-17 API safety, LF endings, and ESM syntax checks across M19 JS modules."""

    def test_m19_modules_have_no_removed_gnome49_apis_or_crlf(self) -> None:
        targets = [
            DISPLAY_SWITCH_JS,
            AERO_EFFECTS_JS,
            AERO_PEEK_JS,
            WINDOW_GLASS_JS,
            FLIP3D_JS,
            ALTTAB_JS,
        ]
        if WIN7_SHORTCUTS_JS.is_file():
            targets.append(WIN7_SHORTCUTS_JS)

        violations: list[str] = []
        for jf in targets:
            self.assertTrue(jf.is_file(), f"Missing expected M19 module: {jf}")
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

    def test_m19_new_modules_pass_node_esm_syntax_check(self) -> None:
        node = shutil.which("node")
        if not node:
            self.skipTest("node executable not installed in PATH")
        targets = [DISPLAY_SWITCH_JS]
        if WIN7_SHORTCUTS_JS.is_file():
            targets.append(WIN7_SHORTCUTS_JS)
        for jf in targets:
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
                f"ESM syntax error in {jf.name}:\n{proc.stderr}",
            )


class TestM19Dwm09DisplaySwitchFlyoutContract(unittest.TestCase):
    """DWM-09: Public API contract, Mutter D-Bus integration, Cairo icons, and symmetric cleanup."""

    def test_display_switch_exports_public_contract_and_uses_frozen_primitives(self) -> None:
        self.assertTrue(DISPLAY_SWITCH_JS.is_file(), "Missing src/extension/modules/displaySwitchFlyout.js")
        src = _strip_js_comments(DISPLAY_SWITCH_JS.read_text(encoding="utf-8"))

        self.assertIn("export class AeroDisplaySwitchFlyout", src)
        for method in ("constructor", "enable", "open", "close", "toggle", "cycleNext", "applySelected", "updateSettings", "destroy"):
            self.assertIsNotNone(
                _extract_method_body(src, method),
                f"AeroDisplaySwitchFlyout missing required public method `{method}()`",
            )

        # Frosted glass shell, display metrics, i18n, Graphene.Point, Cairo icons, and Mutter D-Bus
        self.assertIn("createGlassBackdrop", src)
        self.assertIn("'aero7-winp-shell'", src)
        self.assertIn("getMonitorMetrics", src)
        self.assertIn("clampRectToMonitor", src)
        self.assertIn("Graphene.Point", src)
        self.assertIn("St.DrawingArea", src)
        self.assertIn("Main.pushModal", src)
        self.assertIn("Main.popModal", src)
        self.assertIn("org.gnome.Mutter.DisplayConfig", src)
        self.assertIn("GetCurrentState", src)
        self.assertIn("ApplyMonitorsConfig", src)

        # Verify all 4 display modes and frozen Win+P CSS classes are referenced
        for mode_id in ("'pc-only'", "'duplicate'", "'extend'", "'projector-only'"):
            self.assertIn(mode_id, src)
        for css_cls in (
            "aero7-winp-shell",
            "aero7-winp-inner",
            "aero7-winp-cards-row",
            "aero7-winp-card",
            "aero7-winp-card-label",
            "aero7-winp-status-hint",
            "active-mode",
            "selected",
        ):
            self.assertIn(css_cls, src)

        # All GSettings keys accessed in displaySwitchFlyout.js must exist in gschema.xml
        schema_keys = {el.attrib["name"] for el in ET.parse(SCHEMA_XML).getroot().find("schema").findall("key")}
        key_rx = re.compile(
            r"(?:this\._settings\.(?:get_boolean|get_int|get_double|get_string|get_strv)|addKeybinding)\s*\(\s*['\"]([a-z0-9-]+)['\"]"
        )
        for m in key_rx.finditer(src):
            self.assertIn(m.group(1), schema_keys, f"displaySwitchFlyout.js references unknown schema key '{m.group(1)}'")

    def test_display_switch_destroy_performs_symmetric_cleanup(self) -> None:
        src = _strip_js_comments(DISPLAY_SWITCH_JS.read_text(encoding="utf-8"))
        destroy_body = _extract_method_body(src, "destroy")
        close_body = _extract_method_body(src, "close")
        self.assertIsNotNone(destroy_body)
        self.assertIsNotNone(close_body)
        assert destroy_body is not None and close_body is not None

        # destroy() must close modal cleanly, cancel async D-Bus work, unbind keybindings, and disconnect signals
        self.assertIn("this.close(", destroy_body)
        self.assertIn("Main.popModal", close_body)
        self.assertIn("disconnect", destroy_body)
        self.assertIn("removeKeybinding", src)
        self.assertIn("cancel()", src)
        self.assertRegex(destroy_body, r"_cancel|cancel\(")
        self.assertRegex(destroy_body, r"_removeKeybinding|removeKeybinding")


class TestM19Dwm09RuntimeBehavior(unittest.TestCase):
    """Headless Node.js ESM behavioral tests exercising real `displaySwitchFlyout.js` runtime logic."""

    def test_display_switch_runtime_geometry_dbus_and_lifecycle(self) -> None:
        node = _node_supports_register_hooks()
        if not node:
            self.skipTest("Node.js with module.registerHooks not available")

        module_url = DISPLAY_SWITCH_JS.resolve().as_uri()
        harness = r"""
import assert from 'node:assert/strict';
import { registerHooks } from 'node:module';

// ---------- Lightweight GNOME 49 / Clutter / St / Gio / Main Mock Runtime ----------
const eventsLog = {
    pushModalCount: 0,
    popModalCount: 0,
    addedKeybindings: [],
    removedKeybindings: [],
    customHandlers: [],
    dbusCalls: [],
    cancellables: [],
    cairoDisposed: 0,
    signalsConnected: 0,
    signalsDisconnected: 0,
};

let nextDbusGetStateReply = null;
let mockMonitors = [{ index: 0, x: 0, y: 0, width: 2560, height: 1440 }];

class MockActor {
    constructor(props = {}) {
        Object.assign(this, props);
        this._children = [];
        this._styles = new Set((props.style_class || '').split(/\s+/).filter(Boolean));
        this._handlers = new Map();
        this._nextSig = 1;
        this._finalized = false;
        this.opacity = 255;
        this.scale_x = 1;
        this.scale_y = 1;
        this.x = props.x || 0;
        this.y = props.y || 0;
        this.width = props.width || 0;
        this.height = props.height || 0;
        this.clutter_text = { ellipsize: 0 };
    }
    add_child(child) { this._children.push(child); child._parent = this; }
    contains(actor) {
        if (actor === this) return true;
        return this._children.some(c => c.contains?.(actor));
    }
    add_style_class_name(cls) { this._styles.add(cls); }
    remove_style_class_name(cls) { this._styles.delete(cls); }
    has_style_class_name(cls) { return this._styles.has(cls); }
    connect(sig, fn) {
        const id = this._nextSig++;
        this._handlers.set(id, { sig, fn });
        eventsLog.signalsConnected++;
        return id;
    }
    disconnect(id) {
        if (this._handlers.delete(id))
            eventsLog.signalsDisconnected++;
    }
    emit(sig, ...args) {
        for (const h of this._handlers.values()) {
            if (h.sig === sig) {
                const res = h.fn(this, ...args);
                if (res === true) return true;
            }
        }
        return false;
    }
    get_preferred_height() { return [120, 160]; }
    set_size(w, h) { this.width = w; this.height = h; }
    set_position(x, y) { this.x = x; this.y = y; }
    set_scale(sx, sy) { this.scale_x = sx; this.scale_y = sy; }
    grab_key_focus() { this._hasFocus = true; }
    remove_all_transitions() {}
    ease(opts) {
        if (opts.opacity !== undefined) this.opacity = opts.opacity;
        if (opts.scale_x !== undefined) this.scale_x = opts.scale_x;
        if (opts.scale_y !== undefined) this.scale_y = opts.scale_y;
        if (typeof opts.onComplete === 'function') opts.onComplete();
    }
    is_finalized() { return this._finalized; }
    destroy() {
        this._finalized = true;
        for (const c of this._children) c.destroy?.();
        this._children = [];
    }
}

class MockDrawingArea extends MockActor {
    get_surface_size() { return [this.width || 118, this.height || 73]; }
    get_context() {
        const noop = () => {};
        return {
            setOperator: noop, paint: noop, save: noop, restore: noop,
            translate: noop, scale: noop, setLineJoin: noop, setLineCap: noop,
            setLineWidth: noop, setSourceRGBA: noop, setSource: noop,
            rectangle: noop, clip: noop, fill: noop, fillPreserve: noop,
            stroke: noop, moveTo: noop, lineTo: noop, arc: noop,
            newSubPath: noop, closePath: noop,
            $dispose: () => { eventsLog.cairoDisposed++; },
        };
    }
}

class MockGradient {
    addColorStopRGBA() {}
}

class MockCancellable {
    constructor() {
        this._cancelled = false;
        eventsLog.cancellables.push(this);
    }
    cancel() { this._cancelled = true; }
    is_cancelled() { return this._cancelled; }
}

const mockMain = {
    uiGroup: new MockActor({ width: 2560, height: 1440 }),
    overview: new MockActor(),
    layoutManager: Object.assign(new MockActor(), {
        get monitors() { return mockMonitors; },
        get primaryMonitor() { return mockMonitors[0]; },
    }),
    wm: {
        _allowedKeybindings: {},
        addKeybinding(name, _settings, _flags, _modes, cb) {
            eventsLog.addedKeybindings.push(name);
            this._allowedKeybindings[name] = cb;
            return 1;
        },
        removeKeybinding(name) {
            eventsLog.removedKeybindings.push(name);
            delete this._allowedKeybindings[name];
        },
        setCustomKeybindingHandler(name, _modes, handler) {
            eventsLog.customHandlers.push({ name, hasHandler: handler !== null });
        },
    },
    pushModal(_actor, _opts) {
        eventsLog.pushModalCount++;
        return { id: eventsLog.pushModalCount };
    },
    popModal(_grab) {
        eventsLog.popModalCount++;
    },
};

globalThis.global = { stage: { width: 2560, height: 1440 } };
globalThis.logError = (err, msg) => { throw new Error(`${msg}: ${err}`); };

const mockModules = {
    'gi://cairo': {
        default: {
            Operator: { CLEAR: 0, OVER: 2 },
            LineCap: { ROUND: 1 },
            LineJoin: { ROUND: 1 },
            LinearGradient: MockGradient,
            RadialGradient: MockGradient,
        },
    },
    'gi://Clutter': {
        default: {
            FixedLayout: class {},
            BinLayout: class {},
            Orientation: { HORIZONTAL: 0, VERTICAL: 1 },
            ActorAlign: { FILL: 0, START: 1, CENTER: 2, END: 3 },
            AnimationMode: { EASE_OUT_CUBIC: 1, EASE_IN_CUBIC: 2 },
            ModifierType: { SHIFT_MASK: 1, SUPER_MASK: 64, MOD4_MASK: 64 },
            EVENT_STOP: true,
            EVENT_PROPAGATE: false,
            KEY_Escape: 0xff1b,
            KEY_Return: 0xff0d,
            KEY_KP_Enter: 0xff8d,
            KEY_space: 0x20,
            KEY_Left: 0xff51,
            KEY_Up: 0xff52,
            KEY_Right: 0xff53,
            KEY_Down: 0xff54,
            KEY_Tab: 0xff09,
            KEY_ISO_Left_Tab: 0xfe20,
            KEY_Home: 0xff50,
            KEY_End: 0xff57,
            KEY_p: 0x70,
            KEY_P: 0x50,
            KEY_Display: 0x1008ff59,
        },
    },
    'gi://Gio': {
        default: {
            Cancellable: MockCancellable,
            DBusCallFlags: { NONE: 0 },
            IOErrorEnum: { CANCELLED: 19 },
            DBus: {
                session: {
                    call(name, path, iface, method, params, _replyType, _flags, _timeout, cancellable, cb) {
                        eventsLog.dbusCalls.push({ name, path, iface, method, params });
                        if (typeof cb === 'function') {
                            const conn = {
                                call_finish() {
                                    if (cancellable?.is_cancelled()) {
                                        const err = new Error('Cancelled');
                                        err.matches = () => true;
                                        throw err;
                                    }
                                    if (method === 'GetCurrentState')
                                        return { recursiveUnpack: () => nextDbusGetStateReply };
                                    return null;
                                },
                            };
                            cb(conn, {});
                        }
                    },
                },
            },
        },
    },
    'gi://GLib': {
        default: {
            Variant: class {
                constructor(sig, val) { this.signature = sig; this.value = val; }
            },
            Source: { remove: () => true },
            get_monotonic_time: () => Date.now() * 1000,
        },
    },
    'gi://Graphene': {
        default: {
            Point: class {
                constructor(p) { this.x = p.x; this.y = p.y; }
            },
        },
    },
    'gi://Meta': {
        default: {
            KeyBindingFlags: { NONE: 0 },
            KeyBindingAction: { NONE: 0 },
        },
    },
    'gi://Pango': {
        default: { EllipsizeMode: { END: 3 } },
    },
    'gi://Shell': {
        default: { ActionMode: { NORMAL: 1, SYSTEM_MODAL: 8 } },
    },
    'gi://St': {
        default: {
            Widget: MockActor,
            BoxLayout: MockActor,
            Label: MockActor,
            DrawingArea: MockDrawingArea,
        },
    },
    'resource:///org/gnome/shell/ui/main.js': mockMain,
    './displayMetrics.js': {
        getMonitorMetrics: () => ({ density: 1.25, stageScale: 1, taskbarHeight: 50 }),
        getMonitorWorkArea: (mon) => ({ x: mon.x, y: mon.y, width: mon.width, height: mon.height - 50, taskbarHeight: 50 }),
        getWorkAreaInsets: () => ({ top: 0, right: 0, bottom: 50, left: 0 }),
        clampRectToMonitor: (x, y, w, h, mon) => ({ x, y, width: w, height: h, monitor: mon }),
    },
    './glassShader.js': {
        createGlassBackdrop: (opts) => {
            const actor = new MockActor({ style_class: opts.styleClass });
            return { actor, updateGlass: () => {} };
        },
    },
    './i18n.js': {
        getThemeLang: () => 'en',
        t: (_lang, key) => `[${key}]`,
    },
};

globalThis.__AERO7_MOCKS__ = mockModules;

registerHooks({
    resolve(specifier, context, nextResolve) {
        if (Object.prototype.hasOwnProperty.call(mockModules, specifier))
            return { shortCircuit: true, url: `mock:${encodeURIComponent(specifier)}` };
        return nextResolve(specifier, context);
    },
    load(url, context, nextLoad) {
        if (url.startsWith('mock:')) {
            const spec = decodeURIComponent(url.slice(5));
            const keys = Object.keys(mockModules[spec]).filter(k => k !== 'default');
            const named = keys.map(k => `export const ${k} = __m[${JSON.stringify(k)}];`).join('\n');
            const def = Object.prototype.hasOwnProperty.call(mockModules[spec], 'default')
                ? 'export default __m.default;'
                : '';
            return {
                shortCircuit: true,
                format: 'module',
                source: `const __m = globalThis.__AERO7_MOCKS__[${JSON.stringify(spec)}];\n${def}\n${named}\n`,
            };
        }
        return nextLoad(url, context);
    },
});

const mod = await import(process.env.AERO7_TARGET_URL);
const {
    AeroDisplaySwitchFlyout,
    DISPLAY_MODES,
    computeFlyoutGeometry,
    parseDisplayConfigState,
    detectCurrentDisplayMode,
    buildApplyMonitorsConfigPayload,
} = mod;

// 1. Oracle Geometry 1:1 Parity (882x186 @ 125% centered at 839,603; 706x149 @ 100%)
const g125 = computeFlyoutGeometry({ x: 0, y: 0, width: 2560, height: 1440 }, { density: 1.25, stageScale: 1 });
assert.equal(g125.width, 882);
assert.equal(g125.height, 186);
assert.equal(g125.x, 839);
assert.equal(g125.y, 603);

const g100 = computeFlyoutGeometry({ x: 0, y: 0, width: 1920, height: 1080 }, { density: 1.0, stageScale: 1 });
assert.equal(g100.width, 706);
assert.equal(g100.height, 149);

// 2. Mutter DisplayConfig parsing, active-mode detection & payload building
const makeSingleState = () => [
    42,
    [[
        ['HDMI-A-1', 'DEL', 'U2720Q', '1234'],
        [['2560x1440@74.6', 2560, 1440, 74.6, 1.0, [1.0, 1.25], { 'is-current': true, 'is-preferred': true }]],
        { 'display-name': 'Dell 27' },
    ]],
    [[0, 0, 1.0, 0, true, [['HDMI-A-1', 'DEL', 'U2720Q', '1234']], {}]],
    { 'layout-mode': 1 },
];

const makeDualState = (logicalMonitors) => [
    77,
    [
        [
            ['eDP-1', 'AUO', 'Panel', '001'],
            [
                ['1920x1080@60', 1920, 1080, 60.0, 1.0, [1.0, 1.25], { 'is-current': true, 'is-preferred': true }],
                ['1280x720@60', 1280, 720, 60.0, 1.0, [1.0], {}],
            ],
            { 'is-builtin': true, 'display-name': 'Built-in' },
        ],
        [
            ['HDMI-A-1', 'DEL', 'External', '002'],
            [
                ['2560x1440@74.6', 2560, 1440, 74.6, 1.0, [1.0, 1.25], { 'is-preferred': true }],
                ['1920x1080@60', 1920, 1080, 60.0, 1.0, [1.0], { 'is-current': true }],
            ],
            { 'is-builtin': false, 'display-name': 'External' },
        ],
    ],
    logicalMonitors,
    { 'layout-mode': 1, 'supports-mirroring': true },
];

const parsedSingle = parseDisplayConfigState(makeSingleState());
assert.equal(parsedSingle.monitors.length, 1);
assert.equal(detectCurrentDisplayMode(parsedSingle), 'pc-only');
assert.equal(buildApplyMonitorsConfigPayload(parsedSingle, 'extend'), null);

const parsedExtend = parseDisplayConfigState(makeDualState([
    [0, 0, 1.0, 0, true, [['eDP-1', 'AUO', 'Panel', '001']], {}],
    [1920, 0, 1.0, 0, false, [['HDMI-A-1', 'DEL', 'External', '002']], {}],
]));
assert.equal(detectCurrentDisplayMode(parsedExtend), 'extend');

const parsedDup = parseDisplayConfigState(makeDualState([
    [0, 0, 1.0, 0, true, [['eDP-1', 'AUO', 'Panel', '001'], ['HDMI-A-1', 'DEL', 'External', '002']], {}],
]));
assert.equal(detectCurrentDisplayMode(parsedDup), 'duplicate');

const parsedProj = parseDisplayConfigState(makeDualState([
    [0, 0, 1.0, 0, true, [['HDMI-A-1', 'DEL', 'External', '002']], {}],
]));
assert.equal(detectCurrentDisplayMode(parsedProj), 'projector-only');

const parsedPc = parseDisplayConfigState(makeDualState([
    [0, 0, 1.0, 0, true, [['eDP-1', 'AUO', 'Panel', '001']], {}],
]));
assert.equal(detectCurrentDisplayMode(parsedPc), 'pc-only');

// Validate ApplyMonitorsConfig payloads for all 4 modes
const pPc = buildApplyMonitorsConfigPayload(parsedExtend, 'pc-only');
assert.equal(pPc.serial, 77);
assert.equal(pPc.logicalMonitors.length, 1);
assert.deepEqual(pPc.logicalMonitors[0].slice(0, 5), [0, 0, 1.0, 0, true]);
assert.equal(pPc.logicalMonitors[0][5][0][0], 'eDP-1');

const pProj = buildApplyMonitorsConfigPayload(parsedExtend, 'projector-only');
assert.equal(pProj.logicalMonitors.length, 1);
assert.deepEqual(pProj.logicalMonitors[0].slice(0, 5), [0, 0, 1.0, 0, true]);
assert.equal(pProj.logicalMonitors[0][5][0][0], 'HDMI-A-1');

const pDup = buildApplyMonitorsConfigPayload(parsedExtend, 'duplicate');
assert.equal(pDup.logicalMonitors.length, 1);
assert.equal(pDup.logicalMonitors[0][5].length, 2);
assert.equal(pDup.logicalMonitors[0][5][0][1], '1920x1080@60');
assert.equal(pDup.logicalMonitors[0][5][1][1], '1920x1080@60');

const pExt = buildApplyMonitorsConfigPayload(parsedPc, 'extend');
assert.equal(pExt.logicalMonitors.length, 2);
assert.equal(pExt.logicalMonitors[0][0], 0);
assert.equal(pExt.logicalMonitors[0][4], true);
assert.equal(pExt.logicalMonitors[1][0], 1920);
assert.equal(pExt.logicalMonitors[1][4], false);

// Rotated primary monitor (transform=1 -> 90 deg) places secondary at primary height (1080)
const parsedRotated = parseDisplayConfigState(makeDualState([
    [0, 0, 1.0, 1, true, [['eDP-1', 'AUO', 'Panel', '001']], {}],
]));
const pExtRot = buildApplyMonitorsConfigPayload(parsedRotated, 'extend');
assert.equal(pExtRot.logicalMonitors[1][0], 1080);

// 3. Full AeroDisplaySwitchFlyout Lifecycle (single monitor -> safe no-op; dual monitor -> full nav + D-Bus)
let winPEnabled = true;
const fakeSettings = {
    get_boolean: (k) => (k === 'enable-win-p-switcher' ? winPEnabled : k === 'enable-glass-transparency'),
    get_string: () => '#246BB2',
    get_double: () => 0.34,
    get_int: () => 10,
};

const flyout = new AeroDisplaySwitchFlyout(fakeSettings);
flyout.enable();
assert.ok(eventsLog.addedKeybindings.includes('display-switch-shortcut'));

// Single monitor open + repaint + safe no-op applySelected
nextDbusGetStateReply = makeSingleState();
flyout.open();
assert.equal(flyout.isOpen, true);
assert.equal(eventsLog.pushModalCount, 1);
assert.equal(flyout._statusHintLabel.text, '[winp.singleMonitorHint]');
for (const area of flyout._cardIcons)
    area.emit('repaint');
assert.equal(eventsLog.cairoDisposed, 4);

const singleApplied = flyout.applySelected();
assert.equal(singleApplied, false);
assert.equal(flyout.isOpen, false);
assert.equal(eventsLog.popModalCount, 1);
assert.equal(eventsLog.dbusCalls.filter(c => c.method === 'ApplyMonitorsConfig').length, 0);

// Dual monitor open (active = extend) + keyboard wrap + Escape cancel
mockMonitors = [
    { index: 0, x: 0, y: 0, width: 1920, height: 1080 },
    { index: 1, x: 1920, y: 0, width: 2560, height: 1440 },
];
nextDbusGetStateReply = makeDualState([
    [0, 0, 1.0, 0, true, [['eDP-1', 'AUO', 'Panel', '001']], {}],
    [1920, 0, 1.0, 0, false, [['HDMI-A-1', 'DEL', 'External', '002']], {}],
]);
flyout.open();
assert.equal(flyout._activeMode, 'extend');
assert.equal(flyout._selectedIndex, 2);
assert.ok(flyout._cards[2].has_style_class_name('active-mode'));
assert.ok(flyout._cards[2].has_style_class_name('selected'));
assert.equal(flyout._statusHintLabel.text, '[winp.hint]');

// Super+P / cycleNext wraps: 2 -> 3 -> 0 -> 1
flyout._overlay.emit('key-press-event', { get_key_symbol: () => 0x70, get_state: () => 64 });
assert.equal(flyout._selectedIndex, 3);
flyout.cycleNext();
assert.equal(flyout._selectedIndex, 0);
// Left arrow wraps backward: 0 -> 3
flyout._overlay.emit('key-press-event', { get_key_symbol: () => 0xff51, get_state: () => 0 });
assert.equal(flyout._selectedIndex, 3);
// Escape closes without applying
flyout._overlay.emit('key-press-event', { get_key_symbol: () => 0xff1b, get_state: () => 0 });
assert.equal(flyout.isOpen, false);
assert.equal(eventsLog.dbusCalls.filter(c => c.method === 'ApplyMonitorsConfig').length, 0);

// Re-open, navigate to 'duplicate' (index 1) via Shift+Tab, press Enter -> calls ApplyMonitorsConfig
flyout.toggle();
assert.equal(flyout.isOpen, true);
flyout._overlay.emit('key-press-event', { get_key_symbol: () => 0xff09, get_state: () => 1 });
assert.equal(flyout._selectedIndex, 1);
flyout._overlay.emit('key-press-event', { get_key_symbol: () => 0xff0d, get_state: () => 0 });
assert.equal(flyout.isOpen, false);

const applyCalls = eventsLog.dbusCalls.filter(c => c.method === 'ApplyMonitorsConfig');
assert.equal(applyCalls.length, 1);
assert.equal(applyCalls[0].params.signature, '(uua(iiduba(ssa{sv}))a{sv})');
assert.equal(applyCalls[0].params.value[0], 77);
assert.equal(applyCalls[0].params.value[2].length, 1);
assert.equal(applyCalls[0].params.value[2][0][5].length, 2);

// Re-open and press Space on already-active 'extend' -> closes cleanly without redundant D-Bus apply
flyout.open();
assert.equal(flyout._selectedIndex, 2);
flyout._overlay.emit('key-press-event', { get_key_symbol: () => 0x20, get_state: () => 0 });
assert.equal(flyout.isOpen, false);
assert.equal(eventsLog.dbusCalls.filter(c => c.method === 'ApplyMonitorsConfig').length, 1);

// Re-open and click outside panel -> backdrop closes flyout cleanly without applying
flyout.open();
flyout._overlay.emit('button-press-event', { get_source: () => flyout._overlay });
assert.equal(flyout.isOpen, false);
assert.equal(eventsLog.dbusCalls.filter(c => c.method === 'ApplyMonitorsConfig').length, 1);

// Re-open and click card 3 ('projector-only') -> applies projector-only and closes
flyout.open();
flyout._cards[3].emit('button-press-event', { get_button: () => 1 });
assert.equal(flyout.isOpen, false);
const applyCallsAfterClick = eventsLog.dbusCalls.filter(c => c.method === 'ApplyMonitorsConfig');
assert.equal(applyCallsAfterClick.length, 2);
assert.equal(applyCallsAfterClick[1].params.value[2][0][5][0][0], 'HDMI-A-1');

// Re-open, updateSettings() while open, then destroy() zero-leak teardown
flyout.open();
flyout.updateSettings();
assert.equal(flyout.isOpen, true);
flyout.destroy();
assert.equal(flyout.isOpen, false);
assert.equal(eventsLog.pushModalCount, eventsLog.popModalCount);
assert.ok(eventsLog.removedKeybindings.includes('display-switch-shortcut'));
assert.ok(eventsLog.customHandlers.some(h => h.name === 'switch-monitor' && h.hasHandler === false));
assert.equal(DISPLAY_MODES.length, 4);

console.log(JSON.stringify({ ok: true, pushModal: eventsLog.pushModalCount, popModal: eventsLog.popModalCount, applyCalls: applyCallsAfterClick.length }));
"""
        env = dict(os.environ)
        env["AERO7_TARGET_URL"] = module_url
        proc = subprocess.run(
            [node, "--input-type=module", "-"],
            input=harness,
            text=True,
            encoding="utf-8",
            capture_output=True,
            env=env,
            timeout=20,
        )
        self.assertEqual(
            proc.returncode,
            0,
            f"Node runtime verification of displaySwitchFlyout.js failed:\nSTDOUT:\n{proc.stdout}\nSTDERR:\n{proc.stderr}",
        )
        result = json.loads(proc.stdout.strip().splitlines()[-1])
        self.assertTrue(result.get("ok"))
        self.assertEqual(result["pushModal"], result["popModal"])
        self.assertEqual(result["applyCalls"], 2)


class TestM19TrackAContracts(unittest.TestCase):
    """Frozen Track M19-A contracts (`DWM-03`, `DWM-04`, `DWM-06`) from `docs/M19_DWM_SHORTCUTS_CONTRACT.md`."""

    def test_dwm03_maximize_unmaximize_size_change_contract(self) -> None:
        effects_src = _strip_js_comments(AERO_EFFECTS_JS.read_text(encoding="utf-8"))
        self.assertIn("size-change", effects_src)
        self.assertIn("Meta.SizeChange.MAXIMIZE", effects_src)
        self.assertIn("Meta.SizeChange.UNMAXIMIZE", effects_src)
        self.assertIn("EASE_OUT_CUBIC", effects_src)

        glass_src = _strip_js_comments(WINDOW_GLASS_JS.read_text(encoding="utf-8"))
        self.assertIn("export class AeroWindowGlassManager", glass_src)
        self.assertIsNotNone(_extract_method_body(glass_src, "enable"))
        self.assertIsNotNone(_extract_method_body(glass_src, "destroy"))
        self.assertRegex(glass_src, r"size-change|maximized|maximize")

    def test_dwm04_vertical_maximize_win_down_and_aero_home_contract(self) -> None:
        effects_src = _strip_js_comments(AERO_EFFECTS_JS.read_text(encoding="utf-8"))
        self.assertIsNotNone(
            _extract_method_body(effects_src, "toggleVerticalMaximize"),
            "AeroEffectsManager must export public method `toggleVerticalMaximize(win)`",
        )
        self.assertIsNotNone(
            _extract_method_body(effects_src, "triggerAeroHome"),
            "AeroEffectsManager must export public method `triggerAeroHome(activeWin)`",
        )
        self.assertIn("Meta.MaximizeFlags.VERTICAL", effects_src)
        self.assertIn("RESIZING_N", effects_src)
        self.assertIn("RESIZING_S", effects_src)
        self.assertIn("grab-op-begin", effects_src)
        self.assertIn("enable-vertical-maximize", effects_src)
        self.assertIn("setCustomKeybindingHandler", effects_src)
        self.assertIn("unmaximize", effects_src)

        destroy_body = _extract_method_body(effects_src, "destroy")
        self.assertIsNotNone(destroy_body)
        assert destroy_body is not None
        self.assertRegex(
            destroy_body,
            r"setCustomKeybindingHandler|restore.*unmaximize|unmaximize|_restore",
            "AeroEffectsManager.destroy() must restore default unmaximize keybinding handler",
        )

    def test_dwm06_aero_peek_win_space_and_minimized_preview_contract(self) -> None:
        peek_src = _strip_js_comments(AERO_PEEK_JS.read_text(encoding="utf-8"))
        for method in ("toggleKeyboardPeek", "startDesktopPeek", "endDesktopPeek", "endAeroPeek", "destroy"):
            self.assertIsNotNone(
                _extract_method_body(peek_src, method),
                f"AeroPeekManager missing frozen public method `{method}()`",
            )
        self.assertIn("minimized", peek_src)


class TestM19TrackBContracts(unittest.TestCase):
    """Frozen Track M19-B contracts (`DWM-07`, `DWM-08`, `DWM-10`) from `docs/M19_DWM_SHORTCUTS_CONTRACT.md`."""

    def test_dwm07_flip3d_hold_release_and_sticky_shortcut_contract(self) -> None:
        flip_src = _strip_js_comments(FLIP3D_JS.read_text(encoding="utf-8"))
        self.assertRegex(
            flip_src,
            r"(?m)^\s+open\s*\([^)]+\)\s*\{",
            "AeroFlip3D.open() must accept stickyMode parameter (defaulting to hold-release)",
        )
        self.assertIn("flip3d-sticky-shortcut", flip_src)
        self.assertIn("key-release-event", flip_src)
        self.assertIn("KEY_Super_L", flip_src)
        self.assertIn("KEY_Super_R", flip_src)
        self.assertIn("removeKeybinding", flip_src)

    def test_dwm08_alt_esc_instant_zorder_cycling_contract(self) -> None:
        alt_src = _strip_js_comments(ALTTAB_JS.read_text(encoding="utf-8"))
        self.assertIn("cycle-windows", alt_src)
        self.assertIn("cycle-windows-backward", alt_src)
        self.assertIn("setCustomKeybindingHandler", alt_src)
        destroy_body = _extract_method_body(alt_src, "destroy")
        self.assertIsNotNone(destroy_body)
        assert destroy_body is not None
        self.assertRegex(destroy_body, r"_restore|setCustomKeybindingHandler")

    def test_dwm10_win7_shortcuts_bus_and_symmetric_destroy_contract(self) -> None:
        self.assertTrue(WIN7_SHORTCUTS_JS.is_file(), "Missing src/extension/modules/win7Shortcuts.js")
        src = _strip_js_comments(WIN7_SHORTCUTS_JS.read_text(encoding="utf-8"))

        self.assertIn("export class AeroWin7Shortcuts", src)
        for method in ("constructor", "enable", "updateSettings", "destroy"):
            self.assertIsNotNone(
                _extract_method_body(src, method),
                f"AeroWin7Shortcuts missing frozen public method `{method}()`",
            )

        # Frozen GSettings keys consumed by AeroWin7Shortcuts
        for key in (
            "enable-win7-shortcuts",
            "show-desktop-shortcut",
            "minimize-all-shortcut",
            "restore-all-shortcut",
            "aero-home-shortcut",
            "taskbar-cycle-shortcut",
            "tray-focus-shortcut",
            "system-props-shortcut",
            "gadgets-front-shortcut",
            "aero-peek-shortcut",
            "taskbar-slot-shift-",
            "taskbar-slot-alt-",
        ):
            self.assertIn(key, src, f"win7Shortcuts.js missing frozen key '{key}'")

        # GNOME 49 native custom keybinding takeovers for Win+1..9 and Win+Ctrl+1..9
        self.assertIn("setCustomKeybindingHandler", src)
        self.assertIn("switch-to-application-", src)
        self.assertIn("open-new-window-application-", src)

        # Frozen callbacks contract
        for cb in (
            "toggleShowDesktop",
            "activateTaskSlot",
            "cycleTaskbarPreview",
            "focusSystemTray",
            "triggerAeroHome",
            "startDesktopPeek",
            "endDesktopPeek",
            "launchAeroBin",
        ):
            self.assertIn(cb, src, f"win7Shortcuts.js missing frozen callback '{cb}'")

        # Symmetric cleanup in destroy()
        self.assertIn("addKeybinding", src)
        self.assertIn("removeKeybinding", src)
        destroy_body = _extract_method_body(src, "destroy")
        self.assertIsNotNone(destroy_body)
        assert destroy_body is not None
        self.assertRegex(
            destroy_body,
            r"removeKeybinding|_unbind|_remove|_restore|setCustomKeybindingHandler",
            "AeroWin7Shortcuts.destroy() must tear down keybindings and restore custom handlers",
        )

        # Every static addKeybinding('key', ...) literal must exist in gschema.xml
        schema_keys = {el.attrib["name"] for el in ET.parse(SCHEMA_XML).getroot().find("schema").findall("key")}
        for m in re.finditer(r"addKeybinding\s*\(\s*['\"]([a-z0-9-]+)['\"]", src):
            self.assertIn(m.group(1), schema_keys, f"win7Shortcuts.js references unknown schema key '{m.group(1)}'")


if __name__ == "__main__":
    unittest.main()
