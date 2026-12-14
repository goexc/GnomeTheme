#include "state_machine.h"

#include <string.h>

/* Individual modifier key bits for kmod_keys_down */
#define KMOD_BIT_LCTRL   (1u << 0)
#define KMOD_BIT_RCTRL   (1u << 1)
#define KMOD_BIT_LALT    (1u << 2)
#define KMOD_BIT_RALT    (1u << 3)
#define KMOD_BIT_LSHIFT  (1u << 4)
#define KMOD_BIT_RSHIFT  (1u << 5)
#define KMOD_BIT_LMETA   (1u << 6)
#define KMOD_BIT_RMETA   (1u << 7)

static uint32_t isqrt64(uint64_t n)
{
    uint64_t x = n;
    uint64_t y = (x + 1u) >> 1;
    while (y < x) {
        x = y;
        y = (x + n / x) >> 1;
    }
    return (uint32_t)x;
}

static int mouse_btn_index(uint16_t code)
{
    if (code >= BTN_MOUSE && code < BTN_MOUSE + 16) {
        return (int)(code - BTN_MOUSE);
    }
    return -1;
}

static uint32_t mouse_btn_bit(uint16_t code)
{
    int idx = mouse_btn_index(code);
    return (idx >= 0) ? (1u << (unsigned int)idx) : 0u;
}

static bool phys_mouse_is_down(const wg_state_machine_t *sm, uint16_t code)
{
    uint32_t bit = mouse_btn_bit(code);
    return bit != 0u && (sm->phys_mouse_down & bit) != 0u;
}

static void virt_kbd_set(wg_state_machine_t *sm, uint16_t code, bool down)
{
    if (code >= KEY_MAX) {
        return;
    }
    if (down) {
        sm->virt_kbd_down[code >> 3] |= (uint8_t)(1u << (code & 7u));
    } else {
        sm->virt_kbd_down[code >> 3] &= (uint8_t)~(1u << (code & 7u));
    }
}

static bool virt_kbd_is_down(const wg_state_machine_t *sm, uint16_t code)
{
    if (code >= KEY_MAX) {
        return false;
    }
    return (sm->virt_kbd_down[code >> 3] & (uint8_t)(1u << (code & 7u))) != 0u;
}

static void emit_event(wg_state_machine_t *sm, const wg_out_event_t *ev)
{
    if (sm->cb.send_event && sm->daemon_connected) {
        sm->cb.send_event(sm->cb_ctx, ev);
    }
}

static void forward_mouse_key(wg_state_machine_t *sm, uint16_t code, int32_t value)
{
    uint32_t bit = mouse_btn_bit(code);
    if (bit != 0u) {
        if (value != 0) {
            sm->virt_mouse_down |= bit;
        } else {
            sm->virt_mouse_down &= ~bit;
        }
    }
    if (sm->cb.emit_mouse_key) {
        sm->cb.emit_mouse_key(sm->cb_ctx, code, value);
    }
    sm->mouse_frame_dirty = true;
}

static void forward_mouse_rel(wg_state_machine_t *sm, uint16_t code, int32_t value)
{
    if (sm->cb.emit_mouse_rel) {
        sm->cb.emit_mouse_rel(sm->cb_ctx, code, value);
    }
    sm->mouse_frame_dirty = true;
}

static void flush_mouse_syn(wg_state_machine_t *sm)
{
    if (sm->cb.emit_mouse_syn) {
        sm->cb.emit_mouse_syn(sm->cb_ctx);
    }
    sm->mouse_frame_dirty = false;
}

static void replay_mouse_click(wg_state_machine_t *sm, uint16_t code)
{
    if (sm->mouse_frame_dirty) {
        flush_mouse_syn(sm);
    }
    forward_mouse_key(sm, code, 1);
    flush_mouse_syn(sm);
    forward_mouse_key(sm, code, 0);
    flush_mouse_syn(sm);
}

static void forward_kbd_key(wg_state_machine_t *sm, uint16_t code, int32_t value)
{
    if (value == 1) {
        virt_kbd_set(sm, code, true);
    } else if (value == 0) {
        virt_kbd_set(sm, code, false);
    }
    if (sm->cb.emit_kbd_key) {
        sm->cb.emit_kbd_key(sm->cb_ctx, code, value);
    }
}

static void replay_kbd_tap(wg_state_machine_t *sm, uint16_t code)
{
    forward_kbd_key(sm, code, 1);
    forward_kbd_key(sm, code, 0);
}

