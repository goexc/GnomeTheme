//! Scheme I Win7 Desktop Icons Layer & Right-Click Context Menu (Track A3).
//!
//! Strictly adheres to ADR-0003 M17.4 calibration:
//!   - Medium desktop tile: `96×88` near-square highlight box inside `104×124` grid cell
//!   - Uniform 4-sided 1px sky-blue border + single 1px inner white highlight (no thickened top edge)
//!   - Column-major Win7 layout above the 50px Superbar, grid-snap dragging, rubber-band multi-select,
//!     double-click launch, and Win7 right-click Desktop context menu.

use std::{
    collections::{HashMap, HashSet},
    ffi::c_void,
    path::{Path, PathBuf},
    time::{Duration, Instant, SystemTime, UNIX_EPOCH},
};

#[cfg(unix)]
use std::os::unix::ffi::{OsStrExt, OsStringExt};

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
        dbus_bridge::{JsonVal, json_escape, parse_json},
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
    /// Free pixel top-left position used when both `align_to_grid` and `auto_arrange` are OFF.
    pub free_pos: Option<Point<i32, Logical>>,
    pub launch_cmd: Vec<String>,
}

/// Persisted per-icon coordinates (`~/.config/aero7-dwm/desktop_layout.json`).
#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub struct DesktopIconPos {
    pub col: i32,
    pub row: i32,
    pub free_pos: Option<Point<i32, Logical>>,
}

pub fn desktop_layout_storage_path() -> PathBuf {
    user_home_dir().join(".config/aero7-dwm/desktop_layout.json")
}

/// Load persisted `(auto_arrange, align_to_grid, saved_positions)` from `path`.
pub fn load_desktop_layout_from_path(
    path: &Path,
) -> (bool, bool, HashMap<String, DesktopIconPos>) {
    let Ok(raw) = std::fs::read_to_string(path) else {
        return (false, true, HashMap::new());
    };
    let Some(JsonVal::Obj(root)) = parse_json(&raw) else {
        return (false, true, HashMap::new());
    };
    let auto_arrange = root
        .get("auto_arrange")
        .and_then(JsonVal::as_bool)
        .unwrap_or(false);
    let align_to_grid = root
        .get("align_to_grid")
        .and_then(JsonVal::as_bool)
        .unwrap_or(true);
    let mut positions = HashMap::new();
    if let Some(JsonVal::Obj(map)) = root.get("positions") {
        for (id, val) in map {
            if let JsonVal::Obj(obj) = val {
                let col = obj
                    .get("col")
                    .and_then(JsonVal::as_i64)
                    .unwrap_or(0)
                    .clamp(0, 256) as i32;
                let row = obj
                    .get("row")
                    .and_then(JsonVal::as_i64)
                    .unwrap_or(0)
                    .clamp(0, 256) as i32;
                let free_pos = match (
                    obj.get("free_x").and_then(JsonVal::as_i64),
                    obj.get("free_y").and_then(JsonVal::as_i64),
                ) {
                    (Some(fx), Some(fy)) => Some(Point::from((
                        fx.clamp(-16384, 32768) as i32,
                        fy.clamp(-16384, 32768) as i32,
                    ))),
                    _ => None,
                };
                positions.insert(id.clone(), DesktopIconPos { col, row, free_pos });
            }
        }
    }
    (auto_arrange, align_to_grid, positions)
}

/// Atomically persist Desktop layout toggles & per-icon positions to `path`.
pub fn save_desktop_layout_to_path(
    path: &Path,
    auto_arrange: bool,
    align_to_grid: bool,
    positions: &HashMap<String, DesktopIconPos>,
) -> bool {
    if let Some(parent) = path.parent() {
        if std::fs::create_dir_all(parent).is_err() {
            return false;
        }
    }
    let mut keys: Vec<&String> = positions.keys().collect();
    keys.sort();
    let mut out = String::from("{\n");
    out.push_str(&format!(
        "  \"auto_arrange\": {},\n  \"align_to_grid\": {},\n  \"positions\": {{\n",
        if auto_arrange { "true" } else { "false" },
        if align_to_grid { "true" } else { "false" },
    ));
    for (i, id) in keys.iter().enumerate() {
        let Some(pos) = positions.get(*id) else {
            continue;
        };
        let comma = if i + 1 < keys.len() { "," } else { "" };
        let (fx_s, fy_s) = match pos.free_pos {
            Some(p) => (p.x.to_string(), p.y.to_string()),
            None => ("null".to_string(), "null".to_string()),
        };
        out.push_str(&format!(
            "    \"{}\": {{\"col\": {}, \"row\": {}, \"free_x\": {}, \"free_y\": {}}}{}\n",
            json_escape(id),
            pos.col,
            pos.row,
            fx_s,
            fy_s,
            comma
        ));
    }
    out.push_str("  }\n}\n");
    let tmp = path.with_extension(format!("json.tmp.{}", std::process::id()));
    if std::fs::write(&tmp, out.as_bytes()).is_err() {
        let _ = std::fs::remove_file(&tmp);
        return false;
    }
    if std::fs::rename(&tmp, path).is_err() {
        let _ = std::fs::remove_file(&tmp);
        return false;
    }
    true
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
    #[allow(dead_code)]
    pub fn tile_rect_in(&self, work_area: Rectangle<i32, Logical>) -> Rectangle<i32, Logical> {
        self.tile_rect_for(work_area, DesktopIconSize::Medium)
    }

    /// Tile rectangle scaled dynamically for `icon_size` (`Small` / `Medium` / `Large`).
    pub fn tile_rect_for(
        &self,
        work_area: Rectangle<i32, Logical>,
        icon_size: DesktopIconSize,
    ) -> Rectangle<i32, Logical> {
        let (cell_w, cell_h) = icon_size.cell_size();
        let (tile_w, tile_h) = icon_size.tile_size();
        let x = work_area.loc.x + DESKTOP_MARGIN_X + self.col * cell_w;
        let y = work_area.loc.y + DESKTOP_MARGIN_Y + self.row * cell_h;
        Rectangle::new(Point::from((x, y)), Size::from((tile_w, tile_h)))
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

    pub const fn cell_size(self) -> (i32, i32) {
        match self {
            Self::Large => (124, 134),
            Self::Medium => (DESKTOP_CELL_W, DESKTOP_CELL_H),
            Self::Small => (84, 92),
        }
    }

    pub const fn tile_size(self) -> (i32, i32) {
        match self {
            Self::Large => (116, 118),
            Self::Medium => (DESKTOP_TILE_W, DESKTOP_TILE_H),
            Self::Small => (78, 78),
        }
    }

    pub const fn step_larger(self) -> Self {
        match self {
            Self::Small => Self::Medium,
            Self::Medium => Self::Large,
            Self::Large => Self::Large,
        }
    }

    pub const fn step_smaller(self) -> Self {
        match self {
            Self::Large => Self::Medium,
            Self::Medium => Self::Small,
            Self::Small => Self::Small,
        }
    }
}

/// Modifier keys held during a desktop left-click (`Ctrl` toggle, `Shift` range).
#[derive(Debug, Clone, Copy, PartialEq, Eq, Default)]
pub struct DesktopClickMods {
    pub ctrl: bool,
    pub shift: bool,
}

/// Desktop file clipboard for `Ctrl+X` (Cut), `Ctrl+C` (Copy), and `Ctrl+V` (Paste).
#[derive(Debug, Clone)]
pub struct DesktopFileClipboard {
    pub cut: bool,
    pub paths: Vec<PathBuf>,
    pub icon_ids: HashSet<String>,
}

#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub enum ContextMenuAction {
    Refresh,
    NextWallpaper,
    ViewLarge,
    ViewMedium,
    ViewSmall,
    ToggleAutoArrange,
    ToggleAlignToGrid,
    SortByName,
    SortByType,
    Paste,
    NewFolder,
    NewTextDocument,
    DisplaySettings,
    Gadgets,
    Personalize,
    OpenTerminal,
    IconOpen,
    EmptyRecycleBin,
    IconCut,
    IconCopy,
    IconDelete,
    IconRename,
    IconProperties,
}

pub const DESKTOP_CTX_ITEMS: &[(ContextMenuAction, &str)] = &[
    (ContextMenuAction::Refresh, "ctx.refresh"),
    (ContextMenuAction::NextWallpaper, "ctx.next_wallpaper"),
    (ContextMenuAction::ViewLarge, "ctx.view_large"),
    (ContextMenuAction::ViewMedium, "ctx.view_medium"),
    (ContextMenuAction::ViewSmall, "ctx.view_small"),
    (ContextMenuAction::ToggleAutoArrange, "ctx.auto_arrange"),
    (ContextMenuAction::ToggleAlignToGrid, "ctx.align_to_grid"),
    (ContextMenuAction::SortByName, "ctx.sort_name"),
    (ContextMenuAction::SortByType, "ctx.sort_type"),
    (ContextMenuAction::Paste, "ctx.paste"),
    (ContextMenuAction::NewFolder, "ctx.new_folder"),
    (ContextMenuAction::NewTextDocument, "ctx.new_text_doc"),
    (ContextMenuAction::DisplaySettings, "ctx.display_settings"),
    (ContextMenuAction::Gadgets, "ctx.gadgets"),
    (ContextMenuAction::Personalize, "ctx.personalize"),
    (ContextMenuAction::OpenTerminal, "ctx.open_terminal"),
];

pub const DESKTOP_ICON_CTX_ITEMS: &[(ContextMenuAction, &str)] = &[
    (ContextMenuAction::IconOpen, "ctx.icon.open"),
    (ContextMenuAction::IconCut, "ctx.icon.cut"),
    (ContextMenuAction::IconCopy, "ctx.icon.copy"),
    (ContextMenuAction::IconDelete, "ctx.icon.delete"),
    (ContextMenuAction::IconRename, "ctx.icon.rename"),
    (ContextMenuAction::IconProperties, "ctx.icon.properties"),
];

pub const DESKTOP_RECYCLE_BIN_CTX_ITEMS: &[(ContextMenuAction, &str)] = &[
    (ContextMenuAction::IconOpen, "ctx.icon.open"),
    (ContextMenuAction::EmptyRecycleBin, "ctx.empty_recycle_bin"),
    (ContextMenuAction::IconProperties, "ctx.icon.properties"),
];

#[derive(Debug, Clone)]
pub struct DesktopContextMenu {
    pub origin: Point<i32, Logical>,
    pub hovered_idx: Option<usize>,
    /// When `Some(icon_idx)`, renders the per-icon Win7 context menu instead of desktop background menu.
    pub target_icon: Option<usize>,
    pub is_recycle_bin: bool,
    pub trash_has_items: bool,
    pub has_clipboard: bool,
    pub auto_arrange: bool,
    pub align_to_grid: bool,
    pub icon_size: DesktopIconSize,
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

    #[cfg_attr(not(test), allow(dead_code))]
    pub fn open_in_work_area(pt: Point<f64, Logical>, work_area: Rectangle<i32, Logical>) -> Self {
        Self::open_impl(
            pt,
            work_area,
            None,
            false,
            false,
            false,
            false,
            true,
            DesktopIconSize::Medium,
        )
    }

    #[cfg_attr(not(test), allow(dead_code))]
    pub fn open_for_icon_in_work_area(
        pt: Point<f64, Logical>,
        work_area: Rectangle<i32, Logical>,
        icon_idx: usize,
    ) -> Self {
        Self::open_impl(
            pt,
            work_area,
            Some(icon_idx),
            false,
            false,
            false,
            false,
            true,
            DesktopIconSize::Medium,
        )
    }

    /// Open a state-aware Desktop or Icon/Recycle-Bin context menu reflecting live toggles & enabled states.
    pub fn open_for_desktop_state(
        pt: Point<f64, Logical>,
        work_area: Rectangle<i32, Logical>,
        desktop: &DesktopState,
        target_icon: Option<usize>,
    ) -> Self {
        let is_recycle_bin = target_icon
            .and_then(|idx| desktop.icons.get(idx))
            .map(|ic| ic.kind == DesktopIconKind::RecycleBin)
            .unwrap_or(false);
        Self::open_impl(
            pt,
            work_area,
            target_icon,
            is_recycle_bin,
            desktop.trash_has_items,
            desktop.clipboard.is_some(),
            desktop.auto_arrange,
            desktop.align_to_grid,
            desktop.icon_size,
        )
    }

