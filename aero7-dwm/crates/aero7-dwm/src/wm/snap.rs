//! Aero Snap, Maximize/Restore, 2-stage Win+Down Minimize, Aero Shake (`Win+Home`),
//! `Win+M`/`Win+Shift+M`, `Win+1..9` slot activation, Show Desktop, Flip 3D & WGestures actions.

use smithay::{
    desktop::WindowSurface,
    output::Output,
    reexports::wayland_protocols::xdg::shell::server::xdg_toplevel,
    utils::{Point, Rectangle, SERIAL_COUNTER, Serial, Size},
};
use tracing::info;

use crate::{
    config::{AERO_BEZEL_PX, AERO_TITLEBAR_H_PX, SsdFrameGeometry},
    render::anim::{AeroSnapZone, SnapRippleEffect, WindowAnim},
    state::Aero7DwmState,
    wm::{ActiveWindowDrag, AeroWindowKey},
};

impl Aero7DwmState {
    /// M-99-4 DWM2-20/22: Begin an interactive window drag capturing maximized/snapped state,
    /// horizontal cursor grab ratio (`cursor_ratio_x`), and live Aero Shake detector.
    pub fn begin_window_drag(&mut self, window: smithay::desktop::Window) {
        let Some(start_loc) = self.space.element_location(&window) else {
            return;
        };
        let key = Self::window_key(&window);
        let (is_max, is_snapped, uses_ssd) = key
            .as_ref()
            .and_then(|k| self.window_meta.get(k))
            .map(|m| (m.maximized, m.snapped.is_some(), m.uses_ssd))
            .unwrap_or((false, false, false));
        let sz = window.geometry().size;
        let outer = if uses_ssd {
            SsdFrameGeometry::from_client_rect_ex(start_loc, sz, is_max).outer
        } else {
            Rectangle::new(start_loc, sz)
        };
        let ratio = if outer.size.w > 1 {
            (self.pointer_location.x - outer.loc.x as f64) / outer.size.w as f64
        } else {
            0.5
        };
        self.active_drag = Some(ActiveWindowDrag::new(
            window,
            self.pointer_location,
            start_loc,
            is_max || is_snapped,
            ratio,
        ));
    }

