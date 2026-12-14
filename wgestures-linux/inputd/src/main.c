#include "evdev_mgr.h"
#include "ipc_server.h"
#include "protocol.h"
#include "state_machine.h"
#include "uinput_dev.h"

#include <errno.h>
#include <linux/input.h>
#include <signal.h>
#include <stdbool.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <sys/epoll.h>
#include <sys/signalfd.h>
#include <time.h>
#include <unistd.h>

#define WG_INPUTD_VERSION "0.1.0"
#define MAX_EPOLL_EVENTS  64

typedef struct {
    int epoll_fd;
    int sig_fd;
    wg_ipc_server_t ipc;
    wg_uinput_t uinput;
    wg_evdev_mgr_t evdev;
    wg_state_machine_t sm;
    bool verbose;
    bool running;
} wg_app_t;

static int64_t now_mono_ms(void)
{
    struct timespec ts;
    clock_gettime(CLOCK_MONOTONIC, &ts);
    return (int64_t)ts.tv_sec * 1000 + (int64_t)(ts.tv_nsec / 1000000);
}

static int64_t now_real_ms(void)
{
    struct timespec ts;
    clock_gettime(CLOCK_REALTIME, &ts);
    return (int64_t)ts.tv_sec * 1000 + (int64_t)(ts.tv_nsec / 1000000);
}

static void update_client_epoll(wg_app_t *app)
{
    if (app->ipc.client_fd < 0) {
        return;
    }
    struct epoll_event ev;
    memset(&ev, 0, sizeof(ev));
    ev.events = EPOLLIN | (wg_ipc_has_pending_tx(&app->ipc) ? EPOLLOUT : 0u);
    ev.data.fd = app->ipc.client_fd;
    (void)epoll_ctl(app->epoll_fd, EPOLL_CTL_MOD, app->ipc.client_fd, &ev);
}

static void sync_grabs_safely(wg_app_t *app)
{
    bool want_mouse = wg_sm_want_mouse_grab(&app->sm);
    bool want_kbd = wg_sm_want_kbd_grab(&app->sm);

    /* Release held virtual keys/buttons before releasing EVIOCGRAB so nothing sticks */
    if (app->evdev.want_kbd_grab && !want_kbd) {
        wg_sm_release_virtual_kbd_keys(&app->sm);
    }
    if (app->evdev.want_mouse_grab && !want_mouse) {
        wg_sm_release_virtual_mouse_buttons(&app->sm);
    }

    wg_evdev_sync_grabs(&app->evdev, want_mouse, want_kbd);
}

static void drop_client_safely(wg_app_t *app, const char *reason)
{
    if (app->ipc.client_fd >= 0) {
        fprintf(stderr, "wgestures-inputd: disconnecting daemon pid=%d (%s); falling back to passthrough\n",
                (int)app->ipc.client_pid, reason);
        (void)epoll_ctl(app->epoll_fd, EPOLL_CTL_DEL, app->ipc.client_fd, NULL);
        wg_ipc_disconnect_client(&app->ipc);
    }
    wg_sm_on_disconnect(&app->sm);
    wg_uinput_release_all_injected(&app->uinput);
    sync_grabs_safely(app);
}

/* ---------------- State Machine Callbacks ---------------- */

static void sm_cb_mouse_key(void *ctx, uint16_t code, int32_t value)
{
    wg_app_t *app = (wg_app_t *)ctx;
    wg_uinput_mouse_key(&app->uinput, code, value);
}

static void sm_cb_mouse_rel(void *ctx, uint16_t code, int32_t value)
{
    wg_app_t *app = (wg_app_t *)ctx;
    wg_uinput_mouse_rel(&app->uinput, code, value);
}

static void sm_cb_mouse_syn(void *ctx)
{
    wg_app_t *app = (wg_app_t *)ctx;
    wg_uinput_mouse_syn(&app->uinput);
}

