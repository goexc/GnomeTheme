#!/usr/bin/env python3
"""
Tests for unified pure-Bash interactive & CLI installer (`setup.sh`),
modular `src/scripts/install.sh` / `uninstall.sh` flags, `wgestures-linux/install.sh --no-gnome-ext`,
and clean-room release tarball inclusion of `setup.sh`.

Pure Python standard library `unittest` (zero third-party pip dependencies).
"""

from __future__ import annotations

import os
import shutil
import stat
import subprocess
import sys
import tarfile
import tempfile
import unittest
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]
SETUP_SH = REPO_ROOT / "setup.sh"
INSTALL_SH = REPO_ROOT / "src" / "scripts" / "install.sh"
UNINSTALL_SH = REPO_ROOT / "src" / "scripts" / "uninstall.sh"
WG_INSTALL_SH = REPO_ROOT / "wgestures-linux" / "install.sh"
BUILD_PY = REPO_ROOT / "src" / "scripts" / "build.py"
DWM_ROOT = REPO_ROOT / "aero7-dwm"

sys.path.insert(0, str(REPO_ROOT / "packaging"))
import build_release  # noqa: E402


def _find_bash() -> str | None:
    which_bash = shutil.which("bash")
    if sys.platform != "win32":
        return which_bash
    if which_bash and not which_bash.lower().endswith("\\system32\\bash.exe"):
        return which_bash
    candidates = [
        r"C:\Program Files\Git\usr\bin\bash.exe",
        r"C:\Program Files\Git\bin\bash.exe",
        r"D:\Program Files\Git\usr\bin\bash.exe",
        r"D:\Program Files\Git\bin\bash.exe",
        r"C:\Program Files (x86)\Git\usr\bin\bash.exe",
        r"C:\Program Files (x86)\Git\bin\bash.exe",
        r"D:\Program Files (x86)\Git\usr\bin\bash.exe",
        r"D:\Program Files (x86)\Git\bin\bash.exe",
    ]
    prog = os.environ.get("ProgramFiles")
    if prog:
        candidates.insert(0, str(Path(prog) / "Git" / "bin" / "bash.exe"))
        candidates.insert(0, str(Path(prog) / "Git" / "usr" / "bin" / "bash.exe"))
    for cand in candidates:
        if Path(cand).is_file():
            return cand
    return None


class TestInteractiveSetupStaticAndContracts(unittest.TestCase):
    """Static hygiene, zero-dependency, clean-room, and modular flag contracts."""

    def _read_lf(self, path: Path) -> str:
        self.assertTrue(path.is_file(), f"Missing required file: {path}")
        raw = path.read_bytes()
        self.assertFalse(raw.startswith(b"\xef\xbb\xbf"), f"UTF-8 BOM found in {path}")
        self.assertNotIn(b"\r\n", raw, f"CRLF detected in {path}")
        return raw.decode("utf-8")

    def test_scripts_unix_lf_shebang_and_bash_syntax(self) -> None:
        bash = _find_bash()
        for script in (SETUP_SH, INSTALL_SH, UNINSTALL_SH, WG_INSTALL_SH):
            text = self._read_lf(script)
            self.assertTrue(text.startswith("#!/usr/bin/env bash\n"), f"Invalid shebang in {script}")
            if bash:
                proc = subprocess.run(
                    [bash, "-n", str(script)],
                    cwd=str(REPO_ROOT),
                    capture_output=True,
                    text=True,
                    encoding="utf-8",
                    errors="replace",
                    timeout=20,
                )
                self.assertEqual(
                    proc.returncode,
                    0,
                    f"`bash -n {script.name}` failed:\nSTDOUT:\n{proc.stdout}\nSTDERR:\n{proc.stderr}",
                )

    def test_setup_sh_zero_external_tui_deps_and_cleanroom_safe(self) -> None:
        text = self._read_lf(SETUP_SH)
        for forbidden_ui in ("whiptail", "zenity", "kdialog"):
            self.assertNotIn(forbidden_ui, text, f"setup.sh must stay pure Bash without `{forbidden_ui}`")
        for pat, desc in build_release.FORBIDDEN_TEXT_PATTERNS:
            self.assertNotIn(pat, text, f"setup.sh contains clean-room forbidden pattern ({desc}): {pat!r}")
        # Must gracefully fall back to English on native Linux console TTY
        self.assertIn('TERM:-}" == "linux"', text)

    def test_modular_flags_and_schema_support_in_underlying_installers(self) -> None:
        inst = self._read_lf(INSTALL_SH)
        uninst = self._read_lf(UNINSTALL_SH)
        wg_inst = self._read_lf(WG_INSTALL_SH)

        for flag in (
            "--with-theme",
            "--no-theme",
            "--with-gnome-ext",
            "--no-gnome-ext",
            "--with-apps",
            "--no-apps",
            "--with-default-mime",
            "--no-default-mime",
        ):
            self.assertIn(flag, inst, f"install.sh missing modular flag `{flag}`")
        self.assertIn(".local/share/glib-2.0/schemas", inst)

        for flag in (
            "--selective",
            "--remove-theme",
            "--remove-gnome-ext",
            "--remove-apps",
            "--no-theme",
            "--no-gnome-ext",
            "--no-apps",
        ):
            self.assertIn(flag, uninst, f"uninstall.sh missing selective flag `{flag}`")
        self.assertIn(".local/share/glib-2.0/schemas", uninst)
        self.assertIn('"${SELECTIVE}" -eq 0', uninst)

        self.assertIn("--no-gnome-ext", wg_inst)
        self.assertIn("NO_GNOME_EXT", wg_inst)

    def test_release_packager_and_rpm_spec_include_setup_sh(self) -> None:
        self.assertIn("setup.sh", build_release.REQUIRED_RELEASE_FILES)
        self.assertIn("setup.sh", build_release.EXECUTABLE_REL_FILES)
        spec = self._read_lf(REPO_ROOT / "packaging" / "aero7-glass-suite.spec")
        self.assertIn("install -m 0755 setup.sh", spec)


