#include "protocol.h"

#include <ctype.h>
#include <errno.h>
#include <inttypes.h>
#include <limits.h>
#include <linux/input-event-codes.h>
#include <math.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>

/* ---------------- Config Defaults & Key Name Mapping ---------------- */

void wg_config_init_defaults(wg_config_t *cfg)
{
    if (!cfg) {
        return;
    }
    memset(cfg, 0, sizeof(*cfg));
    cfg->trigger_mask = WG_TRIG_MOUSE_ALL; /* 15 */
    cfg->enable_super_trigger = false;
    cfg->initial_valid_move = 5;
    cfg->initial_stay_timeout = true;
    cfg->initial_stay_timeout_ms = 200;
    cfg->stay_timeout = false;
    cfg->stay_timeout_ms = 500;
    cfg->perform_normal_on_timeout = false;
    cfg->left_handed = false;
    cfg->pause_hotkey_mods = WG_KMOD_CTRL | WG_KMOD_ALT | WG_KMOD_SHIFT;
    cfg->pause_hotkey_code = KEY_W;
}

static int str_eq_ci(const char *a, const char *b)
{
    while (*a && *b) {
        if (tolower((unsigned char)*a) != tolower((unsigned char)*b)) {
            return 0;
        }
        a++;
        b++;
    }
    return *a == '\0' && *b == '\0';
}

typedef struct {
    const char *name;
    uint16_t code;
} wg_key_map_entry_t;

static const wg_key_map_entry_t k_key_table[] = {
    {"a", KEY_A}, {"b", KEY_B}, {"c", KEY_C}, {"d", KEY_D}, {"e", KEY_E},
    {"f", KEY_F}, {"g", KEY_G}, {"h", KEY_H}, {"i", KEY_I}, {"j", KEY_J},
    {"k", KEY_K}, {"l", KEY_L}, {"m", KEY_M}, {"n", KEY_N}, {"o", KEY_O},
    {"p", KEY_P}, {"q", KEY_Q}, {"r", KEY_R}, {"s", KEY_S}, {"t", KEY_T},
    {"u", KEY_U}, {"v", KEY_V}, {"w", KEY_W}, {"x", KEY_X}, {"y", KEY_Y},
    {"z", KEY_Z},
    {"0", KEY_0}, {"1", KEY_1}, {"2", KEY_2}, {"3", KEY_3}, {"4", KEY_4},
    {"5", KEY_5}, {"6", KEY_6}, {"7", KEY_7}, {"8", KEY_8}, {"9", KEY_9},
    {"f1", KEY_F1}, {"f2", KEY_F2}, {"f3", KEY_F3}, {"f4", KEY_F4},
    {"f5", KEY_F5}, {"f6", KEY_F6}, {"f7", KEY_F7}, {"f8", KEY_F8},
    {"f9", KEY_F9}, {"f10", KEY_F10}, {"f11", KEY_F11}, {"f12", KEY_F12},
    {"esc", KEY_ESC}, {"escape", KEY_ESC},
    {"tab", KEY_TAB},
    {"enter", KEY_ENTER}, {"return", KEY_ENTER},
    {"space", KEY_SPACE},
    {"backspace", KEY_BACKSPACE},
    {"delete", KEY_DELETE}, {"del", KEY_DELETE},
    {"insert", KEY_INSERT}, {"ins", KEY_INSERT},
    {"home", KEY_HOME}, {"end", KEY_END},
    {"pageup", KEY_PAGEUP}, {"pgup", KEY_PAGEUP}, {"page_up", KEY_PAGEUP},
    {"pagedown", KEY_PAGEDOWN}, {"pgdn", KEY_PAGEDOWN}, {"page_down", KEY_PAGEDOWN},
    {"up", KEY_UP}, {"down", KEY_DOWN}, {"left", KEY_LEFT}, {"right", KEY_RIGHT},
    {"pause", KEY_PAUSE}, {"scrolllock", KEY_SCROLLLOCK}, {"print", KEY_SYSRQ},
    {"minus", KEY_MINUS}, {"-", KEY_MINUS},
    {"equal", KEY_EQUAL}, {"=", KEY_EQUAL},
    {"leftbrace", KEY_LEFTBRACE}, {"[", KEY_LEFTBRACE},
    {"rightbrace", KEY_RIGHTBRACE}, {"]", KEY_RIGHTBRACE},
    {"semicolon", KEY_SEMICOLON}, {";", KEY_SEMICOLON},
    {"apostrophe", KEY_APOSTROPHE}, {"'", KEY_APOSTROPHE},
    {"grave", KEY_GRAVE}, {"`", KEY_GRAVE},
    {"backslash", KEY_BACKSLASH}, {"\\", KEY_BACKSLASH},
    {"comma", KEY_COMMA}, {",", KEY_COMMA},
    {"dot", KEY_DOT}, {"period", KEY_DOT}, {".", KEY_DOT},
    {"slash", KEY_SLASH}, {"/", KEY_SLASH},
    {"capslock", KEY_CAPSLOCK}
};

