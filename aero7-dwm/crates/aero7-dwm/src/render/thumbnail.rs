//! True Zero-Copy Live `CThumbnailVisual` Rendering (Win7 DWM / milcore parity).
//!
//! Renders non-minimized, mapped Wayland/XWayland client surfaces directly into Aero Peek preview
//! cards and Classic 2D `Alt+Tab` thumbnails at native 75Hz using `WaylandSurfaceRenderElement`
//! wrapped in `RescaleRenderElement` + `CropRenderElement` with a dedicated `Element::id()` so
//! `OutputDamageTracker` tracks live thumbnail commits independently from the main window!
//!
//! Minimized windows, closing window ghosts, uncommitted surfaces, and 3D perspective Flip 3D
//! cards fall back seamlessly to the bounded offscreen FBO snapshot cache (`AeroBlurPipeline`).

use std::collections::HashMap;

use aero7_dwm_protocol::ThumbnailClip;
use smithay::{
    backend::renderer::{
        element::{
            AsRenderElements, Element, Id, Kind, RenderElement, UnderlyingStorage,
            surface::WaylandSurfaceRenderElement,
            utils::{CropRenderElement, RescaleRenderElement},
        },
        gles::{GlesError, GlesFrame, GlesRenderer},
        utils::{CommitCounter, DamageSet, OpaqueRegions},
    },
    desktop::Window,
    utils::{Buffer as BufferCoord, Logical, Physical, Point, Rectangle, Scale, Size, Transform},
};

use crate::{
    render::{AeroRenderElements, blur::compute_aspect_fit},
    wm::AeroWindowKey,
};

/// Context tag for `LiveThumbnailIdCache` (Aero Peek hover card).
pub const LIVE_THUMB_CTX_PEEK: u8 = 0;
/// Context tag for `LiveThumbnailIdCache` (Classic 2D `Alt+Tab` switcher card).
pub const LIVE_THUMB_CTX_ALTTAB: u8 = 1;

/// Visual presentation context requesting a window thumbnail.
#[derive(Debug, Clone, Copy, PartialEq, Eq)]
#[allow(dead_code)]
pub enum ThumbnailContext {
    /// 2D flat Aero Peek hover card (eligible for true zero-copy live surface rendering).
    AeroPeek,
    /// 2D flat Classic Win7 `Alt+Tab` card (eligible for true zero-copy live surface rendering).
    AltTab,
    /// 3D projective Flip 3D card (requires offscreen FBO texture for perspective trapezoid warp).
    Flip3D,
    /// 3D perspective closing window ghost (window already unmapped; requires retained snapshot).
    ClosingGhost,
}

/// Selected rendering backend for a single `CThumbnailVisual` card.
#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub enum ThumbnailRenderMode {
    /// Direct zero-copy `WaylandSurfaceRenderElement` scaled & cropped into the card rect at 75Hz.
    LiveZeroCopy,
    /// Offscreen FBO snapshot (`640x400` or `320x200` `GlesTexture`) fallback.
    OffscreenFboFallback,
}

/// Decide whether a thumbnail card should render live zero-copy or via offscreen FBO snapshot.
pub fn select_thumbnail_render_mode(
    context: ThumbnailContext,
    is_minimized: bool,
    is_closing: bool,
    has_mapped_live_surface: bool,
    has_valid_geometry: bool,
) -> ThumbnailRenderMode {
    match context {
        ThumbnailContext::Flip3D | ThumbnailContext::ClosingGhost => {
            ThumbnailRenderMode::OffscreenFboFallback
        }
        ThumbnailContext::AeroPeek | ThumbnailContext::AltTab => {
            if !is_minimized && !is_closing && has_mapped_live_surface && has_valid_geometry {
                ThumbnailRenderMode::LiveZeroCopy
            } else {
                ThumbnailRenderMode::OffscreenFboFallback
            }
        }
    }
}

/// Aspect-preserving proportional layout & clamped source sub-rect for a zero-copy live thumbnail.
#[derive(Debug, Clone, Copy, PartialEq)]
pub struct LiveThumbnailLayout {
    /// Clamped source sub-rectangle in client-relative logical coordinates (always `w >= 1, h >= 1`).
    pub src_client_rect: Rectangle<i32, Logical>,
    /// Aspect-preserving fitted destination rectangle centered inside `card_rect` (`w >= 1, h >= 1`).
    pub fit_dst_rect: Rectangle<i32, Logical>,
    /// Uniform logical scale factor mapping `src_client_rect` -> `fit_dst_rect`.
    pub thumb_scale: f64,
}

