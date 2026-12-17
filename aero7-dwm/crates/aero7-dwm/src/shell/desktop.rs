//! Scheme I Win7 Desktop Icons Layer & Right-Click Context Menu (Track A3).
//!
//! Strictly adheres to ADR-0003 M17.4 calibration:
//!   - Medium desktop tile: `96×88` near-square highlight box inside `104×124` grid cell
//!   - Uniform 4-sided 1px sky-blue border + single 1px inner white highlight (no thickened top edge)
//!   - Column-major Win7 layout above the 50px Superbar, grid-snap dragging, rubber-band multi-select,
//!     double-click launch, and Win7 right-click Desktop context menu.

use std::{
    collections::HashSet,
    ffi::c_void,
    path::PathBuf,
    time::{Duration, Instant},
};

use smithay::{
    backend::renderer::element::memory::MemoryRenderBuffer,
    utils::{Logical, Point, Rectangle, Size},
};

use crate::{
    config::AERO_TASKBAR_H_PX,
    shell::{
        atlas::load_atlas_sprite,
        cairo_util::{
            ShellCairoFns, cleartype_dpi, draw_argb32_surface, draw_glass_text,
            render_to_memory_buffer,
        },
        i18n::{Lang, t},
        icon_theme::{load_theme_icon, mime_icon_for_filename},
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
    pub icon_name: String,
    pub is_shortcut: bool,
    pub col: i32,
    pub row: i32,
    pub launch_cmd: Vec<String>,
}

/// Strip the internal `"file:"` / `"dir:"` / `"app:"` prefix from a `DesktopIcon::id`
/// so filesystem operations (`fs::rename`) target the real `~/Desktop/<filename>`.
pub fn strip_desktop_icon_id_prefix(id: &str) -> (&str, &str) {
    for prefix in ["file:", "dir:", "app:"] {
        if let Some(rest) = id.strip_prefix(prefix) {
            return (prefix, rest);
        }
    }
    ("", id)
}

impl DesktopIcon {
    #[cfg_attr(not(test), allow(dead_code))]
    pub fn tile_rect(&self) -> Rectangle<i32, Logical> {
        let x = DESKTOP_MARGIN_X + self.col * DESKTOP_CELL_W;
        let y = DESKTOP_MARGIN_Y + self.row * DESKTOP_CELL_H;
        Rectangle::new(Point::from((x, y)), Size::from((DESKTOP_TILE_W, DESKTOP_TILE_H)))
    }

    /// Tile rectangle offset cleanly inside the active taskbar-clamped desktop `work_area`
    /// (`Top`/`Bottom`/`Left`/`Right` docked taskbars never cover desktop icons!).
    pub fn tile_rect_in(&self, work_area: Rectangle<i32, Logical>) -> Rectangle<i32, Logical> {
        let x = work_area.loc.x + DESKTOP_MARGIN_X + self.col * DESKTOP_CELL_W;
        let y = work_area.loc.y + DESKTOP_MARGIN_Y + self.row * DESKTOP_CELL_H;
        Rectangle::new(Point::from((x, y)), Size::from((DESKTOP_TILE_W, DESKTOP_TILE_H)))
    }
}

#[derive(Debug, Clone, Copy, PartialEq, Eq, Default)]
pub enum DesktopIconSize {
    Large,
    #[default]
    Medium,
    Small,
}

impl DesktopIconSize {
    pub const fn icon_px(self) -> i32 {
        match self {
            Self::Large => 64,
            Self::Medium => 48,
            Self::Small => 32,
        }
    }
}

#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub enum ContextMenuAction {
    Refresh,
    NextWallpaper,
    ViewLarge,
    ViewMedium,
    ViewSmall,
    SortByName,
    SortByType,
    DisplaySettings,
    Gadgets,
    Personalize,
    OpenTerminal,
}

