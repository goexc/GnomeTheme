#!/usr/bin/env bash
set -euo pipefail

# Aero7 Glass Suite Installer for AlmaLinux 10 (GNOME 47-49 / GTK4 / GTK3 / GDM)
SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
if [[ -d "$SCRIPT_DIR/themes" ]]; then
  DIST_DIR="$SCRIPT_DIR"
elif [[ -d "$SCRIPT_DIR/../../dist/themes" ]]; then
  DIST_DIR="$(cd "$SCRIPT_DIR/../../dist" && pwd)"
else
  echo "[ERROR] dist/ directory not found. Run 'python3 src/scripts/build.py' first." >&2
  exit 1
fi

TARGET_USER="${SUDO_USER:-$USER}"
WITH_GDM=0
WITH_POTPLAYER_MIME=0

while [[ $# -gt 0 ]]; do
  case "$1" in
    --user)
      TARGET_USER="$2"
      shift 2
      ;;
    --with-gdm)
      WITH_GDM=1
      shift
      ;;
    --with-potplayer-mime)
      WITH_POTPLAYER_MIME=1
      shift
      ;;
    *)
      echo "Unknown option: $1" >&2
      echo "Usage: $0 [--user <username>] [--with-gdm] [--with-potplayer-mime]" >&2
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

echo "[Aero7-Glass] Installing for user '${TARGET_USER}' (UID ${TARGET_UID}, HOME ${TARGET_HOME})"

# 1. Install Themes (~/.themes/Aero7-Glass and ~/.config/gtk-4.0/gtk.css)
mkdir -p "${TARGET_HOME}/.themes" "${TARGET_HOME}/.config/gtk-4.0"
rm -rf "${TARGET_HOME}/.themes/Aero7-Glass"
cp -r "${DIST_DIR}/themes/Aero7-Glass" "${TARGET_HOME}/.themes/Aero7-Glass"

if [[ -f "${TARGET_HOME}/.config/gtk-4.0/gtk.css" && ! -f "${TARGET_HOME}/.config/gtk-4.0/gtk.css.aero7-backup" ]]; then
  cp "${TARGET_HOME}/.config/gtk-4.0/gtk.css" "${TARGET_HOME}/.config/gtk-4.0/gtk.css.aero7-backup"
fi
cp "${DIST_DIR}/themes/Aero7-Glass/gtk-4.0/gtk.css" "${TARGET_HOME}/.config/gtk-4.0/gtk.css"

# 2. Install Icon & XCursor Themes
mkdir -p "${TARGET_HOME}/.local/share/icons" "${TARGET_HOME}/.icons"
rm -rf "${TARGET_HOME}/.local/share/icons/Aero7-Glass" "${TARGET_HOME}/.local/share/icons/Aero7-Cursors" "${TARGET_HOME}/.icons/Aero7-Cursors"
cp -r "${DIST_DIR}/icons/Aero7-Glass" "${TARGET_HOME}/.local/share/icons/Aero7-Glass"
cp -r "${DIST_DIR}/cursors/Aero7-Cursors" "${TARGET_HOME}/.local/share/icons/Aero7-Cursors"
ln -s "${TARGET_HOME}/.local/share/icons/Aero7-Cursors" "${TARGET_HOME}/.icons/Aero7-Cursors"

if command -v gtk-update-icon-cache >/dev/null 2>&1; then
  gtk-update-icon-cache -f -t "${TARGET_HOME}/.local/share/icons/Aero7-Glass" >/dev/null 2>&1 || true
fi

# 3. Install & rasterize 2560x1440 Wallpapers, 7 Theme Wallpaper Suites & Lockscreen Brand Watermark
WALL_DIR="${TARGET_HOME}/.local/share/backgrounds/aero7-glass"
mkdir -p "${WALL_DIR}"
rm -rf "${WALL_DIR}/themes"
cp -r "${DIST_DIR}/wallpapers/." "${WALL_DIR}/"
if command -v rsvg-convert >/dev/null 2>&1; then
  if [[ ! -f "${DIST_DIR}/wallpapers/aero7-desktop.png" ]]; then
    rsvg-convert -w 2560 -h 1440 "${WALL_DIR}/aero7-desktop.svg" -o "${WALL_DIR}/aero7-desktop.png"
  fi
  if [[ ! -f "${DIST_DIR}/wallpapers/aero7-logon.png" ]]; then
    rsvg-convert -w 2560 -h 1440 "${WALL_DIR}/aero7-logon.svg" -o "${WALL_DIR}/aero7-logon.png"
  fi
fi

