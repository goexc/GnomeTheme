# Smithay 0.7 + NVIDIA GTX 750 Ti (GM107 / 580+) Hardware & Optical Reference

## 1. Bare-Metal Target Baseline (AlmaLinux 10.3)

- **OS & Kernel**: AlmaLinux 10.3 (`6.12.0-264.25.1.el10_3.x86_64`), AppStream native `rust 1.97.1` / `cargo 1.97.1`.
- **GPU**: NVIDIA GeForce GTX 750 Ti (Maxwell `GM107`, **2048 MiB VRAM**, proprietary driver `580.178.04`, `nvidia-drm.modeset=Y`, `nvidia-drm.fbdev=Y`, `/usr/lib64/gbm/nvidia-drm_gbm.so`, GLES 3.2 + Vulkan 1.4).
- **Display**: `HDMI-A-1` at **`2560×1440 @ 74.60Hz`**, locked integer scale `1.0×` (ADR-0003).
- **System Libraries**: `wayland-devel 1.25.0`, `wayland-protocols-devel 1.49`, `libdrm 2.4.128`, `mesa-libgbm/EGL 26.1.1`, `libinput 1.30.1`, `libxkbcommon 1.7.0`, `libseat 0.9.3`, `Xwayland 24.1.9`, `pipewire 1.4.11`.

## 2. Win7 SP1 DWM Optical Calibration Truth (`src/config.rs`, `src/render/shaders.rs`)

Measured on Windows 7 Ultimate SP1 (`2560×1440 @ 125%`) via `win7_oracle.cs` + `visual_diff.py`:

| State | Effective Mask `α` | Asymmetric RGB Transmit | Tint Base RGB | Gaussian `σ` (Full / Half-Res) |
| :--- | :---: | :--- | :--- | :---: |
| **Active Window Glass** | `0.2582` | `R=0.631, G=0.743, B=0.852` | `RGB(51, 96, 200)` | `3.45 px` / `~1.72 px` |
| **Backdrop (Unfocused)** | `0.0745` | `R=0.915, G=0.925, B=0.935` | `RGB(178, 186, 196)` | `2.80 px` / `~1.40 px` |

- **Win7 125% SSD Frame Geometry**: `AERO_BEZEL_PX = 9`, `AERO_TITLEBAR_H_PX = 36`, `AERO_TASKBAR_H_PX = 50`, `AERO_CORNER_RADIUS_PX = 8.0`, caption cluster `34 / 34 / 54 × 24px` (right inset `9px`, top inset `1px`), hover transitions `225ms in / 1000ms out` (`UxTheme.dll` truth).

## 3. Shared Ping-Pong FBO VRAM Budget (`src/render/blur.rs`)

Never allocate per-window full-resolution blur FBOs on a 2 GiB GPU:
- **Shared global textures (constant regardless of window count)**:
  - Half-res scene accumulation + Dual-Kawase / separable Gaussian Ping-Pong pyramid (`W/2 -> W/4 -> W/8 -> W/4`): **~22 MiB total** (~1.08% of 2048 MiB VRAM).
  - Scissor-clamped per-window blur pass (`glass_bbox + 16px` margin) keeps single-window blur `< 0.35 ms` at `2560×1440 @ 74.6Hz`, enabling **5+ overlapping frosted windows dragged simultaneously at 74.6 fps with zero blur downgrade**.
- **Minimized Window Live Thumbnail Cache (LRU-capped)**:
  - On minimize, downsample final `GlesTexture` to `320×200 RGBA8` (`256 KiB` / window), LRU cap `64` windows (`<= 16 MiB`), eliminating Wayland black/icon-only minimized thumbnails.

## 4. GTX 750 Ti / NVIDIA 580 Mandatory Pitfall Guardrails

1. **Explicit Sync (`linux-drm-syncobj-v1`)**: Enable `smithay::wayland::drm_syncobj::DrmSyncobjState` and forward syncobj support to `Xwayland 24.1.9`; disabling it causes severe out-of-order frame flicker in XWayland/Electron on NVIDIA 580.
2. **GBM Modifier Fallback**: `GM107` can reject specific `DRM_FORMAT_MOD_NVIDIA_16BX2_BLOCK_*` vs linear combinations; on GBM surface/bo failure, fall back cleanly to `DRM_FORMAT_MOD_INVALID` so the driver chooses a valid layout.
3. **No Per-Frame `GL_TIMESTAMP` Queries**: Known NVIDIA proprietary driver quirk can grow internal timestamp arrays over long sessions; avoid per-frame GL timestamp queries in hot render loops and verify RSS/VRAM stability in 1-hour soak tests.
4. **Hardware Cursor `64×64` Alignment + Software Fallback**: Atomic KMS commits on NVIDIA return `EINVAL` for non-`64×64` or awkwardly offset hardware cursor planes; pad DRM cursor buffers to `64×64` and fall back seamlessly to GLES-composited cursor on commit error.
5. **Non-Blocking VT Switching (`libseat` / `systemd-logind`)**: Always honor `PauseDevice` (drop/pause DRM submissions) and `ResumeDevice` (re-enable connectors and trigger redraw) so `Ctrl+Alt+F2`/`F3` or switching back to GDM never deadlocks DRM Master.
6. **NVIDIA KMS Screen Capture (`kmsgrab`)**: Bare-metal `ffmpeg -f kmsgrab` requires hardware Vulkan dmabuf detiling (`-init_hw_device vulkan ... -vf hwmap=derive_device=vulkan,hwdownload,format=bgr0`) to untile NVIDIA `16Bx2` scanout buffers cleanly; `scripts/dwm_ops.ps1` handles this automatically.
7. **Scanout Format `[Xrgb8888, Argb8888]`**: Always prefer `Xrgb8888` over `Argb8888` in `DrmCompositor::new` (matching Mutter/KWin/Sway); preferring `Argb8888` breaks `ffmpeg kmsgrab` `bgr0` capture.
8. **Nested Winit `egl-wayland` FBO Quirk**: On NVIDIA `libnvidia-egl-wayland.so`, binding offscreen `GlesTargetInternal::Texture` (`eglMakeCurrent(EGL_NO_SURFACE)`) on the same `EGLContext` unlatches `wl_egl_window` backbuffers. Keep `enable_fbo_blur = true` on DRM/KMS (`Dmabuf` targets) and use the pixel glass fallback (`enable_fbo_blur = false`) on Nested Winit.
9. **Smithay 0.7 Shader / XWayland / GObject Invariants**:
   - Custom GLES texture shaders must start with `#version 100` and include `//_DEFINES_` (trailing underscore).
   - `X11Surface::is_decorated()` returns `true` when the client draws CSD, so SSD check is `!is_override_redirect() && !is_decorated()`; check `XWaylandClientData` before `AeroClientState` in `client_compositor_state()`.
   - Dynamically loaded `libcairo`/`libpangocairo`/`libgobject` must be `OnceLock` + `std::mem::forget(lib)` (never `dlclose` GObject).
   - Bare-metal `tty3` KMS runs from SSH must spawn via PID-1 `systemd-run --property=TTYPath=/dev/tty3 --property=StandardInput=tty-force --setenv=XDG_SEAT=seat0 --setenv=XDG_VTNR=3 /usr/sbin/runuser -l <user> -c ...` (no `PAMName=` on `systemd-run`) so `libseat` acquires DRM Master without disturbing `tty2` GNOME.
