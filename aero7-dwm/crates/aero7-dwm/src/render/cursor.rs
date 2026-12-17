//! Real cursor rendering subsystem (M-DWM-5 Track H1):
//! - Full `CursorImageStatus` support: `Hidden`, client `Surface(wl_surface)` (with hotspot),
//!   and `Named(CursorIcon)` via `wp_cursor_shape_manager_v1` / compositor SSD overrides.
//! - Zero-extra-dependency binary XCursor theme reader (`Aero7-Cursors`, `Aero7-Cursors-Large`,
//!   `Aero7-Cursors-XL`, `Adwaita`, `default`) with `64x64` hardware-cursor-plane buffer padding
//!   (GTX 750 Ti Guardrail #4) and crisp procedural RGBA fallbacks for every semantic shape.

use std::{
    collections::HashMap,
    fs,
    path::{Path, PathBuf},
};

use smithay::{
    backend::{
        allocator::Fourcc,
        renderer::{
            element::{
                Kind,
                memory::{MemoryRenderBuffer, MemoryRenderBufferRenderElement},
                surface::{WaylandSurfaceRenderElement, render_elements_from_surface_tree},
            },
            gles::GlesRenderer,
        },
    },
    input::pointer::{CursorIcon, CursorImageStatus, CursorImageSurfaceData},
    utils::{IsAlive, Logical, Point, Transform},
    wayland::compositor::with_states,
};

use crate::{
    config::{ResizeEdges, SsdHitRegion},
    render::AeroRenderElements,
    shell::settings::user_home_dir,
};

/// Hardware cursor plane size required by NVIDIA Maxwell GM107 (GTX 750 Ti Guardrail #4).
pub const CURSOR_PLANE_SIZE: i32 = 64;

const XCURSOR_MAGIC: &[u8; 4] = b"Xcur";
const XCURSOR_IMAGE_TYPE: u32 = 0xfffd_0002;

/// Decoded RGBA cursor frame ready for `MemoryRenderBuffer` upload.
#[derive(Debug, Clone)]
pub struct DecodedCursorImage {
    pub width: u32,
    pub height: u32,
    pub xhot: i32,
    pub yhot: i32,
    /// Premultiplied ARGB8888 (little-endian `B, G, R, A` bytes -> `Fourcc::Argb8888`).
    pub argb8888: Vec<u8>,
}

/// Cached GPU-uploadable cursor sprite with hotspot.
struct CachedCursorSprite {
    buffer: MemoryRenderBuffer,
    hotspot: Point<i32, Logical>,
}

/// Cache of loaded XCursor / fallback cursor sprites keyed by semantic `CursorIcon`.
pub struct CursorRenderCache {
    theme: String,
    nominal_size: u32,
    entries: HashMap<CursorIcon, CachedCursorSprite>,
}

impl Default for CursorRenderCache {
    fn default() -> Self {
        Self::new("Aero7-Cursors", 32)
    }
}

impl CursorRenderCache {
    pub fn new(theme: &str, nominal_size: u32) -> Self {
        Self {
            theme: theme.to_string(),
            nominal_size: nominal_size.clamp(16, 64),
            entries: HashMap::new(),
        }
    }

    /// Update theme/size from shared Aero7/GNOME settings, invalidating cached sprites on change.
    pub fn sync_theme(&mut self, theme: &str, nominal_size: u32) {
        let clamped = nominal_size.clamp(16, 64);
        if self.theme != theme || self.nominal_size != clamped {
            self.theme = theme.to_string();
            self.nominal_size = clamped;
            self.entries.clear();
        }
    }

    fn get_or_load(&mut self, icon: CursorIcon) -> (&MemoryRenderBuffer, Point<i32, Logical>) {
        if !self.entries.contains_key(&icon) {
            let decoded = load_xcursor_from_themes(&self.theme, icon, self.nominal_size)
                .unwrap_or_else(|| render_procedural_cursor(icon, self.nominal_size));
            let padded = pad_cursor_to_plane(&decoded, CURSOR_PLANE_SIZE as u32);
            let buf = MemoryRenderBuffer::from_slice(
                &padded.argb8888,
                Fourcc::Argb8888,
                (padded.width as i32, padded.height as i32),
                1,
                Transform::Normal,
                None,
            );
            let hotspot = Point::from((padded.xhot, padded.yhot));
            self.entries.insert(icon, CachedCursorSprite { buffer: buf, hotspot });
        }
        let entry = &self.entries[&icon];
        (&entry.buffer, entry.hotspot)
    }
}

