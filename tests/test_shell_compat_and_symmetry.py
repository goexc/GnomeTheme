#!/usr/bin/env python3
"""
GNOME 47-49 Shell extension API compatibility guards & install.sh / uninstall.sh
static bidirectional symmetry regression tests.
"""

from __future__ import annotations

import ast
import json
import re
import shutil
import subprocess
import unittest
import xml.etree.ElementTree as ET
from collections import Counter
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]
SRC_DIR = REPO_ROOT / "src"
EXT_DIR = SRC_DIR / "extension"
INSTALL_SH = SRC_DIR / "scripts" / "install.sh"
UNINSTALL_SH = SRC_DIR / "scripts" / "uninstall.sh"
PACKAGING_DIR = REPO_ROOT / "packaging"
BUILD_RPM_SH = PACKAGING_DIR / "build_rpm.sh"
RPM_SPEC_FILE = PACKAGING_DIR / "aero7-glass-suite.spec"
PACKAGING_README = PACKAGING_DIR / "README.md"
SHUTDOWN_PY = SRC_DIR / "apps" / "shutdown" / "aero7_shutdown.py"
SHUTDOWN_CSS = SRC_DIR / "apps" / "shutdown" / "shutdown.css"


def _find_bash_executable() -> str | None:
    """Locate bash across Linux/macOS PATH or Git-for-Windows installations."""
    found = shutil.which("bash")
    if found:
        return found
    git_bin = shutil.which("git")
    candidates: list[Path] = []
    if git_bin:
        git_root = Path(git_bin).resolve().parents[1]
        candidates.extend([git_root / "bin" / "bash.exe", git_root / "usr" / "bin" / "bash.exe"])
    candidates.extend([
        Path("C:/Program Files/Git/bin/bash.exe"),
        Path("C:/Program Files/Git/usr/bin/bash.exe"),
        Path("D:/Program Files/Git/bin/bash.exe"),
        Path("D:/Program Files/Git/usr/bin/bash.exe"),
    ])
    for cand in candidates:
        if cand.is_file():
            return str(cand)
    return None


def _strip_js_comments(source: str) -> str:
    """Remove // line comments and /* ... */ block comments while preserving line numbers."""
    out: list[str] = []
    i = 0
    n = len(source)
    in_str: str | None = None
    while i < n:
        ch = source[i]
        nxt = source[i + 1] if i + 1 < n else ""
        if in_str is not None:
            out.append(ch)
            if ch == "\\" and i + 1 < n:
                out.append(nxt)
                i += 2
                continue
            if ch == in_str:
                in_str = None
            i += 1
            continue
        if ch in ("'", '"', "`"):
            in_str = ch
            out.append(ch)
            i += 1
            continue
        if ch == "/" and nxt == "/":
            i += 2
            while i < n and source[i] != "\n":
                i += 1
            continue
        if ch == "/" and nxt == "*":
            i += 2
            while i < n:
                if source[i] == "*" and i + 1 < n and source[i + 1] == "/":
                    i += 2
                    break
                if source[i] == "\n":
                    out.append("\n")
                i += 1
            continue
        out.append(ch)
        i += 1
    return "".join(out)


def _extract_js_method(source: str, method_name: str) -> str | None:
    """Return brace-enclosed JS class method body for `method_name` from comment-stripped source."""
    match = re.search(rf"(?m)^\s+{re.escape(method_name)}\s*\([^)]*\)\s*\{{", source)
    if not match:
        return None
    start = match.end() - 1
    depth = 0
    idx = start
    while idx < len(source):
        ch = source[idx]
        if ch == "{":
            depth += 1
        elif ch == "}":
            depth -= 1
            if depth == 0:
                return source[start : idx + 1]
        idx += 1
    return None


def _extract_install_desktop_and_bins(text: str) -> tuple[set[str], set[str]]:
    """Extract .desktop filenames and ~/.local/bin wrapper names installed by install.sh."""
    desktops: set[str] = set()
    bins: set[str] = set()

    # 1. Explicit install_aero_app "<sub" "<py>" "<bin_name>" "<desktop_id>"
    for m in re.finditer(
        r'^\s*install_aero_app\s+"([^"]+)"\s+"([^"]+)"\s+"([^"]+)"\s+"([^"]+)"',
        text,
        flags=re.MULTILINE,
    ):
        bins.add(m.group(3))
        desktops.add(f"{m.group(4)}.desktop")

    # 2. Explicit *_BIN="${TARGET_HOME}/.local/bin/<name>"
    for m in re.finditer(r'=\s*"\$\{TARGET_HOME\}/\.local/bin/([a-zA-Z0-9._-]+)"', text):
        bins.add(m.group(1))

    # 3. Explicit sed ... > "${APPS_DIR}/<name>.desktop"
    for m in re.finditer(r'>\s*"\$\{APPS_DIR\}/([a-zA-Z0-9._-]+\.desktop)"', text):
        desktops.add(m.group(1))

    return desktops, bins


def _extract_install_user_dirs(text: str) -> set[str]:
    """Dynamically extract user-home artifact directories/files installed by install.sh."""
    targets: set[str] = set()
    # Direct leaf artifact paths under ${TARGET_HOME} (themes, icons, backgrounds, fonts, sounds, avatars, ext, apps, autostart)
    for m in re.finditer(
        r'"(\$\{TARGET_HOME\}/(?:'
        r'\.themes/[A-Za-z0-9._-]+'
        r'|\.icons/[A-Za-z0-9._-]+'
        r'|\.local/share/(?:icons|backgrounds|fonts|sounds)/[A-Za-z0-9._-]+'
        r'|\.local/share/gnome-shell/extensions/\$\{EXT_UUID\}'
        r'|\.local/share/aero7-[A-Za-z0-9._-]+'
        r'|\.config/autostart/[A-Za-z0-9._-]+\.desktop'
        r'))"',
        text,
    ):
        targets.add(m.group(1))
    return targets


def _extract_uninstall_rm_paths(text: str) -> list[str]:
    """Extract all quoted target paths passed to `rm -rf` blocks in uninstall.sh."""
    paths: list[str] = []
    m = re.search(r"rm\s+-rf\s+\\\n((?:\s+\"[^\"]+\"(?:\s*\\)?\n?)+)", text)
    if m:
        paths.extend(re.findall(r'"([^"]+)"', m.group(1)))
    return paths


def _extract_gsettings_set_pairs(text: str) -> set[tuple[str, str]]:
    """Extract (schema, key) pairs modified via `gsettings set` in install.sh."""
    pairs: set[tuple[str, str]] = set()
    # Shell calls: gsettings [--schemadir ...] set <schema> <key> ...
    for m in re.finditer(
        r"gsettings\s+(?:--schemadir\s+\S+\s+)?set\s+([a-z0-9.-]+)\s+([a-z0-9-]+)",
        text,
    ):
        pairs.add((m.group(1), m.group(2)))
    # Embedded Python helpers: gset_cmd(["set", "<schema>", "<key>", ...])
    for m in re.finditer(
        r'gset_cmd\(\[\s*"set"\s*,\s*"([a-z0-9.-]+)"\s*,\s*"([a-z0-9-]+)"',
        text,
    ):
        pairs.add((m.group(1), m.group(2)))
    return pairs


def _extract_gsettings_reset_pairs(text: str) -> set[tuple[str, str]]:
    """Extract (schema, key) pairs reset via `gsettings reset` in uninstall.sh."""
    pairs: set[tuple[str, str]] = set()
    for m in re.finditer(
        r"gsettings\s+(?:--schemadir\s+\S+\s+)?reset\s+([a-z0-9.-]+)\s+([a-z0-9-]+)",
        text,
    ):
        pairs.add((m.group(1), m.group(2)))
    return pairs


def _extract_mime_types(text: str) -> set[str]:
    """Extract MIME types registered/restored via `gio mime` (direct and loop-expanded)."""
    mimes: set[str] = set()
    for m in re.finditer(r"gio\s+mime\s+([a-z0-9.+-]+/[a-z0-9.+-]+)\s+", text):
        mimes.add(m.group(1))
    # Expand `for mt in <list>; do ... gio mime ${mt} ...`
    for m in re.finditer(r"for\s+mt\s+in\s+([^;]+);", text):
        for tok in m.group(1).split():
            if "/" in tok:
                mimes.add(tok.strip())
    return mimes


