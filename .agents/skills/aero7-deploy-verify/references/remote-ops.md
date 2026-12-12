# AlmaLinux 10.3 / GNOME 49 Remote Ops & Troubleshooting Reference

## 1. Local Deployment Configuration (`deploy.local.json`)

`scripts/remote_ops.ps1` reads machine-specific credentials strictly from gitignored `deploy.local.json` at repo root (fallback: `AERO7_*` environment variables, or gitignored `AGENTS.md`):

```json
{
  "host": "<vm-ip>",
  "ssh_user": "root",
  "ssh_password": "<password>",
  "desktop_user": "d",
  "desktop_uid": "1000",
  "ssh_exe": "D:\\Program Files\\Git\\usr\\bin\\ssh.exe",
  "scp_exe": "D:\\Program Files\\Git\\usr\\bin\\scp.exe"
}
```

> Never commit `deploy.local.json` or `AGENTS.md`. Both are matched by `.gitignore`.

## 2. Incremental Sync vs Full Deploy Matrix

| Change Scope | Recommended Command | Why |
| :--- | :--- | :--- |
| Extension `.js` / `stylesheet.css` / `gschema.xml` | `remote_ops.ps1 -Action sync -Target extension` | Syncs only extension dir + runs `glib-compile-schemas` (~1s upload) |
| GTK4/3/Shell CSS templates or `aero7-tokens.json` | `remote_ops.ps1 -Action sync -Target themes` | Updates `~/.themes/Aero7-Glass` + `~/.config/gtk-4.0/gtk.css` |
| Explorer / TaskMgr / Core Apps (`src/apps/`) | `remote_ops.ps1 -Action sync -Target explorer\|taskmgr\|apps` | Skips 20+ MB icons/wallpapers; note shared chrome (`src/apps/common/`) changes need `-Target all` |
| Icons, cursors, wallpapers, `.desktop` files, MIME defaults | `remote_ops.ps1 -Action deploy` | Runs full `install.sh --user d` (icon cache, `rsvg-convert`, MIME, `favorite-apps`) |
| `src/gdm/gdm-overlay.css.tmpl` or logon wallpaper | `remote_ops.ps1 -Action deploy -WithGdm` | Safely patches `gnome-shell-theme.gresource` from immutable `.aero7-backup` |

## 3. DBus & Wayland Session Rules

- **Never use `su - d`** for live `gsettings` — it triggers login profiles and can drop `XDG_RUNTIME_DIR`. Always use:
  ```bash
  runuser -u d -- env XDG_RUNTIME_DIR=/run/user/1000 DBUS_SESSION_BUS_ADDRESS=unix:path=/run/user/1000/bus <cmd>
  ```
- **GNOME Shell Wayland Reload Behavior**:
  - `gsettings` key edits apply immediately via `this._settings.connect('changed', ...)`.
  - GTK4 app edits apply on next app relaunch.
  - GNOME Shell `.js` ES module edits require a session re-login on Wayland to flush cached ES module imports (disable/enable alone may keep old module objects in memory).
- **Cursor Theme Flush**: `install.sh` toggles `cursor-theme` from `Adwaita` back to `Aero7-Cursors` so Mutter/Wayland flushes cached cursor surfaces immediately.

## 4. Common Remote Diagnostics & Rollback

```powershell
# Inspect recent GNOME Shell / Aero7 JS errors
powershell -NoProfile -ExecutionPolicy Bypass -File .agents/skills/aero7-deploy-verify/scripts/remote_ops.ps1 -Action logs -Since "15 min ago" -Lines 80

# Read or update an Aero7 GSettings key
powershell -NoProfile -ExecutionPolicy Bypass -File .agents/skills/aero7-deploy-verify/scripts/remote_ops.ps1 -Action gsettings -AeroKey blur-radius
powershell -NoProfile -ExecutionPolicy Bypass -File .agents/skills/aero7-deploy-verify/scripts/remote_ops.ps1 -Action gsettings -AeroKey glass-tint-color -ExtraArgs "'#1D4E7A'"

# Clean rollback to stock AlmaLinux defaults (optionally restoring GDM)
powershell -NoProfile -ExecutionPolicy Bypass -File .agents/skills/aero7-deploy-verify/scripts/remote_ops.ps1 -Action rollback -RestoreGdm
```
