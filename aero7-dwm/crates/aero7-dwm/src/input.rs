//! Unified Beta input event dispatcher shared by Winit (nested) and Libinput (bare-metal KMS).
//!
//! Covers:
//!   - Activity pings to `ext-idle-notify-v1` + `DamageController` + WGestures trail samples
//!   - Exclusive `ext-session-lock-v1` input isolation while locked
//!   - Complete Superbar (drag-to-reorder, Jump List, Taskbar Menu, Aero Peek bar, 5 Tray Flyouts)
//!   - Start Menu live interactive typing, All Programs tree, and Split Shutdown actions
//!   - Full Win7 shortcuts: `Alt+Tab` (2D glass), `Win+Tab`/`Win+Ctrl+Tab` (Flip 3D), `Win+P`,
//!     `Win+1..9`, `Win+Home` (Aero Shake), `Win+Space` (Aero Peek), `Win+E/R/L/D/M/Shift+M/Pause`

use std::{process::Command, time::Instant};

use smithay::{
    backend::input::{
        AbsolutePositionEvent, Axis, AxisSource, ButtonState, Event, InputBackend, InputEvent,
        KeyState, KeyboardKeyEvent, PointerAxisEvent, PointerButtonEvent, PointerMotionEvent,
    },
    desktop::WindowSurface,
    input::{
        keyboard::{FilterResult, Keysym},
        pointer::{AxisFrame, ButtonEvent, MotionEvent, RelativeMotionEvent},
    },
    utils::{Point, Rectangle, SERIAL_COUNTER, Size},
};
use tracing::info;

use crate::{
    config::SsdHitRegion,
    render::anim::AeroSnapZone,
    shell::{
        desktop::{ContextMenuAction, DesktopContextMenu},
        flyouts::{ActiveFlyout, FlyoutAction, toast_rect},
        settings::resolve_bin_command,
        start_menu::{PowerMenuAction, StartMenuHit, hit_test_start_menu, resolve_place_command},
        switchers::AltTabEntry,
        taskbar_state::{
            PeekBarHit, SuperbarHit, TaskbarDragReorder, TaskbarMenuAction, TaskbarPopupMenu,
            load_recent_files,
        },
    },
    state::Aero7DwmState,
    wm::{ActiveWindowDrag, ActiveWindowResize, layout::clamp_point_to_outputs},
};

const BTN_LEFT: u32 = 0x110;
const BTN_RIGHT: u32 = 0x111;

pub fn process_input_event<B: InputBackend>(state: &mut Aero7DwmState, event: InputEvent<B>) {
    state.notify_user_activity();
    match event {
        InputEvent::Keyboard { event } => handle_keyboard::<B>(state, event),
        InputEvent::PointerMotion { event } => handle_pointer_motion::<B>(state, event),
        InputEvent::PointerMotionAbsolute { event } => handle_pointer_motion_absolute::<B>(state, event),
        InputEvent::PointerButton { event } => handle_pointer_button::<B>(state, event),
        InputEvent::PointerAxis { event } => handle_pointer_axis::<B>(state, event),
        _ => {}
    }
}

fn clamp_pointer(state: &mut Aero7DwmState) {
    let rects = state.all_output_rects();
    if rects.is_empty() {
        let out = state.primary_output_size();
        state.pointer_location.x = state.pointer_location.x.clamp(0.0, (out.w - 1).max(0) as f64);
        state.pointer_location.y = state.pointer_location.y.clamp(0.0, (out.h - 1).max(0) as f64);
    } else {
        state.pointer_location = clamp_point_to_outputs(state.pointer_location, &rects);
    }
}

