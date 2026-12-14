#include "evdev_mgr.h"
#include "uinput_dev.h"

#include <ctype.h>
#include <dirent.h>
#include <errno.h>
#include <fcntl.h>
#include <stdalign.h>
#include <stdio.h>
#include <string.h>
#include <sys/epoll.h>
#include <sys/inotify.h>
#include <sys/ioctl.h>
#include <unistd.h>

static bool test_bit(const uint8_t *bits, unsigned int bit)
{
    if (!bits) {
        return false;
    }
    return (bits[bit >> 3] & (uint8_t)(1u << (bit & 7u))) != 0u;
}

static bool is_event_filename(const char *name)
{
    if (!name || strncmp(name, "event", 5) != 0 || !isdigit((unsigned char)name[5])) {
        return false;
    }
    for (const char *p = name + 5; *p != '\0'; p++) {
        if (!isdigit((unsigned char)*p)) {
            return false;
        }
    }
    return true;
}

void wg_evdev_classify_caps_ex(const char *name,
                               const uint8_t *evbit,
                               const uint8_t *keybit,
                               const uint8_t *relbit,
                               const uint8_t *absbit,
                               const uint8_t *propbit,
                               bool *out_is_mouse,
                               bool *out_is_abs_mouse,
                               bool *out_is_kbd,
                               bool *out_has_x1,
                               bool *out_has_x2)
{
    bool is_mouse = false;
    bool is_abs_mouse = false;
    bool is_kbd = false;
    bool has_x1 = false;
    bool has_x2 = false;

    /* Strictly exclude our own virtual uinput devices to prevent feedback loops */
    if (name && strstr(name, WG_UINPUT_NAME_PREFIX) != NULL) {
        goto done;
    }

    bool has_ev_key = test_bit(evbit, EV_KEY);
    bool has_ev_rel = test_bit(evbit, EV_REL);
    bool has_ev_abs = test_bit(evbit, EV_ABS);

    /* Exclude touchpads, touchscreens & pens so GNOME touchpad/touch gestures stay intact */
    bool is_touchpad =
        (has_ev_key && (test_bit(keybit, BTN_TOOL_FINGER) ||
                        test_bit(keybit, BTN_TOUCH) ||
                        test_bit(keybit, BTN_TOOL_PEN))) ||
        (has_ev_abs && (test_bit(absbit, ABS_MT_POSITION_X) || test_bit(absbit, ABS_MT_SLOT))) ||
        test_bit(propbit, INPUT_PROP_BUTTONPAD) ||
        test_bit(propbit, INPUT_PROP_SEMI_MT) ||
        test_bit(propbit, INPUT_PROP_DIRECT);

    if (has_ev_rel &&
        test_bit(relbit, REL_X) &&
        test_bit(relbit, REL_Y) &&
        has_ev_key &&
        test_bit(keybit, BTN_RIGHT) &&
        !is_touchpad) {
        is_mouse = true;
        has_x1 = test_bit(keybit, BTN_SIDE);
        has_x2 = test_bit(keybit, BTN_EXTRA);
    } else if (has_ev_abs &&
               test_bit(absbit, ABS_X) &&
               test_bit(absbit, ABS_Y) &&
               has_ev_key &&
               test_bit(keybit, BTN_RIGHT) &&
               !is_touchpad) {
        /* Seamless absolute pointers (VMware VMMouse, QEMU/KVM USB Tablet, VirtualBox) */
        is_mouse = true;
        is_abs_mouse = true;
        has_x1 = test_bit(keybit, BTN_SIDE);
        has_x2 = test_bit(keybit, BTN_EXTRA);
    }

    if (has_ev_key &&
        test_bit(keybit, KEY_A) &&
        test_bit(keybit, KEY_Z) &&
        test_bit(keybit, KEY_ENTER)) {
        is_kbd = true;
    }

done:
    if (out_is_mouse) {
        *out_is_mouse = is_mouse;
    }
    if (out_is_abs_mouse) {
        *out_is_abs_mouse = is_abs_mouse;
    }
    if (out_is_kbd) {
        *out_is_kbd = is_kbd;
    }
    if (out_has_x1) {
        *out_has_x1 = has_x1;
    }
    if (out_has_x2) {
        *out_has_x2 = has_x2;
    }
}

