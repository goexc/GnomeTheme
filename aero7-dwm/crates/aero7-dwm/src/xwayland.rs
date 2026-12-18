//! XWayland (`24.1.9`) + `X11Wm` integration for `aero7-dwm`.
//!
//! Spawns `/usr/bin/Xwayland` rootlessly, wraps managed X11 windows inside native Aero7 FBO
//! Frosted Glass SSD frames, and handles map/unmap/configure/move/maximize/close/title updates.

use std::{
    ffi::{CString, c_char, c_int, c_long, c_uchar, c_ulong, c_void},
    os::unix::io::OwnedFd,
    process::Stdio,
    sync::mpsc,
    time::{Duration, Instant},
};

use libloading::Library;

use smithay::{
    delegate_xwayland_shell,
    desktop::Window,
    reexports::{
        calloop::{
            LoopHandle,
            timer::{TimeoutAction, Timer},
        },
        wayland_server::protocol::wl_surface::WlSurface,
    },
    utils::{Point, Rectangle, SERIAL_COUNTER, Size},
    wayland::{
        selection::{
            SelectionTarget,
            data_device::{clear_data_device_selection, set_data_device_selection},
            primary_selection::{clear_primary_selection, set_primary_selection},
        },
        xwayland_shell::{XWaylandShellHandler, XWaylandShellState},
    },
    xwayland::{
        X11Surface, X11Wm, XWayland, XWaylandEvent, XwmHandler,
        xwm::{Reorder, ResizeEdge, WmWindowProperty, WmWindowType, XwmId},
    },
};
use tracing::{debug, info, warn};

use crate::{
    config::ResizeEdges,
    protocols::handlers::forward_wayland_selection_to_x11,
    render::anim::WindowAnim,
    state::Aero7DwmState,
    wm::{ActiveWindowResize, AeroWindowKey, AeroWindowMeta},
};

const MAX_XWAYLAND_RESTART_ATTEMPTS: u32 = 5;

/// EWMH `_NET_WM_STATE` atoms tracked beyond Smithay 0.7's built-in maximized/fullscreen subset.
#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub enum X11NetWmStateAtom {
    Above,
    Below,
    DemandsAttention,
}

/// EWMH `_NET_WM_STATE` ClientMessage action (`0=REMOVE`, `1=ADD`, `2=TOGGLE`).
#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub enum X11StateAction {
    Remove = 0,
    Add = 1,
    Toggle = 2,
}

impl X11StateAction {
    pub const fn from_raw(v: u32) -> Option<Self> {
        match v {
            0 => Some(Self::Remove),
            1 => Some(Self::Add),
            2 => Some(Self::Toggle),
            _ => None,
        }
    }
}

/// Event pushed asynchronously from the deadlock-free background `X11EwmhMonitor` thread.
#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub struct X11EwmhEvent {
    pub xid: u32,
    pub atom: X11NetWmStateAtom,
    pub action: X11StateAction,
}

/// Apply an EWMH `_NET_WM_STATE_{ABOVE,BELOW,DEMANDS_ATTENTION}` transition onto `AeroWindowMeta`.
/// Returns `true` when window Z-order or attention state changed.
pub fn apply_x11_net_wm_state(
    meta: &mut AeroWindowMeta,
    atom: X11NetWmStateAtom,
    action: X11StateAction,
    now: Instant,
) -> bool {
    let apply_flag = |cur: bool| match action {
        X11StateAction::Remove => false,
        X11StateAction::Add => true,
        X11StateAction::Toggle => !cur,
    };
    match atom {
        X11NetWmStateAtom::Above => {
            let next = apply_flag(meta.flags.always_on_top);
            let changed = next != meta.flags.always_on_top || (next && meta.keep_below);
            meta.flags.always_on_top = next;
            if next {
                meta.keep_below = false;
            }
            changed
        }
        X11NetWmStateAtom::Below => {
            let next = apply_flag(meta.keep_below);
            let changed = next != meta.keep_below || (next && meta.flags.always_on_top);
            meta.keep_below = next;
            if next {
                meta.flags.always_on_top = false;
            }
            changed
        }
        X11NetWmStateAtom::DemandsAttention => {
            let next = apply_flag(meta.demands_attention);
            if next == meta.demands_attention {
                return false;
            }
            if next {
                meta.set_flash(5, true, now);
            } else {
                meta.clear_flash();
            }
            true
        }
    }
}

enum X11EwmhCmd {
    QueryWindow(u32),
    Shutdown,
}

/// Deadlock-free background X11 EWMH observer (`libX11.so.6` via `libloading`) watching
/// `_NET_WM_STATE_ABOVE`, `_NET_WM_STATE_BELOW`, and `_NET_WM_STATE_DEMANDS_ATTENTION`
/// without ever issuing blocking X11 roundtrips on the Wayland compositor thread.
pub struct X11EwmhMonitor {
    cmd_tx: mpsc::Sender<X11EwmhCmd>,
    event_rx: mpsc::Receiver<X11EwmhEvent>,
}

