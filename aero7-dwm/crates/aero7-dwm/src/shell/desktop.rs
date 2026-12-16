//! Scheme I Win7 Desktop Icons Layer & Right-Click Context Menu (Track A3).
//!
//! Strictly adheres to ADR-0003 M17.4 calibration:
//!   - Medium desktop tile: `96×88` near-square highlight box inside `104×124` grid cell
//!   - Uniform 4-sided 1px sky-blue border + single 1px inner white highlight (no thickened top edge)
//!   - Column-major Win7 layout above the 50px Superbar, grid-snap dragging, rubber-band multi-select,
//!     double-click launch, and Win7 right-click Desktop context menu.

use std::{
    collections::HashSet,
    ffi::{CString, c_char, c_double, c_int, c_uchar, c_void},
    path::PathBuf,
    sync::OnceLock,
    time::{Duration, Instant},
};

use libloading::Library;
use smithay::{
    backend::{allocator::Fourcc, renderer::element::memory::MemoryRenderBuffer},
    utils::{Logical, Point, Rectangle, Size, Transform},
};

use crate::{
    config::AERO_TASKBAR_H_PX,
    shell::{
        i18n::{Lang, t},
        settings::{resolve_bin_command, user_home_dir},
    },
};

/// ADR-0003 Win7 125% Medium Desktop Icon Grid & Tile geometry.
pub const DESKTOP_MARGIN_X: i32 = 16;
pub const DESKTOP_MARGIN_Y: i32 = 14;
pub const DESKTOP_CELL_W: i32 = 104;
pub const DESKTOP_CELL_H: i32 = 114;
pub const DESKTOP_TILE_W: i32 = 96;
pub const DESKTOP_TILE_H: i32 = 96;

/// Win7 Desktop Context Menu geometry.
pub const CTX_MENU_W: i32 = 226;
pub const CTX_ROW_H: i32 = 28;
pub const CTX_PAD_Y: i32 = 6;

#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub enum DesktopIconKind {
    Computer,
    UserFolder,
    Network,
    RecycleBin,
    Folder,
    DesktopApp,
    File,
}

#[derive(Debug, Clone)]
pub struct DesktopIcon {
    #[allow(dead_code)]
    pub id: String,
    pub label: String,
    pub kind: DesktopIconKind,
    pub col: i32,
    pub row: i32,
    pub launch_cmd: Vec<String>,
}

impl DesktopIcon {
    pub fn tile_rect(&self) -> Rectangle<i32, Logical> {
        let x = DESKTOP_MARGIN_X + self.col * DESKTOP_CELL_W;
        let y = DESKTOP_MARGIN_Y + self.row * DESKTOP_CELL_H;
        Rectangle::new(Point::from((x, y)), Size::from((DESKTOP_TILE_W, DESKTOP_TILE_H)))
    }
}

#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub enum ContextMenuAction {
    Refresh,
    NextWallpaper,
    DisplaySettings,
    Personalize,
    OpenTerminal,
}

pub const DESKTOP_CTX_ITEMS: &[(ContextMenuAction, &str)] = &[
    (ContextMenuAction::Refresh, "ctx.refresh"),
    (ContextMenuAction::NextWallpaper, "ctx.next_wallpaper"),
    (ContextMenuAction::DisplaySettings, "ctx.display_settings"),
    (ContextMenuAction::Personalize, "ctx.personalize"),
    (ContextMenuAction::OpenTerminal, "ctx.open_terminal"),
];

#[derive(Debug, Clone)]
pub struct DesktopContextMenu {
    pub origin: Point<i32, Logical>,
    pub hovered_idx: Option<usize>,
}

impl DesktopContextMenu {
    pub fn open_at(pt: Point<f64, Logical>, out_size: Size<i32, Logical>) -> Self {
        let h = Self::height();
        let max_x = (out_size.w - CTX_MENU_W - 8).max(4);
        let max_y = (out_size.h - AERO_TASKBAR_H_PX - h - 8).max(4);
        Self {
            origin: Point::from((
                (pt.x.round() as i32).clamp(4, max_x),
                (pt.y.round() as i32).clamp(4, max_y),
            )),
            hovered_idx: None,
        }
    }

    pub fn height() -> i32 {
        CTX_PAD_Y * 2 + (DESKTOP_CTX_ITEMS.len() as i32) * CTX_ROW_H
    }

    pub fn rect(&self) -> Rectangle<i32, Logical> {
        Rectangle::new(self.origin, Size::from((CTX_MENU_W, Self::height())))
    }