class TestGnome49ExtensionCompat(unittest.TestCase):
    """Static guards preventing GNOME 45-49 / Clutter-17 / Cogl-17 API regressions."""

    FORBIDDEN_APIS: tuple[tuple[str, str], ...] = (
        (r"\bClutter\.Point\b", "Clutter.Point removed in GNOME 49 (use Graphene.Point)"),
        (r"\bClutter\.Rect\b", "Clutter.Rect removed in Clutter-17 (use Graphene.Rect / Mtk.Rectangle)"),
        (r"\bClutter\.Size\b", "Clutter.Size removed in Clutter-17 (use Graphene.Size)"),
        (r"\bClutter\.Vertex\b", "Clutter.Vertex removed in Clutter-17 (use Graphene.Point3D)"),
        (r"\bClutter\.Container\b", "Clutter.Container removed in GNOME 46+"),
        (r"\.add_actor\s*\(", "Clutter.Actor.add_actor removed in GNOME 46+ (use add_child)"),
        (r"\.remove_actor\s*\(", "Clutter.Actor.remove_actor removed in GNOME 46+ (use remove_child)"),
        (r"\bMeta\.Rectangle\b", "Meta.Rectangle removed in GNOME 46+ (use Mtk.Rectangle)"),
        (r"\bSt\.IconType\b", "St.IconType removed in legacy GNOME Shell"),
        (r"\bClutter\.Gravity\b", "Clutter.Gravity removed in legacy Clutter"),
        (r"\bClutter\.Texture\b", "Clutter.Texture removed in legacy Clutter"),
        (r"\bimports\.", "Legacy pre-ESM `imports.*` syntax forbidden in GNOME 45+"),
        (r"\bExtensionUtils\b", "Legacy pre-ESM ExtensionUtils forbidden in GNOME 45+"),
        (r"\bMainloop\b", "Legacy `Mainloop` module forbidden (use GLib.timeout_add / idle_add)"),
        (r"\bTweener\b", "Legacy `Tweener` module forbidden (use actor.ease)"),
    )

    def test_no_removed_gnome49_apis_in_extension_js(self) -> None:
        js_files = sorted(EXT_DIR.rglob("*.js"))
        self.assertGreater(len(js_files), 0, "No JS files found under src/extension/")

        violations: list[str] = []
        for jf in js_files:
            stripped = _strip_js_comments(jf.read_text(encoding="utf-8"))
            rel = jf.relative_to(REPO_ROOT).as_posix()
            for pattern, reason in self.FORBIDDEN_APIS:
                for m in re.finditer(pattern, stripped):
                    lineno = stripped[: m.start()].count("\n") + 1
                    violations.append(f"{rel}:{lineno}: {reason} (matched `{m.group(0)}`)")

        self.assertEqual(
            violations,
            [],
            "Detected removed/legacy GNOME Shell APIs:\n  - " + "\n  - ".join(violations),
        )

    def test_glass_shader_guards_cogl_shader_type(self) -> None:
        shader_js = EXT_DIR / "modules" / "glassShader.js"
        stripped = _strip_js_comments(shader_js.read_text(encoding="utf-8"))
        for lineno, line in enumerate(stripped.splitlines(), 1):
            if "Clutter.ShaderType" in line:
                self.assertIn(
                    "Cogl.ShaderType",
                    line,
                    f"glassShader.js:{lineno} uses Clutter.ShaderType without Cogl.ShaderType guard",
                )

    def test_i18n_js_is_strictly_glib_only(self) -> None:
        i18n_js = EXT_DIR / "modules" / "i18n.js"
        text = i18n_js.read_text(encoding="utf-8")
        imports = re.findall(r"^\s*import\s+.*?from\s+['\"]([^'\"]+)['\"]", text, flags=re.MULTILINE)
        self.assertEqual(
            imports,
            ["gi://GLib"],
            f"modules/i18n.js must stay strictly GLib-only for dual Shell/GTK4 prefs context; got {imports}",
        )

    def test_prefs_js_does_not_import_shell_compositor(self) -> None:
        prefs_js = EXT_DIR / "prefs.js"
        text = prefs_js.read_text(encoding="utf-8")
        imports = re.findall(r"^\s*import\s+.*?from\s+['\"]([^'\"]+)['\"]", text, flags=re.MULTILINE)
        forbidden_prefixes = (
            "gi://St",
            "gi://Shell",
            "gi://Meta",
            "gi://Clutter",
            "gi://Cogl",
            "resource:///org/gnome/shell/",
        )
        bad = [imp for imp in imports if imp.startswith(forbidden_prefixes)]
        self.assertEqual(
            bad,
            [],
            f"prefs.js runs in GTK4 process and must not import Shell compositor modules: {bad}",
        )

    def test_metadata_and_gschema_key_integrity(self) -> None:
        meta = json.loads((EXT_DIR / "metadata.json").read_text(encoding="utf-8"))
        for ver in ("47", "48", "49"):
            self.assertIn(ver, meta.get("shell-version", []), f"metadata.json missing shell-version {ver}")

        schema_xml = EXT_DIR / "schemas" / "org.gnome.shell.extensions.aero7-glass.gschema.xml"
        root = ET.parse(schema_xml).getroot()
        schema_el = root.find("schema")
        self.assertIsNotNone(schema_el)
        self.assertEqual(schema_el.attrib.get("id"), meta.get("settings-schema"))

        schema_keys = {el.attrib["name"] for el in schema_el.findall("key")}
        self.assertGreaterEqual(len(schema_keys), 30)

        # Verify all `this._settings` / `settings` GSettings key accesses resolve to declared schema keys
        own_settings_rx = re.compile(
            r"(?:this\._settings|\bsettings)\.(?:get_boolean|get_int|get_double|get_string|get_strv"
            r"|set_boolean|set_int|set_double|set_string|set_strv|bind)\s*\(\s*['\"]([a-z0-9-]+)['\"]"
        )
        keybinding_rx = re.compile(r"addKeybinding\s*\(\s*['\"]([a-z0-9-]+)['\"]")
        missing: list[str] = []
        for jf in sorted(EXT_DIR.rglob("*.js")):
            stripped = _strip_js_comments(jf.read_text(encoding="utf-8"))
            rel = jf.relative_to(REPO_ROOT).as_posix()
            for rx in (own_settings_rx, keybinding_rx):
                for m in rx.finditer(stripped):
                    key = m.group(1)
                    if key not in schema_keys:
                        missing.append(f"{rel}: unknown key '{key}'")

        self.assertEqual(missing, [], "Unknown extension GSettings keys:\n  " + "\n  ".join(missing))

    def test_extension_disable_destroys_all_created_managers(self) -> None:
        ext_text = _strip_js_comments((EXT_DIR / "extension.js").read_text(encoding="utf-8"))
        enable_match = re.search(r"enable\s*\(\)\s*\{(.*?)\n    \}", ext_text, flags=re.DOTALL)
        disable_match = re.search(r"disable\s*\(\)\s*\{(.*?)\n    \}", ext_text, flags=re.DOTALL)
        self.assertIsNotNone(enable_match, "extension.js missing enable()")
        self.assertIsNotNone(disable_match, "extension.js missing disable()")

        enable_body = enable_match.group(1)
        disable_body = disable_match.group(1)

        created_managers = set(re.findall(r"this\.(_[a-zA-Z0-9]+)\s*=\s*new\s+Aero", enable_body))
        self.assertGreaterEqual(len(created_managers), 8)
        for mgr in sorted(created_managers):
            self.assertIn(
                f"this.{mgr}?.destroy()",
                disable_body,
                f"extension.js disable() must destroy manager `{mgr}`",
            )
        self.assertIn("disconnect(this._settingsSignalId)", disable_body)

    def test_start_menu_no_undefined_large_scale_and_open_rollback_guard(self) -> None:
        """M8.0 / M8.5: startMenu.js must not reference undefined `largeScale` and open() must roll back on error."""
        start_menu_js = EXT_DIR / "modules" / "startMenu.js"
        stripped = _strip_js_comments(start_menu_js.read_text(encoding="utf-8"))

        self.assertIsNone(
            re.search(r"\blargeScale\b", stripped),
            "startMenu.js must not contain undefined variable `largeScale`",
        )

        open_body = _extract_js_method(stripped, "open")
        self.assertIsNotNone(open_body, "startMenu.js missing open() method")
        assert open_body is not None

        build_guard = None
        for m in re.finditer(
            r"\btry\s*\{(?P<try_blk>[^{}]*)\}\s*catch\s*\([^)]*\)\s*\{(?P<catch_blk>[^{}]*)\}",
            open_body,
            flags=re.DOTALL,
        ):
            if "this._buildMenu(" in m.group("try_blk"):
                build_guard = m
                break
        self.assertIsNotNone(
            build_guard,
            "startMenu.js open() must wrap this._buildMenu() in a try/catch rollback block",
        )
        assert build_guard is not None
        self.assertIn("this.close(true)", build_guard.group("catch_blk"))

    def test_v13_unlock_dialog_session_mode_isolation_contract(self) -> None:
        """M9.6 forward-compatible guard: if metadata.json enables unlock-dialog, extension.js must isolate desktop modules."""
        meta = json.loads((EXT_DIR / "metadata.json").read_text(encoding="utf-8"))
        lock_js = EXT_DIR / "modules" / "lockScreenStyle.js"
        self.assertTrue(lock_js.is_file(), "Missing modules/lockScreenStyle.js")
        self.assertIn("destroy(", _strip_js_comments(lock_js.read_text(encoding="utf-8")))

        session_modes = meta.get("session-modes", [])
        if "unlock-dialog" in session_modes:
            self.assertIn("user", session_modes, "session-modes with unlock-dialog must also include 'user'")
            ext_stripped = _strip_js_comments((EXT_DIR / "extension.js").read_text(encoding="utf-8"))
            self.assertRegex(
                ext_stripped,
                r"sessionMode|currentMode|unlock-dialog",
                "extension.js must branch on session mode when 'unlock-dialog' is enabled in metadata.json",
            )
            enable_match = re.search(r"enable\s*\(\)\s*\{(.*?)\n    \}", ext_stripped, flags=re.DOTALL)
            self.assertIsNotNone(enable_match)
            assert enable_match is not None
            enable_body = enable_match.group(1)
            self.assertIn("AeroLockScreenStyler", enable_body)
            self.assertRegex(
                enable_body,
                r"if\s*\([^)]*(?:unlock-dialog|sessionMode|currentMode|isLock|isUnlock)[^)]*\)",
                "extension.js enable() must guard desktop modules from starting in unlock-dialog mode",
            )


