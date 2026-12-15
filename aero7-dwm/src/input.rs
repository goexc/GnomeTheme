//! Unified input event dispatcher shared by Winit (nested) and Libinput (bare-metal KMS).
//!
//! PoC-2 / PoC-3 interactive capabilities:
//!   - 8-direction interactive SSD border resizing (Wayland + XWayland)
//!   - Titlebar dragging + drag-to-edge Aero Snap preview & commit
//!   - Interactive Win7 Superbar (Start Orb, clickable window pills, Aero Peek hover, Show Desktop)
//!   - Interactive 2-column Glass Start Menu launcher clicks
//!   - Hardware 3D Perspective Flip 3D (`Super+Tab` / arrows / scroll / Enter / Esc)
//!   - Full Win7 shortcuts: `Super+Left/Right/Up/Down`, `Super+D`, `Super+Tab`, `Alt+Tab`, `Alt+F4`, `Super+Q`

use smithay::{
    backend::input::{
        AbsolutePositionEvent, Axis, AxisSource, ButtonState, Event, InputBackend, InputEvent,
        KeyState, KeyboardKeyEvent, PointerAxisEvent, PointerButtonEvent, PointerMotionEvent,
    },
    desktop::WindowSurface,
    input::{
        keyboard::{FilterResult, Keysym},
        pointer::{AxisFrame, ButtonEvent, MotionEvent},
    },
    utils::{Point, Rectangle, SERIAL_COUNTER, Size},
};
use tracing::info;

use crate::{
    config::SsdHitRegion,
    render::{
        anim::AeroSnapZone,
        shell_ui::{
            START_MENU_ITEMS, StartMenuHit, TaskbarHit, hit_test_start_menu, hit_test_taskbar,
        },
    },
    state::{ActiveWindowDrag, ActiveWindowResize, Aero7DwmState},
};

/// Left mouse button Linux evdev code (`BTN_LEFT = 0x110`).
const BTN_LEFT: u32 = 0x110;

pub fn process_input_event<B: InputBackend>(state: &mut Aero7DwmState, event: InputEvent<B>) {
    match event {
        InputEvent::Keyboard { event } => handle_keyboard::<B>(state, event),
        InputEvent::PointerMotion { event } => handle_pointer_motion::<B>(state, event),
        InputEvent::PointerMotionAbsolute { event } => {
            handle_pointer_motion_absolute::<B>(state, event)
        }
        InputEvent::PointerButton { event } => handle_pointer_button::<B>(state, event),
        InputEvent::PointerAxis { event } => handle_pointer_axis::<B>(state, event),
        _ => {}
    }
}

fn clamp_pointer(state: &mut Aero7DwmState) {
    let out = state.primary_output_size();
    state.pointer_location.x = state.pointer_location.x.clamp(0.0, (out.w - 1).max(0) as f64);
    state.pointer_location.y = state.pointer_location.y.clamp(0.0, (out.h - 1).max(0) as f64);
}