#[repr(C)]
struct LibcPollFd {
    fd: c_int,
    events: i16,
    revents: i16,
}

unsafe extern "C" fn silent_x11_error_handler(_dpy: *mut c_void, _err: *mut c_void) -> c_int {
    0
}

impl X11EwmhMonitor {
    pub fn start(display_number: u32) -> Option<Self> {
        let (cmd_tx, cmd_rx) = mpsc::channel::<X11EwmhCmd>();
        let (ev_tx, ev_rx) = mpsc::channel::<X11EwmhEvent>();
        let disp_str = format!(":{display_number}");
        std::thread::Builder::new()
            .name("aero7-x11-ewmh".into())
            .spawn(move || run_x11_ewmh_thread(&disp_str, cmd_rx, ev_tx))
            .ok()?;
        Some(Self {
            cmd_tx,
            event_rx: ev_rx,
        })
    }

    pub fn watch_window(&self, xid: u32) {
        let _ = self.cmd_tx.send(X11EwmhCmd::QueryWindow(xid));
    }

    pub fn poll_events(&self) -> Vec<X11EwmhEvent> {
        let mut out = Vec::new();
        while let Ok(ev) = self.event_rx.try_recv() {
            out.push(ev);
        }
        out
    }
}

impl Drop for X11EwmhMonitor {
    fn drop(&mut self) {
        let _ = self.cmd_tx.send(X11EwmhCmd::Shutdown);
    }
}