fn update_pointer_focus_and_motion(
    state: &mut Aero7DwmState,
    time_msec: u32,
    rel_delta: Option<(Point<f64, smithay::utils::Logical>, Point<f64, smithay::utils::Logical>, u64)>,
) {
    clamp_pointer(state);
    state.last_pointer_move = Instant::now();
    state.shell.wgestures.record_pointer_sample(state.pointer_location);

    if state.session_lock.is_locked() {
        let lock_under = state
            .session_lock
            .first_surface()
            .map(|s| (s.wl_surface().clone(), Point::from((0.0, 0.0))));
        let serial = SERIAL_COUNTER.next_serial();
        if let Some(pointer) = state.seat.get_pointer() {
            pointer.motion(state, lock_under, &MotionEvent { location: state.pointer_location, serial, time: time_msec });
            pointer.frame(state);
        }
        return;
    }

    let out = state.primary_output_size();
    let bar_h = state.shell.settings.effective_taskbar_height();
    let edge = state.shell.settings.taskbar_edge;

    // 1. Live Volume slider drag inside Volume Flyout
    if state.shell.flyout.volume_dragging && state.shell.flyout.active == Some(ActiveFlyout::Volume) {
        let vr = ActiveFlyout::Volume.panel_rect(out, bar_h, edge);
        let pct = crate::shell::flyouts::FlyoutState::volume_from_pointer_y(vr, state.pointer_location.y);
        if pct != state.shell.dbus_bridge.audio.volume_pct {
            state.shell.dbus_bridge.send_set_volume(pct);
        }
        return;
    }

    // 2. Superbar drag-to-reorder buttons
    if let Some(mut drag) = state.shell.superbar.drag_reorder.clone() {
        drag.current_x = state.pointer_location.x;
        if (drag.current_x - drag.start_x).abs() > 10.0 {
            drag.active = true;
            let groups = state.compute_superbar_groups();
            let ids: Vec<String> = groups.iter().map(|g| g.group_id.clone()).collect();
            if let Some(target_idx) = groups.iter().position(|g| {
                let cx = (g.rect.loc.x + g.rect.size.w / 2) as f64;
                (drag.current_x - cx).abs() < (g.rect.size.w as f64 * 0.5)
            }) {
                state.shell.superbar.reorder_group(&drag.group_id, target_idx, &ids);
            }
        }
        state.shell.superbar.drag_reorder = Some(drag);
        return;
    }

    // 3. Active 8-direction SSD border resize
    if let Some(res) = state.active_resize.clone() {
        let dx = (state.pointer_location.x - res.start_pointer.x).round() as i32;
        let dy = (state.pointer_location.y - res.start_pointer.y).round() as i32;
        let mut nx = res.start_rect.loc.x;
        let mut ny = res.start_rect.loc.y;
        let mut nw = res.start_rect.size.w;
        let mut nh = res.start_rect.size.h;
        if res.edges.right { nw = (res.start_rect.size.w + dx).max(260); }
        if res.edges.left {
            let new_w = (res.start_rect.size.w - dx).max(260);
            nx = res.start_rect.loc.x + (res.start_rect.size.w - new_w);
            nw = new_w;
        }
        if res.edges.bottom { nh = (res.start_rect.size.h + dy).max(160); }
        if res.edges.top {
            let new_h = (res.start_rect.size.h - dy).max(160);
            ny = res.start_rect.loc.y + (res.start_rect.size.h - new_h);
            nh = new_h;
        }
        let target = Rectangle::new(Point::from((nx, ny)), Size::from((nw, nh)));
        state.space.map_element(res.window.clone(), target.loc, false);
        match res.window.underlying_surface() {
            WindowSurface::Wayland(tl) => {
                tl.with_pending_state(|st| { st.size = Some(target.size); });
                tl.send_configure();
            }
            WindowSurface::X11(x) => { let _ = x.configure(target); }
        }
        return;
    }

    // 4. Active SSD titlebar drag + live Aero Snap edge detection
    if let Some(drag) = state.active_drag.clone() {
        let dx = (state.pointer_location.x - drag.start_pointer.x).round() as i32;
        let dy = (state.pointer_location.y - drag.start_pointer.y).round() as i32;
        let new_loc = Point::from((drag.start_loc.x + dx, drag.start_loc.y + dy));
        if let Some(x11) = drag.window.x11_surface() {
            let _ = x11.configure(Rectangle::new(new_loc, x11.geometry().size));
        }
        state.space.map_element(drag.window, new_loc, false);
        state.snap_preview = AeroSnapZone::detect_at_edge(state.pointer_location, out);
        return;
    }

    // 5. Desktop rubber-band selection drag
    if state.shell.desktop.rubber_band.is_some() {
        state.shell.desktop.update_rubber_band(state.pointer_location);
        return;
    }

    // 6. Popup / context menus hover tracking
    if let Some(ref mut ctx) = state.shell.context_menu {
        ctx.hovered_idx = ctx.hit_index(state.pointer_location);
        return;
    }
    if let Some(ref mut tbm) = state.shell.superbar.popup_menu {
        tbm.hovered_idx = tbm.hit_index(state.pointer_location);
        return;
    }

    // 7. Superbar hover + Aero Peek multi-window bar & wireframe tracking
    let groups = state.compute_superbar_groups();
    let peek_layout = state.current_peek_bar_layout(&groups);
    let in_peek_bar = peek_layout
        .as_ref()
        .map(|p| p.hit_test(state.pointer_location) != PeekBarHit::Outside)
        .unwrap_or(false);
    if in_peek_bar {
        state.shell.superbar.peek_wireframe_window = peek_layout
            .as_ref()
            .and_then(|p| p.hovered_wireframe_target(state.pointer_location));
        return;
    } else {
        state.shell.superbar.peek_wireframe_window = None;
    }

    if !state.shell.start_menu.open && state.shell.flyout.active.is_none() && !state.flip3d.active {
        match state.shell.superbar.hit_test(state.pointer_location, out, &state.shell.settings, &groups) {
            Some(SuperbarHit::GroupButton(idx)) => {
                if let Some(g) = groups.get(idx) {
                    state.shell.superbar.hovered_group_id = if g.is_running() {
                        Some(g.group_id.clone())
                    } else {
                        None
                    };
                }
            }
            _ => {
                state.shell.superbar.hovered_group_id = None;
            }
        }
    }

    if state.flip3d.active
        || state.shell.start_menu.open
        || state.shell.alttab.active
        || state.shell.winp.active
        || state.shell.flyout.active.is_some()
    {
        return;
    }

    let under = client_surface_under(state, state.pointer_location);
    if under.is_none() && state.shell.superbar.hovered_group_id.is_none() {
        state.shell.desktop.update_hover(state.pointer_location);
    } else if state.shell.desktop.hovered_idx.is_some() {
        state.shell.desktop.hovered_idx = None;
        state.shell.desktop.generation = state.shell.desktop.generation.wrapping_add(1);
    }

    let serial = SERIAL_COUNTER.next_serial();
    if let Some(pointer) = state.seat.get_pointer() {
        pointer.motion(state, under, &MotionEvent { location: state.pointer_location, serial, time: time_msec });
        if let Some((delta, delta_unaccel, utime)) = rel_delta {
            pointer.relative_motion(state, None, &RelativeMotionEvent { delta, delta_unaccel, utime });
        }
        pointer.frame(state);
    }
}

fn client_surface_under(
    state: &Aero7DwmState,
    pt: Point<f64, smithay::utils::Logical>,
) -> Option<(
    smithay::reexports::wayland_server::protocol::wl_surface::WlSurface,
    Point<f64, smithay::utils::Logical>,
)> {
    if let Some((window, loc)) = state.space.element_under(pt) {
        if state.is_window_minimized(window) {
            return None;
        }
        let rel = pt - loc.to_f64();
        if let Some((surf, surf_offset)) =
            window.surface_under(rel, smithay::desktop::WindowSurfaceType::ALL)
        {
            return Some((surf, (loc + surf_offset).to_f64()));
        }
    }
    None
}

