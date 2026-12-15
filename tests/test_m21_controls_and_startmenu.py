#!/usr/bin/env python3
"""
M21 Regression & Contract Suite — Win32 Control Micro-Interactions, Shared Primitives
(`Aero7TaskDialog`, `Aero7AboutWindowsDialog`, `Win32SplitButton`, `Win32ComboBox`,
`Win32MenuBarController`, `Win32MenuPopover` keyboard nav & `Alt+Space`), Start Menu
Depth (All Programs folder tree, independent pins, frequency MFU, context menu,
Pango bold search highlight & direct run), and Run Dialog Win7 Parity (`APP-09`).

Covers all 11 frozen M21 items from `docs/M21_CONTROLS_AND_STARTMENU_CONTRACT.md`:
  - CTL-02..06 (Track M21-A): Tokens compilation, 2.0s default button pulse,
    UxTheme transitions (`225ms`/`150ms`), Win7 classic Tooltip (`#FFFFFF -> #E4E5F0`,
    `#767676` border), `:focus-visible`/`:focus` `1px dotted` focus ring, GTK3
    progress shimmer & `.paused`/`.error` progress states, `searchentry` &
    `filechooser` styling, pure `9pt` typography & GNOME 49 single `box-shadow`.
  - CTL-07..08 (Track M21-B): `aero7_dialogs.py`, `aero7_controls.py`, and
    `aero7_window.py` contracts, 5-language parity, zero inline CSS, keyboard
    navigation, `Alt+Space` system menu, and backward-compatible re-exports.
  - SM-02..04 (Track M21-C): `startMenuTree.js` & `startMenu.js` Node ESM syntax,
    GNOME 49 API safety, `start-menu-pinned-apps` GSettings schema, 5-language
    `start.ctx*`/`start.cat*` parity, category folder tree, frequency MFU, 72h new
    program highlight, context menu, Pango bold search highlight, direct run, and
    symmetric `destroy()`.
  - APP-09 (Track M21-D): `aero7_run.py` headless runtime unit tests covering
    `mmsys.cpl` fix, all new `.cpl`/`.msc`/`shell:*` aliases, `winver` ->
    `--about-windows`/`Aero7AboutWindowsDialog`, `expand_win7_env_vars()`,
    `Ctrl+Shift+Enter` elevated execution (`pkexec env -- ...`), and `--exec` CLI.

Pure Python stdlib `unittest` (zero third-party pip deps; runs headlessly on Windows & Linux).
"""

from __future__ import annotations

import ast
import contextlib
import importlib.util
import io
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import types
import unittest
from unittest import mock
import xml.etree.ElementTree as ET
from pathlib import Path
from typing import Any

REPO_ROOT = Path(__file__).resolve().parents[1]
SRC_DIR = REPO_ROOT / "src"
TOKENS_JSON = REPO_ROOT / "tokens" / "aero7-tokens.json"
BUILD_PY = SRC_DIR / "scripts" / "build.py"

GTK4_TMPL = SRC_DIR / "themes" / "gtk-4.0" / "gtk.css.tmpl"
GTK3_TMPL = SRC_DIR / "themes" / "gtk-3.0" / "gtk.css.tmpl"
SHELL_TMPL = SRC_DIR / "themes" / "gnome-shell" / "gnome-shell.css.tmpl"

APPS_DIR = SRC_DIR / "apps"
COMMON_DIR = APPS_DIR / "common"
CHROME_CSS = COMMON_DIR / "aero7_chrome.css"
DIALOGS_PY = COMMON_DIR / "aero7_dialogs.py"
CONTROLS_PY = COMMON_DIR / "aero7_controls.py"
WINDOW_PY = COMMON_DIR / "aero7_window.py"
RUN_PY = APPS_DIR / "run" / "aero7_run.py"

EXT_DIR = SRC_DIR / "extension"
EXT_MODS = EXT_DIR / "modules"
SCHEMA_XML = EXT_DIR / "schemas" / "org.gnome.shell.extensions.aero7-glass.gschema.xml"
STYLESHEET_CSS = EXT_DIR / "stylesheet.css"
I18N_JS = EXT_MODS / "i18n.js"
START_MENU_JS = EXT_MODS / "startMenu.js"
START_MENU_TREE_JS = EXT_MODS / "shared" / "startMenuTree.js"

LANGS = ("en", "zh-CN", "zh-TW", "ja", "ko")

M21_REQUIRED_TOKENS: dict[str, str] = {
    "tooltip_bg_top": "#FFFFFF",
    "tooltip_bg_bot": "#E4E5F0",
    "tooltip_border": "#767676",
    "tooltip_fg": "#2B2B2B",
    "progress_paused_top": "#FDF3B3",
    "progress_paused_mid_a": "#F4DC46",
    "progress_paused_mid_b": "#DAAD06",
    "progress_paused_bot": "#F0D22E",
    "progress_error_top": "#FAB6B0",
    "progress_error_mid_a": "#E84C3D",
    "progress_error_mid_b": "#C81E12",
    "progress_error_bot": "#DC3A2E",
    "focus_dotted_color": "#333333",
    "start_new_program_bg": "#FFE9BE",
    "start_new_program_border": "#E5B567",
}

M21_I18N_KEYS = (
    "start.ctxOpen",
    "start.ctxRunAdmin",
    "start.ctxPinStart",
    "start.ctxUnpinStart",
    "start.ctxPinTaskbar",
    "start.ctxUnpinTaskbar",
    "start.ctxOpenLocation",
    "start.ctxProperties",
    "start.catAccessories",
    "start.catSystem",
    "start.catInternet",
    "start.catOffice",
    "start.catMedia",
    "start.catUtilities",
    "start.runCommand",
)

