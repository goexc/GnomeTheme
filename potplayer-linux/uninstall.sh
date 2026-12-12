#!/usr/bin/env bash
set -euo pipefail

# PotPlayer for Linux — Clean Uninstaller
# Pass --purge-config to also remove ~/.config/potplayer-linux and ~/.cache/potplayer-linux

PURGE=0
if [[ "${1:-}" == "--purge-config" ]]; then
  PURGE=1
fi

rm -rf "${HOME}/.local/share/potplayer-linux"
rm -f "${HOME}/.local/bin/potplayer-linux"
rm -f "${HOME}/.local/share/applications/org.potplayer.Linux.desktop"
rm -f "${HOME}/.local/share/icons/hicolor/scalable/apps/potplayer-linux.svg"

if [[ "${PURGE}" -eq 1 ]]; then
  rm -rf "${HOME}/.config/potplayer-linux" "${HOME}/.cache/potplayer-linux"
  echo "[PotPlayer-Linux] Removed user config and cache."
fi

if command -v update-desktop-database >/dev/null 2>&1; then
  update-desktop-database "${HOME}/.local/share/applications" >/dev/null 2>&1 || true
fi

echo "[PotPlayer-Linux] Uninstalled cleanly."
