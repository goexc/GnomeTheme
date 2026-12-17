//! Window manager domain modules: focus, multi-output layout, Aero Snap, damage & session lock.

pub mod focus;
pub mod layout;
pub mod snap;

use std::collections::HashMap;

use aero7_dwm_protocol::{AeroWindowFlags, CaptionButtonMask, ExtendedFrameMargins, ThumbnailClip};
use smithay::{
    desktop::Window,
    reexports::wayland_server::backend::{ClientData, ClientId, DisconnectReason, ObjectId},
    utils::{Logical, Point, Rectangle, Size},
    wayland::{
        compositor::CompositorClientState,
        session_lock::LockSurface,
    },
};

use crate::{
    config::ResizeEdges,
    render::anim::{AeroShakeDetector, AeroSnapZone, CaptionHoverGlow, WindowAnim},
    shell::taskbar_state::TaskbarProgress,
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
    /// Primary & full `wl_region` rectangles from `aero_dwm_surface_v1::set_blur_behind`.
    pub blur_behind_rects: Vec<Rectangle<i32, Logical>>,
    pub blur_behind_rect: Option<Rectangle<i32, Logical>>,
    pub flags: AeroWindowFlags,
    pub maximized: bool,
    pub fullscreen: bool,
    pub pre_fullscreen_rect: Option<Rectangle<i32, Logical>>,
    pub pre_fullscreen_ssd: Option<bool>,
    pub snapped: Option<AeroSnapZone>,
    pub minimized: bool,
    /// Win32 `WINDOWPLACEMENT::rcNormalPosition` equivalent — preserved independently across
    /// maximize, Aero Snap, vertical stretch, and minimize transitions.
    pub normal_rect: Option<Rectangle<i32, Logical>>,
    pub saved_rect: Option<Rectangle<i32, Logical>>,
    /// M-99-4 DWM2-21: Saved rect before vertical edge double-click Aero Stretch.
    pub pre_vertical_stretch: Option<Rectangle<i32, Logical>>,
    /// Request an immediate pre-minimize / pre-transition thumbnail snapshot capture on next render.
    pub needs_snapshot_refresh: bool,
    pub hover_glow: CaptionHoverGlow,
    pub anim: Option<WindowAnim>,
    pub taskbar_progress: TaskbarProgress,
    pub demands_attention: bool,
    /// M-99-5 DWM2-10 / DWM2-14: Optional explicit `aero_dwm_v1` v2 caption button mask, custom icon, overlay badge & thumbnail clip.
    pub caption_mask: Option<CaptionButtonMask>,
    pub custom_icon_name: Option<String>,
    pub overlay_icon_name: Option<String>,
    pub overlay_badge_count: u32,
    pub thumbnail_clip: Option<ThumbnailClip>,
    // M-DWM-5 (v1.1) X11/Wayland size constraints & override-redirect/transient tracking
    pub min_size: Option<Size<i32, Logical>>,
    pub max_size: Option<Size<i32, Logical>>,
    pub is_override_redirect: bool,
    pub transient_parent_xid: Option<u32>,
}

/// Active interactive drag state for titlebar drags or client `move_request`.
#[derive(Debug, Clone)]
pub struct ActiveWindowDrag {
    pub window: Window,
    pub start_pointer: Point<f64, Logical>,
    pub start_loc: Point<i32, Logical>,
    /// M-99-4 DWM2-20: True if drag started while maximized or Aero-snapped (unmaximizes on pull-away).
    pub grab_was_maximized_or_snapped: bool,
    /// M-99-4 DWM2-20: Horizontal grab ratio `[0.10..=0.90]` preserved across drag-down restore.
    pub cursor_ratio_x: f64,
    /// M-99-4 DWM2-22: Live mouse-drag Aero Shake reversal detector.
    pub shake: AeroShakeDetector,
}

impl ActiveWindowDrag {
    pub fn new(
        window: Window,
        start_pointer: Point<f64, Logical>,
        start_loc: Point<i32, Logical>,
        grab_was_maximized_or_snapped: bool,
        cursor_ratio_x: f64,
    ) -> Self {
        Self {
            window,
            start_pointer,
            start_loc,
            grab_was_maximized_or_snapped,
            cursor_ratio_x: cursor_ratio_x.clamp(0.10, 0.90),
            shake: AeroShakeDetector::new(start_pointer.x),
        }
    }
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
/// Separates cursor-only motion (`dirty`) from scene/blur-invalidating changes (`scene_dirty`)
/// so moving the hardware/software pointer at 75Hz NEVER triggers redundant full-screen blur FBO passes.
#[derive(Debug, Clone)]
pub struct DamageController {
    dirty: bool,
    scene_dirty: bool,
    warmup_frames: u32,
    last_clock_minute: u64,
    pub rendered_frames: u64,
    pub skipped_idle_frames: u64,
}

impl Default for DamageController {
    fn default() -> Self {
        Self {
            dirty: true,
            scene_dirty: true,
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
        self.scene_dirty = true;
    }

    /// Marks the frame dirty for cursor plane/position update ONLY without invalidating cached blur FBOs.
    pub fn mark_cursor_dirty(&mut self) {
        self.dirty = true;
    }

    pub fn force_warmup(&mut self, frames: u32) {
        self.warmup_frames = self.warmup_frames.max(frames);
        self.dirty = true;
        self.scene_dirty = true;
    }

    /// Returns true if the scene behind frosted glass has changed and blur FBOs must be regenerated.
    pub fn is_blur_dirty(&self, has_active_animations: bool) -> bool {
        self.scene_dirty || self.warmup_frames > 0 || has_active_animations
    }

    /// Returns true if a GPU render + pageflip is needed on this tick.
    pub fn should_render(&self, has_active_animations: bool, now_minute: u64) -> bool {
        self.dirty
            || self.scene_dirty
            || self.warmup_frames > 0
            || has_active_animations
            || now_minute != self.last_clock_minute
    }

    pub fn mark_rendered(&mut self, now_minute: u64) {
        self.dirty = false;
        self.scene_dirty = false;
        self.warmup_frames = self.warmup_frames.saturating_sub(1);
        self.last_clock_minute = now_minute;
        self.rendered_frames += 1;
    }

    pub fn mark_idle_skipped(&mut self) {
        self.skipped_idle_frames += 1;
    }
}

/// Runtime state for `ext-session-lock-v1` (Track A1 & B4).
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
        for _ in 0..4 {
            assert!(dc.should_render(false, 100));
            dc.mark_rendered(100);
        }
        assert!(!dc.should_render(false, 100));
        dc.mark_idle_skipped();
        assert_eq!(dc.skipped_idle_frames, 1);

        assert!(dc.should_render(true, 100));
        assert!(dc.should_render(false, 101));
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