class TestSetupDryRunAndCliLogic(unittest.TestCase):
    """Verify CLI parsing, presets, Scheme B dwm behavior, and WGestures desktop linkage via --dry-run."""

    def _run_setup(self, args: list[str], cwd: Path = REPO_ROOT, env_extra: dict[str, str] | None = None) -> subprocess.CompletedProcess[str]:
        bash = _find_bash()
        if not bash:
            self.skipTest("bash executable not found")
        env = os.environ.copy()
        bash_dir = str(Path(bash).parent)
        env["PATH"] = f"{bash_dir}{os.pathsep}{env.get('PATH', '')}"
        env["NO_COLOR"] = "1"
        env["AERO7_DWM_SKIP_BUILD"] = "1"
        if env_extra:
            env.update(env_extra)
        return subprocess.run(
            [bash, str(cwd / "setup.sh"), *args],
            cwd=str(cwd),
            env=env,
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=30,
        )

    def test_help_and_status_modes(self) -> None:
        proc_en = self._run_setup(["--help", "--lang", "en"])
        self.assertEqual(proc_en.returncode, 0, proc_en.stderr)
        self.assertIn("Usage: ./setup.sh", proc_en.stdout)
        self.assertIn("--desktop", proc_en.stdout)
        self.assertIn("--uninstall", proc_en.stdout)

        proc_zh = self._run_setup(["--help", "--lang", "zh"])
        self.assertEqual(proc_zh.returncode, 0, proc_zh.stderr)
        self.assertIn("用法: ./setup.sh", proc_zh.stdout)
        self.assertIn("--desktop", proc_zh.stdout)

        # On Windows Git Bash `getent` may not exist; test --status on POSIX where passwd DB is standard
        if os.name == "posix":
            proc = self._run_setup(["--status", "--lang", "en"])
            self.assertEqual(proc.returncode, 0, proc.stderr)
            self.assertIn("Aero7 Glass Suite Installation Status", proc.stdout)

    def test_dwm_mode_scheme_b_and_wgestures_auto_linkage_dry_run(self) -> None:
        if os.name != "posix":
            self.skipTest("POSIX user/getent resolution required for live setup.sh --dry-run")
        proc = self._run_setup(
            [
                "--desktop",
                "dwm",
                "--with-theme",
                "--with-apps",
                "--with-potplayer",
                "--no-potplayer-venv",
                "--potplayer-default",
                "--with-wgestures",
                "--dry-run",
                "--lang",
                "en",
            ]
        )
        self.assertEqual(proc.returncode, 0, f"STDOUT:\n{proc.stdout}\nSTDERR:\n{proc.stderr}")
        out = proc.stdout
        # Scheme B: theme ON + GNOME extension OFF + aero7-dwm ON
        self.assertIn("--with-theme", out)
        self.assertIn("--no-gnome-ext", out)
        self.assertIn("--with-apps", out)
        self.assertIn("--with-aero7-dwm", out)
        # PotPlayer user-space install + default MIME
        self.assertIn("potplayer-linux/install.sh", out)
        self.assertIn("--set-default", out)
        # WGestures auto-skips GNOME Shell extension under --desktop dwm
        self.assertIn("wgestures-linux/install.sh", out)
        self.assertRegex(out, r"wgestures-linux/install\.sh.*--no-gnome-ext")

    def test_preset_layering_and_selective_uninstall_dry_run(self) -> None:
        if os.name != "posix":
            self.skipTest("POSIX user/getent resolution required for live setup.sh --dry-run")
        proc = self._run_setup(
            [
                "--preset",
                "dwm",
                "--with-potplayer",
                "--no-potplayer-venv",
                "--dry-run",
                "--lang",
                "en",
            ]
        )
        self.assertEqual(proc.returncode, 0, f"STDOUT:\n{proc.stdout}\nSTDERR:\n{proc.stderr}")
        self.assertIn("--with-aero7-dwm", proc.stdout)
        self.assertIn("potplayer-linux/install.sh", proc.stdout)

        uninst_proc = self._run_setup(
            [
                "--uninstall",
                "--remove-aero7-dwm",
                "--remove-wgestures",
                "--dry-run",
                "--lang",
                "en",
            ]
        )
        self.assertEqual(uninst_proc.returncode, 0, f"STDOUT:\n{uninst_proc.stdout}\nSTDERR:\n{uninst_proc.stderr}")
        self.assertIn("--selective", uninst_proc.stdout)
        self.assertIn("--remove-aero7-dwm", uninst_proc.stdout)
        self.assertNotIn("--remove-theme", uninst_proc.stdout)
        self.assertNotIn("--remove-gnome-ext", uninst_proc.stdout)
        self.assertIn("wgestures-linux/uninstall.sh", uninst_proc.stdout)