void wg_evdev_classify_caps(const char *name,
                            const uint8_t *evbit,
                            const uint8_t *keybit,
                            const uint8_t *relbit,
                            const uint8_t *absbit,
                            const uint8_t *propbit,
                            bool *out_is_mouse,
                            bool *out_is_kbd,
                            bool *out_has_x1,
                            bool *out_has_x2)
{
    wg_evdev_classify_caps_ex(name, evbit, keybit, relbit, absbit, propbit,
                              out_is_mouse, NULL, out_is_kbd, out_has_x1, out_has_x2);
}

static bool has_device_path(const wg_evdev_mgr_t *mgr, const char *path)
{
    for (size_t i = 0; i < mgr->count; i++) {
        if (strcmp(mgr->devices[i].path, path) == 0) {
            return true;
        }
    }
    return false;
}

static bool device_has_pressed_keys(int fd)
{
    uint8_t keystate[WG_BITS_BYTES(KEY_MAX)];
    uint8_t keybit[WG_BITS_BYTES(KEY_MAX)];
    memset(keystate, 0, sizeof(keystate));
    memset(keybit, 0, sizeof(keybit));

    if (ioctl(fd, EVIOCGKEY(sizeof(keystate)), keystate) < 0) {
        return false;
    }
    bool have_keybit = (ioctl(fd, EVIOCGBIT(EV_KEY, sizeof(keybit)), keybit) >= 0);
    for (size_t i = 0; i < sizeof(keystate); i++) {
        uint8_t active = have_keybit ? (uint8_t)(keystate[i] & keybit[i]) : keystate[i];
        if (active != 0u) {
            return true;
        }
    }
    return false;
}

static void apply_device_grab(wg_evdev_mgr_t *mgr, wg_evdev_dev_t *dev)
{
    bool want = (dev->is_mouse && mgr->want_mouse_grab) ||
                (dev->is_keyboard && mgr->want_kbd_grab);
    if (want == dev->grabbed) {
        return;
    }
    if (want && device_has_pressed_keys(dev->fd)) {
        if (mgr->verbose) {
            fprintf(stderr,
                    "wgestures-inputd: deferring EVIOCGRAB on %s (%s) while keys/buttons are held\n",
                    dev->path, dev->name);
        }
        return;
    }
    int arg = want ? 1 : 0;
    if (ioctl(dev->fd, EVIOCGRAB, arg) == 0) {
        dev->grabbed = want;
        if (mgr->verbose) {
            fprintf(stderr, "wgestures-inputd: %s %s (%s)\n",
                    want ? "grabbed" : "ungrabbed", dev->path, dev->name);
        }
    } else if (!want) {
        dev->grabbed = false;
    } else {
        fprintf(stderr, "wgestures-inputd: EVIOCGRAB(1) failed on %s (%s): %s\n",
                dev->path, dev->name, strerror(errno));
    }
}

