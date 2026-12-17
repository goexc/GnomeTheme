#!/usr/bin/env python3
"""
Phase 0 (ADR-0005) Contract Tests:
  - Triple Git zero-leak guards (.gitignore, git_safety_guard.py, git ls-files)
  - Pure-Python `msstyles_compiler.py` CSS 9-slice & asymmetric UxTheme transition generator
  - `byoa_local_override.py` idempotent msstyles overlay & reflection bug fix
  - `install.sh` / `uninstall.sh` symmetry for `gtk-4.0/assets/`, `msstyles/`, `gtk-overlay-scrolling=0`
"""

from __future__ import annotations

import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]
TOOLS_DIR = REPO_ROOT / "src" / "tools"
if str(TOOLS_DIR) not in sys.path:
    sys.path.insert(0, str(TOOLS_DIR))

import byoa_local_override  # noqa: E402
import msstyles_compiler  # noqa: E402
from win_asset_converter import encode_rgba_png  # noqa: E402


class TestPhase0Adr0005GuardsAndMsStyles(unittest.TestCase):
    def test_gitignore_and_hook_block_win7_original_assets(self) -> None:
        gi = (REPO_ROOT / ".gitignore").read_text(encoding="utf-8")
        lines = {ln.strip() for ln in gi.splitlines() if ln.strip() and not ln.strip().startswith("#")}
        for pat in ("*.msstyles", "*.dll", "*.exe", "*.ttf", "*.wav", "*.gadget", "src/**/*.png", "aero7-dwm/**/*.png", "win7-assets/"):
            self.assertIn(pat, lines, f".gitignore missing ADR-0005 L18 rule: {pat}")

        hook = REPO_ROOT / ".agents" / "hooks" / "git_safety_guard.py"
        for cmd in (
            "git add foo.msstyles",
            "git add src/assets/stolen.png",
            "git add aero7-dwm/crates/aero7-dwm/dwm_atlas.png",
            "git add os/win7.iso",
            "git add win7-assets/x.dll",
            "git add test.ttf",
            "git add click.wav",
        ):
            payload = json.dumps({"toolCall": {"args": {"CommandLine": cmd}}})
            proc = subprocess.run([sys.executable, str(hook)], input=payload, text=True, capture_output=True, check=False)
            self.assertEqual(proc.returncode, 0)
            self.assertEqual(json.loads(proc.stdout).get("decision"), "deny", f"Hook failed to deny: {cmd}")

    def test_msstyles_compiler_strip_slicing_and_css_generators(self) -> None:
        # 4x12 vertical strip (3 frames of 4x4)
        rows = [b"\x10\x20\x30\xff" * 4] * 4 + [b"\x40\x50\x60\xff" * 4] * 4 + [b"\x70\x80\x90\xff" * 4] * 4
        strip_png = encode_rgba_png(4, 12, rows)
        frames = msstyles_compiler.slice_vertical_strip(strip_png, 3)
        self.assertEqual(len(frames), 3)
        for fw, fh, fpng in frames:
            self.assertEqual((fw, fh), (4, 4))
            self.assertTrue(fpng.startswith(b"\x89PNG\r\n\x1a\n"))

        sprites = {
            "btn-normal.png": {},
            "btn-hover.png": {},
            "btn-pressed.png": {},
            "check-unchecked-normal.png": {},
            "check-checked-normal.png": {},
            "radio-unchecked-normal.png": {},
            "radio-checked-normal.png": {},
            "trackbar-thumb-bottom-normal.png": {},
            "progress-trough.png": {},
            "progress-fill-normal.png": {},
            "scrollbar-thumb-vert-normal.png": {},
            "scrollbar-gripper-vert-normal.png": {},
            "tab-normal.png": {},
            "tab-selected.png": {},
            "tooltip-bg.png": {},
        }
        transitions = {
            "Button:p1": {"normal_to_hot_ms": 225, "hot_to_normal_ms": 1000, "normal_to_pressed_ms": 150},
            "Edit:p7": {"normal_to_hot_ms": 225, "hot_to_normal_ms": 635},
        }
        gtk4_css = msstyles_compiler._generate_gtk4_uxtheme_css(sprites, transitions)
        self.assertIn("transition: all 1000ms ease-out", gtk4_css)
        self.assertIn("transition: all 225ms ease-out", gtk4_css)
        self.assertIn("transition: all 150ms ease-out", gtk4_css)
        self.assertIn("border-color 635ms ease-out", gtk4_css)
        self.assertIn('border-image: url("assets/msstyles/btn-normal.png") 3 3 3 3 fill / 3px 3px 3px 3px stretch;', gtk4_css)

        shell_css = msstyles_compiler._generate_shell_uxtheme_css({
            "peek-card-hover.png": {},
            "show-desktop-normal.png": {},
            "show-desktop-hover.png": {},
            "start-power-main-normal.png": {},
            "start-power-arrow-normal.png": {},
            "alttab-focus.png": {},
            "alttab-hover.png": {},
        })
        self.assertIn('border-image: url("assets/msstyles/peek-card-hover.png") 6 6 6 6;', shell_css)
        # St-17 strictly rejects CSS3 border-image keywords like 'fill' or 'stretch'
        self.assertNotIn(" fill", shell_css)
        self.assertNotIn("stretch", shell_css)

    def test_byoa_msstyles_append_is_idempotent(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            base = root / "gtk.css"
            ov = root / "gtk4-uxtheme.css"
            base.write_text("window { color: #000; }\n", encoding="utf-8")
            ov.write_text("button { border: 3px solid transparent; }\n", encoding="utf-8")
            marker = "/* aero7-msstyles-gtk4-overlay */"
            self.assertTrue(byoa_local_override._append_css_once(base, ov, marker))
            self.assertFalse(byoa_local_override._append_css_once(base, ov, marker))
            self.assertEqual(base.read_text(encoding="utf-8").count(marker), 1)

    def test_install_uninstall_msstyles_and_gtk4_assets_symmetry(self) -> None:
        inst = (REPO_ROOT / "src" / "scripts" / "install.sh").read_text(encoding="utf-8")
        uninst = (REPO_ROOT / "src" / "scripts" / "uninstall.sh").read_text(encoding="utf-8")
        self.assertIn("gtk-overlay-scrolling=0", inst)
        self.assertIn(".config/gtk-4.0/assets/${_gtk_sub}", inst)
        self.assertIn(".local/share/aero7-glass/msstyles", inst)
        self.assertIn(".config/gtk-4.0/assets/msstyles", uninst)
        self.assertIn("/usr/share/aero7-glass/msstyles", uninst)
        spec = (REPO_ROOT / "packaging" / "aero7-glass-suite.spec").read_text(encoding="utf-8")
        self.assertIn("logon-extension logon atlas fontconfig", spec)

    def test_local_aero_msstyles_parses_71_dwm_rects_when_present(self) -> None:
        ms = msstyles_compiler.resolve_msstyles_path(REPO_ROOT / "extracted" / "win7-ultimate")
        if ms is None:
            self.skipTest("Local gitignored aero.msstyles not present (CI environment)")
        parser = msstyles_compiler.MsStylesParser(ms)
        self.assertGreaterEqual(len(parser.classes), 200)
        rects = [p for p in parser.dwm_parts.values() if "rect" in p]
        self.assertEqual(len(rects), 71)
        self.assertEqual(parser.dwm_parts[40]["rect"], [555, 0, 1357, 604])
        self.assertEqual(parser.transitions["Button:p1"]["normal_to_hot_ms"], 225)
        self.assertEqual(parser.transitions["Button:p1"]["hot_to_normal_ms"], 1000)


if __name__ == "__main__":
    unittest.main()
