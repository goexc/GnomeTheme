#include "evdev_mgr.h"
#include "ipc_server.h"
#include "protocol.h"
#include "state_machine.h"
#include "uinput_dev.h"

#include <assert.h>
#include <linux/input-event-codes.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <sys/socket.h>
#include <sys/stat.h>
#include <sys/un.h>
#include <unistd.h>

/* ---------------- Mock Capture Harness ---------------- */

typedef struct {
    uint16_t type; /* EV_KEY, EV_REL, EV_SYN */
    uint16_t code;
    int32_t value;
} mock_input_ev_t;

typedef struct {
    mock_input_ev_t mouse_evs[256];
    size_t mouse_ev_count;

    mock_input_ev_t kbd_evs[256];
    size_t kbd_ev_count;

    wg_out_event_t out_evs[128];
    size_t out_ev_count;
} mock_sink_t;

static void mock_sink_reset(mock_sink_t *s)
{
    memset(s, 0, sizeof(*s));
}

static void cb_mouse_key(void *ctx, uint16_t code, int32_t value)
{
    mock_sink_t *s = (mock_sink_t *)ctx;
    assert(s->mouse_ev_count < 256);
    s->mouse_evs[s->mouse_ev_count++] = (mock_input_ev_t){EV_KEY, code, value};
}

static void cb_mouse_rel(void *ctx, uint16_t code, int32_t value)
{
    mock_sink_t *s = (mock_sink_t *)ctx;
    assert(s->mouse_ev_count < 256);
    s->mouse_evs[s->mouse_ev_count++] = (mock_input_ev_t){EV_REL, code, value};
}

static void cb_mouse_syn(void *ctx)
{
    mock_sink_t *s = (mock_sink_t *)ctx;
    assert(s->mouse_ev_count < 256);
    s->mouse_evs[s->mouse_ev_count++] = (mock_input_ev_t){EV_SYN, SYN_REPORT, 0};
}

static void cb_kbd_key(void *ctx, uint16_t code, int32_t value)
{
    mock_sink_t *s = (mock_sink_t *)ctx;
    assert(s->kbd_ev_count < 256);
    s->kbd_evs[s->kbd_ev_count++] = (mock_input_ev_t){EV_KEY, code, value};
}

static void cb_send_event(void *ctx, const wg_out_event_t *ev)
{
    mock_sink_t *s = (mock_sink_t *)ctx;
    assert(s->out_ev_count < 128);
    s->out_evs[s->out_ev_count++] = *ev;
}

static void init_connected_sm(wg_state_machine_t *sm, mock_sink_t *sink)
{
    mock_sink_reset(sink);
    wg_sm_callbacks_t cb = {
        .emit_mouse_key = cb_mouse_key,
        .emit_mouse_rel = cb_mouse_rel,
        .emit_mouse_syn = cb_mouse_syn,
        .emit_kbd_key = cb_kbd_key,
        .send_event = cb_send_event
    };
    wg_sm_init(sm, &cb, sink);
    wg_sm_on_connect(sm);
}

static size_t count_mouse_key(const mock_sink_t *s, uint16_t code, int32_t val)
{
    size_t c = 0;
    for (size_t i = 0; i < s->mouse_ev_count; i++) {
        if (s->mouse_evs[i].type == EV_KEY &&
            s->mouse_evs[i].code == code &&
            s->mouse_evs[i].value == val) {
            c++;
        }
    }
    return c;
}

static size_t count_mouse_rel(const mock_sink_t *s, uint16_t code)
{
    size_t c = 0;
    for (size_t i = 0; i < s->mouse_ev_count; i++) {
        if (s->mouse_evs[i].type == EV_REL && s->mouse_evs[i].code == code) {
            c++;
        }
    }
    return c;
}

static size_t count_kbd_key(const mock_sink_t *s, uint16_t code, int32_t val)
{
    size_t c = 0;
    for (size_t i = 0; i < s->kbd_ev_count; i++) {
        if (s->kbd_evs[i].type == EV_KEY &&
            s->kbd_evs[i].code == code &&
            s->kbd_evs[i].value == val) {
            c++;
        }
    }
    return c;
}

/* ---------------- Unit Tests ---------------- */

static void test_short_click_replay(void)
{
    wg_state_machine_t sm;
    mock_sink_t sink;
    init_connected_sm(&sm, &sink);

    /* Right button down -> withheld */
    wg_sm_handle_mouse_event(&sm, EV_KEY, BTN_RIGHT, 1, 1000, 1734076800000);
    wg_sm_handle_mouse_event(&sm, EV_SYN, SYN_REPORT, 0, 1000, 1734076800000);
    assert(sm.state == WG_STATE_WITHHELD);
    assert(count_mouse_key(&sink, BTN_RIGHT, 1) == 0);
    assert(sink.out_ev_count == 1);
    assert(sink.out_evs[0].type == WG_OUT_EV_TRIGGER_DOWN);
    assert(sink.out_evs[0].u.trigger_down.btn == WG_TRIG_RIGHT);

    /* Small jitter (2px < 5px deadzone) must still forward REL_X untouched (L2) */
    wg_sm_handle_mouse_event(&sm, EV_REL, REL_X, 2, 1010, 1734076800010);
    wg_sm_handle_mouse_event(&sm, EV_SYN, SYN_REPORT, 0, 1010, 1734076800010);
    assert(sm.state == WG_STATE_WITHHELD);
    assert(count_mouse_rel(&sink, REL_X) == 1);

    /* Release inside deadzone -> replays full click (DOWN + UP) */
    wg_sm_handle_mouse_event(&sm, EV_KEY, BTN_RIGHT, 0, 1050, 1734076800050);
    wg_sm_handle_mouse_event(&sm, EV_SYN, SYN_REPORT, 0, 1050, 1734076800050);
    assert(sm.state == WG_STATE_IDLE);
    assert(count_mouse_key(&sink, BTN_RIGHT, 1) == 1);
    assert(count_mouse_key(&sink, BTN_RIGHT, 0) == 1);
    assert(sink.out_ev_count == 2);
    assert(sink.out_evs[1].type == WG_OUT_EV_TRIGGER_UP);
    assert(sink.out_evs[1].u.trigger_up.btn == WG_TRIG_RIGHT);
    assert(sink.out_evs[1].u.trigger_up.was_gesture == false);
}

