#!/usr/bin/env python3
"""
M13 (v1.7) Control Panel 1:1 Windows 7 Ultimate Parity Regression Suite (Track C3).

Pure Python standard library `unittest` (zero GTK display service, zero Pillow,
zero third-party pip packages; runs identically on Windows dev hosts and AlmaLinux 10).

Covers:
  1. Track C3 Headless Runtime & Model Tests (`src/apps/controlpanel/pages_hardware.py`):
     - `detect_display_session_type()` Wayland / X11 / GDK / TTY priority matrix
       (explicit regression guard against GNOME Wayland reporting `TTY`)
     - PipeWire `wpctl` volume & status parsing + audio device friendly splitting
     - `Aero7SoundPropertiesDialog` & `Aero7MousePropertiesDialog` inheritance from M12
       `Aero7PropertySheetDialog`, 4-tab layout, dimensions (418x472 / 418x485), and
       dirty-state Apply / lossless Cancel hooks
     - 8 Sound schemes (No Sounds + 7 Aero themes), 19 Sound events, 15 Win7 cursor roles,
       3 cursor sizes (24/32/48), 3 Display scale presets (100%/125%/150%), double-click curve
  2. Track C3 UI Structural Parity Guards (`pages_hardware.py`):
     - Sound `mmsys.cpl` 4-tab dialog & Sounds tab 1:1 layout (`声音方案(H)` + `另存为(V)...`
       + `删除(D)` inline, `程序事件(E)` tree before `播放 Windows 启动声音(P)`, `声音(S)` +
       green play triangle `测试(T)` + `浏览(B)...`)
     - Embedded `sound` page full-color Win7 audio icons (zero monochrome symbolic speakers)
       & exact tab routing (`0/1/2/3`)
     - Mouse `main.cpl` 4-tab dialog (`64x64` XCursor preview box, 15-role `#3399FF` list,
       `make_groupbox()`, Shadow/Allow-Theme checkboxes + Use Default/Browse) & spacious
       embedded cursor-size radio spacing (`24/32/48 px`)
     - Display page 1:1 `win7_ref_b3_display.png` top block (3 radios + inline `预览` rule
       + light-blue Aero mini desktop preview + separator + right-aligned `应用(A)`)
     - Default Programs page 32px full-color Win7 icons (zero `applications-multimedia`
       missing icon on entry #4) & crisp association table header
  3. M13 Frozen Contract (`docs/M13_CONTROLPANEL_PARITY_CONTRACT.md`) Cross-Track Guardrails:
     - Pure Unix LF (`\n`), zero third-party pip imports
     - Strict GTK4 CSS compliance (balanced braces, zero illegal web/St properties) across
       `controlpanel.css`, `aero7_chrome.css`, `_HW_LOCAL_CSS`, `_MOUSE_PROPS_LOCAL_CSS`,
       and `_B2_SCOPED_CSS` / `_B2_FALLBACK_CSS`
     - 100% 5-language (`en / zh-CN / zh-TW / ja / ko`) i18n parity across ALL THREE
       Control Panel dictionaries (`CP_STRINGS`, `PERS_STRINGS`, `HW_STRINGS`)
     - Frozen §1.3 cross-track public export signatures (`pages_hardware.py`,
       `pages_personalize.py`, `aero7_control_panel.py`)
     - Permanent §1.1 Personalization NO-Screen-Saver design lock
     - Smooth post-merge checks for Track C1 (`Win32MenuPopover`, `set_backdrop()`,
       `open_region_properties_dialog()`, `PAGE_ALIASES`) and Track C2 (`Aero7PropertySheetDialog`
       Desktop Icons dialog) that pass cleanly pre-merge and tighten automatically on merge.
"""

from __future__ import annotations

import ast
import importlib.util
import re
import sys
import types
import unittest
from pathlib import Path
from typing import Any

REPO_ROOT = Path(__file__).resolve().parents[1]
SRC_DIR = REPO_ROOT / "src"
CP_DIR = SRC_DIR / "apps" / "controlpanel"
COMMON_DIR = SRC_DIR / "apps" / "common"
CONTRACT_DOC = REPO_ROOT / "docs" / "M13_CONTROLPANEL_PARITY_CONTRACT.md"

CP_MAIN_PY = CP_DIR / "aero7_control_panel.py"
CP_CSS = CP_DIR / "controlpanel.css"
PERS_PY = CP_DIR / "pages_personalize.py"
HW_PY = CP_DIR / "pages_hardware.py"
AERO7_WINDOW_PY = COMMON_DIR / "aero7_window.py"
AERO7_NAV_BAR_PY = COMMON_DIR / "aero7_nav_bar.py"
CHROME_CSS = COMMON_DIR / "aero7_chrome.css"

LANGS = ("en", "zh-CN", "zh-TW", "ja", "ko")


def _load_module(name: str, path: Path) -> Any:
    spec = importlib.util.spec_from_file_location(name, path)
    assert spec and spec.loader
    mod = importlib.util.module_from_spec(spec)
    sys.modules[name] = mod
    spec.loader.exec_module(mod)
    return mod


