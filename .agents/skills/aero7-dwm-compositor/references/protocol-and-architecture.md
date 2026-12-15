# `aero7-dwm` Crate Architecture, `aero_dwm_v1` Protocol & PoC Roadmap

## 1. Crate Module Topology (`aero7-dwm/`)

| File | Responsibility |
| :--- | :--- |
| `Cargo.toml` | Rust 2021 crate (`aero7-dwm` + `aero7_dwm_demo` binaries), Smithay `0.7.0` (`backend_winit`, `backend_drm`, `backend_gbm`, `backend_egl`, `backend_udev`, `backend_libinput`, `backend_session_libseat`, `renderer_gl`, `desktop`, `wayland_frontend`, `xwayland`, `use_system_lib`) |
| `src/main.rs` | Tracing init (`info,smithay=warn`) and `BackendMode` dispatch (`NestedWinit` vs `BareMetalKms`) |
| `src/config.rs` | Win7 125% geometry & optical calibration constants, CLI flag parser (`--nested`/`--kms`, `--width`/`--height`, `--socket`, `--exit-after-ms`, `--cmd`, automated visual hooks `--open-start-menu-after-ms`, `--open-flip3d-after-ms`, `--demo-maximize-after-ms`, `--demo-snap-left-after-ms`), `SsdFrameGeometry` & 8-direction `SsdHitRegion` hit-testing |
| `src/state.rs` | Core compositor state (>1,300L — **always run `rs_outline.py` first!**): `Space<Window>`, Seat/Focus/Z-order, XDG Shell + `xdg-decoration` SSD, Aero Snap/Shake/Peek, minimized thumbnail LRU, DWM animation state, Flip 3D state, `aero_dwm_v1` per-surface state |
| `src/input.rs` | `libinput` / Winit pointer, keyboard, caption button hover/click, 8-edge resize/move grabs, hotkeys (`Super+Q`, `Ctrl+Alt+BackSpace`, `Alt+F4`, `Alt+Tab`, `Super+Up/Down/Left/Right`, `Super+Tab`, `Super+Return`) |
| `src/backend/winit.rs` | Track A nested development backend running inside active GNOME Wayland session (`WAYLAND_DISPLAY`) |
| `src/backend/udev.rs` | Track B bare-metal DRM/KMS + `LibSeatSession` + `UdevBackend` + `GbmDevice` + `DrmCompositor` (`Xrgb8888`, Explicit Sync `linux-drm-syncobj-v1`, `zwp_linux_dmabuf_v1`) |
| `src/xwayland.rs` | Rootless `/usr/bin/Xwayland` (`24.1.9`) + `X11Wm` integration wrapping legacy X11/GLX apps in native Aero7 Glass SSD frames |
| `src/protocols/aero_dwm.rs` | `wayland-scanner` server implementation of `protocols/aero_dwm_v1.xml` (`aero_dwm_manager_v1` + `aero_dwm_surface_v1`) |
| `src/render/mod.rs` | Scene compositor orchestrating wallpaper, bottom-to-top window/blur passes, SSD frames, animations, Flip 3D, Superbar/Start Menu overlays |
| `src/render/blur.rs` | Multi-pass offscreen FBO Dual-Kawase / separable Gaussian blur pyramid (`W/2 -> W/4 -> W/8 -> W/4`) with zero self-blur feedback |
| `src/render/shaders.rs` | Embedded GLES 3.2 fragment/vertex shaders (Win7 rounded 8px SDF glass frame, asymmetric RGB transmittance, screen-space diagonal specular streaks, soft drop shadows, sculpted Min/Max/Crimson Close glow buttons, 3D perspective Flip 3D) |
| `src/render/anim.rs` | 60/75fps DWM GPU spring/cubic open/close/maximize/restore/minimize fly-to-taskbar transition engine |
| `src/render/shell_ui.rs` | Compositor-rendered Win7 Superbar (50px), Start Orb, Start Menu, taskbar previews & Flip 3D UI |
| `src/render/title_text.rs` | Dynamic `libcairo.so.2` + `libpangocairo-1.0.so.0` UTF-8 (CJK + Latin) title rasterizer with luminous white radial halo (`DTT_GLOWSIZE` parity) cached in GPU `MemoryRenderBuffer`s |
| `src/bin/aero7_dwm_demo.rs` | Reference Wayland client proving `aero_dwm_v1` `extend_frame_into_client_area(0,0,58,0)` seamless `36px + 58px = 94px` continuous frosted glass |
| `packaging/aero7-dwm.desktop` | GDM Wayland session file installed to `/usr/share/wayland-sessions/aero7-dwm.desktop` |

