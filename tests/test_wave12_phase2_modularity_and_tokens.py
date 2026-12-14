#!/usr/bin/env python3
"""
Wave 12 Phase 2 — Architecture Modularization, Single-Source Token Compilation,
Shared Chrome Unification & 100% OSS Fallback Icon Regression Suite.

Pure Python stdlib `unittest` (headless; zero GTK display server or third-party pip deps).
"""

from __future__ import annotations

import ast
import importlib.util
import json
import re
import sys
import tempfile
import types
import unittest
import xml.etree.ElementTree as ET
from pathlib import Path
from typing import Any

REPO_ROOT = Path(__file__).resolve().parents[1]
SRC_DIR = REPO_ROOT / "src"


def _load_py(name: str, path: Path, extra_paths: list[Path] | None = None) -> Any:
    saved_path = list(sys.path)
    try:
        for p in reversed(extra_paths or []):
            sp = str(p)
            if sp not in sys.path:
                sys.path.insert(0, sp)
        spec = importlib.util.spec_from_file_location(name, path)
        assert spec and spec.loader
        mod = importlib.util.module_from_spec(spec)
        sys.modules[name] = mod
        spec.loader.exec_module(mod)
        return mod
    finally:
        sys.path[:] = saved_path
        sys.modules.pop(name, None)


class TestPhase2TokensAndBuildPipeline(unittest.TestCase):
    def test_single_source_gtk_tokens_css_and_include_compiler(self) -> None:
        build_mod = _load_py(
            "_w12p2_build",
            SRC_DIR / "scripts" / "build.py",
            extra_paths=[SRC_DIR / "assets", SRC_DIR / "tools"],
        )
        tokens = json.loads((REPO_ROOT / "tokens" / "aero7-tokens.json").read_text(encoding="utf-8"))
        compiled = build_mod.compile_gtk_tokens_css(tokens)
        repo_tokens_css = (SRC_DIR / "apps" / "common" / "aero7_tokens.css").read_text(encoding="utf-8")
        self.assertEqual(compiled, repo_tokens_css, "src/apps/common/aero7_tokens.css is out of sync with build.py compiler")

        define_lines = [ln for ln in compiled.splitlines() if ln.startswith("@define-color ")]
        self.assertGreaterEqual(len(define_lines), 350)
        for ln in define_lines:
            self.assertRegex(
                ln,
                r"^@define-color aero7_[a-zA-Z0-9_]+\s+(#[0-9a-fA-F]{3,8}|rgba?\([^)]+\)|transparent);$",
                f"Invalid GTK4 @define-color declaration: {ln}",
            )

        # Shared {{INCLUDE:...}} partial expansion for both Shell & GDM
        for tmpl_rel in (
            "src/themes/gnome-shell/gnome-shell.css.tmpl",
            "src/gdm/gdm-overlay.css.tmpl",
        ):
            tmpl_p = REPO_ROOT / tmpl_rel
            raw = tmpl_p.read_text(encoding="utf-8")
            self.assertIn("{{INCLUDE:", raw, f"{tmpl_rel} should include shared _logon-shared.css.tmpl")
            rendered = build_mod.render_template(raw, tokens, str(tmpl_p))
            self.assertNotIn("{{", rendered)
            self.assertNotIn("}}", rendered)
            stripped = re.sub(r"/\*.*?\*/", "", rendered, flags=re.DOTALL)
            self.assertEqual(stripped.count("{"), stripped.count("}"), f"Unbalanced braces after include in {tmpl_rel}")

        # Fail fast on missing include
        with self.assertRaises(FileNotFoundError):
            build_mod.render_template("{{INCLUDE:does_not_exist_12345.css.tmpl}}", tokens, "synthetic.tmpl")

    def test_build_syncs_all_modular_logon_js_and_skips_3x_common_copy(self) -> None:
        build_mod = _load_py(
            "_w12p2_build_iso",
            SRC_DIR / "scripts" / "build.py",
            extra_paths=[SRC_DIR / "assets", SRC_DIR / "tools"],
        )
        with tempfile.TemporaryDirectory(prefix="w12p2_build_") as td:
            out = Path(td)
            build_mod.build(use_local_cursors=False, out_dir=out, rasterize_wallpapers=False, use_byoa=False)

            expected_logon_js = sorted(
                p.name for p in (SRC_DIR / "logon").glob("*.js") if p.name not in ("extension.js", "prefs.js")
            )
            self.assertGreaterEqual(len(expected_logon_js), 6)
            for fname in expected_logon_js:
                gdm_f = out / "logon-extension" / "aero7-logon@aero7-theme" / fname
                ext_f = out / "extension" / "aero7-glass@aero7-theme" / "modules" / fname
                self.assertTrue(gdm_f.is_file(), f"Missing {fname} in dist/logon-extension/")
                self.assertTrue(ext_f.is_file(), f"Missing {fname} in dist/extension/modules/")
                self.assertEqual(gdm_f.read_bytes(), ext_f.read_bytes(), f"{fname} drifted between GDM & desktop ext")

            # Single canonical dist/apps/common/ (no 3x copy into explorer/ or taskmgr/)
            for fname in ("aero7_window.py", "aero7_nav_bar.py", "aero7_pixbuf.py", "aero7_tokens.css", "aero7_chrome.css"):
                self.assertTrue((out / "apps" / "common" / fname).is_file())
            self.assertFalse((out / "explorer" / "aero7_window.py").exists())
            self.assertFalse((out / "taskmgr" / "aero7_window.py").exists())


