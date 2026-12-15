# `aero7-dwm` — Experimental Windows 7 DWM-Inspired Wayland Compositor (PoC-0 → PoC-3 Complete)

> Standalone, zero-coupling experimental Wayland compositor built on **Smithay 0.7.0 (Rust)** for AlmaLinux 10 + NVIDIA GTX 750 Ti (`580+`), keeping the production GNOME 49 Aero7 Glass mainline (`../src/`, `../tokens/`, `../tests/`) 100% untouched.

## Implemented Capabilities (v0.3.0 — PoC-0 through PoC-3)

- **Dual Display Backends (`src/backend/udev.rs`, `src/backend/winit.rs`)**:
  - `--kms` (Bare-Metal DRM/KMS): `LibSeatSession (seat0)` + `UdevBackend` + `LibinputInputBackend` + `GbmDevice` (`nvidia-drm_gbm.so`) + `DrmCompositor` (`Xrgb8888`, Scale `1.0` @ `2560×1440 @ 74.6Hz`) + **`linux-drm-syncobj-v1` Explicit Sync** + `zwp_linux_dmabuf_v1` Render feedback.
  - `--nested` (Nested Winit): Fast preview window inside an existing GNOME Wayland session.
- **Win7 DWM Multi-Pass FBO Optical Engine (`src/render/blur.rs`, `src/render/shaders.rs`)**:
  - Bottom-to-top half-res scene rendering + 3-pass Dual-Kawase pyramid per glass window (blurs both wallpaper and all underlying live windows with zero self-blur) + full-scene blur for Superbar, Start Menu, Aero Peek & Aero Snap.
  - Calibrated Win7 SP1 asymmetric RGB transmission (`Active [0.631, 0.743, 0.852]`, `Backdrop [0.915, 0.925, 0.935]`), screen-space locked diagonal specular streaks, soft 14px drop shadows, and `225ms` fade-in / `1000ms` afterglow caption buttons.
- **GPU DWM Motion, 8-Dir Resize, Aero Snap & Hardware 3D Flip 3D (`src/render/anim.rs`, `src/input.rs`)**:
  - `175ms` opening spring, `200ms` cubic-out Maximize/Restore/Aero Snap rect morph, `210ms` Minimize glide, drag-to-edge Aero Snap glass preview, 8-direction interactive SSD border resizing, 64-window LRU offscreen thumbnail cache (`512×320`), and true GPU 3D perspective homography **Flip 3D (`Super+Tab`)**.
- **Interactive Native Frosted Glass Shell (`src/render/shell_ui.rs`, `src/render/title_text.rs`)**:
  - Clickable 50px Win7 Superbar with live glowing window pills, Aero Peek hover thumbnails, live 2-line system clock, Show Desktop strip (`Super+D`), and a 2-column frosted glass Start Menu with real app launchers.
- **Custom `aero_dwm_v1` + Full PoC-3 Wayland/XWayland Ecosystem (`src/protocols/aero_dwm.rs`, `src/state.rs`, `src/xwayland.rs`)**:
  - `aero_dwm_manager_v1` (`extend_frame_into_client_area`, `set_blur_behind`, `set_window_flags`, `colorization_changed`) + companion demo client `aero7-dwm-demo`.
  - Rootless **XWayland `24.1.9` + `X11Wm`** with bidirectional Wayland ↔ X11 clipboard, `zwp_text_input_manager_v3` (CJK IME), `zwlr_layer_shell_v1`, `xdg_activation_v1`, `zwp_primary_selection_v1`, `wp_viewporter`, and `wp_single_pixel_buffer_v1`.

## Keybindings

- `Super + Tab`: Open / cycle true hardware 3D Perspective **Flip 3D** (`Enter` confirm, `Esc` cancel, scroll wheel / arrows navigate)
- `Super + S` (or click Start Orb): Toggle 2-column Frosted Glass **Start Menu**
- `Super + Left / Right`: **Aero Snap** Left / Right half with 200ms morph
- `Super + Up / Down`: Maximize / 2-stage Restore or Minimize
- `Super + D` (or click bottom-right strip): **Show Desktop**
- `Alt + Tab` / `Alt + F4`: Cycle focus / close active window
- `Super + Return`: Launch `ptyxis` terminal
- `Super + Q` or `Ctrl + Alt + BackSpace`: Cleanly exit compositor
