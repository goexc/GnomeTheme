#!/usr/bin/env python3
"""
Wave 12 Phase 3 — Classic Accessories Runtime Behavioral Suite, Non-Root
Install/Uninstall Sandbox Verification, Reproducible Release Determinism &
CI/Governance Contracts.

Pure Python standard library `unittest` (headless; zero GTK display server or
third-party pip dependencies; runs identically on Windows and AlmaLinux 10).

Covers:
  1. Runtime behavioral tests for ALL Classic Accessories:
     - Calculator (`src/apps/calc/aero7_calc.py`): Standard / Scientific /
       Programmer modes, precedence, chained `=`, trig in DEG/RAD/GRAD,
       factorial/pow/sqrt, divide-by-zero recovery via `clear_all`, memory
       operations (`MS`/`M+`/`M-`/`MR`/`MC`), base conversions (HEX/DEC/OCT/BIN),
       and bitwise ops (`And`/`Or`/`Xor`/`Not`/`Lsh`/`Rsh`) across
       BYTE/WORD/DWORD/QWORD.
     - Notepad (`src/apps/notepad/aero7_notepad.py`): encoding detection &
       roundtrip (`UTF-8`, `UTF-8-BOM`, `UTF-16 LE`, `UTF-16 BE`, `GB18030`/GBK
       with >80KB ASCII prefix), EOL detection & preservation (`CRLF`/`LF`/`CR`),
       atomic `_atomic_write_bytes` / `_write_to_path` rollback preserving
       original files on simulated write errors, and single-pass print
       header/footer token expansion (`&f`, `&p`, `&d`, `&t`, `&&`).
     - Photo Viewer (`src/apps/photoviewer/aero7_photoviewer.py`): sibling
       directory scanning & image extension filtering, natural filename sort
       (`img2.png` before `img10.png`), zoom scale clamping & zoom-step helpers,
       and `PhotoPreloadCache` decoded RGBA byte-budget LRU eviction & stale
       invalidation.
     - Snipping Tool (`src/apps/snipping/aero7_snipping.py`): `Stroke` model
       (pen/highlighter/rect/arrow), `_arrow_geometry`, `stroke_hit_test`,
       undo/redo stack capping (`MAX_UNDO_STACK = 100`), grouped erase undo/redo,
       and multi-monitor `Aero7CropOverlay` coordinate mapping (non-zero offsets
       + fractional/integer HiDPI scale).
     - Run Dialog (`src/apps/run/aero7_run.py`): Windows alias expansion
       (`cmd`, `calc`, `notepad`, `control`, `taskmgr`, `explorer`, `shutdown`,
       plus `.exe` variants and `shell:` URIs) and atomic MRU history roundtrip,
       deduplication, and capping.
     - Shutdown Dialog (`src/apps/shutdown/aero7_shutdown.py`): canonical 5-action
       Win7 ordering (`switch-user`, `logout`, `restart`, `sleep`, `shutdown`),
       CLI `--action` / `--dry-run` parsing, dry-run power dispatch, and atomic
       last-action persistence.
     - Desktop Gadgets (`src/apps/gadgets/gadgets_core.py`): atomic `GadgetsConfig`
       load/save roundtrip, corrupt JSON recovery, active gadgets list
       normalization/preservation, and `default_gadgets_bin_path()`.
  2. Non-root `install.sh` / `uninstall.sh` sandbox verification:
     - Unconditional static wrapper & symmetry checks across all OSes.
     - Real isolated POSIX non-root `build.py` -> `install.sh` -> `uninstall.sh`
       execution with isolated `HOME`, `XDG_*`, and stubbed desktop CLIs.
  3. Reproducible release archive determinism (`SOURCE_DATE_EPOCH`) and Wave 12
     CI / documentation governance contracts.
"""

from __future__ import annotations

from collections import OrderedDict
from datetime import datetime
from decimal import Decimal
import hashlib
import importlib.util
import io
import json
import os
import re
import shutil
import stat
import subprocess
import sys
import tarfile
import tempfile
import types
import unittest
from pathlib import Path
from typing import Any
from unittest import mock

REPO_ROOT = Path(__file__).resolve().parents[1]
SRC_DIR = REPO_ROOT / "src"


def _make_gtk_stubs() -> dict[str, types.ModuleType]:
    class _Dummy:
        def __init__(self, *args: Any, **kwargs: Any) -> None:
            pass

        def __getattr__(self, _name: str) -> Any:
            return lambda *a, **kw: None

    class _DummyDisplay:
        _inst = object()

        @classmethod
        def get_default(cls) -> Any:
            return cls._inst

    gtk_mod = types.SimpleNamespace(
        Application=_Dummy,
        ApplicationWindow=_Dummy,
        Window=_Dummy,
        Dialog=_Dummy,
        Popover=_Dummy,
        Box=_Dummy,
        Grid=_Dummy,
        Frame=_Dummy,
        Notebook=_Dummy,
        DrawingArea=_Dummy,
        CheckButton=_Dummy,
        Button=_Dummy,
        ToggleButton=_Dummy,
        Label=_Dummy,
        Image=_Dummy,
        Picture=_Dummy,
        Entry=_Dummy,
        TextView=_Dummy,
        TextBuffer=_Dummy,
        ScrolledWindow=_Dummy,
        ListBox=_Dummy,
        ListBoxRow=_Dummy,
        DropDown=_Dummy,
        Scale=_Dummy,
        Separator=_Dummy,
        SpinButton=_Dummy,
        Overlay=_Dummy,
        Stack=_Dummy,
        Paned=_Dummy,
        ProgressBar=_Dummy,
        GestureClick=_Dummy,
        GestureDrag=_Dummy,
        DragSource=_Dummy,
        DropTarget=_Dummy,
        EventControllerKey=_Dummy,
        EventControllerMotion=_Dummy,
        EventControllerScroll=_Dummy,
        FileDialog=_Dummy,
        FileFilter=_Dummy,
        CssProvider=_Dummy,
        PrintOperation=_Dummy,
        PrintOperationAction=types.SimpleNamespace(PRINT_DIALOG=0),
        PrintOperationResult=types.SimpleNamespace(ERROR=0, APPLY=1, CANCEL=2),
        Unit=types.SimpleNamespace(POINTS=1),
        SignalListItemFactory=_Dummy,
        StyleContext=types.SimpleNamespace(
            add_provider_for_display=lambda *_a, **_kw: None,
            remove_provider_for_display=lambda *_a, **_kw: None,
        ),
        IconTheme=types.SimpleNamespace(get_for_display=lambda _d: None),
        StringList=types.SimpleNamespace(new=lambda items: list(items)),
        Adjustment=_Dummy,
        Widget=_Dummy,
        Orientation=types.SimpleNamespace(HORIZONTAL=0, VERTICAL=1),
        Align=types.SimpleNamespace(FILL=0, START=1, END=2, CENTER=3),
        PolicyType=types.SimpleNamespace(ALWAYS=0, AUTOMATIC=1, NEVER=2),
        SelectionMode=types.SimpleNamespace(NONE=0, SINGLE=1),
        PositionType=types.SimpleNamespace(LEFT=0, RIGHT=1, TOP=2, BOTTOM=3),
        WrapMode=types.SimpleNamespace(NONE=0, WORD=1, WORD_CHAR=2),
        STYLE_PROVIDER_PRIORITY_USER=800,
    )
    gdk_mod = types.SimpleNamespace(
        Display=_DummyDisplay,
        Monitor=_Dummy,
        Texture=_Dummy,
        TextureDownloader=_Dummy,
        MemoryFormat=types.SimpleNamespace(B8G8R8A8_PREMULTIPLIED=0, A8R8G8B8_PREMULTIPLIED=1),
        RGBA=_Dummy,
        KEY_Escape=0xFF1B,
        ModifierType=_Dummy,
    )
    gdkpixbuf_mod = types.SimpleNamespace(
        Pixbuf=_Dummy,
        PixbufLoader=_Dummy,
        Colorspace=types.SimpleNamespace(RGB=0),
        InterpType=types.SimpleNamespace(NEAREST=0, BILINEAR=2),
    )
    gio_mod = types.SimpleNamespace(
        Settings=_Dummy,
        SettingsSchemaSource=types.SimpleNamespace(get_default=lambda: None),
        ListStore=types.SimpleNamespace(new=lambda *_a: _Dummy()),
        File=types.SimpleNamespace(new_for_path=lambda p: p),
        AsyncResult=_Dummy,
        ApplicationFlags=types.SimpleNamespace(HANDLES_OPEN=1, HANDLES_COMMAND_LINE=2, NON_UNIQUE=4),
        Cancellable=_Dummy,
        AppInfo=types.SimpleNamespace(launch_default_for_uri=lambda *_a, **_kw: True),
        DesktopAppInfo=types.SimpleNamespace(new_from_filename=lambda _p: None),
    )
    glib_mod = types.SimpleNamespace(
        idle_add=lambda *_a, **_kw: 0,
        timeout_add=lambda *_a, **_kw: 0,
        timeout_add_seconds=lambda *_a, **_kw: 0,
        source_remove=lambda *_a, **_kw: False,
        PRIORITY_LOW=300,
        Error=RuntimeError,
        Variant=_Dummy,
        get_user_config_dir=lambda: tempfile.gettempdir(),
    )
    pango_mod = types.SimpleNamespace(
        SCALE=1024,
        EllipsizeMode=types.SimpleNamespace(MIDDLE=2, END=3),
        WrapMode=types.SimpleNamespace(WORD_CHAR=2),
        Alignment=types.SimpleNamespace(LEFT=0, CENTER=1, RIGHT=2),
        FontDescription=types.SimpleNamespace(from_string=lambda _s: _Dummy()),
    )
    pangocairo_mod = types.SimpleNamespace(
        create_layout=lambda _cr: _Dummy(),
        show_layout=lambda *_a, **_kw: None,
    )
    gobject_mod = types.SimpleNamespace(
        Object=_Dummy,
        SignalFlags=types.SimpleNamespace(RUN_FIRST=1),
    )

    gi_mod = types.ModuleType("gi")
    gi_mod.require_version = lambda *_a, **_kw: None  # type: ignore[attr-defined]
    gi_repo = types.ModuleType("gi.repository")
    gi_repo.Gtk = gtk_mod  # type: ignore[attr-defined]
    gi_repo.Gdk = gdk_mod  # type: ignore[attr-defined]
    gi_repo.GdkPixbuf = gdkpixbuf_mod  # type: ignore[attr-defined]
    gi_repo.Gio = gio_mod  # type: ignore[attr-defined]
    gi_repo.GLib = glib_mod  # type: ignore[attr-defined]
    gi_repo.Pango = pango_mod  # type: ignore[attr-defined]
    gi_repo.PangoCairo = pangocairo_mod  # type: ignore[attr-defined]
    gi_repo.GObject = gobject_mod  # type: ignore[attr-defined]

    cairo_mod = types.ModuleType("cairo")
    cairo_mod.FORMAT_ARGB32 = 0  # type: ignore[attr-defined]
    cairo_mod.LINE_CAP_ROUND = 1  # type: ignore[attr-defined]
    cairo_mod.LINE_CAP_SQUARE = 2  # type: ignore[attr-defined]
    cairo_mod.LINE_JOIN_MITER = 0  # type: ignore[attr-defined]
    cairo_mod.LINE_JOIN_ROUND = 1  # type: ignore[attr-defined]
    cairo_mod.FILTER_BEST = 2  # type: ignore[attr-defined]
    cairo_mod.FILTER_NEAREST = 3  # type: ignore[attr-defined]
    cairo_mod.FILTER_BILINEAR = 4  # type: ignore[attr-defined]
    cairo_mod.EXTEND_REPEAT = 1  # type: ignore[attr-defined]
    cairo_mod.ImageSurface = _Dummy  # type: ignore[attr-defined]
    cairo_mod.SurfacePattern = _Dummy  # type: ignore[attr-defined]
    cairo_mod.Context = _Dummy  # type: ignore[attr-defined]

    return {
        "gi": gi_mod,
        "gi.repository": gi_repo,
        "cairo": cairo_mod,
    }


