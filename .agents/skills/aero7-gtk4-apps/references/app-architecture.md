# Aero7 Native GTK4 Application Architecture Reference

## 1. Shared Chrome Layer (`src/apps/common/`)

| File | Approx LOC | Exports / Purpose |
| :--- | ---: | :--- |
| `aero7_window.py` | ~694 | `Aero7AppWindow`, `Aero7DialogWindow`, `BaseI18n`, `normalize_lang()`, `load_aero7_gsettings()`, `detect_theme_language()`, `ensure_aero7_css()`, `make_color_icon()`, `show_aero7_confirm_dialog()`, `show_aero7_prompt_dialog()` |
| `aero7_nav_bar.py` | ~459 | `Win7NavBar`: Win7 fused aqua Back/Forward orbs, history chevron, breadcrumb address bar, instant search box (supports both procedural drawing and BYOA `ExplorerFrame` sprites in `assets/nav-bar/`) |
| `aero7_chrome.css` | ~530 | Shared 4-sided 6px frosted glass frame, 30px titlebar, flush-top Min/Max/Close crystal capsule, etched inner bevel (loaded at priority `810`) |

> **Build-Time Distribution Rule (`src/scripts/build.py`)**:
> - `aero7_nav_bar.py`, `aero7_window.py`, `aero7_chrome.css` are copied into `dist/explorer/`.
> - `aero7_window.py`, `aero7_chrome.css` are copied into `dist/taskmgr/`.
> - BYOA `local-assets/ui/nav-bar/` is copied into both `dist/explorer/assets/nav-bar/` and `dist/apps/common/assets/nav-bar/`.

## 2. All 9 Native GTK4 Apps Inventory

| App | Main Entry (LOC) | CSS (Priority 815) | Desktop ID & Binary | Window Glass Class |
| :--- | :--- | :--- | :--- | :--- |
| **Explorer** | `src/explorer/aero7_explorer.py` (~2.1k) + `fs_backend.py` + `i18n.py` | `explorer.css` (~1.1k) | `org.aero7.Explorer` / `aero7-explorer` | `EXTENDED_HEADER_RE` (82px blur) |
| **Task Manager** | `src/taskmgr/aero7_taskmgr.py` (~2.3k) + `sys_backend.py` (~1.8k) + `win10_table.py` (~1.1k) + `charts.py` + `i18n.py` | `taskmgr.css` (~652) | `org.aero7.TaskManager` / `aero7-taskmgr` | Standard 48px (`GTK_ALLOW_RE`); **Design Lock: Aero7 glass frame + 1:1 Windows 10 interior (do NOT convert to Win7 6-tab)** |
| **Control Panel** | `src/apps/controlpanel/aero7_control_panel.py` (~4.1k) | `controlpanel.css` (~1.0k) | `org.aero7.ControlPanel` / `aero7-control-panel` | `EXTENDED_HEADER_RE` (82px blur) |
| **Calculator** | `src/apps/calc/aero7_calc.py` (~3.8k) | `calc.css` (~569) | `org.aero7.Calculator` / `aero7-calc` | Standard 48px |
| **Snipping Tool** | `src/apps/snipping/aero7_snipping.py` (~3.7k) | `snipping.css` (~268) | `org.aero7.SnippingTool` / `aero7-snipping` | Main: 48px; crop overlay excluded via `DESKTOP_EXCLUDE_RE` (`aero7-crop-overlay`) |
| **Gadgets** | `src/apps/gadgets/aero7_gadgets.py` (~990) + `gadget_widgets.py` (~3.1k) | `gadgets.css` (~487) | `org.aero7.Gadgets` / `aero7-gadgets` | Gallery: 48px; floating gadgets excluded via `DESKTOP_EXCLUDE_RE` (`aero7-gadget-float`) |
| **Photo Viewer** | `src/apps/photoviewer/aero7_photoviewer.py` (~2.7k) | `photoviewer.css` (~616) | `org.aero7.PhotoViewer` / `aero7-photoviewer` | Standard 48px |
| **Notepad** | `src/apps/notepad/aero7_notepad.py` (~2.7k) | `notepad.css` (~236) | `org.aero7.Notepad` / `aero7-notepad` | Standard 48px |
| **Run Dialog** | `src/apps/run/aero7_run.py` (~1.3k) | `run.css` (~191) | `org.aero7.Run` / `aero7-run` | Standard 48px |

## 3. Adding or Modifying an App Checklist

1. Start with `py_outline.py <file> --classes-only` (or `--filter <keyword>`) before calling `read_file`.
2. Maintain zero third-party Python dependencies (only stdlib + `gi.repository`: `Gtk`, `Gdk`, `Gio`, `GLib`, `GdkPixbuf`, `Pango`, `Cairo`).
3. Keep `org.aero7.<Name>.desktop.tmpl` using `{{BIN_PATH}}` placeholder, and register new apps in `src/scripts/install.sh` (`install_aero_app`) + `src/scripts/uninstall.sh`.
4. Keep 5-language dictionaries (`en`, `zh-CN`, `zh-TW`, `ja`, `ko`) aligned — `en` and `zh-CN` must have 100% key parity.
5. Verify locally with `python .agents/skills/aero7-deploy-verify/scripts/preflight.py --scope apps` before syncing to AlmaLinux 10.3.