FORBIDDEN_GTK4_CSS_RULES: tuple[tuple[str, str], ...] = (
    (r"(?<![a-zA-Z0-9_-])cursor\s*:", "cursor is invalid in GTK4 CSS"),
    (r"(?<![a-zA-Z0-9_-])text-decoration\s*:", "text-decoration shorthand is invalid in GTK4 CSS"),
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

ALLOWED_THIRD_PARTY_IMPORTS = frozenset({"gi", "cairo"})


def _load_module(name: str, path: Path) -> Any:
    spec = importlib.util.spec_from_file_location(name, path)
    assert spec and spec.loader
    mod = importlib.util.module_from_spec(spec)
    sys.modules[name] = mod
    spec.loader.exec_module(mod)
    return mod


def _strip_css_comments(css: str) -> str:
    return re.sub(r"/\*.*?\*/", "", css, flags=re.DOTALL)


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


def _extract_method_body(stripped_js: str, method_name: str) -> str | None:
    pattern = re.compile(rf"(?m)^\s+(?:async\s+)?{re.escape(method_name)}\s*\(")
    for m in pattern.finditer(stripped_js):
        i = m.end() - 1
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


def _find_5lang_dicts_in_ast(tree: ast.AST) -> list[tuple[str, dict[str, dict[str, str]]]]:
    """Extract all top-level 5-language localization dicts (`en/zh-CN/zh-TW/ja/ko`) from a Python AST."""
    found: list[tuple[str, dict[str, dict[str, str]]]] = []
    for node in getattr(tree, "body", []):
        name: str | None = None
        val_node: ast.AST | None = None
        if isinstance(node, ast.Assign) and len(node.targets) == 1 and isinstance(node.targets[0], ast.Name):
            name = node.targets[0].id
            val_node = node.value
        elif isinstance(node, ast.AnnAssign) and isinstance(node.target, ast.Name):
            name = node.target.id
            val_node = node.value
        if name is None or not isinstance(val_node, ast.Dict):
            continue
        try:
            lit = ast.literal_eval(val_node)
        except Exception:
            continue
        if (
            isinstance(lit, dict)
            and set(LANGS).issubset(lit.keys())
            and all(isinstance(lit[lg], dict) for lg in LANGS)
        ):
            found.append((name, lit))
    return found


def _get_ast_class(tree: ast.AST, cls_name: str) -> ast.ClassDef | None:
    for node in getattr(tree, "body", []):
        if isinstance(node, ast.ClassDef) and node.name == cls_name:
            return node
    return None


def _make_gtk_cairo_stubs() -> dict[str, types.ModuleType]:
    """Minimal PyGObject (`gi.repository`) + `cairo` stubs for pure headless Windows/CI tests."""

    class _DummyWidget:
        def __init__(self, *args: Any, **kwargs: Any) -> None:
            pass

        def connect(self, *_args: Any, **_kwargs: Any) -> int:
            return 1

        def disconnect(self, *_args: Any, **_kwargs: Any) -> None:
            pass

        def add_css_class(self, *_args: Any) -> None:
            pass

        def remove_css_class(self, *_args: Any) -> None:
            pass

        def set_visible(self, *_args: Any) -> None:
            pass

        def get_visible(self) -> bool:
            return False

        def present(self) -> None:
            pass

        def close(self) -> None:
            pass

        def in_destruction(self) -> bool:
            return False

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
        MenuButton=_DummyWidget,
        Label=_DummyWidget,
        Entry=_DummyWidget,
        SearchEntry=_DummyWidget,
        Image=_DummyWidget,
        Stack=_DummyWidget,
        Scrollbar=_DummyWidget,
        ScrolledWindow=_DummyWidget,
        ListBox=_DummyWidget,
        ListBoxRow=_DummyWidget,
        DropDown=_DummyWidget,
        Scale=_DummyWidget,
        ProgressBar=_DummyWidget,
        Separator=_DummyWidget,
        SpinButton=_DummyWidget,
        Overlay=_DummyWidget,
        Revealer=_DummyWidget,
        Expander=_DummyWidget,
        WindowHandle=_DummyWidget,
        WindowControls=_DummyWidget,
        GestureClick=_DummyWidget,
        GestureDrag=_DummyWidget,
        EventControllerKey=_DummyWidget,
        EventControllerMotion=_DummyWidget,
        EventControllerFocus=_DummyWidget,
        EventControllerScroll=_DummyWidget,
        FileDialog=_DummyWidget,
        FileFilter=_DummyWidget,
        CssProvider=_DummyWidget,
        SizeGroup=_DummyWidget,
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
        SizeGroupMode=types.SimpleNamespace(NONE=0, HORIZONTAL=1, VERTICAL=2, BOTH=3),
        StackTransitionType=types.SimpleNamespace(NONE=0),
        RevealerTransitionType=types.SimpleNamespace(NONE=0, SLIDE_DOWN=1),
        PropagationPhase=types.SimpleNamespace(NONE=0, CAPTURE=1, BUBBLE=2, TARGET=3),
        EventControllerScrollFlags=types.SimpleNamespace(VERTICAL=2),
        IconLookupFlags=types.SimpleNamespace(NONE=0),
        TextDirection=types.SimpleNamespace(LTR=1),
        STYLE_PROVIDER_PRIORITY_USER=800,
        accelerator_get_default_mod_mask=lambda: 0x0F,
    )
    gdk_mod = types.SimpleNamespace(
        Display=_DummyDisplay,
        Rectangle=_DummyWidget,
        Cursor=types.SimpleNamespace(new_from_name=lambda _n: None),
        ModifierType=types.SimpleNamespace(SHIFT_MASK=1, CONTROL_MASK=4, ALT_MASK=8),
        ScrollUnit=types.SimpleNamespace(SURFACE=1),
        KEY_Return=0xFF0D,
        KEY_KP_Enter=0xFF8D,
        KEY_space=0x0020,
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
        KEY_F4=0xFFC1,
        KEY_F5=0xFFC2,
        KEY_Control_L=0xFFE3,
        KEY_Control_R=0xFFE4,
        keyval_to_unicode=lambda kv: kv if 32 <= kv <= 126 else 0,
    )
    gio_mod = types.SimpleNamespace(
        ApplicationFlags=types.SimpleNamespace(HANDLES_COMMAND_LINE=8, FLAGS_NONE=0),
        ApplicationCommandLine=_DummyWidget,
        AppInfo=types.SimpleNamespace(launch_default_for_uri=lambda *_a, **_kw: True),
        DesktopAppInfo=types.SimpleNamespace(new_from_filename=lambda *_a: None),
        Settings=_DummyWidget,
        SettingsSchemaSource=types.SimpleNamespace(get_default=lambda: None),
        ListStore=types.SimpleNamespace(new=lambda *_a: _DummyWidget()),
        File=types.SimpleNamespace(new_for_path=lambda p: p),
        AsyncResult=_DummyWidget,
    )
    glib_mod = types.SimpleNamespace(
        Error=RuntimeError,
        idle_add=lambda *_a, **_kw: 0,
        timeout_add=lambda *_a, **_kw: 0,
        source_remove=lambda *_a, **_kw: False,
        Source=types.SimpleNamespace(remove=lambda *_a, **_kw: False),
        markup_escape_text=lambda s: str(s),
    )
    pango_mod = types.SimpleNamespace(
        SCALE=1024,
        Alignment=types.SimpleNamespace(LEFT=0, CENTER=1, RIGHT=2),
        Weight=types.SimpleNamespace(NORMAL=400, SEMIBOLD=600, BOLD=700),
        EllipsizeMode=types.SimpleNamespace(NONE=0, START=1, MIDDLE=2, END=3),
        WrapMode=types.SimpleNamespace(WORD=0, CHAR=1, WORD_CHAR=2),
        FontDescription=_DummyWidget,
        Layout=_DummyWidget,
    )
    pangocairo_mod = types.SimpleNamespace(
        create_layout=lambda _cr: _DummyWidget(),
        show_layout=lambda _cr, _lay: None,
    )
    gdkpixbuf_mod = types.SimpleNamespace(Pixbuf=_DummyWidget)
    gobject_mod = types.SimpleNamespace(
        Object=_DummyWidget,
        SignalFlags=types.SimpleNamespace(RUN_FIRST=1, RUN_LAST=2),
    )

    gi_mod = types.ModuleType("gi")
    gi_mod.require_version = lambda *_a, **_kw: None  # type: ignore[attr-defined]
    gi_repo = types.ModuleType("gi.repository")
    gi_repo.Gtk = gtk_mod  # type: ignore[attr-defined]
    gi_repo.Gdk = gdk_mod  # type: ignore[attr-defined]
    gi_repo.Gio = gio_mod  # type: ignore[attr-defined]
    gi_repo.GLib = glib_mod  # type: ignore[attr-defined]
    gi_repo.Pango = pango_mod  # type: ignore[attr-defined]
    gi_repo.PangoCairo = pangocairo_mod  # type: ignore[attr-defined]
    gi_repo.GdkPixbuf = gdkpixbuf_mod  # type: ignore[attr-defined]
    gi_repo.GObject = gobject_mod  # type: ignore[attr-defined]
    gi_mod.repository = gi_repo  # type: ignore[attr-defined]

    cairo_mod = types.ModuleType("cairo")
    cairo_mod.Context = object  # type: ignore[attr-defined]
    cairo_mod.LinearGradient = _DummyWidget  # type: ignore[attr-defined]
    cairo_mod.RadialGradient = _DummyWidget  # type: ignore[attr-defined]
    cairo_mod.ImageSurface = _DummyWidget  # type: ignore[attr-defined]
    cairo_mod.FORMAT_ARGB32 = 0  # type: ignore[attr-defined]
    cairo_mod.ANTIALIAS_NONE = 1  # type: ignore[attr-defined]
    cairo_mod.ANTIALIAS_DEFAULT = 0  # type: ignore[attr-defined]
    cairo_mod.LINE_CAP_ROUND = 1  # type: ignore[attr-defined]
    cairo_mod.LINE_JOIN_ROUND = 1  # type: ignore[attr-defined]

    return {
        "gi": gi_mod,
        "gi.repository": gi_repo,
        "cairo": cairo_mod,
    }


