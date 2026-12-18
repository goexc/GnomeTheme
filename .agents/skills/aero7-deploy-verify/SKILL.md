---
name: aero7-deploy-verify
description: >-
  Run local pre-flight checks, build dist/ with BYOA overrides, deploy or incrementally sync
  Aero7 Glass Suite from Windows PowerShell 5.1 to the AlmaLinux 10.3 (GNOME 49) target host
  (bare-metal LAN server), inspect remote journalctl logs, run DBus gsettings, smoke-test,
  capture lossless KMS screenshots, or roll back GDM/theme. Do NOT use for potplayer-linux local unit tests.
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
4. **Autonomous Visual & Dynamic Motion Closed-Loop (Win7 Static/Dynamic Oracle + Bare-Metal KMS 60fps + Pure-Stdlib Diff)**:
   ```powershell
   # Zero-popup lossless 2560x1440 capture: AlmaLinux via SSH ffmpeg kmsgrab, Win7 via VMware vmrun
   powershell -NoProfile -ExecutionPolicy Bypass -File .agents/skills/aero7-deploy-verify/scripts/remote_ops.ps1 -Action capture -Vm both -OutPath build/captures/compare.png
   # Win7 Oracle: UxTheme transition ms + DWM/SPI readout, DWM glass optical calibration, automated scene & geometry
   powershell -NoProfile -ExecutionPolicy Bypass -File .agents/skills/aero7-deploy-verify/scripts/remote_ops.ps1 -Action win7-uxtheme
   powershell -NoProfile -ExecutionPolicy Bypass -File .agents/skills/aero7-deploy-verify/scripts/remote_ops.ps1 -Action win7-calibrate
   powershell -NoProfile -ExecutionPolicy Bypass -File .agents/skills/aero7-deploy-verify/scripts/remote_ops.ps1 -Action win7-scene -Win7Scene start-menu -CleanupAfter
   # Synchronized high-FPS ROI motion capture & dual-host Filmstrip comparison
   powershell -NoProfile -ExecutionPolicy Bypass -File .agents/skills/aero7-deploy-verify/scripts/remote_ops.ps1 -Action win7-motion -Win7Scene start-menu -Roi "0,760,600,680" -DurationMs 900 -TriggerDelayMs 150 -CleanupAfter
   powershell -NoProfile -ExecutionPolicy Bypass -File .agents/skills/aero7-deploy-verify/scripts/remote_ops.ps1 -Action alma-motion -UiScene start-menu -Roi "0,760,600,680" -DurationMs 900 -TriggerDelayMs 150 -CleanupAfter
   python .agents/skills/aero7-deploy-verify/scripts/visual_diff.py filmstrip-compare --win7-manifest build/oracle/win7_motion_start-menu/motion_manifest.json --alma-manifest build/oracle/alma_motion_start-menu/motion_manifest.json --out build/oracle/dual_start-menu
   # Validate & score the Win7 Aero Glass 90% coverage matrix
   python .agents/skills/aero7-deploy-verify/scripts/win7_coverage_report.py --strict
   # Run 5-scene GNOME 49 optical regression guardrail (Desktop, Start Menu, Windows, Lock Screen, GDM vs Win7 2K)
   powershell -NoProfile -ExecutionPolicy Bypass -File .agents/skills/aero7-deploy-verify/scripts/remote_ops.ps1 -Action optical-audit -OutPath build/captures/audit_5scenes
   ```
5. **Consult remote quirks & rollback procedures when needed**:
   - Wayland reload semantics, DBus session rules, VMware capture config, GDM rollback, troubleshooting: [remote-ops.md](./references/remote-ops.md)

## Non-Negotiable Invariants

- **Credential Isolation**: `remote_ops.ps1` reads host/credentials strictly from gitignored `deploy.local.json` (fallback: `AERO7_*` env vars or gitignored `AGENTS.md`). Never hardcode IPs or passwords in tracked files.
- **PowerShell 5.1 Syntax**: Never use `&&` or `||` in local commands; use `;` and check `$LASTEXITCODE`.
- **DBus User Execution**: Always run remote user-session `gsettings`/`gnome-extensions` via `runuser -u <user> -- env XDG_RUNTIME_DIR=/run/user/<uid> DBUS_SESSION_BUS_ADDRESS=unix:path=/run/user/<uid>/bus ...` (avoid `su -` triggering login scripts).
- **Safe Rollback**: Use `-Action rollback` (add `-RestoreGdm` if GDM was patched) — never delete `.aero7-backup` files manually.
- **Dual-Dimension Evaluation & 5-Scene Optical Gate (`docs/EVALUATION_STANDARD.md`)**: Every GNOME 49 or `aero7-dwm` delivery must report independent `(M, R, Effective = min(M, R), Veto, Grade)` scorecards (never average `M` & `R`, never substitute `aero7-dwm` captures for GNOME 49, and zero P0 Vetoes `V1–V6`). Any edit to `src/extension/`, `src/logon/`, `src/themes/`, or GTK4 window chrome MUST pass live 5-scene 2K capture + `-Action optical-audit`.