class TestSetupPosixSandboxAndReleaseBundle(unittest.TestCase):
    """Real isolated non-root POSIX sandbox tests for repo mode and clean-room release tarball mode."""

    def _make_mock_env(self, root: Path, cur_user: str, cur_uid: int, cur_gid: int) -> tuple[Path, Path, dict[str, str]]:
        tmp_home = root / "home"
        tmp_runtime = root / "runtime"
        mock_bin = root / "mock_bin"
        for d in (tmp_home, tmp_runtime, mock_bin):
            d.mkdir(parents=True, exist_ok=True)

        def _stub(name: str, body: str) -> None:
            p = mock_bin / name
            p.write_bytes(("#!/usr/bin/env bash\n" + body).replace("\r\n", "\n").encode("utf-8"))
            p.chmod(0o755)

        _stub(
            "getent",
            (
                f'if [[ "${{1:-}}" == "passwd" ]]; then\n'
                f'  printf "%s:x:{cur_uid}:{cur_gid}::%s:/bin/bash\\n" "${{2:-{cur_user}}}" "{tmp_home}"\n'
                f'  exit 0\n'
                f'fi\n'
                f'exit 0\n'
            ),
        )
        for tool in ("gio", "xdg-mime", "gnome-extensions", "gtk-update-icon-cache", "fc-cache", "update-desktop-database"):
            _stub(tool, "exit 0\n")
        if shutil.which("glib-compile-schemas") is None:
            _stub("glib-compile-schemas", "exit 0\n")

        env = os.environ.copy()
        env.pop("SUDO_USER", None)
        env["USER"] = cur_user
        env["HOME"] = str(tmp_home)
        env["XDG_CONFIG_HOME"] = str(tmp_home / ".config")
        env["XDG_DATA_HOME"] = str(tmp_home / ".local" / "share")
        env["XDG_CACHE_HOME"] = str(tmp_home / ".cache")
        env["XDG_RUNTIME_DIR"] = str(tmp_runtime)
        env["DBUS_SESSION_BUS_ADDRESS"] = ""
        env["NO_COLOR"] = "1"
        env["PATH"] = f"{mock_bin}:{env.get('PATH', '/usr/bin:/bin')}"
        return tmp_home, mock_bin, env

    def test_cleanroom_release_tarball_contains_executable_setup_sh_and_runs_sandbox(self) -> None:
        with tempfile.TemporaryDirectory(prefix="setup_release_") as td:
            root = Path(td)
            out_dir = root / "out"
            report, archive_path, _sums = build_release.build_release(
                version="1.8.0",
                out_dir=out_dir,
                dry_run=False,
                repo_root=REPO_ROOT,
            )
            self.assertTrue(report.ok, report.errors)
            assert archive_path is not None and archive_path.is_file()

            with tarfile.open(archive_path, "r:gz") as tf:
                names = tf.getnames()
                setup_member = "aero7-glass-suite-1.8.0/setup.sh"
                self.assertIn(setup_member, names)
                info = tf.getmember(setup_member)
                self.assertEqual(info.mode & 0o777, 0o755, "setup.sh in release tarball must be executable (0755)")

                if os.name != "posix" or shutil.which("bash") is None:
                    return
                if hasattr(os, "geteuid") and os.geteuid() == 0:
                    return

                extract_dir = root / "extracted"
                if sys.version_info >= (3, 12):
                    tf.extractall(extract_dir, filter="data")
                else:
                    tf.extractall(extract_dir)

            import pwd

            cur_uid = os.geteuid()
            cur_gid = os.getegid()
            cur_user = pwd.getpwuid(cur_uid).pw_name
            tmp_home, _mock_bin, env = self._make_mock_env(root, cur_user, cur_uid, cur_gid)

            bundle_dir = extract_dir / "aero7-glass-suite-1.8.0"
            # 1. Requesting dwm in clean-room bundle (which does not ship aero7-dwm/) must fail fast
            fail_proc = subprocess.run(
                ["bash", str(bundle_dir / "setup.sh"), "--desktop", "dwm", "--yes", "--lang", "en"],
                cwd=str(bundle_dir),
                env=env,
                capture_output=True,
                text=True,
                timeout=60,
            )
            self.assertNotEqual(fail_proc.returncode, 0)

            # 2. Install GNOME theme + extension WITHOUT 10 native apps from extracted release bundle
            inst_proc = subprocess.run(
                [
                    "bash",
                    str(bundle_dir / "setup.sh"),
                    "--desktop",
                    "gnome",
                    "--with-theme",
                    "--no-apps",
                    "--yes",
                    "--lang",
                    "en",
                ],
                cwd=str(bundle_dir),
                env=env,
                capture_output=True,
                text=True,
                timeout=120,
            )
            self.assertEqual(inst_proc.returncode, 0, f"STDOUT:\n{inst_proc.stdout}\nSTDERR:\n{inst_proc.stderr}")
            self.assertTrue((tmp_home / ".themes" / "Aero7-Glass" / "gtk-4.0" / "gtk.css").is_file())
            self.assertTrue((tmp_home / ".local" / "share" / "gnome-shell" / "extensions" / "aero7-glass@aero7-theme" / "extension.js").is_file())
            self.assertFalse((tmp_home / ".local" / "bin" / "aero7-explorer").exists())
            self.assertFalse((tmp_home / ".local" / "share" / "aero7-apps").exists())

            # 3. Selective rollback of gnome-ext only keeps theme intact, then remove theme cleanly
            un_ext = subprocess.run(
                ["bash", str(bundle_dir / "setup.sh"), "--uninstall", "--remove-gnome-ext", "--yes", "--lang", "en"],
                cwd=str(bundle_dir),
                env=env,
                capture_output=True,
                text=True,
                timeout=120,
            )
            self.assertEqual(un_ext.returncode, 0, f"STDOUT:\n{un_ext.stdout}\nSTDERR:\n{un_ext.stderr}")
            self.assertFalse((tmp_home / ".local" / "share" / "gnome-shell" / "extensions" / "aero7-glass@aero7-theme").exists())
            self.assertTrue((tmp_home / ".themes" / "Aero7-Glass").is_dir())

            un_theme = subprocess.run(
                ["bash", str(bundle_dir / "setup.sh"), "--uninstall", "--remove-theme", "--yes", "--lang", "en"],
                cwd=str(bundle_dir),
                env=env,
                capture_output=True,
                text=True,
                timeout=120,
            )
            self.assertEqual(un_theme.returncode, 0, f"STDOUT:\n{un_theme.stdout}\nSTDERR:\n{un_theme.stderr}")
            self.assertFalse((tmp_home / ".themes" / "Aero7-Glass").exists())

    def test_repo_dwm_only_scheme_b_and_potplayer_sandbox(self) -> None:
        if os.name != "posix" or shutil.which("bash") is None:
            self.skipTest("Live POSIX non-root sandbox test runs on Linux/POSIX with bash")
        if hasattr(os, "geteuid") and os.geteuid() == 0:
            self.skipTest("POSIX non-root sandbox test refuses to run as root (UID 0)")

        import pwd

        cur_uid = os.geteuid()
        cur_gid = os.getegid()
        cur_user = pwd.getpwuid(cur_uid).pw_name

        with tempfile.TemporaryDirectory(prefix="setup_dwm_sandbox_") as td:
            root = Path(td)
            tmp_home, _mock_bin, env = self._make_mock_env(root, cur_user, cur_uid, cur_gid)

            # Seed pre-existing gtk-4.0/gtk.css to verify lossless restore
            gtk4_css = tmp_home / ".config" / "gtk-4.0" / "gtk.css"
            gtk4_css.parent.mkdir(parents=True, exist_ok=True)
            sentinel_css = "/* user-custom-css */\n"
            gtk4_css.write_text(sentinel_css, encoding="utf-8")

            # Prepare mock aero7-dwm with lightweight executable binaries + sandbox prefix/sysdir
            tmp_dwm_src = root / "aero7-dwm"
            tmp_prefix = root / "dwm_prefix"
            tmp_sysdir = root / "dwm_sysdir"
            (tmp_dwm_src / "target" / "release").mkdir(parents=True, exist_ok=True)
            tmp_prefix.mkdir(parents=True, exist_ok=True)
            tmp_sysdir.mkdir(parents=True, exist_ok=True)
            shutil.copytree(DWM_ROOT / "packaging", tmp_dwm_src / "packaging")
            shutil.copytree(DWM_ROOT / "scripts", tmp_dwm_src / "scripts")
            for bin_name in ("aero7-dwm", "aero7-dwm-lock", "aero7-dwm-demo"):
                bp = tmp_dwm_src / "target" / "release" / bin_name
                bp.write_bytes(b"#!/usr/bin/env bash\nexit 0\n")
                bp.chmod(0o755)

            # Prepare isolated clean-room dist/ in a sandbox copy of repo layout so repo dist/ is untouched
            sandbox_repo = root / "repo"
            sandbox_repo.mkdir()
            shutil.copy2(SETUP_SH, sandbox_repo / "setup.sh")
            (sandbox_repo / "setup.sh").chmod(0o755)
            shutil.copytree(REPO_ROOT / "potplayer-linux", sandbox_repo / "potplayer-linux")
            (sandbox_repo / "src" / "scripts").mkdir(parents=True, exist_ok=True)
            shutil.copy2(INSTALL_SH, sandbox_repo / "src" / "scripts" / "install.sh")
            shutil.copy2(UNINSTALL_SH, sandbox_repo / "src" / "scripts" / "uninstall.sh")
            shutil.copy2(BUILD_PY, sandbox_repo / "src" / "scripts" / "build.py")

            build_proc = subprocess.run(
                [sys.executable, str(BUILD_PY), "--no-byoa", "--no-raster-wallpapers", "--out", str(sandbox_repo / "dist")],
                cwd=str(REPO_ROOT),
                capture_output=True,
                text=True,
                timeout=120,
            )
            self.assertEqual(build_proc.returncode, 0, f"build.py failed:\n{build_proc.stdout}\n{build_proc.stderr}")

            # 1. Install DWM-only (Scheme B: Theme ON, 10 Apps ON, GNOME ext OFF) + PotPlayer
            inst_proc = subprocess.run(
                [
                    "bash",
                    str(sandbox_repo / "setup.sh"),
                    "--desktop",
                    "dwm",
                    "--with-theme",
                    "--with-apps",
                    "--no-default-mime",
                    "--with-potplayer",
                    "--no-potplayer-venv",
                    "--no-potplayer-default",
                    "--skip-build",
                    "--aero7-dwm-src",
                    str(tmp_dwm_src),
                    "--aero7-dwm-prefix",
                    str(tmp_prefix),
                    "--aero7-dwm-sysdir",
                    str(tmp_sysdir),
                    "--yes",
                    "--lang",
                    "en",
                ],
                cwd=str(sandbox_repo),
                env=env,
                capture_output=True,
                text=True,
                timeout=120,
            )
            self.assertEqual(inst_proc.returncode, 0, f"STDOUT:\n{inst_proc.stdout}\nSTDERR:\n{inst_proc.stderr}")

            # Verify DWM + Theme (Scheme B) + Shared Schema + 10 Apps + PotPlayer installed, GNOME ext NOT installed
            self.assertTrue((tmp_prefix / "bin" / "aero7-dwm").is_file())
            self.assertTrue((tmp_sysdir / "share" / "wayland-sessions" / "aero7-dwm.desktop").is_file())
            self.assertTrue((tmp_home / ".themes" / "Aero7-Glass" / "gtk-4.0" / "gtk.css").is_file())
            self.assertTrue((tmp_home / ".config" / "gtk-4.0" / "gtk.css.aero7-backup").is_file())
            self.assertTrue((tmp_home / ".local" / "share" / "glib-2.0" / "schemas" / "org.gnome.shell.extensions.aero7-glass.gschema.xml").is_file())
            self.assertTrue((tmp_home / ".local" / "bin" / "aero7-explorer").is_file())
            self.assertTrue((tmp_home / ".local" / "bin" / "potplayer-linux").is_file())
            self.assertFalse(
                (tmp_home / ".local" / "share" / "gnome-shell" / "extensions" / "aero7-glass@aero7-theme").exists(),
                "GNOME Shell extension must NOT be installed in --desktop dwm mode",
            )

            # 2. Selective uninstall of aero7-dwm + potplayer keeps theme & 10 apps intact
            un1 = subprocess.run(
                [
                    "bash",
                    str(sandbox_repo / "setup.sh"),
                    "--uninstall",
                    "--remove-aero7-dwm",
                    "--remove-potplayer",
                    "--aero7-dwm-prefix",
                    str(tmp_prefix),
                    "--aero7-dwm-sysdir",
                    str(tmp_sysdir),
                    "--yes",
                    "--lang",
                    "en",
                ],
                cwd=str(sandbox_repo),
                env=env,
                capture_output=True,
                text=True,
                timeout=120,
            )
            self.assertEqual(un1.returncode, 0, f"STDOUT:\n{un1.stdout}\nSTDERR:\n{un1.stderr}")
            self.assertFalse((tmp_prefix / "bin" / "aero7-dwm").exists())
            self.assertFalse((tmp_home / ".local" / "bin" / "potplayer-linux").exists())
            self.assertTrue((tmp_home / ".themes" / "Aero7-Glass").is_dir())
            self.assertTrue((tmp_home / ".local" / "bin" / "aero7-explorer").is_file())

            # 3. Selective uninstall of theme & apps cleans up schema and restores original gtk.css
            un2 = subprocess.run(
                [
                    "bash",
                    str(sandbox_repo / "setup.sh"),
                    "--uninstall",
                    "--remove-theme",
                    "--remove-apps",
                    "--yes",
                    "--lang",
                    "en",
                ],
                cwd=str(sandbox_repo),
                env=env,
                capture_output=True,
                text=True,
                timeout=120,
            )
            self.assertEqual(un2.returncode, 0, f"STDOUT:\n{un2.stdout}\nSTDERR:\n{un2.stderr}")
            self.assertFalse((tmp_home / ".themes" / "Aero7-Glass").exists())
            self.assertFalse((tmp_home / ".local" / "bin" / "aero7-explorer").exists())
            self.assertFalse((tmp_home / ".local" / "share" / "glib-2.0" / "schemas" / "org.gnome.shell.extensions.aero7-glass.gschema.xml").exists())
            self.assertEqual(gtk4_css.read_text(encoding="utf-8"), sentinel_css)


if __name__ == "__main__":
    unittest.main()
