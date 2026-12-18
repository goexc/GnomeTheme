//! Modular Scheme I Beta Shell Render Pass (keeps `render/mod.rs` concise & clean).
//!
//! Renders all Beta shell UI overlays front-to-back atop the compositor's shared 22 MiB Dual-Kawase
//! FBO frosted glass pyramid (ADR-0004 L16):
//!   - WGestures 75Hz native trail overlay
//!   - Context Menus (Desktop, Taskbar, Jump List)
//!   - Balloon Notification Toasts
//!   - 5 System Tray Frosted Glass Flyouts (Volume, Network, Clock, Power, Tray Overflow)
//!   - 1:1 `Win+P` 4-Card Projection Switcher & Classic 2D `Alt+Tab` Live Thumbnail Switcher
//!   - 2-Column 5-Language Start Menu (+ Split Power Popup)
//!   - Multi-Window Aero Peek Live Thumbnail Bar (+ MPRIS controls)
//!   - Win7 Superbar (Bottom/Top edge, 50px/38px small icons, auto-hide slide)

use smithay::{
    backend::renderer::{
        element::{
            Kind,
            memory::{MemoryRenderBuffer, MemoryRenderBufferRenderElement},
            texture::{TextureBuffer, TextureRenderElement},
        },
        gles::{
            GlesRenderer, GlesTexture, Uniform,
            element::{PixelShaderElement, TextureShaderElement},
        },
    },
    utils::{Logical, Point, Rectangle, Size, Transform},
};

use crate::{
    render::{
        AeroRenderElements, AeroShaders,
        blur::{AeroBlurPipeline, PreparedGlassBlurs, compute_thumbnail_uv_crop},
        push_blurred_glass_panel, push_blurred_glass_panel_ex,
        skin::AeroSkinCache,
        thumbnail::{
            LIVE_THUMB_CTX_ALTTAB, LIVE_THUMB_CTX_PEEK, LiveThumbnailIdCache, ThumbnailContext,
            ThumbnailRenderMode, push_live_zero_copy_thumbnail, select_thumbnail_render_mode,
        },
    },
    shell::{
        flyouts::{FlyoutRenderer, toast_rect},
        start_menu::{
            POWER_POPUP_SHADOW_PAD, START_MENU_AVATAR_PROTRUDE_PX, StartMenuHit, StartMenuRenderer,
            hit_test_start_menu, shutdown_popup_rect, start_menu_rect,
        },
        superbar::ShellUiCache,
        switchers::{AltTabEntry, SwitcherRenderer},
        window_menu::WindowMenuRenderer,
    },
    state::Aero7DwmState,
    wm::AeroWindowKey,
};

/// Bundle of cached 2D Cairo/Pango shell overlay renderers owned by each backend.
pub struct ShellRenderCaches {
    pub ui: ShellUiCache,
    pub start_menu: StartMenuRenderer,
    pub switchers: SwitcherRenderer,
    pub flyouts: FlyoutRenderer,
    pub window_menu: WindowMenuRenderer,
    pub live_thumb_ids: LiveThumbnailIdCache,
}

impl ShellRenderCaches {
    pub fn new() -> Self {
        Self {
            ui: ShellUiCache::new(),
            start_menu: StartMenuRenderer::new(),
            switchers: SwitcherRenderer::new(),
            flyouts: FlyoutRenderer::new(),
            window_menu: WindowMenuRenderer::new(),
            live_thumb_ids: LiveThumbnailIdCache::new(),
        }
    }
}

fn push_mem_buf(
    elements: &mut Vec<AeroRenderElements>,
    renderer: &mut GlesRenderer,
    buf: &MemoryRenderBuffer,
    loc: Point<i32, Logical>,
    scale: f64,
) {
    if let Ok(el) = MemoryRenderBufferRenderElement::from_buffer(
        renderer,
        loc.to_f64().to_physical(scale),
        buf,
        Some(1.0),
        None,
        None,
        Kind::Unspecified,
    ) {
        elements.push(AeroRenderElements::Title(el));
    }
}

