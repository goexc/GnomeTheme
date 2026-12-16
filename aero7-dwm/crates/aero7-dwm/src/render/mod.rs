//! GLES 3.2 Aero7 DWM PoC-2 / PoC-3 rendering pipeline:
//! - True Multi-Pass Offscreen FBO Dual-Kawase Frosted Glass + Win7 Asymmetric RGB Transmission
//! - Smooth 225ms/1000ms UxTheme Caption Button Glow & 75fps DWM Window Morph Animations
//! - True Hardware 3D Perspective Flip 3D (`Super+Tab`) with Live/Minimized Offscreen Thumbnails
//! - Interactive Frosted Glass Win7 Superbar, 2-Column Start Menu, Aero Peek & Aero Snap Preview

pub mod anim;
pub mod blur;
pub mod shaders;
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
        AERO_BEZEL_PX, AERO_CORNER_RADIUS_PX, AERO_TASKBAR_H_PX, AERO_TITLEBAR_H_PX,
        CAPTION_CLOSE_W, CAPTION_MAX_W, CAPTION_MIN_W, CAPTION_RIGHT_INSET, SsdFrameGeometry,
    },
    render::{
        blur::{AERO_SHADOW_PAD_PX, AeroBlurPipeline, THUMB_H, THUMB_W},
        title_text::TitleTextCache,
        wallpaper::WallpaperCache,
    },
    shell::{
        desktop::DesktopIconsCache,
        superbar::{ShellUiCache, StartMenuHit, hit_test_start_menu, start_menu_rect},
    },
    state::Aero7DwmState,
};

render_elements! {
    pub AeroRenderElements<=GlesRenderer>;
    Surface=WaylandSurfaceRenderElement<GlesRenderer>,
    Shader=PixelShaderElement,
    TexShader=TextureShaderElement,
    Texture=TextureRenderElement<GlesTexture>,
    Title=MemoryRenderBufferRenderElement<GlesRenderer>,
}

/// Pre-compiled GPU shader programs (compiled once at compositor startup; zero per-frame PSO churn).
pub struct AeroShaders {
    pub wallpaper: GlesPixelProgram,
    pub cursor: GlesPixelProgram,
    pub blur_down: GlesTexProgram,
    pub blur_up: GlesTexProgram,
    pub aero_glass_frame: GlesTexProgram,
    pub aero_taskbar: GlesTexProgram,
    pub aero_glass_panel: GlesTexProgram,
    pub flip3d_card: GlesTexProgram,
    pub aero_frame_fallback: GlesPixelProgram,
    pub aero_taskbar_fallback: GlesPixelProgram,
}