fn handle_pointer_motion<B: InputBackend>(state: &mut Aero7DwmState, event: B::PointerMotionEvent) {
    let delta = event.delta();
    let delta_unaccel = event.delta_unaccel();
    let utime = event.time();
    state.pointer_location.x += delta.x;
    state.pointer_location.y += delta.y;
    update_pointer_focus_and_motion(state, event.time_msec(), Some((delta, delta_unaccel, utime)));
}

fn handle_pointer_motion_absolute<B: InputBackend>(
    state: &mut Aero7DwmState,
    event: B::PointerMotionAbsoluteEvent,
) {
    let out = state.primary_output_size();
    state.pointer_location = event.position_transformed(out);
    update_pointer_focus_and_motion(state, event.time_msec(), None);
}

fn execute_context_menu_action(state: &mut Aero7DwmState, action: ContextMenuAction) {
    let out = state.primary_output_size();
    match action {
        ContextMenuAction::Refresh => {
            let lang = state.shell.settings.language;
            state.shell.desktop.rebuild_icons(lang, out);
        }
        ContextMenuAction::NextWallpaper => state.wallpaper_next_requested = true,
        ContextMenuAction::DisplaySettings => {
            state.spawn_client_command(&[resolve_bin_command("aero7-control-panel"), "--page".into(), "display".into()]);
        }
        ContextMenuAction::Personalize => {
            state.spawn_client_command(&[resolve_bin_command("aero7-control-panel"), "--page".into(), "personalize".into()]);
        }
        ContextMenuAction::OpenTerminal => {
            state.spawn_client_command(&[resolve_bin_command("ptyxis"), "--standalone".into()]);
        }
    }
    state.mark_dirty();
}

fn execute_taskbar_menu_action(state: &mut Aero7DwmState, action: TaskbarMenuAction) {
    match action {
        TaskbarMenuAction::OpenRecentFile(path) => {
            state.spawn_client_command(&["xdg-open".into(), path]);
        }
        TaskbarMenuAction::JumpNewWindow(app_id) => {
            let argv = state.shell.superbar.resolve_launch_for_app(&app_id);
            state.spawn_client_command(&argv);
        }
        TaskbarMenuAction::JumpTogglePin(app_id) => {
            state.shell.superbar.toggle_pin(&app_id, &app_id);
        }
        TaskbarMenuAction::JumpCloseAll(group_id) => {
            let groups = state.compute_superbar_groups();
            if let Some(g) = groups.iter().find(|g| g.group_id == group_id) {
                for key in &g.windows {
                    if let Some(w) = state.find_window_by_key(key) {
                        state.close_window(&w);
                    }
                }
            }
        }
        TaskbarMenuAction::CascadeWindows => state.arrange_windows_cascade(),
        TaskbarMenuAction::StackWindows => state.arrange_windows_stacked(),
        TaskbarMenuAction::SideBySideWindows => state.arrange_windows_side_by_side(),
        TaskbarMenuAction::ShowDesktop => state.toggle_show_desktop(),
        TaskbarMenuAction::StartTaskManager => {
            state.spawn_client_command(&[resolve_bin_command("aero7-taskmgr")]);
        }
        TaskbarMenuAction::ToggleLockTaskbar => {
            state.shell.settings.taskbar_locked = !state.shell.settings.taskbar_locked;
        }
        TaskbarMenuAction::ToggleSmallIcons => {
            state.shell.settings.small_icons = !state.shell.settings.small_icons;
        }
        TaskbarMenuAction::ToggleAutoHide => {
            state.shell.settings.auto_hide_taskbar = !state.shell.settings.auto_hide_taskbar;
        }
        TaskbarMenuAction::ToggleDockEdge => {
            state.shell.settings.taskbar_edge = state.shell.settings.taskbar_edge.toggled();
        }
        TaskbarMenuAction::CycleCombineMode => {
            state.shell.settings.combine_mode = state.shell.settings.combine_mode.next();
        }
        TaskbarMenuAction::OpenTaskbarProperties => {
            state.spawn_client_command(&[resolve_bin_command("aero7-control-panel"), "--page".into(), "taskbar".into()]);
        }
    }
    state.mark_dirty();
}

fn execute_power_action(state: &mut Aero7DwmState, act: PowerMenuAction) {
    state.shell.start_menu.close_menu();
    match act {
        PowerMenuAction::Lock => state.trigger_lock_screen(None),
        PowerMenuAction::LogOff | PowerMenuAction::ExitDwm => {
            info!(?act, "Start Menu power exit triggered; exiting Aero7 DWM cleanly");
            state.loop_signal.stop();
        }
        PowerMenuAction::Restart => {
            let _ = Command::new("systemctl").arg("reboot").spawn();
        }
        PowerMenuAction::ShutDown => {
            let shutdown_bin = resolve_bin_command("aero7-shutdown");
            state.spawn_client_command(&[shutdown_bin]);
        }
    }
}