# 3b. Install Optional Local BYOA Fonts (e.g. Segoe UI from Windows 7)
FONT_INSTALLED_SEGOE=0
if [[ -d "${DIST_DIR}/fonts" ]] && compgen -G "${DIST_DIR}/fonts/*.ttf" >/dev/null; then
  FONT_DIR="${TARGET_HOME}/.local/share/fonts/aero7-win7"
  mkdir -p "${FONT_DIR}"
  cp "${DIST_DIR}/fonts/"*.ttf "${FONT_DIR}/"
  if [[ -f "${FONT_DIR}/segoeui.ttf" ]]; then
    FONT_INSTALLED_SEGOE=1
  fi
  if command -v fc-cache >/dev/null 2>&1; then
    run_as_user "fc-cache -f '${FONT_DIR}'" >/dev/null 2>&1 || fc-cache -f "${FONT_DIR}" >/dev/null 2>&1 || true
  fi
  echo "[Aero7-Glass] Installed local BYOA fonts -> ${FONT_DIR}"
fi

# 3c. Install Aero7 Sound Themes (all Aero7-Sounds* schemes: open-source crystal fallbacks or local BYOA Win7)
SOUND_THEME_INSTALLED=0
if [[ -d "${DIST_DIR}/sounds" ]]; then
  SOUNDS_ROOT="${TARGET_HOME}/.local/share/sounds"
  mkdir -p "${SOUNDS_ROOT}"
  rm -rf "${SOUNDS_ROOT}"/Aero7-Sounds*
  INSTALLED_SOUND_SCHEMES=0
  for snd_src in "${DIST_DIR}/sounds"/Aero7-Sounds*; do
    [[ -d "${snd_src}" ]] || continue
    snd_name="$(basename "${snd_src}")"
    cp -r "${snd_src}" "${SOUNDS_ROOT}/${snd_name}"
    INSTALLED_SOUND_SCHEMES=$((INSTALLED_SOUND_SCHEMES + 1))
  done
  SOUND_DIR="${TARGET_HOME}/.local/share/sounds/Aero7-Sounds"
  if [[ -d "${SOUND_DIR}" ]]; then
    SOUND_THEME_INSTALLED=1
    if [[ -f "${SOUND_DIR}/stereo/system-ready.wav" ]]; then
      mkdir -p "${TARGET_HOME}/.config/autostart"
      cat > "${TARGET_HOME}/.config/autostart/aero7-login-sound.desktop" <<EOF
[Desktop Entry]
Type=Application
Name=Aero7 Startup Chime
Exec=sh -c 'if command -v canberra-gtk-play >/dev/null 2>&1; then canberra-gtk-play -f "${SOUND_DIR}/stereo/system-ready.wav"; elif command -v paplay >/dev/null 2>&1; then paplay "${SOUND_DIR}/stereo/system-ready.wav"; elif command -v pw-play >/dev/null 2>&1; then pw-play "${SOUND_DIR}/stereo/system-ready.wav"; fi'
OnlyShowIn=GNOME;
X-GNOME-Autostart-enabled=true
NoDisplay=true
EOF
    fi
    echo "[Aero7-Glass] Installed ${INSTALLED_SOUND_SCHEMES} Aero7 sound theme(s) -> ${SOUNDS_ROOT}"
  fi
fi

# 3d. Install Aero7 User Avatars Library (open-source geometric/aurora fallbacks + optional BYOA Win7 avatars)
if [[ -d "${DIST_DIR}/avatars" ]] && compgen -G "${DIST_DIR}/avatars/*" >/dev/null; then
  AVATAR_DIR="${TARGET_HOME}/.local/share/aero7-avatars"
  mkdir -p "${TARGET_HOME}/.local/share"
  rm -rf "${AVATAR_DIR}"
  cp -r "${DIST_DIR}/avatars" "${AVATAR_DIR}"
  echo "[Aero7-Glass] Installed user avatar library -> ${AVATAR_DIR}"
fi

# 3e. Install Aero7 LogonUI Sprites for unlock-dialog (open-source fallbacks + optional BYOA authui.dll sprites)
if [[ -d "${DIST_DIR}/logon" ]] && compgen -G "${DIST_DIR}/logon/*" >/dev/null; then
  USER_LOGON_BASE="${TARGET_HOME}/.local/share/aero7-glass"
  mkdir -p "${USER_LOGON_BASE}"
  rm -rf "${USER_LOGON_BASE}/logon"
  cp -r "${DIST_DIR}/logon" "${USER_LOGON_BASE}/logon"
  echo "[Aero7-Glass] Installed user LogonUI sprites -> ${USER_LOGON_BASE}/logon"
fi

# 4. Install GNOME Shell Extension + compile GSettings schema
EXT_DIR="${TARGET_HOME}/.local/share/gnome-shell/extensions/${EXT_UUID}"
mkdir -p "${TARGET_HOME}/.local/share/gnome-shell/extensions"
rm -rf "${EXT_DIR}"
cp -r "${DIST_DIR}/extension/${EXT_UUID}" "${EXT_DIR}"
glib-compile-schemas "${EXT_DIR}/schemas"

