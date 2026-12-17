//! Crisp Win7 SSD window title text renderer with authentic luminous white radial glow halo.
//!
//! Dynamically loads `libcairo.so.2`, `libpango-1.0.so.0`, and `libpangocairo-1.0.so.0` at runtime
//! via `libloading` (zero compile-time `-devel` linker requirement, full UTF-8 Chinese/English support)
//! and caches rasterized `MemoryRenderBuffer`s keyed by `(title, max_w, focused)`.

use std::{
    collections::HashMap,
    ffi::{CString, c_char, c_double, c_int, c_uchar, c_void},
    sync::OnceLock,
};

use libloading::Library;
use smithay::{
    backend::{
        allocator::Fourcc,
        renderer::element::memory::MemoryRenderBuffer,
    },
    utils::{Size, Transform},
};
use tracing::{info, warn};

const CAIRO_FORMAT_ARGB32: c_int = 0;
const PANGO_ELLIPSIZE_END: c_int = 3;
const PANGO_SCALE: c_int = 1024;

type FnCairoImageSurfaceCreate = unsafe extern "C" fn(c_int, c_int, c_int) -> *mut c_void;
type FnCairoSurfaceDestroy = unsafe extern "C" fn(*mut c_void);
type FnCairoSurfaceFlush = unsafe extern "C" fn(*mut c_void);
type FnCairoImageSurfaceGetData = unsafe extern "C" fn(*mut c_void) -> *mut c_uchar;
type FnCairoImageSurfaceGetStride = unsafe extern "C" fn(*mut c_void) -> c_int;
type FnCairoCreate = unsafe extern "C" fn(*mut c_void) -> *mut c_void;
type FnCairoDestroy = unsafe extern "C" fn(*mut c_void);
type FnCairoSetSourceRgba = unsafe extern "C" fn(*mut c_void, c_double, c_double, c_double, c_double);
type FnCairoMoveTo = unsafe extern "C" fn(*mut c_void, c_double, c_double);

type FnPangoCairoCreateLayout = unsafe extern "C" fn(*mut c_void) -> *mut c_void;
type FnPangoCairoShowLayout = unsafe extern "C" fn(*mut c_void, *mut c_void);
type FnPangoLayoutSetText = unsafe extern "C" fn(*mut c_void, *const c_char, c_int);
type FnPangoLayoutSetWidth = unsafe extern "C" fn(*mut c_void, c_int);
type FnPangoLayoutSetEllipsize = unsafe extern "C" fn(*mut c_void, c_int);
type FnPangoLayoutSetSingleParagraphMode = unsafe extern "C" fn(*mut c_void, c_int);
type FnPangoLayoutSetFontDescription = unsafe extern "C" fn(*mut c_void, *const c_void);
type FnPangoFontDescriptionFromString = unsafe extern "C" fn(*const c_char) -> *mut c_void;
type FnPangoFontDescriptionFree = unsafe extern "C" fn(*mut c_void);
type FnGObjectUnref = unsafe extern "C" fn(*mut c_void);
type FnCairoFontOptionsCreate = unsafe extern "C" fn() -> *mut c_void;
type FnCairoFontOptionsDestroy = unsafe extern "C" fn(*mut c_void);
type FnCairoFontOptionsSetInt = unsafe extern "C" fn(*mut c_void, c_int);
type FnCairoSetFontOptions = unsafe extern "C" fn(*mut c_void, *const c_void);
type FnPangoCairoContextSetResolution = unsafe extern "C" fn(*mut c_void, c_double);
type FnPangoCairoContextSetFontOptions = unsafe extern "C" fn(*mut c_void, *const c_void);
type FnPangoLayoutGetContext = unsafe extern "C" fn(*mut c_void) -> *mut c_void;
type FnPangoLayoutContextChanged = unsafe extern "C" fn(*mut c_void);
type FnPangoLayoutGetPixelSize = unsafe extern "C" fn(*mut c_void, *mut c_int, *mut c_int);

