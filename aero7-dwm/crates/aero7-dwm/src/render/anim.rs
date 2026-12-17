//! PoC-2 GPU DWM Motion Engine:
//! - Win7 `UxTheme` 225ms Fade-In / 1000ms Afterglow Decay for SSD caption buttons
//! - Smooth 60/75fps Window Open / Maximize / Restore / Aero Snap / Minimize morph animations
//! - Hardware 3D Perspective Flip 3D (`Super+Tab`) camera & stack interpolator
//! - Aero Snap edge preview zone & glass ripple state

use std::time::Instant;

use smithay::utils::{Logical, Point, Rectangle, Size};

use crate::{
    config::{AERO_BEZEL_PX, AERO_TASKBAR_H_PX, AERO_TITLEBAR_H_PX, CAPTION_HOVER_IN_MS, CAPTION_HOVER_OUT_MS},
    wm::AeroWindowKey,
};

/// Smooth cubic ease-out (`1 - (1 - t)^3`) matching Win7 DWM window transition curves.
pub fn ease_out_cubic(t: f32) -> f32 {
    let c = t.clamp(0.0, 1.0);
    let inv = 1.0 - c;
    1.0 - inv * inv * inv
}

/// Smooth quintic ease-out (`1 - (1 - t)^5`) for silky Win7 3D settle deceleration.
pub fn ease_out_quint(t: f32) -> f32 {
    let c = t.clamp(0.0, 1.0);
    let inv = 1.0 - c;
    1.0 - inv * inv * inv * inv * inv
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
        start_alpha: f32,
        end_alpha: f32,
        start_tilt_x: f32,
    },
}

/// Evaluated per-frame visual transform for a window during an active 3D DWM animation.
#[derive(Debug, Clone, Copy)]
pub struct WindowVisualTransform {
    pub alpha: f32,
    pub scale: f32,
    /// 3D perspective backward X-axis tilt (`0.0` = flat, `~0.07` = Win7 SP1 open/close/minimize tilt).
    pub tilt_x: f32,
    pub offset: Point<i32, Logical>,
    pub morph_rect: Option<Rectangle<i32, Logical>>,
    pub finished: bool,
}

/// Detached 3D closing ghost for a recently closed window (195ms Win7 backward tilt + shrink + fade).
#[derive(Debug, Clone)]
pub struct ClosingWindowGhost {
    pub id: u64,
    pub key: AeroWindowKey,
    pub outer_rect: Rectangle<i32, Logical>,
    pub started: Instant,
    pub duration_ms: f32,
}

impl ClosingWindowGhost {
    pub fn new(id: u64, key: AeroWindowKey, outer_rect: Rectangle<i32, Logical>) -> Self {
        Self {
            id,
            key,
            outer_rect,
            started: Instant::now(),
            duration_ms: 150.0, // M-99-4 DWM2-16: Win7 SP1 exact 150ms closing ghost contraction
        }
    }

    pub fn evaluate(&self, now: Instant) -> WindowVisualTransform {
        let raw = (now.saturating_duration_since(self.started).as_secs_f32() * 1000.0) / self.duration_ms;
        let e = ease_out_cubic(raw);
        WindowVisualTransform {
            alpha: (1.0 - e).clamp(0.0, 1.0),
            scale: 1.0 - 0.075 * e,
            tilt_x: 0.068 * e,
            offset: Point::from((0, (e * 8.0).round() as i32)),
            morph_rect: None,
            finished: raw >= 1.0,
        }
    }
}

/// Expanding Win7 Aero Snap glass water ripple ring at the snapped screen edge (`260ms` — DWM2-19).
#[derive(Debug, Clone, Copy)]
pub struct SnapRippleEffect {
    pub center: Point<i32, Logical>,
    pub started: Instant,
    pub duration_ms: f32,
}

impl SnapRippleEffect {
    pub fn new(center: Point<i32, Logical>) -> Self {
        Self {
            center,
            started: Instant::now(),
            duration_ms: 260.0,
        }
    }

    pub fn progress(&self, now: Instant) -> Option<f32> {
        let raw = (now.saturating_duration_since(self.started).as_secs_f32() * 1000.0) / self.duration_ms;
        if raw >= 1.0 {
            None
        } else {
            Some(ease_out_cubic(raw))
        }
    }
}

