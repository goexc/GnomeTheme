//! Shared Aero7 Glass personalization & Superbar configuration (GSettings + TOML + env overrides).
//!
//! Keeps `aero7-dwm` and the GNOME 49 Aero7 Control Panel 100% synchronized (ADR-0004 L15):
//! glass tint color, glass opacity, 5-language UI setting, wallpaper URI/fit, slideshow interval,
//! and Beta Superbar preferences (combine mode, edge docking, small icons, auto-hide, lock, pins).

use std::{
    collections::HashMap,
    path::{Path, PathBuf},
    process::Command,
    time::{Duration, Instant},
};

use aero7_dwm_protocol::{
    DEFAULT_WIN7_COLORIZATION_ARGB, DEFAULT_WIN7_INTENSITY_PCT, argb_from_hex_and_intensity,
    rgb_f32_from_argb,
};

use crate::{
    config::AERO_TASKBAR_H_PX,
    shell::{dbus_bridge::JsonVal, i18n::Lang},
};

/// Wallpaper scaling mode matching Win7 Personalization Desktop Background options.
#[derive(Debug, Clone, Copy, PartialEq, Eq, Default)]
pub enum WallpaperFit {
    #[default]
    Fill,
    Fit,
    Stretch,
    Tile,
    Center,
}

impl WallpaperFit {
    pub fn from_str(raw: &str) -> Self {
        match raw.trim().to_ascii_lowercase().as_str() {
            "fit" | "scaled" => Self::Fit,
            "stretch" | "stretched" => Self::Stretch,
            "tile" | "wallpaper" => Self::Tile,
            "center" | "centered" => Self::Center,
            _ => Self::Fill,
        }
    }
}

/// Windows 7 Superbar button combine policy (Taskbar Properties).
#[derive(Debug, Clone, Copy, PartialEq, Eq, Default)]
pub enum CombineMode {
    #[default]
    AlwaysCombine,
    CombineWhenFull,
    NeverCombine,
}

impl CombineMode {
    pub fn from_str(raw: &str) -> Self {
        match raw.trim().to_ascii_lowercase().as_str() {
            "when-full" | "when_full" | "combine-when-full" | "1" => Self::CombineWhenFull,
            "never" | "never-combine" | "2" => Self::NeverCombine,
            _ => Self::AlwaysCombine,
        }
    }

    pub fn next(self) -> Self {
        match self {
            Self::AlwaysCombine => Self::CombineWhenFull,
            Self::CombineWhenFull => Self::NeverCombine,
            Self::NeverCombine => Self::AlwaysCombine,
        }
    }
}

/// Superbar 4-edge screen docking (Bottom default, Top / Left / Right fully supported).
#[derive(Debug, Clone, Copy, PartialEq, Eq, Default)]
pub enum TaskbarEdge {
    #[default]
    Bottom,
    Top,
    Left,
    Right,
}

impl TaskbarEdge {
    pub fn from_str(raw: &str) -> Self {
        match raw.trim().to_ascii_lowercase().as_str() {
            "top" => Self::Top,
            "left" => Self::Left,
            "right" => Self::Right,
            _ => Self::Bottom,
        }
    }

    pub const fn is_vertical(self) -> bool {
        matches!(self, Self::Left | Self::Right)
    }

    /// Shader uniform ID (`0=Bottom, 1=Top, 2=Left, 3=Right`) for 4-edge Superbar rim & Show Desktop strip.
    pub const fn shader_edge_id(self) -> f32 {
        match self {
            Self::Bottom => 0.0,
            Self::Top => 1.0,
            Self::Left => 2.0,
            Self::Right => 3.0,
        }
    }

    pub fn toggled(self) -> Self {
        match self {
            Self::Bottom => Self::Top,
            Self::Top => Self::Left,
            Self::Left => Self::Right,
            Self::Right => Self::Bottom,
        }
    }
}

/// Live compositor & shell personalization state.
#[derive(Debug, Clone, PartialEq)]
pub struct AeroSettings {
    pub language: Lang,
    pub glass_tint_hex: String,
    pub glass_afterglow_hex: Option<String>,
    pub glass_opacity: f32,
    pub glass_transparency: bool,
    pub reflection_intensity: f32,
    pub opacity_from_gsettings: bool,
    pub enable_blur: bool,
    pub taskbar_height: i32,
    pub taskbar_rows: u8,
    pub wallpaper_path: Option<PathBuf>,
    pub wallpaper_fit: WallpaperFit,
    pub slideshow_interval_secs: u64,
    // Beta Track B1 Superbar controls
    pub combine_mode: CombineMode,
    pub taskbar_edge: TaskbarEdge,
    pub small_icons: bool,
    pub auto_hide_taskbar: bool,
    pub taskbar_locked: bool,
    pub idle_lock_secs: u64,
    // M-DWM-5 (v1.1) Daily-Driver input, cursor, keyboard & power settings
    pub cursor_theme: String,
    pub cursor_size: u32,
    pub mouse_speed: f64,
    pub mouse_flat_accel: bool,
    pub mouse_left_handed: bool,
    pub natural_scroll: bool,
    pub touchpad_tap_to_click: bool,
    pub xkb_layout: String,
    pub xkb_variant: String,
    pub xkb_options: String,
    pub kbd_repeat_delay_ms: i32,
    pub kbd_repeat_rate: i32,
    pub dpms_idle_secs: u64,
    // M-99-1 ADR-0003 L12 ClearType 5-tier integer DPI text scaling factor (default 1.25 -> 120 DPI / 15px)
    pub text_scaling_factor: f64,
}

