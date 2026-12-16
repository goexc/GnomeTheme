//! Core `Aero7DwmState` orchestrator (M-DWM-0.3 decomposed: < 400 lines!).
//!
//! Domain logic is cleanly factored into:
//!   - `wm/` (`focus.rs`, `layout.rs`, `snap.rs`, `DamageController`, `SessionLockRuntime`)
//!   - `protocols/` (`aero_dwm.rs`, `handlers.rs` — full PoC-0..3 + Alpha protocol suite)
//!   - `shell/` (`i18n.rs`, `settings.rs`, `desktop.rs`, `superbar.rs` — Scheme I modular Rust shell)

use std::{
    collections::HashMap,
    ffi::OsString,
    process::{Child, Command},
    sync::Arc,
    time::Instant,
};

use aero7_dwm_protocol::{AeroWindowFlags, ExtendedFrameMargins};
use anyhow::{Context, Result};
use smithay::{
    backend::drm::DrmDeviceFd,
    desktop::{PopupManager, Space, Window},
    input::{Seat, SeatState, keyboard::XkbConfig, pointer::CursorImageStatus},
    reexports::{
        calloop::{Interest, LoopHandle, LoopSignal, Mode, PostAction, generic::Generic},
        wayland_server::{Display, DisplayHandle, Resource, protocol::wl_surface::WlSurface},
    },
    utils::{Logical, Point, Size},
    wayland::{
        compositor::CompositorState,
        dmabuf::{DmabufGlobal, DmabufState},
        drm_syncobj::{DrmSyncobjState, supports_syncobj_eventfd},
        fractional_scale::FractionalScaleManagerState,
        idle_notify::IdleNotifierState,
        output::OutputManagerState,
        pointer_constraints::PointerConstraintsState,
        relative_pointer::RelativePointerManagerState,
        selection::{data_device::DataDeviceState, primary_selection::PrimarySelectionState},
        session_lock::SessionLockManagerState,
        shell::{
            wlr_layer::WlrLayerShellState,
            xdg::{XdgShellState, decoration::XdgDecorationState},
        },
        shm::ShmState,
        single_pixel_buffer::SinglePixelBufferState,
        socket::ListeningSocketSource,
        text_input::TextInputManagerState,
        viewporter::ViewporterState,
        xdg_activation::XdgActivationState,
        xwayland_shell::XWaylandShellState,
    },
    xwayland::X11Wm,
};
use tracing::{info, warn};

use crate::{
    config::{LaunchConfig, SsdHitRegion},
    render::anim::{AeroSnapZone, Flip3dState, WindowVisualTransform},
    shell::{
        ShellState,
        superbar::{TaskbarSlot, compute_taskbar_slots, current_clock_minute},
    },
    wm::{
        ActiveWindowDrag, ActiveWindowResize, AeroClientState, AeroWindowKey, AeroWindowMeta,
        DamageController, SessionLockRuntime,
    },
};

/// Unified compositor state shared by Winit (nested) and Udev/DRM (bare-metal KMS) backends.
pub struct Aero7DwmState {
    pub start_time: Instant,
    pub last_tick: Instant,
    pub display_handle: DisplayHandle,
    pub loop_handle: LoopHandle<'static, Self>,
    pub loop_signal: LoopSignal,
    pub socket_name: OsString,

    // Wayland protocol globals (PoC-0..3 + Alpha Track A1)
    pub compositor_state: CompositorState,
    pub xdg_shell_state: XdgShellState,
    #[allow(dead_code)]
    pub xdg_decoration_state: XdgDecorationState,
    pub layer_shell_state: WlrLayerShellState,
    pub xdg_activation_state: XdgActivationState,
    pub session_lock_manager_state: SessionLockManagerState,
    pub idle_notifier_state: IdleNotifierState<Self>,
    #[allow(dead_code)]
    pub pointer_constraints_state: PointerConstraintsState,
    #[allow(dead_code)]
    pub relative_pointer_state: RelativePointerManagerState,
    #[allow(dead_code)]
    pub fractional_scale_state: FractionalScaleManagerState,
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
    pub aero_dwm_protocol: crate::protocols::aero_dwm::AeroDwmProtocolState,
    pub xwayland_shell_state: XWaylandShellState,

