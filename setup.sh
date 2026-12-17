#!/usr/bin/env bash
set -euo pipefail

# ==============================================================================
# Aero7 Glass Suite — Unified Interactive & CLI Installer / Manager (setup.sh)
# Pure Bash (zero external UI dependencies: works on Desktop Terminal, SSH, TTY)
# Supports:
#   - Source repository (Aero7 + aero7-dwm + potplayer-linux + wgestures-linux)
#   - Standalone clean-room release tarball / dist/ bundle (auto-adapts options)
#   - Bilingual zh-CN / en UI (auto-falls back to en on Linux console TTY)
#   - 1:1 equivalent non-interactive CLI flags, --dry-run, and --status
# ==============================================================================

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"

# ------------------------------------------------------------------------------
# 1. Context & Available Component Discovery
# ------------------------------------------------------------------------------
BUNDLE_MODE=""
BUILD_PY=""
DIST_DIR=""
AERO7_INSTALL_SH=""
AERO7_UNINSTALL_SH=""

if [[ -f "${SCRIPT_DIR}/src/scripts/build.py" && -f "${SCRIPT_DIR}/src/scripts/install.sh" ]]; then
  BUNDLE_MODE="repo"
  BUILD_PY="${SCRIPT_DIR}/src/scripts/build.py"
  DIST_DIR="${SCRIPT_DIR}/dist"
  AERO7_INSTALL_SH="${SCRIPT_DIR}/src/scripts/install.sh"
  AERO7_UNINSTALL_SH="${SCRIPT_DIR}/src/scripts/uninstall.sh"
elif [[ -f "${SCRIPT_DIR}/install.sh" && -f "${SCRIPT_DIR}/uninstall.sh" && -d "${SCRIPT_DIR}/themes" ]]; then
  BUNDLE_MODE="bundle"
  DIST_DIR="${SCRIPT_DIR}"
  AERO7_INSTALL_SH="${SCRIPT_DIR}/install.sh"
  AERO7_UNINSTALL_SH="${SCRIPT_DIR}/uninstall.sh"
else
  echo "[ERROR] Cannot locate Aero7 Glass Suite payload (expected repo root or extracted release directory)." >&2
  exit 1
fi

HAS_AERO7_DWM=0
AERO7_DWM_SRC="${AERO7_DWM_SRC:-}"
for _dwm_cand in "${AERO7_DWM_SRC}" "${SCRIPT_DIR}/aero7-dwm" "${SCRIPT_DIR}/../aero7-dwm"; do
  if [[ -n "${_dwm_cand}" && -f "${_dwm_cand}/packaging/aero7-dwm.desktop" ]]; then
    AERO7_DWM_SRC="$(cd "${_dwm_cand}" && pwd)"
    HAS_AERO7_DWM=1
    break
  fi
done

HAS_POTPLAYER=0
POTPLAYER_DIR=""
if [[ -f "${SCRIPT_DIR}/potplayer-linux/install.sh" ]]; then
  POTPLAYER_DIR="${SCRIPT_DIR}/potplayer-linux"
  HAS_POTPLAYER=1
fi

HAS_WGESTURES=0
WGESTURES_DIR=""
if [[ -f "${SCRIPT_DIR}/wgestures-linux/install.sh" ]]; then
  WGESTURES_DIR="${SCRIPT_DIR}/wgestures-linux"
  HAS_WGESTURES=1
fi

HAS_LOCAL_ASSETS=0
if [[ "${BUNDLE_MODE}" == "repo" && -d "${SCRIPT_DIR}/local-assets" ]] && compgen -G "${SCRIPT_DIR}/local-assets/*" >/dev/null 2>&1; then
  HAS_LOCAL_ASSETS=1
fi

# ------------------------------------------------------------------------------
# 2. Default Configuration & CLI State
# ------------------------------------------------------------------------------
ACTION="install"            # install | uninstall | status
SHOW_HELP=0
INTERACTIVE=1
ASSUME_YES=0
DRY_RUN=0
CLI_EXPLICIT=0
PRESET_SELECTED=""

TARGET_USER="${SUDO_USER:-${USER:-$(id -un)}}"
if [[ "${TARGET_USER}" == "root" && -n "${SUDO_USER:-}" && "${SUDO_USER}" != "root" ]]; then
  TARGET_USER="${SUDO_USER}"
fi

UI_LANG="auto"              # auto | zh | en

# Install selections
DESKTOP_MODE="gnome"        # gnome | dwm | both | none
WITH_THEME=1
WITH_APPS=1
WITH_DEFAULT_MIME=1
WITH_GDM=0
WITH_POTPLAYER=0
POTPLAYER_VENV=0
POTPLAYER_VENV_EXPLICIT=0
POTPLAYER_DEFAULT=1
WITH_WGESTURES=0
WGESTURES_NO_GNOME_EXT=0
WGESTURES_NO_GNOME_EXT_EXPLICIT=0

# Build mode (repo only): auto | clean-room | skip
BUILD_MODE="auto"
if [[ "${BUNDLE_MODE}" == "bundle" ]]; then
  BUILD_MODE="skip"
fi

# Paths for system / sandbox overrides
AERO7_DWM_PREFIX="${AERO7_DWM_PREFIX:-/usr/local}"
AERO7_DWM_SYSDIR="${AERO7_DWM_SYSDIR:-/usr}"
WGESTURES_PREFIX="${WGESTURES_PREFIX:-/usr/local}"

# Uninstall selections
UNINSTALL_ALL=0
RM_GNOME_EXT=0
RM_THEME=0
RM_APPS=0
RM_GDM=0
FORCE_GDM=0
RM_DWM=0
RM_POTPLAYER=0
PURGE_POTPLAYER=0
RM_WGESTURES=0
PURGE_WGESTURES=0
UNINSTALL_EXPLICIT=0

# ------------------------------------------------------------------------------
# 3. Language & Terminal Capabilities
# ------------------------------------------------------------------------------
resolve_lang() {
  if [[ "${UI_LANG}" == "zh" || "${UI_LANG}" == "en" ]]; then
    return 0
  fi
  # Native Linux TTY consoles generally lack CJK bitmap fonts; fall back cleanly to English.
  if [[ "${TERM:-}" == "linux" || "${TERM:-}" == "dumb" ]]; then
    UI_LANG="en"
    return 0
  fi
  local loc="${LC_ALL:-${LC_MESSAGES:-${LANG:-}}}"
  if [[ "${loc}" == zh_* || "${loc}" == zh-* ]]; then
    UI_LANG="zh"
  else
    UI_LANG="en"
  fi
}

USE_COLOR=0
if [[ -t 1 && -z "${NO_COLOR:-}" && "${TERM:-dumb}" != "dumb" ]]; then
  USE_COLOR=1
fi

C_RESET=""
C_BOLD=""
C_DIM=""
C_CYAN=""
C_GREEN=""
C_YELLOW=""
C_RED=""
C_BLUE=""
if [[ "${USE_COLOR}" -eq 1 ]]; then
  C_RESET=$'\033[0m'
  C_BOLD=$'\033[1m'
  C_DIM=$'\033[2m'
  C_CYAN=$'\033[36m'
  C_GREEN=$'\033[32m'
  C_YELLOW=$'\033[33m'
  C_RED=$'\033[31m'
  C_BLUE=$'\033[34m'
fi

msg() {
  # Usage: msg "<zh>" "<en>"
  if [[ "${UI_LANG}" == "zh" ]]; then
    printf '%s' "$1"
  else
    printf '%s' "$2"
  fi
}

msgln() {
  if [[ "${UI_LANG}" == "zh" ]]; then
    printf '%s\n' "$1"
  else
    printf '%s\n' "$2"
  fi
}