class TestInstallUninstallSymmetry(unittest.TestCase):
    """Static bidirectional symmetry audit between src/scripts/install.sh and uninstall.sh."""

    @classmethod
    def setUpClass(cls) -> None:
        cls.install_text = INSTALL_SH.read_text(encoding="utf-8")
        cls.uninstall_text = UNINSTALL_SH.read_text(encoding="utf-8")
        cls.uninstall_rm_paths = _extract_uninstall_rm_paths(cls.uninstall_text)

    def test_installed_directories_and_assets_removed_symmetrically(self) -> None:
        # Every user-home directory / artifact created by install.sh must be removed or restored by uninstall.sh
        installed_targets = _extract_install_user_dirs(self.install_text)
        self.assertGreaterEqual(len(installed_targets), 12)
        rm_set = set(self.uninstall_rm_paths)
        missing_in_uninstall = sorted(installed_targets - rm_set)
        self.assertEqual(
            missing_in_uninstall,
            [],
            f"uninstall.sh does not remove installed paths: {missing_in_uninstall}",
        )
        # Also verify gtk-4.0/gtk.css backup & restore symmetry
        self.assertIn("gtk.css.aero7-backup", self.install_text)
        self.assertIn("gtk.css.aero7-backup", self.uninstall_text)
        self.assertIn('rm -f "${TARGET_HOME}/.config/gtk-4.0/gtk.css"', self.uninstall_text)

    def test_desktop_files_match_src_install_and_uninstall(self) -> None:
        src_desktops = {
            p.name.replace(".desktop.tmpl", ".desktop")
            for p in SRC_DIR.rglob("*.desktop.tmpl")
        }
        install_desktops, _ = _extract_install_desktop_and_bins(self.install_text)
        uninstall_desktops = {
            Path(p).name
            for p in self.uninstall_rm_paths
            if "/.local/share/applications/" in p and p.endswith(".desktop")
        }

        # Always strictly enforce org.aero7.Shutdown.desktop symmetry in install.sh & uninstall.sh
        self.assertIn("org.aero7.Shutdown.desktop", install_desktops)
        self.assertIn("org.aero7.Shutdown.desktop", uninstall_desktops)

        # Parallel Track C-1 compatibility: strictly require src template once src/apps/shutdown exists
        if (SRC_DIR / "apps" / "shutdown").is_dir():
            self.assertIn(
                "org.aero7.Shutdown.desktop",
                src_desktops,
                "src/apps/shutdown exists but org.aero7.Shutdown.desktop.tmpl is missing",
            )
            self.assertEqual(
                src_desktops,
                install_desktops,
                f"Mismatch between src *.desktop.tmpl ({sorted(src_desktops)}) and install.sh ({sorted(install_desktops)})",
            )
        else:
            expected_src = install_desktops - {"org.aero7.Shutdown.desktop"}
            self.assertEqual(
                src_desktops,
                expected_src,
                f"Mismatch between src *.desktop.tmpl ({sorted(src_desktops)}) and install.sh minus pending shutdown ({sorted(expected_src)})",
            )

        missing_uninstall = sorted(install_desktops - uninstall_desktops)
        self.assertEqual(
            missing_uninstall,
            [],
            f"Installed .desktop files missing from uninstall.sh: {missing_uninstall}",
        )

    def test_binary_wrappers_symmetry(self) -> None:
        _, install_bins = _extract_install_desktop_and_bins(self.install_text)
        uninstall_bins = {
            Path(p).name
            for p in self.uninstall_rm_paths
            if "/.local/bin/" in p
        }
        self.assertEqual(len(install_bins), 12, f"Expected 12 native app binaries in install.sh, got {sorted(install_bins)}")
        self.assertIn("aero7-shutdown", install_bins)
        self.assertIn("aero7-shutdown", uninstall_bins)
        self.assertIn("aero7-cmd", install_bins)
        self.assertIn("aero7-cmd", uninstall_bins)
        self.assertIn("aero7-fontview", install_bins)
        self.assertIn("aero7-fontview", uninstall_bins)
        self.assertEqual(
            install_bins,
            uninstall_bins,
            f"Binary wrapper asymmetry: only_in_install={sorted(install_bins - uninstall_bins)}, "
            f"only_in_uninstall={sorted(uninstall_bins - install_bins)}",
        )

    def test_aero7_shutdown_symmetry_defensive_guard_and_lf_syntax(self) -> None:
        """M7.5: aero7-shutdown install/uninstall must be 100% symmetric, LF-clean, and guarded by script existence."""
        self.assertRegex(
            self.install_text,
            r'install_aero_app\s+"shutdown"\s+"aero7_shutdown\.py"\s+"aero7-shutdown"\s+"org\.aero7\.Shutdown"',
        )
        self.assertIn('if [[ -f "${script}" ]]; then', self.install_text)
        self.assertIn('"${TARGET_HOME}/.local/bin/aero7-shutdown"', self.uninstall_text)
        self.assertIn('"${TARGET_HOME}/.local/share/applications/org.aero7.Shutdown.desktop"', self.uninstall_text)

        bash_bin = _find_bash_executable()
        for sh_path in (INSTALL_SH, UNINSTALL_SH):
            self.assertNotIn(b"\r\n", sh_path.read_bytes(), f"{sh_path.name} must use pure Unix LF")
            if bash_bin is not None:
                proc = subprocess.run(
                    [bash_bin, "-n", str(sh_path)],
                    cwd=str(REPO_ROOT),
                    capture_output=True,
                    text=True,
                    encoding="utf-8",
                    errors="replace",
                    timeout=15,
                )
                self.assertEqual(
                    proc.returncode,
                    0,
                    f"`bash -n {sh_path.name}` failed:\nSTDOUT:\n{proc.stdout}\nSTDERR:\n{proc.stderr}",
                )

    def test_fonts_and_sounds_install_uninstall_paths(self) -> None:
        self.assertIn('.local/share/fonts/aero7-win7', self.install_text)
        self.assertIn('.local/share/fonts/aero7-win7', self.uninstall_text)
        self.assertIn('.local/share/sounds/Aero7-Sounds', self.install_text)
        self.assertIn('.local/share/sounds/Aero7-Sounds', self.uninstall_text)
        self.assertIn('.config/autostart/aero7-login-sound.desktop', self.install_text)
        self.assertIn('.config/autostart/aero7-login-sound.desktop', self.uninstall_text)

    def test_v13_theme_wallpapers_logon_brand_and_seven_sound_schemes_symmetry(self) -> None:
        """M9.1 / M9.6: install.sh & uninstall.sh must symmetrically handle 7 themes, 7 sound schemes, and logon brand PNG."""
        # Wallpapers: recursive copy (supports themes/<theme_id>/ + aero7-logon-brand.png) and symmetric removal
        self.assertIn('rm -rf "${WALL_DIR}/themes"', self.install_text)
        self.assertIn('cp -r "${DIST_DIR}/wallpapers/." "${WALL_DIR}/"', self.install_text)
        self.assertNotIn('cp "${DIST_DIR}/wallpapers/"* "${WALL_DIR}/"', self.install_text)
        self.assertIn("${TARGET_HOME}/.local/share/backgrounds/aero7-glass", self.uninstall_rm_paths)

        # GDM system-wide lockscreen brand watermark symmetry
        self.assertIn("aero7-logon-brand.png", self.install_text)
        self.assertIn("/usr/share/backgrounds/aero7-glass/aero7-logon-brand.png", self.install_text)
        self.assertIn("rm -rf /usr/share/backgrounds/aero7-glass", self.uninstall_text)

        # Sound schemes: install.sh loops over all Aero7-Sounds*, uninstall.sh removes all 7 frozen schemes + wildcard sweep
        self.assertIn('for snd_src in "${DIST_DIR}/sounds"/Aero7-Sounds*; do', self.install_text)
        self.assertIn('rm -rf "${SOUNDS_ROOT}"/Aero7-Sounds*', self.install_text)
        frozen_schemes = (
            "Aero7-Sounds",
            "Aero7-Sounds-Cityscape",
            "Aero7-Sounds-Characters",
            "Aero7-Sounds-Landscape",
            "Aero7-Sounds-Garden",
            "Aero7-Sounds-Afternoon",
            "Aero7-Sounds-Calligraphy",
        )
        rm_set = set(self.uninstall_rm_paths)
        for scheme in frozen_schemes:
            self.assertIn(
                f'"${{TARGET_HOME}}/.local/share/sounds/{scheme}"'.strip('"'),
                rm_set,
                f"uninstall.sh missing explicit cleanup for sound scheme {scheme}",
            )
        self.assertIn('rm -rf "${TARGET_HOME}/.local/share/sounds"/Aero7-Sounds*', self.uninstall_text)

    def test_mime_handlers_symmetry(self) -> None:
        install_mimes = _extract_mime_types(self.install_text)
        uninstall_mimes = _extract_mime_types(self.uninstall_text)
        self.assertGreaterEqual(len(install_mimes), 13)
        self.assertEqual(
            install_mimes,
            uninstall_mimes,
            f"MIME handler asymmetry: missing_in_uninstall={sorted(install_mimes - uninstall_mimes)}, "
            f"extra_in_uninstall={sorted(uninstall_mimes - install_mimes)}",
        )

    def test_potplayer_optional_mime_flag_and_symmetry(self) -> None:
        """M5.3: --with-potplayer-mime / --restore-potplayer-mime stay opt-in, symmetric, and never delete potplayer-linux."""
        expected_video_mimes = ("video/mp4", "video/x-matroska", "video/webm", "video/x-msvideo")

        # install.sh: opt-in default off, CLI flag, desktop existence guard, 4 video MIMEs
        self.assertIn("WITH_POTPLAYER_MIME=0", self.install_text)
        self.assertIn("--with-potplayer-mime)", self.install_text)
        self.assertIn("[--with-potplayer-mime]", self.install_text)
        self.assertIn('if [[ -f "${APPS_DIR}/org.potplayer.Linux.desktop" ]]; then', self.install_text)
        self.assertIn("org.potplayer.Linux.desktop", self.install_text)
        for mt in expected_video_mimes:
            self.assertIn(mt, self.install_text)

        # uninstall.sh: symmetric opt-in flag, checks current default points to PotPlayer before restoring
        self.assertIn("RESTORE_POTPLAYER_MIME=0", self.uninstall_text)
        self.assertIn("--restore-potplayer-mime)", self.uninstall_text)
        self.assertIn("[--restore-potplayer-mime]", self.uninstall_text)
        self.assertIn("org.potplayer.Linux.desktop", self.uninstall_text)
        for mt in expected_video_mimes:
            self.assertIn(mt, self.uninstall_text)

        # Charter §3.6 / M5.3 independence boundary: Aero7 uninstall.sh must NEVER delete standalone potplayer-linux files
        potplayer_rm_hits = [p for p in self.uninstall_rm_paths if "potplayer" in p.lower()]
        self.assertEqual(
            potplayer_rm_hits,
            [],
            f"uninstall.sh must not remove standalone potplayer-linux files: {potplayer_rm_hits}",
        )

    def test_extension_enable_disable_symmetry(self) -> None:
        # Extensions disabled by install.sh must be re-enabled by uninstall.sh, and vice versa
        for stock_ext in (
            "background-logo@fedorahosted.org",
            "desktop-icons@gnome-shell-extensions.gcampax.github.com",
        ):
            self.assertIn(f"gnome-extensions disable {stock_ext}", self.install_text)
            self.assertIn(f"gnome-extensions enable {stock_ext}", self.uninstall_text)
        self.assertIn("gnome-extensions enable '${EXT_UUID}'", self.install_text)
        self.assertIn("gnome-extensions disable '${EXT_UUID}'", self.uninstall_text)

    def test_gdm_backup_and_restore_symmetry(self) -> None:
        # install.sh must never overwrite an existing stock .aero7-backup
        self.assertIn('if [[ ! -f "${BACKUP}" ]]; then', self.install_text)
        self.assertIn("/usr/share/backgrounds/aero7-glass", self.install_text)
        self.assertIn("/usr/share/icons/Aero7-Cursors", self.install_text)
        self.assertIn("cursor-theme='Aero7-Cursors'", self.install_text)
        self.assertIn("cursor-size=32", self.install_text)
        self.assertIn('install -m 0644 "${BACKUP}" "${GRES}"', self.uninstall_text)
        self.assertIn("rm -rf /usr/share/icons/Aero7-Cursors", self.uninstall_text)
        self.assertIn("rm -rf /usr/share/backgrounds/aero7-glass", self.uninstall_text)

    def test_gsettings_reset_symmetry(self) -> None:
        """Every GSettings key set by install.sh (except enabled-extensions managed via gnome-extensions) must be reset by uninstall.sh."""
        install_pairs = _extract_gsettings_set_pairs(self.install_text)
        uninstall_pairs = _extract_gsettings_reset_pairs(self.uninstall_text)
        # enabled-extensions is toggled symmetrically via `gnome-extensions disable/enable`
        install_pairs.discard(("org.gnome.shell", "enabled-extensions"))

        missing_resets = sorted(install_pairs - uninstall_pairs)
        self.assertEqual(
            missing_resets,
            [],
            "GSettings keys set in install.sh but NOT reset in uninstall.sh:\n  - "
            + "\n  - ".join(f"{s} {k}" for s, k in missing_resets),
        )

    def test_uninstall_has_no_duplicate_rm_entries(self) -> None:
        counts = Counter(self.uninstall_rm_paths)
        dups = sorted(p for p, c in counts.items() if c > 1)
        self.assertEqual(
            dups,
            [],
            f"Duplicate paths found in uninstall.sh `rm -rf` block: {dups}",
        )

    def test_uninstall_run_as_user_follows_charter_runuser_contract(self) -> None:
        """Charter §3.5: use `runuser -u ... env XDG_RUNTIME_DIR=... DBUS_SESSION_BUS_ADDRESS=... bash -c`, never `su -`."""
        m = re.search(r"run_as_user\(\)\s*\{(.*?)\n\}", self.uninstall_text, flags=re.DOTALL)
        self.assertIsNotNone(m, "uninstall.sh missing run_as_user()")
        body = m.group(1)
        self.assertNotIn("su - ", body, "uninstall.sh run_as_user() must not use `su -` login shell")
        self.assertIn("runuser", body, "uninstall.sh run_as_user() must use `runuser -u`")
        self.assertIn("XDG_RUNTIME_DIR", body, "uninstall.sh run_as_user() must propagate XDG_RUNTIME_DIR")
        self.assertIn("bash -c", body, "uninstall.sh run_as_user() must run string commands via `bash -c`")

    def test_uninstall_refreshes_font_cache_after_font_removal(self) -> None:
        """install.sh runs `fc-cache -f` after installing BYOA fonts; uninstall.sh should also refresh fontconfig cache."""
        self.assertIn("fc-cache", self.install_text)
        self.assertIn(
            "fc-cache",
            self.uninstall_text,
            "uninstall.sh removes ~/.local/share/fonts/aero7-win7 without running `fc-cache -f`",
        )