    #[allow(clippy::too_many_arguments)]
    fn open_impl(
        pt: Point<f64, Logical>,
        work_area: Rectangle<i32, Logical>,
        target_icon: Option<usize>,
        is_recycle_bin: bool,
        trash_has_items: bool,
        has_clipboard: bool,
        auto_arrange: bool,
        align_to_grid: bool,
        icon_size: DesktopIconSize,
    ) -> Self {
        let item_count = if target_icon.is_some() {
            if is_recycle_bin {
                DESKTOP_RECYCLE_BIN_CTX_ITEMS.len()
            } else {
                DESKTOP_ICON_CTX_ITEMS.len()
            }
        } else {
            DESKTOP_CTX_ITEMS.len()
        };
        let h = CTX_PAD_Y * 2 + (item_count as i32) * CTX_ROW_H;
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
            target_icon,
            is_recycle_bin,
            trash_has_items,
            has_clipboard,
            auto_arrange,
            align_to_grid,
            icon_size,
        }
    }

    pub fn items(&self) -> &'static [(ContextMenuAction, &'static str)] {
        if self.target_icon.is_some() {
            if self.is_recycle_bin {
                DESKTOP_RECYCLE_BIN_CTX_ITEMS
            } else {
                DESKTOP_ICON_CTX_ITEMS
            }
        } else {
            DESKTOP_CTX_ITEMS
        }
    }

    pub fn is_item_enabled(&self, act: ContextMenuAction) -> bool {
        match act {
            ContextMenuAction::Paste => self.has_clipboard,
            ContextMenuAction::EmptyRecycleBin => self.trash_has_items,
            _ => true,
        }
    }

    pub fn is_item_checked(&self, act: ContextMenuAction) -> bool {
        match act {
            ContextMenuAction::ToggleAutoArrange => self.auto_arrange,
            ContextMenuAction::ToggleAlignToGrid => self.align_to_grid,
            ContextMenuAction::ViewLarge => self.icon_size == DesktopIconSize::Large,
            ContextMenuAction::ViewMedium => self.icon_size == DesktopIconSize::Medium,
            ContextMenuAction::ViewSmall => self.icon_size == DesktopIconSize::Small,
            _ => false,
        }
    }

    #[allow(dead_code)]
    pub fn height() -> i32 {
        CTX_PAD_Y * 2 + (DESKTOP_CTX_ITEMS.len() as i32) * CTX_ROW_H
    }

    pub fn menu_height(&self) -> i32 {
        CTX_PAD_Y * 2 + (self.items().len() as i32) * CTX_ROW_H
    }

    pub fn rect(&self) -> Rectangle<i32, Logical> {
        Rectangle::new(self.origin, Size::from((CTX_MENU_W, self.menu_height())))
    }

    pub fn hit_test(&self, pt: Point<f64, Logical>) -> Option<ContextMenuAction> {
        let idx = self.hit_index(pt)?;
        let (act, _) = *self.items().get(idx)?;
        self.is_item_enabled(act).then_some(act)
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
        (idx < self.items().len()).then_some(idx)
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
    /// True when clicking an already-selected icon inside a multi-selection (drag moves all; click narrows).
    pub collapse_to_single_if_no_drag: bool,
}

/// Classified drop target on the Aero7 desktop icon layer for Wayland `wl_data_device` drops.
#[derive(Debug, Clone, PartialEq, Eq)]
pub enum DesktopDropTarget {
    /// Dropped onto the Recycle Bin system icon -> move into FreeDesktop Trash with `.trashinfo`.
    RecycleBin,
    /// Dropped onto a Desktop folder (or UserFolder home directory) -> move/copy into that directory.
    Folder {
        #[allow(dead_code)]
        icon_idx: usize,
        dir_path: PathBuf,
    },
    /// Dropped onto an empty desktop cell -> move/copy into `~/Desktop` and place at dropped cell.
    EmptyCell {
        col: i32,
        row: i32,
        free_pos: Option<Point<i32, Logical>>,
    },
}

/// Result summary of executing an inbound or local desktop file drop.
#[derive(Debug, Clone, PartialEq, Eq)]
pub struct DesktopDropReport {
    pub target: DesktopDropTarget,
    pub processed_paths: Vec<PathBuf>,
    #[allow(dead_code)]
    pub trashed_info_files: Vec<PathBuf>,
    #[allow(dead_code)]
    pub trash_refreshed: bool,
}

/// Interactive Scheme I Win7 Desktop Icons state.
pub struct DesktopState {
    pub icons: Vec<DesktopIcon>,
    pub icon_size: DesktopIconSize,
    pub hovered_idx: Option<usize>,
    pub selected: HashSet<usize>,
    pub anchor_idx: Option<usize>,
    pub rubber_band: Option<DesktopRubberBand>,
    pub active_drag: Option<DesktopIconDrag>,
    pub last_click: Option<(usize, Instant, Point<f64, Logical>)>,
    /// SM2-20: Active F2 inline rename state `(icon_idx, draft_text)`.
    pub renaming: Option<(usize, String)>,
    /// 800ms incremental type-ahead prefix buffer.
    pub type_ahead_buf: String,
    pub type_ahead_at: Option<Instant>,
    /// In-compositor file clipboard (`Ctrl+X` / `Ctrl+C` / `Ctrl+V`).
    pub clipboard: Option<DesktopFileClipboard>,
    /// Active desktop work area clamped away from whichever taskbar edge (`Top`/`Bottom`/`Left`/`Right`) is docked.
    pub work_area: Rectangle<i32, Logical>,
    /// Win7 View -> Auto arrange icons toggle (default `false`).
    pub auto_arrange: bool,
    /// Win7 View -> Align icons to grid toggle (default `true`).
    pub align_to_grid: bool,
    /// Persisted per-icon grid/free positions preserved across `rebuild_icons` and reboots.
    pub saved_positions: HashMap<String, DesktopIconPos>,
    /// Live Trash occupancy & directory mtime for zero-subprocess Recycle Bin icon sync.
    pub trash_has_items: bool,
    pub trash_last_mtime: Option<SystemTime>,
    pub last_trash_check: Instant,
    pub generation: u64,
    pub language: Lang,
}

impl DesktopState {
    /// Scan 4 classic Win7 system icons + real `~/Desktop` entries into column-major grid.
    pub fn scan(lang: Lang) -> Self {
        #[cfg(not(test))]
        let (auto_arrange, align_to_grid, saved_positions) =
            load_desktop_layout_from_path(&desktop_layout_storage_path());
        #[cfg(test)]
        let (auto_arrange, align_to_grid, saved_positions) =
            (false, true, HashMap::new());
        let mut s = Self {
            icons: Vec::new(),
            icon_size: DesktopIconSize::Medium,
            hovered_idx: None,
            selected: HashSet::new(),
            anchor_idx: None,
            rubber_band: None,
            active_drag: None,
            last_click: None,
            renaming: None,
            type_ahead_buf: String::new(),
            type_ahead_at: None,
            clipboard: None,
            work_area: Rectangle::new(
                Point::from((0, 0)),
                Size::from((2560, 1440 - AERO_TASKBAR_H_PX)),
            ),
            auto_arrange,
            align_to_grid,
            saved_positions,
            trash_has_items: false,
            trash_last_mtime: None,
            last_trash_check: Instant::now(),
            generation: 1,
            language: lang,
        };
        s.rebuild_icons(lang, Size::from((2560, 1440)));
        s
    }

    pub fn persist_layout(&self) {
        #[cfg(not(test))]
        {
            let _ = save_desktop_layout_to_path(
                &desktop_layout_storage_path(),
                self.auto_arrange,
                self.align_to_grid,
                &self.saved_positions,
            );
        }
    }

    fn snapshot_icon_positions(&mut self) {
        for ic in &self.icons {
            self.saved_positions.insert(
                ic.id.clone(),
                DesktopIconPos {
                    col: ic.col,
                    row: ic.row,
                    free_pos: ic.free_pos,
                },
            );
        }
    }

    pub fn icon_tile_rect(&self, ic: &DesktopIcon) -> Rectangle<i32, Logical> {
        if !self.align_to_grid && !self.auto_arrange {
            if let Some(fp) = ic.free_pos {
                let (tile_w, tile_h) = self.icon_size.tile_size();
                let min_x = self.work_area.loc.x;
                let min_y = self.work_area.loc.y;
                let max_x = (self.work_area.loc.x + self.work_area.size.w - tile_w).max(min_x);
                let max_y = (self.work_area.loc.y + self.work_area.size.h - tile_h).max(min_y);
                return Rectangle::new(
                    Point::from((fp.x.clamp(min_x, max_x), fp.y.clamp(min_y, max_y))),
                    Size::from((tile_w, tile_h)),
                );
            }
        }
        ic.tile_rect_for(self.work_area, self.icon_size)
    }

    pub fn toggle_auto_arrange(&mut self) {
        self.auto_arrange = !self.auto_arrange;
        if self.auto_arrange {
            let max_rows = Self::max_rows_for_work_area_sized(self.work_area, self.icon_size);
            for (idx, ic) in self.icons.iter_mut().enumerate() {
                ic.col = (idx as i32) / max_rows;
                ic.row = (idx as i32) % max_rows;
                ic.free_pos = None;
            }
            self.snapshot_icon_positions();
        }
        self.generation = self.generation.wrapping_add(1);
        self.persist_layout();
    }

