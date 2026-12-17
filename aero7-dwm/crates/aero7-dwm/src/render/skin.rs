//! Clean-Room Runtime Glass Skin & Optional Local BYOA Texture Loader (`AeroSkinCache`).
//!
//! Keeps the open-source repository 100% clean-room (zero Microsoft assets in Git) while allowing
//! `aero7-dwm` to render authentic screen-space 60-degree (`\`) glass reflections and 3-state
//! Win7 Start Orbs on the GPU:
//!   - **Optional Runtime Local BYOA** (probed automatically on startup from user-local directories):
//!     - `reflection.png` (Win7 glass reflection texture)
//!     - `start-orb-normal.png`, `start-orb-hover.png`, `start-orb-active.png`
//!   - **100% Clean-Room Procedural Fallbacks** (synthesized in pure Rust when no BYOA files exist):
//!     - Smooth organic multi-shaft 60° top-left-to-bottom-right (`\`) glass reflection map (`512x512`)
//!     - High-detail glossy 3-state Aero7 crystal Start Orb (`96x96`, normal / hover / active)

use std::{
    ffi::{CString, c_char, c_int, c_uchar, c_void},
    path::{Path, PathBuf},
    sync::OnceLock,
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
    utils::{Buffer, Size},
};
use tracing::info;

use crate::shell::settings::user_home_dir;

struct SkinPixbufFns {
    new_from_file: unsafe extern "C" fn(*const c_char, *mut *mut c_void) -> *mut c_void,
    get_width: unsafe extern "C" fn(*const c_void) -> c_int,
    get_height: unsafe extern "C" fn(*const c_void) -> c_int,
    get_rowstride: unsafe extern "C" fn(*const c_void) -> c_int,
    get_n_channels: unsafe extern "C" fn(*const c_void) -> c_int,
    get_pixels: unsafe extern "C" fn(*const c_void) -> *const c_uchar,
    object_unref: unsafe extern "C" fn(*mut c_void),
}

unsafe impl Send for SkinPixbufFns {}
unsafe impl Sync for SkinPixbufFns {}

static SKIN_PIXBUF_FNS: OnceLock<Option<SkinPixbufFns>> = OnceLock::new();

fn skin_pixbuf_fns() -> Option<&'static SkinPixbufFns> {
    SKIN_PIXBUF_FNS
        .get_or_init(|| unsafe {
            let pb = Library::new("libgdk_pixbuf-2.0.so.0").ok()?;
            let gobj = Library::new("libgobject-2.0.so.0").ok()?;
            let fns = SkinPixbufFns {
                new_from_file: *pb.get(b"gdk_pixbuf_new_from_file\0").ok()?,
                get_width: *pb.get(b"gdk_pixbuf_get_width\0").ok()?,
                get_height: *pb.get(b"gdk_pixbuf_get_height\0").ok()?,
                get_rowstride: *pb.get(b"gdk_pixbuf_get_rowstride\0").ok()?,
                get_n_channels: *pb.get(b"gdk_pixbuf_get_n_channels\0").ok()?,
                get_pixels: *pb.get(b"gdk_pixbuf_get_pixels\0").ok()?,
                object_unref: *gobj.get(b"g_object_unref\0").ok()?,
            };
            std::mem::forget(pb);
            std::mem::forget(gobj);
            Some(fns)
        })
        .as_ref()
}

/// Decode a PNG image to premultiplied ABGR8888 (R, G, B, A byte order in memory for Fourcc::Abgr8888).
fn decode_png_premul_abgr(path: &Path) -> Option<(i32, i32, Vec<u8>)> {
    let f = skin_pixbuf_fns()?;
    let c_path = CString::new(path.to_string_lossy().as_bytes()).ok()?;
    unsafe {
        let mut err: *mut c_void = std::ptr::null_mut();
        let pb = (f.new_from_file)(c_path.as_ptr(), &mut err);
        if pb.is_null() {
            return None;
        }
        let w = (f.get_width)(pb);
        let h = (f.get_height)(pb);
        let stride = (f.get_rowstride)(pb) as usize;
        let n_ch = (f.get_n_channels)(pb) as usize;
        let ptr = (f.get_pixels)(pb);
        if w <= 0 || h <= 0 || ptr.is_null() || n_ch < 3 {
            (f.object_unref)(pb);
            return None;
        }
        let wu = w as usize;
        let hu = h as usize;
        let mut out = vec![0u8; wu * hu * 4];
        for y in 0..hu {
            let src = std::slice::from_raw_parts(ptr.add(y * stride), wu * n_ch);
            let dst = &mut out[y * wu * 4..(y + 1) * wu * 4];
            for x in 0..wu {
                let sp = x * n_ch;
                let dp = x * 4;
                let r = src[sp] as u32;
                let g = src[sp + 1] as u32;
                let b = src[sp + 2] as u32;
                let a = if n_ch >= 4 { src[sp + 3] as u32 } else { 255 };
                // Premultiply RGB by alpha for GLES TextureRenderElement blending
                dst[dp] = ((r * a + 127) / 255) as u8;
                dst[dp + 1] = ((g * a + 127) / 255) as u8;
                dst[dp + 2] = ((b * a + 127) / 255) as u8;
                dst[dp + 3] = a as u8;
            }
        }
        (f.object_unref)(pb);
        Some((w, h, out))
    }
}

