#!/usr/bin/env bash
set -euo pipefail

# Aero7 Glass Suite Clean Rollback / Uninstaller for AlmaLinux 10
TARGET_USER="${SUDO_USER:-${USER:-$(id -un)}}"
SELECTIVE=0
REMOVE_THEME=1
REMOVE_GNOME_EXT=1
REMOVE_APPS=1
RESTORE_DEFAULT_MIME=1
EXPLICIT_REMOVE_THEME=0
EXPLICIT_REMOVE_GNOME_EXT=0
EXPLICIT_REMOVE_APPS=0
RESTORE_GDM=0
FORCE_RESTORE_GDM=0
RESTORE_POTPLAYER_MIME=0
REMOVE_AERO7_DWM=0
AERO7_DWM_PREFIX="${AERO7_DWM_PREFIX:-/usr/local}"
AERO7_DWM_SYSDIR="${AERO7_DWM_SYSDIR:-/usr}"

UNINSTALL_USAGE="Usage: $0 [--user <username>] [--selective] [--remove-theme|--no-theme] [--remove-gnome-ext|--no-gnome-ext] [--remove-apps|--no-apps] [--restore-gdm] [--force] [--restore-potplayer-mime] [--remove-aero7-dwm] [--aero7-dwm-prefix <dir>] [--aero7-dwm-sysdir <dir>]"

while [[ $# -gt 0 ]]; do
  case "$1" in
    -h|--help)
      echo "${UNINSTALL_USAGE}"
      exit 0
      ;;
    --user)
      if [[ $# -lt 2 || -z "${2:-}" ]]; then
        echo "[ERROR] --user requires a username argument." >&2
        echo "${UNINSTALL_USAGE}" >&2
        exit 1
      fi
      TARGET_USER="$2"
      shift 2
      ;;
    --selective)
      SELECTIVE=1
      shift
      ;;
    --remove-theme)
      EXPLICIT_REMOVE_THEME=1
      REMOVE_THEME=1
      shift
      ;;
    --no-theme)
      REMOVE_THEME=0
      shift
      ;;
    --remove-gnome-ext)
      EXPLICIT_REMOVE_GNOME_EXT=1
      REMOVE_GNOME_EXT=1
      shift
      ;;
    --no-gnome-ext)
      REMOVE_GNOME_EXT=0
      shift
      ;;
    --remove-apps)
      EXPLICIT_REMOVE_APPS=1
      REMOVE_APPS=1
      RESTORE_DEFAULT_MIME=1
      shift
      ;;
    --no-apps)
      REMOVE_APPS=0
      RESTORE_DEFAULT_MIME=0
      shift
      ;;
    --restore-gdm)
      RESTORE_GDM=1
      shift
      ;;
    --force)
      FORCE_RESTORE_GDM=1
      shift
      ;;
    --restore-potplayer-mime)
      RESTORE_POTPLAYER_MIME=1
      shift
      ;;
    --remove-aero7-dwm|--with-aero7-dwm|--uninstall-aero7-dwm)
      REMOVE_AERO7_DWM=1
      shift
      ;;
    --aero7-dwm-prefix)
      if [[ $# -lt 2 || -z "${2:-}" ]]; then
        echo "[ERROR] --aero7-dwm-prefix requires a directory argument." >&2
        echo "${UNINSTALL_USAGE}" >&2
        exit 1
      fi
      AERO7_DWM_PREFIX="$2"
      shift 2
      ;;
    --aero7-dwm-prefix=*)
      AERO7_DWM_PREFIX="${1#*=}"
      if [[ -z "${AERO7_DWM_PREFIX}" ]]; then
        echo "[ERROR] --aero7-dwm-prefix requires a directory argument." >&2
        echo "${UNINSTALL_USAGE}" >&2
        exit 1
      fi
      shift
      ;;
    --aero7-dwm-sysdir)
      if [[ $# -lt 2 || -z "${2:-}" ]]; then
        echo "[ERROR] --aero7-dwm-sysdir requires a directory argument." >&2
        echo "${UNINSTALL_USAGE}" >&2
        exit 1
      fi
      AERO7_DWM_SYSDIR="$2"
      shift 2
      ;;
    --aero7-dwm-sysdir=*)
      AERO7_DWM_SYSDIR="${1#*=}"
      if [[ -z "${AERO7_DWM_SYSDIR}" ]]; then
        echo "[ERROR] --aero7-dwm-sysdir requires a directory argument." >&2
        echo "${UNINSTALL_USAGE}" >&2
        exit 1
      fi
      shift
      ;;
    *)
      echo "${UNINSTALL_USAGE}" >&2
      exit 1
      ;;
  esac
done