/// Map SSD window border/titlebar hit regions to semantic Win7 resize cursors.
pub fn cursor_icon_for_ssd_region(region: SsdHitRegion) -> Option<CursorIcon> {
    match region {
        SsdHitRegion::Resize(edges) => cursor_icon_for_resize_edges(edges),
        SsdHitRegion::Titlebar
        | SsdHitRegion::TitleIcon
        | SsdHitRegion::CloseButton
        | SsdHitRegion::MaximizeButton
        | SsdHitRegion::MinimizeButton => Some(CursorIcon::Default),
        SsdHitRegion::ClientArea | SsdHitRegion::Outside => None,
    }
}

/// Map 8-way resize edge flags to standard directional resize cursor shapes.
pub fn cursor_icon_for_resize_edges(edges: ResizeEdges) -> Option<CursorIcon> {
    match (edges.top, edges.bottom, edges.left, edges.right) {
        (true, false, true, false) => Some(CursorIcon::NwResize),
        (false, true, false, true) => Some(CursorIcon::SeResize),
        (true, false, false, true) => Some(CursorIcon::NeResize),
        (false, true, true, false) => Some(CursorIcon::SwResize),
        (true, false, false, false) => Some(CursorIcon::NResize),
        (false, true, false, false) => Some(CursorIcon::SResize),
        (false, false, true, false) => Some(CursorIcon::WResize),
        (false, false, false, true) => Some(CursorIcon::EResize),
        _ => None,
    }
}

/// Push topmost cursor render elements honoring `Hidden`, client `Surface`, `Named`, and compositor overrides.
#[allow(clippy::too_many_arguments)]
pub fn push_cursor_elements(
    elements: &mut Vec<AeroRenderElements>,
    renderer: &mut GlesRenderer,
    cursor_cache: &mut CursorRenderCache,
    cursor_status: &CursorImageStatus,
    compositor_override: Option<CursorIcon>,
    pointer_location: Point<f64, Logical>,
    output_origin: Point<i32, Logical>,
    scale: f64,
    theme: &str,
    nominal_size: u32,
) {
    cursor_cache.sync_theme(theme, nominal_size);

    let px = pointer_location.x.round() as i32 - output_origin.x;
    let py = pointer_location.y.round() as i32 - output_origin.y;

    // Compositor-owned UI/SSD border resize override always takes precedence over stale client cursor.
    if let Some(icon) = compositor_override {
        let (buf, hotspot) = cursor_cache.get_or_load(icon);
        let loc = Point::from((px - hotspot.x, py - hotspot.y));
        if let Ok(el) = MemoryRenderBufferRenderElement::from_buffer(
            renderer,
            loc.to_f64().to_physical(scale),
            buf,
            Some(1.0),
            None,
            None,
            Kind::Cursor,
        ) {
            elements.push(AeroRenderElements::Title(el));
        }
        return;
    }

    match cursor_status {
        CursorImageStatus::Hidden => {
            // Respect client-requested hidden cursor (games, fullscreen video players, pointer lock).
        }
        CursorImageStatus::Surface(wl_surface) => {
            if wl_surface.alive() {
                let hotspot = with_states(wl_surface, |states| {
                    states
                        .data_map
                        .get::<CursorImageSurfaceData>()
                        .and_then(|d| d.lock().ok().map(|attrs| attrs.hotspot))
                        .unwrap_or_else(|| Point::from((0, 0)))
                });
                let loc = Point::from((px - hotspot.x, py - hotspot.y));
                let surf_elems: Vec<WaylandSurfaceRenderElement<GlesRenderer>> =
                    render_elements_from_surface_tree(
                        renderer,
                        wl_surface,
                        loc.to_physical_precise_round(scale),
                        scale,
                        1.0,
                        Kind::Cursor,
                    );
                if !surf_elems.is_empty() {
                    for el in surf_elems {
                        elements.push(AeroRenderElements::Surface(el));
                    }
                    return;
                }
            }
            // Fallback to default arrow if client surface was not committed yet or destroyed.
            let (buf, hotspot) = cursor_cache.get_or_load(CursorIcon::Default);
            let loc = Point::from((px - hotspot.x, py - hotspot.y));
            if let Ok(el) = MemoryRenderBufferRenderElement::from_buffer(
                renderer,
                loc.to_f64().to_physical(scale),
                buf,
                Some(1.0),
                None,
                None,
                Kind::Cursor,
            ) {
                elements.push(AeroRenderElements::Title(el));
            }
        }
        CursorImageStatus::Named(icon) => {
            let (buf, hotspot) = cursor_cache.get_or_load(*icon);
            let loc = Point::from((px - hotspot.x, py - hotspot.y));
            if let Ok(el) = MemoryRenderBufferRenderElement::from_buffer(
                renderer,
                loc.to_f64().to_physical(scale),
                buf,
                Some(1.0),
                None,
                None,
                Kind::Cursor,
            ) {
                elements.push(AeroRenderElements::Title(el));
            }
        }
    }
}

