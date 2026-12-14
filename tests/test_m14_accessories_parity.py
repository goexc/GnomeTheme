#!/usr/bin/env python3
"""
M14 (v1.8) Classic Desktop Accessories 1:1 Parity & Task Manager Pixel Polish
Regression Suite (Track A4 — M14.5).

Pure Python standard library `unittest` (zero GTK display service, zero Pillow,
zero third-party pip packages; runs identically on Windows dev hosts and AlmaLinux 10).

Covers:
  1. All 8 M14 Apps Engineering Guardrails (`photoviewer`, `snipping`, `calc`,
     `notepad`, `run`, `gadgets`, `shutdown`, `taskmgr`):
       - Pure Unix LF (`\n`), zero third-party pip imports
       - 100% 5-language (`en / zh-CN / zh-TW / ja / ko`) i18n strict key parity
       - All 8 external `.css` files + all inline CSS constants: balanced braces,
         zero unresolved template markers, zero GTK4-illegal web/St CSS properties
  2. Task Manager (`src/taskmgr/`) Hard Locks & Track A4 Pixel Polish Guards:
       - Permanent Win10 6-tab interior design lock (`processes / performance /
         startup / users / details / services`) + 4-tier amber heatmap exact hex
         palette (`#FFF4C4 / #FFE793 / #FFD666 / #FFC04D`) + 3-tier process tree
       - CLI `--tab <tab>` / `--tab=<tab>` / `-t <tab>` / `--compact` / `--detailed` /
         `--perf-card` routing via headless `parse_cli_args()` (explicit regression
         guard for the baseline `--tab performance` space-separated bug)
       - Full migration of top menubar (`File / Options / View`) and all 6 context
         menus to shared `common.aero7_window.Win32MenuPopover` (with checkmarks,
         radio dots, cascading submenus, and zero raw `Gtk.Popover()`)
       - Window `notify::is-active` unfocused frame/table/tabstrip sync & dynamic glass
       - Performance `charts.py` 0.5px pixel-aligned grid, vertical fill gradient,
         anti-aliased curves, and auto-scaling ladders (`pick_network_scale` / `pick_disk_scale`)
       - `prefs.py` atomic LF persistence & `sys_backend.py` 100% backward compatibility
  3. Calculator Pure Logic Headless Unit Tests (`src/apps/calc/aero7_calc.py`):
       - `CalcEngine` (Standard / Scientific / Programmer bit-toggle & base math),
         `convert_unit_value()`, `format_decimal_clean()`, `add_months_clamped()`,
         `compute_date_diff()`, `add_or_subtract_date()`
  4. Cross-Track Non-Negotiable Locks & Smooth Pre-Merge Guards (Track A1 / A2 / A3):
       - Always enforces frozen existing regression locks (`photoviewer.css` sprite
         order, `shutdown` 628x310 / `#f0f0f0` banner constants, M12 shared primitives)
       - Smoothly guards Track A1 / A2 / A3 M14 features before final merge (zero
         false positives pre-merge; ready to tighten into unconditional assertions
         upon coordinator integration).
"""

from __future__ import annotations

import ast
import datetime
from decimal import Decimal
import importlib.util
import inspect
import re
import sys
import tempfile
import types
import unittest
from pathlib import Path
from typing import Any

REPO_ROOT = Path(__file__).resolve().parents[1]
SRC_DIR = REPO_ROOT / "src"
APPS_DIR = SRC_DIR / "apps"
COMMON_DIR = APPS_DIR / "common"
TASKMGR_DIR = SRC_DIR / "taskmgr"
CONTRACT_DOC = REPO_ROOT / "docs" / "M14_ACCESSORIES_PARITY_CONTRACT.md"

LANGS = ("en", "zh-CN", "zh-TW", "ja", "ko")

M14_APP_DIRS: dict[str, Path] = {
    "photoviewer": APPS_DIR / "photoviewer",
    "snipping": APPS_DIR / "snipping",
    "calc": APPS_DIR / "calc",
    "notepad": APPS_DIR / "notepad",
    "run": APPS_DIR / "run",
    "gadgets": APPS_DIR / "gadgets",
    "shutdown": APPS_DIR / "shutdown",
    "taskmgr": TASKMGR_DIR,
}

M14_EXTERNAL_CSS: dict[str, Path] = {
    "photoviewer.css": APPS_DIR / "photoviewer" / "photoviewer.css",
    "snipping.css": APPS_DIR / "snipping" / "snipping.css",
    "calc.css": APPS_DIR / "calc" / "calc.css",
    "notepad.css": APPS_DIR / "notepad" / "notepad.css",
    "run.css": APPS_DIR / "run" / "run.css",
    "gadgets.css": APPS_DIR / "gadgets" / "gadgets.css",
    "shutdown.css": APPS_DIR / "shutdown" / "shutdown.css",
    "taskmgr.css": TASKMGR_DIR / "taskmgr.css",
}

M14_I18N_DICTS: tuple[tuple[Path, str], ...] = (
    (APPS_DIR / "photoviewer" / "aero7_photoviewer.py", "STRINGS"),
    (APPS_DIR / "snipping" / "aero7_snipping.py", "STRINGS"),
    (APPS_DIR / "calc" / "aero7_calc.py", "STRINGS"),
    (APPS_DIR / "notepad" / "aero7_notepad.py", "STRINGS"),
    (APPS_DIR / "run" / "aero7_run.py", "RUN_STRINGS"),
    (APPS_DIR / "gadgets" / "gadget_widgets.py", "GADGET_STRINGS"),
    (APPS_DIR / "shutdown" / "aero7_shutdown.py", "SHUTDOWN_STRINGS"),
    (TASKMGR_DIR / "i18n.py", "STRINGS"),
)

