#!/usr/bin/env python3
"""M-99-1 unit tests: Metrology v2 (CIEDE2000/MS-SSIM/Edge IoU/DTW/AFI), 150-item Matrix v2,
Clean-Room AeroThemeAtlas generator, BYOA atlas override merge, and install/uninstall symmetry.
"""

from __future__ import annotations

import json
import sys
import tempfile
import unittest
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]
SCRIPTS_DIR = REPO_ROOT / ".agents" / "skills" / "aero7-deploy-verify" / "scripts"
SRC_DIR = REPO_ROOT / "src"
for p in (SCRIPTS_DIR, SRC_DIR, SRC_DIR / "assets", SRC_DIR / "tools"):
    if str(p) not in sys.path:
        sys.path.insert(0, str(p))

import visual_diff  # noqa: E402
import win7_coverage_report  # noqa: E402
from assets.generators.atlas import generate_atlas_assets  # noqa: E402
from tools.byoa_local_override import apply_local_atlas_overrides  # noqa: E402


class TestMetrologyV2(unittest.TestCase):
    def test_ciede2000_identical_and_contrast(self) -> None:
        self.assertAlmostEqual(visual_diff.delta_e2000_rgb((116, 184, 252), (116, 184, 252)), 0.0, places=6)
        de_small = visual_diff.delta_e2000_rgb((116, 184, 252), (120, 185, 250))
        de_large = visual_diff.delta_e2000_rgb((0, 0, 0), (255, 255, 255))
        self.assertGreater(de_small, 0.0)
        self.assertLess(de_small, 5.0)
        self.assertGreater(de_large, 90.0)

    def test_ms_ssim_and_edge_iou_odd_dimensions(self) -> None:
        a = visual_diff.RgbImage(65, 49, fill=(24, 52, 88))
        a.fill_rect(12, 10, 27, 21, (220, 236, 250))
        b = visual_diff.RgbImage(65, 49, fill=(24, 52, 88))
        b.fill_rect(12, 10, 27, 21, (218, 234, 248))

        ssim_same = visual_diff.compute_ssim_metrics(a, a)
        self.assertAlmostEqual(ssim_same["ssim"], 1.0, places=5)
        self.assertAlmostEqual(ssim_same["ms_ssim"], 1.0, places=5)

        ssim_near = visual_diff.compute_ssim_metrics(a, b)
        self.assertGreater(ssim_near["ms_ssim"], 0.99)
        self.assertLess(ssim_near["ms_ssim"], 1.0)

        edge_same = visual_diff.compute_edge_iou(a, a)
        self.assertAlmostEqual(edge_same["edge_iou_exact"], 1.0, places=5)
        self.assertAlmostEqual(edge_same["edge_iou_1px"], 1.0, places=5)

        # Shift rectangle by 1px: exact IoU drops, 1px-tolerant IoU remains high
        c = visual_diff.RgbImage(65, 49, fill=(24, 52, 88))
        c.fill_rect(13, 10, 27, 21, (220, 236, 250))
        edge_shift = visual_diff.compute_edge_iou(a, c)
        self.assertLess(edge_shift["edge_iou_exact"], edge_shift["edge_iou_1px"])
        self.assertGreater(edge_shift["edge_iou_1px"], 0.85)

    def test_motion_dtw_and_afi_composite(self) -> None:
        curve_a = [{"dt_from_trigger_ms": t * 10.0, "progress_norm": t / 10.0} for t in range(11)]
        curve_b = [{"dt_from_trigger_ms": t * 10.0, "progress_norm": min(1.0, (t / 10.0) ** 1.05)} for t in range(11)]
        dtw = visual_diff.compute_motion_curve_dtw(curve_a, curve_b)
        self.assertLess(dtw["curve_rmse"], 0.05)
        self.assertLess(dtw["curve_dtw"], 0.05)

        afi = visual_diff.compute_afi_score(
            {
                "optical": 99.99,
                "static_visual": 99.99,
                "kinematic": 99.99,
                "functional": 99.99,
                "typography": 99.99,
                "hardware_reliability": 100.0,
            }
        )
        self.assertGreaterEqual(afi["afi_score_pct"], 99.99)
        self.assertTrue(afi["passed_9999"])
        self.assertEqual(len(afi["axes"]), 6)

    def test_compare_images_emits_v2_fields(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            img_a = visual_diff.RgbImage(48, 40, fill=(30, 60, 100))
            img_a.fill_rect(8, 8, 24, 20, (200, 220, 245))
            img_b = visual_diff.RgbImage(48, 40, fill=(30, 60, 100))
            img_b.fill_rect(8, 8, 24, 20, (196, 218, 242))
            pa, pb = root / "a.png", root / "b.png"
            visual_diff.write_png(pa, img_a)
            visual_diff.write_png(pb, img_b)

            rep = visual_diff.compare_images(pa, pb, root / "out", zoom=1)
            for key in ("ssim", "ms_ssim", "mean_delta_e2000", "p95_delta_e2000", "edge_iou_exact", "edge_iou_1px"):
                self.assertIn(key, rep)
            self.assertGreater(rep["ms_ssim"], 0.99)
            self.assertLess(rep["mean_delta_e2000"], 3.0)


class TestMatrixV2Schema(unittest.TestCase):
    def test_matrix_v2_150_items_and_benchmarks(self) -> None:
        matrix_path = REPO_ROOT / "docs" / "win7_aero_matrix_v2.json"
        self.assertTrue(matrix_path.is_file(), "docs/win7_aero_matrix_v2.json must exist")
        data = win7_coverage_report.load_matrix(matrix_path)
        errors = win7_coverage_report.validate_matrix(data)
        self.assertEqual(errors, [], f"Matrix v2 validation errors: {errors}")

        summary = win7_coverage_report.compute_summary(data)
        self.assertEqual(summary["in_scope_items"], 150)
        self.assertEqual(summary["oos_items"], 3)
        self.assertEqual(len(data["golden_scenes_30"]), 30)
        self.assertEqual(len(data["motion_benchmarks_12"]), 12)
        self.assertAlmostEqual(sum(data["afi_weights"].values()), 100.0, places=6)


class TestDualTrackAeroThemeAtlas(unittest.TestCase):
    def test_cleanroom_atlas_generation_and_byoa_merge(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            dist_atlas = root / "dist" / "atlas"
            manifest = generate_atlas_assets(dist_atlas)
            self.assertEqual(manifest["source_mode"], "clean-room")
            self.assertGreaterEqual(len(manifest["sprites"]), 15)
            manifest_path = dist_atlas / "atlas.json"
            self.assertTrue(manifest_path.is_file())
            self.assertNotIn(b"\r\n", manifest_path.read_bytes(), "atlas.json must use Unix LF")

            clean_manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
            self.assertEqual(clean_manifest["source_mode"], "clean-room")
            for required_key in (
                "start_orb_normal",
                "start_orb_hover",
                "start_orb_pressed",
                "user_avatar_frame",
                "reflection",
                "taskbar_tile_strip",
                "shortcut_arrow",
                "clock_dial",
                "tray_volume_high",
            ):
                self.assertIn(required_key, clean_manifest["sprites"])
                png_path = dist_atlas / clean_manifest["sprites"][required_key]["file"]
                self.assertTrue(png_path.is_file(), f"Missing clean-room sprite: {required_key}")

            # Simulate partial BYOA local-assets/atlas override (only 2 sprites overridden)
            byoa_atlas = root / "local-assets" / "atlas"
            byoa_atlas.mkdir(parents=True)
            img = visual_diff.RgbImage(66, 66, fill=(10, 120, 220))
            visual_diff.write_png(byoa_atlas / "start_orb_normal.png", img)
            visual_diff.write_png(byoa_atlas / "dwm_atlas.png", visual_diff.RgbImage(16, 16, fill=(80, 140, 200)))
            (byoa_atlas / "atlas.json").write_text(
                json.dumps(
                    {
                        "schema_version": "1.0.0",
                        "source_mode": "byoa",
                        "sprites": {
                            "start_orb_normal": {"file": "start_orb_normal.png", "width": 66, "height": 66, "origin": "byoa"},
                            "dwm_atlas": {"file": "dwm_atlas.png", "width": 16, "height": 16, "origin": "byoa"},
                        },
                    },
                    indent=2,
                )
                + "\n",
                encoding="utf-8",
            )

            replaced = apply_local_atlas_overrides(root / "local-assets", root / "dist")
            self.assertEqual(replaced, 2)
            merged = json.loads(manifest_path.read_text(encoding="utf-8"))
            self.assertEqual(merged["source_mode"], "hybrid-byoa")
            self.assertEqual(merged["sprites"]["start_orb_normal"]["origin"], "byoa")
            self.assertEqual(merged["sprites"]["dwm_atlas"]["origin"], "byoa")
            # Untouched clean-room fallback must remain intact
            self.assertEqual(merged["sprites"]["clock_dial"]["origin"], "clean-room")
            self.assertTrue((dist_atlas / "clock_dial.png").is_file())

    def test_install_and_uninstall_atlas_symmetry(self) -> None:
        install_sh = (REPO_ROOT / "src" / "scripts" / "install.sh").read_text(encoding="utf-8")
        uninstall_sh = (REPO_ROOT / "src" / "scripts" / "uninstall.sh").read_text(encoding="utf-8")
        self.assertIn("dist_dir}/atlas", install_sh.lower())
        self.assertIn(".local/share/aero7-glass/atlas", install_sh)
        self.assertIn(".local/share/aero7-glass", uninstall_sh)


if __name__ == "__main__":
    unittest.main()