static bool is_intercept_active(const wg_state_machine_t *sm)
{
    return sm->daemon_connected && !sm->paused && !sm->passthrough;
}

static bool is_super_enabled(const wg_state_machine_t *sm)
{
    return sm->cfg.enable_super_trigger || ((sm->cfg.trigger_mask & WG_TRIG_SUPER) != 0u);
}

static uint32_t phys_btn_to_trigger(uint16_t code, bool left_handed)
{
    if (left_handed) {
        if (code == BTN_LEFT) {
            return WG_TRIG_RIGHT;
        }
        if (code == BTN_RIGHT) {
            return WG_TRIG_NONE;
        }
    } else {
        if (code == BTN_RIGHT) {
            return WG_TRIG_RIGHT;
        }
        if (code == BTN_LEFT) {
            return WG_TRIG_NONE;
        }
    }
    if (code == BTN_MIDDLE) {
        return WG_TRIG_MIDDLE;
    }
    if (code == BTN_SIDE) {
        return WG_TRIG_X1;
    }
    if (code == BTN_EXTRA) {
        return WG_TRIG_X2;
    }
    return WG_TRIG_NONE;
}

static uint32_t phys_btn_to_modifier(uint16_t code, bool left_handed)
{
    if (left_handed) {
        if (code == BTN_LEFT) {
            return WG_MOD_RIGHT;
        }
        if (code == BTN_RIGHT) {
            return WG_MOD_LEFT;
        }
    } else {
        if (code == BTN_LEFT) {
            return WG_MOD_LEFT;
        }
        if (code == BTN_RIGHT) {
            return WG_MOD_RIGHT;
        }
    }
    if (code == BTN_MIDDLE) {
        return WG_MOD_MIDDLE;
    }
    if (code == BTN_SIDE) {
        return WG_MOD_X1;
    }
    if (code == BTN_EXTRA) {
        return WG_MOD_X2;
    }
    return WG_MOD_NONE;
}

static uint32_t current_dist(const wg_state_machine_t *sm)
{
    uint64_t dx = (uint64_t)(sm->accum_dx < 0 ? -sm->accum_dx : sm->accum_dx);
    uint64_t dy = (uint64_t)(sm->accum_dy < 0 ? -sm->accum_dy : sm->accum_dy);
    return isqrt64(dx * dx + dy * dy);
}

static void reset_to_idle(wg_state_machine_t *sm)
{
    sm->state = WG_STATE_IDLE;
    sm->active_trigger = WG_TRIG_NONE;
    sm->active_phys_code = 0;
    sm->active_is_super = false;
    sm->accum_dx = 0;
    sm->accum_dy = 0;
    sm->trigger_down_mono_ms = 0;
    sm->last_move_mono_ms = 0;
}

static void enter_gesture_state(wg_state_machine_t *sm,
                                uint32_t dist,
                                int64_t now_mono_ms,
                                int64_t now_real_ms)
{
    sm->state = WG_STATE_GESTURE;
    sm->last_move_mono_ms = now_mono_ms;

    wg_out_event_t ev;
    memset(&ev, 0, sizeof(ev));
    ev.type = WG_OUT_EV_GESTURE_START;
    ev.u.gesture_start.btn = sm->active_trigger;
    ev.u.gesture_start.dist = dist;
    ev.u.gesture_start.ts = now_real_ms;
    emit_event(sm, &ev);
}

static void emit_modifier_event(wg_state_machine_t *sm,
                                uint32_t mod,
                                int64_t now_real_ms)
{
    wg_out_event_t ev;
    memset(&ev, 0, sizeof(ev));
    ev.type = WG_OUT_EV_MODIFIER;
    ev.u.modifier.btn = sm->active_trigger;
    ev.u.modifier.mod = mod;
    ev.u.modifier.ts = now_real_ms;
    emit_event(sm, &ev);
}

/* ---------------- Public API ---------------- */

void wg_sm_init(wg_state_machine_t *sm, const wg_sm_callbacks_t *cb, void *cb_ctx)
{
    if (!sm) {
        return;
    }
    memset(sm, 0, sizeof(*sm));
    wg_config_init_defaults(&sm->cfg);
    if (cb) {
        sm->cb = *cb;
    }
    sm->cb_ctx = cb_ctx;
    sm->state = WG_STATE_IDLE;
}

