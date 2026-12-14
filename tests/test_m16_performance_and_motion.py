#!/usr/bin/env python3
"""
M16 regression tests: Rendering pipeline refactoring, motion smoothness,
static shader caching, resident pooled glass shells, GPU Hot-Track,
zero-decode Flip 3D, drag/resize blur downshift, unified DWM animations,
static desktop pre-blurred wallpaper backdrop, and symmetric GSK_RENDERER guard.
"""

from __future__ import annotations

import re
import unittest
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]
EXT_MODS = REPO_ROOT / "src" / "extension" / "modules"
INSTALL_SH = REPO_ROOT / "src" / "scripts" / "install.sh"
UNINSTALL_SH = REPO_ROOT / "src" / "scripts" / "uninstall.sh"
TUNING_DOC = REPO_ROOT / "docs" / "PERFORMANCE_TUNING.md"


def _strip_js_comments(source: str) -> str:
    """Remove // and /* */ comments while preserving string literals."""
    out: list[str] = []
    i = 0
    n = len(source)
    in_str: str | None = None
    while i < n:
        ch = source[i]
        nxt = source[i + 1] if i + 1 < n else ""
        if in_str is not None:
            out.append(ch)
            if ch == "\\" and i + 1 < n:
                out.append(nxt)
                i += 2
                continue
            if ch == in_str:
                in_str = None
            i += 1
            continue
        if ch in ("'", '"', "`"):
            in_str = ch
            out.append(ch)
            i += 1
            continue
        if ch == "/" and nxt == "/":
            i += 2
            while i < n and source[i] != "\n":
                i += 1
            continue
        if ch == "/" and nxt == "*":
            i += 2
            while i < n:
                if source[i] == "*" and i + 1 < n and source[i + 1] == "/":
                    i += 2
                    break
                if source[i] == "\n":
                    out.append("\n")
                i += 1
            continue
        out.append(ch)
        i += 1
    return "".join(out)


class TestM16ShaderAndCssElimination(unittest.TestCase):
    """M16.1: Class-level static shader caching, dirty-flag metrics, zero St CSS cover warnings."""

    def test_glass_shader_uses_class_level_static_shader_source(self) -> None:
        src = _strip_js_comments((EXT_MODS / "glassShader.js").read_text(encoding="utf-8"))
        # Zero per-instance set_shader_source() calls (eliminates Cogl 50-program explosion)
        self.assertNotIn(
            "set_shader_source(",
            src,
            "glassShader.js must not call per-instance set_shader_source(); use vfunc_get_static_shader_source()",
        )
        # All 3 shader effect classes must implement vfunc_get_static_shader_source()
        static_hooks = re.findall(r"(?m)^\s+vfunc_get_static_shader_source\s*\(\s*\)\s*\{", src)
        self.assertEqual(
            len(static_hooks),
            3,
            f"Expected 3 vfunc_get_static_shader_source() implementations, found {len(static_hooks)}",
        )
        # Must preserve GNOME 47-49 Cogl-17 shader type compatibility guard
        self.assertIn("Cogl.ShaderType?.FRAGMENT ?? Clutter.ShaderType?.FRAGMENT_SHADER ?? 1", src)
        # Must use actor-signal dirty tracking rather than unconditional per-frame target metrics resolution
        self.assertIn("vfunc_set_actor(", src)
        self.assertIn("_metricsDirty", src)
        self.assertIn("invalidateMetrics()", src)
        self.assertIn("setSuspended", src)

    def test_zero_st_css_background_size_cover_in_extension_js(self) -> None:
        """St CSS parser in GNOME Shell 49 rejects `background-size: cover` with length warnings."""
        offenders: list[str] = []
        for js_file in sorted(EXT_MODS.glob("*.js")):
            text = _strip_js_comments(js_file.read_text(encoding="utf-8"))
            if re.search(r"background-size\s*:\s*cover\b", text):
                offenders.append(js_file.name)
        self.assertEqual(
            offenders,
            [],
            f"Found unsupported St CSS `background-size: cover` in extension JS: {offenders}",
        )


