#!/usr/bin/env python3
"""
Track 4 (R3) Control Panel 98% Parity Unit & Contract Test Suite.

Pure Python standard library `unittest` (zero GTK display server, zero third-party pip deps;
runs identically on Windows dev hosts and AlmaLinux 10).

Covers all 6 eliminated Control Panel stub/delegation gaps:
  1. Programs & Features real Uninstall / Repair (`pkg_id`, command builders, safety validation,
     confirmation + live async `Aero7PackageActionDialog`).
  2. `sysdm.cpl` full functional parity (Remote tab `on_apply_changes` + `build_remote_apply_commands`,
     async hostname rename, `Aero7EnvVarsDialog` + atomic `90-aero7.conf` parser/writer,
     `Aero7VisualEffectsDialog` + GSettings presets & bindings).
  3. Power Options sleep timeouts (AC/Battery) & power button action GSettings mappings + `Win32ComboBox`.
  4. Network & Sharing Center `Aero7AdapterStatusDialog` (1s sysfs RX/TX counters, link speed,
     Details / Disable-Enable / Diagnose / IPv4-DNS `nmcli` command builder).
  5. User Accounts native `Aero7ChangePasswordDialog` (client-side validation, hint persistence,
     output redaction, stdlib `pty` worker wiring).
  6. Default Programs native `Aero7FileAssociationsDialog` (`/usr/share/mime/globs2` weight parser,
     built-in fallback table, live search filter, `open_with_dialog` / `gio mime` integration).
  7. 100% 5-language (`en/zh-CN/zh-TW/ja/ko`) key & `{placeholder}` parity, ADR-0001 L2 NO-screensaver
     lock, zero `Gtk.FileDialog()`, pure Unix LF, and zero third-party pip imports.
"""

from __future__ import annotations

import ast
import importlib
import re
import sys
import tempfile
import types
import unittest
from pathlib import Path
from typing import Any
from unittest import mock

REPO_ROOT = Path(__file__).resolve().parents[1]
SRC_DIR = REPO_ROOT / "src"
APPS_DIR = SRC_DIR / "apps"
CP_DIR = APPS_DIR / "controlpanel"

LANGS = ("en", "zh-CN", "zh-TW", "ja", "ko")
PLACEHOLDER_RE = re.compile(r"\{([a-zA-Z_][a-zA-Z0-9_]*)(?:[^}]*)\}")


def _make_headless_gi_cairo_stubs() -> dict[str, types.ModuleType]:
    """Minimal headless PyGObject + Cairo stubs for Windows/CI unittest execution."""

    class _DummyWidget:
        def __init__(self, *args: Any, **kwargs: Any) -> None:
            pass

        def __getattr__(self, _name: str) -> Any:
            return lambda *_a, **_kw: None

    class _DummyGObject:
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
        Frame=_DummyWidget,
        Notebook=_DummyWidget,
        DrawingArea=_DummyWidget,
        CheckButton=_DummyWidget,
        Button=_DummyWidget,
        ToggleButton=_DummyWidget,
        Label=_DummyWidget,
        Image=_DummyWidget,
        Entry=_DummyWidget,
        PasswordEntry=_DummyWidget,
        TextView=_DummyWidget,
        ProgressBar=_DummyWidget,
        ScrolledWindow=_DummyWidget,
        ListBox=_DummyWidget,
        ListBoxRow=_DummyWidget,
        DropDown=_DummyWidget,
        Scale=_DummyWidget,
        Separator=_DummyWidget,
        SpinButton=_DummyWidget,
        Overlay=_DummyWidget,
        Expander=_DummyWidget,
        ColumnView=_DummyWidget,
        ColumnViewColumn=_DummyWidget,
        SignalListItemFactory=_DummyWidget,
        CustomFilter=_DummyWidget,
        FilterListModel=_DummyWidget,
        SingleSelection=_DummyWidget,
        GestureClick=_DummyWidget,
        EventControllerKey=_DummyWidget,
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
        WrapMode=types.SimpleNamespace(WORD=0, CHAR=1, WORD_CHAR=2),
        FilterChange=types.SimpleNamespace(DIFFERENT=0),
        Ordering=types.SimpleNamespace(SMALLER=-1, EQUAL=0, LARGER=1),
        INVALID_LIST_POSITION=0xFFFFFFFF,
        STYLE_PROVIDER_PRIORITY_USER=800,
    )
    gdk_mod = types.SimpleNamespace(
        Display=_DummyDisplay,
        ModifierType=types.SimpleNamespace(CONTROL_MASK=1, SHIFT_MASK=2, ALT_MASK=4, SUPER_MASK=8),
    )
    gio_mod = types.SimpleNamespace(
        Settings=_DummyWidget,
        SettingsSchemaSource=types.SimpleNamespace(get_default=lambda: None),
        ListStore=types.SimpleNamespace(new=lambda *_a: _DummyWidget()),
        File=types.SimpleNamespace(new_for_path=lambda p: p, new_for_uri=lambda u: u),
        AppInfo=types.SimpleNamespace(
            get_default_for_type=lambda *_a, **_kw: None,
            get_all_for_type=lambda *_a, **_kw: [],
            get_all=lambda *_a, **_kw: [],
        ),
        AsyncResult=_DummyWidget,
    )
    glib_mod = types.SimpleNamespace(
        idle_add=lambda fn, *a: (fn(*a), 0)[1] if callable(fn) else 0,
        timeout_add=lambda *_a, **_kw: 1,
        source_remove=lambda *_a, **_kw: True,
    )
    gobject_mod = types.SimpleNamespace(Object=_DummyGObject)
    pango_mod = types.SimpleNamespace(
        EllipsizeMode=types.SimpleNamespace(NONE=0, START=1, MIDDLE=2, END=3),
    )
    pixbuf_mod = types.SimpleNamespace(Pixbuf=_DummyWidget)

    gi_mod = types.ModuleType("gi")
    gi_mod.require_version = lambda *_a, **_kw: None  # type: ignore[attr-defined]
    repo_mod = types.ModuleType("gi.repository")
    repo_mod.Gtk = gtk_mod  # type: ignore[attr-defined]
    repo_mod.Gdk = gdk_mod  # type: ignore[attr-defined]
    repo_mod.Gio = gio_mod  # type: ignore[attr-defined]
    repo_mod.GLib = glib_mod  # type: ignore[attr-defined]
    repo_mod.GObject = gobject_mod  # type: ignore[attr-defined]
    repo_mod.Pango = pango_mod  # type: ignore[attr-defined]
    repo_mod.PangoCairo = types.SimpleNamespace()  # type: ignore[attr-defined]
    repo_mod.GdkPixbuf = pixbuf_mod  # type: ignore[attr-defined]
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


