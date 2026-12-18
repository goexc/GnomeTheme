//! Track B1 — Win7 Superbar State Machine:
//! - 3 Combine Modes (`AlwaysCombine`, `CombineWhenFull`, `NeverCombine`)
//! - Pinned Unrunning Tiles, Multi-Window Stacking, Drag-to-Reorder, Progress & Attention Flash
//! - Auto-Hide Reveal Strip, Small Icons (`38px`), Bottom/Top Edge Docking
//! - Multi-Window Aero Peek Thumbnail Bar Geometry, Close `x`, MPRIS Controls & Wireframe Target
//! - Right-Click Jump List (recent files from `recently-used.xbel` + tasks) & Taskbar Context Menu

use std::{
    collections::HashMap,
    path::{Path, PathBuf},
    time::{Duration, Instant},
};

use smithay::utils::{Logical, Point, Rectangle, Size};

use crate::{
    shell::{
        dbus_bridge::{JsonVal, json_escape, parse_json},
        i18n::t,
        settings::{AeroSettings, CombineMode, TaskbarEdge, resolve_bin_command, user_home_dir},
    },
    wm::AeroWindowKey,
};

/// Win7 Aero Peek hover dwell delay (~380ms) before turning other windows into transparent wireframes.
pub const PEEK_CARD_DWELL_MS: u64 = 380;

#[derive(Debug, Clone, Copy, PartialEq, Eq, Default)]
#[allow(dead_code)]
pub enum TaskbarProgressKind {
    #[default]
    None,
    Normal,
    Paused,
    Error,
    Indeterminate,
}

#[derive(Debug, Clone, Copy, PartialEq)]
pub struct TaskbarProgress {
    pub kind: TaskbarProgressKind,
    pub fraction: f32,
}

impl Default for TaskbarProgress {
    fn default() -> Self {
        Self {
            kind: TaskbarProgressKind::None,
            fraction: 0.0,
        }
    }
}

/// A pinned launcher entry on the Win7 Superbar.
#[derive(Debug, Clone, PartialEq)]
pub struct PinnedApp {
    pub app_id: String,
    pub label: String,
    pub bin_name: String,
    pub extra_args: Vec<String>,
    pub accent_rgb: (f64, f64, f64),
}

impl PinnedApp {
    pub fn resolved_argv(&self) -> Vec<String> {
        let mut argv = vec![resolve_bin_command(&self.bin_name)];
        argv.extend(self.extra_args.iter().cloned());
        argv
    }
}

/// Live window descriptor passed into `compute_superbar_groups`.
#[derive(Debug, Clone)]
pub struct LiveWindowInfo {
    pub key: AeroWindowKey,
    pub app_id: String,
    pub custom_icon_name: Option<String>,
    pub title: String,
    pub active: bool,
    pub minimized: bool,
    pub progress: TaskbarProgress,
    pub demands_attention: bool,
    pub flash_intensity: f32,
    pub overlay_badge_count: u32,
    pub overlay_icon_name: Option<String>,
}

/// One visual tile rendered on the Win7 Superbar (pinned unrunning, single window, or stacked group).
#[derive(Debug, Clone, PartialEq)]
pub struct TaskbarGroupButton {
    pub group_id: String,
    pub app_id: String,
    pub custom_icon_name: Option<String>,
    pub label: String,
    pub windows: Vec<AeroWindowKey>,
    pub window_titles: Vec<String>,
    pub pinned: bool,
    pub active: bool,
    pub minimized_all: bool,
    pub hovered: bool,
    pub demands_attention: bool,
    pub flash_intensity: f32,
    pub progress: TaskbarProgress,
    pub overlay_badge_count: u32,
    pub overlay_icon_name: Option<String>,
    pub accent_rgb: (f64, f64, f64),
    pub rect: Rectangle<i32, Logical>,
    pub compact_icon_only: bool,
}

impl TaskbarGroupButton {
    pub fn is_running(&self) -> bool {
        !self.windows.is_empty()
    }

    pub fn window_count(&self) -> usize {
        self.windows.len()
    }
}

/// Interactive drag-to-reorder state for Superbar tiles.
#[derive(Debug, Clone)]
pub struct TaskbarDragReorder {
    pub group_id: String,
    pub start_x: f64,
    pub current_x: f64,
    pub active: bool,
}

/// Hit targets across the entire Win7 Superbar.
#[derive(Debug, Clone, PartialEq, Eq)]
pub enum SuperbarHit {
    StartOrb,
    GroupButton(usize),
    TrayChevron,
    TrayPower,
    TrayNetwork,
    TrayVolume,
    TrayClock,
    ShowDesktop,
    EmptyBar,
}

/// One card inside the multi-window Aero Peek hover thumbnail bar.
#[derive(Debug, Clone, PartialEq, Eq)]
pub struct PeekCardLayout {
    pub key: AeroWindowKey,
    pub title: String,
    pub card_rect: Rectangle<i32, Logical>,
    pub thumb_rect: Rectangle<i32, Logical>,
    pub close_rect: Rectangle<i32, Logical>,
    pub hovered: bool,
    pub close_hovered: bool,
}

/// Geometry of the full Aero Peek thumbnail bar (1..N cards + optional MPRIS row, or >6 compact list).
#[derive(Debug, Clone)]
pub struct PeekBarLayout {
    #[allow(dead_code)]
    pub group_id: String,
    pub bar_rect: Rectangle<i32, Logical>,
    pub cards: Vec<PeekCardLayout>,
    pub compact_list: bool,
    pub mpris_prev: Option<Rectangle<i32, Logical>>,
    pub mpris_play: Option<Rectangle<i32, Logical>>,
    pub mpris_next: Option<Rectangle<i32, Logical>>,
}

#[derive(Debug, Clone, PartialEq, Eq)]
pub enum PeekBarHit {
    Card(AeroWindowKey),
    CloseWindow(AeroWindowKey),
    MprisPrev,
    MprisPlayPause,
    MprisNext,
    InsideBar,
    Outside,
}

impl PeekBarLayout {
    pub fn compute(
        out_size: Size<i32, Logical>,
        bar_rect: Rectangle<i32, Logical>,
        edge: TaskbarEdge,
        anchor: &TaskbarGroupButton,
        pointer: Point<f64, Logical>,
        has_mpris: bool,
    ) -> Option<Self> {
        if anchor.windows.is_empty() {
            return None;
        }
        // TB2-17: Auto-switch to Win7 compact vertical text+icon+close list when >6 windows are open!
        let compact_list = anchor.windows.len() > 6;
        let pad = 10;
        let p = Point::from((pointer.x.floor() as i32, pointer.y.floor() as i32));

        if compact_list {
            let list_w = 276;
            let row_h = 28;
            let visible_rows = anchor.windows.len().min(12);
            let total_w = list_w + pad * 2;
            let total_h = pad * 2 + (visible_rows as i32) * row_h;
            let (bx, by) = match edge {
                TaskbarEdge::Bottom => (
                    (anchor.rect.loc.x).clamp(8, (out_size.w - total_w - 8).max(8)),
                    (bar_rect.loc.y - total_h - 8).max(12),
                ),
                TaskbarEdge::Top => (
                    (anchor.rect.loc.x).clamp(8, (out_size.w - total_w - 8).max(8)),
                    (bar_rect.loc.y + bar_rect.size.h + 8).min((out_size.h - total_h - 12).max(12)),
                ),
                TaskbarEdge::Left => (
                    (bar_rect.loc.x + bar_rect.size.w + 8).min((out_size.w - total_w - 8).max(8)),
                    (anchor.rect.loc.y).clamp(12, (out_size.h - total_h - 12).max(12)),
                ),
                TaskbarEdge::Right => (
                    (bar_rect.loc.x - total_w - 8).max(8),
                    (anchor.rect.loc.y).clamp(12, (out_size.h - total_h - 12).max(12)),
                ),
            };
            let panel_rect = Rectangle::new(Point::from((bx, by)), Size::from((total_w, total_h)));
            let mut cards = Vec::with_capacity(visible_rows);
            for i in 0..visible_rows {
                let ry = by + pad + (i as i32) * row_h;
                let card_rect = Rectangle::new(Point::from((bx + pad, ry)), Size::from((list_w, row_h)));
                let close_rect = Rectangle::new(Point::from((bx + pad + list_w - 22, ry + 5)), Size::from((18, 18)));
                let title = anchor.window_titles.get(i).cloned().unwrap_or_else(|| anchor.label.clone());
                cards.push(PeekCardLayout {
                    key: anchor.windows[i].clone(),
                    title,
                    card_rect,
                    thumb_rect: Rectangle::from_size(Size::from((0, 0))),
                    close_rect,
                    hovered: card_rect.contains(p),
                    close_hovered: close_rect.contains(p),
                });
            }
            return Some(Self {
                group_id: anchor.group_id.clone(),
                bar_rect: panel_rect,
                cards,
                compact_list: true,
                mpris_prev: None,
                mpris_play: None,
                mpris_next: None,
            });
        }

        let max_cards = anchor.windows.len().min(6);
        let card_w = if max_cards >= 4 { 206 } else { 228 };
        let card_h = 160;
        let gap = 8;
        let mpris_h = if has_mpris { 32 } else { 0 };
        let total_w = pad * 2 + (max_cards as i32) * card_w + ((max_cards as i32) - 1) * gap;
        let total_h = pad * 2 + card_h + mpris_h;

        let anchor_cx = anchor.rect.loc.x + anchor.rect.size.w / 2;
        let (bx, by) = match edge {
            TaskbarEdge::Bottom => (
                (anchor_cx - total_w / 2).clamp(8, (out_size.w - total_w - 8).max(8)),
                (bar_rect.loc.y - total_h - 8).max(12),
            ),
            TaskbarEdge::Top => (
                (anchor_cx - total_w / 2).clamp(8, (out_size.w - total_w - 8).max(8)),
                (bar_rect.loc.y + bar_rect.size.h + 8).min((out_size.h - total_h - 12).max(12)),
            ),
            TaskbarEdge::Left => (
                (bar_rect.loc.x + bar_rect.size.w + 8).min((out_size.w - total_w - 8).max(8)),
                (anchor.rect.loc.y).clamp(12, (out_size.h - total_h - 12).max(12)),
            ),
            TaskbarEdge::Right => (
                (bar_rect.loc.x - total_w - 8).max(8),
                (anchor.rect.loc.y).clamp(12, (out_size.h - total_h - 12).max(12)),
            ),
        };
        let panel_rect = Rectangle::new(Point::from((bx, by)), Size::from((total_w, total_h)));

        let mut cards = Vec::with_capacity(max_cards);
        for i in 0..max_cards {
            let cx = bx + pad + (i as i32) * (card_w + gap);
            let cy = by + pad;
            let card_rect = Rectangle::new(Point::from((cx, cy)), Size::from((card_w, card_h)));
            let thumb_rect = Rectangle::new(
                Point::from((cx + 8, cy + 28)),
                Size::from((card_w - 16, card_h - 36)),
            );
            let close_rect = Rectangle::new(
                Point::from((cx + card_w - 24, cy + 5)),
                Size::from((18, 18)),
            );
            let title = anchor
                .window_titles
                .get(i)
                .cloned()
                .unwrap_or_else(|| anchor.label.clone());
            cards.push(PeekCardLayout {
                key: anchor.windows[i].clone(),
                title,
                card_rect,
                thumb_rect,
                close_rect,
                hovered: card_rect.contains(p),
                close_hovered: close_rect.contains(p),
            });
        }

        let (mpris_prev, mpris_play, mpris_next) = if has_mpris {
            let my = by + pad + card_h + 4;
            let mid = bx + total_w / 2;
            (
                Some(Rectangle::new(Point::from((mid - 58, my)), Size::from((34, 24)))),
                Some(Rectangle::new(Point::from((mid - 17, my)), Size::from((34, 24)))),
                Some(Rectangle::new(Point::from((mid + 24, my)), Size::from((34, 24)))),
            )
        } else {
            (None, None, None)
        };

        Some(Self {
            group_id: anchor.group_id.clone(),
            bar_rect: panel_rect,
            cards,
            compact_list: false,
            mpris_prev,
            mpris_play,
            mpris_next,
        })
    }

