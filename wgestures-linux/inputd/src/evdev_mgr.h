#ifndef WG_EVDEV_MGR_H
#define WG_EVDEV_MGR_H

#include "protocol.h"

#include <linux/input.h>
#include <stdbool.h>
#include <stddef.h>
#include <stdint.h>

#define WG_EVDEV_MAX_DEVICES 64
#define WG_EVDEV_INPUT_DIR   "/dev/input"

#define WG_BITS_BYTES(nbits) (((nbits) + 7) / 8)

typedef struct {
    int fd;
    char path[128];
    char name[128];
    bool is_mouse;
    bool is_abs_mouse;
    bool is_keyboard;
    bool has_x1;
    bool has_x2;
    bool has_wheel_hi_res;
    bool has_hwheel_hi_res;
    bool grabbed;
    int32_t abs_x_min;
    int32_t abs_x_max;
    int32_t abs_y_min;
    int32_t abs_y_max;
    int32_t last_abs_x;
    int32_t last_abs_y;
    bool has_last_abs_x;
    bool has_last_abs_y;
    int64_t abs_rem_x;
    int64_t abs_rem_y;
} wg_evdev_dev_t;

typedef struct {
    wg_evdev_dev_t devices[WG_EVDEV_MAX_DEVICES];
    size_t count;
    int inotify_fd;
    int inotify_wd;
    int epoll_fd;
    bool want_mouse_grab;
    bool want_kbd_grab;
    bool verbose;
} wg_evdev_mgr_t;

/*
 * Pure capability classifier (unit-testable without real hardware/root).
 * - Excludes devices named "WGestures Virtual*" (anti-loopback).
 * - Excludes touchpads & touchscreens (BTN_TOOL_FINGER / BTN_TOUCH /
 *   ABS_MT_POSITION_X / ABS_MT_SLOT / INPUT_PROP_BUTTONPAD /
 *   INPUT_PROP_SEMI_MT / INPUT_PROP_DIRECT).
 * - Relative Mouse: EV_REL (REL_X & REL_Y) + EV_KEY (BTN_RIGHT) && !touchpad.
 * - Absolute Mouse (e.g. VMware VMMouse, QEMU/KVM USB Tablet, VirtualBox):
 *   EV_ABS (ABS_X & ABS_Y) + EV_KEY (BTN_RIGHT) && !touchpad.
 * - Keyboard: EV_KEY with KEY_A, KEY_Z, KEY_ENTER.
 */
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
                               bool *out_has_x2);

void wg_evdev_classify_caps(const char *name,
                            const uint8_t *evbit,
                            const uint8_t *keybit,
                            const uint8_t *relbit,
                            const uint8_t *absbit,
                            const uint8_t *propbit,
                            bool *out_is_mouse,
                            bool *out_is_kbd,
                            bool *out_has_x1,
                            bool *out_has_x2);

int wg_evdev_init(wg_evdev_mgr_t *mgr, int epoll_fd, bool verbose);
void wg_evdev_destroy(wg_evdev_mgr_t *mgr);

/* Initial scan of /dev/input/event* */
void wg_evdev_scan_all(wg_evdev_mgr_t *mgr);

/*
 * Process pending inotify hotplug events on /dev/input.
 * When non-NULL, out_removed_mouse / out_removed_kbd report whether a tracked
 * mouse or keyboard device was removed on IN_DELETE.
 */
void wg_evdev_handle_inotify(wg_evdev_mgr_t *mgr,
                             bool *out_removed_mouse,
                             bool *out_removed_kbd);

/* Apply desired mouse/keyboard EVIOCGRAB states across all registered devices */
void wg_evdev_sync_grabs(wg_evdev_mgr_t *mgr, bool want_mouse_grab, bool want_kbd_grab);

/* Lookup & removal by fd */
wg_evdev_dev_t *wg_evdev_find_by_fd(wg_evdev_mgr_t *mgr, int fd);
void wg_evdev_remove_fd(wg_evdev_mgr_t *mgr, int fd);

/* Populate hello_ack mouse device list */
size_t wg_evdev_get_mouse_descs(const wg_evdev_mgr_t *mgr,
                                wg_device_desc_t *out_descs,
                                size_t max_descs);

#endif /* WG_EVDEV_MGR_H */
