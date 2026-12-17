//! True 2-Pass Separable Gaussian Frosted Glass Pipeline + Aspect-Preserving LRU Snapshot Cache.
//!
//! Renders the desktop scene (wallpaper + desktop icons + non-occluded windows) bottom-to-top into a
//! reusable half-resolution (`W/2`) offscreen `GlesTexture`, running a **2-pass hardware-bilinear
//! 13-tap Separable Gaussian blur** (`scene_tex (W/2) -> blur_h (W/2) -> dst (W/2)`) BEFORE each
//! non-occluded glass window, plus one final full-scene Gaussian blur pass for the Superbar & Start Menu.
//!
//! Phase 1 Performance & Correctness Invariants:
//!   - Cursor-only frames reuse cached `PreparedGlassBlurs` (`blur_dirty == false`) -> 0.00ms blur on mouse move.
//!   - Desktop icons are composited onto `scene_tex` right after wallpaper so all glass genuinely blurs icons.
//!   - Front-to-back opaque occlusion culling skips blur FBO passes for 100%-covered lower windows.
//!   - Safe slot assignment (`assign_blur_slots`) eliminates `>8` window slot aliasing overwrite corruption.
//!   - Bounded `320x200` aspect-preserving LRU thumbnail cache (`<= 32` entries ≈ 8 MiB VRAM, on-demand capture).

use std::collections::{HashMap, HashSet};

use anyhow::{Context, Result};
use smithay::{
    backend::{
        allocator::Fourcc,
        renderer::{
            Bind, Frame, Offscreen, Renderer,
            element::{
                AsRenderElements, Element, Kind, RenderElement,
                memory::{MemoryRenderBuffer, MemoryRenderBufferRenderElement},
                surface::WaylandSurfaceRenderElement,
            },
            gles::{GlesRenderer, GlesTexture, Uniform, element::PixelShaderElement},
        },
    },
    desktop::Window,
    output::Output,
    utils::{Buffer as BufferCoord, Logical, Physical, Point, Rectangle, Scale, Size, Transform},
};

use crate::{
    config::{AERO_BEZEL_PX, AERO_CORNER_RADIUS_PX, AERO_TITLEBAR_H_PX, SsdFrameGeometry},
    render::{AeroShaders, anim::WindowAnim},
    state::Aero7DwmState,
    wm::AeroWindowKey,
};

/// Authentic Win7 asymmetric diffused outer drop-shadow padding (Active 24px / Backdrop 12px / Maximized 0px).
pub const AERO_SHADOW_PAD_ACTIVE_PX: i32 = 24;
pub const AERO_SHADOW_PAD_BACKDROP_PX: i32 = 12;
#[allow(dead_code)]
pub const AERO_SHADOW_PAD_PX: i32 = AERO_SHADOW_PAD_ACTIVE_PX;

/// Offscreen composite snapshot budget (`320x200` RGBA8 * 32 max ≈ 8 MiB VRAM on GTX 750 Ti).
pub const THUMB_W: i32 = 320;
pub const THUMB_H: i32 = 200;
pub const MAX_THUMBNAILS: usize = 32;
/// Hard cap on simultaneously allocated per-window half-res blur FBOs (bounds VRAM strictly on GTX 750 Ti).
pub const MAX_PER_WINDOW_BLUR_SLOTS: usize = 8;

/// Per-window blur slot assignment action that guarantees NO FBO slot is ever overwritten in-place.
#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub enum BlurSlotAction {
    /// Render live Gaussian blur into dedicated slot `idx` (written at most once per frame).
    RenderInto(usize),
    /// Reuse already-rendered slot `idx` read-only without re-rendering into it (overflow fallback).
    ReuseReadOnly(usize),
}

/// Assign blur FBO slots across `non_occluded_glass_count` windows (bottom-to-top) without EVER
/// overwriting a slot already handed to an earlier window in the same frame!
///
/// - When `n <= max_slots`: every window gets its own dedicated `RenderInto(i)`.
/// - When `n > max_slots`: window `0` renders into slot `0`, bottom overflow windows `1..overflow`
///   share slot `0` read-only, and the topmost `max_slots - 1` windows each get dedicated `RenderInto(1..max_slots)`.
pub fn assign_blur_slots(non_occluded_glass_count: usize, max_slots: usize) -> Vec<BlurSlotAction> {
    if non_occluded_glass_count == 0 || max_slots == 0 {
        return Vec::new();
    }
    if non_occluded_glass_count <= max_slots {
        return (0..non_occluded_glass_count)
            .map(BlurSlotAction::RenderInto)
            .collect();
    }
    if max_slots == 1 {
        let mut plan = Vec::with_capacity(non_occluded_glass_count);
        plan.push(BlurSlotAction::RenderInto(0));
        for _ in 1..non_occluded_glass_count {
            plan.push(BlurSlotAction::ReuseReadOnly(0));
        }
        return plan;
    }

    let dedicated_top = max_slots - 1;
    let overflow_count = non_occluded_glass_count - dedicated_top;
    let mut plan = Vec::with_capacity(non_occluded_glass_count);
    plan.push(BlurSlotAction::RenderInto(0));
    for _ in 1..overflow_count {
        plan.push(BlurSlotAction::ReuseReadOnly(0));
    }
    for slot in 1..max_slots {
        plan.push(BlurSlotAction::RenderInto(slot));
    }
    plan
}