if [[ "${SELECTIVE}" -eq 1 ]]; then
  REMOVE_THEME="${EXPLICIT_REMOVE_THEME}"
  REMOVE_GNOME_EXT="${EXPLICIT_REMOVE_GNOME_EXT}"
  REMOVE_APPS="${EXPLICIT_REMOVE_APPS}"
  RESTORE_DEFAULT_MIME="${EXPLICIT_REMOVE_APPS}"
fi

TARGET_UID="$(id -u "$TARGET_USER")"
TARGET_GROUP="$(id -gn "$TARGET_USER" 2>/dev/null || echo "$TARGET_USER")"
TARGET_HOME="$(getent passwd "$TARGET_USER" | cut -d: -f6)"
if [[ -z "$TARGET_HOME" || ! -d "$TARGET_HOME" || "$TARGET_HOME" == "/" ]]; then
  echo "[ERROR] Invalid or non-existent home directory for user '${TARGET_USER}': '${TARGET_HOME}'" >&2
  exit 1
fi
EXT_UUID="aero7-glass@aero7-theme"

run_as_user() {
  if [[ "$(id -un)" == "$TARGET_USER" ]]; then
    XDG_RUNTIME_DIR="${XDG_RUNTIME_DIR:-/run/user/${TARGET_UID}}" \
    DBUS_SESSION_BUS_ADDRESS="${DBUS_SESSION_BUS_ADDRESS:-unix:path=/run/user/${TARGET_UID}/bus}" \
    bash -c "$*"
  elif command -v runuser >/dev/null 2>&1; then
    runuser -u "${TARGET_USER}" -- env \
      XDG_RUNTIME_DIR="/run/user/${TARGET_UID}" \
      DBUS_SESSION_BUS_ADDRESS="unix:path=/run/user/${TARGET_UID}/bus" \
      bash -c "$*"
  else
    su -s /bin/bash "$TARGET_USER" -c "XDG_RUNTIME_DIR=/run/user/${TARGET_UID} DBUS_SESSION_BUS_ADDRESS=unix:path=/run/user/${TARGET_UID}/bus $*"
  fi
}

echo "[Aero7-Glass] Rolling back user '${TARGET_USER}' to AlmaLinux defaults..."

USER_SCHEMAS_DIR="${TARGET_HOME}/.local/share/glib-2.0/schemas"

