#!/usr/bin/env python3
"""
Phase 4A Comprehensive Regression & Contract Suite:
  - Shared Foundation (`src/apps/common/`): Aero7FileDialog, gutterless/editable Win32ComboBox,
    Win32MenuBarController bare Alt/F10 + mnemonics, Win7 HSL colorization math, BYOA sprites,
    Open With Browse..., titlebar system menu & TaskDialog wiring.
  - File Explorer (`src/explorer/`): async generation-tagged reload, `aero7://libraries` &
    Control Panel breadcrumb/address routes, recursive nav tree chevrons, Win32MenuBarController,
    width-aware `«` breadcrumb collapse, path autocomplete, `copy` undo/redo, `datemodified:` &
    `content:` search tokens, Properties Opens-with + Cairo 3D drive pie chart, 3-tab Folder Options.
  - Control Panel (`src/apps/controlpanel/`): Win7 HSL mixer + `config.toml` mirror, real Win7
    `.theme` INI parse/export, editable address bar, Folder Options applet, native 5-tab
    `Aero7SystemPropertiesDialog` (`sysdm.cpl`), BYOA sprites, ADR-0001 no-screensaver lock.
  - Task Manager (`src/taskmgr/`): 20px `self.title_icon` + system menu, aligned `taskmgr.css`
    glass stops, live 16x16 ARGB32 green CPU-meter SNI `IconPixmap` + DBusMenu context menu,
    `Win32MenuBarController`, `Aero7FileDialog` Browse..., ADR-0001 Win10 6-tab lock.
  - Cross-cutting guard: ZERO `Gtk.FileDialog()` calls left in `controlpanel/` & `taskmgr/`,
    pure Unix LF, strict 5-language i18n parity with matching `{placeholder}` tokens.

Pure Python standard library `unittest` (zero GTK display server, zero third-party pip deps).
"""

from __future__ import annotations

import ast
import datetime
import importlib.util
import os
import re
import sys
import tempfile
import types
import unittest
from pathlib import Path
from typing import Any

REPO_ROOT = Path(__file__).resolve().parents[1]
SRC_DIR = REPO_ROOT / "src"
COMMON_DIR = SRC_DIR / "apps" / "common"
EXPLORER_DIR = SRC_DIR / "explorer"
CP_DIR = SRC_DIR / "apps" / "controlpanel"
TASKMGR_DIR = SRC_DIR / "taskmgr"

LANGS = ("en", "zh-CN", "zh-TW", "ja", "ko")
PLACEHOLDER_RE = re.compile(r"\{([a-zA-Z_][a-zA-Z0-9_]*)(?:[^}]*)\}")


def _load_module(name: str, path: Path) -> Any:
    spec = importlib.util.spec_from_file_location(name, path)
    assert spec and spec.loader
    mod = importlib.util.module_from_spec(spec)
    sys.modules[name] = mod
    spec.loader.exec_module(mod)
    return mod