# 4b. Install Native GTK4 Aero7 File Explorer (1:1 Windows 7 Explorer)
EXPLORER_DIR="${TARGET_HOME}/.local/share/aero7-explorer"
EXPLORER_BIN="${TARGET_HOME}/.local/bin/aero7-explorer"
APPS_DIR="${TARGET_HOME}/.local/share/applications"
if [[ -d "${DIST_DIR}/explorer" ]]; then
  mkdir -p "${TARGET_HOME}/.local/bin" "${APPS_DIR}"
  rm -rf "${EXPLORER_DIR}"
  cp -r "${DIST_DIR}/explorer" "${EXPLORER_DIR}"
  chmod +x "${EXPLORER_DIR}/aero7_explorer.py"
  cat > "${EXPLORER_BIN}" <<EOF
#!/usr/bin/env bash
exec python3 "${EXPLORER_DIR}/aero7_explorer.py" "\$@"
EOF
  chmod +x "${EXPLORER_BIN}"
  sed "s|{{BIN_PATH}}|${EXPLORER_BIN}|g" "${EXPLORER_DIR}/org.aero7.Explorer.desktop.tmpl" > "${APPS_DIR}/org.aero7.Explorer.desktop"
  rm -f "${EXPLORER_DIR}/org.aero7.Explorer.desktop.tmpl"
  if command -v update-desktop-database >/dev/null 2>&1; then
    update-desktop-database "${APPS_DIR}" >/dev/null 2>&1 || true
  fi
fi

# 4c. Install Native GTK4 Aero7 Win10 Task Manager (Aero7 Glass Frame + 1:1 Win10 UI)
TASKMGR_DIR="${TARGET_HOME}/.local/share/aero7-taskmgr"
TASKMGR_BIN="${TARGET_HOME}/.local/bin/aero7-taskmgr"
rm -f "${APPS_DIR}/org.aero7.TaskMgr.desktop"
if [[ -d "${DIST_DIR}/taskmgr" ]]; then
  mkdir -p "${TARGET_HOME}/.local/bin" "${APPS_DIR}"
  rm -rf "${TASKMGR_DIR}"
  cp -r "${DIST_DIR}/taskmgr" "${TASKMGR_DIR}"
  chmod +x "${TASKMGR_DIR}/aero7_taskmgr.py"
  cat > "${TASKMGR_BIN}" <<EOF
#!/usr/bin/env bash
exec python3 "${TASKMGR_DIR}/aero7_taskmgr.py" "\$@"
EOF
  chmod +x "${TASKMGR_BIN}"
  sed "s|{{BIN_PATH}}|${TASKMGR_BIN}|g" "${TASKMGR_DIR}/org.aero7.TaskManager.desktop.tmpl" > "${APPS_DIR}/org.aero7.TaskManager.desktop"
  rm -f "${TASKMGR_DIR}/org.aero7.TaskManager.desktop.tmpl"
fi

# 4d. Install Native GTK4 Aero7 Core Apps Suite (PhotoViewer, Calc, Notepad, Run, ControlPanel, Gadgets, Snipping, Shutdown)
AERO_APPS_DIR="${TARGET_HOME}/.local/share/aero7-apps"
if [[ -d "${DIST_DIR}/apps" ]]; then
  mkdir -p "${TARGET_HOME}/.local/bin" "${APPS_DIR}"
  rm -rf "${AERO_APPS_DIR}"
  cp -r "${DIST_DIR}/apps" "${AERO_APPS_DIR}"

  install_aero_app() {
    local sub="$1" py_file="$2" bin_name="$3" desktop_id="$4"
    local script="${AERO_APPS_DIR}/${sub}/${py_file}"
    local bin_path="${TARGET_HOME}/.local/bin/${bin_name}"
    local tmpl="${AERO_APPS_DIR}/${sub}/${desktop_id}.desktop.tmpl"
    if [[ -f "${script}" ]]; then
      chmod +x "${script}"
      cat > "${bin_path}" <<EOF
#!/usr/bin/env bash
exec python3 "${script}" "\$@"
EOF
      chmod +x "${bin_path}"
      if [[ -f "${tmpl}" ]]; then
        sed "s|{{BIN_PATH}}|${bin_path}|g" "${tmpl}" > "${APPS_DIR}/${desktop_id}.desktop"
        rm -f "${tmpl}"
      fi
    fi
  }

  install_aero_app "photoviewer"  "aero7_photoviewer.py"   "aero7-photoviewer"   "org.aero7.PhotoViewer"
  install_aero_app "calc"         "aero7_calc.py"          "aero7-calc"          "org.aero7.Calculator"
  install_aero_app "notepad"      "aero7_notepad.py"       "aero7-notepad"       "org.aero7.Notepad"
  install_aero_app "run"          "aero7_run.py"           "aero7-run"           "org.aero7.Run"
  install_aero_app "controlpanel" "aero7_control_panel.py" "aero7-control-panel" "org.aero7.ControlPanel"
  install_aero_app "gadgets"      "aero7_gadgets.py"       "aero7-gadgets"       "org.aero7.Gadgets"
  install_aero_app "snipping"     "aero7_snipping.py"      "aero7-snipping"      "org.aero7.SnippingTool"
  install_aero_app "shutdown"     "aero7_shutdown.py"      "aero7-shutdown"      "org.aero7.Shutdown"

  if command -v update-desktop-database >/dev/null 2>&1; then
    update-desktop-database "${APPS_DIR}" >/dev/null 2>&1 || true
  fi
