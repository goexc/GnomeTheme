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
    config::{SsdFrameGeometry, SsdHitRegion},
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

    /// Return the owner/parent window key for a Wayland `xdg_toplevel::parent` or X11 `WM_TRANSIENT_FOR`.
    pub fn window_owner_key(&self, window: &Window) -> Option<AeroWindowKey> {
        match window.underlying_surface() {
            WindowSurface::Wayland(tl) => tl.parent().map(|p| AeroWindowKey::Wayland(p.id())),
            WindowSurface::X11(x) => {
                let key = AeroWindowKey::X11(x.window_id());
                self.window_meta
                    .get(&key)
                    .and_then(|m| m.transient_parent_xid)
                    .or_else(|| x.is_transient_for())
                    .map(AeroWindowKey::X11)
            }
        }
    }

    /// Record `key` as most-recently-focused at the front of `mru_focus`.
    pub fn record_mru_focus(&mut self, key: &AeroWindowKey) {
        update_mru_stack(&mut self.mru_focus, key);
    }

    /// Purge a destroyed/unmapped window key from MRU & minimize snapshot sets.
    pub fn remove_from_tracking(&mut self, key: &AeroWindowKey) {
        self.mru_focus.retain(|k| k != key);
        self.win_m_minimized.retain(|k| k != key);
        self.show_desktop_minimized.retain(|k| k != key);
        self.shell.shake_minimized.retain(|k| k != key);
    }

    /// Return the highest-priority focusable (non-minimized, non-override-redirect) window in MRU order.
    pub fn top_focusable_window(&self) -> Option<Window> {
        self.top_focusable_window_excluding(None)
    }

    pub fn top_focusable_window_excluding(&self, exclude: Option<&AeroWindowKey>) -> Option<Window> {
        let is_eligible = |w: &Window| -> bool {
            let Some(k) = Self::window_key(w) else {
                return false;
            };
            if exclude == Some(&k) {
                return false;
            }
            let meta = self.window_meta.get(&k);
            let min = meta.map(|m| m.minimized).unwrap_or(false);
            let is_or = meta.map(|m| m.is_override_redirect).unwrap_or(false);
            !min && !is_or
        };
        for key in &self.mru_focus {
            if exclude == Some(key) {
                continue;
            }
            if let Some(w) = self.find_window_by_key(key) {
                if is_eligible(&w) {
                    return Some(w);
                }
            }
        }
        self.space
            .elements()
            .rev()
            .find(|w| is_eligible(w))
            .cloned()
    }

    /// Return switchable windows (for Alt+Tab & Flip 3D) in MRU order, strictly excluding
    /// `skip_taskbar` and `is_override_redirect` popups/tooltips.
    pub fn switchable_windows_mru(&self) -> Vec<Window> {
        let eligible = |w: &Window| -> bool {
            let Some(k) = Self::window_key(w) else {
                return false;
            };
            let meta = self.window_meta.get(&k);
            let skip = meta
                .map(|m| m.flags.skip_taskbar || m.is_override_redirect)
                .unwrap_or(false);
            !skip
        };
        let mut out: Vec<Window> = Vec::new();
        let mut seen: Vec<AeroWindowKey> = Vec::new();
        for key in &self.mru_focus {
            if let Some(w) = self.find_window_by_key(key) {
                if eligible(&w) {
                    seen.push(key.clone());
                    out.push(w);
                }
            }
        }
        for w in self.space.elements().rev() {
            if let Some(k) = Self::window_key(w) {
                if !seen.contains(&k) && eligible(w) {
                    seen.push(k);
                    out.push(w.clone());
                }
            }
        }
        out
    }

    /// Set or clear `xdg_toplevel::State::Resizing` cleanly during interactive resize.
    pub fn set_window_resizing(&mut self, window: &Window, resizing: bool) {
        if let WindowSurface::Wayland(tl) = window.underlying_surface() {
            tl.with_pending_state(|st| {
                if resizing {
                    st.states.set(xdg_toplevel::State::Resizing);
                } else {
                    st.states.unset(xdg_toplevel::State::Resizing);
                }
            });
            tl.send_pending_configure();
        }
    }

    /// Deactivate all client windows cleanly and return focus to the desktop.
    pub fn unfocus_all_windows(&mut self, serial: Serial) {
        let all_windows: Vec<Window> = self.space.elements().cloned().collect();
        for w in &all_windows {
            match w.underlying_surface() {
                WindowSurface::Wayland(tl) => {
                    tl.with_pending_state(|st| {
                        st.states.unset(xdg_toplevel::State::Activated);
                    });
                    tl.send_pending_configure();
                }
                WindowSurface::X11(x) => {
                    let _ = x.set_activated(false);
                }
            }
        }
        if let Some(kbd) = self.seat.get_keyboard() {
            kbd.set_focus(self, None, serial);
        }
        self.desktop_focused = true;
        self.mark_dirty();
    }

    /// Re-raise owned modal/transient dialogs above their owners AND keep `always_on_top` above normal windows.
    pub fn enforce_always_on_top_order(&mut self) {
        // 1. Ensure owned dialogs/modals (Wayland `xdg_toplevel::parent` or X11 `transient_parent_xid`)
        //    always float above their owner window in Z-order!
        let snapshot: Vec<(AeroWindowKey, Window, Option<AeroWindowKey>, bool)> = self
            .space
            .elements()
            .filter_map(|w| {
                let k = Self::window_key(w)?;
                let meta = self.window_meta.get(&k);
                let min = meta.map(|m| m.minimized).unwrap_or(false);
                if min {
                    return None;
                }
                let aot = meta.map(|m| m.flags.always_on_top).unwrap_or(false);
                let owner = self.window_owner_key(w);
                Some((k, w.clone(), owner, aot))
            })
            .collect();

        // Raise owned dialogs in current space order (owner first, then its owned children)
        for (_, win, owner, aot) in &snapshot {
            if !aot && owner.is_some() {
                self.space.raise_element(win, false);
            }
        }

        // 2. Keep `always_on_top` windows above normal windows (preserving their owned children on top too)
        for (_, win, owner, aot) in &snapshot {
            if *aot && owner.is_none() {
                self.space.raise_element(win, false);
            }
        }
        for (_, win, owner, aot) in &snapshot {
            if *aot && owner.is_some() {
                self.space.raise_element(win, false);
            }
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
        let is_or = target_key
            .as_ref()
            .and_then(|k| self.window_meta.get(k))
            .map(|m| m.is_override_redirect)
            .unwrap_or(false);

        if let Some(ref k) = target_key {
            let slot = if was_minimized {
                Some(self.taskbar_slot_rect_for_window(k))
            } else {
                None
            };
            if let Some(meta) = self.window_meta.get_mut(k) {
                meta.minimized = false;
                // Clear attention flash immediately when window receives focus!
                meta.demands_attention = false;
                if let Some(slot_rect) = slot {
                    let cur_loc = self
                        .space
                        .element_location(window)
                        .unwrap_or_else(|| Point::from((140, 100)));
                    let cur_sz = window.geometry().size;
                    meta.anim = Some(WindowAnim::minimize(
                        Rectangle::new(cur_loc, cur_sz),
                        slot_rect,
                        false,
                    ));
                }
            }
            if !is_or {
                self.record_mru_focus(k);
            }
        }
        self.show_desktop_active = false;
        self.desktop_focused = false;
        self.space.raise_element(window, true);
        // Raise any owned transient/modal children of this window right above it!
        if let Some(ref owner_k) = target_key {
            let owned_children: Vec<Window> = self
                .space
                .elements()
                .filter(|w| !self.is_window_minimized(w) && self.window_owner_key(w).as_ref() == Some(owner_k))
                .cloned()
                .collect();
            for child in owned_children {
                self.space.raise_element(&child, false);
            }
        }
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
        if let Some(focused_key) = self.focused_window_key() {
            if let Some(w) = self.find_window_by_key(&focused_key) {
                self.close_window(&w);
                return;
            }
        }
        // Win7 Desktop Alt+F4: launch Shut Down Windows dialog when desktop holds focus!
        if self.desktop_focused || self.focused_window_key().is_none() {
            let bin = crate::shell::settings::resolve_bin_command("aero7-shutdown");
            self.spawn_client_command(&[bin]);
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
            let geo = SsdFrameGeometry::from_client_rect_ex(loc, size, self.is_window_maximized(win));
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

/// Pure MRU focus stack updater: promotes `key` to index 0 while deduplicating cleanly.
pub fn update_mru_stack(stack: &mut Vec<AeroWindowKey>, key: &AeroWindowKey) {
    stack.retain(|k| k != key);
    stack.insert(0, key.clone());
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn test_mru_focus_stack_promotes_and_deduplicates() {
        let mut stack = Vec::new();
        let a = AeroWindowKey::X11(1);
        let b = AeroWindowKey::X11(2);
        let c = AeroWindowKey::X11(3);
        update_mru_stack(&mut stack, &a);
        update_mru_stack(&mut stack, &b);
        update_mru_stack(&mut stack, &c);
        assert_eq!(stack, vec![c.clone(), b.clone(), a.clone()]);
        update_mru_stack(&mut stack, &a);
        assert_eq!(stack, vec![a, c, b]);
    }
}
