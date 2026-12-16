//! Native `aero_dwm_v1` Extended-Glass Client Demo (`aero7-dwm-demo`).
//!
//! Demonstrates genuine Windows 7 `DwmExtendFrameIntoClientArea(0, 0, 58, 0)` over Wayland:
//!   1. Binds `zxdg_decoration_manager_v1` -> negotiates `ServerSide` Win7 Aero Glass SSD frame.
//!   2. Binds `aero_dwm_manager_v1` -> creates `aero_dwm_surface_v1` and calls
//!      `extend_frame_into_client_area(0, 0, 58, 0)` so the compositor seamlessly extends its
//!      live FBO-blurred frosted glass 58px into the top navigation bar.
//!   3. Renders an ARGB8888 Wayland SHM buffer via dynamic Pango/Cairo where `y = 0..58` is
//!      transparent glass hosting Win7 glossy Back/Forward orbs, breadcrumb bar, and Search box,
//!      while `y = 58..H` is an opaque Win7 Explorer-style pane displaying live `colorization_changed`.

use std::{
    ffi::{CString, c_char, c_double, c_int, c_uchar, c_void},
    fs::File,
    io::{Seek, SeekFrom, Write},
    os::fd::AsFd,
    sync::OnceLock,
    time::{SystemTime, UNIX_EPOCH},
};

use anyhow::{Context, Result};
use libloading::Library;
use wayland_client::{
    Connection, Dispatch, QueueHandle,
    protocol::{
        wl_buffer, wl_compositor, wl_registry, wl_shm, wl_shm_pool, wl_surface,
    },
};
use wayland_protocols::xdg::{
    decoration::zv1::client::{
        zxdg_decoration_manager_v1,
        zxdg_toplevel_decoration_v1::{self, Mode as DecorationMode},
    },
    shell::client::{xdg_surface, xdg_toplevel, xdg_wm_base},
};

/// Client-side bindings shared from the `aero7-dwm-protocol` workspace crate.
use aero7_dwm_protocol::client::{aero_dwm_manager_v1, aero_dwm_surface_v1};

const EXT_TOP_PX: i32 = 58;
const DEFAULT_W: i32 = 760;
const DEFAULT_H: i32 = 460;

struct DemoApp {
    running: bool,
    configured: bool,
    width: i32,
    height: i32,
    sheet_of_glass: bool,
    colorization_argb: u32,
    intensity_pct: u32,

    compositor: Option<wl_compositor::WlCompositor>,
    shm: Option<wl_shm::WlShm>,
    wm_base: Option<xdg_wm_base::XdgWmBase>,
    deco_mgr: Option<zxdg_decoration_manager_v1::ZxdgDecorationManagerV1>,
    dwm_mgr: Option<aero_dwm_manager_v1::AeroDwmManagerV1>,

    wl_surface: Option<wl_surface::WlSurface>,
    xdg_surface: Option<xdg_surface::XdgSurface>,
    xdg_toplevel: Option<xdg_toplevel::XdgToplevel>,
    deco: Option<zxdg_toplevel_decoration_v1::ZxdgToplevelDecorationV1>,
    dwm_surface: Option<aero_dwm_surface_v1::AeroDwmSurfaceV1>,
    shm_file: Option<File>,
    shm_pool: Option<wl_shm_pool::WlShmPool>,
    buffer: Option<wl_buffer::WlBuffer>,
}

impl DemoApp {
    fn new(width: i32, height: i32, sheet_of_glass: bool) -> Self {
        Self {
            running: true,
            configured: false,
            width,
            height,
            sheet_of_glass,
            colorization_argb: 0xC433_60C8,
            intensity_pct: 62,
            compositor: None,
            shm: None,
            wm_base: None,
            deco_mgr: None,
            dwm_mgr: None,
            wl_surface: None,
            xdg_surface: None,
            xdg_toplevel: None,
            deco: None,
            dwm_surface: None,
            shm_file: None,
            shm_pool: None,
            buffer: None,
        }
    }