void wg_sm_set_config(wg_state_machine_t *sm, const wg_config_t *cfg)
{
    if (!sm || !cfg) {
        return;
    }
    sm->cfg = *cfg;
}

void wg_sm_set_daemon_state(wg_state_machine_t *sm,
                            bool paused,
                            bool passthrough,
                            wg_state_reason_t reason)
{
    if (!sm) {
        return;
    }
    sm->paused = paused;
    sm->passthrough = passthrough;
    sm->reason = reason;

    /* If interception became inactive while holding a gesture, cancel cleanly without clicking */
    if (!is_intercept_active(sm) &&
        (sm->state == WG_STATE_WITHHELD || sm->state == WG_STATE_GESTURE)) {
        sm->state = WG_STATE_CANCELED_WAIT_UP;
    }
}

void wg_sm_on_connect(wg_state_machine_t *sm)
{
    if (!sm) {
        return;
    }
    sm->daemon_connected = true;
    sm->paused = false;
    sm->passthrough = false;
    sm->reason = WG_REASON_OK;
    reset_to_idle(sm);
}

void wg_sm_release_virtual_mouse_buttons(wg_state_machine_t *sm)
{
    if (!sm) {
        return;
    }
    bool any = false;
    for (int i = 0; i < 16; i++) {
        uint32_t bit = 1u << (unsigned int)i;
        if ((sm->virt_mouse_down & bit) != 0u) {
            forward_mouse_key(sm, (uint16_t)(BTN_MOUSE + i), 0);
            any = true;
        }
    }
    if (any || sm->mouse_frame_dirty) {
        flush_mouse_syn(sm);
    }
}

void wg_sm_release_virtual_kbd_keys(wg_state_machine_t *sm)
{
    if (!sm) {
        return;
    }
    for (uint16_t code = 1; code < KEY_MAX; code++) {
        if (virt_kbd_is_down(sm, code)) {
            forward_kbd_key(sm, code, 0);
        }
    }
}

void wg_sm_on_disconnect(wg_state_machine_t *sm)
{
    if (!sm) {
        return;
    }
    sm->daemon_connected = false;
    sm->paused = false;
    sm->passthrough = false;
    sm->reason = WG_REASON_OK;
    reset_to_idle(sm);
    sm->swallowed_mouse_mask = 0;
    sm->pause_swallowed_code = 0;

    /* Guarantee zero stuck virtual mouse buttons or keyboard keys */
    wg_sm_release_virtual_mouse_buttons(sm);
    wg_sm_release_virtual_kbd_keys(sm);
}

void wg_sm_on_device_removed(wg_state_machine_t *sm, bool was_mouse, bool was_kbd)
{
    if (!sm) {
        return;
    }
    if (was_mouse) {
        if (sm->state != WG_STATE_IDLE && !sm->active_is_super) {
            reset_to_idle(sm);
        }
        sm->phys_mouse_down = 0;
        sm->swallowed_mouse_mask = 0;
        wg_sm_release_virtual_mouse_buttons(sm);
    }
    if (was_kbd) {
        if (sm->state != WG_STATE_IDLE && sm->active_is_super) {
            reset_to_idle(sm);
        }
        sm->kmod_keys_down = 0;
        sm->phys_kmods = 0;
        sm->pause_swallowed_code = 0;
        wg_sm_release_virtual_kbd_keys(sm);
    }
}

void wg_sm_cancel_gesture(wg_state_machine_t *sm, bool replay_normal)
{
    if (!sm) {
        return;
    }
    if (sm->state != WG_STATE_WITHHELD && sm->state != WG_STATE_GESTURE) {
        return;
    }
    if (replay_normal) {
        if (sm->active_is_super) {
            replay_kbd_tap(sm, sm->active_phys_code);
        } else {
            replay_mouse_click(sm, sm->active_phys_code);
        }
    }
    sm->state = WG_STATE_CANCELED_WAIT_UP;
}

bool wg_sm_want_kbd_grab(const wg_state_machine_t *sm)
{
    if (!sm) {
        return false;
    }
    if (sm->active_is_super && sm->state != WG_STATE_IDLE) {
        return true;
    }
    return is_intercept_active(sm) && is_super_enabled(sm);
}

bool wg_sm_want_mouse_grab(const wg_state_machine_t *sm)
{
    return sm && sm->daemon_connected;
}

