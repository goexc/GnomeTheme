//! GLES 3.2 Aero7 DWM rendering pipeline (Win7 SP1 Calibrated Separable Gaussian Glass & 3D Motion):
//! - 2-Pass Hardware-Bilinear 13-tap Separable Gaussian FBO Blur (`sigma=3.40px / FWHM=8px`)
//! - 4-Parameter Win7 DWM Physical Glass Colorization (`BlurBalance`, `AfterglowBalance`, `ColorBalance`, `ReflectionIntensity`)
//! - Screen-space 60-degree (`\`) Glass Reflection Texture Pass (clean-room default or runtime local BYOA)
//! - Un-clipped Outer Caption Button Radial Bloom Halos & Translucent Crystal Min/Max/Restore/Close Buttons
//! - True GPU 3D Perspective X-Axis Tilt Window Storyboard Animations (Open, Close, Minimize, Unminimize)
//! - Hardware 3D Perspective Flip 3D (`Super+Tab` / `Super+Ctrl+Tab`) & Aero Snap Glass Ripples
//! - Modular Scheme I Shell Pass (`render/shell_pass.rs`)

pub mod anim;
pub mod blur;
pub mod capture;
pub mod cursor;
pub mod shaders;
pub mod shell_pass;
pub mod skin;
pub mod thumbnail;
pub mod title_text;
pub mod wallpaper;

use std::time::Instant;

use anyhow::Result;
use smithay::{
    backend::renderer::{
        element::{
            AsRenderElements, Kind,
            memory::MemoryRenderBufferRenderElement,
            surface::{WaylandSurfaceRenderElement, render_elements_from_surface_tree},
            texture::{TextureBuffer, TextureRenderElement},
        },
        gles::{
            GlesPixelProgram, GlesRenderer, GlesTexProgram, GlesTexture, Uniform, UniformName,
            UniformType,
            element::{PixelShaderElement, TextureShaderElement},
        },
    },
    desktop::layer_map_for_output,
    output::Output,
    render_elements,
    utils::{Point, Rectangle, Size, Transform},
    wayland::shell::wlr_layer::Layer,
};

use crate::{
    config::{
        AERO_BEZEL_PX, AERO_CORNER_RADIUS_PX, AERO_TITLEBAR_H_PX, CAPTION_CLOSE_W, CAPTION_MAX_W,
        CAPTION_MIN_W, CAPTION_RIGHT_INSET, SsdFrameGeometry,
    },
    render::{
        anim::WindowAnim,
        blur::{
            AERO_SHADOW_PAD_ACTIVE_PX, AERO_SHADOW_PAD_BACKDROP_PX, AeroBlurPipeline,
            compute_title_avail_w, rect_intersects_output, translate_rect_to_output,
        },
        cursor::{CursorRenderCache, push_cursor_elements},
        shell_pass::{
            ShellRenderCaches, compute_live_window_uv_crop, push_beta_shell_overlays,
            push_superbar_elements,
        },
        skin::AeroSkinCache,
        title_text::TitleTextCache,
        wallpaper::WallpaperCache,
    },
    shell::desktop::DesktopIconsCache,
    state::Aero7DwmState,
};

render_elements! {
    pub AeroRenderElements<=GlesRenderer>;
    Surface=WaylandSurfaceRenderElement<GlesRenderer>,
    LiveThumb=thumbnail::LiveThumbnailSurfaceElement,
    Shader=PixelShaderElement,
    TexShader=TextureShaderElement,
    Texture=TextureRenderElement<GlesTexture>,
    Title=MemoryRenderBufferRenderElement<GlesRenderer>,
}

/// Pre-compiled GPU shader programs (compiled once at compositor startup; zero per-frame PSO churn).
pub struct AeroShaders {
    pub wallpaper: GlesPixelProgram,
    #[allow(dead_code)]
    pub cursor: GlesPixelProgram,
    pub snap_ripple: GlesPixelProgram,
    pub aero_peek_wireframe: GlesPixelProgram,
    pub blur_gauss_sep: GlesTexProgram,
    pub aero_glass_frame: GlesTexProgram,
    pub aero_reflection_overlay: GlesTexProgram,
    pub aero_atlas_9slice: GlesTexProgram,
    pub aero_taskbar: GlesTexProgram,
    pub aero_glass_panel: GlesTexProgram,
    pub window_anim_3d: GlesTexProgram,
    pub flip3d_card: GlesTexProgram,
    pub aero_frame_fallback: GlesPixelProgram,
    pub aero_taskbar_fallback: GlesPixelProgram,
}

impl AeroShaders {
    pub fn compile(renderer: &mut GlesRenderer) -> Result<Self> {
        let wallpaper = renderer.compile_custom_pixel_shader(shaders::WALLPAPER_SHADER, &[])?;
        let cursor = renderer.compile_custom_pixel_shader(shaders::CURSOR_SHADER, &[])?;
        let snap_ripple = renderer.compile_custom_pixel_shader(
            shaders::SNAP_RIPPLE_PIXEL_SHADER,
            &[UniformName::new("u_progress", UniformType::_1f)],
        )?;
        let aero_peek_wireframe = renderer.compile_custom_pixel_shader(
            shaders::AERO_PEEK_WIREFRAME_PIXEL_SHADER,
            &[
                UniformName::new("u_origin", UniformType::_2f),
                UniformName::new("u_radius", UniformType::_1f),
                UniformName::new("u_title_h", UniformType::_1f),
                UniformName::new("u_bezel", UniformType::_1f),
                UniformName::new("u_has_ssd", UniformType::_1f),
            ],
        )?;
        let aero_frame_fallback = renderer.compile_custom_pixel_shader(
            shaders::AERO_FRAME_FALLBACK_PIXEL_SHADER,
            &[
                UniformName::new("u_origin", UniformType::_2f),
                UniformName::new("u_shadow_pad", UniformType::_1f),
                UniformName::new("u_focused", UniformType::_1f),
                UniformName::new("u_maximized", UniformType::_1f),
                UniformName::new("u_hover_glow", UniformType::_3f),
                UniformName::new("u_btn_state", UniformType::_4f),
                UniformName::new("u_radius", UniformType::_1f),
                UniformName::new("u_title_h", UniformType::_1f),
                UniformName::new("u_bezel", UniformType::_1f),
                UniformName::new("u_ext_margins", UniformType::_4f),
                UniformName::new("u_has_ssd", UniformType::_1f),
                UniformName::new("u_tint_rgb", UniformType::_3f),
                UniformName::new("u_glass_balances", UniformType::_4f),
                UniformName::new("u_draw_proc_caption", UniformType::_1f),
            ],
        )?;
        let aero_taskbar_fallback = renderer.compile_custom_pixel_shader(
            shaders::AERO_TASKBAR_FALLBACK_PIXEL_SHADER,
            &[
                UniformName::new("u_tint_rgb", UniformType::_3f),
                UniformName::new("u_glass_balances", UniformType::_4f),
                UniformName::new("u_maximized", UniformType::_1f),
                UniformName::new("u_draw_proc_orb", UniformType::_1f),
                UniformName::new("u_edge", UniformType::_1f),
                UniformName::new("u_opaque", UniformType::_1f),
            ],
        )?;

        let blur_gauss_sep = renderer.compile_custom_texture_shader(
            shaders::BLUR_GAUSS_SEP_TEX_SHADER,
            &[
                UniformName::new("u_texel_dir", UniformType::_2f),
                UniformName::new("u_radius_scale", UniformType::_1f),
            ],
        )?;
        let aero_glass_frame = renderer.compile_custom_texture_shader(
            shaders::AERO_GLASS_FRAME_TEX_SHADER,
            &[
                UniformName::new("u_uv_min", UniformType::_2f),
                UniformName::new("u_uv_size", UniformType::_2f),
                UniformName::new("u_total_size", UniformType::_2f),
                UniformName::new("u_origin", UniformType::_2f),
                UniformName::new("u_shadow_pad", UniformType::_1f),
                UniformName::new("u_focused", UniformType::_1f),
                UniformName::new("u_maximized", UniformType::_1f),
                UniformName::new("u_hover_glow", UniformType::_3f),
                UniformName::new("u_btn_state", UniformType::_4f),
                UniformName::new("u_radius", UniformType::_1f),
                UniformName::new("u_title_h", UniformType::_1f),
                UniformName::new("u_bezel", UniformType::_1f),
                UniformName::new("u_ext_margins", UniformType::_4f),
                UniformName::new("u_has_ssd", UniformType::_1f),
                UniformName::new("u_tint_rgb", UniformType::_3f),
                UniformName::new("u_afterglow_rgb", UniformType::_3f),
                UniformName::new("u_glass_balances", UniformType::_4f),
                UniformName::new("u_ext_refl", UniformType::_1f),
                UniformName::new("u_draw_proc_caption", UniformType::_1f),
                UniformName::new("u_draw_shadow", UniformType::_1f),
            ],
        )?;
        let aero_atlas_9slice = renderer.compile_custom_texture_shader(
            shaders::AERO_ATLAS_9SLICE_SHADER,
            &[
                UniformName::new("u_atlas_size", UniformType::_2f),
                UniformName::new("u_src_rect", UniformType::_4f),
                UniformName::new("u_dst_size", UniformType::_2f),
                UniformName::new("u_margins", UniformType::_4f),
                UniformName::new("u_opacity", UniformType::_1f),
            ],
        )?;
        let aero_reflection_overlay = renderer.compile_custom_texture_shader(
            shaders::AERO_REFLECTION_OVERLAY_SHADER,
            &[
                UniformName::new("u_frame_size", UniformType::_2f),
                UniformName::new("u_origin", UniformType::_2f),
                UniformName::new("u_refl_span", UniformType::_2f),
                UniformName::new("u_radius", UniformType::_1f),
                UniformName::new("u_title_h", UniformType::_1f),
                UniformName::new("u_bezel", UniformType::_1f),
                UniformName::new("u_ext_margins", UniformType::_4f),
                UniformName::new("u_has_cavity", UniformType::_1f),
                UniformName::new("u_refl_strength", UniformType::_1f),
            ],
        )?;
        let aero_taskbar = renderer.compile_custom_texture_shader(
            shaders::AERO_TASKBAR_TEX_SHADER,
            &[
                UniformName::new("u_uv_min", UniformType::_2f),
                UniformName::new("u_uv_size", UniformType::_2f),
                UniformName::new("u_bar_size", UniformType::_2f),
                UniformName::new("u_tint_rgb", UniformType::_3f),
                UniformName::new("u_glass_balances", UniformType::_4f),
                UniformName::new("u_maximized", UniformType::_1f),
                UniformName::new("u_draw_proc_orb", UniformType::_1f),
                UniformName::new("u_edge", UniformType::_1f),
            ],
        )?;
        let aero_glass_panel = renderer.compile_custom_texture_shader(
            shaders::AERO_GLASS_PANEL_TEX_SHADER,
            &[
                UniformName::new("u_uv_min", UniformType::_2f),
                UniformName::new("u_uv_size", UniformType::_2f),
                UniformName::new("u_total_size", UniformType::_2f),
                UniformName::new("u_origin", UniformType::_2f),
                UniformName::new("u_shadow_pad", UniformType::_1f),
                UniformName::new("u_radius", UniformType::_1f),
                UniformName::new("u_corner_radii", UniformType::_4f),
                UniformName::new("u_is_snap", UniformType::_1f),
                UniformName::new("u_tint_rgb", UniformType::_3f),
                UniformName::new("u_glass_balances", UniformType::_4f),
            ],
        )?;
        let window_anim_3d = renderer.compile_custom_texture_shader(
            shaders::WINDOW_ANIM_3D_TEX_SHADER,
            &[
                UniformName::new("u_tilt_x", UniformType::_1f),
                UniformName::new("u_scale", UniformType::_1f),
            ],
        )?;
        let flip3d_card = renderer.compile_custom_texture_shader(
            shaders::FLIP3D_TEX_SHADER,
            &[
                UniformName::new("u_tilt", UniformType::_1f),
                UniformName::new("u_selected", UniformType::_1f),
                UniformName::new("u_depth", UniformType::_1f),
                UniformName::new("u_uv_crop", UniformType::_4f),
            ],
        )?;

        Ok(Self {
            wallpaper,
            cursor,
            snap_ripple,
            aero_peek_wireframe,
            blur_gauss_sep,
            aero_glass_frame,
            aero_reflection_overlay,
            aero_atlas_9slice,
            aero_taskbar,
            aero_glass_panel,
            window_anim_3d,
            flip3d_card,
            aero_frame_fallback,
            aero_taskbar_fallback,
        })
    }
}