fn run_x11_ewmh_thread(
    disp_str: &str,
    cmd_rx: mpsc::Receiver<X11EwmhCmd>,
    ev_tx: mpsc::Sender<X11EwmhEvent>,
) {
    extern "C" {
        fn poll(fds: *mut LibcPollFd, nfds: c_ulong, timeout: c_int) -> c_int;
    }
    const CLIENT_MESSAGE_TYPE: c_int = 33;
    const SUBSTRUCTURE_NOTIFY_MASK: c_long = 1 << 19;
    const XA_ATOM: c_ulong = 4;
    const POLLIN: i16 = 0x0001;

    #[repr(C)]
    struct XClientMessageEvent {
        type_: c_int,
        serial: c_ulong,
        send_event: c_int,
        display: *mut c_void,
        window: c_ulong,
        message_type: c_ulong,
        format: c_int,
        data_l: [c_long; 5],
    }

    unsafe {
        let Ok(lib) = Library::new("libX11.so.6") else {
            return;
        };
        let Ok(x_open): Result<libloading::Symbol<unsafe extern "C" fn(*const c_char) -> *mut c_void>, _> =
            lib.get(b"XOpenDisplay\0")
        else {
            return;
        };
        let Ok(x_close): Result<libloading::Symbol<unsafe extern "C" fn(*mut c_void) -> c_int>, _> =
            lib.get(b"XCloseDisplay\0")
        else {
            return;
        };
        let Ok(x_root): Result<libloading::Symbol<unsafe extern "C" fn(*mut c_void) -> c_ulong>, _> =
            lib.get(b"XDefaultRootWindow\0")
        else {
            return;
        };
        let Ok(x_intern): Result<
            libloading::Symbol<unsafe extern "C" fn(*mut c_void, *const c_char, c_int) -> c_ulong>,
            _,
        > = lib.get(b"XInternAtom\0")
        else {
            return;
        };
        let Ok(x_select): Result<
            libloading::Symbol<unsafe extern "C" fn(*mut c_void, c_ulong, c_long) -> c_int>,
            _,
        > = lib.get(b"XSelectInput\0")
        else {
            return;
        };
        let Ok(x_conn_fd): Result<libloading::Symbol<unsafe extern "C" fn(*mut c_void) -> c_int>, _> =
            lib.get(b"XConnectionNumber\0")
        else {
            return;
        };
        let Ok(x_pending): Result<libloading::Symbol<unsafe extern "C" fn(*mut c_void) -> c_int>, _> =
            lib.get(b"XPending\0")
        else {
            return;
        };
        let Ok(x_next): Result<
            libloading::Symbol<unsafe extern "C" fn(*mut c_void, *mut c_void) -> c_int>,
            _,
        > = lib.get(b"XNextEvent\0")
        else {
            return;
        };
        let Ok(x_get_prop): Result<
            libloading::Symbol<
                unsafe extern "C" fn(
                    *mut c_void,
                    c_ulong,
                    c_ulong,
                    c_long,
                    c_long,
                    c_int,
                    c_ulong,
                    *mut c_ulong,
                    *mut c_int,
                    *mut c_ulong,
                    *mut c_ulong,
                    *mut *mut c_uchar,
                ) -> c_int,
            >,
            _,
        > = lib.get(b"XGetWindowProperty\0")
        else {
            return;
        };
        let Ok(x_free): Result<libloading::Symbol<unsafe extern "C" fn(*mut c_void) -> c_int>, _> =
            lib.get(b"XFree\0")
        else {
            return;
        };
        let Ok(x_flush): Result<libloading::Symbol<unsafe extern "C" fn(*mut c_void) -> c_int>, _> =
            lib.get(b"XFlush\0")
        else {
            return;
        };
        if let Ok(x_set_err) = lib.get::<unsafe extern "C" fn(
            Option<unsafe extern "C" fn(*mut c_void, *mut c_void) -> c_int>,
        ) -> *mut c_void>(b"XSetErrorHandler\0")
        {
            x_set_err(Some(silent_x11_error_handler));
        }

        let Ok(c_disp) = CString::new(disp_str) else {
            return;
        };
        let dpy = x_open(c_disp.as_ptr());
        if dpy.is_null() {
            return;
        }
        let intern = |name: &str| -> c_ulong {
            CString::new(name)
                .map(|cs| x_intern(dpy, cs.as_ptr(), 0))
                .unwrap_or(0)
        };
        let a_net_state = intern("_NET_WM_STATE");
        let a_above = intern("_NET_WM_STATE_ABOVE");
        let a_below = intern("_NET_WM_STATE_BELOW");
        let a_attention = intern("_NET_WM_STATE_DEMANDS_ATTENTION");
        let root = x_root(dpy);
        x_select(dpy, root, SUBSTRUCTURE_NOTIFY_MASK);
        x_flush(dpy);

        let match_atom = |a: c_ulong| -> Option<X11NetWmStateAtom> {
            if a == 0 {
                None
            } else if a == a_above {
                Some(X11NetWmStateAtom::Above)
            } else if a == a_below {
                Some(X11NetWmStateAtom::Below)
            } else if a == a_attention {
                Some(X11NetWmStateAtom::DemandsAttention)
            } else {
                None
            }
        };

        let fd = x_conn_fd(dpy);
        let mut raw_ev = [0usize; 32];
        loop {
            let mut should_exit = false;
            while let Ok(cmd) = cmd_rx.try_recv() {
                match cmd {
                    X11EwmhCmd::Shutdown => {
                        should_exit = true;
                        break;
                    }
                    X11EwmhCmd::QueryWindow(xid) => {
                        let mut actual_type: c_ulong = 0;
                        let mut actual_fmt: c_int = 0;
                        let mut nitems: c_ulong = 0;
                        let mut bytes_after: c_ulong = 0;
                        let mut prop_ptr: *mut c_uchar = std::ptr::null_mut();
                        let rc = x_get_prop(
                            dpy,
                            xid as c_ulong,
                            a_net_state,
                            0,
                            64,
                            0,
                            XA_ATOM,
                            &mut actual_type,
                            &mut actual_fmt,
                            &mut nitems,
                            &mut bytes_after,
                            &mut prop_ptr,
                        );
                        if rc == 0 && !prop_ptr.is_null() {
                            if actual_fmt == 32 && nitems > 0 {
                                let atoms = std::slice::from_raw_parts(prop_ptr as *const c_ulong, nitems as usize);
                                for &a in atoms {
                                    if let Some(kind) = match_atom(a) {
                                        let _ = ev_tx.send(X11EwmhEvent {
                                            xid,
                                            atom: kind,
                                            action: X11StateAction::Add,
                                        });
                                    }
                                }
                            }
                            x_free(prop_ptr as *mut c_void);
                        }
                    }
                }
            }
            if should_exit {
                break;
            }
            while x_pending(dpy) > 0 {
                x_next(dpy, raw_ev.as_mut_ptr() as *mut c_void);
                let ev_type = *(raw_ev.as_ptr() as *const c_int);
                if ev_type == CLIENT_MESSAGE_TYPE {
                    let cm = &*(raw_ev.as_ptr() as *const XClientMessageEvent);
                    if cm.message_type == a_net_state && cm.format == 32 {
                        if let Some(act) = X11StateAction::from_raw(cm.data_l[0] as u32) {
                            for &raw_a in &[cm.data_l[1] as c_ulong, cm.data_l[2] as c_ulong] {
                                if let Some(kind) = match_atom(raw_a) {
                                    let _ = ev_tx.send(X11EwmhEvent {
                                        xid: cm.window as u32,
                                        atom: kind,
                                        action: act,
                                    });
                                }
                            }
                        }
                    }
                }
            }
            let mut pfd = LibcPollFd {
                fd,
                events: POLLIN,
                revents: 0,
            };
            let _ = poll(&mut pfd, 1, 80);
        }
        x_close(dpy);
    }
}

