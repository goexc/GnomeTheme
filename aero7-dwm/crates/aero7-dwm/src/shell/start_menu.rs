//! Track B2 — Complete 2-Column Win7 Start Menu:
//! - Cached XDG `.desktop` scanner (`/usr/share/applications` + `~/.local/share/applications`)
//! - 5-language live interactive search box (matches `.desktop` apps + Control Panel + direct command)
//! - Collapsible `All Programs` (`所有程序`) category tree with Back bar
//! - 73px Win7 double-crystal user avatar frame (loads `~/.face` PNG if present)
//! - Split Shutdown button + popup (`Lock`, `Log off`, `Restart`, `Shut down`, `Exit DWM`)

use std::{
    collections::BTreeMap,
    fs,
    path::{Path, PathBuf},
};

use smithay::{
    backend::renderer::element::memory::MemoryRenderBuffer,
    utils::{Logical, Point, Rectangle, Size},
};

use crate::shell::{
    cairo_util::{
        draw_circle, draw_glass_text, draw_pango_aligned, draw_pango_text,
        load_scaled_argb32_image, path_rounded_rect, render_to_memory_buffer,
    },
    i18n::{Lang, t},
    settings::{TaskbarEdge, resolve_bin_command, user_home_dir},
};

pub const START_MENU_W: i32 = 446;
pub const START_MENU_H: i32 = 560;
pub const SHUTDOWN_POPUP_W: i32 = 178;
pub const SHUTDOWN_POPUP_ROW_H: i32 = 28;

#[derive(Debug, Clone)]
pub struct StartMenuItemSpec {
    pub label_key: &'static str,
    pub subtitle_key: &'static str,
    pub accent_rgb: (f64, f64, f64),
    pub bin_name: &'static str,
    pub extra_args: &'static [&'static str],
}

impl StartMenuItemSpec {
    pub fn resolved_argv(&self) -> Vec<String> {
        let mut argv = vec![resolve_bin_command(self.bin_name)];
        for a in self.extra_args {
            argv.push((*a).to_string());
        }
        argv
    }
}

pub const START_MENU_ITEMS: &[StartMenuItemSpec] = &[
    StartMenuItemSpec {
        label_key: "start.item.explorer",
        subtitle_key: "start.item.explorer_sub",
        accent_rgb: (0.92, 0.72, 0.22),
        bin_name: "aero7-explorer",
        extra_args: &[],
    },
    StartMenuItemSpec {
        label_key: "start.item.controlpanel",
        subtitle_key: "start.item.controlpanel_sub",
        accent_rgb: (0.16, 0.56, 0.84),
        bin_name: "aero7-control-panel",
        extra_args: &[],
    },
    StartMenuItemSpec {
        label_key: "start.item.terminal",
        subtitle_key: "start.item.terminal_sub",
        accent_rgb: (0.16, 0.22, 0.30),
        bin_name: "ptyxis",
        extra_args: &["--standalone"],
    },
    StartMenuItemSpec {
        label_key: "start.item.notepad",
        subtitle_key: "start.item.notepad_sub",
        accent_rgb: (0.28, 0.62, 0.88),
        bin_name: "aero7-notepad",
        extra_args: &[],
    },
    StartMenuItemSpec {
        label_key: "start.item.calc",
        subtitle_key: "start.item.calc_sub",
        accent_rgb: (0.22, 0.50, 0.78),
        bin_name: "aero7-calc",
        extra_args: &[],
    },
    StartMenuItemSpec {
        label_key: "start.item.taskmgr",
        subtitle_key: "start.item.taskmgr_sub",
        accent_rgb: (0.20, 0.64, 0.34),
        bin_name: "aero7-taskmgr",
        extra_args: &[],
    },
    StartMenuItemSpec {
        label_key: "start.item.potplayer",
        subtitle_key: "start.item.potplayer_sub",
        accent_rgb: (0.94, 0.68, 0.14),
        bin_name: "potplayer-linux",
        extra_args: &[],
    },
    StartMenuItemSpec {
        label_key: "start.item.dwm_demo",
        subtitle_key: "start.item.dwm_demo_sub",
        accent_rgb: (0.16, 0.48, 0.86),
        bin_name: "aero7-dwm-demo",
        extra_args: &[],
    },
];

pub const START_MENU_PLACES: &[&str] = &[
    "place.home",
    "place.documents",
    "place.pictures",
    "place.music",
    "place.computer",
    "place.controlpanel",
    "place.devices",
    "place.about_dwm",
];

pub fn resolve_place_command(place_idx: usize) -> Option<Vec<String>> {
    let explorer = resolve_bin_command("aero7-explorer");
    let cp = resolve_bin_command("aero7-control-panel");
    let home = user_home_dir();
    match place_idx {
        0 => Some(vec![explorer, home.to_string_lossy().into_owned()]),
        1 => Some(vec![explorer, home.join("Documents").to_string_lossy().into_owned()]),
        2 => Some(vec![explorer, home.join("Pictures").to_string_lossy().into_owned()]),
        3 => Some(vec![explorer, home.join("Music").to_string_lossy().into_owned()]),
        4 => Some(vec![explorer, "/".into()]),
        5 => Some(vec![cp]),
        6 => Some(vec![cp, "--page".into(), "hardware".into()]),
        _ => None,
    }
}

/// Parsed XDG `.desktop` application entry.
#[derive(Debug, Clone, PartialEq)]
pub struct DesktopAppEntry {
    pub id: String,
    pub name_default: String,
    pub name_zh_cn: Option<String>,
    pub name_zh_tw: Option<String>,
    pub name_ja: Option<String>,
    pub name_ko: Option<String>,
    pub comment: String,
    pub exec_argv: Vec<String>,
    pub category_key: &'static str,
    pub keywords: String,
    pub accent_rgb: (f64, f64, f64),
}

