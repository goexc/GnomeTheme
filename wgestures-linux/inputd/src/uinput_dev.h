#ifndef WG_UINPUT_DEV_H
#define WG_UINPUT_DEV_H

#include "protocol.h"

#include <linux/input-event-codes.h>
#include <stdbool.h>
#include <stddef.h>
#include <stdint.h>

#define WG_UINPUT_MOUSE_NAME     "WGestures Virtual Mouse"
#define WG_UINPUT_ABS_MOUSE_NAME "WGestures Virtual AbsPointer"
#define WG_UINPUT_KBD_NAME       "WGestures Virtual Keyboard"
#define WG_UINPUT_NAME_PREFIX    "WGestures Virtual"

#define WG_INJECT_QUEUE_CAP     1024

typedef void (*wg_uinput_mock_key_cb)(void *ctx, uint16_t code, int32_t value);

typedef struct {
    int mouse_fd;
    int abs_mouse_fd;
    int kbd_fd;
    int32_t abs_x_min;
    int32_t abs_x_max;
    int32_t abs_y_min;
    int32_t abs_y_max;

    /* Optional mock sink for unit tests (when mouse_fd/kbd_fd < 0) */
    wg_uinput_mock_key_cb mock_kbd_cb;
    void *mock_ctx;

    /* Non-blocking key injection ring queue */
    wg_inject_step_t queue[WG_INJECT_QUEUE_CAP];
    size_t q_head;
    size_t q_count;
    int64_t wait_until_mono_ms;

    /* Safety tracking: auto-release injected keys/buttons on daemon disconnect */
    uint8_t injected_keys_down[(KEY_MAX + 7) / 8];
    uint32_t injected_mouse_down;
} wg_uinput_t;

int wg_uinput_init(wg_uinput_t *ui);
int wg_uinput_ensure_abs_mouse(wg_uinput_t *ui,
                               int32_t x_min,
                               int32_t x_max,
                               int32_t y_min,
                               int32_t y_max);
void wg_uinput_init_mock(wg_uinput_t *ui, wg_uinput_mock_key_cb kbd_cb, void *ctx);
void wg_uinput_destroy(wg_uinput_t *ui);

void wg_uinput_mouse_key(wg_uinput_t *ui, uint16_t code, int32_t value);
void wg_uinput_mouse_rel(wg_uinput_t *ui, uint16_t code, int32_t value);
void wg_uinput_mouse_syn(wg_uinput_t *ui);
void wg_uinput_abs_mouse_abs(wg_uinput_t *ui, uint16_t code, int32_t value);
void wg_uinput_abs_mouse_syn(wg_uinput_t *ui);
void wg_uinput_kbd_key(wg_uinput_t *ui, uint16_t code, int32_t value);

/* Non-blocking inject_keys queue (Contract 1.3 #5) */
int wg_uinput_enqueue_keys(wg_uinput_t *ui,
                           const wg_inject_step_t *steps,
                           size_t count,
                           int64_t now_mono_ms);
void wg_uinput_pump_inject(wg_uinput_t *ui, int64_t now_mono_ms);
int64_t wg_uinput_next_inject_timeout_ms(const wg_uinput_t *ui, int64_t now_mono_ms);

/* Immediate inject_mouse command (Contract 1.3 #6) */
int wg_uinput_inject_mouse(wg_uinput_t *ui,
                           wg_inject_mouse_op_t op,
                           int32_t btn,
                           int32_t delta,
                           bool left_handed);

/* Clear pending injection queue and send UP for any still-held injected keys/buttons */
void wg_uinput_release_all_injected(wg_uinput_t *ui);

#endif /* WG_UINPUT_DEV_H */
