//! PoC-2 GPU DWM Motion Engine:
//! - Win7 `UxTheme` 225ms Fade-In / 1000ms Afterglow Decay for SSD caption buttons
//! - Smooth 60/75fps Window Open / Maximize / Restore / Aero Snap / Minimize morph animations
//! - Hardware 3D Perspective Flip 3D (`Super+Tab`) camera & stack interpolator
//! - Aero Snap edge preview zone & glass ripple state

use std::time::Instant;

use smithay::utils::{Logical, Point, Rectangle, Size};

use crate::config::{
    AERO_BEZEL_PX, AERO_TASKBAR_H_PX, AERO_TITLEBAR_H_PX, CAPTION_HOVER_IN_MS, CAPTION_HOVER_OUT_MS,
};

/// Smooth cubic ease-out (`1 - (1 - t)^3`) matching Win7 DWM window transition curves.
pub fn ease_out_cubic(t: f32) -> f32 {
    let c = t.clamp(0.0, 1.0);
    let inv = 1.0 - c;
    1.0 - inv * inv * inv
}

/// Per-window smooth caption button hover glow (`[min, max, close]` in `0.0..=1.0`).
/// Follows exact Win7 SP1 `UxTheme.dll` PushButton kinetics: `225ms` fade-in, `1000ms` fade-out!
#[derive(Debug, Clone, Copy, Default)]
pub struct CaptionHoverGlow {
    pub values: [f32; 3],
}

impl CaptionHoverGlow {
    /// Advance all 3 glow channels by `dt_ms` toward `hovered_idx` (`Some(0)=Min, 1=Max, 2=Close`).
    pub fn step(&mut self, hovered_idx: Option<usize>, dt_ms: f32) {
        let dt = dt_ms.clamp(0.0, 100.0);
        for i in 0..3 {
            let active = hovered_idx == Some(i);
            if active {
                self.values[i] = (self.values[i] + dt / CAPTION_HOVER_IN_MS).min(1.0);
            } else {
                self.values[i] = (self.values[i] - dt / CAPTION_HOVER_OUT_MS).max(0.0);
            }
        }
    }
}

/// Active GPU window animation state (zero Mutter ghosting; interpolated directly at 74.6Hz).
#[derive(Debug, Clone)]
pub enum WindowAnim {
    Opening {
        started: Instant,
        duration_ms: f32,
    },
    RectMorph {
        from: Rectangle<i32, Logical>,
        to: Rectangle<i32, Logical>,
        started: Instant,
        duration_ms: f32,
    },
    MinimizeGlide {
        from: Rectangle<i32, Logical>,
        to_slot: Rectangle<i32, Logical>,
        started: Instant,
        duration_ms: f32,
        hiding: bool,
    },
}

/// Evaluated per-frame visual transform for a window during an active animation.
#[derive(Debug, Clone, Copy)]
pub struct WindowVisualTransform {
    pub alpha: f32,
    #[allow(dead_code)]
    pub scale: f32,
    pub offset: Point<i32, Logical>,
    pub morph_rect: Option<Rectangle<i32, Logical>>,
    pub finished: bool,
}

impl WindowAnim {
    pub fn opening() -> Self {
        Self::Opening {
            started: Instant::now(),
            duration_ms: 175.0,
        }
    }

    pub fn morph(from: Rectangle<i32, Logical>, to: Rectangle<i32, Logical>) -> Self {
        Self::RectMorph {
            from,
            to,
            started: Instant::now(),
            duration_ms: 200.0, // Matches Win7 SP1 183-220ms maximize/restore window within ±16ms!
        }
    }

    pub fn minimize(from: Rectangle<i32, Logical>, to_slot: Rectangle<i32, Logical>, hiding: bool) -> Self {
        Self::MinimizeGlide {
            from,
            to_slot,
            started: Instant::now(),
            duration_ms: 210.0,
            hiding,
        }
    }

