//! Bare-metal DRM/KMS + GBM + EGL + libseat + libinput backend for AlmaLinux 10 + GTX 750 Ti.
//!
//! PoC-1 runs the full multi-pass offscreen FBO Dual-Kawase Frosted Glass pipeline,
//! `aero_dwm_v1` extended glass protocol, XWayland `24.1.9`, and NVIDIA `linux-drm-syncobj-v1`
//! Explicit Sync directly on `HDMI-A-1 2560x1440 @ 74.6Hz` (`Xrgb8888`, Scale `1.0`).

use std::{
    cell::RefCell,
    collections::HashMap,
    path::PathBuf,
    rc::Rc,
    time::Duration,
};

use anyhow::{Context, Result, bail};
use smithay::{
    backend::{
        allocator::{
            Fourcc as DrmFourcc, Format as DrmFormat, Modifier as DrmModifier,
            gbm::{GbmAllocator, GbmBufferFlags, GbmDevice},
        },
        drm::{
            DrmDevice, DrmDeviceFd, DrmEvent, DrmNode,
            compositor::{DrmCompositor, FrameFlags},
            exporter::gbm::GbmFramebufferExporter,
        },
        egl::{EGLContext, EGLDisplay},
        libinput::{LibinputInputBackend, LibinputSessionInterface},
        renderer::{
            ImportDma, ImportEgl,
            gles::GlesRenderer,
        },
        session::{Event as SessionEvent, Session, libseat::LibSeatSession},
        udev::{self, UdevBackend, UdevEvent},
    },
    output::{Mode as OutputMode, Output, OutputModeSource, PhysicalProperties, Subpixel},
    reexports::{
        calloop::{
            EventLoop,
            timer::{TimeoutAction, Timer},
        },
        drm::control::{
            Device as ControlDevice,
            Mode as DrmMode,
            ModeTypeFlags,
            connector::{self, State as ConnectorState},
            crtc,
        },
        input::{AccelProfile, Device as LibinputDevice, Libinput},
        rustix::fs::OFlags,
        wayland_server::{Display, backend::GlobalId},
    },
    utils::{DeviceFd, Size, Transform},
    wayland::dmabuf::DmabufFeedbackBuilder,
};
use tracing::{error, info, warn};

use crate::{
    config::LaunchConfig,
    input::process_input_event,
    protocols::output_mgmt::{OutputHeadSnapshot, OutputModeSnapshot, match_mode_index},
    render::{
        AeroShaders, build_frame_elements,
        anim::AeroSnapZone,
        blur::AeroBlurPipeline,
        cursor::CursorRenderCache,
        shell_pass::ShellRenderCaches,
        skin::AeroSkinCache,
        title_text::TitleTextCache,
        wallpaper::WallpaperCache,
    },
    shell::{
        desktop::DesktopIconsCache,
        flyouts::ActiveFlyout,
        superbar::current_clock_minute,
        switchers::ProjectionMode,
    },
    state::Aero7DwmState,
    xwayland::init_xwayland,
};

type AeroDrmCompositor = DrmCompositor<
    GbmAllocator<DrmDeviceFd>,
    GbmFramebufferExporter<DrmDeviceFd>,
    (),
    DrmDeviceFd,
>;

struct KmsSurface {
    connector: connector::Handle,
    name: String,
    phys_mm: (i32, i32),
    modes: Vec<DrmMode>,
    current_mode: DrmMode,
    output: Output,
    global_id: GlobalId,
    compositor: AeroDrmCompositor,
    enabled: bool,
    dpms_off: bool,
    pending_vblank: bool,
}

struct KmsRuntime {
    drm: DrmDevice,
    gbm: GbmDevice<DrmDeviceFd>,
    renderer_formats: Vec<DrmFormat>,
    renderer: GlesRenderer,
    shaders: AeroShaders,
    blur_pipeline: AeroBlurPipeline,
    title_cache: TitleTextCache,
    shell_caches: ShellRenderCaches,
    wallpaper_cache: WallpaperCache,
    desktop_icons_cache: DesktopIconsCache,
    cursor_cache: CursorRenderCache,
    skin_cache: AeroSkinCache,
    surfaces: HashMap<crtc::Handle, KmsSurface>,
    crtc_order: Vec<crtc::Handle>,
    active: bool,
    drag_stress_start: Option<std::time::Instant>,
    drag_stress_origins: Vec<(crate::wm::AeroWindowKey, smithay::utils::Point<i32, smithay::utils::Logical>)>,
    drag_stress_frames: u64,
}