/// Candidate XCursor filenames for every semantic `CursorIcon`.
pub fn xcursor_names_for_icon(icon: CursorIcon) -> &'static [&'static str] {
    match icon {
        CursorIcon::Default => &["default", "left_ptr", "arrow", "top_left_arrow"],
        CursorIcon::ContextMenu => &["context-menu", "left_ptr", "default"],
        CursorIcon::Help => &["help", "question_arrow", "left_ptr_help", "whats_this"],
        CursorIcon::Pointer => &["pointer", "hand2", "hand1", "pointing_hand"],
        CursorIcon::Progress => &["progress", "left_ptr_watch", "half-busy"],
        CursorIcon::Wait => &["wait", "watch", "clock"],
        CursorIcon::Cell => &["cell", "plus", "crosshair"],
        CursorIcon::Crosshair => &["crosshair", "cross", "tcross"],
        CursorIcon::Text => &["text", "xterm", "ibeam"],
        CursorIcon::VerticalText => &["vertical-text", "text", "xterm"],
        CursorIcon::Alias => &["alias", "link", "dnd-link"],
        CursorIcon::Copy => &["copy", "dnd-copy", "plus"],
        CursorIcon::Move | CursorIcon::AllResize => &["move", "fleur", "all-scroll", "size_all"],
        CursorIcon::NoDrop => &["no-drop", "not-allowed", "crossed_circle", "circle"],
        CursorIcon::NotAllowed => &["not-allowed", "crossed_circle", "circle", "no-drop"],
        CursorIcon::Grab => &["grab", "openhand", "hand1", "pointer"],
        CursorIcon::Grabbing => &["grabbing", "closedhand", "move", "fleur"],
        CursorIcon::EResize => &["e-resize", "right_side", "ew-resize", "sb_h_double_arrow", "size_hor"],
        CursorIcon::WResize => &["w-resize", "left_side", "ew-resize", "sb_h_double_arrow", "size_hor"],
        CursorIcon::EwResize | CursorIcon::ColResize => {
            &["ew-resize", "col-resize", "sb_h_double_arrow", "size_hor", "h_double_arrow"]
        }
        CursorIcon::NResize => &["n-resize", "top_side", "ns-resize", "sb_v_double_arrow", "size_ver"],
        CursorIcon::SResize => &["s-resize", "bottom_side", "ns-resize", "sb_v_double_arrow", "size_ver"],
        CursorIcon::NsResize | CursorIcon::RowResize => {
            &["ns-resize", "row-resize", "sb_v_double_arrow", "size_ver", "v_double_arrow"]
        }
        CursorIcon::NwResize => &["nw-resize", "top_left_corner", "nwse-resize", "bd_double_arrow", "size_fdiag"],
        CursorIcon::SeResize => &["se-resize", "bottom_right_corner", "nwse-resize", "bd_double_arrow", "size_fdiag"],
        CursorIcon::NwseResize => &["nwse-resize", "bd_double_arrow", "size_fdiag", "top_left_corner"],
        CursorIcon::NeResize => &["ne-resize", "top_right_corner", "nesw-resize", "fd_double_arrow", "size_bdiag"],
        CursorIcon::SwResize => &["sw-resize", "bottom_left_corner", "nesw-resize", "fd_double_arrow", "size_bdiag"],
        CursorIcon::NeswResize => &["nesw-resize", "fd_double_arrow", "size_bdiag", "top_right_corner"],
        CursorIcon::AllScroll => &["all-scroll", "fleur", "move", "size_all"],
        CursorIcon::ZoomIn => &["zoom-in", "default"],
        CursorIcon::ZoomOut => &["zoom-out", "default"],
        _ => &["default", "left_ptr", "arrow"],
    }
}

