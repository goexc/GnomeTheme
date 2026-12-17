"""M5.1 Installer/Uninstaller Symmetry, Template Placeholder & EL10 RPM Spec Audit."""

from __future__ import annotations

import re
import shutil
import subprocess
import unittest
from pathlib import Path

WG_ROOT = Path(__file__).resolve().parent.parent
INSTALL_SH = WG_ROOT / "install.sh"
UNINSTALL_SH = WG_ROOT / "uninstall.sh"
SPEC_FILE = WG_ROOT / "packaging" / "wgestures-linux.spec"
BUILD_RPM_SH = WG_ROOT / "packaging" / "build_rpm.sh"
E2E_SCRIPT = WG_ROOT / "tests" / "e2e_verify_alma.sh"


class TestInstallUninstallSymmetry(unittest.TestCase):
    """Verify install.sh and uninstall.sh satisfy CHARTER §4.3 symmetry and Mode A rules."""

    def test_scripts_exist_unix_lf_and_bash_syntax(self) -> None:
        scripts = (INSTALL_SH, UNINSTALL_SH, BUILD_RPM_SH, E2E_SCRIPT)
        bash_bin = shutil.which("bash")
        for script in scripts:
            self.assertTrue(script.is_file(), f"Missing script: {script}")
            raw = script.read_bytes()
            self.assertNotIn(b"\r\n", raw, f"CRLF detected in {script.name}")
            self.assertTrue(raw.startswith(b"#!/usr/bin/env bash\n"), f"Bad shebang in {script.name}")
            if bash_bin:
                proc = subprocess.run(
                    [bash_bin, "-n", str(script)],
                    capture_output=True,
                    text=True,
                    check=False,
                )
                self.assertEqual(proc.returncode, 0, f"bash -n failed for {script.name}: {proc.stderr}")

    def test_mode_a_security_invariants_in_installer(self) -> None:
        inst = INSTALL_SH.read_text(encoding="utf-8")
        # Creates dedicated system user & group wgestures-input
        self.assertIn("groupadd --system", inst)
        self.assertIn("useradd --system", inst)
        self.assertIn('SERVICE_USER="wgestures-input"', inst)
        self.assertIn('SERVICE_GROUP="wgestures-input"', inst)

        # NEVER adds any user to the 'input' group (Architecture Lock L3)
        self.assertNotIn("usermod -aG input", inst)
        self.assertNotIn("usermod -a -G input", inst)
        self.assertNotIn("gpasswd -a", inst)

        # Deduplicates XDG autostart when systemd --user manages login startup
        self.assertIn("wgestures-daemon.service", inst)
        self.assertIn('rm -f "${USER_AUTOSTART_FILE}"', inst)
        # Supports optional --no-gnome-ext for non-GNOME IPC compositors while keeping default GNOME extension install
        self.assertIn("NO_GNOME_EXT=0", inst)
        self.assertIn("--no-gnome-ext)", inst)

    def test_every_installed_artifact_is_symmetrically_removed_by_uninstall(self) -> None:
        inst = INSTALL_SH.read_text(encoding="utf-8")
        uninst = UNINSTALL_SH.read_text(encoding="utf-8")

        symmetric_markers = (
            "wgestures-inputd.service",
            "99-wgestures-inputd.rules",
            "/etc/modules-load.d/wgestures-inputd.conf",
            "wgestures-inputd",
            "wgestures-daemon",
            "wgestures-ui",
            "wgestures-linux.svg",
            "org.wgestures.Linux.desktop",
            "wgestures-shell@wgestures-linux",
            "wgestures-daemon.service",
            "wgestures-linux.desktop",
            "udevadm control --reload-rules",
            "systemctl daemon-reload",
            "wgestures-input",
        )
        for marker in symmetric_markers:
            self.assertIn(marker, inst, f"install.sh missing {marker!r}")
            self.assertIn(marker, uninst, f"uninstall.sh missing symmetric cleanup for {marker!r}")

        # Uninstall must clean ACLs, disable services, preserve config by default, and support --purge
        self.assertIn("setfacl -x", uninst)
        self.assertIn("systemctl disable --now wgestures-inputd.service", uninst)
        self.assertIn("systemctl --user disable --now wgestures-daemon.service", uninst)
        self.assertIn("gnome-extensions disable", uninst)
        self.assertIn("--purge", uninst)
        self.assertIn("userdel", uninst)
        self.assertIn("groupdel", uninst)

    def test_all_template_placeholders_are_substituted_in_installer_and_spec(self) -> None:
        templates = {
            WG_ROOT / "daemon" / "wgestures-daemon.service.in": ["@DAEMON_EXEC@"],
            WG_ROOT / "assets" / "org.wgestures.Linux.desktop.tmpl": ["@WGESTURES_UI_BIN@", "@WGESTURES_ICON@"],
            WG_ROOT / "assets" / "wgestures-autostart.desktop.tmpl": ["@WGESTURES_DAEMON_BIN@", "@WGESTURES_ICON@"],
        }
        inst = INSTALL_SH.read_text(encoding="utf-8")
        spec = SPEC_FILE.read_text(encoding="utf-8")
        placeholder_re = re.compile(r"@[A-Z0-9_]+@")

        for path, expected in templates.items():
            text = path.read_text(encoding="utf-8")
            found = sorted(set(placeholder_re.findall(text)))
            self.assertEqual(found, sorted(expected), f"Unexpected placeholders in {path.name}")
            for ph in found:
                self.assertIn(ph, inst, f"install.sh does not substitute {ph} from {path.name}")

        # RPM spec uses systemd --user unit + app .desktop (must substitute their placeholders)
        for ph in ("@DAEMON_EXEC@", "@WGESTURES_UI_BIN@", "@WGESTURES_ICON@"):
            self.assertIn(ph, spec, f"RPM spec does not substitute {ph}")