struct PangoCairoFfi {
    cairo_image_surface_create: FnCairoImageSurfaceCreate,
    cairo_surface_destroy: FnCairoSurfaceDestroy,
    cairo_surface_flush: FnCairoSurfaceFlush,
    cairo_image_surface_get_data: FnCairoImageSurfaceGetData,
    cairo_image_surface_get_stride: FnCairoImageSurfaceGetStride,
    cairo_create: FnCairoCreate,
    cairo_destroy: FnCairoDestroy,
    cairo_set_source_rgba: FnCairoSetSourceRgba,
    cairo_move_to: FnCairoMoveTo,

    pango_cairo_create_layout: FnPangoCairoCreateLayout,
    pango_cairo_show_layout: FnPangoCairoShowLayout,
    pango_layout_set_text: FnPangoLayoutSetText,
    pango_layout_set_width: FnPangoLayoutSetWidth,
    pango_layout_set_ellipsize: FnPangoLayoutSetEllipsize,
    pango_layout_set_single_paragraph_mode: FnPangoLayoutSetSingleParagraphMode,
    pango_layout_set_font_description: FnPangoLayoutSetFontDescription,
    pango_font_description_from_string: FnPangoFontDescriptionFromString,
    pango_font_description_free: FnPangoFontDescriptionFree,
    g_object_unref: FnGObjectUnref,
    cairo_font_options_create: FnCairoFontOptionsCreate,
    cairo_font_options_destroy: FnCairoFontOptionsDestroy,
    cairo_font_options_set_antialias: FnCairoFontOptionsSetInt,
    cairo_font_options_set_subpixel_order: FnCairoFontOptionsSetInt,
    cairo_font_options_set_hint_style: FnCairoFontOptionsSetInt,
    cairo_font_options_set_hint_metrics: FnCairoFontOptionsSetInt,
    cairo_set_font_options: FnCairoSetFontOptions,
    pango_cairo_context_set_resolution: FnPangoCairoContextSetResolution,
    pango_cairo_context_set_font_options: FnPangoCairoContextSetFontOptions,
    pango_layout_get_context: FnPangoLayoutGetContext,
    pango_layout_context_changed: FnPangoLayoutContextChanged,
    pango_layout_get_pixel_size: FnPangoLayoutGetPixelSize,
}

// SAFETY: Only accessed from the compositor main thread; leaked libraries stay resident for process lifetime
// (GLib/GObject officially prohibits dlclose() because GType registrations live in static memory).
unsafe impl Send for PangoCairoFfi {}
unsafe impl Sync for PangoCairoFfi {}

static PANGO_CAIRO_FFI: OnceLock<Option<PangoCairoFfi>> = OnceLock::new();

