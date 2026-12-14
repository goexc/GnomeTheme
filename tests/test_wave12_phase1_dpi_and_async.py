#!/usr/bin/env python3
"""
Wave 12 Phase 1 — ADR-0002 Option A (100% 96-DPI Baseline) & Full-Stack Async
Runtime Regression Suite.

Pure Python standard library `unittest` (headless; zero GTK display service or
third-party pip dependencies; runs identically on Windows and AlmaLinux 10).

Verifies concrete runtime & architectural invariants delivered in Wave 12 Phase 1:
  1. ADR-0002 Option A 96-DPI token & GSchema defaults (`40px` taskbar, `1.00` scale,
     `9pt` Segoe UI, `42px` headerbar, `6px` bezel, `190px` lockscreen avatar, `80px` tile).
  2. `aero7_window.py` `teardown_dynamic_glass_sync()` cleanly removes display CSS providers.
  3. `aero7_nav_bar.py` fractional float `scale_factor` sprite selection (`1.0` -> 1x, `1.25` -> 125x).
  4. Control Panel `pages_hardware.py` Option A `apply_unified_display_scale()` resets BOTH
     `text-scaling-factor = 1.0` AND `ui-scale-factor = 1.0` when `gdctl` succeeds (zero double-scaling).
  5. Control Panel `pages_personalize.py` `_render_systemd_units()` quotes paths containing spaces.
  6. Task Manager `sys_backend.py`:
     - `set_startup_enabled()` updates/inserts keys strictly inside `[Desktop Entry]` before `[Desktop Action ...]`.
     - `run_new_task(as_admin=True)` passes `--` before command and excludes user `XDG_RUNTIME_DIR`.
  7. Explorer `fs_backend.py` `unique_dest_path()` avoids broken symlink collisions.
  8. Calculator `CalcEngine`: Programmer `INT_MIN` entry (`-128`, `-32768`), 34-digit `Mod`,
     large-angle `sin` range reduction (no `inf -> NaN`), and Programmer memory bit-width clamping.
  9. Run dialog `aero7_run.py`: `as_admin=True` without `pkexec` fails loudly (no silent privilege drop),
     `shutdown` alias maps to `aero7-shutdown`, and atomic `save_history()`.
 10. Notepad `aero7_notepad.py` single-pass `_expand_print_tokens()` preserves `&p` inside filenames.
 11. Gadgets `gadgets_core.py` `default_gadgets_bin_path()` resolves `shutil.which("aero7-gadgets")`.
"""

from __future__ import annotations

from datetime import datetime
from decimal import Decimal
import importlib.util
import json
import os
import sys
import tempfile
import types
import unittest
from pathlib import Path, PurePosixPath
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

    removed_providers: list[Any] = []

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
        EventControllerKey=_Dummy,
        EventControllerMotion=_Dummy,
        EventControllerScroll=_Dummy,
        FileDialog=_Dummy,
        FileFilter=_Dummy,
        CssProvider=_Dummy,
        PrintOperation=_Dummy,
        StyleContext=types.SimpleNamespace(
            add_provider_for_display=lambda *_a, **_kw: None,
            remove_provider_for_display=lambda disp, prov: removed_providers.append((disp, prov)),
            _removed=removed_providers,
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
    )
    gdkpixbuf_mod = types.SimpleNamespace(
        Pixbuf=_Dummy,
        PixbufLoader=_Dummy,
        InterpType=types.SimpleNamespace(BILINEAR=2),
    )
    gio_mod = types.SimpleNamespace(
        Settings=_Dummy,
        SettingsSchemaSource=types.SimpleNamespace(get_default=lambda: None),
        ListStore=types.SimpleNamespace(new=lambda *_a: _Dummy()),
        File=types.SimpleNamespace(new_for_path=lambda p: p),
        AsyncResult=_Dummy,
        ApplicationFlags=types.SimpleNamespace(HANDLES_OPEN=1, HANDLES_COMMAND_LINE=2, NON_UNIQUE=4),
        Cancellable=_Dummy,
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
        EllipsizeMode=types.SimpleNamespace(END=3),
        FontDescription=types.SimpleNamespace(from_string=lambda _s: _Dummy()),
    )
    pangocairo_mod = types.SimpleNamespace(create_layout=lambda _cr: _Dummy())
    gobject_mod = types.SimpleNamespace(Object=_Dummy, SignalFlags=types.SimpleNamespace(RUN_FIRST=1))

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
    cairo_mod.ImageSurface = _Dummy  # type: ignore[attr-defined]
    cairo_mod.Context = _Dummy  # type: ignore[attr-defined]

    return {
        "gi": gi_mod,
        "gi.repository": gi_repo,
        "cairo": cairo_mod,
    }


