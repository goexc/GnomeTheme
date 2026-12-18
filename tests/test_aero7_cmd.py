#!/usr/bin/env python3
"""Unit tests for Aero7 Command Prompt (`aero7-cmd` / `org.aero7.CommandPrompt`) core and wiring."""

from __future__ import annotations

import importlib.util
import sys
import tempfile
import unittest
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent
CMD_CORE_PATH = REPO_ROOT / "src/apps/cmd/cmd_core.py"
CMD_CSS_PATH = REPO_ROOT / "src/apps/cmd/cmd.css"
CMD_DESKTOP_PATH = REPO_ROOT / "src/apps/cmd/org.aero7.CommandPrompt.desktop.tmpl"


def _load_cmd_core():
    spec = importlib.util.spec_from_file_location("aero7_cmd_core_test_mod", CMD_CORE_PATH)
    assert spec is not None and spec.loader is not None
    mod = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = mod
    spec.loader.exec_module(mod)
    return mod


cmd_core = _load_cmd_core()


class TestAero7CmdCore(unittest.TestCase):
    def test_win7_palette_and_i18n_parity(self) -> None:
        self.assertEqual(len(cmd_core.WIN7_CMD_SWATCHES), 16)
        self.assertEqual(len(cmd_core.WIN7_VTE_ANSI_PALETTE), 16)
        self.assertEqual(cmd_core.WIN7_CMD_SWATCHES[0][0], "#000000")
        self.assertEqual(cmd_core.WIN7_CMD_SWATCHES[7][0], "#C0C0C0")

        langs = {"en", "zh-CN", "zh-TW", "ja", "ko"}
        self.assertEqual(set(cmd_core.STRINGS.keys()), langs)
        en_keys = set(cmd_core.STRINGS["en"].keys())
        for lang in langs:
            self.assertEqual(set(cmd_core.STRINGS[lang].keys()), en_keys, f"i18n key mismatch for {lang}")

    def test_os_release_and_win7_banner_five_languages(self) -> None:
        sample = 'NAME="AlmaLinux"\nVERSION="10.3 (Purple Lion)"\nVERSION_ID="10.3"\n'
        os_name, ver = cmd_core.parse_os_release(sample)
        self.assertEqual(os_name, "AlmaLinux OS")
        self.assertEqual(ver, "10.3")

        self.assertEqual(cmd_core.build_win7_cmd_banner("zh-CN", sample), "AlmaLinux OS [版本 10.3]")
        self.assertEqual(cmd_core.build_win7_cmd_banner("en", sample), "AlmaLinux OS [Version 10.3]")
        self.assertEqual(cmd_core.build_win7_cmd_banner("zh-TW", sample), "AlmaLinux OS [版本 10.3]")
        self.assertEqual(cmd_core.build_win7_cmd_banner("ja", sample), "AlmaLinux OS [バージョン 10.3]")
        self.assertEqual(cmd_core.build_win7_cmd_banner("ko", sample), "AlmaLinux OS [버전 10.3]")

    def test_prefs_normalization_and_atomic_persistence(self) -> None:
        raw = cmd_core.CmdPrefs(
            font_family="  ",
            font_size=99,
            cursor_shape="invalid",
            scrollback_lines=50,
            cols=10,
            rows=500,
            fg_index=0,
            bg_index=0,
        ).normalized()
        self.assertEqual(raw.font_family, "Consolas")
        self.assertEqual(raw.font_size, 32)
        self.assertEqual(raw.cursor_shape, "underline")
        self.assertEqual(raw.scrollback_lines, 200)
        self.assertEqual(raw.cols, 40)
        self.assertEqual(raw.rows, 80)
        self.assertNotEqual(raw.fg_index, raw.bg_index)
        self.assertEqual(raw.fg_hex, "#C0C0C0")
        self.assertEqual(raw.bg_hex, "#000000")

        with tempfile.TemporaryDirectory() as td:
            p = Path(td) / "prefs.json"
            saved = cmd_core.CmdPrefs(font_family="NSimSun", font_size=14, font_bold=True, fg_index=10, bg_index=1)
            self.assertTrue(cmd_core.save_cmd_prefs(saved, p))
            loaded = cmd_core.load_cmd_prefs(p)
            self.assertEqual(loaded.font_family, "NSimSun")
            self.assertEqual(loaded.font_size, 14)
            self.assertTrue(loaded.font_bold)
            self.assertEqual(loaded.fg_index, 10)
            self.assertEqual(loaded.bg_index, 1)
            self.assertEqual(loaded.pango_font_string(), "NSimSun Bold 14")

    def test_cli_parsing_and_shell_resolution(self) -> None:
        o1 = cmd_core.parse_cmd_cli_args(["--cwd", "/tmp", "--title", "My Cmd"])
        self.assertEqual(o1.cwd, "/tmp")
        self.assertEqual(o1.title, "My Cmd")
        self.assertFalse(o1.no_banner)
        self.assertIsNone(o1.command_argv)

        o2 = cmd_core.parse_cmd_cli_args(["--working-directory=/var/log", "--no-banner"])
        self.assertEqual(o2.cwd, "/var/log")
        self.assertTrue(o2.no_banner)

        o3 = cmd_core.parse_cmd_cli_args(["-c", "echo hi"])
        self.assertTrue(o3.no_banner)
        self.assertIsNotNone(o3.command_argv)
        self.assertEqual(o3.command_argv[-2:], ["-c", "echo hi"])

        o4 = cmd_core.parse_cmd_cli_args(["-e", "htop", "-d", "5"])
        self.assertTrue(o4.no_banner)
        self.assertEqual(o4.command_argv, ["htop", "-d", "5"])

    def test_quote_dropped_paths_and_session_detection(self) -> None:
        quoted = cmd_core.quote_dropped_paths(["/home/d/My File.txt", "/tmp/a'b"])
        self.assertIn("'/home/d/My File.txt'", quoted)
        self.assertTrue(quoted.endswith(" "))

        self.assertTrue(cmd_core.detect_is_aero7_dwm_session({"AERO7_DWM_PORTAL_SOCK": "/run/user/1000/p.sock"}))
        self.assertTrue(cmd_core.detect_is_aero7_dwm_session({"XDG_CURRENT_DESKTOP": "Aero7-DWM"}))
        self.assertFalse(cmd_core.detect_is_aero7_dwm_session({"XDG_CURRENT_DESKTOP": "GNOME"}))

    def test_window_size_bounds_and_wiring_files(self) -> None:
        w, h = cmd_core.compute_cmd_window_size(cmd_core.CmdPrefs())
        self.assertTrue(520 <= w <= 1920)
        self.assertTrue(320 <= h <= 1200)

        self.assertTrue(CMD_CSS_PATH.is_file())
        self.assertNotIn(b"\r\n", CMD_CSS_PATH.read_bytes(), "cmd.css must use LF line endings")
        self.assertTrue(CMD_DESKTOP_PATH.is_file())
        self.assertNotIn(b"\r\n", CMD_DESKTOP_PATH.read_bytes(), "desktop template must use LF line endings")

        install_sh = (REPO_ROOT / "src/scripts/install.sh").read_text(encoding="utf-8")
        self.assertIn('install_aero_app "cmd"', install_sh)
        self.assertIn("org.aero7.CommandPrompt", install_sh)

        win_glass = (REPO_ROOT / "src/extension/modules/windowGlass.js").read_text(encoding="utf-8")
        self.assertIn("CommandPrompt", win_glass)
        self.assertIn("|cmd)", win_glass)

        run_py = (REPO_ROOT / "src/apps/run/aero7_run.py").read_text(encoding="utf-8")
        self.assertIn("~/.local/bin/aero7-cmd", run_py)


if __name__ == "__main__":
    unittest.main()