/* ---------------- Mouse Event Handling ---------------- */

static bool is_wheel_rel_code(uint16_t code)
{
    if (code == REL_WHEEL || code == REL_HWHEEL) {
        return true;
    }
#ifdef REL_WHEEL_HI_RES
    if (code == REL_WHEEL_HI_RES) {
        return true;
    }
#endif
#ifdef REL_HWHEEL_HI_RES
    if (code == REL_HWHEEL_HI_RES) {
        return true;
    }
#endif
    return false;
}

static void handle_mouse_rel(wg_state_machine_t *sm,
                             uint16_t code,
                             int32_t value,
                             int64_t now_mono_ms,
                             int64_t now_real_ms)
{
    /* L2 invariant: ALWAYS forward REL_X / REL_Y immediately untouched! */
    if (code == REL_X || code == REL_Y) {
        forward_mouse_rel(sm, code, value);

        if (value == 0) {
            return;
        }
        if (sm->state == WG_STATE_WITHHELD) {
            if (code == REL_X) {
                sm->accum_dx += value;
            } else {
                sm->accum_dy += value;
            }
            uint32_t d = current_dist(sm);
            uint32_t thresh = (sm->cfg.initial_valid_move > 0)
                                  ? (uint32_t)sm->cfg.initial_valid_move
                                  : 1u;
            if (d >= thresh) {
                enter_gesture_state(sm, d, now_mono_ms, now_real_ms);
            }
        } else if (sm->state == WG_STATE_GESTURE) {
            sm->last_move_mono_ms = now_mono_ms;
        }
        return;
    }

    if (is_wheel_rel_code(code)) {
        if (sm->state == WG_STATE_WITHHELD || sm->state == WG_STATE_GESTURE) {
            /* Swallow all wheel & hi-res wheel events during active gesture */
            if (code == REL_WHEEL && value != 0) {
                if (sm->state == WG_STATE_WITHHELD) {
                    enter_gesture_state(sm, current_dist(sm), now_mono_ms, now_real_ms);
                } else {
                    sm->last_move_mono_ms = now_mono_ms;
                }
                uint32_t mod = (value > 0) ? WG_MOD_WHEEL_UP : WG_MOD_WHEEL_DOWN;
                int32_t steps = (value > 0) ? value : -value;
                if (steps > 8) {
                    steps = 8;
                }
                for (int32_t i = 0; i < steps; i++) {
                    emit_modifier_event(sm, mod, now_real_ms);
                }
            }
            return;
        }
        forward_mouse_rel(sm, code, value);
        return;
    }

    /* Any other EV_REL axis: forward verbatim */
    forward_mouse_rel(sm, code, value);
}

void wg_sm_handle_mouse_abs_delta(wg_state_machine_t *sm,
                                  bool is_y,
                                  int32_t px_delta,
                                  int64_t now_mono_ms,
                                  int64_t now_real_ms)
{
    if (!sm || px_delta == 0) {
        return;
    }
    if (sm->state == WG_STATE_WITHHELD) {
        if (!is_y) {
            sm->accum_dx += px_delta;
        } else {
            sm->accum_dy += px_delta;
        }
        uint32_t d = current_dist(sm);
        uint32_t thresh = (sm->cfg.initial_valid_move > 0)
                              ? (uint32_t)sm->cfg.initial_valid_move
                              : 1u;
        if (d >= thresh) {
            enter_gesture_state(sm, d, now_mono_ms, now_real_ms);
        }
    } else if (sm->state == WG_STATE_GESTURE) {
        sm->last_move_mono_ms = now_mono_ms;
    }
}