# Forbidden non-GTK4 CSS properties per M14 Contract §1.2
FORBIDDEN_GTK4_CSS_RULES: tuple[tuple[str, str], ...] = (
    (r"(?<![a-zA-Z0-9_-])cursor\s*:", "cursor is invalid in GTK4 CSS"),
    (r"(?<![a-zA-Z0-9_-])text-decoration\s*:", "text-decoration shorthand is invalid in GTK4 CSS (use text-decoration-line)"),
    (r"(?<![a-zA-Z0-9_-])user-select\s*:", "user-select is invalid in GTK4 CSS"),
    (r"(?<![a-zA-Z0-9_-])box-sizing\s*:", "box-sizing is invalid in GTK4 CSS"),
    (r"(?<![a-zA-Z0-9_-])position\s*:", "position is invalid in GTK4 CSS"),
    (r"(?<![a-zA-Z0-9_-])overflow(?:-[xy])?\s*:", "overflow is invalid in GTK4 CSS"),
    (r"(?<![a-zA-Z0-9_-])white-space\s*:", "white-space is invalid in GTK4 CSS"),
    (r"(?<![a-zA-Z0-9_-])z-index\s*:", "z-index is invalid in GTK4 CSS"),
    (r"(?<![a-zA-Z0-9_-])gap\s*:", "gap is invalid in GTK4 CSS"),
    (r"(?<![a-zA-Z0-9_-])flex(?:-[a-z]+)?\s*:", "flex* properties are invalid in GTK4 CSS"),
    (r"(?<![a-zA-Z0-9_-])align-items\s*:", "align-items is invalid in GTK4 CSS"),
    (r"(?<![a-zA-Z0-9_-])justify-content\s*:", "justify-content is invalid in GTK4 CSS"),
    (r"(?<![a-zA-Z0-9_-])backdrop-filter\s*:", "backdrop-filter is invalid in GTK4 CSS"),
    (r"(?<![a-zA-Z0-9_-])display\s*:", "display is invalid in GTK4 CSS"),
    (r"(?<![a-zA-Z0-9_-])grid-template", "grid-template is invalid in GTK4 CSS"),
    (r"(?<![a-zA-Z0-9_-])background-gradient-direction\s*:", "St CSS gradient syntax is invalid in GTK4 CSS"),
    (r"box-shadow\s*:[^;{}]*,\s*;", "trailing comma in box-shadow is invalid in GTK4 CSS"),
    (r"box-shadow\s*:[^;{}]*\bnone\s*,", "mixing 'none' with comma in box-shadow is invalid in GTK4 CSS"),
)


def _load_module(name: str, path: Path) -> Any:
    spec = importlib.util.spec_from_file_location(name, path)
    assert spec and spec.loader
    mod = importlib.util.module_from_spec(spec)
    sys.modules[name] = mod
    spec.loader.exec_module(mod)
    return mod


def _make_gtk_cairo_stubs() -> dict[str, types.ModuleType]:
    """Minimal PyGObject (`gi.repository`) + `cairo` stubs for pure headless Windows/CI tests."""

    class _DummyWidget:
        def __init__(self, *args: Any, **kwargs: Any) -> None:
            pass

    class _DummyDisplay:
        @staticmethod
        def get_default() -> None:
            return None

    gtk_mod = types.SimpleNamespace(
        Application=_DummyWidget,
        ApplicationWindow=_DummyWidget,
        Window=_DummyWidget,
        Popover=_DummyWidget,
        Box=_DummyWidget,
        Grid=_DummyWidget,
        Frame=_DummyWidget,
        Notebook=_DummyWidget,
        DrawingArea=_DummyWidget,
        CheckButton=_DummyWidget,
        Button=_DummyWidget,
        ToggleButton=_DummyWidget,
        Label=_DummyWidget,
        Entry=_DummyWidget,
        Image=_DummyWidget,
        Stack=_DummyWidget,
        Scrollbar=_DummyWidget,
        ScrolledWindow=_DummyWidget,
        ListBox=_DummyWidget,
        ListBoxRow=_DummyWidget,
        DropDown=_DummyWidget,
        Scale=_DummyWidget,
        Separator=_DummyWidget,
        SpinButton=_DummyWidget,
        Overlay=_DummyWidget,
        WindowHandle=_DummyWidget,
        WindowControls=_DummyWidget,
        GestureClick=_DummyWidget,
        GestureDrag=_DummyWidget,
        EventControllerKey=_DummyWidget,
        EventControllerMotion=_DummyWidget,
        EventControllerScroll=_DummyWidget,
        FileDialog=_DummyWidget,
        FileFilter=_DummyWidget,
        CssProvider=_DummyWidget,
        StyleContext=types.SimpleNamespace(add_provider_for_display=lambda *_a, **_kw: None),
        IconTheme=types.SimpleNamespace(get_for_display=lambda _d: None),
        StringList=types.SimpleNamespace(new=lambda items: list(items)),
        Adjustment=_DummyWidget,
        Widget=_DummyWidget,
        Orientation=types.SimpleNamespace(HORIZONTAL=0, VERTICAL=1),
        Align=types.SimpleNamespace(FILL=0, START=1, END=2, CENTER=3),
        PackType=types.SimpleNamespace(START=0, END=1),
        PolicyType=types.SimpleNamespace(ALWAYS=0, AUTOMATIC=1, NEVER=2),
        SelectionMode=types.SimpleNamespace(NONE=0, SINGLE=1),
        PositionType=types.SimpleNamespace(LEFT=0, RIGHT=1, TOP=2, BOTTOM=3),
        StackTransitionType=types.SimpleNamespace(NONE=0),
        PropagationPhase=types.SimpleNamespace(CAPTURE=1),
        EventControllerScrollFlags=types.SimpleNamespace(VERTICAL=2),
        IconLookupFlags=types.SimpleNamespace(NONE=0),
        TextDirection=types.SimpleNamespace(LTR=1),
        STYLE_PROVIDER_PRIORITY_USER=800,
    )
    gdk_mod = types.SimpleNamespace(
        Display=_DummyDisplay,
        Rectangle=_DummyWidget,
        Cursor=types.SimpleNamespace(new_from_name=lambda _n: None),
        ModifierType=types.SimpleNamespace(CONTROL_MASK=4, SHIFT_MASK=1, ALT_MASK=8),
        ScrollUnit=types.SimpleNamespace(SURFACE=1),
        KEY_Down=0xFF54,
        KEY_Up=0xFF52,
        KEY_Left=0xFF51,
        KEY_Right=0xFF53,
        KEY_Page_Down=0xFF56,
        KEY_Page_Up=0xFF55,
        KEY_Home=0xFF50,
        KEY_End=0xFF57,
        KEY_Delete=0xFFFF,
        KEY_Escape=0xFF1B,
        KEY_Tab=0xFF09,
        KEY_ISO_Left_Tab=0xFE20,
        KEY_F5=0xFFC2,
        KEY_Control_L=0xFFE3,
        KEY_Control_R=0xFFE4,
        KEY_f=0x66,
        KEY_F=0x46,
    )
    gio_mod = types.SimpleNamespace(
        ApplicationFlags=types.SimpleNamespace(HANDLES_COMMAND_LINE=8, FLAGS_NONE=0),
        ApplicationCommandLine=_DummyWidget,
        Settings=_DummyWidget,
        SettingsSchemaSource=types.SimpleNamespace(get_default=lambda: None),
        ListStore=types.SimpleNamespace(new=lambda *_a: _DummyWidget()),
        File=types.SimpleNamespace(new_for_path=lambda p: p),
        AsyncResult=_DummyWidget,
    )
    glib_mod = types.SimpleNamespace(
        idle_add=lambda *_a, **_kw: 0,
        timeout_add=lambda *_a, **_kw: 0,
        source_remove=lambda *_a, **_kw: False,
        Source=types.SimpleNamespace(remove=lambda *_a, **_kw: False),
    )
    pango_mod = types.SimpleNamespace(
        SCALE=1024,
        Alignment=types.SimpleNamespace(LEFT=0, CENTER=1, RIGHT=2),
        Weight=types.SimpleNamespace(NORMAL=400, SEMIBOLD=600, BOLD=700),
        EllipsizeMode=types.SimpleNamespace(NONE=0, START=1, MIDDLE=2, END=3),
        FontDescription=_DummyWidget,
        Layout=_DummyWidget,
    )
    pangocairo_mod = types.SimpleNamespace(
        create_layout=lambda _cr: _DummyWidget(),
        show_layout=lambda _cr, _lay: None,
    )
    gdkpixbuf_mod = types.SimpleNamespace(Pixbuf=_DummyWidget)

    gi_mod = types.ModuleType("gi")
    gi_mod.require_version = lambda *_a, **_kw: None  # type: ignore[attr-defined]
    repo_mod = types.ModuleType("gi.repository")
    repo_mod.Gtk = gtk_mod  # type: ignore[attr-defined]
    repo_mod.Gdk = gdk_mod  # type: ignore[attr-defined]
    repo_mod.GdkPixbuf = gdkpixbuf_mod  # type: ignore[attr-defined]
    repo_mod.Gio = gio_mod  # type: ignore[attr-defined]
    repo_mod.GLib = glib_mod  # type: ignore[attr-defined]
    repo_mod.GObject = types.SimpleNamespace()  # type: ignore[attr-defined]
    repo_mod.Pango = pango_mod  # type: ignore[attr-defined]
    repo_mod.PangoCairo = pangocairo_mod  # type: ignore[attr-defined]
    gi_mod.repository = repo_mod  # type: ignore[attr-defined]

    cairo_mod = types.ModuleType("cairo")
    cairo_mod.ImageSurface = _DummyWidget  # type: ignore[attr-defined]
    cairo_mod.Context = _DummyWidget  # type: ignore[attr-defined]
    cairo_mod.LinearGradient = _DummyWidget  # type: ignore[attr-defined]
    cairo_mod.RadialGradient = _DummyWidget  # type: ignore[attr-defined]
    cairo_mod.FORMAT_ARGB32 = 0  # type: ignore[attr-defined]
    cairo_mod.LINE_CAP_ROUND = 1  # type: ignore[attr-defined]
    cairo_mod.LINE_JOIN_ROUND = 1  # type: ignore[attr-defined]
    cairo_mod.ANTIALIAS_DEFAULT = 0  # type: ignore[attr-defined]
    cairo_mod.ANTIALIAS_NONE = 1  # type: ignore[attr-defined]
    cairo_mod.ANTIALIAS_BEST = 6  # type: ignore[attr-defined]
    cairo_mod.FONT_SLANT_NORMAL = 0  # type: ignore[attr-defined]
    cairo_mod.FONT_WEIGHT_NORMAL = 0  # type: ignore[attr-defined]

    return {
        "gi": gi_mod,
        "gi.repository": repo_mod,
        "cairo": cairo_mod,
    }