static void sm_cb_kbd_key(void *ctx, uint16_t code, int32_t value)
{
    wg_app_t *app = (wg_app_t *)ctx;
    wg_uinput_kbd_key(&app->uinput, code, value);
}

static void sm_cb_send_event(void *ctx, const wg_out_event_t *ev)
{
    wg_app_t *app = (wg_app_t *)ctx;
    if (app->ipc.client_fd < 0) {
        return;
    }
    if (wg_ipc_send_event(&app->ipc, ev) != 0) {
        drop_client_safely(app, "tx error");
        return;
    }
    update_client_epoll(app);
}

/* ---------------- Inbound Daemon Message Dispatch ---------------- */

static void handle_ipc_line(void *ctx, const char *line)
{
    wg_app_t *app = (wg_app_t *)ctx;
    wg_in_msg_t msg;

    if (wg_proto_parse_line(line, &app->sm.cfg, &msg) != 0) {
        fprintf(stderr, "wgestures-inputd: ignoring invalid NDJSON message: %.120s\n", line);
        return;
    }

    if (!app->ipc.handshake_done &&
        msg.type != WG_IN_MSG_HELLO &&
        msg.type != WG_IN_MSG_PING) {
        fprintf(stderr, "wgestures-inputd: rejecting message type=%d before hello handshake\n",
                (int)msg.type);
        wg_out_event_t err_ev;
        memset(&err_ev, 0, sizeof(err_ev));
        err_ev.type = WG_OUT_EV_ERROR;
        snprintf(err_ev.u.error.code, sizeof(err_ev.u.error.code), "%s", "handshake_required");
        snprintf(err_ev.u.error.message, sizeof(err_ev.u.error.message), "%s",
                 "hello handshake required before control messages");
        sm_cb_send_event(app, &err_ev);
        return;
    }

    int64_t mono = now_mono_ms();

    switch (msg.type) {
    case WG_IN_MSG_HELLO: {
        app->ipc.handshake_done = true;
        wg_sm_on_connect(&app->sm);
        sync_grabs_safely(app);

        wg_out_event_t ack;
        memset(&ack, 0, sizeof(ack));
        ack.type = WG_OUT_EV_HELLO_ACK;
        ack.u.hello_ack.version = WG_PROTOCOL_VERSION;
        ack.u.hello_ack.device_count = wg_evdev_get_mouse_descs(
            &app->evdev, ack.u.hello_ack.devices, WG_MAX_REPORTED_DEVICES);
        sm_cb_send_event(app, &ack);

        if (app->verbose) {
            fprintf(stderr, "wgestures-inputd: hello v%d acknowledged (%zu mice)\n",
                    msg.u.hello.version, ack.u.hello_ack.device_count);
        }
        break;
    }
    case WG_IN_MSG_CONFIG:
        wg_sm_set_config(&app->sm, &msg.u.config.cfg);
        sync_grabs_safely(app);
        break;

    case WG_IN_MSG_STATE:
        wg_sm_set_daemon_state(&app->sm,
                               msg.u.state.paused,
                               msg.u.state.passthrough,
                               msg.u.state.reason);
        sync_grabs_safely(app);
        break;

    case WG_IN_MSG_GESTURE_CANCEL:
        wg_sm_cancel_gesture(&app->sm, msg.u.gesture_cancel.replay_normal);
        sync_grabs_safely(app);
        break;

    case WG_IN_MSG_INJECT_KEYS:
        if (wg_uinput_enqueue_keys(&app->uinput,
                                   msg.u.inject_keys.steps,
                                   msg.u.inject_keys.count,
                                   mono) != 0) {
            fprintf(stderr, "wgestures-inputd: inject_keys queue full\n");
        }
        break;

    case WG_IN_MSG_INJECT_MOUSE:
        (void)wg_uinput_inject_mouse(&app->uinput,
                                     msg.u.inject_mouse.op,
                                     msg.u.inject_mouse.btn,
                                     msg.u.inject_mouse.delta,
                                     app->sm.cfg.left_handed);
        break;

    case WG_IN_MSG_PING: {
        wg_out_event_t pong;
        memset(&pong, 0, sizeof(pong));
        pong.type = WG_OUT_EV_PONG;
        pong.u.pong.seq = msg.u.ping.seq;
        sm_cb_send_event(app, &pong);
        break;
    }

    case WG_IN_MSG_UNKNOWN:
    default:
        break;
    }
}

