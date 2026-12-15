---
name: aero7-dwm-compositor
description: >-
  Develop, build, and verify the standalone Rust/Smithay 0.7 Windows 7 DWM-inspired Wayland
  compositor (aero7-dwm/): DRM/KMS & Winit dual backends, GLES 3.2 Dual-Kawase FBO frosted glass,
  Win7 SSD frames/animations/Flip 3D, aero_dwm_v1 Wayland protocol, XWayland 24.1.9, and NVIDIA
  GTX 750 Ti Explicit Sync. Do NOT use for GNOME Shell GJS extensions, GTK4 app internals, or potplayer-linux.
---

# Aero7 DWM Compositor (`aero7-dwm/` — Rust / Smithay 0.7 · ADR-0004 精简 2A)

Official dual-session Windows 7 DWM Wayland compositor targeting **AlmaLinux 10.3** (`Rust 1.97.1`, `Smithay 0.7.0`, `GLES 3.2 / glow`, `XWayland 24.1.9`, **NVIDIA GTX 750 Ti `GM107` / 2 GiB VRAM / `580+`** @ `2560×1440 @ 74.6Hz`). Coexists alongside GNOME 49 Aero7 mainline under **ADR-0004 (L13–L16)** with **Scheme I (In-Compositor Modular Rust Shell + Shared 22 MiB FBO)** locked. See [`aero7-dwm/ROADMAP.md`](../../../aero7-dwm/ROADMAP.md) and [`docs/adr/0004-aero7-dwm-dual-session-and-protocol-bridge.md`](../../../docs/adr/0004-aero7-dwm-dual-session-and-protocol-bridge.md).

## Token-Saving Workflow

1. **Outline before reading large `.rs` files** (`state.rs` >1.3k L, `render/mod.rs`, `shaders.rs`, `shell_ui.rs`, `aero7_dwm_demo.rs`):
   ```powershell
   python .agents/skills/aero7-dwm-compositor/scripts/rs_outline.py --summary
   python .agents/skills/aero7-dwm-compositor/scripts/rs_outline.py aero7-dwm/src/state.rs --filter "focus|snap|flip"
   ```
   Then call `read_file` with exact `StartLine`/`EndLine`.
2. **Consult Tier-2 references only when needed**:
   - GTX 750 Ti / NVIDIA 580 hardware guardrails & 22 MiB Ping-Pong FBO VRAM budget: [smithay-nvidia-gotchas.md](./references/smithay-nvidia-gotchas.md)
   - Crate topology, `aero_dwm_v1.xml` protocol contract, CLI test hooks & PoC milestones: [protocol-and-architecture.md](./references/protocol-and-architecture.md)
3. **Pre-flight locally (<1s), then build/test/capture remotely in 1 command** (reuses warm `/home/d/aero7-dwm-build/target` cache):
   ```powershell
   python .agents/skills/aero7-dwm-compositor/scripts/dwm_preflight.py
   powershell -NoProfile -ExecutionPolicy Bypass -File .agents/skills/aero7-dwm-compositor/scripts/dwm_ops.ps1 -Action test
   powershell -NoProfile -ExecutionPolicy Bypass -File .agents/skills/aero7-dwm-compositor/scripts/dwm_ops.ps1 -Action nested -ExitAfterMs 6500 -OutPath build/captures/dwm_nested.png
   powershell -NoProfile -ExecutionPolicy Bypass -File .agents/skills/aero7-dwm-compositor/scripts/dwm_ops.ps1 -Action kms-test -ExitAfterMs 7000 -OutPath build/captures/dwm_kms.png
   ```

## Non-Negotiable Invariants

- **Dual-Session Coexistence & L14 Protocol Bridge (ADR-0004)**: NEVER break GNOME 49 mainline (`src/`, `tokens/`, `tests/`), `potplayer-linux/`, `wgestures-linux/`, or online production services (`nginx`, `postgresql`, `photogallery@*`, `frpc-photogallery`). Cooperative `aero_dwm_v1` integration in `src/apps/common/aero7_dwm_bridge.py` + `aero7_window.py` is authorized under L14 ONLY as an optional zero-pip runtime probe that stays a silent no-op under GNOME 49. Shell architecture is locked to **Scheme I (in-compositor modular Rust `shell/` sharing the 22 MiB FBO pyramid)**. Always develop daily in `--nested` (Track A) and validate full-speed on spare VT `--kms` or `aero7-dwm.desktop` (Track B) with guaranteed `chvt` return.
- **GTX 750 Ti (2 GiB VRAM / NVIDIA 580) 6 Hardware Guardrails**:
  1. Keep `linux-drm-syncobj-v1` Explicit Sync (`DrmSyncobjState`) enabled for both Wayland and `XWayland 24.1.9`.
  2. Fallback GBM allocation to `DRM_FORMAT_MOD_INVALID` when `16Bx2` tiled modifiers fail on Maxwell `GM107`.
  3. Never issue per-frame `GL_TIMESTAMP` queries (avoids NVIDIA 580 driver timestamp array growth).
  4. Align DRM hardware cursor planes to `64×64` and auto-fallback to GLES composited cursor on `EINVAL`.
  5. Strictly cap blur VRAM via shared half-res Ping-Pong FBOs (`~22 MiB` total, never per-window full-res FBOs) and LRU-capped `320×200` minimized thumbnails (`<= 64` windows / `16 MiB`).
  6. Handle `systemd-logind` / `libseat` `PauseDevice`/`ResumeDevice` cleanly so VT switching never deadlocks DRM Master.
- **ADR-0003 & Win7 Optical Truth**:
  - Physical scale `1.0×` integer (`2560×1440`), Win7 125% logical geometry (`AERO_BEZEL_PX=9`, `AERO_TITLEBAR_H_PX=36`, `AERO_TASKBAR_H_PX=50`, `AERO_CORNER_RADIUS_PX=8.0`, caption `34/34/54 × 24px`, hover `225ms in / 1000ms out`).
  - Optical calibration: Active `α=0.2582`, transmit `(0.631, 0.743, 0.852)`, tint `RGB(51,96,200)`, `σ=3.45px`; Backdrop `α=0.0745`, transmit `(0.915, 0.925, 0.935)`, tint `RGB(178,186,196)`, `σ=2.80px`.
- **Protocol Backward Compatibility**: Changes to `protocols/aero_dwm_v1.xml` MUST preserve v1 requests/events, stay synced across `src/protocols/aero_dwm.rs`, `aero7_dwm_demo.rs`, and any GTK4 client glue, and remain optional for standard Wayland/XWayland apps.
- **Git & Performance Discipline**: Never commit `aero7-dwm/target/` (gitignored). Log bare-metal FPS/VRAM/latency milestones in `docs/PERFORMANCE_LOG.md`.