impl DesktopAppEntry {
    pub fn localized_name(&self, lang: Lang) -> &str {
        match lang {
            Lang::ZhCn => self.name_zh_cn.as_deref().unwrap_or(&self.name_default),
            Lang::ZhTw => self
                .name_zh_tw
                .as_deref()
                .or(self.name_zh_cn.as_deref())
                .unwrap_or(&self.name_default),
            Lang::Ja => self.name_ja.as_deref().unwrap_or(&self.name_default),
            Lang::Ko => self.name_ko.as_deref().unwrap_or(&self.name_default),
            Lang::En => &self.name_default,
        }
    }
}

/// Power split-menu actions in the bottom-right corner of the Win7 Start Menu.
#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub enum PowerMenuAction {
    Lock,
    LogOff,
    Restart,
    ShutDown,
    ExitDwm,
}

pub const POWER_MENU_ITEMS: &[(PowerMenuAction, &str)] = &[
    (PowerMenuAction::Lock, "start.power.lock"),
    (PowerMenuAction::LogOff, "start.power.logoff"),
    (PowerMenuAction::Restart, "start.power.restart"),
    (PowerMenuAction::ShutDown, "start.power.shutdown"),
    (PowerMenuAction::ExitDwm, "start.power.exit_dwm"),
];

/// Displayable row inside the Start Menu left white panel (Pinned / Search / All Programs).
#[derive(Debug, Clone, PartialEq)]
pub enum LeftListRow {
    PinnedApp(usize),
    SearchResult {
        label: String,
        subtitle: String,
        argv: Vec<String>,
        accent_rgb: (f64, f64, f64),
    },
    CategoryHeader {
        cat_key: &'static str,
        count: usize,
        expanded: bool,
    },
    CategoryApp {
        label: String,
        argv: Vec<String>,
        accent_rgb: (f64, f64, f64),
    },
}

#[derive(Debug, Clone, PartialEq)]
pub enum StartMenuHit {
    LeftRow(usize),
    ToggleAllPrograms,
    SearchBox,
    ClearSearch,
    PlaceIndex(usize),
    ShutdownPrimary,
    ShutdownArrow,
    PowerSubAction(PowerMenuAction),
    InsideMenu,
    Outside,
}

/// Mutable Start Menu state owned by `ShellState`.
pub struct StartMenuState {
    pub open: bool,
    pub all_programs_mode: bool,
    pub expanded_category: Option<&'static str>,
    pub search_query: String,
    pub selected_idx: usize,
    pub shutdown_popup_open: bool,
    pub apps_scanned: bool,
    pub desktop_apps: Vec<DesktopAppEntry>,
    pub user_display_name: String,
    pub avatar_cache: Option<(i32, i32, Vec<u8>)>,
    pub avatar_checked: bool,
}

impl StartMenuState {
    pub fn new() -> Self {
        let user_display_name = std::env::var("USER")
            .or_else(|_| std::env::var("LOGNAME"))
            .unwrap_or_else(|_| "User".to_string());
        Self {
            open: false,
            all_programs_mode: false,
            expanded_category: None,
            search_query: String::new(),
            selected_idx: 0,
            shutdown_popup_open: false,
            apps_scanned: false,
            desktop_apps: Vec::new(),
            user_display_name,
            avatar_cache: None,
            avatar_checked: false,
        }
    }

    pub fn ensure_scanned(&mut self) {
        if !self.apps_scanned {
            self.desktop_apps = scan_system_desktop_apps();
            self.apps_scanned = true;
        }
        if !self.avatar_checked {
            self.avatar_checked = true;
            let candidates = [
                user_home_dir().join(".face"),
                user_home_dir().join(".local/share/aero7-glass/avatar.png"),
            ];
            for path in &candidates {
                if let Some(img) = load_scaled_argb32_image(path, 60, 60) {
                    self.avatar_cache = Some(img);
                    break;
                }
            }
        }
    }

    pub fn open_menu(&mut self) {
        self.ensure_scanned();
        self.open = true;
        self.shutdown_popup_open = false;
        self.selected_idx = 0;
    }

    pub fn close_menu(&mut self) {
        self.open = false;
        self.shutdown_popup_open = false;
        self.all_programs_mode = false;
        self.search_query.clear();
        self.selected_idx = 0;
    }

    pub fn push_search_char(&mut self, ch: char) {
        self.ensure_scanned();
        if self.search_query.chars().count() < 48 {
            self.search_query.push(ch);
            self.all_programs_mode = false;
            self.selected_idx = 0;
        }
    }

    pub fn backspace_search(&mut self) {
        self.search_query.pop();
        self.selected_idx = 0;
    }