if [[ -S "/run/user/${TARGET_UID}/bus" ]]; then
  if [[ "${REMOVE_GNOME_EXT}" -eq 1 ]]; then
    run_as_user "gnome-extensions disable '${EXT_UUID}'" || true
    run_as_user "gnome-extensions enable background-logo@fedorahosted.org" 2>/dev/null || true
    run_as_user "gnome-extensions enable desktop-icons@gnome-shell-extensions.gcampax.github.com" 2>/dev/null || true
    run_as_user "gsettings reset org.gnome.desktop.interface enable-hot-corners" || true
    run_as_user "gsettings reset org.gnome.desktop.wm.keybindings switch-applications" || true
    run_as_user "gsettings reset org.gnome.desktop.wm.keybindings switch-applications-backward" || true
    USER_THEME_SCHEMA="/usr/share/gnome-shell/extensions/user-theme@gnome-shell-extensions.gcampax.github.com/schemas"
    if [[ -d "${USER_THEME_SCHEMA}" ]]; then
      run_as_user "gsettings --schemadir '${USER_THEME_SCHEMA}' reset org.gnome.shell.extensions.user-theme name" 2>/dev/null || true
    else
      run_as_user "gsettings reset org.gnome.shell.extensions.user-theme name" 2>/dev/null || true
    fi
  fi
  if [[ "${REMOVE_THEME}" -eq 1 ]]; then
    run_as_user "gsettings reset org.gnome.desktop.interface color-scheme" || true
    run_as_user "gsettings reset org.gnome.desktop.interface gtk-theme" || true
    run_as_user "gsettings reset org.gnome.desktop.interface icon-theme" || true
    run_as_user "gsettings reset org.gnome.desktop.interface cursor-theme" || true
    run_as_user "gsettings reset org.gnome.desktop.interface cursor-size" || true
    run_as_user "gsettings reset org.gnome.desktop.interface font-name" || true
    run_as_user "gsettings reset org.gnome.desktop.interface document-font-name" 2>/dev/null || true
    run_as_user "gsettings reset org.gnome.desktop.interface monospace-font-name" 2>/dev/null || true
    run_as_user "gsettings reset org.gnome.desktop.interface text-scaling-factor" 2>/dev/null || true
    run_as_user "gsettings reset org.gnome.desktop.interface font-antialiasing" || true
    run_as_user "gsettings reset org.gnome.desktop.interface font-hinting" || true
    run_as_user "gsettings reset org.gnome.desktop.wm.preferences button-layout" || true
    run_as_user "gsettings reset org.gnome.desktop.background picture-uri" || true
    run_as_user "gsettings reset org.gnome.desktop.background picture-uri-dark" || true
    run_as_user "gsettings reset org.gnome.desktop.background picture-options" || true
    run_as_user "gsettings reset org.gnome.desktop.screensaver picture-uri" || true
    run_as_user "gsettings reset org.gnome.desktop.sound theme-name" 2>/dev/null || true
    run_as_user "gsettings reset org.gnome.desktop.sound event-sounds" 2>/dev/null || true
    run_as_user "gsettings reset org.gnome.desktop.sound input-feedback-sounds" 2>/dev/null || true
    run_as_user "gsettings reset org.gnome.mutter experimental-features" 2>/dev/null || true
    AERO7_EXT_SCHEMA="${TARGET_HOME}/.local/share/gnome-shell/extensions/${EXT_UUID}/schemas"
    if [[ -d "${AERO7_EXT_SCHEMA}" ]]; then
      run_as_user "gsettings --schemadir '${AERO7_EXT_SCHEMA}' reset org.gnome.shell.extensions.aero7-glass taskbar-height" 2>/dev/null || true
      run_as_user "gsettings --schemadir '${AERO7_EXT_SCHEMA}' reset org.gnome.shell.extensions.aero7-glass ui-scale-factor" 2>/dev/null || true
    elif [[ -d "${USER_SCHEMAS_DIR}" ]]; then
      run_as_user "gsettings --schemadir '${USER_SCHEMAS_DIR}' reset org.gnome.shell.extensions.aero7-glass taskbar-height" 2>/dev/null || true
      run_as_user "gsettings --schemadir '${USER_SCHEMAS_DIR}' reset org.gnome.shell.extensions.aero7-glass ui-scale-factor" 2>/dev/null || true
    fi
  fi
  if [[ "${REMOVE_APPS}" -eq 1 && "${RESTORE_DEFAULT_MIME}" -eq 1 ]]; then
    run_as_user "gio mime inode/directory org.gnome.Nautilus.desktop" 2>/dev/null || run_as_user "xdg-mime default org.gnome.Nautilus.desktop inode/directory" 2>/dev/null || true
    run_as_user "gio mime x-scheme-handler/trash org.gnome.Nautilus.desktop" 2>/dev/null || true
    run_as_user "gio mime text/plain org.gnome.TextEditor.desktop" 2>/dev/null || true
    for mt in image/png image/jpeg image/webp image/gif image/bmp image/svg+xml; do
      run_as_user "gio mime ${mt} org.gnome.Loupe.desktop" 2>/dev/null || true
    done
    for mt in font/ttf font/otf font/collection application/x-font-ttf application/x-font-otf; do
      run_as_user "gio mime ${mt} org.gnome.font-viewer.desktop" 2>/dev/null || true
    done
  fi
  # Symmetrically restore PotPlayer video MIME defaults only when requested and currently bound to PotPlayer
  # (never uninstalls or modifies standalone potplayer-linux files)
  if [[ "${RESTORE_POTPLAYER_MIME}" -eq 1 ]]; then
    STOCK_VIDEO_DESKTOP=""
    for cand in org.gnome.Showtime.desktop org.gnome.Totem.desktop; do
      if [[ -f "/usr/share/applications/${cand}" ]]; then
        STOCK_VIDEO_DESKTOP="${cand}"
        break
      fi
    done
    for mt in video/mp4 video/x-matroska video/webm video/x-msvideo; do
      CUR_VIDEO_HANDLER="$(run_as_user "gio mime ${mt}" 2>/dev/null | head -n 1 || true)"
      CUR_XDG_HANDLER="$(run_as_user "xdg-mime query default ${mt}" 2>/dev/null || true)"
      if [[ "${CUR_VIDEO_HANDLER}" == *"org.potplayer.Linux.desktop"* || "${CUR_XDG_HANDLER}" == "org.potplayer.Linux.desktop" ]]; then
        if [[ -n "${STOCK_VIDEO_DESKTOP}" ]]; then
          run_as_user "gio mime ${mt} ${STOCK_VIDEO_DESKTOP}" 2>/dev/null || run_as_user "xdg-mime default ${STOCK_VIDEO_DESKTOP} ${mt}" 2>/dev/null || true
        elif [[ -f "${TARGET_HOME}/.config/mimeapps.list" ]]; then
          python3 - "${TARGET_HOME}/.config/mimeapps.list" "${mt}" <<'PY' || true