fi

# Fix ownership if run as root (including newly created parent directories)
if [[ "$(id -u)" -eq 0 ]]; then
  CHOWN_DIRS=(
    "${TARGET_HOME}/.themes"
    "${TARGET_HOME}/.config/gtk-4.0"
    "${TARGET_HOME}/.local/share/icons"
    "${TARGET_HOME}/.icons"
    "${TARGET_HOME}/.local/share/backgrounds"
    "${TARGET_HOME}/.local/share/gnome-shell"
    "${TARGET_HOME}/.local/share/aero7-explorer"
    "${TARGET_HOME}/.local/share/aero7-taskmgr"
    "${TARGET_HOME}/.local/share/aero7-apps"
    "${TARGET_HOME}/.local/share/applications"
    "${TARGET_HOME}/.local/bin"
  )
  [[ -d "${TARGET_HOME}/.local/share/fonts" ]] && CHOWN_DIRS+=("${TARGET_HOME}/.local/share/fonts")
  [[ -d "${TARGET_HOME}/.local/share/sounds" ]] && CHOWN_DIRS+=("${TARGET_HOME}/.local/share/sounds")
  [[ -d "${TARGET_HOME}/.local/share/aero7-avatars" ]] && CHOWN_DIRS+=("${TARGET_HOME}/.local/share/aero7-avatars")
  [[ -d "${TARGET_HOME}/.local/share/aero7-glass" ]] && CHOWN_DIRS+=("${TARGET_HOME}/.local/share/aero7-glass")
  [[ -d "${TARGET_HOME}/.config/autostart" ]] && CHOWN_DIRS+=("${TARGET_HOME}/.config/autostart")
  chown -R "${TARGET_USER}:${TARGET_USER}" "${CHOWN_DIRS[@]}"
fi

# 5. Apply User GSettings (safe, non-destructive)
DESK_URI="file://${WALL_DIR}/aero7-desktop.png"
LOGON_URI="file://${WALL_DIR}/aero7-logon.png"
[[ -f "${WALL_DIR}/aero7-desktop.png" ]] || DESK_URI="file://${WALL_DIR}/aero7-desktop.svg"
[[ -f "${WALL_DIR}/aero7-logon.png" ]] || LOGON_URI="file://${WALL_DIR}/aero7-logon.svg"

