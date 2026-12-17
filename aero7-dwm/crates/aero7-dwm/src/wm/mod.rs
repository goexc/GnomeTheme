//! Window manager domain modules: focus, multi-output layout, Aero Snap, damage & session lock.

pub mod focus;
pub mod layout;
pub mod snap;

use std::{collections::HashMap, time::Instant};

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

/// Strict Win32 `win32k` Z-order stacking bands (lowest to highest).
#[derive(Debug, Clone, Copy, PartialEq, Eq, PartialOrd, Ord, Hash, Default)]
pub enum ZBand {
    #[default]
    Normal = 0,
    Topmost = 1,
    Fullscreen = 2,
    Popup = 3,
}

/// Win7 Superbar attention flash cycle period in milliseconds (~750ms orange pulse).
pub const FLASH_CYCLE_MS: u64 = 750;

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
    /// Finite Win7 taskbar attention flash state (`FlashWindowEx` parity: ~750ms pulse cycle).
    pub flash_remaining: u32,
    pub flash_continuous: bool,
    pub flash_started_at: Option<Instant>,
    /// Incremented on every Wayland surface commit so live Peek/Alt+Tab/Flip3D thumbnails refresh on commit.
    pub surface_commit_gen: u64,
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
    pub keep_below: bool,
    pub transient_parent_xid: Option<u32>,
}

impl AeroWindowMeta {
    /// Strict Win32 `win32k` Z-order band classification for this window.
    pub fn z_band(&self) -> ZBand {
        if self.is_override_redirect {
            ZBand::Popup
        } else if self.fullscreen {
            ZBand::Fullscreen
        } else if self.flags.always_on_top {
            ZBand::Topmost
        } else {
            ZBand::Normal
        }
    }

    /// True when `min_size` and `max_size` lock both axes to identical positive dimensions
    /// (`WM_GETMINMAXINFO` fixed-size dialogs such as Calculator / Run).
    pub fn is_fixed_size(&self) -> bool {
        match (self.min_size, self.max_size) {
            (Some(mn), Some(mx)) => mn.w > 0 && mn.h > 0 && mn.w == mx.w && mn.h == mx.h,
            _ => false,
        }
    }

    /// True when this window is eligible to maximize (not fixed-size and allowed by `caption_mask`).
    pub fn can_maximize(&self) -> bool {
        if self.is_fixed_size() {
            return false;
        }
        self.caption_mask.map(|m| m.maximize).unwrap_or(true)
    }

    /// Effective caption button mask unifying explicit `aero_dwm_v1` v2 overrides with
    /// `WM_GETMINMAXINFO` fixed-size constraints (`min_size == max_size` always disables Maximize).
    pub fn effective_caption_mask(&self) -> CaptionButtonMask {
        let mut mask = self.caption_mask.unwrap_or(CaptionButtonMask {
            minimize: true,
            maximize: true,
            close: true,
            help: false,
        });
        if self.is_fixed_size() {
            mask.maximize = false;
        }
        mask
    }

    /// Start, update, or stop Win7 taskbar attention flashing (`count` finite pulses and/or `continuous`).
    pub fn set_flash(&mut self, count: u32, continuous: bool, now: Instant) {
        if count == 0 && !continuous {
            self.clear_flash();
        } else {
            self.flash_remaining = count;
            self.flash_continuous = continuous;
            self.flash_started_at = Some(now);
            self.demands_attention = true;
        }
    }

    /// Clear any active attention flash cleanly (e.g., when window gains focus).
    pub fn clear_flash(&mut self) {
        self.flash_remaining = 0;
        self.flash_continuous = false;
        self.flash_started_at = None;
        self.demands_attention = false;
    }

    /// Advance finite `flash_remaining` decay at `now`. Returns `true` if attention state changed.
    pub fn step_flash(&mut self, now: Instant) -> bool {
        let Some(started) = self.flash_started_at else {
            return false;
        };
        let elapsed_ms = now.saturating_duration_since(started).as_millis() as u64;
        let completed = (elapsed_ms / FLASH_CYCLE_MS) as u32;
        if !self.flash_continuous {
            if self.flash_remaining == 0 || completed >= self.flash_remaining {
                self.clear_flash();
                return true;
            }
        }
        false
    }