usage() {
  resolve_lang
  if [[ "${UI_LANG}" == "zh" ]]; then
    cat <<'EOF'
用法: ./setup.sh [选项]

Aero7 Glass Suite 统一交互式与命令行安装/管理向导（纯 Bash，零外部依赖）。
不带任务参数直接运行时将进入交互式终端菜单。

通用选项:
  --install                     安装或更新所选组件（默认模式）
  --uninstall                   进入选择性卸载 / 回滚模式
  --status                      仅检测并输出本机各组件当前安装状态
  --preset <name>               快捷预设: gnome | dwm | both | companions
  --user <username>             指定目标桌面用户（默认 SUDO_USER 或当前用户）
  --lang <zh|en|auto>           强制指定界面语言（TTY 终端默认自动降级为 en）
  -y, --yes                     非交互确认并直接执行
  --dry-run                     仅预演执行计划、依赖检查与等价命令，不修改系统
  -h, --help                    显示帮助信息

安装模块选项:
  --desktop <mode>              目标桌面: gnome | dwm | both | none（默认: gnome）
  --with-theme / --no-theme     安装/跳过 Aero7 主题与基础资产（GTK4/GTK3/图标/指针/壁纸/音效）
  --with-apps / --no-apps       安装/跳过 Aero7 10 大原生 GTK4 应用（整体模块）
  --with-default-mime / --no-default-mime
                                设为/不设为默认文件、图片、文本、字体打开方式与任务栏固定
  --with-gdm / --no-gdm         启用/跳过 GDM Win7 登录界面叠加层（需要 sudo）
  --with-potplayer / --no-potplayer
                                安装/跳过独立伴生播放器 PotPlayer for Linux
  --potplayer-venv / --no-potplayer-venv
                                为 PotPlayer 创建独立 Python venv 并安装 PySide6
  --potplayer-default / --no-potplayer-default
                                将 PotPlayer 设为默认视频播放器
  --with-wgestures / --no-wgestures
                                安装/跳过独立全局鼠标手势 WGestures for Linux（需要 sudo）
  --wgestures-no-gnome-ext      WGestures 跳过 GNOME Shell 扩展（--desktop dwm 时自动启用）

构建与路径选项:
  --no-byoa                     使用纯开源净室模式构建 dist/（跳过 local-assets/）
  --skip-build                  跳过 src/scripts/build.py，直接复用现有 dist/
  --aero7-dwm-src <dir>         指定 aero7-dwm 源码目录
  --aero7-dwm-prefix <dir>      aero7-dwm 二进制安装前缀（默认: /usr/local）
  --aero7-dwm-sysdir <dir>      aero7-dwm 会话与 Portal 目录前缀（默认: /usr）
  --wgestures-prefix <dir>      WGestures 安装前缀（默认: /usr/local）

卸载选项（配合 --uninstall）:
  --all                         卸载全部已安装的 Aero7 与伴生组件（完整回滚）
  --remove-gnome-ext            卸载 Aero7 GNOME Shell 扩展
  --remove-theme                卸载 Aero7 主题与基础资产并重置界面 GSettings
  --remove-apps                 卸载 Aero7 10 大原生 GTK4 应用并还原默认 MIME
  --restore-gdm                 还原 GDM 原始登录界面（需要 sudo）
  --force-gdm                   跨版本强制还原 GDM 备份
  --remove-aero7-dwm            卸载 aero7-dwm 合成器、会话项与隔离 Portal
  --remove-potplayer            卸载 PotPlayer for Linux
  --purge-potplayer             卸载 PotPlayer 时一并清除其用户配置与缓存
  --remove-wgestures            卸载 WGestures for Linux（需要 sudo）
  --purge-wgestures             卸载 WGestures 时一并清除其用户配置

示例:
  ./setup.sh
  ./setup.sh --desktop dwm --with-theme --with-apps --with-potplayer --with-wgestures --yes
  ./setup.sh --desktop gnome --with-theme --no-apps --with-potplayer --potplayer-default --dry-run
  ./setup.sh --uninstall --remove-aero7-dwm --remove-wgestures --yes
EOF
  else
    cat <<'EOF'
Usage: ./setup.sh [OPTIONS]

Aero7 Glass Suite unified interactive & CLI installer/manager (pure Bash, zero UI deps).
Run without action/component flags to launch the interactive terminal menu.

General options:
  --install                     Install or update selected components (default)
  --uninstall                   Selective uninstall / lossless rollback mode
  --status                      Inspect and print current installation status only
  --preset <name>               Apply quick preset: gnome | dwm | both | companions
  --user <username>             Target desktop user (default: SUDO_USER or current user)
  --lang <zh|en|auto>           Interface language (auto falls back to en on Linux TTY)
  -y, --yes                     Run non-interactively without confirmation prompt
  --dry-run                     Show resolved plan, preflight checks & commands without changes
  -h, --help                    Show this help message

Install module options:
  --desktop <mode>              Target desktop: gnome | dwm | both | none (default: gnome)
  --with-theme / --no-theme     Install/skip Aero7 themes & shared assets (GTK4/GTK3/icons/cursors/walls/sounds)
  --with-apps / --no-apps       Install/skip Aero7 10 native GTK4 apps suite (single module)
  --with-default-mime / --no-default-mime
                                Register/skip default MIME handlers and Superbar pins
  --with-gdm / --no-gdm         Install/skip GDM Win7 LogonUI overlay (requires sudo)
  --with-potplayer / --no-potplayer
                                Install/skip standalone PotPlayer for Linux
  --potplayer-venv / --no-potplayer-venv
                                Create isolated Python venv with PySide6 for PotPlayer
  --potplayer-default / --no-potplayer-default
                                Register PotPlayer as default video MIME handler
  --with-wgestures / --no-wgestures
                                Install/skip standalone WGestures for Linux (requires sudo)
  --wgestures-no-gnome-ext      Skip WGestures GNOME Shell extension (auto-set for --desktop dwm)

Build & path options:
  --no-byoa                     Build pure open-source clean-room dist/ (skip local-assets/)
  --skip-build                  Skip src/scripts/build.py and reuse existing dist/
  --aero7-dwm-src <dir>         Override aero7-dwm source directory
  --aero7-dwm-prefix <dir>      aero7-dwm binary prefix (default: /usr/local)
  --aero7-dwm-sysdir <dir>      aero7-dwm session & portal sysdir (default: /usr)
  --wgestures-prefix <dir>      WGestures install prefix (default: /usr/local)

Uninstall options (with --uninstall):
  --all                         Uninstall all installed Aero7 & companion components
  --remove-gnome-ext            Remove Aero7 GNOME Shell extension
  --remove-theme                Remove Aero7 themes/assets and reset desktop theme GSettings
  --remove-apps                 Remove Aero7 10 native GTK4 apps and restore default MIMEs
  --restore-gdm                 Restore stock GDM login screen (requires sudo)
  --force-gdm                   Force GDM backup restore across GNOME Shell upgrades
  --remove-aero7-dwm            Remove aero7-dwm compositor, session entry & isolated portals
  --remove-potplayer            Remove PotPlayer for Linux
  --purge-potplayer             Also delete PotPlayer user config/cache on uninstall
  --remove-wgestures            Remove WGestures for Linux (requires sudo)
  --purge-wgestures             Also delete WGestures user config on uninstall

Examples:
  ./setup.sh
  ./setup.sh --desktop dwm --with-theme --with-apps --with-potplayer --with-wgestures --yes
  ./setup.sh --desktop gnome --with-theme --no-apps --with-potplayer --potplayer-default --dry-run
  ./setup.sh --uninstall --remove-aero7-dwm --remove-wgestures --yes
EOF
  fi
}

die() {
  printf '[ERROR] %s\n' "$*" >&2
  exit 1
}

apply_preset() {
  local preset="$1"
  case "${preset}" in
    gnome)
      DESKTOP_MODE="gnome"
      WITH_THEME=1
      WITH_APPS=1
      WITH_DEFAULT_MIME=1
      WITH_GDM=0
      WITH_POTPLAYER=0
      WITH_WGESTURES=0
      ;;
    dwm)
      DESKTOP_MODE="dwm"
      WITH_THEME=1
      WITH_APPS=1
      WITH_DEFAULT_MIME=1
      WITH_GDM=0
      WITH_POTPLAYER=0
      WITH_WGESTURES=0
      ;;
    both)
      if [[ "${HAS_AERO7_DWM}" -eq 1 ]]; then
        DESKTOP_MODE="both"
      else
        DESKTOP_MODE="gnome"
      fi
      WITH_THEME=1
      WITH_APPS=1
      WITH_DEFAULT_MIME=1
      WITH_GDM=0
      WITH_POTPLAYER="${HAS_POTPLAYER}"
      WITH_WGESTURES="${HAS_WGESTURES}"
      ;;
    companions)
      DESKTOP_MODE="none"
      WITH_THEME=0
      WITH_APPS=0
      WITH_DEFAULT_MIME=0
      WITH_GDM=0
      WITH_POTPLAYER="${HAS_POTPLAYER}"
      WITH_WGESTURES="${HAS_WGESTURES}"
      ;;
    *)
      die "$(msg "未知预设 '${preset}'（可选: gnome | dwm | both | companions）。" "Unknown preset '${preset}' (expected: gnome | dwm | both | companions).")"
      ;;
  esac
}

# ------------------------------------------------------------------------------
# 4. Parse CLI Arguments
# ------------------------------------------------------------------------------
while [[ $# -gt 0 ]]; do
  case "$1" in
    -h|--help)
      SHOW_HELP=1
      shift
      ;;
    --install)
      ACTION="install"
      CLI_EXPLICIT=1
      shift
      ;;
    --uninstall)
      ACTION="uninstall"
      CLI_EXPLICIT=1
      shift
      ;;
    --status)
      ACTION="status"
      INTERACTIVE=0
      shift
      ;;
    --user)
      [[ $# -ge 2 && -n "${2:-}" ]] || die "--user requires a username argument."
      TARGET_USER="$2"
      shift 2
      ;;
    --user=*)
      TARGET_USER="${1#*=}"
      [[ -n "${TARGET_USER}" ]] || die "--user requires a username argument."
      shift
      ;;
    --lang)
      [[ $# -ge 2 && -n "${2:-}" ]] || die "--lang requires an argument (zh|en|auto)."
      UI_LANG="$2"
      shift 2
      ;;
    --lang=*)
      UI_LANG="${1#*=}"
      shift
      ;;
    -y|--yes)
      ASSUME_YES=1
      INTERACTIVE=0
      shift
      ;;
    --dry-run)
      DRY_RUN=1
      INTERACTIVE=0
      shift
      ;;
    --preset)
      [[ $# -ge 2 && -n "${2:-}" ]] || die "--preset requires an argument (gnome|dwm|both|companions)."
      PRESET_SELECTED="$2"
      apply_preset "${PRESET_SELECTED}"
      CLI_EXPLICIT=1
      INTERACTIVE=0
      shift 2
      ;;
    --preset=*)
      PRESET_SELECTED="${1#*=}"
      apply_preset "${PRESET_SELECTED}"
      CLI_EXPLICIT=1
      INTERACTIVE=0
      shift
      ;;
    --desktop)
      [[ $# -ge 2 && -n "${2:-}" ]] || die "--desktop requires an argument (gnome|dwm|both|none)."
      DESKTOP_MODE="$2"
      CLI_EXPLICIT=1
      INTERACTIVE=0
      shift 2
      ;;
    --desktop=*)
      DESKTOP_MODE="${1#*=}"
      CLI_EXPLICIT=1
      INTERACTIVE=0
      shift
      ;;
    --with-theme)
      WITH_THEME=1
      CLI_EXPLICIT=1
      INTERACTIVE=0
      shift
      ;;
    --no-theme)
      WITH_THEME=0
      CLI_EXPLICIT=1
      INTERACTIVE=0
      shift
      ;;
    --with-apps)
      WITH_APPS=1
      CLI_EXPLICIT=1
      INTERACTIVE=0
      shift
      ;;
    --no-apps)
      WITH_APPS=0
      CLI_EXPLICIT=1
      INTERACTIVE=0
      shift
      ;;
    --with-default-mime)
      WITH_DEFAULT_MIME=1
      CLI_EXPLICIT=1
      INTERACTIVE=0
      shift
      ;;
    --no-default-mime)
      WITH_DEFAULT_MIME=0
      CLI_EXPLICIT=1
      INTERACTIVE=0
      shift
      ;;
    --with-gdm)
      WITH_GDM=1
      CLI_EXPLICIT=1
      INTERACTIVE=0
      shift
      ;;
    --no-gdm)
      WITH_GDM=0
      CLI_EXPLICIT=1
      INTERACTIVE=0
      shift
      ;;
    --with-potplayer)
      WITH_POTPLAYER=1
      CLI_EXPLICIT=1
      INTERACTIVE=0
      shift
      ;;
    --no-potplayer)
      WITH_POTPLAYER=0
      CLI_EXPLICIT=1
      INTERACTIVE=0
      shift
      ;;
    --potplayer-venv)
      POTPLAYER_VENV=1
      POTPLAYER_VENV_EXPLICIT=1
      CLI_EXPLICIT=1
      INTERACTIVE=0
      shift
      ;;
    --no-potplayer-venv)
      POTPLAYER_VENV=0
      POTPLAYER_VENV_EXPLICIT=1
      CLI_EXPLICIT=1
      INTERACTIVE=0
      shift
      ;;
    --potplayer-default)
      POTPLAYER_DEFAULT=1
      CLI_EXPLICIT=1
      INTERACTIVE=0
      shift
      ;;
    --no-potplayer-default)
      POTPLAYER_DEFAULT=0
      CLI_EXPLICIT=1
      INTERACTIVE=0
      shift
      ;;
    --with-wgestures)
      WITH_WGESTURES=1
      CLI_EXPLICIT=1
      INTERACTIVE=0
      shift
      ;;
    --no-wgestures)
      WITH_WGESTURES=0
      CLI_EXPLICIT=1
      INTERACTIVE=0
      shift
      ;;
    --wgestures-no-gnome-ext)
      WGESTURES_NO_GNOME_EXT=1
      WGESTURES_NO_GNOME_EXT_EXPLICIT=1
      CLI_EXPLICIT=1
      INTERACTIVE=0
      shift
      ;;
    --no-byoa)
      BUILD_MODE="clean-room"
      shift
      ;;
    --skip-build)
      BUILD_MODE="skip"
      shift
      ;;
    --aero7-dwm-src)
      [[ $# -ge 2 && -n "${2:-}" ]] || die "--aero7-dwm-src requires a directory argument."
      AERO7_DWM_SRC="$2"
      [[ -f "${AERO7_DWM_SRC}/packaging/aero7-dwm.desktop" ]] && HAS_AERO7_DWM=1
      shift 2
      ;;
    --aero7-dwm-src=*)
      AERO7_DWM_SRC="${1#*=}"
      [[ -f "${AERO7_DWM_SRC}/packaging/aero7-dwm.desktop" ]] && HAS_AERO7_DWM=1
      shift
      ;;
    --aero7-dwm-prefix)
      [[ $# -ge 2 && -n "${2:-}" ]] || die "--aero7-dwm-prefix requires a directory argument."
      AERO7_DWM_PREFIX="$2"
      shift 2
      ;;
    --aero7-dwm-prefix=*)
      AERO7_DWM_PREFIX="${1#*=}"
      shift
      ;;
    --aero7-dwm-sysdir)
      [[ $# -ge 2 && -n "${2:-}" ]] || die "--aero7-dwm-sysdir requires a directory argument."
      AERO7_DWM_SYSDIR="$2"
      shift 2
      ;;
    --aero7-dwm-sysdir=*)
      AERO7_DWM_SYSDIR="${1#*=}"
      shift
      ;;
    --wgestures-prefix)
      [[ $# -ge 2 && -n "${2:-}" ]] || die "--wgestures-prefix requires a directory argument."
      WGESTURES_PREFIX="$2"
      shift 2
      ;;
    --wgestures-prefix=*)
      WGESTURES_PREFIX="${1#*=}"
      shift
      ;;
    --all)
      UNINSTALL_ALL=1
      UNINSTALL_EXPLICIT=1
      INTERACTIVE=0
      shift
      ;;
    --remove-gnome-ext)
      RM_GNOME_EXT=1
      UNINSTALL_EXPLICIT=1
      INTERACTIVE=0
      shift
      ;;
    --remove-theme)
      RM_THEME=1
      UNINSTALL_EXPLICIT=1
      INTERACTIVE=0
      shift
      ;;
    --remove-apps)
      RM_APPS=1
      UNINSTALL_EXPLICIT=1
      INTERACTIVE=0
      shift
      ;;
    --restore-gdm)
      RM_GDM=1
      UNINSTALL_EXPLICIT=1
      INTERACTIVE=0
      shift
      ;;
    --force-gdm)
      FORCE_GDM=1
      RM_GDM=1
      UNINSTALL_EXPLICIT=1
      INTERACTIVE=0
      shift
      ;;
    --remove-aero7-dwm)
      RM_DWM=1
      UNINSTALL_EXPLICIT=1
      INTERACTIVE=0
      shift
      ;;
    --remove-potplayer)
      RM_POTPLAYER=1
      UNINSTALL_EXPLICIT=1
      INTERACTIVE=0
      shift
      ;;
    --purge-potplayer)
      RM_POTPLAYER=1
      PURGE_POTPLAYER=1
      UNINSTALL_EXPLICIT=1
      INTERACTIVE=0
      shift
      ;;
    --remove-wgestures)
      RM_WGESTURES=1
      UNINSTALL_EXPLICIT=1
      INTERACTIVE=0
      shift
      ;;
    --purge-wgestures)
      RM_WGESTURES=1
      PURGE_WGESTURES=1
      UNINSTALL_EXPLICIT=1
      INTERACTIVE=0
      shift
      ;;
    *)
      die "Unknown option: $1 (use --help for usage)"
      ;;
  esac