/// Convert Smithay X11 `ResizeEdge` into Aero7 DWM 8-direction `ResizeEdges`.
pub fn x11_resize_edge_to_edges(edge: ResizeEdge) -> ResizeEdges {
    match edge {
        ResizeEdge::Top => ResizeEdges { top: true, ..Default::default() },
        ResizeEdge::Bottom => ResizeEdges { bottom: true, ..Default::default() },
        ResizeEdge::Left => ResizeEdges { left: true, ..Default::default() },
        ResizeEdge::Right => ResizeEdges { right: true, ..Default::default() },
        ResizeEdge::TopLeft => ResizeEdges { top: true, left: true, ..Default::default() },
        ResizeEdge::TopRight => ResizeEdges { top: true, right: true, ..Default::default() },
        ResizeEdge::BottomLeft => ResizeEdges { bottom: true, left: true, ..Default::default() },
        ResizeEdge::BottomRight => ResizeEdges { bottom: true, right: true, ..Default::default() },
    }
}

/// Clamp requested X11 dimensions against ICCCM `WM_NORMAL_HINTS` `min_size` / `max_size`.
pub fn clamp_x11_size(
    size: Size<i32, smithay::utils::Logical>,
    min_sz: Option<Size<i32, smithay::utils::Logical>>,
    max_sz: Option<Size<i32, smithay::utils::Logical>>,
) -> Size<i32, smithay::utils::Logical> {
    let min_w = min_sz.map(|s| s.w.max(64)).unwrap_or(64);
    let min_h = min_sz.map(|s| s.h.max(48)).unwrap_or(48);
    let max_w = max_sz.filter(|s| s.w >= min_w).map(|s| s.w).unwrap_or(i32::MAX);
    let max_h = max_sz.filter(|s| s.h >= min_h).map(|s| s.h).unwrap_or(i32::MAX);
    Size::from((size.w.clamp(min_w, max_w), size.h.clamp(min_h, max_h)))
}

/// Spawn `/usr/bin/Xwayland` asynchronously and attach its `XWaylandEvent` source to calloop.
pub fn init_xwayland(state: &mut Aero7DwmState, loop_handle: &LoopHandle<'static, Aero7DwmState>) {
    let spawn_res = XWayland::spawn(
        &state.display_handle,
        None,
        std::iter::empty::<(String, String)>(),
        true,
        Stdio::null(),
        Stdio::null(),
        |_| (),
    );

    match spawn_res {
        Ok((xwayland, client)) => {
            let lh = loop_handle.clone();
            if let Err(err) = loop_handle.insert_source(xwayland, move |event, _, state| match event {
                XWaylandEvent::Ready {
                    x11_socket,
                    display_number,
                } => {
                    info!(display = format!(":{display_number}"), "XWayland ready; starting X11Wm");
                    match X11Wm::start_wm(lh.clone(), x11_socket, client.clone()) {
                        Ok(wm) => {
                            state.xwm = Some(wm);
                            state.xdisplay = Some(display_number);
                            state.x11_ewmh_monitor = X11EwmhMonitor::start(display_number);
                            state.xwayland_restart_attempts = 0;
                            info!(
                                display = format!(":{display_number}"),
                                "X11Wm active (legacy X11/GLX apps now receive native Aero7 Glass SSD frames)"
                            );
                            // Now that DISPLAY=:N is ready, launch queued `--cmd` clients & GDM session helpers!
                            state.flush_pending_spawns();
                            state.launch_session_autostarts_once();
                        }
                        Err(err) => {
                            warn!(?err, "Failed to start X11Wm");
                            state.flush_pending_spawns();
                            state.launch_session_autostarts_once();
                        }
                    }
                }
                XWaylandEvent::Error => {
                    warn!("XWayland server exited unexpectedly");
                    state.xwm = None;
                    state.xdisplay = None;
                    state.x11_ewmh_monitor = None;
                    state.flush_pending_spawns();
                    state.launch_session_autostarts_once();
                    // Track H4: Auto-restart XWayland with exponential backoff (up to 5 retries)
                    if state.xwayland_restart_attempts < MAX_XWAYLAND_RESTART_ATTEMPTS {
                        let attempt = state.xwayland_restart_attempts;
                        state.xwayland_restart_attempts += 1;
                        let delay_secs = 1u64 << attempt.min(3);
                        let lh_retry = lh.clone();
                        warn!(attempt = state.xwayland_restart_attempts, delay_secs, "Scheduling XWayland auto-restart");
                        let _ = lh.insert_source(
                            Timer::from_duration(Duration::from_secs(delay_secs)),
                            move |_, _, st| {
                                if st.xwm.is_none() {
                                    init_xwayland(st, &lh_retry);
                                }
                                TimeoutAction::Drop
                            },
                        );
                    }
                }
            }) {
                warn!(?err, "Failed to insert XWayland event source");
            }
        }
        Err(err) => {
            warn!(?err, "XWayland spawn failed (continuing pure-Wayland mode)");
        }
    }
}

