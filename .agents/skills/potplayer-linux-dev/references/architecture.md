# PotPlayer for Linux Architecture & Contract Reference

## 1. Module Layout (`potplayer-linux/src/potplayer/`)

- **`engine/` (MediaBackend SPI — 3 backends)**:
  - `base.py`: Abstract `MediaBackend` SPI + `build_lavfi_audio_filters()` + `build_lavfi_video_filters()`. Bit-perfect & S/PDIF passthrough MUST bypass software DSP (`return ""`).
  - `mpv_backend.py` (~913L) + `libmpv_ctypes.py` (~360L): Zero-wrapper `ctypes` binding to `libmpv.so.2` / `libmpv.so.1` + `QOpenGLWidget` `mpv_render_context` FBO zero-copy rendering (Wayland EGL + X11 GLX). Enforces `LC_NUMERIC=C`.
  - `gst_backend.py` (~589L): Automatic fallback via GStreamer 1.0 `playbin` (`videobalance`, `equalizer-10bands`, `scaletempo`, `appsink`).
  - `qt_backend.py` (~335L): Secondary fallback via `PySide6.QtMultimedia`.
  - `hw_probe.py`: Structured diagnostics (`--diagnostics`).
  - `thumbnails.py`: Async `ffmpeg` hover frame preview cache + `Alt+N` 4×4 storyboard sheet.
- **`core/` (PotPlayer Behavioral Mechanics)**:
  - `ipc.py`: Default single-instance local socket wakeup (`--new-instance` overrides).
  - `playlist.py` (~608L): Natural episode sorting (`1, 2, ..., 10`), sibling discovery modes, native `.dpl` (`DAUMPLAYLIST`) + `.m3u8`/`.pls` I/O, multi-album tabs (`F6`).
  - `resume_store.py`: Per-file resume (skips first 5s and >96% completed) + bookmarks (`P` / `H`).
  - `cue_parser.py`: GBK/UTF-8 CUE sheet parsing, WAV→FLAC fallback, segment playback.
  - `window_sizing.py`: 1:1 native sizing, screen clamping, docked-playlist aspect preservation, Wayland vs X11 usable screen calculation.
  - `shortcuts.py` + `i18n.py` (~637L, 5 langs: `zh-CN`, `zh-TW`, `en`, `ja`, `ko`) + `config.py` + `media_types.py`.
- **`ui/` (Frameless 0px Sharp-Corner Qt6 UI)**:
  - `main_window.py` (~2,028L): Main coordinator, context menus, hotkeys, boss key (`F12`), tray.
  - `frameless_window.py` + `video_area.py`: Strict `0px` corners, 8-edge invisible resize, drag anywhere on video/bar blank area.
  - `control_bar.py` + `seekbar.py`: Auto-hiding bottom 20%-height 3-zone bar (left: fullscreen/capture/record/`F5`/`F7`; center: loop/shuffle/prev/enlarged play-pause/next/mute/0-200% vol; right: min/max/close). **Top edge stays 100% clean on hover.**
  - `control_panel.py` (`F7` 4-tab), `preferences_dialog.py` (`F5` tree), `playlist_panel.py` (`F6`), `osd.py`, `dialogs.py`, `theme.py`, `icons.py`.

## 2. Mandatory Test Suite (`potplayer-linux/tests/`, 38 tests, <0.5s)

Run via `powershell -NoProfile -ExecutionPolicy Bypass -File .agents/skills/potplayer-linux-dev/scripts/potplayer_check.ps1 -Action test`:

1. `test_static_integrity.py`: Enforces compile clean, no `clicked` directly connected to zero-arg `emit`, no deprecated Qt5 unscoped enums, `0px` sharp corners, Unix LF-only `install.sh`/`uninstall.sh`, valid SVG/desktop assets.
2. `test_engine_contracts.py`: Backend fallback chain, `lavfi` audio/video filter builders, `libmpv` ctypes ABI structs.
3. `test_hifi_and_uhd.py`: Bit-perfect/passthrough bypass, CUE GBK & FLAC fallback, FLAC bit-depth reader, hardware probe diagnostics, Hi-Res / 8K HDR badges.
4. `test_i18n_shortcuts.py`: `zh-CN` covers 100% of `en` keys, graceful 5-lang fallback, shortcut uniqueness, CLI parser.
5. `test_playlist.py`: `.dpl` roundtrip, `.m3u8`/`.pls`, multi-album persistence, natural sort, sibling discovery.
6. `test_config_resume.py`: Config deep merge, recent files, resume thresholds & bookmarks, formatters.
7. `test_window_sizing.py`: Native 1:1 sizing, proportional compression, docked playlist aspect, Wayland/X11 screen bounds.
