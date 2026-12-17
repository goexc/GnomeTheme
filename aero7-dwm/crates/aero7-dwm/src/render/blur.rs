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
            gles::{GlesFrame, GlesRenderer, GlesTexture, Uniform, element::PixelShaderElement},
        },
    },
    desktop::Window,
    output::Output,
    utils::{Buffer as BufferCoord, Logical, Physical, Point, Rectangle, Scale, Size, Transform},
};

use crate::{
    config::{
        AERO_BEZEL_PX, AERO_CORNER_RADIUS_PX, AERO_TITLEBAR_H_PX, CAPTION_CLOSE_W, CAPTION_MAX_W,
        CAPTION_MIN_W, CAPTION_RIGHT_INSET, SsdFrameGeometry,
    },
    render::{
        AeroShaders,
        anim::WindowAnim,
        skin::AeroSkinCache,
        title_text::{TitleTextCache, is_dark_title_glass},
    },
    state::Aero7DwmState,
    wm::AeroWindowKey,
};

/// Authentic Win7 asymmetric diffused outer drop-shadow padding (Active 24px / Backdrop 12px / Maximized 0px).
pub const AERO_SHADOW_PAD_ACTIVE_PX: i32 = 24;
pub const AERO_SHADOW_PAD_BACKDROP_PX: i32 = 12;
#[allow(dead_code)]
pub const AERO_SHADOW_PAD_PX: i32 = AERO_SHADOW_PAD_ACTIVE_PX;

/// Offscreen composite snapshot budgets (strictly bounded VRAM on GTX 750 Ti):
/// - Minimized window LRU thumbnails: `320x200` RGBA8
/// - Live active-preview / Flip 3D / morph / close transition mirrors: `640x400` RGBA8
pub const THUMB_W: i32 = 320;
pub const THUMB_H: i32 = 200;
pub const LIVE_THUMB_W: i32 = 640;
pub const LIVE_THUMB_H: i32 = 400;
pub const MAX_THUMBNAILS: usize = 32;
/// Vertical scissor inflation (half-res px) for Gaussian H-pass so V-pass 13-tap kernel samples valid pixels.
pub const BLUR_ROI_H_INFLATE_Y: i32 = 6;
/// Baseline per-window blur slot count (normal <=8-window desktops allocate strictly <=8 slots,
/// consuming ZERO extra VRAM on GTX 750 Ti 2 GiB).
#[allow(dead_code)]
pub const BASE_PER_WINDOW_BLUR_SLOTS: usize = 8;
/// VRAM-safe ceiling for lazily allocated dynamic per-window glass blur slots (>8 stacked windows).
/// Slots 8..16 are allocated ONLY on demand when >8 non-occluded glass windows stack on an output,
/// and reclaimed immediately when stacked window count drops.
pub const MAX_DYNAMIC_BLUR_SLOTS: usize = 16;
/// Effective per-window blur slot ceiling (dynamic up to 16).
#[allow(dead_code)]
pub const MAX_PER_WINDOW_BLUR_SLOTS: usize = MAX_DYNAMIC_BLUR_SLOTS;

/// Compute lazy dynamic blur slot budget `(target_slots, reclaim_limit)`:
/// - Allocates strictly `needed_windows.min(MAX_DYNAMIC_BLUR_SLOTS)` (never pre-allocates >8 slots).
/// - Reclaims excess FBO slots above `target_slots.max(4)` when stacked windows close.
pub fn compute_dynamic_blur_slot_budget(needed_windows: usize) -> (usize, usize) {
    let target_slots = needed_windows.min(MAX_DYNAMIC_BLUR_SLOTS);
    let reclaim_limit = target_slots.max(4).min(MAX_DYNAMIC_BLUR_SLOTS);
    (target_slots, reclaim_limit)
}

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

/// Choose bounded offscreen mirror resolution: `640x400` for non-minimized live previews / Flip 3D /
/// morph / close transitions, and `320x200` LRU for minimized windows.
pub fn target_thumb_dims(is_minimized: bool, high_res_needed: bool) -> Size<i32, BufferCoord> {
    if !is_minimized && high_res_needed {
        Size::from((LIVE_THUMB_W, LIVE_THUMB_H))
    } else {
        Size::from((THUMB_W, THUMB_H))
    }
}

/// Compute normalized `(u0, v0, u1, v1)` UV crop inside a thumbnail texture, combining the
/// aspect-preserved occupied sub-rect with optional `aero_dwm_v1` v2 `ThumbnailClip`.
pub fn compute_thumbnail_uv_crop(
    clip: Option<aero7_dwm_protocol::ThumbnailClip>,
    client_size: Size<i32, Logical>,
    uses_ssd: bool,
    is_max: bool,
    occupied_src: Rectangle<f64, Logical>,
    tex_dims: Size<i32, BufferCoord>,
) -> [f32; 4] {
    let tw = tex_dims.w.max(1) as f64;
    let th = tex_dims.h.max(1) as f64;
    let occ_u = (occupied_src.size.w / tw).clamp(0.01, 1.0) as f32;
    let occ_v = (occupied_src.size.h / th).clamp(0.01, 1.0) as f32;

    let Some(c) = clip else {
        return [0.0, 0.0, occ_u, occ_v];
    };
    if client_size.w <= 0 || client_size.h <= 0 || c.width <= 0 || c.height <= 0 {
        return [0.0, 0.0, occ_u, occ_v];
    }
    let bezel = if uses_ssd && !is_max { AERO_BEZEL_PX } else { 0 };
    let title_h = if uses_ssd { AERO_TITLEBAR_H_PX } else { 0 };
    let total_w = (client_size.w + bezel * 2).max(1);
    let total_h = (client_size.h + title_h + bezel).max(1);

    let x0 = (bezel + c.x).clamp(0, total_w - 1);
    let y0 = (title_h + c.y).clamp(0, total_h - 1);
    let x1 = (bezel + c.x + c.width).clamp(x0 + 1, total_w);
    let y1 = (title_h + c.y + c.height).clamp(y0 + 1, total_h);

    let u0 = (x0 as f32 / total_w as f32) * occ_u;
    let v0 = (y0 as f32 / total_h as f32) * occ_v;
    let u1 = (x1 as f32 / total_w as f32) * occ_u;
    let v1 = (y1 as f32 / total_h as f32) * occ_v;
    [
        u0.clamp(0.0, 0.998),
        v0.clamp(0.0, 0.998),
        u1.clamp((u0 + 0.002).min(1.0), 1.0),
        v1.clamp((v0 + 0.002).min(1.0), 1.0),
    ]
}

/// Compute opaque client interior occluder rectangle for ANY non-animating, non-sheet, non-OR window
/// (fullscreen, maximized, AND restored windows all participate in front-to-back occlusion culling!).
pub fn window_opaque_occluder_rect(
    loc: Point<i32, Logical>,
    client_size: Size<i32, Logical>,
    ext_margins: [f32; 4],
    is_fs: bool,
    is_sheet: bool,
    is_anim: bool,
    is_override_redirect: bool,
) -> Option<Rectangle<i32, Logical>> {
    if is_anim || is_sheet || is_override_redirect || client_size.w <= 0 || client_size.h <= 0 {
        return None;
    }
    if is_fs {
        return Some(Rectangle::new(loc, client_size));
    }
    let ml = ext_margins[0].round().max(0.0) as i32;
    let mr = ext_margins[1].round().max(0.0) as i32;
    let mt = ext_margins[2].round().max(0.0) as i32;
    let mb = ext_margins[3].round().max(0.0) as i32;
    let x0 = loc.x + ml;
    let y0 = loc.y + mt;
    let w = (client_size.w - ml - mr).max(0);
    let h = (client_size.h - mt - mb).max(0);
    (w > 0 && h > 0).then(|| Rectangle::new(Point::from((x0, y0)), Size::from((w, h))))
}

/// Decompose a window's glass frame + extended margins into minimal ROI rects (excluding the opaque
/// client interior cavity when `!is_sheet_of_glass` so the GPU blurs ONLY the glass border ring!).
pub fn decompose_window_glass_roi(
    frame_rect: Rectangle<i32, Logical>,
    client_loc: Point<i32, Logical>,
    client_size: Size<i32, Logical>,
    ext_margins: [f32; 4],
    is_sheet_of_glass: bool,
    blur_behind_rects: &[Rectangle<i32, Logical>],
    uses_ssd: bool,
) -> Vec<Rectangle<i32, Logical>> {
    if frame_rect.size.w <= 0 || frame_rect.size.h <= 0 {
        return Vec::new();
    }
    if is_sheet_of_glass {
        return vec![frame_rect];
    }
    if !uses_ssd && !blur_behind_rects.is_empty() {
        let mut out = Vec::with_capacity(blur_behind_rects.len());
        for br in blur_behind_rects {
            let rx = client_loc.x + br.loc.x;
            let ry = client_loc.y + br.loc.y;
            let rw = br.size.w.min(client_size.w - br.loc.x).max(0);
            let rh = br.size.h.min(client_size.h - br.loc.y).max(0);
            if rw > 0 && rh > 0 {
                out.push(Rectangle::new(Point::from((rx, ry)), Size::from((rw, rh))));
            }
        }
        return if out.is_empty() { vec![frame_rect] } else { out };
    }

    let fx0 = frame_rect.loc.x;
    let fy0 = frame_rect.loc.y;
    let fx1 = fx0 + frame_rect.size.w;
    let fy1 = fy0 + frame_rect.size.h;

    let cav_x0 = (client_loc.x + ext_margins[0].round().max(0.0) as i32).clamp(fx0, fx1);
    let cav_x1 = (client_loc.x + client_size.w - ext_margins[1].round().max(0.0) as i32).clamp(cav_x0, fx1);
    let cav_y0 = (client_loc.y + ext_margins[2].round().max(0.0) as i32).clamp(fy0, fy1);
    let cav_y1 = (client_loc.y + client_size.h - ext_margins[3].round().max(0.0) as i32).clamp(cav_y0, fy1);

    // If opaque cavity is tiny or collapsed, blur the full frame rect cleanly
    if (cav_x1 - cav_x0) <= 8 || (cav_y1 - cav_y0) <= 8 {
        return vec![frame_rect];
    }

    // 2px inward seam margin so half-res bilinear filtering never leaks unblurred cavity edges
    let seam = 2;
    let top_y1 = (cav_y0 + seam).min(fy1);
    let bot_y0 = (cav_y1 - seam).max(fy0);
    let left_x1 = (cav_x0 + seam).min(fx1);
    let right_x0 = (cav_x1 - seam).max(fx0);

    let mut strips = Vec::with_capacity(4);
    if top_y1 > fy0 {
        strips.push(Rectangle::new(
            Point::from((fx0, fy0)),
            Size::from((fx1 - fx0, top_y1 - fy0)),
        ));
    }
    if fy1 > bot_y0 {
        strips.push(Rectangle::new(
            Point::from((fx0, bot_y0)),
            Size::from((fx1 - fx0, fy1 - bot_y0)),
        ));
    }
    if bot_y0 > top_y1 {
        if left_x1 > fx0 {
            strips.push(Rectangle::new(
                Point::from((fx0, top_y1)),
                Size::from((left_x1 - fx0, bot_y0 - top_y1)),
            ));
        }
        if fx1 > right_x0 {
            strips.push(Rectangle::new(
                Point::from((right_x0, top_y1)),
                Size::from((fx1 - right_x0, bot_y0 - top_y1)),
            ));
        }
    }
    if strips.is_empty() {
        strips.push(frame_rect);
    }
    strips
}

