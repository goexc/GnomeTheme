//! Track B2 — Complete 2-Column Win7 Start Menu:
//! - Cached XDG `.desktop` scanner (`/usr/share/applications` + `~/.local/share/applications`)
//! - 5-language live interactive search box (matches `.desktop` apps + Control Panel + direct command)
//! - Collapsible `All Programs` (`所有程序`) category tree with Back bar
//! - 73px Win7 double-crystal user avatar frame (loads `~/.face` PNG if present)
//! - Split Shutdown button + popup (`Lock`, `Log off`, `Restart`, `Shut down`, `Exit DWM`)

use std::{
    collections::{BTreeMap, hash_map::DefaultHasher},
    fs,
    hash::{Hash, Hasher},
    path::{Path, PathBuf},
    time::{Duration, Instant, UNIX_EPOCH},
};

use smithay::{
    backend::renderer::element::memory::MemoryRenderBuffer,
    utils::{Logical, Point, Rectangle, Size},
};

use crate::shell::{
    cairo_util::{
        ShellCairoFns, cleartype_dpi, draw_argb32_surface, draw_circle, draw_pango_aligned,
        draw_pango_text, fill_linear_gradient, load_scaled_argb32_image, paint_radial_gradient,
        path_rounded_rect, path_rounded_rect_corners, render_to_memory_buffer,
        stroke_linear_gradient,
    },
    dbus_bridge::{JsonVal, json_escape, parse_json},
    i18n::{Lang, t},
    icon_theme::load_theme_icon,
    settings::{TaskbarEdge, resolve_bin_command, user_home_dir},
};

pub const START_MENU_W: i32 = 446;
pub const START_MENU_H: i32 = 560;
/// Protrusion height (px) for the Win7 72x72 double-crystal user avatar above the top Start Menu glass rim (SM2-02).
pub const START_MENU_AVATAR_PROTRUDE_PX: i32 = 28;
pub const SHUTDOWN_POPUP_W: i32 = 168;
pub const SHUTDOWN_POPUP_ROW_H: i32 = 26;
/// Transparent shadow ring rendered around the Win7 Start Menu power popup buffer.
pub const POWER_POPUP_SHADOW_PAD: i32 = 8;
/// Horizontal split-button geometry inside the Start Menu right pane (zero gap between main & chevron wings).
pub const SHUTDOWN_BTN_X: i32 = 286;
pub const SHUTDOWN_BTN_Y: i32 = 510;
pub const SHUTDOWN_BTN_MAIN_W: i32 = 110;
pub const SHUTDOWN_BTN_ARROW_W: i32 = 28;
pub const SHUTDOWN_BTN_H: i32 = 30;
/// Number of fixed top Pinned programs above the horizontal MFU separator.
pub const START_MENU_PINNED_COUNT: usize = 3;
/// Win7 Start Menu hover dwell (ms) before opening a row's inline Jump List over the Right Pane.
pub const START_MENU_JUMPLIST_HOVER_MS: u64 = 350;

#[derive(Debug, Clone)]
pub struct StartMenuItemSpec {
    pub label_key: &'static str,
    pub subtitle_key: &'static str,
    pub accent_rgb: (f64, f64, f64),
    pub icon_name: &'static str,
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
        icon_name: "system-file-manager",
        bin_name: "aero7-explorer",
        extra_args: &[],
    },
    StartMenuItemSpec {
        label_key: "start.item.controlpanel",
        subtitle_key: "start.item.controlpanel_sub",
        accent_rgb: (0.16, 0.56, 0.84),
        icon_name: "preferences-system",
        bin_name: "aero7-control-panel",
        extra_args: &[],
    },
    StartMenuItemSpec {
        label_key: "start.item.terminal",
        subtitle_key: "start.item.terminal_sub",
        accent_rgb: (0.14, 0.18, 0.24),
        icon_name: "utilities-terminal",
        bin_name: "aero7-cmd",
        extra_args: &[],
    },
    StartMenuItemSpec {
        label_key: "start.item.notepad",
        subtitle_key: "start.item.notepad_sub",
        accent_rgb: (0.28, 0.62, 0.88),
        icon_name: "accessories-text-editor",
        bin_name: "aero7-notepad",
        extra_args: &[],
    },
    StartMenuItemSpec {
        label_key: "start.item.calc",
        subtitle_key: "start.item.calc_sub",
        accent_rgb: (0.22, 0.50, 0.78),
        icon_name: "accessories-calculator",
        bin_name: "aero7-calc",
        extra_args: &[],
    },
    StartMenuItemSpec {
        label_key: "start.item.taskmgr",
        subtitle_key: "start.item.taskmgr_sub",
        accent_rgb: (0.20, 0.64, 0.34),
        icon_name: "utilities-system-monitor",
        bin_name: "aero7-taskmgr",
        extra_args: &[],
    },
    StartMenuItemSpec {
        label_key: "start.item.potplayer",
        subtitle_key: "start.item.potplayer_sub",
        accent_rgb: (0.94, 0.68, 0.14),
        icon_name: "multimedia-video-player",
        bin_name: "potplayer-linux",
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

/// Matching 60x60 3D icons for SM2-03 150ms morphing avatar on right-column hover.
pub const START_MENU_PLACE_ICONS: &[&str] = &[
    "user-home",
    "folder-documents",
    "folder-pictures",
    "folder-music",
    "computer",
    "preferences-system",
    "printer",
    "preferences-desktop-default-applications",
];

#[cfg_attr(not(test), allow(dead_code))]
pub fn pinned_item_has_jumplist(idx: usize) -> bool {
    START_MENU_ITEMS
        .get(idx)
        .map(|it| !build_builtin_jumplist_tasks(it.bin_name, Lang::En).is_empty())
        .unwrap_or(false)
}

/// Distinct Jump List task item (no duplicate argv entries).
#[derive(Debug, Clone, PartialEq, Eq)]
pub struct JumpListTask {
    pub label: String,
    pub argv: Vec<String>,
}

/// Built-in Control Panel pages indexed by categorized Start Menu search.
#[derive(Debug, Clone, Copy)]
pub struct ControlPanelPageSpec {
    pub page_id: &'static str,
    pub label_en: &'static str,
    pub label_zh: &'static str,
    pub keywords: &'static str,
    pub icon_name: &'static str,
}

pub const CONTROL_PANEL_PAGES: &[ControlPanelPageSpec] = &[
    ControlPanelPageSpec {
        page_id: "appearance",
        label_en: "Personalization & Window Color",
        label_zh: "个性化与窗口颜色",
        keywords: "theme wallpaper glass aero color personalization appearance",
        icon_name: "preferences-desktop-theme",
    },
    ControlPanelPageSpec {
        page_id: "display",
        label_en: "Display & Screen Resolution",
        label_zh: "显示与屏幕分辨率",
        keywords: "display monitor resolution dpi scale screen font",
        icon_name: "preferences-desktop-display",
    },
    ControlPanelPageSpec {
        page_id: "network",
        label_en: "Network and Sharing Center",
        label_zh: "网络和共享中心",
        keywords: "network wifi ethernet internet proxy vpn",
        icon_name: "network-workgroup",
    },
    ControlPanelPageSpec {
        page_id: "sound",
        label_en: "Sound & Audio Devices",
        label_zh: "声音与音频设备",
        keywords: "sound audio volume speaker microphone mixer",
        icon_name: "audio-volume-high",
    },
    ControlPanelPageSpec {
        page_id: "power",
        label_en: "Power Options",
        label_zh: "电源选项",
        keywords: "power battery sleep balanced performance saver",
        icon_name: "preferences-system-power",
    },
    ControlPanelPageSpec {
        page_id: "hardware",
        label_en: "Devices and Printers",
        label_zh: "设备和打印机",
        keywords: "hardware device printer mouse keyboard bluetooth",
        icon_name: "printer",
    },
    ControlPanelPageSpec {
        page_id: "programs",
        label_en: "Programs and Features",
        label_zh: "程序和功能",
        keywords: "programs uninstall default apps features software",
        icon_name: "system-software-install",
    },
    ControlPanelPageSpec {
        page_id: "datetime",
        label_en: "Date and Time",
        label_zh: "日期和时间",
        keywords: "date time clock timezone calendar region",
        icon_name: "preferences-system-time",
    },
];

/// Build distinct, deduplicated Jump List tasks for built-in Aero7 applications.
pub fn build_builtin_jumplist_tasks(app_key: &str, lang: Lang) -> Vec<JumpListTask> {
    let home = user_home_dir();
    let explorer = resolve_bin_command("aero7-explorer");
    let cp = resolve_bin_command("aero7-control-panel");
    let raw = match app_key {
        "aero7-explorer" => vec![
            JumpListTask {
                label: t(lang, "place.home").to_string(),
                argv: vec![explorer.clone(), home.to_string_lossy().into_owned()],
            },
            JumpListTask {
                label: t(lang, "place.documents").to_string(),
                argv: vec![explorer, home.join("Documents").to_string_lossy().into_owned()],
            },
        ],
        "aero7-control-panel" => vec![
            JumpListTask {
                label: t(lang, "ctx.personalize").to_string(),
                argv: vec![cp.clone(), "--page".into(), "appearance".into()],
            },
            JumpListTask {
                label: t(lang, "ctx.display_settings").to_string(),
                argv: vec![cp, "--page".into(), "display".into()],
            },
        ],
        "aero7-cmd" => {
            let cmd_bin = resolve_bin_command("aero7-cmd");
            vec![
                JumpListTask {
                    label: t(lang, "start.jumplist.new_window").to_string(),
                    argv: vec![cmd_bin.clone()],
                },
                JumpListTask {
                    label: t(lang, "place.home").to_string(),
                    argv: vec![
                        cmd_bin,
                        "--cwd".into(),
                        home.to_string_lossy().into_owned(),
                    ],
                },
            ]
        }
        "ptyxis" => {
            let term = resolve_bin_command("ptyxis");
            vec![
                JumpListTask {
                    label: t(lang, "start.jumplist.new_window").to_string(),
                    argv: vec![term.clone(), "--standalone".into()],
                },
                JumpListTask {
                    label: t(lang, "place.home").to_string(),
                    argv: vec![
                        term,
                        "--standalone".into(),
                        "--working-directory".into(),
                        home.to_string_lossy().into_owned(),
                    ],
                },
            ]
        }
        "aero7-notepad" => vec![
            JumpListTask {
                label: t(lang, "start.jumplist.new_window").to_string(),
                argv: vec![resolve_bin_command("aero7-notepad")],
            },
            JumpListTask {
                label: t(lang, "place.documents").to_string(),
                argv: vec![explorer, home.join("Documents").to_string_lossy().into_owned()],
            },
        ],
        "potplayer-linux" => vec![
            JumpListTask {
                label: t(lang, "start.jumplist.new_window").to_string(),
                argv: vec![resolve_bin_command("potplayer-linux")],
            },
            JumpListTask {
                label: t(lang, "place.music").to_string(),
                argv: vec![explorer, home.join("Music").to_string_lossy().into_owned()],
            },
        ],
        _ => Vec::new(),
    };
    dedup_jumplist_tasks(raw)
}

fn dedup_jumplist_tasks(tasks: Vec<JumpListTask>) -> Vec<JumpListTask> {
    let mut out: Vec<JumpListTask> = Vec::new();
    for task in tasks {
        if task.argv.is_empty() {
            continue;
        }
        if !out.iter().any(|existing| existing.argv == task.argv) {
            out.push(task);
        }
    }
    out
}

/// Prepend `pkexec` when launching an elevated command via `Ctrl+Shift+Enter`.
pub fn maybe_elevate_argv(argv: Vec<String>, elevated: bool) -> Vec<String> {
    if !elevated || argv.is_empty() || argv.first().map(|s| s.as_str()) == Some("pkexec") {
        return argv;
    }
    let mut out = Vec::with_capacity(argv.len() + 1);
    out.push("pkexec".to_string());
    out.extend(argv);
    out
}

/// Persisted Start Menu MFU launch counter file (`~/.config/aero7-dwm/start_mfu.json`).
pub fn mfu_storage_path() -> PathBuf {
    user_home_dir().join(".config/aero7-dwm/start_mfu.json")
}

pub fn load_mfu_from_path(path: &Path) -> BTreeMap<String, u64> {
    let Ok(text) = fs::read_to_string(path) else {
        return BTreeMap::new();
    };
    let Some(JsonVal::Obj(map)) = parse_json(&text) else {
        return BTreeMap::new();
    };
    let mut out = BTreeMap::new();
    for (k, v) in map {
        if let Some(cnt) = v.as_u64() {
            if !k.trim().is_empty() && cnt > 0 {
                out.insert(k, cnt);
            }
        }
    }
    out
}

pub fn save_mfu_to_path(path: &Path, counts: &BTreeMap<String, u64>) {
    if let Some(parent) = path.parent() {
        let _ = fs::create_dir_all(parent);
    }
    let mut json = String::from("{\n");
    for (i, (k, v)) in counts.iter().enumerate() {
        if i > 0 {
            json.push_str(",\n");
        }
        json.push_str(&format!("  \"{}\": {}", json_escape(k), v));
    }
    json.push_str("\n}\n");
    let _ = fs::write(path, json);
}

/// Scan recent XBEL entries plus shallow `~/Desktop` and `~/Documents` files for Start Search.
pub fn scan_searchable_user_files(xbel_xml: &str) -> Vec<PathBuf> {
    let mut files = Vec::new();
    let mut push_unique = |p: PathBuf| {
        if !files.iter().any(|existing: &PathBuf| existing == &p) {
            files.push(p);
        }
    };
    for raw in crate::shell::taskbar_state::parse_recent_xbel(xbel_xml, 32) {
        push_unique(PathBuf::from(raw));
    }
    let home = user_home_dir();
    for dir in [home.join("Desktop"), home.join("Documents")] {
        if let Ok(entries) = fs::read_dir(&dir) {
            for ent in entries.flatten().take(48) {
                let p = ent.path();
                if let Some(name) = p.file_name().and_then(|s| s.to_str()) {
                    if !name.starts_with('.') {
                        push_unique(p);
                    }
                }
            }
        }
    }
    files
}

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
        7 => Some(vec![cp, "--page".into(), "programs".into()]),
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
    pub icon_name: String,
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

/// 4-zone (+ sub-popup) Win7 Start Menu keyboard focus ring.
#[derive(Debug, Clone, Copy, PartialEq, Eq, Default)]
pub enum StartMenuFocusZone {
    #[default]
    Search,
    LeftList,
    RightPlaces,
    JumpList,
    Shutdown,
    PowerPopup,
}

/// Outcome of activating the currently keyboard-focused Start Menu element.
#[derive(Debug, Clone, PartialEq, Eq)]
pub enum StartMenuActivation {
    Launch(Vec<String>),
    Power(PowerMenuAction),
    None,
}

/// Displayable row inside the Start Menu left white panel (Pinned / MFU / Search / All Programs).
#[derive(Debug, Clone, PartialEq)]
pub enum LeftListRow {
    PinnedApp(usize),
    Separator,
    MfuApp {
        app_key: String,
        label: String,
        icon_name: String,
        argv: Vec<String>,
        accent_rgb: (f64, f64, f64),
        builtin_idx: Option<usize>,
    },
    SearchHeader {
        title_key: &'static str,
    },
    SearchResult {
        app_key: Option<String>,
        label: String,
        subtitle: String,
        icon_name: String,
        argv: Vec<String>,
        accent_rgb: (f64, f64, f64),
    },
    CategoryHeader {
        cat_key: &'static str,
        count: usize,
        expanded: bool,
    },
    CategoryApp {
        app_key: String,
        label: String,
        icon_name: String,
        argv: Vec<String>,
        accent_rgb: (f64, f64, f64),
    },
}

impl LeftListRow {
    pub fn is_selectable(&self) -> bool {
        !matches!(self, Self::Separator | Self::SearchHeader { .. })
    }

    pub fn row_height(&self, compact: bool) -> i32 {
        match self {
            Self::Separator => 11,
            Self::SearchHeader { .. } => 22,
            Self::PinnedApp(_) | Self::MfuApp { .. } => {
                if compact {
                    36
                } else {
                    46
                }
            }
            Self::SearchResult { .. } | Self::CategoryHeader { .. } | Self::CategoryApp { .. } => 36,
        }
    }
}

/// Shared vertical layout entry guaranteeing 1:1 alignment between `render_menu()` and `hit_test_start_menu()`.
#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub struct LeftRowLayout {
    pub idx: usize,
    pub y: i32,
    pub h: i32,
}

pub fn compute_left_row_layout(
    rows: &[LeftListRow],
    compact: bool,
    scroll_offset: usize,
) -> Vec<LeftRowLayout> {
    let mut out = Vec::new();
    let mut y = 14i32;
    let start = scroll_offset.min(rows.len());
    for (idx, row) in rows.iter().enumerate().skip(start) {
        let h = row.row_height(compact);
        if y + h > 458 {
            break;
        }
        out.push(LeftRowLayout { idx, y, h });
        y += h;
    }
    out
}

