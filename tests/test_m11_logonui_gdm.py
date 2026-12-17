#!/usr/bin/env python3
"""
M11 (v1.5) LogonUI & GDM Regression Test Suite (Track L3).

Covers:
  1. M11.0 2K@125% design tokens and strict GNOME Shell 47-49 St CSS compilation
     for `src/gdm/gdm-overlay.css.tmpl` and `src/themes/gnome-shell/gnome-shell.css.tmpl`
     (zero cold-start dark-grey flash, restrained 0 0 6px focus halo, hidden PasswordEntry
     eye icon, Win32 #F0F0F0 power/a11y menus, horizontal user tile wall fallback).
  2. `src/scripts/build.py` conditional build of `src/logon/` into
     `dist/logon-extension/aero7-logon@aero7-theme/` + byte-for-byte sync of `logonCore.js`
     into `dist/extension/aero7-glass@aero7-theme/modules/logonCore.js`, and 100% pure
     open-source `--no-byoa` isolation.
  3. Bidirectional install/uninstall symmetry for `--with-gdm` / `--restore-gdm`:
     `/usr/share/aero7-glass/logon/` (0644), `aero7-logon-brand-zh.png`,
     `/usr/share/gnome-shell/extensions/aero7-logon@aero7-theme/`,
     `/etc/dconf/db/gdm.d/99-aero7-glass` (locale-aware brand logo + `[org/gnome/shell]`
     enablement + `dconf update`), and immutable `.aero7-backup`.
  4. Clean-room packaging & RPM spec verification (`packaging/build_release.py` and
     `packaging/aero7-glass-suite.spec`) with positive and negative security guards.

Pure Python standard library `unittest` (zero external deps, never modifies workspace `dist/`).
"""

from __future__ import annotations

import importlib.util
import json
import re
import shutil
import struct
import subprocess
import sys
import tarfile
import tempfile
import unittest
import zlib
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]
SRC_DIR = REPO_ROOT / "src"
TOKENS_PATH = REPO_ROOT / "tokens" / "aero7-tokens.json"
GDM_TMPL = SRC_DIR / "gdm" / "gdm-overlay.css.tmpl"
SHELL_TMPL = SRC_DIR / "themes" / "gnome-shell" / "gnome-shell.css.tmpl"
BUILD_PY = SRC_DIR / "scripts" / "build.py"
INSTALL_SH = SRC_DIR / "scripts" / "install.sh"
UNINSTALL_SH = SRC_DIR / "scripts" / "uninstall.sh"
RELEASE_PY = REPO_ROOT / "packaging" / "build_release.py"
RPM_SPEC = REPO_ROOT / "packaging" / "aero7-glass-suite.spec"
MANIFEST_PATH = SRC_DIR / "assets" / "icon-manifest.json"


def _load_module(name: str, path: Path):
    spec = importlib.util.spec_from_file_location(name, path)
    assert spec and spec.loader
    mod = importlib.util.module_from_spec(spec)
    sys.modules[name] = mod
    spec.loader.exec_module(mod)
    return mod


def _make_minimal_png(width: int, height: int) -> bytes:
    """Create a valid minimal RGBA PNG byte payload of the given width x height."""
    def _chunk(ctype: bytes, data: bytes) -> bytes:
        crc = zlib.crc32(ctype + data) & 0xFFFFFFFF
        return struct.pack(">I", len(data)) + ctype + data + struct.pack(">I", crc)

    ihdr = struct.pack(">IIBBBBB", width, height, 8, 6, 0, 0, 0)
    raw_scanlines = b"".join(b"\x00" + b"\x00\x00\x00\x00" * width for _ in range(height))
    idat = zlib.compress(raw_scanlines, level=1)
    return b"\x89PNG\r\n\x1a\n" + _chunk(b"IHDR", ihdr) + _chunk(b"IDAT", idat) + _chunk(b"IEND", b"")


def _find_bash() -> str | None:
    found = shutil.which("bash")
    if found:
        return found
    git_bin = shutil.which("git")
    cands: list[Path] = []
    if git_bin:
        root = Path(git_bin).resolve().parents[1]
        cands.extend([root / "bin" / "bash.exe", root / "usr" / "bin" / "bash.exe"])
    cands.extend([
        Path("C:/Program Files/Git/bin/bash.exe"),
        Path("C:/Program Files/Git/usr/bin/bash.exe"),
    ])
    for c in cands:
        if c.is_file():
            return str(c)
    return None


