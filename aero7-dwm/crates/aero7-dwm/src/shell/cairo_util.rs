//! Shared `OnceLock`-resident dynamic Cairo/Pango/GdkPixbuf 2D helper for Scheme I Shell UI.
//!
//! Zero `-devel` build linkage, zero `dlclose` (GLib/GObject types are process-global),
//! and enforces `cairo_new_sub_path` before every `cairo_arc` to prevent diagonal hairlines.

use std::{
    ffi::{CString, c_char, c_double, c_int, c_uchar, c_void},
    path::Path,
    sync::{
        OnceLock,
        atomic::{AtomicU32, Ordering},
    },
};

/// Active ClearType text DPI shared across all Scheme I Cairo/Pango text renderers (ADR-0003 L12).
/// Defaults to `120 DPI` (`125% / 15px` @ 2K 2560x1440 integer 1.0x scale).
static CLEARTYPE_DPI: AtomicU32 = AtomicU32::new(120);

/// Snap any `text-scaling-factor` cleanly onto the 5 ADR-0003 discrete integer-pixel DPI tiers.
pub fn snap_text_scale_to_dpi(factor: f64) -> u32 {
    const TIERS: [(f64, u32); 5] = [
        (1.00, 96),
        (1.166667, 112),
        (1.25, 120),
        (1.333333, 128),
        (1.50, 144),
    ];
    let f = factor.clamp(0.90, 1.60);
    let mut best_dpi = 120u32;
    let mut best_diff = f64::MAX;
    for (tf, dpi) in TIERS {
        let diff = (f - tf).abs();
        if diff < best_diff {
            best_diff = diff;
            best_dpi = dpi;
        }
    }
    best_dpi
}

/// Update the process-wide ClearType DPI from `AeroSettings::text_scaling_factor`.
pub fn set_cleartype_dpi(dpi: u32) {
    CLEARTYPE_DPI.store(dpi.clamp(96, 144), Ordering::Relaxed);
}