    pub fn toggle_align_to_grid(&mut self) {
        self.align_to_grid = !self.align_to_grid;
        if self.align_to_grid {
            let max_rows = Self::max_rows_for_work_area_sized(self.work_area, self.icon_size);
            let max_cols = Self::max_cols_for_work_area_sized(self.work_area, self.icon_size);
            let (cell_w, cell_h) = self.icon_size.cell_size();
            let mut occupied: HashSet<(i32, i32)> = HashSet::new();
            for ic in &mut self.icons {
                let (mut c, mut r) = if let Some(fp) = ic.free_pos.take() {
                    (
                        ((fp.x - self.work_area.loc.x - DESKTOP_MARGIN_X + cell_w / 2) / cell_w)
                            .clamp(0, max_cols - 1),
                        ((fp.y - self.work_area.loc.y - DESKTOP_MARGIN_Y + cell_h / 2) / cell_h)
                            .clamp(0, max_rows - 1),
                    )
                } else {
                    (ic.col.clamp(0, max_cols - 1), ic.row.clamp(0, max_rows - 1))
                };
                if occupied.contains(&(c, r)) {
                    'search: for cc in 0..max_cols {
                        for rr in 0..max_rows {
                            if !occupied.contains(&(cc, rr)) {
                                c = cc;
                                r = rr;
                                break 'search;
                            }
                        }
                    }
                }
                ic.col = c;
                ic.row = r;
                occupied.insert((c, r));
            }
            self.snapshot_icon_positions();
        }
        self.generation = self.generation.wrapping_add(1);
        self.persist_layout();
    }

    pub fn max_rows_for_work_area_sized(
        work_area: Rectangle<i32, Logical>,
        size: DesktopIconSize,
    ) -> i32 {
        let (_, cell_h) = size.cell_size();
        let usable_h = (work_area.size.h - DESKTOP_MARGIN_Y * 2).max(cell_h);
        (usable_h / cell_h).max(1)
    }

    pub fn max_cols_for_work_area_sized(
        work_area: Rectangle<i32, Logical>,
        size: DesktopIconSize,
    ) -> i32 {
        let (cell_w, _) = size.cell_size();
        let usable_w = (work_area.size.w - DESKTOP_MARGIN_X * 2).max(cell_w);
        (usable_w / cell_w).max(1)
    }

    #[allow(dead_code)]
    pub fn max_rows_for_work_area(work_area: Rectangle<i32, Logical>) -> i32 {
        Self::max_rows_for_work_area_sized(work_area, DesktopIconSize::Medium)
    }

    #[allow(dead_code)]
    pub fn max_cols_for_work_area(work_area: Rectangle<i32, Logical>) -> i32 {
        Self::max_cols_for_work_area_sized(work_area, DesktopIconSize::Medium)
    }

    fn clamp_icons_to_grid(&mut self) {
        let max_rows = Self::max_rows_for_work_area_sized(self.work_area, self.icon_size);
        let max_cols = Self::max_cols_for_work_area_sized(self.work_area, self.icon_size);
        for ic in &mut self.icons {
            ic.col = ic.col.clamp(0, max_cols - 1);
            ic.row = ic.row.clamp(0, max_rows - 1);
        }
    }

    /// Synchronize desktop icon bounds to the active taskbar work area (`Top`/`Bottom`/`Left`/`Right`).
    /// Re-clamps any icon outside the new grid bounds and bumps `generation` when changed.
    pub fn sync_work_area(&mut self, work_area: Rectangle<i32, Logical>) {
        if work_area.size.w <= 0 || work_area.size.h <= 0 || self.work_area == work_area {
            return;
        }
        self.work_area = work_area;
        self.clamp_icons_to_grid();
        self.generation = self.generation.wrapping_add(1);
    }

    pub fn set_icon_size(&mut self, size: DesktopIconSize) {
        if self.icon_size != size {
            self.icon_size = size;
            self.clamp_icons_to_grid();
            self.generation = self.generation.wrapping_add(1);
        }
    }

    /// Step desktop icon size larger (`Ctrl+Wheel Up`) or smaller (`Ctrl+Wheel Down`).
    pub fn step_icon_size(&mut self, larger: bool) -> bool {
        let next = if larger {
            self.icon_size.step_larger()
        } else {
            self.icon_size.step_smaller()
        };
        if next != self.icon_size {
            self.set_icon_size(next);
            true
        } else {
            false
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
        let max_rows = Self::max_rows_for_work_area_sized(self.work_area, self.icon_size);
        let _ = out_size;
        for (idx, ic) in self.icons.iter_mut().enumerate() {
            ic.col = (idx as i32) / max_rows;
            ic.row = (idx as i32) % max_rows;
            ic.free_pos = None;
        }
        self.snapshot_icon_positions();
        self.generation = self.generation.wrapping_add(1);
        self.persist_layout();
    }

    /// Select all icons on the desktop (`Ctrl+A`).
    pub fn select_all(&mut self) {
        self.selected = (0..self.icons.len()).collect();
        if self.anchor_idx.is_none() && !self.icons.is_empty() {
            self.anchor_idx = Some(0);
        }
        self.generation = self.generation.wrapping_add(1);
    }

    /// Primary focused/selected icon index.
    pub fn primary_selected_index(&self) -> Option<usize> {
        self.anchor_idx
            .filter(|i| self.selected.contains(i) && *i < self.icons.len())
            .or_else(|| self.selected.iter().copied().min().filter(|i| *i < self.icons.len()))
    }

    /// Launch commands for all currently selected desktop icons (`Enter` / `Open`).
    pub fn launch_selected_commands(&self) -> Vec<Vec<String>> {
        let mut idxs: Vec<usize> = self
            .selected
            .iter()
            .copied()
            .filter(|&i| i < self.icons.len())
            .collect();
        idxs.sort_unstable();
        idxs.into_iter()
            .map(|i| self.icons[i].launch_cmd.clone())
            .filter(|cmd| !cmd.is_empty())
            .collect()
    }

    /// Resolve a desktop icon's underlying filesystem path for Properties / Copy / Cut / Delete.
    pub fn icon_filesystem_path_in(
        &self,
        idx: usize,
        desktop_dir: &std::path::Path,
    ) -> Option<PathBuf> {
        let ic = self.icons.get(idx)?;
        match ic.kind {
            DesktopIconKind::Computer => Some(PathBuf::from("/")),
            DesktopIconKind::UserFolder => Some(user_home_dir()),
            DesktopIconKind::RecycleBin => Some(user_home_dir().join(".local/share/Trash/files")),
            DesktopIconKind::Network => None,
            DesktopIconKind::Folder | DesktopIconKind::File | DesktopIconKind::DesktopApp => {
                let (_, fname) = strip_desktop_icon_id_prefix(&ic.id);
                if fname.is_empty() {
                    None
                } else {
                    Some(desktop_dir.join(fname))
                }
            }
        }
    }

    /// Build `aero7-explorer --properties <path>` command for the selected icon (`Alt+Enter` / Properties).
    pub fn properties_cmd_for_selected_in(
        &self,
        desktop_dir: &std::path::Path,
    ) -> Option<Vec<String>> {
        let idx = self.primary_selected_index()?;
        let path = self.icon_filesystem_path_in(idx, desktop_dir)?;
        Some(vec![
            resolve_bin_command("aero7-explorer"),
            "--properties".into(),
            path.to_string_lossy().into_owned(),
        ])
    }

    pub fn properties_cmd_for_selected(&self) -> Option<Vec<String>> {
        self.properties_cmd_for_selected_in(&user_home_dir().join("Desktop"))
    }

    /// Incremental 800ms type-ahead prefix jump across desktop icons.
    pub fn handle_type_ahead_char(&mut self, ch: char, now: Instant) -> bool {
        if self.icons.is_empty() || ch.is_control() {
            return false;
        }
        let expired = self
            .type_ahead_at
            .map(|t| now.saturating_duration_since(t) > Duration::from_millis(800))
            .unwrap_or(true);
        if expired {
            self.type_ahead_buf.clear();
        }
        let lower: String = ch.to_lowercase().collect();
        let repeated_single = self.type_ahead_buf == lower && self.type_ahead_buf.chars().count() == 1;
        if !repeated_single {
            self.type_ahead_buf.push_str(&lower);
        }
        self.type_ahead_at = Some(now);

        let n = self.icons.len();
        let start = if repeated_single {
            self.primary_selected_index().map(|i| (i + 1) % n).unwrap_or(0)
        } else {
            0
        };
        for step in 0..n {
            let idx = (start + step) % n;
            if self.icons[idx].label.to_lowercase().starts_with(&self.type_ahead_buf) {
                self.selected.clear();
                self.selected.insert(idx);
                self.anchor_idx = Some(idx);
                self.generation = self.generation.wrapping_add(1);
                return true;
            }
        }
        false
    }

    /// Spatial arrow-key navigation across the desktop icon grid (`(dcol, drow)`).
    pub fn navigate_arrow(&mut self, dcol: i32, drow: i32) -> bool {
        if self.icons.is_empty() || (dcol == 0 && drow == 0) {
            return false;
        }
        let Some(cur) = self.primary_selected_index() else {
            self.selected.clear();
            self.selected.insert(0);
            self.anchor_idx = Some(0);
            self.generation = self.generation.wrapping_add(1);
            return true;
        };
        let (cc, cr) = (self.icons[cur].col, self.icons[cur].row);
        let mut best: Option<(i32, usize)> = None;
        for (idx, ic) in self.icons.iter().enumerate() {
            if idx == cur {
                continue;
            }
            let dc = ic.col - cc;
            let dr = ic.row - cr;
            let primary = dc * dcol + dr * drow;
            if primary <= 0 {
                continue;
            }
            let perp = if dcol != 0 { dr.abs() } else { dc.abs() };
            let score = primary * 4 + perp * 6;
            if best.map(|(bs, _)| score < bs).unwrap_or(true) {
                best = Some((score, idx));
            }
        }
        if let Some((_, next_idx)) = best {
            self.selected.clear();
            self.selected.insert(next_idx);
            self.anchor_idx = Some(next_idx);
            self.generation = self.generation.wrapping_add(1);
            true
        } else {
            false
        }
    }

    /// Copy (`cut=false`) or Cut (`cut=true`) selected desktop files/folders into `DesktopFileClipboard`.
    pub fn copy_or_cut_selected_in_dir(
        &mut self,
        cut: bool,
        desktop_dir: &std::path::Path,
    ) -> bool {
        let mut paths = Vec::new();
        let mut icon_ids = HashSet::new();
        let mut idxs: Vec<usize> = self.selected.iter().copied().collect();
        idxs.sort_unstable();
        for idx in idxs {
            let Some(ic) = self.icons.get(idx) else { continue };
            if matches!(
                ic.kind,
                DesktopIconKind::Computer
                    | DesktopIconKind::UserFolder
                    | DesktopIconKind::Network
                    | DesktopIconKind::RecycleBin
            ) {
                continue;
            }
            if let Some(p) = self.icon_filesystem_path_in(idx, desktop_dir) {
                if p.exists() {
                    paths.push(p);
                    icon_ids.insert(ic.id.clone());
                }
            }
        }
        if paths.is_empty() {
            return false;
        }
        self.clipboard = Some(DesktopFileClipboard {
            cut,
            paths,
            icon_ids,
        });
        self.generation = self.generation.wrapping_add(1);
        true
    }

    pub fn copy_or_cut_selected(&mut self, cut: bool) -> bool {
        self.copy_or_cut_selected_in_dir(cut, &user_home_dir().join("Desktop"))
    }

    /// Paste copied/cut files into `desktop_dir` (`Ctrl+V`). Returns count of files pasted.
    pub fn paste_clipboard_in_dir(&mut self, desktop_dir: &std::path::Path) -> usize {
        let Some(clip) = self.clipboard.clone() else {
            return 0;
        };
        let _ = std::fs::create_dir_all(desktop_dir);
        let mut count = 0usize;
        for src in &clip.paths {
            if !src.exists() {
                continue;
            }
            let Some(name_os) = src.file_name() else { continue };
            let name = name_os.to_string_lossy().into_owned();
            let mut dst = desktop_dir.join(&name);
            if clip.cut && dst == *src {
                continue;
            }
            if dst.exists() {
                dst = unique_paste_path(desktop_dir, &name);
            }
            let ok = if clip.cut {
                std::fs::rename(src, &dst).is_ok()
                    || (copy_path_recursive(src, &dst).is_ok() && remove_path_any(src).is_ok())
            } else {
                copy_path_recursive(src, &dst).is_ok()
            };
            if ok {
                count += 1;
            }
        }
        if clip.cut && count > 0 {
            self.clipboard = None;
        }
        if count > 0 {
            self.generation = self.generation.wrapping_add(1);
        }
        count
    }

    pub fn paste_clipboard(&mut self, out_size: Size<i32, Logical>) -> usize {
        let dir = user_home_dir().join("Desktop");
        let n = self.paste_clipboard_in_dir(&dir);
        if n > 0 {
            let lang = self.language;
            self.rebuild_icons(lang, out_size);
        }
        n
    }

    /// Delete selected user files/folders (`permanent = Shift+Delete`, else move to Trash).
    pub fn delete_selected_in_dir(
        &mut self,
        permanent: bool,
        desktop_dir: &std::path::Path,
        trash_dir: &std::path::Path,
    ) -> usize {
        let mut idxs: Vec<usize> = self.selected.iter().copied().collect();
        idxs.sort_unstable();
        idxs.reverse();
        let mut deleted = 0usize;
        for idx in idxs {
            let Some(ic) = self.icons.get(idx) else { continue };
            if matches!(
                ic.kind,
                DesktopIconKind::Computer
                    | DesktopIconKind::UserFolder
                    | DesktopIconKind::Network
                    | DesktopIconKind::RecycleBin
            ) {
                continue;
            }
            let Some(src) = self.icon_filesystem_path_in(idx, desktop_dir) else {
                continue;
            };
            let ok = if !src.exists() {
                true
            } else if permanent {
                remove_path_any(&src).is_ok()
            } else {
                let _ = std::fs::create_dir_all(trash_dir);
                let name = src
                    .file_name()
                    .map(|s| s.to_string_lossy().into_owned())
                    .unwrap_or_else(|| "deleted".into());
                let mut dst = trash_dir.join(&name);
                if dst.exists() {
                    dst = unique_paste_path(trash_dir, &name);
                }
                std::fs::rename(&src, &dst).is_ok()
                    || (copy_path_recursive(&src, &dst).is_ok() && remove_path_any(&src).is_ok())
            };
            if ok {
                let removed = self.icons.remove(idx);
                if let Some(ref mut clip) = self.clipboard {
                    clip.icon_ids.remove(&removed.id);
                }
                deleted += 1;
            }
        }
        if deleted > 0 {
            self.selected.clear();
            self.anchor_idx = None;
            self.hovered_idx = None;
            if !permanent {
                let _ = self.sync_trash_state_from_dir(trash_dir);
            }
            self.generation = self.generation.wrapping_add(1);
        }
        deleted
    }

    pub fn delete_selected(&mut self, permanent: bool) -> usize {
        let home = user_home_dir();
        self.delete_selected_in_dir(
            permanent,
            &home.join("Desktop"),
            &home.join(".local/share/Trash/files"),
        )
    }

    fn first_free_grid_cell(&self) -> (i32, i32) {
        let max_rows = Self::max_rows_for_work_area_sized(self.work_area, self.icon_size);
        let max_cols = Self::max_cols_for_work_area_sized(self.work_area, self.icon_size);
        let occupied: HashSet<(i32, i32)> = self.icons.iter().map(|ic| (ic.col, ic.row)).collect();
        for c in 0..max_cols {
            for r in 0..max_rows {
                if !occupied.contains(&(c, r)) {
                    return (c, r);
                }
            }
        }
        (0, 0)
    }

    /// Create a unique new folder on the Desktop, insert its icon, select it, and immediately start F2 rename.
    pub fn create_new_folder_in_dir(&mut self, desktop_dir: &Path, lang: Lang) -> bool {
        let _ = std::fs::create_dir_all(desktop_dir);
        let base = t(lang, "desktop.new_folder_default");
        let mut candidate = base.to_string();
        let mut n = 2u32;
        while desktop_dir.join(&candidate).exists() {
            candidate = format!("{base} ({n})");
            n += 1;
            if n > 999 {
                return false;
            }
        }
        let path = desktop_dir.join(&candidate);
        if std::fs::create_dir(&path).is_err() {
            return false;
        }
        let (col, row) = self.first_free_grid_cell();
        let id = format!("dir:{candidate}");
        self.icons.push(DesktopIcon {
            id: id.clone(),
            label: candidate,
            kind: DesktopIconKind::Folder,
            icon_name: "folder".into(),
            is_shortcut: false,
            col,
            row,
            free_pos: None,
            launch_cmd: vec![
                resolve_bin_command("aero7-explorer"),
                path.to_string_lossy().into_owned(),
            ],
        });
        let idx = self.icons.len() - 1;
        self.saved_positions.insert(
            id,
            DesktopIconPos {
                col,
                row,
                free_pos: None,
            },
        );
        self.selected.clear();
        self.selected.insert(idx);
        self.anchor_idx = Some(idx);
        self.begin_rename_selected();
        self.persist_layout();
        true
    }

    pub fn create_new_folder(&mut self, lang: Lang) -> bool {
        let dir = user_home_dir().join("Desktop");
        self.create_new_folder_in_dir(&dir, lang)
    }

    /// Create a unique new empty `.txt` document on the Desktop, select it, and immediately start F2 rename.
    pub fn create_new_text_file_in_dir(&mut self, desktop_dir: &Path, lang: Lang) -> bool {
        let _ = std::fs::create_dir_all(desktop_dir);
        let base = t(lang, "desktop.new_text_doc_default");
        let p = Path::new(base);
        let stem = p.file_stem().and_then(|s| s.to_str()).unwrap_or("New Text Document");
        let ext = p.extension().and_then(|s| s.to_str()).unwrap_or("txt");
        let mut candidate = base.to_string();
        let mut n = 2u32;
        while desktop_dir.join(&candidate).exists() {
            candidate = format!("{stem} ({n}).{ext}");
            n += 1;
            if n > 999 {
                return false;
            }
        }
        let path = desktop_dir.join(&candidate);
        if std::fs::write(&path, b"").is_err() {
            return false;
        }
        let (col, row) = self.first_free_grid_cell();
        let id = format!("file:{candidate}");
        let icon_name = mime_icon_for_filename(&candidate).to_string();
        self.icons.push(DesktopIcon {
            id: id.clone(),
            label: candidate,
            kind: DesktopIconKind::File,
            icon_name,
            is_shortcut: false,
            col,
            row,
            free_pos: None,
            launch_cmd: vec!["xdg-open".into(), path.to_string_lossy().into_owned()],
        });
        let idx = self.icons.len() - 1;
        self.saved_positions.insert(
            id,
            DesktopIconPos {
                col,
                row,
                free_pos: None,
            },
        );
        self.selected.clear();
        self.selected.insert(idx);
        self.anchor_idx = Some(idx);
        self.begin_rename_selected();
        self.persist_layout();
        true
    }

    pub fn create_new_text_file(&mut self, lang: Lang) -> bool {
        let dir = user_home_dir().join("Desktop");
        self.create_new_text_file_in_dir(&dir, lang)
    }

    /// Empty Trash files/info directories and immediately sync Recycle Bin icon to empty.
    pub fn empty_recycle_bin_in_dir(
        &mut self,
        trash_files_dir: &Path,
        trash_info_dir: Option<&Path>,
    ) -> usize {
        let mut removed = 0usize;
        if let Ok(rd) = std::fs::read_dir(trash_files_dir) {
            for entry in rd.flatten() {
                if remove_path_any(&entry.path()).is_ok() {
                    removed += 1;
                }
            }
        }
        if let Some(info_dir) = trash_info_dir {
            if let Ok(rd) = std::fs::read_dir(info_dir) {
                for entry in rd.flatten() {
                    let _ = remove_path_any(&entry.path());
                }
            }
        }
        let _ = self.sync_trash_state_from_dir(trash_files_dir);
        removed
    }

    pub fn empty_recycle_bin(&mut self) -> usize {
        let home = user_home_dir();
        self.empty_recycle_bin_in_dir(
            &home.join(".local/share/Trash/files"),
            Some(&home.join(".local/share/Trash/info")),
        )
    }

    /// Inspect `trash_files_dir` occupancy and dynamically swap Recycle Bin icon (`user-trash` <-> `user-trash-full`).
    pub fn sync_trash_state_from_dir(&mut self, trash_files_dir: &Path) -> bool {
        let mtime = std::fs::metadata(trash_files_dir)
            .and_then(|m| m.modified())
            .ok();
        let has_items = std::fs::read_dir(trash_files_dir)
            .map(|mut rd| rd.next().is_some())
            .unwrap_or(false);
        self.trash_last_mtime = mtime;
        let target_icon = if has_items {
            "user-trash-full"
        } else {
            "user-trash"
        };
        let mut changed = self.trash_has_items != has_items;
        self.trash_has_items = has_items;
        for ic in &mut self.icons {
            if ic.kind == DesktopIconKind::RecycleBin && ic.icon_name != target_icon {
                ic.icon_name = target_icon.to_string();
                changed = true;
            }
        }
        if changed {
            self.generation = self.generation.wrapping_add(1);
        }
        changed
    }

    /// Lightweight ~2s periodic Trash directory `stat` check (zero subprocesses).
    pub fn poll_trash_status_if_due(&mut self, now: Instant) -> bool {
        if now.saturating_duration_since(self.last_trash_check) < Duration::from_secs(2) {
            return false;
        }
        self.last_trash_check = now;
        let trash_dir = user_home_dir().join(".local/share/Trash/files");
        let mtime = std::fs::metadata(&trash_dir)
            .and_then(|m| m.modified())
            .ok();
        if mtime.is_some() && mtime == self.trash_last_mtime {
            return false;
        }
        self.sync_trash_state_from_dir(&trash_dir)
    }

    /// Begin F2 inline rename on the currently selected desktop file/folder (system icons exempt).
    pub fn begin_rename_selected(&mut self) -> bool {
        let Some(idx) = self.primary_selected_index() else {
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
                    let old_id = ic.id.clone();
                    let old_str = old_path.to_string_lossy().into_owned();
                    let new_str = new_path.to_string_lossy().into_owned();
                    let new_id = format!("{prefix}{trimmed}");
                    ic.id = new_id.clone();
                    ic.label = trimmed;
                    for arg in &mut ic.launch_cmd {
                        if *arg == old_str {
                            *arg = new_str.clone();
                        }
                    }
                    if let Some(pos) = self.saved_positions.remove(&old_id) {
                        self.saved_positions.insert(new_id, pos);
                    }
                }
            }
        }
        self.generation = self.generation.wrapping_add(1);
        self.persist_layout();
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
        // Preserve any current user icon positions before rebuilding the list!
        self.snapshot_icon_positions();
        self.language = lang;
        let explorer = resolve_bin_command("aero7-explorer");
        let home = user_home_dir();
        let home_str = home.to_string_lossy().into_owned();
        let trash_dir = home.join(".local/share/Trash/files");

        self.trash_last_mtime = std::fs::metadata(&trash_dir)
            .and_then(|m| m.modified())
            .ok();
        let trash_has_items = std::fs::read_dir(&trash_dir)
            .map(|mut rd| rd.next().is_some())
            .unwrap_or(false);
        self.trash_has_items = trash_has_items;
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
            Self::max_rows_for_work_area_sized(self.work_area, self.icon_size)
        } else {
            Self::max_rows_for_output(out_size)
        };
        let max_cols = if self.work_area.size.w > 0 {
            Self::max_cols_for_work_area_sized(self.work_area, self.icon_size)
        } else {
            ((out_size.w - DESKTOP_MARGIN_X * 2).max(DESKTOP_CELL_W) / DESKTOP_CELL_W).max(1)
        };
        if self.auto_arrange {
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
                        free_pos: None,
                        launch_cmd,
                    }
                })
                .collect();
        } else {
            let mut occupied: HashSet<(i32, i32)> = HashSet::new();
            let mut placed: Vec<Option<DesktopIcon>> = vec![None; list.len()];
            // Pass 1: honor saved positions cleanly without collisions
            for (i, item) in list.iter().enumerate() {
                if let Some(saved) = self.saved_positions.get(&item.0).copied() {
                    let col = saved.col.clamp(0, max_cols - 1);
                    let row = saved.row.clamp(0, max_rows - 1);
                    if !self.align_to_grid || occupied.insert((col, row)) {
                        let _ = occupied.insert((col, row));
                        placed[i] = Some(DesktopIcon {
                            id: item.0.clone(),
                            label: item.1.clone(),
                            kind: item.2,
                            icon_name: item.3.clone(),
                            is_shortcut: item.4,
                            col,
                            row,
                            free_pos: if self.align_to_grid { None } else { saved.free_pos },
                            launch_cmd: item.5.clone(),
                        });
                    }
                }
            }
            // Pass 2: place new / unpositioned icons in the first free column-major cells
            let mut next_slot = 0i32;
            let total_slots = (max_cols * max_rows).max(1);
            let mut next_free_cell = || -> (i32, i32) {
                while next_slot < total_slots {
                    let c = next_slot / max_rows;
                    let r = next_slot % max_rows;
                    next_slot += 1;
                    if occupied.insert((c, r)) {
                        return (c, r);
                    }
                }
                (0, 0)
            };
            let mut out = Vec::with_capacity(list.len());
            for (i, (id, label, kind, icon_name, is_shortcut, launch_cmd)) in
                list.into_iter().enumerate()
            {
                if let Some(ic) = placed[i].take() {
                    out.push(ic);
                } else {
                    let (col, row) = next_free_cell();
                    out.push(DesktopIcon {
                        id,
                        label,
                        kind,
                        icon_name,
                        is_shortcut,
                        col,
                        row,
                        free_pos: None,
                        launch_cmd,
                    });
                }
            }
            self.icons = out;
        }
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

    /// Snap (or freely place when `align_to_grid == false`) a dropped icon strictly inside `self.work_area`.
    pub fn snap_icon_to_point(
        &mut self,
        idx: usize,
        pt: Point<f64, Logical>,
        out_size: Size<i32, Logical>,
    ) {
        if self.auto_arrange {
            return;
        }
        let wa = if self.work_area.size.w > 0 && self.work_area.size.h > 0 {
            self.work_area
        } else {
            Rectangle::new(
                Point::from((0, 0)),
                Size::from((out_size.w, (out_size.h - AERO_TASKBAR_H_PX).max(160))),
            )
        };
        let (cell_w, cell_h) = self.icon_size.cell_size();
        let (tile_w, tile_h) = self.icon_size.tile_size();
        let max_rows = Self::max_rows_for_work_area_sized(wa, self.icon_size);
        let max_cols = Self::max_cols_for_work_area_sized(wa, self.icon_size);
        let target_col = (((pt.x.round() as i32) - wa.loc.x - DESKTOP_MARGIN_X) / cell_w)
            .clamp(0, max_cols - 1);
        let target_row = (((pt.y.round() as i32) - wa.loc.y - DESKTOP_MARGIN_Y) / cell_h)
            .clamp(0, max_rows - 1);

        if !self.align_to_grid {
            let max_x = (wa.loc.x + wa.size.w - tile_w).max(wa.loc.x);
            let max_y = (wa.loc.y + wa.size.h - tile_h).max(wa.loc.y);
            let free_pt = Point::from((
                (pt.x.round() as i32 - tile_w / 2).clamp(wa.loc.x, max_x),
                (pt.y.round() as i32 - tile_h / 2).clamp(wa.loc.y, max_y),
            ));
            if let Some(ic) = self.icons.get_mut(idx) {
                ic.col = target_col;
                ic.row = target_row;
                ic.free_pos = Some(free_pt);
                let id = ic.id.clone();
                self.saved_positions.insert(
                    id,
                    DesktopIconPos {
                        col: target_col,
                        row: target_row,
                        free_pos: Some(free_pt),
                    },
                );
                self.generation = self.generation.wrapping_add(1);
                self.persist_layout();
            }
            return;
        }

        let occupied = self
            .icons
            .iter()
            .enumerate()
            .any(|(i, ic)| i != idx && ic.col == target_col && ic.row == target_row);
        if !occupied {
            if let Some(ic) = self.icons.get_mut(idx) {
                if ic.col != target_col || ic.row != target_row || ic.free_pos.is_some() {
                    ic.col = target_col;
                    ic.row = target_row;
                    ic.free_pos = None;
                    let id = ic.id.clone();
                    self.saved_positions.insert(
                        id,
                        DesktopIconPos {
                            col: target_col,
                            row: target_row,
                            free_pos: None,
                        },
                    );
                    self.generation = self.generation.wrapping_add(1);
                    self.persist_layout();
                }
            }
        }
    }

    /// Move ALL currently selected icons together by grid delta `(dcol, drow)` (or free pixel delta when `!align_to_grid`).
    pub fn snap_selected_to_point(
        &mut self,
        lead_idx: usize,
        pt: Point<f64, Logical>,
        out_size: Size<i32, Logical>,
    ) {
        if self.auto_arrange {
            return;
        }
        if self.selected.len() <= 1 || !self.selected.contains(&lead_idx) {
            self.snap_icon_to_point(lead_idx, pt, out_size);
            return;
        }
        let Some(lead) = self.icons.get(lead_idx) else {
            return;
        };
        let wa = if self.work_area.size.w > 0 && self.work_area.size.h > 0 {
            self.work_area
        } else {
            Rectangle::new(
                Point::from((0, 0)),
                Size::from((out_size.w, (out_size.h - AERO_TASKBAR_H_PX).max(160))),
            )
        };
        let (cell_w, cell_h) = self.icon_size.cell_size();
        let (tile_w, tile_h) = self.icon_size.tile_size();
        let max_rows = Self::max_rows_for_work_area_sized(wa, self.icon_size);
        let max_cols = Self::max_cols_for_work_area_sized(wa, self.icon_size);

        if !self.align_to_grid {
            let lead_rect = self.icon_tile_rect(lead);
            let max_x = (wa.loc.x + wa.size.w - tile_w).max(wa.loc.x);
            let max_y = (wa.loc.y + wa.size.h - tile_h).max(wa.loc.y);
            let target_lead_x = (pt.x.round() as i32 - tile_w / 2).clamp(wa.loc.x, max_x);
            let target_lead_y = (pt.y.round() as i32 - tile_h / 2).clamp(wa.loc.y, max_y);
            let dx = target_lead_x - lead_rect.loc.x;
            let dy = target_lead_y - lead_rect.loc.y;
            let mut idxs: Vec<usize> = self.selected.iter().copied().collect();
            idxs.sort_unstable();
            let current_locs: Vec<(usize, Point<i32, Logical>)> = idxs
                .iter()
                .filter_map(|&idx| {
                    self.icons
                        .get(idx)
                        .map(|ic| (idx, self.icon_tile_rect(ic).loc))
                })
                .collect();
            for (idx, loc) in current_locs {
                let nx = (loc.x + dx).clamp(wa.loc.x, max_x);
                let ny = (loc.y + dy).clamp(wa.loc.y, max_y);
                let nc = ((nx - wa.loc.x - DESKTOP_MARGIN_X) / cell_w).clamp(0, max_cols - 1);
                let nr = ((ny - wa.loc.y - DESKTOP_MARGIN_Y) / cell_h).clamp(0, max_rows - 1);
                if let Some(ic) = self.icons.get_mut(idx) {
                    ic.col = nc;
                    ic.row = nr;
                    ic.free_pos = Some(Point::from((nx, ny)));
                }
            }
            self.snapshot_icon_positions();
            self.generation = self.generation.wrapping_add(1);
            self.persist_layout();
            return;
        }

        let target_col = (((pt.x.round() as i32) - wa.loc.x - DESKTOP_MARGIN_X) / cell_w)
            .clamp(0, max_cols - 1);
        let target_row = (((pt.y.round() as i32) - wa.loc.y - DESKTOP_MARGIN_Y) / cell_h)
            .clamp(0, max_rows - 1);
        let dcol = target_col - lead.col;
        let drow = target_row - lead.row;
        if dcol == 0 && drow == 0 {
            return;
        }

        let mut planned: Vec<(usize, i32, i32)> = Vec::new();
        let mut used_targets: HashSet<(i32, i32)> = HashSet::new();
        let mut idxs: Vec<usize> = self.selected.iter().copied().collect();
        idxs.sort_unstable();
        for &idx in &idxs {
            let Some(ic) = self.icons.get(idx) else { continue };
            let nc = (ic.col + dcol).clamp(0, max_cols - 1);
            let nr = (ic.row + drow).clamp(0, max_rows - 1);
            let blocked_by_unselected = self
                .icons
                .iter()
                .enumerate()
                .any(|(i, other)| !self.selected.contains(&i) && other.col == nc && other.row == nr);
            if blocked_by_unselected || !used_targets.insert((nc, nr)) {
                return;
            }
            planned.push((idx, nc, nr));
        }
        let mut moved = false;
        for (idx, nc, nr) in planned {
            if let Some(ic) = self.icons.get_mut(idx) {
                if ic.col != nc || ic.row != nr || ic.free_pos.is_some() {
                    ic.col = nc;
                    ic.row = nr;
                    ic.free_pos = None;
                    moved = true;
                }
            }
        }
        if moved {
            self.snapshot_icon_positions();
            self.generation = self.generation.wrapping_add(1);
            self.persist_layout();
        }
    }

    /// Select all icons intersecting the current rubber-band rectangle.
    pub fn update_rubber_band(&mut self, current: Point<f64, Logical>) {
        if let Some(ref mut rb) = self.rubber_band {
            rb.current = current;
            let sel_rect = rb.rect();
            let mut next_sel = HashSet::new();
            for (i, ic) in self.icons.iter().enumerate() {
                if rects_intersect(sel_rect, self.icon_tile_rect(ic)) {
                    next_sel.insert(i);
                }
            }
            self.selected = next_sel;
            self.generation = self.generation.wrapping_add(1);
        }
    }

    /// Handle left click on desktop (`Ctrl+Click` toggle, `Shift+Click` range, multi-drag, double-click).
    /// Returns `Some(argv)` if double-clicked on an icon.
    pub fn handle_left_press(
        &mut self,
        pt: Point<f64, Logical>,
        mods: DesktopClickMods,
        now: Instant,
    ) -> Option<Vec<String>> {
        if let Some(idx) = self.hit_test_icon(pt) {
            let is_double = !mods.ctrl
                && !mods.shift
                && self
                    .last_click
                    .map(|(last_idx, last_t, last_pt)| {
                        last_idx == idx
                            && now.saturating_duration_since(last_t) <= Duration::from_millis(420)
                            && (pt.x - last_pt.x).abs() <= 8.0
                            && (pt.y - last_pt.y).abs() <= 8.0
                    })
                    .unwrap_or(false);

            let mut collapse_if_no_drag = false;
            if mods.ctrl {
                if !self.selected.remove(&idx) {
                    self.selected.insert(idx);
                }
                self.anchor_idx = Some(idx);
            } else if mods.shift {
                let anchor = self.anchor_idx.unwrap_or(0).min(self.icons.len().saturating_sub(1));
                let lo = anchor.min(idx);
                let hi = anchor.max(idx);
                self.selected = (lo..=hi).collect();
            } else if self.selected.contains(&idx) && self.selected.len() > 1 && !is_double {
                // Keep multi-selection intact so user can drag all selected icons together!
                collapse_if_no_drag = true;
            } else {
                self.selected.clear();
                self.selected.insert(idx);
                self.anchor_idx = Some(idx);
            }
            self.generation = self.generation.wrapping_add(1);

            if is_double {
                self.last_click = None;
                self.active_drag = None;
                return self.icons.get(idx).map(|ic| ic.launch_cmd.clone());
            }

            self.last_click = Some((idx, now, pt));
            if self.icons.get(idx).is_some() && !mods.ctrl && !mods.shift {
                self.active_drag = Some(DesktopIconDrag {
                    icon_idx: idx,
                    start_pointer: pt,
                    collapse_to_single_if_no_drag: collapse_if_no_drag,
                });
            }
            None
        } else {
            if !mods.ctrl && !mods.shift {
                self.selected.clear();
                self.anchor_idx = None;
            }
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
                // If user dragged real desktop file/folder icon(s) directly onto Desktop Recycle Bin
                // or a different Desktop Folder icon, perform the real file action cleanly!
                if !self.try_local_icon_drop(&drag, pt, out_size) {
                    self.snap_selected_to_point(drag.icon_idx, pt, out_size);
                }
            } else if drag.collapse_to_single_if_no_drag {
                self.selected.clear();
                self.selected.insert(drag.icon_idx);
                self.anchor_idx = Some(drag.icon_idx);
                self.generation = self.generation.wrapping_add(1);
            }
        }
        if self.rubber_band.take().is_some() {
            self.generation = self.generation.wrapping_add(1);
        }
    }

    /// Collect exportable real filesystem paths for the icon(s) participating in an active drag
    /// (used for outbound Wayland `wl_data_device` `text/uri-list` drags onto open app windows).
    pub fn dragged_filesystem_paths_in(
        &self,
        drag: &DesktopIconDrag,
        desktop_dir: &Path,
    ) -> Vec<PathBuf> {
        let mut idxs: Vec<usize> = if self.selected.contains(&drag.icon_idx) && !self.selected.is_empty() {
            self.selected.iter().copied().collect()
        } else {
            vec![drag.icon_idx]
        };
        idxs.sort_unstable();
        let mut out = Vec::new();
        for idx in idxs {
            let Some(ic) = self.icons.get(idx) else {
                continue;
            };
            if matches!(
                ic.kind,
                DesktopIconKind::Computer
                    | DesktopIconKind::UserFolder
                    | DesktopIconKind::Network
                    | DesktopIconKind::RecycleBin
            ) {
                continue;
            }
            if let Some(p) = self.icon_filesystem_path_in(idx, desktop_dir) {
                out.push(p);
            }
        }
        out
    }

    pub fn dragged_filesystem_paths(&self, drag: &DesktopIconDrag) -> Vec<PathBuf> {
        self.dragged_filesystem_paths_in(drag, &user_home_dir().join("Desktop"))
    }

    fn effective_work_area(&self, out_size: Size<i32, Logical>) -> Rectangle<i32, Logical> {
        if self.work_area.size.w > 0 && self.work_area.size.h > 0 {
            self.work_area
        } else {
            Rectangle::new(
                Point::from((0, 0)),
                Size::from((
                    out_size.w.max(1),
                    (out_size.h - AERO_TASKBAR_H_PX).max(160),
                )),
            )
        }
    }

    /// Find the nearest unoccupied `(col, row)` grid cell to `(pref_col, pref_row)` inside `wa`.
    pub fn nearest_free_grid_cell(
        &self,
        pref_col: i32,
        pref_row: i32,
        wa: Rectangle<i32, Logical>,
    ) -> (i32, i32) {
        let max_rows = Self::max_rows_for_work_area_sized(wa, self.icon_size);
        let max_cols = Self::max_cols_for_work_area_sized(wa, self.icon_size);
        let pcol = pref_col.clamp(0, max_cols - 1);
        let prow = pref_row.clamp(0, max_rows - 1);
        let occupied: HashSet<(i32, i32)> = self.icons.iter().map(|ic| (ic.col, ic.row)).collect();
        if !occupied.contains(&(pcol, prow)) {
            return (pcol, prow);
        }
        let mut best: Option<(i32, i32, i32)> = None;
        for c in 0..max_cols {
            for r in 0..max_rows {
                if occupied.contains(&(c, r)) {
                    continue;
                }
                let dist = (c - pcol).abs() + (r - prow).abs();
                let replace = match best {
                    None => true,
                    Some((bd, bc, br)) => (dist, c, r) < (bd, bc, br),
                };
                if replace {
                    best = Some((dist, c, r));
                }
            }
        }
        best.map(|(_, c, r)| (c, r)).unwrap_or((pcol, prow))
    }

    /// Classify what target lies under `pt` on the Desktop icon layer:
    /// Recycle Bin icon, Desktop Folder/UserFolder icon, or Empty Desktop cell.
    pub fn classify_drop_target_in(
        &self,
        pt: Point<f64, Logical>,
        desktop_dir: &Path,
        out_size: Size<i32, Logical>,
    ) -> DesktopDropTarget {
        if let Some(idx) = self.hit_test_icon(pt) {
            if let Some(ic) = self.icons.get(idx) {
                match ic.kind {
                    DesktopIconKind::RecycleBin => return DesktopDropTarget::RecycleBin,
                    DesktopIconKind::Folder | DesktopIconKind::UserFolder => {
                        if let Some(dir_path) = self.icon_filesystem_path_in(idx, desktop_dir) {
                            return DesktopDropTarget::Folder {
                                icon_idx: idx,
                                dir_path,
                            };
                        }
                    }
                    _ => {}
                }
            }
        }
        let wa = self.effective_work_area(out_size);
        let (cell_w, cell_h) = self.icon_size.cell_size();
        let (tile_w, tile_h) = self.icon_size.tile_size();
        let max_rows = Self::max_rows_for_work_area_sized(wa, self.icon_size);
        let max_cols = Self::max_cols_for_work_area_sized(wa, self.icon_size);
        let raw_col = (((pt.x.round() as i32) - wa.loc.x - DESKTOP_MARGIN_X) / cell_w)
            .clamp(0, max_cols - 1);
        let raw_row = (((pt.y.round() as i32) - wa.loc.y - DESKTOP_MARGIN_Y) / cell_h)
            .clamp(0, max_rows - 1);
        let (col, row) = if self.auto_arrange {
            self.first_free_grid_cell()
        } else {
            self.nearest_free_grid_cell(raw_col, raw_row, wa)
        };
        let free_pos = if !self.align_to_grid && !self.auto_arrange {
            let max_x = (wa.loc.x + wa.size.w - tile_w).max(wa.loc.x);
            let max_y = (wa.loc.y + wa.size.h - tile_h).max(wa.loc.y);
            Some(Point::from((
                (pt.x.round() as i32 - tile_w / 2).clamp(wa.loc.x, max_x),
                (pt.y.round() as i32 - tile_h / 2).clamp(wa.loc.y, max_y),
            )))
        } else {
            None
        };
        DesktopDropTarget::EmptyCell { col, row, free_pos }
    }

    fn remove_icon_for_desktop_path(&mut self, path: &Path, desktop_dir: &Path) -> bool {
        if path.parent() != Some(desktop_dir) {
            return false;
        }
        let Some(fname) = path.file_name().and_then(|s| s.to_str()) else {
            return false;
        };
        let before = self.icons.len();
        self.icons
            .retain(|ic| strip_desktop_icon_id_prefix(&ic.id).1 != fname);
        if self.icons.len() != before {
            self.selected.clear();
            self.anchor_idx = None;
            self.hovered_idx = None;
            self.generation = self.generation.wrapping_add(1);
            true
        } else {
            false
        }
    }

    fn build_icon_for_dropped_path(
        &self,
        dst: &Path,
        col: i32,
        row: i32,
        free_pos: Option<Point<i32, Logical>>,
    ) -> Option<DesktopIcon> {
        let name = dst.file_name()?.to_string_lossy().into_owned();
        if name.is_empty() {
            return None;
        }
        let is_dir = dst.is_dir();
        let is_symlink = std::fs::symlink_metadata(dst)
            .map(|m| m.file_type().is_symlink())
            .unwrap_or(false);
        let (id, label, kind, icon_name, is_shortcut, launch_cmd) = if is_dir {
            (
                format!("dir:{name}"),
                name,
                DesktopIconKind::Folder,
                "folder".to_string(),
                is_symlink,
                vec![
                    resolve_bin_command("aero7-explorer"),
                    dst.to_string_lossy().into_owned(),
                ],
            )
        } else if name.ends_with(".desktop") {
            let (label, icon_raw, launch_cmd) = parse_desktop_entry(&dst.to_path_buf(), &name);
            let icon_name = if icon_raw.is_empty() {
                "application-x-executable".to_string()
            } else {
                icon_raw
            };
            (
                format!("app:{name}"),
                label,
                DesktopIconKind::DesktopApp,
                icon_name,
                true,
                launch_cmd,
            )
        } else {
            let icon_name = mime_icon_for_filename(&name).to_string();
            (
                format!("file:{name}"),
                name,
                DesktopIconKind::File,
                icon_name,
                is_symlink,
                vec!["xdg-open".into(), dst.to_string_lossy().into_owned()],
            )
        };
        Some(DesktopIcon {
            id,
            label,
            kind,
            icon_name,
            is_shortcut,
            col,
            row,
            free_pos,
            launch_cmd,
        })
    }

    /// Execute an inbound Wayland `wl_data_device` (`text/uri-list`) file drop on the Desktop
    /// using explicit `desktop_dir` and `trash_root` (injectable for unit tests!).
    pub fn handle_external_file_drop_in(
        &mut self,
        paths: &[PathBuf],
        drop_pt: Point<f64, Logical>,
        force_copy: bool,
        desktop_dir: &Path,
        trash_root: &Path,
        out_size: Size<i32, Logical>,
    ) -> DesktopDropReport {
        let target = self.classify_drop_target_in(drop_pt, desktop_dir, out_size);
        let mut processed_paths = Vec::new();
        let mut trashed_info_files = Vec::new();
        let mut trash_refreshed = false;

        match target.clone() {
            DesktopDropTarget::RecycleBin => {
                for src in paths {
                    if !src.exists() {
                        continue;
                    }
                    if let Ok((dst_file, info_file)) = move_path_to_trash_in(src, trash_root) {
                        self.remove_icon_for_desktop_path(src, desktop_dir);
                        processed_paths.push(dst_file);
                        trashed_info_files.push(info_file);
                    }
                }
                if !processed_paths.is_empty() {
                    let _ = self.sync_trash_state_from_dir(&trash_root.join("files"));
                    trash_refreshed = true;
                    self.generation = self.generation.wrapping_add(1);
                }
            }
            DesktopDropTarget::Folder { dir_path, .. } => {
                let _ = std::fs::create_dir_all(&dir_path);
                for src in paths {
                    if !src.exists() || src == &dir_path || dir_path.starts_with(src) {
                        continue;
                    }
                    let Some(name_os) = src.file_name() else {
                        continue;
                    };
                    let name = name_os.to_string_lossy().into_owned();
                    let mut dst = dir_path.join(&name);
                    if !force_copy && dst == *src {
                        continue;
                    }
                    if dst.exists() {
                        dst = unique_paste_path(&dir_path, &name);
                    }
                    let ok = if force_copy {
                        copy_path_recursive(src, &dst).is_ok()
                    } else {
                        move_or_copy_remove(src, &dst).is_ok()
                    };
                    if ok {
                        if !force_copy {
                            self.remove_icon_for_desktop_path(src, desktop_dir);
                        }
                        processed_paths.push(dst);
                    }
                }
                if !processed_paths.is_empty() {
                    self.generation = self.generation.wrapping_add(1);
                }
            }
            DesktopDropTarget::EmptyCell { col, row, free_pos } => {
                let _ = std::fs::create_dir_all(desktop_dir);
                let wa = self.effective_work_area(out_size);
                let mut newly_selected = Vec::new();
                for (drop_idx, src) in paths.iter().enumerate() {
                    if !src.exists() {
                        continue;
                    }
                    let Some(name_os) = src.file_name() else {
                        continue;
                    };
                    let name = name_os.to_string_lossy().into_owned();
                    let mut dst = desktop_dir.join(&name);

                    // Already inside ~/Desktop and move requested -> reposition existing icon cleanly!
                    if !force_copy && dst == *src {
                        if let Some(existing_idx) = self
                            .icons
                            .iter()
                            .position(|ic| strip_desktop_icon_id_prefix(&ic.id).1 == name)
                        {
                            self.snap_icon_to_point(existing_idx, drop_pt, out_size);
                            newly_selected.push(existing_idx);
                            processed_paths.push(dst);
                        }
                        continue;
                    }

                    if dst.exists() {
                        dst = unique_paste_path(desktop_dir, &name);
                    }
                    let ok = if force_copy {
                        copy_path_recursive(src, &dst).is_ok()
                    } else {
                        move_or_copy_remove(src, &dst).is_ok()
                    };
                    if !ok {
                        continue;
                    }

                    let (ic_col, ic_row) = if self.auto_arrange {
                        self.first_free_grid_cell()
                    } else {
                        self.nearest_free_grid_cell(col, row + drop_idx as i32, wa)
                    };
                    let ic_free = free_pos.map(|fp| {
                        let (_, cell_h) = self.icon_size.cell_size();
                        let (tile_w, tile_h) = self.icon_size.tile_size();
                        let max_x = (wa.loc.x + wa.size.w - tile_w).max(wa.loc.x);
                        let max_y = (wa.loc.y + wa.size.h - tile_h).max(wa.loc.y);
                        Point::from((
                            fp.x.clamp(wa.loc.x, max_x),
                            (fp.y + (drop_idx as i32) * cell_h).clamp(wa.loc.y, max_y),
                        ))
                    });
                    if let Some(new_icon) =
                        self.build_icon_for_dropped_path(&dst, ic_col, ic_row, ic_free)
                    {
                        self.saved_positions.insert(
                            new_icon.id.clone(),
                            DesktopIconPos {
                                col: new_icon.col,
                                row: new_icon.row,
                                free_pos: new_icon.free_pos,
                            },
                        );
                        self.icons.retain(|ic| ic.id != new_icon.id);
                        self.icons.push(new_icon);
                        newly_selected.push(self.icons.len() - 1);
                    }
                    processed_paths.push(dst);
                }
                if !newly_selected.is_empty() {
                    self.selected.clear();
                    for idx in &newly_selected {
                        self.selected.insert(*idx);
                    }
                    self.anchor_idx = newly_selected.first().copied();
                }
                if !processed_paths.is_empty() {
                    self.generation = self.generation.wrapping_add(1);
                    self.persist_layout();
                }
            }
        }

        DesktopDropReport {
            target,
            processed_paths,
            trashed_info_files,
            trash_refreshed,
        }
    }

    /// Execute an inbound Wayland `wl_data_device` file drop onto the real user `~/Desktop` & Trash.
    pub fn handle_external_file_drop(
        &mut self,
        paths: &[PathBuf],
        drop_pt: Point<f64, Logical>,
        force_copy: bool,
        out_size: Size<i32, Logical>,
    ) -> DesktopDropReport {
        let home = user_home_dir();
        let desktop_dir = home.join("Desktop");
        let trash_root = home.join(".local/share/Trash");
        self.handle_external_file_drop_in(
            paths,
            drop_pt,
            force_copy,
            &desktop_dir,
            &trash_root,
            out_size,
        )
    }

    /// Handle dragging user file/folder icons locally on the Desktop onto Recycle Bin or another Folder.
    fn try_local_icon_drop(
        &mut self,
        drag: &DesktopIconDrag,
        pt: Point<f64, Logical>,
        out_size: Size<i32, Logical>,
    ) -> bool {
        let Some(target_idx) = self.hit_test_icon(pt) else {
            return false;
        };
        if target_idx == drag.icon_idx || self.selected.contains(&target_idx) {
            return false;
        }
        let Some(target_kind) = self.icons.get(target_idx).map(|ic| ic.kind) else {
            return false;
        };
        if !matches!(
            target_kind,
            DesktopIconKind::RecycleBin | DesktopIconKind::Folder | DesktopIconKind::UserFolder
        ) {
            return false;
        }
        let home = user_home_dir();
        let desktop_dir = home.join("Desktop");
        let paths = self.dragged_filesystem_paths_in(drag, &desktop_dir);
        if paths.is_empty() || !paths.iter().any(|p| p.exists()) {
            return false;
        }
        let trash_root = home.join(".local/share/Trash");
        let report =
            self.handle_external_file_drop_in(&paths, pt, false, &desktop_dir, &trash_root, out_size);
        !report.processed_paths.is_empty()
    }
}