def _import_headless_with_stubs(
    loader_fn: Any,
    *,
    extra_paths: tuple[Path, ...] = (),
    ephemeral_modules: tuple[str, ...] = (),
) -> Any:
    stubs = _make_gtk_cairo_stubs()
    saved_modules: dict[str, Any] = {}
    for key in (*stubs.keys(), *ephemeral_modules):
        saved_modules[key] = sys.modules.get(key)
    saved_path = list(sys.path)
    try:
        for p in reversed(extra_paths):
            ps = str(p)
            if ps not in sys.path:
                sys.path.insert(0, ps)
        for mod_name in ephemeral_modules:
            sys.modules.pop(mod_name, None)
        sys.modules.update(stubs)
        return loader_fn()
    finally:
        sys.path[:] = saved_path
        for key, prev in saved_modules.items():
            if prev is None:
                sys.modules.pop(key, None)
            else:
                sys.modules[key] = prev


# ---------------------------------------------------------------------------
# 1. Frozen M21 Hub: Tokens Compilation, GSettings Schema & 5-Language i18n
# ---------------------------------------------------------------------------

class TestM21TokensSchemaAndI18n(unittest.TestCase):
    """Verify frozen M21 design tokens, token compilation, GSettings key, and 5-lang i18n."""

    @classmethod
    def setUpClass(cls) -> None:
        cls.tokens = json.loads(TOKENS_JSON.read_text(encoding="utf-8"))
        cls.build_mod = _load_module("aero7_m21_build", BUILD_PY)

    def test_m21_tokens_present_and_compile_to_gtk_define_colors(self) -> None:
        colors = self.tokens.get("colors", {})
        self.assertIn("btn_default_glow", colors)
        for key, expected in M21_REQUIRED_TOKENS.items():
            self.assertIn(key, colors, f"Missing M21 token colors.{key} in aero7-tokens.json")
            self.assertEqual(
                colors[key].upper(),
                expected.upper(),
                f"Token colors.{key} mismatch: expected {expected}, got {colors[key]}",
            )

        compiled_tokens_css = self.build_mod.compile_gtk_tokens_css(self.tokens)
        for key in (*M21_REQUIRED_TOKENS.keys(), "btn_default_glow"):
            self.assertIn(
                f"@define-color aero7_colors_{key} ",
                compiled_tokens_css,
                f"compile_gtk_tokens_css() did not emit @define-color aero7_colors_{key}",
            )

        for tmpl_path in (GTK4_TMPL, GTK3_TMPL, SHELL_TMPL):
            rendered = self.build_mod.render_template(
                tmpl_path.read_text(encoding="utf-8"),
                self.tokens,
                str(tmpl_path),
                base_dir=tmpl_path.parent,
            )
            self.assertNotIn("{{", rendered, f"Unresolved template token left in {tmpl_path.name}")
            self.assertNotIn("}}", rendered, f"Unresolved template token left in {tmpl_path.name}")
            stripped = _strip_css_comments(rendered)
            self.assertEqual(
                stripped.count("{"),
                stripped.count("}"),
                f"Unbalanced CSS braces after rendering {tmpl_path.name}",
            )

    def test_m21_gsettings_start_menu_pinned_apps_schema(self) -> None:
        root = ET.parse(SCHEMA_XML).getroot()
        schema_el = root.find("schema")
        self.assertIsNotNone(schema_el)
        assert schema_el is not None
        self.assertEqual(schema_el.attrib.get("id"), "org.gnome.shell.extensions.aero7-glass")
        keys = {el.attrib["name"]: el for el in schema_el.findall("key")}
        self.assertIn("start-menu-pinned-apps", keys)
        pinned = keys["start-menu-pinned-apps"]
        self.assertEqual(pinned.attrib.get("type"), "as")
        self.assertEqual((pinned.findtext("default") or "").strip(), "[]")

    def test_m21_i18n_js_5lang_parity_and_glib_only_guard(self) -> None:
        raw = I18N_JS.read_text(encoding="utf-8")
        imports = re.findall(r"^\s*import\s+.*?from\s+['\"]([^'\"]+)['\"]", raw, flags=re.MULTILINE)
        self.assertEqual(imports, ["gi://GLib"], f"i18n.js must remain strictly GLib-only; got {imports}")

        lang_maps = _parse_i18n_blocks(raw)
        en_map = lang_maps.get("en", {})
        for lang in LANGS:
            self.assertIn(lang, lang_maps, f"Missing locale block '{lang}' in i18n.js")
            for key in M21_I18N_KEYS:
                self.assertIn(key, lang_maps[lang], f"Missing M21 i18n key '{key}' for '{lang}'")
                self.assertTrue(
                    lang_maps[lang][key].strip(),
                    f"Empty M21 i18n string for '{key}' in '{lang}'",
                )
                self.assertEqual(
                    _extract_placeholders(lang_maps[lang][key]),
                    _extract_placeholders(en_map[key]),
                    f"Placeholder mismatch for '{key}' in '{lang}'",
                )


# ---------------------------------------------------------------------------
# 2. Track M21-A (`CTL-02..06`): GTK4 / GTK3 / Shell / Chrome CSS Compliance
# ---------------------------------------------------------------------------