#[allow(clippy::too_many_arguments)]
pub(crate) fn push_blurred_glass_panel(
    elements: &mut Vec<AeroRenderElements>,
    renderer: &mut GlesRenderer,
    shaders: &AeroShaders,
    blur_tex: &GlesTexture,
    blur_tex_size: Size<i32, smithay::utils::Buffer>,
    out_size: Size<i32, smithay::utils::Logical>,
    panel_rect: Rectangle<i32, smithay::utils::Logical>,
    shadow_pad: i32,
    radius: f32,
    is_snap: bool,
    alpha: f32,
    glass_chroma: [f32; 3],
    glass_balances: [f32; 4],
    scale: f64,
) {
    push_blurred_glass_panel_ex(
        elements,
        renderer,
        shaders,
        blur_tex,
        blur_tex_size,
        out_size,
        panel_rect,
        shadow_pad,
        [radius; 4],
        if is_snap { 1.0 } else { 0.0 },
        alpha,
        glass_chroma,
        glass_balances,
        scale,
    );
}

#[allow(clippy::too_many_arguments)]
pub(crate) fn push_blurred_glass_panel_ex(
    elements: &mut Vec<AeroRenderElements>,
    renderer: &mut GlesRenderer,
    shaders: &AeroShaders,
    blur_tex: &GlesTexture,
    blur_tex_size: Size<i32, smithay::utils::Buffer>,
    out_size: Size<i32, smithay::utils::Logical>,
    panel_rect: Rectangle<i32, smithay::utils::Logical>,
    shadow_pad: i32,
    corner_radii: [f32; 4],
    panel_mode: f32,
    alpha: f32,
    glass_chroma: [f32; 3],
    glass_balances: [f32; 4],
    scale: f64,
) {
    let elem_rect = Rectangle::new(
        Point::from((panel_rect.loc.x - shadow_pad, panel_rect.loc.y - shadow_pad)),
        Size::from((
            panel_rect.size.w + shadow_pad * 2,
            panel_rect.size.h + shadow_pad * 2,
        )),
    );
    let bw = blur_tex_size.w as f64;
    let bh = blur_tex_size.h as f64;
    let src_rect = Rectangle::new(
        Point::from((
            elem_rect.loc.x as f64 * (bw / out_size.w.max(1) as f64),
            elem_rect.loc.y as f64 * (bh / out_size.h.max(1) as f64),
        )),
        Size::from((
            elem_rect.size.w as f64 * (bw / out_size.w.max(1) as f64),
            elem_rect.size.h as f64 * (bh / out_size.h.max(1) as f64),
        )),
    );
    let uv_min = [(src_rect.loc.x / bw) as f32, (src_rect.loc.y / bh) as f32];
    let uv_size = [(src_rect.size.w / bw) as f32, (src_rect.size.h / bh) as f32];

    let tex_buf = TextureBuffer::from_texture(renderer, blur_tex.clone(), 1, Transform::Normal, None);
    let tex_el = TextureRenderElement::from_texture_buffer(
        elem_rect.loc.to_f64().to_physical(scale),
        &tex_buf,
        Some(alpha),
        Some(src_rect),
        Some(elem_rect.size),
        Kind::Unspecified,
    );
    let max_r = corner_radii.iter().copied().fold(0.0f32, f32::max);
    elements.push(AeroRenderElements::TexShader(TextureShaderElement::new(
        tex_el,
        shaders.aero_glass_panel.clone(),
        vec![
            Uniform::new("u_uv_min", uv_min),
            Uniform::new("u_uv_size", uv_size),
            Uniform::new(
                "u_total_size",
                [elem_rect.size.w as f32, elem_rect.size.h as f32],
            ),
            Uniform::new("u_origin", [elem_rect.loc.x as f32, elem_rect.loc.y as f32]),
            Uniform::new("u_shadow_pad", shadow_pad as f32),
            Uniform::new("u_radius", max_r),
            Uniform::new("u_corner_radii", corner_radii),
            Uniform::new("u_is_snap", panel_mode),
            Uniform::new("u_tint_rgb", glass_chroma),
            Uniform::new("u_glass_balances", glass_balances),
        ],
    )));
}

#[allow(clippy::too_many_arguments)]
fn push_window_anim_3d_quad(
    elements: &mut Vec<AeroRenderElements>,
    renderer: &mut GlesRenderer,
    shaders: &AeroShaders,
    snap_tex: &GlesTexture,
    src_rect: Rectangle<f64, smithay::utils::Logical>,
    dst_rect: Rectangle<i32, smithay::utils::Logical>,
    tilt_x: f32,
    quad_scale: f32,
    alpha: f32,
    scale: f64,
) {
    let tbuf = TextureBuffer::from_texture(renderer, snap_tex.clone(), 1, Transform::Normal, None);
    let tex_el = TextureRenderElement::from_texture_buffer(
        dst_rect.loc.to_f64().to_physical(scale),
        &tbuf,
        Some(alpha.clamp(0.0, 1.0)),
        Some(src_rect),
        Some(dst_rect.size),
        Kind::Unspecified,
    );
    elements.push(AeroRenderElements::TexShader(TextureShaderElement::new(
        tex_el,
        shaders.window_anim_3d.clone(),
        vec![
            Uniform::new("u_tilt_x", tilt_x),
            Uniform::new("u_scale", quad_scale),
        ],
    )));
}

#[allow(clippy::too_many_arguments)]
fn push_dwm_atlas_sprite(
    elements: &mut Vec<AeroRenderElements>,
    renderer: &mut GlesRenderer,
    shaders: &AeroShaders,
    atlas_tex: &GlesTexture,
    atlas_sz: Size<i32, smithay::utils::Buffer>,
    src_rect: [f32; 4],
    margins: [f32; 4],
    dst_rect: Rectangle<i32, smithay::utils::Logical>,
    opacity: f32,
    scale: f64,
) {
    if dst_rect.size.w <= 0 || dst_rect.size.h <= 0 || opacity <= 0.004 {
        return;
    }
    let abuf = TextureBuffer::from_texture(renderer, atlas_tex.clone(), 1, Transform::Normal, None);
    let tex_el = TextureRenderElement::from_texture_buffer(
        dst_rect.loc.to_f64().to_physical(scale),
        &abuf,
        Some(1.0),
        Some(Rectangle::from_size(Size::from((atlas_sz.w as f64, atlas_sz.h as f64)))),
        Some(dst_rect.size),
        Kind::Unspecified,
    );
    elements.push(AeroRenderElements::TexShader(TextureShaderElement::new(
        tex_el,
        shaders.aero_atlas_9slice.clone(),
        vec![
            Uniform::new("u_atlas_size", [atlas_sz.w as f32, atlas_sz.h as f32]),
            Uniform::new("u_src_rect", src_rect),
            Uniform::new("u_dst_size", [dst_rect.size.w as f32, dst_rect.size.h as f32]),
            Uniform::new("u_margins", margins),
            Uniform::new("u_opacity", opacity.clamp(0.0, 1.0)),
        ],
    )));
}