impl PangoCairoFfi {
    fn get() -> Option<&'static Self> {
        PANGO_CAIRO_FFI.get_or_init(Self::load).as_ref()
    }

    fn load() -> Option<Self> {
        unsafe {
            let cairo_lib = Library::new("libcairo.so.2").ok()?;
            let pango_lib = Library::new("libpango-1.0.so.0").ok()?;
            let pangocairo_lib = Library::new("libpangocairo-1.0.so.0").ok()?;
            let gobject_lib = Library::new("libgobject-2.0.so.0").ok()?;

            let cairo_image_surface_create = *cairo_lib.get(b"cairo_image_surface_create\0").ok()?;
            let cairo_surface_destroy = *cairo_lib.get(b"cairo_surface_destroy\0").ok()?;
            let cairo_surface_flush = *cairo_lib.get(b"cairo_surface_flush\0").ok()?;
            let cairo_image_surface_get_data = *cairo_lib.get(b"cairo_image_surface_get_data\0").ok()?;
            let cairo_image_surface_get_stride = *cairo_lib.get(b"cairo_image_surface_get_stride\0").ok()?;
            let cairo_create = *cairo_lib.get(b"cairo_create\0").ok()?;
            let cairo_destroy = *cairo_lib.get(b"cairo_destroy\0").ok()?;
            let cairo_set_source_rgba = *cairo_lib.get(b"cairo_set_source_rgba\0").ok()?;
            let cairo_move_to = *cairo_lib.get(b"cairo_move_to\0").ok()?;

            let pango_cairo_create_layout = *pangocairo_lib.get(b"pango_cairo_create_layout\0").ok()?;
            let pango_cairo_show_layout = *pangocairo_lib.get(b"pango_cairo_show_layout\0").ok()?;
            let pango_layout_set_text = *pango_lib.get(b"pango_layout_set_text\0").ok()?;
            let pango_layout_set_width = *pango_lib.get(b"pango_layout_set_width\0").ok()?;
            let pango_layout_set_ellipsize = *pango_lib.get(b"pango_layout_set_ellipsize\0").ok()?;
            let pango_layout_set_single_paragraph_mode =
                *pango_lib.get(b"pango_layout_set_single_paragraph_mode\0").ok()?;
            let pango_layout_set_font_description =
                *pango_lib.get(b"pango_layout_set_font_description\0").ok()?;
            let pango_font_description_from_string =
                *pango_lib.get(b"pango_font_description_from_string\0").ok()?;
            let pango_font_description_free =
                *pango_lib.get(b"pango_font_description_free\0").ok()?;
            let g_object_unref = *gobject_lib.get(b"g_object_unref\0").ok()?;
            let cairo_font_options_create = *cairo_lib.get(b"cairo_font_options_create\0").ok()?;
            let cairo_font_options_destroy = *cairo_lib.get(b"cairo_font_options_destroy\0").ok()?;
            let cairo_font_options_set_antialias = *cairo_lib.get(b"cairo_font_options_set_antialias\0").ok()?;
            let cairo_font_options_set_subpixel_order = *cairo_lib.get(b"cairo_font_options_set_subpixel_order\0").ok()?;
            let cairo_font_options_set_hint_style = *cairo_lib.get(b"cairo_font_options_set_hint_style\0").ok()?;
            let cairo_font_options_set_hint_metrics = *cairo_lib.get(b"cairo_font_options_set_hint_metrics\0").ok()?;
            let cairo_set_font_options = *cairo_lib.get(b"cairo_set_font_options\0").ok()?;
            let pango_cairo_context_set_resolution = *pangocairo_lib.get(b"pango_cairo_context_set_resolution\0").ok()?;
            let pango_cairo_context_set_font_options = *pangocairo_lib.get(b"pango_cairo_context_set_font_options\0").ok()?;
            let pango_layout_get_context = *pango_lib.get(b"pango_layout_get_context\0").ok()?;
            let pango_layout_context_changed = *pango_lib.get(b"pango_layout_context_changed\0").ok()?;
            let pango_layout_get_pixel_size = *pango_lib.get(b"pango_layout_get_pixel_size\0").ok()?;

            // Keep GLib/Pango/Cairo resident for process lifetime (never dlclose GObject!)
            std::mem::forget(cairo_lib);
            std::mem::forget(pango_lib);
            std::mem::forget(pangocairo_lib);
            std::mem::forget(gobject_lib);

            Some(Self {
                cairo_image_surface_create,
                cairo_surface_destroy,
                cairo_surface_flush,
                cairo_image_surface_get_data,
                cairo_image_surface_get_stride,
                cairo_create,
                cairo_destroy,
                cairo_set_source_rgba,
                cairo_move_to,
                pango_cairo_create_layout,
                pango_cairo_show_layout,
                pango_layout_set_text,
                pango_layout_set_width,
                pango_layout_set_ellipsize,
                pango_layout_set_single_paragraph_mode,
                pango_layout_set_font_description,
                pango_font_description_from_string,
                pango_font_description_free,
                g_object_unref,
                cairo_font_options_create,
                cairo_font_options_destroy,
                cairo_font_options_set_antialias,
                cairo_font_options_set_subpixel_order,
                cairo_font_options_set_hint_style,
                cairo_font_options_set_hint_metrics,
                cairo_set_font_options,
                pango_cairo_context_set_resolution,
                pango_cairo_context_set_font_options,
                pango_layout_get_context,
                pango_layout_context_changed,
                pango_layout_get_pixel_size,
            })
        }
    }

    unsafe fn apply_transparent_font_options(&self, cr: *mut c_void, layout: *mut c_void, dpi: u32) {
        let opts = (self.cairo_font_options_create)();
        if !opts.is_null() {
            // CAIRO_ANTIALIAS_GRAY (2): avoids RGB subpixel color fringing on transparent ARGB glass!
            (self.cairo_font_options_set_antialias)(opts, 2);
            (self.cairo_font_options_set_subpixel_order)(opts, 0); // DEFAULT
            (self.cairo_font_options_set_hint_style)(opts, 4); // FULL
            (self.cairo_font_options_set_hint_metrics)(opts, 2); // ON
            (self.cairo_set_font_options)(cr, opts);
            let pctx = (self.pango_layout_get_context)(layout);
            if !pctx.is_null() {
                (self.pango_cairo_context_set_resolution)(pctx, dpi as f64);
                (self.pango_cairo_context_set_font_options)(pctx, opts);
                (self.pango_layout_context_changed)(layout);
            }
            (self.cairo_font_options_destroy)(opts);
        }
    }

    fn rasterize_win7_title(
        &self,
        text: &str,
        app_id: Option<&str>,
        width: i32,
        height: i32,
        focused: bool,
        is_dark_glass: bool,
        dpi: u32,
    ) -> Option<(Vec<u8>, i32)> {
        let has_icon = app_id.map(|s| !s.trim().is_empty()).unwrap_or(false);
        if width < 24 || height <= 8 || (text.is_empty() && !has_icon) {
            return None;
        }
        let w = width as usize;
        let h = height as usize;
        let text_left_pad: i32 = if has_icon { 28 } else { 12 };
        let text_avail = width - text_left_pad - 8;
        let mut out = vec![0u8; w * h * 4];
        let mut measured_text_w: i32 = 0;

        unsafe {
            if !text.is_empty() && text_avail >= 16 {
                if let (Ok(c_text), Ok(c_font)) = (
                    CString::new(text),
                    // ADR-0003 L12 pure 9pt base scaled crisply via ClearType integer DPI (96..144 DPI = 12..18px)
                    CString::new("Segoe UI, Microsoft YaHei, Noto Sans CJK SC, Sans 9"),
                ) {
                    // Pass 1: Render crisp solid text alpha mask onto a scratch surface for true Gaussian glow
                    let mask_surf = (self.cairo_image_surface_create)(CAIRO_FORMAT_ARGB32, width, height);
                    if !mask_surf.is_null() {
                        let mask_cr = (self.cairo_create)(mask_surf);
                        if !mask_cr.is_null() {
                            let layout = (self.pango_cairo_create_layout)(mask_cr);
                            self.apply_transparent_font_options(mask_cr, layout, dpi);
                            let font_desc = (self.pango_font_description_from_string)(c_font.as_ptr());
                            if !font_desc.is_null() {
                                (self.pango_layout_set_font_description)(layout, font_desc);
                            }
                            (self.pango_layout_set_single_paragraph_mode)(layout, 1);
                            (self.pango_layout_set_width)(layout, text_avail * PANGO_SCALE);
                            (self.pango_layout_set_ellipsize)(layout, PANGO_ELLIPSIZE_END);
                            (self.pango_layout_set_text)(layout, c_text.as_ptr(), -1);

                            let mut layout_w: c_int = 0;
                            let mut layout_h: c_int = 0;
                            (self.pango_layout_get_pixel_size)(layout, &mut layout_w, &mut layout_h);
                            measured_text_w = layout_w.clamp(0, text_avail);
                            let measured_h = if layout_h > 4 { layout_h as f64 } else { 19.0 };
                            let base_x = text_left_pad as f64;
                            let base_y = (((height as f64) - measured_h) * 0.5).max(1.0);

                            (self.cairo_set_source_rgba)(mask_cr, 1.0, 1.0, 1.0, 1.0);
                            (self.cairo_move_to)(mask_cr, base_x, base_y);
                            (self.pango_cairo_show_layout)(mask_cr, layout);
                            (self.cairo_surface_flush)(mask_surf);

                            let m_ptr = (self.cairo_image_surface_get_data)(mask_surf);
                            let m_stride = (self.cairo_image_surface_get_stride)(mask_surf) as usize;
                            let mut alpha_mask = vec![0.0f32; w * h];
                            if !m_ptr.is_null() && m_stride >= w * 4 {
                                for y in 0..h {
                                    let row = std::slice::from_raw_parts(m_ptr.add(y * m_stride), w * 4);
                                    for x in 0..w {
                                        alpha_mask[y * w + x] = row[x * 4 + 3] as f32 / 255.0;
                                    }
                                }
                            }

                            // Pass 2: Subtle 3x3 morphological dilation + 2-pass separable Gaussian blur
                            // Reproduces Win7 DrawThemeTextEx(DTT_GLOWSIZE=12) creamy white halo (or dark halo on dark glass)
                            let mut dilated = vec![0.0f32; w * h];
                            for y in 0..h {
                                let y0 = y.saturating_sub(1);
                                let y1 = (y + 1).min(h - 1);
                                for x in 0..w {
                                    let x0 = x.saturating_sub(1);
                                    let x1 = (x + 1).min(w - 1);
                                    let mut m = 0.0f32;
                                    for ny in y0..=y1 {
                                        for nx in x0..=x1 {
                                            m = m.max(alpha_mask[ny * w + nx]);
                                        }
                                    }
                                    dilated[y * w + x] = m;
                                }
                            }
                            let glow_cloud = separable_gaussian_blur_alpha(&dilated, w, h, 4.3, 11);

                            // Pass 3: Render razor-sharp foreground text onto a clean transparent surface
                            let fg_surf = (self.cairo_image_surface_create)(CAIRO_FORMAT_ARGB32, width, height);
                            if !fg_surf.is_null() {
                                let fg_cr = (self.cairo_create)(fg_surf);
                                if !fg_cr.is_null() {
                                    let fg_layout = (self.pango_cairo_create_layout)(fg_cr);
                                    self.apply_transparent_font_options(fg_cr, fg_layout, dpi);
                                    if !font_desc.is_null() {
                                        (self.pango_layout_set_font_description)(fg_layout, font_desc);
                                    }
                                    (self.pango_layout_set_single_paragraph_mode)(fg_layout, 1);
                                    (self.pango_layout_set_width)(fg_layout, text_avail * PANGO_SCALE);
                                    (self.pango_layout_set_ellipsize)(fg_layout, PANGO_ELLIPSIZE_END);
                                    (self.pango_layout_set_text)(fg_layout, c_text.as_ptr(), -1);

                                    if is_dark_glass {
                                        if focused {
                                            (self.cairo_set_source_rgba)(fg_cr, 1.0, 1.0, 1.0, 0.98);
                                        } else {
                                            (self.cairo_set_source_rgba)(fg_cr, 0.88, 0.92, 0.96, 0.90);
                                        }
                                    } else if focused {
                                        (self.cairo_set_source_rgba)(fg_cr, 0.0, 0.0, 0.0, 0.98);
                                    } else {
                                        (self.cairo_set_source_rgba)(fg_cr, 0.12, 0.16, 0.22, 0.90);
                                    }
                                    (self.cairo_move_to)(fg_cr, base_x, base_y);
                                    (self.pango_cairo_show_layout)(fg_cr, fg_layout);
                                    (self.cairo_surface_flush)(fg_surf);

                                    let f_ptr = (self.cairo_image_surface_get_data)(fg_surf);
                                    let f_stride = (self.cairo_image_surface_get_stride)(fg_surf) as usize;
                                    let (glow_gain, glow_cap, halo_rgb) = if is_dark_glass {
                                        (if focused { 3.8f32 } else { 2.6f32 }, if focused { 0.72f32 } else { 0.52f32 }, [0.02f32, 0.05f32, 0.10f32])
                                    } else {
                                        (if focused { 4.6f32 } else { 3.2f32 }, if focused { 0.92f32 } else { 0.76f32 }, [1.0f32, 1.0f32, 1.0f32])
                                    };

                                    if !f_ptr.is_null() && f_stride >= w * 4 {
                                        for y in 0..h {
                                            let fg_row = std::slice::from_raw_parts(f_ptr.add(y * f_stride), w * 4);
                                            let dst_row = &mut out[y * w * 4..(y + 1) * w * 4];
                                            for x in 0..w {
                                                let g = glow_cloud[y * w + x];
                                                let ga = (1.0 - (-g * glow_gain).exp()).min(1.0) * glow_cap;
                                                let fg_b = fg_row[x * 4] as f32 / 255.0;
                                                let fg_g = fg_row[x * 4 + 1] as f32 / 255.0;
                                                let fg_r = fg_row[x * 4 + 2] as f32 / 255.0;
                                                let fg_a = fg_row[x * 4 + 3] as f32 / 255.0;

                                                // Porter-Duff SrcOver: foreground glyphs OVER premultiplied white/dark halo
                                                let inv_fg = 1.0 - fg_a;
                                                let out_a = (fg_a + ga * inv_fg).clamp(0.0, 1.0);
                                                let out_b = (fg_b + halo_rgb[2] * ga * inv_fg).clamp(0.0, out_a);
                                                let out_g = (fg_g + halo_rgb[1] * ga * inv_fg).clamp(0.0, out_a);
                                                let out_r = (fg_r + halo_rgb[0] * ga * inv_fg).clamp(0.0, out_a);

                                                dst_row[x * 4] = (out_b * 255.0).round() as u8;
                                                dst_row[x * 4 + 1] = (out_g * 255.0).round() as u8;
                                                dst_row[x * 4 + 2] = (out_r * 255.0).round() as u8;
                                                dst_row[x * 4 + 3] = (out_a * 255.0).round() as u8;
                                            }
                                        }
                                    }
                                    (self.g_object_unref)(fg_layout);
                                    (self.cairo_destroy)(fg_cr);
                                }
                                (self.cairo_surface_destroy)(fg_surf);
                            }

                            if !font_desc.is_null() {
                                (self.pango_font_description_free)(font_desc);
                            }
                            (self.g_object_unref)(layout);
                            (self.cairo_destroy)(mask_cr);
                        }
                        (self.cairo_surface_destroy)(mask_surf);
                    }
                }
            }

            // Pass 4 (DWM2-12 + Item 5): Always composite crisp 20x20 real app icon independently
            // even when title is empty or narrow (`avail_w < 64`)!
            if let Some(aid) = app_id.filter(|s| !s.trim().is_empty()) {
                if let Some(icon) = crate::shell::icon_theme::load_theme_icon(aid, 20)
                    .or_else(|| crate::shell::icon_theme::load_theme_icon("application-x-executable", 20))
                    .or_else(|| crate::shell::icon_theme::load_theme_icon("system-run", 20))
                {
                    let ix0 = 4usize;
                    let iy0 = ((height - icon.h).max(0) / 2) as usize;
                    let iw = icon.w as usize;
                    let ih = icon.h as usize;
                    for sy in 0..ih {
                        let dy = iy0 + sy;
                        if dy >= h {
                            break;
                        }
                        for sx in 0..iw {
                            let dx = ix0 + sx;
                            if dx >= w {
                                break;
                            }
                            let sp = (sy * iw + sx) * 4;
                            let dp = (dy * w + dx) * 4;
                            let sa = icon.argb[sp + 3] as f32 / 255.0;
                            if sa < 0.01 {
                                continue;
                            }
                            let inv = 1.0 - sa;
                            let db = out[dp] as f32 / 255.0;
                            let dg = out[dp + 1] as f32 / 255.0;
                            let dr = out[dp + 2] as f32 / 255.0;
                            let da = out[dp + 3] as f32 / 255.0;
                            let sb = icon.argb[sp] as f32 / 255.0;
                            let sg = icon.argb[sp + 1] as f32 / 255.0;
                            let sr = icon.argb[sp + 2] as f32 / 255.0;
                            out[dp] = ((sb + db * inv).clamp(0.0, 1.0) * 255.0).round() as u8;
                            out[dp + 1] = ((sg + dg * inv).clamp(0.0, 1.0) * 255.0).round() as u8;
                            out[dp + 2] = ((sr + dr * inv).clamp(0.0, 1.0) * 255.0).round() as u8;
                            out[dp + 3] = ((sa + da * inv).clamp(0.0, 1.0) * 255.0).round() as u8;
                        }
                    }
                }
            }

            Some((out, measured_text_w))
        }
    }
}