/// Compute aspect-preserving uniform scale and occupied `(w, h)` inside `(dst_w, dst_h)`.
pub fn compute_aspect_fit(src_w: f64, src_h: f64, dst_w: i32, dst_h: i32) -> (f64, i32, i32) {
    let sw = src_w.max(1.0);
    let sh = src_h.max(1.0);
    let dw = dst_w.max(1) as f64;
    let dh = dst_h.max(1) as f64;
    let scale = (dw / sw).min(dh / sh);
    let fit_w = (sw * scale).round().clamp(1.0, dw) as i32;
    let fit_h = (sh * scale).round().clamp(1.0, dh) as i32;
    (scale, fit_w, fit_h)
}

/// Front-to-back opaque occlusion culling: given windows ordered bottom-to-top as
/// `(key, outer_frame_rect, optional_opaque_occluder_rect)`, returns the set of lower windows
/// 100% covered by an opaque window above them (eligible to skip blur FBO passes).
pub fn compute_occluded_windows(
    bottom_to_top: &[(AeroWindowKey, Rectangle<i32, Logical>, Option<Rectangle<i32, Logical>>)],
) -> HashSet<AeroWindowKey> {
    let mut occluded = HashSet::new();
    let mut occluders: Vec<Rectangle<i32, Logical>> = Vec::new();
    for (key, outer, opaque_opt) in bottom_to_top.iter().rev() {
        let is_covered = occluders.iter().any(|occ| rect_contains_rect(*occ, *outer));
        if is_covered {
            occluded.insert(key.clone());
        }
        if let Some(occ) = opaque_opt {
            if occ.size.w > 0 && occ.size.h > 0 {
                occluders.push(*occ);
            }
        }
    }
    occluded
}

#[inline]
fn rect_contains_rect(outer: Rectangle<i32, Logical>, inner: Rectangle<i32, Logical>) -> bool {
    if inner.size.w <= 0 || inner.size.h <= 0 {
        return false;
    }
    inner.loc.x >= outer.loc.x
        && inner.loc.y >= outer.loc.y
        && inner.loc.x + inner.size.w <= outer.loc.x + outer.size.w
        && inner.loc.y + inner.size.h <= outer.loc.y + outer.size.h
}

/// Reusable 2-pass Separable Gaussian FBO pool + bounded aspect-preserving LRU snapshot cache.
pub struct AeroBlurPipeline {
    out_size: Size<i32, Physical>,
    half_size: Size<i32, BufferCoord>,
    scene_tex: Option<GlesTexture>,
    blur_h: Option<GlesTexture>,
    taskbar_blur: Option<GlesTexture>,
    window_blurs: Vec<GlesTexture>,
    /// Cached `PreparedGlassBlurs` reused across cursor-only frames (`blur_dirty == false`).
    cached_prepared: Option<PreparedGlassBlurs>,
    cached_output_name: Option<String>,
    cached_win_keys: Vec<AeroWindowKey>,
    /// Live & minimized window snapshots (`AeroWindowKey` -> composite texture).
    pub thumbnails: HashMap<AeroWindowKey, GlesTexture>,
    /// Exact occupied aspect-preserved sub-rect inside each `THUMB_W x THUMB_H` texture.
    pub thumb_src_rects: HashMap<AeroWindowKey, Rectangle<f64, Logical>>,
    thumb_lru: HashMap<AeroWindowKey, u64>,
    thumb_clock: u64,
    last_live_thumb_frame: u64,
    /// Retained snapshots of recently closed windows while their 195ms 3D close ghost plays out.
    pub closing_snapshots: HashMap<u64, GlesTexture>,
    pub closing_src_rects: HashMap<u64, Rectangle<f64, Logical>>,
}

/// Output of `AeroBlurPipeline::prepare_frame`: per-window + full-scene blurred backdrop textures.
#[derive(Clone)]
pub struct PreparedGlassBlurs {
    pub blur_tex_size: Size<i32, BufferCoord>,
    pub taskbar_blur: GlesTexture,
    /// Map from `AeroWindowKey` to the exact blurred backdrop texture captured immediately behind it.
    pub window_blurs: Vec<(AeroWindowKey, GlesTexture)>,
}

impl AeroBlurPipeline {
    pub fn new() -> Self {
        Self {
            out_size: Size::from((0, 0)),
            half_size: Size::from((0, 0)),
            scene_tex: None,
            blur_h: None,
            taskbar_blur: None,
            window_blurs: Vec::new(),
            cached_prepared: None,
            cached_output_name: None,
            cached_win_keys: Vec::new(),
            thumbnails: HashMap::new(),
            thumb_src_rects: HashMap::new(),
            thumb_lru: HashMap::new(),
            thumb_clock: 0,
            last_live_thumb_frame: 0,
            closing_snapshots: HashMap::new(),
            closing_src_rects: HashMap::new(),
        }
    }

    /// Return a window's cached thumbnail texture and its exact aspect-preserved source rectangle.
    pub fn thumbnail_for(&self, key: &AeroWindowKey) -> Option<(&GlesTexture, Rectangle<f64, Logical>)> {
        let tex = self.thumbnails.get(key)?;
        let src = self
            .thumb_src_rects
            .get(key)
            .copied()
            .unwrap_or_else(|| Rectangle::from_size(Size::from((THUMB_W as f64, THUMB_H as f64))));
        Some((tex, src))
    }