class TestM11TokensAndStCssCompliance(unittest.TestCase):
    """Validates M11.0 2K@125% tokens and strict GNOME Shell St CSS rules."""

    @classmethod
    def setUpClass(cls) -> None:
        cls.tokens = json.loads(TOKENS_PATH.read_text(encoding="utf-8"))
        cls.build_mod = _load_module("aero7_m11_build_mod", BUILD_PY)
        cls.gdm_css = cls.build_mod.render_template(
            GDM_TMPL.read_text(encoding="utf-8"), cls.tokens, str(GDM_TMPL)
        )
        cls.shell_css = cls.build_mod.render_template(
            SHELL_TMPL.read_text(encoding="utf-8"), cls.tokens, str(SHELL_TMPL)
        )

    def test_tokens_and_templates_are_pure_lf_and_compile_cleanly(self) -> None:
        for path in (TOKENS_PATH, GDM_TMPL, SHELL_TMPL):
            self.assertNotIn(b"\r\n", path.read_bytes(), f"{path.name} must use pure Unix LF")

        for label, css in (("gdm-overlay.css", self.gdm_css), ("gnome-shell.css", self.shell_css)):
            self.assertNotIn("{{", css, f"Unresolved token marker in {label}")
            self.assertNotIn("}}", css, f"Unresolved token marker in {label}")
            no_comments = re.sub(r"/\*.*?\*/", "", css, flags=re.DOTALL)
            self.assertEqual(
                no_comments.count("{"),
                no_comments.count("}"),
                f"Unbalanced CSS braces in compiled {label}",
            )

    def test_m11_2k_125_token_ruler_values(self) -> None:
        """ADR-0003: Win7 125% UI tokens rendered natively at 100% integer Wayland scale."""
        gdm = self.tokens["gdm"]
        ls = self.tokens["lockscreen"]

        # authui.dll #12238 (Win7 125% big crystal avatar 238px) & #12233-12237 tiles
        self.assertEqual(ls["avatar_canvas_size"], "238px")
        self.assertEqual(ls["avatar_frame_size"], "186px")
        self.assertEqual(ls["avatar_inner_size"], "157px")
        self.assertEqual(ls["username_size"], "24px")
        self.assertEqual(ls["status_size"], "13.5px")
        self.assertEqual(gdm["tile_canvas_size"], "100px")
        self.assertEqual(gdm["tile_frame_size"], "73px")
        self.assertEqual(gdm["tile_avatar_size"], "58px")
        self.assertEqual(gdm["tile_spacing"], "28px")
        self.assertEqual(gdm["tile_username_size"], "16px")

        # Password field ruler (Win7 125% native 281x32px on 100% integer screen)
        self.assertEqual(ls["entry_width"], "281px")
        self.assertEqual(ls["entry_height"], "32px")
        self.assertEqual(ls["entry_border"], "#666666")
        self.assertEqual(ls["entry_focus_border"], "#2C628B")
        self.assertIn("0 0 6px", ls["entry_focus_shadow"])
        self.assertIn("0 0 6px", gdm["entry_focus_shadow"])
        self.assertNotIn("0 0 14px", ls["entry_focus_shadow"])
        self.assertNotIn("0 0 14px", gdm["entry_focus_shadow"])

        # Submit, Switch User, Ease of Access, Split Power button geometry (Win7 125% baseline)
        self.assertEqual(ls["submit_width"], "38px")
        self.assertEqual(ls["submit_height"], "38px")
        self.assertEqual(ls["switch_user_min_width"], "145px")
        self.assertEqual(ls["switch_user_height"], "36px")
        self.assertEqual(ls["a11y_width"], "44px")
        self.assertEqual(ls["a11y_height"], "35px")
        self.assertEqual(ls["power_main_width"], "48px")
        self.assertEqual(ls["power_arrow_width"], "26px")
        self.assertEqual(ls["power_height"], "35px")

        # Win32 light silver-grey #F0F0F0 power/a11y menu tokens
        self.assertEqual(ls["menu_bg"].upper(), "#F0F0F0")
        self.assertEqual(ls["menu_border"].upper(), "#979797")
        self.assertEqual(ls["menu_hover_top"].upper(), "#DCECFD")
        self.assertEqual(ls["menu_hover_bot"].upper(), "#C2DCFD")
        self.assertEqual(ls["menu_hover_border"].upper(), "#7DA2CE")

    def test_strict_st_css_compliance_no_forbidden_web_css(self) -> None:
        forbidden_props = (
            (r"(?<![a-zA-Z0-9_-])backdrop-filter\s*:", "backdrop-filter is unsupported in GNOME Shell St CSS"),
            (r"(?<![a-zA-Z0-9_-])(?:linear|radial)-gradient\s*\(", "CSS3 gradients are unsupported in St CSS (use background-gradient-*)"),
            (r"(?<![a-zA-Z0-9_-])display\s*:", "display property is unsupported in St CSS"),
            (r"(?<![a-zA-Z0-9_-])visibility\s*:", "visibility property is unsupported in St CSS"),
            (r"(?<![a-zA-Z0-9_-])position\s*:", "position property is unsupported in St CSS"),
            (r"(?<![a-zA-Z0-9_-])z-index\s*:", "z-index property is unsupported in St CSS"),
            (r"(?<![a-zA-Z0-9_-])grid-template", "CSS grid is unsupported in St CSS"),
            (r"(?<![a-zA-Z0-9_-])flex-direction\s*:", "flexbox is unsupported in St CSS"),
            (r"(?<![a-zA-Z0-9_-])gap\s*:", "gap is unsupported in St CSS (use spacing)"),
        )
        for label, css in (("gdm-overlay.css", self.gdm_css), ("gnome-shell.css", self.shell_css)):
            stripped = re.sub(r"/\*.*?\*/", "", css, flags=re.DOTALL)
            for pattern, reason in forbidden_props:
                self.assertIsNone(
                    re.search(pattern, stripped, flags=re.IGNORECASE),
                    f"{label} violates St CSS grammar: {reason}",
                )

            # Verify no comma-separated multi-shadow declarations in box-shadow / text-shadow
            for m in re.finditer(r"\b(?:box-shadow|text-shadow)\s*:\s*([^;]+);", stripped):
                val = re.sub(r"rgba?\([^)]*\)", "COLOR", m.group(1))
                self.assertNotIn(
                    ",",
                    val,
                    f"{label} uses comma-separated multi-shadow unsupported by St CSS: {m.group(0)}",
                )

    def test_gdm_zero_flash_hidden_eye_win32_menu_and_horizontal_tiles(self) -> None:
        # 1. Zero cold-start dark-grey flash selectors
        for sel in ("#lockDialogGroup", "#screenShieldGroup", ".screen-shield-background"):
            self.assertIn(sel, self.gdm_css)
            self.assertIn(sel, self.shell_css)
        self.assertIn("file:///usr/share/backgrounds/aero7-glass/aero7-logon.png", self.gdm_css)
        self.assertIn("#0D3A6B", self.gdm_css)

        # 2. Hidden native PasswordEntry eye icon & restrained focus halo in both templates
        for label, css in (("gdm-overlay.css", self.gdm_css), ("gnome-shell.css", self.shell_css)):
            self.assertIn(".peek-password-icon", css, f"{label} missing .peek-password-icon hide rule")
            self.assertIn(".login-dialog-prompt-entry > StButton", css, f"{label} missing PasswordEntry StButton hide rule")
            self.assertIn("icon-size: 0px;", css, f"{label} missing icon-size: 0px collapse")
            self.assertIn("0 0 6px rgba(90, 194, 248", css, f"{label} missing restrained 0 0 6px focus glow")
            self.assertIn("font-style: normal;", css, f"{label} missing upright Win7 password hint style")
            self.assertIn("caret-size: 1px", css, f"{label} missing 1px Win7 caret-size")

            # 3. Win32 #F0F0F0 power/a11y menu rules
            self.assertIn(".aero7-win32-power-menu", css, f"{label} missing .aero7-win32-power-menu")
            self.assertIn(".aero7-lock-popup-menu", css, f"{label} missing .aero7-lock-popup-menu")
            self.assertIn("background-color: #F0F0F0;", css, f"{label} missing Win32 #F0F0F0 menu bg")
            self.assertIn("border: 1px solid #979797;", css, f"{label} missing Win32 #979797 menu border")
            self.assertIn("#DCECFD", css, f"{label} missing Win7 light-blue menu hover top")
            self.assertIn("#C2DCFD", css, f"{label} missing Win7 light-blue menu hover bottom")
            self.assertIn("#7DA2CE", css, f"{label} missing Win7 menu hover border")

            # 4. Horizontal user tile wall CSS fallback rules
            for cls_name in (
                ".aero7-logon-user-wall",
                ".aero7-logon-user-row",
                ".aero7-logon-user-tile",
                ".aero7-logon-user-tile-frame",
                ".aero7-logon-user-tile-avatar",
                ".aero7-logon-user-tile-name",
            ):
                self.assertIn(cls_name, css, f"{label} missing horizontal tile class {cls_name}")
            self.assertIn("spacing: 28px;", css, f"{label} missing 28px (Win7 125% baseline) horizontal tile spacing")


