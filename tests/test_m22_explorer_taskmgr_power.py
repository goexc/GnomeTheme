#!/usr/bin/env python3
"""
M22 Regression & Contract Suite — File Explorer Deep Parity (APP-02 / Track M22-A)
& Task Manager Win10-Lock Power Features (APP-03 / Track M22-B).

Pure Python standard library `unittest` (zero GTK display service, zero third-party
pip packages; runs identically on Windows dev hosts and AlmaLinux 10).

Covers:
  1. Explorer Preferences Persistence (`ExplorerPrefs`, atomic JSON roundtrip,
     clamping, XDG_CONFIG_HOME, corruption fallback).
  2. Explorer `FileUndoStack` (rename, new folder, move, trash undo/redo,
     non-empty directory protection, collision safety, redo clear on new push).
  3. Explorer Win7 Search Filter Parser (`ext:`, `kind:`, `size:` presets &
     numeric operators, quoted phrases) and cancellable `scan_directory_recursive`.
  4. Shared `src/apps/common/open_with_dialog.py` (5-language parity, zero inline
     CSS, `Aero7DialogWindow` + `BaseI18n`, `Gio.AppInfo` partitioning & launch).
  5. Multi-item Properties Aggregator (`aggregate_entries_summary` direct &
     recursive counts/bytes, locations, types, cancellation, 5-lang parity).
  6. Explorer M22-A power contracts (inline F2 rename stem selection, Ctrl+Wheel
     view stepping, drive context menu, `Open with` / `Send to` / `Create shortcut`,
     Details & Content marquee, Undo/Redo menu wiring, shortcuts, LF & zero CSS).
  7. Task Manager M22-B smooth cross-track contracts (`windowBridgeDbus.js`,
     `Select columns`, Memory/Disk/Network Values vs Percents, `Hide when minimized`
     and Wayland `Always on top` D-Bus bridge, ADR-0001 6-tab lock).
"""

from __future__ import annotations

import ast
import importlib.util
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import threading
import types
import unittest
from pathlib import Path
from typing import Any
from unittest import mock

REPO_ROOT = Path(__file__).resolve().parents[1]
SRC_DIR = REPO_ROOT / "src"
EXPLORER_DIR = SRC_DIR / "explorer"
COMMON_DIR = SRC_DIR / "apps" / "common"
TASKMGR_DIR = SRC_DIR / "taskmgr"
EXT_DIR = SRC_DIR / "extension"
EXT_MODS = EXT_DIR / "modules"

OPEN_WITH_PY = COMMON_DIR / "open_with_dialog.py"
EXPLORER_PY = EXPLORER_DIR / "aero7_explorer.py"
EXPLORER_MENUS_PY = EXPLORER_DIR / "explorer_menus.py"
EXPLORER_VIEWS_PY = EXPLORER_DIR / "explorer_views.py"
PROPERTIES_PY = EXPLORER_DIR / "properties_dialog.py"

TASKMGR_PY = TASKMGR_DIR / "aero7_taskmgr.py"
TASKMGR_PREFS_PY = TASKMGR_DIR / "prefs.py"
TASKMGR_TABLE_PY = TASKMGR_DIR / "win10_table.py"
TASKMGR_I18N_PY = TASKMGR_DIR / "i18n.py"
WINDOW_BRIDGE_JS = EXT_MODS / "windowBridgeDbus.js"
EXTENSION_JS = EXT_DIR / "extension.js"

LANGS = ("en", "zh-CN", "zh-TW", "ja", "ko")
PLACEHOLDER_RE = re.compile(r"\{([a-zA-Z_][a-zA-Z0-9_]*)\}")


def _load_module(name: str, path: Path) -> Any:
    spec = importlib.util.spec_from_file_location(name, path)
    assert spec and spec.loader
    mod = importlib.util.module_from_spec(spec)
    sys.modules[name] = mod
    spec.loader.exec_module(mod)
    return mod


