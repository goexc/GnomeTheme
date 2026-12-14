---
name: wgestures-linux-dev
description: >-
  Develop, debug, and test the standalone wgestures-linux/ subproject (1:1 WGestures 1.8.5.0
  port for stock AlmaLinux 10 GNOME 47-49 Wayland): C11 evdev/uinput inputd daemon, GNOME Shell
  GJS ESM overlay/context extension, Python 3.12 gesture parser + 12 commands + liblua 5.4,
  light-flat GTK4 settings UI, bilingual zh-CN/en i18n, and install/RPM packaging.
  Do NOT use for Aero7 Glass theme/apps or potplayer-linux.
---

# WGestures for Linux (Standalone AlmaLinux 10 GNOME Subproject)

Completely independent from Aero7 Glass (`wgestures-linux/`). Must work out of the box on stock **AlmaLinux 10.3 GNOME 49 Wayland** AND coexist peacefully with Aero7 Glass if installed.

## Mandatory Read-Before-Code Checklist

Before editing ANY code inside `wgestures-linux/`, read the governance files for your assigned track:
1. Master Roadmap & Track boundaries: `wgestures-linux/ROADMAP.md`
2. Architecture Locks (L1–L6) & DoD: `wgestures-linux/docs/CHARTER.md`
3. Frozen IPC / D-Bus / JSON Contracts: `wgestures-linux/docs/PROTOCOL_CONTRACTS.md`
4. 1:1 Algorithms, Presets & Light-Flat UI Spec: `wgestures-linux/docs/FEATURE_SPEC.md`

## Non-Negotiable Invariants

- **Three-Layer Hybrid Split (L1–L2)**:
  - `inputd/` (C11) handles `EVIOCGRAB` + `/dev/uinput` trigger withholding/replay, gesture modifiers, Super-key trigger, and key injection. **ALWAYS pass `REL_X`/`REL_Y` directly to `/dev/uinput` untouched** so cursor acceleration stays native and Shell coordinates stay drift-free.
  - `shell-extension/` (`wgestures-shell@wgestures-linux`, GJS ESM) handles multi-monitor click-through Cairo trail + HUD overlay, window-under-cursor/fullscreen introspection, 4 hot corners + 4 rub edges, `Meta.Window` actions, clipboard bridge, modal crosshair `PickWindow()`, and top-bar tray indicator.
  - `daemon/` + `ui/` (Python 3.12 + PyGObject GTK 4.16 + `ctypes` `liblua-5.4.so`) handles recognition, 12 commands, config, and light-flat UI.
- **Mode A Security & Anti-Lockout (L3)**:
  - Never run Python/Lua/UI as root and never require adding desktop users to `input` group.
  - `inputd` runs via dedicated udev rule + `systemd` service, authenticates `/run/wgestures/inputd.sock` via `SO_PEERCRED` active graphical session UID, enforces a **500ms watchdog fallback to full passthrough**, ignores touchpads by default, and pauses automatically on lock screen.
  - `shell-extension/metadata.json` MUST use `"session-modes": ["user"]` ONLY (never `"unlock-dialog"`).
- **Zero External Dependencies & Clean-Room Hygiene (L4, L6)**:
  - Zero third-party `pip` dependencies (Python stdlib + EL10 PyGObject + system `liblua-5.4.so` only).
  - Do NOT implement Windows `.wg2`/`.wgb` import; use native Linux JSON schema v1 (`~/.config/wgestures-linux/`).
  - Never copy Windows binaries/icons/PNGs into `wgestures-linux/`; all icons/illustrations must be original SVGs.
  - All scripts, C/Python/JS/CSS/JSON/systemd/udev files MUST use **Unix LF (`\n`)** line endings.
- **Light-Flat UI & Bilingual Parity (L5–L6)**:
  - Follow original WGestures light flat aesthetic (`#FFFFFF` / `#F5F7FA` / `#1FA9E0` / `1px #DCE1E8`, compact 4-tab layout, isolated from dark/Aero7 themes).
  - Keep `zh-CN` and `en` i18n keys 100% aligned with live switching.
- **Parallel Track Discipline**:
  - Strictly stay inside your assigned track's directory (`inputd/`, `shell-extension/`, `daemon/`, `ui/`+`assets/`, or `tests/`+`packaging/`). Never modify root `ROADMAP.md` or unilaterally alter `docs/PROTOCOL_CONTRACTS.md`.
