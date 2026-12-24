"""Unit tests for CUE sheet parsing, Hi-Fi lossless audio flags, HDR telemetry, and HW decoder probe."""

from __future__ import annotations

import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from potplayer.core.cue_parser import decode_cue_bytes, load_cue_file, parse_cue, parse_cue_timestamp
from potplayer.core.media_types import AudioState, MediaStats, read_flac_bit_depth
from potplayer.core.playlist import PlaylistManager, load_playlist_file
from potplayer.engine.base import build_lavfi_audio_filters
from potplayer.engine.hw_probe import HardwareDecodeDiagnostics, probe_hardware_capabilities


SAMPLE_CUE = """REM GENRE Jazz
REM DATE 2024
PERFORMER "Miles Quartet"
TITLE "Midnight Hi-Res"
FILE "Midnight.wav" WAVE
  TRACK 01 AUDIO
    TITLE "Opening Suite"
    PERFORMER "Miles Quartet"
    INDEX 01 00:00:00
  TRACK 02 AUDIO
    TITLE "Blue Velvet"
    INDEX 00 03:10:00
    INDEX 01 03:12:38
  TRACK 03 AUDIO
    TITLE "Encore"
    PERFORMER "Guest Ensemble"
    INDEX 01 07:45:15
"""


class HiFiAndUhdTests(unittest.TestCase):
    def test_cue_timestamp_conversion(self) -> None:
        self.assertEqual(parse_cue_timestamp(0, 0, 0), 0.0)
        self.assertAlmostEqual(parse_cue_timestamp(3, 12, 38), 192.0 + 38 / 75.0, places=3)
        self.assertAlmostEqual(parse_cue_timestamp(10, 0, 75), 601.0, places=3)

    def test_cue_parser_wav_to_flac_fallback_and_segments(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            # CUE references Midnight.wav, while actual archival lossless file is Midnight.flac
            flac_file = root / "Midnight.flac"
            flac_file.write_bytes(b"fLaC")
            cue_file = root / "Midnight.cue"
            cue_file.write_text(SAMPLE_CUE, encoding="utf-8")

            tracks = load_cue_file(cue_file)
            self.assertEqual(len(tracks), 3)
            self.assertEqual(Path(tracks[0].audio_path), flac_file)
            self.assertEqual(tracks[0].start_sec, 0.0)
            # Track 01 ends at Track 02's INDEX 00 pregap (03:10:00 = 190.0s)
            self.assertAlmostEqual(tracks[0].end_sec, 190.0, places=2)
            self.assertAlmostEqual(tracks[0].duration, 190.0, places=2)
            self.assertEqual(tracks[1].performer, "Miles Quartet")  # inherited from album PERFORMER
            self.assertAlmostEqual(tracks[1].start_sec, 192.0 + 38 / 75.0, places=2)
            self.assertAlmostEqual(tracks[1].end_sec, 465.0 + 15 / 75.0, places=2)
            self.assertEqual(tracks[2].performer, "Guest Ensemble")
            self.assertEqual(tracks[2].end_sec, 0.0)  # last track plays until EOF

            # Verify PlaylistManager opens .cue directly without deduplicating shared .flac path
            pm = PlaylistManager()
            first = pm.open_targets([str(cue_file)], replace_album=True)
            self.assertIsNotNone(first)
            self.assertEqual(len(pm.active_album.items), 3)
            self.assertTrue(pm.active_album.items[0].is_cue_segment)
            self.assertEqual(pm.active_album.items[1].album, "Midnight Hi-Res")
            self.assertEqual(len(load_playlist_file(cue_file)), 3)

    def test_cue_gbk_encoding_detection(self) -> None:
        gbk_cue = (
            'PERFORMER "蔡琴"\n'
            'TITLE "民歌蔡琴"\n'
            'FILE "album.flac" WAVE\n'
            '  TRACK 01 AUDIO\n'
            '    TITLE "渡口"\n'
            '    INDEX 01 00:00:00\n'
        ).encode("gb18030")
        decoded = decode_cue_bytes(gbk_cue)
        tracks = parse_cue(decoded)
        self.assertEqual(len(tracks), 1)
        self.assertEqual(tracks[0].title, "渡口")
        self.assertEqual(tracks[0].performer, "蔡琴")
        self.assertEqual(tracks[0].album, "民歌蔡琴")

    def test_bit_perfect_and_passthrough_bypass_software_dsp(self) -> None:
        st = AudioState(eq_enabled=True, eq_gains=[5.0] + [0.0] * 9, normalizer=True)
        self.assertNotEqual(build_lavfi_audio_filters(st), "")

        st.bit_perfect = True
        self.assertEqual(build_lavfi_audio_filters(st), "")

        st.bit_perfect = False
        st.spdif_passthrough = True
        self.assertEqual(build_lavfi_audio_filters(st), "")

    def test_media_stats_lossless_hires_and_8k_hdr_badges(self) -> None:
        hires = MediaStats(
            audio_codec="flac",
            audio_bit_depth=24,
            audio_sample_rate=192000,
            audio_channels=2,
            audio_bitrate=4608000,
        )
        self.assertTrue(hires.is_lossless_audio)
        self.assertTrue(hires.is_hires_audio)
        self.assertIn("FLAC", hires.audio_spec_summary)
        self.assertIn("24-bit", hires.audio_spec_summary)
        self.assertIn("192 kHz", hires.audio_spec_summary)

        cd_flac = MediaStats(audio_codec="flac", audio_bit_depth=16, audio_sample_rate=44100, audio_channels=2)
        self.assertTrue(cd_flac.is_lossless_audio)
        self.assertFalse(cd_flac.is_hires_audio)

        dsd = MediaStats(audio_codec="dsd_lsbf", audio_bit_depth=1, audio_sample_rate=2822400)
        self.assertTrue(dsd.is_lossless_audio)
        self.assertTrue(dsd.is_hires_audio)

        uhd8k = MediaStats(
            video_codec="av1",
            width=7680,
            height=4320,
            video_primaries="bt.2020",
            video_gamma="pq",
            hwdec_current="vaapi",
        )
        self.assertEqual(uhd8k.resolution_badge, "8K")
        self.assertEqual(uhd8k.short_codec_badge, "AV1 · 8K")
        self.assertEqual(uhd8k.hdr_badge, "HDR10")

    def test_flac_streaminfo_bit_depth_reader(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            for expected_bps in (16, 24):
                p = Path(td) / f"test_{expected_bps}.flac"
                # Minimal valid fLaC + STREAMINFO block (26+ bytes)
                buf = bytearray(42)
                buf[0:4] = b"fLaC"
                buf[4] = 0x80  # last metadata block, type 0 (STREAMINFO)
                buf[7] = 34
                bps_m1 = expected_bps - 1
                buf[20] = (bps_m1 >> 4) & 0x01
                buf[21] = (bps_m1 & 0x0F) << 4
                p.write_bytes(bytes(buf))
                self.assertEqual(read_flac_bit_depth(str(p)), expected_bps)

    def test_hardware_probe_returns_structured_diagnostics(self) -> None:
        diag = probe_hardware_capabilities()
        self.assertIsInstance(diag, HardwareDecodeDiagnostics)
        self.assertGreaterEqual(diag.cpu_cores, 1)
        self.assertTrue(bool(diag.uhd_readiness_summary))
        self.assertIn(diag.recommended_quality_profile, ("high-quality", "balanced", "fast"))

    def test_nvdec_partial_vs_modern_uhd_readiness_and_recommended_profile(self) -> None:
        # Legacy Maxwell Gen1 (e.g. GTX 750 Ti GM107): H.264/MPEG2 only, no HEVC/VP9/AV1, 4-core CPU
        legacy = HardwareDecodeDiagnostics(
            gpu_adapters=["NVIDIA GeForce GTX 750 Ti"],
            nvdec_available=True,
            nvdec_codecs=["H.264", "MPEG2"],
            nvdec_max_resolution="4096x4096",
            cpu_cores=4,
        )
        self.assertTrue(legacy.has_hwdec)
        self.assertFalse(legacy.has_hevc_hwdec)
        self.assertFalse(legacy.has_modern_uhd_hwdec)
        self.assertEqual(legacy.recommended_quality_profile, "fast")
        self.assertIn("Partial Hardware Decode", legacy.uhd_readiness_summary)
        self.assertIn("HEVC/VP9/AV1", legacy.uhd_readiness_summary)

        # Modern RTX GPU with HEVC 10-bit & AV1 + 8-core CPU
        modern = HardwareDecodeDiagnostics(
            gpu_adapters=["NVIDIA GeForce RTX 4060"],
            nvdec_available=True,
            nvdec_codecs=["H.264", "HEVC 10-bit", "VP9 10-bit", "AV1"],
            nvdec_max_resolution="8192x8192",
            cpu_cores=8,
        )
        self.assertTrue(modern.has_hevc_hwdec)
        self.assertTrue(modern.has_modern_uhd_hwdec)
        self.assertEqual(modern.recommended_quality_profile, "high-quality")
        self.assertIn("4K / 8K Hardware Decode Ready", modern.uhd_readiness_summary)
        self.assertIn("HEVC 10-bit", modern.uhd_readiness_summary)


if __name__ == "__main__":
    unittest.main()