    /// Return a closing ghost's snapshot texture and its exact aspect-preserved source rectangle.
    pub fn closing_snapshot_for(&self, ghost_id: u64) -> Option<(&GlesTexture, Rectangle<f64, Logical>)> {
        let tex = self.closing_snapshots.get(&ghost_id)?;
        let src = self
            .closing_src_rects
            .get(&ghost_id)
            .copied()
            .unwrap_or_else(|| Rectangle::from_size(Size::from((THUMB_W as f64, THUMB_H as f64))));
        Some((tex, src))
    }

    fn ensure_targets(
        &mut self,
        renderer: &mut GlesRenderer,
        out_size: Size<i32, Physical>,
        needed_windows: usize,
    ) -> Result<()> {
        if self.out_size != out_size || self.scene_tex.is_none() {
            let half = Size::from(((out_size.w / 2).max(64), (out_size.h / 2).max(64)));

            self.scene_tex = Some(
                renderer
                    .create_buffer(Fourcc::Abgr8888, half)
                    .context("create_buffer scene_tex failed")?,
            );
            self.blur_h = Some(
                renderer
                    .create_buffer(Fourcc::Abgr8888, half)
                    .context("create_buffer blur_h failed")?,
            );
            self.taskbar_blur = Some(
                renderer
                    .create_buffer(Fourcc::Abgr8888, half)
                    .context("create_buffer taskbar_blur failed")?,
            );
            self.window_blurs.clear();
            self.cached_prepared = None;

            self.out_size = out_size;
            self.half_size = half;
        }

        let target_slots = needed_windows.min(MAX_PER_WINDOW_BLUR_SLOTS);
        while self.window_blurs.len() < target_slots {
            let tex = renderer
                .create_buffer(Fourcc::Abgr8888, self.half_size)
                .context("create_buffer per-window blur texture failed")?;
            self.window_blurs.push(tex);
        }
        // Reclaim excess FBO slots once window count drops (keeps VRAM tightly bounded on GTX 750 Ti)
        let keep_slots = target_slots.max(4);
        if self.window_blurs.len() > keep_slots {
            self.window_blurs.truncate(keep_slots);
        }
        Ok(())
    }

    /// Promote a window's cached snapshot into `closing_snapshots[ghost_id]` before it gets pruned.
    pub fn transfer_closing_snapshots(&mut self, state: &Aero7DwmState) {
        let mut active_ids: Vec<u64> = Vec::with_capacity(state.closing_ghosts.len());
        for ghost in &state.closing_ghosts {
            active_ids.push(ghost.id);
            if !self.closing_snapshots.contains_key(&ghost.id) {
                if let Some(tex) = self.thumbnails.remove(&ghost.key) {
                    self.closing_snapshots.insert(ghost.id, tex);
                    if let Some(sr) = self.thumb_src_rects.remove(&ghost.key) {
                        self.closing_src_rects.insert(ghost.id, sr);
                    }
                    self.thumb_lru.remove(&ghost.key);
                }
            }
        }
        self.closing_snapshots.retain(|id, _| active_ids.contains(id));
        self.closing_src_rects.retain(|id, _| active_ids.contains(id));
    }

    fn evict_lru_thumbnail(&mut self, state: &Aero7DwmState) {
        // Prefer evicting the oldest non-minimized entry first so minimized Peek thumbnails survive longest.
        let victim = self
            .thumb_lru
            .iter()
            .filter(|(k, _)| {
                state
                    .window_meta
                    .get(*k)
                    .map(|m| !m.minimized)
                    .unwrap_or(true)
            })
            .min_by_key(|(_, tick)| **tick)
            .or_else(|| self.thumb_lru.iter().min_by_key(|(_, tick)| **tick))
            .map(|(k, _)| k.clone());
        if let Some(k) = victim {
            self.thumbnails.remove(&k);
            self.thumb_src_rects.remove(&k);
            self.thumb_lru.remove(&k);
        }
    }