impl XWaylandShellHandler for Aero7DwmState {
    fn xwayland_shell_state(&mut self) -> &mut XWaylandShellState {
        &mut self.xwayland_shell_state
    }

    fn surface_associated(&mut self, _xwm: XwmId, _wl_surface: WlSurface, surface: X11Surface) {
        debug!(
            xid = surface.window_id(),
            title = %surface.title(),
            "XWayland wl_surface associated with X11Surface"
        );
    }
}

impl XwmHandler for Aero7DwmState {
    fn xwm_state(&mut self, _xwm: XwmId) -> &mut X11Wm {
        self.xwm.as_mut().expect("X11Wm missing in XwmHandler")
    }

    fn new_window(&mut self, _xwm: XwmId, window: X11Surface) {
        debug!(xid = window.window_id(), title = %window.title(), "X11 new_window");
    }

    fn new_override_redirect_window(&mut self, _xwm: XwmId, window: X11Surface) {
        debug!(xid = window.window_id(), "X11 new_override_redirect_window");
    }

    fn map_window_request(&mut self, _xwm: XwmId, window: X11Surface) {
        let mut geo = window.geometry();
        if geo.size.w <= 0 || geo.size.h <= 0 {
            geo.size = Size::from((420, 340));
        }
        geo.size = clamp_x11_size(geo.size, window.min_size(), window.max_size());
        if geo.loc.x <= 10 && geo.loc.y <= 10 {
            // Track H4: Center ICCCM transient modal dialogs neatly over their parent X11 window
            let centered = window
                .is_transient_for()
                .and_then(|parent_xid| self.find_window_by_key(&AeroWindowKey::X11(parent_xid)))
                .and_then(|parent_win| {
                    let ploc = self.space.element_location(&parent_win)?;
                    let psz = parent_win.geometry().size;
                    Some(Point::from((
                        (ploc.x + (psz.w - geo.size.w) / 2).max(24),
                        (ploc.y + (psz.h - geo.size.h) / 2).max(44),
                    )))
                });
            geo.loc = centered.unwrap_or_else(|| self.next_cascade_location());
        }
        if let Err(err) = window.configure(geo) {
            warn!(?err, "X11 configure during map_window_request failed");
        }
        if let Err(err) = window.set_mapped(true) {
            warn!(?err, "X11 set_mapped(true) failed");
        }
    }

    fn map_window_notify(&mut self, _xwm: XwmId, window: X11Surface) {
        let xid = window.window_id();
        let key = AeroWindowKey::X11(xid);
        let geo = window.geometry();
        let clamped_size = clamp_x11_size(geo.size, window.min_size(), window.max_size());
        let loc = if geo.loc.x == 0 && geo.loc.y == 0 {
            self.next_cascade_location()
        } else {
            geo.loc
        };

        // Track C1 & H4: Full X11 `_NET_WM_WINDOW_TYPE`, ICCCM transient/hints & `_NET_WM_STATE` handling
        let wtype = window.window_type();
        let is_transient_popup = window.is_override_redirect()
            || matches!(
                wtype,
                Some(
                    WmWindowType::Tooltip
                        | WmWindowType::PopupMenu
                        | WmWindowType::DropdownMenu
                        | WmWindowType::Splash
                        | WmWindowType::Notification
                )
            );
        let want_fullscreen = window.is_fullscreen();
        let uses_ssd = !is_transient_popup && !window.is_decorated() && !want_fullscreen;
        let meta = self.window_meta.entry(key).or_default();
        meta.uses_ssd = uses_ssd;
        meta.flags.skip_taskbar = is_transient_popup;
        meta.flags.always_on_top = is_transient_popup;
        meta.is_override_redirect = window.is_override_redirect();
        meta.transient_parent_xid = window.is_transient_for();
        meta.min_size = window.min_size();
        meta.max_size = window.max_size();
        if window.hints().map(|h| h.urgent).unwrap_or(false) {
            meta.set_flash(5, true, Instant::now());
        }
        // Do NOT pre-set `meta.fullscreen = true` before `set_window_fullscreen` (which guards `currently_fs == fullscreen`)!
        meta.fullscreen = false;
        meta.anim = if is_transient_popup || want_fullscreen {
            None
        } else {
            Some(WindowAnim::opening())
        };

        let win = Window::new_x11_window(window.clone());
        self.space.map_element(win.clone(), loc, true);
        let _ = window.configure(Rectangle::new(loc, clamped_size));
        if let Some(ref mon) = self.x11_ewmh_monitor {
            mon.watch_window(xid);
        }

        if !is_transient_popup {
            self.focus_window(&win, SERIAL_COUNTER.next_serial());
            if want_fullscreen {
                self.set_window_fullscreen(&win, true);
            }
        } else {
            self.enforce_z_order();
        }
        info!(
            xid,
            title = %window.title(),
            class = %window.class(),
            ?wtype,
            ?loc,
            size = ?clamped_size,
            uses_ssd,
            "Mapped XWayland X11 window inside Aero7 DWM"
        );
    }