    fn redraw(&mut self, qh: &QueueHandle<Self>) {
        let (Some(shm), Some(surface)) = (self.shm.as_ref(), self.wl_surface.as_ref()) else {
            return;
        };
        let w = self.width.max(420);
        let h = self.height.max(260);
        let pixels = if self.sheet_of_glass {
            vec![0u8; (w * h * 4) as usize]
        } else {
            render_extended_glass_ui(w, h, self.colorization_argb, self.intensity_pct)
        };

        let ts = SystemTime::now()
            .duration_since(UNIX_EPOCH)
            .map(|d| d.as_nanos())
            .unwrap_or(0);
        let path = format!("/tmp/aero7_dwm_demo_shm_{}_{}", std::process::id(), ts);
        let Ok(mut file) = File::options()
            .read(true)
            .write(true)
            .create(true)
            .truncate(true)
            .open(&path)
        else {
            return;
        };
        let _ = std::fs::remove_file(&path);
        if file.write_all(&pixels).is_err() || file.seek(SeekFrom::Start(0)).is_err() {
            return;
        }

        let size_bytes = (w * h * 4) as i32;
        let pool = shm.create_pool(file.as_fd(), size_bytes, qh, ());
        let buffer = pool.create_buffer(0, w, h, w * 4, wl_shm::Format::Argb8888, qh, ());

        surface.attach(Some(&buffer), 0, 0);
        surface.damage_buffer(0, 0, w, h);
        surface.commit();

        self.shm_file = Some(file);
        self.shm_pool = Some(pool);
        self.buffer = Some(buffer);
    }
}

impl Dispatch<wl_registry::WlRegistry, ()> for DemoApp {
    fn event(
        state: &mut Self,
        registry: &wl_registry::WlRegistry,
        event: wl_registry::Event,
        _: &(),
        _: &Connection,
        qh: &QueueHandle<Self>,
    ) {
        if let wl_registry::Event::Global {
            name,
            interface,
            version,
        } = event
        {
            match interface.as_str() {
                "wl_compositor" => {
                    state.compositor = Some(registry.bind(name, version.min(5), qh, ()));
                }
                "wl_shm" => {
                    state.shm = Some(registry.bind(name, 1, qh, ()));
                }
                "xdg_wm_base" => {
                    state.wm_base = Some(registry.bind(name, version.min(2), qh, ()));
                }
                "zxdg_decoration_manager_v1" => {
                    state.deco_mgr = Some(registry.bind(name, 1, qh, ()));
                }
                "aero_dwm_manager_v1" => {
                    state.dwm_mgr = Some(registry.bind(name, 1, qh, ()));
                }
                _ => {}
            }
        }
    }
}

impl Dispatch<wl_compositor::WlCompositor, ()> for DemoApp {
    fn event(
        _: &mut Self,
        _: &wl_compositor::WlCompositor,
        _: wl_compositor::Event,
        _: &(),
        _: &Connection,
        _: &QueueHandle<Self>,
    ) {
    }
}

impl Dispatch<wl_surface::WlSurface, ()> for DemoApp {
    fn event(
        _: &mut Self,
        _: &wl_surface::WlSurface,
        _: wl_surface::Event,
        _: &(),
        _: &Connection,
        _: &QueueHandle<Self>,
    ) {
    }
}

impl Dispatch<wl_shm::WlShm, ()> for DemoApp {
    fn event(
        _: &mut Self,
        _: &wl_shm::WlShm,
        _: wl_shm::Event,
        _: &(),
        _: &Connection,
        _: &QueueHandle<Self>,
    ) {
    }
}

impl Dispatch<wl_shm_pool::WlShmPool, ()> for DemoApp {
    fn event(
        _: &mut Self,
        _: &wl_shm_pool::WlShmPool,
        _: wl_shm_pool::Event,
        _: &(),
        _: &Connection,
        _: &QueueHandle<Self>,
    ) {
    }
}

impl Dispatch<wl_buffer::WlBuffer, ()> for DemoApp {
    fn event(
        _: &mut Self,
        _: &wl_buffer::WlBuffer,
        _: wl_buffer::Event,
        _: &(),
        _: &Connection,
        _: &QueueHandle<Self>,
    ) {
    }
}

