#!/usr/bin/env python3
"""
Phase 4B Comprehensive Regression & Contract Suite:
  - 7 Classic Accessories:
      1. Photo Viewer (`src/apps/photoviewer/`) — multi-page TIFF, Print Pictures layout dialog,
         Win32MenuBarController, Aero7FileDialog, BYOA toolbar sprites.
      2. Calculator (`src/apps/calc/`) — true 32-digit Decimal transcendentals, Mortgage/Lease/Fuel
         worksheets, Win32MenuBarController, Aero7AboutWindowsDialog, optional calc-img sprites.
      3. Notepad (`src/apps/notepad/`) — Win7 Encoding selector in open/save dialogs, single-pass
         &l/&c/&r 3-zone print headers/footers, Win32MenuBarController, Aero7AboutWindowsDialog.
      4. Run Dialog (`src/apps/run/`) — live SHAutoComplete (`suggest_run_completions`), gutterless
         editable Win32ComboBox, Aero7FileDialog, authentic run-icon/uac-shield loader.
      5. Snipping Tool (`src/apps/snipping/`) — aero7-dwm portal IPC capture strategy, Win32
         menubar & split buttons, Aero7FileDialog, 125% DPI SnippingTool.exe sprite loader.
      6. Desktop Gadgets (`src/apps/gadgets/`) — FloatingGadgetWindow AeroDwmWindowController
         wiring + dynamic ALWAYS_ON_TOP, magnetic edge+sibling snap math, Weather & Feed Headlines
         gadgets (stdlib RSS/Atom XML), select_folder_dialog, sidebar.exe chrome & skins loader.
      7. Shutdown Dialog (`src/apps/shutdown/`) — DWM_FLAG_SKIP_TASKBAR wiring, dynamic logind
         CanHibernate probe & action builder preserving default 5-action order.
  - Companion Subproject (`potplayer-linux/`):
      - WAYLAND_PANEL_RESERVE_PX == 50, standard Freedesktop MPRIS2 service, ADR-0001 L5 zero
        Aero7 coupling lock.
  - Cross-cutting Guards:
      - ZERO `Gtk.FileDialog()` occurrences left across ALL 10 native apps (`src/apps/`,
        `src/explorer/`, `src/taskmgr/`).
      - Pure Unix LF (`\\n`) on all Phase 4B source/CSS/test files.
      - Strict 5-language (`en`, `zh-CN`, `zh-TW`, `ja`, `ko`) i18n key + `{placeholder}` parity.

Pure Python standard library `unittest` (zero GTK display server, zero third-party pip deps).
"""

from __future__ import annotations

import ast
import datetime
from decimal import Decimal
import importlib.util
import math
import os
import re
import struct
import sys
import tempfile
import types
import unittest
from pathlib import Path
from typing import Any