/// Pure-Rust 2-pass separable Gaussian blur for silky Win7 `DTT_GLOWSIZE` titlebar white glow halos.
pub fn separable_gaussian_blur_alpha(src: &[f32], w: usize, h: usize, sigma: f32, radius: usize) -> Vec<f32> {
    if w == 0 || h == 0 || src.len() < w * h {
        return vec![0.0; w * h];
    }
    let r = radius.max(1);
    let mut kernel = vec![0.0f32; r * 2 + 1];
    let inv_2s2 = 1.0 / (2.0 * sigma.max(0.5) * sigma.max(0.5));
    let mut sum = 0.0f32;
    for i in 0..kernel.len() {
        let d = i as f32 - r as f32;
        let k = (-d * d * inv_2s2).exp();
        kernel[i] = k;
        sum += k;
    }
    for k in &mut kernel {
        *k /= sum;
    }

    let mut tmp = vec![0.0f32; w * h];
    for y in 0..h {
        let row = &src[y * w..(y + 1) * w];
        let out_row = &mut tmp[y * w..(y + 1) * w];
        for x in 0..w {
            let mut acc = 0.0f32;
            for (ki, &kw) in kernel.iter().enumerate() {
                let sx = (x as isize + ki as isize - r as isize).clamp(0, (w - 1) as isize) as usize;
                acc += row[sx] * kw;
            }
            out_row[x] = acc;
        }
    }

    let mut dst = vec![0.0f32; w * h];
    for y in 0..h {
        for x in 0..w {
            let mut acc = 0.0f32;
            for (ki, &kw) in kernel.iter().enumerate() {
                let sy = (y as isize + ki as isize - r as isize).clamp(0, (h - 1) as isize) as usize;
                acc += tmp[sy * w + x] * kw;
            }
            dst[y * w + x] = acc;
        }
    }
    dst
}

