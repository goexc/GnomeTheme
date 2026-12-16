//! Window focus, Z-order stacking (including `always_on_top`), lookup, and SSD hit-testing.

use smithay::{
    desktop::{Window, WindowSurface},
    reexports::{
        wayland_protocols::xdg::shell::server::xdg_toplevel,
        wayland_server::{Resource, protocol::wl_surface::WlSurface},
    },
    utils::{Logical, Point, Rectangle, Serial, Size},
    wayland::compositor::with_states,
    wayland::shell::xdg::XdgToplevelSurfaceData,
};

use crate::{
    config::{AERO_TASKBAR_H_PX, SsdFrameGeometry, SsdHitRegion},
    render::anim::WindowAnim,
    state::Aero7DwmState,
    wm::AeroWindowKey,
};

impl Aero7DwmState {
    pub fn window_key(window: &Window) -> Option<AeroWindowKey> {
        match window.underlying_surface() {
            WindowSurface::Wayland(t) => Some(AeroWindowKey::Wayland(t.wl_surface().id())),
            WindowSurface::X11(x) => Some(AeroWindowKey::X11(x.window_id())),
        }
    }

    pub fn window_wl_surface(window: &Window) -> Option<WlSurface> {
        match window.underlying_surface() {
            WindowSurface::Wayland(t) => Some(t.wl_surface().clone()),
            WindowSurface::X11(x) => x.wl_surface(),
        }
    }

    pub fn window_title(&self, window: &Window) -> String {
        match window.underlying_surface() {
            WindowSurface::Wayland(t) => with_states(t.wl_surface(), |states| {
                states
                    .data_map
                    .get::<XdgToplevelSurfaceData>()
                    .and_then(|d| {
                        let guard = d.lock().ok()?;
                        guard
                            .title
                            .clone()
                            .filter(|s| !s.trim().is_empty())
                            .or_else(|| guard.app_id.clone().filter(|s| !s.trim().is_empty()))
                    })
                    .unwrap_or_else(|| {
                        crate::shell::i18n::t(self.shell.settings.language, "window.default_title")
                            .to_string()
                    })
            }),
            WindowSurface::X11(x) => {
                let t = x.title();
                if !t.trim().is_empty() {
                    t
                } else {
                    let c = x.class();
                    if !c.trim().is_empty() {
                        c
                    } else {
                        "X11 Application".to_string()
                    }
                }
            }
        }
    }

    pub fn window_app_id(&self, window: &Window) -> String {
        match window.underlying_surface() {
            WindowSurface::Wayland(t) => with_states(t.wl_surface(), |states| {
                states
                    .data_map
                    .get::<XdgToplevelSurfaceData>()
                    .and_then(|d| d.lock().ok()?.app_id.clone())
                    .filter(|s| !s.trim().is_empty())
                    .unwrap_or_else(|| self.window_title(window))
            }),
            WindowSurface::X11(x) => {
                let c = x.class();
                if !c.trim().is_empty() {
                    c
                } else {
                    self.window_title(window)
                }
            }
        }
    }

    pub fn focused_wl_surface(&self) -> Option<WlSurface> {
        self.seat.get_keyboard().and_then(|kbd| kbd.current_focus())
    }

    pub fn focused_window_key(&self) -> Option<AeroWindowKey> {
        let focused = self.focused_wl_surface()?;
        for win in self.space.elements() {
            if Self::window_wl_surface(win).as_ref() == Some(&focused) {
                return Self::window_key(win);
            }
        }
        None
    }

    pub fn find_window_by_key(&self, key: &AeroWindowKey) -> Option<Window> {
        self.space
            .elements()
            .find(|w| Self::window_key(w).as_ref() == Some(key))
            .cloned()
    }

    /// Re-raise all windows marked `always_on_top` via `aero_dwm_v1::set_window_flags`.
    pub fn enforce_always_on_top_order(&mut self) {
        let pinned: Vec<Window> = self
            .space
            .elements()
            .filter(|w| {
                Self::window_key(w)
                    .and_then(|k| self.window_meta.get(&k))
                    .map(|m| m.flags.always_on_top && !m.minimized)
                    .unwrap_or(false)
            })
            .cloned()
            .collect();
        for win in pinned {
            self.space.raise_element(&win, false);
        }
    }