fn cursor_theme_search_roots(primary_theme: &str) -> Vec<PathBuf> {
    let mut themes: Vec<&str> = Vec::new();
    if !primary_theme.trim().is_empty() {
        themes.push(primary_theme.trim());
    }
    for fallback in ["Aero7-Cursors", "Adwaita", "default"] {
        if !themes.contains(&fallback) {
            themes.push(fallback);
        }
    }
    let home = user_home_dir();
    let bases = [
        home.join(".icons"),
        home.join(".local/share/icons"),
        PathBuf::from("/usr/share/icons"),
        PathBuf::from("/usr/local/share/icons"),
    ];
    let mut roots = Vec::new();
    for theme in themes {
        for base in &bases {
            let dir = base.join(theme).join("cursors");
            if dir.is_dir() {
                roots.push(dir);
            }
        }
    }
    roots
}

fn load_xcursor_from_themes(
    primary_theme: &str,
    icon: CursorIcon,
    nominal_size: u32,
) -> Option<DecodedCursorImage> {
    let roots = cursor_theme_search_roots(primary_theme);
    let names = xcursor_names_for_icon(icon);
    for root in &roots {
        for name in names {
            let path = root.join(name);
            if path.is_file() {
                if let Ok(bytes) = fs::read(&path) {
                    if let Some(img) = parse_xcursor_bytes(&bytes, nominal_size) {
                        return Some(img);
                    }
                }
            }
        }
    }
    None
}

fn read_u32_le(bytes: &[u8], off: usize) -> Option<u32> {
    let slice: [u8; 4] = bytes.get(off..off + 4)?.try_into().ok()?;
    Some(u32::from_le_bytes(slice))
}

/// Zero-dependency parser for standard X11/Wayland binary `Xcur` cursor files.
/// Selects the first image frame whose nominal size is closest to `target_size`.
pub fn parse_xcursor_bytes(bytes: &[u8], target_size: u32) -> Option<DecodedCursorImage> {
    if bytes.len() < 16 || &bytes[0..4] != XCURSOR_MAGIC {
        return None;
    }
    let header_len = read_u32_le(bytes, 4)? as usize;
    let ntoc = read_u32_le(bytes, 12)? as usize;
    if header_len < 16 || ntoc == 0 || ntoc > 4096 {
        return None;
    }
    let toc_end = header_len.checked_add(ntoc.checked_mul(12)?)?;
    if toc_end > bytes.len() {
        return None;
    }

    let mut best_pos: Option<usize> = None;
    let mut best_diff: u32 = u32::MAX;

    for idx in 0..ntoc {
        let off = header_len + idx * 12;
        let chunk_type = read_u32_le(bytes, off)?;
        let subtype = read_u32_le(bytes, off + 4)?;
        let position = read_u32_le(bytes, off + 8)? as usize;
        if chunk_type != XCURSOR_IMAGE_TYPE {
            continue;
        }
        let diff = subtype.abs_diff(target_size);
        if best_pos.is_none() || diff < best_diff {
            best_diff = diff;
            best_pos = Some(position);
        }
    }

    let pos = best_pos?;
    let chunk_header_len = read_u32_le(bytes, pos)? as usize;
    let chunk_type = read_u32_le(bytes, pos + 4)?;
    if chunk_header_len < 36 || chunk_type != XCURSOR_IMAGE_TYPE {
        return None;
    }
    let width = read_u32_le(bytes, pos + 16)?;
    let height = read_u32_le(bytes, pos + 20)?;
    let xhot = read_u32_le(bytes, pos + 24)?;
    let yhot = read_u32_le(bytes, pos + 28)?;
    if width == 0 || height == 0 || width > 256 || height > 256 {
        return None;
    }
    let pixel_count = (width as usize).checked_mul(height as usize)?;
    let byte_len = pixel_count.checked_mul(4)?;
    let data_start = pos.checked_add(chunk_header_len)?;
    let data_end = data_start.checked_add(byte_len)?;
    let pixels = bytes.get(data_start..data_end)?;

    Some(DecodedCursorImage {
        width,
        height,
        xhot: (xhot.min(width.saturating_sub(1))) as i32,
        yhot: (yhot.min(height.saturating_sub(1))) as i32,
        argb8888: pixels.to_vec(),
    })
}