/// Return the current ClearType DPI (`96`, `112`, `120`, `128`, or `144`).
pub fn cleartype_dpi() -> u32 {
    CLEARTYPE_DPI.load(Ordering::Relaxed)
}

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
    pub translate: unsafe extern "C" fn(*mut c_void, c_double, c_double),
    pub scale: unsafe extern "C" fn(*mut c_void, c_double, c_double),
    pub set_rgba: unsafe extern "C" fn(*mut c_void, c_double, c_double, c_double, c_double),
    pub set_source_surface: unsafe extern "C" fn(*mut c_void, *mut c_void, c_double, c_double),
    pub paint_with_alpha: unsafe extern "C" fn(*mut c_void, c_double),
    pub set_lw: unsafe extern "C" fn(*mut c_void, c_double),
    pub set_line_join: unsafe extern "C" fn(*mut c_void, c_int),
    pub set_fill_rule: unsafe extern "C" fn(*mut c_void, c_int),
    pub new_path: unsafe extern "C" fn(*mut c_void),
    pub new_sub_path: unsafe extern "C" fn(*mut c_void),
    pub close_path: unsafe extern "C" fn(*mut c_void),
    pub rect: unsafe extern "C" fn(*mut c_void, c_double, c_double, c_double, c_double),
    pub arc: unsafe extern "C" fn(*mut c_void, c_double, c_double, c_double, c_double, c_double),
    pub fill: unsafe extern "C" fn(*mut c_void),
    pub fill_preserve: unsafe extern "C" fn(*mut c_void),
    pub stroke: unsafe extern "C" fn(*mut c_void),
    pub stroke_preserve: unsafe extern "C" fn(*mut c_void),
    pub paint: unsafe extern "C" fn(*mut c_void),
    pub move_to: unsafe extern "C" fn(*mut c_void, c_double, c_double),
    pub line_to: unsafe extern "C" fn(*mut c_void, c_double, c_double),
    pub pattern_create_linear: unsafe extern "C" fn(c_double, c_double, c_double, c_double) -> *mut c_void,
    pub pattern_create_radial:
        unsafe extern "C" fn(c_double, c_double, c_double, c_double, c_double, c_double) -> *mut c_void,
    pub pattern_add_color_stop_rgba:
        unsafe extern "C" fn(*mut c_void, c_double, c_double, c_double, c_double, c_double),
    pub set_source: unsafe extern "C" fn(*mut c_void, *mut c_void),
    pub pattern_destroy: unsafe extern "C" fn(*mut c_void),
    // ClearType-grade RGB subpixel + hintfull + 120 DPI Pango/Cairo font options (ADR-0003 L12)
    pub font_options_create: unsafe extern "C" fn() -> *mut c_void,
    pub font_options_destroy: unsafe extern "C" fn(*mut c_void),
    pub font_options_set_antialias: unsafe extern "C" fn(*mut c_void, c_int),
    pub font_options_set_subpixel_order: unsafe extern "C" fn(*mut c_void, c_int),
    pub font_options_set_hint_style: unsafe extern "C" fn(*mut c_void, c_int),
    pub font_options_set_hint_metrics: unsafe extern "C" fn(*mut c_void, c_int),
    pub set_font_options: unsafe extern "C" fn(*mut c_void, *const c_void),
    pub pc_create_layout: unsafe extern "C" fn(*mut c_void) -> *mut c_void,
    pub pc_show_layout: unsafe extern "C" fn(*mut c_void, *mut c_void),
    pub pc_context_set_resolution: unsafe extern "C" fn(*mut c_void, c_double),
    pub pc_context_set_font_options: unsafe extern "C" fn(*mut c_void, *const c_void),
    pub pango_layout_get_context: unsafe extern "C" fn(*mut c_void) -> *mut c_void,
    pub pango_layout_context_changed: unsafe extern "C" fn(*mut c_void),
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
                translate: *c.get(b"cairo_translate\0").ok()?,
                scale: *c.get(b"cairo_scale\0").ok()?,
                set_rgba: *c.get(b"cairo_set_source_rgba\0").ok()?,
                set_source_surface: *c.get(b"cairo_set_source_surface\0").ok()?,
                paint_with_alpha: *c.get(b"cairo_paint_with_alpha\0").ok()?,
                set_lw: *c.get(b"cairo_set_line_width\0").ok()?,
                set_line_join: *c.get(b"cairo_set_line_join\0").ok()?,
                set_fill_rule: *c.get(b"cairo_set_fill_rule\0").ok()?,
                new_path: *c.get(b"cairo_new_path\0").ok()?,
                new_sub_path: *c.get(b"cairo_new_sub_path\0").ok()?,
                close_path: *c.get(b"cairo_close_path\0").ok()?,
                rect: *c.get(b"cairo_rectangle\0").ok()?,
                arc: *c.get(b"cairo_arc\0").ok()?,
                fill: *c.get(b"cairo_fill\0").ok()?,
                fill_preserve: *c.get(b"cairo_fill_preserve\0").ok()?,
                stroke: *c.get(b"cairo_stroke\0").ok()?,
                stroke_preserve: *c.get(b"cairo_stroke_preserve\0").ok()?,
                paint: *c.get(b"cairo_paint\0").ok()?,
                move_to: *c.get(b"cairo_move_to\0").ok()?,
                line_to: *c.get(b"cairo_line_to\0").ok()?,
                pattern_create_linear: *c.get(b"cairo_pattern_create_linear\0").ok()?,
                pattern_create_radial: *c.get(b"cairo_pattern_create_radial\0").ok()?,
                pattern_add_color_stop_rgba: *c.get(b"cairo_pattern_add_color_stop_rgba\0").ok()?,
                set_source: *c.get(b"cairo_set_source\0").ok()?,
                pattern_destroy: *c.get(b"cairo_pattern_destroy\0").ok()?,
                font_options_create: *c.get(b"cairo_font_options_create\0").ok()?,
                font_options_destroy: *c.get(b"cairo_font_options_destroy\0").ok()?,
                font_options_set_antialias: *c.get(b"cairo_font_options_set_antialias\0").ok()?,
                font_options_set_subpixel_order: *c.get(b"cairo_font_options_set_subpixel_order\0").ok()?,
                font_options_set_hint_style: *c.get(b"cairo_font_options_set_hint_style\0").ok()?,
                font_options_set_hint_metrics: *c.get(b"cairo_font_options_set_hint_metrics\0").ok()?,
                set_font_options: *c.get(b"cairo_set_font_options\0").ok()?,
                pc_create_layout: *pc.get(b"pango_cairo_create_layout\0").ok()?,
                pc_show_layout: *pc.get(b"pango_cairo_show_layout\0").ok()?,
                pc_context_set_resolution: *pc.get(b"pango_cairo_context_set_resolution\0").ok()?,
                pc_context_set_font_options: *pc.get(b"pango_cairo_context_set_font_options\0").ok()?,
                pango_layout_get_context: *p.get(b"pango_layout_get_context\0").ok()?,
                pango_layout_context_changed: *p.get(b"pango_layout_context_changed\0").ok()?,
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