def _load_headless(
    mod_name: str,
    file_path: Path,
    extra_paths: list[Path] | None = None,
) -> tuple[Any, dict[str, Any]]:
    """Import a GTK4 app module headlessly while leaving sys.modules / sys.path spotless."""
    stubs = _make_gtk_stubs()
    saved_modules: dict[str, Any] = {}
    saved_common: dict[str, Any] = {
        k: v for k, v in sys.modules.items() if k == "common" or k.startswith("common.")
    }
    saved_path = list(sys.path)
    try:
        for k in list(saved_common.keys()):
            sys.modules.pop(k, None)
        for k, v in stubs.items():
            saved_modules[k] = sys.modules.get(k)
            sys.modules[k] = v
        if extra_paths:
            for p in reversed(extra_paths):
                sp = str(p)
                if sp not in sys.path:
                    sys.path.insert(0, sp)
        spec = importlib.util.spec_from_file_location(mod_name, file_path)
        assert spec and spec.loader
        mod = importlib.util.module_from_spec(spec)
        sys.modules[mod_name] = mod
        spec.loader.exec_module(mod)
        return mod, stubs
    finally:
        sys.path[:] = saved_path
        for k in [m for m in list(sys.modules) if m == "common" or m.startswith("common.")]:
            sys.modules.pop(k, None)
        for k, v in saved_common.items():
            sys.modules[k] = v
        for k, prev in saved_modules.items():
            if prev is None:
                sys.modules.pop(k, None)
            else:
                sys.modules[k] = prev
        sys.modules.pop(mod_name, None)


def _enter_number(eng: Any, text: str) -> None:
    """Feed a decimal/programmer numeric string into CalcEngine digit-by-digit."""
    neg = text.startswith("-")
    body = text[1:] if neg else text
    if neg and eng.mode == "programmer" and eng.prog_base == 10:
        eng.negate()
    for ch in body:
        if ch == ".":
            eng.input_decimal_point()
        else:
            eng.input_digit(ch)
    if neg and not (eng.mode == "programmer" and eng.prog_base == 10):
        eng.negate()


# ===========================================================================
# 1. Classic Accessories Runtime Behavioral Tests
# ===========================================================================


class TestCalculatorRuntimeBehavior(unittest.TestCase):
    """Runtime behavioral suite for CalcEngine across Standard, Scientific & Programmer modes."""

    @classmethod
    def setUpClass(cls) -> None:
        cls.calc_mod, _ = _load_headless(
            "_w12p3_calc",
            SRC_DIR / "apps" / "calc" / "aero7_calc.py",
            extra_paths=[SRC_DIR / "apps", SRC_DIR / "apps" / "common"],
        )

    def test_standard_arithmetic_immediate_precedence_and_chained_equals(self) -> None:
        eng = self.calc_mod.CalcEngine()
        eng.digit_grouping = False

        # Win7 Standard mode evaluates left-to-right (immediate execution): 2 + 3 * 4 = 20
        _enter_number(eng, "2")
        eng.input_operator("+")
        _enter_number(eng, "3")
        eng.input_operator("*")
        self.assertEqual(eng.current_dec, Decimal("5"))
        _enter_number(eng, "4")
        eng.evaluate()
        self.assertEqual(eng.current_dec, Decimal("20"))
        self.assertEqual(eng.get_display_text(), "20")

        # Chained '=' repeats last operator + RHS (* 4 -> 80 -> 320)
        eng.evaluate()
        self.assertEqual(eng.current_dec, Decimal("80"))
        eng.evaluate()
        self.assertEqual(eng.current_dec, Decimal("320"))

        # Operator replacement before entering RHS: 10 + - 3 = 7
        eng.clear_all()
        _enter_number(eng, "10")
        eng.input_operator("+")
        eng.input_operator("-")
        _enter_number(eng, "3")
        eng.evaluate()
        self.assertEqual(eng.current_dec, Decimal("7"))

        # Scientific mode respects mathematical precedence: 2 + 3 * 4 = 14, and (2 + 3) * 4 = 20
        eng.set_mode("scientific")
        eng.clear_all()
        _enter_number(eng, "2")
        eng.input_operator("+")
        _enter_number(eng, "3")
        eng.input_operator("*")
        _enter_number(eng, "4")
        eng.evaluate()
        self.assertEqual(eng.current_dec, Decimal("14"))

        eng.clear_all()
        eng.input_open_paren()
        _enter_number(eng, "2")
        eng.input_operator("+")
        _enter_number(eng, "3")
        eng.input_close_paren()
        eng.input_operator("*")
        _enter_number(eng, "4")
        eng.evaluate()
        self.assertEqual(eng.current_dec, Decimal("20"))

    def test_scientific_trig_units_factorial_power_sqrt_and_divzero_recovery(self) -> None:
        eng = self.calc_mod.CalcEngine()
        eng.set_mode("scientific")
        eng.digit_grouping = False

        # DEG: sin(30)=0.5, cos(60)=0.5, tan(45)=1, tan(90)=error
        eng.angle_mode = "deg"
        for angle, fn, expected in (("30", "sin", 0.5), ("60", "cos", 0.5), ("45", "tan", 1.0)):
            eng.clear_all()
            _enter_number(eng, angle)
            eng.apply_unary(fn)
            self.assertIsNone(eng.error_key)
            self.assertAlmostEqual(float(eng.current_dec), expected, places=9)

        eng.clear_all()
        _enter_number(eng, "90")
        eng.apply_unary("tan")
        self.assertEqual(eng.error_key, "err.invalid")

        # RAD: sin(pi/2)=1, cos(pi)=-1, tan(pi/4)=1
        eng.clear_all()
        eng.angle_mode = "rad"
        eng.insert_constant("pi")
        eng.input_operator("/")
        _enter_number(eng, "2")
        eng.evaluate()
        eng.apply_unary("sin")
        self.assertIsNone(eng.error_key)
        self.assertAlmostEqual(float(eng.current_dec), 1.0, places=9)

        eng.clear_all()
        eng.insert_constant("pi")
        eng.apply_unary("cos")
        self.assertIsNone(eng.error_key)
        self.assertAlmostEqual(float(eng.current_dec), -1.0, places=9)

        eng.clear_all()
        eng.insert_constant("pi")
        eng.input_operator("/")
        _enter_number(eng, "4")
        eng.evaluate()
        eng.apply_unary("tan")
        self.assertIsNone(eng.error_key)
        self.assertAlmostEqual(float(eng.current_dec), 1.0, places=9)

        # GRAD: sin(100)=1, cos(200)=-1, tan(50)=1, tan(100)=error
        eng.angle_mode = "grad"
        for angle, fn, expected in (("100", "sin", 1.0), ("200", "cos", -1.0), ("50", "tan", 1.0)):
            eng.clear_all()
            _enter_number(eng, angle)
            eng.apply_unary(fn)
            self.assertIsNone(eng.error_key)
            self.assertAlmostEqual(float(eng.current_dec), expected, places=9)

        eng.clear_all()
        _enter_number(eng, "100")
        eng.apply_unary("tan")
        self.assertEqual(eng.error_key, "err.invalid")

        # Factorial, power, sqrt
        eng.clear_all()
        _enter_number(eng, "5")
        eng.apply_unary("fact")
        self.assertEqual(eng.current_dec, Decimal("120"))

        eng.clear_all()
        _enter_number(eng, "0")
        eng.apply_unary("fact")
        self.assertEqual(eng.current_dec, Decimal("1"))

        eng.clear_all()
        _enter_number(eng, "2")
        eng.input_operator("pow")
        _enter_number(eng, "10")
        eng.evaluate()
        self.assertEqual(eng.current_dec, Decimal("1024"))

        eng.clear_all()
        _enter_number(eng, "144")
        eng.apply_unary("sqrt")
        self.assertEqual(eng.current_dec, Decimal("12"))

        eng.clear_all()
        _enter_number(eng, "-9")
        eng.apply_unary("sqrt")
        self.assertEqual(eng.error_key, "err.invalid")

        # Divide-by-zero error & clean recovery via clear_all()
        eng.clear_all()
        _enter_number(eng, "5")
        eng.input_operator("/")
        _enter_number(eng, "0")
        eng.evaluate()
        self.assertEqual(eng.error_key, "err.div_zero")
        self.assertEqual(eng.get_display_text(), "err.div_zero")
        # Operator while in error state must not crash or clear error silently
        eng.input_operator("+")
        self.assertEqual(eng.error_key, "err.div_zero")

        eng.clear_all()
        self.assertIsNone(eng.error_key)
        self.assertEqual(eng.get_display_text(), "0")
        _enter_number(eng, "7")
        eng.input_operator("*")
        _enter_number(eng, "6")
        eng.evaluate()
        self.assertIsNone(eng.error_key)
        self.assertEqual(eng.current_dec, Decimal("42"))

    def test_memory_operations_ms_mplus_mminus_mr_mc(self) -> None:
        eng = self.calc_mod.CalcEngine()
        self.assertFalse(eng.has_memory())

        _enter_number(eng, "25")
        eng.mem_store()
        self.assertTrue(eng.has_memory())
        self.assertEqual(eng.memory, Decimal("25"))

        _enter_number(eng, "10")
        eng.mem_add()
        self.assertEqual(eng.memory, Decimal("35"))

        _enter_number(eng, "5")
        eng.mem_sub()
        self.assertEqual(eng.memory, Decimal("30"))

        # Memory persists across clear_all()
        eng.clear_all()
        self.assertTrue(eng.has_memory())
        eng.mem_recall()
        self.assertEqual(eng.current_dec, Decimal("30"))

        eng.mem_clear()
        self.assertFalse(eng.has_memory())
        self.assertIsNone(eng.memory)
        eng.mem_recall()
        self.assertEqual(eng.current_dec, Decimal("0"))

    def test_programmer_bases_and_bitwise_ops_across_all_word_widths(self) -> None:
        eng = self.calc_mod.CalcEngine()
        eng.set_mode("programmer")
        eng.digit_grouping = False
        eng.set_prog_bits(32)
        eng.set_prog_base(10)

        # Base conversions: 255 -> HEX FF, OCT 377, BIN 11111111
        _enter_number(eng, "255")
        eng.set_prog_base(16)
        self.assertEqual(eng.get_display_text(), "FF")
        eng.set_prog_base(8)
        self.assertEqual(eng.get_display_text(), "377")
        eng.set_prog_base(2)
        self.assertEqual(eng.get_display_text(), "11111111")
        # Out-of-radix digits are rejected cleanly
        eng.input_digit("2")
        self.assertEqual(eng.current_int, 255)
        eng.toggle_bit(0)
        self.assertEqual(eng.current_int, 254)

        # Bitwise ops across BYTE (8), WORD (16), DWORD (32), QWORD (64)
        for bits in (8, 16, 32, 64):
            mask = (1 << bits) - 1
            int_min = -(1 << (bits - 1))

            eng.set_prog_bits(bits)
            eng.set_prog_base(16)

            # And: 0xF0 And 0x3C = 0x30 (48)
            eng.clear_all()
            _enter_number(eng, "F0")
            eng.input_operator("And")
            _enter_number(eng, "3C")
            eng.evaluate()
            self.assertEqual(eng.get_unsigned_int(), 0x30, f"And failed for {bits}-bit")

            # Or: 0xA0 Or 0x05 = 0xA5
            eng.clear_all()
            _enter_number(eng, "A0")
            eng.input_operator("Or")
            _enter_number(eng, "5")
            eng.evaluate()
            self.assertEqual(eng.get_unsigned_int(), 0xA5, f"Or failed for {bits}-bit")

            # Xor: 0xFF Xor 0x0F = 0xF0
            eng.clear_all()
            _enter_number(eng, "FF")
            eng.input_operator("Xor")
            _enter_number(eng, "F")
            eng.evaluate()
            self.assertEqual(eng.get_unsigned_int(), 0xF0, f"Xor failed for {bits}-bit")

            # Not: ~0 = -1 (all 1-bits unsigned)
            eng.clear_all()
            _enter_number(eng, "0")
            eng.apply_unary("Not")
            self.assertEqual(eng.current_int, -1, f"Not signed failed for {bits}-bit")
            self.assertEqual(eng.get_unsigned_int(), mask, f"Not unsigned mask failed for {bits}-bit")

            # Lsh: 1 << (bits - 1) == INT_MIN; 1 << bits == 0
            eng.clear_all()
            eng.set_prog_base(10)
            _enter_number(eng, "1")
            eng.input_operator("Lsh")
            _enter_number(eng, str(bits - 1))
            eng.evaluate()
            self.assertEqual(eng.current_int, int_min, f"Lsh sign-bit failed for {bits}-bit")

            # Rsh: arithmetic right shift of INT_MIN by 1 preserves sign bit
            eng.input_operator("Rsh")
            _enter_number(eng, "1")
            eng.evaluate()
            self.assertEqual(eng.current_int, int_min >> 1, f"Rsh arithmetic failed for {bits}-bit")

            # Positive Rsh: 16 >> 2 == 4
            eng.clear_all()
            _enter_number(eng, "16")
            eng.input_operator("Rsh")
            _enter_number(eng, "2")
            eng.evaluate()
            self.assertEqual(eng.current_int, 4, f"Positive Rsh failed for {bits}-bit")