static void test_gesture_deadzone_and_rel_passthrough(void)
{
    wg_state_machine_t sm;
    mock_sink_t sink;
    init_connected_sm(&sm, &sink);

    wg_sm_handle_mouse_event(&sm, EV_KEY, BTN_RIGHT, 1, 2000, 1734076801000);
    /* Move dx=3, dy=4 => Euclidean dist=5 >= initial_valid_move(5) */
    wg_sm_handle_mouse_event(&sm, EV_REL, REL_X, 3, 2010, 1734076801010);
    assert(sm.state == WG_STATE_WITHHELD);
    wg_sm_handle_mouse_event(&sm, EV_REL, REL_Y, 4, 2010, 1734076801010);
    wg_sm_handle_mouse_event(&sm, EV_SYN, SYN_REPORT, 0, 2010, 1734076801010);

    assert(sm.state == WG_STATE_GESTURE);
    assert(count_mouse_rel(&sink, REL_X) == 1);
    assert(count_mouse_rel(&sink, REL_Y) == 1);
    assert(sink.out_ev_count == 2);
    assert(sink.out_evs[1].type == WG_OUT_EV_GESTURE_START);
    assert(sink.out_evs[1].u.gesture_start.btn == WG_TRIG_RIGHT);
    assert(sink.out_evs[1].u.gesture_start.dist == 5);

    /* Continue drawing: REL_X/REL_Y still forwarded verbatim */
    wg_sm_handle_mouse_event(&sm, EV_REL, REL_X, 40, 2050, 1734076801050);
    wg_sm_handle_mouse_event(&sm, EV_SYN, SYN_REPORT, 0, 2050, 1734076801050);
    assert(count_mouse_rel(&sink, REL_X) == 2);

    /* Release trigger -> BTN_RIGHT NEVER reaches uinput */
    wg_sm_handle_mouse_event(&sm, EV_KEY, BTN_RIGHT, 0, 2100, 1734076801100);
    wg_sm_handle_mouse_event(&sm, EV_SYN, SYN_REPORT, 0, 2100, 1734076801100);
    assert(sm.state == WG_STATE_IDLE);
    assert(count_mouse_key(&sink, BTN_RIGHT, 1) == 0);
    assert(count_mouse_key(&sink, BTN_RIGHT, 0) == 0);
    assert(sink.out_ev_count == 3);
    assert(sink.out_evs[2].type == WG_OUT_EV_TRIGGER_UP);
    assert(sink.out_evs[2].u.trigger_up.was_gesture == true);
}

static void test_initial_stay_timeout_native_drag(void)
{
    wg_state_machine_t sm;
    mock_sink_t sink;
    init_connected_sm(&sm, &sink);

    wg_sm_handle_mouse_event(&sm, EV_KEY, BTN_RIGHT, 1, 5000, 1734076805000);
    assert(wg_sm_next_timeout_ms(&sm, 5000) == 200);
    assert(wg_sm_next_timeout_ms(&sm, 5150) == 50);

    /* At 199ms: still withheld */
    wg_sm_tick(&sm, 5199, 1734076805199);
    assert(sm.state == WG_STATE_WITHHELD);
    assert(count_mouse_key(&sink, BTN_RIGHT, 1) == 0);

    /* At 200ms: emits BTN_RIGHT DOWN into PASSTHROUGH_HOLD + stay_timeout(initial) */
    wg_sm_tick(&sm, 5200, 1734076805200);
    assert(sm.state == WG_STATE_PASSTHROUGH_HOLD);
    assert(count_mouse_key(&sink, BTN_RIGHT, 1) == 1);
    assert(count_mouse_key(&sink, BTN_RIGHT, 0) == 0);
    assert(sink.out_ev_count == 2);
    assert(sink.out_evs[1].type == WG_OUT_EV_STAY_TIMEOUT);
    assert(sink.out_evs[1].u.stay_timeout.kind == WG_TIMEOUT_INITIAL);
    assert(sink.out_evs[1].u.stay_timeout.btn == WG_TRIG_RIGHT);

    /* Native right-drag movement + release */
    wg_sm_handle_mouse_event(&sm, EV_REL, REL_X, 50, 5250, 1734076805250);
    wg_sm_handle_mouse_event(&sm, EV_KEY, BTN_RIGHT, 0, 5300, 1734076805300);
    wg_sm_handle_mouse_event(&sm, EV_SYN, SYN_REPORT, 0, 5300, 1734076805300);
    assert(sm.state == WG_STATE_IDLE);
    assert(count_mouse_key(&sink, BTN_RIGHT, 0) == 1);
    assert(count_mouse_rel(&sink, REL_X) == 1);
}

static void test_mid_stay_timeout_and_cancel(void)
{
    wg_state_machine_t sm;
    mock_sink_t sink;
    init_connected_sm(&sm, &sink);

    sm.cfg.stay_timeout = true;
    sm.cfg.stay_timeout_ms = 500;
    sm.cfg.perform_normal_on_timeout = true;

    wg_sm_handle_mouse_event(&sm, EV_KEY, BTN_RIGHT, 1, 1000, 1734076810000);
    wg_sm_handle_mouse_event(&sm, EV_REL, REL_X, 10, 1020, 1734076810020);
    assert(sm.state == WG_STATE_GESTURE);
    assert(wg_sm_next_timeout_ms(&sm, 1020) == 500);

    /* Moving resets stay timer */
    wg_sm_handle_mouse_event(&sm, EV_REL, REL_Y, 10, 1400, 1734076810400);
    wg_sm_tick(&sm, 1600, 1734076810600);
    assert(sm.state == WG_STATE_GESTURE);

    /* 500ms after last move (1400 + 500 = 1900): fires stay_timeout(stay) + replays click */
    wg_sm_tick(&sm, 1900, 1734076810900);
    assert(sm.state == WG_STATE_CANCELED_WAIT_UP);
    assert(sink.out_ev_count == 3);
    assert(sink.out_evs[2].type == WG_OUT_EV_STAY_TIMEOUT);
    assert(sink.out_evs[2].u.stay_timeout.kind == WG_TIMEOUT_STAY);
    assert(count_mouse_key(&sink, BTN_RIGHT, 1) == 1);
    assert(count_mouse_key(&sink, BTN_RIGHT, 0) == 1);

    /* Eventual physical release swallowed without extra UP */
    wg_sm_handle_mouse_event(&sm, EV_KEY, BTN_RIGHT, 0, 2000, 1734076811000);
    assert(sm.state == WG_STATE_IDLE);
    assert(count_mouse_key(&sink, BTN_RIGHT, 0) == 1);

    /* Test gesture_cancel(replay_normal=false) */
    mock_sink_reset(&sink);
    wg_sm_handle_mouse_event(&sm, EV_KEY, BTN_RIGHT, 1, 3000, 1734076812000);
    wg_sm_handle_mouse_event(&sm, EV_REL, REL_X, 15, 3010, 1734076812010);
    assert(sm.state == WG_STATE_GESTURE);
    wg_sm_cancel_gesture(&sm, false);
    assert(sm.state == WG_STATE_CANCELED_WAIT_UP);
    assert(count_mouse_key(&sink, BTN_RIGHT, 1) == 0);
    wg_sm_handle_mouse_event(&sm, EV_KEY, BTN_RIGHT, 0, 3050, 1734076812050);
    assert(sm.state == WG_STATE_IDLE);
    assert(count_mouse_key(&sink, BTN_RIGHT, 0) == 0);
}

