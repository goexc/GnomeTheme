//! Scheme I Interactive Win7 Superbar, 2-Column 5-Language Start Menu & Context Menu Overlay.
//!
//! Renders razor-sharp UTF-8 (5 languages: en/zh-CN/zh-TW/ja/ko) overlays via dynamic
//! `OnceLock`-resident `libcairo.so.2` + `libpangocairo-1.0.so.0` directly atop the compositor's
//! shared 22 MiB Dual-Kawase FBO frosted glass panels (ADR-0004 L15 & L16).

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

use crate::{
    config::AERO_TASKBAR_H_PX,
    shell::{
        desktop::{CTX_MENU_W, CTX_PAD_Y, CTX_ROW_H, DESKTOP_CTX_ITEMS, DesktopContextMenu},
        i18n::{Lang, t},
        settings::{resolve_bin_command, user_home_dir},
    },
    wm::AeroWindowKey,
};

/// Fixed 2-column Win7 Start Menu shell geometry anchored above the bottom-left Start Orb.
pub const START_MENU_W: i32 = 436;
pub const START_MENU_H: i32 = 548;

/// A single clickable launcher entry inside the Win7 Start Menu left column.
#[derive(Debug, Clone)]
pub struct StartMenuItemSpec {
    pub label_key: &'static str,
    pub subtitle_key: &'static str,
    pub accent_rgb: (f64, f64, f64),
    pub bin_name: &'static str,
    pub extra_args: &'static [&'static str],
}

impl StartMenuItemSpec {
    pub fn resolved_argv(&self) -> Vec<String> {
        let mut argv = vec![resolve_bin_command(self.bin_name)];
        for a in self.extra_args {
            argv.push((*a).to_string());
        }
        argv
    }
}

pub const START_MENU_ITEMS: &[StartMenuItemSpec] = &[
    StartMenuItemSpec {
        label_key: "start.item.explorer",
        subtitle_key: "start.item.explorer_sub",
        accent_rgb: (0.92, 0.72, 0.22),
        bin_name: "aero7-explorer",
        extra_args: &[],
    },
    StartMenuItemSpec {
        label_key: "start.item.controlpanel",
        subtitle_key: "start.item.controlpanel_sub",
        accent_rgb: (0.16, 0.56, 0.84),
        bin_name: "aero7-control-panel",
        extra_args: &[],
    },
    StartMenuItemSpec {
        label_key: "start.item.terminal",
        subtitle_key: "start.item.terminal_sub",
        accent_rgb: (0.16, 0.22, 0.30),
        bin_name: "ptyxis",
        extra_args: &["--standalone"],
    },
    StartMenuItemSpec {
        label_key: "start.item.notepad",
        subtitle_key: "start.item.notepad_sub",
        accent_rgb: (0.28, 0.62, 0.88),
        bin_name: "aero7-notepad",
        extra_args: &[],
    },
    StartMenuItemSpec {
        label_key: "start.item.calc",
        subtitle_key: "start.item.calc_sub",
        accent_rgb: (0.22, 0.50, 0.78),
        bin_name: "aero7-calc",
        extra_args: &[],
    },
    StartMenuItemSpec {
        label_key: "start.item.taskmgr",
        subtitle_key: "start.item.taskmgr_sub",
        accent_rgb: (0.20, 0.64, 0.34),
        bin_name: "aero7-taskmgr",
        extra_args: &[],
    },
    StartMenuItemSpec {
        label_key: "start.item.potplayer",
        subtitle_key: "start.item.potplayer_sub",
        accent_rgb: (0.94, 0.68, 0.14),
        bin_name: "potplayer-linux",
        extra_args: &[],
    },
    StartMenuItemSpec {
        label_key: "start.item.dwm_demo",
        subtitle_key: "start.item.dwm_demo_sub",
        accent_rgb: (0.16, 0.48, 0.86),
        bin_name: "aero7-dwm-demo",
        extra_args: &[],
    },
];

pub const START_MENU_PLACES: &[&str] = &[
    "place.home",
    "place.documents",
    "place.pictures",
    "place.music",
    "place.computer",
    "place.controlpanel",
    "place.devices",
    "place.about_dwm",
];

