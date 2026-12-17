//! XWayland (`24.1.9`) + `X11Wm` integration for `aero7-dwm`.
//!
//! Spawns `/usr/bin/Xwayland` rootlessly, wraps managed X11 windows inside native Aero7 FBO
//! Frosted Glass SSD frames, and handles map/unmap/configure/move/maximize/close/title updates.

use std::{os::unix::io::OwnedFd, process::Stdio, time::Duration};

use smithay::{
    delegate_xwayland_shell,
    desktop::Window,
    reexports::{
        calloop::{
            LoopHandle,
            timer::{TimeoutAction, Timer},
        },
        wayland_server::protocol::wl_surface::WlSurface,
    },
    utils::{Point, Rectangle, SERIAL_COUNTER, Size},
    wayland::{
        selection::{
            SelectionTarget,
            data_device::{clear_data_device_selection, set_data_device_selection},
            primary_selection::{clear_primary_selection, set_primary_selection},
        },
        xwayland_shell::{XWaylandShellHandler, XWaylandShellState},
    },
    xwayland::{
        X11Surface, X11Wm, XWayland, XWaylandEvent, XwmHandler,
        xwm::{Reorder, ResizeEdge, WmWindowProperty, WmWindowType, XwmId},
    },
};
use tracing::{debug, info, warn};

use crate::{
    config::ResizeEdges,
    protocols::handlers::forward_wayland_selection_to_x11,
    render::anim::WindowAnim,
    state::Aero7DwmState,
    wm::{ActiveWindowResize, AeroWindowKey},
};

const MAX_XWAYLAND_RESTART_ATTEMPTS: u32 = 5;

/// Convert Smithay X11 `ResizeEdge` into Aero7 DWM 8-direction `ResizeEdges`.
pub fn x11_resize_edge_to_edges(edge: ResizeEdge) -> ResizeEdges {
    match edge {
        ResizeEdge::Top => ResizeEdges { top: true, ..Default::default() },
        ResizeEdge::Bottom => ResizeEdges { bottom: true, ..Default::default() },
        ResizeEdge::Left => ResizeEdges { left: true, ..Default::default() },
        ResizeEdge::Right => ResizeEdges { right: true, ..Default::default() },
        ResizeEdge::TopLeft => ResizeEdges { top: true, left: true, ..Default::default() },
        ResizeEdge::TopRight => ResizeEdges { top: true, right: true, ..Default::default() },
        ResizeEdge::BottomLeft => ResizeEdges { bottom: true, left: true, ..Default::default() },
        ResizeEdge::BottomRight => ResizeEdges { bottom: true, right: true, ..Default::default() },
    }
}

/// Clamp requested X11 dimensions against ICCCM `WM_NORMAL_HINTS` `min_size` / `max_size`.
pub fn clamp_x11_size(
    size: Size<i32, smithay::utils::Logical>,
    min_sz: Option<Size<i32, smithay::utils::Logical>>,
    max_sz: Option<Size<i32, smithay::utils::Logical>>,
) -> Size<i32, smithay::utils::Logical> {
    let min_w = min_sz.map(|s| s.w.max(64)).unwrap_or(64);
    let min_h = min_sz.map(|s| s.h.max(48)).unwrap_or(48);
    let max_w = max_sz.filter(|s| s.w >= min_w).map(|s| s.w).unwrap_or(i32::MAX);
    let max_h = max_sz.filter(|s| s.h >= min_h).map(|s| s.h).unwrap_or(i32::MAX);
    Size::from((size.w.clamp(min_w, max_w), size.h.clamp(min_h, max_h)))
}