#[derive(Debug, Clone, PartialEq)]
pub enum StartMenuHit {
    LeftRow(usize),
    LeftJumpArrow(usize),
    JumpListItem(usize),
    JumpListPinToggle(usize),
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
    pub focus_zone: StartMenuFocusZone,
    pub kbd_highlight_visible: bool,
    pub selected_idx: usize,
    pub selected_place_idx: usize,
    pub selected_jumplist_idx: usize,
    pub selected_shutdown_part: usize,
    pub selected_power_idx: usize,
    pub left_scroll_offset: usize,
    pub shutdown_popup_open: bool,
    pub apps_scanned: bool,
    /// Fingerprint of XDG `.desktop` directories/files from the last automatic scan.
    /// `None` when `apps_scanned` was set manually (e.g. unit tests injecting mock apps).
    pub desktop_dirs_fingerprint: Option<u64>,
    pub mfu_loaded: bool,
    pub mfu_counts: BTreeMap<String, u64>,
    pub desktop_apps: Vec<DesktopAppEntry>,
    pub xbel_cache: String,
    pub indexed_files: Vec<PathBuf>,
    pub user_display_name: String,
    pub avatar_cache: Option<(i32, i32, Vec<u8>)>,
    pub avatar_checked: bool,
    /// SM2-03: 150ms morphing avatar icon when hovering right-column Places.
    pub morph_icon_name: Option<&'static str>,
    pub morph_alpha: f32,
    /// SM2-07: Active left-column item whose Jump List is expanded over the right column.
    pub active_jumplist_app: Option<usize>,
    pub active_jumplist_row: Option<usize>,
    pub active_jumplist_key: Option<String>,
    pub jumplist_pinned_files: Vec<String>,
    pub jumplist_recent_files: Vec<String>,
    pub jumplist_tasks: Vec<JumpListTask>,
    /// 350ms hover dwell candidate on a left-column `▸` Jump List arrow.
    pub jumplist_hover_candidate: Option<(usize, Instant)>,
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
            focus_zone: StartMenuFocusZone::Search,
            kbd_highlight_visible: false,
            selected_idx: 0,
            selected_place_idx: 0,
            selected_jumplist_idx: 0,
            selected_shutdown_part: 0,
            selected_power_idx: 0,
            left_scroll_offset: 0,
            shutdown_popup_open: false,
            apps_scanned: false,
            desktop_dirs_fingerprint: None,
            mfu_loaded: false,
            mfu_counts: BTreeMap::new(),
            desktop_apps: Vec::new(),
            xbel_cache: String::new(),
            indexed_files: Vec::new(),
            user_display_name,
            avatar_cache: None,
            avatar_checked: false,
            morph_icon_name: None,
            morph_alpha: 0.0,
            active_jumplist_app: None,
            active_jumplist_row: None,
            active_jumplist_key: None,
            jumplist_pinned_files: Vec::new(),
            jumplist_recent_files: Vec::new(),
            jumplist_tasks: Vec::new(),
            jumplist_hover_candidate: None,
        }
    }

    /// Scan XDG `.desktop` directories on first open and automatically hot-refresh whenever
    /// any directory or `.desktop` file is added, removed, or edited in place.
    /// Preserves manually injected mock `desktop_apps` when `apps_scanned` was set directly
    /// without a recorded directory fingerprint.
    pub fn ensure_scanned_in(&mut self, dirs: &[PathBuf]) -> bool {
        if !self.apps_scanned {
            let fp = compute_desktop_dirs_fingerprint(dirs);
            self.desktop_apps = scan_desktop_apps_in(dirs);
            self.desktop_dirs_fingerprint = Some(fp);
            self.apps_scanned = true;
            return true;
        }
        if let Some(prev_fp) = self.desktop_dirs_fingerprint {
            let cur_fp = compute_desktop_dirs_fingerprint(dirs);
            if cur_fp != prev_fp {
                self.desktop_apps = scan_desktop_apps_in(dirs);
                self.desktop_dirs_fingerprint = Some(cur_fp);
                return true;
            }
        }
        false
    }

    pub fn ensure_scanned(&mut self) {
        let dirs = default_desktop_app_dirs();
        self.ensure_scanned_in(&dirs);
        if !self.mfu_loaded {
            self.mfu_counts = load_mfu_from_path(&mfu_storage_path());
            self.mfu_loaded = true;
        }
        if !self.avatar_checked {
            self.avatar_checked = true;
            let home = user_home_dir();
            let username = std::env::var("USER")
                .or_else(|_| std::env::var("LOGNAME"))
                .unwrap_or_else(|_| self.user_display_name.clone());
            let mut candidates = vec![
                home.join(".face"),
                home.join(".face.icon"),
                PathBuf::from(format!("/var/lib/AccountsService/icons/{username}")),
                home.join(".local/share/aero7-glass/avatar.png"),
                home.join(".local/share/gnome-shell/extensions/aero7-glass@aero7-theme/assets/user-avatar.png"),
                PathBuf::from("/usr/share/aero7-glass/user-avatar.png"),
            ];
            if !self.user_display_name.is_empty() && self.user_display_name != username {
                candidates.insert(
                    3,
                    PathBuf::from(format!("/var/lib/AccountsService/icons/{}", self.user_display_name)),
                );
            }
            for path in &candidates {
                if let Some(img) = load_scaled_argb32_image(path, 60, 60) {
                    self.avatar_cache = Some(img);
                    break;
                }
            }
        }
    }

    pub fn refresh_search_indexes(&mut self) {
        let xbel_path = user_home_dir().join(".local/share/recently-used.xbel");
        self.xbel_cache = fs::read_to_string(xbel_path).unwrap_or_default();
        self.indexed_files = scan_searchable_user_files(&self.xbel_cache);
    }

    pub fn open_menu(&mut self) {
        self.ensure_scanned();
        self.refresh_search_indexes();
        self.open = true;
        self.shutdown_popup_open = false;
        self.focus_zone = StartMenuFocusZone::Search;
        self.kbd_highlight_visible = false;
        self.selected_idx = 0;
        self.selected_place_idx = 0;
        self.selected_jumplist_idx = 0;
        self.selected_shutdown_part = 0;
        self.selected_power_idx = 0;
        self.left_scroll_offset = 0;
        self.close_jumplist();
    }

    pub fn close_menu(&mut self) {
        self.open = false;
        self.shutdown_popup_open = false;
        self.all_programs_mode = false;
        self.search_query.clear();
        self.focus_zone = StartMenuFocusZone::Search;
        self.kbd_highlight_visible = false;
        self.selected_idx = 0;
        self.left_scroll_offset = 0;
        self.morph_icon_name = None;
        self.morph_alpha = 0.0;
        self.close_jumplist();
    }

    pub fn close_jumplist(&mut self) {
        self.active_jumplist_app = None;
        self.active_jumplist_row = None;
        self.active_jumplist_key = None;
        self.jumplist_pinned_files.clear();
        self.jumplist_recent_files.clear();
        self.jumplist_tasks.clear();
        self.jumplist_hover_candidate = None;
        self.selected_jumplist_idx = 0;
        if self.focus_zone == StartMenuFocusZone::JumpList {
            self.focus_zone = StartMenuFocusZone::LeftList;
        }
    }

    /// Synchronize persistent pinned Jump List paths for the currently expanded Start Menu app.
    pub fn set_jumplist_pinned_files(&mut self, pinned: Vec<String>) {
        self.jumplist_pinned_files = pinned;
        let max_total = self.compute_jumplist_file_rows().len() + self.jumplist_tasks.len();
        if max_total == 0 {
            self.selected_jumplist_idx = 0;
        } else if self.selected_jumplist_idx >= max_total {
            self.selected_jumplist_idx = max_total - 1;
        }
    }

    /// Shared row geometry for the Start Menu Jump List file section (Pinned + Recent).
    /// Each entry is `(jidx, y, is_pinned, path)` with `jidx < 6`.
    /// When `jumplist_pinned_files` is empty, layout stays 100% identical to `y = 88 + j * 28`.
    pub fn compute_jumplist_file_rows(&self) -> Vec<(usize, i32, bool, String)> {
        let mut out = Vec::new();
        if self.jumplist_pinned_files.is_empty() {
            for (i, path) in self.jumplist_recent_files.iter().take(6).enumerate() {
                let y = START_MENU_JUMPLIST_RECENT_Y0 + (i as i32) * START_MENU_JUMPLIST_ROW_STEP;
                out.push((i, y, false, path.clone()));
            }
            return out;
        }
        let mut jidx = 0usize;
        for path in self.jumplist_pinned_files.iter().take(3) {
            let y = START_MENU_JUMPLIST_RECENT_Y0 + (jidx as i32) * START_MENU_JUMPLIST_ROW_STEP;
            out.push((jidx, y, true, path.clone()));
            jidx += 1;
        }
        let mut ry = START_MENU_JUMPLIST_RECENT_Y0
            + (jidx as i32) * START_MENU_JUMPLIST_ROW_STEP
            + 26;
        for path in &self.jumplist_recent_files {
            if jidx >= 6 || ry + 24 >= 266 {
                break;
            }
            if self.jumplist_pinned_files.iter().any(|p| p == path) {
                continue;
            }
            out.push((jidx, ry, false, path.clone()));
            jidx += 1;
            ry += START_MENU_JUMPLIST_ROW_STEP;
        }
        out
    }

    /// Resolve `(app_key, file_path)` for a clicked Jump List pin/unpin toggle button.
    pub fn jumplist_pin_target(&self, jidx: usize) -> Option<(String, String)> {
        let key = self.active_jumplist_key.clone()?;
        let (_, _, _, path) = self
            .compute_jumplist_file_rows()
            .into_iter()
            .find(|(idx, _, _, _)| *idx == jidx)?;
        Some((key, path))
    }

    #[cfg_attr(not(test), allow(dead_code))]
    pub fn record_launch_to(&mut self, app_key: &str, path: &Path) {
        let key = app_key.trim();
        if key.is_empty() {
            return;
        }
        let entry = self.mfu_counts.entry(key.to_string()).or_insert(0);
        *entry = entry.saturating_add(1);
        save_mfu_to_path(path, &self.mfu_counts);
    }

    pub fn record_launch(&mut self, app_key: &str) {
        let key = app_key.trim();
        if key.is_empty() {
            return;
        }
        let entry = self.mfu_counts.entry(key.to_string()).or_insert(0);
        *entry = entry.saturating_add(1);
        #[cfg(not(test))]
        {
            let path = mfu_storage_path();
            save_mfu_to_path(&path, &self.mfu_counts);
        }
    }

    /// Step SM2-03 150ms avatar morph animation toward `hovered_place` (`None` returns to user avatar).
    pub fn step_avatar_morph(&mut self, hovered_place: Option<usize>, dt_ms: f32) -> bool {
        let target_icon = hovered_place.and_then(|i| START_MENU_PLACE_ICONS.get(i).copied());
        let step = (dt_ms.clamp(0.0, 100.0)) / 150.0;
        let prev = self.morph_alpha;
        if let Some(icon) = target_icon {
            if self.morph_icon_name != Some(icon) {
                self.morph_icon_name = Some(icon);
                self.morph_alpha = 0.0;
            }
            self.morph_alpha = (self.morph_alpha + step).min(1.0);
        } else {
            self.morph_alpha = (self.morph_alpha - step).max(0.0);
            if self.morph_alpha <= 0.005 {
                self.morph_icon_name = None;
            }
        }
        (self.morph_alpha - prev).abs() > 1e-4
    }

    /// True if a left-pane row has either custom Jump List tasks or recent XBEL entries.
    pub fn row_has_jumplist(&self, row: &LeftListRow) -> bool {
        match row {
            LeftListRow::PinnedApp(pi) => START_MENU_ITEMS
                .get(*pi)
                .map(|it| self.app_has_jumplist(it.bin_name))
                .unwrap_or(false),
            LeftListRow::MfuApp { app_key, .. } => self.app_has_jumplist(app_key),
            _ => false,
        }
    }

    pub fn app_has_jumplist(&self, app_key: &str) -> bool {
        if !build_builtin_jumplist_tasks(app_key, Lang::En).is_empty() {
            return true;
        }
        !self.recent_files_for(app_key, 1).is_empty()
    }

    fn recent_files_for(&self, app_key: &str, limit: usize) -> Vec<String> {
        if !self.xbel_cache.is_empty() {
            crate::shell::taskbar_state::parse_recent_xbel_for_app(&self.xbel_cache, app_key, limit)
        } else {
            crate::shell::taskbar_state::load_recent_files_for_app(app_key, limit)
        }
    }

    /// Open Jump List covering the right column for a built-in item index (`SM2-07`).
    #[cfg_attr(not(test), allow(dead_code))]
    pub fn open_jumplist_for_pinned(&mut self, pinned_idx: usize) {
        self.open_jumplist_for_builtin(pinned_idx, pinned_idx, Lang::En);
    }

    fn open_jumplist_for_builtin(&mut self, row_idx: usize, builtin_idx: usize, lang: Lang) {
        if self.active_jumplist_row == Some(row_idx) && self.active_jumplist_app == Some(builtin_idx) {
            return;
        }
        let Some(item) = START_MENU_ITEMS.get(builtin_idx) else {
            return;
        };
        self.active_jumplist_row = Some(row_idx);
        self.active_jumplist_app = Some(builtin_idx);
        self.active_jumplist_key = Some(item.bin_name.to_string());
        self.jumplist_recent_files = self.recent_files_for(item.bin_name, 6);
        let mut tasks = build_builtin_jumplist_tasks(item.bin_name, lang);
        if tasks.is_empty() {
            tasks.push(JumpListTask {
                label: t(lang, "start.jumplist.new_window").to_string(),
                argv: item.resolved_argv(),
            });
        }
        self.jumplist_tasks = dedup_jumplist_tasks(tasks);
        self.selected_jumplist_idx = 0;
        self.jumplist_hover_candidate = None;
    }

    /// Open Jump List for any left-pane row (Pinned or MFU) that has Jump List tasks or recent items.
    pub fn open_jumplist_for_row(&mut self, row_idx: usize, lang: Lang) -> bool {
        let rows = self.build_left_rows(lang);
        let Some(row) = rows.get(row_idx) else {
            return false;
        };
        if !self.row_has_jumplist(row) {
            return false;
        }
        match row {
            LeftListRow::PinnedApp(pi) => {
                self.open_jumplist_for_builtin(row_idx, *pi, lang);
                true
            }
            LeftListRow::MfuApp {
                app_key,
                argv,
                builtin_idx,
                ..
            } => {
                if let Some(bi) = builtin_idx {
                    self.open_jumplist_for_builtin(row_idx, *bi, lang);
                    return true;
                }
                self.active_jumplist_row = Some(row_idx);
                self.active_jumplist_app = None;
                self.active_jumplist_key = Some(app_key.clone());
                self.jumplist_recent_files = self.recent_files_for(app_key, 6);
                self.jumplist_tasks = dedup_jumplist_tasks(vec![JumpListTask {
                    label: t(lang, "start.jumplist.new_window").to_string(),
                    argv: argv.clone(),
                }]);
                self.selected_jumplist_idx = 0;
                self.jumplist_hover_candidate = None;
                true
            }
            _ => false,
        }
    }

    /// Step the 350ms Jump List hover dwell timer (`true` if visibility changed).
    pub fn step_jumplist_hover(
        &mut self,
        hovered_arrow_row: Option<usize>,
        keep_open: bool,
        now: Instant,
        lang: Lang,
    ) -> bool {
        if let Some(row_idx) = hovered_arrow_row {
            if self.active_jumplist_row == Some(row_idx) {
                self.jumplist_hover_candidate = None;
                return false;
            }
            match self.jumplist_hover_candidate {
                Some((cand_row, since)) if cand_row == row_idx => {
                    if now.saturating_duration_since(since)
                        >= Duration::from_millis(START_MENU_JUMPLIST_HOVER_MS)
                    {
                        self.jumplist_hover_candidate = None;
                        return self.open_jumplist_for_row(row_idx, lang);
                    }
                    false
                }
                _ => {
                    self.jumplist_hover_candidate = Some((row_idx, now));
                    false
                }
            }
        } else {
            self.jumplist_hover_candidate = None;
            if !keep_open
                && self.active_jumplist_row.is_some()
                && self.focus_zone != StartMenuFocusZone::JumpList
            {
                self.close_jumplist();
                return true;
            }
            false
        }
    }

    /// Resolve a clicked or keyboard-selected Jump List item (`0..6` = pinned/recent files, `6..` = tasks).
    pub fn activate_jumplist_item(
        &mut self,
        jidx: usize,
        elevated: bool,
    ) -> Option<Vec<String>> {
        if jidx < 6 {
            if let Some((_, _, _, path)) = self
                .compute_jumplist_file_rows()
                .into_iter()
                .find(|(idx, _, _, _)| *idx == jidx)
            {
                if let Some(key) = self.active_jumplist_key.clone() {
                    self.record_launch(&key);
                }
                self.close_menu();
                return Some(maybe_elevate_argv(vec!["xdg-open".into(), path], elevated));
            }
        }
        let task_idx = jidx.checked_sub(6)?;
        let argv = self.jumplist_tasks.get(task_idx)?.argv.clone();
        if let Some(key) = self.active_jumplist_key.clone() {
            self.record_launch(&key);
        }
        self.close_menu();
        Some(maybe_elevate_argv(argv, elevated))
    }

    pub fn push_search_char(&mut self, ch: char) {
        self.ensure_scanned();
        if self.search_query.chars().count() < 48 {
            self.search_query.push(ch);
            self.all_programs_mode = false;
            self.focus_zone = StartMenuFocusZone::Search;
            self.kbd_highlight_visible = true;
            self.left_scroll_offset = 0;
            self.close_jumplist();
            self.select_first_selectable(Lang::En);
        }
    }

    pub fn backspace_search(&mut self) {
        self.search_query.pop();
        self.left_scroll_offset = 0;
        self.select_first_selectable(Lang::En);
    }

    pub fn scroll_left(&mut self, delta_rows: isize, lang: Lang) {
        let rows = self.build_left_rows(lang);
        let max_scroll = rows.len().saturating_sub(1);
        let next = (self.left_scroll_offset as isize + delta_rows).clamp(0, max_scroll as isize) as usize;
        self.left_scroll_offset = next;
    }

    fn select_first_selectable(&mut self, lang: Lang) {
        let rows = self.build_left_rows(lang);
        self.selected_idx = rows
            .iter()
            .position(LeftListRow::is_selectable)
            .unwrap_or(0);
    }

    fn ensure_selected_in_view(&mut self, rows: &[LeftListRow], compact: bool) {
        if self.selected_idx < self.left_scroll_offset {
            self.left_scroll_offset = self.selected_idx;
            return;
        }
        while self.left_scroll_offset < self.selected_idx {
            let layout = compute_left_row_layout(rows, compact, self.left_scroll_offset);
            if layout.iter().any(|l| l.idx == self.selected_idx) {
                break;
            }
            self.left_scroll_offset += 1;
        }
    }

    /// Build the visible left-pane rows for the current mode (Pinned+MFU / Categorized Search / All Programs).
    pub fn build_left_rows(&self, lang: Lang) -> Vec<LeftListRow> {
        let q = self.search_query.trim().to_ascii_lowercase();
        if !q.is_empty() {
            let mut program_rows = Vec::new();
            // 1. Programs group: built-in Aero7 core items + scanned XDG `.desktop` apps
            for item in START_MENU_ITEMS {
                let lbl = t(lang, item.label_key);
                let sub = t(lang, item.subtitle_key);
                if lbl.to_ascii_lowercase().contains(&q)
                    || sub.to_ascii_lowercase().contains(&q)
                    || item.bin_name.to_ascii_lowercase().contains(&q)
                {
                    program_rows.push(LeftListRow::SearchResult {
                        app_key: Some(item.bin_name.to_string()),
                        label: lbl.to_string(),
                        subtitle: sub.to_string(),
                        icon_name: item.icon_name.to_string(),
                        argv: item.resolved_argv(),
                        accent_rgb: item.accent_rgb,
                    });
                }
            }
            for app in &self.desktop_apps {
                if program_rows.len() >= 5 {
                    break;
                }
                let loc = app.localized_name(lang);
                let hay = format!(
                    "{} {} {} {} {}",
                    loc, app.name_default, app.comment, app.keywords, app.id
                )
                .to_ascii_lowercase();
                if hay.contains(&q) {
                    let dup = program_rows.iter().any(|r| match r {
                        LeftListRow::SearchResult { label, .. } => label == loc,
                        _ => false,
                    });
                    if !dup {
                        program_rows.push(LeftListRow::SearchResult {
                            app_key: Some(app.id.clone()),
                            label: loc.to_string(),
                            subtitle: if app.comment.is_empty() {
                                app.id.clone()
                            } else {
                                app.comment.clone()
                            },
                            icon_name: if app.icon_name.is_empty() {
                                app.id.clone()
                            } else {
                                app.icon_name.clone()
                            },
                            argv: app.exec_argv.clone(),
                            accent_rgb: app.accent_rgb,
                        });
                    }
                }
            }

            // 2. Control Panel group
            let mut cp_rows = Vec::new();
            let cp_bin = resolve_bin_command("aero7-control-panel");
            for page in CONTROL_PANEL_PAGES {
                if cp_rows.len() >= 3 {
                    break;
                }
                let label = match lang {
                    Lang::ZhCn | Lang::ZhTw => page.label_zh,
                    _ => page.label_en,
                };
                let hay = format!(
                    "{} {} {} {}",
                    page.label_en, page.label_zh, page.keywords, page.page_id
                )
                .to_ascii_lowercase();
                if hay.contains(&q) {
                    cp_rows.push(LeftListRow::SearchResult {
                        app_key: Some("aero7-control-panel".to_string()),
                        label: label.to_string(),
                        subtitle: t(lang, "start.item.controlpanel").to_string(),
                        icon_name: page.icon_name.to_string(),
                        argv: vec![cp_bin.clone(), "--page".into(), page.page_id.into()],
                        accent_rgb: (0.16, 0.56, 0.84),
                    });
                }
            }

            // 3. Files group (recently-used.xbel + ~/Desktop + ~/Documents)
            let mut file_rows = Vec::new();
            for path in &self.indexed_files {
                if file_rows.len() >= 3 {
                    break;
                }
                let fname = path
                    .file_name()
                    .map(|s| s.to_string_lossy().into_owned())
                    .unwrap_or_default();
                let full = path.to_string_lossy().into_owned();
                if fname.to_ascii_lowercase().contains(&q) || full.to_ascii_lowercase().contains(&q) {
                    file_rows.push(LeftListRow::SearchResult {
                        app_key: None,
                        label: if fname.is_empty() { full.clone() } else { fname },
                        subtitle: path
                            .parent()
                            .map(|p| p.to_string_lossy().into_owned())
                            .unwrap_or_else(|| full.clone()),
                        icon_name: "text-x-generic".to_string(),
                        argv: vec!["xdg-open".into(), full],
                        accent_rgb: (0.42, 0.58, 0.78),
                    });
                }
            }

            // 4. Direct command fallback in Programs group
            if program_rows.len() < 5 {
                let parts: Vec<String> = self
                    .search_query
                    .split_whitespace()
                    .map(|s| s.to_string())
                    .collect();
                if !parts.is_empty() {
                    program_rows.push(LeftListRow::SearchResult {
                        app_key: None,
                        label: format!("{}: {}", t(lang, "start.run_command"), self.search_query.trim()),
                        subtitle: parts[0].clone(),
                        icon_name: "system-run".to_string(),
                        argv: parts,
                        accent_rgb: (0.24, 0.42, 0.64),
                    });
                }
            }

            let mut rows = Vec::new();
            if !program_rows.is_empty() {
                rows.push(LeftListRow::SearchHeader {
                    title_key: "start.search.programs_group",
                });
                rows.extend(program_rows);
            }
            if !cp_rows.is_empty() {
                rows.push(LeftListRow::SearchHeader {
                    title_key: "start.search.control_panel_group",
                });
                rows.extend(cp_rows);
            }
            if !file_rows.is_empty() {
                rows.push(LeftListRow::SearchHeader {
                    title_key: "start.search.files_group",
                });
                rows.extend(file_rows);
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
                    for app in apps.iter().take(12) {
                        rows.push(LeftListRow::CategoryApp {
                            app_key: app.id.clone(),
                            label: app.localized_name(lang).to_string(),
                            icon_name: if app.icon_name.is_empty() {
                                app.id.clone()
                            } else {
                                app.icon_name.clone()
                            },
                            argv: app.exec_argv.clone(),
                            accent_rgb: app.accent_rgb,
                        });
                    }
                }
            }
            return rows;
        }

        // Default Win7 Left Pane: Top Pinned apps + horizontal separator + dynamic MFU apps ranked by launch count
        let pinned_n = START_MENU_PINNED_COUNT.min(START_MENU_ITEMS.len());
        let mut rows: Vec<LeftListRow> = (0..pinned_n).map(LeftListRow::PinnedApp).collect();

        // Collect MFU candidates: remaining built-in items + launched XDG `.desktop` apps
        struct MfuCandidate {
            score: u64,
            tie_order: usize,
            row: LeftListRow,
            key: String,
        }
        let mut candidates: Vec<MfuCandidate> = Vec::new();
        for (idx, item) in START_MENU_ITEMS.iter().enumerate().skip(pinned_n) {
            let key = item.bin_name.to_string();
            let score = self.mfu_counts.get(&key).copied().unwrap_or(0);
            candidates.push(MfuCandidate {
                score,
                tie_order: idx,
                row: LeftListRow::MfuApp {
                    app_key: key.clone(),
                    label: t(lang, item.label_key).to_string(),
                    icon_name: item.icon_name.to_string(),
                    argv: item.resolved_argv(),
                    accent_rgb: item.accent_rgb,
                    builtin_idx: Some(idx),
                },
                key,
            });
        }
        for (d_idx, app) in self.desktop_apps.iter().enumerate() {
            let score = self.mfu_counts.get(&app.id).copied().unwrap_or(0);
            if score == 0 {
                continue;
            }
            let is_pinned = START_MENU_ITEMS
                .iter()
                .take(pinned_n)
                .any(|p| p.bin_name.eq_ignore_ascii_case(&app.id));
            if is_pinned || candidates.iter().any(|c| c.key.eq_ignore_ascii_case(&app.id)) {
                continue;
            }
            candidates.push(MfuCandidate {
                score,
                tie_order: 1000 + d_idx,
                row: LeftListRow::MfuApp {
                    app_key: app.id.clone(),
                    label: app.localized_name(lang).to_string(),
                    icon_name: if app.icon_name.is_empty() {
                        app.id.clone()
                    } else {
                        app.icon_name.clone()
                    },
                    argv: app.exec_argv.clone(),
                    accent_rgb: app.accent_rgb,
                    builtin_idx: None,
                },
                key: app.id.clone(),
            });
        }
        candidates.sort_by(|a, b| {
            b.score
                .cmp(&a.score)
                .then_with(|| a.tie_order.cmp(&b.tie_order))
        });

        if !candidates.is_empty() {
            rows.push(LeftListRow::Separator);
            for cand in candidates.into_iter().take(6) {
                rows.push(cand.row);
            }
        }
        rows
    }

    pub fn move_selection(&mut self, delta: isize, lang: Lang) {
        let rows = self.build_left_rows(lang);
        let selectable: Vec<usize> = rows
            .iter()
            .enumerate()
            .filter_map(|(i, r)| if r.is_selectable() { Some(i) } else { None })
            .collect();
        if selectable.is_empty() {
            self.selected_idx = 0;
            return;
        }
        let n = selectable.len() as isize;
        let cur_pos = selectable
            .iter()
            .position(|&i| i == self.selected_idx)
            .map(|p| p as isize)
            .unwrap_or(if delta < 0 { 0 } else { -1 });
        let next_pos = (((cur_pos + delta) % n) + n) % n;
        self.selected_idx = selectable[next_pos as usize];
        self.kbd_highlight_visible = true;
        let compact = !self.search_query.trim().is_empty() || self.all_programs_mode;
        self.ensure_selected_in_view(&rows, compact);
    }

    /// Cycle keyboard focus across the 4 primary Start Menu zones (`Search <-> LeftList <-> RightPlaces/JumpList <-> Shutdown`).
    pub fn focus_tab(&mut self, reverse: bool, lang: Lang) {
        self.kbd_highlight_visible = true;
        if self.shutdown_popup_open {
            self.shutdown_popup_open = false;
            self.focus_zone = if reverse {
                StartMenuFocusZone::Shutdown
            } else {
                StartMenuFocusZone::Search
            };
            return;
        }
        let right_zone = if self.active_jumplist_row.is_some() {
            StartMenuFocusZone::JumpList
        } else {
            StartMenuFocusZone::RightPlaces
        };
        self.focus_zone = match (self.focus_zone, reverse) {
            (StartMenuFocusZone::Search, false) => StartMenuFocusZone::LeftList,
            (StartMenuFocusZone::LeftList, false) => right_zone,
            (StartMenuFocusZone::RightPlaces | StartMenuFocusZone::JumpList, false) => {
                StartMenuFocusZone::Shutdown
            }
            (StartMenuFocusZone::Shutdown, false) => StartMenuFocusZone::Search,
            (StartMenuFocusZone::Search, true) => StartMenuFocusZone::Shutdown,
            (StartMenuFocusZone::Shutdown, true) => right_zone,
            (StartMenuFocusZone::RightPlaces | StartMenuFocusZone::JumpList, true) => {
                StartMenuFocusZone::LeftList
            }
            (StartMenuFocusZone::LeftList, true) => StartMenuFocusZone::Search,
            (StartMenuFocusZone::PowerPopup, _) => StartMenuFocusZone::Shutdown,
        };
        if self.focus_zone == StartMenuFocusZone::LeftList {
            let rows = self.build_left_rows(lang);
            if !rows
                .get(self.selected_idx)
                .map(LeftListRow::is_selectable)
                .unwrap_or(false)
            {
                self.select_first_selectable(lang);
            }
        }
    }

    /// Handle Up (`delta = -1`) or Down (`delta = +1`) inside the currently focused Start Menu zone.
    pub fn focus_vertical(&mut self, delta: isize, lang: Lang) {
        self.kbd_highlight_visible = true;
        match self.focus_zone {
            StartMenuFocusZone::Search => {
                if self.search_query.trim().is_empty() {
                    self.focus_zone = StartMenuFocusZone::LeftList;
                    let rows = self.build_left_rows(lang);
                    if delta > 0 {
                        self.select_first_selectable(lang);
                    } else {
                        self.selected_idx = rows
                            .iter()
                            .rposition(LeftListRow::is_selectable)
                            .unwrap_or(0);
                    }
                } else {
                    self.move_selection(delta, lang);
                }
            }
            StartMenuFocusZone::LeftList => {
                self.move_selection(delta, lang);
            }
            StartMenuFocusZone::RightPlaces => {
                let n = START_MENU_PLACES.len() as isize;
                if n > 0 {
                    self.selected_place_idx =
                        (((self.selected_place_idx as isize + delta) % n + n) % n) as usize;
                }
            }
            StartMenuFocusZone::JumpList => {
                let total = self.compute_jumplist_file_rows().len() + self.jumplist_tasks.len();
                if total > 0 {
                    let n = total as isize;
                    self.selected_jumplist_idx =
                        (((self.selected_jumplist_idx as isize + delta) % n + n) % n) as usize;
                }
            }
            StartMenuFocusZone::Shutdown => {
                if delta < 0 {
                    self.focus_zone = StartMenuFocusZone::RightPlaces;
                    self.selected_place_idx = START_MENU_PLACES.len().saturating_sub(1);
                } else if self.selected_shutdown_part == 1 {
                    self.shutdown_popup_open = true;
                    self.focus_zone = StartMenuFocusZone::PowerPopup;
                    self.selected_power_idx = 0;
                }
            }
            StartMenuFocusZone::PowerPopup => {
                let n = POWER_MENU_ITEMS.len() as isize;
                if n > 0 {
                    self.selected_power_idx =
                        (((self.selected_power_idx as isize + delta) % n + n) % n) as usize;
                }
            }
        }
    }

    /// Handle Left (`dir = -1`) or Right (`dir = +1`) across Start Menu focus zones & Jump Lists.
    pub fn focus_horizontal(&mut self, dir: isize, lang: Lang) {
        self.kbd_highlight_visible = true;
        if dir > 0 {
            match self.focus_zone {
                StartMenuFocusZone::LeftList => {
                    let rows = self.build_left_rows(lang);
                    if let Some(row) = rows.get(self.selected_idx) {
                        if self.row_has_jumplist(row) && self.open_jumplist_for_row(self.selected_idx, lang) {
                            self.focus_zone = StartMenuFocusZone::JumpList;
                            self.selected_jumplist_idx = 0;
                            return;
                        }
                        if let LeftListRow::CategoryHeader { cat_key, expanded: false, .. } = row {
                            self.expanded_category = Some(*cat_key);
                            return;
                        }
                    }
                    self.focus_zone = StartMenuFocusZone::RightPlaces;
                }
                StartMenuFocusZone::Search => {
                    if self.search_query.is_empty() {
                        self.focus_zone = StartMenuFocusZone::RightPlaces;
                    }
                }
                StartMenuFocusZone::Shutdown => {
                    if self.selected_shutdown_part == 0 {
                        self.selected_shutdown_part = 1;
                    } else {
                        self.shutdown_popup_open = true;
                        self.focus_zone = StartMenuFocusZone::PowerPopup;
                        self.selected_power_idx = 0;
                    }
                }
                StartMenuFocusZone::RightPlaces
                | StartMenuFocusZone::JumpList
                | StartMenuFocusZone::PowerPopup => {}
            }
        } else {
            match self.focus_zone {
                StartMenuFocusZone::PowerPopup => {
                    self.shutdown_popup_open = false;
                    self.focus_zone = StartMenuFocusZone::Shutdown;
                }
                StartMenuFocusZone::JumpList => {
                    self.close_jumplist();
                    self.focus_zone = StartMenuFocusZone::LeftList;
                }
                StartMenuFocusZone::RightPlaces => {
                    self.focus_zone = StartMenuFocusZone::LeftList;
                }
                StartMenuFocusZone::LeftList => {
                    if self.expanded_category.is_some() {
                        self.expanded_category = None;
                    } else if self.all_programs_mode {
                        self.all_programs_mode = false;
                        self.select_first_selectable(lang);
                    }
                }
                StartMenuFocusZone::Shutdown => {
                    if self.selected_shutdown_part == 1 {
                        self.selected_shutdown_part = 0;
                    } else {
                        self.focus_zone = StartMenuFocusZone::Search;
                    }
                }
                StartMenuFocusZone::Search => {}
            }
        }
    }

    /// Handle Escape hierarchically (`PowerPopup -> JumpList -> Search -> AllPrograms -> close menu`).
    /// Returns `true` if the Start Menu remains open, `false` if it closed.
    pub fn handle_escape(&mut self) -> bool {
        if self.shutdown_popup_open {
            self.shutdown_popup_open = false;
            self.focus_zone = StartMenuFocusZone::Shutdown;
            return true;
        }
        if self.active_jumplist_row.is_some() {
            self.close_jumplist();
            return true;
        }
        if !self.search_query.is_empty() {
            self.search_query.clear();
            self.left_scroll_offset = 0;
            self.focus_zone = StartMenuFocusZone::Search;
            return true;
        }
        if self.all_programs_mode {
            self.all_programs_mode = false;
            self.left_scroll_offset = 0;
            return true;
        }
        self.close_menu();
        false
    }

    /// Activate the currently focused zone element (with optional `Ctrl+Shift+Enter` `pkexec` elevation).
    pub fn activate_focused(&mut self, lang: Lang, elevated: bool) -> StartMenuActivation {
        match self.focus_zone {
            StartMenuFocusZone::Search | StartMenuFocusZone::LeftList => {
                let rows = self.build_left_rows(lang);
                let idx = if rows
                    .get(self.selected_idx)
                    .map(LeftListRow::is_selectable)
                    .unwrap_or(false)
                {
                    self.selected_idx
                } else if let Some(first) = rows.iter().position(LeftListRow::is_selectable) {
                    first
                } else {
                    return StartMenuActivation::None;
                };
                if let Some(argv) = self.activate_left_row_ex(idx, lang, elevated) {
                    StartMenuActivation::Launch(argv)
                } else {
                    StartMenuActivation::None
                }
            }
            StartMenuFocusZone::RightPlaces => {
                let idx = self.selected_place_idx;
                self.close_menu();
                if let Some(argv) = resolve_place_command(idx) {
                    StartMenuActivation::Launch(maybe_elevate_argv(argv, elevated))
                } else {
                    StartMenuActivation::None
                }
            }
            StartMenuFocusZone::JumpList => {
                let file_n = self.compute_jumplist_file_rows().len();
                let jidx = if self.selected_jumplist_idx < file_n {
                    self.selected_jumplist_idx
                } else {
                    6 + (self.selected_jumplist_idx - file_n)
                };
                if let Some(argv) = self.activate_jumplist_item(jidx, elevated) {
                    StartMenuActivation::Launch(argv)
                } else {
                    StartMenuActivation::None
                }
            }
            StartMenuFocusZone::Shutdown => {
                if self.selected_shutdown_part == 0 {
                    self.close_menu();
                    StartMenuActivation::Power(PowerMenuAction::ShutDown)
                } else {
                    self.shutdown_popup_open = true;
                    self.focus_zone = StartMenuFocusZone::PowerPopup;
                    self.selected_power_idx = 0;
                    StartMenuActivation::None
                }
            }
            StartMenuFocusZone::PowerPopup => {
                let act = POWER_MENU_ITEMS
                    .get(self.selected_power_idx)
                    .map(|(a, _)| *a)
                    .unwrap_or(PowerMenuAction::Lock);
                self.close_menu();
                StartMenuActivation::Power(act)
            }
        }
    }

    /// Resolve launch command (or toggle category) for the selected or clicked left-column row.
    #[cfg_attr(not(test), allow(dead_code))]
    pub fn activate_left_row(&mut self, idx: usize, lang: Lang) -> Option<Vec<String>> {
        self.activate_left_row_ex(idx, lang, false)
    }

    pub fn activate_left_row_ex(
        &mut self,
        idx: usize,
        lang: Lang,
        elevated: bool,
    ) -> Option<Vec<String>> {
        let rows = self.build_left_rows(lang);
        let row = rows.get(idx)?.clone();
        match row {
            LeftListRow::PinnedApp(pi) => {
                let item = START_MENU_ITEMS.get(pi)?;
                let argv = item.resolved_argv();
                self.record_launch(item.bin_name);
                self.close_menu();
                Some(maybe_elevate_argv(argv, elevated))
            }
            LeftListRow::MfuApp { app_key, argv, .. } => {
                self.record_launch(&app_key);
                self.close_menu();
                Some(maybe_elevate_argv(argv, elevated))
            }
            LeftListRow::CategoryApp { app_key, argv, .. } => {
                self.record_launch(&app_key);
                self.close_menu();
                Some(maybe_elevate_argv(argv, elevated))
            }
            LeftListRow::SearchResult { app_key, argv, .. } => {
                if let Some(key) = app_key {
                    self.record_launch(&key);
                } else if let Some(cmd0) = argv.first() {
                    let key = Path::new(cmd0)
                        .file_name()
                        .and_then(|s| s.to_str())
                        .unwrap_or(cmd0);
                    self.record_launch(key);
                }
                self.close_menu();
                Some(maybe_elevate_argv(argv, elevated))
            }
            LeftListRow::CategoryHeader { cat_key, .. } => {
                if self.expanded_category == Some(cat_key) {
                    self.expanded_category = None;
                } else {
                    self.expanded_category = Some(cat_key);
                }
                None
            }
            LeftListRow::Separator | LeftListRow::SearchHeader { .. } => None,
        }
    }
}

