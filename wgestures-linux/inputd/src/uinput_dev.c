#include "uinput_dev.h"

#include <errno.h>
#include <fcntl.h>
#include <linux/input.h>
#include <linux/uinput.h>
#include <stdio.h>
#include <string.h>
#include <sys/ioctl.h>
#include <unistd.h>

static void write_ev(int fd, uint16_t type, uint16_t code, int32_t value)
{
    if (fd < 0) {
        return;
    }
    struct input_event ev;
    memset(&ev, 0, sizeof(ev));
    ev.type = type;
    ev.code = code;
    ev.value = value;

    ssize_t r;
    do {
        r = write(fd, &ev, sizeof(ev));
    } while (r < 0 && errno == EINTR);
}

static void injected_key_set(wg_uinput_t *ui, uint16_t code, bool down)
{
    if (code >= KEY_MAX) {
        return;
    }
    if (down) {
        ui->injected_keys_down[code >> 3] |= (uint8_t)(1u << (code & 7u));
    } else {
        ui->injected_keys_down[code >> 3] &= (uint8_t)~(1u << (code & 7u));
    }
}

static bool injected_key_is_down(const wg_uinput_t *ui, uint16_t code)
{
    if (code >= KEY_MAX) {
        return false;
    }
    return (ui->injected_keys_down[code >> 3] & (uint8_t)(1u << (code & 7u))) != 0u;
}

static int create_virtual_mouse(void)
{
    int fd = open("/dev/uinput", O_WRONLY | O_NONBLOCK | O_CLOEXEC);
    if (fd < 0) {
        fprintf(stderr, "wgestures-inputd: open(/dev/uinput) for mouse failed: %s\n",
                strerror(errno));
        return -1;
    }

    if (ioctl(fd, UI_SET_EVBIT, EV_SYN) < 0 ||
        ioctl(fd, UI_SET_EVBIT, EV_KEY) < 0 ||
        ioctl(fd, UI_SET_EVBIT, EV_REL) < 0) {
        goto fail;
    }

    static const uint16_t k_mouse_btns[] = {
        BTN_LEFT, BTN_RIGHT, BTN_MIDDLE, BTN_SIDE,
        BTN_EXTRA, BTN_FORWARD, BTN_BACK, BTN_TASK
    };
    for (size_t i = 0; i < sizeof(k_mouse_btns) / sizeof(k_mouse_btns[0]); i++) {
        if (ioctl(fd, UI_SET_KEYBIT, k_mouse_btns[i]) < 0) {
            goto fail;
        }
    }

    static const uint16_t k_rel_axes[] = {
        REL_X, REL_Y, REL_WHEEL, REL_HWHEEL
#ifdef REL_WHEEL_HI_RES
        , REL_WHEEL_HI_RES
#endif
#ifdef REL_HWHEEL_HI_RES
        , REL_HWHEEL_HI_RES
#endif
    };
    for (size_t i = 0; i < sizeof(k_rel_axes) / sizeof(k_rel_axes[0]); i++) {
        if (ioctl(fd, UI_SET_RELBIT, k_rel_axes[i]) < 0) {
            goto fail;
        }
    }

    struct uinput_setup usetup;
    memset(&usetup, 0, sizeof(usetup));
    usetup.id.bustype = BUS_VIRTUAL;
    usetup.id.vendor = 0x1d6b;
    usetup.id.product = 0x5747; /* "WG" */
    usetup.id.version = 1;
    snprintf(usetup.name, sizeof(usetup.name), "%s", WG_UINPUT_MOUSE_NAME);

    if (ioctl(fd, UI_DEV_SETUP, &usetup) < 0 ||
        ioctl(fd, UI_DEV_CREATE) < 0) {
        goto fail;
    }

    return fd;

fail:
    fprintf(stderr, "wgestures-inputd: failed to create virtual mouse: %s\n", strerror(errno));
    close(fd);
    return -1;
}