uint16_t wg_key_name_to_evdev(const char *name)
{
    if (!name || name[0] == '\0') {
        return 0;
    }
    for (size_t i = 0; i < sizeof(k_key_table) / sizeof(k_key_table[0]); i++) {
        if (str_eq_ci(name, k_key_table[i].name)) {
            return k_key_table[i].code;
        }
    }
    return 0;
}

static uint32_t parse_kmod_name(const char *name)
{
    if (!name) {
        return 0;
    }
    if (str_eq_ci(name, "ctrl") || str_eq_ci(name, "control")) {
        return WG_KMOD_CTRL;
    }
    if (str_eq_ci(name, "alt")) {
        return WG_KMOD_ALT;
    }
    if (str_eq_ci(name, "shift")) {
        return WG_KMOD_SHIFT;
    }
    if (str_eq_ci(name, "super") || str_eq_ci(name, "meta") || str_eq_ci(name, "win")) {
        return WG_KMOD_SUPER;
    }
    return 0;
}

wg_state_reason_t wg_parse_state_reason(const char *str)
{
    if (!str) {
        return WG_REASON_OK;
    }
    if (strcmp(str, "paused") == 0) {
        return WG_REASON_PAUSED;
    }
    if (strcmp(str, "blacklisted") == 0) {
        return WG_REASON_BLACKLISTED;
    }
    if (strcmp(str, "fullscreen") == 0) {
        return WG_REASON_FULLSCREEN;
    }
    if (strcmp(str, "locked") == 0) {
        return WG_REASON_LOCKED;
    }
    if (strcmp(str, "capture_ui") == 0) {
        return WG_REASON_CAPTURE_UI;
    }
    return WG_REASON_OK;
}

static int32_t clamp_i32(int64_t val, int32_t lo, int32_t hi)
{
    if (val < lo) {
        return lo;
    }
    if (val > hi) {
        return hi;
    }
    return (int32_t)val;
}

/* ---------------- Lightweight Strict Recursive-Descent JSON Reader ---------------- */

typedef struct {
    const char *p;
    int depth;
} json_cur_t;

#define JSON_MAX_DEPTH 16

static void json_skip_ws(json_cur_t *c)
{
    while (*c->p == ' ' || *c->p == '\t' || *c->p == '\r' || *c->p == '\n') {
        c->p++;
    }
}

static int json_expect(json_cur_t *c, char ch)
{
    json_skip_ws(c);
    if (*c->p != ch) {
        return -1;
    }
    c->p++;
    return 0;
}

static int hex_val(char ch)
{
    if (ch >= '0' && ch <= '9') {
        return ch - '0';
    }
    if (ch >= 'a' && ch <= 'f') {
        return 10 + (ch - 'a');
    }
    if (ch >= 'A' && ch <= 'F') {
        return 10 + (ch - 'A');
    }
    return -1;
}

static int json_parse_string(json_cur_t *c, char *out, size_t out_sz)
{
    json_skip_ws(c);
    if (*c->p != '"') {
        return -1;
    }
    c->p++;

    size_t len = 0;
    while (*c->p != '\0' && *c->p != '"') {
        unsigned char ch = (unsigned char)*c->p++;
        if (ch < 0x20u) {
            return -1; /* unescaped control char */
        }
        if (ch == '\\') {
            if (*c->p == '\0') {
                return -1;
            }
            char esc = *c->p++;
            switch (esc) {
            case '"':  ch = '"'; break;
            case '\\': ch = '\\'; break;
            case '/':  ch = '/'; break;
            case 'b':  ch = '\b'; break;
            case 'f':  ch = '\f'; break;
            case 'n':  ch = '\n'; break;
            case 'r':  ch = '\r'; break;
            case 't':  ch = '\t'; break;
            case 'u': {
                if (c->p[0] == '\0' || c->p[1] == '\0' ||
                    c->p[2] == '\0' || c->p[3] == '\0') {
                    return -1;
                }
                int h0 = hex_val(c->p[0]);
                int h1 = hex_val(c->p[1]);
                int h2 = hex_val(c->p[2]);
                int h3 = hex_val(c->p[3]);
                if (h0 < 0 || h1 < 0 || h2 < 0 || h3 < 0) {
                    return -1;
                }
                unsigned int cp = (unsigned int)((h0 << 12) | (h1 << 8) | (h2 << 4) | h3);
                c->p += 4;
                ch = (cp < 0x80u) ? (unsigned char)cp : (unsigned char)'?';
                break;
            }
            default:
                return -1;
            }
        }
        if (out && out_sz > 0 && len + 1 < out_sz) {
            out[len++] = (char)ch;
        }
    }
    if (*c->p != '"') {
        return -1;
    }
    c->p++;
    if (out && out_sz > 0) {
        out[len] = '\0';
    }
    return 0;
}