fn handle_pointer_button<B: InputBackend>(state: &mut Aero7DwmState, event: B::PointerButtonEvent) {
    let button = event.button_code();
    let btn_state = event.state();
    let serial = SERIAL_COUNTER.next_serial();

    if state.session_lock.is_locked() {
        if let Some(pointer) = state.seat.get_pointer() {
            pointer.button(state, &ButtonEvent { button, state: btn_state, serial, time: event.time_msec() });
            pointer.frame(state);
        }
        return;
    }

    let out = state.primary_output_size();
    let bar_h = state.shell.settings.effective_taskbar_height();
    let edge = state.shell.settings.taskbar_edge;
    let lang = state.shell.settings.language;

    // Release drags cleanly
    if btn_state == ButtonState::Released && button == BTN_LEFT {
        state.shell.flyout.volume_dragging = false;
        if let Some(drag) = state.shell.superbar.drag_reorder.take() {
            if !drag.active {
                let groups = state.compute_superbar_groups();
                if let Some(g) = groups.iter().find(|g| g.group_id == drag.group_id).cloned() {
                    state.activate_superbar_group(&g, serial);
                }
            }
            return;
        }
        if state.active_resize.is_some() {
            state.active_resize = None;
            return;
        }
        if let Some(drag) = state.active_drag.take() {
            if let Some(zone) = state.snap_preview.take() {
                state.snap_window(&drag.window, zone);
            }
            return;
        }
        if state.shell.desktop.active_drag.is_some() || state.shell.desktop.rubber_band.is_some() {
            state.shell.desktop.handle_left_release(state.pointer_location, out);
            return;
        }
    }

    // Handle open Desktop Context Menu or Taskbar/JumpList Menu
    if btn_state == ButtonState::Pressed {
        if let Some(ctx_menu) = state.shell.context_menu.take() {
            if button == BTN_LEFT {
                if let Some(act) = ctx_menu.hit_test(state.pointer_location) {
                    execute_context_menu_action(state, act);
                    return;
                }
            }
        }
        if let Some(tb_menu) = state.shell.superbar.popup_menu.take() {
            if button == BTN_LEFT {
                if let Some(act) = tb_menu.hit_action(state.pointer_location) {
                    execute_taskbar_menu_action(state, act);
                    return;
                }
            }
        }
    }

    if btn_state == ButtonState::Pressed && button == BTN_LEFT {
        // Click-to-dismiss any active Balloon Notification Toast
        let p_int = Point::from((state.pointer_location.x.floor() as i32, state.pointer_location.y.floor() as i32));
        let toast_ids: Vec<u32> = state.shell.dbus_bridge.active_toasts.iter().map(|t| t.id).collect();
        for (idx, tid) in toast_ids.into_iter().enumerate() {
            if toast_rect(idx, out, bar_h, edge).contains(p_int) {
                state.shell.dbus_bridge.dismiss_toast(tid);
                return;
            }
        }

        if state.flip3d.active {
            state.confirm_flip3d(serial);
            return;
        }
        if state.shell.winp.active {
            if let Some(idx) = state.shell.winp.hit_test(state.pointer_location, out) {
                state.shell.winp.selected_idx = idx;
                let mode = state.shell.winp.confirm();
                state.apply_projection_mode(mode);
            } else {
                state.shell.winp.cancel();
            }
            return;
        }
        if state.shell.alttab.active {
            if let Some(idx) = state.shell.alttab.hit_test(state.pointer_location, out) {
                state.shell.alttab.selected_idx = idx;
                confirm_alttab(state, serial);
            } else {
                state.shell.alttab.cancel();
            }
            return;
        }

        // Open System Tray Flyout clicks
        if state.shell.flyout.active.is_some() {
            let act = state.shell.flyout.hit_test(
                state.pointer_location,
                out,
                bar_h,
                edge,
                &state.shell.dbus_bridge.network,
                &state.shell.dbus_bridge.sni_items,
            );
            match act {
                FlyoutAction::SetVolume(pct) => {
                    state.shell.flyout.volume_dragging = true;
                    state.shell.dbus_bridge.send_set_volume(pct);
                    return;
                }
                FlyoutAction::ToggleMute => {
                    state.shell.dbus_bridge.send_toggle_mute();
                    return;
                }
                FlyoutAction::OpenVolumeMixer => {
                    state.shell.flyout.close();
                    state.spawn_client_command(&[resolve_bin_command("aero7-control-panel"), "--page".into(), "sound".into()]);
                    return;
                }
                FlyoutAction::ConnectWifi(ssid) => {
                    state.shell.dbus_bridge.send_wifi_connect(&ssid);
                    return;
                }
                FlyoutAction::OpenNetworkCenter => {
                    state.shell.flyout.close();
                    state.spawn_client_command(&[resolve_bin_command("aero7-control-panel"), "--page".into(), "network".into()]);
                    return;
                }
                FlyoutAction::CalendarPrevMonth => {
                    state.shell.flyout.step_month(-1);
                    return;
                }
                FlyoutAction::CalendarNextMonth => {
                    state.shell.flyout.step_month(1);
                    return;
                }
                FlyoutAction::OpenDateTimeSettings => {
                    state.shell.flyout.close();
                    state.spawn_client_command(&[resolve_bin_command("aero7-control-panel"), "--dialog".into(), "timedate".into()]);
                    return;
                }
                FlyoutAction::SetPowerProfile(prof) => {
                    state.shell.dbus_bridge.send_set_power_profile(&prof);
                    return;
                }
                FlyoutAction::ClearNotifications => {
                    state.shell.dbus_bridge.clear_history();
                    return;
                }
                FlyoutAction::OpenActionCenter => {
                    state.shell.flyout.close();
                    state.spawn_client_command(&[resolve_bin_command("aero7-control-panel"), "--page".into(), "system".into()]);
                    return;
                }
                FlyoutAction::ActivateSni(idx) => {
                    if let Some(it) = state.shell.dbus_bridge.sni_items.get(idx).cloned() {
                        state.shell.dbus_bridge.send_sni_activate(
                            &it.service,
                            &it.path,
                            state.pointer_location.x as i32,
                            state.pointer_location.y as i32,
                        );
                    }
                    state.shell.flyout.close();
                    return;
                }
                FlyoutAction::InsideFlyout => return,
                FlyoutAction::Outside => state.shell.flyout.close(),
            }
        }

        // Open Start Menu clicks
        if state.shell.start_menu.open {
            match hit_test_start_menu(state.pointer_location, out, bar_h, edge, &state.shell.start_menu, lang) {
                StartMenuHit::LeftRow(idx) => {
                    if let Some(argv) = state.shell.start_menu.activate_left_row(idx, lang) {
                        state.spawn_client_command(&argv);
                    }
                    return;
                }
                StartMenuHit::ToggleAllPrograms => {
                    state.shell.start_menu.search_query.clear();
                    state.shell.start_menu.all_programs_mode = !state.shell.start_menu.all_programs_mode;
                    return;
                }
                StartMenuHit::ClearSearch => {
                    state.shell.start_menu.search_query.clear();
                    return;
                }
                StartMenuHit::SearchBox | StartMenuHit::InsideMenu => return,
                StartMenuHit::PlaceIndex(idx) => {
                    state.shell.start_menu.close_menu();
                    if let Some(argv) = resolve_place_command(idx) {
                        state.spawn_client_command(&argv);
                    }
                    return;
                }
                StartMenuHit::ShutdownPrimary => {
                    execute_power_action(state, PowerMenuAction::ShutDown);
                    return;
                }
                StartMenuHit::ShutdownArrow => {
                    state.shell.start_menu.shutdown_popup_open = !state.shell.start_menu.shutdown_popup_open;
                    return;
                }
                StartMenuHit::PowerSubAction(act) => {
                    execute_power_action(state, act);
                    return;
                }
                StartMenuHit::Outside => state.shell.start_menu.close_menu(),
            }
        }

        // Aero Peek Multi-Window Hover Bar clicks (focus / close `x` / MPRIS)
        let groups = state.compute_superbar_groups();
        if let Some(peek) = state.current_peek_bar_layout(&groups) {
            match peek.hit_test(state.pointer_location) {
                PeekBarHit::Card(key) => {
                    state.shell.superbar.hovered_group_id = None;
                    state.shell.superbar.peek_wireframe_window = None;
                    if let Some(w) = state.find_window_by_key(&key) {
                        state.focus_window(&w, serial);
                    }
                    return;
                }
                PeekBarHit::CloseWindow(key) => {
                    if let Some(w) = state.find_window_by_key(&key) {
                        state.close_window(&w);
                    }
                    return;
                }
                PeekBarHit::MprisPrev => { state.shell.dbus_bridge.send_mpris_action("Previous"); return; }
                PeekBarHit::MprisPlayPause => { state.shell.dbus_bridge.send_mpris_action("PlayPause"); return; }
                PeekBarHit::MprisNext => { state.shell.dbus_bridge.send_mpris_action("Next"); return; }
                PeekBarHit::InsideBar => return,
                PeekBarHit::Outside => {}
            }
        }

        // Superbar clicks (Start Orb, GroupButtons + drag-reorder, Tray Flyouts, Show Desktop)
        if let Some(hit) = state.shell.superbar.hit_test(state.pointer_location, out, &state.shell.settings, &groups) {
            match hit {
                SuperbarHit::StartOrb => {
                    if state.shell.start_menu.open {
                        state.shell.start_menu.close_menu();
                    } else {
                        state.shell.flyout.close();
                        state.shell.start_menu.open_menu();
                    }
                }
                SuperbarHit::ShowDesktop => state.toggle_show_desktop(),
                SuperbarHit::TrayChevron => {
                    state.shell.start_menu.close_menu();
                    state.shell.flyout.toggle(ActiveFlyout::TrayOverflow);
                }
                SuperbarHit::TrayVolume => {
                    state.shell.start_menu.close_menu();
                    state.shell.dbus_bridge.request_refresh();
                    state.shell.flyout.toggle(ActiveFlyout::Volume);
                }
                SuperbarHit::TrayNetwork => {
                    state.shell.start_menu.close_menu();
                    state.shell.dbus_bridge.request_refresh();
                    state.shell.flyout.toggle(ActiveFlyout::Network);
                }
                SuperbarHit::TrayPower => {
                    state.shell.start_menu.close_menu();
                    state.shell.dbus_bridge.request_refresh();
                    state.shell.flyout.toggle(ActiveFlyout::Power);
                }
                SuperbarHit::TrayClock => {
                    state.shell.start_menu.close_menu();
                    state.shell.flyout.toggle(ActiveFlyout::Clock);
                }
                SuperbarHit::GroupButton(idx) => {
                    if let Some(g) = groups.get(idx).cloned() {
                        if !state.shell.settings.taskbar_locked {
                            state.shell.superbar.drag_reorder = Some(TaskbarDragReorder {
                                group_id: g.group_id,
                                start_x: state.pointer_location.x,
                                current_x: state.pointer_location.x,
                                active: false,
                            });
                        } else {
                            state.activate_superbar_group(&g, serial);
                        }
                    }
                }
                SuperbarHit::EmptyBar => {}
            }
            return;
        }

        // Window SSD & Client clicks
        if let Some((win, geo, region)) = state.window_under_with_ssd(state.pointer_location) {
            state.focus_window(&win, serial);
            match region {
                SsdHitRegion::CloseButton => { state.close_window(&win); return; }
                SsdHitRegion::MaximizeButton => { state.toggle_maximize_window(&win); return; }
                SsdHitRegion::MinimizeButton => { state.minimize_window(&win); return; }
                SsdHitRegion::Resize(edges) if edges.any() => {
                    state.active_resize = Some(ActiveWindowResize {
                        window: win,
                        edges,
                        start_pointer: state.pointer_location,
                        start_rect: geo.client,
                    });
                    return;
                }
                SsdHitRegion::Titlebar => {
                    if let Some(start_loc) = state.space.element_location(&win) {
                        state.active_drag = Some(ActiveWindowDrag {
                            window: win,
                            start_pointer: state.pointer_location,
                            start_loc,
                        });
                    }
                    return;
                }
                SsdHitRegion::ClientArea | SsdHitRegion::Outside | SsdHitRegion::Resize(_) => {}
            }
        } else {
            if let Some(argv) = state.shell.desktop.handle_left_press(state.pointer_location, Instant::now()) {
                state.spawn_client_command(&argv);
            }
            return;
        }
    }

    // Right-click on Superbar (Jump List / Taskbar Context Menu) or Empty Desktop
    if btn_state == ButtonState::Pressed && button == BTN_RIGHT {
        let groups = state.compute_superbar_groups();
        if let Some(hit) = state.shell.superbar.hit_test(state.pointer_location, out, &state.shell.settings, &groups) {
            state.shell.close_all_popups();
            match hit {
                SuperbarHit::GroupButton(idx) => {
                    if let Some(g) = groups.get(idx) {
                        let recent = load_recent_files(4);
                        state.shell.superbar.popup_menu = Some(TaskbarPopupMenu::open_jump_list(
                            g,
                            out,
                            &state.shell.settings,
                            &recent,
                        ));
                    }
                }
                _ => {
                    state.shell.superbar.popup_menu = Some(TaskbarPopupMenu::open_taskbar_context(
                        state.pointer_location,
                        out,
                        &state.shell.settings,
                    ));
                }
            }
            return;
        }
        let on_win = state.window_under_with_ssd(state.pointer_location).is_some();
        if !on_win && !state.shell.start_menu.open && !state.flip3d.active {
            state.shell.context_menu = Some(DesktopContextMenu::open_at(state.pointer_location, out));
            return;
        }
    }

    if let Some(pointer) = state.seat.get_pointer() {
        pointer.button(state, &ButtonEvent { button, state: btn_state, serial, time: event.time_msec() });
        pointer.frame(state);
    }
}