/// Render authentic Win7 `STREAM/971` caption buttons (Normal/Hover/Pressed/Disabled + single-Close
/// dialog capsule), 125% DPI crisp glyphs (`p=13, 22, 26, 30`), and outer radial hover bloom glows
/// (`p=11, 16`) directly from the shared `dwm_atlas.png` GPU texture (front-to-back order).
#[allow(clippy::too_many_arguments)]
fn push_dwm_atlas_caption_cluster(
    elements: &mut Vec<AeroRenderElements>,
    renderer: &mut GlesRenderer,
    shaders: &AeroShaders,
    skin_cache: &AeroSkinCache,
    frame_rect: Rectangle<i32, smithay::utils::Logical>,
    is_focused: bool,
    is_max: bool,
    hover_glow: [f32; 3],
    btn_state: [f32; 4],
    win_alpha: f32,
    scale: f64,
) {
    let Some((ref atlas_tex, atlas_sz)) = skin_cache.dwm_atlas_tex else {
        return;
    };
    let manifest = &skin_cache.dwm_atlas_manifest;

    let right_inset = if is_max { 6 } else { CAPTION_RIGHT_INSET };
    let close_x1 = frame_rect.loc.x + frame_rect.size.w - right_inset;
    let close_x0 = close_x1 - CAPTION_CLOSE_W;
    let max_x0 = close_x0 - CAPTION_MAX_W;
    let min_x0 = max_x0 - CAPTION_MIN_W;
    let btn_y = frame_rect.loc.y + if is_max { 0 } else { 1 };
    let btn_h = if is_max { 20 } else { 24 };

    let en_min = btn_state[1] > 0.5;
    let en_max = btn_state[2] > 0.5;
    let en_cls = btn_state[3] > 0.5;
    let lone_close = !en_min && !en_max;
    let pressed = btn_state[0].round() as i32; // 1=min, 2=max, 3=close

    let btn_specs: Vec<(usize, u32, u32, Rectangle<i32, smithay::utils::Logical>, bool)> = if lone_close {
        let part_bg = if is_focused { 9 } else { 10 }; // caption_btn_close_lone_active / inactive
        vec![(
            2,
            part_bg,
            13, // glyph_close_120 (125% DPI)
            Rectangle::new(Point::from((close_x0, btn_y)), Size::from((CAPTION_CLOSE_W, btn_h))),
            en_cls,
        )]
    } else {
        let p_min = if is_focused { 3 } else { 4 };
        let p_mid = if is_focused { 5 } else { 6 };
        let p_cls = if is_focused { 7 } else { 8 };
        let g_max = if is_max { 30 } else { 22 }; // glyph_restore_120 vs glyph_max_120
        vec![
            (
                2,
                p_cls,
                13,
                Rectangle::new(Point::from((close_x0, btn_y)), Size::from((CAPTION_CLOSE_W, btn_h))),
                en_cls,
            ),
            (
                1,
                p_mid,
                g_max,
                Rectangle::new(Point::from((max_x0, btn_y)), Size::from((CAPTION_MAX_W, btn_h))),
                en_max,
            ),
            (
                0,
                p_min,
                26, // glyph_min_120
                Rectangle::new(Point::from((min_x0, btn_y)), Size::from((CAPTION_MIN_W, btn_h))),
                en_min,
            ),
        ]
    };

    // Front-to-back Layer 1: Crisp 125% DPI 17x17 Glyphs on top of buttons
    for &(idx, _bg_part, glyph_part, rect, enabled) in &btn_specs {
        let is_pressed = enabled && pressed == (idx as i32 + 1);
        let hov = if enabled { hover_glow[idx].clamp(0.0, 1.0) } else { 0.0 };
        let glyph_state = if !enabled {
            3
        } else if is_pressed {
            2
        } else if hov > 0.35 {
            1
        } else {
            0
        };
        if let Some((src, _)) = manifest.part_state_rect(glyph_part, glyph_state) {
            let gw = src[2].round() as i32;
            let gh = src[3].round() as i32;
            let shift = if is_pressed { 1 } else { 0 };
            let gx = rect.loc.x + (rect.size.w - gw) / 2 + shift;
            let gy = rect.loc.y + (rect.size.h - gh) / 2 + shift;
            let g_op = if enabled {
                win_alpha * if is_focused || hov > 0.2 { 1.0 } else { 0.78 }
            } else {
                win_alpha * 0.45
            };
            push_dwm_atlas_sprite(
                elements,
                renderer,
                shaders,
                atlas_tex,
                atlas_sz,
                src,
                [0.0; 4],
                Rectangle::new(Point::from((gx, gy)), Size::from((gw, gh))),
                g_op,
                scale,
            );
        }
    }

    // Front-to-back Layer 2: 9-Slice Caption Button Capsules (smooth hover cross-fade!)
    for &(idx, bg_part, _glyph_part, rect, enabled) in &btn_specs {
        let is_pressed = enabled && pressed == (idx as i32 + 1);
        let hov = if enabled { hover_glow[idx].clamp(0.0, 1.0) } else { 0.0 };
        if !enabled {
            if let Some((src, sm)) = manifest.part_state_rect(bg_part, 3) {
                push_dwm_atlas_sprite(elements, renderer, shaders, atlas_tex, atlas_sz, src, sm, rect, win_alpha, scale);
            }
        } else if is_pressed {
            if let Some((src, sm)) = manifest.part_state_rect(bg_part, 2) {
                push_dwm_atlas_sprite(elements, renderer, shaders, atlas_tex, atlas_sz, src, sm, rect, win_alpha, scale);
            }
        } else {
            if hov > 0.01 {
                if let Some((src_h, sm_h)) = manifest.part_state_rect(bg_part, 1) {
                    push_dwm_atlas_sprite(
                        elements,
                        renderer,
                        shaders,
                        atlas_tex,
                        atlas_sz,
                        src_h,
                        sm_h,
                        rect,
                        win_alpha * hov,
                        scale,
                    );
                }
            }
            if hov < 0.99 {
                if let Some((src_n, sm_n)) = manifest.part_state_rect(bg_part, 0) {
                    push_dwm_atlas_sprite(
                        elements,
                        renderer,
                        shaders,
                        atlas_tex,
                        atlas_sz,
                        src_n,
                        sm_n,
                        rect,
                        win_alpha,
                        scale,
                    );
                }
            }
        }
    }

    // Front-to-back Layer 3: Un-clipped Outer Radial Hover Bloom Glows (`p=11` Close, `p=16` Min/Max)
    for &(idx, _, _, rect, enabled) in &btn_specs {
        if !enabled {
            continue;
        }
        let hov = hover_glow[idx].clamp(0.0, 1.0);
        if hov <= 0.01 {
            continue;
        }
        let glow_part = if idx == 2 { 11 } else { 16 };
        if let Some((src, sm)) = manifest.part_state_rect(glow_part, 0) {
            let glow_rect = Rectangle::new(
                Point::from((rect.loc.x - 10, rect.loc.y - 6)),
                Size::from((rect.size.w + 20, rect.size.h + 16)),
            );
            push_dwm_atlas_sprite(
                elements,
                renderer,
                shaders,
                atlas_tex,
                atlas_sz,
                src,
                sm,
                glow_rect,
                win_alpha * hov * 0.92,
                scale,
            );
        }
    }

    // Front-to-back Layer 4: Authentic Top Frame Specular Bevel (`p=57` restored, `p=2` maximized)
    if frame_rect.size.w > 96 {
        let bevel_state = if is_focused { 0 } else { 1 };
        let (part_id, bh, op) = if is_max {
            (2, 22, if is_focused { 0.45 } else { 0.25 })
        } else {
            (57, 16, if is_focused { 0.42 } else { 0.22 })
        };
        if let Some((src, sm)) = manifest.part_state_rect(part_id, bevel_state) {
            let bevel_rect = Rectangle::new(
                Point::from((frame_rect.loc.x + 1, frame_rect.loc.y + if is_max { 0 } else { 1 })),
                Size::from((frame_rect.size.w - 2, bh)),
            );
            push_dwm_atlas_sprite(
                elements,
                renderer,
                shaders,
                atlas_tex,
                atlas_sz,
                src,
                sm,
                bevel_rect,
                win_alpha * op,
                scale,
            );
        }
    }

    // Front-to-back Layer 5: `STREAM/971` p=42 top bevel border & p=1 9-slice side/bottom frame bevel
    if !is_max && frame_rect.size.w > 48 && frame_rect.size.h > 48 {
        let bevel_state = if is_focused { 0 } else { 1 };
        if let Some((src, sm)) = manifest.part_state_rect(42, bevel_state) {
            let top_bevel = Rectangle::new(
                Point::from((frame_rect.loc.x, frame_rect.loc.y)),
                Size::from((frame_rect.size.w, 18.min(frame_rect.size.h))),
            );
            push_dwm_atlas_sprite(
                elements,
                renderer,
                shaders,
                atlas_tex,
                atlas_sz,
                src,
                sm,
                top_bevel,
                win_alpha * if is_focused { 0.34 } else { 0.18 },
                scale,
            );
        }
        if let Some((src, sm)) = manifest.part_state_rect(1, 0) {
            let bezel_w = AERO_BEZEL_PX.min(frame_rect.size.w / 3);
            let side_h = (frame_rect.size.h - AERO_TITLEBAR_H_PX).max(1);
            let left_strip = Rectangle::new(
                Point::from((frame_rect.loc.x, frame_rect.loc.y + AERO_TITLEBAR_H_PX)),
                Size::from((bezel_w, side_h)),
            );
            let right_strip = Rectangle::new(
                Point::from((frame_rect.loc.x + frame_rect.size.w - bezel_w, frame_rect.loc.y + AERO_TITLEBAR_H_PX)),
                Size::from((bezel_w, side_h)),
            );
            let op = win_alpha * if is_focused { 0.28 } else { 0.16 };
            push_dwm_atlas_sprite(elements, renderer, shaders, atlas_tex, atlas_sz, src, sm, left_strip, op, scale);
            push_dwm_atlas_sprite(elements, renderer, shaders, atlas_tex, atlas_sz, src, sm, right_strip, op, scale);
        }
    }
}

