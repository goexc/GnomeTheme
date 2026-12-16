# `aero7-dwm` — Windows 7 DWM-Inspired Wayland Compositor (`v1.0.0` · Milestone GA)

> Official dual-session Windows 7 DWM Wayland compositor built on **Smithay 0.7.0 (Rust)** for AlmaLinux 10 + NVIDIA GTX 750 Ti (`580+`), governed by [ADR-0004](../docs/adr/0004-aero7-dwm-dual-session-and-protocol-bridge.md) (L13–L16, Scheme I In-Compositor Modular Rust Shell) and tracked in [ROADMAP.md](ROADMAP.md).

## Workspace Topology (`v1.0.0` GA)

- `crates/aero7-dwm-protocol/` — Shared `wayland-scanner` server & client bindings for `protocols/aero_dwm_v1.xml`, `ExtendedFrameMargins`, `AeroWindowFlags`, and ARGB colorization helpers.
- `crates/aero7-dwm/` — Modular Rust compositor & companion binaries (`0 .unwrap()`, `80/80` tests, `0` warnings):
  - `backend/` (`udev.rs`, `winit.rs`): Bare-metal DRM/KMS (`Xrgb8888`, Scale `1.0` @ `2560×1440 @ 74.6Hz`, `linux-drm-syncobj-v1` Explicit Sync, event-driven idle GPU skip achieving **`0% GPU / P8 / 233 MiB VRAM`**, plus **`ALLOW_PRIMARY_PLANE_SCANOUT` Fullscreen Direct Scanout** with automatic fallback) & Nested Winit dev backend.
  - `wm/` (`mod.rs`, `focus.rs`, `layout.rs`, `snap.rs`): Focus & `always_on_top` Z-order, True Fullscreen & Direct Scanout eligibility guard, Cascade / Stacked / Side-by-Side window arrangement, `Win+P` projection modes, Aero Shake (`Win+Home`), Aero Snap, `unconstrain_popup`, `DamageController`, and `SessionLockRuntime`.
  - `protocols/` (`aero_dwm.rs`, `handlers.rs`, `portal_ipc.rs`): Custom `aero_dwm_v1` with `<16ms` live colorization broadcast, **28 live Wayland globals** including `zwp-input-method-manager-v2` + `zwp-text-input-manager-v3` (Fcitx5/IBus Chinese IME popups), `zxdg-exporter-v2` / `zxdg-importer-v2` (`xdg-foreign-v2`), Wayland DnD drag icons & bidirectional X11 Clipboard/Primary sync, `ext-session-lock-v1`, `ext-idle-notify-v1`, `zwp-pointer-constraints-v1`, `zwp-relative-pointer-v1`, `wp-fractional-scale-v1` (`1.0x`), `zwlr-layer-shell-v1`, `xdg-activation-v1`, `wp-viewporter`, `wp-single-pixel-buffer-v1`, plus `$XDG_RUNTIME_DIR/aero7-dwm-portal.sock` IPC.
  - `render/` (`mod.rs`, `shell_pass.rs`, `blur.rs`, `capture.rs`, `shaders.rs`, `anim.rs`, `title_text.rs`, `wallpaper.rs`): On-demand GLES 3.2 `ExportMem::copy_texture` lossless GPU frame readback (`0 KiB` leak across consecutive captures), real PNG/JPG/BYOA wallpaper GPU texture loader (`OnceLock` `libgdk_pixbuf-2.0.so.0` + slideshow), bottom-to-top 3-pass Dual-Kawase FBO frosted glass, Aero Peek wireframe mode, 64-window LRU thumbnail cache, and hardware 3D Flip 3D.
  - `shell/` (`mod.rs`, `cairo_util.rs`, `desktop.rs`, `taskbar_state.rs`, `superbar.rs`, `start_menu.rs`, `switchers.rs`, `flyouts.rs`, `dbus_bridge.rs`, `wgestures_ipc.rs`, `i18n.rs`, `settings.rs`):
    - **Complete Win7 Superbar**: 3 combine modes, M17.3 pinned tiles, 2/3-layer stacked tiles, drag-to-reorder, progress & attention flash, Multi-Window Aero Peek thumbnail bar (live GPU previews + crimson `×` + MPRIS controls + wireframe hover), right-click Jump List (`recently-used.xbel`) & Taskbar Context Menu, auto-hide, 38px small icons, Bottom/Top edge docking.
    - **Complete 2-Column 5-Language Start Menu**: XDG `.desktop` scanner, live interactive search, collapsible `All Programs` category tree, 73px crystal avatar (`~/.face`), split Shutdown button & Power submenu.
    - **Classic 2D `Alt+Tab` & 1:1 `Win+P`**: Live GPU thumbnail 2D frosted glass `Alt+Tab` switcher and `882×186` 4-card projection mode flyout.
    - **System Tray & 4 Frosted Glass Flyouts + Balloon Toasts**: Volume Mixer (`wpctl`), Network (`nmcli`), Clock & Calendar (live analog dial + interactive monthly calendar), Action Center / Power (`upower`/sysfs), SNI Tray Overflow, and Win7 pale-cream balloon toasts.
    - **WGestures IPC**: Native Frozen Contract 2 Unix socket (`$XDG_RUNTIME_DIR/aero7-dwm-wgestures.sock`) with 75Hz trail overlay rendering.
  - `bin/aero7_dwm_lock.rs` (`aero7-dwm-lock`): Native `ext-session-lock-v1` + `libpam.so.0` Win7 Ultimate SP1 LogonUI lock screen client.
  - `bin/aero7_dwm_demo.rs` (`aero7-dwm-demo`): Native `aero_dwm_v1` companion client.
