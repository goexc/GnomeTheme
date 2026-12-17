#!/usr/bin/env bash
# WGestures for Linux — Mode A Least-Privilege Symmetric Installer
# Targets AlmaLinux 10 (GNOME 47-49 Wayland / GTK 4.16 / PipeWire)
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
PREFIX="/usr/local"
TARGET_USER="${WGESTURES_USER:-}"
SYSTEM_ONLY=0
NO_ENABLE=0
NO_GNOME_EXT=0

EXT_UUID="wgestures-shell@wgestures-linux"
SERVICE_USER="wgestures-input"
SERVICE_GROUP="wgestures-input"
SYSTEMD_SYSTEM_DIR="/etc/systemd/system"
UDEV_RULES_DIR="/etc/udev/rules.d"
MODULES_LOAD_FILE="/etc/modules-load.d/wgestures-inputd.conf"

usage() {
    cat <<'EOF'
Usage: sudo ./install.sh [OPTIONS]

Install WGestures for Linux using Mode A least-privilege isolation:
  - Builds & installs C11 wgestures-inputd under dedicated system account 'wgestures-input'
  - Installs udev rules (/dev/uinput + /dev/input/event* ACL) without adding desktop users to 'input'
  - Installs Python 3.12 daemon, GTK4 light-flat UI, original SVG assets & .desktop entry
  - Installs GNOME Shell 47-49 companion extension (session-modes=["user"] only)
  - Installs systemd --user wgestures-daemon.service (deduplicated from XDG autostart)

Options:
  --prefix DIR     Installation prefix (default: /usr/local)
  --user NAME      Target desktop username (default: $SUDO_USER or active graphical seat user)
  --system-only    Install system-wide files only; skip per-user systemd/extension setup
  --no-enable      Install files without starting/enabling systemd services or GNOME extension
  --no-gnome-ext   Skip installing and enabling the GNOME Shell companion extension (e.g. non-GNOME IPC compositors)
  -h, --help       Show this help message
EOF
}

log() {
    printf '[wgestures-install] %s\n' "$*"
}

warn() {
    printf '[wgestures-install] WARNING: %s\n' "$*" >&2
}

die() {
    printf '[wgestures-install] ERROR: %s\n' "$*" >&2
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
        --system-only)
            SYSTEM_ONLY=1
            shift
            ;;
        --no-enable)
            NO_ENABLE=1
            shift
            ;;
        --no-gnome-ext)
            NO_GNOME_EXT=1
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

[[ "${EUID}" -eq 0 ]] || die "Please run install.sh as root (e.g. sudo ./install.sh)"

BINDIR="${PREFIX}/bin"
LIBEXECDIR="${PREFIX}/libexec"
SHARE_DIR="${PREFIX}/share/wgestures-linux"
ICON_DIR="${PREFIX}/share/icons/hicolor/scalable/apps"
ICON_PATH="${ICON_DIR}/wgestures-linux.svg"
DESKTOP_DIR="${PREFIX}/share/applications"
DESKTOP_PATH="${DESKTOP_DIR}/org.wgestures.Linux.desktop"
SYS_EXT_DIR="${PREFIX}/share/gnome-shell/extensions/${EXT_UUID}"
SYS_USER_UNIT_DIR="/etc/systemd/user"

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

copy_tree_clean() {
    local src="$1"
    local dst="$2"
    rm -rf "${dst}"
    install -d -m 0755 "${dst}"
    cp -a "${src}/." "${dst}/"
    find "${dst}" -type d -name '__pycache__' -exec rm -rf {} + 2>/dev/null || true
    find "${dst}" -type f -name '*.pyc' -delete 2>/dev/null || true
}

# 0. Pre-flight check for required build & runtime tools
for cmd in gcc make python3 install sed; do
    command -v "${cmd}" >/dev/null 2>&1 || die "Required command '${cmd}' not found"
done

if [[ "${SYSTEM_ONLY}" -eq 0 ]]; then
    detect_target_user
fi