/// Format `SystemTime` as FreeDesktop Trash Spec v1.0 `YYYY-MM-DDTHH:MM:SS` (UTC).
pub fn format_trash_deletion_date(now: SystemTime) -> String {
    let secs = now
        .duration_since(UNIX_EPOCH)
        .map(|d| d.as_secs())
        .unwrap_or(0);
    let days = (secs / 86_400) as i64;
    let rem = secs % 86_400;
    let hour = rem / 3_600;
    let min = (rem % 3_600) / 60;
    let sec = rem % 60;

    let z = days + 719_468;
    let era = if z >= 0 { z } else { z - 146_096 } / 146_097;
    let doe = (z - era * 146_097) as u64;
    let yoe = (doe - doe / 1460 + doe / 36_524 - doe / 146_096) / 365;
    let y = (yoe as i64) + era * 400;
    let doy = doe - (365 * yoe + yoe / 4 - yoe / 100);
    let mp = (5 * doy + 2) / 153;
    let d = doy - (153 * mp + 2) / 5 + 1;
    let m = if mp < 10 { mp + 3 } else { mp - 9 };
    let year = y + if m <= 2 { 1 } else { 0 };
    format!("{year:04}-{m:02}-{d:02}T{hour:02}:{min:02}:{sec:02}")
}