impl Dispatch<xdg_wm_base::XdgWmBase, ()> for DemoApp {
    fn event(
        _: &mut Self,
        wm_base: &xdg_wm_base::XdgWmBase,
        event: xdg_wm_base::Event,
        _: &(),
        _: &Connection,
        _: &QueueHandle<Self>,
    ) {
        if let xdg_wm_base::Event::Ping { serial } = event {
            wm_base.pong(serial);
        }
    }
}

impl Dispatch<xdg_surface::XdgSurface, ()> for DemoApp {
    fn event(
        state: &mut Self,
        xdg_surface: &xdg_surface::XdgSurface,
        event: xdg_surface::Event,
        _: &(),
        _: &Connection,
        qh: &QueueHandle<Self>,
    ) {
        if let xdg_surface::Event::Configure { serial } = event {
            xdg_surface.ack_configure(serial);
            state.configured = true;
            state.redraw(qh);
        }
    }
}

impl Dispatch<xdg_toplevel::XdgToplevel, ()> for DemoApp {
    fn event(
        state: &mut Self,
        _: &xdg_toplevel::XdgToplevel,
        event: xdg_toplevel::Event,
        _: &(),
        _: &Connection,
        _: &QueueHandle<Self>,
    ) {
        match event {
            xdg_toplevel::Event::Configure { width, height, .. } => {
                if width > 0 && height > 0 {
                    state.width = width;
                    state.height = height;
                }
            }
            xdg_toplevel::Event::Close => {
                state.running = false;
            }
            _ => {}
        }
    }
}

impl Dispatch<zxdg_decoration_manager_v1::ZxdgDecorationManagerV1, ()> for DemoApp {
    fn event(
        _: &mut Self,
        _: &zxdg_decoration_manager_v1::ZxdgDecorationManagerV1,
        _: zxdg_decoration_manager_v1::Event,
        _: &(),
        _: &Connection,
        _: &QueueHandle<Self>,
    ) {
    }
}

impl Dispatch<zxdg_toplevel_decoration_v1::ZxdgToplevelDecorationV1, ()> for DemoApp {
    fn event(
        _: &mut Self,
        _: &zxdg_toplevel_decoration_v1::ZxdgToplevelDecorationV1,
        _: zxdg_toplevel_decoration_v1::Event,
        _: &(),
        _: &Connection,
        _: &QueueHandle<Self>,
    ) {
    }
}

impl Dispatch<aero_dwm_manager_v1::AeroDwmManagerV1, ()> for DemoApp {
    fn event(
        _: &mut Self,
        _: &aero_dwm_manager_v1::AeroDwmManagerV1,
        _: aero_dwm_manager_v1::Event,
        _: &(),
        _: &Connection,
        _: &QueueHandle<Self>,
    ) {
    }
}

impl Dispatch<aero_dwm_surface_v1::AeroDwmSurfaceV1, ()> for DemoApp {
    fn event(
        state: &mut Self,
        _: &aero_dwm_surface_v1::AeroDwmSurfaceV1,
        event: aero_dwm_surface_v1::Event,
        _: &(),
        _: &Connection,
        qh: &QueueHandle<Self>,
    ) {
        if let aero_dwm_surface_v1::Event::ColorizationChanged {
            argb,
            opaque_blend: _,
            intensity_pct,
        } = event
        {
            state.colorization_argb = argb;
            state.intensity_pct = intensity_pct;
            if state.configured {
                state.redraw(qh);
            }
        }
    }
}