/// Draw a clean rounded rectangle path with independent per-corner radii `(r_tl, r_tr, r_br, r_bl)`.
#[allow(clippy::too_many_arguments)]
pub unsafe fn path_rounded_rect_corners(
    f: &ShellCairoFns,
    cr: *mut c_void,
    x: f64,
    y: f64,
    w: f64,
    h: f64,
    r_tl: f64,
    r_tr: f64,
    r_br: f64,
    r_bl: f64,
) {
    let max_r = (w * 0.5).min(h * 0.5).max(0.0);
    let rtl = r_tl.clamp(0.0, max_r);
    let rtr = r_tr.clamp(0.0, max_r);
    let rbr = r_br.clamp(0.0, max_r);
    let rbl = r_bl.clamp(0.0, max_r);
    let pi = std::f64::consts::PI;
    (f.new_sub_path)(cr);
    if rtl < 0.25 && rtr < 0.25 && rbr < 0.25 && rbl < 0.25 {
        (f.rect)(cr, x, y, w, h);
        return;
    }
    (f.move_to)(cr, x + rtl, y);
    if rtr >= 0.25 {
        (f.arc)(cr, x + w - rtr, y + rtr, rtr, -pi * 0.5, 0.0);
    } else {
        (f.line_to)(cr, x + w, y);
    }
    if rbr >= 0.25 {
        (f.arc)(cr, x + w - rbr, y + h - rbr, rbr, 0.0, pi * 0.5);
    } else {
        (f.line_to)(cr, x + w, y + h);
    }
    if rbl >= 0.25 {
        (f.arc)(cr, x + rbl, y + h - rbl, rbl, pi * 0.5, pi);
    } else {
        (f.line_to)(cr, x, y + h);
    }
    if rtl >= 0.25 {
        (f.arc)(cr, x + rtl, y + rtl, rtl, pi, pi * 1.5);
    } else {
        (f.line_to)(cr, x, y);
    }
    (f.close_path)(cr);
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
    path_rounded_rect_corners(f, cr, x, y, w, h, radius, radius, radius, radius);
}

/// Fill the current Cairo path using a multi-stop linear RGBA gradient (leak-free pattern cleanup).
#[allow(clippy::too_many_arguments)]
pub unsafe fn fill_linear_gradient(
    f: &ShellCairoFns,
    cr: *mut c_void,
    x0: f64,
    y0: f64,
    x1: f64,
    y1: f64,
    stops: &[(f64, f64, f64, f64, f64)],
    preserve: bool,
) {
    let pat = (f.pattern_create_linear)(x0, y0, x1, y1);
    if pat.is_null() {
        return;
    }
    for &(off, r, g, b, a) in stops {
        (f.pattern_add_color_stop_rgba)(pat, off, r, g, b, a);
    }
    (f.set_source)(cr, pat);
    if preserve {
        (f.fill_preserve)(cr);
    } else {
        (f.fill)(cr);
    }
    (f.pattern_destroy)(pat);
}