class TestNotepadRuntimeBehavior(unittest.TestCase):
    """Runtime behavioral suite for Notepad encoding, EOL, atomic save, and print tokens."""

    @classmethod
    def setUpClass(cls) -> None:
        cls.np_mod, _ = _load_headless(
            "_w12p3_notepad",
            SRC_DIR / "apps" / "notepad" / "aero7_notepad.py",
            extra_paths=[SRC_DIR / "apps", SRC_DIR / "apps" / "common"],
        )

    def test_encoding_detection_and_roundtrip_including_80kb_ascii_prefix_gb18030(self) -> None:
        sample = "Aero7 Notepad 测试文档\nLine 2: 玻璃效果"
        cases = [
            ("UTF-8", sample.encode("utf-8")),
            ("UTF-8-BOM", sample.encode("utf-8-sig")),
            ("UTF-16 LE", b"\xff\xfe" + sample.encode("utf-16-le")),
            ("UTF-16 BE", b"\xfe\xff" + sample.encode("utf-16-be")),
        ]
        for expected_label, raw in cases:
            decoded, label = self.np_mod.detect_and_decode(raw)
            self.assertEqual(label, expected_label, f"Failed detection for {expected_label}")
            self.assertEqual(decoded, sample)
            re_encoded, actual_label = self.np_mod.encode_text(decoded, label, strict=True)
            self.assertEqual(actual_label, expected_label)
            self.assertEqual(re_encoded, raw)

        # >80KB ASCII prefix followed by GB18030 Chinese prose (exceeds 65,536-char initial window)
        long_ascii_gb = ("# header line\n" * 6_200) + "系统初始化完成，窗口毛玻璃与文字编码检测正常。"
        self.assertGreater(len(long_ascii_gb), 80_000)
        gb_bytes = long_ascii_gb.encode("gb18030")
        decoded_gb, label_gb = self.np_mod.detect_and_decode(gb_bytes)
        self.assertEqual(label_gb, "GBK")
        self.assertEqual(decoded_gb, long_ascii_gb)
        re_gb, re_label = self.np_mod.encode_text(decoded_gb, label_gb, strict=True)
        self.assertEqual(re_label, "GBK")
        self.assertEqual(re_gb, gb_bytes)

        # Lossy encoding guard
        self.assertFalse(self.np_mod.can_encode_text("中文测试", "Latin-1"))
        with self.assertRaises(UnicodeEncodeError):
            self.np_mod.encode_text("中文测试", "Latin-1", strict=True)
        fb_bytes, fb_label = self.np_mod.encode_text("中文测试", "Latin-1", strict=False)
        self.assertEqual(fb_label, "UTF-8")
        self.assertEqual(fb_bytes.decode("utf-8"), "中文测试")

    def test_eol_detection_and_preservation(self) -> None:
        for eol_label, sep in (("CRLF", "\r\n"), ("LF", "\n"), ("CR", "\r")):
            doc = f"alpha{sep}beta{sep}gamma{sep}"
            detected = self.np_mod.detect_line_ending(doc)
            self.assertEqual(detected, eol_label)
            normalized = self.np_mod.normalize_to_lf(doc)
            self.assertEqual(normalized, "alpha\nbeta\ngamma\n")
            restored = self.np_mod.apply_line_ending(normalized, detected)
            self.assertEqual(restored, doc)

        self.assertEqual(self.np_mod.detect_line_ending("single line without newline"), "LF")

    def test_atomic_write_and_write_to_path_preserve_original_on_error(self) -> None:
        with tempfile.TemporaryDirectory(prefix="w12p3_notepad_") as td:
            root = Path(td)
            target = root / "doc.txt"
            original = b"original-important-data\r\n"
            target.write_bytes(original)

            # 1. Direct _atomic_write_bytes error leaves original intact and cleans up temp file
            with mock.patch.object(self.np_mod.os, "replace", side_effect=OSError("simulated disk full")):
                with self.assertRaises(OSError):
                    self.np_mod._atomic_write_bytes(target, b"corrupted-partial")
            self.assertEqual(target.read_bytes(), original)
            leftovers = list(root.glob(".aero7-notepad-*.tmp"))
            self.assertEqual(leftovers, [], f"Temp files leaked after error: {leftovers}")

            # 2. Aero7NotepadWindow._write_to_path preserves file on error & updates state on success
            class _FakeBuffer:
                def __init__(self, text: str) -> None:
                    self._text = text
                    self.modified = True

                def get_bounds(self) -> tuple[int, int]:
                    return (0, len(self._text))

                def get_text(self, _s: int, _e: int, _inc: bool) -> str:
                    return self._text

                def set_modified(self, flag: bool) -> None:
                    self.modified = flag

            win = self.np_mod.Aero7NotepadWindow.__new__(self.np_mod.Aero7NotepadWindow)
            win.buffer = _FakeBuffer("line1\nline2\n")
            win.encoding = "UTF-8"
            win.line_ending = "CRLF"
            win.current_path = target
            win.i18n = types.SimpleNamespace(t=lambda k, **kw: f"{k}:{kw}")
            win._update_title = lambda: None
            win._update_status_all = lambda: None

            saved_callbacks: list[bool] = []
            errors_shown: list[tuple[Any, ...]] = []
            with (
                mock.patch.object(self.np_mod, "_atomic_write_bytes", side_effect=OSError("EACCES")),
                mock.patch.object(
                    self.np_mod,
                    "show_info_dialog",
                    side_effect=lambda *a, **kw: errors_shown.append(a),
                ),
            ):
                ok = win._write_to_path(target, on_saved=lambda: saved_callbacks.append(True))
            self.assertFalse(ok)
            self.assertEqual(len(errors_shown), 1)
            self.assertEqual(saved_callbacks, [])
            self.assertTrue(win.buffer.modified)
            self.assertEqual(target.read_bytes(), original)

            # Successful atomic save converts LF buffer to CRLF and clears modified flag
            ok_real = win._write_to_path(target, on_saved=lambda: saved_callbacks.append(True))
            self.assertTrue(ok_real)
            self.assertEqual(saved_callbacks, [True])
            self.assertFalse(win.buffer.modified)
            self.assertEqual(target.read_bytes(), b"line1\r\nline2\r\n")
            self.assertEqual(list(root.glob(".aero7-notepad-*.tmp")), [])

    def test_print_header_footer_token_expansion(self) -> None:
        now = datetime(2026, 12, 14, 9, 5, 0)
        expand = self.np_mod.Aero7NotepadWindow._expand_print_tokens

        out = expand(
            "&f | Page &p | &d &t | A&&B | &F &P",
            doc_name="report.txt",
            page_num=4,
            now=now,
        )
        self.assertEqual(out, "report.txt | Page 4 | 2026-12-14 09:05 | A&B | report.txt 4")

        # Single-pass guarantee: tokens embedded inside filename must NOT be re-expanded
        tricky = expand(
            "&f :: &p",
            doc_name="R&D_&p_&d_&t_&&.txt",
            page_num=2,
            now=now,
        )
        self.assertEqual(tricky, "R&D_&p_&d_&t_&&.txt :: 2")


