//! Shared `OnceLock`-resident dynamic Cairo/Pango/GdkPixbuf 2D helper for Scheme I Shell UI.
//!
//! Zero `-devel` build linkage, zero `dlclose` (GLib/GObject types are process-global),
//! and enforces `cairo_new_sub_path` before every `cairo_arc` to prevent diagonal hairlines.

use std::{
    ffi::{CString, c_char, c_double, c_int, c_uchar, c_void},
    path::Path,
    sync::OnceLock,
};

use libloading::Library;
use smithay::{
    backend::{allocator::Fourcc, renderer::element::memory::MemoryRenderBuffer},
    utils::{Size, Transform},
};

pub struct ShellCairoFns {
    pub surf_create: unsafe extern "C" fn(c_int, c_int, c_int) -> *mut c_void,
    pub surf_create_for_data:
        unsafe extern "C" fn(*mut c_uchar, c_int, c_int, c_int, c_int) -> *mut c_void,
    pub surf_flush: unsafe extern "C" fn(*mut c_void),
    pub get_data: unsafe extern "C" fn(*mut c_void) -> *const c_uchar,
    pub get_stride: unsafe extern "C" fn(*mut c_void) -> c_int,
    pub surf_destroy: unsafe extern "C" fn(*mut c_void),
    pub cr_create: unsafe extern "C" fn(*mut c_void) -> *mut c_void,
    pub cr_destroy: unsafe extern "C" fn(*mut c_void),
    pub save: unsafe extern "C" fn(*mut c_void),
    pub restore: unsafe extern "C" fn(*mut c_void),
    pub clip: unsafe extern "C" fn(*mut c_void),
    pub set_rgba: unsafe extern "C" fn(*mut c_void, c_double, c_double, c_double, c_double),
    pub set_source_surface: unsafe extern "C" fn(*mut c_void, *mut c_void, c_double, c_double),
    pub paint_with_alpha: unsafe extern "C" fn(*mut c_void, c_double),
    pub set_lw: unsafe extern "C" fn(*mut c_void, c_double),
    pub new_sub_path: unsafe extern "C" fn(*mut c_void),
    pub close_path: unsafe extern "C" fn(*mut c_void),
    pub rect: unsafe extern "C" fn(*mut c_void, c_double, c_double, c_double, c_double),
    pub arc: unsafe extern "C" fn(*mut c_void, c_double, c_double, c_double, c_double, c_double),
    pub fill: unsafe extern "C" fn(*mut c_void),
    pub fill_preserve: unsafe extern "C" fn(*mut c_void),
    pub stroke: unsafe extern "C" fn(*mut c_void),
    pub move_to: unsafe extern "C" fn(*mut c_void, c_double, c_double),
    pub line_to: unsafe extern "C" fn(*mut c_void, c_double, c_double),
    pub pc_create_layout: unsafe extern "C" fn(*mut c_void) -> *mut c_void,
    pub pc_show_layout: unsafe extern "C" fn(*mut c_void, *mut c_void),
    pub pango_set_text: unsafe extern "C" fn(*mut c_void, *const c_char, c_int),
    pub pango_set_width: unsafe extern "C" fn(*mut c_void, c_int),
    pub pango_set_ellipsize: unsafe extern "C" fn(*mut c_void, c_int),
    pub pango_set_alignment: unsafe extern "C" fn(*mut c_void, c_int),
    pub pango_desc_from_str: unsafe extern "C" fn(*const c_char) -> *mut c_void,
    pub pango_desc_free: unsafe extern "C" fn(*mut c_void),
    pub pango_set_desc: unsafe extern "C" fn(*mut c_void, *const c_void),
    pub g_object_unref: unsafe extern "C" fn(*mut c_void),
}

unsafe impl Send for ShellCairoFns {}
unsafe impl Sync for ShellCairoFns {}

static SHELL_CAIRO: OnceLock<Option<ShellCairoFns>> = OnceLock::new();

