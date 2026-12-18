//! All Smithay Wayland protocol handler implementations & delegate macros (PoC-0..PoC-3 + Alpha Track A1).
//!
//! Includes Alpha protocols:
//!   - `ext-session-lock-v1` (lock screen isolation + output-sized LockSurface configure)
//!   - `ext-idle-notify-v1` (seat idle tracking woken on every input event)
//!   - `zwp-pointer-constraints-v1` & `zwp-relative-pointer-v1` (games / remote desktop / 3D apps)
//!   - `wp-fractional-scale-v1` (explicit `1.0x` integer lock per ADR-0003 L10)
//!   - Unconstrained cascading `xdg_popup` positioning above the 50px Win7 Superbar

use std::os::unix::io::OwnedFd;

use smithay::{
    backend::{
        allocator::dmabuf::Dmabuf,
        renderer::utils::on_commit_buffer_handler,
    },
    delegate_compositor, delegate_cursor_shape, delegate_data_device, delegate_dmabuf,
    delegate_drm_syncobj, delegate_fractional_scale, delegate_idle_notify,
    delegate_input_method_manager, delegate_layer_shell, delegate_output,
    delegate_pointer_constraints, delegate_primary_selection, delegate_relative_pointer,
    delegate_seat, delegate_session_lock, delegate_shm, delegate_single_pixel_buffer,
    delegate_text_input_manager, delegate_viewporter, delegate_virtual_keyboard_manager,
    delegate_xdg_activation, delegate_xdg_decoration, delegate_xdg_foreign, delegate_xdg_shell,
    desktop::{LayerSurface as DesktopLayerSurface, PopupKind, Window, layer_map_for_output},
    input::{
        Seat, SeatHandler, SeatState,
        pointer::{CursorIcon, CursorImageStatus, PointerHandle},
    },
    output::Output,
    reexports::{
        wayland_protocols::xdg::{
            decoration::zv1::server::zxdg_toplevel_decoration_v1::Mode as DecorationMode,
            shell::server::xdg_toplevel,
        },
        wayland_server::{
            Client, Resource,
            protocol::{
                wl_buffer::WlBuffer, wl_data_device_manager::DndAction,
                wl_data_source::WlDataSource, wl_output::WlOutput, wl_seat,
                wl_surface::WlSurface,
            },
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
        drm_syncobj::{DrmSyncobjHandler, DrmSyncobjState},
        fractional_scale::{FractionalScaleHandler, with_fractional_scale},
        idle_notify::{IdleNotifierHandler, IdleNotifierState},
        input_method::{InputMethodHandler, PopupSurface as ImPopupSurface},
        output::OutputHandler,
        pointer_constraints::{PointerConstraintsHandler, with_pointer_constraint},
        selection::{
            SelectionHandler, SelectionSource, SelectionTarget,
            data_device::{
                ClientDndGrabHandler, DataDeviceHandler, DataDeviceState, ServerDndGrabHandler,
                request_data_device_client_selection, with_source_metadata,
            },
            primary_selection::{
                PrimarySelectionHandler, PrimarySelectionState, request_primary_client_selection,
            },
        },
        session_lock::{LockSurface, SessionLockHandler, SessionLockManagerState, SessionLocker},
        shell::{
            wlr_layer::{Layer, LayerSurface, WlrLayerShellHandler, WlrLayerShellState},
            xdg::{
                PopupSurface, PositionerState, SurfaceCachedState, ToplevelSurface, XdgShellHandler,
                XdgShellState, XdgToplevelSurfaceData,
                decoration::XdgDecorationHandler,
            },
        },
        shm::{ShmHandler, ShmState},
        tablet_manager::TabletSeatHandler,
        text_input::TextInputSeat,
        xdg_activation::{
            XdgActivationHandler, XdgActivationState, XdgActivationToken, XdgActivationTokenData,
        },
        xdg_foreign::{XdgForeignHandler, XdgForeignState},
    },
    xwayland::XWaylandClientData,
};
use tracing::{debug, info};

use crate::{
    config::ResizeEdges,
    render::anim::WindowAnim,
    state::Aero7DwmState,
    wm::{ActiveWindowResize, AeroClientState, AeroWindowKey},
};

/// Convert Wayland `xdg_toplevel::SurfaceCachedState` `min_size` / `max_size` into compositor
/// `Option<Size<i32, Logical>>` metadata (treating `(0, 0)` as unbounded `None`, while preserving
/// per-axis `0` when only one axis is constrained).
pub fn normalize_xdg_size_constraints(
    raw_min: Size<i32, Logical>,
    raw_max: Size<i32, Logical>,
) -> (Option<Size<i32, Logical>>, Option<Size<i32, Logical>>) {
    let min_sz = if raw_min.w <= 0 && raw_min.h <= 0 {
        None
    } else {
        Some(Size::from((raw_min.w.max(0), raw_min.h.max(0))))
    };
    let max_sz = if raw_max.w <= 0 && raw_max.h <= 0 {
        None
    } else {
        Some(Size::from((raw_max.w.max(0), raw_max.h.max(0))))
    };
    (min_sz, max_sz)
}

/// Convert Wayland `xdg_toplevel::ResizeEdge` into Aero7 DWM 8-direction `ResizeEdges`.
pub fn xdg_resize_edge_to_edges(edge: xdg_toplevel::ResizeEdge) -> ResizeEdges {
    match edge {
        xdg_toplevel::ResizeEdge::Top => ResizeEdges { top: true, ..Default::default() },
        xdg_toplevel::ResizeEdge::Bottom => ResizeEdges { bottom: true, ..Default::default() },
        xdg_toplevel::ResizeEdge::Left => ResizeEdges { left: true, ..Default::default() },
        xdg_toplevel::ResizeEdge::Right => ResizeEdges { right: true, ..Default::default() },
        xdg_toplevel::ResizeEdge::TopLeft => ResizeEdges { top: true, left: true, ..Default::default() },
        xdg_toplevel::ResizeEdge::TopRight => ResizeEdges { top: true, right: true, ..Default::default() },
        xdg_toplevel::ResizeEdge::BottomLeft => ResizeEdges { bottom: true, left: true, ..Default::default() },
        xdg_toplevel::ResizeEdge::BottomRight => ResizeEdges { bottom: true, right: true, ..Default::default() },
        _ => ResizeEdges::default(),
    }
}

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
        self.mark_dirty();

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
                if let Some(key) = Self::window_key(&window) {
                    if let Some(meta) = self.window_meta.get_mut(&key) {
                        meta.surface_commit_gen = meta.surface_commit_gen.wrapping_add(1);
                    }
                    // Ensure native 75Hz compositor wakeup whenever a live thumbnailed client
                    // commits a new buffer while Aero Peek or Alt+Tab is open!
                    if self.has_live_thumbnail_overlay() && self.is_window_live_thumbnailed(&key) {
                        self.damage.mark_dirty();
                    }
                }
                if let Some(tl) = window.toplevel() {
                    let (initial_configure_sent, raw_min, raw_max) = with_states(tl.wl_surface(), |states| {
                        let init = states
                            .data_map
                            .get::<XdgToplevelSurfaceData>()
                            .map(|d| d.lock().unwrap_or_else(|e| e.into_inner()).initial_configure_sent)
                            .unwrap_or(true);
                        let mut cached = states.cached_state.get::<SurfaceCachedState>();
                        let cur = cached.current();
                        (init, cur.min_size, cur.max_size)
                    });
                    if let Some(key) = Self::window_key(&window) {
                        let (min_sz, max_sz) = normalize_xdg_size_constraints(raw_min, raw_max);
                        let meta = self.window_meta.entry(key).or_default();
                        meta.min_size = min_sz;
                        meta.max_size = max_sz;
                        if meta.is_fixed_size() {
                            if let Some(ref mut mask) = meta.caption_mask {
                                mask.maximize = false;
                            }
                        }
                    }
                    if !initial_configure_sent {
                        tl.send_configure();
                    }
                }
            } else {
                let outputs: Vec<Output> = self.space.outputs().cloned().collect();
                for out in outputs {
                    let mut map = layer_map_for_output(&out);
                    if let Some(layer) = map
                        .layer_for_surface(surface, smithay::desktop::WindowSurfaceType::TOPLEVEL)
                        .cloned()
                    {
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
        let root_wl = surface.wl_surface().clone();
        self.active_popup_grabs.retain(|p| {
            if !p.alive() {
                return false;
            }
            if p.get_parent_surface().as_ref() == Some(&root_wl) {
                p.send_popup_done();
                return false;
            }
            true
        });
        if let Some(win) = self.find_window_by_key(&key) {
            self.spawn_closing_ghost(&key, &win);
            self.space.unmap_elem(&win);
        }
        self.window_meta.remove(&key);
        self.remove_from_tracking(&key);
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
        let serial = SERIAL_COUNTER.next_serial();
        if let Some(next_top) = self.top_focusable_window() {
            self.focus_window(&next_top, serial);
        } else {
            self.unfocus_all_windows(serial);
        }
        self.mark_dirty();
    }

    fn new_popup(&mut self, surface: PopupSurface, positioner: PositionerState) {
        self.unconstrain_popup(&surface, positioner);
        if let Err(err) = self.popups.track_popup(PopupKind::Xdg(surface.clone())) {
            debug!(?err, "Failed to track XDG popup");
        }
        if let Err(err) = surface.send_configure() {
            debug!(?err, "Failed to send popup configure");
        }
        self.mark_dirty();
    }

    fn grab(&mut self, surface: PopupSurface, _seat: wl_seat::WlSeat, _serial: Serial) {
        self.active_popup_grabs.retain(|p| p.alive());
        if !surface.alive() {
            return;
        }
        self.active_popup_grabs
            .retain(|p| p.wl_surface() != surface.wl_surface());
        self.active_popup_grabs.push(surface);
        self.mark_dirty();
        debug!(active_grabs = self.active_popup_grabs.len(), "Acquired XDG popup grab");
    }

    fn reposition_request(
        &mut self,
        surface: PopupSurface,
        positioner: PositionerState,
        token: u32,
    ) {
        self.unconstrain_popup(&surface, positioner);
        surface.send_repositioned(token);
        self.mark_dirty();
    }

    fn move_request(&mut self, surface: ToplevelSurface, _seat: wl_seat::WlSeat, serial: Serial) {
        let Some(pointer) = self.seat.get_pointer() else {
            return;
        };
        if !pointer.has_grab(serial) {
            debug!(?serial, "Ignoring stale xdg_toplevel::move_request without matching pointer grab");
            return;
        }
        let button = pointer
            .grab_start_data()
            .map(|d| d.button)
            .unwrap_or(crate::input::BTN_LEFT);
        let key = AeroWindowKey::Wayland(surface.wl_surface().id());
        if let Some(win) = self.find_window_by_key(&key) {
            self.begin_window_drag_with_pointer_grab(win, button, serial);
        }
    }

    fn resize_request(
        &mut self,
        surface: ToplevelSurface,
        _seat: wl_seat::WlSeat,
        serial: Serial,
        edges: xdg_toplevel::ResizeEdge,
    ) {
        let resize_edges = xdg_resize_edge_to_edges(edges);
        if !resize_edges.any() {
            return;
        }
        let Some(pointer) = self.seat.get_pointer() else {
            return;
        };
        if !pointer.has_grab(serial) {
            debug!(?serial, "Ignoring stale xdg_toplevel::resize_request without matching pointer grab");
            return;
        }
        let button = pointer
            .grab_start_data()
            .map(|d| d.button)
            .unwrap_or(crate::input::BTN_LEFT);
        let key = AeroWindowKey::Wayland(surface.wl_surface().id());
        if let Some(win) = self.find_window_by_key(&key) {
            if self.is_window_fixed_size(&win) {
                return;
            }
            let loc = self
                .space
                .element_location(&win)
                .unwrap_or_else(|| Point::from((120, 96)));
            let sz = win.geometry().size;
            let (orig_max, orig_snap) = self
                .window_meta
                .get(&key)
                .map(|m| (m.maximized, m.snapped))
                .unwrap_or((false, None));
            self.set_window_resizing(&win, true);
            self.active_resize = Some(ActiveWindowResize::new(
                win,
                resize_edges,
                self.pointer_location,
                Rectangle::new(loc, sz),
                orig_max,
                orig_snap,
                false,
            ));
            self.capture_pointer_for_interactive_op(button, serial);
            self.mark_dirty();
        }
    }

    fn show_window_menu(
        &mut self,
        surface: ToplevelSurface,
        _seat: wl_seat::WlSeat,
        _serial: Serial,
        location: Point<i32, Logical>,
    ) {
        let key = AeroWindowKey::Wayland(surface.wl_surface().id());
        if let Some(win) = self.find_window_by_key(&key) {
            let win_loc = self
                .space
                .element_location(&win)
                .unwrap_or_else(|| Point::from((120, 96)));
            // `xdg_toplevel::show_window_menu` coordinates are surface-local (relative to buffer origin
            // `win_loc - win.geometry().loc`), so subtract `win.geometry().loc` before adding `location`.
            let render_loc = win_loc - win.geometry().loc;
            self.open_window_system_menu(&win, render_loc + location);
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

    fn fullscreen_request(&mut self, surface: ToplevelSurface, _output: Option<WlOutput>) {
        let key = AeroWindowKey::Wayland(surface.wl_surface().id());
        if let Some(win) = self.find_window_by_key(&key) {
            self.set_window_fullscreen(&win, true);
        }
    }

    fn unfullscreen_request(&mut self, surface: ToplevelSurface) {
        let key = AeroWindowKey::Wayland(surface.wl_surface().id());
        if let Some(win) = self.find_window_by_key(&key) {
            self.set_window_fullscreen(&win, false);
        }
    }
}

impl XdgDecorationHandler for Aero7DwmState {
    fn new_decoration(&mut self, toplevel: ToplevelSurface) {
        let key = AeroWindowKey::Wayland(toplevel.wl_surface().id());
        let app_id = smithay::wayland::compositor::with_states(toplevel.wl_surface(), |states| {
            states
                .data_map
                .get::<XdgToplevelSurfaceData>()
                .and_then(|d| d.lock().ok())
                .and_then(|g| g.app_id.clone())
        })
        .unwrap_or_default();
        let has_aero_dwm_ext = self
            .window_meta
            .get(&key)
            .map(|m| m.extended_margins.is_active() || m.blur_behind)
            .unwrap_or(false);
        // Check CSD_ALLOWLIST immediately on new_decoration to prevent a 1-frame SSD flash
        // on `potplayer-linux`, `wgestures-linux`, and cooperative `aero7-*` windows!
        let use_ssd = !has_aero_dwm_ext && !is_csd_allowlisted(&app_id);
        self.window_meta.entry(key).or_default().uses_ssd = use_ssd;
        toplevel.with_pending_state(|state| {
            state.decoration_mode = Some(if use_ssd {
                DecorationMode::ServerSide
            } else {
                DecorationMode::ClientSide
            });
        });
        toplevel.send_configure();
        info!(app_id = %app_id, use_ssd, "xdg-decoration initial mode negotiated");
    }

    fn request_mode(&mut self, toplevel: ToplevelSurface, mode: DecorationMode) {
        let key = AeroWindowKey::Wayland(toplevel.wl_surface().id());
        let app_id = smithay::wayland::compositor::with_states(toplevel.wl_surface(), |states| {
            states
                .data_map
                .get::<XdgToplevelSurfaceData>()
                .and_then(|d| d.lock().ok())
                .and_then(|g| g.app_id.clone())
        })
        .unwrap_or_default();
        let has_aero_dwm_ext = self
            .window_meta
            .get(&key)
            .map(|m| m.extended_margins.is_active() || m.blur_behind)
            .unwrap_or(false);
        // M-99-5 CTL2-20: Global Forced SSD Policy Engine — keep native CSD ONLY for cooperative
        // Aero7 / PotPlayer / WGestures / explicit headerbar-only apps; force authentic Win7 Aero Glass
        // SSD frames on third-party browsers, Electron, Qt, and standard Wayland apps!
        let use_ssd = if mode == DecorationMode::ClientSide {
            should_force_ssd_for_app_id(&app_id, has_aero_dwm_ext)
        } else {
            true
        };
        self.window_meta.entry(key).or_default().uses_ssd = use_ssd;
        toplevel.with_pending_state(|state| {
            state.decoration_mode = Some(if use_ssd {
                DecorationMode::ServerSide
            } else {
                DecorationMode::ClientSide
            });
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
            self.mark_dirty();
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
        self.mark_dirty();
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
        if !self.session_lock.is_locked() {
            let key = AeroWindowKey::Wayland(surface.id());
            if let Some(win) = self.find_window_by_key(&key) {
                self.focus_window(&win, SERIAL_COUNTER.next_serial());
                info!("xdg-activation raised & focused requested client window");
            }
        }
        self.xdg_activation_state.remove_token(&token);
    }
}

/// Alpha Track A1: `ext-session-lock-v1` (non-blocking lock isolation).
impl SessionLockHandler for Aero7DwmState {
    fn lock_state(&mut self) -> &mut SessionLockManagerState {
        &mut self.session_lock_manager_state
    }

    fn lock(&mut self, confirmation: SessionLocker) {
        self.session_lock.lock();
        self.shell.close_all_popups();
        self.flip3d.close();
        self.active_drag = None;
        self.active_resize = None;
        self.compositor_cursor_override = None;
        self.unset_interactive_pointer_grab_if_active(SERIAL_COUNTER.next_serial(), 0);
        if let Some(kbd) = self.seat.get_keyboard() {
            kbd.set_focus(self, None, SERIAL_COUNTER.next_serial());
        }
        confirmation.lock();
        self.mark_dirty();
        info!("ext-session-lock-v1: session locked cleanly");
    }

    fn unlock(&mut self) {
        self.session_lock.unlock();
        if let Some(top) = self.top_focusable_window() {
            self.focus_window(&top, SERIAL_COUNTER.next_serial());
        }
        self.mark_dirty();
        info!("ext-session-lock-v1: session unlocked and focus restored");
    }

    fn new_surface(&mut self, surface: LockSurface, wl_output: WlOutput) {
        let out = Output::from_resource(&wl_output)
            .or_else(|| self.space.outputs().next().cloned());
        let (out_name, size) = match out {
            Some(o) => {
                let sz = self
                    .space
                    .output_geometry(&o)
                    .map(|g| g.size)
                    .unwrap_or_else(|| self.primary_output_size());
                (o.name(), sz)
            }
            None => ("primary".to_string(), self.primary_output_size()),
        };

        surface.with_pending_state(|st| {
            st.size = Some(Size::from((size.w.max(1) as u32, size.h.max(1) as u32)));
        });
        surface.send_configure();
        let wl_surf = surface.wl_surface().clone();
        self.session_lock.insert_surface(out_name.clone(), surface);
        if let Some(kbd) = self.seat.get_keyboard() {
            kbd.set_focus(self, Some(wl_surf), SERIAL_COUNTER.next_serial());
        }
        self.mark_dirty();
        info!(output = %out_name, ?size, "Configured ext-session-lock-v1 LockSurface");
    }
}

/// Alpha Track A1: `ext-idle-notify-v1`.
impl IdleNotifierHandler for Aero7DwmState {
    fn idle_notifier_state(&mut self) -> &mut IdleNotifierState<Self> {
        &mut self.idle_notifier_state
    }
}

/// Alpha Track A1: `zwp-pointer-constraints-v1`.
impl PointerConstraintsHandler for Aero7DwmState {
    fn new_constraint(&mut self, surface: &WlSurface, pointer: &PointerHandle<Self>) {
        with_pointer_constraint(surface, pointer, |constraint| {
            if let Some(c) = constraint {
                c.activate();
                debug!("Activated zwp-pointer-constraints-v1 lock/confine");
            }
        });
    }

    fn cursor_position_hint(
        &mut self,
        _surface: &WlSurface,
        _pointer: &PointerHandle<Self>,
        location: Point<f64, Logical>,
    ) {
        debug!(?location, "Received locked pointer cursor_position_hint");
    }
}

/// Alpha Track A1: `wp-fractional-scale-v1` (advertises exact `1.0x` integer lock per ADR-0003 L10).
impl FractionalScaleHandler for Aero7DwmState {
    fn new_fractional_scale(&mut self, surface: WlSurface) {
        with_states(&surface, |states| {
            with_fractional_scale(states, |fs| {
                fs.set_preferred_scale(1.0);
            });
        });
    }
}

/// Track C1: `zwp_input_method_manager_v2` <-> `zwp_text_input_manager_v3` Chinese IME candidate popup bridge.
impl InputMethodHandler for Aero7DwmState {
    fn new_popup(&mut self, surface: ImPopupSurface) {
        let _ = self.popups.track_popup(PopupKind::InputMethod(surface.clone()));
        self.ime_popups.retain(|p| p.wl_surface() != surface.wl_surface());
        self.ime_popups.push(surface);
        self.mark_dirty();
        info!("zwp_input_method_v2: mapped IME candidate popup surface");
    }

    fn dismiss_popup(&mut self, surface: ImPopupSurface) {
        self.ime_popups.retain(|p| p.wl_surface() != surface.wl_surface());
        self.mark_dirty();
    }

    fn popup_repositioned(&mut self, surface: ImPopupSurface) {
        if !self.ime_popups.iter().any(|p| p.wl_surface() == surface.wl_surface()) {
            self.ime_popups.push(surface);
        }
        self.mark_dirty();
    }

    fn parent_geometry(&self, parent: &WlSurface) -> Rectangle<i32, Logical> {
        for win in self.space.elements() {
            if Self::window_wl_surface(win).as_ref() == Some(parent) {
                let loc = self.space.element_location(win).unwrap_or_default();
                let sz = win.geometry().size;
                return Rectangle::new(loc, sz);
            }
        }
        Rectangle::from_size(self.primary_output_size())
    }
}

/// Track C1: `xdg-foreign-v2` cross-process transient modal parenting (for Portal FileChooser).
impl XdgForeignHandler for Aero7DwmState {
    fn xdg_foreign_state(&mut self) -> &mut XdgForeignState {
        &mut self.xdg_foreign_state
    }
}

impl SeatHandler for Aero7DwmState {
    type KeyboardFocus = WlSurface;
    type PointerFocus = WlSurface;
    type TouchFocus = WlSurface;

    fn seat_state(&mut self) -> &mut SeatState<Self> {
        &mut self.seat_state
    }

    fn focus_changed(&mut self, seat: &Seat<Self>, focused: Option<&WlSurface>) {
        // Track C1 & H3: Synchronize zwp_text_input_v3 <-> zwp_input_method_v2 focus lifecycle cleanly!
        let ti = seat.text_input();
        let prev = ti.focus();
        if prev.as_ref() != focused {
            ti.leave();
            ti.set_focus(focused.cloned());
            if focused.is_some() {
                ti.enter();
            }
        }
        self.mark_dirty();
    }

    fn cursor_image(&mut self, _seat: &Seat<Self>, image: CursorImageStatus) {
        self.cursor_status = image;
        self.mark_dirty();
    }
}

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

/// Track C1 + Round 4: Bidirectional Wayland `wl_data_device` DnD (`text/uri-list` <-> Aero7 Desktop)
/// with live drag icon tracking, pre-fetch URI decoding, Recycle Bin `.trashinfo`, and outbound Desktop drag.
impl ClientDndGrabHandler for Aero7DwmState {
    fn started(&mut self, source: Option<WlDataSource>, icon: Option<WlSurface>, _seat: Seat<Self>) {
        self.dnd_icon = icon;
        self.desktop_dnd.incoming_stream = None;
        self.desktop_dnd.prefetched_paths = None;
        self.desktop_dnd.pending_drop = None;
        self.desktop_dnd.desktop_drop_consumed = false;
        self.desktop_dnd.client_offers_uri_list = false;
        self.desktop_dnd.client_actions = DndAction::empty();
        if let Some(ref src) = source {
            if let Ok((mimes, actions)) =
                with_source_metadata(src, |m| (m.mime_types.clone(), m.dnd_action))
            {
                self.desktop_dnd.client_offers_uri_list =
                    mimes.iter().any(|m| m == "text/uri-list");
                self.desktop_dnd.client_actions = actions;
            }
        }
        self.desktop_dnd.client_source = source;
        self.mark_dirty();
        debug!(
            offers_uri_list = self.desktop_dnd.client_offers_uri_list,
            "Wayland client drag-and-drop started"
        );
    }

    fn dropped(&mut self, target: Option<WlSurface>, validated: bool, _seat: Seat<Self>) {
        self.dnd_icon = None;
        self.compositor_cursor_override = None;

        // Safety fallback if a drop landed on Desktop without hitting our pre-button hook
        if target.is_none()
            && !validated
            && !self.desktop_dnd.desktop_drop_consumed
            && self.desktop_dnd.client_offers_uri_list
        {
            if let Some(paths) = self.desktop_dnd.prefetched_paths.take() {
                if !paths.is_empty() {
                    let out = self.primary_output_size();
                    let force_copy = self
                        .seat
                        .get_keyboard()
                        .map(|k| k.modifier_state().ctrl)
                        .unwrap_or(false)
                        || !self.desktop_dnd.client_actions.contains(DndAction::Move);
                    let report = self.shell.desktop.handle_external_file_drop(
                        &paths,
                        self.pointer_location,
                        force_copy,
                        out,
                    );
                    info!(
                        count = report.processed_paths.len(),
                        target = ?report.target,
                        "Completed fallback inbound Wayland drop onto Aero7 Desktop"
                    );
                }
            }
        }

        self.desktop_dnd.clear_inbound_drag();
        self.mark_dirty();
        debug!(validated, has_target = target.is_some(), "Wayland client drag-and-drop completed");
    }
}

impl ServerDndGrabHandler for Aero7DwmState {
    fn accept(&mut self, mime_type: Option<String>, _seat: Seat<Self>) {
        if let Some(ref mut out) = self.desktop_dnd.outgoing {
            out.accepted_mime = mime_type.clone();
            if !out.pointer_over_desktop {
                self.compositor_cursor_override = Some(if mime_type.is_some() {
                    if out.chosen_action == DndAction::Move {
                        CursorIcon::Move
                    } else {
                        CursorIcon::Copy
                    }
                } else {
                    CursorIcon::NoDrop
                });
                self.damage.mark_cursor_dirty();
            }
        }
    }

    fn action(&mut self, action: DndAction, _seat: Seat<Self>) {
        if let Some(ref mut out) = self.desktop_dnd.outgoing {
            out.chosen_action = action;
            if !out.pointer_over_desktop && out.accepted_mime.is_some() {
                self.compositor_cursor_override = Some(if action == DndAction::Move {
                    CursorIcon::Move
                } else if action == DndAction::Copy {
                    CursorIcon::Copy
                } else {
                    CursorIcon::NoDrop
                });
                self.damage.mark_cursor_dirty();
            }
        }
    }

    fn dropped(&mut self, _seat: Seat<Self>) {
        if let Some(ref mut out) = self.desktop_dnd.outgoing {
            out.dropped = true;
        }
        self.compositor_cursor_override = None;
        self.mark_dirty();
        debug!("Outbound Desktop Wayland DnD dropped onto target window");
    }

    fn cancelled(&mut self, _seat: Seat<Self>) {
        let was_over_desktop = self
            .desktop_dnd
            .outgoing
            .take()
            .map(|o| o.pointer_over_desktop)
            .unwrap_or(false);
        self.compositor_cursor_override = None;
        if was_over_desktop && self.shell.desktop.active_drag.is_some() {
            // User dragged over an app window and returned to Desktop before releasing:
            // preserve normal Desktop icon free-repositioning / grid snap!
            let out = self.primary_output_size();
            self.shell
                .desktop
                .handle_left_release(self.pointer_location, out);
        } else {
            self.shell.desktop.active_drag = None;
        }
        self.mark_dirty();
        debug!(was_over_desktop, "Outbound Desktop Wayland DnD cancelled");
    }

    fn send(&mut self, mime_type: String, fd: OwnedFd, _seat: Seat<Self>) {
        let payload = self.desktop_dnd.outgoing.as_ref().and_then(|out| {
            match mime_type.as_str() {
                "text/uri-list" => Some(out.uri_list.as_bytes().to_vec()),
                "text/plain;charset=utf-8" | "text/plain" => Some(out.plain_text.as_bytes().to_vec()),
                _ => None,
            }
        });
        let Some(bytes) = payload else {
            return;
        };
        // Write asynchronously on a short-lived worker thread so slow clients never block compositor!
        let _ = std::thread::Builder::new()
            .name("aero7-dnd-send".into())
            .spawn(move || {
                use std::io::Write;
                let mut file = std::fs::File::from(fd);
                let _ = file.write_all(&bytes);
            });
    }

    fn finished(&mut self, _seat: Seat<Self>) {
        let finished_action = self
            .desktop_dnd
            .outgoing
            .take()
            .map(|o| o.chosen_action)
            .unwrap_or_else(DndAction::empty);
        self.shell.desktop.active_drag = None;
        self.compositor_cursor_override = None;
        if finished_action == DndAction::Move {
            let lang = self.shell.settings.language;
            let out = self.primary_output_size();
            self.shell.desktop.rebuild_icons(lang, out);
        }
        self.mark_dirty();
        info!(?finished_action, "Outbound Desktop Wayland DnD finished cleanly");
    }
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

impl TabletSeatHandler for Aero7DwmState {}

/// Helper called by XWayland `XwmHandler::send_selection` to forward Wayland clipboard/primary data to X11.
pub fn forward_wayland_selection_to_x11(
    state: &mut Aero7DwmState,
    ty: SelectionTarget,
    mime_type: String,
    fd: OwnedFd,
) {
    match ty {
        SelectionTarget::Clipboard => {
            let _ = request_data_device_client_selection(&state.seat, mime_type, fd);
        }
        SelectionTarget::Primary => {
            let _ = request_primary_client_selection(&state.seat, mime_type, fd);
        }
    }
}

/// Strict CSD opt-out allowlist (prevents double titlebars & 1-frame SSD flash on `new_decoration`).
pub fn is_csd_allowlisted(app_id: &str) -> bool {
    let low = app_id.trim().to_ascii_lowercase();
    if low.is_empty() {
        return false;
    }
    const CSD_ALLOWLIST: &[&str] = &[
        "aero7-",
        "org.aero7.",
        "potplayer",
        "org.potplayer.",
        "wgestures",
        "org.wgestures.",
        "org.gnome.ptyxis",
        "org.gnome.nautilus",
        "org.gnome.settings",
        "org.gnome.tweaks",
    ];
    CSD_ALLOWLIST.iter().any(|p| low.contains(p))
}

/// M-99-5 CTL2-20: Global Forced SSD Policy Engine.
/// Preserves CSD for cooperative Aero7 native apps (which draw custom glass/navbars via `aero_dwm_v1`),
/// frameless PotPlayer (`0px` sharp corners), WGestures GTK4 settings, and Libadwaita headerbar-only apps,
/// while enforcing authentic Win7 Aero Glass SSD frames on third-party browsers, Electron, Qt, and XDG apps.
pub fn should_force_ssd_for_app_id(app_id: &str, has_aero_dwm_ext: bool) -> bool {
    if has_aero_dwm_ext || is_csd_allowlisted(app_id) {
        return false;
    }
    let low = app_id.trim().to_ascii_lowercase();
    if low.is_empty() {
        return false;
    }
    // Explicitly force Win7 Aero Glass SSD on browsers, Electron, Qt, media & office toolkits
    const FORCE_SSD_LIST: &[&str] = &[
        "firefox",
        "chromium",
        "google-chrome",
        "brave",
        "electron",
        "code",
        "vscode",
        "vlc",
        "mpv",
        "libreoffice",
        "qt",
        "konsole",
        "dolphin",
        "kate",
        "okular",
        "alacritty",
        "kitty",
        "foot",
    ];
    FORCE_SSD_LIST.iter().any(|p| low.contains(p))
}

delegate_compositor!(Aero7DwmState);
delegate_cursor_shape!(Aero7DwmState);
delegate_shm!(Aero7DwmState);
delegate_dmabuf!(Aero7DwmState);
delegate_drm_syncobj!(Aero7DwmState);
delegate_xdg_shell!(Aero7DwmState);
delegate_xdg_decoration!(Aero7DwmState);
delegate_xdg_foreign!(Aero7DwmState);
delegate_layer_shell!(Aero7DwmState);
delegate_xdg_activation!(Aero7DwmState);
delegate_session_lock!(Aero7DwmState);
delegate_idle_notify!(Aero7DwmState);
delegate_pointer_constraints!(Aero7DwmState);
delegate_relative_pointer!(Aero7DwmState);
delegate_fractional_scale!(Aero7DwmState);
delegate_input_method_manager!(Aero7DwmState);
delegate_text_input_manager!(Aero7DwmState);
delegate_virtual_keyboard_manager!(Aero7DwmState);
delegate_primary_selection!(Aero7DwmState);
delegate_viewporter!(Aero7DwmState);
delegate_single_pixel_buffer!(Aero7DwmState);
delegate_seat!(Aero7DwmState);
delegate_data_device!(Aero7DwmState);
delegate_output!(Aero7DwmState);

#[cfg(test)]
mod tests {
    use smithay::utils::{Logical, Size};

    use super::{normalize_xdg_size_constraints, should_force_ssd_for_app_id};

    #[test]
    fn test_forced_ssd_policy_exempts_aero7_and_potplayer_forces_browsers() {
        assert!(!should_force_ssd_for_app_id("org.aero7.Explorer", true));
        assert!(!should_force_ssd_for_app_id("aero7-notepad", false));
        assert!(!should_force_ssd_for_app_id("org.potplayer.Linux", false));
        assert!(!should_force_ssd_for_app_id("wgestures-settings", false));
        assert!(!should_force_ssd_for_app_id("org.gnome.Ptyxis", false));

        assert!(should_force_ssd_for_app_id("firefox", false));
        assert!(should_force_ssd_for_app_id("chromium-browser", false));
        assert!(should_force_ssd_for_app_id("code-url-handler", false));
        assert!(should_force_ssd_for_app_id("org.kde.konsole", false));
        assert!(should_force_ssd_for_app_id("mpv", false));
    }

    #[test]
    fn test_normalize_xdg_size_constraints_handles_zero_unbounded_and_fixed_size() {
        // (0, 0) on both -> completely unbounded (None, None)
        assert_eq!(
            normalize_xdg_size_constraints(Size::from((0, 0)), Size::from((0, 0))),
            (None, None)
        );
        // Single-axis constraint (0, 600) preserves 0 on unconstrained width axis
        let (mn, mx) = normalize_xdg_size_constraints(
            Size::from((320, 0)),
            Size::from((0, 720)),
        );
        assert_eq!(mn, Some(Size::<i32, Logical>::from((320, 0))));
        assert_eq!(mx, Some(Size::<i32, Logical>::from((0, 720))));
        // Fixed-size dialog (e.g. Calculator 360x480)
        let (fmn, fmx) = normalize_xdg_size_constraints(
            Size::from((360, 480)),
            Size::from((360, 480)),
        );
        assert_eq!(fmn, Some(Size::from((360, 480))));
        assert_eq!(fmx, Some(Size::from((360, 480))));
    }
}