def _make_gtk_cairo_stubs() -> dict[str, types.ModuleType]:
    """Build minimal PyGObject (`gi.repository`) + `cairo` stubs for headless Windows/CI tests."""

    class _DummyWidget:
        def __init__(self, *args: Any, **kwargs: Any) -> None:
            pass

    class _DummyDisplay:
        @staticmethod
        def get_default() -> None:
            return None

    gtk_mod = types.SimpleNamespace(
        ApplicationWindow=_DummyWidget,
        Window=_DummyWidget,
        Popover=_DummyWidget,
        Box=_DummyWidget,
        Frame=_DummyWidget,
        Notebook=_DummyWidget,
        DrawingArea=_DummyWidget,
        CheckButton=_DummyWidget,
        Button=_DummyWidget,
        ToggleButton=_DummyWidget,
        Label=_DummyWidget,
        Image=_DummyWidget,
        ScrolledWindow=_DummyWidget,
        ListBox=_DummyWidget,
        ListBoxRow=_DummyWidget,
        DropDown=_DummyWidget,
        Scale=_DummyWidget,
        Separator=_DummyWidget,
        SpinButton=_DummyWidget,
        Overlay=_DummyWidget,
        GestureClick=_DummyWidget,
        EventControllerKey=_DummyWidget,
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
        PolicyType=types.SimpleNamespace(ALWAYS=0, AUTOMATIC=1, NEVER=2),
        SelectionMode=types.SimpleNamespace(NONE=0, SINGLE=1),
        PositionType=types.SimpleNamespace(LEFT=0, RIGHT=1, TOP=2, BOTTOM=3),
        STYLE_PROVIDER_PRIORITY_USER=800,
    )
    gdk_mod = types.SimpleNamespace(Display=_DummyDisplay)
    gio_mod = types.SimpleNamespace(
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
    )
    pango_mod = types.SimpleNamespace(
        EllipsizeMode=types.SimpleNamespace(NONE=0, START=1, MIDDLE=2, END=3),
    )

    gi_mod = types.ModuleType("gi")
    gi_mod.require_version = lambda *_a, **_kw: None  # type: ignore[attr-defined]
    repo_mod = types.ModuleType("gi.repository")
    repo_mod.Gtk = gtk_mod  # type: ignore[attr-defined]
    repo_mod.Gdk = gdk_mod  # type: ignore[attr-defined]
    repo_mod.Gio = gio_mod  # type: ignore[attr-defined]
    repo_mod.GLib = glib_mod  # type: ignore[attr-defined]
    repo_mod.GObject = types.SimpleNamespace()  # type: ignore[attr-defined]
    repo_mod.Pango = pango_mod  # type: ignore[attr-defined]
    gi_mod.repository = repo_mod  # type: ignore[attr-defined]

    cairo_mod = types.ModuleType("cairo")
    cairo_mod.ImageSurface = _DummyWidget  # type: ignore[attr-defined]
    cairo_mod.Context = _DummyWidget  # type: ignore[attr-defined]
    cairo_mod.LinearGradient = _DummyWidget  # type: ignore[attr-defined]
    cairo_mod.RadialGradient = _DummyWidget  # type: ignore[attr-defined]
    cairo_mod.FORMAT_ARGB32 = 0  # type: ignore[attr-defined]
    cairo_mod.LINE_CAP_ROUND = 1  # type: ignore[attr-defined]
    cairo_mod.LINE_JOIN_ROUND = 1  # type: ignore[attr-defined]
    cairo_mod.FONT_SLANT_NORMAL = 0  # type: ignore[attr-defined]
    cairo_mod.FONT_WEIGHT_NORMAL = 0  # type: ignore[attr-defined]

    return {
        "gi": gi_mod,
        "gi.repository": repo_mod,
        "cairo": cairo_mod,
    }


def _import_pages_hardware_headless() -> tuple[Any, Any]:
    """Import `pages_hardware.py` and `common.aero7_window` headlessly even without GTK/Cairo."""
    apps_dir = str(SRC_DIR / "apps")
    if apps_dir not in sys.path:
        sys.path.insert(0, apps_dir)

    injected: dict[str, Any] = {}
    need_stubs = False
    try:
        __import__("cairo")
        import gi as _gi  # type: ignore[import-not-found]
        _gi.require_version("Gtk", "4.0")
        from gi.repository import Gtk as _Gtk  # noqa: F401
    except Exception:
        need_stubs = True

    if need_stubs:
        for mod_name, stub in _make_gtk_cairo_stubs().items():
            injected[mod_name] = sys.modules.get(mod_name)
            sys.modules[mod_name] = stub

    # Ensure fresh clean load of common.aero7_window and pages_hardware under active env
    saved_common: dict[str, Any] = {}
    for cname in ("common", "common.aero7_window"):
        if need_stubs and cname in sys.modules:
            saved_common[cname] = sys.modules.pop(cname)

    try:
        aw_mod = _load_module("common.aero7_window", AERO7_WINDOW_PY)
        if "common" not in sys.modules:
            pkg = types.ModuleType("common")
            pkg.__path__ = [str(COMMON_DIR)]  # type: ignore[attr-defined]
            pkg.aero7_window = aw_mod  # type: ignore[attr-defined]
            sys.modules["common"] = pkg
        else:
            sys.modules["common"].aero7_window = aw_mod  # type: ignore[attr-defined]
        hw_mod = _load_module("aero7_m13_pages_hardware", HW_PY)
        return hw_mod, aw_mod
    finally:
        for mod_name, prev in injected.items():
            if prev is None:
                sys.modules.pop(mod_name, None)
            else:
                sys.modules[mod_name] = prev
        for cname, prev in saved_common.items():
            sys.modules[cname] = prev


def _extract_top_level_str_dict_keys(py_path: Path, dict_name: str) -> dict[str, set[str]]:
    """AST-extract `{lang: {key: ...}}` key sets without executing GTK imports."""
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
            out: dict[str, set[str]] = {}
            for kn, vn in zip(val.keys, val.values):
                if isinstance(kn, ast.Constant) and isinstance(kn.value, str) and isinstance(vn, ast.Dict):
                    out[kn.value] = {
                        str(ik.value)
                        for ik in vn.keys
                        if isinstance(ik, ast.Constant) and isinstance(ik.value, str)
                    }
            return out
    return {}