pub fn start_menu_rect(
    out_size: Size<i32, Logical>,
    bar_h: i32,
    edge: TaskbarEdge,
) -> Rectangle<i32, Logical> {
    let (x, y) = match edge {
        TaskbarEdge::Bottom => (0, (out_size.h - bar_h - START_MENU_H).max(START_MENU_AVATAR_PROTRUDE_PX + 8)),
        TaskbarEdge::Top => (0, (bar_h + 2).min((out_size.h - START_MENU_H - 16).max(START_MENU_AVATAR_PROTRUDE_PX + 8))),
        TaskbarEdge::Left => (bar_h, (START_MENU_AVATAR_PROTRUDE_PX + 12).min((out_size.h - START_MENU_H - 12).max(32))),
        TaskbarEdge::Right => ((out_size.w - bar_h - START_MENU_W).max(0), (START_MENU_AVATAR_PROTRUDE_PX + 12).min((out_size.h - START_MENU_H - 12).max(32))),
    };
    Rectangle::new(Point::from((x, y)), Size::from((START_MENU_W, START_MENU_H)))
}

/// Vertical Y origin of power popup row `idx` (accounting for 7px Win7 etched group separators after idx 1 and 3).
pub const fn power_popup_item_y(idx: usize) -> i32 {
    let sep_shift = if idx >= 4 {
        14
    } else if idx >= 2 {
        7
    } else {
        0
    };
    5 + (idx as i32) * SHUTDOWN_POPUP_ROW_H + sep_shift
}