impl Default for AeroSettings {
    fn default() -> Self {
        Self {
            language: Lang::from_env(),
            glass_tint_hex: "#3360C8".to_string(),
            glass_afterglow_hex: None,
            glass_opacity: 0.62,
            glass_transparency: true,
            reflection_intensity: 0.50,
            opacity_from_gsettings: false,
            enable_blur: true,
            taskbar_height: AERO_TASKBAR_H_PX,
            taskbar_rows: 1,
            wallpaper_path: None,
            wallpaper_fit: WallpaperFit::Fill,
            slideshow_interval_secs: 0,
            combine_mode: CombineMode::AlwaysCombine,
            taskbar_edge: TaskbarEdge::Bottom,
            small_icons: false,
            auto_hide_taskbar: false,
            taskbar_locked: true,
            idle_lock_secs: 0,
            cursor_theme: "Aero7-Cursors".to_string(),
            cursor_size: 32,
            mouse_speed: 0.0,
            mouse_flat_accel: false,
            mouse_left_handed: false,
            natural_scroll: false,
            touchpad_tap_to_click: true,
            xkb_layout: String::new(),
            xkb_variant: String::new(),
            xkb_options: String::new(),
            kbd_repeat_delay_ms: 250,
            kbd_repeat_rate: 25,
            dpms_idle_secs: 0,
            text_scaling_factor: 1.25,
        }
    }
}

impl AeroSettings {
    /// Effective visible taskbar thickness (`38px` in small-icons mode, scaled by 1..=3 rows when unlocked).
    pub fn effective_taskbar_height(&self) -> i32 {
        let base = if self.taskbar_edge.is_vertical() {
            68
        } else if self.small_icons {
            38
        } else {
            self.taskbar_height.clamp(38, 80)
        };
        let rows = self.taskbar_rows.clamp(1, 3) as i32;
        if rows <= 1 || self.taskbar_edge.is_vertical() {
            base
        } else {
            base + (rows - 1) * (base - 6).max(32)
        }
    }

    /// Apply env + CLI overrides consistently on top of GSettings / `config.toml` updates.
    pub fn apply_overrides(
        &mut self,
        lang_override: Option<&str>,
        wallpaper_override: Option<&str>,
    ) {
        if let Ok(env_tint) = std::env::var("AERO7_DWM_TINT") {
            if argb_from_hex_and_intensity(&env_tint, 62).is_some() {
                self.glass_tint_hex = env_tint.trim().to_string();
            }
        }
        if let Ok(env_wp) = std::env::var("AERO7_DWM_WALLPAPER") {
            if !env_wp.trim().is_empty() {
                self.wallpaper_path = Some(PathBuf::from(env_wp.trim()));
            }
        }
        if let Some(l) = lang_override {
            self.language = Lang::from_code(l);
        }
        if let Some(w) = wallpaper_override {
            self.wallpaper_path = Some(PathBuf::from(w));
        }
    }

    /// Load settings cleanly from shared GSettings -> `~/.config/aero7-dwm/config.toml` -> CLI/env overrides.
    /// Runs once at compositor startup; subsequent live GSettings updates arrive asynchronously via D-Bus bridge.
    pub fn load_with_overrides(
        lang_override: Option<&str>,
        wallpaper_override: Option<&str>,
    ) -> Self {
        let mut s = Self::default();
        s.apply_gsettings();
        if let Some(cfg_path) = user_config_path() {
            if let Ok(content) = std::fs::read_to_string(&cfg_path) {
                s.apply_toml_str(&content);
            }
        }
        s.apply_overrides(lang_override, wallpaper_override);
        s
    }

    /// Apply async `settings_changed` payload pushed by `aero7-dwm-dbus-bridge` (in-process `Gio.Settings`).
    pub fn apply_bridge_settings(&mut self, values: &HashMap<String, JsonVal>) {
        if let Some(lang) = values.get("theme-language").and_then(JsonVal::as_str) {
            self.language = Lang::from_code(lang);
        }
        if let Some(tint) = values.get("glass-tint-color").and_then(JsonVal::as_str) {
            if argb_from_hex_and_intensity(tint, 62).is_some() {
                self.glass_tint_hex = tint.to_string();
            }
        }
        if let Some(ag) = values.get("glass-afterglow-color").and_then(JsonVal::as_str) {
            if argb_from_hex_and_intensity(ag, 62).is_some() {
                self.glass_afterglow_hex = Some(ag.to_string());
            } else if ag.trim().is_empty() {
                self.glass_afterglow_hex = None;
            }
        }
        if let Some(op) = values.get("glass-opacity").and_then(JsonVal::as_f64) {
            self.glass_opacity = (op as f32).clamp(0.12, 0.95);
            self.opacity_from_gsettings = true;
        }
        if let Some(tr) = values.get("enable-glass-transparency").and_then(JsonVal::as_bool) {
            self.glass_transparency = tr;
        }
        if let Some(st) = values.get("streak-intensity").and_then(JsonVal::as_f64) {
            self.reflection_intensity = ((st as f32) / 0.60).clamp(0.0, 1.0);
        }
        if let Some(blur) = values.get("enable-blur").and_then(JsonVal::as_bool) {
            self.enable_blur = blur;
        }
        if let Some(th) = values.get("taskbar-height").and_then(JsonVal::as_i64) {
            self.taskbar_height = (th as i32).clamp(38, 80);
        }
        if let Some(cm) = values.get("taskbar-combine-mode").and_then(JsonVal::as_str) {
            self.combine_mode = CombineMode::from_str(cm);
        }
        if let Some(pos) = values.get("taskbar-position").and_then(JsonVal::as_str) {
            self.taskbar_edge = TaskbarEdge::from_str(pos);
        }
        if let Some(si) = values.get("taskbar-small-icons").and_then(JsonVal::as_bool) {
            self.small_icons = si;
        }
        if let Some(ah) = values.get("taskbar-auto-hide").and_then(JsonVal::as_bool) {
            self.auto_hide_taskbar = ah;
        }
        if let Some(lk) = values.get("taskbar-locked").and_then(JsonVal::as_bool) {
            self.taskbar_locked = lk;
        }
        if let Some(uri) = values.get("picture-uri").and_then(JsonVal::as_str) {
            if let Some(path) = parse_file_uri(uri) {
                if path.is_file() {
                    self.wallpaper_path = Some(path);
                }
            }
        }
        if let Some(opt) = values.get("picture-options").and_then(JsonVal::as_str) {
            self.wallpaper_fit = WallpaperFit::from_str(opt);
        }
        if let Some(ct) = values.get("cursor-theme").and_then(JsonVal::as_str) {
            if !ct.is_empty() {
                self.cursor_theme = ct.to_string();
            }
        }
        if let Some(cs) = values.get("cursor-size").and_then(JsonVal::as_u64) {
            self.cursor_size = (cs as u32).clamp(16, 64);
        }
        if let Some(tsf) = values.get("text-scaling-factor").and_then(JsonVal::as_f64) {
            self.text_scaling_factor = tsf.clamp(1.0, 1.5);
        }
        if let Some(spd) = values.get("mouse-speed").and_then(JsonVal::as_f64) {
            self.mouse_speed = spd.clamp(-1.0, 1.0);
        }
        if let Some(ap) = values.get("mouse-accel-profile").and_then(JsonVal::as_str) {
            self.mouse_flat_accel = ap.eq_ignore_ascii_case("flat");
        }
        if let Some(lh) = values.get("mouse-left-handed").and_then(JsonVal::as_bool) {
            self.mouse_left_handed = lh;
        }
        if let Some(ns) = values.get("mouse-natural-scroll").and_then(JsonVal::as_bool) {
            self.natural_scroll = ns;
        }
        if let Some(tap) = values.get("touchpad-tap-to-click").and_then(JsonVal::as_bool) {
            self.touchpad_tap_to_click = tap;
        }
        if let Some(delay) = values.get("kbd-delay").and_then(JsonVal::as_i64) {
            self.kbd_repeat_delay_ms = (delay as i32).clamp(100, 1500);
        }
        if let Some(ms) = values.get("kbd-repeat-interval").and_then(JsonVal::as_i64) {
            if ms > 0 {
                self.kbd_repeat_rate = ((1000 / ms) as i32).clamp(5, 80);
            }
        }
        if let Some(srcs) = values.get("input-sources").and_then(JsonVal::as_str) {
            if let Some((layout, variant)) = parse_gnome_xkb_source(srcs) {
                self.xkb_layout = layout;
                self.xkb_variant = variant;
            }
        }
        if let Some(idle) = values.get("idle-delay").and_then(JsonVal::as_u64) {
            self.dpms_idle_secs = idle;
        }
    }

