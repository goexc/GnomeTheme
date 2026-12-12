# Aero7 GNOME Shell Extension Module & Schema Map

## 1. Entry & Coordinator (`src/extension/`)

- `extension.js`: Lifecycle coordinator (`enable()` / `disable()`). Instantiates modules, wires `this._settings.connect('changed', ...)` broadcast to all managers, and destroys in strict reverse order.
- `prefs.js` (~550L): GTK4 / Libadwaita 1.6 Preferences UI (`gnome-extensions prefs aero7-glass@aero7-theme`), sharing `modules/i18n.js` (GLib-only imports).
- `stylesheet.css` (~973L): Shell St widget styles (Superbar, Start Menu, Jump Lists, Clock/Calendar flyout, Aero Peek tooltips, Flip 3D labels, Desktop Icons).
- `schemas/org.gnome.shell.extensions.aero7-glass.gschema.xml`: Single GSettings schema (`org.gnome.shell.extensions.aero7-glass`, path `/org/gnome/shell/extensions/aero7-glass/`).

## 2. Submodules (`src/extension/modules/`)

| Module | Approx LOC | Responsibility |
| :--- | ---: | :--- |
| `glassShader.js` | ~769 | `AeroGlassShaderEffect` (Shell surfaces) + `AeroWindowGlassShaderEffect` (Phase 2 window headerbar parallax SDF shader), `Shell.BlurEffect` wrappers, `hexToRgbNormalized()`, `rgbToCss()` |
| `windowGlass.js` | ~532 | Phase 2 headerbar-scoped real-time blur (48px normal / 82px extended) + 6px CSS bezels synced to `Meta.Window.get_frame_rect()` |
| `taskbar.js` | ~1,725 | Bottom Glass Superbar, 3-state Start Orb, Flip 3D trigger, Hot-Track cursor radial glow, right-click Jump Lists, 2-line clock + Cairo analog clock & calendar flyout, tray glass color presets, Show Desktop Aero Peek strip |
| `startMenu.js` | ~1,526 | 2-column Glass Start Menu (white program list, All Programs toggle, live search; translucent dark glass right column with hover-morphing icon + `Shut down \| ▸` split power flyout) |
| `desktopIcons.js` | ~2,034 | Native draggable Win7 desktop icons, grid alignment, auto-arrange, virtual icons (Computer, Home, Trash, Control Panel), replaces stock `desktop-icons` extension |
| `aeroPeek.js` | ~393 | Hover live `Clutter.Clone` thumbnail previews + Show Desktop glass wireframes |
| `flip3d.js` | ~370 | `Super+Tab` 3D Y-axis cascading live `Clutter.Clone` window switcher (keyboard + scroll wheel) |
| `desktopMode.js` | ~289 | Skip startup Overview, hide stock GNOME Dash, bind `Super` key to toggle Aero7 Start Menu, shortcuts (`Ctrl+Shift+Esc`, `Super+R`, `Super+E`) |
| `aeroEffects.js` | ~220 | Aero Shake (horizontal drag wiggle minimize/restore), Aero Snap glass tiling ripple, scale-fade window transitions |
| `lockScreenStyle.js` | ~64 | Crisp glass styling hooks for Lock Screen shield |
| `i18n.js` | ~986 | Pure-GLib 5-language (`en`, `zh-CN`, `zh-TW`, `ja`, `ko` + `auto`) dictionary shared by Shell runtime and GTK4 `prefs.js` |

## 3. `windowGlass.js` Coupling Rules

- `GTK_ALLOW_RE = /(org\.aero7\.|aero7|org\.gnome\.|nautilus|ptyxis|gnome-|gedit|evince|loupe|eog|gjs|gtk|tweaks|extensions|calculator|settings)/i`
- `DESKTOP_EXCLUDE_RE = /(desktop-icons|desktopwindow|ding|nemo-desktop|conky|aero7-gadget-float|aero7-crop-overlay)/i`
- `EXTENDED_HEADER_RE = /(org\.aero7\.Explorer|aero7_explorer|org\.aero7\.ControlPanel|aero7_control_panel)/i`
- `HEADER_BAND_HEIGHT = 48` | `EXTENDED_HEADER_BAND_HEIGHT = 82` | `BEZEL_THICKNESS = 6`

## 4. GSettings Key Groups (`org.gnome.shell.extensions.aero7-glass`)

- **Shell Glass**: `glass-tint-color` (`#246BB2`), `glass-opacity` (`0.34`), `blur-radius` (`26`), `streak-intensity` (`0.30`), `taskbar-height` (`48`)
- **Window Glass**: `enable-window-glass`, `window-glass-mode` (`gtk-auto|all|off`), `window-blur-radius` (`22`), `window-glass-opacity` (`0.26`)
- **Effects**: `enable-hot-track-glow`, `enable-aero-peek`, `enable-aero-shake`, `enable-aero-snap-ripple`, `enable-window-animations`, `enable-flip3d`, `enable-lockscreen-style`
- **Shortcuts**: `flip3d-shortcut` (`<Super>Tab`), `taskmgr-shortcut` (`<Primary><Shift>Escape`), `run-shortcut` (`<Super>r`), `explorer-shortcut` (`<Super>e`)
- **Desktop / Modes**: `skip-startup-overview`, `hide-gnome-dash`, `super-opens-start-menu`, `enable-desktop-icons`, `desktop-icon-size` (`small|medium|large`), `desktop-align-to-grid`, `desktop-auto-arrange`, `desktop-show-computer|home|trash|control-panel`
- **Language**: `plugin-language`, `theme-language` (`auto|en|zh-CN|zh-TW|ja|ko`)