fn inflate_logical_rect(r: Rectangle<i32, Logical>, pad: i32) -> Rectangle<i32, Logical> {
    Rectangle::new(
        Point::from((r.loc.x - pad, r.loc.y - pad)),
        Size::from((r.size.w + pad * 2, r.size.h + pad * 2)),
    )
}

/// Collect exact logical ROI rectangles requiring Gaussian blur for the Superbar & open shell overlays.
pub fn compute_shell_blur_roi(
    state: &Aero7DwmState,
    out_size: Size<i32, Logical>,
) -> Vec<Rectangle<i32, Logical>> {
    let mut rects = Vec::with_capacity(8);
    let bar_rect = state.shell.superbar.bar_rect(out_size, &state.shell.settings);
    let bar_h = bar_rect.size.h;
    let edge = state.shell.settings.taskbar_edge;
    rects.push(inflate_logical_rect(bar_rect, 4));

    if state.shell.start_menu.open {
        let mr = crate::shell::start_menu::start_menu_rect(out_size, bar_h, edge);
        rects.push(inflate_logical_rect(mr, 18));
    }
    if let Some(active_fl) = state.shell.flyout.active {
        rects.push(inflate_logical_rect(active_fl.panel_rect(out_size, bar_h, edge), 16));
    }
    if state.shell.alttab.active {
        let (panel, _) = state.shell.alttab.layout(out_size);
        rects.push(inflate_logical_rect(panel, 20));
    }
    if state.shell.winp.active {
        rects.push(inflate_logical_rect(state.shell.winp.rect(out_size), 18));
    }
    if state.shell.superbar.hovered_group_id.is_some() {
        let groups = state.compute_superbar_groups();
        if let Some(peek) = state.current_peek_bar_layout(&groups) {
            rects.push(inflate_logical_rect(peek.bar_rect, 14));
        }
    }
    if let Some(ref tbm) = state.shell.superbar.popup_menu {
        rects.push(inflate_logical_rect(tbm.rect, 12));
    }
    if let Some(ref ctx) = state.shell.context_menu {
        rects.push(inflate_logical_rect(ctx.rect(), 8));
    }
    if let Some(ref wmenu) = state.shell.window_menu {
        rects.push(inflate_logical_rect(wmenu.rect(), 8));
    }
    if let Some(snap_zone) = state.snap_preview {
        rects.push(inflate_logical_rect(snap_zone.preview_rect(out_size), 12));
    }
    for idx in 0..state.shell.dbus_bridge.active_toasts.len() {
        rects.push(inflate_logical_rect(
            crate::shell::flyouts::toast_rect(idx, out_size, bar_h, edge),
            8,
        ));
    }
    rects
}

/// Convert logical screen-space ROI rects into clamped half-resolution physical pixel rects.
pub fn logical_rects_to_half_physical(
    rects: &[Rectangle<i32, Logical>],
    out_size: Size<i32, Logical>,
    half_size: Size<i32, BufferCoord>,
) -> Vec<Rectangle<i32, Physical>> {
    let sx = half_size.w as f64 / out_size.w.max(1) as f64;
    let sy = half_size.h as f64 / out_size.h.max(1) as f64;
    let bounds: Size<i32, Physical> = Size::from((half_size.w, half_size.h));
    let mut out = Vec::with_capacity(rects.len());
    for r in rects {
        if r.size.w <= 0 || r.size.h <= 0 {
            continue;
        }
        let x0 = ((r.loc.x as f64) * sx).floor() as i32;
        let y0 = ((r.loc.y as f64) * sy).floor() as i32;
        let x1 = (((r.loc.x + r.size.w) as f64) * sx).ceil() as i32;
        let y1 = (((r.loc.y + r.size.h) as f64) * sy).ceil() as i32;
        let cx0 = x0.clamp(0, bounds.w);
        let cy0 = y0.clamp(0, bounds.h);
        let cx1 = x1.clamp(cx0, bounds.w);
        let cy1 = y1.clamp(cy0, bounds.h);
        if cx1 > cx0 && cy1 > cy0 {
            out.push(Rectangle::new(
                Point::from((cx0, cy0)),
                Size::from((cx1 - cx0, cy1 - cy0)),
            ));
        }
    }
    out
}

/// Clamp physical ROI rects cleanly inside `[0..bounds.w, 0..bounds.h]`.
pub fn clamp_physical_roi(
    rects: &[Rectangle<i32, Physical>],
    bounds: Size<i32, Physical>,
) -> Vec<Rectangle<i32, Physical>> {
    let mut out = Vec::with_capacity(rects.len());
    for r in rects {
        let x0 = r.loc.x.clamp(0, bounds.w);
        let y0 = r.loc.y.clamp(0, bounds.h);
        let x1 = (r.loc.x + r.size.w).clamp(x0, bounds.w);
        let y1 = (r.loc.y + r.size.h).clamp(y0, bounds.h);
        if x1 > x0 && y1 > y0 {
            out.push(Rectangle::new(
                Point::from((x0, y0)),
                Size::from((x1 - x0, y1 - y0)),
            ));
        }
    }
    out
}

