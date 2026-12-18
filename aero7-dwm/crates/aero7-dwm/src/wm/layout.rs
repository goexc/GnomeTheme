//! Multi-output logical layout, work-area math, Cascade/Stack/Side-by-Side window arrangement,
//! `Win+P` Projection mode application, window rect updates, and cascading XDG popup unclamping.

use smithay::{
    desktop::{PopupKind, Window, WindowSurface, find_popup_root_surface, get_popup_toplevel_coords},
    output::Output,
    reexports::wayland_protocols::xdg::shell::server::xdg_toplevel,
    utils::{Logical, Point, Rectangle, SERIAL_COUNTER, Size},
    wayland::shell::xdg::{PopupSurface, PositionerState},
};
use tracing::info;

use crate::{
    config::{AERO_BEZEL_PX, AERO_TITLEBAR_H_PX},
    render::anim::{AeroSnapZone, WindowAnim},
    shell::switchers::ProjectionMode,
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
    let pi = Point::from((pt.x.floor() as i32, pt.y.floor() as i32));
    if output_rects.iter().any(|r| r.contains(pi)) {
        return pt;
    }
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

    /// Apply a Win7 `Win+P` Projection Mode across connected outputs (flags KMS backend to toggle CRTCs).
    pub fn apply_projection_mode(&mut self, mode: ProjectionMode) {
        self.shell.winp.current_mode = mode;
        self.projection_dirty = true;
        let outputs: Vec<Output> = self.space.outputs().cloned().collect();
        match mode {
            ProjectionMode::Duplicate => {
                for out in &outputs {
                    out.change_current_state(None, None, None, Some(Point::from((0, 0))));
                    self.space.map_output(out, (0, 0));
                }
            }
            ProjectionMode::Extend | ProjectionMode::ComputerOnly | ProjectionMode::ProjectorOnly => {
                self.relayout_outputs();
            }
        }
        info!(?mode, outputs = outputs.len(), "Applied Win+P projection mode (CRTC sync queued)");
        self.mark_dirty();
    }

    /// Migrate any windows whose center falls outside all currently mapped outputs back onto the primary output.
    pub fn migrate_orphaned_windows_to_primary(&mut self) {
        let rects = self.all_output_rects();
        let Some(primary) = rects.first().copied() else {
            return;
        };
        let wins: Vec<Window> = self.space.elements().cloned().collect();
        for win in wins {
            let Some(loc) = self.space.element_location(&win) else {
                continue;
            };
            let sz = win.geometry().size;
            let center = Point::from((loc.x + sz.w / 2, loc.y + sz.h / 2));
            if !rects.iter().any(|r| r.contains(center)) {
                let nx = primary.loc.x + 80;
                let ny = primary.loc.y + 64;
                self.space.map_element(win.clone(), (nx, ny), false);
                if let Some(x11) = win.x11_surface() {
                    let _ = x11.configure(Rectangle::new(Point::from((nx, ny)), sz));
                }
            }
        }
    }

    /// Win7 Taskbar Menu: Cascade all non-minimized windows neatly across work area.
    pub fn arrange_windows_cascade(&mut self) {
        let out = self.primary_output_size();
        let (work_y, work_h) = self.shell.superbar.work_area_y(out, &self.shell.settings);
        let wins: Vec<Window> = self
            .space
            .elements()
            .filter(|w| !self.is_window_minimized(w))
            .cloned()
            .collect();
        let w = (out.w as f32 * 0.54).round() as i32;
        let h = (work_h as f32 * 0.62).round() as i32;
        for (i, win) in wins.iter().enumerate() {
            let x = 48 + (i as i32) * 38;
            let y = work_y + AERO_TITLEBAR_H_PX + 24 + (i as i32) * 38;
            self.apply_window_rect(win, Rectangle::new(Point::from((x, y)), Size::from((w, h))), false, None);
        }
    }

    /// Win7 Taskbar Menu: Show windows stacked (horizontal rows).
    pub fn arrange_windows_stacked(&mut self) {
        let out = self.primary_output_size();
        let (work_y, work_h) = self.shell.superbar.work_area_y(out, &self.shell.settings);
        let wins: Vec<Window> = self
            .space
            .elements()
            .filter(|w| !self.is_window_minimized(w))
            .cloned()
            .collect();
        let n = wins.len() as i32;
        if n == 0 {
            return;
        }
        let row_h = (work_h / n).max(160);
        for (i, win) in wins.iter().enumerate() {
            let ssd = self.window_uses_ssd(win);
            let bz = if ssd { AERO_BEZEL_PX } else { 0 };
            let th = if ssd { AERO_TITLEBAR_H_PX } else { 0 };
            let rect = Rectangle::new(
                Point::from((bz, work_y + (i as i32) * row_h + th)),
                Size::from(((out.w - bz * 2).max(260), (row_h - th - bz).max(100))),
            );
            self.apply_window_rect(win, rect, false, None);
        }
    }

    /// Win7 Taskbar Menu: Show windows side by side (vertical columns).
    pub fn arrange_windows_side_by_side(&mut self) {
        let out = self.primary_output_size();
        let (work_y, work_h) = self.shell.superbar.work_area_y(out, &self.shell.settings);
        let wins: Vec<Window> = self
            .space
            .elements()
            .filter(|w| !self.is_window_minimized(w))
            .cloned()
            .collect();
        let n = wins.len() as i32;
        if n == 0 {
            return;
        }
        let col_w = (out.w / n).max(260);
        for (i, win) in wins.iter().enumerate() {
            let ssd = self.window_uses_ssd(win);
            let bz = if ssd { AERO_BEZEL_PX } else { 0 };
            let th = if ssd { AERO_TITLEBAR_H_PX } else { 0 };
            let rect = Rectangle::new(
                Point::from(((i as i32) * col_w + bz, work_y + th)),
                Size::from(((col_w - bz * 2).max(220), (work_h - th - bz).max(140))),
            );
            self.apply_window_rect(win, rect, false, None);
        }
    }

    /// Apply a geometry change (Maximize / Restore / Aero Snap) with smooth 200ms DWM RectMorph.
    pub fn apply_window_rect(
        &mut self,
        window: &Window,
        mut target: Rectangle<i32, Logical>,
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
        // Enforce Wayland / ICCCM WM_GETMINMAXINFO (min_size / max_size) on ALL configure targets!
        target.size = clamp_size_to_constraints(target.size, meta.min_size, meta.max_size);
        // Win32 `WINDOWPLACEMENT::rcNormalPosition` parity: preserve `normal_rect` strictly from
        // the unmaximized/unsnapped/unstretched state so chained Snap -> Maximize -> Restore never loses it!
        if (maximized || snapped.is_some())
            && !meta.maximized
            && meta.snapped.is_none()
            && meta.pre_vertical_stretch.is_none()
        {
            meta.normal_rect = Some(from_rect);
            meta.saved_rect = Some(from_rect);
        } else if !maximized && snapped.is_none() && meta.pre_vertical_stretch.is_none() {
            meta.normal_rect = Some(target);
        }
        meta.maximized = maximized;
        meta.snapped = snapped;
        if maximized || snapped.is_some() {
            meta.pre_vertical_stretch = None;
        }
        // Force immediate high-res snapshot refresh right before `RectMorph` renders!
        meta.needs_snapshot_refresh = true;
        meta.anim = Some(WindowAnim::handoff_morph(
            meta.anim.as_ref(),
            std::time::Instant::now(),
            from_rect,
            target,
            185,
        ));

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

    /// Cancel an active interactive window Move or Resize (`Escape`), cleanly restoring exact
    /// pre-drag/pre-resize geometry, maximized state, and snapped state!
    pub fn cancel_active_drag_or_resize(&mut self) -> bool {
        if let Some(drag) = self.active_drag.take() {
            self.snap_preview = None;
            self.compositor_cursor_override = None;
            self.apply_window_rect(
                &drag.window,
                drag.orig_rect,
                drag.orig_maximized,
                drag.orig_snapped,
            );
            if let Some(key) = Self::window_key(&drag.window) {
                if let Some(meta) = self.window_meta.get_mut(&key) {
                    meta.anim = None;
                }
            }
            if drag.keyboard_driven {
                self.unset_interactive_pointer_grab_if_active(SERIAL_COUNTER.next_serial(), 0);
            }
            self.mark_dirty();
            return true;
        }
        if let Some(res) = self.active_resize.take() {
            self.set_window_resizing(&res.window, false);
            self.compositor_cursor_override = None;
            self.apply_window_rect(
                &res.window,
                res.orig_rect,
                res.orig_maximized,
                res.orig_snapped,
            );
            if let Some(key) = Self::window_key(&res.window) {
                if let Some(meta) = self.window_meta.get_mut(&key) {
                    meta.anim = None;
                }
            }
            if res.keyboard_driven {
                self.unset_interactive_pointer_grab_if_active(SERIAL_COUNTER.next_serial(), 0);
            }
            self.mark_dirty();
            return true;
        }
        false
    }

    pub fn next_cascade_location(&mut self) -> Point<i32, Logical> {
        let out_geo = self.output_geometry_at(self.pointer_location);
        let out = out_geo.size;
        let (work_y, _) = self.shell.superbar.work_area_y(out, &self.shell.settings);
        let idx = self.cascade_index;
        self.cascade_index = (self.cascade_index + 1) % 6;
        let step_x = (out.w / 6).clamp(180, 340);
        let step_y = (out.h / 14).clamp(52, 92);
        let x = out_geo.loc.x + (76 + idx * step_x).min((out.w - 580).max(40));
        let y = out_geo.loc.y + work_y + (74 + idx * step_y).min((out.h - 420).max(56));
        Point::from((x, y))
    }

    /// Unconstrain cascading XDG popups against output bounds respecting live taskbar height.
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

        let bar_h = if self.shell.settings.auto_hide_taskbar {
            0
        } else {
            self.shell.settings.effective_taskbar_height()
        };
        let mut target = compute_popup_target_rect(out_geo, win_loc, bar_h);
        let popup_offset = get_popup_toplevel_coords(&kind);
        target.loc -= popup_offset;

        let geo = positioner.get_unconstrained_geometry(target);
        popup.with_pending_state(|st| {
            st.geometry = geo;
            st.positioner = positioner;
        });
    }
}

