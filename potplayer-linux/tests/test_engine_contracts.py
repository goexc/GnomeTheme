"""Tests for MediaBackend SPI contracts, lavfi filter builders, libmpv ctypes ABI, and backend selection."""

from __future__ import annotations

import ctypes
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from potplayer.core.media_types import AudioState, VideoAdjustments
from potplayer.engine import select_backend_id
from potplayer.engine.base import (
    BackendProbeResult,
    build_lavfi_audio_filters,
    build_lavfi_video_filters,
    build_mpv_quality_options,
)
from potplayer.engine.libmpv_ctypes import (
    MpvEvent,
    MpvEventEndFile,
    MpvEventProperty,
    MpvOpenGLFBO,
    MpvOpenGLInitParams,
    MpvRenderParam,
)


class EngineContractTests(unittest.TestCase):
    def test_lavfi_audio_filter_builder(self) -> None:
        # Flat/disabled produces empty string
        st = AudioState()
        self.assertEqual(build_lavfi_audio_filters(st), "")

        # EQ + normalizer + mono + voice emphasis
        st.eq_enabled = True
        st.eq_gains = [4.0, 0.0, 0.0, 0.0, -2.5, 0.0, 0.0, 0.0, 0.0, 3.0]
        st.normalizer = True
        st.voice_emphasis = True
        st.mono_downmix = True
        af = build_lavfi_audio_filters(st)
        self.assertIn("equalizer=f=60:width_type=o:w=1.0:g=4.00", af)
        self.assertIn("equalizer=f=1000:width_type=o:w=1.0:g=-2.50", af)
        self.assertIn("equalizer=f=16000:width_type=o:w=1.0:g=3.00", af)
        self.assertIn("dynaudnorm=", af)
        self.assertIn("pan=mono", af)

    def test_lavfi_video_filter_builder(self) -> None:
        adj = VideoAdjustments(hflip=True, vflip=False)
        self.assertEqual(build_lavfi_video_filters(adj), "hflip")
        adj.vflip = True
        self.assertEqual(build_lavfi_video_filters(adj), "hflip,vflip")

    def test_mpv_quality_options_profiles_and_fast_sw_decode(self) -> None:
        hq = build_mpv_quality_options({"quality_profile": "high-quality", "deep_color_10bit": True, "fast_sw_decode": False})
        self.assertEqual(hq["scale"], "spline36")
        self.assertEqual(hq["fbo-format"], "rgba16f")
        self.assertEqual(hq["framedrop"], "vo")
        self.assertFalse(hq["vd-lavc-fast"])
        self.assertEqual(hq["vd-lavc-skiploopfilter"], "default")

        bal = build_mpv_quality_options({"quality_profile": "balanced", "deep_color_10bit": False, "fast_sw_decode": False})
        self.assertEqual(bal["scale"], "bicubic_fast")
        self.assertEqual(bal["fbo-format"], "rgba8")
        self.assertFalse(bal["hdr-compute-peak"])
        self.assertEqual(bal["framedrop"], "decoder+vo")
        self.assertEqual(bal["vd-lavc-skiploopfilter"], "nonref")

        fast = build_mpv_quality_options({"quality_profile": "fast", "deep_color_10bit": False, "fast_sw_decode": True})
        self.assertEqual(fast["scale"], "bilinear")
        self.assertEqual(fast["fbo-format"], "rgba8")
        self.assertEqual(fast["dither-depth"], "no")
        self.assertEqual(fast["framedrop"], "decoder+vo")
        self.assertEqual(fast["vd-lavc-framedrop"], "nonref")
        self.assertTrue(fast["vd-lavc-fast"])
        self.assertEqual(fast["vd-lavc-skiploopfilter"], "all")

    def test_session_controller_defers_cover_art_ffmpeg_for_video_files(self) -> None:
        src = (Path(__file__).resolve().parents[1] / "src" / "potplayer" / "ui" / "session_controller.py").read_text(encoding="utf-8")
        self.assertIn("in AUDIO_EXTENSIONS", src)
        self.assertIn("self._request_cover_art_async", src)

    def test_backend_selection_fallback_chain(self) -> None:
        all_ok = [
            BackendProbeResult("libmpv", True, "API 2.2"),
            BackendProbeResult("GStreamer", True, "1.24"),
            BackendProbeResult("QtMultimedia", True, "6.7"),
        ]
        self.assertEqual(select_backend_id("auto", all_ok), "mpv")
        self.assertEqual(select_backend_id("gstreamer", all_ok), "gstreamer")

        no_mpv = [
            BackendProbeResult("libmpv", False),
            BackendProbeResult("GStreamer", True, "1.24"),
            BackendProbeResult("QtMultimedia", True, "6.7"),
        ]
        self.assertEqual(select_backend_id("auto", no_mpv), "gstreamer")
        self.assertEqual(select_backend_id("mpv", no_mpv), "gstreamer")

        only_qt = [
            BackendProbeResult("libmpv", False),
            BackendProbeResult("GStreamer", False),
            BackendProbeResult("QtMultimedia", True, "6.7"),
        ]
        self.assertEqual(select_backend_id("auto", only_qt), "qt")

        none_ok = [
            BackendProbeResult("libmpv", False),
            BackendProbeResult("GStreamer", False),
            BackendProbeResult("QtMultimedia", False),
        ]
        self.assertEqual(select_backend_id("auto", none_ok), "dummy")

    def test_libmpv_ctypes_abi_structures(self) -> None:
        self.assertGreaterEqual(ctypes.sizeof(MpvEvent), 24)
        self.assertGreaterEqual(ctypes.sizeof(MpvEventProperty), 16)
        self.assertGreaterEqual(ctypes.sizeof(MpvEventEndFile), 24)
        self.assertEqual(ctypes.sizeof(MpvOpenGLFBO), 16)
        self.assertGreaterEqual(ctypes.sizeof(MpvRenderParam), 16)
        self.assertGreaterEqual(ctypes.sizeof(MpvOpenGLInitParams), 24)


if __name__ == "__main__":
    unittest.main()