impl AeroShaders {
    pub fn compile(renderer: &mut GlesRenderer) -> Result<Self> {
        let wallpaper = renderer.compile_custom_pixel_shader(shaders::WALLPAPER_SHADER, &[])?;
        let cursor = renderer.compile_custom_pixel_shader(shaders::CURSOR_SHADER, &[])?;
        let aero_frame_fallback = renderer.compile_custom_pixel_shader(
            shaders::AERO_FRAME_FALLBACK_PIXEL_SHADER,
            &[
                UniformName::new("u_origin", UniformType::_2f),
                UniformName::new("u_shadow_pad", UniformType::_1f),
                UniformName::new("u_focused", UniformType::_1f),
                UniformName::new("u_hover_btn", UniformType::_1f),
                UniformName::new("u_radius", UniformType::_1f),
                UniformName::new("u_title_h", UniformType::_1f),
                UniformName::new("u_bezel", UniformType::_1f),
                UniformName::new("u_ext_margins", UniformType::_4f),
                UniformName::new("u_has_ssd", UniformType::_1f),
            ],
        )?;
        let aero_taskbar_fallback =
            renderer.compile_custom_pixel_shader(shaders::AERO_TASKBAR_FALLBACK_PIXEL_SHADER, &[])?;

        let blur_down = renderer.compile_custom_texture_shader(
            shaders::BLUR_DOWN_TEX_SHADER,
            &[
                UniformName::new("u_halfpixel", UniformType::_2f),
                UniformName::new("u_offset", UniformType::_1f),
            ],
        )?;
        let blur_up = renderer.compile_custom_texture_shader(
            shaders::BLUR_UP_TEX_SHADER,
            &[
                UniformName::new("u_halfpixel", UniformType::_2f),
                UniformName::new("u_offset", UniformType::_1f),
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
                UniformName::new("u_hover_glow", UniformType::_3f),
                UniformName::new("u_radius", UniformType::_1f),
                UniformName::new("u_title_h", UniformType::_1f),
                UniformName::new("u_bezel", UniformType::_1f),
                UniformName::new("u_ext_margins", UniformType::_4f),
                UniformName::new("u_has_ssd", UniformType::_1f),
                UniformName::new("u_tint_rgb", UniformType::_3f),
                UniformName::new("u_tint_alpha", UniformType::_1f),
            ],
        )?;
        let aero_taskbar = renderer.compile_custom_texture_shader(
            shaders::AERO_TASKBAR_TEX_SHADER,
            &[
                UniformName::new("u_uv_min", UniformType::_2f),
                UniformName::new("u_uv_size", UniformType::_2f),
                UniformName::new("u_bar_size", UniformType::_2f),
                UniformName::new("u_tint_rgb", UniformType::_3f),
                UniformName::new("u_tint_alpha", UniformType::_1f),
            ],
        )?;
        let aero_glass_panel = renderer.compile_custom_texture_shader(
            shaders::AERO_GLASS_PANEL_TEX_SHADER,
            &[
                UniformName::new("u_uv_min", UniformType::_2f),
                UniformName::new("u_uv_size", UniformType::_2f),
                UniformName::new("u_total_size", UniformType::_2f),
                UniformName::new("u_shadow_pad", UniformType::_1f),
                UniformName::new("u_radius", UniformType::_1f),
                UniformName::new("u_is_snap", UniformType::_1f),
            ],
        )?;
        let flip3d_card = renderer.compile_custom_texture_shader(
            shaders::FLIP3D_TEX_SHADER,
            &[
                UniformName::new("u_tilt", UniformType::_1f),
                UniformName::new("u_selected", UniformType::_1f),
                UniformName::new("u_depth", UniformType::_1f),
            ],
        )?;

        Ok(Self {
            wallpaper,
            cursor,
            blur_down,
            blur_up,
            aero_glass_frame,
            aero_taskbar,
            aero_glass_panel,
            flip3d_card,
            aero_frame_fallback,
            aero_taskbar_fallback,
        })
    }
}

fn push_blurred_glass_panel(
    elements: &mut Vec<AeroRenderElements>,
    renderer: &mut GlesRenderer,
    shaders: &AeroShaders,
    blur_tex: &smithay::backend::renderer::gles::GlesTexture,
    blur_tex_size: Size<i32, smithay::utils::Buffer>,
    out_size: Size<i32, smithay::utils::Logical>,
    panel_rect: Rectangle<i32, smithay::utils::Logical>,
    shadow_pad: i32,
    radius: f32,
    is_snap: bool,
    alpha: f32,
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
            Uniform::new("u_shadow_pad", shadow_pad as f32),
            Uniform::new("u_radius", radius),
            Uniform::new("u_is_snap", if is_snap { 1.0f32 } else { 0.0f32 }),
        ],
    )));
}

/// Helper pushing either the real PNG/BYOA GPU wallpaper texture or procedural aurora shader.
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