/// Percent-encode a filesystem path per RFC 3986 / FreeDesktop Trash & `file://` URI rules
/// (preserves unreserved ASCII + `/`, encodes spaces, `#`, `%`, and non-ASCII UTF-8 bytes as `%XX`).
pub fn percent_encode_uri_path(path: &Path) -> String {
    #[cfg(unix)]
    let raw_bytes = path.as_os_str().as_bytes();
    #[cfg(not(unix))]
    let raw_owned = path.to_string_lossy().into_owned();
    #[cfg(not(unix))]
    let raw_bytes = raw_owned.as_bytes();

    let mut out = String::with_capacity(raw_bytes.len() + 16);
    for &b in raw_bytes {
        let keep = b.is_ascii_alphanumeric() || matches!(b, b'-' | b'.' | b'_' | b'~' | b'/');
        if keep {
            out.push(b as char);
        } else {
            out.push('%');
            const HEX: &[u8; 16] = b"0123456789ABCDEF";
            out.push(HEX[(b >> 4) as usize] as char);
            out.push(HEX[(b & 0x0F) as usize] as char);
        }
    }
    out
}

fn hex_nibble(b: u8) -> Option<u8> {
    match b {
        b'0'..=b'9' => Some(b - b'0'),
        b'a'..=b'f' => Some(b - b'a' + 10),
        b'A'..=b'F' => Some(b - b'A' + 10),
        _ => None,
    }
}