    pub fn evaluate(&self, now: Instant) -> WindowVisualTransform {
        match *self {
            Self::Opening { started, duration_ms } => {
                let raw = (now.saturating_duration_since(started).as_secs_f32() * 1000.0) / duration_ms;
                let e = ease_out_cubic(raw);
                WindowVisualTransform {
                    alpha: e,
                    scale: 0.94 + 0.06 * e,
                    offset: Point::from((0, ((1.0 - e) * 14.0).round() as i32)),
                    morph_rect: None,
                    finished: raw >= 1.0,
                }
            }
            Self::RectMorph {
                from,
                to,
                started,
                duration_ms,
            } => {
                let raw = (now.saturating_duration_since(started).as_secs_f32() * 1000.0) / duration_ms;
                let e = ease_out_cubic(raw);
                let lerp = |a: i32, b: i32| (a as f32 + (b - a) as f32 * e).round() as i32;
                let cur = Rectangle::new(
                    Point::from((lerp(from.loc.x, to.loc.x), lerp(from.loc.y, to.loc.y))),
                    Size::from((
                        lerp(from.size.w, to.size.w).max(64),
                        lerp(from.size.h, to.size.h).max(48),
                    )),
                );
                WindowVisualTransform {
                    alpha: 1.0,
                    scale: 1.0,
                    offset: Point::from((0, 0)),
                    morph_rect: Some(cur),
                    finished: raw >= 1.0,
                }
            }
            Self::MinimizeGlide {
                from,
                to_slot,
                started,
                duration_ms,
                hiding,
            } => {
                let raw = (now.saturating_duration_since(started).as_secs_f32() * 1000.0) / duration_ms;
                let e = ease_out_cubic(raw);
                let t = if hiding { e } else { 1.0 - e };
                let lerp = |a: i32, b: i32| (a as f32 + (b - a) as f32 * t).round() as i32;
                let cur = Rectangle::new(
                    Point::from((lerp(from.loc.x, to_slot.loc.x), lerp(from.loc.y, to_slot.loc.y))),
                    Size::from((
                        lerp(from.size.w, to_slot.size.w).max(48),
                        lerp(from.size.h, to_slot.size.h).max(32),
                    )),
                );
                WindowVisualTransform {
                    alpha: (1.0 - t * 0.85).clamp(0.0, 1.0),
                    scale: 1.0,
                    offset: Point::from((0, 0)),
                    morph_rect: Some(cur),
                    finished: raw >= 1.0,
                }
            }
        }
    }
}

/// Aero Snap edge zones (drag-to-edge or `Super+Left/Right/Up`).
#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub enum AeroSnapZone {
    LeftHalf,
    RightHalf,
    Maximize,
}

impl AeroSnapZone {
    /// Detect if pointer is touching a screen edge during window drag.
    pub fn detect_at_edge(pt: Point<f64, Logical>, out: Size<i32, Logical>) -> Option<Self> {
        let edge_px = 10.0;
        if pt.y <= edge_px {
            Some(Self::Maximize)
        } else if pt.x <= edge_px {
            Some(Self::LeftHalf)
        } else if pt.x >= (out.w as f64 - edge_px) {
            Some(Self::RightHalf)
        } else {
            None
        }
    }

    /// Compute the target client content rectangle (leaving room for SSD bezel + bottom 50px Superbar).
    #[cfg_attr(not(test), allow(dead_code))]
    pub fn client_rect(self, out: Size<i32, Logical>, uses_ssd: bool) -> Rectangle<i32, Logical> {
        let work_h = (out.h - AERO_TASKBAR_H_PX).max(240);
        let bezel = if uses_ssd { AERO_BEZEL_PX } else { 0 };
        let top_h = if uses_ssd { AERO_TITLEBAR_H_PX } else { 0 };

        match self {
            Self::LeftHalf => Rectangle::new(
                Point::from((bezel, top_h)),
                Size::from((((out.w / 2) - bezel * 2).max(280), (work_h - top_h - bezel).max(200))),
            ),
            Self::RightHalf => {
                let half_w = out.w / 2;
                Rectangle::new(
                    Point::from((half_w + bezel, top_h)),
                    Size::from((((out.w - half_w) - bezel * 2).max(280), (work_h - top_h - bezel).max(200))),
                )
            }
            Self::Maximize => Rectangle::new(
                Point::from((bezel, top_h)),
                Size::from(((out.w - bezel * 2).max(320), (work_h - top_h - bezel).max(200))),
            ),
        }
    }

