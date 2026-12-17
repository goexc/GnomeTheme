//! True 2-Pass Separable Gaussian Frosted Glass Pipeline + Bounded Composite Snapshot Cache.
//!
//! Renders the desktop scene bottom-to-top into a reusable half-resolution (`W/2`) offscreen
//! `GlesTexture`, running a **2-pass hardware-bilinear 13-tap Separable Gaussian blur**
//! (`scene_tex (W/2) -> blur_h (W/2) -> dst (W/2)`) BEFORE each glass window (so every window
//! optically blurs BOTH the wallpaper AND all underlying windows at Win7 SP1's exact `sigma = 3.40px`
//! / `FWHM = 8px` PSF with ZERO `W/8` Dual-Kawase blockiness or ringing!), plus one final full-scene
//! Gaussian blur pass for the bottom 50px Win7 Glass Superbar & Start Menu.
//!
//! Also maintains a bounded offscreen window composite snapshot cache (`768x480 RGBA8`, capped at
//! `MAX_THUMBNAILS = 32` windows) powering:
//!   - True 3D perspective Open / Close / Minimize / Unminimize / Maximize GPU animations
//!   - Hardware 3D Perspective Flip 3D (`Super+Tab`)
//!   - Live & minimized Aero Peek thumbnails

use std::collections::HashMap;

use anyhow::{Context, Result};
use smithay::{
    backend::{
        allocator::Fourcc,
        renderer::{
            Bind, Frame, Offscreen, Renderer,
            element::{
                AsRenderElements, Element, Kind, RenderElement,
                surface::WaylandSurfaceRenderElement,
            },
            gles::{GlesRenderer, GlesTexture, Uniform, element::PixelShaderElement},
        },
    },
    desktop::Window,
    output::Output,
    utils::{Buffer as BufferCoord, Physical, Point, Rectangle, Scale, Size, Transform},
};

use crate::{
    config::{AERO_BEZEL_PX, AERO_CORNER_RADIUS_PX, AERO_TITLEBAR_H_PX, SsdFrameGeometry},
    render::AeroShaders,
    state::Aero7DwmState,
    wm::AeroWindowKey,
};

/// Authentic Win7 asymmetric diffused outer drop-shadow padding (Active 24px / Backdrop 12px / Maximized 0px).
pub const AERO_SHADOW_PAD_ACTIVE_PX: i32 = 24;
pub const AERO_SHADOW_PAD_BACKDROP_PX: i32 = 12;
#[allow(dead_code)]
pub const AERO_SHADOW_PAD_PX: i32 = AERO_SHADOW_PAD_ACTIVE_PX;

/// Offscreen composite snapshot size for 3D animations, Flip 3D & minimized Aero Peek preservation.
pub const THUMB_W: i32 = 768;
pub const THUMB_H: i32 = 480;
const MAX_THUMBNAILS: usize = 32;
/// Hard cap on simultaneously allocated per-window half-res blur FBOs (bounds VRAM strictly on GTX 750 Ti).
const MAX_PER_WINDOW_BLUR_SLOTS: usize = 8;

/// Reusable 2-pass Separable Gaussian FBO pool + bounded offscreen window snapshot cache.
pub struct AeroBlurPipeline {
    out_size: Size<i32, Physical>,
    half_size: Size<i32, BufferCoord>,
    scene_tex: Option<GlesTexture>,
    blur_h: Option<GlesTexture>,
    taskbar_blur: Option<GlesTexture>,
    window_blurs: Vec<GlesTexture>,
    /// Live & minimized window snapshots (`AeroWindowKey` -> composite texture).
    pub thumbnails: HashMap<AeroWindowKey, GlesTexture>,
    /// Retained snapshots of recently closed windows while their 195ms 3D close ghost plays out.
    pub closing_snapshots: HashMap<u64, GlesTexture>,
}