if [[ -S "/run/user/${TARGET_UID}/bus" ]]; then
  echo "[Aero7-Glass] Applying desktop GSettings..."
  run_as_user "gsettings set org.gnome.desktop.interface color-scheme 'default'"
  run_as_user "gsettings set org.gnome.desktop.interface gtk-theme 'Aero7-Glass'"
  run_as_user "gsettings set org.gnome.desktop.interface icon-theme 'Aero7-Glass'"
  # Toggle cursor-theme briefly so Mutter/Wayland flushes cached XCursor surfaces immediately
  run_as_user "gsettings set org.gnome.desktop.interface cursor-theme 'Adwaita'" 2>/dev/null || true
  run_as_user "gsettings set org.gnome.desktop.interface cursor-theme 'Aero7-Cursors'"
  run_as_user "gsettings set org.gnome.desktop.interface cursor-size 32"
  if [[ "${FONT_INSTALLED_SEGOE}" -eq 1 ]]; then
    run_as_user "gsettings set org.gnome.desktop.interface font-name 'Segoe UI 10'"
  else
    run_as_user "gsettings set org.gnome.desktop.interface font-name 'Noto Sans 10'"
  fi
  if [[ "${SOUND_THEME_INSTALLED}" -eq 1 ]]; then
    run_as_user "gsettings set org.gnome.desktop.sound event-sounds true" 2>/dev/null || true
    run_as_user "gsettings set org.gnome.desktop.sound theme-name 'Aero7-Sounds'" 2>/dev/null || true
    run_as_user "gsettings set org.gnome.desktop.sound input-feedback-sounds false" 2>/dev/null || true
  fi
  run_as_user "gsettings set org.gnome.desktop.interface font-antialiasing 'rgba'"
  run_as_user "gsettings set org.gnome.desktop.interface font-hinting 'slight'"
  run_as_user "gsettings set org.gnome.desktop.interface enable-hot-corners false"
  run_as_user "gsettings set org.gnome.desktop.wm.preferences button-layout ':minimize,maximize,close'"
  # Separate Alt+Tab (2D glass switcher) from Super+Tab (Aero7 Flip 3D), matching Windows 7 behavior
  run_as_user "gsettings set org.gnome.desktop.wm.keybindings switch-applications \"['<Alt>Tab']\""
  run_as_user "gsettings set org.gnome.desktop.wm.keybindings switch-applications-backward \"['<Shift><Alt>Tab']\""
  run_as_user "gsettings set org.gnome.desktop.background picture-uri '${DESK_URI}'"
  run_as_user "gsettings set org.gnome.desktop.background picture-uri-dark '${DESK_URI}'"
  run_as_user "gsettings set org.gnome.desktop.background picture-options 'zoom'"
  run_as_user "gsettings set org.gnome.desktop.screensaver picture-uri '${LOGON_URI}'"
  # Path 1: Enable native Wayland fractional scaling (125%/150% Win7 DPI parity) + crisp XWayland scaling
  run_as_user "gsettings set org.gnome.mutter experimental-features \"['scale-monitor-framebuffer', 'xwayland-native-scaling']\"" 2>/dev/null || true

  # Enable User Theme extension if installed (supports both live and post-relogin activation)
  if [[ -d "/usr/share/gnome-shell/extensions/user-theme@gnome-shell-extensions.gcampax.github.com" ]]; then
    run_as_user "gnome-extensions enable user-theme@gnome-shell-extensions.gcampax.github.com" 2>/dev/null || true
    USER_THEME_SCHEMA="/usr/share/gnome-shell/extensions/user-theme@gnome-shell-extensions.gcampax.github.com/schemas"
    if [[ -d "${USER_THEME_SCHEMA}" ]]; then
      run_as_user "gsettings --schemadir '${USER_THEME_SCHEMA}' set org.gnome.shell.extensions.user-theme name 'Aero7-Glass'" 2>/dev/null || true
    fi
  fi

  # Ensure aero7-glass and user-theme are enabled; disable stock non-draggable
  # desktop-icons (replaced by Aero7 native draggable Win7 desktop icons) and distro watermark logo
  python3 - "${TARGET_USER}" "${TARGET_UID}" "${EXT_UUID}" <<'PY'
import ast, os, shutil, subprocess, sys
user, uid, uuid = sys.argv[1], sys.argv[2], sys.argv[3]
def gset_cmd(args):
    env_args = [f"XDG_RUNTIME_DIR=/run/user/{uid}", f"DBUS_SESSION_BUS_ADDRESS=unix:path=/run/user/{uid}/bus"]
    if shutil.which("runuser"):
        return ["runuser", "-u", user, "--", "env", *env_args, "gsettings", *args]
    return ["su", "-s", "/bin/bash", user, "-c", " ".join(env_args + ["gsettings"] + [f"'{a}'" for a in args])]

raw = subprocess.check_output(gset_cmd(["get", "org.gnome.shell", "enabled-extensions"]), text=True).strip()
exts = [] if raw.startswith("@as") else ast.literal_eval(raw)

# Remove distro watermark logo and stock non-draggable desktop-icons (restored on uninstall)
drop = {
    "background-logo@fedorahosted.org",
    "desktop-icons@gnome-shell-extensions.gcampax.github.com",
}
exts = [e for e in exts if e not in drop]

wanted = [uuid]
for sys_uuid in (
    "user-theme@gnome-shell-extensions.gcampax.github.com",
):
    if os.path.isdir(f"/usr/share/gnome-shell/extensions/{sys_uuid}"):
        wanted.append(sys_uuid)

for w in wanted:
    if w not in exts:
        exts.append(w)

