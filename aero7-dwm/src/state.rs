//! Core Aero7 DWM Wayland + XWayland compositor state & full PoC-2/PoC-3 protocol handlers.
//!
//! Supported Wayland / XWayland protocols:
//!   - Core: `wl_compositor`, `wl_shm`, `wl_output`, `xdg_output`, `wl_seat`, `wl_data_device`
//!   - Shell: `xdg_shell`, `zxdg_decoration_manager_v1` (SSD), `zwlr_layer_shell_v1`, `xdg_activation_v1`
//!   - GPU/Sync: `zwp_linux_dmabuf_v1`, `linux-drm-syncobj-v1` (NVIDIA Explicit Sync), `wp_viewporter`, `wp_single_pixel_buffer_v1`
//!   - Input/Clipboard: `zwp_text_input_manager_v3` (CJK IME), `zwp_primary_selection_v1`, XWayland 24.1.9 + bidirectional X11 <-> Wayland clipboard
//!   - Custom Win7 DWM: `aero_dwm_manager_v1` (`DwmExtendFrameIntoClientArea`, `DwmEnableBlurBehindWindow`, colorization)

use std::{
    collections::HashMap,
    ffi::OsString,
    os::unix::io::OwnedFd,
    process::{Child, Command},
    sync::Arc,
    time::Instant,
};

use anyhow::{Context, Result};
use smithay::{
    backend::{
        allocator::dmabuf::Dmabuf,
        drm::DrmDeviceFd,
        renderer::utils::on_commit_buffer_handler,
    },
    delegate_compositor, delegate_data_device, delegate_dmabuf, delegate_drm_syncobj,
    delegate_layer_shell, delegate_output, delegate_primary_selection, delegate_seat,
    delegate_shm, delegate_single_pixel_buffer, delegate_text_input_manager, delegate_viewporter,
    delegate_xdg_activation, delegate_xdg_decoration, delegate_xdg_shell,
    desktop::{LayerSurface as DesktopLayerSurface, PopupKind, PopupManager, Space, Window, WindowSurface, layer_map_for_output},
    input::{Seat, SeatHandler, SeatState, keyboard::XkbConfig, pointer::CursorImageStatus},
    output::Output,
    reexports::{
        calloop::{
            Interest, LoopHandle, LoopSignal, Mode, PostAction, generic::Generic,
        },
        wayland_protocols::xdg::{
            decoration::zv1::server::zxdg_toplevel_decoration_v1::Mode as DecorationMode,
            shell::server::xdg_toplevel,
        },
        wayland_server::{
            Client, Display, DisplayHandle, Resource,
            backend::{ClientData, ClientId, DisconnectReason, ObjectId},
            protocol::{wl_buffer::WlBuffer, wl_output::WlOutput, wl_seat, wl_surface::WlSurface},
        },
    },
    utils::{Logical, Point, Rectangle, SERIAL_COUNTER, Serial, Size},
    wayland::{
        buffer::BufferHandler,
        compositor::{
            CompositorClientState, CompositorHandler, CompositorState, get_parent,
            is_sync_subsurface, with_states,
        },
        dmabuf::{DmabufGlobal, DmabufHandler, DmabufState, ImportNotifier},
        drm_syncobj::{DrmSyncobjHandler, DrmSyncobjState, supports_syncobj_eventfd},
        output::{OutputHandler, OutputManagerState},
        selection::{
            SelectionHandler, SelectionSource, SelectionTarget,
            data_device::{
                ClientDndGrabHandler, DataDeviceHandler, DataDeviceState, ServerDndGrabHandler,
                request_data_device_client_selection,
            },
            primary_selection::{PrimarySelectionHandler, PrimarySelectionState},
        },
        shell::{
            wlr_layer::{Layer, LayerSurface, WlrLayerShellHandler, WlrLayerShellState},
            xdg::{
                PopupSurface, PositionerState, ToplevelSurface, XdgShellHandler, XdgShellState,
                XdgToplevelSurfaceData,
                decoration::{XdgDecorationHandler, XdgDecorationState},
            },
        },
        shm::{ShmHandler, ShmState},
        single_pixel_buffer::SinglePixelBufferState,
        socket::ListeningSocketSource,
        text_input::TextInputManagerState,
        viewporter::ViewporterState,
        xdg_activation::{
            XdgActivationHandler, XdgActivationState, XdgActivationToken, XdgActivationTokenData,
        },
        xwayland_shell::XWaylandShellState,
    },
    xwayland::{X11Wm, XWaylandClientData},
};
use tracing::{debug, info, warn};

use crate::{
    config::{AERO_TASKBAR_H_PX, ResizeEdges, SsdFrameGeometry, SsdHitRegion},
    protocols::aero_dwm::{AeroDwmProtocolState, AeroWindowFlags, ExtendedFrameMargins},
    render::{
        anim::{AeroSnapZone, CaptionHoverGlow, Flip3dState, WindowAnim, WindowVisualTransform},
        shell_ui::{TaskbarSlot, compute_taskbar_slots},
    },
};

/// Per-client Wayland state attached to each connected Wayland client.
#[derive(Default)]
pub struct AeroClientState {
    pub compositor_state: CompositorClientState,
}

impl ClientData for AeroClientState {
    fn initialized(&self, _client_id: ClientId) {}
    fn disconnected(&self, _client_id: ClientId, _reason: DisconnectReason) {}
}

/// Stable identifier unifying native Wayland toplevels and XWayland X11 windows.
#[derive(Debug, Clone, PartialEq, Eq, Hash)]
pub enum AeroWindowKey {
    Wayland(ObjectId),
    X11(u32),
}

/// Per-window metadata managed by Aero7 DWM (SSD status, `aero_dwm_v1` extended glass, animations, glow).
#[derive(Debug, Clone, Default)]
pub struct AeroWindowMeta {
    pub uses_ssd: bool,
    pub extended_margins: ExtendedFrameMargins,
    pub blur_behind: bool,
    pub flags: AeroWindowFlags,
    pub maximized: bool,
    pub snapped: Option<AeroSnapZone>,
    pub minimized: bool,
    pub saved_rect: Option<Rectangle<i32, Logical>>,
    pub hover_glow: CaptionHoverGlow,
    pub anim: Option<WindowAnim>,
}