/// Total logical height (excluding transparent drop-shadow pad) of the Win7 Start Menu power popup.
pub const fn power_popup_height() -> i32 {
    10 + (POWER_MENU_ITEMS.len() as i32) * SHUTDOWN_POPUP_ROW_H + 14
}

pub fn shutdown_popup_rect(menu_rect: Rectangle<i32, Logical>) -> Rectangle<i32, Logical> {
    let h = power_popup_height();
    let attach_x = menu_rect.loc.x + SHUTDOWN_BTN_X + SHUTDOWN_BTN_MAIN_W + SHUTDOWN_BTN_ARROW_W - 1;
    let attach_y = menu_rect.loc.y + SHUTDOWN_BTN_Y + SHUTDOWN_BTN_H - h;
    Rectangle::new(Point::from((attach_x, attach_y)), Size::from((SHUTDOWN_POPUP_W, h)))
}

/// Shared vertical row origin for the right-column Places list (including 7px/14px separator shifts),
/// guaranteeing 1:1 alignment between `render_menu()` and `hit_test_start_menu()`.
pub const fn start_menu_place_row_y(index: usize) -> i32 {
    let sep_shift = if index >= 5 {
        14
    } else if index >= 4 {
        7
    } else {
        0
    };
    74 + (index as i32) * 40 + sep_shift
}

