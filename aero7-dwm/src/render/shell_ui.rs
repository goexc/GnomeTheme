//! PoC-2 Native Interactive Win7 Shell UI (Superbar Taskbar Pills + System Clock + 2-Column Start Menu + Aero Peek).
//!
//! Renders razor-sharp UTF-8 (Chinese + English) overlays via dynamic `libcairo.so.2` + `libpangocairo-1.0.so.0`
//! (`OnceLock` resident, zero `-devel` linking, zero per-frame CPU overhead when state is unchanged) directly
//! on top of the compositor's live multi-pass FBO Dual-Kawase frosted glass panels.

use std::{
    ffi::{CString, c_char, c_double, c_int, c_uchar, c_void},
    sync::OnceLock,
    time::{SystemTime, UNIX_EPOCH},
};

use libloading::Library;
use smithay::{
    backend::{allocator::Fourcc, renderer::element::memory::MemoryRenderBuffer},
    utils::{Logical, Point, Rectangle, Size, Transform},
};

use crate::{config::AERO_TASKBAR_H_PX, state::AeroWindowKey};

/// Fixed 2-column Win7 Start Menu shell geometry anchored above the bottom-left Start Orb.
pub const START_MENU_W: i32 = 436;
pub const START_MENU_H: i32 = 548;

/// A single clickable launcher entry inside the Win7 Start Menu left column.
#[derive(Debug, Clone)]
pub struct StartMenuItem {
    pub label: &'static str,
    pub subtitle: &'static str,
    pub accent_rgb: (f64, f64, f64),
    pub command: &'static [&'static str],
}

pub const START_MENU_ITEMS: &[StartMenuItem] = &[
    StartMenuItem {
        label: "文件资源管理器",
        subtitle: "Aero7 Explorer (GTK4)",
        accent_rgb: (0.92, 0.72, 0.22),
        command: &["/home/d/.local/bin/aero7-explorer"],
    },
    StartMenuItem {
        label: "终端 (Ptyxis)",
        subtitle: "AlmaLinux System Terminal",
        accent_rgb: (0.16, 0.22, 0.30),
        command: &["/usr/bin/ptyxis", "--standalone"],
    },
    StartMenuItem {
        label: "记事本",
        subtitle: "Aero7 Notepad",
        accent_rgb: (0.28, 0.62, 0.88),
        command: &["/home/d/.local/bin/aero7-notepad"],
    },
    StartMenuItem {
        label: "计算器",
        subtitle: "Aero7 Calculator",
        accent_rgb: (0.22, 0.50, 0.78),
        command: &["/home/d/.local/bin/aero7-calc"],
    },
    StartMenuItem {
        label: "任务管理器",
        subtitle: "Aero7 Task Manager",
        accent_rgb: (0.20, 0.64, 0.34),
        command: &["/home/d/.local/bin/aero7-taskmgr"],
    },
    StartMenuItem {
        label: "PotPlayer 播放器",
        subtitle: "Qt6 / libmpv Media Player",
        accent_rgb: (0.94, 0.68, 0.14),
        command: &["/home/d/.local/bin/potplayer-linux"],
    },
    StartMenuItem {
        label: "Extended Glass 演示",
        subtitle: "aero_dwm_v1 Native Client",
        accent_rgb: (0.16, 0.48, 0.86),
        command: &["/usr/local/bin/aero7-dwm-demo"],
    },
    StartMenuItem {
        label: "glxgears 3D (XWayland)",
        subtitle: "X11 / GLX Hardware Test",
        accent_rgb: (0.82, 0.24, 0.18),
        command: &["/usr/bin/glxgears", "-geometry", "480x400"],
    },
];

/// Descriptor of one live taskbar button rendered on the bottom 50px Win7 Superbar.
#[derive(Debug, Clone, PartialEq)]
pub struct TaskbarSlot {
    pub key: AeroWindowKey,
    pub title: String,
    pub rect: Rectangle<i32, Logical>,
    pub active: bool,
    pub minimized: bool,
    pub hovered: bool,
}

#[derive(Debug, Clone, PartialEq, Eq)]
pub enum TaskbarHit {
    StartOrb,
    WindowSlot(AeroWindowKey),
    ShowDesktop,
    EmptyBar,
}