static int json_parse_int64(json_cur_t *c, int64_t *out)
{
    json_skip_ws(c);
    const char *start = c->p;
    if (*c->p == '-') {
        c->p++;
    }
    if (!isdigit((unsigned char)*c->p)) {
        return -1;
    }
    while (isdigit((unsigned char)*c->p)) {
        c->p++;
    }
    /* Reject trailing fractional part as int64 unless ignored? Parse strictly as number */
    if (*c->p == '.' || *c->p == 'e' || *c->p == 'E') {
        char *endp = NULL;
        errno = 0;
        double d = strtod(start, &endp);
        if (errno != 0 || endp == start) {
            return -1;
        }
        if (!isfinite(d) || d < -9223372036854775808.0 || d >= 9223372036854775808.0) {
            return -1;
        }
        c->p = endp;
        if (out) {
            *out = (int64_t)d;
        }
        return 0;
    }

    char *endp = NULL;
    errno = 0;
    long long v = strtoll(start, &endp, 10);
    if (errno != 0 || endp != c->p) {
        return -1;
    }
    if (out) {
        *out = (int64_t)v;
    }
    return 0;
}

static int json_parse_bool(json_cur_t *c, bool *out)
{
    json_skip_ws(c);
    if (strncmp(c->p, "true", 4) == 0) {
        c->p += 4;
        if (out) {
            *out = true;
        }
        return 0;
    }
    if (strncmp(c->p, "false", 5) == 0) {
        c->p += 5;
        if (out) {
            *out = false;
        }
        return 0;
    }
    return -1;
}

static int json_skip_value(json_cur_t *c);

static int json_skip_object(json_cur_t *c)
{
    if (++c->depth > JSON_MAX_DEPTH) {
        return -1;
    }
    if (json_expect(c, '{') != 0) {
        return -1;
    }
    json_skip_ws(c);
    if (*c->p == '}') {
        c->p++;
        c->depth--;
        return 0;
    }
    for (;;) {
        if (json_parse_string(c, NULL, 0) != 0) {
            return -1;
        }
        if (json_expect(c, ':') != 0) {
            return -1;
        }
        if (json_skip_value(c) != 0) {
            return -1;
        }
        json_skip_ws(c);
        if (*c->p == ',') {
            c->p++;
            continue;
        }
        if (*c->p == '}') {
            c->p++;
            c->depth--;
            return 0;
        }
        return -1;
    }
}

static int json_skip_array(json_cur_t *c)
{
    if (++c->depth > JSON_MAX_DEPTH) {
        return -1;
    }
    if (json_expect(c, '[') != 0) {
        return -1;
    }
    json_skip_ws(c);
    if (*c->p == ']') {
        c->p++;
        c->depth--;
        return 0;
    }
    for (;;) {
        if (json_skip_value(c) != 0) {
            return -1;
        }
        json_skip_ws(c);
        if (*c->p == ',') {
            c->p++;
            continue;
        }
        if (*c->p == ']') {
            c->p++;
            c->depth--;
            return 0;
        }
        return -1;
    }
}

static int json_skip_value(json_cur_t *c)
{
    json_skip_ws(c);
    switch (*c->p) {
    case '"':
        return json_parse_string(c, NULL, 0);
    case '{':
        return json_skip_object(c);
    case '[':
        return json_skip_array(c);
    case 't':
        if (strncmp(c->p, "true", 4) == 0) {
            c->p += 4;
            return 0;
        }
        return -1;
    case 'f':
        if (strncmp(c->p, "false", 5) == 0) {
            c->p += 5;
            return 0;
        }
        return -1;
    case 'n':
        if (strncmp(c->p, "null", 4) == 0) {
            c->p += 4;
            return 0;
        }
        return -1;
    default:
        return json_parse_int64(c, NULL);
    }
}

/* ---------------- Sub-object Parsers ---------------- */