/// Decode a PNG image to STRAIGHT (un-premultiplied) RGBA8 for custom texture shaders that apply their own alpha.
fn decode_png_straight_rgba(path: &Path) -> Option<(i32, i32, Vec<u8>)> {
    let f = skin_pixbuf_fns()?;
    let c_path = CString::new(path.to_string_lossy().as_bytes()).ok()?;
    unsafe {
        let mut err: *mut c_void = std::ptr::null_mut();
        let pb = (f.new_from_file)(c_path.as_ptr(), &mut err);
        if pb.is_null() {
            return None;
        }
        let w = (f.get_width)(pb);
        let h = (f.get_height)(pb);
        let stride = (f.get_rowstride)(pb) as usize;
        let n_ch = (f.get_n_channels)(pb) as usize;
        let ptr = (f.get_pixels)(pb);
        if w <= 0 || h <= 0 || ptr.is_null() || n_ch < 3 {
            (f.object_unref)(pb);
            return None;
        }
        let wu = w as usize;
        let hu = h as usize;
        let mut out = vec![0u8; wu * hu * 4];
        for y in 0..hu {
            let src = std::slice::from_raw_parts(ptr.add(y * stride), wu * n_ch);
            let dst = &mut out[y * wu * 4..(y + 1) * wu * 4];
            for x in 0..wu {
                let sp = x * n_ch;
                let dp = x * 4;
                dst[dp] = src[sp];
                dst[dp + 1] = src[sp + 1];
                dst[dp + 2] = src[sp + 2];
                dst[dp + 3] = if n_ch >= 4 { src[sp + 3] } else { 255 };
            }
        }
        (f.object_unref)(pb);
        Some((w, h, out))
    }
}

fn smoothstep(e0: f32, e1: f32, x: f32) -> f32 {
    let t = ((x - e0) / (e1 - e0)).clamp(0.0, 1.0);
    t * t * (3.0 - 2.0 * t)
}