static void handle_mouse_key(wg_state_machine_t *sm,
                             uint16_t code,
                             int32_t value,
                             int64_t now_mono_ms,
                             int64_t now_real_ms)
{
    if (value != 0 && value != 1) {
        return;
    }

    uint32_t bit = mouse_btn_bit(code);
    if (bit != 0u) {
        if (value == 1) {
            sm->phys_mouse_down |= bit;
        } else {
            sm->phys_mouse_down &= ~bit;
        }
    }

    if (sm->state == WG_STATE_IDLE) {
        if (value == 0) {
            if (bit != 0u && (sm->swallowed_mouse_mask & bit) != 0u) {
                sm->swallowed_mouse_mask &= ~bit;
                return;
            }
            forward_mouse_key(sm, code, 0);
            return;
        }

        /* Shift + Left + Middle toggles tray icon visibility (unless locked) */
        if (sm->daemon_connected &&
            sm->reason != WG_REASON_LOCKED &&
            (sm->phys_kmods & WG_KMOD_SHIFT) != 0u) {
            uint16_t logical_left = sm->cfg.left_handed ? BTN_RIGHT : BTN_LEFT;
            bool is_tray_combo =
                (code == BTN_MIDDLE && phys_mouse_is_down(sm, logical_left)) ||
                (code == logical_left && phys_mouse_is_down(sm, BTN_MIDDLE));
            if (is_tray_combo) {
                if (bit != 0u) {
                    sm->swallowed_mouse_mask |= bit;
                }
                wg_out_event_t ev;
                memset(&ev, 0, sizeof(ev));
                ev.type = WG_OUT_EV_TRAY_TOGGLE;
                ev.u.simple_ts.ts = now_real_ms;
                emit_event(sm, &ev);
                return;
            }
        }

        if (!is_intercept_active(sm)) {
            forward_mouse_key(sm, code, 1);
            return;
        }

        uint32_t trig = phys_btn_to_trigger(code, sm->cfg.left_handed);
        if (trig != WG_TRIG_NONE && (sm->cfg.trigger_mask & trig) != 0u) {
            sm->state = WG_STATE_WITHHELD;
            sm->active_trigger = trig;
            sm->active_phys_code = code;
            sm->active_is_super = false;
            sm->accum_dx = 0;
            sm->accum_dy = 0;
            sm->trigger_down_mono_ms = now_mono_ms;
            sm->last_move_mono_ms = now_mono_ms;

            wg_out_event_t ev;
            memset(&ev, 0, sizeof(ev));
            ev.type = WG_OUT_EV_TRIGGER_DOWN;
            ev.u.trigger_down.btn = trig;
            ev.u.trigger_down.ts = now_real_ms;
            emit_event(sm, &ev);
            return;
        }

        forward_mouse_key(sm, code, 1);
        return;
    }

    if (sm->state == WG_STATE_WITHHELD) {
        if (value == 0) {
            if (!sm->active_is_super && code == sm->active_phys_code) {
                uint32_t trig = sm->active_trigger;
                uint16_t pcode = sm->active_phys_code;
                reset_to_idle(sm);
                replay_mouse_click(sm, pcode);

                wg_out_event_t ev;
                memset(&ev, 0, sizeof(ev));
                ev.type = WG_OUT_EV_TRIGGER_UP;
                ev.u.trigger_up.btn = trig;
                ev.u.trigger_up.was_gesture = false;
                ev.u.trigger_up.ts = now_real_ms;
                emit_event(sm, &ev);
                return;
            }
            if (bit != 0u && (sm->swallowed_mouse_mask & bit) != 0u) {
                sm->swallowed_mouse_mask &= ~bit;
                return;
            }
            forward_mouse_key(sm, code, 0);
            return;
        }

        /* value == 1 while WITHHELD */
        if (!sm->active_is_super && code == sm->active_phys_code) {
            return;
        }
        uint32_t mod = phys_btn_to_modifier(code, sm->cfg.left_handed);
        if (mod != WG_MOD_NONE) {
            if (bit != 0u) {
                sm->swallowed_mouse_mask |= bit;
            }
            enter_gesture_state(sm, current_dist(sm), now_mono_ms, now_real_ms);
            emit_modifier_event(sm, mod, now_real_ms);
            return;
        }
        forward_mouse_key(sm, code, 1);
        return;
    }

    if (sm->state == WG_STATE_GESTURE) {
        if (value == 0) {
            if (!sm->active_is_super && code == sm->active_phys_code) {
                uint32_t trig = sm->active_trigger;
                reset_to_idle(sm);

                wg_out_event_t ev;
                memset(&ev, 0, sizeof(ev));
                ev.type = WG_OUT_EV_TRIGGER_UP;
                ev.u.trigger_up.btn = trig;
                ev.u.trigger_up.was_gesture = true;
                ev.u.trigger_up.ts = now_real_ms;
                emit_event(sm, &ev);
                return;
            }
            if (bit != 0u && (sm->swallowed_mouse_mask & bit) != 0u) {
                sm->swallowed_mouse_mask &= ~bit;
                return;
            }
            forward_mouse_key(sm, code, 0);
            return;
        }

        /* value == 1 while GESTURE */
        if (!sm->active_is_super && code == sm->active_phys_code) {
            return;
        }
        uint32_t mod = phys_btn_to_modifier(code, sm->cfg.left_handed);
        if (mod != WG_MOD_NONE) {
            if (bit != 0u) {
                sm->swallowed_mouse_mask |= bit;
            }
            sm->last_move_mono_ms = now_mono_ms;
            emit_modifier_event(sm, mod, now_real_ms);
            return;
        }
        forward_mouse_key(sm, code, 1);
        return;
    }

    if (sm->state == WG_STATE_PASSTHROUGH_HOLD) {
        if (value == 0 && !sm->active_is_super && code == sm->active_phys_code) {
            reset_to_idle(sm);
            forward_mouse_key(sm, code, 0);
            return;
        }
        if (value == 0 && bit != 0u && (sm->swallowed_mouse_mask & bit) != 0u) {
            sm->swallowed_mouse_mask &= ~bit;
            return;
        }
        forward_mouse_key(sm, code, value);
        return;
    }

    if (sm->state == WG_STATE_CANCELED_WAIT_UP) {
        if (value == 0 && !sm->active_is_super && code == sm->active_phys_code) {
            reset_to_idle(sm);
            return;
        }
        if (value == 0 && bit != 0u && (sm->swallowed_mouse_mask & bit) != 0u) {
            sm->swallowed_mouse_mask &= ~bit;
            return;
        }
        forward_mouse_key(sm, code, value);
        return;
    }
}