    pub fn hit_test(&self, pt: Point<f64, Logical>) -> PeekBarHit {
        let p = Point::from((pt.x.floor() as i32, pt.y.floor() as i32));
        if !self.bar_rect.contains(p) {
            return PeekBarHit::Outside;
        }
        if self.mpris_prev.map(|r| r.contains(p)).unwrap_or(false) {
            return PeekBarHit::MprisPrev;
        }
        if self.mpris_play.map(|r| r.contains(p)).unwrap_or(false) {
            return PeekBarHit::MprisPlayPause;
        }
        if self.mpris_next.map(|r| r.contains(p)).unwrap_or(false) {
            return PeekBarHit::MprisNext;
        }
        for c in &self.cards {
            if c.close_rect.contains(p) {
                return PeekBarHit::CloseWindow(c.key.clone());
            }
            if c.card_rect.contains(p) {
                return PeekBarHit::Card(c.key.clone());
            }
        }
        PeekBarHit::InsideBar
    }

    pub fn hovered_wireframe_target(&self, pt: Point<f64, Logical>) -> Option<AeroWindowKey> {
        match self.hit_test(pt) {
            PeekBarHit::Card(k) | PeekBarHit::CloseWindow(k) => Some(k),
            _ => None,
        }
    }
}

/// Actions for right-click Jump List (on a taskbar tile) or Taskbar Context Menu (on empty bar).
#[derive(Debug, Clone, PartialEq, Eq)]
pub enum TaskbarMenuAction {
    // Jump List actions
    OpenRecentFile(String),
    ToggleJumpListPin { app_id: String, path: String },
    JumpNewWindow(String),
    JumpTogglePin(String),
    JumpCloseAll(String),
    // Taskbar Context Menu actions
    CascadeWindows,
    StackWindows,
    SideBySideWindows,
    ShowDesktop,
    StartTaskManager,
    ToggleLockTaskbar,
    ToggleSmallIcons,
    ToggleAutoHide,
    ToggleDockEdge,
    CycleCombineMode,
    OpenTaskbarProperties,
}

#[derive(Debug, Clone)]
pub struct TaskbarMenuItem {
    pub label: String,
    pub action: Option<TaskbarMenuAction>, // None = section header or separator
    pub checked: bool,
    pub is_header: bool,
    /// Optional right-edge Jump List pin/unpin toggle `(normalized_app_id, full_path, is_pinned)`.
    pub pin_toggle: Option<(String, String, bool)>,
}

#[derive(Debug, Clone)]
pub struct TaskbarPopupMenu {
    pub is_jump_list: bool,
    pub rect: Rectangle<i32, Logical>,
    pub items: Vec<TaskbarMenuItem>,
    pub hovered_idx: Option<usize>,
}

impl TaskbarPopupMenu {
    pub const ROW_H: i32 = 28;
    pub const PAD_Y: i32 = 8;

    pub fn open_taskbar_context(
        pt: Point<f64, Logical>,
        out_size: Size<i32, Logical>,
        settings: &AeroSettings,
    ) -> Self {
        let lang = settings.language;
        let dock_key = match settings.taskbar_edge {
            TaskbarEdge::Bottom => "tb.dock_top",
            TaskbarEdge::Top | TaskbarEdge::Left | TaskbarEdge::Right => "tb.dock_bottom",
        };
        let mk = |label: String, action: TaskbarMenuAction, checked: bool| TaskbarMenuItem {
            label,
            action: Some(action),
            checked,
            is_header: false,
            pin_toggle: None,
        };
        let items = vec![
            mk(t(lang, "tb.cascade").into(), TaskbarMenuAction::CascadeWindows, false),
            mk(t(lang, "tb.stacked").into(), TaskbarMenuAction::StackWindows, false),
            mk(t(lang, "tb.side_by_side").into(), TaskbarMenuAction::SideBySideWindows, false),
            mk(t(lang, "tb.show_desktop").into(), TaskbarMenuAction::ShowDesktop, false),
            mk(t(lang, "tb.task_manager").into(), TaskbarMenuAction::StartTaskManager, false),
            mk(t(lang, "tb.lock_taskbar").into(), TaskbarMenuAction::ToggleLockTaskbar, settings.taskbar_locked),
            mk(t(lang, "tb.small_icons").into(), TaskbarMenuAction::ToggleSmallIcons, settings.small_icons),
            mk(t(lang, "tb.auto_hide").into(), TaskbarMenuAction::ToggleAutoHide, settings.auto_hide_taskbar),
            mk(t(lang, dock_key).into(), TaskbarMenuAction::ToggleDockEdge, false),
            mk(t(lang, "tb.combine_cycle").into(), TaskbarMenuAction::CycleCombineMode, false),
            mk(t(lang, "tb.properties").into(), TaskbarMenuAction::OpenTaskbarProperties, false),
        ];
        Self::layout_popup(false, pt, out_size, 238, items, settings)
    }

    #[cfg_attr(not(test), allow(dead_code))]
    pub fn open_jump_list(
        button: &TaskbarGroupButton,
        out_size: Size<i32, Logical>,
        settings: &AeroSettings,
        recent_files: &[String],
    ) -> Self {
        Self::open_jump_list_with_pins(button, out_size, settings, &[], recent_files)
    }

    pub fn open_jump_list_with_pins(
        button: &TaskbarGroupButton,
        out_size: Size<i32, Logical>,
        settings: &AeroSettings,
        pinned_files: &[String],
        recent_files: &[String],
    ) -> Self {
        let lang = settings.language;
        let norm_app = normalize_app_id(&button.app_id);
        let mut items = Vec::new();
        if !pinned_files.is_empty() {
            items.push(TaskbarMenuItem {
                label: t(lang, "jump.pinned").into(),
                action: None,
                checked: false,
                is_header: true,
                pin_toggle: None,
            });
            for pf in pinned_files.iter().take(6) {
                let name = PathBuf::from(pf)
                    .file_name()
                    .map(|s| s.to_string_lossy().into_owned())
                    .unwrap_or_else(|| pf.clone());
                items.push(TaskbarMenuItem {
                    label: name,
                    action: Some(TaskbarMenuAction::OpenRecentFile(pf.clone())),
                    checked: false,
                    is_header: false,
                    pin_toggle: Some((norm_app.clone(), pf.clone(), true)),
                });
            }
        }
        let filtered_recent: Vec<&String> = recent_files
            .iter()
            .filter(|rf| !pinned_files.iter().any(|p| p == *rf))
            .take(4)
            .collect();
        if !filtered_recent.is_empty() {
            items.push(TaskbarMenuItem {
                label: t(lang, "jump.recent").into(),
                action: None,
                checked: false,
                is_header: true,
                pin_toggle: None,
            });
            for rf in filtered_recent {
                let name = PathBuf::from(rf)
                    .file_name()
                    .map(|s| s.to_string_lossy().into_owned())
                    .unwrap_or_else(|| rf.clone());
                items.push(TaskbarMenuItem {
                    label: name,
                    action: Some(TaskbarMenuAction::OpenRecentFile(rf.clone())),
                    checked: false,
                    is_header: false,
                    pin_toggle: Some((norm_app.clone(), rf.clone(), false)),
                });
            }
        }
        items.push(TaskbarMenuItem {
            label: t(lang, "jump.tasks").into(),
            action: None,
            checked: false,
            is_header: true,
            pin_toggle: None,
        });
        items.push(TaskbarMenuItem {
            label: format!("{} — {}", button.label, t(lang, "jump.new_window")),
            action: Some(TaskbarMenuAction::JumpNewWindow(button.app_id.clone())),
            checked: false,
            is_header: false,
            pin_toggle: None,
        });
        items.push(TaskbarMenuItem {
            label: t(lang, if button.pinned { "jump.unpin" } else { "jump.pin" }).into(),
            action: Some(TaskbarMenuAction::JumpTogglePin(button.app_id.clone())),
            checked: false,
            is_header: false,
            pin_toggle: None,
        });
        if button.is_running() {
            let close_key = if button.window_count() > 1 {
                "jump.close_all"
            } else {
                "jump.close_window"
            };
            items.push(TaskbarMenuItem {
                label: t(lang, close_key).into(),
                action: Some(TaskbarMenuAction::JumpCloseAll(button.group_id.clone())),
                checked: false,
                is_header: false,
                pin_toggle: None,
            });
        }
        let anchor = Point::from((button.rect.loc.x as f64, button.rect.loc.y as f64));
        Self::layout_popup(true, anchor, out_size, 276, items, settings)
    }