/// Active interactive drag state for titlebar drags or client `move_request`.
#[derive(Debug, Clone)]
pub struct ActiveWindowDrag {
    pub window: Window,
    pub start_pointer: Point<f64, Logical>,
    pub start_loc: Point<i32, Logical>,
}

/// Active interactive 8-direction SSD border resize state.
#[derive(Debug, Clone)]
pub struct ActiveWindowResize {
    pub window: Window,
    pub edges: ResizeEdges,
    pub start_pointer: Point<f64, Logical>,
    pub start_rect: Rectangle<i32, Logical>,
}

/// Unified compositor state shared by both Winit (nested) and Udev/DRM (bare-metal KMS) backends.
pub struct Aero7DwmState {
    pub start_time: Instant,
    pub last_tick: Instant,
    pub display_handle: DisplayHandle,
    pub loop_handle: LoopHandle<'static, Self>,
    pub loop_signal: LoopSignal,
    pub socket_name: OsString,

    // Wayland protocol globals (PoC-0..PoC-3)
    pub compositor_state: CompositorState,
    pub xdg_shell_state: XdgShellState,
    #[allow(dead_code)]
    pub xdg_decoration_state: XdgDecorationState,
    pub layer_shell_state: WlrLayerShellState,
    pub xdg_activation_state: XdgActivationState,
    #[allow(dead_code)]
    pub text_input_state: TextInputManagerState,
    pub primary_selection_state: PrimarySelectionState,
    #[allow(dead_code)]
    pub viewporter_state: ViewporterState,
    #[allow(dead_code)]
    pub single_pixel_buffer_state: SinglePixelBufferState,
    pub shm_state: ShmState,
    #[allow(dead_code)]
    pub output_manager_state: OutputManagerState,
    pub seat_state: SeatState<Self>,
    pub data_device_state: DataDeviceState,
    pub dmabuf_state: DmabufState,
    pub dmabuf_global: Option<DmabufGlobal>,
    pub drm_syncobj_state: Option<DrmSyncobjState>,
    pub aero_dwm_protocol: AeroDwmProtocolState,
    pub xwayland_shell_state: XWaylandShellState,

    // XWayland state
    pub xwm: Option<X11Wm>,
    pub xdisplay: Option<u32>,

    // Window & Shell state (PoC-2)
    pub space: Space<Window>,
    pub popups: PopupManager,
    pub seat: Seat<Self>,
    pub pointer_location: Point<f64, Logical>,
    pub cursor_status: CursorImageStatus,
    pub window_meta: HashMap<AeroWindowKey, AeroWindowMeta>,
    pub active_drag: Option<ActiveWindowDrag>,
    pub active_resize: Option<ActiveWindowResize>,
    pub snap_preview: Option<AeroSnapZone>,
    pub flip3d: Flip3dState,
    pub start_menu_open: bool,
    pub show_desktop_active: bool,
    pub hovered_taskbar_window: Option<AeroWindowKey>,
    pub cascade_index: i32,
    pub pending_spawn_cmds: Vec<Vec<String>>,
    pub spawned_children: Vec<Child>,

    pub dmabuf_import_ok: bool,
    pub frame_count: u64,
}

impl Aero7DwmState {
    pub fn new(
        display: Display<Self>,
        loop_handle: &LoopHandle<'static, Self>,
        loop_signal: LoopSignal,
        requested_socket: Option<&str>,
    ) -> Result<Self> {
        let dh = display.handle();

        let listening_socket = match requested_socket {
            Some(name) => ListeningSocketSource::with_name(name)
                .with_context(|| format!("failed to bind Wayland socket `{name}`"))?,
            None => ListeningSocketSource::new_auto()
                .context("failed to bind auto Wayland socket")?,
        };
        let socket_name = listening_socket.socket_name().to_os_string();
        info!(socket = ?socket_name, "Listening on Wayland socket");

        loop_handle
            .insert_source(listening_socket, move |client_stream, _, state| {
                if let Err(err) = state
                    .display_handle
                    .insert_client(client_stream, Arc::new(AeroClientState::default()))
                {
                    warn!(?err, "Error inserting new Wayland client");
                }
            })
            .map_err(|e| anyhow::anyhow!("failed to insert Wayland listening socket: {e}"))?;

        let display_source = Generic::new(display, Interest::READ, Mode::Level);
        loop_handle
            .insert_source(display_source, |_, display, state| {
                // SAFETY: display is owned by this calloop source and never dropped while registered
                unsafe {
                    if let Err(err) = display.get_mut().dispatch_clients(state) {
                        warn!(?err, "Wayland display dispatch error");
                    }
                }
                Ok(PostAction::Continue)
            })
            .map_err(|e| anyhow::anyhow!("failed to insert Wayland display source: {e}"))?;

        let compositor_state = CompositorState::new::<Self>(&dh);
        let xdg_shell_state = XdgShellState::new::<Self>(&dh);
        let xdg_decoration_state = XdgDecorationState::new::<Self>(&dh);
        let layer_shell_state = WlrLayerShellState::new::<Self>(&dh);
        let xdg_activation_state = XdgActivationState::new::<Self>(&dh);
        let text_input_state = TextInputManagerState::new::<Self>(&dh);
        let primary_selection_state = PrimarySelectionState::new::<Self>(&dh);
        let viewporter_state = ViewporterState::new::<Self>(&dh);
        let single_pixel_buffer_state = SinglePixelBufferState::new::<Self>(&dh);
        let shm_state = ShmState::new::<Self>(&dh, vec![]);
        let output_manager_state = OutputManagerState::new_with_xdg_output::<Self>(&dh);
        let data_device_state = DataDeviceState::new::<Self>(&dh);
        let dmabuf_state = DmabufState::new();
        let aero_dwm_protocol = AeroDwmProtocolState::new(&dh);
        let xwayland_shell_state = XWaylandShellState::new::<Self>(&dh);

        info!("Advertised PoC-3 Wayland ecosystem globals (text-input-v3, wlr-layer-shell, xdg-activation, primary-selection, viewporter, single-pixel-buffer)");

        let mut seat_state = SeatState::new();
        let mut seat = seat_state.new_wl_seat(&dh, "seat0");
        seat.add_keyboard(XkbConfig::default(), 250, 25)
            .context("failed to initialize XKB keyboard")?;
        seat.add_pointer();

        let now = Instant::now();
        Ok(Self {
            start_time: now,
            last_tick: now,
            display_handle: dh,
            loop_handle: loop_handle.clone(),
            loop_signal,
            socket_name,
            compositor_state,
            xdg_shell_state,
            xdg_decoration_state,
            layer_shell_state,
            xdg_activation_state,
            text_input_state,
            primary_selection_state,
            viewporter_state,
            single_pixel_buffer_state,
            shm_state,
            output_manager_state,
            seat_state,
            data_device_state,
            dmabuf_state,
            dmabuf_global: None,
            drm_syncobj_state: None,
            aero_dwm_protocol,
            xwayland_shell_state,
            xwm: None,
            xdisplay: None,
            space: Space::default(),
            popups: PopupManager::default(),
            seat,
            pointer_location: Point::from((420.0, 260.0)),
            cursor_status: CursorImageStatus::default_named(),
            window_meta: HashMap::new(),
            active_drag: None,
            active_resize: None,
            snap_preview: None,
            flip3d: Flip3dState::default(),
            start_menu_open: false,
            show_desktop_active: false,
            hovered_taskbar_window: None,
            cascade_index: 0,
            pending_spawn_cmds: Vec::new(),
            spawned_children: Vec::new(),
            dmabuf_import_ok: true,
            frame_count: 0,
        })
    }