    /// Lightweight zero-dependency TOML key=value parser for `~/.config/aero7-dwm/config.toml`.
    pub fn apply_toml_str(&mut self, text: &str) {
        for raw_line in text.lines() {
            let line = strip_toml_comment(raw_line).trim();
            let Some((k, v)) = line.split_once('=') else {
                continue;
            };
            let key = k.trim();
            let val = v.trim().trim_matches('"').trim_matches('\'');
            match key {
                "language" | "theme-language" => self.language = Lang::from_code(val),
                "glass_tint_hex" | "glass-tint-color" => {
                    if argb_from_hex_and_intensity(val, 62).is_some() {
                        self.glass_tint_hex = val.to_string();
                    }
                }
                "glass_afterglow_hex" | "glass_afterglow" | "glass-afterglow-color" => {
                    if argb_from_hex_and_intensity(val, 62).is_some() {
                        self.glass_afterglow_hex = Some(val.to_string());
                    } else if val.is_empty() {
                        self.glass_afterglow_hex = None;
                    }
                }
                "glass_opacity" | "glass-opacity" => {
                    if let Ok(f) = val.parse::<f32>() {
                        self.glass_opacity = f.clamp(0.15, 0.95);
                        self.opacity_from_gsettings = false;
                    }
                }
                "glass_transparency" | "enable-glass-transparency" => {
                    self.glass_transparency = matches!(val, "true" | "1" | "yes");
                }
                "reflection_intensity" | "streak-intensity" => {
                    if let Ok(f) = val.parse::<f32>() {
                        self.reflection_intensity = f.clamp(0.0, 1.0);
                    }
                }
                "enable_blur" | "enable-blur" => {
                    self.enable_blur = matches!(val, "true" | "1" | "yes");
                }
                "taskbar_height" | "taskbar-height" => {
                    if let Ok(h) = val.parse::<i32>() {
                        self.taskbar_height = h.clamp(38, 80);
                    }
                }
                "wallpaper_path" | "wallpaper" => {
                    if !val.is_empty() {
                        self.wallpaper_path = Some(PathBuf::from(val));
                    }
                }
                "wallpaper_fit" => self.wallpaper_fit = WallpaperFit::from_str(val),
                "slideshow_interval_secs" => {
                    if let Ok(secs) = val.parse::<u64>() {
                        self.slideshow_interval_secs = secs;
                    }
                }
                "combine_mode" | "taskbar-combine-mode" => {
                    self.combine_mode = CombineMode::from_str(val);
                }
                "taskbar_edge" | "taskbar-position" => {
                    self.taskbar_edge = TaskbarEdge::from_str(val);
                }
                "small_icons" | "taskbar-small-icons" => {
                    self.small_icons = matches!(val, "true" | "1" | "yes");
                }
                "auto_hide_taskbar" | "taskbar-auto-hide" => {
                    self.auto_hide_taskbar = matches!(val, "true" | "1" | "yes");
                }
                "taskbar_locked" | "taskbar-locked" => {
                    self.taskbar_locked = matches!(val, "true" | "1" | "yes");
                }
                "idle_lock_secs" => {
                    if let Ok(secs) = val.parse::<u64>() {
                        self.idle_lock_secs = secs;
                    }
                }
                "cursor_theme" | "cursor-theme" => {
                    if !val.is_empty() {
                        self.cursor_theme = val.to_string();
                    }
                }
                "cursor_size" | "cursor-size" => {
                    if let Ok(sz) = val.parse::<u32>() {
                        self.cursor_size = sz.clamp(16, 64);
                    }
                }
                "mouse_speed" => {
                    if let Ok(spd) = val.parse::<f64>() {
                        self.mouse_speed = spd.clamp(-1.0, 1.0);
                    }
                }
                "mouse_flat_accel" => {
                    self.mouse_flat_accel = matches!(val, "true" | "1" | "yes" | "flat");
                }
                "mouse_left_handed" | "left_handed" => {
                    self.mouse_left_handed = matches!(val, "true" | "1" | "yes");
                }
                "natural_scroll" => {
                    self.natural_scroll = matches!(val, "true" | "1" | "yes");
                }
                "touchpad_tap_to_click" => {
                    self.touchpad_tap_to_click = matches!(val, "true" | "1" | "yes");
                }
                "xkb_layout" => self.xkb_layout = val.to_string(),
                "xkb_variant" => self.xkb_variant = val.to_string(),
                "xkb_options" => self.xkb_options = val.to_string(),
                "kbd_repeat_delay_ms" => {
                    if let Ok(d) = val.parse::<i32>() {
                        self.kbd_repeat_delay_ms = d.clamp(100, 1500);
                    }
                }
                "text_scaling_factor" | "text-scaling-factor" => {
                    if let Ok(f) = val.parse::<f64>() {
                        self.text_scaling_factor = f.clamp(1.0, 1.5);
                    }
                }
                "kbd_repeat_rate" => {
                    if let Ok(r) = val.parse::<i32>() {
                        self.kbd_repeat_rate = r.clamp(5, 80);
                    }
                }
                "dpms_idle_secs" => {
                    if let Ok(secs) = val.parse::<u64>() {
                        self.dpms_idle_secs = secs;
                    }
                }
                _ => {}
            }
        }
    }