    fn layout_popup(
        is_jump_list: bool,
        pt: Point<f64, Logical>,
        out_size: Size<i32, Logical>,
        w: i32,
        items: Vec<TaskbarMenuItem>,
        settings: &AeroSettings,
    ) -> Self {
        let h = Self::PAD_Y * 2 + (items.len() as i32) * Self::ROW_H;
        let bar_h = settings.effective_taskbar_height();
        let (x, y) = match settings.taskbar_edge {
            TaskbarEdge::Bottom => (
                (pt.x.round() as i32).clamp(6, (out_size.w - w - 6).max(6)),
                (out_size.h - bar_h - h - 6).max(8),
            ),
            TaskbarEdge::Top => (
                (pt.x.round() as i32).clamp(6, (out_size.w - w - 6).max(6)),
                (bar_h + 6).min((out_size.h - h - 8).max(8)),
            ),
            TaskbarEdge::Left => (
                (bar_h + 6).min((out_size.w - w - 6).max(6)),
                (pt.y.round() as i32).clamp(8, (out_size.h - h - 8).max(8)),
            ),
            TaskbarEdge::Right => (
                (out_size.w - bar_h - w - 6).max(6),
                (pt.y.round() as i32).clamp(8, (out_size.h - h - 8).max(8)),
            ),
        };
        Self {
            is_jump_list,
            rect: Rectangle::new(Point::from((x, y)), Size::from((w, h))),
            items,
            hovered_idx: None,
        }
    }

    pub fn hit_index(&self, pt: Point<f64, Logical>) -> Option<usize> {
        let p = Point::from((pt.x.floor() as i32, pt.y.floor() as i32));
        if !self.rect.contains(p) {
            return None;
        }
        let rel_y = p.y - self.rect.loc.y - Self::PAD_Y;
        if rel_y < 0 {
            return None;
        }
        let idx = (rel_y / Self::ROW_H) as usize;
        if idx < self.items.len() && self.items[idx].action.is_some() {
            Some(idx)
        } else {
            None
        }
    }

    pub fn hit_action(&self, pt: Point<f64, Logical>) -> Option<TaskbarMenuAction> {
        let idx = self.hit_index(pt)?;
        let it = self.items.get(idx)?;
        if let Some((ref app_id, ref path, _)) = it.pin_toggle {
            let lx = pt.x.floor() as i32 - self.rect.loc.x;
            if lx >= self.rect.size.w - 34 {
                return Some(TaskbarMenuAction::ToggleJumpListPin {
                    app_id: app_id.clone(),
                    path: path.clone(),
                });
            }
        }
        it.action.clone()
    }
}

/// Persistence path for Superbar pinned apps, custom tile order, and per-app Jump List pins.
pub fn taskbar_pins_storage_path() -> PathBuf {
    user_home_dir().join(".config/aero7-dwm/taskbar_pins.json")
}

/// Load persisted `(pinned_apps, custom_order, pinned_jumplist)` from JSON file.
pub fn load_taskbar_pins_from_path(
    path: &Path,
) -> Option<(Vec<PinnedApp>, Vec<String>, HashMap<String, Vec<String>>)> {
    let raw = std::fs::read_to_string(path).ok()?;
    let JsonVal::Obj(root) = parse_json(&raw)? else {
        return None;
    };

    let mut pinned_apps = Vec::new();
    if let Some(JsonVal::Arr(arr)) = root.get("pinned_apps") {
        for item in arr {
            let JsonVal::Obj(o) = item else { continue };
            let app_id = o.get("app_id").and_then(JsonVal::as_str).unwrap_or("").trim();
            if app_id.is_empty() {
                continue;
            }
            let label = o
                .get("label")
                .and_then(JsonVal::as_str)
                .filter(|s| !s.trim().is_empty())
                .unwrap_or(app_id)
                .to_string();
            let bin_name = o
                .get("bin_name")
                .and_then(JsonVal::as_str)
                .filter(|s| !s.trim().is_empty())
                .unwrap_or_else(|| app_id_to_bin(app_id))
                .to_string();
            let extra_args = match o.get("extra_args") {
                Some(JsonVal::Arr(args)) => args
                    .iter()
                    .filter_map(|v| v.as_str().map(ToString::to_string))
                    .collect(),
                _ => Vec::new(),
            };
            let accent_rgb = match o.get("accent_rgb") {
                Some(JsonVal::Arr(rgb)) if rgb.len() == 3 => (
                    rgb[0].as_f64().unwrap_or(0.24).clamp(0.0, 1.0),
                    rgb[1].as_f64().unwrap_or(0.56).clamp(0.0, 1.0),
                    rgb[2].as_f64().unwrap_or(0.88).clamp(0.0, 1.0),
                ),
                _ => accent_for_app_id(app_id),
            };
            pinned_apps.push(PinnedApp {
                app_id: app_id.to_string(),
                label,
                bin_name,
                extra_args,
                accent_rgb,
            });
        }
    }

    let custom_order = match root.get("custom_order") {
        Some(JsonVal::Arr(arr)) => arr
            .iter()
            .filter_map(|v| v.as_str().map(ToString::to_string))
            .collect(),
        _ => pinned_apps.iter().map(|p| p.app_id.clone()).collect(),
    };

    let mut pinned_jumplist: HashMap<String, Vec<String>> = HashMap::new();
    if let Some(JsonVal::Obj(jl)) = root.get("pinned_jumplist") {
        for (app, val) in jl {
            if let JsonVal::Arr(paths) = val {
                let list: Vec<String> = paths
                    .iter()
                    .filter_map(|p| p.as_str().filter(|s| !s.trim().is_empty()).map(ToString::to_string))
                    .collect();
                if !list.is_empty() {
                    pinned_jumplist.insert(normalize_app_id(app), list);
                }
            }
        }
    }

    Some((pinned_apps, custom_order, pinned_jumplist))
}

/// Atomically serialize `(pinned_apps, custom_order, pinned_jumplist)` to JSON via sibling tmp + rename.
pub fn save_taskbar_pins_to_path(
    path: &Path,
    pinned_apps: &[PinnedApp],
    custom_order: &[String],
    pinned_jumplist: &HashMap<String, Vec<String>>,
) -> std::io::Result<()> {
    if let Some(parent) = path.parent() {
        std::fs::create_dir_all(parent)?;
    }
    let mut out = String::from("{\n  \"pinned_apps\": [\n");
    for (i, p) in pinned_apps.iter().enumerate() {
        let comma = if i + 1 < pinned_apps.len() { "," } else { "" };
        let args_json: Vec<String> = p
            .extra_args
            .iter()
            .map(|a| format!("\"{}\"", json_escape(a)))
            .collect();
        out.push_str(&format!(
            "    {{\"app_id\":\"{}\",\"label\":\"{}\",\"bin_name\":\"{}\",\"extra_args\":[{}],\"accent_rgb\":[{:.4},{:.4},{:.4}]}}{}\n",
            json_escape(&p.app_id),
            json_escape(&p.label),
            json_escape(&p.bin_name),
            args_json.join(","),
            p.accent_rgb.0,
            p.accent_rgb.1,
            p.accent_rgb.2,
            comma
        ));
    }
    out.push_str("  ],\n  \"custom_order\": [");
    let order_json: Vec<String> = custom_order
        .iter()
        .map(|s| format!("\"{}\"", json_escape(s)))
        .collect();
    out.push_str(&order_json.join(","));
    out.push_str("],\n  \"pinned_jumplist\": {\n");
    let mut jl_keys: Vec<&String> = pinned_jumplist.keys().collect();
    jl_keys.sort();
    for (i, k) in jl_keys.iter().enumerate() {
        let comma = if i + 1 < jl_keys.len() { "," } else { "" };
        let paths = &pinned_jumplist[*k];
        let p_json: Vec<String> = paths
            .iter()
            .map(|p| format!("\"{}\"", json_escape(p)))
            .collect();
        out.push_str(&format!(
            "    \"{}\": [{}]{}\n",
            json_escape(k),
            p_json.join(","),
            comma
        ));
    }
    out.push_str("  }\n}\n");

    let tmp_name = format!(
        ".{}.tmp.{}",
        path.file_name()
            .and_then(|n| n.to_str())
            .unwrap_or("taskbar_pins.json"),
        std::process::id()
    );
    let tmp_path = path.with_file_name(tmp_name);
    std::fs::write(&tmp_path, out.as_bytes())?;
    std::fs::rename(&tmp_path, path)?;
    Ok(())
}

/// Complete mutable Superbar state owned by `ShellState`.
pub struct SuperbarState {
    pub pinned_apps: Vec<PinnedApp>,
    pub custom_order: Vec<String>,
    /// Per-app persistent pinned Jump List file paths (keyed by normalized `app_id`).
    pub pinned_jumplist: HashMap<String, Vec<String>>,
    pub drag_reorder: Option<TaskbarDragReorder>,
    pub hovered_group_id: Option<String>,
    /// Pending ~380ms hover dwell target before single-window Aero Peek wireframe activates.
    pub peek_wireframe_candidate: Option<(AeroWindowKey, Instant)>,
    pub peek_wireframe_window: Option<AeroWindowKey>,
    pub popup_menu: Option<TaskbarPopupMenu>,
    pub auto_hide_revealed: bool,
    pub auto_hide_progress: f32,
    /// TB2-07: Smooth 225ms fade-in / 500ms fade-out per-group hover alpha for Hot-Track.
    pub tile_hover_alpha: HashMap<String, f32>,
    /// TB2-14: Active unlocked taskbar edge-drag multi-row resize flag.
    pub resizing_height: bool,
    /// Win7 Show Desktop sliver 500ms dwell hover timer & active Aero Peek wireframe flag.
    pub show_desktop_hover_since: Option<Instant>,
    pub show_desktop_peek_active: bool,
}

impl SuperbarState {
    pub fn new() -> Self {
        #[allow(unused_mut)]
        let mut pinned_apps = default_pinned_apps();
        #[allow(unused_mut)]
        let mut custom_order: Vec<String> = pinned_apps.iter().map(|p| p.app_id.clone()).collect();
        #[allow(unused_mut)]
        let mut pinned_jumplist: HashMap<String, Vec<String>> = HashMap::new();
        #[cfg(not(test))]
        {
            if let Some((loaded_pins, loaded_order, loaded_jl)) =
                load_taskbar_pins_from_path(&taskbar_pins_storage_path())
            {
                pinned_apps = loaded_pins;
                custom_order = loaded_order;
                pinned_jumplist = loaded_jl;
            }
        }
        Self {
            pinned_apps,
            custom_order,
            pinned_jumplist,
            drag_reorder: None,
            hovered_group_id: None,
            peek_wireframe_candidate: None,
            peek_wireframe_window: None,
            popup_menu: None,
            auto_hide_revealed: true,
            auto_hide_progress: 1.0,
            tile_hover_alpha: HashMap::new(),
            resizing_height: false,
            show_desktop_hover_since: None,
            show_desktop_peek_active: false,
        }
    }

    /// Persist Superbar pins, custom order & Jump List pins atomically to `~/.config/aero7-dwm/taskbar_pins.json`.
    pub fn persist_pins(&self) {
        #[cfg(not(test))]
        {
            let _ = save_taskbar_pins_to_path(
                &taskbar_pins_storage_path(),
                &self.pinned_apps,
                &self.custom_order,
                &self.pinned_jumplist,
            );
        }
    }