/// Clamp a requested window size against Wayland `xdg_toplevel` / ICCCM `WM_NORMAL_HINTS`
/// `(min_size, max_size)` constraints (`0` on an axis means unbounded on that axis).
pub fn clamp_size_to_constraints(
    size: Size<i32, Logical>,
    min_size: Option<Size<i32, Logical>>,
    max_size: Option<Size<i32, Logical>>,
) -> Size<i32, Logical> {
    let min_w = min_size.map(|s| s.w).filter(|&w| w > 0).unwrap_or(120).max(1);
    let min_h = min_size.map(|s| s.h).filter(|&h| h > 0).unwrap_or(96).max(1);
    let max_w = max_size
        .map(|s| s.w)
        .filter(|&w| w > 0)
        .map(|w| w.max(min_w))
        .unwrap_or(i32::MAX);
    let max_h = max_size
        .map(|s| s.h)
        .filter(|&h| h > 0)
        .map(|h| h.max(min_h))
        .unwrap_or(i32::MAX);
    Size::from((size.w.clamp(min_w, max_w), size.h.clamp(min_h, max_h)))
}

/// Pure keyboard-driven interactive Move/Size step helper (used when Window System Menu -> Move / Size
/// is controlled via Arrow keys, Enter, and Esc).
#[cfg_attr(not(test), allow(dead_code))]
pub fn compute_keyboard_move_or_resize_step(
    cur: Rectangle<i32, Logical>,
    dx: i32,
    dy: i32,
    is_resize: bool,
    min_size: Size<i32, Logical>,
) -> Rectangle<i32, Logical> {
    compute_keyboard_move_or_resize_step_clamped(cur, dx, dy, is_resize, Some(min_size), None)
}

