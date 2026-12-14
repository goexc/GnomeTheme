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
UUID: `aero7-glass@aero7-theme` | Schema: `org.gnome.shell.extensions.aero7-glass` (48 keys; plus zero-privilege GDM extension `aero7-logon@aero7-theme` sharing `src/logon/`).

## Token-Saving Workflow

1. **Outline before reading large modules**: `startMenu.js` (~3.5k L), `taskbar.js` (~3.2k L), `desktopIcons.js` (~2.5k L), `i18n.js` (~2.0k L), `volumeFlyout.js` (~1.9k L), `windowGlass.js` (~1.7k L), and `networkFlyout.js` (~1.6k L) must be indexed first instead of read end-to-end:
   ```powershell
   python .agents/skills/aero7-shell-extension/scripts/js_outline.py src/extension/modules/taskbar.js --filter "clock|orb"
   ```
   Then call `read_file` with exact `StartLine`/`EndLine`.
2. **Consult references only when needed**:
   - Module responsibilities, GSettings keys, and `windowGlass.js` / `displayMetrics.js` coupling: [module-map.md](./references/module-map.md)
   - Clutter-17 / Cogl-17 / Mutter 49 shader, blur, ADR-0003 scaling, and memory-leak gotchas: [gnome49-gotchas.md](./references/gnome49-gotchas.md)
3. **Validate locally before deploying**:
   ```powershell
   python .agents/skills/aero7-shell-extension/scripts/js_outline.py --check
   ```
   Then hand off to `aero7-deploy-verify` (`sync -Target extension` + `logs`).

## Non-Negotiable Invariants

- **GNOME 49 Shader, API & Blur Safety**:
  - Resolve shader type defensively: `Cogl.ShaderType?.FRAGMENT ?? Clutter.ShaderType?.FRAGMENT_SHADER ?? 1`.
  - Use `Graphene.Point` (GNOME 49 removed `Clutter.Point`).
  - Reuse module-level `GObject.Value` containers for per-frame shader uniforms (zero per-frame GC pressure).
  - Keep `Shell.BlurEffect` scoped to Shell surfaces and per-monitor `displayMetrics.js` window headerbars (`windowGlass.js`: at ADR-0003 default `ui-scale-factor=1.25`, **`36px` classic / `53px` GTK / `80px` extended** + `7px` glass bezel / `9px` total frame), never behind opaque full-window interiors.
- **ADR-0003 (L10–L12) Scaling & Pure `9pt` Typography Contract** *(supersedes historical Wave 12 Phase 1 ADR-0002 Option A `taskbar-height=40` / `ui-scale-factor=1.00` / Wayland 125% fractional scaling)*:
  - Lock Wayland physical monitor scale to **100% (`1.0×`)** integer output (`scale-monitor-framebuffer` disabled).
  - Use **Win7 125% Aero Glass UI geometry** as the `1.0×` logical pixel baseline: `taskbar-height=50` (`start_orb=48px`), `ui-scale-factor=1.25`, `36px` classic / `75px` extended titlebar (`80px` blur band), `34/34/56×24px` caption buttons, `9px` total bezel (`7px` glass padding). (`1920×1080` users may optionally set `ui-scale-factor=1.00` + `100%/12px` text size.)
  - **Strict `9pt` Anti-Double-Scaling Rule**: Keep Shell CSS `font-size` at pure 96-DPI `pt` (`9pt` base); `-125` style classes adjust container padding/spacing/shadows ONLY and NEVER multiply `font-size`. Text scaling is decoupled via `org.gnome.desktop.interface text-scaling-factor` across **5 curated integer-DPI / integer-pixel presets** (`100%/12px`, `117%/14px`, **`125%/15px` [2K recommended]**, `133%/16px`, `150%/18px`), paired with BYOA `Segoe UI` + `Microsoft YaHei` + `Consolas` + `65-aero7-win7-fonts.conf` + FreeType v40.
- **Zero Signal / Actor Leaks**:
  - Every `connect()`, `Main.wm.addKeybinding()`, timeout, and actor created in `enable()` MUST be disconnected/destroyed in reverse dependency order in `disable()`.
  - `windowGlass.js` MUST hide/clean up blur actors on Overview, Fullscreen, Minimize, Lock Screen, and Window Destroy.
- **Cross-Subsystem Contracts**:
  - `displayMetrics.js` `windowGlass` bands (`classicHeaderHeight=36`, `gtkHeaderHeight=53`, `extendedHeaderHeight=80`, `bezelThickness=7` at `density=1.25`) plus `CLASSIC_AERO7_HEADER_RE`, `GTK_ALLOW_RE`, `EXTENDED_HEADER_RE`, `REDLINE_EXCLUDE_RE`, and `DESKTOP_EXCLUDE_RE` in `windowGlass.js` MUST stay aligned with `tokens/aero7-tokens.json`, `src/themes/gtk-4.0/gtk.css.tmpl`, and every GTK4 app's `APP_ID`.
  - Any new key in `schemas/org.gnome.shell.extensions.aero7-glass.gschema.xml` requires matching UI wiring in `prefs.js` and `glib-compile-schemas` during build/sync.
  - Any new UI string MUST be added to `modules/i18n.js` for all 5 languages (`en`, `zh-CN`, `zh-TW`, `ja`, `ko`).
- **Aesthetic Fidelity**: Authentic **Windows 7 Aero Glass** skeuomorphism (high-gloss horizon, 1px dark outer + 1px bright white inner bevel). Do NOT apply modern flat web/Material styles.
