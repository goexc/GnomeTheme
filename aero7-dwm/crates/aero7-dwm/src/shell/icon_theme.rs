//! FreeDesktop + Aero7-Glass / BYOA Multi-Size Icon Theme Loader & Dominant-Color Sampler.
//!
//! Resolves crisp multi-size PNGs (`16..64px` Fixed, `256px` Scalable) and SVG fallbacks across
//! `~/.local/share/icons/Aero7-Glass`, `/usr/share/icons/Aero7-Glass`, `hicolor`, `Adwaita`, and
//! `/usr/share/pixmaps` via `OnceLock` `libgdk_pixbuf-2.0.so.0` (zero compile-time `-devel` deps).
//!
//! Maintains a bounded 256-entry global LRU cache so Superbar, Start Menu, Desktop Icons, and
//! SSD titlebars render authentic Win7/BYOA icons at 0 steady-state disk I/O.

use std::{
    collections::HashMap,
    fs,
    path::{Path, PathBuf},
    sync::{Mutex, OnceLock},
};

use crate::shell::{
    cairo_util::load_scaled_argb32_aspect,
    settings::user_home_dir,
};

const MAX_ICON_CACHE_ENTRIES: usize = 256;

const ICON_CATEGORIES: &[&str] = &[
    "apps",
    "places",
    "devices",
    "mimetypes",
    "status",
    "actions",
    "categories",
    "emblems",
];

#[derive(Debug, Clone)]
pub struct CachedIcon {
    pub w: i32,
    pub h: i32,
    pub argb: Vec<u8>,
    pub dominant_rgb: (f64, f64, f64),
}

struct IconThemeCache {
    theme_roots: Vec<PathBuf>,
    desktop_icon_map: HashMap<String, String>,
    entries: HashMap<(String, i32), Option<CachedIcon>>,
    lru_order: Vec<(String, i32)>,
}

static GLOBAL_ICON_CACHE: OnceLock<Mutex<IconThemeCache>> = OnceLock::new();

impl IconThemeCache {
    fn new() -> Self {
        let mut theme_roots = Vec::new();
        let home = user_home_dir();
        for cand in [
            home.join(".local/share/icons/Aero7-Glass"),
            PathBuf::from("/usr/share/icons/Aero7-Glass"),
            PathBuf::from("/usr/local/share/icons/Aero7-Glass"),
            home.join(".local/share/icons/hicolor"),
            PathBuf::from("/usr/share/icons/hicolor"),
            PathBuf::from("/usr/share/icons/Adwaita"),
            PathBuf::from("/usr/share/icons/gnome"),
        ] {
            if cand.is_dir() && !theme_roots.contains(&cand) {
                theme_roots.push(cand);
            }
        }
        let desktop_icon_map = scan_desktop_icon_names();
        Self {
            theme_roots,
            desktop_icon_map,
            entries: HashMap::new(),
            lru_order: Vec::new(),
        }
    }

    fn get_or_load(&mut self, query: &str, target_px: i32) -> Option<CachedIcon> {
        let norm = query.trim();
        if norm.is_empty() {
            return None;
        }
        let sz = target_px.clamp(16, 128);
        let key = (norm.to_string(), sz);
        if let Some(cached) = self.entries.get(&key) {
            return cached.clone();
        }

        let candidates = expand_icon_candidates(norm, &self.desktop_icon_map);
        let mut loaded: Option<CachedIcon> = None;
        for cand in &candidates {
            if let Some(path) = resolve_icon_file(cand, sz, &self.theme_roots) {
                if let Some((w, h, argb)) = load_scaled_argb32_aspect(&path, sz, sz, true) {
                    let dominant_rgb = extract_dominant_rgb(&argb);
                    loaded = Some(CachedIcon {
                        w,
                        h,
                        argb,
                        dominant_rgb,
                    });
                    break;
                }
            }
        }

        if self.entries.len() >= MAX_ICON_CACHE_ENTRIES {
            let evict_count = MAX_ICON_CACHE_ENTRIES / 4;
            for old_key in self.lru_order.drain(..evict_count.min(self.lru_order.len())) {
                self.entries.remove(&old_key);
            }
        }
        self.lru_order.push(key.clone());
        self.entries.insert(key, loaded.clone());
        loaded
    }
}