static int parse_pause_hotkey(json_cur_t *c, uint32_t *out_mods, uint16_t *out_code)
{
    json_skip_ws(c);
    if (strncmp(c->p, "null", 4) == 0) {
        c->p += 4;
        *out_mods = 0;
        *out_code = 0;
        return 0;
    }
    if (json_expect(c, '{') != 0) {
        return -1;
    }
    uint32_t mods = 0;
    uint16_t code = 0;

    json_skip_ws(c);
    if (*c->p == '}') {
        c->p++;
        *out_mods = 0;
        *out_code = 0;
        return 0;
    }

    for (;;) {
        char key[32];
        if (json_parse_string(c, key, sizeof(key)) != 0) {
            return -1;
        }
        if (json_expect(c, ':') != 0) {
            return -1;
        }
        if (strcmp(key, "mods") == 0) {
            if (json_expect(c, '[') != 0) {
                return -1;
            }
            json_skip_ws(c);
            if (*c->p == ']') {
                c->p++;
            } else {
                for (;;) {
                    char mname[32];
                    if (json_parse_string(c, mname, sizeof(mname)) != 0) {
                        return -1;
                    }
                    mods |= parse_kmod_name(mname);
                    json_skip_ws(c);
                    if (*c->p == ',') {
                        c->p++;
                        continue;
                    }
                    if (*c->p == ']') {
                        c->p++;
                        break;
                    }
                    return -1;
                }
            }
        } else if (strcmp(key, "key") == 0) {
            json_skip_ws(c);
            if (strncmp(c->p, "null", 4) == 0) {
                c->p += 4;
                code = 0;
            } else {
                char kname[32];
                if (json_parse_string(c, kname, sizeof(kname)) != 0) {
                    return -1;
                }
                code = wg_key_name_to_evdev(kname);
            }
        } else {
            if (json_skip_value(c) != 0) {
                return -1;
            }
        }
        json_skip_ws(c);
        if (*c->p == ',') {
            c->p++;
            continue;
        }
        if (*c->p == '}') {
            c->p++;
            break;
        }
        return -1;
    }

    *out_mods = mods;
    *out_code = code;
    return 0;
}

static int parse_inject_step(json_cur_t *c, wg_inject_step_t *step)
{
    memset(step, 0, sizeof(*step));
    if (json_expect(c, '{') != 0) {
        return -1;
    }
    json_skip_ws(c);
    if (*c->p == '}') {
        c->p++;
        return -1;
    }
    for (;;) {
        char key[32];
        if (json_parse_string(c, key, sizeof(key)) != 0) {
            return -1;
        }
        if (json_expect(c, ':') != 0) {
            return -1;
        }
        if (strcmp(key, "op") == 0) {
            char op_str[32];
            if (json_parse_string(c, op_str, sizeof(op_str)) != 0) {
                return -1;
            }
            if (strcmp(op_str, "down") == 0) {
                step->op = WG_INJECT_OP_DOWN;
            } else if (strcmp(op_str, "up") == 0) {
                step->op = WG_INJECT_OP_UP;
            } else if (strcmp(op_str, "tap") == 0) {
                step->op = WG_INJECT_OP_TAP;
            } else if (strcmp(op_str, "sleep") == 0) {
                step->op = WG_INJECT_OP_SLEEP;
            } else {
                return -1;
            }
        } else if (strcmp(key, "code") == 0) {
            int64_t val = 0;
            if (json_parse_int64(c, &val) != 0) {
                return -1;
            }
            if (val < 0 || val >= KEY_MAX) {
                return -1;
            }
            step->code = (uint16_t)val;
        } else if (strcmp(key, "ms") == 0) {
            int64_t val = 0;
            if (json_parse_int64(c, &val) != 0) {
                return -1;
            }
            step->ms = clamp_i32(val, 0, 10000);
        } else {
            if (json_skip_value(c) != 0) {
                return -1;
            }
        }
        json_skip_ws(c);
        if (*c->p == ',') {
            c->p++;
            continue;
        }
        if (*c->p == '}') {
            c->p++;
            break;
        }
        return -1;
    }
    if (step->op == WG_INJECT_OP_NONE) {
        return -1;
    }
    if (step->op != WG_INJECT_OP_SLEEP && step->code == 0) {
        return -1;
    }
    return 0;
}

static int parse_inject_steps(json_cur_t *c, wg_inject_step_t *steps, size_t max_steps, size_t *out_count)
{
    *out_count = 0;
    if (json_expect(c, '[') != 0) {
        return -1;
    }
    json_skip_ws(c);
    if (*c->p == ']') {
        c->p++;
        return 0;
    }
    for (;;) {
        wg_inject_step_t s;
        if (parse_inject_step(c, &s) != 0) {
            return -1;
        }
        if (*out_count >= max_steps) {
            return -1;
        }
        steps[(*out_count)++] = s;
        json_skip_ws(c);
        if (*c->p == ',') {
            c->p++;
            continue;
        }
        if (*c->p == ']') {
            c->p++;
            return 0;
        }
        return -1;
    }
}

