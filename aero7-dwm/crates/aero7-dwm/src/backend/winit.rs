//! Nested Winit backend for rapid development and visual verification inside GNOME Wayland.

use std::{cell::RefCell, rc::Rc, time::Duration};

use anyhow::{Context, Result};
use smithay::{
    backend::{
        renderer::{
            damage::OutputDamageTracker,
            gles::GlesRenderer,
            ImportDma, ImportEgl,
        },
        winit::{self, WinitEvent},
    },
    output::{Mode as OutputMode, Output, PhysicalProperties, Subpixel},
    reexports::{
        calloop::{
            EventLoop,
            timer::{TimeoutAction, Timer},
        },
        wayland_server::Display,
        winit::{dpi::LogicalSize, window::WindowAttributes},
    },
    utils::Transform,
};
use tracing::{info, warn};

use crate::{
    config::LaunchConfig,
    input::process_input_event,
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
        superbar::current_clock_minute,
    },
    state::Aero7DwmState,
    xwayland::init_xwayland,
};

pub fn run(cfg: LaunchConfig) -> Result<()> {
    info!(
        width = cfg.nested_width,
        height = cfg.nested_height,
        "Starting Aero7 DWM PoC-1 (Nested Winit + Multi-Pass FBO Glass + aero_dwm_v1 + XWayland)"
    );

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

    let attrs = WindowAttributes::default()
        .with_title("Aero7 DWM — v1.0.0 GA (Win7 SP1 Calibrated FBO Glass + Portal + Direct Scanout + XWayland)")
        .with_inner_size(LogicalSize::new(
            cfg.nested_width as f64,
            cfg.nested_height as f64,
        ));

    let (mut backend, winit_evt_loop) = winit::init_from_attributes::<GlesRenderer>(attrs)
        .map_err(|e| anyhow::anyhow!("failed to initialize Winit GLES backend: {e:?}"))?;

    if let Err(err) = backend.renderer().bind_wl_display(&state.display_handle) {
        warn!(?err, "Optional EGL bind_wl_display skipped on nested Winit");
    }
    let dmabuf_formats = backend.renderer().dmabuf_formats();
    let dmabuf_global = state
        .dmabuf_state
        .create_global::<Aero7DwmState>(&state.display_handle, dmabuf_formats);
    state.dmabuf_global = Some(dmabuf_global);

    let shaders = AeroShaders::compile(backend.renderer())
        .context("failed to compile Aero7 PoC-1 GLES shaders")?;
    info!("Compiled Aero7 PoC-1 GLES shaders (wallpaper, blur_down, blur_up, aero_glass_frame, aero_taskbar, cursor)");

    let size = backend.window_size();
    let mode = OutputMode {
        size,
        refresh: 60_000,
    };
    let output = Output::new(
        "aero7-winit-0".to_string(),
        PhysicalProperties {
            size: (0, 0).into(),
            subpixel: Subpixel::Unknown,
            make: "Aero7 DWM".into(),
            model: "Nested Winit".into(),
        },
    );
    let _global = output.create_global::<Aero7DwmState>(&state.display_handle);
    output.change_current_state(
        Some(mode),
        Some(Transform::Flipped180),
        Some(smithay::output::Scale::Integer(1)),
        Some((0, 0).into()),
    );
    output.set_preferred(mode);
    state.space.map_output(&output, (0, 0));
    state.output_mgmt.sync_heads(
        &state.display_handle,
        vec![crate::protocols::output_mgmt::OutputHeadSnapshot {
            name: "aero7-winit-0".to_string(),
            description: "Aero7 DWM Nested Winit".to_string(),
            phys_w_mm: 0,
            phys_h_mm: 0,
            enabled: true,
            x: 0,
            y: 0,
            modes: vec![crate::protocols::output_mgmt::OutputModeSnapshot {
                width: size.w,
                height: size.h,
                refresh_mhz: 60_000,
                preferred: true,
                current: true,
            }],
        }],
    );

    let damage_tracker = OutputDamageTracker::from_output(&output);
    let blur_pipeline = AeroBlurPipeline::new();
    let title_cache = TitleTextCache::new();
    let shell_caches = ShellRenderCaches::new();
    let wallpaper_cache = WallpaperCache::new();
    let desktop_icons_cache = DesktopIconsCache::new();
    let cursor_cache = CursorRenderCache::new(
        &state.shell.settings.cursor_theme,
        state.shell.settings.cursor_size,
    );
    let skin_cache = AeroSkinCache::new();
    let render_ctx = Rc::new(RefCell::new((
        backend,
        damage_tracker,
        shaders,
        blur_pipeline,
        title_cache,
        shell_caches,
        wallpaper_cache,
        desktop_icons_cache,
        cursor_cache,
        skin_cache,
    )));

    // Queue requested CLI test clients and start XWayland (auto-flushes spawns once DISPLAY=:N is up)
    state.queue_spawn_commands(&cfg.spawn_cmds);
    init_xwayland(&mut state, &event_loop.handle());

    // Optional automated PoC-2/Beta visual proof hooks
    if let Some(ms) = cfg.open_start_menu_after_ms {
        event_loop
            .handle()
            .insert_source(Timer::from_duration(Duration::from_millis(ms)), |_, _, state| {
                state.shell.start_menu.open_menu();
                info!("CLI proof hook: opened 2-column Glass Start Menu");
                TimeoutAction::Drop
            })
            .map_err(|e| anyhow::anyhow!("failed to insert start-menu timer: {e}"))?;
    }
    if let Some(ms) = cfg.open_flip3d_after_ms {
        event_loop
            .handle()
            .insert_source(Timer::from_duration(Duration::from_millis(ms)), |_, _, state| {
                state.toggle_flip3d();
                TimeoutAction::Drop
            })
            .map_err(|e| anyhow::anyhow!("failed to insert flip3d timer: {e}"))?;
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
            .map_err(|e| anyhow::anyhow!("failed to insert demo-maximize timer: {e}"))?;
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
            .map_err(|e| anyhow::anyhow!("failed to insert demo-snap timer: {e}"))?;
    }

    // Fallback spawn timer in case XWayland takes >1.2s or is unavailable
    event_loop
        .handle()
        .insert_source(Timer::from_duration(Duration::from_millis(1200)), |_, _, state| {
            state.flush_pending_spawns();
            TimeoutAction::Drop
        })
        .map_err(|e| anyhow::anyhow!("failed to insert spawn fallback timer: {e}"))?;

    if let Some(ms) = cfg.exit_after_ms {
        event_loop
            .handle()
            .insert_source(Timer::from_duration(Duration::from_millis(ms)), |_, _, state| {
                info!(
                    frames = state.frame_count,
                    "exit-after-ms reached; shutting down nested Aero7 DWM PoC-1"
                );
                state.loop_signal.stop();
                TimeoutAction::Drop
            })
            .map_err(|e| anyhow::anyhow!("failed to insert exit timer: {e}"))?;
    }

    let output_for_events = output.clone();
    event_loop
        .handle()
        .insert_source(winit_evt_loop, move |event, _, state| match event {
            WinitEvent::Resized { size, .. } => {
                let new_mode = OutputMode {
                    size,
                    refresh: 60_000,
                };
                output_for_events.change_current_state(
                    Some(new_mode),
                    None,
                    Some(smithay::output::Scale::Integer(1)),
                    None,
                );
                output_for_events.set_preferred(new_mode);
            }
            WinitEvent::Input(input_ev) => {
                process_input_event(state, input_ev);
            }
            WinitEvent::CloseRequested => {
                info!("Winit host window closed; exiting Aero7 DWM");
                state.loop_signal.stop();
            }
            WinitEvent::Redraw | WinitEvent::Focus(_) => {}
        })
        .map_err(|e| anyhow::anyhow!("failed to insert WinitEventLoop: {e}"))?;

    let output_for_render = output.clone();
    let render_ctx_tick = render_ctx.clone();
    event_loop
        .handle()
        .insert_source(Timer::from_duration(Duration::from_millis(16)), move |_, _, state| {
            state.tick_animations();
            let mut ctx = render_ctx_tick.borrow_mut();
            let (
                backend,
                damage_tracker,
                shaders,
                blur_pipeline,
                title_cache,
                shell_caches,
                wallpaper_cache,
                desktop_icons_cache,
                cursor_cache,
                skin_cache,
            ) = &mut *ctx;

            if state.wallpaper_next_requested {
                state.wallpaper_next_requested = false;
                if wallpaper_cache.advance_next() {
                    state.mark_dirty();
                }
            }
            if wallpaper_cache.tick_slideshow(state.shell.settings.slideshow_interval_secs) {
                state.mark_dirty();
            }

            if !state.should_render_frame() {
                state.damage.mark_idle_skipped();
                return TimeoutAction::ToDuration(Duration::from_millis(16));
            }

            let (elements, _direct_scanout) = build_frame_elements(
                state,
                backend.renderer(),
                &output_for_render,
                shaders,
                blur_pipeline,
                title_cache,
                shell_caches,
                wallpaper_cache,
                desktop_icons_cache,
                cursor_cache,
                skin_cache,
                true,
                false,
            );

            if state.portal_ipc.has_pending_capture() {
                let out_size = state
                    .space
                    .output_geometry(&output_for_render)
                    .map(|g| g.size)
                    .unwrap_or_else(|| smithay::utils::Size::from((1600, 960)));
                let scale = output_for_render.current_scale().fractional_scale();
                match crate::render::capture::capture_elements_to_rgba(
                    backend.renderer(),
                    &elements,
                    out_size,
                    scale,
                ) {
                    Ok((w, h, rgba)) => state.portal_ipc.complete_capture(w, h, &rgba),
                    Err(err) => state.portal_ipc.fail_capture(&format!("{err:#}")),
                }
            }

            let _damage = {
                match backend.bind() {
                    Ok((renderer, mut fb)) => {
                        match damage_tracker.render_output(
                            renderer,
                            &mut fb,
                            0,
                            &elements,
                            [0.05, 0.14, 0.28, 1.0],
                        ) {
                            Ok(res) => {
                                if state.frame_count == 60 {
                                    info!(
                                        frame = state.frame_count,
                                        elements = elements.len(),
                                        damage_rects = res.damage.map(|d| d.len()).unwrap_or(0),
                                        "Winit PoC-1 frame rendered"
                                    );
                                }
                                res.damage.map(|d| d.to_vec())
                            }
                            Err(err) => {
                                warn!(?err, "Winit render_output error");
                                None
                            }
                        }
                    }
                    Err(err) => {
                        warn!(?err, "Winit bind error");
                        None
                    }
                }
            };

            if let Err(err) = backend.submit(None) {
                warn!(?err, "Winit submit error");
            }
            state.frame_count += 1;
            state.damage.mark_rendered(current_clock_minute());

            let elapsed = state.start_time.elapsed();
            for win in state.space.elements() {
                if state.is_window_minimized(win) {
                    continue;
                }
                win.send_frame(
                    &output_for_render,
                    elapsed,
                    Some(Duration::ZERO),
                    |_, _| Some(output_for_render.clone()),
                );
            }
            state.flush_clients();

            TimeoutAction::ToDuration(Duration::from_millis(16))
        })
        .map_err(|e| anyhow::anyhow!("failed to insert Winit 60Hz render timer: {e}"))?;

    event_loop
        .run(Some(Duration::from_millis(16)), &mut state, |state| {
            state.flush_clients();
        })
        .context("Winit event loop terminated with error")?;

    state.cleanup_children();
    info!(frames = state.frame_count, "Aero7 DWM PoC-1 Nested Winit exited cleanly");
    Ok(())
}
