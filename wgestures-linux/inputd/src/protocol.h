#ifndef WG_PROTOCOL_H
#define WG_PROTOCOL_H

#include <stdbool.h>
#include <stddef.h>
#include <stdint.h>

#define WG_PROTOCOL_VERSION     1
#define WG_PROTO_MAX_LINE       8192
#define WG_MAX_INJECT_STEPS     256
#define WG_MAX_REPORTED_DEVICES 32

/* TriggerButton bitmask (Contract 1.2) */
#define WG_TRIG_NONE            0u
#define WG_TRIG_RIGHT           1u
#define WG_TRIG_MIDDLE          2u
#define WG_TRIG_X1              4u  /* BTN_SIDE */
#define WG_TRIG_X2              8u  /* BTN_EXTRA */
#define WG_TRIG_SUPER           16u /* KEY_LEFTMETA */
#define WG_TRIG_MOUSE_ALL       (WG_TRIG_RIGHT | WG_TRIG_MIDDLE | WG_TRIG_X1 | WG_TRIG_X2)
#define WG_TRIG_ALL             (WG_TRIG_MOUSE_ALL | WG_TRIG_SUPER)

/* GestureModifier bitmask (Contract 1.2) */
#define WG_MOD_NONE             0u
#define WG_MOD_WHEEL_UP         1u
#define WG_MOD_WHEEL_DOWN       2u
#define WG_MOD_MIDDLE           4u
#define WG_MOD_LEFT             8u
#define WG_MOD_RIGHT            16u
#define WG_MOD_X1               32u
#define WG_MOD_X2               64u

/* Keyboard modifier bits for pause_hotkey */
#define WG_KMOD_CTRL            (1u << 0)
#define WG_KMOD_ALT             (1u << 1)
#define WG_KMOD_SHIFT           (1u << 2)
#define WG_KMOD_SUPER           (1u << 3)

typedef enum {
    WG_REASON_OK = 0,
    WG_REASON_PAUSED,
    WG_REASON_BLACKLISTED,
    WG_REASON_FULLSCREEN,
    WG_REASON_LOCKED,
    WG_REASON_CAPTURE_UI
} wg_state_reason_t;

typedef struct {
    uint32_t trigger_mask;
    bool enable_super_trigger;
    int32_t initial_valid_move;
    bool initial_stay_timeout;
    int32_t initial_stay_timeout_ms;
    bool stay_timeout;
    int32_t stay_timeout_ms;
    bool perform_normal_on_timeout;
    bool left_handed;
    uint32_t pause_hotkey_mods;
    uint16_t pause_hotkey_code;
} wg_config_t;

typedef enum {
    WG_INJECT_OP_NONE = 0,
    WG_INJECT_OP_DOWN,
    WG_INJECT_OP_UP,
    WG_INJECT_OP_TAP,
    WG_INJECT_OP_SLEEP
} wg_inject_op_t;

typedef struct {
    wg_inject_op_t op;
    uint16_t code;
    int32_t ms;
} wg_inject_step_t;

typedef enum {
    WG_MOUSE_OP_NONE = 0,
    WG_MOUSE_OP_CLICK,
    WG_MOUSE_OP_DOWN,
    WG_MOUSE_OP_UP,
    WG_MOUSE_OP_WHEEL
} wg_inject_mouse_op_t;

typedef enum {
    WG_IN_MSG_UNKNOWN = 0,
    WG_IN_MSG_HELLO,
    WG_IN_MSG_CONFIG,
    WG_IN_MSG_STATE,
    WG_IN_MSG_GESTURE_CANCEL,
    WG_IN_MSG_INJECT_KEYS,
    WG_IN_MSG_INJECT_MOUSE,
    WG_IN_MSG_PING
} wg_in_msg_type_t;

typedef struct {
    wg_in_msg_type_t type;
    union {
        struct {
            int32_t version;
        } hello;
        struct {
            wg_config_t cfg;
        } config;
        struct {
            bool paused;
            bool passthrough;
            wg_state_reason_t reason;
        } state;
        struct {
            bool replay_normal;
        } gesture_cancel;
        struct {
            wg_inject_step_t steps[WG_MAX_INJECT_STEPS];
            size_t count;
        } inject_keys;
        struct {
            wg_inject_mouse_op_t op;
            int32_t btn;   /* 1=Left, 2=Right, 3=Middle, 4=X1, 5=X2 */
            int32_t delta; /* wheel delta */
        } inject_mouse;
        struct {
            int64_t seq;
        } ping;
    } u;
} wg_in_msg_t;

typedef struct {
    char path[128];
    char name[128];
    bool has_x1;
    bool has_x2;
} wg_device_desc_t;

typedef enum {
    WG_OUT_EV_NONE = 0,
    WG_OUT_EV_HELLO_ACK,
    WG_OUT_EV_TRIGGER_DOWN,
    WG_OUT_EV_GESTURE_START,
    WG_OUT_EV_MODIFIER,
    WG_OUT_EV_TRIGGER_UP,
    WG_OUT_EV_STAY_TIMEOUT,
    WG_OUT_EV_HOTKEY_PAUSE,
    WG_OUT_EV_TRAY_TOGGLE,
    WG_OUT_EV_PONG,
    WG_OUT_EV_ERROR
} wg_out_event_type_t;

typedef enum {
    WG_TIMEOUT_INITIAL = 0,
    WG_TIMEOUT_STAY
} wg_timeout_kind_t;

typedef struct {
    wg_out_event_type_t type;
    union {
        struct {
            int32_t version;
            wg_device_desc_t devices[WG_MAX_REPORTED_DEVICES];
            size_t device_count;
        } hello_ack;
        struct {
            uint32_t btn;
            int64_t ts;
        } trigger_down;
        struct {
            uint32_t btn;
            uint32_t dist;
            int64_t ts;
        } gesture_start;
        struct {
            uint32_t btn;
            uint32_t mod;
            int64_t ts;
        } modifier;
        struct {
            uint32_t btn;
            bool was_gesture;
            int64_t ts;
        } trigger_up;
        struct {
            wg_timeout_kind_t kind;
            uint32_t btn;
            int64_t ts;
        } stay_timeout;
        struct {
            int64_t ts;
        } simple_ts;
        struct {
            int64_t seq;
        } pong;
        struct {
            char code[64];
            char message[128];
        } error;
    } u;
} wg_out_event_t;

void wg_config_init_defaults(wg_config_t *cfg);
uint16_t wg_key_name_to_evdev(const char *name);
wg_state_reason_t wg_parse_state_reason(const char *str);

/*
 * Parse one NDJSON line (daemon -> inputd).
 * base_cfg supplies defaults for omitted fields in "config" messages (may be NULL).
 * Returns 0 on success, -1 on syntax/schema error.
 */
int wg_proto_parse_line(const char *line, const wg_config_t *base_cfg, wg_in_msg_t *out_msg);

/*
 * Encode one outbound event (inputd -> daemon) into an NDJSON line ending with '\n'.
 * Returns number of bytes written (excluding NUL), or -1 on error/truncation.
 */
int wg_proto_encode_event(const wg_out_event_t *ev, char *buf, size_t buf_sz);

#endif /* WG_PROTOCOL_H */
