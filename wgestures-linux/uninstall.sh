#!/usr/bin/env bash
# WGestures for Linux — 100% Symmetric Lossless Uninstaller
# Reverses every system & user artifact created by install.sh without damaging system config.
set -euo pipefail

PREFIX="/usr/local"
TARGET_USER="${WGESTURES_USER:-}"
PURGE_CONFIG=0
KEEP_ACCOUNT=0

EXT_UUID="wgestures-shell@wgestures-linux"
SERVICE_USER="wgestures-input"
SERVICE_GROUP="wgestures-input"
SYSTEMD_SYSTEM_DIR="/etc/systemd/system"
UDEV_RULES_DIR="/etc/udev/rules.d"
MODULES_LOAD_FILE="/etc/modules-load.d/wgestures-inputd.conf"

usage() {
    cat <<'EOF'
Usage: sudo ./uninstall.sh [OPTIONS]

Symmetrically remove WGestures for Linux installed by install.sh:
  - Stops and disables wgestures-daemon.service and wgestures-inputd.service
  - Disables and removes GNOME Shell extension wgestures-shell@wgestures-linux
  - Removes binaries, Python packages, SVG assets, .desktop entries, autostart & udev rules
  - Strips wgestures-input ACLs from /dev/input/event* and removes dedicated system account
  - Preserves ~/.config/wgestures-linux unless --purge is specified

Options:
  --prefix DIR       Installation prefix used during install (default: /usr/local)
  --user NAME        Target desktop username (default: $SUDO_USER or active graphical seat user)
  --purge            Also remove ~/.config/wgestures-linux user configuration
  --keep-account     Keep the wgestures-input system user/group
  -h, --help         Show this help message
EOF
}

log() {
    printf '[wgestures-uninstall] %s\n' "$*"
}

warn() {
    printf '[wgestures-uninstall] WARNING: %s\n' "$*" >&2
}

die() {
    printf '[wgestures-uninstall] ERROR: %s\n' "$*" >&2
    exit 1
}

while [[ $# -gt 0 ]]; do
    case "$1" in
        --prefix)
            [[ $# -ge 2 ]] || die "--prefix requires a directory argument"
            PREFIX="$2"
            shift 2
            ;;
        --user)
            [[ $# -ge 2 ]] || die "--user requires a username argument"
            TARGET_USER="$2"
            shift 2
            ;;
        --purge)
            PURGE_CONFIG=1
            shift
            ;;
        --keep-account)
            KEEP_ACCOUNT=1
            shift
            ;;
        -h|--help)
            usage
            exit 0
            ;;
        *)
            die "Unknown option: $1 (use --help)"
            ;;
    esac
done

[[ "${EUID}" -eq 0 ]] || die "Please run uninstall.sh as root (e.g. sudo ./uninstall.sh)"

BINDIR="${PREFIX}/bin"
LIBEXECDIR="${PREFIX}/libexec"
SHARE_DIR="${PREFIX}/share/wgestures-linux"
ICON_DIR="${PREFIX}/share/icons/hicolor/scalable/apps"
ICON_PATH="${ICON_DIR}/wgestures-linux.svg"
DESKTOP_DIR="${PREFIX}/share/applications"
DESKTOP_PATH="${DESKTOP_DIR}/org.wgestures.Linux.desktop"
SYS_EXT_DIR="${PREFIX}/share/gnome-shell/extensions/${EXT_UUID}"
SYS_USER_UNIT_FILE="/etc/systemd/user/wgestures-daemon.service"

detect_target_user() {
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
            local user_class u
            user_class="$(sed -n 's/^CLASS=//p' "/run/systemd/sessions/${sid}" | head -n1)"
            u="$(sed -n 's/^USER=//p' "/run/systemd/sessions/${sid}" | head -n1)"
            if [[ "${user_class}" != "greeter" && -n "${u}" && "${u}" != "root" ]]; then
                TARGET_USER="${u}"
                return 0
            fi
        fi
    fi
    TARGET_USER=""
}

run_as_target_user() {
    runuser -u "${TARGET_USER}" -- env \
        HOME="${TARGET_HOME}" \
        XDG_RUNTIME_DIR="/run/user/${TARGET_UID}" \
        DBUS_SESSION_BUS_ADDRESS="unix:path=/run/user/${TARGET_UID}/bus" \
        "$@"
}

detect_target_user
TARGET_UID=""
TARGET_HOME=""
if [[ -n "${TARGET_USER}" ]] && id "${TARGET_USER}" >/dev/null 2>&1; then
    TARGET_UID="$(id -u "${TARGET_USER}")"
    TARGET_HOME="$(getent passwd "${TARGET_USER}" | cut -d: -f6)"
fi

# 1. Stop & remove per-user daemon, autostart, GNOME Shell extension, and optional config
if [[ -n "${TARGET_USER}" && -d "${TARGET_HOME}" ]]; then
    log "Cleaning per-user components for ${TARGET_USER}..."
    USER_EXT_DIR="${TARGET_HOME}/.local/share/gnome-shell/extensions/${EXT_UUID}"
    USER_UNIT_FILE="${TARGET_HOME}/.config/systemd/user/wgestures-daemon.service"
    USER_AUTOSTART_FILE="${TARGET_HOME}/.config/autostart/wgestures-linux.desktop"
    USER_DESKTOP_FILE="${TARGET_HOME}/.local/share/applications/org.wgestures.Linux.desktop"
    USER_CONFIG_DIR="${TARGET_HOME}/.config/wgestures-linux"

    if [[ -S "/run/user/${TARGET_UID}/bus" ]]; then
        run_as_target_user systemctl --user disable --now wgestures-daemon.service 2>/dev/null || true
        if command -v gnome-extensions >/dev/null 2>&1; then
            run_as_target_user LC_ALL=C gnome-extensions disable "${EXT_UUID}" 2>/dev/null || true
        fi
        if command -v gsettings >/dev/null 2>&1; then
            run_as_target_user python3 - "${EXT_UUID}" <<'PY' 2>/dev/null || true
