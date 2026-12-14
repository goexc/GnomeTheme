#include "ipc_server.h"

#include <ctype.h>
#include <errno.h>
#include <fcntl.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <sys/socket.h>
#include <sys/stat.h>
#include <sys/un.h>
#include <unistd.h>

static bool is_safe_session_id(const char *id)
{
    if (!id || id[0] == '\0') {
        return false;
    }
    for (const char *p = id; *p != '\0'; p++) {
        unsigned char ch = (unsigned char)*p;
        if (!isalnum(ch) && ch != '_' && ch != '-') {
            return false;
        }
    }
    return true;
}

static bool parse_uid_str(const char *s, uid_t *out_uid)
{
    if (!s || !isdigit((unsigned char)s[0])) {
        return false;
    }
    char *endp = NULL;
    errno = 0;
    unsigned long v = strtoul(s, &endp, 10);
    if (errno != 0 || !endp || *endp != '\0') {
        return false;
    }
    *out_uid = (uid_t)v;
    return true;
}

static void trim_crlf(char *s)
{
    size_t n = strlen(s);
    while (n > 0 && (s[n - 1] == '\n' || s[n - 1] == '\r')) {
        s[--n] = '\0';
    }
}

bool wg_ipc_verify_peer_uid(uid_t peer_uid,
                            const char *seats_dir,
                            const char *sessions_dir)
{
    const char *override = getenv("WGESTURES_INPUTD_ALLOW_UID");
    if (override && override[0] != '\0') {
        uid_t allowed = 0;
        if (!parse_uid_str(override, &allowed)) {
            return false;
        }
        return peer_uid == allowed;
    }

    const char *sdir = (seats_dir && seats_dir[0]) ? seats_dir : WG_IPC_DEFAULT_SEATS_DIR;
    const char *sess_dir = (sessions_dir && sessions_dir[0]) ? sessions_dir : WG_IPC_DEFAULT_SESSIONS_DIR;

    char seat_path[512];
    int sn = snprintf(seat_path, sizeof(seat_path), "%s/seat0", sdir);
    if (sn < 0 || (size_t)sn >= sizeof(seat_path)) {
        return false;
    }

    FILE *fp = fopen(seat_path, "r");
    if (!fp) {
        return false;
    }

    char active_session[128];
    active_session[0] = '\0';
    char line[256];
    while (fgets(line, sizeof(line), fp) != NULL) {
        trim_crlf(line);
        if (strncmp(line, "ACTIVE=", 7) == 0) {
            size_t sid_len = strlen(line + 7);
            if (sid_len < sizeof(active_session)) {
                memcpy(active_session, line + 7, sid_len + 1);
            }
            break;
        }
    }
    fclose(fp);

    if (!is_safe_session_id(active_session)) {
        return false;
    }

    char sess_path[512];
    int pn = snprintf(sess_path, sizeof(sess_path), "%s/%s", sess_dir, active_session);
    if (pn < 0 || (size_t)pn >= sizeof(sess_path)) {
        return false;
    }

    fp = fopen(sess_path, "r");
    if (!fp) {
        return false;
    }

    bool has_uid = false;
    uid_t sess_uid = 0;
    bool valid_type = false;
    bool state_ok = false;
    bool class_ok = true;
    bool locked = false;

    while (fgets(line, sizeof(line), fp) != NULL) {
        trim_crlf(line);
        if (strncmp(line, "UID=", 4) == 0) {
            has_uid = parse_uid_str(line + 4, &sess_uid);
        } else if (strncmp(line, "TYPE=", 5) == 0) {
            const char *t = line + 5;
            valid_type = (strcmp(t, "wayland") == 0 || strcmp(t, "x11") == 0);
        } else if (strncmp(line, "STATE=", 6) == 0) {
            state_ok = (strcmp(line + 6, "active") == 0);
        } else if (strncmp(line, "CLASS=", 6) == 0) {
            const char *cls = line + 6;
            class_ok = (strcmp(cls, "greeter") != 0 &&
                        strcmp(cls, "lock-screen") != 0);
        } else if (strncmp(line, "LOCKED_HINT=", 12) == 0) {
            const char *lh = line + 12;
            locked = (strcmp(lh, "yes") == 0 ||
                      strcmp(lh, "1") == 0 ||
                      strcmp(lh, "true") == 0);
        }
    }
    fclose(fp);

    return has_uid && valid_type && state_ok && class_ok && !locked && (sess_uid == peer_uid);
}

static void ensure_parent_dir(const char *path)
{
    char dir[256];
    snprintf(dir, sizeof(dir), "%s", path);
    char *slash = strrchr(dir, '/');
    if (slash && slash != dir) {
        *slash = '\0';
        (void)mkdir(dir, 0755);
    }
}