class TestM21TrackACssAndAnimations(unittest.TestCase):
    """Verify M21-A animations, tooltips, dotted focus, progress states, filechooser & ADR-0003."""

    @classmethod
    def setUpClass(cls) -> None:
        cls.tokens = json.loads(TOKENS_JSON.read_text(encoding="utf-8"))
        cls.build_mod = _load_module("aero7_m21_build_css", BUILD_PY)
        cls.gtk4_css = cls.build_mod.render_template(
            GTK4_TMPL.read_text(encoding="utf-8"),
            cls.tokens,
            str(GTK4_TMPL),
            base_dir=GTK4_TMPL.parent,
        )
        cls.gtk3_css = cls.build_mod.render_template(
            GTK3_TMPL.read_text(encoding="utf-8"),
            cls.tokens,
            str(GTK3_TMPL),
            base_dir=GTK3_TMPL.parent,
        )
        cls.shell_css = cls.build_mod.render_template(
            SHELL_TMPL.read_text(encoding="utf-8"),
            cls.tokens,
            str(SHELL_TMPL),
            base_dir=SHELL_TMPL.parent,
        )
        cls.chrome_css = CHROME_CSS.read_text(encoding="utf-8")
        cls.ext_css = STYLESHEET_CSS.read_text(encoding="utf-8")

    def test_css_files_unix_lf_and_gtk4_legal_properties(self) -> None:
        for path in (GTK4_TMPL, GTK3_TMPL, SHELL_TMPL, CHROME_CSS, STYLESHEET_CSS):
            self.assertNotIn(b"\r\n", path.read_bytes(), f"{path.name} must use pure Unix LF")

        for label, css_text in (("gtk-4.0", self.gtk4_css), ("aero7_chrome.css", self.chrome_css)):
            stripped = _strip_css_comments(css_text)
            self.assertEqual(stripped.count("{"), stripped.count("}"), f"Unbalanced braces in {label}")
            for pat, reason in FORBIDDEN_GTK4_CSS_RULES:
                m = re.search(pat, stripped, flags=re.IGNORECASE)
                self.assertIsNone(m, f"{label}: forbidden GTK4 CSS rule ({reason}): {m.group(0) if m else ''}")

    def test_default_button_pulse_2s_and_uxtheme_transitions(self) -> None:
        pulse_anim_re = re.compile(r"aero7-default-btn-pulse\s+2(?:\.0)?s\b")
        for label, css_text in (
            ("gtk-4.0", self.gtk4_css),
            ("gtk-3.0", self.gtk3_css),
            ("aero7_chrome.css", self.chrome_css),
        ):
            stripped = _strip_css_comments(css_text)
            self.assertIn("@keyframes aero7-default-btn-pulse", stripped, f"{label} missing default pulse keyframes")
            self.assertRegex(stripped, pulse_anim_re, f"{label} must run aero7-default-btn-pulse at 2.0s")
            self.assertIn("225ms", stripped, f"{label} missing UxTheme 225ms hover transition")
            self.assertIn("150ms", stripped, f"{label} missing UxTheme 150ms pressed transition")

        shell_stripped = _strip_css_comments(self.shell_css)
        self.assertIn("225ms", shell_stripped, "gnome-shell.css missing UxTheme 225ms transition-duration")
        self.assertIn("150ms", shell_stripped, "gnome-shell.css missing UxTheme 150ms transition-duration")

    def test_win7_tooltip_dotted_focus_progress_states_searchentry_and_filechooser(self) -> None:
        # 1. Classic Win7 Tooltip (#FFFFFF -> #E4E5F0 pale gradient + #767676 border + #2B2B2B text)
        for label, css_text in (
            ("gtk-4.0", self.gtk4_css),
            ("gtk-3.0", self.gtk3_css),
            ("gnome-shell", self.shell_css),
            ("aero7_chrome.css", self.chrome_css),
        ):
            stripped = _strip_css_comments(css_text)
            low = stripped.lower()
            self.assertIn("tooltip", low, f"{label} missing Win7 tooltip rule")
            self.assertIn("#767676", low, f"{label} missing Win7 tooltip #767676 border")
            self.assertIn("#e4e5f0", low, f"{label} missing Win7 tooltip #E4E5F0 bottom gradient")
            self.assertIn("#2b2b2b", low, f"{label} missing Win7 tooltip #2B2B2B foreground")

        # 2. Keyboard focus 1px dotted ring
        for label, css_text in (("gtk-4.0", self.gtk4_css), ("aero7_chrome.css", self.chrome_css)):
            stripped = _strip_css_comments(css_text)
            self.assertIn(":focus-visible", stripped, f"{label} missing :focus-visible keyboard focus rule")
            self.assertRegex(
                stripped,
                r"1px\s+dotted\b",
                f"{label} missing Win7 `1px dotted` focus outline",
            )

        gtk3_stripped = _strip_css_comments(self.gtk3_css)
        self.assertRegex(gtk3_stripped, r":focus\b", "gtk-3.0 missing :focus keyboard focus rule")
        self.assertRegex(gtk3_stripped, r"1px\s+dotted\b", "gtk-3.0 missing Win7 `1px dotted` focus outline")

        # 3. GTK3 progress shimmer @keyframes + GTK4/GTK3 .paused (amber) & .error (crimson)
        self.assertRegex(
            gtk3_stripped,
            r"@keyframes\s+[a-zA-Z0-9_-]*progress[a-zA-Z0-9_-]*",
            "gtk-3.0 missing progress shimmer @keyframes animation",
        )
        for label, css_text in (("gtk-4.0", self.gtk4_css), ("gtk-3.0", self.gtk3_css)):
            stripped = _strip_css_comments(css_text)
            low = stripped.lower()
            self.assertIn("progressbar.paused", low, f"{label} missing progressbar.paused amber state")
            self.assertIn("#f4dc46", low, f"{label} missing amber paused gradient stop #F4DC46")
            self.assertIn("progressbar.error", low, f"{label} missing progressbar.error crimson state")
            self.assertIn("#e84c3d", low, f"{label} missing crimson error gradient stop #E84C3D")
            self.assertIn("searchentry", low, f"{label} missing dedicated searchentry Win7 styling")
            self.assertIn("filechooser", low, f"{label} missing Win7 filechooser styling rules")

    def test_pure_9pt_anti_double_scaling_and_gnome49_single_box_shadow(self) -> None:
        # GNOME 49 St single box-shadow invariant across BOTH theme gnome-shell.css and extension stylesheet.css
        for label, css_text in (("gnome-shell.css", self.shell_css), ("stylesheet.css", self.ext_css)):
            stripped = _strip_css_comments(css_text)
            for m in ST_BOX_SHADOW_RE.finditer(stripped):
                cleaned = CSS_COLOR_FN_RE.sub("COLOR", m.group(1))
                self.assertNotIn(
                    ",",
                    cleaned,
                    f"{label}: GNOME 49 St forbids multi-layer box-shadow: box-shadow: {m.group(1).strip()}",
                )

        # ADR-0003 pure 9pt typography guard: tooltips & new M21 rules never pre-multiply > 9pt
        for label, css_text in (("gnome-shell.css", self.shell_css), ("aero7_chrome.css", self.chrome_css)):
            stripped = _strip_css_comments(css_text)
            for m in re.finditer(r"(?:tooltip|\.aero7-tooltip)[^{]*\{([^}]+)\}", stripped, flags=re.IGNORECASE):
                for fm in re.finditer(r"font-size\s*:\s*([0-9.]+)\s*pt", m.group(1)):
                    self.assertLessEqual(
                        float(fm.group(1)),
                        9.0,
                        f"{label} tooltip must stay <= 9pt (ADR-0003); found {fm.group(0)}",
                    )

        self.assertIn("9pt", _strip_css_comments(self.chrome_css))
        self.assertIn("9pt", _strip_css_comments(self.gtk4_css))


# ---------------------------------------------------------------------------
# 3. Track M21-B (`CTL-07`, `CTL-08`): Shared Dialogs, Controls & Window Chrome
# ---------------------------------------------------------------------------