/// Build the full front-to-back render list for a given output.
#[allow(clippy::too_many_arguments)]
pub fn build_frame_elements(
    state: &Aero7DwmState,
    renderer: &mut GlesRenderer,
    output: &Output,
    shaders: &AeroShaders,
    blur_pipeline: &mut AeroBlurPipeline,
    title_cache: &mut TitleTextCache,
    shell_ui: &mut ShellUiCache,
    wallpaper_cache: &mut WallpaperCache,
    desktop_icons_cache: &mut DesktopIconsCache,
    draw_software_cursor: bool,
    enable_fbo_blur: bool,
) -> Vec<AeroRenderElements> {
    let out_geo = state
        .space
        .output_geometry(output)
        .unwrap_or_else(|| Rectangle::from_size(Size::from((1600, 960))));
    let scale = output.current_scale().fractional_scale();
    let now = Instant::now();
    let tint_rgb = state.shell.settings.tint_rgb_f32();
    let tint_alpha = state.shell.settings.active_tint_alpha();

    let mut elements: Vec<AeroRenderElements> = Vec::with_capacity(64);

    // 0. Exclusive `ext-session-lock-v1` Lock Screen Mode (zero normal windows or shell leaked!)
    if state.session_lock.is_locked() {
        if draw_software_cursor {
            let cursor_area = Rectangle::new(
                Point::from((
                    state.pointer_location.x.round() as i32 - out_geo.loc.x,
                    state.pointer_location.y.round() as i32 - out_geo.loc.y,
                )),
                Size::from((24, 24)),
            );
            elements.push(AeroRenderElements::Shader(PixelShaderElement::new(
                shaders.cursor.clone(),
                cursor_area,
                None,
                1.0,
                vec![],
                Kind::Cursor,
            )));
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
        return elements;
    }

    // Load real PNG/JPG/BYOA desktop wallpaper texture (cached in VRAM)
    let wallpaper_tex = wallpaper_cache
        .get_or_load(
            renderer,
            state.shell.settings.wallpaper_path.as_deref(),
            out_geo.size,
            state.shell.settings.wallpaper_fit,
        )
        .cloned();

    let effective_blur = enable_fbo_blur && state.shell.settings.enable_blur;
    let prepared_blurs = if effective_blur {
        match blur_pipeline.prepare_frame(state, renderer, output, shaders, wallpaper_tex.as_ref()) {
            Ok(b) => Some(b),
            Err(err) => {
                if state.frame_count < 3 {
                    tracing::warn!(?err, "AeroBlurPipeline::prepare_frame error");
                }
                None
            }
        }
    } else {
        None
    };

    // 1. Topmost: Software Aero7 pointer arrow
    if draw_software_cursor {
        let cursor_area = Rectangle::new(
            Point::from((
                state.pointer_location.x.round() as i32 - out_geo.loc.x,
                state.pointer_location.y.round() as i32 - out_geo.loc.y,
            )),
            Size::from((24, 24)),
        );
        elements.push(AeroRenderElements::Shader(PixelShaderElement::new(
            shaders.cursor.clone(),
            cursor_area,
            None,
            1.0,
            vec![],
            Kind::Cursor,
        )));
    }

    // 1a. Win7 Desktop Right-Click Context Menu (when open)
    if let Some(ref ctx_menu) = state.shell.context_menu {
        if let Some(ctx_buf) = shell_ui.desktop_context_menu_overlay(ctx_menu, state.shell.settings.language) {
            if let Ok(ctx_el) = MemoryRenderBufferRenderElement::from_buffer(
                renderer,
                ctx_menu.origin.to_f64().to_physical(scale),
                ctx_buf,
                Some(1.0),
                None,
                None,
                Kind::Unspecified,
            ) {
                elements.push(AeroRenderElements::Title(ctx_el));
            }
        }
    }

    // 1b. External `wlr-layer-shell` Overlay/Top surfaces (PoC-3 protocol support!)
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

    // 2. Interactive 2-Column 5-Language Frosted Glass Start Menu (if open)
    if state.start_menu_open {
        let mrect = start_menu_rect(out_geo.size);
        let (hovered_item, hovered_place) = match hit_test_start_menu(state.pointer_location, out_geo.size) {
            StartMenuHit::LaunchIndex(idx) => (Some(idx), None),
            StartMenuHit::PlaceIndex(idx) => (None, Some(idx)),
            _ => (None, None),
        };
        if let Some(menu_buf) = shell_ui.start_menu_overlay(
            hovered_item,
            hovered_place,
            state.shell.settings.language,
        ) {
            if let Ok(menu_el) = MemoryRenderBufferRenderElement::from_buffer(
                renderer,
                mrect.loc.to_f64().to_physical(scale),
                menu_buf,
                Some(1.0),
                None,
                None,
                Kind::Unspecified,
            ) {
                elements.push(AeroRenderElements::Title(menu_el));
            }
        }
        if let Some(ref blurs) = prepared_blurs {
            push_blurred_glass_panel(
                &mut elements,
                renderer,
                shaders,
                &blurs.taskbar_blur,
                blurs.blur_tex_size,
                out_geo.size,
                mrect,
                16,
                8.0,
                false,
                1.0,
                scale,
            );
        } else {
            elements.push(AeroRenderElements::Shader(PixelShaderElement::new(
                shaders.aero_frame_fallback.clone(),
                mrect,
                None,
                1.0,
                vec![
                    Uniform::new("u_origin", [mrect.loc.x as f32, mrect.loc.y as f32]),
                    Uniform::new("u_shadow_pad", 0.0f32),
                    Uniform::new("u_focused", 1.0f32),
                    Uniform::new("u_hover_btn", 0.0f32),
                    Uniform::new("u_radius", 8.0f32),
                    Uniform::new("u_title_h", mrect.size.h as f32),
                    Uniform::new("u_bezel", 0.0f32),
                    Uniform::new("u_ext_margins", [0.0f32; 4]),
                    Uniform::new("u_has_ssd", 0.0f32),
                ],
                Kind::Unspecified,
            )));
        }
    }

    // 2b. Aero Peek Hover Live Thumbnail Card above hovered taskbar slot
    let slots = state.compute_current_taskbar_slots();
    if let Some(ref hovered_key) = state.hovered_taskbar_window {
        if let Some(slot) = slots.iter().find(|s| &s.key == hovered_key) {
            let card_w = 246;
            let card_h = 172;
            let cx = (slot.rect.loc.x + slot.rect.size.w / 2 - card_w / 2).clamp(12, out_geo.size.w - card_w - 12);
            let cy = (out_geo.size.h - AERO_TASKBAR_H_PX - card_h - 10).max(16);
            let card_rect = Rectangle::new(Point::from((cx, cy)), Size::from((card_w, card_h)));

            if let Some(thumb_tex) = blur_pipeline.thumbnails.get(hovered_key) {
                let tbuf = TextureBuffer::from_texture(renderer, thumb_tex.clone(), 1, Transform::Normal, None);
                let thumb_rect = Rectangle::new(
                    Point::from((cx + 10, cy + 28)),
                    Size::from((card_w - 20, card_h - 38)),
                );
                let tex_el = TextureRenderElement::from_texture_buffer(
                    thumb_rect.loc.to_f64().to_physical(scale),
                    &tbuf,
                    Some(1.0),
                    Some(Rectangle::from_size(Size::from((THUMB_W as f64, THUMB_H as f64)))),
                    Some(thumb_rect.size),
                    Kind::Unspecified,
                );
                elements.push(AeroRenderElements::TexShader(TextureShaderElement::new(
                    tex_el,
                    shaders.flip3d_card.clone(),
                    vec![
                        Uniform::new("u_tilt", 0.0f32),
                        Uniform::new("u_selected", 1.0f32),
                        Uniform::new("u_depth", 0.0f32),
                    ],
                )));
            }
            if let Some(title_buf) = title_cache.get_or_render(&slot.title, card_w - 20, true) {
                if let Ok(t_el) = MemoryRenderBufferRenderElement::from_buffer(
                    renderer,
                    Point::from((cx + 8, cy + 2)).to_f64().to_physical(scale),
                    title_buf,
                    Some(1.0),
                    None,
                    None,
                    Kind::Unspecified,
                ) {
                    elements.push(AeroRenderElements::Title(t_el));
                }
            }
            if let Some(ref blurs) = prepared_blurs {
                push_blurred_glass_panel(
                    &mut elements,
                    renderer,
                    shaders,
                    &blurs.taskbar_blur,
                    blurs.blur_tex_size,
                    out_geo.size,
                    card_rect,
                    12,
                    8.0,
                    false,
                    1.0,
                    scale,
                );
            }
        }
    }

    // 3. Bottom 50px Interactive Win7 Superbar (Overlay pills + clock ON TOP of FBO-blurred glass base!)
    let taskbar_y = (out_geo.size.h - AERO_TASKBAR_H_PX).max(0);
    let taskbar_area = Rectangle::new(
        Point::from((0, taskbar_y)),
        Size::from((out_geo.size.w, AERO_TASKBAR_H_PX.min(out_geo.size.h))),
    );
    if let Some(bar_buf) = shell_ui.taskbar_overlay(out_geo.size, &slots) {
        if let Ok(bar_el) = MemoryRenderBufferRenderElement::from_buffer(
            renderer,
            taskbar_area.loc.to_f64().to_physical(scale),
            bar_buf,
            Some(1.0),
            None,
            None,
            Kind::Unspecified,
        ) {
            elements.push(AeroRenderElements::Title(bar_el));
        }
    }
    if let Some(ref blurs) = prepared_blurs {
        let bw = blurs.blur_tex_size.w as f64;
        let bh = blurs.blur_tex_size.h as f64;
        let src_rect = Rectangle::new(
            Point::from((
                taskbar_area.loc.x as f64 * (bw / out_geo.size.w.max(1) as f64),
                taskbar_area.loc.y as f64 * (bh / out_geo.size.h.max(1) as f64),
            )),
            Size::from((
                taskbar_area.size.w as f64 * (bw / out_geo.size.w.max(1) as f64),
                taskbar_area.size.h as f64 * (bh / out_geo.size.h.max(1) as f64),
            )),
        );
        let uv_min = [(src_rect.loc.x / bw) as f32, (src_rect.loc.y / bh) as f32];
        let uv_size = [(src_rect.size.w / bw) as f32, (src_rect.size.h / bh) as f32];

        let tex_buf = TextureBuffer::from_texture(
            renderer,
            blurs.taskbar_blur.clone(),
            1,
            Transform::Normal,
            None,
        );
        let tex_el = TextureRenderElement::from_texture_buffer(
            taskbar_area.loc.to_f64().to_physical(scale),
            &tex_buf,
            Some(1.0),
            Some(src_rect),
            Some(taskbar_area.size),
            Kind::Unspecified,
        );
        elements.push(AeroRenderElements::TexShader(TextureShaderElement::new(
            tex_el,
            shaders.aero_taskbar.clone(),
            vec![
                Uniform::new("u_uv_min", uv_min),
                Uniform::new("u_uv_size", uv_size),
                Uniform::new(
                    "u_bar_size",
                    [taskbar_area.size.w as f32, taskbar_area.size.h as f32],
                ),
                Uniform::new("u_tint_rgb", tint_rgb),
                Uniform::new("u_tint_alpha", tint_alpha),
            ],
        )));
    } else {
        elements.push(AeroRenderElements::Shader(PixelShaderElement::new(
            shaders.aero_taskbar_fallback.clone(),
            taskbar_area,
            None,
            1.0,
            vec![],
            Kind::Unspecified,
        )));
    }

    // 4. TRUE HARDWARE 3D PERSPECTIVE FLIP 3D (`Super+Tab`) — replaces flat window stack while active!
    if state.flip3d.is_visible() {
        let all_wins: Vec<_> = state.space.elements().cloned().collect();
        let n = all_wins.len();
        if n > 0 {
            let tilt = anim::ease_out_cubic(state.flip3d.open_progress);
            let card_w = ((out_geo.size.w as f32) * 0.44).round() as i32;
            let card_h = ((out_geo.size.h as f32) * 0.50).round() as i32;

            // Render cards front-to-back (selected_idx is frontmost at depth 0!)
            for offset in 0..n {
                let idx = (state.flip3d.selected_idx + offset) % n;
                let win = &all_wins[idx];
                let Some(key) = Aero7DwmState::window_key(win) else {
                    continue;
                };
                let depth_f = offset as f32;
                let norm_depth = if n > 1 { depth_f / (n as f32) } else { 0.0 };

                // Classic Win7 Flip 3D diagonal cascade (front-right -> deeper back-left)
                let scale_d = (1.0 - depth_f * 0.10).max(0.55);
                let cw = ((card_w as f32) * scale_d).round() as i32;
                let ch = ((card_h as f32) * scale_d).round() as i32;
                let base_x = (out_geo.size.w as f32 * 0.46) - depth_f * (out_geo.size.w as f32 * 0.115);
                let base_y = (out_geo.size.h as f32 * 0.25) - depth_f * (out_geo.size.h as f32 * 0.045);
                let card_loc = Point::from((base_x.round() as i32, base_y.round() as i32));

                let title_text = state.window_title(win);
                if let Some(title_buf) = title_cache.get_or_render(&title_text, cw - 32, offset == 0) {
                    if let Ok(t_el) = MemoryRenderBufferRenderElement::from_buffer(
                        renderer,
                        Point::from((card_loc.x + 12, card_loc.y - 26)).to_f64().to_physical(scale),
                        title_buf,
                        Some(tilt),
                        None,
                        None,
                        Kind::Unspecified,
                    ) {
                        elements.push(AeroRenderElements::Title(t_el));
                    }
                }

                if let Some(thumb_tex) = blur_pipeline.thumbnails.get(&key) {
                    let tbuf = TextureBuffer::from_texture(renderer, thumb_tex.clone(), 1, Transform::Normal, None);
                    let tex_el = TextureRenderElement::from_texture_buffer(
                        card_loc.to_f64().to_physical(scale),
                        &tbuf,
                        Some(tilt),
                        Some(Rectangle::from_size(Size::from((THUMB_W as f64, THUMB_H as f64)))),
                        Some(Size::from((cw, ch))),
                        Kind::Unspecified,
                    );
                    elements.push(AeroRenderElements::TexShader(TextureShaderElement::new(
                        tex_el,
                        shaders.flip3d_card.clone(),
                        vec![
                            Uniform::new("u_tilt", tilt),
                            Uniform::new("u_selected", if offset == 0 { 1.0f32 } else { 0.0f32 }),
                            Uniform::new("u_depth", norm_depth),
                        ],
                    )));
                }
            }

            // Bottommost real PNG/BYOA wallpaper beneath Flip 3D deck
            push_wallpaper_element(&mut elements, renderer, shaders, wallpaper_tex.as_ref(), out_geo.size, scale);
            return elements;
        }
    }

    // 4b. Aero Snap Translucent Glass Preview Overlay (when dragging near screen edge)
    if let Some(snap_zone) = state.snap_preview {
        let prect = snap_zone.preview_rect(out_geo.size);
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
                0.92,
                scale,
            );
        }
    }

    // 5. Normal Window Stack (topmost to bottommost) with live DWM animations + 225ms/1s glow
    let focused_key = state.focused_window_key();
    let windows: Vec<_> = state.space.elements().cloned().collect();
    for win in windows.into_iter().rev() {
        let Some(win_key) = Aero7DwmState::window_key(&win) else {
            continue;
        };
        let anim_tr = state.window_anim_transform(&win_key, now);
        if state.is_window_minimized(&win) && anim_tr.is_none() {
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

        let (loc, client_size, win_alpha) = if let Some(tr) = anim_tr {
            if let Some(mr) = tr.morph_rect {
                (mr.loc, mr.size, tr.alpha)
            } else {
                (base_loc + tr.offset, base_size, tr.alpha)
            }
        } else {
            (base_loc, base_size, 1.0)
        };

        // 5a. Client Wayland / XWayland surfaces + popups
        let render_origin = loc - bbox.loc;
        let win_elems: Vec<WaylandSurfaceRenderElement<GlesRenderer>> = win.render_elements(
            renderer,
            render_origin.to_physical_precise_round(scale),
            scale.into(),
            win_alpha,
        );
        for el in win_elems {
            elements.push(AeroRenderElements::Surface(el));
        }

        let uses_ssd = state.window_uses_ssd(&win);
        let is_focused = focused_key.as_ref() == Some(&win_key);

        // 5b. Crisp compositor-rendered Win7 SSD Window Title + Luminous White Glow Halo
        if uses_ssd {
            let frame_geo = SsdFrameGeometry::from_client_rect(loc, client_size);
            let title_text = state.window_title(&win);
            let caption_cluster_w = CAPTION_CLOSE_W + CAPTION_MAX_W + CAPTION_MIN_W + CAPTION_RIGHT_INSET + 14;
            let avail_w = frame_geo.outer.size.w - 16 - caption_cluster_w;
            if avail_w >= 64 {
                if let Some(title_buf) = title_cache.get_or_render(&title_text, avail_w, is_focused) {
                    let title_loc = Point::from((frame_geo.outer.loc.x + 12, frame_geo.outer.loc.y + 3));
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
                }
            }
        }

        // 5c. True Live FBO Frosted Glass Frame + `aero_dwm_v1` Extended Glass + Soft Drop Shadow
        if state.window_needs_glass(&win) {
            let frame_rect = if uses_ssd {
                SsdFrameGeometry::from_client_rect(loc, client_size).outer
            } else {
                Rectangle::new(loc, client_size)
            };
            let shadow_pad = if uses_ssd { AERO_SHADOW_PAD_PX } else { 0 };
            let elem_rect = Rectangle::new(
                Point::from((frame_rect.loc.x - shadow_pad, frame_rect.loc.y - shadow_pad)),
                Size::from((
                    frame_rect.size.w + shadow_pad * 2,
                    frame_rect.size.h + shadow_pad * 2,
                )),
            );
            let hover_glow = state.window_hover_glow(&win);
            let ext_margins = state.window_extended_margins(&win, client_size);
            let corner_r = state
                .window_custom_corner_radius(&win)
                .unwrap_or(AERO_CORNER_RADIUS_PX);

            if let Some(ref blurs) = prepared_blurs {
                if let Some((_, blur_tex)) = blurs.window_blurs.iter().find(|(k, _)| k == &win_key) {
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

                    let tex_buf = TextureBuffer::from_texture(
                        renderer,
                        blur_tex.clone(),
                        1,
                        Transform::Normal,
                        None,
                    );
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
                            Uniform::new(
                                "u_total_size",
                                [elem_rect.size.w as f32, elem_rect.size.h as f32],
                            ),
                            Uniform::new(
                                "u_origin",
                                [elem_rect.loc.x as f32, elem_rect.loc.y as f32],
                            ),
                            Uniform::new("u_shadow_pad", shadow_pad as f32),
                            Uniform::new("u_focused", if is_focused { 1.0f32 } else { 0.0f32 }),
                            Uniform::new("u_hover_glow", hover_glow),
                            Uniform::new("u_radius", corner_r),
                            Uniform::new(
                                "u_title_h",
                                if uses_ssd { AERO_TITLEBAR_H_PX as f32 } else { 0.0f32 },
                            ),
                            Uniform::new(
                                "u_bezel",
                                if uses_ssd { AERO_BEZEL_PX as f32 } else { 0.0f32 },
                            ),
                            Uniform::new("u_ext_margins", ext_margins),
                            Uniform::new("u_has_ssd", if uses_ssd { 1.0f32 } else { 0.0f32 }),
                            Uniform::new("u_tint_rgb", tint_rgb),
                            Uniform::new("u_tint_alpha", tint_alpha),
                        ],
                    )));
                }
            } else {
                let hover_btn = if hover_glow[2] > 0.3 {
                    3.0f32
                } else if hover_glow[1] > 0.3 {
                    2.0f32
                } else if hover_glow[0] > 0.3 {
                    1.0f32
                } else {
                    0.0f32
                };
                elements.push(AeroRenderElements::Shader(PixelShaderElement::new(
                    shaders.aero_frame_fallback.clone(),
                    elem_rect,
                    None,
                    win_alpha,
                    vec![
                        Uniform::new("u_origin", [elem_rect.loc.x as f32, elem_rect.loc.y as f32]),
                        Uniform::new("u_shadow_pad", shadow_pad as f32),
                        Uniform::new("u_focused", if is_focused { 1.0f32 } else { 0.0f32 }),
                        Uniform::new("u_hover_btn", hover_btn),
                        Uniform::new("u_radius", corner_r),
                        Uniform::new(
                            "u_title_h",
                            if uses_ssd { AERO_TITLEBAR_H_PX as f32 } else { 0.0f32 },
                        ),
                        Uniform::new(
                            "u_bezel",
                            if uses_ssd { AERO_BEZEL_PX as f32 } else { 0.0f32 },
                        ),
                        Uniform::new("u_ext_margins", ext_margins),
                        Uniform::new("u_has_ssd", if uses_ssd { 1.0f32 } else { 0.0f32 }),
                    ],
                    Kind::Unspecified,
                )));
            }
        }
    }

    // 5d. Scheme I Win7 Desktop Icons Overlay (above wallpaper, below all windows)
    if let Some(desk_buf) = desktop_icons_cache.render_overlay(&state.shell.desktop, out_geo.size) {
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

    // 6. Bottommost: Real PNG/BYOA Desktop Wallpaper (with procedural Win7 Aurora fallback)
    push_wallpaper_element(&mut elements, renderer, shaders, wallpaper_tex.as_ref(), out_geo.size, scale);

    elements
}
