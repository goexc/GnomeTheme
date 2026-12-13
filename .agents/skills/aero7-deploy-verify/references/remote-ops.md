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
  "scp_exe": "D:\\Program Files\\Git\\usr\\bin\\scp.exe",
  "vmware": {
    "vmrun_exe": "D:\\Program Files (x86)\\VMware\\VMware Workstation\\vmrun.exe",
    "alma_vmx": "<path-to-almalinux.vmx>",
    "alma_guest_user": "d",
    "alma_guest_password": "<password>",
    "win7_vmx": "<path-to-win7.vmx>",
    "win7_host": "<win7-ip>",
    "win7_guest_user": "Administrator",
    "win7_guest_password": "<win7-password>"
  }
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

## 5. Host-Side VMware Lossless Capture & Autonomous Visual Loop

`remote_ops.ps1` integrates VMware Workstation (`vmrun -T ws captureScreen`) and pure-stdlib Linux `/dev/uinput` + detached Wayland launchers for zero-popup `2560×1440` PNG pixel-level comparison across both AlmaLinux 10.3 and Windows 7 reference VMs:

```powershell
# Capture full lossless 2560x1440 PNG of AlmaLinux, Win7, or both (outputs to gitignored build/captures/)
powershell -NoProfile -ExecutionPolicy Bypass -File .agents/skills/aero7-deploy-verify/scripts/remote_ops.ps1 -Action capture -Vm alma -OutPath build/captures/alma.png
powershell -NoProfile -ExecutionPolicy Bypass -File .agents/skills/aero7-deploy-verify/scripts/remote_ops.ps1 -Action capture -Vm win7 -OutPath build/captures/win7.png
powershell -NoProfile -ExecutionPolicy Bypass -File .agents/skills/aero7-deploy-verify/scripts/remote_ops.ps1 -Action capture -Vm both -OutPath build/captures/compare.png

# Trigger Wayland UI scenes remotely (start-menu, flip3d, desktop, esc, click, close-apps, explorer, control-panel, taskmgr, shutdown, snipping, calc, notepad, photoviewer, run, gadgets, prefs)
powershell -NoProfile -ExecutionPolicy Bypass -File .agents/skills/aero7-deploy-verify/scripts/remote_ops.ps1 -Action ui -UiScene explorer
powershell -NoProfile -ExecutionPolicy Bypass -File .agents/skills/aero7-deploy-verify/scripts/remote_ops.ps1 -Action ui -UiScene click -ExtraArgs "1280 705"

# Full closed loop: build + BYOA + incremental sync + remote UI trigger + lossless 2560x1440 PNG capture (+ optional Win7 capture & cleanup)
powershell -NoProfile -ExecutionPolicy Bypass -File .agents/skills/aero7-deploy-verify/scripts/remote_ops.ps1 -Action visual-loop -Target explorer -UiScene explorer -CleanupAfter -OutPath build/captures/explorer.png
powershell -NoProfile -ExecutionPolicy Bypass -File .agents/skills/aero7-deploy-verify/scripts/remote_ops.ps1 -Action visual-loop -Target apps -UiScene shutdown -ExtraArgs "--action logout" -AlsoCaptureWin7 -CleanupAfter -OutPath build/captures/shutdown.png
```
