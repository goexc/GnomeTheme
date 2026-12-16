#!/usr/bin/env python3
"""
M-DWM-4 (Milestone GA — aero7-dwm v1.0.0) Release, Packaging, CI & Sandbox
Contract Verification Suite.

Pure Python standard library `unittest` (Python 3.10+ & 3.12+ compatible, zero
third-party pip dependencies, runs cleanly on both Windows and Linux).
"""

from __future__ import annotations

import os
import re
import shutil
import stat
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]
DWM_ROOT = REPO_ROOT / "aero7-dwm"
PACKAGING_DIR = REPO_ROOT / "packaging"
DWM_RPM_SPEC = PACKAGING_DIR / "aero7-dwm.spec"
PACKAGING_README = PACKAGING_DIR / "README.md"
CI_WORKFLOW = REPO_ROOT / ".github" / "workflows" / "ci.yml"
INSTALL_SH = REPO_ROOT / "src" / "scripts" / "install.sh"
UNINSTALL_SH = REPO_ROOT / "src" / "scripts" / "uninstall.sh"
BUILD_PY = REPO_ROOT / "src" / "scripts" / "build.py"


def _extract_rpm_section(spec_text: str, section_name: str) -> str:
    """Return the body of an RPM spec section (e.g. '%files' or '%install')."""
    lines = spec_text.splitlines()
    collecting = False
    out: list[str] = []
    section_headers = {
        "%description",
        "%prep",
        "%build",
        "%check",
        "%install",
        "%pre",
        "%post",
        "%preun",
        "%postun",
        "%files",
        "%changelog",
    }
    for ln in lines:
        stripped = ln.strip()
        if stripped in section_headers or any(stripped.startswith(h + " ") for h in section_headers):
            if collecting:
                break
            if stripped == section_name or stripped.startswith(section_name + " "):
                collecting = True
                continue
        if collecting:
            out.append(ln)
    return "\n".join(out)


def _extract_yaml_job(ci_text: str, job_name: str) -> str:
    """Extract a top-level job block under `jobs:` in a GitHub Actions workflow."""
    lines = ci_text.splitlines()
    target_header = f"  {job_name}:"
    collecting = False
    out: list[str] = []
    for ln in lines:
        if collecting:
            if re.match(r"^  [A-Za-z0-9_-]+:\s*$", ln):
                break
            out.append(ln)
        elif ln == target_header:
            collecting = True
            out.append(ln)
    return "\n".join(out)


def _parse_workspace_version(cargo_toml_text: str) -> str:
    """Parse `[workspace.package]` version string without requiring Python 3.11+ tomllib."""
    in_ws_pkg = False
    for raw_ln in cargo_toml_text.splitlines():
        ln = raw_ln.strip()
        if not ln or ln.startswith("#"):
            continue
        if ln.startswith("[") and ln.endswith("]"):
            in_ws_pkg = ln == "[workspace.package]"
            continue
        if in_ws_pkg:
            m = re.match(r'^version\s*=\s*"([^"]+)"', ln)
            if m:
                return m.group(1)
    raise AssertionError("Could not find `[workspace.package]` version in aero7-dwm/Cargo.toml")


def _parse_lockfile_package_versions(cargo_lock_text: str) -> dict[str, list[str]]:
    """Parse `[[package]]` name -> list of versions from Cargo.lock."""
    versions: dict[str, list[str]] = {}
    cur_name: str | None = None
    cur_ver: str | None = None

    def flush() -> None:
        if cur_name and cur_ver:
            versions.setdefault(cur_name, []).append(cur_ver)

    for raw_ln in cargo_lock_text.splitlines():
        ln = raw_ln.strip()
        if ln == "[[package]]":
            flush()
            cur_name = None
            cur_ver = None
            continue
        m_name = re.match(r'^name\s*=\s*"([^"]+)"', ln)
        if m_name:
            cur_name = m_name.group(1)
            continue
        m_ver = re.match(r'^version\s*=\s*"([^"]+)"', ln)
        if m_ver:
            cur_ver = m_ver.group(1)
    flush()
    return versions


