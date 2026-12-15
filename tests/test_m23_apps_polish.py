#!/usr/bin/env python3
"""
M23 Regression & Contract Suite — Control Panel Native Dialogs & 7 Classic Accessories Polish.

Pure Python standard library `unittest` (zero third-party pip deps, zero GTK display
requirement; runs identically on Windows dev hosts and AlmaLinux 10).

Covers all M23 items across Tracks M23-A, M23-B, and M23-C:
  - Track M23-A (`APP-05 / TB-11`):
      * `timedate_dialog.py`, `keyboard_dialog.py`, `fontview_dialog.py`:
        5-language i18n parity, zero inline CSS, pure LF, and headless pure helpers.
      * `region_dialog.py`: atomic JSON persistence roundtrip & validation.
      * `taskbarClockFlyout.js`: `clock.changeDateTime` link + month/year/decade zoom modes.
  - Track M23-B (`APP-06 / APP-10 / APP-12`):
      * `aero7_photoviewer.py`: `parse_jpeg_exif()` real TIFF/IFD parsing & `Gdk.Texture` clipboard.
      * `aero7_snipping.py`: dirty close guard, `Gtk.PrintOperation` print, and chisel pen tip.
      * `aero7_shutdown.py`: collapsed dropdown first-letter jump (`S`/`R`/`L`/`U`).
  - Track M23-C (`APP-07 / APP-08 / APP-11`):
      * `aero7_calc.py`: `StatisticsEngine` 34-digit Decimal math, `Alt+4` mode, Scientific/Programmer
        shortcuts, history context menu & inline expression editing, and `prefs.json` persistence.
      * `aero7_notepad.py`: `apply_dot_log_if_needed()` `.LOG` auto-timestamp, locale-aware `F5`
        Time/Date formatting, `Win32MenuPopover` editor right-click menu, and `Help -> View Help`.
      * `gadget_widgets.py` & `aero7_gadgets.py`: 8 Win7 Cairo clock faces, `ClockOptionsDialog`,
        `Aero7GadgetsConfig` opacity/always-on-top/clock-options persistence, `org.aero7.ShellBridge`
        async D-Bus calls (`SetWindowAbove`, `MoveWindow`, `GetWindowGeometry`), Sticky Notes
        formatting shortcuts, and Gallery keyboard shortcuts.
"""

from __future__ import annotations

import ast
import datetime
from decimal import Decimal
import importlib.util
import json
import os
import re
import shutil
import struct
import subprocess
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
CP_DIR = APPS_DIR / "controlpanel"
CP_DIALOGS_DIR = CP_DIR / "dialogs"
EXT_DIR = SRC_DIR / "extension"

TIMEDATE_PY = CP_DIALOGS_DIR / "timedate_dialog.py"
KEYBOARD_PY = CP_DIALOGS_DIR / "keyboard_dialog.py"
FONTVIEW_PY = CP_DIALOGS_DIR / "fontview_dialog.py"
REGION_PY = CP_DIALOGS_DIR / "region_dialog.py"
CLOCK_FLYOUT_JS = EXT_DIR / "modules" / "shared" / "taskbarClockFlyout.js"

PHOTOVIEWER_PY = APPS_DIR / "photoviewer" / "aero7_photoviewer.py"
SNIPPING_PY = APPS_DIR / "snipping" / "aero7_snipping.py"
SHUTDOWN_PY = APPS_DIR / "shutdown" / "aero7_shutdown.py"

CALC_PY = APPS_DIR / "calc" / "aero7_calc.py"
NOTEPAD_PY = APPS_DIR / "notepad" / "aero7_notepad.py"
GADGET_WIDGETS_PY = APPS_DIR / "gadgets" / "gadget_widgets.py"
GADGETS_PY = APPS_DIR / "gadgets" / "aero7_gadgets.py"

LANGS = ("en", "zh-CN", "zh-TW", "ja", "ko")


def _extract_dict_literal_keys(path: Path, var_name: str) -> dict[str, set[str]]:
    """Safely extract 5-language top-level string dict keys via AST (zero GTK import)."""
    src = path.read_text(encoding="utf-8")
    tree = ast.parse(src, filename=str(path))
    for node in tree.body:
        target_name: str | None = None
        value_node: ast.AST | None = None
        if isinstance(node, ast.Assign) and len(node.targets) == 1 and isinstance(node.targets[0], ast.Name):
            target_name = node.targets[0].id
            value_node = node.value
        elif isinstance(node, ast.AnnAssign) and isinstance(node.target, ast.Name):
            target_name = node.target.id
            value_node = node.value
        if target_name == var_name and isinstance(value_node, ast.Dict):
            out: dict[str, set[str]] = {}
            for k_node, v_node in zip(value_node.keys, value_node.values):
                if isinstance(k_node, ast.Constant) and isinstance(k_node.value, str) and isinstance(v_node, ast.Dict):
                    keys: set[str] = set()
                    for sk in v_node.keys:
                        if isinstance(sk, ast.Constant) and isinstance(sk.value, str):
                            keys.add(sk.value)
                    out[k_node.value] = keys
            return out
    raise AssertionError(f"Could not locate dict literal {var_name} in {path}")


