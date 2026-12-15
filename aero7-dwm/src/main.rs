//! Aero7 DWM — Windows 7 DWM-inspired Wayland Compositor (v0.3.0 / PoC-0..PoC-3).
//!
//! Features:
//!   - Dual backends: Nested Winit & Bare-Metal DRM/KMS (`linux-drm-syncobj-v1` Explicit Sync on NVIDIA GTX 750 Ti)
//!   - Multi-Pass Offscreen FBO Dual-Kawase Frosted Glass (true live backdrop blur behind windows, Superbar & Start Menu)
//!   - Custom `aero_dwm_v1` Wayland protocol (`DwmExtendFrameIntoClientArea`, `DwmEnableBlurBehindWindow`, colorization)
//!   - Native Win7 SSD frames (8-dir resize, `225ms/1000ms` caption glow, Pango/Cairo white-halo titles, soft drop shadows)
//!   - 75fps GPU DWM animations, Aero Snap, 64-window LRU thumbnail cache, hardware 3D perspective Flip 3D & interactive Shell
//!   - Rootless XWayland (`24.1.9`) + `X11Wm`, Wayland↔X11 clipboard, `text-input-v3`, `wlr-layer-shell` & `xdg-activation`

mod backend;
mod config;
mod input;
mod protocols;
mod render;
mod state;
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