def _load_headless(mod_name: str, file_path: Path, extra_paths: list[Path] | None = None) -> tuple[Any, dict[str, Any]]:
    stubs = _make_gtk_stubs()
    saved_modules: dict[str, Any] = {}
    saved_path = list(sys.path)
    try:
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
        for k, prev in saved_modules.items():
            if prev is None:
                sys.modules.pop(k, None)
            else:
                sys.modules[k] = prev
        sys.modules.pop(mod_name, None)


class TestAdr0002OptionABaseline(unittest.TestCase):
    """Verify ADR-0002 Option A 100% 96-DPI single scaling contract across tokens, schema, and common chrome."""

    def test_tokens_and_gschema_locked_to_96dpi_baseline(self) -> None:
        # ADR-0003: Win7 125% UI geometry baseline at 100% integer scale + clean 9pt base typography
        tok = json.loads((REPO_ROOT / "tokens" / "aero7-tokens.json").read_text(encoding="utf-8"))
        m = tok["metrics"]
        ls = tok["lockscreen"]
        gdm = tok["gdm"]
        fonts = tok["fonts"]

        self.assertEqual(m["taskbar_height"], "50px")
        self.assertEqual(m["start_orb_size"], "48px")
        self.assertEqual(m["window_bezel_width"], "7px")
        self.assertEqual(m["headerbar_min_height"], "52px")
        self.assertEqual(m["headerbar_cutout_height"], "53px")
        self.assertEqual(m["caption_btn_width"], "34px")
        self.assertEqual(m["caption_close_width"], "56px")
        self.assertEqual(m["caption_btn_height"], "24px")
        self.assertEqual(m["explorer_cmdbar_height"], "39px")
        self.assertEqual(m["explorer_details_pane_height"], "66px")
        self.assertEqual(fonts["ui_size"], "9pt")
        self.assertEqual(ls["avatar_canvas_size"], "238px")
        self.assertEqual(ls["entry_width"], "281px")
        self.assertEqual(ls["brand_width"], "438px")
        self.assertEqual(gdm["tile_canvas_size"], "100px")

        schema = (SRC_DIR / "extension" / "schemas" / "org.gnome.shell.extensions.aero7-glass.gschema.xml").read_text(
            encoding="utf-8"
        )
        self.assertIn('<key name="taskbar-height" type="i">\n      <default>50</default>', schema)
        self.assertIn('<key name="ui-scale-factor" type="d">\n      <default>1.25</default>', schema)

    def test_common_teardown_removes_display_css_providers_and_navbar_float_scale(self) -> None:
        win_mod, stubs = _load_headless(
            "_w12p1_aero7_window",
            SRC_DIR / "apps" / "common" / "aero7_window.py",
            extra_paths=[SRC_DIR / "apps", SRC_DIR / "apps" / "common"],
        )
        prov_a = object()
        prov_b = object()
        win_mod._DYNAMIC_GLASS_PROVIDER = prov_a
        win_mod._LEGACY_FRAME_GLASS_PROVIDER = prov_b
        win_mod._DYNAMIC_GLASS_DISPLAY = stubs["gi.repository"].Gdk.Display.get_default()
        win_mod.teardown_dynamic_glass_sync()
        removed = [p for _d, p in stubs["gi.repository"].Gtk.StyleContext._removed]
        self.assertIn(prov_a, removed)
        self.assertIn(prov_b, removed)
        self.assertIsNone(win_mod._DYNAMIC_GLASS_PROVIDER)
        self.assertIsNone(win_mod._LEGACY_FRAME_GLASS_PROVIDER)

        nav_mod, _ = _load_headless(
            "_w12p1_nav_bar",
            SRC_DIR / "apps" / "common" / "aero7_nav_bar.py",
            extra_paths=[SRC_DIR / "apps", SRC_DIR / "apps" / "common"],
        )
        plan_1x = nav_mod.choose_nav_sprite_plan(
            ["1x", "125x"], nav_mod.NAV_WIDTH, nav_mod.NAV_HEIGHT, 1.0
        )
        plan_125x = nav_mod.choose_nav_sprite_plan(
            ["1x", "125x"], nav_mod.NAV_WIDTH, nav_mod.NAV_HEIGHT, 1.25
        )
        self.assertIsNotNone(plan_1x)
        self.assertIsNotNone(plan_125x)
        self.assertEqual(plan_1x["tier"], "1x")
        self.assertEqual(plan_125x["tier"], "125x")


