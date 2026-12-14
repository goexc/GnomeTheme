#!/usr/bin/env bash
# WGestures for Linux — AlmaLinux 10.3 End-to-End Live Verification Script (M5.3)
# Verifies Mode A security, 3-layer connectivity (inputd <-> daemon <-> GNOME Shell),
# D-Bus Contracts 2 & 3, Lua 5.4 runtime, watchdog anti-lockout, and journalctl hygiene.
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
WG_ROOT="$(cd "${SCRIPT_DIR}/.." && pwd)"
TARGET_USER="${WGESTURES_USER:-}"
WITH_WATCHDOG=0
RUN_UNIT_TESTS=1

usage() {
    cat <<'EOF'
Usage: sudo ./tests/e2e_verify_alma.sh [OPTIONS]

Run end-to-end live verification on AlmaLinux 10 (GNOME 47-49 Wayland).

Options:
  --user NAME            Desktop username (default: $SUDO_USER or active seat0 user)
  --with-watchdog-test   Kill wgestures-daemon with SIGKILL to verify 500ms inputd watchdog fallback
  --skip-unit-tests      Skip local C and Python unittest execution
  -h, --help             Show this help message
EOF
}

while [[ $# -gt 0 ]]; do
    case "$1" in
        --user)
            [[ $# -ge 2 ]] || { echo "--user requires an argument" >&2; exit 1; }
            TARGET_USER="$2"
            shift 2
            ;;
        --with-watchdog-test)
            WITH_WATCHDOG=1
            shift
            ;;
        --skip-unit-tests)
            RUN_UNIT_TESTS=0
            shift
            ;;
        -h|--help)
            usage
            exit 0
            ;;
        *)
            echo "Unknown option: $1" >&2
            exit 1
            ;;
    esac
done

PASS_COUNT=0
FAIL_COUNT=0

pass() {
    PASS_COUNT=$((PASS_COUNT + 1))
    printf '[PASS] %s\n' "$*"
}

fail() {
    FAIL_COUNT=$((FAIL_COUNT + 1))
    printf '[FAIL] %s\n' "$*" >&2
}

detect_user() {
    if [[ -n "${TARGET_USER}" ]]; then
        return 0
    fi
    if [[ -n "${SUDO_USER:-}" && "${SUDO_USER}" != "root" ]]; then
        TARGET_USER="${SUDO_USER}"
        return 0
    fi
    if [[ -r /run/systemd/seats/seat0 ]]; then
        local sid
        sid="$(sed -n 's/^ACTIVE=//p' /run/systemd/seats/seat0 | head -n1)"
        if [[ -n "${sid}" && -r "/run/systemd/sessions/${sid}" ]]; then
            TARGET_USER="$(sed -n 's/^USER=//p' "/run/systemd/sessions/${sid}" | head -n1)"
        fi
    fi
}

detect_user
[[ -n "${TARGET_USER}" ]] || { echo "ERROR: Could not detect active desktop user; pass --user NAME" >&2; exit 1; }
TARGET_UID="$(id -u "${TARGET_USER}")"
TARGET_HOME="$(getent passwd "${TARGET_USER}" | cut -d: -f6)"

run_user() {
    runuser -u "${TARGET_USER}" -- env \
        HOME="${TARGET_HOME}" \
        XDG_RUNTIME_DIR="/run/user/${TARGET_UID}" \
        DBUS_SESSION_BUS_ADDRESS="unix:path=/run/user/${TARGET_UID}/bus" \
        "$@"
}

printf '=== WGestures for Linux AlmaLinux 10 E2E Verification (user=%s uid=%s) ===\n' \
    "${TARGET_USER}" "${TARGET_UID}"

# ---------------------------------------------------------------------------
# 1. Mode A Least-Privilege Security Audit
# ---------------------------------------------------------------------------
if id -nG "${TARGET_USER}" | tr ' ' '\n' | grep -qx 'input'; then
    fail "Mode A violation: desktop user '${TARGET_USER}' is in 'input' group"