    /// Step the ~380ms Win7 hover dwell before activating single-window Aero Peek wireframe.
    /// Switching between cards once Peek is already active transitions immediately (zero re-dwell!).
    /// Returns `true` if `peek_wireframe_window` changed.
    pub fn step_peek_card_dwell(&mut self, target: Option<AeroWindowKey>, now: Instant) -> bool {
        match target {
            None => {
                self.peek_wireframe_candidate = None;
                self.peek_wireframe_window.take().is_some()
            }
            Some(k) => {
                if self.peek_wireframe_window.is_some() {
                    self.peek_wireframe_candidate = None;
                    if self.peek_wireframe_window.as_ref() != Some(&k) {
                        self.peek_wireframe_window = Some(k);
                        return true;
                    }
                    return false;
                }
                match &self.peek_wireframe_candidate {
                    Some((cand, since)) if cand == &k => {
                        if now.saturating_duration_since(*since)
                            >= Duration::from_millis(PEEK_CARD_DWELL_MS)
                        {
                            self.peek_wireframe_candidate = None;
                            self.peek_wireframe_window = Some(k);
                            return true;
                        }
                        false
                    }
                    _ => {
                        self.peek_wireframe_candidate = Some((k, now));
                        false
                    }
                }
            }
        }
    }

    /// Return persistent pinned Jump List paths for `app_id`.
    pub fn pinned_jumplist_for(&self, app_id: &str) -> Vec<String> {
        let norm = normalize_app_id(app_id);
        self.pinned_jumplist.get(&norm).cloned().unwrap_or_default()
    }

    /// Toggle a Jump List file pin for `app_id` (returns `true` if now pinned, `false` if unpinned)
    /// and atomically persists to `~/.config/aero7-dwm/taskbar_pins.json`.
    pub fn toggle_jumplist_pin(&mut self, app_id: &str, file_path: &str) -> bool {
        let norm = normalize_app_id(app_id);
        let path_trim = file_path.trim();
        if norm.is_empty() || path_trim.is_empty() {
            return false;
        }
        let entry = self.pinned_jumplist.entry(norm.clone()).or_default();
        let now_pinned = if let Some(pos) = entry.iter().position(|p| p == path_trim) {
            entry.remove(pos);
            false
        } else {
            entry.insert(0, path_trim.to_string());
            entry.truncate(8);
            true
        };
        if entry.is_empty() {
            self.pinned_jumplist.remove(&norm);
        }
        self.persist_pins();
        now_pinned
    }

    /// Win7 500ms Show Desktop sliver hover-to-Peek state machine:
    /// hovering the far-right sliver for `>= 500ms` activates transparent glass wireframes;
    /// moving off cancels it cleanly without minimizing any windows!
    pub fn step_show_desktop_peek(&mut self, hovering_sliver: bool, now: Instant) -> bool {
        if hovering_sliver {
            let since = *self.show_desktop_hover_since.get_or_insert(now);
            if !self.show_desktop_peek_active
                && now.saturating_duration_since(since) >= Duration::from_millis(500)
            {
                self.show_desktop_peek_active = true;
                return true;
            }
            false
        } else {
            self.show_desktop_hover_since = None;
            if self.show_desktop_peek_active {
                self.show_desktop_peek_active = false;
                true
            } else {
                false
            }
        }
    }

    /// Step TB2-07 225ms fade-in / 500ms fade-out per-group Hot-Track hover state machine.
    pub fn step_tile_hovers(&mut self, groups: &[TaskbarGroupButton], dt_ms: f32) -> bool {
        let dt = dt_ms.clamp(0.0, 100.0);
        let mut changed = false;
        for g in groups {
            let entry = self.tile_hover_alpha.entry(g.group_id.clone()).or_insert(0.0);
            let prev = *entry;
            if g.hovered {
                *entry = (*entry + dt / 225.0).min(1.0);
            } else {
                *entry = (*entry - dt / 500.0).max(0.0);
            }
            if (*entry - prev).abs() > 1e-4 {
                changed = true;
            }
        }
        self.tile_hover_alpha.retain(|gid, val| {
            *val > 0.002 || groups.iter().any(|g| &g.group_id == gid)
        });
        changed
    }

    pub fn toggle_pin(&mut self, app_id: &str, label: &str) {
        if let Some(pos) = self.pinned_apps.iter().position(|p| p.app_id == app_id) {
            self.pinned_apps.remove(pos);
        } else {
            self.pinned_apps.push(PinnedApp {
                app_id: app_id.to_string(),
                label: label.to_string(),
                bin_name: app_id_to_bin(app_id).to_string(),
                extra_args: Vec::new(),
                accent_rgb: accent_for_app_id(app_id),
            });
            if !self.custom_order.iter().any(|id| id == app_id) {
                self.custom_order.push(app_id.to_string());
            }
        }
        self.persist_pins();
    }

    pub fn resolve_launch_for_app(&self, app_id: &str) -> Vec<String> {
        if let Some(p) = self.pinned_apps.iter().find(|p| p.app_id == app_id) {
            return p.resolved_argv();
        }
        vec![resolve_bin_command(app_id_to_bin(app_id))]
    }

    /// Reorder a dragged taskbar button past a neighboring button center.
    pub fn reorder_group(&mut self, dragged_id: &str, target_idx: usize, current_ids: &[String]) {
        for id in current_ids {
            if !self.custom_order.iter().any(|x| x == id) {
                self.custom_order.push(id.clone());
            }
        }
        let Some(from_pos) = self.custom_order.iter().position(|x| x == dragged_id) else {
            return;
        };
        let target_id = match current_ids.get(target_idx) {
            Some(id) => id,
            None => return,
        };
        let Some(to_pos) = self.custom_order.iter().position(|x| x == target_id) else {
            return;
        };
        if from_pos != to_pos {
            let item = self.custom_order.remove(from_pos);
            let insert_at = to_pos.min(self.custom_order.len());
            self.custom_order.insert(insert_at, item);
        }
    }

    /// Update auto-hide animation (`dt_ms`) based on pointer position and active popups.
    pub fn step_auto_hide(
        &mut self,
        settings: &AeroSettings,
        pointer: Point<f64, Logical>,
        out_size: Size<i32, Logical>,
        keep_open: bool,
        dt_ms: f32,
    ) -> bool {
        let prev = self.auto_hide_progress;
        if !settings.auto_hide_taskbar {
            self.auto_hide_revealed = true;
            self.auto_hide_progress = 1.0;
            return (self.auto_hide_progress - prev).abs() > 1e-4;
        }
        let bar_h = settings.effective_taskbar_height() as f64;
        let near_edge = match settings.taskbar_edge {
            TaskbarEdge::Bottom => {
                if self.auto_hide_revealed {
                    pointer.y >= (out_size.h as f64 - bar_h - 6.0)
                } else {
                    pointer.y >= (out_size.h as f64 - 3.0)
                }
            }
            TaskbarEdge::Top => {
                if self.auto_hide_revealed {
                    pointer.y <= bar_h + 6.0
                } else {
                    pointer.y <= 3.0
                }
            }
            TaskbarEdge::Left => {
                if self.auto_hide_revealed {
                    pointer.x <= bar_h + 6.0
                } else {
                    pointer.x <= 3.0
                }
            }
            TaskbarEdge::Right => {
                if self.auto_hide_revealed {
                    pointer.x >= (out_size.w as f64 - bar_h - 6.0)
                } else {
                    pointer.x >= (out_size.w as f64 - 3.0)
                }
            }
        };
        self.auto_hide_revealed = keep_open || near_edge || self.popup_menu.is_some();
        let dt = dt_ms.clamp(0.0, 64.0) / 170.0;
        if self.auto_hide_revealed {
            self.auto_hide_progress = (self.auto_hide_progress + dt).min(1.0);
        } else {
            self.auto_hide_progress = (self.auto_hide_progress - dt).max(0.0);
        }
        (self.auto_hide_progress - prev).abs() > 1e-4
    }

    /// Compute the live screen rectangle of the Superbar (all 4 edges, small-icons, multi-row & auto-hide).
    pub fn bar_rect(&self, out_size: Size<i32, Logical>, settings: &AeroSettings) -> Rectangle<i32, Logical> {
        let h = settings.effective_taskbar_height().min(out_size.h.max(38));
        let hidden_shift = if settings.auto_hide_taskbar {
            ((1.0 - self.auto_hide_progress) * ((h - 2) as f32)).round() as i32
        } else {
            0
        };
        match settings.taskbar_edge {
            TaskbarEdge::Bottom => Rectangle::new(
                Point::from((0, (out_size.h - h + hidden_shift).max(0))),
                Size::from((out_size.w, h)),
            ),
            TaskbarEdge::Top => Rectangle::new(
                Point::from((0, -hidden_shift)),
                Size::from((out_size.w, h)),
            ),
            TaskbarEdge::Left => Rectangle::new(
                Point::from((-hidden_shift, 0)),
                Size::from((h, out_size.h)),
            ),
            TaskbarEdge::Right => Rectangle::new(
                Point::from(((out_size.w - h + hidden_shift).max(0), 0)),
                Size::from((h, out_size.h)),
            ),
        }
    }

    /// Compute full work-area rectangle `(x, y, w, h)` excluding visible 4-edge Superbar.
    pub fn work_area_rect(&self, out_size: Size<i32, Logical>, settings: &AeroSettings) -> Rectangle<i32, Logical> {
        if settings.auto_hide_taskbar {
            return Rectangle::from_size(Size::from((out_size.w.max(320), out_size.h.max(240))));
        }
        let t = settings.effective_taskbar_height();
        match settings.taskbar_edge {
            TaskbarEdge::Bottom => Rectangle::new(Point::from((0, 0)), Size::from((out_size.w.max(320), (out_size.h - t).max(240)))),
            TaskbarEdge::Top => Rectangle::new(Point::from((0, t)), Size::from((out_size.w.max(320), (out_size.h - t).max(240)))),
            TaskbarEdge::Left => Rectangle::new(Point::from((t, 0)), Size::from(((out_size.w - t).max(320), out_size.h.max(240)))),
            TaskbarEdge::Right => Rectangle::new(Point::from((0, 0)), Size::from(((out_size.w - t).max(320), out_size.h.max(240)))),
        }
    }

    /// Compute work-area vertical bounds `(top_y, usable_h)` excluding visible Superbar.
    pub fn work_area_y(&self, out_size: Size<i32, Logical>, settings: &AeroSettings) -> (i32, i32) {
        let wa = self.work_area_rect(out_size, settings);
        (wa.loc.y, wa.size.h)
    }

