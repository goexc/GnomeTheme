#!/usr/bin/env python3
"""
M-99-5 Verification Tests:
  1. `aero_dwm_v1` v2 backward-compatible protocol (6 new v2 requests, exact caption button masks,
     taskbar progress, overlay badge, flash_window, thumbnail_clip, PhotoViewer 56px bottom glass).
  2. Clean-room Qt6/Qt5 Aero7 QSS (`src/themes/qt/aero7-qt.qss`) strictly exempting `potplayer-linux`.
  3. PhotoViewer 56px bottom frosted glass integration (`dwm_extended_margins=(9, 9, 36, 56)`).
"""

from __future__ import annotations

import importlib.util
import sys
import unittest
from pathlib import Path
from typing import Any

REPO_ROOT = Path(__file__).resolve().parents[1]
BRIDGE_PY = REPO_ROOT / "src" / "apps" / "common" / "aero7_dwm_bridge.py"
PHOTOVIEWER_PY = REPO_ROOT / "src" / "apps" / "photoviewer" / "aero7_photoviewer.py"
PHOTOVIEWER_CSS = REPO_ROOT / "src" / "apps" / "photoviewer" / "photoviewer.css"
QT_QSS = REPO_ROOT / "src" / "themes" / "qt" / "aero7-qt.qss"
POTPLAYER_DIR = REPO_ROOT / "potplayer-linux"


def _load_bridge() -> Any:
    spec = importlib.util.spec_from_file_location("aero7_dwm_bridge_m99_5", BRIDGE_PY)
    assert spec is not None and spec.loader is not None
    mod = importlib.util.module_from_spec(spec)
    sys.modules["aero7_dwm_bridge_m99_5"] = mod
    spec.loader.exec_module(mod)
    return mod


class TestM995ProtocolV2AndEcosystem(unittest.TestCase):
    def test_v2_caption_masks_and_mock_backend_requests(self) -> None:
        m = _load_bridge()
        self.assertEqual(m.MANAGER_INTERFACE_VERSION, 2)
        self.assertEqual(m.SURFACE_INTERFACE_VERSION, 2)
        self.assertEqual(len(m.SURFACE_REQUEST_SPECS), 10)

        calc_mask = m.build_caption_button_mask(minimize=True, maximize=False, close=True)
        self.assertEqual(calc_mask, m.DWM_CAPTION_MIN | m.DWM_CAPTION_CLOSE)
        run_mask = m.build_caption_button_mask(minimize=False, maximize=False, close=True)
        self.assertEqual(run_mask, m.DWM_CAPTION_CLOSE)

        backend = m.MockDwmBackend(available=True)
        bridge = m.AeroDwmBridge(backend=backend, dispatch_fn=lambda fn: fn())

        class _FakeDisp:
            pass

        class _FakeSurf:
            def get_display(self) -> Any:
                return _FakeDisp()

        handle = bridge.attach_surface(_FakeSurf())
        self.assertIsNotNone(handle)
        assert handle is not None
        self.assertTrue(handle.set_caption_button_mask(calc_mask))
        self.assertTrue(handle.set_window_icon("aero7-calc"))
        self.assertTrue(handle.set_taskbar_progress(m.DWM_PROGRESS_NORMAL, 650))
        self.assertTrue(handle.set_overlay_icon("emblem-default", 4))
        self.assertTrue(handle.flash_window(3, False))
        self.assertTrue(handle.set_thumbnail_clip(10, 20, 400, 300))

        rec = backend.surfaces[handle.token]
        self.assertEqual(rec.caption_mask, calc_mask)
        self.assertEqual(rec.window_icon, "aero7-calc")
        self.assertEqual(rec.taskbar_progress, (m.DWM_PROGRESS_NORMAL, 650))
        self.assertEqual(rec.overlay_icon, ("emblem-default", 4))
        self.assertEqual(rec.flash_state, (3, False))
        self.assertEqual(rec.thumbnail_clip, (10, 20, 400, 300))

    def test_photoviewer_56px_bottom_glass_preserved_when_maximized(self) -> None:
        m = _load_bridge()
        self.assertEqual(m.compute_effective_margins((9, 9, 36, 56), maximized=False), (9, 9, 36, 56))
        self.assertEqual(m.compute_effective_margins((9, 9, 36, 56), maximized=True), (0, 0, 36, 56))
        self.assertEqual(m.compute_effective_margins((9, 9, 75, 9), maximized=True), (0, 0, 75, 0))

        pv_src = PHOTOVIEWER_PY.read_text(encoding="utf-8")
        self.assertIn("dwm_extended_margins=(9, 9, 36, 56)", pv_src)
        pv_css = PHOTOVIEWER_CSS.read_text(encoding="utf-8")
        self.assertIn("window.aero7-dwm-native-glass .pv-footer", pv_css)

    def test_cleanroom_qt_qss_exists_lf_and_exempts_potplayer(self) -> None:
        self.assertTrue(QT_QSS.is_file(), "Missing clean-room Qt6/Qt5 Aero7 QSS")
        raw = QT_QSS.read_bytes()
        self.assertNotIn(b"\r\n", raw, "aero7-qt.qss must use pure Unix LF")
        txt = raw.decode("utf-8")
        for token in ("QPushButton", "QCheckBox", "QRadioButton", "QProgressBar", "QTabBar", "QMenu", "QScrollBar"):
            self.assertIn(token, txt)
        # ADR-0001 L5: zero reverse coupling into potplayer-linux
        for py in POTPLAYER_DIR.rglob("*.py"):
            body = py.read_text(encoding="utf-8", errors="replace")
            self.assertNotIn("aero7-qt.qss", body)
            self.assertNotIn("AERO7_QT_QSS", body)


if __name__ == "__main__":
    unittest.main()