done

resolve_lang

if [[ "${SHOW_HELP}" -eq 1 ]]; then
  usage
  exit 0
fi

# Validate user
TARGET_UID="$(id -u "${TARGET_USER}" 2>/dev/null)" || die "Target user '${TARGET_USER}' does not exist."
TARGET_GROUP="$(id -gn "${TARGET_USER}" 2>/dev/null || echo "${TARGET_USER}")"
TARGET_HOME="$(getent passwd "${TARGET_USER}" | cut -d: -f6)"
if [[ -z "${TARGET_HOME}" || ! -d "${TARGET_HOME}" || "${TARGET_HOME}" == "/" ]]; then
  die "Invalid or non-existent home directory for user '${TARGET_USER}': '${TARGET_HOME}'"
fi

[[ "${AERO7_DWM_PREFIX}" != "/" ]] && AERO7_DWM_PREFIX="${AERO7_DWM_PREFIX%/}"
[[ "${AERO7_DWM_SYSDIR}" != "/" ]] && AERO7_DWM_SYSDIR="${AERO7_DWM_SYSDIR%/}"
[[ "${WGESTURES_PREFIX}" != "/" ]] && WGESTURES_PREFIX="${WGESTURES_PREFIX%/}"

# Auto-detect whether system Python already has PySide6 (for smart PotPlayer venv default)
SYS_HAS_PYSIDE6=0
if command -v python3 >/dev/null 2>&1 && python3 -c "import PySide6" >/dev/null 2>&1; then
  SYS_HAS_PYSIDE6=1
fi
if [[ "${POTPLAYER_VENV_EXPLICIT}" -eq 0 && "${SYS_HAS_PYSIDE6}" -eq 0 && ! -x "${TARGET_HOME}/.local/share/potplayer-linux/venv/bin/python3" ]]; then
  POTPLAYER_VENV=1
fi

# ------------------------------------------------------------------------------
# 5. Status Probing & Helpers
# ------------------------------------------------------------------------------
ST_GNOME_EXT=0
ST_DWM=0
ST_THEME=0
ST_APPS=0
ST_GDM=0
ST_POTPLAYER=0
ST_WGESTURES=0

probe_status() {
  ST_GNOME_EXT=0
  ST_DWM=0
  ST_THEME=0
  ST_APPS=0
  ST_GDM=0
  ST_POTPLAYER=0
  ST_WGESTURES=0

  [[ -d "${TARGET_HOME}/.local/share/gnome-shell/extensions/aero7-glass@aero7-theme" ]] && ST_GNOME_EXT=1
  if [[ -x "${AERO7_DWM_PREFIX}/bin/aero7-dwm" || -f "${AERO7_DWM_SYSDIR}/share/wayland-sessions/aero7-dwm.desktop" ]]; then
    ST_DWM=1
  fi
  [[ -d "${TARGET_HOME}/.themes/Aero7-Glass" ]] && ST_THEME=1
  if [[ -d "${TARGET_HOME}/.local/share/aero7-apps" || -x "${TARGET_HOME}/.local/bin/aero7-explorer" ]]; then
    ST_APPS=1
  fi
  if [[ -d "/usr/share/gnome-shell/extensions/aero7-logon@aero7-theme" || -f "/usr/share/gnome-shell/gnome-shell-theme.gresource.aero7-backup" ]]; then
    ST_GDM=1
  fi
  if [[ -d "${TARGET_HOME}/.local/share/potplayer-linux" || -x "${TARGET_HOME}/.local/bin/potplayer-linux" ]]; then
    ST_POTPLAYER=1
  fi
  if [[ -x "${WGESTURES_PREFIX}/bin/wgestures-daemon" || -x "${WGESTURES_PREFIX}/libexec/wgestures-inputd" ]]; then
    ST_WGESTURES=1
  fi
}

status_badge() {
  if [[ "$1" -eq 1 ]]; then
    printf '%s[%s]%s' "${C_GREEN}" "$(msg "已安装" "installed")" "${C_RESET}"
  else
    printf '%s[%s]%s' "${C_DIM}" "$(msg "未安装" "not installed")" "${C_RESET}"
  fi
}

chk_box() {
  if [[ "$1" -eq 1 ]]; then
    printf '%s[x]%s' "${C_GREEN}" "${C_RESET}"
  else
    printf '[ ]'
  fi
}

desktop_label() {
  case "${DESKTOP_MODE}" in
    gnome) msg "仅 GNOME 47-49 (Aero7 Shell 扩展)" "GNOME 47-49 only (Aero7 Shell extension)" ;;
    dwm)   msg "仅自定义桌面 aero7-dwm (不装 GNOME 扩展)" "aero7-dwm custom compositor only (no GNOME ext)" ;;
    both)  msg "GNOME + aero7-dwm 双会话并存" "GNOME + aero7-dwm dual-session" ;;
    none)  msg "不改动桌面壳层 (仅安装勾选的应用/模块)" "None (keep desktop shell untouched)" ;;
    *)     printf '%s' "${DESKTOP_MODE}" ;;
  esac
}

build_mode_label() {
  case "${BUILD_MODE}" in
    auto)
      if [[ "${HAS_LOCAL_ASSETS}" -eq 1 ]]; then
        msg "本地 Win7 原件融合 (检测到 local-assets/)" "Local Win7 assets merge (local-assets/ detected)"
      else
        msg "自动构建纯开源净室 dist/" "Auto-build clean-room dist/"
      fi
      ;;
    clean-room)
      msg "纯开源净室构建 (--no-byoa)" "Pure open-source clean-room (--no-byoa)"
      ;;
    skip)
      if [[ "${BUNDLE_MODE}" == "bundle" ]]; then
        msg "离线预构建发行包 (无需构建)" "Prebuilt offline release bundle (no build needed)"
      else
        msg "跳过构建 (直接复用现有 dist/)" "Skip build (reuse existing dist/)"
      fi
      ;;
  esac
}

is_system_dwm_paths() {
  [[ "${AERO7_DWM_PREFIX}" == "/usr/local" || "${AERO7_DWM_PREFIX}" == "/usr" || "${AERO7_DWM_SYSDIR}" == "/usr" || "${AERO7_DWM_SYSDIR}" == "/usr/local" ]]
}

effective_with_gnome_ext() {
  [[ "${DESKTOP_MODE}" == "gnome" || "${DESKTOP_MODE}" == "both" ]] && echo 1 || echo 0
}

effective_with_dwm() {
  [[ "${DESKTOP_MODE}" == "dwm" || "${DESKTOP_MODE}" == "both" ]] && echo 1 || echo 0
}