impl WindowAnim {
    pub fn opening() -> Self {
        Self::Opening {
            started: Instant::now(),
            duration_ms: 175.0, // M-99-4 DWM2-15: Exact Win7 SP1 175ms 3D perspective window open (0.92->1.0, 6deg->0)
        }
    }

    #[cfg_attr(not(test), allow(dead_code))]
    pub fn morph(from: Rectangle<i32, Logical>, to: Rectangle<i32, Logical>) -> Self {
        Self::RectMorph {
            from,
            to,
            started: Instant::now(),
            duration_ms: 185.0, // M-99-4 DWM2-18: Exact Win7 SP1 183-220ms maximize/restore morph
        }
    }

    #[cfg_attr(not(test), allow(dead_code))]
    pub fn minimize(from: Rectangle<i32, Logical>, to_slot: Rectangle<i32, Logical>, hiding: bool) -> Self {
        Self::minimize_at(from, to_slot, hiding, Instant::now())
    }

    fn minimize_at(
        win_rect: Rectangle<i32, Logical>,
        slot: Rectangle<i32, Logical>,
        hiding: bool,
        now: Instant,
    ) -> Self {
        let (start_rect, end_rect, start_alpha, end_alpha) = if hiding {
            (win_rect, slot, 1.0, 0.15)
        } else {
            (slot, win_rect, 0.15, 1.0)
        };
        Self::MinimizeGlide {
            from: start_rect,
            to_slot: end_rect,
            started: now,
            duration_ms: 210.0, // M-99-4 DWM2-17: Exact Win7 SP1 210ms minimize/unminimize glide
            hiding,
            start_alpha,
            end_alpha,
            start_tilt_x: 0.0,
        }
    }

    /// Interruptible `CStoryboard` rect-morph handoff:
    /// if a previous animation is still in flight at `now`, sample its live interpolated rect
    /// as the new start state and scale duration proportionally to remaining travel fraction
    /// (clamped to `[70ms, base_ms]`), eliminating snap-back teleports on mid-flight reversals!
    pub fn handoff_morph(
        prev: Option<&WindowAnim>,
        now: Instant,
        fallback_from: Rectangle<i32, Logical>,
        target: Rectangle<i32, Logical>,
        base_ms: u64,
    ) -> Self {
        let base_f = (base_ms.max(70)) as f32;
        if let Some(p) = prev {
            let tr = p.evaluate(now);
            if !tr.finished {
                let live_from = tr
                    .morph_rect
                    .unwrap_or_else(|| Rectangle::new(fallback_from.loc + tr.offset, fallback_from.size));
                let full_dist = rect_travel_distance(fallback_from, target);
                let rem_dist = rect_travel_distance(live_from, target);
                let frac = if full_dist > 1.0 {
                    (rem_dist / full_dist).clamp(0.0, 1.0)
                } else {
                    1.0
                };
                let dur = (base_f * frac).clamp(70.0, base_f);
                return Self::RectMorph {
                    from: live_from,
                    to: target,
                    started: now,
                    duration_ms: dur,
                };
            }
        }
        Self::RectMorph {
            from: fallback_from,
            to: target,
            started: now,
            duration_ms: base_f,
        }
    }

    /// Interruptible `CStoryboard` minimize/unminimize handoff:
    /// preserves live mid-flight `(rect, alpha, tilt_x)` and scales remaining duration in `[70ms, 210ms]`.
    pub fn handoff_minimize(
        prev: Option<&WindowAnim>,
        now: Instant,
        win_rect: Rectangle<i32, Logical>,
        slot: Rectangle<i32, Logical>,
        hiding: bool,
    ) -> Self {
        let base_f = 210.0f32;
        let end_rect = if hiding { slot } else { win_rect };
        let end_alpha = if hiding { 0.15 } else { 1.0 };
        if let Some(p) = prev {
            let tr = p.evaluate(now);
            if !tr.finished {
                let live_from = tr
                    .morph_rect
                    .unwrap_or_else(|| Rectangle::new(win_rect.loc + tr.offset, win_rect.size));
                let full_dist = rect_travel_distance(win_rect, slot);
                let rem_dist = rect_travel_distance(live_from, end_rect);
                let frac = if full_dist > 1.0 {
                    (rem_dist / full_dist).clamp(0.0, 1.0)
                } else {
                    1.0
                };
                let dur = (base_f * frac).clamp(70.0, base_f);
                return Self::MinimizeGlide {
                    from: live_from,
                    to_slot: end_rect,
                    started: now,
                    duration_ms: dur,
                    hiding,
                    start_alpha: tr.alpha,
                    end_alpha,
                    start_tilt_x: tr.tilt_x,
                };
            }
        }
        Self::minimize_at(win_rect, slot, hiding, now)
    }

