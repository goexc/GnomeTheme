# Aero7 Native GTK4 Application Architecture Reference

> **Baseline**: Wave 12 Phase 2 modular architecture + **ADR-0003 (L10–L12)** (**100% integer Wayland display scale `1.0×` (`scale-monitor-framebuffer` disabled) + Windows 7 125% Aero Glass UI geometry baseline + decoupled 5-tier crisp text sizing at pure `9pt` CSS base**, superseding historical Wave 12 Phase 1 ADR-0002 Option A). All line counts below reflect the real source tree on disk.

## 1. Shared Chrome Layer (`src/apps/common/`)

| File | LOC | Exports / Purpose |
| :--- | ---: | :--- |
| `aero7_window.py` | 2,605 | Unified **`Aero7AppWindow`** (inherited by all main windows, including Explorer, Task Manager, Control Panel & classic accessories; hosts dual-compositor `aero_dwm_v1` probe + GNOME `org.aero7.ShellBridge` fallback), `Aero7DialogWindow`, `Aero7PropertySheetDialog` (multi-tab Win32 `.cpl`/Properties sheet), `Win32MenuPopover` (28px icon gutter, keyboard/mnemonic nav, diagonal grace, `Alt+Space` system menu), `BaseI18n`, `normalize_lang()`, `load_aero7_gsettings()`, `detect_theme_language()`, `load_app_css()`, `ensure_aero7_css()`, `ensure_dynamic_glass_sync()`, `refresh_dynamic_glass_css()`, `teardown_dynamic_glass_sync()`, `make_color_icon()`, `make_dialog_footer()`, `show_aero7_confirm_dialog()`, `show_aero7_info_dialog()`, `show_aero7_prompt_dialog()` |
| `aero7_dialogs.py` | 1,433 | M21 Win32 common dialogs: full `Aero7TaskDialog` (CommandLink, collapsible details, verification checkbox) + `Aero7AboutWindowsDialog` (`winver` with Wayland session detection) |
| `aero7_controls.py` | 1,044 | M21 Win32 interactive primitives: `Win32SplitButton`, `Win32ComboBox`, `Win32MenuBarController` |
| `open_with_dialog.py` | 710 | M22 native Win7 "Open With" application picker dialog shared by Explorer |
| `aero7_nav_bar.py` | 932 | `Win7NavBar`, `choose_nav_sprite_plan()`, `choose_procedural_transform()`, `desaturate_backdrop_rgba()`: Win7 fused aqua Back/Forward orbs, history chevron, fractional-DPI-aware `ExplorerFrame` sprite selection (`assets/nav-bar/`) with procedural Cairo fallback, `set_backdrop()` sync, breadcrumb address bar & instant search box |
| `aero7_pixbuf.py` | 98 | `texture_to_cairo_surface()`, `pixbuf_to_cairo_surface()`: zero-PNG-roundtrip `Gdk.TextureDownloader` / RGBA pixel bridge shared by Photo Viewer, Snipping Tool, Desktop Gadgets & Control Panel (`personalize_backend.py`) |
| `aero7_tokens.css` | 427 | Compiled single-source GTK 4.16 `@define-color` stylesheet (403 semantic tokens compiled from `tokens/aero7-tokens.json` via `build.py:compile_gtk_tokens_css()`), loaded at priority **`810`** before `aero7_chrome.css` |
| `aero7_chrome.css` | 2,229 | Shared Win7 125% logical geometry 4-sided **9px total bezel** (`7px` frosted glass padding + `1px` outer + `1px` client border), `36px` classic / `75px` extended titlebar, flush-top `34/34/56 × 24px` Min/Max/Close crystal capsule (`:backdrop` red fade-out), pure `9pt` text base, Win32 GroupBox, buttons (2000ms default pulse), tooltips, focus dots, menus & property sheet base styles (priority **`810`**) |

### Canonical 3-Tier GTK4 CSS Priority Cascade (`aero7_window.py`)

| Priority | Constant | Loaded Layer |
| :---: | :--- | :--- |
| **`810`** | `CHROME_CSS_PRIORITY` (`USER + 10`) | Single-source `aero7_tokens.css` + `aero7_chrome.css` |
| **`812`** | `APP_CSS_PRIORITY` (`USER + 12`) | App-specific external stylesheet loaded via `load_app_css()` (`explorer.css`, `controlpanel.css`, `controlpanel_dialogs.css`, `taskmgr.css`, etc.) |
| **`815`** | `DYNAMIC_GLASS_CSS_PRIORITY` (`USER + 15`) | Single process-wide live dynamic glass tint/opacity `Gtk.CssProvider` synced from GSettings (cleaned cleanly via `teardown_dynamic_glass_sync()`) |