pub fn cairo_fns() -> Option<&'static ShellCairoFns> {
    SHELL_CAIRO
        .get_or_init(|| unsafe {
            let c = Library::new("libcairo.so.2").ok()?;
            let pc = Library::new("libpangocairo-1.0.so.0").ok()?;
            let p = Library::new("libpango-1.0.so.0").ok()?;
            let g = Library::new("libgobject-2.0.so.0").ok()?;
            let fns = ShellCairoFns {
                surf_create: *c.get(b"cairo_image_surface_create\0").ok()?,
                surf_create_for_data: *c.get(b"cairo_image_surface_create_for_data\0").ok()?,
                surf_flush: *c.get(b"cairo_surface_flush\0").ok()?,
                get_data: *c.get(b"cairo_image_surface_get_data\0").ok()?,
                get_stride: *c.get(b"cairo_image_surface_get_stride\0").ok()?,
                surf_destroy: *c.get(b"cairo_surface_destroy\0").ok()?,
                cr_create: *c.get(b"cairo_create\0").ok()?,
                cr_destroy: *c.get(b"cairo_destroy\0").ok()?,
                save: *c.get(b"cairo_save\0").ok()?,
                restore: *c.get(b"cairo_restore\0").ok()?,
                clip: *c.get(b"cairo_clip\0").ok()?,
                set_rgba: *c.get(b"cairo_set_source_rgba\0").ok()?,
                set_source_surface: *c.get(b"cairo_set_source_surface\0").ok()?,
                paint_with_alpha: *c.get(b"cairo_paint_with_alpha\0").ok()?,
                set_lw: *c.get(b"cairo_set_line_width\0").ok()?,
                new_sub_path: *c.get(b"cairo_new_sub_path\0").ok()?,
                close_path: *c.get(b"cairo_close_path\0").ok()?,
                rect: *c.get(b"cairo_rectangle\0").ok()?,
                arc: *c.get(b"cairo_arc\0").ok()?,
                fill: *c.get(b"cairo_fill\0").ok()?,
                fill_preserve: *c.get(b"cairo_fill_preserve\0").ok()?,
                stroke: *c.get(b"cairo_stroke\0").ok()?,
                move_to: *c.get(b"cairo_move_to\0").ok()?,
                line_to: *c.get(b"cairo_line_to\0").ok()?,
                pc_create_layout: *pc.get(b"pango_cairo_create_layout\0").ok()?,
                pc_show_layout: *pc.get(b"pango_cairo_show_layout\0").ok()?,
                pango_set_text: *p.get(b"pango_layout_set_text\0").ok()?,
                pango_set_width: *p.get(b"pango_layout_set_width\0").ok()?,
                pango_set_ellipsize: *p.get(b"pango_layout_set_ellipsize\0").ok()?,
                pango_set_alignment: *p.get(b"pango_layout_set_alignment\0").ok()?,
                pango_desc_from_str: *p.get(b"pango_font_description_from_string\0").ok()?,
                pango_desc_free: *p.get(b"pango_font_description_free\0").ok()?,
                pango_set_desc: *p.get(b"pango_layout_set_font_description\0").ok()?,
                g_object_unref: *g.get(b"g_object_unref\0").ok()?,
            };
            std::mem::forget(c);
            std::mem::forget(pc);
            std::mem::forget(p);
            std::mem::forget(g);
            Some(fns)
        })
        .as_ref()
}

/// Draw a clean rounded rectangle path (uses `new_sub_path` so zero stray lines ever appear).
pub unsafe fn path_rounded_rect(
    f: &ShellCairoFns,
    cr: *mut c_void,
    x: f64,
    y: f64,
    w: f64,
    h: f64,
    radius: f64,
) {
    let r = radius.min(w * 0.5).min(h * 0.5).max(0.0);
    let pi = std::f64::consts::PI;
    (f.new_sub_path)(cr);
    if r < 0.5 {
        (f.rect)(cr, x, y, w, h);
        return;
    }
    (f.arc)(cr, x + w - r, y + r, r, -pi * 0.5, 0.0);
    (f.arc)(cr, x + w - r, y + h - r, r, 0.0, pi * 0.5);
    (f.arc)(cr, x + r, y + h - r, r, pi * 0.5, pi);
    (f.arc)(cr, x + r, y + r, r, pi, pi * 1.5);
    (f.close_path)(cr);
}

/// Safe filled circle wrapper that guarantees `cairo_new_sub_path` before `cairo_arc`.
pub unsafe fn draw_circle(
    f: &ShellCairoFns,
    cr: *mut c_void,
    cx: f64,
    cy: f64,
    r: f64,
    rgba: (f64, f64, f64, f64),
) {
    (f.new_sub_path)(cr);
    (f.arc)(cr, cx, cy, r, 0.0, 2.0 * std::f64::consts::PI);
    (f.set_rgba)(cr, rgba.0, rgba.1, rgba.2, rgba.3);
    (f.fill)(cr);
}