REPO_ROOT = Path(__file__).resolve().parents[1]
SRC_DIR = REPO_ROOT / "src"
APPS_DIR = SRC_DIR / "apps"
EXPLORER_DIR = SRC_DIR / "explorer"
TASKMGR_DIR = SRC_DIR / "taskmgr"
POTPLAYER_DIR = REPO_ROOT / "potplayer-linux"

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
            return abs(hash(name)) % 10000

    gtk_mod = types.ModuleType("Gtk")
    for cls_name in (
        "Application", "ApplicationWindow", "Window", "Box", "Overlay", "WindowHandle",
        "Button", "ToggleButton", "CheckButton", "Entry", "Label", "Image", "Frame",
        "Grid", "Stack", "Paned", "ScrolledWindow", "FlowBox", "FlowBoxChild",
        "ListBox", "ListBoxRow", "Popover", "Notebook", "Scale", "Separator",
        "SpinButton", "DropDown", "DrawingArea", "Picture", "ProgressBar", "Expander",
        "Text", "TextView", "TextBuffer", "WindowControls", "Widget",
        "EventControllerKey", "EventControllerFocus", "EventControllerMotion",
        "EventControllerScroll", "GestureClick", "GestureDrag", "DragSource",
        "DropTarget", "CssProvider", "IconTheme", "Adjustment", "StringList",
        "PrintOperation", "PageSetup", "PrintSettings", "ShortcutController",
        "FileFilter", "Calendar", "Fixed", "AspectFrame", "ColorDialog", "FontDialog",
    ):
        setattr(gtk_mod, cls_name, type(cls_name, (_StubObj,), {}))
    for enum_name in (
        "Orientation", "Align", "PolicyType", "SelectionMode", "StackTransitionType",
        "PositionType", "PackType", "ContentFit", "Justification",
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
    gdk_mod.Display = _StubObj  # type: ignore[attr-defined]
    gdk_mod.Texture = _StubObj  # type: ignore[attr-defined]
    gdk_mod.ContentProvider = _StubObj  # type: ignore[attr-defined]
    gdk_mod.Clipboard = _StubObj  # type: ignore[attr-defined]
    gdk_mod.Cursor = _StubObj  # type: ignore[attr-defined]
    gdk_mod.RGBA = _StubObj  # type: ignore[attr-defined]
    gdk_mod.Rectangle = _StubObj  # type: ignore[attr-defined]
    gdk_mod.ModifierType = _StubEnum()  # type: ignore[attr-defined]
    gdk_mod.DragAction = _StubEnum()  # type: ignore[attr-defined]
    gdk_mod.ToplevelState = _StubEnum()  # type: ignore[attr-defined]
    gdk_mod.SurfaceEdge = _StubEnum()  # type: ignore[attr-defined]
    gdk_mod.keyval_to_unicode = lambda kv: 0  # type: ignore[attr-defined]
    for k in (
        "Escape", "Return", "KP_Enter", "BackSpace", "Delete", "Menu", "Tab", "ISO_Left_Tab",
        "Page_Up", "Page_Down", "Home", "End", "space", "plus", "minus", "equal", "0",
        "Left", "Right", "Up", "Down", "Alt_L", "Alt_R", "Control_L", "Control_R",
        "F1", "F2", "F3", "F4", "F5", "F6", "F10", "F11",
        "a", "A", "b", "B", "c", "C", "d", "D", "e", "E", "f", "F", "g", "G",
        "h", "H", "i", "I", "l", "L", "n", "N", "o", "O", "p", "P", "q", "Q",
        "r", "R", "s", "S", "t", "T", "u", "U", "v", "V", "w", "W", "x", "X", "y", "Y", "z", "Z",
    ):
        setattr(gdk_mod, f"KEY_{k}", abs(hash(k)) % 65535 + 1)

    gio_mod = types.ModuleType("Gio")
    for name in (
        "File", "FileMonitor", "Settings", "SettingsSchemaSource",
        "ApplicationCommandLine", "AsyncResult", "AppInfo", "VolumeMonitor",
        "DBusConnection", "DBusInterfaceInfo", "DBusMethodInvocation",
        "DBusNodeInfo", "ListStore", "DBusProxy", "Cancellable", "SimpleAction",
    ):
        setattr(gio_mod, name, _StubObj)
    for ename in (
        "ApplicationFlags", "FileMonitorFlags", "FileQueryInfoFlags",
        "FileCopyFlags", "MountUnmountFlags", "FileType", "DBusCallFlags",
        "BusType", "DBusProxyFlags",
    ):
        setattr(gio_mod, ename, _StubEnum())
    gio_mod.bus_get_sync = lambda *_a, **_kw: _StubObj()  # type: ignore[attr-defined]

    glib_mod = types.ModuleType("GLib")
    glib_mod.PRIORITY_DEFAULT = 0  # type: ignore[attr-defined]
    glib_mod.SOURCE_REMOVE = False  # type: ignore[attr-defined]
    glib_mod.SOURCE_CONTINUE = True  # type: ignore[attr-defined]
    glib_mod.Bytes = _StubObj  # type: ignore[attr-defined]
    glib_mod.Variant = _StubObj  # type: ignore[attr-defined]
    glib_mod.VariantType = _StubObj  # type: ignore[attr-defined]
    glib_mod.Error = Exception  # type: ignore[attr-defined]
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
    pango_mod.SCALE = 1024  # type: ignore[attr-defined]

    pangocairo_mod = types.ModuleType("PangoCairo")
    pangocairo_mod.create_layout = lambda *_a: _StubObj()  # type: ignore[attr-defined]
    pangocairo_mod.show_layout = lambda *_a: None  # type: ignore[attr-defined]

    gobject_mod = types.ModuleType("GObject")
    gobject_mod.Object = _StubObj  # type: ignore[attr-defined]
    gobject_mod.SignalFlags = _StubEnum()  # type: ignore[attr-defined]

    pixbuf_mod = types.ModuleType("GdkPixbuf")
    pixbuf_mod.Pixbuf = _StubObj  # type: ignore[attr-defined]
    pixbuf_mod.PixbufLoader = _StubObj  # type: ignore[attr-defined]
    pixbuf_mod.PixbufAnimation = _StubObj  # type: ignore[attr-defined]
    pixbuf_mod.Colorspace = _StubEnum()  # type: ignore[attr-defined]
    pixbuf_mod.InterpType = _StubEnum()  # type: ignore[attr-defined]

    gi_repo = types.ModuleType("gi.repository")
    gi_repo.Gtk = gtk_mod  # type: ignore[attr-defined]
    gi_repo.Gdk = gdk_mod  # type: ignore[attr-defined]
    gi_repo.Gio = gio_mod  # type: ignore[attr-defined]
    gi_repo.GLib = glib_mod  # type: ignore[attr-defined]
    gi_repo.Pango = pango_mod  # type: ignore[attr-defined]
    gi_repo.PangoCairo = pangocairo_mod  # type: ignore[attr-defined]
    gi_repo.GObject = gobject_mod  # type: ignore[attr-defined]
    gi_repo.GdkPixbuf = pixbuf_mod  # type: ignore[attr-defined]

    gi_mod = types.ModuleType("gi")
    gi_mod.require_version = lambda *_a, **_kw: None  # type: ignore[attr-defined]
    gi_mod.repository = gi_repo  # type: ignore[attr-defined]

    cairo_mod = types.ModuleType("cairo")
    cairo_mod.FORMAT_ARGB32 = 0  # type: ignore[attr-defined]
    cairo_mod.ImageSurface = _StubObj  # type: ignore[attr-defined]
    cairo_mod.Context = _StubObj  # type: ignore[attr-defined]
    cairo_mod.LinearGradient = _StubObj  # type: ignore[attr-defined]
    cairo_mod.RadialGradient = _StubObj  # type: ignore[attr-defined]
    cairo_mod.LINE_CAP_ROUND = 1  # type: ignore[attr-defined]
    cairo_mod.LINE_JOIN_ROUND = 1  # type: ignore[attr-defined]
    cairo_mod.OPERATOR_CLEAR = 0  # type: ignore[attr-defined]
    cairo_mod.OPERATOR_OVER = 2  # type: ignore[attr-defined]
    cairo_mod.FONT_SLANT_NORMAL = 0  # type: ignore[attr-defined]
    cairo_mod.FONT_WEIGHT_NORMAL = 0  # type: ignore[attr-defined]
    cairo_mod.FONT_WEIGHT_BOLD = 1  # type: ignore[attr-defined]

    return {
        "gi": gi_mod,
        "gi.repository": gi_repo,
        "gi.repository.Gtk": gtk_mod,
        "gi.repository.Gdk": gdk_mod,
        "gi.repository.Gio": gio_mod,
        "gi.repository.GLib": glib_mod,
        "gi.repository.Pango": pango_mod,
        "gi.repository.PangoCairo": pangocairo_mod,
        "gi.repository.GObject": gobject_mod,
        "gi.repository.GdkPixbuf": pixbuf_mod,
        "cairo": cairo_mod,
    }


def _import_with_stubs(mod_name: str, file_path: Path, extra_sys_paths: tuple[Path, ...] = ()) -> Any:
    """Import a GTK4 module headlessly with stubbed gi/cairo, cleanly restoring sys.modules."""
    stubs = _make_gi_cairo_stubs()
    saved_modules: dict[str, Any] = {}
    for k, v in stubs.items():
        saved_modules[k] = sys.modules.get(k)
        sys.modules[k] = v

    added_paths: list[str] = []
    for p in (APPS_DIR, file_path.parent, *extra_sys_paths):
        ps = str(p)
        if ps not in sys.path:
            sys.path.insert(0, ps)
            added_paths.append(ps)

    try:
        spec = importlib.util.spec_from_file_location(mod_name, file_path)
        assert spec and spec.loader
        mod = importlib.util.module_from_spec(spec)
        sys.modules[mod_name] = mod
        spec.loader.exec_module(mod)
        return mod
    finally:
        for k, prev in saved_modules.items():
            if prev is None:
                sys.modules.pop(k, None)
            else:
                sys.modules[k] = prev
        for ps in added_paths:
            try:
                sys.path.remove(ps)
            except ValueError:
                pass


def _build_synthetic_multipage_tiff(pages: list[tuple[int, int]], *, endian: str = "<") -> bytes:
    """Construct a valid minimal multi-page uncompressed RGB TIFF byte stream."""
    magic = b"II" if endian == "<" else b"MM"
    # Header: 8 bytes -> first IFD immediately after pixel data
    pixel_chunks: list[bytes] = []
    pixel_offsets: list[int] = []
    cur = 8
    for idx, (w, h) in enumerate(pages):
        pixel_offsets.append(cur)
        rgb = bytes([(idx * 53 + x) % 256 for x in range(w * h * 3)])
        pixel_chunks.append(rgb)
        cur += len(rgb)
        if cur % 2 == 1:
            pixel_chunks.append(b"\x00")
            cur += 1

    # Each IFD has 7 entries (2 + 7*12 + 4 = 90 bytes) + 6 bytes BitsPerSample payload = 96 bytes
    ifd_offsets: list[int] = []
    for idx in range(len(pages)):
        ifd_offsets.append(cur + idx * 96)

    out = bytearray()
    out += magic + struct.pack(endian + "HI", 42, ifd_offsets[0])
    for chunk in pixel_chunks:
        out += chunk

    for idx, (w, h) in enumerate(pages):
        base = ifd_offsets[idx]
        bps_off = base + 2 + 7 * 12 + 4
        next_ifd = ifd_offsets[idx + 1] if idx + 1 < len(pages) else 0
        strip_bytes = w * h * 3
        entries = [
            (256, 4, 1, w),                  # ImageWidth
            (257, 4, 1, h),                  # ImageLength
            (258, 3, 3, bps_off),            # BitsPerSample -> 3x SHORT (8,8,8)
            (259, 3, 1, 1),                  # Compression = None
            (262, 3, 1, 2),                  # Photometric = RGB
            (273, 4, 1, pixel_offsets[idx]), # StripOffsets
            (279, 4, 1, strip_bytes),        # StripByteCounts
        ]
        out += struct.pack(endian + "H", len(entries))
        for tag, ftype, count, val in entries:
            if ftype == 3 and count == 1:
                raw_val = struct.pack(endian + "H", val) + b"\x00\x00"
                out += struct.pack(endian + "HHI", tag, ftype, count) + raw_val
            else:
                out += struct.pack(endian + "HHII", tag, ftype, count, val)
        out += struct.pack(endian + "I", next_ifd)
        out += struct.pack(endian + "HHH", 8, 8, 8)
    return bytes(out)


def _check_i18n_table_parity(tc: unittest.TestCase, table: dict[str, dict[str, str]], label: str) -> None:
    tc.assertEqual(set(table.keys()), set(LANGS), f"{label}: missing/extra languages")
    en_keys = set(table["en"].keys())
    for lang in LANGS[1:]:
        lang_keys = set(table[lang].keys())
        tc.assertEqual(lang_keys, en_keys, f"{label} [{lang}]: key mismatch vs en")
        for k in en_keys:
            en_ph = set(PLACEHOLDER_RE.findall(str(table["en"][k])))
            ln_ph = set(PLACEHOLDER_RE.findall(str(table[lang][k])))
            tc.assertEqual(ln_ph, en_ph, f"{label} [{lang}].{k}: placeholder mismatch {ln_ph} vs {en_ph}")


class TestPhase4BCrossCuttingGuards(unittest.TestCase):
    """Cross-cutting repository-wide guards for Phase 4B deliverables."""

    def test_zero_gtk_file_dialog_across_all_10_native_apps(self) -> None:
        """0 `Gtk.FileDialog()` occurrences left across ALL 10 native apps."""
        offenders: list[str] = []
        for root in (APPS_DIR, EXPLORER_DIR, TASKMGR_DIR):
            for py in sorted(root.rglob("*.py")):
                text = py.read_text(encoding="utf-8")
                tree = ast.parse(text, filename=str(py))
                for node in ast.walk(tree):
                    if isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute):
                        if node.func.attr == "FileDialog":
                            offenders.append(f"{py.relative_to(REPO_ROOT)}:{node.lineno}")
                    if isinstance(node, ast.Attribute) and node.attr == "FileDialog":
                        # Also catch attribute references like `Gtk.FileDialog`
                        if isinstance(node.value, ast.Name) and node.value.id == "Gtk":
                            offenders.append(f"{py.relative_to(REPO_ROOT)}:{node.lineno}")
        self.assertEqual(offenders, [], f"Residual Gtk.FileDialog references found: {offenders}")

    def test_unix_lf_on_all_phase4b_files(self) -> None:
        targets = [
            APPS_DIR / "photoviewer" / "aero7_photoviewer.py",
            APPS_DIR / "photoviewer" / "photoviewer.css",
            APPS_DIR / "calc" / "aero7_calc.py",
            APPS_DIR / "calc" / "calc.css",
            APPS_DIR / "notepad" / "aero7_notepad.py",
            APPS_DIR / "run" / "aero7_run.py",
            APPS_DIR / "snipping" / "aero7_snipping.py",
            APPS_DIR / "gadgets" / "gadgets_core.py",
            APPS_DIR / "gadgets" / "gadget_widgets.py",
            APPS_DIR / "gadgets" / "aero7_gadgets.py",
            APPS_DIR / "gadgets" / "gadgets.css",
            APPS_DIR / "shutdown" / "aero7_shutdown.py",
            POTPLAYER_DIR / "src" / "potplayer" / "core" / "window_sizing.py",
            POTPLAYER_DIR / "src" / "potplayer" / "core" / "mpris_service.py",
            POTPLAYER_DIR / "src" / "potplayer" / "ui" / "main_window.py",
            POTPLAYER_DIR / "tests" / "test_window_sizing.py",
            POTPLAYER_DIR / "tests" / "test_mpris_service.py",
            Path(__file__),
        ]
        crlf_files = [
            str(p.relative_to(REPO_ROOT))
            for p in targets
            if b"\r\n" in p.read_bytes()
        ]
        self.assertEqual(crlf_files, [], f"CRLF found in Phase 4B files: {crlf_files}")