pub fn run(cfg: LaunchConfig) -> Result<()> {
    info!("Starting Aero7 DWM v1.0.0 GA (Bare-Metal DRM/KMS + Win7 SP1 Calibrated FBO Glass + Direct Scanout + IME v2/v3 + Portal IPC + Scheme I Shell)");

    let mut event_loop: EventLoop<Aero7DwmState> =
        EventLoop::try_new().context("failed to create calloop EventLoop")?;
    let display: Display<Aero7DwmState> =
        Display::new().context("failed to create Wayland Display")?;

    let mut state = Aero7DwmState::new(
        display,
        &event_loop.handle(),
        event_loop.get_signal(),
        &cfg,
    )?;

    let (mut session, session_notifier) =
        LibSeatSession::new().context("failed to open LibSeatSession (need active VT / seat0)")?;
    let seat_name = session.seat();
    info!(seat = %seat_name, "Acquired LibSeatSession");

    let gpu_path: PathBuf = udev::primary_gpu(&seat_name)
        .context("udev::primary_gpu failed")?
        .or_else(|| {
            for candidate in ["/dev/dri/card1", "/dev/dri/card0"] {
                let p = PathBuf::from(candidate);
                if p.exists() {
                    return Some(p);
                }
            }
            None
        })
        .context("no DRM GPU device found under /dev/dri/")?;
    info!(path = %gpu_path.display(), "Selected primary DRM GPU");

    let open_flags = OFlags::RDWR | OFlags::CLOEXEC | OFlags::NOCTTY | OFlags::NONBLOCK;
    let raw_fd = session
        .open(&gpu_path, open_flags)
        .with_context(|| format!("libseat failed to open {}", gpu_path.display()))?;
    let drm_fd = DrmDeviceFd::new(DeviceFd::from(raw_fd));

    let (mut drm, drm_notifier) =
        DrmDevice::new(drm_fd.clone(), true).context("DrmDevice::new failed")?;
    let gbm = GbmDevice::new(drm_fd.clone()).context("GbmDevice::new failed (nvidia-drm_gbm.so)")?;
    let egl_display = unsafe { EGLDisplay::new(gbm.clone()) }.context("EGLDisplay::new failed")?;
    let egl_context = EGLContext::new(&egl_display).context("EGLContext::new failed")?;
    let mut renderer = unsafe { GlesRenderer::new(egl_context) }.context("GlesRenderer::new failed")?;

    if let Err(err) = renderer.bind_wl_display(&state.display_handle) {
        warn!(?err, "Optional EGL bind_wl_display warning");
    }

    let primary_node = DrmNode::from_file(&drm_fd).ok();
    let render_node = primary_node
        .and_then(|n| n.node_with_type(smithay::backend::drm::NodeType::Render).and_then(Result::ok))
        .or(primary_node);

    let dmabuf_formats = renderer.dmabuf_formats();
    if let Some(node) = render_node {
        match DmabufFeedbackBuilder::new(node.dev_id(), dmabuf_formats.clone()).build() {
            Ok(feedback) => {
                let global = state
                    .dmabuf_state
                    .create_global_with_default_feedback::<Aero7DwmState>(
                        &state.display_handle,
                        &feedback,
                    );
                state.dmabuf_global = Some(global);
                info!(?node, "Advertised zwp_linux_dmabuf_v1 with default DMA-BUF feedback");
            }
            Err(err) => {
                warn!(?err, "DmabufFeedbackBuilder failed; falling back to v3 global");
                let global = state
                    .dmabuf_state
                    .create_global::<Aero7DwmState>(&state.display_handle, dmabuf_formats.clone());
                state.dmabuf_global = Some(global);
            }
        }
    } else {
        let global = state
            .dmabuf_state
            .create_global::<Aero7DwmState>(&state.display_handle, dmabuf_formats.clone());
        state.dmabuf_global = Some(global);
    }

    let syncobj_enabled = state.init_drm_syncobj(drm_fd.clone());
    info!(syncobj_enabled, "NVIDIA Explicit Sync initialization complete");

    let shaders = AeroShaders::compile(&mut renderer)
        .context("failed to compile Aero7 PoC-1 GLES shaders on DRM/GBM")?;
    info!("Compiled Aero7 PoC-1 GLES shaders on bare-metal GPU");

    let mut renderer_formats: Vec<DrmFormat> = dmabuf_formats.into_iter().collect();
    for code in [DrmFourcc::Xrgb8888, DrmFourcc::Argb8888] {
        let fallback = DrmFormat {
            code,
            modifier: DrmModifier::Invalid,
        };
        if !renderer_formats.contains(&fallback) {
            renderer_formats.push(fallback);
        }
    }

    let res_handles = drm
        .resource_handles()
        .context("failed to query DRM resource handles")?;
    let mut surfaces: HashMap<crtc::Handle, KmsSurface> = HashMap::new();
    let mut used_crtcs: Vec<crtc::Handle> = Vec::new();
    let mut output_x_offset = 0i32;

    for conn_handle in res_handles.connectors() {
        let conn_info = match drm.get_connector(*conn_handle, true) {
            Ok(info) => info,
            Err(_) => continue,
        };
        if conn_info.state() != ConnectorState::Connected {
            continue;
        }
        let conn_name = format!("{:?}-{}", conn_info.interface(), conn_info.interface_id());
        let drm_mode = conn_info
            .modes()
            .iter()
            .find(|m| m.mode_type().contains(smithay::reexports::drm::control::ModeTypeFlags::PREFERRED))
            .or_else(|| conn_info.modes().first())
            .copied();
        let Some(drm_mode) = drm_mode else {
            warn!(connector = %conn_name, "Connected output has no DRM modes");
            continue;
        };

        let mut chosen_crtc: Option<crtc::Handle> = None;
        if let Some(enc_handle) = conn_info.current_encoder() {
            if let Ok(enc) = drm.get_encoder(enc_handle) {
                if let Some(c) = enc.crtc() {
                    if !used_crtcs.contains(&c) {
                        chosen_crtc = Some(c);
                    }
                }
            }
        }
        if chosen_crtc.is_none() {
            'enc_loop: for enc_handle in conn_info.encoders() {
                if let Ok(enc) = drm.get_encoder(*enc_handle) {
                    for c in res_handles.filter_crtcs(enc.possible_crtcs()) {
                        if !used_crtcs.contains(&c) {
                            chosen_crtc = Some(c);
                            break 'enc_loop;
                        }
                    }
                }
            }
        }
        let Some(crtc_handle) = chosen_crtc else {
            warn!(connector = %conn_name, "No free CRTC available for connector");
            continue;
        };
        used_crtcs.push(crtc_handle);

        let (mw, mh) = drm_mode.size();
        let refresh_mhz = compute_refresh_mhz(&drm_mode);
        let out_mode = OutputMode {
            size: Size::from((mw as i32, mh as i32)),
            refresh: refresh_mhz,
        };
        let phys = conn_info.size().unwrap_or((0, 0));
        let output = Output::new(
            conn_name.clone(),
            PhysicalProperties {
                size: (phys.0 as i32, phys.1 as i32).into(),
                subpixel: Subpixel::Unknown,
                make: "Aero7 DWM".into(),
                model: conn_name.clone(),
            },
        );
        let global_id = output.create_global::<Aero7DwmState>(&state.display_handle);
        output.change_current_state(
            Some(out_mode),
            Some(Transform::Normal),
            Some(smithay::output::Scale::Integer(1)),
            Some((output_x_offset, 0).into()),
        );
        output.set_preferred(out_mode);
        state.space.map_output(&output, (output_x_offset, 0));
        output_x_offset += mw as i32;

        let drm_surface = drm
            .create_surface(crtc_handle, drm_mode, &[*conn_handle])
            .with_context(|| format!("failed to create DrmSurface on {conn_name}"))?;

        let allocator = GbmAllocator::new(
            gbm.clone(),
            GbmBufferFlags::RENDERING | GbmBufferFlags::SCANOUT,
        );
        let exporter = GbmFramebufferExporter::new(gbm.clone(), None);

        let drm_comp = DrmCompositor::new(
            OutputModeSource::Auto(output.clone()),
            drm_surface,
            None,
            allocator,
            exporter,
            [DrmFourcc::Xrgb8888, DrmFourcc::Argb8888],
            renderer_formats.clone(),
            Size::from((64, 64)),
            Some(gbm.clone()),
        )
        .map_err(|e| anyhow::anyhow!("DrmCompositor::new failed on {conn_name}: {e:?}"))?;

        info!(
            connector = %conn_name,
            width = mw,
            height = mh,
            refresh_hz = (refresh_mhz as f64 / 1000.0),
            "Configured bare-metal DRM/KMS output at Scale 1.0"
        );

        surfaces.insert(
            crtc_handle,
            KmsSurface {
                connector: *conn_handle,
                name: conn_name,
                phys_mm: (phys.0 as i32, phys.1 as i32),
                modes: conn_info.modes().to_vec(),
                current_mode: drm_mode,
                output,
                global_id,
                compositor: drm_comp,
                enabled: true,
                dpms_off: false,
                pending_vblank: false,
            },
        );
    }

    if surfaces.is_empty() {
        bail!("No connected DRM outputs could be initialized");
    }

    let initial_rt = KmsRuntime {
        drm,
        gbm,
        renderer_formats,
        renderer,
        shaders,
        blur_pipeline: AeroBlurPipeline::new(),
        title_cache: TitleTextCache::new(),
        shell_caches: ShellRenderCaches::new(),
        wallpaper_cache: WallpaperCache::new(),
        desktop_icons_cache: DesktopIconsCache::new(),
        cursor_cache: CursorRenderCache::new(
            &state.shell.settings.cursor_theme,
            state.shell.settings.cursor_size,
        ),
        skin_cache: AeroSkinCache::new(),
        surfaces,
        crtc_order: used_crtcs,
        active: true,
        drag_stress_start: None,
        drag_stress_origins: Vec::new(),
        drag_stress_frames: 0,
    };
    sync_output_mgmt_heads(&initial_rt, &mut state);
    let runtime = Rc::new(RefCell::new(initial_rt));

    let mut libinput_ctx = Libinput::new_with_udev(LibinputSessionInterface::from(session.clone()));
    libinput_ctx
        .udev_assign_seat(&seat_name)
        .map_err(|()| anyhow::anyhow!("libinput failed to assign seat {seat_name}"))?;
    let libinput_backend = LibinputInputBackend::new(libinput_ctx.clone());
    let tracked_devices: Rc<RefCell<Vec<LibinputDevice>>> = Rc::new(RefCell::new(Vec::new()));
    let tracked_for_input = tracked_devices.clone();

    event_loop
        .handle()
        .insert_source(libinput_backend, move |event, _, state| {
            match &event {
                smithay::backend::input::InputEvent::DeviceAdded { device } => {
                    let mut dev = device.clone();
                    apply_libinput_device_config(&mut dev, &state.shell.settings);
                    tracked_for_input.borrow_mut().push(dev);
                }
                smithay::backend::input::InputEvent::DeviceRemoved { device } => {
                    tracked_for_input.borrow_mut().retain(|d| d != device);
                }
                _ => {}
            }
            process_input_event(state, event);
        })
        .map_err(|e| anyhow::anyhow!("failed to insert LibinputInputBackend: {e}"))?;

    let udev_backend = UdevBackend::new(&seat_name).context("UdevBackend::new failed")?;
    let rt_udev = runtime.clone();
    event_loop
        .handle()
        .insert_source(udev_backend, move |event, _, state| match event {
            UdevEvent::Changed { device_id } => {
                info!(?device_id, "Udev DRM hotplug event received; rescanning DRM connectors dynamically");
                let mut rt = rt_udev.borrow_mut();
                if rt.active {
                    rescan_drm_connectors(&mut rt, state);
                }
            }
            _ => {}
        })
        .map_err(|e| anyhow::anyhow!("failed to insert UdevBackend: {e}"))?;

    let rt_session = runtime.clone();
    let mut libinput_session = libinput_ctx;
    event_loop
        .handle()
        .insert_source(session_notifier, move |event, _, state| match event {
            SessionEvent::PauseSession => {
                info!("LibSeat PauseSession (VT switch away)");
                libinput_session.suspend();
                let mut rt = rt_session.borrow_mut();
                rt.active = false;
                rt.drm.pause();
            }
            SessionEvent::ActivateSession => {
                info!("LibSeat ActivateSession (VT switch back)");
                let _ = libinput_session.resume();
                let mut rt = rt_session.borrow_mut();
                if let Err(err) = rt.drm.activate(true) {
                    warn!(?err, "DRM reactivate failed");
                }
                for surf in rt.surfaces.values_mut() {
                    surf.compositor.reset_buffers();
                    surf.pending_vblank = false;
                }
                rt.active = true;
                state.damage.force_warmup(4);
            }
        })
        .map_err(|e| anyhow::anyhow!("failed to insert LibSeatSessionNotifier: {e}"))?;

    let rt_drm = runtime.clone();
    event_loop
        .handle()
        .insert_source(drm_notifier, move |event, _meta, state| match event {
            DrmEvent::VBlank(crtc) => {
                let mut rt = rt_drm.borrow_mut();
                if let Some(surf) = rt.surfaces.get_mut(&crtc) {
                    if let Err(err) = surf.compositor.frame_submitted() {
                        warn!(?err, "DrmCompositor::frame_submitted error");
                    }
                    surf.pending_vblank = false;
                }
                render_all_kms_outputs(&mut rt, state);
            }
            DrmEvent::Error(err) => {
                error!(?err, "DRM device event error");
            }
        })
        .map_err(|e| anyhow::anyhow!("failed to insert DrmDeviceNotifier: {e}"))?;

    let rt_tick = runtime.clone();
    let tracked_for_tick = tracked_devices.clone();
    event_loop
        .handle()
        .insert_source(Timer::from_duration(Duration::from_millis(16)), move |_, _, state| {
            if state.input_config_dirty {
                state.input_config_dirty = false;
                for dev in tracked_for_tick.borrow_mut().iter_mut() {
                    apply_libinput_device_config(dev, &state.shell.settings);
                }
            }
            let mut rt = rt_tick.borrow_mut();
            render_all_kms_outputs(&mut rt, state);
            TimeoutAction::ToDuration(Duration::from_millis(16))
        })
        .map_err(|e| anyhow::anyhow!("failed to insert KMS render timer: {e}"))?;

    // Queue requested clients and start XWayland (launches queued clients once DISPLAY=:N is ready)
    state.queue_spawn_commands(&cfg.spawn_cmds);
    init_xwayland(&mut state, &event_loop.handle());

    // Optional automated Beta visual proof hooks
    if let Some(ms) = cfg.open_start_menu_after_ms {
        let demo_q = cfg.demo_search.clone();
        event_loop
            .handle()
            .insert_source(Timer::from_duration(Duration::from_millis(ms)), move |_, _, state| {
                state.shell.start_menu.open_menu();
                if let Some(ref q) = demo_q {
                    state.shell.start_menu.search_query = q.clone();
                }
                state.mark_dirty();
                info!(search = ?demo_q, "CLI proof hook: opened 2-column Glass Start Menu on bare-metal KMS");
                TimeoutAction::Drop
            })
            .map_err(|e| anyhow::anyhow!("failed to insert KMS start-menu timer: {e}"))?;
    }
    if let Some((ref name, ms)) = cfg.open_flyout_after_ms {
        if let Some(fl) = ActiveFlyout::from_name(name) {
            event_loop
                .handle()
                .insert_source(Timer::from_duration(Duration::from_millis(ms)), move |_, _, state| {
                    state.shell.flyout.toggle(fl);
                    state.mark_dirty();
                    info!(flyout = ?fl, "CLI proof hook: opened System Tray Frosted Glass Flyout");
                    TimeoutAction::Drop
                })
                .map_err(|e| anyhow::anyhow!("failed to insert KMS flyout timer: {e}"))?;
        }
    }
    if let Some(ms) = cfg.open_alttab_after_ms {
        event_loop
            .handle()
            .insert_source(Timer::from_duration(Duration::from_millis(ms)), |_, _, state| {
                let wins: Vec<_> = state
                    .space
                    .elements()
                    .rev()
                    .filter_map(|w| Some((Aero7DwmState::window_key(w)?, state.window_title(w))))
                    .collect();
                state.shell.alttab.open(wins, false);
                state.mark_dirty();
                info!("CLI proof hook: opened 2D Glass Alt+Tab Switcher");
                TimeoutAction::Drop
            })
            .map_err(|e| anyhow::anyhow!("failed to insert KMS alttab timer: {e}"))?;
    }
    if let Some(ms) = cfg.open_winp_after_ms {
        event_loop
            .handle()
            .insert_source(Timer::from_duration(Duration::from_millis(ms)), |_, _, state| {
                state.shell.winp.open_or_cycle();
                state.mark_dirty();
                info!("CLI proof hook: opened 1:1 Win+P Projection Switcher");
                TimeoutAction::Drop
            })
            .map_err(|e| anyhow::anyhow!("failed to insert KMS winp timer: {e}"))?;
    }
    if let Some(ms) = cfg.demo_notify_after_ms {
        event_loop
            .handle()
            .insert_source(Timer::from_duration(Duration::from_millis(ms)), |_, _, state| {
                state.shell.dbus_bridge.push_notification(
                    "Aero7 DWM",
                    "Aero7 Glass Beta Ready",
                    "Superbar, SNI Tray, Flyouts & Win7 LogonUI active on GTX 750 Ti",
                    9000,
                );
                state.mark_dirty();
                info!("CLI proof hook: pushed Balloon Notification Toast");
                TimeoutAction::Drop
            })
            .map_err(|e| anyhow::anyhow!("failed to insert KMS notify timer: {e}"))?;
    }
    if let Some(ms) = cfg.demo_peek_after_ms {
        event_loop
            .handle()
            .insert_source(Timer::from_duration(Duration::from_millis(ms)), |_, _, state| {
                let groups = state.compute_superbar_groups();
                if let Some(g) = groups.iter().find(|g| g.is_running()) {
                    state.shell.superbar.hovered_group_id = Some(g.group_id.clone());
                }
                state.mark_dirty();
                info!("CLI proof hook: opened Multi-Window Aero Peek Thumbnail Bar");
                TimeoutAction::Drop
            })
            .map_err(|e| anyhow::anyhow!("failed to insert KMS peek timer: {e}"))?;
    }
    if let Some(ms) = cfg.demo_lock_after_ms {
        event_loop
            .handle()
            .insert_source(Timer::from_duration(Duration::from_millis(ms)), |_, _, state| {
                state.trigger_lock_screen(Some(3200));
                info!("CLI proof hook: launched aero7-dwm-lock (ext-session-lock-v1)");
                TimeoutAction::Drop
            })
            .map_err(|e| anyhow::anyhow!("failed to insert KMS lock timer: {e}"))?;
    }
    if let Some(ms) = cfg.demo_fullscreen_after_ms {
        event_loop
            .handle()
            .insert_source(Timer::from_duration(Duration::from_millis(ms)), |_, _, state| {
                if let Some(top) = state.space.elements().last().cloned() {
                    state.set_window_fullscreen(&top, true);
                    info!("CLI proof hook: enabled True Fullscreen Direct Scanout on top window");
                }
                TimeoutAction::Drop
            })
            .map_err(|e| anyhow::anyhow!("failed to insert KMS demo-fullscreen timer: {e}"))?;
    }
    if let Some(ms) = cfg.demo_unfocus_after_ms {
        event_loop
            .handle()
            .insert_source(Timer::from_duration(Duration::from_millis(ms)), |_, _, state| {
                if let Some(kbd) = state.seat.get_keyboard() {
                    kbd.set_focus(state, None, smithay::utils::SERIAL_COUNTER.next_serial());
                }
                state.mark_dirty();
                info!("CLI proof hook: unfocused top window (Win7 Backdrop glass calibration state)");
                TimeoutAction::Drop
            })
            .map_err(|e| anyhow::anyhow!("failed to insert KMS demo-unfocus timer: {e}"))?;
    }
    if let Some(ms) = cfg.demo_drag_stress_after_ms {
        let rt_stress = runtime.clone();
        event_loop
            .handle()
            .insert_source(Timer::from_duration(Duration::from_millis(ms)), move |_, _, state| {
                let mut rt = rt_stress.borrow_mut();
                rt.drag_stress_origins = state
                    .space
                    .elements()
                    .filter_map(|w| {
                        let k = Aero7DwmState::window_key(w)?;
                        let loc = state.space.element_location(w)?;
                        Some((k, loc))
                    })
                    .collect();
                rt.drag_stress_start = Some(std::time::Instant::now());
                rt.drag_stress_frames = 0;
                state.mark_dirty();
                info!(
                    windows = rt.drag_stress_origins.len(),
                    "CLI proof hook: started simultaneous multi-window 74.6Hz full-FBO glass drag stress"
                );
                TimeoutAction::Drop
            })
            .map_err(|e| anyhow::anyhow!("failed to insert KMS demo-drag-stress timer: {e}"))?;
    }
    if let Some(ms) = cfg.open_flip3d_after_ms {
        event_loop
            .handle()
            .insert_source(Timer::from_duration(Duration::from_millis(ms)), |_, _, state| {
                state.toggle_flip3d();
                TimeoutAction::Drop
            })
            .map_err(|e| anyhow::anyhow!("failed to insert KMS flip3d timer: {e}"))?;
    }
    if let Some(ms) = cfg.demo_maximize_after_ms {
        event_loop
            .handle()
            .insert_source(Timer::from_duration(Duration::from_millis(ms)), |_, _, state| {
                if let Some(top) = state.space.elements().last().cloned() {
                    state.toggle_maximize_window(&top);
                }
                TimeoutAction::Drop
            })
            .map_err(|e| anyhow::anyhow!("failed to insert KMS demo-maximize timer: {e}"))?;
    }
    if let Some(ms) = cfg.demo_snap_left_after_ms {
        event_loop
            .handle()
            .insert_source(Timer::from_duration(Duration::from_millis(ms)), |_, _, state| {
                if let Some(top) = state.space.elements().last().cloned() {
                    state.snap_window(&top, AeroSnapZone::LeftHalf);
                }
                TimeoutAction::Drop
            })
            .map_err(|e| anyhow::anyhow!("failed to insert KMS demo-snap timer: {e}"))?;
    }

    event_loop
        .handle()
        .insert_source(Timer::from_duration(Duration::from_millis(1200)), |_, _, state| {
            state.flush_pending_spawns();
            state.launch_session_autostarts_once();
            TimeoutAction::Drop
        })
        .map_err(|e| anyhow::anyhow!("failed to insert KMS spawn fallback timer: {e}"))?;

    if let Some(ms) = cfg.exit_after_ms {
        let rt_exit = runtime.clone();
        event_loop
            .handle()
            .insert_source(Timer::from_duration(Duration::from_millis(ms)), move |_, _, state| {
                let rt = rt_exit.borrow();
                let stress_fps = rt
                    .drag_stress_start
                    .map(|t0| {
                        let secs = t0.elapsed().as_secs_f64().max(0.001);
                        rt.drag_stress_frames as f64 / secs
                    })
                    .unwrap_or(0.0);
                info!(
                    frames = state.frame_count,
                    rendered = state.damage.rendered_frames,
                    idle_skipped = state.damage.skipped_idle_frames,
                    direct_scanout_frames = state.direct_scanout_frames,
                    drag_stress_frames = rt.drag_stress_frames,
                    drag_stress_fps = format!("{:.2}", stress_fps),
                    "exit-after-ms reached; shutting down bare-metal Aero7 DWM v1.0.0 GA cleanly"
                );
                state.loop_signal.stop();
                TimeoutAction::Drop
            })
            .map_err(|e| anyhow::anyhow!("failed to insert KMS exit timer: {e}"))?;
    }

    {
        let mut rt = runtime.borrow_mut();
        render_all_kms_outputs(&mut rt, &mut state);
    }

    let rt_idle = runtime.clone();
    event_loop
        .run(Some(Duration::from_millis(16)), &mut state, move |state| {
            // Wake KMS rendering immediately on client surface commits (e.g. 75Hz live video/animation
            // inside Aero Peek or Alt+Tab) whenever an enabled output is not waiting on VBlank!
            if state.should_render_frame() {
                let mut rt = rt_idle.borrow_mut();
                let any_ready = rt.active
                    && rt
                        .surfaces
                        .values()
                        .any(|s| s.enabled && !s.dpms_off && !s.pending_vblank);
                if any_ready {
                    render_all_kms_outputs(&mut rt, state);
                }
            }
            state.flush_clients();
        })
        .context("KMS event loop terminated with error")?;

    state.cleanup_children();
    info!(
        frames = state.frame_count,
        rendered = state.damage.rendered_frames,
        idle_skipped = state.damage.skipped_idle_frames,
        direct_scanout_frames = state.direct_scanout_frames,
        "Aero7 DWM v1.0.0 GA Bare-Metal DRM/KMS exited cleanly"
    );
    Ok(())
}