#[derive(Debug, Clone, PartialEq, Eq)]
pub enum StartMenuHit {
    LaunchIndex(usize),
    ShutdownExit,
    InsideMenu,
    Outside,
}

/// Compute screen-space Start Menu rectangle anchored cleanly above the bottom-left Superbar.
pub fn start_menu_rect(out_size: Size<i32, Logical>) -> Rectangle<i32, Logical> {
    let y = (out_size.h - AERO_TASKBAR_H_PX - START_MENU_H).max(16);
    Rectangle::new(Point::from((2, y)), Size::from((START_MENU_W, START_MENU_H)))
}

/// Compute interactive taskbar slot rectangles for all open windows.
pub fn compute_taskbar_slots(
    out_size: Size<i32, Logical>,
    windows: &[(AeroWindowKey, String, bool, bool)],
    pointer: Point<f64, Logical>,
) -> Vec<TaskbarSlot> {
    let bar_y = (out_size.h - AERO_TASKBAR_H_PX).max(0);
    let start_x = 66;
    let right_reserved = 160; // Clock + tray icons + 14px Show Desktop strip
    let avail_w = (out_size.w - start_x - right_reserved).max(120);
    let count = windows.len();
    if count == 0 {
        return Vec::new();
    }
    let gap = 4;
    let slot_w = ((avail_w - gap * (count as i32 - 1)) / count as i32).clamp(88, 178);
    let p = Point::from((pointer.x.floor() as i32, pointer.y.floor() as i32));

    let mut out = Vec::with_capacity(count);
    for (i, (key, title, active, minimized)) in windows.iter().enumerate() {
        let x = start_x + (i as i32) * (slot_w + gap);
        let rect = Rectangle::new(
            Point::from((x, bar_y + 4)),
            Size::from((slot_w, AERO_TASKBAR_H_PX - 8)),
        );
        out.push(TaskbarSlot {
            key: key.clone(),
            title: title.clone(),
            rect,
            active: *active,
            minimized: *minimized,
            hovered: rect.contains(p),
        });
    }
    out
}

pub fn hit_test_taskbar(
    pt: Point<f64, Logical>,
    out_size: Size<i32, Logical>,
    slots: &[TaskbarSlot],
) -> Option<TaskbarHit> {
    let bar_y = (out_size.h - AERO_TASKBAR_H_PX).max(0) as f64;
    if pt.y < bar_y {
        return None;
    }
    if pt.x <= 56.0 {
        return Some(TaskbarHit::StartOrb);
    }
    if pt.x >= (out_size.w - 16) as f64 {
        return Some(TaskbarHit::ShowDesktop);
    }
    let p = Point::from((pt.x.floor() as i32, pt.y.floor() as i32));
    for s in slots {
        if s.rect.contains(p) {
            return Some(TaskbarHit::WindowSlot(s.key.clone()));
        }
    }
    Some(TaskbarHit::EmptyBar)
}

pub fn hit_test_start_menu(pt: Point<f64, Logical>, out_size: Size<i32, Logical>) -> StartMenuHit {
    let menu = start_menu_rect(out_size);
    let p = Point::from((pt.x.floor() as i32, pt.y.floor() as i32));
    if !menu.contains(p) {
        return StartMenuHit::Outside;
    }
    let lx = p.x - menu.loc.x;
    let ly = p.y - menu.loc.y;

    // Left white column launcher rows (`x = 12..262, y = 16 + i * 52`)
    if (12..=262).contains(&lx) && ly >= 16 {
        let idx = ((ly - 16) / 52) as usize;
        if idx < START_MENU_ITEMS.len() {
            return StartMenuHit::LaunchIndex(idx);
        }
    }
    // Bottom-right Win7 Shutdown / Exit button (`x = 278..422, y = 498..534`)
    if (278..=422).contains(&lx) && (496..=536).contains(&ly) {
        return StartMenuHit::ShutdownExit;
    }
    StartMenuHit::InsideMenu
}