    fn mapped_override_redirect_window(&mut self, _xwm: XwmId, window: X11Surface) {
        let xid = window.window_id();
        let geo = window.geometry();
        let key = AeroWindowKey::X11(xid);
        let meta = self.window_meta.entry(key).or_default();
        meta.uses_ssd = false;
        meta.is_override_redirect = true;
        meta.flags.skip_taskbar = true;
        meta.flags.always_on_top = true;

        // Map above all regular windows without stealing focus from parent app (menus/tooltips stay open!)
        let win = Window::new_x11_window(window);
        self.space.map_element(win, geo.loc, true);
        self.enforce_z_order();
        self.mark_dirty();
    }

    fn unmapped_window(&mut self, _xwm: XwmId, window: X11Surface) {
        let xid = window.window_id();
        let key = AeroWindowKey::X11(xid);
        if let Some(drag) = &self.active_drag {
            if Self::window_key(&drag.window).as_ref() == Some(&key) {
                let kbd = drag.keyboard_driven;
                self.active_drag = None;
                self.snap_preview = None;
                self.compositor_cursor_override = None;
                if kbd {
                    self.unset_interactive_pointer_grab_if_active(SERIAL_COUNTER.next_serial(), 0);
                }
            }
        }
        if let Some(res) = &self.active_resize {
            if Self::window_key(&res.window).as_ref() == Some(&key) {
                let kbd = res.keyboard_driven;
                self.active_resize = None;
                self.compositor_cursor_override = None;
                if kbd {
                    self.unset_interactive_pointer_grab_if_active(SERIAL_COUNTER.next_serial(), 0);
                }
            }
        }
        let win = self
            .space
            .elements()
            .find(|w| Self::window_key(w).as_ref() == Some(&key))
            .cloned();
        if let Some(win) = win {
            self.spawn_closing_ghost(&key, &win);
            self.space.unmap_elem(&win);
        }
        if !window.is_override_redirect() {
            let _ = window.set_mapped(false);
        }
        self.remove_from_tracking(&key);
        let serial = SERIAL_COUNTER.next_serial();
        if let Some(next_top) = self.top_focusable_window() {
            self.focus_window(&next_top, serial);
        } else {
            self.unfocus_all_windows(serial);
        }
    }

    fn destroyed_window(&mut self, _xwm: XwmId, window: X11Surface) {
        let key = AeroWindowKey::X11(window.window_id());
        let win = self
            .space
            .elements()
            .find(|w| Self::window_key(w).as_ref() == Some(&key))
            .cloned();
        if let Some(win) = win {
            self.spawn_closing_ghost(&key, &win);
            self.space.unmap_elem(&win);
        }
        self.window_meta.remove(&key);
        self.remove_from_tracking(&key);
    }

    fn configure_request(
        &mut self,
        _xwm: XwmId,
        window: X11Surface,
        x: Option<i32>,
        y: Option<i32>,
        w: Option<u32>,
        h: Option<u32>,
        reorder: Option<Reorder>,
    ) {
        let mut geo = window.geometry();
        if let Some(nx) = x {
            geo.loc.x = nx;
        }
        if let Some(ny) = y {
            geo.loc.y = ny;
        }
        if let Some(nw) = w {
            geo.size.w = nw as i32;
        }
        if let Some(nh) = h {
            geo.size.h = nh as i32;
        }
        geo.size = clamp_x11_size(geo.size, window.min_size(), window.max_size());
        let _ = window.configure(geo);
        if let Some(order) = reorder {
            let key = AeroWindowKey::X11(window.window_id());
            if let Some(win) = self.find_window_by_key(&key) {
                match order {
                    Reorder::Top | Reorder::Above(_) => {
                        self.space.raise_element(&win, false);
                        self.enforce_z_order();
                    }
                    Reorder::Bottom | Reorder::Below(_) => {
                        self.enforce_z_order();
                    }
                }
                self.mark_dirty();
            }
        }
    }