- `scripts/aero7-dwm-dbus-bridge.py` (`aero7-dwm-dbus-bridge`): Zero-pip Python 3 + `Gio` helper hosting `org.kde.StatusNotifierWatcher`, `org.freedesktop.Notifications` (strictly `BusNameOwnerFlags.NONE`), MPRIS, `wpctl`, `nmcli`, `upower`, and `canberra-gtk-play`.
- `scripts/xdg-desktop-portal-aero7.py` (`xdg-desktop-portal-aero7`) + `packaging/{aero7.portal,aero7dwm-portals.conf,org.freedesktop.impl.portal.desktop.aero7.service}`: Zero-pip `org.freedesktop.impl.portal.desktop.aero7` backend implementing `Screenshot`, `PickColor`, `ScreenCast`, GTK4 `FileChooser`, and live `Settings` (with pure-Python lossless PNG encoder; delegates other portals to `gtk`, zero impact on GNOME).
- `scripts/soak_test.sh` (`aero7-dwm-soak`): Reusable bare-metal endurance & leak-detection harness (`samples.csv` + `summary.json`, RSS drift / VRAM / crash / protected-service gates, guaranteed `chvt` VT recovery).
- `packaging/aero7-dwm-session` & `packaging/aero7-dwm.desktop`: GDM coexistence session wrapper syncing `systemd --user` / D-Bus, Wayland IME (`fcitx5` / `ibus-daemon`), Polkit agent, and `Aero7-Sounds`.
- `../packaging/aero7-dwm.spec` & `../docs/RELEASE_NOTES_aero7_dwm_v1.0.md`: Native EL10/Fedora RPM spec (`rpmspec` verified) and GA release notes; install/rollback symmetrically via `sudo bash src/scripts/install.sh --user "$USER" --with-aero7-dwm` / `sudo bash src/scripts/uninstall.sh --user "$USER" --remove-aero7-dwm`.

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
- `Super + F11` / `Alt + Return`: Toggle True Borderless **Fullscreen Direct Scanout** (`ALLOW_PRIMARY_PLANE_SCANOUT`)
- `Alt + F4` / `Super + Return` / `Ctrl + Alt + BackSpace`: Close window / Terminal (`ptyxis`) / Emergency exit