TARGET_UID=""
TARGET_GID=""
TARGET_HOME=""
if [[ "${SYSTEM_ONLY}" -eq 0 && -n "${TARGET_USER}" ]]; then
    id "${TARGET_USER}" >/dev/null 2>&1 || die "Target user '${TARGET_USER}' does not exist"
    TARGET_UID="$(id -u "${TARGET_USER}")"
    TARGET_GID="$(id -g "${TARGET_USER}")"
    TARGET_HOME="$(getent passwd "${TARGET_USER}" | cut -d: -f6)"
    [[ -d "${TARGET_HOME}" ]] || die "Home directory for '${TARGET_USER}' not found: ${TARGET_HOME}"
    log "Target desktop user: ${TARGET_USER} (uid=${TARGET_UID}, home=${TARGET_HOME})"
else
    log "Running in system-only mode (no per-user session activation)"
fi

# 1. Mode A least-privilege system account (never add desktop user to 'input' group!)
log "Ensuring dedicated system account '${SERVICE_USER}' (Mode A)..."
if ! getent group "${SERVICE_GROUP}" >/dev/null 2>&1; then
    groupadd --system "${SERVICE_GROUP}"
fi
if ! id -u "${SERVICE_USER}" >/dev/null 2>&1; then
    useradd --system \
        --no-create-home \
        --gid "${SERVICE_GROUP}" \
        --home-dir / \
        --shell /usr/sbin/nologin \
        --comment "WGestures Input Proxy Daemon" \
        "${SERVICE_USER}"
fi

# 2. Ensure kernel uinput module is loaded and persisted across reboots
log "Configuring uinput kernel module..."
install -d -m 0755 /etc/modules-load.d
printf 'uinput\n' > "${MODULES_LOAD_FILE}"
chmod 0644 "${MODULES_LOAD_FILE}"
modprobe uinput 2>/dev/null || warn "modprobe uinput failed (may be built-in or restricted)"

# 3. Compile and install C11 wgestures-inputd + udev rules + systemd system unit
log "Building and installing wgestures-inputd..."
make -C "${SCRIPT_DIR}/inputd"
make -C "${SCRIPT_DIR}/inputd" install \
    PREFIX="${PREFIX}" \
    LIBEXECDIR="${LIBEXECDIR}" \
    SYSTEMD_UNIT_DIR="${SYSTEMD_SYSTEM_DIR}" \
    UDEV_RULES_DIR="${UDEV_RULES_DIR}"

if command -v restorecon >/dev/null 2>&1; then
    restorecon -RF \
        "${LIBEXECDIR}/wgestures-inputd" \
        "${SYSTEMD_SYSTEM_DIR}/wgestures-inputd.service" \
        "${UDEV_RULES_DIR}/99-wgestures-inputd.rules" \
        "${MODULES_LOAD_FILE}" 2>/dev/null || true
fi

if command -v udevadm >/dev/null 2>&1; then
    log "Reloading udev rules for /dev/uinput and /dev/input/event*..."
    udevadm control --reload-rules || true
    udevadm trigger --action=change --subsystem-match=misc --sysname-match=uinput || true
    udevadm trigger --action=change --subsystem-match=input || true
    udevadm settle --timeout=5 || true
fi

if command -v systemctl >/dev/null 2>&1; then
    systemctl daemon-reload || true
    if [[ "${NO_ENABLE}" -eq 0 ]]; then
        log "Enabling and starting wgestures-inputd.service..."
        systemctl enable wgestures-inputd.service
        systemctl restart wgestures-inputd.service
    fi
fi

# 4. Install Python daemon, GTK4 UI, original SVG assets, icon & desktop entry
log "Installing Python daemon, GTK4 UI, and SVG assets to ${SHARE_DIR}..."
install -d -m 0755 "${BINDIR}" "${SHARE_DIR}/daemon" "${SHARE_DIR}/ui" "${ICON_DIR}" "${DESKTOP_DIR}"
copy_tree_clean "${SCRIPT_DIR}/daemon/wgestures_daemon" "${SHARE_DIR}/daemon/wgestures_daemon"
copy_tree_clean "${SCRIPT_DIR}/ui/wgestures_ui" "${SHARE_DIR}/ui/wgestures_ui"
copy_tree_clean "${SCRIPT_DIR}/assets" "${SHARE_DIR}/assets"

