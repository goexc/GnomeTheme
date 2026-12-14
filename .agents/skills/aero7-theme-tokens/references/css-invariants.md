# Aero7 Theme Tokens, GTK4/Libadwaita 1.6 & GDM CSS Invariants

## 1. Template Compilation Pipeline (`src/scripts/build.py`)

`tokens/aero7-tokens.json` (521 leaf tokens) feeds system theme templates via strict `{{section.key}}` substitution, `{{INCLUDE:...}}` partial composition, and `compile_gtk_tokens_css()` (all output normalized to Unix LF):

| Source Template / Asset | Compiled Target in `dist/` | Installed On AlmaLinux 10.3 |
| :--- | :--- | :--- |
| `src/themes/index.theme.tmpl` | `themes/Aero7-Glass/index.theme` | `~/.themes/Aero7-Glass/index.theme` |
| `src/themes/gtk-4.0/gtk.css.tmpl` | `themes/Aero7-Glass/gtk-4.0/gtk.css` | `~/.themes/Aero7-Glass/gtk-4.0/gtk.css` + `~/.config/gtk-4.0/gtk.css` |
| `src/themes/gtk-3.0/gtk.css.tmpl` | `themes/Aero7-Glass/gtk-3.0/gtk.css` | `~/.themes/Aero7-Glass/gtk-3.0/gtk.css` |
| `src/themes/gnome-shell/gnome-shell.css.tmpl` + `_logon-shared.css.tmpl` | `themes/Aero7-Glass/gnome-shell/gnome-shell.css` | `~/.themes/Aero7-Glass/gnome-shell/gnome-shell.css` |
| `src/gdm/gdm-overlay.css.tmpl` + `_logon-shared.css.tmpl` | `gdm/gdm-overlay.css` | Appended into `gnome-shell-theme.gresource` (`--with-gdm`) |
| `tokens/aero7-tokens.json` (`compile_gtk_tokens_css()`) | `apps/common/aero7_tokens.css` (403 `@define-color` entries) | Single-source `$AERO_COMMON_DIR/aero7_tokens.css` (priority `810`) |
| `src/themes/fontconfig/65-aero7-win7-fonts.conf` | `fontconfig/65-aero7-win7-fonts.conf` | `~/.config/fontconfig/conf.d/65-aero7-win7-fonts.conf` |

## 2. Critical GTK4 + Libadwaita 1.6 Rules (`gtk-4.0/gtk.css.tmpl`)

- **Section 0 Desktop Protection (NEVER REMOVE)**:
  - `window.desktop-window` (and `.csd` / `.background`) MUST remain `background-color: transparent; background-image: none; border: none; box-shadow: none;`.
- **Libadwaita 1.6 `:root` Custom Properties**:
  - `--headerbar-bg-color: transparent` and `--headerbar-backdrop-color: transparent` create the glass cutout behind which Mutter's `windowGlass.js` renders live frosted blur + parallax streaks.
  - Window interiors stay opaque (`--window-bg-color: #f4f7fb`, `--view-bg-color: #ffffff`, `--sidebar-bg-color: #ffffff`) to guarantee readability and avoid full-window GPU blur waste.
- **ADR-0003 Win7 125% Caption Button & Frame Geometry (`tokens.metrics`)**:
  - Caption capsule: `caption_btn_width = 34px`, `caption_close_width = 56px`, `caption_btn_height = 24px`, styled with `tokens.colors.close_*` / `caption_glow` (`:backdrop` red fade-out).
  - Frame & header bands: `window_bezel_width = 7px` (`9px` total bezel with `1px` outer + `1px` client rims), `headerbar_min_height = 52px`, `headerbar_cutout_height = 53px`, `headerbar_band_height = 54px`, `extended_header_band_height = 80px` (matching `36px` classic / `75px` extended `.aero7-titlebar` and `windowGlass.js` at `ui-scale-factor = 1.25`), `taskbar_height = 50px`, `start_orb_size = 48px`.