class TestRpmSpecCompleteness(unittest.TestCase):
    """Verify packaging/wgestures-linux.spec conforms to AlmaLinux 10 (EL10) standards."""

    def test_spec_sections_dependencies_and_paths(self) -> None:
        self.assertTrue(SPEC_FILE.is_file())
        raw = SPEC_FILE.read_bytes()
        self.assertNotIn(b"\r\n", raw)
        spec = raw.decode("utf-8")

        for section in (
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
        ):
            self.assertIn(section, spec, f"Missing RPM section {section}")

        # Required EL10 runtime & build dependencies
        for dep in ("gcc", "make", "python3-gobject", "gtk4", "lua-libs", "gnome-shell", "acl"):
            self.assertIn(dep, spec, f"RPM spec missing dependency {dep}")

        # Must install inputd to %{_libexecdir} (never hardcoded /usr/local)
        self.assertIn("LIBEXECDIR=\"%{_libexecdir}\"", spec)
        self.assertIn("%{_libexecdir}/wgestures-inputd", spec)
        self.assertNotIn("/usr/local/", spec)

        # Must run both C and Python unit tests in %check
        self.assertIn("make -C inputd", spec)
        self.assertIn("unittest discover", spec)

        # Mode A system user/group in %pre without touching desktop user's 'input' group
        self.assertIn("groupadd -r wgestures-input", spec)
        self.assertIn("useradd -r -g wgestures-input", spec)
        self.assertNotIn("usermod -aG input", spec)

        # All major packaged paths listed under %files
        for path_glob in (
            "%{_unitdir}/wgestures-inputd.service",
            "%{_udevrulesdir}/99-wgestures-inputd.rules",
            "%{_modulesloaddir}/wgestures-inputd.conf",
            "%{_bindir}/wgestures-daemon",
            "%{_bindir}/wgestures-ui",
            "%{_userunitdir}/wgestures-daemon.service",
            "%{_datadir}/wgestures-linux/",
            "%{_datadir}/icons/hicolor/scalable/apps/wgestures-linux.svg",
            "%{_datadir}/applications/org.wgestures.Linux.desktop",
            "%{_datadir}/gnome-shell/extensions/wgestures-shell@wgestures-linux/",
        ):
            self.assertIn(path_glob, spec, f"RPM %files missing {path_glob}")


if __name__ == "__main__":
    unittest.main()
