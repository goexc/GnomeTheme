#!/usr/bin/env bash
set -euo pipefail

# Aero7 Glass Suite Clean Rollback / Uninstaller for AlmaLinux 10
TARGET_USER="${SUDO_USER:-$USER}"
RESTORE_GDM=0
RESTORE_POTPLAYER_MIME=0

while [[ $# -gt 0 ]]; do
  case "$1" in
    --user)
      TARGET_USER="$2"
      shift 2
      ;;
    --restore-gdm)
      RESTORE_GDM=1
      shift
      ;;
    --restore-potplayer-mime)
      RESTORE_POTPLAYER_MIME=1
      shift
      ;;
    *)
      echo "Usage: $0 [--user <username>] [--restore-gdm] [--restore-potplayer-mime]" >&2
      exit 1
      ;;
  esac
done

TARGET_UID="$(id -u "$TARGET_USER")"
TARGET_HOME="$(getent passwd "$TARGET_USER" | cut -d: -f6)"
EXT_UUID="aero7-glass@aero7-theme"

run_as_user() {
  if [[ "$USER" == "$TARGET_USER" ]]; then
    XDG_RUNTIME_DIR="/run/user/${TARGET_UID}" \
    DBUS_SESSION_BUS_ADDRESS="unix:path=/run/user/${TARGET_UID}/bus" \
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

if [[ -S "/run/user/${TARGET_UID}/bus" ]]; then
  run_as_user "gnome-extensions disable '${EXT_UUID}'" || true
  run_as_user "gnome-extensions enable background-logo@fedorahosted.org" 2>/dev/null || true
  run_as_user "gnome-extensions enable desktop-icons@gnome-shell-extensions.gcampax.github.com" 2>/dev/null || true
  run_as_user "gsettings reset org.gnome.desktop.interface color-scheme" || true
  run_as_user "gsettings reset org.gnome.desktop.interface gtk-theme" || true
  run_as_user "gsettings reset org.gnome.desktop.interface icon-theme" || true
  run_as_user "gsettings reset org.gnome.desktop.interface cursor-theme" || true
  run_as_user "gsettings reset org.gnome.desktop.interface cursor-size" || true
  run_as_user "gsettings reset org.gnome.desktop.interface font-name" || true
  run_as_user "gsettings reset org.gnome.desktop.interface font-antialiasing" || true
  run_as_user "gsettings reset org.gnome.desktop.interface font-hinting" || true
  run_as_user "gsettings reset org.gnome.desktop.interface enable-hot-corners" || true
  run_as_user "gsettings reset org.gnome.desktop.wm.preferences button-layout" || true
  run_as_user "gsettings reset org.gnome.desktop.wm.keybindings switch-applications" || true
  run_as_user "gsettings reset org.gnome.desktop.wm.keybindings switch-applications-backward" || true
  run_as_user "gsettings reset org.gnome.desktop.background picture-uri" || true
  run_as_user "gsettings reset org.gnome.desktop.background picture-uri-dark" || true
  run_as_user "gsettings reset org.gnome.desktop.background picture-options" || true
  run_as_user "gsettings reset org.gnome.desktop.screensaver picture-uri" || true
  run_as_user "gsettings reset org.gnome.desktop.sound theme-name" 2>/dev/null || true
  run_as_user "gsettings reset org.gnome.desktop.sound event-sounds" 2>/dev/null || true
  run_as_user "gsettings reset org.gnome.desktop.sound input-feedback-sounds" 2>/dev/null || true
  run_as_user "gsettings reset org.gnome.mutter experimental-features" 2>/dev/null || true
  USER_THEME_SCHEMA="/usr/share/gnome-shell/extensions/user-theme@gnome-shell-extensions.gcampax.github.com/schemas"
  if [[ -d "${USER_THEME_SCHEMA}" ]]; then
    run_as_user "gsettings --schemadir '${USER_THEME_SCHEMA}' reset org.gnome.shell.extensions.user-theme name" 2>/dev/null || true
  else
    run_as_user "gsettings reset org.gnome.shell.extensions.user-theme name" 2>/dev/null || true
  fi
  run_as_user "gio mime inode/directory org.gnome.Nautilus.desktop" 2>/dev/null || run_as_user "xdg-mime default org.gnome.Nautilus.desktop inode/directory" 2>/dev/null || true
  run_as_user "gio mime x-scheme-handler/trash org.gnome.Nautilus.desktop" 2>/dev/null || true
  run_as_user "gio mime text/plain org.gnome.TextEditor.desktop" 2>/dev/null || true
  for mt in image/png image/jpeg image/webp image/gif image/bmp image/svg+xml; do
    run_as_user "gio mime ${mt} org.gnome.Loupe.desktop" 2>/dev/null || true
  done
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
            chown "${TARGET_USER}:${TARGET_USER}" "${TARGET_HOME}/.config/mimeapps.list" 2>/dev/null || true
          fi
        fi
      fi
    done
  fi
  run_as_user "gsettings reset org.gnome.shell favorite-apps" 2>/dev/null || true
fi

rm -rf \
  "${TARGET_HOME}/.themes/Aero7-Glass" \
  "${TARGET_HOME}/.local/share/icons/Aero7-Glass" \
  "${TARGET_HOME}/.local/share/icons/Aero7-Cursors" \
  "${TARGET_HOME}/.icons/Aero7-Cursors" \
  "${TARGET_HOME}/.local/share/backgrounds/aero7-glass" \
  "${TARGET_HOME}/.local/share/fonts/aero7-win7" \
  "${TARGET_HOME}/.local/share/sounds/Aero7-Sounds" \
  "${TARGET_HOME}/.local/share/sounds/Aero7-Sounds-Cityscape" \
  "${TARGET_HOME}/.local/share/sounds/Aero7-Sounds-Characters" \
  "${TARGET_HOME}/.local/share/sounds/Aero7-Sounds-Landscape" \
  "${TARGET_HOME}/.local/share/sounds/Aero7-Sounds-Garden" \
  "${TARGET_HOME}/.local/share/sounds/Aero7-Sounds-Afternoon" \
  "${TARGET_HOME}/.local/share/sounds/Aero7-Sounds-Calligraphy" \
  "${TARGET_HOME}/.config/autostart/aero7-login-sound.desktop" \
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
  "${TARGET_HOME}/.local/share/applications/org.aero7.Shutdown.desktop"

# Symmetrically sweep any additional Aero7-Sounds* theme directories
rm -rf "${TARGET_HOME}/.local/share/sounds"/Aero7-Sounds*

if command -v fc-cache >/dev/null 2>&1; then
  run_as_user "fc-cache -f" >/dev/null 2>&1 || fc-cache -f >/dev/null 2>&1 || true
fi

if command -v update-desktop-database >/dev/null 2>&1 && [[ -d "${TARGET_HOME}/.local/share/applications" ]]; then
  run_as_user "update-desktop-database '${TARGET_HOME}/.local/share/applications'" >/dev/null 2>&1 || update-desktop-database "${TARGET_HOME}/.local/share/applications" >/dev/null 2>&1 || true
fi

if [[ -f "${TARGET_HOME}/.config/gtk-4.0/gtk.css.aero7-backup" ]]; then
  mv -f "${TARGET_HOME}/.config/gtk-4.0/gtk.css.aero7-backup" "${TARGET_HOME}/.config/gtk-4.0/gtk.css"
else
  rm -f "${TARGET_HOME}/.config/gtk-4.0/gtk.css"
fi

GRES="/usr/share/gnome-shell/gnome-shell-theme.gresource"
BACKUP="${GRES}.aero7-backup"
GDM_EXT_DST="/usr/share/gnome-shell/extensions/aero7-logon@aero7-theme"
if [[ "${RESTORE_GDM}" -eq 1 || ( "$(id -u)" -eq 0 && ( -f "${BACKUP}" || -d "${GDM_EXT_DST}" || -d "/usr/share/aero7-glass/logon" || -d "/usr/share/icons/Aero7-Cursors" || -f "/etc/dconf/db/gdm.d/99-aero7-glass" ) ) ]]; then
  if [[ "$(id -u)" -eq 0 ]]; then
    if [[ -f "${BACKUP}" ]]; then
      install -m 0644 "${BACKUP}" "${GRES}"
      rm -f "${BACKUP}"
      echo "[Aero7-Glass] Original GDM gresource restored."
    fi
    rm -rf /usr/share/backgrounds/aero7-glass
    rm -rf /usr/share/aero7-glass/logon
    rmdir /usr/share/aero7-glass 2>/dev/null || true
    rm -rf /usr/share/icons/Aero7-Cursors
    rm -rf /usr/share/gnome-shell/extensions/aero7-logon@aero7-theme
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

echo "[Aero7-Glass] Rollback complete!"