> **Single-Source Build & Runtime Distribution Rule (`src/scripts/build.py` & `install.sh`)**:
> - `build.py` copies `src/apps/common/` **once** to canonical `dist/apps/common/` and compiles `dist/apps/common/aero7_tokens.css` (and syncs `src/apps/common/aero7_tokens.css` on standard repo builds) — **zero 3× duplicate copies** into `dist/explorer/` or `dist/taskmgr/`.
> - `install.sh` installs `apps/common/` once to `$AERO_COMMON_DIR` and injects `export PYTHONPATH="${AERO_COMMON_DIR}${PYTHONPATH:+:${PYTHONPATH}}"` into all 10 app launch wrappers (`aero7-explorer`, `aero7-taskmgr`, and all 8 `src/apps/*` binaries).
> - BYOA `local-assets/ui/nav-bar/` is merged into `dist/apps/common/assets/nav-bar/` (and `dist/explorer/assets/nav-bar/`).

---

## 2. All 10 Native GTK4 Apps Inventory (ADR-0003 Win7 125% @ 1.0× Baseline)

> `windowGlass.js` ADR-0003 glass bands (at default `ui-scale-factor=1.25` via `displayMetrics.js`): `bezel = 7px`, `classicHeader = 36px`, `gtkHeader = 53px`, `extendedHeader = 80px`.

| # | App | Source Modules & Real LOC | External CSS (`812`) | Default Size (`1.0×` = Win7 125%) | Desktop ID & Binary | Window Glass Class |
| :-: | :--- | :--- | :--- | :--- | :--- | :--- |
| 1 | **Explorer** | `src/explorer/` (**13,985 py LOC**, 4-module UI split + dialogs/backends): `aero7_explorer.py` (1,742), `explorer_views.py` (1,728), `explorer_menus.py` (1,044), `explorer_preview.py` (579) + `progress_dialog.py` (2,107), `properties_dialog.py` (1,710), `i18n.py` (1,552), `fs_backend.py` (1,123), `thumbnailer.py` (836), `archive_helper.py` (829), `folder_options_dialog.py` (735) | `explorer.css` (2,255) | `1160 × 740` | `org.aero7.Explorer`<br>`aero7-explorer` | `EXTENDED_HEADER_RE` (80px @ 1.25) |
| 2 | **Task Manager** | `src/taskmgr/` (**9,088 py LOC**): `aero7_taskmgr.py` (3,738), `sys_backend.py` (2,003), `win10_table.py` (1,285), `i18n.py` (1,168), `charts.py` (696), `prefs.py` (198) | `taskmgr.css` (659) | `940 × 640`<br>(compact `436 × 412` / `400 × 276`) | `org.aero7.TaskManager`<br>`aero7-taskmgr` | `CLASSIC_AERO7_HEADER_RE` (36px @ 1.25); **ADR-0001 Lock: Aero7 `Aero7AppWindow` glass frame + 1:1 Win10 6-tab interior (do NOT convert to Win7)** |
| 3 | **Control Panel** | `src/apps/controlpanel/` (**20-module package, 27,330 py LOC, 0 B inline CSS**): shell `aero7_control_panel.py` (1,708), `cp_i18n.py` (4,744), `backend/` (3 modules, 10,307), `pages/` (5 modules, 6,793), `dialogs/` (4 `.cpl` modules, 3,334), compat facades `pages_hardware.py` (214) & `pages_personalize.py` (203) | `controlpanel.css` (3,060)<br>+ `controlpanel_dialogs.css` (419) | `1120 × 720` | `org.aero7.ControlPanel`<br>`aero7-control-panel` | `EXTENDED_HEADER_RE` (80px @ 1.25); **ADR-0001 Lock: Personalization has NO screensaver** |
| 4 | **Photo Viewer** | `src/apps/photoviewer/aero7_photoviewer.py` (4,252) — uses `aero7_pixbuf.py`, 256 MiB RGBA LRU decode budget, scaled cache, atomic rotate-save | `photoviewer.css` (743) | `1040 × 700` | `org.aero7.PhotoViewer`<br>`aero7-photoviewer` | `CLASSIC_AERO7_HEADER_RE` (36px @ 1.25) |
| 5 | **Calculator** | `src/apps/calc/aero7_calc.py` (4,068) — Standard / Scientific / Programmer (64-bit interactive bit panel) + Unit/Date side panels | `calc.css` (659) | Std `278 × 376`<br>Sci `524 × 376`<br>Prog `524 × 464` | `org.aero7.Calculator`<br>`aero7-calc` | `CLASSIC_AERO7_HEADER_RE` (36px @ 1.25) |
| 6 | **Notepad** | `src/apps/notepad/aero7_notepad.py` (4,047) — atomic save, encoding fallback guard, chunked large-file load, `Gtk.PrintOperation` | `notepad.css` (386) | `860 × 580` | `org.aero7.Notepad`<br>`aero7-notepad` | `CLASSIC_AERO7_HEADER_RE` (36px @ 1.25) |
| 7 | **Snipping Tool** | `src/apps/snipping/aero7_snipping.py` (4,914) — uses `aero7_pixbuf.py`, offscreen ink surface cache, 30s Portal timeout guard | `snipping.css` (398) | `348 × 120`<br>(launch bar) | `org.aero7.SnippingTool`<br>`aero7-snipping` | Main: `CLASSIC_AERO7_HEADER_RE` (36px @ 1.25); crop overlay excluded via `DESKTOP_EXCLUDE_RE` (`aero7-crop-overlay`) |
| 8 | **Desktop Gadgets** | `src/apps/gadgets/`: `aero7_gadgets.py` (1,345) + `gadget_widgets.py` (4,650) + `gadgets_core.py` (654) — uses `aero7_pixbuf.py`, 1Hz static dial cache, async slideshow | `gadgets.css` (813) | `636 × 348`<br>(gallery) | `org.aero7.Gadgets`<br>`aero7-gadgets` | Gallery: `CLASSIC_AERO7_HEADER_RE` (36px @ 1.25); floating gadgets excluded via `DESKTOP_EXCLUDE_RE` (`aero7-gadget-float`) |
| 9 | **Run Dialog** | `src/apps/run/aero7_run.py` (1,600) — MRU history, Win7 `.exe`/`shell:` mapper, `pkexec env --` privilege guard | `run.css` (224) | `504 × 252` | `org.aero7.Run`<br>`aero7-run` | `CLASSIC_AERO7_HEADER_RE` (36px @ 1.25) |
| 10 | **Shutdown Dialog** | `src/apps/shutdown/aero7_shutdown.py` (2,145) — `show_close_button=False`, 0px sharp `CBS_DROPDOWNLIST`, async power execution & fallback chain | `shutdown.css` (352) | `628 × 310` | `org.aero7.Shutdown`<br>`aero7-shutdown` | `CLASSIC_AERO7_HEADER_RE` (36px @ 1.25) |