/// Draw single-line ellipsized Pango text (`align`: 0=Left, 1=Center, 2=Right).
#[allow(clippy::too_many_arguments)]
pub unsafe fn draw_pango_aligned(
    f: &ShellCairoFns,
    cr: *mut c_void,
    text: &str,
    font_str: &str,
    x: f64,
    y: f64,
    max_w_px: i32,
    align: c_int,
    rgba: (f64, f64, f64, f64),
) {
    let Ok(c_txt) = CString::new(text) else { return };
    let Ok(c_font) = CString::new(font_str) else { return };
    let layout = (f.pc_create_layout)(cr);
    let desc = (f.pango_desc_from_str)(c_font.as_ptr());
    (f.pango_set_desc)(layout, desc);
    (f.pango_set_width)(layout, max_w_px.max(16) * 1024);
    (f.pango_set_ellipsize)(layout, 3);
    (f.pango_set_alignment)(layout, align);
    (f.pango_set_text)(layout, c_txt.as_ptr(), -1);
    (f.move_to)(cr, x, y);
    (f.set_rgba)(cr, rgba.0, rgba.1, rgba.2, rgba.3);
    (f.pc_show_layout)(cr, layout);
    (f.pango_desc_free)(desc);
    (f.g_object_unref)(layout);
}

pub unsafe fn draw_pango_text(
    f: &ShellCairoFns,
    cr: *mut c_void,
    text: &str,
    font_str: &str,
    x: f64,
    y: f64,
    max_w_px: i32,
    rgba: (f64, f64, f64, f64),
) {
    draw_pango_aligned(f, cr, text, font_str, x, y, max_w_px, 0, rgba);
}

/// Draw shadowed crisp Win7 glass text (dark subtle shadow + luminous white foreground).
pub unsafe fn draw_glass_text(
    f: &ShellCairoFns,
    cr: *mut c_void,
    text: &str,
    font_str: &str,
    x: f64,
    y: f64,
    max_w_px: i32,
    align: c_int,
) {
    draw_pango_aligned(f, cr, text, font_str, x + 1.0, y + 1.0, max_w_px, align, (0.0, 0.04, 0.10, 0.72));
    draw_pango_aligned(f, cr, text, font_str, x, y, max_w_px, align, (0.98, 0.99, 1.0, 0.98));
}

pub unsafe fn read_cairo_argb_buffer(
    f: &ShellCairoFns,
    surf: *mut c_void,
    w: i32,
    h: i32,
) -> Vec<u8> {
    (f.surf_flush)(surf);
    let ptr = (f.get_data)(surf);
    let stride = (f.get_stride)(surf) as usize;
    let row_bytes = (w as usize) * 4;
    let mut out = vec![0u8; row_bytes * (h as usize)];
    if !ptr.is_null() && stride >= row_bytes {
        for y in 0..(h as usize) {
            let src = std::slice::from_raw_parts(ptr.add(y * stride), row_bytes);
            out[y * row_bytes..(y + 1) * row_bytes].copy_from_slice(src);
        }
    }
    out
}

/// Allocate an ARGB32 Cairo surface, run `draw_fn(f, cr)`, and wrap into a `MemoryRenderBuffer`.
pub fn render_to_memory_buffer<F>(w: i32, h: i32, draw_fn: F) -> Option<MemoryRenderBuffer>
where
    F: FnOnce(&ShellCairoFns, *mut c_void),
{
    let f = cairo_fns()?;
    let w = w.max(8);
    let h = h.max(8);
    let pixels = unsafe {
        let surf = (f.surf_create)(0, w, h);
        if surf.is_null() {
            return None;
        }
        let cr = (f.cr_create)(surf);
        draw_fn(f, cr);
        let out = read_cairo_argb_buffer(f, surf, w, h);
        (f.cr_destroy)(cr);
        (f.surf_destroy)(surf);
        out
    };
    Some(MemoryRenderBuffer::from_slice(
        &pixels,
        Fourcc::Argb8888,
        Size::from((w, h)),
        1,
        Transform::Normal,
        None,
    ))
}

// ============================================================================
// Optional OnceLock GdkPixbuf Avatar Loader (loads `~/.face` into premul ARGB32)
// ============================================================================