    /// Advance per-frame animations: 225ms/1000ms caption glow, window morphs, and Flip 3D camera.
    pub fn tick_animations(&mut self) {
        let now = Instant::now();
        let dt_ms = now
            .saturating_duration_since(self.last_tick)
            .as_secs_f32()
            * 1000.0;
        self.last_tick = now;

        self.flip3d.step(dt_ms);

        // Determine which caption button (if any) is hovered on the topmost hit SSD window
        let hovered_btn: Option<(AeroWindowKey, usize)> = if !self.start_menu_open && !self.flip3d.active {
            self.window_under_with_ssd(self.pointer_location).and_then(|(w, _, reg)| {
                let k = Self::window_key(&w)?;
                match reg {
                    SsdHitRegion::MinimizeButton => Some((k, 0)),
                    SsdHitRegion::MaximizeButton => Some((k, 1)),
                    SsdHitRegion::CloseButton => Some((k, 2)),
                    _ => None,
                }
            })
        } else {
            None
        };

        for (key, meta) in self.window_meta.iter_mut() {
            let h_idx = hovered_btn
                .as_ref()
                .and_then(|(hk, idx)| if hk == key { Some(*idx) } else { None });
            meta.hover_glow.step(h_idx, dt_ms);

            if let Some(ref anim) = meta.anim {
                if anim.evaluate(now).finished {
                    meta.anim = None;
                }
            }
        }
    }

    pub fn window_anim_transform(&self, key: &AeroWindowKey, now: Instant) -> Option<WindowVisualTransform> {
        self.window_meta
            .get(key)
            .and_then(|m| m.anim.as_ref())
            .map(|a| a.evaluate(now))
    }

    pub fn window_hover_glow(&self, window: &Window) -> [f32; 3] {
        Self::window_key(window)
            .and_then(|k| self.window_meta.get(&k))
            .map(|m| m.hover_glow.values)
            .unwrap_or([0.0, 0.0, 0.0])
    }

    pub fn compute_current_taskbar_slots(&self) -> Vec<TaskbarSlot> {
        let out = self.primary_output_size();
        let focused = self.focused_window_key();
        let items: Vec<(AeroWindowKey, String, bool, bool)> = self
            .space
            .elements()
            .filter_map(|w| {
                let k = Self::window_key(w)?;
                let skip = self.window_meta.get(&k).map(|m| m.flags.skip_taskbar).unwrap_or(false);
                if skip {
                    return None;
                }
                let active = focused.as_ref() == Some(&k) && !self.is_window_minimized(w);
                Some((k, self.window_title(w), active, self.is_window_minimized(w)))
            })
            .collect();
        compute_taskbar_slots(out, &items, self.pointer_location)
    }

    pub fn init_drm_syncobj(&mut self, drm_fd: DrmDeviceFd) -> bool {
        let supported = supports_syncobj_eventfd(&drm_fd);
        if supported {
            let syncobj_state = DrmSyncobjState::new::<Self>(&self.display_handle, drm_fd);
            self.drm_syncobj_state = Some(syncobj_state);
            info!("Enabled linux-drm-syncobj-v1 Explicit Sync (DRM syncobj eventfd supported)");
            true
        } else {
            warn!("DRM device does not advertise syncobj eventfd; explicit sync disabled");
            false
        }
    }

    pub fn window_key(window: &Window) -> Option<AeroWindowKey> {
        match window.underlying_surface() {
            WindowSurface::Wayland(t) => Some(AeroWindowKey::Wayland(t.wl_surface().id())),
            WindowSurface::X11(x) => Some(AeroWindowKey::X11(x.window_id())),
        }
    }

    pub fn window_wl_surface(window: &Window) -> Option<WlSurface> {
        match window.underlying_surface() {
            WindowSurface::Wayland(t) => Some(t.wl_surface().clone()),
            WindowSurface::X11(x) => x.wl_surface(),
        }
    }