    // XWayland state
    pub xwm: Option<X11Wm>,
    pub xdisplay: Option<u32>,

    // Window Manager, Scheme I Shell & Damage/Lock state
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

    pub shell: ShellState,
    pub damage: DamageController,
    pub session_lock: SessionLockRuntime,
    pub wallpaper_next_requested: bool,

    pub dmabuf_import_ok: bool,
    pub frame_count: u64,
}

impl Aero7DwmState {
    pub fn new(
        display: Display<Self>,
        loop_handle: &LoopHandle<'static, Self>,
        loop_signal: LoopSignal,
        cfg: &LaunchConfig,
    ) -> Result<Self> {
        let dh = display.handle();
        let shell = ShellState::new(cfg.lang_override.clone(), cfg.wallpaper_override.clone());
        let (init_argb, init_opaque, init_intensity) = shell.settings.colorization_tuple();

        let listening_socket = match cfg.socket_name.as_deref() {
            Some(name) => ListeningSocketSource::with_name(name)
                .with_context(|| format!("failed to bind Wayland socket `{name}`"))?,
            None => ListeningSocketSource::new_auto()
                .context("failed to bind auto Wayland socket")?,
        };
        let socket_name = listening_socket.socket_name().to_os_string();
        info!(socket = ?socket_name, lang = shell.settings.language.code(), "Listening on Wayland socket");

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
        let session_lock_manager_state = SessionLockManagerState::new::<Self, _>(&dh, |_| true);
        let idle_notifier_state = IdleNotifierState::new(&dh, loop_handle.clone());
        let pointer_constraints_state = PointerConstraintsState::new::<Self>(&dh);
        let relative_pointer_state = RelativePointerManagerState::new::<Self>(&dh);
        let fractional_scale_state = FractionalScaleManagerState::new::<Self>(&dh);
        let text_input_state = TextInputManagerState::new::<Self>(&dh);
        let primary_selection_state = PrimarySelectionState::new::<Self>(&dh);
        let viewporter_state = ViewporterState::new::<Self>(&dh);
        let single_pixel_buffer_state = SinglePixelBufferState::new::<Self>(&dh);
        let shm_state = ShmState::new::<Self>(&dh, vec![]);
        let output_manager_state = OutputManagerState::new_with_xdg_output::<Self>(&dh);
        let data_device_state = DataDeviceState::new::<Self>(&dh);
        let dmabuf_state = DmabufState::new();
        let aero_dwm_protocol = crate::protocols::aero_dwm::AeroDwmProtocolState::new(
            &dh,
            init_argb,
            init_opaque,
            init_intensity,
        );
        let xwayland_shell_state = XWaylandShellState::new::<Self>(&dh);

        info!("Advertised Alpha Wayland globals (ext-session-lock-v1, ext-idle-notify-v1, pointer-constraints, relative-pointer, fractional-scale 1.0x, text-input-v3, wlr-layer-shell, xdg-activation, aero_dwm_v1)");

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
            session_lock_manager_state,
            idle_notifier_state,
            pointer_constraints_state,
            relative_pointer_state,
            fractional_scale_state,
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
            shell,
            damage: DamageController::default(),
            session_lock: SessionLockRuntime::default(),
            wallpaper_next_requested: false,
            dmabuf_import_ok: true,
            frame_count: 0,
        })
    }

    #[inline]
    pub fn mark_dirty(&mut self) {
        self.damage.mark_dirty();
    }

    pub fn notify_user_activity(&mut self) {
        self.idle_notifier_state.notify_activity(&self.seat);
        self.damage.mark_dirty();
    }

    /// True if any window morph, opening/minimizing animation, caption hover glow, or Flip 3D is active.
    pub fn has_active_animations(&self) -> bool {
        if self.active_drag.is_some()
            || self.active_resize.is_some()
            || self.shell.desktop.rubber_band.is_some()
        {
            return true;
        }
        if self.flip3d.active && self.flip3d.open_progress < 0.999 {
            return true;
        }
        if !self.flip3d.active && self.flip3d.open_progress > 0.001 {
            return true;
        }
        for meta in self.window_meta.values() {
            if meta.anim.is_some() {
                return true;
            }
            if meta.hover_glow.values.iter().any(|&v| v > 0.001 && v < 0.999) {
                return true;
            }
        }
        false
    }

    pub fn should_render_frame(&self) -> bool {
        self.damage
            .should_render(self.has_active_animations(), current_clock_minute())
    }

    /// Poll shared Aero7 GSettings/TOML periodically (2s) and broadcast live colorization changes.
    pub fn poll_shared_settings(&mut self) {
        if let Some(new_settings) = self.shell.watcher.poll_if_due(&self.shell.settings) {
            let old_color = self.shell.settings.colorization_tuple();
            let new_color = new_settings.colorization_tuple();
            let out_sz = self.primary_output_size();
            self.shell.desktop.update_language(new_settings.language, out_sz);
            self.shell.settings = new_settings;
            if old_color != new_color {
                self.aero_dwm_protocol
                    .broadcast_colorization(new_color.0, new_color.1, new_color.2);
            }
            self.mark_dirty();
        }
    }

    /// Advance per-frame animations: 225ms/1000ms caption glow, window morphs, Flip 3D, and settings poll.
    pub fn tick_animations(&mut self) {
        self.poll_shared_settings();

        let now = Instant::now();
        let dt_ms = now
            .saturating_duration_since(self.last_tick)
            .as_secs_f32()
            * 1000.0;
        self.last_tick = now;

        let prev_flip = self.flip3d.open_progress;
        self.flip3d.step(dt_ms);
        if (self.flip3d.open_progress - prev_flip).abs() > 1e-4 {
            self.damage.mark_dirty();
        }

        let hovered_btn: Option<(AeroWindowKey, usize)> =
            if !self.start_menu_open && !self.flip3d.active && !self.session_lock.is_locked() {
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

        let mut any_changed = false;
        for (key, meta) in self.window_meta.iter_mut() {
            let h_idx = hovered_btn
                .as_ref()
                .and_then(|(hk, idx)| if hk == key { Some(*idx) } else { None });
            let before = meta.hover_glow.values;
            meta.hover_glow.step(h_idx, dt_ms);
            if meta.hover_glow.values != before {
                any_changed = true;
            }
            if let Some(ref anim) = meta.anim {
                any_changed = true;
                if anim.evaluate(now).finished {
                    meta.anim = None;
                }
            }
        }
        if any_changed {
            self.damage.mark_dirty();
        }
    }

    pub fn window_anim_transform(
        &self,
        key: &AeroWindowKey,
        now: Instant,
    ) -> Option<WindowVisualTransform> {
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
                let skip = self
                    .window_meta
                    .get(&k)
                    .map(|m| m.flags.skip_taskbar)
                    .unwrap_or(false);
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

    pub fn set_surface_extended_frame(&mut self, surface: &WlSurface, margins: ExtendedFrameMargins) {
        let key = AeroWindowKey::Wayland(surface.id());
        self.window_meta.entry(key).or_default().extended_margins = margins;
        self.mark_dirty();
    }

    pub fn set_surface_blur_behind(&mut self, surface: &WlSurface, enabled: bool) {
        let key = AeroWindowKey::Wayland(surface.id());
        self.window_meta.entry(key).or_default().blur_behind = enabled;
        self.mark_dirty();
    }

    pub fn set_surface_window_flags(&mut self, surface: &WlSurface, flags: AeroWindowFlags) {
        let key = AeroWindowKey::Wayland(surface.id());
        self.window_meta.entry(key).or_default().flags = flags;
        if flags.always_on_top {
            self.enforce_always_on_top_order();
        }
        self.mark_dirty();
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
            .env("XDG_SESSION_TYPE", "wayland")
            .env("XDG_CURRENT_DESKTOP", "Aero7DWM");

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