def _import_headless_with_stubs(
    loader: Any,
    extra_paths: tuple[Path, ...] = (),
    ephemeral_modules: tuple[str, ...] = (),
) -> Any:
    """Run `loader()` with GTK/Cairo stubs if PyGObject/Cairo is absent, restoring sys.modules."""
    added_paths: list[str] = []
    for p in extra_paths:
        sp = str(p)
        if sp not in sys.path:
            sys.path.insert(0, sp)
            added_paths.append(sp)

    need_stubs = False
    try:
        __import__("cairo")
        import gi as _gi  # type: ignore[import-not-found]
        _gi.require_version("Gtk", "4.0")
        from gi.repository import Gtk as _Gtk, PangoCairo as _PC  # noqa: F401
    except Exception:
        need_stubs = True

    injected: dict[str, Any] = {}
    if need_stubs:
        for mod_name, stub in _make_gtk_cairo_stubs().items():
            injected[mod_name] = sys.modules.get(mod_name)
            sys.modules[mod_name] = stub

    saved_eph: dict[str, Any] = {}
    for mname in ephemeral_modules:
        if mname in sys.modules:
            saved_eph[mname] = sys.modules.pop(mname)

    try:
        return loader()
    finally:
        for mname in ephemeral_modules:
            sys.modules.pop(mname, None)
        for mname, prev in saved_eph.items():
            sys.modules[mname] = prev
        for mod_name, prev in injected.items():
            if prev is None:
                sys.modules.pop(mod_name, None)
            else:
                sys.modules[mod_name] = prev
        for sp in added_paths:
            try:
                sys.path.remove(sp)
            except ValueError:
                pass


def _extract_top_level_str_dict(py_path: Path, dict_name: str) -> dict[str, dict[str, str]]:
    """AST-extract `{lang: {key: value}}` string dict without executing GTK imports."""
    tree = ast.parse(py_path.read_text(encoding="utf-8"))
    for node in tree.body:
        target_name = ""
        val: ast.AST | None = None
        if isinstance(node, ast.Assign) and len(node.targets) == 1 and isinstance(node.targets[0], ast.Name):
            target_name = node.targets[0].id
            val = node.value
        elif isinstance(node, ast.AnnAssign) and isinstance(node.target, ast.Name):
            target_name = node.target.id
            val = node.value
        if target_name == dict_name and isinstance(val, ast.Dict):
            out: dict[str, dict[str, str]] = {}
            for kn, vn in zip(val.keys, val.values):
                if isinstance(kn, ast.Constant) and isinstance(kn.value, str) and isinstance(vn, ast.Dict):
                    entry: dict[str, str] = {}
                    for ik, iv in zip(vn.keys, vn.values):
                        if isinstance(ik, ast.Constant) and isinstance(ik.value, str):
                            entry[ik.value] = iv.value if isinstance(iv, ast.Constant) and isinstance(iv.value, str) else ""
                    out[kn.value] = entry
            return out
    return {}


def _extract_inline_css_constants(py_path: Path) -> list[tuple[str, str]]:
    """AST-extract inline CSS string constants (module/class/function `*_CSS`) & `load_from_string` literals."""
    tree = ast.parse(py_path.read_text(encoding="utf-8"))
    found: list[tuple[str, str]] = []
    for node in ast.walk(tree):
        target_name = ""
        val: ast.AST | None = None
        if isinstance(node, ast.Assign) and len(node.targets) == 1 and isinstance(node.targets[0], ast.Name):
            target_name = node.targets[0].id
            val = node.value
        elif isinstance(node, ast.AnnAssign) and isinstance(node.target, ast.Name):
            target_name = node.target.id
            val = node.value
        if (
            target_name
            and "CSS" in target_name.upper()
            and isinstance(val, ast.Constant)
            and isinstance(val.value, str)
            and "{" in val.value
        ):
            found.append((f"{py_path.name}:{target_name}", val.value))
        elif isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute):
            if node.func.attr in ("load_from_string", "load_css_string") and node.args:
                arg0 = node.args[-1]
                if isinstance(arg0, ast.Constant) and isinstance(arg0.value, str) and "{" in arg0.value:
                    found.append((f"{py_path.name}:L{getattr(node, 'lineno', 0)}", arg0.value))
    return found


