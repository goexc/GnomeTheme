# Aero7 GNOME Shell Extension Module & Schema Map

> **Baseline**: GNOME Shell 47–49 ESM architecture + **ADR-0003 (L10–L12)** (`100% (1.0×)` integer Wayland physical scale with `scale-monitor-framebuffer` disabled, Win7 125% UI geometry baseline at `taskbar-height=50` & `ui-scale-factor=1.25`, pure `9pt` CSS font-size anti-double-scaling rule, decoupled 5-tier crisp text presets `100%/12px`, `117%/14px`, `125%/15px [2K recommended]`, `133%/16px`, `150%/18px`, BYOA `Segoe UI` + `Microsoft YaHei` + `Consolas` + `65-aero7-win7-fonts.conf` + FreeType v40; supersedes historical Wave 12 Phase 1 ADR-0002 Option A).

## 1. Entry & Coordinator (`src/extension/` + shared `src/logon/`)

- `extension.js` (~379L): Lifecycle coordinator (`enable()` / `disable()`). Instantiates all modules, wires selective GSettings change signals, and destroys in strict reverse order.
- `prefs.js` (~1,093L): GTK4 / Libadwaita 1.6 Preferences UI (`gnome-extensions prefs aero7-glass@aero7-theme`), sharing `modules/i18n.js` (GLib-only imports).
- `stylesheet.css` (~2,315L): Shell St widget styles (Superbar, Start Menu, Jump Lists, Clock/Calendar & Tray flyouts, Aero Peek, 2D `Alt+Tab`, Flip 3D, Desktop Icons). Strictly preserves pure `9pt` `font-size` (`-125` classes adjust spacing/shadows only, never `font-size`).
- `schemas/org.gnome.shell.extensions.aero7-glass.gschema.xml` (48 keys): Single GSettings schema (`org.gnome.shell.extensions.aero7-glass`, path `/org/gnome/shell/extensions/aero7-glass/`).
- `src/logon/`: 6-module Win7 LogonUI engine shared between user lock screen (`lockScreenStyle.js`) and the zero-privilege system GDM extension `aero7-logon@aero7-theme`.

## 2. Submodules (`src/extension/modules/` — 17 Core + 6 `shared/`)

| Module | Approx LOC | Responsibility |
| :--- | ---: | :--- |
| `displayMetrics.js` | ~678 | Per-monitor ADR-0003 DPI & multi-monitor layout engine: Path 2 honors explicit `ui-scale-factor` (`1.25` default = Win7 125% UI on `1.0×` integer Wayland; `1.00` optional for compact 1080p); Path 1 guards `density=1.00` on `2.0×` 4K HiDPI |
| `glassShader.js` | ~1,291 | `AeroGlassShaderEffect` (Shell surfaces) + `AeroWindowGlassShaderEffect` (Phase 2 window headerbar parallax SDF shader), `Shell.BlurEffect` wrappers, Hot-Track icon color extraction, `hexToRgbNormalized()`, `rgbToCss()` |
| `windowGlass.js` | ~1,686 | Phase 2 v2 headerbar-scoped real-time blur consuming `displayMetrics.js` bands (`36px` classic / `53px` GTK / `80px` extended + `7px` glass / `9px` total bezel at `1.25`), custom include/exclude engine, non-GTK compatibility & GPU blur unloading |
| `taskbar.js` | ~3,181 | Multi-monitor Glass Superbar (`50px` default), 3-state Start Orb (`48px`), 3 combine modes (`always`/`when-full`/`never`), optional Flip 3D button, Hot-Track glow, Show Desktop Peek strip |
| `startMenu.js` | ~3,505 | 2-column Glass Start Menu, `~/.face` avatar frame, persistent recent apps, 120ms debounced async hybrid search, compact All Programs + Cairo Aero scrollbar, `Shut down \| ▸` split power flyout |
| `desktopIcons.js` | ~2,544 | Async `Gio.File` draggable Win7 desktop icons, grid alignment, auto-arrange, coordinate persistence, rubberband multi-select, 5 virtual icons (Computer, Home, Network, dynamic Trash, Control Panel) + drag-drop |
| `volumeFlyout.js` | ~1,913 | Event-driven `gi://Gvc` native master volume flyout + per-app audio mixer |
| `networkFlyout.js` | ~1,644 | Async NetworkManager D-Bus wired/Wi-Fi flyout |
| `trayExtrasFlyout.js` | ~1,074 | Native SNI pinned & overflow tray bubble + power/battery + IBus IME flyouts |
| `actionCenterFlyout.js` | ~916 | Action Center flag, GNOME notification history & Do Not Disturb toggle |
| `altTabSwitcher.js` | ~1,033 | Classic 2D Aero Glass `Alt+Tab` window switcher with live `Clutter.Clone` thumbnails & Peek preview |
| `aeroPeek.js` | ~875 | Taskbar hover live `Clutter.Clone` thumbnail previews + Show Desktop glass wireframes |
| `flip3d.js` | ~786 | `Super+Tab` 3D Y-axis cascading live `Clutter.Clone` window switcher (`Graphene.Point`) |
| `aeroEffects.js` | ~354 | Aero Shake (horizontal drag wiggle minimize/restore), Aero Snap glass tiling ripple, scale-fade window transitions |
| `desktopMode.js` | ~385 | Skip startup Overview, hide stock GNOME Dash, bind `Super` key to toggle Aero7 Start Menu, shortcuts (`Ctrl+Shift+Esc`, `Super+R`, `Super+E`, desktop `Alt+F4`) |
| `lockScreenStyle.js` | ~67 | Bridges GNOME Lock Screen shield to shared `src/logon/` Win7 LogonUI engine |
| `i18n.js` | ~1,960 | Pure-GLib 5-language (`en`, `zh-CN`, `zh-TW`, `ja`, `ko` + `auto`) dictionary shared by Shell runtime and GTK4 `prefs.js` |
| `shared/*` (6 modules) | ~3,936 | `glassFlyoutBase.js` (201), `processUtils.js` (257), `taskbarClockFlyout.js` (470), `taskbarJumpList.js` (342), `trayPowerIme.js` (1,188), `traySniWatcher.js` (1,478) |

