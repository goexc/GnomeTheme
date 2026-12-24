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

TARGET_USER="${SUDO_USER:-${USER:-$(id -un)}}"
WITH_THEME=1
WITH_GNOME_EXT=1
WITH_APPS=1
WITH_DEFAULT_MIME=1
WITH_GDM=0
WITH_POTPLAYER_MIME=0
WITH_AERO7_DWM=0
AERO7_DWM_SRC="${AERO7_DWM_SRC:-}"
AERO7_DWM_PREFIX="${AERO7_DWM_PREFIX:-/usr/local}"
AERO7_DWM_SYSDIR="${AERO7_DWM_SYSDIR:-/usr}"

INSTALL_USAGE="Usage: $0 [--user <username>] [--with-theme|--no-theme] [--with-gnome-ext|--no-gnome-ext] [--with-apps|--no-apps] [--with-default-mime|--no-default-mime] [--with-gdm] [--with-potplayer-mime] [--with-aero7-dwm] [--aero7-dwm-src <dir>] [--aero7-dwm-prefix <dir>] [--aero7-dwm-sysdir <dir>]"

while [[ $# -gt 0 ]]; do
  case "$1" in
    -h|--help)
      echo "${INSTALL_USAGE}"
      exit 0
      ;;
    --user)
      if [[ $# -lt 2 || -z "${2:-}" ]]; then
        echo "[ERROR] --user requires a username argument." >&2
        echo "${INSTALL_USAGE}" >&2
        exit 1
      fi
      TARGET_USER="$2"
      shift 2
      ;;
    --with-theme)
      WITH_THEME=1
      shift
      ;;
    --no-theme)
      WITH_THEME=0
      shift
      ;;
    --with-gnome-ext)
      WITH_GNOME_EXT=1
      shift
      ;;
    --no-gnome-ext)
      WITH_GNOME_EXT=0
      shift
      ;;
    --with-apps)
      WITH_APPS=1
      shift
      ;;
    --no-apps)
      WITH_APPS=0
      shift
      ;;
    --with-default-mime)
      WITH_DEFAULT_MIME=1
      shift
      ;;
    --no-default-mime)
      WITH_DEFAULT_MIME=0
      shift
      ;;
    --with-gdm)
      WITH_GDM=1
      shift
      ;;
    --with-potplayer-mime)
      WITH_POTPLAYER_MIME=1
      shift
      ;;
    --with-aero7-dwm)
      WITH_AERO7_DWM=1
      shift
      ;;
    --aero7-dwm-src)
      if [[ $# -lt 2 || -z "${2:-}" ]]; then
        echo "[ERROR] --aero7-dwm-src requires a directory argument." >&2
        echo "${INSTALL_USAGE}" >&2
        exit 1
      fi
      AERO7_DWM_SRC="$2"
      shift 2
      ;;
    --aero7-dwm-src=*)
      AERO7_DWM_SRC="${1#*=}"
      if [[ -z "${AERO7_DWM_SRC}" ]]; then
        echo "[ERROR] --aero7-dwm-src requires a directory argument." >&2
        echo "${INSTALL_USAGE}" >&2
        exit 1
      fi
      shift
      ;;
    --aero7-dwm-prefix)
      if [[ $# -lt 2 || -z "${2:-}" ]]; then
        echo "[ERROR] --aero7-dwm-prefix requires a directory argument." >&2
        echo "${INSTALL_USAGE}" >&2
        exit 1
      fi
      AERO7_DWM_PREFIX="$2"
      shift 2
      ;;
    --aero7-dwm-prefix=*)
      AERO7_DWM_PREFIX="${1#*=}"
      if [[ -z "${AERO7_DWM_PREFIX}" ]]; then
        echo "[ERROR] --aero7-dwm-prefix requires a directory argument." >&2
        echo "${INSTALL_USAGE}" >&2
        exit 1
      fi
      shift
      ;;
    --aero7-dwm-sysdir)
      if [[ $# -lt 2 || -z "${2:-}" ]]; then
        echo "[ERROR] --aero7-dwm-sysdir requires a directory argument." >&2
        echo "${INSTALL_USAGE}" >&2
        exit 1
      fi
      AERO7_DWM_SYSDIR="$2"
      shift 2
      ;;
    --aero7-dwm-sysdir=*)
      AERO7_DWM_SYSDIR="${1#*=}"
      if [[ -z "${AERO7_DWM_SYSDIR}" ]]; then
        echo "[ERROR] --aero7-dwm-sysdir requires a directory argument." >&2
        echo "${INSTALL_USAGE}" >&2
        exit 1
      fi
      shift
      ;;
    *)
      echo "Unknown option: $1" >&2
      echo "${INSTALL_USAGE}" >&2
      exit 1
      ;;
  esac
done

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

echo "[Aero7-Glass] Installing for user '${TARGET_USER}' (UID ${TARGET_UID}, HOME ${TARGET_HOME})"

WALL_DIR="${TARGET_HOME}/.local/share/backgrounds/aero7-glass"
FONT_INSTALLED_SEGOE=0
FONT_INSTALLED_MSYH=0
FONT_INSTALLED_CONSOLA=0
SOUND_THEME_INSTALLED=0

if [[ "${WITH_THEME}" -eq 1 ]]; then
# 1. Install Themes (~/.themes/Aero7-Glass, ~/.config/gtk-4.0, ~/.config/gtk-3.0)
mkdir -p "${TARGET_HOME}/.themes" "${TARGET_HOME}/.config/gtk-4.0" "${TARGET_HOME}/.config/gtk-3.0"
rm -rf "${TARGET_HOME}/.themes/Aero7-Glass"
cp -r "${DIST_DIR}/themes/Aero7-Glass" "${TARGET_HOME}/.themes/Aero7-Glass"

if [[ -f "${TARGET_HOME}/.config/gtk-4.0/gtk.css" && ! -f "${TARGET_HOME}/.config/gtk-4.0/gtk.css.aero7-backup" ]]; then
  cp "${TARGET_HOME}/.config/gtk-4.0/gtk.css" "${TARGET_HOME}/.config/gtk-4.0/gtk.css.aero7-backup"
fi
cp "${DIST_DIR}/themes/Aero7-Glass/gtk-4.0/gtk.css" "${TARGET_HOME}/.config/gtk-4.0/gtk.css"
if [[ -d "${DIST_DIR}/themes/Aero7-Glass/gtk-4.0/assets" ]]; then
  mkdir -p "${TARGET_HOME}/.config/gtk-4.0/assets"
  for _gtk_sub in msstyles dwm; do
    if [[ -d "${DIST_DIR}/themes/Aero7-Glass/gtk-4.0/assets/${_gtk_sub}" ]]; then
      rm -rf "${TARGET_HOME}/.config/gtk-4.0/assets/${_gtk_sub}"
      cp -r "${DIST_DIR}/themes/Aero7-Glass/gtk-4.0/assets/${_gtk_sub}" "${TARGET_HOME}/.config/gtk-4.0/assets/${_gtk_sub}"
    fi
  done
fi

# 1b. Configure crisp GTK 4.16 manual hinted font rendering & always-visible Win7 scrollbars
if [[ -f "${TARGET_HOME}/.config/gtk-4.0/settings.ini" && ! -f "${TARGET_HOME}/.config/gtk-4.0/settings.ini.aero7-backup" ]]; then
  cp "${TARGET_HOME}/.config/gtk-4.0/settings.ini" "${TARGET_HOME}/.config/gtk-4.0/settings.ini.aero7-backup"
fi
cat > "${TARGET_HOME}/.config/gtk-4.0/settings.ini" <<'GTK4INI'
[Settings]
gtk-font-rendering=manual
gtk-hint-font-metrics=true
gtk-xft-antialias=1
gtk-xft-hinting=1
gtk-xft-hintstyle=hintfull
gtk-xft-rgba=rgb
gtk-overlay-scrolling=0
GTK4INI

# 1c. Configure symmetric GTK 3.0 Win7 behavior (Alt-reveal mnemonics, always-visible scrollbars & animations)
if [[ -f "${TARGET_HOME}/.config/gtk-3.0/settings.ini" && ! -f "${TARGET_HOME}/.config/gtk-3.0/settings.ini.aero7-backup" ]]; then
  cp "${TARGET_HOME}/.config/gtk-3.0/settings.ini" "${TARGET_HOME}/.config/gtk-3.0/settings.ini.aero7-backup"
fi
cat > "${TARGET_HOME}/.config/gtk-3.0/settings.ini" <<'GTK3INI'
[Settings]
gtk-overlay-scrolling=0
gtk-auto-mnemonics=1
gtk-enable-animations=1
gtk-hint-font-metrics=1
GTK3INI

