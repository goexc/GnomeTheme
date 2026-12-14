#ifndef WG_STATE_MACHINE_H
#define WG_STATE_MACHINE_H

#include "protocol.h"

#include <linux/input-event-codes.h>
#include <stdbool.h>
#include <stdint.h>

typedef enum {
    WG_STATE_IDLE = 0,
    WG_STATE_WITHHELD,
    WG_STATE_GESTURE,
    WG_STATE_PASSTHROUGH_HOLD,
    WG_STATE_CANCELED_WAIT_UP
} wg_sm_state_t;

typedef struct {
    void (*emit_mouse_key)(void *ctx, uint16_t code, int32_t value);
    void (*emit_mouse_rel)(void *ctx, uint16_t code, int32_t value);
    void (*emit_mouse_syn)(void *ctx);
    void (*emit_kbd_key)(void *ctx, uint16_t code, int32_t value);
    void (*send_event)(void *ctx, const wg_out_event_t *ev);
} wg_sm_callbacks_t;

typedef struct {
    wg_config_t cfg;
    wg_sm_callbacks_t cb;
    void *cb_ctx;

    bool daemon_connected;
    bool paused;
    bool passthrough;
    wg_state_reason_t reason;

    wg_sm_state_t state;
    uint32_t active_trigger;      /* TriggerButton bit */
    uint16_t active_phys_code;    /* Physical evdev BTN_* or KEY_LEFTMETA */
    bool active_is_super;

    int64_t accum_dx;
    int64_t accum_dy;
    int64_t trigger_down_mono_ms;
    int64_t last_move_mono_ms;

    uint32_t phys_mouse_down;     /* bit (code - BTN_MOUSE) for 0..15 */
    uint32_t virt_mouse_down;     /* buttons currently held DOWN on virtual mouse */
    uint32_t swallowed_mouse_mask;/* buttons whose DOWN was swallowed */
    bool mouse_frame_dirty;

    uint8_t kmod_keys_down;       /* individual L/R ctrl/alt/shift/meta flags */
    uint32_t phys_kmods;          /* WG_KMOD_* bitmask */
    uint16_t pause_swallowed_code;
    uint8_t virt_kbd_down[(KEY_MAX + 7) / 8];
} wg_state_machine_t;

void wg_sm_init(wg_state_machine_t *sm, const wg_sm_callbacks_t *cb, void *cb_ctx);

void wg_sm_set_config(wg_state_machine_t *sm, const wg_config_t *cfg);
void wg_sm_set_daemon_state(wg_state_machine_t *sm,
                            bool paused,
                            bool passthrough,
                            wg_state_reason_t reason);

void wg_sm_on_connect(wg_state_machine_t *sm);

/*
 * Called on daemon disconnect or 500ms watchdog timeout:
 * aborts any active withholding/gesture, releases any held virtual buttons/keys,
 * and drops into 100% passthrough mode.
 */
void wg_sm_on_disconnect(wg_state_machine_t *sm);

/* Release any virtual keyboard keys currently held down (e.g. before ungrabbing keyboards). */
void wg_sm_release_virtual_kbd_keys(wg_state_machine_t *sm);

/* Release any virtual mouse buttons currently held down (e.g. before ungrabbing mice). */
void wg_sm_release_virtual_mouse_buttons(wg_state_machine_t *sm);

/* Clean up active state if a physical mouse or keyboard is hot-unplugged. */
void wg_sm_on_device_removed(wg_state_machine_t *sm, bool was_mouse, bool was_kbd);

/* Cancel active gesture (Contract 1.3 gesture_cancel). */
void wg_sm_cancel_gesture(wg_state_machine_t *sm, bool replay_normal);

/* Whether keyboards should be EVIOCGRABbed right now (only when Super trigger is active). */
bool wg_sm_want_kbd_grab(const wg_state_machine_t *sm);

/* Whether mice should be EVIOCGRABbed right now (whenever daemon is connected & handshaken). */
bool wg_sm_want_mouse_grab(const wg_state_machine_t *sm);

/* Process one physical mouse input_event. */
void wg_sm_handle_mouse_event(wg_state_machine_t *sm,
                              uint16_t type,
                              uint16_t code,
                              int32_t value,
                              int64_t now_mono_ms,
                              int64_t now_real_ms);

/*
 * Feed scaled pixel delta from an EV_ABS seamless pointer (e.g. VMware VMMouse /
 * QEMU USB Tablet) after its raw EV_ABS coordinates have already been forwarded
 * directly to the virtual absolute pointer device (L2 zero-drift passthrough).
 */
void wg_sm_handle_mouse_abs_delta(wg_state_machine_t *sm,
                                  bool is_y,
                                  int32_t px_delta,
                                  int64_t now_mono_ms,
                                  int64_t now_real_ms);

/* Process one physical keyboard EV_KEY event. */
void wg_sm_handle_kbd_event(wg_state_machine_t *sm,
                            uint16_t code,
                            int32_t value,
                            bool kbd_grabbed,
                            int64_t now_mono_ms,
                            int64_t now_real_ms);

/* Check initial_stay_timeout / stay_timeout timers. */
void wg_sm_tick(wg_state_machine_t *sm, int64_t now_mono_ms, int64_t now_real_ms);

/* Returns ms until next state-machine timeout, or -1 if none pending. */
int64_t wg_sm_next_timeout_ms(const wg_state_machine_t *sm, int64_t now_mono_ms);

#endif /* WG_STATE_MACHINE_H */