static void test_all_seven_modifiers_swallowed(void)
{
    wg_state_machine_t sm;
    mock_sink_t sink;
    init_connected_sm(&sm, &sink);

    /* Start Middle-button trigger -> test all 6 non-Middle modifiers + Right trigger for Middle mod */
    wg_sm_handle_mouse_event(&sm, EV_KEY, BTN_MIDDLE, 1, 100, 1734076820100);
    assert(sm.state == WG_STATE_WITHHELD);

    /* Pure modifier entry via WheelUp before deadzone; hi-res wheel also swallowed! */
#ifdef REL_WHEEL_HI_RES
    wg_sm_handle_mouse_event(&sm, EV_REL, REL_WHEEL_HI_RES, 120, 110, 1734076820110);
#endif
    wg_sm_handle_mouse_event(&sm, EV_REL, REL_WHEEL, 1, 110, 1734076820110);
    assert(sm.state == WG_STATE_GESTURE);
    assert(count_mouse_rel(&sink, REL_WHEEL) == 0);
#ifdef REL_WHEEL_HI_RES
    assert(count_mouse_rel(&sink, REL_WHEEL_HI_RES) == 0);
#endif
    assert(sink.out_ev_count == 3); /* trigger_down, gesture_start(dist=0), modifier(WHEEL_UP) */
    assert(sink.out_evs[1].type == WG_OUT_EV_GESTURE_START);
    assert(sink.out_evs[1].u.gesture_start.dist == 0);
    assert(sink.out_evs[2].type == WG_OUT_EV_MODIFIER);
    assert(sink.out_evs[2].u.modifier.mod == WG_MOD_WHEEL_UP);

    /* WheelDown, Left, Right, X1, X2 all swallowed */
    wg_sm_handle_mouse_event(&sm, EV_REL, REL_WHEEL, -1, 120, 1734076820120);
    wg_sm_handle_mouse_event(&sm, EV_KEY, BTN_LEFT, 1, 130, 1734076820130);
    wg_sm_handle_mouse_event(&sm, EV_KEY, BTN_LEFT, 0, 135, 1734076820135);
    wg_sm_handle_mouse_event(&sm, EV_KEY, BTN_RIGHT, 1, 140, 1734076820140);
    wg_sm_handle_mouse_event(&sm, EV_KEY, BTN_RIGHT, 0, 145, 1734076820145);
    wg_sm_handle_mouse_event(&sm, EV_KEY, BTN_SIDE, 1, 150, 1734076820150);
    wg_sm_handle_mouse_event(&sm, EV_KEY, BTN_EXTRA, 1, 160, 1734076820160);

    assert(sink.out_ev_count == 8);
    assert(sink.out_evs[3].u.modifier.mod == WG_MOD_WHEEL_DOWN);
    assert(sink.out_evs[4].u.modifier.mod == WG_MOD_LEFT);
    assert(sink.out_evs[5].u.modifier.mod == WG_MOD_RIGHT);
    assert(sink.out_evs[6].u.modifier.mod == WG_MOD_X1);
    assert(sink.out_evs[7].u.modifier.mod == WG_MOD_X2);

    /* Release Middle BEFORE releasing X1 & X2 -> X1/X2 UP later in IDLE must STILL be swallowed */
    wg_sm_handle_mouse_event(&sm, EV_KEY, BTN_MIDDLE, 0, 170, 1734076820170);
    assert(sm.state == WG_STATE_IDLE);
    wg_sm_handle_mouse_event(&sm, EV_KEY, BTN_SIDE, 0, 180, 1734076820180);
    wg_sm_handle_mouse_event(&sm, EV_KEY, BTN_EXTRA, 0, 190, 1734076820190);

    assert(count_mouse_key(&sink, BTN_LEFT, 1) == 0 && count_mouse_key(&sink, BTN_LEFT, 0) == 0);
    assert(count_mouse_key(&sink, BTN_RIGHT, 1) == 0 && count_mouse_key(&sink, BTN_RIGHT, 0) == 0);
    assert(count_mouse_key(&sink, BTN_SIDE, 1) == 0 && count_mouse_key(&sink, BTN_SIDE, 0) == 0);
    assert(count_mouse_key(&sink, BTN_EXTRA, 1) == 0 && count_mouse_key(&sink, BTN_EXTRA, 0) == 0);

    /* Also verify WG_MOD_MIDDLE under Right trigger */
    mock_sink_reset(&sink);
    wg_sm_handle_mouse_event(&sm, EV_KEY, BTN_RIGHT, 1, 300, 1734076820300);
    wg_sm_handle_mouse_event(&sm, EV_KEY, BTN_MIDDLE, 1, 310, 1734076820310);
    wg_sm_handle_mouse_event(&sm, EV_KEY, BTN_MIDDLE, 0, 320, 1734076820320);
    wg_sm_handle_mouse_event(&sm, EV_KEY, BTN_RIGHT, 0, 330, 1734076820330);
    assert(sink.out_ev_count == 4);
    assert(sink.out_evs[2].type == WG_OUT_EV_MODIFIER);
    assert(sink.out_evs[2].u.modifier.mod == WG_MOD_MIDDLE);
    assert(count_mouse_key(&sink, BTN_MIDDLE, 1) == 0);
}

static void test_super_key_three_branches(void)
{
    wg_state_machine_t sm;
    mock_sink_t sink;
    init_connected_sm(&sm, &sink);

    assert(wg_sm_want_kbd_grab(&sm) == false);
    sm.cfg.enable_super_trigger = true;
    sm.cfg.trigger_mask |= WG_TRIG_SUPER;
    assert(wg_sm_want_kbd_grab(&sm) == true);

    /* Branch 1: Single tap Super -> replayed cleanly */
    wg_sm_handle_kbd_event(&sm, KEY_LEFTMETA, 1, true, 1000, 1734076830000);
    assert(sm.state == WG_STATE_WITHHELD);
    assert(count_kbd_key(&sink, KEY_LEFTMETA, 1) == 0);
    wg_sm_handle_kbd_event(&sm, KEY_LEFTMETA, 0, true, 1050, 1734076830050);
    assert(sm.state == WG_STATE_IDLE);
    assert(count_kbd_key(&sink, KEY_LEFTMETA, 1) == 1);
    assert(count_kbd_key(&sink, KEY_LEFTMETA, 0) == 1);
    assert(sink.out_ev_count == 2);
    assert(sink.out_evs[0].u.trigger_down.btn == WG_TRIG_SUPER);
    assert(sink.out_evs[1].u.trigger_up.btn == WG_TRIG_SUPER);
    assert(sink.out_evs[1].u.trigger_up.was_gesture == false);

    /* Branch 2: Super + E keyboard combo -> lossless replay in exact order */
    mock_sink_reset(&sink);
    wg_sm_handle_kbd_event(&sm, KEY_LEFTMETA, 1, true, 2000, 1734076831000);
    wg_sm_handle_kbd_event(&sm, KEY_E, 1, true, 2030, 1734076831030);
    assert(sm.state == WG_STATE_PASSTHROUGH_HOLD);
    assert(sink.kbd_ev_count == 2);
    assert(sink.kbd_evs[0].code == KEY_LEFTMETA && sink.kbd_evs[0].value == 1);
    assert(sink.kbd_evs[1].code == KEY_E && sink.kbd_evs[1].value == 1);
    wg_sm_handle_kbd_event(&sm, KEY_E, 0, true, 2060, 1734076831060);
    wg_sm_handle_kbd_event(&sm, KEY_LEFTMETA, 0, true, 2090, 1734076831090);
    assert(sm.state == WG_STATE_IDLE);
    assert(sink.kbd_ev_count == 4);
    assert(sink.kbd_evs[2].code == KEY_E && sink.kbd_evs[2].value == 0);
    assert(sink.kbd_evs[3].code == KEY_LEFTMETA && sink.kbd_evs[3].value == 0);

    /* Branch 3: Super + mouse movement -> gesture; KEY_LEFTMETA completely swallowed */
    mock_sink_reset(&sink);
    wg_sm_handle_kbd_event(&sm, KEY_LEFTMETA, 1, true, 3000, 1734076832000);
    wg_sm_handle_kbd_event(&sm, KEY_LEFTMETA, 2, true, 3020, 1734076832020); /* repeat swallowed */
    wg_sm_handle_mouse_event(&sm, EV_REL, REL_Y, -10, 3030, 1734076832030);
    assert(sm.state == WG_STATE_GESTURE);
    assert(sink.out_ev_count == 2);
    assert(sink.out_evs[1].type == WG_OUT_EV_GESTURE_START);
    assert(sink.out_evs[1].u.gesture_start.btn == WG_TRIG_SUPER);
    wg_sm_handle_kbd_event(&sm, KEY_LEFTMETA, 0, true, 3080, 1734076832080);
    assert(sm.state == WG_STATE_IDLE);
    assert(sink.kbd_ev_count == 0); /* Overview / Start menu NEVER popped up! */
    assert(sink.out_ev_count == 3);
    assert(sink.out_evs[2].type == WG_OUT_EV_TRIGGER_UP);
    assert(sink.out_evs[2].u.trigger_up.btn == WG_TRIG_SUPER);
    assert(sink.out_evs[2].u.trigger_up.was_gesture == true);
}