    /// Compute all Superbar group tiles respecting CombineMode, pinned apps, order & pointer hover.
    pub fn compute_groups(
        &self,
        out_size: Size<i32, Logical>,
        settings: &AeroSettings,
        windows: &[LiveWindowInfo],
        pointer: Point<f64, Logical>,
    ) -> Vec<TaskbarGroupButton> {
        let bar = self.bar_rect(out_size, settings);
        let start_x = if settings.small_icons { 54 } else { 64 };
        let tray_reserved = 236;
        let avail_w = (out_size.w - start_x - tray_reserved).max(160);

        let should_combine = match settings.combine_mode {
            CombineMode::AlwaysCombine => true,
            CombineMode::NeverCombine => false,
            CombineMode::CombineWhenFull => {
                let uncombined_count = windows.len() + self.pinned_apps.len();
                (uncombined_count as i32) * 168 > avail_w
            }
        };
        let compact = settings.combine_mode == CombineMode::AlwaysCombine;

        let mut groups: Vec<TaskbarGroupButton> = Vec::new();
        // 1. Seed pinned apps
        for pin in &self.pinned_apps {
            groups.push(TaskbarGroupButton {
                group_id: pin.app_id.clone(),
                app_id: pin.app_id.clone(),
                custom_icon_name: None,
                label: pin.label.clone(),
                windows: Vec::new(),
                window_titles: Vec::new(),
                pinned: true,
                active: false,
                minimized_all: false,
                hovered: false,
                demands_attention: false,
                flash_intensity: 0.0,
                progress: TaskbarProgress::default(),
                overlay_badge_count: 0,
                overlay_icon_name: None,
                accent_rgb: pin.accent_rgb,
                rect: Rectangle::default(),
                compact_icon_only: compact,
            });
        }

        // 2. Attach live windows into groups or separate tiles
        for (w_idx, win) in windows.iter().enumerate() {
            let norm_id = normalize_app_id(&win.app_id);
            if should_combine {
                if let Some(existing) = groups.iter_mut().find(|g| g.app_id == norm_id) {
                    existing.windows.push(win.key.clone());
                    existing.window_titles.push(win.title.clone());
                    existing.active |= win.active;
                    existing.demands_attention |= win.demands_attention;
                    existing.flash_intensity = existing.flash_intensity.max(win.flash_intensity);
                    existing.overlay_badge_count = existing.overlay_badge_count.saturating_add(win.overlay_badge_count);
                    if existing.custom_icon_name.is_none() && win.custom_icon_name.is_some() {
                        existing.custom_icon_name = win.custom_icon_name.clone();
                    }
                    if existing.overlay_icon_name.is_none() {
                        existing.overlay_icon_name = win.overlay_icon_name.clone();
                    }
                    if win.progress.kind != TaskbarProgressKind::None {
                        existing.progress = win.progress;
                    }
                    continue;
                }
            } else if let Some(pin_slot) = groups
                .iter_mut()
                .find(|g| g.app_id == norm_id && g.windows.is_empty())
            {
                pin_slot.windows.push(win.key.clone());
                pin_slot.window_titles.push(win.title.clone());
                pin_slot.label = win.title.clone();
                pin_slot.active = win.active;
                pin_slot.demands_attention = win.demands_attention;
                pin_slot.flash_intensity = win.flash_intensity;
                pin_slot.progress = win.progress;
                pin_slot.overlay_badge_count = win.overlay_badge_count;
                pin_slot.overlay_icon_name = win.overlay_icon_name.clone();
                if pin_slot.custom_icon_name.is_none() && win.custom_icon_name.is_some() {
                    pin_slot.custom_icon_name = win.custom_icon_name.clone();
                }
                continue;
            }

            let gid = if should_combine {
                norm_id.clone()
            } else {
                format!("{norm_id}#{w_idx}")
            };
            groups.push(TaskbarGroupButton {
                group_id: gid,
                app_id: norm_id.clone(),
                custom_icon_name: win.custom_icon_name.clone(),
                label: win.title.clone(),
                windows: vec![win.key.clone()],
                window_titles: vec![win.title.clone()],
                pinned: false,
                active: win.active,
                minimized_all: win.minimized,
                hovered: false,
                demands_attention: win.demands_attention,
                flash_intensity: win.flash_intensity,
                progress: win.progress,
                overlay_badge_count: win.overlay_badge_count,
                overlay_icon_name: win.overlay_icon_name.clone(),
                accent_rgb: accent_for_app_id(&norm_id),
                rect: Rectangle::default(),
                compact_icon_only: compact,
            });
        }

        for g in &mut groups {
            if !g.windows.is_empty() {
                let any_visible = windows
                    .iter()
                    .any(|w| g.windows.contains(&w.key) && !w.minimized);
                g.minimized_all = !any_visible;
            }
        }

        // Apply custom drag-reordered ordering cleanly
        groups.sort_by_key(|g| {
            self.custom_order
                .iter()
                .position(|id| id == &g.group_id || id == &g.app_id)
                .unwrap_or(usize::MAX)
        });

        let count = groups.len();
        if count == 0 {
            return groups;
        }
        let gap = 4;
        let p = Point::from((pointer.x.floor() as i32, pointer.y.floor() as i32));
        if settings.taskbar_edge.is_vertical() {
            // TB2-11: Vertical Left / Right docked Superbar stacked tiles
            let tile_h = if settings.small_icons { 40 } else { 48 };
            let pad_x = 4;
            let tile_w = (bar.size.w - pad_x * 2).max(44);
            let mut cur_y = bar.loc.y + 62;
            for g in &mut groups {
                let rect = Rectangle::new(
                    Point::from((bar.loc.x + pad_x, cur_y)),
                    Size::from((tile_w, tile_h)),
                );
                g.compact_icon_only = true;
                g.hovered = rect.contains(p);
                g.rect = rect;
                cur_y += tile_h + gap;
            }
            return groups;
        }
        let ideal_w = if compact {
            if settings.small_icons { 48 } else { 62 }
        } else {
            176
        };
        let min_w = if compact { 44 } else { 96 };
        let max_slot = ((avail_w - gap * (count as i32 - 1)) / (count as i32)).clamp(min_w, ideal_w);
        let pad_y = if settings.small_icons { 3 } else { 4 };
        let row_h = (if settings.small_icons { 38 } else { settings.taskbar_height.clamp(38, 80) } - pad_y * 2).max(26);

        let mut cur_x = start_x;
        for g in &mut groups {
            let w = if compact && !g.is_running() {
                max_slot.min(if settings.small_icons { 44 } else { 58 })
            } else {
                max_slot
            };
            let rect = Rectangle::new(
                Point::from((cur_x, bar.loc.y + pad_y)),
                Size::from((w, row_h)),
            );
            g.hovered = rect.contains(p);
            g.rect = rect;
            cur_x += w + gap;
        }
        groups
    }

    pub fn hit_test(
        &self,
        pt: Point<f64, Logical>,
        out_size: Size<i32, Logical>,
        settings: &AeroSettings,
        groups: &[TaskbarGroupButton],
    ) -> Option<SuperbarHit> {
        let bar = self.bar_rect(out_size, settings);
        let p = Point::from((pt.x.floor() as i32, pt.y.floor() as i32));
        if !bar.contains(p) {
            return None;
        }
        if settings.taskbar_edge.is_vertical() {
            if p.y <= bar.loc.y + 56 {
                return Some(SuperbarHit::StartOrb);
            }
            if p.y >= out_size.h - 16 {
                return Some(SuperbarHit::ShowDesktop);
            }
            if p.y >= out_size.h - 62 {
                return Some(SuperbarHit::TrayClock);
            }
            if p.y >= out_size.h - 92 {
                return Some(SuperbarHit::TrayVolume);
            }
            if p.y >= out_size.h - 122 {
                return Some(SuperbarHit::TrayNetwork);
            }
            if p.y >= out_size.h - 152 {
                return Some(SuperbarHit::TrayPower);
            }
            if p.y >= out_size.h - 180 {
                return Some(SuperbarHit::TrayChevron);
            }
            for (idx, g) in groups.iter().enumerate() {
                if g.rect.contains(p) {
                    return Some(SuperbarHit::GroupButton(idx));
                }
            }
            return Some(SuperbarHit::EmptyBar);
        }
        let orb_right = if settings.small_icons { 48 } else { 56 };
        if p.x <= orb_right {
            return Some(SuperbarHit::StartOrb);
        }
        if p.x >= out_size.w - 16 {
            return Some(SuperbarHit::ShowDesktop);
        }
        // System Tray hit zones (right-to-left from ShowDesktop strip at out_size.w - 16)
        let clock_x0 = out_size.w - 108;
        let vol_x0 = clock_x0 - 30;
        let net_x0 = vol_x0 - 30;
        let pwr_x0 = net_x0 - 30;
        let chev_x0 = pwr_x0 - 28;
        if p.x >= clock_x0 {
            return Some(SuperbarHit::TrayClock);
        }
        if p.x >= vol_x0 {
            return Some(SuperbarHit::TrayVolume);
        }
        if p.x >= net_x0 {
            return Some(SuperbarHit::TrayNetwork);
        }
        if p.x >= pwr_x0 {
            return Some(SuperbarHit::TrayPower);
        }
        if p.x >= chev_x0 {
            return Some(SuperbarHit::TrayChevron);
        }

        for (idx, g) in groups.iter().enumerate() {
            if g.rect.contains(p) {
                return Some(SuperbarHit::GroupButton(idx));
            }
        }
        Some(SuperbarHit::EmptyBar)
    }
}

pub fn default_pinned_apps() -> Vec<PinnedApp> {
    vec![
        PinnedApp {
            app_id: "aero7-explorer".into(),
            label: "Explorer".into(),
            bin_name: "aero7-explorer".into(),
            extra_args: vec![],
            accent_rgb: (0.94, 0.74, 0.22),
        },
        PinnedApp {
            app_id: "aero7-control-panel".into(),
            label: "Control Panel".into(),
            bin_name: "aero7-control-panel".into(),
            extra_args: vec![],
            accent_rgb: (0.18, 0.56, 0.86),
        },
        PinnedApp {
            app_id: "aero7-cmd".into(),
            label: "Command Prompt".into(),
            bin_name: "aero7-cmd".into(),
            extra_args: vec![],
            accent_rgb: (0.14, 0.18, 0.24),
        },
        PinnedApp {
            app_id: "aero7-notepad".into(),
            label: "Notepad".into(),
            bin_name: "aero7-notepad".into(),
            extra_args: vec![],
            accent_rgb: (0.28, 0.68, 0.90),
        },
        PinnedApp {
            app_id: "potplayer-linux".into(),
            label: "PotPlayer".into(),
            bin_name: "potplayer-linux".into(),
            extra_args: vec![],
            accent_rgb: (0.96, 0.72, 0.16),
        },
    ]
}