/* ---------------- Top-Level Inbound Message Parser ---------------- */

/*
 * Two-pass scan so JSON key order never matters (e.g. "type" may appear last).
 */
static int extract_msg_type(const char *line, char *type_buf, size_t type_buf_sz)
{
    json_cur_t cur = {.p = line, .depth = 0};
    if (json_expect(&cur, '{') != 0) {
        return -1;
    }
    json_skip_ws(&cur);
    if (*cur.p == '}') {
        return -1;
    }
    bool found = false;
    for (;;) {
        char key[64];
        if (json_parse_string(&cur, key, sizeof(key)) != 0) {
            return -1;
        }
        if (json_expect(&cur, ':') != 0) {
            return -1;
        }
        if (strcmp(key, "type") == 0) {
            if (json_parse_string(&cur, type_buf, type_buf_sz) != 0) {
                return -1;
            }
            found = true;
        } else {
            if (json_skip_value(&cur) != 0) {
                return -1;
            }
        }
        json_skip_ws(&cur);
        if (*cur.p == ',') {
            cur.p++;
            continue;
        }
        if (*cur.p == '}') {
            cur.p++;
            break;
        }
        return -1;
    }
    json_skip_ws(&cur);
    if (*cur.p != '\0') {
        return -1;
    }
    return found ? 0 : -1;
}