fn render_all_kms_outputs(rt: &mut KmsRuntime, state: &mut Aero7DwmState) {
    if !rt.active {
        return;
    }
    if let Some(t0) = rt.drag_stress_start {
        let elapsed = t0.elapsed().as_secs_f64();
        let out = state.primary_output_size();
        for (idx, (key, origin)) in rt.drag_stress_origins.iter().enumerate() {
            if let Some(win) = state.find_window_by_key(key) {
                let phase = idx as f64 * 1.15;
                let dx = (56.0 * (elapsed * 2.4 + phase).sin()).round() as i32;
                let dy = (34.0 * (elapsed * 1.8 + phase).cos()).round() as i32;
                let nx = (origin.x + dx).clamp(24, (out.w - 320).max(24));
                let ny = (origin.y + dy).clamp(44, (out.h - 240).max(44));
                let target = smithay::utils::Point::from((nx, ny));
                state.space.map_element(win.clone(), target, false);
                if let Some(x11) = win.x11_surface() {
                    let _ = x11.configure(smithay::utils::Rectangle::new(target, x11.geometry().size));
                }
            }
        }
        state.mark_dirty();
    }
    state.tick_animations();
    apply_kms_projection_if_dirty(rt, state);
    apply_pending_output_configs(rt, state);
    if sync_dpms_state(rt, state) {
        // Displays are asleep in DPMS Off — skip all GPU rendering & pageflips until user input wakes them!
        state.damage.mark_idle_skipped();
        return;
    }

    if state.wallpaper_next_requested {
        state.wallpaper_next_requested = false;
        if rt.wallpaper_cache.advance_next() {
            state.mark_dirty();
        }
    }
    if rt
        .wallpaper_cache
        .tick_slideshow(state.shell.settings.slideshow_interval_secs)
    {
        state.mark_dirty();
    }

    // Track A1: Event-driven idle GPU skip (skips blur FBO + DRM pageflip when scene is clean -> <2% idle GPU!)
    if !state.should_render_frame() {
        state.damage.mark_idle_skipped();
        return;
    }

    let mut any_output_rendered = false;
    let crtcs: Vec<crtc::Handle> = rt.crtc_order.clone();
    for crtc in crtcs {
        let should_render = rt
            .surfaces
            .get(&crtc)
            .map(|s| s.enabled && !s.dpms_off && !s.pending_vblank)
            .unwrap_or(false);
        if !should_render {
            continue;
        }

        let output = rt.surfaces[&crtc].output.clone();
        let (elements, direct_scanout) = build_frame_elements(
            state,
            &mut rt.renderer,
            &output,
            &rt.shaders,
            &mut rt.blur_pipeline,
            &mut rt.title_cache,
            &mut rt.shell_caches,
            &mut rt.wallpaper_cache,
            &mut rt.desktop_icons_cache,
            &mut rt.cursor_cache,
            &mut rt.skin_cache,
            true,
            true,
        );

        // Track C2: On-demand lossless GPU readback for xdg-desktop-portal-aero7 (zero cost when idle)
        if state.portal_ipc.has_pending_capture() {
            let out_size = state
                .space
                .output_geometry(&output)
                .map(|g| g.size)
                .unwrap_or_else(|| Size::from((2560, 1440)));
            let scale = output.current_scale().fractional_scale();
            match crate::render::capture::capture_elements_to_rgba(
                &mut rt.renderer,
                &elements,
                out_size,
                scale,
            ) {
                Ok((w, h, rgba)) => {
                    info!(width = w, height = h, "Fulfilled xdg-desktop-portal-aero7 GPU frame capture");
                    state.portal_ipc.complete_capture(w, h, &rgba);
                }
                Err(err) => {
                    warn!(?err, "Portal GPU frame capture failed");
                    state.portal_ipc.fail_capture(&format!("{err:#}"));
                }
            }
        }

        let KmsRuntime {
            renderer,
            surfaces,
            drag_stress_start,
            drag_stress_frames,
            ..
        } = rt;
        let surf = surfaces.get_mut(&crtc).expect("crtc present");

        // Track C3: Fullscreen Direct Scanout fast-path with automatic composited fallback
        let mut scanout_used = direct_scanout;
        let flags = if direct_scanout {
            FrameFlags::ALLOW_PRIMARY_PLANE_SCANOUT
        } else {
            FrameFlags::empty()
        };
        let render_res = surf
            .compositor
            .render_frame(renderer, &elements, [0.05, 0.14, 0.28, 1.0], flags)
            .or_else(|err| {
                if direct_scanout {
                    scanout_used = false;
                    warn!(?err, "Direct Scanout rejected by DRM atomic test; falling back to composited frame");
                    surf.compositor.render_frame(
                        renderer,
                        &elements,
                        [0.05, 0.14, 0.28, 1.0],
                        FrameFlags::empty(),
                    )
                } else {
                    Err(err)
                }
            });

        match render_res {
            Ok(res) => {
                any_output_rendered = true;
                if scanout_used {
                    state.direct_scanout_frames += 1;
                }
                if !res.is_empty {
                    match surf.compositor.queue_frame(()) {
                        Ok(()) => {
                            surf.pending_vblank = true;
                            state.frame_count += 1;
                            if drag_stress_start.is_some() {
                                *drag_stress_frames += 1;
                            }
                        }
                        Err(err) => {
                            warn!(?err, "DrmCompositor::queue_frame failed");
                        }
                    }
                }
            }
            Err(err) => {
                warn!(?err, "DrmCompositor::render_frame error");
            }
        }

        let elapsed = state.start_time.elapsed();
        for win in state.space.elements() {
            if state.is_window_minimized(win) {
                continue;
            }
            win.send_frame(
                &output,
                elapsed,
                Some(Duration::ZERO),
                |_, _| Some(output.clone()),
            );
        }
    }
    if any_output_rendered {
        state.damage.mark_rendered(current_clock_minute());
    }
    state.flush_clients();
}