class TestM11BuildLogonExtensionAndNoByoa(unittest.TestCase):
    """Tests `src/scripts/build.py` conditional `src/logon/` build, `logonCore.js` sync, and `--no-byoa` purity."""

    def _copy_minimal_repo(self, dst: Path) -> None:
        shutil.copytree(
            SRC_DIR,
            dst / "src",
            ignore=shutil.ignore_patterns("__pycache__", "*.pyc"),
        )
        shutil.copytree(REPO_ROOT / "tokens", dst / "tokens")

    def test_build_copies_logon_extension_syncs_logoncore_and_honors_no_byoa(self) -> None:
        with tempfile.TemporaryDirectory(prefix="aero7_m11_build_") as td:
            root = Path(td)
            self._copy_minimal_repo(root)

            # Inject synthetic src/logon/ (with deliberate CRLF to verify LF normalization)
            logon_src = root / "src" / "logon"
            logon_src.mkdir(parents=True, exist_ok=True)
            core_src = "export class Win7LogonEngine {\r\n  constructor(opts) { this._opts = opts; }\r\n}\r\n"
            (logon_src / "logonCore.js").write_bytes(core_src.encode("utf-8"))
            (logon_src / "extension.js").write_bytes(
                b"import { Win7LogonEngine } from './logonCore.js';\r\nexport default class Aero7LogonExt {}\r\n"
            )
            (logon_src / "metadata.json").write_bytes(
                json.dumps(
                    {
                        "uuid": "aero7-logon@aero7-theme",
                        "name": "Aero7 LogonUI (GDM)",
                        "description": "Zero-privilege GDM LogonUI extension",
                        "shell-version": ["47", "48", "49"],
                        "session-modes": ["gdm"],
                    },
                    indent=2,
                ).replace("\n", "\r\n").encode("utf-8")
            )
            (logon_src / "stylesheet.css").write_bytes(b".aero7-logon-dialog { background-color: transparent; }\r\n")

            # Inject synthetic BYOA files in local-assets/ that --no-byoa MUST ignore
            byoa_logon = root / "local-assets" / "logon" / "avatar-frame-125.png"
            byoa_logon.parent.mkdir(parents=True, exist_ok=True)
            byoa_logon.write_bytes(b"\x89PNG\r\n\x1a\nBYOA-AUTHUI-SHOULD-NOT-LEAK")
            byoa_zh = root / "local-assets" / "wallpapers" / "aero7-logon-brand-zh.png"
            byoa_zh.parent.mkdir(parents=True, exist_ok=True)
            byoa_zh.write_bytes(b"\x89PNG\r\n\x1a\nBYOA-ZH-SHOULD-NOT-LEAK")

            out_dir = root / "dist_out"
            proc = subprocess.run(
                [
                    sys.executable,
                    str(root / "src" / "scripts" / "build.py"),
                    "--no-byoa",
                    "--no-raster-wallpapers",
                    "--out",
                    str(out_dir),
                ],
                cwd=str(root),
                capture_output=True,
                text=True,
                encoding="utf-8",
                errors="replace",
                timeout=60,
            )
            self.assertEqual(proc.returncode, 0, f"build.py failed:\n{proc.stdout}\n{proc.stderr}")

            gdm_ext = out_dir / "logon-extension" / "aero7-logon@aero7-theme"
            self.assertTrue(gdm_ext.is_dir(), "Missing dist/logon-extension/aero7-logon@aero7-theme/")
            for fname in ("metadata.json", "extension.js", "logonCore.js", "stylesheet.css"):
                fpath = gdm_ext / fname
                self.assertTrue(fpath.is_file(), f"Missing {fname} in dist/logon-extension/")
                self.assertNotIn(b"\r\n", fpath.read_bytes(), f"CRLF left in {fname}")

            synced_core = out_dir / "extension" / "aero7-glass@aero7-theme" / "modules" / "logonCore.js"
            self.assertTrue(synced_core.is_file(), "logonCore.js was not synchronized into extension/modules/")
            self.assertEqual(
                synced_core.read_bytes(),
                (gdm_ext / "logonCore.js").read_bytes(),
                "Synchronized logonCore.js differs from dist/logon-extension copy",
            )
            self.assertNotIn(b"\r\n", synced_core.read_bytes())

            # Pure open-source --no-byoa must never copy local-assets/ BYOA payloads
            if (out_dir / "logon" / "avatar-frame-125.png").is_file():
                self.assertNotEqual(
                    (out_dir / "logon" / "avatar-frame-125.png").read_bytes(),
                    byoa_logon.read_bytes(),
                )
            if (out_dir / "wallpapers" / "aero7-logon-brand-zh.png").is_file():
                self.assertNotEqual(
                    (out_dir / "wallpapers" / "aero7-logon-brand-zh.png").read_bytes(),
                    byoa_zh.read_bytes(),
                )

    def test_build_succeeds_cleanly_when_src_logon_is_absent(self) -> None:
        with tempfile.TemporaryDirectory(prefix="aero7_m11_nologon_") as td:
            root = Path(td)
            self._copy_minimal_repo(root)
            if (root / "src" / "logon").exists():
                shutil.rmtree(root / "src" / "logon")

            out_dir = root / "dist_out"
            proc = subprocess.run(
                [
                    sys.executable,
                    str(root / "src" / "scripts" / "build.py"),
                    "--no-byoa",
                    "--no-raster-wallpapers",
                    "--out",
                    str(out_dir),
                ],
                cwd=str(root),
                capture_output=True,
                text=True,
                encoding="utf-8",
                errors="replace",
                timeout=60,
            )
            self.assertEqual(proc.returncode, 0, f"build.py without src/logon failed:\n{proc.stdout}\n{proc.stderr}")
            self.assertFalse((out_dir / "logon-extension").exists())