    /// On-demand aspect-preserving `320x200` thumbnail capture (NO idle `frame % 20` churn!).
    /// Captures ONLY when a window lacks a snapshot, requested pre-minimize refresh, is animating,
    /// or when Peek / Flip3D / Alt+Tab is actively displaying live thumbnails.
    pub fn capture_needed_thumbnails(
        &mut self,
        state: &mut Aero7DwmState,
        renderer: &mut GlesRenderer,
        shaders: &AeroShaders,
    ) {
        self.transfer_closing_snapshots(state);

        let live_keys: HashSet<AeroWindowKey> = state
            .space
            .elements()
            .filter_map(Aero7DwmState::window_key)
            .collect();
        self.thumbnails.retain(|k, _| live_keys.contains(k));
        self.thumb_src_rects.retain(|k, _| live_keys.contains(k));
        self.thumb_lru.retain(|k, _| live_keys.contains(k));

        let live_preview_active = state.flip3d.is_visible()
            || state.shell.alttab.active
            || state.shell.superbar.hovered_group_id.is_some();
        let refresh_live_now = live_preview_active
            && (self.last_live_thumb_frame == 0
                || state.frame_count.saturating_sub(self.last_live_thumb_frame) >= 6);

        let windows: Vec<Window> = state.space.elements().cloned().collect();
        let focused_key = state.focused_window_key();
        let (glass_chroma, glass_balances) = state.shell.settings.win7_glass_uniforms();
        let thumb_buf_size = Size::from((THUMB_W, THUMB_H));
        let thumb_phys = Size::from((THUMB_W, THUMB_H));
        let full_damage = [Rectangle::from_size(thumb_phys)];
        let mut any_live_refreshed = false;

        for win in &windows {
            let Some(key) = Aero7DwmState::window_key(win) else {
                continue;
            };
            let (is_min, needs_refresh, is_min_glide, is_anim) = state
                .window_meta
                .get(&key)
                .map(|m| {
                    (
                        m.minimized,
                        m.needs_snapshot_refresh,
                        matches!(m.anim, Some(WindowAnim::MinimizeGlide { .. })),
                        m.anim.is_some(),
                    )
                })
                .unwrap_or((false, false, false, false));

            let has_existing = self.thumbnails.contains_key(&key);
            if is_min && !needs_refresh && !(is_min_glide && !has_existing) {
                // Keep pre-minimize snapshot intact for minimized Aero Peek / Unminimize!
                continue;
            }
            let should_capture = needs_refresh
                || !has_existing
                || (refresh_live_now && !is_min)
                || (is_anim && !has_existing);
            if !should_capture {
                continue;
            }

            if !has_existing {
                while self.thumbnails.len() >= MAX_THUMBNAILS {
                    self.evict_lru_thumbnail(state);
                }
                if let Ok(tex) = renderer.create_buffer(Fourcc::Abgr8888, thumb_buf_size) {
                    self.thumbnails.insert(key.clone(), tex);
                } else {
                    continue;
                }
            }

            let bbox = win.geometry();
            let cw = bbox.size.w.max(160);
            let ch = bbox.size.h.max(100);
            let uses_ssd = state.window_uses_ssd(win);
            let is_max = state.is_window_maximized(win);
            let is_focused = focused_key.as_ref() == Some(&key);

            let bezel = if uses_ssd && !is_max { AERO_BEZEL_PX } else { 0 };
            let title_h = if uses_ssd { AERO_TITLEBAR_H_PX } else { 0 };
            let total_w = (cw + bezel * 2).max(160) as f64;
            let total_h = (ch + title_h + bezel).max(100) as f64;
            let (fit_scale, fit_w, fit_h) = compute_aspect_fit(total_w, total_h, THUMB_W, THUMB_H);
            let thumb_scale = Scale::from((fit_scale, fit_scale));
            let origin = Point::from((
                ((bezel - bbox.loc.x) as f64 * fit_scale).round() as i32,
                ((title_h - bbox.loc.y) as f64 * fit_scale).round() as i32,
            ));

            let elems: Vec<WaylandSurfaceRenderElement<GlesRenderer>> =
                win.render_elements(renderer, origin, thumb_scale, 1.0);
            let ext = state.window_extended_margins(win, Size::from((cw, ch)));
            let btn_state = state.window_btn_state_uniform(win);

            if let Some(tex) = self.thumbnails.get_mut(&key) {
                if let Ok(mut fb) = renderer.bind(tex) {
                    if let Ok(mut frame) = renderer.render(&mut fb, thumb_phys, Transform::Normal) {
                        let _ = frame.clear([0.0, 0.0, 0.0, 0.0].into(), &full_damage);
                        if uses_ssd {
                            let frame_el = PixelShaderElement::new(
                                shaders.aero_frame_fallback.clone(),
                                Rectangle::from_size(Size::from((
                                    total_w.round() as i32,
                                    total_h.round() as i32,
                                ))),
                                None,
                                1.0,
                                vec![
                                    Uniform::new("u_origin", [0.0f32, 0.0f32]),
                                    Uniform::new("u_shadow_pad", 0.0f32),
                                    Uniform::new("u_focused", if is_focused { 1.0f32 } else { 0.0f32 }),
                                    Uniform::new("u_maximized", if is_max { 1.0f32 } else { 0.0f32 }),
                                    Uniform::new("u_hover_glow", [0.0f32, 0.0, 0.0]),
                                    Uniform::new("u_btn_state", btn_state),
                                    Uniform::new("u_radius", if is_max { 0.0f32 } else { AERO_CORNER_RADIUS_PX }),
                                    Uniform::new("u_title_h", title_h as f32),
                                    Uniform::new("u_bezel", bezel as f32),
                                    Uniform::new("u_ext_margins", ext),
                                    Uniform::new("u_has_ssd", 1.0f32),
                                    Uniform::new("u_tint_rgb", glass_chroma),
                                    Uniform::new("u_glass_balances", glass_balances),
                                    Uniform::new("u_draw_proc_caption", 1.0f32),
                                ],
                                Kind::Unspecified,
                            );
                            let fsrc = frame_el.src();
                            let fdst = frame_el.geometry(thumb_scale);
                            let _ = frame_el.draw(&mut frame, fsrc, fdst, &full_damage, &[]);
                        }
                        for el in elems.iter().rev() {
                            let src = el.src();
                            let dst = el.geometry(thumb_scale);
                            let _ = el.draw(&mut frame, src, dst, &full_damage, &[]);
                        }
                        let _ = frame.finish();
                    }
                }
            }

            self.thumb_clock = self.thumb_clock.wrapping_add(1);
            self.thumb_lru.insert(key.clone(), self.thumb_clock);
            self.thumb_src_rects.insert(
                key.clone(),
                Rectangle::from_size(Size::from((fit_w as f64, fit_h as f64))),
            );
            if let Some(meta) = state.window_meta.get_mut(&key) {
                meta.needs_snapshot_refresh = false;
            }
            if refresh_live_now && !is_min {
                any_live_refreshed = true;
            }
        }
        if any_live_refreshed {
            self.last_live_thumb_frame = state.frame_count;
        }
    }