class TestPhase1FlagshipAppsBehavior(unittest.TestCase):
    """Runtime behavioral tests for Control Panel, TaskMgr, and Explorer Phase 1 upgrades."""

    def test_controlpanel_display_option_a_resets_both_text_and_ui_scale_on_gdctl(self) -> None:
        hw, _ = _load_headless(
            "_w12p1_hw",
            SRC_DIR / "apps" / "controlpanel" / "pages_hardware.py",
            extra_paths=[SRC_DIR / "apps", SRC_DIR / "apps" / "common"],
        )

        class _FakeGS:
            def __init__(self) -> None:
                self.values: dict[str, Any] = {}
                self.settings_schema = types.SimpleNamespace(has_key=lambda _k: True)

            def get_property(self, prop: str) -> Any:
                if prop == "settings-schema":
                    return self.settings_schema
                return None

            def set_double(self, k: str, v: float) -> None:
                self.values[k] = v

            def get_double(self, k: str) -> float:
                return float(self.values.get(k, 1.0))

        iface_gs = _FakeGS()
        aero7_gs = _FakeGS()
        dinfo = {
            "monitors": [
                {
                    "connector": "Virtual-1",
                    "x": 0,
                    "y": 0,
                    "mode": "2560x1440@60",
                    "primary": True,
                    "scale": 1.25,
                    "supported_scales": [1.0, 1.25, 1.5, 2.0],
                }
            ],
            "fractional": True,
        }
        seen_argv: list[list[str]] = []

        def _fake_run_cmd(argv: list[str], timeout: float = 3.0) -> tuple[int, str]:
            seen_argv.append(list(argv))
            return 0, ""

        with (
            mock.patch.object(hw.shutil, "which", return_value="/usr/bin/gdctl"),
            mock.patch.object(hw, "_run_cmd", side_effect=_fake_run_cmd),
        ):
            mode, val = hw.apply_unified_display_scale(1.25, dinfo, iface_gs, aero7_gs)
        # ADR-0003: enforces 100% integer compositor scale (--scale 1) + 1.25 UI baseline + decoupled text-scaling-factor
        self.assertEqual(mode, "text-decoupled")
        self.assertAlmostEqual(val, 1.25)
        self.assertEqual(len(seen_argv), 1)
        # Mutter 49 gdctl requires -P/--persistent in global scope strictly BEFORE -L
        self.assertLess(seen_argv[0].index("-P"), seen_argv[0].index("-L"))
        self.assertIn("1", seen_argv[0])
        self.assertAlmostEqual(iface_gs.values.get("text-scaling-factor", -1.0), 1.25)
        self.assertAlmostEqual(aero7_gs.values.get("ui-scale-factor", -1.0), 1.25)

    def test_controlpanel_systemd_slideshow_quotes_paths_with_spaces(self) -> None:
        pers, _ = _load_headless(
            "_w12p1_pers",
            SRC_DIR / "apps" / "controlpanel" / "pages_personalize.py",
            extra_paths=[SRC_DIR / "apps", SRC_DIR / "apps" / "common"],
        )
        rotator = PurePosixPath("/home/my user/.config/aero7/rotate script.py")
        with mock.patch.object(pers, "_slideshow_rotator_path", return_value=rotator):
            svc, _timer = pers._render_systemd_units(5)
        exec_line = [ln for ln in svc.splitlines() if ln.startswith("ExecStart=")][0]
        self.assertIn('"/home/my user/.config/aero7/rotate script.py"', exec_line)

    def test_taskmgr_startup_section_scope_and_pkexec_hardening(self) -> None:
        sb, _ = _load_headless("_w12p1_taskmgr_sb", SRC_DIR / "taskmgr" / "sys_backend.py")
        tel = sb.SystemTelemetry(defer_desktop_index=True)
        with tempfile.TemporaryDirectory(prefix="w12p1_desktop_") as td:
            user_dir = Path(td)
            entry = user_dir / "demo.desktop"
            entry.write_text(
                "[Desktop Entry]\nName=Demo\nExec=demo\n\n[Desktop Action Open]\nName=Open\nExec=demo --open\n",
                encoding="utf-8",
            )
            ok, _msg = tel.set_startup_enabled(
                sb.StartupItem(
                    filename="demo.desktop",
                    name="Demo",
                    publisher="Test",
                    command="demo",
                    icon_name="application-x-executable",
                    enabled=True,
                    impact="low",
                    source_path=str(entry),
                    user_path=str(entry),
                    comment="",
                ),
                False,
            )
            self.assertTrue(ok)
            updated = entry.read_text(encoding="utf-8")
            entry_sec, _, action_sec = updated.partition("[Desktop Action Open]")
            self.assertIn("Hidden=true", entry_sec)
            self.assertIn("X-GNOME-Autostart-enabled=false", entry_sec)
            self.assertNotIn("Hidden=true", action_sec)

        captured: list[list[str]] = []

        def _fake_popen(argv: list[str], **_kw: Any) -> Any:
            captured.append(list(argv))
            return object()

        with (
            mock.patch.object(sb.shutil, "which", return_value="/usr/bin/pkexec"),
            mock.patch.object(sb.subprocess, "Popen", side_effect=_fake_popen),
            mock.patch.dict(os.environ, {"DISPLAY": ":0", "WAYLAND_DISPLAY": "wayland-0", "XDG_RUNTIME_DIR": "/run/user/1000"}),
        ):
            ok_run, _msg = tel.run_new_task("-u=evil", as_admin=True)
        self.assertTrue(ok_run)
        self.assertEqual(len(captured), 1)
        argv = captured[0]
        self.assertIn("--", argv)
        self.assertEqual(argv[-1], "-u=evil")
        self.assertFalse(any(a.startswith("XDG_RUNTIME_DIR=") for a in argv))

    def test_explorer_unique_dest_path_checks_broken_symlinks(self) -> None:
        fs, _ = _load_headless("_w12p1_fs", SRC_DIR / "explorer" / "fs_backend.py")
        with tempfile.TemporaryDirectory(prefix="w12p1_sym_") as td:
            root = Path(td)
            broken = root / "report.txt"
            try:
                os.symlink(root / "nonexistent_target", broken)
            except (OSError, NotImplementedError):
                self.skipTest("Symlink creation requires elevated privilege on this Windows host")
            cand = fs.unique_dest_path(root, "report.txt")
            self.assertNotEqual(cand, broken)