fn confirm_alttab(state: &mut Aero7DwmState, serial: smithay::utils::Serial) {
    if let Some(entry) = state.shell.alttab.confirm() {
        match entry {
            AltTabEntry::Window { key, .. } => {
                if let Some(w) = state.find_window_by_key(&key) {
                    state.focus_window(&w, serial);
                }
            }
            AltTabEntry::Desktop => state.toggle_show_desktop(),
        }
    }
}

fn handle_pointer_axis<B: InputBackend>(state: &mut Aero7DwmState, event: B::PointerAxisEvent) {
    let source = event.source();
    let horizontal_amount = event
        .amount(Axis::Horizontal)
        .unwrap_or_else(|| event.amount_v120(Axis::Horizontal).unwrap_or(0.0) * 15.0 / 120.0);
    let vertical_amount = event
        .amount(Axis::Vertical)
        .unwrap_or_else(|| event.amount_v120(Axis::Vertical).unwrap_or(0.0) * 15.0 / 120.0);

    if !state.session_lock.is_locked() && state.flip3d.active && vertical_amount.abs() > 0.1 {
        let n = state.space.elements().count();
        state.flip3d.cycle(if vertical_amount > 0.0 { 1 } else { -1 }, n);
        return;
    }

    let mut frame = AxisFrame::new(event.time_msec()).source(source);
    if horizontal_amount != 0.0 { frame = frame.value(Axis::Horizontal, horizontal_amount); }
    if vertical_amount != 0.0 { frame = frame.value(Axis::Vertical, vertical_amount); }
    if source == AxisSource::Finger {
        if event.amount(Axis::Horizontal) == Some(0.0) { frame = frame.stop(Axis::Horizontal); }
        if event.amount(Axis::Vertical) == Some(0.0) { frame = frame.stop(Axis::Vertical); }
    }
    if let Some(pointer) = state.seat.get_pointer() {
        pointer.axis(state, frame);
        pointer.frame(state);
    }
}

