//! Server-side implementation of the custom `aero_dwm_v1` Wayland protocol
//! (`DwmExtendFrameIntoClientArea`, `DwmEnableBlurBehindWindow`, window flags, and live colorization).

use aero7_dwm_protocol::{
    AeroWindowFlags, CaptionButtonMask, DEFAULT_WIN7_COLORIZATION_ARGB, DEFAULT_WIN7_INTENSITY_PCT,
    ExtendedFrameMargins, ThumbnailClip,
    server::{
        aero_dwm_manager_v1::{self, AeroDwmManagerV1},
        aero_dwm_surface_v1::{self, AeroDwmSurfaceV1},
    },
};
use smithay::{
    reexports::wayland_server::{
        Client, DataInit, Dispatch, DisplayHandle, GlobalDispatch, New, Resource,
        protocol::wl_surface::WlSurface,
    },
    utils::{Logical, Rectangle},
    wayland::compositor::{RectangleKind, get_region_attributes},
};
use tracing::{debug, info};

use crate::state::Aero7DwmState;

/// Server global holder for `aero_dwm_manager_v1` with live multi-client colorization broadcast.
pub struct AeroDwmProtocolState {
    #[allow(dead_code)]
    global: smithay::reexports::wayland_server::backend::GlobalId,
    pub colorization_argb: u32,
    pub opaque_blend: bool,
    pub intensity_pct: u32,
    bound_surfaces: Vec<AeroDwmSurfaceV1>,
}

impl AeroDwmProtocolState {
    pub fn new(dh: &DisplayHandle, initial_argb: u32, opaque_blend: bool, intensity_pct: u32) -> Self {
        let global = dh.create_global::<Aero7DwmState, AeroDwmManagerV1, ()>(2, ());
        info!(
            argb = format_args!("0x{initial_argb:08X}"),
            intensity_pct,
            "Advertised custom Wayland global `aero_dwm_manager_v1` (v2, backward-compatible with v1)"
        );
        Self {
            global,
            colorization_argb: initial_argb,
            opaque_blend,
            intensity_pct,
            bound_surfaces: Vec::new(),
        }
    }

    /// Broadcast updated Win7 colorization (`WM_DWMCOLORIZATIONCOLORCHANGED`) to all live clients.
    pub fn broadcast_colorization(&mut self, argb: u32, opaque_blend: bool, intensity_pct: u32) {
        self.colorization_argb = argb;
        self.opaque_blend = opaque_blend;
        self.intensity_pct = intensity_pct;
        self.bound_surfaces.retain(|res| res.is_alive());
        for res in &self.bound_surfaces {
            res.colorization_changed(argb, u32::from(opaque_blend), intensity_pct);
        }
        info!(
            argb = format_args!("0x{argb:08X}"),
            clients = self.bound_surfaces.len(),
            "Broadcast aero_dwm_v1 colorization_changed to connected native apps"
        );
    }

    #[allow(dead_code)]
    pub fn default_colorization() -> (u32, bool, u32) {
        (DEFAULT_WIN7_COLORIZATION_ARGB, false, DEFAULT_WIN7_INTENSITY_PCT)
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
                dwm_surface.colorization_changed(
                    state.aero_dwm_protocol.colorization_argb,
                    u32::from(state.aero_dwm_protocol.opaque_blend),
                    state.aero_dwm_protocol.intensity_pct,
                );
                state.aero_dwm_protocol.bound_surfaces.retain(|r| r.is_alive());
                state.aero_dwm_protocol.bound_surfaces.push(dwm_surface);
                debug!(surface_id = ?surface.id(), "Bound aero_dwm_surface_v1 to wl_surface");
            }
            aero_dwm_manager_v1::Request::Destroy => {}
            _ => {}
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
                let margins = ExtendedFrameMargins::new(left, right, top, bottom);
                state.set_surface_extended_frame(surface, margins);
                info!(
                    surface_id = ?surface.id(),
                    left,
                    right,
                    top,
                    bottom,
                    "aero_dwm_v1::extend_frame_into_client_area applied"
                );
            }
            aero_dwm_surface_v1::Request::SetBlurBehind { enable, region } => {
                let rects: Vec<Rectangle<i32, Logical>> = if enable != 0 {
                    region
                        .as_ref()
                        .map(|reg| {
                            get_region_attributes(reg)
                                .rects
                                .into_iter()
                                .filter_map(|(kind, rect)| {
                                    (matches!(kind, RectangleKind::Add)
                                        && rect.size.w > 0
                                        && rect.size.h > 0)
                                        .then_some(rect)
                                })
                                .collect()
                        })
                        .unwrap_or_default()
                } else {
                    Vec::new()
                };
                let rect_count = rects.len();
                state.set_surface_blur_behind(surface, enable != 0, rects);
                info!(
                    surface_id = ?surface.id(),
                    enable = enable != 0,
                    region_rects = rect_count,
                    "aero_dwm_v1::set_blur_behind applied"
                );
            }
            aero_dwm_surface_v1::Request::SetWindowFlags {
                flags,
                corner_radius_px,
            } => {
                let parsed = AeroWindowFlags::from_raw(flags, corner_radius_px);
                state.set_surface_window_flags(surface, parsed);
                debug!(surface_id = ?surface.id(), ?parsed, "aero_dwm_v1::set_window_flags applied");
            }
            aero_dwm_surface_v1::Request::SetCaptionButtonMask { mask } => {
                let parsed = CaptionButtonMask::from_raw(mask);
                state.set_surface_caption_mask(surface, parsed);
                debug!(surface_id = ?surface.id(), ?parsed, "aero_dwm_v1(v2)::set_caption_button_mask applied");
            }
            aero_dwm_surface_v1::Request::SetWindowIcon { icon_name } => {
                state.set_surface_custom_icon(surface, icon_name);
            }
            aero_dwm_surface_v1::Request::SetTaskbarProgress {
                state: pstate,
                value_permille,
            } => {
                state.set_surface_taskbar_progress(surface, pstate, value_permille);
            }
            aero_dwm_surface_v1::Request::SetOverlayIcon {
                icon_name,
                badge_count,
            } => {
                state.set_surface_overlay_icon(surface, icon_name, badge_count);
            }
            aero_dwm_surface_v1::Request::FlashWindow { count, continuous } => {
                state.set_surface_flash_window(surface, count > 0 || continuous != 0);
            }
            aero_dwm_surface_v1::Request::SetThumbnailClip {
                x,
                y,
                width,
                height,
            } => {
                state.set_surface_thumbnail_clip(surface, ThumbnailClip::from_raw(x, y, width, height));
            }
            aero_dwm_surface_v1::Request::Destroy => {
                state.set_surface_extended_frame(surface, ExtendedFrameMargins::default());
                state.set_surface_blur_behind(surface, false, Vec::new());
            }
            _ => {}
        }
    }
}