# 2. Install Icon & XCursor Themes (Standard, Large & Extra Large Win7 Aero system schemes)
mkdir -p "${TARGET_HOME}/.local/share/icons" "${TARGET_HOME}/.icons"
rm -rf "${TARGET_HOME}/.local/share/icons/Aero7-Glass"
cp -r "${DIST_DIR}/icons/Aero7-Glass" "${TARGET_HOME}/.local/share/icons/Aero7-Glass"
for cur_theme in Aero7-Cursors Aero7-Cursors-Large Aero7-Cursors-XL; do
  rm -rf "${TARGET_HOME}/.local/share/icons/${cur_theme}" "${TARGET_HOME}/.icons/${cur_theme}"
  if [[ -d "${DIST_DIR}/cursors/${cur_theme}" ]]; then
    cp -r "${DIST_DIR}/cursors/${cur_theme}" "${TARGET_HOME}/.local/share/icons/${cur_theme}"
    ln -s "${TARGET_HOME}/.local/share/icons/${cur_theme}" "${TARGET_HOME}/.icons/${cur_theme}"
  fi
done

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

# 3b. Install Optional Local BYOA Fonts (Segoe UI, Microsoft YaHei, Consolas, SimSun; .ttf/.ttc)
FONT_INSTALLED_SEGOE=0
FONT_INSTALLED_MSYH=0
FONT_INSTALLED_CONSOLA=0
if [[ -d "${DIST_DIR}/fonts" ]] && { compgen -G "${DIST_DIR}/fonts/*.ttf" >/dev/null || compgen -G "${DIST_DIR}/fonts/*.ttc" >/dev/null; }; then
  FONT_DIR="${TARGET_HOME}/.local/share/fonts/aero7-win7"
  mkdir -p "${FONT_DIR}"
  for _fext in ttf ttc; do
    if compgen -G "${DIST_DIR}/fonts/*.${_fext}" >/dev/null; then
      cp "${DIST_DIR}/fonts/"*."${_fext}" "${FONT_DIR}/"
    fi
  done
  if [[ -f "${FONT_DIR}/segoeui.ttf" ]]; then
    FONT_INSTALLED_SEGOE=1
  fi
  if [[ -f "${FONT_DIR}/msyh.ttf" || -f "${FONT_DIR}/msyh.ttc" ]]; then
    FONT_INSTALLED_MSYH=1
  fi
  if [[ -f "${FONT_DIR}/consola.ttf" ]]; then
    FONT_INSTALLED_CONSOLA=1
  fi
  echo "[Aero7-Glass] Installed local BYOA fonts -> ${FONT_DIR} (Segoe=${FONT_INSTALLED_SEGOE}, YaHei=${FONT_INSTALLED_MSYH}, Consolas=${FONT_INSTALLED_CONSOLA})"
fi

# 3b-bis. Install Fontconfig crisp hinting + Segoe UI/Microsoft YaHei fallback profile & FreeType v40 env
if [[ -f "${DIST_DIR}/fontconfig/65-aero7-win7-fonts.conf" ]]; then
  FC_CONF_DIR="${TARGET_HOME}/.config/fontconfig/conf.d"
  FC_CONF_DST="${FC_CONF_DIR}/65-aero7-win7-fonts.conf"
  mkdir -p "${FC_CONF_DIR}"
  if [[ -f "${FC_CONF_DST}" && ! -f "${FC_CONF_DST}.aero7-backup" ]]; then
    if ! grep -Fq "Aero7 Glass Suite" "${FC_CONF_DST}" 2>/dev/null; then
      cp "${FC_CONF_DST}" "${FC_CONF_DST}.aero7-backup"
    fi
  fi
  cp "${DIST_DIR}/fontconfig/65-aero7-win7-fonts.conf" "${FC_CONF_DST}"
  echo "[Aero7-Glass] Installed Fontconfig crisp profile -> ${FC_CONF_DST}"
fi

ENV_D_DIR="${TARGET_HOME}/.config/environment.d"
mkdir -p "${ENV_D_DIR}"
cat > "${ENV_D_DIR}/90-aero7-fonts.conf" <<'FTENV'
# Aero7 Glass Suite (ADR-0003): FreeType TrueType v40 ClearType-compatible bytecode interpreter
FREETYPE_PROPERTIES=truetype:interpreter-version=40
FTENV

# 3b-ii. M16.4: Guard GTK4 against Lavapipe (lvp_icd) CPU-Vulkan fallback on VMs / non-Vulkan GPUs.
# Only apply GSK_RENDERER=ngl when NO hardware KMS GPU driver + matching hardware Vulkan ICD is active;
# preserve native hardware GskVulkanRenderer on bare-metal NVIDIA / AMD / Intel GPUs.
detect_hardware_vulkan_gpu() {
  local icd_dirs=("/usr/share/vulkan/icd.d" "/etc/vulkan/icd.d")
  local drv_link drv_name icd_dir
  for drv_link in /sys/class/drm/card*/device/driver; do
    [[ -L "${drv_link}" ]] || continue
    drv_name="$(basename "$(readlink -f "${drv_link}" 2>/dev/null || true)")"
    case "${drv_name}" in
      nvidia)
        for icd_dir in "${icd_dirs[@]}"; do
          if compgen -G "${icd_dir}/nvidia_icd*.json" >/dev/null 2>&1; then
            echo "nvidia"
            return 0
          fi
        done
        ;;
      amdgpu|radeon)
        for icd_dir in "${icd_dirs[@]}"; do
          if compgen -G "${icd_dir}/radeon_icd*.json" >/dev/null 2>&1 || compgen -G "${icd_dir}/amd_icd*.json" >/dev/null 2>&1; then
            echo "${drv_name}"
            return 0
          fi
        done
        ;;
      i915|xe)
        for icd_dir in "${icd_dirs[@]}"; do
          if compgen -G "${icd_dir}/intel_icd*.json" >/dev/null 2>&1 || compgen -G "${icd_dir}/intel_hasvk_icd*.json" >/dev/null 2>&1; then
            echo "${drv_name}"
            return 0
          fi
        done
        ;;
      nouveau)
        for icd_dir in "${icd_dirs[@]}"; do
          if compgen -G "${icd_dir}/nouveau_icd*.json" >/dev/null 2>&1; then
            echo "nouveau"
            return 0
          fi
        done
        ;;
    esac
  done
  return 1
}

GSK_ENV_FILE="${ENV_D_DIR}/90-aero7-gsk.conf"
HW_VULKAN_DRV="$(detect_hardware_vulkan_gpu 2>/dev/null || true)"
if [[ -n "${HW_VULKAN_DRV}" ]]; then
  if [[ -f "${GSK_ENV_FILE}" ]] && grep -q "Aero7 Glass Suite" "${GSK_ENV_FILE}" 2>/dev/null; then
    rm -f "${GSK_ENV_FILE}"
  fi
  echo "[Aero7-Glass] Hardware Vulkan GPU detected (${HW_VULKAN_DRV}) -> keeping native GTK4 Vulkan renderer"
else
  if [[ -f "${GSK_ENV_FILE}" && ! -f "${GSK_ENV_FILE}.aero7-backup" ]] && ! grep -q "Aero7 Glass Suite" "${GSK_ENV_FILE}" 2>/dev/null; then
    cp -a "${GSK_ENV_FILE}" "${GSK_ENV_FILE}.aero7-backup"
  fi
  cat > "${GSK_ENV_FILE}" <<'GSKENV'
# Aero7 Glass Suite (M16.4): Avoid CPU Lavapipe (lvp_icd) software Vulkan fallback in VMs / non-Vulkan GPUs
GSK_RENDERER=ngl
GSKENV
  echo "[Aero7-Glass] No hardware Vulkan GPU detected -> installed GTK4 NGL guard (${GSK_ENV_FILE})"
fi

if command -v fc-cache >/dev/null 2>&1; then
  run_as_user "fc-cache -f" >/dev/null 2>&1 || fc-cache -f >/dev/null 2>&1 || true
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

# 3f. Install Optional Local BYOA DWM Skin Textures for aero7-dwm (gitignored local-assets/dwm -> ~/.local/share/aero7-glass/byoa-dwm)
if [[ -d "${DIST_DIR}/byoa-dwm" ]] && compgen -G "${DIST_DIR}/byoa-dwm/*" >/dev/null; then
  USER_DWM_SKIN_DIR="${TARGET_HOME}/.local/share/aero7-glass/byoa-dwm"
  mkdir -p "${TARGET_HOME}/.local/share/aero7-glass"
  rm -rf "${USER_DWM_SKIN_DIR}"
  cp -r "${DIST_DIR}/byoa-dwm" "${USER_DWM_SKIN_DIR}"
  echo "[Aero7-Glass] Installed optional local BYOA DWM skin textures -> ${USER_DWM_SKIN_DIR}"
fi

# 3g. Install AeroThemeAtlas 9-Slice & Shell Sprites (clean-room default + optional local BYOA override -> ~/.local/share/aero7-glass/atlas)
if [[ -d "${DIST_DIR}/atlas" ]] && compgen -G "${DIST_DIR}/atlas/*" >/dev/null; then
  USER_ATLAS_DIR="${TARGET_HOME}/.local/share/aero7-glass/atlas"
  mkdir -p "${TARGET_HOME}/.local/share/aero7-glass"
  rm -rf "${USER_ATLAS_DIR}"
  cp -r "${DIST_DIR}/atlas" "${USER_ATLAS_DIR}"
  echo "[Aero7-Glass] Installed AeroThemeAtlas sprites -> ${USER_ATLAS_DIR}"
fi