int wg_proto_parse_line(const char *line, const wg_config_t *base_cfg, wg_in_msg_t *out_msg)
{
    if (!line || !out_msg) {
        return -1;
    }
    memset(out_msg, 0, sizeof(*out_msg));

    char type_str[64];
    if (extract_msg_type(line, type_str, sizeof(type_str)) != 0) {
        return -1;
    }

    if (strcmp(type_str, "hello") == 0) {
        out_msg->type = WG_IN_MSG_HELLO;
        out_msg->u.hello.version = 0;
    } else if (strcmp(type_str, "config") == 0) {
        out_msg->type = WG_IN_MSG_CONFIG;
        if (base_cfg) {
            out_msg->u.config.cfg = *base_cfg;
        } else {
            wg_config_init_defaults(&out_msg->u.config.cfg);
        }
    } else if (strcmp(type_str, "state") == 0) {
        out_msg->type = WG_IN_MSG_STATE;
        out_msg->u.state.paused = false;
        out_msg->u.state.passthrough = false;
        out_msg->u.state.reason = WG_REASON_OK;
    } else if (strcmp(type_str, "gesture_cancel") == 0) {
        out_msg->type = WG_IN_MSG_GESTURE_CANCEL;
        out_msg->u.gesture_cancel.replay_normal = false;
    } else if (strcmp(type_str, "inject_keys") == 0) {
        out_msg->type = WG_IN_MSG_INJECT_KEYS;
    } else if (strcmp(type_str, "inject_mouse") == 0) {
        out_msg->type = WG_IN_MSG_INJECT_MOUSE;
    } else if (strcmp(type_str, "ping") == 0) {
        out_msg->type = WG_IN_MSG_PING;
    } else {
        return -1;
    }

    bool saw_enable_super = false;
    bool saw_trigger_mask = false;

    json_cur_t cur = {.p = line, .depth = 0};
    if (json_expect(&cur, '{') != 0) {
        return -1;
    }

    for (;;) {
        char key[64];
        if (json_parse_string(&cur, key, sizeof(key)) != 0) {
            return -1;
        }
        if (json_expect(&cur, ':') != 0) {
            return -1;
        }

        if (strcmp(key, "type") == 0) {
            if (json_skip_value(&cur) != 0) {
                return -1;
            }
        } else if (out_msg->type == WG_IN_MSG_HELLO && strcmp(key, "version") == 0) {
            int64_t v = 0;
            if (json_parse_int64(&cur, &v) != 0) {
                return -1;
            }
            out_msg->u.hello.version = (int32_t)v;
        } else if (out_msg->type == WG_IN_MSG_CONFIG) {
            wg_config_t *cfg = &out_msg->u.config.cfg;
            if (strcmp(key, "trigger_mask") == 0) {
                int64_t v = 0;
                if (json_parse_int64(&cur, &v) != 0) {
                    return -1;
                }
                cfg->trigger_mask = (uint32_t)(v & (int64_t)WG_TRIG_ALL);
                saw_trigger_mask = true;
            } else if (strcmp(key, "enable_super_trigger") == 0) {
                bool b = false;
                if (json_parse_bool(&cur, &b) != 0) {
                    return -1;
                }
                cfg->enable_super_trigger = b;
                saw_enable_super = true;
            } else if (strcmp(key, "initial_valid_move") == 0) {
                int64_t v = 0;
                if (json_parse_int64(&cur, &v) != 0) {
                    return -1;
                }
                cfg->initial_valid_move = clamp_i32(v, 0, 500);
            } else if (strcmp(key, "initial_stay_timeout") == 0) {
                if (json_parse_bool(&cur, &cfg->initial_stay_timeout) != 0) {
                    return -1;
                }
            } else if (strcmp(key, "initial_stay_timeout_ms") == 0) {
                int64_t v = 0;
                if (json_parse_int64(&cur, &v) != 0) {
                    return -1;
                }
                cfg->initial_stay_timeout_ms = clamp_i32(v, 10, 5000);
            } else if (strcmp(key, "stay_timeout") == 0) {
                if (json_parse_bool(&cur, &cfg->stay_timeout) != 0) {
                    return -1;
                }
            } else if (strcmp(key, "stay_timeout_ms") == 0) {
                int64_t v = 0;
                if (json_parse_int64(&cur, &v) != 0) {
                    return -1;
                }
                cfg->stay_timeout_ms = clamp_i32(v, 50, 10000);
            } else if (strcmp(key, "perform_normal_on_timeout") == 0) {
                if (json_parse_bool(&cur, &cfg->perform_normal_on_timeout) != 0) {
                    return -1;
                }
            } else if (strcmp(key, "left_handed") == 0) {
                if (json_parse_bool(&cur, &cfg->left_handed) != 0) {
                    return -1;
                }
            } else if (strcmp(key, "pause_hotkey") == 0) {
                if (parse_pause_hotkey(&cur, &cfg->pause_hotkey_mods, &cfg->pause_hotkey_code) != 0) {
                    return -1;
                }
            } else {
                if (json_skip_value(&cur) != 0) {
                    return -1;
                }
            }
        } else if (out_msg->type == WG_IN_MSG_STATE) {
            if (strcmp(key, "paused") == 0) {
                if (json_parse_bool(&cur, &out_msg->u.state.paused) != 0) {
                    return -1;
                }
            } else if (strcmp(key, "passthrough") == 0) {
                if (json_parse_bool(&cur, &out_msg->u.state.passthrough) != 0) {
                    return -1;
                }
            } else if (strcmp(key, "reason") == 0) {
                char rstr[32];
                if (json_parse_string(&cur, rstr, sizeof(rstr)) != 0) {
                    return -1;
                }
                out_msg->u.state.reason = wg_parse_state_reason(rstr);
            } else {
                if (json_skip_value(&cur) != 0) {
                    return -1;
                }
            }
        } else if (out_msg->type == WG_IN_MSG_GESTURE_CANCEL) {
            if (strcmp(key, "replay_normal") == 0) {
                if (json_parse_bool(&cur, &out_msg->u.gesture_cancel.replay_normal) != 0) {
                    return -1;
                }
            } else {
                if (json_skip_value(&cur) != 0) {
                    return -1;
                }
            }
        } else if (out_msg->type == WG_IN_MSG_INJECT_KEYS) {
            if (strcmp(key, "steps") == 0) {
                if (parse_inject_steps(&cur,
                                       out_msg->u.inject_keys.steps,
                                       WG_MAX_INJECT_STEPS,
                                       &out_msg->u.inject_keys.count) != 0) {
                    return -1;
                }
            } else {
                if (json_skip_value(&cur) != 0) {
                    return -1;
                }
            }
        } else if (out_msg->type == WG_IN_MSG_INJECT_MOUSE) {
            if (strcmp(key, "op") == 0) {
                char op_str[32];
                if (json_parse_string(&cur, op_str, sizeof(op_str)) != 0) {
                    return -1;
                }
                if (strcmp(op_str, "click") == 0) {
                    out_msg->u.inject_mouse.op = WG_MOUSE_OP_CLICK;
                } else if (strcmp(op_str, "down") == 0) {
                    out_msg->u.inject_mouse.op = WG_MOUSE_OP_DOWN;
                } else if (strcmp(op_str, "up") == 0) {
                    out_msg->u.inject_mouse.op = WG_MOUSE_OP_UP;
                } else if (strcmp(op_str, "wheel") == 0) {
                    out_msg->u.inject_mouse.op = WG_MOUSE_OP_WHEEL;
                } else {
                    return -1;
                }
            } else if (strcmp(key, "btn") == 0) {
                int64_t v = 0;
                if (json_parse_int64(&cur, &v) != 0) {
                    return -1;
                }
                out_msg->u.inject_mouse.btn = (int32_t)v;
            } else if (strcmp(key, "delta") == 0) {
                int64_t v = 0;
                if (json_parse_int64(&cur, &v) != 0) {
                    return -1;
                }
                out_msg->u.inject_mouse.delta = clamp_i32(v, -64, 64);
            } else {
                if (json_skip_value(&cur) != 0) {
                    return -1;
                }
            }
        } else if (out_msg->type == WG_IN_MSG_PING) {
            if (strcmp(key, "seq") == 0) {
                if (json_parse_int64(&cur, &out_msg->u.ping.seq) != 0) {
                    return -1;
                }
            } else {
                if (json_skip_value(&cur) != 0) {
                    return -1;
                }
            }
        } else {
            if (json_skip_value(&cur) != 0) {
                return -1;
            }
        }

        json_skip_ws(&cur);
        if (*cur.p == ',') {
            cur.p++;
            continue;
        }
        if (*cur.p == '}') {
            cur.p++;
            break;
        }
        return -1;
    }

    if (out_msg->type == WG_IN_MSG_CONFIG) {
        wg_config_t *cfg = &out_msg->u.config.cfg;
        if (saw_enable_super) {
            if (cfg->enable_super_trigger) {
                cfg->trigger_mask |= WG_TRIG_SUPER;
            } else {
                cfg->trigger_mask &= ~WG_TRIG_SUPER;
            }
        } else if (saw_trigger_mask) {
            cfg->enable_super_trigger = ((cfg->trigger_mask & WG_TRIG_SUPER) != 0);
        }
    }

    if (out_msg->type == WG_IN_MSG_INJECT_MOUSE &&
        out_msg->u.inject_mouse.op == WG_MOUSE_OP_NONE) {
        return -1;
    }

    return 0;
}

