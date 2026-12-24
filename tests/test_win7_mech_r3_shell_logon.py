#!/usr/bin/env python3
"""
Track 2 Round-3 Regression & Behavioral Test Suite:
GNOME Shell P0 Crash Fix, Shell Mechanisms & LogonUI 98% Parity.

Covers ALL 12 verified fixes & mechanisms:
  1. P0 crash fix (`aeroEffects.js`) + repo-wide constructor field-before-init static guard
  2. Aero Shake MRU stack integrity, gadget/non-minimizable exclusion, merge, unmanaged pruning, reverse restore & active raise
  3. OpaqueBlend solid bezels (`0.99`/`0.92`), Win7 silver-white matte substrates (`0.84,0.87,0.91` & `0.76,0.80,0.85`),
     both `AeroWindowGlassShaderEffect` `opaqueMode` constructor sites, and lazy `Shell.BlurEffect` attach/detach
  4. Desktop Live Trash fallback (`Trash/files` monitor & count) + `Empty Recycle Bin` disabled gating
  5. Desktop inline `St.Entry` label rename (`Enter`/`Esc`/focus-out + off-screen modal fallback) & auto-rename on New Folder/Text
  6. External Drag-and-Drop onto Desktop (`Main.xdndHandler`/`Meta.Dnd` + `DropFilesOnDesktop(as,i,i)->b` on `org.aero7.ShellBridge`)
  7. Start Menu `All Programs` 400ms hover auto-expand + Right-Pane Places button-3 context menus + `--select` in `_openAppFileLocation`
  8. Show Desktop sliver button-3 context menu on primary & secondary bars (`Show desktop` + checkable `Peek at desktop` -> `enable-aero-peek`)
  9. LogonUI wrong-password `Return`/`KP_Enter`/`space`/`Escape` dismissal at dialog `captured-event` AND `handleAuthPromptKeyPress`
 10. LogonUI async PAM `'prompted'` focus & caret blink race fix (`_refocusEntryOnPrompt` + idle fallback + Caps Lock balloon sync)
 11. LogonUI authentic Win7 error message mapping (`mapLogonAuthErrorMessage`) preserving account-policy messages
 12. LogonUI multi-monitor hotplug `bgGroup` Z-order guard (`Layout.MonitorConstraint`, GDM fallback origin subtraction, `bgGroup::child-added`)

Pure Python standard library `unittest` (with optional Node.js ESM runtime behavioral tests when `node` is installed).
"""

from __future__ import annotations

import json
import re
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]
EXT_DIR = REPO_ROOT / "src" / "extension"
EXT_MODS = EXT_DIR / "modules"
EXT_SHARED = EXT_MODS / "shared"
LOGON_DIR = REPO_ROOT / "src" / "logon"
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


def _extract_brace_block(text: str, open_brace_idx: int) -> tuple[str, int]:
    """Return (block_including_braces, end_idx_exclusive) respecting strings/comments."""
    n = len(text)
    depth = 0
    in_str: str | None = None
    i = open_brace_idx
    while i < n:
        ch = text[i]
        nxt = text[i + 1] if i + 1 < n else ""
        if in_str is not None:
            if ch == "\\" and i + 1 < n:
                i += 2
                continue
            if ch == in_str:
                in_str = None
            i += 1
            continue
        if ch in ("'", '"', "`"):
            in_str = ch
            i += 1
            continue
        if ch == "/" and nxt == "/":
            i += 2
            while i < n and text[i] != "\n":
                i += 1
            continue
        if ch == "/" and nxt == "*":
            i += 2
            while i < n:
                if text[i] == "*" and i + 1 < n and text[i + 1] == "/":
                    i += 2
                    break
                i += 1
            continue
        if ch == "{":
            depth += 1
        elif ch == "}":
            depth -= 1
            if depth == 0:
                return text[open_brace_idx : i + 1], i + 1
        i += 1
    return text[open_brace_idx:], n


def _extract_lang_block(i18n_src: str, lang: str) -> dict[str, str]:
    pattern = re.compile(rf"'{re.escape(lang)}'\s*:\s*\{{")
    m = pattern.search(i18n_src)
    if not m:
        raise AssertionError(f"Language block '{lang}' not found in i18n.js")
    block, _ = _extract_brace_block(i18n_src, m.end() - 1)
    entries: dict[str, str] = {}
    for km in re.finditer(r"'([^']+)'\s*:\s*'((?:\\.|[^'\\])*)'", block):
        entries[km.group(1)] = km.group(2)
    return entries


def _run_node_eval(js_code: str) -> str:
    node = shutil.which("node")
    if not node:
        raise unittest.SkipTest("node binary not available for runtime harness")
    with tempfile.TemporaryDirectory() as td:
        script_path = Path(td) / "harness.mjs"
        script_path.write_text(js_code, encoding="utf-8", newline="\n")
        proc = subprocess.run(
            [node, str(script_path)],
            cwd=str(REPO_ROOT),
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=20,
        )
        if proc.returncode != 0:
            raise AssertionError(
                f"Node harness failed (rc={proc.returncode}):\nSTDOUT:\n{proc.stdout}\nSTDERR:\n{proc.stderr}"
            )
        return proc.stdout.strip()


