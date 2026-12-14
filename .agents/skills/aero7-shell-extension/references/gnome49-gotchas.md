# GNOME Shell 47–49 (Clutter-17 / Cogl-17 / Mutter 49) Gotchas

## 1. Shader & Uniform Safety (`glassShader.js`)

- **Shader Type Enum Drift**: Across GNOME 47 → 49 (`Cogl-17`), `Clutter.ShaderType.FRAGMENT_SHADER` moved/changed. Always use:
  ```js
  const fragType = Cogl.ShaderType?.FRAGMENT ?? Clutter.ShaderType?.FRAGMENT_SHADER ?? 1;
  ```
- **Zero Per-Frame `GObject.Value` Allocations**: Never construct `new GObject.Value()` inside paint/move/hover callbacks. Reuse a module-level pre-initialized `_floatGVal` (`GObject.TYPE_FLOAT`) via `setFloatUniform()`.
- **Single-Pass Blur + Sheen Composition**: Attach `AeroGlassShaderEffect` directly after `Shell.BlurEffect(BACKGROUND)` on the same actor whenever possible to avoid a redundant full-size sheen actor and second offscreen FBO.
- **Screen-Space Parallax**: `AeroWindowGlassShaderEffect` anchors diagonal white glass specular streaks to monitor coordinates (`_screenW`, `_screenH` from `Main.layoutManager.primaryMonitor`), so always update cached screen size on monitor changes.

## 2. Window Blur Fill-Rate & Lifecycle (`windowGlass.js`)

- Never blur behind full-window opaque interiors — keep `Shell.BlurEffect` strictly restricted to the per-monitor `displayMetrics.js` top headerbar band (under ADR-0003 default `ui-scale-factor=1.25` on `100% (1.0×)` integer Wayland scale: **`36px` classic Aero7 / `53px` standard GTK / `80px` extended** for Explorer & Control Panel matching their `75px` `.aero7-titlebar`) and lightweight CSS-only **`7px` glass bezels (`9px` total frame)** for sides/bottom.
- Always hide/suspend glass actors during:
  - `Main.overview` showing/shown
  - Lock screen shield active
  - Window fullscreen, minimized, off-workspace, or shaded
  - Window unmanage / actor destroy
- Always hard-exclude `potplayer-linux` (`REDLINE_EXCLUDE_RE`), floating overlays (`aero7-gadget-float`, `aero7-crop-overlay`), and desktop windows via `DESKTOP_EXCLUDE_RE`.

## 3. Flip 3D, `Alt+Tab` & Keybindings (`flip3d.js`, `altTabSwitcher.js`, `desktopMode.js`)

- On GNOME 49 Wayland, `Alt+Tab` (`switch-applications`) drives the classic 2D Aero Glass switcher (`altTabSwitcher.js`) while `Super+Tab` is dedicated to Aero7 Flip 3D (`flip3d.js`; `install.sh` configures `org.gnome.desktop.wm.keybindings`).
- GNOME 49 removed `Clutter.Point` — always use `Graphene.Point` for pivot points and 3D transforms.
- Always guard `Clutter.Clone` source validity before animating/destroying (`source && !source.is_finalized?.()`), and clean up modal grabs (`Main.popModal`) in both normal close and `destroy()` paths so a shell crash never traps keyboard/pointer input.

## 4. Dual-Context `i18n.js` Rule

- `modules/i18n.js` is imported by **both** GNOME Shell runtime (`St`/`Clutter` context) and `prefs.js` (GTK4 / Libadwaita process).
- Keep `modules/i18n.js` strictly **GLib-only** (`import GLib from 'gi://GLib'`). Importing `St`, `Shell`, `Meta`, or `Gtk` inside `i18n.js` breaks one of the two processes immediately.

## 5. Wayland Extension Reload Reality

- On Wayland, GNOME Shell caches ES modules per shell process; `gnome-extensions disable/enable` reloads hooks/CSS/schemas, but updated `.js` module code often requires a session re-login (or nested `dbus-run-session gnome-shell --nested --wayland` test) to pick up fresh ES module graphs.
- Always inspect live JS errors via `aero7-deploy-verify`'s `remote_ops.ps1 -Action logs`.

## 6. ADR-0003 (L10–L12) Integer 100% Scaling & Pure `9pt` Anti-Double-Scaling Rule

*Supersedes historical Wave 12 Phase 1 ADR-0002 Option A (`taskbar-height=40`, `ui-scale-factor=1.00`, Wayland `125%` fractional scaling via `scale-monitor-framebuffer`).*

- **100% Integer Compositor Lock (L10/L11)**: `scale-monitor-framebuffer` stays disabled so Wayland runs at **`100% (1.0×)`** integer physical scale. `displayMetrics.js` Path 2 honors explicit `ui-scale-factor` (default **`1.25`** = Win7 125% UI baseline, `taskbar-height=50`; optional `1.00` for compact 1080p), while Path 1 keeps `density = 1.00` as an anti-double-scaling guard on `2.0×` integer 4K HiDPI displays.
- **Pure `9pt` CSS Font-Size Rule (L12)**: Never multiply CSS `font-size` inside `stylesheet.css` `-125` classes — `-125` classes adjust only container padding, spacing, and shadows. Text size is independently governed by `org.gnome.desktop.interface text-scaling-factor` across **5 curated integer-DPI / integer-pixel presets** (`100%/12px`, `117%/14px`, **`125%/15px` [2K recommended]**, `133%/16px`, `150%/18px`) paired with BYOA `Segoe UI` + `Microsoft YaHei` + `Consolas` + `65-aero7-win7-fonts.conf` + FreeType v40.