/// Inflate physical ROI rects by `±pad_y` along Y (clamped to `bounds`) for separable Gaussian H-pass.
pub fn inflate_and_clamp_roi_y(
    rects: &[Rectangle<i32, Physical>],
    pad_y: i32,
    bounds: Size<i32, Physical>,
) -> Vec<Rectangle<i32, Physical>> {
    let mut out = Vec::with_capacity(rects.len());
    for r in rects {
        let x0 = r.loc.x.clamp(0, bounds.w);
        let y0 = (r.loc.y - pad_y).clamp(0, bounds.h);
        let x1 = (r.loc.x + r.size.w).clamp(x0, bounds.w);
        let y1 = (r.loc.y + r.size.h + pad_y).clamp(y0, bounds.h);
        if x1 > x0 && y1 > y0 {
            out.push(Rectangle::new(
                Point::from((x0, y0)),
                Size::from((x1 - x0, y1 - y0)),
            ));
        }
    }
    out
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

/// Translate a global logical rectangle into output-local viewport coordinates (`rect.loc - out_loc`).
pub fn translate_rect_to_output(
    rect: Rectangle<i32, Logical>,
    out_loc: Point<i32, Logical>,
) -> Rectangle<i32, Logical> {
    Rectangle::new(rect.loc - out_loc, rect.size)
}

/// Return `true` when a global logical rectangle intersects `out_geo` (strictly positive overlap).
pub fn rect_intersects_output(
    rect: Rectangle<i32, Logical>,
    out_geo: Rectangle<i32, Logical>,
) -> bool {
    rect.size.w > 0
        && rect.size.h > 0
        && out_geo.size.w > 0
        && out_geo.size.h > 0
        && rect.loc.x < out_geo.loc.x + out_geo.size.w
        && rect.loc.x + rect.size.w > out_geo.loc.x
        && rect.loc.y < out_geo.loc.y + out_geo.size.h
        && rect.loc.y + rect.size.h > out_geo.loc.y
}

/// Compute exact available SSD titlebar width between the left bezel and the active caption cluster.
pub fn compute_title_avail_w(frame_w: i32, is_max: bool, btn_state: [f32; 4]) -> i32 {
    let right_inset = if is_max { 6 } else { CAPTION_RIGHT_INSET };
    let lone_close = btn_state[1] <= 0.5 && btn_state[2] <= 0.5;
    let cluster_w = if lone_close {
        CAPTION_CLOSE_W
    } else {
        CAPTION_CLOSE_W + CAPTION_MAX_W + CAPTION_MIN_W
    } + right_inset
        + 12;
    let left_inset = if is_max { 4 } else { AERO_BEZEL_PX };
    (frame_w - left_inset - cluster_w).max(0)
}

fn scale_logical_rect_to_phys(
    rect: Rectangle<i32, Logical>,
    scale: Scale<f64>,
) -> Rectangle<i32, Physical> {
    Rectangle::new(
        Point::from((
            (rect.loc.x as f64 * scale.x).round() as i32,
            (rect.loc.y as f64 * scale.y).round() as i32,
        )),
        Size::from((
            (rect.size.w as f64 * scale.x).round().max(1.0) as i32,
            (rect.size.h as f64 * scale.y).round().max(1.0) as i32,
        )),
    )
}

#[allow(clippy::too_many_arguments)]
fn draw_atlas_sprite_to_frame(
    frame: &mut GlesFrame<'_, '_>,
    shaders: &AeroShaders,
    atlas_tex: &GlesTexture,
    atlas_sz: Size<i32, BufferCoord>,
    src_rect: [f32; 4],
    margins: [f32; 4],
    dst_logical: Rectangle<i32, Logical>,
    opacity: f32,
    target_scale: Scale<f64>,
    damage: &[Rectangle<i32, Physical>],
) {
    if dst_logical.size.w <= 0 || dst_logical.size.h <= 0 || opacity <= 0.004 {
        return;
    }
    let dst_phys = scale_logical_rect_to_phys(dst_logical, target_scale);
    let src_full = Rectangle::from_size(Size::from((atlas_sz.w as f64, atlas_sz.h as f64)));
    let _ = frame.render_texture_from_to(
        atlas_tex,
        src_full,
        dst_phys,
        damage,
        &[],
        Transform::Normal,
        1.0,
        Some(&shaders.aero_atlas_9slice),
        &[
            Uniform::new("u_atlas_size", [atlas_sz.w as f32, atlas_sz.h as f32]),
            Uniform::new("u_src_rect", src_rect),
            Uniform::new("u_dst_size", [dst_logical.size.w as f32, dst_logical.size.h as f32]),
            Uniform::new("u_margins", margins),
            Uniform::new("u_opacity", opacity.clamp(0.0, 1.0)),
        ],
    );
}

#[allow(clippy::too_many_arguments)]
fn draw_dwm_atlas_title_mist_to_frame(
    frame: &mut GlesFrame<'_, '_>,
    shaders: &AeroShaders,
    skin_cache: &AeroSkinCache,
    title_loc: Point<i32, Logical>,
    avail_w: i32,
    text_w: i32,
    has_icon: bool,
    is_focused: bool,
    target_scale: Scale<f64>,
    damage: &[Rectangle<i32, Physical>],
) {
    if text_w <= 0 {
        return;
    }
    let Some((ref atlas_tex, atlas_sz)) = skin_cache.dwm_atlas_tex else {
        return;
    };
    let Some((src55, sm55)) = skin_cache.dwm_atlas_manifest.part_state_rect(55, 0) else {
        return;
    };
    let pad_l = if has_icon { 28 } else { 12 };
    let x_off = (pad_l - 14).max(0);
    let mist_w = (text_w + 28).min((avail_w - x_off).max(24));
    let mist_rect = Rectangle::new(
        Point::from((title_loc.x + x_off, title_loc.y)),
        Size::from((mist_w, 34)),
    );
    draw_atlas_sprite_to_frame(
        frame,
        shaders,
        atlas_tex,
        atlas_sz,
        src55,
        sm55,
        mist_rect,
        if is_focused { 0.72 } else { 0.45 },
        target_scale,
        damage,
    );
}

/// Draw authentic Win7 `STREAM/971` caption cluster & top/side bevels directly into an offscreen
/// `GlesFrame` (`scene_tex` or live thumbnail FBO) in back-to-front order.
#[allow(clippy::too_many_arguments)]
fn draw_dwm_atlas_caption_cluster_to_frame(
    frame: &mut GlesFrame<'_, '_>,
    shaders: &AeroShaders,
    skin_cache: &AeroSkinCache,
    frame_rect: Rectangle<i32, Logical>,
    is_focused: bool,
    is_max: bool,
    hover_glow: [f32; 3],
    btn_state: [f32; 4],
    target_scale: Scale<f64>,
    damage: &[Rectangle<i32, Physical>],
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
    let pressed = btn_state[0].round() as i32;

    let btn_specs: Vec<(usize, u32, u32, Rectangle<i32, Logical>, bool)> = if lone_close {
        let part_bg = if is_focused { 9 } else { 10 };
        vec![(
            2,
            part_bg,
            13,
            Rectangle::new(Point::from((close_x0, btn_y)), Size::from((CAPTION_CLOSE_W, btn_h))),
            en_cls,
        )]
    } else {
        let p_min = if is_focused { 3 } else { 4 };
        let p_mid = if is_focused { 5 } else { 6 };
        let p_cls = if is_focused { 7 } else { 8 };
        let g_max = if is_max { 30 } else { 22 };
        vec![
            (
                0,
                p_min,
                26,
                Rectangle::new(Point::from((min_x0, btn_y)), Size::from((CAPTION_MIN_W, btn_h))),
                en_min,
            ),
            (
                1,
                p_mid,
                g_max,
                Rectangle::new(Point::from((max_x0, btn_y)), Size::from((CAPTION_MAX_W, btn_h))),
                en_max,
            ),
            (
                2,
                p_cls,
                13,
                Rectangle::new(Point::from((close_x0, btn_y)), Size::from((CAPTION_CLOSE_W, btn_h))),
                en_cls,
            ),
        ]
    };

    // Back-to-front Layer 5: Top bevel border (p=42) & side bevels (p=1)
    if !is_max && frame_rect.size.w > 48 && frame_rect.size.h > 48 {
        let bevel_state = if is_focused { 0 } else { 1 };
        if let Some((src, sm)) = manifest.part_state_rect(42, bevel_state) {
            let top_bevel = Rectangle::new(
                Point::from((frame_rect.loc.x, frame_rect.loc.y)),
                Size::from((frame_rect.size.w, 18.min(frame_rect.size.h))),
            );
            draw_atlas_sprite_to_frame(
                frame, shaders, atlas_tex, atlas_sz, src, sm, top_bevel,
                if is_focused { 0.34 } else { 0.18 }, target_scale, damage,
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
            let op = if is_focused { 0.28 } else { 0.16 };
            draw_atlas_sprite_to_frame(frame, shaders, atlas_tex, atlas_sz, src, sm, left_strip, op, target_scale, damage);
            draw_atlas_sprite_to_frame(frame, shaders, atlas_tex, atlas_sz, src, sm, right_strip, op, target_scale, damage);
        }
    }

    // Back-to-front Layer 4: Top specular bevel (`p=57` restored, `p=2` maximized)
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
            draw_atlas_sprite_to_frame(frame, shaders, atlas_tex, atlas_sz, src, sm, bevel_rect, op, target_scale, damage);
        }
    }

    // Back-to-front Layer 3: Outer radial hover bloom glows (`p=11` Close, `p=16` Min/Max)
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
            draw_atlas_sprite_to_frame(frame, shaders, atlas_tex, atlas_sz, src, sm, glow_rect, hov * 0.92, target_scale, damage);
        }
    }

    // Back-to-front Layer 2: 9-Slice Caption Button Capsules
    for &(idx, bg_part, _, rect, enabled) in &btn_specs {
        let is_pressed = enabled && pressed == (idx as i32 + 1);
        let hov = if enabled { hover_glow[idx].clamp(0.0, 1.0) } else { 0.0 };
        if !enabled {
            if let Some((src, sm)) = manifest.part_state_rect(bg_part, 3) {
                draw_atlas_sprite_to_frame(frame, shaders, atlas_tex, atlas_sz, src, sm, rect, 1.0, target_scale, damage);
            }
        } else if is_pressed {
            if let Some((src, sm)) = manifest.part_state_rect(bg_part, 2) {
                draw_atlas_sprite_to_frame(frame, shaders, atlas_tex, atlas_sz, src, sm, rect, 1.0, target_scale, damage);
            }
        } else {
            if hov < 0.99 {
                if let Some((src_n, sm_n)) = manifest.part_state_rect(bg_part, 0) {
                    draw_atlas_sprite_to_frame(frame, shaders, atlas_tex, atlas_sz, src_n, sm_n, rect, 1.0, target_scale, damage);
                }
            }
            if hov > 0.01 {
                if let Some((src_h, sm_h)) = manifest.part_state_rect(bg_part, 1) {
                    draw_atlas_sprite_to_frame(frame, shaders, atlas_tex, atlas_sz, src_h, sm_h, rect, hov, target_scale, damage);
                }
            }
        }
    }

    // Back-to-front Layer 1: Crisp 125% DPI Glyphs
    for &(idx, _, glyph_part, rect, enabled) in &btn_specs {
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
                if is_focused || hov > 0.2 { 1.0 } else { 0.78 }
            } else {
                0.45
            };
            draw_atlas_sprite_to_frame(
                frame,
                shaders,
                atlas_tex,
                atlas_sz,
                src,
                [0.0; 4],
                Rectangle::new(Point::from((gx, gy)), Size::from((gw, gh))),
                g_op,
                target_scale,
                damage,
            );
        }
    }
}

/// Per-output half-resolution FBO target pool generic over texture backing `T` (`GlesTexture` on GPU,
/// lightweight mock token in unit tests) so heterogeneous multi-monitor non-thrashing and lazy
/// dynamic >8..=16 slot allocation are verified directly against production allocation logic.
pub struct OutputBlurTargetPool<T> {
    pub out_size: Size<i32, Physical>,
    pub half_size: Size<i32, BufferCoord>,
    pub scene_tex: Option<T>,
    pub blur_h: Option<T>,
    pub taskbar_blur: Option<T>,
    pub window_blurs: Vec<T>,
    /// Number of base FBO (`scene_tex`/`blur_h`/`taskbar_blur`) allocations performed for this output.
    #[allow(dead_code)]
    pub reallocation_count: u64,
}

impl<T> Default for OutputBlurTargetPool<T> {
    fn default() -> Self {
        Self::new()
    }
}

impl<T> OutputBlurTargetPool<T> {
    pub fn new() -> Self {
        Self {
            out_size: Size::from((0, 0)),
            half_size: Size::from((0, 0)),
            scene_tex: None,
            blur_h: None,
            taskbar_blur: None,
            window_blurs: Vec::new(),
            reallocation_count: 0,
        }
    }