def _make_gtk_cairo_stubs() -> dict[str, types.ModuleType]:
    """Minimal PyGObject (`gi.repository`) + `cairo` stubs for pure headless Windows/CI tests."""

    class _DummyWidget:
        def __init__(self, *args: Any, **kwargs: Any) -> None:
            pass

    class _DummyVariant:
        def __init__(self, sig: str, value: Any) -> None:
            self.sig = sig
            self.value = value

        def unpack(self) -> Any:
            return self.value

    class _DummyDisplay:
        @staticmethod
        def get_default() -> None:
            return None

    class _DummyCairoContext:
        def __init__(self, *args: Any, **kwargs: Any) -> None:
            self.ops: list[str] = []

        def __getattr__(self, name: str) -> Any:
            def _noop(*_a: Any, **_kw: Any) -> None:
                self.ops.append(name)

            return _noop

    class _DummyGradient:
        def __init__(self, *args: Any, **kwargs: Any) -> None:
            pass

        def add_color_stop_rgb(self, *args: Any) -> None:
            pass

        def add_color_stop_rgba(self, *args: Any) -> None:
            pass

    class _DummyLayout:
        def set_font_description(self, *_a: Any) -> None:
            pass

        def set_text(self, *_a: Any) -> None:
            pass

        def set_alignment(self, *_a: Any) -> None:
            pass

        def get_pixel_extents(self) -> tuple[Any, Any]:
            rect = types.SimpleNamespace(x=0, y=0, width=20, height=10)
            return rect, rect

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
        Revealer=_DummyWidget,
        FlowBox=_DummyWidget,
        FlowBoxChild=_DummyWidget,
        WindowHandle=_DummyWidget,
        WindowControls=_DummyWidget,
        TextView=_DummyWidget,
        TextBuffer=_DummyWidget,
        TextTag=_DummyWidget,
        GestureClick=_DummyWidget,
        GestureDrag=_DummyWidget,
        EventControllerKey=_DummyWidget,
        EventControllerMotion=_DummyWidget,
        EventControllerScroll=_DummyWidget,
        DropTarget=_DummyWidget,
        FileDialog=_DummyWidget,
        FileFilter=_DummyWidget,
        CssProvider=_DummyWidget,
        PrintOperation=_DummyWidget,
        PageSetup=_DummyWidget,
        PaperSize=_DummyWidget,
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
        RevealerTransitionType=types.SimpleNamespace(SLIDE_DOWN=1),
        PropagationPhase=types.SimpleNamespace(CAPTURE=1),
        EventSequenceState=types.SimpleNamespace(CLAIMED=1),
        EventControllerScrollFlags=types.SimpleNamespace(VERTICAL=2),
        IconLookupFlags=types.SimpleNamespace(NONE=0),
        TextDirection=types.SimpleNamespace(LTR=1),
        WrapMode=types.SimpleNamespace(NONE=0, WORD=2, WORD_CHAR=3),
        PageOrientation=types.SimpleNamespace(PORTRAIT=0, LANDSCAPE=1),
        Unit=types.SimpleNamespace(MM=2),
        STYLE_PROVIDER_PRIORITY_USER=800,
    )
    gdk_mod = types.SimpleNamespace(
        Display=_DummyDisplay,
        Rectangle=_DummyWidget,
        Clipboard=_DummyWidget,
        Toplevel=_DummyWidget,
        FileList=_DummyWidget,
        Texture=types.SimpleNamespace(new_from_bytes=lambda b: b, new_for_pixbuf=lambda p: p),
        ContentProvider=types.SimpleNamespace(new_for_value=lambda v: v),
        DragAction=types.SimpleNamespace(COPY=1),
        SurfaceEdge=types.SimpleNamespace(SOUTH_EAST=7),
        Cursor=types.SimpleNamespace(new_from_name=lambda _n: None),
        ModifierType=types.SimpleNamespace(
            CONTROL_MASK=4,
            SHIFT_MASK=1,
            ALT_MASK=8,
            SUPER_MASK=64,
            META_MASK=128,
        ),
        ScrollUnit=types.SimpleNamespace(SURFACE=1),
        CURRENT_TIME=0,
        keyval_to_lower=lambda k: k,
        keyval_to_unicode=lambda _k: 0,
        KEY_Down=0xFF54,
        KEY_Up=0xFF52,
        KEY_Left=0xFF51,
        KEY_Right=0xFF53,
        KEY_KP_Down=0xFF99,
        KEY_KP_Up=0xFF97,
        KEY_KP_Left=0xFF96,
        KEY_KP_Right=0xFF98,
        KEY_Page_Up=0xFF55,
        KEY_Page_Down=0xFF56,
        KEY_KP_Page_Up=0xFF9A,
        KEY_KP_Page_Down=0xFF9B,
        KEY_space=0x20,
        KEY_Home=0xFF50,
        KEY_End=0xFF57,
        KEY_KP_Home=0xFF95,
        KEY_KP_End=0xFF9C,
        KEY_Escape=0xFF1B,
        KEY_Return=0xFF0D,
        KEY_KP_Enter=0xFF8D,
        KEY_Menu=0xFF67,
        KEY_F1=0xFFBE,
        KEY_F2=0xFFBF,
        KEY_F3=0xFFC0,
        KEY_F4=0xFFC1,
        KEY_F5=0xFFC2,
        KEY_F6=0xFFC3,
        KEY_F7=0xFFC4,
        KEY_F8=0xFFC5,
        KEY_F9=0xFFC6,
        KEY_F10=0xFFC7,
        KEY_F12=0xFFC9,
        KEY_s=0x73,
        KEY_S=0x53,
        KEY_r=0x72,
        KEY_R=0x52,
        KEY_l=0x6C,
        KEY_L=0x4C,
        KEY_u=0x75,
        KEY_U=0x55,
        KEY_b=0x62,
        KEY_i=0x69,
        KEY_f=0x66,
    )
    gio_mod = types.SimpleNamespace(
        ApplicationFlags=types.SimpleNamespace(HANDLES_COMMAND_LINE=8, FLAGS_NONE=0),
        ApplicationCommandLine=_DummyWidget,
        Settings=_DummyWidget,
        SettingsSchemaSource=types.SimpleNamespace(get_default=lambda: None),
        ListStore=types.SimpleNamespace(new=lambda *_a: _DummyWidget()),
        File=types.SimpleNamespace(new_for_path=lambda p: p),
        AsyncResult=_DummyWidget,
        DBusConnection=_DummyWidget,
        BusType=types.SimpleNamespace(SESSION=2, SYSTEM=1),
        DBusCallFlags=types.SimpleNamespace(NONE=0),
        DBus=types.SimpleNamespace(session=None),
    )
    glib_mod = types.SimpleNamespace(
        Variant=_DummyVariant,
        VariantType=types.SimpleNamespace(new=lambda s: s),
        Bytes=types.SimpleNamespace(new=lambda b: b),
        PRIORITY_LOW=300,
        PRIORITY_HIGH=-100,
        idle_add=lambda *_a, **_kw: 0,
        timeout_add=lambda *_a, **_kw: 0,
        timeout_add_seconds=lambda *_a, **_kw: 0,
        source_remove=lambda *_a, **_kw: False,
        Source=types.SimpleNamespace(remove=lambda *_a, **_kw: False),
    )
    class _DummyFontDescription:
        def __init__(self, *_a: Any) -> None:
            pass

        @classmethod
        def from_string(cls, _s: str) -> "_DummyFontDescription":
            return cls()

        def __getattr__(self, _name: str) -> Any:
            return lambda *_a, **_kw: None

    pango_mod = types.SimpleNamespace(
        SCALE=1024,
        Alignment=types.SimpleNamespace(LEFT=0, CENTER=1, RIGHT=2),
        Weight=types.SimpleNamespace(NORMAL=400, SEMIBOLD=600, BOLD=700),
        Style=types.SimpleNamespace(NORMAL=0, ITALIC=2),
        Underline=types.SimpleNamespace(NONE=0, SINGLE=1),
        EllipsizeMode=types.SimpleNamespace(NONE=0, START=1, MIDDLE=2, END=3),
        FontDescription=_DummyFontDescription,
        Layout=_DummyLayout,
    )
    pangocairo_mod = types.SimpleNamespace(
        create_layout=lambda _cr: _DummyLayout(),
        show_layout=lambda _cr, _lay: None,
    )
    gdkpixbuf_mod = types.SimpleNamespace(
        Pixbuf=_DummyWidget,
        PixbufAnimation=_DummyWidget,
        InterpType=types.SimpleNamespace(BILINEAR=2),
    )

    gobject_mod = types.SimpleNamespace(
        Object=_DummyWidget,
        SignalFlags=types.SimpleNamespace(RUN_LAST=2, RUN_FIRST=1),
        GObject=_DummyWidget,
        TYPE_STRING=str,
        TYPE_BOOLEAN=bool,
        TYPE_INT=int,
        TYPE_FLOAT=float,
        TYPE_PYOBJECT=object,
    )
    gi_mod = types.ModuleType("gi")
    gi_mod.require_version = lambda *_a, **_kw: None  # type: ignore[attr-defined]
    repo_mod = types.ModuleType("gi.repository")
    repo_mod.Gtk = gtk_mod  # type: ignore[attr-defined]
    repo_mod.Gdk = gdk_mod  # type: ignore[attr-defined]
    repo_mod.Gio = gio_mod  # type: ignore[attr-defined]
    repo_mod.GLib = glib_mod  # type: ignore[attr-defined]
    repo_mod.GObject = gobject_mod  # type: ignore[attr-defined]
    repo_mod.Pango = pango_mod  # type: ignore[attr-defined]
    repo_mod.PangoCairo = pangocairo_mod  # type: ignore[attr-defined]
    repo_mod.GdkPixbuf = gdkpixbuf_mod  # type: ignore[attr-defined]
    gi_mod.repository = repo_mod  # type: ignore[attr-defined]

    cairo_mod = types.ModuleType("cairo")
    cairo_mod.Context = _DummyCairoContext  # type: ignore[attr-defined]
    cairo_mod.ImageSurface = _DummyWidget  # type: ignore[attr-defined]
    cairo_mod.LinearGradient = _DummyGradient  # type: ignore[attr-defined]
    cairo_mod.RadialGradient = _DummyGradient  # type: ignore[attr-defined]
    cairo_mod.FORMAT_ARGB32 = 0  # type: ignore[attr-defined]
    cairo_mod.LINE_CAP_ROUND = 1  # type: ignore[attr-defined]
    cairo_mod.LINE_CAP_BUTT = 0  # type: ignore[attr-defined]
    cairo_mod.LINE_JOIN_ROUND = 1  # type: ignore[attr-defined]
    cairo_mod.OPERATOR_OVER = 2  # type: ignore[attr-defined]

    return {
        "gi": gi_mod,
        "gi.repository": repo_mod,
        "cairo": cairo_mod,
    }