struct PixbufAvatarFns {
    new_at_scale: unsafe extern "C" fn(*const c_char, c_int, c_int, c_int, *mut *mut c_void) -> *mut c_void,
    get_width: unsafe extern "C" fn(*const c_void) -> c_int,
    get_height: unsafe extern "C" fn(*const c_void) -> c_int,
    get_rowstride: unsafe extern "C" fn(*const c_void) -> c_int,
    get_n_channels: unsafe extern "C" fn(*const c_void) -> c_int,
    get_pixels: unsafe extern "C" fn(*const c_void) -> *const c_uchar,
    g_object_unref: unsafe extern "C" fn(*mut c_void),
    g_error_free: unsafe extern "C" fn(*mut c_void),
}

unsafe impl Send for PixbufAvatarFns {}
unsafe impl Sync for PixbufAvatarFns {}

static AVATAR_PIXBUF: OnceLock<Option<PixbufAvatarFns>> = OnceLock::new();

fn pixbuf_fns() -> Option<&'static PixbufAvatarFns> {
    AVATAR_PIXBUF
        .get_or_init(|| unsafe {
            let pb = Library::new("libgdk_pixbuf-2.0.so.0").ok()?;
            let go = Library::new("libgobject-2.0.so.0").ok()?;
            let gl = Library::new("libglib-2.0.so.0").ok()?;
            let fns = PixbufAvatarFns {
                new_at_scale: *pb.get(b"gdk_pixbuf_new_from_file_at_scale\0").ok()?,
                get_width: *pb.get(b"gdk_pixbuf_get_width\0").ok()?,
                get_height: *pb.get(b"gdk_pixbuf_get_height\0").ok()?,
                get_rowstride: *pb.get(b"gdk_pixbuf_get_rowstride\0").ok()?,
                get_n_channels: *pb.get(b"gdk_pixbuf_get_n_channels\0").ok()?,
                get_pixels: *pb.get(b"gdk_pixbuf_get_pixels\0").ok()?,
                g_object_unref: *go.get(b"g_object_unref\0").ok()?,
                g_error_free: *gl.get(b"g_error_free\0").ok()?,
            };
            std::mem::forget(pb);
            std::mem::forget(go);
            std::mem::forget(gl);
            Some(fns)
        })
        .as_ref()
}

/// Load a square portrait image (e.g. `~/.face`) into premultiplied Cairo ARGB32 (BGRA LE) bytes.
pub fn load_scaled_argb32_image(path: &Path, target_w: i32, target_h: i32) -> Option<(i32, i32, Vec<u8>)> {
    if !path.is_file() {
        return None;
    }
    let f = pixbuf_fns()?;
    let c_path = CString::new(path.to_string_lossy().as_bytes()).ok()?;
    unsafe {
        let mut err: *mut c_void = std::ptr::null_mut();
        let pb = (f.new_at_scale)(c_path.as_ptr(), target_w, target_h, 0, &mut err);
        if !err.is_null() {
            (f.g_error_free)(err);
        }
        if pb.is_null() {
            return None;
        }
        let w = (f.get_width)(pb);
        let h = (f.get_height)(pb);
        let stride = (f.get_rowstride)(pb) as usize;
        let ch = (f.get_n_channels)(pb) as usize;
        let ptr = (f.get_pixels)(pb);
        let mut out = vec![0u8; (w.max(1) * h.max(1) * 4) as usize];
        if !ptr.is_null() && ch >= 3 && w > 0 && h > 0 {
            for y in 0..(h as usize) {
                let row = std::slice::from_raw_parts(ptr.add(y * stride), (w as usize) * ch);
                for x in 0..(w as usize) {
                    let r = row[x * ch] as u32;
                    let g = row[x * ch + 1] as u32;
                    let b = row[x * ch + 2] as u32;
                    let a = if ch >= 4 { row[x * ch + 3] as u32 } else { 255 };
                    let idx = (y * (w as usize) + x) * 4;
                    out[idx] = ((b * a) / 255) as u8;
                    out[idx + 1] = ((g * a) / 255) as u8;
                    out[idx + 2] = ((r * a) / 255) as u8;
                    out[idx + 3] = a as u8;
                }
            }
        }
        (f.g_object_unref)(pb);
        Some((w, h, out))
    }
}