effective_wgestures_no_gnome_ext() {
  if [[ "${WGESTURES_NO_GNOME_EXT_EXPLICIT}" -eq 1 ]]; then
    echo "${WGESTURES_NO_GNOME_EXT}"
  elif [[ "${DESKTOP_MODE}" == "dwm" ]]; then
    echo 1
  else
    echo 0
  fi
}

needs_aero7_install_step() {
  local gext dwm
  gext="$(effective_with_gnome_ext)"
  dwm="$(effective_with_dwm)"
  if [[ "${gext}" -eq 1 || "${dwm}" -eq 1 || "${WITH_THEME}" -eq 1 || "${WITH_APPS}" -eq 1 || "${WITH_GDM}" -eq 1 ]]; then
    echo 1
  else
    echo 0
  fi
}

needs_sudo_install() {
  local dwm
  dwm="$(effective_with_dwm)"
  if [[ "${WITH_GDM}" -eq 1 || "${WITH_WGESTURES}" -eq 1 ]]; then
    echo 1
  elif [[ "${dwm}" -eq 1 ]] && is_system_dwm_paths; then
    echo 1
  else
    echo 0
  fi
}

needs_sudo_uninstall() {
  if [[ "${RM_GDM}" -eq 1 || "${RM_WGESTURES}" -eq 1 ]]; then
    echo 1
  elif [[ "${RM_DWM}" -eq 1 ]] && is_system_dwm_paths; then
    echo 1
  else
    echo 0
  fi
}

shell_quote() {
  printf '%q' "$1"
}

format_equivalent_cli() {
  local args=("./setup.sh")
  if [[ "${ACTION}" == "install" ]]; then
    args+=(--desktop "${DESKTOP_MODE}")
    if [[ "${WITH_THEME}" -eq 1 ]]; then args+=(--with-theme); else args+=(--no-theme); fi
    if [[ "${WITH_APPS}" -eq 1 ]]; then
      args+=(--with-apps)
      if [[ "${WITH_DEFAULT_MIME}" -eq 0 ]]; then args+=(--no-default-mime); fi
    else
      args+=(--no-apps)
    fi
    [[ "${WITH_GDM}" -eq 1 ]] && args+=(--with-gdm)
    if [[ "${WITH_POTPLAYER}" -eq 1 ]]; then
      args+=(--with-potplayer)
      [[ "${POTPLAYER_VENV}" -eq 1 ]] && args+=(--potplayer-venv) || args+=(--no-potplayer-venv)
      [[ "${POTPLAYER_DEFAULT}" -eq 1 ]] && args+=(--potplayer-default) || args+=(--no-potplayer-default)
    fi
    if [[ "${WITH_WGESTURES}" -eq 1 ]]; then
      args+=(--with-wgestures)
      if [[ "$(effective_wgestures_no_gnome_ext)" -eq 1 && "${DESKTOP_MODE}" != "dwm" ]]; then
        args+=(--wgestures-no-gnome-ext)
      fi
    fi
    if [[ "${BUNDLE_MODE}" == "repo" ]]; then
      [[ "${BUILD_MODE}" == "clean-room" ]] && args+=(--no-byoa)
      [[ "${BUILD_MODE}" == "skip" ]] && args+=(--skip-build)
    fi
  else
    args+=(--uninstall)
    [[ "${RM_GNOME_EXT}" -eq 1 ]] && args+=(--remove-gnome-ext)
    [[ "${RM_THEME}" -eq 1 ]] && args+=(--remove-theme)
    [[ "${RM_APPS}" -eq 1 ]] && args+=(--remove-apps)
    [[ "${RM_GDM}" -eq 1 ]] && args+=(--restore-gdm)
    [[ "${FORCE_GDM}" -eq 1 ]] && args+=(--force-gdm)
    [[ "${RM_DWM}" -eq 1 ]] && args+=(--remove-aero7-dwm)
    if [[ "${RM_POTPLAYER}" -eq 1 ]]; then
      [[ "${PURGE_POTPLAYER}" -eq 1 ]] && args+=(--purge-potplayer) || args+=(--remove-potplayer)
    fi
    if [[ "${RM_WGESTURES}" -eq 1 ]]; then
      [[ "${PURGE_WGESTURES}" -eq 1 ]] && args+=(--purge-wgestures) || args+=(--remove-wgestures)
    fi
  fi
  if [[ "${TARGET_USER}" != "${USER:-}" ]]; then
    args+=(--user "${TARGET_USER}")
  fi
  [[ "${AERO7_DWM_PREFIX}" != "/usr/local" ]] && args+=(--aero7-dwm-prefix "${AERO7_DWM_PREFIX}")
  [[ "${AERO7_DWM_SYSDIR}" != "/usr" ]] && args+=(--aero7-dwm-sysdir "${AERO7_DWM_SYSDIR}")
  [[ "${WGESTURES_PREFIX}" != "/usr/local" ]] && args+=(--wgestures-prefix "${WGESTURES_PREFIX}")
  args+=(--yes)

  local out="" a
  for a in "${args[@]}"; do
    out+="${out:+ }$(shell_quote "${a}")"
  done
  printf '%s' "${out}"
}

run_as_target_user() {
  if [[ "$(id -un)" == "${TARGET_USER}" ]]; then
    HOME="${TARGET_HOME}" \
    XDG_RUNTIME_DIR="${XDG_RUNTIME_DIR:-/run/user/${TARGET_UID}}" \
    DBUS_SESSION_BUS_ADDRESS="${DBUS_SESSION_BUS_ADDRESS:-unix:path=/run/user/${TARGET_UID}/bus}" \
    "$@"
  elif command -v runuser >/dev/null 2>&1; then
    runuser -u "${TARGET_USER}" -- env \
      HOME="${TARGET_HOME}" \
      XDG_RUNTIME_DIR="/run/user/${TARGET_UID}" \
      DBUS_SESSION_BUS_ADDRESS="unix:path=/run/user/${TARGET_UID}/bus" \
      "$@"
  else
    local cmd_str="" arg
    for arg in "$@"; do
      cmd_str+="${cmd_str:+ }$(shell_quote "${arg}")"
    done
    su -s /bin/bash "${TARGET_USER}" -c "HOME=$(shell_quote "${TARGET_HOME}") XDG_RUNTIME_DIR=/run/user/${TARGET_UID} DBUS_SESSION_BUS_ADDRESS=unix:path=/run/user/${TARGET_UID}/bus ${cmd_str}"
  fi
}

run_as_root() {
  if [[ "$(id -u)" -eq 0 ]]; then
    "$@"
  else
    sudo "$@"
  fi
}

# ------------------------------------------------------------------------------
# 6. Status Printing & Validation / Pre-Flight Checks
# ------------------------------------------------------------------------------
print_status() {
  probe_status
  printf '%s================================================================%s\n' "${C_CYAN}" "${C_RESET}"
  printf '  %s%s%s  (%s: %s, %s: %s)\n' \
    "${C_BOLD}" "$(msg "Aero7 Glass Suite 本机安装状态" "Aero7 Glass Suite Installation Status")" "${C_RESET}" \
    "$(msg "用户" "user")" "${TARGET_USER}" \
    "$(msg "目录模式" "mode")" "${BUNDLE_MODE}"
  printf '%s================================================================%s\n' "${C_CYAN}" "${C_RESET}"
  printf '  %-36s %s\n' "$(msg "GNOME Shell 扩展 (aero7-glass)" "GNOME Shell extension (aero7-glass)")" "$(status_badge "${ST_GNOME_EXT}")"
  printf '  %-36s %s\n' "$(msg "自定义桌面合成器 (aero7-dwm)" "Custom compositor (aero7-dwm)")" "$(status_badge "${ST_DWM}")"
  printf '  %-36s %s\n' "$(msg "Aero7 主题与基础资产" "Aero7 themes & shared assets")" "$(status_badge "${ST_THEME}")"
  printf '  %-36s %s\n' "$(msg "Aero7 10 大原生 GTK4 应用" "Aero7 10 native GTK4 apps")" "$(status_badge "${ST_APPS}")"
  printf '  %-36s %s\n' "$(msg "GDM Win7 登录界面叠加层" "GDM Win7 LogonUI overlay")" "$(status_badge "${ST_GDM}")"
  printf '  %-36s %s\n' "PotPlayer for Linux" "$(status_badge "${ST_POTPLAYER}")"
  printf '  %-36s %s\n' "WGestures for Linux" "$(status_badge "${ST_WGESTURES}")"
  printf '%s================================================================%s\n' "${C_CYAN}" "${C_RESET}"
}

validate_selections() {
  if [[ "${ACTION}" == "install" ]]; then
    case "${DESKTOP_MODE}" in
      gnome|dwm|both|none) ;;
      *) die "$(msg "无效的 --desktop 模式: '${DESKTOP_MODE}'（可选: gnome | dwm | both | none）。" "Invalid --desktop mode: '${DESKTOP_MODE}' (expected: gnome | dwm | both | none).")" ;;
    esac

    local dwm
    dwm="$(effective_with_dwm)"
    if [[ "${dwm}" -eq 1 && "${HAS_AERO7_DWM}" -ne 1 ]]; then
      die "$(msg "已选择 aero7-dwm，但未找到 aero7-dwm/ 源码目录（可通过 --aero7-dwm-src 指定）。" "aero7-dwm selected, but aero7-dwm/ source directory not found (pass --aero7-dwm-src <dir>).")"
    fi
    if [[ "${WITH_POTPLAYER}" -eq 1 && "${HAS_POTPLAYER}" -ne 1 ]]; then
      die "$(msg "已选择 PotPlayer，但当前目录未包含 potplayer-linux/。" "PotPlayer selected, but potplayer-linux/ is not present in this directory.")"
    fi
    if [[ "${WITH_WGESTURES}" -eq 1 && "${HAS_WGESTURES}" -ne 1 ]]; then
      die "$(msg "已选择 WGestures，但当前目录未包含 wgestures-linux/。" "WGestures selected, but wgestures-linux/ is not present in this directory.")"
    fi
    if [[ "$(needs_aero7_install_step)" -eq 0 && "${WITH_POTPLAYER}" -eq 0 && "${WITH_WGESTURES}" -eq 0 ]]; then
      die "$(msg "未选择任何需要安装的模块。" "No components selected for installation.")"
    fi
  elif [[ "${ACTION}" == "uninstall" ]]; then
    if [[ "${UNINSTALL_ALL}" -eq 1 ]]; then
      probe_status
      RM_GNOME_EXT=1
      RM_THEME=1
      RM_APPS=1
      [[ "${ST_GDM}" -eq 1 ]] && RM_GDM=1
      [[ "${ST_DWM}" -eq 1 ]] && RM_DWM=1
      [[ "${ST_POTPLAYER}" -eq 1 && "${HAS_POTPLAYER}" -eq 1 ]] && RM_POTPLAYER=1
      [[ "${ST_WGESTURES}" -eq 1 && "${HAS_WGESTURES}" -eq 1 ]] && RM_WGESTURES=1
    elif [[ "${UNINSTALL_EXPLICIT}" -eq 0 && "${INTERACTIVE}" -eq 0 ]]; then
      die "$(msg "非交互卸载模式下请指定要卸载的模块（或传入 --all）。" "Non-interactive --uninstall requires component flags (or --all).")"
    fi
    if [[ "${RM_GNOME_EXT}" -eq 0 && "${RM_THEME}" -eq 0 && "${RM_APPS}" -eq 0 && "${RM_GDM}" -eq 0 && "${RM_DWM}" -eq 0 && "${RM_POTPLAYER}" -eq 0 && "${RM_WGESTURES}" -eq 0 ]]; then
      die "$(msg "未选择任何需要卸载的模块。" "No components selected for uninstallation.")"
    fi
    if [[ "${RM_POTPLAYER}" -eq 1 && "${HAS_POTPLAYER}" -ne 1 ]]; then
      die "$(msg "当前目录未包含 potplayer-linux/uninstall.sh。" "potplayer-linux/uninstall.sh not found in this directory.")"
    fi
    if [[ "${RM_WGESTURES}" -eq 1 && "${HAS_WGESTURES}" -ne 1 ]]; then
      die "$(msg "当前目录未包含 wgestures-linux/uninstall.sh。" "wgestures-linux/uninstall.sh not found in this directory.")"
    fi
  fi
}