    pub fn window_title(&self, window: &Window) -> String {
        match window.underlying_surface() {
            WindowSurface::Wayland(t) => with_states(t.wl_surface(), |states| {
                states
                    .data_map
                    .get::<XdgToplevelSurfaceData>()
                    .and_then(|d| {
                        let guard = d.lock().ok()?;
                        guard
                            .title
                            .clone()
                            .filter(|s| !s.trim().is_empty())
                            .or_else(|| guard.app_id.clone().filter(|s| !s.trim().is_empty()))
                    })
                    .unwrap_or_else(|| "Aero7 Window".to_string())
            }),
            WindowSurface::X11(x) => {
                let t = x.title();
                if !t.trim().is_empty() {
                    t
                } else {
                    let c = x.class();
                    if !c.trim().is_empty() {
                        c
                    } else {
                        "X11 Application".to_string()
                    }
                }
            }
        }
    }

    pub fn set_surface_extended_frame(&mut self, surface: &WlSurface, margins: ExtendedFrameMargins) {
        let key = AeroWindowKey::Wayland(surface.id());
        self.window_meta.entry(key).or_default().extended_margins = margins;
    }

    pub fn set_surface_blur_behind(&mut self, surface: &WlSurface, enabled: bool) {
        let key = AeroWindowKey::Wayland(surface.id());
        self.window_meta.entry(key).or_default().blur_behind = enabled;
    }

    pub fn set_surface_window_flags(&mut self, surface: &WlSurface, flags: AeroWindowFlags) {
        let key = AeroWindowKey::Wayland(surface.id());
        self.window_meta.entry(key).or_default().flags = flags;
    }

    pub fn window_uses_ssd(&self, window: &Window) -> bool {
        Self::window_key(window)
            .and_then(|k| self.window_meta.get(&k))
            .map(|m| m.uses_ssd)
            .unwrap_or(false)
    }

    pub fn window_needs_glass(&self, window: &Window) -> bool {
        Self::window_key(window)
            .and_then(|k| self.window_meta.get(&k))
            .map(|m| m.uses_ssd || m.extended_margins.is_active() || m.blur_behind)
            .unwrap_or(false)
    }

    pub fn window_extended_margins(&self, window: &Window, client_size: Size<i32, Logical>) -> [f32; 4] {
        Self::window_key(window)
            .and_then(|k| self.window_meta.get(&k))
            .map(|m| {
                if m.blur_behind && !m.extended_margins.is_active() {
                    [
                        client_size.w as f32,
                        client_size.w as f32,
                        client_size.h as f32,
                        client_size.h as f32,
                    ]
                } else {
                    m.extended_margins.resolved_for_client(client_size.w, client_size.h)
                }
            })
            .unwrap_or([0.0, 0.0, 0.0, 0.0])
    }

    pub fn window_custom_corner_radius(&self, window: &Window) -> Option<f32> {
        Self::window_key(window)
            .and_then(|k| self.window_meta.get(&k))
            .and_then(|m| m.flags.custom_corner_radius)
            .map(|r| r as f32)
    }

    pub fn is_window_minimized(&self, window: &Window) -> bool {
        Self::window_key(window)
            .and_then(|k| self.window_meta.get(&k))
            .map(|m| m.minimized)
            .unwrap_or(false)
    }

    pub fn focused_wl_surface(&self) -> Option<WlSurface> {
        self.seat.get_keyboard().and_then(|kbd| kbd.current_focus())
    }

    pub fn focused_window_key(&self) -> Option<AeroWindowKey> {
        let focused = self.focused_wl_surface()?;
        for win in self.space.elements() {
            if Self::window_wl_surface(win).as_ref() == Some(&focused) {
                return Self::window_key(win);
            }
        }
        None
    }

    pub fn primary_output_size(&self) -> Size<i32, Logical> {
        self.space
            .outputs()
            .next()
            .and_then(|o| self.space.output_geometry(o))
            .map(|r| r.size)
            .unwrap_or_else(|| Size::from((1600, 960)))
    }

    pub fn find_window_by_key(&self, key: &AeroWindowKey) -> Option<Window> {
        self.space
            .elements()
            .find(|w| Self::window_key(w).as_ref() == Some(key))
            .cloned()
    }

    pub fn focus_window(&mut self, window: &Window, serial: Serial) {
        let target_key = Self::window_key(window);
        let was_minimized = target_key
            .as_ref()
            .and_then(|k| self.window_meta.get(k))
            .map(|m| m.minimized)
            .unwrap_or(false);

        let out_h = self.primary_output_size().h;
        if let Some(ref k) = target_key {
            if let Some(meta) = self.window_meta.get_mut(k) {
                meta.minimized = false;
                if was_minimized {
                    let cur_loc = self.space.element_location(window).unwrap_or_else(|| Point::from((140, 100)));
                    let cur_sz = window.geometry().size;
                    let slot = Rectangle::new(
                        Point::from((120, out_h - AERO_TASKBAR_H_PX)),
                        Size::from((160, 40)),
                    );
                    meta.anim = Some(WindowAnim::minimize(Rectangle::new(cur_loc, cur_sz), slot, false));
                }
            }
        }
        self.show_desktop_active = false;
        self.space.raise_element(window, true);
        if let Some(x11) = window.x11_surface() {
            if let Some(ref mut xwm) = self.xwm {
                let _ = xwm.raise_window(x11);
            }
        }
        let surface = Self::window_wl_surface(window);

        let all_windows: Vec<Window> = self.space.elements().cloned().collect();
        for w in &all_windows {
            let active = Self::window_key(w) == target_key;
            match w.underlying_surface() {
                WindowSurface::Wayland(tl) => {
                    tl.with_pending_state(|st| {
                        if active {
                            st.states.set(xdg_toplevel::State::Activated);
                        } else {
                            st.states.unset(xdg_toplevel::State::Activated);
                        }
                    });
                    tl.send_pending_configure();
                }
                WindowSurface::X11(x) => {
                    let _ = x.set_activated(active);
                }
            }
        }

        if let Some(kbd) = self.seat.get_keyboard() {
            kbd.set_focus(self, surface, serial);
        }
    }