#[allow(clippy::too_many_arguments)]
fn push_glass_backdrop(
    elements: &mut Vec<AeroRenderElements>,
    renderer: &mut GlesRenderer,
    shaders: &AeroShaders,
    prepared_blurs: Option<&PreparedGlassBlurs>,
    out_size: Size<i32, Logical>,
    rect: Rectangle<i32, Logical>,
    shadow_pad: i32,
    radius: f32,
    glass_chroma: [f32; 3],
    glass_balances: [f32; 4],
    scale: f64,
) {
    if let Some(blurs) = prepared_blurs {
        push_blurred_glass_panel(
            elements,
            renderer,
            shaders,
            &blurs.taskbar_blur,
            blurs.blur_tex_size,
            out_size,
            rect,
            shadow_pad,
            radius,
            false,
            1.0,
            glass_chroma,
            glass_balances,
            scale,
        );
    } else {
        let elem_rect = Rectangle::new(
            Point::from((rect.loc.x - shadow_pad, rect.loc.y - shadow_pad)),
            Size::from((
                rect.size.w + shadow_pad * 2,
                rect.size.h + shadow_pad * 2,
            )),
        );
        elements.push(AeroRenderElements::Shader(PixelShaderElement::new(
            shaders.aero_frame_fallback.clone(),
            elem_rect,
            None,
            1.0,
            vec![
                Uniform::new("u_origin", [elem_rect.loc.x as f32, elem_rect.loc.y as f32]),
                Uniform::new("u_shadow_pad", shadow_pad as f32),
                Uniform::new("u_focused", 1.0f32),
                Uniform::new("u_maximized", 0.0f32),
                Uniform::new("u_hover_glow", [0.0f32; 3]),
                Uniform::new("u_btn_state", [0.0f32, 1.0, 1.0, 1.0]),
                Uniform::new("u_radius", radius),
                Uniform::new("u_title_h", rect.size.h as f32),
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

pub(crate) fn compute_live_window_uv_crop(
    state: &Aero7DwmState,
    key: &AeroWindowKey,
    occupied_src: Rectangle<f64, Logical>,
    tex_dims: Size<i32, smithay::utils::Buffer>,
) -> [f32; 4] {
    let meta = state.window_meta.get(key);
    let is_min = meta.map(|m| m.minimized).unwrap_or(false);
    let clip = if !is_min {
        meta.and_then(|m| m.thumbnail_clip)
    } else {
        None
    };
    let (client_size, uses_ssd, is_max) = state
        .find_window_by_key(key)
        .map(|w| {
            let sz = w.geometry().size;
            (sz, state.window_uses_ssd(&w), state.is_window_maximized(&w))
        })
        .unwrap_or((Size::from((0, 0)), false, false));
    compute_thumbnail_uv_crop(clip, client_size, uses_ssd, is_max, occupied_src, tex_dims)
}

#[allow(clippy::too_many_arguments)]
fn push_live_thumb(
    elements: &mut Vec<AeroRenderElements>,
    renderer: &mut GlesRenderer,
    shaders: &AeroShaders,
    tex: &GlesTexture,
    tex_dims: Size<i32, smithay::utils::Buffer>,
    uv_crop: [f32; 4],
    dst_rect: Rectangle<i32, Logical>,
    selected: bool,
    scale: f64,
) {
    let clamped_dst = Size::from((dst_rect.size.w.max(1), dst_rect.size.h.max(1)));
    let tbuf = TextureBuffer::from_texture(renderer, tex.clone(), 1, Transform::Normal, None);
    let full_src = Rectangle::from_size(Size::from((
        tex_dims.w.max(1) as f64,
        tex_dims.h.max(1) as f64,
    )));
    let tex_el = TextureRenderElement::from_texture_buffer(
        dst_rect.loc.to_f64().to_physical(scale),
        &tbuf,
        Some(1.0),
        Some(full_src),
        Some(clamped_dst),
        Kind::Unspecified,
    );
    elements.push(AeroRenderElements::TexShader(TextureShaderElement::new(
        tex_el,
        shaders.flip3d_card.clone(),
        vec![
            Uniform::new("u_tilt", 0.0f32),
            Uniform::new("u_selected", if selected { 1.0f32 } else { 0.0f32 }),
            Uniform::new("u_depth", 0.0f32),
            Uniform::new("u_uv_crop", uv_crop),
        ],
    )));
}

/// Render a single `CThumbnailVisual` card using zero-copy live `WaylandSurfaceRenderElement`
/// for non-minimized mapped windows, falling back cleanly to the offscreen FBO snapshot for
/// minimized windows, closing ghosts, or uncommitted surfaces.
#[allow(clippy::too_many_arguments)]
fn push_thumbnail_card(
    elements: &mut Vec<AeroRenderElements>,
    state: &Aero7DwmState,
    renderer: &mut GlesRenderer,
    shaders: &AeroShaders,
    blur_pipeline: &AeroBlurPipeline,
    live_thumb_ids: &mut LiveThumbnailIdCache,
    context: ThumbnailContext,
    key: &AeroWindowKey,
    dst_rect: Rectangle<i32, Logical>,
    selected: bool,
    scale: f64,
) {
    if dst_rect.size.w <= 0 || dst_rect.size.h <= 0 {
        return;
    }
    let meta = state.window_meta.get(key);
    let is_min = meta.map(|m| m.minimized).unwrap_or(false);
    let is_closing = state.closing_ghosts.iter().any(|g| &g.key == key);
    let win_opt = state.find_window_by_key(key);
    let (has_mapped_surface, has_valid_geo) = win_opt
        .as_ref()
        .map(|w| {
            let has_surf = Aero7DwmState::window_wl_surface(w).is_some();
            let geo = w.geometry().size;
            (has_surf, geo.w > 0 && geo.h > 0)
        })
        .unwrap_or((false, false));

    let mode = select_thumbnail_render_mode(
        context,
        is_min,
        is_closing,
        has_mapped_surface,
        has_valid_geo,
    );
    if mode == ThumbnailRenderMode::LiveZeroCopy {
        if let Some(ref win) = win_opt {
            let clip = meta.and_then(|m| m.thumbnail_clip);
            let ctx_tag = match context {
                ThumbnailContext::AeroPeek => LIVE_THUMB_CTX_PEEK,
                _ => LIVE_THUMB_CTX_ALTTAB,
            };
            if push_live_zero_copy_thumbnail(
                elements,
                renderer,
                live_thumb_ids,
                ctx_tag,
                key,
                win,
                clip,
                dst_rect,
                scale,
            ) {
                return;
            }
        }
    }

    if let Some((tex, src_rect, tex_dims)) = blur_pipeline.thumbnail_info_for(key) {
        let uv_crop = compute_live_window_uv_crop(state, key, src_rect, tex_dims);
        push_live_thumb(
            elements, renderer, shaders, tex, tex_dims, uv_crop, dst_rect, selected, scale,
        );
    }
}

/// Push shell overlays (layers 1..9: WGestures, Menus, Toasts, Flyouts, Win+P, Alt+Tab, Start Menu, Peek)
/// that always sit ABOVE fullscreen windows and Superbar.
#[allow(clippy::too_many_arguments)]
pub fn push_beta_shell_overlays(
    elements: &mut Vec<AeroRenderElements>,
    state: &mut Aero7DwmState,
    renderer: &mut GlesRenderer,
    shaders: &AeroShaders,
    prepared_blurs: Option<&PreparedGlassBlurs>,
    blur_pipeline: &AeroBlurPipeline,
    caches: &mut ShellRenderCaches,
    out_size: Size<i32, Logical>,
    scale: f64,
) {
    let lang = state.shell.settings.language;
    let bar_rect = state.shell.superbar.bar_rect(out_size, &state.shell.settings);
    let bar_h = bar_rect.size.h;
    let edge = state.shell.settings.taskbar_edge;
    let (glass_chroma, glass_balances) = state.shell.settings.win7_glass_uniforms();

    // 1. WGestures 75Hz native trail + HUD pill (topmost above everything)
    if let Some(trail_buf) = state.shell.wgestures.render_trail_overlay(out_size) {
        push_mem_buf(elements, renderer, trail_buf, Point::from((0, 0)), scale);
    }

    // 2. Desktop Right-Click Context Menu & Win7 Window System Menu
    if let Some(ref win_menu) = state.shell.window_menu {
        if let Some(buf) = caches.window_menu.render(win_menu, lang) {
            push_mem_buf(elements, renderer, buf, win_menu.origin, scale);
        }
    }
    if let Some(ref ctx_menu) = state.shell.context_menu {
        if let Some(buf) = caches.ui.desktop_context_menu_overlay(ctx_menu, lang) {
            push_mem_buf(elements, renderer, buf, ctx_menu.origin, scale);
        }
    }

    // 3. Superbar Right-Click Jump List or Taskbar Context Menu
    if let Some(ref tb_menu) = state.shell.superbar.popup_menu {
        if let Some(buf) = caches.ui.taskbar_popup_overlay(tb_menu) {
            push_mem_buf(elements, renderer, buf, tb_menu.rect.loc, scale);
        }
        if tb_menu.is_jump_list {
            push_glass_backdrop(elements, renderer, shaders, prepared_blurs, out_size, tb_menu.rect, 10, 7.0, glass_chroma, glass_balances, scale);
        }
    }

    // 4. Win7 Balloon Tip / Notification Toasts
    let toast_count = state.shell.dbus_bridge.active_toasts.len();
    if toast_count > 0 {
        let rendered = caches.flyouts.render_toasts(&state.shell.dbus_bridge.active_toasts);
        for (idx, (_, buf)) in rendered.iter().enumerate() {
            let r = toast_rect(idx, out_size, bar_h, edge);
            push_mem_buf(elements, renderer, buf, r.loc, scale);
        }
    }

    // 5. System Tray Frosted Glass Flyouts (Volume / Network / Clock / Power / Tray Overflow)
    if let Some(active_fl) = state.shell.flyout.active {
        let fl_rect = active_fl.panel_rect(out_size, bar_h, edge);
        if let Some(buf) = caches.flyouts.render_active_flyout(
            &state.shell.flyout,
            &state.shell.dbus_bridge.audio,
            &state.shell.dbus_bridge.network,
            &state.shell.dbus_bridge.power,
            &state.shell.dbus_bridge.sni_items,
            &state.shell.dbus_bridge.history,
            lang,
        ) {
            push_mem_buf(elements, renderer, buf, fl_rect.loc, scale);
        }
        push_glass_backdrop(elements, renderer, shaders, prepared_blurs, out_size, fl_rect, 14, 8.0, glass_chroma, glass_balances, scale);
    }

    // 6. 1:1 Win+P 4-Card Frosted Glass Projection Switcher
    if state.shell.winp.active {
        let wr = state.shell.winp.rect(out_size);
        if let Some(buf) = caches.switchers.render_winp(&state.shell.winp, out_size, lang) {
            push_mem_buf(elements, renderer, buf, wr.loc, scale);
        }
        push_glass_backdrop(elements, renderer, shaders, prepared_blurs, out_size, wr, 16, 8.0, glass_chroma, glass_balances, scale);
    }

    // 7. Classic 2D Win7 Frosted Glass Alt+Tab Live Switcher
    if state.shell.alttab.active {
        let (panel, cards) = state.shell.alttab.layout(out_size);
        if let Some(buf) = caches.switchers.render_alttab_chrome(&state.shell.alttab, out_size, lang) {
            push_mem_buf(elements, renderer, buf, panel.loc, scale);
        }
        // True Zero-Copy Live `CThumbnailVisual` inside each Alt+Tab window card
        // (with automatic offscreen FBO fallback for minimized / closing / uncommitted windows!)
        for (i, card) in cards.iter().enumerate() {
            if let Some(AltTabEntry::Window { key, .. }) = state.shell.alttab.entries.get(i) {
                let inset = Rectangle::new(
                    Point::from((card.loc.x + 8, card.loc.y + 8)),
                    Size::from(((card.size.w - 16).max(1), (card.size.h - 16).max(1))),
                );
                push_thumbnail_card(
                    elements,
                    state,
                    renderer,
                    shaders,
                    blur_pipeline,
                    &mut caches.live_thumb_ids,
                    ThumbnailContext::AltTab,
                    key,
                    inset,
                    i == state.shell.alttab.selected_idx,
                    scale,
                );
            }
        }
        push_glass_backdrop(elements, renderer, shaders, prepared_blurs, out_size, panel, 18, 8.0, glass_chroma, glass_balances, scale);
    } else {
        caches.live_thumb_ids.clear_context(LIVE_THUMB_CTX_ALTTAB);
    }

    // 8. Complete 2-Column 5-Language Start Menu (+ Split Power Popup)
    if state.shell.start_menu.open {
        let mrect = start_menu_rect(out_size, bar_h, edge);
        let hit = hit_test_start_menu(
            state.pointer_location,
            out_size,
            bar_h,
            edge,
            &state.shell.start_menu,
            lang,
        );
        if state.shell.start_menu.shutdown_popup_open {
            let sp_rect = shutdown_popup_rect(mrect);
            let kbd_pwr = if state.shell.start_menu.kbd_highlight_visible
                && state.shell.start_menu.focus_zone
                    == crate::shell::start_menu::StartMenuFocusZone::PowerPopup
            {
                crate::shell::start_menu::POWER_MENU_ITEMS
                    .get(state.shell.start_menu.selected_power_idx)
                    .map(|(a, _)| *a)
            } else {
                None
            };
            let hov_pwr = match hit {
                StartMenuHit::PowerSubAction(act) => Some(act),
                _ => kbd_pwr,
            };
            if let Some(pbuf) = caches.start_menu.render_power_popup(hov_pwr, lang) {
                let popup_loc = Point::from((
                    sp_rect.loc.x - POWER_POPUP_SHADOW_PAD,
                    sp_rect.loc.y - POWER_POPUP_SHADOW_PAD,
                ));
                push_mem_buf(elements, renderer, pbuf, popup_loc, scale);
            }
        }
        let (hov_row, hov_place) = match hit {
            StartMenuHit::LeftRow(idx) | StartMenuHit::LeftJumpArrow(idx) => (Some(idx), None),
            StartMenuHit::PlaceIndex(idx) => (None, Some(idx)),
            _ => (None, None),
        };
        if let Some(mbuf) = caches.start_menu.render_menu(&state.shell.start_menu, hov_row, hov_place, hit, lang) {
            let overlay_loc = Point::from((mrect.loc.x, mrect.loc.y - START_MENU_AVATAR_PROTRUDE_PX));
            push_mem_buf(elements, renderer, mbuf, overlay_loc, scale);
        }
        // Authentic Win7 Start Menu outer frame: top corners 9px rounded, taskbar-docked edge 0px square,
        // calibrated `StartMenuComposited::StartPanelPriv` smoked slate-blue glass!
        let sm_radii = match edge {
            crate::shell::settings::TaskbarEdge::Bottom => [9.0f32, 9.0, 0.0, 0.0],
            crate::shell::settings::TaskbarEdge::Top => [0.0f32, 0.0, 9.0, 9.0],
            crate::shell::settings::TaskbarEdge::Left => [0.0f32, 9.0, 9.0, 0.0],
            crate::shell::settings::TaskbarEdge::Right => [9.0f32, 0.0, 0.0, 9.0],
        };
        if let Some(blurs) = prepared_blurs {
            push_blurred_glass_panel_ex(
                elements,
                renderer,
                shaders,
                &blurs.taskbar_blur,
                blurs.blur_tex_size,
                out_size,
                mrect,
                14,
                sm_radii,
                2.0,
                1.0,
                glass_chroma,
                glass_balances,
                scale,
            );
        } else {
            push_glass_backdrop(elements, renderer, shaders, prepared_blurs, out_size, mrect, 14, 9.0, glass_chroma, glass_balances, scale);
        }
    }

    // 9. Multi-Window Aero Peek Hover Thumbnail Bar (True Zero-Copy 75Hz Live `CThumbnailVisual` + MPRIS controls)
    let groups = state.compute_superbar_groups();
    if let Some(peek) = state.current_peek_bar_layout(&groups) {
        let playing = state
            .shell
            .dbus_bridge
            .mpris
            .as_ref()
            .map(|m| m.is_playing())
            .unwrap_or(false);
        if let Some(pbuf) = caches.ui.peek_bar_overlay(&peek, playing) {
            push_mem_buf(elements, renderer, pbuf, peek.bar_rect.loc, scale);
        }
        for c in &peek.cards {
            if !peek.compact_list && c.thumb_rect.size.w > 0 && c.thumb_rect.size.h > 0 {
                let thumb_dst = Rectangle::new(
                    c.thumb_rect.loc,
                    Size::from((c.thumb_rect.size.w.max(1), c.thumb_rect.size.h.max(1))),
                );
                push_thumbnail_card(
                    elements,
                    state,
                    renderer,
                    shaders,
                    blur_pipeline,
                    &mut caches.live_thumb_ids,
                    ThumbnailContext::AeroPeek,
                    &c.key,
                    thumb_dst,
                    c.hovered,
                    scale,
                );
            }
        }
        push_glass_backdrop(elements, renderer, shaders, prepared_blurs, out_size, peek.bar_rect, 12, 8.0, glass_chroma, glass_balances, scale);
    } else {
        caches.live_thumb_ids.clear_context(LIVE_THUMB_CTX_PEEK);
    }
}

/// Push Win7 Superbar + 3-state Start Orb (sits BELOW active fullscreen windows, ABOVE normal windows).
#[allow(clippy::too_many_arguments)]
pub fn push_superbar_elements(
    elements: &mut Vec<AeroRenderElements>,
    state: &mut Aero7DwmState,
    renderer: &mut GlesRenderer,
    shaders: &AeroShaders,
    prepared_blurs: Option<&PreparedGlassBlurs>,
    caches: &mut ShellRenderCaches,
    skin_cache: &AeroSkinCache,
    out_size: Size<i32, Logical>,
    scale: f64,
) {
    let bar_rect = state.shell.superbar.bar_rect(out_size, &state.shell.settings);
    let bar_h = bar_rect.size.h;
    let edge = state.shell.settings.taskbar_edge;
    let (glass_chroma, glass_balances) = state.shell.settings.win7_glass_uniforms();
    let any_maximized = state.any_window_maximized();
    let groups = state.compute_superbar_groups();

    // 10. Win7 Superbar (dynamic height 50/38px, bottom/top edge, auto-hide slide + real 3-state 125% 66x66 Start Orb with 250ms hover cross-fade)
    if skin_cache.has_start_orb() {
        let draw_sz = if bar_h >= 48 { 66 } else { bar_h.clamp(38, 48) };
        let orb_y = if bar_h >= 48 && matches!(edge, crate::shell::settings::TaskbarEdge::Bottom) {
            bar_rect.loc.y - 10
        } else {
            bar_rect.loc.y + (bar_h - draw_sz) / 2
        };
        let orb_loc = Point::from((bar_rect.loc.x - 1, orb_y));
        let push_orb = |els: &mut Vec<AeroRenderElements>, tex: &GlesTexture, sz: Size<i32, smithay::utils::Buffer>, a: f32| {
            let obuf = TextureBuffer::from_texture(renderer, tex.clone(), 1, Transform::Normal, None);
            let orb_el = TextureRenderElement::from_texture_buffer(
                orb_loc.to_f64().to_physical(scale),
                &obuf,
                Some(a.clamp(0.0, 1.0)),
                Some(Rectangle::from_size(Size::from((sz.w as f64, sz.h as f64)))),
                Some(Size::from((draw_sz, draw_sz))),
                Kind::Unspecified,
            );
            els.push(AeroRenderElements::Texture(orb_el));
        };
        if state.shell.start_menu.open {
            if let Some((orb_tex, orb_sz)) = skin_cache.start_orb_for_state(true, false) {
                push_orb(elements, orb_tex, *orb_sz, 1.0);
            }
        } else {
            let ha = state.shell.orb_hover_alpha.clamp(0.0, 1.0);
            // Front-to-back: draw hover glow layer above normal orb for silky 250ms Win7 hover cross-fade!
            if ha > 0.01 {
                if let Some((hov_tex, hov_sz)) = skin_cache.start_orb_for_state(false, true) {
                    push_orb(elements, hov_tex, *hov_sz, ha);
                }
            }
            if ha < 0.99 {
                if let Some((norm_tex, norm_sz)) = skin_cache.start_orb_for_state(false, false) {
                    push_orb(elements, norm_tex, *norm_sz, 1.0);
                }
            }
        }
    }

    let tray = state.tray_summary();
    if let Some(bar_buf) = caches.ui.taskbar_overlay(
        bar_rect,
        &state.shell.settings,
        &groups,
        &tray,
        state.pointer_location,
        &state.shell.superbar.tile_hover_alpha,
    ) {
        push_mem_buf(elements, renderer, bar_buf, bar_rect.loc, scale);
    }
    if let Some(blurs) = prepared_blurs {
        let bw = blurs.blur_tex_size.w as f64;
        let bh = blurs.blur_tex_size.h as f64;
        let src_rect = Rectangle::new(
            Point::from((
                (bar_rect.loc.x as f64 * (bw / out_size.w.max(1) as f64)).clamp(0.0, bw - 1.0),
                (bar_rect.loc.y as f64 * (bh / out_size.h.max(1) as f64)).clamp(0.0, bh - 1.0),
            )),
            Size::from((
                (bar_rect.size.w as f64 * (bw / out_size.w.max(1) as f64)).clamp(1.0, bw),
                (bar_rect.size.h as f64 * (bh / out_size.h.max(1) as f64)).clamp(1.0, bh),
            )),
        );
        let uv_min = [(src_rect.loc.x / bw) as f32, (src_rect.loc.y / bh) as f32];
        let uv_size = [(src_rect.size.w / bw) as f32, (src_rect.size.h / bh) as f32];
        let tex_buf = TextureBuffer::from_texture(renderer, blurs.taskbar_blur.clone(), 1, Transform::Normal, None);
        let tex_el = TextureRenderElement::from_texture_buffer(
            bar_rect.loc.to_f64().to_physical(scale),
            &tex_buf,
            Some(1.0),
            Some(src_rect),
            Some(bar_rect.size),
            Kind::Unspecified,
        );
        elements.push(AeroRenderElements::TexShader(TextureShaderElement::new(
            tex_el,
            shaders.aero_taskbar.clone(),
            vec![
                Uniform::new("u_uv_min", uv_min),
                Uniform::new("u_uv_size", uv_size),
                Uniform::new("u_bar_size", [bar_rect.size.w as f32, bar_rect.size.h as f32]),
                Uniform::new("u_tint_rgb", glass_chroma),
                Uniform::new("u_glass_balances", glass_balances),
                Uniform::new("u_maximized", if any_maximized { 1.0f32 } else { 0.0f32 }),
                Uniform::new("u_draw_proc_orb", if skin_cache.has_start_orb() { 0.0f32 } else { 1.0f32 }),
                Uniform::new("u_edge", edge.shader_edge_id()),
            ],
        )));
    } else {
        let opaque_mode = if !state.shell.settings.glass_transparency {
            1.0f32
        } else {
            0.0f32
        };
        elements.push(AeroRenderElements::Shader(PixelShaderElement::new(
            shaders.aero_taskbar_fallback.clone(),
            bar_rect,
            None,
            1.0,
            vec![
                Uniform::new("u_tint_rgb", glass_chroma),
                Uniform::new("u_glass_balances", glass_balances),
                Uniform::new("u_maximized", if any_maximized { 1.0f32 } else { 0.0f32 }),
                Uniform::new("u_draw_proc_orb", if skin_cache.has_start_orb() { 0.0f32 } else { 1.0f32 }),
                Uniform::new("u_edge", edge.shader_edge_id()),
                Uniform::new("u_opaque", opaque_mode),
            ],
            Kind::Unspecified,
        )));
    }
}
