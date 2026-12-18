//! Window focus, Z-order stacking (including `always_on_top`), lookup, and SSD hit-testing.

use std::collections::{HashMap, HashSet};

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
    wm::{AeroWindowKey, ZBand},
};

/// Input descriptor for strict Win32 `win32k` Z-order band & owner-chain sorting.
#[derive(Debug, Clone)]
pub struct ZOrderEntry {
    pub key: AeroWindowKey,
    pub band: ZBand,
    pub keep_below: bool,
    pub owner: Option<AeroWindowKey>,
}

/// Deterministic Win32 `win32k` bottom-to-top Z-order solver:
/// - Strict bands: `Normal (keep_below first, then normal) < Topmost < Fullscreen < Popup`
/// - Each owned/transient dialog is grouped IMMEDIATELY above its specific `owner` window
///   (recursively for nested dialogs), so App A's dialog NEVER floats globally above focused App B!
/// - `ZBand::Popup` (`override_redirect`) always stays above `ZBand::Topmost` & `ZBand::Fullscreen`.
pub fn compute_win32k_z_order(entries_bottom_to_top: &[ZOrderEntry]) -> Vec<AeroWindowKey> {
    if entries_bottom_to_top.is_empty() {
        return Vec::new();
    }
    let idx_by_key: HashMap<&AeroWindowKey, usize> = entries_bottom_to_top
        .iter()
        .enumerate()
        .map(|(i, e)| (&e.key, i))
        .collect();

    let mut children_by_owner: HashMap<&AeroWindowKey, Vec<usize>> = HashMap::new();
    let mut roots: Vec<usize> = Vec::with_capacity(entries_bottom_to_top.len());

    for (i, entry) in entries_bottom_to_top.iter().enumerate() {
        let grouped_under_owner = if entry.band == ZBand::Popup {
            false
        } else if let Some(ref own) = entry.owner {
            if own != &entry.key {
                if let Some(&own_idx) = idx_by_key.get(own) {
                    let owner_band = entries_bottom_to_top[own_idx].band;
                    entry.band <= owner_band
                } else {
                    false
                }
            } else {
                false
            }
        } else {
            false
        };

        if grouped_under_owner {
            if let Some(ref own) = entry.owner {
                children_by_owner.entry(own).or_default().push(i);
            }
        } else {
            roots.push(i);
        }
    }

    // Rust's `sort_by_key` is stable, preserving relative MRU order within each `(ZBand, !keep_below)` bucket!
    roots.sort_by_key(|&i| {
        let e = &entries_bottom_to_top[i];
        (e.band, !e.keep_below)
    });

    fn emit_subtree(
        idx: usize,
        entries: &[ZOrderEntry],
        children_by_owner: &HashMap<&AeroWindowKey, Vec<usize>>,
        visited: &mut HashSet<usize>,
        out: &mut Vec<AeroWindowKey>,
    ) {
        if !visited.insert(idx) {
            return;
        }
        let key = &entries[idx].key;
        out.push(key.clone());
        if let Some(children) = children_by_owner.get(key) {
            for &cidx in children {
                emit_subtree(cidx, entries, children_by_owner, visited, out);
            }
        }
    }

    let mut visited = HashSet::with_capacity(entries_bottom_to_top.len());
    let mut out = Vec::with_capacity(entries_bottom_to_top.len());
    for root_idx in roots {
        emit_subtree(root_idx, entries_bottom_to_top, &children_by_owner, &mut visited, &mut out);
    }
    // Safety net for any mutual owner cycle: append any unvisited entries in original order.
    for (i, entry) in entries_bottom_to_top.iter().enumerate() {
        if visited.insert(i) {
            out.push(entry.key.clone());
        }
    }
    out
}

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
        if self.shell.shake_owner.as_ref() == Some(key) {
            self.shell.shake_owner = None;
            self.shell.shake_minimized.clear();
        }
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

    /// Enforce strict Win32 `win32k` Z-order bands (`Normal < Topmost < Fullscreen < Popup`)
    /// while grouping every owned/transient dialog immediately above its specific `owner` window!
    pub fn enforce_z_order(&mut self) {
        let mut entries: Vec<ZOrderEntry> = Vec::new();
        let mut win_map: HashMap<AeroWindowKey, Window> = HashMap::new();
        for w in self.space.elements() {
            let Some(k) = Self::window_key(w) else {
                continue;
            };
            let meta = self.window_meta.get(&k);
            if meta.map(|m| m.minimized).unwrap_or(false) {
                continue;
            }
            let band = meta.map(|m| m.z_band()).unwrap_or(ZBand::Normal);
            let keep_below = meta.map(|m| m.keep_below).unwrap_or(false);
            let owner = self.window_owner_key(w);
            entries.push(ZOrderEntry {
                key: k.clone(),
                band,
                keep_below,
                owner,
            });
            win_map.insert(k, w.clone());
        }
        let ordered = compute_win32k_z_order(&entries);
        for key in ordered {
            if let Some(win) = win_map.get(&key) {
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
                meta.clear_flash();
                if let Some(slot_rect) = slot {
                    let cur_loc = self
                        .space
                        .element_location(window)
                        .unwrap_or_else(|| Point::from((140, 100)));
                    let cur_sz = window.geometry().size;
                    meta.anim = Some(WindowAnim::handoff_minimize(
                        meta.anim.as_ref(),
                        std::time::Instant::now(),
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
        // Item 8: Invalidate Aero Shake restore batch whenever another window is manually focused/activated!
        if crate::wm::snap::should_invalidate_aero_shake(
            self.shell.shake_owner.as_ref(),
            target_key.as_ref(),
        ) {
            self.shell.shake_minimized.clear();
            self.shell.shake_owner = None;
        }
        self.show_desktop_active = false;
        self.desktop_focused = false;
        self.space.raise_element(window, true);
        self.enforce_z_order();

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

    /// Win7 `Alt+Esc` / `Shift+Alt+Esc` instant Z-order cycle without any switcher overlay:
    /// - Forward (`reverse == false`): demotes active window to bottom of `ZBand::Normal` and focuses next.
    /// - Reverse (`reverse == true`): pulls bottom-most window of `ZBand::Normal` to top and focuses it.
    pub fn cycle_z_order_instant(&mut self, reverse: bool, serial: Serial) {
        let mut normal_keys: Vec<AeroWindowKey> = Vec::new();
        for w in self.space.elements() {
            let Some(k) = Self::window_key(w) else {
                continue;
            };
            let meta = self.window_meta.get(&k);
            let eligible = meta
                .map(|m| {
                    !m.minimized
                        && !m.is_override_redirect
                        && !m.flags.skip_taskbar
                        && !m.keep_below
                        && m.z_band() == ZBand::Normal
                })
                .unwrap_or(true);
            if eligible {
                normal_keys.push(k);
            }
        }
        if normal_keys.is_empty() {
            return;
        }
        let active = self.focused_window_key();
        let (new_order, next_focus) = compute_alt_esc_cycle(&normal_keys, active.as_ref(), reverse);
        for key in &new_order {
            if let Some(win) = self.find_window_by_key(key) {
                self.space.raise_element(&win, false);
                if let Some(x11) = win.x11_surface() {
                    if let Some(ref mut xwm) = self.xwm {
                        let _ = xwm.raise_window(x11);
                    }
                }
            }
        }
        if let Some(ref next_key) = next_focus {
            if let Some(next_win) = self.find_window_by_key(next_key) {
                self.focus_window(&next_win, serial);
            }
        }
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
        if let Some(key) = Self::window_key(window) {
            if let Some(meta) = self.window_meta.get_mut(&key) {
                meta.needs_snapshot_refresh = true;
            }
        }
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
            } else {
                let render_loc = crate::input::window_surface_render_origin(loc, bbox.loc);
                let rel = pt - render_loc.to_f64();
                let hits_surface = win
                    .surface_under(rel, smithay::desktop::WindowSurfaceType::ALL)
                    .is_some();
                classify_csd_window_hit(geo.client, pt, hits_surface)
            };
            if region != SsdHitRegion::Outside {
                return Some((win.clone(), geo, region));
            }
        }
        None
    }
}

/// Pure CSD hit classifier ensuring pixel-exact parity with `client_surface_under`:
/// GTK4/Qt/Electron CSD windows extend their Wayland `wl_surface` input region ~6-8px outside
/// `xdg_surface.set_window_geometry` (`client_rect`) for invisible outer resize grips. Any point
/// accepted by `win.surface_under(...)` (where the client already switched the cursor to a resize
/// arrow!) MUST classify as `SsdHitRegion::ClientArea` so pointer clicks reach the client instead
/// of falling through to the empty desktop!
#[inline]
pub(crate) fn classify_csd_window_hit(
    client_rect: Rectangle<i32, Logical>,
    pt: Point<f64, Logical>,
    hits_surface_input_region: bool,
) -> SsdHitRegion {
    if hits_surface_input_region
        || client_rect.contains(Point::from((pt.x.floor() as i32, pt.y.floor() as i32)))
    {
        SsdHitRegion::ClientArea
    } else {
        SsdHitRegion::Outside
    }
}

/// Pure MRU focus stack updater: promotes `key` to index 0 while deduplicating cleanly.
pub fn update_mru_stack(stack: &mut Vec<AeroWindowKey>, key: &AeroWindowKey) {
    stack.retain(|k| k != key);
    stack.insert(0, key.clone());
}

/// Pure Win7 `Alt+Esc` / `Shift+Alt+Esc` Z-order cycle solver over bottom-to-top visible
/// `ZBand::Normal` window keys. Returns `(new_bottom_to_top_order, next_focused_key)`.
pub fn compute_alt_esc_cycle(
    normal_bottom_to_top: &[AeroWindowKey],
    active: Option<&AeroWindowKey>,
    reverse: bool,
) -> (Vec<AeroWindowKey>, Option<AeroWindowKey>) {
    if normal_bottom_to_top.is_empty() {
        return (Vec::new(), None);
    }
    if normal_bottom_to_top.len() == 1 {
        let only = normal_bottom_to_top[0].clone();
        let next = if active == Some(&only) { None } else { Some(only.clone()) };
        return (vec![only], next);
    }
    let mut order = normal_bottom_to_top.to_vec();
    if reverse {
        // Shift+Alt+Esc: pull bottom-most window to top and focus it
        let bottom = order.remove(0);
        order.push(bottom.clone());
        (order, Some(bottom))
    } else {
        // Alt+Esc: demote active window (or current topmost) to bottom and focus the new topmost
        let pos = active
            .and_then(|ak| order.iter().position(|k| k == ak))
            .unwrap_or(order.len() - 1);
        let demoted = order.remove(pos);
        order.insert(0, demoted);
        let next = order.last().cloned();
        (order, next)
    }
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

    #[test]
    fn test_win32k_z_order_bands_and_owner_local_dialog_grouping() {
        let app_a = AeroWindowKey::X11(1);
        let dlg_a = AeroWindowKey::X11(2);
        let app_b = AeroWindowKey::X11(3);
        let below = AeroWindowKey::X11(4);
        let topmost = AeroWindowKey::X11(5);
        let fs = AeroWindowKey::X11(6);
        let popup = AeroWindowKey::X11(7);

        // App B is raised above App A; App A's modal dialog MUST stay directly above App A
        // and NEVER float globally above focused App B!
        let ordered = compute_win32k_z_order(&[
            ZOrderEntry { key: topmost.clone(), band: ZBand::Topmost, keep_below: false, owner: None },
            ZOrderEntry { key: popup.clone(), band: ZBand::Popup, keep_below: false, owner: Some(app_a.clone()) },
            ZOrderEntry { key: app_a.clone(), band: ZBand::Normal, keep_below: false, owner: None },
            ZOrderEntry { key: dlg_a.clone(), band: ZBand::Normal, keep_below: false, owner: Some(app_a.clone()) },
            ZOrderEntry { key: app_b.clone(), band: ZBand::Normal, keep_below: false, owner: None },
            ZOrderEntry { key: below.clone(), band: ZBand::Normal, keep_below: true, owner: None },
            ZOrderEntry { key: fs.clone(), band: ZBand::Fullscreen, keep_below: false, owner: None },
        ]);

        assert_eq!(
            ordered,
            vec![
                below,
                app_a,
                dlg_a,
                app_b,
                topmost,
                fs,
                popup,
            ]
        );
    }

    #[test]
    fn test_alt_esc_and_shift_alt_esc_instant_z_order_cycle() {
        let a = AeroWindowKey::X11(1);
        let b = AeroWindowKey::X11(2);
        let c = AeroWindowKey::X11(3);
        // Bottom-to-top Z-order: [a, b, c] with active = c (topmost)
        let (fwd_order, fwd_next) = compute_alt_esc_cycle(&[a.clone(), b.clone(), c.clone()], Some(&c), false);
        assert_eq!(fwd_order, vec![c.clone(), a.clone(), b.clone()]);
        assert_eq!(fwd_next, Some(b.clone()));

        // Shift+Alt+Esc pulls bottommost window (`a`) to the top and activates it
        let (rev_order, rev_next) = compute_alt_esc_cycle(&[a.clone(), b.clone(), c.clone()], Some(&c), true);
        assert_eq!(rev_order, vec![b.clone(), c.clone(), a.clone()]);
        assert_eq!(rev_next, Some(a.clone()));

        // Single window stays unchanged with no focus target
        let (one_order, one_next) = compute_alt_esc_cycle(&[a.clone()], Some(&a), false);
        assert_eq!(one_order, vec![a]);
        assert_eq!(one_next, None);
    }

    #[test]
    fn test_csd_outer_resize_halo_classifies_as_client_area_for_click_parity() {
        let client_rect = Rectangle::new(Point::from((100, 80)), Size::from((1140, 792)));

        // Inside visible window edge -> ClientArea
        assert_eq!(
            classify_csd_window_hit(client_rect, Point::from((1238.0, 400.0)), true),
            SsdHitRegion::ClientArea
        );

        // 5px OUTSIDE visible right border, inside GTK4's ~8px outer CSD resize grip (`input_region`)
        // where GTK4 already displays the `ew-resize` cursor: MUST return ClientArea so BTN_LEFT reaches GTK4!
        assert_eq!(
            classify_csd_window_hit(client_rect, Point::from((1245.0, 400.0)), true),
            SsdHitRegion::ClientArea
        );
        // Same on left, top, bottom, and bottom-right corner outer resize halos
        assert_eq!(
            classify_csd_window_hit(client_rect, Point::from((94.0, 400.0)), true),
            SsdHitRegion::ClientArea
        );
        assert_eq!(
            classify_csd_window_hit(client_rect, Point::from((600.0, 878.0)), true),
            SsdHitRegion::ClientArea
        );
        assert_eq!(
            classify_csd_window_hit(client_rect, Point::from((1246.0, 877.0)), true),
            SsdHitRegion::ClientArea
        );

        // Farther out in transparent drop shadow (outside GTK4's `wl_surface` input_region) -> Outside (clicks reach desktop!)
        assert_eq!(
            classify_csd_window_hit(client_rect, Point::from((1265.0, 400.0)), false),
            SsdHitRegion::Outside
        );
    }
}
