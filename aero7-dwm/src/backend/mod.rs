//! Dual display backends for Aero7 DWM:
//! - `winit`: Nested Wayland window inside an existing GNOME desktop (rapid dev & visual audit)
//! - `udev`: Standalone bare-metal DRM/KMS + GBM + EGL + libseat + libinput + NVIDIA Explicit Sync

pub mod udev;
pub mod winit;