/* ---------------- Physical Evdev Event Reading ---------------- */

static void ensure_abs_uinput_for_devices(wg_app_t *app)
{
    if (!app || app->uinput.abs_mouse_fd >= 0) {
        return;
    }
    for (size_t i = 0; i < app->evdev.count; i++) {
        const wg_evdev_dev_t *d = &app->evdev.devices[i];
        if (d->is_mouse && d->is_abs_mouse) {
            (void)wg_uinput_ensure_abs_mouse(&app->uinput,
                                             d->abs_x_min, d->abs_x_max,
                                             d->abs_y_min, d->abs_y_max);
            return;
        }
    }
}

static int32_t scale_abs_to_uinput(int32_t val,
                                   int32_t d_min, int32_t d_max,
                                   int32_t u_min, int32_t u_max)
{
    if (d_min == u_min && d_max == u_max) {
        return val;
    }
    int64_t d_span = (int64_t)d_max - (int64_t)d_min;
    int64_t u_span = (int64_t)u_max - (int64_t)u_min;
    if (d_span <= 0 || u_span <= 0) {
        return val;
    }
    int64_t scaled = (int64_t)u_min + ((int64_t)(val - d_min) * u_span) / d_span;
    if (scaled < u_min) {
        scaled = u_min;
    } else if (scaled > u_max) {
        scaled = u_max;
    }
    return (int32_t)scaled;
}

static void handle_abs_axis_event(wg_app_t *app,
                                  wg_evdev_dev_t *dev,
                                  uint16_t code,
                                  int32_t value,
                                  int64_t mono_ms,
                                  int64_t real_ms,
                                  bool *abs_dirty)
{
    if (code != ABS_X && code != ABS_Y) {
        return;
    }
    if (app->uinput.abs_mouse_fd < 0) {
        (void)wg_uinput_ensure_abs_mouse(&app->uinput,
                                         dev->abs_x_min, dev->abs_x_max,
                                         dev->abs_y_min, dev->abs_y_max);
    }

    bool is_y = (code == ABS_Y);
    int32_t d_min = is_y ? dev->abs_y_min : dev->abs_x_min;
    int32_t d_max = is_y ? dev->abs_y_max : dev->abs_x_max;
    int32_t u_min = is_y ? app->uinput.abs_y_min : app->uinput.abs_x_min;
    int32_t u_max = is_y ? app->uinput.abs_y_max : app->uinput.abs_x_max;

    /* L2 invariant: ALWAYS forward ABS_X/ABS_Y immediately untouched to virtual abs pointer */
    int32_t out_val = scale_abs_to_uinput(value, d_min, d_max, u_min, u_max);
    wg_uinput_abs_mouse_abs(&app->uinput, code, out_val);
    *abs_dirty = true;

    bool *has_last = is_y ? &dev->has_last_abs_y : &dev->has_last_abs_x;
    int32_t *last_val = is_y ? &dev->last_abs_y : &dev->last_abs_x;
    int64_t *rem = is_y ? &dev->abs_rem_y : &dev->abs_rem_x;

    if (!*has_last) {
        *last_val = value;
        *has_last = true;
        return;
    }

    int64_t raw_delta = (int64_t)value - (int64_t)(*last_val);
    *last_val = value;
    if (raw_delta == 0) {
        return;
    }

    int64_t span = (int64_t)d_max - (int64_t)d_min;
    if (span <= 0) {
        span = 65535;
    }
    /* Canonical 16:9 reference (~2048x1152) keeps 5px deadzone accurate across 1080p/2K/4K */
    int64_t ref_px = is_y ? 1152 : 2048;
    int64_t acc = raw_delta * ref_px + *rem;
    int32_t px_delta = (int32_t)(acc / span);
    *rem = acc % span;

    if (px_delta != 0) {
        wg_sm_handle_mouse_abs_delta(&app->sm, is_y, px_delta, mono_ms, real_ms);
    }
}