sed "s|^_INSTALLED_DAEMON_DIR = \"\"|_INSTALLED_DAEMON_DIR = \"${SHARE_DIR}/daemon\"|" \
    "${SCRIPT_DIR}/daemon/bin/wgestures-daemon" > "${BINDIR}/wgestures-daemon"
chmod 0755 "${BINDIR}/wgestures-daemon"
sed "s|^_INSTALLED_UI_DIR = \"\"|_INSTALLED_UI_DIR = \"${SHARE_DIR}/ui\"|" \
    "${SCRIPT_DIR}/ui/bin/wgestures-ui" > "${BINDIR}/wgestures-ui"
chmod 0755 "${BINDIR}/wgestures-ui"
install -m 0644 "${SCRIPT_DIR}/assets/icons/wgestures-logo.svg" "${ICON_PATH}"

sed \
    -e "s|@WGESTURES_UI_BIN@|${BINDIR}/wgestures-ui|g" \
    -e "s|@WGESTURES_ICON@|${ICON_PATH}|g" \
    "${SCRIPT_DIR}/assets/org.wgestures.Linux.desktop.tmpl" > "${DESKTOP_PATH}"
chmod 0644 "${DESKTOP_PATH}"

if command -v update-desktop-database >/dev/null 2>&1; then
    update-desktop-database "${DESKTOP_DIR}" 2>/dev/null || true
fi
if command -v gtk-update-icon-cache >/dev/null 2>&1; then
    gtk-update-icon-cache -q -t -f "${PREFIX}/share/icons/hicolor" 2>/dev/null || true
fi

# 5. Install GNOME Shell extension & systemd --user daemon service (deduplicated from XDG autostart)
if [[ "${SYSTEM_ONLY}" -eq 1 || -z "${TARGET_USER}" ]]; then
    if [[ "${NO_GNOME_EXT}" -eq 0 ]]; then
        log "Installing system-wide GNOME Shell extension & systemd user unit template..."
        copy_tree_clean "${SCRIPT_DIR}/shell-extension/${EXT_UUID}" "${SYS_EXT_DIR}"
    else
        log "Skipping system-wide GNOME Shell extension (--no-gnome-ext); installing systemd user unit template..."
    fi
    install -d -m 0755 "${SYS_USER_UNIT_DIR}"
    sed "s|@DAEMON_EXEC@|${BINDIR}/wgestures-daemon|g" \
        "${SCRIPT_DIR}/daemon/wgestures-daemon.service.in" > "${SYS_USER_UNIT_DIR}/wgestures-daemon.service"
    chmod 0644 "${SYS_USER_UNIT_DIR}/wgestures-daemon.service"