def _extract_top_level_str_constant(py_path: Path, var_name: str) -> str | None:
    """AST-extract a top-level string constant (such as an embedded CSS block)."""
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
        if target_name == var_name and isinstance(val, ast.Constant) and isinstance(val.value, str):
            return val.value
    return None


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


# ---------------------------------------------------------------------------
# 1. Track C3 Headless Runtime & Pure Logic Tests
# ---------------------------------------------------------------------------

class TestDisplaySessionAndHardwareModels(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.hw, cls.aw = _import_pages_hardware_headless()

    def test_detect_display_session_wayland_overrides_stale_tty(self) -> None:
        """Regression guard: WAYLAND_DISPLAY must report Wayland even if XDG_SESSION_TYPE=tty."""
        detect = self.hw.detect_display_session_type
        self.assertEqual(
            detect(env={"WAYLAND_DISPLAY": "wayland-0", "XDG_SESSION_TYPE": "tty"}),
            "Wayland",
        )
        self.assertEqual(
            detect(env={"WAYLAND_DISPLAY": "wayland-1"}),
            "Wayland",
        )
        self.assertEqual(
            detect(env={"WAYLAND_DISPLAY": "wayland-0", "DISPLAY": ":0", "XDG_SESSION_TYPE": "x11"}),
            "Wayland",
        )

    def test_detect_display_session_xdg_gdk_x11_and_headless_tty_fallbacks(self) -> None:
        detect = self.hw.detect_display_session_type

        class _GdkWaylandDisplay:
            pass

        class _GdkX11Display:
            pass

        self.assertEqual(detect(env={"XDG_SESSION_TYPE": "wayland"}), "Wayland")
        self.assertEqual(detect(env={"XDG_SESSION_TYPE": "x11"}), "X11")
        self.assertEqual(detect(env={"XDG_SESSION_TYPE": "tty", "DISPLAY": ":0"}), "X11")
        self.assertEqual(
            detect(env={"XDG_SESSION_TYPE": "tty"}, gdk_display=_GdkWaylandDisplay()),
            "Wayland",
        )
        self.assertEqual(
            detect(env={"XDG_SESSION_TYPE": "tty"}, gdk_display=_GdkX11Display()),
            "X11",
        )
        self.assertEqual(detect(env={"XDG_SESSION_TYPE": "tty"}, gdk_display=None), "TTY")
        self.assertEqual(detect(env={}, gdk_display=None), "Wayland")

    def test_sound_and_mouse_dialogs_inherit_aero7_property_sheet_dialog(self) -> None:
        self.assertTrue(
            issubclass(self.hw.Aero7SoundPropertiesDialog, self.aw.Aero7PropertySheetDialog),
            "Aero7SoundPropertiesDialog must inherit M12 Aero7PropertySheetDialog",
        )
        self.assertTrue(
            issubclass(self.hw.Aero7MousePropertiesDialog, self.aw.Aero7PropertySheetDialog),
            "Aero7MousePropertiesDialog must inherit M12 Aero7PropertySheetDialog",
        )
        self.assertEqual(
            self.hw._SOUND_PROPS_TAB_INDEX,
            {"playback": 0, "recording": 1, "sounds": 2, "communications": 3},
        )
        self.assertEqual(
            self.hw._MOUSE_PROPS_TAB_INDEX,
            {"buttons": 0, "pointers": 1, "pointer_options": 2, "wheel": 3},
        )

    def test_wpctl_audio_parsers_and_device_display_split(self) -> None:
        self.assertEqual(self.hw._parse_wpctl_volume("Volume: 0.40"), (40, False))
        self.assertEqual(self.hw._parse_wpctl_volume("Volume: 0.75 [MUTED]"), (75, True))
        self.assertEqual(self.hw._parse_wpctl_volume("Volume: 1.50"), (150, False))

        sample_status = (
            "Audio\n"
            " ├─ Sinks:\n"
            " │  *   47. Built-in Audio Analog Stereo             [vol: 0.40]\n"
            " │      52. HDMI / DisplayPort Output                [vol: 0.80 MUTED]\n"
            " ├─ Sources:\n"
            " │  *   61. Built-in Microphone                      [vol: 0.90]\n"
            " └─ Filters:\n"
        )
        sinks, sources = self.hw._parse_wpctl_status(sample_status)
        self.assertEqual(len(sinks), 2)
        self.assertTrue(sinks[0]["default"])
        self.assertEqual(sinks[0]["volume"], 40)
        self.assertFalse(sinks[0]["muted"])
        self.assertFalse(sinks[1]["default"])
        self.assertTrue(sinks[1]["muted"])
        self.assertEqual(len(sources), 1)
        self.assertTrue(sources[0]["default"])
        self.assertEqual(sources[0]["volume"], 90)

        t = lambda k, **_kw: self.hw.HW_STRINGS["zh-CN"].get(k, k)
        title, sub, icon = self.hw._split_audio_device_display(
            "ES1371/ES1373 / Creative Labs CT2518 (Audio PCI)", False, "wpctl", t
        )
        self.assertEqual(title, "扬声器")
        self.assertIn("Creative Labs", sub)
        self.assertEqual(icon, "audio-speakers")

    def test_win7_hardware_constants_and_double_click_slider_curve(self) -> None:
        # 8 Sound schemes: No Sounds + 7 Win7 Aero themes
        self.assertEqual(len(self.hw.BUILTIN_SOUND_SCHEMES), 8)
        self.assertEqual(self.hw.BUILTIN_SOUND_SCHEMES[0][0], self.hw.NO_SOUNDS_SCHEME_ID)
        self.assertEqual(self.hw.BUILTIN_SOUND_SCHEMES[1][0], "Aero7-Sounds")
        # 19 Program events, 15 Win7 cursor roles, 3 cursor sizes, 5 curated integer-pixel Display text presets (ADR-0003)
        self.assertEqual(len(self.hw.SOUND_EVENTS), 19)
        self.assertEqual(len(self.hw.CURSOR_ROLES_15), 15)
        self.assertEqual(self.hw.CURSOR_SIZES, (24, 32, 48))
        self.assertEqual([p[0] for p in self.hw.TEXT_SCALE_PRESETS], [1.0, 1.166667, 1.25, 1.333333, 1.5])
        # Double-click slider monotonic inverse mapping (0=Slow/900ms -> 10=Fast/180ms)
        slow_ms = self.hw.slider_to_double_click_ms(0.0)
        fast_ms = self.hw.slider_to_double_click_ms(10.0)
        self.assertEqual(slow_ms, self.hw.DOUBLE_CLICK_MAX_MS)
        self.assertEqual(fast_ms, self.hw.DOUBLE_CLICK_MIN_MS)
        self.assertGreater(slow_ms, fast_ms)
        mid_slider = self.hw.double_click_ms_to_slider(540)
        self.assertAlmostEqual(mid_slider, 5.0, places=1)

    def test_dual_track_gdctl_scale_argv_and_unified_display_scale(self) -> None:
        """Pure unit tests for Path 1 (`gdctl`) + Path 2 (`ui-scale-factor`) Display helpers."""
        mons_single = [
            {
                "connector": "Virtual-1",
                "primary": True,
                "scale": 1.0,
                "supported_scales": [1.0, 1.25, 1.5, 1.75, 2.0],
                "x": 0,
                "y": 0,
                "transform": 0,
            }
        ]
        argv = self.hw.build_gdctl_scale_argv(mons_single, 1.25, persistent=True)
        self.assertEqual(argv, ["gdctl", "set", "-P", "-L", "-M", "Virtual-1", "--scale", "1.25", "--primary"])

        # Unsupported fractional scale returns None (safely falls back to Path 2)
        mons_int_only = [dict(mons_single[0], supported_scales=[1.0, 2.0])]
        self.assertIsNone(self.hw.build_gdctl_scale_argv(mons_int_only, 1.25))

        # Multi-monitor preserves secondary connector, scale, and coordinates
        mons_dual = [
            mons_single[0],
            {
                "connector": "HDMI-1",
                "primary": False,
                "scale": 1.0,
                "supported_scales": [1.0, 1.25, 1.5],
                "x": 2048,
                "y": 0,
                "transform": 0,
            },
        ]
        argv_dual = self.hw.build_gdctl_scale_argv(mons_dual, 1.5, persistent=True)
        assert argv_dual is not None
        self.assertIn("Virtual-1", argv_dual)
        self.assertIn("HDMI-1", argv_dual)
        self.assertIn("1.5", argv_dual)
        self.assertIn("2048", argv_dual)

        # Priority: live compositor scale (>1.05) > explicit Aero7 ui-scale-factor > text-scaling-factor
        class _FakeSchema:
            def __init__(self, keys: set[str]) -> None:
                self._keys = keys

            def has_key(self, k: str) -> bool:
                return k in self._keys

        class _FakeGs:
            def __init__(self, data: dict[str, float]) -> None:
                self._data = data
                self._schema = _FakeSchema(set(data.keys()))

            def get_property(self, name: str) -> Any:
                return self._schema if name == "settings-schema" else None

            def get_double(self, k: str) -> float:
                return self._data[k]

        aero_gs = _FakeGs({"ui-scale-factor": 1.25})
        iface_gs = _FakeGs({"text-scaling-factor": 1.25})

        # ADR-0003: text scaling is strictly decoupled from compositor scale and snapped to curated crisp presets
        self.assertEqual(
            self.hw.resolve_unified_display_scale({"monitors": [dict(mons_single[0], scale=1.5)]}, iface_gs, aero_gs),
            (1.25, "text-decoupled"),
        )
        iface_gs_100 = _FakeGs({"text-scaling-factor": 1.0})
        self.assertEqual(
            self.hw.resolve_unified_display_scale({"monitors": mons_single}, iface_gs_100, aero_gs),
            (1.0, "text-decoupled"),
        )


# ---------------------------------------------------------------------------
# 2. Track C3 Structural UI Parity Guards (`pages_hardware.py`)
# ---------------------------------------------------------------------------

class TestTrackC3HardwareUIParity(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.sound_dlg_src = (CP_DIR / "dialogs" / "sound_dialog.py").read_text(encoding="utf-8")
        cls.sound_dlg_tree = ast.parse(cls.sound_dlg_src)
        cls.mouse_dlg_src = (CP_DIR / "dialogs" / "mouse_dialog.py").read_text(encoding="utf-8")
        cls.mouse_dlg_tree = ast.parse(cls.mouse_dlg_src)
        cls.hw_pages_src = (CP_DIR / "pages" / "hardware_pages.py").read_text(encoding="utf-8")
        cls.hw_pages_tree = ast.parse(cls.hw_pages_src)
        cls.hw_backend_src = (CP_DIR / "backend" / "hardware_backend.py").read_text(encoding="utf-8")
        cls.hw_backend_tree = ast.parse(cls.hw_backend_src)
        cls.dialogs_css_src = (CP_DIR / "controlpanel_dialogs.css").read_text(encoding="utf-8")

    def test_sound_dialog_propsheet_dimensions_4tabs_and_sounds_layout(self) -> None:
        cls_node = _get_ast_class(self.sound_dlg_tree, "Aero7SoundPropertiesDialog")
        self.assertIsNotNone(cls_node)
        assert cls_node is not None
        base_names = [b.id for b in cls_node.bases if isinstance(b, ast.Name)]
        self.assertIn("Aero7PropertySheetDialog", base_names)

        # Verify dimensions (418x472), 4 tabs added via add_tab(), and dirty/cancel hooks
        cls_seg = ast.get_source_segment(self.sound_dlg_src, cls_node) or ""
        self.assertIn("width=418", cls_seg)
        self.assertIn("height=472", cls_seg)
        self.assertEqual(cls_seg.count("self.add_tab("), 4)
        self.assertIsNotNone(_get_ast_method(cls_node, "on_apply_changes"))
        self.assertIsNotNone(_get_ast_method(cls_node, "_handle_cancel"))

        # Verify Sounds tab 1:1 ordering matching win7_ref_b3_sound_schemes.png:
        sounds_m = _get_ast_method(cls_node, "_build_sounds_tab")
        self.assertIsNotNone(sounds_m)
        assert sounds_m is not None
        s_seg = ast.get_source_segment(self.sound_dlg_src, sounds_m) or ""
        idx_scheme_row = s_seg.find("sch_row.append(sch_dd)")
        idx_save_inline = s_seg.find("sch_row.append(btn_save_as)")
        idx_del_inline = s_seg.find("sch_row.append(btn_del)")
        idx_hint = s_seg.find("snd.dlg.sounds_change_hint")
        idx_tree = s_seg.find("page.append(tree_scroll)")
        idx_startup = s_seg.find("page.append(startup_chk)")
        idx_sounds_bar = s_seg.find("snd.dlg.sounds_file_accel")
        idx_play_tri = s_seg.find("_make_play_triangle_icon()")
        self.assertTrue(
            0 <= idx_scheme_row < idx_save_inline < idx_del_inline < idx_hint < idx_tree < idx_startup < idx_sounds_bar < idx_play_tri,
            "Sounds tab layout order drifted from win7_ref_b3_sound_schemes.png",
        )

    def test_mouse_dialog_propsheet_dimensions_4tabs_and_pointers_layout(self) -> None:
        cls_node = _get_ast_class(self.mouse_dlg_tree, "Aero7MousePropertiesDialog")
        self.assertIsNotNone(cls_node)
        assert cls_node is not None
        base_names = [b.id for b in cls_node.bases if isinstance(b, ast.Name)]
        self.assertIn("Aero7PropertySheetDialog", base_names)

        cls_seg = ast.get_source_segment(self.mouse_dlg_src, cls_node) or ""
        self.assertIn("width=418", cls_seg)
        self.assertIn("height=485", cls_seg)
        self.assertEqual(cls_seg.count("self.add_tab("), 4)
        self.assertIn("self.make_groupbox(title)", cls_seg)
        self.assertIsNotNone(_get_ast_method(cls_node, "on_apply_changes"))
        self.assertIsNotNone(_get_ast_method(cls_node, "_handle_cancel"))

        # Default initial_tab must remain "pointers"
        init_m = _get_ast_method(cls_node, "__init__")
        assert init_m is not None
        init_seg = ast.get_source_segment(self.mouse_dlg_src, init_m) or ""
        self.assertIn('initial_tab: str | int = "pointers"', init_seg)

        # Pointers tab: 64x64 preview box + 15 roles + Use Default + Browse + 2 checkboxes
        ptr_m = _get_ast_method(cls_node, "_build_pointers_tab")
        assert ptr_m is not None
        p_seg = ast.get_source_segment(self.mouse_dlg_src, ptr_m) or ""
        self.assertIn("prev_frame.set_size_request(64, 64)", p_seg)
        self.assertIn("CURSOR_ROLES_15", p_seg)
        self.assertIn("mouse.dlg.enable_shadow", p_seg)
        self.assertIn("mouse.dlg.allow_theme_cursors", p_seg)
        self.assertIn("mouse.dlg.btn_use_default", p_seg)
        self.assertIn("mouse.dlg.btn_browse", p_seg)

        # Guard GTK4 real CSS element name `list` (not GTK3 `listbox`) in externalized controlpanel_dialogs.css
        self.assertIn("list.mp-role-list > row:selected", self.dialogs_css_src)
        self.assertIn("list.sp-tree-list > row:selected", self.dialogs_css_src)
        self.assertIn("list.sp-device-list > row:selected", self.dialogs_css_src)
        self.assertNotIn("listbox.mp-role-list", self.dialogs_css_src)
        self.assertNotIn("listbox.sp-tree-list", self.dialogs_css_src)

    def test_embedded_sound_mouse_display_and_defaults_parity(self) -> None:
        funcs = {n.name: n for n in self.hw_pages_tree.body if isinstance(n, ast.FunctionDef)}
        be_funcs = {n.name: n for n in self.hw_backend_tree.body if isinstance(n, ast.FunctionDef)}

        # 1. Sound page: full-color Win7 Cairo icons & direct 0/1/2/3 tab links
        snd_seg = ast.get_source_segment(self.hw_pages_src, funcs["rebuild_sound_page"]) or ""
        self.assertIn('_make_win7_hw_cairo_icon("sound_schemes"', snd_seg)
        self.assertIn('_make_win7_hw_cairo_icon("sound_devices"', snd_seg)
        self.assertIn('_make_win7_hw_cairo_icon("sound_volume"', snd_seg)
        self.assertNotIn('"audio-speakers"', snd_seg)
        self.assertIn("open_sound_properties_dialog(win, 0", snd_seg)
        self.assertIn("open_sound_properties_dialog(win, 2", snd_seg)
        self.assertIn('("snd.hub.recording_link", 1)', snd_seg)
        self.assertIn('("snd.hub.comm_link", 3)', snd_seg)

        # 2. Mouse page: spacious 24/32/48 px radio buttons
        mouse_seg = ast.get_source_segment(self.hw_pages_src, funcs["rebuild_mouse_page"]) or ""
        self.assertIn("sz_radios_box = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=22)", mouse_seg)
        self.assertIn('rb.add_css_class("hw-win7-radio")', mouse_seg)

        # 3. Display page: Wayland session helper + 3 radios + inline Preview rule + right Apply(A)
        disp_seg = ast.get_source_segment(self.hw_pages_src, funcs["rebuild_display_page"]) or ""
        collect_seg = ast.get_source_segment(self.hw_backend_src, be_funcs["collect_display_info"]) or ""
        self.assertIn("detect_display_session_type(", collect_seg)
        self.assertIn('rad.add_css_class("hw-win7-radio")', disp_seg)
        self.assertIn("Gtk.Separator(orientation=Gtk.Orientation.HORIZONTAL)", disp_seg)
        self.assertIn('prev_rule.add_css_class("hw-win7-preview-rule")', disp_seg)
        self.assertIn("_make_display_scale_preview_widget(", disp_seg)

        # 4. Default Programs: 32px full-color Win7 icons, zero broken "applications-multimedia"
        defp_seg = ast.get_source_segment(self.hw_pages_src, funcs["rebuild_default_programs_page"]) or ""
        self.assertNotIn('"applications-multimedia"', defp_seg)
        self.assertIn('_make_win7_hw_cairo_icon("default_access", 32)', defp_seg)
        self.assertEqual(defp_seg.count("icon_size=32"), 4)
        self.assertIn("hw-win7-assoc-hdr-sep", defp_seg)

    def test_hw_strings_5lang_parity_and_win7_accelerators(self) -> None:
        hw, _aw = _import_pages_hardware_headless()
        tbl: dict[str, dict[str, str]] = hw.HW_STRINGS
        self.assertEqual(set(tbl.keys()), set(LANGS))
        en_keys = set(tbl["en"].keys())
        self.assertGreaterEqual(len(en_keys), 330)
        for lg in LANGS:
            self.assertEqual(set(tbl[lg].keys()), en_keys, f"HW_STRINGS key mismatch for {lg}")
            for k, v in tbl[lg].items():
                self.assertIsInstance(v, str)
                self.assertTrue(v.strip(), f"Empty HW_STRINGS[{lg!r}][{k!r}]")

        zh = tbl["zh-CN"]
        self.assertEqual(zh["snd.dlg.scheme_accel"], "声音方案(H):")
        self.assertEqual(zh["snd.dlg.btn_save_as_accel"], "另存为(V)...")
        self.assertEqual(zh["snd.dlg.btn_delete_accel"], "删除(D)")
        self.assertEqual(zh["snd.dlg.events_accel"], "程序事件(E):")
        self.assertEqual(zh["snd.dlg.play_startup_accel"], "播放 Windows 启动声音(P)")
        self.assertEqual(zh["snd.dlg.sounds_file_accel"], "声音(S):")
        self.assertEqual(zh["snd.dlg.btn_test_t"], "测试(T)")
        self.assertEqual(zh["snd.dlg.btn_browse_b"], "浏览(B)...")
        self.assertEqual(zh["disp.win7_heading"], "使阅读屏幕上的内容更容易")
        self.assertIn("100%", zh["disp.scale_100"])
        self.assertIn("125%", zh["disp.scale_125"])
        self.assertIn("150%", zh["disp.scale_150"])


# ---------------------------------------------------------------------------
# 3. M13 Frozen Contract Cross-Track & Suite-Wide Guardrails
# ---------------------------------------------------------------------------

class TestM13ControlPanelContractGuardrails(unittest.TestCase):
    def test_controlpanel_files_pure_unix_lf_and_zero_third_party_imports(self) -> None:
        checked_files = (
            *sorted(CP_DIR.rglob("*.py")),
            *sorted(CP_DIR.glob("*.css")),
            CONTRACT_DOC,
            Path(__file__).resolve(),
        )
        for path in checked_files:
            if "__pycache__" in path.parts:
                continue
            self.assertTrue(path.is_file(), f"Missing required file: {path}")
            self.assertNotIn(b"\r\n", path.read_bytes(), f"{path.name} must use pure Unix LF")

        stdlib_names = set(getattr(sys, "stdlib_module_names", set()))
        allowed_local = {
            "gi",
            "cairo",
            "common",
            "controlpanel",
            "cp_i18n",
            "pages_hardware",
            "pages_personalize",
            "aero7_control_panel",
            "aero7_window",
            "aero7_nav_bar",
            "aero7_pixbuf",
        }
        for py in sorted(CP_DIR.rglob("*.py")):
            if "__pycache__" in py.parts:
                continue
            tree = ast.parse(py.read_text(encoding="utf-8"))
            for node in ast.walk(tree):
                if isinstance(node, ast.Import):
                    for alias in node.names:
                        top = alias.name.split(".")[0]
                        self.assertTrue(
                            top in stdlib_names or top in allowed_local,
                            f"Forbidden external dependency '{top}' in {py.name}",
                        )
                elif isinstance(node, ast.ImportFrom) and node.module and node.level == 0:
                    top = node.module.split(".")[0]
                    self.assertTrue(
                        top in stdlib_names or top in allowed_local,
                        f"Forbidden external dependency '{top}' in {py.name}",
                    )

    def test_gtk4_css_strict_zero_illegal_properties(self) -> None:
        dialogs_css = CP_DIR / "controlpanel_dialogs.css"
        tokens_css = COMMON_DIR / "aero7_tokens.css"
        css_bundles: list[tuple[str, str]] = [
            ("controlpanel.css", CP_CSS.read_text(encoding="utf-8")),
            ("controlpanel_dialogs.css", dialogs_css.read_text(encoding="utf-8")),
            ("aero7_chrome.css", CHROME_CSS.read_text(encoding="utf-8")),
            ("aero7_tokens.css", tokens_css.read_text(encoding="utf-8")),
        ]
        self.assertGreaterEqual(len(css_bundles), 4)

        forbidden_gtk4 = (
            (r"(?<![a-zA-Z0-9_-])backdrop-filter\s*:", "backdrop-filter is invalid in GTK4 CSS"),
            (r"(?<![a-zA-Z0-9_-])position\s*:", "position is invalid in GTK4 CSS"),
            (r"(?<![a-zA-Z0-9_-])z-index\s*:", "z-index is invalid in GTK4 CSS"),
            (r"(?<![a-zA-Z0-9_-])display\s*:", "display is invalid in GTK4 CSS"),
            (r"(?<![a-zA-Z0-9_-])flex-direction\s*:", "flex-direction is invalid in GTK4 CSS"),
            (r"(?<![a-zA-Z0-9_-])grid-template", "grid-template is invalid in GTK4 CSS"),
            (r"(?<![a-zA-Z0-9_-])gap\s*:", "gap is invalid in GTK4 CSS"),
            (r"(?<![a-zA-Z0-9_-])cursor\s*:", "cursor is invalid in GTK4 CSS"),
            (r"(?<![a-zA-Z0-9_-])text-decoration\s*:", "text-decoration shorthand is invalid in GTK4 CSS (use text-decoration-line)"),
            (r"(?<![a-zA-Z0-9_-])background-gradient-direction\s*:", "St CSS gradient syntax invalid in GTK4"),
        )
        for label, css in css_bundles:
            self.assertNotIn("{{", css, f"Unresolved template token in {label}")
            self.assertNotIn("}}", css, f"Unresolved template token in {label}")
            stripped = re.sub(r"/\*.*?\*/", "", css, flags=re.DOTALL)
            self.assertEqual(
                stripped.count("{"),
                stripped.count("}"),
                f"Unbalanced CSS braces in {label}",
            )
            for pattern, reason in forbidden_gtk4:
                self.assertIsNone(
                    re.search(pattern, stripped, flags=re.IGNORECASE),
                    f"{label} violates GTK4 CSS grammar: {reason}",
                )

    def test_all_three_controlpanel_i18n_dicts_strict_5lang_parity(self) -> None:
        cp_i18n_py = CP_DIR / "cp_i18n.py"
        for dict_name in ("CP_STRINGS", "PERS_STRINGS", "HW_STRINGS"):
            key_map = _extract_top_level_str_dict_keys(cp_i18n_py, dict_name)
            self.assertEqual(set(key_map.keys()), set(LANGS), f"{dict_name} missing languages")
            en_keys = key_map["en"]
            self.assertGreater(len(en_keys), 50, f"{dict_name} unexpectedly small")
            for lg in LANGS:
                self.assertEqual(
                    key_map[lg],
                    en_keys,
                    f"cp_i18n.py {dict_name}[{lg!r}] keys out of sync with 'en'",
                )

    def test_frozen_cross_track_public_exports_contract(self) -> None:
        """Enforce M13 Contract §1.3 stable cross-track public facade exports across modular package."""
        def _module_exported_names(py_path: Path) -> set[str]:
            tree = ast.parse(py_path.read_text(encoding="utf-8"))
            names: set[str] = set()
            for n in tree.body:
                if isinstance(n, (ast.FunctionDef, ast.ClassDef)):
                    names.add(n.name)
                elif isinstance(n, ast.ImportFrom):
                    for a in n.names:
                        names.add(a.asname or a.name)
                elif isinstance(n, ast.AnnAssign) and isinstance(n.target, ast.Name):
                    names.add(n.target.id)
                elif isinstance(n, ast.Assign) and len(n.targets) == 1 and isinstance(n.targets[0], ast.Name):
                    names.add(n.targets[0].id)
            return names

        hw_exports = _module_exported_names(HW_PY)
        for sym in (
            "cleanup_hardware_timers",
            "rebuild_default_programs_page",
            "rebuild_display_page",
            "rebuild_mouse_page",
            "rebuild_sound_page",
            "open_sound_properties_dialog",
            "open_mouse_properties_dialog",
            "get_active_sound_scheme_id",
            "get_active_sound_scheme_summary",
            "apply_sound_scheme",
            "detect_display_session_type",
            "HW_STRINGS",
        ):
            self.assertIn(sym, hw_exports, f"pages_hardware.py missing frozen symbol {sym}")

        pers_exports = _module_exported_names(PERS_PY)
        for sym in (
            "_schema_has_key",
            "cleanup_personalize_timers",
            "rebuild_change_picture_page",
            "rebuild_desktop_background_page",
            "rebuild_fonts_page",
            "rebuild_personalization_page",
            "rebuild_users_page",
            "rebuild_window_color_page",
            "sync_personalization_from_gsettings",
            "PERS_STRINGS",
        ):
            self.assertIn(sym, pers_exports, f"pages_personalize.py missing frozen symbol {sym}")

        cp_tree = ast.parse(CP_MAIN_PY.read_text(encoding="utf-8"))
        cp_cls = _get_ast_class(cp_tree, "Aero7ControlPanelWindow")
        self.assertIsNotNone(cp_cls)
        assert cp_cls is not None
        cp_methods = {m.name for m in cp_cls.body if isinstance(m, ast.FunctionDef)}
        for meth in (
            "navigate",
            "_make_subpage_shell",
            "_make_sidebar",
            "_make_section_header",
            "_make_win7_link",
            "_make_kv_row",
            "_show_notice",
            "t",
        ):
            self.assertIn(meth, cp_methods, f"Aero7ControlPanelWindow missing frozen method {meth}")

    def test_personalization_permanent_no_screensaver_lock(self) -> None:
        """Enforce M13 Contract §1.1: Personalization strictly has NO Screen Saver entry/dialog."""
        pers_keys = _extract_top_level_str_dict_keys(CP_DIR / "cp_i18n.py", "PERS_STRINGS")
        for lg, keys in pers_keys.items():
            for k in keys:
                self.assertNotRegex(
                    k,
                    r"screen.?saver",
                    f"Forbidden screen saver i18n key '{k}' in PERS_STRINGS[{lg!r}]",
                )

        for py in sorted(CP_DIR.rglob("*.py")):
            if "__pycache__" in py.parts:
                continue
            tree = ast.parse(py.read_text(encoding="utf-8"))
            for node in ast.walk(tree):
                if isinstance(node, (ast.FunctionDef, ast.ClassDef)):
                    self.assertNotRegex(
                        node.name,
                        r"screen.?saver",
                        f"Forbidden screen saver symbol '{node.name}' in {py.name}",
                    )

    def test_cross_track_m12_primitives_and_c1_c2_merged_contracts(self) -> None:
        """
        Post-merge M13 integration guard: unconditionally enforce M12 shared primitives
        and Track C1 / C2 / C3 parity contracts across the modular Control Panel package.
        """
        # 1. Shared M12 primitives in src/apps/common/
        win_tree = ast.parse(AERO7_WINDOW_PY.read_text(encoding="utf-8"))
        self.assertIsNotNone(_get_ast_class(win_tree, "Aero7PropertySheetDialog"))
        self.assertIsNotNone(_get_ast_class(win_tree, "Win32MenuPopover"))
        nav_tree = ast.parse(AERO7_NAV_BAR_PY.read_text(encoding="utf-8"))
        nav_cls = _get_ast_class(nav_tree, "Win7NavBar")
        self.assertIsNotNone(nav_cls)
        assert nav_cls is not None
        self.assertIsNotNone(_get_ast_method(nav_cls, "set_backdrop"))

        # 2. Track C1 hard post-merge guards (shell + dialogs/region_dialog.py + backend/system_backend.py)
        cp_src = CP_MAIN_PY.read_text(encoding="utf-8")
        sys_be_src = (CP_DIR / "backend" / "system_backend.py").read_text(encoding="utf-8")
        region_src = (CP_DIR / "dialogs" / "region_dialog.py").read_text(encoding="utf-8")

        self.assertIn("open_region_properties_dialog", cp_src, "Track C1 missing open_region_properties_dialog")
        self.assertIn("Aero7PropertySheetDialog", region_src, "Track C1 missing Aero7PropertySheetDialog import/use")
        self.assertRegex(
            region_src,
            r"class\s+\w*Region\w*Dialog\s*\(\s*Aero7PropertySheetDialog\s*\)",
            "Track C1 Region modal must inherit Aero7PropertySheetDialog",
        )
        self.assertIn("PAGE_ALIASES", cp_src + sys_be_src, "Track C1 missing PAGE_ALIASES")
        self.assertIn("resolve_page_alias", cp_src, "Track C1 missing resolve_page_alias re-export")
        self.assertIn("def resolve_page_alias(", cp_src + sys_be_src, "Track C1 missing resolve_page_alias()")
        for alias in ("personalize", "wallpaper", "wincolor", "defaults"):
            self.assertIn(f'"{alias}"', cp_src + sys_be_src, f"Track C1 PAGE_ALIASES missing '{alias}'")
        self.assertIn("Win32MenuPopover", cp_src, "Track C1 missing Win32MenuPopover adoption")
        self.assertIn("set_backdrop", cp_src, "Track C1 missing nav_bar.set_backdrop() sync")

        # 3. Track C2 hard post-merge guards (dialogs/deskicons_dialog.py + pages/accounts_fonts_pages.py + pages/personalize_pages.py)
        desk_src = (CP_DIR / "dialogs" / "deskicons_dialog.py").read_text(encoding="utf-8")
        acct_src = (CP_DIR / "pages" / "accounts_fonts_pages.py").read_text(encoding="utf-8")
        pers_pages_src = (CP_DIR / "pages" / "personalize_pages.py").read_text(encoding="utf-8")
        desk_tree = ast.parse(desk_src)
        self.assertIn("Aero7PropertySheetDialog", desk_src, "Track C2 missing Aero7PropertySheetDialog")
        self.assertIn("Win32MenuPopover", pers_pages_src + acct_src, "Track C2 missing Win32MenuPopover")
        desk_cls = next(
            (
                n
                for n in desk_tree.body
                if isinstance(n, ast.ClassDef) and "DesktopIcon" in n.name
            ),
            None,
        )
        self.assertIsNotNone(desk_cls, "Track C2 missing Desktop Icons Aero7PropertySheetDialog subclass")
        assert desk_cls is not None
        bases = [b.id for b in desk_cls.bases if isinstance(b, ast.Name)]
        self.assertIn(
            "Aero7PropertySheetDialog",
            bases,
            f"Track C2 {desk_cls.name} must inherit Aero7PropertySheetDialog",
        )
        self.assertIn("cp-b2-user-card", acct_src, "Track C2 missing simplified Win7 User Accounts glass card")


if __name__ == "__main__":
    unittest.main()