/// Synthesize a 100% clean-room 60-degree top-left-to-bottom-right (`\`) multi-shaft glass reflection map.
///
/// Straight RGBA8 (`RGB = crisp luminous white-ice, A = organic light-shaft opacity`) so it matches
/// the exact contract of `AERO_REFLECTION_OVERLAY_SHADER` and local BYOA `reflection.png`.
pub fn generate_cleanroom_reflection_rgba(w: i32, h: i32) -> Vec<u8> {
    let wu = w.max(1) as usize;
    let hu = h.max(1) as usize;
    let mut out = vec![0u8; wu * hu * 4];

    for y in 0..hu {
        let ny = y as f32 / hu as f32;
        // Gentle top-to-bottom optical taper (brightest in upper glass / titlebar region)
        let v_fade = 1.0 - smoothstep(0.55, 1.0, ny) * 0.35;
        for x in 0..wu {
            let nx = x as f32 / wu as f32;
            // 60-degree top-left-to-bottom-right (`\`) coordinate wrapping cleanly along X!
            // Constant `u` satisfies `dx > 0, dy > 0` (`nx - 0.577 * ny = const`).
            let u = (nx - ny * 0.577).rem_euclid(1.0);

            // Organic asymmetric Win7-style dual-polarity glass reflection:
            //   - Luminous white shafts: broad primary [0.04..0.30], crisp ribbon [0.33..0.38], secondary [0.54..0.72]
            //   - Subtle dark crystal valleys: [0.39..0.48], [0.76..0.88] (gives real 3D glass depth over bright windows!)
            let s1 = smoothstep(0.04, 0.13, u) * (1.0 - smoothstep(0.21, 0.31, u)) * 0.92;
            let s2 = smoothstep(0.32, 0.345, u) * (1.0 - smoothstep(0.355, 0.385, u)) * 0.72;
            let s3 = smoothstep(0.52, 0.60, u) * (1.0 - smoothstep(0.66, 0.75, u)) * 0.62;
            let light_a = (s1 + s2 + s3).clamp(0.0, 1.0);

            let v1 = smoothstep(0.39, 0.43, u) * (1.0 - smoothstep(0.45, 0.50, u)) * 0.46;
            let v2 = smoothstep(0.76, 0.81, u) * (1.0 - smoothstep(0.84, 0.91, u)) * 0.38;
            let dark_a = (v1 + v2).clamp(0.0, 1.0);

            let dp = (y * wu + x) * 4;
            if light_a >= dark_a {
                let a = (light_a * v_fade).clamp(0.0, 1.0);
                out[dp] = 248;
                out[dp + 1] = 252;
                out[dp + 2] = 255;
                out[dp + 3] = (a * 255.0).round() as u8;
            } else {
                let a = (dark_a * v_fade).clamp(0.0, 1.0);
                out[dp] = 8;
                out[dp + 1] = 12;
                out[dp + 2] = 18;
                out[dp + 3] = (a * 255.0).round() as u8;
            }
        }
    }
    out
}

/// Synthesize a 100% clean-room glossy Aero7 crystal Start Orb (`state`: 0=normal, 1=hover, 2=active).
pub fn generate_cleanroom_start_orb_rgba(size: i32, orb_state: u8) -> Vec<u8> {
    let su = size.max(16) as usize;
    let mut out = vec![0u8; su * su * 4];
    let half = su as f32 * 0.5;
    let radius = half * 0.88;

    let glow_boost = match orb_state {
        1 => 0.32f32,
        2 => 0.48f32,
        _ => 0.0f32,
    };

    for y in 0..su {
        for x in 0..su {
            let dx = (x as f32 + 0.5 - half) / radius;
            let dy = (y as f32 + 0.5 - half) / radius;
            let r = (dx * dx + dy * dy).sqrt();
            let dp = (y * su + x) * 4;

            if r > 1.12 {
                continue;
            }

            // Outer soft hover/active turquoise halo ring
            if r > 1.0 {
                let halo_a = (1.0 - smoothstep(1.0, 1.12, r)) * (0.28 + glow_boost * 1.1);
                let a = halo_a.clamp(0.0, 0.9);
                out[dp] = (0.35 * a * 255.0) as u8;
                out[dp + 1] = (0.86 * a * 255.0) as u8;
                out[dp + 2] = (1.0 * a * 255.0) as u8;
                out[dp + 3] = (a * 255.0) as u8;
                continue;
            }

            let mask = 1.0 - smoothstep(0.95, 1.0, r);
            // Deep midnight-sapphire to glowing lower aqua-teal sphere
            let bot_glow = smoothstep(0.05, 0.92, dy) * (1.0 - smoothstep(0.25, 0.98, r));
            let mut cr = 0.03 + bot_glow * (0.14 + glow_boost * 0.40);
            let mut cg = 0.16 + bot_glow * (0.58 + glow_boost * 0.35);
            let mut cb = 0.34 + bot_glow * (0.64 + glow_boost * 0.20);

            // Upper glass dome specular arc
            let dome_d = ((dx * 0.88).powi(2) + ((dy + 0.48) * 1.35).powi(2)).sqrt();
            let dome = (1.0 - smoothstep(0.15, 0.78, dome_d)) * smoothstep(0.12, -0.30, dy);
            cr += dome * (0.62 + glow_boost * 0.25);
            cg += dome * (0.76 + glow_boost * 0.20);
            cb += dome * (0.84 + glow_boost * 0.14);

            // Stylized 4-pane luminous waving emblem
            let wave = (dx * 3.1).sin() * 0.055;
            let wy = dy - wave;
            if dx.abs() < 0.44 && wy.abs() < 0.42 && dx.abs() > 0.045 && wy.abs() > 0.045 {
                let (pr, pg, pb) = if dx < 0.0 && wy < 0.0 {
                    (0.96, 0.33, 0.14)
                } else if dx > 0.0 && wy < 0.0 {
                    (0.50, 0.81, 0.14)
                } else if dx < 0.0 && wy > 0.0 {
                    (0.13, 0.64, 0.98)
                } else {
                    (1.00, 0.80, 0.12)
                };
                let shade = 0.88 + dome * 0.22 + glow_boost * 0.18;
                cr = cr * 0.12 + pr * 0.88 * shade;
                cg = cg * 0.12 + pg * 0.88 * shade;
                cb = cb * 0.12 + pb * 0.88 * shade;
            }

            // Crisp metallic-crystal inner rim + dark outer bevel
            let inner_rim = smoothstep(0.84, 0.91, r) * (1.0 - smoothstep(0.92, 0.97, r));
            let outer_rim = smoothstep(0.93, 0.98, r);
            cr = cr * (1.0 - inner_rim * 0.68) + 0.92 * inner_rim * 0.68;
            cg = cg * (1.0 - inner_rim * 0.68) + 0.97 * inner_rim * 0.68;
            cb = cb * (1.0 - inner_rim * 0.68) + 1.00 * inner_rim * 0.68;
            cr *= 1.0 - outer_rim * 0.65;
            cg *= 1.0 - outer_rim * 0.65;
            cb *= 1.0 - outer_rim * 0.65;

            let a = mask.clamp(0.0, 1.0);
            out[dp] = (cr.clamp(0.0, 1.0) * a * 255.0).round() as u8;
            out[dp + 1] = (cg.clamp(0.0, 1.0) * a * 255.0).round() as u8;
            out[dp + 2] = (cb.clamp(0.0, 1.0) * a * 255.0).round() as u8;
            out[dp + 3] = (a * 255.0).round() as u8;
        }
    }
    out
}