    /// Build the visible left-pane rows for the current mode (Pinned / Live Search / All Programs).
    pub fn build_left_rows(&self, lang: Lang) -> Vec<LeftListRow> {
        let q = self.search_query.trim().to_ascii_lowercase();
        if !q.is_empty() {
            let mut rows = Vec::new();
            // 1. Match built-in Aero7 core items first
            for item in START_MENU_ITEMS {
                let lbl = t(lang, item.label_key);
                let sub = t(lang, item.subtitle_key);
                if lbl.to_ascii_lowercase().contains(&q)
                    || sub.to_ascii_lowercase().contains(&q)
                    || item.bin_name.to_ascii_lowercase().contains(&q)
                {
                    rows.push(LeftListRow::SearchResult {
                        label: lbl.to_string(),
                        subtitle: sub.to_string(),
                        argv: item.resolved_argv(),
                        accent_rgb: item.accent_rgb,
                    });
                }
            }
            // 2. Match scanned XDG `.desktop` apps
            for app in &self.desktop_apps {
                if rows.len() >= 9 {
                    break;
                }
                let loc = app.localized_name(lang);
                let hay = format!(
                    "{} {} {} {} {}",
                    loc, app.name_default, app.comment, app.keywords, app.id
                )
                .to_ascii_lowercase();
                if hay.contains(&q) {
                    let dup = rows.iter().any(|r| match r {
                        LeftListRow::SearchResult { label, .. } => label == loc,
                        _ => false,
                    });
                    if !dup {
                        rows.push(LeftListRow::SearchResult {
                            label: loc.to_string(),
                            subtitle: if app.comment.is_empty() {
                                app.id.clone()
                            } else {
                                app.comment.clone()
                            },
                            argv: app.exec_argv.clone(),
                            accent_rgb: app.accent_rgb,
                        });
                    }
                }
            }
            // 3. Direct command execution fallback
            if rows.len() < 9 {
                let parts: Vec<String> = self
                    .search_query
                    .split_whitespace()
                    .map(|s| s.to_string())
                    .collect();
                if !parts.is_empty() {
                    rows.push(LeftListRow::SearchResult {
                        label: format!("{}: {}", t(lang, "start.run_command"), self.search_query.trim()),
                        subtitle: parts[0].clone(),
                        argv: parts,
                        accent_rgb: (0.24, 0.42, 0.64),
                    });
                }
            }
            return rows;
        }

        if self.all_programs_mode {
            let mut by_cat: BTreeMap<&'static str, Vec<&DesktopAppEntry>> = BTreeMap::new();
            for app in &self.desktop_apps {
                by_cat.entry(app.category_key).or_default().push(app);
            }
            let cat_order = [
                "start.cat.accessories",
                "start.cat.internet",
                "start.cat.system",
                "start.cat.office",
                "start.cat.graphics",
                "start.cat.media",
                "start.cat.development",
                "start.cat.other",
            ];
            let mut rows = Vec::new();
            for cat in cat_order {
                let Some(apps) = by_cat.get(cat) else { continue };
                let expanded = self.expanded_category == Some(cat);
                rows.push(LeftListRow::CategoryHeader {
                    cat_key: cat,
                    count: apps.len(),
                    expanded,
                });
                if expanded {
                    for app in apps.iter().take(6) {
                        rows.push(LeftListRow::CategoryApp {
                            label: app.localized_name(lang).to_string(),
                            argv: app.exec_argv.clone(),
                            accent_rgb: app.accent_rgb,
                        });
                    }
                }
                if rows.len() >= 12 {
                    break;
                }
            }
            return rows;
        }

        (0..START_MENU_ITEMS.len()).map(LeftListRow::PinnedApp).collect()
    }

    pub fn move_selection(&mut self, delta: isize, lang: Lang) {
        let len = self.build_left_rows(lang).len();
        if len == 0 {
            self.selected_idx = 0;
            return;
        }
        let n = len as isize;
        self.selected_idx = (((self.selected_idx as isize + delta) % n + n) % n) as usize;
    }

    /// Resolve launch command (or toggle category) for the selected or clicked left-column row.
    pub fn activate_left_row(&mut self, idx: usize, lang: Lang) -> Option<Vec<String>> {
        let rows = self.build_left_rows(lang);
        let row = rows.get(idx)?;
        match row {
            LeftListRow::PinnedApp(pi) => {
                self.close_menu();
                START_MENU_ITEMS.get(*pi).map(|s| s.resolved_argv())
            }
            LeftListRow::SearchResult { argv, .. } | LeftListRow::CategoryApp { argv, .. } => {
                let out = argv.clone();
                self.close_menu();
                Some(out)
            }
            LeftListRow::CategoryHeader { cat_key, .. } => {
                if self.expanded_category == Some(*cat_key) {
                    self.expanded_category = None;
                } else {
                    self.expanded_category = Some(*cat_key);
                }
                None
            }
        }
    }
}

pub fn start_menu_rect(
    out_size: Size<i32, Logical>,
    bar_h: i32,
    edge: TaskbarEdge,
) -> Rectangle<i32, Logical> {
    let y = match edge {
        TaskbarEdge::Bottom => (out_size.h - bar_h - START_MENU_H).max(16),
        TaskbarEdge::Top => (bar_h + 2).min((out_size.h - START_MENU_H - 16).max(16)),
    };
    Rectangle::new(Point::from((2, y)), Size::from((START_MENU_W, START_MENU_H)))
}

pub fn shutdown_popup_rect(menu_rect: Rectangle<i32, Logical>) -> Rectangle<i32, Logical> {
    let h = 12 + (POWER_MENU_ITEMS.len() as i32) * SHUTDOWN_POPUP_ROW_H;
    Rectangle::new(
        Point::from((
            menu_rect.loc.x + menu_rect.size.w - 4,
            menu_rect.loc.y + menu_rect.size.h - h - 10,
        )),
        Size::from((SHUTDOWN_POPUP_W, h)),
    )
}