/// Public lookup entry point: fetch a cached ARGB32 icon (and dominant RGB) for an icon name or `app_id`.
pub fn load_theme_icon(icon_or_app_id: &str, target_px: i32) -> Option<CachedIcon> {
    let lock = GLOBAL_ICON_CACHE.get_or_init(|| Mutex::new(IconThemeCache::new()));
    let mut guard = lock.lock().ok()?;
    guard.get_or_load(icon_or_app_id, target_px)
}

/// Map an `app_id`, binary name, or generic token to ordered FreeDesktop icon candidates.
pub fn canonical_icon_aliases(query: &str) -> Vec<String> {
    let low = query.trim().to_ascii_lowercase();
    let base = low.trim_end_matches(".desktop");
    let mut out = Vec::new();
    let push_uniq = |vec: &mut Vec<String>, s: &str| {
        if !s.is_empty() && !vec.iter().any(|x| x == s) {
            vec.push(s.to_string());
        }
    };

    // Exact native Aero7 Suite & common AlmaLinux/GNOME/Win7 desktop apps
    let mapped: &[&str] = if base.contains("explorer") || base == "nautilus" || base == "org.gnome.nautilus" {
        &["system-file-manager", "folder", "aero7-explorer"]
    } else if base.contains("control-panel") || base.contains("controlpanel") || base.contains("settings") {
        &["preferences-system", "aero7-control-panel", "preferences-desktop"]
    } else if base.contains("taskmgr") || base.contains("system-monitor") {
        &["utilities-system-monitor", "aero7-taskmgr", "system-run"]
    } else if base.contains("notepad") || base.contains("text-editor") {
        &["accessories-text-editor", "aero7-notepad", "text-x-generic"]
    } else if base.contains("calc") {
        &["accessories-calculator", "aero7-calc"]
    } else if base.contains("photoviewer") || base.contains("eog") || base.contains("loupe") {
        &["image-x-generic", "aero7-photoviewer", "multimedia-photo-viewer"]
    } else if base.contains("snipping") || base.contains("screenshot") {
        &["applets-screenshooter", "aero7-snipping", "accessories-screenshot"]
    } else if base.contains("gadgets") {
        &["preferences-desktop-theme", "aero7-gadgets"]
    } else if base.contains("aero7-run") || base == "run" {
        &["system-run", "aero7-run"]
    } else if base.contains("shutdown") {
        &["system-shutdown", "aero7-shutdown"]
    } else if base.contains("aero7-cmd") || base.contains("aero7_cmd") || base.contains("commandprompt") {
        &["utilities-terminal", "aero7-cmd", "terminal"]
    } else if base.contains("ptyxis") || base.contains("terminal") || base.contains("konsole") || base.contains("alacritty") {
        &["utilities-terminal", "org.gnome.Ptyxis", "terminal"]
    } else if base.contains("potplayer") {
        &["org.potplayer.Linux", "potplayer-linux", "multimedia-video-player", "video-x-generic"]
    } else if base.contains("firefox") {
        &["firefox", "web-browser", "internet-web-browser"]
    } else if base.contains("chrome") || base.contains("chromium") {
        &["google-chrome", "chromium", "web-browser"]
    } else if base.contains("code") || base.contains("vscode") {
        &["com.visualstudio.code", "code", "accessories-text-editor"]
    } else if base.contains("aero7-dwm")
        || base.contains("aero7_dwm")
        || base.contains("dwm-demo")
        || base.contains("dwm_demo")
        || base.contains("dwmdemo")
        || base.contains("dwmextendedglass")
        || base.contains("aero7.dwm")
    {
        &["preferences-desktop-theme", "preferences-desktop-wallpaper", "computer"]
    } else if base.contains("glxgears") {
        &["applications-graphics", "applications-games", "computer"]
    } else {
        &[]
    };

    // Prefer exact user-specified icon name first if it is already an icon token
    push_uniq(&mut out, query.trim());
    for m in mapped {
        push_uniq(&mut out, m);
    }
    if base != query.trim() {
        push_uniq(&mut out, base);
    }
    if let Some(tail) = base.rsplit('.').next() {
        push_uniq(&mut out, tail);
    }
    out
}

fn expand_icon_candidates(query: &str, desktop_map: &HashMap<String, String>) -> Vec<String> {
    let mut out = Vec::new();
    let low = query.trim().to_ascii_lowercase();
    let stripped = low.trim_end_matches(".desktop");
    if let Some(icon_from_desktop) = desktop_map.get(stripped) {
        if !icon_from_desktop.is_empty() {
            out.push(icon_from_desktop.clone());
        }
    }
    for cand in canonical_icon_aliases(query) {
        if !out.contains(&cand) {
            out.push(cand);
        }
    }
    out
}

