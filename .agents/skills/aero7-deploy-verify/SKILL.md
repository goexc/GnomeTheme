---
name: aero7-deploy-verify
description: >-
  Run local pre-flight checks, build dist/ with BYOA overrides, deploy or incrementally sync
  Aero7 Glass Suite from Windows PowerShell 5.1 to the AlmaLinux 10.3 (GNOME 49) test VM,
  inspect remote journalctl logs, run DBus gsettings, smoke-test, or roll back GDM/theme.
  Do NOT use for potplayer-linux local unit tests.
---

# Aero7 Build, Pre-Flight & AlmaLinux 10.3 Remote Ops

Encapsulates Windows PowerShell 5.1 -> Git OpenSSH (`SSH_ASKPASS_REQUIRE=force`) -> AlmaLinux 10.3 (`GNOME 49` Wayland) delivery without hand-crafting shell/SSH boilerplate.

## Standard Workflow (Minimum Token Cost)

1. **Pre-flight locally first (<2s, catches errors before upload)**:
   ```powershell
   python .agents/skills/aero7-deploy-verify/scripts/preflight.py --scope all
   ```
   Use `--scope extension|themes|apps|assets|scripts` for targeted edits.
2. **Choose Incremental Sync vs Full Deploy**:
   - **Fast iteration (JS / CSS / Python app tweaks)** — skips re-uploading icons & wallpapers:
     ```powershell
     powershell -NoProfile -ExecutionPolicy Bypass -File .agents/skills/aero7-deploy-verify/scripts/remote_ops.ps1 -Action sync -Target extension
     powershell -NoProfile -ExecutionPolicy Bypass -File .agents/skills/aero7-deploy-verify/scripts/remote_ops.ps1 -Action sync -Target themes
     powershell -NoProfile -ExecutionPolicy Bypass -File .agents/skills/aero7-deploy-verify/scripts/remote_ops.ps1 -Action sync -Target explorer
     ```
   - **Full release / icons / cursors / wallpapers / desktop entries / GDM**:
     ```powershell
     powershell -NoProfile -ExecutionPolicy Bypass -File .agents/skills/aero7-deploy-verify/scripts/remote_ops.ps1 -Action deploy
     powershell -NoProfile -ExecutionPolicy Bypass -File .agents/skills/aero7-deploy-verify/scripts/remote_ops.ps1 -Action deploy -WithGdm
     ```
3. **Verify remotely in 1 command**:
   ```powershell
   powershell -NoProfile -ExecutionPolicy Bypass -File .agents/skills/aero7-deploy-verify/scripts/remote_ops.ps1 -Action logs -Since "5 min ago" -Lines 50
   powershell -NoProfile -ExecutionPolicy Bypass -File .agents/skills/aero7-deploy-verify/scripts/remote_ops.ps1 -Action status
   powershell -NoProfile -ExecutionPolicy Bypass -File .agents/skills/aero7-deploy-verify/scripts/remote_ops.ps1 -Action gsettings -AeroKey glass-tint-color
   ```
4. **Autonomous Visual Closed-Loop (VMware Workstation 2560×1440 Lossless Capture + Wayland UI Trigger)**:
   ```powershell
   # Host-side lossless 2560x1440 capture of AlmaLinux and/or Windows 7 VM (zero Wayland popups)
   powershell -NoProfile -ExecutionPolicy Bypass -File .agents/skills/aero7-deploy-verify/scripts/remote_ops.ps1 -Action capture -Vm both -OutPath build/captures/compare.png
   # One-command hot-sync + remote Wayland UI trigger (/dev/uinput or detached app) + 2560x1440 PNG capture
   powershell -NoProfile -ExecutionPolicy Bypass -File .agents/skills/aero7-deploy-verify/scripts/remote_ops.ps1 -Action visual-loop -Target apps -UiScene shutdown -ExtraArgs "--action logout" -CleanupAfter -OutPath build/captures/shutdown.png
   powershell -NoProfile -ExecutionPolicy Bypass -File .agents/skills/aero7-deploy-verify/scripts/remote_ops.ps1 -Action visual-loop -SkipSync -UiScene start-menu -CleanupAfter -OutPath build/captures/start.png
   ```
5. **Consult remote quirks & rollback procedures when needed**:
   - Wayland reload semantics, DBus session rules, VMware capture config, GDM rollback, troubleshooting: [remote-ops.md](./references/remote-ops.md)

## Non-Negotiable Invariants

- **Credential Isolation**: `remote_ops.ps1` reads host/credentials strictly from gitignored `deploy.local.json` (fallback: `AERO7_*` env vars or gitignored `AGENTS.md`). Never hardcode IPs or passwords in tracked files.
- **PowerShell 5.1 Syntax**: Never use `&&` or `||` in local commands; use `;` and check `$LASTEXITCODE`.
- **DBus User Execution**: Always run remote user-session `gsettings`/`gnome-extensions` via `runuser -u <user> -- env XDG_RUNTIME_DIR=/run/user/<uid> DBUS_SESSION_BUS_ADDRESS=unix:path=/run/user/<uid>/bus ...` (avoid `su -` triggering login scripts).
- **Safe Rollback**: Use `-Action rollback` (add `-RestoreGdm` if GDM was patched) — never delete `.aero7-backup` files manually.
