# `aero7-dwm` — Windows 7 DWM-Inspired Wayland Compositor (`v0.5.0` · Milestone Beta Complete)

> Official dual-session Windows 7 DWM Wayland compositor built on **Smithay 0.7.0 (Rust)** for AlmaLinux 10 + NVIDIA GTX 750 Ti (`580+`), governed by [ADR-0004](../docs/adr/0004-aero7-dwm-dual-session-and-protocol-bridge.md) (L13–L16, Scheme I In-Compositor Modular Rust Shell) and tracked in [ROADMAP.md](ROADMAP.md).

## Workspace Topology (`v0.5.0`)

- `crates/aero7-dwm-protocol/` — Shared `wayland-scanner` server & client bindings for `protocols/aero_dwm_v1.xml`, `ExtendedFrameMargins`, `AeroWindowFlags`, and ARGB colorization helpers.
- `crates/aero7-dwm/` — Modular Rust compositor & companion binaries (`0 .unwrap()`, `76/76` tests, `0` warnings):
  - `backend/` (`udev.rs`, `winit.rs`): Bare-metal DRM/KMS (`Xrgb8888`, Scale `1.0` @ `2560×1440 @ 74.6Hz`, `linux-drm-syncobj-v1` Explicit Sync, event-driven idle GPU skip achieving **`0% GPU / P8 / 233 MiB VRAM`**) & Nested Winit dev backend.
  - `wm/` (`mod.rs`, `focus.rs`, `layout.rs`, `snap.rs`): Focus & `always_on_top` Z-order, Cascade / Stacked / Side-by-Side window arrangement, `Win+P` projection modes, Aero Shake (`Win+Home`), Aero Snap, `unconstrain_popup`, `DamageController`, and `SessionLockRuntime`.
  - `protocols/` (`aero_dwm.rs`, `handlers.rs`): Custom `aero_dwm_v1` with `<16ms` live colorization broadcast, plus `ext-session-lock-v1`, `ext-idle-notify-v1`, `zwp-pointer-constraints-v1`, `zwp-relative-pointer-v1`, `wp-fractional-scale-v1` (`1.0x`), `zwp-text-input-v3`, `zwlr-layer-shell-v1`, `xdg-activation-v1`, `zwp-primary-selection-v1`, `wp-viewporter`, `wp-single-pixel-buffer-v1`.
  - `render/` (`mod.rs`, `shell_pass.rs`, `blur.rs`, `shaders.rs`, `anim.rs`, `title_text.rs`, `wallpaper.rs`): Real PNG/JPG/BYOA wallpaper GPU texture loader (`OnceLock` `libgdk_pixbuf-2.0.so.0` + slideshow), bottom-to-top 3-pass Dual-Kawase FBO frosted glass, Aero Peek wireframe mode, 64-window LRU thumbnail cache, and hardware 3D Flip 3D.
  - `shell/` (`mod.rs`, `cairo_util.rs`, `desktop.rs`, `taskbar_state.rs`, `superbar.rs`, `start_menu.rs`, `switchers.rs`, `flyouts.rs`, `dbus_bridge.rs`, `wgestures_ipc.rs`, `i18n.rs`, `settings.rs`):
    - **Complete Win7 Superbar**: 3 combine modes, M17.3 pinned tiles, 2/3-layer stacked tiles, drag-to-reorder, progress & attention flash, Multi-Window Aero Peek thumbnail bar (live GPU previews + crimson `×` + MPRIS controls + wireframe hover), right-click Jump List (`recently-used.xbel`) & Taskbar Context Menu, auto-hide, 38px small icons, Bottom/Top edge docking.
    - **Complete 2-Column 5-Language Start Menu**: XDG `.desktop` scanner, live interactive search, collapsible `All Programs` category tree, 73px crystal avatar (`~/.face`), split Shutdown button & Power submenu.
    - **Classic 2D `Alt+Tab` & 1:1 `Win+P`**: Live GPU thumbnail 2D frosted glass `Alt+Tab` switcher and `882×186` 4-card projection mode flyout.
    - **System Tray & 4 Frosted Glass Flyouts + Balloon Toasts**: Volume Mixer (`wpctl`), Network (`nmcli`), Clock & Calendar (live analog dial + interactive monthly calendar), Action Center / Power (`upower`/sysfs), SNI Tray Overflow, and Win7 pale-cream balloon toasts.
    - **WGestures IPC**: Native Frozen Contract 2 Unix socket (`$XDG_RUNTIME_DIR/aero7-dwm-wgestures.sock`) with 75Hz trail overlay rendering.
  - `bin/aero7_dwm_lock.rs` (`aero7-dwm-lock`): Native `ext-session-lock-v1` + `libpam.so.0` Win7 Ultimate SP1 LogonUI lock screen client.
  - `bin/aero7_dwm_demo.rs` (`aero7-dwm-demo`): Native `aero_dwm_v1` companion client.
- `scripts/aero7-dwm-dbus-bridge.py` (`aero7-dwm-dbus-bridge`): Zero-pip Python 3 + `Gio` helper hosting `org.kde.StatusNotifierWatcher`, `org.freedesktop.Notifications` (strictly `BusNameOwnerFlags.NONE`), MPRIS, `wpctl`, `nmcli`, `upower`, and `canberra-gtk-play`.
- `packaging/aero7-dwm-session` & `packaging/aero7-dwm.desktop`: GDM coexistence session wrapper syncing `systemd --user` / D-Bus, Polkit agent, and `Aero7-Sounds`.

## Keybindings

- `Alt + Tab` / `Alt + Shift + Tab`: Classic 2D Frosted Glass **Alt+Tab** live thumbnail switcher
- `Super + Tab` / `Super + Ctrl + Tab`: True hardware 3D Perspective **Flip 3D**
- `Super + P`: 1:1 4-card Frosted Glass **Projection Mode** switcher
- `Super + S` (or Start Orb): 5-Language 2-Column **Start Menu** (type immediately to search `.desktop` apps)
- `Super + 1..9`: Focus / cycle / launch Superbar slot `1..9`
- `Super + Left / Right / Up / Down`: **Aero Snap** / Maximize / 2-Stage Restore or Minimize
- `Super + Home`: **Aero Shake** (minimize/restore all background windows)
- `Super + Space`: Hold for **Aero Peek** desktop wireframe preview
- `Super + D` / `Super + M` / `Super + Shift + M`: Show Desktop / Minimize All / Restore Minimized
- `Super + E` / `Super + R` / `Super + L` / `Super + Pause`: Explorer / Run / **Win7 LogonUI Lock (`ext-session-lock-v1`)** / System Properties
- `Alt + F4` / `Super + Return` / `Ctrl + Alt + BackSpace`: Close window / Terminal (`ptyxis`) / Emergency exit