    fn configure_notify(
        &mut self,
        _xwm: XwmId,
        window: X11Surface,
        geometry: Rectangle<i32, smithay::utils::Logical>,
        _above: Option<u32>,
    ) {
        let key = AeroWindowKey::X11(window.window_id());
        let win = self
            .space
            .elements()
            .find(|w| Self::window_key(w).as_ref() == Some(&key))
            .cloned();
        if let Some(win) = win {
            self.space.map_element(win, geometry.loc, false);
        }
    }

    fn property_notify(&mut self, _xwm: XwmId, window: X11Surface, property: WmWindowProperty) {
        let key = AeroWindowKey::X11(window.window_id());
        match property {
            WmWindowProperty::Title | WmWindowProperty::Class | WmWindowProperty::WindowType => {
                debug!(xid = window.window_id(), title = %window.title(), "X11 window metadata updated");
                self.mark_dirty();
            }
            WmWindowProperty::MotifHints => {
                if let Some(meta) = self.window_meta.get_mut(&key) {
                    meta.uses_ssd = !window.is_override_redirect() && !window.is_decorated() && !meta.fullscreen;
                }
                self.mark_dirty();
            }
            WmWindowProperty::Hints => {
                let urgent = window.hints().map(|h| h.urgent).unwrap_or(false);
                if urgent {
                    self.set_window_flash_by_key(key, 5, true);
                } else if let Some(meta) = self.window_meta.get_mut(&key) {
                    if meta.demands_attention {
                        meta.clear_flash();
                        self.mark_dirty();
                    }
                }
            }
            WmWindowProperty::TransientFor => {
                if let Some(meta) = self.window_meta.get_mut(&key) {
                    meta.transient_parent_xid = window.is_transient_for();
                }
                self.enforce_z_order();
                self.mark_dirty();
            }
            WmWindowProperty::NormalHints => {
                if let Some(meta) = self.window_meta.get_mut(&key) {
                    meta.min_size = window.min_size();
                    meta.max_size = window.max_size();
                }
            }
            _ => {}
        }
    }

    fn fullscreen_request(&mut self, _xwm: XwmId, window: X11Surface) {
        let key = AeroWindowKey::X11(window.window_id());
        if let Some(win) = self.find_window_by_key(&key) {
            self.set_window_fullscreen(&win, true);
        }
    }

    fn unfullscreen_request(&mut self, _xwm: XwmId, window: X11Surface) {
        let key = AeroWindowKey::X11(window.window_id());
        if let Some(win) = self.find_window_by_key(&key) {
            self.set_window_fullscreen(&win, false);
        }
    }

    fn maximize_request(&mut self, _xwm: XwmId, window: X11Surface) {
        let key = AeroWindowKey::X11(window.window_id());
        let win = self
            .space
            .elements()
            .find(|w| Self::window_key(w).as_ref() == Some(&key))
            .cloned();
        if let Some(win) = win {
            let already = self.window_meta.get(&key).map(|m| m.maximized).unwrap_or(false);
            if !already {
                self.toggle_maximize_window(&win);
            }
        }
    }

    fn unmaximize_request(&mut self, _xwm: XwmId, window: X11Surface) {
        let key = AeroWindowKey::X11(window.window_id());
        let win = self
            .space
            .elements()
            .find(|w| Self::window_key(w).as_ref() == Some(&key))
            .cloned();
        if let Some(win) = win {
            let already = self.window_meta.get(&key).map(|m| m.maximized).unwrap_or(false);
            if already {
                self.toggle_maximize_window(&win);
            }
        }
    }

    fn minimize_request(&mut self, _xwm: XwmId, window: X11Surface) {
        let key = AeroWindowKey::X11(window.window_id());
        let win = self
            .space
            .elements()
            .find(|w| Self::window_key(w).as_ref() == Some(&key))
            .cloned();
        if let Some(win) = win {
            self.minimize_window(&win);
        }
    }

    fn unminimize_request(&mut self, _xwm: XwmId, window: X11Surface) {
        let key = AeroWindowKey::X11(window.window_id());
        if let Some(win) = self.find_window_by_key(&key) {
            self.focus_window(&win, SERIAL_COUNTER.next_serial());
        }
    }

    fn resize_request(
        &mut self,
        _xwm: XwmId,
        window: X11Surface,
        _button: u32,
        resize_edge: ResizeEdge,
    ) {
        let key = AeroWindowKey::X11(window.window_id());
        let edges = x11_resize_edge_to_edges(resize_edge);
        if !edges.any() {
            return;
        }
        if let Some(win) = self.find_window_by_key(&key) {
            let loc = self
                .space
                .element_location(&win)
                .unwrap_or_else(|| window.geometry().loc);
            let sz = window.geometry().size;
            let (orig_max, orig_snap) = self
                .window_meta
                .get(&key)
                .map(|m| (m.maximized, m.snapped))
                .unwrap_or((false, None));
            self.active_resize = Some(ActiveWindowResize::new(
                win,
                edges,
                self.pointer_location,
                Rectangle::new(loc, sz),
                orig_max,
                orig_snap,
                false,
            ));
            self.capture_pointer_for_interactive_op(
                crate::input::BTN_LEFT,
                SERIAL_COUNTER.next_serial(),
            );
            self.mark_dirty();
        }
    }