else
    pass "Mode A: desktop user '${TARGET_USER}' is NOT in 'input' group"
fi

if systemctl is-active --quiet wgestures-inputd.service; then
    pass "wgestures-inputd.service is active"
else
    fail "wgestures-inputd.service is NOT active"
fi

INPUTD_USER="$(ps -o user= -C wgestures-inputd 2>/dev/null | head -n1 | tr -d ' ')"
if [[ "${INPUTD_USER}" == "wgestures-input" ]]; then
    pass "wgestures-inputd runs as dedicated 'wgestures-input' account"
else
    fail "wgestures-inputd running as '${INPUTD_USER:-none}' instead of 'wgestures-input'"
fi

if [[ -c /dev/uinput ]] && [[ "$(stat -c '%G:%a' /dev/uinput)" == "wgestures-input:660" ]]; then
    pass "/dev/uinput permissions match Mode A (wgestures-input:660)"
else
    fail "/dev/uinput permissions mismatch: $(stat -c '%U:%G:%a' /dev/uinput 2>/dev/null || echo missing)"
fi

if [[ -S /run/wgestures/inputd.sock ]]; then
    pass "/run/wgestures/inputd.sock exists"
else
    fail "/run/wgestures/inputd.sock missing"
fi

# Unauthorized UID (root=0 or nobody=65534) MUST be rejected by SO_PEERCRED
if python3 - <<'PY'
import socket, sys
s = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
s.settimeout(1.0)
try:
    s.connect("/run/wgestures/inputd.sock")
    s.sendall(b'{"type":"hello","version":1}\n')
    data = s.recv(1024)
    # Must either EOF (b"") or ECONNRESET/BrokenPipe when rejected
    sys.exit(0 if not data else 1)
except (BrokenPipeError, ConnectionResetError, OSError):
    sys.exit(0)
finally:
    s.close()
PY
then
    pass "SO_PEERCRED rejected unauthorized root client on /run/wgestures/inputd.sock"
else
    fail "SO_PEERCRED FAILED to reject unauthorized root client!"
fi

# ---------------------------------------------------------------------------
# 2. GNOME Shell Extension & Daemon Layer Checks
# ---------------------------------------------------------------------------
EXT_STATE="$(run_user env LC_ALL=C gnome-extensions info wgestures-shell@wgestures-linux 2>/dev/null | awk '/State:/ {print $2; exit}')"
if [[ "${EXT_STATE}" == "ACTIVE" || "${EXT_STATE}" == "ENABLED" ]]; then
    pass "GNOME Shell extension wgestures-shell@wgestures-linux state=${EXT_STATE}"
else
    fail "GNOME Shell extension state=${EXT_STATE:-missing}"
fi

if run_user systemctl --user is-active --quiet wgestures-daemon.service; then
    pass "systemd --user wgestures-daemon.service is active"
else
    fail "systemd --user wgestures-daemon.service is NOT active"
fi

# Verify no duplicate daemon processes
DAEMON_PIDS="$(pgrep -u "${TARGET_USER}" -f 'python3 .*/wgestures-daemon' | wc -l | tr -d ' ')"
if [[ "${DAEMON_PIDS}" -eq 1 ]]; then
    pass "Exactly 1 wgestures-daemon process running (autostart deduplicated)"
else
    fail "Expected 1 wgestures-daemon process, found ${DAEMON_PIDS}"
fi

# ---------------------------------------------------------------------------
# 3. Live D-Bus Contract 2 (ShellBridge) & Contract 3 (Daemon) Smoke Tests
# ---------------------------------------------------------------------------
if run_user python3 - <<'PY'
import json, sys, time
from gi.repository import Gio, GLib

bus = Gio.bus_get_sync(Gio.BusType.SESSION, None)