class TestRemoteOpsScriptGuards(unittest.TestCase):
    """Static regression guards for .agents/skills/aero7-deploy-verify/scripts/remote_ops.ps1 (M6.2)."""

    @classmethod
    def setUpClass(cls) -> None:
        cls.ps1_path = REPO_ROOT / ".agents" / "skills" / "aero7-deploy-verify" / "scripts" / "remote_ops.ps1"
        cls.ps1_text = cls.ps1_path.read_text(encoding="utf-8")

    def test_validate_set_includes_verify_and_smoke(self) -> None:
        m = re.search(r'\[ValidateSet\(([^)]+)\)\]\s*\n\s*\[string\]\$Action', self.ps1_text)
        self.assertIsNotNone(m, "Missing [ValidateSet(...)] on $Action in remote_ops.ps1")
        actions = set(re.findall(r'"([^"]+)"', m.group(1)))
        for req in ("status", "deploy", "sync", "logs", "gsettings", "smoke", "verify", "rollback"):
            self.assertIn(req, actions, f"remote_ops.ps1 missing action `{req}`")

    def test_sync_uses_explicit_string_array_for_tar_args(self) -> None:
        self.assertIn("[string[]]$targets", self.ps1_text)
        self.assertIn("[string[]]$tarArgs", self.ps1_text)
        self.assertIn("& tar @tarArgs", self.ps1_text)
        self.assertNotIn("-C $distDir @targets", self.ps1_text)

    def test_smoke_and_verify_use_base64_transport(self) -> None:
        self.assertIn("function ConvertTo-Utf8Base64", self.ps1_text)
        self.assertIn("function Invoke-RemotePython", self.ps1_text)
        self.assertIn("base64 -d | python3 -", self.ps1_text)
        # Ensure the old fragile double-quoted `python3 -c "..."` SSH invocation is gone
        self.assertNotIn('python3 -c `"', self.ps1_text)
        for marker in ("Gtk.CssProvider", "gnome-extensions", "journalctl", "JS ERROR", "aero7-avatars", "Aero7-Sounds"):
            self.assertIn(marker, self.ps1_text, f"remote_ops.ps1 -Action verify missing check for `{marker}`")

    def test_visual_loop_capture_and_credential_isolation(self) -> None:
        m = re.search(r'\[ValidateSet\(([^)]+)\)\]\s*\n\s*\[string\]\$Action', self.ps1_text)
        self.assertIsNotNone(m)
        actions = set(re.findall(r'"([^"]+)"', m.group(1)))
        for req in ("capture", "ui", "visual-loop"):
            self.assertIn(req, actions, f"remote_ops.ps1 missing visual-loop action `{req}`")
        for marker in ("captureScreen", "Invoke-VmwareCaptureScreen", "Invoke-RemoteUiScene", "/dev/uinput", "send_uinput_click"):
            self.assertIn(marker, self.ps1_text, f"remote_ops.ps1 missing visual-loop component `{marker}`")
        # Strictly zero hardcoded private IPs, plaintext -gp passwords, or machine-specific .vmx paths
        self.assertIsNone(
            re.search(r"\b192\.168\.\d+\.\d+\b", self.ps1_text),
            "Hardcoded private IP detected in remote_ops.ps1",
        )
        self.assertIsNone(
            re.search(r"[A-Za-z]:\\[^\r\n\"']*\.vmx", self.ps1_text, flags=re.IGNORECASE),
            "Hardcoded .vmx path detected in remote_ops.ps1",
        )
        self.assertIsNone(
            re.search(r"-gp\s+['\"][^$]", self.ps1_text),
            "Hardcoded vmrun guest password detected in remote_ops.ps1",
        )