static void try_open_device(wg_evdev_mgr_t *mgr, const char *path)
{
    if (!mgr || !path || mgr->count >= WG_EVDEV_MAX_DEVICES) {
        return;
    }
    if (has_device_path(mgr, path)) {
        return;
    }

    int fd = open(path, O_RDONLY | O_NONBLOCK | O_CLOEXEC);
    if (fd < 0) {
        return;
    }

    char name[128];
    memset(name, 0, sizeof(name));
    if (ioctl(fd, EVIOCGNAME(sizeof(name) - 1), name) < 0) {
        snprintf(name, sizeof(name), "Unknown Input Device");
    }

    uint8_t evbit[WG_BITS_BYTES(EV_MAX)];
    uint8_t keybit[WG_BITS_BYTES(KEY_MAX)];
    uint8_t relbit[WG_BITS_BYTES(REL_MAX)];
    uint8_t absbit[WG_BITS_BYTES(ABS_MAX)];
    uint8_t propbit[WG_BITS_BYTES(INPUT_PROP_MAX)];
    memset(evbit, 0, sizeof(evbit));
    memset(keybit, 0, sizeof(keybit));
    memset(relbit, 0, sizeof(relbit));
    memset(absbit, 0, sizeof(absbit));
    memset(propbit, 0, sizeof(propbit));

    if (ioctl(fd, EVIOCGBIT(0, sizeof(evbit)), evbit) < 0) {
        close(fd);
        return;
    }
    (void)ioctl(fd, EVIOCGBIT(EV_KEY, sizeof(keybit)), keybit);
    (void)ioctl(fd, EVIOCGBIT(EV_REL, sizeof(relbit)), relbit);
    (void)ioctl(fd, EVIOCGBIT(EV_ABS, sizeof(absbit)), absbit);
    (void)ioctl(fd, EVIOCGPROP(sizeof(propbit)), propbit);

    bool is_mouse = false;
    bool is_abs_mouse = false;
    bool is_kbd = false;
    bool has_x1 = false;
    bool has_x2 = false;
    wg_evdev_classify_caps_ex(name, evbit, keybit, relbit, absbit, propbit,
                              &is_mouse, &is_abs_mouse, &is_kbd, &has_x1, &has_x2);

    if (!is_mouse && !is_kbd) {
        close(fd);
        return;
    }

    if (mgr->epoll_fd >= 0) {
        struct epoll_event ev;
        memset(&ev, 0, sizeof(ev));
        ev.events = EPOLLIN;
        ev.data.fd = fd;
        if (epoll_ctl(mgr->epoll_fd, EPOLL_CTL_ADD, fd, &ev) != 0) {
            close(fd);
            return;
        }
    }

    wg_evdev_dev_t *d = &mgr->devices[mgr->count++];
    memset(d, 0, sizeof(*d));
    d->fd = fd;
    snprintf(d->path, sizeof(d->path), "%s", path);
    snprintf(d->name, sizeof(d->name), "%s", name);
    d->is_mouse = is_mouse;
    d->is_abs_mouse = is_abs_mouse;
    d->is_keyboard = is_kbd;
    d->has_x1 = has_x1;
    d->has_x2 = has_x2;
#ifdef REL_WHEEL_HI_RES
    d->has_wheel_hi_res = test_bit(relbit, REL_WHEEL_HI_RES);
#else
    d->has_wheel_hi_res = false;
#endif
#ifdef REL_HWHEEL_HI_RES
    d->has_hwheel_hi_res = test_bit(relbit, REL_HWHEEL_HI_RES);
#else
    d->has_hwheel_hi_res = false;
#endif
    d->grabbed = false;
    d->abs_x_min = 0;
    d->abs_x_max = 65535;
    d->abs_y_min = 0;
    d->abs_y_max = 65535;

    if (is_abs_mouse) {
        struct input_absinfo ai;
        memset(&ai, 0, sizeof(ai));
        if (ioctl(fd, EVIOCGABS(ABS_X), &ai) == 0 && ai.maximum > ai.minimum) {
            d->abs_x_min = ai.minimum;
            d->abs_x_max = ai.maximum;
            d->last_abs_x = ai.value;
            d->has_last_abs_x = true;
        }
        memset(&ai, 0, sizeof(ai));
        if (ioctl(fd, EVIOCGABS(ABS_Y), &ai) == 0 && ai.maximum > ai.minimum) {
            d->abs_y_min = ai.minimum;
            d->abs_y_max = ai.maximum;
            d->last_abs_y = ai.value;
            d->has_last_abs_y = true;
        }
    }

    fprintf(stderr, "wgestures-inputd: opened %s \"%s\" (mouse=%d abs=%d kbd=%d x1=%d x2=%d)\n",
            d->path, d->name, d->is_mouse ? 1 : 0, d->is_abs_mouse ? 1 : 0,
            d->is_keyboard ? 1 : 0, d->has_x1 ? 1 : 0, d->has_x2 ? 1 : 0);

    apply_device_grab(mgr, d);
}