static int create_virtual_abs_mouse(int32_t x_min, int32_t x_max,
                                    int32_t y_min, int32_t y_max)
{
    int fd = open("/dev/uinput", O_WRONLY | O_NONBLOCK | O_CLOEXEC);
    if (fd < 0) {
        fprintf(stderr, "wgestures-inputd: open(/dev/uinput) for abs mouse failed: %s\n",
                strerror(errno));
        return -1;
    }

    if (x_max <= x_min) {
        x_min = 0;
        x_max = 65535;
    }
    if (y_max <= y_min) {
        y_min = 0;
        y_max = 65535;
    }

    if (ioctl(fd, UI_SET_EVBIT, EV_SYN) < 0 ||
        ioctl(fd, UI_SET_EVBIT, EV_KEY) < 0 ||
        ioctl(fd, UI_SET_EVBIT, EV_ABS) < 0) {
        goto fail;
    }

    static const uint16_t k_abs_btns[] = {
        BTN_LEFT, BTN_RIGHT, BTN_MIDDLE, BTN_SIDE, BTN_EXTRA
    };
    for (size_t i = 0; i < sizeof(k_abs_btns) / sizeof(k_abs_btns[0]); i++) {
        if (ioctl(fd, UI_SET_KEYBIT, k_abs_btns[i]) < 0) {
            goto fail;
        }
    }

    if (ioctl(fd, UI_SET_ABSBIT, ABS_X) < 0 ||
        ioctl(fd, UI_SET_ABSBIT, ABS_Y) < 0) {
        goto fail;
    }

    struct uinput_abs_setup abs_setup;
    memset(&abs_setup, 0, sizeof(abs_setup));
    abs_setup.code = ABS_X;
    abs_setup.absinfo.minimum = x_min;
    abs_setup.absinfo.maximum = x_max;
    if (ioctl(fd, UI_ABS_SETUP, &abs_setup) < 0) {
        goto fail;
    }

    memset(&abs_setup, 0, sizeof(abs_setup));
    abs_setup.code = ABS_Y;
    abs_setup.absinfo.minimum = y_min;
    abs_setup.absinfo.maximum = y_max;
    if (ioctl(fd, UI_ABS_SETUP, &abs_setup) < 0) {
        goto fail;
    }

    struct uinput_setup usetup;
    memset(&usetup, 0, sizeof(usetup));
    usetup.id.bustype = BUS_VIRTUAL;
    usetup.id.vendor = 0x1d6b;
    usetup.id.product = 0x5749; /* "WG" abs pointer */
    usetup.id.version = 1;
    snprintf(usetup.name, sizeof(usetup.name), "%s", WG_UINPUT_ABS_MOUSE_NAME);

    if (ioctl(fd, UI_DEV_SETUP, &usetup) < 0 ||
        ioctl(fd, UI_DEV_CREATE) < 0) {
        goto fail;
    }

    return fd;

fail:
    fprintf(stderr, "wgestures-inputd: failed to create virtual abs pointer: %s\n",
            strerror(errno));
    close(fd);
    return -1;
}

static int create_virtual_keyboard(void)
{
    int fd = open("/dev/uinput", O_WRONLY | O_NONBLOCK | O_CLOEXEC);
    if (fd < 0) {
        fprintf(stderr, "wgestures-inputd: open(/dev/uinput) for keyboard failed: %s\n",
                strerror(errno));
        return -1;
    }

    if (ioctl(fd, UI_SET_EVBIT, EV_SYN) < 0 ||
        ioctl(fd, UI_SET_EVBIT, EV_KEY) < 0) {
        goto fail;
    }

    /* Register standard + media keyboard keys while excluding BTN_* mouse/gamepad ranges */
    for (uint16_t code = KEY_ESC; code <= 248; code++) {
        if (ioctl(fd, UI_SET_KEYBIT, code) < 0) {
            goto fail;
        }
    }
    for (uint16_t code = 0x160; code <= 0x1df; code++) {
        if (ioctl(fd, UI_SET_KEYBIT, code) < 0) {
            goto fail;
        }
    }

    struct uinput_setup usetup;
    memset(&usetup, 0, sizeof(usetup));
    usetup.id.bustype = BUS_VIRTUAL;
    usetup.id.vendor = 0x1d6b;
    usetup.id.product = 0x5748;
    usetup.id.version = 1;
    snprintf(usetup.name, sizeof(usetup.name), "%s", WG_UINPUT_KBD_NAME);

    if (ioctl(fd, UI_DEV_SETUP, &usetup) < 0 ||
        ioctl(fd, UI_DEV_CREATE) < 0) {
        goto fail;
    }

    return fd;

fail:
    fprintf(stderr, "wgestures-inputd: failed to create virtual keyboard: %s\n", strerror(errno));
    close(fd);
    return -1;
}

int wg_uinput_init(wg_uinput_t *ui)
{
    if (!ui) {
        return -1;
    }
    memset(ui, 0, sizeof(*ui));
    ui->mouse_fd = -1;
    ui->abs_mouse_fd = -1;
    ui->kbd_fd = -1;

    ui->mouse_fd = create_virtual_mouse();
    if (ui->mouse_fd < 0) {
        return -1;
    }
    ui->kbd_fd = create_virtual_keyboard();
    if (ui->kbd_fd < 0) {
        (void)ioctl(ui->mouse_fd, UI_DEV_DESTROY);
        close(ui->mouse_fd);
        ui->mouse_fd = -1;
        return -1;
    }
    return 0;
}