class TestCrossDistroRpmAndCoprPackaging(unittest.TestCase):
    """Static guards for M7.5 cross-distro EL10/Fedora RPM spec, build_rpm.sh, and COPR docs."""

    def test_build_rpm_sh_pure_lf_bash_syntax_and_modes(self) -> None:
        self.assertTrue(BUILD_RPM_SH.is_file(), f"Missing {BUILD_RPM_SH}")
        raw = BUILD_RPM_SH.read_bytes()
        self.assertNotIn(b"\r\n", raw, "packaging/build_rpm.sh must use pure Unix LF")
        text = raw.decode("utf-8")

        self.assertTrue(text.startswith("#!/usr/bin/env bash\n"))
        self.assertIn("set -euo pipefail", text)
        for token in (
            "--srpm)",
            "--rpm)",
            "--version)",
            "build_release.py",
            "aero7-glass-suite.spec",
            "rpmbuild -bs",
            "rpmbuild -ba",
            "aero7_version",
            "copr-cli",
        ):
            self.assertIn(token, text, f"packaging/build_rpm.sh missing expected token `{token}`")

        bash_bin = _find_bash_executable()
        if bash_bin is None:
            self.skipTest("bash executable not available in environment for `bash -n` check")
        proc = subprocess.run(
            [bash_bin, "-n", str(BUILD_RPM_SH)],
            cwd=str(REPO_ROOT),
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=15,
        )
        self.assertEqual(
            proc.returncode,
            0,
            f"`bash -n packaging/build_rpm.sh` failed:\nSTDOUT:\n{proc.stdout}\nSTDERR:\n{proc.stderr}",
        )

    def test_rpm_spec_supports_fedora_el10_conditionals_and_v1_1_macros(self) -> None:
        raw = RPM_SPEC_FILE.read_bytes()
        self.assertNotIn(b"\r\n", raw, "packaging/aero7-glass-suite.spec must use pure Unix LF")
        spec = raw.decode("utf-8")

        self.assertIn("%{!?aero7_version: %global aero7_version 1.8.0}", spec)
        self.assertIn("Version:        %{aero7_version}", spec)
        self.assertIn("%if 0%{?fedora}", spec)
        self.assertIn("%if 0%{?rhel}", spec)
        if_count = len(re.findall(r"(?m)^%if\b", spec))
        endif_count = len(re.findall(r"(?m)^%endif\b", spec))
        self.assertEqual(if_count, endif_count, f"Unbalanced %if/%endif in RPM spec ({if_count} vs {endif_count})")
        self.assertIn("apps/shutdown/aero7_shutdown.py", spec)
        self.assertIn('if [ -f "%{buildroot}%{_datadir}/%{name}/${pybin}" ]; then', spec)

    def test_packaging_readme_documents_build_rpm_and_copr_workflow(self) -> None:
        raw = PACKAGING_README.read_bytes()
        self.assertNotIn(b"\r\n", raw, "packaging/README.md must use pure Unix LF")
        readme = raw.decode("utf-8")
        for kw in (
            "build_rpm.sh",
            "--srpm",
            "--rpm",
            "COPR",
            "copr-cli",
            "epel-10",
            "fedora-41",
            "Rocky",
            "CentOS Stream 10",
            "1.8.0",
        ):
            self.assertIn(kw, readme, f"packaging/README.md missing expected topic `{kw}`")