class TestPhotoViewerRuntimeBehavior(unittest.TestCase):
    """Runtime behavioral suite for Photo Viewer scanning, sorting, zoom & RGBA byte-budget cache."""

    @classmethod
    def setUpClass(cls) -> None:
        cls.pv_mod, _ = _load_headless(
            "_w12p3_photoviewer",
            SRC_DIR / "apps" / "photoviewer" / "aero7_photoviewer.py",
            extra_paths=[SRC_DIR / "apps", SRC_DIR / "apps" / "common"],
        )

    def test_sibling_scanning_filters_non_images_and_sorts_naturally(self) -> None:
        win = self.pv_mod.Aero7PhotoViewerWindow.__new__(self.pv_mod.Aero7PhotoViewerWindow)
        with tempfile.TemporaryDirectory(prefix="w12p3_pv_scan_") as td:
            root = Path(td)
            for fname in (
                "img10.png",
                "img2.png",
                "img1.JPG",
                "img20.webp",
                "vector.svg",
                "notes.txt",
                "readme.md",
                "archive.zip",
                ".secret.png",
            ):
                (root / fname).write_bytes(b"stub")
            (root / "folder.png").mkdir()

            siblings = win._scan_siblings(root / "img2.png")
            names = [p.name for p in siblings]
            self.assertEqual(names, ["img1.JPG", "img2.png", "img10.png", "img20.webp", "vector.svg"])
            self.assertLess(names.index("img2.png"), names.index("img10.png"))
            for excluded in ("notes.txt", "readme.md", "archive.zip", ".secret.png", "folder.png"):
                self.assertNotIn(excluded, names)

            # Opening a hidden image directly includes hidden image siblings
            hidden_siblings = [p.name for p in win._scan_siblings(root / ".secret.png")]
            self.assertIn(".secret.png", hidden_siblings)

    def test_non_standard_extension_siblings_magic_sniff_and_mp4_auto_skip(self) -> None:
        """Non-standard extensions (e.g. PhotoGallery `.original`) support Prev/Next, skip MP4s & avoid FILTER_BEST."""
        pv = self.pv_mod
        with tempfile.TemporaryDirectory(prefix="w12p3_pv_orig_") as td:
            root = Path(td)
            jpeg_hdr = b"\xff\xd8\xff\xe0" + b"\x00" * 28
            png_hdr = b"\x89PNG\r\n\x1a\n" + b"\x00" * 24
            webp_hdr = b"RIFF\x24\x00\x00\x00WEBP" + b"\x00" * 20
            mp4_hdr = b"\x00\x00\x00\x18ftypmp42\x00\x00\x00\x00mp42isom" + b"\x00" * 8
            avif_hdr = b"\x00\x00\x00\x18ftypavif\x00\x00\x00\x00mif1avif" + b"\x00" * 8

            (root / "1.original").write_bytes(jpeg_hdr)
            (root / "2.original").write_bytes(png_hdr)
            (root / "10.original").write_bytes(webp_hdr)
            (root / "2414.original").write_bytes(mp4_hdr)
            (root / "11.original").write_bytes(avif_hdr)
            (root / "notes.txt").write_text("hello", encoding="utf-8")

            self.assertEqual(pv.sniff_image_format(root / "1.original"), "JPEG")
            self.assertEqual(pv.sniff_image_format(root / "2.original"), "PNG")
            self.assertEqual(pv.sniff_image_format(root / "10.original"), "WEBP")
            self.assertEqual(pv.sniff_image_format(root / "11.original"), "AVIF")
            self.assertIsNone(pv.sniff_image_format(root / "2414.original"))
            self.assertIsNone(pv.sniff_image_format(root / "notes.txt"))

            win = pv.Aero7PhotoViewerWindow.__new__(pv.Aero7PhotoViewerWindow)
            siblings = win._scan_siblings(root / "1.original")
            names = [p.name for p in siblings]
            self.assertEqual(names, ["1.original", "2.original", "10.original", "11.original", "2414.original"])
            self.assertNotIn("notes.txt", names)

            # Wrapping Prev from 1.original skips 2414.original (MP4) and lands on 11.original
            loaded: list[Path] = []
            win.siblings = list(siblings)
            win.current_index = 0
            win.current_path = siblings[0]
            win._pixbuf = object()
            win.slideshow_active = False
            win.slideshow_paused = False
            win._rotation_dirty = False
            win._rot_prompt_open = False
            win._preload_cache = types.SimpleNamespace(evict=lambda _p: None)
            win._update_status_only = lambda: False
            win._sync_controls = lambda: None
            win.load_path = lambda p, **_kw: (loaded.append(p), setattr(win, "current_path", p), True)[2]

            win.go_prev()
            self.assertEqual([p.name for p in loaded], ["11.original"])
            self.assertNotIn("2414.original", [p.name for p in win.siblings])

            win.go_next()
            self.assertEqual([p.name for p in loaded], ["11.original", "1.original"])

            # Verify canvas downscaling uses progressive 2x bilinear mipmap (never slow Cairo FILTER_BEST)
            pv_src = (SRC_DIR / "apps" / "photoviewer" / "aero7_photoviewer.py").read_text(encoding="utf-8")
            m = re.search(r"def _get_scaled_display_surface\(.*?\n    def ", pv_src, flags=re.DOTALL)
            self.assertIsNotNone(m)
            self.assertNotIn("cairo.FILTER_BEST", m.group(0))
            self.assertIn("cairo.FILTER_BILINEAR", m.group(0))
            self.assertIn("defer_load=True", pv_src)

    def test_zoom_clamping_fit_scale_and_zoom_step_helpers(self) -> None:
        win = self.pv_mod.Aero7PhotoViewerWindow.__new__(self.pv_mod.Aero7PhotoViewerWindow)
        win.canvas = types.SimpleNamespace(
            get_width=lambda: 800,
            get_height=lambda: 600,
            queue_draw=lambda: None,
        )
        win.fit_glyph = types.SimpleNamespace(queue_draw=lambda: None)
        win._cairo_surface = object()
        win._img_w = 1600
        win._img_h = 1200
        win.fit_mode = True
        win.zoom = 1.0
        win.pan_x = 0.0
        win.pan_y = 0.0
        win.slideshow_active = False
        win._display_cache = OrderedDict()
        win._last_reported_pct = -1
        win._update_status_only = lambda: None
        win._update_canvas_cursor = lambda: None
        win._update_fit_tooltip = lambda: None

        # Fit scale shrinks 1600x1200 into (800-56)x(600-56), and never upscales small images
        fit_large = win._compute_fit_scale(800.0, 600.0)
        self.assertAlmostEqual(fit_large, 544.0 / 1200.0, places=6)
        self.assertAlmostEqual(win._compute_fit_scale(800.0, 600.0, img_w=200, img_h=150), 1.0, places=6)

        # Hard clamping to [MIN_ZOOM, MAX_ZOOM]
        win.set_zoom(99.0)
        self.assertFalse(win.fit_mode)
        self.assertAlmostEqual(win.zoom, self.pv_mod.MAX_ZOOM)

        win.set_zoom(0.001)
        self.assertAlmostEqual(win.zoom, self.pv_mod.MIN_ZOOM)

        # Incremental zoom_step & boundary clamping
        win.set_zoom(2.0)
        win.zoom_step(1.25)
        self.assertAlmostEqual(win.zoom, 2.5, places=6)
        win.zoom_step(10.0)
        self.assertAlmostEqual(win.zoom, self.pv_mod.MAX_ZOOM)
        win.zoom_step(0.0001)
        self.assertAlmostEqual(win.zoom, self.pv_mod.MIN_ZOOM)

        # Actual size <-> Fit toggle
        win.set_fit_mode()
        self.assertTrue(win.fit_mode)
        win.toggle_actual_fit()
        self.assertFalse(win.fit_mode)
        self.assertAlmostEqual(win.zoom, 1.0)
        win.toggle_actual_fit()
        self.assertTrue(win.fit_mode)

    def test_preload_cache_rgba_byte_budget_lru_eviction_and_stale_invalidation(self) -> None:
        mb = 1024 * 1024
        budget = 20 * mb
        single_cap = 12 * mb
        cache = self.pv_mod.PhotoPreloadCache(
            max_entries=10,
            max_decoded_bytes=budget,
            single_max_decoded_bytes=single_cap,
        )
        self.addCleanup(cache.shutdown)

        def _make_entry(path: Path, decoded_bytes: int) -> Any:
            st = path.stat()
            return self.pv_mod._DecodedImage(
                pixbuf=object(),
                img_w=1000,
                img_h=1000,
                has_alpha=True,
                file_size=st.st_size,
                file_mtime=st.st_mtime,
                mtime_ns=st.st_mtime_ns,
                file_format="PNG",
                decoded_bytes=decoded_bytes,
            )

        with tempfile.TemporaryDirectory(prefix="w12p3_pv_cache_") as td:
            root = Path(td)
            paths = [root / f"img_{i}.png" for i in range(4)]
            for idx, p in enumerate(paths):
                p.write_bytes(f"img-payload-{idx}".encode("ascii"))

            # Put p0 (9 MiB) + p1 (9 MiB) = 18 MiB <= 20 MiB
            cache.put(paths[0], _make_entry(paths[0], 9 * mb))
            cache.put(paths[1], _make_entry(paths[1], 9 * mb))
            self.assertEqual(cache._total_decoded_bytes, 18 * mb)

            # Touch p0 so p1 becomes LRU
            self.assertIsNotNone(cache.get(paths[0]))

            # Put p2 (9 MiB) -> exceeds 20 MiB budget, must evict LRU p1 while retaining p0 and p2
            cache.put(paths[2], _make_entry(paths[2], 9 * mb))
            self.assertLessEqual(cache._total_decoded_bytes, budget)
            self.assertEqual(cache._total_decoded_bytes, 18 * mb)
            self.assertIsNone(cache.get(paths[1]))
            self.assertIsNotNone(cache.get(paths[0]))
            self.assertIsNotNone(cache.get(paths[2]))

            # Single entry exceeding single_cap (15 MiB > 12 MiB) is rejected without evicting live cache
            cache.put(paths[3], _make_entry(paths[3], 15 * mb))
            self.assertIsNone(cache.get(paths[3]))
            self.assertEqual(cache._total_decoded_bytes, 18 * mb)
            self.assertIsNotNone(cache.get(paths[0]))
            self.assertIsNotNone(cache.get(paths[2]))

            # On-disk modification invalidates cached entry & reclaims accounted bytes
            paths[0].write_bytes(b"modified-payload-much-longer-than-before")
            self.assertIsNone(cache.get(paths[0]))
            self.assertEqual(cache._total_decoded_bytes, 9 * mb)