fn update_pointer_focus_and_motion(state: &mut Aero7DwmState, time_msec: u32) {
    clamp_pointer(state);
    let out = state.primary_output_size();

    // 1. Active 8-direction SSD border resize
    if let Some(res) = state.active_resize.clone() {
        let dx = (state.pointer_location.x - res.start_pointer.x).round() as i32;
        let dy = (state.pointer_location.y - res.start_pointer.y).round() as i32;
        let mut nx = res.start_rect.loc.x;
        let mut ny = res.start_rect.loc.y;
        let mut nw = res.start_rect.size.w;
        let mut nh = res.start_rect.size.h;

        if res.edges.right {
            nw = (res.start_rect.size.w + dx).max(260);
        }
        if res.edges.left {
            let new_w = (res.start_rect.size.w - dx).max(260);
            nx = res.start_rect.loc.x + (res.start_rect.size.w - new_w);
            nw = new_w;
        }
        if res.edges.bottom {
            nh = (res.start_rect.size.h + dy).max(160);
        }
        if res.edges.top {
            let new_h = (res.start_rect.size.h - dy).max(160);
            ny = res.start_rect.loc.y + (res.start_rect.size.h - new_h);
            nh = new_h;
        }

        let target = Rectangle::new(Point::from((nx, ny)), Size::from((nw, nh)));
        state.space.map_element(res.window.clone(), target.loc, false);
        match res.window.underlying_surface() {
            WindowSurface::Wayland(tl) => {
                tl.with_pending_state(|st| {
                    st.size = Some(target.size);
                });
                tl.send_configure();
            }
            WindowSurface::X11(x) => {
                let _ = x.configure(target);
            }
        }
        return;
    }

    // 2. Active SSD titlebar drag + live Aero Snap edge detection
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

    // 3. Track hovered Superbar window pill for Aero Peek thumbnail preview
    let slots = state.compute_current_taskbar_slots();
    state.hovered_taskbar_window = match hit_test_taskbar(state.pointer_location, out, &slots) {
        Some(TaskbarHit::WindowSlot(k)) => Some(k),
        _ => None,
    };

    if state.flip3d.active || state.start_menu_open {
        return;
    }

    let under = client_surface_under(state, state.pointer_location);
    let serial = SERIAL_COUNTER.next_serial();
    if let Some(pointer) = state.seat.get_pointer() {
        pointer.motion(
            state,
            under,
            &MotionEvent {
                location: state.pointer_location,
                serial,
                time: time_msec,
            },
        );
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
    state.pointer_location.x += delta.x;
    state.pointer_location.y += delta.y;
    update_pointer_focus_and_motion(state, event.time_msec());
}

fn handle_pointer_motion_absolute<B: InputBackend>(
    state: &mut Aero7DwmState,
    event: B::PointerMotionAbsoluteEvent,
) {
    let out = state.primary_output_size();
    state.pointer_location = event.position_transformed(out);
    update_pointer_focus_and_motion(state, event.time_msec());
}

fn handle_pointer_button<B: InputBackend>(state: &mut Aero7DwmState, event: B::PointerButtonEvent) {
    let button = event.button_code();
    let btn_state = event.state();
    let serial = SERIAL_COUNTER.next_serial();
    let out = state.primary_output_size();

    // Complete active resize or titlebar drag (committing Aero Snap if hovering an edge!)
    if btn_state == ButtonState::Released && button == BTN_LEFT {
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
    }

    if btn_state == ButtonState::Pressed && button == BTN_LEFT {
        // 1. Clicking inside Flip 3D confirms selection
        if state.flip3d.active {
            state.confirm_flip3d(serial);
            return;
        }

        // 2. Clicking inside open 2-Column Glass Start Menu
        if state.start_menu_open {
            match hit_test_start_menu(state.pointer_location, out) {
                StartMenuHit::LaunchIndex(idx) => {
                    state.start_menu_open = false;
                    if let Some(item) = START_MENU_ITEMS.get(idx) {
                        let argv: Vec<String> = item.command.iter().map(|s| (*s).to_string()).collect();
                        info!(label = item.label, "Launching app from native Aero7 Start Menu");
                        state.spawn_client_command(&argv);
                    }
                    return;
                }
                StartMenuHit::ShutdownExit => {
                    info!("Start Menu Shutdown/Exit clicked; exiting Aero7 DWM cleanly");
                    state.loop_signal.stop();
                    return;
                }
                StartMenuHit::InsideMenu => {
                    return;
                }
                StartMenuHit::Outside => {
                    state.start_menu_open = false;
                    // Fall through to let the click also interact with taskbar/windows
                }
            }
        }

        // 3. Interactive Bottom 50px Win7 Superbar (Start Orb / Window Pills / Show Desktop)
        let slots = state.compute_current_taskbar_slots();
        if let Some(tb_hit) = hit_test_taskbar(state.pointer_location, out, &slots) {
            match tb_hit {
                TaskbarHit::StartOrb => {
                    state.start_menu_open = !state.start_menu_open;
                    info!(open = state.start_menu_open, "Start Orb clicked");
                }
                TaskbarHit::ShowDesktop => {
                    state.toggle_show_desktop();
                }
                TaskbarHit::WindowSlot(key) => {
                    if let Some(win) = state.find_window_by_key(&key) {
                        let is_focused = state.focused_window_key().as_ref() == Some(&key);
                        if is_focused && !state.is_window_minimized(&win) {
                            state.minimize_window(&win);
                        } else {
                            state.focus_window(&win, serial);
                        }
                    }
                }
                TaskbarHit::EmptyBar => {}
            }
            return;
        }

        // 4. SSD glass frame hit regions (Close / Max / Min / 8-dir Resize / Titlebar drag / Focus)
        if let Some((win, geo, region)) = state.window_under_with_ssd(state.pointer_location) {
            state.focus_window(&win, serial);
            match region {
                SsdHitRegion::CloseButton => {
                    info!("SSD Aero7 Close button clicked");
                    state.close_window(&win);
                    return;
                }
                SsdHitRegion::MaximizeButton => {
                    info!("SSD Aero7 Maximize/Restore button clicked");
                    state.toggle_maximize_window(&win);
                    return;
                }
                SsdHitRegion::MinimizeButton => {
                    info!("SSD Aero7 Minimize button clicked");
                    state.minimize_window(&win);
                    return;
                }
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
        }
    }

    if let Some(pointer) = state.seat.get_pointer() {
        pointer.button(
            state,
            &ButtonEvent {
                button,
                state: btn_state,
                serial,
                time: event.time_msec(),
            },
        );
        pointer.frame(state);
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

    // Mouse wheel cycles hardware 3D Flip 3D cards when Flip 3D is open!
    if state.flip3d.active && vertical_amount.abs() > 0.1 {
        let n = state.space.elements().count();
        state.flip3d.cycle(if vertical_amount > 0.0 { 1 } else { -1 }, n);
        return;
    }

    let mut frame = AxisFrame::new(event.time_msec()).source(source);
    if horizontal_amount != 0.0 {
        frame = frame.value(Axis::Horizontal, horizontal_amount);
    }
    if vertical_amount != 0.0 {
        frame = frame.value(Axis::Vertical, vertical_amount);
    }
    if source == AxisSource::Finger {
        if event.amount(Axis::Horizontal) == Some(0.0) {
            frame = frame.stop(Axis::Horizontal);
        }
        if event.amount(Axis::Vertical) == Some(0.0) {
            frame = frame.stop(Axis::Vertical);
        }
    }

    if let Some(pointer) = state.seat.get_pointer() {
        pointer.axis(state, frame);
        pointer.frame(state);
    }
}

enum CompositorAction {
    Quit,
    CloseWindow,
    CycleFocus,
    ToggleFlip3d,
    Flip3dStep(isize),
    Flip3dConfirm,
    Flip3dCancel,
    ToggleStartMenu,
    ShowDesktop,
    SnapLeft,
    SnapRight,
    ToggleMaximize,
    RestoreOrMinimize,
    SpawnTerminal,
}

fn handle_keyboard<B: InputBackend>(state: &mut Aero7DwmState, event: B::KeyboardKeyEvent) {
    let serial = SERIAL_COUNTER.next_serial();
    let time = event.time_msec();
    let keycode = event.key_code();
    let key_state = event.state();
    let flip3d_active = state.flip3d.active;
    let menu_open = state.start_menu_open;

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
            if key_state != KeyState::Pressed {
                return FilterResult::Forward;
            }
            let sym = keysym_handle.modified_sym();

            // Active Flip 3D modal navigation
            if flip3d_active {
                if sym == Keysym::Escape {
                    return FilterResult::Intercept(CompositorAction::Flip3dCancel);
                }
                if sym == Keysym::Return || sym == Keysym::space {
                    return FilterResult::Intercept(CompositorAction::Flip3dConfirm);
                }
                if sym == Keysym::Tab || sym == Keysym::Right || sym == Keysym::Down {
                    return FilterResult::Intercept(CompositorAction::Flip3dStep(1));
                }
                if sym == Keysym::ISO_Left_Tab || sym == Keysym::Left || sym == Keysym::Up {
                    return FilterResult::Intercept(CompositorAction::Flip3dStep(-1));
                }
            }

            if menu_open && sym == Keysym::Escape {
                return FilterResult::Intercept(CompositorAction::ToggleStartMenu);
            }

            // Super+Q or Ctrl+Alt+Backspace -> clean exit
            if (modifiers.logo && (sym == Keysym::q || sym == Keysym::Q || sym == Keysym::Escape))
                || (modifiers.ctrl && modifiers.alt && sym == Keysym::BackSpace)
            {
                return FilterResult::Intercept(CompositorAction::Quit);
            }
            // Super+Tab -> Hardware 3D Flip 3D
            if modifiers.logo && (sym == Keysym::Tab || sym == Keysym::ISO_Left_Tab) {
                return FilterResult::Intercept(CompositorAction::ToggleFlip3d);
            }
            // Super+D -> Show Desktop (Win7 parity)
            if modifiers.logo && (sym == Keysym::d || sym == Keysym::D) {
                return FilterResult::Intercept(CompositorAction::ShowDesktop);
            }
            // Super+S -> Toggle Glass Start Menu
            if modifiers.logo && (sym == Keysym::s || sym == Keysym::S) {
                return FilterResult::Intercept(CompositorAction::ToggleStartMenu);
            }
            // Super+Left / Right / Up / Down -> Aero Snap & 2-stage Restore/Minimize
            if modifiers.logo && sym == Keysym::Left {
                return FilterResult::Intercept(CompositorAction::SnapLeft);
            }
            if modifiers.logo && sym == Keysym::Right {
                return FilterResult::Intercept(CompositorAction::SnapRight);
            }
            if modifiers.logo && sym == Keysym::Up {
                return FilterResult::Intercept(CompositorAction::ToggleMaximize);
            }
            if modifiers.logo && sym == Keysym::Down {
                return FilterResult::Intercept(CompositorAction::RestoreOrMinimize);
            }
            // Alt+F4 -> Close active window
            if modifiers.alt && sym == Keysym::F4 {
                return FilterResult::Intercept(CompositorAction::CloseWindow);
            }
            // Alt+Tab -> Cycle active window
            if modifiers.alt && (sym == Keysym::Tab || sym == Keysym::ISO_Left_Tab) {
                return FilterResult::Intercept(CompositorAction::CycleFocus);
            }
            // Super+Return -> Launch terminal
            if modifiers.logo && sym == Keysym::Return {
                return FilterResult::Intercept(CompositorAction::SpawnTerminal);
            }

            FilterResult::Forward
        },
    );

    if let Some(act) = action {
        match act {
            CompositorAction::Quit => {
                info!("Quit hotkey triggered; stopping Aero7 DWM cleanly");
                state.loop_signal.stop();
            }
            CompositorAction::CloseWindow => state.close_focused_window(),
            CompositorAction::CycleFocus => state.cycle_focus(serial),
            CompositorAction::ToggleFlip3d => state.toggle_flip3d(),
            CompositorAction::Flip3dStep(d) => {
                let n = state.space.elements().count();
                state.flip3d.cycle(d, n);
            }
            CompositorAction::Flip3dConfirm => state.confirm_flip3d(serial),
            CompositorAction::Flip3dCancel => state.flip3d.close(),
            CompositorAction::ToggleStartMenu => {
                state.start_menu_open = !state.start_menu_open;
            }
            CompositorAction::ShowDesktop => state.toggle_show_desktop(),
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
            CompositorAction::RestoreOrMinimize => {
                if let Some(top) = state.space.elements().last().cloned() {
                    state.restore_or_minimize_window(&top);
                }
            }
            CompositorAction::SpawnTerminal => {
                state.spawn_client_command(&["ptyxis".to_string(), "--standalone".to_string()]);
            }
        }
    }
}