#[derive(Debug, Clone, PartialEq, Eq, Hash)]
pub(crate) struct TitleCacheKey {
    title: String,
    app_id: String,
    width: i32,
    focused: bool,
    is_dark_glass: bool,
    dpi: u32,
}

const TITLE_CACHE_CAPACITY: usize = 64;

/// Zero-per-frame-CPU LRU cache for compositor-rendered Win7 SSD window title textures.
pub struct TitleTextCache {
    ffi: Option<&'static PangoCairoFfi>,
    entries: HashMap<TitleCacheKey, ((MemoryRenderBuffer, i32), u64)>,
    lru_clock: u64,
}

/// Floor-quantize available titlebar width into a 16px cache bucket without EVER rounding up
/// into the Minimize button, supporting full monitor widths (no 960px cap!) and narrow
/// icon-only windows down to 24px.
pub fn quantize_title_width(avail_w: i32, has_icon: bool) -> Option<i32> {
    if avail_w < 24 {
        return None;
    }
    let clamped = avail_w.min(4096);
    if clamped < 32 {
        return if has_icon { Some(clamped) } else { None };
    }
    Some((clamped / 16) * 16)
}

impl TitleTextCache {
    pub fn new() -> Self {
        let ffi = PangoCairoFfi::get();
        if ffi.is_some() {
            info!("Loaded Pango/Cairo dynamically for Win7 SSD titlebar text + adaptive glass glow halo");
        } else {
            warn!("Pango/Cairo shared libraries unavailable; SSD title text disabled");
        }
        Self {
            ffi,
            entries: HashMap::new(),
            lru_clock: 0,
        }
    }