    /// Returns `true` while this window is actively pulsing (not yet settled into steady lit amber).
    pub fn is_flash_pulsing(&self, now: Instant) -> bool {
        if !self.demands_attention {
            return false;
        }
        let Some(started) = self.flash_started_at else {
            return false;
        };
        let elapsed_ms = now.saturating_duration_since(started).as_millis() as u64;
        let completed = (elapsed_ms / FLASH_CYCLE_MS) as u32;
        if self.flash_continuous {
            // In continuous mode with count > 0, pulse `count` times then stay steadily lit amber.
            self.flash_remaining == 0 || completed < self.flash_remaining
        } else {
            self.flash_remaining > 0 && completed < self.flash_remaining
        }
    }

    /// Compute orange attention pulse intensity (`0.0..=1.0`) at `now` (~750ms smooth cycle;
    /// settles to steady amber `0.88` after finite pulses complete in continuous mode).
    pub fn flash_intensity(&self, now: Instant) -> f32 {
        if !self.demands_attention {
            return 0.0;
        }
        let Some(started) = self.flash_started_at else {
            return 0.88;
        };
        let elapsed_ms = now.saturating_duration_since(started).as_millis() as u64;
        let completed = (elapsed_ms / FLASH_CYCLE_MS) as u32;
        if self.flash_continuous && self.flash_remaining > 0 && completed >= self.flash_remaining {
            return 0.88;
        }
        if !self.flash_continuous && (self.flash_remaining == 0 || completed >= self.flash_remaining) {
            return 0.0;
        }
        let phase = ((elapsed_ms % FLASH_CYCLE_MS) as f32) / (FLASH_CYCLE_MS as f32);
        let wave = 0.5 - 0.5 * (phase * std::f32::consts::TAU).cos();
        (0.18 + 0.82 * wave).clamp(0.0, 1.0)
    }
}

/// Active interactive drag state for titlebar drags, client `move_request`, or Window System Menu Move.
#[derive(Debug, Clone)]
pub struct ActiveWindowDrag {
    pub window: Window,
    pub start_pointer: Point<f64, Logical>,
    /// Previous motion sample pointer position (used for Win7 multi-monitor inner-edge snap speed).
    pub last_pointer: Point<f64, Logical>,
    pub start_loc: Point<i32, Logical>,
    /// Pre-drag geometry & window state restored cleanly on `Escape` cancel.
    pub orig_rect: Rectangle<i32, Logical>,
    pub orig_maximized: bool,
    pub orig_snapped: Option<AeroSnapZone>,
    /// True when initiated from Window System Menu -> Move (enables arrow keys + Enter + Esc).
    pub keyboard_driven: bool,
    /// M-99-4 DWM2-20: True if drag started while maximized or Aero-snapped (unmaximizes on pull-away).
    pub grab_was_maximized_or_snapped: bool,
    /// M-99-4 DWM2-20: Horizontal grab ratio `[0.10..=0.90]` preserved across drag-down restore.
    pub cursor_ratio_x: f64,
    /// M-99-4 DWM2-22: Live mouse-drag Aero Shake reversal detector.
    pub shake: AeroShakeDetector,
}

impl ActiveWindowDrag {
    #[allow(clippy::too_many_arguments)]
    pub fn new(
        window: Window,
        start_pointer: Point<f64, Logical>,
        start_loc: Point<i32, Logical>,
        orig_rect: Rectangle<i32, Logical>,
        orig_maximized: bool,
        orig_snapped: Option<AeroSnapZone>,
        cursor_ratio_x: f64,
        keyboard_driven: bool,
    ) -> Self {
        Self {
            window,
            start_pointer,
            last_pointer: start_pointer,
            start_loc,
            orig_rect,
            orig_maximized,
            orig_snapped,
            keyboard_driven,
            grab_was_maximized_or_snapped: orig_maximized || orig_snapped.is_some(),
            cursor_ratio_x: cursor_ratio_x.clamp(0.10, 0.90),
            shake: AeroShakeDetector::new(start_pointer.x),
        }
    }
}

/// Active interactive 8-direction SSD border resize state (or Window System Menu Size).
#[derive(Debug, Clone)]
pub struct ActiveWindowResize {
    pub window: Window,
    pub edges: ResizeEdges,
    pub start_pointer: Point<f64, Logical>,
    pub start_rect: Rectangle<i32, Logical>,
    pub orig_rect: Rectangle<i32, Logical>,
    pub orig_maximized: bool,
    pub orig_snapped: Option<AeroSnapZone>,
    pub keyboard_driven: bool,
}

