//! Real PNG/JPG/SVG Desktop Wallpaper Loader & Slideshow Engine (Track A3).
//!
//! Uses `OnceLock`-resident `libgdk_pixbuf-2.0.so.0` (zero extra Cargo deps, never `dlclose`d)
//! to decode native Aero7 / BYOA Win7 Ultimate wallpapers into cached RGBA8888 GPU `GlesTexture`s
//! used BOTH for direct 1:1 desktop rendering AND as the bottom layer of `AeroBlurPipeline::scene_tex`
//! (so Dual-Kawase frosted glass blurs the real Win7 aurora wallpaper behind every window!).
//! Falls back seamlessly to procedural `WALLPAPER_SHADER` if no image file is present.

use std::{
    ffi::{CString, c_char, c_int, c_uchar, c_void},
    path::{Path, PathBuf},
    sync::OnceLock,
    time::{Duration, Instant},
};

use libloading::Library;
use smithay::{
    backend::{
        allocator::Fourcc,
        renderer::{
            ImportMem,
            gles::{GlesRenderer, GlesTexture},
        },
    },
    utils::{Buffer, Logical, Point, Rectangle, Size},
};
use tracing::{info, warn};

use crate::shell::settings::{WallpaperFit, user_home_dir};

struct GdkPixbufFns {
    new_from_file: unsafe extern "C" fn(*const c_char, *mut *mut c_void) -> *mut c_void,
    scale_simple: unsafe extern "C" fn(*const c_void, c_int, c_int, c_int) -> *mut c_void,
    get_width: unsafe extern "C" fn(*const c_void) -> c_int,
    get_height: unsafe extern "C" fn(*const c_void) -> c_int,
    get_rowstride: unsafe extern "C" fn(*const c_void) -> c_int,
    get_n_channels: unsafe extern "C" fn(*const c_void) -> c_int,
    get_pixels: unsafe extern "C" fn(*const c_void) -> *const c_uchar,
    object_unref: unsafe extern "C" fn(*mut c_void),
}

unsafe impl Send for GdkPixbufFns {}
unsafe impl Sync for GdkPixbufFns {}

static GDK_PIXBUF_FNS: OnceLock<Option<GdkPixbufFns>> = OnceLock::new();

fn gdk_pixbuf_fns() -> Option<&'static GdkPixbufFns> {
    GDK_PIXBUF_FNS
        .get_or_init(|| unsafe {
            let pb = Library::new("libgdk_pixbuf-2.0.so.0").ok()?;
            let gobj = Library::new("libgobject-2.0.so.0").ok()?;
            let fns = GdkPixbufFns {
                new_from_file: *pb.get(b"gdk_pixbuf_new_from_file\0").ok()?,
                scale_simple: *pb.get(b"gdk_pixbuf_scale_simple\0").ok()?,
                get_width: *pb.get(b"gdk_pixbuf_get_width\0").ok()?,
                get_height: *pb.get(b"gdk_pixbuf_get_height\0").ok()?,
                get_rowstride: *pb.get(b"gdk_pixbuf_get_rowstride\0").ok()?,
                get_n_channels: *pb.get(b"gdk_pixbuf_get_n_channels\0").ok()?,
                get_pixels: *pb.get(b"gdk_pixbuf_get_pixels\0").ok()?,
                object_unref: *gobj.get(b"g_object_unref\0").ok()?,
            };
            // Never dlclose GObject-based libraries (prevents GType re-registration panics)
            std::mem::forget(pb);
            std::mem::forget(gobj);
            Some(fns)
        })
        .as_ref()
}