class TestShutdownDialogVisualParityGuards(unittest.TestCase):
    """M8.5 static AST & CSS regression guards for 2K@125% Windows 7 Shut Down Windows dialog."""

    @staticmethod
    def _extract_module_constants(py_src: str) -> dict[str, object]:
        tree = ast.parse(py_src, filename=str(SHUTDOWN_PY))
        consts: dict[str, object] = {}
        for node in tree.body:
            if isinstance(node, ast.Assign) and len(node.targets) == 1 and isinstance(node.targets[0], ast.Name):
                try:
                    consts[node.targets[0].id] = ast.literal_eval(node.value)
                except Exception:
                    pass
            elif isinstance(node, ast.AnnAssign) and isinstance(node.target, ast.Name) and node.value is not None:
                try:
                    consts[node.target.id] = ast.literal_eval(node.value)
                except Exception:
                    pass
        return consts

    def test_shutdown_py_ast_dimensions_action_order_and_chrome_guards(self) -> None:
        raw = SHUTDOWN_PY.read_bytes()
        self.assertNotIn(b"\r\n", raw, "aero7_shutdown.py must use pure Unix LF")
        src = raw.decode("utf-8")
        consts = self._extract_module_constants(src)

        # ADR-0003: Win7 125% UI baseline rendered at 100% integer scale (628x310, banner 90, icon 40)
        self.assertEqual(consts.get("DIALOG_WIDTH"), 628)
        self.assertEqual(consts.get("DIALOG_HEIGHT"), 310)
        self.assertEqual(consts.get("BANNER_HEIGHT"), 90)
        self.assertEqual(consts.get("COMPUTER_ICON_SIZE"), 40)
        self.assertEqual(
            consts.get("ACTIONS"),
            ("switch-user", "logout", "restart", "sleep", "shutdown"),
        )

        # Hide titlebar close button (both show_close_button compat and defensive aero7-caption-wrap hide)
        self.assertIn("show_close_button", src)
        self.assertIn("aero7-caption-wrap", src)
        self.assertIn("_hide_titlebar_caption_controls", src)

        # Arrowless sharp-corner Win7 CBS_DROPDOWNLIST + custom SignalListItemFactory + width sync
        self.assertIn("Gtk.SignalListItemFactory", src)
        self.assertIn("set_factory(", src)
        self.assertIn("set_list_factory(", src)
        self.assertIn("set_has_arrow(False)", src)
        self.assertIn("_sync_dropdown_popup_width", src)
        self.assertIn("spacing=8", src)
        self.assertNotIn("_draw_banner_divider", src)

    def test_shutdown_css_seamless_banner_combobox_and_buttons(self) -> None:
        raw = SHUTDOWN_CSS.read_bytes()
        self.assertNotIn(b"\r\n", raw, "shutdown.css must use pure Unix LF")
        css = raw.decode("utf-8")

        # Seamless #f0f0f0 banner (no pure white banner block)
        banner_m = re.search(r"drawingarea\.aero7-shutdown-banner\s*\{([^}]*)\}", css)
        self.assertIsNotNone(banner_m, "shutdown.css missing drawingarea.aero7-shutdown-banner rule")
        assert banner_m is not None
        self.assertIn("background-color: #f0f0f0;", banner_m.group(1))
        self.assertNotIn("#ffffff", banner_m.group(1))

        # Expanded dropdown button sky-blue gloss + #2c628b border
        self.assertIn("button:checked", css)
        self.assertIn("border-color: #2c628b;", css)

        # Arrowless sharp 0px #646464 popover + 1px padding + 21px rows (Win7 125%) + solid #3399ff white-text highlight
        self.assertIn("padding: 1px;", css)
        self.assertIn("border-radius: 0;", css)
        self.assertIn("border: 1px solid #646464;", css)
        self.assertIn("min-height: 21px;", css)
        self.assertIn("background-color: #3399ff;", css)

        # Bottom three pushbuttons calibrated to 98x27 (Win7 125% baseline)
        self.assertIn("min-width: 98px;", css)
        self.assertIn("min-height: 27px;", css)