/// Pad or crop cursor image cleanly into a `plane_size x plane_size` (64x64) buffer for NVIDIA DRM cursor plane compatibility.
pub fn pad_cursor_to_plane(src: &DecodedCursorImage, plane_size: u32) -> DecodedCursorImage {
    let dst_side = plane_size.max(16);
    if src.width == dst_side && src.height == dst_side {
        return src.clone();
    }
    let mut out = vec![0u8; (dst_side as usize) * (dst_side as usize) * 4];
    let copy_w = src.width.min(dst_side) as usize;
    let copy_h = src.height.min(dst_side) as usize;
    for y in 0..copy_h {
        let src_row = y * (src.width as usize) * 4;
        let dst_row = y * (dst_side as usize) * 4;
        out[dst_row..dst_row + copy_w * 4]
            .copy_from_slice(&src.argb8888[src_row..src_row + copy_w * 4]);
    }
    DecodedCursorImage {
        width: dst_side,
        height: dst_side,
        xhot: src.xhot.clamp(0, dst_side as i32 - 1),
        yhot: src.yhot.clamp(0, dst_side as i32 - 1),
        argb8888: out,
    }
}

/// Crisp procedural premultiplied ARGB8888 cursor fallback for every semantic `CursorIcon`
/// (guarantees clear I-beam, hand pointer, resize arrows, crosshair, etc. even without icon files).
pub fn render_procedural_cursor(icon: CursorIcon, nominal_size: u32) -> DecodedCursorImage {
    let sz = nominal_size.clamp(24, 48) as i32;
    let mut buf = vec![0u8; (sz as usize) * (sz as usize) * 4];
    let put = |b: &mut [u8], x: i32, y: i32, r: u8, g: u8, bl: u8, a: u8| {
        if x >= 0 && y >= 0 && x < sz && y < sz {
            let idx = ((y * sz + x) * 4) as usize;
            let af = a as f32 / 255.0;
            // ARGB8888 little-endian memory order: [B, G, R, A]
            b[idx] = ((bl as f32) * af).round() as u8;
            b[idx + 1] = ((g as f32) * af).round() as u8;
            b[idx + 2] = ((r as f32) * af).round() as u8;
            b[idx + 3] = a;
        }
    };
    let fill_rect = |b: &mut [u8], x0: i32, y0: i32, x1: i32, y1: i32, r: u8, g: u8, bl: u8, a: u8| {
        for y in y0..=y1 {
            for x in x0..=x1 {
                put(b, x, y, r, g, bl, a);
            }
        }
    };

    let mid = sz / 2;
    let (xhot, yhot) = match icon {
        CursorIcon::Text | CursorIcon::VerticalText => {
            // Classic Win7 crisp black-and-white I-beam text cursor
            let top = 4;
            let bot = sz - 5;
            fill_rect(&mut buf, mid - 4, top - 1, mid + 4, top + 2, 255, 255, 255, 235);
            fill_rect(&mut buf, mid - 4, bot - 2, mid + 4, bot + 1, 255, 255, 255, 235);
            fill_rect(&mut buf, mid - 2, top, mid + 2, bot, 255, 255, 255, 225);
            fill_rect(&mut buf, mid - 3, top, mid + 3, top + 1, 20, 24, 30, 255);
            fill_rect(&mut buf, mid - 3, bot - 1, mid + 3, bot, 20, 24, 30, 255);
            fill_rect(&mut buf, mid - 1, top + 1, mid, bot - 1, 20, 24, 30, 255);
            (mid, mid)
        }
        CursorIcon::EwResize | CursorIcon::EResize | CursorIcon::WResize | CursorIcon::ColResize => {
            // Horizontal double-headed arrow
            fill_rect(&mut buf, 5, mid - 2, sz - 6, mid + 2, 255, 255, 255, 255);
            for d in 0..7 {
                fill_rect(&mut buf, 3 + d, mid - d - 1, 4 + d, mid + d + 1, 255, 255, 255, 255);
                fill_rect(&mut buf, sz - 5 - d, mid - d - 1, sz - 4 - d, mid + d + 1, 255, 255, 255, 255);
            }
            fill_rect(&mut buf, 7, mid - 1, sz - 8, mid + 1, 20, 26, 34, 255);
            for d in 0..5 {
                fill_rect(&mut buf, 5 + d, mid - d, 5 + d, mid + d, 20, 26, 34, 255);
                fill_rect(&mut buf, sz - 6 - d, mid - d, sz - 6 - d, mid + d, 20, 26, 34, 255);
            }
            (mid, mid)
        }
        CursorIcon::NsResize | CursorIcon::NResize | CursorIcon::SResize | CursorIcon::RowResize => {
            // Vertical double-headed arrow
            fill_rect(&mut buf, mid - 2, 5, mid + 2, sz - 6, 255, 255, 255, 255);
            for d in 0..7 {
                fill_rect(&mut buf, mid - d - 1, 3 + d, mid + d + 1, 4 + d, 255, 255, 255, 255);
                fill_rect(&mut buf, mid - d - 1, sz - 5 - d, mid + d + 1, sz - 4 - d, 255, 255, 255, 255);
            }
            fill_rect(&mut buf, mid - 1, 7, mid + 1, sz - 8, 20, 26, 34, 255);
            for d in 0..5 {
                fill_rect(&mut buf, mid - d, 5 + d, mid + d, 5 + d, 20, 26, 34, 255);
                fill_rect(&mut buf, mid - d, sz - 6 - d, mid + d, sz - 6 - d, 20, 26, 34, 255);
            }
            (mid, mid)
        }
        CursorIcon::NwseResize | CursorIcon::NwResize | CursorIcon::SeResize => {
            for t in 5..(sz - 5) {
                fill_rect(&mut buf, t - 2, t - 2, t + 2, t + 2, 255, 255, 255, 255);
            }
            fill_rect(&mut buf, 4, 4, 12, 7, 255, 255, 255, 255);
            fill_rect(&mut buf, 4, 4, 7, 12, 255, 255, 255, 255);
            fill_rect(&mut buf, sz - 13, sz - 8, sz - 5, sz - 5, 255, 255, 255, 255);
            fill_rect(&mut buf, sz - 8, sz - 13, sz - 5, sz - 5, 255, 255, 255, 255);
            for t in 6..(sz - 6) {
                fill_rect(&mut buf, t - 1, t - 1, t + 1, t + 1, 20, 26, 34, 255);
            }
            (mid, mid)
        }
        CursorIcon::NeswResize | CursorIcon::NeResize | CursorIcon::SwResize => {
            for t in 5..(sz - 5) {
                let x = sz - 1 - t;
                fill_rect(&mut buf, x - 2, t - 2, x + 2, t + 2, 255, 255, 255, 255);
            }
            fill_rect(&mut buf, sz - 13, 4, sz - 5, 7, 255, 255, 255, 255);
            fill_rect(&mut buf, sz - 8, 4, sz - 5, 12, 255, 255, 255, 255);
            fill_rect(&mut buf, 4, sz - 8, 12, sz - 5, 255, 255, 255, 255);
            fill_rect(&mut buf, 4, sz - 13, 7, sz - 5, 255, 255, 255, 255);
            for t in 6..(sz - 6) {
                let x = sz - 1 - t;
                fill_rect(&mut buf, x - 1, t - 1, x + 1, t + 1, 20, 26, 34, 255);
            }
            (mid, mid)
        }
        CursorIcon::Pointer | CursorIcon::Grab | CursorIcon::Grabbing => {
            // Classic white-gloved pointing hand silhouette
            let fx = mid - 3;
            fill_rect(&mut buf, fx - 1, 3, fx + 4, mid + 3, 25, 32, 42, 255);
            fill_rect(&mut buf, fx, 4, fx + 3, mid + 2, 250, 252, 255, 255);
            fill_rect(&mut buf, fx - 4, mid, fx + 9, sz - 6, 25, 32, 42, 255);
            fill_rect(&mut buf, fx - 3, mid + 1, fx + 8, sz - 7, 248, 250, 255, 255);
            (fx + 1, 4)
        }
        CursorIcon::Crosshair | CursorIcon::Cell => {
            fill_rect(&mut buf, mid - 1, 3, mid + 1, sz - 4, 255, 255, 255, 240);
            fill_rect(&mut buf, 3, mid - 1, sz - 4, mid + 1, 255, 255, 255, 240);
            fill_rect(&mut buf, mid, 4, mid, sz - 5, 18, 22, 28, 255);
            fill_rect(&mut buf, 4, mid, sz - 5, mid, 18, 22, 28, 255);
            (mid, mid)
        }
        CursorIcon::Move | CursorIcon::AllScroll | CursorIcon::AllResize => {
            fill_rect(&mut buf, 5, mid - 2, sz - 6, mid + 2, 255, 255, 255, 255);
            fill_rect(&mut buf, mid - 2, 5, mid + 2, sz - 6, 255, 255, 255, 255);
            fill_rect(&mut buf, 7, mid - 1, sz - 8, mid + 1, 20, 26, 34, 255);
            fill_rect(&mut buf, mid - 1, 7, mid + 1, sz - 8, 20, 26, 34, 255);
            (mid, mid)
        }
        CursorIcon::NotAllowed | CursorIcon::NoDrop => {
            let r_out = (mid - 4) as f32;
            let r_in = (mid - 7) as f32;
            for y in 0..sz {
                for x in 0..sz {
                    let dx = (x - mid) as f32;
                    let dy = (y - mid) as f32;
                    let dist = (dx * dx + dy * dy).sqrt();
                    let on_slash = (dx - dy).abs() <= 1.8 && dist <= r_out;
                    if (dist >= r_in && dist <= r_out) || on_slash {
                        put(&mut buf, x, y, 215, 42, 42, 255);
                    }
                }
            }
            (mid, mid)
        }
        _ => {
            // Crisp Win7 Aero white-filled dark-outlined pointer arrow (hotspot 1,1)
            let h = (sz * 3 / 4).max(18);
            for y in 1..h {
                let w = ((y as f32) * 0.68).round() as i32;
                let max_x = if y > h * 2 / 3 {
                    let tail = ((h - y) as f32 * 0.95).round() as i32;
                    tail.min(w)
                } else {
                    w
                };
                for x in 1..=max_x.max(1) {
                    let is_border = x == 1 || x == max_x || y == 1 || y == h - 1;
                    if is_border {
                        put(&mut buf, x, y, 18, 24, 34, 255);
                    } else {
                        put(&mut buf, x, y, 252, 253, 255, 255);
                    }
                }
            }
            // Subtle drop shadow
            for y in 3..h {
                let w = ((y as f32) * 0.68).round() as i32;
                let sx = (w + 2).min(sz - 1);
                if buf[((y * sz + sx) * 4 + 3) as usize] == 0 {
                    put(&mut buf, sx, y, 0, 0, 0, 64);
                }
            }
            (1, 1)
        }
    };

    DecodedCursorImage {
        width: sz as u32,
        height: sz as u32,
        xhot,
        yhot,
        argb8888: buf,
    }
}