/// Candidate directories for optional user-local BYOA DWM skin textures (never tracked in Git).
pub fn discover_skin_search_dirs() -> Vec<PathBuf> {
    let mut dirs = Vec::new();
    if let Ok(custom) = std::env::var("AERO7_DWM_SKIN_DIR") {
        let p = PathBuf::from(custom.trim());
        if p.is_dir() {
            dirs.push(p);
        }
    }
    let home = user_home_dir();
    for rel in [
        ".local/share/aero7-glass/atlas",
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
        "/usr/share/aero7-glass/byoa-dwm",
        "/usr/local/share/aero7-glass/byoa-dwm",
    ] {
        let p = PathBuf::from(sys);
        if p.is_dir() && !dirs.contains(&p) {
            dirs.push(p);
        }
    }
    dirs
}

fn find_skin_file(dirs: &[PathBuf], filename: &str) -> Option<PathBuf> {
    for d in dirs {
        let cand = d.join(filename);
        if cand.is_file() {
            return Some(cand);
        }
    }
    None
}

/// Cached GPU textures for screen-space Win7 glass reflections and 3-state Start Orb.
pub struct AeroSkinCache {
    initialized: bool,
    pub reflection_tex: Option<(GlesTexture, Size<i32, Buffer>)>,
    pub reflection_is_byoa: bool,
    pub start_orbs: [Option<(GlesTexture, Size<i32, Buffer>)>; 3],
    pub start_orb_is_byoa: bool,
}

impl AeroSkinCache {
    pub fn new() -> Self {
        Self {
            initialized: false,
            reflection_tex: None,
            reflection_is_byoa: false,
            start_orbs: [None, None, None],
            start_orb_is_byoa: false,
        }
    }