class TestSnippingToolRuntimeBehavior(unittest.TestCase):
    """Runtime behavioral suite for Snipping Tool strokes, undo/redo cap, eraser batch & crop mapping."""

    @classmethod
    def setUpClass(cls) -> None:
        cls.sn_mod, _ = _load_headless(
            "_w12p3_snipping",
            SRC_DIR / "apps" / "snipping" / "aero7_snipping.py",
            extra_paths=[SRC_DIR / "apps", SRC_DIR / "apps" / "common"],
        )

    def _make_editor_win(self) -> Any:
        win = self.sn_mod.Aero7SnippingWindow.__new__(self.sn_mod.Aero7SnippingWindow)
        win.strokes = []
        win._undo_stack = []
        win._redo_stack = []
        win._eraser_drag_removed = []
        win._eraser_prev = None
        win._ink_cache_dirty = False
        win._ink_cache_surface = None
        win._base_surface = object()
        win._img_w = 500
        win._img_h = 400
        win._img_origin_x = 0.0
        win._img_origin_y = 0.0
        win._drag_start_x = 0.0
        win._drag_start_y = 0.0
        win.active_tool = "pen"
        win.pen_width = 4
        win._active_stroke = None
        win.canvas = types.SimpleNamespace(queue_draw=lambda: None)
        win._sync_ui_state = lambda: None
        win._update_editor_status = lambda: None
        win._current_pen_rgb = lambda: (0.9, 0.1, 0.1)
        return win

    def test_stroke_models_arrow_geometry_and_hit_testing(self) -> None:
        Stroke = self.sn_mod.Stroke

        # Color hex roundtrip
        rgb = self.sn_mod._hex_to_rgb("#1464D6")
        self.assertIsNotNone(rgb)
        assert rgb is not None
        self.assertEqual(self.sn_mod._rgb_to_hex(rgb), "#1464D6")
        self.assertIsNone(self.sn_mod._hex_to_rgb("bad"))

        # Pen stroke hit test
        pen = Stroke(kind="pen", color=(1.0, 0.0, 0.0), alpha=1.0, width=4.0, points=[(10, 50), (100, 50)])
        self.assertTrue(self.sn_mod.stroke_hit_test(pen, 50, 40, 50, 60))
        self.assertFalse(self.sn_mod.stroke_hit_test(pen, 50, 200, 80, 200))

        # Rectangle stroke hits perimeter edges, NOT hollow interior far from edges
        rect = Stroke(kind="rect", color=(0.0, 0.0, 1.0), alpha=1.0, width=4.0, points=[(20, 20), (220, 220)])
        self.assertTrue(self.sn_mod.stroke_hit_test(rect, 100, 18, 100, 24))
        self.assertFalse(self.sn_mod.stroke_hit_test(rect, 110, 110, 130, 130))

        # Arrow geometry & hit test (shaft + arrowhead barbs)
        shaft_end, left_b, right_b = self.sn_mod._arrow_geometry(0.0, 100.0, 120.0, 100.0, 4.0)
        self.assertGreater(shaft_end[0], 0.0)
        self.assertLess(shaft_end[0], 120.0)
        self.assertAlmostEqual(shaft_end[1], 100.0, places=6)
        self.assertAlmostEqual(left_b[0], right_b[0], places=6)
        self.assertAlmostEqual(left_b[1] - 100.0, -(right_b[1] - 100.0), places=6)

        arrow = Stroke(kind="arrow", color=(0.0, 0.0, 0.0), alpha=1.0, width=4.0, points=[(0, 100), (120, 100)])
        self.assertTrue(self.sn_mod.stroke_hit_test(arrow, 60, 95, 60, 105))
        self.assertTrue(self.sn_mod.stroke_hit_test(arrow, left_b[0], left_b[1], left_b[0] + 1, left_b[1]))
        self.assertFalse(self.sn_mod.stroke_hit_test(arrow, 60, 10, 80, 10))

    def test_undo_redo_stack_cap_and_grouped_erase_undo(self) -> None:
        Stroke = self.sn_mod.Stroke
        win = self._make_editor_win()

        # 1. Undo/Redo stack strictly capped at MAX_UNDO_STACK (100)
        self.assertEqual(self.sn_mod.MAX_UNDO_STACK, 100)
        for i in range(125):
            st = Stroke(kind="pen", color=(0.0, 0.0, 0.0), alpha=1.0, width=2.0, points=[(float(i), 10.0), (float(i), 20.0)])
            win.strokes.append(st)
            win._push_undo(("add", st))
        self.assertEqual(len(win._undo_stack), 100)
        # Oldest 25 entries evicted; first remaining undo entry is stroke #25
        self.assertEqual(win._undo_stack[0][1].points[0][0], 25.0)
        self.assertEqual(win._undo_stack[-1][1].points[0][0], 124.0)

        # Redo stack also strictly capped at 100
        for i in range(115):
            st = Stroke(kind="pen", color=(0.0, 0.0, 0.0), alpha=1.0, width=2.0, points=[(float(i), 0.0)])
            win._push_redo(("add", st))
        self.assertEqual(len(win._redo_stack), 100)

        # 2. Grouped erase drag produces a single undo/redo batch preserving exact stroke order
        win2 = self._make_editor_win()
        s0 = Stroke(kind="pen", color=(1.0, 0.0, 0.0), alpha=1.0, width=4.0, points=[(30.0, 20.0), (30.0, 80.0)])
        s1 = Stroke(kind="rect", color=(0.0, 1.0, 0.0), alpha=1.0, width=4.0, points=[(20.0, 240.0), (140.0, 320.0)])
        s2 = Stroke(kind="arrow", color=(0.0, 0.0, 1.0), alpha=1.0, width=4.0, points=[(90.0, 20.0), (90.0, 80.0)])
        win2.strokes = [s0, s1, s2]

        win2.active_tool = "eraser"
        win2._on_canvas_drag_begin(None, 10.0, 50.0)
        win2._on_canvas_drag_update(None, 100.0, 0.0)  # sweeps x=10..110 at y=50, crossing s0 & s2
        win2._on_canvas_drag_end(None, 100.0, 0.0)

        self.assertEqual(win2.strokes, [s1])
        self.assertEqual(len(win2._undo_stack), 1)
        self.assertEqual(win2._undo_stack[0][0], "erase_batch")
        self.assertEqual(len(win2._undo_stack[0][1]), 2)

        # Single undo restores BOTH erased strokes in exact original positions [s0, s1, s2]
        win2.undo()
        self.assertEqual(win2.strokes, [s0, s1, s2])
        self.assertEqual(len(win2._undo_stack), 0)
        self.assertEqual(len(win2._redo_stack), 1)

        # Single redo removes BOTH again
        win2.redo()
        self.assertEqual(win2.strokes, [s1])
        self.assertEqual(len(win2._undo_stack), 1)

    def test_multimonitor_crop_coordinate_mapping_with_offsets_and_fractional_scale(self) -> None:
        class _FakeRect:
            def __init__(self, x: int, y: int, width: int, height: int) -> None:
                self.x, self.y, self.width, self.height = x, y, width, height

        class _FakeMonitor:
            def __init__(self, x: int, y: int, w: int, h: int, scale: float) -> None:
                self._geom = _FakeRect(x, y, w, h)
                self._scale = scale

            def get_geometry(self) -> _FakeRect:
                return self._geom

            def get_scale(self) -> float:
                return self._scale

        class _FakeMonitorList:
            def __init__(self, items: list[_FakeMonitor]) -> None:
                self._items = items

            def get_n_items(self) -> int:
                return len(self._items)

            def get_item(self, idx: int) -> _FakeMonitor:
                return self._items[idx]

        def _make_overlay(
            monitors: list[_FakeMonitor],
            active: _FakeMonitor,
            pb_w: int,
            pb_h: int,
            area_w: int,
            area_h: int,
        ) -> tuple[Any, list[tuple[int, int, int, int]], list[Any]]:
            ov = self.sn_mod.Aero7CropOverlay.__new__(self.sn_mod.Aero7CropOverlay)
            ov._mode = self.sn_mod.MODE_RECT
            ov._pb_w = pb_w
            ov._pb_h = pb_h
            ov._src_x = 0
            ov._src_y = 0
            ov._src_w = pb_w
            ov._src_h = pb_h
            ov._target_monitor = active
            ov._dragging = False
            ov._finished = False
            ov._start_x = 0.0
            ov._start_y = 0.0
            ov._cur_x = 0.0
            ov._cur_y = 0.0
            ov._free_pts = []
            ov.area = types.SimpleNamespace(
                get_width=lambda: area_w,
                get_height=lambda: area_h,
                queue_draw=lambda: None,
            )
            fake_display = types.SimpleNamespace(
                get_monitors=lambda: _FakeMonitorList(monitors),
                get_monitor_at_surface=lambda _s: active,
            )
            ov.get_display = lambda: fake_display
            ov.get_surface = lambda: object()
            ov.close = lambda: None

            crop_calls: list[tuple[int, int, int, int]] = []
            finished: list[Any] = []

            class _FakePixbuf:
                def new_subpixbuf(self, px: int, py: int, pw: int, ph: int) -> Any:
                    crop_calls.append((px, py, pw, ph))
                    return types.SimpleNamespace(copy=lambda: ("copied", px, py, pw, ph))

            ov._full_pixbuf = _FakePixbuf()
            ov._finish_with = lambda surf, poly: finished.append((surf, poly))
            return ov, crop_calls, finished

        # Case A: Non-zero positive offset (x=1920, y=120) @ integer 1.0x scale
        m_left = _FakeMonitor(0, 0, 1920, 1080, 1.0)
        m_right = _FakeMonitor(1920, 120, 2560, 1440, 1.0)
        ov_a, _, _ = _make_overlay([m_left, m_right], m_right, 4480, 1560, 2560, 1440)
        ov_a._update_monitor_region()
        self.assertEqual((ov_a._src_x, ov_a._src_y, ov_a._src_w, ov_a._src_h), (1920, 120, 2560, 1440))

        # Case B: Negative left monitor offset + fractional 1.25x HiDPI scale + rect crop
        m_neg = _FakeMonitor(-1920, 0, 1920, 1080, 1.25)
        m_main = _FakeMonitor(0, 0, 2048, 1152, 1.25)  # 2048x1152 logical -> 2560x1440 physical
        # Total logical: 3968x1152 -> stitched physical @1.25x: 4960x1440
        ov_b, crop_calls, finished = _make_overlay([m_neg, m_main], m_main, 4960, 1440, 2048, 1152)
        ov_b._update_monitor_region()
        self.assertEqual((ov_b._src_x, ov_b._src_y, ov_b._src_w, ov_b._src_h), (2400, 0, 2560, 1440))

        with mock.patch.object(self.sn_mod, "pixbuf_to_cairo_surface", side_effect=lambda pb: ("surf", pb)):
            ov_b._on_drag_begin(None, 100.0, 200.0)
            ov_b._on_drag_end(None, 400.0, 320.0)
        self.assertEqual(crop_calls, [(2525, 250, 500, 400)])
        self.assertEqual(len(finished), 1)

        # Case C: Single-monitor screenshot matching active monitor is NOT re-cropped
        ov_c, _, _ = _make_overlay([m_neg, m_main], m_main, 2560, 1440, 2048, 1152)
        ov_c._update_monitor_region()
        self.assertEqual((ov_c._src_x, ov_c._src_y, ov_c._src_w, ov_c._src_h), (0, 0, 2560, 1440))