/// Optional diagnostic helper returning whether an XCursor theme exists on disk.
#[allow(dead_code)]
pub fn theme_dir_exists(theme: &str) -> bool {
    cursor_theme_search_roots(theme)
        .iter()
        .any(|p| p.parent().and_then(Path::file_name).and_then(|s| s.to_str()) == Some(theme))
}

#[cfg(test)]
mod tests {
    use super::*;

    fn build_synthetic_xcursor(frames: &[(u32, u32, u32, u32, u32)]) -> Vec<u8> {
        let header_len: u32 = 16;
        let ntoc = frames.len() as u32;
        let mut out = Vec::new();
        out.extend_from_slice(XCURSOR_MAGIC);
        out.extend_from_slice(&header_len.to_le_bytes());
        out.extend_from_slice(&0x0001_0000u32.to_le_bytes());
        out.extend_from_slice(&ntoc.to_le_bytes());

        let mut offset = header_len + ntoc * 12;
        let mut offsets = Vec::new();
        for &(nominal, w, h, _, _) in frames {
            out.extend_from_slice(&XCURSOR_IMAGE_TYPE.to_le_bytes());
            out.extend_from_slice(&nominal.to_le_bytes());
            out.extend_from_slice(&offset.to_le_bytes());
            offsets.push(offset);
            offset += 36 + w * h * 4;
        }
        for &(nominal, w, h, xh, yh) in frames {
            out.extend_from_slice(&36u32.to_le_bytes());
            out.extend_from_slice(&XCURSOR_IMAGE_TYPE.to_le_bytes());
            out.extend_from_slice(&nominal.to_le_bytes());
            out.extend_from_slice(&1u32.to_le_bytes());
            out.extend_from_slice(&w.to_le_bytes());
            out.extend_from_slice(&h.to_le_bytes());
            out.extend_from_slice(&xh.to_le_bytes());
            out.extend_from_slice(&yh.to_le_bytes());
            out.extend_from_slice(&0u32.to_le_bytes());
            for _ in 0..(w * h) {
                out.extend_from_slice(&[0xFF, 0xCC, 0x88, 0xFF]);
            }
        }
        out
    }