    pub fn cycle_focus(&mut self, serial: Serial) {
        let windows: Vec<Window> = self.space.elements().cloned().collect();
        if windows.len() < 2 {
            if let Some(w) = windows.first() {
                self.focus_window(w, serial);
            }
            return;
        }
        if let Some(next_win) = windows.first().cloned() {
            self.focus_window(&next_win, serial);
        }
    }

    pub fn close_window(&self, window: &Window) {
        match window.underlying_surface() {
            WindowSurface::Wayland(tl) => tl.send_close(),
            WindowSurface::X11(x) => {
                let _ = x.close();
            }
        }
    }

    pub fn close_focused_window(&self) {
        let Some(focused_key) = self.focused_window_key() else {
            return;
        };
        if let Some(w) = self.find_window_by_key(&focused_key) {
            self.close_window(&w);
        }
    }

    /// Apply a geometry change (Maximize / Restore / Aero Snap) with smooth 200ms DWM RectMorph!
    pub fn apply_window_rect(
        &mut self,
        window: &Window,
        target: Rectangle<i32, Logical>,
        maximized: bool,
        snapped: Option<AeroSnapZone>,
    ) {
        let Some(key) = Self::window_key(window) else {
            return;
        };
        let cur_loc = self
            .space
            .element_location(window)
            .unwrap_or_else(|| Point::from((120, 96)));
        let bbox = window.geometry();
        let cur_size = if bbox.size.w > 0 && bbox.size.h > 0 {
            bbox.size
        } else {
            Size::from((640, 420))
        };
        let from_rect = Rectangle::new(cur_loc, cur_size);

        let meta = self.window_meta.entry(key).or_default();
        if (maximized || snapped.is_some()) && !meta.maximized && meta.snapped.is_none() {
            meta.saved_rect = Some(from_rect);
        }
        meta.maximized = maximized;
        meta.snapped = snapped;
        meta.anim = Some(WindowAnim::morph(from_rect, target));

        self.space.map_element(window.clone(), target.loc, true);
        match window.underlying_surface() {
            WindowSurface::Wayland(tl) => {
                tl.with_pending_state(|st| {
                    if maximized {
                        st.states.set(xdg_toplevel::State::Maximized);
                    } else {
                        st.states.unset(xdg_toplevel::State::Maximized);
                    }
                    st.size = Some(target.size);
                });
                tl.send_configure();
            }
            WindowSurface::X11(x) => {
                let _ = x.set_maximized(maximized);
                let _ = x.configure(target);
            }
        }
    }

    pub fn snap_window(&mut self, window: &Window, zone: AeroSnapZone) {
        let out = self.primary_output_size();
        let uses_ssd = self.window_uses_ssd(window);
        let target = zone.client_rect(out, uses_ssd);
        let is_max = zone == AeroSnapZone::Maximize;
        self.apply_window_rect(window, target, is_max, if is_max { None } else { Some(zone) });
        info!(?zone, ?target, "Aero Snap applied with 200ms DWM morph");
    }

    pub fn toggle_maximize_window(&mut self, window: &Window) {
        let Some(key) = Self::window_key(window) else {
            return;
        };
        let is_max = self.window_meta.get(&key).map(|m| m.maximized).unwrap_or(false);
        if !is_max {
            self.snap_window(window, AeroSnapZone::Maximize);
        } else {
            let restore = self
                .window_meta
                .get_mut(&key)
                .and_then(|m| m.saved_rect.take())
                .unwrap_or_else(|| Rectangle::new(Point::from((140, 100)), Size::from((920, 600))));
            self.apply_window_rect(window, restore, false, None);
            info!(?restore, "Window restored with 200ms DWM morph");
        }
    }

    /// Win7 2-stage `Win+Down`: restore if maximized/snapped, else minimize!
    pub fn restore_or_minimize_window(&mut self, window: &Window) {
        let Some(key) = Self::window_key(window) else {
            return;
        };
        let (is_max, is_snapped) = self
            .window_meta
            .get(&key)
            .map(|m| (m.maximized, m.snapped.is_some()))
            .unwrap_or((false, false));
        if is_max || is_snapped {
            let restore = self
                .window_meta
                .get_mut(&key)
                .and_then(|m| m.saved_rect.take())
                .unwrap_or_else(|| Rectangle::new(Point::from((140, 100)), Size::from((920, 600))));
            self.apply_window_rect(window, restore, false, None);
        } else {
            self.minimize_window(window);
        }
    }

    pub fn minimize_window(&mut self, window: &Window) {
        let cur_loc = self
            .space
            .element_location(window)
            .unwrap_or_else(|| Point::from((120, 96)));
        let cur_sz = window.geometry().size;
        let out = self.primary_output_size();
        let slot = Rectangle::new(
            Point::from((120, out.h - AERO_TASKBAR_H_PX)),
            Size::from((150, 40)),
        );
        if let Some(k) = Self::window_key(window) {
            let meta = self.window_meta.entry(k).or_default();
            meta.minimized = true;
            meta.anim = Some(WindowAnim::minimize(Rectangle::new(cur_loc, cur_sz), slot, true));
        }
        let next = self
            .space
            .elements()
            .rev()
            .find(|w| *w != window && !self.is_window_minimized(w))
            .cloned();
        if let Some(kbd) = self.seat.get_keyboard() {
            let surf = next.and_then(|w| Self::window_wl_surface(&w));
            kbd.set_focus(self, surf, SERIAL_COUNTER.next_serial());
        }
    }

    pub fn toggle_show_desktop(&mut self) {
        if !self.show_desktop_active {
            self.show_desktop_active = true;
            for meta in self.window_meta.values_mut() {
                meta.minimized = true;
            }
            if let Some(kbd) = self.seat.get_keyboard() {
                kbd.set_focus(self, None, SERIAL_COUNTER.next_serial());
            }
        } else {
            self.show_desktop_active = false;
            for meta in self.window_meta.values_mut() {
                meta.minimized = false;
            }
            if let Some(top) = self.space.elements().last().cloned() {
                self.focus_window(&top, SERIAL_COUNTER.next_serial());
            }
        }
    }

