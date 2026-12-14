#!/usr/bin/env python3
"""Unit tests for the Win7 Aero Glass 90% coverage matrix & pure-stdlib visual_diff analyzer."""

from __future__ import annotations

import json
import math
import sys
import tempfile
import unittest
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]
SCRIPTS_DIR = REPO_ROOT / ".agents" / "skills" / "aero7-deploy-verify" / "scripts"
if str(SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPTS_DIR))

import visual_diff  # noqa: E402
import win7_coverage_report  # noqa: E402


class TestWin7CoverageMatrix(unittest.TestCase):
    def test_matrix_schema_and_scores_valid(self) -> None:
        matrix_path = REPO_ROOT / "docs" / "win7_aero_matrix.json"
        self.assertTrue(matrix_path.is_file(), "docs/win7_aero_matrix.json must exist")
        data = win7_coverage_report.load_matrix(matrix_path)
        errors = win7_coverage_report.validate_matrix(data)
        self.assertEqual(errors, [], f"Matrix validation errors: {errors}")

        summary = win7_coverage_report.compute_summary(data)
        self.assertGreaterEqual(summary["in_scope_items"], 45)
        self.assertGreater(summary["effective_coverage_pct"], 50.0)
        self.assertLess(summary["effective_coverage_pct"], 90.0)
        # Milestone plan M19-M23 must surpass the 90% target realistically
        final_ms = summary["milestones"][-1]
        self.assertGreaterEqual(final_ms["cumulative_realistic_pct"], 90.0)


class TestVisualDiffStdlibEngine(unittest.TestCase):
    def test_png_roundtrip_and_roi_compare(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            img_a = visual_diff.RgbImage(64, 48, fill=(20, 40, 80))
            img_a.fill_rect(10, 10, 20, 20, (240, 180, 60))
            img_b = visual_diff.RgbImage(64, 48, fill=(20, 40, 80))
            img_b.fill_rect(10, 10, 20, 20, (230, 180, 70))

            pa = root / "a.png"
            pb = root / "b.png"
            visual_diff.write_png(pa, img_a)
            visual_diff.write_png(pb, img_b)

            dec = visual_diff.read_png(pa, roi=(10, 10, 20, 20))
            self.assertEqual((dec.w, dec.h), (20, 20))
            self.assertEqual(tuple(dec.data[:3]), (240, 180, 60))

            rep = visual_diff.compare_images(pa, pb, root / "cmp", roi=(0, 0, 64, 48), zoom=2)
            self.assertGreater(rep["psnr_db"], 30.0)
            self.assertEqual(rep["pct_pixels_within_16"], 100.0)
            self.assertTrue((root / "cmp" / "side_by_side_1x.png").is_file())
            self.assertTrue((root / "cmp" / "side_by_side_2x.png").is_file())
            self.assertTrue((root / "cmp" / "diff_report.json").is_file())

    def test_filmstrip_onset_duration_and_dual_compare(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)

            def make_seq(sub_name: str, host: str, onset_frame: int, end_frame: int) -> Path:
                d = root / sub_name
                d.mkdir(parents=True, exist_ok=True)
                frames = []
                for idx in range(12):
                    img = visual_diff.RgbImage(80, 60, fill=(15, 25, 45))
                    if idx >= onset_frame:
                        prog = min(1.0, (idx - onset_frame + 1) / max(1, (end_frame - onset_frame + 1)))
                        bar_h = max(1, int(round(40 * prog)))
                        img.fill_rect(10, 60 - bar_h, 60, bar_h, (180, 215, 250))
                    fname = f"frame_{idx:04d}.png"
                    visual_diff.write_png(d / fname, img)
                    frames.append({"index": idx, "file": fname, "t_ms": idx * 25.0})
                man = {
                    "host": host,
                    "scene": "start-menu",
                    "roi": {"x": 0, "y": 0, "w": 80, "h": 60},
                    "duration_ms": 300,
                    "trigger_delay_ms": 50,
                    "actual_trigger_ms": 50.0,
                    "frame_count": len(frames),
                    "measured_fps": 40.0,
                    "frames": frames,
                }
                mp = d / "motion_manifest.json"
                mp.write_text(json.dumps(man), encoding="utf-8")
                return mp

            mw = make_seq("w7", "win7", onset_frame=3, end_frame=8)
            ma = make_seq("al", "alma", onset_frame=3, end_frame=9)

            res = visual_diff.compare_filmstrips(mw, ma, root / "dual", max_frames=6, tile_max_w=80)
            self.assertAlmostEqual(res["win7_active_duration_ms"], 125.0, delta=30.0)
            self.assertAlmostEqual(res["alma_active_duration_ms"], 150.0, delta=30.0)
            self.assertTrue((root / "dual" / "dual_filmstrip.png").is_file())
            self.assertTrue((root / "dual" / "dual_motion_report.json").is_file())

    def test_glass_optics_inversion_alpha_and_sigma(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            # Synthesize exact glass over black (0) and white (255) with alpha=0.30, tint=(60, 120, 200)
            # C_out = (1 - 0.30)*C_bg + 0.30*C_tint => black=(18,36,60), white=(196.5,214.5,238.5)
            alpha_true = 0.30
            tint_true = (60.0, 120.0, 200.0)
            sigma_true = 4.0

            def build_calib_png(name: str, alpha: float) -> None:
                img = visual_diff.RgbImage(200, 160, fill=(0, 0, 0))
                blk = tuple(int(round(alpha * t)) for t in tint_true)
                wht = tuple(int(round((1.0 - alpha) * 255.0 + alpha * t)) for t in tint_true)
                img.fill_rect(10, 10, 70, 50, blk)
                img.fill_rect(110, 10, 70, 50, wht)
                # Gaussian-blurred vertical edge centered at x=60 in strip [20..100)
                for x in range(20, 100):
                    # Exact error-function step response for Gaussian blur sigma_true
                    t = 0.5 * (1.0 + math.erf((x - 60.0) / (sigma_true * math.sqrt(2.0))))
                    px = tuple(int(round(blk[c] + (wht[c] - blk[c]) * t)) for c in range(3))
                    img.fill_rect(x, 90, 1, 50, px)
                visual_diff.write_png(root / name, img)

            build_calib_png("active.png", alpha_true)
            build_calib_png("backdrop.png", 0.15)
            meta = {
                "active_png": "active.png",
                "backdrop_png": "backdrop.png",
                "black_glass_patch": {"x": 15, "y": 15, "w": 50, "h": 40},
                "white_glass_patch": {"x": 115, "y": 15, "w": 50, "h": 40},
                "step_edge_strip": {"x": 20, "y": 95, "w": 80, "h": 40, "step_x_rel": 40},
            }
            mp = root / "meta.json"
            mp.write_text(json.dumps(meta), encoding="utf-8")

            opt = visual_diff.analyze_glass_optics(mp, root / "optics.json")
            self.assertAlmostEqual(opt["active"]["effective_alpha_mean"], alpha_true, delta=0.015)
            self.assertAlmostEqual(opt["backdrop"]["effective_alpha_mean"], 0.15, delta=0.015)
            self.assertAlmostEqual(opt["active"]["blur_psf"]["sigma_moment_px"], sigma_true, delta=0.35)
            self.assertAlmostEqual(opt["active"]["blur_psf"]["sigma_fwhm_px"], sigma_true, delta=0.5)


if __name__ == "__main__":
    unittest.main()