static void test_left_handed_mapping(void)
{
    wg_state_machine_t sm;
    mock_sink_t sink;
    init_connected_sm(&sm, &sink);
    sm.cfg.left_handed = true;

    /* Physical BTN_RIGHT is logical Left -> passes straight through in IDLE */
    wg_sm_handle_mouse_event(&sm, EV_KEY, BTN_RIGHT, 1, 100, 1734076840100);
    wg_sm_handle_mouse_event(&sm, EV_KEY, BTN_RIGHT, 0, 120, 1734076840120);
    assert(sm.state == WG_STATE_IDLE);
    assert(count_mouse_key(&sink, BTN_RIGHT, 1) == 1);
    assert(count_mouse_key(&sink, BTN_RIGHT, 0) == 1);
    assert(sink.out_ev_count == 0);

    /* Physical BTN_LEFT is logical Right trigger -> withheld, short click replays BTN_LEFT */
    mock_sink_reset(&sink);
    wg_sm_handle_mouse_event(&sm, EV_KEY, BTN_LEFT, 1, 200, 1734076840200);
    assert(sm.state == WG_STATE_WITHHELD);
    assert(sink.out_evs[0].u.trigger_down.btn == WG_TRIG_RIGHT);
    wg_sm_handle_mouse_event(&sm, EV_KEY, BTN_LEFT, 0, 220, 1734076840220);
    assert(count_mouse_key(&sink, BTN_LEFT, 1) == 1);
    assert(count_mouse_key(&sink, BTN_LEFT, 0) == 1);
    assert(sink.out_evs[1].u.trigger_up.was_gesture == false);

    /* Physical BTN_LEFT gesture + physical BTN_RIGHT modifier => WG_MOD_LEFT */
    mock_sink_reset(&sink);
    wg_sm_handle_mouse_event(&sm, EV_KEY, BTN_LEFT, 1, 300, 1734076840300);
    wg_sm_handle_mouse_event(&sm, EV_KEY, BTN_RIGHT, 1, 310, 1734076840310);
    wg_sm_handle_mouse_event(&sm, EV_KEY, BTN_RIGHT, 0, 320, 1734076840320);
    wg_sm_handle_mouse_event(&sm, EV_KEY, BTN_LEFT, 0, 330, 1734076840330);
    assert(sink.out_ev_count == 4);
    assert(sink.out_evs[2].type == WG_OUT_EV_MODIFIER);
    assert(sink.out_evs[2].u.modifier.mod == WG_MOD_LEFT);
    assert(count_mouse_key(&sink, BTN_RIGHT, 1) == 0);
    assert(count_mouse_key(&sink, BTN_LEFT, 1) == 0);
}

static void test_pause_hotkey_and_tray_toggle(void)
{
    wg_state_machine_t sm;
    mock_sink_t sink;
    init_connected_sm(&sm, &sink);

    /* Ctrl + Alt + Shift + W in passive (ungrabbed) mode emits hotkey_pause */
    wg_sm_handle_kbd_event(&sm, KEY_LEFTCTRL, 1, false, 100, 1734076850100);
    wg_sm_handle_kbd_event(&sm, KEY_LEFTALT, 1, false, 110, 1734076850110);
    wg_sm_handle_kbd_event(&sm, KEY_LEFTSHIFT, 1, false, 120, 1734076850120);
    wg_sm_handle_kbd_event(&sm, KEY_W, 1, false, 130, 1734076850130);
    assert(sink.out_ev_count == 1);
    assert(sink.out_evs[0].type == WG_OUT_EV_HOTKEY_PAUSE);
    assert(sink.kbd_ev_count == 0); /* ungrabbed -> never duplicates keystrokes */

    /* Still works while paused (so user can unpause!) */
    wg_sm_set_daemon_state(&sm, true, false, WG_REASON_PAUSED);
    wg_sm_handle_kbd_event(&sm, KEY_W, 0, false, 140, 1734076850140);
    wg_sm_handle_kbd_event(&sm, KEY_W, 1, false, 150, 1734076850150);
    assert(sink.out_ev_count == 2);
    assert(sink.out_evs[1].type == WG_OUT_EV_HOTKEY_PAUSE);

    /* Blocked on lock screen */
    wg_sm_set_daemon_state(&sm, false, true, WG_REASON_LOCKED);
    wg_sm_handle_kbd_event(&sm, KEY_W, 0, false, 160, 1734076850160);
    wg_sm_handle_kbd_event(&sm, KEY_W, 1, false, 170, 1734076850170);
    assert(sink.out_ev_count == 2);

    /* Shift + Left + Middle -> tray_toggle (when unlocked) */
    wg_sm_handle_kbd_event(&sm, KEY_LEFTCTRL, 0, false, 180, 1734076850180);
    wg_sm_handle_kbd_event(&sm, KEY_LEFTALT, 0, false, 185, 1734076850185);
    wg_sm_set_daemon_state(&sm, false, false, WG_REASON_OK);
    wg_sm_handle_mouse_event(&sm, EV_KEY, BTN_LEFT, 1, 200, 1734076850200);
    wg_sm_handle_mouse_event(&sm, EV_KEY, BTN_MIDDLE, 1, 210, 1734076850210);
    assert(sink.out_ev_count == 3);
    assert(sink.out_evs[2].type == WG_OUT_EV_TRAY_TOGGLE);
    assert(sm.state == WG_STATE_IDLE); /* must not enter Middle gesture */
    wg_sm_handle_mouse_event(&sm, EV_KEY, BTN_MIDDLE, 0, 220, 1734076850220);
    wg_sm_handle_mouse_event(&sm, EV_KEY, BTN_LEFT, 0, 230, 1734076850230);
    wg_sm_handle_kbd_event(&sm, KEY_LEFTSHIFT, 0, false, 240, 1734076850240);
}