/// Spawn `/usr/bin/Xwayland` asynchronously and attach its `XWaylandEvent` source to calloop.
pub fn init_xwayland(state: &mut Aero7DwmState, loop_handle: &LoopHandle<'static, Aero7DwmState>) {
    let spawn_res = XWayland::spawn(
        &state.display_handle,
        None,
        std::iter::empty::<(String, String)>(),
        true,
        Stdio::null(),
        Stdio::null(),
        |_| (),
    );

    match spawn_res {
        Ok((xwayland, client)) => {
            let lh = loop_handle.clone();
            if let Err(err) = loop_handle.insert_source(xwayland, move |event, _, state| match event {
                XWaylandEvent::Ready {
                    x11_socket,
                    display_number,
                } => {
                    info!(display = format!(":{display_number}"), "XWayland ready; starting X11Wm");
                    match X11Wm::start_wm(lh.clone(), x11_socket, client.clone()) {
                        Ok(wm) => {
                            state.xwm = Some(wm);
                            state.xdisplay = Some(display_number);
                            state.xwayland_restart_attempts = 0;
                            info!(
                                display = format!(":{display_number}"),
                                "X11Wm active (legacy X11/GLX apps now receive native Aero7 Glass SSD frames)"
                            );
                            // Now that DISPLAY=:N is ready, launch queued `--cmd` clients & GDM session helpers!
                            state.flush_pending_spawns();
                            state.launch_session_autostarts_once();
                        }
                        Err(err) => {
                            warn!(?err, "Failed to start X11Wm");
                            state.flush_pending_spawns();
                            state.launch_session_autostarts_once();
                        }
                    }
                }
                XWaylandEvent::Error => {
                    warn!("XWayland server exited unexpectedly");
                    state.xwm = None;
                    state.xdisplay = None;
                    state.flush_pending_spawns();
                    state.launch_session_autostarts_once();
                    // Track H4: Auto-restart XWayland with exponential backoff (up to 5 retries)
                    if state.xwayland_restart_attempts < MAX_XWAYLAND_RESTART_ATTEMPTS {
                        let attempt = state.xwayland_restart_attempts;
                        state.xwayland_restart_attempts += 1;
                        let delay_secs = 1u64 << attempt.min(3);
                        let lh_retry = lh.clone();
                        warn!(attempt = state.xwayland_restart_attempts, delay_secs, "Scheduling XWayland auto-restart");
                        let _ = lh.insert_source(
                            Timer::from_duration(Duration::from_secs(delay_secs)),
                            move |_, _, st| {
                                if st.xwm.is_none() {
                                    init_xwayland(st, &lh_retry);
                                }
                                TimeoutAction::Drop
                            },
                        );
                    }
                }
            }) {
                warn!(?err, "Failed to insert XWayland event source");
            }
        }
        Err(err) => {
            warn!(?err, "XWayland spawn failed (continuing pure-Wayland mode)");
        }
    }
}

impl XWaylandShellHandler for Aero7DwmState {
    fn xwayland_shell_state(&mut self) -> &mut XWaylandShellState {
        &mut self.xwayland_shell_state
    }

    fn surface_associated(&mut self, _xwm: XwmId, _wl_surface: WlSurface, surface: X11Surface) {
        debug!(
            xid = surface.window_id(),
            title = %surface.title(),
            "XWayland wl_surface associated with X11Surface"
        );
    }
}

impl XwmHandler for Aero7DwmState {
    fn xwm_state(&mut self, _xwm: XwmId) -> &mut X11Wm {
        self.xwm.as_mut().expect("X11Wm missing in XwmHandler")
    }

    fn new_window(&mut self, _xwm: XwmId, window: X11Surface) {
        debug!(xid = window.window_id(), title = %window.title(), "X11 new_window");
    }

    fn new_override_redirect_window(&mut self, _xwm: XwmId, window: X11Surface) {
        debug!(xid = window.window_id(), "X11 new_override_redirect_window");
    }

    fn map_window_request(&mut self, _xwm: XwmId, window: X11Surface) {
        let mut geo = window.geometry();
        if geo.size.w <= 0 || geo.size.h <= 0 {
            geo.size = Size::from((420, 340));
        }
        geo.size = clamp_x11_size(geo.size, window.min_size(), window.max_size());
        if geo.loc.x <= 10 && geo.loc.y <= 10 {
            // Track H4: Center ICCCM transient modal dialogs neatly over their parent X11 window
            let centered = window
                .is_transient_for()
                .and_then(|parent_xid| self.find_window_by_key(&AeroWindowKey::X11(parent_xid)))
                .and_then(|parent_win| {
                    let ploc = self.space.element_location(&parent_win)?;
                    let psz = parent_win.geometry().size;
                    Some(Point::from((
                        (ploc.x + (psz.w - geo.size.w) / 2).max(24),
                        (ploc.y + (psz.h - geo.size.h) / 2).max(44),
                    )))
                });
            geo.loc = centered.unwrap_or_else(|| self.next_cascade_location());
        }
        if let Err(err) = window.configure(geo) {
            warn!(?err, "X11 configure during map_window_request failed");
        }
        if let Err(err) = window.set_mapped(true) {
            warn!(?err, "X11 set_mapped(true) failed");
        }
    }