/// Format current local wall-clock `(HH:MM, YYYY/MM/DD)` using POSIX `localtime_r` (no chrono crate needed).
fn format_local_clock() -> (String, String, i64) {
    let secs = SystemTime::now()
        .duration_since(UNIX_EPOCH)
        .map(|d| d.as_secs() as i64)
        .unwrap_or(0);
    let minute_bucket = secs / 60;

    #[repr(C)]
    struct Tm {
        tm_sec: c_int,
        tm_min: c_int,
        tm_hour: c_int,
        tm_mday: c_int,
        tm_mon: c_int,
        tm_year: c_int,
        tm_wday: c_int,
        tm_yday: c_int,
        tm_isdst: c_int,
        tm_gmtoff: isize,
        tm_zone: *const c_char,
    }
    extern "C" {
        fn localtime_r(timep: *const i64, result: *mut Tm) -> *mut Tm;
    }
    unsafe {
        let mut tm = std::mem::zeroed::<Tm>();
        if !localtime_r(&secs, &mut tm).is_null() {
            let t = format!("{:02}:{:02}", tm.tm_hour, tm.tm_min);
            let d = format!("{:04}/{:02}/{:02}", tm.tm_year + 1900, tm.tm_mon + 1, tm.tm_mday);
            return (t, d, minute_bucket);
        }
    }
    ("12:00".to_string(), "2026/12/15".to_string(), minute_bucket)
}

// ============================================================================
// Dynamic Pango/Cairo Shell Overlay Renderer (OnceLock Resident)
// ============================================================================

struct ShellCairoFfi {
    surf_create: unsafe extern "C" fn(c_int, c_int, c_int) -> *mut c_void,
    surf_destroy: unsafe extern "C" fn(*mut c_void),
    surf_flush: unsafe extern "C" fn(*mut c_void),
    get_data: unsafe extern "C" fn(*mut c_void) -> *mut c_uchar,
    get_stride: unsafe extern "C" fn(*mut c_void) -> c_int,
    cr_new: unsafe extern "C" fn(*mut c_void) -> *mut c_void,
    cr_destroy: unsafe extern "C" fn(*mut c_void),
    set_rgba: unsafe extern "C" fn(*mut c_void, c_double, c_double, c_double, c_double),
    set_lw: unsafe extern "C" fn(*mut c_void, c_double),
    rect: unsafe extern "C" fn(*mut c_void, c_double, c_double, c_double, c_double),
    arc: unsafe extern "C" fn(*mut c_void, c_double, c_double, c_double, c_double, c_double),
    move_to: unsafe extern "C" fn(*mut c_void, c_double, c_double),
    #[allow(dead_code)]
    line_to: unsafe extern "C" fn(*mut c_void, c_double, c_double),
    fill: unsafe extern "C" fn(*mut c_void),
    fill_preserve: unsafe extern "C" fn(*mut c_void),
    stroke: unsafe extern "C" fn(*mut c_void),
    create_layout: unsafe extern "C" fn(*mut c_void) -> *mut c_void,
    show_layout: unsafe extern "C" fn(*mut c_void, *mut c_void),
    set_text: unsafe extern "C" fn(*mut c_void, *const c_char, c_int),
    set_width: unsafe extern "C" fn(*mut c_void, c_int),
    set_ellipsize: unsafe extern "C" fn(*mut c_void, c_int),
    set_single_para: unsafe extern "C" fn(*mut c_void, c_int),
    set_font: unsafe extern "C" fn(*mut c_void, *const c_void),
    font_from_str: unsafe extern "C" fn(*const c_char) -> *mut c_void,
    font_free: unsafe extern "C" fn(*mut c_void),
    unref: unsafe extern "C" fn(*mut c_void),
}

unsafe impl Send for ShellCairoFfi {}
unsafe impl Sync for ShellCairoFfi {}

static SHELL_CAIRO: OnceLock<Option<ShellCairoFfi>> = OnceLock::new();

