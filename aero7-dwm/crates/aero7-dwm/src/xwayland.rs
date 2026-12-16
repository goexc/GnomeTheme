//! XWayland (`24.1.9`) + `X11Wm` integration for `aero7-dwm`.
//!
//! Spawns `/usr/bin/Xwayland` rootlessly, wraps managed X11 windows inside native Aero7 FBO
//! Frosted Glass SSD frames, and handles map/unmap/configure/move/maximize/close/title updates.

use std::{os::unix::io::OwnedFd, process::Stdio};

use smithay::{
    delegate_xwayland_shell,
    desktop::Window,
    reexports::{
        calloop::LoopHandle,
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
    protocols::handlers::forward_wayland_selection_to_x11,
    render::anim::WindowAnim,
    state::Aero7DwmState,
    wm::{ActiveWindowDrag, AeroWindowKey},
};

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
                            info!(
                                display = format!(":{display_number}"),
                                "X11Wm active (legacy X11/GLX apps now receive native Aero7 Glass SSD frames)"
                            );
                            // Now that DISPLAY=:N is ready, launch any queued `--cmd` clients!
                            state.flush_pending_spawns();
                        }
                        Err(err) => {
                            warn!(?err, "Failed to start X11Wm");
                            state.flush_pending_spawns();
                        }
                    }
                }
                XWaylandEvent::Error => {
                    warn!("XWayland server exited unexpectedly");
                    state.xwm = None;
                    state.xdisplay = None;
                    state.flush_pending_spawns();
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
        if geo.loc.x <= 10 && geo.loc.y <= 10 {
            geo.loc = self.next_cascade_location();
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
        let loc = if geo.loc.x == 0 && geo.loc.y == 0 {
            self.next_cascade_location()
        } else {
            geo.loc
        };

        // Track C1: Full X11 `_NET_WM_WINDOW_TYPE` & `_NET_WM_STATE` handling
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
        let uses_ssd = !is_transient_popup && !window.is_decorated() && !window.is_fullscreen();
        let meta = self.window_meta.entry(key).or_default();
        meta.uses_ssd = uses_ssd;
        meta.flags.skip_taskbar = is_transient_popup;
        meta.fullscreen = window.is_fullscreen();
        meta.anim = if is_transient_popup { None } else { Some(WindowAnim::opening()) };

        let win = Window::new_x11_window(window.clone());
        self.space.map_element(win.clone(), loc, true);
        let _ = window.configure(Rectangle::new(loc, geo.size));

        if !is_transient_popup {
            self.focus_window(&win, SERIAL_COUNTER.next_serial());
            if window.is_fullscreen() {
                self.set_window_fullscreen(&win, true);
            }
        }
        info!(
            xid,
            title = %window.title(),
            class = %window.class(),
            ?wtype,
            ?loc,
            size = ?geo.size,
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

        let win = Window::new_x11_window(window);
        self.space.map_element(win, geo.loc, true);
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
            self.space.unmap_elem(&win);
        }
        if !window.is_override_redirect() {
            let _ = window.set_mapped(false);
        }
        if let Some(next_top) = self.space.elements().last().cloned() {
            self.focus_window(&next_top, SERIAL_COUNTER.next_serial());
        }
    }

    fn destroyed_window(&mut self, _xwm: XwmId, window: X11Surface) {
        let key = AeroWindowKey::X11(window.window_id());
        self.window_meta.remove(&key);
        let win = self
            .space
            .elements()
            .find(|w| Self::window_key(w).as_ref() == Some(&key))
            .cloned();
        if let Some(win) = win {
            self.space.unmap_elem(&win);
        }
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
            geo.size.w = (nw as i32).max(64);
        }
        if let Some(nh) = h {
            geo.size.h = (nh as i32).max(48);
        }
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
        _window: X11Surface,
        _button: u32,
        _resize_edge: ResizeEdge,
    ) {
    }

    fn move_request(&mut self, _xwm: XwmId, window: X11Surface, _button: u32) {
        let key = AeroWindowKey::X11(window.window_id());
        let win = self
            .space
            .elements()
            .find(|w| Self::window_key(w).as_ref() == Some(&key))
            .cloned();
        if let Some(win) = win {
            let start_loc = self
                .space
                .element_location(&win)
                .unwrap_or_else(|| Point::from((120, 96)));
            self.active_drag = Some(ActiveWindowDrag {
                window: win,
                start_pointer: self.pointer_location,
                start_loc,
            });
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