class TestRunShutdownAndGadgetsRuntimeBehavior(unittest.TestCase):
    """Runtime behavioral suite for Run Dialog, Shutdown Dialog, and Gadgets Core."""

    @classmethod
    def setUpClass(cls) -> None:
        cls.run_mod, _ = _load_headless(
            "_w12p3_run",
            SRC_DIR / "apps" / "run" / "aero7_run.py",
            extra_paths=[SRC_DIR / "apps", SRC_DIR / "apps" / "common"],
        )
        cls.shutdown_mod, _ = _load_headless(
            "_w12p3_shutdown",
            SRC_DIR / "apps" / "shutdown" / "aero7_shutdown.py",
            extra_paths=[SRC_DIR / "apps", SRC_DIR / "apps" / "common"],
        )
        cls.gadgets_mod, _ = _load_headless(
            "_w12p3_gadgets_core",
            SRC_DIR / "apps" / "gadgets" / "gadgets_core.py",
        )

    def test_run_windows_alias_expansion_and_atomic_history(self) -> None:
        expected_aliases = {
            "cmd": "aero7-cmd",
            "calc": "aero7-calc",
            "notepad": "aero7-notepad",
            "control": "aero7-control-panel",
            "taskmgr": "aero7-taskmgr",
            "explorer": "aero7-explorer",
            "shutdown": "aero7-shutdown",
        }
        for alias, expected_candidate in expected_aliases.items():
            self.assertIn(alias, self.run_mod._WIN_ALIASES)
            cands, _prefix = self.run_mod._WIN_ALIASES[alias]
            self.assertTrue(
                any(expected_candidate in c for c in cands),
                f"Alias '{alias}' candidates {cands} missing '{expected_candidate}'",
            )

            # Verify live resolution for both bare alias and '.EXE' variant with extra arg
            for raw_cmd in (alias, f"{alias.upper()}.EXE --probe"):
                spawned: list[list[str]] = []
                with (
                    mock.patch.object(
                        self.run_mod,
                        "_resolve_first",
                        side_effect=lambda cs: f"/mock/bin/{Path(cs[0]).name}",
                    ),
                    mock.patch.object(
                        self.run_mod,
                        "_spawn_detached",
                        side_effect=lambda argv, as_admin=False: spawned.append(list(argv)),
                    ),
                ):
                    ok, err_key, _kw = self.run_mod.resolve_and_launch(raw_cmd)
                self.assertTrue(ok, f"Alias '{raw_cmd}' failed with {err_key}")
                self.assertIsNone(err_key)
                self.assertEqual(len(spawned), 1)
                self.assertIn(expected_candidate, spawned[0][0])
                if "--probe" in raw_cmd:
                    self.assertIn("--probe", spawned[0])

        # Unknown command returns clean err.not_found
        with (
            mock.patch.object(self.run_mod, "_resolve_executable", return_value=None),
        ):
            ok_u, err_u, kw_u = self.run_mod.resolve_and_launch("definitely_no_such_bin_xyz")
        self.assertFalse(ok_u)
        self.assertEqual(err_u, "err.not_found")
        self.assertEqual(kw_u.get("cmd"), "definitely_no_such_bin_xyz")

        # Atomic history save/load roundtrip, dedup, cap, and error preservation
        with tempfile.TemporaryDirectory(prefix="w12p3_run_hist_") as td:
            hist_path = Path(td) / "aero7-run-history.json"
            with mock.patch.object(self.run_mod, "HISTORY_PATH", hist_path):
                # Dedup + cap via record_history
                items: list[str] = []
                for i in range(self.run_mod.MAX_HISTORY + 10):
                    items = self.run_mod.record_history(items, f"cmd_{i}")
                self.assertEqual(len(items), self.run_mod.MAX_HISTORY)
                self.assertEqual(items[0], f"cmd_{self.run_mod.MAX_HISTORY + 9}")

                # Re-recording an existing entry promotes it to front without duplicating
                items = self.run_mod.record_history(items, "cmd_15")
                self.assertEqual(items[0], "cmd_15")
                self.assertEqual(items.count("cmd_15"), 1)
                self.assertEqual(len(items), self.run_mod.MAX_HISTORY)

                # Load roundtrip + dedup/strip on hand-crafted file
                self.assertEqual(self.run_mod.load_history(), items)
                hist_path.write_text(json.dumps(["  calc ", "notepad", "calc", "", "   "]), encoding="utf-8")
                self.assertEqual(self.run_mod.load_history(), ["calc", "notepad"])

                # Atomic write error preserves existing history file & cleans up temp file
                before_bytes = hist_path.read_bytes()
                with mock.patch.object(self.run_mod.os, "replace", side_effect=OSError("disk full")):
                    self.run_mod.save_history(["corrupted"])
                self.assertEqual(hist_path.read_bytes(), before_bytes)
                self.assertEqual(list(Path(td).glob(".aero7-run-hist-*.tmp")), [])

    def test_shutdown_canonical_order_cli_parsing_dry_run_and_persistence(self) -> None:
        sm = self.shutdown_mod
        self.assertEqual(
            sm.ACTIONS,
            ("switch-user", "logout", "restart", "sleep", "shutdown"),
        )
        self.assertEqual(sm.DEFAULT_ACTION, "shutdown")

        # CLI parsing (--action=, --action <val>, --dry-run / -n, --help, invalid)
        o1 = sm.parse_cli_args(["--action=sleep", "--dry-run"])
        self.assertEqual((o1.action, o1.dry_run, o1.show_help), ("sleep", True, False))

        o2 = sm.parse_cli_args(["--action", "reboot", "-n"])
        self.assertEqual((o2.action, o2.dry_run, o2.show_help), ("restart", True, False))

        o3 = sm.parse_cli_args(["--action=logoff", "--help"])
        self.assertEqual((o3.action, o3.show_help), ("logout", True))

        with mock.patch("sys.stderr", new=io.StringIO()):
            o4 = sm.parse_cli_args(["--action=unknown-xyz"])
        self.assertIsNone(o4.action)

        # Dry-run execution for all 5 actions never calls DBus or real CLI commands
        with (
            mock.patch.object(sm, "_dbus_call_sync", side_effect=AssertionError("DBus must not run in dry-run")),
            mock.patch.object(sm, "_run_cli_command", side_effect=AssertionError("CLI must not run in dry-run")),
            mock.patch("sys.stdout", new=io.StringIO()),
        ):
            for action in sm.ACTIONS:
                res = sm.execute_power_action(action, dry_run=True)
                self.assertTrue(res.ok)
                self.assertTrue(res.dry_run)
                self.assertEqual(res.action, action)
                self.assertEqual(res.method, "dry-run")
                self.assertTrue(len(res.detail) > 0)

        # Atomic last-action save/load roundtrip + corrupt JSON fallback
        with tempfile.TemporaryDirectory(prefix="w12p3_shutdown_") as td:
            prefs = Path(td) / "prefs.json"
            self.assertEqual(sm.load_last_action(prefs), "shutdown")
            self.assertTrue(sm.save_last_action("suspend", prefs))
            self.assertEqual(sm.load_last_action(prefs), "sleep")
            self.assertEqual(sm.resolve_initial_action(None, prefs), "sleep")
            self.assertEqual(sm.resolve_initial_action("reboot", prefs), "restart")
            prefs.write_text("{corrupt-json", encoding="utf-8")
            self.assertEqual(sm.load_last_action(prefs), "shutdown")

    def test_gadgets_config_atomic_roundtrip_corrupt_recovery_and_bin_path(self) -> None:
        gm = self.gadgets_mod
        with tempfile.TemporaryDirectory(prefix="w12p3_gadgets_") as td:
            home = Path(td)
            cfg_path = home / ".config" / "aero7-gadgets.json"

            # Save + load atomic roundtrip
            cfg = gm.GadgetsConfig(path=cfg_path, home=home)
            cfg.active_gadgets = ["clock", "cpumeter", "notes"]
            cfg.clock_face = 2
            cfg.cpu_style = 1
            cfg.calendar_expanded = True
            cfg.slideshow_interval = 30
            cfg.slideshow_shuffle = True
            cfg.set_position("clock", 120, 240)
            self.assertTrue(cfg.save())
            self.assertTrue(cfg_path.is_file())

            reloaded = gm.GadgetsConfig(path=cfg_path, home=home)
            self.assertEqual(reloaded.active_gadgets, ["clock", "cpumeter", "notes"])
            self.assertEqual(reloaded.clock_face, 2)
            self.assertEqual(reloaded.cpu_style, 1)
            self.assertTrue(reloaded.calendar_expanded)
            self.assertEqual(reloaded.slideshow_interval, 30)
            self.assertTrue(reloaded.slideshow_shuffle)
            self.assertEqual(reloaded.get_position("clock"), (120, 240))

            # Atomic save error preserves existing file & cleans up .tmp
            before_bytes = cfg_path.read_bytes()
            with mock.patch.object(gm.os, "replace", side_effect=OSError("ENOSPC")):
                self.assertFalse(gm.save_json_atomic(cfg_path, {"active_gadgets": []}))
            self.assertEqual(cfg_path.read_bytes(), before_bytes)
            self.assertFalse(cfg_path.with_suffix(".json.tmp").exists())

            # Alias normalization & deduplication on active_gadgets
            cfg_path.write_text(
                json.dumps({"active_gadgets": ["time", "cpu", "clock", "invalid_gadget", "stickynotes"]}),
                encoding="utf-8",
            )
            norm_cfg = gm.GadgetsConfig(path=cfg_path, home=home)
            self.assertEqual(norm_cfg.active_gadgets, ["clock", "cpumeter", "notes"])

            # Corrupt JSON recovery returns safe defaults without raising
            cfg_path.write_text("{broken json!!!", encoding="utf-8")
            corrupt_cfg = gm.GadgetsConfig(path=cfg_path, home=home)
            self.assertEqual(corrupt_cfg.active_gadgets, [])
            self.assertEqual(corrupt_cfg.clock_face, 0)
            self.assertEqual(corrupt_cfg.slideshow_interval, gm.DEFAULT_SLIDESHOW_INTERVAL)

            # default_gadgets_bin_path() behavior (explicit home vs shutil.which vs fallback)
            self.assertEqual(
                gm.default_gadgets_bin_path(home=home),
                (home / ".local" / "bin" / "aero7-gadgets").as_posix(),
            )
            with mock.patch.object(gm.shutil, "which", return_value="/usr/local/bin/aero7-gadgets"):
                self.assertEqual(gm.default_gadgets_bin_path(), "/usr/local/bin/aero7-gadgets")
            with mock.patch.object(gm.shutil, "which", return_value=None):
                self.assertTrue(gm.default_gadgets_bin_path().endswith("/.local/bin/aero7-gadgets"))