# 3h. Install Clean-Room Qt6/Qt5 Aero7 QSS Stylesheet (CTL2-21; opt-in via AERO7_QT_QSS, strictly exempting potplayer-linux)
if [[ -d "${DIST_DIR}/qt" ]] && compgen -G "${DIST_DIR}/qt/*" >/dev/null; then
  USER_QT_DIR="${TARGET_HOME}/.local/share/aero7-glass/qt"
  mkdir -p "${TARGET_HOME}/.local/share/aero7-glass"
  rm -rf "${USER_QT_DIR}"
  cp -r "${DIST_DIR}/qt" "${USER_QT_DIR}"
  echo "[Aero7-Glass] Installed clean-room Qt6/Qt5 Aero7 QSS -> ${USER_QT_DIR}"
fi

# 3i. Install Compiled Win7 aero.msstyles 9-Slice Pack & DWM Manifest (ADR-0005 L17 -> ~/.local/share/aero7-glass/msstyles)
if [[ -d "${DIST_DIR}/msstyles" ]] && compgen -G "${DIST_DIR}/msstyles/*" >/dev/null; then
  USER_MSSTYLES_DIR="${TARGET_HOME}/.local/share/aero7-glass/msstyles"
  mkdir -p "${TARGET_HOME}/.local/share/aero7-glass"
  rm -rf "${USER_MSSTYLES_DIR}"
  cp -r "${DIST_DIR}/msstyles" "${USER_MSSTYLES_DIR}"
  echo "[Aero7-Glass] Installed Win7 aero.msstyles 9-slice pack -> ${USER_MSSTYLES_DIR}"
fi
fi

# 4. Install GNOME Shell Extension (when enabled) + compile shared GSettings schema
EXT_DIR="${TARGET_HOME}/.local/share/gnome-shell/extensions/${EXT_UUID}"
USER_SCHEMAS_DIR="${TARGET_HOME}/.local/share/glib-2.0/schemas"
AERO7_SCHEMA_SRC="${DIST_DIR}/extension/${EXT_UUID}/schemas/org.gnome.shell.extensions.aero7-glass.gschema.xml"
if [[ "${WITH_GNOME_EXT}" -eq 1 ]]; then
  mkdir -p "${TARGET_HOME}/.local/share/gnome-shell/extensions"
  rm -rf "${EXT_DIR}"
  mkdir -p "${EXT_DIR}"
  cp -a "${DIST_DIR}/extension/${EXT_UUID}/." "${EXT_DIR}/"
  glib-compile-schemas "${EXT_DIR}/schemas"
fi
if [[ "${WITH_THEME}" -eq 1 || "${WITH_APPS}" -eq 1 || "${WITH_AERO7_DWM}" -eq 1 || "${WITH_GNOME_EXT}" -eq 1 ]] && [[ -f "${AERO7_SCHEMA_SRC}" ]]; then
  mkdir -p "${USER_SCHEMAS_DIR}"
  cp -f "${AERO7_SCHEMA_SRC}" "${USER_SCHEMAS_DIR}/org.gnome.shell.extensions.aero7-glass.gschema.xml"
  if command -v glib-compile-schemas >/dev/null 2>&1; then
    glib-compile-schemas "${USER_SCHEMAS_DIR}" 2>/dev/null || true
  fi
fi

# Shared canonical common directory for all native GTK4 Aero7 apps
AERO_APPS_DIR="${TARGET_HOME}/.local/share/aero7-apps"
AERO_COMMON_DIR="${AERO_APPS_DIR}/common"
EXPLORER_DIR="${TARGET_HOME}/.local/share/aero7-explorer"
EXPLORER_BIN="${TARGET_HOME}/.local/bin/aero7-explorer"
TASKMGR_DIR="${TARGET_HOME}/.local/share/aero7-taskmgr"
TASKMGR_BIN="${TARGET_HOME}/.local/bin/aero7-taskmgr"
APPS_DIR="${TARGET_HOME}/.local/share/applications"

if [[ "${WITH_APPS}" -eq 1 ]]; then
# 4b. Install Native GTK4 Aero7 File Explorer (1:1 Windows 7 Explorer)
if [[ -d "${DIST_DIR}/explorer" ]]; then
  mkdir -p "${TARGET_HOME}/.local/bin" "${APPS_DIR}"
  rm -rf "${EXPLORER_DIR}"
  mkdir -p "${EXPLORER_DIR}"
  cp -a "${DIST_DIR}/explorer/." "${EXPLORER_DIR}/"
  chmod +x "${EXPLORER_DIR}/aero7_explorer.py"
  cat > "${EXPLORER_BIN}" <<EOF
#!/usr/bin/env bash
export PYTHONPATH="${AERO_COMMON_DIR}\${PYTHONPATH:+:\${PYTHONPATH}}"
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
rm -f "${APPS_DIR}/org.aero7.TaskMgr.desktop"
if [[ -d "${DIST_DIR}/taskmgr" ]]; then
  mkdir -p "${TARGET_HOME}/.local/bin" "${APPS_DIR}"
  rm -rf "${TASKMGR_DIR}"
  mkdir -p "${TASKMGR_DIR}"
  cp -a "${DIST_DIR}/taskmgr/." "${TASKMGR_DIR}/"
  chmod +x "${TASKMGR_DIR}/aero7_taskmgr.py"
  cat > "${TASKMGR_BIN}" <<EOF
#!/usr/bin/env bash
export PYTHONPATH="${AERO_COMMON_DIR}\${PYTHONPATH:+:\${PYTHONPATH}}"
exec python3 "${TASKMGR_DIR}/aero7_taskmgr.py" "\$@"
EOF
  chmod +x "${TASKMGR_BIN}"
  sed "s|{{BIN_PATH}}|${TASKMGR_BIN}|g" "${TASKMGR_DIR}/org.aero7.TaskManager.desktop.tmpl" > "${APPS_DIR}/org.aero7.TaskManager.desktop"
  rm -f "${TASKMGR_DIR}/org.aero7.TaskManager.desktop.tmpl"
fi

