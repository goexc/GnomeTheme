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
    io::Read,
    os::unix::{io::AsFd, net::UnixStream},
    path::PathBuf,
    process::{Child, Command, Stdio},
    sync::Arc,
    time::{Duration, Instant, SystemTime, UNIX_EPOCH},
};

use aero7_dwm_protocol::{AeroWindowFlags, CaptionButtonMask, ExtendedFrameMargins, ThumbnailClip};
use anyhow::{Context, Result};
use smithay::{
    backend::drm::DrmDeviceFd,
    desktop::{PopupManager, Space, Window},
    input::{
        Seat, SeatState,
        keyboard::XkbConfig,
        pointer::{CursorIcon, CursorImageStatus, GrabStartData as PointerGrabStartData},
    },
    reexports::{
        calloop::{Interest, LoopHandle, LoopSignal, Mode, PostAction, generic::Generic},
        wayland_server::{
            Display, DisplayHandle, Resource,
            protocol::{
                wl_data_device_manager::DndAction,
                wl_data_source::{self, WlDataSource},
                wl_surface::WlSurface,
            },
        },
    },
    utils::{IsAlive, Logical, Point, Serial, Size},
    wayland::{
        compositor::CompositorState,
        cursor_shape::CursorShapeManagerState,
        dmabuf::{DmabufGlobal, DmabufState},
        drm_syncobj::{DrmSyncobjState, supports_syncobj_eventfd},
        fractional_scale::FractionalScaleManagerState,
        idle_notify::IdleNotifierState,
        input_method::{InputMethodManagerState, PopupSurface as ImPopupSurface},
        output::OutputManagerState,
        pointer_constraints::PointerConstraintsState,
        relative_pointer::RelativePointerManagerState,
        selection::{
            data_device::{DataDeviceState, SourceMetadata, start_dnd, with_source_metadata},
            primary_selection::PrimarySelectionState,
        },
        session_lock::SessionLockManagerState,
        shell::{
            wlr_layer::WlrLayerShellState,
            xdg::{PopupSurface, XdgShellState, decoration::XdgDecorationState},
        },
        shm::ShmState,
        single_pixel_buffer::SinglePixelBufferState,
        socket::ListeningSocketSource,
        text_input::TextInputManagerState,
        viewporter::ViewporterState,
        virtual_keyboard::VirtualKeyboardManagerState,
        xdg_activation::XdgActivationState,
        xdg_foreign::XdgForeignState,
        xwayland_shell::XWaylandShellState,
    },
    xwayland::X11Wm,
};
use tracing::{debug, info, warn};

use crate::{
    config::{LaunchConfig, SsdHitRegion},
    protocols::{
        output_mgmt::OutputManagementState,
        portal_ipc::{PortalIpcServer, PortalOutputDesc, PortalWindowDesc, portal_window_id},
    },
    render::anim::{AeroSnapZone, ClosingWindowGhost, Flip3dState, SnapRippleEffect, WindowVisualTransform},
    shell::{
        ShellState,
        flyouts::ActiveFlyout,
        settings::resolve_bin_command,
        superbar::{TrayRenderSummary, current_clock_minute},
        taskbar_state::{LiveWindowInfo, PeekBarLayout, SuperbarHit, TaskbarGroupButton},
        wgestures_ipc::{WgIncomingRequest, WgWindowContext},
    },
    wm::{
        ActiveWindowDrag, ActiveWindowResize, AeroClientState, AeroWindowKey, AeroWindowMeta,
        DamageController, SessionLockRuntime,
    },
};

/// Maximum bytes read from a Wayland client's `text/uri-list` DnD payload (1 MiB safety cap).
const MAX_DND_URI_BYTES: usize = 1024 * 1024;
/// Linux `BTN_LEFT` evdev button code for server-initiated Desktop DnD pointer grabs.
const DND_BTN_LEFT: u32 = 0x110;

/// Non-blocking stream receiving `text/uri-list` from a client-initiated Wayland drag source.
pub struct IncomingDndUriStream {
    pub stream: UnixStream,
    pub buf: Vec<u8>,
    pub started_at: Instant,
}

/// Deferred desktop drop waiting for an in-flight `text/uri-list` stream to reach EOF.
pub struct PendingDesktopDrop {
    pub drop_pt: Point<f64, Logical>,
    pub force_copy: bool,
    pub out_size: Size<i32, Logical>,
    pub source: Option<WlDataSource>,
}

/// Active compositor-initiated Wayland `ServerDnDGrab` payload dragged from Desktop icon(s)
/// onto a mapped client window.
pub struct OutgoingDesktopDnd {
    #[allow(dead_code)]
    pub paths: Vec<PathBuf>,
    pub uri_list: String,
    pub plain_text: String,
    pub chosen_action: DndAction,
    pub accepted_mime: Option<String>,
    #[allow(dead_code)]
    pub dropped: bool,
    pub pointer_over_desktop: bool,
}

/// Bidirectional Wayland `wl_data_device` <-> Desktop icon layer Drag & Drop runtime state.
pub struct DesktopDndRuntime {
    pub client_source: Option<WlDataSource>,
    pub client_offers_uri_list: bool,
    pub client_actions: DndAction,
    pub incoming_stream: Option<IncomingDndUriStream>,
    pub prefetched_paths: Option<Vec<PathBuf>>,
    pub desktop_drop_consumed: bool,
    pub pending_drop: Option<PendingDesktopDrop>,
    pub outgoing: Option<OutgoingDesktopDnd>,
}

impl Default for DesktopDndRuntime {
    fn default() -> Self {
        Self {
            client_source: None,
            client_offers_uri_list: false,
            client_actions: DndAction::empty(),
            incoming_stream: None,
            prefetched_paths: None,
            desktop_drop_consumed: false,
            pending_drop: None,
            outgoing: None,
        }
    }
}

impl DesktopDndRuntime {
    /// Reset inbound client drag fields cleanly (preserving `incoming_stream` only if a drop is pending).
    pub fn clear_inbound_drag(&mut self) {
        self.client_source = None;
        self.client_offers_uri_list = false;
        self.client_actions = DndAction::empty();
        self.desktop_drop_consumed = false;
        if self.pending_drop.is_none() {
            self.incoming_stream = None;
            self.prefetched_paths = None;
        }
    }
}