/// Track H5: Publish current DRM heads & hardware modes to `zwlr_output_manager_v1`.
fn sync_output_mgmt_heads(rt: &KmsRuntime, state: &mut Aero7DwmState) {
    let mut heads = Vec::with_capacity(rt.crtc_order.len());
    for crtc in &rt.crtc_order {
        let Some(surf) = rt.surfaces.get(crtc) else {
            continue;
        };
        let loc = state
            .space
            .output_geometry(&surf.output)
            .map(|g| g.loc)
            .unwrap_or_default();
        let modes: Vec<OutputModeSnapshot> = surf
            .modes
            .iter()
            .map(|m| {
                let (w, h) = m.size();
                OutputModeSnapshot {
                    width: w as i32,
                    height: h as i32,
                    refresh_mhz: compute_refresh_mhz(m),
                    preferred: m.mode_type().contains(ModeTypeFlags::PREFERRED),
                    current: *m == surf.current_mode,
                }
            })
            .collect();
        heads.push(OutputHeadSnapshot {
            name: surf.name.clone(),
            description: format!("Aero7 DWM {}", surf.name),
            phys_w_mm: surf.phys_mm.0,
            phys_h_mm: surf.phys_mm.1,
            enabled: surf.enabled,
            x: loc.x,
            y: loc.y,
            modes,
        });
    }
    state.output_mgmt.sync_heads(&state.display_handle, heads);
}