/// Percent-decode an absolute `file://` path component into a `PathBuf` (UTF-8 & raw Unix bytes).
pub fn percent_decode_uri_path(encoded: &str) -> Option<PathBuf> {
    let bytes = encoded.as_bytes();
    let mut decoded = Vec::with_capacity(bytes.len());
    let mut i = 0usize;
    while i < bytes.len() {
        if bytes[i] == b'%' && i + 2 < bytes.len() {
            if let (Some(hi), Some(lo)) = (hex_nibble(bytes[i + 1]), hex_nibble(bytes[i + 2])) {
                decoded.push((hi << 4) | lo);
                i += 3;
                continue;
            }
        }
        decoded.push(bytes[i]);
        i += 1;
    }
    while decoded.len() > 1 && decoded.last() == Some(&b'/') {
        decoded.pop();
    }
    if decoded.is_empty() || decoded[0] != b'/' || decoded.contains(&0) {
        return None;
    }
    #[cfg(unix)]
    {
        Some(PathBuf::from(std::ffi::OsString::from_vec(decoded)))
    }
    #[cfg(not(unix))]
    {
        String::from_utf8(decoded).ok().map(PathBuf::from)
    }
}

/// Parse an RFC 2483 `text/uri-list` payload into local filesystem `PathBuf`s:
/// strips CRLF/LF endings and `#` comment lines, supports `file:///...`, `file://localhost/...`,
/// and `file:/...` forms, and decodes percent-encoded UTF-8 sequences.
pub fn parse_uri_list(raw: &str) -> Vec<PathBuf> {
    let mut paths = Vec::new();
    for line in raw.split('\n') {
        let trimmed = line.trim_end_matches('\r').trim();
        if trimmed.is_empty() || trimmed.starts_with('#') {
            continue;
        }
        let path_part = if let Some(rest) = trimmed
            .strip_prefix("file://")
            .or_else(|| trimmed.strip_prefix("FILE://"))
        {
            if rest.starts_with('/') {
                rest
            } else if rest.len() >= 10
                && rest[..9].eq_ignore_ascii_case("localhost")
                && rest.as_bytes().get(9) == Some(&b'/')
            {
                &rest[9..]
            } else {
                continue;
            }
        } else if let Some(rest) = trimmed
            .strip_prefix("file:/")
            .or_else(|| trimmed.strip_prefix("FILE:/"))
        {
            // Preserve the leading `/` stripped by `file:/`
            let Some(with_slash) = trimmed.get(5..) else {
                continue;
            };
            if rest.is_empty() {
                "/"
            } else {
                with_slash
            }
        } else {
            continue;
        };
        if let Some(pb) = percent_decode_uri_path(path_part) {
            paths.push(pb);
        }
    }
    paths
}