int wg_uinput_ensure_abs_mouse(wg_uinput_t *ui,
                               int32_t x_min,
                               int32_t x_max,
                               int32_t y_min,
                               int32_t y_max)
{
    if (!ui) {
        return -1;
    }
    if (ui->abs_mouse_fd >= 0) {
        return 0;
    }
    ui->abs_mouse_fd = create_virtual_abs_mouse(x_min, x_max, y_min, y_max);
    if (ui->abs_mouse_fd < 0) {
        return -1;
    }
    ui->abs_x_min = x_min;
    ui->abs_x_max = x_max;
    ui->abs_y_min = y_min;
    ui->abs_y_max = y_max;
    fprintf(stderr, "wgestures-inputd: created %s (X:%d..%d Y:%d..%d)\n",
            WG_UINPUT_ABS_MOUSE_NAME, x_min, x_max, y_min, y_max);
    return 0;
}

void wg_uinput_init_mock(wg_uinput_t *ui, wg_uinput_mock_key_cb kbd_cb, void *ctx)
{
    if (!ui) {
        return;
    }
    memset(ui, 0, sizeof(*ui));
    ui->mouse_fd = -1;
    ui->abs_mouse_fd = -1;
    ui->kbd_fd = -1;
    ui->mock_kbd_cb = kbd_cb;
    ui->mock_ctx = ctx;
}

void wg_uinput_destroy(wg_uinput_t *ui)
{
    if (!ui) {
        return;
    }
    wg_uinput_release_all_injected(ui);
    if (ui->mouse_fd >= 0) {
        (void)ioctl(ui->mouse_fd, UI_DEV_DESTROY);
        close(ui->mouse_fd);
        ui->mouse_fd = -1;
    }
    if (ui->abs_mouse_fd >= 0) {
        (void)ioctl(ui->abs_mouse_fd, UI_DEV_DESTROY);
        close(ui->abs_mouse_fd);
        ui->abs_mouse_fd = -1;
    }
    if (ui->kbd_fd >= 0) {
        (void)ioctl(ui->kbd_fd, UI_DEV_DESTROY);
        close(ui->kbd_fd);
        ui->kbd_fd = -1;
    }
}

void wg_uinput_mouse_key(wg_uinput_t *ui, uint16_t code, int32_t value)
{
    if (!ui) {
        return;
    }
    write_ev(ui->mouse_fd, EV_KEY, code, value);
}

void wg_uinput_mouse_rel(wg_uinput_t *ui, uint16_t code, int32_t value)
{
    if (!ui) {
        return;
    }
    write_ev(ui->mouse_fd, EV_REL, code, value);
}

void wg_uinput_mouse_syn(wg_uinput_t *ui)
{
    if (!ui) {
        return;
    }
    write_ev(ui->mouse_fd, EV_SYN, SYN_REPORT, 0);
}

void wg_uinput_abs_mouse_abs(wg_uinput_t *ui, uint16_t code, int32_t value)
{
    if (!ui) {
        return;
    }
    write_ev(ui->abs_mouse_fd, EV_ABS, code, value);
}

void wg_uinput_abs_mouse_syn(wg_uinput_t *ui)
{
    if (!ui) {
        return;
    }
    write_ev(ui->abs_mouse_fd, EV_SYN, SYN_REPORT, 0);
}

void wg_uinput_kbd_key(wg_uinput_t *ui, uint16_t code, int32_t value)
{
    if (!ui) {
        return;
    }
    if (ui->kbd_fd >= 0) {
        write_ev(ui->kbd_fd, EV_KEY, code, value);
        write_ev(ui->kbd_fd, EV_SYN, SYN_REPORT, 0);
    } else if (ui->mock_kbd_cb) {
        ui->mock_kbd_cb(ui->mock_ctx, code, value);
    }
}

int wg_uinput_enqueue_keys(wg_uinput_t *ui,
                           const wg_inject_step_t *steps,
                           size_t count,
                           int64_t now_mono_ms)
{
    if (!ui || (!steps && count > 0)) {
        return -1;
    }
    if (ui->q_count + count > WG_INJECT_QUEUE_CAP) {
        return -1;
    }
    for (size_t i = 0; i < count; i++) {
        size_t tail = (ui->q_head + ui->q_count) % WG_INJECT_QUEUE_CAP;
        ui->queue[tail] = steps[i];
        ui->q_count++;
    }
    wg_uinput_pump_inject(ui, now_mono_ms);
    return 0;
}