/// Track H5: Dynamic DRM connector hotplug rescan (tears down unplugged CRTCs & initializes newly plugged displays).
fn rescan_drm_connectors(rt: &mut KmsRuntime, state: &mut Aero7DwmState) {
    let Ok(res_handles) = rt.drm.resource_handles() else {
        return;
    };
    let mut connected_conns: HashMap<connector::Handle, connector::Info> = HashMap::new();
    for &ch in res_handles.connectors() {
        if let Ok(info) = rt.drm.get_connector(ch, true) {
            if info.state() == ConnectorState::Connected && !info.modes().is_empty() {
                connected_conns.insert(ch, info);
            }
        }
    }

    let mut topology_changed = false;

    // 1. Remove unplugged monitors cleanly (keep at least 1 output if DRM glitches transiently)
    let to_remove: Vec<crtc::Handle> = rt
        .crtc_order
        .iter()
        .copied()
        .filter(|c| {
            rt.surfaces
                .get(c)
                .map(|s| !connected_conns.contains_key(&s.connector))
                .unwrap_or(false)
        })
        .collect();
    if !to_remove.is_empty() && rt.surfaces.len() > to_remove.len() {
        for crtc in to_remove {
            if let Some(mut surf) = rt.surfaces.remove(&crtc) {
                info!(connector = %surf.name, "DRM hotplug: tearing down disconnected output");
                let _ = surf.compositor.clear();
                rt.blur_pipeline.remove_output(&surf.name);
                state.space.unmap_output(&surf.output);
                state.display_handle.remove_global::<Aero7DwmState>(surf.global_id);
                topology_changed = true;
            }
            rt.crtc_order.retain(|&c| c != crtc);
        }
    }

    // 2. Initialize newly plugged monitors
    let existing_conns: Vec<connector::Handle> =
        rt.surfaces.values().map(|s| s.connector).collect();
    for (&conn_handle, conn_info) in &connected_conns {
        if existing_conns.contains(&conn_handle) {
            continue;
        }
        let conn_name = format!("{:?}-{}", conn_info.interface(), conn_info.interface_id());
        let Some(&drm_mode) = conn_info
            .modes()
            .iter()
            .find(|m| m.mode_type().contains(ModeTypeFlags::PREFERRED))
            .or_else(|| conn_info.modes().first())
        else {
            continue;
        };

        let mut chosen_crtc: Option<crtc::Handle> = None;
        'enc: for enc_h in conn_info.encoders() {
            if let Ok(enc) = rt.drm.get_encoder(*enc_h) {
                for c in res_handles.filter_crtcs(enc.possible_crtcs()) {
                    if !rt.surfaces.contains_key(&c) {
                        chosen_crtc = Some(c);
                        break 'enc;
                    }
                }
            }
        }
        let Some(crtc_handle) = chosen_crtc else {
            warn!(connector = %conn_name, "DRM hotplug: no free CRTC for newly connected monitor");
            continue;
        };

        let (mw, mh) = drm_mode.size();
        let refresh_mhz = compute_refresh_mhz(&drm_mode);
        let out_mode = OutputMode {
            size: Size::from((mw as i32, mh as i32)),
            refresh: refresh_mhz,
        };
        let phys = conn_info.size().unwrap_or((0, 0));
        let output = Output::new(
            conn_name.clone(),
            PhysicalProperties {
                size: (phys.0 as i32, phys.1 as i32).into(),
                subpixel: Subpixel::Unknown,
                make: "Aero7 DWM".into(),
                model: conn_name.clone(),
            },
        );
        let global_id = output.create_global::<Aero7DwmState>(&state.display_handle);
        output.change_current_state(
            Some(out_mode),
            Some(Transform::Normal),
            Some(smithay::output::Scale::Integer(1)),
            Some((0, 0).into()),
        );
        output.set_preferred(out_mode);

        let Ok(drm_surface) = rt.drm.create_surface(crtc_handle, drm_mode, &[conn_handle]) else {
            state.display_handle.remove_global::<Aero7DwmState>(global_id);
            continue;
        };
        let allocator = GbmAllocator::new(
            rt.gbm.clone(),
            GbmBufferFlags::RENDERING | GbmBufferFlags::SCANOUT,
        );
        let exporter = GbmFramebufferExporter::new(rt.gbm.clone(), None);
        let Ok(drm_comp) = DrmCompositor::new(
            OutputModeSource::Auto(output.clone()),
            drm_surface,
            None,
            allocator,
            exporter,
            [DrmFourcc::Xrgb8888, DrmFourcc::Argb8888],
            rt.renderer_formats.clone(),
            Size::from((64, 64)),
            Some(rt.gbm.clone()),
        ) else {
            state.display_handle.remove_global::<Aero7DwmState>(global_id);
            continue;
        };

        state.space.map_output(&output, (0, 0));
        rt.surfaces.insert(
            crtc_handle,
            KmsSurface {
                connector: conn_handle,
                name: conn_name.clone(),
                phys_mm: (phys.0 as i32, phys.1 as i32),
                modes: conn_info.modes().to_vec(),
                current_mode: drm_mode,
                output,
                global_id,
                compositor: drm_comp,
                enabled: true,
                dpms_off: false,
                pending_vblank: false,
            },
        );
        rt.crtc_order.push(crtc_handle);
        info!(connector = %conn_name, width = mw, height = mh, "DRM hotplug: initialized newly connected display");
        topology_changed = true;
    }

    if topology_changed {
        state.relayout_outputs();
        state.migrate_orphaned_windows_to_primary();
        sync_output_mgmt_heads(rt, state);
    }
    state.damage.force_warmup(4);
}