fn shell_cairo() -> Option<&'static ShellCairoFfi> {
    SHELL_CAIRO
        .get_or_init(|| unsafe {
            let cairo = Library::new("libcairo.so.2").ok()?;
            let pango = Library::new("libpango-1.0.so.0").ok()?;
            let pc = Library::new("libpangocairo-1.0.so.0").ok()?;
            let gobj = Library::new("libgobject-2.0.so.0").ok()?;
            let ffi = ShellCairoFfi {
                surf_create: *cairo.get(b"cairo_image_surface_create\0").ok()?,
                surf_destroy: *cairo.get(b"cairo_surface_destroy\0").ok()?,
                surf_flush: *cairo.get(b"cairo_surface_flush\0").ok()?,
                get_data: *cairo.get(b"cairo_image_surface_get_data\0").ok()?,
                get_stride: *cairo.get(b"cairo_image_surface_get_stride\0").ok()?,
                cr_new: *cairo.get(b"cairo_create\0").ok()?,
                cr_destroy: *cairo.get(b"cairo_destroy\0").ok()?,
                set_rgba: *cairo.get(b"cairo_set_source_rgba\0").ok()?,
                set_lw: *cairo.get(b"cairo_set_line_width\0").ok()?,
                rect: *cairo.get(b"cairo_rectangle\0").ok()?,
                arc: *cairo.get(b"cairo_arc\0").ok()?,
                move_to: *cairo.get(b"cairo_move_to\0").ok()?,
                line_to: *cairo.get(b"cairo_line_to\0").ok()?,
                fill: *cairo.get(b"cairo_fill\0").ok()?,
                fill_preserve: *cairo.get(b"cairo_fill_preserve\0").ok()?,
                stroke: *cairo.get(b"cairo_stroke\0").ok()?,
                create_layout: *pc.get(b"pango_cairo_create_layout\0").ok()?,
                show_layout: *pc.get(b"pango_cairo_show_layout\0").ok()?,
                set_text: *pango.get(b"pango_layout_set_text\0").ok()?,
                set_width: *pango.get(b"pango_layout_set_width\0").ok()?,
                set_ellipsize: *pango.get(b"pango_layout_set_ellipsize\0").ok()?,
                set_single_para: *pango.get(b"pango_layout_set_single_paragraph_mode\0").ok()?,
                set_font: *pango.get(b"pango_layout_set_font_description\0").ok()?,
                font_from_str: *pango.get(b"pango_font_description_from_string\0").ok()?,
                font_free: *pango.get(b"pango_font_description_free\0").ok()?,
                unref: *gobj.get(b"g_object_unref\0").ok()?,
            };
            std::mem::forget(cairo);
            std::mem::forget(pango);
            std::mem::forget(pc);
            std::mem::forget(gobj);
            Some(ffi)
        })
        .as_ref()
}

unsafe fn draw_pango_text(
    f: &ShellCairoFfi,
    cr: *mut c_void,
    text: &str,
    font: &str,
    x: f64,
    y: f64,
    max_w: i32,
    rgba: (f64, f64, f64, f64),
) {
    let Ok(ct) = CString::new(text) else { return };
    let Ok(cf) = CString::new(font) else { return };
    let layout = (f.create_layout)(cr);
    let fdesc = (f.font_from_str)(cf.as_ptr());
    if !fdesc.is_null() {
        (f.set_font)(layout, fdesc);
    }
    (f.set_single_para)(layout, 1);
    if max_w > 0 {
        (f.set_width)(layout, max_w * 1024);
        (f.set_ellipsize)(layout, 3); // PANGO_ELLIPSIZE_END
    }
    (f.set_text)(layout, ct.as_ptr(), -1);
    (f.set_rgba)(cr, rgba.0, rgba.1, rgba.2, rgba.3);
    (f.move_to)(cr, x, y);
    (f.show_layout)(cr, layout);
    if !fdesc.is_null() {
        (f.font_free)(fdesc);
    }
    (f.unref)(layout);
}

/// Cached GPU buffers for the Superbar interactive overlay & 2-column Start Menu.
pub struct ShellUiCache {
    last_bar_sig: String,
    bar_buf: Option<MemoryRenderBuffer>,
    last_menu_hover: Option<usize>,
    menu_buf: Option<MemoryRenderBuffer>,
}

impl ShellUiCache {
    pub fn new() -> Self {
        Self {
            last_bar_sig: String::new(),
            bar_buf: None,
            last_menu_hover: None,
            menu_buf: None,
        }
    }

