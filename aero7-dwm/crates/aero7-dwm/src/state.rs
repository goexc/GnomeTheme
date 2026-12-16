//! Core `Aero7DwmState` orchestrator (M-DWM-2 Beta — modular & clean).
//!
//! Domain logic is factored into:
//!   - `wm/` (`focus.rs`, `layout.rs`, `snap.rs`, `DamageController`, `SessionLockRuntime`)
//!   - `protocols/` (`aero_dwm.rs`, `handlers.rs` — full PoC-0..3 + Alpha/Beta protocol suite)
//!   - `shell/` (`i18n`, `settings`, `desktop`, `taskbar_state`, `superbar`, `start_menu`,
//!               `switchers`, `flyouts`, `dbus_bridge`, `wgestures_ipc`)

use std::{
    collections::HashMap,
    ffi::OsString,
    process::{Child, Command, Stdio},
    sync::Arc,
    time::{Instant, SystemTime, UNIX_EPOCH},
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
        input_method::{InputMethodManagerState, PopupSurface as ImPopupSurface},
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
        xdg_foreign::XdgForeignState,
        xwayland_shell::XWaylandShellState,
    },
    xwayland::X11Wm,
};
use tracing::{info, warn};

use crate::{
    config::{LaunchConfig, SsdHitRegion},
    protocols::portal_ipc::{PortalIpcServer, PortalOutputDesc},
    render::anim::{AeroSnapZone, Flip3dState, WindowVisualTransform},
    shell::{
        ShellState,
        flyouts::ActiveFlyout,
        settings::resolve_bin_command,
        superbar::{TrayRenderSummary, current_clock_minute},
        taskbar_state::{LiveWindowInfo, PeekBarLayout, TaskbarGroupButton},
        wgestures_ipc::{WgIncomingRequest, WgWindowContext},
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
    pub last_activity: Instant,
    pub last_clock_second: u64,
    pub display_handle: DisplayHandle,
    pub loop_handle: LoopHandle<'static, Self>,
    pub loop_signal: LoopSignal,
    pub socket_name: OsString,

    // Wayland protocol globals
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
    pub input_method_state: InputMethodManagerState,
    #[allow(dead_code)]
    pub text_input_state: TextInputManagerState,
    pub xdg_foreign_state: XdgForeignState,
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
    pub ime_popups: Vec<ImPopupSurface>,
    pub dnd_icon: Option<WlSurface>,
    pub seat: Seat<Self>,
    pub pointer_location: Point<f64, Logical>,
    pub last_pointer_move: Instant,
    pub cursor_status: CursorImageStatus,
    pub window_meta: HashMap<AeroWindowKey, AeroWindowMeta>,
    pub active_drag: Option<ActiveWindowDrag>,
    pub active_resize: Option<ActiveWindowResize>,
    pub snap_preview: Option<AeroSnapZone>,
    pub flip3d: Flip3dState,
    pub show_desktop_active: bool,
    pub cascade_index: i32,
    pub pending_spawn_cmds: Vec<Vec<String>>,
    pub spawned_children: Vec<Child>,

    pub shell: ShellState,
    pub damage: DamageController,
    pub session_lock: SessionLockRuntime,
    pub portal_ipc: PortalIpcServer,
    pub wallpaper_next_requested: bool,

    pub dmabuf_import_ok: bool,
    pub frame_count: u64,
    pub direct_scanout_frames: u64,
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

        // Sync WAYLAND_DISPLAY into systemd --user ONLY inside standalone GDM Aero7DWM sessions
        // (never during tty3 test harnesses, so tty2 GNOME session env stays 100% untouched!).
        if std::env::var("AERO7_DWM_SESSION").as_deref() == Ok("1") {
            let _ = Command::new("dbus-update-activation-environment")
                .args(["--systemd", "WAYLAND_DISPLAY", "XDG_CURRENT_DESKTOP", "XDG_SESSION_TYPE"])
                .env("WAYLAND_DISPLAY", &socket_name)
                .env("XDG_CURRENT_DESKTOP", "Aero7DWM")
                .env("XDG_SESSION_TYPE", "wayland")
                .stdin(Stdio::null())
                .stdout(Stdio::null())
                .stderr(Stdio::null())
                .spawn();
        }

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
        let input_method_state = InputMethodManagerState::new::<Self, _>(&dh, |_| true);
        let text_input_state = TextInputManagerState::new::<Self>(&dh);
        let xdg_foreign_state = XdgForeignState::new::<Self>(&dh);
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
        let portal_ipc = PortalIpcServer::start_local();

        info!("Advertised Aero7 DWM v0.6.0 RC globals (input-method-v2, text-input-v3, xdg-foreign-v2, ext-session-lock-v1, ext-idle-notify-v1, pointer-constraints, relative-pointer, fractional-scale 1.0x, wlr-layer-shell, xdg-activation, aero_dwm_v1, portal-ipc)");

        let mut seat_state = SeatState::new();
        let mut seat = seat_state.new_wl_seat(&dh, "seat0");
        seat.add_keyboard(XkbConfig::default(), 250, 25)
            .context("failed to initialize XKB keyboard")?;
        seat.add_pointer();

        let now = Instant::now();
        Ok(Self {
            start_time: now,
            last_tick: now,
            last_activity: now,
            last_clock_second: 0,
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
            input_method_state,
            text_input_state,
            xdg_foreign_state,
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
            ime_popups: Vec::new(),
            dnd_icon: None,
            seat,
            pointer_location: Point::from((420.0, 260.0)),
            last_pointer_move: now,
            cursor_status: CursorImageStatus::default_named(),
            window_meta: HashMap::new(),
            active_drag: None,
            active_resize: None,
            snap_preview: None,
            flip3d: Flip3dState::default(),
            show_desktop_active: false,
            cascade_index: 0,
            pending_spawn_cmds: Vec::new(),
            spawned_children: Vec::new(),
            shell,
            damage: DamageController::default(),
            session_lock: SessionLockRuntime::default(),
            portal_ipc,
            wallpaper_next_requested: false,
            dmabuf_import_ok: true,
            frame_count: 0,
            direct_scanout_frames: 0,
        })
    }

    #[inline]
    pub fn mark_dirty(&mut self) {
        self.damage.mark_dirty();
    }

    pub fn notify_user_activity(&mut self) {
        self.last_activity = Instant::now();
        self.idle_notifier_state.notify_activity(&self.seat);
        self.damage.mark_dirty();
    }

    /// Launch `aero7-dwm-lock` (Win7 LogonUI `ext-session-lock-v1` client) cleanly.
    pub fn trigger_lock_screen(&mut self, test_unlock_ms: Option<u64>) {
        if self.session_lock.is_locked() {
            return;
        }
        let bin = find_lock_binary();
        let mut argv = vec![
            bin,
            "--lang".to_string(),
            self.shell.settings.language.code().to_string(),
        ];
        if let Some(ms) = test_unlock_ms {
            argv.push("--test-unlock-after-ms".to_string());
            argv.push(ms.to_string());
        }
        self.shell.close_all_popups();
        self.spawn_client_command(&argv);
        self.mark_dirty();
    }

    /// True if any window morph, opening/minimizing animation, caption hover glow, auto-hide slide, or Flip 3D is active.
    pub fn has_active_animations(&self) -> bool {
        if self.active_drag.is_some()
            || self.active_resize.is_some()
            || self.shell.desktop.rubber_band.is_some()
            || self.shell.superbar.drag_reorder.is_some()
            || self.shell.flyout.volume_dragging
        {
            return true;
        }
        if self.shell.settings.auto_hide_taskbar
            && self.shell.superbar.auto_hide_progress > 0.005
            && self.shell.superbar.auto_hide_progress < 0.995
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
        if self.portal_ipc.has_pending_capture() {
            return true;
        }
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

    fn build_wg_context(&self, win: Option<&Window>) -> WgWindowContext {
        let Some(w) = win else {
            return WgWindowContext {
                x: self.pointer_location.x.round() as i32,
                y: self.pointer_location.y.round() as i32,
                is_desktop: true,
                ..Default::default()
            };
        };
        let key = Self::window_key(w);
        let win_id = match key {
            Some(AeroWindowKey::X11(id)) => id,
            Some(AeroWindowKey::Wayland(ref oid)) => oid.protocol_id(),
            None => 0,
        };
        let app_id = self.window_app_id(w);
        let is_max = key
            .as_ref()
            .and_then(|k| self.window_meta.get(k))
            .map(|m| m.maximized)
            .unwrap_or(false);
        WgWindowContext {
            x: self.pointer_location.x.round() as i32,
            y: self.pointer_location.y.round() as i32,
            win_id,
            wm_class: app_id.clone(),
            app_id,
            title: self.window_title(w),
            is_maximized: is_max,
            is_desktop: false,
        }
    }

    /// Advance per-frame animations, auto-hide, D-Bus bridge IPC, WGestures IPC & idle lock check.
    pub fn tick_animations(&mut self) {
        self.poll_shared_settings();

        // Poll D-Bus bridge (SNI, Notifications, wpctl, nmcli, upower, MPRIS)
        if self.shell.dbus_bridge.poll_io() {
            self.damage.mark_dirty();
        }

        // Track C1: prune dismissed/dead IME candidate popups
        let before_ime = self.ime_popups.len();
        self.ime_popups.retain(|p| p.alive());
        if self.ime_popups.len() != before_ime {
            self.damage.mark_dirty();
        }

        // Track C2: poll xdg-desktop-portal-aero7 Unix socket IPC (zero idle overhead)
        let portal_outputs: Vec<PortalOutputDesc> = self
            .space
            .outputs()
            .filter_map(|o| {
                let rect = self.space.output_geometry(o)?;
                Some(PortalOutputDesc {
                    name: o.name(),
                    rect,
                })
            })
            .collect();
        if self.portal_ipc.poll_io(&portal_outputs, &self.shell.settings) {
            self.damage.mark_dirty();
        }

        // Poll WGestures ShellBridge Contract 2 Unix socket
        let ptr_win = self.window_under_with_ssd(self.pointer_location).map(|(w, _, _)| w);
        let foc_win = self.focused_window_key().and_then(|k| self.find_window_by_key(&k));
        let ptr_ctx = self.build_wg_context(ptr_win.as_ref());
        let foc_ctx = self.build_wg_context(foc_win.as_ref());
        let mons = self.all_output_rects();
        let (wg_actions, wg_dirty) = self.shell.wgestures.poll_io(&ptr_ctx, &foc_ctx, &mons);
        if wg_dirty {
            self.damage.mark_dirty();
        }
        for req in wg_actions {
            match req {
                WgIncomingRequest::WindowAction { win_id, op } => {
                    self.handle_wgestures_window_action(win_id, &op);
                }
            }
        }

        // Live second-hand tick ONLY while Clock flyout is open (preserves 0% idle GPU!)
        if self.shell.flyout.active == Some(ActiveFlyout::Clock) {
            let now_sec = SystemTime::now()
                .duration_since(UNIX_EPOCH)
                .map(|d| d.as_secs())
                .unwrap_or(0);
            if now_sec != self.last_clock_second {
                self.last_clock_second = now_sec;
                self.damage.mark_dirty();
            }
        }

        // Optional idle auto-lock timeout
        if self.shell.settings.idle_lock_secs > 0
            && !self.session_lock.is_locked()
            && self.last_activity.elapsed().as_secs() >= self.shell.settings.idle_lock_secs
        {
            self.last_activity = Instant::now();
            self.trigger_lock_screen(None);
        }

        let now = Instant::now();
        let dt_ms = now
            .saturating_duration_since(self.last_tick)
            .as_secs_f32()
            * 1000.0;
        self.last_tick = now;

        let out = self.primary_output_size();
        let keep_bar = self.shell.start_menu.open || self.shell.flyout.active.is_some();
        if self.shell.superbar.step_auto_hide(
            &self.shell.settings,
            self.pointer_location,
            out,
            keep_bar,
            dt_ms,
        ) {
            self.damage.mark_dirty();
        }

        let prev_flip = self.flip3d.open_progress;
        self.flip3d.step(dt_ms);
        if (self.flip3d.open_progress - prev_flip).abs() > 1e-4 {
            self.damage.mark_dirty();
        }

        let hovered_btn: Option<(AeroWindowKey, usize)> = if !self.shell.start_menu.open
            && !self.flip3d.active
            && !self.shell.alttab.active
            && !self.shell.winp.active
            && !self.session_lock.is_locked()
        {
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

    pub fn compute_superbar_groups(&self) -> Vec<TaskbarGroupButton> {
        let out = self.primary_output_size();
        let focused = self.focused_window_key();
        let items: Vec<LiveWindowInfo> = self
            .space
            .elements()
            .filter_map(|w| {
                let k = Self::window_key(w)?;
                let meta = self.window_meta.get(&k);
                if meta.map(|m| m.flags.skip_taskbar).unwrap_or(false) {
                    return None;
                }
                let minimized = self.is_window_minimized(w);
                Some(LiveWindowInfo {
                    active: focused.as_ref() == Some(&k) && !minimized,
                    app_id: self.window_app_id(w),
                    title: self.window_title(w),
                    minimized,
                    progress: meta.map(|m| m.taskbar_progress).unwrap_or_default(),
                    demands_attention: meta.map(|m| m.demands_attention).unwrap_or(false),
                    key: k,
                })
            })
            .collect();
        self.shell
            .superbar
            .compute_groups(out, &self.shell.settings, &items, self.pointer_location)
    }

    pub fn current_peek_bar_layout(&self, groups: &[TaskbarGroupButton]) -> Option<PeekBarLayout> {
        let gid = self.shell.superbar.hovered_group_id.as_deref()?;
        let group = groups.iter().find(|g| g.group_id == gid && g.is_running())?;
        let out = self.primary_output_size();
        let bar = self.shell.superbar.bar_rect(out, &self.shell.settings);
        let has_mpris = self
            .shell
            .dbus_bridge
            .mpris
            .as_ref()
            .map(|m| m.active)
            .unwrap_or(false);
        PeekBarLayout::compute(
            out,
            bar,
            self.shell.settings.taskbar_edge,
            group,
            self.pointer_location,
            has_mpris,
        )
    }

    pub fn tray_summary(&self) -> TrayRenderSummary {
        TrayRenderSummary {
            volume_pct: self.shell.dbus_bridge.audio.volume_pct,
            muted: self.shell.dbus_bridge.audio.muted,
            net_connected: self.shell.dbus_bridge.network.connected,
            net_wifi: self.shell.dbus_bridge.network.conn_type == "wifi",
            has_battery: self.shell.dbus_bridge.power.has_battery,
            on_ac: self.shell.dbus_bridge.power.on_ac,
            battery_pct: self.shell.dbus_bridge.power.battery_pct,
            sni_count: self.shell.dbus_bridge.sni_items.len(),
            unread_notifications: self.shell.dbus_bridge.history.len(),
        }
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

fn find_lock_binary() -> String {
    if let Ok(exe) = std::env::current_exe() {
        if let Some(dir) = exe.parent() {
            for name in ["aero7-dwm-lock", "aero7_dwm_lock"] {
                let sibling = dir.join(name);
                if sibling.is_file() {
                    return sibling.to_string_lossy().into_owned();
                }
            }
        }
    }
    resolve_bin_command("aero7-dwm-lock")
}