    /// Retrieve or rasterize a cached `MemoryRenderBuffer` for a window's SSD titlebar (text only).
    #[allow(dead_code)]
    pub fn get_or_render(
        &mut self,
        title: &str,
        max_width: i32,
        focused: bool,
    ) -> Option<&MemoryRenderBuffer> {
        self.get_or_render_with_icon_ex(title, None, max_width, focused, false)
    }

    /// Retrieve or rasterize a cached `MemoryRenderBuffer` with left 20x20 app icon + glowing title text.
    #[allow(dead_code)]
    pub fn get_or_render_with_icon(
        &mut self,
        title: &str,
        app_id: Option<&str>,
        max_width: i32,
        focused: bool,
    ) -> Option<&MemoryRenderBuffer> {
        self.get_or_render_with_icon_ex(title, app_id, max_width, focused, false)
    }

    /// Retrieve or rasterize with explicit `is_dark_glass` (`maximized || dark_tint`) contrast switching
    /// and true LRU eviction.
    #[allow(dead_code)]
    pub fn get_or_render_with_icon_ex(
        &mut self,
        title: &str,
        app_id: Option<&str>,
        max_width: i32,
        focused: bool,
        is_dark_glass: bool,
    ) -> Option<&MemoryRenderBuffer> {
        self.get_or_render_with_icon_measured(title, app_id, max_width, focused, is_dark_glass)
            .map(|(buf, _)| buf)
    }