pub fn hit_test_start_menu(
    pt: Point<f64, Logical>,
    out_size: Size<i32, Logical>,
    bar_h: i32,
    edge: TaskbarEdge,
    menu: &StartMenuState,
    lang: Lang,
) -> StartMenuHit {
    let r = start_menu_rect(out_size, bar_h, edge);
    let p = Point::from((pt.x.floor() as i32, pt.y.floor() as i32));

    if menu.shutdown_popup_open {
        let sp = shutdown_popup_rect(r);
        if sp.contains(p) {
            let rel_y = p.y - sp.loc.y - 6;
            if rel_y >= 0 {
                let idx = (rel_y / SHUTDOWN_POPUP_ROW_H) as usize;
                if let Some((act, _)) = POWER_MENU_ITEMS.get(idx) {
                    return StartMenuHit::PowerSubAction(*act);
                }
            }
            return StartMenuHit::InsideMenu;
        }
    }

    if !r.contains(p) {
        return StartMenuHit::Outside;
    }
    let lx = p.x - r.loc.x;
    let ly = p.y - r.loc.y;

    let rows = menu.build_left_rows(lang);
    let compact_rows = !menu.search_query.trim().is_empty() || menu.all_programs_mode;
    let row_h = if compact_rows { 36 } else { 52 };

    // Left white list region: x=14..262, y=14..456
    if (14..=262).contains(&lx) && (14..=456).contains(&ly) {
        let idx = ((ly - 14) / row_h) as usize;
        if idx < rows.len() {
            return StartMenuHit::LeftRow(idx);
        }
    }
    // All Programs / Back toggle bar: x=14..262, y=460..492
    if (14..=262).contains(&lx) && (460..=492).contains(&ly) {
        return StartMenuHit::ToggleAllPrograms;
    }
    // Search input box: x=14..262, y=506..540
    if (14..=262).contains(&lx) && (506..=540).contains(&ly) {
        if !menu.search_query.is_empty() && lx >= 236 {
            return StartMenuHit::ClearSearch;
        }
        return StartMenuHit::SearchBox;
    }
    // Right translucent Places column: x=278..434, y=108..412
    if (278..=434).contains(&lx) && (108..=412).contains(&ly) {
        let idx = ((ly - 108) / 38) as usize;
        if idx < START_MENU_PLACES.len() {
            return StartMenuHit::PlaceIndex(idx);
        }
    }
    // Split Shutdown button: primary [282..398], split chevron [399..434]
    if (282..=398).contains(&lx) && (506..=540).contains(&ly) {
        return StartMenuHit::ShutdownPrimary;
    }
    if (399..=434).contains(&lx) && (506..=540).contains(&ly) {
        return StartMenuHit::ShutdownArrow;
    }
    StartMenuHit::InsideMenu
}

/// Cached Cairo renderer for the Win7 Start Menu & Split Power Popup.
pub struct StartMenuRenderer {
    last_sig: String,
    menu_buf: Option<MemoryRenderBuffer>,
    last_power_sig: String,
    power_buf: Option<MemoryRenderBuffer>,
}

impl StartMenuRenderer {
    pub fn new() -> Self {
        Self {
            last_sig: String::new(),
            menu_buf: None,
            last_power_sig: String::new(),
            power_buf: None,
        }
    }