    pub fn hit_test(&self, pt: Point<f64, Logical>) -> Option<ContextMenuAction> {
        let idx = self.hit_index(pt)?;
        DESKTOP_CTX_ITEMS.get(idx).map(|(act, _)| *act)
    }

    pub fn hit_index(&self, pt: Point<f64, Logical>) -> Option<usize> {
        let p = Point::from((pt.x.floor() as i32, pt.y.floor() as i32));
        let r = self.rect();
        if !r.contains(p) {
            return None;
        }
        let rel_y = p.y - r.loc.y - CTX_PAD_Y;
        if rel_y < 0 {
            return None;
        }
        let idx = (rel_y / CTX_ROW_H) as usize;
        (idx < DESKTOP_CTX_ITEMS.len()).then_some(idx)
    }
}

#[derive(Debug, Clone)]
pub struct DesktopRubberBand {
    pub start: Point<f64, Logical>,
    pub current: Point<f64, Logical>,
}

impl DesktopRubberBand {
    pub fn rect(&self) -> Rectangle<i32, Logical> {
        let x0 = self.start.x.min(self.current.x).round() as i32;
        let y0 = self.start.y.min(self.current.y).round() as i32;
        let x1 = self.start.x.max(self.current.x).round() as i32;
        let y1 = self.start.y.max(self.current.y).round() as i32;
        Rectangle::new(Point::from((x0, y0)), Size::from(((x1 - x0).max(1), (y1 - y0).max(1))))
    }
}

#[derive(Debug, Clone)]
pub struct DesktopIconDrag {
    pub icon_idx: usize,
    pub start_pointer: Point<f64, Logical>,
}

/// Interactive Scheme I Win7 Desktop Icons state.
pub struct DesktopState {
    pub icons: Vec<DesktopIcon>,
    pub hovered_idx: Option<usize>,
    pub selected: HashSet<usize>,
    pub rubber_band: Option<DesktopRubberBand>,
    pub active_drag: Option<DesktopIconDrag>,
    pub last_click: Option<(usize, Instant, Point<f64, Logical>)>,
    pub generation: u64,
    pub language: Lang,
}

impl DesktopState {
    /// Scan 4 classic Win7 system icons + real `~/Desktop` entries into column-major grid.
    pub fn scan(lang: Lang) -> Self {
        let mut s = Self {
            icons: Vec::new(),
            hovered_idx: None,
            selected: HashSet::new(),
            rubber_band: None,
            active_drag: None,
            last_click: None,
            generation: 1,
            language: lang,
        };
        s.rebuild_icons(lang, Size::from((2560, 1440)));
        s
    }

    pub fn max_rows_for_output(out_size: Size<i32, Logical>) -> i32 {
        let usable_h = (out_size.h - AERO_TASKBAR_H_PX - DESKTOP_MARGIN_Y * 2).max(DESKTOP_CELL_H);
        (usable_h / DESKTOP_CELL_H).max(1)
    }

    pub fn rebuild_icons(&mut self, lang: Lang, out_size: Size<i32, Logical>) {
        self.language = lang;
        let explorer = resolve_bin_command("aero7-explorer");
        let home = user_home_dir();
        let home_str = home.to_string_lossy().into_owned();
        let trash_dir = home.join(".local/share/Trash/files");

        let mut list: Vec<(String, String, DesktopIconKind, Vec<String>)> = vec![
            (
                "sys:computer".into(),
                t(lang, "desktop.computer").into(),
                DesktopIconKind::Computer,
                vec![explorer.clone(), "/".into()],
            ),
            (
                "sys:user".into(),
                t(lang, "desktop.user").into(),
                DesktopIconKind::UserFolder,
                vec![explorer.clone(), home_str],
            ),
            (
                "sys:network".into(),
                t(lang, "desktop.network").into(),
                DesktopIconKind::Network,
                vec![resolve_bin_command("aero7-control-panel"), "--page".into(), "network".into()],
            ),
            (
                "sys:trash".into(),
                t(lang, "desktop.recycle_bin").into(),
                DesktopIconKind::RecycleBin,
                vec![explorer.clone(), trash_dir.to_string_lossy().into_owned()],
            ),
        ];

        // Scan ~/Desktop for user folders, files, and .desktop launchers (capped cleanly to 24 extra)
        let desktop_dir = home.join("Desktop");
        if let Ok(rd) = std::fs::read_dir(&desktop_dir) {
            let mut entries: Vec<PathBuf> = rd
                .flatten()
                .map(|e| e.path())
                .filter(|p| {
                    p.file_name()
                        .and_then(|n| n.to_str())
                        .map(|n| !n.starts_with('.'))
                        .unwrap_or(false)
                })
                .collect();
            entries.sort();
            for path in entries.into_iter().take(24) {
                let name = path
                    .file_name()
                    .and_then(|n| n.to_str())
                    .unwrap_or("Item")
                    .to_string();
                if path.is_dir() {
                    list.push((
                        format!("dir:{name}"),
                        name,
                        DesktopIconKind::Folder,
                        vec![explorer.clone(), path.to_string_lossy().into_owned()],
                    ));
                } else if path.extension().and_then(|e| e.to_str()) == Some("desktop") {
                    let (d_name, d_exec) = parse_desktop_entry(&path, &name);
                    list.push((
                        format!("app:{name}"),
                        d_name,
                        DesktopIconKind::DesktopApp,
                        d_exec,
                    ));
                } else {
                    list.push((
                        format!("file:{name}"),
                        name,
                        DesktopIconKind::File,
                        vec!["xdg-open".into(), path.to_string_lossy().into_owned()],
                    ));
                }
            }
        }

        let max_rows = Self::max_rows_for_output(out_size);
        self.icons = list
            .into_iter()
            .enumerate()
            .map(|(i, (id, label, kind, launch_cmd))| {
                let col = (i as i32) / max_rows;
                let row = (i as i32) % max_rows;
                DesktopIcon {
                    id,
                    label,
                    kind,
                    col,
                    row,
                    launch_cmd,
                }
            })
            .collect();
        self.selected.clear();
        self.hovered_idx = None;
        self.generation = self.generation.wrapping_add(1);
    }