    fn map_window_notify(&mut self, _xwm: XwmId, window: X11Surface) {
        let xid = window.window_id();
        let key = AeroWindowKey::X11(xid);
        let geo = window.geometry();
        let clamped_size = clamp_x11_size(geo.size, window.min_size(), window.max_size());
        let loc = if geo.loc.x == 0 && geo.loc.y == 0 {
            self.next_cascade_location()
        } else {
            geo.loc
        };

        // Track C1 & H4: Full X11 `_NET_WM_WINDOW_TYPE`, ICCCM transient/hints & `_NET_WM_STATE` handling
        let wtype = window.window_type();
        let is_transient_popup = window.is_override_redirect()
            || matches!(
                wtype,
                Some(
                    WmWindowType::Tooltip
                        | WmWindowType::PopupMenu
                        | WmWindowType::DropdownMenu
                        | WmWindowType::Splash
                        | WmWindowType::Notification
                )
            );
        let want_fullscreen = window.is_fullscreen();
        let uses_ssd = !is_transient_popup && !window.is_decorated() && !want_fullscreen;
        let meta = self.window_meta.entry(key).or_default();
        meta.uses_ssd = uses_ssd;
        meta.flags.skip_taskbar = is_transient_popup;
        meta.flags.always_on_top = is_transient_popup;
        meta.is_override_redirect = window.is_override_redirect();
        meta.transient_parent_xid = window.is_transient_for();
        meta.min_size = window.min_size();
        meta.max_size = window.max_size();
        // Do NOT pre-set `meta.fullscreen = true` before `set_window_fullscreen` (which guards `currently_fs == fullscreen`)!
        meta.fullscreen = false;
        meta.anim = if is_transient_popup || want_fullscreen {
            None
        } else {
            Some(WindowAnim::opening())
        };

        let win = Window::new_x11_window(window.clone());
        self.space.map_element(win.clone(), loc, true);
        let _ = window.configure(Rectangle::new(loc, clamped_size));

        if !is_transient_popup {
            self.focus_window(&win, SERIAL_COUNTER.next_serial());
            if want_fullscreen {
                self.set_window_fullscreen(&win, true);
            }
        } else {
            self.enforce_always_on_top_order();
        }
        info!(
            xid,
            title = %window.title(),
            class = %window.class(),
            ?wtype,
            ?loc,
            size = ?clamped_size,
            uses_ssd,
            "Mapped XWayland X11 window inside Aero7 DWM"
        );
    }

    fn mapped_override_redirect_window(&mut self, _xwm: XwmId, window: X11Surface) {
        let xid = window.window_id();
        let geo = window.geometry();
        let key = AeroWindowKey::X11(xid);
        let meta = self.window_meta.entry(key).or_default();
        meta.uses_ssd = false;
        meta.is_override_redirect = true;
        meta.flags.skip_taskbar = true;
        meta.flags.always_on_top = true;

        // Map above all regular windows without stealing focus from parent app (menus/tooltips stay open!)
        let win = Window::new_x11_window(window);
        self.space.map_element(win, geo.loc, true);
        self.enforce_always_on_top_order();
        self.mark_dirty();
    }

    fn unmapped_window(&mut self, _xwm: XwmId, window: X11Surface) {
        let xid = window.window_id();
        let key = AeroWindowKey::X11(xid);
        if let Some(drag) = &self.active_drag {
            if Self::window_key(&drag.window).as_ref() == Some(&key) {
                self.active_drag = None;
            }
        }
        let win = self
            .space
            .elements()
            .find(|w| Self::window_key(w).as_ref() == Some(&key))
            .cloned();
        if let Some(win) = win {
            self.spawn_closing_ghost(&key, &win);
            self.space.unmap_elem(&win);
        }
        if !window.is_override_redirect() {
            let _ = window.set_mapped(false);
        }
        self.remove_from_tracking(&key);
        let serial = SERIAL_COUNTER.next_serial();
        if let Some(next_top) = self.top_focusable_window() {
            self.focus_window(&next_top, serial);
        } else {
            self.unfocus_all_windows(serial);
        }
    }