/// Push `STREAM/971` p=34 9-slice outer drop shadow BEHIND a restored glass window frame.
/// Returns `true` when the atlas shadow was drawn (so analytic shader shadow should be suppressed).
#[allow(clippy::too_many_arguments)]
fn push_dwm_atlas_shadow(
    elements: &mut Vec<AeroRenderElements>,
    renderer: &mut GlesRenderer,
    shaders: &AeroShaders,
    skin_cache: &AeroSkinCache,
    frame_rect: Rectangle<i32, smithay::utils::Logical>,
    is_focused: bool,
    win_alpha: f32,
    scale: f64,
) -> bool {
    let Some((ref atlas_tex, atlas_sz)) = skin_cache.dwm_atlas_tex else {
        return false;
    };
    let state_idx = if is_focused { 0 } else { 1 };
    let Some((src, sm)) = skin_cache.dwm_atlas_manifest.part_state_rect(34, state_idx) else {
        return false;
    };
    let (pad_x, pad_top, pad_bot) = if is_focused {
        (AERO_SHADOW_PAD_ACTIVE_PX, 18, AERO_SHADOW_PAD_ACTIVE_PX + 4)
    } else {
        (AERO_SHADOW_PAD_BACKDROP_PX, 10, AERO_SHADOW_PAD_BACKDROP_PX + 4)
    };
    let sh_rect = Rectangle::new(
        Point::from((frame_rect.loc.x - pad_x, frame_rect.loc.y - pad_top)),
        Size::from((frame_rect.size.w + pad_x * 2, frame_rect.size.h + pad_top + pad_bot)),
    );
    push_dwm_atlas_sprite(
        elements,
        renderer,
        shaders,
        atlas_tex,
        atlas_sz,
        src,
        sm,
        sh_rect,
        win_alpha * if is_focused { 0.90 } else { 0.62 },
        scale,
    );
    true
}

fn push_wallpaper_element(
    elements: &mut Vec<AeroRenderElements>,
    renderer: &mut GlesRenderer,
    shaders: &AeroShaders,
    wallpaper_tex: Option<&GlesTexture>,
    out_size: Size<i32, smithay::utils::Logical>,
    scale: f64,
) {
    if let Some(wp_tex) = wallpaper_tex {
        let tex_buf = TextureBuffer::from_texture(renderer, wp_tex.clone(), 1, Transform::Normal, None);
        let src = Rectangle::from_size(Size::from((out_size.w as f64, out_size.h as f64)));
        let el = TextureRenderElement::from_texture_buffer(
            Point::from((0.0, 0.0)).to_physical(scale),
            &tex_buf,
            Some(1.0),
            Some(src),
            Some(out_size),
            Kind::Unspecified,
        );
        elements.push(AeroRenderElements::Texture(el));
    } else {
        let bg_area = Rectangle::new(Point::from((0, 0)), out_size);
        elements.push(AeroRenderElements::Shader(PixelShaderElement::new(
            shaders.wallpaper.clone(),
            bg_area,
            Some(vec![bg_area]),
            1.0,
            vec![],
            Kind::Unspecified,
        )));
    }
}