    pub fn update_language(&mut self, lang: Lang, out_size: Size<i32, Logical>) {
        if self.language != lang {
            self.rebuild_icons(lang, out_size);
        }
    }

    pub fn hit_test_icon(&self, pt: Point<f64, Logical>) -> Option<usize> {
        let p = Point::from((pt.x.floor() as i32, pt.y.floor() as i32));
        self.icons.iter().position(|ic| ic.tile_rect().contains(p))
    }

    pub fn update_hover(&mut self, pt: Point<f64, Logical>) -> bool {
        let next = self.hit_test_icon(pt);
        if next != self.hovered_idx {
            self.hovered_idx = next;
            self.generation = self.generation.wrapping_add(1);
            true
        } else {
            false
        }
    }

    /// Snap a dropped icon to the nearest valid grid cell on the output.
    pub fn snap_icon_to_point(
        &mut self,
        idx: usize,
        pt: Point<f64, Logical>,
        out_size: Size<i32, Logical>,
    ) {
        let max_rows = Self::max_rows_for_output(out_size);
        let max_cols = ((out_size.w - DESKTOP_MARGIN_X * 2) / DESKTOP_CELL_W).max(1);
        let target_col = (((pt.x.round() as i32) - DESKTOP_MARGIN_X) / DESKTOP_CELL_W)
            .clamp(0, max_cols - 1);
        let target_row = (((pt.y.round() as i32) - DESKTOP_MARGIN_Y) / DESKTOP_CELL_H)
            .clamp(0, max_rows - 1);

        let occupied = self
            .icons
            .iter()
            .enumerate()
            .any(|(i, ic)| i != idx && ic.col == target_col && ic.row == target_row);
        if !occupied {
            if let Some(ic) = self.icons.get_mut(idx) {
                if ic.col != target_col || ic.row != target_row {
                    ic.col = target_col;
                    ic.row = target_row;
                    self.generation = self.generation.wrapping_add(1);
                }
            }
        }
    }

    /// Select all icons intersecting the current rubber-band rectangle.
    pub fn update_rubber_band(&mut self, current: Point<f64, Logical>) {
        if let Some(ref mut rb) = self.rubber_band {
            rb.current = current;
            let sel_rect = rb.rect();
            let mut next_sel = HashSet::new();
            for (i, ic) in self.icons.iter().enumerate() {
                if rects_intersect(sel_rect, ic.tile_rect()) {
                    next_sel.insert(i);
                }
            }
            self.selected = next_sel;
            self.generation = self.generation.wrapping_add(1);
        }
    }

