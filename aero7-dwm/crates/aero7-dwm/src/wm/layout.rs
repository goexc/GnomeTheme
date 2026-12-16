//! Multi-output logical layout, work-area math, window rect updates, and cascading XDG popup unclamping.

use smithay::{
    desktop::{PopupKind, Window, WindowSurface, find_popup_root_surface, get_popup_toplevel_coords},
    output::Output,
    reexports::wayland_protocols::xdg::shell::server::xdg_toplevel,
    utils::{Logical, Point, Rectangle, Size},
    wayland::shell::xdg::{PopupSurface, PositionerState},
};

use crate::{
    config::AERO_TASKBAR_H_PX,
    render::anim::{AeroSnapZone, WindowAnim},
    state::Aero7DwmState,
};

/// Compute the output-local unconstrained target rectangle relative to a popup's parent toplevel.
pub fn compute_popup_target_rect(
    output_geo: Rectangle<i32, Logical>,
    toplevel_loc: Point<i32, Logical>,
    taskbar_h: i32,
) -> Rectangle<i32, Logical> {
    let usable_h = (output_geo.size.h - taskbar_h).max(200);
    Rectangle::new(
        Point::from((
            output_geo.loc.x - toplevel_loc.x,
            output_geo.loc.y - toplevel_loc.y,
        )),
        Size::from((output_geo.size.w.max(320), usable_h)),
    )
}

/// Compute horizontal multi-output layout rectangles (side-by-side left-to-right at y=0, Scale 1.0).
#[cfg_attr(not(test), allow(dead_code))]
pub fn arrange_outputs_horizontally(sizes: &[Size<i32, Logical>]) -> Vec<Rectangle<i32, Logical>> {
    let mut x = 0i32;
    let mut out = Vec::with_capacity(sizes.len());
    for &sz in sizes {
        out.push(Rectangle::new(Point::from((x, 0)), sz));
        x += sz.w.max(1);
    }
    out
}

/// Clamp a point into the union bounding box of all connected outputs.
pub fn clamp_point_to_outputs(
    pt: Point<f64, Logical>,
    output_rects: &[Rectangle<i32, Logical>],
) -> Point<f64, Logical> {
    if output_rects.is_empty() {
        return Point::from((pt.x.max(0.0), pt.y.max(0.0)));
    }
    // If point already lies inside any output, preserve it verbatim
    let pi = Point::from((pt.x.floor() as i32, pt.y.floor() as i32));
    if output_rects.iter().any(|r| r.contains(pi)) {
        return pt;
    }
    // Otherwise clamp to the nearest output rectangle
    let mut best = pt;
    let mut best_dist_sq = f64::MAX;
    for r in output_rects {
        let cx = pt.x.clamp(r.loc.x as f64, (r.loc.x + r.size.w - 1).max(r.loc.x) as f64);
        let cy = pt.y.clamp(r.loc.y as f64, (r.loc.y + r.size.h - 1).max(r.loc.y) as f64);
        let dx = pt.x - cx;
        let dy = pt.y - cy;
        let d2 = dx * dx + dy * dy;
        if d2 < best_dist_sq {
            best_dist_sq = d2;
            best = Point::from((cx, cy));
        }
    }
    best
}

impl Aero7DwmState {
    pub fn primary_output_size(&self) -> Size<i32, Logical> {
        self.space
            .outputs()
            .next()
            .and_then(|o| self.space.output_geometry(o))
            .map(|r| r.size)
            .unwrap_or_else(|| Size::from((1600, 960)))
    }

    pub fn output_geometry_at(&self, pt: Point<f64, Logical>) -> Rectangle<i32, Logical> {
        let pi = Point::from((pt.x.floor() as i32, pt.y.floor() as i32));
        for out in self.space.outputs() {
            if let Some(geo) = self.space.output_geometry(out) {
                if geo.contains(pi) {
                    return geo;
                }
            }
        }
        self.space
            .outputs()
            .next()
            .and_then(|o| self.space.output_geometry(o))
            .unwrap_or_else(|| Rectangle::from_size(Size::from((1600, 960))))
    }

    pub fn all_output_rects(&self) -> Vec<Rectangle<i32, Logical>> {
        self.space
            .outputs()
            .filter_map(|o| self.space.output_geometry(o))
            .collect()
    }

    pub fn output_for_window(&self, window: &Window) -> Option<Output> {
        let loc = self.space.element_location(window)?;
        let center = Point::from((
            loc.x + window.geometry().size.w / 2,
            loc.y + window.geometry().size.h / 2,
        ));
        self.space
            .outputs()
            .find(|o| {
                self.space
                    .output_geometry(o)
                    .map(|g| g.contains(center))
                    .unwrap_or(false)
            })
            .cloned()
            .or_else(|| self.space.outputs().next().cloned())
    }

    /// Re-lay out all mapped outputs horizontally with zero gaps (multi-monitor hotplug safe).
    pub fn relayout_outputs(&mut self) {
        let outputs: Vec<Output> = self.space.outputs().cloned().collect();
        let mut x = 0i32;
        for out in outputs {
            let sz = out
                .current_mode()
                .map(|m| m.size)
                .unwrap_or_else(|| Size::from((1920, 1080)));
            let logical_sz: Size<i32, Logical> = Size::from((sz.w, sz.h));
            out.change_current_state(None, None, None, Some(Point::from((x, 0))));
            self.space.map_output(&out, (x, 0));
            x += logical_sz.w;
        }
        self.mark_dirty();
    }