PREFLIGHT_ERRORS=0
run_preflight_checks() {
  PREFLIGHT_ERRORS=0
  local dnf_hints=()

  msgln "${C_BOLD}[依赖与环境预检]${C_RESET}" "${C_BOLD}[Pre-flight Dependency Check]${C_RESET}"

  if [[ "${ACTION}" == "install" ]]; then
    if [[ "$(needs_aero7_install_step)" -eq 1 ]]; then
      if command -v python3 >/dev/null 2>&1; then
        printf '  %s[OK]%s   python3\n' "${C_GREEN}" "${C_RESET}"
      else
        printf '  %s[MISS]%s python3\n' "${C_RED}" "${C_RESET}"
        dnf_hints+=("python3")
        PREFLIGHT_ERRORS=$((PREFLIGHT_ERRORS + 1))
      fi

      if [[ "${BUNDLE_MODE}" == "repo" && "${BUILD_MODE}" == "skip" && ! -d "${DIST_DIR}/themes" ]]; then
        printf '  %s[MISS]%s %s\n' "${C_RED}" "${C_RESET}" "$(msg "选择跳过构建但 dist/themes 不存在" "--skip-build requested but dist/themes does not exist")"
        PREFLIGHT_ERRORS=$((PREFLIGHT_ERRORS + 1))
      fi
    fi

    if [[ "${WITH_GDM}" -eq 1 ]]; then
      local gdm_ok=1
      for cmd in gresource glib-compile-resources; do
        if ! command -v "${cmd}" >/dev/null 2>&1; then
          printf '  %s[MISS]%s %s (%s)\n' "${C_RED}" "${C_RESET}" "${cmd}" "$(msg "GDM 叠加层需要" "required for GDM overlay")"
          gdm_ok=0
          PREFLIGHT_ERRORS=$((PREFLIGHT_ERRORS + 1))
        fi
      done
      if [[ "${gdm_ok}" -eq 1 ]]; then
        printf '  %s[OK]%s   gresource / glib-compile-resources (GDM)\n' "${C_GREEN}" "${C_RESET}"
      else
        dnf_hints+=("glib2-devel")
      fi
    fi

    if [[ "$(effective_with_dwm)" -eq 1 ]]; then
      if [[ -f "${AERO7_DWM_SRC}/target/release/aero7-dwm" || -f "${AERO7_DWM_SRC}/bin/aero7-dwm" ]]; then
        printf '  %s[OK]%s   aero7-dwm %s\n' "${C_GREEN}" "${C_RESET}" "$(msg "已检测到编译产物" "prebuilt binary found")"
      elif [[ "${AERO7_DWM_SKIP_BUILD:-0}" == "1" ]]; then
        printf '  %s[WARN]%s aero7-dwm %s\n' "${C_YELLOW}" "${C_RESET}" "$(msg "已跳过编译，仅安装脚本与会话描述" "build skipped; installing scripts & descriptors only")"
      elif command -v cargo >/dev/null 2>&1; then
        printf '  %s[OK]%s   cargo (%s)\n' "${C_GREEN}" "${C_RESET}" "$(msg "将自动编译 aero7-dwm" "will build aero7-dwm")"
      else
        printf '  %s[MISS]%s cargo (%s)\n' "${C_RED}" "${C_RESET}" "$(msg "未找到预编译 aero7-dwm 且缺少 Rust 工具链" "no prebuilt aero7-dwm binary and cargo not found")"
        dnf_hints+=("cargo" "rust" "gcc" "pam-devel")
        PREFLIGHT_ERRORS=$((PREFLIGHT_ERRORS + 1))
      fi
    fi

    if [[ "${WITH_POTPLAYER}" -eq 1 ]]; then
      if [[ "${POTPLAYER_VENV}" -eq 1 ]]; then
        printf '  %s[OK]%s   PotPlayer (%s)\n' "${C_GREEN}" "${C_RESET}" "$(msg "将创建隔离 venv 安装 PySide6" "will create isolated venv with PySide6")"
      elif [[ "${SYS_HAS_PYSIDE6}" -eq 1 || -x "${TARGET_HOME}/.local/share/potplayer-linux/venv/bin/python3" ]]; then
        printf '  %s[OK]%s   PotPlayer (PySide6)\n' "${C_GREEN}" "${C_RESET}"
      else
        printf '  %s[WARN]%s %s\n' "${C_YELLOW}" "${C_RESET}" "$(msg "未检测到系统 PySide6，建议开启 PotPlayer 独立 venv（--potplayer-venv）" "PySide6 not found in system Python; consider --potplayer-venv")"
      fi
    fi

    if [[ "${WITH_WGESTURES}" -eq 1 ]]; then
      local wg_ok=1
      for cmd in gcc make; do
        if ! command -v "${cmd}" >/dev/null 2>&1; then
          printf '  %s[MISS]%s %s (%s)\n' "${C_RED}" "${C_RESET}" "${cmd}" "$(msg "编译 wgestures-inputd 需要" "required to compile wgestures-inputd")"
          dnf_hints+=("${cmd}")
          wg_ok=0
          PREFLIGHT_ERRORS=$((PREFLIGHT_ERRORS + 1))
        fi
      done
      if [[ "${wg_ok}" -eq 1 ]]; then
        printf '  %s[OK]%s   gcc / make (WGestures inputd)\n' "${C_GREEN}" "${C_RESET}"
      fi
    fi
  fi

  local need_su=0
  if [[ "${ACTION}" == "install" ]]; then
    need_su="$(needs_sudo_install)"
  else
    need_su="$(needs_sudo_uninstall)"
  fi
  if [[ "${need_su}" -eq 1 && "$(id -u)" -ne 0 ]]; then
    if command -v sudo >/dev/null 2>&1; then
      printf '  %s[OK]%s   sudo (%s)\n' "${C_GREEN}" "${C_RESET}" "$(msg "系统级步骤需要提权" "required for system-level steps")"
    else
      printf '  %s[MISS]%s sudo (%s)\n' "${C_RED}" "${C_RESET}" "$(msg "所选系统级步骤需要 sudo 或以 root 运行" "selected system-level steps require sudo or root")"
      PREFLIGHT_ERRORS=$((PREFLIGHT_ERRORS + 1))
    fi
  fi

  if [[ "${#dnf_hints[@]}" -gt 0 ]]; then
    printf '\n  %s%s%s\n' "${C_YELLOW}" "$(msg "建议先安装缺失依赖：" "Install missing packages first:")" "${C_RESET}"
    printf '    sudo dnf install -y %s\n' "${dnf_hints[*]}"
  fi
}

# ------------------------------------------------------------------------------
# 7. Interactive Menu Rendering & Input Loop
# ------------------------------------------------------------------------------
init_uninstall_defaults() {
  probe_status
  RM_GNOME_EXT="${ST_GNOME_EXT}"
  RM_THEME="${ST_THEME}"
  RM_APPS="${ST_APPS}"
  RM_GDM="${ST_GDM}"
  RM_DWM="${ST_DWM}"
  RM_POTPLAYER=0
  [[ "${ST_POTPLAYER}" -eq 1 && "${HAS_POTPLAYER}" -eq 1 ]] && RM_POTPLAYER=1
  RM_WGESTURES=0
  [[ "${ST_WGESTURES}" -eq 1 && "${HAS_WGESTURES}" -eq 1 ]] && RM_WGESTURES=1
}

cycle_desktop_mode() {
  case "${DESKTOP_MODE}" in
    gnome)
      if [[ "${HAS_AERO7_DWM}" -eq 1 ]]; then
        DESKTOP_MODE="dwm"
      else
        DESKTOP_MODE="none"
      fi
      ;;
    dwm)
      DESKTOP_MODE="both"
      ;;
    both)
      DESKTOP_MODE="none"
      ;;
    none)
      DESKTOP_MODE="gnome"
      if [[ "${WITH_THEME}" -eq 0 && "${WITH_APPS}" -eq 0 ]]; then
        WITH_THEME=1
        WITH_APPS=1
        WITH_DEFAULT_MIME=1
      fi
      ;;
  esac
}

cycle_build_mode() {
  [[ "${BUNDLE_MODE}" == "repo" ]] || return 0
  case "${BUILD_MODE}" in
    auto)
      BUILD_MODE="clean-room"
      ;;
    clean-room)
      if [[ -d "${DIST_DIR}/themes" ]]; then
        BUILD_MODE="skip"
      else
        BUILD_MODE="auto"
      fi
      ;;
    skip)
      BUILD_MODE="auto"
      ;;
  esac
}