import ast, subprocess, sys
uuid = sys.argv[1]
cur = subprocess.check_output(["gsettings", "get", "org.gnome.shell", "enabled-extensions"], text=True).strip()
if not cur.startswith("@as"):
    exts = list(ast.literal_eval(cur))
    if uuid in exts:
        exts = [e for e in exts if e != uuid]
        subprocess.run(["gsettings", "set", "org.gnome.shell", "enabled-extensions", repr(exts)], check=True)
PY
        fi
    fi

    # Terminate any standalone user daemon or UI instances cleanly
    pkill -u "${TARGET_USER}" -f 'wgestures-daemon' 2>/dev/null || true
    pkill -u "${TARGET_USER}" -f 'wgestures-ui' 2>/dev/null || true

    rm -f "${USER_UNIT_FILE}"
    rm -f "${USER_AUTOSTART_FILE}"
    rm -f "${USER_DESKTOP_FILE}"
    rm -rf "${USER_EXT_DIR}"

    if [[ -S "/run/user/${TARGET_UID}/bus" ]]; then
        run_as_target_user systemctl --user daemon-reload 2>/dev/null || true
    fi

    if [[ "${PURGE_CONFIG}" -eq 1 ]]; then
        log "Purging user configuration directory ${USER_CONFIG_DIR}..."
        rm -rf "${USER_CONFIG_DIR}"
    elif [[ -d "${USER_CONFIG_DIR}" ]]; then
        log "Preserving user configuration in ${USER_CONFIG_DIR} (pass --purge to delete)."
    fi
fi

# 2. Stop & remove system wgestures-inputd service, udev rule, modules-load, and binary
log "Stopping and removing wgestures-inputd.service..."
if command -v systemctl >/dev/null 2>&1; then
    systemctl disable --now wgestures-inputd.service 2>/dev/null || true
fi

rm -f "${SYSTEMD_SYSTEM_DIR}/wgestures-inputd.service"
rm -f "${SYS_USER_UNIT_FILE}"
rm -f "${UDEV_RULES_DIR}/99-wgestures-inputd.rules"
rm -f "${MODULES_LOAD_FILE}"
rm -f "${LIBEXECDIR}/wgestures-inputd"
rm -rf /run/wgestures

if command -v systemctl >/dev/null 2>&1; then
    systemctl daemon-reload || true
fi

# Clean ACL entries on /dev/input/event* before removing the dedicated group
if command -v setfacl >/dev/null 2>&1 && getent group "${SERVICE_GROUP}" >/dev/null 2>&1; then
    setfacl -x "g:${SERVICE_GROUP}" /dev/input/event* 2>/dev/null || true
fi

# 3. Remove installed binaries, Python packages, assets, icon, desktop entry, and system extension
log "Removing installed binaries, packages, assets, and desktop integration..."
rm -f "${BINDIR}/wgestures-daemon"
rm -f "${BINDIR}/wgestures-ui"
rm -rf "${SHARE_DIR}"
rm -f "${ICON_PATH}"
rm -f "${DESKTOP_PATH}"
rm -rf "${SYS_EXT_DIR}"

if command -v update-desktop-database >/dev/null 2>&1 && [[ -d "${DESKTOP_DIR}" ]]; then
    update-desktop-database "${DESKTOP_DIR}" 2>/dev/null || true
fi
if command -v gtk-update-icon-cache >/dev/null 2>&1 && [[ -d "${PREFIX}/share/icons/hicolor" ]]; then
    gtk-update-icon-cache -q -t -f "${PREFIX}/share/icons/hicolor" 2>/dev/null || true
fi

# 4. Reload udev rules & restore default permissions on /dev/uinput and /dev/input/event*
if command -v udevadm >/dev/null 2>&1; then
    log "Reloading udev rules..."
    udevadm control --reload-rules || true
    udevadm trigger --action=change --subsystem-match=misc --sysname-match=uinput || true
    udevadm trigger --action=change --subsystem-match=input || true
    udevadm settle --timeout=5 || true
fi

# 5. Remove dedicated Mode A system account (only if safe and no extra members exist)
if [[ "${KEEP_ACCOUNT}" -eq 0 ]]; then
    if id -u "${SERVICE_USER}" >/dev/null 2>&1; then
        if pgrep -u "${SERVICE_USER}" >/dev/null 2>&1; then
            warn "Processes still running as ${SERVICE_USER}; skipping userdel"
        else
            log "Removing system user '${SERVICE_USER}'..."
            userdel "${SERVICE_USER}" 2>/dev/null || warn "Could not remove user ${SERVICE_USER}"
        fi
    fi
    if getent group "${SERVICE_GROUP}" >/dev/null 2>&1; then
        members="$(getent group "${SERVICE_GROUP}" | awk -F: '{print $4}')"
        if [[ -z "${members}" ]]; then
            log "Removing system group '${SERVICE_GROUP}'..."
            groupdel "${SERVICE_GROUP}" 2>/dev/null || warn "Could not remove group ${SERVICE_GROUP}"
        else
            warn "Group '${SERVICE_GROUP}' still has members (${members}); keeping group"
        fi
    fi
fi

log "Uninstall complete! System cleanly restored."
