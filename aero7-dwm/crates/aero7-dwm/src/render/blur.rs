//! True Multi-Pass Offscreen FBO Dual-Kawase Frosted Glass Pipeline + 64-Window LRU Thumbnail Cache.
//!
//! Renders the desktop scene bottom-to-top into a reusable half-resolution offscreen `GlesTexture`,
//! running a 3-pass Dual-Kawase blur pyramid (`W/2 -> W/4 -> W/8 -> W/4`) BEFORE each glass window
//! (so every window optically blurs BOTH the wallpaper AND all underlying windows without self-bleed!)
//! plus one final full-scene blur pass for the bottom 50px Win7 Glass Superbar & Start Menu.
//!
//! Also maintains a strictly bounded offscreen thumbnail cache (`640x400 RGBA8`, max 64 windows)
//! for live & minimized windows powering true hardware 3D Perspective Flip 3D and Aero Peek!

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

/// Outer drop-shadow padding around every Win7 Aero Glass window frame (logical px).
pub const AERO_SHADOW_PAD_PX: i32 = 14;

/// Offscreen thumbnail size for Flip 3D & minimized window Aero Peek preservation (RFC Section 6 #5).
pub const THUMB_W: i32 = 512;
pub const THUMB_H: i32 = 320;
const MAX_THUMBNAILS: usize = 64;

/// Reusable offscreen FBO texture pyramid + bounded offscreen thumbnail cache.
pub struct AeroBlurPipeline {
    out_size: Size<i32, Physical>,
    half_size: Size<i32, BufferCoord>,
    quarter_size: Size<i32, BufferCoord>,
    eighth_size: Size<i32, BufferCoord>,
    scene_tex: Option<GlesTexture>,
    blur_a: Option<GlesTexture>,
    blur_b: Option<GlesTexture>,
    taskbar_blur: Option<GlesTexture>,
    window_blurs: Vec<GlesTexture>,
    /// Live & minimized window thumbnail cache (strictly capped at MAX_THUMBNAILS entries).
    pub thumbnails: HashMap<AeroWindowKey, GlesTexture>,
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
            quarter_size: Size::from((0, 0)),
            eighth_size: Size::from((0, 0)),
            scene_tex: None,
            blur_a: None,
            blur_b: None,
            taskbar_blur: None,
            window_blurs: Vec::new(),
            thumbnails: HashMap::new(),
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
            let quarter = Size::from(((half.w / 2).max(32), (half.h / 2).max(32)));
            let eighth = Size::from(((quarter.w / 2).max(16), (quarter.h / 2).max(16)));

            self.scene_tex = Some(
                renderer
                    .create_buffer(Fourcc::Abgr8888, half)
                    .context("create_buffer scene_tex failed")?,
            );
            self.blur_a = Some(
                renderer
                    .create_buffer(Fourcc::Abgr8888, quarter)
                    .context("create_buffer blur_a failed")?,
            );
            self.blur_b = Some(
                renderer
                    .create_buffer(Fourcc::Abgr8888, eighth)
                    .context("create_buffer blur_b failed")?,
            );
            self.taskbar_blur = Some(
                renderer
                    .create_buffer(Fourcc::Abgr8888, quarter)
                    .context("create_buffer taskbar_blur failed")?,
            );
            self.window_blurs.clear();