    fn move_request(&mut self, _xwm: XwmId, window: X11Surface, _button: u32) {
        let key = AeroWindowKey::X11(window.window_id());
        let win = self
            .space
            .elements()
            .find(|w| Self::window_key(w).as_ref() == Some(&key))
            .cloned();
        if let Some(win) = win {
            self.begin_window_drag(win);
        }
    }

    fn allow_selection_access(&mut self, _xwm: XwmId, _selection: SelectionTarget) -> bool {
        true
    }

    fn send_selection(
        &mut self,
        _xwm: XwmId,
        selection: SelectionTarget,
        mime_type: String,
        fd: OwnedFd,
    ) {
        forward_wayland_selection_to_x11(self, selection, mime_type, fd);
    }

    fn new_selection(&mut self, _xwm: XwmId, selection: SelectionTarget, mime_types: Vec<String>) {
        match selection {
            SelectionTarget::Clipboard => {
                set_data_device_selection(&self.display_handle, &self.seat, mime_types, ());
            }
            SelectionTarget::Primary => {
                set_primary_selection(&self.display_handle, &self.seat, mime_types, ());
            }
        }
    }

    fn cleared_selection(&mut self, _xwm: XwmId, selection: SelectionTarget) {
        match selection {
            SelectionTarget::Clipboard => clear_data_device_selection(&self.display_handle, &self.seat),
            SelectionTarget::Primary => clear_primary_selection(&self.display_handle, &self.seat),
        }
    }
}

delegate_xwayland_shell!(Aero7DwmState);

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn test_x11_resize_edge_mapping_all_8_directions() {
        assert_eq!(
            x11_resize_edge_to_edges(ResizeEdge::TopLeft),
            ResizeEdges { top: true, left: true, ..Default::default() }
        );
        assert_eq!(
            x11_resize_edge_to_edges(ResizeEdge::BottomRight),
            ResizeEdges { bottom: true, right: true, ..Default::default() }
        );
        assert_eq!(
            x11_resize_edge_to_edges(ResizeEdge::TopRight),
            ResizeEdges { top: true, right: true, ..Default::default() }
        );
        assert_eq!(
            x11_resize_edge_to_edges(ResizeEdge::BottomLeft),
            ResizeEdges { bottom: true, left: true, ..Default::default() }
        );
        assert!(x11_resize_edge_to_edges(ResizeEdge::Right).right);
        assert!(x11_resize_edge_to_edges(ResizeEdge::Bottom).bottom);
    }

    #[test]
    fn test_clamp_x11_size_respects_icccm_min_max_hints() {
        let clamped = clamp_x11_size(
            Size::from((120, 900)),
            Some(Size::from((320, 240))),
            Some(Size::from((800, 600))),
        );
        assert_eq!(clamped, Size::from((320, 600)));

        let floor = clamp_x11_size(Size::from((10, 10)), None, None);
        assert_eq!(floor, Size::from((64, 48)));
    }

    #[test]
    fn test_x11_net_wm_state_above_below_and_demands_attention() {
        let t0 = Instant::now();
        let mut meta = AeroWindowMeta::default();
        assert_eq!(meta.z_band(), crate::wm::ZBand::Normal);

        // _NET_WM_STATE_ABOVE -> ZBand::Topmost & clears keep_below
        assert!(apply_x11_net_wm_state(&mut meta, X11NetWmStateAtom::Above, X11StateAction::Add, t0));
        assert_eq!(meta.z_band(), crate::wm::ZBand::Topmost);
        assert!(!meta.keep_below);

        // _NET_WM_STATE_BELOW -> sets keep_below & clears Topmost
        assert!(apply_x11_net_wm_state(&mut meta, X11NetWmStateAtom::Below, X11StateAction::Add, t0));
        assert!(meta.keep_below);
        assert_eq!(meta.z_band(), crate::wm::ZBand::Normal);

        // _NET_WM_STATE_DEMANDS_ATTENTION -> starts taskbar flash, Remove clears it!
        assert!(apply_x11_net_wm_state(&mut meta, X11NetWmStateAtom::DemandsAttention, X11StateAction::Add, t0));
        assert!(meta.demands_attention && meta.flash_continuous && meta.flash_remaining == 5);
        assert!(apply_x11_net_wm_state(&mut meta, X11NetWmStateAtom::DemandsAttention, X11StateAction::Toggle, t0));
        assert!(!meta.demands_attention && meta.flash_remaining == 0);
    }
}