pub const DESKTOP_CTX_ITEMS: &[(ContextMenuAction, &str)] = &[
    (ContextMenuAction::Refresh, "ctx.refresh"),
    (ContextMenuAction::NextWallpaper, "ctx.next_wallpaper"),
    (ContextMenuAction::ViewLarge, "ctx.view_large"),
    (ContextMenuAction::ViewMedium, "ctx.view_medium"),
    (ContextMenuAction::ViewSmall, "ctx.view_small"),
    (ContextMenuAction::SortByName, "ctx.sort_name"),
    (ContextMenuAction::SortByType, "ctx.sort_type"),
    (ContextMenuAction::DisplaySettings, "ctx.display_settings"),
    (ContextMenuAction::Gadgets, "ctx.gadgets"),
    (ContextMenuAction::Personalize, "ctx.personalize"),
    (ContextMenuAction::OpenTerminal, "ctx.open_terminal"),
];

#[derive(Debug, Clone)]
pub struct DesktopContextMenu {
    pub origin: Point<i32, Logical>,
    pub hovered_idx: Option<usize>,
}

impl DesktopContextMenu {
    #[cfg_attr(not(test), allow(dead_code))]
    pub fn open_at(pt: Point<f64, Logical>, out_size: Size<i32, Logical>) -> Self {
        let work_area = Rectangle::new(
            Point::from((0, 0)),
            Size::from((out_size.w, (out_size.h - AERO_TASKBAR_H_PX).max(160))),
        );
        Self::open_in_work_area(pt, work_area)
    }