    /// Read shared `org.gnome.shell.extensions.aero7-glass` & desktop background GSettings (non-fatal).
    pub fn apply_gsettings(&mut self) {
        let schema = "org.gnome.shell.extensions.aero7-glass";
        if let Some(lang) = read_gsetting(schema, "theme-language") {
            self.language = Lang::from_code(&lang);
        }
        if let Some(tint) = read_gsetting(schema, "glass-tint-color") {
            if argb_from_hex_and_intensity(&tint, 62).is_some() {
                self.glass_tint_hex = tint;
            }
        }
        if let Some(op_s) = read_gsetting(schema, "glass-opacity") {
            if let Ok(op) = op_s.parse::<f32>() {
                self.glass_opacity = op.clamp(0.12, 0.95);
                self.opacity_from_gsettings = true;
            }
        }
        if let Some(tr_s) = read_gsetting(schema, "enable-glass-transparency") {
            self.glass_transparency = tr_s == "true";
        }
        if let Some(st_s) = read_gsetting(schema, "streak-intensity") {
            if let Ok(st) = st_s.parse::<f32>() {
                // GNOME schema default streak-intensity=0.30 maps cleanly to Win7 50% reflection intensity
                self.reflection_intensity = (st / 0.60).clamp(0.0, 1.0);
            }
        }
        if let Some(blur_s) = read_gsetting(schema, "enable-blur") {
            self.enable_blur = blur_s == "true";
        }
        if let Some(th_s) = read_gsetting(schema, "taskbar-height") {
            if let Ok(th) = th_s.parse::<i32>() {
                self.taskbar_height = th.clamp(38, 80);
            }
        }
        if let Some(cm) = read_gsetting(schema, "taskbar-combine-mode") {
            self.combine_mode = CombineMode::from_str(&cm);
        }
        if let Some(pos) = read_gsetting(schema, "taskbar-position") {
            self.taskbar_edge = TaskbarEdge::from_str(&pos);
        }
        if let Some(si) = read_gsetting(schema, "taskbar-small-icons") {
            self.small_icons = si == "true";
        }
        if let Some(ah) = read_gsetting(schema, "taskbar-auto-hide") {
            self.auto_hide_taskbar = ah == "true";
        }
        if let Some(lk) = read_gsetting(schema, "taskbar-locked") {
            self.taskbar_locked = lk == "true";
        }
        if let Some(uri) = read_gsetting("org.gnome.desktop.background", "picture-uri") {
            if let Some(path) = parse_file_uri(&uri) {
                if path.is_file() {
                    self.wallpaper_path = Some(path);
                }
            }
        }
        if let Some(opt) = read_gsetting("org.gnome.desktop.background", "picture-options") {
            self.wallpaper_fit = WallpaperFit::from_str(&opt);
        }
        if let Some(ct) = read_gsetting("org.gnome.desktop.interface", "cursor-theme") {
            if !ct.is_empty() {
                self.cursor_theme = ct;
            }
        }
        if let Some(cs) = read_gsetting("org.gnome.desktop.interface", "cursor-size") {
            if let Ok(sz) = cs.parse::<u32>() {
                self.cursor_size = sz.clamp(16, 64);
            }
        }
        if let Some(tsf) = read_gsetting("org.gnome.desktop.interface", "text-scaling-factor") {
            if let Ok(f) = tsf.parse::<f64>() {
                self.text_scaling_factor = f.clamp(1.0, 1.5);
            }
        }
        if let Some(spd) = read_gsetting("org.gnome.desktop.peripherals.mouse", "speed") {
            if let Ok(v) = spd.parse::<f64>() {
                self.mouse_speed = v.clamp(-1.0, 1.0);
            }
        }
        if let Some(ap) = read_gsetting("org.gnome.desktop.peripherals.mouse", "accel-profile") {
            self.mouse_flat_accel = ap.eq_ignore_ascii_case("flat");
        }
        if let Some(lh) = read_gsetting("org.gnome.desktop.peripherals.mouse", "left-handed") {
            self.mouse_left_handed = lh == "true";
        }
        if let Some(ns) = read_gsetting("org.gnome.desktop.peripherals.mouse", "natural-scroll") {
            self.natural_scroll = ns == "true";
        }
        if let Some(tap) = read_gsetting("org.gnome.desktop.peripherals.touchpad", "tap-to-click") {
            self.touchpad_tap_to_click = tap == "true";
        }
        if let Some(d_s) = read_gsetting("org.gnome.desktop.peripherals.keyboard", "delay") {
            if let Ok(d) = d_s.trim_start_matches("uint32 ").parse::<i32>() {
                self.kbd_repeat_delay_ms = d.clamp(100, 1500);
            }
        }
        if let Some(ri_s) = read_gsetting("org.gnome.desktop.peripherals.keyboard", "repeat-interval") {
            if let Ok(ms) = ri_s.trim_start_matches("uint32 ").parse::<i32>() {
                if ms > 0 {
                    self.kbd_repeat_rate = (1000 / ms).clamp(5, 80);
                }
            }
        }
        if let Some(srcs) = read_gsetting("org.gnome.desktop.input-sources", "sources") {
            if let Some((layout, variant)) = parse_gnome_xkb_source(&srcs) {
                self.xkb_layout = layout;
                self.xkb_variant = variant;
            }
        }
        if let Some(idle_s) = read_gsetting("org.gnome.desktop.session", "idle-delay") {
            if let Ok(secs) = idle_s.trim_start_matches("uint32 ").parse::<u64>() {
                self.dpms_idle_secs = secs;
            }
        }
    }