/// Stroke the current Cairo path using a multi-stop linear RGBA gradient (leak-free pattern cleanup).
#[allow(clippy::too_many_arguments)]
pub unsafe fn stroke_linear_gradient(
    f: &ShellCairoFns,
    cr: *mut c_void,
    x0: f64,
    y0: f64,
    x1: f64,
    y1: f64,
    line_width: f64,
    stops: &[(f64, f64, f64, f64, f64)],
    preserve: bool,
) {
    let pat = (f.pattern_create_linear)(x0, y0, x1, y1);
    if pat.is_null() {
        return;
    }
    for &(off, r, g, b, a) in stops {
        (f.pattern_add_color_stop_rgba)(pat, off, r, g, b, a);
    }
    (f.set_source)(cr, pat);
    (f.set_lw)(cr, line_width);
    if preserve {
        (f.stroke_preserve)(cr);
    } else {
        (f.stroke)(cr);
    }
    (f.pattern_destroy)(pat);
}

/// Paint the current clipped Cairo region using a multi-stop radial RGBA gradient (leak-free cleanup).
#[allow(clippy::too_many_arguments)]
pub unsafe fn paint_radial_gradient(
    f: &ShellCairoFns,
    cr: *mut c_void,
    cx0: f64,
    cy0: f64,
    r0: f64,
    cx1: f64,
    cy1: f64,
    r1: f64,
    stops: &[(f64, f64, f64, f64, f64)],
) {
    let pat = (f.pattern_create_radial)(cx0, cy0, r0, cx1, cy1, r1);
    if pat.is_null() {
        return;
    }
    for &(off, r, g, b, a) in stops {
        (f.pattern_add_color_stop_rgba)(pat, off, r, g, b, a);
    }
    (f.set_source)(cr, pat);
    (f.paint)(cr);
    (f.pattern_destroy)(pat);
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

/// Apply ClearType-grade RGB subpixel + hintfull + integer DPI (default 120 DPI) to a Cairo context.
pub unsafe fn apply_cleartype_options(f: &ShellCairoFns, cr: *mut c_void, layout: *mut c_void) {
    // CAIRO_ANTIALIAS_SUBPIXEL = 4, CAIRO_SUBPIXEL_ORDER_RGB = 1,
    // CAIRO_HINT_STYLE_FULL = 4, CAIRO_HINT_METRICS_ON = 2
    let opts = (f.font_options_create)();
    if !opts.is_null() {
        (f.font_options_set_antialias)(opts, 4);
        (f.font_options_set_subpixel_order)(opts, 1);
        (f.font_options_set_hint_style)(opts, 4);
        (f.font_options_set_hint_metrics)(opts, 2);
        (f.set_font_options)(cr, opts);
        if !layout.is_null() {
            let pctx = (f.pango_layout_get_context)(layout);
            if !pctx.is_null() {
                (f.pc_context_set_resolution)(pctx, cleartype_dpi() as f64);
                (f.pc_context_set_font_options)(pctx, opts);
                (f.pango_layout_context_changed)(layout);
            }
        }
        (f.font_options_destroy)(opts);
    }
}

/// Compute 3 source `(pos, len)` and 3 destination `(pos, len)` 9-slice segments along one axis.
/// Safely shrinks margins proportionally if `dst_len < m_start + m_end` so slices never overlap.
pub fn compute_nine_slice_segments(
    src_len: i32,
    dst_len: f64,
    m_start: i32,
    m_end: i32,
) -> ([(f64, f64); 3], [(f64, f64); 3]) {
    let s_tot = (src_len.max(1)) as f64;
    let d_tot = dst_len.max(0.0);
    let ms = (m_start.max(0) as f64).min(s_tot * 0.5);
    let me = (m_end.max(0) as f64).min((s_tot - ms).max(0.0));
    let sm = (s_tot - ms - me).max(0.0);

    let (ds, de) = if ms + me > d_tot && (ms + me) > 0.0 {
        let ratio = d_tot / (ms + me);
        (ms * ratio, me * ratio)
    } else {
        (ms, me)
    };
    let dm = (d_tot - ds - de).max(0.0);

    (
        [(0.0, ms), (ms, sm), (ms + sm, me)],
        [(0.0, ds), (ds, dm), (ds + dm, de)],
    )
}

/// Draw a sub-rectangle `(src_x, src_y, src_w, src_h)` of an ARGB32 image using crisp 9-slice scaling.
/// `margins` is `[left, right, top, bottom]` in source texels.
/// Extracts the sub-rectangle into an isolated temporary surface to eliminate bilinear bleed across sprite-sheet frames.
#[allow(clippy::too_many_arguments)]
pub unsafe fn draw_nine_slice_subrect(
    f: &ShellCairoFns,
    cr: *mut c_void,
    img_w: i32,
    img_h: i32,
    argb: &[u8],
    src_x: i32,
    src_y: i32,
    src_w: i32,
    src_h: i32,
    dx: f64,
    dy: f64,
    dst_w: f64,
    dst_h: f64,
    margins: [i32; 4],
    alpha: f64,
) {
    if img_w <= 0
        || img_h <= 0
        || src_w <= 0
        || src_h <= 0
        || dst_w <= 0.5
        || dst_h <= 0.5
        || src_x < 0
        || src_y < 0
        || src_x + src_w > img_w
        || src_y + src_h > img_h
    {
        return;
    }
    let full_expected = (img_w as usize) * (img_h as usize) * 4;
    if argb.len() < full_expected {
        return;
    }
    let sub_stride = (src_w as usize) * 4;
    let img_stride = (img_w as usize) * 4;
    let mut local = vec![0u8; sub_stride * (src_h as usize)];
    for row in 0..(src_h as usize) {
        let src_off = ((src_y as usize) + row) * img_stride + (src_x as usize) * 4;
        let dst_off = row * sub_stride;
        local[dst_off..dst_off + sub_stride].copy_from_slice(&argb[src_off..src_off + sub_stride]);
    }
    let surf = (f.surf_create_for_data)(local.as_mut_ptr(), 0, src_w, src_h, src_w * 4);
    if surf.is_null() {
        return;
    }

    let (sx_segs, dx_segs) = compute_nine_slice_segments(src_w, dst_w, margins[0], margins[1]);
    let (sy_segs, dy_segs) = compute_nine_slice_segments(src_h, dst_h, margins[2], margins[3]);
    let eff_alpha = alpha.clamp(0.0, 1.0);

    for row in 0..3 {
        let (sy, sh) = sy_segs[row];
        let (ry, rh) = dy_segs[row];
        if sh <= 0.0 || rh <= 0.0 {
            continue;
        }
        for col in 0..3 {
            let (sx, sw) = sx_segs[col];
            let (rx, rw) = dx_segs[col];
            if sw <= 0.0 || rw <= 0.0 {
                continue;
            }
            (f.save)(cr);
            (f.rect)(cr, dx + rx, dy + ry, rw, rh);
            (f.clip)(cr);
            (f.translate)(cr, dx + rx, dy + ry);
            (f.scale)(cr, rw / sw, rh / sh);
            (f.set_source_surface)(cr, surf, -sx, -sy);
            (f.paint_with_alpha)(cr, eff_alpha);
            (f.restore)(cr);
        }
    }
    (f.surf_destroy)(surf);
}

/// Draw a full premultiplied Cairo ARGB32 sprite using 9-slice scaling (`margins = [left, right, top, bottom]`).
#[allow(clippy::too_many_arguments)]
pub unsafe fn draw_nine_slice(
    f: &ShellCairoFns,
    cr: *mut c_void,
    src_w: i32,
    src_h: i32,
    argb: &[u8],
    dx: f64,
    dy: f64,
    dst_w: f64,
    dst_h: f64,
    margins: [i32; 4],
    alpha: f64,
) {
    draw_nine_slice_subrect(
        f, cr, src_w, src_h, argb, 0, 0, src_w, src_h, dx, dy, dst_w, dst_h, margins, alpha,
    );
}

/// Draw a premultiplied Cairo ARGB32 byte buffer cleanly scaled to `(dst_w, dst_h)` at `(dx, dy)`.
#[allow(clippy::too_many_arguments)]
pub unsafe fn draw_argb32_surface(
    f: &ShellCairoFns,
    cr: *mut c_void,
    src_w: i32,
    src_h: i32,
    argb: &[u8],
    dx: f64,
    dy: f64,
    dst_w: f64,
    dst_h: f64,
    alpha: f64,
) {
    if src_w <= 0 || src_h <= 0 || dst_w <= 0.5 || dst_h <= 0.5 {
        return;
    }
    let expected = (src_w as usize) * (src_h as usize) * 4;
    if argb.len() < expected {
        return;
    }
    let mut local = argb[..expected].to_vec();
    let surf = (f.surf_create_for_data)(local.as_mut_ptr(), 0, src_w, src_h, src_w * 4);
    if surf.is_null() {
        return;
    }
    (f.save)(cr);
    (f.translate)(cr, dx, dy);
    let sx = dst_w / (src_w as f64);
    let sy = dst_h / (src_h as f64);
    if (sx - 1.0).abs() > 1e-4 || (sy - 1.0).abs() > 1e-4 {
        (f.scale)(cr, sx, sy);
    }
    (f.set_source_surface)(cr, surf, 0.0, 0.0);
    (f.paint_with_alpha)(cr, alpha.clamp(0.0, 1.0));
    (f.restore)(cr);
    (f.surf_destroy)(surf);
}

/// Draw single-line ellipsized Pango text (`align`: 0=Left, 1=Center, 2=Right) with ClearType DPI.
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
    apply_cleartype_options(f, cr, layout);
    let desc = (f.pango_desc_from_str)(c_font.as_ptr());
    (f.pango_set_desc)(layout, desc);
    (f.pango_set_width)(layout, max_w_px.max(16) * 1024);
    (f.pango_set_ellipsize)(layout, 3);
    (f.pango_set_alignment)(layout, align);
    (f.pango_set_text)(layout, c_txt.as_ptr(), -1);
    (f.move_to)(cr, x.round(), y.round());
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
    new_from_file: unsafe extern "C" fn(*const c_char, *mut *mut c_void) -> *mut c_void,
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
                new_from_file: *pb.get(b"gdk_pixbuf_new_from_file\0").ok()?,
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

unsafe fn pixbuf_to_premul_argb32(f: &PixbufAvatarFns, pb: *mut c_void) -> Option<(i32, i32, Vec<u8>)> {
    let w = (f.get_width)(pb);
    let h = (f.get_height)(pb);
    let stride = (f.get_rowstride)(pb) as usize;
    let ch = (f.get_n_channels)(pb) as usize;
    let ptr = (f.get_pixels)(pb);
    if ptr.is_null() || ch < 3 || w <= 0 || h <= 0 {
        (f.g_object_unref)(pb);
        return None;
    }
    let mut out = vec![0u8; (w as usize) * (h as usize) * 4];
    for y in 0..(h as usize) {
        let row = std::slice::from_raw_parts(ptr.add(y * stride), (w as usize) * ch);
        for x in 0..(w as usize) {
            let r = row[x * ch] as u32;
            let g = row[x * ch + 1] as u32;
            let b = row[x * ch + 2] as u32;
            let a = if ch >= 4 { row[x * ch + 3] as u32 } else { 255 };
            let idx = (y * (w as usize) + x) * 4;
            out[idx] = ((b * a + 127) / 255) as u8;
            out[idx + 1] = ((g * a + 127) / 255) as u8;
            out[idx + 2] = ((r * a + 127) / 255) as u8;
            out[idx + 3] = a as u8;
        }
    }
    (f.g_object_unref)(pb);
    Some((w, h, out))
}

/// Load a PNG/SVG image at its native resolution into premultiplied Cairo ARGB32 bytes
/// (preserves exact source texels for 9-slice margins and multi-frame strips).
pub fn load_argb32_native(path: &Path) -> Option<(i32, i32, Vec<u8>)> {
    if !path.is_file() {
        return None;
    }
    let f = pixbuf_fns()?;
    let c_path = CString::new(path.to_string_lossy().as_bytes()).ok()?;
    unsafe {
        let mut err: *mut c_void = std::ptr::null_mut();
        let pb = (f.new_from_file)(c_path.as_ptr(), &mut err);
        if !err.is_null() {
            (f.g_error_free)(err);
        }
        if pb.is_null() {
            return None;
        }
        pixbuf_to_premul_argb32(f, pb)
    }
}

/// Load an image (PNG or SVG) scaled to `(target_w, target_h)` into premultiplied Cairo ARGB32 bytes.
pub fn load_scaled_argb32_aspect(
    path: &Path,
    target_w: i32,
    target_h: i32,
    preserve_aspect: bool,
) -> Option<(i32, i32, Vec<u8>)> {
    if !path.is_file() {
        return None;
    }
    let f = pixbuf_fns()?;
    let c_path = CString::new(path.to_string_lossy().as_bytes()).ok()?;
    unsafe {
        let mut err: *mut c_void = std::ptr::null_mut();
        let pb = (f.new_at_scale)(
            c_path.as_ptr(),
            target_w,
            target_h,
            if preserve_aspect { 1 } else { 0 },
            &mut err,
        );
        if !err.is_null() {
            (f.g_error_free)(err);
        }
        if pb.is_null() {
            return None;
        }
        pixbuf_to_premul_argb32(f, pb)
    }
}

/// Load a square portrait image (e.g. `~/.face`) into premultiplied Cairo ARGB32 (BGRA LE) bytes.
pub fn load_scaled_argb32_image(path: &Path, target_w: i32, target_h: i32) -> Option<(i32, i32, Vec<u8>)> {
    load_scaled_argb32_aspect(path, target_w, target_h, false)
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn test_snap_text_scale_to_adr0003_cleartype_dpi_tiers() {
        assert_eq!(snap_text_scale_to_dpi(1.00), 96);
        assert_eq!(snap_text_scale_to_dpi(1.05), 96);
        assert_eq!(snap_text_scale_to_dpi(1.1667), 112);
        assert_eq!(snap_text_scale_to_dpi(1.25), 120);
        assert_eq!(snap_text_scale_to_dpi(1.3333), 128);
        assert_eq!(snap_text_scale_to_dpi(1.50), 144);
        assert_eq!(snap_text_scale_to_dpi(1.90), 144);
        assert_eq!(snap_text_scale_to_dpi(0.50), 96);
    }

    #[test]
    fn test_compute_nine_slice_segments_normal_and_shrunk() {
        let (sx, dx) = compute_nine_slice_segments(60, 140.0, 6, 6);
        assert_eq!(sx, [(0.0, 6.0), (6.0, 48.0), (54.0, 6.0)]);
        assert_eq!(dx, [(0.0, 6.0), (6.0, 128.0), (134.0, 6.0)]);

        // Narrower than margins -> proportionally clamped with zero middle and zero overlap
        let (_, dx_small) = compute_nine_slice_segments(60, 8.0, 6, 6);
        assert!((dx_small[0].1 - 4.0).abs() < 1e-6);
        assert!((dx_small[1].1 - 0.0).abs() < 1e-6);
        assert!((dx_small[2].0 - 4.0).abs() < 1e-6);
        assert!((dx_small[2].1 - 4.0).abs() < 1e-6);
    }
}