void wg_sm_handle_mouse_event(wg_state_machine_t *sm,
                              uint16_t type,
                              uint16_t code,
                              int32_t value,
                              int64_t now_mono_ms,
                              int64_t now_real_ms)
{
    if (!sm) {
        return;
    }
    if (type == EV_REL) {
        handle_mouse_rel(sm, code, value, now_mono_ms, now_real_ms);
    } else if (type == EV_KEY) {
        handle_mouse_key(sm, code, value, now_mono_ms, now_real_ms);
    } else if (type == EV_SYN && code == SYN_REPORT) {
        if (sm->mouse_frame_dirty) {
            flush_mouse_syn(sm);
        }
    }
}

/* ---------------- Keyboard Event Handling ---------------- */

static void update_kmod_state(wg_state_machine_t *sm, uint16_t code, int32_t value)
{
    if (value != 0 && value != 1) {
        return;
    }
    uint8_t flag = 0;
    switch (code) {
    case KEY_LEFTCTRL:   flag = KMOD_BIT_LCTRL; break;
    case KEY_RIGHTCTRL:  flag = KMOD_BIT_RCTRL; break;
    case KEY_LEFTALT:    flag = KMOD_BIT_LALT; break;
    case KEY_RIGHTALT:   flag = KMOD_BIT_RALT; break;
    case KEY_LEFTSHIFT:  flag = KMOD_BIT_LSHIFT; break;
    case KEY_RIGHTSHIFT: flag = KMOD_BIT_RSHIFT; break;
    case KEY_LEFTMETA:   flag = KMOD_BIT_LMETA; break;
    case KEY_RIGHTMETA:  flag = KMOD_BIT_RMETA; break;
    default:
        return;
    }
    if (value == 1) {
        sm->kmod_keys_down |= flag;
    } else {
        sm->kmod_keys_down &= (uint8_t)~flag;
    }

    uint32_t mask = 0;
    if ((sm->kmod_keys_down & (KMOD_BIT_LCTRL | KMOD_BIT_RCTRL)) != 0u) {
        mask |= WG_KMOD_CTRL;
    }
    if ((sm->kmod_keys_down & (KMOD_BIT_LALT | KMOD_BIT_RALT)) != 0u) {
        mask |= WG_KMOD_ALT;
    }
    if ((sm->kmod_keys_down & (KMOD_BIT_LSHIFT | KMOD_BIT_RSHIFT)) != 0u) {
        mask |= WG_KMOD_SHIFT;
    }
    if ((sm->kmod_keys_down & (KMOD_BIT_LMETA | KMOD_BIT_RMETA)) != 0u) {
        mask |= WG_KMOD_SUPER;
    }
    sm->phys_kmods = mask;
}