def _import_headless(
    mod_name: str,
    path: Path,
    *,
    extra_paths: tuple[Path, ...] = (),
) -> tuple[Any, dict[str, types.ModuleType]]:
    """Load a PyGObject module headlessly using lightweight stubs and restore sys.modules."""
    stubs = _make_gtk_cairo_stubs()
    saved_modules: dict[str, Any] = {}
    for k, v in stubs.items():
        saved_modules[k] = sys.modules.get(k)
        sys.modules[k] = v

    added_paths: list[str] = []
    for p in extra_paths:
        sp = str(p)
        if sp not in sys.path:
            sys.path.insert(0, sp)
            added_paths.append(sp)

    # Clear cached `common` and `controlpanel` imports so they bind against fresh stubs
    purged_pkgs: dict[str, Any] = {}
    for k in list(sys.modules):
        if k in ("common", "controlpanel") or k.startswith(("common.", "controlpanel.")):
            purged_pkgs[k] = sys.modules.pop(k)

    try:
        if mod_name.startswith("controlpanel."):
            mod = importlib.import_module(mod_name)
        else:
            spec = importlib.util.spec_from_file_location(mod_name, path)
            assert spec and spec.loader
            mod = importlib.util.module_from_spec(spec)
            sys.modules[mod_name] = mod
            spec.loader.exec_module(mod)
        return mod, stubs
    finally:
        for k in list(sys.modules):
            if (
                k == mod_name
                or k in ("common", "controlpanel")
                or k.startswith(("common.", "controlpanel."))
            ):
                sys.modules.pop(k, None)
        for k, prev in purged_pkgs.items():
            sys.modules[k] = prev
        for k, prev in saved_modules.items():
            if prev is None:
                sys.modules.pop(k, None)
            else:
                sys.modules[k] = prev
        for sp in added_paths:
            if sp in sys.path:
                sys.path.remove(sp)