int wg_ipc_init(wg_ipc_server_t *srv,
                const char *sock_path,
                const char *seats_dir,
                const char *sessions_dir)
{
    if (!srv) {
        return -1;
    }
    memset(srv, 0, sizeof(*srv));
    srv->listen_fd = -1;
    srv->client_fd = -1;

    snprintf(srv->sock_path, sizeof(srv->sock_path), "%s",
             (sock_path && sock_path[0]) ? sock_path : WG_IPC_DEFAULT_SOCK_PATH);
    snprintf(srv->seats_dir, sizeof(srv->seats_dir), "%s",
             (seats_dir && seats_dir[0]) ? seats_dir : WG_IPC_DEFAULT_SEATS_DIR);
    snprintf(srv->sessions_dir, sizeof(srv->sessions_dir), "%s",
             (sessions_dir && sessions_dir[0]) ? sessions_dir : WG_IPC_DEFAULT_SESSIONS_DIR);

    ensure_parent_dir(srv->sock_path);

    int fd = socket(AF_UNIX, SOCK_STREAM | SOCK_NONBLOCK | SOCK_CLOEXEC, 0);
    if (fd < 0) {
        return -1;
    }

    struct sockaddr_un addr;
    memset(&addr, 0, sizeof(addr));
    addr.sun_family = AF_UNIX;
    if (strlen(srv->sock_path) >= sizeof(addr.sun_path)) {
        close(fd);
        errno = ENAMETOOLONG;
        return -1;
    }
    snprintf(addr.sun_path, sizeof(addr.sun_path), "%s", srv->sock_path);

    (void)unlink(srv->sock_path);

    if (bind(fd, (struct sockaddr *)&addr, sizeof(addr)) != 0) {
        close(fd);
        return -1;
    }

    if (chmod(srv->sock_path, 0666) != 0) {
        close(fd);
        (void)unlink(srv->sock_path);
        return -1;
    }

    if (listen(fd, 4) != 0) {
        close(fd);
        (void)unlink(srv->sock_path);
        return -1;
    }

    srv->listen_fd = fd;
    return 0;
}

void wg_ipc_disconnect_client(wg_ipc_server_t *srv)
{
    if (!srv) {
        return;
    }
    if (srv->client_fd >= 0) {
        close(srv->client_fd);
        srv->client_fd = -1;
    }
    srv->client_uid = (uid_t)-1;
    srv->client_pid = -1;
    srv->handshake_done = false;
    srv->last_rx_mono_ms = 0;
    srv->rx_len = 0;
    srv->tx_head = 0;
    srv->tx_len = 0;
}

void wg_ipc_destroy(wg_ipc_server_t *srv)
{
    if (!srv) {
        return;
    }
    wg_ipc_disconnect_client(srv);
    if (srv->listen_fd >= 0) {
        close(srv->listen_fd);
        srv->listen_fd = -1;
    }
    if (srv->sock_path[0] != '\0') {
        (void)unlink(srv->sock_path);
    }
}

int wg_ipc_accept(wg_ipc_server_t *srv, int64_t now_mono_ms, bool *out_replaced)
{
    if (out_replaced) {
        *out_replaced = false;
    }
    if (!srv || srv->listen_fd < 0) {
        return -1;
    }

    int cfd = accept4(srv->listen_fd, NULL, NULL, SOCK_NONBLOCK | SOCK_CLOEXEC);
    if (cfd < 0) {
        if (errno == EAGAIN || errno == EWOULDBLOCK || errno == EINTR) {
            return 0;
        }
        return -1;
    }

    struct ucred cred;
    socklen_t clen = sizeof(cred);
    if (getsockopt(cfd, SOL_SOCKET, SO_PEERCRED, &cred, &clen) != 0) {
        fprintf(stderr, "wgestures-inputd: SO_PEERCRED failed: %s\n", strerror(errno));
        close(cfd);
        return 0;
    }

    if (!wg_ipc_verify_peer_uid(cred.uid, srv->seats_dir, srv->sessions_dir)) {
        fprintf(stderr, "wgestures-inputd: rejected unauthorized client uid=%u pid=%d\n",
                (unsigned int)cred.uid, (int)cred.pid);
        close(cfd);
        return 0;
    }

    if (srv->client_fd >= 0) {
        fprintf(stderr, "wgestures-inputd: replacing existing daemon connection (old pid=%d -> new pid=%d)\n",
                (int)srv->client_pid, (int)cred.pid);
        wg_ipc_disconnect_client(srv);
        if (out_replaced) {
            *out_replaced = true;
        }
    }

    srv->client_fd = cfd;
    srv->client_uid = cred.uid;
    srv->client_pid = cred.pid;
    srv->handshake_done = false;
    srv->last_rx_mono_ms = now_mono_ms;
    srv->rx_len = 0;
    srv->tx_head = 0;
    srv->tx_len = 0;
    return 1;
}