void wg_sm_handle_kbd_event(wg_state_machine_t *sm,
                            uint16_t code,
                            int32_t value,
                            bool kbd_grabbed,
                            int64_t now_mono_ms,
                            int64_t now_real_ms)
{
    if (!sm || code == 0 || code >= KEY_MAX) {
        return;
    }

    uint32_t kmods_before = sm->phys_kmods;
    update_kmod_state(sm, code, value);

    /* Global pause hotkey works even when paused (so user can unpause), but never when locked */
    if (value == 1 &&
        sm->daemon_connected &&
        sm->reason != WG_REASON_LOCKED &&
        sm->cfg.pause_hotkey_code != 0 &&
        code == sm->cfg.pause_hotkey_code &&
        sm->phys_kmods == sm->cfg.pause_hotkey_mods) {
        wg_out_event_t ev;
        memset(&ev, 0, sizeof(ev));
        ev.type = WG_OUT_EV_HOTKEY_PAUSE;
        ev.u.simple_ts.ts = now_real_ms;
        emit_event(sm, &ev);
        if (kbd_grabbed) {
            sm->pause_swallowed_code = code;
        }
        return;
    }

    /* In passive (ungrabbed) mode, never re-emit keyboard events to virtual uinput */
    if (!kbd_grabbed) {
        return;
    }

    if (value == 0 && sm->pause_swallowed_code != 0 && code == sm->pause_swallowed_code) {
        sm->pause_swallowed_code = 0;
        return;
    }

    /* Super trigger (KEY_LEFTMETA) 3-branch handling */
    if (code == KEY_LEFTMETA) {
        if (value == 1) {
            uint32_t non_super_mods = kmods_before & (WG_KMOD_CTRL | WG_KMOD_ALT | WG_KMOD_SHIFT);
            if (sm->state == WG_STATE_IDLE &&
                is_intercept_active(sm) &&
                is_super_enabled(sm) &&
                non_super_mods == 0u) {
                sm->state = WG_STATE_WITHHELD;
                sm->active_trigger = WG_TRIG_SUPER;
                sm->active_phys_code = KEY_LEFTMETA;
                sm->active_is_super = true;
                sm->accum_dx = 0;
                sm->accum_dy = 0;
                sm->trigger_down_mono_ms = now_mono_ms;
                sm->last_move_mono_ms = now_mono_ms;

                wg_out_event_t ev;
                memset(&ev, 0, sizeof(ev));
                ev.type = WG_OUT_EV_TRIGGER_DOWN;
                ev.u.trigger_down.btn = WG_TRIG_SUPER;
                ev.u.trigger_down.ts = now_real_ms;
                emit_event(sm, &ev);
                return;
            }
            forward_kbd_key(sm, code, 1);
            return;
        }

        if (value == 2) {
            if (sm->active_is_super &&
                (sm->state == WG_STATE_WITHHELD ||
                 sm->state == WG_STATE_GESTURE ||
                 sm->state == WG_STATE_CANCELED_WAIT_UP)) {
                return; /* swallow key repeat while withheld/gesture */
            }
            forward_kbd_key(sm, code, 2);
            return;
        }

        /* value == 0 */
        if (sm->active_is_super) {
            if (sm->state == WG_STATE_WITHHELD) {
                /* Branch 1: single tap Super -> lossless replay */
                reset_to_idle(sm);
                replay_kbd_tap(sm, KEY_LEFTMETA);

                wg_out_event_t ev;
                memset(&ev, 0, sizeof(ev));
                ev.type = WG_OUT_EV_TRIGGER_UP;
                ev.u.trigger_up.btn = WG_TRIG_SUPER;
                ev.u.trigger_up.was_gesture = false;
                ev.u.trigger_up.ts = now_real_ms;
                emit_event(sm, &ev);
                return;
            }
            if (sm->state == WG_STATE_GESTURE) {
                /* Branch 3: Super gesture finished -> swallow KEY_LEFTMETA UP */
                reset_to_idle(sm);

                wg_out_event_t ev;
                memset(&ev, 0, sizeof(ev));
                ev.type = WG_OUT_EV_TRIGGER_UP;
                ev.u.trigger_up.btn = WG_TRIG_SUPER;
                ev.u.trigger_up.was_gesture = true;
                ev.u.trigger_up.ts = now_real_ms;
                emit_event(sm, &ev);
                return;
            }
            if (sm->state == WG_STATE_PASSTHROUGH_HOLD) {
                /* Branch 2 or initial timeout ended -> release KEY_LEFTMETA */
                reset_to_idle(sm);
                forward_kbd_key(sm, KEY_LEFTMETA, 0);
                return;
            }
            if (sm->state == WG_STATE_CANCELED_WAIT_UP) {
                reset_to_idle(sm);
                return;
            }
        }

        forward_kbd_key(sm, code, 0);
        return;
    }

    /* Branch 2: Super + another key (e.g. Super+E, Super+Tab, Super+R) */
    if (value == 1 && sm->state == WG_STATE_WITHHELD && sm->active_is_super) {
        sm->state = WG_STATE_PASSTHROUGH_HOLD;
        forward_kbd_key(sm, KEY_LEFTMETA, 1);
        forward_kbd_key(sm, code, 1);

        wg_out_event_t ev;
        memset(&ev, 0, sizeof(ev));
        ev.type = WG_OUT_EV_STAY_TIMEOUT;
        ev.u.stay_timeout.kind = WG_TIMEOUT_INITIAL;
        ev.u.stay_timeout.btn = WG_TRIG_SUPER;
        ev.u.stay_timeout.ts = now_real_ms;
        emit_event(sm, &ev);
        return;
    }

    forward_kbd_key(sm, code, value);
}