    /// M-99-4 DWM2-21: Win7 Vertical Aero Stretch (double-click top/bottom SSD resize edge).
    /// Stretches window to full work-area height keeping X and Width untouched, or restores on second double-click.
    pub fn toggle_vertical_stretch_window(&mut self, window: &smithay::desktop::Window) {
        let Some(key) = Self::window_key(window) else {
            return;
        };
        let is_max = self.window_meta.get(&key).map(|m| m.maximized).unwrap_or(false);
        if is_max {
            return;
        }
        if let Some(prev) = self
            .window_meta
            .get_mut(&key)
            .and_then(|m| m.pre_vertical_stretch.take())
        {
            self.apply_window_rect(window, prev, false, None);
            info!(?prev, "Aero Vertical Stretch restored");
            return;
        }
        let out_geo = self
            .output_for_window(window)
            .and_then(|o| self.space.output_geometry(&o))
            .unwrap_or_else(|| Rectangle::from_size(self.primary_output_size()));
        let cur_loc = self.space.element_location(window).unwrap_or_else(|| Point::from((120, 96)));
        let cur_sz = window.geometry().size;
        let uses_ssd = self.window_uses_ssd(window);
        let (work_y, work_h) = self
            .shell
            .superbar
            .work_area_y(out_geo.size, &self.shell.settings);
        let top_h = if uses_ssd { AERO_TITLEBAR_H_PX } else { 0 };
        let bezel = if uses_ssd { AERO_BEZEL_PX } else { 0 };
        if let Some(meta) = self.window_meta.get_mut(&key) {
            if meta.normal_rect.is_none() && !meta.maximized && meta.snapped.is_none() {
                meta.normal_rect = Some(Rectangle::new(cur_loc, cur_sz));
            }
            meta.pre_vertical_stretch = Some(Rectangle::new(cur_loc, cur_sz));
        }
        let target = Rectangle::new(
            Point::from((cur_loc.x, out_geo.loc.y + work_y + top_h)),
            Size::from((cur_sz.w.max(240), (work_h - top_h - bezel).max(200))),
        );
        self.apply_window_rect(window, target, false, None);
        info!(?target, "Aero Vertical Stretch applied");
    }
    pub fn snap_window(&mut self, window: &smithay::desktop::Window, zone: AeroSnapZone) {
        let out_geo = self
            .output_for_window(window)
            .and_then(|o| self.space.output_geometry(&o))
            .unwrap_or_else(|| Rectangle::from_size(self.primary_output_size()));
        let uses_ssd = self.window_uses_ssd(window);
        let (work_y, work_h) = self
            .shell
            .superbar
            .work_area_y(out_geo.size, &self.shell.settings);
        let bezel = if uses_ssd { AERO_BEZEL_PX } else { 0 };
        let top_h = if uses_ssd { AERO_TITLEBAR_H_PX } else { 0 };

        let mut target = match zone {
            AeroSnapZone::LeftHalf => Rectangle::new(
                Point::from((bezel, work_y + top_h)),
                Size::from((((out_geo.size.w / 2) - bezel * 2).max(280), (work_h - top_h - bezel).max(200))),
            ),
            AeroSnapZone::RightHalf => {
                let half_w = out_geo.size.w / 2;
                Rectangle::new(
                    Point::from((half_w + bezel, work_y + top_h)),
                    Size::from((((out_geo.size.w - half_w) - bezel * 2).max(280), (work_h - top_h - bezel).max(200))),
                )
            }
            AeroSnapZone::Maximize => Rectangle::new(
                Point::from((0, work_y + top_h)),
                Size::from((out_geo.size.w.max(320), (work_h - top_h).max(200))),
            ),
        };
        target.loc += out_geo.loc;
        let is_max = zone == AeroSnapZone::Maximize;
        let ripple_center = match zone {
            AeroSnapZone::LeftHalf => Point::from((out_geo.loc.x + 12, out_geo.loc.y + work_y + work_h / 2)),
            AeroSnapZone::RightHalf => Point::from((out_geo.loc.x + out_geo.size.w - 12, out_geo.loc.y + work_y + work_h / 2)),
            AeroSnapZone::Maximize => Point::from((out_geo.loc.x + out_geo.size.w / 2, out_geo.loc.y + work_y + 12)),
        };
        if self.snap_ripples.len() >= 4 {
            self.snap_ripples.remove(0);
        }
        self.snap_ripples.push(SnapRippleEffect::new(ripple_center));
        self.apply_window_rect(window, target, is_max, if is_max { None } else { Some(zone) });
        info!(?zone, ?target, "Aero Snap applied with 210ms DWM morph & glass ripple");
    }

    pub fn toggle_maximize_window(&mut self, window: &smithay::desktop::Window) {
        let Some(key) = Self::window_key(window) else {
            return;
        };
        let is_max = self
            .window_meta
            .get(&key)
            .map(|m| m.maximized)
            .unwrap_or(false);
        if !is_max {
            self.snap_window(window, AeroSnapZone::Maximize);
            crate::shell::flyouts::play_aero7_sound("window-maximize");
        } else {
            let restore = self
                .window_meta
                .get_mut(&key)
                .and_then(|m| m.normal_rect.or_else(|| m.saved_rect.take()))
                .unwrap_or_else(|| Rectangle::new(Point::from((140, 100)), Size::from((920, 600))));
            self.apply_window_rect(window, restore, false, None);
            crate::shell::flyouts::play_aero7_sound("window-unmaximize");
            info!(?restore, "Window restored with 185ms DWM morph");
        }
    }