impl ActiveWindowResize {
    pub fn new(
        window: Window,
        edges: ResizeEdges,
        start_pointer: Point<f64, Logical>,
        start_rect: Rectangle<i32, Logical>,
        orig_maximized: bool,
        orig_snapped: Option<AeroSnapZone>,
        keyboard_driven: bool,
    ) -> Self {
        Self {
            window,
            edges,
            start_pointer,
            start_rect,
            orig_rect: start_rect,
            orig_maximized,
            orig_snapped,
            keyboard_driven,
        }
    }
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

    #[test]
    fn test_window_flash_count_finite_decay_and_continuous_amber() {
        let t0 = Instant::now();
        let mut meta = AeroWindowMeta::default();
        // Finite 3-pulse flash (~750ms cycle -> stops after 2250ms)
        meta.set_flash(3, false, t0);
        assert!(meta.demands_attention);
        assert!(meta.is_flash_pulsing(t0 + std::time::Duration::from_millis(375)));
        let peak = meta.flash_intensity(t0 + std::time::Duration::from_millis(375));
        assert!(peak > 0.95, "mid-cycle flash peak should be bright: {peak}");
        assert!(!meta.step_flash(t0 + std::time::Duration::from_millis(1500)));
        assert!(meta.demands_attention);
        // After 3 full 750ms cycles, finite flash automatically stops!
        assert!(meta.step_flash(t0 + std::time::Duration::from_millis(2300)));
        assert!(!meta.demands_attention);
        assert_eq!(meta.flash_remaining, 0);

        // Continuous mode: pulses 2 times, then stays steadily lit amber until cleared/focused!
        meta.set_flash(2, true, t0);
        assert!(meta.is_flash_pulsing(t0 + std::time::Duration::from_millis(500)));
        assert!(!meta.step_flash(t0 + std::time::Duration::from_millis(2500)));
        assert!(meta.demands_attention);
        assert!(!meta.is_flash_pulsing(t0 + std::time::Duration::from_millis(2500)));
        assert!((meta.flash_intensity(t0 + std::time::Duration::from_millis(2500)) - 0.88).abs() < 1e-4);
        meta.clear_flash();
        assert!(!meta.demands_attention);
        assert_eq!(meta.flash_intensity(t0 + std::time::Duration::from_millis(2600)), 0.0);
    }

    #[test]
    fn test_z_band_classification_hierarchy() {
        let mut meta = AeroWindowMeta::default();
        assert_eq!(meta.z_band(), ZBand::Normal);
        meta.flags.always_on_top = true;
        assert_eq!(meta.z_band(), ZBand::Topmost);
        meta.fullscreen = true;
        assert_eq!(meta.z_band(), ZBand::Fullscreen);
        meta.is_override_redirect = true;
        assert_eq!(meta.z_band(), ZBand::Popup);
        assert!(ZBand::Normal < ZBand::Topmost);
        assert!(ZBand::Topmost < ZBand::Fullscreen);
        assert!(ZBand::Fullscreen < ZBand::Popup);
    }

    #[test]
    fn test_fixed_size_window_blocks_maximize_and_updates_effective_caption_mask() {
        let mut meta = AeroWindowMeta::default();
        assert!(!meta.is_fixed_size());
        assert!(meta.can_maximize());
        assert!(meta.effective_caption_mask().maximize);

        // Calculator-like fixed dialog: min_size == max_size
        meta.min_size = Some(Size::from((340, 460)));
        meta.max_size = Some(Size::from((340, 460)));
        assert!(meta.is_fixed_size());
        assert!(!meta.can_maximize());
        assert!(!meta.effective_caption_mask().maximize);
        assert!(meta.effective_caption_mask().minimize);
        assert!(meta.effective_caption_mask().close);

        // Single-axis max_size with w=0 is NOT fixed-size
        meta.max_size = Some(Size::from((0, 460)));
        assert!(!meta.is_fixed_size());
        assert!(meta.can_maximize());

        // Explicit caption_mask disabling maximize still blocks maximize
        meta.max_size = None;
        meta.caption_mask = Some(CaptionButtonMask {
            minimize: true,
            maximize: false,
            close: true,
            help: false,
        });
        assert!(!meta.can_maximize());
    }
}
