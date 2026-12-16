//! Aero7 DWM — Windows 7 DWM-inspired Wayland Compositor (v0.4.0 / Milestone Alpha).
//!
//! Architecture locked by ADR-0004 (L13–L16):
//!   - Cargo Workspace (`aero7-dwm-protocol` + modular `aero7-dwm`: `backend/`, `wm/`, `protocols/`, `render/`, `shell/`)
//!   - Dual backends: Nested Winit & Bare-Metal DRM/KMS (`linux-drm-syncobj-v1` Explicit Sync, event-driven idle damage skip)
//!   - Multi-Pass Offscreen FBO Dual-Kawase Frosted Glass over real PNG/BYOA desktop wallpapers
//!   - Scheme I In-Compositor Modular Rust Shell (Win7 Desktop Icons, 50px Superbar, 2-Column 5-Lang Start Menu, Context Menu, GSettings sync)
//!   - Custom `aero_dwm_v1` protocol (`DwmExtendFrameIntoClientArea`, `DwmEnableBlurBehindWindow`, flags, live `<16ms` colorization)
//!   - Alpha Wayland ecosystem: `ext-session-lock-v1`, `ext-idle-notify-v1`, `pointer-constraints`, `relative-pointer`, `fractional-scale 1.0x`,
//!     unconstrained cascading `xdg_popup`, `text-input-v3`, `wlr-layer-shell`, `xdg-activation`, and Rootless XWayland `24.1.9`

mod backend;
mod config;
mod input;
mod protocols;
mod render;
mod shell;
mod state;
mod wm;
mod xwayland;

use anyhow::Result;
use tracing_subscriber::EnvFilter;

use crate::config::{BackendMode, LaunchConfig};

fn main() -> Result<()> {
    let filter = EnvFilter::try_from_default_env()
        .unwrap_or_else(|_| EnvFilter::new("info,smithay=warn"));
    tracing_subscriber::fmt().with_env_filter(filter).init();

    let cfg = LaunchConfig::parse_args(std::env::args());

    match cfg.mode {
        BackendMode::NestedWinit => backend::winit::run(cfg),
        BackendMode::BareMetalKms => backend::udev::run(cfg),
    }
}