/// Compute `(scaled_w, scaled_h, crop_x, crop_y, dst_x, dst_y)` for Win7 wallpaper fit modes.
pub fn compute_wallpaper_fit_geometry(
    src_w: i32,
    src_h: i32,
    out_w: i32,
    out_h: i32,
    fit: WallpaperFit,
) -> (i32, i32, i32, i32, i32, i32) {
    let sw = src_w.max(1) as f64;
    let sh = src_h.max(1) as f64;
    let ow = out_w.max(1) as f64;
    let oh = out_h.max(1) as f64;

    match fit {
        WallpaperFit::Fill => {
            let scale = (ow / sw).max(oh / sh);
            let rw = (sw * scale).round().max(ow) as i32;
            let rh = (sh * scale).round().max(oh) as i32;
            let cx = ((rw - out_w) / 2).max(0);
            let cy = ((rh - out_h) / 2).max(0);
            (rw, rh, cx, cy, 0, 0)
        }
        WallpaperFit::Fit => {
            let scale = (ow / sw).min(oh / sh);
            let rw = (sw * scale).round().clamp(1.0, ow) as i32;
            let rh = (sh * scale).round().clamp(1.0, oh) as i32;
            let dx = ((out_w - rw) / 2).max(0);
            let dy = ((out_h - rh) / 2).max(0);
            (rw, rh, 0, 0, dx, dy)
        }
        WallpaperFit::Stretch => (out_w.max(1), out_h.max(1), 0, 0, 0, 0),
        WallpaperFit::Center => {
            let rw = src_w.max(1);
            let rh = src_h.max(1);
            let cx = ((rw - out_w) / 2).max(0);
            let cy = ((rh - out_h) / 2).max(0);
            let dx = ((out_w - rw) / 2).max(0);
            let dy = ((out_h - rh) / 2).max(0);
            (rw, rh, cx, cy, dx, dy)
        }
        WallpaperFit::Tile => (src_w.max(1), src_h.max(1), 0, 0, 0, 0),
    }
}

/// Discover default Aero7 / BYOA desktop wallpaper and slideshow pool.
pub fn discover_wallpaper_pool(explicit: Option<&Path>) -> Vec<PathBuf> {
    let mut pool: Vec<PathBuf> = Vec::new();
    let mut push_unique = |p: PathBuf| {
        if p.is_file() && !pool.contains(&p) {
            pool.push(p);
        }
    };

    if let Some(p) = explicit {
        push_unique(p.to_path_buf());
    }

    let home = user_home_dir();
    let user_bg_dir = home.join(".local/share/backgrounds/aero7-glass");
    push_unique(user_bg_dir.join("aero7-desktop.png"));
    push_unique(PathBuf::from("/usr/share/backgrounds/aero7-glass/aero7-desktop.png"));

    // Collect additional Win7 Aero theme wallpapers for slideshow / "Next desktop background"
    let themes_dir = user_bg_dir.join("themes");
    if let Ok(entries) = std::fs::read_dir(&themes_dir) {
        let mut subdirs: Vec<PathBuf> = entries.flatten().map(|e| e.path()).collect();
        subdirs.sort();
        for dir in subdirs {
            if let Ok(files) = std::fs::read_dir(&dir) {
                let mut imgs: Vec<PathBuf> = files
                    .flatten()
                    .map(|e| e.path())
                    .filter(|p| {
                        p.extension()
                            .and_then(|e| e.to_str())
                            .map(|ext| matches!(ext.to_ascii_lowercase().as_str(), "png" | "jpg" | "jpeg" | "bmp"))
                            .unwrap_or(false)
                    })
                    .collect();
                imgs.sort();
                for img in imgs {
                    push_unique(img);
                }
            }
        }
    }

    pool
}