import pathlib, sys
p, mt = pathlib.Path(sys.argv[1]), sys.argv[2]
lines = p.read_text(encoding="utf-8", errors="ignore").splitlines(keepends=True)
out = [ln for ln in lines if not (ln.strip().startswith(f"{mt}=") and "org.potplayer.Linux.desktop" in ln)]
p.write_text("".join(out), encoding="utf-8")
PY
          if [[ "$(id -u)" -eq 0 ]]; then
            chown "${TARGET_USER}:${TARGET_GROUP}" "${TARGET_HOME}/.config/mimeapps.list" 2>/dev/null || true
          fi
        fi
      fi
    done
  fi
  if [[ "${REMOVE_GNOME_EXT}" -eq 1 || "${REMOVE_APPS}" -eq 1 ]]; then
  FAV_BACKUP="${TARGET_HOME}/.config/aero7-glass/pre-install-favorite-apps.txt"
  if [[ -f "${FAV_BACKUP}" ]]; then
    if ! python3 - "${TARGET_USER}" "${TARGET_UID}" "${FAV_BACKUP}" <<'PY'
import ast, os, pwd, re, shlex, shutil, subprocess, sys
user, uid, backup_path = sys.argv[1], sys.argv[2], sys.argv[3]
def gset_env():
    env = os.environ.copy()
    env.setdefault("XDG_RUNTIME_DIR", f"/run/user/{uid}")
    env.setdefault("DBUS_SESSION_BUS_ADDRESS", f"unix:path=/run/user/{uid}/bus")
    return env
def gset_cmd(args):
    try:
        cur_user = pwd.getpwuid(os.geteuid()).pw_name
    except KeyError:
        cur_user = ""
    if os.geteuid() != 0 or cur_user == user:
        return ["gsettings", *args]
    env_args = [f"XDG_RUNTIME_DIR=/run/user/{uid}", f"DBUS_SESSION_BUS_ADDRESS=unix:path=/run/user/{uid}/bus"]
    if shutil.which("runuser"):
        return ["runuser", "-u", user, "--", "env", *env_args, "gsettings", *args]
    return ["su", "-s", "/bin/bash", user, "-c", " ".join(env_args + ["gsettings"] + [shlex.quote(a) for a in args])]
try:
    with open(backup_path, encoding="utf-8") as fh:
        raw = fh.read().strip()
    if not raw:
        raise ValueError("empty favorite-apps snapshot")
    if raw.startswith("@as"):
        val = "@as []"
    else:
        parsed = ast.literal_eval(raw)
        if not isinstance(parsed, list) or not all(isinstance(x, str) and re.fullmatch(r"[A-Za-z0-9._:@+-]+", x) for x in parsed):
            raise ValueError("invalid favorite-apps snapshot")
        val = "[" + ", ".join(f"'{e}'" for e in parsed) + "]"
    subprocess.check_call(gset_cmd(["set", "org.gnome.shell", "favorite-apps", val]), env=gset_env())
except Exception:
    sys.exit(1)
PY
    then
      run_as_user "gsettings reset org.gnome.shell favorite-apps" 2>/dev/null || true
    fi
  elif [[ "${REMOVE_GNOME_EXT}" -eq 1 ]]; then
    run_as_user "gsettings reset org.gnome.shell favorite-apps" 2>/dev/null || true
  fi
  fi
fi

if [[ "${REMOVE_THEME}" -eq 1 && "${REMOVE_GNOME_EXT}" -eq 1 && "${REMOVE_APPS}" -eq 1 ]]; then
rm -f \
  "${TARGET_HOME}/.config/aero7-glass/pre-install-favorite-apps.txt" \
  "${TARGET_HOME}/.config/aero7-glass/.release-version"