void wg_uinput_pump_inject(wg_uinput_t *ui, int64_t now_mono_ms)
{
    if (!ui) {
        return;
    }
    while (ui->q_count > 0) {
        if (ui->wait_until_mono_ms > now_mono_ms) {
            return;
        }
        ui->wait_until_mono_ms = 0;

        wg_inject_step_t step = ui->queue[ui->q_head];
        ui->q_head = (ui->q_head + 1) % WG_INJECT_QUEUE_CAP;
        ui->q_count--;

        switch (step.op) {
        case WG_INJECT_OP_DOWN:
            injected_key_set(ui, step.code, true);
            wg_uinput_kbd_key(ui, step.code, 1);
            break;
        case WG_INJECT_OP_UP:
            injected_key_set(ui, step.code, false);
            wg_uinput_kbd_key(ui, step.code, 0);
            break;
        case WG_INJECT_OP_TAP:
            wg_uinput_kbd_key(ui, step.code, 1);
            wg_uinput_kbd_key(ui, step.code, 0);
            injected_key_set(ui, step.code, false);
            break;
        case WG_INJECT_OP_SLEEP:
            if (step.ms > 0) {
                ui->wait_until_mono_ms = now_mono_ms + step.ms;
                return;
            }
            break;
        case WG_INJECT_OP_NONE:
        default:
            break;
        }
    }
}

int64_t wg_uinput_next_inject_timeout_ms(const wg_uinput_t *ui, int64_t now_mono_ms)
{
    if (!ui || ui->q_count == 0) {
        return -1;
    }
    if (ui->wait_until_mono_ms <= now_mono_ms) {
        return 0;
    }
    return ui->wait_until_mono_ms - now_mono_ms;
}

static uint16_t map_inject_mouse_btn(int32_t btn, bool left_handed)
{
    /* Contract 1.3: 1=Left, 2=Right, 3=Middle, 4=X1, 5=X2 */
    switch (btn) {
    case 1: return left_handed ? BTN_RIGHT : BTN_LEFT;
    case 2: return left_handed ? BTN_LEFT : BTN_RIGHT;
    case 3: return BTN_MIDDLE;
    case 4: return BTN_SIDE;
    case 5: return BTN_EXTRA;
    default: return 0;
    }
}

int wg_uinput_inject_mouse(wg_uinput_t *ui,
                           wg_inject_mouse_op_t op,
                           int32_t btn,
                           int32_t delta,
                           bool left_handed)
{
    if (!ui) {
        return -1;
    }
    if (op == WG_MOUSE_OP_WHEEL) {
        if (delta != 0) {
            wg_uinput_mouse_rel(ui, REL_WHEEL, delta);
#ifdef REL_WHEEL_HI_RES
            wg_uinput_mouse_rel(ui, REL_WHEEL_HI_RES, delta * 120);
#endif
            wg_uinput_mouse_syn(ui);
        }
        return 0;
    }

    uint16_t code = map_inject_mouse_btn(btn, left_handed);
    if (code == 0) {
        return -1;
    }
    uint32_t bit = 1u << (unsigned int)(code - BTN_MOUSE);

    switch (op) {
    case WG_MOUSE_OP_CLICK:
        wg_uinput_mouse_key(ui, code, 1);
        wg_uinput_mouse_syn(ui);
        wg_uinput_mouse_key(ui, code, 0);
        wg_uinput_mouse_syn(ui);
        ui->injected_mouse_down &= ~bit;
        return 0;
    case WG_MOUSE_OP_DOWN:
        wg_uinput_mouse_key(ui, code, 1);
        wg_uinput_mouse_syn(ui);
        ui->injected_mouse_down |= bit;
        return 0;
    case WG_MOUSE_OP_UP:
        wg_uinput_mouse_key(ui, code, 0);
        wg_uinput_mouse_syn(ui);
        ui->injected_mouse_down &= ~bit;
        return 0;
    case WG_MOUSE_OP_WHEEL:
    case WG_MOUSE_OP_NONE:
    default:
        return -1;
    }
}

void wg_uinput_release_all_injected(wg_uinput_t *ui)
{
    if (!ui) {
        return;
    }
    ui->q_head = 0;
    ui->q_count = 0;
    ui->wait_until_mono_ms = 0;

    for (uint16_t code = 1; code < KEY_MAX; code++) {
        if (injected_key_is_down(ui, code)) {
            injected_key_set(ui, code, false);
            wg_uinput_kbd_key(ui, code, 0);
        }
    }

    bool any_mouse = false;
    for (int i = 0; i < 16; i++) {
        uint32_t bit = 1u << (unsigned int)i;
        if ((ui->injected_mouse_down & bit) != 0u) {
            ui->injected_mouse_down &= ~bit;
            wg_uinput_mouse_key(ui, (uint16_t)(BTN_MOUSE + i), 0);
            any_mouse = true;
        }
    }
    if (any_mouse) {
        wg_uinput_mouse_syn(ui);
    }
}