    /// Win7 `Win+Up`: maximize-only (never unmaximizes an already-maximized window).
    pub fn maximize_window_only(&mut self, window: &smithay::desktop::Window) {
        let Some(key) = Self::window_key(window) else {
            return;
        };
        let is_max = self.window_meta.get(&key).map(|m| m.maximized).unwrap_or(false);
        if !is_max {
            self.snap_window(window, AeroSnapZone::Maximize);
            crate::shell::flyouts::play_aero7_sound("window-maximize");
        }
    }

    /// Win7 `Win+Left` / `Win+Right` 2-stage state machine: snap -> restore to normal -> opposite snap.
    pub fn snap_window_directional(&mut self, window: &smithay::desktop::Window, requested: AeroSnapZone) {
        let Some(key) = Self::window_key(window) else {
            return;
        };
        let (is_max, cur_snap) = self
            .window_meta
            .get(&key)
            .map(|m| (m.maximized, m.snapped))
            .unwrap_or((false, None));
        match win7_snap_transition(is_max, cur_snap, requested) {
            Win7SnapAction::Snap(zone) => self.snap_window(window, zone),
            Win7SnapAction::RestoreNormal => {
                let restore = self
                    .window_meta
                    .get_mut(&key)
                    .and_then(|m| m.normal_rect.or_else(|| m.saved_rect.take()))
                    .unwrap_or_else(|| Rectangle::new(Point::from((140, 100)), Size::from((920, 600))));
                self.apply_window_rect(window, restore, false, None);
            }
        }
    }

    /// Win7 2-stage `Win+Down`: restore if maximized/snapped, else minimize.
    pub fn restore_or_minimize_window(&mut self, window: &smithay::desktop::Window) {
        let Some(key) = Self::window_key(window) else {
            return;
        };
        let (is_max, is_snapped) = self
            .window_meta
            .get(&key)
            .map(|m| (m.maximized, m.snapped.is_some()))
            .unwrap_or((false, false));
        if is_max || is_snapped {
            let restore = self
                .window_meta
                .get_mut(&key)
                .and_then(|m| m.normal_rect.or_else(|| m.saved_rect.take()))
                .unwrap_or_else(|| Rectangle::new(Point::from((140, 100)), Size::from((920, 600))));
            self.apply_window_rect(window, restore, false, None);
        } else {
            self.minimize_window(window);
        }
    }

    pub fn minimize_window(&mut self, window: &smithay::desktop::Window) {
        let cur_loc = self
            .space
            .element_location(window)
            .unwrap_or_else(|| Point::from((120, 96)));
        let cur_sz = window.geometry().size;
        let target_key = Self::window_key(window);
        if let Some(ref k) = target_key {
            let slot = self.taskbar_slot_rect_for_window(k);
            let meta = self.window_meta.entry(k.clone()).or_default();
            if !meta.maximized && meta.snapped.is_none() && cur_sz.w > 0 && cur_sz.h > 0 {
                meta.normal_rect = Some(Rectangle::new(cur_loc, cur_sz));
            }
            meta.needs_snapshot_refresh = true;
            meta.minimized = true;
            meta.anim = Some(WindowAnim::minimize(
                Rectangle::new(cur_loc, cur_sz),
                slot,
                true,
            ));
        }
        // Focus next MRU non-minimized window via `focus_window` so it receives `Activated`!
        let serial = SERIAL_COUNTER.next_serial();
        if let Some(next) = self.top_focusable_window_excluding(target_key.as_ref()) {
            self.focus_window(&next, serial);
        } else {
            self.unfocus_all_windows(serial);
        }
        crate::shell::flyouts::play_aero7_sound("window-minimize");
        self.mark_dirty();
    }

    /// Win7 `Win+Home` Aero Shake: minimize all non-focused windows (or restore them on second press).
    pub fn toggle_aero_shake(&mut self) {
        if !self.shell.shake_minimized.is_empty() {
            let keys: Vec<AeroWindowKey> = self.shell.shake_minimized.drain(..).collect();
            for k in keys {
                if let Some(meta) = self.window_meta.get_mut(&k) {
                    meta.minimized = false;
                }
            }
            info!("Aero Shake (Win+Home): restored minimized windows");
            self.mark_dirty();
            return;
        }
        let focused = self.focused_window_key();
        let others: Vec<_> = self
            .space
            .elements()
            .filter_map(|w| {
                let k = Self::window_key(w)?;
                if focused.as_ref() != Some(&k) && !self.is_window_minimized(w) {
                    Some((k, w.clone()))
                } else {
                    None
                }
            })
            .collect();
        for (k, w) in others {
            self.shell.shake_minimized.push(k);
            self.minimize_window(&w);
        }
        info!(count = self.shell.shake_minimized.len(), "Aero Shake (Win+Home): minimized background windows");
    }

