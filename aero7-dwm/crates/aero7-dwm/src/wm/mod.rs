//! Window manager domain modules: focus, multi-output layout, Aero Snap, damage & session lock.

pub mod focus;
pub mod layout;
pub mod snap;

use std::collections::HashMap;

use aero7_dwm_protocol::{AeroWindowFlags, ExtendedFrameMargins};
use smithay::{
    desktop::Window,
    reexports::wayland_server::backend::{ClientData, ClientId, DisconnectReason, ObjectId},
    utils::{Logical, Point, Rectangle},
    wayland::{
        compositor::CompositorClientState,
        session_lock::LockSurface,
    },
};

use crate::{
    config::ResizeEdges,
    render::anim::{AeroSnapZone, CaptionHoverGlow, WindowAnim},
};

/// Per-client Wayland state attached to each connected Wayland client.
#[derive(Default)]
pub struct AeroClientState {
    pub compositor_state: CompositorClientState,
}

impl ClientData for AeroClientState {
    fn initialized(&self, _client_id: ClientId) {}
    fn disconnected(&self, _client_id: ClientId, _reason: DisconnectReason) {}
}

/// Stable identifier unifying native Wayland toplevels and XWayland X11 windows.
#[derive(Debug, Clone, PartialEq, Eq, Hash)]
pub enum AeroWindowKey {
    Wayland(ObjectId),
    X11(u32),
}

/// Per-window metadata managed by Aero7 DWM (SSD status, `aero_dwm_v1` extended glass, animations, glow).
#[derive(Debug, Clone, Default)]
pub struct AeroWindowMeta {
    pub uses_ssd: bool,
    pub extended_margins: ExtendedFrameMargins,
    pub blur_behind: bool,
    pub flags: AeroWindowFlags,
    pub maximized: bool,
    pub snapped: Option<AeroSnapZone>,
    pub minimized: bool,
    pub saved_rect: Option<Rectangle<i32, Logical>>,
    pub hover_glow: CaptionHoverGlow,
    pub anim: Option<WindowAnim>,
}

/// Active interactive drag state for titlebar drags or client `move_request`.
#[derive(Debug, Clone)]
pub struct ActiveWindowDrag {
    pub window: Window,
    pub start_pointer: Point<f64, Logical>,
    pub start_loc: Point<i32, Logical>,
}

/// Active interactive 8-direction SSD border resize state.
#[derive(Debug, Clone)]
pub struct ActiveWindowResize {
    pub window: Window,
    pub edges: ResizeEdges,
    pub start_pointer: Point<f64, Logical>,
    pub start_rect: Rectangle<i32, Logical>,
}

/// Event-driven scene damage & idle-skip controller (ADR-0004 L16: idle GPU < 2%).
///
/// Tracks whether any visual input (surface commit, pointer/key event, animation step,
/// shell state change, clock minute rollover, or VT resume) requires a new GPU frame.
#[derive(Debug, Clone)]
pub struct DamageController {
    dirty: bool,
    warmup_frames: u32,
    last_clock_minute: u64,
    pub rendered_frames: u64,
    pub skipped_idle_frames: u64,
}

impl Default for DamageController {
    fn default() -> Self {
        Self {
            dirty: true,
            warmup_frames: 4,
            last_clock_minute: 0,
            rendered_frames: 0,
            skipped_idle_frames: 0,
        }
    }
}

impl DamageController {
    pub fn mark_dirty(&mut self) {
        self.dirty = true;
    }

    pub fn force_warmup(&mut self, frames: u32) {
        self.warmup_frames = self.warmup_frames.max(frames);
        self.dirty = true;
    }

    /// Returns true if a GPU render + pageflip is needed on this tick.
    pub fn should_render(&self, has_active_animations: bool, now_minute: u64) -> bool {
        self.dirty
            || self.warmup_frames > 0
            || has_active_animations
            || now_minute != self.last_clock_minute
    }

    pub fn mark_rendered(&mut self, now_minute: u64) {
        self.dirty = false;
        self.warmup_frames = self.warmup_frames.saturating_sub(1);
        self.last_clock_minute = now_minute;
        self.rendered_frames += 1;
    }

    pub fn mark_idle_skipped(&mut self) {
        self.skipped_idle_frames += 1;
    }
}

/// Runtime state for `ext-session-lock-v1` (Track A1).
#[derive(Default)]
pub struct SessionLockRuntime {
    pub locked: bool,
    pub surfaces: HashMap<String, LockSurface>,
}

impl SessionLockRuntime {
    pub fn is_locked(&self) -> bool {
        self.locked
    }

    pub fn lock(&mut self) {
        self.locked = true;
    }

    pub fn unlock(&mut self) {
        self.locked = false;
        self.surfaces.clear();
    }

    pub fn insert_surface(&mut self, output_name: String, surface: LockSurface) {
        self.surfaces.insert(output_name, surface);
    }

    pub fn surface_for_output(&self, output_name: &str) -> Option<&LockSurface> {
        self.surfaces.get(output_name)
    }

    pub fn first_surface(&self) -> Option<&LockSurface> {
        self.surfaces.values().next()
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn test_damage_controller_idle_skip_and_wakeup() {
        let mut dc = DamageController::default();
        assert!(dc.should_render(false, 100));
        // Exhaust warmup frames
        for _ in 0..4 {
            assert!(dc.should_render(false, 100));
            dc.mark_rendered(100);
        }
        // Scene is completely idle on same clock minute -> skip GPU work!
        assert!(!dc.should_render(false, 100));
        dc.mark_idle_skipped();
        assert_eq!(dc.skipped_idle_frames, 1);

        // Active animation wakes renderer
        assert!(dc.should_render(true, 100));
        // Clock minute rollover wakes renderer
        assert!(dc.should_render(false, 101));
        // Explicit surface commit / input wakes renderer
        dc.mark_dirty();
        assert!(dc.should_render(false, 100));
        dc.mark_rendered(100);
        assert!(!dc.should_render(false, 100));
    }

    #[test]
    fn test_session_lock_runtime_state_machine() {
        let mut lock = SessionLockRuntime::default();
        assert!(!lock.is_locked());
        lock.lock();
        assert!(lock.is_locked());
        assert!(lock.first_surface().is_none());
        lock.unlock();
        assert!(!lock.is_locked());
    }

    #[test]
    fn test_damage_controller_force_warmup_overrides_idle() {
        let mut dc = DamageController::default();
        for _ in 0..4 {
            dc.mark_rendered(50);
        }
        assert!(!dc.should_render(false, 50));
        dc.force_warmup(3);
        for _ in 0..3 {
            assert!(dc.should_render(false, 50));
            dc.mark_rendered(50);
        }
        assert!(!dc.should_render(false, 50));
        assert_eq!(dc.rendered_frames, 7);
    }
}