class TestM21TrackBDialogsControlsAndWindow(unittest.TestCase):
    """Verify Aero7TaskDialog, Aero7AboutWindowsDialog, Win32 controls & Win32MenuPopover upgrades."""

    def test_common_python_files_unix_lf_ast_zero_third_party_and_zero_inline_css(self) -> None:
        stdlib = set(getattr(sys, "stdlib_module_names", ()))
        for path in (DIALOGS_PY, CONTROLS_PY, WINDOW_PY):
            self.assertTrue(path.is_file(), f"Missing Track M21-B file: {path}")
            raw = path.read_bytes()
            self.assertNotIn(b"\r\n", raw, f"{path.name} must use pure Unix LF line endings")
            src = raw.decode("utf-8")
            tree = ast.parse(src, filename=str(path))

            # Zero third-party pip imports
            for node in ast.walk(tree):
                if isinstance(node, ast.Import):
                    for alias in node.names:
                        top = alias.name.split(".", 1)[0]
                        self.assertIn(
                            top,
                            stdlib | ALLOWED_THIRD_PARTY_IMPORTS | {"common", "aero7_window", "aero7_dialogs", "aero7_controls"},
                            f"{path.name}: unexpected third-party import '{alias.name}'",
                        )
                elif isinstance(node, ast.ImportFrom) and node.level == 0 and node.module:
                    top = node.module.split(".", 1)[0]
                    self.assertIn(
                        top,
                        stdlib | ALLOWED_THIRD_PARTY_IMPORTS | {"common", "aero7_window", "aero7_dialogs", "aero7_controls"},
                        f"{path.name}: unexpected third-party from-import '{node.module}'",
                    )

        # Strict ADR-0003 zero inline Python CSS guard for new common modules
        for path in (DIALOGS_PY, CONTROLS_PY):
            src = path.read_text(encoding="utf-8")
            for forbidden in ("CssProvider", "load_from_data", "load_from_string", "add_provider_for_display"):
                self.assertNotIn(
                    forbidden,
                    src,
                    f"{path.name} must keep zero inline CSS (found `{forbidden}`; put styles in aero7_chrome.css)",
                )

    def test_dialogs_controls_and_window_contracts_and_5lang_i18n_parity(self) -> None:
        dlg_src = DIALOGS_PY.read_text(encoding="utf-8")
        dlg_tree = ast.parse(dlg_src)
        self.assertIsNotNone(_get_ast_class(dlg_tree, "Aero7TaskDialog"))
        self.assertIsNotNone(_get_ast_class(dlg_tree, "Aero7AboutWindowsDialog"))

        # Aero7TaskDialog features: command links, expandable details, verification checkbox, footer, progress/radio
        for token in ("command_links", "footer", "verification", "progress", "radio"):
            self.assertIn(token, dlg_src.lower(), f"aero7_dialogs.py missing TaskDialog feature `{token}`")
        self.assertRegex(dlg_src, r"expand|details", "aero7_dialogs.py missing expandable details support")

        # 5-language strict parity across all i18n dicts in aero7_dialogs.py, aero7_controls.py & aero7_window.py
        dlg_dicts = _find_5lang_dicts_in_ast(dlg_tree)
        self.assertGreaterEqual(len(dlg_dicts), 1, "aero7_dialogs.py must define a 5-language localization dict")
        for mod_path, mod_tree in (
            (DIALOGS_PY, dlg_tree),
            (CONTROLS_PY, ast.parse(CONTROLS_PY.read_text(encoding="utf-8"))),
            (WINDOW_PY, ast.parse(WINDOW_PY.read_text(encoding="utf-8"))),
        ):
            for dict_name, dmap in _find_5lang_dicts_in_ast(mod_tree):
                en_keys = set(dmap["en"].keys())
                self.assertGreater(len(en_keys), 0, f"{mod_path.name}:{dict_name} 'en' dict is empty")
                for lang in LANGS:
                    self.assertEqual(
                        set(dmap[lang].keys()),
                        en_keys,
                        f"{mod_path.name}:{dict_name} key mismatch for locale '{lang}'",
                    )
                    for k, v in dmap[lang].items():
                        self.assertTrue(isinstance(v, str) and v.strip(), f"Empty string {mod_path.name}:{dict_name}[{lang}][{k}]")
                        self.assertEqual(
                            _extract_placeholders(v),
                            _extract_placeholders(dmap["en"][k]),
                            f"Placeholder mismatch in {mod_path.name}:{dict_name}[{lang}][{k}]",
                        )

        # Controls contracts: Win32SplitButton, Win32ComboBox (F4/Alt+Down), Win32MenuBarController (hover switch)
        ctrl_src = CONTROLS_PY.read_text(encoding="utf-8")
        ctrl_tree = ast.parse(ctrl_src)
        for cls_name in ("Win32SplitButton", "Win32ComboBox", "Win32MenuBarController"):
            self.assertIsNotNone(_get_ast_class(ctrl_tree, cls_name), f"aero7_controls.py missing `{cls_name}`")
        self.assertIn("KEY_F4", ctrl_src, "Win32ComboBox must support F4 shortcut")
        self.assertIn("KEY_Down", ctrl_src, "Win32ComboBox must support Alt+Down shortcut")
        self.assertIn("EventControllerMotion", ctrl_src, "Win32MenuBarController must support hover switching")

        # Window chrome contracts: Win32MenuPopover keyboard nav + 220ms grace + Alt+Space system menu + double-click icon
        win_src = WINDOW_PY.read_text(encoding="utf-8")
        win_tree = ast.parse(win_src)
        for cls_name in ("Aero7AppWindow", "Aero7DialogWindow", "Aero7PropertySheetDialog", "Win32MenuPopover", "BaseI18n"):
            self.assertIsNotNone(_get_ast_class(win_tree, cls_name), f"aero7_window.py missing `{cls_name}`")

        for key_sym in ("KEY_Up", "KEY_Down", "KEY_Left", "KEY_Right", "KEY_Home", "KEY_End"):
            self.assertIn(key_sym, win_src, f"Win32MenuPopover keyboard nav missing `{key_sym}`")
        self.assertIn("220", win_src, "Win32MenuPopover missing 220ms diagonal submenu grace timer")
        self.assertIn("KEY_space", win_src, "Aero7AppWindow missing Alt+Space system window menu shortcut")
        self.assertIn("ALT_MASK", win_src, "Aero7AppWindow missing Alt modifier check for Alt+Space")
        self.assertRegex(
            win_src,
            r"n_press\s*(?:==|>=)\s*2",
            "Aero7AppWindow missing double-click on top-left icon to close window",
        )

    def test_headless_reexports_from_aero7_window_and_version_info_helper(self) -> None:
        def _loader() -> tuple[Any, Any, Any]:
            import common.aero7_window as a7w
            import common.aero7_dialogs as a7d
            import common.aero7_controls as a7c
            return a7w, a7d, a7c

        a7w, a7d, a7c = _import_headless_with_stubs(
            _loader,
            extra_paths=(APPS_DIR, COMMON_DIR),
            ephemeral_modules=("common", "common.aero7_window", "common.aero7_dialogs", "common.aero7_controls"),
        )
        for sym in ("Aero7TaskDialog", "Aero7AboutWindowsDialog"):
            self.assertTrue(hasattr(a7d, sym), f"common.aero7_dialogs missing {sym}")
            self.assertTrue(hasattr(a7w, sym), f"common.aero7_window must re-export {sym}")
        for sym in ("Win32SplitButton", "Win32ComboBox", "Win32MenuBarController"):
            self.assertTrue(hasattr(a7c, sym), f"common.aero7_controls missing {sym}")
            self.assertTrue(hasattr(a7w, sym), f"common.aero7_window must re-export {sym}")

        if hasattr(a7d, "collect_system_version_info"):
            info = a7d.collect_system_version_info()
            self.assertIsInstance(info, dict)
            for k in ("os_name", "kernel", "desktop", "suite_version"):
                self.assertIn(k, info)
                self.assertTrue(str(info[k]).strip())