    /// Render/fetch the transparent overlay sitting on top of the FBO-blurred 50px Win7 Superbar:
    /// glossy window buttons (with Hot-Track hover highlight) + system tray + live clock!
    pub fn taskbar_overlay(
        &mut self,
        out_size: Size<i32, Logical>,
        slots: &[TaskbarSlot],
    ) -> Option<&MemoryRenderBuffer> {
        let f = shell_cairo()?;
        let (time_s, date_s, min_bucket) = format_local_clock();
        let mut sig = format!("{}x{}|{}", out_size.w, AERO_TASKBAR_H_PX, min_bucket);
        for s in slots {
            sig.push_str(&format!(
                "|{}:{}:{}:{}:{}",
                s.rect.loc.x, s.rect.size.w, s.active as u8, s.minimized as u8, s.hovered as u8
            ));
            sig.push_str(&s.title);
        }
        if sig == self.last_bar_sig && self.bar_buf.is_some() {
            return self.bar_buf.as_ref();
        }

        let w = out_size.w.max(320);
        let h = AERO_TASKBAR_H_PX;
        let pixels = unsafe {
            let surf = (f.surf_create)(0, w, h);
            if surf.is_null() {
                return None;
            }
            let cr = (f.cr_new)(surf);

            // 1. Taskbar application glass pills
            for slot in slots {
                let sx = slot.rect.loc.x as f64;
                let sy = 4.0;
                let sw = slot.rect.size.w as f64;
                let sh = (h - 8) as f64;

                (f.rect)(cr, sx, sy, sw, sh);
                if slot.active {
                    (f.set_rgba)(cr, 0.72, 0.88, 1.0, 0.44);
                } else if slot.hovered {
                    (f.set_rgba)(cr, 0.56, 0.80, 1.0, 0.36);
                } else if slot.minimized {
                    (f.set_rgba)(cr, 0.16, 0.28, 0.44, 0.28);
                } else {
                    (f.set_rgba)(cr, 0.34, 0.54, 0.76, 0.26);
                }
                (f.fill_preserve)(cr);
                (f.set_lw)(cr, 1.0);
                if slot.active || slot.hovered {
                    (f.set_rgba)(cr, 0.94, 0.98, 1.0, 0.78);
                } else {
                    (f.set_rgba)(cr, 0.80, 0.90, 1.0, 0.40);
                }
                (f.stroke)(cr);

                // Upper-half Win7 pill specular sheen
                (f.rect)(cr, sx + 1.0, sy + 1.0, (sw - 2.0).max(2.0), sh * 0.45);
                (f.set_rgba)(cr, 1.0, 1.0, 1.0, if slot.active { 0.20 } else { 0.11 });
                (f.fill)(cr);

                // Mini app badge dot
                let dot_col = if slot.title.contains("glxgears") {
                    (0.92, 0.30, 0.20, 0.95)
                } else if slot.title.contains("Extended") {
                    (0.22, 0.66, 0.98, 0.95)
                } else if slot.title.contains("PotPlayer") {
                    (0.96, 0.74, 0.16, 0.95)
                } else {
                    (0.95, 0.80, 0.30, 0.95)
                };
                (f.arc)(cr, sx + 16.0, sy + sh * 0.5, 6.5, 0.0, 2.0 * std::f64::consts::PI);
                (f.set_rgba)(cr, dot_col.0, dot_col.1, dot_col.2, dot_col.3);
                (f.fill)(cr);

                // Crisp white text with subtle dark shadow for readability over glass
                let text_x = sx + 28.0;
                let text_w = (sw as i32 - 36).max(32);
                draw_pango_text(
                    f,
                    cr,
                    &slot.title,
                    "Segoe UI, Noto Sans CJK SC, Sans 9.2",
                    text_x + 1.0,
                    sy + 12.0,
                    text_w,
                    (0.0, 0.04, 0.10, 0.75),
                );
                draw_pango_text(
                    f,
                    cr,
                    &slot.title,
                    "Segoe UI, Noto Sans CJK SC, Sans 9.2",
                    text_x,
                    sy + 11.0,
                    text_w,
                    (0.98, 0.99, 1.0, if slot.minimized { 0.78 } else { 0.98 }),
                );
            }

            // 2. Right System Tray Icons + Win7 2-Line Clock (`HH:MM` / `YYYY/MM/DD`)
            let clock_x = (w - 114).max(160) as f64;
            // Subtle tray speaker & network glyph indicators
            (f.set_rgba)(cr, 0.92, 0.97, 1.0, 0.85);
            (f.set_lw)(cr, 1.5);
            let net_x = clock_x - 32.0;
            for bar in 0..4 {
                let bh = 4.0 + (bar as f64) * 3.0;
                (f.rect)(cr, net_x + (bar as f64) * 4.2, 31.0 - bh, 2.6, bh);
                (f.fill)(cr);
            }
            draw_pango_text(
                f,
                cr,
                &time_s,
                "Segoe UI, Sans 9.5",
                clock_x + 18.0,
                7.5,
                84,
                (0.98, 0.99, 1.0, 0.96),
            );
            draw_pango_text(
                f,
                cr,
                &date_s,
                "Segoe UI, Sans 8.8",
                clock_x + 2.0,
                26.0,
                94,
                (0.92, 0.96, 1.0, 0.92),
            );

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
            (f.cr_destroy)(cr);
            (f.surf_destroy)(surf);
            out
        };

        self.last_bar_sig = sig;
        self.bar_buf = Some(MemoryRenderBuffer::from_slice(
            &pixels,
            Fourcc::Argb8888,
            Size::from((w, h)),
            1,
            Transform::Normal,
            None,
        ));
        self.bar_buf.as_ref()
    }

