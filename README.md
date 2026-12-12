# Aero7 Glass Suite for AlmaLinux 10 (GNOME 47–49)

An open-source, 100% clean-room translucent Aero Glass desktop theme suite and dedicated GNOME Shell compositor extension engineered for **AlmaLinux 10.3** (`GNOME Shell 49.5`, `Mutter 49.4`, `GTK 4.16`, `libadwaita 1.6`, `GTK 3.24`, `GDM 47`).

> **规划与协作文档**：完整现状盘点、最终开发目标与分阶段里程碑见 [ROADMAP.md](ROADMAP.md)；架构原则、不可违反红线与多会话并行防偏移协议见 [docs/DEVELOPMENT_CHARTER.md](docs/DEVELOPMENT_CHARTER.md)。

## Implemented Features (v0.2 Ultra)

### 1. Dedicated GNOME Shell Extension (`aero7-glass@aero7-theme`)
- **Shell-Level True Frosted Glass + Cogl GLSL Shader**: Real-time `Shell.BlurEffect(BACKGROUND)` combined with a custom GLSL fragment shader rendering glass colorization, glossy upper-half refraction split, diagonal glass specular streaks, and 1px specular bevel rim.
- **Phase 2 Window-Level Real-Time Blur & Screen-Space Parallax Reflections**: Headerbar-scoped (42px) Mutter `Shell.BlurEffect` + SDF rounded-corner GLSL shader (`AeroWindowGlassShaderEffect`) synced strictly to `Meta.Window.get_frame_rect()`. Diagonal white glass streaks stay anchored in screen space as you drag windows across the desktop, with automatic pale unfocused glass transitions, Overview/Fullscreen/Minimize cleanup, and low GPU fill-rate cost.
- **40px Bottom Glass Superbar**:
  - 3-state luminous crystal glass Start Orb
  - Quick Launch **Flip 3D** trigger button
  - Running & pinned app glass buttons with stacked multi-window indicators and **Hot-Track Icon-Color Radial Glow** following cursor X position
  - Right-click **Frosted Glass Jump Lists** (open windows, open new window, pin/unpin taskbar, close all)
  - Classic 2-line taskbar clock opening a **Live Cairo Aero Glass Analog Clock + Interactive Monthly Calendar Flyout**
  - Tray Glass Colorization quick switcher (6 presets live-updating Shell + all open window titlebars simultaneously)
  - Far-right **Show Desktop Aero Peek glass strip**
- **2-Column Glass Start Menu**: White program list + All Programs toggle + live search; translucent dark glass right column with **dynamic hover-morphing glass showcase icon** and `Shut down | ▸` split power flyout.
- **Dynamic Aero Window Effects**:
  - **Flip 3D (`Super+Tab`)**: 3D Y-axis cascading live `Clutter.Clone` window flipper with keyboard & scroll-wheel navigation
  - **Aero Peek**: Live `Clutter.Clone` thumbnail previews on hover + translucent glass wireframes for desktop peeking
  - **Aero Shake**: Horizontal drag wiggle to minimize/restore background windows
  - **Aero Snap**: Translucent glass tiling preview with expanding ripple pulse
  - Subtle Aero scale-fade open transitions + crisp Lock Screen glass styling
  - Full GTK4 / Libadwaita Preferences UI (`gnome-extensions prefs aero7-glass@aero7-theme`)

### 2. Application, Shell & GDM Themes
- **GTK4 + Libadwaita 1.6 (`~/.config/gtk-4.0/gtk.css`) & GTK3**: 42px alpha-translucent glass headerbar cutout (paired with Mutter real-time blur while keeping all window body panes 100% opaque), glowing 3-button glass captions (`— □ ×` with ruby-red close glow and cyan min/max glow), icy Nautilus Explorer sidebar & pathbar, and `@keyframes` glossy green animated progress bars.
- **GNOME Shell Theme (`Aero7-Glass`)** & **GDM Login Screen Overlay** (with immutable stock `.aero7-backup` and byte-for-byte rollback).

### 3. 100% Original Procedural Assets + Legal BYOA Hook
- 50+ skeuomorphic Aero Glass SVG icons (places, devices, apps, mimetypes, dialog orbs, caption glyphs; inherits `Adwaita`)
- Studio-grade `2560×1440` aurora glass desktop & logon wallpapers
- Pure-Python binary **XCursor** theme (`Aero7-Cursors`) featuring a **12-frame animated glowing turquoise Aero loading ring**
- Optional `src/tools/byoa_local_override.py` hook to overlay personal local assets from gitignored `local-assets/` without polluting the open-source repository.

## Build, Install & Rollback

```bash
# Build all compiled themes, schemas, SVG icons, wallpapers, and XCursors into dist/
python3 src/scripts/build.py

# Install user desktop suite on AlmaLinux 10
bash dist/install.sh

# Install with GDM login screen glass overlay (creates immutable backup automatically)
sudo bash dist/install.sh --user <desktop-user> --with-gdm

# Full clean rollback to AlmaLinux defaults (including GDM restore)
sudo bash dist/uninstall.sh --user <desktop-user> --restore-gdm
```