# ---------------------------------------------------------------------------
# 4. Track M21-C (`SM-02`, `SM-03`, `SM-04`): Start Menu Tree, MFU, Context & Search
# ---------------------------------------------------------------------------

class TestM21TrackCStartMenu(unittest.TestCase):
    """Verify Start Menu folder tree, independent pins, MFU, context menu, bold search & direct run."""

    M21_JS_FILES = (START_MENU_TREE_JS, START_MENU_JS)

    def test_start_menu_js_unix_lf_gnome49_safety_and_node_esm_syntax(self) -> None:
        violations: list[str] = []
        for jf in self.M21_JS_FILES:
            self.assertTrue(jf.is_file(), f"Missing Track M21-C module: {jf}")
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

        node = shutil.which("node")
        if not node:
            self.skipTest("node executable not installed in PATH")
        for jf in self.M21_JS_FILES:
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

    def test_start_menu_tree_categories_independent_pins_mfu_and_new_program_highlight(self) -> None:
        src = _strip_js_comments(START_MENU_TREE_JS.read_text(encoding="utf-8"))
        self.assertIn("start-menu-pinned-apps", src)
        self.assertIn("favorite-apps", src)
        self.assertIn("start-mfu.json", src)

        for cat_key in (
            "start.catAccessories",
            "start.catSystem",
            "start.catInternet",
            "start.catOffice",
            "start.catMedia",
            "start.catUtilities",
        ):
            self.assertIn(cat_key, src, f"startMenuTree.js missing category i18n key `{cat_key}`")

        # 72-hour newly installed program detection & Pango bold markup escaping
        self.assertRegex(src, r"72\s*\*\s*60\s*\*\s*60|NEW_PROGRAM_WINDOW", "Missing 72h new-program detection")
        self.assertIn("<b>", src, "startMenuTree.js missing Pango <b> bold highlight")
        self.assertIn("</b>", src, "startMenuTree.js missing Pango </b> closing tag")
        self.assertIn("markup_escape_text", src, "startMenuTree.js must escape Pango markup safely")

    def test_start_menu_ui_wires_tree_context_menu_pango_highlight_direct_run_and_destroy(self) -> None:
        src = _strip_js_comments(START_MENU_JS.read_text(encoding="utf-8"))
        self.assertIn("startMenuTree.js", src, "startMenu.js must import shared/startMenuTree.js")

        # All 8 context menu actions + pkexec admin launch
        for ctx_key in (
            "start.ctxOpen",
            "start.ctxRunAdmin",
            "start.ctxPinStart",
            "start.ctxUnpinStart",
            "start.ctxPinTaskbar",
            "start.ctxUnpinTaskbar",
            "start.ctxOpenLocation",
            "start.ctxProperties",
        ):
            self.assertIn(ctx_key, src, f"startMenu.js missing context menu i18n key `{ctx_key}`")
        self.assertRegex(
            src + _strip_js_comments(START_MENU_TREE_JS.read_text(encoding="utf-8")),
            r"\bpkexec\b",
            "Start Menu Run as administrator must invoke pkexec",
        )

        # New program highlight + Pango bold highlight + direct search run
        self.assertIn("aero7-start-new-program", src, "startMenu.js missing .aero7-start-new-program highlight")
        self.assertRegex(src, r"use_markup|set_markup", "startMenu.js missing Pango bold search markup wiring")
        self.assertIn("start.runCommand", src, "startMenu.js missing direct search run label `start.runCommand`")
        self.assertRegex(src, r"aero7-run|--exec|isDirectRunQuery", "startMenu.js missing direct command run execution")

        destroy_body = _extract_method_body(src, "destroy")
        self.assertIsNotNone(destroy_body, "startMenu.js missing destroy() method")
        assert destroy_body is not None
        self.assertIn("destroy", destroy_body)


# ---------------------------------------------------------------------------
# 5. Track M21-D (`APP-09`): Run Dialog Aliases, winver, %VAR%, Ctrl+Shift+Enter & --exec
# ---------------------------------------------------------------------------