draw_install_menu() {
  probe_status
  printf '\n%s================================================================%s\n' "${C_CYAN}" "${C_RESET}"
  printf '  %s%s%s  (%s: %s)\n' \
    "${C_BOLD}" "$(msg "Aero7 Glass Suite 交互式安装与管理向导" "Aero7 Glass Suite Interactive Setup Wizard")" "${C_RESET}" \
    "$(msg "目标用户" "User")" "${TARGET_USER}"
  printf '%s================================================================%s\n' "${C_CYAN}" "${C_RESET}"
  printf '  %s: %s[%s]%s   %s\n\n' \
    "$(msg "当前模式" "Mode")" "${C_GREEN}" "$(msg "安装 / 更新" "Install / Update")" "${C_RESET}" \
    "$(msg "(按 m 切换为 卸载/回滚 | l 切换中英文)" "(m: Uninstall mode | l: zh/en)")"

  printf '  %s:\n' "$(msg "快捷预设" "Quick Presets")"
  if [[ "${HAS_AERO7_DWM}" -eq 1 ]]; then
    printf '    %sp1%s) %-24s %sp2%s) %s\n' \
      "${C_CYAN}" "${C_RESET}" "$(msg "GNOME 47-49 完整体验" "GNOME 47-49 Full")" \
      "${C_CYAN}" "${C_RESET}" "$(msg "自定义桌面 aero7-dwm 体验" "aero7-dwm Custom Desktop")"
    printf '    %sp3%s) %-24s %sp4%s) %s\n\n' \
      "${C_CYAN}" "${C_RESET}" "$(msg "双桌面全家桶" "Dual-Session Full Suite")" \
      "${C_CYAN}" "${C_RESET}" "$(msg "仅安装伴生应用 (不改桌面)" "Companion Apps Only")"
  else
    printf '    %sp1%s) %-24s %sp3%s) %s\n\n' \
      "${C_CYAN}" "${C_RESET}" "$(msg "GNOME 47-49 完整体验" "GNOME 47-49 Full")" \
      "${C_CYAN}" "${C_RESET}" "$(msg "GNOME + 可用组件全装" "GNOME + Available Modules")"
  fi

  printf '  %s[1]%s %s : %s%s%s\n' \
    "${C_BOLD}" "${C_RESET}" "$(msg "目标桌面环境" "Target Desktop")" "${C_CYAN}" "$(desktop_label)" "${C_RESET}"
  if [[ "${DESKTOP_MODE}" == "dwm" ]]; then
    printf '      %s%s%s\n' "${C_DIM}" \
      "$(msg "提示: 不装 GNOME 扩展；勾选主题时会写入全局 GTK4/GTK3 主题以统一窗口外观" "Note: Skips GNOME ext; enabling Theme also sets global GTK4/GTK3 styling")" \
      "${C_RESET}"
  fi
  printf '\n  %s--- %s ---%s\n' "${C_DIM}" "$(msg "Aero7 核心模块" "Aero7 Core Modules")" "${C_RESET}"
  printf '  [2] %s %-44s %s\n' \
    "$(chk_box "${WITH_THEME}")" \
    "$(msg "Aero7 主题与基础资产 (GTK4/GTK3/图标/指针/壁纸/音效)" "Aero7 Themes & Assets (GTK4/GTK3/icons/cursors/walls/sounds)")" \
    "$(status_badge "${ST_THEME}")"
  printf '  [3] %s %-44s %s\n' \
    "$(chk_box "${WITH_APPS}")" \
    "$(msg "Aero7 10 大原生 GTK4 应用 (整体模块)" "Aero7 10 Native GTK4 Apps Suite (single module)")" \
    "$(status_badge "${ST_APPS}")"
  if [[ "${WITH_APPS}" -eq 1 ]]; then
    printf '  [4] %s   %s\n' \
      "$(chk_box "${WITH_DEFAULT_MIME}")" \
      "$(msg "└─ 设为默认打开方式 (MIME) 并固定任务栏" "└─ Register default MIME handlers & taskbar pins")"
  else
    printf '  %s[4] [-]   %s%s\n' "${C_DIM}" \
      "$(msg "└─ 设为默认打开方式 (需先勾选 [3])" "└─ Register default MIME handlers (enable [3] first)")" \
      "${C_RESET}"
  fi
  printf '  [5] %s %-36s %s[sudo]%s %s\n' \
    "$(chk_box "${WITH_GDM}")" \
    "$(msg "GDM Win7 登录界面叠加层 (含自动备份)" "GDM Win7 LogonUI Overlay (auto-backup)")" \
    "${C_YELLOW}" "${C_RESET}" \
    "$(status_badge "${ST_GDM}")"

  if [[ "${HAS_POTPLAYER}" -eq 1 || "${HAS_WGESTURES}" -eq 1 ]]; then
    printf '\n  %s--- %s ---%s\n' "${C_DIM}" "$(msg "独立伴生应用" "Standalone Companion Apps")" "${C_RESET}"
  fi
  if [[ "${HAS_POTPLAYER}" -eq 1 ]]; then
    printf '  [6] %s %-44s %s\n' \
      "$(chk_box "${WITH_POTPLAYER}")" \
      "PotPlayer for Linux (Qt6/libmpv)" \
      "$(status_badge "${ST_POTPLAYER}")"
    if [[ "${WITH_POTPLAYER}" -eq 1 ]]; then
      printf '  [7] %s   %s\n' \
        "$(chk_box "${POTPLAYER_VENV}")" \
        "$(msg "├─ 使用独立 Python venv 安装 PySide6" "├─ Create isolated Python venv for PySide6")"
      printf '  [8] %s   %s\n' \
        "$(chk_box "${POTPLAYER_DEFAULT}")" \
        "$(msg "└─ 设为默认视频播放器 (MIME)" "└─ Set as default video player (MIME)")"
    fi
  fi
  if [[ "${HAS_WGESTURES}" -eq 1 ]]; then
    printf '  [9] %s %-36s %s[sudo]%s %s\n' \
      "$(chk_box "${WITH_WGESTURES}")" \
      "$(msg "WGestures for Linux (全局鼠标手势)" "WGestures for Linux (global mouse gestures)")" \
      "${C_YELLOW}" "${C_RESET}" \
      "$(status_badge "${ST_WGESTURES}")"
    if [[ "${WITH_WGESTURES}" -eq 1 ]]; then
      if [[ "$(effective_wgestures_no_gnome_ext)" -eq 1 ]]; then
        printf '      %s%s%s\n' "${C_DIM}" \
          "$(msg "└─ 桌面联动: 自动跳过 GNOME 扩展，直连 aero7-dwm 原生手势 IPC" "└─ Desktop link: skipping GNOME ext, using native aero7-dwm IPC")" \
          "${C_RESET}"
      else
        printf '      %s%s%s\n' "${C_DIM}" \
          "$(msg "└─ 桌面联动: 安装 GNOME Shell 轨迹扩展 + 兼容 aero7-dwm IPC" "└─ Desktop link: installing GNOME Shell overlay + aero7-dwm IPC")" \
          "${C_RESET}"
      fi
    fi
  fi

  if [[ "${BUNDLE_MODE}" == "repo" ]]; then
    printf '\n  %s--- %s ---%s\n' "${C_DIM}" "$(msg "构建选项" "Build Options")" "${C_RESET}"
    printf '  [b] %s : %s\n' "$(msg "资产构建模式" "Asset Build Mode")" "$(build_mode_label)"
  fi

  printf '\n  %s\n' "$(msg "操作: 输入编号切换 | p1-p4 快捷预设 | c 查看摘要并安装 | q 退出" "Action: number to toggle | p1-p4 preset | c review & install | q quit")"
}

draw_uninstall_menu() {
  probe_status
  printf '\n%s================================================================%s\n' "${C_CYAN}" "${C_RESET}"
  printf '  %s%s%s  (%s: %s)\n' \
    "${C_BOLD}" "$(msg "Aero7 Glass Suite 选择性卸载与无损回滚" "Aero7 Glass Suite Selective Uninstall & Rollback")" "${C_RESET}" \
    "$(msg "目标用户" "User")" "${TARGET_USER}"
  printf '%s================================================================%s\n' "${C_CYAN}" "${C_RESET}"
  printf '  %s: %s[%s]%s   %s\n\n' \
    "$(msg "当前模式" "Mode")" "${C_YELLOW}" "$(msg "卸载 / 回滚" "Uninstall / Rollback")" "${C_RESET}" \
    "$(msg "(按 m 切换为 安装/更新 | l 切换中英文)" "(m: Install mode | l: zh/en)")"

  printf '  [1] %s %-44s %s\n' \
    "$(chk_box "${RM_GNOME_EXT}")" \
    "$(msg "Aero7 GNOME Shell 扩展 (aero7-glass)" "Aero7 GNOME Shell extension (aero7-glass)")" \
    "$(status_badge "${ST_GNOME_EXT}")"
  printf '  [2] %s %-44s %s\n' \
    "$(chk_box "${RM_THEME}")" \
    "$(msg "Aero7 主题与基础资产 (并重置界面 GSettings)" "Aero7 Themes & Assets (resets theme GSettings)")" \
    "$(status_badge "${ST_THEME}")"
  printf '  [3] %s %-44s %s\n' \
    "$(chk_box "${RM_APPS}")" \
    "$(msg "Aero7 10 大原生 GTK4 应用 (并还原默认 MIME)" "Aero7 10 Native GTK4 Apps (restores MIMEs)")" \
    "$(status_badge "${ST_APPS}")"
  printf '  [4] %s %-36s %s[sudo]%s %s\n' \
    "$(chk_box "${RM_GDM}")" \
    "$(msg "还原 GDM 原始登录界面" "Restore stock GDM login screen")" \
    "${C_YELLOW}" "${C_RESET}" \
    "$(status_badge "${ST_GDM}")"

  if [[ "${HAS_AERO7_DWM}" -eq 1 || "${ST_DWM}" -eq 1 ]]; then
    printf '  [5] %s %-36s %s[sudo]%s %s\n' \
      "$(chk_box "${RM_DWM}")" \
      "$(msg "自定义桌面合成器 aero7-dwm" "Custom compositor aero7-dwm")" \
      "${C_YELLOW}" "${C_RESET}" \
      "$(status_badge "${ST_DWM}")"
  fi
  if [[ "${HAS_POTPLAYER}" -eq 1 ]]; then
    printf '  [6] %s %-44s %s\n' \
      "$(chk_box "${RM_POTPLAYER}")" \
      "PotPlayer for Linux" \
      "$(status_badge "${ST_POTPLAYER}")"
    if [[ "${RM_POTPLAYER}" -eq 1 ]]; then
      printf '  [7] %s   %s\n' \
        "$(chk_box "${PURGE_POTPLAYER}")" \
        "$(msg "└─ 同时删除 PotPlayer 用户配置与缓存" "└─ Also delete PotPlayer user config & cache")"
    fi
  fi
  if [[ "${HAS_WGESTURES}" -eq 1 ]]; then
    printf '  [8] %s %-36s %s[sudo]%s %s\n' \
      "$(chk_box "${RM_WGESTURES}")" \
      "WGestures for Linux" \
      "${C_YELLOW}" "${C_RESET}" \
      "$(status_badge "${ST_WGESTURES}")"
    if [[ "${RM_WGESTURES}" -eq 1 ]]; then
      printf '  [9] %s   %s\n' \
        "$(chk_box "${PURGE_WGESTURES}")" \
        "$(msg "└─ 同时删除 WGestures 用户配置" "└─ Also delete WGestures user config")"
    fi
  fi

  printf '\n  %s\n' "$(msg "操作: 输入编号切换 | a 全选已安装项 | n 清空 | c 查看摘要并卸载 | q 退出" "Action: number to toggle | a select installed | n clear | c review & uninstall | q quit")"
}

