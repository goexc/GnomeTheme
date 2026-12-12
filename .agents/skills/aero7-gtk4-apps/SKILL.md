---
name: aero7-gtk4-apps
description: >-
  Build, modify, or debug native PyGObject/GTK 4.16 Aero7 desktop applications (src/apps/,
  src/explorer/, src/taskmgr/) including shared Aero7AppWindow/Win7NavBar chrome, Explorer,
  Task Manager, Control Panel, Calculator, Notepad, Photo Viewer, Snipping Tool, Gadgets, and Run.
  Do NOT use for potplayer-linux (Qt6) or GNOME Shell GJS extension code.
---

# Aero7 Native GTK4 / PyGObject Application Suite

Covers 9 native Win7/Win10 apps + shared chrome (`src/apps/common/`), representing >55% of repo LOC with monolithic files ranging from 1,200 to 4,075 lines.

## Token-Saving Workflow (Mandatory for >400L Files)

1. **Always outline before reading**: Never `read_file` an entire 2,000–4,500L app file. Run the AST indexer first:
   ```powershell
   python .agents/skills/aero7-gtk4-apps/scripts/py_outline.py src/apps/controlpanel/aero7_control_panel.py --classes-only
   python .agents/skills/aero7-gtk4-apps/scripts/py_outline.py src/explorer/aero7_explorer.py --filter "preview|breadcrumb"
   ```
   Then call `read_file` with exact `StartLine`/`EndLine` for only the target class/method.
2. **Consult app map & shared chrome details when needed**:
   - All 9 apps, `build.py` shared-file copy rules, CSS priorities, `APP_ID` glass registration: [app-architecture.md](./references/app-architecture.md)
3. **Validate syntax & 5-language i18n parity locally**:
   ```powershell
   python .agents/skills/aero7-gtk4-apps/scripts/py_outline.py <modified_file.py> --check-i18n
   python .agents/skills/aero7-deploy-verify/scripts/preflight.py --scope apps
   ```
   Then incremental-sync via `aero7-deploy-verify` (`sync -Target explorer|taskmgr|apps`).

## Non-Negotiable Invariants

- **Zero External Python Dependencies**: Use ONLY Python 3 stdlib + system PyGObject (`Gtk 4.0`, `Gdk 4.0`, `Gio 2.0`, `GLib`, `GdkPixbuf`, `Pango`, `Cairo`). Never add `pip` packages.
- **Shared Chrome Distribution (`build.py` Rule)**:
  - `src/apps/common/` (`aero7_window.py`, `aero7_nav_bar.py`, `aero7_chrome.css`) is copied into `dist/explorer/` and `dist/taskmgr/` at build time.
  - Editing shared chrome affects ALL 9 apps; preserve backward-compatible signatures for `Aero7AppWindow`, `Aero7DialogWindow`, `Win7NavBar`, `BaseI18n`, `ensure_aero7_css()`.
  - Keep CSS priorities layered: `810` (`aero7_chrome.css`) and `815` (per-app `.css`).
- **Mutter Glass & Exclusion Parity**:
  - Standard app `APP_ID`s must match `GTK_ALLOW_RE` (`org.aero7.*`) in `src/extension/modules/windowGlass.js`.
  - Extended-header apps (Explorer, Control Panel) rely on `EXTENDED_HEADER_RE` (82px blur band); floating/overlay windows (Gadgets float, Snipping crop overlay) rely on `DESKTOP_EXCLUDE_RE`.
- **5-Language Live Sync**: Wire UI labels through `BaseI18n` / `I18n` synced to GSettings `theme-language`. Always update `en` + `zh-CN` (and `zh-TW`/`ja`/`ko`) in lockstep.
- **Authentic Win7/Win10 Chrome**: Preserve pixel-locked 4-sided 6px glass bezel, 30px titlebar with flush-top Min/Max/Close crystal capsule, and Win7/Win10 native widget density.