/* ---------------- Timers ---------------- */

void wg_sm_tick(wg_state_machine_t *sm, int64_t now_mono_ms, int64_t now_real_ms)
{
    if (!sm) {
        return;
    }

    if (sm->state == WG_STATE_WITHHELD && sm->cfg.initial_stay_timeout) {
        if (now_mono_ms - sm->trigger_down_mono_ms >= sm->cfg.initial_stay_timeout_ms) {
            uint32_t trig = sm->active_trigger;
            sm->state = WG_STATE_PASSTHROUGH_HOLD;

            if (sm->active_is_super) {
                forward_kbd_key(sm, sm->active_phys_code, 1);
            } else {
                if (sm->mouse_frame_dirty) {
                    flush_mouse_syn(sm);
                }
                forward_mouse_key(sm, sm->active_phys_code, 1);
                flush_mouse_syn(sm);
            }

            wg_out_event_t ev;
            memset(&ev, 0, sizeof(ev));
            ev.type = WG_OUT_EV_STAY_TIMEOUT;
            ev.u.stay_timeout.kind = WG_TIMEOUT_INITIAL;
            ev.u.stay_timeout.btn = trig;
            ev.u.stay_timeout.ts = now_real_ms;
            emit_event(sm, &ev);
        }
    } else if (sm->state == WG_STATE_GESTURE && sm->cfg.stay_timeout) {
        if (now_mono_ms - sm->last_move_mono_ms >= sm->cfg.stay_timeout_ms) {
            uint32_t trig = sm->active_trigger;
            uint16_t pcode = sm->active_phys_code;
            bool is_sup = sm->active_is_super;
            sm->state = WG_STATE_CANCELED_WAIT_UP;

            if (sm->cfg.perform_normal_on_timeout) {
                if (is_sup) {
                    replay_kbd_tap(sm, pcode);
                } else {
                    replay_mouse_click(sm, pcode);
                }
            }

            wg_out_event_t ev;
            memset(&ev, 0, sizeof(ev));
            ev.type = WG_OUT_EV_STAY_TIMEOUT;
            ev.u.stay_timeout.kind = WG_TIMEOUT_STAY;
            ev.u.stay_timeout.btn = trig;
            ev.u.stay_timeout.ts = now_real_ms;
            emit_event(sm, &ev);
        }
    }
}

int64_t wg_sm_next_timeout_ms(const wg_state_machine_t *sm, int64_t now_mono_ms)
{
    if (!sm) {
        return -1;
    }
    if (sm->state == WG_STATE_WITHHELD && sm->cfg.initial_stay_timeout) {
        int64_t elapsed = now_mono_ms - sm->trigger_down_mono_ms;
        if (elapsed >= sm->cfg.initial_stay_timeout_ms) {
            return 0;
        }
        return sm->cfg.initial_stay_timeout_ms - elapsed;
    }
    if (sm->state == WG_STATE_GESTURE && sm->cfg.stay_timeout) {
        int64_t elapsed = now_mono_ms - sm->last_move_mono_ms;
        if (elapsed >= sm->cfg.stay_timeout_ms) {
            return 0;
        }
        return sm->cfg.stay_timeout_ms - elapsed;
    }
    return -1;
}