---

## 3. Phase 2 Modular Package Details

### 3.1 Control Panel 20-Module Package (`src/apps/controlpanel/`)

All 27.3 KB of legacy Python inline CSS has been extracted into external `controlpanel.css` (3,060 LOC) and `controlpanel_dialogs.css` (419 LOC), loaded at priority `812` via `load_app_css()`. `Aero7ControlPanelWindow` inherits `Aero7AppWindow` with lazy page instantiation.

- **Shell, i18n & Compat Facades**:
  - `aero7_control_panel.py` (1,708), `__init__.py` (27), `cp_i18n.py` (4,744)
  - Backward-compatible facades: `pages_hardware.py` (214), `pages_personalize.py` (203)
- **`backend/`** (10,307 LOC):
  - `hardware_backend.py` (4,805), `personalize_backend.py` (3,978, uses `aero7_pixbuf.py`), `system_backend.py` (1,518), `__init__.py` (6)
- **`pages/`** (6,793 LOC):
  - `personalize_pages.py` (1,920 — 7 Aero themes, Desktop Background, Window Color 16-swatch/HSV; **no screensaver**), `system_pages.py` (1,778), `hardware_pages.py` (1,532), `accounts_fonts_pages.py` (1,064), `home_pages.py` (487), `__init__.py` (12)