    /// Retrieve or rasterize titlebar icon+text buffer alongside the measured text width in pixels
    /// (for tight `STREAM/971` `p=55` soft white mist compositing behind restored title text).
    pub fn get_or_render_with_icon_measured(
        &mut self,
        title: &str,
        app_id: Option<&str>,
        max_width: i32,
        focused: bool,
        is_dark_glass: bool,
    ) -> Option<(&MemoryRenderBuffer, i32)> {
        let ffi = self.ffi?;
        let trimmed = title.trim();
        let aid_norm = app_id.unwrap_or("").trim().to_string();
        let has_icon = !aid_norm.is_empty();
        if trimmed.is_empty() && !has_icon {
            return None;
        }
        let w = quantize_title_width(max_width, has_icon)?;
        let h = 34;
        let dpi = crate::shell::cairo_util::cleartype_dpi();
        let key = TitleCacheKey {
            title: trimmed.to_string(),
            app_id: aid_norm.clone(),
            width: w,
            focused,
            is_dark_glass,
            dpi,
        };

        self.lru_clock = self.lru_clock.wrapping_add(1);
        let tick = self.lru_clock;

        if let Some((_, last_used)) = self.entries.get_mut(&key) {
            *last_used = tick;
        } else {
            if self.entries.len() >= TITLE_CACHE_CAPACITY {
                evict_lru_entry(&mut self.entries);
            }
            let aid_opt = if has_icon { Some(aid_norm.as_str()) } else { None };
            let (pixels, text_w) =
                ffi.rasterize_win7_title(trimmed, aid_opt, w, h, focused, is_dark_glass, dpi)?;
            let buf = MemoryRenderBuffer::from_slice(
                &pixels,
                Fourcc::Argb8888,
                Size::from((w, h)),
                1,
                Transform::Normal,
                None,
            );
            self.entries.insert(key.clone(), ((buf, text_w), tick));
        }

        self.entries.get(&key).map(|((buf, tw), _)| (buf, *tw))
    }
}