    pub fn render_menu(
        &mut self,
        menu: &StartMenuState,
        hovered_row: Option<usize>,
        hovered_place: Option<usize>,
        lang: Lang,
    ) -> Option<&MemoryRenderBuffer> {
        let sig = format!(
            "{:?}|{:?}|{}|{}|{:?}|{}|{}|{}",
            hovered_row,
            hovered_place,
            lang.code(),
            menu.all_programs_mode as u8,
            menu.expanded_category,
            menu.search_query,
            menu.selected_idx,
            menu.shutdown_popup_open as u8
        );
        if sig == self.last_sig && self.menu_buf.is_some() {
            return self.menu_buf.as_ref();
        }
        let rows = menu.build_left_rows(lang);
        let compact = !menu.search_query.trim().is_empty() || menu.all_programs_mode;
        let row_h = if compact { 36.0 } else { 52.0 };

        self.menu_buf = render_to_memory_buffer(START_MENU_W, START_MENU_H, |f, cr| unsafe {
            // 1. Left White Win7 Programs Card
            path_rounded_rect(f, cr, 12.0, 12.0, 252.0, 482.0, 4.0);
            (f.set_rgba)(cr, 0.985, 0.992, 1.0, 0.97);
            (f.fill_preserve)(cr);
            (f.set_rgba)(cr, 0.42, 0.56, 0.72, 0.78);
            (f.set_lw)(cr, 1.0);
            (f.stroke)(cr);

            if rows.is_empty() && !menu.search_query.trim().is_empty() {
                draw_pango_text(
                    f,
                    cr,
                    t(lang, "start.no_results"),
                    "Segoe UI, Microsoft YaHei, Noto Sans CJK SC, Sans Italic 9.4",
                    24.0,
                    30.0,
                    224,
                    (0.36, 0.44, 0.54, 0.94),
                );
            } else {
                for (idx, row) in rows.iter().enumerate() {
                    let ry = 14.0 + (idx as f64) * row_h;
                    if ry + row_h > 458.0 {
                        break;
                    }
                    let highlighted = hovered_row == Some(idx)
                        || (!menu.search_query.trim().is_empty() && menu.selected_idx == idx);
                    if highlighted {
                        path_rounded_rect(f, cr, 16.0, ry + 1.0, 244.0, row_h - 3.0, 3.0);
                        (f.set_rgba)(cr, 0.78, 0.90, 1.0, 0.88);
                        (f.fill_preserve)(cr);
                        (f.set_rgba)(cr, 0.44, 0.72, 0.96, 0.96);
                        (f.set_lw)(cr, 1.0);
                        (f.stroke)(cr);
                    }
                    match row {
                        LeftListRow::PinnedApp(pi) => {
                            let item = &START_MENU_ITEMS[*pi];
                            path_rounded_rect(f, cr, 24.0, ry + 9.0, 32.0, 32.0, 4.0);
                            (f.set_rgba)(cr, item.accent_rgb.0, item.accent_rgb.1, item.accent_rgb.2, 0.95);
                            (f.fill_preserve)(cr);
                            (f.set_rgba)(cr, 1.0, 1.0, 1.0, 0.72);
                            (f.set_lw)(cr, 1.0);
                            (f.stroke)(cr);
                            draw_pango_text(
                                f,
                                cr,
                                t(lang, item.label_key),
                                "Segoe UI, Microsoft YaHei, Noto Sans CJK SC, Sans Bold 9.4",
                                64.0,
                                ry + 7.0,
                                190,
                                (0.06, 0.12, 0.20, 0.98),
                            );
                            draw_pango_text(
                                f,
                                cr,
                                t(lang, item.subtitle_key),
                                "Segoe UI, Microsoft YaHei, Noto Sans CJK SC, Sans 8.0",
                                64.0,
                                ry + 26.0,
                                190,
                                (0.36, 0.44, 0.54, 0.92),
                            );
                        }
                        LeftListRow::SearchResult {
                            label,
                            subtitle,
                            accent_rgb,
                            ..
                        } => {
                            path_rounded_rect(f, cr, 22.0, ry + 6.0, 22.0, 22.0, 3.0);
                            (f.set_rgba)(cr, accent_rgb.0, accent_rgb.1, accent_rgb.2, 0.95);
                            (f.fill)(cr);
                            draw_pango_text(
                                f,
                                cr,
                                label,
                                "Segoe UI, Microsoft YaHei, Noto Sans CJK SC, Sans Bold 9.0",
                                50.0,
                                ry + 3.0,
                                204,
                                (0.06, 0.12, 0.20, 0.98),
                            );
                            draw_pango_text(
                                f,
                                cr,
                                subtitle,
                                "Segoe UI, Microsoft YaHei, Noto Sans CJK SC, Sans 7.6",
                                50.0,
                                ry + 18.0,
                                204,
                                (0.36, 0.44, 0.54, 0.90),
                            );
                        }
                        LeftListRow::CategoryHeader {
                            cat_key,
                            count,
                            expanded,
                        } => {
                            let arrow = if *expanded { "▾" } else { "▸" };
                            let txt = format!("{arrow}  {} ({count})", t(lang, cat_key));
                            path_rounded_rect(f, cr, 22.0, ry + 8.0, 18.0, 18.0, 3.0);
                            (f.set_rgba)(cr, 0.94, 0.76, 0.22, 0.96);
                            (f.fill)(cr);
                            draw_pango_text(
                                f,
                                cr,
                                &txt,
                                "Segoe UI, Microsoft YaHei, Noto Sans CJK SC, Sans Bold 9.1",
                                46.0,
                                ry + 8.0,
                                208,
                                (0.08, 0.20, 0.36, 0.98),
                            );
                        }
                        LeftListRow::CategoryApp {
                            label,
                            accent_rgb,
                            ..
                        } => {
                            draw_circle(f, cr, 38.0, ry + 17.0, 6.0, (accent_rgb.0, accent_rgb.1, accent_rgb.2, 0.95));
                            draw_pango_text(
                                f,
                                cr,
                                label,
                                "Segoe UI, Microsoft YaHei, Noto Sans CJK SC, Sans 8.8",
                                52.0,
                                ry + 8.0,
                                202,
                                (0.10, 0.14, 0.20, 0.96),
                            );
                        }
                    }
                }
            }

            // All Programs / Back separator bar inside bottom of white card
            (f.rect)(cr, 20.0, 459.0, 236.0, 1.0);
            (f.set_rgba)(cr, 0.80, 0.86, 0.92, 0.95);
            (f.fill)(cr);
            let ap_label = if menu.all_programs_mode {
                format!("◂  {}", t(lang, "start.back"))
            } else {
                format!("▸  {}", t(lang, "start.all_programs"))
            };
            draw_pango_text(
                f,
                cr,
                &ap_label,
                "Segoe UI, Microsoft YaHei, Noto Sans CJK SC, Sans Bold 9.2",
                26.0,
                466.0,
                224,
                (0.08, 0.24, 0.44, 0.98),
            );

            // Bottom Win7 Search Box with live query text + clear button `x`
            path_rounded_rect(f, cr, 12.0, 506.0, 252.0, 34.0, 3.0);
            (f.set_rgba)(cr, 1.0, 1.0, 1.0, 0.97);
            (f.fill_preserve)(cr);
            (f.set_rgba)(cr, 0.32, 0.52, 0.76, 0.92);
            (f.set_lw)(cr, 1.2);
            (f.stroke)(cr);
            if menu.search_query.is_empty() {
                draw_pango_text(
                    f,
                    cr,
                    t(lang, "start.search_placeholder"),
                    "Segoe UI, Microsoft YaHei, Noto Sans CJK SC, Sans Italic 9.4",
                    22.0,
                    514.0,
                    210,
                    (0.42, 0.48, 0.56, 0.92),
                );
                // Magnifying glass glyph on right
                (f.set_rgba)(cr, 0.25, 0.48, 0.76, 0.90);
                (f.set_lw)(cr, 1.6);
                (f.new_sub_path)(cr);
                (f.arc)(cr, 246.0, 521.0, 5.5, 0.0, 2.0 * std::f64::consts::PI);
                (f.stroke)(cr);
                (f.move_to)(cr, 250.0, 525.0);
                (f.line_to)(cr, 255.0, 530.0);
                (f.stroke)(cr);
            } else {
                let display_q = format!("{}|", menu.search_query);
                draw_pango_text(
                    f,
                    cr,
                    &display_q,
                    "Segoe UI, Microsoft YaHei, Noto Sans CJK SC, Sans 9.5",
                    22.0,
                    514.0,
                    206,
                    (0.06, 0.10, 0.16, 0.98),
                );
                // Clear `x` glyph
                (f.set_rgba)(cr, 0.52, 0.20, 0.20, 0.92);
                (f.set_lw)(cr, 1.8);
                (f.move_to)(cr, 243.0, 517.0);
                (f.line_to)(cr, 253.0, 527.0);
                (f.move_to)(cr, 253.0, 517.0);
                (f.line_to)(cr, 243.0, 527.0);
                (f.stroke)(cr);
            }

            // 2. Right Translucent Places Column + 73px Win7 Double-Crystal User Avatar Frame
            path_rounded_rect(f, cr, 318.0, 14.0, 73.0, 73.0, 6.0);
            (f.set_rgba)(cr, 0.92, 0.97, 1.0, 0.28);
            (f.fill_preserve)(cr);
            (f.set_rgba)(cr, 0.96, 0.99, 1.0, 0.88);
            (f.set_lw)(cr, 1.8);
            (f.stroke)(cr);
            if let Some((aw, ah, ref argb)) = menu.avatar_cache {
                let mut cloned = argb.clone();
                let av_surf = (f.surf_create_for_data)(cloned.as_mut_ptr(), 0, aw, ah, aw * 4);
                if !av_surf.is_null() {
                    (f.save)(cr);
                    path_rounded_rect(f, cr, 324.5, 20.5, 60.0, 60.0, 4.0);
                    (f.clip)(cr);
                    (f.set_source_surface)(cr, av_surf, 324.5, 20.5);
                    (f.paint_with_alpha)(cr, 1.0);
                    (f.restore)(cr);
                    (f.surf_destroy)(av_surf);
                }
            } else {
                path_rounded_rect(f, cr, 324.5, 20.5, 60.0, 60.0, 4.0);
                (f.set_rgba)(cr, 0.16, 0.48, 0.82, 0.92);
                (f.fill)(cr);
                draw_circle(f, cr, 354.5, 42.0, 10.5, (0.96, 0.99, 1.0, 0.96));
                (f.new_sub_path)(cr);
                (f.arc)(cr, 354.5, 75.0, 19.0, std::f64::consts::PI, 2.0 * std::f64::consts::PI);
                (f.set_rgba)(cr, 0.96, 0.99, 1.0, 0.95);
                (f.fill)(cr);
            }
            draw_glass_text(
                f,
                cr,
                &menu.user_display_name,
                "Segoe UI, Microsoft YaHei, Sans Bold 9.2",
                280.0,
                89.0,
                150,
                1,
            );

            for (i, place_key) in START_MENU_PLACES.iter().enumerate() {
                let py = 112.0 + (i as f64) * 38.0;
                if hovered_place == Some(i) {
                    path_rounded_rect(f, cr, 278.0, py - 5.0, 156.0, 32.0, 4.0);
                    (f.set_rgba)(cr, 0.72, 0.88, 1.0, 0.34);
                    (f.fill_preserve)(cr);
                    (f.set_rgba)(cr, 0.90, 0.96, 1.0, 0.72);
                    (f.set_lw)(cr, 1.0);
                    (f.stroke)(cr);
                }
                draw_glass_text(
                    f,
                    cr,
                    t(lang, place_key),
                    "Segoe UI, Microsoft YaHei, Noto Sans CJK SC, Sans 9.4",
                    286.0,
                    py,
                    144,
                    0,
                );
            }

            // 3. Bottom-right Split Glossy Win7 Shutdown Button + Split Arrow `▸`
            path_rounded_rect(f, cr, 282.0, 506.0, 116.0, 34.0, 4.0);
            (f.set_rgba)(cr, 0.16, 0.34, 0.56, 0.82);
            (f.fill_preserve)(cr);
            (f.set_rgba)(cr, 0.90, 0.96, 1.0, 0.86);
            (f.set_lw)(cr, 1.1);
            (f.stroke)(cr);
            draw_glass_text(
                f,
                cr,
                t(lang, "start.shutdown"),
                "Segoe UI, Microsoft YaHei, Noto Sans CJK SC, Sans 9.4",
                286.0,
                514.0,
                108,
                1,
            );

            path_rounded_rect(f, cr, 400.0, 506.0, 34.0, 34.0, 4.0);
            (f.set_rgba)(cr, 0.16, 0.34, 0.56, if menu.shutdown_popup_open { 0.96 } else { 0.82 });
            (f.fill_preserve)(cr);
            (f.set_rgba)(cr, 0.90, 0.96, 1.0, 0.86);
            (f.set_lw)(cr, 1.1);
            (f.stroke)(cr);
            draw_pango_aligned(f, cr, "▸", "Segoe UI, Sans Bold 10.5", 400.0, 513.0, 34, 1, (1.0, 1.0, 1.0, 0.98));
        });
        self.last_sig = sig;
        self.menu_buf.as_ref()
    }