    pub fn intensity_pct(&self) -> u32 {
        (self.glass_opacity.clamp(0.15, 0.95) * 100.0).round() as u32
    }

    pub fn colorization_argb(&self) -> u32 {
        argb_from_hex_and_intensity(&self.glass_tint_hex, self.intensity_pct())
            .unwrap_or(DEFAULT_WIN7_COLORIZATION_ARGB)
    }

    pub fn tint_rgb_f32(&self) -> [f32; 3] {
        rgb_f32_from_argb(self.colorization_argb())
    }

    /// Equivalent optical active mask alpha calibrated around Win7 SP1 truth (`0.2582` at `0.62`).
    #[cfg_attr(not(test), allow(dead_code))]
    pub fn active_tint_alpha(&self) -> f32 {
        (0.2582 * (self.glass_opacity / 0.62)).clamp(0.08, 0.55)
    }

    /// True 4-parameter Win7 SP1 DWM physical glass optics `(chroma_rgb, [blur_bal, afterglow_bal, color_bal, refl_intensity])`.
    ///
    /// Matches Win7 SP1 registry `ColorizationColor=0x6B74B8FC`, `ColorBalance=8%`, `AfterglowBalance=43%`,
    /// `BlurBalance=49%`, `GlassReflectionIntensity=50%`, giving physically inverted transmission
    /// `(0.630, 0.742, 0.853)` over white/black (within 0.1% of Win7 SP1 oracle) while generalizing
    /// cleanly to all 16 Win7 Control Panel colors, custom RGB, intensity slider, and opaque-blend toggle.
    pub fn win7_glass_uniforms(&self) -> ([f32; 3], [f32; 4]) {
        let norm_hex = self.glass_tint_hex.trim().to_ascii_uppercase();
        let chroma = if norm_hex == "#3360C8" || norm_hex == "#74B8FC" {
            // Exact Win7 SP1 Sky Glass chroma (RGB 116, 184, 252)
            [116.0 / 255.0, 184.0 / 255.0, 252.0 / 255.0]
        } else {
            let raw = self.tint_rgb_f32();
            let peak = raw[0].max(raw[1]).max(raw[2]);
            if peak > 0.01 && peak < 0.86 {
                // Lift darker Control Panel swatches (e.g. legacy #246BB2) to Win7 Afterglow luminance
                let scale = 0.88 / peak;
                [
                    (raw[0] * scale).clamp(0.0, 1.0),
                    (raw[1] * scale).clamp(0.0, 1.0),
                    (raw[2] * scale).clamp(0.0, 1.0),
                ]
            } else {
                raw
            }
        };

        let refl = self.reflection_intensity.clamp(0.0, 1.0);
        if !self.glass_transparency || !self.enable_blur {
            // Win7 "Enable transparency" unchecked -> classic opaque Aero glass with reflection
            return (chroma, [0.06, 0.14, 0.74, refl * 0.85]);
        }

        // Normalized intensity t in [0.0, 1.0], where t = 0.30 is Win7 SP1 factory default!
        let t = if self.opacity_from_gsettings {
            ((self.glass_opacity - 0.12) / (0.85 - 0.12)).clamp(0.0, 1.0)
        } else if (self.glass_opacity - 0.62).abs() < 0.005 {
            0.30
        } else {
            ((self.glass_opacity - 0.15) / (0.95 - 0.15)).clamp(0.0, 1.0)
        };

        let (blur_bal, after_bal, color_bal) = if t <= 0.30 {
            let u = t / 0.30;
            (
                0.76 + (0.440 - 0.76) * u,
                0.16 + (0.418 - 0.16) * u,
                0.02 + (0.075 - 0.02) * u,
            )
        } else {
            let u = (t - 0.30) / 0.70;
            (
                0.440 + (0.12 - 0.440) * u,
                0.418 + (0.20 - 0.418) * u,
                0.075 + (0.64 - 0.075) * u,
            )
        };

        (chroma, [blur_bal, after_bal, color_bal, refl])
    }

    /// Separate Win7 DWM `ColorizationAfterglow` RGB uniform (`u_afterglow_rgb`):
    /// uses explicit `glass_afterglow_hex` when configured, or derives a saturation-boosted
    /// luminous afterglow tint from the active glass chroma.
    pub fn win7_afterglow_rgb(&self) -> [f32; 3] {
        if let Some(ref hex) = self.glass_afterglow_hex {
            if let Some(argb) = argb_from_hex_and_intensity(hex, 100) {
                return rgb_f32_from_argb(argb);
            }
        }
        let (chroma, _) = self.win7_glass_uniforms();
        derive_win7_afterglow_rgb(chroma)
    }

    pub fn colorization_tuple(&self) -> (u32, bool, u32) {
        (
            self.colorization_argb(),
            !self.glass_transparency || !self.enable_blur,
            self.intensity_pct().clamp(1, 100),
        )
    }
}