class TestWin7MechR3ShellAndLogon(unittest.TestCase):
    """Comprehensive verification of all 12 Round-3 GNOME Shell & LogonUI fixes."""

    def test_00_syntax_lf_css_and_i18n_parity(self) -> None:
        proc = subprocess.run(
            [sys.executable, str(JS_OUTLINE), "--check"],
            cwd=str(REPO_ROOT),
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
        )
        self.assertEqual(proc.returncode, 0, f"js_outline.py --check failed:\n{proc.stdout}\n{proc.stderr}")

        touched = [
            EXT_DIR / "extension.js",
            EXT_DIR / "stylesheet.css",
            EXT_MODS / "aeroEffects.js",
            EXT_MODS / "glassShader.js",
            EXT_MODS / "windowGlass.js",
            EXT_MODS / "desktopIcons.js",
            EXT_MODS / "startMenu.js",
            EXT_MODS / "taskbar.js",
            EXT_MODS / "i18n.js",
            EXT_SHARED / "taskbarJumpList.js",
            EXT_SHARED / "windowBridgeDbus.js",
            LOGON_DIR / "logonCore.js",
            LOGON_DIR / "logonAuthPrompt.js",
            LOGON_DIR / "logonSprites.js",
        ]
        for path in touched:
            raw = path.read_bytes()
            self.assertNotIn(b"\r\n", raw, f"{path.relative_to(REPO_ROOT).as_posix()} must use pure Unix LF")

        # Verify pure 9pt base & single box-shadow on newly added inline rename CSS rule
        css = (EXT_DIR / "stylesheet.css").read_text(encoding="utf-8")
        m = re.search(r"\.aero7-desktop-inline-rename-entry\s*\{([^}]*)\}", css, re.DOTALL)
        self.assertIsNotNone(m, "Missing .aero7-desktop-inline-rename-entry rule in stylesheet.css")
        body = m.group(1)
        self.assertIn("font-size: 9pt;", body)
        for bs_m in re.finditer(r"box-shadow\s*:\s*([^;]+);", body):
            bs_val = re.sub(r"rgba?\([^)]*\)", "COLOR", bs_m.group(1))
            self.assertNotIn(",", bs_val, f"St CSS must use single box-shadow: {bs_m.group(0)}")

        # Verify 100% 5-language & {placeholder} parity across i18n.js
        i18n_src = (EXT_MODS / "i18n.js").read_text(encoding="utf-8")
        dicts = {lang: _extract_lang_block(i18n_src, lang) for lang in LANGS}
        base_keys = set(dicts["en"].keys())
        for req_key in ("start.ctxManage", "taskbar.showDesktopAction", "taskbar.peekAtDesktop"):
            self.assertIn(req_key, base_keys, f"Missing required i18n key {req_key}")
        for lang in LANGS:
            self.assertEqual(
                set(dicts[lang].keys()),
                base_keys,
                f"i18n key mismatch in locale '{lang}'",
            )
            for key, en_val in dicts["en"].items():
                en_ph = sorted(re.findall(r"\{[A-Za-z0-9_]+\}", en_val))
                loc_ph = sorted(re.findall(r"\{[A-Za-z0-9_]+\}", dicts[lang][key]))
                self.assertEqual(loc_ph, en_ph, f"Placeholder mismatch for {lang}.{key}: {loc_ph} != {en_ph}")

    def test_01_static_guard_no_constructor_field_used_before_init(self) -> None:
        """Fix #1: No constructor/_init in src/extension/ or src/logon/ may dereference this._foo.* before assigning this._foo = ..."""
        violations: list[str] = []
        ctor_re = re.compile(r"^[ \t]*(?:constructor|_init)\s*\([^)]*\)\s*\{", re.MULTILINE)

        for root in (EXT_DIR, LOGON_DIR):
            for js_path in sorted(root.rglob("*.js")):
                raw = js_path.read_text(encoding="utf-8")
                cleaned = _strip_js_comments(raw)
                for m in ctor_re.finditer(cleaned):
                    open_brace = m.end() - 1
                    block, _ = _extract_brace_block(cleaned, open_brace)
                    # Track synchronous top-level lines inside constructor (skip nested arrow/function bodies)
                    lines = block.splitlines()
                    assigned: set[str] = set()
                    # Pre-scan all assignments made directly in constructor block
                    all_assigned = set(re.findall(r"\bthis\.(_[A-Za-z0-9_]+)\s*=(?!=)", block))
                    brace_depth = 0
                    for idx, line in enumerate(lines):
                        # Only check synchronous constructor body (depth == 1)
                        if brace_depth == 1:
                            for u in re.finditer(r"\bthis\.(_[A-Za-z0-9_]+)\s*(?:\.|\[)", line):
                                field = u.group(1)
                                tail = line[u.end(1) :].lstrip()
                                if tail.startswith("?."):
                                    continue
                                # Ignore assignment targets like this._foo[k] = ... if already assigned, or flag if never yet assigned
                                if field not in assigned and field in all_assigned:
                                    # Make sure it's not assigned earlier on the exact same line
                                    prefix = line[: u.start()]
                                    if not re.search(rf"\bthis\.{re.escape(field)}\s*=(?!=)", prefix):
                                        rel = js_path.relative_to(REPO_ROOT).as_posix()
                                        violations.append(f"{rel}: this.{field} used before init -> {line.strip()}")
                            for a in re.finditer(r"\bthis\.(_[A-Za-z0-9_]+)\s*=(?!=)", line):
                                assigned.add(a.group(1))
                        brace_depth += line.count("{") - line.count("}")

        self.assertEqual(violations, [], "Constructor field-before-init bugs detected:\n" + "\n".join(violations))

        # Explicitly verify aeroEffects.js constructor no longer has premature _animState.clear()
        aero_src = _strip_js_comments((EXT_MODS / "aeroEffects.js").read_text(encoding="utf-8"))
        ctor_m = re.search(r"constructor\s*\([^)]*\)\s*\{", aero_src)
        self.assertIsNotNone(ctor_m)
        ctor_block, _ = _extract_brace_block(aero_src, ctor_m.end() - 1)
        self.assertNotIn("this._animState.clear()", ctor_block)
        self.assertIn("this._animState = new Map()", ctor_block)

    def test_02_aero_shake_mru_stack_integrity_static_and_runtime(self) -> None:
        """Fix #2: Aero Shake MRU snapshot, gadget/non-minimizable exclusion, merge, unmanaged prune, reverse restore & raise."""
        src = _strip_js_comments((EXT_MODS / "aeroEffects.js").read_text(encoding="utf-8"))
        self.assertIn("get_tab_list", src)
        self.assertIn("can_minimize", src)
        self.assertIn("[aero7-gadget-float]", src)
        self.assertIn("'unmanaged'", src)
        self.assertIn(".reverse()", src)
        self.assertIn("activeWin.raise()", src)
        self.assertIn("Main.activateWindow(activeWin)", src)

        # Live Node.js runtime behavioral test on AeroEffectsManager._triggerAeroShake!
        aero_path = (EXT_MODS / "aeroEffects.js").read_text(encoding="utf-8")
        # Strip GI / Shell imports and evaluate AeroEffectsManager with realistic stubs
        stripped = re.sub(r"^import\s+.*?;\s*$", "", aero_path, flags=re.MULTILINE)
        stripped = stripped.replace("export class AeroEffectsManager", "class AeroEffectsManager")
        js = f"""
const Meta = {{ WindowType: {{ NORMAL: 0, DIALOG: 1 }}, TabList: {{ NORMAL: 0 }}, GrabOp: {{ MOVING: 1, RESIZING_N: 2, RESIZING_S: 3 }}, SizeChange: {{ MAXIMIZE: 0, UNMAXIMIZE: 1 }} }};
const Clutter = {{ AnimationMode: {{ EASE_OUT_CUBIC: 1, EASE_IN_CUBIC: 2 }} }};
const GLib = {{
  PRIORITY_DEFAULT: 0, PRIORITY_DEFAULT_IDLE: 0, SOURCE_REMOVE: false, SOURCE_CONTINUE: true,
  idle_add: (_p, fn) => {{ fn(); return 1; }},
  Source: {{ remove: () => {{}} }},
  get_monotonic_time: () => 1000000,
}};
const Graphene = {{ Point: class {{ constructor(o) {{ Object.assign(this, o); }} }} }};
const Shell = {{ ActionMode: {{ NORMAL: 1 }} }};
const St = {{ Widget: class {{}} }};
const actions = [];
const Main = {{ activateWindow: (w) => actions.push(['activate', w.name]) }};
const getMonitorByIndex = () => null;
const getMonitorMetrics = () => ({{ stageScale: 1, density: 1 }});

function makeWin(name, opts = {{}}) {{
  const handlers = new Map();
  let nextId = 1;
  return {{
    name,
    minimized: Boolean(opts.minimized),
    skip_taskbar: Boolean(opts.skip_taskbar),
    _canMin: opts.canMinimize !== false,
    _title: opts.title ?? name,
    _type: opts.type ?? Meta.WindowType.NORMAL,
    _below: Boolean(opts.below),
    is_below() {{ return this._below; }},
    get_title() {{ return this._title; }},
    get_window_type() {{ return this._type; }},
    can_minimize() {{ return this._canMin; }},
    get_workspace() {{ return ws; }},
    get_compositor_private() {{ return {{}}; }},
    minimize() {{ this.minimized = true; actions.push(['min', this.name]); }},
    unminimize() {{ this.minimized = false; actions.push(['unmin', this.name]); }},
    raise() {{ actions.push(['raise', this.name]); }},
    connect(sig, fn) {{ const id = nextId++; handlers.set(id, [sig, fn]); return id; }},
    disconnect(id) {{ handlers.delete(id); }},
    emit(sig) {{ for (const [s, fn] of [...handlers.values()]) if (s === sig) fn(); }},
  }};
}}

const active = makeWin('Active');
const w1 = makeWin('Win1');
const w2 = makeWin('Win2');
const w3 = makeWin('Win3');
const noMin = makeWin('NoMin', {{ canMinimize: false }});
const gadget = makeWin('ClockGadget', {{ title: 'Clock [aero7-gadget-float]' }});

let wsList = [active, w1, w2, noMin, gadget];
let mruList = [active, w2, w1, noMin, gadget]; // w2 more recent than w1
const ws = {{ list_windows: () => [...wsList] }};
globalThis.global = {{
  display: {{ get_tab_list: () => [...mruList] }},
  workspace_manager: {{ get_active_workspace: () => ws }},
  get_current_time: () => 42,
}};

{stripped}

const mgr = new AeroEffectsManager({{ get_boolean: () => true }});
// Shake #1: minimizes w2, w1 (MRU order); skips NoMin & floating gadget
mgr._triggerAeroShake(active);
if (noMin.minimized || gadget.minimized) throw new Error('Excluded windows were minimized');
if (!w1.minimized || !w2.minimized) throw new Error('Expected w1 and w2 minimized');
if (mgr._shakeMinimized.map(w => w.name).join(',') !== 'Win2,Win1')
  throw new Error('Unexpected MRU stack: ' + mgr._shakeMinimized.map(w => w.name).join(','));

// New window w3 opens after shake #1; Shake #2 must MERGE w3 with [Win2, Win1], NOT overwrite!
wsList.push(w3);
mruList = [active, w3, w2, w1, noMin, gadget];
mgr._triggerAeroShake(active);
if (!w3.minimized) throw new Error('Expected w3 minimized on second shake');
if (mgr._shakeMinimized.map(w => w.name).join(',') !== 'Win3,Win2,Win1')
  throw new Error('Stack lost prior windows on merge: ' + mgr._shakeMinimized.map(w => w.name).join(','));

// Prune Win2 via unmanaged signal
wsList = wsList.filter(w => w !== w2);
mruList = mruList.filter(w => w !== w2);
w2.emit('unmanaged');
if (mgr._shakeMinimized.map(w => w.name).join(',') !== 'Win3,Win1')
  throw new Error('Unmanaged window not pruned: ' + mgr._shakeMinimized.map(w => w.name).join(','));

// Shake #3 (all others minimized): restores in REVERSE MRU order (Win1 then Win3) and raises/activates Active on top!
actions.length = 0;
mgr._triggerAeroShake(active);
const unminOrder = actions.filter(a => a[0] === 'unmin').map(a => a[1]);
if (unminOrder.join(',') !== 'Win1,Win3')
  throw new Error('Wrong reverse restore order: ' + unminOrder.join(','));
const lastRaiseIdx = actions.findIndex(a => a[0] === 'raise' && a[1] === 'Active');
const lastActIdx = actions.findIndex(a => a[0] === 'activate' && a[1] === 'Active');
if (lastRaiseIdx < 0 || lastActIdx < 0)
  throw new Error('Active window was not raised/activated on top: ' + JSON.stringify(actions));
console.log('AERO_SHAKE_OK');
"""
        out = _run_node_eval(js)
        self.assertEqual(out, "AERO_SHAKE_OK")

    def test_03_opaque_blend_parity_and_lazy_shell_blur(self) -> None:
        """Fix #3: Solid opaque bezels (0.99/0.92), bright Win7 silver-white matte base, both opaqueMode ctors, lazy Shell.BlurEffect."""
        wg_src = _strip_js_comments((EXT_MODS / "windowGlass.js").read_text(encoding="utf-8"))
        gs_src = _strip_js_comments((EXT_MODS / "glassShader.js").read_text(encoding="utf-8"))

        # windowGlass.js: solid opaque active (0.99) / inactive (0.92) bezel CSS when !transparent
        self.assertIn("if (!transparent)", wg_src)
        self.assertIn("rgbToCss(opaqueActiveRgb, 0.99)", wg_src)
        self.assertIn("rgbToCss(opaqueInactiveRgb, 0.92)", wg_src)

        # BOTH AeroWindowGlassShaderEffect constructor sites pass opaqueMode: !this._cfg.transparent
        ctor_sites = list(re.finditer(r"new\s+AeroWindowGlassShaderEffect\s*\(\s*\{", wg_src))
        self.assertEqual(len(ctor_sites), 2, "Expected exactly 2 AeroWindowGlassShaderEffect constructor sites in windowGlass.js")
        for m in ctor_sites:
            block, _ = _extract_brace_block(wg_src, m.end() - 1)
            self.assertIn("opaqueMode: !this._cfg.transparent", block)

        # glassShader.js: bright frosted silver-white base instead of dark slate 0.32 / 0.36
        self.assertIn("vec3(0.76, 0.80, 0.85)", gs_src)
        self.assertIn("vec3(0.84, 0.87, 0.91)", gs_src)
        self.assertNotIn(": vec3(0.32)", gs_src)
        self.assertNotIn(": vec3(0.36)", gs_src)

        # glassShader.js: lazy Shell.BlurEffect attach/detach in createGlassBackdrop
        fn_m = re.search(r"export function createGlassBackdrop\s*\([^)]*\)\s*\{", gs_src)
        self.assertIsNotNone(fn_m)
        fn_block, _ = _extract_brace_block(gs_src, fn_m.end() - 1)
        self.assertIn("let blurEffect = null;", fn_block)
        self.assertIn("if (initEffBlur > 0)", fn_block)
        self.assertIn("blurLayer.remove_effect(blurEffect)", fn_block)
        self.assertIn("get blurEffect()", fn_block)

        # Runtime check: createGlassBackdrop booted in opaque mode creates ZERO Shell.BlurEffect,
        # lazily attaches when switched to transparent, and detaches when switched back to opaque!
        fn_snippet = gs_src[fn_m.start() : fn_m.end() - 1] + fn_block
        fn_snippet = fn_snippet.replace("export function ", "function ")
        js = f"""
let blurCtors = 0;
class MockEffect {{
  constructor(o = {{}}) {{ Object.assign(this, o); this.enabled = true; }}
  updateParams() {{}}
  invalidateMetrics() {{}}
  destroy() {{}}
}}
const Clutter = {{ BinLayout: class {{}}, FixedLayout: class {{}}, Clone: class {{}} }};
const St = {{
  Widget: class {{
    constructor(o = {{}}) {{ Object.assign(this, o); this._effects = []; this._handlers = []; }}
    is_finalized() {{ return false; }}
    add_child() {{}}
    add_effect_with_name(name, fx) {{ this._effects.push([name, fx]); }}
    remove_effect(fx) {{ this._effects = this._effects.filter(([, e]) => e !== fx); }}
    clear_effects() {{ this._effects = []; }}
    connect(sig, fn) {{ this._handlers.push([sig, fn]); }}
    destroy() {{}}
  }},
}};
const Shell = {{
  BlurMode: {{ BACKGROUND: 1, ACTOR: 0 }},
  BlurEffect: class extends MockEffect {{ constructor(o) {{ super(o); blurCtors++; }} }},
}};
class AeroGlassShaderEffect extends MockEffect {{}}
const hexToRgbNormalized = () => [0.2, 0.4, 0.7];
const rgbToCss = () => 'rgba(51, 102, 178, 0.96)';

{fn_snippet}

// Booted in opaque mode: ZERO Shell.BlurEffect instantiated or attached!
const bd = createGlassBackdrop({{ transparent: false, blurRadius: 12 }});
if (blurCtors !== 0 || bd.blurEffect !== null)
  throw new Error('Opaque boot must not attach Shell.BlurEffect');
if (bd.blurLayer._effects.map(([n]) => n).join(',') !== 'aero7-glass-shader')
  throw new Error('Unexpected effects in opaque mode: ' + bd.blurLayer._effects.map(([n]) => n).join(','));

// Switch to transparent: lazily attaches Shell.BlurEffect BEFORE shader in strict [blur, shader] order!
bd.updateGlass({{ transparent: true }});
if (blurCtors !== 1 || bd.blurEffect === null)
  throw new Error('Transparent switch must lazily attach Shell.BlurEffect');
if (bd.blurLayer._effects.map(([n]) => n).join(',') !== 'aero7-bg-blur,aero7-glass-shader')
  throw new Error('Wrong pipeline order after lazy attach: ' + bd.blurLayer._effects.map(([n]) => n).join(','));

// Switch back to opaque: detaches Shell.BlurEffect completely!
bd.updateGlass({{ transparent: false }});
if (bd.blurEffect !== null)
  throw new Error('Opaque switch must detach Shell.BlurEffect');
if (bd.blurLayer._effects.map(([n]) => n).join(',') !== 'aero7-glass-shader')
  throw new Error('Blur not detached after opaque switch: ' + bd.blurLayer._effects.map(([n]) => n).join(','));
console.log('LAZY_BLUR_OK');
"""
        self.assertEqual(_run_node_eval(js), "LAZY_BLUR_OK")

    def test_04_desktop_live_trash_fallback_and_empty_gating(self) -> None:
        """Fix #4: Secondary Gio.FileMonitor + fallback count on Trash/files and disabled Empty Recycle Bin when empty."""
        src = _strip_js_comments((EXT_MODS / "desktopIcons.js").read_text(encoding="utf-8"))
        self.assertIn("this._trashFsMonitor = null;", src)
        self.assertIn("GLib.get_user_data_dir()", src)
        self.assertRegex(src, r"'Trash'\s*,\s*'files'")
        self.assertIn("this._trashFsMonitor = trashFsFile.monitor_directory(", src)
        self.assertIn("this._trashFsMonitor.cancel()", src)

        # Fallback inside _countTrashItemsAsync
        cnt_m = re.search(r"async\s+_countTrashItemsAsync\s*\([^)]*\)\s*\{", src)
        self.assertIsNotNone(cnt_m)
        cnt_block, _ = _extract_brace_block(src, cnt_m.end() - 1)
        self.assertIn("trash:///", cnt_block)
        self.assertIn("this._trashFilesDirPath", cnt_block)

        # Empty Recycle Bin disabled when _trashCount === 0
        ctx_m = re.search(r"_openIconContextMenu\s*\([^)]*\)\s*\{", src)
        self.assertIsNotNone(ctx_m)
        ctx_block, _ = _extract_brace_block(src, ctx_m.end() - 1)
        self.assertRegex(ctx_block, r"desktop\.emptyTrash[\s\S]{0,120}disabled:\s*this\._trashCount\s*===\s*0")

    def test_05_desktop_inline_rename_and_new_item_auto_rename(self) -> None:
        """Fix #5: Inline St.Entry rename over tile label (Enter/Esc/focus-out + modal fallback) & auto-rename on New Folder/Text."""
        src = _strip_js_comments((EXT_MODS / "desktopIcons.js").read_text(encoding="utf-8"))

        # Inline rename method & lifecycle
        in_m = re.search(r"_startInlineRename\s*\([^)]*\)\s*\{", src)
        self.assertIsNotNone(in_m, "Missing _startInlineRename() in desktopIcons.js")
        in_block, _ = _extract_brace_block(src, in_m.end() - 1)
        self.assertIn("new St.Entry(", in_block)
        self.assertIn("aero7-desktop-inline-rename-entry", in_block)
        self.assertIn("this._openRenameDialog(item)", in_block)  # off-screen modal fallback
        self.assertIn("KEY_Escape", in_block)
        self.assertIn("KEY_Return", in_block)
        self.assertIn("'activate'", in_block)
        self.assertIn("'key-focus-out'", in_block)
        self.assertIn("finishInline(true)", in_block)
        self.assertIn("finishInline(false)", in_block)

        # Auto-rename triggered after _createNewDesktopItemAsync refreshes
        new_m = re.search(r"async\s+_createNewDesktopItemAsync\s*\([^)]*\)\s*\{", src)
        self.assertIsNotNone(new_m)
        new_block, _ = _extract_brace_block(src, new_m.end() - 1)
        self.assertIn("this._pendingRenameItemId = newId", new_block)

        apply_m = re.search(r"_applyScannedItems\s*\([^)]*\)\s*\{", src)
        self.assertIsNotNone(apply_m)
        apply_block, _ = _extract_brace_block(src, apply_m.end() - 1)
        self.assertIn("this._pendingRenameItemId", apply_block)
        self.assertIn("this._startInlineRename(pendingItem)", apply_block)

    def test_06_external_dnd_onto_desktop_and_shell_bridge_dbus(self) -> None:
        """Fix #6: Main.xdndHandler / Meta.Dnd drop target on desktop layer + DropFilesOnDesktop(as,i,i)->b on ShellBridge."""
        di_src = _strip_js_comments((EXT_MODS / "desktopIcons.js").read_text(encoding="utf-8"))
        br_src = _strip_js_comments((EXT_SHARED / "windowBridgeDbus.js").read_text(encoding="utf-8"))
        ext_src = _strip_js_comments((EXT_DIR / "extension.js").read_text(encoding="utf-8"))

        # Desktop layer XDND + Meta.Dnd + text/uri-list handling
        self.assertIn("Main.xdndHandler", di_src)
        self.assertIn("this._layer._delegate = this._createDesktopDropDelegate()", di_src)
        self.assertIn("handleDragOver:", di_src)
        self.assertIn("acceptDrop:", di_src)
        self.assertIn("Meta.SelectionType.SELECTION_DND", di_src)
        self.assertIn("'text/uri-list'", di_src)
        self.assertIn("'dnd-drop'", di_src)
        self.assertIn("handleExternalUriDrop(", di_src)

        # ShellBridge D-Bus interface XML + implementation
        self.assertIn('<method name="DropFilesOnDesktop">', br_src)
        self.assertRegex(br_src, r'name="uris"\s+type="as"\s+direction="in"')
        self.assertRegex(br_src, r'name="x"\s+type="i"\s+direction="in"')
        self.assertRegex(br_src, r'name="y"\s+type="i"\s+direction="in"')
        self.assertRegex(br_src, r'name="ok"\s+type="b"\s+direction="out"')
        self.assertIn("DropFilesOnDesktop: (uris, x, y) =>", br_src)
        self.assertIn("_handleDropFilesOnDesktop(uris, x, y)", br_src)

        # Extension wires bridge callback to desktopIcons.handleExternalUriDrop in BOTH _ensureDesktopManagers & enable
        self.assertGreaterEqual(ext_src.count("handleExternalUriDrop"), 2)

        # Runtime check of AeroShellWindowBridge._handleDropFilesOnDesktop validation & forwarding
        stripped = re.sub(r"^import\s+.*?;\s*$", "", br_src, flags=re.MULTILINE)
        stripped = stripped.replace("export const ", "const ").replace("export class ", "class ")
        js = f"""
const Gio = {{ BusType: {{ SESSION: 0 }}, BusNameOwnerFlags: {{ ALLOW_REPLACEMENT: 1, REPLACE: 2 }} }};
const Meta = {{ WindowType: {{ DESKTOP: 1, DOCK: 2, NORMAL: 0, DIALOG: 3 }} }};
const Shell = {{}};
{stripped}
let got = null;
const bridge = new AeroShellWindowBridge(null, null, (uris, x, y) => {{ got = {{ uris, x, y }}; return true; }});
bridge._enabled = true;
if (bridge._handleDropFilesOnDesktop([], 10, 20) !== false) throw new Error('Empty uris should return false');
const ok = bridge._handleDropFilesOnDesktop(['file:///tmp/a.txt', '  '], 320, 440);
if (!ok || !got || got.uris.length !== 1 || got.uris[0] !== 'file:///tmp/a.txt' || got.x !== 320 || got.y !== 440)
  throw new Error('Unexpected drop forwarding: ' + JSON.stringify(got));
console.log('BRIDGE_DROP_OK');
"""
        self.assertEqual(_run_node_eval(js), "BRIDGE_DROP_OK")

    def test_07_start_menu_all_programs_hover_places_ctx_and_select_flag(self) -> None:
        """Fix #7: All Programs 400ms dwell timer, Right-Pane Places button-3 menus, and --select in _openAppFileLocation."""
        src = _strip_js_comments((EXT_MODS / "startMenu.js").read_text(encoding="utf-8"))

        # 400ms dwell timer + track_hover on _allProgramsBtn + cleared on click, search typing, close, destroy
        self.assertIn("WIN7_ALL_PROGRAMS_HOVER_MS = 400", src)
        self.assertIn("this._allProgramsHoverTimer = 0;", src)
        self.assertRegex(src, r"this\._allProgramsBtn\s*=\s*new\s+St\.Button\s*\(\{[\s\S]{0,240}track_hover:\s*true")
        self.assertIn("this._allProgramsBtn.connect('enter-event'", src)
        self.assertIn("this._allProgramsBtn.connect('leave-event'", src)
        self.assertGreaterEqual(src.count("this._clearAllProgramsHoverTimer()"), 6)

        # Right-Pane Places context menus (Computer -> Open/Manage/Properties; User/Documents/Pictures/Music -> Open/Properties)
        for kind in ("'user'", "'documents'", "'pictures'", "'music'", "'computer'"):
            self.assertIn(f"placeKind: {kind}", src)
        self.assertIn("button === 3 && item.placeKind", src)
        self.assertIn("_openPlaceContextMenu(", src)
        place_m = re.search(r"_openPlaceContextMenu\s*\([^)]*\)\s*\{", src)
        self.assertIsNotNone(place_m)
        place_block, _ = _extract_brace_block(src, place_m.end() - 1)
        self.assertIn("start.ctxOpen", place_block)
        self.assertIn("start.ctxManage", place_block)
        self.assertIn("start.ctxProperties", place_block)

        # --select <targetPath> in _openAppFileLocation
        loc_m = re.search(r"_openAppFileLocation\s*\([^)]*\)\s*\{", src)
        self.assertIsNotNone(loc_m)
        loc_block, _ = _extract_brace_block(src, loc_m.end() - 1)
        self.assertIn("[aeroExplorerBin, '--select', targetPath]", loc_block)
        self.assertIn("[pathExplorer, '--select', targetPath]", loc_block)

    def test_08_show_desktop_sliver_context_menu_both_bars(self) -> None:
        """Fix #8: Button-3 menu on primary & secondary showDesktopBtn with Show desktop + checkable Peek at desktop."""
        tb_src = _strip_js_comments((EXT_MODS / "taskbar.js").read_text(encoding="utf-8"))
        jl_src = _strip_js_comments((EXT_SHARED / "taskbarJumpList.js").read_text(encoding="utf-8"))

        # Both primary & secondary showDesktopBtn wire button-3 -> _openShowDesktopContextMenu
        self.assertIn("this._showDesktopBtn.connect('button-press-event'", tb_src)
        self.assertIn("showDesktopBtn.connect('button-press-event'", tb_src)
        self.assertGreaterEqual(tb_src.count("this._openShowDesktopContextMenu("), 2)

        # openShowDesktopContextMenu renders Show desktop + checkable Peek at desktop bound to enable-aero-peek
        menu_m = re.search(r"openShowDesktopContextMenu\s*\([^)]*\)\s*\{", jl_src)
        self.assertIsNotNone(menu_m, "Missing openShowDesktopContextMenu in taskbarJumpList.js")
        menu_block, _ = _extract_brace_block(jl_src, menu_m.end() - 1)
        self.assertIn("'show-desktop-menu'", menu_block)
        self.assertIn("taskbar.showDesktopAction", menu_block)
        self.assertIn("taskbar.peekAtDesktop", menu_block)
        self.assertIn("'enable-aero-peek'", menu_block)
        self.assertIn("this._settings.set_boolean('enable-aero-peek', !peekEnabled)", menu_block)

    def test_09_10_11_logon_error_dismiss_refocus_and_error_mapping(self) -> None:
        """Fixes #9, #10, #11: Enter/Space/Escape error dismiss, PAM prompted refocus+caret+caps, Win7 error mapping."""
        core_src = _strip_js_comments((LOGON_DIR / "logonCore.js").read_text(encoding="utf-8"))
        ap_src = _strip_js_comments((LOGON_DIR / "logonAuthPrompt.js").read_text(encoding="utf-8"))

        # Fix #9: captured-event & handleAuthPromptKeyPress intercept Return/KP_Enter/space/Escape in error state
        for key in ("KEY_Return", "KEY_KP_Enter", "KEY_space", "KEY_Escape"):
            self.assertIn(key, core_src)
            self.assertIn(key, ap_src)
        self.assertIn("this._authUiState === 'error'", core_src)
        self.assertIn("dismissErrorState(this, promptActor)", core_src)

        kp_m = re.search(r"export function handleAuthPromptKeyPress\s*\([^)]*\)\s*\{", ap_src)
        self.assertIsNotNone(kp_m)
        kp_block, _ = _extract_brace_block(ap_src, kp_m.end() - 1)
        self.assertIn("engine._authUiState === 'error'", kp_block)
        self.assertIn("dismissErrorState(engine, authPrompt)", kp_block)

        # Fix #10: _refocusEntryOnPrompt set in dismissErrorState & consumed on 'prompted' with refocus + caret + caps
        self.assertIn("this._refocusEntryOnPrompt = false;", core_src)
        dis_m = re.search(r"export function dismissErrorState\s*\([^)]*\)\s*\{", ap_src)
        self.assertIsNotNone(dis_m)
        dis_block, _ = _extract_brace_block(ap_src, dis_m.end() - 1)
        self.assertIn("engine._refocusEntryOnPrompt = true;", dis_block)
        self.assertIn("refocusPasswordEntry(engine, authPrompt)", dis_block)

        self.assertIn("if (engine._refocusEntryOnPrompt && engine._authUiState === 'input')", ap_src)
        ref_m = re.search(r"function refocusPasswordEntry\s*\([^)]*\)\s*\{", ap_src)
        self.assertIsNotNone(ref_m)
        ref_block, _ = _extract_brace_block(ap_src, ref_m.end() - 1)
        self.assertIn("grab_key_focus", ref_block)
        self.assertIn("startCaretBlink(engine, entry)", ref_block)
        self.assertIn("syncCapsLockBalloon(engine, authPrompt)", ref_block)

        # Fix #11: Runtime verification of mapLogonAuthErrorMessage & handleAuthPromptKeyPress
        map_m = re.search(r"const GENERIC_PAM_FAILURE_PATTERNS\s*=[\s\S]*?export function mapLogonAuthErrorMessage\s*\([^)]*\)\s*\{", ap_src)
        self.assertIsNotNone(map_m)
        map_body, _ = _extract_brace_block(ap_src, map_m.end() - 1)
        map_snippet = ap_src[map_m.start() : map_m.end() - 1] + map_body
        map_snippet = map_snippet.replace("export function ", "function ")
        js = f"""
{map_snippet}
const enEngine = {{ _t: (k) => k === 'authFailed' ? 'The user name or password is incorrect.' : k }};
const zhEngine = {{ _t: (k) => k === 'authFailed' ? '用户名或密码不正确。' : k }};

for (const raw of [
  "Sorry, password authentication didn't work",
  "Sorry, password authentication didn't work. Please try again.",
  "Authentication failure",
  "Authentication error",
  "",
]) {{
  if (mapLogonAuthErrorMessage(enEngine, raw) !== 'The user name or password is incorrect.')
    throw new Error('Failed EN mapping for: ' + raw);
  if (mapLogonAuthErrorMessage(zhEngine, raw) !== '用户名或密码不正确。')
    throw new Error('Failed ZH mapping for: ' + raw);
}}

for (const policy of [
  "Your account has been locked due to too many failed attempts.",
  "Your password has expired. Please change your password.",
  "Account is disabled.",
]) {{
  if (mapLogonAuthErrorMessage(enEngine, policy) !== policy)
    throw new Error('Account-policy message was clobbered: ' + policy);
}}
console.log('LOGON_MAP_OK');
"""
        self.assertEqual(_run_node_eval(js), "LOGON_MAP_OK")

    def test_12_logon_multimonitor_hotplug_bg_zorder_guard(self) -> None:
        """Fix #12: MonitorConstraint on bgActor, mountTarget origin subtraction in GDM fallback, bgGroup::child-added guard."""
        sp_src = _strip_js_comments((LOGON_DIR / "logonSprites.js").read_text(encoding="utf-8"))
        core_src = _strip_js_comments((LOGON_DIR / "logonCore.js").read_text(encoding="utf-8"))

        self.assertIn("import * as Layout from 'resource:///org/gnome/shell/ui/layout.js';", sp_src)
        self.assertIn("new Layout.MonitorConstraint({ index: monIndex })", sp_src)
        self.assertIn("mountTarget.get_transformed_position()", sp_src)
        self.assertIn("Math.round(mon.x - originX)", sp_src)
        self.assertIn("Math.round(mon.y - originY)", sp_src)
        self.assertIn("export function clearBackgroundChildBlurs(", sp_src)
        self.assertIn("export function raiseBackdropActorsTopmost(", sp_src)
        self.assertIn("bgGroup.set_child_above_sibling?.(actor, null)", sp_src)

        self.assertIn("_watchBackgroundGroup(bgGroup)", core_src)
        self.assertIn("this._sub(this._dialogSignals, bgGroup, 'child-added'", core_src)
        self.assertIn("clearBackgroundChildBlurs(this, child)", core_src)
        self.assertIn("raiseBackdropActorsTopmost(this, bgGroup)", core_src)

        # Runtime test of applyCrispAuroraBackground + hotplug child-added blur clearing & Z-order guard
        sp_tail_idx = sp_src.index("export function clearBackgroundChildBlurs")
        sp_tail = sp_src[sp_tail_idx:].replace("export function ", "function ")
        js = f"""
const constraintsAdded = [];
const Layout = {{
  MonitorConstraint: class {{ constructor(o) {{ this.index = o.index; }} }},
}};
class MockWidget {{
  constructor(o = {{}}) {{
    Object.assign(this, o);
    this._children = [];
    this._parent = null;
    this._constraints = [];
    this._effects = [];
    this._handlers = [];
  }}
  is_finalized() {{ return false; }}
  get_children() {{ return [...this._children]; }}
  get_parent() {{ return this._parent; }}
  get_effect(name) {{ return this._effects.find(e => e.name === name) || null; }}
  get_effects() {{ return [...this._effects]; }}
  add_constraint(c) {{ this._constraints.push(c); constraintsAdded.push(c); }}
  add_child(ch) {{
    ch._parent = this;
    this._children.push(ch);
    for (const [s, fn] of this._handlers) if (s === 'child-added') fn(this, ch);
  }}
  insert_child_below(ch, sibling) {{
    ch._parent = this;
    const idx = this._children.indexOf(sibling);
    this._children.splice(idx >= 0 ? idx : 0, 0, ch);
  }}
  set_child_above_sibling(ch, sibling) {{
    const idx = this._children.indexOf(ch);
    if (idx >= 0) this._children.splice(idx, 1);
    if (sibling === null) this._children.push(ch);
  }}
  connect(sig, fn) {{ this._handlers.push([sig, fn]); return this._handlers.length; }}
  destroy() {{}}
}}
const St = {{ Widget: MockWidget }};
const resolveLogonWallpaperUri = () => 'file:///usr/share/backgrounds/aero7.png';
const _escapeCssUri = (u) => u;
const _logOnce = () => {{}};
const _getAllMonitors = () => [
  {{ index: 0, x: 0, y: 0, width: 2560, height: 1440 }},
  {{ index: 1, x: 2560, y: 0, width: 1920, height: 1080 }},
];

{sp_tail}

// Case 1: Normal bgGroup with hotplugged monitor child carrying Shell.BlurEffect
const bgGroup = new MockWidget();
const dialog = {{ _backgroundGroup: bgGroup }};
const engine = {{
  _injectedActors: new Set(),
  _backdropActors: [],
  _modifiedBlurs: new Map(),
  _watchedBgGroup: null,
  _trackInjected(a) {{ this._injectedActors.add(a); return a; }},
  _watchBackgroundGroup(bg) {{
    if (this._watchedBgGroup === bg) return;
    this._watchedBgGroup = bg;
    bg.connect('child-added', (_p, child) => {{
      if (!child || this._injectedActors.has(child)) return;
      clearBackgroundChildBlurs(this, child);
      raiseBackdropActorsTopmost(this, bg);
    }});
  }},
}};

applyCrispAuroraBackground(engine, dialog, false);
if (engine._backdropActors.length !== 2) throw new Error('Expected 2 backdrops');
if (constraintsAdded.map(c => c.index).join(',') !== '0,1')
  throw new Error('Expected MonitorConstraint indices 0,1, got ' + constraintsAdded.map(c => c.index).join(','));

// Simulate GNOME Shell adding a new blurred stock background child during monitor hotplug
const hotplugChild = new MockWidget();
const blurFx = {{ name: 'blur', radius: 60, brightness: 0.55 }};
hotplugChild._effects.push(blurFx);
bgGroup.add_child(hotplugChild);

if (blurFx.radius !== 0 || blurFx.brightness !== 1.0)
  throw new Error('Hotplug child blur was not cleared: ' + JSON.stringify(blurFx));
const topTwo = bgGroup.get_children().slice(-2);
if (!topTwo.includes(engine._backdropActors[0]) || !topTwo.includes(engine._backdropActors[1]))
  throw new Error('Backdrop actors were not kept topmost after hotplug');

// Case 2: GDM fallback with non-zero mountTarget transformed origin subtraction
const mountParent = new MockWidget();
mountParent.get_transformed_position = () => [120, 80];
const gdmDialog = {{ _backgroundGroup: null, get_parent: () => mountParent }};
mountParent.add_child(gdmDialog);
const gdmEngine = {{
  _injectedActors: new Set(),
  _backdropActors: [],
  _modifiedBlurs: new Map(),
  _resolveOverlayParent: () => mountParent,
  _trackInjected(a) {{ this._injectedActors.add(a); return a; }},
}};
applyCrispAuroraBackground(gdmEngine, gdmDialog, false);
if (gdmEngine._backdropActors[0].x !== -120 || gdmEngine._backdropActors[0].y !== -80)
  throw new Error('GDM fallback did not subtract mountTarget origin: ' + gdmEngine._backdropActors[0].x + ',' + gdmEngine._backdropActors[0].y);
console.log('LOGON_HOTPLUG_OK');
"""
        self.assertEqual(_run_node_eval(js), "LOGON_HOTPLUG_OK")

    def test_13_gdm_other_user_gnome49_soft_reset_handoff_and_guard(self) -> None:
        """Fix #13: Preserve Other User password across GNOME 49 soft-reset (REUSE_USERNAME) & guard direct PAM prompt."""
        const_src = _strip_js_comments((LOGON_DIR / "logonConstants.js").read_text(encoding="utf-8"))
        ap_src = _strip_js_comments((LOGON_DIR / "logonAuthPrompt.js").read_text(encoding="utf-8"))
        uw_src = _strip_js_comments((LOGON_DIR / "logonUserWall.js").read_text(encoding="utf-8"))

        self.assertIn("export const RESET_TYPE", const_src)
        self.assertIn("REUSE_USERNAME: 2", const_src)
        self.assertIn("resetType === RESET_TYPE.REUSE_USERNAME", ap_src)
        self.assertIn("authPrompt._queryingService && authPrompt._entry === authPrompt._passwordEntry", uw_src)

        sub_m = re.search(r"export function submitOtherUserForm\s*\([^)]*\)\s*\{", uw_src)
        self.assertIsNotNone(sub_m)
        sub_body, _ = _extract_brace_block(uw_src, sub_m.end() - 1)
        sub_fn = uw_src[sub_m.start() : sub_m.end() - 1] + sub_body
        sub_fn = sub_fn.replace("export function ", "function ")

        sync_m = re.search(r"export function syncAuthPromptState\s*\([^)]*\)\s*\{", ap_src)
        self.assertIsNotNone(sync_m)
        sync_body, _ = _extract_brace_block(ap_src, sync_m.end() - 1)
        sync_fn = ap_src[sync_m.start() : sync_m.end() - 1] + sync_body
        sync_fn = sync_fn.replace("export function ", "function ")

        # Extract the exact `'prompted'` and `'reset'` listener blocks from dressAuthPrompt
        prompted_m = re.search(r"engine\._sub\(engine\._authPromptSignals,\s*authPrompt,\s*'prompted',\s*\(\)\s*=>\s*\{", ap_src)
        reset_m = re.search(r"engine\._sub\(engine\._authPromptSignals,\s*authPrompt,\s*'reset',\s*\(_p,\s*resetType\)\s*=>\s*\{", ap_src)
        self.assertIsNotNone(prompted_m)
        self.assertIsNotNone(reset_m)
        prompted_body, _ = _extract_brace_block(ap_src, prompted_m.end() - 1)
        reset_body, _ = _extract_brace_block(ap_src, reset_m.end() - 1)

        js = f"""
const AUTH_STATUS = {{ NOT_VERIFYING: 0, VERIFYING: 1, VERIFICATION_FAILED: 2, VERIFICATION_SUCCEEDED: 3, VERIFICATION_CANCELLED: 4, VERIFICATION_IN_PROGRESS: 5 }};
const RESET_TYPE = {{ PROVIDE_USERNAME: 0, DONT_PROVIDE_USERNAME: 1, REUSE_USERNAME: 2 }};
const _logOnce = (k, e, m) => {{ throw new Error(`Unexpected logOnce ${{k}}: ${{m}}: ${{e}}`); }};
const mapLogonAuthErrorMessage = (_e, t) => t || 'err';
const syncEntryHint = () => {{}};
const syncCapsLockBalloon = () => {{}};
const refocusPasswordEntry = (e, ap) => {{ e._refocused = (e._refocused || 0) + 1; }};
const cancelBtn = null;
const mainBox = {{ visible: true }};
const m = {{}};

let uiStates = [];
function setAuthUiState(engine, _ap, nextState) {{
  engine._authUiState = nextState;
  if (nextState === 'error' || nextState === 'welcome') engine._pendingOtherUserPassword = null;
  uiStates.push(nextState);
}}

{sub_fn}
{sync_fn}

function makeHarness() {{
  const answered = [];
  const signals = {{}};
  const makeEntry = () => ({{
    text: '',
    reactive: true,
    grab_key_focus() {{}},
    clutter_text: {{ emit() {{}} }},
  }});
  const authPrompt = {{
    _textEntry: makeEntry(),
    _passwordEntry: makeEntry(),
    _entry: null,
    _queryingService: null,
    _preemptiveAnswer: null,
    _message: {{ opacity: 0, text: '', has_style_class_name: () => false }},
    verificationStatus: AUTH_STATUS.NOT_VERIFYING,
    updateEntry(secret) {{ this._entry = secret ? this._passwordEntry : this._textEntry; }},
    clear() {{ this._entry.text = ''; this._textEntry.text = ''; this._passwordEntry.text = ''; }},
    getAnswer() {{ const a = this._preemptiveAnswer ?? this._entry.text; this._preemptiveAnswer = null; return a; }},
    emit(sig, ...args) {{ (signals[sig] || []).forEach(fn => fn(this, ...args)); }},
    on(sig, fn) {{ (signals[sig] ||= []).push(fn); }},
    reset(opts = {{}}) {{
      this.verificationStatus = AUTH_STATUS.NOT_VERIFYING;
      this._queryingService = null;
      this.clear();
      this.updateEntry(true);
      this.emit('reset', opts.softReset ? RESET_TYPE.REUSE_USERNAME : RESET_TYPE.PROVIDE_USERNAME);
    }},
    begin({{ userName }}) {{
      this.verificationStatus = AUTH_STATUS.VERIFYING;
      syncAuthPromptState(engine, this);
      this._lastBeginUser = userName;
    }},
    _activateNext() {{
      this.verificationStatus = AUTH_STATUS.VERIFICATION_IN_PROGRESS;
      if (this._queryingService) {{
        answered.push([this._queryingService, this._entry.text]);
      }} else {{
        this._preemptiveAnswer = this._entry.text;
        this.emit('next');
      }}
    }},
  }};
  authPrompt._entry = authPrompt._textEntry;

  const dialog = {{
    _userName: null,
    _hideUserListAskForUsernameAndBeginVerification() {{
      authPrompt.updateEntry(false);
      this._nextReady = true;
    }},
  }};
  authPrompt.on('next', () => {{
    if (!dialog._nextReady) return;
    dialog._nextReady = false;
    const ans = authPrompt.getAnswer();
    dialog._userName = ans;
    authPrompt.clear();
    authPrompt.begin({{ userName: ans }});
  }});

  const engine = {{
    _mode: 'gdm',
    _gdmOtherUserMode: true,
    _enteringOtherUserMode: false,
    _pendingOtherUserPassword: null,
    _authUiState: 'input',
    _refocusEntryOnPrompt: false,
    _otherUserFormBox: {{ visible: true }},
    _otherUserNameEntry: makeEntry(),
    _otherUserPassEntry: makeEntry(),
    _errorOkBtn: {{ grab_key_focus() {{}} }},
    _setAuthUiState: (ap, st) => setAuthUiState(engine, ap, st),
    _refreshWin7IdentityHeader: () => {{}},
    _scheduleIdle: (fn) => fn(),
  }};

  const onPrompted = () => {prompted_body};
  const onReset = (_p, resetType) => {reset_body};
  authPrompt.on('prompted', onPrompted);
  authPrompt.on('reset', onReset);

  return {{ engine, dialog, authPrompt, answered }};
}}

// Case 1: GNOME Shell 49 Other User flow with AuthServices softReset (REUSE_USERNAME) before PAM prompt
{{
  uiStates = [];
  const {{ engine, dialog, authPrompt, answered }} = makeHarness();
  dialog._hideUserListAskForUsernameAndBeginVerification();
  engine._otherUserNameEntry.text = 'root';
  engine._otherUserPassEntry.text = 'RootSecret!123';
  submitOtherUserForm(engine, dialog, authPrompt);

  if (dialog._userName !== 'root') throw new Error('Expected username root, got ' + dialog._userName);
  if (engine._authUiState !== 'loading') throw new Error('VERIFYING flashed back to ' + engine._authUiState);
  if (engine._pendingOtherUserPassword !== 'RootSecret!123') throw new Error('Lost pending password before softReset');

  // GNOME 49 AuthServicesLegacy selects gdm-password -> reset({{ softReset: true }}) -> REUSE_USERNAME!
  authPrompt.reset({{ softReset: true }});
  if (!engine._gdmOtherUserMode) throw new Error('REUSE_USERNAME wiped _gdmOtherUserMode!');
  if (engine._pendingOtherUserPassword !== 'RootSecret!123') throw new Error('REUSE_USERNAME wiped _pendingOtherUserPassword!');
  if (engine._authUiState !== 'loading') throw new Error('REUSE_USERNAME exited loading state: ' + engine._authUiState);

  // LoginDialog._onReset(REUSE_USERNAME) re-begins for root -> PAM sends secret-info-query("Password:")
  authPrompt.begin({{ userName: 'root' }});
  authPrompt._queryingService = 'gdm-password';
  authPrompt.updateEntry(true);
  authPrompt.emit('prompted');

  if (answered.length !== 1 || answered[0][0] !== 'gdm-password' || answered[0][1] !== 'RootSecret!123')
    throw new Error('Expected single PAM handoff with real password, got ' + JSON.stringify(answered));
  if (engine._pendingOtherUserPassword !== null) throw new Error('Pending password was not cleared after handoff');
  if (uiStates.includes('input')) throw new Error('UI flashed input during handoff: ' + JSON.stringify(uiStates));
}}

// Case 2: Wrong password failure -> REUSE_USERNAME soft-reset MUST keep _gdmOtherUserMode=true for error retry
{{
  const {{ engine, dialog, authPrompt }} = makeHarness();
  engine._gdmOtherUserMode = true;
  engine._pendingOtherUserPassword = null;
  setAuthUiState(engine, authPrompt, 'error');
  authPrompt.reset({{ softReset: true }});
  if (!engine._gdmOtherUserMode) throw new Error('Auth failure REUSE_USERNAME exited Other User mode!');
  if (engine._authUiState !== 'error') throw new Error('Error box was dismissed prematurely by soft-reset!');
}}

// Case 3: Defensive guard — submitOtherUserForm while PAM is already asking for password sends password, NEVER username!
{{
  const {{ engine, dialog, authPrompt, answered }} = makeHarness();
  dialog._userName = 'root';
  authPrompt._queryingService = 'gdm-password';
  authPrompt.updateEntry(true);
  engine._otherUserNameEntry.text = 'root';
  engine._otherUserPassEntry.text = 'DirectPass!456';
  submitOtherUserForm(engine, dialog, authPrompt);
  if (answered.length !== 1 || answered[0][1] !== 'DirectPass!456')
    throw new Error('Direct password guard failed: ' + JSON.stringify(answered));
}}

// Case 4: Full reset (PROVIDE_USERNAME) clears _pendingOtherUserPassword and exits Other User mode
{{
  const {{ engine, authPrompt }} = makeHarness();
  engine._gdmOtherUserMode = true;
  engine._pendingOtherUserPassword = 'stale';
  authPrompt.reset({{ softReset: false }});
  if (engine._gdmOtherUserMode) throw new Error('PROVIDE_USERNAME did not exit Other User mode');
  if (engine._pendingOtherUserPassword !== null) throw new Error('PROVIDE_USERNAME leaked pending password');
}}

console.log('LOGON_OTHER_USER_G49_OK');
"""
        self.assertEqual(_run_node_eval(js), "LOGON_OTHER_USER_G49_OK")

    def test_14_gdm_other_user_session_selection_preserved_and_reentrancy_guard(self) -> None:
        """Fix #14: Preserve GDM Other User chosen session (e.g. aero7-dwm) across _updateSessions/REUSE_USERNAME/default-session-name-changed & guard double submit."""
        chrome_src = _strip_js_comments((LOGON_DIR / "logonChrome.js").read_text(encoding="utf-8"))
        ap_src = _strip_js_comments((LOGON_DIR / "logonAuthPrompt.js").read_text(encoding="utf-8"))
        uw_src = _strip_js_comments((LOGON_DIR / "logonUserWall.js").read_text(encoding="utf-8"))
        core_src = _strip_js_comments((LOGON_DIR / "logonCore.js").read_text(encoding="utf-8"))

        self.assertIn("export function watchGdmGreeterSession", chrome_src)
        self.assertIn("export function reapplySelectedGdmSession", chrome_src)
        self.assertIn("this._userSelectedGdmSessionId = null;", core_src)
        self.assertIn("engine._reapplySelectedGdmSession?.(dialog)", ap_src)
        self.assertIn("if (engine._authUiState && engine._authUiState !== 'input')", uw_src)
        self.assertIn("authPrompt._preemptiveInput = false;", ap_src)

        watch_m = re.search(r"export function watchGdmGreeterSession\s*\([^)]*\)\s*\{", chrome_src)
        reapply_m = re.search(r"export function reapplySelectedGdmSession\s*\([^)]*\)\s*\{", chrome_src)
        toggle_m = re.search(r"export function toggleSessionMenu\s*\([^)]*\)\s*\{", chrome_src)
        sub_m = re.search(r"export function submitOtherUserForm\s*\([^)]*\)\s*\{", uw_src)
        sync_m = re.search(r"export function syncAuthPromptState\s*\([^)]*\)\s*\{", ap_src)
        prompted_m = re.search(r"engine\._sub\(engine\._authPromptSignals,\s*authPrompt,\s*'prompted',\s*\(\)\s*=>\s*\{", ap_src)
        vc_m = re.search(r"engine\._sub\(engine\._authPromptSignals,\s*authPrompt,\s*'verification-complete',\s*\(\)\s*=>\s*\{", ap_src)
        reset_m = re.search(r"engine\._sub\(engine\._authPromptSignals,\s*authPrompt,\s*'reset',\s*\(_p,\s*resetType\)\s*=>\s*\{", ap_src)
        for m in (watch_m, reapply_m, toggle_m, sub_m, sync_m, prompted_m, vc_m, reset_m):
            self.assertIsNotNone(m)

        def _extract_fn(src: str, m: re.Match[str]) -> str:
            body, _ = _extract_brace_block(src, m.end() - 1)
            return (src[m.start() : m.end() - 1] + body).replace("export function ", "function ")

        watch_fn = _extract_fn(chrome_src, watch_m)
        reapply_fn = _extract_fn(chrome_src, reapply_m)
        toggle_fn = _extract_fn(chrome_src, toggle_m)
        sub_fn = _extract_fn(uw_src, sub_m)
        sync_fn = _extract_fn(ap_src, sync_m)
        prompted_body, _ = _extract_brace_block(ap_src, prompted_m.end() - 1)
        vc_body, _ = _extract_brace_block(ap_src, vc_m.end() - 1)
        reset_body, _ = _extract_brace_block(ap_src, reset_m.end() - 1)

        js = f"""
const AUTH_STATUS = {{ NOT_VERIFYING: 0, VERIFYING: 1, VERIFICATION_FAILED: 2, VERIFICATION_SUCCEEDED: 3, VERIFICATION_CANCELLED: 4, VERIFICATION_IN_PROGRESS: 5 }};
const RESET_TYPE = {{ PROVIDE_USERNAME: 0, DONT_PROVIDE_USERNAME: 1, REUSE_USERNAME: 2 }};
const _logOnce = (k, e, m) => {{ throw new Error(`Unexpected logOnce ${{k}}: ${{m}}: ${{e}}`); }};
const mapLogonAuthErrorMessage = (_e, t) => t || 'err';
const syncEntryHint = () => {{}};
const syncCapsLockBalloon = () => {{}};
const refocusPasswordEntry = () => {{}};
const cancelBtn = null;
const mainBox = {{ visible: true }};
const m = {{}};
const getAvailableGdmSessions = () => [
  {{ id: 'aero7-dwm', name: 'Aero7 DWM (Win7 Glass)' }},
  {{ id: 'gnome', name: 'GNOME' }},
];
let lastOpenedMenu = null;
function openWin32PopupMenu(_e, _d, kind, _a, _m, opts) {{ lastOpenedMenu = {{ kind, ...opts }}; }}
function setAuthUiState(engine, _ap, nextState) {{
  engine._authUiState = nextState;
  if (nextState === 'error' || nextState === 'welcome') engine._pendingOtherUserPassword = null;
}}

{watch_fn}
{reapply_fn}
{toggle_fn}
{sub_fn}
{sync_fn}

function makeHarness() {{
  const selectedSessions = [];
  const answered = [];
  const greeterSignals = {{}};
  const promptSignals = {{}};
  let activeMenuSession = null;
  let menuItemsPopulated = false;

  const greeter = {{
    connect(sig, fn) {{ (greeterSignals[sig] ||= []).push(fn); return greeterSignals[sig].length; }},
    disconnect() {{}},
    emit(sig, ...args) {{ (greeterSignals[sig] || []).forEach(fn => fn(this, ...args)); }},
    call_select_session_sync(id) {{ selectedSessions.push(id); }},
  }};

  const authMenuButton = {{
    getActiveItem() {{ return activeMenuSession ? {{ id: activeMenuSession }} : null; }},
    clearItems() {{ activeMenuSession = null; menuItemsPopulated = false; }},
    populate() {{ menuItemsPopulated = true; }},
    setActiveItem({{ id }}) {{
      if (!menuItemsPopulated) return;
      activeMenuSession = id;
      // Mirrors GNOME Shell loginDialog.js L615: active-item-changed -> call_select_session_sync
      greeter.call_select_session_sync(id, null);
    }},
  }};

  // LoginDialog connects its own _onDefaultSessionChanged FIRST (before aero7-logon)
  greeter.connect('default-session-name-changed', (_c, sessionId) => {{
    authMenuButton.setActiveItem({{ sectionName: 'Session Type', id: sessionId }});
  }});

  const makeEntry = () => ({{ text: '', reactive: true, grab_key_focus() {{}}, clutter_text: {{ emit() {{}} }} }});
  const authPrompt = {{
    _textEntry: makeEntry(),
    _passwordEntry: makeEntry(),
    _entry: null,
    _queryingService: null,
    _preemptiveAnswer: null,
    _message: {{ opacity: 0, text: '', has_style_class_name: () => false }},
    verificationStatus: AUTH_STATUS.NOT_VERIFYING,
    updateEntry(secret) {{ this._entry = secret ? this._passwordEntry : this._textEntry; }},
    clear() {{ this._entry.text = ''; this._textEntry.text = ''; this._passwordEntry.text = ''; }},
    getAnswer() {{ const a = this._preemptiveAnswer ?? this._entry.text; this._preemptiveAnswer = null; return a; }},
    emit(sig, ...args) {{ (promptSignals[sig] || []).forEach(fn => fn(this, ...args)); }},
    on(sig, fn) {{ (promptSignals[sig] ||= []).push(fn); }},
    reset(opts = {{}}) {{
      this.verificationStatus = AUTH_STATUS.NOT_VERIFYING;
      this._queryingService = null;
      this.clear();
      this.updateEntry(true);
      this.emit('reset', opts.softReset ? RESET_TYPE.REUSE_USERNAME : RESET_TYPE.PROVIDE_USERNAME);
    }},
    begin({{ userName }}) {{
      this.verificationStatus = AUTH_STATUS.VERIFYING;
      syncAuthPromptState(engine, this);
      this._lastBeginUser = userName;
    }},
    _activateNext() {{
      this.verificationStatus = AUTH_STATUS.VERIFICATION_IN_PROGRESS;
      if (this._queryingService) answered.push([this._queryingService, this._entry.text]);
      else {{ this._preemptiveAnswer = this._entry.text; this.emit('next'); }}
    }},
  }};
  authPrompt._entry = authPrompt._textEntry;

  const dialog = {{
    _userName: null,
    _greeter: greeter,
    _authMenuButton: authMenuButton,
    _hideUserListAskForUsernameAndBeginVerification() {{
      authPrompt.updateEntry(false);
      this._nextReady = true;
    }},
  }};
  authPrompt.on('next', () => {{
    if (!dialog._nextReady) return;
    dialog._nextReady = false;
    const ans = authPrompt.getAnswer();
    dialog._userName = ans;
    // Mirrors LoginDialog._askForUsernameAndBeginVerification(): clears & repopulates sessions!
    authMenuButton.clearItems();
    authMenuButton.populate();
    authPrompt.clear();
    authPrompt.begin({{ userName: ans }});
  }});

  const engine = {{
    _mode: 'gdm',
    _enabled: true,
    _destroyed: false,
    _circuitTripped: false,
    _gdmOtherUserMode: true,
    _enteringOtherUserMode: false,
    _pendingOtherUserPassword: null,
    _userSelectedGdmSessionId: null,
    _watchedGreeter: null,
    _reapplyingGdmSession: false,
    _greeterSignals: [],
    _authUiState: 'input',
    _refocusEntryOnPrompt: false,
    _otherUserFormBox: {{ visible: true }},
    _otherUserNameEntry: makeEntry(),
    _otherUserPassEntry: makeEntry(),
    _errorOkBtn: {{ grab_key_focus() {{}} }},
    _t: (k) => k,
    _sub(list, obj, sig, fn) {{ const id = obj.connect(sig, fn); list.push([obj, id]); }},
    _disconnectList(list) {{ list.length = 0; }},
    _setAuthUiState: (ap, st) => setAuthUiState(engine, ap, st),
    _refreshWin7IdentityHeader: () => {{}},
    _scheduleIdle: (fn) => fn(),
    _watchGdmGreeterSession: (d) => watchGdmGreeterSession(engine, d),
    _reapplySelectedGdmSession: (d) => reapplySelectedGdmSession(engine, d),
  }};

  authPrompt.on('prompted', () => {prompted_body});
  authPrompt.on('verification-complete', () => {vc_body});
  authPrompt.on('reset', (_p, resetType) => {reset_body});

  return {{ engine, dialog, authPrompt, greeter, selectedSessions, answered }};
}}

// Case 1: User selects Aero7 DWM on Other User BEFORE entering root -> GDM AccountsService emits default 'gnome' -> MUST end on 'aero7-dwm'!
{{
  const {{ engine, dialog, authPrompt, greeter, selectedSessions, answered }} = makeHarness();
  dialog._hideUserListAskForUsernameAndBeginVerification();

  // Open session menu BEFORE username is entered & click Aero7 DWM
  toggleSessionMenu(engine, dialog, null, m);
  const dwmItem = lastOpenedMenu.items.find(i => i.label.includes('Aero7 DWM'));
  dwmItem.onClick();
  if (engine._userSelectedGdmSessionId !== 'aero7-dwm') throw new Error('Session choice not persisted');

  // Re-opening session menu before submit MUST show Aero7 DWM checked even before _authMenuButton is populated
  toggleSessionMenu(engine, dialog, null, m);
  if (!lastOpenedMenu.items.find(i => i.label.includes('Aero7 DWM')).checked)
    throw new Error('Checkmark missing on pre-submit Other User session menu');

  // Submit root + password, AND simulate rapid duplicate Enter (re-entrancy guard!)
  engine._otherUserNameEntry.text = 'root';
  engine._otherUserPassEntry.text = 'RootPass123!';
  submitOtherUserForm(engine, dialog, authPrompt);
  submitOtherUserForm(engine, dialog, authPrompt); // duplicate Enter while loading MUST be ignored!
  if (engine._pendingOtherUserPassword !== 'RootPass123!')
    throw new Error('Duplicate Enter wiped pending password: ' + JSON.stringify(engine._pendingOtherUserPassword));

  // GNOME 49 soft-reset (REUSE_USERNAME) + AccountsService reports root's saved session = 'gnome'
  authPrompt.reset({{ softReset: true }});
  authPrompt.begin({{ userName: 'root' }});
  greeter.emit('default-session-name-changed', 'gnome');

  // PAM asks for password -> prompted -> password handed off -> verification-complete
  authPrompt._queryingService = 'gdm-password';
  authPrompt.updateEntry(true);
  authPrompt.emit('prompted');
  authPrompt.emit('verification-complete');

  if (answered.length !== 1 || answered[0][1] !== 'RootPass123!')
    throw new Error('Wrong PAM password handoff: ' + JSON.stringify(answered));
  const finalSession = selectedSessions[selectedSessions.length - 1];
  if (finalSession !== 'aero7-dwm')
    throw new Error('Expected final GDM session aero7-dwm, got ' + finalSession + ' history=' + JSON.stringify(selectedSessions));
  if (dialog._authMenuButton.getActiveItem()?.id !== 'aero7-dwm')
    throw new Error('authMenuButton active item drifted to ' + JSON.stringify(dialog._authMenuButton.getActiveItem()));
}}

console.log('LOGON_OTHER_USER_SESSION_OK');
"""
        self.assertEqual(_run_node_eval(js), "LOGON_OTHER_USER_SESSION_OK")


if __name__ == "__main__":
    unittest.main()