static void test_watchdog_and_disconnect_safety(void)
{
    /* Watchdog timer math */
    wg_ipc_server_t srv;
    memset(&srv, 0, sizeof(srv));
    srv.listen_fd = -1;
    srv.client_fd = 99; /* mock connected fd */
    srv.last_rx_mono_ms = 1000;
    assert(wg_ipc_watchdog_remaining_ms(&srv, 1000) == 500);
    assert(wg_ipc_watchdog_remaining_ms(&srv, 1300) == 200);
    assert(wg_ipc_watchdog_remaining_ms(&srv, 1500) == 0);
    assert(wg_ipc_watchdog_remaining_ms(&srv, 1800) == 0);

    /* Disconnect during active drag/gesture releases held virtual buttons & enters 100% passthrough */
    wg_state_machine_t sm;
    mock_sink_t sink;
    init_connected_sm(&sm, &sink);

    wg_sm_handle_mouse_event(&sm, EV_KEY, BTN_LEFT, 1, 100, 1734076860100);
    assert(count_mouse_key(&sink, BTN_LEFT, 1) == 1);
    wg_sm_handle_mouse_event(&sm, EV_KEY, BTN_RIGHT, 1, 110, 1734076860110);
    assert(sm.state == WG_STATE_WITHHELD);

    /* Simulated 500ms watchdog disconnect */
    wg_sm_on_disconnect(&sm);
    assert(sm.state == WG_STATE_IDLE);
    assert(sm.daemon_connected == false);
    assert(wg_sm_want_mouse_grab(&sm) == false);
    assert(wg_sm_want_kbd_grab(&sm) == false);
    /* Held virtual BTN_LEFT was safely released */
    assert(count_mouse_key(&sink, BTN_LEFT, 0) == 1);

    /* Now right button passes straight through without withholding */
    mock_sink_reset(&sink);
    wg_sm_handle_mouse_event(&sm, EV_KEY, BTN_RIGHT, 1, 600, 1734076860600);
    wg_sm_handle_mouse_event(&sm, EV_KEY, BTN_RIGHT, 0, 620, 1734076860620);
    assert(sm.state == WG_STATE_IDLE);
    assert(count_mouse_key(&sink, BTN_RIGHT, 1) == 1);
    assert(count_mouse_key(&sink, BTN_RIGHT, 0) == 1);
    assert(sink.out_ev_count == 0);
}

static void test_nonblocking_inject_keys_queue(void)
{
    mock_sink_t sink;
    mock_sink_reset(&sink);

    wg_uinput_t ui;
    wg_uinput_init_mock(&ui, cb_kbd_key, &sink);

    wg_inject_step_t steps[4] = {
        {WG_INJECT_OP_DOWN, KEY_LEFTALT, 0},
        {WG_INJECT_OP_TAP, KEY_TAB, 0},
        {WG_INJECT_OP_SLEEP, 0, 30},
        {WG_INJECT_OP_UP, KEY_LEFTALT, 0}
    };

    assert(wg_uinput_enqueue_keys(&ui, steps, 4, 1000) == 0);
    /* DOWN Alt + TAP Tab (DOWN+UP) executed immediately; SLEEP paused before UP Alt */
    assert(sink.kbd_ev_count == 3);
    assert(sink.kbd_evs[0].code == KEY_LEFTALT && sink.kbd_evs[0].value == 1);
    assert(sink.kbd_evs[1].code == KEY_TAB && sink.kbd_evs[1].value == 1);
    assert(sink.kbd_evs[2].code == KEY_TAB && sink.kbd_evs[2].value == 0);
    assert(wg_uinput_next_inject_timeout_ms(&ui, 1010) == 20);

    /* Pump before 1030ms does nothing */
    wg_uinput_pump_inject(&ui, 1029);
    assert(sink.kbd_ev_count == 3);

    /* Pump at 1030ms completes UP Alt */
    wg_uinput_pump_inject(&ui, 1030);
    assert(sink.kbd_ev_count == 4);
    assert(sink.kbd_evs[3].code == KEY_LEFTALT && sink.kbd_evs[3].value == 0);
    assert(wg_uinput_next_inject_timeout_ms(&ui, 1030) == -1);

    /* Test disconnect auto-release of stuck injected Alt (e.g. crashed TaskSwitcher) */
    mock_sink_reset(&sink);
    wg_inject_step_t hold_alt[1] = {{WG_INJECT_OP_DOWN, KEY_LEFTALT, 0}};
    assert(wg_uinput_enqueue_keys(&ui, hold_alt, 1, 2000) == 0);
    assert(sink.kbd_ev_count == 1);
    wg_uinput_release_all_injected(&ui);
    assert(sink.kbd_ev_count == 2);
    assert(sink.kbd_evs[1].code == KEY_LEFTALT && sink.kbd_evs[1].value == 0);
}