def _ensure_headless_imports() -> None:
    if str(APPS_DIR) not in sys.path:
        sys.path.insert(0, str(APPS_DIR))
    need_stubs = False
    try:
        __import__("cairo")
        import gi as _gi  # type: ignore[import-not-found]
        _gi.require_version("Gtk", "4.0")
        from gi.repository import GObject as _GO, Gtk as _Gtk  # noqa: F401
        if not hasattr(_GO, "Object"):
            need_stubs = True
    except Exception:
        need_stubs = True

    if need_stubs:
        for name, mod in _make_headless_gi_cairo_stubs().items():
            sys.modules[name] = mod
        # Clear any partially cached controlpanel submodules imported under thinner stubs
        for key in list(sys.modules.keys()):
            if key == "controlpanel" or key.startswith("controlpanel.") or key == "common" or key.startswith("common."):
                del sys.modules[key]


class _FakeGSettings:
    """In-memory mock Gio.Settings with explicit schema key allowlist."""

    def __init__(self, initial: dict[str, Any], allowed_keys: set[str] | None = None) -> None:
        self.data: dict[str, Any] = dict(initial)
        self._allowed: set[str] = set(allowed_keys) if allowed_keys is not None else set(initial.keys())
        self.writes: list[tuple[str, Any]] = []

    def has_key(self, key: str) -> bool:
        return key in self._allowed

    def get_boolean(self, key: str) -> bool:
        if key not in self._allowed:
            raise KeyError(key)
        return bool(self.data[key])

    def set_boolean(self, key: str, val: bool) -> None:
        if key not in self._allowed:
            raise KeyError(key)
        self.data[key] = bool(val)
        self.writes.append((key, bool(val)))

    def get_int(self, key: str) -> int:
        if key not in self._allowed:
            raise KeyError(key)
        return int(self.data[key])

    def set_int(self, key: str, val: int) -> None:
        if key not in self._allowed:
            raise KeyError(key)
        self.data[key] = int(val)
        self.writes.append((key, int(val)))

    def get_string(self, key: str) -> str:
        if key not in self._allowed:
            raise KeyError(key)
        return str(self.data[key])

    def set_string(self, key: str, val: str) -> None:
        if key not in self._allowed:
            raise KeyError(key)
        self.data[key] = str(val)
        self.writes.append((key, str(val)))


# ---------------------------------------------------------------------------
# 1. Programs & Features Real Uninstall / Repair
# ---------------------------------------------------------------------------