val = "[" + ", ".join(f"'{e}'" for e in exts) + "]"
subprocess.check_call(gset_cmd(["set", "org.gnome.shell", "enabled-extensions", val]))
PY
  run_as_user "gsettings reset org.gnome.shell disabled-extensions" 2>/dev/null || true
  run_as_user "gnome-extensions disable background-logo@fedorahosted.org" 2>/dev/null || true
  run_as_user "gnome-extensions disable desktop-icons@gnome-shell-extensions.gcampax.github.com" 2>/dev/null || true
  run_as_user "gnome-extensions enable '${EXT_UUID}'" 2>/dev/null || true

  # Register Aero7 Explorer & Core Apps as default MIME handlers + pin on Superbar
  if [[ -f "${APPS_DIR}/org.aero7.Explorer.desktop" ]]; then
    run_as_user "gio mime inode/directory org.aero7.Explorer.desktop" 2>/dev/null || run_as_user "xdg-mime default org.aero7.Explorer.desktop inode/directory" 2>/dev/null || true
    run_as_user "gio mime x-scheme-handler/trash org.aero7.Explorer.desktop" 2>/dev/null || run_as_user "xdg-mime default org.aero7.Explorer.desktop x-scheme-handler/trash" 2>/dev/null || true
  fi
  if [[ -f "${APPS_DIR}/org.aero7.PhotoViewer.desktop" ]]; then
    for mt in image/png image/jpeg image/webp image/gif image/bmp image/svg+xml; do
      run_as_user "gio mime ${mt} org.aero7.PhotoViewer.desktop" 2>/dev/null || true
    done
  fi
  if [[ -f "${APPS_DIR}/org.aero7.Notepad.desktop" ]]; then
    run_as_user "gio mime text/plain org.aero7.Notepad.desktop" 2>/dev/null || true
  fi
  if [[ "${WITH_POTPLAYER_MIME}" -eq 1 ]]; then
    if [[ -f "${APPS_DIR}/org.potplayer.Linux.desktop" ]]; then
      for mt in video/mp4 video/x-matroska video/webm video/x-msvideo; do
        run_as_user "gio mime ${mt} org.potplayer.Linux.desktop" 2>/dev/null || run_as_user "xdg-mime default org.potplayer.Linux.desktop ${mt}" 2>/dev/null || true
      done
      echo "[Aero7-Glass] Linked default video MIME types to org.potplayer.Linux.desktop"
    else
      echo "[Aero7-Glass] --with-potplayer-mime requested, but ${APPS_DIR}/org.potplayer.Linux.desktop not found; skipping."
    fi
  fi
  if [[ -f "${APPS_DIR}/org.aero7.Explorer.desktop" ]]; then
    python3 - "${TARGET_USER}" "${TARGET_UID}" <<'PY'
import ast, shutil, subprocess, sys
user, uid = sys.argv[1], sys.argv[2]
def gset_cmd(args):
    env_args = [f"XDG_RUNTIME_DIR=/run/user/{uid}", f"DBUS_SESSION_BUS_ADDRESS=unix:path=/run/user/{uid}/bus"]
    if shutil.which("runuser"):
        return ["runuser", "-u", user, "--", "env", *env_args, "gsettings", *args]
    return ["su", "-s", "/bin/bash", user, "-c", " ".join(env_args + ["gsettings"] + [f"'{a}'" for a in args])]
replacements = {
    "org.gnome.Nautilus.desktop": "org.aero7.Explorer.desktop",
    "org.gnome.TextEditor.desktop": "org.aero7.Notepad.desktop",
    "org.gnome.Calculator.desktop": "org.aero7.Calculator.desktop",
    "org.gnome.SystemMonitor.desktop": "org.aero7.TaskManager.desktop",
    "org.aero7.TaskMgr.desktop": "org.aero7.TaskManager.desktop",
}
try:
    raw = subprocess.check_output(gset_cmd(["get", "org.gnome.shell", "favorite-apps"]), text=True).strip()
    favs = [] if raw.startswith("@as") else ast.literal_eval(raw)
    updated = []
    seen = set()
    for f in favs:
        mapped = replacements.get(f, f)
        if mapped not in seen:
            updated.append(mapped)
            seen.add(mapped)
    if "org.aero7.Explorer.desktop" not in seen:
        updated.insert(0, "org.aero7.Explorer.desktop")
    val = "[" + ", ".join(f"'{e}'" for e in updated) + "]"
    subprocess.check_call(gset_cmd(["set", "org.gnome.shell", "favorite-apps", val]))
except Exception:
    pass
PY
  fi
else
  echo "[WARN] Active DBus session for UID ${TARGET_UID} not found; skipping live gsettings calls."
fi

