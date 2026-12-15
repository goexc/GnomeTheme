# Aero7 GNOME Shell Extension Module & Schema Map

> **Baseline**: GNOME Shell 47–49 ESM architecture + **ADR-0003 (L10–L12)** (`100% (1.0×)` integer Wayland physical scale with `scale-monitor-framebuffer` disabled, Win7 125% UI geometry baseline at `taskbar-height=50` & `ui-scale-factor=1.25`, pure `9pt` CSS font-size anti-double-scaling rule, decoupled 5-tier crisp text presets `100%/12px`, `117%/14px`, `125%/15px [2K recommended]`, `133%/16px`, `150%/18px`, BYOA `Segoe UI` + `Microsoft YaHei` + `Consolas` + `65-aero7-win7-fonts.conf` + FreeType v40; supersedes historical Wave 12 Phase 1 ADR-0002 Option A).

## 1. Entry & Coordinator (`src/extension/` + shared `src/logon/`)

- `extension.js` (~379L): Lifecycle coordinator (`enable()` / `disable()`). Instantiates all modules, wires selective GSettings change signals, and destroys in strict reverse order.
- `prefs.js` (~1,093L): GTK4 / Libadwaita 1.6 Preferences UI (`gnome-extensions prefs aero7-glass@aero7-theme`), sharing `modules/i18n.js` (GLib-only imports).
- `stylesheet.css` (~2,315L): Shell St widget styles (Superbar, Start Menu, Jump Lists, Clock/Calendar & Tray flyouts, Aero Peek, 2D `Alt+Tab`, Flip 3D, Desktop Icons). Strictly preserves pure `9pt` `font-size` (`-125` classes adjust spacing/shadows only, never `font-size`).
- `schemas/org.gnome.shell.extensions.aero7-glass.gschema.xml` (48 keys): Single GSettings schema (`org.gnome.shell.extensions.aero7-glass`, path `/org/gnome/shell/extensions/aero7-glass/`).
- `src/logon/`: 6-module Win7 LogonUI engine shared between user lock screen (`lockScreenStyle.js`) and the zero-privilege system GDM extension `aero7-logon@aero7-theme`.

## 2. Submodules (`src/extension/modules/` — 19 Core + 13 `shared/`)

| Module | Approx LOC | Responsibility |
| :--- | ---: | :--- |
| `displayMetrics.js` | ~680 | Per-monitor ADR-0003 DPI & multi-monitor layout engine: Path 2 honors explicit `ui-scale-factor` (`1.25` default = Win7 125% UI on `1.0×` integer Wayland; `1.00` optional for compact 1080p); Path 1 guards `density=1.00` on `2.0×` 4K HiDPI |
| `glassShader.js` | ~1,291 | Class-level cached (`vfunc_get_static_shader_source`) `AeroGlassShaderEffect` + `AeroWindowGlassShaderEffect` + `AeroCornerClipEffect`, `Shell.BlurEffect` wrappers, static pre-blurred wallpaper mode, `hexToRgbNormalized()`, `rgbToCss()` |
| `windowGlass.js` | ~1,747 | Phase 2 v2 headerbar-scoped real-time blur consuming `displayMetrics.js` bands (`36px` classic / `53px` GTK / `80px` extended + `7px` glass / `9px` total bezel at `1.25`), drag/resize blur unloading, light-scale mirroring & `_sizeChangingActors` sync |
| `taskbar.js` | ~3,693 | Multi-monitor Glass Superbar (`50px` default, top/bottom dock, auto-hide, small icons, lock/multi-row resize), 3-state Start Orb (`48px`), 3 combine modes, 3-layer stack edges, drag reorder, GPU Hot-Track glow, Show Desktop Peek strip |
| `startMenu.js` | ~4,190 | Pooled 2-column Glass Start Menu (`590px` tall, `73px` `~/.face` avatar), localized `.desktop` names, pinned/MFU/new-program champagne highlight, 120ms debounced Pango-bold search, `Shut down \| ▸` split power flyout |
| `desktopIcons.js` | ~2,946 | Async `Gio.File` draggable Win7 desktop icons, dynamic near-square hover/selected frames with uniform 1px border, grid alignment, auto-arrange, coordinate persistence, 5 virtual icons + desktop context menu |
| `displaySwitchFlyout.js` | ~1,619 | M19/M24 `Win+P` 1:1 `882×186px @ 125%` 4-card 10px frosted glass projection switcher (Cairo icons + async Mutter `DisplayConfig` D-Bus) |
| `win7Shortcuts.js` | ~638 | M19 global Win7 shortcut bus (`Win+1..9` w/ Shift/Ctrl/Alt, `Win+T/B/Home/D/M/Shift+M/Pause/G`) |
| `volumeFlyout.js` | ~1,913 | Event-driven `gi://Gvc` native master volume flyout + per-app audio mixer |
| `networkFlyout.js` | ~1,644 | Async NetworkManager D-Bus wired/Wi-Fi flyout |
| `trayExtrasFlyout.js` | ~1,074 | Native SNI pinned & overflow tray bubble + power/battery + IBus IME flyouts |
| `actionCenterFlyout.js` | ~983 | Action Center flag, GNOME notification history & Do Not Disturb toggle |
| `altTabSwitcher.js` | ~1,171 | Classic 2D Aero Glass `Alt+Tab` switcher with live `Clutter.Clone` thumbnails + `Alt+Esc` instant Z-order cycle |
| `aeroPeek.js` | ~1,334 | Pooled taskbar hover live `Clutter.Clone` thumbnail previews (>6 windows vertical list fallback) + `Win+Space` & Show Desktop glass wireframes |
| `flip3d.js` | ~968 | `Super+Tab` (hold-release) & `Win+Ctrl+Tab` (sticky) 3D Y-axis cascading live `Clutter.Clone` window switcher (`Graphene.Point`) |
| `aeroEffects.js` | ~694 | Unified DWM GPU transitions (175ms max/restore, minimize fly-to-icon, 155ms close), Aero Stretch vertical double-click, `Win+Down` two-step restore/min, Aero Shake & Aero Snap |
| `desktopMode.js` | ~434 | Skip startup Overview, hide stock GNOME Dash, bind `Super` key to Start Menu, core shortcuts (`Ctrl+Shift+Esc`, `Super+R`, `Super+E`, desktop `Alt+F4`) |
| `lockScreenStyle.js` | ~67 | Bridges GNOME Lock Screen shield to shared `src/logon/` Win7 LogonUI engine |
| `i18n.js` | ~2,185 | Pure-GLib 5-language (`en`, `zh-CN`, `zh-TW`, `ja`, `ko` + `auto`) dictionary shared by Shell runtime and GTK4 `prefs.js` |
| `shared/*` (13 modules) | ~10,168 | `glassFlyoutBase.js` (201), `processUtils.js` (257), `taskbarClockFlyout.js` (647), `taskbarJumpList.js` (1,514), `trayPowerIme.js` (1,188), `traySniWatcher.js` (1,478); **M20–M22**: `balloonTip.js` (754), `iconDominantColor.js` (474), `mprisThumbnailBar.js` (679), `startMenuTree.js` (1,245), `taskbarLauncherEntry.js` (472), `wallpaperSlideshow.js` (696), `windowBridgeDbus.js` (496, `org.aero7.ShellBridge` D-Bus for Wayland `Always on top` & Gadgets coords) |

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