static void test_protocol_ndjson_codec(void)
{
    wg_config_t base;
    wg_config_init_defaults(&base);
    wg_in_msg_t msg;

    /* 1. hello */
    assert(wg_proto_parse_line("{\"type\":\"hello\",\"version\":1}", &base, &msg) == 0);
    assert(msg.type == WG_IN_MSG_HELLO && msg.u.hello.version == 1);

    /* 2. config (key order shuffled + whitespace) */
    const char *cfg_json =
        "{ \"left_handed\": true, \"trigger_mask\": 31, \"enable_super_trigger\": true, "
        "\"initial_valid_move\": 8, \"initial_stay_timeout\": true, \"initial_stay_timeout_ms\": 250, "
        "\"stay_timeout\": true, \"stay_timeout_ms\": 600, \"perform_normal_on_timeout\": true, "
        "\"pause_hotkey\": {\"mods\": [\"ctrl\", \"shift\"], \"key\": \"F12\"}, \"type\": \"config\" }";
    assert(wg_proto_parse_line(cfg_json, &base, &msg) == 0);
    assert(msg.type == WG_IN_MSG_CONFIG);
    assert(msg.u.config.cfg.left_handed == true);
    assert(msg.u.config.cfg.enable_super_trigger == true);
    assert(msg.u.config.cfg.trigger_mask == 31);
    assert(msg.u.config.cfg.initial_valid_move == 8);
    assert(msg.u.config.cfg.initial_stay_timeout_ms == 250);
    assert(msg.u.config.cfg.stay_timeout == true);
    assert(msg.u.config.cfg.stay_timeout_ms == 600);
    assert(msg.u.config.cfg.perform_normal_on_timeout == true);
    assert(msg.u.config.cfg.pause_hotkey_mods == (WG_KMOD_CTRL | WG_KMOD_SHIFT));
    assert(msg.u.config.cfg.pause_hotkey_code == KEY_F12);

    /* 3. state */
    assert(wg_proto_parse_line("{\"type\":\"state\",\"paused\":false,\"passthrough\":true,\"reason\":\"locked\"}",
                               &base, &msg) == 0);
    assert(msg.type == WG_IN_MSG_STATE);
    assert(msg.u.state.paused == false && msg.u.state.passthrough == true);
    assert(msg.u.state.reason == WG_REASON_LOCKED);

    /* 4. gesture_cancel */
    assert(wg_proto_parse_line("{\"type\":\"gesture_cancel\",\"replay_normal\":true}", &base, &msg) == 0);
    assert(msg.type == WG_IN_MSG_GESTURE_CANCEL && msg.u.gesture_cancel.replay_normal == true);

    /* 5. inject_keys */
    const char *ik =
        "{\"type\":\"inject_keys\",\"steps\":["
        "{\"op\":\"down\",\"code\":29},{\"op\":\"tap\",\"code\":46},"
        "{\"op\":\"sleep\",\"ms\":20},{\"op\":\"up\",\"code\":29}]}";
    assert(wg_proto_parse_line(ik, &base, &msg) == 0);
    assert(msg.type == WG_IN_MSG_INJECT_KEYS && msg.u.inject_keys.count == 4);
    assert(msg.u.inject_keys.steps[0].op == WG_INJECT_OP_DOWN && msg.u.inject_keys.steps[0].code == 29);
    assert(msg.u.inject_keys.steps[1].op == WG_INJECT_OP_TAP && msg.u.inject_keys.steps[1].code == 46);
    assert(msg.u.inject_keys.steps[2].op == WG_INJECT_OP_SLEEP && msg.u.inject_keys.steps[2].ms == 20);
    assert(msg.u.inject_keys.steps[3].op == WG_INJECT_OP_UP && msg.u.inject_keys.steps[3].code == 29);

    /* 6. inject_mouse */
    assert(wg_proto_parse_line("{\"type\":\"inject_mouse\",\"op\":\"wheel\",\"btn\":1,\"delta\":-2}",
                               &base, &msg) == 0);
    assert(msg.type == WG_IN_MSG_INJECT_MOUSE);
    assert(msg.u.inject_mouse.op == WG_MOUSE_OP_WHEEL && msg.u.inject_mouse.delta == -2);

    /* 7. ping */
    assert(wg_proto_parse_line("{\"type\":\"ping\",\"seq\":42}", &base, &msg) == 0);
    assert(msg.type == WG_IN_MSG_PING && msg.u.ping.seq == 42);

    /* Invalid JSON rejected */
    assert(wg_proto_parse_line("not json", &base, &msg) == -1);
    assert(wg_proto_parse_line("{\"type\":\"bogus\"}", &base, &msg) == -1);
    assert(wg_proto_parse_line("{\"type\":\"ping\",\"seq\":1} trailing", &base, &msg) == -1);
    /* Truncated \uXXXX escape rejected without OOB read */
    assert(wg_proto_parse_line("{\"type\":\"\\u00", &base, &msg) == -1);
    assert(wg_proto_parse_line("{\"type\":\"ping\",\"seq\":1,\"x\":\"\\u12", &base, &msg) == -1);
    /* Out-of-range floating-point number rejected cleanly without int64 UB */
    assert(wg_proto_parse_line("{\"type\":\"ping\",\"seq\":1e30}", &base, &msg) == -1);
    assert(wg_proto_parse_line("{\"type\":\"ping\",\"seq\":9223372036854775808.0}", &base, &msg) == -1);
    /* inject_keys exceeding WG_MAX_INJECT_STEPS rejected instead of dropping trailing up steps */
    {
        char big_ik[8192];
        size_t pos = (size_t)snprintf(big_ik, sizeof(big_ik), "{\"type\":\"inject_keys\",\"steps\":[");
        for (size_t s = 0; s < WG_MAX_INJECT_STEPS + 1; s++) {
            int wn = snprintf(big_ik + pos, sizeof(big_ik) - pos, "%s{\"op\":\"tap\",\"code\":30}",
                              (s > 0) ? "," : "");
            assert(wn > 0 && (size_t)wn < sizeof(big_ik) - pos);
            pos += (size_t)wn;
        }
        int wn = snprintf(big_ik + pos, sizeof(big_ik) - pos, "]}");
        assert(wn > 0 && (size_t)wn < sizeof(big_ik) - pos);
        assert(wg_proto_parse_line(big_ik, &base, &msg) == -1);
    }

    /* Outbound NDJSON encoding */
    char buf[WG_PROTO_MAX_LINE];
    wg_out_event_t ev;

    memset(&ev, 0, sizeof(ev));
    ev.type = WG_OUT_EV_HELLO_ACK;
    ev.u.hello_ack.version = 1;
    ev.u.hello_ack.device_count = 1;
    snprintf(ev.u.hello_ack.devices[0].path, sizeof(ev.u.hello_ack.devices[0].path), "/dev/input/event4");
    snprintf(ev.u.hello_ack.devices[0].name, sizeof(ev.u.hello_ack.devices[0].name), "Logitech \"G502\"");
    ev.u.hello_ack.devices[0].has_x1 = true;
    ev.u.hello_ack.devices[0].has_x2 = false;
    assert(wg_proto_encode_event(&ev, buf, sizeof(buf)) > 0);
    assert(strcmp(buf,
        "{\"type\":\"hello_ack\",\"version\":1,\"devices\":[{\"path\":\"/dev/input/event4\",\"name\":\"Logitech \\\"G502\\\"\",\"has_x1\":true,\"has_x2\":false}]}\n") == 0);

    memset(&ev, 0, sizeof(ev));
    ev.type = WG_OUT_EV_TRIGGER_UP;
    ev.u.trigger_up.btn = WG_TRIG_RIGHT;
    ev.u.trigger_up.was_gesture = true;
    ev.u.trigger_up.ts = 1734076800250;
    assert(wg_proto_encode_event(&ev, buf, sizeof(buf)) > 0);
    assert(strcmp(buf, "{\"type\":\"trigger_up\",\"btn\":1,\"was_gesture\":true,\"ts\":1734076800250}\n") == 0);

    memset(&ev, 0, sizeof(ev));
    ev.type = WG_OUT_EV_STAY_TIMEOUT;
    ev.u.stay_timeout.kind = WG_TIMEOUT_INITIAL;
    ev.u.stay_timeout.btn = WG_TRIG_RIGHT;
    ev.u.stay_timeout.ts = 1734076800323;
    assert(wg_proto_encode_event(&ev, buf, sizeof(buf)) > 0);
    assert(strcmp(buf, "{\"type\":\"stay_timeout\",\"kind\":\"initial\",\"btn\":1,\"ts\":1734076800323}\n") == 0);

    memset(&ev, 0, sizeof(ev));
    ev.type = WG_OUT_EV_PONG;
    ev.u.pong.seq = 42;
    assert(wg_proto_encode_event(&ev, buf, sizeof(buf)) > 0);
    assert(strcmp(buf, "{\"type\":\"pong\",\"seq\":42}\n") == 0);

    memset(&ev, 0, sizeof(ev));
    ev.type = WG_OUT_EV_ERROR;
    snprintf(ev.u.error.code, sizeof(ev.u.error.code), "%s", "handshake_required");
    snprintf(ev.u.error.message, sizeof(ev.u.error.message), "%s", "hello required");
    assert(wg_proto_encode_event(&ev, buf, sizeof(buf)) > 0);
    assert(strcmp(buf, "{\"type\":\"error\",\"code\":\"handshake_required\",\"message\":\"hello required\"}\n") == 0);
}