def _get_ast_class(tree: ast.Module, class_name: str) -> ast.ClassDef | None:
    for node in tree.body:
        if isinstance(node, ast.ClassDef) and node.name == class_name:
            return node
    return None


def _get_ast_method(cls_node: ast.ClassDef, method_name: str) -> ast.FunctionDef | None:
    for node in cls_node.body:
        if isinstance(node, ast.FunctionDef) and node.name == method_name:
            return node
    return None


def _assert_valid_gtk4_css(tc: unittest.TestCase, label: str, css_text: str) -> None:
    tc.assertNotIn("{{", css_text, f"Unresolved template token in {label}")
    tc.assertNotIn("}}", css_text, f"Unresolved template token in {label}")
    stripped = re.sub(r"/\*.*?\*/", "", css_text, flags=re.DOTALL)
    tc.assertEqual(
        stripped.count("{"),
        stripped.count("}"),
        f"Unbalanced CSS braces in {label}",
    )
    for pattern, reason in FORBIDDEN_GTK4_CSS_RULES:
        m = re.search(pattern, stripped, flags=re.IGNORECASE)
        tc.assertIsNone(
            m,
            f"{label} violates GTK4 CSS grammar ({reason}): matched {m.group(0)!r}" if m else "",
        )


# ---------------------------------------------------------------------------
# 1. Suite-Wide M14 Engineering Guardrails (All 8 Apps)
# ---------------------------------------------------------------------------

class TestM14AllEightAppsEngineeringGuards(unittest.TestCase):
    def test_all_eight_m14_apps_pure_unix_lf_and_zero_third_party_imports(self) -> None:
        self.assertTrue(CONTRACT_DOC.is_file(), "Missing M14 contract doc")
        self.assertNotIn(b"\r\n", CONTRACT_DOC.read_bytes(), "M14 contract must use Unix LF")
        self.assertNotIn(b"\r\n", Path(__file__).resolve().read_bytes(), "Test file must use Unix LF")

        stdlib_names = set(getattr(sys, "stdlib_module_names", set()))
        allowed_local = {
            "gi",
            "cairo",
            "common",
            "aero7_window",
            "aero7_nav_bar",
            "sys_backend",
            "charts",
            "i18n",
            "prefs",
            "win10_table",
            "gadgets_core",
            "gadget_widgets",
            "aero7_taskmgr",
            "aero7_photoviewer",
            "aero7_snipping",
            "aero7_calc",
            "aero7_notepad",
            "aero7_run",
            "aero7_gadgets",
            "aero7_shutdown",
        }

        checked_py = 0
        checked_css = 0
        for app_name, app_dir in M14_APP_DIRS.items():
            self.assertTrue(app_dir.is_dir(), f"Missing M14 app directory for {app_name}: {app_dir}")
            for path in sorted(app_dir.rglob("*")):
                if not path.is_file() or "__pycache__" in path.parts:
                    continue
                if path.suffix not in (".py", ".css", ".tmpl"):
                    continue
                raw = path.read_bytes()
                self.assertNotIn(
                    b"\r\n",
                    raw,
                    f"{path.relative_to(REPO_ROOT)} must use pure Unix LF (found CRLF)",
                )
                if path.suffix == ".css":
                    checked_css += 1
                elif path.suffix == ".py":
                    checked_py += 1
                    tree = ast.parse(raw.decode("utf-8"), filename=str(path))
                    for node in ast.walk(tree):
                        if isinstance(node, ast.Import):
                            for alias in node.names:
                                top = alias.name.split(".")[0]
                                self.assertTrue(
                                    top in stdlib_names or top in allowed_local,
                                    f"Forbidden third-party import '{top}' in {path.relative_to(REPO_ROOT)}",
                                )
                        elif isinstance(node, ast.ImportFrom) and node.module and node.level == 0:
                            top = node.module.split(".")[0]
                            self.assertTrue(
                                top in stdlib_names or top in allowed_local,
                                f"Forbidden third-party import '{top}' in {path.relative_to(REPO_ROOT)}",
                            )

        self.assertGreaterEqual(checked_py, 15, "Expected >=15 Python modules across the 8 M14 apps")
        self.assertEqual(checked_css, 8, "Expected exactly 8 external CSS stylesheets across M14 apps")

    def test_all_eight_m14_apps_strict_5lang_i18n_parity(self) -> None:
        self.assertEqual(len(M14_I18N_DICTS), 8)
        for py_path, dict_name in M14_I18N_DICTS:
            self.assertTrue(py_path.is_file(), f"Missing i18n source: {py_path}")
            table = _extract_top_level_str_dict(py_path, dict_name)
            self.assertEqual(
                set(table.keys()),
                set(LANGS),
                f"{py_path.relative_to(REPO_ROOT)}:{dict_name} missing languages",
            )
            en_keys = set(table["en"].keys())
            self.assertGreater(len(en_keys), 10, f"{py_path.name}:{dict_name} unexpectedly small")
            for lg in LANGS:
                lg_keys = set(table[lg].keys())
                missing = en_keys - lg_keys
                extra = lg_keys - en_keys
                self.assertEqual(
                    lg_keys,
                    en_keys,
                    f"{py_path.name}:{dict_name}[{lg!r}] drift: missing={sorted(missing)[:5]}, extra={sorted(extra)[:5]}",
                )
                for k, v in table[lg].items():
                    self.assertTrue(
                        isinstance(v, str) and v.strip(),
                        f"Empty translation {py_path.name}:{dict_name}[{lg!r}][{k!r}]",
                    )

    def test_all_eight_external_css_and_inline_css_zero_gtk4_illegal_properties(self) -> None:
        bundles: list[tuple[str, str]] = []
        for label, css_path in M14_EXTERNAL_CSS.items():
            self.assertTrue(css_path.is_file(), f"Missing stylesheet: {css_path}")
            bundles.append((label, css_path.read_text(encoding="utf-8")))

        # Collect any inline CSS constants / literals across all 8 apps' Python files
        for app_dir in M14_APP_DIRS.values():
            for py_path in sorted(app_dir.rglob("*.py")):
                if "__pycache__" in py_path.parts:
                    continue
                for lbl, css_val in _extract_inline_css_constants(py_path):
                    bundles.append((lbl, css_val))

        self.assertEqual(len(M14_EXTERNAL_CSS), 8)
        self.assertGreaterEqual(len(bundles), 8)

        for label, css_text in bundles:
            _assert_valid_gtk4_css(self, label, css_text)