    pub fn evaluate(&self, now: Instant) -> WindowVisualTransform {
        match *self {
            Self::Opening { started, duration_ms } => {
                let raw = (now.saturating_duration_since(started).as_secs_f32() * 1000.0) / duration_ms;
                let e = ease_out_cubic(raw);
                let eq = ease_out_quint(raw);
                WindowVisualTransform {
                    alpha: (e * 1.18).clamp(0.0, 1.0),
                    scale: 0.92 + 0.08 * eq,
                    tilt_x: 0.064 * (1.0 - eq),
                    offset: Point::from((0, ((1.0 - eq) * 10.0).round() as i32)),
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
                    tilt_x: 0.0,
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
                start_alpha,
                end_alpha,
                start_tilt_x,
            } => {
                let raw = (now.saturating_duration_since(started).as_secs_f32() * 1000.0) / duration_ms.max(1.0);
                let e = ease_out_cubic(raw);
                let lerp = |a: i32, b: i32| (a as f32 + (b - a) as f32 * e).round() as i32;
                let arc_y = ((e * std::f32::consts::PI).sin() * 16.0).round() as i32;
                let cur = Rectangle::new(
                    Point::from((lerp(from.loc.x, to_slot.loc.x), lerp(from.loc.y, to_slot.loc.y) + arc_y)),
                    Size::from((
                        lerp(from.size.w, to_slot.size.w).max(48),
                        lerp(from.size.h, to_slot.size.h).max(32),
                    )),
                );
                let alpha_curve = if hiding { e * e } else { 1.0 - (1.0 - e) * (1.0 - e) };
                let alpha = (start_alpha + (end_alpha - start_alpha) * alpha_curve).clamp(0.0, 1.0);
                let tilt_x = start_tilt_x * (1.0 - e) + 0.070 * (e * std::f32::consts::PI).sin();
                WindowVisualTransform {
                    alpha,
                    scale: 1.0,
                    tilt_x,
                    offset: Point::from((0, 0)),
                    morph_rect: Some(cur),
                    finished: raw >= 1.0,
                }
            }
        }
    }
}

fn rect_travel_distance(a: Rectangle<i32, Logical>, b: Rectangle<i32, Logical>) -> f32 {
    let dx = (a.loc.x - b.loc.x) as f32;
    let dy = (a.loc.y - b.loc.y) as f32;
    let dw = (a.size.w - b.size.w) as f32;
    let dh = (a.size.h - b.size.h) as f32;
    (dx * dx + dy * dy).sqrt() + (dw * dw + dh * dh).sqrt()
}

/// Aero Snap edge zones (drag-to-edge or `Super+Left/Right/Up`).
#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub enum AeroSnapZone {
    LeftHalf,
    RightHalf,
    Maximize,
}

/// Win7 `MouseMonitorEscapeSpeed` equivalent: on a shared edge between adjacent monitors,
/// pointer velocity `>= 8.0 px/tick` glides smoothly across without false Aero Snap.
pub const SHARED_EDGE_SNAP_MAX_SPEED_PX: f64 = 8.0;