static void set_bit(uint8_t *bits, unsigned int bit)
{
    bits[bit >> 3] |= (uint8_t)(1u << (bit & 7u));
}

static void test_evdev_device_classification(void)
{
    uint8_t evbit[WG_BITS_BYTES(EV_MAX)];
    uint8_t keybit[WG_BITS_BYTES(KEY_MAX)];
    uint8_t relbit[WG_BITS_BYTES(REL_MAX)];
    uint8_t absbit[WG_BITS_BYTES(ABS_MAX)];
    uint8_t propbit[WG_BITS_BYTES(INPUT_PROP_MAX)];
    bool is_mouse = false, is_kbd = false, has_x1 = false, has_x2 = false;

    /* 1. Real USB mouse with X1 & X2 */
    memset(evbit, 0, sizeof(evbit));
    memset(keybit, 0, sizeof(keybit));
    memset(relbit, 0, sizeof(relbit));
    memset(absbit, 0, sizeof(absbit));
    memset(propbit, 0, sizeof(propbit));
    set_bit(evbit, EV_REL);
    set_bit(evbit, EV_KEY);
    set_bit(relbit, REL_X);
    set_bit(relbit, REL_Y);
    set_bit(keybit, BTN_LEFT);
    set_bit(keybit, BTN_RIGHT);
    set_bit(keybit, BTN_SIDE);
    set_bit(keybit, BTN_EXTRA);
    wg_evdev_classify_caps("Logitech MX Master", evbit, keybit, relbit, absbit, propbit,
                           &is_mouse, &is_kbd, &has_x1, &has_x2);
    assert(is_mouse && !is_kbd && has_x1 && has_x2);

    /* 2. Touchpad (has BTN_TOOL_FINGER / ABS_MT_POSITION_X) MUST be excluded */
    set_bit(keybit, BTN_TOOL_FINGER);
    set_bit(evbit, EV_ABS);
    set_bit(absbit, ABS_MT_POSITION_X);
    wg_evdev_classify_caps("Synaptics TouchPad", evbit, keybit, relbit, absbit, propbit,
                           &is_mouse, &is_kbd, &has_x1, &has_x2);
    assert(!is_mouse && !is_kbd);

    /* 3. Our own virtual devices MUST be strictly excluded (anti-loopback) */
    memset(absbit, 0, sizeof(absbit));
    keybit[BTN_TOOL_FINGER >> 3] &= (uint8_t)~(1u << (BTN_TOOL_FINGER & 7u));
    wg_evdev_classify_caps(WG_UINPUT_MOUSE_NAME, evbit, keybit, relbit, absbit, propbit,
                           &is_mouse, &is_kbd, &has_x1, &has_x2);
    assert(!is_mouse && !is_kbd);

    /* 4. Real keyboard accepted; Power Button excluded */
    memset(evbit, 0, sizeof(evbit));
    memset(keybit, 0, sizeof(keybit));
    memset(relbit, 0, sizeof(relbit));
    set_bit(evbit, EV_KEY);
    set_bit(keybit, KEY_POWER);
    wg_evdev_classify_caps("Power Button", evbit, keybit, relbit, absbit, propbit,
                           &is_mouse, &is_kbd, &has_x1, &has_x2);
    assert(!is_mouse && !is_kbd);

    set_bit(keybit, KEY_A);
    set_bit(keybit, KEY_Z);
    set_bit(keybit, KEY_ENTER);
    wg_evdev_classify_caps("AT Translated Set 2 keyboard", evbit, keybit, relbit, absbit, propbit,
                           &is_mouse, &is_kbd, &has_x1, &has_x2);
    assert(!is_mouse && is_kbd);

    wg_evdev_classify_caps(WG_UINPUT_KBD_NAME, evbit, keybit, relbit, absbit, propbit,
                           &is_mouse, &is_kbd, &has_x1, &has_x2);
    assert(!is_mouse && !is_kbd);

    /* VMware VMMouse / QEMU USB Tablet seamless absolute pointer -> accepted as abs mouse */
    bool is_abs_mouse = false;
    memset(evbit, 0, sizeof(evbit));
    memset(keybit, 0, sizeof(keybit));
    memset(relbit, 0, sizeof(relbit));
    memset(absbit, 0, sizeof(absbit));
    memset(propbit, 0, sizeof(propbit));
    set_bit(evbit, EV_KEY);
    set_bit(evbit, EV_ABS);
    set_bit(keybit, BTN_LEFT);
    set_bit(keybit, BTN_RIGHT);
    set_bit(keybit, BTN_MIDDLE);
    set_bit(absbit, ABS_X);
    set_bit(absbit, ABS_Y);
    wg_evdev_classify_caps_ex("VirtualPS/2 VMware VMMouse", evbit, keybit, relbit, absbit, propbit,
                              &is_mouse, &is_abs_mouse, &is_kbd, &has_x1, &has_x2);
    assert(is_mouse && is_abs_mouse && !is_kbd);

    /* Self virtual abs pointer must be excluded */
    wg_evdev_classify_caps_ex(WG_UINPUT_ABS_MOUSE_NAME, evbit, keybit, relbit, absbit, propbit,
                              &is_mouse, &is_abs_mouse, &is_kbd, &has_x1, &has_x2);
    assert(!is_mouse && !is_abs_mouse);

    /* Direct touchscreen (INPUT_PROP_DIRECT / BTN_TOUCH) must remain excluded */
    set_bit(propbit, INPUT_PROP_DIRECT);
    wg_evdev_classify_caps_ex("Virtual Touchscreen", evbit, keybit, relbit, absbit, propbit,
                              &is_mouse, &is_abs_mouse, &is_kbd, &has_x1, &has_x2);
    assert(!is_mouse && !is_abs_mouse);
}

static void test_abs_pointer_gesture_and_click(void)
{
    mock_sink_t sink;
    wg_state_machine_t sm;
    init_connected_sm(&sm, &sink);

    /* Right button down + ABS delta >= 5px enters gesture without replaying right-click */
    wg_sm_handle_mouse_event(&sm, EV_KEY, BTN_RIGHT, 1, 1000, 1000);
    wg_sm_handle_mouse_event(&sm, EV_SYN, SYN_REPORT, 0, 1000, 1000);
    assert(sm.state == WG_STATE_WITHHELD);

    wg_sm_handle_mouse_abs_delta(&sm, false, 3, 1010, 1010);
    assert(sm.state == WG_STATE_WITHHELD);
    wg_sm_handle_mouse_abs_delta(&sm, true, 4, 1020, 1020);
    assert(sm.state == WG_STATE_GESTURE);
    assert(sink.out_ev_count == 2);
    assert(sink.out_evs[1].type == WG_OUT_EV_GESTURE_START);

    wg_sm_handle_mouse_event(&sm, EV_KEY, BTN_RIGHT, 0, 1050, 1050);
    wg_sm_handle_mouse_event(&sm, EV_SYN, SYN_REPORT, 0, 1050, 1050);
    assert(sm.state == WG_STATE_IDLE);
    assert(count_mouse_key(&sink, BTN_RIGHT, 1) == 0); /* right-click swallowed cleanly */
    assert(sink.out_ev_count == 3);
    assert(sink.out_evs[2].type == WG_OUT_EV_TRIGGER_UP);
    assert(sink.out_evs[2].u.trigger_up.was_gesture == true);
}