pub fn normalize_app_id(raw: &str) -> String {
    let trimmed = raw.trim().to_ascii_lowercase();
    if trimmed.is_empty() {
        return "aero7-window".into();
    }
    let clean = trimmed.strip_suffix(".desktop").unwrap_or(&trimmed);
    let last_seg = clean.rsplit('.').next().unwrap_or(clean);
    match clean {
        "aero7-explorer" | "aero7_explorer" | "org.aero7.explorer" | "explorer" => {
            "aero7-explorer".into()
        }
        "aero7-control-panel"
        | "aero7_control_panel"
        | "aero7-controlpanel"
        | "org.aero7.controlpanel"
        | "org.aero7.control-panel" => "aero7-control-panel".into(),
        "aero7-cmd"
        | "aero7_cmd"
        | "org.aero7.commandprompt"
        | "org.aero7.cmd"
        | "commandprompt" => "aero7-cmd".into(),
        "ptyxis" | "org.gnome.ptyxis" | "aero7-terminal" => "ptyxis".into(),
        "aero7-notepad" | "aero7_notepad" | "org.aero7.notepad" | "notepad" => {
            "aero7-notepad".into()
        }
        "potplayer-linux" | "potplayer_linux" | "org.potplayer.linux" | "potplayer" => {
            "potplayer-linux".into()
        }
        "aero7-taskmgr"
        | "aero7_taskmgr"
        | "aero7-task-manager"
        | "org.aero7.taskmgr"
        | "org.aero7.taskmanager"
        | "taskmgr" => "aero7-taskmgr".into(),
        "aero7-calc"
        | "aero7_calc"
        | "aero7-calculator"
        | "org.aero7.calc"
        | "org.aero7.calculator" => "aero7-calc".into(),
        _ => {
            // Handle reverse-DNS Aero7 namespace without broad substring collisions (e.g. `pavucontrol`, `libreoffice-calc`).
            if clean.starts_with("org.aero7.") || clean.starts_with("com.aero7.") {
                match last_seg {
                    "explorer" => return "aero7-explorer".into(),
                    "controlpanel" | "control-panel" => return "aero7-control-panel".into(),
                    "commandprompt" | "cmd" => return "aero7-cmd".into(),
                    "notepad" => return "aero7-notepad".into(),
                    "taskmgr" | "taskmanager" => return "aero7-taskmgr".into(),
                    "calc" | "calculator" => return "aero7-calc".into(),
                    _ => {}
                }
            }
            clean.to_string()
        }
    }
}

pub fn app_id_to_bin(app_id: &str) -> &str {
    match app_id {
        "aero7-explorer" => "aero7-explorer",
        "aero7-control-panel" => "aero7-control-panel",
        "aero7-cmd" => "aero7-cmd",
        "ptyxis" => "ptyxis",
        "aero7-notepad" => "aero7-notepad",
        "potplayer-linux" => "potplayer-linux",
        "aero7-taskmgr" => "aero7-taskmgr",
        "aero7-calc" => "aero7-calc",
        other => other,
    }
}

pub fn accent_for_app_id(app_id: &str) -> (f64, f64, f64) {
    match app_id {
        "aero7-explorer" => (0.94, 0.74, 0.22),
        "aero7-control-panel" => (0.18, 0.56, 0.86),
        "aero7-cmd" => (0.14, 0.18, 0.24),
        "ptyxis" => (0.18, 0.26, 0.36),
        "aero7-notepad" => (0.28, 0.68, 0.90),
        "potplayer-linux" => (0.96, 0.72, 0.16),
        "aero7-taskmgr" => (0.20, 0.66, 0.36),
        "aero7-calc" => (0.24, 0.52, 0.82),
        _ => (0.34, 0.64, 0.94),
    }
}

/// Parse up to `limit` recent local file paths from `~/.local/share/recently-used.xbel`.
#[allow(dead_code)]
pub fn load_recent_files(limit: usize) -> Vec<String> {
    let path = user_home_dir().join(".local/share/recently-used.xbel");
    let Ok(text) = std::fs::read_to_string(path) else {
        return Vec::new();
    };
    parse_recent_xbel(&text, limit)
}

/// Parse up to `limit` recent local file paths associated with `app_id` via `<bookmark:application>`.
pub fn load_recent_files_for_app(app_id: &str, limit: usize) -> Vec<String> {
    let path = user_home_dir().join(".local/share/recently-used.xbel");
    let Ok(text) = std::fs::read_to_string(path) else {
        return Vec::new();
    };
    parse_recent_xbel_for_app(&text, app_id, limit)
}

fn xbel_bookmark_matches_app(block: &str, app_id: &str) -> bool {
    let norm_target = normalize_app_id(app_id);
    if norm_target == "aero7-window" || app_id.trim().is_empty() {
        return true;
    }
    let short_target = norm_target
        .strip_prefix("aero7-")
        .unwrap_or(&norm_target);

    for seg in block.split("bookmark:application").skip(1) {
        let tag_end = seg.find('>').unwrap_or(seg.len());
        let attrs = &seg[..tag_end];
        for attr_key in ["name=\"", "exec=\""] {
            if let Some(after) = attrs.split(attr_key).nth(1) {
                if let Some((val, _)) = after.split_once('"') {
                    let first_tok = val
                        .split_whitespace()
                        .next()
                        .unwrap_or(val)
                        .trim_matches('\'')
                        .rsplit('/')
                        .next()
                        .unwrap_or(val)
                        .to_ascii_lowercase();
                    let val_low = val.trim().to_ascii_lowercase();
                    if normalize_app_id(&first_tok) == norm_target
                        || normalize_app_id(&val_low) == norm_target
                        || first_tok == norm_target
                        || val_low == norm_target
                        || (!short_target.is_empty()
                            && (first_tok == short_target || val_low == short_target))
                    {
                        return true;
                    }
                }
            }
        }
    }
    false
}

/// Parse `recently-used.xbel` filtering entries to bookmarks referencing `app_id` in `<bookmark:application>`.
pub fn parse_recent_xbel_for_app(xml: &str, app_id: &str, limit: usize) -> Vec<String> {
    if app_id.trim().is_empty() {
        return parse_recent_xbel(xml, limit);
    }
    let mut out = Vec::new();
    for raw_block in xml.split("<bookmark ").skip(1) {
        let block = raw_block
            .split_once("</bookmark>")
            .map(|(head, _)| head)
            .unwrap_or(raw_block);
        if !xbel_bookmark_matches_app(block, app_id) {
            continue;
        }
        if let Some(after_href) = block.split("href=\"file://").nth(1) {
            if let Some((uri, _)) = after_href.split_once('"') {
                let decoded = uri.replace("%20", " ");
                if !decoded.is_empty() && !out.contains(&decoded) {
                    out.push(decoded);
                    if out.len() >= limit {
                        break;
                    }
                }
            }
        }
    }
    out
}

pub fn parse_recent_xbel(xml: &str, limit: usize) -> Vec<String> {
    let mut out = Vec::new();
    for part in xml.split("href=\"file://").skip(1) {
        if let Some((uri, _)) = part.split_once('"') {
            let decoded = uri.replace("%20", " ");
            if !decoded.is_empty() && !out.contains(&decoded) {
                out.push(decoded);
                if out.len() >= limit {
                    break;
                }
            }
        }
    }
    out
}

#[cfg(test)]
mod tests {
    use super::*;

    fn sample_windows() -> Vec<LiveWindowInfo> {
        vec![
            LiveWindowInfo {
                key: AeroWindowKey::X11(101),
                app_id: "org.aero7.Explorer".into(),
                custom_icon_name: None,
                title: "Documents".into(),
                active: true,
                minimized: false,
                progress: TaskbarProgress {
                    kind: TaskbarProgressKind::Normal,
                    fraction: 0.65,
                },
                demands_attention: false,
                flash_intensity: 0.0,
                overlay_badge_count: 3,
                overlay_icon_name: None,
            },
            LiveWindowInfo {
                key: AeroWindowKey::X11(102),
                app_id: "org.aero7.Explorer".into(),
                custom_icon_name: None,
                title: "Pictures".into(),
                active: false,
                minimized: false,
                progress: TaskbarProgress::default(),
                demands_attention: true,
                flash_intensity: 0.88,
                overlay_badge_count: 0,
                overlay_icon_name: None,
            },
            LiveWindowInfo {
                key: AeroWindowKey::X11(201),
                app_id: "glxgears".into(),
                custom_icon_name: None,
                title: "glxgears".into(),
                active: false,
                minimized: false,
                progress: TaskbarProgress::default(),
                demands_attention: false,
                flash_intensity: 0.0,
                overlay_badge_count: 0,
                overlay_icon_name: None,
            },
        ]
    }

    #[test]
    fn test_combine_modes_group_and_split_correctly() {
        let sb = SuperbarState::new();
        let out = Size::from((2560, 1440));
        let wins = sample_windows();

        let mut s_always = AeroSettings::default();
        s_always.combine_mode = CombineMode::AlwaysCombine;
        let g_always = sb.compute_groups(out, &s_always, &wins, Point::from((0.0, 0.0)));
        let exp = g_always.iter().find(|g| g.app_id == "aero7-explorer").unwrap();
        assert_eq!(exp.window_count(), 2);
        assert!(exp.pinned);
        assert!(exp.active);
        assert!(exp.demands_attention);
        assert_eq!(exp.progress.kind, TaskbarProgressKind::Normal);

        let mut s_never = AeroSettings::default();
        s_never.combine_mode = CombineMode::NeverCombine;
        let g_never = sb.compute_groups(out, &s_never, &wins, Point::from((0.0, 0.0)));
        let exp_tiles: Vec<_> = g_never.iter().filter(|g| g.app_id == "aero7-explorer").collect();
        assert_eq!(exp_tiles.len(), 2);
        assert_eq!(exp_tiles[0].window_count(), 1);
        assert_eq!(exp_tiles[1].window_count(), 1);
    }

    #[test]
    fn test_drag_reorder_and_toggle_pin() {
        let mut sb = SuperbarState::new();
        let ids: Vec<String> = sb.pinned_apps.iter().map(|p| p.app_id.clone()).collect();
        assert_eq!(ids[0], "aero7-explorer");
        sb.reorder_group("aero7-explorer", 2, &ids);
        assert_eq!(sb.custom_order[2], "aero7-explorer");

        sb.toggle_pin("glxgears", "glxgears");
        assert!(sb.pinned_apps.iter().any(|p| p.app_id == "glxgears"));
        sb.toggle_pin("glxgears", "glxgears");
        assert!(!sb.pinned_apps.iter().any(|p| p.app_id == "glxgears"));
    }

