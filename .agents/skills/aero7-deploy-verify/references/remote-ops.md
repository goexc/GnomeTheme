# AlmaLinux 10.3 / GNOME 49 Remote Ops & Troubleshooting Reference

## 1. Local Deployment Configuration (`deploy.local.json`)

`scripts/remote_ops.ps1` reads machine-specific credentials strictly from gitignored `deploy.local.json` at repo root (fallback: `AERO7_*` environment variables, or gitignored `AGENTS.md`):

```json
{
  "host": "<target-ip>",
  "target_type": "baremetal",
  "capture_mode": "kmsgrab",
  "ssh_user": "root",
  "ssh_password": "<password>",
  "desktop_user": "d",
  "desktop_uid": "1000",
  "ssh_exe": "D:\\Program Files\\Git\\usr\\bin\\ssh.exe",
  "scp_exe": "D:\\Program Files\\Git\\usr\\bin\\scp.exe",
  "vmware": {
    "vmrun_exe": "D:\\Program Files (x86)\\VMware\\VMware Workstation\\vmrun.exe",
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

## 5. Bare-Metal KMS / Win7 VMware Lossless Capture & Autonomous Visual Loop

`remote_ops.ps1` supports zero-popup `2560×1440` PNG pixel-level capture across the bare-metal AlmaLinux 10.3 host (via SSH `ffmpeg -f kmsgrab` when `capture_mode = "kmsgrab"` or `alma_vmx` is unset) and the Windows 7 reference VM (via VMware Workstation `vmrun -T ws captureScreen`), paired with pure-stdlib Linux `/dev/uinput` + detached Wayland launchers:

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

## 6. Win7 Static/Dynamic Oracle & Pure-Stdlib Visual Diff / Filmstrip Suite

To eliminate manual screenshot/eyeball guesswork for both static UI and dynamic animations, `remote_ops.ps1` pairs `win7_oracle.cs` (auto-compiled inside the Win7 VM as a zero-console `/target:winexe` via built-in `.NET csc.exe`) with `visual_diff.py` (pure Python 3 stdlib, zero pip deps) and `win7_coverage_report.py`:

```powershell
# 1) Direct Win7 UxTheme.dll transition durations (ms) + SPI flags + DWM registry readout
powershell -NoProfile -ExecutionPolicy Bypass -File .agents/skills/aero7-deploy-verify/scripts/remote_ops.ps1 -Action win7-uxtheme

# 2) Win7 DWM glass optical calibration (Black/White/1px-Step target -> invert real alpha, tint & Gaussian blur sigma)
powershell -NoProfile -ExecutionPolicy Bypass -File .agents/skills/aero7-deploy-verify/scripts/remote_ops.ps1 -Action win7-calibrate

# 3) Automated Win7 static scene staging + Win32/DWM geometry JSON (start-menu, win-p, explorer, alt-tab, flip3d, etc.)
powershell -NoProfile -ExecutionPolicy Bypass -File .agents/skills/aero7-deploy-verify/scripts/remote_ops.ps1 -Action win7-scene -Win7Scene win-p -CleanupAfter

# 4) High-FPS ROI dynamic motion capture on both Win7 VM & bare-metal AlmaLinux + aligned Filmstrip comparison
powershell -NoProfile -ExecutionPolicy Bypass -File .agents/skills/aero7-deploy-verify/scripts/remote_ops.ps1 -Action win7-motion -Win7Scene start-menu -Roi "0,760,600,680" -DurationMs 900 -TriggerDelayMs 150 -CleanupAfter
powershell -NoProfile -ExecutionPolicy Bypass -File .agents/skills/aero7-deploy-verify/scripts/remote_ops.ps1 -Action alma-motion -UiScene start-menu -Roi "0,760,600,680" -DurationMs 900 -TriggerDelayMs 150 -CleanupAfter
python .agents/skills/aero7-deploy-verify/scripts/visual_diff.py filmstrip-compare --win7-manifest build/oracle/win7_motion_start-menu/motion_manifest.json --alma-manifest build/oracle/alma_motion_start-menu/motion_manifest.json --out build/oracle/dual_start-menu

# 5) Static ROI 1x/3x side-by-side + error heatmap comparison
python .agents/skills/aero7-deploy-verify/scripts/visual_diff.py compare --win7 build/captures/win7.png --alma build/captures/alma.png --roi 0,1390,600,50 --zoom 3 --out build/oracle/diff_taskbar
```