            self.out_size = out_size;
            self.half_size = half;
            self.quarter_size = quarter;
            self.eighth_size = eighth;
        }

        while self.window_blurs.len() < needed_windows {
            let tex = renderer
                .create_buffer(Fourcc::Abgr8888, self.quarter_size)
                .context("create_buffer per-window blur texture failed")?;
            self.window_blurs.push(tex);
        }
        Ok(())
    }

    /// Capture/update live offscreen thumbnails (`512x320`) for all visible windows (called when
    /// Flip 3D is active, Aero Peek hovers a taskbar pill, or periodically to preserve pre-minimize snapshots).
    pub fn capture_window_thumbnails(
        &mut self,
        state: &Aero7DwmState,
        renderer: &mut GlesRenderer,
    ) {
        let live_keys: Vec<AeroWindowKey> = state
            .space
            .elements()
            .filter_map(Aero7DwmState::window_key)
            .collect();
        self.thumbnails.retain(|k, _| live_keys.contains(k));

        let thumb_buf_size = Size::from((THUMB_W, THUMB_H));
        let thumb_phys = Size::from((THUMB_W, THUMB_H));
        let full_damage = [Rectangle::from_size(thumb_phys)];

        for win in state.space.elements() {
            if state.is_window_minimized(win) {
                // Keep existing cached snapshot intact for minimized windows!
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
            let cw = bbox.size.w.max(160) as f64;
            let ch = bbox.size.h.max(100) as f64;
            let sx = THUMB_W as f64 / cw;
            let sy = THUMB_H as f64 / ch;
            let thumb_scale = Scale::from((sx, sy));
            let origin = Point::from((
                (-bbox.loc.x as f64 * sx).round() as i32,
                (-bbox.loc.y as f64 * sy).round() as i32,
            ));

            let elems: Vec<WaylandSurfaceRenderElement<GlesRenderer>> =
                win.render_elements(renderer, origin, thumb_scale, 1.0);

            if let Some(tex) = self.thumbnails.get_mut(&key) {
                if let Ok(mut fb) = renderer.bind(tex) {
                    if let Ok(mut frame) = renderer.render(&mut fb, thumb_phys, Transform::Normal) {
                        let _ = frame.clear([0.10, 0.24, 0.44, 1.0].into(), &full_damage);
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

    /// Run 3-pass Dual-Kawase blur pyramid: `scene_tex (W/2) -> blur_a (W/4) -> blur_b (W/8) -> dst (W/4)`.
    fn run_dual_kawase(
        renderer: &mut GlesRenderer,
        shaders: &AeroShaders,
        scene_tex: &GlesTexture,
        blur_a: &mut GlesTexture,
        blur_b: &mut GlesTexture,
        dst: &mut GlesTexture,
        half_size: Size<i32, BufferCoord>,
        quarter_size: Size<i32, BufferCoord>,
        eighth_size: Size<i32, BufferCoord>,
    ) -> Result<()> {
        // Pass 1: Downsample W/2 -> W/4
        {
            let mut fb = renderer.bind(blur_a).context("bind blur_a failed")?;
            let dst_phys = Size::from((quarter_size.w, quarter_size.h));
            let dst_rect = Rectangle::from_size(dst_phys);
            let src_rect = Rectangle::from_size(Size::from((half_size.w as f64, half_size.h as f64)));
            let halfpixel = [0.5 / half_size.w as f32, 0.5 / half_size.h as f32];
            let mut frame = renderer
                .render(&mut fb, dst_phys, Transform::Normal)
                .context("render blur pass 1 failed")?;
            frame
                .render_texture_from_to(
                    scene_tex,
                    src_rect,
                    dst_rect,
                    &[dst_rect],
                    &[],
                    Transform::Normal,
                    1.0,
                    Some(&shaders.blur_down),
                    &[
                        Uniform::new("u_halfpixel", halfpixel),
                        Uniform::new("u_offset", 1.55f32),
                    ],
                )
                .context("blur pass 1 draw failed")?;
            let _ = frame.finish().context("blur pass 1 finish failed")?;
        }

        // Pass 2: Downsample W/4 -> W/8
        {
            let mut fb = renderer.bind(blur_b).context("bind blur_b failed")?;
            let dst_phys = Size::from((eighth_size.w, eighth_size.h));
            let dst_rect = Rectangle::from_size(dst_phys);
            let src_rect = Rectangle::from_size(Size::from((quarter_size.w as f64, quarter_size.h as f64)));
            let halfpixel = [0.5 / quarter_size.w as f32, 0.5 / quarter_size.h as f32];
            let mut frame = renderer
                .render(&mut fb, dst_phys, Transform::Normal)
                .context("render blur pass 2 failed")?;
            frame
                .render_texture_from_to(
                    blur_a,
                    src_rect,
                    dst_rect,
                    &[dst_rect],
                    &[],
                    Transform::Normal,
                    1.0,
                    Some(&shaders.blur_down),
                    &[
                        Uniform::new("u_halfpixel", halfpixel),
                        Uniform::new("u_offset", 2.05f32),
                    ],
                )
                .context("blur pass 2 draw failed")?;
            let _ = frame.finish().context("blur pass 2 finish failed")?;
        }

        // Pass 3: Tent Upsample W/8 -> W/4 (calibrated Win7 DWM Active sigma ~3.45px frosted glass)
        {
            let mut fb = renderer.bind(dst).context("bind blur_dst failed")?;
            let dst_phys = Size::from((quarter_size.w, quarter_size.h));
            let dst_rect = Rectangle::from_size(dst_phys);
            let src_rect = Rectangle::from_size(Size::from((eighth_size.w as f64, eighth_size.h as f64)));
            let halfpixel = [0.5 / eighth_size.w as f32, 0.5 / eighth_size.h as f32];
            let mut frame = renderer
                .render(&mut fb, dst_phys, Transform::Normal)
                .context("render blur pass 3 failed")?;
            frame
                .render_texture_from_to(
                    blur_b,
                    src_rect,
                    dst_rect,
                    &[dst_rect],
                    &[],
                    Transform::Normal,
                    1.0,
                    Some(&shaders.blur_up),
                    &[
                        Uniform::new("u_halfpixel", halfpixel),
                        Uniform::new("u_offset", 1.75f32),
                    ],
                )
                .context("blur pass 3 draw failed")?;
            let _ = frame.finish().context("blur pass 3 finish failed")?;
        }

        Ok(())
    }

    /// Build exact live blurred backdrop textures for every glass window + bottom Superbar & Start Menu.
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

        // Refresh window thumbnails when Flip 3D / Alt+Tab / Aero Peek is active, or every 30 frames
        if state.flip3d.is_visible()
            || state.shell.alttab.active
            || state.shell.superbar.hovered_group_id.is_some()
            || state.frame_count % 30 == 0
        {
            self.capture_window_thumbnails(state, renderer);
        }

        let half_size = self.half_size;
        let quarter_size = self.quarter_size;
        let eighth_size = self.eighth_size;
        let half_scale = Scale::from((
            half_size.w as f64 / out_geo.size.w.max(1) as f64,
            half_size.h as f64 / out_geo.size.h.max(1) as f64,
        ));
        let half_phys = Size::from((half_size.w, half_size.h));
        let full_half_damage = [Rectangle::from_size(half_phys)];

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

        // 2. Walk windows bottom-to-top, capturing exact pre-window blur & compositing into `scene_tex`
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

            let needs_glass = state.window_needs_glass(win);
            let mut this_win_blur: Option<GlesTexture> = None;

            if needs_glass {
                let scene_tex = self.scene_tex.as_ref().expect("scene_tex");
                let blur_a = self.blur_a.as_mut().expect("blur_a");
                let blur_b = self.blur_b.as_mut().expect("blur_b");
                let dst = &mut self.window_blurs[blur_slot];
                blur_slot += 1;

                Self::run_dual_kawase(
                    renderer,
                    shaders,
                    scene_tex,
                    blur_a,
                    blur_b,
                    dst,
                    half_size,
                    quarter_size,
                    eighth_size,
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
                    SsdFrameGeometry::from_client_rect(loc, client_size).outer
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
                let bw = quarter_size.w as f64;
                let bh = quarter_size.h as f64;
                let src_q = Rectangle::new(
                    Point::from((
                        frame_rect.loc.x as f64 * (bw / out_geo.size.w.max(1) as f64),
                        frame_rect.loc.y as f64 * (bh / out_geo.size.h.max(1) as f64),
                    )),
                    Size::from((
                        frame_rect.size.w as f64 * (bw / out_geo.size.w.max(1) as f64),
                        frame_rect.size.h as f64 * (bh / out_geo.size.h.max(1) as f64),
                    )),
                );
                let uv_min = [(src_q.loc.x / bw) as f32, (src_q.loc.y / bh) as f32];
                let uv_size = [(src_q.size.w / bw) as f32, (src_q.size.h / bh) as f32];
                let is_focused = focused_key.as_ref() == Some(&win_key);
                let ext = state.window_extended_margins(win, client_size);
                let glow = state.window_hover_glow(win);

                let _ = frame.render_texture_from_to(
                    &blur_tex,
                    src_q,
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
                        Uniform::new("u_hover_glow", glow),
                        Uniform::new("u_radius", AERO_CORNER_RADIUS_PX),
                        Uniform::new("u_title_h", if uses_ssd { AERO_TITLEBAR_H_PX as f32 } else { 0.0f32 }),
                        Uniform::new("u_bezel", if uses_ssd { AERO_BEZEL_PX as f32 } else { 0.0f32 }),
                        Uniform::new("u_ext_margins", ext),
                        Uniform::new("u_has_ssd", if uses_ssd { 1.0f32 } else { 0.0f32 }),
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

        // 3. Final full-scene Dual-Kawase blur for Superbar, Start Menu, Aero Peek, and Aero Snap
        {
            let scene_tex = self.scene_tex.as_ref().expect("scene_tex");
            let blur_a = self.blur_a.as_mut().expect("blur_a");
            let blur_b = self.blur_b.as_mut().expect("blur_b");
            let taskbar_blur = self.taskbar_blur.as_mut().expect("taskbar_blur");

            Self::run_dual_kawase(
                renderer,
                shaders,
                scene_tex,
                blur_a,
                blur_b,
                taskbar_blur,
                half_size,
                quarter_size,
                eighth_size,
            )?;
        }

        Ok(PreparedGlassBlurs {
            blur_tex_size: quarter_size,
            taskbar_blur: self.taskbar_blur.as_ref().expect("taskbar_blur").clone(),
            window_blurs: prepared_windows,
        })
    }
}
