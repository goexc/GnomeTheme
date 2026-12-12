---
name: aero7-shell-extension
description: >-
  Develop and debug the Aero7 Glass GNOME Shell 47-49 extension (src/extension/):
  GJS ESM modules, Clutter-17/Cogl-17 GLSL frosted-glass shaders, Shell.BlurEffect,
  Taskbar/Start Menu/Desktop Icons/Flip 3D/Aero Peek/Window Glass, prefs.js, and GSettings.
  Do NOT use for standalone GTK4 apps, GTK/GDM CSS themes, or potplayer-linux.
---

# Aero7 GNOME Shell 47–49 Extension

Targets **AlmaLinux 10.3** (`GNOME Shell 49.5`, `Mutter 49.4`, `Clutter-17`, `Cogl-17`, `GJS ESM`).
UUID: `aero7-glass@aero7-theme` | Schema: `org.gnome.shell.extensions.aero7-glass`.

## Token-Saving Workflow

1. **Outline before reading large modules**: `desktopIcons.js` (~1.8k L), `taskbar.js` (~1.7k L), `startMenu.js` (~1.5k L), and `i18n.js` (~1k L) must be indexed first instead of read end-to-end:
   ```powershell
   python .agents/skills/aero7-shell-extension/scripts/js_outline.py src/extension/modules/taskbar.js --filter "clock|orb"
   ```
   Then call `read_file` with exact `StartLine`/`EndLine`.
2. **Consult references only when needed**:
   - Module responsibilities, GSettings keys, and `windowGlass.js` coupling: [module-map.md](./references/module-map.md)
   - Clutter-17 / Cogl-17 / Mutter 49 shader, blur, and memory-leak gotchas: [gnome49-gotchas.md](./references/gnome49-gotchas.md)
3. **Validate locally before deploying**:
   ```powershell
   python .agents/skills/aero7-shell-extension/scripts/js_outline.py --check
   ```
   Then hand off to `aero7-deploy-verify` (`sync -Target extension` + `logs`).

## Non-Negotiable Invariants

- **GNOME 49 Shader & Blur Safety**:
  - Resolve shader type defensively: `Cogl.ShaderType?.FRAGMENT ?? Clutter.ShaderType?.FRAGMENT_SHADER ?? 1`.
  - Reuse module-level `GObject.Value` containers for per-frame shader uniforms (zero per-frame GC pressure).
  - Keep `Shell.BlurEffect` scoped to Shell surfaces and 48px/82px window headerbars (`windowGlass.js`), never behind opaque full-window interiors.
- **Zero Signal / Actor Leaks**:
  - Every `connect()`, `Main.wm.addKeybinding()`, timeout, and actor created in `enable()` MUST be disconnected/destroyed in reverse dependency order in `disable()`.
  - `windowGlass.js` MUST hide/clean up blur actors on Overview, Fullscreen, Minimize, and Window Destroy.
- **Cross-Subsystem Contracts**:
  - `HEADER_BAND_HEIGHT` (48px), `EXTENDED_HEADER_BAND_HEIGHT` (82px), `GTK_ALLOW_RE`, `EXTENDED_HEADER_RE`, and `DESKTOP_EXCLUDE_RE` in `windowGlass.js` MUST stay aligned with `src/themes/gtk-4.0/gtk.css.tmpl` and every GTK4 app's `APP_ID`.
  - Any new key in `schemas/org.gnome.shell.extensions.aero7-glass.gschema.xml` requires matching UI wiring in `prefs.js` and `glib-compile-schemas` during build/sync.
  - Any new UI string MUST be added to `modules/i18n.js` for all 5 languages (`en`, `zh-CN`, `zh-TW`, `ja`, `ko`).
- **Aesthetic Fidelity**: Authentic **Windows 7 Aero Glass** skeuomorphism (high-gloss horizon, 1px dark outer + 1px bright white inner bevel). Do NOT apply modern flat web/Material styles.