/// Choose a single concrete Wayland `DndAction` for dropping onto the Desktop.
pub fn choose_desktop_dnd_action(supported: DndAction, force_copy: bool) -> DndAction {
    if force_copy && supported.contains(DndAction::Copy) {
        DndAction::Copy
    } else if !force_copy && supported.contains(DndAction::Move) {
        DndAction::Move
    } else if supported.contains(DndAction::Copy) {
        DndAction::Copy
    } else if supported.contains(DndAction::Move) {
        DndAction::Move
    } else {
        DndAction::Copy
    }
}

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
    #[allow(dead_code)]
    pub virtual_keyboard_state: VirtualKeyboardManagerState,
    #[allow(dead_code)]
    pub cursor_shape_state: CursorShapeManagerState,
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
    pub output_mgmt: OutputManagementState,
    pub xwayland_shell_state: XWaylandShellState,

    // XWayland state
    pub xwm: Option<X11Wm>,
    pub xdisplay: Option<u32>,
    pub x11_ewmh_monitor: Option<crate::xwayland::X11EwmhMonitor>,
    pub xwayland_restart_attempts: u32,

    // Window Manager, Scheme I Shell & Damage/Lock state
    pub space: Space<Window>,
    pub popups: PopupManager,
    pub active_popup_grabs: Vec<PopupSurface>,
    pub ime_popups: Vec<ImPopupSurface>,
    pub dnd_icon: Option<WlSurface>,
    pub desktop_dnd: DesktopDndRuntime,
    pub seat: Seat<Self>,
    pub pointer_location: Point<f64, Logical>,
    pub last_pointer_move: Instant,
    pub cursor_status: CursorImageStatus,
    pub compositor_cursor_override: Option<CursorIcon>,
    pub window_meta: HashMap<AeroWindowKey, AeroWindowMeta>,
    pub active_drag: Option<ActiveWindowDrag>,
    pub active_resize: Option<ActiveWindowResize>,
    pub pressed_caption_btn: Option<(AeroWindowKey, usize)>,
    pub last_title_icon_click: Option<(AeroWindowKey, Instant)>,
    pub last_titlebar_click: Option<(AeroWindowKey, Instant)>,
    /// M-99-4 DWM2-21: Double-click tracker for top/bottom SSD border vertical Aero Stretch.
    pub last_resize_edge_click: Option<(AeroWindowKey, Instant)>,
    pub snap_preview: Option<AeroSnapZone>,
    /// M-99-4 DWM2-19: Smooth 170ms expansion progress (`0.0..=1.0`) & cursor origin for Aero Snap preview.
    pub snap_preview_progress: f32,
    pub snap_preview_origin: Point<i32, Logical>,
    pub snap_ripples: Vec<SnapRippleEffect>,
    pub next_ghost_id: u64,
    pub closing_ghosts: Vec<ClosingWindowGhost>,
    pub flip3d: Flip3dState,
    pub show_desktop_active: bool,
    /// MRU focus history (index 0 = most recently focused normal window).
    pub mru_focus: Vec<AeroWindowKey>,
    /// Snapshot of windows minimized by `Win+M` so `Win+Shift+M` restores ONLY those.
    pub win_m_minimized: Vec<AeroWindowKey>,
    /// Snapshot of windows minimized by `Win+D` so toggling Show Desktop restores ONLY those.
    pub show_desktop_minimized: Vec<AeroWindowKey>,
    /// Tracks solo `Super_L`/`Super_R` tap (toggles Start Menu on release if no chord occurred).
    pub super_pressed_alone: bool,
    /// True when the desktop background itself holds focus (gates `F2` rename & Desktop `Alt+F4`).
    pub desktop_focused: bool,
    /// 300ms hover-leave grace timer bridging the gap between Superbar tiles and Aero Peek bar.
    pub peek_leave_deadline: Option<Instant>,
    pub cascade_index: i32,
    pub pending_spawn_cmds: Vec<Vec<String>>,
    pub spawned_children: Vec<Child>,
    pub last_child_reap: Instant,

    pub shell: ShellState,
    pub damage: DamageController,
    pub session_lock: SessionLockRuntime,
    pub portal_ipc: PortalIpcServer,
    pub wallpaper_next_requested: bool,
    pub input_config_dirty: bool,
    pub xkb_config_dirty: bool,
    pub dpms_asleep: bool,
    pub projection_dirty: bool,
    pub session_autostarts_launched: bool,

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
        let virtual_keyboard_state = VirtualKeyboardManagerState::new::<Self, _>(&dh, |_| true);
        let cursor_shape_state = CursorShapeManagerState::new::<Self>(&dh);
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
        let output_mgmt = OutputManagementState::new(&dh);
        let xwayland_shell_state = XWaylandShellState::new::<Self>(&dh);
        let portal_ipc = PortalIpcServer::start_local();

        info!("Advertised Aero7 DWM v1.1 globals (wp-cursor-shape-v1, virtual-keyboard-v1, zwlr-output-manager-v1, input-method-v2, text-input-v3, xdg-foreign-v2, ext-session-lock-v1, ext-idle-notify-v1, pointer-constraints, relative-pointer, fractional-scale 1.0x, wlr-layer-shell, xdg-activation, aero_dwm_v1, portal-ipc)");

        let mut seat_state = SeatState::new();
        let mut seat = seat_state.new_wl_seat(&dh, "seat0");
        let xkb_cfg = XkbConfig {
            layout: &shell.settings.xkb_layout,
            variant: &shell.settings.xkb_variant,
            options: if shell.settings.xkb_options.is_empty() {
                None
            } else {
                Some(shell.settings.xkb_options.clone())
            },
            ..XkbConfig::default()
        };
        if let Err(err) = seat.add_keyboard(
            xkb_cfg,
            shell.settings.kbd_repeat_delay_ms,
            shell.settings.kbd_repeat_rate,
        ) {
            warn!(?err, "Configured XKB keymap failed; falling back to default XKB layout");
            seat.add_keyboard(XkbConfig::default(), 250, 25)
                .context("failed to initialize fallback XKB keyboard")?;
        }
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
            virtual_keyboard_state,
            cursor_shape_state,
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
            output_mgmt,
            xwayland_shell_state,
            xwm: None,
            xdisplay: None,
            x11_ewmh_monitor: None,
            xwayland_restart_attempts: 0,
            space: Space::default(),
            popups: PopupManager::default(),
            active_popup_grabs: Vec::new(),
            ime_popups: Vec::new(),
            dnd_icon: None,
            desktop_dnd: DesktopDndRuntime::default(),
            seat,
            pointer_location: Point::from((420.0, 260.0)),
            last_pointer_move: now,
            cursor_status: CursorImageStatus::default_named(),
            compositor_cursor_override: None,
            window_meta: HashMap::new(),
            active_drag: None,
            active_resize: None,
            pressed_caption_btn: None,
            last_title_icon_click: None,
            last_titlebar_click: None,
            last_resize_edge_click: None,
            snap_preview: None,
            snap_preview_progress: 0.0,
            snap_preview_origin: Point::from((0, 0)),
            snap_ripples: Vec::new(),
            next_ghost_id: 1,
            closing_ghosts: Vec::new(),
            flip3d: Flip3dState::default(),
            show_desktop_active: false,
            mru_focus: Vec::new(),
            win_m_minimized: Vec::new(),
            show_desktop_minimized: Vec::new(),
            super_pressed_alone: false,
            desktop_focused: true,
            peek_leave_deadline: None,
            cascade_index: 0,
            pending_spawn_cmds: Vec::new(),
            spawned_children: Vec::new(),
            last_child_reap: Instant::now(),
            shell,
            damage: DamageController::default(),
            session_lock: SessionLockRuntime::default(),
            portal_ipc,
            wallpaper_next_requested: false,
            input_config_dirty: true,
            xkb_config_dirty: false,
            dpms_asleep: false,
            projection_dirty: false,
            session_autostarts_launched: false,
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
        if self.dpms_asleep {
            self.dpms_asleep = false;
            self.damage.force_warmup(4);
        }
        self.damage.mark_dirty();
    }

    /// Activity notification for pure pointer motion: wakes idle/DPMS and schedules cursor update
    /// WITHOUT invalidating cached glass blur FBOs unless visual chrome/hover state changes.
    pub fn notify_user_activity_cursor_only(&mut self) {
        self.last_activity = Instant::now();
        self.idle_notifier_state.notify_activity(&self.seat);
        if self.dpms_asleep {
            self.dpms_asleep = false;
            self.damage.force_warmup(4);
        } else {
            self.damage.mark_cursor_dirty();
        }
    }

    /// Dismiss all active Wayland `xdg_popup` grabs in topmost-first order (M-DWM-5 Track H2).
    pub fn dismiss_popup_grabs(&mut self) {
        if self.active_popup_grabs.is_empty() {
            return;
        }
        let grabs: Vec<PopupSurface> = self.active_popup_grabs.drain(..).collect();
        for popup in grabs.into_iter().rev() {
            if popup.alive() {
                popup.send_popup_done();
            }
        }
        self.mark_dirty();
    }

    /// Apply pending XKB keymap / repeat-rate changes dynamically when settings update (Track H5).
    pub fn apply_xkb_if_dirty(&mut self) {
        if !self.xkb_config_dirty {
            return;
        }
        self.xkb_config_dirty = false;
        let layout = self.shell.settings.xkb_layout.clone();
        let variant = self.shell.settings.xkb_variant.clone();
        let options = if self.shell.settings.xkb_options.is_empty() {
            None
        } else {
            Some(self.shell.settings.xkb_options.clone())
        };
        let delay = self.shell.settings.kbd_repeat_delay_ms;
        let rate = self.shell.settings.kbd_repeat_rate;
        if let Some(kbd) = self.seat.get_keyboard() {
            let xkb = XkbConfig {
                layout: &layout,
                variant: &variant,
                options,
                ..XkbConfig::default()
            };
            if let Err(err) = kbd.set_xkb_config(self, xkb) {
                warn!(?err, layout = %layout, "Dynamic XKB reload failed");
            } else {
                info!(layout = %layout, variant = %variant, delay, rate, "Reloaded live XKB keyboard layout");
            }
            kbd.change_repeat_info(rate, delay);
        }
    }

    /// Launch standalone GDM session autostart helpers (Polkit agent & IME daemon) AFTER `WAYLAND_DISPLAY`
    /// and XWayland `DISPLAY` are bound, avoiding the pre-socket startup race (Track H3).
    pub fn launch_session_autostarts_once(&mut self) {
        if self.session_autostarts_launched || std::env::var("AERO7_DWM_SESSION").as_deref() != Ok("1") {
            return;
        }
        self.session_autostarts_launched = true;

        // Update systemd/D-Bus activation env now that DISPLAY=:N is also ready
        let mut sync_args = vec![
            "--systemd",
            "WAYLAND_DISPLAY",
            "XDG_CURRENT_DESKTOP",
            "XDG_SESSION_TYPE",
        ];
        if self.xdisplay.is_some() {
            sync_args.push("DISPLAY");
        }
        let mut env_cmd = Command::new("dbus-update-activation-environment");
        env_cmd
            .args(&sync_args)
            .env("WAYLAND_DISPLAY", &self.socket_name)
            .env("XDG_CURRENT_DESKTOP", "Aero7DWM")
            .env("XDG_SESSION_TYPE", "wayland")
            .stdin(Stdio::null())
            .stdout(Stdio::null())
            .stderr(Stdio::null());
        if let Some(dpy) = self.xdisplay {
            env_cmd.env("DISPLAY", format!(":{dpy}"));
        }
        let _ = env_cmd.spawn();

        // Start Polkit authentication agent if installed
        for agent in [
            "/usr/libexec/polkit-gnome-authentication-agent-1",
            "/usr/libexec/xfce-polkit",
            "/usr/libexec/lxqt-policykit-agent",
        ] {
            if std::path::Path::new(agent).is_file() {
                self.spawn_client_command(&[agent.to_string()]);
                break;
            }
        }

        // Start Wayland/XWayland IME daemon cleanly after sockets are live
        if std::path::Path::new("/usr/bin/fcitx5").is_file() {
            self.spawn_client_command(&["/usr/bin/fcitx5".to_string()]);
        } else if std::path::Path::new("/usr/bin/ibus-daemon").is_file() {
            self.spawn_client_command(&[
                "/usr/bin/ibus-daemon".to_string(),
                "-rxR".to_string(),
            ]);
        }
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
            || self.desktop_dnd.incoming_stream.is_some()
            || self.desktop_dnd.pending_drop.is_some()
            || !self.closing_ghosts.is_empty()
            || !self.snap_ripples.is_empty()
        {
            return true;
        }
        if self.shell.settings.auto_hide_taskbar
            && self.shell.superbar.auto_hide_progress > 0.005
            && self.shell.superbar.auto_hide_progress < 0.995
        {
            return true;
        }
        if self.flip3d.is_animating() {
            return true;
        }
        if self.snap_preview.is_some() && self.snap_preview_progress < 0.999 {
            return true;
        }
        if matches!(
            self.cursor_status,
            CursorImageStatus::Named(CursorIcon::Wait | CursorIcon::Progress)
        ) {
            return true;
        }
        if self.shell.superbar.show_desktop_hover_since.is_some()
            && !self.shell.superbar.show_desktop_peek_active
        {
            return true;
        }
        if self.shell.superbar.peek_wireframe_candidate.is_some() {
            return true;
        }
        if self.shell.flyout.active == Some(ActiveFlyout::Volume)
            && (self.shell.flyout.vu_smoothed > 0.005
                || (!self.shell.dbus_bridge.audio.muted
                    && self.shell.dbus_bridge.audio.peak_level > 0.005))
        {
            return true;
        }
        if self.shell.start_menu.open && self.shell.start_menu.jumplist_hover_candidate.is_some() {
            return true;
        }
        let now = Instant::now();
        for meta in self.window_meta.values() {
            if meta.anim.is_some() {
                return true;
            }
            if meta.is_flash_pulsing(now) {
                return true;
            }
            if meta.taskbar_progress.kind == crate::shell::taskbar_state::TaskbarProgressKind::Indeterminate {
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

    fn apply_new_settings(&mut self, new_settings: crate::shell::settings::AeroSettings) {
        let old_color = self.shell.settings.colorization_tuple();
        let new_color = new_settings.colorization_tuple();
        let input_changed = (self.shell.settings.mouse_speed - new_settings.mouse_speed).abs() > 1e-6
            || self.shell.settings.mouse_flat_accel != new_settings.mouse_flat_accel
            || self.shell.settings.mouse_left_handed != new_settings.mouse_left_handed
            || self.shell.settings.natural_scroll != new_settings.natural_scroll
            || self.shell.settings.touchpad_tap_to_click != new_settings.touchpad_tap_to_click;
        let xkb_changed = self.shell.settings.xkb_layout != new_settings.xkb_layout
            || self.shell.settings.xkb_variant != new_settings.xkb_variant
            || self.shell.settings.xkb_options != new_settings.xkb_options
            || self.shell.settings.kbd_repeat_delay_ms != new_settings.kbd_repeat_delay_ms
            || self.shell.settings.kbd_repeat_rate != new_settings.kbd_repeat_rate;

        let out_sz = self.primary_output_size();
        crate::shell::cairo_util::set_cleartype_dpi(
            crate::shell::cairo_util::snap_text_scale_to_dpi(new_settings.text_scaling_factor),
        );
        let next_wa = self.shell.superbar.work_area_rect(out_sz, &new_settings);
        self.shell.desktop.sync_work_area(next_wa);
        self.shell.desktop.update_language(new_settings.language, out_sz);
        self.shell.settings = new_settings;
        if input_changed {
            self.input_config_dirty = true;
        }
        if xkb_changed {
            self.xkb_config_dirty = true;
        }
        if old_color != new_color {
            self.aero_dwm_protocol
                .broadcast_colorization(new_color.0, new_color.1, new_color.2);
        }
        self.mark_dirty();
    }

    /// Apply async D-Bus bridge GSettings pushes & zero-subprocess `config.toml` mtime reloads.
    pub fn poll_shared_settings(&mut self) {
        let bridge_updates = self.shell.dbus_bridge.take_pending_settings();
        for values in bridge_updates {
            if let Some(next) = self.shell.watcher.merge_bridge_update(&self.shell.settings, &values) {
                self.apply_new_settings(next);
            }
        }
        if let Some(new_settings) = self.shell.watcher.poll_if_due(&self.shell.settings) {
            self.apply_new_settings(new_settings);
        }
        self.apply_xkb_if_dirty();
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
        if !self.spawned_children.is_empty()
            && self.last_child_reap.elapsed() >= Duration::from_millis(500)
        {
            self.reap_exited_children();
        }
        // Poll D-Bus bridge FIRST so async `settings_changed` pushes apply immediately on this tick!
        if self.shell.dbus_bridge.poll_io() {
            self.damage.mark_dirty();
        }
        if self.poll_desktop_dnd() {
            self.damage.mark_dirty();
        }
        self.poll_shared_settings();

        // Phase 1 Aero Peek 300ms hover-leave grace timer expiry
        if let Some(deadline) = self.peek_leave_deadline {
            if Instant::now() >= deadline {
                self.peek_leave_deadline = None;
                if self.shell.superbar.hovered_group_id.take().is_some() {
                    self.shell.superbar.peek_wireframe_window = None;
                    self.shell.superbar.peek_wireframe_candidate = None;
                    self.damage.mark_dirty();
                }
            }
        }

        // Track C1 & H2: prune dismissed/dead IME & grabbed XDG popups
        let before_ime = self.ime_popups.len();
        self.ime_popups.retain(|p| p.alive());
        if self.ime_popups.len() != before_ime {
            self.damage.mark_dirty();
        }
        self.active_popup_grabs.retain(|p| p.alive());

        // Drain XWayland `_NET_WM_STATE_{ABOVE,BELOW,DEMANDS_ATTENTION}` events from background monitor
        let x11_events = self
            .x11_ewmh_monitor
            .as_ref()
            .map(|m| m.poll_events())
            .unwrap_or_default();
        if !x11_events.is_empty() {
            let ev_now = Instant::now();
            let mut z_changed = false;
            let mut play_bell = false;
            for ev in x11_events {
                let key = AeroWindowKey::X11(ev.xid);
                let meta = self.window_meta.entry(key).or_default();
                let changed =
                    crate::xwayland::apply_x11_net_wm_state(meta, ev.atom, ev.action, ev_now);
                if changed {
                    match ev.atom {
                        crate::xwayland::X11NetWmStateAtom::Above
                        | crate::xwayland::X11NetWmStateAtom::Below => z_changed = true,
                        crate::xwayland::X11NetWmStateAtom::DemandsAttention => {
                            if meta.demands_attention {
                                play_bell = true;
                            }
                        }
                    }
                }
            }
            if z_changed {
                self.enforce_z_order();
            }
            if play_bell {
                crate::shell::flyouts::play_aero7_sound("bell-window-system");
            }
            self.damage.mark_dirty();
        }

        // Track C2 + Item 11: poll xdg-desktop-portal-aero7 Unix socket IPC (zero idle overhead)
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
        let focused_key = self.focused_window_key();
        let portal_windows: Vec<PortalWindowDesc> = self
            .space
            .elements()
            .rev()
            .filter_map(|w| {
                let key = Self::window_key(w)?;
                let loc = self.space.element_location(w)?;
                let bbox = self.space.element_geometry(w)?;
                let meta = self.window_meta.get(&key);
                let minimized = meta.map(|m| m.minimized).unwrap_or(false);
                let skip_taskbar = meta.map(|m| m.flags.skip_taskbar).unwrap_or(false);
                let rect = smithay::utils::Rectangle::new(loc, bbox.size);
                Some(PortalWindowDesc {
                    id: portal_window_id(&key),
                    key: key.clone(),
                    title: self.window_title(w),
                    app_id: self.window_app_id(w),
                    rect,
                    focused: focused_key.as_ref() == Some(&key) && !minimized,
                    minimized,
                    skip_taskbar,
                })
            })
            .collect();
        if self
            .portal_ipc
            .poll_io(&portal_outputs, &portal_windows, &self.shell.settings)
        {
            self.damage.mark_dirty();
        }
        for mv in self.portal_ipc.take_pending_moves() {
            if let Some(win) = self.find_window_by_key(&mv.key) {
                let new_loc = Point::from((mv.x, mv.y));
                self.space.map_element(win.clone(), new_loc, false);
                if let Some(x11) = win.x11_surface() {
                    let cur = x11.geometry();
                    let _ = x11.configure(smithay::utils::Rectangle::new(new_loc, cur.size));
                }
                if let Some(meta) = self.window_meta.get_mut(&mv.key) {
                    meta.anim = None;
                }
                self.damage.mark_dirty();
            }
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

        // Track 1A: Synchronize PipeWire VU peak monitoring & smooth Volume flyout VU decay
        self.shell.sync_vu_monitoring();
        if self.shell.flyout.active == Some(ActiveFlyout::Volume) {
            let target_peak = self.shell.dbus_bridge.audio.peak_level;
            let muted = self.shell.dbus_bridge.audio.muted;
            if self.shell.flyout.step_audio_vu(target_peak, muted, dt_ms) {
                self.damage.mark_dirty();
            }
        }
        // Track 1A: Lightweight ~2s Trash directory mtime stat (syncs Recycle Bin full/empty icon)
        if self.shell.desktop.poll_trash_status_if_due(now) {
            self.damage.mark_dirty();
        }

        let out = self.primary_output_size();
        let any_demands_attention = self
            .window_meta
            .values()
            .any(|m| m.demands_attention || m.is_flash_pulsing(now));
        let open_flyout_or_menu = self.shell.flyout.active.is_some()
            || self.shell.superbar.popup_menu.is_some()
            || self.shell.window_menu.is_some()
            || self.shell.context_menu.is_some();
        let keep_bar = self.shell.start_menu.open
            || any_demands_attention
            || self.shell.superbar.hovered_group_id.is_some()
            || open_flyout_or_menu;
        if self.shell.superbar.step_auto_hide(
            &self.shell.settings,
            self.pointer_location,
            out,
            keep_bar,
            dt_ms,
        ) {
            self.damage.mark_dirty();
        }
        // TB2-07: Smooth 225ms in / 500ms out Superbar tile hover Hot-Track state machine
        let groups_for_hover = self.compute_superbar_groups();
        if self.shell.superbar.step_tile_hovers(&groups_for_hover, dt_ms) {
            self.damage.mark_dirty();
        }
        // Track 1A: Advance 380ms single-window Peek card hover dwell even when cursor stays still
        if self.shell.superbar.peek_wireframe_candidate.is_some() {
            let target = self
                .current_peek_bar_layout(&groups_for_hover)
                .and_then(|pl| pl.hovered_wireframe_target(self.pointer_location));
            if self.shell.superbar.step_peek_card_dwell(target, now) {
                self.damage.mark_dirty();
            }
        }
        // Item 8: 500ms hover dwell on far-right Show Desktop sliver activates live Peek wireframe
        let hovering_show_desktop = !self.session_lock.is_locked()
            && !self.shell.start_menu.open
            && !self.flip3d.active
            && !self.shell.alttab.active
            && !self.shell.winp.active
            && !open_flyout_or_menu
            && matches!(
                self.shell.superbar.hit_test(
                    self.pointer_location,
                    out,
                    &self.shell.settings,
                    &groups_for_hover,
                ),
                Some(SuperbarHit::ShowDesktop)
            );
        if self
            .shell
            .superbar
            .step_show_desktop_peek(hovering_show_desktop, now)
        {
            self.damage.mark_dirty();
        }
        // SM2-03 + Item 9: 150ms Start Menu avatar morph & 350ms Jump List hover dwell
        if self.shell.start_menu.open {
            let bar_h = self.shell.settings.effective_taskbar_height();
            let hit = crate::shell::start_menu::hit_test_start_menu(
                self.pointer_location,
                out,
                bar_h,
                self.shell.settings.taskbar_edge,
                &self.shell.start_menu,
                self.shell.settings.language,
            );
            let hov_place = match hit {
                crate::shell::start_menu::StartMenuHit::PlaceIndex(idx) => Some(idx),
                _ => None,
            };
            let hovered_arrow_row = match hit {
                crate::shell::start_menu::StartMenuHit::LeftJumpArrow(row_idx) => Some(row_idx),
                _ => None,
            };
            let keep_jl = matches!(
                hit,
                crate::shell::start_menu::StartMenuHit::JumpListItem(_)
                    | crate::shell::start_menu::StartMenuHit::JumpListPinToggle(_)
                    | crate::shell::start_menu::StartMenuHit::InsideMenu
            ) || matches!(
                hit,
                crate::shell::start_menu::StartMenuHit::LeftRow(r)
                    if Some(r) == self.shell.start_menu.active_jumplist_row
            );
            if self.shell.start_menu.step_jumplist_hover(
                hovered_arrow_row,
                keep_jl,
                now,
                self.shell.settings.language,
            ) {
                if let Some(key) = self.shell.start_menu.active_jumplist_key.clone() {
                    let pinned = self.shell.superbar.pinned_jumplist_for(&key);
                    self.shell.start_menu.set_jumplist_pinned_files(pinned);
                }
                self.damage.mark_dirty();
            }
            if self.shell.start_menu.step_avatar_morph(hov_place, dt_ms) {
                self.damage.mark_dirty();
            }
        }

        let prev_flip = self.flip3d.open_progress;
        let prev_vis = self.flip3d.visual_idx;
        self.flip3d.step(dt_ms);
        if (self.flip3d.open_progress - prev_flip).abs() > 1e-4
            || (self.flip3d.visual_idx - prev_vis).abs() > 1e-4
        {
            self.damage.mark_dirty();
        }
        if self.snap_preview.is_some() && self.snap_preview_progress < 1.0 {
            self.snap_preview_progress = (self.snap_preview_progress + dt_ms.clamp(0.0, 64.0) / 170.0).min(1.0);
            self.damage.mark_dirty();
        } else if self.snap_preview.is_none() {
            self.snap_preview_progress = 0.0;
        }

        let bar_rect = self.shell.superbar.bar_rect(out, &self.shell.settings);
        let orb_hov = !self.session_lock.is_locked()
            && self.pointer_location.x >= bar_rect.loc.x as f64
            && self.pointer_location.x <= (bar_rect.loc.x + 60) as f64
            && self.pointer_location.y >= (bar_rect.loc.y - 6) as f64
            && self.pointer_location.y <= (bar_rect.loc.y + bar_rect.size.h) as f64;
        let prev_orb_a = self.shell.orb_hover_alpha;
        let orb_step = (dt_ms.clamp(0.0, 100.0)) / 250.0;
        if orb_hov {
            self.shell.orb_hover_alpha = (self.shell.orb_hover_alpha + orb_step).min(1.0);
        } else {
            self.shell.orb_hover_alpha = (self.shell.orb_hover_alpha - orb_step).max(0.0);
        }
        if (self.shell.orb_hover_alpha - prev_orb_a).abs() > 1e-4 {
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
            if meta.step_flash(now) || meta.is_flash_pulsing(now) {
                any_changed = true;
            }
            if let Some(ref anim) = meta.anim {
                any_changed = true;
                if anim.evaluate(now).finished {
                    meta.anim = None;
                }
            }
        }
        let before_ghosts = self.closing_ghosts.len();
        self.closing_ghosts.retain(|g| !g.evaluate(now).finished);
        if !self.closing_ghosts.is_empty() || self.closing_ghosts.len() != before_ghosts {
            any_changed = true;
        }
        let before_ripples = self.snap_ripples.len();
        self.snap_ripples.retain(|r| r.progress(now).is_some());
        if !self.snap_ripples.is_empty() || self.snap_ripples.len() != before_ripples {
            any_changed = true;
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

    /// Compute shader uniform `u_btn_state = [pressed_btn(0/1/2/3), en_min, en_max, en_close]`.
    pub fn window_btn_state_uniform(&self, window: &Window) -> [f32; 4] {
        let key = Self::window_key(window);
        let pressed = if let (Some(ref k), Some((ref pk, btn_idx))) = (&key, &self.pressed_caption_btn) {
            if pk == k {
                // Only render sunken Pressed state while pointer remains inside the pressed button
                let still_inside = self
                    .window_under_with_ssd(self.pointer_location)
                    .and_then(|(w, _, reg)| {
                        if Self::window_key(&w).as_ref() != Some(k) {
                            return None;
                        }
                        match reg {
                            SsdHitRegion::MinimizeButton => Some(0usize),
                            SsdHitRegion::MaximizeButton => Some(1usize),
                            SsdHitRegion::CloseButton => Some(2usize),
                            _ => None,
                        }
                    })
                    == Some(*btn_idx);
                if still_inside { (*btn_idx as f32) + 1.0 } else { 0.0 }
            } else {
                0.0
            }
        } else {
            0.0
        };
        let (en_min, en_max, en_close) = key
            .as_ref()
            .and_then(|k| self.window_meta.get(k))
            .map(|m| {
                let mask = m.effective_caption_mask();
                (
                    if mask.minimize { 1.0f32 } else { 0.0f32 },
                    if mask.maximize { 1.0f32 } else { 0.0f32 },
                    if mask.close { 1.0f32 } else { 0.0f32 },
                )
            })
            .unwrap_or((1.0, 1.0, 1.0));
        [pressed, en_min, en_max, en_close]
    }

    /// Open the Win7 Window System Menu for `window` at `anchor`.
    pub fn open_window_system_menu(&mut self, window: &Window, anchor: Point<i32, Logical>) {
        let Some(key) = Self::window_key(window) else {
            return;
        };
        let out = self.primary_output_size();
        let is_max = self.is_window_maximized(window);
        let btn_st = self.window_btn_state_uniform(window);
        self.shell.close_all_popups();
        self.shell.window_menu = Some(crate::shell::window_menu::WindowSystemMenu::open_at(
            key,
            anchor,
            out,
            is_max,
            btn_st[1] > 0.5,
            btn_st[2] > 0.5,
            btn_st[3] > 0.5,
        ));
        crate::shell::flyouts::play_aero7_sound("menu-popup");
        self.damage.mark_dirty();
    }

    pub fn compute_superbar_groups(&self) -> Vec<TaskbarGroupButton> {
        let out = self.primary_output_size();
        let focused = self.focused_window_key();
        let now = Instant::now();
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
                    custom_icon_name: meta.and_then(|m| m.custom_icon_name.clone()),
                    title: self.window_title(w),
                    minimized,
                    progress: meta.map(|m| m.taskbar_progress).unwrap_or_default(),
                    demands_attention: meta
                        .map(|m| m.demands_attention || m.is_flash_pulsing(now))
                        .unwrap_or(false),
                    flash_intensity: meta.map(|m| m.flash_intensity(now)).unwrap_or(0.0),
                    overlay_badge_count: meta.map(|m| m.overlay_badge_count).unwrap_or(0),
                    overlay_icon_name: meta.and_then(|m| m.overlay_icon_name.clone()),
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
        // Scope MPRIS transport controls strictly to the matching media player's taskbar group!
        let has_mpris = self
            .shell
            .dbus_bridge
            .mpris
            .as_ref()
            .map(|m| m.active && m.matches_app(&group.group_id, &group.app_id))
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

    pub fn has_live_thumbnail_overlay(&self) -> bool {
        self.shell.alttab.active || self.shell.superbar.hovered_group_id.is_some()
    }

    pub fn is_window_live_thumbnailed(&self, key: &AeroWindowKey) -> bool {
        if self.shell.alttab.active
            && self.shell.alttab.entries.iter().any(|e| {
                matches!(e, crate::shell::switchers::AltTabEntry::Window { key: k, .. } if k == key)
            })
        {
            return true;
        }
        if let Some(ref gid) = self.shell.superbar.hovered_group_id {
            let groups = self.compute_superbar_groups();
            if groups
                .iter()
                .any(|g| &g.group_id == gid && g.windows.contains(key))
            {
                return true;
            }
        }
        false
    }

    /// Update Wayland drag feedback while a client drag hovers over the Desktop and pre-fetch
    /// its `text/uri-list` payload asynchronously before drop release (avoids `DnDGrab` cancel race).
    pub fn hover_client_dnd_over_desktop(&mut self, force_copy: bool) {
        let Some(source) = self.desktop_dnd.client_source.clone() else {
            return;
        };
        if !source.alive() {
            self.desktop_dnd.clear_inbound_drag();
            return;
        }
        if let Ok((mimes, actions)) =
            with_source_metadata(&source, |m| (m.mime_types.clone(), m.dnd_action))
        {
            self.desktop_dnd.client_offers_uri_list =
                mimes.iter().any(|m| m == "text/uri-list");
            self.desktop_dnd.client_actions = actions;
        }
        if !self.desktop_dnd.client_offers_uri_list {
            source.target(None);
            return;
        }
        let action = choose_desktop_dnd_action(self.desktop_dnd.client_actions, force_copy);
        source.target(Some("text/uri-list".to_string()));
        if source.version() >= wl_data_source::EVT_ACTION_SINCE {
            source.action(action);
        }
        if self.desktop_dnd.prefetched_paths.is_none() && self.desktop_dnd.incoming_stream.is_none()
        {
            if let Ok((rx, tx)) = UnixStream::pair() {
                if rx.set_nonblocking(true).is_ok() {
                    source.send("text/uri-list".to_string(), tx.as_fd());
                    drop(tx);
                    self.desktop_dnd.incoming_stream = Some(IncomingDndUriStream {
                        stream: rx,
                        buf: Vec::with_capacity(512),
                        started_at: Instant::now(),
                    });
                    self.flush_clients();
                }
            }
        }
    }

    /// Accept an inbound Wayland client drag drop over the Desktop BEFORE `DnDGrab` unsets.
    /// Returns `true` if a `text/uri-list` desktop drop was executed or armed for immediate completion.
    pub fn try_accept_client_dnd_drop_on_desktop(
        &mut self,
        force_copy: bool,
        out_size: Size<i32, Logical>,
    ) -> bool {
        let Some(source) = self.desktop_dnd.client_source.clone() else {
            return false;
        };
        if !source.alive() {
            return false;
        }
        if !self.desktop_dnd.client_offers_uri_list {
            if let Ok((mimes, actions)) =
                with_source_metadata(&source, |m| (m.mime_types.clone(), m.dnd_action))
            {
                self.desktop_dnd.client_offers_uri_list =
                    mimes.iter().any(|m| m == "text/uri-list");
                self.desktop_dnd.client_actions = actions;
            }
        }
        if !self.desktop_dnd.client_offers_uri_list {
            return false;
        }

        let action = choose_desktop_dnd_action(self.desktop_dnd.client_actions, force_copy);
        let eff_copy = action == DndAction::Copy;
        source.target(Some("text/uri-list".to_string()));
        if source.version() >= wl_data_source::EVT_ACTION_SINCE {
            source.action(action);
        }
        if source.version() >= wl_data_source::EVT_DND_DROP_PERFORMED_SINCE {
            source.dnd_drop_performed();
        }

        // Drain any already-buffered bytes on the pre-fetch stream first
        let _ = self.poll_desktop_dnd();

        if let Some(paths) = self.desktop_dnd.prefetched_paths.take() {
            let report = self.shell.desktop.handle_external_file_drop(
                &paths,
                self.pointer_location,
                eff_copy,
                out_size,
            );
            if source.alive() && source.version() >= wl_data_source::EVT_DND_FINISHED_SINCE {
                source.dnd_finished();
            }
            self.desktop_dnd.desktop_drop_consumed = true;
            self.flush_clients();
            self.mark_dirty();
            info!(
                count = report.processed_paths.len(),
                target = ?report.target,
                "Completed inbound Wayland text/uri-list drop onto Aero7 Desktop"
            );
            return true;
        }

        // Ultra-fast drag where stream hasn't started or hasn't hit EOF yet: arm pending drop!
        if self.desktop_dnd.incoming_stream.is_none() {
            if let Ok((rx, tx)) = UnixStream::pair() {
                if rx.set_nonblocking(true).is_ok() {
                    source.send("text/uri-list".to_string(), tx.as_fd());
                    drop(tx);
                    self.desktop_dnd.incoming_stream = Some(IncomingDndUriStream {
                        stream: rx,
                        buf: Vec::with_capacity(512),
                        started_at: Instant::now(),
                    });
                }
            }
        }
        if self.desktop_dnd.incoming_stream.is_some() {
            self.desktop_dnd.pending_drop = Some(PendingDesktopDrop {
                drop_pt: self.pointer_location,
                force_copy: eff_copy,
                out_size,
                source: Some(source),
            });
            self.desktop_dnd.desktop_drop_consumed = true;
            self.flush_clients();
            self.mark_dirty();
            return true;
        }
        false
    }

    /// Initiate a real compositor-driven Wayland `ServerDnDGrab` (`text/uri-list`) when dragging
    /// Desktop file/folder icon(s) out over an open Wayland client window.
    pub fn start_outbound_desktop_dnd(
        &mut self,
        paths: Vec<PathBuf>,
        start_pointer: Point<f64, Logical>,
        serial: Serial,
    ) -> bool {
        if paths.is_empty() || self.desktop_dnd.outgoing.is_some() {
            return false;
        }
        let uri_list = crate::shell::desktop::encode_uri_list(&paths);
        if uri_list.is_empty() {
            return false;
        }
        let plain_text = paths
            .iter()
            .map(|p| p.to_string_lossy().into_owned())
            .collect::<Vec<_>>()
            .join("\n");
        self.desktop_dnd.outgoing = Some(OutgoingDesktopDnd {
            paths,
            uri_list,
            plain_text,
            chosen_action: DndAction::Copy,
            accepted_mime: None,
            dropped: false,
            pointer_over_desktop: false,
        });
        let start_data = PointerGrabStartData {
            focus: None,
            button: DND_BTN_LEFT,
            location: start_pointer,
        };
        let metadata = SourceMetadata {
            mime_types: vec![
                "text/uri-list".to_string(),
                "text/plain;charset=utf-8".to_string(),
                "text/plain".to_string(),
            ],
            dnd_action: DndAction::Copy | DndAction::Move,
        };
        let dh = self.display_handle.clone();
        let seat = self.seat.clone();
        start_dnd(&dh, &seat, self, serial, Some(start_data), None, metadata);
        self.compositor_cursor_override = Some(CursorIcon::Copy);
        self.mark_dirty();
        info!("Started outbound Wayland ServerDnDGrab from Aero7 Desktop icon");
        true
    }

    /// Poll non-blocking inbound `text/uri-list` stream and execute any pending desktop drop on EOF.
    pub fn poll_desktop_dnd(&mut self) -> bool {
        let mut eof_or_done = false;
        let mut timed_out = false;
        if let Some(ref mut inc) = self.desktop_dnd.incoming_stream {
            let mut chunk = [0u8; 4096];
            loop {
                match inc.stream.read(&mut chunk) {
                    Ok(0) => {
                        eof_or_done = true;
                        break;
                    }
                    Ok(n) => {
                        let avail = MAX_DND_URI_BYTES.saturating_sub(inc.buf.len());
                        let take = n.min(avail);
                        inc.buf.extend_from_slice(&chunk[..take]);
                        if inc.buf.len() >= MAX_DND_URI_BYTES {
                            eof_or_done = true;
                            break;
                        }
                    }
                    Err(ref e) if e.kind() == std::io::ErrorKind::WouldBlock => break,
                    Err(_) => {
                        eof_or_done = true;
                        break;
                    }
                }
            }
            if !eof_or_done && inc.started_at.elapsed() > Duration::from_secs(2) {
                timed_out = true;
            }
        }

        if timed_out {
            self.desktop_dnd.incoming_stream = None;
            self.desktop_dnd.pending_drop = None;
            return false;
        }
        if !eof_or_done {
            return false;
        }

        let Some(inc) = self.desktop_dnd.incoming_stream.take() else {
            return false;
        };
        let raw = String::from_utf8_lossy(&inc.buf);
        let paths = crate::shell::desktop::parse_uri_list(&raw);

        if let Some(pending) = self.desktop_dnd.pending_drop.take() {
            if !paths.is_empty() {
                let report = self.shell.desktop.handle_external_file_drop(
                    &paths,
                    pending.drop_pt,
                    pending.force_copy,
                    pending.out_size,
                );
                info!(
                    count = report.processed_paths.len(),
                    target = ?report.target,
                    "Completed deferred inbound Wayland text/uri-list drop onto Aero7 Desktop"
                );
            }
            if let Some(src) = pending.source {
                if src.alive() && src.version() >= wl_data_source::EVT_DND_FINISHED_SINCE {
                    src.dnd_finished();
                }
            }
            self.flush_clients();
            return true;
        }

        if !paths.is_empty() {
            self.desktop_dnd.prefetched_paths = Some(paths);
        }
        false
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

    pub fn set_surface_blur_behind(
        &mut self,
        surface: &WlSurface,
        enabled: bool,
        rects: Vec<smithay::utils::Rectangle<i32, Logical>>,
    ) {
        let key = AeroWindowKey::Wayland(surface.id());
        let meta = self.window_meta.entry(key).or_default();
        meta.blur_behind = enabled;
        if enabled {
            meta.blur_behind_rect = rects.first().copied();
            meta.blur_behind_rects = rects;
        } else {
            meta.blur_behind_rect = None;
            meta.blur_behind_rects.clear();
        }
        self.mark_dirty();
    }

    pub fn set_surface_window_flags(&mut self, surface: &WlSurface, flags: AeroWindowFlags) {
        let key = AeroWindowKey::Wayland(surface.id());
        self.window_meta.entry(key).or_default().flags = flags;
        self.enforce_z_order();
        self.mark_dirty();
    }

    pub fn set_surface_caption_mask(&mut self, surface: &WlSurface, mask: CaptionButtonMask) {
        let key = AeroWindowKey::Wayland(surface.id());
        self.window_meta.entry(key).or_default().caption_mask = Some(mask);
        self.mark_dirty();
    }

    pub fn set_surface_custom_icon(&mut self, surface: &WlSurface, icon_name: String) {
        let key = AeroWindowKey::Wayland(surface.id());
        let trimmed = icon_name.trim().to_string();
        self.window_meta.entry(key).or_default().custom_icon_name =
            if trimmed.is_empty() { None } else { Some(trimmed) };
        self.mark_dirty();
    }

    pub fn set_surface_taskbar_progress(
        &mut self,
        surface: &WlSurface,
        state_code: u32,
        value_permille: u32,
    ) {
        use crate::shell::taskbar_state::{TaskbarProgress, TaskbarProgressKind};
        let kind = match state_code {
            1 => TaskbarProgressKind::Normal,
            2 => TaskbarProgressKind::Paused,
            3 => TaskbarProgressKind::Error,
            4 => TaskbarProgressKind::Indeterminate,
            _ => TaskbarProgressKind::None,
        };
        let fraction = (value_permille.min(1000) as f32) / 1000.0;
        let key = AeroWindowKey::Wayland(surface.id());
        self.window_meta.entry(key).or_default().taskbar_progress = TaskbarProgress { kind, fraction };
        self.mark_dirty();
    }

    pub fn set_surface_overlay_icon(
        &mut self,
        surface: &WlSurface,
        icon_name: String,
        badge_count: u32,
    ) {
        let key = AeroWindowKey::Wayland(surface.id());
        let meta = self.window_meta.entry(key).or_default();
        let trimmed = icon_name.trim().to_string();
        meta.overlay_icon_name = if trimmed.is_empty() { None } else { Some(trimmed) };
        meta.overlay_badge_count = badge_count;
        self.mark_dirty();
    }

    pub fn set_window_flash_by_key(&mut self, key: AeroWindowKey, count: u32, continuous: bool) {
        let now = Instant::now();
        self.window_meta
            .entry(key)
            .or_default()
            .set_flash(count, continuous, now);
        if count > 0 || continuous {
            crate::shell::flyouts::play_aero7_sound("bell-window-system");
        }
        self.mark_dirty();
    }

    pub fn set_surface_flash_window(&mut self, surface: &WlSurface, count: u32, continuous: bool) {
        let key = AeroWindowKey::Wayland(surface.id());
        self.set_window_flash_by_key(key, count, continuous);
    }

    pub fn set_surface_thumbnail_clip(&mut self, surface: &WlSurface, clip: Option<ThumbnailClip>) {
        let key = AeroWindowKey::Wayland(surface.id());
        self.window_meta.entry(key).or_default().thumbnail_clip = clip;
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
                    if let Some(br) = m.blur_behind_rect {
                        [
                            br.size.w.clamp(0, client_size.w) as f32,
                            br.size.w.clamp(0, client_size.w) as f32,
                            br.size.h.clamp(0, client_size.h) as f32,
                            br.size.h.clamp(0, client_size.h) as f32,
                        ]
                    } else {
                        [
                            client_size.w as f32,
                            client_size.w as f32,
                            client_size.h as f32,
                            client_size.h as f32,
                        ]
                    }
                } else {
                    let eff = if m.maximized {
                        m.extended_margins.collapsed_for_maximized()
                    } else {
                        m.extended_margins
                    };
                    eff.resolved_for_client(client_size.w, client_size.h)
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

    pub fn is_window_maximized(&self, window: &Window) -> bool {
        Self::window_key(window)
            .and_then(|k| self.window_meta.get(&k))
            .map(|m| m.maximized)
            .unwrap_or(false)
    }

    pub fn is_window_fixed_size(&self, window: &Window) -> bool {
        Self::window_key(window)
            .and_then(|k| self.window_meta.get(&k))
            .map(|m| m.is_fixed_size())
            .unwrap_or(false)
    }

    pub fn can_maximize_window(&self, window: &Window) -> bool {
        Self::window_key(window)
            .and_then(|k| self.window_meta.get(&k))
            .map(|m| m.can_maximize())
            .unwrap_or(true)
    }

    /// True if any visible (non-minimized) window is maximized (triggers Win7 Superbar dark glass shift).
    pub fn any_window_maximized(&self) -> bool {
        self.space.elements().any(|w| {
            !self.is_window_minimized(w) && self.is_window_maximized(w)
        })
    }

    /// Resolve a window's exact Superbar button rect for accurate minimize/unminimize flight targeting.
    pub fn taskbar_slot_rect_for_window(
        &self,
        key: &AeroWindowKey,
    ) -> smithay::utils::Rectangle<i32, Logical> {
        let groups = self.compute_superbar_groups();
        if let Some(g) = groups.iter().find(|g| g.windows.contains(key)) {
            return g.rect;
        }
        let out = self.primary_output_size();
        let bar = self.shell.superbar.bar_rect(out, &self.shell.settings);
        smithay::utils::Rectangle::new(
            Point::from((72, bar.loc.y)),
            Size::from((120, bar.size.h.max(32))),
        )
    }

    /// Spawn a 195ms 3D perspective closing ghost right before a normal window unmaps.
    pub fn spawn_closing_ghost(&mut self, key: &AeroWindowKey, window: &Window) {
        if self.is_window_minimized(window) {
            return;
        }
        let meta = self.window_meta.get(key);
        if meta.map(|m| m.is_override_redirect || m.fullscreen).unwrap_or(false) {
            return;
        }
        let Some(loc) = self.space.element_location(window) else {
            return;
        };
        let bbox = window.geometry();
        if bbox.size.w < 64 || bbox.size.h < 48 {
            return;
        }
        let uses_ssd = meta.map(|m| m.uses_ssd).unwrap_or(false);
        let is_max = meta.map(|m| m.maximized).unwrap_or(false);
        let outer_rect = if uses_ssd && !is_max {
            crate::config::SsdFrameGeometry::from_client_rect(loc, bbox.size).outer
        } else if uses_ssd {
            smithay::utils::Rectangle::new(
                Point::from((loc.x, loc.y - crate::config::AERO_TITLEBAR_H_PX)),
                Size::from((bbox.size.w, bbox.size.h + crate::config::AERO_TITLEBAR_H_PX)),
            )
        } else {
            smithay::utils::Rectangle::new(loc, bbox.size)
        };
        let id = self.next_ghost_id;
        self.next_ghost_id = self.next_ghost_id.wrapping_add(1).max(1);
        if self.closing_ghosts.len() >= 8 {
            self.closing_ghosts.remove(0);
        }
        self.closing_ghosts
            .push(ClosingWindowGhost::new(id, key.clone(), outer_rect));
        self.mark_dirty();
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

    /// Non-blocking reap of exited spawned client children so short-lived or closed apps never leave `<defunct>` zombies.
    pub fn reap_exited_children(&mut self) -> usize {
        self.last_child_reap = Instant::now();
        reap_child_handles(&mut self.spawned_children)
    }

    pub fn spawn_client_command(&mut self, argv: &[String]) {
        self.reap_exited_children();
        let (effective_argv, appended_no_sandbox) =
            adjust_client_argv_for_uid(argv, current_effective_uid());
        let Some((prog, args)) = effective_argv.split_first() else {
            return;
        };
        if appended_no_sandbox {
            warn!(
                prog = %prog,
                "Running compositor as UID 0; appended --no-sandbox for Chromium-based client"
            );
        }
        let mut cmd = Command::new(prog);
        cmd.args(args)
            .env("WAYLAND_DISPLAY", &self.socket_name)
            .env("GDK_BACKEND", "wayland")
            .env("QT_QPA_PLATFORM", "wayland")
            .env("MOZ_ENABLE_WAYLAND", "1")
            .env("MOZ_GTK_TITLEBAR_DECORATION", "system")
            .env("ELECTRON_OZONE_PLATFORM_HINT", "wayland")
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

fn current_effective_uid() -> u32 {
    extern "C" {
        fn geteuid() -> u32;
    }
    // SAFETY: `geteuid` is an async-signal-safe POSIX libc call with no preconditions.
    unsafe { geteuid() }
}

fn is_chromium_browser_binary(prog: &str) -> bool {
    let base = std::path::Path::new(prog)
        .file_name()
        .and_then(|s| s.to_str())
        .unwrap_or(prog)
        .to_ascii_lowercase();
    matches!(
        base.as_str(),
        "google-chrome"
            | "google-chrome-stable"
            | "google-chrome-beta"
            | "google-chrome-unstable"
            | "chrome"
            | "chromium"
            | "chromium-browser"
            | "microsoft-edge"
            | "microsoft-edge-stable"
            | "microsoft-edge-beta"
            | "brave-browser"
            | "brave"
    )
}

/// Under a root (`euid == 0`) graphical session, Chromium-based browsers unconditionally abort
/// unless `--no-sandbox` is passed. Keep non-root sessions untouched (`euid != 0`).
pub(crate) fn adjust_client_argv_for_uid(argv: &[String], euid: u32) -> (Vec<String>, bool) {
    let mut out = argv.to_vec();
    if euid != 0 {
        return (out, false);
    }
    let Some(prog) = out.first() else {
        return (out, false);
    };
    if is_chromium_browser_binary(prog) && !out[1..].iter().any(|a| a == "--no-sandbox") {
        out.insert(1, "--no-sandbox".to_string());
        return (out, true);
    }
    (out, false)
}

pub(crate) fn reap_child_handles(children: &mut Vec<Child>) -> usize {
    if children.is_empty() {
        return 0;
    }
    let before = children.len();
    children.retain_mut(|child| match child.try_wait() {
        Ok(Some(status)) => {
            debug!(pid = child.id(), %status, "Reaped exited client child process");
            false
        }
        Ok(None) => true,
        Err(err) => {
            debug!(pid = child.id(), ?err, "Failed to poll spawned child; dropping handle");
            false
        }
    });
    before - children.len()
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn test_adjust_client_argv_for_uid_root_chromium_guard() {
        let chrome = vec![
            "/usr/bin/google-chrome-stable".to_string(),
            "--new-window".to_string(),
        ];

        // Non-root sessions remain completely untouched (sandbox preserved)
        let (non_root, added) = adjust_client_argv_for_uid(&chrome, 1000);
        assert!(!added);
        assert_eq!(non_root, chrome);

        // UID 0 appends --no-sandbox when missing
        let (root_chrome, added) = adjust_client_argv_for_uid(&chrome, 0);
        assert!(added);
        assert_eq!(
            root_chrome,
            vec![
                "/usr/bin/google-chrome-stable",
                "--no-sandbox",
                "--new-window",
            ]
        );

        // Does not duplicate --no-sandbox when already present
        let already = vec![
            "/usr/bin/chromium".to_string(),
            "--no-sandbox".to_string(),
        ];
        let (deduped, added) = adjust_client_argv_for_uid(&already, 0);
        assert!(!added);
        assert_eq!(deduped, already);

        // Non-Chromium apps under UID 0 are never modified
        let calc = vec!["/root/.local/bin/aero7-calc".to_string()];
        let (root_calc, added) = adjust_client_argv_for_uid(&calc, 0);
        assert!(!added);
        assert_eq!(root_calc, calc);
    }

    #[test]
    fn test_reap_child_handles_clears_exited_processes() {
        let mut children = Vec::new();
        let child = Command::new("/bin/true")
            .stdout(Stdio::null())
            .stderr(Stdio::null())
            .spawn()
            .expect("spawn /bin/true");
        children.push(child);

        let mut reaped = 0;
        for _ in 0..50 {
            reaped += reap_child_handles(&mut children);
            if children.is_empty() {
                break;
            }
            std::thread::sleep(Duration::from_millis(10));
        }
        assert_eq!(reaped, 1);
        assert!(children.is_empty());
    }
}
