"""Tests for ConfigStore, ResumeStore, bookmarks, and media_types formatters."""

from __future__ import annotations

import json
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from potplayer.app import _apply_first_run_hw_defaults
from potplayer.core.config import ConfigStore
from potplayer.engine.hw_probe import HardwareDecodeDiagnostics
from potplayer.core.media_types import (
    MediaStats,
    format_filesize,
    format_timecode,
    format_timecode_ms,
    parse_timecode,
)
from potplayer.core.resume_store import ResumeStore


class ConfigAndResumeTests(unittest.TestCase):
    def test_config_deep_merge_and_recent_files(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            cfg_path = Path(td) / "config.json"
            cfg_path.write_text(
                json.dumps({"audio": {"volume": 62}, "general": {"frame_mode": "aero7_glass"}}),
                encoding="utf-8",
            )

            store = ConfigStore(path=cfg_path)
            self.assertEqual(store.get("audio.volume"), 62)
            # Untouched defaults preserved & legacy aero7_glass migrated cleanly to minimal
            self.assertEqual(store.get("audio.volume_max"), 200)
            self.assertEqual(store.get("general.frame_mode"), "minimal")

            store.add_recent_file("/a.mkv")
            store.add_recent_file("/b.mkv")
            store.add_recent_file("/a.mkv")
            self.assertEqual(store.get("general.recent_files"), ["/a.mkv", "/b.mkv"])
            store.save()

            store2 = ConfigStore(path=cfg_path)
            self.assertEqual(store2.get("general.recent_files"), ["/a.mkv", "/b.mkv"])

    def test_resume_thresholds_and_bookmarks(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            mem_path = Path(td) / "memory.json"
            rs = ResumeStore(path=mem_path)
            video = str(Path(td) / "movie.mkv")

            # Too close to start (<5s) -> not stored as resume point
            rs.update_position(video, 2.5, 3600.0)
            self.assertEqual(rs.get_resume_position(video), 0.0)

            # Mid-movie -> remembered
            rs.update_position(video, 1234.5, 3600.0)
            rs.save()
            rs2 = ResumeStore(path=mem_path)
            self.assertAlmostEqual(rs2.get_resume_position(video), 1234.5, places=1)

            # Near end (>96%) -> cleared automatically
            rs2.update_position(video, 3550.0, 3600.0)
            self.assertEqual(rs2.get_resume_position(video), 0.0)

            # Bookmarks sorted by time & persisted
            rs2.add_bookmark(video, 900.0, "Scene B")
            rs2.add_bookmark(video, 120.0, "Intro")
            bms = rs2.get_bookmarks(video)
            self.assertEqual([b.label for b in bms], ["Intro", "Scene B"])

            rs2.remove_bookmark(video, 0)
            self.assertEqual(len(rs2.get_bookmarks(video)), 1)

    def test_formatters_and_media_stats_badges(self) -> None:
        self.assertEqual(format_timecode(3661), "01:01:01")
        self.assertEqual(format_timecode(65, always_hours=False), "01:05")
        self.assertEqual(format_timecode(-12), "-00:00:12")
        self.assertEqual(format_timecode_ms(62.345), "00:01:02.345")
        self.assertEqual(format_filesize(1536), "1.50 KB")
        self.assertEqual(parse_timecode("01:02:03"), 3723.0)
        self.assertEqual(parse_timecode("05:30"), 330.0)
        self.assertEqual(parse_timecode("90.5"), 90.5)
        self.assertIsNone(parse_timecode("-5"))
        self.assertIsNone(parse_timecode("abc"))

        stats = MediaStats(video_codec="hevc", width=3840, height=2160, hwdec_current="vaapi")
        self.assertTrue(stats.is_hwdec_active)
        self.assertEqual(stats.short_codec_badge, "HEVC · 4K")

        sw_stats = MediaStats(video_codec="h264", width=1920, height=1080, hwdec_current="no")
        self.assertFalse(sw_stats.is_hwdec_active)
        self.assertEqual(sw_stats.short_codec_badge, "H.264 · 1080p")

    def test_first_run_hw_defaults_only_apply_when_config_missing(self) -> None:
        legacy_hw = HardwareDecodeDiagnostics(
            nvdec_available=True,
            nvdec_codecs=["H.264", "MPEG2"],
            cpu_cores=4,
        )
        with tempfile.TemporaryDirectory() as td:
            # Fresh install (config file does not exist yet): auto-tuned to fast/8-bit/fast_sw_decode
            fresh_path = Path(td) / "fresh.json"
            fresh = ConfigStore(path=fresh_path)
            with mock.patch("potplayer.app.probe_hardware_capabilities", return_value=legacy_hw):
                _apply_first_run_hw_defaults(fresh)
            self.assertEqual(fresh.get("video.quality_profile"), "fast")
            self.assertFalse(fresh.get("video.deep_color_10bit"))
            self.assertTrue(fresh.get("video.fast_sw_decode"))

            # Existing config file: user's explicit settings must never be overwritten
            existing_path = Path(td) / "existing.json"
            existing_path.write_text(
                json.dumps({"video": {"quality_profile": "high-quality", "deep_color_10bit": True}}),
                encoding="utf-8",
            )
            existing = ConfigStore(path=existing_path)
            with mock.patch("potplayer.app.probe_hardware_capabilities", return_value=legacy_hw):
                _apply_first_run_hw_defaults(existing)
            self.assertEqual(existing.get("video.quality_profile"), "high-quality")
            self.assertTrue(existing.get("video.deep_color_10bit"))
            self.assertFalse(existing.get("video.fast_sw_decode"))


if __name__ == "__main__":
    unittest.main()