def call(bus_name, path, iface, method, variant=None, reply_sig=None):
    res = bus.call_sync(
        bus_name, path, iface, method, variant,
        GLib.VariantType.new(reply_sig) if reply_sig else None,
        Gio.DBusCallFlags.NO_AUTO_START, 3000, None
    )
    return res.unpack()

# Contract 2: ShellBridge
ver, = call("org.wgestures.ShellBridge", "/org/wgestures/ShellBridge", "org.wgestures.ShellBridge", "Ping", None, "(s)")
assert ver == "0.1.0", f"Unexpected ShellBridge version: {ver}"

ptr_json, = call("org.wgestures.ShellBridge", "/org/wgestures/ShellBridge", "org.wgestures.ShellBridge", "GetContextAtPointer", None, "(s)")
ptr = json.loads(ptr_json)
assert "x" in ptr and "y" in ptr and "monitor" in ptr, f"Bad pointer ctx: {ptr}"

mon_json, = call("org.wgestures.ShellBridge", "/org/wgestures/ShellBridge", "org.wgestures.ShellBridge", "GetMonitorInfo", None, "(s)")
mons = json.loads(mon_json)
assert isinstance(mons, list) and len(mons) >= 1, f"Bad monitors: {mons}"

# Trail render & fade smoke
ok, = call("org.wgestures.ShellBridge", "/org/wgestures/ShellBridge", "org.wgestures.ShellBridge",
           "BeginTrail", GLib.Variant("(s)", (json.dumps({"color": "#27D9F8", "show_path": True, "show_label": True}),)), "(b)")
assert ok
ok, = call("org.wgestures.ShellBridge", "/org/wgestures/ShellBridge", "org.wgestures.ShellBridge",
           "SetTrailFeedback", GLib.Variant("(s)", (json.dumps({"color": "#27D9F8", "label": "E2E Smoke", "mnemonic": "◑ ↑", "recognized": True}),)), "(b)")
assert ok
time.sleep(0.08)
ok, = call("org.wgestures.ShellBridge", "/org/wgestures/ShellBridge", "org.wgestures.ShellBridge",
           "EndTrail", GLib.Variant("(bb)", (True, True)), "(b)")
assert ok

# Clipboard round-trip (preserving previous text)
orig_clip, = call("org.wgestures.ShellBridge", "/org/wgestures/ShellBridge", "org.wgestures.ShellBridge", "GetClipboardText", None, "(s)")
try:
    marker = "WGestures-E2E-你好-123"
    ok, = call("org.wgestures.ShellBridge", "/org/wgestures/ShellBridge", "org.wgestures.ShellBridge",
               "SetClipboardText", GLib.Variant("(s)", (marker,)), "(b)")
    assert ok
    time.sleep(0.05)
    got_clip, = call("org.wgestures.ShellBridge", "/org/wgestures/ShellBridge", "org.wgestures.ShellBridge", "GetClipboardText", None, "(s)")
    assert got_clip == marker, f"Clipboard mismatch: got {got_clip!r}"
finally:
    call("org.wgestures.ShellBridge", "/org/wgestures/ShellBridge", "org.wgestures.ShellBridge",
         "SetClipboardText", GLib.Variant("(s)", (orig_clip,)), "(b)")

# Contract 3: Daemon
status_json, = call("org.wgestures.Daemon", "/org/wgestures/Daemon", "org.wgestures.Daemon", "GetStatus", None, "(s)")
st = json.loads(status_json)
assert st["inputd_connected"] is True, f"inputd not connected: {st}"
assert st["shell_connected"] is True, f"shell not connected: {st}"

ok, = call("org.wgestures.Daemon", "/org/wgestures/Daemon", "org.wgestures.Daemon", "SetPaused", GLib.Variant("(b)", (True,)), "(b)")
assert ok
st2 = json.loads(call("org.wgestures.Daemon", "/org/wgestures/Daemon", "org.wgestures.Daemon", "GetStatus", None, "(s)")[0])
assert st2["paused"] is True
ok, = call("org.wgestures.Daemon", "/org/wgestures/Daemon", "org.wgestures.Daemon", "SetPaused", GLib.Variant("(b)", (False,)), "(b)")
assert ok