# 4d. Install Native GTK4 Aero7 Core Apps Suite (PhotoViewer, Calc, Notepad, Run, ControlPanel, Gadgets, Snipping, Shutdown)
if [[ -d "${DIST_DIR}/apps" ]]; then
  mkdir -p "${TARGET_HOME}/.local/bin" "${APPS_DIR}"
  rm -rf "${AERO_APPS_DIR}"
  mkdir -p "${AERO_APPS_DIR}"
  cp -a "${DIST_DIR}/apps/." "${AERO_APPS_DIR}/"

  install_aero_app() {
    local sub="$1" py_file="$2" bin_name="$3" desktop_id="$4"
    local script="${AERO_APPS_DIR}/${sub}/${py_file}"
    local bin_path="${TARGET_HOME}/.local/bin/${bin_name}"
    local tmpl="${AERO_APPS_DIR}/${sub}/${desktop_id}.desktop.tmpl"
    if [[ -f "${script}" ]]; then
      chmod +x "${script}"
      cat > "${bin_path}" <<EOF
#!/usr/bin/env bash
export PYTHONPATH="${AERO_COMMON_DIR}\${PYTHONPATH:+:\${PYTHONPATH}}"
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
  install_aero_app "cmd"          "aero7_cmd.py"           "aero7-cmd"           "org.aero7.CommandPrompt"

  # Standalone Windows 7 Font Viewer CLI wrapper + MIME desktop entry (M23 Option A)
  FONTVIEW_SCRIPT="${AERO_APPS_DIR}/controlpanel/dialogs/fontview_dialog.py"
  FONTVIEW_BIN="${TARGET_HOME}/.local/bin/aero7-fontview"
  FONTVIEW_TMPL="${AERO_APPS_DIR}/controlpanel/org.aero7.FontViewer.desktop.tmpl"
  if [[ -f "${FONTVIEW_SCRIPT}" ]]; then
    chmod +x "${FONTVIEW_SCRIPT}"
    cat > "${FONTVIEW_BIN}" <<EOF
#!/usr/bin/env bash
export PYTHONPATH="${AERO_COMMON_DIR}\${PYTHONPATH:+:\${PYTHONPATH}}"
exec python3 "${FONTVIEW_SCRIPT}" "\$@"
EOF
    chmod +x "${FONTVIEW_BIN}"
    if [[ -f "${FONTVIEW_TMPL}" ]]; then
      sed "s|{{BIN_PATH}}|${FONTVIEW_BIN}|g" "${FONTVIEW_TMPL}" > "${APPS_DIR}/org.aero7.FontViewer.desktop"
      rm -f "${FONTVIEW_TMPL}"
    fi
  fi

  if command -v update-desktop-database >/dev/null 2>&1; then
    update-desktop-database "${APPS_DIR}" >/dev/null 2>&1 || true
  fi
fi
fi

# Record system release version marker when installed from an RPM/versioned payload
if [[ -f "${DIST_DIR}/.release-version" ]]; then
  mkdir -p "${TARGET_HOME}/.config/aero7-glass"
  cp -f "${DIST_DIR}/.release-version" "${TARGET_HOME}/.config/aero7-glass/.release-version"
fi

# Fix ownership if run as root (including newly created parent directories)
if [[ "$(id -u)" -eq 0 ]]; then
  TARGET_GROUP="$(id -gn "${TARGET_USER}" 2>/dev/null || echo "${TARGET_USER}")"
  for pdir in \
    "${TARGET_HOME}/.config" \
    "${TARGET_HOME}/.local" \
    "${TARGET_HOME}/.local/share" \
    "${TARGET_HOME}/.local/bin"; do
    if [[ -d "${pdir}" && "$(stat -c '%u' "${pdir}" 2>/dev/null || echo -1)" -eq 0 ]]; then
      chown "${TARGET_USER}:${TARGET_GROUP}" "${pdir}"
    fi
  done
  CHOWN_DIRS=()
  for cdir in \
    "${TARGET_HOME}/.themes" \
    "${TARGET_HOME}/.config/gtk-4.0" \
    "${TARGET_HOME}/.config/gtk-3.0" \
    "${TARGET_HOME}/.local/share/icons" \
    "${TARGET_HOME}/.icons" \
    "${TARGET_HOME}/.local/share/backgrounds" \
    "${TARGET_HOME}/.local/share/gnome-shell" \
    "${TARGET_HOME}/.local/share/glib-2.0" \
    "${TARGET_HOME}/.local/share/aero7-explorer" \
    "${TARGET_HOME}/.local/share/aero7-taskmgr" \
    "${TARGET_HOME}/.local/share/aero7-apps" \
    "${TARGET_HOME}/.local/share/applications" \
    "${TARGET_HOME}/.local/bin" \
    "${TARGET_HOME}/.local/share/fonts" \
    "${TARGET_HOME}/.local/share/sounds" \
    "${TARGET_HOME}/.local/share/aero7-avatars" \
    "${TARGET_HOME}/.local/share/aero7-glass" \
    "${TARGET_HOME}/.config/aero7-glass" \
    "${TARGET_HOME}/.config/autostart" \
    "${TARGET_HOME}/.config/fontconfig" \
    "${TARGET_HOME}/.config/environment.d"; do
    [[ -d "${cdir}" ]] && CHOWN_DIRS+=("${cdir}")
  done
  if [[ "${#CHOWN_DIRS[@]}" -gt 0 ]]; then
    chown -R "${TARGET_USER}:${TARGET_GROUP}" "${CHOWN_DIRS[@]}"
  fi
fi

# 5. Apply User GSettings (safe, non-destructive)
DESK_URI="file://${WALL_DIR}/aero7-desktop.png"
LOGON_URI="file://${WALL_DIR}/aero7-logon.png"
[[ -f "${WALL_DIR}/aero7-desktop.png" ]] || DESK_URI="file://${WALL_DIR}/aero7-desktop.svg"
[[ -f "${WALL_DIR}/aero7-logon.png" ]] || LOGON_URI="file://${WALL_DIR}/aero7-logon.svg"

if [[ -S "/run/user/${TARGET_UID}/bus" ]]; then
  if [[ "${WITH_THEME}" -eq 1 ]]; then
  echo "[Aero7-Glass] Applying desktop theme & display GSettings..."
  run_as_user "gsettings set org.gnome.desktop.interface color-scheme 'default'"
  run_as_user "gsettings set org.gnome.desktop.interface gtk-theme 'Aero7-Glass'"
  run_as_user "gsettings set org.gnome.desktop.interface icon-theme 'Aero7-Glass'"
  # Toggle cursor-theme briefly so Mutter/Wayland flushes cached XCursor surfaces immediately
  run_as_user "gsettings set org.gnome.desktop.interface cursor-theme 'Adwaita'" 2>/dev/null || true
  run_as_user "gsettings set org.gnome.desktop.interface cursor-theme 'Aero7-Cursors'"
  run_as_user "gsettings set org.gnome.desktop.interface cursor-size 32"
  if [[ "${FONT_INSTALLED_SEGOE}" -eq 1 ]]; then
    run_as_user "gsettings set org.gnome.desktop.interface font-name 'Segoe UI 9'"
    run_as_user "gsettings set org.gnome.desktop.interface document-font-name 'Segoe UI 9'" 2>/dev/null || true
  else
    run_as_user "gsettings set org.gnome.desktop.interface font-name 'Noto Sans 9'"
  fi
  if [[ "${FONT_INSTALLED_CONSOLA}" -eq 1 ]]; then
    run_as_user "gsettings set org.gnome.desktop.interface monospace-font-name 'Consolas 9'" 2>/dev/null || true
  fi
  # ADR-0003 (L10-L12): Lock 100% integer compositor scale (built-in Win7 125% UI geometry) and
  # decouple crisp text size via curated integer-DPI text-scaling-factor (default 1.25 = 120 DPI / 15px @ 9pt)
  run_as_user "gsettings set org.gnome.desktop.interface text-scaling-factor 1.25" 2>/dev/null || true
  if [[ "${SOUND_THEME_INSTALLED}" -eq 1 ]]; then
    run_as_user "gsettings set org.gnome.desktop.sound event-sounds true" 2>/dev/null || true
    run_as_user "gsettings set org.gnome.desktop.sound theme-name 'Aero7-Sounds'" 2>/dev/null || true
    run_as_user "gsettings set org.gnome.desktop.sound input-feedback-sounds false" 2>/dev/null || true
  fi
  run_as_user "gsettings set org.gnome.desktop.interface font-antialiasing 'rgba'"
  run_as_user "gsettings set org.gnome.desktop.interface font-hinting 'full'"
  run_as_user "gsettings set org.gnome.desktop.wm.preferences button-layout ':minimize,maximize,close'"
  run_as_user "gsettings set org.gnome.desktop.background picture-uri '${DESK_URI}'"
  run_as_user "gsettings set org.gnome.desktop.background picture-uri-dark '${DESK_URI}'"
  run_as_user "gsettings set org.gnome.desktop.background picture-options 'zoom'"
  run_as_user "gsettings set org.gnome.desktop.screensaver picture-uri '${LOGON_URI}'"
  # ADR-0003 L10: Disable Wayland fractional scaling (`scale-monitor-framebuffer`) to keep 100% integer 1:1 pixel output
  python3 - "${TARGET_USER}" "${TARGET_UID}" <<'PY' 2>/dev/null || true
import ast, os, pwd, shlex, shutil, subprocess, sys
user, uid = sys.argv[1], sys.argv[2]
def run_cmd(args):
    env = os.environ.copy()
    env.setdefault("XDG_RUNTIME_DIR", f"/run/user/{uid}")
    env.setdefault("DBUS_SESSION_BUS_ADDRESS", f"unix:path=/run/user/{uid}/bus")
    try:
        cur_user = pwd.getpwuid(os.geteuid()).pw_name
    except KeyError:
        cur_user = ""
    if os.geteuid() != 0 or cur_user == user:
        cmd = args
    elif shutil.which("runuser"):
        cmd = ["runuser", "-u", user, "--", "env", f"XDG_RUNTIME_DIR=/run/user/{uid}", f"DBUS_SESSION_BUS_ADDRESS=unix:path=/run/user/{uid}/bus", *args]
    else:
        cmd = ["su", "-s", "/bin/bash", user, "-c", f"XDG_RUNTIME_DIR=/run/user/{uid} DBUS_SESSION_BUS_ADDRESS=unix:path=/run/user/{uid}/bus " + " ".join(shlex.quote(a) for a in args)]
    return subprocess.run(cmd, capture_output=True, text=True, env=env)

r = run_cmd(["gsettings", "get", "org.gnome.mutter", "experimental-features"])
if r.returncode == 0:
    raw = r.stdout.strip()
    feats = [] if raw.startswith("@as") else ast.literal_eval(raw)
    cleaned = [f for f in feats if f not in ("scale-monitor-framebuffer", "xwayland-native-scaling")]
    val = "@as []" if not cleaned else "[" + ", ".join(f"'{e}'" for e in cleaned) + "]"
    run_cmd(["gsettings", "set", "org.gnome.mutter", "experimental-features", val])

if shutil.which("gdctl"):
    import re
    sr = run_cmd(["gdctl", "show"])
    if sr.returncode == 0 and sr.stdout:
        # Parse Mutter 49 `gdctl show` tree blocks to safely lock 100% integer scale (1.0x)
        monitors = []
        in_logical = False
        in_mon_list = False
        cur = None
        for ln in sr.stdout.splitlines():
            if "Logical monitors:" in ln:
                in_logical = True
                continue
            if not in_logical:
                continue
            if re.search(r"Logical monitor #\d+", ln):
                cur = {"x": 0, "y": 0, "scale": 1.0, "primary": False, "connectors": []}
                monitors.append(cur)
                in_mon_list = False
                continue
            if cur is None:
                continue
            m_pos = re.search(r"Position:\s*\((\d+),\s*(\d+)\)", ln)
            if m_pos:
                cur["x"], cur["y"] = int(m_pos.group(1)), int(m_pos.group(2))
                continue
            m_sc = re.search(r"Scale:\s*([0-9.]+)", ln)
            if m_sc:
                cur["scale"] = float(m_sc.group(1))
                continue
            if "Primary: yes" in ln:
                cur["primary"] = True
                continue
            if re.search(r"Monitors:\s*\(\d+\)", ln):
                in_mon_list = True
                continue
            if in_mon_list:
                cleaned_ln = re.sub(r"^[\s│├└─|`+-]+", "", ln)
                m_conn = re.match(r"([A-Za-z][A-Za-z0-9._-]+)\s*\(", cleaned_ln)
                if m_conn:
                    cur["connectors"].append(m_conn.group(1))
        if monitors and any(abs(m["scale"] - 1.0) > 0.02 for m in monitors):
            argv = ["gdctl", "set", "-P"]
            for m in monitors:
                if not m["connectors"]:
                    continue
                argv.append("-L")
                for c in m["connectors"]:
                    argv.extend(["-M", c])
                argv.extend(["--scale", "1"])
                if m["primary"]:
                    argv.append("--primary")
                if len(monitors) > 1:
                    argv.extend(["--x", str(m["x"]), "--y", str(m["y"])])
            if "-M" in argv:
                run_cmd(argv)
PY
  # Ensure Aero7 Shell/DWM shared schema uses Win7 125% UI baseline (50px taskbar, ui-scale-factor=1.25) on 100% integer screen
  AERO7_ACTIVE_SCHEMA_DIR=""
  if [[ -f "${EXT_DIR}/schemas/gschemas.compiled" ]]; then
    AERO7_ACTIVE_SCHEMA_DIR="${EXT_DIR}/schemas"
  elif [[ -f "${USER_SCHEMAS_DIR}/gschemas.compiled" ]]; then
    AERO7_ACTIVE_SCHEMA_DIR="${USER_SCHEMAS_DIR}"
  fi
  if [[ -n "${AERO7_ACTIVE_SCHEMA_DIR}" ]]; then
    run_as_user "gsettings --schemadir '${AERO7_ACTIVE_SCHEMA_DIR}' set org.gnome.shell.extensions.aero7-glass taskbar-height 50" 2>/dev/null || true
    run_as_user "gsettings --schemadir '${AERO7_ACTIVE_SCHEMA_DIR}' set org.gnome.shell.extensions.aero7-glass ui-scale-factor 1.25" 2>/dev/null || true
  fi
  fi

  if [[ "${WITH_GNOME_EXT}" -eq 1 ]]; then
  echo "[Aero7-Glass] Applying GNOME Shell extension & shell behavior GSettings..."
  run_as_user "gsettings set org.gnome.desktop.interface enable-hot-corners false"
  # Separate Alt+Tab (2D glass switcher) from Super+Tab (Aero7 Flip 3D), matching Windows 7 behavior
  run_as_user "gsettings set org.gnome.desktop.wm.keybindings switch-applications \"['<Alt>Tab']\""
  run_as_user "gsettings set org.gnome.desktop.wm.keybindings switch-applications-backward \"['<Shift><Alt>Tab']\""

  # Enable User Theme extension if installed (supports both live and post-relogin activation)
  if [[ -d "/usr/share/gnome-shell/extensions/user-theme@gnome-shell-extensions.gcampax.github.com" ]]; then
    run_as_user "gnome-extensions enable user-theme@gnome-shell-extensions.gcampax.github.com" 2>/dev/null || true
    USER_THEME_SCHEMA="/usr/share/gnome-shell/extensions/user-theme@gnome-shell-extensions.gcampax.github.com/schemas"
    if [[ "${WITH_THEME}" -eq 1 ]]; then
      if [[ -d "${USER_THEME_SCHEMA}" ]]; then
        run_as_user "gsettings --schemadir '${USER_THEME_SCHEMA}' set org.gnome.shell.extensions.user-theme name 'Aero7-Glass'" 2>/dev/null || true
      else
        run_as_user "gsettings set org.gnome.shell.extensions.user-theme name 'Aero7-Glass'" 2>/dev/null || true
      fi
    fi
  fi

  # Ensure aero7-glass and user-theme are enabled; disable stock non-draggable
  # desktop-icons (replaced by Aero7 native draggable Win7 desktop icons) and distro watermark logo
  python3 - "${TARGET_USER}" "${TARGET_UID}" "${EXT_UUID}" <<'PY'
import ast, os, pwd, shlex, shutil, subprocess, sys
user, uid, uuid = sys.argv[1], sys.argv[2], sys.argv[3]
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

env = gset_env()
raw = subprocess.check_output(gset_cmd(["get", "org.gnome.shell", "enabled-extensions"]), text=True, env=env).strip()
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
subprocess.check_call(gset_cmd(["set", "org.gnome.shell", "enabled-extensions", val]), env=env)
PY
  run_as_user "gsettings reset org.gnome.shell disabled-extensions" 2>/dev/null || true
  run_as_user "gnome-extensions disable background-logo@fedorahosted.org" 2>/dev/null || true
  run_as_user "gnome-extensions disable desktop-icons@gnome-shell-extensions.gcampax.github.com" 2>/dev/null || true
  run_as_user "gnome-extensions enable '${EXT_UUID}'" 2>/dev/null || true
  fi

  # Register Aero7 Explorer & Core Apps as default MIME handlers + pin on Superbar
  if [[ "${WITH_APPS}" -eq 1 && "${WITH_DEFAULT_MIME}" -eq 1 ]]; then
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
  if [[ -f "${APPS_DIR}/org.aero7.FontViewer.desktop" ]]; then
    for mt in font/ttf font/otf font/collection application/x-font-ttf application/x-font-otf; do
      run_as_user "gio mime ${mt} org.aero7.FontViewer.desktop" 2>/dev/null || true
    done
  fi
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
  if [[ "${WITH_APPS}" -eq 1 && "${WITH_DEFAULT_MIME}" -eq 1 && "${WITH_GNOME_EXT}" -eq 1 && -f "${APPS_DIR}/org.aero7.Explorer.desktop" ]]; then
    FAV_BACKUP="${TARGET_HOME}/.config/aero7-glass/pre-install-favorite-apps.txt"
    python3 - "${TARGET_USER}" "${TARGET_UID}" "${FAV_BACKUP}" <<'PY'
import ast, os, pwd, shlex, shutil, subprocess, sys
user, uid, fav_backup = sys.argv[1], sys.argv[2], sys.argv[3]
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
replacements = {
    "org.gnome.Nautilus.desktop": "org.aero7.Explorer.desktop",
    "org.gnome.TextEditor.desktop": "org.aero7.Notepad.desktop",
    "org.gnome.Calculator.desktop": "org.aero7.Calculator.desktop",
    "org.gnome.SystemMonitor.desktop": "org.aero7.TaskManager.desktop",
    "org.aero7.TaskMgr.desktop": "org.aero7.TaskManager.desktop",
}
try:
    env = gset_env()
    raw = subprocess.check_output(gset_cmd(["get", "org.gnome.shell", "favorite-apps"]), text=True, env=env).strip()
    if fav_backup and not os.path.exists(fav_backup):
        os.makedirs(os.path.dirname(fav_backup), exist_ok=True)
        with open(fav_backup, "w", encoding="utf-8", newline="\n") as fh:
            fh.write(raw + "\n")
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
    subprocess.check_call(gset_cmd(["set", "org.gnome.shell", "favorite-apps", val]), env=env)
except Exception:
    pass
PY
    if [[ "$(id -u)" -eq 0 && -d "${TARGET_HOME}/.config/aero7-glass" ]]; then
      chown -R "${TARGET_USER}:${TARGET_GROUP}" "${TARGET_HOME}/.config/aero7-glass"
    fi
  fi
else
  echo "[WARN] Active DBus session for UID ${TARGET_UID} not found; skipping live gsettings calls."
fi

# 6. Optional GDM Login Screen Overlay & Zero-Privilege System GDM Extension (requires root, creates stock backup + metadata first)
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

write_gdm_backup_meta() {
  local src_gres="$1" meta_file="$2"
  local sha ver
  if command -v sha256sum >/dev/null 2>&1; then
    sha="$(sha256sum "${src_gres}" | awk '{print $1}')"
  elif command -v python3 >/dev/null 2>&1; then
    sha="$(python3 -c 'import hashlib, pathlib, sys; print(hashlib.sha256(pathlib.Path(sys.argv[1]).read_bytes()).hexdigest())' "${src_gres}")"
  else
    sha="unknown"
  fi
  ver="$(gnome-shell --version 2>/dev/null | head -n 1 || true)"
  [[ -n "${ver}" ]] || ver="unknown"
  printf 'UPSTREAM_SHA256=%s\nGNOME_SHELL_VER=%s\n' "${sha}" "${ver}" > "${meta_file}"
  chmod 0644 "${meta_file}"
}

if [[ "${WITH_GDM}" -eq 1 ]]; then
  if [[ "$(id -u)" -ne 0 ]]; then
    echo "[ERROR] --with-gdm must be run as root (sudo)." >&2
    exit 1
  fi
  GRES="/usr/share/gnome-shell/gnome-shell-theme.gresource"
  BACKUP="${GRES}.aero7-backup"
  BACKUP_META="${GRES}.aero7-backup.meta"
  if [[ ! -f "${BACKUP}" ]]; then
    cp -a "${GRES}" "${BACKUP}"
    write_gdm_backup_meta "${GRES}" "${BACKUP_META}"
    echo "[Aero7-Glass] Backed up original GDM gresource to ${BACKUP}"
  elif ! gresource_has_aero7_marker "${GRES}"; then
    # Upstream gnome-shell upgrade replaced the live gresource; refresh backup from the new upstream baseline
    cp -a "${GRES}" "${BACKUP}"
    write_gdm_backup_meta "${GRES}" "${BACKUP_META}"
    echo "[Aero7-Glass] Detected updated upstream GDM gresource (no aero7-gdm-overlay marker); refreshed ${BACKUP} and ${BACKUP_META}."
  elif [[ ! -f "${BACKUP_META}" ]]; then
    write_gdm_backup_meta "${BACKUP}" "${BACKUP_META}"
  fi

  mkdir -p /usr/share/backgrounds/aero7-glass
  chmod 0755 /usr/share/backgrounds/aero7-glass
  if [[ -f "${WALL_DIR}/aero7-logon.png" ]]; then
    cp "${WALL_DIR}/aero7-logon.png" /usr/share/backgrounds/aero7-glass/aero7-logon.png
    chmod 0644 /usr/share/backgrounds/aero7-glass/aero7-logon.png
  elif [[ -f "${DIST_DIR}/wallpapers/aero7-logon.png" ]]; then
    cp "${DIST_DIR}/wallpapers/aero7-logon.png" /usr/share/backgrounds/aero7-glass/aero7-logon.png
    chmod 0644 /usr/share/backgrounds/aero7-glass/aero7-logon.png
  elif [[ -f "${DIST_DIR}/wallpapers/aero7-logon.svg" ]] && command -v rsvg-convert >/dev/null 2>&1; then
    rsvg-convert -w 2560 -h 1440 "${DIST_DIR}/wallpapers/aero7-logon.svg" -o /usr/share/backgrounds/aero7-glass/aero7-logon.png
    chmod 0644 /usr/share/backgrounds/aero7-glass/aero7-logon.png
  fi
  if [[ -f "${WALL_DIR}/aero7-logon-brand.png" ]]; then
    cp "${WALL_DIR}/aero7-logon-brand.png" /usr/share/backgrounds/aero7-glass/aero7-logon-brand.png
    chmod 0644 /usr/share/backgrounds/aero7-glass/aero7-logon-brand.png
  elif [[ -f "${DIST_DIR}/wallpapers/aero7-logon-brand.png" ]]; then
    cp "${DIST_DIR}/wallpapers/aero7-logon-brand.png" /usr/share/backgrounds/aero7-glass/aero7-logon-brand.png
    chmod 0644 /usr/share/backgrounds/aero7-glass/aero7-logon-brand.png
  fi
  if [[ -f "${WALL_DIR}/aero7-logon-brand-zh.png" ]]; then
    cp "${WALL_DIR}/aero7-logon-brand-zh.png" /usr/share/backgrounds/aero7-glass/aero7-logon-brand-zh.png
    chmod 0644 /usr/share/backgrounds/aero7-glass/aero7-logon-brand-zh.png
  elif [[ -f "${DIST_DIR}/wallpapers/aero7-logon-brand-zh.png" ]]; then
    cp "${DIST_DIR}/wallpapers/aero7-logon-brand-zh.png" /usr/share/backgrounds/aero7-glass/aero7-logon-brand-zh.png
    chmod 0644 /usr/share/backgrounds/aero7-glass/aero7-logon-brand-zh.png
  fi

  # 6a. Install world-readable LogonUI, Atlas & MsStyles sprites (0644) for unprivileged gdm/system consumers
  for _sys_sub in logon atlas msstyles; do
    SYS_ASSET_DIR="/usr/share/aero7-glass/${_sys_sub}"
    if [[ -d "${DIST_DIR}/${_sys_sub}" ]] && compgen -G "${DIST_DIR}/${_sys_sub}/*" >/dev/null; then
      mkdir -p /usr/share/aero7-glass
      chmod 0755 /usr/share/aero7-glass
      rm -rf "${SYS_ASSET_DIR}"
      cp -r "${DIST_DIR}/${_sys_sub}" "${SYS_ASSET_DIR}"
      find "${SYS_ASSET_DIR}" -type d -exec chmod 0755 {} +
      find "${SYS_ASSET_DIR}" -type f -exec chmod 0644 {} +
      echo "[Aero7-Glass] Installed system ${_sys_sub} sprites -> ${SYS_ASSET_DIR}"
    fi
  done

  # 6a-bis. Install world-readable Aero7 cursor themes (/usr/share/icons/Aero7-Cursors, Large & XL) into /usr/share/icons/
  GDM_CURSORS_INSTALLED=0
  mkdir -p /usr/share/icons
  for cur_theme in Aero7-Cursors Aero7-Cursors-Large Aero7-Cursors-XL; do
    SYS_CURSOR_DIR="/usr/share/icons/${cur_theme}"
    if [[ -d "${DIST_DIR}/cursors/${cur_theme}" ]]; then
      rm -rf "${SYS_CURSOR_DIR}"
      cp -r "${DIST_DIR}/cursors/${cur_theme}" "${SYS_CURSOR_DIR}"
      find "${SYS_CURSOR_DIR}" -type d -exec chmod 0755 {} +
      find "${SYS_CURSOR_DIR}" -type f -exec chmod 0644 {} +
      if [[ "${cur_theme}" == "Aero7-Cursors" ]]; then
        GDM_CURSORS_INSTALLED=1
      fi
      echo "[Aero7-Glass] Installed system cursor theme -> ${SYS_CURSOR_DIR}"
    fi
  done

  # 6a-ter. Install system-wide BYOA fonts + Fontconfig profile for GDM login screen when present
  GDM_SEGOE_INSTALLED=0
  if [[ -d "${DIST_DIR}/fonts" ]] && { compgen -G "${DIST_DIR}/fonts/*.ttf" >/dev/null || compgen -G "${DIST_DIR}/fonts/*.ttc" >/dev/null; }; then
    SYS_FONT_DIR="/usr/local/share/fonts/aero7-win7"
    mkdir -p "${SYS_FONT_DIR}"
    chmod 0755 /usr/local/share/fonts "${SYS_FONT_DIR}"
    for _fext in ttf ttc; do
      if compgen -G "${DIST_DIR}/fonts/*.${_fext}" >/dev/null; then
        cp "${DIST_DIR}/fonts/"*."${_fext}" "${SYS_FONT_DIR}/"
      fi
    done
    find "${SYS_FONT_DIR}" -type f -exec chmod 0644 {} +
    [[ -f "${SYS_FONT_DIR}/segoeui.ttf" ]] && GDM_SEGOE_INSTALLED=1
    echo "[Aero7-Glass] Installed system BYOA fonts for GDM -> ${SYS_FONT_DIR}"
  fi
  if [[ -f "${DIST_DIR}/fontconfig/65-aero7-win7-fonts.conf" && -d /etc/fonts/conf.d ]]; then
    install -m 0644 "${DIST_DIR}/fontconfig/65-aero7-win7-fonts.conf" /etc/fonts/conf.d/65-aero7-win7-fonts.conf
    echo "[Aero7-Glass] Installed system Fontconfig profile -> /etc/fonts/conf.d/65-aero7-win7-fonts.conf"
  fi
  if command -v fc-cache >/dev/null 2>&1; then
    fc-cache -f >/dev/null 2>&1 || true
  fi

  # 6b. Install zero-privilege system GDM extension (aero7-logon@aero7-theme)
  GDM_EXT_UUID="aero7-logon@aero7-theme"
  GDM_EXT_SRC="${DIST_DIR}/logon-extension/${GDM_EXT_UUID}"
  GDM_EXT_DST="/usr/share/gnome-shell/extensions/${GDM_EXT_UUID}"
  GDM_EXT_INSTALLED=0
  if [[ -d "${GDM_EXT_SRC}" ]]; then
    mkdir -p /usr/share/gnome-shell/extensions
    rm -rf "${GDM_EXT_DST}"
    mkdir -p "${GDM_EXT_DST}"
    cp -a "${GDM_EXT_SRC}/." "${GDM_EXT_DST}/"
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
      GDM_MERGED_EXTS="$(python3 - /etc/dconf/db/gdm.d "${GDM_EXT_UUID}" <<'PY' 2>/dev/null || true
import ast, pathlib, sys
gdm_dir, target_uuid = pathlib.Path(sys.argv[1]), sys.argv[2]
merged = []
seen = set()
if gdm_dir.is_dir():
    for entry in sorted(gdm_dir.iterdir()):
        if not entry.is_file() or entry.name == "99-aero7-glass":
            continue
        in_shell = False
        try:
            lines = entry.read_text(encoding="utf-8", errors="ignore").splitlines()
        except OSError:
            continue
        for raw_ln in lines:
            ln = raw_ln.strip()
            if not ln or ln.startswith("#"):
                continue
            if ln.startswith("[") and ln.endswith("]"):
                in_shell = (ln == "[org/gnome/shell]")
                continue
            if in_shell and ln.startswith("enabled-extensions"):
                _, _, rhs = ln.partition("=")
                rhs = rhs.strip()
                if rhs.startswith("@as"):
                    continue
                try:
                    parsed = ast.literal_eval(rhs)
                except Exception:
                    continue
                if isinstance(parsed, list):
                    for item in parsed:
                        if isinstance(item, str) and item and item not in seen:
                            merged.append(item)
                            seen.add(item)
if target_uuid not in seen:
    merged.append(target_uuid)
if len(merged) > 1:
    print("[" + ", ".join(f"'{e}'" for e in merged) + "]")
PY
)"
      if [[ -n "${GDM_MERGED_EXTS}" ]]; then
        cat >> "${GDM_DCONF_FILE}" <<GDMEOF