    pub fn focus_window(&mut self, window: &Window, serial: Serial) {
        if self.session_lock.is_locked() {
            return;
        }
        let target_key = Self::window_key(window);
        let was_minimized = target_key
            .as_ref()
            .and_then(|k| self.window_meta.get(k))
            .map(|m| m.minimized)
            .unwrap_or(false);

        let out_h = self.primary_output_size().h;
        if let Some(ref k) = target_key {
            if let Some(meta) = self.window_meta.get_mut(k) {
                meta.minimized = false;
                if was_minimized {
                    let cur_loc = self
                        .space
                        .element_location(window)
                        .unwrap_or_else(|| Point::from((140, 100)));
                    let cur_sz = window.geometry().size;
                    let slot = Rectangle::new(
                        Point::from((120, out_h - AERO_TASKBAR_H_PX)),
                        Size::from((160, 40)),
                    );
                    meta.anim = Some(WindowAnim::minimize(
                        Rectangle::new(cur_loc, cur_sz),
                        slot,
                        false,
                    ));
                }
            }
        }
        self.show_desktop_active = false;
        self.space.raise_element(window, true);
        self.enforce_always_on_top_order();

        if let Some(x11) = window.x11_surface() {
            if let Some(ref mut xwm) = self.xwm {
                let _ = xwm.raise_window(x11);
            }
        }
        let surface = Self::window_wl_surface(window);

        let all_windows: Vec<Window> = self.space.elements().cloned().collect();
        for w in &all_windows {
            let active = Self::window_key(w) == target_key;
            match w.underlying_surface() {
                WindowSurface::Wayland(tl) => {
                    tl.with_pending_state(|st| {
                        if active {
                            st.states.set(xdg_toplevel::State::Activated);
                        } else {
                            st.states.unset(xdg_toplevel::State::Activated);
                        }
                    });
                    tl.send_pending_configure();
                }
                WindowSurface::X11(x) => {
                    let _ = x.set_activated(active);
                }
            }
        }

        if let Some(kbd) = self.seat.get_keyboard() {
            kbd.set_focus(self, surface, serial);
        }
        self.mark_dirty();
    }

    #[allow(dead_code)]
    pub fn cycle_focus(&mut self, serial: Serial) {
        let windows: Vec<Window> = self.space.elements().cloned().collect();
        if windows.len() < 2 {
            if let Some(w) = windows.first() {
                self.focus_window(w, serial);
            }
            return;
        }
        if let Some(next_win) = windows.first().cloned() {
            self.focus_window(&next_win, serial);
        }
    }

    pub fn close_window(&mut self, window: &Window) {
        match window.underlying_surface() {
            WindowSurface::Wayland(tl) => tl.send_close(),
            WindowSurface::X11(x) => {
                let _ = x.close();
            }
        }
        self.mark_dirty();
    }

    pub fn close_focused_window(&mut self) {
        let Some(focused_key) = self.focused_window_key() else {
            return;
        };
        if let Some(w) = self.find_window_by_key(&focused_key) {
            self.close_window(&w);
        }
    }

    pub fn window_under_with_ssd(
        &self,
        pt: Point<f64, Logical>,
    ) -> Option<(Window, SsdFrameGeometry, SsdHitRegion)> {
        for win in self.space.elements().rev() {
            if self.is_window_minimized(win) {
                continue;
            }
            let Some(loc) = self.space.element_location(win) else {
                continue;
            };
            let bbox = win.geometry();
            let size = if bbox.size.w > 0 && bbox.size.h > 0 {
                bbox.size
            } else {
                Size::from((640, 420))
            };
            let geo = SsdFrameGeometry::from_client_rect(loc, size);
            let region = if self.window_uses_ssd(win) {
                geo.hit_test(pt)
            } else if geo
                .client
                .contains(Point::from((pt.x.floor() as i32, pt.y.floor() as i32)))
            {
                SsdHitRegion::ClientArea
            } else {
                SsdHitRegion::Outside
            };
            if region != SsdHitRegion::Outside {
                return Some((win.clone(), geo, region));
            }
        }
        None
    }
}