interactive_loop() {
  if [[ ! -t 0 ]]; then
    die "$(msg "当前非交互式终端。请传入命令行选项（使用 --help 查看示例）。" "Standard input is not a TTY. Pass explicit CLI flags (see --help).")"
  fi

  if [[ "${ACTION}" == "uninstall" && "${UNINSTALL_EXPLICIT}" -eq 0 ]]; then
    init_uninstall_defaults
  fi

  while true; do
    if [[ "${ACTION}" == "install" ]]; then
      draw_install_menu
    else
      draw_uninstall_menu
    fi

    printf '> '
    local choice=""
    if ! IFS= read -r choice; then
      printf '\n'
      exit 0
    fi
    choice="${choice,,}"
    choice="${choice//[[:space:]]/}"

    case "${choice}" in
      q|quit|exit)
        msgln "已退出，未做任何改动。" "Exited without making changes."
        exit 0
        ;;
      l|lang)
        if [[ "${UI_LANG}" == "zh" ]]; then UI_LANG="en"; else UI_LANG="zh"; fi
        ;;
      m|mode)
        if [[ "${ACTION}" == "install" ]]; then
          ACTION="uninstall"
          init_uninstall_defaults
        else
          ACTION="install"
        fi
        ;;
      c|go|start|"")
        if [[ "${choice}" == "" ]]; then
          continue
        fi
        if (validate_selections); then
          if confirm_summary; then
            return 0
          fi
        fi
        ;;
      *)
        if [[ "${ACTION}" == "install" ]]; then
          case "${choice}" in
            p1) apply_preset gnome ;;
            p2)
              if [[ "${HAS_AERO7_DWM}" -eq 1 ]]; then
                apply_preset dwm
              else
                msgln "${C_YELLOW}当前目录未包含 aero7-dwm/。${C_RESET}" "${C_YELLOW}aero7-dwm/ not found in this directory.${C_RESET}"
              fi
              ;;
            p3) apply_preset both ;;
            p4) apply_preset companions ;;
            1) cycle_desktop_mode ;;
            2) WITH_THEME=$((1 - WITH_THEME)) ;;
            3) WITH_APPS=$((1 - WITH_APPS)) ;;
            4)
              if [[ "${WITH_APPS}" -eq 1 ]]; then
                WITH_DEFAULT_MIME=$((1 - WITH_DEFAULT_MIME))
              fi
              ;;
            5) WITH_GDM=$((1 - WITH_GDM)) ;;
            6)
              [[ "${HAS_POTPLAYER}" -eq 1 ]] && WITH_POTPLAYER=$((1 - WITH_POTPLAYER))
              ;;
            7)
              if [[ "${HAS_POTPLAYER}" -eq 1 && "${WITH_POTPLAYER}" -eq 1 ]]; then
                POTPLAYER_VENV=$((1 - POTPLAYER_VENV))
                POTPLAYER_VENV_EXPLICIT=1
              fi
              ;;
            8)
              if [[ "${HAS_POTPLAYER}" -eq 1 && "${WITH_POTPLAYER}" -eq 1 ]]; then
                POTPLAYER_DEFAULT=$((1 - POTPLAYER_DEFAULT))
              fi
              ;;
            9)
              [[ "${HAS_WGESTURES}" -eq 1 ]] && WITH_WGESTURES=$((1 - WITH_WGESTURES))
              ;;
            b) cycle_build_mode ;;
            *)
              msgln "${C_YELLOW}无效输入: ${choice}${C_RESET}" "${C_YELLOW}Invalid selection: ${choice}${C_RESET}"
              ;;
          esac
        else
          case "${choice}" in
            a|all) init_uninstall_defaults ;;
            n|none)
              RM_GNOME_EXT=0; RM_THEME=0; RM_APPS=0; RM_GDM=0
              RM_DWM=0; RM_POTPLAYER=0; PURGE_POTPLAYER=0
              RM_WGESTURES=0; PURGE_WGESTURES=0
              ;;
            1) RM_GNOME_EXT=$((1 - RM_GNOME_EXT)) ;;
            2) RM_THEME=$((1 - RM_THEME)) ;;
            3) RM_APPS=$((1 - RM_APPS)) ;;
            4) RM_GDM=$((1 - RM_GDM)) ;;
            5) [[ "${HAS_AERO7_DWM}" -eq 1 || "${ST_DWM}" -eq 1 ]] && RM_DWM=$((1 - RM_DWM)) ;;
            6) [[ "${HAS_POTPLAYER}" -eq 1 ]] && RM_POTPLAYER=$((1 - RM_POTPLAYER)) ;;
            7) [[ "${HAS_POTPLAYER}" -eq 1 && "${RM_POTPLAYER}" -eq 1 ]] && PURGE_POTPLAYER=$((1 - PURGE_POTPLAYER)) ;;
            8) [[ "${HAS_WGESTURES}" -eq 1 ]] && RM_WGESTURES=$((1 - RM_WGESTURES)) ;;
            9) [[ "${HAS_WGESTURES}" -eq 1 && "${RM_WGESTURES}" -eq 1 ]] && PURGE_WGESTURES=$((1 - PURGE_WGESTURES)) ;;
            *)
              msgln "${C_YELLOW}无效输入: ${choice}${C_RESET}" "${C_YELLOW}Invalid selection: ${choice}${C_RESET}"
              ;;
          esac
        fi
        ;;
    esac
  done
}

# ------------------------------------------------------------------------------
# 8. Execution Plan Summary & Confirmation
# ------------------------------------------------------------------------------
print_summary() {
  printf '\n%s================================================================%s\n' "${C_CYAN}" "${C_RESET}"
  if [[ "${ACTION}" == "install" ]]; then
    msgln "  ${C_BOLD}执行摘要 — 安装 / 更新${C_RESET}" "  ${C_BOLD}Execution Summary — Install / Update${C_RESET}"
  else
    msgln "  ${C_BOLD}执行摘要 — 选择性卸载 / 回滚${C_RESET}" "  ${C_BOLD}Execution Summary — Selective Uninstall / Rollback${C_RESET}"
  fi
  printf '%s================================================================%s\n' "${C_CYAN}" "${C_RESET}"
  printf '  %-20s %s (UID %s, HOME %s)\n' "$(msg "目标用户" "Target user")" "${TARGET_USER}" "${TARGET_UID}" "${TARGET_HOME}"

  if [[ "${ACTION}" == "install" ]]; then
    printf '  %-20s %s\n' "$(msg "目标桌面环境" "Target desktop")" "$(desktop_label)"
    printf '  %-20s %s\n' "$(msg "Aero7 主题与资产" "Aero7 themes/assets")" "$([[ "${WITH_THEME}" -eq 1 ]] && msg "安装" "Install" || msg "跳过" "Skip")"
    if [[ "${WITH_APPS}" -eq 1 ]]; then
      printf '  %-20s %s (%s)\n' "$(msg "10 大原生 GTK4 应用" "10 Native GTK4 apps")" "$(msg "安装" "Install")" \
        "$([[ "${WITH_DEFAULT_MIME}" -eq 1 ]] && msg "含默认 MIME 与任务栏固定" "with default MIMEs" || msg "不替换默认打开方式" "no MIME override")"
    else
      printf '  %-20s %s\n' "$(msg "10 大原生 GTK4 应用" "10 Native GTK4 apps")" "$(msg "跳过" "Skip")"
    fi
    printf '  %-20s %s\n' "$(msg "GDM 登录界面" "GDM LogonUI")" "$([[ "${WITH_GDM}" -eq 1 ]] && msg "启用 [sudo]" "Enable [sudo]" || msg "跳过" "Skip")"
    if [[ "${HAS_POTPLAYER}" -eq 1 ]]; then
      if [[ "${WITH_POTPLAYER}" -eq 1 ]]; then
        printf '  %-20s %s (venv=%s, default=%s)\n' "PotPlayer Linux" "$(msg "安装" "Install")" "${POTPLAYER_VENV}" "${POTPLAYER_DEFAULT}"
      else
        printf '  %-20s %s\n' "PotPlayer Linux" "$(msg "跳过" "Skip")"
      fi
    fi
    if [[ "${HAS_WGESTURES}" -eq 1 ]]; then
      if [[ "${WITH_WGESTURES}" -eq 1 ]]; then
        printf '  %-20s %s (gnome-ext=%s)\n' "WGestures Linux" "$(msg "安装 [sudo]" "Install [sudo]")" \
          "$([[ "$(effective_wgestures_no_gnome_ext)" -eq 1 ]] && echo "skip" || echo "yes")"
      else
        printf '  %-20s %s\n' "WGestures Linux" "$(msg "跳过" "Skip")"
      fi
    fi
    if [[ "${BUNDLE_MODE}" == "repo" && "$(needs_aero7_install_step)" -eq 1 ]]; then
      printf '  %-20s %s\n' "$(msg "构建策略" "Build mode")" "$(build_mode_label)"
    fi
    printf '  %-20s %s\n' "$(msg "提权需求" "Privilege")" "$([[ "$(needs_sudo_install)" -eq 1 ]] && msg "需要 sudo" "Requires sudo" || msg "纯用户态 (零 sudo)" "User-space only (no sudo)")"
  else
    local items=()
    [[ "${RM_GNOME_EXT}" -eq 1 ]] && items+=("gnome-ext")
    [[ "${RM_THEME}" -eq 1 ]] && items+=("theme")
    [[ "${RM_APPS}" -eq 1 ]] && items+=("apps")
    [[ "${RM_GDM}" -eq 1 ]] && items+=("gdm[sudo]")
    [[ "${RM_DWM}" -eq 1 ]] && items+=("aero7-dwm")
    [[ "${RM_POTPLAYER}" -eq 1 ]] && items+=("potplayer$([[ "${PURGE_POTPLAYER}" -eq 1 ]] && echo "+purge")")
    [[ "${RM_WGESTURES}" -eq 1 ]] && items+=("wgestures[sudo]$([[ "${PURGE_WGESTURES}" -eq 1 ]] && echo "+purge")")
    printf '  %-20s %s\n' "$(msg "待卸载模块" "Components")" "${items[*]}"
    printf '  %-20s %s\n' "$(msg "提权需求" "Privilege")" "$([[ "$(needs_sudo_uninstall)" -eq 1 ]] && msg "需要 sudo" "Requires sudo" || msg "纯用户态 (零 sudo)" "User-space only (no sudo)")"
  fi

  printf '\n  %s:\n    %s%s%s\n\n' \
    "$(msg "等价非交互命令" "Equivalent non-interactive command")" \
    "${C_CYAN}" "$(format_equivalent_cli)" "${C_RESET}"

  run_preflight_checks
  printf '%s================================================================%s\n' "${C_CYAN}" "${C_RESET}"
}