/// Encode local filesystem paths into an RFC 2483 `text/uri-list` payload (`file://...\r\n`).
pub fn encode_uri_list(paths: &[PathBuf]) -> String {
    let mut out = String::new();
    for p in paths {
        let enc = percent_encode_uri_path(p);
        if enc.starts_with('/') {
            out.push_str("file://");
            out.push_str(&enc);
            out.push_str("\r\n");
        }
    }
    out
}

/// Build valid FreeDesktop Trash Specification v1.0 `.trashinfo` file contents.
pub fn build_trashinfo_contents(orig_path: &Path, deletion_date: &str) -> String {
    let encoded_path = percent_encode_uri_path(orig_path);
    format!("[Trash Info]\nPath={encoded_path}\nDeletionDate={deletion_date}\n")
}

fn unique_trash_basename(files_dir: &Path, info_dir: &Path, orig_name: &str) -> String {
    let base_ok = !files_dir.join(orig_name).exists()
        && !info_dir.join(format!("{orig_name}.trashinfo")).exists();
    if base_ok {
        return orig_name.to_string();
    }
    let p = Path::new(orig_name);
    let stem = p.file_stem().and_then(|s| s.to_str()).unwrap_or(orig_name);
    let ext = p.extension().and_then(|s| s.to_str());
    for n in 2..10_000 {
        let cand = match ext {
            Some(e) => format!("{stem} ({n}).{e}"),
            None => format!("{stem} ({n})"),
        };
        if !files_dir.join(&cand).exists() && !info_dir.join(format!("{cand}.trashinfo")).exists() {
            return cand;
        }
    }
    format!("{orig_name}.trashed")
}

/// Move `src` into FreeDesktop Trash (`trash_root/files/<name>` + `trash_root/info/<name>.trashinfo`),
/// returning `(trashed_file_path, trashinfo_path)`. Rolls back `.trashinfo` if moving the payload fails.
pub fn move_path_to_trash_in(src: &Path, trash_root: &Path) -> std::io::Result<(PathBuf, PathBuf)> {
    let files_dir = trash_root.join("files");
    let info_dir = trash_root.join("info");
    std::fs::create_dir_all(&files_dir)?;
    std::fs::create_dir_all(&info_dir)?;

    let orig_name = src
        .file_name()
        .map(|s| s.to_string_lossy().into_owned())
        .filter(|s| !s.is_empty())
        .unwrap_or_else(|| "deleted".to_string());
    let trash_name = unique_trash_basename(&files_dir, &info_dir, &orig_name);
    let dst_path = files_dir.join(&trash_name);
    let info_path = info_dir.join(format!("{trash_name}.trashinfo"));

    let abs_src = if src.is_absolute() {
        src.to_path_buf()
    } else {
        std::env::current_dir()
            .map(|cwd| cwd.join(src))
            .unwrap_or_else(|_| src.to_path_buf())
    };
    let deletion_date = format_trash_deletion_date(SystemTime::now());
    let info_body = build_trashinfo_contents(&abs_src, &deletion_date);
    std::fs::write(&info_path, info_body.as_bytes())?;

    if let Err(err) = move_or_copy_remove(src, &dst_path) {
        let _ = std::fs::remove_file(&info_path);
        return Err(err);
    }
    Ok((dst_path, info_path))
}

fn move_or_copy_remove(src: &Path, dst: &Path) -> std::io::Result<()> {
    if std::fs::rename(src, dst).is_ok() {
        return Ok(());
    }
    copy_path_recursive(src, dst)?;
    remove_path_any(src)
}

fn unique_paste_path(dir: &std::path::Path, orig_name: &str) -> PathBuf {
    let p = std::path::Path::new(orig_name);
    let stem = p
        .file_stem()
        .and_then(|s| s.to_str())
        .unwrap_or(orig_name);
    let ext = p.extension().and_then(|s| s.to_str());
    for n in 1..1000 {
        let candidate = match (n, ext) {
            (1, Some(e)) => format!("{stem} (Copy).{e}"),
            (1, None) => format!("{stem} (Copy)"),
            (k, Some(e)) => format!("{stem} (Copy {k}).{e}"),
            (k, None) => format!("{stem} (Copy {k})"),
        };
        let path = dir.join(candidate);
        if !path.exists() {
            return path;
        }
    }
    dir.join(format!("{orig_name}.copy"))
}

fn copy_path_recursive(src: &std::path::Path, dst: &std::path::Path) -> std::io::Result<()> {
    if src.is_dir() {
        std::fs::create_dir_all(dst)?;
        for entry in std::fs::read_dir(src)? {
            let entry = entry?;
            copy_path_recursive(&entry.path(), &dst.join(entry.file_name()))?;
        }
        Ok(())
    } else {
        std::fs::copy(src, dst)?;
        Ok(())
    }
}