# ---------------------------------------------------------------------------
# 2. Task Manager Permanent Win10 Design Lock & Track A4 Pixel Polish Guards
# ---------------------------------------------------------------------------

class TestM14TaskManagerParityAndLocks(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.prefs_mod = _load_module("aero7_m14_taskmgr_prefs", TASKMGR_DIR / "prefs.py")
        cls.i18n_mod = _load_module("aero7_m14_taskmgr_i18n", TASKMGR_DIR / "i18n.py")
        cls.sb_mod = _load_module("aero7_m14_taskmgr_sys_backend", TASKMGR_DIR / "sys_backend.py")

        def _load_taskmgr_gui_modules() -> tuple[Any, Any, Any]:
            charts = _load_module("charts", TASKMGR_DIR / "charts.py")
            w10 = _load_module("win10_table", TASKMGR_DIR / "win10_table.py")
            tm = _load_module("aero7_m14_taskmgr_main", TASKMGR_DIR / "aero7_taskmgr.py")
            return charts, w10, tm

        cls.charts_mod, cls.w10_mod, cls.tm_mod = _import_headless_with_stubs(
            _load_taskmgr_gui_modules,
            extra_paths=(TASKMGR_DIR, COMMON_DIR),
            ephemeral_modules=("charts", "win10_table", "aero7_window", "aero7_m14_taskmgr_main"),
        )

    def test_permanent_win10_six_tab_design_lock(self) -> None:
        """Non-negotiable product design lock: Aero7 glass frame + 1:1 Win10 6-tab interior."""
        expected_tabs = ("processes", "performance", "startup", "users", "details", "services")
        self.assertEqual(self.prefs_mod.VALID_TABS, expected_tabs)

        # Verify 5-language Win10 tab keys exist and zh-CN preserves Win10 6-tab names (NOT Win7)
        strings = self.i18n_mod.STRINGS
        zh = strings["zh-CN"]
        self.assertEqual(
            (
                zh["tab.processes"],
                zh["tab.performance"],
                zh["tab.startup"],
                zh["tab.users"],
                zh["tab.details"],
                zh["tab.services"],
            ),
            ("进程", "性能", "启动", "用户", "详细信息", "服务"),
        )
        # Ensure we never regressed to Win7's "应用程序" or "联网" tabs
        for k in zh:
            if k.startswith("tab."):
                self.assertNotIn(zh[k], ("应用程序", "联网"), f"Forbidden Win7 tab detected: {k}={zh[k]!r}")

        # Verify aero7_taskmgr.py instantiates Win10TabStrip with all 6 Win10 tabs in order
        tm_src = (TASKMGR_DIR / "aero7_taskmgr.py").read_text(encoding="utf-8")
        m = re.search(r"Win10TabStrip\s*\(\s*\[(.*?)\]", tm_src, flags=re.DOTALL)
        self.assertIsNotNone(m, "Win10TabStrip construction missing")
        assert m is not None
        tab_ids = tuple(re.findall(r'\(\s*"([a-z]+)"\s*,', m.group(1)))
        self.assertEqual(tab_ids, expected_tabs)

        # Verify 3-tier Win10 process grouping keys & Performance Cairo charts remain intact
        for token in (
            'group.apps',
            'group.background',
            'group.system',
            'SparklineCanvas',
            'PerfGraphCanvas',
            'MultiCoreGridCanvas',
            'MemoryCompositionBar',
        ):
            self.assertIn(token, tm_src, f"Win10 Task Manager interior lock broken: missing {token}")

    def test_win10_four_tier_amber_heatmap_and_header_clearance(self) -> None:
        """Verify calibrated 4-tier amber heatmap (#FFF4C4/#FFE793/#FFD666/#FFC04D) & header sort arrow spacing."""
        self.assertEqual(
            self.w10_mod.HEATMAP_TIERS_HEX,
            ("#FFF4C4", "#FFE793", "#FFD666", "#FFC04D"),
        )
        self.assertEqual(len(self.w10_mod.HEATMAP_TIERS_RGBA), 4)
        self.assertGreaterEqual(
            self.w10_mod.HEADER_HEIGHT_TWO_LINE,
            50,
            "Two-line Processes summary header must be >=50px so sort chevron never cramps top edge",
        )

        # Header 0% stays pure white; higher loads climb monotonically through 4 amber tiers
        self.assertEqual(self.w10_mod._heatmap_rgba(0.0, is_header=True), (1.0, 1.0, 1.0, 1.0))
        self.assertEqual(self.w10_mod._heatmap_rgba(0.10, is_header=True), self.w10_mod.HEATMAP_TIERS_RGBA[0])
        self.assertEqual(self.w10_mod._heatmap_rgba(0.35, is_header=True), self.w10_mod.HEATMAP_TIERS_RGBA[1])
        self.assertEqual(self.w10_mod._heatmap_rgba(0.65, is_header=True), self.w10_mod.HEATMAP_TIERS_RGBA[2])
        self.assertEqual(self.w10_mod._heatmap_rgba(0.90, is_header=True), self.w10_mod.HEATMAP_TIERS_RGBA[3])

        # Body 0% uses Win10 warm cream base; rising load steps cleanly across all 4 tiers
        self.assertEqual(self.w10_mod._heatmap_rgba(0.0, is_header=False), self.w10_mod.HEATMAP_BASE_CREAM)
        self.assertEqual(self.w10_mod._heatmap_rgba(0.05, is_header=False), self.w10_mod.HEATMAP_TIERS_RGBA[0])
        self.assertEqual(self.w10_mod._heatmap_rgba(0.20, is_header=False), self.w10_mod.HEATMAP_TIERS_RGBA[1])
        self.assertEqual(self.w10_mod._heatmap_rgba(0.50, is_header=False), self.w10_mod.HEATMAP_TIERS_RGBA[2])
        self.assertEqual(self.w10_mod._heatmap_rgba(0.85, is_header=False), self.w10_mod.HEATMAP_TIERS_RGBA[3])

    def test_cli_tab_and_compact_routing_parser(self) -> None:
        """Regression guard for `--tab performance` (space-separated & `=`), all 6 tabs, and `--compact`."""
        parse = self.tm_mod.parse_cli_args

        # Explicit regression test for baseline bug: `--tab performance` with a space!
        opts_perf_space = parse(["--tab", "performance"])
        self.assertEqual(opts_perf_space.tab, "performance")
        self.assertIsNone(opts_perf_space.compact)

        # Equals syntax and short flag across all 6 Win10 tabs
        for tab_id in self.prefs_mod.VALID_TABS:
            self.assertEqual(parse(["--tab", tab_id]).tab, tab_id)
            self.assertEqual(parse([f"--tab={tab_id}"]).tab, tab_id)
            self.assertEqual(parse(["-t", tab_id]).tab, tab_id)
            self.assertEqual(parse(["--tab", tab_id.upper()]).tab, tab_id)

        # Friendly aliases & graceful unknown tab handling
        self.assertEqual(parse(["--tab", "perf"]).tab, "performance")
        self.assertEqual(parse(["--tab", "proc"]).tab, "processes")
        self.assertEqual(parse(["--tab", "svc"]).tab, "services")
        self.assertIsNone(parse(["--tab", "nonexistent"]).tab)
        self.assertIsNone(parse(["--tab"]).tab)

        # Compact / Detailed & combined flags
        self.assertTrue(parse(["--compact"]).compact)
        self.assertFalse(parse(["--detailed"]).compact)
        combo = parse(["--tab", "services", "--compact"])
        self.assertEqual(combo.tab, "services")
        self.assertTrue(combo.compact)

        # Performance hardware card shortcut implicitly targets performance tab
        gpu_opts = parse(["--perf-card", "gpu"])
        self.assertEqual(gpu_opts.tab, "performance")
        self.assertEqual(gpu_opts.perf_card, "gpu")

        # Verify do_command_line actually delegates to parse_cli_args
        tm_src = (TASKMGR_DIR / "aero7_taskmgr.py").read_text(encoding="utf-8")
        tree = ast.parse(tm_src)
        app_cls = _get_ast_class(tree, "Aero7TaskManagerApp")
        self.assertIsNotNone(app_cls)
        assert app_cls is not None
        cmd_meth = _get_ast_method(app_cls, "do_command_line")
        self.assertIsNotNone(cmd_meth)
        assert cmd_meth is not None
        cmd_src = ast.get_source_segment(tm_src, cmd_meth) or ""
        self.assertIn("parse_cli_args", cmd_src)

    def test_all_menus_migrated_to_win32_menu_popover(self) -> None:
        """Top File/Options/View bar and all 6 context menus must use Win32MenuPopover (zero raw Gtk.Popover)."""
        tm_src = (TASKMGR_DIR / "aero7_taskmgr.py").read_text(encoding="utf-8")
        self.assertIn("Win32MenuPopover", tm_src)
        self.assertNotIn(
            "Gtk.Popover()",
            tm_src,
            "aero7_taskmgr.py must not instantiate raw Gtk.Popover(); use Win32MenuPopover",
        )

        tree = ast.parse(tm_src)
        win_cls = _get_ast_class(tree, "Aero7TaskManagerWindow")
        self.assertIsNotNone(win_cls)
        assert win_cls is not None

        for meth_name in (
            "_open_file_menu",
            "_open_options_menu",
            "_open_view_menu",
            "_on_proc_context_menu",
            "_on_users_context_menu",
            "_on_details_context_menu",
            "_on_startup_context_menu",
            "_on_services_context_menu",
            "_open_perf_graph_context",
        ):
            mnode = _get_ast_method(win_cls, meth_name)
            self.assertIsNotNone(mnode, f"Missing menu builder {meth_name}")
            assert mnode is not None
            msrc = ast.get_source_segment(tm_src, mnode) or ""
            self.assertIn(
                "_make_win32_menu",
                msrc,
                f"{meth_name} must build its menu via Win32MenuPopover (_make_win32_menu)",
            )

        # Verify Options checkmark ("Always on top") and View radio submenu ("Update speed")
        opt_src = ast.get_source_segment(tm_src, _get_ast_method(win_cls, "_open_options_menu")) or ""
        self.assertIn("checked=self.always_on_top", opt_src)
        view_src = ast.get_source_segment(tm_src, _get_ast_method(win_cls, "_open_view_menu")) or ""
        self.assertIn("add_submenu", view_src)
        self.assertIn("radio=True", view_src)

    def test_window_is_active_unfocused_frame_sync_and_css(self) -> None:
        tm_src = (TASKMGR_DIR / "aero7_taskmgr.py").read_text(encoding="utf-8")
        css_src = (TASKMGR_DIR / "taskmgr.css").read_text(encoding="utf-8")

        self.assertTrue(
            "ensure_dynamic_glass_sync" in tm_src or "Aero7AppWindow" in tm_src,
            "aero7_taskmgr.py must wire dynamic glass sync (directly or via Aero7AppWindow)",
        )
        self.assertIn('notify::is-active', tm_src)
        self.assertIn("aero7-tm-inactive", tm_src)
        self.assertIn("set_window_active", tm_src)
        self.assertTrue(hasattr(self.w10_mod.Win10Table, "set_window_active"))
        self.assertTrue(hasattr(self.w10_mod.Win10TabStrip, "set_window_active"))

        # taskmgr.css mirrors :backdrop with .aero7-tm-inactive for frame, title, caption buttons, client
        self.assertIn("window.csd.aero7-taskmgr-window.aero7-tm-inactive", css_src)
        self.assertIn("window.aero7-taskmgr-window.aero7-tm-inactive .aero7-caption-wrap", css_src)
        self.assertIn("window.aero7-taskmgr-window.aero7-tm-inactive .aero7-tm-client", css_src)

    def test_charts_pixel_alignment_gradients_and_scaling_ladders(self) -> None:
        # Pure auto-scaling ladder checks
        self.assertEqual(self.charts_mod.pick_network_scale(50_000.0), (100_000.0, "100 Kbps"))
        self.assertEqual(self.charts_mod.pick_network_scale(9_000_000.0), (10_000_000.0, "10 Mbps"))
        self.assertEqual(self.charts_mod.pick_network_scale(800_000_000.0), (1_000_000_000.0, "1 Gbps"))

        self.assertEqual(self.charts_mod.pick_disk_scale(50 * 1024.0), (100 * 1024.0, "100 KB/s"))
        self.assertEqual(self.charts_mod.pick_disk_scale(4 * 1024 * 1024.0), (10 * 1024 * 1024.0, "10 MB/s"))
        self.assertEqual(self.charts_mod.pick_disk_scale(800 * 1024 * 1024.0), (1024 * 1024 * 1024.0, "1 GB/s"))

        self.assertEqual(set(self.charts_mod.PALETTES.keys()), {"cpu", "memory", "disk", "network", "gpu"})

        charts_src = (TASKMGR_DIR / "charts.py").read_text(encoding="utf-8")
        self.assertIn("ANTIALIAS_NONE", charts_src, "charts.py must snap 1px grid/borders with ANTIALIAS_NONE")
        self.assertIn("LinearGradient", charts_src, "charts.py must use translucent vertical fill gradient")
        self.assertIn("+ 0.5", charts_src, "charts.py must 0.5px pixel-align grid lines")

    def test_prefs_atomic_lf_persistence_roundtrip(self) -> None:
        with tempfile.TemporaryDirectory(prefix="aero7_m14_prefs_") as td:
            pfile = Path(td) / "prefs.json"
            p = self.prefs_mod.TaskMgrPrefs(
                window_width=1120,
                window_height=740,
                active_tab="performance",
                compact_mode=False,
                update_speed="high",
                always_on_top=True,
                cpu_logical_view=True,
                selected_perf_key="memory",
            )
            self.assertTrue(self.prefs_mod.save_prefs(p, pfile))
            self.assertNotIn(b"\r\n", pfile.read_bytes(), "Saved prefs.json must use Unix LF")
            loaded = self.prefs_mod.load_prefs(pfile)
            self.assertEqual(loaded.window_width, 1120)
            self.assertEqual(loaded.active_tab, "performance")
            self.assertEqual(loaded.update_speed, "high")
            self.assertTrue(loaded.always_on_top)
            self.assertTrue(loaded.cpu_logical_view)
            self.assertEqual(loaded.selected_perf_key, "memory")

            # Invalid input safely falls back to defaults
            bad = self.prefs_mod.TaskMgrPrefs.from_dict({"active_tab": "win7_legacy", "update_speed": "turbo"})
            self.assertEqual(bad.active_tab, "processes")
            self.assertEqual(bad.update_speed, "normal")

    def test_sys_backend_public_pure_api_backward_compatibility(self) -> None:
        """Enforce M14 Contract §1.3: 100% compatibility with tests/test_backends_unit.py imports."""
        required_callables = (
            "parse_proc_stat",
            "parse_proc_meminfo",
            "parse_proc_pid_stat",
            "parse_proc_diskstats",
            "parse_proc_net_dev",
            "parse_desktop_file",
            "format_bytes",
            "format_mb",
            "format_gb",
            "format_bps_rate",
            "format_net_bits",
            "format_uptime",
        )
        for name in required_callables:
            fn = getattr(self.sb_mod, name, None)
            self.assertTrue(callable(fn), f"sys_backend.py missing required pure function: {name}")

        # Verify signature parameter counts remain compatible
        self.assertGreaterEqual(len(inspect.signature(self.sb_mod.parse_desktop_file).parameters), 2)
        self.assertEqual(self.sb_mod.format_uptime(3661), "0:01:01:01")
        self.assertEqual(self.sb_mod.format_bytes(1024), "1.0 KB")


# ---------------------------------------------------------------------------
# 3. Calculator Pure Calculation Engine Headless Unit Tests
# ---------------------------------------------------------------------------

class TestM14CalcPureEngine(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.calc_mod = _import_headless_with_stubs(
            lambda: _load_module("aero7_m14_calc", APPS_DIR / "calc" / "aero7_calc.py"),
            extra_paths=(APPS_DIR, COMMON_DIR),
            ephemeral_modules=("common", "common.aero7_window", "aero7_m14_calc"),
        )

    def test_unit_conversion_and_decimal_formatting(self) -> None:
        # Locate Temperature category dynamically so ordering tweaks never break tests
        temp_idx = next(
            i for i, (ck, _units) in enumerate(self.calc_mod.UNIT_CATEGORIES) if ck == "cat.temperature"
        )
        units = [uk for uk, _fac in self.calc_mod.UNIT_CATEGORIES[temp_idx][1]]
        c_idx = units.index("u.c")
        f_idx = units.index("u.f")
        k_idx = units.index("u.k")

        self.assertEqual(self.calc_mod.convert_unit_value(temp_idx, c_idx, f_idx, Decimal("100")), Decimal("212"))
        self.assertEqual(self.calc_mod.convert_unit_value(temp_idx, f_idx, c_idx, Decimal("32")), Decimal("0"))
        self.assertEqual(self.calc_mod.convert_unit_value(temp_idx, c_idx, k_idx, Decimal("0")), Decimal("273.15"))

        self.assertEqual(self.calc_mod.format_decimal_clean(Decimal("0.000")), "0")
        self.assertEqual(self.calc_mod.format_decimal_clean(Decimal("-0.0")), "0")
        self.assertEqual(self.calc_mod.format_decimal_clean(Decimal("12.3400")), "12.34")
        self.assertEqual(self.calc_mod.format_decimal_clean(Decimal("NaN")), "0")
        self.assertIn("e+", self.calc_mod.format_decimal_clean(Decimal("12345"), force_sci=True))

    def test_calendar_date_math_helpers(self) -> None:
        # Jan 31 + 1 month clamps cleanly to Feb 28 (non-leap) and Feb 29 (leap year)
        self.assertEqual(self.calc_mod.add_months_clamped(datetime.date(2025, 1, 31), 1), datetime.date(2025, 2, 28))
        self.assertEqual(self.calc_mod.add_months_clamped(datetime.date(2024, 1, 31), 1), datetime.date(2024, 2, 29))

        diff = self.calc_mod.compute_date_diff(datetime.date(2026, 1, 1), datetime.date(2027, 2, 10))
        self.assertEqual(diff[:4], (1, 1, 1, 2))
        self.assertEqual(diff[4], (datetime.date(2027, 2, 10) - datetime.date(2026, 1, 1)).days)

        shifted = self.calc_mod.add_or_subtract_date(datetime.date(2026, 3, 15), 1, 2, 5, add=True)
        self.assertEqual(shifted, datetime.date(2027, 5, 20))

    def test_calc_engine_standard_scientific_and_programmer_modes(self) -> None:
        eng = self.calc_mod.CalcEngine()
        eng.digit_grouping = False

        # Standard arithmetic: 12 + 34 = 46
        for ch in "12":
            eng.input_digit(ch)
        eng.input_operator("+")
        for ch in "34":
            eng.input_digit(ch)
        eng.evaluate()
        self.assertEqual(eng.get_display_text(), "46")

        # Scientific precedence: 2 + 3 * 4 = 14
        eng.set_mode("scientific")
        eng.clear_all()
        eng.input_digit("2")
        eng.input_operator("+")
        eng.input_digit("3")
        eng.input_operator("*")
        eng.input_digit("4")
        eng.evaluate()
        self.assertEqual(eng.get_display_text(), "14")

        # Programmer mode: 0xFF And 0x0F = 0xF, plus bit toggle
        eng.set_mode("programmer")
        eng.clear_all()
        eng.set_prog_base(16)
        eng.input_digit("F")
        eng.input_digit("F")
        eng.input_operator("And")
        eng.input_digit("0")
        eng.input_digit("F")
        eng.evaluate()
        self.assertEqual(eng.get_display_text(), "F")

        eng.toggle_bit(4)  # 0x0F ^ 0x10 = 0x1F
        self.assertEqual(eng.get_display_text(), "1F")


# ---------------------------------------------------------------------------
# 4. Frozen Existing Locks & Smooth Cross-Track Guards (Track A1 / A2 / A3)
# ---------------------------------------------------------------------------

class TestM14CrossTrackSmoothGuards(unittest.TestCase):
    def test_shared_m12_primitives_and_existing_regression_locks(self) -> None:
        """Unconditionally guard M12 shared primitives and existing M14 §1.3 regression locks."""
        win_tree = ast.parse((COMMON_DIR / "aero7_window.py").read_text(encoding="utf-8"))
        for cls_name in ("Aero7AppWindow", "Aero7DialogWindow", "Aero7PropertySheetDialog", "Win32MenuPopover"):
            self.assertIsNotNone(_get_ast_class(win_tree, cls_name), f"Missing shared primitive {cls_name}")

        # Lock 1: photoviewer.css sprite transparent disabled override MUST follow generic :disabled
        pv_css = (APPS_DIR / "photoviewer" / "photoviewer.css").read_text(encoding="utf-8")
        idx_generic = pv_css.find("button.pv-play-orb:disabled")
        idx_sprite = pv_css.find("button.pv-play-orb.pv-sprite-btn:disabled")
        self.assertGreaterEqual(idx_generic, 0)
        self.assertGreater(
            idx_sprite,
            idx_generic,
            "photoviewer.css must keep button.pv-play-orb.pv-sprite-btn:disabled after button.pv-play-orb:disabled",
        )

        # Lock 2: shutdown geometry (ADR-0003 Win7 125% UI baseline: 628x310 @ 100% integer scale) & seamless #f0f0f0 banner
        sd_py = (APPS_DIR / "shutdown" / "aero7_shutdown.py").read_text(encoding="utf-8")
        sd_css = (APPS_DIR / "shutdown" / "shutdown.css").read_text(encoding="utf-8")
        for token in (
            "DIALOG_WIDTH = 628",
            "DIALOG_HEIGHT = 310",
            "BANNER_HEIGHT = 90",
            "COMPUTER_ICON_SIZE = 40",
            "_hide_titlebar_caption_controls",
            "SignalListItemFactory",
            "_sync_dropdown_popup_width",
        ):
            self.assertIn(token, sd_py, f"Shutdown parity lock broken: missing {token}")
        self.assertRegex(
            sd_css,
            r"drawingarea\.aero7-shutdown-banner\s*\{[^}]*background-color\s*:\s*#f0f0f0",
            "Shutdown banner must stay seamless #f0f0f0",
        )

    def test_track_a1_photoviewer_and_snipping_merged_guard(self) -> None:
        """
        Post-merge hard guard for Track A1 (`photoviewer` & `snipping`):
        enforce Win32MenuPopover adoption, zero raw Gtk.Popover(), and `--mode editor`.
        """
        pv_src = (APPS_DIR / "photoviewer" / "aero7_photoviewer.py").read_text(encoding="utf-8")
        self.assertIn("Win32MenuPopover", pv_src, "Track A1 photoviewer must adopt Win32MenuPopover")
        self.assertNotIn("Gtk.Popover()", pv_src, "Track A1 photoviewer must not instantiate raw Gtk.Popover()")

        sn_src = (APPS_DIR / "snipping" / "aero7_snipping.py").read_text(encoding="utf-8")
        self.assertIn("Win32MenuPopover", sn_src, "Track A1 snipping must adopt Win32MenuPopover")
        self.assertNotIn("Gtk.Popover()", sn_src, "Track A1 snipping must not instantiate raw Gtk.Popover()")
        self.assertIn("--mode", sn_src, "Track A1 snipping must support --mode CLI preview")
        self.assertIn("editor", sn_src, "Track A1 snipping --mode must support editor preview")

    def test_track_a2_calc_and_notepad_merged_guard(self) -> None:
        """
        Post-merge hard guard for Track A2 (`calc` & `notepad`):
        enforce Win32MenuPopover adoption, calc `--mode`/`--panel` CLI, notepad `--dialog` CLI,
        and removal of notepad's duplicate local `class Aero7DialogWindow`.
        """
        calc_src = (APPS_DIR / "calc" / "aero7_calc.py").read_text(encoding="utf-8")
        self.assertIn("Win32MenuPopover", calc_src, "Track A2 calc must adopt Win32MenuPopover")
        self.assertNotIn("Gtk.Popover()", calc_src, "Track A2 calc must not instantiate raw Gtk.Popover()")
        self.assertIn("--mode", calc_src, "Track A2 calc must support --mode CLI flag")
        self.assertIn("--panel", calc_src, "Track A2 calc must support --panel CLI flag")
        for m in ("standard", "scientific", "programmer"):
            self.assertIn(m, calc_src)

        np_src = (APPS_DIR / "notepad" / "aero7_notepad.py").read_text(encoding="utf-8")
        np_tree = ast.parse(np_src)
        self.assertIn("Win32MenuPopover", np_src, "Track A2 notepad must adopt Win32MenuPopover")
        self.assertIsNone(
            _get_ast_class(np_tree, "Aero7DialogWindow"),
            "Track A2 notepad must remove duplicate local Aero7DialogWindow and reuse common.aero7_window",
        )
        self.assertNotIn("Gtk.Popover()", np_src, "Track A2 notepad must not instantiate raw Gtk.Popover()")
        self.assertIn("--dialog", np_src, "Track A2 notepad must support --dialog CLI flag")

    def test_track_a3_run_gadgets_and_shutdown_merged_guard(self) -> None:
        """
        Post-merge hard guard for Track A3 (`run`, `gadgets`, `shutdown`):
        enforce Win32MenuPopover adoption, zero raw Gtk.Popover(), and `--launch-gadget` CLI.
        """
        run_src = (APPS_DIR / "run" / "aero7_run.py").read_text(encoding="utf-8")
        self.assertIn("Win32MenuPopover", run_src, "Track A3 run must adopt Win32MenuPopover")
        self.assertNotIn("Gtk.Popover()", run_src, "Track A3 run must not instantiate raw Gtk.Popover()")

        gad_src = (APPS_DIR / "gadgets" / "aero7_gadgets.py").read_text(encoding="utf-8")
        gad_w_src = (APPS_DIR / "gadgets" / "gadget_widgets.py").read_text(encoding="utf-8")
        self.assertIn("Win32MenuPopover", gad_src, "Track A3 aero7_gadgets.py must adopt Win32MenuPopover")
        self.assertNotIn("Gtk.Popover()", gad_src, "Track A3 aero7_gadgets.py must not instantiate raw Gtk.Popover()")
        self.assertIn("--launch-gadget", gad_src, "Track A3 aero7_gadgets.py must support --launch-gadget CLI")
        self.assertIn("Win32MenuPopover", gad_w_src, "Track A3 gadget_widgets.py must adopt Win32MenuPopover")
        self.assertNotIn("Gtk.Popover()", gad_w_src, "Track A3 gadget_widgets.py must not instantiate raw Gtk.Popover()")


if __name__ == "__main__":
    unittest.main()