# 6. Optional GDM Login Screen Overlay & Zero-Privilege System GDM Extension (requires root, creates immutable stock backup first)
if [[ "${WITH_GDM}" -eq 1 ]]; then
  if [[ "$(id -u)" -ne 0 ]]; then
    echo "[ERROR] --with-gdm must be run as root (sudo)." >&2
    exit 1
  fi
  GRES="/usr/share/gnome-shell/gnome-shell-theme.gresource"
  BACKUP="${GRES}.aero7-backup"
  if [[ ! -f "${BACKUP}" ]]; then
    cp -a "${GRES}" "${BACKUP}"
    echo "[Aero7-Glass] Backed up original GDM gresource to ${BACKUP}"
  fi

  mkdir -p /usr/share/backgrounds/aero7-glass
  chmod 0755 /usr/share/backgrounds/aero7-glass
  if [[ -f "${WALL_DIR}/aero7-logon.png" ]]; then
    cp "${WALL_DIR}/aero7-logon.png" /usr/share/backgrounds/aero7-glass/aero7-logon.png
    chmod 0644 /usr/share/backgrounds/aero7-glass/aero7-logon.png
  fi
  if [[ -f "${WALL_DIR}/aero7-logon-brand.png" ]]; then
    cp "${WALL_DIR}/aero7-logon-brand.png" /usr/share/backgrounds/aero7-glass/aero7-logon-brand.png
    chmod 0644 /usr/share/backgrounds/aero7-glass/aero7-logon-brand.png
  fi
  if [[ -f "${WALL_DIR}/aero7-logon-brand-zh.png" ]]; then
    cp "${WALL_DIR}/aero7-logon-brand-zh.png" /usr/share/backgrounds/aero7-glass/aero7-logon-brand-zh.png
    chmod 0644 /usr/share/backgrounds/aero7-glass/aero7-logon-brand-zh.png
  fi

  # 6a. Install world-readable LogonUI sprites (0644) for unprivileged gdm user
  SYS_LOGON_DIR="/usr/share/aero7-glass/logon"
  if [[ -d "${DIST_DIR}/logon" ]] && compgen -G "${DIST_DIR}/logon/*" >/dev/null; then
    mkdir -p /usr/share/aero7-glass
    chmod 0755 /usr/share/aero7-glass
    rm -rf "${SYS_LOGON_DIR}"
    cp -r "${DIST_DIR}/logon" "${SYS_LOGON_DIR}"
    find "${SYS_LOGON_DIR}" -type d -exec chmod 0755 {} +
    find "${SYS_LOGON_DIR}" -type f -exec chmod 0644 {} +
    echo "[Aero7-Glass] Installed system LogonUI sprites -> ${SYS_LOGON_DIR}"
  fi

  # 6a-bis. Install world-readable Aero7-Cursors into /usr/share/icons/ so GDM & lockscreen use white Aero cursors
  SYS_CURSOR_DIR="/usr/share/icons/Aero7-Cursors"
  GDM_CURSORS_INSTALLED=0
  if [[ -d "${DIST_DIR}/cursors/Aero7-Cursors" ]]; then
    mkdir -p /usr/share/icons
    rm -rf "${SYS_CURSOR_DIR}"
    cp -r "${DIST_DIR}/cursors/Aero7-Cursors" "${SYS_CURSOR_DIR}"
    find "${SYS_CURSOR_DIR}" -type d -exec chmod 0755 {} +
    find "${SYS_CURSOR_DIR}" -type f -exec chmod 0644 {} +
    GDM_CURSORS_INSTALLED=1
    echo "[Aero7-Glass] Installed system cursor theme -> ${SYS_CURSOR_DIR}"
  fi

  # 6b. Install zero-privilege system GDM extension (aero7-logon@aero7-theme)
  GDM_EXT_UUID="aero7-logon@aero7-theme"
  GDM_EXT_SRC="${DIST_DIR}/logon-extension/${GDM_EXT_UUID}"
  GDM_EXT_DST="/usr/share/gnome-shell/extensions/${GDM_EXT_UUID}"
  GDM_EXT_INSTALLED=0
  if [[ -d "${GDM_EXT_SRC}" ]]; then
    mkdir -p /usr/share/gnome-shell/extensions
    rm -rf "${GDM_EXT_DST}"
    cp -r "${GDM_EXT_SRC}" "${GDM_EXT_DST}"
    find "${GDM_EXT_DST}" -type d -exec chmod 0755 {} +
    find "${GDM_EXT_DST}" -type f -exec chmod 0644 {} +
    if [[ -d "${GDM_EXT_DST}/schemas" ]] && command -v glib-compile-schemas >/dev/null 2>&1; then
      glib-compile-schemas "${GDM_EXT_DST}/schemas"
    fi
    GDM_EXT_INSTALLED=1
    echo "[Aero7-Glass] Installed system GDM extension -> ${GDM_EXT_DST}"
  fi

  # 6c. Configure /etc/dconf/db/gdm.d/99-aero7-glass (locale-aware brand watermark + GDM extension enablement)
  GDM_SYS_LOCALE=""
  if [[ -f /etc/locale.conf ]]; then
    for _lkey in LC_ALL LC_MESSAGES LANG; do
      _lval="$(grep -E "^${_lkey}=" /etc/locale.conf 2>/dev/null | tail -n 1 | cut -d= -f2- | tr -d '"' | tr -d "'" || true)"
      if [[ -n "${_lval}" ]]; then
        GDM_SYS_LOCALE="${_lval}"
        break
      fi
    done
  fi
  if [[ -z "${GDM_SYS_LOCALE}" ]]; then
    GDM_SYS_LOCALE="${LC_ALL:-${LC_MESSAGES:-${LANG:-}}}"
  fi

  GDM_BRAND_LOGO=""
  if [[ "${GDM_SYS_LOCALE}" == zh_* || "${GDM_SYS_LOCALE}" == zh-* ]] && [[ -f /usr/share/backgrounds/aero7-glass/aero7-logon-brand-zh.png ]]; then
    GDM_BRAND_LOGO="/usr/share/backgrounds/aero7-glass/aero7-logon-brand-zh.png"
  elif [[ -f /usr/share/backgrounds/aero7-glass/aero7-logon-brand.png ]]; then
    GDM_BRAND_LOGO="/usr/share/backgrounds/aero7-glass/aero7-logon-brand.png"
  elif [[ -f /usr/share/backgrounds/aero7-glass/aero7-logon-brand-zh.png ]]; then
    GDM_BRAND_LOGO="/usr/share/backgrounds/aero7-glass/aero7-logon-brand-zh.png"
  fi

  if [[ -d /etc/dconf/db/gdm.d || -d /etc/dconf/db ]]; then
    mkdir -p /etc/dconf/db/gdm.d
    GDM_DCONF_FILE="/etc/dconf/db/gdm.d/99-aero7-glass"
    : > "${GDM_DCONF_FILE}"
    if [[ -n "${GDM_BRAND_LOGO}" ]]; then
      cat >> "${GDM_DCONF_FILE}" <<GDMEOF