[org/gnome/shell]
disable-user-extensions=false
enabled-extensions=${GDM_MERGED_EXTS}
GDMEOF
      else
        cat >> "${GDM_DCONF_FILE}" <<'GDMEOF'
[org/gnome/shell]
disable-user-extensions=false
enabled-extensions=['aero7-logon@aero7-theme']
GDMEOF
      fi
    fi
    if [[ "${GDM_CURSORS_INSTALLED}" -eq 1 || "${GDM_SEGOE_INSTALLED}" -eq 1 ]]; then
      if [[ -s "${GDM_DCONF_FILE}" ]]; then
        printf '\n' >> "${GDM_DCONF_FILE}"
      fi
      echo "[org/gnome/desktop/interface]" >> "${GDM_DCONF_FILE}"
      if [[ "${GDM_CURSORS_INSTALLED}" -eq 1 ]]; then
        cat >> "${GDM_DCONF_FILE}" <<'GDMEOF'
cursor-theme='Aero7-Cursors'
cursor-size=32
GDMEOF
      fi
      if [[ "${GDM_SEGOE_INSTALLED}" -eq 1 ]]; then
        cat >> "${GDM_DCONF_FILE}" <<'GDMEOF'
font-name='Segoe UI 9'
font-antialiasing='rgba'
font-hinting='full'
GDMEOF
      fi
    fi
    # Guard against GDM IBus `Cannot find engine xkb:cn::zho.` error storm when host X11 layout
    # is `cn` (which is identical to `us(basic)` in XKB) but IBus simple.xml omits `xkb:cn::*`.
    GDM_X11_LAYOUT=""
    if command -v localectl >/dev/null 2>&1; then
      GDM_X11_LAYOUT="$(localectl status 2>/dev/null | awk -F: '/X11 Layout/{gsub(/[ \t]/,"",$2); print $2; exit}' || true)"
    fi
    if [[ "${GDM_X11_LAYOUT}" == "cn" ]] && [[ -f /usr/share/ibus/component/simple.xml ]] && \
       grep -q '<name>xkb:us::eng</name>' /usr/share/ibus/component/simple.xml 2>/dev/null && \
       ! grep -q '<name>xkb:cn:' /usr/share/ibus/component/simple.xml 2>/dev/null; then
      if [[ -s "${GDM_DCONF_FILE}" ]]; then
        printf '\n' >> "${GDM_DCONF_FILE}"
      fi
      cat >> "${GDM_DCONF_FILE}" <<'GDMEOF'