    /// Apply a geometry change (Maximize / Restore / Aero Snap) with smooth 200ms DWM RectMorph.
    pub fn apply_window_rect(
        &mut self,
        window: &Window,
        target: Rectangle<i32, Logical>,
        maximized: bool,
        snapped: Option<AeroSnapZone>,
    ) {
        let Some(key) = Self::window_key(window) else {
            return;
        };
        let cur_loc = self
            .space
            .element_location(window)
            .unwrap_or_else(|| Point::from((120, 96)));
        let bbox = window.geometry();
        let cur_size = if bbox.size.w > 0 && bbox.size.h > 0 {
            bbox.size
        } else {
            Size::from((640, 420))
        };
        let from_rect = Rectangle::new(cur_loc, cur_size);

        let meta = self.window_meta.entry(key).or_default();
        if (maximized || snapped.is_some()) && !meta.maximized && meta.snapped.is_none() {
            meta.saved_rect = Some(from_rect);
        }
        meta.maximized = maximized;
        meta.snapped = snapped;
        meta.anim = Some(WindowAnim::morph(from_rect, target));

        self.space.map_element(window.clone(), target.loc, true);
        match window.underlying_surface() {
            WindowSurface::Wayland(tl) => {
                tl.with_pending_state(|st| {
                    if maximized {
                        st.states.set(xdg_toplevel::State::Maximized);
                    } else {
                        st.states.unset(xdg_toplevel::State::Maximized);
                    }
                    st.size = Some(target.size);
                });
                tl.send_configure();
            }
            WindowSurface::X11(x) => {
                let _ = x.set_maximized(maximized);
                let _ = x.configure(target);
            }
        }
        self.mark_dirty();
    }

    pub fn next_cascade_location(&mut self) -> Point<i32, Logical> {
        let out_geo = self.output_geometry_at(self.pointer_location);
        let out = out_geo.size;
        let idx = self.cascade_index;
        self.cascade_index = (self.cascade_index + 1) % 6;
        let step_x = (out.w / 6).clamp(180, 340);
        let step_y = (out.h / 14).clamp(52, 92);
        let x = out_geo.loc.x + (76 + idx * step_x).min((out.w - 580).max(40));
        let y = out_geo.loc.y + (74 + idx * step_y).min((out.h - 420).max(56));
        Point::from((x, y))
    }

    /// Unconstrain cascading XDG popups (menus, comboboxes, Win32MenuPopover) against output bounds
    /// so menus near screen edges flip cleanly inside the monitor above the 50px Win7 Superbar.
    pub fn unconstrain_popup(&self, popup: &PopupSurface, positioner: PositionerState) {
        let kind = PopupKind::Xdg(popup.clone());
        let root_surf = match find_popup_root_surface(&kind) {
            Ok(s) => s,
            Err(_) => {
                popup.with_pending_state(|st| {
                    st.geometry = positioner.get_geometry();
                    st.positioner = positioner;
                });
                return;
            }
        };

        let parent_win = self
            .space
            .elements()
            .find(|w| Self::window_wl_surface(w).as_ref() == Some(&root_surf));

        let Some(win) = parent_win else {
            popup.with_pending_state(|st| {
                st.geometry = positioner.get_geometry();
                st.positioner = positioner;
            });
            return;
        };

        let win_loc = self
            .space
            .element_location(win)
            .unwrap_or_else(|| Point::from((0, 0)));
        let out_geo = self
            .output_for_window(win)
            .and_then(|o| self.space.output_geometry(&o))
            .unwrap_or_else(|| Rectangle::from_size(self.primary_output_size()));

        let mut target = compute_popup_target_rect(out_geo, win_loc, AERO_TASKBAR_H_PX);
        let popup_offset = get_popup_toplevel_coords(&kind);
        target.loc -= popup_offset;

        let geo = positioner.get_unconstrained_geometry(target);
        popup.with_pending_state(|st| {
            st.geometry = geo;
            st.positioner = positioner;
        });
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn test_compute_popup_target_rect_respects_taskbar_and_origin() {
        let out = Rectangle::new(Point::from((0, 0)), Size::from((2560, 1440)));
        let target = compute_popup_target_rect(out, Point::from((2100, 1200)), 50);
        assert_eq!(target.loc, Point::from((-2100, -1200)));
        assert_eq!(target.size, Size::from((2560, 1390)));
    }

    #[test]
    fn test_multi_output_horizontal_layout_and_pointer_clamping() {
        let rects = arrange_outputs_horizontally(&[Size::from((2560, 1440)), Size::from((1920, 1080))]);
        assert_eq!(rects.len(), 2);
        assert_eq!(rects[0], Rectangle::new(Point::from((0, 0)), Size::from((2560, 1440))));
        assert_eq!(rects[1], Rectangle::new(Point::from((2560, 0)), Size::from((1920, 1080))));

        // Inside second monitor -> unchanged
        let inside = clamp_point_to_outputs(Point::from((3000.0, 500.0)), &rects);
        assert_eq!(inside, Point::from((3000.0, 500.0)));

        // Below second monitor dead-zone (y=1300 on x=3000) -> clamps cleanly to bottom of monitor 2
        let clamped = clamp_point_to_outputs(Point::from((3000.0, 1300.0)), &rects);
        assert_eq!(clamped, Point::from((3000.0, 1079.0)));

        // Negative left edge -> clamps to (0, y)
        let left_clamp = clamp_point_to_outputs(Point::from((-50.0, 400.0)), &rects);
        assert_eq!(left_clamp, Point::from((0.0, 400.0)));
    }
}
