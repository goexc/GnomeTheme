//! Dual-Track `AeroThemeAtlas` 2D Sprite Loader (Clean-Room Default + Local BYOA Override).
//!
//! Searches user-installed `~/.local/share/aero7-glass/atlas/`, `byoa-dwm/`, and extension assets
//! for precompiled Win7/clean-room RGBA sprites (`tray_*`, `user_avatar_frame`, `shortcut_arrow`,
//! `clock_dial`, `start_orb_*`, `taskbar_tile_strip`), caching premultiplied Cairo ARGB32 buffers
//! in memory so Scheme I shell overlays render authentic Win7 sprites with zero disk churn.

use std::{
    collections::HashMap,
    path::PathBuf,
    sync::{Mutex, OnceLock},
};

use crate::shell::{
    cairo_util::{load_argb32_native, load_scaled_argb32_aspect},
    settings::user_home_dir,
};

#[derive(Debug, Clone)]
pub struct AtlasSprite {
    pub w: i32,
    pub h: i32,
    pub argb: Vec<u8>,
}

struct AtlasCache {
    search_dirs: Vec<PathBuf>,
    sprites: HashMap<(String, i32, i32), Option<AtlasSprite>>,
}

static GLOBAL_ATLAS: OnceLock<Mutex<AtlasCache>> = OnceLock::new();

/// Ordered runtime search paths for `AeroThemeAtlas` sprites (BYOA-merged `atlas/` first).
pub fn discover_atlas_search_dirs() -> Vec<PathBuf> {
    let mut dirs = Vec::new();
    if let Ok(custom) = std::env::var("AERO7_ATLAS_DIR") {
        let p = PathBuf::from(custom.trim());
        if p.is_dir() {
            dirs.push(p);
        }
    }
    let home = user_home_dir();
    for rel in [
        ".local/share/aero7-glass/atlas",
        ".local/share/aero7-glass/msstyles/shell",
        ".local/share/aero7-glass/msstyles/dwm",
        ".local/share/aero7-glass/byoa-dwm",
        ".local/share/gnome-shell/extensions/aero7-glass@aero7-theme/assets",
    ] {
        let p = home.join(rel);
        if p.is_dir() && !dirs.contains(&p) {
            dirs.push(p);
        }
    }
    for sys in [
        "/usr/share/aero7-glass/atlas",
        "/usr/local/share/aero7-glass/atlas",
        "/usr/share/aero7-glass/msstyles/shell",
        "/usr/share/aero7-glass/msstyles/dwm",
        "/usr/share/aero7-glass/byoa-dwm",
    ] {
        let p = PathBuf::from(sys);
        if p.is_dir() && !dirs.contains(&p) {
            dirs.push(p);
        }
    }
    dirs
}

/// Map logical sprite keys to candidate filenames (covering both `atlas/` and legacy extension names).
pub fn sprite_filename_candidates(key: &str) -> Vec<String> {
    match key {
        "tray_action_center" => vec![
            "tray_action_center.png".into(),
            "tray-action-center@2x.png".into(),
            "tray-action-center.png".into(),
        ],
        "tray_network_wired" => vec![
            "tray_network_wired.png".into(),
            "tray-network@2x.png".into(),
            "tray-network.png".into(),
        ],
        "tray_network_wifi" => vec![
            "tray_network_wifi.png".into(),
            "tray-network@2x.png".into(),
        ],
        "tray_volume_high" => vec![
            "tray_volume_high.png".into(),
            "tray-volume@2x.png".into(),
            "tray-volume.png".into(),
        ],
        "tray_volume_muted" => vec!["tray_volume_muted.png".into()],
        "tray_battery" => vec!["tray_battery.png".into()],
        "tray_chevron" => vec!["tray_chevron.png".into(), "tray-chevron-normal.png".into()],
        "tray-chevron-normal" => vec!["tray-chevron-normal.png".into(), "tray_chevron.png".into()],
        "tray-chevron-hover" => vec!["tray-chevron-hover.png".into(), "tray_chevron.png".into()],
        "tray-chevron-pressed" => vec!["tray-chevron-pressed.png".into(), "tray_chevron.png".into()],
        "start-avatar-frame" => vec![
            "start-avatar-frame.png".into(),
            "user_avatar_frame.png".into(),
            "user-avatar-frame.png".into(),
        ],
        "user_avatar_frame" => vec![
            "start-avatar-frame.png".into(),
            "user_avatar_frame.png".into(),
            "user-avatar-frame.png".into(),
        ],
        "taskbar_tile_strip" => vec!["taskbar_tile_strip.png".into(), "task-tile-strip.png".into()],
        "show-desktop-normal" => vec!["show-desktop-normal.png".into()],
        "show-desktop-hover" => vec!["show-desktop-hover.png".into()],
        "show-desktop-pressed" => vec!["show-desktop-pressed.png".into()],
        "start-power-main-normal" => vec!["start-power-main-normal.png".into()],
        "start-power-main-hover" => vec!["start-power-main-hover.png".into()],
        "start-power-main-pressed" => vec!["start-power-main-pressed.png".into()],
        "start-power-arrow-normal" => vec!["start-power-arrow-normal.png".into()],
        "start-power-arrow-hover" => vec!["start-power-arrow-hover.png".into()],
        "start-power-arrow-pressed" => vec!["start-power-arrow-pressed.png".into()],
        "peek-bg" => vec!["peek-bg.png".into()],
        "peek-card-hover" => vec!["peek-card-hover.png".into()],
        "peek-close-normal" => vec!["peek-close-normal.png".into()],
        "peek-close-hover" => vec!["peek-close-hover.png".into()],
        "peek-close-pressed" => vec!["peek-close-pressed.png".into()],
        "alttab-focus" => vec!["alttab-focus.png".into()],
        "alttab-hover" => vec!["alttab-hover.png".into()],
        "shortcut_arrow" => vec!["shortcut_arrow.png".into()],
        "clock_dial" => vec!["clock_dial.png".into()],
        other => vec![format!("{other}.png")],
    }
}