class TestM11GdmInstallUninstallSymmetryAndDconf(unittest.TestCase):
    """Validates M11.4 GDM extension, `/usr/share/aero7-glass/logon/`, brand-zh, and dconf symmetry."""

    @classmethod
    def setUpClass(cls) -> None:
        cls.install_raw = INSTALL_SH.read_bytes()
        cls.uninstall_raw = UNINSTALL_SH.read_bytes()
        cls.install_text = cls.install_raw.decode("utf-8")
        cls.uninstall_text = cls.uninstall_raw.decode("utf-8")

    def test_scripts_are_lf_and_pass_bash_syntax(self) -> None:
        self.assertNotIn(b"\r\n", self.install_raw, "install.sh must use pure Unix LF")
        self.assertNotIn(b"\r\n", self.uninstall_raw, "uninstall.sh must use pure Unix LF")
        bash = _find_bash()
        if bash is None:
            self.skipTest("bash not available for syntax check")
        for script in (INSTALL_SH, UNINSTALL_SH):
            proc = subprocess.run(
                [bash, "-n", str(script)],
                cwd=str(REPO_ROOT),
                capture_output=True,
                text=True,
                encoding="utf-8",
                errors="replace",
                timeout=15,
            )
            self.assertEqual(proc.returncode, 0, f"`bash -n {script.name}` failed:\n{proc.stderr}")

    def test_gdm_extension_logon_sprites_and_brand_zh_symmetry(self) -> None:
        # 1. Immutable stock gresource backup guard preserved
        self.assertIn('BACKUP="${GRES}.aero7-backup"', self.install_text)
        self.assertIn('if [[ ! -f "${BACKUP}" ]]; then', self.install_text)
        self.assertIn('cp -a "${GRES}" "${BACKUP}"', self.install_text)
        self.assertIn('install -m 0644 "${BACKUP}" "${GRES}"', self.uninstall_text)

        # 2. /usr/share/aero7-glass/{logon,atlas,msstyles}/ (0644 files, 0755 dirs) + user ~/.local/share/aero7-glass symmetry
        self.assertRegex(
            self.install_text,
            r'SYS_(?:LOGON|ASSET)_DIR="/usr/share/aero7-glass/(?:logon|\$\{_sys_sub\})"',
        )
        self.assertRegex(self.install_text, r'for _sys_sub in .*logon|SYS_LOGON_DIR=')
        self.assertRegex(self.install_text, r'find "\$\{SYS_(?:LOGON|ASSET)_DIR\}" -type f -exec chmod 0644 \{\} \+')
        self.assertRegex(self.install_text, r'find "\$\{SYS_(?:LOGON|ASSET)_DIR\}" -type d -exec chmod 0755 \{\} \+')
        self.assertIn("rm -rf /usr/share/aero7-glass/logon", self.uninstall_text)
        self.assertIn("rmdir /usr/share/aero7-glass", self.uninstall_text)
        self.assertIn('"${TARGET_HOME}/.local/share/aero7-glass"', self.install_text)
        self.assertIn('"${TARGET_HOME}/.local/share/aero7-glass"', self.uninstall_text)

        # 3. Localized Chinese brand watermark (aero7-logon-brand-zh.png) installed when present with 0644
        self.assertIn("/usr/share/backgrounds/aero7-glass/aero7-logon-brand-zh.png", self.install_text)
        self.assertIn("chmod 0644 /usr/share/backgrounds/aero7-glass/aero7-logon-brand-zh.png", self.install_text)
        self.assertIn("rm -rf /usr/share/backgrounds/aero7-glass", self.uninstall_text)

        # 4. System-level zero-privilege GDM extension (/usr/share/gnome-shell/extensions/aero7-logon@aero7-theme/)
        self.assertIn('GDM_EXT_UUID="aero7-logon@aero7-theme"', self.install_text)
        self.assertIn('GDM_EXT_SRC="${DIST_DIR}/logon-extension/${GDM_EXT_UUID}"', self.install_text)
        self.assertIn('GDM_EXT_DST="/usr/share/gnome-shell/extensions/${GDM_EXT_UUID}"', self.install_text)
        self.assertIn('find "${GDM_EXT_DST}" -type f -exec chmod 0644 {} +', self.install_text)
        self.assertIn("rm -rf /usr/share/gnome-shell/extensions/aero7-logon@aero7-theme", self.uninstall_text)

    def test_dconf_gdm_dropin_keys_and_cleanup(self) -> None:
        # Must write /etc/dconf/db/gdm.d/99-aero7-glass with both sections and run dconf update
        self.assertIn("/etc/dconf/db/gdm.d/99-aero7-glass", self.install_text)
        self.assertIn("[org/gnome/login-screen]", self.install_text)
        self.assertIn("logo='${GDM_BRAND_LOGO}'", self.install_text)
        self.assertIn("[org/gnome/shell]", self.install_text)
        self.assertIn("disable-user-extensions=false", self.install_text)
        self.assertIn("enabled-extensions=['aero7-logon@aero7-theme']", self.install_text)
        self.assertIn("dconf update", self.install_text)

        # Locale detection prioritizes zh_* / zh-* -> aero7-logon-brand-zh.png
        self.assertRegex(self.install_text, r"zh_\*.*aero7-logon-brand-zh\.png")

        # Uninstall must remove 99-aero7-glass and refresh dconf update
        self.assertIn("rm -f /etc/dconf/db/gdm.d/99-aero7-glass", self.uninstall_text)
        self.assertIn("dconf update", self.uninstall_text)

    def test_locale_brand_selection_behavior_in_bash(self) -> None:
        bash = _find_bash()
        if bash is None:
            self.skipTest("bash not available for behavioral locale check")

        with tempfile.TemporaryDirectory(prefix="aero7_m11_dconf_") as td:
            bg = Path(td)
            (bg / "aero7-logon-brand.png").write_bytes(b"en")
            (bg / "aero7-logon-brand-zh.png").write_bytes(b"zh")
            bg_posix = bg.as_posix()

            script = (
                "set -euo pipefail\n"
                'GDM_SYS_LOCALE="$1"\n'
                f'BG="{bg_posix}"\n'
                'GDM_BRAND_LOGO=""\n'
                'if [[ "${GDM_SYS_LOCALE}" == zh_* || "${GDM_SYS_LOCALE}" == zh-* ]] && [[ -f "${BG}/aero7-logon-brand-zh.png" ]]; then\n'
                '  GDM_BRAND_LOGO="/usr/share/backgrounds/aero7-glass/aero7-logon-brand-zh.png"\n'
                'elif [[ -f "${BG}/aero7-logon-brand.png" ]]; then\n'
                '  GDM_BRAND_LOGO="/usr/share/backgrounds/aero7-glass/aero7-logon-brand.png"\n'
                "fi\n"
                'printf "%s" "${GDM_BRAND_LOGO}"\n'
            )

            zh_out = subprocess.check_output([bash, "-c", script, "_", "zh_CN.UTF-8"], text=True, timeout=10)
            en_out = subprocess.check_output([bash, "-c", script, "_", "en_US.UTF-8"], text=True, timeout=10)
            self.assertEqual(zh_out, "/usr/share/backgrounds/aero7-glass/aero7-logon-brand-zh.png")
            self.assertEqual(en_out, "/usr/share/backgrounds/aero7-glass/aero7-logon-brand.png")