fn main() -> Result<()> {
    let mut sheet_of_glass = false;
    let mut req_w = DEFAULT_W;
    let mut req_h = DEFAULT_H;
    let mut args = std::env::args().skip(1);
    while let Some(arg) = args.next() {
        match arg.as_str() {
            "--sheet-of-glass" => sheet_of_glass = true,
            "--width" => {
                if let Some(v) = args.next().and_then(|s| s.parse::<i32>().ok()) {
                    req_w = v.clamp(420, 2400);
                }
            }
            "--height" => {
                if let Some(v) = args.next().and_then(|s| s.parse::<i32>().ok()) {
                    req_h = v.clamp(260, 1360);
                }
            }
            _ => {}
        }
    }

    let conn = Connection::connect_to_env().context("failed to connect to WAYLAND_DISPLAY")?;
    let mut event_queue = conn.new_event_queue();
    let qh = event_queue.handle();

    let mut app = DemoApp::new(req_w, req_h, sheet_of_glass);
    let display = conn.display();
    let _registry = display.get_registry(&qh, ());
    event_queue.roundtrip(&mut app)?;

    let compositor = app
        .compositor
        .clone()
        .context("compositor did not advertise wl_compositor")?;
    let wm_base = app
        .wm_base
        .clone()
        .context("compositor did not advertise xdg_wm_base")?;

    let wl_surface = compositor.create_surface(&qh, ());
    let xdg_surface = wm_base.get_xdg_surface(&wl_surface, &qh, ());
    let xdg_toplevel = xdg_surface.get_toplevel(&qh, ());
    xdg_toplevel.set_title("Aero7 DWM — Extended Glass (aero_dwm_v1)".to_string());
    xdg_toplevel.set_app_id("org.aero7.DwmExtendedGlassDemo".to_string());

    // Request native Server-Side Win7 Aero Glass frame
    if let Some(ref deco_mgr) = app.deco_mgr {
        let deco = deco_mgr.get_toplevel_decoration(&xdg_toplevel, &qh, ());
        deco.set_mode(DecorationMode::ServerSide);
        app.deco = Some(deco);
    }

    // Request seamless Win7 DwmExtendFrameIntoClientArea via aero_dwm_v1!
    if let Some(ref dwm_mgr) = app.dwm_mgr {
        let dwm_surface = dwm_mgr.get_surface_dwm(&wl_surface, &qh, ());
        if sheet_of_glass {
            dwm_surface.extend_frame_into_client_area(-1, -1, -1, -1);
        } else {
            dwm_surface.extend_frame_into_client_area(0, 0, EXT_TOP_PX, 0);
        }
        app.dwm_surface = Some(dwm_surface);
    }

    wl_surface.commit();

    app.wl_surface = Some(wl_surface);
    app.xdg_surface = Some(xdg_surface);
    app.xdg_toplevel = Some(xdg_toplevel);

    while app.running {
        event_queue.blocking_dispatch(&mut app)?;
    }
    Ok(())
}

/// Draw the Win7 Extended-Glass Explorer-style client UI into an ARGB8888 buffer using Cairo+Pango.
/// `y = 0..58` stays transparent (`alpha = 0`) except for Win7 circular glass nav buttons + address bar,
/// letting the compositor's live FBO Dual-Kawase blur shine seamlessly from titlebar into the navbar!
fn render_extended_glass_ui(w: i32, h: i32, argb: u32, intensity_pct: u32) -> Vec<u8> {
    if let Some(buf) = render_with_cairo(w, h, argb, intensity_pct) {
        return buf;
    }
    // Minimal pure-Rust fallback if Cairo were absent
    let mut out = vec![0u8; (w * h * 4) as usize];
    for y in EXT_TOP_PX..h {
        for x in 0..w {
            let idx = ((y * w + x) * 4) as usize;
            out[idx] = 250;
            out[idx + 1] = 248;
            out[idx + 2] = 246;
            out[idx + 3] = 255;
        }
    }
    out
}

struct DemoCairoLibs {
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
    line_to: unsafe extern "C" fn(*mut c_void, c_double, c_double),
    fill: unsafe extern "C" fn(*mut c_void),
    fill_preserve: unsafe extern "C" fn(*mut c_void),
    stroke: unsafe extern "C" fn(*mut c_void),
    close_path: unsafe extern "C" fn(*mut c_void),
    create_layout: unsafe extern "C" fn(*mut c_void) -> *mut c_void,
    show_layout: unsafe extern "C" fn(*mut c_void, *mut c_void),
    set_text: unsafe extern "C" fn(*mut c_void, *const c_char, c_int),
    set_font: unsafe extern "C" fn(*mut c_void, *const c_void),
    font_from_str: unsafe extern "C" fn(*const c_char) -> *mut c_void,
    font_free: unsafe extern "C" fn(*mut c_void),
    unref: unsafe extern "C" fn(*mut c_void),
}

unsafe impl Send for DemoCairoLibs {}
unsafe impl Sync for DemoCairoLibs {}