def _build_minimal_exif_jpeg(make: str, model: str, dt_orig: str = "2026:12:15 10:20:30") -> bytes:
    """Construct a valid synthetic JPEG with an APP1 Exif little-endian TIFF IFD0."""
    make_b = make.encode("ascii") + b"\x00"
    model_b = model.encode("ascii") + b"\x00"
    dt_b = dt_orig.encode("ascii") + b"\x00"

    # TIFF header (8 bytes) + IFD0 count (2) + 3 entries (3*12=36) + next_ifd (4) = 50 bytes
    data_off = 8 + 2 + 3 * 12 + 4
    make_off = data_off
    model_off = make_off + len(make_b)
    dt_off = model_off + len(model_b)

    tiff = bytearray()
    tiff += b"II"  # Little-endian
    tiff += struct.pack("<HI", 42, 8)  # magic + IFD0 offset
    tiff += struct.pack("<H", 3)  # 3 IFD0 entries
    tiff += struct.pack("<HHII", 0x010F, 2, len(make_b), make_off)  # Make
    tiff += struct.pack("<HHII", 0x0110, 2, len(model_b), model_off)  # Model
    tiff += struct.pack("<HHII", 0x0132, 2, len(dt_b), dt_off)  # DateTime
    tiff += struct.pack("<I", 0)  # Next IFD offset = 0
    tiff += make_b + model_b + dt_b

    app1_payload = b"Exif\x00\x00" + bytes(tiff)
    app1_seg = b"\xff\xe1" + struct.pack(">H", len(app1_payload) + 2) + app1_payload
    return b"\xff\xd8" + app1_seg + b"\xff\xd9"


# ---------------------------------------------------------------------------
# 1. Track M23-A: Control Panel Native Dialogs & Taskbar Clock Flyout
# ---------------------------------------------------------------------------


class TestM23AControlPanelAndClockFlyout(unittest.TestCase):
    def test_new_controlpanel_dialogs_5lang_parity_lf_and_zero_inline_css(self) -> None:
        dialog_specs = (
            (TIMEDATE_PY, "TIMEDATE_STRINGS"),
            (KEYBOARD_PY, "KEYBOARD_STRINGS"),
            (FONTVIEW_PY, "FONTVIEW_STRINGS"),
        )
        for path, dict_name in dialog_specs:
            self.assertTrue(path.is_file(), f"Missing M23-A dialog: {path}")
            raw = path.read_bytes()
            self.assertNotIn(b"\r\n", raw, f"CRLF found in {path.name}")
            src = raw.decode("utf-8")
            ast.parse(src, filename=str(path))

            # Zero inline CSS in Python dialog modules
            self.assertNotIn("load_from_data", src, f"{path.name} must not inject inline CSS")
            self.assertNotIn("load_from_string", src, f"{path.name} must not inject inline CSS")
            self.assertNotIn("Gtk.CssProvider(", src, f"{path.name} must not create inline CssProvider")

            # Strict 5-language parity
            lang_keys = _extract_dict_literal_keys(path, dict_name)
            self.assertEqual(set(lang_keys.keys()), set(LANGS), f"{path.name} must define all 5 languages")
            en_keys = lang_keys["en"]
            self.assertGreater(len(en_keys), 10)
            for lang in LANGS[1:]:
                self.assertEqual(
                    lang_keys[lang],
                    en_keys,
                    f"{path.name} {dict_name} mismatch between en and {lang}",
                )

    def test_region_dialog_persistence_roundtrip(self) -> None:
        self.assertTrue(REGION_PY.is_file())
        self.assertNotIn(b"\r\n", REGION_PY.read_bytes())
        mod, _ = _import_headless(
            "controlpanel.dialogs.region_dialog",
            REGION_PY,
            extra_paths=(APPS_DIR, COMMON_DIR),
        )
        with tempfile.TemporaryDirectory() as td:
            prefs_file = Path(td) / "region_prefs.json"
            ok = mod.save_region_prefs(
                {
                    "sd_idx": 1,
                    "ld_idx": 2,
                    "st_idx": 1,
                    "lt_idx": 0,
                    "fday_idx": 1,
                    "loc_idx": 2,
                },
                path=prefs_file,
            )
            self.assertTrue(ok)
            self.assertTrue(prefs_file.is_file())
            self.assertNotIn(b"\r\n", prefs_file.read_bytes())

            loaded = mod.load_region_prefs(path=prefs_file)
            self.assertEqual(loaded["sd_idx"], 1)
            self.assertEqual(loaded["ld_idx"], 2)
            self.assertEqual(loaded["st_idx"], 1)
            self.assertEqual(loaded["fday_idx"], 1)
            self.assertEqual(loaded["loc_idx"], 2)

            # Corrupt JSON recovers safely to empty dict
            prefs_file.write_text("{corrupt", encoding="utf-8")
            self.assertEqual(mod.load_region_prefs(path=prefs_file), {})

    def test_taskbar_clock_flyout_change_datetime_and_zoom_modes(self) -> None:
        self.assertTrue(CLOCK_FLYOUT_JS.is_file())
        raw = CLOCK_FLYOUT_JS.read_bytes()
        self.assertNotIn(b"\r\n", raw, "CRLF found in taskbarClockFlyout.js")
        src = raw.decode("utf-8")

        self.assertIn("clock.changeDateTime", src)
        self.assertIn("_calViewMode", src)
        for mode in ("'month'", "'year'", "'decade'"):
            self.assertIn(mode, src, f"Missing calendar zoom mode {mode} in taskbarClockFlyout.js")
        self.assertIn("_zoomOutCalendar", src)
        self.assertIn("_renderYearGrid", src)
        self.assertIn("_renderDecadeGrid", src)

        node = shutil.which("node")
        if node:
            proc = subprocess.run(
                [node, "--check", str(CLOCK_FLYOUT_JS)],
                capture_output=True,
                text=True,
                timeout=15,
            )
            self.assertEqual(proc.returncode, 0, f"node --check failed: {proc.stderr}")