    #[test]
    fn test_superbar_tray_hit_zones_and_top_dock() {
        let sb = SuperbarState::new();
        let out = Size::from((2560, 1440));
        let mut settings = AeroSettings::default();
        settings.taskbar_edge = TaskbarEdge::Top;
        settings.small_icons = true;
        let groups = sb.compute_groups(out, &settings, &[], Point::from((0.0, 0.0)));

        assert_eq!(sb.bar_rect(out, &settings).loc.y, 0);
        assert_eq!(sb.bar_rect(out, &settings).size.h, 38);
        assert_eq!(sb.work_area_y(out, &settings), (38, 1402));

        assert_eq!(sb.hit_test(Point::from((20.0, 18.0)), out, &settings, &groups), Some(SuperbarHit::StartOrb));
        assert_eq!(sb.hit_test(Point::from((2552.0, 18.0)), out, &settings, &groups), Some(SuperbarHit::ShowDesktop));
        assert_eq!(sb.hit_test(Point::from((2500.0, 18.0)), out, &settings, &groups), Some(SuperbarHit::TrayClock));
        assert_eq!(sb.hit_test(Point::from((2440.0, 18.0)), out, &settings, &groups), Some(SuperbarHit::TrayVolume));
        assert_eq!(sb.hit_test(Point::from((2410.0, 18.0)), out, &settings, &groups), Some(SuperbarHit::TrayNetwork));
        assert_eq!(sb.hit_test(Point::from((2380.0, 18.0)), out, &settings, &groups), Some(SuperbarHit::TrayPower));
        assert_eq!(sb.hit_test(Point::from((2350.0, 18.0)), out, &settings, &groups), Some(SuperbarHit::TrayChevron));
    }

    #[test]
    fn test_aero_peek_multi_window_bar_and_mpris_hit_test() {
        let sb = SuperbarState::new();
        let out = Size::from((2560, 1440));
        let settings = AeroSettings::default();
        let wins = sample_windows();
        let groups = sb.compute_groups(out, &settings, &wins, Point::from((0.0, 0.0)));
        let bar_rect = sb.bar_rect(out, &settings);
        let exp = groups.iter().find(|g| g.app_id == "aero7-explorer").unwrap();
        let peek = PeekBarLayout::compute(out, bar_rect, settings.taskbar_edge, exp, Point::from((0.0, 0.0)), true).unwrap();
        assert_eq!(peek.cards.len(), 2);

        let c0 = &peek.cards[0];
        assert_eq!(
            peek.hit_test(Point::from((c0.close_rect.loc.x as f64 + 4.0, c0.close_rect.loc.y as f64 + 4.0))),
            PeekBarHit::CloseWindow(AeroWindowKey::X11(101))
        );
        assert_eq!(
            peek.hovered_wireframe_target(Point::from((c0.thumb_rect.loc.x as f64 + 10.0, c0.thumb_rect.loc.y as f64 + 10.0))),
            Some(AeroWindowKey::X11(101))
        );
        let play = peek.mpris_play.unwrap();
        assert_eq!(
            peek.hit_test(Point::from((play.loc.x as f64 + 5.0, play.loc.y as f64 + 5.0))),
            PeekBarHit::MprisPlayPause
        );
    }

    #[test]
    fn test_jump_list_and_xbel_recent_parser() {
        let xml = r#"<xbel><bookmark href="file:///home/d/Documents/My%20Report.pdf"/><bookmark href="file:///home/d/Pictures/aero7.png"/></xbel>"#;
        let files = parse_recent_xbel(xml, 4);
        assert_eq!(files, vec!["/home/d/Documents/My Report.pdf", "/home/d/Pictures/aero7.png"]);

        let xbel_apps = r#"
<xbel>
  <bookmark href="file:///home/d/Notes/readme.txt">
    <info><metadata><bookmark:applications><bookmark:application name="aero7-notepad" exec="aero7-notepad %u"/></bookmark:applications></metadata></info>
  </bookmark>
  <bookmark href="file:///home/d/Videos/clip.mkv">
    <info><metadata><bookmark:applications><bookmark:application name="PotPlayer-Linux" exec="potplayer-linux %f"/></bookmark:applications></metadata></info>
  </bookmark>
</xbel>"#;
        assert_eq!(
            parse_recent_xbel_for_app(xbel_apps, "aero7-notepad", 4),
            vec!["/home/d/Notes/readme.txt"]
        );
        assert_eq!(
            parse_recent_xbel_for_app(xbel_apps, "potplayer-linux", 4),
            vec!["/home/d/Videos/clip.mkv"]
        );
        assert!(parse_recent_xbel_for_app(xbel_apps, "aero7-calc", 4).is_empty());

        let sb = SuperbarState::new();
        let out = Size::from((2560, 1440));
        let settings = AeroSettings::default();
        let groups = sb.compute_groups(out, &settings, &sample_windows(), Point::from((0.0, 0.0)));
        let exp = groups.iter().find(|g| g.app_id == "aero7-explorer").unwrap();
        let jl = TaskbarPopupMenu::open_jump_list(exp, out, &settings, &files);
        assert!(jl.is_jump_list);
        assert!(jl.items.iter().any(|it| it.action == Some(TaskbarMenuAction::OpenRecentFile("/home/d/Documents/My Report.pdf".into()))));
        assert!(jl.items.iter().any(|it| it.action == Some(TaskbarMenuAction::JumpTogglePin("aero7-explorer".into()))));
        assert!(jl.items.iter().any(|it| it.action == Some(TaskbarMenuAction::JumpCloseAll("aero7-explorer".into()))));
    }

    #[test]
    fn test_auto_hide_reveal_and_hide() {
        let mut sb = SuperbarState::new();
        let out = Size::from((2560, 1440));
        let mut settings = AeroSettings::default();
        settings.auto_hide_taskbar = true;

        // Pointer in middle of screen -> slides away
        for _ in 0..15 {
            sb.step_auto_hide(&settings, Point::from((500.0, 500.0)), out, false, 20.0);
        }
        assert!(sb.auto_hide_progress < 0.05);
        assert!(sb.bar_rect(out, &settings).loc.y >= 1436);

        // Pointer hits bottom 2px trigger strip -> slides back up!
        for _ in 0..15 {
            sb.step_auto_hide(&settings, Point::from((500.0, 1439.0)), out, false, 20.0);
        }
        assert!(sb.auto_hide_progress > 0.95);
        assert_eq!(sb.bar_rect(out, &settings).loc.y, 1390);
    }

    #[test]
    fn test_taskbar_context_menu_items_and_hit_actions() {
        let mut settings = AeroSettings::default();
        settings.taskbar_locked = true;
        settings.small_icons = false;
        let out = Size::from((2560, 1440));
        let menu = TaskbarPopupMenu::open_taskbar_context(Point::from((800.0, 1410.0)), out, &settings);
        assert!(!menu.is_jump_list);
        assert_eq!(menu.items.len(), 11);
        assert_eq!(
            menu.hit_action(Point::from((menu.rect.loc.x as f64 + 40.0, menu.rect.loc.y as f64 + 14.0))),
            Some(TaskbarMenuAction::CascadeWindows)
        );
        assert!(menu.items.iter().any(|i| i.action == Some(TaskbarMenuAction::ToggleLockTaskbar) && i.checked));
        assert!(menu.items.iter().any(|i| i.action == Some(TaskbarMenuAction::ToggleDockEdge)));
    }

    #[test]
    fn test_combine_when_full_threshold_and_app_id_normalization() {
        assert_eq!(normalize_app_id("org.aero7.Explorer"), "aero7-explorer");
        assert_eq!(normalize_app_id("org.aero7.ControlPanel"), "aero7-control-panel");
        assert_eq!(normalize_app_id("org.aero7.CommandPrompt"), "aero7-cmd");
        assert_eq!(normalize_app_id("aero7-cmd"), "aero7-cmd");
        assert_eq!(app_id_to_bin("aero7-cmd"), "aero7-cmd");
        assert!(default_pinned_apps().iter().any(|p| p.app_id == "aero7-cmd" && p.bin_name == "aero7-cmd"));
        assert_eq!(normalize_app_id("org.gnome.Ptyxis"), "ptyxis");
        assert_eq!(normalize_app_id("PotPlayer-Linux"), "potplayer-linux");
        assert_eq!(normalize_app_id(""), "aero7-window");
        // Non-collision checks: third-party apps containing "control" / "calc" / "terminal" must NOT collide!
        assert_eq!(normalize_app_id("pavucontrol"), "pavucontrol");
        assert_eq!(normalize_app_id("gnome-control-center"), "gnome-control-center");
        assert_eq!(normalize_app_id("libreoffice-calc"), "libreoffice-calc");
        assert_eq!(normalize_app_id("alacritty-terminal"), "alacritty-terminal");

        let sb = SuperbarState::new();
        let mut s = AeroSettings::default();
        s.combine_mode = CombineMode::CombineWhenFull;
        // Narrow 640px display forces CombineWhenFull to combine Explorer windows
        let groups = sb.compute_groups(Size::from((640, 480)), &s, &sample_windows(), Point::from((0.0, 0.0)));
        let exp = groups.iter().find(|g| g.app_id == "aero7-explorer").unwrap();
        assert_eq!(exp.window_count(), 2);
    }

    #[test]
    fn test_progress_variants_and_empty_xbel() {
        assert!(parse_recent_xbel("<xbel></xbel>", 4).is_empty());
        let p_paused = TaskbarProgress { kind: TaskbarProgressKind::Paused, fraction: 0.4 };
        let p_err = TaskbarProgress { kind: TaskbarProgressKind::Error, fraction: 0.9 };
        assert_ne!(p_paused, p_err);
    }

