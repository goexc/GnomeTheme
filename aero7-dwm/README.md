# `aero7-dwm` — Windows 7 DWM-Inspired Wayland Compositor (`v0.4.0` · Milestone Alpha Complete)

> Official dual-session Windows 7 DWM Wayland compositor built on **Smithay 0.7.0 (Rust)** for AlmaLinux 10 + NVIDIA GTX 750 Ti (`580+`), governed by [ADR-0004](../docs/adr/0004-aero7-dwm-dual-session-and-protocol-bridge.md) (L13–L16, Scheme I In-Compositor Modular Rust Shell) and tracked in [ROADMAP.md](ROADMAP.md).

## Workspace Topology (`v0.4.0`)

- `crates/aero7-dwm-protocol/` — Shared `wayland-scanner` server & client bindings for `protocols/aero_dwm_v1.xml`, `ExtendedFrameMargins`, `AeroWindowFlags`, and ARGB colorization helpers.
- `crates/aero7-dwm/` — Modular Rust compositor (`0` monoliths > 950L, `0 .unwrap()`):
  - `backend/` (`udev.rs`, `winit.rs`): Bare-metal DRM/KMS (`Xrgb8888`, Scale `1.0` @ `2560×1440 @ 74.6Hz`, `linux-drm-syncobj-v1` Explicit Sync, event-driven idle GPU skip achieving **`0% GPU / P8`** when idle) & Nested Winit dev backend.
  - `wm/` (`mod.rs`, `focus.rs`, `layout.rs`, `snap.rs`): Focus & `always_on_top` Z-order, multi-output horizontal layout & pointer clamping, `unconstrain_popup`, Aero Snap, Maximize/Restore/Minimize, `DamageController`, and `SessionLockRuntime`.
  - `protocols/` (`aero_dwm.rs`, `handlers.rs`): Custom `aero_dwm_v1` with live `<16ms` `broadcast_colorization`, plus `ext-session-lock-v1`, `ext-idle-notify-v1`, `zwp-pointer-constraints-v1`, `zwp-relative-pointer-v1`, `wp-fractional-scale-v1` (`1.0x`), `zwp-text-input-v3`, `zwlr-layer-shell-v1`, `xdg-activation-v1`, `zwp-primary-selection-v1`, `wp-viewporter`, `wp-single-pixel-buffer-v1`.
  - `render/` (`mod.rs`, `blur.rs`, `shaders.rs`, `anim.rs`, `title_text.rs`, `wallpaper.rs`): Real PNG/JPG/BYOA wallpaper GPU texture loader (`OnceLock` `libgdk_pixbuf-2.0.so.0` + slideshow), bottom-to-top 3-pass Dual-Kawase FBO frosted glass over live wallpaper + underlying windows, calibrated Win7 SP1 optics with live tint uniforms, 64-window LRU thumbnail cache, and hardware 3D Flip 3D.
  - `shell/` (`mod.rs`, `desktop.rs`, `superbar.rs`, `i18n.rs`, `settings.rs`): Scheme I in-compositor Win7 Desktop Icons (grid snap, rubber-band selection, double-click launch, right-click context menu), 50px Superbar, 2-column 5-language (`en/zh-CN/zh-TW/ja/ko`) Start Menu, and live GSettings/TOML personalization sync.
  - `xwayland.rs`: Rootless XWayland `24.1.9` + `X11Wm` with bidirectional Wayland ↔ X11 clipboard.
  - `bin/aero7_dwm_demo.rs`: Native `aero_dwm_v1` companion client.

## Native GTK4 App Bridge (ADR-0004 L14)

All 10 native Aero7 GTK4 applications (`../src/apps/common/aero7_dwm_bridge.py` + `aero7_window.py`) automatically detect `aero_dwm_manager_v1` at runtime (zero third-party pip deps, pure stdlib `ctypes` against `libwayland-client.so.0`):
- **Explorer & Control Panel**: `extend_frame_into_client_area(9, 9, 75, 9)` for seamless 75px multi-pass FBO frosted glass behind `Win7NavBar`.
- **TaskMgr (Win10 interior lock) & 7 Classic Accessories**: `extend_frame_into_client_area(9, 9, 36, 9)` + `set_window_flags` / `set_blur_behind`.
- **GNOME 49 Coexistence**: Silently detects `is_dwm_available() == False` under GNOME Mutter with 100% zero behavior change.

## Keybindings

- `Super + Tab`: Open / cycle true hardware 3D Perspective **Flip 3D** (`Enter` confirm, `Esc` cancel, wheel/arrows navigate)
- `Super + S` (or click Start Orb): Toggle 5-Language 2-Column Frosted Glass **Start Menu**
- `Super + Left / Right / Up / Down`: **Aero Snap** / Maximize / 2-Stage Restore or Minimize
- `Super + D` (or click bottom-right strip): **Show Desktop**
- `Alt + Tab` / `Alt + F4`: Cycle focus / close active window
- `Super + Return`: Launch `ptyxis` terminal
- `Super + Q` or `Ctrl + Alt + BackSpace`: Cleanly exit compositor