    /// Compute the translucent Win7 Aero Snap glass preview overlay rectangle.
    pub fn preview_rect(self, out: Size<i32, Logical>) -> Rectangle<i32, Logical> {
        let work_h = (out.h - AERO_TASKBAR_H_PX).max(240);
        let pad = 8;
        match self {
            Self::LeftHalf => Rectangle::new(
                Point::from((pad, pad)),
                Size::from(((out.w / 2 - pad * 2).max(200), (work_h - pad * 2).max(160))),
            ),
            Self::RightHalf => {
                let half = out.w / 2;
                Rectangle::new(
                    Point::from((half + pad, pad)),
                    Size::from(((out.w - half - pad * 2).max(200), (work_h - pad * 2).max(160))),
                )
            }
            Self::Maximize => Rectangle::new(
                Point::from((pad, pad)),
                Size::from(((out.w - pad * 2).max(240), (work_h - pad * 2).max(160))),
            ),
        }
    }
}

/// Hardware 3D Perspective Flip 3D (`Super+Tab`) camera & stack state.
#[derive(Debug, Clone)]
pub struct Flip3dState {
    pub active: bool,
    pub selected_idx: usize,
    pub visual_idx: f32,
    pub open_progress: f32,
}

impl Default for Flip3dState {
    fn default() -> Self {
        Self {
            active: false,
            selected_idx: 0,
            visual_idx: 0.0,
            open_progress: 0.0,
        }
    }
}

impl Flip3dState {
    pub fn open(&mut self, window_count: usize) {
        if window_count == 0 {
            return;
        }
        self.active = true;
        self.selected_idx = 0;
        self.visual_idx = 0.0;
    }

    pub fn cycle(&mut self, delta: isize, window_count: usize) {
        if window_count == 0 {
            return;
        }
        let n = window_count as isize;
        let next = ((self.selected_idx as isize + delta) % n + n) % n;
        self.selected_idx = next as usize;
    }

    pub fn close(&mut self) {
        self.active = false;
    }

    pub fn step(&mut self, dt_ms: f32) {
        let dt = dt_ms.clamp(0.0, 64.0);
        if self.active {
            self.open_progress = (self.open_progress + dt / 210.0).min(1.0);
        } else {
            self.open_progress = (self.open_progress - dt / 160.0).max(0.0);
        }
        let target = self.selected_idx as f32;
        let blend = (dt / 75.0).clamp(0.0, 1.0);
        self.visual_idx += (target - self.visual_idx) * blend;
    }

