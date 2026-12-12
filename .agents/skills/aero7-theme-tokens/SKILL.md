---
name: aero7-theme-tokens
description: >-
  Edit Aero7 Glass design tokens (tokens/aero7-tokens.json), token-compiled GTK4/Libadwaita 1.6,
  GTK3, GNOME Shell CSS templates (src/themes/), and GDM login overlay (src/gdm/).
  Do NOT use for extension-local stylesheet.css, Python GTK4 app logic, or potplayer-linux.
---

# Aero7 Design Tokens, GTK/Shell Themes & GDM Overlay

Single source of truth: `tokens/aero7-tokens.json` -> compiled by `src/scripts/build.py` via strict `{{section.key}}` expansion into `dist/themes/Aero7-Glass/` and `dist/gdm/gdm-overlay.css`.

## Token-Saving Workflow

1. **Map sections before reading `gtk-4.0/gtk.css.tmpl` (~1,233 lines)**:
   ```powershell
   python .agents/skills/aero7-theme-tokens/scripts/css_section_map.py src/themes/gtk-4.0/gtk.css.tmpl
   python .agents/skills/aero7-theme-tokens/scripts/css_section_map.py src/themes/gtk-4.0/gtk.css.tmpl --filter "headerbar|nautilus|button"
   ```
   Then read only the exact `StartLine`-`EndLine` section needed.
2. **Consult deep CSS & Libadwaita rules only when needed**:
   - Headerbar glass cutout, `window.desktop-window` guard, GTK4 CSS syntax limits, GDM rollback rules: [css-invariants.md](./references/css-invariants.md)
3. **Validate tokens & CSS braces locally**:
   ```powershell
   python .agents/skills/aero7-theme-tokens/scripts/css_section_map.py --check-tokens
   ```
   Then sync via `aero7-deploy-verify` (`sync -Target themes` or `deploy -WithGdm` for GDM changes).

## Non-Negotiable Invariants

- **Token First**: Shared colors, glass tints, bevel hairlines, radii, and fonts belong in `tokens/aero7-tokens.json` using `{{section.key}}`. `build.py` fails immediately if any `{{...}}` marker is unresolved or malformed.
- **Protect Desktop Transparency**: Section 0 of `src/themes/gtk-4.0/gtk.css.tmpl` (`window.desktop-window`) MUST keep `background-color: transparent; background-image: none; border: none; box-shadow: none;` so the desktop wallpaper is never occluded.
- **Headerbar Glass Cutout Parity**:
  - Keep `--headerbar-bg-color: transparent` and `--headerbar-backdrop-color: transparent` so Mutter's Phase 2 `Shell.BlurEffect` shines through headerbars while window content bodies stay 100% opaque (`--view-bg-color: #ffffff`, `--window-bg-color: #f4f7fb`).
  - Headerbar height changes MUST match `HEADER_BAND_HEIGHT` (48px) / `EXTENDED_HEADER_BAND_HEIGHT` (82px) in `src/extension/modules/windowGlass.js`.
- **GTK4 CSS Strictness**: Never use unsupported web CSS (`backdrop-filter`, `z-index`, `position`, `grid-template`). GTK4 ignores or drops malformed rules.
- **Win7 Skeuomorphic Aesthetic**: Preserve glossy dual-stop gradients, ruby-red close glow, cyan caption glow, and etched borders — never replace with flat modern web defaults.
- **GDM Safety**: Keep `src/gdm/gdm-overlay.css.tmpl` minimal and strictly additive; never alter the immutable `.aero7-backup` logic in `install.sh` / `uninstall.sh`.