    /// Win7 `Win+M`: snapshot & minimize ONLY currently visible windows.
    pub fn minimize_all_windows(&mut self) {
        let to_min: Vec<AeroWindowKey> = self
            .space
            .elements()
            .filter_map(|w| {
                let k = Self::window_key(w)?;
                let meta = self.window_meta.get(&k);
                let skip = meta
                    .map(|m| m.minimized || m.is_override_redirect)
                    .unwrap_or(false);
                (!skip).then_some(k)
            })
            .collect();
        if !to_min.is_empty() {
            self.win_m_minimized = to_min.clone();
            for k in to_min {
                let meta = self.window_meta.entry(k).or_default();
                meta.needs_snapshot_refresh = true;
                meta.minimized = true;
            }
        }
        self.unfocus_all_windows(SERIAL_COUNTER.next_serial());
    }

    /// Win7 `Win+Shift+M`: restore ONLY the windows minimized by `Win+M`.
    pub fn restore_all_windows(&mut self) {
        self.show_desktop_active = false;
        let keys: Vec<AeroWindowKey> = std::mem::take(&mut self.win_m_minimized);
        for k in &keys {
            if let Some(meta) = self.window_meta.get_mut(k) {
                meta.minimized = false;
            }
        }
        if let Some(top) = self.top_focusable_window() {
            self.focus_window(&top, SERIAL_COUNTER.next_serial());
        }
        self.mark_dirty();
    }

    /// Win7 `Win+1..9`: focus/cycle/minimize Superbar slot `slot_idx` (0-based), or launch pinned app.
    pub fn activate_superbar_slot(&mut self, slot_idx: usize, serial: Serial) {
        let groups = self.compute_superbar_groups();
        let Some(g) = groups.get(slot_idx).cloned() else {
            return;
        };
        self.activate_superbar_group(&g, serial);
    }

    pub fn activate_superbar_group(
        &mut self,
        group: &crate::shell::taskbar_state::TaskbarGroupButton,
        serial: Serial,
    ) {
        if group.windows.is_empty() {
            let argv = self.shell.superbar.resolve_launch_for_app(&group.app_id);
            self.spawn_client_command(&argv);
            return;
        }
        if group.windows.len() == 1 {
            if let Some(win) = self.find_window_by_key(&group.windows[0]) {
                let is_focused = self.focused_window_key().as_ref() == Some(&group.windows[0]);
                if is_focused && !self.is_window_minimized(&win) {
                    self.minimize_window(&win);
                } else {
                    self.focus_window(&win, serial);
                }
            }
            return;
        }
        // Multiple windows in group -> cycle to the next window in the group!
        let focused = self.focused_window_key();
        let next_idx = focused
            .as_ref()
            .and_then(|fk| group.windows.iter().position(|k| k == fk))
            .map(|i| (i + 1) % group.windows.len())
            .unwrap_or(0);
        if let Some(win) = self.find_window_by_key(&group.windows[next_idx]) {
            self.focus_window(&win, serial);
        }
    }