/// Track H5: Real CRTC enable/disable backing `Win+P` Projection Modes.
fn apply_kms_projection_if_dirty(rt: &mut KmsRuntime, state: &mut Aero7DwmState) {
    if !state.projection_dirty {
        return;
    }
    state.projection_dirty = false;
    if rt.crtc_order.len() < 2 {
        // Never black out the sole monitor on a single-display system
        return;
    }
    let mode = state.shell.winp.current_mode;
    for (idx, &crtc) in rt.crtc_order.iter().enumerate() {
        let want_enabled = match mode {
            ProjectionMode::ComputerOnly => idx == 0,
            ProjectionMode::ProjectorOnly => idx == 1,
            ProjectionMode::Duplicate | ProjectionMode::Extend => true,
        };
        if let Some(surf) = rt.surfaces.get_mut(&crtc) {
            if surf.enabled != want_enabled {
                surf.enabled = want_enabled;
                if want_enabled {
                    let _ = set_connector_dpms(&rt.drm, surf.connector, true);
                    surf.compositor.reset_buffers();
                    surf.pending_vblank = false;
                    state.space.map_output(&surf.output, (0, 0));
                } else {
                    let _ = surf.compositor.clear();
                    let _ = set_connector_dpms(&rt.drm, surf.connector, false);
                    state.space.unmap_output(&surf.output);
                }
            }
        }
    }
    if mode == ProjectionMode::Duplicate {
        for &crtc in &rt.crtc_order {
            if let Some(surf) = rt.surfaces.get(&crtc) {
                if surf.enabled {
                    surf.output.change_current_state(None, None, None, Some((0, 0).into()));
                    state.space.map_output(&surf.output, (0, 0));
                }
            }
        }
    } else {
        state.relayout_outputs();
    }
    state.migrate_orphaned_windows_to_primary();
    sync_output_mgmt_heads(rt, state);
    state.damage.force_warmup(4);
}