class TestPhase2ModularArchitectureAndChrome(unittest.TestCase):
    def test_three_tier_css_cascade_and_unified_aero7_app_window_inheritance(self) -> None:
        win_src = (SRC_DIR / "apps" / "common" / "aero7_window.py").read_text(encoding="utf-8")
        self.assertIn("CHROME_CSS_PRIORITY = Gtk.STYLE_PROVIDER_PRIORITY_USER + 10", win_src)
        self.assertIn("APP_CSS_PRIORITY = Gtk.STYLE_PROVIDER_PRIORITY_USER + 12", win_src)
        self.assertIn("DYNAMIC_GLASS_CSS_PRIORITY = Gtk.STYLE_PROVIDER_PRIORITY_USER + 15", win_src)

        # All 3 flagship windows inherit Aero7AppWindow directly
        for path, cls_name in (
            (SRC_DIR / "apps" / "controlpanel" / "aero7_control_panel.py", "Aero7ControlPanelWindow"),
            (SRC_DIR / "explorer" / "aero7_explorer.py", "Aero7ExplorerWindow"),
            (SRC_DIR / "taskmgr" / "aero7_taskmgr.py", "Aero7TaskManagerWindow"),
        ):
            tree = ast.parse(path.read_text(encoding="utf-8"))
            cls = next((n for n in tree.body if isinstance(n, ast.ClassDef) and n.name == cls_name), None)
            self.assertIsNotNone(cls, f"Missing {cls_name} in {path.name}")
            assert cls is not None
            bases = [b.id for b in cls.bases if isinstance(b, ast.Name)]
            self.assertIn("Aero7AppWindow", bases, f"{cls_name} must inherit Aero7AppWindow")

        # Control Panel has zero inline CssProvider / legacy priority sprawl
        cp_root = SRC_DIR / "apps" / "controlpanel"
        for py in sorted(cp_root.rglob("*.py")):
            if "__pycache__" in py.parts:
                continue
            txt = py.read_text(encoding="utf-8")
            self.assertNotIn("STYLE_PROVIDER_PRIORITY_USER", txt, f"Inline CSS priority left in {py.relative_to(REPO_ROOT)}")
        self.assertTrue((cp_root / "controlpanel_dialogs.css").is_file())

    def test_shared_aero7_pixbuf_direct_download_path(self) -> None:
        class _FakeGBytes:
            def __init__(self, data: bytes) -> None:
                self._data = data

            def get_data(self) -> bytes:
                return self._data

        class _FakeDownloader:
            def __init__(self, _tex: Any) -> None:
                self.fmt = None

            @classmethod
            def new(cls, tex: Any) -> "_FakeDownloader":
                return cls(tex)

            def set_format(self, fmt: Any) -> None:
                self.fmt = fmt

            def download_bytes(self) -> tuple[_FakeGBytes, int]:
                return _FakeGBytes(bytes([0x11, 0x22, 0x33, 0xFF] * 4)), 8

        class _FakeTexture:
            @classmethod
            def new_for_pixbuf(cls, pb: Any) -> "_FakeTexture":
                t = cls()
                t._w, t._h = pb.get_width(), pb.get_height()
                return t

            def get_width(self) -> int:
                return self._w

            def get_height(self) -> int:
                return self._h

        class _FakeSurface:
            def __init__(self, _fmt: int, w: int, h: int) -> None:
                self.w, self.h = w, h
                self._buf = bytearray(w * h * 4)
                self.dirty = False

            def flush(self) -> None:
                pass

            def get_data(self) -> bytearray:
                return self._buf

            def get_stride(self) -> int:
                return self.w * 4

            def mark_dirty(self) -> None:
                self.dirty = True

        gi_mod = types.ModuleType("gi")
        gi_mod.require_version = lambda *_a, **_kw: None  # type: ignore[attr-defined]
        gi_repo = types.ModuleType("gi.repository")
        gi_repo.Gdk = types.SimpleNamespace(  # type: ignore[attr-defined]
            Texture=_FakeTexture,
            TextureDownloader=_FakeDownloader,
            MemoryFormat=types.SimpleNamespace(B8G8R8A8_PREMULTIPLIED=1, A8R8G8B8_PREMULTIPLIED=2),
        )
        gi_repo.GdkPixbuf = types.SimpleNamespace(Pixbuf=object)  # type: ignore[attr-defined]
        cairo_mod = types.ModuleType("cairo")
        cairo_mod.FORMAT_ARGB32 = 0  # type: ignore[attr-defined]
        cairo_mod.ImageSurface = _FakeSurface  # type: ignore[attr-defined]

        saved = {k: sys.modules.get(k) for k in ("gi", "gi.repository", "cairo")}
        try:
            sys.modules["gi"] = gi_mod
            sys.modules["gi.repository"] = gi_repo
            sys.modules["cairo"] = cairo_mod
            pb_mod = _load_py("_w12p2_pixbuf", SRC_DIR / "apps" / "common" / "aero7_pixbuf.py")

            class _FakePixbuf:
                def get_width(self) -> int:
                    return 2

                def get_height(self) -> int:
                    return 2

                def save_to_bufferv(self, *_a: Any) -> Any:
                    raise AssertionError("PNG fallback must not run when Gdk.TextureDownloader succeeds")

            surf = pb_mod.pixbuf_to_cairo_surface(_FakePixbuf())
            self.assertIsNotNone(surf)
            self.assertTrue(surf.dirty)
            self.assertEqual(bytes(surf._buf[:4]), bytes([0x11, 0x22, 0x33, 0xFF]))
        finally:
            for k, prev in saved.items():
                if prev is None:
                    sys.modules.pop(k, None)
                else:
                    sys.modules[k] = prev

        # Accessories import shared aero7_pixbuf instead of duplicating PNG round-trip encoders
        for rel in (
            "src/apps/photoviewer/aero7_photoviewer.py",
            "src/apps/snipping/aero7_snipping.py",
            "src/apps/gadgets/gadget_widgets.py",
        ):
            txt = (REPO_ROOT / rel).read_text(encoding="utf-8")
            self.assertIn("aero7_pixbuf", txt, f"{rel} should reuse common/aero7_pixbuf.py")

    def test_logon_and_shell_shared_modular_architecture(self) -> None:
        logon_dir = SRC_DIR / "logon"
        for fname in (
            "logonConstants.js",
            "logonSprites.js",
            "logonChrome.js",
            "logonUserWall.js",
            "logonAuthPrompt.js",
            "logonCore.js",
        ):
            self.assertTrue((logon_dir / fname).is_file(), f"Missing modular logon file {fname}")
        self.assertLess(len((logon_dir / "logonCore.js").read_text(encoding="utf-8").splitlines()), 1100)

        shared_dir = SRC_DIR / "extension" / "modules" / "shared"
        for fname in (
            "processUtils.js",
            "glassFlyoutBase.js",
            "traySniWatcher.js",
            "trayPowerIme.js",
            "taskbarClockFlyout.js",
            "taskbarJumpList.js",
        ):
            self.assertTrue((shared_dir / fname).is_file(), f"Missing Shell shared module {fname}")

        # Zero duplicate local runAsyncCommand definitions across the 3 flyouts
        for fname in ("volumeFlyout.js", "networkFlyout.js", "trayExtrasFlyout.js"):
            txt = (SRC_DIR / "extension" / "modules" / fname).read_text(encoding="utf-8")
            self.assertNotIn("function runAsyncCommand(", txt, f"{fname} should import runAsyncCommand from shared/processUtils.js")
            self.assertIn("./shared/processUtils.js", txt)

        # pinned-sni-ids wired in taskbar.js; obsolete sliders removed from actionCenterFlyout.js
        tb_txt = (SRC_DIR / "extension" / "modules" / "taskbar.js").read_text(encoding="utf-8")
        self.assertIn("pinned-sni-ids", tb_txt)
        ac_txt = (SRC_DIR / "extension" / "modules" / "actionCenterFlyout.js").read_text(encoding="utf-8")
        self.assertNotIn("glass-opacity", ac_txt)
        self.assertIn("window-color", ac_txt)

    def test_asset_generators_95_oss_icons_and_byoa_skip_flags(self) -> None:
        gen_entry = SRC_DIR / "assets" / "generate_assets.py"
        self.assertLess(len(gen_entry.read_text(encoding="utf-8").splitlines()), 300)
        for sub in ("__init__.py", "svg_icons.py", "wallpapers_avatars.py", "cursors_sounds.py", "logon_sprites.py"):
            self.assertTrue((SRC_DIR / "assets" / "generators" / sub).is_file())

        gen_mod = _load_py("_w12p2_gen_assets", gen_entry, extra_paths=[SRC_DIR / "assets"])
        conv_mod = _load_py("_w12p2_conv", SRC_DIR / "tools" / "win_asset_converter.py")

        with tempfile.TemporaryDirectory(prefix="w12p2_assets_") as td:
            dist = Path(td)
            gen_mod.generate_all_assets(
                dist,
                SRC_DIR / "assets" / "icon-manifest.json",
                rasterize_wallpapers=False,
                skip_sounds=True,
                skip_cursors=True,
            )
            # Sounds and cursors skipped for fast BYOA override build
            self.assertFalse((dist / "cursors" / "Aero7-Cursors" / "cursors" / "left_ptr").exists())
            self.assertFalse((dist / "sounds" / "Aero7-Sounds" / "stereo" / "system-ready.wav").exists())

            # Every single WINDOWS_ICON_MAP icon + aero7-cp-defaults has a valid OSS SVG fallback
            scalable = dist / "icons" / "Aero7-Glass" / "scalable"
            all_svgs = {p.stem: p for p in scalable.rglob("*.svg")}
            required_names = {name for _cat, name, _cands in conv_mod.WINDOWS_ICON_MAP} | {"aero7-cp-defaults"}
            missing = sorted(required_names - set(all_svgs))
            self.assertEqual(missing, [], f"Missing OSS fallback SVG icons: {missing}")

            # Spot-check XML parse validity across all generated SVGs
            for name in required_names:
                ET.fromstring(all_svgs[name].read_text(encoding="utf-8"))

    def test_explorer_dnd_new_window_and_taskmgr_compact_diff(self) -> None:
        views_txt = (SRC_DIR / "explorer" / "explorer_views.py").read_text(encoding="utf-8")
        self.assertIn("Gtk.DragSource", views_txt)
        self.assertIn("Gtk.DropTarget", views_txt)
        fopt_txt = (SRC_DIR / "explorer" / "folder_options_dialog.py").read_text(encoding="utf-8")
        self.assertIn("open_in_new_window", fopt_txt)
        exp_txt = (SRC_DIR / "explorer" / "aero7_explorer.py").read_text(encoding="utf-8")
        self.assertIn("open_in_new_window", exp_txt)
        self.assertNotIn("class _FallbackWin32MenuPopover", exp_txt)

        tm_txt = (SRC_DIR / "taskmgr" / "aero7_taskmgr.py").read_text(encoding="utf-8")
        self.assertIn("_compact_rows_by_key", tm_txt)


if __name__ == "__main__":
    unittest.main()