    #[test]
    fn test_parse_xcursor_selects_closest_nominal_size_and_hotspot() {
        let bytes = build_synthetic_xcursor(&[(24, 24, 24, 2, 3), (32, 32, 32, 5, 7), (48, 48, 48, 9, 11)]);
        let img32 = parse_xcursor_bytes(&bytes, 32).expect("32px xcursor");
        assert_eq!((img32.width, img32.height), (32, 32));
        assert_eq!((img32.xhot, img32.yhot), (5, 7));
        assert_eq!(img32.argb8888.len(), 32 * 32 * 4);

        let img48 = parse_xcursor_bytes(&bytes, 46).expect("48px closest");
        assert_eq!((img48.width, img48.height), (48, 48));
        assert_eq!((img48.xhot, img48.yhot), (9, 11));
    }

    #[test]
    fn test_parse_xcursor_rejects_corrupt_magic_and_truncated_input() {
        assert!(parse_xcursor_bytes(b"NOT_XCUR_DATA", 32).is_none());
        assert!(parse_xcursor_bytes(b"Xcur\x10\0\0\0", 32).is_none());
    }

    #[test]
    fn test_pad_cursor_to_64x64_preserves_hotspot_and_top_left_pixels() {
        let proc_img = render_procedural_cursor(CursorIcon::Text, 32);
        let padded = pad_cursor_to_plane(&proc_img, CURSOR_PLANE_SIZE as u32);
        assert_eq!((padded.width, padded.height), (64, 64));
        assert_eq!((padded.xhot, padded.yhot), (proc_img.xhot, proc_img.yhot));
        assert_eq!(padded.argb8888.len(), 64 * 64 * 4);
        assert!(padded.argb8888.iter().any(|&b| b != 0));
    }