static void read_evdev_device(wg_app_t *app, wg_evdev_dev_t *dev,
                              int64_t mono_ms, int64_t real_ms)
{
    struct input_event events[64];
    for (;;) {
        ssize_t nbytes = read(dev->fd, events, sizeof(events));
        if (nbytes < 0) {
            if (errno == EAGAIN || errno == EWOULDBLOCK) {
                sync_grabs_safely(app);
                return;
            }
            if (errno == EINTR) {
                continue;
            }
            /* Device unplugged (ENODEV) or unreadable */
            bool was_mouse = dev->is_mouse;
            bool was_kbd = dev->is_keyboard;
            wg_evdev_remove_fd(&app->evdev, dev->fd);
            wg_sm_on_device_removed(&app->sm, was_mouse, was_kbd);
            sync_grabs_safely(app);
            return;
        }
        if (nbytes == 0) {
            sync_grabs_safely(app);
            return;
        }

        bool was_grabbed = dev->grabbed;
        bool was_connected = (app->ipc.client_fd >= 0);
        bool aborted_batch = false;
        bool abs_dirty = false;
        size_t count = (size_t)nbytes / sizeof(struct input_event);
        for (size_t i = 0; i < count; i++) {
            const struct input_event *e = &events[i];
            if (e->type == EV_ABS) {
                if (dev->is_mouse && dev->is_abs_mouse && dev->grabbed) {
                    handle_abs_axis_event(app, dev, e->code, e->value,
                                          mono_ms, real_ms, &abs_dirty);
                }
            } else if (e->type == EV_REL) {
                if (dev->is_mouse && dev->grabbed) {
                    wg_sm_handle_mouse_event(&app->sm, e->type, e->code, e->value,
                                             mono_ms, real_ms);
                    /* Virtual mouse advertises REL_*_HI_RES; libinput ignores legacy
                     * REL_WHEEL/REL_HWHEEL without HI_RES (120 units per detent).
                     * Synthesize HI_RES for legacy-only devices (e.g. VMware VMMouse). */
#ifdef REL_WHEEL_HI_RES
                    if (e->code == REL_WHEEL && !dev->has_wheel_hi_res && e->value != 0) {
                        wg_sm_handle_mouse_event(&app->sm, EV_REL, REL_WHEEL_HI_RES,
                                                 e->value * 120, mono_ms, real_ms);
                    }
#endif
#ifdef REL_HWHEEL_HI_RES
                    if (e->code == REL_HWHEEL && !dev->has_hwheel_hi_res && e->value != 0) {
                        wg_sm_handle_mouse_event(&app->sm, EV_REL, REL_HWHEEL_HI_RES,
                                                 e->value * 120, mono_ms, real_ms);
                    }
#endif
                }
            } else if (e->type == EV_KEY) {
                if (e->code >= BTN_MOUSE && e->code < BTN_MOUSE + 16) {
                    if (dev->is_mouse && dev->grabbed) {
                        if (abs_dirty) {
                            wg_uinput_abs_mouse_syn(&app->uinput);
                            abs_dirty = false;
                        }
                        if (dev->is_abs_mouse && e->value == 1) {
                            dev->abs_rem_x = 0;
                            dev->abs_rem_y = 0;
                        }
                        wg_sm_handle_mouse_event(&app->sm, e->type, e->code, e->value,
                                                 mono_ms, real_ms);
                    }
                } else if (dev->is_keyboard && e->code > 0 && e->code < KEY_MAX) {
                    wg_sm_handle_kbd_event(&app->sm, e->code, e->value,
                                           dev->grabbed, mono_ms, real_ms);
                }
            } else if (e->type == EV_SYN && e->code == SYN_REPORT) {
                if (dev->is_mouse && dev->grabbed) {
                    if (abs_dirty) {
                        wg_uinput_abs_mouse_syn(&app->uinput);
                        abs_dirty = false;
                    }
                    wg_sm_handle_mouse_event(&app->sm, e->type, e->code, e->value,
                                             mono_ms, real_ms);
                }
            }

            /* Stop immediately if client disconnected or device became ungrabbed mid-batch
             * so remaining buffered events are never duplicated to uinput. */
            if ((was_grabbed && !dev->grabbed) ||
                (was_connected && app->ipc.client_fd < 0)) {
                aborted_batch = true;
                break;
            }
        }
        if (abs_dirty && dev->grabbed) {
            wg_uinput_abs_mouse_syn(&app->uinput);
        }
        if (aborted_batch) {
            sync_grabs_safely(app);
            return;
        }
    }
}