    /// Handle left click on desktop; returns `Some(argv)` if double-clicked on an icon!
    pub fn handle_left_press(&mut self, pt: Point<f64, Logical>, now: Instant) -> Option<Vec<String>> {
        if let Some(idx) = self.hit_test_icon(pt) {
            let is_double = self
                .last_click
                .map(|(last_idx, last_t, last_pt)| {
                    last_idx == idx
                        && now.saturating_duration_since(last_t) <= Duration::from_millis(420)
                        && (pt.x - last_pt.x).abs() <= 8.0
                        && (pt.y - last_pt.y).abs() <= 8.0
                })
                .unwrap_or(false);

            self.selected.clear();
            self.selected.insert(idx);
            self.generation = self.generation.wrapping_add(1);

            if is_double {
                self.last_click = None;
                self.active_drag = None;
                return self.icons.get(idx).map(|ic| ic.launch_cmd.clone());
            }

            self.last_click = Some((idx, now, pt));
            if self.icons.get(idx).is_some() {
                self.active_drag = Some(DesktopIconDrag {
                    icon_idx: idx,
                    start_pointer: pt,
                });
            }
            None
        } else {
            self.selected.clear();
            self.last_click = None;
            self.rubber_band = Some(DesktopRubberBand {
                start: pt,
                current: pt,
            });
            self.generation = self.generation.wrapping_add(1);
            None
        }
    }

    pub fn handle_left_release(&mut self, pt: Point<f64, Logical>, out_size: Size<i32, Logical>) {
        if let Some(drag) = self.active_drag.take() {
            let dist = (pt.x - drag.start_pointer.x).hypot(pt.y - drag.start_pointer.y);
            if dist > 12.0 {
                self.snap_icon_to_point(drag.icon_idx, pt, out_size);
            }
        }
        if self.rubber_band.take().is_some() {
            self.generation = self.generation.wrapping_add(1);
        }
    }
}

fn rects_intersect(a: Rectangle<i32, Logical>, b: Rectangle<i32, Logical>) -> bool {
    a.loc.x < b.loc.x + b.size.w
        && a.loc.x + a.size.w > b.loc.x
        && a.loc.y < b.loc.y + b.size.h
        && a.loc.y + a.size.h > b.loc.y
}

fn parse_desktop_entry(path: &PathBuf, fallback_name: &str) -> (String, Vec<String>) {
    let mut name = fallback_name.trim_end_matches(".desktop").to_string();
    let mut exec = vec!["xdg-open".into(), path.to_string_lossy().into_owned()];
    if let Ok(txt) = std::fs::read_to_string(path) {
        let mut in_main = false;
        for line in txt.lines() {
            let trimmed = line.trim();
            if trimmed.starts_with('[') {
                in_main = trimmed == "[Desktop Entry]";
                continue;
            }
            if !in_main {
                continue;
            }
            if let Some(v) = trimmed.strip_prefix("Name=") {
                if !v.trim().is_empty() {
                    name = v.trim().to_string();
                }
            } else if let Some(v) = trimmed.strip_prefix("Exec=") {
                let parts: Vec<String> = v
                    .split_whitespace()
                    .filter(|tok| !tok.starts_with('%'))
                    .map(|s| s.trim_matches('"').to_string())
                    .filter(|s| !s.is_empty())
                    .collect();
                if !parts.is_empty() {
                    exec = parts;
                }
            }
        }
    }
    (name, exec)
}

// ============================================================================
// Cached Cairo/Pango Renderer for Desktop Icons (OnceLock resident, zero idle cost)
// ============================================================================

struct DesktopCairoFns {
    surf_create: unsafe extern "C" fn(c_int, c_int, c_int) -> *mut c_void,
    surf_flush: unsafe extern "C" fn(*mut c_void),
    get_data: unsafe extern "C" fn(*mut c_void) -> *const c_uchar,
    get_stride: unsafe extern "C" fn(*mut c_void) -> c_int,
    surf_destroy: unsafe extern "C" fn(*mut c_void),
    cr_create: unsafe extern "C" fn(*mut c_void) -> *mut c_void,
    cr_destroy: unsafe extern "C" fn(*mut c_void),
    set_rgba: unsafe extern "C" fn(*mut c_void, c_double, c_double, c_double, c_double),
    set_lw: unsafe extern "C" fn(*mut c_void, c_double),
    rect: unsafe extern "C" fn(*mut c_void, c_double, c_double, c_double, c_double),
    arc: unsafe extern "C" fn(*mut c_void, c_double, c_double, c_double, c_double, c_double),
    fill: unsafe extern "C" fn(*mut c_void),
    fill_preserve: unsafe extern "C" fn(*mut c_void),
    stroke: unsafe extern "C" fn(*mut c_void),
    new_sub_path: unsafe extern "C" fn(*mut c_void),
    move_to: unsafe extern "C" fn(*mut c_void, c_double, c_double),
    pc_create_layout: unsafe extern "C" fn(*mut c_void) -> *mut c_void,
    pc_show_layout: unsafe extern "C" fn(*mut c_void, *mut c_void),
    pango_set_text: unsafe extern "C" fn(*mut c_void, *const c_char, c_int),
    pango_set_width: unsafe extern "C" fn(*mut c_void, c_int),
    pango_set_ellipsize: unsafe extern "C" fn(*mut c_void, c_int),
    pango_set_align: unsafe extern "C" fn(*mut c_void, c_int),
    pango_desc_from_str: unsafe extern "C" fn(*const c_char) -> *mut c_void,
    pango_desc_free: unsafe extern "C" fn(*mut c_void),
    pango_set_desc: unsafe extern "C" fn(*mut c_void, *const c_void),
    g_object_unref: unsafe extern "C" fn(*mut c_void),
}