class TestPhase4BPhotoViewer(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.pv_path = APPS_DIR / "photoviewer" / "aero7_photoviewer.py"
        cls.pv = _import_with_stubs("phase4b_photoviewer", cls.pv_path)
        cls.src = cls.pv_path.read_text(encoding="utf-8")

    def test_multipage_tiff_inspect_count_and_extract_both_endians(self) -> None:
        for endian in ("<", ">"):
            raw = _build_synthetic_multipage_tiff([(4, 3), (6, 5), (2, 2)], endian=endian)
            with tempfile.NamedTemporaryFile(suffix=".tif", delete=False) as tf:
                tf.write(raw)
                tmp_path = Path(tf.name)
            try:
                pages = self.pv.inspect_tiff_pages(tmp_path)
                self.assertEqual(len(pages), 3)
                self.assertEqual(self.pv.count_tiff_pages(tmp_path), 3)
                self.assertTrue(all(isinstance(off, int) and off > 0 for off in pages))
                self.assertEqual(len(set(pages)), 3)

                for idx in range(3):
                    single = self.pv.extract_tiff_page_bytes(raw, idx)
                    self.assertIsNotNone(single)
                    # Extracted single-page TIFF has a valid header and starts at IFD idx
                    sub_pages = self.pv.inspect_tiff_pages(single)
                    self.assertEqual(len(sub_pages), 1)
                    self.assertEqual(sub_pages[0], pages[idx])
            finally:
                tmp_path.unlink(missing_ok=True)

    def test_print_pictures_layouts_and_geometry(self) -> None:
        ids = [lid for lid, *_ in self.pv.PRINT_LAYOUTS]
        self.assertEqual(ids, ["full_page", "10x15", "13x18", "wallet", "contact_sheet"])
        expected_counts = {"full_page": 1, "10x15": 2, "13x18": 2, "wallet": 9, "contact_sheet": 35}
        for lid, want in expected_counts.items():
            rects = self.pv.compute_print_layout_rects(lid, 595.0, 842.0, 1600.0, 1200.0, margin_ratio=0.04)
            self.assertEqual(len(rects), want, f"Layout {lid} slot count mismatch")
            mx = 595.0 * 0.04 - 0.5
            my = 842.0 * 0.04 - 0.5
            for x, y, w, h in rects:
                self.assertGreaterEqual(x, mx)
                self.assertGreaterEqual(y, my)
                self.assertGreater(w, 0.0)
                self.assertGreater(h, 0.0)
                self.assertLessEqual(x + w, 595.0 - mx)
                self.assertLessEqual(y + h, 842.0 - my)

    def test_menubar_controller_sprites_and_i18n(self) -> None:
        self.assertIn("Win32MenuBarController", self.src)
        self.assertIn("open_file_dialog(", self.src)
        self.assertIn("save_file_dialog(", self.src)
        sprites = self.pv.load_pv_chrome_sprites()
        self.assertTrue(
            {"wing_left", "wing_right", "wing_mid", "orb_collar"}.issubset(set(sprites.keys()))
        )
        _check_i18n_table_parity(self, self.pv.STRINGS, "photoviewer.STRINGS")


class TestPhase4BCalculator(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.calc_path = APPS_DIR / "calc" / "aero7_calc.py"
        cls.calc = _import_with_stubs("phase4b_calc", cls.calc_path)
        cls.src = cls.calc_path.read_text(encoding="utf-8")

    def test_32_digit_decimal_transcendentals_exceed_ieee_float_precision(self) -> None:
        # True 32+ digit constants for verification (far beyond IEEE-754 64-bit float ~15.95 digits)
        ref_sin_1 = Decimal("0.84147098480789650665250232163030")
        ref_cos_1 = Decimal("0.54030230586813971740093660744298")
        ref_exp_1 = Decimal("2.71828182845904523536028747135266")
        ref_ln_2 = Decimal("0.69314718055994530941723212145818")
        ref_atan_1 = Decimal("0.78539816339744830961566084581988")  # pi / 4
        ref_log10_2 = Decimal("0.30102999566398119521373889472449")
        tol = Decimal("1e-30")
        ctx = self.calc._TRIG_CTX

        self.assertLess(ctx.subtract(self.calc.dec_sin(Decimal("1")), ref_sin_1).copy_abs(), tol)
        self.assertLess(ctx.subtract(self.calc.dec_cos(Decimal("1")), ref_cos_1).copy_abs(), tol)
        self.assertLess(ctx.subtract(self.calc.dec_exp(Decimal("1")), ref_exp_1).copy_abs(), tol)
        self.assertLess(ctx.subtract(self.calc.dec_ln(Decimal("2")), ref_ln_2).copy_abs(), tol)
        self.assertLess(ctx.subtract(self.calc.dec_atan(Decimal("1")), ref_atan_1).copy_abs(), tol)
        self.assertLess(ctx.subtract(self.calc.dec_log10(Decimal("2")), ref_log10_2).copy_abs(), tol)
        # Round-trip identities at 30+ digits
        self.assertLess(
            ctx.subtract(self.calc.dec_asin(self.calc.dec_sin(Decimal("0.5"))), Decimal("0.5")).copy_abs(),
            tol,
        )
        self.assertLess(
            ctx.subtract(self.calc.dec_acos(self.calc.dec_cos(Decimal("0.7"))), Decimal("0.7")).copy_abs(),
            tol,
        )
        self.assertLess(
            ctx.subtract(self.calc.dec_tan(Decimal("1")), ctx.divide(ref_sin_1, ref_cos_1)).copy_abs(),
            tol,
        )
        self.assertLess(
            ctx.subtract(self.calc.dec_pow(Decimal("2"), Decimal("0.5")), ctx.sqrt(Decimal("2"))).copy_abs(),
            tol,
        )

        # Engine integration across angle modes (deg / rad / grad)
        eng = self.calc.CalcEngine()
        eng.angle_mode = "deg"
        eng.input_digit("3")
        eng.input_digit("0")
        eng.apply_unary("sin")
        self.assertEqual(eng.current_dec, Decimal("0.5"))

        eng.clear_all()
        eng.angle_mode = "grad"
        eng.input_digit("1")
        eng.input_digit("0")
        eng.input_digit("0")
        eng.apply_unary("sin")
        self.assertEqual(eng.current_dec, Decimal("1"))

        eng.clear_all()
        eng.angle_mode = "rad"
        eng.input_digit("1")
        eng.apply_unary("sin")
        self.assertLess(ctx.subtract(eng.current_dec, ref_sin_1).copy_abs(), tol)

    def test_worksheets_mortgage_lease_and_fuel_math(self) -> None:
        for panel in ("mortgage", "lease", "fuel_mpg", "fuel_l100"):
            self.assertIn(panel, self.calc.VALID_PANELS)

        # Mortgage: $300,000 purchase, $60,000 down => $240,000 loan, 30 yrs @ 6.0% APR
        # Exact monthly payment = $1,438.92
        pmt = self.calc.calc_mortgage_payment(
            purchase_price=Decimal("300000"),
            down_payment=Decimal("60000"),
            term_years=Decimal("30"),
            annual_rate_pct=Decimal("6"),
        )
        self.assertEqual(pmt["principal"], Decimal("240000.00"))
        self.assertEqual(pmt["monthly_payment"], Decimal("1438.92"))
        self.assertGreater(pmt["total_interest"], Decimal("270000.00"))

        # 0% APR mortgage
        pmt_zero = self.calc.calc_mortgage_payment(
            purchase_price=Decimal("120000"),
            down_payment=Decimal("0"),
            term_years=Decimal("10"),
            annual_rate_pct=Decimal("0"),
        )
        self.assertEqual(pmt_zero["monthly_payment"], Decimal("1000.00"))
        self.assertEqual(pmt_zero["total_interest"], Decimal("0.00"))

        # Vehicle lease: $35,000 value, $20,000 residual, 36 months, 4.8% APR, $500 fees
        lease = self.calc.calc_vehicle_lease(
            lease_value=Decimal("35000"),
            residual_value=Decimal("20000"),
            lease_period_months=Decimal("36"),
            annual_rate_pct=Decimal("4.8"),
            fees=Decimal("500"),
        )
        # depreciation = 15500 / 36 = 430.56, finance = 55500 * 0.002 = 111.00 => 541.56
        self.assertEqual(lease["depreciation_monthly"], Decimal("430.56"))
        self.assertEqual(lease["finance_monthly"], Decimal("111.00"))
        self.assertEqual(lease["monthly_payment"], Decimal("541.56"))

        # Fuel economy (mpg & L/100km)
        mpg = self.calc.calc_fuel_economy(distance=Decimal("320"), fuel_used=Decimal("10"), mode="mpg")
        self.assertEqual(mpg, Decimal("32"))
        l100 = self.calc.calc_fuel_economy(distance=Decimal("500"), fuel_used=Decimal("35"), mode="l100")
        self.assertEqual(l100, Decimal("7"))

    def test_menubar_about_assets_and_i18n(self) -> None:
        self.assertIn("Win32MenuBarController", self.src)
        self.assertIn("show_about_windows_dialog", self.src)
        self.assertIsNone(self.calc.find_calc_asset("definitely-nonexistent.png"))
        assets = self.calc.load_calc_assets()
        self.assertIsInstance(assets, dict)
        _check_i18n_table_parity(self, self.calc.STRINGS, "calc.STRINGS")


class TestPhase4BNotepad(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.np_path = APPS_DIR / "notepad" / "aero7_notepad.py"
        cls.np = _import_with_stubs("phase4b_notepad", cls.np_path)
        cls.src = cls.np_path.read_text(encoding="utf-8")

    def test_print_header_footer_three_zones_and_single_pass(self) -> None:
        dt = datetime.datetime(2026, 12, 17, 9, 30, 0)
        # Default center zone when no alignment token is given
        z_def = self.np.parse_print_header_footer_zones("&f", doc_name="notes.txt", page_num=3, now=dt)
        self.assertEqual(z_def, ("", "notes.txt", ""))

        # Full 3-zone Win7 syntax: &l / &c / &r + && literal ampersand
        z_all = self.np.parse_print_header_footer_zones(
            "&l&f &t&cPage &p&rR&D && &d",
            doc_name="report&p.txt",
            page_num=4,
            now=dt,
        )
        # Note: `&p` inside filename MUST NOT be re-expanded!
        self.assertEqual(z_all[0], "report&p.txt 09:30")
        self.assertEqual(z_all[1], "Page 4")
        self.assertEqual(z_all[2], "R2026-12-17 & 2026-12-17")

        # Legacy `_expand_print_tokens` still returns joined string
        joined = self.np.Aero7NotepadWindow._expand_print_tokens(
            "&lLeft&cPage &p&r&f", doc_name="doc.txt", page_num=2, now=dt
        )
        self.assertIn("Left", joined)
        self.assertIn("Page 2", joined)
        self.assertIn("doc.txt", joined)

    def test_encoding_selector_options_and_roundtrip(self) -> None:
        labels = [lbl for _enc, lbl in self.np.DIALOG_ENCODING_OPTIONS]
        self.assertEqual(labels, ["UTF-8", "UTF-8 with BOM", "UTF-16 LE", "UTF-16 BE", "ANSI / Latin-1"])
        sample = "Hello Win7 — 中文测试"
        for enc_id in ("UTF-8", "UTF-8-BOM", "UTF-16 LE", "UTF-16 BE"):
            raw, _ = self.np.encode_text(sample, enc_id)
            decoded, used = self.np.decode_with_encoding(raw, enc_id)
            self.assertEqual(decoded, sample)
            self.assertEqual(used, enc_id)

        latin_raw, _ = self.np.encode_text("Caf\u00e9", "Latin-1")
        dec_l, used_l = self.np.decode_with_encoding(latin_raw, "Latin-1")
        self.assertEqual(dec_l, "Caf\u00e9")
        self.assertEqual(used_l, "Latin-1")

    def test_menubar_about_dialogs_and_i18n(self) -> None:
        self.assertIn("Win32MenuBarController", self.src)
        self.assertIn("show_about_windows_dialog", self.src)
        self.assertIn("open_file_dialog(", self.src)
        self.assertIn("save_file_dialog(", self.src)
        _check_i18n_table_parity(self, self.np.STRINGS, "notepad.STRINGS")


class TestPhase4BRunDialog(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.run_path = APPS_DIR / "run" / "aero7_run.py"
        cls.run_mod = _import_with_stubs("phase4b_run", cls.run_path)
        cls.src = cls.run_path.read_text(encoding="utf-8")

    def test_suggest_run_completions_history_aliases_path_and_filesystem(self) -> None:
        history = ["notepad /etc/hosts", "calc", "control"]
        # Prefix matches history first, then built-in aliases / PATH commands
        res = self.run_mod.suggest_run_completions(
            "no",
            history,
            path_commands=("node", "nohup", "notepad"),
            include_filesystem=False,
        )
        self.assertTrue(len(res) >= 2)
        self.assertEqual(res[0], "notepad /etc/hosts")
        self.assertIn("notepad", res)
        self.assertIn("node", res)

        # Filesystem path completion inside a real temporary directory
        with tempfile.TemporaryDirectory() as td:
            (Path(td) / "alpha_tool.sh").write_text("#!/bin/sh\n", encoding="utf-8")
            (Path(td) / "alpha_dir").mkdir()
            (Path(td) / "beta.txt").write_text("x", encoding="utf-8")
            prefix = os.path.join(td, "alpha")
            fs_res = self.run_mod.suggest_run_completions(
                prefix, [], path_commands=(), aliases=(), include_filesystem=True
            )
            self.assertTrue(any(r.endswith("alpha_tool.sh") for r in fs_res), fs_res)
            self.assertTrue(any("alpha_dir" in r for r in fs_res), fs_res)
            self.assertFalse(any("beta.txt" in r for r in fs_res), fs_res)

    def test_gutterless_combobox_open_dialog_assets_and_i18n(self) -> None:
        self.assertIn("Win32ComboBox(", self.src)
        self.assertIn("editable=True", self.src)
        self.assertIn("open_file_dialog(", self.src)
        self.assertNotIn("system-run-symbolic", self.src)
        # Clean fallback when absent
        self.assertIsNone(self.run_mod.find_run_ui_asset("nonexistent-icon.png"))
        _check_i18n_table_parity(self, self.run_mod.RUN_STRINGS, "run.RUN_STRINGS")


class TestPhase4BSnippingTool(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.snip_path = APPS_DIR / "snipping" / "aero7_snipping.py"
        cls.snip = _import_with_stubs("phase4b_snipping", cls.snip_path)
        cls.src = cls.snip_path.read_text(encoding="utf-8")

    def test_dwm_capture_strategy_and_offline_ipc(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            self.assertTrue(self.snip.is_aero7_dwm_session({"XDG_CURRENT_DESKTOP": "Aero7DWM"}))
            self.assertFalse(self.snip.is_aero7_dwm_session({"XDG_CURRENT_DESKTOP": "GNOME"}))

            # Under Aero7DWM -> aero7_dwm_ipc + Win7 frosted red-bordered overlay for Window/Rect/Freeform
            s_win_dwm = self.snip.resolve_capture_strategy("window", dwm_active=True)
            self.assertEqual(s_win_dwm["backend"], "aero7_dwm_ipc")
            self.assertFalse(s_win_dwm["portal_interactive"])
            self.assertTrue(s_win_dwm["use_win7_overlay"])

            s_rect_dwm = self.snip.resolve_capture_strategy("rect", dwm_active=True)
            self.assertEqual(s_rect_dwm["backend"], "aero7_dwm_ipc")
            self.assertTrue(s_rect_dwm["use_win7_overlay"])

            s_fs_dwm = self.snip.resolve_capture_strategy("fullscreen", dwm_active=True)
            self.assertEqual(s_fs_dwm["backend"], "aero7_dwm_ipc")
            self.assertFalse(s_fs_dwm["use_win7_overlay"])

            # Standard GNOME -> xdg_portal (interactive for window, overlay for rect/freeform)
            s_win_gnome = self.snip.resolve_capture_strategy("window", dwm_active=False)
            self.assertEqual(s_win_gnome["backend"], "xdg_portal")
            self.assertTrue(s_win_gnome["portal_interactive"])
            s_rect_gnome = self.snip.resolve_capture_strategy("rect", dwm_active=False)
            self.assertEqual(s_rect_gnome["backend"], "xdg_portal")
            self.assertFalse(s_rect_gnome["portal_interactive"])
            self.assertTrue(s_rect_gnome["use_win7_overlay"])

            # Missing socket capture fails gracefully without raising
            res = self.snip.capture_frame_via_dwm_portal(socket_path=Path(td) / "no-such.sock")
            self.assertIsNone(res)

    def test_sprites_split_buttons_menubar_and_i18n(self) -> None:
        self.assertTrue(
            {"new", "cancel", "options", "save", "copy", "email", "pen", "highlighter", "eraser"}.issubset(
                set(self.snip.SNIP_SPRITE_FILES.keys())
            )
        )
        self.assertIsNone(self.snip.find_snip_sprite("nonexistent_kind"))
        # make_snip_toolbar_icon falls back gracefully to Cairo glyph when sprite absent
        widget = self.snip.make_snip_toolbar_icon("new", 18, 18)
        self.assertIsNotNone(widget)
        self.assertIn("Win32MenuBarController", self.src)
        self.assertIn("Win32SplitButton", self.src)
        self.assertIn("save_file_dialog(", self.src)
        self.assertIn("open_file_dialog(", self.src)
        _check_i18n_table_parity(self, self.snip.STRINGS, "snipping.STRINGS")


class TestPhase4BGadgets(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.core_path = APPS_DIR / "gadgets" / "gadgets_core.py"
        cls.widgets_path = APPS_DIR / "gadgets" / "gadget_widgets.py"
        cls.app_path = APPS_DIR / "gadgets" / "aero7_gadgets.py"
        cls.core = _import_with_stubs("gadgets_core", cls.core_path)
        cls.widgets = _import_with_stubs("gadget_widgets", cls.widgets_path)
        cls.widgets_src = cls.widgets_path.read_text(encoding="utf-8")
        cls.app_src = cls.app_path.read_text(encoding="utf-8")

    def test_magnetic_edge_and_sibling_snap_math(self) -> None:
        work = (0, 0, 2560, 1390)
        # Snap to right & top work-area edges within 14px threshold
        self.assertEqual(
            self.core.snap_gadget_position(2560 - 160 - 9, 8, 160, 160, work, threshold=14),
            (2560 - 160, 0),
        )
        # Snap to left & bottom edges
        self.assertEqual(
            self.core.snap_gadget_position(11, 1390 - 160 - 12, 160, 160, work, threshold=14),
            (0, 1390 - 160),
        )
        # No snap when outside threshold
        self.assertEqual(
            self.core.snap_gadget_position(300, 400, 160, 160, work, threshold=14),
            (300, 400),
        )
        # Snap directly below a sibling gadget & align left edge
        siblings = [(2380, 32, 160, 160)]
        self.assertEqual(
            self.core.snap_gadget_position(2388, 198, 160, 160, work, siblings=siblings, threshold=14),
            (2380, 192),
        )
        # Snap directly to the left of a sibling gadget
        self.assertEqual(
            self.core.snap_gadget_position(2212, 36, 160, 160, work, siblings=siblings, threshold=14),
            (2220, 32),
        )

    def test_weather_and_feeds_gadgets_and_rss_atom_parser(self) -> None:
        self.assertIn("weather", self.core.GADGET_ORDER)
        self.assertIn("feeds", self.core.GADGET_ORDER)
        self.assertEqual(self.core.format_weather_temp(22, "C"), "22°C")
        self.assertEqual(self.core.format_weather_temp(0, "F"), "32°F")
        self.assertEqual(self.core.format_weather_temp(20, "F"), "68°F")
        self.assertGreaterEqual(len(self.core.DEFAULT_WEATHER_PRESETS), 3)
        self.assertGreaterEqual(len(self.core.DEFAULT_WEATHER_FORECAST), 3)

        rss_xml = """<?xml version="1.0" encoding="UTF-8"?>
        <rss version="2.0"><channel><title>Aero7 News</title>
          <item><title>First Headline</title><link>https://example.com/1</link><pubDate>Mon</pubDate></item>
          <item><title>Second Headline</title><link>https://example.com/2</link><pubDate>Tue</pubDate></item>
        </channel></rss>"""
        rss_items = self.core.parse_rss_feed_xml(rss_xml)
        self.assertEqual(len(rss_items), 2)
        self.assertEqual(rss_items[0]["title"], "First Headline")
        self.assertEqual(rss_items[0]["source"], "Aero7 News")

        atom_xml = """<?xml version="1.0" encoding="utf-8"?>
        <feed xmlns="http://www.w3.org/2005/Atom">
          <title>Atom Feed</title>
          <entry>
            <title>Atom Entry 1</title>
            <link href="https://example.com/atom1"/>
            <updated>2026-12-17</updated>
          </entry>
        </feed>"""
        atom_items = self.core.parse_rss_feed_xml(atom_xml)
        self.assertEqual(len(atom_items), 1)
        self.assertEqual(atom_items[0]["title"], "Atom Entry 1")
        self.assertEqual(atom_items[0]["link"], "https://example.com/atom1")

        # Malformed XML returns empty list without crashing
        self.assertEqual(self.core.parse_rss_feed_xml("<not-valid-xml"), [])

    def test_floating_window_dwm_bridge_chrome_skins_and_i18n(self) -> None:
        self.assertIn("AeroDwmWindowController", self.widgets_src)
        self.assertIn("DWM_FLAG_SKIP_TASKBAR", self.widgets_src)
        self.assertIn("DWM_FLAG_DISABLE_PEEK", self.widgets_src)
        self.assertIn("DWM_FLAG_ALWAYS_ON_TOP", self.widgets_src)
        self.assertIn("select_folder_dialog(", self.widgets_src)
        self.assertIn("snap_gadget_position(", self.widgets_src)
        self.assertIsNone(self.widgets.find_gadget_chrome_asset("nonexistent.png"))
        self.assertIsInstance(self.widgets.discover_gadget_skins(), list)
        self.assertIn('"weather"', self.app_src)
        self.assertIn('"feeds"', self.app_src)
        _check_i18n_table_parity(self, self.widgets.GADGET_STRINGS, "gadgets.GADGET_STRINGS")


class TestPhase4BShutdownDialog(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.sd_path = APPS_DIR / "shutdown" / "aero7_shutdown.py"
        cls.sd = _import_with_stubs("phase4b_shutdown", cls.sd_path)
        cls.src = cls.sd_path.read_text(encoding="utf-8")

    def test_dwm_skip_taskbar_and_dynamic_hibernate_probe(self) -> None:
        # Preserve default 5-action ACTIONS order required by existing tests
        self.assertEqual(
            self.sd.ACTIONS,
            ("switch-user", "logout", "restart", "sleep", "shutdown"),
        )
        self.assertIn('dialog_kwargs["dwm_window_flags"] = DWM_FLAG_SKIP_TASKBAR', self.src)

        # Dynamic hibernate probe (injected probe_fn, no systemd needed on Windows)
        self.assertTrue(self.sd.probe_can_hibernate(use_cache=False, probe_fn=lambda: "yes"))
        self.assertTrue(self.sd.probe_can_hibernate(use_cache=False, probe_fn=lambda: "challenge"))
        self.assertFalse(self.sd.probe_can_hibernate(use_cache=False, probe_fn=lambda: "no"))
        self.assertFalse(self.sd.probe_can_hibernate(use_cache=False, probe_fn=lambda: "na"))

        # Action list dynamically inserts hibernate right after sleep when supported
        self.assertEqual(
            self.sd.build_available_actions(can_hibernate=False),
            self.sd.ACTIONS,
        )
        self.assertEqual(
            self.sd.build_available_actions(can_hibernate=True),
            ("switch-user", "logout", "restart", "sleep", "hibernate", "shutdown"),
        )

        plan = self.sd.describe_action_plan("hibernate")
        self.assertTrue(any("Hibernate" in step for step in plan), plan)
        res = self.sd.execute_power_action("hibernate", dry_run=True)
        self.assertTrue(res.ok)
        self.assertTrue(res.dry_run)
        self.assertEqual(res.action, "hibernate")
        _check_i18n_table_parity(self, self.sd.SHUTDOWN_STRINGS, "shutdown.SHUTDOWN_STRINGS")


class TestPhase4BPotPlayerCompanion(unittest.TestCase):
    def test_wayland_panel_reserve_50px_and_mpris_and_zero_aero7_coupling(self) -> None:
        pot_src = str(POTPLAYER_DIR / "src")
        added = False
        if pot_src not in sys.path:
            sys.path.insert(0, pot_src)
            added = True
        try:
            from potplayer.core.window_sizing import WAYLAND_PANEL_RESERVE_PX
            from potplayer.core.mpris_service import (
                MPRIS_OBJECT_PATH,
                MprisPlaybackState,
                MprisService,
                build_mpris_metadata,
            )

            self.assertEqual(WAYLAND_PANEL_RESERVE_PX, 50)
            self.assertEqual(MPRIS_OBJECT_PATH, "/org/mpris/MediaPlayer2")

            svc = MprisService()
            diff = svc.update_state(playback_status="Paused", title="Clip", duration_sec=60.0)
            self.assertEqual(diff["PlaybackStatus"], "Paused")
            self.assertEqual(build_mpris_metadata(svc.state)["xesam:title"], "Clip")
        finally:
            if added:
                sys.path.remove(pot_src)

        # MainWindow wires MprisService
        mw_src = (POTPLAYER_DIR / "src" / "potplayer" / "ui" / "main_window.py").read_text(encoding="utf-8")
        self.assertIn("MprisService", mw_src)
        self.assertIn("self._mpris.start()", mw_src)
        self.assertIn("self._mpris.stop()", mw_src)

        # ADR-0001 L5: ZERO reverse coupling to Aero7 anywhere in potplayer-linux/src/
        offenders: list[str] = []
        for p in sorted((POTPLAYER_DIR / "src").rglob("*.py")):
            txt = p.read_text(encoding="utf-8")
            if re.search(r"aero7", txt, re.IGNORECASE):
                offenders.append(str(p.relative_to(REPO_ROOT)))
        self.assertEqual(offenders, [], f"ADR-0001 L5 violation: Aero7 coupling in potplayer-linux/src: {offenders}")


if __name__ == "__main__":
    unittest.main()