/* ---------------- Outbound NDJSON Encoder ---------------- */

typedef struct {
    char *buf;
    size_t cap;
    size_t len;
    bool overflow;
} str_builder_t;

static void sb_append_raw(str_builder_t *sb, const char *s, size_t n)
{
    if (sb->overflow) {
        return;
    }
    if (sb->len + n >= sb->cap) {
        sb->overflow = true;
        return;
    }
    memcpy(sb->buf + sb->len, s, n);
    sb->len += n;
    sb->buf[sb->len] = '\0';
}

static void sb_append_cstr(str_builder_t *sb, const char *s)
{
    sb_append_raw(sb, s, strlen(s));
}

static void sb_append_json_str(str_builder_t *sb, const char *s)
{
    sb_append_raw(sb, "\"", 1);
    for (const unsigned char *p = (const unsigned char *)s; *p != '\0'; p++) {
        switch (*p) {
        case '"':  sb_append_raw(sb, "\\\"", 2); break;
        case '\\': sb_append_raw(sb, "\\\\", 2); break;
        case '\b': sb_append_raw(sb, "\\b", 2); break;
        case '\f': sb_append_raw(sb, "\\f", 2); break;
        case '\n': sb_append_raw(sb, "\\n", 2); break;
        case '\r': sb_append_raw(sb, "\\r", 2); break;
        case '\t': sb_append_raw(sb, "\\t", 2); break;
        default:
            if (*p < 0x20u) {
                char esc[7];
                int n = snprintf(esc, sizeof(esc), "\\u%04x", (unsigned int)*p);
                if (n > 0) {
                    sb_append_raw(sb, esc, (size_t)n);
                }
            } else {
                char ch = (char)*p;
                sb_append_raw(sb, &ch, 1);
            }
            break;
        }
    }
    sb_append_raw(sb, "\"", 1);
}

