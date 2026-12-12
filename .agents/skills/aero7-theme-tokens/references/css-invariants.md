# Aero7 Theme Tokens, GTK4/Libadwaita 1.6 & GDM CSS Invariants

## 1. Template Compilation Pipeline (`src/scripts/build.py`)

`tokens/aero7-tokens.json` feeds 5 templates via strict `{{section.key}}` substitution (all output normalized to Unix LF):

| Source Template | Compiled Target in `dist/` | Installed On AlmaLinux 10.3 |
| :--- | :--- | :--- |
| `src/themes/index.theme.tmpl` | `themes/Aero7-Glass/index.theme` | `~/.themes/Aero7-Glass/index.theme` |
| `src/themes/gtk-4.0/gtk.css.tmpl` | `themes/Aero7-Glass/gtk-4.0/gtk.css` | `~/.themes/Aero7-Glass/gtk-4.0/gtk.css` + `~/.config/gtk-4.0/gtk.css` |
| `src/themes/gtk-3.0/gtk.css.tmpl` | `themes/Aero7-Glass/gtk-3.0/gtk.css` | `~/.themes/Aero7-Glass/gtk-3.0/gtk.css` |
| `src/themes/gnome-shell/gnome-shell.css.tmpl` | `themes/Aero7-Glass/gnome-shell/gnome-shell.css` | `~/.themes/Aero7-Glass/gnome-shell/gnome-shell.css` |
| `src/gdm/gdm-overlay.css.tmpl` | `gdm/gdm-overlay.css` | Appended into `gnome-shell-theme.gresource` (`--with-gdm`) |

## 2. Critical GTK4 + Libadwaita 1.6 Rules (`gtk-4.0/gtk.css.tmpl`)

- **Section 0 Desktop Protection (NEVER REMOVE)**:
  - `window.desktop-window` (and `.csd` / `.background`) MUST remain `background-color: transparent; background-image: none; border: none; box-shadow: none;`.
- **Libadwaita 1.6 `:root` Custom Properties**:
  - `--headerbar-bg-color: transparent` and `--headerbar-backdrop-color: transparent` create the glass cutout behind which Mutter's `windowGlass.js` renders live frosted blur + parallax streaks.
  - Window interiors stay opaque (`--window-bg-color: #f4f7fb`, `--view-bg-color: #ffffff`, `--sidebar-bg-color: #ffffff`) to guarantee readability and avoid full-window GPU blur waste.
- **Caption Button Glows & Geometry**:
  - Driven by `tokens.metrics.caption_btn_width` (`28px`), `caption_close_width` (`46px`), `caption_btn_height` (`20px`), and `tokens.colors.close_*` / `caption_glow`.
- **GTK4 CSS Parser Pitfalls**:
  - Unsupported web CSS properties (`backdrop-filter`, `z-index`, `position`, `grid-template-*`, `calc()` in certain color functions) trigger GTK warnings or drop declarations.
  - Prefer `linear-gradient(...)`, `radial-gradient(...)`, `box-shadow`, `border-image`, `alpha(...)`, and `@keyframes` animations supported natively by GTK 4.16.

## 3. Theme Priority Stacking with Native Aero7 Apps

1. User global GTK4 theme: `~/.config/gtk-4.0/gtk.css` (standard `STYLE_PROVIDER_PRIORITY_USER`)
2. Shared Aero7 window chrome: `src/apps/common/aero7_chrome.css` (priority `810`)
3. Per-app stylesheet: `explorer.css`, `taskmgr.css`, `controlpanel.css`, etc. (priority `815`)

Keep selectors in `gtk-4.0/gtk.css.tmpl` clean so they do not override priority-810/815 custom Aero7 app chrome unintentionally.

## 4. GDM Login Overlay Safety (`src/gdm/gdm-overlay.css.tmpl`)

- `install.sh --with-gdm` creates an immutable stock backup at `/usr/share/gnome-shell/gnome-shell-theme.gresource.aero7-backup` before extracting, appending `gdm-overlay.css` to both `gnome-shell-dark.css` and `gnome-shell-light.css`, and recompiling via `glib-compile-resources`.
- Keep `gdm-overlay.css.tmpl` strictly additive and avoid breaking GDM login dialog input focus/contrast.
- Always test rollback path (`uninstall.sh --restore-gdm`) if GDM resource patching logic changes.