- **GTK4 CSS Parser Pitfalls**:
  - Unsupported web CSS properties (`backdrop-filter`, `z-index`, `position`, `grid-template-*`, `calc()` in certain color functions) trigger GTK warnings or drop declarations.
  - Prefer `linear-gradient(...)`, `radial-gradient(...)`, `box-shadow`, `border-image`, `alpha(...)`, and `@keyframes` animations supported natively by GTK 4.16.

## 3. Theme Priority Stacking with Native Aero7 Apps

1. User global GTK4 theme: `~/.config/gtk-4.0/gtk.css` (`STYLE_PROVIDER_PRIORITY_USER = 800`)
2. Single-source compiled tokens + shared Aero7 window chrome: `aero7_tokens.css` + `aero7_chrome.css` (priority **`810`**, `CHROME_CSS_PRIORITY`)
3. Per-app external stylesheet: `explorer.css`, `taskmgr.css`, `controlpanel.css`, etc. (priority **`812`**, `APP_CSS_PRIORITY`)
4. Live GSettings dynamic glass tint/opacity overlay: (priority **`815`**, `DYNAMIC_GLASS_CSS_PRIORITY`)

Keep selectors in `gtk-4.0/gtk.css.tmpl` clean so they do not override priority-810/812/815 custom Aero7 app chrome unintentionally.

## 4. GDM Login Overlay Safety (`src/gdm/gdm-overlay.css.tmpl`)

- `install.sh --with-gdm` creates an immutable stock backup at `/usr/share/gnome-shell/gnome-shell-theme.gresource.aero7-backup` before extracting, appending `gdm-overlay.css` to both `gnome-shell-dark.css` and `gnome-shell-light.css`, and recompiling via `glib-compile-resources`.
- Keep `gdm-overlay.css.tmpl` strictly additive (composing `_logon-shared.css.tmpl`) and avoid breaking GDM login dialog input focus/contrast.
- Always test rollback path (`uninstall.sh --restore-gdm`) if GDM resource patching logic changes.

## 5. ADR-0003 (L10–L12) Scaling, Pure `9pt` Typography & Fontconfig Contract

*Supersedes historical Wave 12 Phase 1 ADR-0002 Option A (`96-DPI` `100%` logical pixel baseline + Wayland `125%` fractional scaling).*

- **L10 (100% Integer Physical Scale Lock)**: Wayland physical monitor scale is locked to **`100% (1.0×)`** (`scale-monitor-framebuffer` disabled) to eliminate compositor bilinear resampling blur.
- **L11 (Win7 125% UI Geometry Baseline)**: All token & CSS box geometry targets **Windows 7 125% Aero Glass** at `1.0×` (`taskbar_height=50px`, `ui-scale-factor=1.25`, `9px` total bezel / `7px` glass padding, `36px` classic / `75px` extended titlebar, `34/34/56×24px` caption buttons).
- **L12 (Decoupled Pure `9pt` Font Rule & Clean-Room Fontconfig)**:
  - Keep `tokens.fonts` (`ui_size = 9pt`, `title_size = 9pt`, `dialog_body_size = 9pt`, `button_size = 9pt`) and every CSS `font-size` rule strictly at pure 96-DPI `pt` — **never** pre-multiply by `1.25×` (anti-double-scaling rule).
  - Text sizing is independently controlled by `org.gnome.desktop.interface text-scaling-factor` via **5 curated integer-DPI / integer-pixel presets**: `100% (12px / 96 DPI)`, `117% (14px / 112 DPI)`, **`125% (15px / 120 DPI)` [2K recommended]**, `133% (16px / 128 DPI)`, and `150% (18px / 144 DPI)`.
  - `src/themes/fontconfig/65-aero7-win7-fonts.conf` routes BYOA `Segoe UI` + `Microsoft YaHei` + `Consolas` (stored only in gitignored `local-assets/fonts/`) with `hintfull` + `FREETYPE_PROPERTIES="truetype:interpreter-version=40"`, while clean-room open-source environments gracefully fall back to `Selawik` / `Noto Sans` / `Noto Sans CJK SC` with `hintslight`.