impl AtlasCache {
    fn new() -> Self {
        Self {
            search_dirs: discover_atlas_search_dirs(),
            sprites: HashMap::new(),
        }
    }

    fn load_sprite(&mut self, key: &str, target_w: i32, target_h: i32) -> Option<AtlasSprite> {
        let tw = target_w.clamp(8, 256);
        let th = target_h.clamp(8, 256);
        let cache_key = (key.to_string(), tw, th);
        if let Some(cached) = self.sprites.get(&cache_key) {
            return cached.clone();
        }

        let mut loaded: Option<AtlasSprite> = None;
        let fnames = sprite_filename_candidates(key);
        'outer: for dir in &self.search_dirs {
            for fname in &fnames {
                let cand = dir.join(fname);
                if cand.is_file() {
                    if let Some((w, h, argb)) = load_scaled_argb32_aspect(&cand, tw, th, true) {
                        loaded = Some(AtlasSprite { w, h, argb });
                        break 'outer;
                    }
                }
            }
        }
        self.sprites.insert(cache_key, loaded.clone());
        loaded
    }

    fn load_sprite_native(&mut self, key: &str) -> Option<AtlasSprite> {
        let cache_key = (key.to_string(), 0, 0);
        if let Some(cached) = self.sprites.get(&cache_key) {
            return cached.clone();
        }
        let mut loaded: Option<AtlasSprite> = None;
        let fnames = sprite_filename_candidates(key);
        'outer: for dir in &self.search_dirs {
            for fname in &fnames {
                let cand = dir.join(fname);
                if cand.is_file() {
                    if let Some((w, h, argb)) = load_argb32_native(&cand) {
                        loaded = Some(AtlasSprite { w, h, argb });
                        break 'outer;
                    }
                }
            }
        }
        self.sprites.insert(cache_key, loaded.clone());
        loaded
    }
}

/// Load (and cache) an `AeroThemeAtlas` sprite scaled to `(target_w, target_h)` in Cairo ARGB32.
pub fn load_atlas_sprite(key: &str, target_w: i32, target_h: i32) -> Option<AtlasSprite> {
    let lock = GLOBAL_ATLAS.get_or_init(|| Mutex::new(AtlasCache::new()));
    let mut guard = lock.lock().ok()?;
    guard.load_sprite(key, target_w, target_h)
}

/// Load (and cache) an `AeroThemeAtlas` sprite at its native texel resolution (for exact 9-slice & strips).
pub fn load_atlas_sprite_native(key: &str) -> Option<AtlasSprite> {
    let lock = GLOBAL_ATLAS.get_or_init(|| Mutex::new(AtlasCache::new()));
    let mut guard = lock.lock().ok()?;
    guard.load_sprite_native(key)
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn test_sprite_filename_candidates_cover_atlas_and_extension_aliases() {
        let vol = sprite_filename_candidates("tray_volume_high");
        assert_eq!(vol[0], "tray_volume_high.png");
        assert!(vol.iter().any(|s| s == "tray-volume@2x.png"));
        let av = sprite_filename_candidates("user_avatar_frame");
        assert!(av.iter().any(|s| s == "user-avatar-frame.png"));
    }
}