else
    USER_EXT_DIR="${TARGET_HOME}/.local/share/gnome-shell/extensions/${EXT_UUID}"
    USER_UNIT_DIR="${TARGET_HOME}/.config/systemd/user"
    USER_UNIT_FILE="${USER_UNIT_DIR}/wgestures-daemon.service"
    USER_AUTOSTART_DIR="${TARGET_HOME}/.config/autostart"
    USER_AUTOSTART_FILE="${USER_AUTOSTART_DIR}/wgestures-linux.desktop"

    if [[ "${NO_GNOME_EXT}" -eq 0 ]]; then
        log "Installing GNOME Shell extension to ${USER_EXT_DIR}..."
        install -d -m 0755 -o "${TARGET_USER}" -g "${TARGET_GID}" \
            "${TARGET_HOME}/.local" \
            "${TARGET_HOME}/.local/share" \
            "${TARGET_HOME}/.local/share/gnome-shell" \
            "${TARGET_HOME}/.local/share/gnome-shell/extensions"
        copy_tree_clean "${SCRIPT_DIR}/shell-extension/${EXT_UUID}" "${USER_EXT_DIR}"
        chown -R "${TARGET_USER}:${TARGET_GID}" "${USER_EXT_DIR}"
    else
        log "Skipping GNOME Shell extension installation (--no-gnome-ext)."
    fi

    log "Installing systemd --user service to ${USER_UNIT_FILE}..."
    install -d -m 0755 -o "${TARGET_USER}" -g "${TARGET_GID}" \
        "${TARGET_HOME}/.config" \
        "${TARGET_HOME}/.config/systemd" \
        "${USER_UNIT_DIR}"
    sed "s|@DAEMON_EXEC@|${BINDIR}/wgestures-daemon|g" \
        "${SCRIPT_DIR}/daemon/wgestures-daemon.service.in" > "${USER_UNIT_FILE}"
    chmod 0644 "${USER_UNIT_FILE}"
    chown "${TARGET_USER}:${TARGET_GID}" "${USER_UNIT_FILE}"

    if [[ "${NO_ENABLE}" -eq 0 ]]; then
        if [[ -S "/run/user/${TARGET_UID}/bus" ]] && run_as_target_user systemctl --user status >/dev/null 2>&1; then
            log "Enabling and starting wgestures-daemon.service for ${TARGET_USER}..."
            run_as_target_user systemctl --user daemon-reload
            run_as_target_user systemctl --user enable wgestures-daemon.service
            run_as_target_user systemctl --user restart wgestures-daemon.service
            # Deduplicate: remove XDG autostart when systemd --user manages login startup
            rm -f "${USER_AUTOSTART_FILE}"
        else
            warn "User systemd session bus not active for ${TARGET_USER}; installing XDG autostart fallback"
            install -d -m 0755 -o "${TARGET_USER}" -g "${TARGET_GID}" "${USER_AUTOSTART_DIR}"
            sed \
                -e "s|@WGESTURES_DAEMON_BIN@|${BINDIR}/wgestures-daemon|g" \
                -e "s|@WGESTURES_ICON@|${ICON_PATH}|g" \
                "${SCRIPT_DIR}/assets/wgestures-autostart.desktop.tmpl" > "${USER_AUTOSTART_FILE}"
            chmod 0644 "${USER_AUTOSTART_FILE}"
            chown "${TARGET_USER}:${TARGET_GID}" "${USER_AUTOSTART_FILE}"
        fi

        if [[ "${NO_GNOME_EXT}" -eq 0 && -S "/run/user/${TARGET_UID}/bus" ]] && command -v gnome-extensions >/dev/null 2>&1; then
            log "Enabling GNOME Shell extension ${EXT_UUID}..."
            if ! run_as_target_user LC_ALL=C gnome-extensions enable "${EXT_UUID}" 2>/dev/null; then
                # Pre-register UUID in gsettings so GNOME Shell activates it automatically on next login
                if command -v gsettings >/dev/null 2>&1; then
                    run_as_target_user python3 - "${EXT_UUID}" <<'PY' 2>/dev/null || true
import ast, subprocess, sys
uuid = sys.argv[1]
cur = subprocess.check_output(["gsettings", "get", "org.gnome.shell", "enabled-extensions"], text=True).strip()
if cur.startswith("@as"):
    exts = []
else:
    exts = list(ast.literal_eval(cur))
if uuid not in exts:
    exts.append(uuid)
    subprocess.run(["gsettings", "set", "org.gnome.shell", "enabled-extensions", repr(exts)], check=True)
PY
                fi
                warn "GNOME Shell has not yet indexed ${EXT_UUID}; pre-registered in enabled-extensions (will activate automatically on next login)"
            fi
        fi
    fi
fi

log "Installation complete!"
log "  - Input proxy : ${LIBEXECDIR}/wgestures-inputd (wgestures-inputd.service)"
log "  - Core daemon : ${BINDIR}/wgestures-daemon (wgestures-daemon.service)"
log "  - Settings UI : ${BINDIR}/wgestures-ui"
if [[ "${NO_GNOME_EXT}" -eq 0 ]]; then
    log "  - Shell bridge: ${EXT_UUID}"
else
    log "  - Shell bridge: skipped (--no-gnome-ext; native compositor IPC mode)"
fi