fn remove_path_any(path: &std::path::Path) -> std::io::Result<()> {
    if path.is_dir() {
        std::fs::remove_dir_all(path)
    } else {
        std::fs::remove_file(path)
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

                // Dynamic icon size (Large 64 / Medium 48 / Small 32 — SM2-21) + cut-dimmed visual (DefView)
                let is_cut = desktop
                    .clipboard
                    .as_ref()
                    .map(|c| c.cut && c.icon_ids.contains(&icon.id))
                    .unwrap_or(false);
                let icon_alpha = if is_cut { 0.48 } else { 1.0 };
                let isz_i = desktop.icon_size.icon_px();
                let isz = isz_i as f64;
                let ix = r.loc.x as f64 + (r.size.w as f64 - isz) * 0.5;
                let iy = r.loc.y as f64 + if isz_i >= 64 { 6.0 } else { 6.0 };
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
                        icon_alpha,
                    );
                } else {
                    let trash_full = icon.icon_name == "user-trash-full";
                    draw_aero_icon_glyph(f, cr, ix + 2.0, iy + 2.0, icon.kind, trash_full);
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
                            icon_alpha,
                        );
                    }
                }

                let label_y = r.loc.y as f64 + if isz_i >= 64 { 74.0 } else if isz_i <= 32 { 42.0 } else { 58.0 };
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
    trash_full: bool,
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
            // Frosted crystal Win7 wastebasket with emerald recycle badge (+ crumpled sheets when full!)
            if trash_full {
                (f.rect)(cr, x + 12.0, y + 3.0, 10.0, 9.0);
                (f.set_rgba)(cr, 0.98, 0.99, 1.0, 0.95);
                (f.fill_preserve)(cr);
                (f.set_rgba)(cr, 0.68, 0.74, 0.82, 0.90);
                (f.set_lw)(cr, 0.9);
                (f.stroke)(cr);
                (f.rect)(cr, x + 21.0, y + 4.5, 11.0, 8.0);
                (f.set_rgba)(cr, 0.94, 0.96, 0.99, 0.95);
                (f.fill_preserve)(cr);
                (f.set_rgba)(cr, 0.64, 0.72, 0.80, 0.90);
                (f.stroke)(cr);
            }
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
        assert!(d.handle_left_press(center, DesktopClickMods::default(), t0).is_none());
        assert!(d.selected.contains(&0));
        // Double click within 200ms launches command
        let launched = d.handle_left_press(
            center,
            DesktopClickMods::default(),
            t0 + Duration::from_millis(180),
        );
        assert!(launched.is_some());
    }

    #[test]
    fn test_desktop_rubber_band_multi_select_and_grid_snap() {
        let mut d = DesktopState::scan(Lang::En);
        let t0 = Instant::now();
        // Press empty space right of column 0 -> starts rubber band
        d.handle_left_press(Point::from((180.0, 10.0)), DesktopClickMods::default(), t0);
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
            free_pos: None,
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

    #[test]
    fn test_desktop_defview_multiselect_multidrag_typeahead_arrows_and_icon_scaling() {
        let mut d = DesktopState::scan(Lang::En);
        let t0 = Instant::now();
        let center_of = |d: &DesktopState, i: usize| {
            let r = d.icon_tile_rect(&d.icons[i]);
            Point::from(((r.loc.x + r.size.w / 2) as f64, (r.loc.y + r.size.h / 2) as f64))
        };

        // Ctrl+Click toggles multi-selection cleanly
        d.handle_left_press(center_of(&d, 0), DesktopClickMods::default(), t0);
        d.handle_left_press(
            center_of(&d, 2),
            DesktopClickMods { ctrl: true, shift: false },
            t0 + Duration::from_millis(50),
        );
        assert!(d.selected.contains(&0) && d.selected.contains(&2) && !d.selected.contains(&1));

        // Shift+Click selects inclusive range [0..=3]
        d.anchor_idx = Some(0);
        d.handle_left_press(
            center_of(&d, 3),
            DesktopClickMods { ctrl: false, shift: true },
            t0 + Duration::from_millis(100),
        );
        assert_eq!(d.selected.len(), 4);

        // Multi-icon delta drag moves ALL selected icons together by (+2 cols, 0 rows)
        let start_pt = center_of(&d, 0);
        let drop_pt = Point::from((start_pt.x + (2 * DESKTOP_CELL_W) as f64, start_pt.y));
        d.handle_left_press(start_pt, DesktopClickMods::default(), t0 + Duration::from_millis(600));
        d.handle_left_release(drop_pt, Size::from((2560, 1440)));
        assert_eq!(d.icons[0].col, 2);
        assert_eq!(d.icons[1].col, 2);
        assert_eq!(d.icons[2].col, 2);
        assert_eq!(d.icons[3].col, 2);

        // 800ms incremental type-ahead jumps to "Recycle Bin"
        assert!(d.handle_type_ahead_char('r', t0));
        assert!(d.handle_type_ahead_char('e', t0 + Duration::from_millis(150)));
        assert_eq!(d.primary_selected_index(), Some(3));

        // Spatial arrow navigation Up moves from row 3 -> row 2 (Network)
        assert!(d.navigate_arrow(0, -1));
        assert_eq!(d.primary_selected_index(), Some(2));

        // Dynamic icon cell/tile scaling + Ctrl+Wheel stepping
        let med_rect = d.icon_tile_rect(&d.icons[0]);
        assert!(d.step_icon_size(true));
        assert_eq!(d.icon_size, DesktopIconSize::Large);
        let large_rect = d.icon_tile_rect(&d.icons[0]);
        assert!(large_rect.size.w > med_rect.size.w && large_rect.size.h > med_rect.size.h);
        assert!(d.step_icon_size(false));
        assert!(d.step_icon_size(false));
        assert_eq!(d.icon_size, DesktopIconSize::Small);
        let small_rect = d.icon_tile_rect(&d.icons[0]);
        assert!(small_rect.size.w < med_rect.size.w && small_rect.size.h < med_rect.size.h);
    }

    #[test]
    fn test_desktop_clipboard_cut_copy_paste_delete_properties_and_per_icon_ctx_menu() {
        let tmp = std::env::temp_dir().join(format!("aero7_desk_clip_{}", std::process::id()));
        let trash = tmp.join("trash");
        let _ = std::fs::remove_dir_all(&tmp);
        std::fs::create_dir_all(&tmp).unwrap();
        let file_a = tmp.join("report.txt");
        std::fs::write(&file_a, b"aero7").unwrap();

        let mut d = DesktopState::scan(Lang::En);
        let idx = d.icons.len();
        d.icons.push(DesktopIcon {
            id: "file:report.txt".into(),
            label: "report.txt".into(),
            kind: DesktopIconKind::File,
            icon_name: "text-x-generic".into(),
            is_shortcut: false,
            col: 1,
            row: 0,
            free_pos: None,
            launch_cmd: vec!["xdg-open".into(), file_a.to_string_lossy().into_owned()],
        });
        d.selected.clear();
        d.selected.insert(idx);
        d.anchor_idx = Some(idx);

        // Alt+Enter Properties command targets aero7-explorer --properties <path>
        let props = d.properties_cmd_for_selected_in(&tmp).unwrap();
        assert_eq!(props[1], "--properties");
        assert!(props[2].ends_with("report.txt"));

        // Per-icon context menu exposes Open, Cut, Copy, Delete, Rename, Properties
        let icon_menu = DesktopContextMenu::open_for_icon_in_work_area(
            Point::from((120.0, 80.0)),
            d.work_area,
            idx,
        );
        let r = icon_menu.rect();
        assert_eq!(
            icon_menu.hit_test(Point::from(((r.loc.x + 20) as f64, (r.loc.y + CTX_PAD_Y + 8) as f64))),
            Some(ContextMenuAction::IconOpen)
        );
        assert_eq!(
            icon_menu.hit_test(Point::from(((r.loc.x + 20) as f64, (r.loc.y + CTX_PAD_Y + CTX_ROW_H * 5 + 8) as f64))),
            Some(ContextMenuAction::IconProperties)
        );

        // Copy + Paste creates "report (Copy).txt" cleanly
        assert!(d.copy_or_cut_selected_in_dir(false, &tmp));
        assert_eq!(d.paste_clipboard_in_dir(&tmp), 1);
        assert!(tmp.join("report (Copy).txt").exists());

        // Cut flags icon_ids for dimmed visual
        assert!(d.copy_or_cut_selected_in_dir(true, &tmp));
        assert!(d.clipboard.as_ref().unwrap().cut);
        assert!(d.clipboard.as_ref().unwrap().icon_ids.contains("file:report.txt"));

        // Delete moves to trash cleanly
        assert_eq!(d.delete_selected_in_dir(false, &tmp, &trash), 1);
        assert!(!file_a.exists());
        assert!(trash.join("report.txt").exists());

        let _ = std::fs::remove_dir_all(&tmp);
    }

    #[test]
    fn test_desktop_auto_arrange_align_grid_free_pos_persistence_new_and_live_trash() {
        let tmp = std::env::temp_dir().join(format!("aero7_desk_defview_{}", std::process::id()));
        let trash_files = tmp.join("Trash/files");
        let trash_info = tmp.join("Trash/info");
        let layout_json = tmp.join("desktop_layout.json");
        let _ = std::fs::remove_dir_all(&tmp);
        std::fs::create_dir_all(&trash_files).unwrap();
        std::fs::create_dir_all(&trash_info).unwrap();

        let mut d = DesktopState::scan(Lang::En);
        assert!(!d.auto_arrange);
        assert!(d.align_to_grid);

        // Turn OFF Align to Grid -> free pixel placement & atomic JSON persistence round-trip!
        d.toggle_align_to_grid();
        assert!(!d.align_to_grid);
        d.snap_icon_to_point(0, Point::from((425.0, 315.0)), Size::from((2560, 1440)));
        assert!(d.icons[0].free_pos.is_some());
        let saved_free = d.icons[0].free_pos.unwrap();
        let rect_free = d.icon_tile_rect(&d.icons[0]);
        assert_eq!(rect_free.loc, saved_free);

        // Rebuilding icons (F5 Refresh / language switch) MUST preserve user positions!
        d.rebuild_icons(Lang::En, Size::from((2560, 1440)));
        assert_eq!(d.icons[0].free_pos, Some(saved_free));

        // JSON persistence round-trip
        assert!(save_desktop_layout_to_path(
            &layout_json,
            d.auto_arrange,
            d.align_to_grid,
            &d.saved_positions,
        ));
        let (aa, ag, pos_map) = load_desktop_layout_from_path(&layout_json);
        assert!(!aa);
        assert!(!ag);
        assert_eq!(pos_map.get("sys:computer").and_then(|p| p.free_pos), Some(saved_free));
        let _ = desktop_layout_storage_path();

        // Turning ON Auto Arrange packs icons into sequential cells and locks manual drag
        d.toggle_auto_arrange();
        assert!(d.auto_arrange);
        assert_eq!((d.icons[0].col, d.icons[0].row), (0, 0));
        assert!(d.icons[0].free_pos.is_none());
        d.snap_icon_to_point(0, Point::from((700.0, 400.0)), Size::from((2560, 1440)));
        assert_eq!((d.icons[0].col, d.icons[0].row), (0, 0));

        // New Folder & New Text Document create real filesystem entries and immediately start F2 rename!
        assert!(d.create_new_folder_in_dir(&tmp, Lang::En));
        assert!(tmp.join("New folder").is_dir());
        assert!(d.renaming.is_some());
        d.cancel_rename();
        assert!(d.create_new_text_file_in_dir(&tmp, Lang::En));
        assert!(tmp.join("New Text Document.txt").is_file());
        assert!(d.renaming.is_some());
        d.cancel_rename();

        // Live Trash icon sync + Recycle Bin context menu disabled when empty, enabled when full!
        d.sync_trash_state_from_dir(&trash_files);
        assert!(!d.trash_has_items);
        let trash_idx = d
            .icons
            .iter()
            .position(|ic| ic.kind == DesktopIconKind::RecycleBin)
            .unwrap();
        assert_eq!(d.icons[trash_idx].icon_name, "user-trash");
        let empty_menu = DesktopContextMenu::open_for_desktop_state(
            Point::from((80.0, 400.0)),
            d.work_area,
            &d,
            Some(trash_idx),
        );
        assert!(empty_menu.is_recycle_bin);
        assert!(!empty_menu.is_item_enabled(ContextMenuAction::EmptyRecycleBin));

        // Delete the newly created text doc into trash -> Recycle Bin icon immediately switches to user-trash-full!
        assert_eq!(d.delete_selected_in_dir(false, &tmp, &trash_files), 1);
        assert!(d.trash_has_items);
        let trash_idx2 = d
            .icons
            .iter()
            .position(|ic| ic.kind == DesktopIconKind::RecycleBin)
            .unwrap();
        assert_eq!(d.icons[trash_idx2].icon_name, "user-trash-full");
        let full_menu = DesktopContextMenu::open_for_desktop_state(
            Point::from((80.0, 400.0)),
            d.work_area,
            &d,
            Some(trash_idx2),
        );
        assert!(full_menu.is_item_enabled(ContextMenuAction::EmptyRecycleBin));

        // Empty Recycle Bin clears files and flips icon back to user-trash!
        assert_eq!(d.empty_recycle_bin_in_dir(&trash_files, Some(&trash_info)), 1);
        assert!(!d.trash_has_items);
        assert_eq!(d.icons[trash_idx2].icon_name, "user-trash");

        let _ = std::fs::remove_dir_all(&tmp);
    }

    #[test]
    fn test_uri_list_parse_and_encode_percent_decoding_comments_and_multi_uri() {
        let payload = concat!(
            "# comment line to ignore\r\n",
            "   # indented comment\n",
            "\r\n",
            "file:///home/d/My%20Docs/Report%20%231%20%28100%25%29.txt\r\n",
            "file://localhost/tmp/%E4%B8%AD%E6%96%87%E6%96%87%E4%BB%B6.png\n",
            "file:/var/tmp/legacy_single_slash/\r\n",
            "https://example.com/ignored.png\r\n",
            "file://remotehost/share/ignored.txt\r\n",
        );
        let parsed = parse_uri_list(payload);
        assert_eq!(parsed.len(), 3);
        assert_eq!(
            parsed[0],
            PathBuf::from("/home/d/My Docs/Report #1 (100%).txt")
        );
        assert_eq!(parsed[1], PathBuf::from("/tmp/中文文件.png"));
        assert_eq!(parsed[2], PathBuf::from("/var/tmp/legacy_single_slash"));

        // Lossless encode -> parse round-trip across spaces, symbols, and CJK UTF-8
        let encoded = encode_uri_list(&parsed);
        assert!(encoded.contains("\r\n"));
        assert!(encoded.contains("%20"));
        assert!(encoded.contains("%23"));
        assert!(encoded.contains("%25"));
        let roundtrip = parse_uri_list(&encoded);
        assert_eq!(roundtrip, parsed);

        // FreeDesktop Trash DeletionDate epoch & .trashinfo formatting check
        assert_eq!(format_trash_deletion_date(UNIX_EPOCH), "1970-01-01T00:00:00");
        let ti = build_trashinfo_contents(
            Path::new("/home/d/My Docs/测试.txt"),
            "2026-12-17T08:45:00",
        );
        assert!(ti.starts_with("[Trash Info]\nPath=/home/d/My%20Docs/"));
        assert!(ti.contains("DeletionDate=2026-12-17T08:45:00\n"));
    }

    #[test]
    fn test_desktop_drop_target_routing_empty_cell_folder_and_recycle_bin_trashinfo() {
        let tmp = std::env::temp_dir().join(format!("aero7_desk_dnd_{}", std::process::id()));
        let desktop_dir = tmp.join("Desktop");
        let src_dir = tmp.join("Source");
        let trash_root = tmp.join("Trash");
        let folder_on_desk = desktop_dir.join("Projects");
        let _ = std::fs::remove_dir_all(&tmp);
        std::fs::create_dir_all(&desktop_dir).unwrap();
        std::fs::create_dir_all(&src_dir).unwrap();
        std::fs::create_dir_all(&folder_on_desk).unwrap();
        std::fs::create_dir_all(trash_root.join("files")).unwrap();
        std::fs::create_dir_all(trash_root.join("info")).unwrap();

        let f_empty = src_dir.join("hello world.txt");
        let f_folder = src_dir.join("spec.md");
        let f_trash = src_dir.join("obsolete file.log");
        std::fs::write(&f_empty, b"drop-empty").unwrap();
        std::fs::write(&f_folder, b"drop-folder").unwrap();
        std::fs::write(&f_trash, b"drop-trash").unwrap();

        let out = Size::from((2560, 1440));
        let mut d = DesktopState::scan(Lang::En);
        d.sync_trash_state_from_dir(&trash_root.join("files"));
        assert!(!d.trash_has_items);

        // Add a Desktop folder icon at (col=1, row=0)
        let folder_idx = d.icons.len();
        d.icons.push(DesktopIcon {
            id: "dir:Projects".into(),
            label: "Projects".into(),
            kind: DesktopIconKind::Folder,
            icon_name: "folder".into(),
            is_shortcut: false,
            col: 1,
            row: 0,
            free_pos: None,
            launch_cmd: vec!["aero7-explorer".into(), folder_on_desk.to_string_lossy().into_owned()],
        });

        // 1. Drop onto empty desktop cell (col=3, row=2) -> moves into desktop_dir & places icon there!
        let empty_pt = Point::from((
            (DESKTOP_MARGIN_X + 3 * DESKTOP_CELL_W + 20) as f64,
            (DESKTOP_MARGIN_Y + 2 * DESKTOP_CELL_H + 20) as f64,
        ));
        let r_empty = d.handle_external_file_drop_in(
            std::slice::from_ref(&f_empty),
            empty_pt,
            false,
            &desktop_dir,
            &trash_root,
            out,
        );
        assert!(matches!(
            r_empty.target,
            DesktopDropTarget::EmptyCell { col: 3, row: 2, .. }
        ));
        assert_eq!(r_empty.processed_paths, vec![desktop_dir.join("hello world.txt")]);
        assert!(!f_empty.exists());
        assert!(desktop_dir.join("hello world.txt").exists());
        let dropped_icon = d
            .icons
            .iter()
            .find(|ic| ic.id == "file:hello world.txt")
            .expect("dropped file icon placed on desktop");
        assert_eq!((dropped_icon.col, dropped_icon.row), (3, 2));

        // Verify outbound drag path resolution extracts the newly placed file cleanly!
        let dropped_idx = d
            .icons
            .iter()
            .position(|ic| ic.id == "file:hello world.txt")
            .unwrap();
        let drag = DesktopIconDrag {
            icon_idx: dropped_idx,
            start_pointer: empty_pt,
            collapse_to_single_if_no_drag: false,
        };
        let drag_paths = d.dragged_filesystem_paths_in(&drag, &desktop_dir);
        assert_eq!(drag_paths, vec![desktop_dir.join("hello world.txt")]);

        // 2. Drop onto Desktop Folder icon -> moves file into Projects/
        let folder_rect = d.icon_tile_rect(&d.icons[folder_idx]);
        let folder_pt = Point::from((
            (folder_rect.loc.x + folder_rect.size.w / 2) as f64,
            (folder_rect.loc.y + folder_rect.size.h / 2) as f64,
        ));
        let r_folder = d.handle_external_file_drop_in(
            std::slice::from_ref(&f_folder),
            folder_pt,
            false,
            &desktop_dir,
            &trash_root,
            out,
        );
        assert!(matches!(
            r_folder.target,
            DesktopDropTarget::Folder { ref dir_path, .. } if dir_path == &folder_on_desk
        ));
        assert!(!f_folder.exists());
        assert!(folder_on_desk.join("spec.md").exists());

        // 3. Drop onto Recycle Bin icon -> moves into Trash/files/, generates valid FreeDesktop .trashinfo,
        //    and immediately flips Recycle Bin icon from `user-trash` to `user-trash-full`!
        let bin_idx = d
            .icons
            .iter()
            .position(|ic| ic.kind == DesktopIconKind::RecycleBin)
            .unwrap();
        let bin_rect = d.icon_tile_rect(&d.icons[bin_idx]);
        let bin_pt = Point::from((
            (bin_rect.loc.x + bin_rect.size.w / 2) as f64,
            (bin_rect.loc.y + bin_rect.size.h / 2) as f64,
        ));
        let r_trash = d.handle_external_file_drop_in(
            std::slice::from_ref(&f_trash),
            bin_pt,
            false,
            &desktop_dir,
            &trash_root,
            out,
        );
        assert_eq!(r_trash.target, DesktopDropTarget::RecycleBin);
        assert!(r_trash.trash_refreshed);
        assert!(!f_trash.exists());
        assert!(trash_root.join("files/obsolete file.log").exists());
        assert_eq!(r_trash.trashed_info_files.len(), 1);
        let info_path = &r_trash.trashed_info_files[0];
        assert!(info_path.exists());
        let info_text = std::fs::read_to_string(info_path).unwrap();
        assert!(info_text.starts_with("[Trash Info]\n"));
        assert!(info_text.contains("obsolete%20file.log"));
        assert!(info_text.contains("DeletionDate="));
        assert!(d.trash_has_items);
        assert_eq!(d.icons[bin_idx].icon_name, "user-trash-full");

        let _ = std::fs::remove_dir_all(&tmp);
    }
}