    /// Run true 2-pass Separable 13-tap Hardware-Bilinear Gaussian Blur:
    /// `scene_tex (W/2) --[H-Pass]--> blur_h (W/2) --[V-Pass]--> dst (W/2)`.
    fn run_separable_gaussian(
        renderer: &mut GlesRenderer,
        shaders: &AeroShaders,
        scene_tex: &GlesTexture,
        blur_h: &mut GlesTexture,
        dst: &mut GlesTexture,
        half_size: Size<i32, BufferCoord>,
        radius_scale: f32,
    ) -> Result<()> {
        let phys = Size::from((half_size.w, half_size.h));
        let dst_rect = Rectangle::from_size(phys);
        let src_rect = Rectangle::from_size(Size::from((half_size.w as f64, half_size.h as f64)));

        // Pass 1: Horizontal 13-tap Gaussian (7 bilinear taps)
        {
            let mut fb = renderer.bind(blur_h).context("bind blur_h failed")?;
            let mut frame = renderer
                .render(&mut fb, phys, Transform::Normal)
                .context("render gaussian H pass failed")?;
            frame
                .render_texture_from_to(
                    scene_tex,
                    src_rect,
                    dst_rect,
                    &[dst_rect],
                    &[],
                    Transform::Normal,
                    1.0,
                    Some(&shaders.blur_gauss_sep),
                    &[
                        Uniform::new("u_texel_dir", [1.0 / half_size.w.max(1) as f32, 0.0f32]),
                        Uniform::new("u_radius_scale", radius_scale),
                    ],
                )
                .context("gaussian H draw failed")?;
            let _ = frame.finish().context("gaussian H finish failed")?;
        }

        // Pass 2: Vertical 13-tap Gaussian (7 bilinear taps)
        {
            let mut fb = renderer.bind(dst).context("bind blur_dst failed")?;
            let mut frame = renderer
                .render(&mut fb, phys, Transform::Normal)
                .context("render gaussian V pass failed")?;
            frame
                .render_texture_from_to(
                    blur_h,
                    src_rect,
                    dst_rect,
                    &[dst_rect],
                    &[],
                    Transform::Normal,
                    1.0,
                    Some(&shaders.blur_gauss_sep),
                    &[
                        Uniform::new("u_texel_dir", [0.0f32, 1.0 / half_size.h.max(1) as f32]),
                        Uniform::new("u_radius_scale", radius_scale),
                    ],
                )
                .context("gaussian V draw failed")?;
            let _ = frame.finish().context("gaussian V finish failed")?;
        }

        Ok(())
    }

