#!/usr/bin/env python3
"""
Comprehensive Unit & Contract Verification Suite for Track 5 Round 3:
Windows 7 Mechanism 98% Parity across Explorer (1-5), Task Manager (6),
Photo Viewer (7), Notepad (8), Snipping Tool (9), and Desktop Gadgets (10-12).

Pure Python standard library `unittest` (zero GTK display server, zero third-party pip deps).
"""

from __future__ import annotations

import base64
import datetime
import importlib.util
import io
import json
import os
import re
import struct
import sys
import tempfile
import types
import unittest
import urllib.error
from pathlib import Path
from typing import Any

REPO_ROOT = Path(__file__).resolve().parents[1]
SRC_DIR = REPO_ROOT / "src"
EXPLORER_DIR = SRC_DIR / "explorer"
TASKMGR_DIR = SRC_DIR / "taskmgr"
APPS_DIR = SRC_DIR / "apps"
COMMON_DIR = APPS_DIR / "common"

LANGS = ("en", "zh-CN", "zh-TW", "ja", "ko")
PLACEHOLDER_RE = re.compile(r"\{([a-zA-Z_][a-zA-Z0-9_]*)(?:[^}]*)\}")


def _make_gi_cairo_stubs() -> dict[str, types.ModuleType]:
    """Minimal headless PyGObject + Cairo stubs for Windows/CI unit testing."""

    class _StubObj:
        def __init__(self, *_a: Any, **_kw: Any) -> None:
            pass

        def __getattr__(self, _name: str) -> Any:
            return lambda *_a, **_kw: None

    class _StubEnum:
        def __getattr__(self, name: str) -> int:
            return (abs(hash(name)) % 5000) + 1

    gtk_mod = types.ModuleType("Gtk")
    for cls_name in (
        "Application", "ApplicationWindow", "Window", "Box", "Overlay", "WindowHandle",
        "Button", "ToggleButton", "CheckButton", "Entry", "Label", "Image", "Frame",
        "Grid", "Stack", "Paned", "ScrolledWindow", "FlowBox", "FlowBoxChild",
        "ListBox", "ListBoxRow", "Popover", "Notebook", "Scale", "Separator",
        "SpinButton", "DropDown", "DrawingArea", "Picture", "ProgressBar", "Expander",
        "Text", "TextView", "TextBuffer", "WindowControls", "Widget", "Revealer",
        "EventControllerKey", "EventControllerFocus", "EventControllerMotion",
        "EventControllerScroll", "GestureClick", "GestureDrag", "DragSource",
        "DropTarget", "CssProvider", "IconTheme", "Adjustment", "StringList",
        "PrintOperation", "PageSetup", "PrintSettings", "ShortcutController",
        "FileFilter", "Calendar", "Fixed", "AspectFrame", "ColorDialog", "FontDialog",
        "SignalListItemFactory", "ListView",
    ):
        setattr(gtk_mod, cls_name, type(cls_name, (_StubObj,), {}))
    for enum_name in (
        "Orientation", "Align", "PolicyType", "SelectionMode", "StackTransitionType",
        "PositionType", "PackType", "ContentFit", "Justification", "Overflow",
        "EventSequenceState", "EventControllerScrollFlags", "PropagationPhase",
        "DirectionType", "IconLookupFlags", "TextDirection", "EntryIconPosition",
        "PickFlags", "WrapMode", "PrintOperationAction", "PrintOperationResult",
        "Unit", "PageOrientation", "BaselinePosition",
    ):
        setattr(gtk_mod, enum_name, _StubEnum())
    gtk_mod.STYLE_PROVIDER_PRIORITY_USER = 800  # type: ignore[attr-defined]
    gtk_mod.STYLE_PROVIDER_PRIORITY_APPLICATION = 600  # type: ignore[attr-defined]
    gtk_mod.StyleContext = types.SimpleNamespace(  # type: ignore[attr-defined]
        add_provider_for_display=lambda *_a, **_kw: None,
        remove_provider_for_display=lambda *_a, **_kw: None,
    )
    gtk_mod.__getattr__ = lambda name: type(name, (_StubObj,), {})  # type: ignore[attr-defined]

    gdk_mod = types.ModuleType("Gdk")
    for attr in ("Display", "Monitor", "Texture", "ContentProvider", "Clipboard", "Cursor", "RGBA", "Rectangle"):
        setattr(gdk_mod, attr, _StubObj)
    for attr in ("ModifierType", "DragAction", "ToplevelState", "SurfaceEdge"):
        setattr(gdk_mod, attr, _StubEnum())
    gdk_mod.keyval_to_unicode = lambda kv: kv if 32 <= kv < 127 else 0  # type: ignore[attr-defined]
    gdk_mod.keyval_to_lower = lambda kv: ord(chr(kv).lower()) if 65 <= kv <= 90 else kv  # type: ignore[attr-defined]
    gdk_mod.__getattr__ = lambda name: (abs(hash(name)) % 50000) + 100 if name.startswith("KEY_") else _StubObj  # type: ignore[attr-defined]

    gdkpixbuf_mod = types.ModuleType("GdkPixbuf")
    gdkpixbuf_mod.Pixbuf = _StubObj  # type: ignore[attr-defined]
    gdkpixbuf_mod.InterpType = _StubEnum()  # type: ignore[attr-defined]
    gdkpixbuf_mod.Colorspace = _StubEnum()  # type: ignore[attr-defined]
    gdkpixbuf_mod.PixbufRotation = _StubEnum()  # type: ignore[attr-defined]

    gio_mod = types.ModuleType("Gio")
    for attr in (
        "File", "AppInfo", "DesktopAppInfo", "Settings", "SettingsSchemaSource",
        "VolumeMonitor", "ApplicationCommandLine", "FileMonitor", "ThemedIcon",
    ):
        setattr(gio_mod, attr, _StubObj)
    for attr in (
        "ApplicationFlags", "FileQueryInfoFlags", "FileMonitorFlags", "FileType",
        "BusType", "DBusCallFlags", "DBusSignalFlags", "MountMountFlags",
    ):
        setattr(gio_mod, attr, _StubEnum())
    gio_mod.bus_get_sync = lambda *_a, **_kw: _StubObj()  # type: ignore[attr-defined]

    glib_mod = types.ModuleType("GLib")
    glib_mod.Error = RuntimeError  # type: ignore[attr-defined]
    glib_mod.Variant = _StubObj  # type: ignore[attr-defined]
    glib_mod.VariantType = _StubObj  # type: ignore[attr-defined]
    glib_mod.Bytes = _StubObj  # type: ignore[attr-defined]
    glib_mod.UserDirectory = _StubEnum()  # type: ignore[attr-defined]
    glib_mod.get_user_special_dir = lambda *_a, **_kw: None  # type: ignore[attr-defined]
    glib_mod.idle_add = lambda *_a, **_kw: 1  # type: ignore[attr-defined]
    glib_mod.timeout_add = lambda *_a, **_kw: 1  # type: ignore[attr-defined]
    glib_mod.timeout_add_seconds = lambda *_a, **_kw: 1  # type: ignore[attr-defined]
    glib_mod.source_remove = lambda *_a, **_kw: True  # type: ignore[attr-defined]
    glib_mod.SOURCE_REMOVE = False  # type: ignore[attr-defined]
    glib_mod.SOURCE_CONTINUE = True  # type: ignore[attr-defined]
    glib_mod.PRIORITY_HIGH = -100  # type: ignore[attr-defined]

    gobject_mod = types.ModuleType("GObject")
    gobject_mod.Object = _StubObj  # type: ignore[attr-defined]
    gobject_mod.Value = _StubObj  # type: ignore[attr-defined]
    gobject_mod.TYPE_STRING = str  # type: ignore[attr-defined]
    gobject_mod.TYPE_NONE = None  # type: ignore[attr-defined]
    gobject_mod.SignalFlags = _StubEnum()  # type: ignore[attr-defined]

    pango_mod = types.ModuleType("Pango")
    for attr in ("EllipsizeMode", "WrapMode", "Alignment", "Weight", "Style"):
        setattr(pango_mod, attr, _StubEnum())
    pango_mod.FontDescription = _StubObj  # type: ignore[attr-defined]
    pango_mod.SCALE = 1024  # type: ignore[attr-defined]

    class _StubLayout(_StubObj):
        def get_pixel_extents(self) -> tuple[Any, Any]:
            r = types.SimpleNamespace(x=0, y=0, width=20, height=10)
            return r, r

        def get_pixel_size(self) -> tuple[int, int]:
            return (20, 10)

    pangocairo_mod = types.ModuleType("PangoCairo")
    pangocairo_mod.create_layout = lambda *_a, **_kw: _StubLayout()  # type: ignore[attr-defined]
    pangocairo_mod.show_layout = lambda *_a, **_kw: None  # type: ignore[attr-defined]

    repo_mod = types.ModuleType("gi.repository")
    repo_mod.Gtk = gtk_mod  # type: ignore[attr-defined]
    repo_mod.Gdk = gdk_mod  # type: ignore[attr-defined]
    repo_mod.GdkPixbuf = gdkpixbuf_mod  # type: ignore[attr-defined]
    repo_mod.Gio = gio_mod  # type: ignore[attr-defined]
    repo_mod.GLib = glib_mod  # type: ignore[attr-defined]
    repo_mod.GObject = gobject_mod  # type: ignore[attr-defined]
    repo_mod.Pango = pango_mod  # type: ignore[attr-defined]
    repo_mod.PangoCairo = pangocairo_mod  # type: ignore[attr-defined]

    gi_mod = types.ModuleType("gi")
    gi_mod.require_version = lambda *_a, **_kw: None  # type: ignore[attr-defined]
    gi_mod.repository = repo_mod  # type: ignore[attr-defined]

    cairo_mod = types.ModuleType("cairo")
    for attr in ("Context", "ImageSurface", "LinearGradient", "RadialGradient", "SurfacePattern"):
        setattr(cairo_mod, attr, _StubObj)
    cairo_mod.FORMAT_ARGB32 = 0  # type: ignore[attr-defined]
    cairo_mod.OPERATOR_OVER = 2  # type: ignore[attr-defined]
    cairo_mod.OPERATOR_SOURCE = 1  # type: ignore[attr-defined]
    cairo_mod.OPERATOR_CLEAR = 0  # type: ignore[attr-defined]
    cairo_mod.OPERATOR_MULTIPLY = 14  # type: ignore[attr-defined]
    cairo_mod.LINE_CAP_ROUND = 1  # type: ignore[attr-defined]
    cairo_mod.LINE_CAP_SQUARE = 2  # type: ignore[attr-defined]
    cairo_mod.LINE_JOIN_ROUND = 1  # type: ignore[attr-defined]
    cairo_mod.LINE_JOIN_MITER = 0  # type: ignore[attr-defined]
    cairo_mod.LINE_JOIN_BEVEL = 2  # type: ignore[attr-defined]
    cairo_mod.FILL_RULE_EVEN_ODD = 1  # type: ignore[attr-defined]
    cairo_mod.FONT_SLANT_NORMAL = 0  # type: ignore[attr-defined]
    cairo_mod.FONT_WEIGHT_NORMAL = 0  # type: ignore[attr-defined]
    cairo_mod.FONT_WEIGHT_BOLD = 1  # type: ignore[attr-defined]
    cairo_mod.FILTER_BILINEAR = 3  # type: ignore[attr-defined]
    cairo_mod.FILTER_BEST = 4  # type: ignore[attr-defined]

    return {
        "gi": gi_mod,
        "gi.repository": repo_mod,
        "cairo": cairo_mod,
    }