    /// Ensure half-res FBOs match `out_size` and lazily allocate/reclaim `window_blurs` up to
    /// `MAX_DYNAMIC_BLUR_SLOTS` (16). Returns `Ok(true)` if base FBOs were reallocated.
    pub fn ensure_targets<F, E>(
        &mut self,
        out_size: Size<i32, Physical>,
        needed_windows: usize,
        mut alloc_buf: F,
    ) -> std::result::Result<bool, E>
    where
        F: FnMut(Size<i32, BufferCoord>) -> std::result::Result<T, E>,
    {
        let clamped_out = Size::from((out_size.w.max(1), out_size.h.max(1)));
        let mut reallocated = false;
        if self.out_size != clamped_out || self.scene_tex.is_none() {
            let half = Size::from(((clamped_out.w / 2).max(64), (clamped_out.h / 2).max(64)));
            self.scene_tex = Some(alloc_buf(half)?);
            self.blur_h = Some(alloc_buf(half)?);
            self.taskbar_blur = Some(alloc_buf(half)?);
            self.window_blurs.clear();
            self.out_size = clamped_out;
            self.half_size = half;
            self.reallocation_count = self.reallocation_count.saturating_add(1);
            reallocated = true;
        }

        let (target_slots, reclaim_limit) = compute_dynamic_blur_slot_budget(needed_windows);
        while self.window_blurs.len() < target_slots {
            self.window_blurs.push(alloc_buf(self.half_size)?);
        }
        if self.window_blurs.len() > reclaim_limit {
            self.window_blurs.truncate(reclaim_limit);
        }
        Ok(reallocated)
    }
}

/// Keyed per-output blur FBO pool registry (`output_name -> OutputBlurTargetPool<T>`).
/// Prevents cross-monitor FBO thrashing across heterogeneous resolutions (e.g. `2560x1440` + `1920x1080`)
/// and releases disconnected outputs immediately via `retain_active_outputs` / `remove_output`.
pub struct PerOutputBlurPoolMap<T> {
    outputs: HashMap<String, OutputBlurTargetPool<T>>,
}

impl<T> Default for PerOutputBlurPoolMap<T> {
    fn default() -> Self {
        Self::new()
    }
}

impl<T> PerOutputBlurPoolMap<T> {
    pub fn new() -> Self {
        Self {
            outputs: HashMap::new(),
        }
    }

    pub fn ensure_for_output<F, E>(
        &mut self,
        output_name: &str,
        out_size: Size<i32, Physical>,
        needed_windows: usize,
        alloc_buf: F,
    ) -> std::result::Result<(bool, &mut OutputBlurTargetPool<T>), E>
    where
        F: FnMut(Size<i32, BufferCoord>) -> std::result::Result<T, E>,
    {
        let pool = self
            .outputs
            .entry(output_name.to_string())
            .or_insert_with(OutputBlurTargetPool::new);
        let reallocated = pool.ensure_targets(out_size, needed_windows, alloc_buf)?;
        Ok((reallocated, pool))
    }

    pub fn get(&self, output_name: &str) -> Option<&OutputBlurTargetPool<T>> {
        self.outputs.get(output_name)
    }

    pub fn get_mut(&mut self, output_name: &str) -> Option<&mut OutputBlurTargetPool<T>> {
        self.outputs.get_mut(output_name)
    }

    pub fn remove_output(&mut self, output_name: &str) -> bool {
        self.outputs.remove(output_name).is_some()
    }

    pub fn retain_active_outputs(&mut self, active_names: &HashSet<String>) {
        self.outputs.retain(|name, _| active_names.contains(name));
    }

    #[allow(dead_code)]
    pub fn len(&self) -> usize {
        self.outputs.len()
    }

    #[allow(dead_code)]
    pub fn is_empty(&self) -> bool {
        self.outputs.is_empty()
    }
}

struct OutputBlurCacheEntry {
    prepared: PreparedGlassBlurs,
    win_keys: Vec<AeroWindowKey>,
}