[org/gnome/desktop/input-sources]
sources=[('xkb', 'us')]
GDMEOF
    fi
    # Match Windows 7 InitialKeyboardIndicators=2 so GDM keeps NumLock enabled on full keyboards
    if [[ -s "${GDM_DCONF_FILE}" ]]; then
      printf '\n' >> "${GDM_DCONF_FILE}"
    fi
    cat >> "${GDM_DCONF_FILE}" <<'GDMEOF'
[org/gnome/desktop/peripherals/keyboard]
numlock-state=true
remember-numlock-state=true
GDMEOF
    if [[ -s "${GDM_DCONF_FILE}" ]]; then
      chmod 0644 "${GDM_DCONF_FILE}"
    else
      rm -f "${GDM_DCONF_FILE}"
    fi
    if command -v dconf >/dev/null 2>&1; then
      dconf update >/dev/null 2>&1 || true
      # Clear any stale crash-recovery `disable-user-extensions=true` in GDM's user-db
      # (user-db:user outranks system-db:gdm in /usr/share/dconf/profile/gdm and would
      # otherwise permanently suppress aero7-logon@aero7-theme on the login screen).
      if id -u gdm >/dev/null 2>&1 && [[ -f /var/lib/gdm/.config/dconf/user ]]; then
        GDM_UID="$(id -u gdm 2>/dev/null || true)"
        GDM_TMP_RT="$(mktemp -d)"
        chown gdm:gdm "${GDM_TMP_RT}" 2>/dev/null || true
        chmod 0700 "${GDM_TMP_RT}" 2>/dev/null || true
        if command -v dbus-run-session >/dev/null 2>&1 && command -v runuser >/dev/null 2>&1; then
          runuser -u gdm -- env \
            HOME="/var/lib/gdm" \
            XDG_CONFIG_HOME="/var/lib/gdm/.config" \
            XDG_RUNTIME_DIR="${GDM_TMP_RT}" \
            DCONF_PROFILE="gdm" \
            dbus-run-session -- dconf reset /org/gnome/shell/disable-user-extensions >/dev/null 2>&1 || true
        fi
        rm -rf "${GDM_TMP_RT}" 2>/dev/null || true
      fi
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

  printf '\n/* aero7-gdm-overlay */\n' >> "${TMP_GDM}/gnome-shell-dark.css"
  cat "${DIST_DIR}/gdm/gdm-overlay.css" >> "${TMP_GDM}/gnome-shell-dark.css"
  printf '\n/* aero7-gdm-overlay */\n' >> "${TMP_GDM}/gnome-shell-light.css"
  cat "${DIST_DIR}/gdm/gdm-overlay.css" >> "${TMP_GDM}/gnome-shell-light.css"

  glib-compile-resources --sourcedir="${TMP_GDM}" --target="${TMP_GDM}/patched.gresource" "${XML_FILE}"
  install -m 0644 "${TMP_GDM}/patched.gresource" "${GRES}"

  # 6d. Sync desktop user / default Sunflower avatar to system logon dir & AccountsService so GDM matches Lock Screen
  _gdm_avatar_src=""
  for _av_cand in \
    "${TARGET_HOME}/.face" \
    "${TARGET_HOME}/.local/share/gnome-shell/extensions/${EXT_UUID}/assets/user-avatar.png" \
    "${DIST_DIR}/extension/assets/user-avatar.png" \
    "${TARGET_HOME}/.local/share/aero7-avatars/user.png" \
    "${DIST_DIR}/avatars/user.png"; do
    if [[ -f "${_av_cand}" && -s "${_av_cand}" ]]; then
      _gdm_avatar_src="${_av_cand}"
      break
    fi
  done
  if [[ -n "${_gdm_avatar_src}" ]]; then
    mkdir -p /usr/share/backgrounds/aero7-glass/logon
    install -m 0644 "${_gdm_avatar_src}" /usr/share/backgrounds/aero7-glass/logon/default-avatar.png
    if [[ -d /var/lib/AccountsService/icons && -n "${TARGET_USER}" && "${TARGET_USER}" != "root" ]]; then
      if [[ ! -s "/var/lib/AccountsService/icons/${TARGET_USER}" || -f "${TARGET_HOME}/.face" ]]; then
        install -m 0644 "${_gdm_avatar_src}" "/var/lib/AccountsService/icons/${TARGET_USER}"
      fi
      if [[ -d /var/lib/AccountsService/users ]]; then
        _as_user_file="/var/lib/AccountsService/users/${TARGET_USER}"
        if [[ -f "${_as_user_file}" ]]; then
          if grep -q '^Icon=' "${_as_user_file}"; then
            sed -i "s|^Icon=.*|Icon=/var/lib/AccountsService/icons/${TARGET_USER}|" "${_as_user_file}"
          elif grep -q '^\[User\]' "${_as_user_file}"; then
            sed -i "/^\[User\]/a Icon=/var/lib/AccountsService/icons/${TARGET_USER}" "${_as_user_file}"
          else
            printf '\n[User]\nIcon=/var/lib/AccountsService/icons/%s\n' "${TARGET_USER}" >> "${_as_user_file}"
          fi
        else
          printf '[User]\nIcon=/var/lib/AccountsService/icons/%s\nSystemAccount=false\n' "${TARGET_USER}" > "${_as_user_file}"
          chmod 0644 "${_as_user_file}"
        fi
      fi
    fi
  fi

  echo "[Aero7-Glass] GDM login screen overlay installed safely."