# ---------------------------------------------------------------------------
# 2. Track M23-B: Photo Viewer, Snipping Tool & Shutdown Polish
# ---------------------------------------------------------------------------


class TestM23BPhotoViewerSnippingAndShutdown(unittest.TestCase):
    def test_photoviewer_parse_jpeg_exif_and_texture_clipboard(self) -> None:
        self.assertTrue(PHOTOVIEWER_PY.is_file())
        raw = PHOTOVIEWER_PY.read_bytes()
        self.assertNotIn(b"\r\n", raw)
        src = raw.decode("utf-8")

        # Real Gdk.Texture clipboard copy contract
        self.assertIn("Gdk.Texture.new_from_bytes", src)
        self.assertIn("set_texture", src)
        self.assertIn("menu.set_wallpaper", src)

        mod, _ = _import_headless(
            "_m23_photoviewer",
            PHOTOVIEWER_PY,
            extra_paths=(APPS_DIR, COMMON_DIR),
        )
        with tempfile.TemporaryDirectory() as td:
            jpg = Path(td) / "camera.jpg"
            jpg.write_bytes(_build_minimal_exif_jpeg("Canon", "EOS 5D Mark II", "2026:12:15 09:45:00"))
            exif = mod.parse_jpeg_exif(jpg)
            self.assertEqual(exif.get("Make"), "Canon")
            self.assertEqual(exif.get("Model"), "EOS 5D Mark II")
            self.assertIn("2026", exif.get("DateTimeOriginal", ""))

            # Non-JPEG / missing file returns empty dict safely
            self.assertEqual(mod.parse_jpeg_exif(Path(td) / "missing.jpg"), {})
            bad = Path(td) / "not_jpeg.bin"
            bad.write_bytes(b"NOT_A_JPEG")
            self.assertEqual(mod.parse_jpeg_exif(bad), {})

    def test_snipping_dirty_close_guard_print_and_chisel_tip(self) -> None:
        self.assertTrue(SNIPPING_PY.is_file())
        raw = SNIPPING_PY.read_bytes()
        self.assertNotIn(b"\r\n", raw)
        src = raw.decode("utf-8")

        self.assertIn("_on_close_request", src)
        self.assertIn("_confirm_discard_unsaved_snip", src)
        self.assertIn("_mark_snip_dirty", src)
        self.assertIn("print_snip", src)
        self.assertIn("Gtk.PrintOperation", src)
        self.assertIn("chisel", src)
        self.assertIn("PEN_TIPS", src)
        self.assertIn("opt_hide_instruction", src)

        lang_keys = _extract_dict_literal_keys(SNIPPING_PY, "STRINGS")
        self.assertEqual(set(lang_keys.keys()), set(LANGS))
        for lang in LANGS[1:]:
            self.assertEqual(lang_keys[lang], lang_keys["en"])

    def test_shutdown_collapsed_dropdown_first_letter_jump(self) -> None:
        self.assertTrue(SHUTDOWN_PY.is_file())
        raw = SHUTDOWN_PY.read_bytes()
        self.assertNotIn(b"\r\n", raw)
        src = raw.decode("utf-8")
        self.assertIn("_on_dropdown_key_pressed", src)

        mod, stubs = _import_headless(
            "_m23_shutdown",
            SHUTDOWN_PY,
            extra_paths=(APPS_DIR, COMMON_DIR),
        )
        gdk = stubs["gi.repository"].Gdk

        # Headless invocation of _on_dropdown_key_pressed on a minimal mock window
        selected = [mod.ACTIONS.index("shutdown")]

        class _MockDropdown:
            def get_selected(self) -> int:
                return selected[0]

            def set_selected(self, idx: int) -> None:
                selected[0] = idx

        fake_win = types.SimpleNamespace(
            action_dropdown=_MockDropdown(),
            _selected_action="shutdown",
            _is_dropdown_open=lambda: False,
        )
        handler = mod.Aero7ShutdownWindow._on_dropdown_key_pressed

        # S toggles Shut down -> Sleep -> Shut down
        self.assertTrue(handler(fake_win, None, gdk.KEY_s, 0, 0))
        self.assertEqual(mod.ACTIONS[selected[0]], "sleep")
        self.assertTrue(handler(fake_win, None, gdk.KEY_S, 0, 0))
        self.assertEqual(mod.ACTIONS[selected[0]], "shutdown")

        # R -> Restart, L -> Log off, U -> Switch user
        self.assertTrue(handler(fake_win, None, gdk.KEY_r, 0, 0))
        self.assertEqual(mod.ACTIONS[selected[0]], "restart")
        self.assertTrue(handler(fake_win, None, gdk.KEY_l, 0, 0))
        self.assertEqual(mod.ACTIONS[selected[0]], "logout")
        self.assertTrue(handler(fake_win, None, gdk.KEY_u, 0, 0))
        self.assertEqual(mod.ACTIONS[selected[0]], "switch-user")