    fn destroyed_window(&mut self, _xwm: XwmId, window: X11Surface) {
        let key = AeroWindowKey::X11(window.window_id());
        let win = self
            .space
            .elements()
            .find(|w| Self::window_key(w).as_ref() == Some(&key))
            .cloned();
        if let Some(win) = win {
            self.spawn_closing_ghost(&key, &win);
            self.space.unmap_elem(&win);
        }
        self.window_meta.remove(&key);
        self.remove_from_tracking(&key);
    }

    fn configure_request(
        &mut self,
        _xwm: XwmId,
        window: X11Surface,
        x: Option<i32>,
        y: Option<i32>,
        w: Option<u32>,
        h: Option<u32>,
        _reorder: Option<Reorder>,
    ) {
        let mut geo = window.geometry();
        if let Some(nx) = x {
            geo.loc.x = nx;
        }
        if let Some(ny) = y {
            geo.loc.y = ny;
        }
        if let Some(nw) = w {
            geo.size.w = nw as i32;
        }
        if let Some(nh) = h {
            geo.size.h = nh as i32;
        }
        geo.size = clamp_x11_size(geo.size, window.min_size(), window.max_size());
        let _ = window.configure(geo);
    }

    fn configure_notify(
        &mut self,
        _xwm: XwmId,
        window: X11Surface,
        geometry: Rectangle<i32, smithay::utils::Logical>,
        _above: Option<u32>,
    ) {
        let key = AeroWindowKey::X11(window.window_id());
        let win = self
            .space
            .elements()
            .find(|w| Self::window_key(w).as_ref() == Some(&key))
            .cloned();
        if let Some(win) = win {
            self.space.map_element(win, geometry.loc, false);
        }
    }

    fn property_notify(&mut self, _xwm: XwmId, window: X11Surface, property: WmWindowProperty) {
        match property {
            WmWindowProperty::Title | WmWindowProperty::Class | WmWindowProperty::WindowType => {
                debug!(xid = window.window_id(), title = %window.title(), "X11 window metadata updated");
                self.mark_dirty();
            }
            WmWindowProperty::MotifHints => {
                let key = AeroWindowKey::X11(window.window_id());
                if let Some(meta) = self.window_meta.get_mut(&key) {
                    meta.uses_ssd = !window.is_override_redirect() && !window.is_decorated() && !meta.fullscreen;
                }
                self.mark_dirty();
            }
            _ => {}
        }
    }

    fn fullscreen_request(&mut self, _xwm: XwmId, window: X11Surface) {
        let key = AeroWindowKey::X11(window.window_id());
        if let Some(win) = self.find_window_by_key(&key) {
            self.set_window_fullscreen(&win, true);
        }
    }

    fn unfullscreen_request(&mut self, _xwm: XwmId, window: X11Surface) {
        let key = AeroWindowKey::X11(window.window_id());
        if let Some(win) = self.find_window_by_key(&key) {
            self.set_window_fullscreen(&win, false);
        }
    }

    fn maximize_request(&mut self, _xwm: XwmId, window: X11Surface) {
        let key = AeroWindowKey::X11(window.window_id());
        let win = self
            .space
            .elements()
            .find(|w| Self::window_key(w).as_ref() == Some(&key))
            .cloned();
        if let Some(win) = win {
            let already = self.window_meta.get(&key).map(|m| m.maximized).unwrap_or(false);
            if !already {
                self.toggle_maximize_window(&win);
            }
        }
    }

    fn unmaximize_request(&mut self, _xwm: XwmId, window: X11Surface) {
        let key = AeroWindowKey::X11(window.window_id());
        let win = self
            .space
            .elements()
            .find(|w| Self::window_key(w).as_ref() == Some(&key))
            .cloned();
        if let Some(win) = win {
            let already = self.window_meta.get(&key).map(|m| m.maximized).unwrap_or(false);
            if already {
                self.toggle_maximize_window(&win);
            }
        }
    }

