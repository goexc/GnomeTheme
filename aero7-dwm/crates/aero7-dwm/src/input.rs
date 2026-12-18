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
    desktop::{PopupKind, PopupManager, WindowSurface, layer_map_for_output},
    input::{
        SeatHandler,
        keyboard::{FilterResult, Keysym},
        pointer::{
            AxisFrame, ButtonEvent, CursorIcon, Focus as PointerFocusMode,
            GestureHoldBeginEvent, GestureHoldEndEvent, GesturePinchBeginEvent,
            GesturePinchEndEvent, GesturePinchUpdateEvent, GestureSwipeBeginEvent,
            GestureSwipeEndEvent, GestureSwipeUpdateEvent, GrabStartData as PointerGrabStartData,
            MotionEvent, PointerGrab, PointerInnerHandle, RelativeMotionEvent,
        },
    },
    utils::{Logical, Point, Rectangle, SERIAL_COUNTER, Serial, Size},
    wayland::{
        input_method::InputMethodSeat,
        shell::wlr_layer::Layer,
    },
};
use tracing::{debug, info};

use crate::{
    config::SsdHitRegion,
    render::{
        anim::AeroSnapZone,
        cursor::{cursor_icon_for_resize_edges, cursor_icon_for_ssd_region},
    },
    shell::{
        desktop::{ContextMenuAction, DesktopClickMods, DesktopContextMenu},
        flyouts::{ActiveFlyout, FlyoutAction, toast_rect},
        settings::resolve_bin_command,
        start_menu::{
            PowerMenuAction, StartMenuActivation, StartMenuHit, hit_test_start_menu,
            maybe_elevate_argv, resolve_place_command,
        },
        switchers::AltTabEntry,
        taskbar_state::{
            PeekBarHit, SuperbarHit, TaskbarDragReorder, TaskbarMenuAction, TaskbarPopupMenu,
            load_recent_files_for_app,
        },
        window_menu::WindowMenuAction,
    },
    state::Aero7DwmState,
    wm::{
        ActiveWindowResize, AeroWindowKey,
        layout::{
            clamp_point_to_outputs, compute_keyboard_move_or_resize_step,
            compute_keyboard_move_or_resize_step_clamped,
        },
    },
};

pub(crate) const BTN_LEFT: u32 = 0x110;
const BTN_RIGHT: u32 = 0x111;
const BTN_MIDDLE: u32 = 0x112;

/// Silent compositor-owned pointer grab installed whenever an interactive window move or resize
/// begins (Wayland `xdg_toplevel::move/resize`, XWayland `_NET_WM_MOVERESIZE`, or SSD drag/resize).
///
/// Replacing Smithay's implicit `ClickGrab` with `Focus::Clear` immediately:
///   1. Sends `wl_pointer::leave` (+ `wl_pointer::frame`) to the client so GTK4/Qt/Electron clears
///      its pressed-button modifier state (`GDK_BUTTON1_MASK`) and implicit widget grab cleanly.
///   2. Prevents Smithay's `ClickGrab` from staying permanently locked to the pre-resize/pre-move
///      surface origin when `handle_pointer_button` handles the matching button release.
///   3. Drains the matching physical button release from `PointerInternal::pressed_buttons` without
///      leaking an unpaired `wl_pointer::button(Released)` to any client, and unsets with
///      `restore_focus = false` so the compositor immediately re-enters the fresh hit-tested surface.
pub(crate) struct CompositorInteractiveGrab<D: SeatHandler + 'static = Aero7DwmState> {
    pub(crate) start_data: PointerGrabStartData<D>,
}

impl<D: SeatHandler + 'static> PointerGrab<D> for CompositorInteractiveGrab<D> {
    fn motion(
        &mut self,
        data: &mut D,
        handle: &mut PointerInnerHandle<'_, D>,
        _focus: Option<(<D as SeatHandler>::PointerFocus, Point<f64, Logical>)>,
        event: &MotionEvent,
    ) {
        handle.motion(data, None, event);
    }

    fn relative_motion(
        &mut self,
        _data: &mut D,
        _handle: &mut PointerInnerHandle<'_, D>,
        _focus: Option<(<D as SeatHandler>::PointerFocus, Point<f64, Logical>)>,
        _event: &RelativeMotionEvent,
    ) {
    }

    fn button(
        &mut self,
        data: &mut D,
        handle: &mut PointerInnerHandle<'_, D>,
        event: &ButtonEvent,
    ) {
        if event.state == ButtonState::Released
            && (event.button == self.start_data.button || handle.current_pressed().is_empty())
        {
            handle.unset_grab(self, data, event.serial, event.time, false);
        }
    }

    fn axis(
        &mut self,
        _data: &mut D,
        _handle: &mut PointerInnerHandle<'_, D>,
        _details: AxisFrame,
    ) {
    }

    fn frame(
        &mut self,
        data: &mut D,
        handle: &mut PointerInnerHandle<'_, D>,
    ) {
        handle.frame(data);
    }

    fn gesture_swipe_begin(
        &mut self,
        _data: &mut D,
        _handle: &mut PointerInnerHandle<'_, D>,
        _event: &GestureSwipeBeginEvent,
    ) {
    }

    fn gesture_swipe_update(
        &mut self,
        _data: &mut D,
        _handle: &mut PointerInnerHandle<'_, D>,
        _event: &GestureSwipeUpdateEvent,
    ) {
    }

    fn gesture_swipe_end(
        &mut self,
        _data: &mut D,
        _handle: &mut PointerInnerHandle<'_, D>,
        _event: &GestureSwipeEndEvent,
    ) {
    }

    fn gesture_pinch_begin(
        &mut self,
        _data: &mut D,
        _handle: &mut PointerInnerHandle<'_, D>,
        _event: &GesturePinchBeginEvent,
    ) {
    }

    fn gesture_pinch_update(
        &mut self,
        _data: &mut D,
        _handle: &mut PointerInnerHandle<'_, D>,
        _event: &GesturePinchUpdateEvent,
    ) {
    }

    fn gesture_pinch_end(
        &mut self,
        _data: &mut D,
        _handle: &mut PointerInnerHandle<'_, D>,
        _event: &GesturePinchEndEvent,
    ) {
    }

    fn gesture_hold_begin(
        &mut self,
        _data: &mut D,
        _handle: &mut PointerInnerHandle<'_, D>,
        _event: &GestureHoldBeginEvent,
    ) {
    }

    fn gesture_hold_end(
        &mut self,
        _data: &mut D,
        _handle: &mut PointerInnerHandle<'_, D>,
        _event: &GestureHoldEndEvent,
    ) {
    }

    fn start_data(&self) -> &PointerGrabStartData<D> {
        &self.start_data
    }

    fn unset(&mut self, _data: &mut D) {}
}

impl Aero7DwmState {
    /// Take compositor ownership of pointer input for an interactive move/resize operation.
    /// Replaces any active `ClickGrab` and immediately sends `wl_pointer::leave` (+ `frame`)
    /// so clients clear implicit button grabs cleanly.
    pub fn capture_pointer_for_interactive_op(&mut self, button: u32, serial: Serial) {
        if let Some(pointer) = self.seat.get_pointer() {
            let start_data = PointerGrabStartData {
                focus: None,
                button,
                location: self.pointer_location,
            };
            pointer.set_grab(
                self,
                CompositorInteractiveGrab { start_data },
                serial,
                PointerFocusMode::Clear,
            );
            pointer.frame(self);
        }
    }

    /// Complete a pointer-driven interactive move/resize on physical button release:
    /// drains `button` from Smithay's `pressed_buttons` and unsets `CompositorInteractiveGrab`
    /// without restoring stale pre-resize `pending_focus`.
    pub fn release_interactive_pointer_grab(&mut self, button: u32, serial: Serial, time_msec: u32) {
        if let Some(pointer) = self.seat.get_pointer() {
            let is_interactive = pointer
                .with_grab(|_, g| g.is::<CompositorInteractiveGrab>())
                .unwrap_or(false);
            if is_interactive {
                pointer.button(
                    self,
                    &ButtonEvent {
                        button,
                        state: ButtonState::Released,
                        serial,
                        time: time_msec,
                    },
                );
                pointer.frame(self);
            }
            // Safety net in case a secondary button was also held or an unexpected ClickGrab remained.
            let still_interactive = pointer
                .with_grab(|_, g| g.is::<CompositorInteractiveGrab>())
                .unwrap_or(false);
            if still_interactive {
                pointer.unset_grab(self, serial, time_msec);
            }
        }
    }

    /// Unset `CompositorInteractiveGrab` if currently active (used on session lock or keyboard-driven
    /// Move/Size completion when no physical pointer button is held).
    pub fn unset_interactive_pointer_grab_if_active(&mut self, serial: Serial, time_msec: u32) {
        if let Some(pointer) = self.seat.get_pointer() {
            let is_interactive = pointer
                .with_grab(|_, g| g.is::<CompositorInteractiveGrab>())
                .unwrap_or(false);
            if is_interactive {
                pointer.unset_grab(self, serial, time_msec);
                pointer.motion(
                    self,
                    None,
                    &MotionEvent {
                        location: self.pointer_location,
                        serial,
                        time: time_msec,
                    },
                );
                pointer.frame(self);
            }
        }
    }
}

/// Clear any stale client Wayland pointer focus whenever a compositor shell overlay opens or captures motion.
fn clear_client_pointer_focus(state: &mut Aero7DwmState, time_msec: u32) {
    if let Some(pointer) = state.seat.get_pointer() {
        if pointer.current_focus().is_some() {
            let serial = SERIAL_COUNTER.next_serial();
            pointer.motion(
                state,
                None,
                &MotionEvent {
                    location: state.pointer_location,
                    serial,
                    time: time_msec,
                },
            );
            pointer.frame(state);
        }
    }
}