    pub fn render_power_popup(
        &mut self,
        hovered: Option<PowerMenuAction>,
        lang: Lang,
    ) -> Option<&MemoryRenderBuffer> {
        let sig = format!("{:?}|{}", hovered, lang.code());
        if sig == self.last_power_sig && self.power_buf.is_some() {
            return self.power_buf.as_ref();
        }
        let w = SHUTDOWN_POPUP_W;
        let h = 12 + (POWER_MENU_ITEMS.len() as i32) * SHUTDOWN_POPUP_ROW_H;
        self.power_buf = render_to_memory_buffer(w, h, |f, cr| unsafe {
            (f.rect)(cr, 0.5, 0.5, w as f64 - 1.0, h as f64 - 1.0);
            (f.set_rgba)(cr, 0.96, 0.965, 0.975, 0.98);
            (f.fill_preserve)(cr);
            (f.set_rgba)(cr, 0.50, 0.58, 0.68, 0.95);
            (f.set_lw)(cr, 1.0);
            (f.stroke)(cr);
            for (i, (act, key)) in POWER_MENU_ITEMS.iter().enumerate() {
                let ry = (6 + (i as i32) * SHUTDOWN_POPUP_ROW_H) as f64;
                if hovered == Some(*act) {
                    path_rounded_rect(f, cr, 4.0, ry + 1.0, w as f64 - 8.0, SHUTDOWN_POPUP_ROW_H as f64 - 2.0, 3.0);
                    (f.set_rgba)(cr, 0.78, 0.90, 1.0, 0.92);
                    (f.fill_preserve)(cr);
                    (f.set_rgba)(cr, 0.44, 0.72, 0.96, 0.96);
                    (f.set_lw)(cr, 1.0);
                    (f.stroke)(cr);
                }
                draw_pango_text(
                    f,
                    cr,
                    t(lang, key),
                    "Segoe UI, Microsoft YaHei, Noto Sans CJK SC, Sans 9.1",
                    14.0,
                    ry + 5.0,
                    w - 24,
                    (0.08, 0.12, 0.18, 0.98),
                );
            }
        });
        self.last_power_sig = sig;
        self.power_buf.as_ref()
    }
}