# ---------------------------------------------------------------------------
# 3. Track M23-C: Calculator, Notepad & Desktop Gadgets Polish
# ---------------------------------------------------------------------------


class TestM23CCalcNotepadAndGadgets(unittest.TestCase):
    def test_m23c_files_guardrails_lf_i18n_and_no_raw_popover(self) -> None:
        for p in (CALC_PY, NOTEPAD_PY, GADGET_WIDGETS_PY, GADGETS_PY):
            self.assertTrue(p.is_file(), f"Missing {p}")
            raw = p.read_bytes()
            self.assertNotIn(b"\r\n", raw, f"CRLF detected in {p.name}")
            src = raw.decode("utf-8")
            ast.parse(src, filename=str(p))
            self.assertNotIn("Gtk.Popover()", src, f"Raw Gtk.Popover() forbidden in {p.name}")
            if p is not NOTEPAD_PY:
                # Calc and Gadgets must have zero inline CSS
                self.assertNotIn("load_from_data", src, f"Inline CSS forbidden in {p.name}")
                self.assertNotIn("load_from_string", src, f"Inline CSS forbidden in {p.name}")

        for p, var in (
            (CALC_PY, "STRINGS"),
            (NOTEPAD_PY, "STRINGS"),
            (GADGET_WIDGETS_PY, "GADGET_STRINGS"),
        ):
            lang_keys = _extract_dict_literal_keys(p, var)
            self.assertEqual(set(lang_keys.keys()), set(LANGS))
            for lang in LANGS[1:]:
                self.assertEqual(lang_keys[lang], lang_keys["en"], f"5-lang mismatch in {p.name}")

    def test_calc_statistics_engine_math_and_prefs_persistence(self) -> None:
        mod, _ = _import_headless("_m23_calc", CALC_PY, extra_paths=(APPS_DIR, COMMON_DIR))

        # 1. Pure 34-digit Decimal StatisticsEngine math
        st = mod.StatisticsEngine()
        self.assertEqual(st.count(), 0)
        with self.assertRaises(mod.CalcError):
            st.mean()

        for v in (2, 4, 4, 4, 5, 5, 7, 9):
            st.add(v)
        self.assertEqual(st.count(), 8)
        self.assertEqual(st.sum_x(), Decimal("40"))
        self.assertEqual(st.sum_x2(), Decimal("232"))
        self.assertEqual(st.mean(), Decimal("5"))
        self.assertEqual(st.mean_sq(), Decimal("29"))  # 232 / 8 = 29
        self.assertEqual(st.stdev_pop(), Decimal("2"))  # sqrt(32 / 8) = 2
        # Sample stdev: sqrt(32 / 7) ~= 2.138089935299395...
        self.assertAlmostEqual(float(st.stdev_sample()), (32.0 / 7.0) ** 0.5, places=12)

        # Single-element population stdev = 0, sample stdev raises CalcError
        st.clear()
        self.assertEqual(st.count(), 0)
        st.add(Decimal("42.5"))
        self.assertEqual(st.stdev_pop(), Decimal("0"))
        with self.assertRaises(mod.CalcError):
            st.stdev_sample()

        # CalcEngine integration in Statistics mode + inline expression editing
        eng = mod.CalcEngine()
        eng.digit_grouping = False
        eng.set_mode("statistics")
        self.assertEqual(eng.mode, "statistics")
        eng.paste_text("10")
        eng.add_stat_value()
        eng.paste_text("20")
        eng.add_stat_value()
        eng.apply_stat("mean")
        self.assertEqual(eng.get_display_text(), "15")
        eng.apply_stat("mean_sq")
        self.assertEqual(eng.get_display_text(), "250")  # (100 + 400) / 2
        eng.apply_stat("cad")
        self.assertEqual(eng.stats.count(), 0)

        # Safe Decimal expression evaluator & inline history editing
        self.assertEqual(mod.evaluate_decimal_expression("12 + 34 × 2"), Decimal("80"))
        self.assertTrue(eng.edit_history_entry(0, "(6 + 4) * 3"))
        self.assertEqual(eng.get_display_text(), "30")
        self.assertEqual(eng.get_history_entries()[0], ("(6 + 4) * 3", "30"))

        # 2. Preferences atomic JSON roundtrip
        with tempfile.TemporaryDirectory() as td:
            pfile = Path(td) / "aero7-calc" / "prefs.json"
            ok = mod.save_calc_prefs(
                {
                    "mode": "statistics",
                    "digit_grouping": False,
                    "show_history": True,
                    "side_panel": "unit",
                    "angle_mode": "rad",
                    "prog_base": 16,
                    "prog_bits": 32,
                    "history": [["2 + 3", "5"], ["10 * 4", "40"]],
                },
                path=pfile,
            )
            self.assertTrue(ok)
            self.assertNotIn(b"\r\n", pfile.read_bytes())
            loaded = mod.load_calc_prefs(path=pfile)
            self.assertEqual(loaded["mode"], "statistics")
            self.assertFalse(loaded["digit_grouping"])
            self.assertTrue(loaded["show_history"])
            self.assertEqual(loaded["side_panel"], "unit")
            self.assertEqual(loaded["angle_mode"], "rad")
            self.assertEqual(loaded["prog_base"], 16)
            self.assertEqual(loaded["prog_bits"], 32)
            self.assertEqual(loaded["history"], [["2 + 3", "5"], ["10 * 4", "40"]])

            # Corrupt file falls back cleanly
            pfile.write_text("not-json", encoding="utf-8")
            fallback = mod.load_calc_prefs(path=pfile)
            self.assertEqual(fallback["mode"], "standard")
            self.assertTrue(fallback["digit_grouping"])

        # 3. Verify Win7 Scientific/Programmer/Statistics shortcuts & history menu symbols
        calc_src = CALC_PY.read_text(encoding="utf-8")
        for tok in (
            "KEY_4",
            "KEY_F2",
            "KEY_F3",
            "KEY_F4",
            "KEY_F5",
            "KEY_F6",
            "KEY_F7",
            "KEY_F8",
            "KEY_F12",
            "KEY_i",
            "KEY_v",
            "KEY_s",
            "KEY_o",
            "KEY_t",
            "KEY_n",
            "KEY_l",
            "KEY_p",
            "KEY_y",
            "KEY_numbersign",
            "KEY_ampersand",
            "KEY_bar",
            "KEY_asciitilde",
            "history.copy",
            "history.edit",
            "history.clear",
            "_begin_history_inline_edit",
        ):
            self.assertIn(tok, calc_src, f"Missing expected Calculator M23 feature token: {tok}")

    def test_notepad_dot_log_timestamp_and_win32_editor_menu(self) -> None:
        mod, _ = _import_headless("_m23_notepad", NOTEPAD_PY, extra_paths=(APPS_DIR, COMMON_DIR))
        fixed_now = datetime.datetime(2026, 12, 15, 14, 35, 0)

        # 1. Exact `.LOG` on line 1 appends newline + timestamp + newline and marks modified
        out, modified = mod.apply_dot_log_if_needed(".LOG", now=fixed_now, lang="zh-CN")
        self.assertTrue(modified)
        self.assertEqual(out, ".LOG\n14:35 2026/12/15\n")

        out2, mod2 = mod.apply_dot_log_if_needed(".LOG\nExisting entry", now=fixed_now, lang="ja")
        self.assertTrue(mod2)
        self.assertEqual(out2, ".LOG\nExisting entry\n14:35 2026/12/15\n")

        out_crlf, mod_crlf = mod.apply_dot_log_if_needed(".LOG\r\nLine 2", now=fixed_now, lang="zh-CN")
        self.assertTrue(mod_crlf)
        self.assertIn("14:35 2026/12/15", out_crlf)

        # 2. Non-matching first lines must NOT trigger
        for non_log in ("", ".log", ".LOG extra", " .LOG", "hello\n.LOG"):
            res, flag = mod.apply_dot_log_if_needed(non_log, now=fixed_now, lang="en")
            self.assertFalse(flag, f"Should not trigger .LOG on {non_log!r}")
            self.assertEqual(res, non_log)

        # 3. Locale-aware F5 formatting helper
        stamp_en = mod.format_win7_time_date(now=fixed_now, lang="en")
        self.assertIn("14:35", stamp_en)
        self.assertEqual(mod.format_win7_time_date(now=fixed_now, lang="ko"), "14:35 2026/12/15")

        # 4. Win32MenuPopover replacing stock Gtk.TextView right-click menu + View Help
        np_src = NOTEPAD_PY.read_text(encoding="utf-8")
        self.assertIn("_on_editor_context_menu", np_src)
        self.assertIn("_open_editor_context_menu", np_src)
        self.assertIn("EventSequenceState.CLAIMED", np_src)
        self.assertIn("help.view_help", np_src)
        self.assertIn("action_view_help", np_src)

    def test_gadgets_8_clock_faces_opacity_and_shell_bridge_dbus(self) -> None:
        gw_mod, stubs = _import_headless(
            "_m23_gadget_widgets",
            GADGET_WIDGETS_PY,
            extra_paths=(APPS_DIR, COMMON_DIR, APPS_DIR / "gadgets"),
        )
        cairo_mod = stubs["cairo"]
        glib_mod = stubs["gi.repository"].GLib

        # 1. 8 distinct Win7 Cairo clock faces & 5-language labels
        self.assertEqual(gw_mod.CLOCK_FACE_COUNT, 8)
        for lang in LANGS:
            for i in range(8):
                self.assertIn(f"clock.face.{i}", gw_mod.GADGET_STRINGS[lang])

        fixed_now = datetime.datetime(2026, 12, 15, 10, 10, 30)
        for face in range(8):
            cr_sec = cairo_mod.Context()
            gw_mod.draw_clock_artwork(cr_sec, 156.0, 156.0, face, fixed_now, show_seconds=True, clock_name="Tokyo")
            self.assertGreater(len(cr_sec.ops), 20, f"Clock face {face} rendered too few Cairo ops")

            cr_nosec = cairo_mod.Context()
            gw_mod.draw_clock_artwork(cr_nosec, 156.0, 156.0, face, fixed_now, show_seconds=False, clock_name="")
            self.assertLess(len(cr_nosec.ops), len(cr_sec.ops), f"Face {face} show_seconds=False should skip second hand")

        # 2. Time zones & Sticky Notes bullet formatting helper
        tz_list = gw_mod.list_clock_timezones("Local")
        self.assertEqual(tz_list[0], ("", "Local"))
        self.assertTrue(any(tz_id == "UTC" for tz_id, _lbl in tz_list))
        utc_now = gw_mod.get_clock_now("UTC")
        self.assertIsInstance(utc_now, datetime.datetime)

        bulleted = gw_mod.toggle_bullet_lines("Alpha\nBeta")
        self.assertEqual(bulleted, "• Alpha\n• Beta")
        self.assertEqual(gw_mod.toggle_bullet_lines(bulleted), "Alpha\nBeta")

        # 3. Aero7GadgetsConfig persistence (8 faces, clock options, opacity, always_on_top, positions)
        with tempfile.TemporaryDirectory() as td:
            home = Path(td)
            cfg_path = home / ".config" / "aero7-gadgets.json"
            cfg = gw_mod.Aero7GadgetsConfig(path=cfg_path, home=home)
            cfg.clock_face = 7
            cfg.clock_name = "London"
            cfg.clock_timezone = "Europe/London"
            cfg.clock_show_seconds = False
            cfg.set_opacity("clock", 0.6)
            cfg.set_always_on_top("clock", True)
            cfg.set_position("clock", 1840, 96)
            self.assertTrue(cfg.save())
            self.assertNotIn(b"\r\n", cfg_path.read_bytes())

            reloaded = gw_mod.Aero7GadgetsConfig(path=cfg_path, home=home)
            self.assertEqual(reloaded.clock_face, 7)
            self.assertEqual(reloaded.clock_name, "London")
            self.assertEqual(reloaded.clock_timezone, "Europe/London")
            self.assertFalse(reloaded.clock_show_seconds)
            self.assertAlmostEqual(reloaded.get_opacity("clock"), 0.6, places=2)
            self.assertTrue(reloaded.get_always_on_top("clock"))
            self.assertEqual(reloaded.get_position("clock"), (1840, 96))

        # 4. org.aero7.ShellBridge async D-Bus calls (SetWindowAbove / MoveWindow / GetWindowGeometry)
        recorded_calls: list[tuple[str, str, str, str, Any]] = []

        class _MockDBusConn:
            def call(
                self,
                bus_name: str,
                obj_path: str,
                iface: str,
                method: str,
                params: Any,
                reply_type: Any,
                flags: Any,
                timeout: int,
                cancellable: Any,
                callback: Any,
            ) -> None:
                recorded_calls.append((bus_name, obj_path, iface, method, params))
                if callback is not None:
                    callback(self, method)

            def call_finish(self, method: str) -> Any:
                if method == "GetWindowGeometry":
                    return glib_mod.Variant("(iiii)", (1920, 120, 156, 156))
                return glib_mod.Variant("(b)", (True,))

        mock_bus = _MockDBusConn()
        above_res: list[bool] = []
        move_res: list[bool] = []
        geom_res: list[tuple[int, int, int, int]] = []

        gw_mod.shell_bridge_set_window_above("Clock [aero7-gadget-float]", True, dbus_conn=mock_bus, on_done=above_res.append)
        gw_mod.shell_bridge_move_window("Clock [aero7-gadget-float]", 1800, 80, dbus_conn=mock_bus, on_done=move_res.append)
        gw_mod.shell_bridge_get_window_geometry(
            "Clock [aero7-gadget-float]",
            lambda x, y, w, h: geom_res.append((x, y, w, h)),
            dbus_conn=mock_bus,
        )

        self.assertEqual([c[3] for c in recorded_calls], ["SetWindowAbove", "MoveWindow", "GetWindowGeometry"])
        for _bus, obj_path, iface, _method, _params in recorded_calls:
            self.assertEqual(obj_path, "/org/aero7/ShellBridge")
            self.assertEqual(iface, "org.aero7.ShellBridge")
        self.assertEqual(recorded_calls[0][4].value, ("Clock [aero7-gadget-float]", True))
        self.assertEqual(recorded_calls[1][4].value, ("Clock [aero7-gadget-float]", 1800, 80))
        self.assertEqual(recorded_calls[2][4].value, ("Clock [aero7-gadget-float]",))
        self.assertEqual(above_res, [True])
        self.assertEqual(move_res, [True])
        self.assertEqual(geom_res, [(1920, 120, 156, 156)])

        # 5. Structural checks for ClockOptionsDialog, Opacity submenu, Sticky/Gallery shortcuts
        gw_src = GADGET_WIDGETS_PY.read_text(encoding="utf-8")
        self.assertIn("class ClockOptionsDialog(Aero7DialogWindow):", gw_src)
        self.assertIn("GADGET_OPACITY_LEVELS: tuple[int, ...] = (20, 40, 60, 80, 100)", gw_src)
        self.assertIn("self.set_opacity(self.opacity_value)", gw_src)
        self.assertIn("menu.always_on_top", gw_src)
        self.assertIn("_on_note_key_pressed", gw_src)
        for key_sym in ("KEY_b", "KEY_i", "KEY_u", "KEY_l"):
            self.assertIn(key_sym, gw_src, f"Missing Sticky Notes shortcut {key_sym}")

        gad_src = GADGETS_PY.read_text(encoding="utf-8")
        self.assertIn("Aero7GadgetsConfig", gad_src)
        self.assertIn("_setup_keyboard", gad_src)
        for key_sym in ("KEY_f", "KEY_Escape", "KEY_Return"):
            self.assertIn(key_sym, gad_src, f"Missing Gadgets Gallery shortcut {key_sym}")


if __name__ == "__main__":
    unittest.main()