    pub fn open_in_work_area(pt: Point<f64, Logical>, work_area: Rectangle<i32, Logical>) -> Self {
        let h = Self::height();
        let min_x = work_area.loc.x + 4;
        let min_y = work_area.loc.y + 4;
        let max_x = (work_area.loc.x + work_area.size.w - CTX_MENU_W - 8).max(min_x);
        let max_y = (work_area.loc.y + work_area.size.h - h - 8).max(min_y);
        Self {
            origin: Point::from((
                (pt.x.round() as i32).clamp(min_x, max_x),
                (pt.y.round() as i32).clamp(min_y, max_y),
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
    pub icon_size: DesktopIconSize,
    pub hovered_idx: Option<usize>,
    pub selected: HashSet<usize>,
    pub rubber_band: Option<DesktopRubberBand>,
    pub active_drag: Option<DesktopIconDrag>,
    pub last_click: Option<(usize, Instant, Point<f64, Logical>)>,
    /// SM2-20: Active F2 inline rename state `(icon_idx, draft_text)`.
    pub renaming: Option<(usize, String)>,
    /// Active desktop work area clamped away from whichever taskbar edge (`Top`/`Bottom`/`Left`/`Right`) is docked.
    pub work_area: Rectangle<i32, Logical>,
    pub generation: u64,
    pub language: Lang,
}

impl DesktopState {
    /// Scan 4 classic Win7 system icons + real `~/Desktop` entries into column-major grid.
    pub fn scan(lang: Lang) -> Self {
        let mut s = Self {
            icons: Vec::new(),
            icon_size: DesktopIconSize::Medium,
            hovered_idx: None,
            selected: HashSet::new(),
            rubber_band: None,
            active_drag: None,
            last_click: None,
            renaming: None,
            work_area: Rectangle::new(
                Point::from((0, 0)),
                Size::from((2560, 1440 - AERO_TASKBAR_H_PX)),
            ),
            generation: 1,
            language: lang,
        };
        s.rebuild_icons(lang, Size::from((2560, 1440)));
        s
    }

    pub fn icon_tile_rect(&self, ic: &DesktopIcon) -> Rectangle<i32, Logical> {
        ic.tile_rect_in(self.work_area)
    }

    pub fn max_rows_for_work_area(work_area: Rectangle<i32, Logical>) -> i32 {
        let usable_h = (work_area.size.h - DESKTOP_MARGIN_Y * 2).max(DESKTOP_CELL_H);
        (usable_h / DESKTOP_CELL_H).max(1)
    }

    pub fn max_cols_for_work_area(work_area: Rectangle<i32, Logical>) -> i32 {
        let usable_w = (work_area.size.w - DESKTOP_MARGIN_X * 2).max(DESKTOP_CELL_W);
        (usable_w / DESKTOP_CELL_W).max(1)
    }

    /// Synchronize desktop icon bounds to the active taskbar work area (`Top`/`Bottom`/`Left`/`Right`).
    /// Re-clamps any icon outside the new grid bounds and bumps `generation` when changed.
    pub fn sync_work_area(&mut self, work_area: Rectangle<i32, Logical>) {
        if work_area.size.w <= 0 || work_area.size.h <= 0 || self.work_area == work_area {
            return;
        }
        self.work_area = work_area;
        let max_rows = Self::max_rows_for_work_area(work_area);
        let max_cols = Self::max_cols_for_work_area(work_area);
        for ic in &mut self.icons {
            ic.col = ic.col.clamp(0, max_cols - 1);
            ic.row = ic.row.clamp(0, max_rows - 1);
        }
        self.generation = self.generation.wrapping_add(1);
    }

    pub fn set_icon_size(&mut self, size: DesktopIconSize) {
        if self.icon_size != size {
            self.icon_size = size;
            self.generation = self.generation.wrapping_add(1);
        }
    }

    pub fn sort_icons(&mut self, by_type: bool, out_size: Size<i32, Logical>) {
        // Keep Win7 4 core system icons pinned first, sort ~/Desktop entries cleanly after
        let split = self.icons.len().min(4);
        let tail = &mut self.icons[split..];
        if by_type {
            tail.sort_by(|a, b| {
                (a.kind as u8)
                    .cmp(&(b.kind as u8))
                    .then_with(|| a.label.to_lowercase().cmp(&b.label.to_lowercase()))
            });
        } else {
            tail.sort_by(|a, b| a.label.to_lowercase().cmp(&b.label.to_lowercase()));
        }
        let max_rows = Self::max_rows_for_work_area(self.work_area);
        let _ = out_size;
        for (idx, ic) in self.icons.iter_mut().enumerate() {
            ic.col = (idx as i32) / max_rows;
            ic.row = (idx as i32) % max_rows;
        }
        self.generation = self.generation.wrapping_add(1);
    }

    /// Begin F2 inline rename on the currently selected desktop file/folder (system icons exempt).
    pub fn begin_rename_selected(&mut self) -> bool {
        let Some(&idx) = self.selected.iter().next() else {
            return false;
        };
        let Some(ic) = self.icons.get(idx) else {
            return false;
        };
        if matches!(
            ic.kind,
            DesktopIconKind::Computer
                | DesktopIconKind::UserFolder
                | DesktopIconKind::Network
                | DesktopIconKind::RecycleBin
        ) {
            return false;
        }
        self.renaming = Some((idx, ic.label.clone()));
        self.generation = self.generation.wrapping_add(1);
        true
    }

    pub fn commit_rename(&mut self) {
        let desktop_dir = user_home_dir().join("Desktop");
        self.commit_rename_in_dir(&desktop_dir);
    }

    pub fn commit_rename_in_dir(&mut self, desktop_dir: &std::path::Path) {
        let Some((idx, new_name)) = self.renaming.take() else {
            return;
        };
        let trimmed = new_name.trim().to_string();
        if !trimmed.is_empty() && !trimmed.contains('/') && trimmed != "." && trimmed != ".." {
            if let Some(ic) = self.icons.get_mut(idx) {
                let (prefix, old_filename) = strip_desktop_icon_id_prefix(&ic.id);
                let old_path = desktop_dir.join(old_filename);
                let new_path = desktop_dir.join(&trimmed);
                if old_path.exists() && !new_path.exists() && std::fs::rename(&old_path, &new_path).is_ok() {
                    let old_str = old_path.to_string_lossy().into_owned();
                    let new_str = new_path.to_string_lossy().into_owned();
                    ic.id = format!("{prefix}{trimmed}");
                    ic.label = trimmed;
                    for arg in &mut ic.launch_cmd {
                        if *arg == old_str {
                            *arg = new_str.clone();
                        }
                    }
                }
            }
        }
        self.generation = self.generation.wrapping_add(1);
    }

    pub fn cancel_rename(&mut self) {
        if self.renaming.take().is_some() {
            self.generation = self.generation.wrapping_add(1);
        }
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

        let trash_has_items = std::fs::read_dir(&trash_dir)
            .map(|mut rd| rd.next().is_some())
            .unwrap_or(false);
        let trash_icon = if trash_has_items {
            "user-trash-full"
        } else {
            "user-trash"
        };

        let mut list: Vec<(String, String, DesktopIconKind, String, bool, Vec<String>)> = vec![
            (
                "sys:computer".into(),
                t(lang, "desktop.computer").into(),
                DesktopIconKind::Computer,
                "computer".into(),
                false,
                vec![explorer.clone(), "/".into()],
            ),
            (
                "sys:user".into(),
                t(lang, "desktop.user").into(),
                DesktopIconKind::UserFolder,
                "user-home".into(),
                false,
                vec![explorer.clone(), home_str],
            ),
            (
                "sys:network".into(),
                t(lang, "desktop.network").into(),
                DesktopIconKind::Network,
                "network-workgroup".into(),
                false,
                vec![resolve_bin_command("aero7-control-panel"), "--page".into(), "network".into()],
            ),
            (
                "sys:trash".into(),
                t(lang, "desktop.recycle_bin").into(),
                DesktopIconKind::RecycleBin,
                trash_icon.into(),
                false,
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
                let is_symlink = std::fs::symlink_metadata(&path)
                    .map(|m| m.file_type().is_symlink())
                    .unwrap_or(false);
                if path.is_dir() {
                    list.push((
                        format!("dir:{name}"),
                        name,
                        DesktopIconKind::Folder,
                        "folder".into(),
                        is_symlink,
                        vec![explorer.clone(), path.to_string_lossy().into_owned()],
                    ));
                } else if path.extension().and_then(|e| e.to_str()) == Some("desktop") {
                    let (d_name, d_icon, d_exec) = parse_desktop_entry(&path, &name);
                    list.push((
                        format!("app:{name}"),
                        d_name,
                        DesktopIconKind::DesktopApp,
                        if d_icon.is_empty() { name.clone() } else { d_icon },
                        true,
                        d_exec,
                    ));
                } else {
                    let mime_ic = mime_icon_for_filename(&name).to_string();
                    list.push((
                        format!("file:{name}"),
                        name,
                        DesktopIconKind::File,
                        mime_ic,
                        is_symlink,
                        vec!["xdg-open".into(), path.to_string_lossy().into_owned()],
                    ));
                }
            }
        }

        let max_rows = if self.work_area.size.h > 0 {
            Self::max_rows_for_work_area(self.work_area)
        } else {
            Self::max_rows_for_output(out_size)
        };
        self.icons = list
            .into_iter()
            .enumerate()
            .map(|(i, (id, label, kind, icon_name, is_shortcut, launch_cmd))| {
                let col = (i as i32) / max_rows;
                let row = (i as i32) % max_rows;
                DesktopIcon {
                    id,
                    label,
                    kind,
                    icon_name,
                    is_shortcut,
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
        self.icons
            .iter()
            .position(|ic| self.icon_tile_rect(ic).contains(p))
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

    /// Snap a dropped icon to the nearest valid grid cell strictly inside `self.work_area`.
    pub fn snap_icon_to_point(
        &mut self,
        idx: usize,
        pt: Point<f64, Logical>,
        out_size: Size<i32, Logical>,
    ) {
        let wa = if self.work_area.size.w > 0 && self.work_area.size.h > 0 {
            self.work_area
        } else {
            Rectangle::new(
                Point::from((0, 0)),
                Size::from((out_size.w, (out_size.h - AERO_TASKBAR_H_PX).max(160))),
            )
        };
        let max_rows = Self::max_rows_for_work_area(wa);
        let max_cols = Self::max_cols_for_work_area(wa);
        let target_col = (((pt.x.round() as i32) - wa.loc.x - DESKTOP_MARGIN_X) / DESKTOP_CELL_W)
            .clamp(0, max_cols - 1);
        let target_row = (((pt.y.round() as i32) - wa.loc.y - DESKTOP_MARGIN_Y) / DESKTOP_CELL_H)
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
            let wa = self.work_area;
            let mut next_sel = HashSet::new();
            for (i, ic) in self.icons.iter().enumerate() {
                if rects_intersect(sel_rect, ic.tile_rect_in(wa)) {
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

fn parse_desktop_entry(path: &PathBuf, fallback_name: &str) -> (String, String, Vec<String>) {
    let mut name = fallback_name.trim_end_matches(".desktop").to_string();
    let mut icon = String::new();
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
            } else if let Some(v) = trimmed.strip_prefix("Icon=") {
                if !v.trim().is_empty() {
                    icon = v.trim().to_string();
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
    (name, icon, exec)
}

// ============================================================================
// Cached Cairo/Pango Renderer for Desktop Icons (Real Aero7-Glass/BYOA Icons + ClearType 120 DPI)
// ============================================================================

pub struct DesktopIconsCache {
    last_key: Option<(Size<i32, Logical>, Rectangle<i32, Logical>, u64, u32)>,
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
        let key = (out_size, desktop.work_area, desktop.generation, cleartype_dpi());
        if self.last_key == Some(key) && self.buf.is_some() {
            return self.buf.as_ref();
        }
        let w = out_size.w.max(320);
        let h = out_size.h.max(240);
        let wa = desktop.work_area;
        let wa_right = (wa.loc.x + wa.size.w).min(w);
        let wa_bottom = (wa.loc.y + wa.size.h).min(h);
        let shortcut_badge = load_atlas_sprite("shortcut_arrow", 18, 18);

        self.buf = render_to_memory_buffer(w, h, |f, cr| unsafe {
            for (i, icon) in desktop.icons.iter().enumerate() {
                let r = desktop.icon_tile_rect(icon);
                if r.loc.x < wa.loc.x
                    || r.loc.y < wa.loc.y
                    || r.loc.x + r.size.w > wa_right
                    || r.loc.y + r.size.h > wa_bottom
                {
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

                // Dynamic icon size (Large 64 / Medium 48 / Small 32 — SM2-21)
                let isz_i = desktop.icon_size.icon_px();
                let isz = isz_i as f64;
                let ix = r.loc.x as f64 + (r.size.w as f64 - isz) * 0.5;
                let iy = r.loc.y as f64 + if isz_i >= 64 { 2.0 } else { 6.0 };
                if let Some(ic) = load_theme_icon(&icon.icon_name, isz_i) {
                    let dw = ic.w.min(isz_i) as f64;
                    let dh = ic.h.min(isz_i) as f64;
                    draw_argb32_surface(
                        f,
                        cr,
                        ic.w,
                        ic.h,
                        &ic.argb,
                        ix + (isz - dw) * 0.5,
                        iy + (isz - dh) * 0.5,
                        dw,
                        dh,
                        1.0,
                    );
                } else {
                    draw_aero_icon_glyph(f, cr, ix + 2.0, iy + 2.0, icon.kind);
                }

                // Classic Win7 bottom-left curved shortcut arrow overlay for .desktop & symlinks
                if icon.is_shortcut {
                    if let Some(ref badge) = shortcut_badge {
                        let bsz = if isz_i <= 32 { 13.0 } else { 18.0 };
                        draw_argb32_surface(
                            f,
                            cr,
                            badge.w,
                            badge.h,
                            &badge.argb,
                            ix + 1.0,
                            iy + isz - bsz,
                            bsz,
                            bsz,
                            1.0,
                        );
                    }
                }

                let label_y = r.loc.y as f64 + if isz_i >= 64 { 66.0 } else if isz_i <= 32 { 44.0 } else { 58.0 };
                if let Some((ren_idx, ref draft)) = desktop.renaming {
                    if ren_idx == i {
                        // SM2-20: Classic Win7 white F2 inline rename edit box
                        (f.rect)(cr, r.loc.x as f64 + 3.0, label_y - 2.0, r.size.w as f64 - 6.0, 22.0);
                        (f.set_rgba)(cr, 1.0, 1.0, 1.0, 0.98);
                        (f.fill_preserve)(cr);
                        (f.set_rgba)(cr, 0.16, 0.48, 0.86, 0.98);
                        (f.set_lw)(cr, 1.2);
                        (f.stroke)(cr);
                        let shown = format!("{draft}|");
                        crate::shell::cairo_util::draw_pango_aligned(
                            f,
                            cr,
                            &shown,
                            "Segoe UI, Microsoft YaHei, Noto Sans CJK SC, Sans 9",
                            r.loc.x as f64 + 5.0,
                            label_y,
                            r.size.w - 10,
                            1,
                            (0.06, 0.10, 0.16, 0.98),
                        );
                        continue;
                    }
                }
                // Centered crisp white Win7 desktop text with soft dark drop shadow (ClearType 120 DPI 9pt)
                draw_glass_text(
                    f,
                    cr,
                    &icon.label,
                    "Segoe UI, Microsoft YaHei, Noto Sans CJK SC, Sans 9",
                    r.loc.x as f64 + 4.0,
                    label_y,
                    r.size.w - 8,
                    1,
                );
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
        });

        self.last_key = Some(key);
        self.buf.as_ref()
    }
}

unsafe fn draw_aero_icon_glyph(
    f: &ShellCairoFns,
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

    #[test]
    fn test_desktop_rename_strips_id_prefix_and_renames_real_file() {
        assert_eq!(strip_desktop_icon_id_prefix("file:notes.txt"), ("file:", "notes.txt"));
        assert_eq!(strip_desktop_icon_id_prefix("dir:Projects"), ("dir:", "Projects"));
        assert_eq!(strip_desktop_icon_id_prefix("app:foo.desktop"), ("app:", "foo.desktop"));
        assert_eq!(strip_desktop_icon_id_prefix("plain.txt"), ("", "plain.txt"));

        let tmp = std::env::temp_dir().join(format!("aero7_desk_ren_{}", std::process::id()));
        let _ = std::fs::remove_dir_all(&tmp);
        std::fs::create_dir_all(&tmp).unwrap();
        let orig = tmp.join("old_doc.txt");
        std::fs::write(&orig, b"hello").unwrap();

        let mut d = DesktopState::scan(Lang::En);
        let idx = d.icons.len();
        d.icons.push(DesktopIcon {
            id: "file:old_doc.txt".into(),
            label: "old_doc.txt".into(),
            kind: DesktopIconKind::File,
            icon_name: "text-x-generic".into(),
            is_shortcut: false,
            col: 1,
            row: 0,
            launch_cmd: vec!["xdg-open".into(), orig.to_string_lossy().into_owned()],
        });
        d.selected.clear();
        d.selected.insert(idx);
        assert!(d.begin_rename_selected());
        d.renaming = Some((idx, "renamed_doc.txt".into()));
        d.commit_rename_in_dir(&tmp);

        let renamed = tmp.join("renamed_doc.txt");
        assert!(!orig.exists());
        assert!(renamed.exists());
        assert_eq!(d.icons[idx].id, "file:renamed_doc.txt");
        assert_eq!(d.icons[idx].label, "renamed_doc.txt");
        assert_eq!(d.icons[idx].launch_cmd[1], renamed.to_string_lossy());
        let _ = std::fs::remove_dir_all(&tmp);
    }

    #[test]
    fn test_desktop_work_area_clamps_icons_for_top_and_left_taskbars() {
        let mut d = DesktopState::scan(Lang::En);
        // Top docked 50px taskbar: work_area starts at y=50
        let top_wa = Rectangle::new(Point::from((0, 50)), Size::from((2560, 1390)));
        d.sync_work_area(top_wa);
        let r0 = d.icon_tile_rect(&d.icons[0]);
        assert_eq!(r0.loc.y, 50 + DESKTOP_MARGIN_Y);
        assert_eq!(r0.loc.x, DESKTOP_MARGIN_X);

        // Left docked 68px taskbar: work_area starts at x=68
        let left_wa = Rectangle::new(Point::from((68, 0)), Size::from((2492, 1440)));
        d.sync_work_area(left_wa);
        let r0_left = d.icon_tile_rect(&d.icons[0]);
        assert_eq!(r0_left.loc.x, 68 + DESKTOP_MARGIN_X);
        assert_eq!(r0_left.loc.y, DESKTOP_MARGIN_Y);
    }
}