/// Keyboard-driven interactive Move/Size step enforcing BOTH `min_size` and `max_size` (`WM_GETMINMAXINFO`).
pub fn compute_keyboard_move_or_resize_step_clamped(
    cur: Rectangle<i32, Logical>,
    dx: i32,
    dy: i32,
    is_resize: bool,
    min_size: Option<Size<i32, Logical>>,
    max_size: Option<Size<i32, Logical>>,
) -> Rectangle<i32, Logical> {
    if is_resize {
        let raw = Size::from(((cur.size.w + dx).max(1), (cur.size.h + dy).max(1)));
        Rectangle::new(cur.loc, clamp_size_to_constraints(raw, min_size, max_size))
    } else {
        Rectangle::new(Point::from((cur.loc.x + dx, cur.loc.y + dy)), cur.size)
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

        let inside = clamp_point_to_outputs(Point::from((3000.0, 500.0)), &rects);
        assert_eq!(inside, Point::from((3000.0, 500.0)));

        let clamped = clamp_point_to_outputs(Point::from((3000.0, 1300.0)), &rects);
        assert_eq!(clamped, Point::from((3000.0, 1079.0)));

        let left_clamp = clamp_point_to_outputs(Point::from((-50.0, 400.0)), &rects);
        assert_eq!(left_clamp, Point::from((0.0, 400.0)));
    }

    #[test]
    fn test_keyboard_move_and_resize_step_respects_min_size() {
        let orig = Rectangle::new(Point::from((200, 120)), Size::from((600, 400)));
        let moved = compute_keyboard_move_or_resize_step(orig, 16, -16, false, Size::from((260, 160)));
        assert_eq!(moved, Rectangle::new(Point::from((216, 104)), Size::from((600, 400))));
        let resized = compute_keyboard_move_or_resize_step(orig, -500, -500, true, Size::from((260, 160)));
        assert_eq!(resized, Rectangle::new(Point::from((200, 120)), Size::from((260, 160))));
    }

    #[test]
    fn test_wayland_min_max_size_clamp_and_keyboard_resize_bounds() {
        // Clamps within both min_size and max_size
        let mn = Some(Size::from((320, 240)));
        let mx = Some(Size::from((800, 600)));
        assert_eq!(
            clamp_size_to_constraints(Size::from((100, 100)), mn, mx),
            Size::from((320, 240))
        );
        assert_eq!(
            clamp_size_to_constraints(Size::from((1920, 1080)), mn, mx),
            Size::from((800, 600))
        );

        // Per-axis 0 means unconstrained on that axis!
        assert_eq!(
            clamp_size_to_constraints(
                Size::from((1400, 900)),
                Some(Size::from((300, 0))),
                Some(Size::from((0, 600))),
            ),
            Size::from((1400, 600))
        );

        // Fixed-size window stays locked at exact dimensions during keyboard resize!
        let fixed = Rectangle::new(Point::from((100, 100)), Size::from((360, 480)));
        let stepped = compute_keyboard_move_or_resize_step_clamped(
            fixed,
            64,
            -64,
            true,
            Some(Size::from((360, 480))),
            Some(Size::from((360, 480))),
        );
        assert_eq!(stepped.size, Size::from((360, 480)));
    }
}