# ===========================================================================
# 2. Non-Root install.sh / uninstall.sh Sandbox Execution & Wrapper Contracts
# ===========================================================================


class TestInstallUninstallSandbox(unittest.TestCase):
    """Static wrapper checks (all OSes) + real isolated POSIX non-root install/uninstall test."""

    def test_install_and_uninstall_static_wrapper_and_symmetry_contracts(self) -> None:
        install_sh = SRC_DIR / "scripts" / "install.sh"
        uninstall_sh = SRC_DIR / "scripts" / "uninstall.sh"

        for script in (install_sh, uninstall_sh):
            self.assertTrue(script.is_file(), f"Missing {script}")
            raw = script.read_bytes()
            self.assertNotIn(b"\r\n", raw, f"{script.name} must use pure Unix LF")

        inst_txt = install_sh.read_text(encoding="utf-8")
        uninst_txt = uninstall_sh.read_text(encoding="utf-8")

        # Shared canonical common directory wired via PYTHONPATH for Explorer, TaskMgr & all 8 apps
        self.assertIn('AERO_COMMON_DIR="${AERO_APPS_DIR}/common"', inst_txt)
        pythonpath_exports = re.findall(r'export PYTHONPATH="\$\{AERO_COMMON_DIR\}', inst_txt)
        self.assertGreaterEqual(
            len(pythonpath_exports),
            3,
            "install.sh must export PYTHONPATH pointing to aero7-apps/common for explorer, taskmgr, and apps",
        )

        # Symmetric removal of all launchers, desktop entries, themes, extension, and gadgets autostart
        for expected_rm in (
            '${TARGET_HOME}/.themes/Aero7-Glass',
            '${TARGET_HOME}/.local/share/aero7-apps',
            '${TARGET_HOME}/.local/share/aero7-explorer',
            '${TARGET_HOME}/.local/share/aero7-taskmgr',
            '${TARGET_HOME}/.local/share/gnome-shell/extensions/${EXT_UUID}',
            '${TARGET_HOME}/.config/autostart/aero7-gadgets-restore.desktop',
            '${TARGET_HOME}/.local/bin/aero7-explorer',
            '${TARGET_HOME}/.local/bin/aero7-taskmgr',
            '${TARGET_HOME}/.local/bin/aero7-calc',
            '${TARGET_HOME}/.local/bin/aero7-notepad',
            '${TARGET_HOME}/.local/bin/aero7-photoviewer',
            '${TARGET_HOME}/.local/bin/aero7-snipping',
            '${TARGET_HOME}/.local/bin/aero7-run',
            '${TARGET_HOME}/.local/bin/aero7-control-panel',
            '${TARGET_HOME}/.local/bin/aero7-gadgets',
            '${TARGET_HOME}/.local/bin/aero7-shutdown',
        ):
            self.assertIn(expected_rm, uninst_txt, f"uninstall.sh missing symmetric removal for {expected_rm}")

    def test_posix_non_root_install_and_uninstall_sandbox(self) -> None:
        if os.name != "posix":
            self.skipTest("POSIX non-root sandbox test runs on Linux/CI")
        if os.geteuid() == 0:
            self.skipTest("POSIX non-root sandbox test refuses to run as root (UID 0)")

        import pwd

        cur_user = pwd.getpwuid(os.geteuid()).pw_name
        cur_uid = os.geteuid()
        cur_gid = os.getegid()

        with tempfile.TemporaryDirectory(prefix="w12p3_sandbox_") as td:
            root = Path(td)
            tmp_dist = root / "dist"
            tmp_home = root / "home"
            tmp_runtime = root / "runtime"
            mock_bin = root / "mock_bin"
            stub_log = root / "stub_calls.log"
            for d in (tmp_home, tmp_runtime, mock_bin):
                d.mkdir(parents=True, exist_ok=True)

            # Seed pre-existing user gtk-4.0/gtk.css to verify backup & symmetric restore
            user_gtk4 = tmp_home / ".config" / "gtk-4.0" / "gtk.css"
            user_gtk4.parent.mkdir(parents=True, exist_ok=True)
            sentinel_css = "/* user pre-existing gtk4 css */\n"
            user_gtk4.write_text(sentinel_css, encoding="utf-8")

            def _write_stub(name: str, body: str) -> None:
                p = mock_bin / name
                p.write_bytes(("#!/usr/bin/env bash\n" + body).replace("\r\n", "\n").encode("utf-8"))
                p.chmod(0o755)

            # Lock `getent passwd` strictly to tmp_home so install.sh/uninstall.sh NEVER touch real $HOME
            _write_stub(
                "getent",
                (
                    f'if [[ "${{1:-}}" == "passwd" ]]; then\n'
                    f'  printf "%s:x:{cur_uid}:{cur_gid}::%s:/bin/bash\\n" "${{2:-{cur_user}}}" "{tmp_home}"\n'
                    f'  exit 0\n'
                    f'fi\n'
                    f'exit 0\n'
                ),
            )
            # Lightweight desktop session CLI stubs so live session is never touched
            _write_stub(
                "gsettings",
                (
                    f'printf "gsettings %s\\n" "$*" >> "{stub_log}"\n'
                    'if [[ "${1:-}" == "get" && "${2:-}" == "org.gnome.shell" && "${3:-}" == "enabled-extensions" ]]; then\n'
                    '  echo "@as []"\n'
                    'elif [[ "${1:-}" == "get" && "${2:-}" == "org.gnome.shell" && "${3:-}" == "favorite-apps" ]]; then\n'
                    '  echo "[\'org.gnome.Nautilus.desktop\']"\n'
                    'elif [[ "${1:-}" == "get" ]]; then\n'
                    '  echo "\'\'"\n'
                    'fi\n'
                    'exit 0\n'
                ),
            )
            for tool in ("gio", "xdg-mime", "gnome-extensions", "gtk-update-icon-cache", "fc-cache", "update-desktop-database"):
                _write_stub(tool, f'printf "{tool} %s\\n" "$*" >> "{stub_log}"\nexit 0\n')
            _write_stub(
                "rsvg-convert",
                (
                    f'printf "rsvg-convert %s\\n" "$*" >> "{stub_log}"\n'
                    'out=""\n'
                    'while [[ $# -gt 0 ]]; do\n'
                    '  if [[ "$1" == "-o" && $# -ge 2 ]]; then out="$2"; shift 2; else shift; fi\n'
                    'done\n'
                    '[[ -n "$out" ]] && printf "stub-png" > "$out"\n'
                    'exit 0\n'
                ),
            )
            if shutil.which("glib-compile-schemas") is None:
                _write_stub("glib-compile-schemas", f'printf "glib-compile-schemas %s\\n" "$*" >> "{stub_log}"\nexit 0\n')

            # 1. Build clean-room isolated dist/
            build_proc = subprocess.run(
                [
                    sys.executable,
                    str(SRC_DIR / "scripts" / "build.py"),
                    "--no-byoa",
                    "--no-raster-wallpapers",
                    "--out",
                    str(tmp_dist),
                ],
                cwd=str(REPO_ROOT),
                capture_output=True,
                text=True,
                timeout=120,
            )
            self.assertEqual(
                build_proc.returncode,
                0,
                f"build.py failed:\nSTDOUT:\n{build_proc.stdout}\nSTDERR:\n{build_proc.stderr}",
            )

            env = os.environ.copy()
            env.pop("SUDO_USER", None)
            env["USER"] = cur_user
            env["HOME"] = str(tmp_home)
            env["XDG_CONFIG_HOME"] = str(tmp_home / ".config")
            env["XDG_DATA_HOME"] = str(tmp_home / ".local" / "share")
            env["XDG_CACHE_HOME"] = str(tmp_home / ".cache")
            env["XDG_RUNTIME_DIR"] = str(tmp_runtime)
            env["DBUS_SESSION_BUS_ADDRESS"] = ""
            env["PATH"] = f"{mock_bin}:{env.get('PATH', '/usr/bin:/bin')}"

            # 2. Run install.sh in sandbox
            inst_proc = subprocess.run(
                ["bash", str(tmp_dist / "install.sh")],
                cwd=str(tmp_dist),
                env=env,
                capture_output=True,
                text=True,
                timeout=120,
            )
            self.assertEqual(
                inst_proc.returncode,
                0,
                f"install.sh failed:\nSTDOUT:\n{inst_proc.stdout}\nSTDERR:\n{inst_proc.stderr}",
            )
            self.assertIn(f"HOME {tmp_home}", inst_proc.stdout, "install.sh must target isolated sandbox HOME")

            # Assert key installed files & launcher PYTHONPATH
            expected_files = (
                tmp_home / ".themes" / "Aero7-Glass" / "gtk-4.0" / "gtk.css",
                tmp_home / ".config" / "gtk-4.0" / "gtk.css.aero7-backup",
                tmp_home / ".local" / "share" / "aero7-apps" / "common" / "aero7_window.py",
                tmp_home / ".local" / "share" / "aero7-apps" / "common" / "aero7_tokens.css",
                tmp_home / ".local" / "share" / "gnome-shell" / "extensions" / "aero7-glass@aero7-theme" / "modules" / "logonCore.js",
                tmp_home / ".local" / "share" / "gnome-shell" / "extensions" / "aero7-glass@aero7-theme" / "modules" / "logonConstants.js",
            )
            for path in expected_files:
                self.assertTrue(path.is_file(), f"Expected installed artifact missing: {path}")

            explorer_bin = tmp_home / ".local" / "bin" / "aero7-explorer"
            self.assertTrue(explorer_bin.is_file(), "Missing installed ~/.local/bin/aero7-explorer")
            self.assertTrue(bool(explorer_bin.stat().st_mode & stat.S_IXUSR), "aero7-explorer not executable")
            wrapper_txt = explorer_bin.read_text(encoding="utf-8")
            self.assertIn("PYTHONPATH=", wrapper_txt)
            self.assertIn("aero7-apps/common", wrapper_txt)

            # Seed gadgets autostart file as created at runtime by aero7-gadgets
            gadgets_autostart = tmp_home / ".config" / "autostart" / "aero7-gadgets-restore.desktop"
            gadgets_autostart.parent.mkdir(parents=True, exist_ok=True)
            gadgets_autostart.write_text("[Desktop Entry]\nType=Application\nExec=aero7-gadgets --restore\n", encoding="utf-8")

            # 3. Run uninstall.sh in sandbox
            uninst_proc = subprocess.run(
                ["bash", str(tmp_dist / "uninstall.sh")],
                cwd=str(tmp_dist),
                env=env,
                capture_output=True,
                text=True,
                timeout=120,
            )
            self.assertEqual(
                uninst_proc.returncode,
                0,
                f"uninstall.sh failed:\nSTDOUT:\n{uninst_proc.stdout}\nSTDERR:\n{uninst_proc.stderr}",
            )

            # Assert symmetric clean removal & pre-existing gtk.css restoration
            removed_paths = (
                tmp_home / ".themes" / "Aero7-Glass",
                tmp_home / ".local" / "share" / "aero7-apps",
                tmp_home / ".local" / "share" / "aero7-explorer",
                tmp_home / ".local" / "share" / "aero7-taskmgr",
                tmp_home / ".local" / "share" / "gnome-shell" / "extensions" / "aero7-glass@aero7-theme",
                tmp_home / ".local" / "bin" / "aero7-explorer",
                tmp_home / ".local" / "bin" / "aero7-taskmgr",
                tmp_home / ".local" / "bin" / "aero7-calc",
                tmp_home / ".local" / "bin" / "aero7-notepad",
                tmp_home / ".local" / "bin" / "aero7-photoviewer",
                tmp_home / ".local" / "bin" / "aero7-snipping",
                tmp_home / ".local" / "bin" / "aero7-run",
                tmp_home / ".local" / "bin" / "aero7-control-panel",
                tmp_home / ".local" / "bin" / "aero7-gadgets",
                tmp_home / ".local" / "bin" / "aero7-shutdown",
                tmp_home / ".icons" / "Aero7-Cursors",
                gadgets_autostart,
            )
            for path in removed_paths:
                self.assertFalse(
                    path.exists() or path.is_symlink(),
                    f"uninstall.sh left behind artifact: {path}",
                )

            self.assertTrue(user_gtk4.is_file(), "Pre-existing gtk-4.0/gtk.css should be restored on uninstall")
            self.assertEqual(user_gtk4.read_text(encoding="utf-8"), sentinel_css)
            self.assertFalse((tmp_home / ".config" / "gtk-4.0" / "gtk.css.aero7-backup").exists())