/* ---------------- Timeout Helper ---------------- */

static int compute_epoll_timeout_ms(const wg_app_t *app, int64_t now_ms)
{
    int64_t best = -1;
    int64_t candidates[3];
    candidates[0] = wg_sm_next_timeout_ms(&app->sm, now_ms);
    candidates[1] = wg_ipc_watchdog_remaining_ms(&app->ipc, now_ms);
    candidates[2] = wg_uinput_next_inject_timeout_ms(&app->uinput, now_ms);

    for (size_t i = 0; i < 3; i++) {
        if (candidates[i] >= 0 && (best < 0 || candidates[i] < best)) {
            best = candidates[i];
        }
    }
    if (best > 60000) {
        best = 60000;
    }
    return (int)best;
}

static void print_usage(const char *prog)
{
    fprintf(stderr,
            "Usage: %s [-s SOCKET_PATH] [-v] [--version]\n"
            "  -s, --socket PATH   Unix socket path (default: %s or $WGESTURES_INPUTD_SOCKET)\n"
            "  -v, --verbose       Enable verbose logging\n"
            "  --version           Print version and exit\n",
            prog, WG_IPC_DEFAULT_SOCK_PATH);
}

int main(int argc, char **argv)
{
    const char *sock_path = getenv("WGESTURES_INPUTD_SOCKET");
    bool verbose = false;

    for (int i = 1; i < argc; i++) {
        if (strcmp(argv[i], "--version") == 0) {
            printf("wgestures-inputd %s\n", WG_INPUTD_VERSION);
            return 0;
        } else if (strcmp(argv[i], "-v") == 0 || strcmp(argv[i], "--verbose") == 0) {
            verbose = true;
        } else if ((strcmp(argv[i], "-s") == 0 || strcmp(argv[i], "--socket") == 0) &&
                   i + 1 < argc) {
            sock_path = argv[++i];
        } else if (strcmp(argv[i], "-h") == 0 || strcmp(argv[i], "--help") == 0) {
            print_usage(argv[0]);
            return 0;
        } else {
            print_usage(argv[0]);
            return 2;
        }
    }

    if (!sock_path || sock_path[0] == '\0') {
        sock_path = WG_IPC_DEFAULT_SOCK_PATH;
    }

    /* Ignore SIGPIPE so abrupt client closure never terminates inputd */
    signal(SIGPIPE, SIG_IGN);

    /* Route SIGTERM & SIGINT safely through signalfd inside epoll */
    sigset_t mask;
    sigemptyset(&mask);
    sigaddset(&mask, SIGTERM);
    sigaddset(&mask, SIGINT);
    if (sigprocmask(SIG_BLOCK, &mask, NULL) != 0) {
        perror("sigprocmask");
        return 1;
    }

    wg_app_t app;
    memset(&app, 0, sizeof(app));
    app.epoll_fd = -1;
    app.sig_fd = -1;
    app.verbose = verbose;
    app.running = true;

    app.sig_fd = signalfd(-1, &mask, SFD_NONBLOCK | SFD_CLOEXEC);
    if (app.sig_fd < 0) {
        perror("signalfd");
        return 1;
    }

    app.epoll_fd = epoll_create1(EPOLL_CLOEXEC);
    if (app.epoll_fd < 0) {
        perror("epoll_create1");
        close(app.sig_fd);
        return 1;
    }

    {
        struct epoll_event ev;
        memset(&ev, 0, sizeof(ev));
        ev.events = EPOLLIN;
        ev.data.fd = app.sig_fd;
        if (epoll_ctl(app.epoll_fd, EPOLL_CTL_ADD, app.sig_fd, &ev) != 0) {
            perror("epoll_ctl(signalfd)");
            close(app.epoll_fd);
            close(app.sig_fd);
            return 1;
        }
    }

    if (wg_uinput_init(&app.uinput) != 0) {
        fprintf(stderr, "wgestures-inputd: failed to initialize /dev/uinput devices\n");
        close(app.epoll_fd);
        close(app.sig_fd);
        return 1;
    }

    if (wg_ipc_init(&app.ipc, sock_path, NULL, NULL) != 0) {
        fprintf(stderr, "wgestures-inputd: failed to create socket %s: %s\n",
                sock_path, strerror(errno));
        wg_uinput_destroy(&app.uinput);
        close(app.epoll_fd);
        close(app.sig_fd);
        return 1;
    }

    {
        struct epoll_event ev;
        memset(&ev, 0, sizeof(ev));
        ev.events = EPOLLIN;
        ev.data.fd = app.ipc.listen_fd;
        if (epoll_ctl(app.epoll_fd, EPOLL_CTL_ADD, app.ipc.listen_fd, &ev) != 0) {
            perror("epoll_ctl(listen_fd)");
            wg_ipc_destroy(&app.ipc);
            wg_uinput_destroy(&app.uinput);
            close(app.epoll_fd);
            close(app.sig_fd);
            return 1;
        }
    }

    wg_sm_callbacks_t sm_cb = {
        .emit_mouse_key = sm_cb_mouse_key,
        .emit_mouse_rel = sm_cb_mouse_rel,
        .emit_mouse_syn = sm_cb_mouse_syn,
        .emit_kbd_key = sm_cb_kbd_key,
        .send_event = sm_cb_send_event
    };
    wg_sm_init(&app.sm, &sm_cb, &app);

    wg_evdev_init(&app.evdev, app.epoll_fd, verbose);
    wg_evdev_scan_all(&app.evdev);
    ensure_abs_uinput_for_devices(&app);

    fprintf(stderr, "wgestures-inputd %s listening on %s (%zu input devices)\n",
            WG_INPUTD_VERSION, app.ipc.sock_path, app.evdev.count);

    struct epoll_event events[MAX_EPOLL_EVENTS];
    while (app.running) {
        int64_t mono = now_mono_ms();
        int timeout_ms = compute_epoll_timeout_ms(&app, mono);

        int nfds = epoll_wait(app.epoll_fd, events, MAX_EPOLL_EVENTS, timeout_ms);
        if (nfds < 0) {
            if (errno == EINTR) {
                continue;
            }
            perror("epoll_wait");
            break;
        }

        mono = now_mono_ms();
        int64_t real = now_real_ms();

        /* 1. Process epoll-ready descriptors */
        for (int i = 0; i < nfds; i++) {
            int fd = events[i].data.fd;
            uint32_t evmask = events[i].events;

            if (fd == app.sig_fd) {
                struct signalfd_siginfo si;
                while (read(app.sig_fd, &si, sizeof(si)) > 0) {
                    fprintf(stderr, "wgestures-inputd: received signal %u, shutting down cleanly\n",
                            si.ssi_signo);
                    app.running = false;
                }
                break;
            }

            if (fd == app.evdev.inotify_fd) {
                bool removed_mouse = false;
                bool removed_kbd = false;
                wg_evdev_handle_inotify(&app.evdev, &removed_mouse, &removed_kbd);
                if (removed_mouse || removed_kbd) {
                    wg_sm_on_device_removed(&app.sm, removed_mouse, removed_kbd);
                    sync_grabs_safely(&app);
                }
                ensure_abs_uinput_for_devices(&app);
                continue;
            }

            if (fd == app.ipc.listen_fd) {
                bool replaced = false;
                int acc = wg_ipc_accept(&app.ipc, mono, &replaced);
                if (acc > 0) {
                    if (replaced) {
                        /* Old fd was already closed by wg_ipc_accept (kernel removes it from epoll) */
                        wg_sm_on_disconnect(&app.sm);
                        wg_uinput_release_all_injected(&app.uinput);
                        sync_grabs_safely(&app);
                    }
                    struct epoll_event cev;
                    memset(&cev, 0, sizeof(cev));
                    cev.events = EPOLLIN;
                    cev.data.fd = app.ipc.client_fd;
                    if (epoll_ctl(app.epoll_fd, EPOLL_CTL_ADD, app.ipc.client_fd, &cev) != 0) {
                        drop_client_safely(&app, "epoll add failed");
                    } else {
                        fprintf(stderr, "wgestures-inputd: accepted authorized daemon uid=%u pid=%d\n",
                                (unsigned int)app.ipc.client_uid, (int)app.ipc.client_pid);
                    }
                }
                continue;
            }

            if (fd == app.ipc.client_fd) {
                if ((evmask & (EPOLLERR | EPOLLHUP)) != 0u) {
                    drop_client_safely(&app, "peer hangup");
                    continue;
                }
                if ((evmask & EPOLLIN) != 0u) {
                    if (wg_ipc_read_client(&app.ipc, mono, handle_ipc_line, &app) != 0) {
                        drop_client_safely(&app, "peer closed or protocol error");
                        continue;
                    }
                }
                if (app.ipc.client_fd >= 0 && (evmask & EPOLLOUT) != 0u) {
                    if (wg_ipc_flush(&app.ipc) != 0) {
                        drop_client_safely(&app, "tx flush error");
                        continue;
                    }
                    update_client_epoll(&app);
                }
                continue;
            }

            wg_evdev_dev_t *dev = wg_evdev_find_by_fd(&app.evdev, fd);
            if (dev) {
                if ((evmask & (EPOLLERR | EPOLLHUP)) != 0u) {
                    bool was_mouse = dev->is_mouse;
                    bool was_kbd = dev->is_keyboard;
                    wg_evdev_remove_fd(&app.evdev, fd);
                    wg_sm_on_device_removed(&app.sm, was_mouse, was_kbd);
                    sync_grabs_safely(&app);
                } else if ((evmask & EPOLLIN) != 0u) {
                    read_evdev_device(&app, dev, mono, real);
                }
            }
        }

        if (!app.running) {
            break;
        }

        /* 2. Watchdog anti-lockout check (500ms without daemon message -> full passthrough) */
        if (app.ipc.client_fd >= 0 && wg_ipc_watchdog_remaining_ms(&app.ipc, mono) == 0) {
            drop_client_safely(&app, "500ms watchdog timeout");
        }

        /* 3. State-machine stay timeouts & non-blocking key injection queue */
        wg_sm_tick(&app.sm, mono, real);
        wg_uinput_pump_inject(&app.uinput, mono);
        sync_grabs_safely(&app);
    }

    /* Clean shutdown: release all virtual keys/buttons, ungrab all devices, remove socket */
    wg_sm_on_disconnect(&app.sm);
    wg_uinput_release_all_injected(&app.uinput);
    wg_evdev_destroy(&app.evdev);
    wg_ipc_destroy(&app.ipc);
    wg_uinput_destroy(&app.uinput);
    close(app.epoll_fd);
    close(app.sig_fd);

    fprintf(stderr, "wgestures-inputd: exited cleanly\n");
    return 0;
}
