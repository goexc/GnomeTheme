---
name: potplayer-linux-dev
description: >-
  Develop, debug, and test the standalone potplayer-linux/ subproject: PySide6/Qt6 frameless
  sharp-corner UI, MediaBackend SPI (libmpv ctypes OpenGL FBO, GStreamer fallback, QtMultimedia),
  .dpl playlists, single-instance IPC, shortcuts, 5-language i18n, and unittest suite.
  Do NOT use for Aero7 Glass GNOME Shell extension, GTK4 apps, or AlmaLinux themes.
---

# PotPlayer for Linux (Standalone Qt6 / libmpv Subproject)

Completely independent from Aero7 Glass (`potplayer-linux/`). Do NOT load Aero7 GTK4/GNOME Shell skills or couple `potplayer-linux/` to GNOME theme files.

## Token-Saving Workflow

1. **Outline `main_window.py` (~2,028 lines) before reading**:
   ```powershell
   powershell -NoProfile -ExecutionPolicy Bypass -File .agents/skills/potplayer-linux-dev/scripts/potplayer_check.ps1 -Action outline -Filter "playlist|menu|shortcut"
   ```
   Pass `-File potplayer-linux/src/potplayer/engine/mpv_backend.py` for any other large file, then `read_file` exact line ranges.
2. **Consult architecture & static-integrity rules when needed**:
   - `MediaBackend` SPI contract, `libmpv` `LC_NUMERIC=C` & OpenGL FBO rules, UI/hotkey invariants: [architecture.md](./references/architecture.md)
   - For SPI refactoring/review, combine with global skill `spi-first`.
3. **Run the full 38-test verification suite (<0.5s locally)**:
   ```powershell
   powershell -NoProfile -ExecutionPolicy Bypass -File .agents/skills/potplayer-linux-dev/scripts/potplayer_check.ps1 -Action test
   ```

## Non-Negotiable Invariants (Enforced by `tests/test_static_integrity.py`)

- **0px Sharp-Corner Minimalist UI**:
  - Strict `0px` border-radius across frameless UI; full-window immersive video canvas with 8-edge invisible resize.
  - Mouse hover keeps the **top edge 100% clean** (zero titlebar or top controls); only the bottom 20%-height 3-zone control bar appears.
- **Qt6 / PySide6 Strict Conventions**:
  - NEVER use deprecated Qt5 unscoped enums (use scoped `Qt.WindowType.*`, `Qt.AlignmentFlag.*`, etc.).
  - NEVER connect `clicked` (emits `bool`) directly to a zero-arg signal/slot `emit` (wrap or ignore checked arg).
- **Dual/Tri-Engine SPI Integrity (`engine/base.py`)**:
  - Auto fallback chain: `libmpv` (`ctypes` -> `libmpv.so.2`/`libmpv.so.1`) -> `GStreamer 1.0` -> `PySide6.QtMultimedia`.
  - Preserve `LC_NUMERIC=C` before `mpv_create()` and Wayland (EGL) + X11 (GLX) compatibility in `QOpenGLWidget`.
  - Preserve bit-perfect / S/PDIF passthrough bypassing software `lavfi` DSP chains.
- **i18n & Packaging Hygiene**:
  - `zh-CN` MUST cover 100% of `en` keys in `core/i18n.py` (5 langs: `zh-CN`, `zh-TW`, `en`, `ja`, `ko`).
  - `potplayer-linux/install.sh` and `uninstall.sh` MUST use Unix LF line endings only.
