//! Server-side implementation of the custom `aero_dwm_v1` Wayland protocol
//! (`DwmExtendFrameIntoClientArea`, `DwmEnableBlurBehindWindow`, window flags, and live colorization).

use smithay::reexports::wayland_server::{
    Client, DataInit, Dispatch, DisplayHandle, GlobalDispatch, New, Resource,
    protocol::wl_surface::WlSurface,
};
use tracing::{debug, info};

use crate::state::Aero7DwmState;

/// Generated `aero_dwm_v1` server bindings directly from `protocols/aero_dwm_v1.xml`.
pub mod generated {
    use wayland_server;
    use wayland_server::protocol::*;

    pub mod __interfaces {
        use wayland_server::protocol::__interfaces::*;
        wayland_scanner::generate_interfaces!("./protocols/aero_dwm_v1.xml");
    }
    use self::__interfaces::*;

    wayland_scanner::generate_server_code!("./protocols/aero_dwm_v1.xml");
}

pub use generated::{
    aero_dwm_manager_v1::{self, AeroDwmManagerV1},
    aero_dwm_surface_v1::{self, AeroDwmSurfaceV1},
};

/// Win7 `DwmExtendFrameIntoClientArea` logical pixel margins into the client area.
/// Passing `-1` on any edge enables Win7 "Sheet of Glass" (full-client frosted glass backdrop).
#[derive(Debug, Clone, Copy, PartialEq, Eq, Default)]
pub struct ExtendedFrameMargins {
    pub left: i32,
    pub right: i32,
    pub top: i32,
    pub bottom: i32,
}

impl ExtendedFrameMargins {
    pub fn is_active(&self) -> bool {
        self.is_sheet_of_glass()
            || self.left > 0
            || self.right > 0
            || self.top > 0
            || self.bottom > 0
    }

    pub fn is_sheet_of_glass(&self) -> bool {
        self.left < 0 || self.right < 0 || self.top < 0 || self.bottom < 0
    }

    /// Resolve effective logical pixel margins for a given client area size.
    pub fn resolved_for_client(&self, client_w: i32, client_h: i32) -> [f32; 4] {
        if self.is_sheet_of_glass() {
            return [client_w as f32, client_w as f32, client_h as f32, client_h as f32];
        }
        [
            self.left.clamp(0, client_w) as f32,
            self.right.clamp(0, client_w) as f32,
            self.top.clamp(0, client_h) as f32,
            self.bottom.clamp(0, client_h) as f32,
        ]
    }
}

/// Bitmask flags matching `aero_dwm_surface_v1::set_window_flags`.
#[derive(Debug, Clone, Copy, Default, PartialEq, Eq)]
pub struct AeroWindowFlags {
    pub always_on_top: bool,
    pub skip_taskbar: bool,
    pub disable_peek: bool,
    pub custom_corner_radius: Option<i32>,
}

/// Server global holder for `aero_dwm_manager_v1`.
pub struct AeroDwmProtocolState {
    #[allow(dead_code)]
    global: smithay::reexports::wayland_server::backend::GlobalId,
    pub colorization_argb: u32,
    pub opaque_blend: bool,
    pub intensity_pct: u32,
}

impl AeroDwmProtocolState {
    pub fn new(dh: &DisplayHandle) -> Self {
        let global = dh.create_global::<Aero7DwmState, AeroDwmManagerV1, ()>(1, ());
        info!("Advertised custom Wayland global `aero_dwm_manager_v1` (v1)");
        Self {
            global,
            // Calibrated Win7 Sky Blue ARGB (`#C43360C8` -> alpha 0xC4, R 51, G 96, B 200)
            colorization_argb: 0xC433_60C8,
            opaque_blend: false,
            intensity_pct: 62,
        }
    }
}

impl GlobalDispatch<AeroDwmManagerV1, ()> for Aero7DwmState {
    fn bind(
        _state: &mut Self,
        _handle: &DisplayHandle,
        _client: &Client,
        resource: New<AeroDwmManagerV1>,
        _global_data: &(),
        data_init: &mut DataInit<'_, Self>,
    ) {
        data_init.init(resource, ());
    }
}