    /// Render/fetch the 2-column Win7 Start Menu content overlay (composited over the live FBO glass shell).
    pub fn start_menu_overlay(&mut self, hovered_item: Option<usize>) -> Option<&MemoryRenderBuffer> {
        let f = shell_cairo()?;
        if self.last_menu_hover == hovered_item && self.menu_buf.is_some() {
            return self.menu_buf.as_ref();
        }

        let w = START_MENU_W;
        let h = START_MENU_H;
        let pixels = unsafe {
            let surf = (f.surf_create)(0, w, h);
            if surf.is_null() {
                return None;
            }
            let cr = (f.cr_new)(surf);

            // 1. Left Crisp White Programs Column (`x = 10..264, y = 12..486`)
            (f.rect)(cr, 10.0, 12.0, 254.0, 474.0);
            (f.set_rgba)(cr, 0.99, 0.995, 1.0, 0.97);
            (f.fill_preserve)(cr);
            (f.set_rgba)(cr, 0.48, 0.60, 0.74, 0.72);
            (f.set_lw)(cr, 1.0);
            (f.stroke)(cr);

            for (i, item) in START_MENU_ITEMS.iter().enumerate() {
                let ry = 16.0 + (i as f64) * 52.0;
                if hovered_item == Some(i) {
                    (f.rect)(cr, 14.0, ry, 246.0, 48.0);
                    (f.set_rgba)(cr, 0.82, 0.92, 1.0, 0.94);
                    (f.fill_preserve)(cr);
                    (f.set_rgba)(cr, 0.44, 0.70, 0.96, 0.92);
                    (f.set_lw)(cr, 1.0);
                    (f.stroke)(cr);
                }

                // Glossy app icon square
                (f.rect)(cr, 22.0, ry + 8.0, 32.0, 32.0);
                (f.set_rgba)(cr, item.accent_rgb.0, item.accent_rgb.1, item.accent_rgb.2, 0.95);
                (f.fill_preserve)(cr);
                (f.set_rgba)(cr, 1.0, 1.0, 1.0, 0.60);
                (f.set_lw)(cr, 1.0);
                (f.stroke)(cr);

                draw_pango_text(
                    f,
                    cr,
                    item.label,
                    "Segoe UI, Noto Sans CJK SC, Sans 10",
                    64.0,
                    ry + 7.0,
                    190,
                    (0.06, 0.12, 0.20, 0.98),
                );
                draw_pango_text(
                    f,
                    cr,
                    item.subtitle,
                    "Segoe UI, Noto Sans CJK SC, Sans 8.2",
                    64.0,
                    ry + 27.0,
                    190,
                    (0.36, 0.44, 0.54, 0.92),
                );
            }

            // Bottom Win7 Search Box (`x = 12..262, y = 498..532`)
            (f.rect)(cr, 12.0, 498.0, 250.0, 34.0);
            (f.set_rgba)(cr, 1.0, 1.0, 1.0, 0.96);
            (f.fill_preserve)(cr);
            (f.set_rgba)(cr, 0.35, 0.50, 0.68, 0.85);
            (f.set_lw)(cr, 1.2);
            (f.stroke)(cr);
            draw_pango_text(
                f,
                cr,
                "搜索程序和文件...",
                "Segoe UI, Noto Sans CJK SC, Sans Italic 9.5",
                22.0,
                506.0,
                220,
                (0.40, 0.48, 0.56, 0.90),
            );

            // 2. Right Translucent Places Column (floats directly over FBO frosted glass!)
            // Win7 Crystal User Avatar tile
            (f.rect)(cr, 314.0, 18.0, 68.0, 68.0);
            (f.set_rgba)(cr, 0.20, 0.52, 0.84, 0.88);
            (f.fill_preserve)(cr);
            (f.set_rgba)(cr, 0.94, 0.98, 1.0, 0.92);
            (f.set_lw)(cr, 2.2);
            (f.stroke)(cr);
            // Stylized user silhouette inside avatar
            (f.arc)(cr, 348.0, 42.0, 11.0, 0.0, 2.0 * std::f64::consts::PI);
            (f.set_rgba)(cr, 0.96, 0.99, 1.0, 0.95);
            (f.fill)(cr);
            (f.arc)(cr, 348.0, 76.0, 20.0, std::f64::consts::PI, 2.0 * std::f64::consts::PI);
            (f.fill)(cr);

            let places = [
                "主文件夹 (d)",
                "文档",
                "图片",
                "音乐",
                "计算机",
                "控制面板",
                "设备和打印机",
                "Aero7 DWM (PoC-2)",
            ];
            for (i, label) in places.iter().enumerate() {
                let py = 104.0 + (i as f64) * 38.0;
                draw_pango_text(
                    f,
                    cr,
                    label,
                    "Segoe UI, Noto Sans CJK SC, Sans 9.8",
                    282.0 + 1.0,
                    py + 1.0,
                    142,
                    (0.0, 0.04, 0.10, 0.72),
                );
                draw_pango_text(
                    f,
                    cr,
                    label,
                    "Segoe UI, Noto Sans CJK SC, Sans 9.8",
                    282.0,
                    py,
                    142,
                    (0.96, 0.98, 1.0, 0.96),
                );
            }

            // Bottom-right glossy Win7 Shutdown / Exit button
            (f.rect)(cr, 280.0, 498.0, 142.0, 34.0);
            (f.set_rgba)(cr, 0.18, 0.36, 0.58, 0.78);
            (f.fill_preserve)(cr);
            (f.set_rgba)(cr, 0.88, 0.95, 1.0, 0.84);
            (f.set_lw)(cr, 1.1);
            (f.stroke)(cr);
            draw_pango_text(
                f,
                cr,
                "关机 / 退出  ▸",
                "Segoe UI, Noto Sans CJK SC, Sans 9.5",
                296.0,
                506.0,
                120,
                (0.98, 0.99, 1.0, 0.98),
            );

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
            (f.cr_destroy)(cr);
            (f.surf_destroy)(surf);
            out
        };

        self.last_menu_hover = hovered_item;
        self.menu_buf = Some(MemoryRenderBuffer::from_slice(
            &pixels,
            Fourcc::Argb8888,
            Size::from((w, h)),
            1,
            Transform::Normal,
            None,
        ));
        self.menu_buf.as_ref()
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn test_taskbar_and_start_menu_hit_testing() {
        let out = Size::from((2560, 1440));
        let wins = vec![
            (AeroWindowKey::X11(1), "glxgears".to_string(), false, false),
            (AeroWindowKey::X11(2), "Aero7 Explorer".to_string(), true, false),
        ];
        let slots = compute_taskbar_slots(out, &wins, Point::from((0.0, 0.0)));
        assert_eq!(slots.len(), 2);

        assert_eq!(
            hit_test_taskbar(Point::from((24.0, 1415.0)), out, &slots),
            Some(TaskbarHit::StartOrb)
        );
        assert_eq!(
            hit_test_taskbar(Point::from((2552.0, 1415.0)), out, &slots),
            Some(TaskbarHit::ShowDesktop)
        );
        assert_eq!(
            hit_test_taskbar(Point::from((100.0, 1415.0)), out, &slots),
            Some(TaskbarHit::WindowSlot(AeroWindowKey::X11(1)))
        );

        let mr = start_menu_rect(out);
        assert_eq!(
            hit_test_start_menu(Point::from(((mr.loc.x + 80) as f64, (mr.loc.y + 30) as f64)), out),
            StartMenuHit::LaunchIndex(0)
        );
        assert_eq!(
            hit_test_start_menu(Point::from(((mr.loc.x + 340) as f64, (mr.loc.y + 512) as f64)), out),
            StartMenuHit::ShutdownExit
        );
    }
}