[org/gnome/login-screen]
logo='${GDM_BRAND_LOGO}'
GDMEOF
    fi
    if [[ "${GDM_EXT_INSTALLED}" -eq 1 ]]; then
      if [[ -s "${GDM_DCONF_FILE}" ]]; then
        printf '\n' >> "${GDM_DCONF_FILE}"
      fi
      cat >> "${GDM_DCONF_FILE}" <<'GDMEOF'
[org/gnome/shell]
disable-user-extensions=false
enabled-extensions=['aero7-logon@aero7-theme']
GDMEOF
    fi
    if [[ "${GDM_CURSORS_INSTALLED}" -eq 1 ]]; then
      if [[ -s "${GDM_DCONF_FILE}" ]]; then
        printf '\n' >> "${GDM_DCONF_FILE}"
      fi
      cat >> "${GDM_DCONF_FILE}" <<'GDMEOF'
[org/gnome/desktop/interface]
cursor-theme='Aero7-Cursors'
cursor-size=32
GDMEOF
    fi
    if [[ -s "${GDM_DCONF_FILE}" ]]; then
      chmod 0644 "${GDM_DCONF_FILE}"
    else
      rm -f "${GDM_DCONF_FILE}"
    fi
    if command -v dconf >/dev/null 2>&1; then
      dconf update >/dev/null 2>&1 || true
    fi
  fi

  TMP_GDM="$(mktemp -d)"
  trap 'rm -rf "$TMP_GDM"' EXIT

  XML_FILE="${TMP_GDM}/gnome-shell-theme.gresource.xml"
  echo '<?xml version="1.0" encoding="UTF-8"?>' > "${XML_FILE}"
  echo '<gresources>' >> "${XML_FILE}"
  echo '  <gresource prefix="/org/gnome/shell/theme">' >> "${XML_FILE}"

  for res in $(gresource list "${BACKUP}"); do
    rel="${res#/org/gnome/shell/theme/}"
    mkdir -p "${TMP_GDM}/$(dirname "${rel}")"
    gresource extract "${BACKUP}" "${res}" > "${TMP_GDM}/${rel}"
    echo "    <file>${rel}</file>" >> "${XML_FILE}"
  done

  echo '  </gresource>' >> "${XML_FILE}"
  echo '</gresources>' >> "${XML_FILE}"

  cat "${DIST_DIR}/gdm/gdm-overlay.css" >> "${TMP_GDM}/gnome-shell-dark.css"
  cat "${DIST_DIR}/gdm/gdm-overlay.css" >> "${TMP_GDM}/gnome-shell-light.css"

  glib-compile-resources --sourcedir="${TMP_GDM}" --target="${TMP_GDM}/patched.gresource" "${XML_FILE}"
  install -m 0644 "${TMP_GDM}/patched.gresource" "${GRES}"
  echo "[Aero7-Glass] GDM login screen overlay installed safely."
fi

echo "[Aero7-Glass] Installation complete!"