unsafe impl Send for DesktopCairoFns {}
unsafe impl Sync for DesktopCairoFns {}

static DESKTOP_CAIRO: OnceLock<Option<DesktopCairoFns>> = OnceLock::new();

fn cairo_fns() -> Option<&'static DesktopCairoFns> {
    DESKTOP_CAIRO
        .get_or_init(|| unsafe {
            let c = Library::new("libcairo.so.2").ok()?;
            let pc = Library::new("libpangocairo-1.0.so.0").ok()?;
            let p = Library::new("libpango-1.0.so.0").ok()?;
            let g = Library::new("libgobject-2.0.so.0").ok()?;
            let fns = DesktopCairoFns {
                surf_create: *c.get(b"cairo_image_surface_create\0").ok()?,
                surf_flush: *c.get(b"cairo_surface_flush\0").ok()?,
                get_data: *c.get(b"cairo_image_surface_get_data\0").ok()?,
                get_stride: *c.get(b"cairo_image_surface_get_stride\0").ok()?,
                surf_destroy: *c.get(b"cairo_surface_destroy\0").ok()?,
                cr_create: *c.get(b"cairo_create\0").ok()?,
                cr_destroy: *c.get(b"cairo_destroy\0").ok()?,
                set_rgba: *c.get(b"cairo_set_source_rgba\0").ok()?,
                set_lw: *c.get(b"cairo_set_line_width\0").ok()?,
                rect: *c.get(b"cairo_rectangle\0").ok()?,
                arc: *c.get(b"cairo_arc\0").ok()?,
                fill: *c.get(b"cairo_fill\0").ok()?,
                fill_preserve: *c.get(b"cairo_fill_preserve\0").ok()?,
                stroke: *c.get(b"cairo_stroke\0").ok()?,
                new_sub_path: *c.get(b"cairo_new_sub_path\0").ok()?,
                move_to: *c.get(b"cairo_move_to\0").ok()?,
                pc_create_layout: *pc.get(b"pango_cairo_create_layout\0").ok()?,
                pc_show_layout: *pc.get(b"pango_cairo_show_layout\0").ok()?,
                pango_set_text: *p.get(b"pango_layout_set_text\0").ok()?,
                pango_set_width: *p.get(b"pango_layout_set_width\0").ok()?,
                pango_set_ellipsize: *p.get(b"pango_layout_set_ellipsize\0").ok()?,
                pango_set_align: *p.get(b"pango_layout_set_alignment\0").ok()?,
                pango_desc_from_str: *p.get(b"pango_font_description_from_string\0").ok()?,
                pango_desc_free: *p.get(b"pango_font_description_free\0").ok()?,
                pango_set_desc: *p.get(b"pango_layout_set_font_description\0").ok()?,
                g_object_unref: *g.get(b"g_object_unref\0").ok()?,
            };
            std::mem::forget(c);
            std::mem::forget(pc);
            std::mem::forget(p);
            std::mem::forget(g);
            Some(fns)
        })
        .as_ref()
}

pub struct DesktopIconsCache {
    last_key: Option<(Size<i32, Logical>, u64)>,
    buf: Option<MemoryRenderBuffer>,
}

impl DesktopIconsCache {
    pub fn new() -> Self {
        Self {
            last_key: None,
            buf: None,
        }
    }