/// Choose preferred FreeDesktop icon size directories ordered closest-and-crispest to `target_px`.
pub fn preferred_size_dirs(target_px: i32) -> &'static [&'static str] {
    if target_px <= 20 {
        &["16x16", "24x24", "32x32", "48x48", "64x64", "256x256", "128x128"]
    } else if target_px <= 28 {
        &["24x24", "32x32", "48x48", "64x64", "256x256", "16x16", "128x128"]
    } else if target_px <= 36 {
        &["32x32", "48x48", "64x64", "256x256", "24x24", "128x128", "16x16"]
    } else if target_px <= 54 {
        &["48x48", "64x64", "256x256", "32x32", "128x128", "24x24", "16x16"]
    } else {
        &["64x64", "256x256", "128x128", "48x48", "32x32", "24x24", "16x16"]
    }
}

fn resolve_icon_file(icon_name: &str, target_px: i32, roots: &[PathBuf]) -> Option<PathBuf> {
    // 1. Direct absolute path (`Icon=/usr/share/.../foo.png`)
    let direct = Path::new(icon_name);
    if direct.is_absolute() && direct.is_file() {
        return Some(direct.to_path_buf());
    }

    let clean = icon_name
        .trim()
        .trim_end_matches(".png")
        .trim_end_matches(".svg");
    if clean.is_empty() {
        return None;
    }

    let size_dirs = preferred_size_dirs(target_px);
    for root in roots {
        // Fixed / rasterized PNG sizes first (matches BYOA native Win7 icons with zero SVG shadowing!)
        for sz_dir in size_dirs {
            let base = root.join(sz_dir);
            if !base.is_dir() {
                continue;
            }
            for cat in ICON_CATEGORIES {
                let png = base.join(cat).join(format!("{clean}.png"));
                if png.is_file() {
                    return Some(png);
                }
            }
        }
        // Scalable SVG fallback next
        let scal = root.join("scalable");
        if scal.is_dir() {
            for cat in ICON_CATEGORIES {
                let svg = scal.join(cat).join(format!("{clean}.svg"));
                if svg.is_file() {
                    return Some(svg);
                }
            }
        }
    }

    // Standard pixmaps fallback
    for ext in ["png", "svg"] {
        let pm = PathBuf::from(format!("/usr/share/pixmaps/{clean}.{ext}"));
        if pm.is_file() {
            return Some(pm);
        }
    }
    None
}

/// Sample the dominant saturated RGB `(0..1)` from a premultiplied Cairo ARGB32 (BGRA LE) icon buffer.
pub fn extract_dominant_rgb(argb: &[u8]) -> (f64, f64, f64) {
    let mut sum_r = 0.0f64;
    let mut sum_g = 0.0f64;
    let mut sum_b = 0.0f64;
    let mut sum_w = 0.0f64;

    for px in argb.chunks_exact(4) {
        let a = px[3] as f64 / 255.0;
        if a < 0.35 {
            continue;
        }
        // Un-premultiply BGRA -> RGB
        let b = (px[0] as f64 / 255.0 / a).clamp(0.0, 1.0);
        let g = (px[1] as f64 / 255.0 / a).clamp(0.0, 1.0);
        let r = (px[2] as f64 / 255.0 / a).clamp(0.0, 1.0);
        let max_c = r.max(g).max(b);
        let min_c = r.min(g).min(b);
        let sat = if max_c > 0.01 { (max_c - min_c) / max_c } else { 0.0 };
        let luma = 0.299 * r + 0.587 * g + 0.114 * b;
        // Favor vibrant mid-luminance pixels (matching Win7 DWM Taskbar Hot-Track colorization)
        let luma_w = if luma > 0.12 && luma < 0.92 { 1.0 } else { 0.25 };
        let weight = a * (0.15 + sat * sat * 3.2) * luma_w;
        sum_r += r * weight;
        sum_g += g * weight;
        sum_b += b * weight;
        sum_w += weight;
    }

    if sum_w > 1e-4 {
        (
            (sum_r / sum_w).clamp(0.08, 0.98),
            (sum_g / sum_w).clamp(0.08, 0.98),
            (sum_b / sum_w).clamp(0.08, 0.98),
        )
    } else {
        (0.24, 0.56, 0.88)
    }
}