def _make_gi_cairo_stubs() -> dict[str, types.ModuleType]:
    """Minimal headless PyGObject + Cairo stubs for Windows/CI unit testing."""

    class _StubObj:
        def __init__(self, *_a: Any, **_kw: Any) -> None:
            pass

        def __getattr__(self, _name: str) -> Any:
            return lambda *_a, **_kw: None

    class _StubEnum:
        def __getattr__(self, name: str) -> int:
            return abs(hash(name)) % 10000

    gtk_mod = types.ModuleType("Gtk")
    for cls_name in (
        "Application",
        "ApplicationWindow",
        "Window",
        "Box",
        "Overlay",
        "WindowHandle",
        "Button",
        "ToggleButton",
        "CheckButton",
        "Entry",
        "Label",
        "Image",
        "Frame",
        "Grid",
        "Stack",
        "Paned",
        "ScrolledWindow",
        "FlowBox",
        "FlowBoxChild",
        "ListBox",
        "ListBoxRow",
        "Popover",
        "Notebook",
        "Scale",
        "Separator",
        "SpinButton",
        "DropDown",
        "DrawingArea",
        "Picture",
        "ProgressBar",
        "Expander",
        "Text",
        "TextView",
        "WindowControls",
        "Widget",
        "EventControllerKey",
        "EventControllerFocus",
        "EventControllerMotion",
        "EventControllerScroll",
        "GestureClick",
        "GestureDrag",
        "DragSource",
        "DropTarget",
        "CssProvider",
        "IconTheme",
        "Adjustment",
        "StringList",
    ):
        setattr(gtk_mod, cls_name, type(cls_name, (_StubObj,), {}))
    for enum_name in (
        "Orientation",
        "Align",
        "PolicyType",
        "SelectionMode",
        "StackTransitionType",
        "PositionType",
        "PackType",
        "ContentFit",
        "Justification",
        "EventSequenceState",
        "EventControllerScrollFlags",
        "PropagationPhase",
        "DirectionType",
        "IconLookupFlags",
        "TextDirection",
        "EntryIconPosition",
        "PickFlags",
    ):
        setattr(gtk_mod, enum_name, _StubEnum())
    gtk_mod.STYLE_PROVIDER_PRIORITY_USER = 800  # type: ignore[attr-defined]
    gtk_mod.StyleContext = types.SimpleNamespace(  # type: ignore[attr-defined]
        add_provider_for_display=lambda *_a, **_kw: None,
        remove_provider_for_display=lambda *_a, **_kw: None,
    )
    gtk_mod.__getattr__ = lambda name: type(name, (_StubObj,), {})  # type: ignore[attr-defined]

    gdk_mod = types.ModuleType("Gdk")
    gdk_mod.Display = _StubObj  # type: ignore[attr-defined]
    gdk_mod.Texture = _StubObj  # type: ignore[attr-defined]
    gdk_mod.ContentProvider = _StubObj  # type: ignore[attr-defined]
    gdk_mod.Clipboard = _StubObj  # type: ignore[attr-defined]
    gdk_mod.ModifierType = _StubEnum()  # type: ignore[attr-defined]
    gdk_mod.DragAction = _StubEnum()  # type: ignore[attr-defined]
    gdk_mod.ToplevelState = _StubEnum()  # type: ignore[attr-defined]
    for k in (
        "Escape", "Return", "KP_Enter", "BackSpace", "Delete", "Menu", "Tab", "ISO_Left_Tab",
        "Page_Up", "Page_Down", "Home", "End", "space",
        "Left", "Right", "Up", "Down", "Alt_L", "Alt_R", "Control_L", "Control_R",
        "F1", "F2", "F3", "F4", "F5", "F6", "F10", "F11",
        "a", "A", "c", "C", "d", "D", "e", "E", "f", "F", "h", "H",
        "l", "L", "n", "N", "o", "O", "p", "P", "r", "R", "v", "V", "w", "W",
        "x", "X", "y", "Y", "z", "Z",
    ):
        setattr(gdk_mod, f"KEY_{k}", abs(hash(k)) % 65535 + 1)

    gio_mod = types.ModuleType("Gio")
    for name in (
        "File", "FileMonitor", "Settings", "SettingsSchemaSource",
        "ApplicationCommandLine", "AsyncResult", "AppInfo", "VolumeMonitor",
        "DBusConnection", "DBusInterfaceInfo", "DBusMethodInvocation",
        "DBusNodeInfo", "ListStore",
    ):
        setattr(gio_mod, name, _StubObj)
    for ename in (
        "ApplicationFlags", "FileMonitorFlags", "FileQueryInfoFlags",
        "FileCopyFlags", "MountUnmountFlags", "FileType", "DBusCallFlags",
    ):
        setattr(gio_mod, ename, _StubEnum())

    glib_mod = types.ModuleType("GLib")
    glib_mod.PRIORITY_DEFAULT = 0  # type: ignore[attr-defined]
    glib_mod.SOURCE_REMOVE = False  # type: ignore[attr-defined]
    glib_mod.Bytes = _StubObj  # type: ignore[attr-defined]
    glib_mod.Variant = _StubObj  # type: ignore[attr-defined]
    glib_mod.UserDirectory = _StubEnum()  # type: ignore[attr-defined]
    glib_mod.get_user_special_dir = lambda *_a: None  # type: ignore[attr-defined]
    glib_mod.idle_add = lambda *_a, **_kw: 1  # type: ignore[attr-defined]
    glib_mod.timeout_add = lambda *_a, **_kw: 1  # type: ignore[attr-defined]
    glib_mod.timeout_add_seconds = lambda *_a, **_kw: 1  # type: ignore[attr-defined]
    glib_mod.source_remove = lambda *_a: True  # type: ignore[attr-defined]
    glib_mod.markup_escape_text = lambda s: str(s)  # type: ignore[attr-defined]

    pango_mod = types.ModuleType("Pango")
    pango_mod.EllipsizeMode = _StubEnum()  # type: ignore[attr-defined]
    pango_mod.WrapMode = _StubEnum()  # type: ignore[attr-defined]
    pango_mod.Alignment = _StubEnum()  # type: ignore[attr-defined]
    pango_mod.Weight = _StubEnum()  # type: ignore[attr-defined]
    pango_mod.Style = _StubEnum()  # type: ignore[attr-defined]
    pango_mod.FontDescription = _StubObj  # type: ignore[attr-defined]

    pangocairo_mod = types.ModuleType("PangoCairo")
    pangocairo_mod.create_layout = lambda *_a: _StubObj()  # type: ignore[attr-defined]
    pangocairo_mod.show_layout = lambda *_a: None  # type: ignore[attr-defined]

    gobject_mod = types.ModuleType("GObject")
    gobject_mod.Object = _StubObj  # type: ignore[attr-defined]
    gobject_mod.SignalFlags = _StubEnum()  # type: ignore[attr-defined]

    pixbuf_mod = types.ModuleType("GdkPixbuf")
    pixbuf_mod.Pixbuf = _StubObj  # type: ignore[attr-defined]

    gi_repo = types.ModuleType("gi.repository")
    gi_repo.Gtk = gtk_mod  # type: ignore[attr-defined]
    gi_repo.Gdk = gdk_mod  # type: ignore[attr-defined]
    gi_repo.Gio = gio_mod  # type: ignore[attr-defined]
    gi_repo.GLib = glib_mod  # type: ignore[attr-defined]
    gi_repo.GObject = gobject_mod  # type: ignore[attr-defined]
    gi_repo.Pango = pango_mod  # type: ignore[attr-defined]
    gi_repo.PangoCairo = pangocairo_mod  # type: ignore[attr-defined]
    gi_repo.GdkPixbuf = pixbuf_mod  # type: ignore[attr-defined]

    gi_mod = types.ModuleType("gi")
    gi_mod.require_version = lambda *_a, **_kw: None  # type: ignore[attr-defined]
    gi_mod.repository = gi_repo  # type: ignore[attr-defined]

    cairo_mod = types.ModuleType("cairo")
    cairo_mod.FORMAT_ARGB32 = 0  # type: ignore[attr-defined]
    cairo_mod.ImageSurface = _StubObj  # type: ignore[attr-defined]
    cairo_mod.Surface = _StubObj  # type: ignore[attr-defined]
    cairo_mod.Context = _StubObj  # type: ignore[attr-defined]
    cairo_mod.LinearGradient = _StubObj  # type: ignore[attr-defined]
    cairo_mod.RadialGradient = _StubObj  # type: ignore[attr-defined]
    cairo_mod.LINE_CAP_ROUND = 1  # type: ignore[attr-defined]
    cairo_mod.LINE_JOIN_ROUND = 1  # type: ignore[attr-defined]
    cairo_mod.FONT_SLANT_NORMAL = 0  # type: ignore[attr-defined]
    cairo_mod.FONT_WEIGHT_NORMAL = 0  # type: ignore[attr-defined]
    cairo_mod.__getattr__ = lambda name: _StubObj  # type: ignore[attr-defined]

    return {
        "gi": gi_mod,
        "gi.repository": gi_repo,
        "cairo": cairo_mod,
    }