/// Decode an image file via `libgdk_pixbuf-2.0.so.0` into an `out_w × out_h` ABGR8888 pixel buffer.
fn decode_wallpaper_rgba(path: &Path, out_w: i32, out_h: i32, fit: WallpaperFit) -> Option<Vec<u8>> {
    let f = gdk_pixbuf_fns()?;
    let c_path = CString::new(path.to_string_lossy().as_bytes()).ok()?;

    unsafe {
        let mut err_ptr: *mut c_void = std::ptr::null_mut();
        let pb = (f.new_from_file)(c_path.as_ptr(), &mut err_ptr);
        if pb.is_null() {
            return None;
        }
        let src_w = (f.get_width)(pb);
        let src_h = (f.get_height)(pb);
        if src_w <= 0 || src_h <= 0 {
            (f.object_unref)(pb);
            return None;
        }

        let (rw, rh, cx, cy, dx, dy) = compute_wallpaper_fit_geometry(src_w, src_h, out_w, out_h, fit);
        // GDK_INTERP_BILINEAR = 2
        let scaled = if rw != src_w || rh != src_h {
            let s = (f.scale_simple)(pb, rw, rh, 2);
            (f.object_unref)(pb);
            if s.is_null() {
                return None;
            }
            s
        } else {
            pb
        };

        let w = (f.get_width)(scaled) as usize;
        let h = (f.get_height)(scaled) as usize;
        let stride = (f.get_rowstride)(scaled) as usize;
        let n_ch = (f.get_n_channels)(scaled) as usize;
        let pixels_ptr = (f.get_pixels)(scaled);
        if pixels_ptr.is_null() || n_ch < 3 {
            (f.object_unref)(scaled);
            return None;
        }

        let ow = out_w.max(1) as usize;
        let oh = out_h.max(1) as usize;
        let mut out = vec![0u8; ow * oh * 4];
        // Deep Win7 midnight-blue backdrop for Fit/Center letterbox edges
        for px in out.chunks_exact_mut(4) {
            px[0] = 10;
            px[1] = 36;
            px[2] = 74;
            px[3] = 255;
        }

        if fit == WallpaperFit::Tile {
            for y in 0..oh {
                let sy = y % h.max(1);
                let src_row = std::slice::from_raw_parts(pixels_ptr.add(sy * stride), w * n_ch);
                let dst_row = &mut out[y * ow * 4..(y + 1) * ow * 4];
                for x in 0..ow {
                    let sx = x % w.max(1);
                    let sp = sx * n_ch;
                    let dp = x * 4;
                    dst_row[dp] = src_row[sp];
                    dst_row[dp + 1] = src_row[sp + 1];
                    dst_row[dp + 2] = src_row[sp + 2];
                    dst_row[dp + 3] = 255;
                }
            }
        } else {
            let copy_w = (w.saturating_sub(cx as usize)).min(ow.saturating_sub(dx as usize));
            let copy_h = (h.saturating_sub(cy as usize)).min(oh.saturating_sub(dy as usize));
            for y in 0..copy_h {
                let sy = y + cy as usize;
                let ty = y + dy as usize;
                let src_row = std::slice::from_raw_parts(pixels_ptr.add(sy * stride), w * n_ch);
                let dst_row = &mut out[ty * ow * 4..(ty + 1) * ow * 4];
                for x in 0..copy_w {
                    let sx = x + cx as usize;
                    let tx = x + dx as usize;
                    let sp = sx * n_ch;
                    let dp = tx * 4;
                    dst_row[dp] = src_row[sp];
                    dst_row[dp + 1] = src_row[sp + 1];
                    dst_row[dp + 2] = src_row[sp + 2];
                    dst_row[dp + 3] = 255;
                }
            }
        }

        (f.object_unref)(scaled);
        Some(out)
    }
}

/// Cached GPU wallpaper texture manager with slideshow cycling.
pub struct WallpaperCache {
    pool: Vec<PathBuf>,
    current_idx: usize,
    loaded_key: Option<(PathBuf, Size<i32, Logical>, WallpaperFit)>,
    texture: Option<GlesTexture>,
    last_advance: Instant,
    last_explicit: Option<PathBuf>,
}

impl WallpaperCache {
    pub fn new() -> Self {
        Self {
            pool: Vec::new(),
            current_idx: 0,
            loaded_key: None,
            texture: None,
            last_advance: Instant::now(),
            last_explicit: None,
        }
    }

    pub fn advance_next(&mut self) -> bool {
        if self.pool.len() <= 1 {
            return false;
        }
        self.current_idx = (self.current_idx + 1) % self.pool.len();
        self.loaded_key = None;
        self.last_advance = Instant::now();
        true
    }

    pub fn tick_slideshow(&mut self, interval_secs: u64) -> bool {
        if interval_secs > 0
            && self.pool.len() > 1
            && self.last_advance.elapsed() >= Duration::from_secs(interval_secs)
        {
            return self.advance_next();
        }
        false
    }