class TestM16PooledGlassAndGpuHotTrack(unittest.TestCase):
    """M16.2: Resident pooled Start Menu & Peek, pure GPU Hot-Track, zero-decode Flip 3D."""

    def test_start_menu_resident_pooled_reuse_and_teardown(self) -> None:
        src = (EXT_MODS / "startMenu.js").read_text(encoding="utf-8")
        self.assertIn("_destroyPooledMenu(", src)
        self.assertIn("_activatePooledMenu(", src)
        self.assertIn("_pooledValid", src)
        self.assertIn("setSuspended(true)", src)
        self.assertIn("setSuspended(false)", src)
        # Must tear down pooled shell cleanly on destroy()
        destroy_idx = src.rfind("destroy()")
        self.assertGreater(destroy_idx, 0)
        self.assertIn("_destroyPooledMenu()", src[destroy_idx:])

    def test_aero_peek_resident_pooled_shell_and_teardown(self) -> None:
        src = (EXT_MODS / "aeroPeek.js").read_text(encoding="utf-8")
        self.assertIn("_ensurePooledPopup(", src)
        self.assertIn("_hidePooledPopup(", src)
        self.assertIn("_destroyPooledPopup(", src)
        self.assertIn("setSuspended(true)", src)
        self.assertIn("setSuspended(false)", src)
        destroy_idx = src.rfind("destroy()")
        self.assertGreater(destroy_idx, 0)
        self.assertIn("_destroyPooledPopup()", src[destroy_idx:])

    def test_taskbar_hot_track_is_pure_gpu_translation(self) -> None:
        src = (EXT_MODS / "taskbar.js").read_text(encoding="utf-8")
        self.assertIn("hotTrackSprite", src)
        self.assertIn("hotTrackClip", src)
        self.assertIn("hotTrackSprite.translation_x", src)
        # Verify motion-event handler does NOT call tileCanvas.queue_repaint()
        m = re.search(
            r"container\.connect\('motion-event',[\s\S]*?return Clutter\.EVENT_PROPAGATE;\s*\}\);",
            src,
        )
        self.assertIsNotNone(m, "Could not locate taskbar button motion-event handler")
        handler = m.group(0)
        self.assertIn("syncHotTrackPosition(", handler)
        self.assertNotIn("queue_repaint(", handler, "motion-event must not trigger CPU Cairo repaint")

    def test_flip3d_uses_zero_decode_clutter_clone_wallpaper(self) -> None:
        src = _strip_js_comments((EXT_MODS / "flip3d.js").read_text(encoding="utf-8"))
        self.assertIn("_resolveMonitorBackgroundActor(", src)
        self.assertIn("Main.layoutManager?._backgroundGroup", src)
        self.assertIn("new Clutter.Clone(", src)
        self.assertNotIn("background-size: cover", src)


class TestM16DragBlurAndDwmAnimations(unittest.TestCase):
    """M16.3: Drag/resize blur downshift and unified DWM window open/close/minimize/unminimize."""

    def test_window_glass_drag_resize_blur_downshift_and_transform_sync(self) -> None:
        src = (EXT_MODS / "windowGlass.js").read_text(encoding="utf-8")
        self.assertIn("isInteractiveGrabOp(", src)
        self.assertIn("grab-op-begin", src)
        self.assertIn("grab-op-end", src)
        self.assertIn("_grabbedActors", src)
        self.assertIn("suspendBlurOnly", src)
        self.assertIn("_closingContainers", src)
        self.assertIn("_destroyClosingContainer(", src)
        # Ensure glass container mirrors scale/pivot during gentle map zoom instead of hard-hiding
        self.assertIn("extremeTransform", src)
        self.assertIn("container.scale_x = sx", src)
        self.assertIn("container.scale_y = sy", src)
        # Ensure grab set & closing containers are cleaned in _clearAllEntries / destroy
        self.assertIn("this._grabbedActors.clear()", src)
        self.assertIn("this._closingContainers.clear()", src)

    def test_aero_effects_unified_dwm_window_transitions(self) -> None:
        src = (EXT_MODS / "aeroEffects.js").read_text(encoding="utf-8")
        self.assertIn("_resolveIconGeometry(", src)
        self.assertIn("get_icon_geometry", src)
        for sig in ("'map'", "'destroy'", "'minimize'", "'unminimize'"):
            self.assertIn(f"global.window_manager.connect({sig}", src)
        self.assertIn("EASE_OUT_CUBIC", src)
        self.assertIn("EASE_IN_CUBIC", src)