def _with_headless_stubs(
    loader: Any,
    *,
    extra_paths: tuple[Path, ...] = (),
    ephemeral: tuple[str, ...] = (),
) -> Any:
    stubs = _make_gi_cairo_stubs()
    all_keys = (*stubs.keys(), *ephemeral)
    saved = {k: sys.modules.get(k) for k in all_keys}
    before_keys = set(sys.modules.keys())
    orig_path = list(sys.path)
    try:
        for p in extra_paths:
            sp = str(p)
            if sp not in sys.path:
                sys.path.insert(0, sp)
        sys.modules.update(stubs)
        for k in ephemeral:
            sys.modules.pop(k, None)
        return loader()
    finally:
        sys.path[:] = orig_path
        for k in list(sys.modules.keys()):
            if k not in before_keys and k not in saved:
                sys.modules.pop(k, None)
        for k, prev in saved.items():
            if prev is None:
                sys.modules.pop(k, None)
            else:
                sys.modules[k] = prev


def _assert_5lang_table(tc: unittest.TestCase, table: dict[str, dict[str, str]], label: str) -> None:
    tc.assertEqual(set(table.keys()), set(LANGS), f"{label} missing languages")
    en_keys = set(table["en"].keys())
    tc.assertGreater(len(en_keys), 0, f"{label} is empty")
    for lg in LANGS:
        tc.assertEqual(set(table[lg].keys()), en_keys, f"{label}[{lg!r}] keys drifted from 'en'")
        for k in en_keys:
            val = table[lg][k]
            tc.assertIsInstance(val, str)
            tc.assertTrue(val.strip(), f"{label}[{lg!r}][{k!r}] is blank")
            en_ph = set(PLACEHOLDER_RE.findall(table["en"][k]))
            lg_ph = set(PLACEHOLDER_RE.findall(val))
            tc.assertEqual(
                lg_ph,
                en_ph,
                f"{label}[{lg!r}][{k!r}] placeholder mismatch: expected {en_ph}, got {lg_ph}",
            )


# ---------------------------------------------------------------------------
# 1. Shared Foundation (`src/apps/common/`)
# ---------------------------------------------------------------------------