rm -rf \
  "${TARGET_HOME}/.themes/Aero7-Glass" \
  "${TARGET_HOME}/.local/share/icons/Aero7-Glass" \
  "${TARGET_HOME}/.local/share/icons/Aero7-Cursors" \
  "${TARGET_HOME}/.local/share/icons/Aero7-Cursors-Large" \
  "${TARGET_HOME}/.local/share/icons/Aero7-Cursors-XL" \
  "${TARGET_HOME}/.icons/Aero7-Cursors" \
  "${TARGET_HOME}/.icons/Aero7-Cursors-Large" \
  "${TARGET_HOME}/.icons/Aero7-Cursors-XL" \
  "${TARGET_HOME}/.local/share/backgrounds/aero7-glass" \
  "${TARGET_HOME}/.local/share/fonts/aero7-win7" \
  "${TARGET_HOME}/.config/environment.d/90-aero7-fonts.conf" \
  "${TARGET_HOME}/.local/share/sounds/Aero7-Sounds" \
  "${TARGET_HOME}/.local/share/sounds/Aero7-Sounds-Cityscape" \
  "${TARGET_HOME}/.local/share/sounds/Aero7-Sounds-Characters" \
  "${TARGET_HOME}/.local/share/sounds/Aero7-Sounds-Landscape" \
  "${TARGET_HOME}/.local/share/sounds/Aero7-Sounds-Garden" \
  "${TARGET_HOME}/.local/share/sounds/Aero7-Sounds-Afternoon" \
  "${TARGET_HOME}/.local/share/sounds/Aero7-Sounds-Calligraphy" \
  "${TARGET_HOME}/.config/autostart/aero7-login-sound.desktop" \
  "${TARGET_HOME}/.config/autostart/aero7-gadgets-restore.desktop" \
  "${TARGET_HOME}/.local/share/aero7-avatars" \
  "${TARGET_HOME}/.local/share/aero7-glass" \
  "${TARGET_HOME}/.local/share/gnome-shell/extensions/${EXT_UUID}" \
  "${TARGET_HOME}/.local/share/aero7-explorer" \
  "${TARGET_HOME}/.local/share/aero7-taskmgr" \
  "${TARGET_HOME}/.local/share/aero7-apps" \
  "${TARGET_HOME}/.local/bin/aero7-explorer" \
  "${TARGET_HOME}/.local/bin/aero7-taskmgr" \
  "${TARGET_HOME}/.local/bin/aero7-photoviewer" \
  "${TARGET_HOME}/.local/bin/aero7-calc" \
  "${TARGET_HOME}/.local/bin/aero7-notepad" \
  "${TARGET_HOME}/.local/bin/aero7-run" \
  "${TARGET_HOME}/.local/bin/aero7-control-panel" \
  "${TARGET_HOME}/.local/bin/aero7-gadgets" \
  "${TARGET_HOME}/.local/bin/aero7-snipping" \
  "${TARGET_HOME}/.local/bin/aero7-shutdown" \
  "${TARGET_HOME}/.local/bin/aero7-cmd" \
  "${TARGET_HOME}/.local/bin/aero7-fontview" \
  "${TARGET_HOME}/.local/share/applications/org.aero7.Explorer.desktop" \
  "${TARGET_HOME}/.local/share/applications/org.aero7.TaskManager.desktop" \
  "${TARGET_HOME}/.local/share/applications/org.aero7.TaskMgr.desktop" \
  "${TARGET_HOME}/.local/share/applications/org.aero7.PhotoViewer.desktop" \
  "${TARGET_HOME}/.local/share/applications/org.aero7.Calculator.desktop" \
  "${TARGET_HOME}/.local/share/applications/org.aero7.Notepad.desktop" \
  "${TARGET_HOME}/.local/share/applications/org.aero7.Run.desktop" \
  "${TARGET_HOME}/.local/share/applications/org.aero7.ControlPanel.desktop" \
  "${TARGET_HOME}/.local/share/applications/org.aero7.Gadgets.desktop" \
  "${TARGET_HOME}/.local/share/applications/org.aero7.SnippingTool.desktop" \
  "${TARGET_HOME}/.local/share/applications/org.aero7.Shutdown.desktop" \
  "${TARGET_HOME}/.local/share/applications/org.aero7.CommandPrompt.desktop" \
  "${TARGET_HOME}/.local/share/applications/org.aero7.FontViewer.desktop"