    pub fn toggle_flip3d(&mut self) {
        let n = self.space.elements().count();
        if n == 0 {
            return;
        }
        if self.flip3d.active {
            self.flip3d.cycle(1, n);
        } else {
            self.start_menu_open = false;
            self.flip3d.open(n);
            info!(windows = n, "Opened hardware 3D Perspective Flip 3D");
        }
    }

    pub fn confirm_flip3d(&mut self, serial: Serial) {
        if !self.flip3d.active {
            return;
        }
        let all: Vec<Window> = self.space.elements().cloned().collect();
        let chosen = all.get(self.flip3d.selected_idx).cloned();
        self.flip3d.close();
        if let Some(w) = chosen {
            self.focus_window(&w, serial);
        }
    }

    pub fn window_under_with_ssd(
        &self,
        pt: Point<f64, Logical>,
    ) -> Option<(Window, SsdFrameGeometry, SsdHitRegion)> {
        for win in self.space.elements().rev() {
            if self.is_window_minimized(win) {
                continue;
            }
            let Some(loc) = self.space.element_location(win) else {
                continue;
            };
            let bbox = win.geometry();
            let size = if bbox.size.w > 0 && bbox.size.h > 0 {
                bbox.size
            } else {
                Size::from((640, 420))
            };
            let geo = SsdFrameGeometry::from_client_rect(loc, size);
            let region = if self.window_uses_ssd(win) {
                geo.hit_test(pt)
            } else if geo.client.contains(Point::from((pt.x.floor() as i32, pt.y.floor() as i32))) {
                SsdHitRegion::ClientArea
            } else {
                SsdHitRegion::Outside
            };
            if region != SsdHitRegion::Outside {
                return Some((win.clone(), geo, region));
            }
        }
        None
    }

    pub fn queue_spawn_commands(&mut self, cmds: &[Vec<String>]) {
        self.pending_spawn_cmds.extend(cmds.iter().cloned());
    }

    pub fn flush_pending_spawns(&mut self) {
        let cmds: Vec<Vec<String>> = self.pending_spawn_cmds.drain(..).collect();
        for argv in &cmds {
            self.spawn_client_command(argv);
        }
    }

    pub fn spawn_client_command(&mut self, argv: &[String]) {
        let Some((prog, args)) = argv.split_first() else {
            return;
        };
        let mut cmd = Command::new(prog);
        cmd.args(args)
            .env("WAYLAND_DISPLAY", &self.socket_name)
            .env("GDK_BACKEND", "wayland")
            .env("QT_QPA_PLATFORM", "wayland")
            .env("MOZ_ENABLE_WAYLAND", "1")
            .env("SDL_VIDEODRIVER", "wayland")
            .env("XDG_SESSION_TYPE", "wayland");

        if let Some(dpy) = self.xdisplay {
            cmd.env("DISPLAY", format!(":{dpy}"));
        } else {
            cmd.env_remove("DISPLAY");
        }

        match cmd.spawn() {
            Ok(child) => {
                info!(
                    pid = child.id(),
                    prog = %prog,
                    socket = ?self.socket_name,
                    xdisplay = ?self.xdisplay,
                    "Spawned client"
                );
                self.spawned_children.push(child);
            }
            Err(err) => {
                warn!(?err, prog = %prog, "Failed to spawn client");
            }
        }
    }

    pub fn cleanup_children(&mut self) {
        for mut child in self.spawned_children.drain(..) {
            let _ = child.kill();
            let _ = child.wait();
        }
    }

    pub fn next_cascade_location(&mut self) -> Point<i32, Logical> {
        let out = self.primary_output_size();
        let idx = self.cascade_index;
        self.cascade_index = (self.cascade_index + 1) % 6;
        let step_x = (out.w / 6).clamp(180, 340);
        let step_y = (out.h / 14).clamp(52, 92);
        let x = (76 + idx * step_x).min((out.w - 580).max(40));
        let y = (74 + idx * step_y).min((out.h - 420).max(56));
        Point::from((x, y))
    }

    pub fn flush_clients(&mut self) {
        self.space.refresh();
        self.popups.cleanup();
        let _ = self.display_handle.flush_clients();
    }
}

impl Drop for Aero7DwmState {
    fn drop(&mut self) {
        self.cleanup_children();
    }
}

// ============================================================================
// Smithay Protocol Handler Implementations (PoC-0..PoC-3)
// ============================================================================

impl CompositorHandler for Aero7DwmState {
    fn compositor_state(&mut self) -> &mut CompositorState {
        &mut self.compositor_state
    }

    fn client_compositor_state<'a>(&self, client: &'a Client) -> &'a CompositorClientState {
        if let Some(xwl) = client.get_data::<XWaylandClientData>() {
            return &xwl.compositor_state;
        }
        &client
            .get_data::<AeroClientState>()
            .expect("AeroClientState missing on client")
            .compositor_state
    }

    fn commit(&mut self, surface: &WlSurface) {
        on_commit_buffer_handler::<Self>(surface);
        if !is_sync_subsurface(surface) {
            let mut root = surface.clone();
            while let Some(parent) = get_parent(&root) {
                root = parent;
            }
            let win = self
                .space
                .elements()
                .find(|w| Self::window_wl_surface(w).as_ref() == Some(&root))
                .cloned();
            if let Some(window) = win {
                window.on_commit();
                if let Some(tl) = window.toplevel() {
                    let initial_configure_sent = with_states(surface, |states| {
                        states
                            .data_map
                            .get::<XdgToplevelSurfaceData>()
                            .map(|d| d.lock().unwrap_or_else(|e| e.into_inner()).initial_configure_sent)
                            .unwrap_or(true)
                    });
                    if !initial_configure_sent {
                        tl.send_configure();
                    }
                }
            } else {
                // Handle layer-shell surface commits cleanly
                let outputs: Vec<Output> = self.space.outputs().cloned().collect();
                for out in outputs {
                    let mut map = layer_map_for_output(&out);
                    if let Some(layer) = map.layer_for_surface(surface, smithay::desktop::WindowSurfaceType::TOPLEVEL).cloned() {
                        let initial = with_states(surface, |states| {
                            states
                                .data_map
                                .get::<smithay::wayland::shell::wlr_layer::LayerSurfaceData>()
                                .map(|d| d.lock().unwrap_or_else(|e| e.into_inner()).initial_configure_sent)
                                .unwrap_or(true)
                        });
                        if !initial {
                            layer.layer_surface().send_configure();
                        }
                        map.arrange();
                    }
                }
            }
        }
        self.popups.commit(surface);
    }
}