    /// Lazily load optional local BYOA textures (or synthesize clean-room GPU fallbacks) once.
    pub fn ensure_loaded(&mut self, renderer: &mut GlesRenderer) {
        if self.initialized {
            return;
        }
        self.initialized = true;
        let dirs = discover_skin_search_dirs();

        // 1. Screen-space glass reflection texture (local BYOA `reflection.png` or clean-room 512x512 `\`)
        if let Some(path) = find_skin_file(&dirs, "reflection.png") {
            if let Some((w, h, rgba)) = decode_png_straight_rgba(&path) {
                if let Ok(tex) = renderer.import_memory(&rgba, Fourcc::Abgr8888, Size::from((w, h)), false) {
                    info!(path = %path.display(), w, h, "Loaded local BYOA Win7 glass reflection texture");
                    self.reflection_tex = Some((tex, Size::from((w, h))));
                    self.reflection_is_byoa = true;
                }
            }
        }
        if self.reflection_tex.is_none() {
            let rgba = generate_cleanroom_reflection_rgba(512, 512);
            if let Ok(tex) = renderer.import_memory(&rgba, Fourcc::Abgr8888, Size::from((512, 512)), false) {
                info!("Initialized clean-room 512x512 60-degree glass reflection GPU texture");
                self.reflection_tex = Some((tex, Size::from((512, 512))));
            }
        }

        // 2. 3-State Win7 Start Orb (supports both atlas `start_orb_*.png` & legacy `start-orb-*.png`)
        let name_sets: [&[&str]; 3] = [
            &["start_orb_normal.png", "start-orb-normal.png"],
            &["start_orb_hover.png", "start-orb-hover.png"],
            &["start_orb_pressed.png", "start-orb-active.png"],
        ];
        let mut loaded_byoa_orbs = 0usize;
        for (idx, cands) in name_sets.iter().enumerate() {
            if let Some(path) = cands.iter().find_map(|fname| find_skin_file(&dirs, fname)) {
                if let Some((w, h, rgba)) = decode_png_premul_abgr(&path) {
                    if let Ok(tex) = renderer.import_memory(&rgba, Fourcc::Abgr8888, Size::from((w, h)), false) {
                        self.start_orbs[idx] = Some((tex, Size::from((w, h))));
                        loaded_byoa_orbs += 1;
                    }
                }
            }
            if self.start_orbs[idx].is_none() {
                let rgba = generate_cleanroom_start_orb_rgba(96, idx as u8);
                if let Ok(tex) = renderer.import_memory(&rgba, Fourcc::Abgr8888, Size::from((96, 96)), false) {
                    self.start_orbs[idx] = Some((tex, Size::from((96, 96))));
                }
            }
        }
        if loaded_byoa_orbs == 3 {
            self.start_orb_is_byoa = true;
            info!("Loaded all 3 local BYOA Start Orb state textures (normal/hover/active)");
        } else {
            info!(
                byoa_count = loaded_byoa_orbs,
                "Initialized Aero7 3-state Start Orb GPU textures (clean-room fallback ready)"
            );
        }
    }

    pub fn has_start_orb(&self) -> bool {
        self.start_orbs[0].is_some()
    }

    pub fn start_orb_for_state(&self, active: bool, hovered: bool) -> Option<&(GlesTexture, Size<i32, Buffer>)> {
        let idx = if active {
            2
        } else if hovered {
            1
        } else {
            0
        };
        self.start_orbs[idx].as_ref().or_else(|| self.start_orbs[0].as_ref())
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn test_cleanroom_reflection_has_diagonal_top_left_to_bottom_right_shafts() {
        let rgba = generate_cleanroom_reflection_rgba(128, 128);
        assert_eq!(rgba.len(), 128 * 128 * 4);
        let non_zero = rgba.chunks_exact(4).filter(|p| p[3] > 20).count();
        assert!(non_zero > 1000 && non_zero < 128 * 128);
        // Verify constant phase along top-left to bottom-right (`dx=+10, dy=+17` -> `10 - 0.577*17 ≈ 0`)
        let a_p1 = rgba[(20 * 128 + 20) * 4 + 3] as i32;
        let a_p2 = rgba[(37 * 128 + 30) * 4 + 3] as i32;
        assert!((a_p1 - a_p2).abs() < 25, "expected diagonal \\ correlation: {a_p1} vs {a_p2}");
    }

    #[test]
    fn test_cleanroom_start_orb_states_differ_and_stay_bounded() {
        let n = generate_cleanroom_start_orb_rgba(64, 0);
        let h = generate_cleanroom_start_orb_rgba(64, 1);
        let a = generate_cleanroom_start_orb_rgba(64, 2);
        assert_eq!(n.len(), 64 * 64 * 4);
        // Outer corners transparent
        assert_eq!(n[3], 0);
        // Center opaque
        let center = (32 * 64 + 32) * 4;
        assert!(n[center + 3] > 240);
        // Hover & Active glow brighter than Normal
        let sum_luma = |buf: &[u8]| -> u64 {
            buf.chunks_exact(4).map(|p| p[0] as u64 + p[1] as u64 + p[2] as u64).sum()
        };
        assert!(sum_luma(&h) > sum_luma(&n));
        assert!(sum_luma(&a) > sum_luma(&h));
    }
}