static void remove_device_at(wg_evdev_mgr_t *mgr, size_t idx)
{
    if (idx >= mgr->count) {
        return;
    }
    wg_evdev_dev_t *d = &mgr->devices[idx];
    if (d->grabbed) {
        (void)ioctl(d->fd, EVIOCGRAB, 0);
        d->grabbed = false;
    }
    if (mgr->epoll_fd >= 0) {
        (void)epoll_ctl(mgr->epoll_fd, EPOLL_CTL_DEL, d->fd, NULL);
    }
    fprintf(stderr, "wgestures-inputd: closed %s \"%s\"\n", d->path, d->name);
    close(d->fd);

    if (idx + 1 < mgr->count) {
        mgr->devices[idx] = mgr->devices[mgr->count - 1];
    }
    mgr->count--;
}

int wg_evdev_init(wg_evdev_mgr_t *mgr, int epoll_fd, bool verbose)
{
    if (!mgr) {
        return -1;
    }
    memset(mgr, 0, sizeof(*mgr));
    mgr->inotify_fd = -1;
    mgr->inotify_wd = -1;
    mgr->epoll_fd = epoll_fd;
    mgr->verbose = verbose;

    mgr->inotify_fd = inotify_init1(IN_NONBLOCK | IN_CLOEXEC);
    if (mgr->inotify_fd >= 0) {
        mgr->inotify_wd = inotify_add_watch(mgr->inotify_fd,
                                            WG_EVDEV_INPUT_DIR,
                                            IN_CREATE | IN_ATTRIB | IN_DELETE);
        if (mgr->inotify_wd < 0) {
            fprintf(stderr, "wgestures-inputd: inotify_add_watch(%s) failed: %s\n",
                    WG_EVDEV_INPUT_DIR, strerror(errno));
            close(mgr->inotify_fd);
            mgr->inotify_fd = -1;
        } else if (epoll_fd >= 0) {
            struct epoll_event ev;
            memset(&ev, 0, sizeof(ev));
            ev.events = EPOLLIN;
            ev.data.fd = mgr->inotify_fd;
            if (epoll_ctl(epoll_fd, EPOLL_CTL_ADD, mgr->inotify_fd, &ev) != 0) {
                close(mgr->inotify_fd);
                mgr->inotify_fd = -1;
                mgr->inotify_wd = -1;
            }
        }
    }
    return 0;
}

void wg_evdev_destroy(wg_evdev_mgr_t *mgr)
{
    if (!mgr) {
        return;
    }
    while (mgr->count > 0) {
        remove_device_at(mgr, mgr->count - 1);
    }
    if (mgr->inotify_fd >= 0) {
        if (mgr->epoll_fd >= 0) {
            (void)epoll_ctl(mgr->epoll_fd, EPOLL_CTL_DEL, mgr->inotify_fd, NULL);
        }
        close(mgr->inotify_fd);
        mgr->inotify_fd = -1;
        mgr->inotify_wd = -1;
    }
}

void wg_evdev_scan_all(wg_evdev_mgr_t *mgr)
{
    if (!mgr) {
        return;
    }
    DIR *dir = opendir(WG_EVDEV_INPUT_DIR);
    if (!dir) {
        fprintf(stderr, "wgestures-inputd: opendir(%s) failed: %s\n",
                WG_EVDEV_INPUT_DIR, strerror(errno));
        return;
    }

    struct dirent *ent;
    while ((ent = readdir(dir)) != NULL) {
        if (!is_event_filename(ent->d_name)) {
            continue;
        }
        char full_path[128];
        int n = snprintf(full_path, sizeof(full_path), "%s/%s", WG_EVDEV_INPUT_DIR, ent->d_name);
        if (n > 0 && (size_t)n < sizeof(full_path)) {
            try_open_device(mgr, full_path);
        }
    }
    closedir(dir);
}