class TestV14Win7ParityRegressionGuards(unittest.TestCase):
    """M10.1-M10.5 static regression guards for v1.4.0 Win7 UI fidelity & integration invariants."""

    def test_v14_win32_dropdown_arrow_and_programs_selection_contrast(self) -> None:
        gtk4_css = (REPO_ROOT / "src" / "themes" / "gtk-4.0" / "gtk.css.tmpl").read_text(encoding="utf-8")
        chrome_css = (REPO_ROOT / "src" / "apps" / "common" / "aero7_chrome.css").read_text(encoding="utf-8")
        cp_css = (REPO_ROOT / "src" / "apps" / "controlpanel" / "controlpanel.css").read_text(encoding="utf-8")
        pv_css = (REPO_ROOT / "src" / "apps" / "photoviewer" / "photoviewer.css").read_text(encoding="utf-8")

        for label, txt in (("gtk-4.0/gtk.css.tmpl", gtk4_css), ("aero7_chrome.css", chrome_css)):
            self.assertIn("dropdown > button arrow", txt, f"{label} must style Gtk.DropDown arrow node")
            self.assertIn('pan-down-symbolic', txt, f"{label} must bind pan-down-symbolic for dropdown arrows")

        self.assertIn("columnview.cp-pkg-view > listview > row:selected label", cp_css)
        self.assertIn("color: #09203a;", cp_css)

        # Photo Viewer BYOA sprite transparency override must appear after fallback button.pv-play-orb
        fallback_pos = pv_css.rfind("button.pv-play-orb:disabled")
        sprite_pos = pv_css.rfind("button.pv-play-orb.pv-sprite-btn:disabled")
        self.assertGreater(
            sprite_pos,
            fallback_pos,
            "photoviewer.css must keep button.pv-play-orb.pv-sprite-btn transparent override after fallback rules",
        )

    def test_v14_sound_4tab_dialog_and_start_menu_place_parity(self) -> None:
        cp_root = REPO_ROOT / "src" / "apps" / "controlpanel"
        sound_dlg_src = (cp_root / "dialogs" / "sound_dialog.py").read_text(encoding="utf-8")
        pers_be_src = (cp_root / "backend" / "personalize_backend.py").read_text(encoding="utf-8")
        sys_be_src = (cp_root / "backend" / "system_backend.py").read_text(encoding="utf-8")
        sm_src = (REPO_ROOT / "src" / "extension" / "modules" / "startMenu.js").read_text(encoding="utf-8")

        tree_hw = ast.parse(sound_dlg_src)
        funcs = {
            n.name: [a.arg for a in n.args.args] + [a.arg for a in n.args.kwonlyargs]
            for n in tree_hw.body
            if isinstance(n, ast.FunctionDef)
        }
        self.assertIn("open_sound_properties_dialog", funcs)
        self.assertEqual(funcs["open_sound_properties_dialog"], ["parent_win", "initial_tab", "on_applied"])

        # M10.1/M10.3 invariants: GTK4-safe Cairo helper, crisp Win7 blur defaults, no Screen Saver
        self.assertNotIn("cairo_set_source_pixbuf", pers_be_src)
        self.assertEqual(set(re.findall(r'"blur_radius"\s*:\s*(\d+)', pers_be_src)), {"10"})
        self.assertEqual(set(re.findall(r'"window_blur_radius"\s*:\s*(\d+)', pers_be_src)), {"6"})

        # EL10 /usr/sbin/ip fallback for non-root desktop PATH
        self.assertIn("/usr/sbin/ip", sys_be_src)

        # Start Menu right-column PlacesList hover == pressed parity (no vertical shift on press)
        self.assertNotIn("placeLabel.translation_y", sm_src)

    def test_prefs_js_forbids_theme_effect_and_visual_custom_knobs(self) -> None:
        raw = (EXT_DIR / "prefs.js").read_bytes()
        self.assertNotIn(b"\r\n", raw, "src/extension/prefs.js must use pure Unix LF")
        prefs_src = _strip_js_comments(raw.decode("utf-8"))

        # Must retain ONLY environment/compatibility settings (7 keys across 3 groups)
        for required in (
            "plugin-language",
            "theme-language",
            "multi-monitor-taskbar-mode",
            "taskbar-combine-mode",
            "window-glass-compat-non-gtk",
            "window-glass-include-patterns",
            "window-glass-exclude-patterns",
        ):
            self.assertIn(required, prefs_src, f"prefs.js missing retained setting '{required}'")

        # Must NEVER expose custom visual/blur/effect/cursor/icon knobs that alter 1:1 Win7 Aero Glass
        forbidden = (
            "glass-tint-color",
            "blur-radius",
            "glass-opacity",
            "streak-intensity",
            "adaptive-dpi-scaling",
            "taskbar-height",
            "enable-window-glass",
            "window-glass-mode",
            "window-blur-radius",
            "window-glass-opacity",
            "enable-desktop-icons",
            "desktop-icon-size",
            "desktop-align-to-grid",
            "desktop-auto-arrange",
            "cursor-size",
            "cursor-theme",
            "enable-alt-tab-switcher",
            "enable-flip3d",
            "show-taskbar-flip3d-button",
            "enable-hot-track-glow",
            "enable-aero-peek",
            "enable-aero-shake",
            "enable-aero-snap-ripple",
            "enable-window-animations",
            "enable-lockscreen-style",
            "skip-startup-overview",
            "hide-gnome-dash",
            "super-opens-start-menu",
            "use-classic-shutdown-dialog",
        )
        leaked = [k for k in forbidden if f"'{k}'" in prefs_src or f'"{k}"' in prefs_src]
        self.assertEqual(leaked, [], f"prefs.js must not expose Win7 UI/effect customization knobs: {leaked}")

    def test_prefs_win7_aero_glass_chrome_and_gtk4_cutout_specificity(self) -> None:
        gtk4_raw = (REPO_ROOT / "src" / "themes" / "gtk-4.0" / "gtk.css.tmpl").read_bytes()
        self.assertNotIn(b"\r\n", gtk4_raw, "gtk-4.0/gtk.css.tmpl must use pure Unix LF")
        gtk4_css = gtk4_raw.decode("utf-8")

        # Section 1 direct-child opaque fallback must exclude Libadwaita root containers so
        # dialog-host/toolbarview keep the top glass cutout open for Mutter Shell.BlurEffect
        self.assertRegex(
            gtk4_css,
            r"window\.csd:not\(\.desktop-window\)(?::not\(\.wg-[a-z-]+\))*\s*>\s*\*:not\(headerbar\):not\(\.titlebar\):not\(nothing\):not\(dialog-host\)",
            "gtk-4.0/gtk.css.tmpl direct-child opaque rule must exclude dialog-host so specificity does not seal Libadwaita headerbar glass",
        )
        # Section 0 desktop-window transparency guard stays intact
        self.assertIn("window.desktop-window.background.csd", gtk4_css)

        # prefs.js uses Win7 Aero Glass 36px dialog chrome + Win32 controls (no modern Libadwaita cards)
        prefs_raw = (EXT_DIR / "prefs.js").read_bytes()
        self.assertNotIn(b"\r\n", prefs_raw, "src/extension/prefs.js must use pure Unix LF")
        prefs_src = _strip_js_comments(prefs_raw.decode("utf-8"))
        for marker in (
            "aero7-prefs-window",
            "min-height: 36px;",
            "preferences-desktop-wallpaper",
            "aero7-prefs-client",
            "background-color: #f0f0f0;",
            "Gtk.Frame",
            "Gtk.DropDown",
            "Pango.EllipsizeMode.NONE",
            "set_has_arrow(false)",
            "pan-down-symbolic",
            "Gtk.CheckButton",
            "Gtk.Entry",
            "remove_provider_for_display",
        ):
            self.assertIn(marker, prefs_src, f"prefs.js missing Win7 Aero dialog marker `{marker}`")
        for legacy_card in ("Adw.ComboRow", "Adw.SwitchRow", "Adw.EntryRow"):
            self.assertNotIn(legacy_card, prefs_src, f"prefs.js must not use modern Libadwaita card widget `{legacy_card}`")

        # windowGlass.js guards ExtensionPrefsDialog against floating-transient rejection
        wg_src = _strip_js_comments((EXT_DIR / "modules" / "windowGlass.js").read_text(encoding="utf-8"))
        self.assertIn("EXTENSION_PREFS_RE", wg_src)
        self.assertIn("org\\.gnome\\.Shell\\.Extensions", wg_src)

    def test_start_orb_stability_and_start_menu_border_geometry(self) -> None:
        tb_src = _strip_js_comments((EXT_DIR / "modules" / "taskbar.js").read_text(encoding="utf-8"))
        gs_src = _strip_js_comments((EXT_DIR / "modules" / "glassShader.js").read_text(encoding="utf-8"))
        sm_src = _strip_js_comments((EXT_DIR / "modules" / "startMenu.js").read_text(encoding="utf-8"))
        dm_src = _strip_js_comments((EXT_DIR / "modules" / "displayMetrics.js").read_text(encoding="utf-8"))
        css_src = (EXT_DIR / "stylesheet.css").read_text(encoding="utf-8")

        # 1. Start Orb must NEVER shift vertically downward on press/click (1:1 Win7 parity)
        self.assertNotIn("state.pressed ? 0.8", tb_src)
        self.assertIn("icon.translation_y = 0;", tb_src)

        # 2. AeroGlassShaderEffect must remap Mutter offscreen FBO coords back to exact actor-local
        # pixels + clip_to_allocation on backdrop container, and preserve symmetric bottom bevel
        for marker in (
            "u_target_off_x",
            "u_target_off_y",
            "u_target_w",
            "u_target_h",
            "_resolveTargetMetrics",
            "clip_to_allocation: true",
            "u_vert_fade",
        ):
            self.assertIn(marker, gs_src, f"glassShader.js missing required marker `{marker}`")
        self.assertNotIn("bottomFade", gs_src, "glassShader.js must keep Start Menu bottom bevel symmetric with top")

        # 3. Start Menu sits flush above taskbar with symmetric 8px (Win7 125%) framePad & hard bottom clip
        self.assertIn("set_clip(-4, -18, menuW + 32, totalH + 18)", sm_src)
        self.assertIn("verticalFade: true", sm_src)
        self.assertIn("Math.round(6.4 * density)", dm_src)
        self.assertIn("padding: 8px 0 8px 8px;", css_src)
        self.assertIn("color: #ffffff;", css_src)

        # 4. Start Menu avatar showcase hides frame/shadow cleanly (visible=false) & avoids hover flicker
        self.assertIn("_avatarDefaultVisible", sm_src)
        self.assertIn("_rightPaneHovered", sm_src)
        self.assertIn("layer.visible = false;", sm_src)
        self.assertNotIn("duration: 85", sm_src)

    def test_start_menu_all_programs_scrolling_and_gnome49_scrollbar_css(self) -> None:
        sm_raw = (EXT_DIR / "modules" / "startMenu.js").read_bytes()
        css_raw = (EXT_DIR / "stylesheet.css").read_bytes()
        self.assertNotIn(b"\r\n", sm_raw, "src/extension/modules/startMenu.js must use pure Unix LF")
        self.assertNotIn(b"\r\n", css_raw, "src/extension/stylesheet.css must use pure Unix LF")
        sm_src = _strip_js_comments(sm_raw.decode("utf-8"))
        css_src = css_raw.decode("utf-8")

        for marker in (
            "enable_mouse_scrolling: true",
            "clip_to_allocation: true",
            "leftPane.connect('scroll-event'",
            "Clutter.EventType.SCROLL",
            "_isPointInLeftPane",
            "_handleScrollEventToApps",
            "_createWin7Scrollbar",
            "_paintWin7Scrollbar",
            "global.stage.grab(area)",
            "this._sbGrab.dismiss()",
            "this._modalLayer.connect('captured-event'",
            "const pitch = w >= 19 ? 4 : 3;",
            "St.PolicyType.EXTERNAL",
            "aero7-start-allprog-btn",
            "_scrollAppsByPixels",
            "_scrollAppsByPage",
            "set_policy(St.PolicyType.NEVER, vPolicy)",
            "vadj.set_value(0)",
            "Clutter.KEY_Page_Down",
            "Clutter.KEY_Down",
            "Clutter.KEY_Up",
        ):
            self.assertIn(marker, sm_src, f"startMenu.js missing All Programs scroll marker `{marker}`")

        for css_marker in (
            ".aero7-start-scroll StScrollBar > .vhandle",
            ".aero7-start-scroll StScrollBar > .vhandle:hover",
            ".aero7-start-scroll StScrollBar > .vhandle:active",
            ".aero7-start-allprog-btn",
            ".aero7-start-win7-scrollbar",
        ):
            self.assertIn(css_marker, css_src, f"stylesheet.css missing Win7 All Programs/scrollbar rule `{css_marker}`")

        logon_src = _strip_js_comments((REPO_ROOT / "src" / "logon" / "logonCore.js").read_text(encoding="utf-8"))
        self.assertNotIn("'allocation-changed'", logon_src, "logonCore.js must use notify::allocation on Clutter-17")
        self.assertIn("'notify::allocation'", logon_src)

    def test_win7_resolution_independent_dual_track_dpi_mechanism(self) -> None:
        """
        Regression guard: resizing viewport (e.g. 2560x1440 -> 2554x1244) must NEVER shrink
        Start Menu / Taskbar / Desktop Icons / Lock Screen. Both Path 1 (native Wayland
        scale-monitor-framebuffer) and Path 2 (explicit `ui-scale-factor`) stay decoupled
        from viewport height.
        """
        schema_xml = (EXT_DIR / "schemas" / "org.gnome.shell.extensions.aero7-glass.gschema.xml").read_text(
            encoding="utf-8"
        )
        self.assertIn('<key name="ui-scale-factor" type="d">', schema_xml)
        self.assertIn("<default>1.25</default>", schema_xml)

        dm_src = _strip_js_comments((EXT_DIR / "modules" / "displayMetrics.js").read_text(encoding="utf-8"))
        self.assertIn("export function resolveExplicitDpiScale(", dm_src)
        self.assertIn("export function computeLogicalDensity(", dm_src)
        self.assertIn("ui-scale-factor", dm_src)
        # Must NEVER reintroduce viewport-height linear interpolation (caused 2560x1440 -> 2554x1244 shrink)
        self.assertNotIn("(refH - 1080) / 360", dm_src)
        self.assertNotIn("(refH - 800) / 280", dm_src)

        logon_src = _strip_js_comments((REPO_ROOT / "src" / "logon" / "logonCore.js").read_text(encoding="utf-8"))
        self.assertIn("_resolveLogonExplicitScale", logon_src)
        self.assertNotIn("(refH - 1080) / 360", logon_src)

        # Install / uninstall symmetrically enable & reset Mutter fractional + crisp XWayland scaling
        inst_src = (REPO_ROOT / "src" / "scripts" / "install.sh").read_text(encoding="utf-8")
        uninst_src = (REPO_ROOT / "src" / "scripts" / "uninstall.sh").read_text(encoding="utf-8")
        self.assertIn("scale-monitor-framebuffer", inst_src)
        self.assertIn("xwayland-native-scaling", inst_src)
        self.assertIn("gsettings reset org.gnome.mutter experimental-features", uninst_src)

        # Control Panel Display page wires both Path 1 (gdctl / Mutter) and Path 2 (ui-scale-factor)
        cp_root = REPO_ROOT / "src" / "apps" / "controlpanel"
        hw_combined = (
            (cp_root / "backend" / "hardware_backend.py").read_text(encoding="utf-8")
            + "\n"
            + (cp_root / "pages" / "hardware_pages.py").read_text(encoding="utf-8")
            + "\n"
            + (cp_root / "cp_i18n.py").read_text(encoding="utf-8")
        )
        for sym in (
            "def build_gdctl_scale_argv(",
            "def resolve_unified_display_scale(",
            "def set_mutter_fractional_scaling_enabled(",
            "def apply_unified_display_scale(",
            "def enforce_integer_100_screen_scale(",
            "CURATED_TEXT_SCALE_PRESETS",
        ):
            self.assertIn(sym, hw_combined, f"Control Panel hardware package missing dual-track DPI symbol `{sym}`")

    def test_taskbar_pin_unpin_suppresses_gnome_top_notifications(self) -> None:
        """
        Regression guard: Win7 has no top-of-screen toast when pinning/unpinning apps to the
        taskbar. Verify both layers:
          1. `taskbarJumpList.js` updates `favorite-apps` silently via `setAppPinnedSilently()`
             instead of calling `favs.addFavorite()` / `favs.removeFavorite()` directly.
          2. `desktopMode.js` defensively silences `AppFavorites._showNotification` while enabled
             and restores exact prototype/own-property state on `destroy()`.
        """
        jl_src = _strip_js_comments((EXT_DIR / "modules" / "shared" / "taskbarJumpList.js").read_text(encoding="utf-8"))
        dm_src = _strip_js_comments((EXT_DIR / "modules" / "desktopMode.js").read_text(encoding="utf-8"))

        self.assertIn("export function setAppPinnedSilently(", jl_src)
        self.assertIn("setAppPinnedSilently(appId, false)", jl_src)
        self.assertIn("setAppPinnedSilently(appId, true)", jl_src)
        # Jump List click handlers must not invoke notifying addFavorite/removeFavorite directly
        self.assertNotIn("() => favs.removeFavorite(appId)", jl_src)
        self.assertNotIn("() => favs.addFavorite(appId)", jl_src)
        self.assertIn("settings.set_strv(favKey,", jl_src)
        self.assertIn("Shell.AppSystem.get_default().lookup_app(appId)", jl_src)

        self.assertIn("_suppressFavoriteNotifications()", dm_src)
        self.assertIn("_restoreFavoriteNotifications()", dm_src)
        self.assertIn("favs._showNotification = () => {}", dm_src)
        self.assertIn("delete this._favInstance._showNotification", dm_src)

        # Runtime behavioral test via Node.js when available in environment
        import shutil
        import subprocess
        node_bin = shutil.which("node")
        if not node_bin:
            return

        # Extract setAppPinnedSilently function body from taskbarJumpList.js and test its runtime logic
        jl_raw = (EXT_DIR / "modules" / "shared" / "taskbarJumpList.js").read_text(encoding="utf-8")
        m_fn = re.search(
            r"export\s+(function\s+setAppPinnedSilently\(.*?\n\})\n\nexport\s+class\s+AeroTaskbarMenuHost",
            jl_raw,
            re.S,
        )
        self.assertIsNotNone(m_fn, "Could not locate setAppPinnedSilently function in taskbarJumpList.js")

        dm_raw = (EXT_DIR / "modules" / "desktopMode.js").read_text(encoding="utf-8")
        m_sup = re.search(
            r"(    _suppressFavoriteNotifications\(\)\s*\{.*?\n    \})\n\n    _restoreStartupHooks\(\)",
            dm_raw,
            re.S,
        )
        self.assertIsNotNone(m_sup, "Could not locate favorite notification suppression methods in desktopMode.js")

        harness = f"""
const assert = require('assert');
let favList = ['org.aero7.Explorer.desktop'];
let writable = true;
let notificationsShown = 0;
let changedEvents = 0;
const installedApps = new Set(['org.aero7.Explorer.desktop', 'firefox.desktop', 'blocked.desktop']);

class MockAppFavorites {{
    constructor() {{
        this.FAVORITE_APPS_KEY = 'favorite-apps';
        this._parentalControlsManager = {{ shouldShowApp: (info) => info !== 'blocked.desktop' }};
    }}
    isFavorite(id) {{ return favList.includes(id); }}
    addFavorite(id) {{
        if (!favList.includes(id)) favList.push(id);
        this._showNotification(id + ' pinned');
    }}
    removeFavorite(id) {{
        favList = favList.filter(x => x !== id);
        this._showNotification(id + ' unpinned');
    }}
    _showNotification(_msg) {{ notificationsShown++; }}
}}

const favSingleton = new MockAppFavorites();
const AppFavorites = {{ getAppFavorites: () => favSingleton }};
const Shell = {{
    AppSystem: {{
        get_default: () => ({{
            lookup_app: (id) => installedApps.has(id) ? {{ app_info: id }} : null,
        }}),
    }},
}};
global.settings = {{
    is_writable: () => writable,
    get_strv: (k) => k === 'favorite-apps' ? [...favList] : [],
    set_strv: (k, arr) => {{
        if (k === 'favorite-apps') {{
            favList = [...arr];
            changedEvents++;
        }}
    }},
}};
function logError(e) {{ throw e; }}

{m_fn.group(1)}

// 1. Silent pin adds app, fires GSettings change, emits 0 notifications
assert.strictEqual(setAppPinnedSilently('firefox.desktop', true), true);
assert.deepStrictEqual(favList, ['org.aero7.Explorer.desktop', 'firefox.desktop']);
assert.strictEqual(changedEvents, 1);
assert.strictEqual(notificationsShown, 0);

// 2. Duplicate pin is a no-op
assert.strictEqual(setAppPinnedSilently('firefox.desktop', true), false);
assert.strictEqual(changedEvents, 1);

// 3. Unknown or parental-control-blocked apps are rejected cleanly
assert.strictEqual(setAppPinnedSilently('nonexistent.desktop', true), false);
assert.strictEqual(setAppPinnedSilently('blocked.desktop', true), false);
assert.strictEqual(changedEvents, 1);

// 4. Silent unpin removes app, fires GSettings change, emits 0 notifications
assert.strictEqual(setAppPinnedSilently('firefox.desktop', false), true);
assert.deepStrictEqual(favList, ['org.aero7.Explorer.desktop']);
assert.strictEqual(changedEvents, 2);
assert.strictEqual(notificationsShown, 0);

// 5. Read-only GSettings is respected safely
writable = false;
assert.strictEqual(setAppPinnedSilently('firefox.desktop', true), false);
assert.strictEqual(setAppPinnedSilently('org.aero7.Explorer.desktop', false), false);
writable = true;

// 6. DesktopMode suppression silences stock GNOME AppFavorites notifications and restores prototype cleanly
class HarnessDesktopMode {{
    constructor() {{
        this._favInstance = null;
        this._origFavShowNotification = null;
        this._favHadOwnShowNotification = false;
    }}
    {m_sup.group(1)}
}}
const dm = new HarnessDesktopMode();
assert.strictEqual(Object.prototype.hasOwnProperty.call(favSingleton, '_showNotification'), false);
dm._suppressFavoriteNotifications();
favSingleton.addFavorite('firefox.desktop');
favSingleton.removeFavorite('firefox.desktop');
assert.strictEqual(notificationsShown, 0);

dm._restoreFavoriteNotifications();
assert.strictEqual(Object.prototype.hasOwnProperty.call(favSingleton, '_showNotification'), false);
favSingleton.addFavorite('firefox.desktop');
assert.strictEqual(notificationsShown, 1);
console.log('OK');
"""
        proc = subprocess.run([node_bin, "-e", harness], capture_output=True, text=True, check=False)
        self.assertEqual(proc.returncode, 0, f"Node runtime verification failed:\n{proc.stdout}\n{proc.stderr}")
        self.assertIn("OK", proc.stdout)


if __name__ == "__main__":
    unittest.main()