/// Evict the single least-recently-used entry from a tick-stamped map.
pub(crate) fn evict_lru_entry<K: Eq + std::hash::Hash + Clone, V>(map: &mut HashMap<K, (V, u64)>) {
    if let Some(oldest_key) = map
        .iter()
        .min_by_key(|(_, (_, tick))| *tick)
        .map(|(k, _)| k.clone())
    {
        map.remove(&oldest_key);
    }
}

/// Decide whether window glass is dark enough to switch SSD title text to luminous white + dark halo.
pub fn is_dark_title_glass(maximized: bool, chroma_rgb: [f32; 3], color_balance: f32) -> bool {
    if maximized {
        return true;
    }
    let luma = 0.299 * chroma_rgb[0] + 0.587 * chroma_rgb[1] + 0.114 * chroma_rgb[2];
    luma < 0.34 && color_balance >= 0.35
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn test_title_width_quantization_full_width_floor_and_icon_only() {
        // Full 2K/4K widths are never clamped to 960px!
        assert_eq!(quantize_title_width(2390, true), Some(2384));
        assert!(quantize_title_width(2390, true).unwrap() <= 2390);
        // Never rounds UP into Minimize button (159 -> 144, NOT 160!)
        assert_eq!(quantize_title_width(159, true), Some(144));
        assert_eq!(quantize_title_width(160, true), Some(160));
        // Narrow window with app icon (24..31px) still renders 20x20 icon cleanly
        assert_eq!(quantize_title_width(28, true), Some(28));
        assert_eq!(quantize_title_width(28, false), None);
        assert_eq!(quantize_title_width(20, true), None);
        // Upper bound safety clamp
        assert_eq!(quantize_title_width(9000, true), Some(4096));
    }
}