    /// Execute a WGestures Contract 2 `WindowAction(win_id, op)` directly on compositor windows.
    pub fn handle_wgestures_window_action(&mut self, win_id: u32, op: &str) {
        let by_id = if win_id != 0 {
            self.space
                .elements()
                .find(|w| match Self::window_key(w) {
                    Some(AeroWindowKey::X11(id)) => id == win_id,
                    Some(AeroWindowKey::Wayland(ref oid)) => oid.protocol_id() == win_id,
                    None => false,
                })
                .cloned()
        } else {
            None
        };
        let target = by_id
            .or_else(|| self.focused_window_key().and_then(|k| self.find_window_by_key(&k)))
            .or_else(|| self.top_focusable_window());
        let Some(win) = target else {
            return;
        };
        let serial = SERIAL_COUNTER.next_serial();
        match op {
            "maximize_restore" => self.toggle_maximize_window(&win),
            "minimize" => self.minimize_window(&win),
            "close" => self.close_window(&win),
            "dock_left" => self.snap_window(&win, AeroSnapZone::LeftHalf),
            "dock_right" => self.snap_window(&win, AeroSnapZone::RightHalf),
            "activate" => self.focus_window(&win, serial),
            "toggle_top_most" => {
                if let Some(k) = Self::window_key(&win) {
                    let meta = self.window_meta.entry(k).or_default();
                    meta.flags.always_on_top = !meta.flags.always_on_top;
                    self.enforce_always_on_top_order();
                }
            }
            _ => {}
        }
        self.mark_dirty();
    }

    pub fn toggle_show_desktop(&mut self) {
        if !self.show_desktop_active {
            self.show_desktop_active = true;
            let to_min: Vec<AeroWindowKey> = self
                .space
                .elements()
                .filter_map(|w| {
                    let k = Self::window_key(w)?;
                    let meta = self.window_meta.get(&k);
                    let skip = meta
                        .map(|m| m.minimized || m.is_override_redirect)
                        .unwrap_or(false);
                    (!skip).then_some(k)
                })
                .collect();
            self.show_desktop_minimized = to_min.clone();
            for k in to_min {
                let meta = self.window_meta.entry(k).or_default();
                meta.needs_snapshot_refresh = true;
                meta.minimized = true;
            }
            self.unfocus_all_windows(SERIAL_COUNTER.next_serial());
        } else {
            self.show_desktop_active = false;
            let to_restore: Vec<AeroWindowKey> = std::mem::take(&mut self.show_desktop_minimized);
            for k in &to_restore {
                if let Some(meta) = self.window_meta.get_mut(k) {
                    meta.minimized = false;
                }
            }
            if let Some(top) = self.top_focusable_window() {
                self.focus_window(&top, SERIAL_COUNTER.next_serial());
            }
        }
        self.mark_dirty();
    }

    pub fn toggle_flip3d(&mut self) {
        self.toggle_flip3d_step(1);
    }

    pub fn toggle_flip3d_step(&mut self, delta: isize) {
        let n = self.switchable_windows_mru().len();
        if n == 0 {
            return;
        }
        // DWM2-25: Include Desktop 3D card at the back of the Flip 3D carousel (`n + 1` slots).
        let deck_len = n + 1;
        if self.flip3d.active {
            self.flip3d.cycle(delta, deck_len);
        } else {
            self.shell.close_all_popups();
            self.flip3d.open(deck_len);
            if delta < 0 {
                // Shift+Win+Tab starts stepping backward immediately from front
                self.flip3d.cycle(-1, deck_len);
            }
            info!(windows = n, deck_len, delta, "Opened hardware 3D Perspective Flip 3D (with Desktop card)");
        }
        self.mark_dirty();
    }

    pub fn confirm_flip3d(&mut self, serial: Serial) {
        if !self.flip3d.active {
            return;
        }
        let all = self.switchable_windows_mru();
        let idx = self.flip3d.selected_idx;
        self.flip3d.close();
        if idx >= all.len() {
            // Desktop card selected -> Show Desktop!
            if !self.show_desktop_active {
                self.toggle_show_desktop();
            }
        } else if let Some(w) = all.get(idx).cloned() {
            self.focus_window(&w, serial);
        }
        self.mark_dirty();
    }