# Symmetrically sweep any additional Aero7-Sounds* theme directories
rm -rf "${TARGET_HOME}/.local/share/sounds"/Aero7-Sounds*
else
  if [[ "${REMOVE_THEME}" -eq 1 ]]; then
    rm -rf "${TARGET_HOME}/.themes/Aero7-Glass" "${TARGET_HOME}/.local/share/icons/Aero7-Glass" "${TARGET_HOME}/.local/share/icons/Aero7-Cursors" "${TARGET_HOME}/.local/share/icons/Aero7-Cursors-Large" "${TARGET_HOME}/.local/share/icons/Aero7-Cursors-XL" "${TARGET_HOME}/.icons/Aero7-Cursors" "${TARGET_HOME}/.icons/Aero7-Cursors-Large" "${TARGET_HOME}/.icons/Aero7-Cursors-XL" "${TARGET_HOME}/.local/share/backgrounds/aero7-glass" "${TARGET_HOME}/.local/share/fonts/aero7-win7" "${TARGET_HOME}/.config/environment.d/90-aero7-fonts.conf" "${TARGET_HOME}/.config/autostart/aero7-login-sound.desktop" "${TARGET_HOME}/.local/share/aero7-avatars" "${TARGET_HOME}/.local/share/aero7-glass"
    rm -rf "${TARGET_HOME}/.local/share/sounds"/Aero7-Sounds*
  fi
  if [[ "${REMOVE_GNOME_EXT}" -eq 1 ]]; then
    rm -f "${TARGET_HOME}/.config/aero7-glass/pre-install-favorite-apps.txt"
    rm -rf "${TARGET_HOME}/.local/share/gnome-shell/extensions/${EXT_UUID}"
  fi
  if [[ "${REMOVE_APPS}" -eq 1 ]]; then
    rm -f "${TARGET_HOME}/.config/aero7-glass/pre-install-favorite-apps.txt" "${TARGET_HOME}/.config/autostart/aero7-gadgets-restore.desktop"
    rm -rf "${TARGET_HOME}/.local/share/aero7-explorer" "${TARGET_HOME}/.local/share/aero7-taskmgr" "${TARGET_HOME}/.local/share/aero7-apps"
    rm -f "${TARGET_HOME}/.local/bin/aero7-explorer" "${TARGET_HOME}/.local/bin/aero7-taskmgr" "${TARGET_HOME}/.local/bin/aero7-photoviewer" "${TARGET_HOME}/.local/bin/aero7-calc" "${TARGET_HOME}/.local/bin/aero7-notepad" "${TARGET_HOME}/.local/bin/aero7-run" "${TARGET_HOME}/.local/bin/aero7-control-panel" "${TARGET_HOME}/.local/bin/aero7-gadgets" "${TARGET_HOME}/.local/bin/aero7-snipping" "${TARGET_HOME}/.local/bin/aero7-shutdown" "${TARGET_HOME}/.local/bin/aero7-cmd" "${TARGET_HOME}/.local/bin/aero7-fontview"
    rm -f "${TARGET_HOME}/.local/share/applications/org.aero7.Explorer.desktop" "${TARGET_HOME}/.local/share/applications/org.aero7.TaskManager.desktop" "${TARGET_HOME}/.local/share/applications/org.aero7.TaskMgr.desktop" "${TARGET_HOME}/.local/share/applications/org.aero7.PhotoViewer.desktop" "${TARGET_HOME}/.local/share/applications/org.aero7.Calculator.desktop" "${TARGET_HOME}/.local/share/applications/org.aero7.Notepad.desktop" "${TARGET_HOME}/.local/share/applications/org.aero7.Run.desktop" "${TARGET_HOME}/.local/share/applications/org.aero7.ControlPanel.desktop" "${TARGET_HOME}/.local/share/applications/org.aero7.Gadgets.desktop" "${TARGET_HOME}/.local/share/applications/org.aero7.SnippingTool.desktop" "${TARGET_HOME}/.local/share/applications/org.aero7.Shutdown.desktop" "${TARGET_HOME}/.local/share/applications/org.aero7.CommandPrompt.desktop" "${TARGET_HOME}/.local/share/applications/org.aero7.FontViewer.desktop"
  fi
fi

# Clean up shared user GLib schema when no Aero7 user components remain
if [[ ! -d "${TARGET_HOME}/.themes/Aero7-Glass" && ! -d "${TARGET_HOME}/.local/share/aero7-apps" && ! -d "${TARGET_HOME}/.local/share/gnome-shell/extensions/${EXT_UUID}" && -f "${USER_SCHEMAS_DIR}/org.gnome.shell.extensions.aero7-glass.gschema.xml" ]]; then
  rm -f "${USER_SCHEMAS_DIR}/org.gnome.shell.extensions.aero7-glass.gschema.xml"
  if compgen -G "${USER_SCHEMAS_DIR}/*.gschema.xml" >/dev/null; then
    command -v glib-compile-schemas >/dev/null 2>&1 && glib-compile-schemas "${USER_SCHEMAS_DIR}" 2>/dev/null || true
  else
    rm -f "${USER_SCHEMAS_DIR}/gschemas.compiled"
    rmdir "${USER_SCHEMAS_DIR}" 2>/dev/null || true
  fi
fi

if [[ "${REMOVE_THEME}" -eq 1 ]]; then
if [[ -f "${TARGET_HOME}/.config/fontconfig/conf.d/65-aero7-win7-fonts.conf.aero7-backup" ]]; then
  mv -f "${TARGET_HOME}/.config/fontconfig/conf.d/65-aero7-win7-fonts.conf.aero7-backup" "${TARGET_HOME}/.config/fontconfig/conf.d/65-aero7-win7-fonts.conf"
else
  rm -f "${TARGET_HOME}/.config/fontconfig/conf.d/65-aero7-win7-fonts.conf"
fi

if [[ -f "${TARGET_HOME}/.config/environment.d/90-aero7-gsk.conf.aero7-backup" ]]; then
  mv -f "${TARGET_HOME}/.config/environment.d/90-aero7-gsk.conf.aero7-backup" "${TARGET_HOME}/.config/environment.d/90-aero7-gsk.conf"
else
  rm -f "${TARGET_HOME}/.config/environment.d/90-aero7-gsk.conf"