/// Exact Jump List row layout constants shared by `render_menu()` and `hit_test_start_menu()`.
pub const START_MENU_JUMPLIST_RECENT_Y0: i32 = 88;
pub const START_MENU_JUMPLIST_ROW_STEP: i32 = 28;
pub const START_MENU_JUMPLIST_TASK0_Y: i32 = 302;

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
            let rel_y = p.y - sp.loc.y;
            for (idx, (act, _)) in POWER_MENU_ITEMS.iter().enumerate() {
                let iy = power_popup_item_y(idx);
                if rel_y >= iy && rel_y < iy + SHUTDOWN_POPUP_ROW_H {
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
    let searching = !menu.search_query.trim().is_empty();
    let compact_rows = searching || menu.all_programs_mode;
    let layout = compute_left_row_layout(&rows, compact_rows, menu.left_scroll_offset);

    // Left white list region: x=10..270, y=12..458
    if (10..=270).contains(&lx) && (12..=458).contains(&ly) {
        for item in &layout {
            if ly >= item.y && ly < item.y + item.h {
                if let Some(row) = rows.get(item.idx) {
                    if !row.is_selectable() {
                        return StartMenuHit::InsideMenu;
                    }
                    if !compact_rows && lx >= 234 && menu.row_has_jumplist(row) {
                        return StartMenuHit::LeftJumpArrow(item.idx);
                    }
                    return StartMenuHit::LeftRow(item.idx);
                }
            }
        }
    }
    // All Programs / Back toggle bar: x=10..270, y=460..496
    if (10..=270).contains(&lx) && (460..=496).contains(&ly) {
        return StartMenuHit::ToggleAllPrograms;
    }
    // Search input box inside integrated Win7 footer: x=16..264, y=506..542
    if (14..=266).contains(&lx) && (506..=542).contains(&ly) {
        if !menu.search_query.is_empty() && lx >= 238 {
            return StartMenuHit::ClearSearch;
        }
        return StartMenuHit::SearchBox;
    }
    // Right column: if Jump List overlay is active, hit-test its pinned/recent file rows and task (`y=302+k*28`) rows (SM2-07)
    if (menu.active_jumplist_row.is_some() || menu.active_jumplist_app.is_some())
        && (274..=438).contains(&lx)
        && (56..=492).contains(&ly)
    {
        for (jidx, ry, _, _) in menu.compute_jumplist_file_rows() {
            if ly >= ry && ly < ry + START_MENU_JUMPLIST_ROW_STEP {
                if lx >= 406 {
                    return StartMenuHit::JumpListPinToggle(jidx);
                }
                return StartMenuHit::JumpListItem(jidx);
            }
        }
        let task_count = menu.jumplist_tasks.len().min(4) as i32;
        let task_end = START_MENU_JUMPLIST_TASK0_Y + task_count * START_MENU_JUMPLIST_ROW_STEP;
        if ly >= START_MENU_JUMPLIST_TASK0_Y && ly < task_end {
            let tidx = ((ly - START_MENU_JUMPLIST_TASK0_Y) / START_MENU_JUMPLIST_ROW_STEP) as usize;
            return StartMenuHit::JumpListItem(6 + tidx);
        }
        return StartMenuHit::InsideMenu;
    }
    // Right translucent Places column: exact match with `start_menu_place_row_y()` including 7px/14px separator shifts!
    if (278..=436).contains(&lx) {
        for idx in 0..START_MENU_PLACES.len() {
            let py = start_menu_place_row_y(idx);
            if ly >= py - 5 && ly <= py + 27 {
                return StartMenuHit::PlaceIndex(idx);
            }
        }
    }
    // Unified Win7 Split Shutdown button (zero gap between main and chevron wings)
    let split_x = SHUTDOWN_BTN_X + SHUTDOWN_BTN_MAIN_W;
    let btn_right = split_x + SHUTDOWN_BTN_ARROW_W;
    if (SHUTDOWN_BTN_X..=split_x).contains(&lx)
        && (SHUTDOWN_BTN_Y..=(SHUTDOWN_BTN_Y + SHUTDOWN_BTN_H)).contains(&ly)
    {
        return StartMenuHit::ShutdownPrimary;
    }
    if ((split_x + 1)..=btn_right).contains(&lx)
        && (SHUTDOWN_BTN_Y..=(SHUTDOWN_BTN_Y + SHUTDOWN_BTN_H)).contains(&ly)
    {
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

/// Draw crisp pure-white Win7 Start Menu right-pane text with delicate vertical drop shadow
/// (clean contrast over the smoked slate-blue StartPanelPriv glass, without heavy dark outlines).
#[allow(clippy::too_many_arguments)]
unsafe fn draw_start_glass_text(
    f: &ShellCairoFns,
    cr: *mut std::ffi::c_void,
    text: &str,
    font_str: &str,
    x: f64,
    y: f64,
    max_w_px: i32,
    align: std::ffi::c_int,
) {
    draw_pango_aligned(f, cr, text, font_str, x, y + 1.0, max_w_px, align, (0.0, 0.03, 0.08, 0.48));
    draw_pango_aligned(f, cr, text, font_str, x, y, max_w_px, align, (1.0, 1.0, 1.0, 0.99));
}

/// Draw a glossy Win7 sky-blue 2-stop menu item selection capsule (left program list, Jump List, power popup).
unsafe fn paint_win7_light_row_hover(
    f: &ShellCairoFns,
    cr: *mut std::ffi::c_void,
    x: f64,
    y: f64,
    w: f64,
    h: f64,
    radius: f64,
) {
    path_rounded_rect(f, cr, x, y, w, h, radius);
    fill_linear_gradient(
        f,
        cr,
        0.0,
        y,
        0.0,
        y + h,
        &[
            (0.00, 0.955, 0.982, 1.000, 0.96),
            (0.48, 0.895, 0.955, 1.000, 0.96),
            (0.52, 0.835, 0.925, 0.998, 0.96),
            (1.00, 0.865, 0.942, 0.998, 0.96),
        ],
        false,
    );
    // Crisp 1px inner top/full white specular bevel
    path_rounded_rect(f, cr, x + 1.0, y + 1.0, (w - 2.0).max(2.0), (h - 2.0).max(2.0), (radius - 0.8).max(1.0));
    stroke_linear_gradient(
        f,
        cr,
        0.0,
        y + 1.0,
        0.0,
        y + h - 1.0,
        1.0,
        &[
            (0.00, 1.0, 1.0, 1.0, 0.92),
            (1.00, 1.0, 1.0, 1.0, 0.52),
        ],
        false,
    );
    // Crisp 1px sky-blue outer border
    path_rounded_rect(f, cr, x + 0.5, y + 0.5, (w - 1.0).max(2.0), (h - 1.0).max(2.0), radius);
    (f.set_rgba)(cr, 0.62, 0.79, 0.97, 0.96);
    (f.set_lw)(cr, 1.0);
    (f.stroke)(cr);
}

/// Draw a pixel-exact Win7 Start Menu right-column Places hover glass capsule
/// (neutral achromatic 2-tier 50% horizon split: misty bright upper glass + deep smoky lower glass
/// + elliptical bottom glow + 1px inner bright bevel + 1px dark outer hairline + 1px outer white halo).
unsafe fn paint_win7_place_hover_capsule(
    f: &ShellCairoFns,
    cr: *mut std::ffi::c_void,
    x: f64,
    y: f64,
    w: f64,
    h: f64,
) {
    let bx = x + 1.5;
    let by = y + 1.5;
    let bw = (w - 3.0).max(8.0);
    let bh = (h - 3.0).max(8.0);
    let r_out = 3.0;
    let split_y = (by + bh * 0.50).round();

    // 1. Subtle 1px outer white etched-on-glass catchlight halo
    (f.save)(cr);
    path_rounded_rect(f, cr, bx - 1.0, by - 1.0, bw + 2.0, bh + 2.0, r_out + 1.0);
    stroke_linear_gradient(
        f,
        cr,
        0.0,
        by - 1.0,
        0.0,
        by + bh + 1.0,
        1.0,
        &[
            (0.0, 1.0, 1.0, 1.0, 0.20),
            (0.5, 1.0, 1.0, 1.0, 0.14),
            (1.0, 1.0, 1.0, 1.0, 0.18),
        ],
        false,
    );
    (f.restore)(cr);

    // 2. Clipped interior: exact 50% 2-tier Aero glass horizon
    (f.save)(cr);
    path_rounded_rect(f, cr, bx + 0.5, by + 0.5, bw - 1.0, bh - 1.0, r_out - 0.5);
    (f.clip)(cr);

    let upper_h = (split_y - by).max(1.0);
    let lower_h = ((by + bh) - split_y).max(1.0);

    // Upper half: misty bright frosted-white specular sheen
    (f.rect)(cr, bx, by, bw, upper_h);
    fill_linear_gradient(
        f,
        cr,
        0.0,
        by,
        0.0,
        split_y,
        &[
            (0.00, 1.0, 1.0, 1.0, 0.32),
            (0.30, 1.0, 1.0, 1.0, 0.23),
            (1.00, 1.0, 1.0, 1.0, 0.11),
        ],
        false,
    );

    // Lower half: crisp step-down into deep smoky dark glass + soft bottom bounce
    (f.rect)(cr, bx, split_y, bw, lower_h);
    fill_linear_gradient(
        f,
        cr,
        0.0,
        split_y,
        0.0,
        by + bh,
        &[
            (0.00, 0.0, 0.0, 0.0, 0.40),
            (0.30, 0.0, 0.0, 0.0, 0.28),
            (0.74, 0.0, 0.0, 0.0, 0.00),
            (0.88, 1.0, 1.0, 1.0, 0.06),
            (1.00, 1.0, 1.0, 1.0, 0.16),
        ],
        false,
    );

    // Subtle elliptical bottom-center glass illumination bloom inside lower chamber
    (f.save)(cr);
    (f.rect)(cr, bx, split_y, bw, lower_h);
    (f.clip)(cr);
    (f.translate)(cr, bx + bw * 0.5, by + bh);
    (f.scale)(cr, bw * 0.54, lower_h * 1.15);
    paint_radial_gradient(
        f,
        cr,
        0.0,
        0.0,
        0.0,
        0.0,
        0.0,
        1.0,
        &[
            (0.00, 1.0, 1.0, 1.0, 0.20),
            (0.55, 1.0, 1.0, 1.0, 0.07),
            (1.00, 1.0, 1.0, 1.0, 0.00),
        ],
    );
    (f.restore)(cr);
    (f.restore)(cr);

    // 3. Crisp 1px inner bright specular glass bevel
    (f.save)(cr);
    path_rounded_rect(f, cr, bx + 1.0, by + 1.0, bw - 2.0, bh - 2.0, (r_out - 1.0).max(1.5));
    stroke_linear_gradient(
        f,
        cr,
        0.0,
        by + 1.0,
        0.0,
        by + bh - 1.0,
        1.0,
        &[
            (0.00, 1.0, 1.0, 1.0, 0.44),
            (0.48, 1.0, 1.0, 1.0, 0.34),
            (0.52, 1.0, 1.0, 1.0, 0.26),
            (1.00, 1.0, 1.0, 1.0, 0.38),
        ],
        false,
    );
    (f.restore)(cr);

    // 4. Crisp 1px dark outer hairline border framing the glass capsule
    (f.save)(cr);
    path_rounded_rect(f, cr, bx, by, bw, bh, r_out);
    stroke_linear_gradient(
        f,
        cr,
        0.0,
        by,
        0.0,
        by + bh,
        1.0,
        &[
            (0.00, 0.0, 0.0, 0.0, 0.78),
            (0.50, 0.0, 0.0, 0.0, 0.82),
            (1.00, 0.0, 0.0, 0.0, 0.86),
        ],
        false,
    );
    (f.restore)(cr);
}

#[derive(Clone, Copy, PartialEq, Eq)]
enum PowerChamberMode {
    Normal,
    Partner,
    Hover,
    Pressed,
}

/// Paint the unified seamless Win7 Aero Glass Shutdown Split Button (main + chevron wing, zero gap),
/// complete with 4-stop optical glass horizon, bottom-center turquoise radial hover bloom,
/// independent 1px inner crystal bevels (3px bright|dark|bright seam), and pixel-snapped `▸` glyph.
#[allow(clippy::too_many_arguments)]
unsafe fn paint_win7_power_split_button(
    f: &ShellCairoFns,
    cr: *mut std::ffi::c_void,
    x: f64,
    y: f64,
    main_w: f64,
    arrow_w: f64,
    h: f64,
    left_hover: bool,
    right_hover: bool,
    popup_open: bool,
    label: &str,
) {
    let bx = x + 0.5;
    let by = y + 0.5;
    let bw = (main_w + arrow_w - 1.0).max(20.0);
    let bh = (h - 1.0).max(16.0);
    let r_out = 3.0;
    let split_x = (x + main_w).floor() + 0.5;

    let left_mode = if left_hover {
        PowerChamberMode::Hover
    } else if right_hover || popup_open {
        PowerChamberMode::Partner
    } else {
        PowerChamberMode::Normal
    };
    let right_mode = if popup_open {
        PowerChamberMode::Pressed
    } else if right_hover {
        PowerChamberMode::Hover
    } else if left_hover {
        PowerChamberMode::Partner
    } else {
        PowerChamberMode::Normal
    };

    // 1. Subtle 1px outer bottom/lower-side white etched-on-glass catchlight
    (f.save)(cr);
    path_rounded_rect(f, cr, bx - 0.5, by + 0.5, bw + 1.0, bh + 0.5, r_out + 0.5);
    stroke_linear_gradient(
        f,
        cr,
        0.0,
        by,
        0.0,
        by + bh + 1.0,
        1.0,
        &[
            (0.00, 1.0, 1.0, 1.0, 0.00),
            (0.55, 1.0, 1.0, 1.0, 0.12),
            (1.00, 1.0, 1.0, 1.0, 0.30),
        ],
        false,
    );
    (f.restore)(cr);

    // 2. Soft sky-cyan Aero outer aura strictly around the hovered segment
    let paint_outer_glow = |clip_x: f64, clip_w: f64| {
        (f.save)(cr);
        (f.rect)(cr, clip_x, by - 3.0, clip_w, bh + 6.0);
        (f.clip)(cr);
        path_rounded_rect(f, cr, bx - 1.0, by - 1.0, bw + 2.0, bh + 2.0, r_out + 1.0);
        (f.set_rgba)(cr, 0.46, 0.86, 1.0, 0.28);
        (f.set_lw)(cr, 1.8);
        (f.stroke)(cr);
        path_rounded_rect(f, cr, bx - 0.5, by - 0.5, bw + 1.0, bh + 1.0, r_out + 0.5);
        (f.set_rgba)(cr, 0.64, 0.92, 1.0, 0.54);
        (f.set_lw)(cr, 1.0);
        (f.stroke)(cr);
        (f.restore)(cr);
    };
    if left_mode == PowerChamberMode::Hover {
        paint_outer_glow(bx - 3.0, (split_x - (bx - 3.0)).max(1.0));
    }
    if right_mode == PowerChamberMode::Hover {
        paint_outer_glow(split_x, (bx + bw + 3.0 - split_x).max(1.0));
    }

    // 3. Optical 4-stop Aero glass horizon fill per chamber
    let paint_chamber_fill = |seg_x: f64, seg_w: f64, mode: PowerChamberMode| {
        (f.save)(cr);
        path_rounded_rect(f, cr, bx, by, bw, bh, r_out);
        (f.clip)(cr);
        (f.rect)(cr, seg_x, by, seg_w, bh);
        (f.clip)(cr);

        let cx = seg_x + seg_w * 0.5;
        let stops: [(f64, f64, f64, f64, f64); 5] = match mode {
            PowerChamberMode::Pressed => [
                (0.00, 0.06, 0.20, 0.38, 0.66),
                (0.46, 0.12, 0.34, 0.58, 0.54),
                (0.49, 0.03, 0.16, 0.35, 0.76),
                (0.84, 0.10, 0.38, 0.64, 0.64),
                (1.00, 0.38, 0.78, 0.98, 0.58),
            ],
            PowerChamberMode::Hover => [
                (0.00, 0.92, 0.98, 1.00, 0.66),
                (0.46, 0.56, 0.84, 1.00, 0.40),
                (0.49, 0.07, 0.42, 0.76, 0.58),
                (0.84, 0.15, 0.58, 0.88, 0.52),
                (1.00, 0.54, 0.90, 1.00, 0.72),
            ],
            PowerChamberMode::Partner => [
                (0.00, 0.94, 0.98, 1.00, 0.54),
                (0.46, 0.68, 0.86, 0.98, 0.30),
                (0.49, 0.14, 0.38, 0.62, 0.38),
                (0.84, 0.24, 0.54, 0.78, 0.36),
                (1.00, 0.68, 0.88, 1.00, 0.50),
            ],
            PowerChamberMode::Normal => [
                (0.00, 0.92, 0.98, 1.00, 0.50),
                (0.46, 0.66, 0.85, 0.98, 0.28),
                (0.49, 0.14, 0.38, 0.62, 0.36),
                (0.84, 0.24, 0.54, 0.78, 0.34),
                (1.00, 0.68, 0.88, 1.00, 0.46),
            ],
        };
        (f.rect)(cr, seg_x, by, seg_w, bh);
        fill_linear_gradient(f, cr, 0.0, by, 0.0, by + bh, &stops, false);

        match mode {
            PowerChamberMode::Hover => {
                let rad = (seg_w * 0.64).max(bh * 1.05);
                paint_radial_gradient(
                    f,
                    cr,
                    cx,
                    by + bh * 1.06,
                    1.0,
                    cx,
                    by + bh * 1.06,
                    rad,
                    &[
                        (0.00, 0.70, 0.96, 1.00, 0.82),
                        (0.46, 0.30, 0.78, 1.00, 0.40),
                        (1.00, 0.20, 0.66, 1.00, 0.00),
                    ],
                );
                (f.rect)(cr, seg_x, by, seg_w, bh * 0.47);
                fill_linear_gradient(
                    f,
                    cr,
                    0.0,
                    by,
                    0.0,
                    by + bh * 0.47,
                    &[(0.0, 1.0, 1.0, 1.0, 0.22), (1.0, 1.0, 1.0, 1.0, 0.03)],
                    false,
                );
            }
            PowerChamberMode::Pressed => {
                (f.rect)(cr, seg_x, by, seg_w, 5.0);
                fill_linear_gradient(
                    f,
                    cr,
                    0.0,
                    by,
                    0.0,
                    by + 5.0,
                    &[(0.0, 0.0, 0.04, 0.10, 0.56), (1.0, 0.0, 0.04, 0.10, 0.0)],
                    false,
                );
                (f.rect)(cr, seg_x, by, 3.5, bh);
                fill_linear_gradient(
                    f,
                    cr,
                    seg_x,
                    0.0,
                    seg_x + 3.5,
                    0.0,
                    &[(0.0, 0.0, 0.04, 0.10, 0.32), (1.0, 0.0, 0.04, 0.10, 0.0)],
                    false,
                );
                let rad = (seg_w * 0.58).max(bh * 0.85);
                paint_radial_gradient(
                    f,
                    cr,
                    cx,
                    by + bh * 1.04,
                    1.0,
                    cx,
                    by + bh * 1.04,
                    rad,
                    &[(0.0, 0.48, 0.88, 1.00, 0.48), (1.0, 0.22, 0.64, 0.96, 0.0)],
                );
            }
            PowerChamberMode::Partner | PowerChamberMode::Normal => {
                let rad = (seg_w * 0.60).max(bh * 0.80);
                let a = if mode == PowerChamberMode::Partner { 0.22 } else { 0.15 };
                paint_radial_gradient(
                    f,
                    cr,
                    cx,
                    by + bh * 1.06,
                    1.0,
                    cx,
                    by + bh * 1.06,
                    rad,
                    &[(0.0, 0.86, 0.96, 1.00, a), (1.0, 0.86, 0.96, 1.00, 0.0)],
                );
            }
        }
        (f.restore)(cr);
    };
    paint_chamber_fill(bx, split_x - bx, left_mode);
    paint_chamber_fill(split_x, bx + bw - split_x, right_mode);

    // 4. Independent crisp 1px inner crystal bevels (iconic 3px bright | dark | bright split seam)
    let paint_inner_bevel = |rx: f64, ry: f64, rw: f64, rh: f64, rtl: f64, rtr: f64, rbr: f64, rbl: f64, mode: PowerChamberMode| {
        if rw < 2.0 || rh < 2.0 {
            return;
        }
        (f.save)(cr);
        path_rounded_rect_corners(f, cr, rx, ry, rw, rh, rtl, rtr, rbr, rbl);
        let stops: [(f64, f64, f64, f64, f64); 3] = match mode {
            PowerChamberMode::Hover => [
                (0.00, 1.00, 1.00, 1.00, 0.94),
                (0.48, 0.80, 0.95, 1.00, 0.66),
                (1.00, 0.86, 0.98, 1.00, 0.88),
            ],
            PowerChamberMode::Pressed => [
                (0.00, 0.46, 0.72, 0.92, 0.24),
                (0.50, 0.58, 0.82, 0.98, 0.36),
                (1.00, 0.76, 0.93, 1.00, 0.62),
            ],
            PowerChamberMode::Partner => [
                (0.00, 1.00, 1.00, 1.00, 0.78),
                (0.48, 0.92, 0.97, 1.00, 0.38),
                (1.00, 0.84, 0.95, 1.00, 0.52),
            ],
            PowerChamberMode::Normal => [
                (0.00, 1.00, 1.00, 1.00, 0.80),
                (0.48, 1.00, 1.00, 1.00, 0.34),
                (1.00, 0.86, 0.96, 1.00, 0.52),
            ],
        };
        stroke_linear_gradient(f, cr, 0.0, ry, 0.0, ry + rh, 1.0, &stops, false);
        (f.restore)(cr);
    };
    paint_inner_bevel(bx + 1.0, by + 1.0, (split_x - bx) - 2.0, bh - 2.0, 2.0, 0.0, 0.0, 2.0, left_mode);
    paint_inner_bevel(split_x + 1.0, by + 1.0, (bx + bw - split_x) - 2.0, bh - 2.0, 0.0, 2.0, 2.0, 0.0, right_mode);

    // 5. Crisp 1px vertical etched split divider seam
    let seam_active = matches!(left_mode, PowerChamberMode::Hover | PowerChamberMode::Pressed)
        || matches!(right_mode, PowerChamberMode::Hover | PowerChamberMode::Pressed);
    let seam_stops: [(f64, f64, f64, f64, f64); 3] = if seam_active {
        [
            (0.0, 0.04, 0.20, 0.38, 0.74),
            (0.5, 0.02, 0.14, 0.28, 0.92),
            (1.0, 0.04, 0.20, 0.38, 0.78),
        ]
    } else {
        [
            (0.0, 0.02, 0.08, 0.16, 0.64),
            (0.5, 0.01, 0.05, 0.12, 0.86),
            (1.0, 0.02, 0.08, 0.16, 0.70),
        ]
    };
    (f.new_path)(cr);
    (f.move_to)(cr, split_x, by + 0.5);
    (f.line_to)(cr, split_x, by + bh - 0.5);
    stroke_linear_gradient(f, cr, 0.0, by, 0.0, by + bh, 1.0, &seam_stops, false);

    // 6. Unified 1px dark outer hairline (with per-half active tinting)
    let paint_outer_stroke = |clip_x: f64, clip_w: f64, mode: PowerChamberMode| {
        (f.save)(cr);
        (f.rect)(cr, clip_x, by - 2.0, clip_w, bh + 4.0);
        (f.clip)(cr);
        path_rounded_rect(f, cr, bx, by, bw, bh, r_out);
        let rim_stops: [(f64, f64, f64, f64, f64); 2] =
            if matches!(mode, PowerChamberMode::Hover | PowerChamberMode::Pressed) {
                [(0.0, 0.06, 0.26, 0.48, 0.86), (1.0, 0.04, 0.18, 0.36, 0.92)]
            } else {
                [(0.0, 0.02, 0.07, 0.14, 0.68), (1.0, 0.01, 0.05, 0.10, 0.82)]
            };
        stroke_linear_gradient(f, cr, 0.0, by, 0.0, by + bh, 1.0, &rim_stops, false);
        (f.restore)(cr);
    };
    paint_outer_stroke(bx - 2.0, (split_x - (bx - 2.0)).max(1.0), left_mode);
    paint_outer_stroke(split_x, (bx + bw + 2.0 - split_x).max(1.0), right_mode);

    // 7. Crisp centered white label (`关机` / `Shut down`)
    draw_start_glass_text(
        f,
        cr,
        label,
        "Segoe UI, Microsoft YaHei, Noto Sans CJK SC, Sans 9",
        bx + 3.0,
        by + 5.5,
        (split_x - bx - 6.0).round() as i32,
        1,
    );

    // 8. Pixel-snapped Win7 white right-pointing vector triangle arrow inside right wing
    let right_inner_w = (bx + bw) - split_x;
    let half_h = 4.0f64;
    let tip_w = 4.4f64;
    let ax = (split_x + (right_inner_w - tip_w) * 0.5).round() + 0.2;
    let ay = (by + bh * 0.5).round() + if right_mode == PowerChamberMode::Pressed { 0.5 } else { 0.0 };

    let trace_arrow = |dx: f64, dy: f64| {
        (f.new_path)(cr);
        (f.move_to)(cr, ax + dx, ay - half_h + dy);
        (f.line_to)(cr, ax + tip_w + dx, ay + dy);
        (f.line_to)(cr, ax + dx, ay + half_h + dy);
        (f.close_path)(cr);
    };
    (f.save)(cr);
    (f.set_line_join)(cr, 0); // CAIRO_LINE_JOIN_MITER
    trace_arrow(0.0, 1.0);
    (f.set_rgba)(cr, 0.0, 0.05, 0.12, 0.72);
    (f.fill)(cr);

    trace_arrow(0.0, 0.0);
    (f.set_rgba)(cr, 0.0, 0.06, 0.14, 0.50);
    (f.set_lw)(cr, 1.3);
    (f.stroke_preserve)(cr);

    let arrow_a = if matches!(right_mode, PowerChamberMode::Hover | PowerChamberMode::Pressed) {
        1.0
    } else {
        0.96
    };
    (f.set_rgba)(cr, 1.0, 1.0, 1.0, arrow_a);
    (f.fill)(cr);
    (f.restore)(cr);
}

/// Paint authentic Win7 dual-layer protruding crystal glass avatar bezel natively in Cairo
/// (soft drop shadow + upper-left specular reflection + recessed dark inner photo rim + EVEN_ODD crystal bezel).
unsafe fn paint_win7_avatar_bezel(
    f: &ShellCairoFns,
    cr: *mut std::ffi::c_void,
    fx: f64,
    fy: f64,
    sz: f64,
    alpha: f64,
) {
    if alpha <= 0.01 {
        return;
    }
    let inset = 6.0;
    let inner = (sz - inset * 2.0).max(8.0);

    // 1. Diagonal glass specular reflection across upper-left of portrait
    (f.save)(cr);
    path_rounded_rect(f, cr, fx + inset, fy + inset, inner, inner, 3.5);
    (f.clip)(cr);
    (f.rect)(cr, fx + inset, fy + inset, inner, inner);
    fill_linear_gradient(
        f,
        cr,
        fx + inset,
        fy + inset,
        fx + inset + inner * 0.78,
        fy + inset + inner * 0.74,
        &[
            (0.00, 1.0, 1.0, 1.0, 0.40 * alpha),
            (0.42, 0.92, 0.98, 1.0, 0.14 * alpha),
            (0.46, 1.0, 1.0, 1.0, 0.0),
            (1.00, 1.0, 1.0, 1.0, 0.0),
        ],
        false,
    );
    // Recessed inner dark border around photo cutout
    path_rounded_rect(f, cr, fx + inset + 0.5, fy + inset + 0.5, inner - 1.0, inner - 1.0, 3.0);
    (f.set_rgba)(cr, 0.04, 0.12, 0.24, 0.66 * alpha);
    (f.set_lw)(cr, 1.0);
    (f.stroke)(cr);
    (f.restore)(cr);

    // 2. Win7 dual-layer crystal glass frame rim (cut out photo interior via CAIRO_FILL_RULE_EVEN_ODD = 1)
    (f.save)(cr);
    (f.set_fill_rule)(cr, 1);
    (f.new_path)(cr);
    path_rounded_rect(f, cr, fx + 1.0, fy + 1.0, sz - 2.0, sz - 2.0, 6.5);
    path_rounded_rect(f, cr, fx + inset, fy + inset, inner, inner, 3.0);
    fill_linear_gradient(
        f,
        cr,
        0.0,
        fy + 1.0,
        0.0,
        fy + sz - 1.0,
        &[
            (0.00, 0.98, 0.995, 1.0, 0.88 * alpha),
            (0.44, 0.82, 0.93, 1.0, 0.58 * alpha),
            (0.50, 0.52, 0.74, 0.92, 0.54 * alpha),
            (1.00, 0.86, 0.95, 1.0, 0.78 * alpha),
        ],
        true,
    );
    fill_linear_gradient(
        f,
        cr,
        fx,
        fy,
        fx + sz * 0.68,
        fy + sz * 0.58,
        &[
            (0.00, 1.0, 1.0, 1.0, 0.44 * alpha),
            (0.46, 1.0, 1.0, 1.0, 0.08 * alpha),
            (0.52, 1.0, 1.0, 1.0, 0.0),
            (1.00, 1.0, 1.0, 1.0, 0.0),
        ],
        false,
    );
    (f.restore)(cr);

    // 3. Crisp 1px dark outer hairline + 1px luminous white inner specular bevel
    path_rounded_rect(f, cr, fx + 0.5, fy + 0.5, sz - 1.0, sz - 1.0, 7.0);
    (f.set_rgba)(cr, 0.03, 0.10, 0.20, 0.80 * alpha);
    (f.set_lw)(cr, 1.0);
    (f.stroke)(cr);

    path_rounded_rect(f, cr, fx + 1.5, fy + 1.5, sz - 3.0, sz - 3.0, 6.0);
    (f.set_rgba)(cr, 1.0, 1.0, 1.0, 0.92 * alpha);
    (f.set_lw)(cr, 1.0);
    (f.stroke)(cr);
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
        hovered_hit: StartMenuHit,
        lang: Lang,
    ) -> Option<&MemoryRenderBuffer> {
        let hov_shutdown: u8 = match hovered_hit {
            StartMenuHit::ShutdownPrimary => 1,
            StartMenuHit::ShutdownArrow => 2,
            _ => 0,
        };
        let hov_all_prog = matches!(hovered_hit, StartMenuHit::ToggleAllPrograms);
        let hov_jl: Option<usize> = match hovered_hit {
            StartMenuHit::JumpListItem(idx) | StartMenuHit::JumpListPinToggle(idx) => Some(idx),
            _ => None,
        };
        let hov_jl_pin: Option<usize> = match hovered_hit {
            StartMenuHit::JumpListPinToggle(idx) => Some(idx),
            _ => None,
        };
        let kbd_shutdown: u8 = if menu.kbd_highlight_visible && menu.focus_zone == StartMenuFocusZone::Shutdown {
            if menu.selected_shutdown_part == 0 { 1 } else { 2 }
        } else {
            0
        };
        let eff_shutdown = if hov_shutdown != 0 { hov_shutdown } else { kbd_shutdown };
        let kbd_place: Option<usize> = if menu.kbd_highlight_visible && menu.focus_zone == StartMenuFocusZone::RightPlaces {
            Some(menu.selected_place_idx)
        } else {
            None
        };
        let eff_place = hovered_place.or(kbd_place);
        let jl_file_rows = menu.compute_jumplist_file_rows();
        let file_n = jl_file_rows.len();
        let kbd_jl: Option<usize> = if menu.kbd_highlight_visible && menu.focus_zone == StartMenuFocusZone::JumpList {
            if menu.selected_jumplist_idx < file_n {
                Some(menu.selected_jumplist_idx)
            } else {
                Some(6 + (menu.selected_jumplist_idx - file_n))
            }
        } else {
            None
        };
        let eff_jl = hov_jl.or(kbd_jl);
        let sig = format!(
            "{:?}|{:?}|{}|{}|{:?}|{:?}|{}|{}|{:?}|{}|{}|{}|{:?}|{}|{}|{:?}|{:.2}|{:?}|{:?}|{:?}|{}|{}|{}|{}|{}|{:?}|{}",
            hovered_row,
            eff_place,
            eff_shutdown,
            hov_all_prog as u8,
            eff_jl,
            hov_jl_pin,
            lang.code(),
            menu.all_programs_mode as u8,
            menu.expanded_category,
            menu.search_query,
            menu.selected_idx,
            menu.left_scroll_offset,
            menu.focus_zone,
            menu.kbd_highlight_visible as u8,
            menu.shutdown_popup_open as u8,
            menu.morph_icon_name,
            menu.morph_alpha,
            menu.active_jumplist_app,
            menu.active_jumplist_row,
            menu.jumplist_pinned_files,
            menu.jumplist_recent_files.len(),
            menu.jumplist_tasks.len(),
            menu.mfu_counts.values().sum::<u64>(),
            menu.avatar_cache.is_some() as u8,
            cleartype_dpi(),
            menu.desktop_dirs_fingerprint,
            menu.desktop_apps.len()
        );
        if sig == self.last_sig && self.menu_buf.is_some() {
            return self.menu_buf.as_ref();
        }
        let rows = menu.build_left_rows(lang);
        let compact = !menu.search_query.trim().is_empty() || menu.all_programs_mode;
        let layout = compute_left_row_layout(&rows, compact, menu.left_scroll_offset);
        let oy = START_MENU_AVATAR_PROTRUDE_PX as f64;
        let total_h = START_MENU_H + START_MENU_AVATAR_PROTRUDE_PX;

        self.menu_buf = render_to_memory_buffer(START_MENU_W, total_h, |f, cr| unsafe {
            // Translate all menu body coordinates down by `START_MENU_AVATAR_PROTRUDE_PX` (28px),
            // leaving y=0..28 transparent above the glass rim so the 72x72 crystal avatar protrudes cleanly!
            (f.save)(cr);
            (f.translate)(cr, 0.0, oy);

            // =========================================================================
            // 1. Unified Left Win7 White Programs Card + Integrated Ice-Blue Search Pane
            //    (`x=8..272, y=8..551`, matching Win7 SP1 8px glass rim & integrated footer)
            // =========================================================================
            let card_x = 8.0;
            let card_y = 8.0;
            let card_w = 264.0;
            let card_h = 543.0;
            let footer_y = 499.0;

            // Subtle 1px outer etched white catchlight halo around the left card
            path_rounded_rect(f, cr, card_x - 0.5, card_y - 0.5, card_w + 1.0, card_h + 1.0, 4.5);
            (f.set_rgba)(cr, 1.0, 1.0, 1.0, 0.24);
            (f.set_lw)(cr, 1.0);
            (f.stroke)(cr);

            // Pure white upper programs interior clipped to card rounded corners
            (f.save)(cr);
            path_rounded_rect(f, cr, card_x, card_y, card_w, card_h, 4.0);
            (f.clip)(cr);

            (f.rect)(cr, card_x, card_y, card_w, footer_y - card_y);
            (f.set_rgba)(cr, 1.0, 1.0, 1.0, 0.99);
            (f.fill)(cr);

            // Integrated Win7 Ice-Blue-Silver Search Footer (`#EBF3FD -> #DCE6F4`)
            (f.rect)(cr, card_x, footer_y, card_w, card_y + card_h - footer_y);
            fill_linear_gradient(
                f,
                cr,
                0.0,
                footer_y,
                0.0,
                card_y + card_h,
                &[
                    (0.0, 0.922, 0.953, 0.992, 0.99),
                    (1.0, 0.863, 0.902, 0.957, 0.99),
                ],
                false,
            );
            // Crisp 1px top divider `#C5D6EA` + 1px inner white bevel
            (f.rect)(cr, card_x, footer_y, card_w, 1.0);
            (f.set_rgba)(cr, 0.773, 0.839, 0.918, 1.0);
            (f.fill)(cr);
            (f.rect)(cr, card_x, footer_y + 1.0, card_w, 1.0);
            (f.set_rgba)(cr, 1.0, 1.0, 1.0, 0.82);
            (f.fill)(cr);

            // Program rows inside left white card
            if rows.is_empty() && !menu.search_query.trim().is_empty() {
                draw_pango_text(
                    f,
                    cr,
                    t(lang, "start.no_results"),
                    "Segoe UI, Microsoft YaHei, Noto Sans CJK SC, Sans Italic 9",
                    20.0,
                    28.0,
                    236,
                    (0.36, 0.44, 0.54, 0.94),
                );
            } else {
                let kbd_left_active = (menu.kbd_highlight_visible
                    && matches!(menu.focus_zone, StartMenuFocusZone::LeftList | StartMenuFocusZone::Search))
                    || !menu.search_query.trim().is_empty();
                for entry in &layout {
                    let idx = entry.idx;
                    let Some(row) = rows.get(idx) else { continue };
                    let ry = entry.y as f64;
                    let row_h = entry.h as f64;
                    let highlighted = row.is_selectable()
                        && (hovered_row == Some(idx) || (kbd_left_active && menu.selected_idx == idx));
                    if highlighted {
                        paint_win7_light_row_hover(f, cr, 12.0, ry + 1.0, 256.0, row_h - 2.0, 3.0);
                    }
                    match row {
                        LeftListRow::Separator => {
                            let sy = ry + (row_h * 0.5).floor();
                            (f.rect)(cr, 16.0, sy, 248.0, 1.0);
                            fill_linear_gradient(
                                f,
                                cr,
                                16.0,
                                0.0,
                                264.0,
                                0.0,
                                &[
                                    (0.00, 0.74, 0.81, 0.90, 0.0),
                                    (0.12, 0.74, 0.81, 0.90, 0.92),
                                    (0.88, 0.74, 0.81, 0.90, 0.92),
                                    (1.00, 0.74, 0.81, 0.90, 0.0),
                                ],
                                false,
                            );
                        }
                        LeftListRow::SearchHeader { title_key } => {
                            draw_pango_text(
                                f,
                                cr,
                                t(lang, title_key),
                                "Segoe UI, Microsoft YaHei, Noto Sans CJK SC, Sans Bold 8.5",
                                18.0,
                                ry + 3.0,
                                150,
                                (0.12, 0.34, 0.62, 0.96),
                            );
                            (f.rect)(cr, 108.0, ry + 11.0, 152.0, 1.0);
                            (f.set_rgba)(cr, 0.78, 0.85, 0.94, 0.90);
                            (f.fill)(cr);
                        }
                        LeftListRow::PinnedApp(pi) => {
                            let item = &START_MENU_ITEMS[*pi];
                            if let Some(ic) = load_theme_icon(item.icon_name, 32)
                                .or_else(|| load_theme_icon(item.bin_name, 32))
                            {
                                draw_argb32_surface(f, cr, ic.w, ic.h, &ic.argb, 18.0, ry + 7.0, 32.0, 32.0, 1.0);
                            } else {
                                path_rounded_rect(f, cr, 18.0, ry + 7.0, 32.0, 32.0, 4.0);
                                (f.set_rgba)(cr, item.accent_rgb.0, item.accent_rgb.1, item.accent_rgb.2, 0.95);
                                (f.fill_preserve)(cr);
                                (f.set_rgba)(cr, 1.0, 1.0, 1.0, 0.72);
                                (f.set_lw)(cr, 1.0);
                                (f.stroke)(cr);
                            }
                            let has_jl = menu.row_has_jumplist(row);
                            draw_pango_text(
                                f,
                                cr,
                                t(lang, item.label_key),
                                "Segoe UI, Microsoft YaHei, Noto Sans CJK SC, Sans 9",
                                58.0,
                                ry + 14.0,
                                if has_jl { 168 } else { 202 },
                                (0.08, 0.11, 0.16, 0.98),
                            );
                            if has_jl {
                                let jl_open = menu.active_jumplist_row == Some(idx)
                                    || menu.active_jumplist_app == Some(*pi);
                                if highlighted || jl_open {
                                    (f.rect)(cr, 234.0, ry + 4.0, 1.0, row_h - 8.0);
                                    (f.set_rgba)(cr, 0.62, 0.79, 0.96, 0.90);
                                    (f.fill)(cr);
                                }
                                let ax = 248.0;
                                let ay = ry + row_h * 0.5;
                                (f.new_path)(cr);
                                (f.move_to)(cr, ax, ay - 3.5);
                                (f.line_to)(cr, ax + 4.0, ay);
                                (f.line_to)(cr, ax, ay + 3.5);
                                (f.close_path)(cr);
                                if jl_open {
                                    (f.set_rgba)(cr, 0.06, 0.34, 0.74, 0.98);
                                } else {
                                    (f.set_rgba)(cr, 0.18, 0.24, 0.30, 0.88);
                                }
                                (f.fill)(cr);
                            }
                        }
                        LeftListRow::MfuApp {
                            app_key,
                            label,
                            icon_name,
                            accent_rgb,
                            ..
                        } => {
                            if let Some(ic) = load_theme_icon(icon_name, 32)
                                .or_else(|| load_theme_icon(app_key, 32))
                            {
                                draw_argb32_surface(f, cr, ic.w, ic.h, &ic.argb, 18.0, ry + 7.0, 32.0, 32.0, 1.0);
                            } else {
                                path_rounded_rect(f, cr, 18.0, ry + 7.0, 32.0, 32.0, 4.0);
                                (f.set_rgba)(cr, accent_rgb.0, accent_rgb.1, accent_rgb.2, 0.95);
                                (f.fill_preserve)(cr);
                                (f.set_rgba)(cr, 1.0, 1.0, 1.0, 0.72);
                                (f.set_lw)(cr, 1.0);
                                (f.stroke)(cr);
                            }
                            let has_jl = menu.row_has_jumplist(row);
                            draw_pango_text(
                                f,
                                cr,
                                label,
                                "Segoe UI, Microsoft YaHei, Noto Sans CJK SC, Sans 9",
                                58.0,
                                ry + 14.0,
                                if has_jl { 168 } else { 202 },
                                (0.08, 0.11, 0.16, 0.98),
                            );
                            if has_jl {
                                let jl_open = menu.active_jumplist_row == Some(idx);
                                if highlighted || jl_open {
                                    (f.rect)(cr, 234.0, ry + 4.0, 1.0, row_h - 8.0);
                                    (f.set_rgba)(cr, 0.62, 0.79, 0.96, 0.90);
                                    (f.fill)(cr);
                                }
                                let ax = 248.0;
                                let ay = ry + row_h * 0.5;
                                (f.new_path)(cr);
                                (f.move_to)(cr, ax, ay - 3.5);
                                (f.line_to)(cr, ax + 4.0, ay);
                                (f.line_to)(cr, ax, ay + 3.5);
                                (f.close_path)(cr);
                                if jl_open {
                                    (f.set_rgba)(cr, 0.06, 0.34, 0.74, 0.98);
                                } else {
                                    (f.set_rgba)(cr, 0.18, 0.24, 0.30, 0.88);
                                }
                                (f.fill)(cr);
                            }
                        }
                        LeftListRow::SearchResult {
                            label,
                            subtitle,
                            icon_name,
                            accent_rgb,
                            ..
                        } => {
                            if let Some(ic) = load_theme_icon(icon_name, 24) {
                                draw_argb32_surface(f, cr, ic.w, ic.h, &ic.argb, 18.0, ry + 5.0, 24.0, 24.0, 1.0);
                            } else {
                                path_rounded_rect(f, cr, 19.0, ry + 6.0, 22.0, 22.0, 3.0);
                                (f.set_rgba)(cr, accent_rgb.0, accent_rgb.1, accent_rgb.2, 0.95);
                                (f.fill)(cr);
                            }
                            draw_pango_text(
                                f,
                                cr,
                                label,
                                "Segoe UI, Microsoft YaHei, Noto Sans CJK SC, Sans Bold 9",
                                48.0,
                                ry + 2.0,
                                212,
                                (0.06, 0.12, 0.20, 0.98),
                            );
                            draw_pango_text(
                                f,
                                cr,
                                subtitle,
                                "Segoe UI, Microsoft YaHei, Noto Sans CJK SC, Sans 7.8",
                                48.0,
                                ry + 18.0,
                                212,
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
                            let fld_name = if *expanded { "folder-open" } else { "folder" };
                            if let Some(ic) = load_theme_icon(fld_name, 20)
                                .or_else(|| load_theme_icon("folder", 20))
                            {
                                draw_argb32_surface(f, cr, ic.w, ic.h, &ic.argb, 18.0, ry + 7.0, 20.0, 20.0, 1.0);
                            } else {
                                path_rounded_rect(f, cr, 19.0, ry + 8.0, 18.0, 18.0, 3.0);
                                (f.set_rgba)(cr, 0.94, 0.76, 0.22, 0.96);
                                (f.fill)(cr);
                            }
                            draw_pango_text(
                                f,
                                cr,
                                &txt,
                                "Segoe UI, Microsoft YaHei, Noto Sans CJK SC, Sans Bold 9",
                                44.0,
                                ry + 7.0,
                                216,
                                (0.08, 0.20, 0.36, 0.98),
                            );
                        }
                        LeftListRow::CategoryApp {
                            label,
                            icon_name,
                            accent_rgb,
                            ..
                        } => {
                            if let Some(ic) = load_theme_icon(icon_name, 20) {
                                draw_argb32_surface(f, cr, ic.w, ic.h, &ic.argb, 26.0, ry + 7.0, 20.0, 20.0, 1.0);
                            } else {
                                draw_circle(f, cr, 36.0, ry + 17.0, 6.0, (accent_rgb.0, accent_rgb.1, accent_rgb.2, 0.95));
                            }
                            draw_pango_text(
                                f,
                                cr,
                                label,
                                "Segoe UI, Microsoft YaHei, Noto Sans CJK SC, Sans 9",
                                52.0,
                                ry + 7.0,
                                208,
                                (0.10, 0.14, 0.20, 0.96),
                            );
                        }
                    }
                }
            }

            // Win7 tapered fading horizontal hairline above "All Programs" / "Back"
            (f.rect)(cr, 16.0, 460.0, 248.0, 1.0);
            fill_linear_gradient(
                f,
                cr,
                16.0,
                0.0,
                264.0,
                0.0,
                &[
                    (0.00, 0.72, 0.80, 0.89, 0.0),
                    (0.14, 0.72, 0.80, 0.89, 0.85),
                    (0.86, 0.72, 0.80, 0.89, 0.85),
                    (1.00, 0.72, 0.80, 0.89, 0.0),
                ],
                false,
            );
            if hov_all_prog {
                paint_win7_light_row_hover(f, cr, 12.0, 464.0, 256.0, 31.0, 3.0);
            }
            // Crisp pixel-snapped solid black Win7 triangle glyph (`▸` or `◂`)
            (f.new_path)(cr);
            if menu.all_programs_mode {
                (f.move_to)(cr, 27.0, 474.5);
                (f.line_to)(cr, 21.0, 479.5);
                (f.line_to)(cr, 27.0, 484.5);
            } else {
                (f.move_to)(cr, 22.0, 474.5);
                (f.line_to)(cr, 28.0, 479.5);
                (f.line_to)(cr, 22.0, 484.5);
            }
            (f.close_path)(cr);
            (f.set_rgba)(cr, 0.08, 0.11, 0.16, 0.95);
            (f.fill)(cr);

            let ap_text = if menu.all_programs_mode {
                t(lang, "start.back")
            } else {
                t(lang, "start.all_programs")
            };
            draw_pango_text(
                f,
                cr,
                ap_text,
                "Segoe UI, Microsoft YaHei, Noto Sans CJK SC, Sans 9",
                38.0,
                470.5,
                220,
                (0.08, 0.11, 0.16, 0.98),
            );

            // Recessed Win7 Search Input Box inside the integrated ice-blue footer (`x=16..264, y=509..541`)
            let sx = 16.0;
            let sy = 509.0;
            let sw = 248.0;
            let sh = 32.0;
            path_rounded_rect(f, cr, sx, sy, sw, sh, 2.0);
            (f.set_rgba)(cr, 1.0, 1.0, 1.0, 1.0);
            (f.fill)(cr);
            // Subtle top inner recessed shadow
            (f.rect)(cr, sx + 1.0, sy + 1.0, sw - 2.0, 2.5);
            fill_linear_gradient(
                f,
                cr,
                0.0,
                sy + 1.0,
                0.0,
                sy + 3.5,
                &[(0.0, 0.08, 0.19, 0.32, 0.16), (1.0, 0.08, 0.19, 0.32, 0.0)],
                false,
            );
            // Crisp Win7 input border (`#5D7C9C` top -> `#7F9DB9` bottom)
            path_rounded_rect(f, cr, sx + 0.5, sy + 0.5, sw - 1.0, sh - 1.0, 2.0);
            stroke_linear_gradient(
                f,
                cr,
                0.0,
                sy,
                0.0,
                sy + sh,
                1.0,
                &[
                    (0.0, 0.365, 0.486, 0.612, 0.95),
                    (0.25, 0.498, 0.616, 0.725, 0.92),
                    (1.0, 0.655, 0.745, 0.835, 0.92),
                ],
                false,
            );

            if menu.search_query.is_empty() {
                draw_pango_text(
                    f,
                    cr,
                    t(lang, "start.search_placeholder"),
                    "Segoe UI, Microsoft YaHei, Noto Sans CJK SC, Sans Italic 9",
                    24.0,
                    516.5,
                    210,
                    (0.404, 0.478, 0.557, 0.96),
                );
                // Crisp Win7 tilted blue-gray magnifying glass glyph on right
                (f.set_rgba)(cr, 0.231, 0.424, 0.627, 0.94);
                (f.set_lw)(cr, 1.5);
                (f.new_sub_path)(cr);
                (f.arc)(cr, 250.5, 523.0, 5.2, 0.0, 2.0 * std::f64::consts::PI);
                (f.stroke)(cr);
                (f.move_to)(cr, 246.8, 526.8);
                (f.line_to)(cr, 242.5, 531.2);
                (f.stroke)(cr);
            } else {
                let display_q = format!("{}|", menu.search_query);
                draw_pango_text(
                    f,
                    cr,
                    &display_q,
                    "Segoe UI, Microsoft YaHei, Noto Sans CJK SC, Sans 9",
                    24.0,
                    516.5,
                    206,
                    (0.08, 0.11, 0.16, 0.98),
                );
                // Clear `x` glyph
                (f.set_rgba)(cr, 0.42, 0.48, 0.56, 0.94);
                (f.set_lw)(cr, 1.6);
                (f.move_to)(cr, 245.0, 520.0);
                (f.line_to)(cr, 254.0, 529.0);
                (f.move_to)(cr, 254.0, 520.0);
                (f.line_to)(cr, 245.0, 529.0);
                (f.stroke)(cr);
            }
            (f.restore)(cr); // end left card clip

            // Crisp 1px dark navy outer hairline framing the entire unified left white card
            path_rounded_rect(f, cr, card_x + 0.5, card_y + 0.5, card_w - 1.0, card_h - 1.0, 4.0);
            (f.set_rgba)(cr, 0.141, 0.243, 0.306, 0.78);
            (f.set_lw)(cr, 1.0);
            (f.stroke)(cr);

            // =========================================================================
            // 2. Right Column: Jump List Flyout (SM2-07) OR Win7 Places Column
            // =========================================================================
            if menu.active_jumplist_row.is_some() || menu.active_jumplist_app.is_some() {
                path_rounded_rect(f, cr, 274.0, 56.0, 164.0, 440.0, 4.0);
                (f.set_rgba)(cr, 0.975, 0.985, 1.0, 0.98);
                (f.fill_preserve)(cr);
                (f.set_rgba)(cr, 0.32, 0.48, 0.64, 0.85);
                (f.set_lw)(cr, 1.0);
                (f.stroke)(cr);

                let has_pinned = !menu.jumplist_pinned_files.is_empty();
                draw_pango_text(
                    f,
                    cr,
                    t(
                        lang,
                        if has_pinned {
                            "start.jumplist.pinned"
                        } else {
                            "start.jumplist.recent"
                        },
                    ),
                    "Segoe UI, Microsoft YaHei, Noto Sans CJK SC, Sans Bold 8.5",
                    284.0,
                    64.0,
                    144,
                    (0.14, 0.34, 0.60, 0.96),
                );
                let mut drew_recent_subhdr = !has_pinned;
                for (jidx, ry_i, is_pinned, raw_path) in &jl_file_rows {
                    if !*is_pinned && !drew_recent_subhdr {
                        drew_recent_subhdr = true;
                        let hdr_y = (*ry_i - 22) as f64;
                        (f.rect)(cr, 284.0, hdr_y - 3.0, 144.0, 1.0);
                        (f.set_rgba)(cr, 0.78, 0.85, 0.92, 0.90);
                        (f.fill)(cr);
                        draw_pango_text(
                            f,
                            cr,
                            t(lang, "start.jumplist.recent"),
                            "Segoe UI, Microsoft YaHei, Noto Sans CJK SC, Sans Bold 8.5",
                            284.0,
                            hdr_y,
                            144,
                            (0.14, 0.34, 0.60, 0.96),
                        );
                    }
                    let jy = *ry_i as f64;
                    let row_hov = eff_jl == Some(*jidx);
                    let pin_hov = hov_jl_pin == Some(*jidx);
                    if row_hov {
                        paint_win7_light_row_hover(f, cr, 280.0, jy - 3.0, 152.0, 24.0, 3.0);
                    }
                    let title = Path::new(raw_path)
                        .file_name()
                        .map(|s| s.to_string_lossy().into_owned())
                        .unwrap_or_else(|| raw_path.clone());
                    draw_pango_text(
                        f,
                        cr,
                        &title,
                        "Segoe UI, Microsoft YaHei, Noto Sans CJK SC, Sans 8.5",
                        286.0,
                        jy,
                        118,
                        (0.10, 0.16, 0.24, 0.96),
                    );
                    if *is_pinned || row_hov {
                        if pin_hov {
                            paint_win7_light_row_hover(f, cr, 407.0, jy - 2.0, 21.0, 22.0, 2.5);
                        }
                        let pcx = 417.5;
                        let pcy = jy + 9.0;
                        if *is_pinned {
                            (f.set_rgba)(cr, 0.10, 0.42, 0.78, 0.96);
                            (f.rect)(cr, pcx - 3.0, pcy - 5.0, 6.0, 4.0);
                            (f.fill)(cr);
                            (f.set_lw)(cr, 1.6);
                            (f.move_to)(cr, pcx - 4.5, pcy - 1.0);
                            (f.line_to)(cr, pcx + 4.5, pcy - 1.0);
                            (f.move_to)(cr, pcx, pcy - 1.0);
                            (f.line_to)(cr, pcx, pcy + 5.5);
                            (f.stroke)(cr);
                        } else {
                            (f.set_rgba)(cr, 0.34, 0.46, 0.60, 0.86);
                            (f.set_lw)(cr, 1.3);
                            (f.rect)(cr, pcx - 2.5, pcy - 4.5, 5.0, 3.5);
                            (f.stroke)(cr);
                            (f.move_to)(cr, pcx - 4.0, pcy - 1.0);
                            (f.line_to)(cr, pcx + 4.0, pcy - 1.0);
                            (f.move_to)(cr, pcx, pcy - 1.0);
                            (f.line_to)(cr, pcx, pcy + 4.5);
                            (f.stroke)(cr);
                        }
                    }
                }
                (f.rect)(cr, 284.0, 266.0, 144.0, 1.0);
                (f.set_rgba)(cr, 0.78, 0.85, 0.92, 0.95);
                (f.fill)(cr);
                draw_pango_text(
                    f,
                    cr,
                    t(lang, "start.jumplist.tasks"),
                    "Segoe UI, Microsoft YaHei, Noto Sans CJK SC, Sans Bold 8.5",
                    284.0,
                    276.0,
                    144,
                    (0.14, 0.34, 0.60, 0.96),
                );
                for (tidx, task) in menu.jumplist_tasks.iter().take(4).enumerate() {
                    let ty = (START_MENU_JUMPLIST_TASK0_Y
                        + (tidx as i32) * START_MENU_JUMPLIST_ROW_STEP) as f64;
                    if eff_jl == Some(6 + tidx) {
                        paint_win7_light_row_hover(f, cr, 280.0, ty - 3.0, 152.0, 24.0, 3.0);
                    }
                    draw_pango_text(
                        f,
                        cr,
                        &task.label,
                        "Segoe UI, Microsoft YaHei, Noto Sans CJK SC, Sans 8.5",
                        286.0,
                        ty,
                        140,
                        (0.08, 0.14, 0.22, 0.98),
                    );
                }
            } else {
                for (i, place_key) in START_MENU_PLACES.iter().enumerate() {
                    let py = start_menu_place_row_y(i) as f64;
                    // Delicate Win7 tapered dual-line etched glass dividers before Computer & Control Panel
                    if i == 4 || i == 5 {
                        let sy = py - 9.0;
                        (f.rect)(cr, 282.0, sy, 148.0, 1.0);
                        fill_linear_gradient(
                            f,
                            cr,
                            282.0,
                            0.0,
                            430.0,
                            0.0,
                            &[
                                (0.00, 0.0, 0.04, 0.09, 0.0),
                                (0.14, 0.0, 0.04, 0.09, 0.34),
                                (0.86, 0.0, 0.04, 0.09, 0.34),
                                (1.00, 0.0, 0.04, 0.09, 0.0),
                            ],
                            false,
                        );
                        (f.rect)(cr, 282.0, sy + 1.0, 148.0, 1.0);
                        fill_linear_gradient(
                            f,
                            cr,
                            282.0,
                            0.0,
                            430.0,
                            0.0,
                            &[
                                (0.00, 1.0, 1.0, 1.0, 0.0),
                                (0.14, 1.0, 1.0, 1.0, 0.22),
                                (0.86, 1.0, 1.0, 1.0, 0.22),
                                (1.00, 1.0, 1.0, 1.0, 0.0),
                            ],
                            false,
                        );
                    }
                    // Authentic Win7 PlacesList 2-tier neutral dark-glass hover capsule!
                    if eff_place == Some(i) {
                        paint_win7_place_hover_capsule(f, cr, 278.0, py - 5.0, 158.0, 31.0);
                    }
                    let txt = if i == 0 {
                        menu.user_display_name.as_str()
                    } else {
                        t(lang, place_key)
                    };
                    draw_start_glass_text(
                        f,
                        cr,
                        txt,
                        "Segoe UI, Microsoft YaHei, Noto Sans CJK SC, Sans 9",
                        288.0,
                        py + 1.0,
                        140,
                        0,
                    );
                }
            }

            // =========================================================================
            // 3. Unified Seamless Win7 Crystal Split Shutdown Button (zero gap!)
            // =========================================================================
            paint_win7_power_split_button(
                f,
                cr,
                SHUTDOWN_BTN_X as f64,
                SHUTDOWN_BTN_Y as f64,
                SHUTDOWN_BTN_MAIN_W as f64,
                SHUTDOWN_BTN_ARROW_W as f64,
                SHUTDOWN_BTN_H as f64,
                eff_shutdown == 1,
                eff_shutdown == 2,
                menu.shutdown_popup_open,
                t(lang, "start.shutdown"),
            );

            (f.restore)(cr);

            // =========================================================================
            // 4. SM2-02 + SM2-03: Protruding 72x72 Win7 Crystal Glass User Avatar Frame
            //    Centered cleanly above the right glass column (`cx=357`), smoothly cross-fading
            //    into floating 60x60 3D Place icons when hovering right-column items!
            // =========================================================================
            let frame_sz = 72.0;
            let frame_x = 321.0;
            let frame_y = 2.0;
            let inner_x = frame_x + 6.0;
            let inner_y = frame_y + 6.0;
            let inner_sz = frame_sz - 12.0;
            let m_alpha = menu.morph_alpha.clamp(0.0, 1.0) as f64;
            let user_alpha = (1.0 - m_alpha).clamp(0.0, 1.0);

            if user_alpha > 0.02 {
                // Soft layered drop shadow behind the protruding Win7 crystal frame
                for &(spread, dy, sa) in &[(3.0, 3.0, 0.14), (1.5, 2.0, 0.22)] {
                    path_rounded_rect(
                        f,
                        cr,
                        frame_x - spread * 0.5,
                        frame_y + dy,
                        frame_sz + spread,
                        frame_sz + spread * 0.5,
                        7.5,
                    );
                    (f.set_rgba)(cr, 0.0, 0.04, 0.10, sa * user_alpha);
                    (f.fill)(cr);
                }

                if let Some((aw, ah, ref argb)) = menu.avatar_cache {
                    (f.save)(cr);
                    path_rounded_rect(f, cr, inner_x, inner_y, inner_sz, inner_sz, 3.5);
                    (f.clip)(cr);
                    draw_argb32_surface(f, cr, aw, ah, argb, inner_x, inner_y, inner_sz, inner_sz, user_alpha);
                    (f.restore)(cr);
                } else {
                    path_rounded_rect(f, cr, inner_x, inner_y, inner_sz, inner_sz, 3.5);
                    fill_linear_gradient(
                        f,
                        cr,
                        0.0,
                        inner_y,
                        0.0,
                        inner_y + inner_sz,
                        &[
                            (0.0, 0.24, 0.58, 0.88, 0.96 * user_alpha),
                            (1.0, 0.12, 0.36, 0.68, 0.96 * user_alpha),
                        ],
                        false,
                    );
                    draw_circle(f, cr, inner_x + 30.0, inner_y + 21.5, 10.5, (0.96, 0.99, 1.0, 0.95 * user_alpha));
                    (f.new_sub_path)(cr);
                    (f.arc)(cr, inner_x + 30.0, inner_y + 54.5, 19.0, std::f64::consts::PI, 2.0 * std::f64::consts::PI);
                    (f.set_rgba)(cr, 0.96, 0.99, 1.0, 0.94 * user_alpha);
                    (f.fill)(cr);
                }
                paint_win7_avatar_bezel(f, cr, frame_x, frame_y, frame_sz, user_alpha);
            }
            if m_alpha > 0.02 {
                if let Some(icon_name) = menu.morph_icon_name {
                    if let Some(ic) = load_theme_icon(icon_name, 60) {
                        // Authentic Win7: hovered right-column 3D Place icons float freely without a flat white box
                        draw_argb32_surface(
                            f,
                            cr,
                            ic.w,
                            ic.h,
                            &ic.argb,
                            inner_x,
                            inner_y,
                            inner_sz,
                            inner_sz,
                            m_alpha,
                        );
                    }
                }
            }
        });
        self.last_sig = sig;
        self.menu_buf.as_ref()
    }

    pub fn render_power_popup(
        &mut self,
        hovered: Option<PowerMenuAction>,
        lang: Lang,
    ) -> Option<&MemoryRenderBuffer> {
        let sig = format!("{:?}|{}|{}", hovered, lang.code(), cleartype_dpi());
        if sig == self.last_power_sig && self.power_buf.is_some() {
            return self.power_buf.as_ref();
        }
        let pad = POWER_POPUP_SHADOW_PAD as f64;
        let w = SHUTDOWN_POPUP_W as f64;
        let h = power_popup_height() as f64;
        let buf_w = SHUTDOWN_POPUP_W + POWER_POPUP_SHADOW_PAD * 2;
        let buf_h = power_popup_height() + POWER_POPUP_SHADOW_PAD * 2;

        self.power_buf = render_to_memory_buffer(buf_w, buf_h, |f, cr| unsafe {
            // 1. Soft multi-layer Win7 popup drop shadow (right + bottom bias)
            for &(spread, dx, dy, sa) in &[
                (5.0, 2.0, 3.0, 0.08),
                (3.0, 1.5, 2.0, 0.14),
                (1.2, 1.0, 1.0, 0.22),
            ] {
                path_rounded_rect(
                    f,
                    cr,
                    pad + dx - spread * 0.4,
                    pad + dy - spread * 0.3,
                    w + spread * 0.8,
                    h + spread * 0.8,
                    3.0,
                );
                (f.set_rgba)(cr, 0.0, 0.04, 0.10, sa);
                (f.fill)(cr);
            }

            // 2. Classic Win7 Aero Context Menu panel (`#F0F0F0` fill + `#F5F5F5` left gutter + `#979797` outer border)
            (f.rect)(cr, pad, pad, w, h);
            (f.set_rgba)(cr, 0.941, 0.941, 0.941, 0.99);
            (f.fill)(cr);

            // Subtle bright left icon gutter + 2px Win7 etched vertical gutter seam (`#E2E3E3` | `#FFFFFF`)
            let gutter_x = pad + 26.0;
            (f.rect)(cr, pad + 2.0, pad + 2.0, 24.0, h - 4.0);
            (f.set_rgba)(cr, 0.955, 0.955, 0.960, 1.0);
            (f.fill)(cr);
            (f.rect)(cr, gutter_x, pad + 2.0, 1.0, h - 4.0);
            (f.set_rgba)(cr, 0.886, 0.890, 0.894, 1.0);
            (f.fill)(cr);
            (f.rect)(cr, gutter_x + 1.0, pad + 2.0, 1.0, h - 4.0);
            (f.set_rgba)(cr, 1.0, 1.0, 1.0, 1.0);
            (f.fill)(cr);

            // Crisp 1px inner white bevel + 1px `#979797` outer hairline
            (f.rect)(cr, pad + 1.5, pad + 1.5, w - 3.0, h - 3.0);
            (f.set_rgba)(cr, 1.0, 1.0, 1.0, 0.96);
            (f.set_lw)(cr, 1.0);
            (f.stroke)(cr);

            (f.rect)(cr, pad + 0.5, pad + 0.5, w - 1.0, h - 1.0);
            (f.set_rgba)(cr, 0.592, 0.592, 0.592, 0.98);
            (f.set_lw)(cr, 1.0);
            (f.stroke)(cr);

            // 3. Menu rows + Win7 etched group separators (after index 1 & 3) + glossy sky-blue hover
            for (i, (act, key)) in POWER_MENU_ITEMS.iter().enumerate() {
                let ry = pad + power_popup_item_y(i) as f64;
                if i == 2 || i == 4 {
                    let sy = ry - 4.0;
                    (f.rect)(cr, gutter_x + 3.0, sy, w - 32.0, 1.0);
                    (f.set_rgba)(cr, 0.843, 0.843, 0.843, 1.0);
                    (f.fill)(cr);
                    (f.rect)(cr, gutter_x + 3.0, sy + 1.0, w - 32.0, 1.0);
                    (f.set_rgba)(cr, 1.0, 1.0, 1.0, 0.96);
                    (f.fill)(cr);
                }
                if hovered == Some(*act) {
                    paint_win7_light_row_hover(
                        f,
                        cr,
                        pad + 3.0,
                        ry,
                        w - 6.0,
                        SHUTDOWN_POPUP_ROW_H as f64,
                        2.5,
                    );
                }
                draw_pango_text(
                    f,
                    cr,
                    t(lang, key),
                    "Segoe UI, Microsoft YaHei, Noto Sans CJK SC, Sans 9",
                    gutter_x + 8.0,
                    ry + 4.5,
                    (w - 38.0).round() as i32,
                    (0.086, 0.094, 0.110, 0.98),
                );
            }
        });
        self.last_power_sig = sig;
        self.power_buf.as_ref()
    }
}

/// Standard XDG application directories in strict user-override-first priority order.
pub fn default_desktop_app_dirs() -> Vec<PathBuf> {
    vec![
        user_home_dir().join(".local/share/applications"),
        PathBuf::from("/usr/local/share/applications"),
        PathBuf::from("/usr/share/applications"),
    ]
}

/// Lightweight deterministic metadata fingerprint across XDG `.desktop` directories and files.
/// Detects newly added overrides, deletions, symlink retargets, and in-place `.desktop` edits
/// without reading file contents when nothing has changed.
pub fn compute_desktop_dirs_fingerprint(dirs: &[PathBuf]) -> u64 {
    let mut hasher = DefaultHasher::new();
    for dir in dirs {
        dir.hash(&mut hasher);
        let Ok(dir_meta) = fs::metadata(dir) else {
            false.hash(&mut hasher);
            continue;
        };
        true.hash(&mut hasher);
        if let Ok(mod_time) = dir_meta.modified() {
            if let Ok(dur) = mod_time.duration_since(UNIX_EPOCH) {
                dur.as_secs().hash(&mut hasher);
                dur.subsec_nanos().hash(&mut hasher);
            }
        }
        let Ok(rd) = fs::read_dir(dir) else {
            continue;
        };
        let mut entries: Vec<(std::ffi::OsString, PathBuf)> = rd
            .flatten()
            .filter_map(|e| {
                let p = e.path();
                if p.extension().and_then(|ext| ext.to_str()) == Some("desktop") {
                    Some((e.file_name(), p))
                } else {
                    None
                }
            })
            .collect();
        entries.sort_by(|a, b| a.0.cmp(&b.0));
        for (fname, path) in entries {
            fname.hash(&mut hasher);
            if let Ok(meta) = fs::metadata(&path) {
                true.hash(&mut hasher);
                meta.len().hash(&mut hasher);
                if let Ok(mod_time) = meta.modified() {
                    if let Ok(dur) = mod_time.duration_since(UNIX_EPOCH) {
                        dur.as_secs().hash(&mut hasher);
                        dur.subsec_nanos().hash(&mut hasher);
                    }
                }
            } else {
                false.hash(&mut hasher);
            }
        }
    }
    hasher.finish()
}

/// Scan `.desktop` application entries across `dirs` in priority order (first matching `id` wins).
pub fn scan_desktop_apps_in(dirs: &[PathBuf]) -> Vec<DesktopAppEntry> {
    let mut apps = Vec::new();
    let mut seen_ids = Vec::new();
    for dir in dirs {
        let Ok(rd) = fs::read_dir(dir) else { continue };
        let mut paths: Vec<PathBuf> = rd
            .flatten()
            .map(|e| e.path())
            .filter(|p| p.extension().and_then(|e| e.to_str()) == Some("desktop"))
            .collect();
        paths.sort();
        for path in paths {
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
    let mut icon_name = String::new();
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
            "Icon" => icon_name = val.to_string(),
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
        icon_name,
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
        for i in 0..8 {
            assert!(resolve_place_command(i).is_some());
        }
        assert!(resolve_place_command(99).is_none());
    }

    #[test]
    fn test_start_menu_protruding_morph_and_jumplist() {
        let mut sm = StartMenuState::new();
        sm.open_menu();
        assert_eq!(sm.morph_alpha, 0.0);
        // Hovering Computer (index 4) advances 150ms morph cleanly to 1.0 with icon "computer"
        assert!(sm.step_avatar_morph(Some(4), 75.0));
        assert_eq!(sm.morph_icon_name, Some("computer"));
        assert!((sm.morph_alpha - 0.5).abs() < 1e-4);
        assert!(sm.step_avatar_morph(Some(4), 100.0));
        assert!((sm.morph_alpha - 1.0).abs() < 1e-4);
        // Leaving right column returns cleanly to user avatar (two 100ms frames = 200ms > 150ms)
        assert!(sm.step_avatar_morph(None, 100.0));
        assert!(sm.step_avatar_morph(None, 100.0));
        assert_eq!(sm.morph_alpha, 0.0);
        assert_eq!(sm.morph_icon_name, None);

        // Opening Jump List for Explorer (index 0) activates right-column Jump List overlay
        assert!(pinned_item_has_jumplist(0));
        sm.open_jumplist_for_pinned(0);
        assert_eq!(sm.active_jumplist_app, Some(0));

        // 4-edge Start Menu rects all stay on-screen with room for 28px protruding avatar
        let out = Size::from((2560, 1440));
        for edge in [TaskbarEdge::Bottom, TaskbarEdge::Top, TaskbarEdge::Left, TaskbarEdge::Right] {
            let r = start_menu_rect(out, 50, edge);
            assert!(r.loc.y >= START_MENU_AVATAR_PROTRUDE_PX);
            assert!(r.loc.x >= 0 && r.loc.x + r.size.w <= out.w);
        }
    }

    #[test]
    fn test_start_menu_hit_test_alignment_search_places_and_jumplist() {
        let out = Size::from((2560, 1440));
        let mr = start_menu_rect(out, 50, TaskbarEdge::Bottom);
        // Verify aero7-dwm-demo is removed and aero7-cmd replaces ptyxis in default pinned items
        assert!(!START_MENU_ITEMS.iter().any(|it| it.bin_name == "aero7-dwm-demo"));
        assert!(START_MENU_ITEMS.iter().any(|it| it.bin_name == "aero7-cmd"));
        assert!(!START_MENU_ITEMS.iter().any(|it| it.bin_name == "ptyxis"));
        assert!(!build_builtin_jumplist_tasks("aero7-cmd", Lang::ZhCn).is_empty());

        // 1. Categorized search hit-test aligns with `SearchHeader` (y=14..36) + results starting at y=36
        let mut sm = StartMenuState::new();
        sm.apps_scanned = true;
        sm.open = true;
        sm.search_query = "notepad".into();
        // Inside SearchHeader area (y=20) must NOT hit a clickable row
        assert_eq!(
            hit_test_start_menu(
                Point::from(((mr.loc.x + 80) as f64, (mr.loc.y + 20) as f64)),
                out,
                50,
                TaskbarEdge::Bottom,
                &sm,
                Lang::En,
            ),
            StartMenuHit::InsideMenu
        );
        // First result row (index 1, after SearchHeader at index 0) starts at y=36
        assert_eq!(
            hit_test_start_menu(
                Point::from(((mr.loc.x + 80) as f64, (mr.loc.y + 42) as f64)),
                out,
                50,
                TaskbarEdge::Bottom,
                &sm,
                Lang::En,
            ),
            StartMenuHit::LeftRow(1)
        );
        // Second result row (index 2) starts at y=36+36=72
        assert_eq!(
            hit_test_start_menu(
                Point::from(((mr.loc.x + 80) as f64, (mr.loc.y + 78) as f64)),
                out,
                50,
                TaskbarEdge::Bottom,
                &sm,
                Lang::En,
            ),
            StartMenuHit::LeftRow(2)
        );

        // 2. Places hit-test respects 7px/14px separator shifts for indices 4..7
        sm.search_query.clear();
        for idx in 0..START_MENU_PLACES.len() {
            let py = start_menu_place_row_y(idx);
            assert_eq!(
                hit_test_start_menu(
                    Point::from(((mr.loc.x + 320) as f64, (mr.loc.y + py + 8) as f64)),
                    out,
                    50,
                    TaskbarEdge::Bottom,
                    &sm,
                    Lang::En,
                ),
                StartMenuHit::PlaceIndex(idx),
                "place index {idx} at py={py} misaligned"
            );
        }

        // 3. Jump List hit-test aligns with recent (`y=88+j*28`) and task (`y=302+k*28`) rows
        sm.open_jumplist_for_pinned(0);
        sm.jumplist_recent_files = vec!["/a.txt".into(), "/b.txt".into()];
        assert_eq!(
            hit_test_start_menu(
                Point::from(((mr.loc.x + 320) as f64, (mr.loc.y + 92) as f64)),
                out,
                50,
                TaskbarEdge::Bottom,
                &sm,
                Lang::En,
            ),
            StartMenuHit::JumpListItem(0)
        );
        assert_eq!(
            hit_test_start_menu(
                Point::from(((mr.loc.x + 320) as f64, (mr.loc.y + 120) as f64)),
                out,
                50,
                TaskbarEdge::Bottom,
                &sm,
                Lang::En,
            ),
            StartMenuHit::JumpListItem(1)
        );
        assert_eq!(
            hit_test_start_menu(
                Point::from(((mr.loc.x + 320) as f64, (mr.loc.y + 308) as f64)),
                out,
                50,
                TaskbarEdge::Bottom,
                &sm,
                Lang::En,
            ),
            StartMenuHit::JumpListItem(6)
        );
        assert_eq!(
            hit_test_start_menu(
                Point::from(((mr.loc.x + 320) as f64, (mr.loc.y + 336) as f64)),
                out,
                50,
                TaskbarEdge::Bottom,
                &sm,
                Lang::En,
            ),
            StartMenuHit::JumpListItem(7)
        );
    }

    #[test]
    fn test_start_menu_pinned_mfu_split_persistence_and_ranking() {
        let mut sm = StartMenuState::new();
        sm.apps_scanned = true;
        sm.mfu_loaded = true;
        let tmp = std::env::temp_dir().join(format!("aero7_mfu_test_{}.json", std::process::id()));
        let _ = fs::remove_file(&tmp);

        // Initial rows: 3 Pinned + Separator + MFU items
        let initial = sm.build_left_rows(Lang::En);
        assert!(matches!(initial[0], LeftListRow::PinnedApp(0)));
        assert!(matches!(initial[2], LeftListRow::PinnedApp(2)));
        assert!(matches!(initial[3], LeftListRow::Separator));
        assert!(matches!(initial[4], LeftListRow::MfuApp { .. }));

        // Launch aero7-calc 5 times and persist to JSON
        for _ in 0..5 {
            sm.record_launch_to("aero7-calc", &tmp);
        }
        let reloaded = load_mfu_from_path(&tmp);
        assert_eq!(reloaded.get("aero7-calc").copied(), Some(5));
        let _ = fs::remove_file(&tmp);

        // Reloaded MFU promotes Calculator to top of MFU list right below Separator
        sm.mfu_counts = reloaded;
        let ranked = sm.build_left_rows(Lang::En);
        assert!(matches!(
            ranked.get(4),
            Some(LeftListRow::MfuApp { app_key, .. }) if app_key == "aero7-calc"
        ));
    }

    #[test]
    fn test_start_menu_4zone_keyboard_focus_jumplist_and_pkexec_elevation() {
        let mut sm = StartMenuState::new();
        sm.apps_scanned = true;
        sm.mfu_loaded = true;
        sm.open = true;

        // Visible keyboard highlight even when search query is empty
        assert_eq!(sm.focus_zone, StartMenuFocusZone::Search);
        sm.focus_tab(false, Lang::En);
        assert_eq!(sm.focus_zone, StartMenuFocusZone::LeftList);
        assert!(sm.kbd_highlight_visible);

        // Right arrow on Explorer (row 0) opens Jump List inline with distinct non-duplicate tasks
        sm.selected_idx = 0;
        sm.focus_horizontal(1, Lang::En);
        assert_eq!(sm.focus_zone, StartMenuFocusZone::JumpList);
        assert_eq!(sm.active_jumplist_row, Some(0));
        assert!(sm.jumplist_tasks.len() >= 2);
        assert_ne!(sm.jumplist_tasks[0].argv, sm.jumplist_tasks[1].argv);

        // Left arrow closes Jump List and returns focus to LeftList
        sm.focus_horizontal(-1, Lang::En);
        assert_eq!(sm.focus_zone, StartMenuFocusZone::LeftList);
        assert!(sm.active_jumplist_row.is_none());

        // Tab cycles LeftList -> RightPlaces -> Shutdown -> Search
        sm.focus_tab(false, Lang::En);
        assert_eq!(sm.focus_zone, StartMenuFocusZone::RightPlaces);
        sm.focus_tab(false, Lang::En);
        assert_eq!(sm.focus_zone, StartMenuFocusZone::Shutdown);
        sm.focus_tab(false, Lang::En);
        assert_eq!(sm.focus_zone, StartMenuFocusZone::Search);

        // 350ms hover dwell opens Jump List on arrow hover
        let t0 = Instant::now();
        assert!(!sm.step_jumplist_hover(Some(0), false, t0, Lang::En));
        assert!(sm.active_jumplist_row.is_none());
        assert!(!sm.step_jumplist_hover(Some(0), false, t0 + Duration::from_millis(200), Lang::En));
        assert!(sm.step_jumplist_hover(Some(0), false, t0 + Duration::from_millis(360), Lang::En));
        assert_eq!(sm.active_jumplist_row, Some(0));

        // Ctrl+Shift+Enter elevates launch command via pkexec
        sm.close_jumplist();
        sm.focus_zone = StartMenuFocusZone::LeftList;
        sm.selected_idx = 0;
        match sm.activate_focused(Lang::En, true) {
            StartMenuActivation::Launch(argv) => {
                assert_eq!(argv.first().map(String::as_str), Some("pkexec"));
                assert!(argv.len() >= 2);
            }
            other => panic!("expected elevated Launch, got {other:?}"),
        }
    }

    #[test]
    fn test_start_menu_categorized_search_programs_control_panel_and_files() {
        let mut sm = StartMenuState::new();
        sm.apps_scanned = true;
        sm.mfu_loaded = true;
        sm.indexed_files = vec![PathBuf::from("/home/d/Documents/display_notes.txt")];
        sm.search_query = "display".into();

        let rows = sm.build_left_rows(Lang::En);
        assert!(rows.iter().any(|r| matches!(
            r,
            LeftListRow::SearchHeader {
                title_key: "start.search.programs_group"
            }
        )));
        assert!(rows.iter().any(|r| matches!(
            r,
            LeftListRow::SearchHeader {
                title_key: "start.search.control_panel_group"
            }
        )));
        assert!(rows.iter().any(|r| matches!(
            r,
            LeftListRow::SearchHeader {
                title_key: "start.search.files_group"
            }
        )));
        assert!(rows.iter().any(|r| matches!(
            r,
            LeftListRow::SearchResult { label, .. } if label == "display_notes.txt"
        )));

        // Keyboard selection skips SearchHeader rows cleanly
        sm.selected_idx = 0;
        sm.move_selection(1, Lang::En);
        assert!(rows[sm.selected_idx].is_selectable());
    }

    #[test]
    fn test_start_menu_jumplist_pinned_section_and_pin_toggle_hit() {
        let mut sm = StartMenuState::new();
        sm.apps_scanned = true;
        sm.mfu_loaded = true;
        sm.open = true;
        sm.open_jumplist_for_pinned(0);
        sm.jumplist_recent_files = vec![
            "/home/d/alpha.txt".into(),
            "/home/d/beta.txt".into(),
        ];
        sm.set_jumplist_pinned_files(vec!["/home/d/alpha.txt".into()]);

        let file_rows = sm.compute_jumplist_file_rows();
        assert_eq!(file_rows.len(), 2);
        assert!(file_rows[0].2, "first row should be pinned");
        assert_eq!(file_rows[0].3, "/home/d/alpha.txt");
        assert!(!file_rows[1].2, "second row should be unpinned recent");
        assert_eq!(file_rows[1].3, "/home/d/beta.txt");
        // Recent row sits cleanly below Pinned row + subheader gap
        assert!(file_rows[1].1 >= file_rows[0].1 + START_MENU_JUMPLIST_ROW_STEP + 20);

        let out = Size::from((2560, 1440));
        let r = start_menu_rect(out, 50, TaskbarEdge::Bottom);
        let pin_click = Point::from(((r.loc.x + 414) as f64, (r.loc.y + file_rows[0].1 + 8) as f64));
        assert_eq!(
            hit_test_start_menu(pin_click, out, 50, TaskbarEdge::Bottom, &sm, Lang::En),
            StartMenuHit::JumpListPinToggle(0)
        );
        let target = sm.jumplist_pin_target(0).unwrap();
        assert_eq!(target.1, "/home/d/alpha.txt");
    }

    #[test]
    fn test_start_menu_win7_docking_seamless_split_and_power_popup_rows() {
        let out = Size::from((2560, 1440));
        let mr = start_menu_rect(out, 50, TaskbarEdge::Bottom);
        // Bottom-docked Win7 Start Menu sits flush against left screen edge & top of Superbar
        assert_eq!(mr.loc.x, 0);
        assert_eq!(mr.loc.y + mr.size.h, out.h - 50);

        let mut sm = StartMenuState::new();
        sm.open = true;
        sm.shutdown_popup_open = true;

        // Zero gap between Shutdown primary wing and split chevron wing
        let split_x = SHUTDOWN_BTN_X + SHUTDOWN_BTN_MAIN_W;
        let btn_cy = (mr.loc.y + SHUTDOWN_BTN_Y + SHUTDOWN_BTN_H / 2) as f64;
        assert_eq!(
            hit_test_start_menu(Point::from(((mr.loc.x + split_x) as f64, btn_cy)), out, 50, TaskbarEdge::Bottom, &sm, Lang::En),
            StartMenuHit::ShutdownPrimary
        );
        assert_eq!(
            hit_test_start_menu(Point::from(((mr.loc.x + split_x + 1) as f64, btn_cy)), out, 50, TaskbarEdge::Bottom, &sm, Lang::En),
            StartMenuHit::ShutdownArrow
        );

        // Power popup attaches flush to split-arrow right edge & aligns bottom with Shutdown button
        let sp = shutdown_popup_rect(mr);
        assert_eq!(sp.loc.x, mr.loc.x + split_x + SHUTDOWN_BTN_ARROW_W - 1);
        assert_eq!(sp.loc.y + sp.size.h, mr.loc.y + SHUTDOWN_BTN_Y + SHUTDOWN_BTN_H);
        for (idx, (expected_act, _)) in POWER_MENU_ITEMS.iter().enumerate() {
            let iy = power_popup_item_y(idx);
            assert_eq!(
                hit_test_start_menu(
                    Point::from(((sp.loc.x + 60) as f64, (sp.loc.y + iy + 10) as f64)),
                    out,
                    50,
                    TaskbarEdge::Bottom,
                    &sm,
                    Lang::En,
                ),
                StartMenuHit::PowerSubAction(*expected_act),
                "power popup row {idx} misaligned"
            );
        }
    }

    #[test]
    fn test_start_menu_desktop_hot_refresh_override_and_in_place_edit() {
        let base = std::env::temp_dir().join(format!(
            "aero7_start_menu_hot_refresh_{}",
            std::process::id()
        ));
        let user_apps = base.join("user_apps");
        let sys_apps = base.join("sys_apps");
        let _ = fs::remove_dir_all(&base);
        fs::create_dir_all(&user_apps).expect("create user_apps");
        fs::create_dir_all(&sys_apps).expect("create sys_apps");

        let sys_chrome = sys_apps.join("google-chrome.desktop");
        fs::write(
            &sys_chrome,
            "[Desktop Entry]\nType=Application\nName=Google Chrome\nExec=/usr/bin/google-chrome-stable %U\nCategories=Network;WebBrowser;\n",
        )
        .expect("write sys chrome desktop");

        let dirs = vec![user_apps.clone(), sys_apps.clone()];
        let mut sm = StartMenuState::new();

        // 1. First scan picks up system google-chrome.desktop
        assert!(sm.ensure_scanned_in(&dirs));
        assert!(sm.apps_scanned);
        assert!(sm.desktop_dirs_fingerprint.is_some());
        let first = sm
            .desktop_apps
            .iter()
            .find(|a| a.id == "google-chrome")
            .expect("chrome entry");
        assert_eq!(first.exec_argv, vec!["/usr/bin/google-chrome-stable"]);

        // 2. Unchanged directories reuse cache without rescanning
        assert!(!sm.ensure_scanned_in(&dirs));

        // 3. Adding a user-level override triggers automatic hot refresh
        let user_chrome = user_apps.join("google-chrome.desktop");
        fs::write(
            &user_chrome,
            "[Desktop Entry]\nType=Application\nName=Google Chrome\nExec=/root/.local/bin/google-chrome %U\nCategories=Network;WebBrowser;\n",
        )
        .expect("write user chrome override");
        assert!(sm.ensure_scanned_in(&dirs));
        let overridden = sm
            .desktop_apps
            .iter()
            .find(|a| a.id == "google-chrome")
            .expect("overridden chrome entry");
        assert_eq!(overridden.exec_argv, vec!["/root/.local/bin/google-chrome"]);

        // 4. Editing the existing override in-place (same filename) also invalidates fingerprint
        fs::write(
            &user_chrome,
            "[Desktop Entry]\nType=Application\nName=Google Chrome\nExec=/root/.local/bin/google-chrome --incognito %U\nCategories=Network;WebBrowser;\n",
        )
        .expect("edit user chrome override");
        assert!(sm.ensure_scanned_in(&dirs));
        let edited = sm
            .desktop_apps
            .iter()
            .find(|a| a.id == "google-chrome")
            .expect("edited chrome entry");
        assert_eq!(
            edited.exec_argv,
            vec!["/root/.local/bin/google-chrome", "--incognito"]
        );

        let _ = fs::remove_dir_all(&base);
    }

    #[test]
    fn test_start_menu_all_programs_mfu_uses_desktop_id() {
        let mut sm = StartMenuState::new();
        sm.apps_scanned = true;
        sm.mfu_loaded = true;
        sm.desktop_apps.push(
            parse_desktop_entry(
                "google-chrome",
                "[Desktop Entry]\nType=Application\nName=Google Chrome\nExec=/usr/bin/google-chrome-stable %U\nCategories=Network;WebBrowser;\n",
            )
            .expect("parse chrome desktop"),
        );

        // Expand Internet category in All Programs and launch Google Chrome
        sm.all_programs_mode = true;
        assert!(sm.activate_left_row(0, Lang::En).is_none());
        let launched = sm
            .activate_left_row(1, Lang::En)
            .expect("launch google-chrome");
        assert_eq!(launched, vec!["/usr/bin/google-chrome-stable"]);

        // MFU key matches DesktopAppEntry.id ("google-chrome"), not binary basename ("google-chrome-stable")
        assert_eq!(sm.mfu_counts.get("google-chrome").copied(), Some(1));
        assert!(!sm.mfu_counts.contains_key("google-chrome-stable"));

        // Default left pane now ranks Google Chrome in the dynamic MFU list
        let rows = sm.build_left_rows(Lang::En);
        assert!(rows.iter().any(|r| matches!(
            r,
            LeftListRow::MfuApp { app_key, .. } if app_key == "google-chrome"
        )));
    }
}