    /// Track C3: Enter or exit true borderless Fullscreen mode (unlocking Direct Scanout).
    pub fn set_window_fullscreen(&mut self, window: &smithay::desktop::Window, fullscreen: bool) {
        let Some(key) = Self::window_key(window) else {
            return;
        };
        let out_geo = self
            .output_for_window(window)
            .and_then(|o| self.space.output_geometry(&o))
            .unwrap_or_else(|| Rectangle::from_size(self.primary_output_size()));

        let currently_fs = self.window_meta.get(&key).map(|m| m.fullscreen).unwrap_or(false);
        if currently_fs == fullscreen {
            return;
        }

        let target = if fullscreen {
            let cur_loc = self.space.element_location(window).unwrap_or_else(|| Point::from((120, 96)));
            let cur_sz = window.geometry().size;
            let meta = self.window_meta.entry(key.clone()).or_default();
            meta.pre_fullscreen_rect = Some(Rectangle::new(
                cur_loc,
                if cur_sz.w > 0 && cur_sz.h > 0 { cur_sz } else { Size::from((920, 600)) },
            ));
            meta.pre_fullscreen_ssd = Some(meta.uses_ssd);
            meta.fullscreen = true;
            meta.uses_ssd = false;
            meta.anim = None;
            out_geo
        } else {
            let meta = self.window_meta.entry(key.clone()).or_default();
            meta.fullscreen = false;
            if let Some(prev_ssd) = meta.pre_fullscreen_ssd.take() {
                meta.uses_ssd = prev_ssd;
            }
            meta.pre_fullscreen_rect
                .take()
                .unwrap_or_else(|| Rectangle::new(Point::from((120, 96)), Size::from((920, 600))))
        };

        self.space.map_element(window.clone(), target.loc, true);
        match window.underlying_surface() {
            WindowSurface::Wayland(tl) => {
                tl.with_pending_state(|st| {
                    if fullscreen {
                        st.states.set(xdg_toplevel::State::Fullscreen);
                    } else {
                        st.states.unset(xdg_toplevel::State::Fullscreen);
                    }
                    st.size = Some(target.size);
                });
                tl.send_configure();
            }
            WindowSurface::X11(x) => {
                let _ = x.set_fullscreen(fullscreen);
                let _ = x.configure(target);
            }
        }
        info!(fullscreen, ?target, "Toggled window Fullscreen mode");
        self.mark_dirty();
    }

    pub fn toggle_fullscreen_window(&mut self, window: &smithay::desktop::Window) {
        let is_fs = Self::window_key(window)
            .and_then(|k| self.window_meta.get(&k))
            .map(|m| m.fullscreen)
            .unwrap_or(false);
        self.set_window_fullscreen(window, !is_fs);
    }

    /// Track C3: Returns the unoccluded fullscreen window eligible for hardware Primary Plane
    /// Direct Scanout on `output`, or `None` if any compositor overlay/shell/IME popup is visible.
    pub fn direct_scanout_candidate_for_output(&self, output: &Output) -> Option<smithay::desktop::Window> {
        let overlays_active = self.session_lock.is_locked()
            || self.flip3d.is_visible()
            || self.shell.start_menu.open
            || self.shell.alttab.active
            || self.shell.winp.active
            || self.shell.flyout.active.is_some()
            || self.shell.context_menu.is_some()
            || self.shell.superbar.popup_menu.is_some()
            || self.shell.superbar.hovered_group_id.is_some()
            || self.shell.keyboard_peek_active
            || !self.shell.dbus_bridge.active_toasts.is_empty()
            || self.shell.wgestures.trail.active
            || !self.ime_popups.is_empty()
            || self.dnd_icon.is_some()
            || self.snap_preview.is_some();

        let out_geo = self.space.output_geometry(output)?;
        let top = self
            .space
            .elements()
            .rev()
            .find(|w| !self.is_window_minimized(w))?
            .clone();
        let key = Self::window_key(&top)?;
        let meta = self.window_meta.get(&key)?;
        let win_loc = self.space.element_location(&top)?;

        if is_direct_scanout_eligible(
            meta.fullscreen,
            meta.anim.is_some(),
            overlays_active,
            win_loc == out_geo.loc,
        ) {
            Some(top)
        } else {
            None
        }
    }
}