/// Scan standard XDG application directories (`/usr/share/applications` + `~/.local/share/applications`).
pub fn scan_system_desktop_apps() -> Vec<DesktopAppEntry> {
    let dirs = [
        user_home_dir().join(".local/share/applications"),
        PathBuf::from("/usr/local/share/applications"),
        PathBuf::from("/usr/share/applications"),
    ];
    let mut apps = Vec::new();
    let mut seen_ids = Vec::new();
    for dir in &dirs {
        let Ok(rd) = fs::read_dir(dir) else { continue };
        for entry in rd.flatten() {
            let path = entry.path();
            if path.extension().and_then(|e| e.to_str()) != Some("desktop") {
                continue;
            }
            let Ok(text) = fs::read_to_string(&path) else {
                continue;
            };
            let id = path
                .file_stem()
                .map(|s| s.to_string_lossy().into_owned())
                .unwrap_or_default();
            if seen_ids.contains(&id) {
                continue;
            }
            if let Some(parsed) = parse_desktop_entry(&id, &text) {
                seen_ids.push(id);
                apps.push(parsed);
            }
        }
    }
    apps.sort_by(|a, b| a.name_default.to_lowercase().cmp(&b.name_default.to_lowercase()));
    apps
}

/// Parse a single XDG `.desktop` file cleanly (respecting `NoDisplay`, `Hidden`, localized names & `%u` stripping).
pub fn parse_desktop_entry(id: &str, text: &str) -> Option<DesktopAppEntry> {
    let mut in_entry = false;
    let mut is_app = true;
    let mut hidden = false;
    let mut name_default = String::new();
    let mut name_zh_cn = None;
    let mut name_zh_tw = None;
    let mut name_ja = None;
    let mut name_ko = None;
    let mut comment = String::new();
    let mut exec_raw = String::new();
    let mut categories = String::new();
    let mut keywords = String::new();

    for raw_line in text.lines() {
        let line = raw_line.trim();
        if line.is_empty() || line.starts_with('#') {
            continue;
        }
        if line.starts_with('[') && line.ends_with(']') {
            in_entry = line == "[Desktop Entry]";
            continue;
        }
        if !in_entry {
            continue;
        }
        let Some((k, v)) = line.split_once('=') else {
            continue;
        };
        let key = k.trim();
        let val = v.trim();
        match key {
            "Type" => is_app = val == "Application",
            "NoDisplay" | "Hidden" => {
                if val.eq_ignore_ascii_case("true") {
                    hidden = true;
                }
            }
            "Name" => name_default = val.to_string(),
            "Name[zh_CN]" | "Name[zh-CN]" => name_zh_cn = Some(val.to_string()),
            "Name[zh_TW]" | "Name[zh-TW]" => name_zh_tw = Some(val.to_string()),
            "Name[ja]" => name_ja = Some(val.to_string()),
            "Name[ko]" => name_ko = Some(val.to_string()),
            "Comment" => comment = val.to_string(),
            "Exec" => exec_raw = val.to_string(),
            "Categories" => categories = val.to_string(),
            "Keywords" => keywords = val.to_string(),
            _ => {}
        }
    }
    if !is_app || hidden || name_default.is_empty() || exec_raw.is_empty() {
        return None;
    }
    let exec_argv = parse_desktop_exec(&exec_raw);
    if exec_argv.is_empty() {
        return None;
    }
    let (category_key, accent_rgb) = classify_desktop_category(&categories);
    Some(DesktopAppEntry {
        id: id.to_string(),
        name_default,
        name_zh_cn,
        name_zh_tw,
        name_ja,
        name_ko,
        comment,
        exec_argv,
        category_key,
        keywords,
        accent_rgb,
    })
}

/// Strip XDG Exec field codes (`%u`, `%U`, `%f`, `%F`, `%i`, `%c`, `%k`) and unquote arguments.
pub fn parse_desktop_exec(raw: &str) -> Vec<String> {
    let mut out = Vec::new();
    let mut cur = String::new();
    let mut in_quote: Option<char> = None;
    for ch in raw.chars() {
        match in_quote {
            Some(q) if ch == q => in_quote = None,
            Some(_) => cur.push(ch),
            None if ch == '"' || ch == '\'' => in_quote = Some(ch),
            None if ch.is_whitespace() => {
                if !cur.is_empty() {
                    out.push(std::mem::take(&mut cur));
                }
            }
            None => cur.push(ch),
        }
    }
    if !cur.is_empty() {
        out.push(cur);
    }
    out.into_iter()
        .filter(|tok| !tok.starts_with('%'))
        .collect()
}