def _load_module(path: Path, mod_name: str, extra_sys_paths: list[Path] | None = None) -> types.ModuleType:
    stubs = _make_gi_cairo_stubs()
    saved_mods: dict[str, Any] = {}
    for k, v in stubs.items():
        saved_mods[k] = sys.modules.get(k)
        sys.modules[k] = v

    added_paths: list[str] = []
    for p in ([COMMON_DIR] + (extra_sys_paths or [])):
        s = str(p)
        if s not in sys.path:
            sys.path.insert(0, s)
            added_paths.append(s)

    try:
        spec = importlib.util.spec_from_file_location(mod_name, str(path))
        assert spec is not None and spec.loader is not None
        mod = importlib.util.module_from_spec(spec)
        sys.modules[mod_name] = mod
        spec.loader.exec_module(mod)
        return mod
    finally:
        for s in added_paths:
            if s in sys.path:
                sys.path.remove(s)
        for k, prev in saved_mods.items():
            if prev is None:
                sys.modules.pop(k, None)
            else:
                sys.modules[k] = prev


def _decode_gif89a_independent(data: bytes) -> dict[str, Any]:
    """Independent pure-Python GIF89a parser + LZW decoder for verifying binary validity."""
    assert data[:6] == b"GIF89a", f"Bad GIF header: {data[:6]!r}"
    assert data[-1] == 0x3B, f"Missing GIF trailer 0x3B, got {data[-1]:#x}"

    w, h, packed, bg_idx, aspect = struct.unpack_from("<HHBBB", data, 6)
    has_gct = bool(packed & 0x80)
    gct_size = 1 << ((packed & 0x07) + 1) if has_gct else 0
    pos = 13
    gct: list[tuple[int, int, int]] = []
    if has_gct:
        for i in range(gct_size):
            r, g, b = data[pos + i * 3 : pos + i * 3 + 3]
            gct.append((r, g, b))
        pos += gct_size * 3

    trans_idx: int | None = None
    pixels: list[int] = []

    while pos < len(data):
        intro = data[pos]
        pos += 1
        if intro == 0x3B:
            break
        if intro == 0x21:  # Extension
            label = data[pos]
            pos += 1
            if label == 0xF9:  # Graphic Control Extension
                blk_len = data[pos]
                assert blk_len == 4
                gce_packed, _delay, t_idx = struct.unpack_from("<BHB", data, pos + 1)
                if gce_packed & 0x01:
                    trans_idx = t_idx
                pos += 1 + blk_len + 1
            else:
                while pos < len(data):
                    sub_len = data[pos]
                    pos += 1
                    if sub_len == 0:
                        break
                    pos += sub_len
        elif intro == 0x2C:  # Image Descriptor
            left, top, iw, ih, ipacked = struct.unpack_from("<HHHHB", data, pos)
            pos += 9
            assert left == 0 and top == 0 and iw == w and ih == h
            assert (ipacked & 0x80) == 0  # no LCT
            min_code_size = data[pos]
            pos += 1
            # Reassemble sub-blocks
            lzw_bytes = bytearray()
            while True:
                sub_len = data[pos]
                pos += 1
                if sub_len == 0:
                    break
                lzw_bytes.extend(data[pos : pos + sub_len])
                pos += sub_len

            # Standard GIF LZW decode
            clear_code = 1 << min_code_size
            eoi_code = clear_code + 1
            bit_pos = 0
            total_bits = len(lzw_bytes) * 8

            def _read_code(size: int) -> int:
                nonlocal bit_pos
                assert bit_pos + size <= total_bits, "Truncated LZW bitstream"
                val = 0
                for bi in range(size):
                    byte_i = (bit_pos + bi) >> 3
                    bit_i = (bit_pos + bi) & 7
                    if (lzw_bytes[byte_i] >> bit_i) & 1:
                        val |= 1 << bi
                bit_pos += size
                return val

            code_size = min_code_size + 1
            table: dict[int, list[int]] = {i: [i] for i in range(clear_code)}
            next_code = eoi_code + 1
            prev_seq: list[int] | None = None

            while True:
                code = _read_code(code_size)
                if code == clear_code:
                    table = {i: [i] for i in range(clear_code)}
                    code_size = min_code_size + 1
                    next_code = eoi_code + 1
                    prev_seq = None
                    continue
                if code == eoi_code:
                    break
                if code in table:
                    seq = table[code]
                elif code == next_code and prev_seq is not None:
                    seq = prev_seq + [prev_seq[0]]
                else:
                    raise AssertionError(f"Invalid LZW code {code} (next_code={next_code})")
                pixels.extend(seq)
                if prev_seq is not None and next_code < 4096:
                    table[next_code] = prev_seq + [seq[0]]
                    next_code += 1
                    if next_code == (1 << code_size) and code_size < 12:
                        code_size += 1
                prev_seq = seq
        else:
            raise AssertionError(f"Unexpected GIF block byte {intro:#x}")

    return {
        "width": w,
        "height": h,
        "gct": gct,
        "bg_idx": bg_idx,
        "trans_idx": trans_idx,
        "pixels": pixels,
    }


