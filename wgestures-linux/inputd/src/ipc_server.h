#ifndef WG_IPC_SERVER_H
#define WG_IPC_SERVER_H

#include "protocol.h"

#include <stdbool.h>
#include <stddef.h>
#include <stdint.h>
#include <sys/types.h>

#define WG_IPC_DEFAULT_SOCK_PATH    "/run/wgestures/inputd.sock"
#define WG_IPC_DEFAULT_SEATS_DIR    "/run/systemd/seats"
#define WG_IPC_DEFAULT_SESSIONS_DIR "/run/systemd/sessions"
#define WG_IPC_WATCHDOG_MS          500

#define WG_IPC_RX_BUF_SZ            (WG_PROTO_MAX_LINE + 256)
#define WG_IPC_TX_BUF_SZ            65536

typedef void (*wg_ipc_line_cb)(void *user_ctx, const char *line);

typedef struct {
    int listen_fd;
    int client_fd;
    uid_t client_uid;
    pid_t client_pid;
    bool handshake_done;
    int64_t last_rx_mono_ms;

    char sock_path[256];
    char seats_dir[256];
    char sessions_dir[256];

    char rx_buf[WG_IPC_RX_BUF_SZ];
    size_t rx_len;

    char tx_buf[WG_IPC_TX_BUF_SZ];
    size_t tx_head;
    size_t tx_len;
} wg_ipc_server_t;

/*
 * Verify whether peer_uid matches the active graphical session UID on seat0
 * (TYPE=wayland or TYPE=x11), or matches env WGESTURES_INPUTD_ALLOW_UID.
 */
bool wg_ipc_verify_peer_uid(uid_t peer_uid,
                            const char *seats_dir,
                            const char *sessions_dir);

int wg_ipc_init(wg_ipc_server_t *srv,
                const char *sock_path,
                const char *seats_dir,
                const char *sessions_dir);
void wg_ipc_destroy(wg_ipc_server_t *srv);

/*
 * Accept pending connection on listen_fd and authenticate via SO_PEERCRED.
 * Returns:
 *   1 if a new authorized client was accepted (out_replaced=true if an old client was closed)
 *   0 if EAGAIN / no pending connection / rejected unauthorized client
 *  -1 on fatal accept error
 */
int wg_ipc_accept(wg_ipc_server_t *srv, int64_t now_mono_ms, bool *out_replaced);

void wg_ipc_disconnect_client(wg_ipc_server_t *srv);

/*
 * Read available bytes from client_fd and invoke on_line for each complete NDJSON line.
 * Returns:
 *   0 on success (client still connected)
 *  -1 if client disconnected, errored, or violated max line length (caller should clean up)
 */
int wg_ipc_read_client(wg_ipc_server_t *srv,
                       int64_t now_mono_ms,
                       wg_ipc_line_cb on_line,
                       void *user_ctx);

/* Queue outbound event NDJSON line and attempt immediate non-blocking flush. */
int wg_ipc_send_event(wg_ipc_server_t *srv, const wg_out_event_t *ev);

/* Flush pending bytes in tx_buf. Returns 0 on ok/EAGAIN, -1 on fatal write error. */
int wg_ipc_flush(wg_ipc_server_t *srv);

bool wg_ipc_has_pending_tx(const wg_ipc_server_t *srv);
int64_t wg_ipc_watchdog_remaining_ms(const wg_ipc_server_t *srv, int64_t now_mono_ms);

#endif /* WG_IPC_SERVER_H */