impl Dispatch<AeroDwmManagerV1, ()> for Aero7DwmState {
    fn request(
        state: &mut Self,
        _client: &Client,
        _resource: &AeroDwmManagerV1,
        request: aero_dwm_manager_v1::Request,
        _data: &(),
        _dhandle: &DisplayHandle,
        data_init: &mut DataInit<'_, Self>,
    ) {
        match request {
            aero_dwm_manager_v1::Request::GetSurfaceDwm { id, surface } => {
                let dwm_surface = data_init.init(id, surface.clone());
                // Immediately broadcast current Win7 colorization (WM_DWMCOLORIZATIONCOLORCHANGED parity)
                dwm_surface.colorization_changed(
                    state.aero_dwm_protocol.colorization_argb,
                    u32::from(state.aero_dwm_protocol.opaque_blend),
                    state.aero_dwm_protocol.intensity_pct,
                );
                debug!(surface_id = ?surface.id(), "Bound aero_dwm_surface_v1 to wl_surface");
            }
            aero_dwm_manager_v1::Request::Destroy => {}
        }
    }
}

impl Dispatch<AeroDwmSurfaceV1, WlSurface> for Aero7DwmState {
    fn request(
        state: &mut Self,
        _client: &Client,
        _resource: &AeroDwmSurfaceV1,
        request: aero_dwm_surface_v1::Request,
        surface: &WlSurface,
        _dhandle: &DisplayHandle,
        _data_init: &mut DataInit<'_, Self>,
    ) {
        match request {
            aero_dwm_surface_v1::Request::ExtendFrameIntoClientArea {
                left,
                right,
                top,
                bottom,
            } => {
                let margins = ExtendedFrameMargins {
                    left,
                    right,
                    top,
                    bottom,
                };
                state.set_surface_extended_frame(surface, margins);
                info!(
                    surface_id = ?surface.id(),
                    left, right, top, bottom,
                    "aero_dwm_v1: extend_frame_into_client_area applied"
                );
            }
            aero_dwm_surface_v1::Request::SetBlurBehind { enable, region: _ } => {
                state.set_surface_blur_behind(surface, enable != 0);
                info!(
                    surface_id = ?surface.id(),
                    enable = (enable != 0),
                    "aero_dwm_v1: set_blur_behind applied"
                );
            }
            aero_dwm_surface_v1::Request::SetWindowFlags {
                flags,
                corner_radius_px,
            } => {
                let wf = AeroWindowFlags {
                    always_on_top: (flags & 1) != 0,
                    skip_taskbar: (flags & 2) != 0,
                    disable_peek: (flags & 4) != 0,
                    custom_corner_radius: if corner_radius_px >= 0 {
                        Some(corner_radius_px)
                    } else {
                        None
                    },
                };
                state.set_surface_window_flags(surface, wf);
                debug!(surface_id = ?surface.id(), ?wf, "aero_dwm_v1: set_window_flags applied");
            }
            aero_dwm_surface_v1::Request::Destroy => {}
        }
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn test_extended_margins_explorer_navbar() {
        let m = ExtendedFrameMargins {
            left: 0,
            right: 0,
            top: 58,
            bottom: 0,
        };
        assert!(m.is_active());
        assert!(!m.is_sheet_of_glass());
        assert_eq!(m.resolved_for_client(800, 500), [0.0, 0.0, 58.0, 0.0]);
    }

    #[test]
    fn test_extended_margins_sheet_of_glass() {
        let m = ExtendedFrameMargins {
            left: -1,
            right: -1,
            top: -1,
            bottom: -1,
        };
        assert!(m.is_active());
        assert!(m.is_sheet_of_glass());
        assert_eq!(m.resolved_for_client(640, 400), [640.0, 640.0, 400.0, 400.0]);
    }
}