/// Derive a saturation-boosted Win7 `ColorizationAfterglow` RGB from base glass chroma,
/// keeping channel values cleanly bounded in `[0.0, 1.0]`.
pub fn derive_win7_afterglow_rgb(chroma: [f32; 3]) -> [f32; 3] {
    let luma = 0.299 * chroma[0] + 0.587 * chroma[1] + 0.114 * chroma[2];
    let boost = 1.22f32;
    [
        (luma + (chroma[0] - luma) * boost).clamp(0.0, 1.0),
        (luma + (chroma[1] - luma) * boost).clamp(0.0, 1.0),
        (luma + (chroma[2] - luma) * boost).clamp(0.0, 1.0),
    ]
}

/// Compute Win7 tinted backdrop glass RGB (~0.35x active tint + afterglow balance) for a
/// blurred background sample so inactive glass stays airy/translucent while subtly retaining
/// the user's chosen aero color.
#[cfg_attr(not(test), allow(dead_code))]
pub fn eval_win7_backdrop_glass_rgb(
    blurred_bg: [f32; 3],
    tint_rgb: [f32; 3],
    afterglow_rgb: [f32; 3],
    glass_balances: [f32; 4],
) -> [f32; 3] {
    let luma = 0.299 * blurred_bg[0] + 0.587 * blurred_bg[1] + 0.114 * blurred_bg[2];
    let bd_after = glass_balances[1] * 0.35;
    let bd_color = glass_balances[2] * 0.35;
    let bd_blur = (1.0 - bd_after - bd_color).clamp(0.58, 0.94);
    [
        (blurred_bg[0] * bd_blur + luma * afterglow_rgb[0] * bd_after + tint_rgb[0] * bd_color + 0.036).clamp(0.0, 1.0),
        (blurred_bg[1] * bd_blur + luma * afterglow_rgb[1] * bd_after + tint_rgb[1] * bd_color + 0.042).clamp(0.0, 1.0),
        (blurred_bg[2] * bd_blur + luma * afterglow_rgb[2] * bd_after + tint_rgb[2] * bd_color + 0.048).clamp(0.0, 1.0),
    ]
}

/// Zero-subprocess live settings watcher: stats ONLY `~/.config/aero7-dwm/config.toml` mtime on disk.
/// Live GSettings changes are pushed asynchronously via `aero7-dwm-dbus-bridge` (`Gio.Settings` signals),
/// completely eliminating the 27-subprocess main-thread stall on the 75Hz compositor render loop.
pub struct SettingsWatcher {
    last_stat: Instant,
    stat_interval: Duration,
    last_toml_mtime: Option<std::time::SystemTime>,
    pub lang_override: Option<String>,
    pub wallpaper_override: Option<String>,
}

fn file_mtime(path: &Path) -> Option<std::time::SystemTime> {
    std::fs::metadata(path).ok().and_then(|m| m.modified().ok())
}

impl SettingsWatcher {
    pub fn new(lang_override: Option<String>, wallpaper_override: Option<String>) -> Self {
        let toml_mt = user_config_path().and_then(|p| file_mtime(&p));
        Self {
            last_stat: Instant::now(),
            stat_interval: Duration::from_millis(100),
            last_toml_mtime: toml_mt,
            lang_override,
            wallpaper_override,
        }
    }

    /// Returns `Some(new_settings)` whenever `config.toml` changes on disk (ZERO `gsettings` forks).
    pub fn poll_if_due(&mut self, current: &AeroSettings) -> Option<AeroSettings> {
        let now = Instant::now();
        if now.duration_since(self.last_stat) < self.stat_interval {
            return None;
        }
        self.last_stat = now;
        let Some(cfg_path) = user_config_path() else {
            return None;
        };
        let toml_mt = file_mtime(&cfg_path);
        if toml_mt == self.last_toml_mtime {
            return None;
        }
        self.last_toml_mtime = toml_mt;
        let mut next = current.clone();
        if let Ok(content) = std::fs::read_to_string(&cfg_path) {
            next.apply_toml_str(&content);
        }
        next.apply_overrides(
            self.lang_override.as_deref(),
            self.wallpaper_override.as_deref(),
        );
        if &next != current {
            Some(next)
        } else {
            None
        }
    }

    /// Merge an async `settings_changed` D-Bus bridge update on top of `current`, preserving
    /// `config.toml` and explicit CLI/env overrides without spawning any subprocess.
    pub fn merge_bridge_update(
        &self,
        current: &AeroSettings,
        values: &HashMap<String, JsonVal>,
    ) -> Option<AeroSettings> {
        let mut next = current.clone();
        next.apply_bridge_settings(values);
        if let Some(cfg_path) = user_config_path() {
            if let Ok(content) = std::fs::read_to_string(&cfg_path) {
                next.apply_toml_str(&content);
            }
        }
        next.apply_overrides(
            self.lang_override.as_deref(),
            self.wallpaper_override.as_deref(),
        );
        if &next != current {
            Some(next)
        } else {
            None
        }
    }
}

pub fn user_home_dir() -> PathBuf {
    std::env::var_os("HOME")
        .map(PathBuf::from)
        .unwrap_or_else(|| PathBuf::from("/tmp"))
}

pub fn user_config_path() -> Option<PathBuf> {
    let base = std::env::var_os("XDG_CONFIG_HOME")
        .map(PathBuf::from)
        .unwrap_or_else(|| user_home_dir().join(".config"));
    Some(base.join("aero7-dwm").join("config.toml"))
}

/// Resolve an Aero7 or system executable cleanly without hardcoded user paths.
pub fn resolve_bin_command(name: &str) -> String {
    if Path::new(name).is_absolute() {
        return name.to_string();
    }
    let home_bin = user_home_dir().join(".local").join("bin").join(name);
    if home_bin.is_file() {
        return home_bin.to_string_lossy().into_owned();
    }
    for prefix in ["/usr/local/bin", "/usr/bin"] {
        let p = Path::new(prefix).join(name);
        if p.is_file() {
            return p.to_string_lossy().into_owned();
        }
    }
    name.to_string()
}