/// Build the full front-to-back render list for a given output, plus a boolean indicating
/// whether the frame is eligible for zero-copy hardware Fullscreen Direct Scanout (Track C3).
#[allow(clippy::too_many_arguments)]
pub fn build_frame_elements(
    state: &mut Aero7DwmState,
    renderer: &mut GlesRenderer,
    output: &Output,
    shaders: &AeroShaders,
    blur_pipeline: &mut AeroBlurPipeline,
    title_cache: &mut TitleTextCache,
    shell_caches: &mut ShellRenderCaches,
    wallpaper_cache: &mut WallpaperCache,
    desktop_icons_cache: &mut DesktopIconsCache,
    cursor_cache: &mut CursorRenderCache,
    skin_cache: &mut AeroSkinCache,
    draw_software_cursor: bool,
    enable_fbo_blur: bool,
) -> (Vec<AeroRenderElements>, bool) {
    let out_geo = state
        .space
        .output_geometry(output)
        .unwrap_or_else(|| Rectangle::from_size(Size::from((1600, 960))));
    let scale = output.current_scale().fractional_scale();
    let now = Instant::now();
    let elapsed_ms = state.start_time.elapsed().as_millis() as u64;
    let (glass_chroma, glass_balances) = state.shell.settings.win7_glass_uniforms();
    let afterglow_rgb = state.shell.settings.win7_afterglow_rgb();

    skin_cache.ensure_loaded(renderer);
    let has_dwm_atlas = skin_cache.dwm_atlas_tex.is_some();

    let mut elements: Vec<AeroRenderElements> = Vec::with_capacity(96);

    // 0. Exclusive `ext-session-lock-v1` Lock Screen Mode (zero normal windows or shell leaked!)
    if state.session_lock.is_locked() {
        if draw_software_cursor {
            push_cursor_elements(
                &mut elements,
                renderer,
                cursor_cache,
                &state.cursor_status,
                None,
                state.pointer_location,
                out_geo.loc,
                scale,
                &state.shell.settings.cursor_theme,
                state.shell.settings.cursor_size,
                elapsed_ms,
            );
        }
        if let Some(lock_surf) = state
            .session_lock
            .surface_for_output(&output.name())
            .or_else(|| state.session_lock.first_surface())
        {
            let lock_elems: Vec<WaylandSurfaceRenderElement<GlesRenderer>> =
                render_elements_from_surface_tree(
                    renderer,
                    lock_surf.wl_surface(),
                    Point::from((0, 0)),
                    scale,
                    1.0,
                    Kind::Unspecified,
                );
            for el in lock_elems {
                elements.push(AeroRenderElements::Surface(el));
            }
        }
        let wp_tex = wallpaper_cache
            .get_or_load(
                renderer,
                state.shell.settings.wallpaper_path.as_deref(),
                out_geo.size,
                state.shell.settings.wallpaper_fit,
            )
            .cloned();
        push_wallpaper_element(&mut elements, renderer, shaders, wp_tex.as_ref(), out_geo.size, scale);
        return (elements, false);
    }

    // 0b. Track C3: Unoccluded Fullscreen Direct Scanout Fast-Path (skips blur FBO + desktop + Superbar!)
    if let Some(fs_win) = state.direct_scanout_candidate_for_output(output) {
        let cursor_recently_moved = state.last_pointer_move.elapsed().as_millis() < 2500;
        let cursor_hidden = matches!(state.cursor_status, smithay::input::pointer::CursorImageStatus::Hidden);
        if draw_software_cursor && cursor_recently_moved && !cursor_hidden {
            push_cursor_elements(
                &mut elements,
                renderer,
                cursor_cache,
                &state.cursor_status,
                None,
                state.pointer_location,
                out_geo.loc,
                scale,
                &state.shell.settings.cursor_theme,
                state.shell.settings.cursor_size,
                elapsed_ms,
            );
        }
        let bbox = fs_win.geometry();
        let origin = Point::from((-bbox.loc.x, -bbox.loc.y));
        if let Some(wl_surf) = Aero7DwmState::window_wl_surface(&fs_win) {
            let fs_elems: Vec<WaylandSurfaceRenderElement<GlesRenderer>> =
                render_elements_from_surface_tree(
                    renderer,
                    &wl_surf,
                    origin.to_physical_precise_round(scale),
                    scale,
                    1.0,
                    Kind::Unspecified,
                );
            for el in fs_elems {
                elements.push(AeroRenderElements::Surface(el));
            }
        }
        return (elements, !cursor_recently_moved || cursor_hidden || !draw_software_cursor);
    }

    let wallpaper_tex = wallpaper_cache
        .get_or_load(
            renderer,
            state.shell.settings.wallpaper_path.as_deref(),
            out_geo.size,
            state.shell.settings.wallpaper_fit,
        )
        .cloned();

    // Keep desktop icon work-area bounds synchronized with active taskbar edge (Top/Bottom/Left/Right)
    let work_area = state
        .shell
        .superbar
        .work_area_rect(out_geo.size, &state.shell.settings);
    state.shell.desktop.sync_work_area(work_area);

    // Render desktop icons overlay ONCE so it can be composited BOTH into `scene_tex` (for frosted glass blur!)
    // AND onto the final desktop layer above the wallpaper.
    let desktop_icons_buf = desktop_icons_cache
        .render_overlay(&state.shell.desktop, out_geo.size)
        .cloned();

    let effective_blur = enable_fbo_blur
        && state.shell.settings.enable_blur
        && state.shell.settings.glass_transparency;
    let blur_dirty = state.damage.is_blur_dirty(state.has_active_animations());
    let prepared_blurs = if effective_blur {
        match blur_pipeline.prepare_frame(
            state,
            renderer,
            output,
            shaders,
            title_cache,
            skin_cache,
            wallpaper_tex.as_ref(),
            desktop_icons_buf.as_ref(),
            blur_dirty,
        ) {
            Ok(b) => Some(b),
            Err(err) => {
                if state.frame_count < 3 {
                    tracing::warn!(?err, "AeroBlurPipeline::prepare_frame error");
                }
                None
            }
        }
    } else {
        blur_pipeline.prune_active_outputs_from_space(&state.space, &output.name());
        blur_pipeline.capture_needed_thumbnails(state, renderer, shaders, title_cache, skin_cache);
        None
    };

    // 1. Topmost: Real XCursor (including animated multi-frame wait rings) / Client Surface / SSD Resize Cursor
    if draw_software_cursor {
        push_cursor_elements(
            &mut elements,
            renderer,
            cursor_cache,
            &state.cursor_status,
            state.compositor_cursor_override,
            state.pointer_location,
            out_geo.loc,
            scale,
            &state.shell.settings.cursor_theme,
            state.shell.settings.cursor_size,
            elapsed_ms,
        );
    }
    if let Some(ref dnd_surf) = state.dnd_icon {
        let dnd_loc = Point::from((
            state.pointer_location.x.round() as i32 - out_geo.loc.x + 14,
            state.pointer_location.y.round() as i32 - out_geo.loc.y + 14,
        ));
        let dnd_elems: Vec<WaylandSurfaceRenderElement<GlesRenderer>> =
            render_elements_from_surface_tree(
                renderer,
                dnd_surf,
                dnd_loc.to_physical_precise_round(scale),
                scale,
                0.90,
                Kind::Unspecified,
            );
        for el in dnd_elems {
            elements.push(AeroRenderElements::Surface(el));
        }
    }

    // 1b. Track C1: Chinese IME `zwp_input_popup_surface_v2` cursor-following candidate popups
    for ime_popup in &state.ime_popups {
        if !ime_popup.alive() {
            continue;
        }
        let parent_loc = ime_popup
            .get_parent()
            .map(|p| p.location.loc)
            .unwrap_or_else(|| Point::from((0, 0)));
        let raw_loc = parent_loc + ime_popup.location();
        let clamped_loc = Point::from((
            (raw_loc.x - out_geo.loc.x).clamp(8, (out_geo.size.w - 120).max(8)),
            (raw_loc.y - out_geo.loc.y).clamp(8, (out_geo.size.h - 90).max(8)),
        ));
        let ime_elems: Vec<WaylandSurfaceRenderElement<GlesRenderer>> =
            render_elements_from_surface_tree(
                renderer,
                ime_popup.wl_surface(),
                clamped_loc.to_physical_precise_round(scale),
                scale,
                1.0,
                Kind::Unspecified,
            );
        for el in ime_elems {
            elements.push(AeroRenderElements::Surface(el));
        }
    }

    // 2. External `wlr-layer-shell` Overlay/Top surfaces
    {
        let layer_map = layer_map_for_output(output);
        for layer_surf in layer_map.layers_on(Layer::Overlay).chain(layer_map.layers_on(Layer::Top)) {
            if let Some(geo) = layer_map.layer_geometry(layer_surf) {
                let elems: Vec<WaylandSurfaceRenderElement<GlesRenderer>> = layer_surf.render_elements(
                    renderer,
                    geo.loc.to_physical_precise_round(scale),
                    scale.into(),
                    1.0,
                );
                for el in elems {
                    elements.push(AeroRenderElements::Surface(el));
                }
            }
        }
    }

    // 3. Topmost Modular Scheme I Beta Shell Overlays (WGestures, Menus, Toasts, Flyouts, Win+P, Alt+Tab, Start Menu, Peek)
    //    Always sit ABOVE both fullscreen windows and the Superbar!
    push_beta_shell_overlays(
        &mut elements,
        state,
        renderer,
        shaders,
        prepared_blurs.as_ref(),
        blur_pipeline,
        shell_caches,
        out_geo.size,
        scale,
    );

    // 4. TRUE HARDWARE 3D PERSPECTIVE FLIP 3D (`Super+Tab` / `Super+Ctrl+Tab` — DWM2-25 continuous arc + Desktop card)
    if state.flip3d.is_visible() {
        let all_wins = state.switchable_windows_mru();
        let n = all_wins.len();
        if n > 0 {
            let deck_len = n + 1; // N live windows + 1 live Desktop 3D card at back of stack
            let deck_f = deck_len as f32;
            let tilt = anim::ease_out_cubic(state.flip3d.open_progress);
            let card_w = ((out_geo.size.w as f32) * 0.44).round() as i32;
            let card_h = ((out_geo.size.h as f32) * 0.50).round() as i32;

            // Compute continuous modular depth for every card driven by `state.flip3d.visual_idx`
            // and sort front-to-back (depth 0.0 drawn first in Smithay front-to-back element list).
            let mut slots: Vec<(usize, f32)> = (0..deck_len)
                .map(|slot_idx| {
                    let raw = (slot_idx as f32 - state.flip3d.visual_idx).rem_euclid(deck_f);
                    // Cards wrapping just past front (`raw > deck_f - 0.85`) smoothly sweep forward out of camera
                    let depth = if raw > deck_f - 0.85 { raw - deck_f } else { raw };
                    (slot_idx, depth)
                })
                .collect();
            slots.sort_by(|a, b| a.1.partial_cmp(&b.1).unwrap_or(std::cmp::Ordering::Equal));

            for (slot_idx, depth_f) in slots {
                let is_desktop_card = slot_idx == n;
                let norm_depth = (depth_f.max(0.0) / deck_f).clamp(0.0, 1.0);
                let front_exit_alpha = if depth_f < 0.0 {
                    (1.0 + depth_f * 1.4).clamp(0.0, 1.0)
                } else {
                    1.0
                };
                if front_exit_alpha < 0.02 {
                    continue;
                }
                let scale_d = (1.0 - depth_f * 0.10).clamp(0.55, 1.12);
                let cw = (((card_w as f32) * scale_d).round() as i32).max(1);
                let ch = (((card_h as f32) * scale_d).round() as i32).max(1);
                let base_x = (out_geo.size.w as f32 * 0.46) - depth_f * (out_geo.size.w as f32 * 0.115);
                let base_y = (out_geo.size.h as f32 * 0.25) - depth_f * (out_geo.size.h as f32 * 0.045);
                let card_loc = Point::from((base_x.round() as i32, base_y.round() as i32));
                let is_front = depth_f.abs() < 0.45;
                let card_alpha = tilt * front_exit_alpha;

                let (title_text, app_icon_opt) = if is_desktop_card {
                    (crate::shell::i18n::t(state.shell.settings.language, "alttab.desktop").to_string(), Some("user-desktop".to_string()))
                } else {
                    let win = &all_wins[slot_idx];
                    (state.window_title(win), Some(state.window_app_id(win)))
                };
                if let Some(title_buf) = title_cache.get_or_render_with_icon(
                    &title_text,
                    app_icon_opt.as_deref(),
                    cw - 32,
                    is_front,
                ) {
                    if let Ok(t_el) = MemoryRenderBufferRenderElement::from_buffer(
                        renderer,
                        Point::from((card_loc.x + 12, card_loc.y - 30)).to_f64().to_physical(scale),
                        title_buf,
                        Some(card_alpha),
                        None,
                        None,
                        Kind::Unspecified,
                    ) {
                        elements.push(AeroRenderElements::Title(t_el));
                    }
                }
                let card_tex_and_crop = if is_desktop_card {
                    wallpaper_tex.as_ref().map(|wt| {
                        (
                            wt.clone(),
                            Rectangle::from_size(Size::from((out_geo.size.w as f64, out_geo.size.h as f64))),
                            [0.0f32, 0.0, 1.0, 1.0],
                        )
                    })
                } else {
                    Aero7DwmState::window_key(&all_wins[slot_idx]).and_then(|k| {
                        let (t, sr, dims) = blur_pipeline.thumbnail_info_for(&k)?;
                        let crop = compute_live_window_uv_crop(state, &k, sr, dims);
                        let full = Rectangle::from_size(Size::from((dims.w as f64, dims.h as f64)));
                        Some((t.clone(), full, crop))
                    })
                };
                if let Some((thumb_tex, src_rect, uv_crop)) = card_tex_and_crop {
                    let tbuf = TextureBuffer::from_texture(renderer, thumb_tex, 1, Transform::Normal, None);
                    let tex_el = TextureRenderElement::from_texture_buffer(
                        card_loc.to_f64().to_physical(scale),
                        &tbuf,
                        Some(card_alpha),
                        Some(src_rect),
                        Some(Size::from((cw, ch))),
                        Kind::Unspecified,
                    );
                    elements.push(AeroRenderElements::TexShader(TextureShaderElement::new(
                        tex_el,
                        shaders.flip3d_card.clone(),
                        vec![
                            Uniform::new("u_tilt", tilt),
                            Uniform::new("u_selected", if is_front { 1.0f32 } else { 0.0f32 }),
                            Uniform::new("u_depth", norm_depth),
                            Uniform::new("u_uv_crop", uv_crop),
                        ],
                    )));
                    // `STREAM/971` p=69 Flip 3D glass card border frame overlay when atlas is loaded
                    if let Some((ref atlas_tex, atlas_sz)) = skin_cache.dwm_atlas_tex {
                        let p69_state = if is_front { 0 } else { 1 };
                        if let Some((src69, _)) = skin_cache.dwm_atlas_manifest.part_state_rect(69, p69_state) {
                            push_dwm_atlas_sprite(
                                &mut elements,
                                renderer,
                                shaders,
                                atlas_tex,
                                atlas_sz,
                                src69,
                                [14.0, 14.0, 14.0, 14.0],
                                Rectangle::new(card_loc, Size::from((cw, ch))),
                                card_alpha * if is_front { 0.42 } else { 0.24 },
                                scale,
                            );
                        }
                    }
                }
            }
            push_superbar_elements(
                &mut elements,
                state,
                renderer,
                shaders,
                prepared_blurs.as_ref(),
                shell_caches,
                skin_cache,
                out_geo.size,
                scale,
            );
            push_wallpaper_element(&mut elements, renderer, shaders, wallpaper_tex.as_ref(), out_geo.size, scale);
            return (elements, false);
        }
    }

    // 4-FS. Win32 `win32k` Fullscreen-Above-Taskbar Layer:
    // When an active focused window is fullscreen (and direct scanout is disabled e.g. by Start Menu/Toasts/IME),
    // render the fullscreen window ABOVE the 50px Superbar (still below Start Menu/Alt+Tab/Win+P/IME/Toasts)!
    let peek_wireframe_active = state.shell.keyboard_peek_active
        || state.shell.superbar.show_desktop_peek_active
        || state.shell.superbar.peek_wireframe_window.is_some();
    let peek_target = state.shell.superbar.peek_wireframe_window.clone();
    let focused_key = state.focused_window_key();
    let windows: Vec<_> = state.space.elements().cloned().collect();
    let mut rendered_above_bar_keys: Vec<crate::wm::AeroWindowKey> = Vec::new();

    if !peek_wireframe_active {
        if let Some(ref fkey) = focused_key {
            let focused_is_fs = state
                .window_meta
                .get(fkey)
                .map(|m| m.fullscreen && !m.minimized)
                .unwrap_or(false);
            if focused_is_fs {
                for win in windows.iter().rev() {
                    let Some(wk) = Aero7DwmState::window_key(win) else {
                        continue;
                    };
                    if &wk != fkey {
                        continue;
                    }
                    let Some(loc) = state.space.element_location(win) else {
                        continue;
                    };
                    let bbox = win.geometry();
                    let fs_rect = Rectangle::new(loc, bbox.size);
                    if !rect_intersects_output(fs_rect, out_geo) {
                        continue;
                    }
                    let local_loc = loc - out_geo.loc;
                    let render_origin = local_loc - bbox.loc;
                    let win_elems: Vec<WaylandSurfaceRenderElement<GlesRenderer>> = win.render_elements(
                        renderer,
                        render_origin.to_physical_precise_round(scale),
                        scale.into(),
                        1.0,
                    );
                    for el in win_elems {
                        elements.push(AeroRenderElements::Surface(el));
                    }
                    rendered_above_bar_keys.push(wk);
                }
            }
        }
    }

    // 4-Bar. Win7 Superbar + 3-State Start Orb (sits BELOW active fullscreen windows, ABOVE normal windows!)
    push_superbar_elements(
        &mut elements,
        state,
        renderer,
        shaders,
        prepared_blurs.as_ref(),
        shell_caches,
        skin_cache,
        out_geo.size,
        scale,
    );

    // 4a. Aero Snap Expanding Crystal Water Ripples (320ms, output-local)
    for ripple in &state.snap_ripples {
        if let Some(prog) = ripple.progress(now) {
            let sz = 188;
            let global_rect = Rectangle::new(
                Point::from((ripple.center.x - sz / 2, ripple.center.y - sz / 2)),
                Size::from((sz, sz)),
            );
            if !rect_intersects_output(global_rect, out_geo) {
                continue;
            }
            let rect = translate_rect_to_output(global_rect, out_geo.loc);
            elements.push(AeroRenderElements::Shader(PixelShaderElement::new(
                shaders.snap_ripple.clone(),
                rect,
                None,
                0.95,
                vec![Uniform::new("u_progress", prog)],
                Kind::Unspecified,
            )));
        }
    }

    // 4b. Aero Snap Translucent Glass Preview Overlay (DWM2-19: smooth 170ms expansion from cursor edge hit!)
    if let Some(snap_zone) = state.snap_preview {
        let snap_out = state.output_geometry_at(state.pointer_location);
        if snap_out.loc == out_geo.loc {
            let target_rect = snap_zone.preview_rect(out_geo.size);
            let prog = anim::ease_out_cubic(state.snap_preview_progress.clamp(0.05, 1.0));
            let lerp_i = |a: i32, b: i32| (a as f32 + (b - a) as f32 * prog).round() as i32;
            let ox = (state.snap_preview_origin.x - out_geo.loc.x).clamp(0, out_geo.size.w);
            let oy = (state.snap_preview_origin.y - out_geo.loc.y).clamp(0, out_geo.size.h);
            let prect = Rectangle::new(
                Point::from((lerp_i(ox - 32, target_rect.loc.x), lerp_i(oy - 24, target_rect.loc.y))),
                Size::from((lerp_i(64, target_rect.size.w).max(64), lerp_i(48, target_rect.size.h).max(48))),
            );
            if let Some(ref blurs) = prepared_blurs {
                push_blurred_glass_panel(
                    &mut elements,
                    renderer,
                    shaders,
                    &blurs.taskbar_blur,
                    blurs.blur_tex_size,
                    out_geo.size,
                    prect,
                    10,
                    8.0,
                    true,
                    0.92 * prog,
                    glass_chroma,
                    glass_balances,
                    scale,
                );
            } else {
                // OpaqueBlend / non-FBO fallback: translucent outlined Win7 Snap preview rectangle!
                let snap_pad = 10;
                let elem_rect = Rectangle::new(
                    Point::from((prect.loc.x - snap_pad, prect.loc.y - snap_pad)),
                    Size::from((prect.size.w + snap_pad * 2, prect.size.h + snap_pad * 2)),
                );
                elements.push(AeroRenderElements::Shader(PixelShaderElement::new(
                    shaders.aero_frame_fallback.clone(),
                    elem_rect,
                    None,
                    0.46 * prog,
                    vec![
                        Uniform::new("u_origin", [elem_rect.loc.x as f32, elem_rect.loc.y as f32]),
                        Uniform::new("u_shadow_pad", snap_pad as f32),
                        Uniform::new("u_focused", 1.0f32),
                        Uniform::new("u_maximized", 0.0f32),
                        Uniform::new("u_hover_glow", [0.0f32; 3]),
                        Uniform::new("u_btn_state", [0.0f32, 1.0, 1.0, 1.0]),
                        Uniform::new("u_radius", 8.0f32),
                        Uniform::new("u_title_h", prect.size.h as f32),
                        Uniform::new("u_bezel", 0.0f32),
                        Uniform::new("u_ext_margins", [0.0f32; 4]),
                        Uniform::new("u_has_ssd", 0.0f32),
                        Uniform::new("u_tint_rgb", glass_chroma),
                        Uniform::new("u_glass_balances", glass_balances),
                        Uniform::new("u_draw_proc_caption", 0.0f32),
                    ],
                    Kind::Unspecified,
                )));
            }
        }
    }

    // 4c. 3D Perspective Closing Window Ghosts (150ms backward tilt + shrink + fade, output-local!)
    for ghost in &state.closing_ghosts {
        let tr = ghost.evaluate(now);
        if tr.finished {
            continue;
        }
        let global_dst = Rectangle::new(ghost.outer_rect.loc + tr.offset, ghost.outer_rect.size);
        if !rect_intersects_output(global_dst, out_geo) {
            continue;
        }
        if let Some((snap_tex, snap_src)) = blur_pipeline.closing_snapshot_for(ghost.id) {
            let dst = translate_rect_to_output(global_dst, out_geo.loc);
            push_window_anim_3d_quad(
                &mut elements,
                renderer,
                shaders,
                snap_tex,
                snap_src,
                dst,
                tr.tilt_x,
                tr.scale,
                tr.alpha,
                scale,
            );
        }
    }

    // 5. Normal Window Stack with 3D Perspective Animations & Aero Peek Wireframe Mode
    for win in windows.into_iter().rev() {
        let Some(win_key) = Aero7DwmState::window_key(&win) else {
            continue;
        };
        if rendered_above_bar_keys.contains(&win_key) {
            continue;
        }
        let anim_tr = state.window_anim_transform(&win_key, now);
        let is_minimize_anim = state
            .window_meta
            .get(&win_key)
            .and_then(|m| m.anim.as_ref())
            .map(|a| matches!(a, WindowAnim::MinimizeGlide { .. }))
            .unwrap_or(false);
        if state.is_window_minimized(&win) && anim_tr.is_none() {
            // Phase 1 Aero Peek: hovering a minimized window's Peek card renders its cached snapshot in-place!
            if peek_target.as_ref() == Some(&win_key) {
                if let Some((snap_tex, snap_src)) = blur_pipeline.thumbnail_for(&win_key) {
                    let meta = state.window_meta.get(&win_key);
                    let preview_rect = meta
                        .and_then(|m| m.saved_rect.or(m.normal_rect))
                        .or_else(|| {
                            let loc = state.space.element_location(&win)?;
                            let sz = win.geometry().size;
                            (sz.w > 0 && sz.h > 0).then(|| Rectangle::new(loc, sz))
                        })
                        .unwrap_or_else(|| Rectangle::new(Point::from((180, 120)), Size::from((920, 600))));
                    let uses_ssd = state.window_uses_ssd(&win);
                    let is_max = state.is_window_maximized(&win);
                    let outer_dst = if uses_ssd {
                        SsdFrameGeometry::from_client_rect_ex(preview_rect.loc, preview_rect.size, is_max).outer
                    } else {
                        preview_rect
                    };
                    if rect_intersects_output(outer_dst, out_geo) {
                        let local_outer_dst = translate_rect_to_output(outer_dst, out_geo.loc);
                        push_window_anim_3d_quad(
                            &mut elements,
                            renderer,
                            shaders,
                            snap_tex,
                            snap_src,
                            local_outer_dst,
                            0.0,
                            1.0,
                            0.98,
                            scale,
                        );
                    }
                }
            }
            continue;
        }
        let Some(base_loc) = state.space.element_location(&win) else {
            continue;
        };
        let bbox = win.geometry();
        let base_size = if bbox.size.w > 0 && bbox.size.h > 0 {
            bbox.size
        } else {
            Size::from((640, 420))
        };
        let (loc, client_size, base_alpha) = if let Some(tr) = anim_tr {
            if let Some(mr) = tr.morph_rect {
                (mr.loc, mr.size, tr.alpha)
            } else {
                (base_loc + tr.offset, base_size, tr.alpha)
            }
        } else {
            (base_loc, base_size, 1.0)
        };

        let is_wireframed = peek_wireframe_active && peek_target.as_ref() != Some(&win_key);
        let uses_ssd = state.window_uses_ssd(&win);
        let is_max = state.is_window_maximized(&win);

        // Multi-monitor viewport culling & translation: skip windows outside `out_geo` cleanly!
        let global_outer = if is_minimize_anim {
            Rectangle::new(loc, client_size)
        } else if uses_ssd {
            SsdFrameGeometry::from_client_rect_ex(loc, client_size, is_max).outer
        } else {
            Rectangle::new(loc, client_size)
        };
        if !rect_intersects_output(global_outer, out_geo) {
            continue;
        }
        let local_loc = loc - out_geo.loc;

        if is_wireframed {
            // M-99-4 DWM2-23: True ZERO-BLUR transparent crystal glass wireframe sheet!
            // Desktop wallpaper & icons remain 100% razor-sharp unblurred straight through every peeked window.
            let frame_rect = if uses_ssd {
                SsdFrameGeometry::from_client_rect_ex(local_loc, client_size, is_max).outer
            } else {
                Rectangle::new(local_loc, client_size)
            };
            // `STREAM/971` p=68 Peek wireframe glass border overlay when atlas is loaded!
            if let Some((ref atlas_tex, atlas_sz)) = skin_cache.dwm_atlas_tex {
                if let Some((src68, _)) = skin_cache.dwm_atlas_manifest.part_state_rect(68, 0) {
                    push_dwm_atlas_sprite(
                        &mut elements,
                        renderer,
                        shaders,
                        atlas_tex,
                        atlas_sz,
                        src68,
                        [6.0, 6.0, 6.0, 6.0],
                        frame_rect,
                        0.68,
                        scale,
                    );
                }
            }
            elements.push(AeroRenderElements::Shader(PixelShaderElement::new(
                shaders.aero_peek_wireframe.clone(),
                frame_rect,
                None,
                0.98,
                vec![
                    Uniform::new("u_origin", [frame_rect.loc.x as f32, frame_rect.loc.y as f32]),
                    Uniform::new("u_radius", if is_max { 0.0f32 } else { 8.0f32 }),
                    Uniform::new("u_title_h", if uses_ssd { AERO_TITLEBAR_H_PX as f32 } else { 0.0f32 }),
                    Uniform::new("u_bezel", if uses_ssd && !is_max { AERO_BEZEL_PX as f32 } else { 0.0f32 }),
                    Uniform::new("u_has_ssd", if uses_ssd { 1.0f32 } else { 0.0f32 }),
                ],
                Kind::Unspecified,
            )));
            continue;
        }

        // True GPU 3D Perspective & Full-Texture Morph Pass for Opening / Minimize / Maximize / Restore (DWM2-15/17/18)!
        if let Some(tr) = anim_tr {
            let is_rect_morph = tr.morph_rect.is_some();
            if (tr.tilt_x.abs() > 0.002 || is_minimize_anim || is_rect_morph)
                && bbox.size.w > 0
                && bbox.size.h > 0
            {
                if let Some((snap_tex, snap_src)) = blur_pipeline.thumbnail_for(&win_key) {
                    let outer_dst = if is_minimize_anim {
                        Rectangle::new(local_loc, client_size)
                    } else if uses_ssd {
                        SsdFrameGeometry::from_client_rect_ex(local_loc, client_size, is_max).outer
                    } else {
                        Rectangle::new(local_loc, client_size)
                    };
                    push_window_anim_3d_quad(
                        &mut elements,
                        renderer,
                        shaders,
                        snap_tex,
                        snap_src,
                        outer_dst,
                        tr.tilt_x,
                        tr.scale,
                        tr.alpha,
                        scale,
                    );
                    continue;
                }
            }
        }

        let win_alpha = base_alpha;
        let render_origin = local_loc - bbox.loc;
        let win_elems: Vec<WaylandSurfaceRenderElement<GlesRenderer>> = win.render_elements(
            renderer,
            render_origin.to_physical_precise_round(scale),
            scale.into(),
            win_alpha,
        );
        for el in win_elems {
            elements.push(AeroRenderElements::Surface(el));
        }

        let is_focused = focused_key.as_ref() == Some(&win_key);
        let frame_geo = SsdFrameGeometry::from_client_rect_ex(local_loc, client_size, is_max);
        let btn_state = state.window_btn_state_uniform(&win);

        if uses_ssd {
            let title_text = state.window_title(&win);
            let app_id = state.window_app_id(&win);
            let has_icon = !app_id.trim().is_empty();
            let avail_w = compute_title_avail_w(frame_geo.outer.size.w, is_max, btn_state);
            let dark_glass = crate::render::title_text::is_dark_title_glass(
                is_max,
                glass_chroma,
                glass_balances[2],
            );
            if avail_w >= 24 {
                if let Some((title_buf, text_w)) = title_cache.get_or_render_with_icon_measured(
                    &title_text,
                    Some(&app_id),
                    avail_w,
                    is_focused,
                    dark_glass,
                ) {
                    let left_inset = if is_max { 4 } else { AERO_BEZEL_PX };
                    let title_loc = Point::from((frame_geo.outer.loc.x + left_inset, frame_geo.outer.loc.y + 1));
                    if let Ok(title_el) = MemoryRenderBufferRenderElement::from_buffer(
                        renderer,
                        title_loc.to_f64().to_physical(scale),
                        title_buf,
                        Some(win_alpha),
                        None,
                        None,
                        Kind::Unspecified,
                    ) {
                        elements.push(AeroRenderElements::Title(title_el));
                    }
                    // Front-to-back: `STREAM/971` p=55 9-slice soft white mist BEHIND restored light-glass title text!
                    if !is_max && !dark_glass && text_w > 0 {
                        if let Some((ref atlas_tex, atlas_sz)) = skin_cache.dwm_atlas_tex {
                            if let Some((src55, sm55)) = skin_cache.dwm_atlas_manifest.part_state_rect(55, 0) {
                                let pad_l = if has_icon { 28 } else { 12 };
                                let x_off = (pad_l - 14).max(0);
                                let mist_rect = Rectangle::new(
                                    Point::from((title_loc.x + x_off, title_loc.y)),
                                    Size::from(((text_w + 28).min((avail_w - x_off).max(24)), 34)),
                                );
                                push_dwm_atlas_sprite(
                                    &mut elements,
                                    renderer,
                                    shaders,
                                    atlas_tex,
                                    atlas_sz,
                                    src55,
                                    sm55,
                                    mist_rect,
                                    win_alpha * if is_focused { 0.72 } else { 0.45 },
                                    scale,
                                );
                            }
                        }
                    }
                }
            }
        }

        if state.window_needs_glass(&win) {
            // Iterate ALL client-requested `wl_region` `blur_behind_rects` (not just `.first()`!)
            let multi_blur_regions: Vec<Rectangle<i32, smithay::utils::Logical>> = if !uses_ssd {
                state
                    .window_meta
                    .get(&win_key)
                    .filter(|m| m.blur_behind && !m.extended_margins.is_active() && !m.blur_behind_rects.is_empty())
                    .map(|m| {
                        m.blur_behind_rects
                            .iter()
                            .filter_map(|br| {
                                let rw = br.size.w.min(client_size.w - br.loc.x);
                                let rh = br.size.h.min(client_size.h - br.loc.y);
                                (rw > 0 && rh > 0).then(|| {
                                    Rectangle::new(
                                        Point::from((local_loc.x + br.loc.x, local_loc.y + br.loc.y)),
                                        Size::from((rw, rh)),
                                    )
                                })
                            })
                            .collect()
                    })
                    .unwrap_or_default()
            } else {
                Vec::new()
            };

            let glass_quads: Vec<(Rectangle<i32, smithay::utils::Logical>, [f32; 4])> = if !multi_blur_regions.is_empty() {
                multi_blur_regions
                    .into_iter()
                    .map(|r| (r, [r.size.w as f32, r.size.w as f32, r.size.h as f32, r.size.h as f32]))
                    .collect()
            } else {
                let fr = if uses_ssd {
                    frame_geo.outer
                } else {
                    Rectangle::new(local_loc, client_size)
                };
                vec![(fr, state.window_extended_margins(&win, client_size))]
            };

            let hover_glow = state.window_hover_glow(&win);
            let corner_r = if is_max {
                0.0
            } else {
                state
                    .window_custom_corner_radius(&win)
                    .unwrap_or(AERO_CORNER_RADIUS_PX)
            };
            let bezel = if uses_ssd && !is_max { AERO_BEZEL_PX as f32 } else { 0.0f32 };
            let title_h = if uses_ssd { AERO_TITLEBAR_H_PX as f32 } else { 0.0f32 };
            let draw_proc_caption = if uses_ssd && has_dwm_atlas { 0.0f32 } else { 1.0f32 };
            let use_atlas_shadow = uses_ssd
                && !is_max
                && has_dwm_atlas
                && skin_cache.dwm_atlas_manifest.part_state_rect(34, 0).is_some();

            // Front-to-back: Real Win7 `STREAM/971` caption buttons, 125% DPI glyphs, bevels & outer hover bloom glows!
            if uses_ssd && has_dwm_atlas {
                push_dwm_atlas_caption_cluster(
                    &mut elements,
                    renderer,
                    shaders,
                    skin_cache,
                    frame_geo.outer,
                    is_focused,
                    is_max,
                    hover_glow,
                    btn_state,
                    win_alpha,
                    scale,
                );
            }

            for (frame_rect, ext_margins) in &glass_quads {
                let frame_rect = *frame_rect;
                let ext_margins = *ext_margins;
                let shadow_pad = if uses_ssd && !is_max && !use_atlas_shadow {
                    if is_focused {
                        AERO_SHADOW_PAD_ACTIVE_PX
                    } else {
                        AERO_SHADOW_PAD_BACKDROP_PX
                    }
                } else {
                    0
                };
                let elem_rect = Rectangle::new(
                    Point::from((frame_rect.loc.x - shadow_pad, frame_rect.loc.y - shadow_pad)),
                    Size::from((frame_rect.size.w + shadow_pad * 2, frame_rect.size.h + shadow_pad * 2)),
                );

                if let Some(ref blurs) = prepared_blurs {
                    if let Some((_, blur_tex)) = blurs.window_blurs.iter().find(|(k, _)| k == &win_key) {
                        let has_ext_refl = skin_cache.reflection_tex.is_some() && glass_balances[3] > 0.01;

                        // Front-to-back: Reflection Texture Overlay sits right ABOVE the glass frame (below Title & Caption Buttons)
                        if has_ext_refl {
                            if let Some((ref refl_tex, refl_sz)) = skin_cache.reflection_tex {
                                let rbuf = TextureBuffer::from_texture(
                                    renderer,
                                    refl_tex.clone(),
                                    1,
                                    Transform::Normal,
                                    None,
                                );
                                let r_el = TextureRenderElement::from_texture_buffer(
                                    frame_rect.loc.to_f64().to_physical(scale),
                                    &rbuf,
                                    Some(win_alpha),
                                    Some(Rectangle::from_size(Size::from((refl_sz.w as f64, refl_sz.h as f64)))),
                                    Some(frame_rect.size),
                                    Kind::Unspecified,
                                );
                                let refl_strength = (glass_balances[3] / 0.50).clamp(0.0, 2.0)
                                    * if is_focused {
                                        if is_max { 0.075 } else { 0.092 }
                                    } else {
                                        0.038
                                    };
                                elements.push(AeroRenderElements::TexShader(TextureShaderElement::new(
                                    r_el,
                                    shaders.aero_reflection_overlay.clone(),
                                    vec![
                                        Uniform::new("u_frame_size", [frame_rect.size.w as f32, frame_rect.size.h as f32]),
                                        Uniform::new("u_origin", [frame_rect.loc.x as f32, frame_rect.loc.y as f32]),
                                        Uniform::new("u_refl_span", [out_geo.size.w.max(1) as f32, out_geo.size.h.max(1) as f32]),
                                        Uniform::new("u_radius", corner_r),
                                        Uniform::new("u_title_h", title_h),
                                        Uniform::new("u_bezel", bezel),
                                        Uniform::new("u_ext_margins", ext_margins),
                                        Uniform::new("u_has_cavity", 1.0f32),
                                        Uniform::new("u_refl_strength", refl_strength),
                                    ],
                                )));
                            }
                        }

                        let bw = blurs.blur_tex_size.w as f64;
                        let bh = blurs.blur_tex_size.h as f64;
                        let src_rect = Rectangle::new(
                            Point::from((
                                elem_rect.loc.x as f64 * (bw / out_geo.size.w.max(1) as f64),
                                elem_rect.loc.y as f64 * (bh / out_geo.size.h.max(1) as f64),
                            )),
                            Size::from((
                                elem_rect.size.w as f64 * (bw / out_geo.size.w.max(1) as f64),
                                elem_rect.size.h as f64 * (bh / out_geo.size.h.max(1) as f64),
                            )),
                        );
                        let uv_min = [(src_rect.loc.x / bw) as f32, (src_rect.loc.y / bh) as f32];
                        let uv_size = [(src_rect.size.w / bw) as f32, (src_rect.size.h / bh) as f32];
                        let tex_buf = TextureBuffer::from_texture(renderer, blur_tex.clone(), 1, Transform::Normal, None);
                        let tex_el = TextureRenderElement::from_texture_buffer(
                            elem_rect.loc.to_f64().to_physical(scale),
                            &tex_buf,
                            Some(win_alpha),
                            Some(src_rect),
                            Some(elem_rect.size),
                            Kind::Unspecified,
                        );
                        elements.push(AeroRenderElements::TexShader(TextureShaderElement::new(
                            tex_el,
                            shaders.aero_glass_frame.clone(),
                            vec![
                                Uniform::new("u_uv_min", uv_min),
                                Uniform::new("u_uv_size", uv_size),
                                Uniform::new("u_total_size", [elem_rect.size.w as f32, elem_rect.size.h as f32]),
                                Uniform::new("u_origin", [elem_rect.loc.x as f32, elem_rect.loc.y as f32]),
                                Uniform::new("u_shadow_pad", shadow_pad as f32),
                                Uniform::new("u_focused", if is_focused { 1.0f32 } else { 0.0f32 }),
                                Uniform::new("u_maximized", if is_max { 1.0f32 } else { 0.0f32 }),
                                Uniform::new("u_hover_glow", hover_glow),
                                Uniform::new("u_btn_state", btn_state),
                                Uniform::new("u_radius", corner_r),
                                Uniform::new("u_title_h", title_h),
                                Uniform::new("u_bezel", bezel),
                                Uniform::new("u_ext_margins", ext_margins),
                                Uniform::new("u_has_ssd", if uses_ssd { 1.0f32 } else { 0.0f32 }),
                                Uniform::new("u_tint_rgb", glass_chroma),
                                Uniform::new("u_afterglow_rgb", afterglow_rgb),
                                Uniform::new("u_glass_balances", glass_balances),
                                Uniform::new("u_ext_refl", if has_ext_refl { 1.0f32 } else { 0.0f32 }),
                                Uniform::new("u_draw_proc_caption", draw_proc_caption),
                                Uniform::new("u_draw_shadow", if use_atlas_shadow { 0.0f32 } else { 1.0f32 }),
                            ],
                        )));
                    }
                } else {
                    // User-tinted Win7 OpaqueBlend (when !enable_blur || !glass_transparency) or non-FBO fallback!
                    elements.push(AeroRenderElements::Shader(PixelShaderElement::new(
                        shaders.aero_frame_fallback.clone(),
                        elem_rect,
                        None,
                        win_alpha,
                        vec![
                            Uniform::new("u_origin", [elem_rect.loc.x as f32, elem_rect.loc.y as f32]),
                            Uniform::new("u_shadow_pad", shadow_pad as f32),
                            Uniform::new("u_focused", if is_focused { 1.0f32 } else { 0.0f32 }),
                            Uniform::new("u_maximized", if is_max { 1.0f32 } else { 0.0f32 }),
                            Uniform::new("u_hover_glow", hover_glow),
                            Uniform::new("u_btn_state", btn_state),
                            Uniform::new("u_radius", corner_r),
                            Uniform::new("u_title_h", title_h),
                            Uniform::new("u_bezel", bezel),
                            Uniform::new("u_ext_margins", ext_margins),
                            Uniform::new("u_has_ssd", if uses_ssd { 1.0f32 } else { 0.0f32 }),
                            Uniform::new("u_tint_rgb", glass_chroma),
                            Uniform::new("u_glass_balances", glass_balances),
                            Uniform::new("u_draw_proc_caption", draw_proc_caption),
                        ],
                        Kind::Unspecified,
                    )));
                }
            }

            // Front-to-back: `STREAM/971` p=34 9-slice outer drop shadow sits BEHIND the glass frame!
            if use_atlas_shadow {
                let _ = push_dwm_atlas_shadow(
                    &mut elements,
                    renderer,
                    shaders,
                    skin_cache,
                    frame_geo.outer,
                    is_focused,
                    win_alpha,
                    scale,
                );
            }
        }
    }

    // 5d. Scheme I Win7 Desktop Icons Overlay (above wallpaper, below all windows)
    if let Some(ref desk_buf) = desktop_icons_buf {
        if let Ok(desk_el) = MemoryRenderBufferRenderElement::from_buffer(
            renderer,
            Point::from((0.0, 0.0)).to_physical(scale),
            desk_buf,
            Some(1.0),
            None,
            None,
            Kind::Unspecified,
        ) {
            elements.push(AeroRenderElements::Title(desk_el));
        }
    }

    // 6. Bottommost: Real PNG/BYOA Desktop Wallpaper
    push_wallpaper_element(&mut elements, renderer, shaders, wallpaper_tex.as_ref(), out_geo.size, scale);
    (elements, false)
}
