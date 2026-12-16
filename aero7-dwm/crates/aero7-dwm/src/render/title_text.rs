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
type FnCairoSave = unsafe extern "C" fn(*mut c_void);
type FnCairoRestore = unsafe extern "C" fn(*mut c_void);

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
    cairo_save: FnCairoSave,
    cairo_restore: FnCairoRestore,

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
            let cairo_save = *cairo_lib.get(b"cairo_save\0").ok()?;
            let cairo_restore = *cairo_lib.get(b"cairo_restore\0").ok()?;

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
                cairo_save,
                cairo_restore,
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
            })
        }
    }

    fn rasterize_win7_title(&self, text: &str, width: i32, height: i32, focused: bool) -> Option<Vec<u8>> {
        if width <= 8 || height <= 8 || text.is_empty() {
            return None;
        }
        let c_text = CString::new(text).ok()?;
        let c_font = CString::new("Segoe UI, Noto Sans CJK SC, Sans 10").ok()?;

        unsafe {
            let surf = (self.cairo_image_surface_create)(CAIRO_FORMAT_ARGB32, width, height);
            if surf.is_null() {
                return None;
            }
            let cr = (self.cairo_create)(surf);
            if cr.is_null() {
                (self.cairo_surface_destroy)(surf);
                return None;
            }

            let layout = (self.pango_cairo_create_layout)(cr);
            let font_desc = (self.pango_font_description_from_string)(c_font.as_ptr());
            if !font_desc.is_null() {
                (self.pango_layout_set_font_description)(layout, font_desc);
            }
            (self.pango_layout_set_single_paragraph_mode)(layout, 1);
            (self.pango_layout_set_width)(layout, (width - 12).max(16) * PANGO_SCALE);
            (self.pango_layout_set_ellipsize)(layout, PANGO_ELLIPSIZE_END);
            (self.pango_layout_set_text)(layout, c_text.as_ptr(), -1);

            let base_x = 6.0;
            let base_y = 6.0;

            // 1. Authentic Win7 DWM soft luminous white glow cloud behind title text (`DTT_GLOWSIZE` parity)
            let glow_scale = if focused { 1.0 } else { 0.85 };
            let outer_offsets: &[(f64, f64)] = &[
                (-4.0, 0.0), (4.0, 0.0), (0.0, -3.5), (0.0, 3.5),
                (-3.0, -2.5), (3.0, -2.5), (-3.0, 2.5), (3.0, 2.5),
            ];
            (self.cairo_set_source_rgba)(cr, 1.0, 1.0, 1.0, 0.22 * glow_scale);
            for (dx, dy) in outer_offsets {
                (self.cairo_save)(cr);
                (self.cairo_move_to)(cr, base_x + dx, base_y + dy);
                (self.pango_cairo_show_layout)(cr, layout);
                (self.cairo_restore)(cr);
            }

            let mid_offsets: &[(f64, f64)] = &[
                (-2.2, 0.0), (2.2, 0.0), (0.0, -2.2), (0.0, 2.2),
                (-1.6, -1.6), (1.6, -1.6), (-1.6, 1.6), (1.6, 1.6),
            ];
            (self.cairo_set_source_rgba)(cr, 1.0, 1.0, 1.0, 0.38 * glow_scale);
            for (dx, dy) in mid_offsets {
                (self.cairo_save)(cr);
                (self.cairo_move_to)(cr, base_x + dx, base_y + dy);
                (self.pango_cairo_show_layout)(cr, layout);
                (self.cairo_restore)(cr);
            }

            let inner_offsets: &[(f64, f64)] = &[(-1.0, 0.0), (1.0, 0.0), (0.0, -1.0), (0.0, 1.0)];
            (self.cairo_set_source_rgba)(cr, 1.0, 1.0, 1.0, 0.58 * glow_scale);
            for (dx, dy) in inner_offsets {
                (self.cairo_save)(cr);
                (self.cairo_move_to)(cr, base_x + dx, base_y + dy);
                (self.pango_cairo_show_layout)(cr, layout);
                (self.cairo_restore)(cr);
            }

            // 2. Crisp dark foreground title glyphs (Win7 pure black active / charcoal backdrop)
            if focused {
                (self.cairo_set_source_rgba)(cr, 0.01, 0.02, 0.05, 0.98);
            } else {
                (self.cairo_set_source_rgba)(cr, 0.08, 0.12, 0.18, 0.92);
            }
            (self.cairo_move_to)(cr, base_x, base_y);
            (self.pango_cairo_show_layout)(cr, layout);

            (self.cairo_surface_flush)(surf);

            let ptr = (self.cairo_image_surface_get_data)(surf);
            let stride = (self.cairo_image_surface_get_stride)(surf) as usize;
            let row_bytes = (width as usize) * 4;
            let mut out = vec![0u8; row_bytes * (height as usize)];

            if !ptr.is_null() && stride >= row_bytes {
                // Cairo ARGB32 on little-endian x86_64 stores bytes [B, G, R, A] (premultiplied),
                // matching DRM Fourcc::Argb8888 directly!
                for y in 0..(height as usize) {
                    let src_row = std::slice::from_raw_parts(ptr.add(y * stride), row_bytes);
                    let dst_row = &mut out[y * row_bytes..(y + 1) * row_bytes];
                    dst_row.copy_from_slice(src_row);
                }
            }

            if !font_desc.is_null() {
                (self.pango_font_description_free)(font_desc);
            }
            (self.g_object_unref)(layout);
            (self.cairo_destroy)(cr);
            (self.cairo_surface_destroy)(surf);

            Some(out)
        }
    }
}

#[derive(Debug, Clone, PartialEq, Eq, Hash)]
struct TitleCacheKey {
    title: String,
    width: i32,
    focused: bool,
}

/// Zero-per-frame-CPU cache for compositor-rendered Win7 SSD window title textures.
pub struct TitleTextCache {
    ffi: Option<&'static PangoCairoFfi>,
    entries: HashMap<TitleCacheKey, MemoryRenderBuffer>,
}

impl TitleTextCache {
    pub fn new() -> Self {
        let ffi = PangoCairoFfi::get();
        if ffi.is_some() {
            info!("Loaded Pango/Cairo dynamically for Win7 SSD titlebar text + white glow halo");
        } else {
            warn!("Pango/Cairo shared libraries unavailable; SSD title text disabled");
        }
        Self {
            ffi,
            entries: HashMap::new(),
        }
    }

    /// Retrieve or rasterize a cached `MemoryRenderBuffer` for a window's SSD titlebar.
    pub fn get_or_render(
        &mut self,
        title: &str,
        max_width: i32,
        focused: bool,
    ) -> Option<&MemoryRenderBuffer> {
        let ffi = self.ffi?;
        let trimmed = title.trim();
        if trimmed.is_empty() {
            return None;
        }
        // Quantize width to 16px buckets to avoid cache thrashing during live window resize
        let w = ((max_width.clamp(64, 960) + 15) / 16) * 16;
        let h = 30;
        let key = TitleCacheKey {
            title: trimmed.to_string(),
            width: w,
            focused,
        };

        if !self.entries.contains_key(&key) {
            if self.entries.len() >= 64 {
                self.entries.clear();
            }
            let pixels = ffi.rasterize_win7_title(trimmed, w, h, focused)?;
            let buf = MemoryRenderBuffer::from_slice(
                &pixels,
                Fourcc::Argb8888,
                Size::from((w, h)),
                1,
                Transform::Normal,
                None,
            );
            self.entries.insert(key.clone(), buf);
        }

        self.entries.get(&key)
    }
}
