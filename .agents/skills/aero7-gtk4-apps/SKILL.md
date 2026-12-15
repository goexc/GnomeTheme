---
name: aero7-gtk4-apps
description: >-
  Build, modify, or debug native PyGObject/GTK 4.16 Aero7 desktop applications (src/apps/,
  src/explorer/, src/taskmgr/) including shared Aero7AppWindow/Win7NavBar chrome, Explorer,
  Task Manager, Control Panel, Calculator, Notepad, Photo Viewer, Snipping Tool, Gadgets, and Run.
  Do NOT use for potplayer-linux (Qt6) or GNOME Shell GJS extension code.
---

# Aero7 Native GTK4 / PyGObject Application Suite

Covers all **10 native Win7/Win10 apps** (Explorer, Task Manager, Control Panel, Photo Viewer, Calculator, Notepad, Snipping Tool, Desktop Gadgets, Run, Shutdown) + single-source shared chrome (`src/apps/common/`), representing >55% of repo LOC with large files ranging from 1,200 to 4,900+ lines.

## Token-Saving Workflow (Mandatory for >400L Files)

1. **Always outline before reading**: Never `read_file` an entire 2,000–4,900L app file. Run the AST indexer first:
   ```powershell
   python .agents/skills/aero7-gtk4-apps/scripts/py_outline.py src/apps/controlpanel/aero7_control_panel.py --classes-only
   python .agents/skills/aero7-gtk4-apps/scripts/py_outline.py src/explorer/aero7_explorer.py --filter "preview|breadcrumb"
   ```
   Then call `read_file` with exact `StartLine`/`EndLine` for only the target class/method.
2. **Consult app map & shared chrome details when needed**:
   - All 10 apps, `build.py` single-source `PYTHONPATH` rules, 3-tier CSS priorities, `APP_ID` glass registration: [app-architecture.md](./references/app-architecture.md)
3. **Validate syntax & 5-language i18n parity locally**:
   ```powershell
   python .agents/skills/aero7-gtk4-apps/scripts/py_outline.py <modified_file.py> --check-i18n
   python .agents/skills/aero7-deploy-verify/scripts/preflight.py --scope apps
   ```
   Then incremental-sync via `aero7-deploy-verify` (`sync -Target explorer|taskmgr|apps`).

## Non-Negotiable Invariants

- **Zero External Python Dependencies**: Use ONLY Python 3 stdlib + system PyGObject (`Gtk 4.0`, `Gdk 4.0`, `Gio 2.0`, `GLib`, `GdkPixbuf`, `Pango`, `Cairo`). Never add `pip` packages.
- **Single-Source Shared Chrome (`build.py` & `install.sh` Rule)**:
  - `src/apps/common/` (`aero7_window.py`, `aero7_nav_bar.py`, `aero7_pixbuf.py`, `aero7_tokens.css`, `aero7_chrome.css`) is built once into `dist/apps/common/` and injected via wrapper `PYTHONPATH` for all 10 apps (zero duplicate copies into `dist/explorer/` or `dist/taskmgr/`).
  - Editing shared chrome affects ALL 10 apps; preserve backward-compatible signatures for `Aero7AppWindow`, `Aero7DialogWindow`, `Aero7PropertySheetDialog`, `Win32MenuPopover`, `Win7NavBar`, `BaseI18n`, `load_app_css()`, and `ensure_aero7_css()`.
  - Keep the canonical 3-tier GTK4 CSS priority cascade: **`810`** (`aero7_tokens.css` + `aero7_chrome.css`), **`812`** (per-app external `.css` via `load_app_css()`, zero inline Python CSS), and **`815`** (process-wide live dynamic glass tint synced from GSettings).
- **Mutter Glass, `aero_dwm_v1` Dual-Compositor & Exclusion Parity**:
  - Standard app `APP_ID`s must match `GTK_ALLOW_RE` (`org.aero7.*`) in `src/extension/modules/windowGlass.js`; classic apps match `CLASSIC_AERO7_HEADER_RE` (`36px` blur band at default `ui-scale-factor=1.25`).
  - Extended-header apps (Explorer, Control Panel) rely on `EXTENDED_HEADER_RE` (`80px` blur band matching `.aero7-titlebar` `75px` inside the `9px` frame); floating/overlay windows (Gadgets float, Snipping crop overlay) rely on `DESKTOP_EXCLUDE_RE`.
  - **Dual-Compositor Rule (`aero7-dwm` ↔ GNOME Mutter)**: When wiring `aero_dwm_v1` Wayland client glue (`extend_frame_into_client_area` / `set_blur_behind` / `set_window_flags`) in `src/apps/common/aero7_window.py`, dynamically probe `aero_dwm_manager_v1` at runtime and silently fall back to GNOME `windowGlass.js` + `org.aero7.ShellBridge` D-Bus with zero GNOME regression.
- **5-Language Live Sync**: Wire UI labels through `BaseI18n` / `I18n` synced to GSettings `theme-language`. Always update `en`, `zh-CN`, `zh-TW`, `ja`, and `ko` in lockstep.
- **ADR-0003 (L10–L12) Scaling, Chrome Geometry & Pure `9pt` Typography** *(supersedes historical Wave 12 Phase 1 ADR-0002 Option A 96-DPI `6px`/`30px` baseline)*:
  - Wayland physical monitor scale is locked to **100% (`1.0×`)** integer output (`scale-monitor-framebuffer` disabled); all GTK4 app chrome & widget geometry is authored in **Win7 125% Aero Glass logical pixels at `1.0×`**: **9px total 4-sided bezel** (`7px` frosted glass padding + `1px` outer border + `1px` client border), **`36px` classic titlebar** / **`75px` extended navigation titlebar**, and flush-top **`34/34/56 × 24px`** Min/Max/Close crystal capsule (`:backdrop` red fade-out).
  - **Strict `9pt` Anti-Double-Scaling Rule**: Keep all CSS `font-size` rules at pure 96-DPI `pt` (`9pt` body/UI) and NEVER pre-multiply by `1.25×`. Text scaling is completely decoupled via `org.gnome.desktop.interface text-scaling-factor` across **5 curated integer-DPI / integer-pixel presets** (`100%/12px`, `117%/14px`, **`125%/15px` [2K recommended]**, `133%/16px`, `150%/18px`), paired with BYOA `Segoe UI` + `Microsoft YaHei` + `Consolas`, `65-aero7-win7-fonts.conf`, and `FREETYPE_PROPERTIES="truetype:interpreter-version=40"`.
  - **Permanent Product Lock (ADR-0001)**: Task Manager (`src/taskmgr/`) ALWAYS uses the Aero7 glass frame + 1:1 Windows 10 6-tab interior; Control Panel Personalization has NO screensaver.