class TestM21TrackDRunDialog(unittest.TestCase):
    """Comprehensive headless runtime tests for `src/apps/run/aero7_run.py`."""

    @classmethod
    def setUpClass(cls) -> None:
        cls.run_mod = _import_headless_with_stubs(
            lambda: _load_module("aero7_m21_run", RUN_PY),
            extra_paths=(APPS_DIR, COMMON_DIR),
            ephemeral_modules=("common", "common.aero7_window", "aero7_m21_run"),
        )

    def test_run_source_guardrails_and_zero_stale_gnome_control_center_sound(self) -> None:
        raw = RUN_PY.read_bytes()
        self.assertNotIn(b"\r\n", raw, "aero7_run.py must use pure Unix LF line endings")
        src = raw.decode("utf-8")

        # Stale mmsys.cpl -> gnome-control-center sound must be completely gone
        self.assertNotRegex(
            src,
            r"gnome-control-center[^\n]*sound",
            "Stale `gnome-control-center sound` mapping must be removed from aero7_run.py",
        )
        self.assertNotIn("Gtk.Popover()", src, "aero7_run.py must not instantiate raw Gtk.Popover()")
        for forbidden in ("CssProvider", "load_from_data", "load_from_string", "add_provider_for_display"):
            self.assertNotIn(forbidden, src, f"aero7_run.py must keep zero inline CSS (found `{forbidden}`)")

        # 5-language RUN_STRINGS strict parity
        en_keys = set(self.run_mod.RUN_STRINGS["en"].keys())
        for lang in LANGS:
            self.assertEqual(set(self.run_mod.RUN_STRINGS[lang].keys()), en_keys)
            for k, v in self.run_mod.RUN_STRINGS[lang].items():
                self.assertTrue(v.strip(), f"Empty RUN_STRINGS[{lang}][{k}]")
                self.assertEqual(
                    _extract_placeholders(v),
                    _extract_placeholders(self.run_mod.RUN_STRINGS["en"][k]),
                )

    def test_mmsys_fixed_and_all_new_cpl_msc_and_shell_aliases_resolve(self) -> None:
        expected_win_aliases: dict[str, tuple[str, tuple[str, ...]]] = {
            "mmsys.cpl": ("aero7-control-panel", ("--page=sound",)),
            "main.cpl": ("aero7-control-panel", ("--page=mouse",)),
            "services.msc": ("aero7-taskmgr", ("--tab=services",)),
            "msconfig": ("aero7-taskmgr", ("--tab=startup",)),
            "resmon": ("aero7-taskmgr", ("--tab=performance",)),
            "fonts": ("aero7-control-panel", ("--page=fonts",)),
            "dpiscaling": ("aero7-control-panel", ("--page=display",)),
            "nusrmgr.cpl": ("aero7-control-panel", ("--page=users",)),
            "taskbar": ("aero7-control-panel", ("--dialog=taskbar-props",)),
            "taskbar.cpl": ("aero7-control-panel", ("--dialog=taskbar-props",)),
        }
        for alias, (expected_bin, expected_flags) in expected_win_aliases.items():
            self.assertIn(alias, self.run_mod._WIN_ALIASES, f"Missing alias `{alias}` in _WIN_ALIASES")
            cands, prefix_args = self.run_mod._WIN_ALIASES[alias]
            self.assertTrue(
                any(expected_bin in c for c in cands),
                f"Alias `{alias}` candidates {cands} must target `{expected_bin}`",
            )
            self.assertEqual(prefix_args, expected_flags, f"Alias `{alias}` args mismatch")

            # Live resolve_and_launch() verification (including uppercase & .exe suffix when applicable)
            variants = [alias, alias.upper()]
            if not alias.endswith((".cpl", ".msc")):
                variants.append(f"{alias.upper()}.EXE")
            for raw_cmd in variants:
                spawned: list[tuple[list[str], bool]] = []
                with (
                    mock.patch.object(
                        self.run_mod,
                        "_resolve_first",
                        side_effect=lambda cs: f"/mock/bin/{Path(cs[0]).name}",
                    ),
                    mock.patch.object(
                        self.run_mod,
                        "_spawn_detached",
                        side_effect=lambda argv, as_admin=False: spawned.append((list(argv), bool(as_admin))),
                    ),
                ):
                    ok, err_key, _kw = self.run_mod.resolve_and_launch(raw_cmd)
                self.assertTrue(ok, f"resolve_and_launch({raw_cmd!r}) failed: {err_key}")
                self.assertIsNone(err_key)
                self.assertEqual(len(spawned), 1)
                argv, is_admin = spawned[0]
                self.assertFalse(is_admin)
                self.assertIn(expected_bin, argv[0])
                self.assertEqual(tuple(argv[1 : 1 + len(expected_flags)]), expected_flags)

        # shell:recent & shell:network URI aliases
        self.assertEqual(self.run_mod._SHELL_URI_ALIASES.get("shell:recent"), "aero7://recent")
        self.assertEqual(self.run_mod._SHELL_URI_ALIASES.get("shell:network"), "aero7://network")
        for shell_cmd, expected_uri in (("shell:recent", "aero7://recent"), ("shell:network", "aero7://network")):
            opened: list[tuple[str, str | None, bool]] = []
            with mock.patch.object(
                self.run_mod,
                "_open_in_explorer",
                side_effect=lambda target, fallback_uri=None, as_admin=False: (
                    opened.append((target, fallback_uri, bool(as_admin))) or (True, None, {})
                ),
            ):
                ok, err_key, _kw = self.run_mod.resolve_and_launch(shell_cmd)
            self.assertTrue(ok)
            self.assertIsNone(err_key)
            self.assertEqual(opened[0][0], expected_uri)

        # shell:startup directory alias -> ~/.config/autostart
        self.assertEqual(self.run_mod._SHELL_DIR_ALIASES.get("shell:startup"), "~/.config/autostart")
        with tempfile.TemporaryDirectory(prefix="aero7_m21_startup_") as td:
            fake_autostart = Path(td) / ".config" / "autostart"
            opened_dirs: list[str] = []
            with (
                mock.patch.object(self.run_mod.os.path, "expanduser", return_value=str(fake_autostart)),
                mock.patch.object(
                    self.run_mod,
                    "_open_in_explorer",
                    side_effect=lambda target, fallback_uri=None, as_admin=False: (
                        opened_dirs.append(target) or (True, None, {})
                    ),
                ),
            ):
                ok, err_key, _kw = self.run_mod.resolve_and_launch("shell:startup")
            self.assertTrue(ok)
            self.assertIsNone(err_key)
            self.assertTrue(fake_autostart.is_dir(), "shell:startup should ensure ~/.config/autostart exists")
            self.assertEqual(opened_dirs, [str(fake_autostart)])

    def test_winver_routes_to_about_windows_dialog_and_cli_flag(self) -> None:
        self.assertIn("winver", self.run_mod._WIN_ALIASES)
        cands, prefix_args = self.run_mod._WIN_ALIASES["winver"]
        self.assertTrue(any("aero7-run" in c for c in cands))
        self.assertEqual(prefix_args, ("--about-windows",))

        # 1. When aero7-run is installed
        spawned: list[list[str]] = []
        with (
            mock.patch.object(self.run_mod, "_resolve_first", return_value="/home/d/.local/bin/aero7-run"),
            mock.patch.object(self.run_mod, "_spawn_detached", side_effect=lambda argv, as_admin=False: spawned.append(list(argv))),
        ):
            ok, err_key, _kw = self.run_mod.resolve_and_launch("WINVER.EXE")
        self.assertTrue(ok)
        self.assertIsNone(err_key)
        self.assertEqual(spawned, [["/home/d/.local/bin/aero7-run", "--about-windows"]])

        # 2. Fallback to sys.executable + aero7_run.py --about-windows when wrapper is not in PATH
        spawned_fb: list[list[str]] = []
        with (
            mock.patch.object(self.run_mod, "_resolve_first", return_value=None),
            mock.patch.object(self.run_mod, "_spawn_detached", side_effect=lambda argv, as_admin=False: spawned_fb.append(list(argv))),
        ):
            ok_fb, err_fb, _kw_fb = self.run_mod.resolve_and_launch("winver")
        self.assertTrue(ok_fb)
        self.assertIsNone(err_fb)
        self.assertEqual(spawned_fb[0][0], sys.executable)
        self.assertEqual(spawned_fb[0][-1], "--about-windows")

        # 3. CLI flag parsing + Aero7AboutWindowsDialog presentation
        parsed = self.run_mod.parse_cli_args(["--about-windows"])
        self.assertTrue(parsed["about_windows"])
        self.assertIsNone(parsed["exec_cmd"])

        events: list[str] = []

        class _FakeAboutDialog:
            def __init__(self, parent: Any = None, modal: bool = True, application: Any = None) -> None:
                events.append(f"init:parent={parent}:modal={modal}:app={application is not None}")
                self._app = application
                self.btn_ok = types.SimpleNamespace(grab_focus=lambda: events.append("focus_ok"))

            def get_application(self) -> Any:
                return self._app

            def present(self) -> None:
                events.append("present")

            def connect(self, sig: str, _cb: Any) -> int:
                events.append(f"connect:{sig}")
                return 1

            def in_destruction(self) -> bool:
                return False

        fake_app = types.SimpleNamespace(add_window=lambda _w: events.append("add_window"))
        with mock.patch.object(self.run_mod, "_resolve_about_windows_dialog_class", return_value=_FakeAboutDialog):
            dlg = self.run_mod._open_about_windows_dialog(app=fake_app, parent=None)
        self.assertIsNotNone(dlg)
        self.assertIn("init:parent=None:modal=False:app=True", events)
        self.assertIn("present", events)
        self.assertIn("focus_ok", events)

    def test_expand_win7_env_vars_all_variables_safety_and_live_launch(self) -> None:
        env = {
            "HOME": "/home/aero",
            "TMPDIR": "/var/tmp/aero-tmp",
            "XDG_CONFIG_HOME": "/home/aero/.config",
            "XDG_DATA_HOME": "/home/aero/.local/share",
            "CUSTOM_APP_DIR": "/opt/tools",
        }
        fn = self.run_mod.expand_win7_env_vars
        self.assertEqual(fn("%USERPROFILE%/Desktop", env=env), "/home/aero/Desktop")
        self.assertEqual(fn("%userprofile%/Desktop", env=env), "/home/aero/Desktop")
        self.assertEqual(fn("%HOME%/Documents", env=env), "/home/aero/Documents")
        self.assertEqual(fn("%TEMP%", env=env), "/var/tmp/aero-tmp")
        self.assertEqual(fn("%TMP%/scratch.log", env=env), "/var/tmp/aero-tmp/scratch.log")
        self.assertEqual(fn("%DESKTOP%", env=env), "/home/aero/Desktop")
        self.assertEqual(fn("%APPDATA%/aero7", env=env), "/home/aero/.config/aero7")
        self.assertEqual(fn("%LOCALAPPDATA%/icons", env=env), "/home/aero/.local/share/icons")
        self.assertEqual(fn("$HOME/Music", env=env), "/home/aero/Music")
        self.assertEqual(fn("${CUSTOM_APP_DIR}/bin/tool", env=env), "/opt/tools/bin/tool")
        self.assertEqual(fn("~/Pictures", env=env), "/home/aero/Pictures")
        self.assertEqual(fn("notepad ~/notes.txt", env=env), "notepad /home/aero/notes.txt")

        # Default os.environ path (smoke test with real host environment)
        self.assertNotIn("%USERPROFILE%", fn("%USERPROFILE%/Desktop"))
        self.assertNotIn("%TEMP%", fn("%TEMP%"))
        self.assertTrue(fn("%TEMP%"))

        # Safety: URL percent-encoding, ~user in URL, unknown vars, and $(...) stay untouched
        self.assertEqual(fn("https://example.com/~alice?q=%20%2F", env=env), "https://example.com/~alice?q=%20%2F")
        self.assertEqual(fn("echo $(whoami) %NO_SUCH_VAR% $NO_SUCH_VAR", env=env), "echo $(whoami) %NO_SUCH_VAR% $NO_SUCH_VAR")

        # Live resolve_and_launch("%TEMP%") opens the resolved temp directory in Explorer
        with tempfile.TemporaryDirectory(prefix="aero7_m21_temp_") as td:
            opened_targets: list[str] = []
            with (
                mock.patch.dict(os.environ, {"TMPDIR": td, "TEMP": td, "TMP": td}),
                mock.patch.object(
                    self.run_mod,
                    "_open_in_explorer",
                    side_effect=lambda target, fallback_uri=None, as_admin=False: (
                        opened_targets.append(target) or (True, None, {})
                    ),
                ),
            ):
                ok, err_key, _kw = self.run_mod.resolve_and_launch("%TEMP%")
            self.assertTrue(ok)
            self.assertIsNone(err_key)
            self.assertEqual(opened_targets, [td])

    def test_ctrl_shift_enter_elevated_execution_pkexec_and_headless_exec_cli(self) -> None:
        Gdk = self.run_mod.Gdk
        ctrl_shift = Gdk.ModifierType.CONTROL_MASK | Gdk.ModifierType.SHIFT_MASK
        ctrl_shift_alt = ctrl_shift | Gdk.ModifierType.ALT_MASK

        # 1. Pure key-matcher behavior
        matcher = self.run_mod.Aero7RunWindow._is_ctrl_shift_enter
        self.assertTrue(matcher(Gdk.KEY_Return, ctrl_shift))
        self.assertTrue(matcher(Gdk.KEY_KP_Enter, ctrl_shift))
        self.assertFalse(matcher(Gdk.KEY_Return, 0))
        self.assertFalse(matcher(Gdk.KEY_Return, Gdk.ModifierType.CONTROL_MASK))
        self.assertFalse(matcher(Gdk.KEY_Return, Gdk.ModifierType.SHIFT_MASK))
        self.assertFalse(matcher(Gdk.KEY_Return, ctrl_shift_alt))

        # 2. Both window and entry key handlers dispatch force_admin=True on Ctrl+Shift+Enter
        executed: list[bool] = []
        fake_win = types.SimpleNamespace(
            _is_ctrl_shift_enter=matcher,
            _history_pop=None,
            _execute_current_command=lambda *, force_admin=False: executed.append(bool(force_admin)),
        )
        self.assertTrue(
            self.run_mod.Aero7RunWindow._on_window_key_pressed(fake_win, None, Gdk.KEY_Return, 0, ctrl_shift)
        )
        self.assertTrue(
            self.run_mod.Aero7RunWindow._on_entry_key_pressed(fake_win, None, Gdk.KEY_KP_Enter, 0, ctrl_shift)
        )
        self.assertEqual(executed, [True, True])

        # 3. _spawn_detached(as_admin=True) builds `pkexec env ... -- <cmd>` without XDG_RUNTIME_DIR
        popen_calls: list[list[str]] = []
        with (
            mock.patch.object(self.run_mod.os, "geteuid", return_value=1000, create=True),
            mock.patch.object(self.run_mod.shutil, "which", return_value="/usr/bin/pkexec"),
            mock.patch.dict(
                os.environ,
                {"DISPLAY": ":0", "WAYLAND_DISPLAY": "wayland-0", "XDG_RUNTIME_DIR": "/run/user/1000"},
                clear=False,
            ),
            mock.patch.object(
                self.run_mod.subprocess,
                "Popen",
                side_effect=lambda cmd, **_kw: popen_calls.append(list(cmd)),
            ),
        ):
            self.run_mod._spawn_detached(["/usr/bin/aero7-taskmgr", "--tab=services"], as_admin=True)
        self.assertEqual(len(popen_calls), 1)
        spawned_cmd = popen_calls[0]
        self.assertEqual(spawned_cmd[:2], ["/usr/bin/pkexec", "env"])
        self.assertIn("--", spawned_cmd)
        sep_idx = spawned_cmd.index("--")
        self.assertEqual(spawned_cmd[sep_idx + 1 :], ["/usr/bin/aero7-taskmgr", "--tab=services"])
        self.assertFalse(
            any(tok.startswith("XDG_RUNTIME_DIR=") for tok in spawned_cmd[:sep_idx]),
            "Must never forward unprivileged XDG_RUNTIME_DIR into pkexec root env",
        )

        # 4. Headless `--exec` CLI parsing & execution (zero Gtk.Application spin-up)
        p1 = self.run_mod.parse_cli_args(["--exec", "mmsys.cpl"])
        self.assertEqual(p1["exec_cmd"], "mmsys.cpl")
        self.assertFalse(p1["as_admin"])
        p2 = self.run_mod.parse_cli_args(["--admin", "--exec=services.msc"])
        self.assertEqual(p2["exec_cmd"], "services.msc")
        self.assertTrue(p2["as_admin"])

        with (
            mock.patch.object(self.run_mod, "resolve_and_launch", return_value=(True, None, {})) as mock_rl,
            mock.patch.object(self.run_mod, "Aero7RunApp", side_effect=AssertionError("Must not launch GUI on --exec")),
        ):
            rc = self.run_mod.main(["aero7-run", "--admin", "--exec", "services.msc"])
        self.assertEqual(rc, 0)
        mock_rl.assert_called_once_with("services.msc", as_admin=True)

        err_buf = io.StringIO()
        with (
            contextlib.redirect_stderr(err_buf),
            mock.patch.object(
                self.run_mod,
                "resolve_and_launch",
                return_value=(False, "err.not_found", {"cmd": "no_such_cmd"}),
            ),
            mock.patch.object(self.run_mod, "Aero7RunApp", side_effect=AssertionError("Must not launch GUI on --exec")),
        ):
            rc_fail = self.run_mod.main(["aero7-run", "--exec=no_such_cmd"])
        self.assertEqual(rc_fail, 1)
        self.assertIn("no_such_cmd", err_buf.getvalue())


if __name__ == "__main__":
    unittest.main()