pub fn resolve_place_command(place_idx: usize) -> Option<Vec<String>> {
    let explorer = resolve_bin_command("aero7-explorer");
    let cp = resolve_bin_command("aero7-control-panel");
    let home = user_home_dir();
    match place_idx {
        0 => Some(vec![explorer, home.to_string_lossy().into_owned()]),
        1 => Some(vec![explorer, home.join("Documents").to_string_lossy().into_owned()]),
        2 => Some(vec![explorer, home.join("Pictures").to_string_lossy().into_owned()]),
        3 => Some(vec![explorer, home.join("Music").to_string_lossy().into_owned()]),
        4 => Some(vec![explorer, "/".into()]),
        5 => Some(vec![cp]),
        6 => Some(vec![cp, "--page".into(), "hardware".into()]),
        _ => None,
    }
}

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
    PlaceIndex(usize),
    ShutdownExit,
    InsideMenu,
    Outside,
}

pub fn start_menu_rect(out_size: Size<i32, Logical>) -> Rectangle<i32, Logical> {
    let y = (out_size.h - AERO_TASKBAR_H_PX - START_MENU_H).max(16);
    Rectangle::new(Point::from((2, y)), Size::from((START_MENU_W, START_MENU_H)))
}

pub fn compute_taskbar_slots(
    out_size: Size<i32, Logical>,
    windows: &[(AeroWindowKey, String, bool, bool)],
    pointer: Point<f64, Logical>,
) -> Vec<TaskbarSlot> {
    let bar_y = (out_size.h - AERO_TASKBAR_H_PX).max(0);
    let start_x = 66;
    let right_reserved = 160;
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
    if pt.y < bar_y || pt.y > out_size.h as f64 {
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
    let r = start_menu_rect(out_size);
    let p = Point::from((pt.x.floor() as i32, pt.y.floor() as i32));
    if !r.contains(p) {
        return StartMenuHit::Outside;
    }
    let lx = p.x - r.loc.x;
    let ly = p.y - r.loc.y;

    if (12..=262).contains(&lx) && (12..=484).contains(&ly) {
        let row_h = 56;
        let idx = ((ly - 12) / row_h) as usize;
        if idx < START_MENU_ITEMS.len() {
            return StartMenuHit::LaunchIndex(idx);
        }
    }
    if (274..=426).contains(&lx) && (100..=404).contains(&ly) {
        let idx = ((ly - 100) / 38) as usize;
        if idx < START_MENU_PLACES.len() {
            return StartMenuHit::PlaceIndex(idx);
        }
    }
    if (276..=424).contains(&lx) && (496..=534).contains(&ly) {
        return StartMenuHit::ShutdownExit;
    }
    StartMenuHit::InsideMenu
}

/// Format current local wall-clock time as `("HH:MM", "YYYY/MM/DD")`.
pub fn format_clock_lines() -> (String, String, u64) {
    let secs = SystemTime::now()
        .duration_since(UNIX_EPOCH)
        .map(|d| d.as_secs())
        .unwrap_or(0);
    let minute_key = secs / 60;

    #[repr(C)]
    struct LibcTm {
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
        fn localtime_r(timep: *const i64, result: *mut LibcTm) -> *mut LibcTm;
    }
    let t = secs as i64;
    let mut tm = LibcTm {
        tm_sec: 0,
        tm_min: 0,
        tm_hour: 0,
        tm_mday: 1,
        tm_mon: 0,
        tm_year: 126,
        tm_wday: 0,
        tm_yday: 0,
        tm_isdst: 0,
        tm_gmtoff: 0,
        tm_zone: std::ptr::null(),
    };
    unsafe {
        if !localtime_r(&t, &mut tm).is_null() {
            let line1 = format!("{:02}:{:02}", tm.tm_hour, tm.tm_min);
            let line2 = format!("{:04}/{:02}/{:02}", tm.tm_year + 1900, tm.tm_mon + 1, tm.tm_mday);
            return (line1, line2, minute_key);
        }
    }
    let hh = (secs / 3600) % 24;
    let mm = (secs / 60) % 60;
    (format!("{hh:02}:{mm:02}"), "2026/12/16".to_string(), minute_key)
}

pub fn current_clock_minute() -> u64 {
    SystemTime::now()
        .duration_since(UNIX_EPOCH)
        .map(|d| d.as_secs() / 60)
        .unwrap_or(0)
}

// ============================================================================
// Dynamic OnceLock Cairo/Pango Shell Overlay Renderer (Zero -devel linking)
// ============================================================================

struct ShellCairoFns {
    surf_create: unsafe extern "C" fn(c_int, c_int, c_int) -> *mut c_void,
    surf_flush: unsafe extern "C" fn(*mut c_void),
    get_data: unsafe extern "C" fn(*mut c_void) -> *const c_uchar,
    get_stride: unsafe extern "C" fn(*mut c_void) -> c_int,
    surf_destroy: unsafe extern "C" fn(*mut c_void),
    cr_create: unsafe extern "C" fn(*mut c_void) -> *mut c_void,
    cr_destroy: unsafe extern "C" fn(*mut c_void),
    set_rgba: unsafe extern "C" fn(*mut c_void, c_double, c_double, c_double, c_double),
    set_lw: unsafe extern "C" fn(*mut c_void, c_double),
    rect: unsafe extern "C" fn(*mut c_void, c_double, c_double, c_double, c_double),
    arc: unsafe extern "C" fn(*mut c_void, c_double, c_double, c_double, c_double, c_double),
    fill: unsafe extern "C" fn(*mut c_void),
    fill_preserve: unsafe extern "C" fn(*mut c_void),
    stroke: unsafe extern "C" fn(*mut c_void),
    move_to: unsafe extern "C" fn(*mut c_void, c_double, c_double),
    pc_create_layout: unsafe extern "C" fn(*mut c_void) -> *mut c_void,
    pc_show_layout: unsafe extern "C" fn(*mut c_void, *mut c_void),
    pango_set_text: unsafe extern "C" fn(*mut c_void, *const c_char, c_int),
    pango_set_width: unsafe extern "C" fn(*mut c_void, c_int),
    pango_set_ellipsize: unsafe extern "C" fn(*mut c_void, c_int),
    pango_desc_from_str: unsafe extern "C" fn(*const c_char) -> *mut c_void,
    pango_desc_free: unsafe extern "C" fn(*mut c_void),
    pango_set_desc: unsafe extern "C" fn(*mut c_void, *const c_void),
    g_object_unref: unsafe extern "C" fn(*mut c_void),
}

unsafe impl Send for ShellCairoFns {}
unsafe impl Sync for ShellCairoFns {}

static SHELL_CAIRO: OnceLock<Option<ShellCairoFns>> = OnceLock::new();

fn cairo_fns() -> Option<&'static ShellCairoFns> {
    SHELL_CAIRO
        .get_or_init(|| unsafe {
            let c = Library::new("libcairo.so.2").ok()?;
            let pc = Library::new("libpangocairo-1.0.so.0").ok()?;
            let p = Library::new("libpango-1.0.so.0").ok()?;
            let g = Library::new("libgobject-2.0.so.0").ok()?;
            let fns = ShellCairoFns {
                surf_create: *c.get(b"cairo_image_surface_create\0").ok()?,
                surf_flush: *c.get(b"cairo_surface_flush\0").ok()?,
                get_data: *c.get(b"cairo_image_surface_get_data\0").ok()?,
                get_stride: *c.get(b"cairo_image_surface_get_stride\0").ok()?,
                surf_destroy: *c.get(b"cairo_surface_destroy\0").ok()?,
                cr_create: *c.get(b"cairo_create\0").ok()?,
                cr_destroy: *c.get(b"cairo_destroy\0").ok()?,
                set_rgba: *c.get(b"cairo_set_source_rgba\0").ok()?,
                set_lw: *c.get(b"cairo_set_line_width\0").ok()?,
                rect: *c.get(b"cairo_rectangle\0").ok()?,
                arc: *c.get(b"cairo_arc\0").ok()?,
                fill: *c.get(b"cairo_fill\0").ok()?,
                fill_preserve: *c.get(b"cairo_fill_preserve\0").ok()?,
                stroke: *c.get(b"cairo_stroke\0").ok()?,
                move_to: *c.get(b"cairo_move_to\0").ok()?,
                pc_create_layout: *pc.get(b"pango_cairo_create_layout\0").ok()?,
                pc_show_layout: *pc.get(b"pango_cairo_show_layout\0").ok()?,
                pango_set_text: *p.get(b"pango_layout_set_text\0").ok()?,
                pango_set_width: *p.get(b"pango_layout_set_width\0").ok()?,
                pango_set_ellipsize: *p.get(b"pango_layout_set_ellipsize\0").ok()?,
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

unsafe fn draw_pango_text(
    f: &ShellCairoFns,
    cr: *mut c_void,
    text: &str,
    font_str: &str,
    x: f64,
    y: f64,
    max_w_px: i32,
    rgba: (f64, f64, f64, f64),
) {
    let Ok(c_txt) = CString::new(text) else { return };
    let Ok(c_font) = CString::new(font_str) else { return };
    let layout = (f.pc_create_layout)(cr);
    let desc = (f.pango_desc_from_str)(c_font.as_ptr());
    (f.pango_set_desc)(layout, desc);
    (f.pango_set_width)(layout, max_w_px.max(24) * 1024);
    (f.pango_set_ellipsize)(layout, 3);
    (f.pango_set_text)(layout, c_txt.as_ptr(), -1);
    (f.move_to)(cr, x, y);
    (f.set_rgba)(cr, rgba.0, rgba.1, rgba.2, rgba.3);
    (f.pc_show_layout)(cr, layout);
    (f.pango_desc_free)(desc);
    (f.g_object_unref)(layout);
}

unsafe fn read_cairo_argb_buffer(f: &ShellCairoFns, surf: *mut c_void, w: i32, h: i32) -> Vec<u8> {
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

/// Cached ARGB8888 overlays for the Superbar, Start Menu, and Desktop Context Menu.
pub struct ShellUiCache {
    last_bar_sig: String,
    bar_buf: Option<MemoryRenderBuffer>,
    last_menu_key: Option<(Option<usize>, Option<usize>, Lang)>,
    menu_buf: Option<MemoryRenderBuffer>,
    last_ctx_key: Option<(Option<usize>, Lang)>,
    ctx_buf: Option<MemoryRenderBuffer>,
}

impl ShellUiCache {
    pub fn new() -> Self {
        Self {
            last_bar_sig: String::new(),
            bar_buf: None,
            last_menu_key: None,
            menu_buf: None,
            last_ctx_key: None,
            ctx_buf: None,
        }
    }

    pub fn taskbar_overlay(
        &mut self,
        out_size: Size<i32, Logical>,
        slots: &[TaskbarSlot],
    ) -> Option<&MemoryRenderBuffer> {
        let (t_line, d_line, min_key) = format_clock_lines();
        let mut sig = format!("{}x{}|{}|", out_size.w, out_size.h, min_key);
        for s in slots {
            sig.push_str(&format!(
                "{}:{}:{}:{}:{}|",
                s.rect.loc.x, s.rect.size.w, s.active as u8, s.hovered as u8, s.title
            ));
        }
        if sig == self.last_bar_sig && self.bar_buf.is_some() {
            return self.bar_buf.as_ref();
        }

        let f = cairo_fns()?;
        let w = out_size.w.max(320);
        let h = AERO_TASKBAR_H_PX;
        let bar_y = (out_size.h - AERO_TASKBAR_H_PX).max(0);

        let pixels = unsafe {
            let surf = (f.surf_create)(0, w, h);
            if surf.is_null() {
                return None;
            }
            let cr = (f.cr_create)(surf);

            for s in slots {
                let bx = s.rect.loc.x as f64;
                let by = (s.rect.loc.y - bar_y).max(3) as f64;
                let bw = s.rect.size.w as f64;
                let bh = s.rect.size.h as f64;

                let (fill_r, fill_g, fill_b, fill_a) = if s.active {
                    (0.76, 0.90, 1.0, 0.44)
                } else if s.hovered {
                    (0.68, 0.86, 1.0, 0.34)
                } else if s.minimized {
                    (0.32, 0.44, 0.58, 0.16)
                } else {
                    (0.55, 0.72, 0.88, 0.22)
                };

                (f.rect)(cr, bx, by, bw, bh);
                (f.set_rgba)(cr, fill_r, fill_g, fill_b, fill_a);
                (f.fill_preserve)(cr);
                (f.set_rgba)(cr, 0.92, 0.97, 1.0, if s.active { 0.80 } else { 0.48 });
                (f.set_lw)(cr, 1.1);
                (f.stroke)(cr);

                (f.rect)(cr, bx + 1.5, by + 1.5, bw - 3.0, bh * 0.42);
                (f.set_rgba)(cr, 1.0, 1.0, 1.0, if s.active { 0.24 } else { 0.12 });
                (f.fill)(cr);

                (f.arc)(cr, bx + 15.0, by + bh * 0.5, 5.5, 0.0, 2.0 * std::f64::consts::PI);
                if s.active {
                    (f.set_rgba)(cr, 0.32, 0.82, 1.0, 0.96);
                } else {
                    (f.set_rgba)(cr, 0.86, 0.93, 1.0, 0.80);
                }
                (f.fill)(cr);

                draw_pango_text(
                    f,
                    cr,
                    &s.title,
                    "Segoe UI, Microsoft YaHei, Noto Sans CJK SC, Sans 9.5",
                    bx + 27.0,
                    by + 11.5,
                    (s.rect.size.w - 34).max(32),
                    (0.0, 0.04, 0.10, 0.72),
                );
                draw_pango_text(
                    f,
                    cr,
                    &s.title,
                    "Segoe UI, Microsoft YaHei, Noto Sans CJK SC, Sans 9.5",
                    bx + 26.0,
                    by + 10.5,
                    (s.rect.size.w - 34).max(32),
                    (0.98, 0.99, 1.0, 0.98),
                );
            }

            let tray_x = (w - 150).max(80) as f64;
            for i in 0..4 {
                let bh = 4.0 + (i as f64) * 3.0;
                (f.rect)(cr, tray_x + (i as f64) * 4.5, 31.0 - bh, 3.0, bh);
                (f.set_rgba)(cr, 0.94, 0.98, 1.0, 0.88);
                (f.fill)(cr);
            }
            (f.arc)(cr, tray_x + 28.0, 25.0, 4.5, 0.0, 2.0 * std::f64::consts::PI);
            (f.set_rgba)(cr, 0.92, 0.97, 1.0, 0.88);
            (f.fill)(cr);

            let clock_x = (w - 104).max(120) as f64;
            draw_pango_text(f, cr, &t_line, "Segoe UI, Sans 9.5", clock_x + 17.0, 8.0, 82, (0.0, 0.0, 0.0, 0.72));
            draw_pango_text(f, cr, &t_line, "Segoe UI, Sans 9.5", clock_x + 16.0, 7.0, 82, (0.98, 0.99, 1.0, 0.98));
            draw_pango_text(f, cr, &d_line, "Segoe UI, Sans 8.8", clock_x + 3.0, 26.0, 88, (0.0, 0.0, 0.0, 0.72));
            draw_pango_text(f, cr, &d_line, "Segoe UI, Sans 8.8", clock_x + 2.0, 25.0, 88, (0.94, 0.97, 1.0, 0.95));

            let out = read_cairo_argb_buffer(f, surf, w, h);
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

    pub fn start_menu_overlay(
        &mut self,
        hovered_item: Option<usize>,
        hovered_place: Option<usize>,
        lang: Lang,
    ) -> Option<&MemoryRenderBuffer> {
        let key = (hovered_item, hovered_place, lang);
        if self.last_menu_key == Some(key) && self.menu_buf.is_some() {
            return self.menu_buf.as_ref();
        }
        let f = cairo_fns()?;
        let w = START_MENU_W;
        let h = START_MENU_H;

        let pixels = unsafe {
            let surf = (f.surf_create)(0, w, h);
            if surf.is_null() {
                return None;
            }
            let cr = (f.cr_create)(surf);

            // 1. Left White Win7 Programs Card
            (f.rect)(cr, 12.0, 12.0, 250.0, 474.0);
            (f.set_rgba)(cr, 0.985, 0.992, 1.0, 0.965);
            (f.fill_preserve)(cr);
            (f.set_rgba)(cr, 0.42, 0.56, 0.72, 0.75);
            (f.set_lw)(cr, 1.0);
            (f.stroke)(cr);

            for (idx, item) in START_MENU_ITEMS.iter().enumerate() {
                let ry = 18.0 + (idx as f64) * 56.0;
                if hovered_item == Some(idx) {
                    (f.rect)(cr, 16.0, ry, 242.0, 50.0);
                    (f.set_rgba)(cr, 0.78, 0.90, 1.0, 0.85);
                    (f.fill_preserve)(cr);
                    (f.set_rgba)(cr, 0.44, 0.72, 0.96, 0.95);
                    (f.set_lw)(cr, 1.0);
                    (f.stroke)(cr);
                }

                (f.rect)(cr, 24.0, ry + 8.0, 32.0, 32.0);
                (f.set_rgba)(cr, item.accent_rgb.0, item.accent_rgb.1, item.accent_rgb.2, 0.95);
                (f.fill_preserve)(cr);
                (f.set_rgba)(cr, 1.0, 1.0, 1.0, 0.72);
                (f.set_lw)(cr, 1.0);
                (f.stroke)(cr);

                draw_pango_text(
                    f,
                    cr,
                    t(lang, item.label_key),
                    "Segoe UI, Microsoft YaHei, Noto Sans CJK SC, Sans Bold 9.6",
                    64.0,
                    ry + 7.0,
                    190,
                    (0.06, 0.12, 0.20, 0.98),
                );
                draw_pango_text(
                    f,
                    cr,
                    t(lang, item.subtitle_key),
                    "Segoe UI, Microsoft YaHei, Noto Sans CJK SC, Sans 8.2",
                    64.0,
                    ry + 27.0,
                    190,
                    (0.36, 0.44, 0.54, 0.92),
                );
            }

            // Bottom Win7 Search Box
            (f.rect)(cr, 12.0, 498.0, 250.0, 34.0);
            (f.set_rgba)(cr, 1.0, 1.0, 1.0, 0.96);
            (f.fill_preserve)(cr);
            (f.set_rgba)(cr, 0.35, 0.50, 0.68, 0.85);
            (f.set_lw)(cr, 1.2);
            (f.stroke)(cr);
            draw_pango_text(
                f,
                cr,
                t(lang, "start.search_placeholder"),
                "Segoe UI, Microsoft YaHei, Noto Sans CJK SC, Sans Italic 9.5",
                22.0,
                506.0,
                220,
                (0.40, 0.48, 0.56, 0.90),
            );

            // 2. Right Translucent Places Column
            (f.rect)(cr, 314.0, 18.0, 68.0, 68.0);
            (f.set_rgba)(cr, 0.20, 0.52, 0.84, 0.88);
            (f.fill_preserve)(cr);
            (f.set_rgba)(cr, 0.94, 0.98, 1.0, 0.92);
            (f.set_lw)(cr, 2.2);
            (f.stroke)(cr);
            (f.arc)(cr, 348.0, 42.0, 11.0, 0.0, 2.0 * std::f64::consts::PI);
            (f.set_rgba)(cr, 0.96, 0.99, 1.0, 0.95);
            (f.fill)(cr);
            (f.arc)(cr, 348.0, 76.0, 20.0, std::f64::consts::PI, 2.0 * std::f64::consts::PI);
            (f.fill)(cr);

            for (i, place_key) in START_MENU_PLACES.iter().enumerate() {
                let py = 104.0 + (i as f64) * 38.0;
                if hovered_place == Some(i) {
                    (f.rect)(cr, 274.0, py - 5.0, 150.0, 32.0);
                    (f.set_rgba)(cr, 0.72, 0.88, 1.0, 0.34);
                    (f.fill_preserve)(cr);
                    (f.set_rgba)(cr, 0.90, 0.96, 1.0, 0.70);
                    (f.set_lw)(cr, 1.0);
                    (f.stroke)(cr);
                }
                let label = t(lang, place_key);
                draw_pango_text(
                    f,
                    cr,
                    label,
                    "Segoe UI, Microsoft YaHei, Noto Sans CJK SC, Sans 9.6",
                    283.0,
                    py + 1.0,
                    142,
                    (0.0, 0.04, 0.10, 0.72),
                );
                draw_pango_text(
                    f,
                    cr,
                    label,
                    "Segoe UI, Microsoft YaHei, Noto Sans CJK SC, Sans 9.6",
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
                t(lang, "start.shutdown_exit"),
                "Segoe UI, Microsoft YaHei, Noto Sans CJK SC, Sans 9.5",
                292.0,
                506.0,
                126,
                (0.98, 0.99, 1.0, 0.98),
            );

            let out = read_cairo_argb_buffer(f, surf, w, h);
            (f.cr_destroy)(cr);
            (f.surf_destroy)(surf);
            out
        };

        self.last_menu_key = Some(key);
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

    pub fn desktop_context_menu_overlay(
        &mut self,
        menu: &DesktopContextMenu,
        lang: Lang,
    ) -> Option<&MemoryRenderBuffer> {
        let key = (menu.hovered_idx, lang);
        if self.last_ctx_key == Some(key) && self.ctx_buf.is_some() {
            return self.ctx_buf.as_ref();
        }
        let f = cairo_fns()?;
        let w = CTX_MENU_W;
        let h = DesktopContextMenu::height();

        let pixels = unsafe {
            let surf = (f.surf_create)(0, w, h);
            if surf.is_null() {
                return None;
            }
            let cr = (f.cr_create)(surf);

            // Classic Win32 light-silver menu surface with gutter separator
            (f.rect)(cr, 0.5, 0.5, w as f64 - 1.0, h as f64 - 1.0);
            (f.set_rgba)(cr, 0.95, 0.95, 0.95, 0.98);
            (f.fill_preserve)(cr);
            (f.set_rgba)(cr, 0.58, 0.58, 0.58, 0.96);
            (f.set_lw)(cr, 1.0);
            (f.stroke)(cr);

            // Left Win32 icon gutter line at x = 28
            (f.rect)(cr, 28.0, 2.0, 1.0, h as f64 - 4.0);
            (f.set_rgba)(cr, 0.84, 0.84, 0.84, 0.92);
            (f.fill)(cr);

            for (idx, (_, label_key)) in DESKTOP_CTX_ITEMS.iter().enumerate() {
                let ry = (CTX_PAD_Y + (idx as i32) * CTX_ROW_H) as f64;
                if menu.hovered_idx == Some(idx) {
                    (f.rect)(cr, 3.0, ry + 1.0, w as f64 - 6.0, CTX_ROW_H as f64 - 2.0);
                    (f.set_rgba)(cr, 0.78, 0.90, 1.0, 0.88);
                    (f.fill_preserve)(cr);
                    (f.set_rgba)(cr, 0.45, 0.72, 0.96, 0.95);
                    (f.set_lw)(cr, 1.0);
                    (f.stroke)(cr);
                }
                draw_pango_text(
                    f,
                    cr,
                    t(lang, label_key),
                    "Segoe UI, Microsoft YaHei, Noto Sans CJK SC, Sans 9.2",
                    36.0,
                    ry + 6.0,
                    w - 44,
                    (0.08, 0.10, 0.14, 0.98),
                );
            }

            let out = read_cairo_argb_buffer(f, surf, w, h);
            (f.cr_destroy)(cr);
            (f.surf_destroy)(surf);
            out
        };

        self.last_ctx_key = Some(key);
        self.ctx_buf = Some(MemoryRenderBuffer::from_slice(
            &pixels,
            Fourcc::Argb8888,
            Size::from((w, h)),
            1,
            Transform::Normal,
            None,
        ));
        self.ctx_buf.as_ref()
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
            hit_test_start_menu(Point::from(((mr.loc.x + 310) as f64, (mr.loc.y + 115) as f64)), out),
            StartMenuHit::PlaceIndex(0)
        );
        assert_eq!(
            hit_test_start_menu(Point::from(((mr.loc.x + 340) as f64, (mr.loc.y + 512) as f64)), out),
            StartMenuHit::ShutdownExit
        );
    }

    #[test]
    fn test_start_menu_dynamic_command_resolution_has_no_hardcoded_user() {
        for item in START_MENU_ITEMS {
            let argv = item.resolved_argv();
            assert!(!argv.is_empty());
            assert!(!argv[0].contains("/home/d/") || std::env::var("HOME").as_deref() == Ok("/home/d"));
        }
        assert!(resolve_place_command(0).is_some());
        assert!(resolve_place_command(5).is_some());
        assert!(resolve_place_command(99).is_none());
    }

    #[test]
    fn test_taskbar_slot_scaling_many_windows_clamps_to_min_width() {
        let out = Size::from((1920, 1080));
        let wins: Vec<_> = (0..18)
            .map(|i| (AeroWindowKey::X11(i), format!("Window {i}"), i == 0, false))
            .collect();
        let slots = compute_taskbar_slots(out, &wins, Point::from((0.0, 0.0)));
        assert_eq!(slots.len(), 18);
        assert!(slots.iter().all(|s| s.rect.size.w >= 88 && s.rect.size.w <= 178));
        assert!(slots[0].active);
        assert!(!slots[1].active);
    }

    #[test]
    fn test_clock_formatting_valid() {
        let (time_s, date_s, min_k) = format_clock_lines();
        assert_eq!(time_s.len(), 5);
        assert_eq!(&time_s[2..3], ":");
        assert_eq!(date_s.len(), 10);
        assert!(min_k > 0);
    }
}