class TestM11CleanroomPackagingAndRpmSpec(unittest.TestCase):
    """Validates clean-room packaging (`build_release.py`) and RPM spec (`aero7-glass-suite.spec`) for M11."""

    def test_rpm_spec_includes_logon_extension_and_logon_assets_safely(self) -> None:
        raw = RPM_SPEC.read_bytes()
        self.assertNotIn(b"\r\n", raw, "packaging/aero7-glass-suite.spec must use pure Unix LF")
        spec = raw.decode("utf-8")

        self.assertRegex(spec, r"for opt_dir in logon-extension logon(?:\s+atlas)?(?:\s+fontconfig)?; do")
        self.assertIn('if [ -d "${opt_dir}" ]; then', spec)
        self.assertIn("aero7-logon@aero7-theme", spec)
        self.assertIn("Recommends:     dconf", spec)
        self.assertNotIn("glib-compile-resources", spec, "RPM spec must never patch GDM gresource at RPM install time")

    def test_cleanroom_verifier_validates_and_guards_logon_extension_and_sprites(self) -> None:
        rel_mod = _load_module("aero7_m11_release_mod", RELEASE_PY)

        with tempfile.TemporaryDirectory(prefix="aero7_m11_pkg_") as td:
            root = Path(td)
            base = root / "base"
            rel_mod.run_cleanroom_build(base, repo_root=REPO_ROOT)
            rel_mod.attach_release_docs(base, repo_root=REPO_ROOT)

            # Positive case: attach valid zero-privilege GDM extension + allowlisted open-source logon/ sprites + zh brand
            good = root / "good"
            shutil.copytree(base, good)
            logon_ext = good / "logon-extension" / "aero7-logon@aero7-theme"
            logon_ext.mkdir(parents=True, exist_ok=True)
            core_bytes = b"export class Win7LogonEngine {}\n"
            (logon_ext / "logonCore.js").write_bytes(core_bytes)
            (logon_ext / "extension.js").write_bytes(b"import { Win7LogonEngine } from './logonCore.js';\n")
            (logon_ext / "stylesheet.css").write_bytes(b".aero7-logon-dialog { background-color: transparent; }\n")
            (logon_ext / "metadata.json").write_bytes(
                json.dumps(
                    {
                        "uuid": "aero7-logon@aero7-theme",
                        "name": "Aero7 LogonUI (GDM)",
                        "shell-version": ["47", "48", "49"],
                        "session-modes": ["gdm"],
                    },
                    indent=2,
                ).encode("utf-8")
                + b"\n"
            )
            (good / "extension" / "aero7-glass@aero7-theme" / "modules" / "logonCore.js").write_bytes(core_bytes)

            logon_dir = good / "logon"
            logon_dir.mkdir(parents=True, exist_ok=True)
            (logon_dir / "avatar-frame-125.png").write_bytes(_make_minimal_png(238, 238))
            (logon_dir / "tile-frame-normal.png").write_bytes(_make_minimal_png(100, 100))
            (logon_dir / "glyph-a11y.svg").write_bytes(b'<svg xmlns="http://www.w3.org/2000/svg" width="24" height="24"/>\n')
            (good / "wallpapers" / "aero7-logon-brand-zh.png").write_bytes(_make_minimal_png(438, 63))

            rep_good = rel_mod.verify_cleanroom_tree(good, manifest_path=MANIFEST_PATH)
            self.assertTrue(rep_good.ok, f"Valid M11 clean-room tree failed: {rep_good.errors}")
            self.assertTrue(rep_good.logon_extension_verified)
            self.assertGreaterEqual(rep_good.logon_sprite_files_verified, 3)

            # Verify tarball packs new directories cleanly with 0644/0755 modes
            tar_path = root / "m11-test.tar.gz"
            rel_mod.create_release_tarball(good, tar_path, top_name="aero7-glass-suite-1.5.0")
            with tarfile.open(tar_path, "r:gz") as tf:
                names = set(tf.getnames())
            self.assertIn("aero7-glass-suite-1.5.0/logon-extension/aero7-logon@aero7-theme/metadata.json", names)
            self.assertIn("aero7-glass-suite-1.5.0/extension/aero7-glass@aero7-theme/modules/logonCore.js", names)
            self.assertIn("aero7-glass-suite-1.5.0/logon/avatar-frame-125.png", names)
            self.assertIn("aero7-glass-suite-1.5.0/wallpapers/aero7-logon-brand-zh.png", names)

            # Negative 1: GDM extension requesting 'user' session-mode must be rejected
            bad_mode = root / "bad_mode"
            shutil.copytree(good, bad_mode)
            (bad_mode / "logon-extension" / "aero7-logon@aero7-theme" / "metadata.json").write_bytes(
                json.dumps(
                    {
                        "uuid": "aero7-logon@aero7-theme",
                        "shell-version": ["47", "48", "49"],
                        "session-modes": ["user", "gdm"],
                    }
                ).encode("utf-8")
                + b"\n"
            )
            rep_mode = rel_mod.verify_cleanroom_tree(bad_mode, manifest_path=MANIFEST_PATH)
            self.assertFalse(rep_mode.ok)
            self.assertTrue(any("session-modes" in e for e in rep_mode.errors))

            # Negative 2: Out-of-sync logonCore.js must be rejected
            bad_sync = root / "bad_sync"
            shutil.copytree(good, bad_sync)
            (bad_sync / "extension" / "aero7-glass@aero7-theme" / "modules" / "logonCore.js").write_bytes(b"// stale\n")
            rep_sync = rel_mod.verify_cleanroom_tree(bad_sync, manifest_path=MANIFEST_PATH)
            self.assertFalse(rep_sync.ok)
            self.assertTrue(any("logonCore.js" in e for e in rep_sync.errors))

            # Negative 3: Unauthorized PNG inside logon/ (copyright leak guard) must be rejected
            bad_png = root / "bad_png"
            shutil.copytree(good, bad_png)
            (bad_png / "logon" / "authui-raw-12238.png").write_bytes(_make_minimal_png(238, 238))
            rep_png = rel_mod.verify_cleanroom_tree(bad_png, manifest_path=MANIFEST_PATH)
            self.assertFalse(rep_png.ok)
            self.assertTrue(any("Unauthorized PNG" in e for e in rep_png.errors))

            # Negative 4: Wrong dimensions on allowlisted logon sprite PNG must be rejected
            bad_dim = root / "bad_dim"
            shutil.copytree(good, bad_dim)
            (bad_dim / "logon" / "avatar-frame-125.png").write_bytes(_make_minimal_png(64, 64))
            rep_dim = rel_mod.verify_cleanroom_tree(bad_dim, manifest_path=MANIFEST_PATH)
            self.assertFalse(rep_dim.ok)
            self.assertTrue(any("Unexpected logon sprite dimensions" in e for e in rep_dim.errors))

            # Negative 5: Leaked private Win7 VM IP (192.168.10.251) must be rejected
            bad_ip = root / "bad_ip"
            shutil.copytree(good, bad_ip)
            (bad_ip / "logon-extension" / "aero7-logon@aero7-theme" / "stylesheet.css").write_bytes(
                b"/* host 192.168.10.251 */\n"
            )
            rep_ip = rel_mod.verify_cleanroom_tree(bad_ip, manifest_path=MANIFEST_PATH)
            self.assertFalse(rep_ip.ok)
            self.assertTrue(any("192.168.10.251" in e or "Win7" in e for e in rep_ip.errors))