# ---------------------------------------------------------------------------
# Part A: Explorer Mechanisms 1-5
# ---------------------------------------------------------------------------


class TestPartAExplorer(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.exp = _load_module(
            EXPLORER_DIR / "aero7_explorer.py",
            "_r3_aero7_explorer",
            extra_sys_paths=[EXPLORER_DIR, COMMON_DIR],
        )
        cls.fsb = cls.exp.fs
        cls.views = cls.exp._views
        cls.menus = cls.exp._menus
        cls.i18n_mod = importlib.util.module_from_spec(
            importlib.util.spec_from_file_location("_r3_exp_i18n", str(EXPLORER_DIR / "i18n.py"))  # type: ignore[arg-type]
        )
        stubs = _make_gi_cairo_stubs()
        saved = {k: sys.modules.get(k) for k in stubs}
        sys.modules.update(stubs)
        try:
            spec = importlib.util.spec_from_file_location("_r3_exp_i18n", str(EXPLORER_DIR / "i18n.py"))
            assert spec and spec.loader
            spec.loader.exec_module(cls.i18n_mod)
        finally:
            for k, v in saved.items():
                if v is None:
                    sys.modules.pop(k, None)
                else:
                    sys.modules[k] = v

    # --- Gap 1: Multi-Folder Live Gio.FileMonitor for Libraries ---
    def test_01_library_multi_folder_monitor_uris_and_lifecycle(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            dir_a = root / "WorkDocs"
            dir_b = root / "PersonalDocs"
            dir_missing = root / "DoesNotExist"
            dir_a.mkdir()
            dir_b.mkdir()
            cfg = root / "libraries.json"
            self.fsb.create_library(
                "ProjectLib",
                [str(dir_a), str(dir_b), str(dir_a), str(dir_missing)],
                config_path=cfg,
            )
            lib_uri = self.fsb.library_uri_for_id("projectlib")
            uris = self.exp.resolve_monitor_uris(lib_uri, config_path=cfg)
            self.assertEqual(len(uris), 2)
            self.assertEqual(set(uris), {dir_a.resolve().as_uri(), dir_b.resolve().as_uri()})

            self.assertEqual(self.exp.resolve_monitor_uris(self.fsb.TRASH_URI), [self.fsb.TRASH_URI])
            self.assertEqual(self.exp.resolve_monitor_uris(self.fsb.COMPUTER_URI), [])

            # Verify _setup_file_monitor attaches multiple monitors and cancels cleanly on navigate/destroy
            created_mons: list[Any] = []

            class _FakeMonitor:
                def __init__(self, uri: str) -> None:
                    self.uri = uri
                    self.cancelled = False
                    self.connected_signals: list[str] = []

                def connect(self, sig: str, _cb: Any) -> None:
                    self.connected_signals.append(sig)

                def cancel(self) -> None:
                    self.cancelled = True

            class _FakeGFile:
                def __init__(self, uri: str) -> None:
                    self.uri = uri

                def monitor_directory(self, *_a: Any) -> _FakeMonitor:
                    m = _FakeMonitor(self.uri)
                    created_mons.append(m)
                    return m

            win = object.__new__(self.exp.Aero7ExplorerWindow)
            win.current_uri = lib_uri
            win.xdg = {"home": root}
            win._file_monitors = []
            win._reload_timer_id = 0
            win._destroyed = False

            orig_gio = self.exp.Gio
            orig_resolve = self.exp.resolve_monitor_uris
            try:
                self.exp.Gio = types.SimpleNamespace(
                    File=types.SimpleNamespace(new_for_uri=lambda u: _FakeGFile(u)),
                    FileMonitorFlags=types.SimpleNamespace(NONE=0),
                )
                self.exp.resolve_monitor_uris = lambda u, **_kw: orig_resolve(u, config_path=cfg)
                win._setup_file_monitor()
                self.assertEqual(len(win._file_monitors), 2)
                self.assertTrue(all("changed" in m.connected_signals for m in created_mons))

                # Re-navigating cancels old monitors cleanly
                win.current_uri = self.fsb.COMPUTER_URI
                win._setup_file_monitor()
                self.assertEqual(len(win._file_monitors), 0)
                self.assertTrue(all(m.cancelled for m in created_mons))
            finally:
                self.exp.Gio = orig_gio
                self.exp.resolve_monitor_uris = orig_resolve

            # Verify debounce delay ~180ms in _on_fs_changed
            scheduled_ms: list[int] = []
            orig_glib = self.exp.GLib
            try:
                self.exp.GLib = types.SimpleNamespace(
                    timeout_add=lambda ms, _fn: (scheduled_ms.append(ms), 42)[1]
                )
                win._reload_timer_id = 0
                win._on_fs_changed()
                win._on_fs_changed()  # debounced while active
                self.assertEqual(scheduled_ms, [180])
                self.assertEqual(win._reload_timer_id, 42)
            finally:
                self.exp.GLib = orig_glib

    # --- Gap 2: Recycle Bin Original Location & Date Deleted Columns ---
    def test_02_trashinfo_parser_and_recycle_bin_columns(self) -> None:
        raw = (
            "[Trash Info]\n"
            "Path=/home/d/My%20Documents/%E6%8A%A5%E5%91%8A.txt\n"
            "DeletionDate=2026-12-17T08:45:12\n"
        )
        orig, ddate = self.fsb.parse_trashinfo_text(raw)
        self.assertEqual(orig, "/home/d/My Documents/报告.txt")
        self.assertEqual(ddate, "2026-12-17T08:45:12")
        self.assertEqual(self.fsb.format_trash_original_location(orig), "/home/d/My Documents")
        self.assertEqual(self.fsb.format_trash_deletion_date(ddate), "2026/12/17 08:45")

        # Pure-stdlib .trashinfo disk fallback
        with tempfile.TemporaryDirectory() as td:
            tdir = Path(td)
            (tdir / "info").mkdir()
            (tdir / "info" / "notes.txt.trashinfo").write_text(
                "[Trash Info]\nPath=/home/d/Desktop/notes.txt\nDeletionDate=2026-12-16T21:05:00\n",
                encoding="utf-8",
            )
            f_orig, f_date = self.fsb.read_trashinfo_for_name("notes.txt", trash_dir=tdir)
            self.assertEqual(f_orig, "/home/d/Desktop/notes.txt")
            self.assertEqual(f_date, "2026-12-16T21:05:00")

        # Auto-switch Details columns in TRASH_URI and restore upon leaving
        win = object.__new__(self.exp.Aero7ExplorerWindow)
        win.visible_cols = ["name", "mtime", "size", "perms"]
        win.sort_by = "mtime"
        win.sort_asc = False
        win._saved_normal_cols = None
        win._saved_normal_sort = None
        win._parsed_search = self.exp.SearchQuery()
        win._search_results = None
        win.i18n = self.i18n_mod.I18n(None)

        win._sync_trash_columns(self.fsb.TRASH_URI)
        self.assertEqual(win.visible_cols, ["name", "orig_loc", "del_date", "size", "type"])

        # Sorting by orig_loc and del_date in Recycle Bin
        e1 = self.fsb.FileEntry(
            name="b.txt", display_name="b.txt", uri="trash:///b.txt", path=None,
            is_dir=False, is_hidden=False, size=100, mtime=1.0, content_type="text/plain",
            icon_name="text-x-generic", type_key="type.document",
            trash_orig_path="/home/d/Zebra/b.txt", trash_deletion_date="2026-12-10T10:00:00",
        )
        e2 = self.fsb.FileEntry(
            name="a.txt", display_name="a.txt", uri="trash:///a.txt", path=None,
            is_dir=False, is_hidden=False, size=200, mtime=2.0, content_type="text/plain",
            icon_name="text-x-generic", type_key="type.document",
            trash_orig_path="/home/d/Alpha/a.txt", trash_deletion_date="2026-12-17T09:00:00",
        )
        win.entries = [e1, e2]
        win.sort_by = "orig_loc"
        win.sort_asc = True
        win._apply_filter_and_sort()
        self.assertEqual([e.name for e in win.filtered_entries], ["a.txt", "b.txt"])

        win.sort_by = "del_date"
        win.sort_asc = False
        win._apply_filter_and_sort()
        self.assertEqual([e.name for e in win.filtered_entries], ["a.txt", "b.txt"])

        # Leaving TRASH_URI restores user's original columns & sort field
        win._sync_trash_columns("file:///home/d")
        self.assertEqual(win.visible_cols, ["name", "mtime", "size", "perms"])
        self.assertEqual(win.sort_by, "mtime")
        self.assertFalse(win.sort_asc)

    # --- Gap 3: Win7 Archive Extract Wizard ---
    def test_03_extract_wizard_defaults_and_completion_navigation(self) -> None:
        self.assertTrue(issubclass(self.exp.Aero7ExtractWizardDialog, self.exp.Aero7DialogWindow))
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            arc = root / "bundle.tar.gz"
            arc.write_bytes(b"placeholder")
            self.assertEqual(self.exp.extract_wizard_default_dest(arc), root / "bundle")

            arc_zip = root / "photos.zip"
            arc_zip.write_bytes(b"placeholder")
            self.assertEqual(self.exp.extract_wizard_default_dest(arc_zip, root / "out"), root / "out" / "photos")

            # Verify _extract_archive navigates to extracted destination when show_when_complete=True
            extracted_dir = root / "dest_extracted"
            extracted_dir.mkdir()
            navigated: list[str] = []
            reloaded: list[bool] = []
            captured_ops: list[dict[str, Any]] = []

            win = object.__new__(self.exp.Aero7ExplorerWindow)
            win._destroyed = False
            win._current_local_path = lambda: str(root)  # type: ignore[method-assign]
            win.navigate = lambda u, **_kw: navigated.append(u)  # type: ignore[method-assign]
            win.reload = lambda **_kw: reloaded.append(True)  # type: ignore[method-assign]

            def _fake_launch(op_kind: str, worker_fn: Any, **kw: Any) -> None:
                captured_ops.append({"op_kind": op_kind, "worker_fn": worker_fn, **kw})

            win._launch_progress_op = _fake_launch  # type: ignore[method-assign]
            win._extract_archive(str(arc_zip), to_subfolder=False, dest_dir=extracted_dir, show_when_complete=True)
            self.assertEqual(len(captured_ops), 1)
            self.assertEqual(captured_ops[0]["op_kind"], "extract")
            # Simulate successful completion
            res_ok = types.SimpleNamespace(cancelled=False)
            captured_ops[0]["on_complete"](res_ok)
            self.assertEqual(navigated, [extracted_dir.as_uri()])
            self.assertEqual(reloaded, [])

            # Simulate cancelled extraction -> reload instead of navigating
            navigated.clear()
            captured_ops[0]["on_complete"](types.SimpleNamespace(cancelled=True))
            self.assertEqual(navigated, [])
            self.assertEqual(reloaded, [True])

    # --- Gap 4: Zip Compress Post-Select & Inline Rename ---
    def test_04_zip_compress_post_select_and_inline_rename(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            src = root / "report.txt"
            src.write_text("hello", encoding="utf-8")
            zip_out = root / "report.zip"

            entry_src = self.fsb.FileEntry(
                name="report.txt", display_name="report.txt", uri=src.as_uri(), path=str(src),
                is_dir=False, is_hidden=False, size=5, mtime=1.0, content_type="text/plain",
                icon_name="text-x-generic", type_key="type.document",
            )
            entry_zip = self.fsb.FileEntry(
                name="report.zip", display_name="report.zip", uri=zip_out.as_uri(), path=str(zip_out),
                is_dir=False, is_hidden=False, size=100, mtime=2.0, content_type="application/zip",
                icon_name="application-x-archive", type_key="type.archive",
            )

            reload_calls: list[dict[str, Any]] = []
            selected_uris: list[str] = []
            renamed_entries: list[Any] = []
            launched: list[dict[str, Any]] = []

            win = object.__new__(self.exp.Aero7ExplorerWindow)
            win._destroyed = False
            win.selected_entries = [entry_src]
            win._current_local_path = lambda: str(root)  # type: ignore[method-assign]
            win._launch_progress_op = lambda kind, fn, **kw: launched.append({"kind": kind, **kw})  # type: ignore[method-assign]
            win.reload = lambda **kw: reload_calls.append(kw)  # type: ignore[method-assign]
            win._select_and_scroll_to_uri = lambda u: (selected_uris.append(u), entry_zip)[1]  # type: ignore[method-assign]
            win._prompt_rename = lambda e: renamed_entries.append(e)  # type: ignore[method-assign]

            win._compress_selected_to_zip()
            self.assertEqual(len(launched), 1)
            self.assertEqual(launched[0]["kind"], "compress")

            # Simulate zip creation & completion
            zip_out.write_bytes(b"PK\x05\x06" + b"\x00" * 18)
            launched[0]["on_complete"](types.SimpleNamespace(cancelled=False))
            self.assertEqual(len(reload_calls), 1)
            self.assertEqual(reload_calls[0]["select_uri"], zip_out.as_uri())
            self.assertIsNotNone(reload_calls[0]["on_loaded"])

            # Invoke the scheduled on_loaded idle callback -> selects & enters inline rename!
            reload_calls[0]["on_loaded"]()
            self.assertEqual(selected_uris, [zip_out.as_uri()])
            self.assertEqual(renamed_entries, [entry_zip])

    # --- Gap 5: --select <path> CLI Flag ---
    def test_05_select_cli_flag_resolution(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            target = root / "hello world.txt"
            target.write_text("abc", encoding="utf-8")

            p1 = self.exp.parse_explorer_cli_args(["--select", str(target), "--view=details"])
            self.assertEqual(p1["target_uri"], root.resolve().as_uri())
            self.assertEqual(p1["select_uri"], target.resolve().as_uri())
            self.assertEqual(p1["view_mode"], "details")

            p2 = self.exp.parse_explorer_cli_args([f"--select={target.as_uri()}"])
            self.assertEqual(p2["target_uri"], root.resolve().as_uri())
            self.assertEqual(p2["select_uri"], target.resolve().as_uri())

            # Pure POSIX path parsing (used by Start Menu & TaskMgr on Linux)
            parent_u, sel_u = self.exp.resolve_select_target("/usr/bin/aero7-explorer")
            self.assertEqual(parent_u, "file:///usr/bin")
            self.assertEqual(sel_u, "file:///usr/bin/aero7-explorer")


# ---------------------------------------------------------------------------
# Part B: Task Manager Mechanism 6
# ---------------------------------------------------------------------------


class TestPartBTaskMgr(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.sb = _load_module(
            TASKMGR_DIR / "sys_backend.py",
            "_r3_taskmgr_sys_backend",
            extra_sys_paths=[TASKMGR_DIR],
        )

    def test_06_no_synthetic_gpu_copy_and_real_parsers(self) -> None:
        src_text = (TASKMGR_DIR / "sys_backend.py").read_text(encoding="utf-8")
        self.assertNotIn("util * 0.25", src_text)
        self.assertNotIn("util * 0.2", src_text)

        # 1. Real nvidia-smi GPU CSV parser with encoder/decoder & honest copy=0.0
        csv_text = (
            "0, NVIDIA GeForce GTX 750 Ti, 48, 512, 2048, 54, 580.178.04, 00000000:01:00.0, 12, 35\n"
            "1, NVIDIA Tesla P4, 20, 100, 8192, [N/A], 580.178.04, 00000000:02:00.0, [Not Supported], 0\n"
        )
        gpus = self.sb.parse_nvidia_smi_gpu_csv(csv_text, shared_total=4096)
        self.assertEqual(len(gpus), 2)
        self.assertEqual(gpus[0].util_pct, 48.0)
        self.assertEqual(gpus[0].engine_3d_pct, 48.0)
        self.assertEqual(gpus[0].engine_copy_pct, 0.0)
        self.assertEqual(gpus[0].engine_encode_pct, 12.0)
        self.assertEqual(gpus[0].engine_decode_pct, 35.0)
        self.assertEqual(gpus[0].temp_c, 54.0)
        self.assertEqual(gpus[1].engine_encode_pct, 0.0)
        self.assertEqual(gpus[1].engine_copy_pct, 0.0)
        self.assertIsNone(gpus[1].temp_c)

        # 2. Honest amdgpu sysfs engine reader (zero fake synthesis when absent)
        with tempfile.TemporaryDirectory() as td:
            dev = Path(td)
            (dev / "gpu_busy_percent").write_text("64\n", encoding="utf-8")
            self.assertEqual(self.sb.read_amdgpu_engine_busy(dev), (64.0, 0.0, 0.0, 0.0))
            (dev / "sdma_busy_percent").write_text("9\n", encoding="utf-8")
            (dev / "vcn_busy_percent").write_text("22\n", encoding="utf-8")
            self.assertEqual(self.sb.read_amdgpu_engine_busy(dev), (64.0, 9.0, 22.0, 0.0))

        # 3. Real nvidia-smi pmon -c 1 parser
        pmon_text = (
            "# gpu        pid  type    sm    mem    enc    dec    jpg    ofa    command\n"
            "# Idx          #   C/G     %      %      %      %      %      %    name\n"
            "    0       1234     G    18      5      0      4      -      -    gnome-shell\n"
            "    0       5678     C     6      3     41      -      -      -    ffmpeg\n"
            "    0          -     -     -      -      -      -      -      -    -\n"
        )
        pmon = self.sb.parse_nvidia_pmon(pmon_text)
        self.assertEqual(pmon, {1234: 18.0, 5678: 41.0})

        # 4. Real /proc/<pid>/fdinfo drm-engine-* parser + deduplication + delta %
        fdinfo_a = (
            "pos:\t0\n"
            "drm-driver:\tamdgpu\n"
            "drm-client-id:\t7\n"
            "drm-engine-gfx:\t100000000 ns\n"
            "drm-engine-dec:\t5000 us\n"
        )
        ckey, engs = self.sb.parse_drm_fdinfo_text(fdinfo_a)
        self.assertEqual(ckey, "amdgpu:7")
        self.assertEqual(engs, {"gfx": 100_000_000, "dec": 5_000_000})

        with tempfile.TemporaryDirectory() as td:
            proc_root = Path(td)
            fdinfo_dir = proc_root / "4242" / "fdinfo"
            fd_dir = proc_root / "4242" / "fd"
            fdinfo_dir.mkdir(parents=True)
            fd_dir.mkdir(parents=True)
            # Duplicate FD sharing the same drm-client-id=7 must not double-count
            (fdinfo_dir / "10").write_text(fdinfo_a, encoding="utf-8")
            (fdinfo_dir / "11").write_text(fdinfo_a, encoding="utf-8")
            (fdinfo_dir / "12").write_text("pos:\t0\nflags:\t02000002\n", encoding="utf-8")
            t0 = self.sb.sample_proc_drm_fdinfo_ns(4242, proc_root=proc_root)
            self.assertEqual(t0, {"gfx": 100_000_000, "dec": 5_000_000})

            t1 = {"gfx": 600_000_000, "dec": 5_000_000}
            # 500ms busy over 2.0s elapsed -> 25.0%
            pct = self.sb.compute_drm_engine_gpu_pct(t0, t1, 2.0)
            self.assertAlmostEqual(pct, 25.0, places=3)

            # 5. Real own-UID handles counter via os.scandir with safe cap & missing-PID fallback
            for i in range(17):
                (fd_dir / str(i)).write_text("", encoding="utf-8")
            self.assertEqual(self.sb.count_proc_handles(4242, proc_root=proc_root), 17)
            self.assertEqual(self.sb.count_proc_handles(4242, proc_root=proc_root, max_scan=10), 10)
            self.assertEqual(self.sb.count_proc_handles(999999, proc_root=proc_root), 0)


# ---------------------------------------------------------------------------
# Part C: Photo Viewer (7), Notepad (8), Snipping Tool (9), Gadgets (10-12)
# ---------------------------------------------------------------------------


class TestPartCPhotoViewerAndNotepad(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.pv = _load_module(
            APPS_DIR / "photoviewer" / "aero7_photoviewer.py",
            "_r3_photoviewer",
            extra_sys_paths=[APPS_DIR, COMMON_DIR],
        )
        cls.np = _load_module(
            APPS_DIR / "notepad" / "aero7_notepad.py",
            "_r3_notepad",
            extra_sys_paths=[APPS_DIR, COMMON_DIR],
        )

    # --- Gap 7: Photo Viewer Print Preview vs Output fit_to_frame Parity ---
    def test_07_photoviewer_shared_fit_to_frame_all_layouts(self) -> None:
        # Ensure `_print_current_image` no longer skips cover-crop for `full_page`
        pv_src = (APPS_DIR / "photoviewer" / "aero7_photoviewer.py").read_text(encoding="utf-8")
        self.assertNotIn('self._last_print_layout != "full_page"', pv_src)
        self.assertGreaterEqual(pv_src.count("compute_print_image_placement("), 3)

        # Wide landscape photo (1600x900) on portrait page (595x842) across all 5 layouts
        for spec in self.pv.PRINT_LAYOUTS:
            layout_id = spec[0]
            rects_cover = self.pv.compute_print_layout_rects(
                layout_id, 595.0, 842.0, 1600.0, 900.0, fit_to_frame=True,
            )
            self.assertTrue(rects_cover, f"No rects for {layout_id}")
            for rx, ry, rw, rh in rects_cover:
                dx, dy, dw, dh, sc = self.pv.compute_print_image_placement(
                    rx, ry, rw, rh, 1600.0, 900.0, fit_to_frame=True,
                )
                # Cover-crop must fill BOTH width and height (>= slot) and remain centered
                self.assertAlmostEqual(sc, max(rw / 1600.0, rh / 900.0), places=6)
                self.assertGreaterEqual(dw + 1e-6, rw)
                self.assertGreaterEqual(dh + 1e-6, rh)
                self.assertAlmostEqual(dx + dw * 0.5, rx + rw * 0.5, places=6)
                self.assertAlmostEqual(dy + dh * 0.5, ry + rh * 0.5, places=6)

                # Contain mode must fit completely inside slot
                dx2, dy2, dw2, dh2, sc2 = self.pv.compute_print_image_placement(
                    rx, ry, rw, rh, 1600.0, 900.0, fit_to_frame=False,
                )
                self.assertAlmostEqual(sc2, min(rw / 1600.0, rh / 900.0), places=6)
                self.assertLessEqual(dw2, rw + 1e-6)
                self.assertLessEqual(dh2, rh + 1e-6)
                self.assertAlmostEqual(dx2 + dw2 * 0.5, rx + rw * 0.5, places=6)
                self.assertAlmostEqual(dy2 + dh2 * 0.5, ry + rh * 0.5, places=6)

    # --- Gap 8: Notepad UTF-16 BE UI Support & Large-File forced_encoding ---
    def test_08_notepad_utf16_be_and_large_file_forced_encoding(self) -> None:
        self.assertIn(("UTF-16 BE", "UTF-16 BE"), self.np.DIALOG_ENCODING_OPTIONS)
        self.assertIn("UTF-16 BE", self.np.STATUS_ENCODINGS)

        sample = "Aero7 Notepad — 中文 / 日本語 / 한국어\r\nLine 2"
        raw_be, enc_out = self.np.encode_text(sample, "UTF-16 BE", strict=True)
        self.assertEqual(enc_out, "UTF-16 BE")
        self.assertTrue(raw_be.startswith(b"\xfe\xff"))

        dec_auto, enc_auto = self.np.detect_and_decode(raw_be)
        self.assertEqual(enc_auto, "UTF-16 BE")
        self.assertEqual(dec_auto, sample)

        dec_forced, enc_forced = self.np.decode_with_encoding(raw_be, "UTF-16 BE")
        self.assertEqual(enc_forced, "UTF-16 BE")
        self.assertEqual(dec_forced, sample)

        # Verify load_file forwards forced_encoding into _load_large_file_async for >2 MiB files
        with tempfile.TemporaryDirectory() as td:
            big_path = Path(td) / "big_utf16be.txt"
            big_path.write_bytes(b"\xfe\xff" + ("A" * 100).encode("utf-16-be"))
            forwarded: list[tuple[Path, int, str | None]] = []

            win = object.__new__(self.np.Aero7NotepadWindow)
            win._load_large_file_async = (  # type: ignore[method-assign]
                lambda p, sz, *, forced_encoding=None: forwarded.append((p, sz, forced_encoding))
            )

            orig_thresh = self.np.LARGE_FILE_THRESHOLD
            try:
                self.np.LARGE_FILE_THRESHOLD = 16  # force large-file branch
                win.load_file(big_path, forced_encoding="UTF-16 BE")
            finally:
                self.np.LARGE_FILE_THRESHOLD = orig_thresh

            self.assertEqual(len(forwarded), 1)
            self.assertEqual(forwarded[0][0], big_path)
            self.assertEqual(forwarded[0][2], "UTF-16 BE")


class TestPartCSnippingTool(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.snip = _load_module(
            APPS_DIR / "snipping" / "aero7_snipping.py",
            "_r3_snipping",
            extra_sys_paths=[APPS_DIR, COMMON_DIR],
        )

    # --- Gap 9: Pure-Stdlib GIF89a & Single-File HTML/MHT Export ---
    def test_09_gif89a_exact_quantized_and_html_mht_export(self) -> None:
        # 1. Exact palette with transparency (4x3 image)
        w, h = 4, 3
        palette_rgba = [
            (255, 0, 0, 255), (0, 255, 0, 255), (0, 0, 255, 255), (0, 0, 0, 0),
            (255, 255, 0, 255), (255, 0, 255, 255), (0, 255, 255, 255), (255, 255, 255, 255),
            (40, 80, 120, 255), (120, 80, 40, 255), (0, 0, 0, 0), (10, 20, 30, 255),
        ]
        rgba = bytes(c for px in palette_rgba for c in px)
        gif_bytes = self.snip.encode_rgba_gif89a(w, h, rgba)
        decoded = _decode_gif89a_independent(gif_bytes)
        self.assertEqual((decoded["width"], decoded["height"]), (w, h))
        self.assertEqual(len(decoded["pixels"]), w * h)
        self.assertIsNotNone(decoded["trans_idx"])
        for i, (r, g, b, a) in enumerate(palette_rgba):
            pidx = decoded["pixels"][i]
            if a < 128:
                self.assertEqual(pidx, decoded["trans_idx"])
            else:
                self.assertEqual(decoded["gct"][pidx], (r, g, b))

        # 2. Large >4096-code complex image (exercises 9->10->11->12-bit LZW + CLEAR reset + quantization)
        lw, lh = 96, 80
        big_rgba = bytearray(lw * lh * 4)
        for y in range(lh):
            for x in range(lw):
                off = (y * lw + x) * 4
                big_rgba[off] = (x * 7 + y * 3) & 0xFF
                big_rgba[off + 1] = (y * 11 + x * 5) & 0xFF
                big_rgba[off + 2] = ((x ^ y) * 13) & 0xFF
                big_rgba[off + 3] = 255
        big_gif = self.snip.encode_rgba_gif89a(lw, lh, big_rgba)
        big_dec = _decode_gif89a_independent(big_gif)
        self.assertEqual((big_dec["width"], big_dec["height"]), (lw, lh))
        self.assertEqual(len(big_dec["pixels"]), lw * lh)

        # 3. 1x1 edge case
        tiny = self.snip.encode_rgba_gif89a(1, 1, bytes([12, 34, 56, 255]))
        tiny_dec = _decode_gif89a_independent(tiny)
        self.assertEqual(len(tiny_dec["pixels"]), 1)
        self.assertEqual(tiny_dec["gct"][tiny_dec["pixels"][0]], (12, 34, 56))

        # 4. Single-file HTML & RFC 2557 MHTML export
        fake_png = b"\x89PNG\r\n\x1a\n" + b"FAKE_PNG_DATA_12345"
        html_bytes = self.snip.build_single_file_html(fake_png, title='Snip <Test> & "Quote"')
        html_text = html_bytes.decode("utf-8")
        self.assertIn("<!DOCTYPE html>", html_text)
        self.assertIn("Snip &lt;Test&gt; &amp; &quot;Quote&quot;", html_text)
        b64_expected = base64.b64encode(fake_png).decode("ascii")
        self.assertIn(f"data:image/png;base64,{b64_expected}", html_text)

        mht_bytes = self.snip.build_mhtml_document(fake_png, title="Desktop Capture")
        mht_text = mht_bytes.decode("utf-8")
        self.assertIn("MIME-Version: 1.0", mht_text)
        self.assertIn('Content-Type: multipart/related; type="text/html";', mht_text)
        self.assertIn("Content-ID: <snip-image@aero7>", mht_text)
        self.assertIn(b64_expected, mht_text.replace("\r\n", ""))

        # 5. _save_snip_to_path writes .gif / .html / .htm / .mht directly without appending .png!
        class _FakeSurface:
            def flush(self) -> None:
                pass

            def get_width(self) -> int:
                return 2

            def get_height(self) -> int:
                return 2

            def get_stride(self) -> int:
                return 8

            def get_data(self) -> bytes:
                # 2x2 solid opaque blue/red in little-endian BGRA
                return bytes([255, 0, 0, 255, 0, 0, 255, 255, 0, 255, 0, 255, 255, 255, 255, 255])

            def write_to_png(self, target: Any) -> None:
                if hasattr(target, "write"):
                    target.write(fake_png)
                else:
                    Path(target).write_bytes(fake_png)

        win = object.__new__(self.snip.Aero7SnippingWindow)
        win._render_flattened_surface = lambda **_kw: _FakeSurface()  # type: ignore[method-assign]
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            for fname, expected_magic in (
                ("out.gif", b"GIF89a"),
                ("out.html", b"<!DOCTYPE html>"),
                ("out.htm", b"<!DOCTYPE html>"),
                ("out.mht", b"From: <Saved by Aero7 Snipping Tool>"),
            ):
                p = root / fname
                saved = win._save_snip_to_path(p)
                self.assertEqual(saved, p)
                self.assertTrue(p.is_file())
                self.assertFalse((root / f"{fname}.png").exists())
                self.assertTrue(p.read_bytes().startswith(expected_magic))


class TestPartCGadgets(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.core = _load_module(
            APPS_DIR / "gadgets" / "gadgets_core.py",
            "_r3_gadgets_core",
            extra_sys_paths=[APPS_DIR / "gadgets"],
        )
        cls.gw = _load_module(
            APPS_DIR / "gadgets" / "gadget_widgets.py",
            "_r3_gadget_widgets",
            extra_sys_paths=[APPS_DIR, APPS_DIR / "gadgets", COMMON_DIR],
        )

    # --- Gap 10: Gadgets Picture Puzzle Image Selector & Custom Image ---
    def test_10_puzzle_presets_crop_and_config_persistence(self) -> None:
        preset_ids = [spec[0] for spec in self.core.PUZZLE_PRESETS]
        self.assertEqual(preset_ids, ["alpine_lake", "sunset_harbor", "botanical_leaf", "starry_sky"])

        # Center-crop landscape 1600x800 -> square side 800 at x=400..1200, y=0..800, tile=200x200
        self.assertEqual(self.core.compute_puzzle_tile_crop(1600, 800, 1), (400.0, 0.0, 200.0, 200.0))
        self.assertEqual(self.core.compute_puzzle_tile_crop(1600, 800, 4), (1000.0, 0.0, 200.0, 200.0))
        self.assertEqual(self.core.compute_puzzle_tile_crop(1600, 800, 15), (800.0, 600.0, 200.0, 200.0))
        # Center-crop portrait 400x1000 -> square side 400 at x=0..400, y=300..700, tile=100x100
        self.assertEqual(self.core.compute_puzzle_tile_crop(400, 1000, 1), (0.0, 300.0, 100.0, 100.0))
        self.assertEqual(self.core.compute_puzzle_tile_crop(400, 1000, 16), (0.0, 0.0, 0.0, 0.0))

        # Config persistence round-trip
        with tempfile.TemporaryDirectory() as td:
            cfg_path = Path(td) / "aero7-gadgets.json"
            cfg = self.core.GadgetsConfig(path=cfg_path, home=Path(td))
            cfg.puzzle_preset = "starry_sky"
            cfg.puzzle_image_path = "/tmp/my_photo.png"
            self.assertTrue(cfg.save())

            reloaded = self.core.GadgetsConfig(path=cfg_path, home=Path(td))
            self.assertEqual(reloaded.puzzle_preset, "starry_sky")
            self.assertEqual(reloaded.puzzle_image_path, "/tmp/my_photo.png")

            # Invalid preset sanitizes back to default
            raw = json.loads(cfg_path.read_text(encoding="utf-8"))
            raw["puzzle"]["preset"] = "nonexistent_scene"
            cfg_path.write_text(json.dumps(raw), encoding="utf-8")
            reloaded2 = self.core.GadgetsConfig(path=cfg_path, home=Path(td))
            self.assertEqual(reloaded2.puzzle_preset, self.core.DEFAULT_PUZZLE_PRESET)

        self.assertTrue(issubclass(self.gw.PicturePuzzleOptionsDialog, self.gw.Aero7DialogWindow))

    # --- Gap 11: Gadgets Calendar Year View Drill-Out ---
    def test_11_calendar_year_view_drill_out_navigation(self) -> None:
        cal = object.__new__(self.gw.CalendarGadget)
        cal.expanded = True
        cal._today = datetime.date(2026, 12, 17)
        cal._view_year = 2026
        cal._view_month = 12
        cal._view_mode = "month"
        cal._selected_date = None
        cal.area = types.SimpleNamespace(queue_draw=lambda: None)

        # Month mode prev/next steps +-1 month
        cal.step_next()
        self.assertEqual((cal._view_year, cal._view_month), (2027, 1))
        cal.step_prev()
        self.assertEqual((cal._view_year, cal._view_month), (2026, 12))

        # Header click toggles to Year view; prev/next steps +-1 year
        self.assertEqual(cal.toggle_view_mode(), "year")
        cal.step_next()
        self.assertEqual(cal._view_year, 2027)
        cal.step_prev()
        cal.step_prev()
        self.assertEqual(cal._view_year, 2025)

        # Clicking month 7 jumps straight to July 2025 in month view
        cal.select_month(7)
        self.assertEqual(cal._view_mode, "month")
        self.assertEqual((cal._view_year, cal._view_month), (2025, 7))

        # Right-click "Jump to Today" resets back to today in month view
        cal.toggle_view_mode()
        self.assertEqual(cal._view_mode, "year")
        cal.jump_today()
        today = datetime.date.today()
        self.assertEqual(cal._view_mode, "month")
        self.assertEqual((cal._view_year, cal._view_month), (today.year, today.month))

        # draw_calendar_year_view returns all 12 month hitboxes + prev/next/title/collapse
        i18n = self.gw.BaseI18n(self.gw.GADGET_STRINGS, None)
        cr = self.gw.cairo.Context()
        hitboxes = self.gw.draw_calendar_year_view(cr, 226.0, 184.0, i18n, 2026, today, 2026, 12)
        for key in ("prev", "next", "title", "collapse"):
            self.assertIn(key, hitboxes)
        for m in range(1, 13):
            self.assertIn(f"month:{m}", hitboxes)

    # --- Gap 12: Gadgets Live Async Cached Weather & Currency Fetch ---
    def test_12_live_weather_currency_parsers_ttl_cache_and_offline_fallback(self) -> None:
        # 1. Open-Meteo Geocode + Forecast JSON parsers
        geo_json = {
            "results": [
                {"name": "Seattle", "admin1": "Washington", "country_code": "US", "latitude": 47.6062, "longitude": -122.3321}
            ]
        }
        parsed_geo = self.gw.parse_open_meteo_geocode(geo_json)
        self.assertEqual(parsed_geo, ("Seattle, Washington", 47.6062, -122.3321))
        self.assertIsNone(self.gw.parse_open_meteo_geocode({"results": []}))

        fc_json = {
            "current": {"temperature_2m": 18.6, "relative_humidity_2m": 67, "weather_code": 61},
            "daily": {
                "time": ["2026-12-17", "2026-12-18", "2026-12-19"],
                "weather_code": [61, 2, 0],
                "temperature_2m_max": [20.2, 22.8, 25.1],
                "temperature_2m_min": [11.4, 12.6, 14.0],
            },
        }
        parsed_fc = self.gw.parse_open_meteo_forecast(fc_json, "Seattle")
        assert parsed_fc is not None
        self.assertEqual(parsed_fc["city"], "Seattle")
        self.assertEqual(parsed_fc["temp_c"], 19)
        self.assertEqual(parsed_fc["high_c"], 20)
        self.assertEqual(parsed_fc["low_c"], 11)
        self.assertEqual(parsed_fc["humidity"], 67)
        self.assertEqual(parsed_fc["condition"], "rain")
        self.assertEqual([d["condition"] for d in parsed_fc["days"]], ["rain", "partly_cloudy", "sunny"])

        # 2. Live weather fetch + 30-min TTL cache hit + expiry + offline fallback
        with tempfile.TemporaryDirectory() as td:
            cdir = Path(td)
            calls: list[str] = []

            class _FakeResp:
                def __init__(self, obj: dict[str, Any], status: int = 200) -> None:
                    self._raw = json.dumps(obj).encode("utf-8")
                    self.status = status

                def read(self, _n: int = -1) -> bytes:
                    return self._raw

                def __enter__(self) -> "_FakeResp":
                    return self

                def __exit__(self, *_a: Any) -> None:
                    return None

            def _fake_opener(req: Any, timeout: float = 4.0) -> _FakeResp:
                self.assertLessEqual(timeout, 4.0)
                url = req.full_url
                calls.append(url)
                if "geocoding-api.open-meteo.com" in url:
                    return _FakeResp(geo_json)
                if "api.open-meteo.com" in url:
                    return _FakeResp(fc_json)
                if "api.frankfurter.app" in url:
                    return _FakeResp({"base": "USD", "date": "2026-12-17", "rates": {"EUR": 0.91, "JPY": 152.5, "CNY": 7.18}})
                raise urllib.error.URLError("unexpected url")

            # First fetch hits network & populates cache
            fc1 = self.gw.fetch_live_weather_for_city("Seattle", cache_dir=cdir, opener=_fake_opener, now=1000.0)
            self.assertIsNotNone(fc1)
            self.assertEqual(len(calls), 2)

            # Second fetch within 30 min (1000 + 600 = 1600) serves from cache without hitting network!
            fc2 = self.gw.fetch_live_weather_for_city("Seattle", cache_dir=cdir, opener=_fake_opener, now=1600.0)
            self.assertEqual(fc2, fc1)
            self.assertEqual(len(calls), 2)

            # Offline / rate-limited fetch after TTL expiry returns None cleanly
            def _offline_opener(_req: Any, timeout: float = 4.0) -> Any:
                raise urllib.error.URLError("offline")

            fc_expired_offline = self.gw.fetch_live_weather_for_city(
                "Seattle", cache_dir=cdir, opener=_offline_opener, now=1000.0 + 1801.0,
            )
            self.assertIsNone(fc_expired_offline)

            # 3. Frankfurter/ECB currency parser (USD & EUR rebase) + 6-hr cache + offline fallback
            eur_base = {"base": "EUR", "rates": {"USD": 1.10, "JPY": 165.0}}
            rebased = self.gw.parse_frankfurter_rates(eur_base)
            assert rebased is not None
            self.assertAlmostEqual(rebased["USD"], 1.0, places=6)
            self.assertAlmostEqual(rebased["EUR"], 1.0 / 1.10, places=6)
            self.assertAlmostEqual(rebased["JPY"], 150.0, places=6)
            # Missing TWD merged cleanly from DEFAULT_CURRENCY_RATES
            self.assertIn("TWD", rebased)
            self.assertIsNone(self.gw.parse_frankfurter_rates({"base": "USD", "rates": {}}))

            calls.clear()
            r1 = self.gw.fetch_live_currency_rates(cache_dir=cdir, opener=_fake_opener, now=2000.0)
            assert r1 is not None
            self.assertAlmostEqual(r1["EUR"], 0.91, places=4)
            self.assertEqual(len(calls), 1)

            # Cache hit within 6 hours (2000 + 3600)
            r2 = self.gw.fetch_live_currency_rates(cache_dir=cdir, opener=_fake_opener, now=5600.0)
            self.assertEqual(r2, r1)
            self.assertEqual(len(calls), 1)

            # Rate-limited HTTP 429 after 6 hours -> returns None seamlessly
            def _rate_limited(_req: Any, timeout: float = 4.0) -> _FakeResp:
                return _FakeResp({"error": "rate limit"}, status=429)

            r_off = self.gw.fetch_live_currency_rates(cache_dir=cdir, opener=_rate_limited, now=2000.0 + 21601.0)
            self.assertIsNone(r_off)


# ---------------------------------------------------------------------------
# Global Quality Contracts: 5-Language i18n, No Gtk.FileDialog, Pure LF
# ---------------------------------------------------------------------------


class TestGlobalContracts(unittest.TestCase):
    MODIFIED_FILES = (
        EXPLORER_DIR / "aero7_explorer.py",
        EXPLORER_DIR / "fs_backend.py",
        EXPLORER_DIR / "explorer_views.py",
        EXPLORER_DIR / "explorer_menus.py",
        EXPLORER_DIR / "i18n.py",
        TASKMGR_DIR / "sys_backend.py",
        TASKMGR_DIR / "aero7_taskmgr.py",
        APPS_DIR / "photoviewer" / "aero7_photoviewer.py",
        APPS_DIR / "notepad" / "aero7_notepad.py",
        APPS_DIR / "snipping" / "aero7_snipping.py",
        APPS_DIR / "gadgets" / "gadgets_core.py",
        APPS_DIR / "gadgets" / "gadget_widgets.py",
        APPS_DIR / "gadgets" / "aero7_gadgets.py",
    )

    def test_pure_unix_lf_and_no_gtk_file_dialog(self) -> None:
        for fp in self.MODIFIED_FILES:
            raw = fp.read_bytes()
            self.assertNotIn(b"\r\n", raw, f"CRLF detected in {fp}")
            text = raw.decode("utf-8")
            self.assertNotIn("Gtk.FileDialog(", text, f"Forbidden Gtk.FileDialog() in {fp}")

    def test_five_language_i18n_parity(self) -> None:
        targets = [
            (EXPLORER_DIR / "i18n.py", "STRINGS", [EXPLORER_DIR]),
            (APPS_DIR / "snipping" / "aero7_snipping.py", "STRINGS", [APPS_DIR, COMMON_DIR]),
            (APPS_DIR / "gadgets" / "gadget_widgets.py", "GADGET_STRINGS", [APPS_DIR, APPS_DIR / "gadgets", COMMON_DIR]),
        ]
        for idx, (fp, attr, extra) in enumerate(targets):
            mod = _load_module(fp, f"_r3_i18n_check_{idx}", extra_sys_paths=extra)
            table = getattr(mod, attr)
            self.assertEqual(set(table.keys()), set(LANGS), f"Missing lang in {fp}")
            en_keys = set(table["en"].keys())
            for lang in LANGS:
                self.assertEqual(set(table[lang].keys()), en_keys, f"Key mismatch for {lang} in {fp}")
                for k, en_val in table["en"].items():
                    en_ph = set(PLACEHOLDER_RE.findall(en_val))
                    loc_ph = set(PLACEHOLDER_RE.findall(table[lang][k]))
                    self.assertEqual(loc_ph, en_ph, f"Placeholder mismatch for {fp} [{lang}][{k}]")


if __name__ == "__main__":
    unittest.main()