pub fn process_input_event<B: InputBackend>(state: &mut Aero7DwmState, event: InputEvent<B>) {
    match &event {
        // Pure pointer motion updates cursor position WITHOUT invalidating cached blur FBOs
        // unless `update_pointer_focus_and_motion` actually mutates hover/drag/window visuals!
        InputEvent::PointerMotion { .. } | InputEvent::PointerMotionAbsolute { .. } => {
            state.notify_user_activity_cursor_only();
        }
        _ => {
            state.notify_user_activity();
        }
    }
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

/// Resolve the target output name & global origin for lockscreen pointer routing on multi-monitor setups.
/// Passing `origin` to Smithay's `pointer.motion(under = Some((wl_surface, origin)))` automatically
/// delivers output-local `(pointer_location - out_geo.loc)` coordinates to that monitor's `LockSurface`.
pub fn lockscreen_output_origin_for_pointer(
    pointer: Point<f64, smithay::utils::Logical>,
    outputs: &[(String, Rectangle<i32, smithay::utils::Logical>)],
) -> Option<(String, Point<f64, smithay::utils::Logical>)> {
    if outputs.is_empty() {
        return None;
    }
    let px = pointer.x.floor() as i32;
    let py = pointer.y.floor() as i32;
    if let Some((name, geo)) = outputs.iter().find(|(_, r)| {
        px >= r.loc.x
            && px < r.loc.x + r.size.w
            && py >= r.loc.y
            && py < r.loc.y + r.size.h
    }) {
        return Some((name.clone(), geo.loc.to_f64()));
    }
    outputs
        .iter()
        .min_by(|(_, a), (_, b)| {
            let da = {
                let cx = pointer.x.clamp(a.loc.x as f64, (a.loc.x + a.size.w) as f64);
                let cy = pointer.y.clamp(a.loc.y as f64, (a.loc.y + a.size.h) as f64);
                (pointer.x - cx).powi(2) + (pointer.y - cy).powi(2)
            };
            let db = {
                let cx = pointer.x.clamp(b.loc.x as f64, (b.loc.x + b.size.w) as f64);
                let cy = pointer.y.clamp(b.loc.y as f64, (b.loc.y + b.size.h) as f64);
                (pointer.x - cx).powi(2) + (pointer.y - cy).powi(2)
            };
            da.total_cmp(&db)
        })
        .map(|(name, geo)| (name.clone(), geo.loc.to_f64()))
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
        let outputs: Vec<(String, Rectangle<i32, smithay::utils::Logical>)> = state
            .space
            .outputs()
            .filter_map(|o| Some((o.name(), state.space.output_geometry(o)?)))
            .collect();
        let lock_under = lockscreen_output_origin_for_pointer(state.pointer_location, &outputs)
            .and_then(|(out_name, origin)| {
                state
                    .session_lock
                    .surface_for_output(&out_name)
                    .map(|s| (s.wl_surface().clone(), origin))
            })
            .or_else(|| {
                outputs.iter().find_map(|(out_name, geo)| {
                    state
                        .session_lock
                        .surface_for_output(out_name)
                        .map(|s| (s.wl_surface().clone(), geo.loc.to_f64()))
                })
            })
            .or_else(|| {
                state
                    .session_lock
                    .first_surface()
                    .map(|s| (s.wl_surface().clone(), Point::from((0.0, 0.0))))
            });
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

    // 1. Live Volume slider drag inside Volume Flyout (quiet while dragging; ding plays on release!)
    if state.shell.flyout.volume_dragging && state.shell.flyout.active == Some(ActiveFlyout::Volume) {
        let vr = ActiveFlyout::Volume.panel_rect(out, bar_h, edge);
        let pct = crate::shell::flyouts::FlyoutState::volume_from_pointer_y(vr, state.pointer_location.y);
        if pct != state.shell.dbus_bridge.audio.volume_pct {
            state.shell.dbus_bridge.send_set_volume(pct);
            state.mark_dirty();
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
            state.mark_dirty();
        }
        state.shell.superbar.drag_reorder = Some(drag);
        return;
    }

    // 3. Active 8-direction SSD border resize (respecting ICCCM / XDG min_size & max_size constraints)
    if let Some(res) = state.active_resize.clone() {
        state.mark_dirty();
        state.compositor_cursor_override = cursor_icon_for_resize_edges(res.edges);
        let dx = (state.pointer_location.x - res.start_pointer.x).round() as i32;
        let dy = (state.pointer_location.y - res.start_pointer.y).round() as i32;
        let (min_w, min_h, max_w, max_h) = Aero7DwmState::window_key(&res.window)
            .and_then(|k| state.window_meta.get(&k))
            .map(|m| {
                let min_w = m.min_size.filter(|s| s.w > 0).map(|s| s.w.max(120)).unwrap_or(260);
                let min_h = m.min_size.filter(|s| s.h > 0).map(|s| s.h.max(96)).unwrap_or(160);
                let max_w = m.max_size.filter(|s| s.w > 0).map(|s| s.w.max(min_w)).unwrap_or(i32::MAX);
                let max_h = m.max_size.filter(|s| s.h > 0).map(|s| s.h.max(min_h)).unwrap_or(i32::MAX);
                (min_w, min_h, max_w, max_h)
            })
            .unwrap_or((260, 160, i32::MAX, i32::MAX));
        let mut nx = res.start_rect.loc.x;
        let mut ny = res.start_rect.loc.y;
        let mut nw = res.start_rect.size.w;
        let mut nh = res.start_rect.size.h;
        if res.edges.right {
            nw = (res.start_rect.size.w + dx).clamp(min_w, max_w);
        }
        if res.edges.left {
            let new_w = (res.start_rect.size.w - dx).clamp(min_w, max_w);
            nx = res.start_rect.loc.x + (res.start_rect.size.w - new_w);
            nw = new_w;
        }
        if res.edges.bottom {
            nh = (res.start_rect.size.h + dy).clamp(min_h, max_h);
        }
        if res.edges.top {
            let new_h = (res.start_rect.size.h - dy).clamp(min_h, max_h);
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

    // 3b. TB2-14: Unlocked bottom Superbar edge-drag multi-row resize (1..=3 rows)
    if state.shell.superbar.resizing_height {
        state.compositor_cursor_override = Some(CursorIcon::NsResize);
        let desired_h = (out.h as f64 - state.pointer_location.y).round() as i32;
        let rows = if desired_h >= 118 {
            3
        } else if desired_h >= 72 {
            2
        } else {
            1
        };
        if state.shell.settings.taskbar_rows != rows {
            state.shell.settings.taskbar_rows = rows;
            state.damage.mark_dirty();
        }
        return;
    }

    // 4. Active SSD titlebar drag + drag-down unmaximize (DWM2-20) + live Aero Shake (DWM2-22) + Aero Snap ripple (DWM2-19)
    if let Some(mut drag) = state.active_drag.take() {
        state.mark_dirty();
        state.compositor_cursor_override = Some(CursorIcon::Grabbing);
        let dist_sq = (state.pointer_location.x - drag.start_pointer.x).powi(2)
            + (state.pointer_location.y - drag.start_pointer.y).powi(2);

        // DWM2-20: Pulling a maximized or Aero-snapped window away (>= 12px) restores its saved rect
        // anchored at the exact horizontal cursor ratio (`cursor_ratio_x`).
        if drag.grab_was_maximized_or_snapped && dist_sq >= 144.0 {
            drag.grab_was_maximized_or_snapped = false;
            if let Some(key) = Aero7DwmState::window_key(&drag.window) {
                let restore = state
                    .window_meta
                    .get_mut(&key)
                    .and_then(|m| m.normal_rect.or_else(|| m.saved_rect.take()))
                    .unwrap_or_else(|| Rectangle::new(Point::from((140, 100)), Size::from((920, 600))));
                let uses_ssd = state.window_uses_ssd(&drag.window);
                let top_off = if uses_ssd { crate::config::AERO_TITLEBAR_H_PX } else { 0 };
                let bezel = if uses_ssd { crate::config::AERO_BEZEL_PX } else { 0 };
                let restored_outer_w = restore.size.w + bezel * 2;
                let new_x = (state.pointer_location.x - restored_outer_w as f64 * drag.cursor_ratio_x).round() as i32 + bezel;
                let new_y = (state.pointer_location.y - (top_off as f64 * 0.5)).round() as i32 + top_off;
                let restored_rect = Rectangle::new(Point::from((new_x, new_y)), restore.size);
                state.apply_window_rect(&drag.window, restored_rect, false, None);
                if let Some(meta) = state.window_meta.get_mut(&key) {
                    meta.anim = None; // Immediate cursor-locked unmaximize during drag
                }
                drag.start_pointer = state.pointer_location;
                drag.start_loc = restored_rect.loc;
            }
        }

        let cursor_speed = ((state.pointer_location.x - drag.last_pointer.x)
            .hypot(state.pointer_location.y - drag.last_pointer.y)) as f32;
        drag.last_pointer = state.pointer_location;

        if !drag.grab_was_maximized_or_snapped {
            let dx = (state.pointer_location.x - drag.start_pointer.x).round() as i32;
            let dy = (state.pointer_location.y - drag.start_pointer.y).round() as i32;
            let new_loc = Point::from((drag.start_loc.x + dx, drag.start_loc.y + dy));
            if let Some(x11) = drag.window.x11_surface() {
                let _ = x11.configure(Rectangle::new(new_loc, x11.geometry().size));
            }
            state.space.map_element(drag.window.clone(), new_loc, false);

            // DWM2-22: Detect rapid horizontal back-and-forth Aero Shake during drag
            if drag.shake.feed(state.pointer_location.x, Instant::now()) {
                state.toggle_aero_shake();
            }

            // DWM2-19 + Track 1A: Multi-monitor inner-edge sticky snap barrier (Win7 MouseMonitorEscapeSpeed)
            let mon_geo = state.output_geometry_at(state.pointer_location);
            let all_mons = state.all_output_rects();
            let local_pt = Point::from((
                state.pointer_location.x - mon_geo.loc.x as f64,
                state.pointer_location.y - mon_geo.loc.y as f64,
            ));
            let next_snap = if state.can_maximize_window(&drag.window)
                && !state.is_window_fixed_size(&drag.window)
            {
                AeroSnapZone::detect_at_edge_multimon(local_pt, mon_geo, &all_mons, cursor_speed as f64)
            } else {
                None
            };
            if next_snap != state.snap_preview {
                if next_snap.is_some() {
                    let pt = Point::from((
                        state.pointer_location.x.round() as i32,
                        state.pointer_location.y.round() as i32,
                    ));
                    if state.snap_ripples.len() >= 4 {
                        state.snap_ripples.remove(0);
                    }
                    state.snap_ripples.push(crate::render::anim::SnapRippleEffect::new(pt));
                    state.snap_preview_origin = pt;
                    state.snap_preview_progress = 0.0;
                }
                state.snap_preview = next_snap;
            }
        }
        state.active_drag = Some(drag);
        return;
    }

    // 5. Desktop rubber-band selection drag
    if state.shell.desktop.rubber_band.is_some() {
        state.shell.desktop.update_rubber_band(state.pointer_location);
        state.mark_dirty();
        return;
    }

    // 6. Popup / context menus hover tracking (clear stale client pointer focus cleanly!)
    if let Some(ref mut wmenu) = state.shell.window_menu {
        let next = wmenu.hit_index(state.pointer_location);
        if next != wmenu.hovered_idx {
            wmenu.hovered_idx = next;
            state.mark_dirty();
        }
        clear_client_pointer_focus(state, time_msec);
        return;
    }
    if let Some(ref mut ctx) = state.shell.context_menu {
        let next = ctx.hit_index(state.pointer_location);
        if next != ctx.hovered_idx {
            ctx.hovered_idx = next;
            state.mark_dirty();
        }
        clear_client_pointer_focus(state, time_msec);
        return;
    }
    if let Some(ref mut tbm) = state.shell.superbar.popup_menu {
        let next = tbm.hit_index(state.pointer_location);
        if next != tbm.hovered_idx {
            tbm.hovered_idx = next;
            state.mark_dirty();
        }
        clear_client_pointer_focus(state, time_msec);
        return;
    }

    // 7. Superbar hover + Aero Peek multi-window bar, contiguous hit-bridge & 300ms grace timer
    let groups = state.compute_superbar_groups();
    let peek_layout = state.current_peek_bar_layout(&groups);
    let in_peek_bar = peek_layout
        .as_ref()
        .map(|p| p.hit_test(state.pointer_location) != PeekBarHit::Outside)
        .unwrap_or(false);
    if in_peek_bar {
        state.peek_leave_deadline = None;
        let next_wf = peek_layout
            .as_ref()
            .and_then(|p| p.hovered_wireframe_target(state.pointer_location));
        if state
            .shell
            .superbar
            .step_peek_card_dwell(next_wf, Instant::now())
        {
            state.mark_dirty();
        }
        clear_client_pointer_focus(state, time_msec);
        return;
    } else if state.shell.superbar.peek_wireframe_window.is_some()
        || state.shell.superbar.peek_wireframe_candidate.is_some()
    {
        state.shell.superbar.peek_wireframe_window = None;
        state.shell.superbar.peek_wireframe_candidate = None;
        state.mark_dirty();
    }

    // Contiguous hit-bridge spanning the 8px gap between hovered Superbar tile and Peek Bar!
    let in_peek_bridge = peek_layout
        .as_ref()
        .map(|p| {
            let bar = state.shell.superbar.bar_rect(out, &state.shell.settings);
            let px = state.pointer_location.x.floor() as i32;
            let py = state.pointer_location.y.floor() as i32;
            let x0 = p.bar_rect.loc.x;
            let x1 = p.bar_rect.loc.x + p.bar_rect.size.w;
            let y0 = p.bar_rect.loc.y.min(bar.loc.y);
            let y1 = (p.bar_rect.loc.y + p.bar_rect.size.h).max(bar.loc.y + bar.size.h);
            px >= x0 && px <= x1 && py >= y0 && py <= y1
        })
        .unwrap_or(false);

    if !state.shell.start_menu.open && state.shell.flyout.active.is_none() && !state.flip3d.active {
        match state.shell.superbar.hit_test(state.pointer_location, out, &state.shell.settings, &groups) {
            Some(SuperbarHit::GroupButton(idx)) => {
                if let Some(g) = groups.get(idx) {
                    let next = if g.is_running() {
                        Some(g.group_id.clone())
                    } else {
                        None
                    };
                    state.peek_leave_deadline = None;
                    if next != state.shell.superbar.hovered_group_id {
                        state.shell.superbar.hovered_group_id = next;
                        state.mark_dirty();
                    }
                }
            }
            _ => {
                if state.shell.superbar.hovered_group_id.is_some() {
                    if in_peek_bridge {
                        state.peek_leave_deadline = None;
                    } else if state.peek_leave_deadline.is_none() {
                        state.peek_leave_deadline =
                            Some(Instant::now() + std::time::Duration::from_millis(300));
                    }
                }
            }
        }
    }

    if state.flip3d.active
        || state.shell.start_menu.open
        || state.shell.alttab.active
        || state.shell.winp.active
        || state.shell.flyout.active.is_some()
    {
        state.compositor_cursor_override = Some(CursorIcon::Default);
        clear_client_pointer_focus(state, time_msec);
        if state.shell.start_menu.open || state.shell.flyout.active.is_some() {
            // Start Menu / Flyout hover rows react to cursor movement
            state.mark_dirty();
        }
        return;
    }

    let on_superbar = state
        .shell
        .superbar
        .hit_test(state.pointer_location, out, &state.shell.settings, &groups)
        .is_some();

    let prev_cursor_override = state.compositor_cursor_override;
    let outbound_dnd_active = state.desktop_dnd.outgoing.is_some();
    let under = if on_superbar {
        if !outbound_dnd_active {
            state.compositor_cursor_override = Some(CursorIcon::Default);
        }
        None
    } else if let Some(hit) = client_surface_under(state, state.pointer_location) {
        if !outbound_dnd_active {
            let ssd_override = state
                .window_under_with_ssd(state.pointer_location)
                .and_then(|(_, _, region)| cursor_icon_for_ssd_region(region));
            state.compositor_cursor_override = ssd_override;
        }
        Some(hit)
    } else {
        if !outbound_dnd_active {
            let ssd_override = state
                .window_under_with_ssd(state.pointer_location)
                .and_then(|(_, _, region)| cursor_icon_for_ssd_region(region));
            state.compositor_cursor_override = ssd_override.or(Some(CursorIcon::Default));
        }
        None
    };

    // Round 4: Inbound Wayland client DnD hovering over Desktop -> show drop cursor & pre-fetch text/uri-list
    if state.desktop_dnd.client_source.is_some() && under.is_none() && !on_superbar {
        let ctrl_held = state
            .seat
            .get_keyboard()
            .map(|k| k.modifier_state().ctrl)
            .unwrap_or(false);
        state.hover_client_dnd_over_desktop(ctrl_held);
        if state.desktop_dnd.client_offers_uri_list {
            let act = crate::state::choose_desktop_dnd_action(
                state.desktop_dnd.client_actions,
                ctrl_held,
            );
            state.compositor_cursor_override = Some(
                if act
                    == smithay::reexports::wayland_server::protocol::wl_data_device_manager::DndAction::Copy
                {
                    CursorIcon::Copy
                } else {
                    CursorIcon::Move
                },
            );
        }
    }

    // Round 4: Outbound Desktop icon drag -> hand off to real Wayland ServerDnDGrab when crossing
    // over a mapped client window (while preserving free-repositioning when dropped on Desktop!)
    let serial = SERIAL_COUNTER.next_serial();
    if let Some(drag) = state.shell.desktop.active_drag.clone() {
        let dist = (state.pointer_location.x - drag.start_pointer.x)
            .hypot(state.pointer_location.y - drag.start_pointer.y);
        if state.desktop_dnd.outgoing.is_none() && dist > 12.0 && under.is_some() {
            let paths = state.shell.desktop.dragged_filesystem_paths(&drag);
            if !paths.is_empty() {
                state.start_outbound_desktop_dnd(paths, drag.start_pointer, serial);
            }
        }
        if let Some(ref mut out_dnd) = state.desktop_dnd.outgoing {
            out_dnd.pointer_over_desktop = under.is_none() && !on_superbar;
            if out_dnd.pointer_over_desktop {
                state.compositor_cursor_override = Some(CursorIcon::Grabbing);
            }
        } else if dist > 12.0 && under.is_none() && !on_superbar {
            state.compositor_cursor_override = Some(CursorIcon::Grabbing);
        }
    }

    if state.compositor_cursor_override != prev_cursor_override {
        // Cursor icon shape changed; cursor plane still updates without re-blurring scene!
        state.damage.mark_cursor_dirty();
    }
    let prev_desk_gen = state.shell.desktop.generation;
    if under.is_none() && state.shell.superbar.hovered_group_id.is_none() {
        state.shell.desktop.update_hover(state.pointer_location);
    } else if state.shell.desktop.hovered_idx.is_some() {
        state.shell.desktop.hovered_idx = None;
        state.shell.desktop.generation = state.shell.desktop.generation.wrapping_add(1);
    }
    if state.shell.desktop.generation != prev_desk_gen {
        state.mark_dirty();
    }

    if let Some(pointer) = state.seat.get_pointer() {
        pointer.motion(state, under, &MotionEvent { location: state.pointer_location, serial, time: time_msec });
        if let Some((delta, delta_unaccel, utime)) = rel_delta {
            pointer.relative_motion(state, None, &RelativeMotionEvent { delta, delta_unaccel, utime });
        }
        pointer.frame(state);
    }
}

/// Compute the screen-space origin of a window's root `wl_surface` buffer `(0, 0)`.
/// Matches `render/mod.rs` (`local_loc - win.geometry().loc`) and Smithay's `Space::element_under`
/// (`Element::render_location() = location - geometry().loc`), ensuring GTK4 CSD windows with
/// non-zero `xdg_surface.set_window_geometry` shadow margins align pixel-for-pixel with pointer input.
#[inline]
pub(crate) fn window_surface_render_origin(
    space_loc: Point<i32, smithay::utils::Logical>,
    window_geo_loc: Point<i32, smithay::utils::Logical>,
) -> Point<i32, smithay::utils::Logical> {
    space_loc - window_geo_loc
}

/// Check whether `pt` falls inside an `xdg_popup`'s visible geometry rectangle
/// (anchored at `win_loc + pop_offset` with size `pop_geo.size`, independent of CSD shadow inset `pop_geo.loc`).
#[inline]
pub(crate) fn point_in_popup_visible_geometry(
    pt: Point<f64, smithay::utils::Logical>,
    win_loc: Point<i32, smithay::utils::Logical>,
    pop_offset: Point<i32, smithay::utils::Logical>,
    pop_geo: Rectangle<i32, smithay::utils::Logical>,
) -> bool {
    let vis_origin = win_loc + pop_offset;
    let rel = pt - vis_origin.to_f64();
    rel.x >= 0.0
        && rel.y >= 0.0
        && rel.x <= pop_geo.size.w as f64
        && rel.y <= pop_geo.size.h as f64
}

/// Find the topmost interactive client surface under `pt`, properly honoring:
/// 1. `wlr-layer-shell` Overlay & Top surfaces,
/// 2. Unclipped XDG popups rooted on visible windows (menus extending outside parent window bbox!),
/// 3. Top-to-bottom visible windows skipping minimized windows cleanly,
/// 4. `wlr-layer-shell` Bottom & Background fallback surfaces.
fn client_surface_under(
    state: &Aero7DwmState,
    pt: Point<f64, smithay::utils::Logical>,
) -> Option<(
    smithay::reexports::wayland_server::protocol::wl_surface::WlSurface,
    Point<f64, smithay::utils::Logical>,
)> {
    // 1. External wlr-layer-shell Overlay/Top layers
    for output in state.space.outputs() {
        let Some(out_geo) = state.space.output_geometry(output) else {
            continue;
        };
        let rel_out = pt - out_geo.loc.to_f64();
        let layer_map = layer_map_for_output(output);
        for layer in layer_map
            .layers_on(Layer::Overlay)
            .chain(layer_map.layers_on(Layer::Top))
        {
            if let Some(geo) = layer_map.layer_geometry(layer) {
                if let Some((surf, offset)) = layer.surface_under(
                    rel_out - geo.loc.to_f64(),
                    smithay::desktop::WindowSurfaceType::ALL,
                ) {
                    return Some((surf, (out_geo.loc + geo.loc + offset).to_f64()));
                }
            }
        }
    }

    // 2. Visible windows (top-to-bottom), skipping minimized windows and checking popups unclipped first!
    for win in state.space.elements().rev() {
        if state.is_window_minimized(win) {
            continue;
        }
        let Some(loc) = state.space.element_location(win) else {
            continue;
        };
        let render_loc = window_surface_render_origin(loc, win.geometry().loc);
        let rel = pt - render_loc.to_f64();
        if let Some(root_wl) = Aero7DwmState::window_wl_surface(win) {
            let popups: Vec<(PopupKind, Point<i32, smithay::utils::Logical>)> =
                PopupManager::popups_for_surface(&root_wl).collect();
            for (popup, pop_offset) in popups.into_iter().rev() {
                let pop_origin = loc + pop_offset - popup.geometry().loc;
                let pop_rel = pt - pop_origin.to_f64();
                if let Some((surf, sub_off)) = smithay::backend::renderer::utils::with_renderer_surface_state(
                    popup.wl_surface(),
                    |_| (),
                )
                .and_then(|()| {
                    smithay::desktop::utils::under_from_surface_tree(
                        popup.wl_surface(),
                        pop_rel,
                        (0, 0),
                        smithay::desktop::WindowSurfaceType::ALL,
                    )
                }) {
                    return Some((surf, (pop_origin + sub_off).to_f64()));
                }
            }
        }
        if let Some((surf, surf_offset)) =
            win.surface_under(rel, smithay::desktop::WindowSurfaceType::ALL)
        {
            return Some((surf, (render_loc + surf_offset).to_f64()));
        }
    }

    // 3. wlr-layer-shell Bottom/Background fallback layers
    for output in state.space.outputs() {
        let Some(out_geo) = state.space.output_geometry(output) else {
            continue;
        };
        let rel_out = pt - out_geo.loc.to_f64();
        let layer_map = layer_map_for_output(output);
        for layer in layer_map
            .layers_on(Layer::Bottom)
            .chain(layer_map.layers_on(Layer::Background))
        {
            if let Some(geo) = layer_map.layer_geometry(layer) {
                if let Some((surf, offset)) = layer.surface_under(
                    rel_out - geo.loc.to_f64(),
                    smithay::desktop::WindowSurfaceType::ALL,
                ) {
                    return Some((surf, (out_geo.loc + geo.loc + offset).to_f64()));
                }
            }
        }
    }

    None
}

/// Returns true if `pt` lands inside any currently grabbed `xdg_popup` surface tree.
fn pointer_hits_active_popup_grab(
    state: &Aero7DwmState,
    pt: Point<f64, smithay::utils::Logical>,
) -> bool {
    let grabbed_surfaces: Vec<_> = state
        .active_popup_grabs
        .iter()
        .filter(|p| p.alive())
        .map(|p| p.wl_surface().clone())
        .collect();
    if grabbed_surfaces.is_empty() {
        return false;
    }
    for win in state.space.elements().rev() {
        if state.is_window_minimized(win) {
            continue;
        }
        let Some(loc) = state.space.element_location(win) else {
            continue;
        };
        let Some(root_wl) = Aero7DwmState::window_wl_surface(win) else {
            continue;
        };
        for (popup, pop_offset) in PopupManager::popups_for_surface(&root_wl) {
            if !grabbed_surfaces.iter().any(|s| s == popup.wl_surface()) {
                continue;
            }
            if point_in_popup_visible_geometry(pt, loc, pop_offset, popup.geometry()) {
                return true;
            }
        }
    }
    false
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
        ContextMenuAction::ViewLarge => {
            state.shell.desktop.set_icon_size(crate::shell::desktop::DesktopIconSize::Large);
        }
        ContextMenuAction::ViewMedium => {
            state.shell.desktop.set_icon_size(crate::shell::desktop::DesktopIconSize::Medium);
        }
        ContextMenuAction::ViewSmall => {
            state.shell.desktop.set_icon_size(crate::shell::desktop::DesktopIconSize::Small);
        }
        ContextMenuAction::ToggleAutoArrange => {
            state.shell.desktop.toggle_auto_arrange();
        }
        ContextMenuAction::ToggleAlignToGrid => {
            state.shell.desktop.toggle_align_to_grid();
        }
        ContextMenuAction::SortByName => {
            state.shell.desktop.sort_icons(false, out);
        }
        ContextMenuAction::SortByType => {
            state.shell.desktop.sort_icons(true, out);
        }
        ContextMenuAction::Paste => {
            state.shell.desktop.paste_clipboard(out);
        }
        ContextMenuAction::NewFolder => {
            let lang = state.shell.settings.language;
            state.shell.desktop.create_new_folder(lang);
        }
        ContextMenuAction::NewTextDocument => {
            let lang = state.shell.settings.language;
            state.shell.desktop.create_new_text_file(lang);
        }
        ContextMenuAction::DisplaySettings => {
            state.spawn_client_command(&[resolve_bin_command("aero7-control-panel"), "--page".into(), "display".into()]);
        }
        ContextMenuAction::Gadgets => {
            state.spawn_client_command(&[resolve_bin_command("aero7-gadgets")]);
        }
        ContextMenuAction::Personalize => {
            state.spawn_client_command(&[resolve_bin_command("aero7-control-panel"), "--page".into(), "personalize".into()]);
        }
        ContextMenuAction::OpenTerminal => {
            let home = crate::shell::settings::user_home_dir();
            let desktop = home.join("Desktop");
            let cwd = if desktop.is_dir() { desktop } else { home };
            state.spawn_client_command(&[
                resolve_bin_command("aero7-cmd"),
                "--cwd".into(),
                cwd.to_string_lossy().into_owned(),
            ]);
        }
        ContextMenuAction::IconOpen => {
            for argv in state.shell.desktop.launch_selected_commands() {
                state.spawn_client_command(&argv);
            }
        }
        ContextMenuAction::EmptyRecycleBin => {
            if state.shell.desktop.empty_recycle_bin() > 0 {
                crate::shell::flyouts::play_aero7_sound("trash-empty");
            }
        }
        ContextMenuAction::IconCut => {
            state.shell.desktop.copy_or_cut_selected(true);
        }
        ContextMenuAction::IconCopy => {
            state.shell.desktop.copy_or_cut_selected(false);
        }
        ContextMenuAction::IconDelete => {
            state.shell.desktop.delete_selected(false);
        }
        ContextMenuAction::IconRename => {
            state.shell.desktop.begin_rename_selected();
        }
        ContextMenuAction::IconProperties => {
            if let Some(argv) = state.shell.desktop.properties_cmd_for_selected() {
                state.spawn_client_command(&argv);
            }
        }
    }
    state.mark_dirty();
}

fn execute_window_menu_action(
    state: &mut Aero7DwmState,
    window_key: &AeroWindowKey,
    act: WindowMenuAction,
) {
    let Some(win) = state.find_window_by_key(window_key) else {
        return;
    };
    match act {
        WindowMenuAction::Restore | WindowMenuAction::Maximize => {
            state.toggle_maximize_window(&win);
        }
        WindowMenuAction::Minimize => state.minimize_window(&win),
        WindowMenuAction::Close => state.close_window(&win),
        WindowMenuAction::Move => {
            state.begin_window_drag_ex(win, true);
        }
        WindowMenuAction::Size => {
            if state.is_window_fixed_size(&win) {
                return;
            }
            if let Some(loc) = state.space.element_location(&win) {
                let sz = win.geometry().size;
                let is_max = state.is_window_maximized(&win);
                let snapped = Aero7DwmState::window_key(&win)
                    .and_then(|k| state.window_meta.get(&k))
                    .and_then(|m| m.snapped);
                state.set_window_resizing(&win, true);
                state.active_resize = Some(ActiveWindowResize::new(
                    win,
                    crate::config::ResizeEdges {
                        left: false,
                        right: true,
                        top: false,
                        bottom: true,
                    },
                    state.pointer_location,
                    Rectangle::new(loc, sz),
                    is_max,
                    snapped,
                    true,
                ));
            }
        }
    }
}

fn execute_taskbar_menu_action(state: &mut Aero7DwmState, action: TaskbarMenuAction) {
    match action {
        TaskbarMenuAction::OpenRecentFile(path) => {
            state.spawn_client_command(&["xdg-open".into(), path]);
        }
        TaskbarMenuAction::ToggleJumpListPin { app_id, path } => {
            state.shell.superbar.toggle_jumplist_pin(&app_id, &path);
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
    if btn_state == ButtonState::Pressed {
        state.super_pressed_alone = false;
    }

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
    let mods = state
        .seat
        .get_keyboard()
        .map(|k| k.modifier_state())
        .unwrap_or_default();

    // Commit keyboard-driven Window System Menu Move/Size cleanly on Left click press
    if btn_state == ButtonState::Pressed && button == BTN_LEFT {
        if state.active_drag.as_ref().map(|d| d.keyboard_driven).unwrap_or(false) {
            state.active_drag = None;
            state.snap_preview = None;
            state.compositor_cursor_override = None;
            state.unset_interactive_pointer_grab_if_active(serial, event.time_msec());
            update_pointer_focus_and_motion(state, event.time_msec(), None);
            state.mark_dirty();
            return;
        }
        if state.active_resize.as_ref().map(|r| r.keyboard_driven).unwrap_or(false) {
            if let Some(res) = state.active_resize.take() {
                state.set_window_resizing(&res.window, false);
            }
            state.compositor_cursor_override = None;
            state.unset_interactive_pointer_grab_if_active(serial, event.time_msec());
            update_pointer_focus_and_motion(state, event.time_msec(), None);
            state.mark_dirty();
            return;
        }
    }

    // Release drags & pressed SSD caption buttons cleanly
    if btn_state == ButtonState::Released && button == BTN_LEFT {
        if let Some((pressed_key, btn_idx)) = state.pressed_caption_btn.take() {
            if let Some((win, _, reg)) = state.window_under_with_ssd(state.pointer_location) {
                if Aero7DwmState::window_key(&win).as_ref() == Some(&pressed_key) {
                    let matched = match (btn_idx, reg) {
                        (0, SsdHitRegion::MinimizeButton) => Some(0),
                        (1, SsdHitRegion::MaximizeButton) => Some(1),
                        (2, SsdHitRegion::CloseButton) => Some(2),
                        _ => None,
                    };
                    if let Some(m) = matched {
                        let st = state.window_btn_state_uniform(&win);
                        match m {
                            0 if st[1] > 0.5 => state.minimize_window(&win),
                            1 if st[2] > 0.5 => state.toggle_maximize_window(&win),
                            2 if st[3] > 0.5 => state.close_window(&win),
                            _ => {}
                        }
                    }
                }
            }
            return;
        }
        if state.shell.flyout.volume_dragging {
            state.shell.flyout.volume_dragging = false;
            // Play Win7 volume ding ONCE on slider release (never per motion pixel!)
            state.shell.dbus_bridge.send_volume_ding();
            crate::shell::flyouts::play_aero7_sound("audio-volume-change");
        }
        if state.shell.superbar.resizing_height {
            state.shell.superbar.resizing_height = false;
            state.compositor_cursor_override = None;
            return;
        }
        if let Some(drag) = state.shell.superbar.drag_reorder.take() {
            if drag.active {
                state.shell.superbar.persist_pins();
            } else {
                let groups = state.compute_superbar_groups();
                if let Some(g) = groups.iter().find(|g| g.group_id == drag.group_id).cloned() {
                    state.activate_superbar_group(&g, serial);
                }
            }
            return;
        }
        if let Some(res) = state.active_resize.take() {
            state.set_window_resizing(&res.window, false);
            state.compositor_cursor_override = None;
            state.release_interactive_pointer_grab(button, serial, event.time_msec());
            update_pointer_focus_and_motion(state, event.time_msec(), None);
            state.mark_dirty();
            return;
        }
        if let Some(drag) = state.active_drag.take() {
            state.compositor_cursor_override = None;
            if let Some(zone) = state.snap_preview.take() {
                let mon_geo = state.output_geometry_at(state.pointer_location);
                state.snap_window_on_output(&drag.window, mon_geo, zone);
            }
            state.release_interactive_pointer_grab(button, serial, event.time_msec());
            update_pointer_focus_and_motion(state, event.time_msec(), None);
            state.mark_dirty();
            return;
        }
        // Round 4: Inbound Wayland client DnD drop onto Desktop (accept BEFORE `DnDGrab` unsets!)
        if state.desktop_dnd.client_source.is_some() {
            let groups = state.compute_superbar_groups();
            let on_superbar = state
                .shell
                .superbar
                .hit_test(state.pointer_location, out, &state.shell.settings, &groups)
                .is_some();
            let overlays_blocking = state.shell.start_menu.open
                || state.shell.alttab.active
                || state.shell.winp.active
                || state.flip3d.active
                || state.shell.flyout.active.is_some();
            if !on_superbar
                && !overlays_blocking
                && client_surface_under(state, state.pointer_location).is_none()
            {
                state.try_accept_client_dnd_drop_on_desktop(mods.ctrl, out);
            }
            // Fall through to `pointer.button(...)` so Smithay's `DnDGrab` cleanly unsets!
        } else if state.desktop_dnd.outgoing.is_some() {
            // Outbound Desktop `ServerDnDGrab` is active: fall through to `pointer.button(...)`
            // so Smithay completes `wl_data_device::drop` (or `cancelled()` if returned to Desktop)!
        } else if state.shell.desktop.active_drag.is_some()
            || state.shell.desktop.rubber_band.is_some()
        {
            state.compositor_cursor_override = None;
            state.shell.desktop.handle_left_release(state.pointer_location, out);
            return;
        }
    }

    // Track H2: Real Wayland XDG popup grab semantics — clicking outside grabbed menus dismisses them cleanly!
    if btn_state == ButtonState::Pressed && !state.active_popup_grabs.is_empty() {
        state.active_popup_grabs.retain(|p| p.alive());
        if !state.active_popup_grabs.is_empty()
            && !pointer_hits_active_popup_grab(state, state.pointer_location)
        {
            debug!("Dismissing active XDG popup grab(s) on outside pointer press");
            state.dismiss_popup_grabs();
            return;
        }
    }

    // Middle-click on Superbar group launches a new instance of that app (classic Win7 Superbar behavior)
    if btn_state == ButtonState::Pressed && button == BTN_MIDDLE {
        let groups = state.compute_superbar_groups();
        if let Some(SuperbarHit::GroupButton(idx)) =
            state.shell.superbar.hit_test(state.pointer_location, out, &state.shell.settings, &groups)
        {
            if let Some(g) = groups.get(idx) {
                let argv = state.shell.superbar.resolve_launch_for_app(&g.app_id);
                state.spawn_client_command(&argv);
            }
            return;
        }
    }

    // Handle open Window System Menu, Desktop Context Menu, or Taskbar/JumpList Menu
    if btn_state == ButtonState::Pressed {
        if let Some(wmenu) = state.shell.window_menu.take() {
            if button == BTN_LEFT {
                if let Some(act) = wmenu.hit_action(state.pointer_location) {
                    execute_window_menu_action(state, &wmenu.window_key, act);
                    return;
                }
            }
        }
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
                    state.shell.sync_vu_monitoring();
                    state.spawn_client_command(&[resolve_bin_command("aero7-control-panel"), "--page".into(), "sound".into()]);
                    return;
                }
                FlyoutAction::SelectWifiRow(ssid) => {
                    let (in_use, secured) = state
                        .shell
                        .dbus_bridge
                        .network
                        .wifi
                        .iter()
                        .find(|w| w.ssid == ssid)
                        .map(|w| (w.in_use, w.secured))
                        .unwrap_or((false, false));
                    state.shell.flyout.select_wifi_row(&ssid, in_use, secured);
                    state.mark_dirty();
                    return;
                }
                FlyoutAction::ConnectWifi(ssid) => {
                    state.shell.dbus_bridge.send_wifi_connect(&ssid);
                    state.shell.flyout.reset_wifi_input();
                    state.mark_dirty();
                    return;
                }
                FlyoutAction::ConnectWifiWithPassword(ssid, password) => {
                    state
                        .shell
                        .dbus_bridge
                        .send_wifi_connect_with_password(&ssid, &password);
                    state.shell.flyout.reset_wifi_input();
                    state.mark_dirty();
                    return;
                }
                FlyoutAction::DisconnectWifi(ssid) => {
                    let iface = if !state.shell.dbus_bridge.network.active_iface.is_empty() {
                        state.shell.dbus_bridge.network.active_iface.clone()
                    } else {
                        ssid
                    };
                    state.shell.dbus_bridge.send_wifi_disconnect(&iface);
                    state.shell.flyout.reset_wifi_input();
                    state.mark_dirty();
                    return;
                }
                FlyoutAction::OpenNetworkCenter => {
                    state.shell.flyout.close();
                    state.shell.sync_vu_monitoring();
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
                FlyoutAction::CalendarZoomOut => {
                    state.shell.flyout.zoom_out_calendar();
                    return;
                }
                FlyoutAction::CalendarSelectMonth(m) => {
                    state.shell.flyout.cal_month = m.clamp(1, 12);
                    state.shell.flyout.cal_zoom = crate::shell::flyouts::CalendarZoom::Month;
                    return;
                }
                FlyoutAction::CalendarSelectYear(y) => {
                    state.shell.flyout.cal_year = y.clamp(1900, 2200);
                    state.shell.flyout.cal_zoom = crate::shell::flyouts::CalendarZoom::Year;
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
                FlyoutAction::Outside => {
                    state.shell.flyout.close();
                    state.shell.sync_vu_monitoring();
                }
            }
        }

        // TB2-14: Unlocked bottom Superbar top-edge drag multi-row resize (1..=3 rows)
        if !state.shell.settings.taskbar_locked
            && state.shell.settings.taskbar_edge == crate::shell::settings::TaskbarEdge::Bottom
        {
            let bar = state.shell.superbar.bar_rect(out, &state.shell.settings);
            if (state.pointer_location.y - bar.loc.y as f64).abs() <= 4.0 {
                state.shell.superbar.resizing_height = true;
                state.compositor_cursor_override = Some(CursorIcon::NsResize);
                return;
            }
        }

        // Open Start Menu clicks
        if state.shell.start_menu.open {
            let elevated = mods.ctrl && mods.shift;
            match hit_test_start_menu(state.pointer_location, out, bar_h, edge, &state.shell.start_menu, lang) {
                StartMenuHit::LeftRow(idx) => {
                    if let Some(argv) = state.shell.start_menu.activate_left_row_ex(idx, lang, elevated) {
                        state.spawn_client_command(&argv);
                    }
                    return;
                }
                StartMenuHit::LeftJumpArrow(row_idx) => {
                    if state.shell.start_menu.open_jumplist_for_row(row_idx, lang) {
                        if let Some(key) = state.shell.start_menu.active_jumplist_key.clone() {
                            let pinned = state.shell.superbar.pinned_jumplist_for(&key);
                            state.shell.start_menu.set_jumplist_pinned_files(pinned);
                        }
                    }
                    return;
                }
                StartMenuHit::JumpListItem(jidx) => {
                    if let Some(argv) = state.shell.start_menu.activate_jumplist_item(jidx, elevated) {
                        state.spawn_client_command(&argv);
                    }
                    return;
                }
                StartMenuHit::JumpListPinToggle(jidx) => {
                    if let Some((app_key, path)) = state.shell.start_menu.jumplist_pin_target(jidx) {
                        state.shell.superbar.toggle_jumplist_pin(&app_key, &path);
                        let pinned = state.shell.superbar.pinned_jumplist_for(&app_key);
                        state.shell.start_menu.set_jumplist_pinned_files(pinned);
                    }
                    return;
                }
                StartMenuHit::ToggleAllPrograms => {
                    state.shell.start_menu.search_query.clear();
                    state.shell.start_menu.left_scroll_offset = 0;
                    state.shell.start_menu.close_jumplist();
                    state.shell.start_menu.all_programs_mode = !state.shell.start_menu.all_programs_mode;
                    return;
                }
                StartMenuHit::ClearSearch => {
                    state.shell.start_menu.search_query.clear();
                    state.shell.start_menu.left_scroll_offset = 0;
                    return;
                }
                StartMenuHit::SearchBox => {
                    state.shell.start_menu.focus_zone = crate::shell::start_menu::StartMenuFocusZone::Search;
                    return;
                }
                StartMenuHit::InsideMenu => return,
                StartMenuHit::PlaceIndex(idx) => {
                    state.shell.start_menu.close_menu();
                    if let Some(argv) = resolve_place_command(idx) {
                        state.spawn_client_command(&maybe_elevate_argv(argv, elevated));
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
                    state.shell.superbar.peek_wireframe_candidate = None;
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
                        state.shell.sync_vu_monitoring();
                        state.shell.start_menu.open_menu();
                        clear_client_pointer_focus(state, event.time_msec());
                    }
                }
                SuperbarHit::ShowDesktop => {
                    state.shell.superbar.show_desktop_hover_since = None;
                    state.shell.superbar.show_desktop_peek_active = false;
                    state.toggle_show_desktop();
                }
                SuperbarHit::TrayChevron => {
                    state.shell.start_menu.close_menu();
                    state.shell.flyout.toggle(ActiveFlyout::TrayOverflow);
                    state.shell.sync_vu_monitoring();
                    clear_client_pointer_focus(state, event.time_msec());
                }
                SuperbarHit::TrayVolume => {
                    state.shell.start_menu.close_menu();
                    state.shell.dbus_bridge.request_refresh();
                    state.shell.flyout.toggle(ActiveFlyout::Volume);
                    state.shell.sync_vu_monitoring();
                    clear_client_pointer_focus(state, event.time_msec());
                }
                SuperbarHit::TrayNetwork => {
                    state.shell.start_menu.close_menu();
                    state.shell.dbus_bridge.request_refresh();
                    state.shell.flyout.toggle(ActiveFlyout::Network);
                    state.shell.sync_vu_monitoring();
                    clear_client_pointer_focus(state, event.time_msec());
                }
                SuperbarHit::TrayPower => {
                    state.shell.start_menu.close_menu();
                    state.shell.dbus_bridge.request_refresh();
                    state.shell.flyout.toggle(ActiveFlyout::Power);
                    state.shell.sync_vu_monitoring();
                    clear_client_pointer_focus(state, event.time_msec());
                }
                SuperbarHit::TrayClock => {
                    state.shell.start_menu.close_menu();
                    state.shell.flyout.toggle(ActiveFlyout::Clock);
                    state.shell.sync_vu_monitoring();
                    clear_client_pointer_focus(state, event.time_msec());
                }
                SuperbarHit::GroupButton(idx) => {
                    if let Some(g) = groups.get(idx).cloned() {
                        match classify_superbar_tile_click(
                            button,
                            mods.shift,
                            mods.ctrl,
                            g.is_running(),
                            g.windows.len(),
                        ) {
                            SuperbarClickAction::LaunchNewInstance => {
                                let argv = state.shell.superbar.resolve_launch_for_app(&g.app_id);
                                state.spawn_client_command(&argv);
                            }
                            SuperbarClickAction::CycleMruDirectly => {
                                state.shell.superbar.hovered_group_id = None;
                                state.shell.superbar.peek_wireframe_window = None;
                                state.shell.superbar.peek_wireframe_candidate = None;
                                state.activate_superbar_group(&g, serial);
                            }
                            _ => {
                                // Authentic Win7 Superbar: tile drag-reorder ALWAYS works even when taskbar is locked!
                                state.shell.superbar.drag_reorder = Some(TaskbarDragReorder {
                                    group_id: g.group_id,
                                    start_x: state.pointer_location.x,
                                    current_x: state.pointer_location.x,
                                    active: false,
                                });
                            }
                        }
                    }
                }
                SuperbarHit::EmptyBar => {}
            }
            return;
        }

        // Window SSD & Client clicks
        if let Some((win, geo, region)) = state.window_under_with_ssd(state.pointer_location) {
            let win_key = Aero7DwmState::window_key(&win);
            // Defer `focus_window()` on Minimize/Close buttons so clicking Minimize/Close on an
            // unfocused window does NOT briefly activate it before minimizing/closing!
            if !matches!(region, SsdHitRegion::CloseButton | SsdHitRegion::MinimizeButton) {
                state.focus_window(&win, serial);
            }
            match region {
                SsdHitRegion::CloseButton => {
                    let st = state.window_btn_state_uniform(&win);
                    if st[3] > 0.5 {
                        if let Some(k) = win_key {
                            state.pressed_caption_btn = Some((k, 2));
                        }
                    }
                    return;
                }
                SsdHitRegion::MaximizeButton => {
                    let st = state.window_btn_state_uniform(&win);
                    if st[2] > 0.5 {
                        if let Some(k) = win_key {
                            state.pressed_caption_btn = Some((k, 1));
                        }
                    }
                    return;
                }
                SsdHitRegion::MinimizeButton => {
                    let st = state.window_btn_state_uniform(&win);
                    if st[1] > 0.5 {
                        if let Some(k) = win_key {
                            state.pressed_caption_btn = Some((k, 0));
                        }
                    }
                    return;
                }
                SsdHitRegion::TitleIcon => {
                    let now = Instant::now();
                    let is_double = match (&state.last_title_icon_click, &win_key) {
                        (Some((prev_k, prev_t)), Some(k))
                            if prev_k == k && now.duration_since(*prev_t).as_millis() <= 400 =>
                        {
                            true
                        }
                        _ => false,
                    };
                    if is_double {
                        state.last_title_icon_click = None;
                        state.shell.window_menu = None;
                        state.close_window(&win);
                    } else {
                        state.last_title_icon_click = win_key.map(|k| (k, now));
                        let anchor = Point::from((geo.outer.loc.x + 6, geo.outer.loc.y + crate::config::AERO_TITLEBAR_H_PX));
                        state.open_window_system_menu(&win, anchor);
                    }
                    return;
                }
                SsdHitRegion::Resize(edges) if edges.any() => {
                    if state.is_window_fixed_size(&win) {
                        return;
                    }
                    // M-99-4 DWM2-21: Double-clicking pure top/bottom SSD border triggers Vertical Aero Stretch!
                    let pure_vertical = (edges.top || edges.bottom) && !edges.left && !edges.right;
                    if pure_vertical {
                        let now = Instant::now();
                        let is_double = match (&state.last_resize_edge_click, &win_key) {
                            (Some((prev_k, prev_t)), Some(k))
                                if prev_k == k && now.duration_since(*prev_t).as_millis() <= 400 =>
                            {
                                true
                            }
                            _ => false,
                        };
                        if is_double {
                            state.last_resize_edge_click = None;
                            state.toggle_vertical_stretch_window(&win);
                            return;
                        }
                        state.last_resize_edge_click = win_key.clone().map(|k| (k, now));
                    }
                    let is_max = state.is_window_maximized(&win);
                    let snapped = win_key
                        .as_ref()
                        .and_then(|k| state.window_meta.get(k))
                        .and_then(|m| m.snapped);
                    state.set_window_resizing(&win, true);
                    state.active_resize = Some(ActiveWindowResize::new(
                        win,
                        edges,
                        state.pointer_location,
                        geo.client,
                        is_max,
                        snapped,
                        false,
                    ));
                    state.capture_pointer_for_interactive_op(BTN_LEFT, serial);
                    return;
                }
                SsdHitRegion::Titlebar => {
                    let now = Instant::now();
                    let is_double = match (&state.last_titlebar_click, &win_key) {
                        (Some((prev_k, prev_t)), Some(k))
                            if prev_k == k && now.duration_since(*prev_t).as_millis() <= 400 =>
                        {
                            true
                        }
                        _ => false,
                    };
                    if is_double {
                        state.last_titlebar_click = None;
                        if state.can_maximize_window(&win) {
                            state.toggle_maximize_window(&win);
                        }
                        return;
                    }
                    state.last_titlebar_click = win_key.map(|k| (k, now));
                    state.begin_window_drag_with_pointer_grab(win, BTN_LEFT, serial);
                    return;
                }
                SsdHitRegion::ClientArea | SsdHitRegion::Outside | SsdHitRegion::Resize(_) => {}
            }
        } else if client_surface_under(state, state.pointer_location).is_some() {
            // Pointer hits an unclipped XDG popup extending outside its parent window's bounds
            // or an external wlr-layer-shell surface: forward the button press to the client!
        } else {
            // Clicking empty desktop shifts keyboard focus cleanly to desktop (enables desktop DefView shortcuts)
            state.unfocus_all_windows(serial);
            let click_mods = DesktopClickMods {
                ctrl: mods.ctrl,
                shift: mods.shift,
            };
            if let Some(argv) = state
                .shell
                .desktop
                .handle_left_press(state.pointer_location, click_mods, Instant::now())
            {
                state.spawn_client_command(&argv);
            }
            return;
        }
    }

    // Right-click on Aero Peek Card (Window System Menu), Superbar (Shift+Right -> WindowSystemMenu / Right -> Jump List / Taskbar Menu), Window Titlebar, or Desktop/Icon
    if btn_state == ButtonState::Pressed && button == BTN_RIGHT {
        let groups = state.compute_superbar_groups();
        if let Some(peek) = state.current_peek_bar_layout(&groups) {
            if let PeekBarHit::Card(key) = peek.hit_test(state.pointer_location) {
                if let Some(win) = state.find_window_by_key(&key) {
                    let anchor = Point::from((
                        state.pointer_location.x.round() as i32,
                        state.pointer_location.y.round() as i32,
                    ));
                    state.open_window_system_menu(&win, anchor);
                    clear_client_pointer_focus(state, event.time_msec());
                }
                return;
            }
        }
        if let Some(hit) = state.shell.superbar.hit_test(state.pointer_location, out, &state.shell.settings, &groups) {
            state.shell.close_all_popups();
            clear_client_pointer_focus(state, event.time_msec());
            match hit {
                SuperbarHit::GroupButton(idx) => {
                    if let Some(g) = groups.get(idx) {
                        if matches!(
                            classify_superbar_tile_click(
                                button,
                                mods.shift,
                                mods.ctrl,
                                g.is_running(),
                                g.windows.len(),
                            ),
                            SuperbarClickAction::OpenWindowSystemMenu
                        ) {
                            let target_key = state
                                .focused_window_key()
                                .filter(|fk| g.windows.contains(fk))
                                .or_else(|| g.windows.first().cloned());
                            if let Some(win) = target_key.and_then(|k| state.find_window_by_key(&k)) {
                                let anchor = Point::from((
                                    state.pointer_location.x.round() as i32,
                                    state.pointer_location.y.round() as i32,
                                ));
                                state.open_window_system_menu(&win, anchor);
                                return;
                            }
                        }
                        let recent = load_recent_files_for_app(&g.app_id, 4);
                        let pinned = state.shell.superbar.pinned_jumplist_for(&g.app_id);
                        state.shell.superbar.popup_menu = Some(TaskbarPopupMenu::open_jump_list_with_pins(
                            g,
                            out,
                            &state.shell.settings,
                            &pinned,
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
        if let Some((win, _, region)) = state.window_under_with_ssd(state.pointer_location) {
            if matches!(region, SsdHitRegion::Titlebar | SsdHitRegion::TitleIcon) {
                state.focus_window(&win, serial);
                let anchor = Point::from((
                    state.pointer_location.x.round() as i32,
                    state.pointer_location.y.round() as i32,
                ));
                state.open_window_system_menu(&win, anchor);
                clear_client_pointer_focus(state, event.time_msec());
                return;
            }
        } else if !state.shell.start_menu.open
            && !state.flip3d.active
            && client_surface_under(state, state.pointer_location).is_none()
        {
            let wa = state.shell.superbar.work_area_rect(out, &state.shell.settings);
            state.shell.desktop.sync_work_area(wa);
            state.unfocus_all_windows(serial);
            let target_icon = state.shell.desktop.hit_test_icon(state.pointer_location);
            if let Some(icon_idx) = target_icon {
                if !state.shell.desktop.selected.contains(&icon_idx) {
                    state.shell.desktop.selected.clear();
                    state.shell.desktop.selected.insert(icon_idx);
                    state.shell.desktop.anchor_idx = Some(icon_idx);
                    state.shell.desktop.generation = state.shell.desktop.generation.wrapping_add(1);
                }
            }
            state.shell.context_menu = Some(DesktopContextMenu::open_for_desktop_state(
                state.pointer_location,
                wa,
                &state.shell.desktop,
                target_icon,
            ));
            clear_client_pointer_focus(state, event.time_msec());
            return;
        }
    }

    // Item 7 (`WM_MOUSEACTIVATE`): Right/Middle-click over an unfocused window's ClientArea focuses it first!
    if btn_state == ButtonState::Pressed && (button == BTN_RIGHT || button == BTN_MIDDLE) {
        if let Some((win, _, SsdHitRegion::ClientArea)) =
            state.window_under_with_ssd(state.pointer_location)
        {
            if Aero7DwmState::window_key(&win) != state.focused_window_key() {
                state.focus_window(&win, serial);
            }
        }
    }

    if let Some(pointer) = state.seat.get_pointer() {
        let was_interactive_grab = btn_state == ButtonState::Released
            && pointer
                .with_grab(|_, g| g.is::<CompositorInteractiveGrab>())
                .unwrap_or(false);
        pointer.button(state, &ButtonEvent { button, state: btn_state, serial, time: event.time_msec() });
        pointer.frame(state);
        if was_interactive_grab && !pointer.is_grabbed() {
            update_pointer_focus_and_motion(state, event.time_msec(), None);
        }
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

    if !state.session_lock.is_locked() {
        let out = state.primary_output_size();
        let groups = state.compute_superbar_groups();
        let sb_hit = state
            .shell
            .superbar
            .hit_test(state.pointer_location, out, &state.shell.settings, &groups);
        let in_peek = state
            .current_peek_bar_layout(&groups)
            .map(|p| p.hit_test(state.pointer_location) != PeekBarHit::Outside)
            .unwrap_or(false);
        let on_volume_tray = matches!(sb_hit, Some(SuperbarHit::TrayVolume));
        let on_superbar = sb_hit.is_some();
        let other_overlay_open = state.shell.flyout.active.is_some()
            || state.shell.alttab.active
            || state.shell.winp.active
            || state.shell.context_menu.is_some()
            || state.shell.window_menu.is_some()
            || state.shell.superbar.popup_menu.is_some()
            || in_peek
            || on_superbar;
        let ctrl_held = state
            .seat
            .get_keyboard()
            .map(|k| k.modifier_state().ctrl)
            .unwrap_or(false);
        let over_empty_desktop = !other_overlay_open
            && !state.shell.start_menu.open
            && !state.flip3d.active
            && state.window_under_with_ssd(state.pointer_location).is_none()
            && client_surface_under(state, state.pointer_location).is_none();

        match classify_scroll_target(
            state.flip3d.active,
            state.shell.flyout.active == Some(ActiveFlyout::Volume) || on_volume_tray,
            state.shell.start_menu.open,
            other_overlay_open,
            ctrl_held && over_empty_desktop,
        ) {
            ScrollOverlayTarget::Flip3d => {
                if vertical_amount.abs() > 0.1 {
                    let n = state.switchable_windows_mru().len();
                    if n > 0 {
                        state
                            .flip3d
                            .cycle(if vertical_amount > 0.0 { 1 } else { -1 }, n + 1);
                        state.mark_dirty();
                    }
                }
                return;
            }
            ScrollOverlayTarget::VolumeAdjust => {
                if vertical_amount.abs() > 0.1 {
                    let cur = state.shell.dbus_bridge.audio.volume_pct as i32;
                    let delta = if vertical_amount < 0.0 { 5 } else { -5 };
                    let next = (cur + delta).clamp(0, 100) as u32;
                    if next != state.shell.dbus_bridge.audio.volume_pct {
                        state.shell.dbus_bridge.send_set_volume(next);
                        state.mark_dirty();
                    }
                }
                return;
            }
            ScrollOverlayTarget::StartMenuScroll => {
                if vertical_amount.abs() > 0.1 {
                    let lang = state.shell.settings.language;
                    let step = if vertical_amount > 0.0 { 1 } else { -1 };
                    state.shell.start_menu.scroll_left(step, lang);
                    state.mark_dirty();
                }
                return;
            }
            ScrollOverlayTarget::SwallowOverlay => {
                return;
            }
            ScrollOverlayTarget::DesktopIconScale => {
                if vertical_amount.abs() > 0.1 {
                    let larger = vertical_amount < 0.0;
                    if state.shell.desktop.step_icon_size(larger) {
                        state.mark_dirty();
                    }
                }
                return;
            }
            ScrollOverlayTarget::ForwardClient => {}
        }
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
    CancelDragOrResize,
    CommitKeyboardMoveResize,
    StepKeyboardMoveResize(i32, i32),
    AltTabOpenOrStep(bool),
    AltTabConfirm,
    AltTabCancel,
    ToggleFlip3d(isize),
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
    StartMenuTab(bool),
    StartMenuVertical(isize),
    StartMenuHorizontal(isize),
    StartMenuActivate { elevated: bool },
    StartMenuEscape,
    ShowDesktop,
    MinimizeAll,
    RestoreAll,
    AeroShake,
    PeekWireframe(bool),
    SuperbarSlot(usize),
    SnapLeft,
    SnapRight,
    MoveMonitor(i32),
    MaximizeOnly,
    ToggleFullscreen,
    RestoreOrMinimize,
    SpawnBin(&'static str, &'static [&'static str]),
    LockScreen,
    OpenWindowSystemMenu,
    WindowMenuStep(isize),
    WindowMenuActivate,
    WindowMenuMnemonic(char),
    WindowMenuIgnore,
    CycleZOrderInstant(bool),
    WifiPassChar(char),
    WifiPassBackspace,
    WifiPassSubmit,
    WifiPassCancel,
    WifiPassIgnore,
    DesktopRenameStart,
    DesktopRenameChar(char),
    DesktopRenameBackspace,
    DesktopRenameCommit,
    DesktopRenameCancel,
    DesktopArrow(i32, i32),
    DesktopTypeAhead(char),
    DesktopOpenSelected,
    DesktopSelectAll,
    DesktopCut,
    DesktopCopy,
    DesktopPaste,
    DesktopDelete { permanent: bool },
    DesktopProperties,
    DismissPopups,
}

fn handle_keyboard<B: InputBackend>(state: &mut Aero7DwmState, event: B::KeyboardKeyEvent) {
    let serial = SERIAL_COUNTER.next_serial();
    let time = event.time_msec();
    let keycode = event.key_code();
    let key_state = event.state();
    let is_locked = state.session_lock.is_locked();
    let has_active_drag_or_resize = state.active_drag.is_some()
        || state.active_resize.is_some()
        || state.desktop_dnd.outgoing.is_some()
        || state.shell.desktop.active_drag.is_some();
    let kbd_move_or_size = state
        .active_drag
        .as_ref()
        .map(|d| d.keyboard_driven)
        .unwrap_or(false)
        || state
            .active_resize
            .as_ref()
            .map(|r| r.keyboard_driven)
            .unwrap_or(false);
    let flip3d_active = state.flip3d.active;
    let alttab_active = state.shell.alttab.active;
    let winp_active = state.shell.winp.active;
    let menu_open = state.shell.start_menu.open;
    let desktop_renaming = state.shell.desktop.renaming.is_some();
    let desktop_has_sel = !state.shell.desktop.selected.is_empty();
    let desktop_focused = state.desktop_focused || state.focused_window_key().is_none();
    let desktop_can_rename = desktop_focused && desktop_has_sel;
    let has_popups = state.shell.context_menu.is_some()
        || state.shell.window_menu.is_some()
        || state.shell.superbar.popup_menu.is_some()
        || state.shell.flyout.active.is_some();
    let window_menu_open = state.shell.window_menu.is_some();
    let wifi_pw_active = state.shell.flyout.active == Some(ActiveFlyout::Network)
        && state.shell.flyout.wifi_password_mode;
    let kbd_peek = state.shell.keyboard_peek_active;
    let ime_grabbed = state.seat.input_method().keyboard_grabbed();
    let has_popup_grab = !state.active_popup_grabs.is_empty();

    let Some(keyboard) = state.seat.get_keyboard() else {
        return;
    };

    let action = keyboard.input::<CompositorAction, _>(
        state,
        keycode,
        key_state,
        serial,
        time,
        |st, modifiers, keysym_handle| {
            let sym = keysym_handle.modified_sym();
            let is_super = sym == Keysym::Super_L || sym == Keysym::Super_R;

            // Key-release hooks:
            // - Alt release commits Alt+Tab
            // - Super release commits Flip 3D OR toggles Start Menu on solo Super tap!
            // - Super/Space release ends Win+Space Aero Peek
            if key_state == KeyState::Released {
                if alttab_active && (sym == Keysym::Alt_L || sym == Keysym::Alt_R) {
                    return FilterResult::Intercept(CompositorAction::AltTabConfirm);
                }
                if kbd_peek && (is_super || sym == Keysym::space) {
                    st.super_pressed_alone = false;
                    return FilterResult::Intercept(CompositorAction::PeekWireframe(false));
                }
                if is_super {
                    if flip3d_active {
                        st.super_pressed_alone = false;
                        return FilterResult::Intercept(CompositorAction::Flip3dConfirm);
                    }
                    if !is_locked && st.super_pressed_alone {
                        st.super_pressed_alone = false;
                        return FilterResult::Intercept(CompositorAction::ToggleStartMenu);
                    }
                    st.super_pressed_alone = false;
                }
                return FilterResult::Forward;
            }

            // Track solo Super tap cleanly: arm on bare Super press, disarm on ANY other key press!
            if is_super && !modifiers.ctrl && !modifiers.alt && !modifiers.shift {
                st.super_pressed_alone = true;
            } else {
                st.super_pressed_alone = false;
            }

            // Emergency dev exit (Ctrl+Alt+BackSpace) always works even if locked
            if modifiers.ctrl && modifiers.alt && sym == Keysym::BackSpace {
                return FilterResult::Intercept(CompositorAction::Quit);
            }
            if is_locked {
                return FilterResult::Forward;
            }

            // Win7 Ctrl+Shift+Esc -> Task Manager (always intercepted globally!)
            if modifiers.ctrl && modifiers.shift && !modifiers.alt && !modifiers.logo && sym == Keysym::Escape {
                return FilterResult::Intercept(CompositorAction::SpawnBin("aero7-taskmgr", &[]));
            }

            // Item 6: Esc cancels interactive Move/Resize (never leaks Esc to client!)
            if has_active_drag_or_resize && sym == Keysym::Escape {
                return FilterResult::Intercept(CompositorAction::CancelDragOrResize);
            }
            if kbd_move_or_size {
                let step = if modifiers.ctrl { 4 } else { 16 };
                if sym == Keysym::Return || sym == Keysym::KP_Enter {
                    return FilterResult::Intercept(CompositorAction::CommitKeyboardMoveResize);
                }
                if sym == Keysym::Left {
                    return FilterResult::Intercept(CompositorAction::StepKeyboardMoveResize(-step, 0));
                }
                if sym == Keysym::Right {
                    return FilterResult::Intercept(CompositorAction::StepKeyboardMoveResize(step, 0));
                }
                if sym == Keysym::Up {
                    return FilterResult::Intercept(CompositorAction::StepKeyboardMoveResize(0, -step));
                }
                if sym == Keysym::Down {
                    return FilterResult::Intercept(CompositorAction::StepKeyboardMoveResize(0, step));
                }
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
                if sym == Keysym::ISO_Left_Tab || (modifiers.shift && sym == Keysym::Tab) || sym == Keysym::Left || sym == Keysym::Up {
                    return FilterResult::Intercept(CompositorAction::Flip3dStep(-1));
                }
                if sym == Keysym::Tab || sym == Keysym::Right || sym == Keysym::Down {
                    return FilterResult::Intercept(CompositorAction::Flip3dStep(1));
                }
            }

            // Track 1A: Full Win7 WindowSystemMenu keyboard navigation & mnemonics (never leak keys!)
            if window_menu_open {
                if sym == Keysym::Escape {
                    return FilterResult::Intercept(CompositorAction::DismissPopups);
                }
                if sym == Keysym::Up {
                    return FilterResult::Intercept(CompositorAction::WindowMenuStep(-1));
                }
                if sym == Keysym::Down {
                    return FilterResult::Intercept(CompositorAction::WindowMenuStep(1));
                }
                if sym == Keysym::Return || sym == Keysym::KP_Enter || sym == Keysym::space {
                    return FilterResult::Intercept(CompositorAction::WindowMenuActivate);
                }
                if !modifiers.ctrl && !modifiers.logo {
                    if let Some(ch) = sym.key_char() {
                        if matches!(ch.to_ascii_lowercase(), 'r' | 'm' | 's' | 'n' | 'x' | 'c') {
                            return FilterResult::Intercept(CompositorAction::WindowMenuMnemonic(ch));
                        }
                    }
                }
                return FilterResult::Intercept(CompositorAction::WindowMenuIgnore);
            }

            // Track 1A: Network flyout inline Wi-Fi passphrase capture (Enter submits, Esc cancels, never leaks!)
            if wifi_pw_active {
                if sym == Keysym::Escape {
                    return FilterResult::Intercept(CompositorAction::WifiPassCancel);
                }
                if sym == Keysym::Return || sym == Keysym::KP_Enter {
                    return FilterResult::Intercept(CompositorAction::WifiPassSubmit);
                }
                if sym == Keysym::BackSpace {
                    return FilterResult::Intercept(CompositorAction::WifiPassBackspace);
                }
                if !modifiers.ctrl && !modifiers.alt && !modifiers.logo {
                    if let Some(ch) = sym.key_char() {
                        if !ch.is_control() {
                            return FilterResult::Intercept(CompositorAction::WifiPassChar(ch));
                        }
                    }
                }
                return FilterResult::Intercept(CompositorAction::WifiPassIgnore);
            }

            // SM2-20: Desktop icon F2 inline rename keyboard capture (strictly gated on desktop focus!)
            if desktop_renaming && !modifiers.logo && !modifiers.ctrl && !modifiers.alt {
                if sym == Keysym::Escape { return FilterResult::Intercept(CompositorAction::DesktopRenameCancel); }
                if sym == Keysym::Return || sym == Keysym::KP_Enter { return FilterResult::Intercept(CompositorAction::DesktopRenameCommit); }
                if sym == Keysym::BackSpace { return FilterResult::Intercept(CompositorAction::DesktopRenameBackspace); }
                if let Some(ch) = sym.key_char() {
                    if !ch.is_control() {
                        return FilterResult::Intercept(CompositorAction::DesktopRenameChar(ch));
                    }
                }
            }
            if !menu_open && !has_popups && desktop_can_rename && sym == Keysym::F2 && !modifiers.logo && !modifiers.ctrl && !modifiers.alt {
                return FilterResult::Intercept(CompositorAction::DesktopRenameStart);
            }

            // Item 9: Start Menu 4-zone keyboard focus ring, categorized search, & Ctrl+Shift+Enter elevation
            if menu_open && !modifiers.logo && !modifiers.alt {
                if sym == Keysym::Escape {
                    return FilterResult::Intercept(CompositorAction::StartMenuEscape);
                }
                if sym == Keysym::Return || sym == Keysym::KP_Enter {
                    return FilterResult::Intercept(CompositorAction::StartMenuActivate {
                        elevated: modifiers.ctrl && modifiers.shift,
                    });
                }
                if !modifiers.ctrl {
                    if sym == Keysym::Tab {
                        return FilterResult::Intercept(CompositorAction::StartMenuTab(modifiers.shift));
                    }
                    if sym == Keysym::ISO_Left_Tab {
                        return FilterResult::Intercept(CompositorAction::StartMenuTab(true));
                    }
                    if sym == Keysym::BackSpace {
                        return FilterResult::Intercept(CompositorAction::StartSearchBackspace);
                    }
                    if sym == Keysym::Down {
                        return FilterResult::Intercept(CompositorAction::StartMenuVertical(1));
                    }
                    if sym == Keysym::Up {
                        return FilterResult::Intercept(CompositorAction::StartMenuVertical(-1));
                    }
                    if sym == Keysym::Right {
                        return FilterResult::Intercept(CompositorAction::StartMenuHorizontal(1));
                    }
                    if sym == Keysym::Left {
                        return FilterResult::Intercept(CompositorAction::StartMenuHorizontal(-1));
                    }
                    if let Some(ch) = sym.key_char() {
                        if !ch.is_control() {
                            return FilterResult::Intercept(CompositorAction::StartSearchChar(ch));
                        }
                    }
                }
            }

            if has_popups && sym == Keysym::Escape {
                return FilterResult::Intercept(CompositorAction::DismissPopups);
            }
            if has_popup_grab && sym == Keysym::Escape {
                return FilterResult::Forward;
            }

            // Win7 Global Keyboard Shortcuts
            if modifiers.logo && (sym == Keysym::Tab || sym == Keysym::ISO_Left_Tab) {
                let delta = if sym == Keysym::ISO_Left_Tab || modifiers.shift { -1 } else { 1 };
                return FilterResult::Intercept(CompositorAction::ToggleFlip3d(delta));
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
            if !ime_grabbed && modifiers.logo && sym == Keysym::space {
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
            if modifiers.logo && modifiers.shift && sym == Keysym::Left {
                return FilterResult::Intercept(CompositorAction::MoveMonitor(-1));
            }
            if modifiers.logo && modifiers.shift && sym == Keysym::Right {
                return FilterResult::Intercept(CompositorAction::MoveMonitor(1));
            }
            if modifiers.logo && sym == Keysym::Left { return FilterResult::Intercept(CompositorAction::SnapLeft); }
            if modifiers.logo && sym == Keysym::Right { return FilterResult::Intercept(CompositorAction::SnapRight); }
            if modifiers.logo && sym == Keysym::Up { return FilterResult::Intercept(CompositorAction::MaximizeOnly); }
            if modifiers.logo && sym == Keysym::Down { return FilterResult::Intercept(CompositorAction::RestoreOrMinimize); }
            if modifiers.logo && sym == Keysym::F11 {
                return FilterResult::Intercept(CompositorAction::ToggleFullscreen);
            }
            if modifiers.logo && sym == Keysym::Return {
                return FilterResult::Intercept(CompositorAction::SpawnBin("aero7-cmd", &[]));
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
            if modifiers.alt && !modifiers.ctrl && !modifiers.logo && sym == Keysym::space {
                return FilterResult::Intercept(CompositorAction::OpenWindowSystemMenu);
            }
            if modifiers.alt && !modifiers.ctrl && !modifiers.logo && sym == Keysym::Escape {
                return FilterResult::Intercept(CompositorAction::CycleZOrderInstant(modifiers.shift));
            }
            if modifiers.alt && (sym == Keysym::Tab || sym == Keysym::ISO_Left_Tab) {
                return FilterResult::Intercept(CompositorAction::AltTabOpenOrStep(
                    sym == Keysym::ISO_Left_Tab || modifiers.shift,
                ));
            }

            // Item 10: Desktop DefView keyboard shortcuts (strictly gated on desktop focus!)
            if !menu_open && !has_popups && !desktop_renaming && desktop_focused {
                if modifiers.alt && !modifiers.ctrl && !modifiers.logo && (sym == Keysym::Return || sym == Keysym::KP_Enter) && desktop_has_sel {
                    return FilterResult::Intercept(CompositorAction::DesktopProperties);
                }
                if modifiers.ctrl && !modifiers.alt && !modifiers.logo {
                    if sym == Keysym::a || sym == Keysym::A {
                        return FilterResult::Intercept(CompositorAction::DesktopSelectAll);
                    }
                    if (sym == Keysym::x || sym == Keysym::X) && desktop_has_sel {
                        return FilterResult::Intercept(CompositorAction::DesktopCut);
                    }
                    if (sym == Keysym::c || sym == Keysym::C) && desktop_has_sel {
                        return FilterResult::Intercept(CompositorAction::DesktopCopy);
                    }
                    if sym == Keysym::v || sym == Keysym::V {
                        return FilterResult::Intercept(CompositorAction::DesktopPaste);
                    }
                }
                if !modifiers.ctrl && !modifiers.alt && !modifiers.logo {
                    if (sym == Keysym::Delete || sym == Keysym::KP_Delete) && desktop_has_sel {
                        return FilterResult::Intercept(CompositorAction::DesktopDelete {
                            permanent: modifiers.shift,
                        });
                    }
                    if (sym == Keysym::Return || sym == Keysym::KP_Enter) && desktop_has_sel {
                        return FilterResult::Intercept(CompositorAction::DesktopOpenSelected);
                    }
                    if sym == Keysym::Left {
                        return FilterResult::Intercept(CompositorAction::DesktopArrow(-1, 0));
                    }
                    if sym == Keysym::Right {
                        return FilterResult::Intercept(CompositorAction::DesktopArrow(1, 0));
                    }
                    if sym == Keysym::Up {
                        return FilterResult::Intercept(CompositorAction::DesktopArrow(0, -1));
                    }
                    if sym == Keysym::Down {
                        return FilterResult::Intercept(CompositorAction::DesktopArrow(0, 1));
                    }
                    if let Some(ch) = sym.key_char() {
                        if !ch.is_control() {
                            return FilterResult::Intercept(CompositorAction::DesktopTypeAhead(ch));
                        }
                    }
                }
            }

            FilterResult::Forward
        },
    );

    if let Some(act) = action {
        match act {
            CompositorAction::Quit => state.loop_signal.stop(),
            CompositorAction::CloseWindow => state.close_focused_window(),
            CompositorAction::CancelDragOrResize => {
                if state.desktop_dnd.outgoing.is_some() {
                    if let Some(ref mut out_dnd) = state.desktop_dnd.outgoing {
                        out_dnd.pointer_over_desktop = false;
                    }
                    state.shell.desktop.active_drag = None;
                    if let Some(pointer) = state.seat.get_pointer() {
                        pointer.motion(
                            state,
                            None,
                            &MotionEvent {
                                location: state.pointer_location,
                                serial,
                                time,
                            },
                        );
                        pointer.button(
                            state,
                            &ButtonEvent {
                                button: BTN_LEFT,
                                state: ButtonState::Released,
                                serial,
                                time,
                            },
                        );
                        pointer.frame(state);
                    }
                    state.compositor_cursor_override = None;
                } else if state.shell.desktop.active_drag.take().is_some() {
                    state.compositor_cursor_override = None;
                } else {
                    state.cancel_active_drag_or_resize();
                }
            }
            CompositorAction::CommitKeyboardMoveResize => {
                state.active_drag = None;
                state.snap_preview = None;
                if let Some(res) = state.active_resize.take() {
                    state.set_window_resizing(&res.window, false);
                }
                state.compositor_cursor_override = None;
                state.unset_interactive_pointer_grab_if_active(serial, time);
                update_pointer_focus_and_motion(state, time, None);
            }
            CompositorAction::StepKeyboardMoveResize(dx, dy) => {
                if let Some(ref mut drag) = state.active_drag {
                    let cur_loc = state
                        .space
                        .element_location(&drag.window)
                        .unwrap_or(drag.start_loc);
                    let cur_sz = drag.window.geometry().size;
                    let next = compute_keyboard_move_or_resize_step(
                        Rectangle::new(cur_loc, cur_sz),
                        dx,
                        dy,
                        false,
                        Size::from((260, 160)),
                    );
                    drag.grab_was_maximized_or_snapped = false;
                    drag.start_loc = next.loc;
                    drag.start_pointer = state.pointer_location;
                    state.space.map_element(drag.window.clone(), next.loc, false);
                    if let Some(x11) = drag.window.x11_surface() {
                        let _ = x11.configure(next);
                    }
                } else if let Some(ref mut res) = state.active_resize {
                    let cur_loc = state
                        .space
                        .element_location(&res.window)
                        .unwrap_or(res.start_rect.loc);
                    let cur_sz = res.window.geometry().size;
                    let (min_sz, max_sz) = Aero7DwmState::window_key(&res.window)
                        .and_then(|k| state.window_meta.get(&k))
                        .map(|m| (m.min_size, m.max_size))
                        .unwrap_or((None, None));
                    let next = compute_keyboard_move_or_resize_step_clamped(
                        Rectangle::new(cur_loc, cur_sz),
                        dx,
                        dy,
                        true,
                        min_sz,
                        max_sz,
                    );
                    res.start_rect = next;
                    res.start_pointer = state.pointer_location;
                    state.space.map_element(res.window.clone(), next.loc, false);
                    match res.window.underlying_surface() {
                        WindowSurface::Wayland(tl) => {
                            tl.with_pending_state(|st| {
                                st.size = Some(next.size);
                            });
                            tl.send_configure();
                        }
                        WindowSurface::X11(x) => {
                            let _ = x.configure(next);
                        }
                    }
                }
            }
            CompositorAction::AltTabOpenOrStep(rev) => {
                if state.shell.alttab.active {
                    state.shell.alttab.step(if rev { -1 } else { 1 });
                } else {
                    let wins: Vec<_> = state
                        .switchable_windows_mru()
                        .into_iter()
                        .filter_map(|w| Some((Aero7DwmState::window_key(&w)?, state.window_title(&w))))
                        .collect();
                    state.shell.close_all_popups();
                    state.shell.alttab.open(wins, rev);
                    clear_client_pointer_focus(state, time);
                }
            }
            CompositorAction::AltTabConfirm => confirm_alttab(state, serial),
            CompositorAction::AltTabCancel => state.shell.alttab.cancel(),
            CompositorAction::ToggleFlip3d(delta) => {
                state.toggle_flip3d_step(delta);
                if state.flip3d.active {
                    clear_client_pointer_focus(state, time);
                }
            }
            CompositorAction::Flip3dStep(d) => {
                let n = state.switchable_windows_mru().len();
                if n > 0 {
                    state.flip3d.cycle(d, n + 1);
                }
            }
            CompositorAction::Flip3dConfirm => state.confirm_flip3d(serial),
            CompositorAction::Flip3dCancel => state.flip3d.close(),
            CompositorAction::WinPOpenOrCycle => {
                if !state.shell.winp.active {
                    state.shell.close_all_popups();
                }
                state.shell.winp.open_or_cycle();
                clear_client_pointer_focus(state, time);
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
                    state.shell.sync_vu_monitoring();
                    state.shell.start_menu.open_menu();
                    clear_client_pointer_focus(state, time);
                }
            }
            CompositorAction::StartSearchChar(ch) => state.shell.start_menu.push_search_char(ch),
            CompositorAction::StartSearchBackspace => state.shell.start_menu.backspace_search(),
            CompositorAction::StartMenuTab(rev) => {
                let lang = state.shell.settings.language;
                state.shell.start_menu.focus_tab(rev, lang);
            }
            CompositorAction::StartMenuVertical(d) => {
                let lang = state.shell.settings.language;
                state.shell.start_menu.focus_vertical(d, lang);
            }
            CompositorAction::StartMenuHorizontal(dir) => {
                let lang = state.shell.settings.language;
                state.shell.start_menu.focus_horizontal(dir, lang);
                if let Some(key) = state.shell.start_menu.active_jumplist_key.clone() {
                    let pinned = state.shell.superbar.pinned_jumplist_for(&key);
                    state.shell.start_menu.set_jumplist_pinned_files(pinned);
                }
            }
            CompositorAction::StartMenuActivate { elevated } => {
                let lang = state.shell.settings.language;
                match state.shell.start_menu.activate_focused(lang, elevated) {
                    StartMenuActivation::Launch(argv) => state.spawn_client_command(&argv),
                    StartMenuActivation::Power(act) => execute_power_action(state, act),
                    StartMenuActivation::None => {}
                }
            }
            CompositorAction::StartMenuEscape => {
                state.shell.start_menu.handle_escape();
            }
            CompositorAction::ShowDesktop => state.toggle_show_desktop(),
            CompositorAction::MinimizeAll => state.minimize_all_windows(),
            CompositorAction::RestoreAll => state.restore_all_windows(),
            CompositorAction::AeroShake => state.toggle_aero_shake(),
            CompositorAction::PeekWireframe(on) => state.shell.keyboard_peek_active = on,
            CompositorAction::SuperbarSlot(idx) => state.activate_superbar_slot(idx, serial),
            CompositorAction::SnapLeft => {
                if let Some(top) = state.top_focusable_window() {
                    state.snap_window_directional(&top, AeroSnapZone::LeftHalf);
                }
            }
            CompositorAction::SnapRight => {
                if let Some(top) = state.top_focusable_window() {
                    state.snap_window_directional(&top, AeroSnapZone::RightHalf);
                }
            }
            CompositorAction::MoveMonitor(dir) => {
                if let Some(top) = state.top_focusable_window() {
                    state.move_window_to_adjacent_output(&top, dir as isize);
                }
            }
            CompositorAction::MaximizeOnly => {
                if let Some(top) = state.top_focusable_window() {
                    state.maximize_window_only(&top);
                }
            }
            CompositorAction::ToggleFullscreen => {
                if let Some(top) = state.top_focusable_window() {
                    state.toggle_fullscreen_window(&top);
                }
            }
            CompositorAction::RestoreOrMinimize => {
                if let Some(top) = state.top_focusable_window() {
                    state.restore_or_minimize_window(&top);
                }
            }
            CompositorAction::SpawnBin(bin, extra) => {
                let mut argv = vec![resolve_bin_command(bin)];
                for a in extra { argv.push((*a).to_string()); }
                state.spawn_client_command(&argv);
            }
            CompositorAction::LockScreen => state.trigger_lock_screen(None),
            CompositorAction::OpenWindowSystemMenu => {
                if let Some(top) = state.top_focusable_window() {
                    if let Some(loc) = state.space.element_location(&top) {
                        let is_max = state.is_window_maximized(&top);
                        let geo = crate::config::SsdFrameGeometry::from_client_rect_ex(
                            loc,
                            top.geometry().size,
                            is_max,
                        );
                        let anchor = Point::from((
                            geo.outer.loc.x + 6,
                            geo.outer.loc.y + crate::config::AERO_TITLEBAR_H_PX,
                        ));
                        state.open_window_system_menu(&top, anchor);
                        clear_client_pointer_focus(state, time);
                    }
                }
            }
            CompositorAction::WindowMenuStep(delta) => {
                if let Some(ref mut wmenu) = state.shell.window_menu {
                    wmenu.step_selection(delta);
                }
            }
            CompositorAction::WindowMenuActivate => {
                if let Some(wmenu) = state.shell.window_menu.take() {
                    if let Some(act) = wmenu.selected_action() {
                        execute_window_menu_action(state, &wmenu.window_key, act);
                    }
                }
            }
            CompositorAction::WindowMenuMnemonic(ch) => {
                let act = state
                    .shell
                    .window_menu
                    .as_ref()
                    .and_then(|m| m.mnemonic_action(ch));
                if let Some(act) = act {
                    if let Some(wmenu) = state.shell.window_menu.take() {
                        execute_window_menu_action(state, &wmenu.window_key, act);
                    }
                }
            }
            CompositorAction::WindowMenuIgnore => {}
            CompositorAction::CycleZOrderInstant(rev) => {
                state.cycle_z_order_instant(rev, serial);
            }
            CompositorAction::WifiPassChar(ch) => {
                state.shell.flyout.wifi_password_push(ch);
            }
            CompositorAction::WifiPassBackspace => {
                state.shell.flyout.wifi_password_backspace();
            }
            CompositorAction::WifiPassCancel => {
                state.shell.flyout.wifi_password_cancel();
            }
            CompositorAction::WifiPassSubmit => {
                if let Some((ssid, pw)) = state.shell.flyout.submit_wifi_password() {
                    state
                        .shell
                        .dbus_bridge
                        .send_wifi_connect_with_password(&ssid, &pw);
                }
            }
            CompositorAction::WifiPassIgnore => {}
            CompositorAction::DesktopRenameStart => {
                state.shell.desktop.begin_rename_selected();
            }
            CompositorAction::DesktopRenameChar(ch) => {
                if let Some((_, ref mut draft)) = state.shell.desktop.renaming {
                    if draft.chars().count() < 64 {
                        draft.push(ch);
                        state.shell.desktop.generation = state.shell.desktop.generation.wrapping_add(1);
                    }
                }
            }
            CompositorAction::DesktopRenameBackspace => {
                if let Some((_, ref mut draft)) = state.shell.desktop.renaming {
                    draft.pop();
                    state.shell.desktop.generation = state.shell.desktop.generation.wrapping_add(1);
                }
            }
            CompositorAction::DesktopRenameCommit => state.shell.desktop.commit_rename(),
            CompositorAction::DesktopRenameCancel => state.shell.desktop.cancel_rename(),
            CompositorAction::DesktopArrow(dcol, drow) => {
                state.shell.desktop.navigate_arrow(dcol, drow);
            }
            CompositorAction::DesktopTypeAhead(ch) => {
                state.shell.desktop.handle_type_ahead_char(ch, Instant::now());
            }
            CompositorAction::DesktopOpenSelected => {
                for argv in state.shell.desktop.launch_selected_commands() {
                    state.spawn_client_command(&argv);
                }
            }
            CompositorAction::DesktopSelectAll => {
                state.shell.desktop.select_all();
            }
            CompositorAction::DesktopCut => {
                state.shell.desktop.copy_or_cut_selected(true);
            }
            CompositorAction::DesktopCopy => {
                state.shell.desktop.copy_or_cut_selected(false);
            }
            CompositorAction::DesktopPaste => {
                let out = state.primary_output_size();
                state.shell.desktop.paste_clipboard(out);
            }
            CompositorAction::DesktopDelete { permanent } => {
                state.shell.desktop.delete_selected(permanent);
            }
            CompositorAction::DesktopProperties => {
                if let Some(argv) = state.shell.desktop.properties_cmd_for_selected() {
                    state.spawn_client_command(&argv);
                }
            }
            CompositorAction::DismissPopups => {
                if state.shell.start_menu.open {
                    state.shell.start_menu.handle_escape();
                } else {
                    state.shell.close_all_popups();
                }
            }
        }
        state.mark_dirty();
    }
}

/// Pure classifier for Win7 Superbar tile modifier clicks (`Shift+Left`, `Ctrl+Left`, `Shift+Right`).
#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub enum SuperbarClickAction {
    LaunchNewInstance,
    CycleMruDirectly,
    OpenWindowSystemMenu,
    OpenJumpList,
    NormalActivateOrDrag,
}

pub fn classify_superbar_tile_click(
    button: u32,
    shift: bool,
    ctrl: bool,
    is_running: bool,
    window_count: usize,
) -> SuperbarClickAction {
    if button == BTN_LEFT {
        if shift {
            return SuperbarClickAction::LaunchNewInstance;
        }
        if ctrl && window_count > 1 {
            return SuperbarClickAction::CycleMruDirectly;
        }
        return SuperbarClickAction::NormalActivateOrDrag;
    }
    if button == BTN_RIGHT {
        if shift && is_running {
            return SuperbarClickAction::OpenWindowSystemMenu;
        }
        return SuperbarClickAction::OpenJumpList;
    }
    SuperbarClickAction::NormalActivateOrDrag
}

/// Pure classifier for scroll-wheel routing over shell overlays vs desktop vs client windows.
#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub enum ScrollOverlayTarget {
    Flip3d,
    VolumeAdjust,
    StartMenuScroll,
    SwallowOverlay,
    DesktopIconScale,
    ForwardClient,
}

pub fn classify_scroll_target(
    flip3d_active: bool,
    volume_active_or_tray: bool,
    start_menu_open: bool,
    other_overlay_or_bar: bool,
    ctrl_over_empty_desktop: bool,
) -> ScrollOverlayTarget {
    if flip3d_active {
        ScrollOverlayTarget::Flip3d
    } else if volume_active_or_tray {
        ScrollOverlayTarget::VolumeAdjust
    } else if start_menu_open {
        ScrollOverlayTarget::StartMenuScroll
    } else if other_overlay_or_bar {
        ScrollOverlayTarget::SwallowOverlay
    } else if ctrl_over_empty_desktop {
        ScrollOverlayTarget::DesktopIconScale
    } else {
        ScrollOverlayTarget::ForwardClient
    }
}

/// Pure solo-`Super` tap state helper: returns `true` when releasing Super should toggle Start Menu.
#[cfg_attr(not(test), allow(dead_code))]
pub fn step_solo_super_tap(
    super_pressed_alone: &mut bool,
    is_super_key: bool,
    pressed: bool,
    flip3d_active: bool,
) -> bool {
    if is_super_key {
        if pressed {
            *super_pressed_alone = true;
            false
        } else {
            let fire = *super_pressed_alone && !flip3d_active;
            *super_pressed_alone = false;
            fire
        }
    } else {
        if pressed {
            *super_pressed_alone = false;
        }
        false
    }
}

/// Pure desktop `F2` rename gating predicate: only allows desktop inline rename when NO window is focused
/// (or the desktop was explicitly clicked) and a desktop icon is selected.
#[cfg_attr(not(test), allow(dead_code))]
pub fn can_trigger_desktop_f2_rename(
    has_focused_window: bool,
    desktop_focused: bool,
    has_selected_icon: bool,
    overlays_open: bool,
) -> bool {
    !overlays_open && has_selected_icon && (desktop_focused || !has_focused_window)
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn test_solo_super_tap_toggles_start_menu_only_without_combo() {
        let mut solo = false;
        // Press Super alone -> armed, no fire yet
        assert!(!step_solo_super_tap(&mut solo, true, true, false));
        assert!(solo);
        // Release Super alone -> fires Start Menu toggle!
        assert!(step_solo_super_tap(&mut solo, true, false, false));
        assert!(!solo);

        // Press Super + E -> combo cancels solo tap
        assert!(!step_solo_super_tap(&mut solo, true, true, false));
        assert!(!step_solo_super_tap(&mut solo, false, true, false));
        assert!(!solo);
        assert!(!step_solo_super_tap(&mut solo, true, false, false));

        // Super release while Flip 3D active does NOT toggle Start Menu
        assert!(!step_solo_super_tap(&mut solo, true, true, false));
        assert!(!step_solo_super_tap(&mut solo, true, false, true));
        assert!(!solo);
    }

    #[test]
    fn test_desktop_f2_rename_never_hijacks_focused_app() {
        // Focused app window with desktop_focused=false -> F2 MUST go to app!
        assert!(!can_trigger_desktop_f2_rename(true, false, true, false));
        // Desktop explicitly focused with icon selected -> allowed
        assert!(can_trigger_desktop_f2_rename(false, true, true, false));
        // No focused window + icon selected -> allowed
        assert!(can_trigger_desktop_f2_rename(false, false, true, false));
        // No icon selected -> disallowed
        assert!(!can_trigger_desktop_f2_rename(false, true, false, false));
        // Start Menu or modal open -> disallowed
        assert!(!can_trigger_desktop_f2_rename(false, true, true, true));
    }

    #[test]
    fn test_superbar_modifier_click_dispatch_and_scroll_overlay_routing() {
        // Shift+Left launches new instance; Ctrl+Left cycles multi-window MRU directly
        assert_eq!(
            classify_superbar_tile_click(BTN_LEFT, true, false, true, 2),
            SuperbarClickAction::LaunchNewInstance
        );
        assert_eq!(
            classify_superbar_tile_click(BTN_LEFT, false, true, true, 3),
            SuperbarClickAction::CycleMruDirectly
        );
        assert_eq!(
            classify_superbar_tile_click(BTN_LEFT, false, true, true, 1),
            SuperbarClickAction::NormalActivateOrDrag
        );
        // Shift+Right on running tile opens Window System Menu; plain Right opens Jump List
        assert_eq!(
            classify_superbar_tile_click(BTN_RIGHT, true, false, true, 1),
            SuperbarClickAction::OpenWindowSystemMenu
        );
        assert_eq!(
            classify_superbar_tile_click(BTN_RIGHT, false, false, true, 1),
            SuperbarClickAction::OpenJumpList
        );
        assert_eq!(
            classify_superbar_tile_click(BTN_RIGHT, true, false, false, 0),
            SuperbarClickAction::OpenJumpList
        );

        // Scroll routing captures Flip3D, Volume, Start Menu, generic overlays, and Ctrl+Wheel desktop scaling
        assert_eq!(
            classify_scroll_target(true, false, false, false, false),
            ScrollOverlayTarget::Flip3d
        );
        assert_eq!(
            classify_scroll_target(false, true, false, true, false),
            ScrollOverlayTarget::VolumeAdjust
        );
        assert_eq!(
            classify_scroll_target(false, false, true, false, false),
            ScrollOverlayTarget::StartMenuScroll
        );
        assert_eq!(
            classify_scroll_target(false, false, false, true, false),
            ScrollOverlayTarget::SwallowOverlay
        );
        assert_eq!(
            classify_scroll_target(false, false, false, false, true),
            ScrollOverlayTarget::DesktopIconScale
        );
        assert_eq!(
            classify_scroll_target(false, false, false, false, false),
            ScrollOverlayTarget::ForwardClient
        );
    }

    #[test]
    fn test_lockscreen_pointer_routes_to_matching_monitor_origin() {
        let outputs = vec![
            ("HDMI-A-1".to_string(), Rectangle::new(Point::from((0, 0)), Size::from((2560, 1440)))),
            ("DP-1".to_string(), Rectangle::new(Point::from((2560, 0)), Size::from((1920, 1080)))),
        ];
        // Pointer on primary monitor -> origin (0, 0)
        let r1 = lockscreen_output_origin_for_pointer(Point::from((800.0, 500.0)), &outputs).unwrap();
        assert_eq!(r1.0, "HDMI-A-1");
        assert_eq!(r1.1, Point::from((0.0, 0.0)));

        // Pointer on secondary monitor -> origin (2560, 0) so Smithay delivers local (200, 300) to DP-1 lock surface!
        let ptr2 = Point::from((2760.0, 300.0));
        let r2 = lockscreen_output_origin_for_pointer(ptr2, &outputs).unwrap();
        assert_eq!(r2.0, "DP-1");
        assert_eq!(r2.1, Point::from((2560.0, 0.0)));
        assert_eq!(ptr2.x - r2.1.x, 200.0);
        assert_eq!(ptr2.y - r2.1.y, 300.0);
    }

    #[test]
    fn test_csd_window_surface_render_origin_and_popup_hit_align_with_shadow_geometry() {
        // GTK4 CSD window (e.g. aero7-explorer / aero7-control-panel) with box-shadow inset (54, 42)
        // placed at space_loc = (700, 260). Visible top-left is drawn at (700, 260), while the
        // wl_surface buffer (0, 0) is drawn at render_loc = (646, 218).
        let space_loc = Point::from((700, 260));
        let geo_loc = Point::from((54, 42));
        let render_loc = window_surface_render_origin(space_loc, geo_loc);
        assert_eq!(render_loc, Point::from((646, 218)));

        // Clicking visible window pixel (10, 12) => screen (710, 272) must deliver buffer-local
        // coordinate (54 + 10, 42 + 12) = (64, 54) to GTK4, NOT (10, 12)!
        let screen_pt = Point::from((710.0, 272.0));
        let surface_local = screen_pt - render_loc.to_f64();
        assert_eq!(surface_local, Point::from((64.0, 54.0)));

        // Zero-shadow SSD/X11 window: render_loc == space_loc unchanged
        assert_eq!(
            window_surface_render_origin(space_loc, Point::from((0, 0))),
            space_loc
        );

        // Shadowed GTK4 popup anchored at (100, 80) inside window with shadow inset (12, 10) and visible 200x160:
        // Visible popup occupies screen [800..1000, 340..500].
        let pop_geo = Rectangle::new(Point::from((12, 10)), Size::from((200, 160)));
        assert!(point_in_popup_visible_geometry(
            Point::from((805.0, 345.0)),
            space_loc,
            Point::from((100, 80)),
            pop_geo,
        ));
        assert!(point_in_popup_visible_geometry(
            Point::from((995.0, 495.0)),
            space_loc,
            Point::from((100, 80)),
            pop_geo,
        ));
        assert!(!point_in_popup_visible_geometry(
            Point::from((795.0, 345.0)),
            space_loc,
            Point::from((100, 80)),
            pop_geo,
        ));
    }

    #[test]
    fn test_interactive_resize_pointer_grab_clears_click_grab_and_restores_hover_and_second_resize() {
        use smithay::{
            input::{
                Seat, SeatState,
                keyboard::{KeyboardTarget, KeysymHandle, ModifiersState},
                pointer::{PointerTarget, RelativeMotionEvent},
                touch::{
                    DownEvent, MotionEvent as TouchMotionEvent, OrientationEvent, ShapeEvent,
                    TouchTarget, UpEvent,
                },
            },
            utils::{IsAlive, Serial},
        };

        #[derive(Debug, Clone, PartialEq)]
        enum Ev {
            Enter(i32, i32),
            Motion(i32, i32),
            Leave,
            Button(u32, ButtonState),
        }

        #[derive(Debug, Clone, PartialEq, Eq)]
        struct MockTarget(u32);

        impl IsAlive for MockTarget {
            fn alive(&self) -> bool {
                true
            }
        }

        struct MockSeatData {
            seat_state: SeatState<Self>,
            events: Vec<Ev>,
        }

        impl SeatHandler for MockSeatData {
            type KeyboardFocus = MockTarget;
            type PointerFocus = MockTarget;
            type TouchFocus = MockTarget;

            fn seat_state(&mut self) -> &mut SeatState<Self> {
                &mut self.seat_state
            }
        }

        impl KeyboardTarget<MockSeatData> for MockTarget {
            fn enter(&self, _: &Seat<MockSeatData>, _: &mut MockSeatData, _: Vec<KeysymHandle<'_>>, _: Serial) {}
            fn leave(&self, _: &Seat<MockSeatData>, _: &mut MockSeatData, _: Serial) {}
            fn key(
                &self,
                _: &Seat<MockSeatData>,
                _: &mut MockSeatData,
                _: KeysymHandle<'_>,
                _: KeyState,
                _: Serial,
                _: u32,
            ) {
            }
            fn modifiers(&self, _: &Seat<MockSeatData>, _: &mut MockSeatData, _: ModifiersState, _: Serial) {}
        }

        impl TouchTarget<MockSeatData> for MockTarget {
            fn down(&self, _: &Seat<MockSeatData>, _: &mut MockSeatData, _: &DownEvent, _: Serial) {}
            fn up(&self, _: &Seat<MockSeatData>, _: &mut MockSeatData, _: &UpEvent, _: Serial) {}
            fn motion(&self, _: &Seat<MockSeatData>, _: &mut MockSeatData, _: &TouchMotionEvent, _: Serial) {}
            fn frame(&self, _: &Seat<MockSeatData>, _: &mut MockSeatData, _: Serial) {}
            fn cancel(&self, _: &Seat<MockSeatData>, _: &mut MockSeatData, _: Serial) {}
            fn shape(&self, _: &Seat<MockSeatData>, _: &mut MockSeatData, _: &ShapeEvent, _: Serial) {}
            fn orientation(&self, _: &Seat<MockSeatData>, _: &mut MockSeatData, _: &OrientationEvent, _: Serial) {}
        }

        impl PointerTarget<MockSeatData> for MockTarget {
            fn enter(&self, _: &Seat<MockSeatData>, data: &mut MockSeatData, event: &MotionEvent) {
                data.events.push(Ev::Enter(event.location.x.round() as i32, event.location.y.round() as i32));
            }
            fn motion(&self, _: &Seat<MockSeatData>, data: &mut MockSeatData, event: &MotionEvent) {
                data.events.push(Ev::Motion(event.location.x.round() as i32, event.location.y.round() as i32));
            }
            fn relative_motion(&self, _: &Seat<MockSeatData>, _: &mut MockSeatData, _: &RelativeMotionEvent) {}
            fn button(&self, _: &Seat<MockSeatData>, data: &mut MockSeatData, event: &ButtonEvent) {
                data.events.push(Ev::Button(event.button, event.state));
            }
            fn axis(&self, _: &Seat<MockSeatData>, _: &mut MockSeatData, _: AxisFrame) {}
            fn frame(&self, _: &Seat<MockSeatData>, _: &mut MockSeatData) {}
            fn gesture_swipe_begin(&self, _: &Seat<MockSeatData>, _: &mut MockSeatData, _: &GestureSwipeBeginEvent) {}
            fn gesture_swipe_update(&self, _: &Seat<MockSeatData>, _: &mut MockSeatData, _: &GestureSwipeUpdateEvent) {}
            fn gesture_swipe_end(&self, _: &Seat<MockSeatData>, _: &mut MockSeatData, _: &GestureSwipeEndEvent) {}
            fn gesture_pinch_begin(&self, _: &Seat<MockSeatData>, _: &mut MockSeatData, _: &GesturePinchBeginEvent) {}
            fn gesture_pinch_update(&self, _: &Seat<MockSeatData>, _: &mut MockSeatData, _: &GesturePinchUpdateEvent) {}
            fn gesture_pinch_end(&self, _: &Seat<MockSeatData>, _: &mut MockSeatData, _: &GesturePinchEndEvent) {}
            fn gesture_hold_begin(&self, _: &Seat<MockSeatData>, _: &mut MockSeatData, _: &GestureHoldBeginEvent) {}
            fn gesture_hold_end(&self, _: &Seat<MockSeatData>, _: &mut MockSeatData, _: &GestureHoldEndEvent) {}
            fn leave(&self, _: &Seat<MockSeatData>, data: &mut MockSeatData, _: Serial, _: u32) {
                data.events.push(Ev::Leave);
            }
        }

        let mut seat_state: SeatState<MockSeatData> = SeatState::new();
        let mut seat = seat_state.new_seat("seat0");
        let pointer = seat.add_pointer();
        let mut data = MockSeatData {
            seat_state,
            events: Vec::new(),
        };

        let target = MockTarget(1);
        let old_origin = Point::from((100.0, 100.0));
        let edge_pt = Point::from((960.0, 300.0));

        // 1. Pointer enters Control Panel CSD window near right edge.
        let s1 = SERIAL_COUNTER.next_serial();
        pointer.motion(&mut data, Some((target.clone(), old_origin)), &MotionEvent { location: edge_pt, serial: s1, time: 10 });
        pointer.frame(&mut data);
        assert_eq!(data.events, vec![Ev::Enter(860, 200)]);

        // 2. Left press on edge: client gets Pressed, Smithay installs ClickGrab with `press_serial`.
        let press_serial = SERIAL_COUNTER.next_serial();
        pointer.button(&mut data, &ButtonEvent { button: BTN_LEFT, state: ButtonState::Pressed, serial: press_serial, time: 20 });
        pointer.frame(&mut data);
        assert!(pointer.has_grab(press_serial));
        assert_eq!(data.events.last(), Some(&Ev::Button(BTN_LEFT, ButtonState::Pressed)));

        // 3. Client sends xdg_toplevel::resize_request(press_serial) -> compositor installs CompositorInteractiveGrab(Focus::Clear).
        pointer.set_grab(
            &mut data,
            CompositorInteractiveGrab {
                start_data: PointerGrabStartData {
                    focus: None,
                    button: BTN_LEFT,
                    location: edge_pt,
                },
            },
            press_serial,
            PointerFocusMode::Clear,
        );
        pointer.frame(&mut data);
        // Client MUST receive Leave immediately so GTK4 clears GDK_BUTTON1_MASK / implicit grab!
        assert_eq!(data.events.last(), Some(&Ev::Leave));
        assert!(pointer.current_focus().is_none());

        // 4. User releases BTN_LEFT after resizing width (+140px; suppose left edge moved to x=80 too).
        let rel_serial = SERIAL_COUNTER.next_serial();
        let ev_count_before_release = data.events.len();
        pointer.button(&mut data, &ButtonEvent { button: BTN_LEFT, state: ButtonState::Released, serial: rel_serial, time: 60 });
        pointer.frame(&mut data);
        // CompositorInteractiveGrab MUST drain BTN_LEFT, unset itself, and emit ZERO stray Released to client!
        assert!(!pointer.is_grabbed(), "CompositorInteractiveGrab must unset on BTN_LEFT release");
        assert_eq!(data.events.len(), ev_count_before_release, "No stray Button(Released) should be sent after Leave");

        // 5. Compositor immediately re-evaluates fresh surface focus at post-resize origin (80, 100).
        let new_origin = Point::from((80.0, 100.0));
        let hover_pt = Point::from((420.0, 260.0));
        let s3 = SERIAL_COUNTER.next_serial();
        pointer.motion(&mut data, Some((target.clone(), new_origin)), &MotionEvent { location: hover_pt, serial: s3, time: 70 });
        pointer.frame(&mut data);
        assert_eq!(data.events.last(), Some(&Ev::Enter(340, 160)));

        // 6. Moving over Personalization UI elements delivers Motion at the NEW window origin (not stale ClickGrab origin!).
        let s4 = SERIAL_COUNTER.next_serial();
        pointer.motion(&mut data, Some((target.clone(), new_origin)), &MotionEvent { location: Point::from((520.0, 260.0)), serial: s4, time: 80 });
        pointer.frame(&mut data);
        assert_eq!(data.events.last(), Some(&Ev::Motion(440, 160)));

        // 7. Second edge resize: left press acquires a fresh ClickGrab with `press_serial_2`, while old serial is rejected!
        let press_serial_2 = SERIAL_COUNTER.next_serial();
        pointer.button(&mut data, &ButtonEvent { button: BTN_LEFT, state: ButtonState::Pressed, serial: press_serial_2, time: 90 });
        pointer.frame(&mut data);
        assert!(pointer.has_grab(press_serial_2), "Second resize press must acquire a fresh ClickGrab");
        assert!(!pointer.has_grab(press_serial), "Stale first press serial must never match");
        assert_eq!(data.events.last(), Some(&Ev::Button(BTN_LEFT, ButtonState::Pressed)));
    }
}