    pub fn render_overlay(
        &mut self,
        desktop: &DesktopState,
        out_size: Size<i32, Logical>,
    ) -> Option<&MemoryRenderBuffer> {
        let key = (out_size, desktop.generation);
        if self.last_key == Some(key) && self.buf.is_some() {
            return self.buf.as_ref();
        }
        let f = cairo_fns()?;
        let w = out_size.w.max(320);
        let h = (out_size.h - AERO_TASKBAR_H_PX).max(200);

        let pixels = unsafe {
            let surf = (f.surf_create)(0, w, h); // CAIRO_FORMAT_ARGB32
            if surf.is_null() {
                return None;
            }
            let cr = (f.cr_create)(surf);
            let font_c = CString::new("Segoe UI, Microsoft YaHei, Noto Sans CJK SC, Sans 9.2").ok()?;
            let desc = (f.pango_desc_from_str)(font_c.as_ptr());

            for (i, icon) in desktop.icons.iter().enumerate() {
                let r = icon.tile_rect();
                if r.loc.x + r.size.w > w || r.loc.y + r.size.h > h {
                    continue;
                }
                let is_sel = desktop.selected.contains(&i);
                let is_hov = desktop.hovered_idx == Some(i);

                // ADR-0003 M17.4: Uniform 4-sided 1px sky-blue border + single 1px inner white glow
                if is_sel || is_hov {
                    let (fr, fg, fb, fa) = if is_sel && is_hov {
                        (0.45, 0.74, 0.98, 0.42)
                    } else if is_sel {
                        (0.36, 0.68, 0.96, 0.34)
                    } else {
                        (0.62, 0.84, 1.0, 0.22)
                    };
                    (f.rect)(cr, r.loc.x as f64 + 0.5, r.loc.y as f64 + 0.5, r.size.w as f64 - 1.0, r.size.h as f64 - 1.0);
                    (f.set_rgba)(cr, fr, fg, fb, fa);
                    (f.fill_preserve)(cr);
                    (f.set_rgba)(cr, 0.56, 0.82, 1.0, if is_sel { 0.86 } else { 0.66 });
                    (f.set_lw)(cr, 1.0);
                    (f.stroke)(cr);

                    (f.rect)(cr, r.loc.x as f64 + 1.5, r.loc.y as f64 + 1.5, r.size.w as f64 - 3.0, r.size.h as f64 - 3.0);
                    (f.set_rgba)(cr, 1.0, 1.0, 1.0, if is_sel { 0.52 } else { 0.40 });
                    (f.set_lw)(cr, 1.0);
                    (f.stroke)(cr);
                }

                // Crisp procedural Aero7 44x44 icon emblem centered in top half of tile
                let ix = r.loc.x as f64 + (r.size.w as f64 - 44.0) * 0.5;
                let iy = r.loc.y as f64 + 8.0;
                draw_aero_icon_glyph(f, cr, ix, iy, icon.kind);

                // Centered white Win7 desktop text with crisp dark drop shadow
                if let Ok(c_txt) = CString::new(icon.label.as_str()) {
                    let layout = (f.pc_create_layout)(cr);
                    (f.pango_set_desc)(layout, desc);
                    (f.pango_set_width)(layout, (r.size.w - 8) * 1024);
                    (f.pango_set_ellipsize)(layout, 3); // PANGO_ELLIPSIZE_END
                    (f.pango_set_align)(layout, 1); // PANGO_ALIGN_CENTER
                    (f.pango_set_text)(layout, c_txt.as_ptr(), -1);

                    // Drop shadow
                    (f.move_to)(cr, r.loc.x as f64 + 5.0, r.loc.y as f64 + 59.0);
                    (f.set_rgba)(cr, 0.0, 0.0, 0.0, 0.82);
                    (f.pc_show_layout)(cr, layout);
                    // Crisp white foreground
                    (f.move_to)(cr, r.loc.x as f64 + 4.0, r.loc.y as f64 + 58.0);
                    (f.set_rgba)(cr, 1.0, 1.0, 1.0, 0.98);
                    (f.pc_show_layout)(cr, layout);
                    (f.g_object_unref)(layout);
                }
            }

            // Translucent sky-blue Win7 rubber-band selection box
            if let Some(ref rb) = desktop.rubber_band {
                let rr = rb.rect();
                (f.rect)(cr, rr.loc.x as f64 + 0.5, rr.loc.y as f64 + 0.5, rr.size.w as f64, rr.size.h as f64);
                (f.set_rgba)(cr, 0.20, 0.60, 0.98, 0.24);
                (f.fill_preserve)(cr);
                (f.set_rgba)(cr, 0.20, 0.60, 1.0, 0.90);
                (f.set_lw)(cr, 1.0);
                (f.stroke)(cr);
            }

            (f.pango_desc_free)(desc);
            (f.surf_flush)(surf);
            let ptr = (f.get_data)(surf);
            let stride = (f.get_stride)(surf) as usize;
            let row_bytes = (w as usize) * 4;
            let mut out = vec![0u8; row_bytes * (h as usize)];
            if !ptr.is_null() && stride >= row_bytes {
                for y in 0..(h as usize) {
                    let src = std::slice::from_raw_parts(ptr.add(y * stride), row_bytes);
                    out[y * row_bytes..(y + 1) * row_bytes].copy_from_slice(src);
                }
            }
            (f.cr_destroy)(cr);
            (f.surf_destroy)(surf);
            out
        };

        self.last_key = Some(key);
        self.buf = Some(MemoryRenderBuffer::from_slice(
            &pixels,
            Fourcc::Argb8888,
            Size::from((w, h)),
            1,
            Transform::Normal,
            None,
        ));
        self.buf.as_ref()
    }
}