class TestM16SoftwareVulkanGuardAndTuningDoc(unittest.TestCase):
    """M16.4: Hardware-Vulkan-guarded GSK_RENDERER=ngl symmetry & performance tuning doc."""

    def test_install_and_uninstall_gsk_guard_symmetry(self) -> None:
        inst = INSTALL_SH.read_text(encoding="utf-8")
        uninst = UNINSTALL_SH.read_text(encoding="utf-8")

        self.assertIn("detect_hardware_vulkan_gpu()", inst)
        self.assertIn("nvidia_icd", inst)
        self.assertIn("90-aero7-gsk.conf", inst)
        self.assertIn("GSK_RENDERER=ngl", inst)
        self.assertIn("${GSK_ENV_FILE}.aero7-backup", inst)

        self.assertIn("90-aero7-gsk.conf", uninst)
        self.assertIn("90-aero7-gsk.conf.aero7-backup", uninst)

    def test_performance_tuning_doc_exists_and_clean(self) -> None:
        self.assertTrue(TUNING_DOC.is_file(), "docs/PERFORMANCE_TUNING.md must exist")
        raw = TUNING_DOC.read_bytes()
        self.assertNotIn(b"\r\n", raw, "docs/PERFORMANCE_TUNING.md must use Unix LF line endings")
        text = raw.decode("utf-8")
        for keyword in (
            "vfunc_get_static_shader_source",
            "GSK_RENDERER=ngl",
            "lvp_icd",
            "svga.graphicsMemoryKB",
            "mks.enableDX12Renderer",
            "scale-monitor-framebuffer",
            "90-aero7-gsk.conf",
        ):
            self.assertIn(keyword, text)
        # Redline: zero private LAN IPs or internal credentials
        self.assertIsNone(re.search(r"192\.168\.\d+\.\d+", text))


class TestM16StaticDesktopPreblurCache(unittest.TestCase):
    """M16.5 (P2): Static desktop pre-blurred wallpaper backdrop on clean desktop."""

    def test_glass_backdrop_supports_static_wallpaper_preblur_mode(self) -> None:
        src = (EXT_MODS / "glassShader.js").read_text(encoding="utf-8")
        self.assertIn("setStaticWallpaperMode", src)
        self.assertIn("Shell.BlurMode.ACTOR", src)
        self.assertIn("aero7-static-wall-blur", src)
        self.assertIn("clearStaticWallpaper()", src)

    def test_taskbar_tracks_window_overlap_for_static_preblur(self) -> None:
        src = (EXT_MODS / "taskbar.js").read_text(encoding="utf-8")
        self.assertIn("_resolveWallpaperSpecForMonitor(", src)
        self.assertIn("_hasWindowOverlappingMonitorBar(", src)
        self.assertIn("_syncStaticBackdrops(", src)
        self.assertIn("_scheduleStaticBackdropSync(", src)
        self.assertIn("setStaticWallpaperMode", src)
        # Ensure timer is cleaned on destroy()
        m_destroy = re.search(r"(?m)^\s+destroy\s*\(\s*\)\s*\{", src)
        self.assertIsNotNone(m_destroy, "taskbar.js missing destroy() method")
        assert m_destroy is not None
        self.assertIn("_staticBackdropTimerId", src[m_destroy.start() :])


if __name__ == "__main__":
    unittest.main()