static DEMO_CAIRO: OnceLock<Option<DemoCairoLibs>> = OnceLock::new();

fn demo_cairo() -> Option<&'static DemoCairoLibs> {
    DEMO_CAIRO
        .get_or_init(|| unsafe {
            let cairo = Library::new("libcairo.so.2").ok()?;
            let pango = Library::new("libpango-1.0.so.0").ok()?;
            let pc = Library::new("libpangocairo-1.0.so.0").ok()?;
            let gobj = Library::new("libgobject-2.0.so.0").ok()?;

            let libs = DemoCairoLibs {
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
                close_path: *cairo.get(b"cairo_close_path\0").ok()?,
                create_layout: *pc.get(b"pango_cairo_create_layout\0").ok()?,
                show_layout: *pc.get(b"pango_cairo_show_layout\0").ok()?,
                set_text: *pango.get(b"pango_layout_set_text\0").ok()?,
                set_font: *pango.get(b"pango_layout_set_font_description\0").ok()?,
                font_from_str: *pango.get(b"pango_font_description_from_string\0").ok()?,
                font_free: *pango.get(b"pango_font_description_free\0").ok()?,
                unref: *gobj.get(b"g_object_unref\0").ok()?,
            };
            // Never dlclose GLib/Pango/Cairo (GType registrations are process-global)
            std::mem::forget(cairo);
            std::mem::forget(pango);
            std::mem::forget(pc);
            std::mem::forget(gobj);
            Some(libs)
        })
        .as_ref()
}

