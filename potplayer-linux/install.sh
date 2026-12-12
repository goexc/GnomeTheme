#!/usr/bin/env bash
set -euo pipefail

# PotPlayer for Linux — Standalone User Installer
# Usage: bash install.sh [--venv] [--set-default]

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
APP_SHARE="${HOME}/.local/share/potplayer-linux"
BIN_DIR="${HOME}/.local/bin"
BIN_PATH="${BIN_DIR}/potplayer-linux"
APPS_DIR="${HOME}/.local/share/applications"
ICON_DIR="${HOME}/.local/share/icons/hicolor/scalable/apps"

USE_VENV=0
SET_DEFAULT=0

while [[ $# -gt 0 ]]; do
  case "$1" in
    --venv)
      USE_VENV=1
      shift
      ;;
    --set-default)
      SET_DEFAULT=1
      shift
      ;;
    -h|--help)
      echo "Usage: $0 [--venv] [--set-default]"
      echo "  --venv         Create an isolated Python virtualenv in ${APP_SHARE}/venv and install PySide6"
      echo "  --set-default  Register PotPlayer Linux as default handler for common video MIME types"
      exit 0
      ;;
    *)
      echo "[ERROR] Unknown option: $1" >&2
      exit 1
      ;;
  esac
done

echo "[PotPlayer-Linux] Installing standalone application into ${APP_SHARE}..."
mkdir -p "${APP_SHARE}" "${BIN_DIR}" "${APPS_DIR}" "${ICON_DIR}"

rm -rf "${APP_SHARE}/src" "${APP_SHARE}/assets"
cp -r "${SCRIPT_DIR}/src" "${APP_SHARE}/src"
cp -r "${SCRIPT_DIR}/assets" "${APP_SHARE}/assets"
cp "${SCRIPT_DIR}/pyproject.toml" "${APP_SHARE}/pyproject.toml"

PYTHON_EXEC="$(command -v python3)"
if [[ "${USE_VENV}" -eq 1 ]]; then
  echo "[PotPlayer-Linux] Creating isolated virtual environment (with system-site-packages for GI/GStreamer)..."
  python3 -m venv --system-site-packages "${APP_SHARE}/venv"
  "${APP_SHARE}/venv/bin/pip" install "PySide6-Essentials>=6.5.0"
  PYTHON_EXEC="${APP_SHARE}/venv/bin/python3"
elif [[ -x "${APP_SHARE}/venv/bin/python3" ]]; then
  PYTHON_EXEC="${APP_SHARE}/venv/bin/python3"
fi

cat > "${BIN_PATH}" <<EOF
#!/usr/bin/env bash
export PYTHONPATH="${APP_SHARE}/src\${PYTHONPATH:+:\$PYTHONPATH}"
exec "${PYTHON_EXEC}" -m potplayer "\$@"
EOF
chmod +x "${BIN_PATH}"

cp "${APP_SHARE}/assets/potplayer-linux.svg" "${ICON_DIR}/potplayer-linux.svg"
sed "s|{{BIN_PATH}}|${BIN_PATH}|g" \
  "${APP_SHARE}/assets/org.potplayer.Linux.desktop.tmpl" \
  > "${APPS_DIR}/org.potplayer.Linux.desktop"

if command -v update-desktop-database >/dev/null 2>&1; then
  update-desktop-database "${APPS_DIR}" >/dev/null 2>&1 || true
fi
if command -v gtk-update-icon-cache >/dev/null 2>&1; then
  gtk-update-icon-cache -f -t "${HOME}/.local/share/icons/hicolor" >/dev/null 2>&1 || true
fi

if [[ "${SET_DEFAULT}" -eq 1 ]] && command -v xdg-mime >/dev/null 2>&1; then
  echo "[PotPlayer-Linux] Registering default video MIME associations..."
  for mt in video/mp4 video/x-matroska video/webm video/x-msvideo video/quicktime video/x-flv video/mpeg video/mp2t; do
    xdg-mime default org.potplayer.Linux.desktop "${mt}" 2>/dev/null || true
  done
fi

echo ""
echo "[PotPlayer-Linux] Dependency diagnostics:"
if ! "${PYTHON_EXEC}" -c "import PySide6" >/dev/null 2>&1; then
  echo "  [WARN] PySide6 is not installed for ${PYTHON_EXEC}."
  echo "         Run: pip install --user PySide6   (or re-run: bash install.sh --venv)"
else
  echo "  [OK]   PySide6 detected."
fi

PYTHONPATH="${APP_SHARE}/src" "${PYTHON_EXEC}" -m potplayer --diagnostics || true

echo ""
echo "[PotPlayer-Linux] Optional native decoder packages:"
echo "  AlmaLinux / RHEL / Fedora (EPEL + RPM Fusion): sudo dnf install mpv-libs ffmpeg gstreamer1-plugins-good gstreamer1-plugins-bad-free"
echo "  Ubuntu / Debian:                               sudo apt install libmpv2 ffmpeg gstreamer1.0-plugins-good gstreamer1.0-plugins-bad python3-gi"
echo "  Arch Linux:                                    sudo pacman -S mpv ffmpeg gst-plugins-good gst-plugins-bad python-gobject"
echo ""
echo "[PotPlayer-Linux] Installation complete! Launch via: potplayer-linux"