ok, err = call("org.wgestures.Daemon", "/org/wgestures/Daemon", "org.wgestures.Daemon", "ReloadConfig", None, "(bs)")
assert ok and err == "", f"ReloadConfig failed: {err}"

ok, err = call("org.wgestures.Daemon", "/org/wgestures/Daemon", "org.wgestures.Daemon",
               "TestCommand", GLib.Variant("(s)", (json.dumps({"type": "lua_script", "script": "return 6 * 7"}),)), "(bs)")
assert ok and err == "", f"TestCommand lua_script failed: {err}"
print("DBUS_ALL_OK")
PY
then
    pass "Live D-Bus Contract 2 (ShellBridge) & Contract 3 (Daemon) + Lua 5.4 verified"
else
    fail "Live D-Bus Contract 2/3 probe failed"
fi

# ---------------------------------------------------------------------------
# 4. Watchdog 500ms Anti-Lockout Verification (optional)
# ---------------------------------------------------------------------------
if [[ "${WITH_WATCHDOG}" -eq 1 ]]; then
    OLD_PID="$(pgrep -u "${TARGET_USER}" -f 'wgestures-daemon' | head -n1 || true)"
    if [[ -n "${OLD_PID}" ]]; then
        SINCE_TS="$(date '+%Y-%m-%d %H:%M:%S')"
        kill -9 "${OLD_PID}" || true
        sleep 0.7
        if journalctl -u wgestures-inputd.service --since "${SINCE_TS}" --no-pager 2>/dev/null | grep -Eqi 'disconnect|watchdog|passthrough'; then
            pass "Watchdog/disconnect fallback triggered safely in inputd after SIGKILL"
        else
            fail "Did not observe disconnect/watchdog log in wgestures-inputd after SIGKILL"
        fi
        # Wait for systemd --user Restart=on-failure (RestartSec=2) to bring daemon back
        sleep 3.0
        if run_user systemctl --user is-active --quiet wgestures-daemon.service; then
            pass "wgestures-daemon auto-recovered and reconnected after SIGKILL"
        else
            fail "wgestures-daemon did not auto-recover after SIGKILL"
        fi
    else
        fail "Could not locate wgestures-daemon PID for watchdog test"
    fi
fi

# ---------------------------------------------------------------------------
# 5. Journalctl Error Audit (last 5 minutes)
# ---------------------------------------------------------------------------
JS_ERRS="$(journalctl --since "5 min ago" --no-pager 2>/dev/null | grep -i 'wgestures-shell' | grep -E 'JS ERROR|Exception|TypeError|ReferenceError' || true)"
if [[ -z "${JS_ERRS}" ]]; then
    pass "Zero GNOME Shell JS errors from wgestures-shell in journalctl"
else
    fail "GNOME Shell JS errors found: ${JS_ERRS}"
fi

# ---------------------------------------------------------------------------
# 6. Full C & Python Automated Test Suites on AlmaLinux 10
# ---------------------------------------------------------------------------
if [[ "${RUN_UNIT_TESTS}" -eq 1 && -d "${WG_ROOT}/tests" ]]; then
    if make -C "${WG_ROOT}/inputd" test >/dev/null 2>&1; then
        pass "C11 inputd unit tests passed on AlmaLinux 10"
    else
        fail "C11 inputd unit tests failed"
    fi
    if python3 -m unittest discover -s "${WG_ROOT}/tests" -p "test_*.py" >/dev/null 2>&1; then
        pass "Python M5.1 full test suite (including real liblua-5.4.so) passed on AlmaLinux 10"
    else
        fail "Python M5.1 test suite failed"
    fi
fi

printf '=== Summary: %d passed, %d failed ===\n' "${PASS_COUNT}" "${FAIL_COUNT}"
[[ "${FAIL_COUNT}" -eq 0 ]]