fn render_with_cairo(w: i32, h: i32, argb: u32, intensity_pct: u32) -> Option<Vec<u8>> {
    let f = demo_cairo()?;
    unsafe {
        let surf_create = f.surf_create;
        let surf_destroy = f.surf_destroy;
        let surf_flush = f.surf_flush;
        let get_data = f.get_data;
        let get_stride = f.get_stride;
        let cr_new = f.cr_new;
        let cr_destroy = f.cr_destroy;
        let set_rgba = f.set_rgba;
        let set_lw = f.set_lw;
        let rect = f.rect;
        let arc = f.arc;
        let move_to = f.move_to;
        let line_to = f.line_to;
        let fill = f.fill;
        let fill_preserve = f.fill_preserve;
        let stroke = f.stroke;
        let close_path = f.close_path;
        let create_layout = f.create_layout;
        let show_layout = f.show_layout;
        let set_text = f.set_text;
        let set_font = f.set_font;
        let font_from_str = f.font_from_str;
        let font_free = f.font_free;
        let unref = f.unref;

        let draw_text = |cr: *mut c_void, text: &str, font: &str, x: f64, y: f64, rgba: (f64, f64, f64, f64)| {
            let Ok(ct) = CString::new(text) else { return };
            let Ok(cf) = CString::new(font) else { return };
            let layout = create_layout(cr);
            let fdesc = font_from_str(cf.as_ptr());
            if !fdesc.is_null() {
                set_font(layout, fdesc);
            }
            set_text(layout, ct.as_ptr(), -1);
            set_rgba(cr, rgba.0, rgba.1, rgba.2, rgba.3);
            move_to(cr, x, y);
            show_layout(cr, layout);
            if !fdesc.is_null() {
                font_free(fdesc);
            }
            unref(layout);
        };

        let surf = surf_create(0, w, h); // CAIRO_FORMAT_ARGB32 (initialized fully transparent = 0!)
        let cr = cr_new(surf);
        let pi = std::f64::consts::PI;

        // ------------------------------------------------------------------
        // 1. TOP 58px EXTENDED GLASS NAVBAR (Transparent canvas -> compositor FBO blur shows through!)
        // ------------------------------------------------------------------
        // Glossy circular Win7 Back button (cx=28, cy=28, r=15)
        arc(cr, 28.0, 28.0, 15.0, 0.0, 2.0 * pi);
        set_rgba(cr, 0.14, 0.45, 0.84, 0.88);
        fill_preserve(cr);
        set_rgba(cr, 0.92, 0.97, 1.0, 0.90);
        set_lw(cr, 1.5);
        stroke(cr);
        // White left arrow inside Back orb
        set_rgba(cr, 1.0, 1.0, 1.0, 0.96);
        set_lw(cr, 2.4);
        move_to(cr, 34.0, 28.0);
        line_to(cr, 22.0, 28.0);
        move_to(cr, 27.0, 23.0);
        line_to(cr, 21.5, 28.0);
        line_to(cr, 27.0, 33.0);
        stroke(cr);

        // Glossy circular Win7 Forward button (cx=64, cy=28, r=15)
        arc(cr, 64.0, 28.0, 15.0, 0.0, 2.0 * pi);
        set_rgba(cr, 0.44, 0.60, 0.78, 0.56);
        fill_preserve(cr);
        set_rgba(cr, 0.90, 0.96, 1.0, 0.75);
        set_lw(cr, 1.4);
        stroke(cr);
        set_rgba(cr, 1.0, 1.0, 1.0, 0.80);
        set_lw(cr, 2.2);
        move_to(cr, 58.0, 28.0);
        line_to(cr, 70.0, 28.0);
        move_to(cr, 65.0, 23.0);
        line_to(cr, 70.5, 28.0);
        line_to(cr, 65.0, 33.0);
        stroke(cr);

        // Translucent Win7 Glass Breadcrumb Address Bar
        let addr_x = 94.0;
        let addr_w = (w as f64 - 285.0).max(200.0);
        rect(cr, addr_x, 12.0, addr_w, 32.0);
        set_rgba(cr, 1.0, 1.0, 1.0, 0.76);
        fill_preserve(cr);
        set_rgba(cr, 0.20, 0.36, 0.56, 0.72);
        set_lw(cr, 1.2);
        stroke(cr);
        draw_text(
            cr,
            "Computer  ▸  Aero7 DWM  ▸  Extended Glass (aero_dwm_v1)",
            "Segoe UI, Noto Sans CJK SC, Sans 9.5",
            addr_x + 12.0,
            19.5,
            (0.08, 0.14, 0.22, 0.96),
        );

        // Translucent Win7 Glass Search Box
        let search_x = addr_x + addr_w + 10.0;
        let search_w = (w as f64 - search_x - 14.0).max(120.0);
        rect(cr, search_x, 12.0, search_w, 32.0);
        set_rgba(cr, 1.0, 1.0, 1.0, 0.74);
        fill_preserve(cr);
        set_rgba(cr, 0.20, 0.36, 0.56, 0.72);
        set_lw(cr, 1.2);
        stroke(cr);
        draw_text(
            cr,
            "Search Aero7 DWM...",
            "Segoe UI, Noto Sans CJK SC, Sans Italic 9.5",
            search_x + 10.0,
            19.5,
            (0.32, 0.40, 0.50, 0.88),
        );

        // ------------------------------------------------------------------
        // 2. OPAQUE CLIENT BODY (y = 58..h): Win7 Command Bar + Content Pane
        // ------------------------------------------------------------------
        let top = EXT_TOP_PX as f64;
        // Win7 blue-tinted Explorer Command Bar (34px)
        rect(cr, 0.0, top, w as f64, 34.0);
        set_rgba(cr, 0.92, 0.955, 0.992, 1.0);
        fill(cr);
        set_rgba(cr, 0.74, 0.82, 0.90, 1.0);
        set_lw(cr, 1.0);
        move_to(cr, 0.0, top + 34.0);
        line_to(cr, w as f64, top + 34.0);
        stroke(cr);
        draw_text(
            cr,
            "Organize ▾      Include in library ▾      Share with ▾      New folder      DWM Glass: Extended (+58px)",
            "Segoe UI, Noto Sans CJK SC, Sans 9.5",
            16.0,
            top + 8.5,
            (0.11, 0.22, 0.36, 1.0),
        );

        // Main white content area + Win7 left navigation pane
        let body_y = top + 35.0;
        let body_h = (h as f64 - body_y - 34.0).max(120.0);
        rect(cr, 0.0, body_y, 178.0, body_h);
        set_rgba(cr, 0.945, 0.968, 0.992, 1.0);
        fill(cr);
        rect(cr, 178.0, body_y, (w as f64 - 178.0).max(100.0), body_h);
        set_rgba(cr, 1.0, 1.0, 1.0, 1.0);
        fill(cr);
        set_rgba(cr, 0.84, 0.88, 0.93, 1.0);
        move_to(cr, 178.0, body_y);
        line_to(cr, 178.0, body_y + body_h);
        stroke(cr);

        draw_text(
            cr,
            "★ Favorites\n    Desktop\n    Downloads\n\n▣ Aero7 DWM\n    FBO Blur Pyramid\n    aero_dwm_v1\n    XWayland 24.1.9",
            "Segoe UI, Noto Sans CJK SC, Sans 9.5",
            16.0,
            body_y + 16.0,
            (0.14, 0.24, 0.36, 1.0),
        );

        let rx = 204.0;
        draw_text(
            cr,
            "Windows 7 DwmExtendFrameIntoClientArea — Live Proof",
            "Segoe UI, Noto Sans CJK SC, Sans Bold 13",
            rx,
            body_y + 18.0,
            (0.06, 0.24, 0.50, 1.0),
        );

        let body_info = format!(
            "• Custom Protocol: aero_dwm_manager_v1 -> extend_frame_into_client_area(0, 0, {EXT_TOP_PX}, 0)\n\
             • Top {EXT_TOP_PX}px Navigation Bar has alpha=0 canvas -> seamless live Dual-Kawase FBO blur!\n\
             • Live WM_DWMCOLORIZATIONCOLORCHANGED received: ARGB = 0x{argb:08X} (intensity {intensity_pct}%)\n\
             • Decoration: zxdg_decoration_manager_v1 -> Mode::ServerSide (Zero client titlebar)\n\
             • Compositor Pipeline: Smithay 0.7.0 + 3-Pass FBO Dual-Kawase Blur + NVIDIA Explicit Sync"
        );
        draw_text(
            cr,
            &body_info,
            "Segoe UI, Noto Sans CJK SC, Sans 9.8",
            rx,
            body_y + 54.0,
            (0.15, 0.22, 0.30, 1.0),
        );

        // Subtle Win7 info badge box
        rect(cr, rx, body_y + 204.0, (w as f64 - rx - 24.0).max(200.0), 64.0);
        set_rgba(cr, 0.93, 0.965, 1.0, 1.0);
        fill_preserve(cr);
        set_rgba(cr, 0.62, 0.76, 0.92, 1.0);
        set_lw(cr, 1.0);
        stroke(cr);
        draw_text(
            cr,
            "Notice how windows behind the top navigation bar (Back/Forward + Address Bar)\n\
             are optically blurred in real time with ZERO seam between titlebar and navbar!",
            "Segoe UI, Noto Sans CJK SC, Sans 9.5",
            rx + 14.0,
            body_y + 218.0,
            (0.08, 0.26, 0.48, 1.0),
        );

        // Win7 Details Status Bar (bottom 34px)
        let foot_y = h as f64 - 34.0;
        rect(cr, 0.0, foot_y, w as f64, 34.0);
        set_rgba(cr, 0.935, 0.962, 0.99, 1.0);
        fill(cr);
        set_rgba(cr, 0.78, 0.85, 0.92, 1.0);
        move_to(cr, 0.0, foot_y);
        line_to(cr, w as f64, foot_y);
        stroke(cr);
        draw_text(
            cr,
            "Aero7 DWM PoC-1  |  FBO Multi-Pass Blur: Active  |  aero_dwm_v1: Bound  |  Scale: 1.0",
            "Segoe UI, Noto Sans CJK SC, Sans 9",
            16.0,
            foot_y + 9.0,
            (0.16, 0.26, 0.38, 1.0),
        );
        let _ = close_path;

        surf_flush(surf);
        let ptr = get_data(surf);
        let stride = get_stride(surf) as usize;
        let row_bytes = (w as usize) * 4;
        let mut out = vec![0u8; row_bytes * (h as usize)];
        if !ptr.is_null() && stride >= row_bytes {
            for y in 0..(h as usize) {
                let src_row = std::slice::from_raw_parts(ptr.add(y * stride), row_bytes);
                out[y * row_bytes..(y + 1) * row_bytes].copy_from_slice(src_row);
            }
        }
        cr_destroy(cr);
        surf_destroy(surf);
        Some(out)
    }
}
