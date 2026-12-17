"""Unit tests for aspect-ratio-preserving & display-aware video window sizing."""

from __future__ import annotations

import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from potplayer.core.window_sizing import (
    compute_centered_window_pos,
    compute_usable_screen_size,
    compute_video_window_size,
)


class WindowSizingTests(unittest.TestCase):
    def _assert_zero_black_bar_ratio(self, src_w: int, src_h: int, dst_w: int, dst_h: int) -> None:
        src_ar = src_w / float(src_h)
        dst_ar = dst_w / float(dst_h)
        # Pixel discrepancy caused by integer rounding must stay under 0.6 px
        px_err_w = abs(dst_w - dst_h * src_ar)
        px_err_h = abs(dst_h - dst_w / src_ar)
        self.assertLessEqual(
            min(px_err_w, px_err_h),
            0.6,
            f"Aspect ratio mismatch: src={src_w}x{src_h} ({src_ar:.4f}) vs dst={dst_w}x{dst_h} ({dst_ar:.4f})",
        )

    def test_usable_screen_size_wayland_vs_x11(self) -> None:
        # Wayland: availableGeometry == geometry -> conservative 50px taskbar reserve applied
        self.assertEqual(compute_usable_screen_size(2560, 1440, 2560, 1440), (2560, 1390))
        self.assertEqual(compute_usable_screen_size(1920, 1080, 1920, 1080), (1920, 1030))
        # X11 / Windows: availableGeometry already excludes taskbar -> untouched
        self.assertEqual(compute_usable_screen_size(1920, 1080, 1920, 1040), (1920, 1040))

    def test_native_pixel_1to1_when_within_display(self) -> None:
        # 2560x1440 display (usable 2560x1396)
        cases = [
            (1280, 720),    # 16:9 HD
            (1920, 1080),   # 16:9 FHD
            (640, 480),     # 4:3 SD
            (720, 1280),    # 9:16 portrait
            (1000, 1000),   # 1:1 square
            (1920, 800),    # 2.40:1 cinemascope
            (853, 480),     # anamorphic 16:9 DAR
        ]
        for vw, vh in cases:
            res = compute_video_window_size(vw, vh, 2560, 1396, chrome_w=2, chrome_h=2)
            self.assertEqual((res.video_w, res.video_h), (vw, vh))
            self.assertEqual((res.window_w, res.window_h), (vw + 2, vh + 2))
            self.assertFalse(res.scaled_down)
            self.assertFalse(res.scaled_up)

    def test_proportional_compression_when_exceeding_display(self) -> None:
        # Test across both 2560x1440 (usable 2560x1396) and 1920x1080 (usable 1920x1036)
        for uw, uh in ((2560, 1396), (1920, 1036)):
            for vw, vh in (
                (3840, 2160),   # 4K 16:9
                (2560, 1440),   # QHD 16:9
                (1080, 1920),   # 9:16 portrait 1080p
                (3440, 1440),   # 21.5:9 ultrawide
                (4096, 1716),   # 4K DCI scope
            ):
                res = compute_video_window_size(vw, vh, uw, uh, chrome_w=2, chrome_h=2)
                self.assertTrue(res.scaled_down)
                self.assertLessEqual(res.window_w, uw)
                self.assertLessEqual(res.window_h, uh)
                self._assert_zero_black_bar_ratio(vw, vh, res.video_w, res.video_h)

    def test_chrome_only_overflow_avoids_abrupt_jump(self) -> None:
        # 2560x1080 fits 2560x1396 except for 2px outer border -> fits tightly inside 2558x1394
        res = compute_video_window_size(2560, 1080, 2560, 1396, chrome_w=2, chrome_h=2)
        self.assertTrue(res.scaled_down)
        self.assertEqual(res.window_w, 2560)
        self.assertLessEqual(res.window_h, 1396)
        self._assert_zero_black_bar_ratio(2560, 1080, res.video_w, res.video_h)

    def test_docked_playlist_preserves_video_viewport_aspect(self) -> None:
        # Playlist panel 300px + 2px border + 2px splitter handle = 304px chrome_w
        res = compute_video_window_size(3840, 2160, 2560, 1396, chrome_w=304, chrome_h=2)
        self.assertEqual(res.window_w, res.video_w + 304)
        self.assertEqual(res.window_h, res.video_h + 2)
        self.assertLessEqual(res.window_w, 2560)
        self.assertLessEqual(res.window_h, 1396)
        self._assert_zero_black_bar_ratio(3840, 2160, res.video_w, res.video_h)

    def test_tiny_video_scales_up_proportionally(self) -> None:
        res = compute_video_window_size(160, 120, 1920, 1036, chrome_w=2, chrome_h=2)
        self.assertTrue(res.scaled_up)
        self.assertEqual((res.video_w, res.video_h), (240, 180))
        self._assert_zero_black_bar_ratio(160, 120, res.video_w, res.video_h)

    def test_manual_scale_presets_never_distort_aspect(self) -> None:
        # 200% of 1280x720 = 2560x1440 on 1920x1036 screen must stay exact 16:9
        res = compute_video_window_size(1280, 720, 1920, 1036, scale=2.0, overflow_fill_ratio=0.96)
        self.assertTrue(res.scaled_down)
        self.assertLessEqual(res.window_w, 1920)
        self.assertLessEqual(res.window_h, 1036)
        self._assert_zero_black_bar_ratio(1280, 720, res.video_w, res.video_h)

    def test_centered_position_clamps_within_screen(self) -> None:
        # Growing from small window near bottom-right corner must stay inside screen bounds
        x, y = compute_centered_window_pos(1600, 900, 642, 482, 1922, 1082, 0, 0, 2560, 1396)
        self.assertGreaterEqual(x, 0)
        self.assertGreaterEqual(y, 0)
        self.assertLessEqual(x + 1922, 2560)
        self.assertLessEqual(y + 1082, 1396)


if __name__ == "__main__":
    unittest.main()