int wg_proto_encode_event(const wg_out_event_t *ev, char *buf, size_t buf_sz)
{
    if (!ev || !buf || buf_sz < 2) {
        return -1;
    }

    int n = -1;
    switch (ev->type) {
    case WG_OUT_EV_HELLO_ACK: {
        str_builder_t sb = {.buf = buf, .cap = buf_sz, .len = 0, .overflow = false};
        char hdr[64];
        int hn = snprintf(hdr, sizeof(hdr),
                          "{\"type\":\"hello_ack\",\"version\":%d,\"devices\":[",
                          ev->u.hello_ack.version);
        if (hn < 0 || (size_t)hn >= sizeof(hdr)) {
            return -1;
        }
        sb_append_raw(&sb, hdr, (size_t)hn);
        for (size_t i = 0; i < ev->u.hello_ack.device_count; i++) {
            const wg_device_desc_t *d = &ev->u.hello_ack.devices[i];
            if (i > 0) {
                sb_append_raw(&sb, ",", 1);
            }
            sb_append_cstr(&sb, "{\"path\":");
            sb_append_json_str(&sb, d->path);
            sb_append_cstr(&sb, ",\"name\":");
            sb_append_json_str(&sb, d->name);
            sb_append_cstr(&sb, ",\"has_x1\":");
            sb_append_cstr(&sb, d->has_x1 ? "true" : "false");
            sb_append_cstr(&sb, ",\"has_x2\":");
            sb_append_cstr(&sb, d->has_x2 ? "true" : "false");
            sb_append_raw(&sb, "}", 1);
        }
        sb_append_cstr(&sb, "]}\n");
        if (sb.overflow || sb.len > WG_PROTO_MAX_LINE) {
            return -1;
        }
        return (int)sb.len;
    }
    case WG_OUT_EV_TRIGGER_DOWN:
        n = snprintf(buf, buf_sz,
                     "{\"type\":\"trigger_down\",\"btn\":%" PRIu32 ",\"ts\":%" PRId64 "}\n",
                     ev->u.trigger_down.btn, ev->u.trigger_down.ts);
        break;
    case WG_OUT_EV_GESTURE_START:
        n = snprintf(buf, buf_sz,
                     "{\"type\":\"gesture_start\",\"btn\":%" PRIu32 ",\"dist\":%" PRIu32 ",\"ts\":%" PRId64 "}\n",
                     ev->u.gesture_start.btn, ev->u.gesture_start.dist, ev->u.gesture_start.ts);
        break;
    case WG_OUT_EV_MODIFIER:
        n = snprintf(buf, buf_sz,
                     "{\"type\":\"modifier\",\"btn\":%" PRIu32 ",\"mod\":%" PRIu32 ",\"ts\":%" PRId64 "}\n",
                     ev->u.modifier.btn, ev->u.modifier.mod, ev->u.modifier.ts);
        break;
    case WG_OUT_EV_TRIGGER_UP:
        n = snprintf(buf, buf_sz,
                     "{\"type\":\"trigger_up\",\"btn\":%" PRIu32 ",\"was_gesture\":%s,\"ts\":%" PRId64 "}\n",
                     ev->u.trigger_up.btn,
                     ev->u.trigger_up.was_gesture ? "true" : "false",
                     ev->u.trigger_up.ts);
        break;
    case WG_OUT_EV_STAY_TIMEOUT: {
        const char *kind_s = (ev->u.stay_timeout.kind == WG_TIMEOUT_INITIAL) ? "initial" : "stay";
        n = snprintf(buf, buf_sz,
                     "{\"type\":\"stay_timeout\",\"kind\":\"%s\",\"btn\":%" PRIu32 ",\"ts\":%" PRId64 "}\n",
                     kind_s, ev->u.stay_timeout.btn, ev->u.stay_timeout.ts);
        break;
    }
    case WG_OUT_EV_HOTKEY_PAUSE:
        n = snprintf(buf, buf_sz,
                     "{\"type\":\"hotkey_pause\",\"ts\":%" PRId64 "}\n",
                     ev->u.simple_ts.ts);
        break;
    case WG_OUT_EV_TRAY_TOGGLE:
        n = snprintf(buf, buf_sz,
                     "{\"type\":\"tray_toggle\",\"ts\":%" PRId64 "}\n",
                     ev->u.simple_ts.ts);
        break;
    case WG_OUT_EV_PONG:
        n = snprintf(buf, buf_sz,
                     "{\"type\":\"pong\",\"seq\":%" PRId64 "}\n",
                     ev->u.pong.seq);
        break;
    case WG_OUT_EV_ERROR: {
        str_builder_t sb = {.buf = buf, .cap = buf_sz, .len = 0, .overflow = false};
        sb_append_cstr(&sb, "{\"type\":\"error\",\"code\":");
        sb_append_json_str(&sb, ev->u.error.code);
        sb_append_cstr(&sb, ",\"message\":");
        sb_append_json_str(&sb, ev->u.error.message);
        sb_append_cstr(&sb, "}\n");
        if (sb.overflow || sb.len > WG_PROTO_MAX_LINE) {
            return -1;
        }
        return (int)sb.len;
    }
    case WG_OUT_EV_NONE:
    default:
        return -1;
    }

    if (n < 0 || (size_t)n >= buf_sz || n > WG_PROTO_MAX_LINE) {
        return -1;
    }
    return n;
}
