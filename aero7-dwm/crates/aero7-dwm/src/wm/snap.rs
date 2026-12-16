//! Aero Snap, Maximize/Restore, 2-stage Win+Down Minimize, Show Desktop, and Flip 3D actions.

use smithay::utils::{Point, Rectangle, SERIAL_COUNTER, Serial, Size};
use tracing::info;

use crate::{
    config::AERO_TASKBAR_H_PX,
    render::anim::{AeroSnapZone, WindowAnim},
    state::Aero7DwmState,
};

impl Aero7DwmState {
    pub fn snap_window(&mut self, window: &smithay::desktop::Window, zone: AeroSnapZone) {
        let out_geo = self
            .output_for_window(window)
            .and_then(|o| self.space.output_geometry(&o))
            .unwrap_or_else(|| Rectangle::from_size(self.primary_output_size()));
        let uses_ssd = self.window_uses_ssd(window);
        let mut target = zone.client_rect(out_geo.size, uses_ssd);
        target.loc += out_geo.loc;
        let is_max = zone == AeroSnapZone::Maximize;
        self.apply_window_rect(window, target, is_max, if is_max { None } else { Some(zone) });
        info!(?zone, ?target, "Aero Snap applied with 200ms DWM morph");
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
        } else {
            let restore = self
                .window_meta
                .get_mut(&key)
                .and_then(|m| m.saved_rect.take())
                .unwrap_or_else(|| Rectangle::new(Point::from((140, 100)), Size::from((920, 600))));
            self.apply_window_rect(window, restore, false, None);
            info!(?restore, "Window restored with 200ms DWM morph");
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
                .and_then(|m| m.saved_rect.take())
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
        let out = self.primary_output_size();
        let slot = Rectangle::new(
            Point::from((120, out.h - AERO_TASKBAR_H_PX)),
            Size::from((150, 40)),
        );
        if let Some(k) = Self::window_key(window) {
            let meta = self.window_meta.entry(k).or_default();
            meta.minimized = true;
            meta.anim = Some(WindowAnim::minimize(
                Rectangle::new(cur_loc, cur_sz),
                slot,
                true,
            ));
        }
        let next = self
            .space
            .elements()
            .rev()
            .find(|w| *w != window && !self.is_window_minimized(w))
            .cloned();
        if let Some(kbd) = self.seat.get_keyboard() {
            let surf = next.and_then(|w| Self::window_wl_surface(&w));
            kbd.set_focus(self, surf, SERIAL_COUNTER.next_serial());
        }
        self.mark_dirty();
    }

    pub fn toggle_show_desktop(&mut self) {
        if !self.show_desktop_active {
            self.show_desktop_active = true;
            for meta in self.window_meta.values_mut() {
                meta.minimized = true;
            }
            if let Some(kbd) = self.seat.get_keyboard() {
                kbd.set_focus(self, None, SERIAL_COUNTER.next_serial());
            }
        } else {
            self.show_desktop_active = false;
            for meta in self.window_meta.values_mut() {
                meta.minimized = false;
            }
            if let Some(top) = self.space.elements().last().cloned() {
                self.focus_window(&top, SERIAL_COUNTER.next_serial());
            }
        }
        self.mark_dirty();
    }

    pub fn toggle_flip3d(&mut self) {
        let n = self.space.elements().count();
        if n == 0 {
            return;
        }
        if self.flip3d.active {
            self.flip3d.cycle(1, n);
        } else {
            self.start_menu_open = false;
            self.shell.context_menu = None;
            self.flip3d.open(n);
            info!(windows = n, "Opened hardware 3D Perspective Flip 3D");
        }
        self.mark_dirty();
    }

    pub fn confirm_flip3d(&mut self, serial: Serial) {
        if !self.flip3d.active {
            return;
        }
        let all: Vec<_> = self.space.elements().cloned().collect();
        let chosen = all.get(self.flip3d.selected_idx).cloned();
        self.flip3d.close();
        if let Some(w) = chosen {
            self.focus_window(&w, serial);
        }
        self.mark_dirty();
    }
}