void wg_evdev_handle_inotify(wg_evdev_mgr_t *mgr,
                             bool *out_removed_mouse,
                             bool *out_removed_kbd)
{
    if (out_removed_mouse) {
        *out_removed_mouse = false;
    }
    if (out_removed_kbd) {
        *out_removed_kbd = false;
    }
    if (!mgr || mgr->inotify_fd < 0) {
        return;
    }
    alignas(struct inotify_event) char buf[4096];
    for (;;) {
        ssize_t len = read(mgr->inotify_fd, buf, sizeof(buf));
        if (len < 0) {
            if (errno == EAGAIN || errno == EWOULDBLOCK) {
                return;
            }
            if (errno == EINTR) {
                continue;
            }
            return;
        }
        if (len == 0) {
            return;
        }

        const char *ptr = buf;
        const char *end = buf + len;
        while (ptr <= end &&
               (size_t)(end - ptr) >= sizeof(struct inotify_event)) {
            const struct inotify_event *ie = (const struct inotify_event *)(const void *)ptr;
            const char *payload = ptr + sizeof(struct inotify_event);
            if (ie->len > (size_t)(end - payload)) {
                break;
            }
            if (ie->len > 0 &&
                memchr(ie->name, '\0', ie->len) != NULL &&
                is_event_filename(ie->name)) {
                char full_path[128];
                int n = snprintf(full_path, sizeof(full_path), "%s/%s",
                                 WG_EVDEV_INPUT_DIR, ie->name);
                if (n > 0 && (size_t)n < sizeof(full_path)) {
                    if ((ie->mask & (IN_CREATE | IN_ATTRIB)) != 0u) {
                        try_open_device(mgr, full_path);
                    } else if ((ie->mask & IN_DELETE) != 0u) {
                        for (size_t i = 0; i < mgr->count; i++) {
                            if (strcmp(mgr->devices[i].path, full_path) == 0) {
                                bool was_mouse = mgr->devices[i].is_mouse;
                                bool was_kbd = mgr->devices[i].is_keyboard;
                                remove_device_at(mgr, i);
                                if (was_mouse && out_removed_mouse) {
                                    *out_removed_mouse = true;
                                }
                                if (was_kbd && out_removed_kbd) {
                                    *out_removed_kbd = true;
                                }
                                break;
                            }
                        }
                    }
                }
            }
            ptr = payload + ie->len;
        }
    }
}

void wg_evdev_sync_grabs(wg_evdev_mgr_t *mgr, bool want_mouse_grab, bool want_kbd_grab)
{
    if (!mgr) {
        return;
    }
    mgr->want_mouse_grab = want_mouse_grab;
    mgr->want_kbd_grab = want_kbd_grab;
    for (size_t i = 0; i < mgr->count; i++) {
        apply_device_grab(mgr, &mgr->devices[i]);
    }
}

wg_evdev_dev_t *wg_evdev_find_by_fd(wg_evdev_mgr_t *mgr, int fd)
{
    if (!mgr || fd < 0) {
        return NULL;
    }
    for (size_t i = 0; i < mgr->count; i++) {
        if (mgr->devices[i].fd == fd) {
            return &mgr->devices[i];
        }
    }
    return NULL;
}

void wg_evdev_remove_fd(wg_evdev_mgr_t *mgr, int fd)
{
    if (!mgr || fd < 0) {
        return;
    }
    for (size_t i = 0; i < mgr->count; i++) {
        if (mgr->devices[i].fd == fd) {
            remove_device_at(mgr, i);
            return;
        }
    }
}

size_t wg_evdev_get_mouse_descs(const wg_evdev_mgr_t *mgr,
                                wg_device_desc_t *out_descs,
                                size_t max_descs)
{
    if (!mgr || !out_descs || max_descs == 0) {
        return 0;
    }
    size_t n = 0;
    for (size_t i = 0; i < mgr->count && n < max_descs; i++) {
        if (!mgr->devices[i].is_mouse) {
            continue;
        }
        memset(&out_descs[n], 0, sizeof(out_descs[n]));
        snprintf(out_descs[n].path, sizeof(out_descs[n].path), "%s", mgr->devices[i].path);
        snprintf(out_descs[n].name, sizeof(out_descs[n].name), "%s", mgr->devices[i].name);
        out_descs[n].has_x1 = mgr->devices[i].has_x1;
        out_descs[n].has_x2 = mgr->devices[i].has_x2;
        n++;
    }
    return n;
}