/// Classify whether a monitor's left and right edges are shared with another connected monitor.
/// Returns `(left_is_shared, right_is_shared)`.
pub fn monitor_has_shared_edges(
    mon: Rectangle<i32, Logical>,
    all_outputs: &[Rectangle<i32, Logical>],
) -> (bool, bool) {
    let mon_x0 = mon.loc.x;
    let mon_x1 = mon.loc.x + mon.size.w;
    let mon_y0 = mon.loc.y;
    let mon_y1 = mon.loc.y + mon.size.h;
    let mut left_shared = false;
    let mut right_shared = false;
    for &other in all_outputs {
        if other == mon {
            continue;
        }
        let oy0 = other.loc.y;
        let oy1 = other.loc.y + other.size.h;
        let y_overlaps = oy0 < mon_y1 && oy1 > mon_y0;
        if !y_overlaps {
            continue;
        }
        let ox0 = other.loc.x;
        let ox1 = other.loc.x + other.size.w;
        if (ox1 - mon_x0).abs() <= 2 {
            left_shared = true;
        }
        if (ox0 - mon_x1).abs() <= 2 {
            right_shared = true;
        }
    }
    (left_shared, right_shared)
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

    /// Multi-monitor sticky edge snap detection (Win7 `MouseMonitorEscapeSpeed` parity):
    /// - Top-edge `Maximize` snap ALWAYS triggers cleanly.
    /// - Outer monitor edges ALWAYS trigger `LeftHalf`/`RightHalf` snap.
    /// - Shared inner edges between adjacent monitors suppress snap during fast cross-monitor
    ///   drags (`cursor_speed_px >= SHARED_EDGE_SNAP_MAX_SPEED_PX`), snapping only when deliberate.
    pub fn detect_at_edge_multimon(
        local_pt: Point<f64, Logical>,
        mon_geo: Rectangle<i32, Logical>,
        all_outputs: &[Rectangle<i32, Logical>],
        cursor_speed_px: f64,
    ) -> Option<Self> {
        let zone = Self::detect_at_edge(local_pt, mon_geo.size)?;
        let (left_shared, right_shared) = monitor_has_shared_edges(mon_geo, all_outputs);
        match zone {
            Self::Maximize => Some(Self::Maximize),
            Self::LeftHalf if left_shared && cursor_speed_px >= SHARED_EDGE_SNAP_MAX_SPEED_PX => None,
            Self::RightHalf if right_shared && cursor_speed_px >= SHARED_EDGE_SNAP_MAX_SPEED_PX => None,
            other => Some(other),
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

/// M-99-4 DWM2-22: Live mouse-drag Aero Shake horizontal reversal detector.
/// Fires when a dragged titlebar reverses horizontal direction >= 3 times (each swing >= 38px)
/// within a rolling 750ms window.
#[derive(Debug, Clone)]
pub struct AeroShakeDetector {
    last_x: f64,
    anchor_x: f64,
    last_dir: i8,
    reversals: Vec<Instant>,
}

impl AeroShakeDetector {
    pub fn new(start_x: f64) -> Self {
        Self {
            last_x: start_x,
            anchor_x: start_x,
            last_dir: 0,
            reversals: Vec::new(),
        }
    }

    /// Feed a new pointer X coordinate at `now`. Returns `true` when an Aero Shake gesture completes.
    pub fn feed(&mut self, x: f64, now: Instant) -> bool {
        let dx = x - self.last_x;
        self.last_x = x;
        if dx.abs() < 2.0 {
            return false;
        }
        let dir = if dx > 0.0 { 1i8 } else { -1i8 };
        if self.last_dir == 0 {
            self.last_dir = dir;
            self.anchor_x = x;
            return false;
        }
        if dir != self.last_dir {
            let swing = (x - self.anchor_x).abs();
            if swing >= 38.0 {
                self.reversals.push(now);
                self.reversals
                    .retain(|t| now.saturating_duration_since(*t).as_millis() <= 750);
                self.last_dir = dir;
                self.anchor_x = x;
                if self.reversals.len() >= 3 {
                    self.reversals.clear();
                    return true;
                }
            }
        } else if (dir > 0 && x > self.anchor_x) || (dir < 0 && x < self.anchor_x) {
            // Keep tracking extreme excursion only when reversing; anchor stays at leg origin.
        }
        false
    }
}

/// Hardware 3D Perspective Flip 3D (`Super+Tab`) camera & continuous-arc stack state (DWM2-25).
#[derive(Debug, Clone)]
pub struct Flip3dState {
    pub active: bool,
    pub selected_idx: usize,
    /// Continuous unwrapped target index so wrap-around glides forward cleanly without rewinding.
    pub target_pos: f32,
    pub visual_idx: f32,
    pub open_progress: f32,
}

impl Default for Flip3dState {
    fn default() -> Self {
        Self {
            active: false,
            selected_idx: 0,
            target_pos: 0.0,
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
        self.target_pos = 0.0;
        self.visual_idx = 0.0;
    }

    pub fn cycle(&mut self, delta: isize, window_count: usize) {
        if window_count == 0 {
            return;
        }
        let n = window_count as isize;
        let next = ((self.selected_idx as isize + delta) % n + n) % n;
        self.selected_idx = next as usize;
        self.target_pos += delta as f32;
    }

    pub fn close(&mut self) {
        self.active = false;
    }

    pub fn step(&mut self, dt_ms: f32) {
        let dt = dt_ms.clamp(0.0, 64.0);
        if self.active {
            self.open_progress = (self.open_progress + dt / 190.0).min(1.0);
        } else {
            self.open_progress = (self.open_progress - dt / 150.0).max(0.0);
        }
        let blend = 1.0 - (-dt / 62.0).exp();
        self.visual_idx += (self.target_pos - self.visual_idx) * blend;
        if (self.target_pos - self.visual_idx).abs() < 0.002 {
            self.visual_idx = self.target_pos;
        }
    }

    pub fn is_visible(&self) -> bool {
        self.active || self.open_progress > 0.01
    }

    pub fn is_animating(&self) -> bool {
        (self.active && self.open_progress < 0.999)
            || (!self.active && self.open_progress > 0.001)
            || (self.target_pos - self.visual_idx).abs() > 0.003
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
        assert!(start.tilt_x > 0.04, "Win7 open should start with 3D backward tilt");
        let after_open = open.evaluate(Instant::now() + std::time::Duration::from_millis(300));
        assert!(after_open.finished);
        assert!((after_open.alpha - 1.0).abs() < 1e-4);
        assert!(after_open.tilt_x.abs() < 1e-4);

        let ghost = ClosingWindowGhost::new(
            1,
            AeroWindowKey::X11(42),
            Rectangle::new(Point::from((100, 100)), Size::from((800, 500))),
        );
        let g_mid = ghost.evaluate(Instant::now() + std::time::Duration::from_millis(75));
        assert!(!g_mid.finished && g_mid.tilt_x > 0.02 && g_mid.alpha < 0.8);
        let g_end = ghost.evaluate(Instant::now() + std::time::Duration::from_millis(180));
        assert!(g_end.finished && g_end.alpha < 1e-4);

        let ripple = SnapRippleEffect::new(Point::from((1280, 12)));
        assert!(ripple.progress(Instant::now() + std::time::Duration::from_millis(80)).is_some());
        assert!(ripple.progress(Instant::now() + std::time::Duration::from_millis(300)).is_none());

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

    #[test]
    fn test_aero_shake_gesture_detector() {
        let t0 = Instant::now();
        let mut d = AeroShakeDetector::new(400.0);
        assert!(!d.feed(470.0, t0 + std::time::Duration::from_millis(40)));
        assert!(!d.feed(390.0, t0 + std::time::Duration::from_millis(120))); // reversal 1
        assert!(!d.feed(475.0, t0 + std::time::Duration::from_millis(210))); // reversal 2
        assert!(d.feed(380.0, t0 + std::time::Duration::from_millis(300)));  // reversal 3 -> shake!
        // Immediate next single move does not double-fire
        assert!(!d.feed(450.0, t0 + std::time::Duration::from_millis(360)));
    }

    #[test]
    fn test_flip3d_continuous_arc_interpolation() {
        let mut f = Flip3dState::default();
        f.open(4);
        f.cycle(1, 4);
        assert_eq!(f.selected_idx, 1);
        assert!((f.target_pos - 1.0).abs() < 1e-4);
        f.step(30.0);
        assert!(f.visual_idx > 0.1 && f.visual_idx < 0.9, "Flip3D should glide continuously");
        assert!(f.is_animating());
        // Wrap around from 3 -> 0 continues monotonically forward (+1, not -3!)
        f.cycle(3, 4);
        assert_eq!(f.selected_idx, 0);
        assert!((f.target_pos - 4.0).abs() < 1e-4);
    }

    #[test]
    fn test_interruptible_cstoryboard_handoff_morph_and_minimize() {
        let t0 = Instant::now();
        let normal = Rectangle::new(Point::from((200, 140)), Size::from((800, 500)));
        let max_rect = Rectangle::new(Point::from((0, 36)), Size::from((2560, 1354)));

        // Start Maximize morph, then reverse to Restore mid-flight (at t0 + 40ms)!
        let anim1 = WindowAnim::handoff_morph(None, t0, normal, max_rect, 185);
        let t_mid = t0 + std::time::Duration::from_millis(40);
        let mid_state = anim1.evaluate(t_mid);
        assert!(!mid_state.finished);
        let live_rect = mid_state.morph_rect.expect("in-flight morph rect");

        let anim2 = WindowAnim::handoff_morph(Some(&anim1), t_mid, max_rect, normal, 185);
        // Zero snap-back teleport: anim2 MUST start at the exact live interpolated rect!
        let handoff_start = anim2.evaluate(t_mid);
        assert_eq!(handoff_start.morph_rect, Some(live_rect));
        // Duration must be scaled down cleanly within [70ms, 185ms]
        match anim2 {
            WindowAnim::RectMorph { duration_ms, .. } => {
                assert!(duration_ms >= 70.0 && duration_ms <= 185.0, "unexpected dur: {duration_ms}");
            }
            _ => panic!("expected RectMorph"),
        }
        let done = anim2.evaluate(t_mid + std::time::Duration::from_millis(200));
        assert!(done.finished);
        assert_eq!(done.morph_rect, Some(normal));

        // Minimize -> mid-flight Unminimize handoff preserves live rect, alpha & tilt!
        let slot = Rectangle::new(Point::from((120, 1390)), Size::from((140, 40)));
        let min1 = WindowAnim::handoff_minimize(None, t0, normal, slot, true);
        let t_min_mid = t0 + std::time::Duration::from_millis(80);
        let min_tr = min1.evaluate(t_min_mid);
        assert!(!min_tr.finished);
        let unmin = WindowAnim::handoff_minimize(Some(&min1), t_min_mid, normal, slot, false);
        let unmin_start = unmin.evaluate(t_min_mid);
        assert_eq!(unmin_start.morph_rect, min_tr.morph_rect);
        assert!((unmin_start.alpha - min_tr.alpha).abs() < 1e-4);
        assert!((unmin_start.tilt_x - min_tr.tilt_x).abs() < 1e-4);
        let unmin_end = unmin.evaluate(t_min_mid + std::time::Duration::from_millis(220));
        assert!(unmin_end.finished);
        assert!((unmin_end.alpha - 1.0).abs() < 1e-4);
    }

    #[test]
    fn test_multimon_inner_edge_sticky_snap_barrier() {
        let mon_l = Rectangle::new(Point::from((0, 0)), Size::from((2560, 1440)));
        let mon_r = Rectangle::new(Point::from((2560, 0)), Size::from((1920, 1080)));
        let all = [mon_l, mon_r];

        assert_eq!(monitor_has_shared_edges(mon_l, &all), (false, true));
        assert_eq!(monitor_has_shared_edges(mon_r, &all), (true, false));

        // Fast cross-monitor drag across shared right edge of mon_l (speed 20px > 8px) -> NO false snap!
        assert_eq!(
            AeroSnapZone::detect_at_edge_multimon(Point::from((2554.0, 500.0)), mon_l, &all, 20.0),
            None
        );
        // Slow deliberate push into shared right edge (speed 3px < 8px) -> snaps RightHalf!
        assert_eq!(
            AeroSnapZone::detect_at_edge_multimon(Point::from((2554.0, 500.0)), mon_l, &all, 3.0),
            Some(AeroSnapZone::RightHalf)
        );
        // Fast drag into shared left edge of mon_r -> NO false snap; slow drag -> snaps LeftHalf!
        assert_eq!(
            AeroSnapZone::detect_at_edge_multimon(Point::from((4.0, 500.0)), mon_r, &all, 18.0),
            None
        );
        assert_eq!(
            AeroSnapZone::detect_at_edge_multimon(Point::from((4.0, 500.0)), mon_r, &all, 4.0),
            Some(AeroSnapZone::LeftHalf)
        );
        // Outer edges ALWAYS snap regardless of cursor speed!
        assert_eq!(
            AeroSnapZone::detect_at_edge_multimon(Point::from((4.0, 500.0)), mon_l, &all, 45.0),
            Some(AeroSnapZone::LeftHalf)
        );
        assert_eq!(
            AeroSnapZone::detect_at_edge_multimon(Point::from((1916.0, 500.0)), mon_r, &all, 45.0),
            Some(AeroSnapZone::RightHalf)
        );
        // Top edge maximize ALWAYS snaps regardless of cursor speed!
        assert_eq!(
            AeroSnapZone::detect_at_edge_multimon(Point::from((900.0, 2.0)), mon_r, &all, 50.0),
            Some(AeroSnapZone::Maximize)
        );
    }
}