/// Compute the clamped `thumbnail_clip` sub-rect and centered aspect-fit destination rectangle
/// inside `card_rect`. Returns `None` if `client_size` or `card_rect` is empty (`<= 0`).
pub fn compute_live_thumbnail_layout(
    client_size: Size<i32, Logical>,
    clip: Option<ThumbnailClip>,
    card_rect: Rectangle<i32, Logical>,
) -> Option<LiveThumbnailLayout> {
    if client_size.w <= 0 || client_size.h <= 0 || card_rect.size.w <= 0 || card_rect.size.h <= 0 {
        return None;
    }

    let cw = client_size.w.max(1);
    let ch = client_size.h.max(1);
    let src_client_rect = match clip {
        Some(c) if c.width > 0 && c.height > 0 => {
            let x0 = c.x.clamp(0, cw - 1);
            let y0 = c.y.clamp(0, ch - 1);
            let x1 = c.x.saturating_add(c.width).clamp(x0 + 1, cw);
            let y1 = c.y.saturating_add(c.height).clamp(y0 + 1, ch);
            Rectangle::new(
                Point::from((x0, y0)),
                Size::from(((x1 - x0).max(1), (y1 - y0).max(1))),
            )
        }
        _ => Rectangle::new(Point::from((0, 0)), Size::from((cw, ch))),
    };

    let card_w = card_rect.size.w.max(1);
    let card_h = card_rect.size.h.max(1);
    let (thumb_scale, raw_fit_w, raw_fit_h) = compute_aspect_fit(
        src_client_rect.size.w as f64,
        src_client_rect.size.h as f64,
        card_w,
        card_h,
    );
    let fit_w = raw_fit_w.clamp(1, card_w);
    let fit_h = raw_fit_h.clamp(1, card_h);
    let dst_x = card_rect.loc.x + (card_w - fit_w) / 2;
    let dst_y = card_rect.loc.y + (card_h - fit_h) / 2;

    Some(LiveThumbnailLayout {
        src_client_rect,
        fit_dst_rect: Rectangle::new(
            Point::from((dst_x, dst_y)),
            Size::from((fit_w.max(1), fit_h.max(1))),
        ),
        thumb_scale: thumb_scale.max(0.001),
    })
}

/// Zero-copy live `CThumbnailVisual` render element wrapping a rescaled & cropped
/// `WaylandSurfaceRenderElement<GlesRenderer>` with its own dedicated `Element::id()` so Smithay's
/// `OutputDamageTracker` tracks the thumbnail card independently from the live desktop window.
#[derive(Debug)]
pub struct LiveThumbnailSurfaceElement {
    id: Id,
    inner: CropRenderElement<RescaleRenderElement<WaylandSurfaceRenderElement<GlesRenderer>>>,
}

impl LiveThumbnailSurfaceElement {
    pub fn new(
        id: Id,
        inner: CropRenderElement<RescaleRenderElement<WaylandSurfaceRenderElement<GlesRenderer>>>,
    ) -> Self {
        Self { id, inner }
    }
}

impl Element for LiveThumbnailSurfaceElement {
    fn id(&self) -> &Id {
        &self.id
    }

    fn current_commit(&self) -> CommitCounter {
        self.inner.current_commit()
    }

    fn src(&self) -> Rectangle<f64, BufferCoord> {
        self.inner.src()
    }

    fn geometry(&self, scale: Scale<f64>) -> Rectangle<i32, Physical> {
        self.inner.geometry(scale)
    }

    fn transform(&self) -> Transform {
        self.inner.transform()
    }

    fn damage_since(
        &self,
        scale: Scale<f64>,
        commit: Option<CommitCounter>,
    ) -> DamageSet<i32, Physical> {
        self.inner.damage_since(scale, commit)
    }

    fn opaque_regions(&self, scale: Scale<f64>) -> OpaqueRegions<i32, Physical> {
        self.inner.opaque_regions(scale)
    }

    fn alpha(&self) -> f32 {
        self.inner.alpha()
    }

    fn kind(&self) -> Kind {
        self.inner.kind()
    }
}

impl RenderElement<GlesRenderer> for LiveThumbnailSurfaceElement {
    fn draw(
        &self,
        frame: &mut GlesFrame<'_, '_>,
        src: Rectangle<f64, BufferCoord>,
        dst: Rectangle<i32, Physical>,
        damage: &[Rectangle<i32, Physical>],
        opaque_regions: &[Rectangle<i32, Physical>],
    ) -> Result<(), GlesError> {
        self.inner.draw(frame, src, dst, damage, opaque_regions)
    }