- **`dialogs/`** (8 `.cpl` / Win7 native dialogs — based on `Aero7PropertySheetDialog` / `Aero7DialogWindow`):
  - `sound_dialog.py` (1,245, `mmsys.cpl` 4-tab), `mouse_dialog.py` (1,055, `main.cpl` 4-tab), `region_dialog.py` (709, `intl.cpl` 4-tab), `deskicons_dialog.py` (475, `desk.cpl`)
  - M20–M23 additions: `taskbar_props_dialog.py` (1,442, 3-tab Taskbar & Start Menu Properties), `timedate_dialog.py` (1,334, `timedate.cpl`), `keyboard_dialog.py` (1,033, `main.cpl` Keyboard), `fontview_dialog.py` (976, `aero7-fontview` + `org.aero7.FontViewer.desktop.tmpl` for `.ttf/.otf/.ttc`), `__init__.py` (11)

### 3.2 Explorer 4-Module UI Split (`src/explorer/`)

- **UI Core** (`Aero7ExplorerWindow` inherits `Aero7AppWindow`, native GTK4 `DragSource`/`DropTarget`, `open_in_new_window`):
  - `aero7_explorer.py` (1,742) — window shell, `Win7NavBar`, navigation/history, command bar & async dir counts
  - `explorer_views.py` (1,728) — 8-tier view modes, Cairo rubberband selection, Computer disk meters & Details columns
  - `explorer_menus.py` (1,044) — `Win32MenuPopover` context menus, New-file templates, two-way `Gdk.Clipboard` URI ops
  - `explorer_preview.py` (579) — live preview pane (16 KiB text preview cap) & bottom 66px Win7 125% details pane
- **Dialogs & Backends**: `progress_dialog.py` (2,107, atomic temp-file + `os.replace`), `properties_dialog.py` (1,710, 3-tab), `folder_options_dialog.py` (735, 2-tab), `fs_backend.py` (1,123), `thumbnailer.py` (836), `archive_helper.py` (829, Tar Slip / 4 GiB bomb guards), `i18n.py` (1,552).

### 3.3 Task Manager Architecture (`src/taskmgr/`)

- `Aero7TaskManagerWindow` (`aero7_taskmgr.py`, 3,738 LOC) inherits unified `Aero7AppWindow` while strictly upholding the **ADR-0001 Win10 6-tab interior lock** (`Processes / Performance / Startup / Users / Details / Services`).
- Offloads `/proc` & `systemd` sampling to a background `ThreadPoolExecutor` (`sys_backend.py`, 2,003 LOC), renders real-time 0.5px-aligned Cairo graphs (`charts.py`, 696 LOC) and 4-level amber heatmaps (`win10_table.py`, 1,285 LOC), and performs **in-place row diffing in compact mode** (zero widget rebuild churn).

---

## 4. Adding or Modifying an App Checklist

1. Run `py_outline.py <file> --classes-only` (or `--filter <keyword>`) before reading files `>1,200` LOC.
2. Inherit `Aero7AppWindow`, `Aero7DialogWindow`, or `Aero7PropertySheetDialog` from `src/apps/common/aero7_window.py`; register external CSS via `load_app_css()` (priority `812`) with **zero inline CSS in Python**.
3. Author all box geometry and CSS spacing in **Win7 125% logical pixels @ `1.0×` integer screen scale** (`9px` total bezel / `7px` glass padding, `36px` classic / `75px` extended titlebar, `34/34/56×24px` caption buttons) while keeping CSS `font-size` at pure **`9pt` base** (ADR-0003 L10–L12, never pre-scale fonts by `1.25×`; decoupled 5-tier `text-scaling-factor` presets `100%/12px`, `117%/14px`, `125%/15px [2K recommended]`, `133%/16px`, `150%/18px` + BYOA `Segoe UI`/`Microsoft YaHei`/`Consolas` + `65-aero7-win7-fonts.conf` + FreeType v40); reuse `aero7_pixbuf.py` for any Gdk/Cairo image conversion.
4. Maintain **zero third-party pip dependencies** (Python stdlib + system `gi.repository`: `Gtk`, `Gdk`, `Gio`, `GLib`, `GdkPixbuf`, `Pango`, `Cairo`).
5. Keep `org.aero7.<Name>.desktop.tmpl` using `{{BIN_PATH}}` placeholder, and register new apps symmetrically in `src/scripts/install.sh` (`install_aero_app`, which injects single-source `PYTHONPATH`) + `src/scripts/uninstall.sh`.
6. Keep 5-language dictionaries (`en`, `zh-CN`, `zh-TW`, `ja`, `ko`) 100% aligned across all keys.
7. Verify locally with `python .agents/skills/aero7-deploy-verify/scripts/preflight.py --scope apps` and `python -m unittest discover -s tests -v` before syncing to AlmaLinux 10.3.