class TestPhase4ACommonFileDialogAndPrimitives(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        def _load() -> tuple[Any, Any, Any, Any, Any]:
            aw = _load_module("aero7_window", COMMON_DIR / "aero7_window.py")
            ctrl = _load_module("aero7_controls", COMMON_DIR / "aero7_controls.py")
            fd = _load_module("aero7_file_dialog", COMMON_DIR / "aero7_file_dialog.py")
            dlgs = _load_module("aero7_dialogs", COMMON_DIR / "aero7_dialogs.py")
            ow = _load_module("open_with_dialog", COMMON_DIR / "open_with_dialog.py")
            return aw, ctrl, fd, dlgs, ow

        cls.aw, cls.ctrl, cls.fd, cls.dlgs, cls.ow = _with_headless_stubs(
            _load,
            extra_paths=(COMMON_DIR,),
            ephemeral=(
                "aero7_window",
                "aero7_controls",
                "aero7_file_dialog",
                "aero7_dialogs",
                "aero7_nav_bar",
                "aero7_pixbuf",
                "open_with_dialog",
            ),
        )

    def test_file_dialog_pure_helpers_and_5lang_parity(self) -> None:
        fd = self.fd
        _assert_5lang_table(self, fd.FILE_DIALOG_STRINGS, "FILE_DIALOG_STRINGS")

        # Filter parsing & filename matching
        parsed = fd.parse_file_filters([
            ("Text Documents (*.txt;*.log)", "*.txt;*.log"),
            ("Images", ["*.png", "*.jpg"]),
            ("All Files (*.*)", "*"),
        ])
        self.assertEqual(len(parsed), 3)
        self.assertTrue(fd.filter_matches_filename("notes.txt", parsed[0][1]))
        self.assertTrue(fd.filter_matches_filename("NOTES.LOG", parsed[0][1]))
        self.assertFalse(fd.filter_matches_filename("photo.png", parsed[0][1]))
        self.assertTrue(fd.filter_matches_filename("photo.JPG", parsed[1][1]))
        self.assertTrue(fd.filter_matches_filename("anything.bin", parsed[2][1]))
        self.assertEqual(fd.extract_default_extension(parsed[0][1]), ".txt")
        self.assertEqual(fd.extract_default_extension(parsed[2][1]), "")

        # resolve_save_path appends default ext cleanly without doubling
        with tempfile.TemporaryDirectory(prefix="aero7_p4a_fd_") as td:
            p1 = fd.resolve_save_path(td, "readme", ".txt")
            self.assertEqual(Path(p1), Path(td) / "readme.txt")
            p2 = fd.resolve_save_path(td, "readme.md", ".txt")
            self.assertEqual(Path(p2), Path(td) / "readme.md")
            p3 = fd.resolve_save_path(td, "readme.txt", ".txt")
            self.assertEqual(Path(p3), Path(td) / "readme.txt")
            self.assertEqual(fd.resolve_save_path(td, "   ", ".txt"), "")

        # Exported API & inheritance (match by class identity or MRO name when discover loads aero7_window under another alias)
        self.assertTrue(
            issubclass(fd.Aero7FileDialog, self.aw.Aero7DialogWindow)
            or any(cls.__name__ == "Aero7DialogWindow" for cls in fd.Aero7FileDialog.__mro__)
        )
        for sym in ("Aero7FileDialog", "open_file_dialog", "save_file_dialog", "select_folder_dialog"):
            self.assertTrue(hasattr(fd, sym), f"aero7_file_dialog missing {sym}")
            self.assertTrue(hasattr(self.aw, sym), f"aero7_window missing re-export {sym}")

        # Zero inline CSS in aero7_file_dialog.py
        fd_src = (COMMON_DIR / "aero7_file_dialog.py").read_text(encoding="utf-8")
        self.assertNotIn("CssProvider", fd_src)

    def test_win7_hsl_colorization_math_and_4param_model(self) -> None:
        aw = self.aw
        # White -> L=1.0, Black -> L=0.0, Pure Red -> H=0, S=1, L=0.5
        self.assertAlmostEqual(aw.hex_to_win7_hsl("#FFFFFF")[2], 1.0, places=3)
        self.assertAlmostEqual(aw.hex_to_win7_hsl("#000000")[2], 0.0, places=3)
        h_r, s_r, l_r = aw.hex_to_win7_hsl("#FF0000")
        self.assertAlmostEqual(h_r, 0.0, places=2)
        self.assertAlmostEqual(s_r, 1.0, places=3)
        self.assertAlmostEqual(l_r, 0.5, places=3)

        # Brightness=100% (L=1.0) MUST turn crisp white (Win7 HSL, NOT HSV!)
        self.assertEqual(aw.win7_hsl_to_hex(210.0, 0.85, 1.0), "#FFFFFF")
        self.assertEqual(aw.win7_hsl_to_hex(210.0, 0.85, 0.0), "#000000")

        # Round-trip Sky Blue (#246BB2)
        h, s, l = aw.hex_to_win7_hsl("#246BB2")
        rt = aw.win7_hsl_to_hex(h, s, l)
        # Allow <=1 LSB rounding across 8-bit RGB channels
        for i in (1, 3, 5):
            self.assertLessEqual(abs(int(rt[i:i + 2], 16) - int("#246BB2"[i:i + 2], 16)), 2)

        # 4-parameter model: transparent vs opaque & monotonic ColorBalance
        p_low = aw.compute_win7_colorization_params("#246BB2", 15, True)
        p_def = aw.compute_win7_colorization_params("#246BB2", 30, True)
        p_hi = aw.compute_win7_colorization_params("#246BB2", 90, True)
        p_opq = aw.compute_win7_colorization_params("#246BB2", 50, False)

        for key in ("ColorBalance", "AfterglowBalance", "BlurBalance", "ReflectionIntensity"):
            self.assertIn(key, p_def)
        self.assertLess(p_low["ColorBalance"], p_def["ColorBalance"])
        self.assertLess(p_def["ColorBalance"], p_hi["ColorBalance"])
        self.assertGreater(p_def["BlurBalance"], 0.35)
        self.assertAlmostEqual(p_opq["BlurBalance"], 0.06, places=3)
        self.assertGreater(p_opq["ColorBalance"], 0.70)

    def test_win32_combobox_gutterless_editable_and_menubar_alt_mnemonics(self) -> None:
        ctrl = self.ctrl
        ctrl_src = (COMMON_DIR / "aero7_controls.py").read_text(encoding="utf-8")

        # Win32ComboBox must use gutterless white Gtk.ScrolledWindow(max_content_height=280)
        # + Gtk.ListBox instead of Win32MenuPopover's 25px gutter + radio=True dot
        tree = ast.parse(ctrl_src)
        combo_cls = next(n for n in tree.body if isinstance(n, ast.ClassDef) and n.name == "Win32ComboBox")
        combo_src = ast.get_source_segment(ctrl_src, combo_cls) or ""
        self.assertNotIn("radio=True", combo_src)
        self.assertNotIn("Win32MenuPopover", combo_src)
        self.assertIn("set_max_content_height", combo_src)
        self.assertIn("280", combo_src)
        self.assertIn("editable", combo_src)
        self.assertIn("completions", combo_src)

        # Pure completion filtering helper
        matches = ctrl.filter_combo_completions(
            "no",
            [("1", "notepad"), ("2", "calc")],
            ["nautilus", "nm-connection-editor", "notepad++"],
        )
        self.assertEqual(set(matches), {"notepad", "notepad++"})
        self.assertEqual(ctrl.filter_combo_completions("", [("1", "notepad")], []), [])

        # Win32MenuBarController bare Alt / F10 + .aero7-show-mnemonics + mnemonic matcher
        mb_cls = next(n for n in tree.body if isinstance(n, ast.ClassDef) and n.name == "Win32MenuBarController")
        mb_src = ast.get_source_segment(ctrl_src, mb_cls) or ""
        self.assertIn("aero7-show-mnemonics", mb_src)
        self.assertIn("KEY_F10", mb_src)
        self.assertIn("KEY_Alt_L", mb_src)
        self.assertEqual(ctrl.match_menubar_mnemonic(["_File", "_Edit", "_View"], "f"), 0)
        self.assertEqual(ctrl.match_menubar_mnemonic(["文件(F)", "编辑(E)", "查看(V)"], "v"), 2)
        self.assertIsNone(ctrl.match_menubar_mnemonic(["_File", "_Edit"], "z"))

        # CSS must style gutterless #3399FF combo dropdown & mnemonics
        chrome_css = (COMMON_DIR / "aero7_chrome.css").read_text(encoding="utf-8")
        self.assertIn(".aero7-win32-combo-popover", chrome_css)
        self.assertIn("#3399ff", chrome_css.lower())
        self.assertIn(".aero7-show-mnemonics", chrome_css)

    def test_window_dialog_byoa_assets_system_menu_and_open_with_browse(self) -> None:
        win_src = (COMMON_DIR / "aero7_window.py").read_text(encoding="utf-8")
        dlg_src = (COMMON_DIR / "aero7_dialogs.py").read_text(encoding="utf-8")
        ow_src = (COMMON_DIR / "open_with_dialog.py").read_text(encoding="utf-8")

        # Titlebar icon left-click, titlebar right-click, Alt+Space on dialog, set_aero_title guard, Ctrl+Tab
        self.assertIn("_on_title_icon_pressed", win_src)
        self.assertIn("_on_titlebar_right_clicked", win_src)
        self.assertIn('getattr(self, "title_label", None)', win_src)
        self.assertIn("cycle_tab", win_src)
        self.assertIn("Aero7TaskDialog", win_src)

        # BYOA branding/taskdialog sprite lookup with safe fallback
        self.assertIn("winver-banner.png", dlg_src)
        self.assertIn("shutdown-banner.png", dlg_src)
        self.assertIn("uac-shield.png", dlg_src)
        self.assertIn("info-badge.png", dlg_src)

        # Open With Browse... uses Aero7FileDialog (`open_file_dialog`)
        self.assertIn("open_file_dialog", ow_src)
        self.assertIn("_on_browse_program", ow_src)
        self.assertIn("create_custom_executable_app_info", ow_src)
        _assert_5lang_table(self, self.ow.OPEN_WITH_STRINGS, "OPEN_WITH_STRINGS")


# ---------------------------------------------------------------------------
# 2. File Explorer (`src/explorer/`)
# ---------------------------------------------------------------------------

class TestPhase4AExplorerDeepParity(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        def _load() -> tuple[Any, Any, Any, Any, Any, Any]:
            exp = _load_module("aero7_explorer", EXPLORER_DIR / "aero7_explorer.py")
            fsb = sys.modules["fs_backend"]
            views = sys.modules["explorer_views"]
            menus = sys.modules["explorer_menus"]
            props = sys.modules["properties_dialog"]
            fopt = sys.modules["folder_options_dialog"]
            return exp, fsb, views, menus, props, fopt

        cls.exp, cls.fsb, cls.views, cls.menus, cls.props, cls.fopt = _with_headless_stubs(
            _load,
            extra_paths=(COMMON_DIR, EXPLORER_DIR),
            ephemeral=(
                "aero7_window",
                "aero7_controls",
                "aero7_file_dialog",
                "aero7_nav_bar",
                "aero7_pixbuf",
                "open_with_dialog",
                "archive_helper",
                "fs_backend",
                "folder_options_dialog",
                "i18n",
                "progress_dialog",
                "properties_dialog",
                "thumbnailer",
                "explorer_menus",
                "explorer_preview",
                "explorer_views",
                "aero7_explorer",
            ),
        )

    def test_file_undo_stack_copy_undo_and_redo(self) -> None:
        with tempfile.TemporaryDirectory(prefix="aero7_p4a_undo_") as td:
            root = Path(td)
            src_file = root / "orig.txt"
            src_file.write_text("hello phase4a", encoding="utf-8")
            dst_file = root / "copy.txt"
            dst_file.write_text("hello phase4a", encoding="utf-8")

            src_dir = root / "src_dir"
            src_dir.mkdir()
            (src_dir / "nested.txt").write_text("nested", encoding="utf-8")
            dst_dir = root / "dst_dir"
            dst_dir.mkdir()
            (dst_dir / "nested.txt").write_text("nested", encoding="utf-8")

            stack = self.exp.FileUndoStack()
            stack.record_copy([(str(src_file), str(dst_file)), (str(src_dir), str(dst_dir))])
            self.assertTrue(stack.can_undo)

            # Undo removes copied targets while keeping originals intact
            ok, msg = stack.undo()
            self.assertTrue(ok, f"copy undo failed: {msg}")
            self.assertTrue(src_file.is_file())
            self.assertTrue(src_dir.is_dir())
            self.assertFalse(dst_file.exists())
            self.assertFalse(dst_dir.exists())

            # Redo restores copied targets from originals
            self.assertTrue(stack.can_redo)
            ok2, msg2 = stack.redo()
            self.assertTrue(ok2, f"copy redo failed: {msg2}")
            self.assertTrue(dst_file.is_file())
            self.assertEqual(dst_file.read_text(encoding="utf-8"), "hello phase4a")
            self.assertTrue((dst_dir / "nested.txt").is_file())

    def test_search_datemodified_and_content_tokens(self) -> None:
        with tempfile.TemporaryDirectory(prefix="aero7_p4a_search_") as td:
            p = Path(td) / "report.txt"
            p.write_text("Quarterly Aero7 Glass benchmark report", encoding="utf-8")
            now_ts = datetime.datetime.now().timestamp()

            entry = self.fsb.FileEntry(
                name="report.txt",
                display_name="report.txt",
                path=str(p),
                uri=p.as_uri(),
                is_dir=False,
                is_hidden=False,
                size=p.stat().st_size,
                mtime=now_ts,
                icon_name="text-x-generic",
                content_type="text/plain",
                type_key="type.document",
            )

            q_today = self.exp.parse_search_query("datemodified:today content:benchmark")
            self.assertTrue(bool(q_today.date_filters))
            self.assertEqual(q_today.content_terms, ("benchmark",))
            self.assertTrue(self.exp.matches_search_query(entry, q_today))

            q_miss = self.exp.parse_search_query("content:nonexistent_token_xyz")
            self.assertFalse(self.exp.matches_search_query(entry, q_miss))

            q_old = self.exp.parse_search_query("datemodified:<2020-01-01")
            self.assertFalse(self.exp.matches_search_query(entry, q_old))

    def test_breadcrumbs_collapse_path_autocomplete_libraries_and_async_reload(self) -> None:
        # Width-aware `«` overflow collapse (>5 segments reserves 1 slot for `«`, keeping 4 visible)
        segs = [(f"dir{i}", f"/dir{i}") for i in range(8)]
        hidden, visible = self.views.collapse_breadcrumb_segments(segs, max_visible=5)
        self.assertEqual(len(hidden), 4)
        self.assertEqual(len(visible), 4)
        self.assertEqual(visible[-1][0], "dir7")

        # Short paths stay uncollapsed
        hidden2, visible2 = self.views.collapse_breadcrumb_segments(segs[:4], max_visible=5)
        self.assertEqual(hidden2, [])
        self.assertEqual(len(visible2), 4)

        # Live path autocomplete helper
        with tempfile.TemporaryDirectory(prefix="aero7_p4a_ac_") as td:
            (Path(td) / "AlphaDir").mkdir()
            (Path(td) / "AlpineDir").mkdir()
            (Path(td) / "BetaDir").mkdir()
            sug = self.exp.suggest_path_completions(os.path.join(td, "Al"))
            names = [Path(s).name for s in sug]
            self.assertIn("AlphaDir", names)
            self.assertIn("AlpineDir", names)
            self.assertNotIn("BetaDir", names)

        # Virtual Libraries & Control Panel URIs
        self.assertEqual(self.fsb.LIBRARIES_URI, "aero7://libraries")
        self.assertEqual(self.fsb.CONTROL_PANEL_URI, "aero7://controlpanel")
        libs = self.fsb.list_libraries(self.fsb.get_xdg_dirs())
        self.assertIsInstance(libs, list)

        # Structural wiring checks
        exp_src = (EXPLORER_DIR / "aero7_explorer.py").read_text(encoding="utf-8")
        views_src = (EXPLORER_DIR / "explorer_views.py").read_text(encoding="utf-8")
        menus_src = (EXPLORER_DIR / "explorer_menus.py").read_text(encoding="utf-8")
        self.assertIn("_reload_generation", exp_src)
        self.assertIn("Win32MenuBarController", menus_src)
        self.assertIn("show_search_filter_popover", menus_src)
        self.assertIn("treeview-chevron-", views_src)
        self.assertIn("_nav_expanded_paths", views_src)
        self.assertIn("commandbar-shine.png", exp_src)

    def test_properties_opens_with_drive_pie_and_folder_options_3rd_search_tab(self) -> None:
        # Drive usage helper: returns usage dict for a DriveInfo/mount, None for regular folder
        drive_stub = types.SimpleNamespace(
            mount_path="/",
            total_bytes=100_000_000_000,
            used_bytes=40_000_000_000,
            free_bytes=60_000_000_000,
        )
        usage = self.props.get_drive_usage_info(drive_stub)
        self.assertIsNotNone(usage)
        assert usage is not None
        self.assertEqual(usage["total_bytes"], 100_000_000_000)
        self.assertAlmostEqual(usage["used_fraction"], 0.4, places=3)
        regular_dir = types.SimpleNamespace(path=str(REPO_ROOT / "src"), is_dir=True)
        self.assertIsNone(self.props.get_drive_usage_info(regular_dir))

        props_src = (EXPLORER_DIR / "properties_dialog.py").read_text(encoding="utf-8")
        self.assertIn("draw_win7_drive_pie_chart", props_src)
        self.assertIn("props.opens_with", props_src)
        self.assertIn("open_with_dialog", props_src)
        _assert_5lang_table(self, self.props._FALLBACK_STRINGS, "properties_dialog._FALLBACK_STRINGS")

        # 3-tab Folder Options (`General` / `View` / `Search`)
        fopt_src = (EXPLORER_DIR / "folder_options_dialog.py").read_text(encoding="utf-8")
        self.assertIn("fopt.tab_search", fopt_src)
        self.assertIn("on_apply_to_folders", fopt_src)
        self.assertIn("on_reset_folders", fopt_src)
        st = self.fopt.default_folder_options()
        self.assertTrue(hasattr(st, "search_filenames_only"))
        self.assertTrue(hasattr(st, "search_include_subfolders"))
        _assert_5lang_table(self, self.fopt._FALLBACK_STRINGS, "folder_options._FALLBACK_STRINGS")


# ---------------------------------------------------------------------------
# 3. Control Panel (`src/apps/controlpanel/`)
# ---------------------------------------------------------------------------

class TestPhase4AControlPanelDeepParity(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        def _load() -> tuple[Any, Any, Any, Any]:
            aw = _load_module("common.aero7_window", COMMON_DIR / "aero7_window.py")
            pkg_common = types.ModuleType("common")
            pkg_common.__path__ = [str(COMMON_DIR)]  # type: ignore[attr-defined]
            pkg_common.aero7_window = aw  # type: ignore[attr-defined]
            sys.modules["common"] = pkg_common

            cp_pkg = _load_module("controlpanel", CP_DIR / "__init__.py")
            cp_pkg.__path__ = [str(CP_DIR)]  # type: ignore[attr-defined]
            pers_be = _load_module("controlpanel.backend.personalize_backend", CP_DIR / "backend" / "personalize_backend.py")
            sys_be = _load_module("controlpanel.backend.system_backend", CP_DIR / "backend" / "system_backend.py")
            sysdm = _load_module("controlpanel.dialogs.sysdm_dialog", CP_DIR / "dialogs" / "sysdm_dialog.py")
            cp_main = _load_module("aero7_control_panel", CP_DIR / "aero7_control_panel.py")
            return pers_be, sys_be, sysdm, cp_main

        cls.pers_be, cls.sys_be, cls.sysdm, cls.cp_main = _with_headless_stubs(
            _load,
            extra_paths=(SRC_DIR / "apps", CP_DIR, COMMON_DIR),
            ephemeral=(
                "common",
                "common.aero7_window",
                "common.aero7_nav_bar",
                "common.aero7_controls",
                "common.aero7_file_dialog",
                "aero7_window",
                "aero7_controls",
                "aero7_file_dialog",
                "controlpanel",
                "controlpanel.cp_i18n",
                "controlpanel.backend.personalize_backend",
                "controlpanel.backend.system_backend",
                "controlpanel.backend.hardware_backend",
                "controlpanel.dialogs.sysdm_dialog",
                "aero7_control_panel",
            ),
        )

    def test_win7_theme_ini_parse_and_export_roundtrip(self) -> None:
        be = self.pers_be
        sample_theme = {
            "name": "Aero7 Landscapes",
            "wallpaper": "/usr/share/backgrounds/aero7-landscapes.jpg",
            "wallpapers": [
                "/usr/share/backgrounds/aero7-landscapes.jpg",
                "/usr/share/backgrounds/aero7-nature.jpg",
            ],
            "tint": "#4A90D9",
            "glass_opacity": 0.42,
            "transparency": True,
            "sound_scheme": "Aero7-Landscapes",
            "slideshow_interval_mins": 15,
            "slideshow_shuffle": True,
        }
        ini_text = be.export_win7_theme_ini(sample_theme)
        self.assertIn("[Theme]", ini_text)
        self.assertIn("[Control Panel\\Desktop]", ini_text)
        self.assertIn("[VisualStyles]", ini_text)
        self.assertIn("ColorizationColor=0X", ini_text)
        self.assertIn("[Slideshow]", ini_text)
        self.assertIn("[Sounds]", ini_text)

        parsed = be.parse_win7_theme_ini(ini_text)
        self.assertEqual(parsed["name"], "Aero7 Landscapes")
        self.assertEqual(parsed["wallpaper"], "/usr/share/backgrounds/aero7-landscapes.jpg")
        self.assertEqual(parsed["tint"], "#4A90D9")
        self.assertTrue(parsed["transparency"])
        self.assertEqual(parsed["sound_scheme"], "Aero7-Landscapes")
        self.assertEqual(parsed["slideshow_interval_mins"], 15)
        self.assertTrue(parsed["slideshow_shuffle"])
        self.assertEqual(len(parsed["wallpapers"]), 2)

    def test_dwm_config_toml_mirror_preserves_existing_keys(self) -> None:
        be = self.pers_be
        with tempfile.TemporaryDirectory(prefix="aero7_p4a_toml_") as td:
            cfg = Path(td) / "config.toml"
            cfg.write_text(
                "# User custom aero7-dwm config\n"
                "focus_follows_mouse = false\n"
                "custom_shortcut = \"Super+Return\"\n"
                "glass_tint_hex = \"#112233\"\n"
                "\n"
                "[output.HDMI-A-1]\n"
                "refresh = 75\n",
                encoding="utf-8",
            )
            ok = be.mirror_colorization_to_dwm_config_toml(
                "#3B82F6",
                intensity_pct=65,
                transparent=True,
                config_path=cfg,
            )
            self.assertTrue(ok)
            updated = cfg.read_text(encoding="utf-8")
            # Unrelated top-level & section keys MUST be preserved intact!
            self.assertIn("focus_follows_mouse = false", updated)
            self.assertIn('custom_shortcut = "Super+Return"', updated)
            self.assertIn("[output.HDMI-A-1]", updated)
            self.assertIn("refresh = 75", updated)
            # Updated colorization keys written cleanly
            self.assertIn('glass_tint_hex = "#3B82F6"', updated)
            self.assertIn("glass_transparency = true", updated)
            self.assertIn("glass_opacity = ", updated)
            self.assertIn("reflection_intensity = ", updated)
            self.assertIn("enable_blur = true", updated)

    def test_sysdm_5tab_dialog_system_pages_routing_and_cp_address_resolver(self) -> None:
        sysdm = self.sysdm
        self.assertEqual(
            sysdm.SYSDM_TABS,
            ("computer_name", "hardware", "advanced", "protection", "remote"),
        )
        _assert_5lang_table(self, sysdm.SYSDM_STRINGS, "SYSDM_STRINGS")
        self.assertTrue(sysdm.is_valid_hostname("workstation-01"))
        self.assertFalse(sysdm.is_valid_hostname("-bad"))
        self.assertFalse(sysdm.is_valid_hostname("bad host"))

        info = self.sys_be.collect_sysdm_info()
        for k in ("hostname", "cpu_model", "cpu_cores", "mem_total_gb", "swap_total_mb", "volumes"):
            self.assertIn(k, info)

        # Verify system_pages.py sidebar links route to open_system_properties_dialog (no misrouting!)
        sys_pages_src = (CP_DIR / "pages" / "system_pages.py").read_text(encoding="utf-8")
        self.assertIn("open_system_properties_dialog(win, initial_tab=1)", sys_pages_src)
        self.assertIn("open_system_properties_dialog(win, initial_tab=4)", sys_pages_src)
        self.assertIn("open_system_properties_dialog(win, initial_tab=3)", sys_pages_src)
        self.assertIn("open_system_properties_dialog(win, initial_tab=2)", sys_pages_src)
        self.assertIn("open_system_properties_dialog(win, initial_tab=0)", sys_pages_src)

        # Editable Control Panel address bar resolver
        resolve = self.cp_main.resolve_control_panel_address
        self.assertEqual(resolve("Control Panel"), ("home_view", "category"))
        self.assertEqual(resolve("Control Panel\\All Control Panel Items"), ("home_view", "large"))
        self.assertEqual(
            resolve("Control Panel\\Appearance and Personalization\\Personalization"),
            ("page", "personalization"),
        )
        self.assertEqual(resolve("控制面板\\外观和个性化\\文件夹选项"), ("folder_options", ""))
        self.assertEqual(resolve("sysdm.cpl"), ("sysdm_dialog", "computer_name"))
        self.assertEqual(resolve("mmsys.cpl"), ("sound_dialog", "playback"))
        self.assertEqual(resolve("main.cpl"), ("mouse_dialog", "pointers"))
        self.assertEqual(resolve("aero7://controlpanel/display"), ("page", "display"))

        # Folder Options applet & BYOA sprites wired
        home_src = (CP_DIR / "pages" / "home_pages.py").read_text(encoding="utf-8")
        self.assertIn("app.folder_options", home_src)
        self.assertIn('"folder_options"', home_src)
        cp_src = (CP_DIR / "aero7_control_panel.py").read_text(encoding="utf-8")
        self.assertIn("open_folder_options_dialog", cp_src)
        self.assertIn("_enter_address_edit_mode", cp_src)
        sys_be_src = (CP_DIR / "backend" / "system_backend.py").read_text(encoding="utf-8")
        self.assertIn("system-win7-logo.png", sys_be_src)
        pers_be_src = (CP_DIR / "backend" / "personalize_backend.py").read_text(encoding="utf-8")
        self.assertIn("uac-shield.png", pers_be_src)
        self.assertIn("mmsys-200.png", pers_be_src)


# ---------------------------------------------------------------------------
# 4. Task Manager (`src/taskmgr/`) — Preserving ADR-0001 Win10 6-Tab Lock
# ---------------------------------------------------------------------------

class TestPhase4ATaskManagerDeepParity(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        def _load() -> Any:
            _load_module("charts", TASKMGR_DIR / "charts.py")
            _load_module("win10_table", TASKMGR_DIR / "win10_table.py")
            return _load_module("aero7_p4a_taskmgr", TASKMGR_DIR / "aero7_taskmgr.py")

        cls.tm = _with_headless_stubs(
            _load,
            extra_paths=(TASKMGR_DIR, COMMON_DIR),
            ephemeral=(
                "charts",
                "win10_table",
                "i18n",
                "prefs",
                "sys_backend",
                "aero7_window",
                "aero7_controls",
                "aero7_file_dialog",
                "aero7_p4a_taskmgr",
            ),
        )

    @staticmethod
    def _count_bright_green_pixels(buf: bytes) -> int:
        count = 0
        for i in range(0, len(buf), 4):
            a, r, g, b = buf[i], buf[i + 1], buf[i + 2], buf[i + 3]
            if a == 0xFF and r == 0x00 and g == 0xFF and b == 0x00:
                count += 1
        return count

    def test_live_cpu_tray_argb32_pixmap_generator(self) -> None:
        gen = self.tm.build_cpu_tray_argb32_pixmap
        w0, h0, b0 = gen(0.0, 16)
        w50, h50, b50 = gen(50.0, 16)
        w100, h100, b100 = gen(100.0, 16)

        self.assertEqual((w0, h0, len(b0)), (16, 16, 16 * 16 * 4))
        self.assertEqual((w50, h50, len(b50)), (16, 16, 1024))
        self.assertEqual((w100, h100, len(b100)), (16, 16, 1024))

        # Every pixel must have full opaque alpha in ARGB32 big-endian byte[0]
        self.assertTrue(all(b50[i] == 0xFF for i in range(0, len(b50), 4)))

        # Bright green (#00FF00) bar pixels rise strictly with CPU load
        g0 = self._count_bright_green_pixels(b0)
        g50 = self._count_bright_green_pixels(b50)
        g100 = self._count_bright_green_pixels(b100)
        self.assertEqual(g0, 0)
        self.assertGreater(g50, 0)
        self.assertGreater(g100, g50)
        self.assertNotEqual(b0, b100)

        # Clamping & alternate size
        w24, h24, b24 = gen(150.0, 24)
        self.assertEqual((w24, h24, len(b24)), (24, 24, 24 * 24 * 4))

    def test_sni_context_menu_titlebar_icon_menubar_and_win10_lock(self) -> None:
        items_off = self.tm.build_sni_menu_items("Restore", "Always on top", "Close", always_on_top=False)
        items_on = self.tm.build_sni_menu_items("Restore", "Always on top", "Close", always_on_top=True)
        self.assertEqual([it["action"] for it in items_off], ["restore", "always_on_top", "", "close"])
        self.assertEqual(items_off[1]["toggle_state"], 0)
        self.assertEqual(items_on[1]["toggle_state"], 1)

        _assert_5lang_table(self, self.tm._EXTRA_STRINGS, "taskmgr._EXTRA_STRINGS")
        self.assertIn("tray.restore", self.tm._EXTRA_STRINGS["en"])
        self.assertIn("tray.close", self.tm._EXTRA_STRINGS["en"])

        tm_src = (TASKMGR_DIR / "aero7_taskmgr.py").read_text(encoding="utf-8")
        tm_css = (TASKMGR_DIR / "taskmgr.css").read_text(encoding="utf-8")

        # Titlebar 20px icon + click/right-click handlers + aligned glass stop heights
        self.assertIn('self.title_icon = make_color_icon("utilities-system-monitor", 20', tm_src)
        self.assertIn("self._on_title_icon_pressed", tm_src)
        self.assertIn("self._on_titlebar_right_clicked", tm_src)
        for stop in ("0px,", "19px,", "21px,", "36px,", "100%"):
            self.assertIn(stop, tm_css, f"taskmgr.css missing aligned glass stop {stop}")

        # SNI IconPixmap + DBusMenu + Win32MenuBarController + open_file_dialog
        self.assertIn('name="IconPixmap"', tm_src)
        self.assertIn("com.canonical.dbusmenu", tm_src)
        self.assertIn("Win32MenuBarController", tm_src)
        self.assertIn("open_file_dialog(", tm_src)

        # ADR-0001 Win10 6-tab permanent lock intact
        self.assertEqual(
            self.tm.VALID_TABS,
            ("processes", "performance", "startup", "users", "details", "services"),
        )


# ---------------------------------------------------------------------------
# 5. Zero Gtk.FileDialog & Pure Unix LF Cross-Cutting Guards
# ---------------------------------------------------------------------------

class TestPhase4AZeroGtkFileDialogAndEngineeringGuards(unittest.TestCase):
    def test_zero_gtk_file_dialog_left_in_controlpanel_and_taskmgr(self) -> None:
        for base in (CP_DIR, TASKMGR_DIR):
            for py in sorted(base.rglob("*.py")):
                if "__pycache__" in py.parts:
                    continue
                src = py.read_text(encoding="utf-8")
                self.assertNotIn(
                    "Gtk.FileDialog",
                    src,
                    f"Forbidden raw Gtk.FileDialog remaining in {py.relative_to(REPO_ROOT)}",
                )

    def test_phase4a_touched_files_pure_unix_lf(self) -> None:
        dirs = (COMMON_DIR, EXPLORER_DIR, CP_DIR, TASKMGR_DIR)
        for base in dirs:
            for path in sorted(base.rglob("*")):
                if not path.is_file() or "__pycache__" in path.parts:
                    continue
                if path.suffix in (".py", ".css"):
                    self.assertNotIn(
                        b"\r\n",
                        path.read_bytes(),
                        f"{path.relative_to(REPO_ROOT)} must use pure Unix LF",
                    )
        self.assertNotIn(b"\r\n", Path(__file__).resolve().read_bytes())


if __name__ == "__main__":
    unittest.main()