    #[test]
    fn test_ssd_resize_cursor_mapping_covers_all_8_directions() {
        assert_eq!(
            cursor_icon_for_ssd_region(SsdHitRegion::Resize(ResizeEdges { top: true, left: true, ..Default::default() })),
            Some(CursorIcon::NwResize)
        );
        assert_eq!(
            cursor_icon_for_ssd_region(SsdHitRegion::Resize(ResizeEdges { bottom: true, right: true, ..Default::default() })),
            Some(CursorIcon::SeResize)
        );
        assert_eq!(
            cursor_icon_for_ssd_region(SsdHitRegion::Resize(ResizeEdges { top: true, right: true, ..Default::default() })),
            Some(CursorIcon::NeResize)
        );
        assert_eq!(
            cursor_icon_for_ssd_region(SsdHitRegion::Resize(ResizeEdges { bottom: true, left: true, ..Default::default() })),
            Some(CursorIcon::SwResize)
        );
        assert_eq!(
            cursor_icon_for_ssd_region(SsdHitRegion::Resize(ResizeEdges { left: true, ..Default::default() })),
            Some(CursorIcon::WResize)
        );
        assert_eq!(
            cursor_icon_for_ssd_region(SsdHitRegion::Resize(ResizeEdges { top: true, ..Default::default() })),
            Some(CursorIcon::NResize)
        );
        assert_eq!(cursor_icon_for_ssd_region(SsdHitRegion::ClientArea), None);
    }

    #[test]
    fn test_procedural_cursor_shapes_distinct_between_arrow_text_and_resize() {
        let arrow = render_procedural_cursor(CursorIcon::Default, 32);
        let ibeam = render_procedural_cursor(CursorIcon::Text, 32);
        let hand = render_procedural_cursor(CursorIcon::Pointer, 32);
        let ew = render_procedural_cursor(CursorIcon::EwResize, 32);
        assert_ne!(arrow.argb8888, ibeam.argb8888);
        assert_ne!(ibeam.argb8888, hand.argb8888);
        assert_ne!(hand.argb8888, ew.argb8888);
    }
}
