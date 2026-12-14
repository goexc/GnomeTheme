#!/usr/bin/env bash
set -euo pipefail

# Aero7 Glass Suite — Cross-Distro Clean-Room RPM & Fedora COPR SRPM Builder
#
# Supports AlmaLinux 10, Rocky Linux 10, CentOS Stream 10, and Fedora 41-43.
# Always invokes `packaging/build_release.py` first to generate a 100% open-source
# clean-room tarball (zero local-assets/, zero proprietary Windows binaries),
# then runs `rpmbuild -bs` (--srpm for COPR) or `rpmbuild -ba` (--rpm local build).

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
REPO_ROOT="$(cd "${SCRIPT_DIR}/.." && pwd)"
SPEC_SRC="${SCRIPT_DIR}/aero7-glass-suite.spec"
BUILD_RELEASE_PY="${SCRIPT_DIR}/build_release.py"

MODE="rpm"
VERSION="1.8.0"
RELEASE="1"
DIST_TAG=""
TOPDIR="${REPO_ROOT}/build/rpmbuild"
OUT_DIR="${REPO_ROOT}/build/rpm"

usage() {
  cat <<'USAGE'
Usage: packaging/build_rpm.sh [--srpm | --rpm] [OPTIONS]

Build a 100% clean-room Aero7 Glass Suite SRPM (for Fedora COPR) or local noarch RPM.

Modes:
  --srpm              Build source RPM only (rpmbuild -bs) for Fedora COPR upload
  --rpm               Build both binary noarch RPM and SRPM locally (rpmbuild -ba) [default]

Options:
  --version <ver>     Semantic version for tarball & RPM spec (default: 1.8.0)
  --release <rel>     RPM Release number without dist tag (default: 1)
  --dist <tag>        Optional RPM %{dist} override (e.g. .el10, .fc41, .fc42, .fc43)
  --topdir <dir>      Isolated rpmbuild _topdir (default: <repo>/build/rpmbuild)
  --out <dir>         Output directory for final .rpm/.src.rpm artifacts (default: <repo>/build/rpm)
  -h, --help          Show this help message and exit

Environment:
  SOURCE_DATE_EPOCH   Optional Unix timestamp forwarded to build_release.py for
                      byte-deterministic source archive generation.

Examples:
  # Generate clean-room SRPM ready for Fedora COPR (EL10 + Fedora 41-43 chroots):
  bash packaging/build_rpm.sh --srpm --version 1.8.0

  # Build local noarch RPM + SRPM on AlmaLinux 10 / Rocky 10 / CentOS Stream 10 / Fedora:
  bash packaging/build_rpm.sh --rpm --version 1.8.0
USAGE
}