def _make_minimal_gi_stubs() -> dict[str, types.ModuleType]:
    """Minimal headless PyGObject (`gi.repository`) stubs for importing GTK4 modules."""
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
    ):
        setattr(gtk_mod, enum_name, _StubEnum())
    gtk_mod.STYLE_PROVIDER_PRIORITY_USER = 800  # type: ignore[attr-defined]

    gdk_mod = types.ModuleType("Gdk")
    gdk_mod.Display = _StubObj  # type: ignore[attr-defined]
    gdk_mod.Texture = _StubObj  # type: ignore[attr-defined]
    gdk_mod.ContentProvider = _StubObj  # type: ignore[attr-defined]
    gdk_mod.Clipboard = _StubObj  # type: ignore[attr-defined]
    gdk_mod.ModifierType = _StubEnum()  # type: ignore[attr-defined]
    gdk_mod.DragAction = _StubEnum()  # type: ignore[attr-defined]
    for k in (
        "Escape", "Return", "KP_Enter", "BackSpace", "Delete", "Menu",
        "Left", "Right", "Up", "Down", "Alt_L", "Alt_R",
        "F2", "F3", "F4", "F5", "F6", "F10", "F11",
        "a", "A", "c", "C", "d", "D", "e", "E", "f", "F", "h", "H",
        "l", "L", "n", "N", "p", "P", "r", "R", "v", "V", "w", "W",
        "x", "X", "y", "Y", "z", "Z",
    ):
        setattr(gdk_mod, f"KEY_{k}", abs(hash(k)) % 65535 + 1)

    gio_mod = types.ModuleType("Gio")
    gio_mod.File = _StubObj  # type: ignore[attr-defined]
    gio_mod.FileMonitor = _StubObj  # type: ignore[attr-defined]
    gio_mod.Settings = _StubObj  # type: ignore[attr-defined]
    gio_mod.SettingsSchemaSource = _StubObj  # type: ignore[attr-defined]
    gio_mod.ApplicationFlags = _StubEnum()  # type: ignore[attr-defined]
    gio_mod.ApplicationCommandLine = _StubObj  # type: ignore[attr-defined]
    gio_mod.AsyncResult = _StubObj  # type: ignore[attr-defined]
    gio_mod.FileMonitorFlags = _StubEnum()  # type: ignore[attr-defined]
    gio_mod.FileQueryInfoFlags = _StubEnum()  # type: ignore[attr-defined]
    gio_mod.FileCopyFlags = _StubEnum()  # type: ignore[attr-defined]
    gio_mod.MountUnmountFlags = _StubEnum()  # type: ignore[attr-defined]
    gio_mod.FileType = _StubEnum()  # type: ignore[attr-defined]
    gio_mod.AppInfo = _StubObj  # type: ignore[attr-defined]
    gio_mod.VolumeMonitor = _StubObj  # type: ignore[attr-defined]

    glib_mod = types.ModuleType("GLib")
    glib_mod.PRIORITY_DEFAULT = 0  # type: ignore[attr-defined]
    glib_mod.SOURCE_REMOVE = False  # type: ignore[attr-defined]
    glib_mod.Bytes = _StubObj  # type: ignore[attr-defined]
    glib_mod.UserDirectory = _StubEnum()  # type: ignore[attr-defined]
    glib_mod.get_user_special_dir = lambda *_a: None  # type: ignore[attr-defined]
    glib_mod.idle_add = lambda *_a, **_kw: 1  # type: ignore[attr-defined]
    glib_mod.timeout_add = lambda *_a, **_kw: 1  # type: ignore[attr-defined]
    glib_mod.source_remove = lambda *_a: True  # type: ignore[attr-defined]

    pango_mod = types.ModuleType("Pango")
    pango_mod.EllipsizeMode = _StubEnum()  # type: ignore[attr-defined]
    pango_mod.WrapMode = _StubEnum()  # type: ignore[attr-defined]

    pangocairo_mod = types.ModuleType("PangoCairo")
    pangocairo_mod.create_layout = lambda *_a: _StubObj()  # type: ignore[attr-defined]
    pangocairo_mod.show_layout = lambda *_a: None  # type: ignore[attr-defined]

    gobject_mod = types.ModuleType("GObject")
    gobject_mod.Object = _StubObj  # type: ignore[attr-defined]
    gobject_mod.SignalFlags = _StubEnum()  # type: ignore[attr-defined]

    pixbuf_mod = types.ModuleType("GdkPixbuf")
    pixbuf_mod.Pixbuf = _StubObj  # type: ignore[attr-defined]

    gtk_mod.__getattr__ = lambda name: type(name, (_StubObj,), {})  # type: ignore[attr-defined]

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
    cairo_mod.__getattr__ = lambda name: _StubObj  # type: ignore[attr-defined]

    return {
        "gi": gi_mod,
        "gi.repository": gi_repo,
        "cairo": cairo_mod,
    }


def _import_explorer_headless() -> tuple[Any, Any, Any]:
    """Import `aero7_explorer`, `explorer_views`, and `explorer_menus` headlessly."""
    stubs = _make_minimal_gi_stubs()
    ephemeral = (
        "aero7_window",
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
    )
    saved = {k: sys.modules.get(k) for k in (*stubs.keys(), *ephemeral)}
    orig_path = list(sys.path)
    try:
        for p in (str(COMMON_DIR), str(EXPLORER_DIR)):
            if p not in sys.path:
                sys.path.insert(0, p)
        sys.modules.update(stubs)
        for k in ephemeral:
            sys.modules.pop(k, None)
        exp_mod = _load_module("aero7_explorer", EXPLORER_PY)
        views_mod = sys.modules["explorer_views"]
        menus_mod = sys.modules["explorer_menus"]
        return exp_mod, views_mod, menus_mod
    finally:
        sys.path[:] = orig_path
        for k, prev in saved.items():
            if prev is None:
                sys.modules.pop(k, None)
            else:
                sys.modules[k] = prev


class _StubI18n:
    def __init__(self, lang: str = "en", overrides: dict[str, str] | None = None) -> None:
        self.lang = lang
        self._overrides = dict(overrides or {})

    def t(self, key: str, **kwargs: Any) -> str:
        raw = self._overrides.get(key, key)
        if kwargs:
            try:
                return raw.format(**kwargs)
            except Exception:
                return raw
        return raw


def _extract_placeholders(text: str) -> set[str]:
    return set(PLACEHOLDER_RE.findall(text))


def _assert_5lang_table(tc: unittest.TestCase, tbl: dict[str, dict[str, str]], label: str) -> None:
    tc.assertIn("en", tbl, f"{label} missing 'en'")
    en_keys = set(tbl["en"].keys())
    for lg in LANGS:
        tc.assertIn(lg, tbl, f"{label} missing language {lg}")
        tc.assertEqual(set(tbl[lg].keys()), en_keys, f"{label}: {lg} key mismatch")
        for key, en_val in tbl["en"].items():
            tc.assertTrue(tbl[lg][key].strip(), f"{label}: empty value for {lg}.{key}")
            tc.assertEqual(
                _extract_placeholders(tbl[lg][key]),
                _extract_placeholders(en_val),
                f"{label}: placeholder mismatch for {lg}.{key}",
            )