class TestM11LogonCoreAndStCssCompliance(unittest.TestCase):
    """Cross-track regression guards for GNOME 49 St CSS single-shadow and GDM async user-list safety."""

    def test_zero_multi_value_st_css_shadows_in_logon_and_gdm(self) -> None:
        shadow_re = re.compile(r"(box-shadow|text-shadow)\s*:\s*([^;'\"}\n]+)")
        color_re = re.compile(r"rgba?\([^)]*\)")
        targets = [
            REPO_ROOT / "src" / "logon" / "logonCore.js",
            REPO_ROOT / "src" / "logon" / "stylesheet.css",
            REPO_ROOT / "src" / "gdm" / "gdm-overlay.css.tmpl",
            REPO_ROOT / "src" / "themes" / "gnome-shell" / "gnome-shell.css.tmpl",
        ]
        offenders: list[str] = []
        for path in targets:
            self.assertTrue(path.is_file(), f"Missing {path}")
            self.assertNotIn(b"\r\n", path.read_bytes(), f"CRLF detected in {path.name}")
            for lineno, line in enumerate(path.read_text(encoding="utf-8").splitlines(), 1):
                for m in shadow_re.finditer(line):
                    stripped = color_re.sub("COLOR", m.group(2))
                    if "," in stripped:
                        offenders.append(f"{path.relative_to(REPO_ROOT)}:{lineno}: {m.group(0)}")
        self.assertEqual(offenders, [], "GNOME 49 St CSS rejects comma-separated shadows:\n" + "\n".join(offenders))

    def test_gdm_user_wall_async_loading_guard_present(self) -> None:
        logon_dir = REPO_ROOT / "src" / "logon"
        text = "\n".join(p.read_text(encoding="utf-8") for p in sorted(logon_dir.glob("logon*.js")))
        self.assertIn("_unhideStockActor(actor)", text)
        self.assertIn("_unhideStockActor(dialog._userList)", text)
        self.assertIn("_unhideStockActor(dialog._notListedButton)", text)

    def test_zero_negative_margins_and_invalid_st_background_props(self) -> None:
        """Guards against GNOME 49 StThemeNode uint32 underflow (negative margin) and unsupported bg props."""
        targets = [
            REPO_ROOT / "src" / "logon" / "logonCore.js",
            REPO_ROOT / "src" / "logon" / "stylesheet.css",
            REPO_ROOT / "src" / "gdm" / "gdm-overlay.css.tmpl",
            REPO_ROOT / "src" / "themes" / "gnome-shell" / "gnome-shell.css.tmpl",
        ]
        bad_patterns = (
            (re.compile(r"margin-(?:top|bottom|left|right)\s*:\s*-"), "negative St margin underflows uint32 in GNOME 49"),
            (re.compile(r"background-size\s*:[^;'\"}\n]*%"), "percentage background-size unsupported by StThemeNode"),
            (re.compile(r"background-position\s*:"), "background-position keyword unsupported by StThemeNode"),
        )
        offenders: list[str] = []
        for path in targets:
            for lineno, line in enumerate(path.read_text(encoding="utf-8").splitlines(), 1):
                for pat, reason in bad_patterns:
                    if pat.search(line):
                        offenders.append(f"{path.relative_to(REPO_ROOT)}:{lineno}: {reason} -> {line.strip()}")
        self.assertEqual(offenders, [], "Invalid GNOME 49 St CSS detected:\n" + "\n".join(offenders))

    def test_win7_authui_power_sprite_ids_and_other_user_ux_contract(self) -> None:
        """Verifies official authui.dll UIFILE #12400 power split IDs and Win7 Switch/Other User UX."""
        conv_mod = _load_module("aero7_m11_conv_mod", SRC_DIR / "tools" / "win_asset_converter.py")
        sprite_map = dict(conv_mod.WINDOWS_LOGON_SPRITE_MAP)
        self.assertEqual(sprite_map.get("power-main-normal.png"), 12296)
        self.assertEqual(sprite_map.get("power-main-hover.png"), 12293)
        self.assertEqual(sprite_map.get("power-main-focus.png"), 12294)
        self.assertEqual(sprite_map.get("power-main-pressed.png"), 12295)
        self.assertEqual(sprite_map.get("power-arrow-normal.png"), 12302)
        self.assertEqual(sprite_map.get("power-arrow-hover.png"), 12299)
        self.assertEqual(sprite_map.get("power-arrow-focus.png"), 12300)
        self.assertEqual(sprite_map.get("power-arrow-pressed.png"), 12301)
        self.assertEqual(sprite_map.get("btn-glass-normal.png"), 12263)
        self.assertEqual(sprite_map.get("btn-glass-hover-focus.png"), 12261)
        self.assertEqual(sprite_map.get("tile-frame-selected.png"), 12234)
        self.assertEqual(sprite_map.get("orb-arrow-normal.png"), 12291)
        self.assertEqual(sprite_map.get("orb-arrow-hover.png"), 12289)
        self.assertEqual(sprite_map.get("orb-arrow-pressed.png"), 12290)
        self.assertEqual(sprite_map.get("edit-normal.png"), 11003)
        self.assertEqual(sprite_map.get("edit-hover.png"), 11002)
        self.assertEqual(sprite_map.get("edit-focus.png"), 11001)
        self.assertEqual(sprite_map.get("edit-disabled.png"), 11000)

        logon_dir = REPO_ROOT / "src" / "logon"
        core = "\n".join(p.read_text(encoding="utf-8") for p in sorted(logon_dir.glob("logon*.js")))
        self.assertIn("drawNineSliceSurface(", core)
        self.assertIn("paintWin7EditBox(", core)
        self.assertIn("wrapWin7EditFrame(", core)
        self.assertIn("buildCapsLockBalloon(", core)
        self.assertIn("paintWarningGlyph(", core)
        self.assertIn("orb-arrow-normal.png", core)
        self.assertIn("buildOtherUserForm(", core)
        self.assertIn("submitOtherUserForm(", core)
        self.assertIn("empty: isOther", core)
        self.assertIn("empty: isOtherTile", core)
        self.assertIn("_t('switchUser')", core)
        self.assertIn("aero7-win32-logon-menu", core)
        # M11.5 Round 2: 1px crisp blinking caret (530ms), unscaled 9-slice edit frame, Lock Screen 96-DPI geometry
        self.assertIn("caret-size: 1px;", core)
        self.assertIn("startCaretBlink(", core)
        self.assertIn("stopCaretBlink(", core)
        self.assertIn("paintWin7CaretOverlay(", core)
        self.assertIn("get_cursor_rect", core)
        self.assertIn("set_cursor_size(1)", core)
        self.assertIn("scaleSlices: false", core)
        self.assertIn("authPrompt._entryArea.x_expand = false;", core)
        self.assertIn("switchMinW: _clamp(px(116)", core)
        self.assertIn("switchHeight: _clamp(px(28.8)", core)
        for css_rel in ("src/themes/gnome-shell/_logon-shared.css.tmpl", "src/logon/stylesheet.css"):
            css_txt = (REPO_ROOT / css_rel).read_text(encoding="utf-8")
            self.assertIn("caret-size: 1px", css_txt, f"Missing 1px caret-size in {css_rel}")


if __name__ == "__main__":
    unittest.main()