fi

if command -v fc-cache >/dev/null 2>&1; then
  run_as_user "fc-cache -f" >/dev/null 2>&1 || fc-cache -f >/dev/null 2>&1 || true
fi

if [[ -f "${TARGET_HOME}/.config/gtk-4.0/gtk.css.aero7-backup" ]]; then
  mv -f "${TARGET_HOME}/.config/gtk-4.0/gtk.css.aero7-backup" "${TARGET_HOME}/.config/gtk-4.0/gtk.css"
else
  rm -f "${TARGET_HOME}/.config/gtk-4.0/gtk.css"
fi
rm -rf "${TARGET_HOME}/.config/gtk-4.0/assets/msstyles" "${TARGET_HOME}/.config/gtk-4.0/assets/dwm"
rmdir "${TARGET_HOME}/.config/gtk-4.0/assets" 2>/dev/null || true

if [[ -f "${TARGET_HOME}/.config/gtk-4.0/settings.ini.aero7-backup" ]]; then
  mv -f "${TARGET_HOME}/.config/gtk-4.0/settings.ini.aero7-backup" "${TARGET_HOME}/.config/gtk-4.0/settings.ini"
else
  rm -f "${TARGET_HOME}/.config/gtk-4.0/settings.ini"
fi

if [[ -f "${TARGET_HOME}/.config/gtk-3.0/settings.ini.aero7-backup" ]]; then
  mv -f "${TARGET_HOME}/.config/gtk-3.0/settings.ini.aero7-backup" "${TARGET_HOME}/.config/gtk-3.0/settings.ini"
else
  rm -f "${TARGET_HOME}/.config/gtk-3.0/settings.ini"
fi
fi

if [[ "${REMOVE_APPS}" -eq 1 ]]; then
if command -v update-desktop-database >/dev/null 2>&1 && [[ -d "${TARGET_HOME}/.local/share/applications" ]]; then
  run_as_user "update-desktop-database '${TARGET_HOME}/.local/share/applications'" >/dev/null 2>&1 || update-desktop-database "${TARGET_HOME}/.local/share/applications" >/dev/null 2>&1 || true
fi
fi

gresource_has_aero7_marker() {
  local gres_file="$1"
  [[ -f "${gres_file}" ]] || return 1
  if command -v gresource >/dev/null 2>&1; then
    local res_path
    for res_path in \
      /org/gnome/shell/theme/gnome-shell-dark.css \
      /org/gnome/shell/theme/gnome-shell-light.css \
      /org/gnome/shell/theme/gnome-shell.css; do
      if gresource extract "${gres_file}" "${res_path}" 2>/dev/null | grep -Fq -e "aero7-gdm-overlay" -e "aero7-glass/aero7-logon.png"; then
        return 0
      fi
    done
    return 1
  fi
  grep -aFq -e "aero7-gdm-overlay" -e "aero7-glass/aero7-logon.png" "${gres_file}" 2>/dev/null
}

