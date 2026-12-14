---
name: aero7-theme-tokens
description: >-
  Edit Aero7 Glass design tokens (tokens/aero7-tokens.json), token-compiled GTK4/Libadwaita 1.6,
  GTK3, GNOME Shell CSS templates (src/themes/), and GDM login overlay (src/gdm/).
  Do NOT use for extension-local stylesheet.css, Python GTK4 app logic, or potplayer-linux.
---

# Aero7 Design Tokens, GTK/Shell Themes & GDM Overlay

Single source of truth: `tokens/aero7-tokens.json` (521 leaf tokens) -> compiled by `src/scripts/build.py` via strict `{{section.key}}` expansion and `{{INCLUDE:...}}` directives (sharing `src/themes/gnome-shell/_logon-shared.css.tmpl` across Shell + GDM) into `dist/themes/Aero7-Glass/`, `dist/gdm/gdm-overlay.css`, and single-source `src/apps/common/aero7_tokens.css` (`compile_gtk_tokens_css()`), alongside clean-room Fontconfig rule `src/themes/fontconfig/65-aero7-win7-fonts.conf`.

## Token-Saving Workflow

1. **Map sections before reading `gtk-4.0/gtk.css.tmpl` (~2,140 lines)**:
   ```powershell
   python .agents/skills/aero7-theme-tokens/scripts/css_section_map.py src/themes/gtk-4.0/gtk.css.tmpl
   python .agents/skills/aero7-theme-tokens/scripts/css_section_map.py src/themes/gtk-4.0/gtk.css.tmpl --filter "headerbar|nautilus|button"
   ```
   Then read only the exact `StartLine`-`EndLine` section needed.
2. **Consult deep CSS & Libadwaita rules only when needed**:
   - Headerbar glass cutout, `window.desktop-window` guard, ADR-0003 metrics & font contract, GTK4 CSS syntax limits, GDM rollback rules: [css-invariants.md](./references/css-invariants.md)
3. **Validate tokens & CSS braces locally**:
   ```powershell
   python .agents/skills/aero7-theme-tokens/scripts/css_section_map.py --check-tokens
   ```
   Then sync via `aero7-deploy-verify` (`sync -Target themes` or `deploy -WithGdm` for GDM changes).

## Non-Negotiable Invariants

- **Token First**: Shared colors, glass tints, bevel hairlines, radii, and fonts belong in `tokens/aero7-tokens.json` using `{{section.key}}`. `build.py` fails immediately if any `{{...}}` marker is unresolved or malformed.
- **ADR-0003 (L10–L12) Scaling, Geometry & Pure `9pt` Typography Contract** *(supersedes historical Wave 12 Phase 1 ADR-0002 Option A 96-DPI pixel baseline)*:
  - Wayland physical monitor scale is locked to **100% (`1.0×`)** integer output (`scale-monitor-framebuffer` disabled).
  - All `tokens.metrics`, `tokens.lockscreen`, `tokens.gdm`, and CSS geometry use **Win7 125% Aero Glass logical pixels at `1.0×`**: `taskbar_height = 50px` (`start_orb_size = 48px`), `window_bezel_width = 7px` (`9px` total frame with `1px` outer + `1px` client rims), `36px` classic / `75px` extended titlebar, `caption_btn_width = 34px` / `caption_close_width = 56px` / `caption_btn_height = 24px`.
  - **Strict `9pt` Anti-Double-Scaling Rule**: Keep `tokens.fonts` (`ui_size`, `title_size`, `dialog_body_size`, `button_size`) and all CSS `font-size` rules at pure 96-DPI `pt` (`9pt` body/UI) — NEVER pre-multiply by `1.25×`. Text scaling is decoupled via `org.gnome.desktop.interface text-scaling-factor` across **5 curated integer-DPI / integer-pixel presets** (`100%/12px`, `117%/14px`, **`125%/15px` [2K recommended]**, `133%/16px`, `150%/18px`), paired with `src/themes/fontconfig/65-aero7-win7-fonts.conf` (BYOA `Segoe UI` + `Microsoft YaHei` + `Consolas` using `hintfull` + `FREETYPE_PROPERTIES="truetype:interpreter-version=40"`; clean-room fallback `Selawik`/`Noto Sans`/`Noto Sans CJK SC` using `hintslight`).
- **Protect Desktop Transparency**: Section 0 of `src/themes/gtk-4.0/gtk.css.tmpl` (`window.desktop-window`) MUST keep `background-color: transparent; background-image: none; border: none; box-shadow: none;` so the desktop wallpaper is never occluded.
- **Headerbar Glass Cutout Parity**:
  - Keep `--headerbar-bg-color: transparent` and `--headerbar-backdrop-color: transparent` so Mutter's Phase 2 `Shell.BlurEffect` shines through headerbars while window content bodies stay 100% opaque (`--view-bg-color: #ffffff`, `--window-bg-color: #f4f7fb`).
  - Headerbar height tokens (`headerbar_min_height = 52px`, `headerbar_cutout_height = 53px`, `headerbar_band_height = 54px`, `extended_header_band_height = 80px`) MUST stay aligned with `displayMetrics.js` / `windowGlass.js` at default `ui-scale-factor = 1.25` (`classicHeaderHeight = 36px`, `gtkHeaderHeight = 53px`, `extendedHeaderHeight = 80px`, `bezelThickness = 7px`).
- **GTK4 CSS Strictness**: Never use unsupported web CSS (`backdrop-filter`, `z-index`, `position`, `grid-template`). GTK4 ignores or drops malformed rules.
- **Win7 Skeuomorphic Aesthetic**: Preserve glossy dual-stop gradients, ruby-red close glow, cyan caption glow, and etched borders — never replace with flat modern web defaults.
- **GDM Safety**: Keep `src/gdm/gdm-overlay.css.tmpl` minimal and strictly additive (reusing `_logon-shared.css.tmpl`); never alter the immutable `.aero7-backup` logic in `install.sh` / `uninstall.sh`.