impl BufferHandler for Aero7DwmState {
    fn buffer_destroyed(&mut self, _buffer: &WlBuffer) {}
}

impl ShmHandler for Aero7DwmState {
    fn shm_state(&self) -> &ShmState {
        &self.shm_state
    }
}

impl DmabufHandler for Aero7DwmState {
    fn dmabuf_state(&mut self) -> &mut DmabufState {
        &mut self.dmabuf_state
    }

    fn dmabuf_imported(
        &mut self,
        _global: &DmabufGlobal,
        _dmabuf: Dmabuf,
        notifier: ImportNotifier,
    ) {
        if self.dmabuf_import_ok {
            let _ = notifier.successful::<Self>();
        } else {
            notifier.failed();
        }
    }
}

impl DrmSyncobjHandler for Aero7DwmState {
    fn drm_syncobj_state(&mut self) -> Option<&mut DrmSyncobjState> {
        self.drm_syncobj_state.as_mut()
    }
}

impl XdgShellHandler for Aero7DwmState {
    fn xdg_shell_state(&mut self) -> &mut XdgShellState {
        &mut self.xdg_shell_state
    }

    fn new_toplevel(&mut self, surface: ToplevelSurface) {
        let key = AeroWindowKey::Wayland(surface.wl_surface().id());
        let window = Window::new_wayland_window(surface.clone());
        let loc = self.next_cascade_location();

        let meta = self.window_meta.entry(key).or_default();
        meta.anim = Some(WindowAnim::opening());
        self.space.map_element(window.clone(), loc, true);

        surface.with_pending_state(|st| {
            st.decoration_mode = Some(DecorationMode::ServerSide);
            st.states.set(xdg_toplevel::State::Activated);
        });
        surface.send_configure();

        let serial = SERIAL_COUNTER.next_serial();
        self.focus_window(&window, serial);
        info!(?loc, "Mapped new XDG toplevel (with 175ms DWM opening spring)");
    }

    fn toplevel_destroyed(&mut self, surface: ToplevelSurface) {
        let key = AeroWindowKey::Wayland(surface.wl_surface().id());
        self.window_meta.remove(&key);
        if let Some(drag) = &self.active_drag {
            if Self::window_key(&drag.window).as_ref() == Some(&key) {
                self.active_drag = None;
            }
        }
        if let Some(res) = &self.active_resize {
            if Self::window_key(&res.window).as_ref() == Some(&key) {
                self.active_resize = None;
            }
        }
        if let Some(win) = self.find_window_by_key(&key) {
            self.space.unmap_elem(&win);
        }
        if let Some(next_top) = self.space.elements().last().cloned() {
            self.focus_window(&next_top, SERIAL_COUNTER.next_serial());
        }
    }

    fn new_popup(&mut self, surface: PopupSurface, _positioner: PositionerState) {
        if let Err(err) = self.popups.track_popup(PopupKind::Xdg(surface.clone())) {
            debug!(?err, "Failed to track XDG popup");
        }
        if let Err(err) = surface.send_configure() {
            debug!(?err, "Failed to send popup configure");
        }
    }

    fn grab(&mut self, _surface: PopupSurface, _seat: wl_seat::WlSeat, _serial: Serial) {}

    fn reposition_request(
        &mut self,
        surface: PopupSurface,
        positioner: PositionerState,
        token: u32,
    ) {
        surface.with_pending_state(|state| {
            state.geometry = positioner.get_geometry();
            state.positioner = positioner;
        });
        surface.send_repositioned(token);
    }

    fn move_request(&mut self, surface: ToplevelSurface, _seat: wl_seat::WlSeat, _serial: Serial) {
        let key = AeroWindowKey::Wayland(surface.wl_surface().id());
        if let Some(win) = self.find_window_by_key(&key) {
            if let Some(start_loc) = self.space.element_location(&win) {
                self.active_drag = Some(ActiveWindowDrag {
                    window: win,
                    start_pointer: self.pointer_location,
                    start_loc,
                });
            }
        }
    }

    fn maximize_request(&mut self, surface: ToplevelSurface) {
        let key = AeroWindowKey::Wayland(surface.wl_surface().id());
        if let Some(win) = self.find_window_by_key(&key) {
            let already = self.window_meta.get(&key).map(|m| m.maximized).unwrap_or(false);
            if !already {
                self.toggle_maximize_window(&win);
            }
        }
    }

    fn unmaximize_request(&mut self, surface: ToplevelSurface) {
        let key = AeroWindowKey::Wayland(surface.wl_surface().id());
        if let Some(win) = self.find_window_by_key(&key) {
            let already = self.window_meta.get(&key).map(|m| m.maximized).unwrap_or(false);
            if already {
                self.toggle_maximize_window(&win);
            }
        }
    }

    fn minimize_request(&mut self, surface: ToplevelSurface) {
        let key = AeroWindowKey::Wayland(surface.wl_surface().id());
        if let Some(win) = self.find_window_by_key(&key) {
            self.minimize_window(&win);
        }
    }
}

impl XdgDecorationHandler for Aero7DwmState {
    fn new_decoration(&mut self, toplevel: ToplevelSurface) {
        let key = AeroWindowKey::Wayland(toplevel.wl_surface().id());
        self.window_meta.entry(key).or_default().uses_ssd = true;
        toplevel.with_pending_state(|state| {
            state.decoration_mode = Some(DecorationMode::ServerSide);
        });
        toplevel.send_configure();
        info!("xdg-decoration negotiated ServerSide (native FBO frosted glass SSD enabled)");
    }