while [[ $# -gt 0 ]]; do
  case "$1" in
    --srpm)
      MODE="srpm"
      shift
      ;;
    --rpm)
      MODE="rpm"
      shift
      ;;
    --version)
      if [[ $# -lt 2 || -z "${2:-}" ]]; then
        echo "[ERROR] --version requires a value (e.g. 1.8.0)" >&2
        exit 1
      fi
      VERSION="$2"
      shift 2
      ;;
    --release)
      if [[ $# -lt 2 || -z "${2:-}" ]]; then
        echo "[ERROR] --release requires a value (e.g. 1)" >&2
        exit 1
      fi
      RELEASE="$2"
      shift 2
      ;;
    --dist)
      if [[ $# -lt 2 || -z "${2:-}" ]]; then
        echo "[ERROR] --dist requires a value (e.g. .el10 or .fc42)" >&2
        exit 1
      fi
      DIST_TAG="$2"
      shift 2
      ;;
    --topdir)
      if [[ $# -lt 2 || -z "${2:-}" ]]; then
        echo "[ERROR] --topdir requires a directory path" >&2
        exit 1
      fi
      TOPDIR="$2"
      shift 2
      ;;
    --out)
      if [[ $# -lt 2 || -z "${2:-}" ]]; then
        echo "[ERROR] --out requires a directory path" >&2
        exit 1
      fi
      OUT_DIR="$2"
      shift 2
      ;;
    -h|--help)
      usage
      exit 0
      ;;
    *)
      echo "[ERROR] Unknown option: $1" >&2
      usage >&2
      exit 1
      ;;
  esac
done

if [[ ! -f "${BUILD_RELEASE_PY}" ]]; then
  echo "[ERROR] Missing clean-room packager: ${BUILD_RELEASE_PY}" >&2
  exit 1
fi

if [[ ! -f "${SPEC_SRC}" ]]; then
  echo "[ERROR] Missing RPM spec: ${SPEC_SRC}" >&2
  exit 1
fi

if command -v python3 >/dev/null 2>&1; then
  PYTHON_BIN="python3"
elif command -v python >/dev/null 2>&1; then
  PYTHON_BIN="python"
else
  echo "[ERROR] python3 is required to run packaging/build_release.py" >&2
  exit 1
fi

if ! command -v rpmbuild >/dev/null 2>&1; then
  echo "[ERROR] rpmbuild not found. Install it first:" >&2
  echo "  sudo dnf install -y rpm-build rpmdevtools glib2" >&2
  exit 1
fi

echo "[Aero7-RPM] Mode=${MODE}, Version=${VERSION}, Release=${RELEASE}"
if [[ -n "${SOURCE_DATE_EPOCH:-}" ]]; then
  echo "[Aero7-RPM] Reproducible build SOURCE_DATE_EPOCH=${SOURCE_DATE_EPOCH}"
fi
echo "[Aero7-RPM] Preparing isolated rpmbuild tree at ${TOPDIR}..."
mkdir -p "${TOPDIR}"/{BUILD,BUILDROOT,RPMS,SOURCES,SPECS,SRPMS} "${OUT_DIR}"

echo "[Aero7-RPM] Step 1/2: Generating 100% clean-room source tarball via packaging/build_release.py..."
"${PYTHON_BIN}" "${BUILD_RELEASE_PY}" --version "${VERSION}" --out "${TOPDIR}/SOURCES"

TARBALL="${TOPDIR}/SOURCES/aero7-glass-suite-${VERSION}-almalinux10.tar.gz"
if [[ ! -f "${TARBALL}" ]]; then
  echo "[ERROR] Expected clean-room tarball not found: ${TARBALL}" >&2
  exit 1
fi

SPEC_COPY="${TOPDIR}/SPECS/aero7-glass-suite.spec"
cp -f "${SPEC_SRC}" "${SPEC_COPY}"

RPMBUILD_ARGS=(
  --define "_topdir ${TOPDIR}"
  --define "aero7_version ${VERSION}"
  --define "aero7_release ${RELEASE}"
)
if [[ -n "${DIST_TAG}" ]]; then
  RPMBUILD_ARGS+=(--define "dist ${DIST_TAG}")
fi

if [[ "${MODE}" == "srpm" ]]; then
  echo "[Aero7-RPM] Step 2/2: Building clean-room SRPM (rpmbuild -bs)..."
  rpmbuild -bs "${RPMBUILD_ARGS[@]}" "${SPEC_COPY}"
else
  echo "[Aero7-RPM] Step 2/2: Building clean-room noarch RPM + SRPM (rpmbuild -ba)..."
  rpmbuild -ba "${RPMBUILD_ARGS[@]}" "${SPEC_COPY}"
fi

# Collect produced RPM/SRPM artifacts into OUT_DIR
COLLECTED=()
while IFS= read -r -d '' pkg; do
  dest="${OUT_DIR}/$(basename "${pkg}")"
  cp -f "${pkg}" "${dest}"
  COLLECTED+=("${dest}")
done < <(find "${TOPDIR}/SRPMS" "${TOPDIR}/RPMS" -type f -name "aero7-glass-suite-${VERSION}-${RELEASE}*.rpm" -print0 2>/dev/null)

if [[ ${#COLLECTED[@]} -eq 0 ]]; then
  echo "[ERROR] No RPM/SRPM output matching aero7-glass-suite-${VERSION}-${RELEASE}*.rpm found under ${TOPDIR}" >&2
  exit 1
fi

echo "[Aero7-RPM] Build complete! Artifacts copied to ${OUT_DIR}:"
for artifact in "${COLLECTED[@]}"; do
  echo "  - ${artifact}"
done

if command -v sha256sum >/dev/null 2>&1; then
  (
    cd "${OUT_DIR}"
    sha256sum aero7-glass-suite-"${VERSION}"-"${RELEASE}"*.rpm > SHA256SUMS.rpm
  )
  echo "[Aero7-RPM] Checksums written to ${OUT_DIR}/SHA256SUMS.rpm"
fi

if [[ "${MODE}" == "srpm" ]]; then
  SRPM_FILE="$(find "${OUT_DIR}" -maxdepth 1 -type f -name "aero7-glass-suite-${VERSION}-${RELEASE}*.src.rpm" | head -n 1 || true)"
  if [[ -n "${SRPM_FILE}" ]]; then
    echo ""
    echo "[Aero7-RPM] Next step (Fedora COPR submission):"
    echo "  copr-cli build <owner>/aero7-glass-suite \"${SRPM_FILE}\""
  fi
fi