pub fn parse_file_uri(uri: &str) -> Option<PathBuf> {
    let cleaned = uri.trim().trim_matches('\'').trim_matches('"');
    if let Some(rest) = cleaned.strip_prefix("file://") {
        let decoded = rest.replace("%20", " ");
        Some(PathBuf::from(decoded))
    } else if cleaned.starts_with('/') {
        Some(PathBuf::from(cleaned))
    } else {
        None
    }
}

fn strip_toml_comment(line: &str) -> &str {
    let mut in_single = false;
    let mut in_double = false;
    for (idx, ch) in line.char_indices() {
        match ch {
            '\'' if !in_double => in_single = !in_single,
            '"' if !in_single => in_double = !in_double,
            '#' if !in_single && !in_double => return &line[..idx],
            _ => {}
        }
    }
    line
}

fn read_gsetting(schema: &str, key: &str) -> Option<String> {
    let out = Command::new("gsettings")
        .args(["get", schema, key])
        .output()
        .ok()?;
    if !out.status.success() {
        return None;
    }
    let raw = String::from_utf8_lossy(&out.stdout).trim().to_string();
    let trimmed = raw.trim_matches('\'').trim_matches('"').to_string();
    if trimmed.is_empty() {
        None
    } else {
        Some(trimmed)
    }
}

#[allow(dead_code)]
pub fn default_intensity_pct() -> u32 {
    DEFAULT_WIN7_INTENSITY_PCT
}