/// Infer a FreeDesktop MIME icon name for a regular file on `~/Desktop`.
pub fn mime_icon_for_filename(name: &str) -> &'static str {
    let low = name.to_ascii_lowercase();
    if low.ends_with(".png") || low.ends_with(".jpg") || low.ends_with(".jpeg") || low.ends_with(".gif") || low.ends_with(".webp") || low.ends_with(".bmp") || low.ends_with(".svg") {
        "image-x-generic"
    } else if low.ends_with(".mp4") || low.ends_with(".mkv") || low.ends_with(".avi") || low.ends_with(".mov") || low.ends_with(".webm") {
        "video-x-generic"
    } else if low.ends_with(".mp3") || low.ends_with(".wav") || low.ends_with(".flac") || low.ends_with(".ogg") {
        "audio-x-generic"
    } else if low.ends_with(".zip") || low.ends_with(".tar") || low.ends_with(".gz") || low.ends_with(".xz") || low.ends_with(".7z") || low.ends_with(".rar") {
        "package-x-generic"
    } else if low.ends_with(".pdf") {
        "application-pdf"
    } else if low.ends_with(".sh") || low.ends_with(".py") || low.ends_with(".rs") || low.ends_with(".js") {
        "text-x-script"
    } else {
        "text-x-generic"
    }
}

fn scan_desktop_icon_names() -> HashMap<String, String> {
    let mut map = HashMap::new();
    let dirs = [
        user_home_dir().join(".local/share/applications"),
        PathBuf::from("/usr/local/share/applications"),
        PathBuf::from("/usr/share/applications"),
    ];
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
            let stem = path
                .file_stem()
                .map(|s| s.to_string_lossy().to_ascii_lowercase())
                .unwrap_or_default();
            if stem.is_empty() || map.contains_key(&stem) {
                continue;
            }
            let mut in_main = false;
            let mut icon = String::new();
            let mut startup_wm_class = String::new();
            for raw in text.lines() {
                let line = raw.trim();
                if line.starts_with('[') {
                    in_main = line == "[Desktop Entry]";
                    continue;
                }
                if !in_main {
                    continue;
                }
                if let Some(v) = line.strip_prefix("Icon=") {
                    icon = v.trim().to_string();
                } else if let Some(v) = line.strip_prefix("StartupWMClass=") {
                    startup_wm_class = v.trim().to_ascii_lowercase();
                }
            }
            if !icon.is_empty() {
                map.insert(stem, icon.clone());
                if !startup_wm_class.is_empty() && !map.contains_key(&startup_wm_class) {
                    map.insert(startup_wm_class, icon);
                }
            }
        }
    }
    map
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn test_icon_alias_resolution_for_aero7_apps() {
        let exp = canonical_icon_aliases("org.aero7.Explorer");
        assert!(exp.iter().any(|s| s == "system-file-manager"));
        let tm = canonical_icon_aliases("aero7-taskmgr");
        assert!(tm.iter().any(|s| s == "utilities-system-monitor"));
        let term = canonical_icon_aliases("org.gnome.Ptyxis");
        assert!(term.iter().any(|s| s == "utilities-terminal"));
        let cmd_app = canonical_icon_aliases("org.aero7.CommandPrompt");
        assert!(cmd_app.iter().any(|s| s == "utilities-terminal"));
        let cmd_bin = canonical_icon_aliases("aero7-cmd");
        assert!(cmd_bin.iter().any(|s| s == "utilities-terminal"));
    }

    #[test]
    fn test_dominant_color_extraction_prefers_saturated_pixels() {
        // 4 pixels: 2 grey background + 2 bright orange pixels (BGRA premul)
        let argb = [
            120, 120, 120, 255,
            120, 120, 120, 255,
            20, 130, 240, 255,
            20, 130, 240, 255,
        ];
        let (r, g, b) = extract_dominant_rgb(&argb);
        assert!(r > 0.78 && g > 0.45 && b < 0.25, "got ({r:.2}, {g:.2}, {b:.2})");
    }

    #[test]
    fn test_mime_icon_mapping() {
        assert_eq!(mime_icon_for_filename("photo.PNG"), "image-x-generic");
        assert_eq!(mime_icon_for_filename("archive.tar.gz"), "package-x-generic");
        assert_eq!(mime_icon_for_filename("notes.txt"), "text-x-generic");
        assert_eq!(mime_icon_for_filename("manual.pdf"), "application-pdf");
    }
}