unsafe fn draw_aero_icon_glyph(
    f: &DesktopCairoFns,
    cr: *mut c_void,
    x: f64,
    y: f64,
    kind: DesktopIconKind,
) {
    match kind {
        DesktopIconKind::Computer => {
            // Glossy widescreen monitor bezel + cyan aurora display + chrome stand
            (f.rect)(cr, x + 3.0, y + 4.0, 38.0, 27.0);
            (f.set_rgba)(cr, 0.16, 0.22, 0.30, 0.96);
            (f.fill_preserve)(cr);
            (f.set_rgba)(cr, 0.82, 0.90, 0.98, 0.90);
            (f.set_lw)(cr, 1.2);
            (f.stroke)(cr);
            (f.rect)(cr, x + 6.0, y + 7.0, 32.0, 20.0);
            (f.set_rgba)(cr, 0.14, 0.56, 0.90, 0.96);
            (f.fill)(cr);
            (f.rect)(cr, x + 18.0, y + 31.0, 8.0, 6.0);
            (f.set_rgba)(cr, 0.68, 0.74, 0.82, 0.95);
            (f.fill)(cr);
            (f.rect)(cr, x + 11.0, y + 37.0, 22.0, 3.5);
            (f.set_rgba)(cr, 0.78, 0.84, 0.90, 0.96);
            (f.fill)(cr);
        }
        DesktopIconKind::UserFolder | DesktopIconKind::Folder => {
            // Classic Win7 golden-amber manila folder with glossy front leaf
            (f.rect)(cr, x + 4.0, y + 8.0, 16.0, 6.0);
            (f.set_rgba)(cr, 0.86, 0.64, 0.16, 0.96);
            (f.fill)(cr);
            (f.rect)(cr, x + 4.0, y + 12.0, 36.0, 26.0);
            (f.set_rgba)(cr, 0.96, 0.78, 0.28, 0.96);
            (f.fill_preserve)(cr);
            (f.set_rgba)(cr, 0.64, 0.44, 0.08, 0.88);
            (f.set_lw)(cr, 1.1);
            (f.stroke)(cr);
            (f.rect)(cr, x + 6.0, y + 14.0, 32.0, 8.0);
            (f.set_rgba)(cr, 1.0, 0.95, 0.74, 0.45);
            (f.fill)(cr);
        }
        DesktopIconKind::Network => {
            // Win7 sapphire-cyan crystal globe + network bar
            (f.new_sub_path)(cr);
            (f.arc)(cr, x + 22.0, y + 19.0, 14.0, 0.0, 2.0 * std::f64::consts::PI);
            (f.set_rgba)(cr, 0.12, 0.56, 0.88, 0.95);
            (f.fill_preserve)(cr);
            (f.set_rgba)(cr, 0.80, 0.94, 1.0, 0.92);
            (f.set_lw)(cr, 1.4);
            (f.stroke)(cr);
            (f.rect)(cr, x + 8.0, y + 36.0, 28.0, 4.0);
            (f.set_rgba)(cr, 0.24, 0.76, 0.42, 0.95);
            (f.fill)(cr);
        }
        DesktopIconKind::RecycleBin => {
            // Frosted crystal Win7 wastebasket with emerald recycle badge
            (f.rect)(cr, x + 10.0, y + 8.0, 24.0, 31.0);
            (f.set_rgba)(cr, 0.76, 0.86, 0.94, 0.84);
            (f.fill_preserve)(cr);
            (f.set_rgba)(cr, 0.95, 0.98, 1.0, 0.92);
            (f.set_lw)(cr, 1.3);
            (f.stroke)(cr);
            (f.new_sub_path)(cr);
            (f.arc)(cr, x + 22.0, y + 24.0, 7.0, 0.0, 2.0 * std::f64::consts::PI);
            (f.set_rgba)(cr, 0.18, 0.68, 0.34, 0.92);
            (f.fill)(cr);
        }
        DesktopIconKind::DesktopApp => {
            (f.rect)(cr, x + 6.0, y + 6.0, 32.0, 32.0);
            (f.set_rgba)(cr, 0.18, 0.50, 0.86, 0.94);
            (f.fill_preserve)(cr);
            (f.set_rgba)(cr, 0.90, 0.96, 1.0, 0.90);
            (f.set_lw)(cr, 1.3);
            (f.stroke)(cr);
        }
        DesktopIconKind::File => {
            (f.rect)(cr, x + 9.0, y + 5.0, 26.0, 34.0);
            (f.set_rgba)(cr, 0.97, 0.98, 1.0, 0.96);
            (f.fill_preserve)(cr);
            (f.set_rgba)(cr, 0.48, 0.58, 0.70, 0.90);
            (f.set_lw)(cr, 1.2);
            (f.stroke)(cr);
        }
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn test_desktop_grid_hit_test_selection_and_double_click() {
        let mut d = DesktopState::scan(Lang::ZhCn);
        assert!(d.icons.len() >= 4);
        let first_rect = d.icons[0].tile_rect();
        let center = Point::from((
            (first_rect.loc.x + first_rect.size.w / 2) as f64,
            (first_rect.loc.y + first_rect.size.h / 2) as f64,
        ));
        assert_eq!(d.hit_test_icon(center), Some(0));

        let t0 = Instant::now();
        // Single click selects icon 0 without launching
        assert!(d.handle_left_press(center, t0).is_none());
        assert!(d.selected.contains(&0));
        // Double click within 200ms launches command
        let launched = d.handle_left_press(center, t0 + Duration::from_millis(180));
        assert!(launched.is_some());
    }

    #[test]
    fn test_desktop_rubber_band_multi_select_and_grid_snap() {
        let mut d = DesktopState::scan(Lang::En);
        let t0 = Instant::now();
        // Press empty space right of column 0 -> starts rubber band
        d.handle_left_press(Point::from((180.0, 10.0)), t0);
        assert!(d.rubber_band.is_some());
        // Drag across first 2 icons
        d.update_rubber_band(Point::from((20.0, 200.0)));
        assert!(d.selected.contains(&0));
        assert!(d.selected.contains(&1));
        d.handle_left_release(Point::from((20.0, 200.0)), Size::from((2560, 1440)));
        assert!(d.rubber_band.is_none());

        // Snap icon 0 into column 3, row 2
        d.snap_icon_to_point(0, Point::from((360.0, 260.0)), Size::from((2560, 1440)));
        assert_eq!(d.icons[0].col, 3);
        assert_eq!(d.icons[0].row, 2);
    }

    #[test]
    fn test_desktop_context_menu_clamping_and_hit_test() {
        let out = Size::from((2560, 1440));
        // Right-clicking near bottom-right corner clamps cleanly above Superbar
        let menu = DesktopContextMenu::open_at(Point::from((2520.0, 1410.0)), out);
        let r = menu.rect();
        assert!(r.loc.x + r.size.w <= out.w);
        assert!(r.loc.y + r.size.h <= out.h - AERO_TASKBAR_H_PX);
        assert_eq!(
            menu.hit_test(Point::from(((r.loc.x + 20) as f64, (r.loc.y + CTX_PAD_Y + 8) as f64))),
            Some(ContextMenuAction::Refresh)
        );
        assert_eq!(
            menu.hit_test(Point::from(((r.loc.x + 20) as f64, (r.loc.y + CTX_PAD_Y + CTX_ROW_H + 8) as f64))),
            Some(ContextMenuAction::NextWallpaper)
        );
    }

    #[test]
    fn test_desktop_occupied_cell_rejection_and_language_switch() {
        let mut d = DesktopState::scan(Lang::En);
        assert_eq!(d.icons[0].label, "Computer");
        let orig_col = d.icons[0].col;
        let orig_row = d.icons[0].row;
        // Attempt to snap icon 0 onto icon 1's occupied cell -> must reject cleanly
        let second_rect = d.icons[1].tile_rect();
        d.snap_icon_to_point(
            0,
            Point::from(((second_rect.loc.x + 10) as f64, (second_rect.loc.y + 10) as f64)),
            Size::from((2560, 1440)),
        );
        assert_eq!((d.icons[0].col, d.icons[0].row), (orig_col, orig_row));

        // Live language switch updates labels immediately
        d.update_language(Lang::Ja, Size::from((2560, 1440)));
        assert_eq!(d.icons[0].label, "コンピューター");
        assert_eq!(d.icons[3].label, "ごみ箱");
    }

    #[test]
    fn test_desktop_hover_updates_generation_only_on_change() {
        let mut d = DesktopState::scan(Lang::ZhCn);
        let g0 = d.generation;
        let r = d.icons[0].tile_rect();
        let pt = Point::from(((r.loc.x + 12) as f64, (r.loc.y + 12) as f64));
        assert!(d.update_hover(pt));
        assert_eq!(d.hovered_idx, Some(0));
        let g1 = d.generation;
        assert_ne!(g1, g0);
        // Same point again -> no dirty bump!
        assert!(!d.update_hover(pt));
        assert_eq!(d.generation, g1);
    }
}