fn classify_desktop_category(cats: &str) -> (&'static str, (f64, f64, f64)) {
    let low = cats.to_ascii_lowercase();
    if low.contains("network") || low.contains("webbrowser") {
        ("start.cat.internet", (0.14, 0.56, 0.88))
    } else if low.contains("audiovideo") || low.contains("audio") || low.contains("video") {
        ("start.cat.media", (0.92, 0.58, 0.14))
    } else if low.contains("graphics") {
        ("start.cat.graphics", (0.76, 0.34, 0.72))
    } else if low.contains("office") {
        ("start.cat.office", (0.20, 0.46, 0.80))
    } else if low.contains("development") {
        ("start.cat.development", (0.24, 0.62, 0.42))
    } else if low.contains("system") || low.contains("settings") {
        ("start.cat.system", (0.26, 0.44, 0.66))
    } else if low.contains("utility") || low.contains("accessories") {
        ("start.cat.accessories", (0.30, 0.60, 0.84))
    } else {
        ("start.cat.other", (0.42, 0.56, 0.72))
    }
}

#[allow(dead_code)]
fn _path_exists(p: &Path) -> bool {
    p.exists()
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn test_parse_desktop_entry_5lang_and_field_code_stripping() {
        let sample = r#"
[Desktop Entry]
Type=Application
Name=Firefox Web Browser
Name[zh_CN]=Firefox 网页浏览器
Name[ja]=Firefox ウェブブラウザ
Comment=Browse the World Wide Web
Exec=/usr/bin/firefox --new-window %u
Categories=Network;WebBrowser;
Keywords=browser;internet;
"#;
        let app = parse_desktop_entry("firefox", sample).unwrap();
        assert_eq!(app.localized_name(Lang::En), "Firefox Web Browser");
        assert_eq!(app.localized_name(Lang::ZhCn), "Firefox 网页浏览器");
        assert_eq!(app.localized_name(Lang::Ja), "Firefox ウェブブラウザ");
        assert_eq!(app.exec_argv, vec!["/usr/bin/firefox", "--new-window"]);
        assert_eq!(app.category_key, "start.cat.internet");

        let hidden = "[Desktop Entry]\nType=Application\nName=Secret\nExec=secret\nNoDisplay=true\n";
        assert!(parse_desktop_entry("secret", hidden).is_none());
    }

    #[test]
    fn test_start_menu_live_search_and_all_programs_tree() {
        let mut sm = StartMenuState::new();
        sm.apps_scanned = true;
        sm.desktop_apps.push(
            parse_desktop_entry(
                "firefox",
                "[Desktop Entry]\nType=Application\nName=Firefox\nName[zh_CN]=火狐浏览器\nExec=firefox %u\nCategories=Network;\n",
            )
            .unwrap(),
        );
        sm.push_search_char('火');
        sm.push_search_char('狐');
        let rows = sm.build_left_rows(Lang::ZhCn);
        assert!(rows.iter().any(|r| matches!(r, LeftListRow::SearchResult { label, .. } if label == "火狐浏览器")));

        sm.search_query.clear();
        sm.all_programs_mode = true;
        let cats = sm.build_left_rows(Lang::En);
        assert!(matches!(cats.first(), Some(LeftListRow::CategoryHeader { cat_key: "start.cat.internet", expanded: false, .. })));
        // Activating category header expands it cleanly without closing menu
        assert!(sm.activate_left_row(0, Lang::En).is_none());
        assert_eq!(sm.expanded_category, Some("start.cat.internet"));
        let expanded_rows = sm.build_left_rows(Lang::En);
        assert_eq!(expanded_rows.len(), 2);
    }

    #[test]
    fn test_start_menu_split_shutdown_hit_testing() {
        let mut sm = StartMenuState::new();
        sm.open = true;
        sm.shutdown_popup_open = true;
        let out = Size::from((2560, 1440));
        let mr = start_menu_rect(out, 50, TaskbarEdge::Bottom);
        assert_eq!(
            hit_test_start_menu(
                Point::from(((mr.loc.x + 320) as f64, (mr.loc.y + 520) as f64)),
                out,
                50,
                TaskbarEdge::Bottom,
                &sm,
                Lang::En,
            ),
            StartMenuHit::ShutdownPrimary
        );
        assert_eq!(
            hit_test_start_menu(
                Point::from(((mr.loc.x + 412) as f64, (mr.loc.y + 520) as f64)),
                out,
                50,
                TaskbarEdge::Bottom,
                &sm,
                Lang::En,
            ),
            StartMenuHit::ShutdownArrow
        );
        let sp = shutdown_popup_rect(mr);
        assert_eq!(
            hit_test_start_menu(
                Point::from(((sp.loc.x + 40) as f64, (sp.loc.y + 14) as f64)),
                out,
                50,
                TaskbarEdge::Bottom,
                &sm,
                Lang::En,
            ),
            StartMenuHit::PowerSubAction(PowerMenuAction::Lock)
        );
    }

    #[test]
    fn test_parse_desktop_exec_quoted_args_and_field_codes() {
        assert_eq!(
            parse_desktop_exec("\"/usr/bin/my app\" --open %U --flag 'foo bar' %f"),
            vec!["/usr/bin/my app", "--open", "--flag", "foo bar"]
        );
    }

    #[test]
    fn test_start_menu_direct_command_fallback_and_selection_wrap() {
        let mut sm = StartMenuState::new();
        sm.apps_scanned = true;
        sm.search_query = "htop --tree".into();
        let rows = sm.build_left_rows(Lang::En);
        assert!(rows.iter().any(|r| matches!(r, LeftListRow::SearchResult { argv, .. } if argv == &vec!["htop".to_string(), "--tree".to_string()])));
        sm.move_selection(-1, Lang::En);
        assert_eq!(sm.selected_idx, rows.len() - 1);
        sm.backspace_search();
        assert_eq!(sm.search_query, "htop --tre");
    }

    #[test]
    fn test_start_menu_top_edge_rect_and_places_commands() {
        let r_top = start_menu_rect(Size::from((2560, 1440)), 38, TaskbarEdge::Top);
        assert_eq!(r_top.loc.y, 40);
        for i in 0..7 {
            assert!(resolve_place_command(i).is_some());
        }
        assert!(resolve_place_command(99).is_none());
    }
}