/// Track H5: Execute queued `zwlr_output_manager_v1` mode / position / enable requests on DRM/KMS.
fn apply_pending_output_configs(rt: &mut KmsRuntime, state: &mut Aero7DwmState) {
    let pending = state.output_mgmt.take_pending_configs();
    if pending.is_empty() {
        return;
    }
    for req in pending {
        let mut ok = true;
        // Validate all requested heads & modes first
        let mut resolved: Vec<(crtc::Handle, bool, Option<DrmMode>, Option<(i32, i32)>)> = Vec::new();
        for ch in &req.changes {
            let Some((&crtc, surf)) = rt.surfaces.iter().find(|(_, s)| s.name == ch.head_name) else {
                ok = false;
                break;
            };
            let target_mode = if let Some(req_m) = ch.mode {
                let tuples: Vec<(i32, i32, i32)> = surf
                    .modes
                    .iter()
                    .map(|m| {
                        let (w, h) = m.size();
                        (w as i32, h as i32, compute_refresh_mhz(m))
                    })
                    .collect();
                match match_mode_index(&tuples, req_m) {
                    Some(idx) => Some(surf.modes[idx]),
                    None => {
                        ok = false;
                        break;
                    }
                }
            } else {
                None
            };
            resolved.push((crtc, ch.enabled, target_mode, ch.position));
        }

        if !ok {
            req.resource.failed();
            continue;
        }
        if req.test_only {
            req.resource.succeeded();
            continue;
        }

        for (crtc, want_enabled, maybe_mode, maybe_pos) in resolved {
            let enabled_count = rt.surfaces.values().filter(|s| s.enabled).count();
            if let Some(surf) = rt.surfaces.get_mut(&crtc) {
                if want_enabled {
                    if !surf.enabled {
                        surf.enabled = true;
                        let _ = set_connector_dpms(&rt.drm, surf.connector, true);
                        surf.compositor.reset_buffers();
                        surf.pending_vblank = false;
                    }
                    if let Some(drm_mode) = maybe_mode {
                        if drm_mode != surf.current_mode {
                            match surf.compositor.use_mode(drm_mode) {
                                Ok(()) => {
                                    surf.current_mode = drm_mode;
                                    let (mw, mh) = drm_mode.size();
                                    let om = OutputMode {
                                        size: Size::from((mw as i32, mh as i32)),
                                        refresh: compute_refresh_mhz(&drm_mode),
                                    };
                                    surf.output.change_current_state(Some(om), None, None, None);
                                    info!(connector = %surf.name, width = mw, height = mh, "Switched DRM mode via wlr-output-management");
                                }
                                Err(err) => {
                                    warn!(?err, connector = %surf.name, "DRM use_mode failed");
                                    ok = false;
                                }
                            }
                        }
                    }
                    if let Some((px, py)) = maybe_pos {
                        surf.output.change_current_state(None, None, None, Some((px, py).into()));
                        state.space.map_output(&surf.output, (px, py));
                    } else {
                        let cur = state.space.output_geometry(&surf.output).map(|g| g.loc).unwrap_or_default();
                        state.space.map_output(&surf.output, cur);
                    }
                } else if enabled_count > 1 {
                    surf.enabled = false;
                    let _ = surf.compositor.clear();
                    let _ = set_connector_dpms(&rt.drm, surf.connector, false);
                    state.space.unmap_output(&surf.output);
                }
            }
        }

        if ok {
            req.resource.succeeded();
            state.migrate_orphaned_windows_to_primary();
            sync_output_mgmt_heads(rt, state);
            state.damage.force_warmup(4);
        } else {
            req.resource.failed();
        }
    }
}