static void write_text_file(const char *path, const char *content)
{
    FILE *fp = fopen(path, "w");
    assert(fp != NULL);
    fputs(content, fp);
    fclose(fp);
}

static void test_ipc_peercred_auth_and_socket_roundtrip(void)
{
    char base_dir[128];
    snprintf(base_dir, sizeof(base_dir), "/tmp/wg_inputd_test_%d", (int)getpid());
    char seats_dir[160];
    char sessions_dir[160];
    char seat0_path[192];
    char sess_path[192];
    char sock_path[192];

    snprintf(seats_dir, sizeof(seats_dir), "%s/seats", base_dir);
    snprintf(sessions_dir, sizeof(sessions_dir), "%s/sessions", base_dir);
    snprintf(seat0_path, sizeof(seat0_path), "%s/seat0", seats_dir);
    snprintf(sess_path, sizeof(sess_path), "%s/305", sessions_dir);
    snprintf(sock_path, sizeof(sock_path), "%s/inputd.sock", base_dir);

    (void)mkdir(base_dir, 0755);
    (void)mkdir(seats_dir, 0755);
    (void)mkdir(sessions_dir, 0755);

    uid_t my_uid = getuid();
    unsetenv("WGESTURES_INPUTD_ALLOW_UID");

    /* Active wayland session owned by my_uid -> allow my_uid, reject my_uid+1 */
    write_text_file(seat0_path, "IS_SEAT0=1\nACTIVE=305\n");
    char sess_content[256];
    snprintf(sess_content, sizeof(sess_content),
             "UID=%u\nSTATE=active\nTYPE=wayland\nCLASS=user\n", (unsigned int)my_uid);
    write_text_file(sess_path, sess_content);

    assert(wg_ipc_verify_peer_uid(my_uid, seats_dir, sessions_dir) == true);
    assert(wg_ipc_verify_peer_uid(my_uid + 1, seats_dir, sessions_dir) == false);

    /* Non-graphical TTY session -> rejected */
    snprintf(sess_content, sizeof(sess_content),
             "UID=%u\nSTATE=active\nTYPE=tty\nCLASS=user\n", (unsigned int)my_uid);
    write_text_file(sess_path, sess_content);
    assert(wg_ipc_verify_peer_uid(my_uid, seats_dir, sessions_dir) == false);

    /* Greeter class -> rejected */
    snprintf(sess_content, sizeof(sess_content),
             "UID=%u\nSTATE=active\nTYPE=wayland\nCLASS=greeter\n", (unsigned int)my_uid);
    write_text_file(sess_path, sess_content);
    assert(wg_ipc_verify_peer_uid(my_uid, seats_dir, sessions_dir) == false);

    /* Lock-screen class -> rejected */
    snprintf(sess_content, sizeof(sess_content),
             "UID=%u\nSTATE=active\nTYPE=wayland\nCLASS=lock-screen\n", (unsigned int)my_uid);
    write_text_file(sess_path, sess_content);
    assert(wg_ipc_verify_peer_uid(my_uid, seats_dir, sessions_dir) == false);

    /* Locked session (LOCKED_HINT=yes) -> rejected */
    snprintf(sess_content, sizeof(sess_content),
             "UID=%u\nSTATE=active\nTYPE=wayland\nCLASS=user\nLOCKED_HINT=yes\n", (unsigned int)my_uid);
    write_text_file(sess_path, sess_content);
    assert(wg_ipc_verify_peer_uid(my_uid, seats_dir, sessions_dir) == false);

    /* Missing STATE=active -> rejected */
    snprintf(sess_content, sizeof(sess_content),
             "UID=%u\nTYPE=wayland\nCLASS=user\n", (unsigned int)my_uid);
    write_text_file(sess_path, sess_content);
    assert(wg_ipc_verify_peer_uid(my_uid, seats_dir, sessions_dir) == false);

    /* Restore valid Wayland session and run real AF_UNIX SO_PEERCRED accept + NDJSON test */
    snprintf(sess_content, sizeof(sess_content),
             "UID=%u\nSTATE=active\nTYPE=wayland\nCLASS=user\n", (unsigned int)my_uid);
    write_text_file(sess_path, sess_content);

    wg_ipc_server_t srv;
    assert(wg_ipc_init(&srv, sock_path, seats_dir, sessions_dir) == 0);

    int cfd = socket(AF_UNIX, SOCK_STREAM, 0);
    assert(cfd >= 0);
    struct sockaddr_un addr;
    memset(&addr, 0, sizeof(addr));
    addr.sun_family = AF_UNIX;
    size_t sp_len = strlen(sock_path);
    assert(sp_len < sizeof(addr.sun_path));
    memcpy(addr.sun_path, sock_path, sp_len + 1);
    assert(connect(cfd, (struct sockaddr *)&addr, sizeof(addr)) == 0);

    bool replaced = false;
    assert(wg_ipc_accept(&srv, 5000, &replaced) == 1);
    assert(replaced == false);
    assert(srv.client_uid == my_uid);

    /* Send pong over socket and verify client reads exact NDJSON line */
    wg_out_event_t pong;
    memset(&pong, 0, sizeof(pong));
    pong.type = WG_OUT_EV_PONG;
    pong.u.pong.seq = 77;
    assert(wg_ipc_send_event(&srv, &pong) == 0);

    char rbuf[128];
    ssize_t rn = read(cfd, rbuf, sizeof(rbuf) - 1);
    assert(rn > 0);
    rbuf[rn] = '\0';
    assert(strcmp(rbuf, "{\"type\":\"pong\",\"seq\":77}\n") == 0);

    close(cfd);
    wg_ipc_destroy(&srv);

    /* Env override test */
    char uid_env[32];
    snprintf(uid_env, sizeof(uid_env), "%u", (unsigned int)(my_uid + 42));
    setenv("WGESTURES_INPUTD_ALLOW_UID", uid_env, 1);
    assert(wg_ipc_verify_peer_uid(my_uid + 42, seats_dir, sessions_dir) == true);
    assert(wg_ipc_verify_peer_uid(my_uid, seats_dir, sessions_dir) == false);
    unsetenv("WGESTURES_INPUTD_ALLOW_UID");

    (void)unlink(seat0_path);
    (void)unlink(sess_path);
    (void)rmdir(seats_dir);
    (void)rmdir(sessions_dir);
    (void)rmdir(base_dir);
}

int main(void)
{
    test_short_click_replay();
    test_gesture_deadzone_and_rel_passthrough();
    test_initial_stay_timeout_native_drag();
    test_mid_stay_timeout_and_cancel();
    test_all_seven_modifiers_swallowed();
    test_super_key_three_branches();
    test_left_handed_mapping();
    test_pause_hotkey_and_tray_toggle();
    test_watchdog_and_disconnect_safety();
    test_nonblocking_inject_keys_queue();
    test_protocol_ndjson_codec();
    test_evdev_device_classification();
    test_abs_pointer_gesture_and_click();
    test_ipc_peercred_auth_and_socket_roundtrip();

    printf("ALL 14 wgestures-inputd unit tests PASSED!\n");
    return 0;
}