## 3. `windowGlass.js` & `displayMetrics.js` Coupling Rules

- `GTK_ALLOW_RE = /(org\.aero7\.|aero7|org\.gnome\.|nautilus|ptyxis|gnome-|gedit|evince|loupe|eog|gjs|gtk|tweaks|extensions|calculator|settings)/i`
- `REDLINE_EXCLUDE_RE = /(potplayer|org\.potplayer\.linux)/i` *(hard-excluded frameless companion player)*
- `DESKTOP_EXCLUDE_RE = /(desktop-icons|desktopwindow|ding|nemo-desktop|conky|aero7-gadget-float|aero7-crop-overlay|potplayer|org\.potplayer\.linux|picture-in-picture|plank|albert|ulauncher|rofi|wofi|fuzzel|krunner|guake|tilda|yakuake)/i`
- `EXTENDED_HEADER_RE = /(org\.aero7\.Explorer|aero7_explorer|org\.aero7\.ControlPanel|aero7_control_panel)/i`
- `CLASSIC_AERO7_HEADER_RE = /(org\.aero7\.(TaskManager|PhotoViewer|Calculator|Notepad|Run|SnippingTool|Gadgets|Shutdown)|aero7_(taskmgr|photo_viewer|calculator|notepad|run|snipping_tool|gadgets|shutdown))/i`
- **Per-Monitor ADR-0003 Band Geometry (`displayMetrics.js` `windowGlass` at default `ui-scale-factor=1.25` on `1.0×` integer Wayland)**:
  - `classicHeaderHeight = 36px` (`Math.round(28.8 * density)`)
  - `gtkHeaderHeight = 53px` (`Math.round(42.4 * density)`, matching `tokens.metrics.headerbar_cutout_height = 53px`)
  - `extendedHeaderHeight = 80px` (`Math.round(64 * density)`, matching `75px` `.aero7-titlebar` inside `9px` bezel & `tokens.metrics.extended_header_band_height = 80px`)
  - `bezelThickness = 7px` (`Math.round(5.6 * density)`, `9px` total frame with `1px` outer + `1px` client border)

## 4. GSettings Key Groups (`org.gnome.shell.extensions.aero7-glass`, 48 Keys)

- **Shell Glass & ADR-0003 Geometry**: `glass-tint-color` (`#246BB2`), `glass-opacity` (`0.34`), `blur-radius` (`10`), `enable-glass-transparency` (`true`), `streak-intensity` (`0.30`), `taskbar-height` (`50`), `adaptive-dpi-scaling` (`true`), `ui-scale-factor` (`1.25`), `multi-monitor-taskbar-mode` (`primary-only|all-mirrors|per-monitor`), `taskbar-combine-mode` (`always|when-full|never`), `show-taskbar-flip3d-button` (`false`), `pinned-sni-ids` (`[]`)
- **Window Glass**: `enable-window-glass`, `window-glass-mode` (`gtk-auto|all|off`), `window-blur-radius` (`6`), `window-glass-opacity` (`0.26`), `window-glass-include-patterns`, `window-glass-exclude-patterns`, `window-glass-compat-non-gtk`
- **Effects & Switchers**: `enable-hot-track-glow`, `enable-aero-peek`, `enable-aero-shake`, `enable-aero-snap-ripple`, `enable-window-animations`, `enable-flip3d`, `enable-alt-tab-switcher`, `enable-lockscreen-style`, `use-classic-shutdown-dialog`
- **Shortcuts**: `flip3d-shortcut` (`<Super>Tab`), `taskmgr-shortcut` (`<Primary><Shift>Escape`), `run-shortcut` (`<Super>r`), `explorer-shortcut` (`<Super>e`)
- **Desktop / Modes**: `skip-startup-overview`, `hide-gnome-dash`, `super-opens-start-menu`, `enable-desktop-icons`, `desktop-icon-size` (`small|medium|large`), `desktop-align-to-grid`, `desktop-auto-arrange`, `desktop-show-computer|home|network|trash|control-panel`, `desktop-allow-theme-icons`, `desktop-custom-icons`
- **Language**: `plugin-language`, `theme-language` (`auto|en|zh-CN|zh-TW|ja|ko`)