GRES="/usr/share/gnome-shell/gnome-shell-theme.gresource"
BACKUP="${GRES}.aero7-backup"
BACKUP_META="${GRES}.aero7-backup.meta"
GDM_EXT_DST="/usr/share/gnome-shell/extensions/aero7-logon@aero7-theme"
if [[ "${RESTORE_GDM}" -eq 1 || ( "${SELECTIVE}" -eq 0 && "$(id -u)" -eq 0 && ( -f "${BACKUP}" || -f "${BACKUP_META}" || -d "${GDM_EXT_DST}" || -d "/usr/share/aero7-glass/logon" || -d "/usr/share/icons/Aero7-Cursors" || -d "/usr/share/icons/Aero7-Cursors-Large" || -d "/usr/share/icons/Aero7-Cursors-XL" || -d "/usr/local/share/fonts/aero7-win7" || -f "/etc/fonts/conf.d/65-aero7-win7-fonts.conf" || -f "/etc/dconf/db/gdm.d/99-aero7-glass" ) ) ]]; then
  if [[ "$(id -u)" -eq 0 ]]; then
    if [[ -f "${BACKUP}" ]]; then
      SKIP_STALE_GDM_RESTORE=0
      if [[ "${FORCE_RESTORE_GDM}" -ne 1 && -f "${BACKUP_META}" ]]; then
        META_GNOME_VER="$(grep -E '^GNOME_SHELL_VER=' "${BACKUP_META}" 2>/dev/null | head -n 1 | cut -d= -f2- || true)"
        CUR_GNOME_VER="$(gnome-shell --version 2>/dev/null | head -n 1 || true)"
        if [[ -n "${META_GNOME_VER}" && -n "${CUR_GNOME_VER}" && "${META_GNOME_VER}" != "unknown" && "${META_GNOME_VER}" != "${CUR_GNOME_VER}" ]] && ! gresource_has_aero7_marker "${GRES}"; then
          SKIP_STALE_GDM_RESTORE=1
          echo "[WARN] Stock GDM gresource was already updated by GNOME Shell upgrade ('${META_GNOME_VER}' -> '${CUR_GNOME_VER}') and contains no Aero7 overlay; skipping stale backup restore to protect upstream GNOME Shell (pass --force to override)." >&2
        fi
      fi
      if [[ "${SKIP_STALE_GDM_RESTORE}" -eq 0 ]]; then
        install -m 0644 "${BACKUP}" "${GRES}"
        rm -f "${BACKUP}" "${BACKUP_META}"
        echo "[Aero7-Glass] Original GDM gresource restored."
      fi
    elif [[ -f "${BACKUP_META}" ]]; then
      rm -f "${BACKUP_META}"
    fi
    rm -rf /usr/share/backgrounds/aero7-glass
    rm -rf /usr/share/aero7-glass/logon /usr/share/aero7-glass/atlas /usr/share/aero7-glass/msstyles
    rmdir /usr/share/aero7-glass 2>/dev/null || true
    rm -rf /usr/share/icons/Aero7-Cursors /usr/share/icons/Aero7-Cursors-Large /usr/share/icons/Aero7-Cursors-XL
    rm -rf /usr/local/share/fonts/aero7-win7
    rm -f /etc/fonts/conf.d/65-aero7-win7-fonts.conf
    rm -rf /usr/share/gnome-shell/extensions/aero7-logon@aero7-theme
    if command -v fc-cache >/dev/null 2>&1; then
      fc-cache -f >/dev/null 2>&1 || true
    fi
    if [[ -f /etc/dconf/db/gdm.d/99-aero7-glass ]]; then
      rm -f /etc/dconf/db/gdm.d/99-aero7-glass
    fi
    if command -v dconf >/dev/null 2>&1; then
      dconf update >/dev/null 2>&1 || true
    fi
    echo "[Aero7-Glass] System GDM extension, LogonUI assets, and dconf overrides removed."
  else
    echo "[WARN] --restore-gdm requires root (sudo) to restore stock GDM gresource, remove system extension/assets, and run dconf update." >&2
  fi
fi

# Optional: Symmetrically roll back standalone aero7-dwm Wayland compositor artifacts (stock GNOME files untouched)
if [[ "${REMOVE_AERO7_DWM}" -eq 1 ]]; then
  [[ "${AERO7_DWM_PREFIX}" != "/" ]] && AERO7_DWM_PREFIX="${AERO7_DWM_PREFIX%/}"
  [[ "${AERO7_DWM_SYSDIR}" != "/" ]] && AERO7_DWM_SYSDIR="${AERO7_DWM_SYSDIR%/}"

  if [[ "$(id -u)" -ne 0 && ( "${AERO7_DWM_PREFIX}" == "/usr/local" || "${AERO7_DWM_PREFIX}" == "/usr" || "${AERO7_DWM_SYSDIR}" == "/usr" || "${AERO7_DWM_SYSDIR}" == "/usr/local" ) ]]; then
    echo "[WARN] --remove-aero7-dwm requires root (sudo) for default /usr/local & /usr paths (or pass --aero7-dwm-prefix & --aero7-dwm-sysdir for sandbox rollbacks)." >&2
  else
    rm -f \
      "${AERO7_DWM_PREFIX}/bin/aero7-dwm" \
      "${AERO7_DWM_PREFIX}/bin/aero7-dwm-lock" \
      "${AERO7_DWM_PREFIX}/bin/aero7-dwm-demo" \
      "${AERO7_DWM_PREFIX}/bin/aero7-dwm-dbus-bridge" \
      "${AERO7_DWM_PREFIX}/bin/xdg-desktop-portal-aero7" \
      "${AERO7_DWM_PREFIX}/bin/aero7-dwm-soak" \
      "${AERO7_DWM_PREFIX}/bin/aero7-dwm-session" \
      "${AERO7_DWM_SYSDIR}/share/wayland-sessions/aero7-dwm.desktop" \
      "${AERO7_DWM_SYSDIR}/share/xdg-desktop-portal/portals/aero7.portal" \
      "${AERO7_DWM_SYSDIR}/share/xdg-desktop-portal/aero7dwm-portals.conf" \
      "${AERO7_DWM_SYSDIR}/share/dbus-1/services/org.freedesktop.impl.portal.desktop.aero7.service"
    echo "[Aero7-Glass] Removed aero7-dwm Wayland compositor binaries, session entry, and isolated portal descriptors (GNOME 49 untouched)."
  fi
fi

echo "[Aero7-Glass] Rollback complete!"