class TestMech1ProgramsUninstallRepair(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        _ensure_headless_imports()
        cls.sys_be = importlib.import_module("controlpanel.backend.system_backend")

    def test_package_item_stores_pkg_id_and_defaults_cleanly(self) -> None:
        rpm_pkg = self.sys_be.PackageItem(
            name="vim-enhanced",
            version="9.1-1.el10",
            size_bytes=4096,
            size_str="4.0 KB",
            install_ts=1700000000,
            install_date="2026-01-01",
            summary="Vi IMproved",
            source="RPM",
            publisher="AlmaLinux",
            pkg_id="vim-enhanced",
        )
        self.assertEqual(rpm_pkg.pkg_id, "vim-enhanced")

        fp_pkg = self.sys_be.PackageItem(
            name="Firefox",
            version="135.0",
            size_bytes=120_000_000,
            size_str="120 MB",
            install_ts=0,
            install_date="—",
            summary="Web Browser",
            source="Flatpak",
            publisher="Mozilla (Flatpak)",
            pkg_id="org.mozilla.firefox",
        )
        self.assertEqual(fp_pkg.pkg_id, "org.mozilla.firefox")

        # Backward-compat default when pkg_id is omitted
        legacy_pkg = self.sys_be.PackageItem(
            name="curl",
            version="8.0",
            size_bytes=1024,
            size_str="1 KB",
            install_ts=0,
            install_date="—",
            summary="curl",
            source="RPM",
        )
        self.assertEqual(legacy_pkg.pkg_id, "curl")

    def test_collect_packages_raw_populates_real_pkg_id_for_rpm_and_flatpak(self) -> None:
        rpm_out = "libstdc++\t14.2.1-1.el10\t2048000\t1700000000\tAlmaLinux\tGNU Standard C++ Library\n"
        fp_out = "Firefox\torg.mozilla.firefox\t135.0\t240.5 MB\tFast Web Browser\n"

        def _fake_which(bin_name: str) -> str | None:
            return f"/usr/bin/{bin_name}" if bin_name in ("rpm", "flatpak") else None

        def _fake_run(argv: list[str], **_kw: Any) -> Any:
            if argv[0] == "rpm":
                return types.SimpleNamespace(returncode=0, stdout=rpm_out, stderr="")
            if argv[0] == "flatpak":
                return types.SimpleNamespace(returncode=0, stdout=fp_out, stderr="")
            return types.SimpleNamespace(returncode=1, stdout="", stderr="")

        with mock.patch.object(self.sys_be.shutil, "which", side_effect=_fake_which), mock.patch.object(
            self.sys_be.subprocess, "run", side_effect=_fake_run
        ):
            rows = self.sys_be.collect_packages_raw()

        by_name = {r["name"]: r for r in rows}
        self.assertIn("libstdc++", by_name)
        self.assertEqual(by_name["libstdc++"]["pkg_id"], "libstdc++")
        self.assertEqual(by_name["libstdc++"]["source"], "RPM")
        self.assertIn("Firefox", by_name)
        self.assertEqual(by_name["Firefox"]["pkg_id"], "org.mozilla.firefox")
        self.assertEqual(by_name["Firefox"]["source"], "Flatpak")

    def test_build_uninstall_and_repair_commands_rpm_and_flatpak(self) -> None:
        rpm_pkg = types.SimpleNamespace(name="libstdc++", pkg_id="libstdc++", source="RPM")
        fp_pkg = types.SimpleNamespace(name="Firefox", pkg_id="org.mozilla.firefox", source="Flatpak")
        epoch_rpm = types.SimpleNamespace(name="foo", pkg_id="foo_bar:1.2~rc1@x86_64", source="RPM")

        self.assertEqual(
            self.sys_be.build_uninstall_command(rpm_pkg),
            ["pkexec", "dnf", "remove", "-y", "libstdc++"],
        )
        self.assertEqual(
            self.sys_be.build_uninstall_command(fp_pkg),
            ["flatpak", "uninstall", "-y", "org.mozilla.firefox"],
        )
        self.assertEqual(
            self.sys_be.build_uninstall_command(epoch_rpm),
            ["pkexec", "dnf", "remove", "-y", "foo_bar:1.2~rc1@x86_64"],
        )
        self.assertEqual(
            self.sys_be.build_repair_command(rpm_pkg),
            ["pkexec", "dnf", "reinstall", "-y", "libstdc++"],
        )
        self.assertEqual(
            self.sys_be.build_repair_command(fp_pkg),
            ["flatpak", "repair", "--user"],
        )
        self.assertEqual(
            self.sys_be.build_repair_command(fp_pkg, system_scope=True),
            ["pkexec", "flatpak", "repair"],
        )

    def test_command_builders_reject_empty_and_unsafe_package_ids(self) -> None:
        bad_ids = (
            "",
            "   ",
            "-y",
            "--assumeyes",
            "vim; rm -rf /",
            "pkg$(whoami)",
            "pkg|cat",
            "pkg name",
            "../etc/passwd",
            "pkg`id`",
            "pkg\nnewline",
        )
        for bad in bad_ids:
            for src in ("RPM", "Flatpak"):
                pkg = types.SimpleNamespace(name="x", pkg_id=bad, source=src)
                with self.assertRaises(ValueError, msg=f"Should reject uninstall pkg_id={bad!r} ({src})"):
                    self.sys_be.build_uninstall_command(pkg)
                with self.assertRaises(ValueError, msg=f"Should reject repair pkg_id={bad!r} ({src})"):
                    self.sys_be.build_repair_command(pkg)

    def test_programs_ui_replaces_notice_stub_with_confirm_and_live_progress_dialog(self) -> None:
        src = (CP_DIR / "pages" / "system_pages.py").read_text(encoding="utf-8")
        tree = ast.parse(src)
        fn = next(n for n in tree.body if isinstance(n, ast.FunctionDef) and n.name == "on_prog_cmd_action")
        seg = ast.get_source_segment(src, fn) or ""
        self.assertIn("show_aero7_confirm_dialog", seg)
        self.assertIn("Aero7PackageActionDialog", seg)
        self.assertIn("build_uninstall_command", seg)
        self.assertIn("build_repair_command", seg)
        self.assertIn("reload_programs_clicked", seg)
        self.assertNotIn("prog.notice_uninstall", seg)
        self.assertNotIn("prog.notice_repair", seg)

        dlg_cls = next(n for n in tree.body if isinstance(n, ast.ClassDef) and n.name == "Aero7PackageActionDialog")
        dlg_seg = ast.get_source_segment(src, dlg_cls) or ""
        self.assertIn("subprocess.Popen", dlg_seg)
        self.assertIn("GLib.idle_add", dlg_seg)


# ---------------------------------------------------------------------------
# 2. sysdm.cpl Full Functional Parity
# ---------------------------------------------------------------------------

class TestMech2SysdmFullParity(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        _ensure_headless_imports()
        cls.sysdm = importlib.import_module("controlpanel.dialogs.sysdm_dialog")

    def test_remote_apply_commands_matrix(self) -> None:
        self.assertEqual(
            self.sysdm.build_remote_apply_commands(
                True, "nla", has_grdctl=True, has_systemctl=True, has_pkexec=True
            ),
            [
                ["grdctl", "rdp", "enable"],
                ["systemctl", "--user", "enable", "--now", "gnome-remote-desktop.service"],
            ],
        )
        self.assertEqual(
            self.sysdm.build_remote_apply_commands(
                False, "off", has_grdctl=True, has_systemctl=True, has_pkexec=True
            ),
            [
                ["grdctl", "rdp", "disable"],
                ["systemctl", "--user", "disable", "--now", "gnome-remote-desktop.service"],
            ],
        )
        # Assist enabled while RDP off keeps gnome-remote-desktop.service active
        self.assertEqual(
            self.sysdm.build_remote_apply_commands(
                True, "off", has_grdctl=True, has_systemctl=True, has_pkexec=True
            ),
            [
                ["grdctl", "rdp", "disable"],
                ["systemctl", "--user", "enable", "--now", "gnome-remote-desktop.service"],
            ],
        )
        # Fallback when grdctl is unavailable includes sshd management
        self.assertEqual(
            self.sysdm.build_remote_apply_commands(
                False, "any", has_grdctl=False, has_systemctl=True, has_pkexec=True
            ),
            [
                ["systemctl", "--user", "enable", "--now", "gnome-remote-desktop.service"],
                ["pkexec", "systemctl", "enable", "--now", "sshd"],
            ],
        )
        with self.assertRaises(ValueError):
            self.sysdm.build_remote_apply_commands(False, "invalid-mode")

    def test_env_d_parser_writer_roundtrip_atomic_lf_and_validation(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            conf_path = Path(td) / "environment.d" / "90-aero7.conf"
            self.assertEqual(self.sysdm.parse_env_d_file(conf_path), {})

            sample = {
                "FREETYPE_PROPERTIES": "truetype:interpreter-version=40",
                "MY_PATH": "/opt/tools/bin:/usr/local/bin",
                "GREETING": 'Hello "Aero7" World #1',
                "WIN_LIKE": r"C:\new\tab",
                "EMPTY_VAL": "",
            }
            self.sysdm.write_env_d_file(conf_path, sample)
            self.assertTrue(conf_path.is_file())
            raw_bytes = conf_path.read_bytes()
            self.assertNotIn(b"\r\n", raw_bytes)
            # No leftover atomic temp files
            self.assertEqual(len(list(conf_path.parent.iterdir())), 1)

            parsed = self.sysdm.parse_env_d_file(conf_path)
            self.assertEqual(parsed, sample)

            # Also verifies export prefix, comments, single-quoted lines
            extra_text = (
                "# comment line\n\n"
                "export EDITOR=nano\n"
                "SINGLE='hello world'\n"
                "1INVALID=skip\n"
            )
            self.assertEqual(
                self.sysdm.parse_env_d_text(extra_text),
                {"EDITOR": "nano", "SINGLE": "hello world"},
            )

            for bad_key in ("", "1ABC", "FOO BAR", "A-B", "A=B"):
                with self.assertRaises(ValueError):
                    self.sysdm.write_env_d_file(conf_path, {bad_key: "val"})

    def test_visual_effects_presets_and_gsettings_binding(self) -> None:
        # Verify all 6 required keys are registered in VISUAL_EFFECT_SPECS
        spec_pairs = {(schema, key) for _eid, schema, key, _lbl, _d in self.sysdm.VISUAL_EFFECT_SPECS}
        self.assertIn(("org.gnome.desktop.interface", "enable-animations"), spec_pairs)
        for k in (
            "enable-glass-transparency",
            "enable-window-animations",
            "enable-aero-peek",
            "enable-blur",
            "enable-window-shadows",
        ):
            self.assertIn(("org.gnome.shell.extensions.aero7-glass", k), spec_pairs)

        best_app = self.sysdm.compute_visual_effects_preset("appearance")
        self.assertTrue(all(best_app.values()))
        self.assertEqual(self.sysdm.detect_visual_effects_preset(best_app), "appearance")

        best_perf = self.sysdm.compute_visual_effects_preset("performance")
        self.assertFalse(any(best_perf.values()))
        self.assertEqual(self.sysdm.detect_visual_effects_preset(best_perf), "performance")

        custom = self.sysdm.compute_visual_effects_preset(
            "custom", {"enable-blur": False, "enable-aero-peek": True}
        )
        self.assertFalse(custom["enable-blur"])
        self.assertTrue(custom["enable-aero-peek"])
        self.assertEqual(self.sysdm.detect_visual_effects_preset(custom), "custom")

        with self.assertRaises(ValueError):
            self.sysdm.compute_visual_effects_preset("unknown")

        # Full 6-key GSettings read/write
        iface_gs = _FakeGSettings({"enable-animations": True})
        aero7_gs = _FakeGSettings(
            {
                "enable-glass-transparency": True,
                "enable-window-animations": True,
                "enable-aero-peek": True,
                "enable-blur": True,
                "enable-window-shadows": True,
            }
        )
        applied = self.sysdm.apply_visual_effects_state(best_perf, iface_gs=iface_gs, aero7_gs=aero7_gs)
        self.assertEqual(len(applied), 6)
        self.assertFalse(iface_gs.data["enable-animations"])
        self.assertFalse(aero7_gs.data["enable-blur"])
        self.assertFalse(aero7_gs.data["enable-window-shadows"])
        re_read = self.sysdm.read_visual_effects_state(iface_gs=iface_gs, aero7_gs=aero7_gs)
        self.assertEqual(re_read, best_perf)

        # Live schema fallback when enable-blur / enable-window-shadows are not yet in XML schema
        compat_aero7_gs = _FakeGSettings(
            {
                "enable-glass-transparency": True,
                "enable-window-animations": True,
                "enable-aero-peek": True,
                "enable-window-glass": True,
                "blur-radius": 10,
                "window-blur-radius": 6,
                "enable-hot-track-glow": True,
            }
        )
        self.sysdm.apply_visual_effects_state(best_perf, iface_gs=iface_gs, aero7_gs=compat_aero7_gs)
        self.assertFalse(compat_aero7_gs.data["enable-window-glass"])
        self.assertEqual(compat_aero7_gs.data["blur-radius"], 0)
        self.assertEqual(compat_aero7_gs.data["window-blur-radius"], 0)
        self.assertFalse(compat_aero7_gs.data["enable-hot-track-glow"])

    def test_sysdm_structural_guards_remote_async_hostname_env_and_vfx(self) -> None:
        src = (CP_DIR / "dialogs" / "sysdm_dialog.py").read_text(encoding="utf-8")
        tree = ast.parse(src)
        cls_map = {n.name: n for n in tree.body if isinstance(n, ast.ClassDef)}
        self.assertIn("Aero7EnvVarsDialog", cls_map)
        self.assertIn("Aero7VisualEffectsDialog", cls_map)
        self.assertIn("Aero7SystemPropertiesDialog", cls_map)

        sys_cls = cls_map["Aero7SystemPropertiesDialog"]
        methods = {m.name: m for m in sys_cls.body if isinstance(m, ast.FunctionDef)}
        self.assertIn("on_apply_changes", methods)

        rem_seg = ast.get_source_segment(src, methods["_build_remote_tab"]) or ""
        for attr in ("self.chk_remote_assist", "self.rad_rdp_off", "self.rad_rdp_any", "self.rad_rdp_nla"):
            self.assertIn(attr, rem_seg)

        ren_seg = ast.get_source_segment(src, methods["_prompt_rename_host"]) or ""
        self.assertIn("threading.Thread", ren_seg)
        self.assertIn("GLib.idle_add", ren_seg)

        vfx_seg = ast.get_source_segment(src, methods["_open_visual_effects"]) or ""
        self.assertIn("Aero7VisualEffectsDialog", vfx_seg)
        self.assertNotIn("window_color", vfx_seg)

        adv_seg = ast.get_source_segment(src, methods["_build_advanced_tab"]) or ""
        self.assertIn("_open_env_vars", adv_seg)


# ---------------------------------------------------------------------------
# 3. Power Options Sleep Timeout & Power Button Actions
# ---------------------------------------------------------------------------

class TestMech3PowerSleepAndButtons(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        _ensure_headless_imports()
        cls.sys_be = importlib.import_module("controlpanel.backend.system_backend")

    def test_sleep_timeout_and_power_button_mapping_helpers(self) -> None:
        self.assertEqual(
            [sec for _oid, sec, _k in self.sys_be.SLEEP_TIMEOUT_OPTIONS],
            [900, 1800, 3600, 7200, 10800, 0],
        )
        self.assertEqual(
            [aid for aid, _k in self.sys_be.POWER_BUTTON_ACTIONS],
            ["interactive", "suspend", "hibernate", "shutdown", "nothing"],
        )

        self.assertEqual(self.sys_be.map_sleep_timeout_to_gsettings(900), (900, "suspend"))
        self.assertEqual(self.sys_be.map_sleep_timeout_to_gsettings(7200), (7200, "suspend"))
        self.assertEqual(self.sys_be.map_sleep_timeout_to_gsettings(0), (0, "nothing"))
        self.assertEqual(self.sys_be.map_sleep_timeout_to_gsettings(-5), (0, "nothing"))

        self.assertEqual(self.sys_be.map_gsettings_to_sleep_option_id(1800, "suspend"), "1800")
        self.assertEqual(self.sys_be.map_gsettings_to_sleep_option_id(1800, "nothing"), "0")
        self.assertEqual(self.sys_be.map_gsettings_to_sleep_option_id(0, "suspend"), "0")
        self.assertEqual(self.sys_be.map_gsettings_to_sleep_option_id(1200, "suspend"), "900")

        self.assertEqual(self.sys_be.normalize_power_button_action("Shutdown"), "shutdown")
        self.assertEqual(self.sys_be.normalize_power_button_action("'hibernate'"), "hibernate")
        self.assertEqual(self.sys_be.normalize_power_button_action("bogus"), "interactive")

    def test_read_and_write_gsd_power_gsettings(self) -> None:
        gs = _FakeGSettings(
            {
                "sleep-inactive-ac-timeout": 3600,
                "sleep-inactive-ac-type": "suspend",
                "sleep-inactive-battery-timeout": 900,
                "sleep-inactive-battery-type": "suspend",
                "power-button-action": "suspend",
            }
        )
        snap = self.sys_be.read_power_sleep_and_button_settings(gs, allow_cli=False)
        self.assertTrue(snap["available"])
        self.assertEqual(snap["ac_option_id"], "3600")
        self.assertEqual(snap["battery_option_id"], "900")
        self.assertEqual(snap["power_button_action"], "suspend")

        self.assertTrue(self.sys_be.write_power_sleep_setting(gs, "ac", 0, allow_cli=False))
        self.assertEqual(gs.data["sleep-inactive-ac-timeout"], 0)
        self.assertEqual(gs.data["sleep-inactive-ac-type"], "nothing")

        self.assertTrue(self.sys_be.write_power_sleep_setting(gs, "battery", 1800, allow_cli=False))
        self.assertEqual(gs.data["sleep-inactive-battery-timeout"], 1800)
        self.assertEqual(gs.data["sleep-inactive-battery-type"], "suspend")

        self.assertTrue(self.sys_be.write_power_button_action(gs, "hibernate", allow_cli=False))
        self.assertEqual(gs.data["power-button-action"], "hibernate")

        with self.assertRaises(ValueError):
            self.sys_be.write_power_sleep_setting(gs, "ups", 900, allow_cli=False)

    def test_power_page_uses_win32_combobox_for_sleep_and_power_button(self) -> None:
        src = (CP_DIR / "pages" / "system_pages.py").read_text(encoding="utf-8")
        tree = ast.parse(src)
        fn = next(n for n in tree.body if isinstance(n, ast.FunctionDef) and n.name == "rebuild_power_page")
        seg = ast.get_source_segment(src, fn) or ""
        self.assertIn("Win32ComboBox", seg)
        self.assertIn("pwr.sleep_ac_label", seg)
        self.assertIn("pwr.sleep_bat_label", seg)
        self.assertIn("pwr.power_btn_label", seg)
        self.assertIn("write_power_sleep_setting", seg)
        self.assertIn("write_power_button_action", seg)


# ---------------------------------------------------------------------------
# 4. Network & Sharing Center Adapter Status & IPv4/DNS Dialog
# ---------------------------------------------------------------------------

class TestMech4NetworkAdapterDialog(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        _ensure_headless_imports()
        cls.net_dlg = importlib.import_module("controlpanel.dialogs.network_dialog")

    def test_build_nmcli_ipv4_args_dhcp_and_manual_and_validation(self) -> None:
        # Full automatic DHCP
        cmds_auto = self.net_dlg.build_nmcli_ipv4_args("Wired connection 1", mode="auto")
        self.assertEqual(len(cmds_auto), 2)
        self.assertEqual(
            cmds_auto[0],
            [
                "nmcli", "con", "mod", "Wired connection 1",
                "ipv4.method", "auto",
                "ipv4.addresses", "",
                "ipv4.gateway", "",
                "ipv4.ignore-auto-dns", "no",
                "ipv4.dns", "",
            ],
        )
        self.assertEqual(cmds_auto[1], ["nmcli", "con", "up", "Wired connection 1"])

        # DHCP with custom DNS
        cmds_dhcp_dns = self.net_dlg.build_nmcli_ipv4_args("eth0", mode="dhcp", dns="1.1.1.1, 8.8.8.8")
        self.assertIn("yes", cmds_dhcp_dns[0])
        self.assertIn("1.1.1.1 8.8.8.8", cmds_dhcp_dns[0])

        # Manual static with CIDR prefix
        cmds_static = self.net_dlg.build_nmcli_ipv4_args(
            "enp2s0",
            mode="manual",
            address="192.168.10.200",
            prefix=24,
            gateway="192.168.10.1",
            dns="114.114.114.114 223.5.5.5",
        )
        self.assertEqual(
            cmds_static[0],
            [
                "nmcli", "con", "mod", "enp2s0",
                "ipv4.method", "manual",
                "ipv4.addresses", "192.168.10.200/24",
                "ipv4.gateway", "192.168.10.1",
                "ipv4.ignore-auto-dns", "yes",
                "ipv4.dns", "114.114.114.114 223.5.5.5",
            ],
        )
        self.assertEqual(cmds_static[1], ["nmcli", "con", "up", "enp2s0"])

        # Manual static with dotted subnet mask
        cmds_mask = self.net_dlg.build_nmcli_ipv4_args(
            "enp2s0", mode="static", address="10.0.0.5", prefix="255.255.0.0"
        )
        self.assertIn("10.0.0.5/16", cmds_mask[0])

        # Reject invalid inputs
        with self.assertRaises(ValueError):
            self.net_dlg.build_nmcli_ipv4_args("", mode="auto")
        with self.assertRaises(ValueError):
            self.net_dlg.build_nmcli_ipv4_args("-bad", mode="auto")
        with self.assertRaises(ValueError):
            self.net_dlg.build_nmcli_ipv4_args("eth0", mode="manual", address="999.1.1.1", prefix=24)
        with self.assertRaises(ValueError):
            self.net_dlg.build_nmcli_ipv4_args("eth0", mode="manual", address="10.0.0.1", prefix=33)
        with self.assertRaises(ValueError):
            self.net_dlg.build_nmcli_ipv4_args("eth0", mode="manual", address="10.0.0.1", prefix=24, gateway="badgw")
        with self.assertRaises(ValueError):
            self.net_dlg.build_nmcli_ipv4_args("eth0", mode="auto", dns="not-an-ip")
        with self.assertRaises(ValueError):
            self.net_dlg.build_nmcli_ipv4_args("eth0", mode="pppoe")

    def test_nmcli_toggle_and_sysfs_counters_and_speed(self) -> None:
        self.assertEqual(
            self.net_dlg.build_nmcli_device_toggle_cmd("enp2s0", False),
            ["nmcli", "device", "disconnect", "enp2s0"],
        )
        self.assertEqual(
            self.net_dlg.build_nmcli_device_toggle_cmd("enp2s0", True),
            ["nmcli", "device", "connect", "enp2s0"],
        )
        with self.assertRaises(ValueError):
            self.net_dlg.build_nmcli_device_toggle_cmd(";rm -rf /", False)

        self.assertEqual(self.net_dlg.format_link_speed(1000), "1.0 Gbps")
        self.assertEqual(self.net_dlg.format_link_speed(2500), "2.5 Gbps")
        self.assertEqual(self.net_dlg.format_link_speed(100), "100 Mbps")
        self.assertEqual(self.net_dlg.format_link_speed(-1), "—")
        self.assertEqual(self.net_dlg.format_link_speed(None), "—")

        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            stat = root / "enp2s0" / "statistics"
            stat.mkdir(parents=True)
            (stat / "rx_bytes").write_text("12345678\n", encoding="utf-8")
            (stat / "tx_bytes").write_text("87654321\n", encoding="utf-8")
            (root / "enp2s0" / "speed").write_text("1000\n", encoding="utf-8")
            self.assertEqual(self.net_dlg.read_sysfs_net_counters("enp2s0", sys_net_root=root), (12345678, 87654321))
            self.assertEqual(self.net_dlg.read_sysfs_link_speed("enp2s0", sys_net_root=root), 1000)

    def test_network_page_and_adapter_status_dialog_wiring(self) -> None:
        sys_pages = (CP_DIR / "pages" / "system_pages.py").read_text(encoding="utf-8")
        self.assertIn("open_adapter_status_dialog", sys_pages)
        dlg_src = (CP_DIR / "dialogs" / "network_dialog.py").read_text(encoding="utf-8")
        self.assertIn("class Aero7AdapterStatusDialog(Aero7DialogWindow):", dlg_src)
        self.assertIn("GLib.timeout_add(1000, self._tick_counters)", dlg_src)
        self.assertIn("Aero7AdapterDetailsDialog", dlg_src)
        self.assertIn("Aero7Ipv4PropertiesDialog", dlg_src)


# ---------------------------------------------------------------------------
# 5. User Accounts Native Change Password Dialog
# ---------------------------------------------------------------------------

class TestMech5ChangePasswordDialog(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        _ensure_headless_imports()
        cls.acct_pages = importlib.import_module("controlpanel.pages.accounts_fonts_pages")

    def test_validate_password_change_rules(self) -> None:
        self.assertEqual(self.acct_pages.validate_password_change("", "abc123", "abc123"), (False, "empty_current"))
        self.assertEqual(self.acct_pages.validate_password_change("old", "", ""), (False, "empty_new"))
        self.assertEqual(
            self.acct_pages.validate_password_change("old", "ab", "ab", min_length=6),
            (False, "too_short"),
        )
        self.assertEqual(
            self.acct_pages.validate_password_change("old", "new123", "new456"),
            (False, "mismatch"),
        )
        self.assertEqual(
            self.acct_pages.validate_password_change("same123", "same123", "same123"),
            (False, "same_as_current"),
        )
        self.assertEqual(
            self.acct_pages.validate_password_change("old", "bad\npass", "bad\npass"),
            (False, "invalid_chars"),
        )
        self.assertEqual(
            self.acct_pages.validate_password_change("OldPass1!", "NewPass2!", "NewPass2!"),
            (True, "ok"),
        )

    def test_password_hint_and_output_sanitization_and_pty_guard(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            hp = Path(td) / "hint.txt"
            self.assertEqual(self.acct_pages.read_password_hint(hint_path=hp), "")
            self.acct_pages.save_password_hint("First pet name", hint_path=hp)
            self.assertEqual(self.acct_pages.read_password_hint(hint_path=hp), "First pet name")
            self.acct_pages.save_password_hint("", hint_path=hp)
            self.assertFalse(hp.exists())

        sanitized = self.acct_pages._sanitize_passwd_output(
            "Changing password for d.\r\nCurrent password: \r\nBAD PASSWORD: The password is shorter than 8 characters (Secret12)\r\n",
            ("OldSecret", "Secret12"),
        )
        self.assertNotIn("Secret12", sanitized)
        self.assertIn("BAD PASSWORD", sanitized)

        with mock.patch.object(self.acct_pages, "pty", None):
            ok, msg = self.acct_pages.change_password_via_pty("old", "new")
            self.assertFalse(ok)
            self.assertTrue(msg)

    def test_users_page_wires_native_change_password_dialog(self) -> None:
        src = (CP_DIR / "pages" / "accounts_fonts_pages.py").read_text(encoding="utf-8")
        tree = ast.parse(src)
        fn = next(n for n in tree.body if isinstance(n, ast.FunctionDef) and n.name == "rebuild_users_page")
        seg = ast.get_source_segment(src, fn) or ""
        self.assertIn("open_change_password_dialog", seg)
        self.assertNotIn('("usr.win7.change_password", lambda: win._dispatch_action(("gcc", "users")))', seg)
        self.assertIn("class Aero7ChangePasswordDialog(Aero7DialogWindow):", src)
        self.assertIn("pty.openpty()", src)


# ---------------------------------------------------------------------------
# 6. Default Programs Native Per-Extension MIME Associations Dialog
# ---------------------------------------------------------------------------

class TestMech6FileAssociationsDialog(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        _ensure_headless_imports()
        cls.hw_be = importlib.import_module("controlpanel.backend.hardware_backend")

    def test_parse_mime_globs2_text_weights_normalization_and_filtering(self) -> None:
        sample_globs2 = (
            "# Generated by update-mime-database\n"
            "50:audio/mpeg:*.mp3\n"
            "20:audio/x-legacy:*.MP3\n"
            "80:audio/mpeg:*.mp3:cs\n"
            "50:application/x-compressed-tar:*.tar.gz\n"
            "50:video/mp4:*.mp4\n"
            "50:text/x-makefile:Makefile\n"
            "50:text/plain:README*\n"
            "50:application/octet-stream:*.foo[0-9]\n"
            "badline_no_colons\n"
            "notanint:text/plain:*.txt\n"
        )
        parsed = self.hw_be.parse_mime_globs2_text(sample_globs2)
        by_ext = {e["ext"]: e for e in parsed}
        self.assertEqual(set(by_ext.keys()), {".mp3", ".mp4", ".tar.gz"})
        self.assertEqual(by_ext[".mp3"]["mime"], "audio/mpeg")
        self.assertEqual(by_ext[".tar.gz"]["mime"], "application/x-compressed-tar")
        self.assertEqual(by_ext[".mp4"]["mime"], "video/mp4")

        # Higher weight overrides lower weight regardless of order
        override_text = "40:text/x-old:*.log\n90:text/x-new:*.log\n50:text/x-mid:*.log\n"
        override_parsed = self.hw_be.parse_mime_globs2_text(override_text)
        self.assertEqual(override_parsed[0]["mime"], "text/x-new")

    def test_load_mime_extension_associations_file_and_fallback_and_filter(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            missing = Path(td) / "nonexistent_globs2"
            fb = self.hw_be.load_mime_extension_associations(missing)
            self.assertGreaterEqual(len(fb), 40)
            fb_exts = {e["ext"] for e in fb}
            for ext in (".txt", ".pdf", ".png", ".mp3", ".mp4", ".zip"):
                self.assertIn(ext, fb_exts)

            real_globs = Path(td) / "globs2"
            real_globs.write_text("50:image/webp:*.webp\n50:application/pdf:*.pdf\n", encoding="utf-8")
            loaded = self.hw_be.load_mime_extension_associations(real_globs)
            self.assertEqual([e["ext"] for e in loaded], [".pdf", ".webp"])

        enriched = [
            {"ext": ".mp4", "mime": "video/mp4", "description": "MP4 Video", "default_name": "PotPlayer Linux", "default_id": "org.potplayer.Linux.desktop"},
            {"ext": ".txt", "mime": "text/plain", "description": "Text Document", "default_name": "Aero7 Notepad", "default_id": "org.aero7.Notepad.desktop"},
        ]
        self.assertEqual(len(self.hw_be.filter_mime_associations(enriched, "mp4")), 1)
        self.assertEqual(len(self.hw_be.filter_mime_associations(enriched, ".txt")), 1)
        self.assertEqual(len(self.hw_be.filter_mime_associations(enriched, "potplayer")), 1)
        self.assertEqual(len(self.hw_be.filter_mime_associations(enriched, "text/plain")), 1)
        self.assertEqual(len(self.hw_be.filter_mime_associations(enriched, "")), 2)

    def test_default_programs_wires_file_associations_dialog_and_open_with(self) -> None:
        src = (CP_DIR / "pages" / "hardware_pages.py").read_text(encoding="utf-8")
        tree = ast.parse(src)
        cls_node = next(
            n for n in tree.body if isinstance(n, ast.ClassDef) and n.name == "Aero7FileAssociationsDialog"
        )
        cls_seg = ast.get_source_segment(src, cls_node) or ""
        self.assertIn("load_mime_extension_associations", cls_seg)
        self.assertIn("query_default_app_for_mime", cls_seg)
        self.assertIn("Aero7OpenWithDialog", cls_seg)
        self.assertIn("apply_gio_mime_default", cls_seg)

        fn = next(
            n for n in tree.body if isinstance(n, ast.FunctionDef) and n.name == "rebuild_default_programs_page"
        )
        fn_seg = ast.get_source_segment(src, fn) or ""
        self.assertIn("open_file_associations_dialog", fn_seg)


# ---------------------------------------------------------------------------
# 7. 5-Language i18n Parity, ADR-0001 L2/L4, Zero Gtk.FileDialog & LF Hygiene
# ---------------------------------------------------------------------------

class TestMech7I18nAndContractHygiene(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        _ensure_headless_imports()
        cls.cp_i18n = importlib.import_module("controlpanel.cp_i18n")
        cls.sysdm = importlib.import_module("controlpanel.dialogs.sysdm_dialog")

    def test_five_language_key_and_placeholder_parity(self) -> None:
        dicts = (
            ("CP_STRINGS", self.cp_i18n.CP_STRINGS),
            ("PERS_STRINGS", self.cp_i18n.PERS_STRINGS),
            ("HW_STRINGS", self.cp_i18n.HW_STRINGS),
            ("TASK_SEARCH_STRINGS", self.cp_i18n.TASK_SEARCH_STRINGS),
            ("SYSDM_STRINGS", self.sysdm.SYSDM_STRINGS),
        )
        for name, tbl in dicts:
            self.assertEqual(set(tbl.keys()), set(LANGS), f"{name} missing languages")
            en_keys = set(tbl["en"].keys())
            for lg in LANGS:
                self.assertEqual(set(tbl[lg].keys()), en_keys, f"{name}[{lg}] key mismatch")
                for k, en_val in tbl["en"].items():
                    lg_val = tbl[lg][k]
                    self.assertTrue(isinstance(lg_val, str) and lg_val.strip(), f"Empty {name}[{lg}][{k}]")
                    self.assertEqual(
                        set(PLACEHOLDER_RE.findall(lg_val)),
                        set(PLACEHOLDER_RE.findall(en_val)),
                        f"Placeholder mismatch for {name}[{lg}][{k}]",
                    )

    def test_zero_screensaver_zero_gtk_filedialog_and_pure_lf(self) -> None:
        targets = (
            CP_DIR / "cp_i18n.py",
            CP_DIR / "controlpanel_dialogs.css",
            CP_DIR / "backend" / "system_backend.py",
            CP_DIR / "backend" / "hardware_backend.py",
            CP_DIR / "dialogs" / "sysdm_dialog.py",
            CP_DIR / "dialogs" / "network_dialog.py",
            CP_DIR / "pages" / "system_pages.py",
            CP_DIR / "pages" / "accounts_fonts_pages.py",
            CP_DIR / "pages" / "hardware_pages.py",
            Path(__file__).resolve(),
        )
        for p in targets:
            raw = p.read_bytes()
            self.assertNotIn(b"\r\n", raw, f"{p.name} must use pure Unix LF")
            txt = raw.decode("utf-8")
            if p.suffix == ".py" and p.name != Path(__file__).name:
                self.assertNotIn("Gtk.FileDialog(", txt, f"Forbidden Gtk.FileDialog() in {p.name}")
                self.assertNotRegex(txt, r"screen.?saver", f"Forbidden screensaver reference in {p.name}")


if __name__ == "__main__":
    unittest.main()