enum CompositorAction {
    Quit,
    CloseWindow,
    AltTabOpenOrStep(bool),
    AltTabConfirm,
    AltTabCancel,
    ToggleFlip3d,
    Flip3dStep(isize),
    Flip3dConfirm,
    Flip3dCancel,
    WinPOpenOrCycle,
    WinPStep(isize),
    WinPConfirm,
    WinPCancel,
    ToggleStartMenu,
    StartSearchChar(char),
    StartSearchBackspace,
    StartSearchMove(isize),
    StartSearchActivate,
    ShowDesktop,
    MinimizeAll,
    RestoreAll,
    AeroShake,
    PeekWireframe(bool),
    SuperbarSlot(usize),
    SnapLeft,
    SnapRight,
    ToggleMaximize,
    ToggleFullscreen,
    RestoreOrMinimize,
    SpawnBin(&'static str, &'static [&'static str]),
    LockScreen,
    DismissPopups,
}

fn handle_keyboard<B: InputBackend>(state: &mut Aero7DwmState, event: B::KeyboardKeyEvent) {
    let serial = SERIAL_COUNTER.next_serial();
    let time = event.time_msec();
    let keycode = event.key_code();
    let key_state = event.state();
    let is_locked = state.session_lock.is_locked();
    let flip3d_active = state.flip3d.active;
    let alttab_active = state.shell.alttab.active;
    let winp_active = state.shell.winp.active;
    let menu_open = state.shell.start_menu.open;
    let has_popups = state.shell.context_menu.is_some()
        || state.shell.superbar.popup_menu.is_some()
        || state.shell.flyout.active.is_some();
    let kbd_peek = state.shell.keyboard_peek_active;

    let Some(keyboard) = state.seat.get_keyboard() else {
        return;
    };

    let action = keyboard.input::<CompositorAction, _>(
        state,
        keycode,
        key_state,
        serial,
        time,
        |_state, modifiers, keysym_handle| {
            let sym = keysym_handle.modified_sym();

            // Key-release hooks: Alt release commits Alt+Tab; Super/Space release ends Win+Space Aero Peek
            if key_state == KeyState::Released {
                if alttab_active && (sym == Keysym::Alt_L || sym == Keysym::Alt_R) {
                    return FilterResult::Intercept(CompositorAction::AltTabConfirm);
                }
                if kbd_peek && (sym == Keysym::Super_L || sym == Keysym::Super_R || sym == Keysym::space) {
                    return FilterResult::Intercept(CompositorAction::PeekWireframe(false));
                }
                return FilterResult::Forward;
            }

            // Emergency dev exit (Ctrl+Alt+BackSpace) always works even if locked
            if modifiers.ctrl && modifiers.alt && sym == Keysym::BackSpace {
                return FilterResult::Intercept(CompositorAction::Quit);
            }
            if is_locked {
                return FilterResult::Forward;
            }

            if alttab_active {
                if sym == Keysym::Escape {
                    return FilterResult::Intercept(CompositorAction::AltTabCancel);
                }
                if sym == Keysym::Return {
                    return FilterResult::Intercept(CompositorAction::AltTabConfirm);
                }
                if sym == Keysym::Tab || sym == Keysym::Right {
                    return FilterResult::Intercept(CompositorAction::AltTabOpenOrStep(false));
                }
                if sym == Keysym::ISO_Left_Tab || sym == Keysym::Left {
                    return FilterResult::Intercept(CompositorAction::AltTabOpenOrStep(true));
                }
            }

            if winp_active {
                if sym == Keysym::Escape {
                    return FilterResult::Intercept(CompositorAction::WinPCancel);
                }
                if sym == Keysym::Return {
                    return FilterResult::Intercept(CompositorAction::WinPConfirm);
                }
                if sym == Keysym::Right || sym == Keysym::Tab {
                    return FilterResult::Intercept(CompositorAction::WinPStep(1));
                }
                if sym == Keysym::Left || sym == Keysym::ISO_Left_Tab {
                    return FilterResult::Intercept(CompositorAction::WinPStep(-1));
                }
            }

            if flip3d_active {
                if sym == Keysym::Escape { return FilterResult::Intercept(CompositorAction::Flip3dCancel); }
                if sym == Keysym::Return || sym == Keysym::space { return FilterResult::Intercept(CompositorAction::Flip3dConfirm); }
                if sym == Keysym::Tab || sym == Keysym::Right || sym == Keysym::Down { return FilterResult::Intercept(CompositorAction::Flip3dStep(1)); }
                if sym == Keysym::ISO_Left_Tab || sym == Keysym::Left || sym == Keysym::Up { return FilterResult::Intercept(CompositorAction::Flip3dStep(-1)); }
            }

            // Start Menu live interactive search typing!
            if menu_open && !modifiers.logo && !modifiers.ctrl && !modifiers.alt {
                if sym == Keysym::Escape { return FilterResult::Intercept(CompositorAction::DismissPopups); }
                if sym == Keysym::BackSpace { return FilterResult::Intercept(CompositorAction::StartSearchBackspace); }
                if sym == Keysym::Return || sym == Keysym::KP_Enter { return FilterResult::Intercept(CompositorAction::StartSearchActivate); }
                if sym == Keysym::Down { return FilterResult::Intercept(CompositorAction::StartSearchMove(1)); }
                if sym == Keysym::Up { return FilterResult::Intercept(CompositorAction::StartSearchMove(-1)); }
                if let Some(ch) = sym.key_char() {
                    if !ch.is_control() {
                        return FilterResult::Intercept(CompositorAction::StartSearchChar(ch));
                    }
                }
            }

            if has_popups && sym == Keysym::Escape {
                return FilterResult::Intercept(CompositorAction::DismissPopups);
            }

            // Win7 Global Keyboard Shortcuts
            if modifiers.logo && (sym == Keysym::q || sym == Keysym::Q || sym == Keysym::Escape) {
                return FilterResult::Intercept(CompositorAction::Quit);
            }
            if modifiers.logo && (sym == Keysym::Tab || sym == Keysym::ISO_Left_Tab) {
                return FilterResult::Intercept(CompositorAction::ToggleFlip3d);
            }
            if modifiers.logo && (sym == Keysym::p || sym == Keysym::P) {
                return FilterResult::Intercept(CompositorAction::WinPOpenOrCycle);
            }
            if modifiers.logo && (sym == Keysym::l || sym == Keysym::L) {
                return FilterResult::Intercept(CompositorAction::LockScreen);
            }
            if modifiers.logo && (sym == Keysym::e || sym == Keysym::E) {
                return FilterResult::Intercept(CompositorAction::SpawnBin("aero7-explorer", &[]));
            }
            if modifiers.logo && (sym == Keysym::r || sym == Keysym::R) {
                return FilterResult::Intercept(CompositorAction::SpawnBin("aero7-run", &[]));
            }
            if modifiers.logo && sym == Keysym::Pause {
                return FilterResult::Intercept(CompositorAction::SpawnBin("aero7-control-panel", &["--page", "system"]));
            }
            if modifiers.logo && sym == Keysym::Home {
                return FilterResult::Intercept(CompositorAction::AeroShake);
            }
            if modifiers.logo && sym == Keysym::space {
                return FilterResult::Intercept(CompositorAction::PeekWireframe(true));
            }
            if modifiers.logo && (sym == Keysym::d || sym == Keysym::D) {
                return FilterResult::Intercept(CompositorAction::ShowDesktop);
            }
            if modifiers.logo && (sym == Keysym::m || sym == Keysym::M) {
                return FilterResult::Intercept(if modifiers.shift {
                    CompositorAction::RestoreAll
                } else {
                    CompositorAction::MinimizeAll
                });
            }
            if modifiers.logo && (sym == Keysym::s || sym == Keysym::S) {
                return FilterResult::Intercept(CompositorAction::ToggleStartMenu);
            }
            if modifiers.logo && sym == Keysym::Left { return FilterResult::Intercept(CompositorAction::SnapLeft); }
            if modifiers.logo && sym == Keysym::Right { return FilterResult::Intercept(CompositorAction::SnapRight); }
            if modifiers.logo && sym == Keysym::Up { return FilterResult::Intercept(CompositorAction::ToggleMaximize); }
            if modifiers.logo && sym == Keysym::Down { return FilterResult::Intercept(CompositorAction::RestoreOrMinimize); }
            if (modifiers.logo && sym == Keysym::F11) || (modifiers.alt && sym == Keysym::Return) {
                return FilterResult::Intercept(CompositorAction::ToggleFullscreen);
            }
            if modifiers.logo && sym == Keysym::Return {
                return FilterResult::Intercept(CompositorAction::SpawnBin("ptyxis", &["--standalone"]));
            }
            // Win+1..9 Superbar slot activation
            if modifiers.logo {
                let slot = match sym {
                    Keysym::_1 => Some(0), Keysym::_2 => Some(1), Keysym::_3 => Some(2),
                    Keysym::_4 => Some(3), Keysym::_5 => Some(4), Keysym::_6 => Some(5),
                    Keysym::_7 => Some(6), Keysym::_8 => Some(7), Keysym::_9 => Some(8),
                    _ => None,
                };
                if let Some(idx) = slot {
                    return FilterResult::Intercept(CompositorAction::SuperbarSlot(idx));
                }
            }
            if modifiers.alt && sym == Keysym::F4 {
                return FilterResult::Intercept(CompositorAction::CloseWindow);
            }
            if modifiers.alt && (sym == Keysym::Tab || sym == Keysym::ISO_Left_Tab) {
                return FilterResult::Intercept(CompositorAction::AltTabOpenOrStep(sym == Keysym::ISO_Left_Tab));
            }

            FilterResult::Forward
        },
    );

    if let Some(act) = action {
        match act {
            CompositorAction::Quit => state.loop_signal.stop(),
            CompositorAction::CloseWindow => state.close_focused_window(),
            CompositorAction::AltTabOpenOrStep(rev) => {
                if state.shell.alttab.active {
                    state.shell.alttab.step(if rev { -1 } else { 1 });
                } else {
                    let wins: Vec<_> = state
                        .space
                        .elements()
                        .rev()
                        .filter_map(|w| Some((Aero7DwmState::window_key(w)?, state.window_title(w))))
                        .collect();
                    state.shell.close_all_popups();
                    state.shell.alttab.open(wins, rev);
                }
            }
            CompositorAction::AltTabConfirm => confirm_alttab(state, serial),
            CompositorAction::AltTabCancel => state.shell.alttab.cancel(),
            CompositorAction::ToggleFlip3d => state.toggle_flip3d(),
            CompositorAction::Flip3dStep(d) => {
                let n = state.space.elements().count();
                state.flip3d.cycle(d, n);
            }
            CompositorAction::Flip3dConfirm => state.confirm_flip3d(serial),
            CompositorAction::Flip3dCancel => state.flip3d.close(),
            CompositorAction::WinPOpenOrCycle => {
                if !state.shell.winp.active {
                    state.shell.close_all_popups();
                }
                state.shell.winp.open_or_cycle();
            }
            CompositorAction::WinPStep(d) => state.shell.winp.step(d),
            CompositorAction::WinPConfirm => {
                let m = state.shell.winp.confirm();
                state.apply_projection_mode(m);
            }
            CompositorAction::WinPCancel => state.shell.winp.cancel(),
            CompositorAction::ToggleStartMenu => {
                if state.shell.start_menu.open {
                    state.shell.start_menu.close_menu();
                } else {
                    state.shell.flyout.close();
                    state.shell.start_menu.open_menu();
                }
            }
            CompositorAction::StartSearchChar(ch) => state.shell.start_menu.push_search_char(ch),
            CompositorAction::StartSearchBackspace => state.shell.start_menu.backspace_search(),
            CompositorAction::StartSearchMove(d) => {
                let lang = state.shell.settings.language;
                state.shell.start_menu.move_selection(d, lang);
            }
            CompositorAction::StartSearchActivate => {
                let lang = state.shell.settings.language;
                let idx = state.shell.start_menu.selected_idx;
                if let Some(argv) = state.shell.start_menu.activate_left_row(idx, lang) {
                    state.spawn_client_command(&argv);
                }
            }
            CompositorAction::ShowDesktop => state.toggle_show_desktop(),
            CompositorAction::MinimizeAll => state.minimize_all_windows(),
            CompositorAction::RestoreAll => state.restore_all_windows(),
            CompositorAction::AeroShake => state.toggle_aero_shake(),
            CompositorAction::PeekWireframe(on) => state.shell.keyboard_peek_active = on,
            CompositorAction::SuperbarSlot(idx) => state.activate_superbar_slot(idx, serial),
            CompositorAction::SnapLeft => {
                if let Some(top) = state.space.elements().last().cloned() {
                    state.snap_window(&top, AeroSnapZone::LeftHalf);
                }
            }
            CompositorAction::SnapRight => {
                if let Some(top) = state.space.elements().last().cloned() {
                    state.snap_window(&top, AeroSnapZone::RightHalf);
                }
            }
            CompositorAction::ToggleMaximize => {
                if let Some(top) = state.space.elements().last().cloned() {
                    state.toggle_maximize_window(&top);
                }
            }
            CompositorAction::ToggleFullscreen => {
                if let Some(top) = state.space.elements().last().cloned() {
                    state.toggle_fullscreen_window(&top);
                }
            }
            CompositorAction::RestoreOrMinimize => {
                if let Some(top) = state.space.elements().last().cloned() {
                    state.restore_or_minimize_window(&top);
                }
            }
            CompositorAction::SpawnBin(bin, extra) => {
                let mut argv = vec![resolve_bin_command(bin)];
                for a in extra { argv.push((*a).to_string()); }
                state.spawn_client_command(&argv);
            }
            CompositorAction::LockScreen => state.trigger_lock_screen(None),
            CompositorAction::DismissPopups => {
                if state.shell.start_menu.open && !state.shell.start_menu.search_query.is_empty() {
                    state.shell.start_menu.search_query.clear();
                } else {
                    state.shell.close_all_popups();
                }
            }
        }
        state.mark_dirty();
    }
}