int wg_ipc_read_client(wg_ipc_server_t *srv,
                       int64_t now_mono_ms,
                       wg_ipc_line_cb on_line,
                       void *user_ctx)
{
    if (!srv || srv->client_fd < 0) {
        return -1;
    }

    for (;;) {
        size_t avail = sizeof(srv->rx_buf) - 1 - srv->rx_len;
        if (avail == 0) {
            fprintf(stderr, "wgestures-inputd: client exceeded max line length (%d)\n",
                    WG_PROTO_MAX_LINE);
            return -1;
        }

        ssize_t r = recv(srv->client_fd, srv->rx_buf + srv->rx_len, avail, 0);
        if (r < 0) {
            if (errno == EAGAIN || errno == EWOULDBLOCK) {
                return 0;
            }
            if (errno == EINTR) {
                continue;
            }
            return -1;
        }
        if (r == 0) {
            return -1; /* EOF */
        }

        srv->rx_len += (size_t)r;
        srv->rx_buf[srv->rx_len] = '\0';

        /* Dispatch all complete '\n'-delimited frames */
        char *start = srv->rx_buf;
        for (;;) {
            char *nl = memchr(start, '\n', (size_t)((srv->rx_buf + srv->rx_len) - start));
            if (!nl) {
                break;
            }
            size_t line_len = (size_t)(nl - start);
            if (line_len > WG_PROTO_MAX_LINE) {
                fprintf(stderr, "wgestures-inputd: NDJSON frame > %d bytes\n", WG_PROTO_MAX_LINE);
                return -1;
            }
            *nl = '\0';
            if (line_len > 0 && start[line_len - 1] == '\r') {
                start[line_len - 1] = '\0';
                line_len--;
            }
            if (line_len > 0) {
                srv->last_rx_mono_ms = now_mono_ms;
                if (on_line) {
                    on_line(user_ctx, start);
                }
                if (srv->client_fd < 0) {
                    return 0; /* callback disconnected client */
                }
            }
            start = nl + 1;
        }

        size_t rem = (size_t)((srv->rx_buf + srv->rx_len) - start);
        if (rem > WG_PROTO_MAX_LINE) {
            fprintf(stderr, "wgestures-inputd: unterminated NDJSON line > %d bytes\n",
                    WG_PROTO_MAX_LINE);
            return -1;
        }
        if (rem > 0 && start != srv->rx_buf) {
            memmove(srv->rx_buf, start, rem);
        }
        srv->rx_len = rem;
        srv->rx_buf[srv->rx_len] = '\0';
    }
}

int wg_ipc_flush(wg_ipc_server_t *srv)
{
    if (!srv || srv->client_fd < 0) {
        return 0;
    }
    while (srv->tx_len > 0) {
        ssize_t w = send(srv->client_fd,
                         srv->tx_buf + srv->tx_head,
                         srv->tx_len,
                         MSG_NOSIGNAL | MSG_DONTWAIT);
        if (w < 0) {
            if (errno == EAGAIN || errno == EWOULDBLOCK) {
                return 0;
            }
            if (errno == EINTR) {
                continue;
            }
            return -1;
        }
        if (w == 0) {
            return -1;
        }
        srv->tx_head += (size_t)w;
        srv->tx_len -= (size_t)w;
        if (srv->tx_len == 0) {
            srv->tx_head = 0;
        }
    }
    return 0;
}

int wg_ipc_send_event(wg_ipc_server_t *srv, const wg_out_event_t *ev)
{
    if (!srv || srv->client_fd < 0 || !ev) {
        return -1;
    }

    char line[WG_PROTO_MAX_LINE + 2];
    int len = wg_proto_encode_event(ev, line, sizeof(line));
    if (len <= 0) {
        return -1;
    }

    /* Compact tx buffer if needed */
    if (srv->tx_head > 0 && srv->tx_head + srv->tx_len + (size_t)len > sizeof(srv->tx_buf)) {
        memmove(srv->tx_buf, srv->tx_buf + srv->tx_head, srv->tx_len);
        srv->tx_head = 0;
    }
    if (srv->tx_head + srv->tx_len + (size_t)len > sizeof(srv->tx_buf)) {
        fprintf(stderr, "wgestures-inputd: client tx buffer overflow\n");
        return -1;
    }

    memcpy(srv->tx_buf + srv->tx_head + srv->tx_len, line, (size_t)len);
    srv->tx_len += (size_t)len;

    return wg_ipc_flush(srv);
}

bool wg_ipc_has_pending_tx(const wg_ipc_server_t *srv)
{
    return srv && srv->client_fd >= 0 && srv->tx_len > 0;
}

int64_t wg_ipc_watchdog_remaining_ms(const wg_ipc_server_t *srv, int64_t now_mono_ms)
{
    if (!srv || srv->client_fd < 0) {
        return -1;
    }
    int64_t elapsed = now_mono_ms - srv->last_rx_mono_ms;
    if (elapsed >= WG_IPC_WATCHDOG_MS) {
        return 0;
    }
    return WG_IPC_WATCHDOG_MS - elapsed;
}
