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

- Never blur behind full-window opaque interiors — keep `Shell.BlurEffect` strictly restricted to the top headerbar band (`48px` default, `82px` for Explorer/ControlPanel) and use lightweight CSS-only 6px bezels for sides/bottom.
- Always hide/suspend glass actors during:
  - `Main.overview` showing/shown
  - Window fullscreen, minimized, or shaded
  - Window unmanage / actor destroy
- Always exclude floating overlays (`aero7-gadget-float`, `aero7-crop-overlay`) and desktop windows via `DESKTOP_EXCLUDE_RE`.

## 3. Flip 3D & Keybindings (`flip3d.js`, `desktopMode.js`)

- On GNOME 49 Wayland, `Alt+Tab` (`switch-applications`) is kept as the 2D switcher while `Super+Tab` is dedicated to Aero7 Flip 3D (`install.sh` configures `org.gnome.desktop.wm.keybindings`).
- Always guard `Clutter.Clone` source validity before animating/destroying (`source && !source.is_finalized?.()`), and clean up modal grabs (`Main.popModal`) in both normal close and `destroy()` paths so a shell crash never traps keyboard/pointer input.

## 4. Dual-Context `i18n.js` Rule

- `modules/i18n.js` is imported by **both** GNOME Shell runtime (`St`/`Clutter` context) and `prefs.js` (GTK4 / Libadwaita process).
- Keep `modules/i18n.js` strictly **GLib-only** (`import GLib from 'gi://GLib'`). Importing `St`, `Shell`, `Meta`, or `Gtk` inside `i18n.js` breaks one of the two processes immediately.

## 5. Wayland Extension Reload Reality

- On Wayland, GNOME Shell caches ES modules per shell process; `gnome-extensions disable/enable` reloads hooks/CSS/schemas, but updated `.js` module code often requires a session re-login (or nested `dbus-run-session gnome-shell --nested --wayland` test) to pick up fresh ES module graphs.
- Always inspect live JS errors via `aero7-deploy-verify`'s `remote_ops.ps1 -Action logs`.