confirm_summary() {
  print_summary
  if [[ "${PREFLIGHT_ERRORS}" -gt 0 ]]; then
    msgln "${C_RED}存在 ${PREFLIGHT_ERRORS} 项前置依赖缺失，请先处理后重试。${C_RESET}" "${C_RED}${PREFLIGHT_ERRORS} pre-flight error(s) detected; please resolve them first.${C_RESET}"
    return 1
  fi
  if [[ "${ASSUME_YES}" -eq 1 || "${DRY_RUN}" -eq 1 ]]; then
    return 0
  fi
  printf '%s [y/N]: ' "$(msg "确认开始执行？" "Proceed with execution?")"
  local ans=""
  IFS= read -r ans || return 1
  [[ "${ans,,}" == "y" || "${ans,,}" == "yes" ]]
}

# ------------------------------------------------------------------------------
# 9. Concrete Step Execution (Install & Uninstall)
# ------------------------------------------------------------------------------
exec_or_dry() {
  local runner="$1"
  shift
  local pretty="" a
  for a in "$@"; do
    pretty+="${pretty:+ }$(shell_quote "${a}")"
  done
  if [[ "${DRY_RUN}" -eq 1 ]]; then
    printf '[DRY-RUN][%s] %s\n' "${runner}" "${pretty}"
    return 0
  fi
  printf '%s>>> [%s]%s %s\n' "${C_BLUE}" "${runner}" "${C_RESET}" "${pretty}"
  case "${runner}" in
    user) run_as_target_user "$@" ;;
    root) run_as_root "$@" ;;
    *)    "$@" ;;
  esac
}

execute_install() {
  local need_aero7 need_gext need_dwm need_su
  need_aero7="$(needs_aero7_install_step)"
  need_gext="$(effective_with_gnome_ext)"
  need_dwm="$(effective_with_dwm)"
  need_su="$(needs_sudo_install)"

  if [[ "${DRY_RUN}" -eq 0 && "${need_su}" -eq 1 && "$(id -u)" -ne 0 ]]; then
    msgln "[Aero7-Setup] 正在验证 sudo 提权凭据..." "[Aero7-Setup] Validating sudo credentials for system-level steps..."
    sudo -v
  fi

  # Step 1: Build dist/ when running from source repository
  if [[ "${need_aero7}" -eq 1 && "${BUNDLE_MODE}" == "repo" && "${BUILD_MODE}" != "skip" ]]; then
    local build_args=(python3 "${BUILD_PY}")
    if [[ "${BUILD_MODE}" == "clean-room" ]]; then
      build_args+=(--no-byoa --no-local-cursors)
    fi
    exec_or_dry user "${build_args[@]}"
  fi

  # Step 2: Install PotPlayer for Linux (always user-space; run before Aero7 MIME link if both selected)
  if [[ "${WITH_POTPLAYER}" -eq 1 ]]; then
    local pp_args=(bash "${POTPLAYER_DIR}/install.sh")
    [[ "${POTPLAYER_VENV}" -eq 1 ]] && pp_args+=(--venv)
    [[ "${POTPLAYER_DEFAULT}" -eq 1 ]] && pp_args+=(--set-default)
    exec_or_dry user "${pp_args[@]}"
  fi

  # Step 3: Install Aero7 core modules / GNOME extension / GDM / aero7-dwm
  if [[ "${need_aero7}" -eq 1 ]]; then
    local target_install_sh="${AERO7_INSTALL_SH}"
    if [[ -f "${DIST_DIR}/install.sh" ]]; then
      target_install_sh="${DIST_DIR}/install.sh"
    fi
    local inst_args=(bash "${target_install_sh}" --user "${TARGET_USER}")
    if [[ "${WITH_THEME}" -eq 1 ]]; then inst_args+=(--with-theme); else inst_args+=(--no-theme); fi
    if [[ "${need_gext}" -eq 1 ]]; then inst_args+=(--with-gnome-ext); else inst_args+=(--no-gnome-ext); fi
    if [[ "${WITH_APPS}" -eq 1 ]]; then
      inst_args+=(--with-apps)
      [[ "${WITH_DEFAULT_MIME}" -eq 1 ]] && inst_args+=(--with-default-mime) || inst_args+=(--no-default-mime)
    else
      inst_args+=(--no-apps)
    fi
    [[ "${WITH_GDM}" -eq 1 ]] && inst_args+=(--with-gdm)
    if [[ "${WITH_POTPLAYER}" -eq 1 && "${POTPLAYER_DEFAULT}" -eq 1 ]]; then
      inst_args+=(--with-potplayer-mime)
    fi
    if [[ "${need_dwm}" -eq 1 ]]; then
      inst_args+=(--with-aero7-dwm --aero7-dwm-src "${AERO7_DWM_SRC}" --aero7-dwm-prefix "${AERO7_DWM_PREFIX}" --aero7-dwm-sysdir "${AERO7_DWM_SYSDIR}")
    fi

    local aero7_runner="user"
    if [[ "${WITH_GDM}" -eq 1 ]] || { [[ "${need_dwm}" -eq 1 ]] && is_system_dwm_paths; }; then
      aero7_runner="root"
    fi
    exec_or_dry "${aero7_runner}" "${inst_args[@]}"
  fi

  # Step 4: Install WGestures for Linux (Mode A least-privilege system + user daemon)
  if [[ "${WITH_WGESTURES}" -eq 1 ]]; then
    local wg_args=(bash "${WGESTURES_DIR}/install.sh" --prefix "${WGESTURES_PREFIX}" --user "${TARGET_USER}")
    if [[ "$(effective_wgestures_no_gnome_ext)" -eq 1 ]]; then
      wg_args+=(--no-gnome-ext)
    fi
    exec_or_dry root "${wg_args[@]}"
  fi

  if [[ "${DRY_RUN}" -eq 0 ]]; then
    printf '\n%s%s%s\n' "${C_GREEN}" "$(msg "[Aero7-Setup] 安装完成！" "[Aero7-Setup] Installation complete!")" "${C_RESET}"
    if [[ "${need_gext}" -eq 1 || "${need_dwm}" -eq 1 || "${WITH_GDM}" -eq 1 ]]; then
      msgln "  提示: 请注销并重新登录以加载新的桌面会话/扩展（在 GDM 登录页齿轮菜单可切换 GNOME / Aero7 DWM）。" \
            "  Tip: Log out and log back in to activate the desktop session/extension (switch GNOME / Aero7 DWM at the GDM gear menu)."
    fi
  fi
}

execute_uninstall() {
  local need_su
  need_su="$(needs_sudo_uninstall)"

  if [[ "${DRY_RUN}" -eq 0 && "${need_su}" -eq 1 && "$(id -u)" -ne 0 ]]; then
    msgln "[Aero7-Setup] 正在验证 sudo 提权凭据..." "[Aero7-Setup] Validating sudo credentials for system-level rollback..."
    sudo -v
  fi

  # Step 1: Roll back selected Aero7 suite / GDM / aero7-dwm components (and restore PotPlayer video MIMEs if removing PotPlayer)
  if [[ "${RM_GNOME_EXT}" -eq 1 || "${RM_THEME}" -eq 1 || "${RM_APPS}" -eq 1 || "${RM_GDM}" -eq 1 || "${RM_DWM}" -eq 1 || "${RM_POTPLAYER}" -eq 1 ]]; then
    local target_uninst_sh="${AERO7_UNINSTALL_SH}"
    if [[ -f "${DIST_DIR}/uninstall.sh" ]]; then
      target_uninst_sh="${DIST_DIR}/uninstall.sh"
    fi
    local uninst_args=(bash "${target_uninst_sh}" --user "${TARGET_USER}" --selective)
    [[ "${RM_THEME}" -eq 1 ]] && uninst_args+=(--remove-theme)
    [[ "${RM_GNOME_EXT}" -eq 1 ]] && uninst_args+=(--remove-gnome-ext)
    [[ "${RM_APPS}" -eq 1 ]] && uninst_args+=(--remove-apps)
    if [[ "${RM_GDM}" -eq 1 ]]; then
      uninst_args+=(--restore-gdm)
      [[ "${FORCE_GDM}" -eq 1 ]] && uninst_args+=(--force)
    fi
    if [[ "${RM_DWM}" -eq 1 ]]; then
      uninst_args+=(--remove-aero7-dwm --aero7-dwm-prefix "${AERO7_DWM_PREFIX}" --aero7-dwm-sysdir "${AERO7_DWM_SYSDIR}")
    fi
    if [[ "${RM_POTPLAYER}" -eq 1 ]]; then
      uninst_args+=(--restore-potplayer-mime)
    fi

    local aero7_runner="user"
    if [[ "${RM_GDM}" -eq 1 ]] || { [[ "${RM_DWM}" -eq 1 ]] && is_system_dwm_paths; }; then
      aero7_runner="root"
    fi
    exec_or_dry "${aero7_runner}" "${uninst_args[@]}"
  fi

  # Step 2: Uninstall PotPlayer for Linux
  if [[ "${RM_POTPLAYER}" -eq 1 ]]; then
    local pp_uninst=(bash "${POTPLAYER_DIR}/uninstall.sh")
    [[ "${PURGE_POTPLAYER}" -eq 1 ]] && pp_uninst+=(--purge-config)
    exec_or_dry user "${pp_uninst[@]}"
  fi

  # Step 3: Uninstall WGestures for Linux
  if [[ "${RM_WGESTURES}" -eq 1 ]]; then
    local wg_uninst=(bash "${WGESTURES_DIR}/uninstall.sh" --prefix "${WGESTURES_PREFIX}" --user "${TARGET_USER}")
    [[ "${PURGE_WGESTURES}" -eq 1 ]] && wg_uninst+=(--purge)
    exec_or_dry root "${wg_uninst[@]}"
  fi

  if [[ "${DRY_RUN}" -eq 0 ]]; then
    printf '\n%s%s%s\n' "${C_GREEN}" "$(msg "[Aero7-Setup] 卸载/回滚完成！" "[Aero7-Setup] Uninstall/rollback complete!")" "${C_RESET}"
  fi
}

# ------------------------------------------------------------------------------
# 10. Entrypoint Dispatch
# ------------------------------------------------------------------------------
if [[ "${ACTION}" == "status" ]]; then
  print_status
  exit 0
fi

if [[ "${INTERACTIVE}" -eq 1 ]]; then
  interactive_loop
else
  validate_selections
  if ! confirm_summary; then
    if [[ "${PREFLIGHT_ERRORS}" -gt 0 ]]; then
      exit 1
    fi
    msgln "已取消操作。" "Operation cancelled."
    exit 0
  fi
fi

if [[ "${ACTION}" == "install" ]]; then
  execute_install
else
  execute_uninstall
fi