class TestMDwm4GaReleaseContracts(unittest.TestCase):
    """Validates M-DWM-4 GA RPM spec, CI job, README docs, workspace parity, and installer symmetry."""

    def _assert_unix_lf_no_bom(self, path: Path) -> str:
        self.assertTrue(path.is_file(), f"Missing required file: {path}")
        raw = path.read_bytes()
        self.assertFalse(raw.startswith(b"\xef\xbb\xbf"), f"UTF-8 BOM detected in {path}")
        self.assertNotIn(b"\r\n", raw, f"CRLF line endings detected in {path}")
        return raw.decode("utf-8")

    def test_aero7_dwm_rpm_spec_structure_and_fhs_paths(self) -> None:
        spec = self._assert_unix_lf_no_bom(DWM_RPM_SPEC)

        # Core headers, macros & clean-room metadata
        self.assertRegex(spec, r"dwm_version\s+1\.0\.0")
        self.assertRegex(spec, r"dwm_release\s+1")
        self.assertRegex(spec, r"(?m)^Name:\s+aero7-dwm\s*$")
        self.assertRegex(spec, r"(?m)^Version:\s+%\{dwm_version\}\s*$")
        self.assertRegex(spec, r"(?m)^Release:\s+%\{dwm_release\}%\{\?dist\}\s*$")
        self.assertRegex(spec, r"(?m)^License:\s+GPL-3\.0-or-later\s*$")
        self.assertRegex(spec, r"(?m)^URL:\s+https://github\.com/goexc/GnomeTheme\s*$")
        self.assertRegex(spec, r"(?m)^Source0:\s+%\{name\}-%\{version\}\.tar\.gz\s*$")

        # Must be architecture-specific binary RPM (never noarch)
        self.assertNotRegex(spec, r"(?mi)^BuildArch:\s+noarch\b", "aero7-dwm is a native Rust binary RPM, not noarch")

        # Required sections
        for section in ("%description", "%prep", "%build", "%check", "%install", "%files", "%changelog"):
            self.assertIn(section, spec, f"aero7-dwm.spec missing required section `{section}`")

        # Key BuildRequires / Requires / Recommends
        for dep in (
            "cargo",
            "rust >= 1.85",
            "gcc",
            "pkgconfig(wayland-server)",
            "pkgconfig(wayland-client)",
            "pkgconfig(wayland-protocols)",
            "pkgconfig(libudev)",
            "pkgconfig(libinput)",
            "pkgconfig(libseat)",
            "pkgconfig(gbm)",
            "pkgconfig(egl)",
            "pkgconfig(glesv2)",
            "pkgconfig(xkbcommon)",
            "pkgconfig(pixman-1)",
            "pkgconfig(libdrm)",
            "pam-devel",
            "python3 >= 3.12",
            "mesa-libEGL",
            "mesa-libGLES",
            "xorg-x11-server-Xwayland",
            "python3-gobject",
            "gtk4",
            "xdg-desktop-portal",
            "xdg-desktop-portal-gtk",
            "aero7-glass-suite",
        ):
            self.assertIn(dep, spec, f"aero7-dwm.spec missing required dependency `{dep}`")

        # %build & %check commands
        build_sec = _extract_rpm_section(spec, "%build")
        check_sec = _extract_rpm_section(spec, "%check")
        install_sec = _extract_rpm_section(spec, "%install")
        files_sec = _extract_rpm_section(spec, "%files")
        changelog_sec = _extract_rpm_section(spec, "%changelog")

        self.assertIn("cargo build --release --bins --locked", build_sec)
        self.assertIn(".cargo/config.toml", build_sec)
        self.assertIn("cargo test --workspace --locked", check_sec)
        self.assertIn("python3 -m unittest discover -s tests -v", check_sec)

        # %install must rewrite /usr/local/bin/ to FHS %{_bindir}/ cleanly
        self.assertIn("sed", install_sec)
        self.assertIn("/usr/local/bin/", install_sec)
        self.assertIn("%{_bindir}/", install_sec)
        self.assertNotIn("gnome-portals.conf", install_sec, "%install must never touch gnome-portals.conf")
        self.assertNotIn("gnome.portal", install_sec, "%install must never touch gnome.portal")

        # %files must own all 7 binaries/scripts + desktop session + 3 isolated portal files
        self.assertIn("%license LICENSE", files_sec)
        expected_files = (
            "%{_bindir}/aero7-dwm",
            "%{_bindir}/aero7-dwm-lock",
            "%{_bindir}/aero7-dwm-demo",
            "%{_bindir}/aero7-dwm-dbus-bridge",
            "%{_bindir}/xdg-desktop-portal-aero7",
            "%{_bindir}/aero7-dwm-soak",
            "%{_bindir}/aero7-dwm-session",
            "%{_datadir}/wayland-sessions/aero7-dwm.desktop",
            "%{_datadir}/xdg-desktop-portal/portals/aero7.portal",
            "%{_datadir}/xdg-desktop-portal/aero7dwm-portals.conf",
            "%{_datadir}/dbus-1/services/org.freedesktop.impl.portal.desktop.aero7.service",
        )
        for entry in expected_files:
            self.assertIn(entry, files_sec, f"aero7-dwm.spec %files missing `{entry}`")

        # Must NEVER own stock GNOME portal descriptors
        self.assertNotIn("gnome-portals.conf", files_sec, "aero7-dwm.spec must NEVER own gnome-portals.conf")
        self.assertNotIn("gnome.portal", files_sec, "aero7-dwm.spec must NEVER own gnome.portal")

        # Changelog entry for 1.0.0-1 GA
        self.assertIn("1.0.0-1", changelog_sec)

    def test_ci_workflow_has_aero7_dwm_job_and_preserves_existing_jobs(self) -> None:
        ci_text = self._assert_unix_lf_no_bom(CI_WORKFLOW)

        # All 3 pre-existing jobs must remain intact
        for job in ("aero7-suite", "potplayer-linux", "wgestures-linux", "aero7-dwm"):
            self.assertRegex(ci_text, rf"(?m)^  {re.escape(job)}:\s*$", f"Missing CI job `{job}` in ci.yml")

        dwm_job = _extract_yaml_job(ci_text, "aero7-dwm")
        self.assertTrue(dwm_job, "Failed to extract aero7-dwm job block from ci.yml")

        for required_snippet in (
            "Aero7 DWM Compositor (Rust + Python 3.12)",
            "actions/checkout@v4",
            "actions/setup-python@v5",
            "dtolnay/rust-toolchain@stable",
            "libwayland-dev",
            "libdrm-dev",
            "libpam0g-dev",
            "dwm_preflight.py",
            "bash -n aero7-dwm/packaging/aero7-dwm-session aero7-dwm/scripts/soak_test.sh",
            "cargo test --workspace --manifest-path aero7-dwm/Cargo.toml --locked",
            "cargo check --workspace --bins --manifest-path aero7-dwm/Cargo.toml --locked",
            "python -m unittest discover -s aero7-dwm/tests -v",
            "--with-aero7-dwm",
            "--remove-aero7-dwm",
            "--aero7-dwm-prefix",
            "--aero7-dwm-sysdir",
            "gnome-portals.conf",
        ):
            self.assertIn(required_snippet, dwm_job, f"ci.yml aero7-dwm job missing `{required_snippet}`")

    def test_install_uninstall_with_aero7_dwm_flags_and_symmetry(self) -> None:
        inst_txt = self._assert_unix_lf_no_bom(INSTALL_SH)
        uninst_txt = self._assert_unix_lf_no_bom(UNINSTALL_SH)

        # CLI flag support
        for flag in ("--with-aero7-dwm", "--aero7-dwm-src", "--aero7-dwm-prefix", "--aero7-dwm-sysdir"):
            self.assertIn(flag, inst_txt, f"install.sh missing required flag `{flag}`")
        for flag in ("--remove-aero7-dwm", "--aero7-dwm-prefix", "--aero7-dwm-sysdir"):
            self.assertIn(flag, uninst_txt, f"uninstall.sh missing required flag `{flag}`")

        # All 11 symmetric artifact paths must be managed by both install.sh and uninstall.sh
        symmetric_paths = (
            "aero7-dwm",
            "aero7-dwm-lock",
            "aero7-dwm-demo",
            "aero7-dwm-dbus-bridge",
            "xdg-desktop-portal-aero7",
            "aero7-dwm-soak",
            "aero7-dwm-session",
            "share/wayland-sessions/aero7-dwm.desktop",
            "share/xdg-desktop-portal/portals/aero7.portal",
            "share/xdg-desktop-portal/aero7dwm-portals.conf",
            "share/dbus-1/services/org.freedesktop.impl.portal.desktop.aero7.service",
        )
        for rel in symmetric_paths:
            self.assertIn(rel, inst_txt, f"install.sh missing aero7-dwm artifact `{rel}`")
            self.assertIn(rel, uninst_txt, f"uninstall.sh missing symmetric removal for `{rel}`")

        # Coexistence redline: neither script may touch stock GNOME portal configuration
        for forbidden in ("gnome-portals.conf", "gnome.portal"):
            self.assertNotIn(forbidden, inst_txt, f"install.sh must NEVER modify `{forbidden}`")
            self.assertNotIn(forbidden, uninst_txt, f"uninstall.sh must NEVER modify `{forbidden}`")

    def test_install_uninstall_with_aero7_dwm_posix_sandbox(self) -> None:
        """Runs a real isolated non-root install.sh + uninstall.sh aero7-dwm sandbox on POSIX hosts."""
        if os.name != "posix" or shutil.which("bash") is None:
            self.skipTest("Live POSIX non-root aero7-dwm sandbox test runs on Linux/POSIX with bash")
        if hasattr(os, "geteuid") and os.geteuid() == 0:
            self.skipTest("POSIX non-root sandbox test refuses to run as root (UID 0)")

        import pwd

        cur_uid = os.geteuid()
        cur_gid = os.getegid()
        cur_user = pwd.getpwuid(cur_uid).pw_name

        with tempfile.TemporaryDirectory(prefix="m_dwm4_sandbox_") as td:
            root = Path(td)
            tmp_dist = root / "dist"
            tmp_home = root / "home"
            tmp_runtime = root / "runtime"
            tmp_dwm_src = root / "aero7-dwm"
            tmp_prefix = root / "prefix"
            tmp_sysdir = root / "sysdir"
            mock_bin = root / "mock_bin"
            for d in (tmp_home, tmp_runtime, tmp_dwm_src / "target" / "release", tmp_prefix, tmp_sysdir, mock_bin):
                d.mkdir(parents=True, exist_ok=True)

            # Copy aero7-dwm packaging + scripts and place lightweight executable mock Rust binaries
            shutil.copytree(DWM_ROOT / "packaging", tmp_dwm_src / "packaging")
            shutil.copytree(DWM_ROOT / "scripts", tmp_dwm_src / "scripts")
            for bin_name in ("aero7-dwm", "aero7-dwm-lock", "aero7-dwm-demo"):
                bp = tmp_dwm_src / "target" / "release" / bin_name
                bp.write_bytes(b"#!/usr/bin/env bash\nexit 0\n")
                bp.chmod(0o755)

            # Seed pre-existing stock gnome-portals.conf inside sandbox sysdir to prove zero mutation
            gnome_portals = tmp_sysdir / "share" / "xdg-desktop-portal" / "gnome-portals.conf"
            gnome_portals.parent.mkdir(parents=True, exist_ok=True)
            sentinel_portals = b"[preferred]\ndefault=gnome;gtk;\n"
            gnome_portals.write_bytes(sentinel_portals)

            def _write_stub(name: str, body: str) -> None:
                p = mock_bin / name
                p.write_bytes(("#!/usr/bin/env bash\n" + body).replace("\r\n", "\n").encode("utf-8"))
                p.chmod(0o755)

            _write_stub(
                "getent",
                (
                    f'if [[ "${{1:-}}" == "passwd" ]]; then\n'
                    f'  printf "%s:x:{cur_uid}:{cur_gid}::%s:/bin/bash\\n" "${{2:-{cur_user}}}" "{tmp_home}"\n'
                    f'  exit 0\n'
                    f'fi\n'
                    f'exit 0\n'
                ),
            )
            _write_stub(
                "gsettings",
                (
                    'if [[ "${1:-}" == "get" && "${2:-}" == "org.gnome.shell" && "${3:-}" == "enabled-extensions" ]]; then\n'
                    '  echo "@as []"\n'
                    'elif [[ "${1:-}" == "get" && "${2:-}" == "org.gnome.shell" && "${3:-}" == "favorite-apps" ]]; then\n'
                    '  echo "[\'org.gnome.Nautilus.desktop\']"\n'
                    'elif [[ "${1:-}" == "get" && "${2:-}" == "org.gnome.mutter" && "${3:-}" == "experimental-features" ]]; then\n'
                    '  echo "@as []"\n'
                    'elif [[ "${1:-}" == "get" ]]; then\n'
                    '  echo "\'\'"\n'
                    'fi\n'
                    'exit 0\n'
                ),
            )
            for tool in ("gio", "xdg-mime", "gnome-extensions", "gtk-update-icon-cache", "fc-cache", "update-desktop-database"):
                _write_stub(tool, "exit 0\n")
            if shutil.which("glib-compile-schemas") is None:
                _write_stub("glib-compile-schemas", "exit 0\n")

            # Build isolated clean-room dist/
            build_proc = subprocess.run(
                [
                    sys.executable,
                    str(BUILD_PY),
                    "--no-byoa",
                    "--no-raster-wallpapers",
                    "--out",
                    str(tmp_dist),
                ],
                cwd=str(REPO_ROOT),
                capture_output=True,
                text=True,
                timeout=120,
            )
            self.assertEqual(
                build_proc.returncode,
                0,
                f"build.py failed:\nSTDOUT:\n{build_proc.stdout}\nSTDERR:\n{build_proc.stderr}",
            )

            env = os.environ.copy()
            env.pop("SUDO_USER", None)
            env["USER"] = cur_user
            env["HOME"] = str(tmp_home)
            env["XDG_CONFIG_HOME"] = str(tmp_home / ".config")
            env["XDG_DATA_HOME"] = str(tmp_home / ".local" / "share")
            env["XDG_CACHE_HOME"] = str(tmp_home / ".cache")
            env["XDG_RUNTIME_DIR"] = str(tmp_runtime)
            env["DBUS_SESSION_BUS_ADDRESS"] = ""
            env["PATH"] = f"{mock_bin}:{env.get('PATH', '/usr/bin:/bin')}"

            # 1. Install with --with-aero7-dwm into sandbox prefix & sysdir
            inst_proc = subprocess.run(
                [
                    "bash",
                    str(tmp_dist / "install.sh"),
                    "--user",
                    cur_user,
                    "--with-aero7-dwm",
                    "--aero7-dwm-src",
                    str(tmp_dwm_src),
                    "--aero7-dwm-prefix",
                    str(tmp_prefix),
                    "--aero7-dwm-sysdir",
                    str(tmp_sysdir),
                ],
                cwd=str(tmp_dist),
                env=env,
                capture_output=True,
                text=True,
                timeout=120,
            )
            self.assertEqual(
                inst_proc.returncode,
                0,
                f"install.sh --with-aero7-dwm failed:\nSTDOUT:\n{inst_proc.stdout}\nSTDERR:\n{inst_proc.stderr}",
            )

            bin_artifacts = (
                tmp_prefix / "bin" / "aero7-dwm",
                tmp_prefix / "bin" / "aero7-dwm-lock",
                tmp_prefix / "bin" / "aero7-dwm-demo",
                tmp_prefix / "bin" / "aero7-dwm-dbus-bridge",
                tmp_prefix / "bin" / "xdg-desktop-portal-aero7",
                tmp_prefix / "bin" / "aero7-dwm-soak",
                tmp_prefix / "bin" / "aero7-dwm-session",
            )
            sys_artifacts = (
                tmp_sysdir / "share" / "wayland-sessions" / "aero7-dwm.desktop",
                tmp_sysdir / "share" / "xdg-desktop-portal" / "portals" / "aero7.portal",
                tmp_sysdir / "share" / "xdg-desktop-portal" / "aero7dwm-portals.conf",
                tmp_sysdir / "share" / "dbus-1" / "services" / "org.freedesktop.impl.portal.desktop.aero7.service",
            )
            all_artifacts = bin_artifacts + sys_artifacts
            self.assertEqual(len(all_artifacts), 11)

            for p in bin_artifacts:
                self.assertTrue(p.is_file(), f"Missing installed aero7-dwm binary/script: {p}")
                self.assertTrue(bool(p.stat().st_mode & stat.S_IXUSR), f"Not executable: {p}")
            for p in sys_artifacts:
                self.assertTrue(p.is_file(), f"Missing installed aero7-dwm system descriptor: {p}")

            # Verify rewritten Exec paths match sandbox prefix
            desktop_txt = (tmp_sysdir / "share" / "wayland-sessions" / "aero7-dwm.desktop").read_text(encoding="utf-8")
            self.assertIn(f"Exec={tmp_prefix}/bin/aero7-dwm-session", desktop_txt)
            svc_txt = (
                tmp_sysdir / "share" / "dbus-1" / "services" / "org.freedesktop.impl.portal.desktop.aero7.service"
            ).read_text(encoding="utf-8")
            self.assertIn(f"Exec={tmp_prefix}/bin/xdg-desktop-portal-aero7", svc_txt)
            session_txt = (tmp_prefix / "bin" / "aero7-dwm-session").read_text(encoding="utf-8")
            self.assertIn(f"{tmp_prefix}/bin/aero7-dwm", session_txt)

            # Pre-existing gnome-portals.conf must remain byte-for-byte untouched
            self.assertEqual(gnome_portals.read_bytes(), sentinel_portals)

            # 2. Symmetric rollback with --remove-aero7-dwm
            uninst_proc = subprocess.run(
                [
                    "bash",
                    str(tmp_dist / "uninstall.sh"),
                    "--user",
                    cur_user,
                    "--remove-aero7-dwm",
                    "--aero7-dwm-prefix",
                    str(tmp_prefix),
                    "--aero7-dwm-sysdir",
                    str(tmp_sysdir),
                ],
                cwd=str(tmp_dist),
                env=env,
                capture_output=True,
                text=True,
                timeout=120,
            )
            self.assertEqual(
                uninst_proc.returncode,
                0,
                f"uninstall.sh --remove-aero7-dwm failed:\nSTDOUT:\n{uninst_proc.stdout}\nSTDERR:\n{uninst_proc.stderr}",
            )

            for p in all_artifacts:
                self.assertFalse(p.exists() or p.is_symlink(), f"Leftover aero7-dwm artifact after rollback: {p}")
            self.assertEqual(gnome_portals.read_bytes(), sentinel_portals)

    def test_dwm_workspace_version_and_portal_isolation(self) -> None:
        cargo_toml = self._assert_unix_lf_no_bom(DWM_ROOT / "Cargo.toml")
        cargo_lock = self._assert_unix_lf_no_bom(DWM_ROOT / "Cargo.lock")

        ws_ver = _parse_workspace_version(cargo_toml)
        m_sem = re.fullmatch(r"(\d+)\.(\d+)\.(\d+)(?:-[0-9A-Za-z.-]+)?", ws_ver)
        self.assertIsNotNone(m_sem, f"Workspace version is not valid SemVer: {ws_ver}")
        assert m_sem is not None
        ver_tuple = tuple(int(g) for g in m_sem.groups())
        self.assertGreaterEqual(ver_tuple, (0, 6, 0), f"Workspace version must be >= 0.6.0, got {ws_ver}")

        lock_versions = _parse_lockfile_package_versions(cargo_lock)
        for pkg in ("aero7-dwm", "aero7-dwm-protocol"):
            self.assertIn(pkg, lock_versions, f"Cargo.lock missing workspace crate `{pkg}`")
            self.assertEqual(
                lock_versions[pkg],
                [ws_ver],
                f"Cargo.lock version mismatch for `{pkg}`: expected [{ws_ver!r}], got {lock_versions[pkg]!r}",
            )

        # Verify isolated portal descriptors (UseIn=Aero7DWM, default=gtk, zero GNOME intrusion)
        portal_txt = self._assert_unix_lf_no_bom(DWM_ROOT / "packaging" / "aero7.portal")
        self.assertRegex(portal_txt, r"(?m)^DBusName=org\.freedesktop\.impl\.portal\.desktop\.aero7\s*$")
        self.assertRegex(portal_txt, r"(?m)^UseIn=Aero7DWM\s*$")
        self.assertNotIn("GNOME", portal_txt, "aero7.portal must strictly target Aero7DWM, never GNOME")

        portals_conf = self._assert_unix_lf_no_bom(DWM_ROOT / "packaging" / "aero7dwm-portals.conf")
        self.assertRegex(portals_conf, r"(?m)^default=gtk\s*$")
        for iface in ("Screenshot", "ScreenCast", "FileChooser", "Settings"):
            self.assertIn(f"org.freedesktop.impl.portal.{iface}=aero7", portals_conf)

        desktop_txt = self._assert_unix_lf_no_bom(DWM_ROOT / "packaging" / "aero7-dwm.desktop")
        self.assertRegex(desktop_txt, r"(?m)^DesktopNames=Aero7DWM\s*$")
        self.assertRegex(desktop_txt, r"(?m)^Exec=.*aero7-dwm-session\s*$")

        dbus_svc = self._assert_unix_lf_no_bom(
            DWM_ROOT / "packaging" / "org.freedesktop.impl.portal.desktop.aero7.service"
        )
        self.assertRegex(dbus_svc, r"(?m)^Name=org\.freedesktop\.impl\.portal\.desktop\.aero7\s*$")
        self.assertRegex(dbus_svc, r"(?m)^Exec=.*xdg-desktop-portal-aero7\s*$")

    def test_packaging_readme_documents_aero7_dwm(self) -> None:
        readme = self._assert_unix_lf_no_bom(PACKAGING_README)
        for token in (
            "--with-aero7-dwm",
            "--remove-aero7-dwm",
            "--aero7-dwm-prefix",
            "--aero7-dwm-sysdir",
            "packaging/aero7-dwm.spec",
            "rpmbuild",
            "gnome-portals.conf",
        ):
            self.assertIn(token, readme, f"packaging/README.md missing aero7-dwm documentation token `{token}`")


if __name__ == "__main__":
    unittest.main()