    /// Ensure the GPU wallpaper texture matches `(explicit_path, out_size, fit)`.
    pub fn get_or_load(
        &mut self,
        renderer: &mut GlesRenderer,
        explicit_path: Option<&Path>,
        out_size: Size<i32, Logical>,
        fit: WallpaperFit,
    ) -> Option<&GlesTexture> {
        let explicit_owned = explicit_path.map(Path::to_path_buf);
        if self.pool.is_empty() || self.last_explicit != explicit_owned {
            self.pool = discover_wallpaper_pool(explicit_path);
            self.current_idx = 0;
            self.last_explicit = explicit_owned;
            self.loaded_key = None;
        }

        let target_path = self.pool.get(self.current_idx)?.clone();
        let key = (target_path.clone(), out_size, fit);
        if self.loaded_key.as_ref() == Some(&key) {
            return self.texture.as_ref();
        }

        let rgba = match decode_wallpaper_rgba(&target_path, out_size.w, out_size.h, fit) {
            Some(buf) => buf,
            None => {
                warn!(path = %target_path.display(), "Failed to decode wallpaper; falling back to procedural aurora shader");
                self.loaded_key = Some(key);
                self.texture = None;
                return None;
            }
        };

        let buf_size: Size<i32, Buffer> = Size::from((out_size.w, out_size.h));
        match renderer.import_memory(&rgba, Fourcc::Abgr8888, buf_size, false) {
            Ok(tex) => {
                info!(
                    path = %target_path.display(),
                    w = out_size.w,
                    h = out_size.h,
                    ?fit,
                    pool_len = self.pool.len(),
                    "Loaded real desktop wallpaper GPU texture"
                );
                self.loaded_key = Some(key);
                self.texture = Some(tex);
            }
            Err(err) => {
                warn!(?err, "Failed to upload wallpaper texture to GLES");
                self.loaded_key = Some(key);
                self.texture = None;
            }
        }
        self.texture.as_ref()
    }

    #[allow(dead_code)]
    pub fn source_rect(out_size: Size<i32, Logical>) -> Rectangle<f64, Buffer> {
        Rectangle::new(
            Point::from((0.0, 0.0)),
            Size::from((out_size.w as f64, out_size.h as f64)),
        )
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn test_wallpaper_fit_geometry_fill_and_fit() {
        // 1920x1080 into 2560x1440 (same 16:9 ratio) -> exact 2560x1440 zero crop
        assert_eq!(
            compute_wallpaper_fit_geometry(1920, 1080, 2560, 1440, WallpaperFit::Fill),
            (2560, 1440, 0, 0, 0, 0)
        );
        // 4:3 image (1600x1200) Fill into 2560x1440 -> scales to 2560x1920, crops 240px top/bottom
        assert_eq!(
            compute_wallpaper_fit_geometry(1600, 1200, 2560, 1440, WallpaperFit::Fill),
            (2560, 1920, 0, 240, 0, 0)
        );
        // 4:3 image Fit into 2560x1440 -> scales to 1920x1440, pillarboxed 320px left/right
        assert_eq!(
            compute_wallpaper_fit_geometry(1600, 1200, 2560, 1440, WallpaperFit::Fit),
            (1920, 1440, 0, 0, 320, 0)
        );
        // Stretch always matches output exactly
        assert_eq!(
            compute_wallpaper_fit_geometry(800, 600, 2560, 1440, WallpaperFit::Stretch),
            (2560, 1440, 0, 0, 0, 0)
        );
    }

    #[test]
    fn test_wallpaper_center_and_tile_geometry() {
        // Center smaller image -> positive dst offset, zero crop
        assert_eq!(
            compute_wallpaper_fit_geometry(1000, 600, 2560, 1440, WallpaperFit::Center),
            (1000, 600, 0, 0, 780, 420)
        );
        // Center larger image -> positive crop, zero dst offset
        assert_eq!(
            compute_wallpaper_fit_geometry(3000, 2000, 2560, 1440, WallpaperFit::Center),
            (3000, 2000, 220, 280, 0, 0)
        );
        // Tile keeps native image size
        assert_eq!(
            compute_wallpaper_fit_geometry(256, 256, 2560, 1440, WallpaperFit::Tile),
            (256, 256, 0, 0, 0, 0)
        );
    }

    #[test]
    fn test_wallpaper_cache_slideshow_empty_pool_safe() {
        let mut wc = WallpaperCache::new();
        assert!(!wc.advance_next());
        assert!(!wc.tick_slideshow(1));
    }
}