    #[test]
    fn test_4edge_taskbar_hottrack_and_gt6_compact_peek_list() {
        let mut sb = SuperbarState::new();
        let out = Size::from((2560, 1440));
        let mut s = AeroSettings::default();
        s.taskbar_edge = TaskbarEdge::Left;
        let bl = sb.bar_rect(out, &s);
        assert_eq!(bl.loc.x, 0);
        assert_eq!(bl.size.h, 1440);
        assert_eq!(bl.size.w, 68);
        let wa = sb.work_area_rect(out, &s);
        assert_eq!(wa.loc.x, 68);

        s.taskbar_edge = TaskbarEdge::Bottom;
        s.taskbar_rows = 2;
        assert_eq!(s.effective_taskbar_height(), 94);
        s.taskbar_rows = 1;

        // 7 open Explorer windows triggers Win7 >6 compact vertical text list fallback (TB2-17)
        let seven_wins: Vec<LiveWindowInfo> = (1..=7)
            .map(|i| LiveWindowInfo {
                key: AeroWindowKey::X11(100 + i),
                app_id: "aero7-explorer".into(),
                custom_icon_name: None,
                title: format!("Folder {i}"),
                active: i == 1,
                minimized: false,
                progress: TaskbarProgress::default(),
                demands_attention: false,
                flash_intensity: 0.0,
                overlay_badge_count: 0,
                overlay_icon_name: None,
            })
            .collect();
        let groups = sb.compute_groups(out, &s, &seven_wins, Point::from((80.0, 1410.0)));
        let exp = groups.iter().find(|g| g.app_id == "aero7-explorer").unwrap();
        let peek = PeekBarLayout::compute(out, sb.bar_rect(out, &s), s.taskbar_edge, exp, Point::from((80.0, 1300.0)), false).unwrap();
        assert!(peek.compact_list);
        assert_eq!(peek.cards.len(), 7);

        // Smooth 225ms in / 500ms out tile hover state machine (stepped at 56.25ms x2 = 112.5ms)
        assert!(sb.step_tile_hovers(&groups, 56.25));
        assert!(sb.step_tile_hovers(&groups, 56.25));
        let alpha_mid = sb.tile_hover_alpha.get("aero7-explorer").copied().unwrap_or(0.0);
        assert!(alpha_mid > 0.45 && alpha_mid < 0.55);
    }

    #[test]
    fn test_show_desktop_500ms_hover_dwell_activates_and_cancels_peek() {
        let mut sb = SuperbarState::new();
        let t0 = Instant::now();
        assert!(!sb.show_desktop_peek_active);
        // Hovering starts dwell timer; < 500ms does NOT activate Peek yet
        assert!(!sb.step_show_desktop_peek(true, t0));
        assert!(sb.show_desktop_hover_since.is_some());
        assert!(!sb.step_show_desktop_peek(true, t0 + Duration::from_millis(450)));
        assert!(!sb.show_desktop_peek_active);
        // At >= 500ms dwell -> activates Aero Peek wireframe!
        assert!(sb.step_show_desktop_peek(true, t0 + Duration::from_millis(505)));
        assert!(sb.show_desktop_peek_active);
        // Staying hovered stays stable (no redundant dirty)
        assert!(!sb.step_show_desktop_peek(true, t0 + Duration::from_millis(900)));
        // Moving off cancels Peek immediately!
        assert!(sb.step_show_desktop_peek(false, t0 + Duration::from_millis(950)));
        assert!(!sb.show_desktop_peek_active);
        assert!(sb.show_desktop_hover_since.is_none());
    }

    #[test]
    fn test_auto_hide_stays_revealed_on_demands_attention_or_hover_group() {
        let mut sb = SuperbarState::new();
        let mut s = AeroSettings::default();
        s.auto_hide_taskbar = true;
        let out = Size::from((2560, 1440));
        let away = Point::from((500.0, 500.0));
        // Hide completely first
        for _ in 0..8 {
            sb.step_auto_hide(&s, away, out, false, 40.0);
        }
        assert!(!sb.auto_hide_revealed);
        assert!(sb.auto_hide_progress < 0.05);
        // keep_open=true (e.g. demands_attention / hovered_group / flyout) un-hides taskbar cleanly!
        for _ in 0..8 {
            sb.step_auto_hide(&s, away, out, true, 40.0);
        }
        assert!(sb.auto_hide_revealed);
        assert!(sb.auto_hide_progress > 0.95);
    }

    #[test]
    fn test_taskbar_and_jumplist_pins_json_persistence_and_toggle_hit() {
        let tmp = std::env::temp_dir().join(format!(
            "aero7_tb_pins_test_{}.json",
            std::process::id()
        ));
        let _ = std::fs::remove_file(&tmp);
        let pinned_apps = vec![
            PinnedApp {
                app_id: "aero7-explorer".into(),
                label: "Windows Explorer".into(),
                bin_name: "aero7-explorer".into(),
                extra_args: Vec::new(),
                accent_rgb: (0.95, 0.78, 0.25),
            },
            PinnedApp {
                app_id: "aero7-notepad".into(),
                label: "Notepad".into(),
                bin_name: "aero7-notepad".into(),
                extra_args: Vec::new(),
                accent_rgb: (0.28, 0.66, 0.95),
            },
        ];
        let custom_order = vec!["aero7-notepad".to_string(), "aero7-explorer".to_string()];
        let mut jl_pins: HashMap<String, Vec<String>> = HashMap::new();
        jl_pins.insert(
            "aero7-notepad".into(),
            vec!["/home/d/Documents/Roadmap.txt".into()],
        );
        assert!(save_taskbar_pins_to_path(&tmp, &pinned_apps, &custom_order, &jl_pins).is_ok());
        let (loaded_apps, loaded_order, loaded_jl) = load_taskbar_pins_from_path(&tmp).unwrap();
        assert_eq!(loaded_apps.len(), 2);
        assert_eq!(loaded_apps[1].app_id, "aero7-notepad");
        assert_eq!(loaded_order, custom_order);
        assert_eq!(
            loaded_jl.get("aero7-notepad"),
            Some(&vec!["/home/d/Documents/Roadmap.txt".to_string()])
        );
        let _ = std::fs::remove_file(&tmp);
        let _ = taskbar_pins_storage_path();

        // Jump List renders Pinned section before Recent and right-edge click triggers ToggleJumpListPin!
        let sb = SuperbarState::new();
        let out = Size::from((2560, 1440));
        let settings = AeroSettings::default();
        let groups = sb.compute_groups(out, &settings, &[], Point::from((0.0, 0.0)));
        let np = groups.iter().find(|g| g.app_id == "aero7-notepad").unwrap();
        let pinned = vec!["/home/d/Pinned.txt".to_string()];
        let recent = vec!["/home/d/Pinned.txt".to_string(), "/home/d/Recent.txt".to_string()];
        let menu = TaskbarPopupMenu::open_jump_list_with_pins(np, out, &settings, &pinned, &recent);
        assert!(menu.items.iter().any(|it| it.is_header && it.label == "Pinned"));
        let pinned_row_idx = menu
            .items
            .iter()
            .position(|it| it.action == Some(TaskbarMenuAction::OpenRecentFile("/home/d/Pinned.txt".into())))
            .unwrap();
        // Deduplicated: Pinned.txt does not appear a second time under Recent
        assert_eq!(
            menu.items
                .iter()
                .filter(|it| it.action == Some(TaskbarMenuAction::OpenRecentFile("/home/d/Pinned.txt".into())))
                .count(),
            1
        );
        let row_y = menu.rect.loc.y + TaskbarPopupMenu::PAD_Y + (pinned_row_idx as i32) * TaskbarPopupMenu::ROW_H + 10;
        // Clicking left text opens the file
        assert_eq!(
            menu.hit_action(Point::from(((menu.rect.loc.x + 40) as f64, row_y as f64))),
            Some(TaskbarMenuAction::OpenRecentFile("/home/d/Pinned.txt".into()))
        );
        // Clicking right pin icon toggles Jump List pin!
        assert_eq!(
            menu.hit_action(Point::from(((menu.rect.loc.x + menu.rect.size.w - 16) as f64, row_y as f64))),
            Some(TaskbarMenuAction::ToggleJumpListPin {
                app_id: "aero7-notepad".into(),
                path: "/home/d/Pinned.txt".into(),
            })
        );
    }

    #[test]
    fn test_peek_close_hover_preserves_wireframe_and_380ms_dwell() {
        let mut sb = SuperbarState::new();
        let out = Size::from((2560, 1440));
        let s = AeroSettings::default();
        let k1 = AeroWindowKey::X11(501);
        let wins = vec![LiveWindowInfo {
            key: k1.clone(),
            app_id: "aero7-notepad".into(),
            custom_icon_name: None,
            title: "Doc.txt".into(),
            active: true,
            minimized: false,
            progress: TaskbarProgress::default(),
            demands_attention: false,
            flash_intensity: 0.0,
            overlay_badge_count: 0,
            overlay_icon_name: None,
        }];
        let groups = sb.compute_groups(out, &s, &wins, Point::from((0.0, 0.0)));
        let grp = groups.iter().find(|g| g.app_id == "aero7-notepad").unwrap();
        let peek = PeekBarLayout::compute(out, sb.bar_rect(out, &s), s.taskbar_edge, grp, Point::from((0.0, 0.0)), false).unwrap();
        let card = &peek.cards[0];
        let close_center = Point::from((
            (card.close_rect.loc.x + card.close_rect.size.w / 2) as f64,
            (card.close_rect.loc.y + card.close_rect.size.h / 2) as f64,
        ));
        assert_eq!(peek.hit_test(close_center), PeekBarHit::CloseWindow(k1.clone()));
        // Hovering close button MUST preserve wireframe target (zero flicker)!
        assert_eq!(peek.hovered_wireframe_target(close_center), Some(k1.clone()));

        // 380ms hover dwell before activating single-window Peek wireframe
        let t0 = Instant::now();
        assert!(!sb.step_peek_card_dwell(Some(k1.clone()), t0));
        assert!(sb.peek_wireframe_window.is_none());
        assert!(!sb.step_peek_card_dwell(Some(k1.clone()), t0 + Duration::from_millis(300)));
        assert!(sb.peek_wireframe_window.is_none());
        assert!(sb.step_peek_card_dwell(Some(k1.clone()), t0 + Duration::from_millis(390)));
        assert_eq!(sb.peek_wireframe_window, Some(k1.clone()));
        // Moving off clears immediately
        assert!(sb.step_peek_card_dwell(None, t0 + Duration::from_millis(420)));
        assert!(sb.peek_wireframe_window.is_none());
    }

    #[test]
    fn test_custom_icon_name_never_splits_pinned_aero7_cmd_slot() {
        let sb = SuperbarState::new();
        let out = Size::from((2560, 1440));
        let s = AeroSettings::default();
        let wins = vec![LiveWindowInfo {
            key: AeroWindowKey::X11(701),
            app_id: "org.aero7.CommandPrompt".into(),
            custom_icon_name: Some("utilities-terminal".into()),
            title: "命令提示符 - d@gallery:~".into(),
            active: true,
            minimized: false,
            progress: TaskbarProgress::default(),
            demands_attention: false,
            flash_intensity: 0.0,
            overlay_badge_count: 0,
            overlay_icon_name: None,
        }];
        let groups = sb.compute_groups(out, &s, &wins, Point::from((0.0, 0.0)));
        assert_eq!(groups.len(), sb.pinned_apps.len(), "running aero7-cmd must merge into pinned slot");
        let cmd_grp = groups.iter().find(|g| g.app_id == "aero7-cmd").unwrap();
        assert!(cmd_grp.is_running());
        assert!(cmd_grp.active);
        assert_eq!(cmd_grp.custom_icon_name.as_deref(), Some("utilities-terminal"));
    }
}