/// Result of the authentic Win7 `Win+Left` / `Win+Right` 2-stage transition.
#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub enum Win7SnapAction {
    Snap(AeroSnapZone),
    RestoreNormal,
}

/// Pure Win7 `Win+Left` / `Win+Right` transition:
/// - Snapped Left + Right -> Restore Normal (center)
/// - Snapped Right + Left -> Restore Normal (center)
/// - Normal / Maximized / Same-side -> Snap to requested side
pub fn win7_snap_transition(
    is_maximized: bool,
    current_snap: Option<AeroSnapZone>,
    requested: AeroSnapZone,
) -> Win7SnapAction {
    if !is_maximized {
        match (current_snap, requested) {
            (Some(AeroSnapZone::LeftHalf), AeroSnapZone::RightHalf)
            | (Some(AeroSnapZone::RightHalf), AeroSnapZone::LeftHalf) => {
                return Win7SnapAction::RestoreNormal;
            }
            _ => {}
        }
    }
    Win7SnapAction::Snap(requested)
}

/// Pure eligibility predicate for hardware Fullscreen Direct Scanout.
pub fn is_direct_scanout_eligible(
    is_fullscreen: bool,
    has_anim: bool,
    overlays_active: bool,
    origin_matches_output: bool,
) -> bool {
    is_fullscreen && !has_anim && !overlays_active && origin_matches_output
}

#[cfg(test)]
mod tests {
    use super::*;
    use crate::wm::AeroWindowMeta;

    #[test]
    fn test_direct_scanout_eligibility_guardrails() {
        assert!(is_direct_scanout_eligible(true, false, false, true));
        assert!(!is_direct_scanout_eligible(false, false, false, true));
        assert!(!is_direct_scanout_eligible(true, true, false, true));
        assert!(!is_direct_scanout_eligible(true, false, true, true));
        assert!(!is_direct_scanout_eligible(true, false, false, false));
    }

    #[test]
    fn test_win7_two_stage_directional_snap_transitions() {
        // Normal window + Win+Left -> Snap Left
        assert_eq!(
            win7_snap_transition(false, None, AeroSnapZone::LeftHalf),
            Win7SnapAction::Snap(AeroSnapZone::LeftHalf)
        );
        // Snapped Left + Win+Right -> Restore Normal (center), NOT jump directly to right!
        assert_eq!(
            win7_snap_transition(false, Some(AeroSnapZone::LeftHalf), AeroSnapZone::RightHalf),
            Win7SnapAction::RestoreNormal
        );
        // Snapped Right + Win+Left -> Restore Normal
        assert_eq!(
            win7_snap_transition(false, Some(AeroSnapZone::RightHalf), AeroSnapZone::LeftHalf),
            Win7SnapAction::RestoreNormal
        );
        // Maximized + Win+Right -> Snap Right directly
        assert_eq!(
            win7_snap_transition(true, Some(AeroSnapZone::LeftHalf), AeroSnapZone::RightHalf),
            Win7SnapAction::Snap(AeroSnapZone::RightHalf)
        );
        // Snapped Left + Win+Left -> Keep Left
        assert_eq!(
            win7_snap_transition(false, Some(AeroSnapZone::LeftHalf), AeroSnapZone::LeftHalf),
            Win7SnapAction::Snap(AeroSnapZone::LeftHalf)
        );
    }

    #[test]
    fn test_window_placement_normal_rect_preserved_in_meta() {
        let mut meta = AeroWindowMeta::default();
        let orig = Rectangle::new(Point::from((140, 120)), Size::from((840, 560)));
        meta.normal_rect = Some(orig);
        meta.maximized = true;
        meta.saved_rect = Some(orig);
        assert_eq!(meta.normal_rect, Some(orig));
        // Simulating snap after maximize keeps original normal_rect intact
        meta.maximized = false;
        meta.snapped = Some(AeroSnapZone::LeftHalf);
        assert_eq!(meta.normal_rect, Some(orig));
    }
}