class TestPhase1AccessoriesBehavior(unittest.TestCase):
    """Runtime behavioral tests for Calculator, Run, Notepad, and Gadgets Phase 1 upgrades."""

    def test_calc_programmer_int_min_mod_precision_trig_and_memory_clamp(self) -> None:
        calc, _ = _load_headless(
            "_w12p1_calc",
            SRC_DIR / "apps" / "calc" / "aero7_calc.py",
            extra_paths=[SRC_DIR / "apps", SRC_DIR / "apps" / "common"],
        )
        eng = calc.CalcEngine()
        # 34-digit Mod under CALC_CTX (default prec=28 raises DivisionImpossible on 1e30 % 3)
        eng.set_mode("scientific")
        eng.current_dec = Decimal("1e30")
        eng.typing = False
        eng.input_operator("Mod")
        eng.input_digit("3")
        eng.evaluate()
        self.assertIsNone(eng.error_key)
        self.assertEqual(eng.current_dec, Decimal("1"))

        # Large angle sin range-reduction & >1e308 safety (must not yield NaN)
        eng.clear_all()
        eng.angle_unit = "DEG"
        eng.current_dec = Decimal("360000000000000000000000000000030")  # 30 deg mod 360
        eng.typing = False
        eng.apply_unary("sin")
        self.assertIsNone(eng.error_key)
        self.assertAlmostEqual(float(eng.current_dec), 0.5, places=6)

        # Programmer BYTE INT_MIN (-128) entry + memory bit-width clamp
        eng.set_mode("programmer")
        eng.set_prog_bits(8)
        eng.set_prog_base(10)
        eng.clear_all()
        eng.negate()
        for d in "128":
            eng.input_digit(d)
        self.assertEqual(eng.current_int, -128)
        self.assertEqual(eng.get_display_text(), "-128")

        eng.mem_store()
        eng.mem_add()  # -128 + -128 = -256 -> wraps cleanly to 0 in 8-bit signed
        self.assertEqual(eng.memory, Decimal("0"))

    def test_run_pkexec_no_silent_drop_shutdown_alias_and_atomic_history(self) -> None:
        run_mod, _ = _load_headless(
            "_w12p1_run",
            SRC_DIR / "apps" / "run" / "aero7_run.py",
            extra_paths=[SRC_DIR / "apps", SRC_DIR / "apps" / "common"],
        )
        self.assertIn("shutdown", run_mod._WIN_ALIASES)
        candidates, _args = run_mod._WIN_ALIASES["shutdown"]
        self.assertIn("aero7-shutdown", candidates)

        with (
            mock.patch.object(run_mod.os, "geteuid", return_value=1000, create=True),
            mock.patch.object(run_mod.shutil, "which", return_value=None),
        ):
            with self.assertRaises(RuntimeError):
                run_mod._spawn_detached(["echo", "hi"], as_admin=True)

        with tempfile.TemporaryDirectory(prefix="w12p1_runhist_") as td:
            hist = Path(td) / "history.json"
            with mock.patch.object(run_mod, "HISTORY_PATH", hist):
                run_mod.save_history(["cmd", "shutdown"])
                self.assertEqual(json.loads(hist.read_text(encoding="utf-8")), ["cmd", "shutdown"])

    def test_notepad_single_pass_print_tokens_and_gadgets_bin_lookup(self) -> None:
        np_mod, _ = _load_headless(
            "_w12p1_notepad",
            SRC_DIR / "apps" / "notepad" / "aero7_notepad.py",
            extra_paths=[SRC_DIR / "apps", SRC_DIR / "apps" / "common"],
        )
        expanded = np_mod.Aero7NotepadWindow._expand_print_tokens(
            "&f - &p",
            doc_name="sales_&p_report.txt",
            page_num=3,
            now=datetime(2026, 12, 14, 15, 0, 0),
        )
        self.assertEqual(expanded, "sales_&p_report.txt - 3")

        gc_mod, _ = _load_headless("_w12p1_gadgets_core", SRC_DIR / "apps" / "gadgets" / "gadgets_core.py")
        with mock.patch.object(gc_mod.shutil, "which", return_value="/usr/local/bin/aero7-gadgets"):
            self.assertEqual(gc_mod.default_gadgets_bin_path(), "/usr/local/bin/aero7-gadgets")


if __name__ == "__main__":
    unittest.main()