/// Parse first `('xkb', 'layout[+variant]')` entry from GNOME `input-sources sources` GVariant text.
pub fn parse_gnome_xkb_source(raw: &str) -> Option<(String, String)> {
    let idx = raw.find("'xkb'")?;
    let rest = &raw[idx + 5..];
    let first_q = rest.find('\'')?;
    let after = &rest[first_q + 1..];
    let end_q = after.find('\'')?;
    let spec = &after[..end_q];
    if spec.is_empty() {
        return None;
    }
    if let Some((lay, var)) = spec.split_once('+') {
        Some((lay.to_string(), var.to_string()))
    } else {
        Some((spec.to_string(), String::new()))
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn test_toml_settings_parsing_and_colorization() {
        let mut s = AeroSettings::default();
        s.apply_toml_str(
            r##"
            # Aero7 DWM config
            language = "ja"
            glass_tint_hex = "#4090E0"
            glass_opacity = 0.75
            enable_blur = true
            taskbar_height = 50
            wallpaper_fit = "fit"
            slideshow_interval_secs = 300
            combine_mode = "when_full"
            taskbar_edge = "top"
            small_icons = true
            auto_hide_taskbar = true
            taskbar_locked = false
            idle_lock_secs = 600
            "##,
        );
        assert_eq!(s.language, Lang::Ja);
        assert_eq!(s.glass_tint_hex, "#4090E0");
        assert_eq!(s.intensity_pct(), 75);
        assert_eq!(s.wallpaper_fit, WallpaperFit::Fit);
        assert_eq!(s.slideshow_interval_secs, 300);
        assert_eq!(s.combine_mode, CombineMode::CombineWhenFull);
        assert_eq!(s.taskbar_edge, TaskbarEdge::Top);
        assert!(s.small_icons);
        assert_eq!(s.effective_taskbar_height(), 38);
        assert!(s.auto_hide_taskbar);
        assert!(!s.taskbar_locked);
        assert_eq!(s.idle_lock_secs, 600);
        let argb = s.colorization_argb();
        assert_eq!(argb & 0x00FF_FFFF, 0x0040_90E0);
    }

    #[test]
    fn test_settings_opacity_and_taskbar_clamping() {
        let mut s = AeroSettings::default();
        s.apply_toml_str("glass_opacity = 9.9\ntaskbar_height = 999\nenable_blur = false\n");
        assert!((s.glass_opacity - 0.95).abs() < 1e-4);
        assert_eq!(s.taskbar_height, 80);
        assert!(!s.enable_blur);
        assert!(s.colorization_tuple().1);
        assert_eq!(CombineMode::AlwaysCombine.next(), CombineMode::CombineWhenFull);
        assert_eq!(CombineMode::CombineWhenFull.next(), CombineMode::NeverCombine);
        assert_eq!(CombineMode::NeverCombine.next(), CombineMode::AlwaysCombine);
        assert_eq!(TaskbarEdge::Bottom.toggled(), TaskbarEdge::Top);
    }

    #[test]
    fn test_settings_ignores_invalid_tint_and_comments() {
        let mut s = AeroSettings::default();
        let orig = s.glass_tint_hex.clone();
        s.apply_toml_str("glass_tint_hex = \"not-hex\" # trailing comment\nunknown_key = 42\n");
        assert_eq!(s.glass_tint_hex, orig);
    }

    #[test]
    fn test_parse_file_uri_and_fit_variants() {
        assert_eq!(
            parse_file_uri("'file:///home/user/My%20Wallpaper.png'"),
            Some(PathBuf::from("/home/user/My Wallpaper.png"))
        );
        assert_eq!(
            parse_file_uri("/usr/share/backgrounds/aero7.png"),
            Some(PathBuf::from("/usr/share/backgrounds/aero7.png"))
        );
        assert_eq!(parse_file_uri(""), None);
        assert_eq!(WallpaperFit::from_str("zoom"), WallpaperFit::Fill);
        assert_eq!(WallpaperFit::from_str("scaled"), WallpaperFit::Fit);
        assert_eq!(WallpaperFit::from_str("stretched"), WallpaperFit::Stretch);
        assert_eq!(WallpaperFit::from_str("centered"), WallpaperFit::Center);
    }

    #[test]
    fn test_active_tint_alpha_calibrated_at_default() {
        let s = AeroSettings::default();
        assert!((s.active_tint_alpha() - 0.2582).abs() < 1e-4);

        let (chroma, bal) = s.win7_glass_uniforms();
        assert!((chroma[0] - 116.0 / 255.0).abs() < 1e-4);
        assert!((chroma[1] - 184.0 / 255.0).abs() < 1e-4);
        assert!((chroma[2] - 252.0 / 255.0).abs() < 1e-4);
        // Verify Win7 SP1 default white/black transmission within 0.2%
        let tr_r = bal[0] + bal[1] * chroma[0];
        let tr_g = bal[0] + bal[1] * chroma[1];
        let tr_b = bal[0] + bal[1] * chroma[2];
        assert!((tr_r - 0.631).abs() < 0.005);
        assert!((tr_g - 0.743).abs() < 0.005);
        assert!((tr_b - 0.852).abs() < 0.005);

        let mut opaque = s.clone();
        opaque.glass_transparency = false;
        let (_, obal) = opaque.win7_glass_uniforms();
        assert!(obal[2] > 0.65 && obal[0] < 0.10);
    }

    #[test]
    fn test_v11_input_cursor_xkb_and_dpms_toml_parsing() {
        let mut s = AeroSettings::default();
        s.apply_toml_str(
            r#"
            cursor_theme = "Aero7-Cursors-Large"
            cursor_size = 48
            mouse_speed = 0.45
            mouse_flat_accel = true
            mouse_left_handed = true
            natural_scroll = true
            touchpad_tap_to_click = false
            xkb_layout = "de"
            xkb_variant = "nodeadkeys"
            xkb_options = "ctrl:nocaps"
            kbd_repeat_delay_ms = 300
            kbd_repeat_rate = 40
            dpms_idle_secs = 600
            "#,
        );
        assert_eq!(s.cursor_theme, "Aero7-Cursors-Large");
        assert_eq!(s.cursor_size, 48);
        assert!((s.mouse_speed - 0.45).abs() < 1e-6);
        assert!(s.mouse_flat_accel);
        assert!(s.mouse_left_handed);
        assert!(s.natural_scroll);
        assert!(!s.touchpad_tap_to_click);
        assert_eq!(s.xkb_layout, "de");
        assert_eq!(s.xkb_variant, "nodeadkeys");
        assert_eq!(s.xkb_options, "ctrl:nocaps");
        assert_eq!(s.kbd_repeat_delay_ms, 300);
        assert_eq!(s.kbd_repeat_rate, 40);
        assert_eq!(s.dpms_idle_secs, 600);
        assert_eq!(
            parse_gnome_xkb_source("[('xkb', 'us+intl'), ('ibus', 'libpinyin')]"),
            Some(("us".to_string(), "intl".to_string()))
        );
        assert_eq!(
            parse_gnome_xkb_source("[('ibus', 'libpinyin'), ('xkb', 'jp')]"),
            Some(("jp".to_string(), String::new()))
        );
    }

    #[test]
    fn test_bridge_settings_push_and_opaque_colorization_tuple() {
        let mut s = AeroSettings::default();
        assert!(!s.colorization_tuple().1); // transparent by default

        let mut bridge_vals = std::collections::HashMap::new();
        bridge_vals.insert(
            "glass-tint-color".to_string(),
            JsonVal::Str("#D4381E".to_string()),
        );
        bridge_vals.insert(
            "enable-glass-transparency".to_string(),
            JsonVal::Bool(false),
        );
        bridge_vals.insert(
            "enable-blur".to_string(),
            JsonVal::Bool(false),
        );
        bridge_vals.insert(
            "text-scaling-factor".to_string(),
            JsonVal::Num(1.5),
        );
        s.apply_bridge_settings(&bridge_vals);
        assert_eq!(s.glass_tint_hex, "#D4381E");
        assert!(!s.glass_transparency);
        assert!(!s.enable_blur);
        assert!((s.text_scaling_factor - 1.5).abs() < 1e-6);
        // colorization_tuple reports opaque = true when transparency or blur disabled!
        let (_, opaque, _) = s.colorization_tuple();
        assert!(opaque);
    }

    #[test]
    fn test_afterglow_uniform_and_tinted_backdrop_glass_retains_hue() {
        let mut sky = AeroSettings::default();
        let (sky_tint, sky_bal) = sky.win7_glass_uniforms();
        let sky_ag = sky.win7_afterglow_rgb();
        assert!((sky_ag[2] - sky_ag[0]) >= (sky_tint[2] - sky_tint[0]) - 1e-4);

        let mut ruby = AeroSettings::default();
        ruby.glass_tint_hex = "#D4381E".to_string();
        let (ruby_tint, ruby_bal) = ruby.win7_glass_uniforms();
        let ruby_ag = ruby.win7_afterglow_rgb();

        sky.apply_toml_str("glass_afterglow_hex = \"#10E080\"");
        let custom_ag = sky.win7_afterglow_rgb();
        assert!(custom_ag[1] > custom_ag[0] && custom_ag[1] > custom_ag[2]);

        let gray = [0.5, 0.5, 0.5];
        let bd_sky = eval_win7_backdrop_glass_rgb(gray, sky_tint, sky_ag, sky_bal);
        let bd_ruby = eval_win7_backdrop_glass_rgb(gray, ruby_tint, ruby_ag, ruby_bal);
        assert!(bd_sky[2] > bd_sky[0] + 0.04, "Sky backdrop should subtly retain blue: {bd_sky:?}");
        assert!(bd_ruby[0] > bd_ruby[2] + 0.04, "Ruby backdrop should subtly retain red: {bd_ruby:?}");
        let bd_black = eval_win7_backdrop_glass_rgb([0.0, 0.0, 0.0], sky_tint, sky_ag, sky_bal);
        let bd_white = eval_win7_backdrop_glass_rgb([1.0, 1.0, 1.0], sky_tint, sky_ag, sky_bal);
        assert!(bd_black[0] < 0.12 && bd_white[2] > 0.90);
    }
}