    fn request_mode(&mut self, toplevel: ToplevelSurface, _mode: DecorationMode) {
        let key = AeroWindowKey::Wayland(toplevel.wl_surface().id());
        self.window_meta.entry(key).or_default().uses_ssd = true;
        toplevel.with_pending_state(|state| {
            state.decoration_mode = Some(DecorationMode::ServerSide);
        });
        toplevel.send_configure();
    }

    fn unset_mode(&mut self, toplevel: ToplevelSurface) {
        let key = AeroWindowKey::Wayland(toplevel.wl_surface().id());
        self.window_meta.entry(key).or_default().uses_ssd = true;
        toplevel.with_pending_state(|state| {
            state.decoration_mode = Some(DecorationMode::ServerSide);
        });
        toplevel.send_configure();
    }
}

impl WlrLayerShellHandler for Aero7DwmState {
    fn shell_state(&mut self) -> &mut WlrLayerShellState {
        &mut self.layer_shell_state
    }

    fn new_layer_surface(
        &mut self,
        surface: LayerSurface,
        output: Option<WlOutput>,
        _layer: Layer,
        namespace: String,
    ) {
        let target_output = output
            .as_ref()
            .and_then(Output::from_resource)
            .or_else(|| self.space.outputs().next().cloned());
        if let Some(out) = target_output {
            let mut map = layer_map_for_output(&out);
            let _ = map.map_layer(&DesktopLayerSurface::new(surface.clone(), namespace.clone()));
            map.arrange();
            surface.send_configure();
            info!(namespace = %namespace, "Mapped wlr-layer-shell surface");
        }
    }

    fn layer_destroyed(&mut self, surface: LayerSurface) {
        let outputs: Vec<Output> = self.space.outputs().cloned().collect();
        for out in outputs {
            let mut map = layer_map_for_output(&out);
            let found = map
                .layers()
                .find(|l| l.layer_surface() == &surface)
                .cloned();
            if let Some(layer) = found {
                map.unmap_layer(&layer);
            }
        }
    }
}

impl XdgActivationHandler for Aero7DwmState {
    fn activation_state(&mut self) -> &mut XdgActivationState {
        &mut self.xdg_activation_state
    }

    fn request_activation(
        &mut self,
        token: XdgActivationToken,
        _token_data: XdgActivationTokenData,
        surface: WlSurface,
    ) {
        let key = AeroWindowKey::Wayland(surface.id());
        if let Some(win) = self.find_window_by_key(&key) {
            self.focus_window(&win, SERIAL_COUNTER.next_serial());
            info!("xdg-activation raised & focused requested client window");
        }
        self.xdg_activation_state.remove_token(&token);
    }
}

impl SeatHandler for Aero7DwmState {
    type KeyboardFocus = WlSurface;
    type PointerFocus = WlSurface;
    type TouchFocus = WlSurface;

    fn seat_state(&mut self) -> &mut SeatState<Self> {
        &mut self.seat_state
    }

    fn focus_changed(&mut self, _seat: &Seat<Self>, _focused: Option<&WlSurface>) {}

    fn cursor_image(&mut self, _seat: &Seat<Self>, image: CursorImageStatus) {
        self.cursor_status = image;
    }
}

/// Bidirectional Wayland <-> XWayland clipboard selection handler (PoC-3!).
impl SelectionHandler for Aero7DwmState {
    type SelectionUserData = ();

    fn new_selection(
        &mut self,
        ty: SelectionTarget,
        source: Option<SelectionSource>,
        _seat: Seat<Self>,
    ) {
        if let Some(ref mut xwm) = self.xwm {
            let mimes = source.map(|s| s.mime_types());
            let _ = xwm.new_selection(ty, mimes);
        }
    }

    fn send_selection(
        &mut self,
        ty: SelectionTarget,
        mime_type: String,
        fd: OwnedFd,
        _seat: Seat<Self>,
        _user_data: &Self::SelectionUserData,
    ) {
        if let Some(ref mut xwm) = self.xwm {
            let _ = xwm.send_selection(ty, mime_type, fd, self.loop_handle.clone());
        }
    }
}

impl ClientDndGrabHandler for Aero7DwmState {}

impl ServerDndGrabHandler for Aero7DwmState {
    fn send(&mut self, _mime_type: String, _fd: OwnedFd, _seat: Seat<Self>) {}
}

impl DataDeviceHandler for Aero7DwmState {
    fn data_device_state(&self) -> &DataDeviceState {
        &self.data_device_state
    }
}

impl PrimarySelectionHandler for Aero7DwmState {
    fn primary_selection_state(&self) -> &PrimarySelectionState {
        &self.primary_selection_state
    }
}

impl OutputHandler for Aero7DwmState {}

/// Helper called by XWayland `XwmHandler::send_selection` to forward Wayland clipboard data to X11.
pub fn forward_wayland_selection_to_x11(
    state: &mut Aero7DwmState,
    ty: SelectionTarget,
    mime_type: String,
    fd: OwnedFd,
) {
    if ty == SelectionTarget::Clipboard {
        let _ = request_data_device_client_selection(&state.seat, mime_type, fd);
    }
}

delegate_compositor!(Aero7DwmState);
delegate_shm!(Aero7DwmState);
delegate_dmabuf!(Aero7DwmState);
delegate_drm_syncobj!(Aero7DwmState);
delegate_xdg_shell!(Aero7DwmState);
delegate_xdg_decoration!(Aero7DwmState);
delegate_layer_shell!(Aero7DwmState);
delegate_xdg_activation!(Aero7DwmState);
delegate_text_input_manager!(Aero7DwmState);
delegate_primary_selection!(Aero7DwmState);
delegate_viewporter!(Aero7DwmState);
delegate_single_pixel_buffer!(Aero7DwmState);
delegate_seat!(Aero7DwmState);
delegate_data_device!(Aero7DwmState);
delegate_output!(Aero7DwmState);