/// Track H5: Hardware DPMS idle sleep / instant input wake-up. Returns `true` while displays are powered off.
fn sync_dpms_state(rt: &mut KmsRuntime, state: &mut Aero7DwmState) -> bool {
    let idle_secs = state.shell.settings.dpms_idle_secs;
    if idle_secs > 0 && !state.dpms_asleep && state.last_activity.elapsed().as_secs() >= idle_secs {
        state.dpms_asleep = true;
        info!(idle_secs, "Entering hardware DRM DPMS Off sleep after idle timeout");
        for surf in rt.surfaces.values_mut() {
            if surf.enabled && !surf.dpms_off {
                let _ = surf.compositor.clear();
                let _ = set_connector_dpms(&rt.drm, surf.connector, false);
                surf.dpms_off = true;
                surf.pending_vblank = false;
            }
        }
        return true;
    }

    if !state.dpms_asleep {
        let mut woke_any = false;
        for surf in rt.surfaces.values_mut() {
            if surf.dpms_off {
                let _ = set_connector_dpms(&rt.drm, surf.connector, true);
                surf.compositor.reset_buffers();
                surf.dpms_off = false;
                surf.pending_vblank = false;
                woke_any = true;
            }
        }
        if woke_any {
            info!("Woke bare-metal DRM displays from DPMS sleep on user input");
            state.damage.force_warmup(4);
        }
    }
    state.dpms_asleep
}

fn set_connector_dpms(drm: &DrmDevice, conn: connector::Handle, on: bool) -> Result<()> {
    let props = drm.get_properties(conn)?;
    for (&prop_h, _) in props.iter() {
        if let Ok(pinfo) = drm.get_property(prop_h) {
            if pinfo.name().to_string_lossy() == "DPMS" {
                let val = if on { 0u64 } else { 3u64 }; // DRM_MODE_DPMS_ON = 0, OFF = 3
                drm.set_property(conn, prop_h, val)?;
                break;
            }
        }
    }
    Ok(())
}

fn apply_libinput_device_config(
    dev: &mut LibinputDevice,
    settings: &crate::shell::settings::AeroSettings,
) {
    if dev.config_accel_is_available() {
        let _ = dev.config_accel_set_speed(settings.mouse_speed);
        let profile = if settings.mouse_flat_accel {
            AccelProfile::Flat
        } else {
            AccelProfile::Adaptive
        };
        let _ = dev.config_accel_set_profile(profile);
    }
    if dev.config_left_handed_is_available() {
        let _ = dev.config_left_handed_set(settings.mouse_left_handed);
    }
    if dev.config_scroll_has_natural_scroll() {
        let _ = dev.config_scroll_set_natural_scroll_enabled(settings.natural_scroll);
    }
    if dev.config_tap_finger_count() > 0 {
        let _ = dev.config_tap_set_enabled(settings.touchpad_tap_to_click);
    }
}

fn compute_refresh_mhz(mode: &smithay::reexports::drm::control::Mode) -> i32 {
    let clock = mode.clock() as u64 * 1_000_000;
    let htotal = mode.hsync().2.max(1) as u64;
    let vtotal = mode.vsync().2.max(1) as u64;
    let hz_milli = clock / (htotal * vtotal);
    if hz_milli > 10_000 {
        hz_milli as i32
    } else {
        (mode.vrefresh().max(60) as i32) * 1000
    }
}