/// Output of `AeroBlurPipeline::prepare_frame`: per-window + full-scene blurred backdrop textures.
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
            thumbnails: HashMap::new(),
            closing_snapshots: HashMap::new(),
        }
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
                }
            }
        }
        self.closing_snapshots.retain(|id, _| active_ids.contains(id));
    }

    /// Capture/update live offscreen window snapshots (`768x480`) including Aero7 glass frame border
    /// for all visible windows (powers 3D Open/Close/Minimize/Maximize animations, Flip 3D & Aero Peek).
    pub fn capture_window_thumbnails(
        &mut self,
        state: &Aero7DwmState,
        renderer: &mut GlesRenderer,
        shaders: &AeroShaders,
    ) {
        self.transfer_closing_snapshots(state);

        let live_keys: Vec<AeroWindowKey> = state
            .space
            .elements()
            .filter_map(Aero7DwmState::window_key)
            .collect();
        self.thumbnails.retain(|k, _| live_keys.contains(k));

        let thumb_buf_size = Size::from((THUMB_W, THUMB_H));
        let thumb_phys = Size::from((THUMB_W, THUMB_H));
        let full_damage = [Rectangle::from_size(thumb_phys)];
        let focused_key = state.focused_window_key();

        for win in state.space.elements() {
            if state.is_window_minimized(win) {
                // Keep existing pre-minimize snapshot intact for minimized Aero Peek / Unminimize!
                continue;
            }
            let Some(key) = Aero7DwmState::window_key(win) else {
                continue;
            };
            if !self.thumbnails.contains_key(&key) {
                if self.thumbnails.len() >= MAX_THUMBNAILS {
                    continue;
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
            let sx = THUMB_W as f64 / total_w;
            let sy = THUMB_H as f64 / total_h;
            let thumb_scale = Scale::from((sx, sy));
            let origin = Point::from((
                ((bezel - bbox.loc.x) as f64 * sx).round() as i32,
                ((title_h - bbox.loc.y) as f64 * sy).round() as i32,
            ));

            let elems: Vec<WaylandSurfaceRenderElement<GlesRenderer>> =
                win.render_elements(renderer, origin, thumb_scale, 1.0);
            let ext = state.window_extended_margins(win, Size::from((cw, ch)));

            if let Some(tex) = self.thumbnails.get_mut(&key) {
                if let Ok(mut fb) = renderer.bind(tex) {
                    if let Ok(mut frame) = renderer.render(&mut fb, thumb_phys, Transform::Normal) {
                        let _ = frame.clear([0.0, 0.0, 0.0, 0.0].into(), &full_damage);
                        // Draw glass SSD frame underneath client content inside the snapshot
                        if uses_ssd {
                            let frame_el = PixelShaderElement::new(
                                shaders.aero_frame_fallback.clone(),
                                Rectangle::from_size(Size::from((total_w.round() as i32, total_h.round() as i32))),
                                None,
                                1.0,
                                vec![
                                    Uniform::new("u_origin", [0.0f32, 0.0f32]),
                                    Uniform::new("u_shadow_pad", 0.0f32),
                                    Uniform::new("u_focused", if is_focused { 1.0f32 } else { 0.0f32 }),
                                    Uniform::new("u_hover_btn", 0.0f32),
                                    Uniform::new("u_radius", if is_max { 0.0f32 } else { AERO_CORNER_RADIUS_PX }),
                                    Uniform::new("u_title_h", title_h as f32),
                                    Uniform::new("u_bezel", bezel as f32),
                                    Uniform::new("u_ext_margins", ext),
                                    Uniform::new("u_has_ssd", 1.0f32),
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

    /// Build exact live 2-pass Separable Gaussian blurred backdrops for every glass window + Superbar & Start Menu.
    pub fn prepare_frame(
        &mut self,
        state: &Aero7DwmState,
        renderer: &mut GlesRenderer,
        output: &Output,
        shaders: &AeroShaders,
        wallpaper_tex: Option<&GlesTexture>,
    ) -> Result<PreparedGlassBlurs> {
        let out_geo = state
            .space
            .output_geometry(output)
            .unwrap_or_else(|| Rectangle::from_size(Size::from((1600, 960))));
        let scale = output.current_scale().fractional_scale();
        let out_phys = out_geo.size.to_physical_precise_round(scale);

        let visible_windows: Vec<Window> = state
            .space
            .elements()
            .filter(|w| !state.is_window_minimized(w))
            .cloned()
            .collect();

        let glass_window_count = visible_windows
            .iter()
            .filter(|w| state.window_needs_glass(w))
            .count();

        self.ensure_targets(renderer, out_phys, glass_window_count)?;

        // Refresh window composite snapshots for Flip 3D, Alt+Tab, Aero Peek, 3D animations, or periodic backup
        let has_missing_thumb = visible_windows.iter().any(|w| {
            Aero7DwmState::window_key(w)
                .map(|k| !self.thumbnails.contains_key(&k))
                .unwrap_or(false)
        });
        if has_missing_thumb
            || state.flip3d.is_visible()
            || state.shell.alttab.active
            || state.shell.superbar.hovered_group_id.is_some()
            || !state.closing_ghosts.is_empty()
            || state.frame_count % 20 == 0
        {
            self.capture_window_thumbnails(state, renderer, shaders);
        } else {
            self.transfer_closing_snapshots(state);
        }

        let half_size = self.half_size;
        let half_scale = Scale::from((
            half_size.w as f64 / out_geo.size.w.max(1) as f64,
            half_size.h as f64 / out_geo.size.h.max(1) as f64,
        ));
        let half_phys = Size::from((half_size.w, half_size.h));
        let full_half_damage = [Rectangle::from_size(half_phys)];
        let (glass_chroma, glass_balances) = state.shell.settings.win7_glass_uniforms();

        // 1. Render real PNG/BYOA desktop wallpaper (or procedural Win7 Aurora fallback) into `scene_tex`
        {
            let scene_tex = self.scene_tex.as_mut().expect("scene_tex allocated");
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
            let _ = frame.finish().context("finish wallpaper scene_tex failed")?;
        }

        // 2. Walk windows bottom-to-top, capturing exact pre-window Gaussian blur & compositing into `scene_tex`
        let mut prepared_windows: Vec<(AeroWindowKey, GlesTexture)> = Vec::with_capacity(glass_window_count);
        let mut blur_slot = 0usize;
        let focused_key = state.focused_window_key();

        for win in &visible_windows {
            let Some(loc) = state.space.element_location(win) else {
                continue;
            };
            let Some(win_key) = Aero7DwmState::window_key(win) else {
                continue;
            };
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

            if needs_glass && !self.window_blurs.is_empty() {
                let slot = blur_slot.min(self.window_blurs.len() - 1);
                blur_slot += 1;

                // Win7 SP1 measured sigma: Active = 3.54px (FWHM=8px), Backdrop = 3.01px (FWHM=6px)
                let radius_scale = if is_focused { 1.01f32 } else { 0.86f32 };
                let scene_tex = self.scene_tex.as_ref().expect("scene_tex");
                let blur_h = self.blur_h.as_mut().expect("blur_h");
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

            let render_origin = loc - bbox.loc;
            let surface_origin_half = Point::from((
                (render_origin.x as f64 * half_scale.x).round() as i32,
                (render_origin.y as f64 * half_scale.y).round() as i32,
            ));
            let win_elems: Vec<WaylandSurfaceRenderElement<GlesRenderer>> =
                win.render_elements(renderer, surface_origin_half, half_scale, 1.0);

            let scene_tex = self.scene_tex.as_mut().expect("scene_tex");
            let mut fb = renderer.bind(scene_tex).context("bind scene_tex for window failed")?;
            let mut frame = renderer
                .render(&mut fb, half_phys, Transform::Normal)
                .context("render scene_tex window failed")?;

            if let Some(blur_tex) = this_win_blur {
                let uses_ssd = state.window_uses_ssd(win);
                let frame_rect = if uses_ssd {
                    if is_max {
                        Rectangle::new(
                            Point::from((loc.x, loc.y - AERO_TITLEBAR_H_PX)),
                            Size::from((client_size.w, client_size.h + AERO_TITLEBAR_H_PX)),
                        )
                    } else {
                        SsdFrameGeometry::from_client_rect(loc, client_size).outer
                    }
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
            let scene_tex = self.scene_tex.as_ref().expect("scene_tex");
            let blur_h = self.blur_h.as_mut().expect("blur_h");
            let taskbar_blur = self.taskbar_blur.as_mut().expect("taskbar_blur");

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

        Ok(PreparedGlassBlurs {
            blur_tex_size: half_size,
            taskbar_blur: self.taskbar_blur.as_ref().expect("taskbar_blur").clone(),
            window_blurs: prepared_windows,
        })
    }
}