# ===========================================================================
# 3. Reproducible Release Archive Determinism & Governance Contracts
# ===========================================================================


class TestReleaseDeterminismAndGovernance(unittest.TestCase):
    """Verify bit-for-bit reproducible release archives, unified CI workflow & Wave 12 docs."""

    def test_release_tarball_is_bit_for_bit_reproducible_under_source_date_epoch(self) -> None:
        release_script = REPO_ROOT / "packaging" / "build_release.py"
        self.assertTrue(release_script.is_file(), f"Missing {release_script}")

        version = "1.8.0"
        archive_name = f"aero7-glass-suite-{version}-almalinux10.tar.gz"
        env = os.environ.copy()
        env["SOURCE_DATE_EPOCH"] = "1765670400"

        with (
            tempfile.TemporaryDirectory(prefix="w12p3_rel_a_") as dir_a,
            tempfile.TemporaryDirectory(prefix="w12p3_rel_b_") as dir_b,
        ):
            out_a = Path(dir_a) / "release_one"
            out_b = Path(dir_b) / "release_two"

            for out_dir in (out_a, out_b):
                proc = subprocess.run(
                    [
                        sys.executable,
                        str(release_script),
                        "--version",
                        version,
                        "--out",
                        str(out_dir),
                    ],
                    cwd=str(REPO_ROOT),
                    env=env,
                    capture_output=True,
                    text=True,
                    encoding="utf-8",
                    errors="replace",
                    timeout=180,
                )
                self.assertEqual(
                    proc.returncode,
                    0,
                    f"build_release.py failed for {out_dir}:\nSTDOUT:\n{proc.stdout}\nSTDERR:\n{proc.stderr}",
                )

            arc_a = out_a / archive_name
            arc_b = out_b / archive_name
            self.assertTrue(arc_a.is_file(), f"Missing {arc_a}")
            self.assertTrue(arc_b.is_file(), f"Missing {arc_b}")

            sha_a = hashlib.sha256(arc_a.read_bytes()).hexdigest()
            sha_b = hashlib.sha256(arc_b.read_bytes()).hexdigest()
            self.assertEqual(
                sha_a,
                sha_b,
                "Release tar.gz archives built with identical SOURCE_DATE_EPOCH must have identical SHA-256 checksums "
                f"(got {sha_a} vs {sha_b})",
            )
            self.assertEqual(
                (out_a / "SHA256SUMS").read_bytes(),
                (out_b / "SHA256SUMS").read_bytes(),
                "SHA256SUMS files must be byte-identical across reproducible builds",
            )

            # Sanity-check tar entries are valid, identical, and honor SOURCE_DATE_EPOCH
            with tarfile.open(arc_a, "r:gz") as tf_a, tarfile.open(arc_b, "r:gz") as tf_b:
                names_a = [(m.name, m.mode, m.mtime, m.size) for m in tf_a.getmembers()]
                names_b = [(m.name, m.mode, m.mtime, m.size) for m in tf_b.getmembers()]
                self.assertEqual(names_a, names_b)
                self.assertGreater(len(names_a), 50)
                self.assertTrue(
                    all(mtime == 1765670400 for _, _, mtime, _ in names_a),
                    "Every tar member mtime must honor SOURCE_DATE_EPOCH=1765670400",
                )

    def test_github_ci_workflow_covers_all_three_subprojects_and_preflight(self) -> None:
        ci_path = REPO_ROOT / ".github" / "workflows" / "ci.yml"
        self.assertTrue(ci_path.is_file(), f"Missing CI workflow: {ci_path}")

        raw = ci_path.read_bytes()
        self.assertNotIn(b"\r\n", raw, ".github/workflows/ci.yml must use pure Unix LF")
        text = raw.decode("utf-8")

        # All 3 subproject test suites + C11 inputd test + full strict preflight gate
        self.assertRegex(
            text,
            r"unittest\s+discover[^\n]*(?:-s\s+|\s+)['\"]?(?:\./)?tests['\"]?(?:\s|$)",
            "ci.yml must run main Aero7 `tests` unittest suite",
        )
        self.assertIn("potplayer-linux/tests", text, "ci.yml must run potplayer-linux/tests")
        self.assertIn("wgestures-linux/tests", text, "ci.yml must run wgestures-linux/tests")
        self.assertIn("wgestures-linux/daemon/tests", text, "ci.yml must run wgestures-linux/daemon/tests")
        self.assertRegex(
            text,
            r"make\s+-C\s+wgestures-linux/inputd(?:\s+[A-Za-z0-9_=-]+)*\s+test\b",
            "ci.yml must run `make -C wgestures-linux/inputd test`",
        )
        self.assertIn("preflight.py", text, "ci.yml must invoke preflight.py")
        self.assertRegex(
            text,
            r"--scope(?:=|\s+)all",
            "ci.yml must run preflight.py with `--scope all`",
        )
        self.assertIn(
            "--strict-i18n",
            text,
            "ci.yml must run preflight.py with `--strict-i18n`",
        )

    def test_release_notes_v18_and_roadmap_archive_exist_with_unix_lf(self) -> None:
        for rel in ("docs/RELEASE_NOTES_v1.8.md", "docs/ROADMAP_ARCHIVE.md"):
            p = REPO_ROOT / rel
            self.assertTrue(p.is_file(), f"Missing Wave 12 governance document: {rel}")
            raw = p.read_bytes()
            self.assertNotIn(b"\r\n", raw, f"{rel} must use pure Unix LF")
            content = raw.decode("utf-8").strip()
            self.assertGreater(len(content), 100, f"{rel} appears unexpectedly empty")


if __name__ == "__main__":
    unittest.main()