    pub fn is_visible(&self) -> bool {
        self.active || self.open_progress > 0.01
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn test_caption_hover_glow_225ms_in_1000ms_out() {
        let mut glow = CaptionHoverGlow::default();
        // 2x 56.25ms = 112.5ms hover -> ~0.5 on Close (index 2)
        glow.step(Some(2), 56.25);
        glow.step(Some(2), 56.25);
        assert!((glow.values[2] - 0.5).abs() < 0.02);
        assert_eq!(glow.values[0], 0.0);

        // Another 2x 60ms -> clamped at 1.0
        glow.step(Some(2), 60.0);
        glow.step(Some(2), 60.0);
        assert!((glow.values[2] - 1.0).abs() < 1e-4);

        // Unhover 500ms -> ~0.5 (1000ms Win7 UxTheme decay!)
        for _ in 0..10 {
            glow.step(None, 50.0);
        }
        assert!((glow.values[2] - 0.5).abs() < 0.02);
    }

    #[test]
    fn test_aero_snap_zones_2k() {
        let out = Size::from((2560, 1440));
        assert_eq!(AeroSnapZone::detect_at_edge(Point::from((3.0, 400.0)), out), Some(AeroSnapZone::LeftHalf));
        assert_eq!(AeroSnapZone::detect_at_edge(Point::from((2556.0, 400.0)), out), Some(AeroSnapZone::RightHalf));
        assert_eq!(AeroSnapZone::detect_at_edge(Point::from((1200.0, 4.0)), out), Some(AeroSnapZone::Maximize));
        assert_eq!(AeroSnapZone::detect_at_edge(Point::from((500.0, 400.0)), out), None);

        let left = AeroSnapZone::LeftHalf.client_rect(out, true);
        let right = AeroSnapZone::RightHalf.client_rect(out, true);
        assert_eq!(left.loc.x, AERO_BEZEL_PX);
        assert_eq!(right.loc.x, 1280 + AERO_BEZEL_PX);
        assert_eq!(left.size.h, 1440 - AERO_TASKBAR_H_PX - AERO_TITLEBAR_H_PX - AERO_BEZEL_PX);
    }

    #[test]
    fn test_flip3d_cycle_wraparound() {
        let mut f = Flip3dState::default();
        f.open(4);
        assert!(f.active);
        f.cycle(1, 4);
        assert_eq!(f.selected_idx, 1);
        f.cycle(-2, 4);
        assert_eq!(f.selected_idx, 3);
        for _ in 0..15 {
            f.step(16.0);
        }
        assert!((f.open_progress - 1.0).abs() < 1e-4);
    }

    #[test]
    fn test_window_opening_and_morph_animations_complete() {
        let open = WindowAnim::opening();
        let start = open.evaluate(Instant::now());
        assert!(start.alpha >= 0.0 && start.alpha <= 1.0);
        let after_open = open.evaluate(Instant::now() + std::time::Duration::from_millis(300));
        assert!(after_open.finished);
        assert!((after_open.alpha - 1.0).abs() < 1e-4);

        let from = Rectangle::new(Point::from((100, 100)), Size::from((800, 500)));
        let to = Rectangle::new(Point::from((0, 0)), Size::from((2560, 1390)));
        let morph = WindowAnim::morph(from, to);
        let done = morph.evaluate(Instant::now() + std::time::Duration::from_millis(260));
        assert!(done.finished);
        assert_eq!(done.morph_rect, Some(to));
    }

    #[test]
    fn test_window_minimize_and_unminimize_glide() {
        let win = Rectangle::new(Point::from((200, 140)), Size::from((900, 600)));
        let slot = Rectangle::new(Point::from((140, 1390)), Size::from((150, 40)));
        let min_a = WindowAnim::minimize(win, slot, true);
        let min_end = min_a.evaluate(Instant::now() + std::time::Duration::from_millis(260));
        assert!(min_end.finished);
        assert!((min_end.alpha - 0.15).abs() < 0.02);

        let unmin_a = WindowAnim::minimize(win, slot, false);
        let unmin_end = unmin_a.evaluate(Instant::now() + std::time::Duration::from_millis(260));
        assert!(unmin_end.finished);
        assert!((unmin_end.alpha - 1.0).abs() < 1e-4);
    }

    #[test]
    fn test_csd_maximize_and_snap_rects_have_zero_ssd_inset() {
        let out = Size::from((2560, 1440));
        let csd_max = AeroSnapZone::Maximize.client_rect(out, false);
        assert_eq!(csd_max.loc, Point::from((0, 0)));
        assert_eq!(csd_max.size, Size::from((2560, 1440 - AERO_TASKBAR_H_PX)));
        let csd_left = AeroSnapZone::LeftHalf.client_rect(out, false);
        assert_eq!(csd_left.loc, Point::from((0, 0)));
        assert_eq!(csd_left.size, Size::from((1280, 1440 - AERO_TASKBAR_H_PX)));
    }

    #[test]
    fn test_flip3d_close_and_empty_deck_safe() {
        let mut f = Flip3dState::default();
        f.open(0);
        assert_eq!(f.selected_idx, 0);
        f.cycle(1, 0);
        f.open(3);
        f.close();
        assert!(!f.active);
        for _ in 0..20 {
            f.step(16.0);
        }
        assert!(f.open_progress < 1e-3);
        assert!(!f.is_visible());
    }
}
