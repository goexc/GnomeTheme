"""Tests for 5-language i18n, PotPlayer shortcut catalog, and CLI argument parser."""

from __future__ import annotations

import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from potplayer.app import build_arg_parser
from potplayer.core.i18n import STRINGS, Translator
from potplayer.core.shortcuts import SHORTCUT_CATALOG, shortcut_map_by_id


class I18nAndShortcutsTests(unittest.TestCase):
    def test_all_languages_translate_with_graceful_fallback(self) -> None:
        for lang in ("en", "zh-CN", "zh-TW", "ja", "ko"):
            tr = Translator(lang)
            self.assertEqual(tr.lang, lang)
            self.assertTrue(tr.t("menu.play_pause"))
            self.assertIn("85", tr.t("osd.volume", val=85))
            # zh-TW falls back to zh-CN before en
            if lang == "zh-TW":
                self.assertIn("85%", tr.t("osd.volume", val=85))

    def test_zh_cn_covers_every_en_key(self) -> None:
        missing = set(STRINGS["en"].keys()) - set(STRINGS["zh-CN"].keys())
        self.assertEqual(missing, set(), f"Missing zh-CN keys: {missing}")

    def test_shortcut_catalog_uniqueness(self) -> None:
        action_ids = [s.action_id for s in SHORTCUT_CATALOG]
        keys = [s.key for s in SHORTCUT_CATALOG]
        self.assertEqual(len(action_ids), len(set(action_ids)), "Duplicate action_id in SHORTCUT_CATALOG")
        self.assertEqual(len(keys), len(set(keys)), "Duplicate shortcut binding in SHORTCUT_CATALOG")
        self.assertIn("frame_next", shortcut_map_by_id())
        self.assertEqual(shortcut_map_by_id()["frame_next"].key, "F")
        self.assertEqual(shortcut_map_by_id()["frame_back"].key, "D")
        self.assertEqual(shortcut_map_by_id()["preferences"].key, "F5")
        self.assertEqual(shortcut_map_by_id()["playlist_toggle"].key, "F6")
        self.assertEqual(shortcut_map_by_id()["control_panel"].key, "F7")

    def test_cli_arg_parser(self) -> None:
        parser = build_arg_parser()
        args = parser.parse_args(["--backend", "gstreamer", "--frame", "minimal", "--enqueue", "a.mkv", "b.mp4"])
        self.assertEqual(args.backend, "gstreamer")
        self.assertEqual(args.frame, "minimal")
        self.assertTrue(args.enqueue)
        self.assertEqual(args.files, ["a.mkv", "b.mp4"])


if __name__ == "__main__":
    unittest.main()