## 2. `aero_dwm_v1.xml` Protocol Contract (Linux `dwmapi.dll` Equivalent)

- **`aero_dwm_manager_v1` (v1)**:
  - `get_surface_dwm(id: new_id<aero_dwm_surface_v1>, surface: wl_surface)`
  - *(Planned PoC-2/3 extension)*: `bind_shell_control` for external Layer-Shell taskbar/Alt+Tab/Flip 3D live thumbnail & progress control.
- **`aero_dwm_surface_v1` (v1)**:
  - `extend_frame_into_client_area(left, right, top, bottom)` — 1:1 `DwmExtendFrameIntoClientArea` (`-1` on all edges = Sheet of Glass).
  - `set_blur_behind(enable, region?)` — 1:1 `DwmEnableBlurBehindWindow`.
  - `set_window_flags(flags, corner_radius_px)` — bit 0 `always_on_top`, bit 1 `skip_taskbar`, bit 2 `disable_peek` (Wayland-native replacement for GNOME `org.aero7.ShellBridge` D-Bus).
  - Event `colorization_changed(argb, opaque_blend, intensity_pct)` — 1:1 `WM_DWMCOLORIZATIONCOLORCHANGED`.
- **Dual-Compositor Client Rule**: Cooperative GTK4 clients (`src/apps/common/aero7_window.py`) MUST probe `aero_dwm_manager_v1` at startup and silently fall back to GNOME Mutter (`windowGlass.js` + `org.aero7.ShellBridge`) when absent.

## 3. PoC Go / No-Go Gates (from RFC §5 — All Passed Bare-Metal 2026-12-15)

- **PoC-0 (Done ✅)**: Dual backends (`--nested` & bare-metal `--kms` `2560×1440 @ 74.6Hz`) + Explicit Sync (`syncobj_enabled=true`) + GDM coexistence + zero-regression return to GNOME (`74.625 FPS`, `225 MiB` VRAM).
- **PoC-1 (Done ✅)**: Multi-pass FBO Dual-Kawase glass + Win7 SP1 optical calibration + native SSD + `aero_dwm_v1` + `aero7-dwm-demo` (`94px` seamless glass) + `title_text.rs` (`OnceLock` Pango/Cairo white-halo titles) + `XWayland 24.1.9` (`74.50 FPS`, `235 MiB` VRAM).
- **PoC-2 (Done ✅)**: 75fps GPU DWM animations (`175ms` open, `200ms` max/restore/snap, `210ms` min, `225ms/1000ms` caption glow), 8-dir SSD resize, 64-window LRU offscreen thumbnail cache (`512×320`), true GPU 3D perspective Flip 3D (`Super+Tab`, `74.397 FPS`), interactive frosted Superbar + 2-column Start Menu (`74.599 FPS`, `215 MiB` VRAM).
- **PoC-3 (Done ✅ — Strong Go)**: `zwp_text_input_manager_v3` (CJK IME), `zwlr_layer_shell_v1`, `xdg_activation_v1`, `zwp_primary_selection_v1`, `wp_viewporter`, `wp_single_pixel_buffer_v1`, bidirectional Wayland↔XWayland clipboard, and 6-app heterogeneous bare-metal stress test (`glxgears` X11 + `potplayer-linux` Qt6/libmpv + `aero7-explorer` GTK4 + `aero7-taskmgr` GTK4 + `ptyxis` + `aero7-dwm-demo` -> `74.36 FPS`, `glxgears 74.598 FPS`, `297 MiB / 2048 MiB` VRAM, `12%` GPU).