    #[inline]
    fn underlying_storage(&self, _renderer: &mut GlesRenderer) -> Option<UnderlyingStorage<'_>> {
        // Thumbnails are scaled overlay cards — never hand them to DRM primary plane scanout.
        None
    }
}

/// Stable `Element::id()` registry for active live zero-copy thumbnail cards, keyed by
/// `(window_key, context_tag, subsurface_index)`. Cleared automatically when Peek/Alt+Tab closes.
#[derive(Default)]
pub struct LiveThumbnailIdCache {
    ids: HashMap<(AeroWindowKey, u8, usize), Id>,
}

impl LiveThumbnailIdCache {
    pub fn new() -> Self {
        Self {
            ids: HashMap::new(),
        }
    }

    pub fn id_for(&mut self, key: &AeroWindowKey, context_tag: u8, sub_idx: usize) -> Id {
        self.ids
            .entry((key.clone(), context_tag, sub_idx))
            .or_insert_with(Id::new)
            .clone()
    }

    pub fn clear_context(&mut self, context_tag: u8) {
        self.ids.retain(|(_, ctx, _), _| *ctx != context_tag);
    }
}

/// Push zero-copy live `WaylandSurfaceRenderElement`s for `window` directly into `card_rect`,
/// scaled proportionally and cropped by optional `thumbnail_clip` and `card_rect`.
///
/// Returns `true` if at least one live surface element was emitted; returns `false` when the
/// surface has no committed buffer or degenerate geometry (caller falls back to FBO snapshot).
#[allow(clippy::too_many_arguments)]
pub fn push_live_zero_copy_thumbnail(
    elements: &mut Vec<AeroRenderElements>,
    renderer: &mut GlesRenderer,
    id_cache: &mut LiveThumbnailIdCache,
    context_tag: u8,
    key: &AeroWindowKey,
    window: &Window,
    clip: Option<ThumbnailClip>,
    card_rect: Rectangle<i32, Logical>,
    output_scale: f64,
) -> bool {
    let bbox = window.geometry();
    let Some(layout) = compute_live_thumbnail_layout(bbox.size, clip, card_rect) else {
        return false;
    };

    let out_scale = Scale::from(output_scale.max(0.1));
    let origin_phys = Point::from((
        (layout.fit_dst_rect.loc.x as f64 * out_scale.x).round() as i32,
        (layout.fit_dst_rect.loc.y as f64 * out_scale.y).round() as i32,
    ));
    let crop_size_phys = Size::from((
        (layout.fit_dst_rect.size.w.max(1) as f64 * out_scale.x)
            .round()
            .max(1.0) as i32,
        (layout.fit_dst_rect.size.h.max(1) as f64 * out_scale.y)
            .round()
            .max(1.0) as i32,
    ));
    let crop_rect_phys = Rectangle::new(origin_phys, crop_size_phys);

    let surf_offset_logical = Point::from((
        -(bbox.loc.x + layout.src_client_rect.loc.x),
        -(bbox.loc.y + layout.src_client_rect.loc.y),
    ));
    let unscaled_loc_phys = origin_phys + surf_offset_logical.to_physical_precise_round(out_scale);

    let win_elems: Vec<WaylandSurfaceRenderElement<GlesRenderer>> =
        window.render_elements(renderer, unscaled_loc_phys, out_scale, 1.0);
    if win_elems.is_empty() {
        return false;
    }

    let thumb_scale = Scale::from((layout.thumb_scale, layout.thumb_scale));
    let mut pushed = 0usize;
    for (sub_idx, el) in win_elems.into_iter().enumerate() {
        let rescaled = RescaleRenderElement::from_element(el, origin_phys, thumb_scale);
        if let Some(cropped) = CropRenderElement::from_element(rescaled, out_scale, crop_rect_phys)
        {
            let id = id_cache.id_for(key, context_tag, sub_idx);
            elements.push(AeroRenderElements::LiveThumb(
                LiveThumbnailSurfaceElement::new(id, cropped),
            ));
            pushed += 1;
        }
    }
    pushed > 0
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn test_select_thumbnail_render_mode_live_vs_minimized_closing_and_flip3d() {
        // Non-minimized, mapped live window in Aero Peek & Alt+Tab -> True Zero-Copy Live!
        assert_eq!(
            select_thumbnail_render_mode(ThumbnailContext::AeroPeek, false, false, true, true),
            ThumbnailRenderMode::LiveZeroCopy
        );
        assert_eq!(
            select_thumbnail_render_mode(ThumbnailContext::AltTab, false, false, true, true),
            ThumbnailRenderMode::LiveZeroCopy
        );

        // Minimized windows ALWAYS fall back to offscreen FBO snapshot
        assert_eq!(
            select_thumbnail_render_mode(ThumbnailContext::AeroPeek, true, false, true, true),
            ThumbnailRenderMode::OffscreenFboFallback
        );
        assert_eq!(
            select_thumbnail_render_mode(ThumbnailContext::AltTab, true, false, true, true),
            ThumbnailRenderMode::OffscreenFboFallback
        );

        // Closing windows & ClosingGhost ALWAYS use offscreen FBO snapshot
        assert_eq!(
            select_thumbnail_render_mode(ThumbnailContext::AeroPeek, false, true, true, true),
            ThumbnailRenderMode::OffscreenFboFallback
        );
        assert_eq!(
            select_thumbnail_render_mode(ThumbnailContext::ClosingGhost, false, false, true, true),
            ThumbnailRenderMode::OffscreenFboFallback
        );

        // 3D perspective Flip 3D ALWAYS uses offscreen FBO texture (needed for trapezoid shader)
        assert_eq!(
            select_thumbnail_render_mode(ThumbnailContext::Flip3D, false, false, true, true),
            ThumbnailRenderMode::OffscreenFboFallback
        );

        // Unmapped surface or invalid (0x0) geometry safely falls back to offscreen FBO
        assert_eq!(
            select_thumbnail_render_mode(ThumbnailContext::AeroPeek, false, false, false, true),
            ThumbnailRenderMode::OffscreenFboFallback
        );
        assert_eq!(
            select_thumbnail_render_mode(ThumbnailContext::AltTab, false, false, true, false),
            ThumbnailRenderMode::OffscreenFboFallback
        );
    }

    #[test]
    fn test_live_thumbnail_layout_proportional_fit_and_thumbnail_clip_clamping() {
        let card = Rectangle::new(Point::from((400, 1200)), Size::from((200, 120)));

        // Wide 16:9 window (1920x1080) inside 200x120 card -> fits 200x113 centered vertically
        let full = compute_live_thumbnail_layout(Size::from((1920, 1080)), None, card)
            .expect("valid full layout");
        assert_eq!(
            full.src_client_rect,
            Rectangle::new(Point::from((0, 0)), Size::from((1920, 1080)))
        );
        assert_eq!(full.fit_dst_rect.size.w, 200);
        assert!((full.fit_dst_rect.size.h - 113).abs() <= 1);
        assert_eq!(full.fit_dst_rect.loc.x, 400);
        assert!(full.fit_dst_rect.loc.y >= 1200);
        assert!(full.fit_dst_rect.loc.y + full.fit_dst_rect.size.h <= 1320);

        // Clipped square sub-region (200, 100, 400x400) inside 200x120 card -> 120x120 centered horizontally!
        let clip = ThumbnailClip::from_raw(200, 100, 400, 400);
        let clipped = compute_live_thumbnail_layout(Size::from((1200, 800)), clip, card)
            .expect("valid clipped layout");
        assert_eq!(
            clipped.src_client_rect,
            Rectangle::new(Point::from((200, 100)), Size::from((400, 400)))
        );
        assert_eq!(clipped.fit_dst_rect.size, Size::from((120, 120)));
        assert_eq!(clipped.fit_dst_rect.loc, Point::from((440, 1200)));
        assert!((clipped.thumb_scale - 0.3).abs() < 1e-4);

        // Out-of-bounds / negative thumbnail_clip strictly clamped to valid >= 1x1 client sub-rect
        let oob_clip = Some(ThumbnailClip {
            x: 9999,
            y: -50,
            width: 5000,
            height: 2000,
        });
        let clamped = compute_live_thumbnail_layout(Size::from((800, 500)), oob_clip, card)
            .expect("clamped oob layout");
        assert_eq!(clamped.src_client_rect.loc.x, 799);
        assert_eq!(clamped.src_client_rect.size.w, 1);
        assert_eq!(clamped.src_client_rect.loc.y, 0);
        assert_eq!(clamped.src_client_rect.size.h, 500);
        assert!(clamped.fit_dst_rect.size.w >= 1 && clamped.fit_dst_rect.size.h >= 1);
        assert!(clamped.fit_dst_rect.size.w <= card.size.w);
        assert!(clamped.fit_dst_rect.size.h <= card.size.h);

        // Degenerate zero/negative window or card rect returns None safely
        assert!(compute_live_thumbnail_layout(Size::from((0, 500)), None, card).is_none());
        assert!(
            compute_live_thumbnail_layout(
                Size::from((800, 500)),
                None,
                Rectangle::new(Point::from((0, 0)), Size::from((0, 120))),
            )
            .is_none()
        );
    }
}