fi

# 7. Optional: Install standalone aero7-dwm Wayland compositor dual-session alongside GNOME 49
if [[ "${WITH_AERO7_DWM}" -eq 1 ]]; then
  [[ "${AERO7_DWM_PREFIX}" != "/" ]] && AERO7_DWM_PREFIX="${AERO7_DWM_PREFIX%/}"
  [[ "${AERO7_DWM_SYSDIR}" != "/" ]] && AERO7_DWM_SYSDIR="${AERO7_DWM_SYSDIR%/}"

  if [[ "$(id -u)" -ne 0 && ( "${AERO7_DWM_PREFIX}" == "/usr/local" || "${AERO7_DWM_PREFIX}" == "/usr" || "${AERO7_DWM_SYSDIR}" == "/usr" || "${AERO7_DWM_SYSDIR}" == "/usr/local" ) ]]; then
    echo "[ERROR] --with-aero7-dwm requires root (sudo) for default /usr/local & /usr paths (or pass --aero7-dwm-prefix & --aero7-dwm-sysdir for sandbox installs)." >&2
    exit 1
  fi

  if [[ -z "${AERO7_DWM_SRC}" ]]; then
    for _dwm_cand in \
      "${SCRIPT_DIR}/../../aero7-dwm" \
      "${DIST_DIR}/aero7-dwm" \
      "${SCRIPT_DIR}/../aero7-dwm" \
      "/usr/share/aero7-dwm"; do
      if [[ -f "${_dwm_cand}/packaging/aero7-dwm.desktop" ]]; then
        AERO7_DWM_SRC="$(cd "${_dwm_cand}" && pwd)"
        break
      fi
    done
  fi

  if [[ -z "${AERO7_DWM_SRC}" || ! -d "${AERO7_DWM_SRC}" || ! -f "${AERO7_DWM_SRC}/packaging/aero7-dwm.desktop" ]]; then
    echo "[ERROR] aero7-dwm source directory not found or missing packaging/aero7-dwm.desktop ('${AERO7_DWM_SRC:-auto-discovery failed}'). Pass --aero7-dwm-src <dir>." >&2
    exit 1
  fi

  AERO7_DWM_BIN_SRC=""
  for _bin_cand in "${AERO7_DWM_SRC}/target/release" "${AERO7_DWM_SRC}/bin"; do
    if [[ -f "${_bin_cand}/aero7-dwm" ]]; then
      AERO7_DWM_BIN_SRC="${_bin_cand}"
      break
    fi
  done

  if [[ -z "${AERO7_DWM_BIN_SRC}" && "${AERO7_DWM_SKIP_BUILD:-0}" != "1" && -f "${AERO7_DWM_SRC}/Cargo.toml" ]] && command -v cargo >/dev/null 2>&1; then
    echo "[Aero7-Glass] Building aero7-dwm release binaries from ${AERO7_DWM_SRC}..."
    if ! (cd "${AERO7_DWM_SRC}" && cargo build --release --bins --offline); then
      echo "[Aero7-Glass] Offline cargo build unavailable; retrying release build..."
      (cd "${AERO7_DWM_SRC}" && cargo build --release --bins)
    fi
    if [[ -f "${AERO7_DWM_SRC}/target/release/aero7-dwm" ]]; then
      AERO7_DWM_BIN_SRC="${AERO7_DWM_SRC}/target/release"
    fi
  fi

  if [[ -z "${AERO7_DWM_BIN_SRC}" ]]; then
    for _bin_cand in "${AERO7_DWM_SRC}/target/release" "${AERO7_DWM_SRC}/bin"; do
      if [[ -d "${_bin_cand}" ]]; then
        AERO7_DWM_BIN_SRC="${_bin_cand}"
        break
      fi
    done
  fi

  mkdir -p \
    "${AERO7_DWM_PREFIX}/bin" \
    "${AERO7_DWM_SYSDIR}/share/wayland-sessions" \
    "${AERO7_DWM_SYSDIR}/share/xdg-desktop-portal/portals" \
    "${AERO7_DWM_SYSDIR}/share/dbus-1/services"

  # 7a. Install compiled Rust compositor/lock/demo binaries when present
  AERO7_DWM_BINS_INSTALLED=0
  for _dwm_bin in aero7-dwm aero7-dwm-lock aero7-dwm-demo; do
    if [[ -n "${AERO7_DWM_BIN_SRC}" && -f "${AERO7_DWM_BIN_SRC}/${_dwm_bin}" ]]; then
      install -m 0755 "${AERO7_DWM_BIN_SRC}/${_dwm_bin}" "${AERO7_DWM_PREFIX}/bin/${_dwm_bin}"
      AERO7_DWM_BINS_INSTALLED=$((AERO7_DWM_BINS_INSTALLED + 1))
    fi
  done
  if [[ "${AERO7_DWM_BINS_INSTALLED}" -eq 0 ]]; then
    echo "[WARN] No compiled aero7-dwm binaries found in '${AERO7_DWM_SRC}/target/release' or '${AERO7_DWM_SRC}/bin'; installed scripts, session wrapper, and portal descriptors only." >&2
  fi

  # 7b. Install zero-pip helper daemons, soak script, and GDM Wayland session wrapper
  _dwm_prefix_sed="${AERO7_DWM_PREFIX//\\/\\\\}"
  _dwm_prefix_sed="${_dwm_prefix_sed//&/\\&}"
  _dwm_prefix_sed="${_dwm_prefix_sed//|/\\|}"

  if [[ -f "${AERO7_DWM_SRC}/scripts/aero7-dwm-dbus-bridge.py" ]]; then
    install -m 0755 "${AERO7_DWM_SRC}/scripts/aero7-dwm-dbus-bridge.py" "${AERO7_DWM_PREFIX}/bin/aero7-dwm-dbus-bridge"
  fi
  if [[ -f "${AERO7_DWM_SRC}/scripts/xdg-desktop-portal-aero7.py" ]]; then
    install -m 0755 "${AERO7_DWM_SRC}/scripts/xdg-desktop-portal-aero7.py" "${AERO7_DWM_PREFIX}/bin/xdg-desktop-portal-aero7"
  fi
  if [[ -f "${AERO7_DWM_SRC}/scripts/soak_test.sh" ]]; then
    install -m 0755 "${AERO7_DWM_SRC}/scripts/soak_test.sh" "${AERO7_DWM_PREFIX}/bin/aero7-dwm-soak"
  fi
  if [[ -f "${AERO7_DWM_SRC}/packaging/aero7-dwm-session" ]]; then
    install -m 0755 "${AERO7_DWM_SRC}/packaging/aero7-dwm-session" "${AERO7_DWM_PREFIX}/bin/aero7-dwm-session"
    if [[ "${AERO7_DWM_PREFIX}" != "/usr/local" ]]; then
      sed "s|/usr/local/bin/aero7-dwm|${_dwm_prefix_sed}/bin/aero7-dwm|g" \
        "${AERO7_DWM_SRC}/packaging/aero7-dwm-session" > "${AERO7_DWM_PREFIX}/bin/aero7-dwm-session"
      chmod 0755 "${AERO7_DWM_PREFIX}/bin/aero7-dwm-session"
    fi
  fi

  # 7c. Install isolated GDM Wayland session entry (stock GNOME session entries remain untouched)
  install -m 0644 "${AERO7_DWM_SRC}/packaging/aero7-dwm.desktop" "${AERO7_DWM_SYSDIR}/share/wayland-sessions/aero7-dwm.desktop"
  if [[ "${AERO7_DWM_PREFIX}" != "/usr/local" ]]; then
    sed "s|^Exec=.*|Exec=${_dwm_prefix_sed}/bin/aero7-dwm-session|" \
      "${AERO7_DWM_SRC}/packaging/aero7-dwm.desktop" > "${AERO7_DWM_SYSDIR}/share/wayland-sessions/aero7-dwm.desktop"
    chmod 0644 "${AERO7_DWM_SYSDIR}/share/wayland-sessions/aero7-dwm.desktop"
  fi

  # 7d. Install 3 isolated EL10 XDG Desktop Portal descriptors (dedicated Aero7DWM namespace; stock GNOME portals untouched)
  if [[ -f "${AERO7_DWM_SRC}/packaging/aero7.portal" ]]; then
    install -m 0644 "${AERO7_DWM_SRC}/packaging/aero7.portal" "${AERO7_DWM_SYSDIR}/share/xdg-desktop-portal/portals/aero7.portal"
  fi
  if [[ -f "${AERO7_DWM_SRC}/packaging/aero7dwm-portals.conf" ]]; then
    install -m 0644 "${AERO7_DWM_SRC}/packaging/aero7dwm-portals.conf" "${AERO7_DWM_SYSDIR}/share/xdg-desktop-portal/aero7dwm-portals.conf"
  fi
  if [[ -f "${AERO7_DWM_SRC}/packaging/org.freedesktop.impl.portal.desktop.aero7.service" ]]; then
    install -m 0644 "${AERO7_DWM_SRC}/packaging/org.freedesktop.impl.portal.desktop.aero7.service" \
      "${AERO7_DWM_SYSDIR}/share/dbus-1/services/org.freedesktop.impl.portal.desktop.aero7.service"
    if [[ "${AERO7_DWM_PREFIX}" != "/usr/local" ]]; then
      sed "s|^Exec=.*|Exec=${_dwm_prefix_sed}/bin/xdg-desktop-portal-aero7|" \
        "${AERO7_DWM_SRC}/packaging/org.freedesktop.impl.portal.desktop.aero7.service" \
        > "${AERO7_DWM_SYSDIR}/share/dbus-1/services/org.freedesktop.impl.portal.desktop.aero7.service"
      chmod 0644 "${AERO7_DWM_SYSDIR}/share/dbus-1/services/org.freedesktop.impl.portal.desktop.aero7.service"
    fi
  fi

  echo "[Aero7-Glass] Installed aero7-dwm Wayland compositor dual-session (prefix=${AERO7_DWM_PREFIX}, sysdir=${AERO7_DWM_SYSDIR}; GNOME 49 untouched)."
fi

echo "[Aero7-Glass] Installation complete!"