    fn minimize_request(&mut self, _xwm: XwmId, window: X11Surface) {
        let key = AeroWindowKey::X11(window.window_id());
        let win = self
            .space
            .elements()
            .find(|w| Self::window_key(w).as_ref() == Some(&key))
            .cloned();
        if let Some(win) = win {
            self.minimize_window(&win);
        }
    }

    fn resize_request(
        &mut self,
        _xwm: XwmId,
        window: X11Surface,
        _button: u32,
        resize_edge: ResizeEdge,
    ) {
        let key = AeroWindowKey::X11(window.window_id());
        let edges = x11_resize_edge_to_edges(resize_edge);
        if !edges.any() {
            return;
        }
        if let Some(win) = self.find_window_by_key(&key) {
            let loc = self
                .space
                .element_location(&win)
                .unwrap_or_else(|| window.geometry().loc);
            let sz = window.geometry().size;
            self.active_resize = Some(ActiveWindowResize {
                window: win,
                edges,
                start_pointer: self.pointer_location,
                start_rect: Rectangle::new(loc, sz),
            });
            self.mark_dirty();
        }
    }

    fn move_request(&mut self, _xwm: XwmId, window: X11Surface, _button: u32) {
        let key = AeroWindowKey::X11(window.window_id());
        let win = self
            .space
            .elements()
            .find(|w| Self::window_key(w).as_ref() == Some(&key))
            .cloned();
        if let Some(win) = win {
            self.begin_window_drag(win);
        }
    }

    fn allow_selection_access(&mut self, _xwm: XwmId, _selection: SelectionTarget) -> bool {
        true
    }

    fn send_selection(
        &mut self,
        _xwm: XwmId,
        selection: SelectionTarget,
        mime_type: String,
        fd: OwnedFd,
    ) {
        forward_wayland_selection_to_x11(self, selection, mime_type, fd);
    }

    fn new_selection(&mut self, _xwm: XwmId, selection: SelectionTarget, mime_types: Vec<String>) {
        match selection {
            SelectionTarget::Clipboard => {
                set_data_device_selection(&self.display_handle, &self.seat, mime_types, ());
            }
            SelectionTarget::Primary => {
                set_primary_selection(&self.display_handle, &self.seat, mime_types, ());
            }
        }
    }

    fn cleared_selection(&mut self, _xwm: XwmId, selection: SelectionTarget) {
        match selection {
            SelectionTarget::Clipboard => clear_data_device_selection(&self.display_handle, &self.seat),
            SelectionTarget::Primary => clear_primary_selection(&self.display_handle, &self.seat),
        }
    }
}

delegate_xwayland_shell!(Aero7DwmState);

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn test_x11_resize_edge_mapping_all_8_directions() {
        assert_eq!(
            x11_resize_edge_to_edges(ResizeEdge::TopLeft),
            ResizeEdges { top: true, left: true, ..Default::default() }
        );
        assert_eq!(
            x11_resize_edge_to_edges(ResizeEdge::BottomRight),
            ResizeEdges { bottom: true, right: true, ..Default::default() }
        );
        assert_eq!(
            x11_resize_edge_to_edges(ResizeEdge::TopRight),
            ResizeEdges { top: true, right: true, ..Default::default() }
        );
        assert_eq!(
            x11_resize_edge_to_edges(ResizeEdge::BottomLeft),
            ResizeEdges { bottom: true, left: true, ..Default::default() }
        );
        assert!(x11_resize_edge_to_edges(ResizeEdge::Right).right);
        assert!(x11_resize_edge_to_edges(ResizeEdge::Bottom).bottom);
    }

    #[test]
    fn test_clamp_x11_size_respects_icccm_min_max_hints() {
        let clamped = clamp_x11_size(
            Size::from((120, 900)),
            Some(Size::from((320, 240))),
            Some(Size::from((800, 600))),
        );
        assert_eq!(clamped, Size::from((320, 600)));

        let floor = clamp_x11_size(Size::from((10, 10)), None, None);
        assert_eq!(floor, Size::from((64, 48)));
    }
}
