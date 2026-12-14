#!/usr/bin/env bash
# Build AlmaLinux 10 (EL10) SRPM and binary RPM for WGestures for Linux.
set -euo pipefail

PKG_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
ROOT_DIR="$(cd "${PKG_DIR}/.." && pwd)"
SPEC_FILE="${PKG_DIR}/wgestures-linux.spec"
TOPDIR="${PKG_DIR}/rpmbuild"

BUILD_FLAG="-ba"
EXTRA_ARGS=()

usage() {
    cat <<'EOF'
Usage: ./packaging/build_rpm.sh [OPTIONS]

Build SRPM and binary RPM packages in packaging/rpmbuild/ on AlmaLinux 10.

Options:
  --srpm-only    Build only the source RPM (rpmbuild -bs)
  --no-check     Skip %check tests (passes --nocheck to rpmbuild)
  --topdir DIR   Override rpmbuild _topdir (default: packaging/rpmbuild)
  -h, --help     Show this help message
EOF
}

while [[ $# -gt 0 ]]; do
    case "$1" in
        --srpm-only)
            BUILD_FLAG="-bs"
            shift
            ;;
        --no-check)
            EXTRA_ARGS+=(--nocheck)
            shift
            ;;
        --topdir)
            [[ $# -ge 2 ]] || { echo "--topdir requires a path" >&2; exit 1; }
            TOPDIR="$2"
            shift 2
            ;;
        -h|--help)
            usage
            exit 0
            ;;
        *)
            echo "Unknown option: $1" >&2
            exit 1
            ;;
    esac
done

command -v rpmbuild >/dev/null 2>&1 || {
    echo "ERROR: rpmbuild not found. Install rpm-build (e.g. dnf install rpm-build)." >&2
    exit 1
}

NAME="$(awk '/^Name:/ {print $2; exit}' "${SPEC_FILE}")"
VERSION="$(awk '/^Version:/ {print $2; exit}' "${SPEC_FILE}")"
TARBALL="${NAME}-${VERSION}.tar.gz"

mkdir -p "${TOPDIR}"/{BUILD,BUILDROOT,RPMS,SOURCES,SPECS,SRPMS}
cp -f "${SPEC_FILE}" "${TOPDIR}/SPECS/${NAME}.spec"

STAGE_DIR="$(mktemp -d)"
trap 'rm -rf "${STAGE_DIR}"' EXIT

mkdir -p "${STAGE_DIR}/${NAME}-${VERSION}"
tar -C "${ROOT_DIR}" \
    --exclude='.git' \
    --exclude='__pycache__' \
    --exclude='*.pyc' \
    --exclude='inputd/build' \
    --exclude='packaging/rpmbuild' \
    -cf - . | tar -C "${STAGE_DIR}/${NAME}-${VERSION}" -xf -

tar -C "${STAGE_DIR}" -czf "${TOPDIR}/SOURCES/${TARBALL}" "${NAME}-${VERSION}"

echo "[build_rpm] Source tarball: ${TOPDIR}/SOURCES/${TARBALL}"
rpmbuild "${BUILD_FLAG}" \
    --define "_topdir ${TOPDIR}" \
    "${EXTRA_ARGS[@]}" \
    "${TOPDIR}/SPECS/${NAME}.spec"

echo "[build_rpm] Artifacts:"
find "${TOPDIR}/SRPMS" "${TOPDIR}/RPMS" -type f -name '*.rpm' -print | sort