/// Reusable per-output 2-pass Separable Gaussian FBO pool + bounded aspect-preserving LRU snapshot cache.
pub struct AeroBlurPipeline {
    /// Per-output FBO pipelines keyed by output name (zero thrashing on heterogeneous multi-monitor!).
    output_pools: PerOutputBlurPoolMap<GlesTexture>,
    /// Per-output cached `PreparedGlassBlurs` reused across cursor-only frames (`blur_dirty == false`).
    output_caches: HashMap<String, OutputBlurCacheEntry>,
    /// Live & minimized window snapshots (`AeroWindowKey` -> composite texture).
    pub thumbnails: HashMap<AeroWindowKey, GlesTexture>,
    /// Exact occupied aspect-preserved sub-rect inside each thumbnail texture.
    pub thumb_src_rects: HashMap<AeroWindowKey, Rectangle<f64, Logical>>,
    /// Backing texture dimensions (`320x200` minimized LRU or `640x400` live/transition mirror).
    pub thumb_tex_dims: HashMap<AeroWindowKey, Size<i32, BufferCoord>>,
    /// Last captured `AeroWindowMeta::surface_commit_gen` per window (commit-driven refresh!).
    thumb_captured_gen: HashMap<AeroWindowKey, u64>,
    thumb_lru: HashMap<AeroWindowKey, u64>,
    thumb_clock: u64,
    /// Retained snapshots of recently closed windows while their 150ms 3D close ghost plays out.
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
            output_pools: PerOutputBlurPoolMap::new(),
            output_caches: HashMap::new(),
            thumbnails: HashMap::new(),
            thumb_src_rects: HashMap::new(),
            thumb_tex_dims: HashMap::new(),
            thumb_captured_gen: HashMap::new(),
            thumb_lru: HashMap::new(),
            thumb_clock: 0,
            closing_snapshots: HashMap::new(),
            closing_src_rects: HashMap::new(),
        }
    }

    /// Release GPU blur FBOs & cursor cache for a disconnected output immediately.
    pub fn remove_output(&mut self, output_name: &str) {
        self.output_pools.remove_output(output_name);
        self.output_caches.remove(output_name);
    }

    /// Prune blur FBOs for any output no longer present in `active_names`.
    pub fn retain_active_outputs(&mut self, active_names: &HashSet<String>) {
        self.output_pools.retain_active_outputs(active_names);
        self.output_caches.retain(|name, _| active_names.contains(name));
    }

    /// Synchronize active per-output blur pools with the live `Space<Window>` output topology.
    pub fn prune_active_outputs_from_space(
        &mut self,
        space: &smithay::desktop::Space<Window>,
        current_output_name: &str,
    ) {
        let mut active: HashSet<String> = space.outputs().map(|o| o.name()).collect();
        active.insert(current_output_name.to_string());
        self.retain_active_outputs(&active);
    }

    /// Return a window's cached thumbnail texture and its exact aspect-preserved source rectangle.
    pub fn thumbnail_for(&self, key: &AeroWindowKey) -> Option<(&GlesTexture, Rectangle<f64, Logical>)> {
        let (tex, src, _) = self.thumbnail_info_for(key)?;
        Some((tex, src))
    }

    /// Return `(texture, occupied_src_rect, backing_tex_dims)` for UV-crop-aware Peek / Alt+Tab / Flip 3D rendering.
    pub fn thumbnail_info_for(
        &self,
        key: &AeroWindowKey,
    ) -> Option<(&GlesTexture, Rectangle<f64, Logical>, Size<i32, BufferCoord>)> {
        let tex = self.thumbnails.get(key)?;
        let dims = self
            .thumb_tex_dims
            .get(key)
            .copied()
            .unwrap_or_else(|| Size::from((THUMB_W, THUMB_H)));
        let src = self
            .thumb_src_rects
            .get(key)
            .copied()
            .unwrap_or_else(|| Rectangle::from_size(Size::from((dims.w as f64, dims.h as f64))));
        Some((tex, src, dims))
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

    fn ensure_targets_for_output(
        &mut self,
        renderer: &mut GlesRenderer,
        out_name: &str,
        out_size: Size<i32, Physical>,
        needed_windows: usize,
    ) -> Result<()> {
        let (reallocated, _) = self.output_pools.ensure_for_output(
            out_name,
            out_size,
            needed_windows,
            |half| {
                renderer
                    .create_buffer(Fourcc::Abgr8888, half)
                    .context("create_buffer blur FBO target failed")
            },
        )?;
        if reallocated {
            self.output_caches.remove(out_name);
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
                    self.thumb_tex_dims.remove(&ghost.key);
                    self.thumb_captured_gen.remove(&ghost.key);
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
            self.thumb_tex_dims.remove(&k);
            self.thumb_captured_gen.remove(&k);
            self.thumb_lru.remove(&k);
        }
    }

    /// Commit-driven aspect-preserving live GPU mirror capture (`CThumbnailVisual`):
    /// - Refreshes visible live previews cleanly whenever `surface_commit_gen` advances (zero frame%6 churn!).
    /// - Uses crisp `640x400` mirrors for non-minimized active previews / Flip 3D / morph / close transitions,
    ///   while keeping `320x200` LRU snapshots for minimized windows.
    /// - Composites complete Win7 SSD chrome (titlebar text, 20x20 app icon, `p=55` mist, and `STREAM/971`
    ///   caption cluster) inside the thumbnail FBO so zero blank titlebars ever appear!
    #[allow(clippy::too_many_arguments)]
    pub fn capture_needed_thumbnails(
        &mut self,
        state: &mut Aero7DwmState,
        renderer: &mut GlesRenderer,
        shaders: &AeroShaders,
        title_cache: &mut TitleTextCache,
        skin_cache: &AeroSkinCache,
    ) {
        self.transfer_closing_snapshots(state);

        let live_keys: HashSet<AeroWindowKey> = state
            .space
            .elements()
            .filter_map(Aero7DwmState::window_key)
            .collect();
        self.thumbnails.retain(|k, _| live_keys.contains(k));
        self.thumb_src_rects.retain(|k, _| live_keys.contains(k));
        self.thumb_tex_dims.retain(|k, _| live_keys.contains(k));
        self.thumb_captured_gen.retain(|k, _| live_keys.contains(k));
        self.thumb_lru.retain(|k, _| live_keys.contains(k));

        // Flip 3D projective trapezoid warping requires an offscreen texture refreshed on commit.
        // Aero Peek and Classic 2D Alt+Tab render live non-minimized windows zero-copy directly
        // from `WaylandSurfaceRenderElement` at native 75Hz (skipping redundant 640x400 FBO copies!).
        let live_fbo_refresh_active = state.flip3d.is_visible();

        let windows: Vec<Window> = state.space.elements().cloned().collect();
        let focused_key = state.focused_window_key();
        let (glass_chroma, glass_balances) = state.shell.settings.win7_glass_uniforms();
        let has_dwm_atlas = skin_cache.dwm_atlas_tex.is_some();

        for win in &windows {
            let Some(key) = Aero7DwmState::window_key(win) else {
                continue;
            };
            let (is_min, needs_refresh, is_min_glide, is_anim, commit_gen) = state
                .window_meta
                .get(&key)
                .map(|m| {
                    (
                        m.minimized,
                        m.needs_snapshot_refresh,
                        matches!(m.anim, Some(WindowAnim::MinimizeGlide { .. })),
                        m.anim.is_some(),
                        m.surface_commit_gen,
                    )
                })
                .unwrap_or((false, false, false, false, 0));

            let has_existing = self.thumbnails.contains_key(&key);
            if is_min && !needs_refresh && !(is_min_glide && !has_existing) {
                // Keep pre-minimize snapshot intact for minimized Aero Peek / Unminimize!
                continue;
            }

            let high_res_needed = live_fbo_refresh_active || is_anim || needs_refresh;
            let target_buf_size = target_thumb_dims(is_min, high_res_needed);
            let dims_mismatch = self.thumb_tex_dims.get(&key).copied() != Some(target_buf_size);
            let commit_dirty = !is_min
                && live_fbo_refresh_active
                && self.thumb_captured_gen.get(&key).copied() != Some(commit_gen);

            let should_capture = needs_refresh
                || !has_existing
                || commit_dirty
                || (is_anim && !has_existing)
                || (!is_min && high_res_needed && dims_mismatch);
            if !should_capture {
                continue;
            }

            if !has_existing || dims_mismatch {
                if !has_existing {
                    while self.thumbnails.len() >= MAX_THUMBNAILS {
                        self.evict_lru_thumbnail(state);
                    }
                }
                if let Ok(tex) = renderer.create_buffer(Fourcc::Abgr8888, target_buf_size) {
                    self.thumbnails.insert(key.clone(), tex);
                    self.thumb_tex_dims.insert(key.clone(), target_buf_size);
                } else {
                    continue;
                }
            }

            let thumb_phys = Size::from((target_buf_size.w, target_buf_size.h));
            let full_damage = [Rectangle::from_size(thumb_phys)];

            let bbox = win.geometry();
            let cw = bbox.size.w.max(160);
            let ch = bbox.size.h.max(100);
            let uses_ssd = state.window_uses_ssd(win);
            let is_max = state.is_window_maximized(win);
            let is_focused = focused_key.as_ref() == Some(&key);

            let bezel = if uses_ssd && !is_max { AERO_BEZEL_PX } else { 0 };
            let title_h = if uses_ssd { AERO_TITLEBAR_H_PX } else { 0 };
            let total_w_i = (cw + bezel * 2).max(160);
            let total_h_i = (ch + title_h + bezel).max(100);
            let total_w = total_w_i as f64;
            let total_h = total_h_i as f64;
            let (fit_scale, fit_w, fit_h) =
                compute_aspect_fit(total_w, total_h, target_buf_size.w, target_buf_size.h);
            let thumb_scale = Scale::from((fit_scale, fit_scale));
            let origin = Point::from((
                ((bezel - bbox.loc.x) as f64 * fit_scale).round() as i32,
                ((title_h - bbox.loc.y) as f64 * fit_scale).round() as i32,
            ));

            let elems: Vec<WaylandSurfaceRenderElement<GlesRenderer>> =
                win.render_elements(renderer, origin, thumb_scale, 1.0);
            let ext = state.window_extended_margins(win, Size::from((cw, ch)));
            let btn_state = state.window_btn_state_uniform(win);
            let hover_glow = state.window_hover_glow(win);
            let local_frame = Rectangle::from_size(Size::from((total_w_i, total_h_i)));
            let dark_glass = is_dark_title_glass(is_max, glass_chroma, glass_balances[2]);

            // Build title+icon MemoryRenderBufferRenderElement BEFORE binding the thumbnail FBO!
            let left_inset = if is_max { 4 } else { AERO_BEZEL_PX };
            let title_loc = Point::from((left_inset, 1));
            let avail_w = compute_title_avail_w(total_w_i, is_max, btn_state);
            let (title_el_opt, title_text_w, title_has_icon) = if uses_ssd && avail_w >= 24 {
                let title_text = state.window_title(win);
                let app_id = state.window_app_id(win);
                let has_ic = !app_id.trim().is_empty();
                if let Some((title_buf, tw)) = title_cache.get_or_render_with_icon_measured(
                    &title_text,
                    Some(&app_id),
                    avail_w,
                    is_focused,
                    dark_glass,
                ) {
                    let el = MemoryRenderBufferRenderElement::from_buffer(
                        renderer,
                        Point::from((title_loc.x as f64 * fit_scale, title_loc.y as f64 * fit_scale)),
                        title_buf,
                        Some(1.0),
                        None,
                        None,
                        Kind::Unspecified,
                    )
                    .ok();
                    (el, tw, has_ic)
                } else {
                    (None, 0, has_ic)
                }
            } else {
                (None, 0, false)
            };

            if let Some(tex) = self.thumbnails.get_mut(&key) {
                if let Ok(mut fb) = renderer.bind(tex) {
                    if let Ok(mut frame) = renderer.render(&mut fb, thumb_phys, Transform::Normal) {
                        let _ = frame.clear([0.0, 0.0, 0.0, 0.0].into(), &full_damage);
                        if uses_ssd {
                            let frame_el = PixelShaderElement::new(
                                shaders.aero_frame_fallback.clone(),
                                local_frame,
                                None,
                                1.0,
                                vec![
                                    Uniform::new("u_origin", [0.0f32, 0.0f32]),
                                    Uniform::new("u_shadow_pad", 0.0f32),
                                    Uniform::new("u_focused", if is_focused { 1.0f32 } else { 0.0f32 }),
                                    Uniform::new("u_maximized", if is_max { 1.0f32 } else { 0.0f32 }),
                                    Uniform::new("u_hover_glow", hover_glow),
                                    Uniform::new("u_btn_state", btn_state),
                                    Uniform::new("u_radius", if is_max { 0.0f32 } else { AERO_CORNER_RADIUS_PX }),
                                    Uniform::new("u_title_h", title_h as f32),
                                    Uniform::new("u_bezel", bezel as f32),
                                    Uniform::new("u_ext_margins", ext),
                                    Uniform::new("u_has_ssd", 1.0f32),
                                    Uniform::new("u_tint_rgb", glass_chroma),
                                    Uniform::new("u_glass_balances", glass_balances),
                                    Uniform::new(
                                        "u_draw_proc_caption",
                                        if has_dwm_atlas { 0.0f32 } else { 1.0f32 },
                                    ),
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
                        if uses_ssd {
                            if !is_max && !dark_glass && has_dwm_atlas {
                                draw_dwm_atlas_title_mist_to_frame(
                                    &mut frame,
                                    shaders,
                                    skin_cache,
                                    title_loc,
                                    avail_w,
                                    title_text_w,
                                    title_has_icon,
                                    is_focused,
                                    thumb_scale,
                                    &full_damage,
                                );
                            }
                            if let Some(ref t_el) = title_el_opt {
                                let tsrc = t_el.src();
                                let tdst = t_el.geometry(thumb_scale);
                                let _ = t_el.draw(&mut frame, tsrc, tdst, &full_damage, &[]);
                            }
                            if has_dwm_atlas {
                                draw_dwm_atlas_caption_cluster_to_frame(
                                    &mut frame,
                                    shaders,
                                    skin_cache,
                                    local_frame,
                                    is_focused,
                                    is_max,
                                    hover_glow,
                                    btn_state,
                                    thumb_scale,
                                    &full_damage,
                                );
                            }
                        }
                        let _ = frame.finish();
                    }
                }
            }

            self.thumb_clock = self.thumb_clock.wrapping_add(1);
            self.thumb_lru.insert(key.clone(), self.thumb_clock);
            self.thumb_captured_gen.insert(key.clone(), commit_gen);
            self.thumb_src_rects.insert(
                key.clone(),
                Rectangle::from_size(Size::from((fit_w as f64, fit_h as f64))),
            );
            if let Some(meta) = state.window_meta.get_mut(&key) {
                meta.needs_snapshot_refresh = false;
            }
        }
    }

    /// Run true 2-pass Separable 13-tap Hardware-Bilinear Gaussian Blur clipped to `roi_rects`
    /// (`empty` = full-screen fallback; H-pass scissored to ROI inflated ±6px in Y, V-pass to exact ROI).
    fn run_separable_gaussian(
        renderer: &mut GlesRenderer,
        shaders: &AeroShaders,
        scene_tex: &GlesTexture,
        blur_h: &mut GlesTexture,
        dst: &mut GlesTexture,
        half_size: Size<i32, BufferCoord>,
        radius_scale: f32,
        roi_rects: &[Rectangle<i32, Physical>],
    ) -> Result<()> {
        let phys = Size::from((half_size.w.max(1), half_size.h.max(1)));
        let dst_rect = Rectangle::from_size(phys);
        let src_rect = Rectangle::from_size(Size::from((half_size.w as f64, half_size.h as f64)));

        let v_damage = if roi_rects.is_empty() {
            vec![dst_rect]
        } else {
            let clamped = clamp_physical_roi(roi_rects, phys);
            if clamped.is_empty() {
                vec![dst_rect]
            } else {
                clamped
            }
        };
        let h_damage = if roi_rects.is_empty() {
            vec![dst_rect]
        } else {
            inflate_and_clamp_roi_y(&v_damage, BLUR_ROI_H_INFLATE_Y, phys)
        };

        // Pass 1: Horizontal 13-tap Gaussian (7 bilinear taps) scissored to Y-inflated ROI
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
                    &h_damage,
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

        // Pass 2: Vertical 13-tap Gaussian (7 bilinear taps) scissored to exact clamped ROI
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
                    &v_damage,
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
        title_cache: &mut TitleTextCache,
        skin_cache: &AeroSkinCache,
        wallpaper_tex: Option<&GlesTexture>,
        desktop_icons_buf: Option<&MemoryRenderBuffer>,
        blur_dirty: bool,
    ) -> Result<PreparedGlassBlurs> {
        let out_geo = state
            .space
            .output_geometry(output)
            .unwrap_or_else(|| Rectangle::from_size(Size::from((1600, 960))));
        let scale = output.current_scale().fractional_scale();
        let raw_phys: Size<i32, Physical> = out_geo.size.to_physical_precise_round(scale);
        let out_phys = Size::from((raw_phys.w.max(1), raw_phys.h.max(1)));
        let out_name = output.name();

        // Keep per-output blur FBO registry strictly bounded to connected active outputs!
        self.prune_active_outputs_from_space(&state.space, &out_name);

        let visible_windows: Vec<Window> = state
            .space
            .elements()
            .filter(|w| {
                if state.is_window_minimized(w) {
                    return false;
                }
                let Some(loc) = state.space.element_location(w) else {
                    return false;
                };
                let bbox = w.geometry();
                let client_size = if bbox.size.w > 0 && bbox.size.h > 0 {
                    bbox.size
                } else {
                    Size::from((640, 420))
                };
                let uses_ssd = state.window_uses_ssd(w);
                let is_max = state.is_window_maximized(w);
                let outer = if uses_ssd {
                    SsdFrameGeometry::from_client_rect_ex(loc, client_size, is_max).outer
                } else {
                    Rectangle::new(loc, client_size)
                };
                rect_intersects_output(outer, out_geo)
            })
            .cloned()
            .collect();
        let visible_keys: Vec<AeroWindowKey> = visible_windows
            .iter()
            .filter_map(Aero7DwmState::window_key)
            .collect();

        // On-demand aspect-preserving thumbnail capture (skips completely when idle!)
        self.capture_needed_thumbnails(state, renderer, shaders, title_cache, skin_cache);

        // Fast-path: Per-output cursor-only motion frame — reuse cached blur FBO textures in 0.00ms!
        if !blur_dirty {
            let size_ok = self
                .output_pools
                .get(&out_name)
                .map(|p| p.out_size == out_phys)
                .unwrap_or(false);
            if size_ok {
                if let Some(cache_entry) = self.output_caches.get(&out_name) {
                    if cache_entry.win_keys == visible_keys {
                        return Ok(cache_entry.prepared.clone());
                    }
                }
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
            let is_or = meta.map(|m| m.is_override_redirect).unwrap_or(false);
            let ext = state.window_extended_margins(win, client_size);
            // Any non-animating, non-sheet opaque window (fullscreen, maximized, OR restored!)
            // contributes its opaque client interior rect to front-to-back occlusion culling!
            let opaque_rect = window_opaque_occluder_rect(
                loc,
                client_size,
                ext,
                is_fs,
                is_sheet,
                is_anim,
                is_or,
            );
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

        self.ensure_targets_for_output(renderer, &out_name, out_phys, non_occluded_glass_count)?;
        let pool = self
            .output_pools
            .get_mut(&out_name)
            .context("per-output blur pool missing after ensure")?;
        let slot_plan = assign_blur_slots(non_occluded_glass_count, pool.window_blurs.len());
        let has_slot_overflow = non_occluded_glass_count > pool.window_blurs.len();

        let half_size = pool.half_size;
        let half_scale = Scale::from((
            half_size.w as f64 / out_geo.size.w.max(1) as f64,
            half_size.h as f64 / out_geo.size.h.max(1) as f64,
        ));
        let half_phys = Size::from((half_size.w.max(1), half_size.h.max(1)));
        let full_half_damage = [Rectangle::from_size(half_phys)];
        let (glass_chroma, glass_balances) = state.shell.settings.win7_glass_uniforms();
        let afterglow_rgb = state.shell.settings.win7_afterglow_rgb();
        let has_dwm_atlas = skin_cache.dwm_atlas_tex.is_some();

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
            let scene_tex = pool.scene_tex.as_mut().context("scene_tex not allocated")?;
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
        //    (translated to output-local coordinates with full W1 chrome: titlebar text, icon & STREAM/971 caption!)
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
            let uses_ssd = state.window_uses_ssd(win);
            let needs_glass = state.window_needs_glass(win);
            let ext = state.window_extended_margins(win, client_size);
            let (is_sheet, bb_rects): (bool, Vec<Rectangle<i32, Logical>>) = state
                .window_meta
                .get(&win_key)
                .map(|m| {
                    let sheet = m.extended_margins.is_sheet_of_glass()
                        || (m.blur_behind && m.blur_behind_rects.is_empty());
                    (sheet, m.blur_behind_rects.clone())
                })
                .unwrap_or((false, Vec::new()));
            let local_loc = loc - out_geo.loc;
            let local_frame = if uses_ssd {
                SsdFrameGeometry::from_client_rect_ex(local_loc, client_size, is_max).outer
            } else {
                Rectangle::new(local_loc, client_size)
            };
            let mut this_win_blur: Option<GlesTexture> = None;

            if needs_glass && plan_idx < slot_plan.len() {
                let action = slot_plan[plan_idx];
                plan_idx += 1;
                match action {
                    BlurSlotAction::RenderInto(slot) => {
                        // Win7 SP1 measured sigma: Active = 3.54px (FWHM=8px), Backdrop = 3.01px (FWHM=6px)
                        let radius_scale = if is_focused { 1.01f32 } else { 0.86f32 };
                        // Slot 0 under >8-window overflow is reused read-only by multiple windows -> blur full screen;
                        // otherwise clip strictly to this window's decomposed glass border ring / blur-behind ROI!
                        let roi_phys = if slot == 0 && has_slot_overflow {
                            Vec::new()
                        } else {
                            let roi_logical = decompose_window_glass_roi(
                                local_frame,
                                local_loc,
                                client_size,
                                ext,
                                is_sheet,
                                &bb_rects,
                                uses_ssd,
                            );
                            logical_rects_to_half_physical(&roi_logical, out_geo.size, half_size)
                        };
                        let scene_tex = pool.scene_tex.as_ref().context("scene_tex missing")?;
                        let blur_h = pool.blur_h.as_mut().context("blur_h missing")?;
                        let dst = &mut pool.window_blurs[slot];

                        Self::run_separable_gaussian(
                            renderer,
                            shaders,
                            scene_tex,
                            blur_h,
                            dst,
                            half_size,
                            radius_scale,
                            &roi_phys,
                        )?;
                        let cloned = dst.clone();
                        prepared_windows.push((win_key.clone(), cloned.clone()));
                        this_win_blur = Some(cloned);
                    }
                    BlurSlotAction::ReuseReadOnly(slot) => {
                        if let Some(existing) = pool.window_blurs.get(slot) {
                            let cloned = existing.clone();
                            prepared_windows.push((win_key.clone(), cloned.clone()));
                            this_win_blur = Some(cloned);
                        }
                    }
                }
            }

            let render_origin = local_loc - bbox.loc;
            let surface_origin_half = Point::from((
                (render_origin.x as f64 * half_scale.x).round() as i32,
                (render_origin.y as f64 * half_scale.y).round() as i32,
            ));
            let win_elems: Vec<WaylandSurfaceRenderElement<GlesRenderer>> =
                win.render_elements(renderer, surface_origin_half, half_scale, 1.0);

            let glow = state.window_hover_glow(win);
            let btn_state = state.window_btn_state_uniform(win);
            let dark_glass = is_dark_title_glass(is_max, glass_chroma, glass_balances[2]);
            let left_inset = if is_max { 4 } else { AERO_BEZEL_PX };
            let title_loc = Point::from((local_frame.loc.x + left_inset, local_frame.loc.y + 1));
            let avail_w = compute_title_avail_w(local_frame.size.w, is_max, btn_state);
            let (title_el_opt, title_text_w, title_has_icon) = if uses_ssd && avail_w >= 24 {
                let title_text = state.window_title(win);
                let app_id = state.window_app_id(win);
                let has_ic = !app_id.trim().is_empty();
                if let Some((title_buf, tw)) = title_cache.get_or_render_with_icon_measured(
                    &title_text,
                    Some(&app_id),
                    avail_w,
                    is_focused,
                    dark_glass,
                ) {
                    let el = MemoryRenderBufferRenderElement::from_buffer(
                        renderer,
                        Point::from((
                            title_loc.x as f64 * half_scale.x,
                            title_loc.y as f64 * half_scale.y,
                        )),
                        title_buf,
                        Some(1.0),
                        None,
                        None,
                        Kind::Unspecified,
                    )
                    .ok();
                    (el, tw, has_ic)
                } else {
                    (None, 0, has_ic)
                }
            } else {
                (None, 0, false)
            };

            let scene_tex = pool.scene_tex.as_mut().context("scene_tex missing")?;
            let mut fb = renderer.bind(scene_tex).context("bind scene_tex for window failed")?;
            let mut frame = renderer
                .render(&mut fb, half_phys, Transform::Normal)
                .context("render scene_tex window failed")?;

            if let Some(blur_tex) = this_win_blur {
                let bezel = if uses_ssd && !is_max { AERO_BEZEL_PX as f32 } else { 0.0f32 };
                let bw = half_size.w as f64;
                let bh = half_size.h as f64;
                let draw_proc_caption = if uses_ssd && has_dwm_atlas { 0.0f32 } else { 1.0f32 };
                let multi_bb = !uses_ssd
                    && state
                        .window_meta
                        .get(&win_key)
                        .map(|m| m.blur_behind && !m.extended_margins.is_active() && !m.blur_behind_rects.is_empty())
                        .unwrap_or(false);
                let glass_rects: Vec<(Rectangle<i32, Logical>, [f32; 4])> = if multi_bb {
                    bb_rects
                        .iter()
                        .filter_map(|br| {
                            let rw = br.size.w.min(client_size.w - br.loc.x);
                            let rh = br.size.h.min(client_size.h - br.loc.y);
                            (rw > 0 && rh > 0).then(|| {
                                let r = Rectangle::new(
                                    Point::from((local_loc.x + br.loc.x, local_loc.y + br.loc.y)),
                                    Size::from((rw, rh)),
                                );
                                (r, [rw as f32, rw as f32, rh as f32, rh as f32])
                            })
                        })
                        .collect()
                } else {
                    vec![(local_frame, ext)]
                };

                for (g_rect, g_ext) in glass_rects {
                    let dst_half = scale_logical_rect_to_phys(g_rect, half_scale);
                    let src_h = Rectangle::new(
                        Point::from((
                            g_rect.loc.x as f64 * (bw / out_geo.size.w.max(1) as f64),
                            g_rect.loc.y as f64 * (bh / out_geo.size.h.max(1) as f64),
                        )),
                        Size::from((
                            g_rect.size.w as f64 * (bw / out_geo.size.w.max(1) as f64),
                            g_rect.size.h as f64 * (bh / out_geo.size.h.max(1) as f64),
                        )),
                    );
                    let uv_min = [(src_h.loc.x / bw) as f32, (src_h.loc.y / bh) as f32];
                    let uv_size = [(src_h.size.w / bw) as f32, (src_h.size.h / bh) as f32];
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
                            Uniform::new("u_total_size", [g_rect.size.w as f32, g_rect.size.h as f32]),
                            Uniform::new("u_origin", [g_rect.loc.x as f32, g_rect.loc.y as f32]),
                            Uniform::new("u_shadow_pad", 0.0f32),
                            Uniform::new("u_focused", if is_focused { 1.0f32 } else { 0.0f32 }),
                            Uniform::new("u_maximized", if is_max { 1.0f32 } else { 0.0f32 }),
                            Uniform::new("u_hover_glow", glow),
                            Uniform::new("u_btn_state", btn_state),
                            Uniform::new("u_radius", if is_max { 0.0f32 } else { AERO_CORNER_RADIUS_PX }),
                            Uniform::new("u_title_h", if uses_ssd { AERO_TITLEBAR_H_PX as f32 } else { 0.0f32 }),
                            Uniform::new("u_bezel", bezel),
                            Uniform::new("u_ext_margins", g_ext),
                            Uniform::new("u_has_ssd", if uses_ssd { 1.0f32 } else { 0.0f32 }),
                            Uniform::new("u_tint_rgb", glass_chroma),
                            Uniform::new("u_afterglow_rgb", afterglow_rgb),
                            Uniform::new("u_glass_balances", glass_balances),
                            Uniform::new("u_ext_refl", 0.0f32),
                            Uniform::new("u_draw_proc_caption", draw_proc_caption),
                            Uniform::new("u_draw_shadow", 0.0f32),
                        ],
                    );
                }
            }

            for el in win_elems.iter().rev() {
                let src = el.src();
                let dst = el.geometry(half_scale);
                let _ = el.draw(&mut frame, src, dst, &full_half_damage, &[]);
            }
            if uses_ssd {
                if !is_max && !dark_glass && has_dwm_atlas {
                    draw_dwm_atlas_title_mist_to_frame(
                        &mut frame,
                        shaders,
                        skin_cache,
                        title_loc,
                        avail_w,
                        title_text_w,
                        title_has_icon,
                        is_focused,
                        half_scale,
                        &full_half_damage,
                    );
                }
                if let Some(ref t_el) = title_el_opt {
                    let tsrc = t_el.src();
                    let tdst = t_el.geometry(half_scale);
                    let _ = t_el.draw(&mut frame, tsrc, tdst, &full_half_damage, &[]);
                }
                if has_dwm_atlas {
                    draw_dwm_atlas_caption_cluster_to_frame(
                        &mut frame,
                        shaders,
                        skin_cache,
                        local_frame,
                        is_focused,
                        is_max,
                        glow,
                        btn_state,
                        half_scale,
                        &full_half_damage,
                    );
                }
            }
            let _ = frame.finish().context("finish window scene_tex failed")?;
        }

        // 3. Final ROI-clipped 2-pass Separable Gaussian blur for Superbar + open Shell Overlays
        {
            let shell_roi_logical = compute_shell_blur_roi(state, out_geo.size);
            let shell_roi_phys = logical_rects_to_half_physical(&shell_roi_logical, out_geo.size, half_size);
            let scene_tex = pool.scene_tex.as_ref().context("scene_tex missing")?;
            let blur_h = pool.blur_h.as_mut().context("blur_h missing")?;
            let taskbar_blur = pool.taskbar_blur.as_mut().context("taskbar_blur missing")?;

            Self::run_separable_gaussian(
                renderer,
                shaders,
                scene_tex,
                blur_h,
                taskbar_blur,
                half_size,
                1.01,
                &shell_roi_phys,
            )?;
        }

        let result = PreparedGlassBlurs {
            blur_tex_size: half_size,
            taskbar_blur: pool
                .taskbar_blur
                .as_ref()
                .context("taskbar_blur missing")?
                .clone(),
            window_blurs: prepared_windows,
        };
        self.output_caches.insert(
            out_name,
            OutputBlurCacheEntry {
                prepared: result.clone(),
                win_keys: visible_keys,
            },
        );
        Ok(result)
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn test_assign_blur_slots_never_overwrites_earlier_slot() {
        // <= 16 windows: every window 0..16 gets its own dedicated dynamic slot without slot-0 aliasing!
        let p8 = assign_blur_slots(8, BASE_PER_WINDOW_BLUR_SLOTS);
        assert_eq!(p8.len(), 8);
        for (i, act) in p8.iter().enumerate() {
            assert_eq!(*act, BlurSlotAction::RenderInto(i));
        }

        let p16 = assign_blur_slots(16, MAX_DYNAMIC_BLUR_SLOTS);
        assert_eq!(p16.len(), 16);
        for (i, act) in p16.iter().enumerate() {
            assert_eq!(*act, BlurSlotAction::RenderInto(i));
        }

        // 20 windows (> 16 dynamic ceiling): slot 0 written ONCE, reused read-only by overflow 1..5,
        // and topmost 15 windows get dedicated slots 1..=15 with ZERO duplicate writes!
        let p20 = assign_blur_slots(20, MAX_DYNAMIC_BLUR_SLOTS);
        assert_eq!(p20.len(), 20);
        let mut written_slots = HashSet::new();
        for act in &p20 {
            if let BlurSlotAction::RenderInto(s) = *act {
                assert!(written_slots.insert(s), "slot {s} overwritten twice in same frame!");
                assert!(s < MAX_DYNAMIC_BLUR_SLOTS);
            }
        }
        assert_eq!(written_slots.len(), MAX_DYNAMIC_BLUR_SLOTS);
        assert_eq!(p20[0], BlurSlotAction::RenderInto(0));
        assert_eq!(p20[1], BlurSlotAction::ReuseReadOnly(0));
        assert_eq!(p20[4], BlurSlotAction::ReuseReadOnly(0));
        assert_eq!(p20[5], BlurSlotAction::RenderInto(1));
        assert_eq!(p20[19], BlurSlotAction::RenderInto(15));
    }

    #[test]
    fn test_dynamic_blur_slots_allocate_0_to_16_without_slot0_aliasing_and_reclaim() {
        let mut pool: OutputBlurTargetPool<Size<i32, BufferCoord>> = OutputBlurTargetPool::new();
        let out_2k = Size::from((2560, 1440));
        let mut alloc_calls = 0usize;
        let mut mk = |half: Size<i32, BufferCoord>| -> Result<Size<i32, BufferCoord>> {
            alloc_calls += 1;
            Ok(half)
        };

        // Normal <= 8 desktop (5 windows): lazily allocates ONLY 5 slots (ZERO extra VRAM beyond demand!)
        let realloc1 = pool.ensure_targets(out_2k, 5, &mut mk).expect("alloc 5");
        assert!(realloc1);
        assert_eq!(pool.window_blurs.len(), 5);
        assert_eq!(pool.reallocation_count, 1);

        // Scaling up to 16 stacked glass windows allocates slots 5..16 on demand without reallocating base FBOs!
        let realloc2 = pool.ensure_targets(out_2k, 16, &mut mk).expect("alloc 16");
        assert!(!realloc2);
        assert_eq!(pool.reallocation_count, 1);
        assert_eq!(pool.window_blurs.len(), 16);
        let plan16 = assign_blur_slots(16, pool.window_blurs.len());
        for (i, action) in plan16.iter().enumerate() {
            assert_eq!(
                *action,
                BlurSlotAction::RenderInto(i),
                "window {i} in 0..16 must get dedicated slot without slot-0 aliasing"
            );
        }

        // Requesting >16 caps strictly at MAX_DYNAMIC_BLUR_SLOTS (16) for GTX 750 Ti VRAM safety
        let realloc3 = pool.ensure_targets(out_2k, 22, &mut mk).expect("cap 16");
        assert!(!realloc3);
        assert_eq!(pool.window_blurs.len(), MAX_DYNAMIC_BLUR_SLOTS);

        // Dropping back to 6 windows reclaims slots 6..16 immediately; dropping to 2 keeps warm floor of 4
        let _ = pool.ensure_targets(out_2k, 6, &mut mk).expect("reclaim to 6");
        assert_eq!(pool.window_blurs.len(), 6);
        let _ = pool.ensure_targets(out_2k, 2, &mut mk).expect("reclaim to floor 4");
        assert_eq!(pool.window_blurs.len(), 4);
        assert!(alloc_calls >= 3 + 16);
    }

    #[test]
    fn test_per_output_blur_pool_heterogeneous_resolutions_never_thrash_and_cleanup_disconnected() {
        let mut map: PerOutputBlurPoolMap<Size<i32, BufferCoord>> = PerOutputBlurPoolMap::new();
        let mon_2k = Size::from((2560, 1440));
        let mon_fhd = Size::from((1920, 1080));
        let mut total_allocs = 0usize;

        // Frame 1: initialize heterogeneous dual-monitor setup (2560x1440 + 1920x1080)
        {
            let (r1, p1) = map
                .ensure_for_output("HDMI-A-1", mon_2k, 3, |h| -> Result<_> {
                    total_allocs += 1;
                    Ok(h)
                })
                .expect("hdmi init");
            assert!(r1);
            assert_eq!(p1.half_size, Size::from((1280, 720)));
            assert_eq!(p1.reallocation_count, 1);
        }
        {
            let (r2, p2) = map
                .ensure_for_output("DP-1", mon_fhd, 2, |h| -> Result<_> {
                    total_allocs += 1;
                    Ok(h)
                })
                .expect("dp init");
            assert!(r2);
            assert_eq!(p2.half_size, Size::from((960, 540)));
            assert_eq!(p2.reallocation_count, 1);
        }
        let allocs_after_init = total_allocs;

        // Frames 2..=10: alternating between 2560x1440 and 1920x1080 performs ZERO reallocations!
        for _ in 0..9 {
            let (r1, p1) = map
                .ensure_for_output("HDMI-A-1", mon_2k, 3, |h| -> Result<_> {
                    total_allocs += 1;
                    Ok(h)
                })
                .expect("hdmi steady");
            assert!(!r1);
            assert_eq!(p1.reallocation_count, 1);

            let (r2, p2) = map
                .ensure_for_output("DP-1", mon_fhd, 2, |h| -> Result<_> {
                    total_allocs += 1;
                    Ok(h)
                })
                .expect("dp steady");
            assert!(!r2);
            assert_eq!(p2.reallocation_count, 1);
        }
        assert_eq!(
            total_allocs, allocs_after_init,
            "heterogeneous dual-monitor steady frames must perform ZERO FBO reallocations"
        );
        assert_eq!(map.len(), 2);

        // Hot-unplug DP-1 -> disconnected output pool is pruned cleanly while HDMI-A-1 stays warm!
        let mut active = HashSet::new();
        active.insert("HDMI-A-1".to_string());
        map.retain_active_outputs(&active);
        assert_eq!(map.len(), 1);
        assert!(map.get("DP-1").is_none());
        assert_eq!(map.get("HDMI-A-1").map(|p| p.reallocation_count), Some(1));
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

    #[test]
    fn test_decompose_window_glass_roi_excludes_opaque_client_interior() {
        let client_loc = Point::from((200, 140));
        let client_sz = Size::from((800, 500));
        let frame = SsdFrameGeometry::from_client_rect(client_loc, client_sz).outer;
        let strips = decompose_window_glass_roi(
            frame,
            client_loc,
            client_sz,
            [0.0, 0.0, 72.0, 0.0],
            false,
            &[],
            true,
        );
        // Should decompose into 4 non-overlapping border/extended strips excluding opaque interior!
        assert_eq!(strips.len(), 4);
        let total_roi_area: i64 = strips.iter().map(|r| (r.size.w as i64) * (r.size.h as i64)).sum();
        let full_area = (frame.size.w as i64) * (frame.size.h as i64);
        assert!(
            total_roi_area < full_area / 2,
            "ROI strips ({total_roi_area}) should skip opaque interior vs full frame ({full_area})"
        );

        // Sheet-of-glass returns full frame rect
        let sheet_roi = decompose_window_glass_roi(frame, client_loc, client_sz, [800.0, 800.0, 500.0, 500.0], true, &[], true);
        assert_eq!(sheet_roi, vec![frame]);

        // Multi-rect wl_region blur-behind returns every requested rect
        let bb = vec![
            Rectangle::new(Point::from((10, 10)), Size::from((120, 40))),
            Rectangle::new(Point::from((10, 440)), Size::from((780, 50))),
        ];
        let bb_roi = decompose_window_glass_roi(
            Rectangle::new(client_loc, client_sz),
            client_loc,
            client_sz,
            [0.0; 4],
            false,
            &bb,
            false,
        );
        assert_eq!(bb_roi.len(), 2);
        assert_eq!(bb_roi[0].loc, Point::from((210, 150)));
        assert_eq!(bb_roi[1].loc, Point::from((210, 580)));
    }

    #[test]
    fn test_roi_half_physical_conversion_and_y_inflation_clamping() {
        let out = Size::from((2560, 1440));
        let half = Size::from((1280, 720));
        let phys_rects = logical_rects_to_half_physical(
            &[Rectangle::new(Point::from((0, 1390)), Size::from((2560, 50)))],
            out,
            half,
        );
        assert_eq!(phys_rects.len(), 1);
        assert_eq!(phys_rects[0], Rectangle::new(Point::from((0, 695)), Size::from((1280, 25))));

        let h_inflated = inflate_and_clamp_roi_y(&phys_rects, BLUR_ROI_H_INFLATE_Y, Size::from((1280, 720)));
        assert_eq!(h_inflated[0].loc.y, 689);
        assert_eq!(h_inflated[0].loc.y + h_inflated[0].size.h, 720);
    }

    #[test]
    fn test_restored_opaque_window_occludes_smaller_window_below() {
        let k_low = AeroWindowKey::X11(10);
        let k_restored = AeroWindowKey::X11(11);
        let small = Rectangle::new(Point::from((260, 220)), Size::from((400, 260)));
        let big_loc = Point::from((200, 150));
        let big_sz = Size::from((900, 600));
        let big_outer = SsdFrameGeometry::from_client_rect(big_loc, big_sz).outer;
        let big_occ = window_opaque_occluder_rect(big_loc, big_sz, [0.0; 4], false, false, false, false);
        assert_eq!(big_occ, Some(Rectangle::new(big_loc, big_sz)));

        let occluded = compute_occluded_windows(&[
            (k_low.clone(), small, None),
            (k_restored.clone(), big_outer, big_occ),
        ]);
        assert!(occluded.contains(&k_low), "restored opaque window must cull smaller window completely under its client interior");
        assert!(!occluded.contains(&k_restored));

        // Sheet-of-glass or animating windows NEVER occlude lower windows
        assert_eq!(window_opaque_occluder_rect(big_loc, big_sz, [0.0; 4], false, true, false, false), None);
        assert_eq!(window_opaque_occluder_rect(big_loc, big_sz, [0.0; 4], false, false, true, false), None);
    }

    #[test]
    fn test_thumbnail_uv_crop_and_live_vs_minimized_target_dims() {
        assert_eq!(target_thumb_dims(false, true), Size::from((LIVE_THUMB_W, LIVE_THUMB_H)));
        assert_eq!(target_thumb_dims(true, true), Size::from((THUMB_W, THUMB_H)));
        assert_eq!(target_thumb_dims(false, false), Size::from((THUMB_W, THUMB_H)));

        let tex_dims = Size::from((LIVE_THUMB_W, LIVE_THUMB_H));
        let full_occ = Rectangle::from_size(Size::from((640.0, 400.0)));
        let no_clip = compute_thumbnail_uv_crop(None, Size::from((800, 500)), false, false, full_occ, tex_dims);
        assert_eq!(no_clip, [0.0, 0.0, 1.0, 1.0]);

        let clip = aero7_dwm_protocol::ThumbnailClip::from_raw(200, 100, 400, 250);
        let cropped = compute_thumbnail_uv_crop(clip, Size::from((800, 500)), false, false, full_occ, tex_dims);
        assert!((cropped[0] - 0.25).abs() < 1e-4);
        assert!((cropped[1] - 0.20).abs() < 1e-4);
        assert!((cropped[2] - 0.75).abs() < 1e-4);
        assert!((cropped[3] - 0.70).abs() < 1e-4);
    }

    #[test]
    fn test_secondary_monitor_viewport_translation_and_intersection_culling() {
        let mon2 = Rectangle::new(Point::from((2560, 0)), Size::from((1920, 1080)));
        let win_on_mon1 = Rectangle::new(Point::from((100, 120)), Size::from((800, 600)));
        let win_on_mon2 = Rectangle::new(Point::from((2700, 140)), Size::from((900, 620)));
        let win_spanning = Rectangle::new(Point::from((2200, 100)), Size::from((600, 400)));

        assert!(!rect_intersects_output(win_on_mon1, mon2));
        assert!(rect_intersects_output(win_on_mon2, mon2));
        assert!(rect_intersects_output(win_spanning, mon2));

        let local_mon2 = translate_rect_to_output(win_on_mon2, mon2.loc);
        assert_eq!(local_mon2, Rectangle::new(Point::from((140, 140)), Size::from((900, 620))));

        let local_span = translate_rect_to_output(win_spanning, mon2.loc);
        assert_eq!(local_span, Rectangle::new(Point::from((-360, 100)), Size::from((600, 400))));

        // Full-width titlebar space on a 2560px maximized window exceeds legacy 960px cap!
        let avail_2k = compute_title_avail_w(2560, true, [0.0, 1.0, 1.0, 1.0]);
        assert!(avail_2k > 2300, "2K title width should not clamp to 960: {avail_2k}");
        // Single close-button dialog frees extra width vs full 3-button cluster
        let avail_close_only = compute_title_avail_w(400, false, [0.0, 0.0, 0.0, 1.0]);
        let avail_all_three = compute_title_avail_w(400, false, [0.0, 1.0, 1.0, 1.0]);
        assert!(avail_close_only > avail_all_three);
    }
}