# ---------------------------------------------------------------------------
# 1. Explorer Preferences Persistence Roundtrip Tests
# ---------------------------------------------------------------------------

class TestExplorerPrefsPersistence(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.exp, cls.views, cls.menus = _import_explorer_headless()

    def test_prefs_roundtrip_all_required_fields_and_atomic_lf(self) -> None:
        with tempfile.TemporaryDirectory(prefix="aero7_m22_prefs_") as td:
            prefs_file = Path(td) / "aero7-explorer" / "prefs.json"
            original = self.exp.ExplorerPrefs(
                view_mode="details",
                show_hidden=True,
                hide_extensions=True,
                show_nav_pane=False,
                show_preview_pane=True,
                show_details_pane=False,
                show_status_bar=True,
                show_menu_bar=True,
                window_width=1440,
                window_height=900,
                details_column_widths={"name": 310, "mtime": 164, "type": 140, "size": 96, "perms": 88},
                sort_col="size",
                sort_asc=False,
                visible_cols=["name", "size", "perms"],
                group_by="type",
            )
            self.assertTrue(self.exp.save_explorer_prefs(original, prefs_file))
            self.assertTrue(prefs_file.is_file())
            # Pure LF and no leftover .tmp files in parent dir
            raw_bytes = prefs_file.read_bytes()
            self.assertNotIn(b"\r\n", raw_bytes)
            self.assertEqual([p.name for p in prefs_file.parent.iterdir()], ["prefs.json"])

            loaded = self.exp.load_explorer_prefs(prefs_file)
            self.assertEqual(loaded.view_mode, "details")
            self.assertTrue(loaded.show_hidden)
            self.assertTrue(loaded.hide_extensions)
            self.assertFalse(loaded.show_nav_pane)
            self.assertTrue(loaded.show_preview_pane)
            self.assertFalse(loaded.show_details_pane)
            self.assertTrue(loaded.show_status_bar)
            self.assertTrue(loaded.show_menu_bar)
            self.assertEqual(loaded.window_width, 1440)
            self.assertEqual(loaded.window_height, 900)
            self.assertEqual(loaded.details_column_widths["name"], 310)
            self.assertEqual(loaded.details_column_widths["mtime"], 164)
            self.assertEqual(loaded.details_column_widths["size"], 96)
            self.assertEqual(loaded.sort_col, "size")
            self.assertFalse(loaded.sort_asc)
            self.assertEqual(loaded.visible_cols, ["name", "size", "perms"])
            self.assertEqual(loaded.group_by, "type")

    def test_prefs_clamping_corrupt_json_and_xdg_config_home(self) -> None:
        with tempfile.TemporaryDirectory(prefix="aero7_m22_prefs_edge_") as td:
            root = Path(td)
            with mock.patch.dict(os.environ, {"XDG_CONFIG_HOME": str(root)}):
                self.assertEqual(
                    self.exp.default_explorer_prefs_path(),
                    root / "aero7-explorer" / "prefs.json",
                )

            bad_file = root / "corrupt.json"
            bad_file.write_text("{not valid json", encoding="utf-8")
            fallback = self.exp.load_explorer_prefs(bad_file)
            self.assertEqual(fallback.view_mode, "large")
            self.assertEqual(fallback.sort_col, "name")
            self.assertTrue(fallback.sort_asc)

            wild = self.exp.ExplorerPrefs.from_dict(
                {
                    "view_mode": "invalid_mode",
                    "sort_col": "unknown_col",
                    "window_width": 100,
                    "window_height": 99999,
                    "details_column_widths": {"name": 5, "size": 9999},
                    "visible_cols": ["size"],
                }
            )
            self.assertEqual(wild.view_mode, "large")
            self.assertEqual(wild.sort_col, "name")
            self.assertEqual(wild.window_width, 780)
            self.assertEqual(wild.window_height, 2560)
            self.assertEqual(wild.details_column_widths["name"], 64)
            self.assertEqual(wild.details_column_widths["size"], 620)
            self.assertEqual(wild.visible_cols[0], "name")


# ---------------------------------------------------------------------------
# 2. FileUndoStack Undo / Redo Behavior Tests
# ---------------------------------------------------------------------------

class TestExplorerFileUndoStack(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.exp, _, _ = _import_explorer_headless()

    def test_rename_and_new_folder_undo_redo_lifecycle(self) -> None:
        with tempfile.TemporaryDirectory(prefix="aero7_m22_undo_") as td:
            root = Path(td)
            stack = self.exp.FileUndoStack()
            self.assertFalse(stack.can_undo)
            self.assertFalse(stack.can_redo)

            # 1. New folder -> Undo removes it -> Redo recreates it
            nf = root / "New folder"
            nf.mkdir()
            stack.record_new_folder(nf)
            self.assertTrue(stack.can_undo)
            self.assertEqual(stack.peek_undo().kind, "new_folder")

            # 2. Rename folder -> Undo renames back -> Redo renames forward
            renamed = root / "Projects"
            os.rename(nf, renamed)
            stack.record_rename(nf, renamed)
            self.assertEqual(stack.peek_undo().kind, "rename")

            ok, err = stack.undo()
            self.assertTrue(ok, err)
            self.assertTrue(nf.is_dir())
            self.assertFalse(renamed.exists())
            self.assertTrue(stack.can_redo)
            self.assertEqual(stack.peek_redo().kind, "rename")

            # Second undo removes empty New folder
            ok, err = stack.undo()
            self.assertTrue(ok, err)
            self.assertFalse(nf.exists())
            self.assertFalse(stack.can_undo)

            # Redo recreates New folder, then renames back to Projects
            ok, err = stack.redo()
            self.assertTrue(ok, err)
            self.assertTrue(nf.is_dir())

            ok, err = stack.redo()
            self.assertTrue(ok, err)
            self.assertTrue(renamed.is_dir())
            self.assertFalse(nf.exists())
            self.assertFalse(stack.can_redo)

    def test_move_trash_nonempty_guard_and_redo_reset(self) -> None:
        with tempfile.TemporaryDirectory(prefix="aero7_m22_undo2_") as td:
            root = Path(td)
            src_dir = root / "src"
            dst_dir = root / "dst"
            trash_bin = root / "fake_trash"
            src_dir.mkdir()
            dst_dir.mkdir()
            trash_bin.mkdir()

            def _fake_trash(p: Path) -> bool:
                if not p.exists():
                    return False
                shutil.move(str(p), str(trash_bin / p.name))
                return True

            def _fake_restore(orig_s: str) -> bool:
                orig = Path(orig_s)
                cand = trash_bin / orig.name
                if not cand.exists():
                    return False
                shutil.move(str(cand), str(orig))
                return True

            stack = self.exp.FileUndoStack(trash_fn=_fake_trash, restore_trash_fn=_fake_restore)

            # Move file
            f_src = src_dir / "note.txt"
            f_src.write_text("hello", encoding="utf-8")
            f_dst = dst_dir / "note.txt"
            shutil.move(str(f_src), str(f_dst))
            stack.record_move([(f_src, f_dst)])

            ok, err = stack.undo()
            self.assertTrue(ok, err)
            self.assertTrue(f_src.is_file())
            self.assertFalse(f_dst.exists())

            ok, err = stack.redo()
            self.assertTrue(ok, err)
            self.assertTrue(f_dst.is_file())
            self.assertFalse(f_src.exists())

            # Trash + Undo (restore) + Redo (re-trash)
            self.assertTrue(_fake_trash(f_dst))
            stack.record_trash([f_dst])
            ok, err = stack.undo()
            self.assertTrue(ok, err)
            self.assertTrue(f_dst.is_file())

            # Pushing a fresh op must clear redo history
            self.assertTrue(stack.can_redo)
            other = root / "a.txt"
            other.write_text("x", encoding="utf-8")
            other2 = root / "b.txt"
            os.rename(other, other2)
            stack.record_rename(other, other2)
            self.assertFalse(stack.can_redo)

            # Non-empty folder undo refuses silent deletion when no trash_fn is set
            bare_stack = self.exp.FileUndoStack()
            nonempty = root / "nonempty"
            nonempty.mkdir()
            (nonempty / "keep.txt").write_text("precious", encoding="utf-8")
            bare_stack.record_new_folder(nonempty)
            ok, err = bare_stack.undo()
            self.assertFalse(ok)
            self.assertIn("not empty", err.lower())
            self.assertTrue((nonempty / "keep.txt").is_file())


# ---------------------------------------------------------------------------
# 3. Win7 Search Filter Parser (ext:/kind:/size:) & Recursive Scanner Tests
# ---------------------------------------------------------------------------

class TestExplorerWin7SearchAndScanner(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.exp, _, _ = _import_explorer_headless()

    @staticmethod
    def _entry(
        name: str,
        *,
        is_dir: bool = False,
        size: int = 0,
        type_key: str = "type.file",
        content_type: str = "",
    ) -> Any:
        return types.SimpleNamespace(
            name=name,
            display_name=name,
            is_dir=is_dir,
            size=size,
            type_key=type_key,
            content_type=content_type,
        )

    def test_parse_and_match_ext_kind_size_and_quoted_terms(self) -> None:
        q1 = self.exp.parse_search_query('"annual report" ext:.PDF,docx kind:documents size:>=50kb')
        self.assertEqual(q1.text_terms, ("annual report",))
        self.assertEqual(q1.extensions, frozenset({"pdf", "docx"}))
        self.assertEqual(q1.kinds, frozenset({"document"}))
        self.assertEqual(len(q1.size_filters), 1)
        self.assertTrue(q1.has_filters)

        hit = self._entry("2026 Annual Report.pdf", size=64 * 1024, type_key="type.document")
        too_small = self._entry("2026 Annual Report.pdf", size=1024, type_key="type.document")
        wrong_ext = self._entry("2026 Annual Report.txt", size=64 * 1024, type_key="type.document")
        self.assertTrue(self.exp.matches_search_query(hit, q1))
        self.assertFalse(self.exp.matches_search_query(too_small, q1))
        self.assertFalse(self.exp.matches_search_query(wrong_ext, q1))

        # Size presets + ranges
        q_empty = self.exp.parse_search_query("size:empty")
        self.assertTrue(self.exp.matches_search_query(self._entry("zero.txt", size=0), q_empty))
        self.assertFalse(self.exp.matches_search_query(self._entry("one.txt", size=1), q_empty))
        # Folders excluded by default on size: filter
        self.assertFalse(self.exp.matches_search_query(self._entry("sub", is_dir=True, size=0, type_key="type.folder"), q_empty))

        q_range = self.exp.parse_search_query("size:1kb..10kb kind:picture ext:*.png")
        img_ok = self._entry("wall.png", size=4096, type_key="type.image")
        img_big = self._entry("wall.png", size=20000, type_key="type.image")
        img_jpg = self._entry("wall.jpg", size=4096, type_key="type.image")
        self.assertTrue(self.exp.matches_search_query(img_ok, q_range))
        self.assertFalse(self.exp.matches_search_query(img_big, q_range))
        self.assertFalse(self.exp.matches_search_query(img_jpg, q_range))

        q_large = self.exp.parse_search_query("size:large kind:video")
        self.assertTrue(self.exp.matches_search_query(self._entry("clip.mp4", size=5 * 1024 * 1024, type_key="type.video"), q_large))
        self.assertFalse(self.exp.matches_search_query(self._entry("clip.mp4", size=500 * 1024, type_key="type.video"), q_large))

    def test_recursive_scanner_subfolders_hidden_cap_and_cancel(self) -> None:
        with tempfile.TemporaryDirectory(prefix="aero7_m22_scan_") as td:
            root = Path(td)
            (root / "top.png").write_bytes(b"a" * 2048)
            sub = root / "nested" / "deep"
            sub.mkdir(parents=True)
            (sub / "deep_photo.png").write_bytes(b"b" * 4096)
            (sub / "notes.txt").write_bytes(b"hello")
            hid = root / ".hidden_dir"
            hid.mkdir()
            (hid / "secret.png").write_bytes(b"c" * 3000)

            q = self.exp.parse_search_query("ext:png size:>1kb")
            batches: list[tuple[int, bool]] = []
            res = self.exp.scan_directory_recursive(
                root,
                q,
                show_hidden=False,
                xdg={"home": root},
                on_batch=lambda items, _vis, done: batches.append((len(items), done)),
            )
            names = sorted(e.name for e in res)
            self.assertEqual(names, ["deep_photo.png", "top.png"])
            self.assertTrue(any(done for _cnt, done in batches))

            # show_hidden=True includes hidden subfolder match
            res_hid = self.exp.scan_directory_recursive(root, q, show_hidden=True, xdg={"home": root})
            self.assertEqual(sorted(e.name for e in res_hid), ["deep_photo.png", "secret.png", "top.png"])

            # max_results cap
            res_cap = self.exp.scan_directory_recursive(root, q, show_hidden=True, xdg={"home": root}, max_results=1)
            self.assertEqual(len(res_cap), 1)

            # Cooperative cancel
            cancel = threading.Event()
            cancel.set()
            res_cancel = self.exp.scan_directory_recursive(root, q, show_hidden=True, xdg={"home": root}, cancel_event=cancel)
            self.assertEqual(res_cancel, [])


# ---------------------------------------------------------------------------
# 4. Shared Open With Dialog Tests (5-Lang Parity, Zero Inline CSS, Gio Mock)
# ---------------------------------------------------------------------------

class TestOpenWithDialog(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.mod = _load_module("aero7_m22_open_with", OPEN_WITH_PY)
        cls.src = OPEN_WITH_PY.read_text(encoding="utf-8")

    def test_open_with_5lang_parity_zero_inline_css_and_exports(self) -> None:
        self.assertNotIn(b"\r\n", OPEN_WITH_PY.read_bytes(), "open_with_dialog.py must use pure LF")
        _assert_5lang_table(self, self.mod.OPEN_WITH_STRINGS, "open_with_dialog.OPEN_WITH_STRINGS")

        # Zero inline CSS
        for forbidden in ("CssProvider", "load_from_data", "load_from_string", "STYLE_PROVIDER_PRIORITY_USER"):
            self.assertNotIn(forbidden, self.src, f"open_with_dialog.py must have zero inline CSS ({forbidden})")

        # Exports & AST contracts
        self.assertTrue(hasattr(self.mod, "Aero7OpenWithDialog"))
        self.assertTrue(callable(getattr(self.mod, "show_open_with_dialog", None)))
        tree = ast.parse(self.src)
        cls_node = next((n for n in tree.body if isinstance(n, ast.ClassDef) and n.name == "Aero7OpenWithDialog"), None)
        self.assertIsNotNone(cls_node)
        assert cls_node is not None
        bases = [b.id for b in cls_node.bases if isinstance(b, ast.Name)]
        self.assertIn("Aero7DialogWindow", bases)
        self.assertIn("BaseI18n", self.src)
        self.assertIn("get_all_for_type", self.src)
        self.assertIn("set_as_default_for_type", self.src)

        # Localization helper works for all 5 languages
        for lg in LANGS:
            loc = self.mod.resolve_open_with_i18n(_StubI18n(lg))
            self.assertEqual(loc.lang, lg)
            self.assertNotEqual(loc.t("openwith.title"), "openwith.title")

    def test_collect_apps_and_launch_with_default_mocked_gio(self) -> None:
        class _FakeApp:
            def __init__(self, aid: str, name: str, show: bool = True) -> None:
                self._id = aid
                self._name = name
                self._show = show
                self.default_for: list[str] = []
                self.launched: list[Any] = []

            def get_id(self) -> str:
                return self._id

            def get_display_name(self) -> str:
                return self._name

            def get_name(self) -> str:
                return self._name

            def should_show(self) -> bool:
                return self._show

            def set_as_default_for_type(self, mime: str) -> bool:
                self.default_for.append(mime)
                return True

            def launch(self, files: list[Any], _ctx: Any) -> bool:
                self.launched.extend(files)
                return True

        app_def = _FakeApp("notepad.desktop", "Aero7 Notepad")
        app_rec = _FakeApp("code.desktop", "Code Editor")
        app_other = _FakeApp("browser.desktop", "Web Browser")
        app_hidden = _FakeApp("helper.desktop", "Hidden Helper", show=False)

        fake_gio = types.SimpleNamespace(
            AppInfo=types.SimpleNamespace(
                get_default_for_type=lambda m, _u: app_def if m == "text/plain" else None,
                get_all_for_type=lambda m: [app_rec, app_def] if m == "text/plain" else [],
                get_all=lambda: [app_other, app_hidden, app_rec, app_def],
            ),
            File=types.SimpleNamespace(
                new_for_path=lambda p: ("path", p),
                new_for_uri=lambda u: ("uri", u),
            ),
            content_type_guess=lambda _p, _d: ("text/plain", False),
            content_type_get_mime_type=lambda ct: ct,
        )

        with mock.patch.object(self.mod, "Gio", fake_gio):
            rec, other = self.mod.collect_apps_for_mime("text/plain")
            self.assertEqual([a.get_id() for a in rec], ["notepad.desktop", "code.desktop"])
            self.assertEqual([a.get_id() for a in other], ["browser.desktop"])

            ok, err = self.mod.launch_with_app(app_rec, "/tmp/readme.txt", "text/plain", set_default=True)
            self.assertTrue(ok, err)
            self.assertEqual(app_rec.default_for, ["text/plain"])
            self.assertEqual(app_rec.launched, [("path", "/tmp/readme.txt")])


# ---------------------------------------------------------------------------
# 5. Multi-Item Properties Aggregator Tests
# ---------------------------------------------------------------------------

class TestMultiItemPropertiesAggregator(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        exp_str = str(EXPLORER_DIR)
        if exp_str not in sys.path:
            sys.path.insert(0, exp_str)
        cls.props = _load_module("aero7_m22_props", PROPERTIES_PY)

    def test_multi_item_aggregator_files_folders_recursive_and_cancel(self) -> None:
        with tempfile.TemporaryDirectory(prefix="aero7_m22_mprops_") as td:
            root = Path(td)
            f1 = root / "alpha.txt"
            f2 = root / "beta.png"
            d1 = root / "sub_a"
            d2 = d1 / "inner"
            d2.mkdir(parents=True)
            f1.write_bytes(b"1" * 120)
            f2.write_bytes(b"2" * 280)
            (d1 / "nested1.txt").write_bytes(b"3" * 500)
            (d2 / "nested2.bin").write_bytes(b"4" * 100)

            e_f1 = types.SimpleNamespace(path=str(f1), is_dir=False, size=120, type_key="type.document", uri=f1.as_uri())
            e_f2 = types.SimpleNamespace(path=str(f2), is_dir=False, size=280, type_key="type.image", uri=f2.as_uri())
            e_d1 = types.SimpleNamespace(path=str(d1), is_dir=True, size=0, type_key="type.folder", uri=d1.as_uri())

            i18n = _StubI18n("en")

            # Direct summary (non-recursive)
            direct = self.props.aggregate_entries_summary([e_f1, e_f2], i18n, recursive=False)
            self.assertEqual(direct.item_count, 2)
            self.assertEqual(direct.file_count, 2)
            self.assertEqual(direct.folder_count, 0)
            self.assertEqual(direct.total_bytes, 400)
            self.assertGreaterEqual(direct.total_size_on_disk, 400)
            self.assertFalse(direct.has_dirs)
            self.assertIn(str(root), direct.common_location)
            self.assertEqual(direct.type_summary, "Multiple Types")

            # Recursive summary across mixed files + nested folders
            prog_calls: list[tuple[int, int, int, int]] = []
            rec = self.props.aggregate_entries_summary(
                [e_f1, e_f2, e_d1],
                i18n,
                recursive=True,
                on_progress=lambda tb, db, fc, dc: prog_calls.append((tb, db, fc, dc)),
            )
            self.assertEqual(rec.item_count, 3)
            self.assertEqual(rec.file_count, 4)
            self.assertEqual(rec.folder_count, 2)
            self.assertEqual(rec.total_bytes, 1000)
            self.assertTrue(rec.has_dirs)
            self.assertTrue(len(prog_calls) >= 1)
            self.assertEqual(prog_calls[-1][0], 1000)
            self.assertEqual(prog_calls[-1][2], 4)
            self.assertEqual(prog_calls[-1][3], 2)

            # Multiple locations detection
            e_nested = types.SimpleNamespace(
                path=str(d1 / "nested1.txt"),
                is_dir=False,
                size=500,
                type_key="type.document",
                uri=(d1 / "nested1.txt").as_uri(),
            )
            multi_loc = self.props.aggregate_entries_summary([e_f1, e_nested], i18n, recursive=False)
            self.assertEqual(multi_loc.common_location, "Multiple locations")
            self.assertIn("All of type", multi_loc.type_summary)

            # Cancellation
            ev = threading.Event()
            ev.set()
            cancelled = self.props.aggregate_entries_summary([e_f1, e_d1], i18n, recursive=True, cancel_event=ev)
            self.assertEqual(cancelled.total_bytes, 0)

    def test_properties_5lang_multi_keys_and_dialog_contract(self) -> None:
        _assert_5lang_table(self, self.props._FALLBACK_STRINGS, "properties_dialog._FALLBACK_STRINGS")
        for key in (
            "props.multi_title",
            "props.multi_summary",
            "props.multi_selected_items",
            "props.multi_types",
            "props.all_of_type",
            "props.multi_locations",
            "props.all_in_location",
        ):
            self.assertIn(key, self.props._FALLBACK_STRINGS["en"])
        src = PROPERTIES_PY.read_text(encoding="utf-8")
        self.assertIn("_build_multi_general_tab", src)
        self.assertIn("_start_multi_stats_worker", src)


# ---------------------------------------------------------------------------
# 6. Explorer M22-A Power Feature Static & Helper Contracts
# ---------------------------------------------------------------------------

class TestExplorerPowerFeaturesContract(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.exp, cls.views, cls.menus = _import_explorer_headless()

    def test_inline_rename_stem_selection_and_view_mode_stepping(self) -> None:
        fn = self.views.compute_rename_stem_end
        self.assertEqual(fn("report.pdf", False), 6)
        self.assertEqual(fn("archive.tar.gz", False), 11)
        self.assertEqual(fn("README", False), 6)
        self.assertEqual(fn(".bashrc", False), 7)
        self.assertEqual(fn("my.folder.v1", True), 12)

        step = self.exp.step_view_mode
        self.assertEqual(step("large", -1), "extra_large")
        self.assertEqual(step("extra_large", -1), "extra_large")
        self.assertEqual(step("large", 1), "medium")
        self.assertEqual(step("tiles", 1), "content")
        self.assertEqual(step("content", 1), "content")

    def test_explorer_m22a_wiring_lf_zero_inline_css_and_5lang_menus(self) -> None:
        for path in (OPEN_WITH_PY, EXPLORER_PY, EXPLORER_MENUS_PY, EXPLORER_VIEWS_PY, PROPERTIES_PY):
            self.assertNotIn(b"\r\n", path.read_bytes(), f"{path.name} must use pure Unix LF")

        _assert_5lang_table(self, self.menus._M22_STRINGS, "explorer_menus._M22_STRINGS")

        exp_src = EXPLORER_PY.read_text(encoding="utf-8")
        menus_src = EXPLORER_MENUS_PY.read_text(encoding="utf-8")
        views_src = EXPLORER_VIEWS_PY.read_text(encoding="utf-8")

        # Zero permanently disabled Undo/Redo stubs in explorer_menus.py
        self.assertNotIn('pop.add_item(t("cmd.undo"), None, sensitive=False)', menus_src)
        self.assertNotIn('pop.add_item(t("cmd.redo"), None, sensitive=False)', menus_src)
        self.assertNotIn('pop.add_item(t("cmd.undo"), None, shortcut="Ctrl+Z", sensitive=False)', menus_src)
        self.assertNotIn('pop.add_item(t("cmd.redo"), None, shortcut="Ctrl+Y", sensitive=False)', menus_src)
        self.assertIn("win._undo_action", menus_src)
        self.assertIn("win._redo_action", menus_src)

        # Context menu power items & drive context menu
        for sym in (
            "populate_open_with_submenu",
            "populate_send_to_submenu",
            "show_drive_context_menu",
            "cmd.open_with",
            "cmd.send_to",
            "cmd.send_to_desktop",
            "cmd.send_to_zip",
            "cmd.create_shortcut",
            "cmd.eject",
        ):
            self.assertIn(sym, menus_src, f"explorer_menus.py missing {sym}")

        # Inline rename, drive right-click, Ctrl+Scroll, Details/Content marquee
        for sym in (
            "begin_inline_rename",
            "cancel_inline_rename",
            "on_drive_tile_right_click",
            "_on_content_ctrl_scroll",
            "_all_active_listboxes",
        ):
            self.assertIn(sym, views_src, f"explorer_views.py missing {sym}")
        self.assertNotIn('win.view_mode in ("details", "content")', views_src)

        # Green address-bar progress, async search, shortcuts in aero7_explorer.py
        for sym in (
            "_draw_addr_scan_progress",
            "_start_recursive_search",
            "show_open_with_dialog",
            "_create_shortcut_for_selected",
            "_send_selected_to_desktop_shortcut",
            "_eject_drive",
            "_show_drive_properties",
            "_cycle_focus_pane",
            "_toggle_fullscreen",
            "_open_keyboard_context_menu",
            "Gdk.KEY_F3",
            "Gdk.KEY_F4",
            "Gdk.KEY_F6",
            "Gdk.KEY_F11",
            "Gdk.KEY_F10",
            "Gdk.KEY_Menu",
            "Gdk.KEY_e",
            "Gdk.KEY_n",
            "Gdk.KEY_z",
            "Gdk.KEY_y",
        ):
            self.assertIn(sym, exp_src, f"aero7_explorer.py missing {sym}")

        # Zero inline CSS in modified Explorer Python files
        for path in (EXPLORER_PY, EXPLORER_MENUS_PY, EXPLORER_VIEWS_PY):
            txt = path.read_text(encoding="utf-8")
            self.assertNotIn("CssProvider", txt, f"Unexpected inline CssProvider in {path.name}")


# ---------------------------------------------------------------------------
# 7. Task Manager M22-B Smooth Cross-Track Contract Checks (APP-03)
# ---------------------------------------------------------------------------

class TestTaskMgrM22BContract(unittest.TestCase):
    """
    Smooth cross-track contract checks for Track M22-B (Task Manager Win10-lock
    power features + Shell D-Bus WindowBridge).

    Always validates ADR-0001 6-tab lock and `TaskMgrPrefs` persistence, and
    strictly enforces `windowBridgeDbus.js`, `Select columns`, independent
    Memory/Disk/Network Values vs Percents, `Hide when minimized`, and Wayland
    `Always on top` D-Bus bridge contracts once Track M22-B lands.
    """

    def test_taskmgr_win10_six_tab_lock_and_prefs_roundtrip(self) -> None:
        prefs_mod = _load_module("aero7_m22_tm_prefs", TASKMGR_PREFS_PY)
        self.assertEqual(
            prefs_mod.VALID_TABS,
            ("processes", "performance", "startup", "users", "details", "services"),
            "ADR-0001 permanent Win10 6-tab lock must remain intact",
        )
        with tempfile.TemporaryDirectory(prefix="aero7_m22_tmprefs_") as td:
            pfile = Path(td) / "prefs.json"
            p = prefs_mod.TaskMgrPrefs(
                always_on_top=True,
                hide_when_minimized=True,
                mem_as_percent=True,
            )
            if hasattr(p, "disk_as_percent"):
                p.disk_as_percent = True
            if hasattr(p, "net_as_percent"):
                p.net_as_percent = True
            self.assertTrue(prefs_mod.save_prefs(p, pfile))
            loaded = prefs_mod.load_prefs(pfile)
            self.assertTrue(loaded.always_on_top)
            self.assertTrue(loaded.hide_when_minimized)
            self.assertTrue(loaded.mem_as_percent)
            if hasattr(loaded, "disk_as_percent"):
                self.assertTrue(loaded.disk_as_percent)
            if hasattr(loaded, "net_as_percent"):
                self.assertTrue(loaded.net_as_percent)

    def test_taskmgr_m22b_select_columns_units_hide_minimized_and_always_on_top(self) -> None:
        tm_src = TASKMGR_PY.read_text(encoding="utf-8")
        tbl_src = TASKMGR_TABLE_PY.read_text(encoding="utf-8")
        self.assertNotIn(b"\r\n", TASKMGR_PY.read_bytes(), "aero7_taskmgr.py must use pure LF")
        self.assertNotIn(b"\r\n", TASKMGR_TABLE_PY.read_bytes(), "win10_table.py must use pure LF")

        # Smooth check: enforce full M22-B contracts once M22-B symbols are present
        if "ctx.select_columns" in tm_src or "SetWindowAbove" in tm_src:
            # 1. Select columns dialog / header context menu
            self.assertIn("ctx.select_columns", tm_src)
            self.assertTrue(
                "visible_columns" in tbl_src or "set_visible_columns" in tbl_src or "select_columns" in tm_src.lower(),
                "M22-B Select columns must control visible columns",
            )
            # 2. Independent Memory / Disk / Network Values vs Percents
            for attr in ("mem_as_percent", "disk_as_percent", "net_as_percent"):
                self.assertIn(attr, tm_src, f"TaskMgr M22-B missing {attr}")
            # 3. Hide when minimized wired (no longer dead preference)
            self.assertIn("hide_when_minimized", tm_src)
            self.assertTrue(
                "_hidden_to_tray" in tm_src or "set_visible(False)" in tm_src or "notify::state" in tm_src,
                "TaskMgr M22-B must wire Hide when minimized behavior",
            )
            # 4. Wayland Always on top D-Bus bridge call
            self.assertIn("SetWindowAbove", tm_src)
            self.assertTrue(
                "org.aero7.ShellBridge" in tm_src or "org.aero7.WindowBridge" in tm_src,
                "TaskMgr M22-B must invoke Aero7 Shell D-Bus bridge for Always on top",
            )

    def test_shell_window_bridge_dbus_smooth_contract(self) -> None:
        """Verify `src/extension/modules/windowBridgeDbus.js` once Track M22-B lands."""
        if not WINDOW_BRIDGE_JS.is_file():
            return

        raw = WINDOW_BRIDGE_JS.read_bytes()
        self.assertNotIn(b"\r\n", raw, "windowBridgeDbus.js must use pure Unix LF")
        src = raw.decode("utf-8")

        # GNOME 49 API safety & D-Bus bridge contract
        self.assertNotIn("Clutter.Container", src)
        self.assertNotIn("add_actor(", src)
        self.assertIn("Gio.DBusExportedObject", src)
        self.assertTrue(
            "SetWindowAbove" in src or "SetAbove" in src,
            "windowBridgeDbus.js must export SetWindowAbove / SetAbove D-Bus method",
        )
        self.assertTrue(
            "make_above" in src and "unmake_above" in src,
            "windowBridgeDbus.js must call Meta.Window.make_above() / unmake_above()",
        )
        self.assertIn("destroy()", src)

        # Wired in extension.js
        ext_src = EXTENSION_JS.read_text(encoding="utf-8")
        self.assertIn("windowBridgeDbus.js", ext_src)

        # Optional Node ESM syntax validation when node is available
        node = shutil.which("node")
        if node:
            res = subprocess.run(
                [node, "--check", str(WINDOW_BRIDGE_JS)],
                capture_output=True,
                text=True,
                timeout=15,
            )
            self.assertEqual(res.returncode, 0, f"node --check failed: {res.stderr}")


if __name__ == "__main__":
    unittest.main()