    /// Build exact live 2-pass Separable Gaussian blurred backdrops for every non-occluded glass
    /// window + Superbar & Start Menu, caching cleanly across cursor-only frames (`blur_dirty == false`).
    #[allow(clippy::too_many_arguments)]
    pub fn prepare_frame(
        &mut self,
        state: &mut Aero7DwmState,
        renderer: &mut GlesRenderer,
        output: &Output,
        shaders: &AeroShaders,
        wallpaper_tex: Option<&GlesTexture>,
        desktop_icons_buf: Option<&MemoryRenderBuffer>,
        blur_dirty: bool,
    ) -> Result<PreparedGlassBlurs> {
        let out_geo = state
            .space
            .output_geometry(output)
            .unwrap_or_else(|| Rectangle::from_size(Size::from((1600, 960))));
        let scale = output.current_scale().fractional_scale();
        let out_phys = out_geo.size.to_physical_precise_round(scale);
        let out_name = output.name();

        let visible_windows: Vec<Window> = state
            .space
            .elements()
            .filter(|w| !state.is_window_minimized(w))
            .cloned()
            .collect();
        let visible_keys: Vec<AeroWindowKey> = visible_windows
            .iter()
            .filter_map(Aero7DwmState::window_key)
            .collect();

        // On-demand aspect-preserving thumbnail capture (skips completely when idle!)
        self.capture_needed_thumbnails(state, renderer, shaders);

        // Fast-path: Cursor-only motion frame — reuse cached blur FBO textures in 0.00ms!
        if !blur_dirty
            && self.out_size == out_phys
            && self.cached_output_name.as_deref() == Some(out_name.as_str())
            && self.cached_win_keys == visible_keys
        {
            if let Some(ref cached) = self.cached_prepared {
                return Ok(cached.clone());
            }
        }

        // Front-to-back opaque occlusion culling before allocating/blurring FBOs
        let mut culling_inputs: Vec<(AeroWindowKey, Rectangle<i32, Logical>, Option<Rectangle<i32, Logical>>)> =
            Vec::with_capacity(visible_windows.len());
        for win in &visible_windows {
            let (Some(loc), Some(key)) = (state.space.element_location(win), Aero7DwmState::window_key(win)) else {
                continue;
            };
            let bbox = win.geometry();
            let client_size = if bbox.size.w > 0 && bbox.size.h > 0 {
                bbox.size
            } else {
                Size::from((640, 420))
            };
            let uses_ssd = state.window_uses_ssd(win);
            let is_max = state.is_window_maximized(win);
            let outer = if uses_ssd {
                SsdFrameGeometry::from_client_rect_ex(loc, client_size, is_max).outer
            } else {
                Rectangle::new(loc, client_size)
            };
            let meta = state.window_meta.get(&key);
            let is_fs = meta.map(|m| m.fullscreen).unwrap_or(false);
            let is_sheet = meta
                .map(|m| m.extended_margins.is_sheet_of_glass() || m.blur_behind)
                .unwrap_or(false);
            let is_anim = meta.and_then(|m| m.anim.as_ref()).is_some();
            // A non-animating fullscreen or maximized opaque window covers lower windows inside its opaque client cavity
            let opaque_rect = if !is_anim && !is_sheet && (is_fs || is_max) {
                if is_fs {
                    Some(Rectangle::new(loc, client_size))
                } else {
                    let ext = state.window_extended_margins(win, client_size);
                    let x0 = loc.x + ext[0].round() as i32;
                    let y0 = loc.y + ext[2].round() as i32;
                    let w = (client_size.w - ext[0].round() as i32 - ext[1].round() as i32).max(0);
                    let h = (client_size.h - ext[2].round() as i32 - ext[3].round() as i32).max(0);
                    (w > 0 && h > 0).then(|| Rectangle::new(Point::from((x0, y0)), Size::from((w, h))))
                }
            } else {
                None
            };
            culling_inputs.push((key, outer, opaque_rect));
        }
        let occluded_keys = compute_occluded_windows(&culling_inputs);

        let non_occluded_glass_count = visible_windows
            .iter()
            .filter(|w| {
                Aero7DwmState::window_key(w)
                    .map(|k| !occluded_keys.contains(&k))
                    .unwrap_or(false)
                    && state.window_needs_glass(w)
            })
            .count();

        self.ensure_targets(renderer, out_phys, non_occluded_glass_count)?;
        let slot_plan = assign_blur_slots(non_occluded_glass_count, self.window_blurs.len());

        let half_size = self.half_size;
        let half_scale = Scale::from((
            half_size.w as f64 / out_geo.size.w.max(1) as f64,
            half_size.h as f64 / out_geo.size.h.max(1) as f64,
        ));
        let half_phys = Size::from((half_size.w, half_size.h));
        let full_half_damage = [Rectangle::from_size(half_phys)];
        let (glass_chroma, glass_balances) = state.shell.settings.win7_glass_uniforms();

        // 1. Render desktop wallpaper + desktop icons overlay into `scene_tex` so all glass blurs icons too!
        let icons_el_opt = desktop_icons_buf.and_then(|buf| {
            MemoryRenderBufferRenderElement::from_buffer(
                renderer,
                Point::from((0.0, 0.0)),
                buf,
                Some(1.0),
                None,
                None,
                Kind::Unspecified,
            )
            .ok()
        });
        {
            let scene_tex = self.scene_tex.as_mut().context("scene_tex not allocated")?;
            let mut fb = renderer.bind(scene_tex).context("bind scene_tex wallpaper failed")?;
            let mut frame = renderer
                .render(&mut fb, half_phys, Transform::Normal)
                .context("render scene_tex wallpaper failed")?;
            if let Some(wp_tex) = wallpaper_tex {
                let src_rect = Rectangle::from_size(Size::from((
                    out_geo.size.w.max(1) as f64,
                    out_geo.size.h.max(1) as f64,
                )));
                let dst_rect = Rectangle::from_size(half_phys);
                frame
                    .render_texture_from_to(
                        wp_tex,
                        src_rect,
                        dst_rect,
                        &[dst_rect],
                        &[],
                        Transform::Normal,
                        1.0,
                        None,
                        &[],
                    )
                    .context("blit real wallpaper to scene_tex failed")?;
            } else {
                let bg_el = PixelShaderElement::new(
                    shaders.wallpaper.clone(),
                    Rectangle::new(Point::from((0, 0)), out_geo.size),
                    None,
                    1.0,
                    vec![],
                    Kind::Unspecified,
                );
                let src = bg_el.src();
                let dst = bg_el.geometry(half_scale);
                bg_el
                    .draw(&mut frame, src, dst, &full_half_damage, &[])
                    .context("draw wallpaper to scene_tex failed")?;
            }
            if let Some(ref desk_el) = icons_el_opt {
                let src = desk_el.src();
                let dst = desk_el.geometry(half_scale);
                let _ = desk_el.draw(&mut frame, src, dst, &full_half_damage, &[]);
            }
            let _ = frame.finish().context("finish wallpaper+icons scene_tex failed")?;
        }

        // 2. Walk windows bottom-to-top, capturing exact pre-window Gaussian blur & compositing into `scene_tex`
        let mut prepared_windows: Vec<(AeroWindowKey, GlesTexture)> =
            Vec::with_capacity(non_occluded_glass_count);
        let mut plan_idx = 0usize;
        let focused_key = state.focused_window_key();

        for win in &visible_windows {
            let Some(loc) = state.space.element_location(win) else {
                continue;
            };
            let Some(win_key) = Aero7DwmState::window_key(win) else {
                continue;
            };
            if occluded_keys.contains(&win_key) {
                continue;
            }
            let bbox = win.geometry();
            let client_size = if bbox.size.w > 0 && bbox.size.h > 0 {
                bbox.size
            } else {
                Size::from((640, 420))
            };

            let is_focused = focused_key.as_ref() == Some(&win_key);
            let is_max = state.is_window_maximized(win);
            let needs_glass = state.window_needs_glass(win);
            let mut this_win_blur: Option<GlesTexture> = None;

            if needs_glass && plan_idx < slot_plan.len() {
                let action = slot_plan[plan_idx];
                plan_idx += 1;
                match action {
                    BlurSlotAction::RenderInto(slot) => {
                        // Win7 SP1 measured sigma: Active = 3.54px (FWHM=8px), Backdrop = 3.01px (FWHM=6px)
                        let radius_scale = if is_focused { 1.01f32 } else { 0.86f32 };
                        let scene_tex = self.scene_tex.as_ref().context("scene_tex missing")?;
                        let blur_h = self.blur_h.as_mut().context("blur_h missing")?;
                        let dst = &mut self.window_blurs[slot];

                        Self::run_separable_gaussian(
                            renderer,
                            shaders,
                            scene_tex,
                            blur_h,
                            dst,
                            half_size,
                            radius_scale,
                        )?;
                        let cloned = dst.clone();
                        prepared_windows.push((win_key.clone(), cloned.clone()));
                        this_win_blur = Some(cloned);
                    }
                    BlurSlotAction::ReuseReadOnly(slot) => {
                        if let Some(existing) = self.window_blurs.get(slot) {
                            let cloned = existing.clone();
                            prepared_windows.push((win_key.clone(), cloned.clone()));
                            this_win_blur = Some(cloned);
                        }
                    }
                }
            }

            let render_origin = loc - bbox.loc;
            let surface_origin_half = Point::from((
                (render_origin.x as f64 * half_scale.x).round() as i32,
                (render_origin.y as f64 * half_scale.y).round() as i32,
            ));
            let win_elems: Vec<WaylandSurfaceRenderElement<GlesRenderer>> =
                win.render_elements(renderer, surface_origin_half, half_scale, 1.0);

            let scene_tex = self.scene_tex.as_mut().context("scene_tex missing")?;
            let mut fb = renderer.bind(scene_tex).context("bind scene_tex for window failed")?;
            let mut frame = renderer
                .render(&mut fb, half_phys, Transform::Normal)
                .context("render scene_tex window failed")?;

            if let Some(blur_tex) = this_win_blur {
                let uses_ssd = state.window_uses_ssd(win);
                let frame_rect = if uses_ssd {
                    SsdFrameGeometry::from_client_rect_ex(loc, client_size, is_max).outer
                } else {
                    Rectangle::new(loc, client_size)
                };
                let dst_half = Rectangle::new(
                    Point::from((
                        (frame_rect.loc.x as f64 * half_scale.x).round() as i32,
                        (frame_rect.loc.y as f64 * half_scale.y).round() as i32,
                    )),
                    Size::from((
                        (frame_rect.size.w as f64 * half_scale.x).round().max(1.0) as i32,
                        (frame_rect.size.h as f64 * half_scale.y).round().max(1.0) as i32,
                    )),
                );
                let bw = half_size.w as f64;
                let bh = half_size.h as f64;
                let src_h = Rectangle::new(
                    Point::from((
                        frame_rect.loc.x as f64 * (bw / out_geo.size.w.max(1) as f64),
                        frame_rect.loc.y as f64 * (bh / out_geo.size.h.max(1) as f64),
                    )),
                    Size::from((
                        frame_rect.size.w as f64 * (bw / out_geo.size.w.max(1) as f64),
                        frame_rect.size.h as f64 * (bh / out_geo.size.h.max(1) as f64),
                    )),
                );
                let uv_min = [(src_h.loc.x / bw) as f32, (src_h.loc.y / bh) as f32];
                let uv_size = [(src_h.size.w / bw) as f32, (src_h.size.h / bh) as f32];
                let ext = state.window_extended_margins(win, client_size);
                let glow = state.window_hover_glow(win);
                let bezel = if uses_ssd && !is_max { AERO_BEZEL_PX as f32 } else { 0.0f32 };

                let _ = frame.render_texture_from_to(
                    &blur_tex,
                    src_h,
                    dst_half,
                    &full_half_damage,
                    &[],
                    Transform::Normal,
                    1.0,
                    Some(&shaders.aero_glass_frame),
                    &[
                        Uniform::new("u_uv_min", uv_min),
                        Uniform::new("u_uv_size", uv_size),
                        Uniform::new("u_total_size", [frame_rect.size.w as f32, frame_rect.size.h as f32]),
                        Uniform::new("u_origin", [frame_rect.loc.x as f32, frame_rect.loc.y as f32]),
                        Uniform::new("u_shadow_pad", 0.0f32),
                        Uniform::new("u_focused", if is_focused { 1.0f32 } else { 0.0f32 }),
                        Uniform::new("u_maximized", if is_max { 1.0f32 } else { 0.0f32 }),
                        Uniform::new("u_hover_glow", glow),
                        Uniform::new("u_btn_state", [0.0f32, 1.0, 1.0, 1.0]),
                        Uniform::new("u_radius", if is_max { 0.0f32 } else { AERO_CORNER_RADIUS_PX }),
                        Uniform::new("u_title_h", if uses_ssd { AERO_TITLEBAR_H_PX as f32 } else { 0.0f32 }),
                        Uniform::new("u_bezel", bezel),
                        Uniform::new("u_ext_margins", ext),
                        Uniform::new("u_has_ssd", if uses_ssd { 1.0f32 } else { 0.0f32 }),
                        Uniform::new("u_tint_rgb", glass_chroma),
                        Uniform::new("u_glass_balances", glass_balances),
                        Uniform::new("u_ext_refl", 0.0f32),
                        Uniform::new("u_draw_proc_caption", 1.0f32),
                    ],
                );
            }

            for el in win_elems.iter().rev() {
                let src = el.src();
                let dst = el.geometry(half_scale);
                let _ = el.draw(&mut frame, src, dst, &full_half_damage, &[]);
            }
            let _ = frame.finish().context("finish window scene_tex failed")?;
        }

        // 3. Final full-scene 2-pass Separable Gaussian blur for Superbar, Start Menu, Aero Peek & Flyouts
        {
            let scene_tex = self.scene_tex.as_ref().context("scene_tex missing")?;
            let blur_h = self.blur_h.as_mut().context("blur_h missing")?;
            let taskbar_blur = self.taskbar_blur.as_mut().context("taskbar_blur missing")?;

            Self::run_separable_gaussian(
                renderer,
                shaders,
                scene_tex,
                blur_h,
                taskbar_blur,
                half_size,
                1.01,
            )?;
        }

        let result = PreparedGlassBlurs {
            blur_tex_size: half_size,
            taskbar_blur: self.taskbar_blur.as_ref().context("taskbar_blur missing")?.clone(),
            window_blurs: prepared_windows,
        };
        self.cached_prepared = Some(result.clone());
        self.cached_output_name = Some(out_name);
        self.cached_win_keys = visible_keys;
        Ok(result)
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn test_assign_blur_slots_never_overwrites_earlier_slot() {
        // <= 8 windows: each gets its own dedicated slot
        let p8 = assign_blur_slots(8, MAX_PER_WINDOW_BLUR_SLOTS);
        assert_eq!(p8.len(), 8);
        for (i, act) in p8.iter().enumerate() {
            assert_eq!(*act, BlurSlotAction::RenderInto(i));
        }

        // 12 windows (> 8 cap): slot 0 written ONCE, reused read-only by overflow 1..5,
        // and topmost 7 windows get dedicated slots 1..=7 with ZERO duplicate writes!
        let p12 = assign_blur_slots(12, MAX_PER_WINDOW_BLUR_SLOTS);
        assert_eq!(p12.len(), 12);
        let mut written_slots = HashSet::new();
        for act in &p12 {
            if let BlurSlotAction::RenderInto(s) = *act {
                assert!(written_slots.insert(s), "slot {s} overwritten twice in same frame!");
                assert!(s < MAX_PER_WINDOW_BLUR_SLOTS);
            }
        }
        assert_eq!(written_slots.len(), MAX_PER_WINDOW_BLUR_SLOTS);
        assert_eq!(p12[0], BlurSlotAction::RenderInto(0));
        assert_eq!(p12[1], BlurSlotAction::ReuseReadOnly(0));
        assert_eq!(p12[4], BlurSlotAction::ReuseReadOnly(0));
        assert_eq!(p12[5], BlurSlotAction::RenderInto(1));
        assert_eq!(p12[11], BlurSlotAction::RenderInto(7));
    }

    #[test]
    fn test_opaque_occlusion_culling_skips_fully_covered_lower_windows() {
        let k1 = AeroWindowKey::X11(1);
        let k2 = AeroWindowKey::X11(2);
        let k3 = AeroWindowKey::X11(3);
        let small = Rectangle::new(Point::from((100, 100)), Size::from((600, 400)));
        let partial = Rectangle::new(Point::from((10, 10)), Size::from((400, 300)));
        let max_occ = Rectangle::new(Point::from((0, 36)), Size::from((2560, 1354)));
        let max_outer = Rectangle::new(Point::from((0, 0)), Size::from((2560, 1390)));

        let occluded = compute_occluded_windows(&[
            (k1.clone(), small, None),
            (k2.clone(), partial, None),
            (k3.clone(), max_outer, Some(max_occ)),
        ]);
        assert!(occluded.contains(&k1), "small window inside maximized cavity must be culled");
        assert!(!occluded.contains(&k2), "partially visible window overlapping top bar must NOT be culled");
        assert!(!occluded.contains(&k3), "topmost occluder must NOT cull itself");
    }

    #[test]
    fn test_aspect_preserving_thumbnail_fit_within_320x200() {
        let (s_wide, w1, h1) = compute_aspect_fit(1920.0, 1080.0, THUMB_W, THUMB_H);
        assert!(s_wide > 0.0);
        assert_eq!(w1, 320);
        assert_eq!(h1, 180);

        let (_, w2, h2) = compute_aspect_fit(600.0, 900.0, THUMB_W, THUMB_H);
        assert_eq!(h2, 200);
        assert!(w2 <= 134 && w2 >= 132);
    }
}
