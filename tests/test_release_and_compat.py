#!/usr/bin/env python3
"""
Release engineering, cross-GNOME 47-49 API compatibility, static extension
lifecycle leak guards, and clean-room packaging regression tests (M6.3).

Pure Python standard library `unittest` (pytest-compatible, zero external deps,
never modifies workspace `dist/` or `src/`).
"""

from __future__ import annotations

import ast
import hashlib
import importlib.util
import json
import re
import shutil
import subprocess
import sys
import tarfile
import tempfile
import unittest
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]
EXT_DIR = REPO_ROOT / "src" / "extension"
EXT_MODULES_DIR = EXT_DIR / "modules"
PACKAGING_DIR = REPO_ROOT / "packaging"
BUILD_RELEASE_SCRIPT = PACKAGING_DIR / "build_release.py"
RPM_SPEC_FILE = PACKAGING_DIR / "aero7-glass-suite.spec"
PACKAGING_README = PACKAGING_DIR / "README.md"
MANIFEST_FILE = REPO_ROOT / "src" / "assets" / "icon-manifest.json"
ADR_FILE = REPO_ROOT / "docs" / "adr" / "0001-architecture-and-design-locks.md"
RELEASE_NOTES_FILE = REPO_ROOT / "docs" / "RELEASE_NOTES_v1.0.md"
SHUTDOWN_PY = REPO_ROOT / "src" / "apps" / "shutdown" / "aero7_shutdown.py"
SHUTDOWN_CSS = REPO_ROOT / "src" / "apps" / "shutdown" / "shutdown.css"


def _load_release_module():
    spec = importlib.util.spec_from_file_location("aero7_build_release_mod", BUILD_RELEASE_SCRIPT)
    assert spec and spec.loader
    mod = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = mod
    spec.loader.exec_module(mod)
    return mod


def _lex_strip_js(src: str) -> str:
    """
    Strip JS comments, string contents, template literal text, and RegExp
    literal bodies while preserving newlines and structural code tokens.

    Accurately disambiguates RegExp literals (e.g. `wallUri.replace(/"/g, ...)`)
    from division operators so quotes/braces inside regexes never confuse
    class-body extraction or API scanning.
    """
    out: list[str] = []
    i = 0
    n = len(src)
    prev_kind = "START"  # START | OP | KW | IDENT | NUM | CLOSE
    regex_prev_kws = {
        "return", "case", "throw", "in", "of", "typeof", "void",
        "delete", "new", "else", "do", "yield", "await",
    }

    def scan_template(idx: int) -> int:
        out.append("`")
        idx += 1
        while idx < n:
            ch = src[idx]
            if ch == "\\" and idx + 1 < n:
                out.append("  ")
                idx += 2
                continue
            if ch == "`":
                out.append("`")
                return idx + 1
            if ch == "$" and idx + 1 < n and src[idx + 1] == "{":
                out.append("${")
                idx += 2
                depth = 1
                while idx < n and depth > 0:
                    c = src[idx]
                    if c == "{":
                        depth += 1
                        out.append(c)
                        idx += 1
                    elif c == "}":
                        depth -= 1
                        out.append(c)
                        idx += 1
                    elif c in ("'", '"'):
                        quote = c
                        out.append(quote)
                        idx += 1
                        while idx < n:
                            sc = src[idx]
                            if sc == "\\" and idx + 1 < n:
                                out.append("  ")
                                idx += 2
                            elif sc == quote:
                                out.append(quote)
                                idx += 1
                                break
                            else:
                                out.append("\n" if sc == "\n" else " ")
                                idx += 1
                    elif c == "`":
                        idx = scan_template(idx)
                    else:
                        out.append(c)
                        idx += 1
                continue
            out.append("\n" if ch == "\n" else " ")
            idx += 1
        return idx

    while i < n:
        ch = src[i]
        nxt = src[i + 1] if i + 1 < n else ""

        # Line comment
        if ch == "/" and nxt == "/":
            i += 2
            while i < n and src[i] != "\n":
                i += 1
            continue

        # Block comment
        if ch == "/" and nxt == "*":
            i += 2
            while i < n:
                if src[i] == "*" and i + 1 < n and src[i + 1] == "/":
                    i += 2
                    break
                if src[i] == "\n":
                    out.append("\n")
                i += 1
            continue

        # Quoted strings
        if ch in ("'", '"'):
            quote = ch
            out.append(quote)
            i += 1
            while i < n:
                sc = src[i]
                if sc == "\\" and i + 1 < n:
                    out.append("  ")
                    i += 2
                elif sc == quote:
                    out.append(quote)
                    i += 1
                    break
                else:
                    out.append("\n" if sc == "\n" else " ")
                    i += 1
            prev_kind = "CLOSE"
            continue

        # Template literal
        if ch == "`":
            i = scan_template(i)
            prev_kind = "CLOSE"
            continue

        # RegExp literal vs division
        if ch == "/" and prev_kind in ("START", "OP", "KW"):
            out.append("/")
            i += 1
            in_class = False
            while i < n:
                rc = src[i]
                if rc == "\\" and i + 1 < n:
                    out.append("  ")
                    i += 2
                    continue
                if rc == "[":
                    in_class = True
                    out.append(" ")
                    i += 1
                    continue
                if rc == "]" and in_class:
                    in_class = False
                    out.append(" ")
                    i += 1
                    continue
                if rc == "/" and not in_class:
                    out.append("/")
                    i += 1
                    while i < n and src[i].isalpha():
                        out.append(src[i])
                        i += 1
                    break
                out.append("\n" if rc == "\n" else " ")
                i += 1
            prev_kind = "CLOSE"
            continue

        # Identifiers / keywords
        if ch.isalpha() or ch in ("_", "$"):
            j = i + 1
            while j < n and (src[j].isalnum() or src[j] in ("_", "$")):
                j += 1
            word = src[i:j]
            out.append(word)
            prev_kind = "KW" if word in regex_prev_kws else "IDENT"
            i = j
            continue

        if ch.isdigit():
            j = i + 1
            while j < n and (src[j].isalnum() or src[j] in (".", "_")):
                j += 1
            out.append(src[i:j])
            prev_kind = "NUM"
            i = j
            continue

        if ch.isspace():
            out.append(ch)
            i += 1
            continue

        out.append(ch)
        prev_kind = "CLOSE" if ch in (")", "]") else "OP"
        i += 1

    return "".join(out)


def _extract_js_classes(stripped_code: str) -> list[tuple[str, bool, str]]:
    """Return `(class_name, is_exported, brace_enclosed_body)` for every JS class."""
    classes: list[tuple[str, bool, str]] = []
    for match in re.finditer(r"(export\s+(?:default\s+)?)?class\s+([A-Za-z0-9_]+)[^{]*\{", stripped_code):
        is_exported = bool(match.group(1))
        name = match.group(2)
        start = match.end() - 1
        depth = 0
        idx = start
        while idx < len(stripped_code):
            ch = stripped_code[idx]
            if ch == "{":
                depth += 1
            elif ch == "}":
                depth -= 1
                if depth == 0:
                    classes.append((name, is_exported, stripped_code[start : idx + 1]))
                    break
            idx += 1
    return classes


def _extract_js_method_body(stripped_code: str, method_name: str) -> str | None:
    """Return brace-enclosed body of the first JS method declaration matching `method_name`."""
    pattern = re.compile(rf"(?m)^\s+{re.escape(method_name)}\s*\([^)]*\)\s*\{{")
    match = pattern.search(stripped_code)
    if not match:
        return None
    start = match.end() - 1
    depth = 0
    idx = start
    while idx < len(stripped_code):
        ch = stripped_code[idx]
        if ch == "{":
            depth += 1
        elif ch == "}":
            depth -= 1
            if depth == 0:
                return stripped_code[start : idx + 1]
        idx += 1
    return None


class TestGnome47To49CompatAudit(unittest.TestCase):
    """Cross-GNOME 47 / 48 / 49 API compatibility audit for src/extension/."""

    FORBIDDEN_COMPAT_APIS: tuple[tuple[str, str], ...] = (
        (r"\bClutter\.Point\b", "Clutter.Point removed in GNOME 49 / Clutter-17 (use Graphene.Point)"),
        (r"\bClutter\.Rect\b", "Clutter.Rect removed in Clutter-17 (use Graphene.Rect / Mtk.Rectangle)"),
        (r"\bClutter\.Size\b", "Clutter.Size removed in Clutter-17 (use Graphene.Size)"),
        (r"\bClutter\.Vertex\b", "Clutter.Vertex removed in Clutter-17 (use Graphene.Point3D)"),
        (r"\bClutter\.Container\b", "Clutter.Container removed in GNOME 46+"),
        (r"\.add_actor\s*\(", "add_actor() removed in GNOME 46+ (use add_child())"),
        (r"\.remove_actor\s*\(", "remove_actor() removed in GNOME 46+ (use remove_child())"),
        (r"\bvertical\s*:\s*true\b", "St.BoxLayout `vertical: true` deprecated/removed in GNOME 48-49 (use orientation: Clutter.Orientation.VERTICAL)"),
        (r"\bimports\.ui\b", "Legacy pre-ESM `imports.ui` forbidden in GNOME 45-49"),
        (r"\bimports\.misc\b", "Legacy pre-ESM `imports.misc` forbidden in GNOME 45-49"),
        (r"\bimports\.gi\b", "Legacy pre-ESM `imports.gi` forbidden in GNOME 45-49"),
        (r"\bExtensionUtils\b", "Legacy pre-ESM ExtensionUtils forbidden in GNOME 45-49"),
        (r"\bTweener\b", "Legacy Tweener animation module removed (use actor.ease())"),
        (r"\bMainloop\b", "Legacy Mainloop module removed (use GLib.timeout_add / GLib.idle_add)"),
        (r"\bMeta\.Rectangle\b", "Meta.Rectangle removed in GNOME 46+ (use Mtk.Rectangle)"),
    )

    def test_metadata_covers_gnome_47_48_49(self) -> None:
        meta = json.loads((EXT_DIR / "metadata.json").read_text(encoding="utf-8"))
        self.assertEqual(meta.get("uuid"), "aero7-glass@aero7-theme")
        self.assertEqual(meta.get("settings-schema"), "org.gnome.shell.extensions.aero7-glass")
        shell_versions = meta.get("shell-version", [])
        for ver in ("47", "48", "49"):
            self.assertIn(ver, shell_versions, f"metadata.json missing shell-version '{ver}': {shell_versions}")

    def test_all_extension_js_free_of_removed_gnome_apis(self) -> None:
        js_files = sorted(EXT_DIR.rglob("*.js"))
        self.assertGreaterEqual(len(js_files), 10)

        violations: list[str] = []
        for jf in js_files:
            stripped = _lex_strip_js(jf.read_text(encoding="utf-8"))
            rel = jf.relative_to(REPO_ROOT).as_posix()
            for pattern, reason in self.FORBIDDEN_COMPAT_APIS:
                for m in re.finditer(pattern, stripped):
                    lineno = stripped[: m.start()].count("\n") + 1
                    violations.append(f"{rel}:{lineno}: {reason} (matched `{m.group(0)}`)")

        self.assertEqual(
            violations,
            [],
            "GNOME 47-49 compatibility audit failed:\n  - " + "\n  - ".join(violations),
        )

    def test_shader_module_preserves_gnome_47_to_49_cogl_guard(self) -> None:
        shader_js = EXT_MODULES_DIR / "glassShader.js"
        stripped = _lex_strip_js(shader_js.read_text(encoding="utf-8"))
        self.assertIn("Cogl.ShaderType", stripped)
        for lineno, line in enumerate(stripped.splitlines(), 1):
            if "Clutter.ShaderType" in line:
                self.assertIn(
                    "Cogl.ShaderType",
                    line,
                    f"glassShader.js:{lineno} references Clutter.ShaderType without Cogl.ShaderType fallback guard",
                )


class TestExtensionLifecycleLeakGuard(unittest.TestCase):
    """Static enable/disable lifecycle & signal/timer leak guards for src/extension/modules/."""

    # Signals attached to long-lived Shell / GLib singletons that MUST be explicitly disconnected
    PERSISTENT_CONNECT_RX = re.compile(
        r"\b(?:global\.[A-Za-z0-9_.]+|Main\.[A-Za-z0-9_.]+|this\._settings|this\._ism|"
        r"this\._monitor|St\.ThemeContext|Shell\.AppSystem|Shell\.WindowTracker)\.connect\s*\("
    )
    TIMER_CREATE_RX = re.compile(r"\bGLib\.(?:timeout_add|timeout_add_seconds|idle_add)\s*\(")

    def test_every_active_module_class_implements_teardown_and_cleanup(self) -> None:
        module_files = sorted(EXT_MODULES_DIR.glob("*.js"))
        self.assertGreaterEqual(len(module_files), 10)

        checked_classes = 0
        violations: list[str] = []

        for jf in module_files:
            stripped = _lex_strip_js(jf.read_text(encoding="utf-8"))
            rel = jf.relative_to(REPO_ROOT).as_posix()

            for cname, is_exported, body in _extract_js_classes(stripped):
                has_enable = bool(re.search(r"(?m)^\s+enable\s*\(", body))
                has_connect = bool(re.search(r"\.connect\s*\(", body))
                if not (has_enable or has_connect):
                    continue

                checked_classes += 1

                has_destroy_or_disable = bool(re.search(r"(?m)^\s+(?:destroy|disable)\s*\(", body))
                has_actor_bound_cleanup = bool(
                    re.search(r"(?m)^\s+cleanup\s*\(", body)
                    and re.search(r"this\.actor\.connect\s*\(", body)
                )

                if is_exported:
                    if not has_destroy_or_disable:
                        violations.append(
                            f"{rel}::{cname}: exported class with enable()/connect() must implement destroy() or disable()"
                        )
                else:
                    if not (has_destroy_or_disable or has_actor_bound_cleanup):
                        violations.append(
                            f"{rel}::{cname}: internal class with enable()/connect() must implement destroy(), disable(), or actor-bound cleanup()"
                        )

                has_disconnect = bool(re.search(r"\??\.(?:disconnect|disconnectObject)(?:\?\.)?\s*\(", body))
                has_source_remove = "GLib.Source.remove" in body
                has_remove_kb = "removeKeybinding" in body
                has_actor_destroy = bool(re.search(r"\??\.destroy(?:\?\.)?\s*\(", body))

                # Must perform active cleanup (signal disconnect, GLib.Source.remove, keybinding removal, or owned actor destroy)
                if not (has_disconnect or has_source_remove or has_remove_kb or has_actor_destroy):
                    violations.append(
                        f"{rel}::{cname}: lacks signal disconnect, GLib.Source.remove, removeKeybinding, or actor destroy cleanup"
                    )

                # Any class connecting to persistent Shell singletons MUST explicitly disconnect
                if self.PERSISTENT_CONNECT_RX.search(body) and not has_disconnect:
                    violations.append(
                        f"{rel}::{cname}: connects to persistent Shell singleton/settings without disconnect()/disconnectObject()"
                    )

                # Any class scheduling GLib timers/idles MUST call GLib.Source.remove
                if self.TIMER_CREATE_RX.search(body) and not has_source_remove:
                    violations.append(
                        f"{rel}::{cname}: schedules GLib timeout/idle without GLib.Source.remove() cleanup"
                    )

                # Keybinding & modal symmetry
                if "addKeybinding(" in body and not has_remove_kb:
                    violations.append(
                        f"{rel}::{cname}: calls addKeybinding() without matching removeKeybinding()"
                    )
                if "Main.pushModal(" in body and "Main.popModal(" not in body:
                    violations.append(
                        f"{rel}::{cname}: calls Main.pushModal() without matching Main.popModal()"
                    )

        self.assertGreaterEqual(checked_classes, 12, "Expected at least 12 stateful extension module classes audited")
        self.assertEqual(
            violations,
            [],
            "Extension lifecycle leak guard violations:\n  - " + "\n  - ".join(violations),
        )

    def test_extension_coordinator_disables_all_managers_and_settings_signal(self) -> None:
        ext_js = _lex_strip_js((EXT_DIR / "extension.js").read_text(encoding="utf-8"))
        classes = _extract_js_classes(ext_js)
        self.assertEqual(len(classes), 1, "extension.js should export a single coordinator class")
        _cname, _exp, body = classes[0]

        enable_m = re.search(r"enable\s*\(\)\s*\{(.*?)\n    \}", body, flags=re.DOTALL)
        disable_m = re.search(r"disable\s*\(\)\s*\{(.*?)\n    \}", body, flags=re.DOTALL)
        self.assertIsNotNone(enable_m, "extension.js missing enable()")
        self.assertIsNotNone(disable_m, "extension.js missing disable()")

        enable_body = enable_m.group(1)
        disable_body = disable_m.group(1)

        instantiated = set(re.findall(r"this\.(_[a-zA-Z0-9]+)\s*=\s*new\s+[A-Z][A-Za-z0-9_]*", enable_body))
        self.assertGreaterEqual(len(instantiated), 8)
        for field_name in sorted(instantiated):
            destroyed = (
                f"this.{field_name}?.destroy()" in disable_body
                or f"this.{field_name}.destroy()" in disable_body
                or f"this.{field_name}?.disable()" in disable_body
            )
            self.assertTrue(destroyed, f"extension.js disable() does not destroy/disable `{field_name}`")
            self.assertIn(f"this.{field_name} = null", disable_body)

        self.assertIn("disconnect(this._settingsSignalId)", disable_body)

    def test_start_menu_forbids_large_scale_and_rolls_back_open_failure(self) -> None:
        """M8.0 / M8.5 guard: startMenu.js must never reference undefined `largeScale` and open() must roll back."""
        start_menu_js = EXT_MODULES_DIR / "startMenu.js"
        stripped = _lex_strip_js(start_menu_js.read_text(encoding="utf-8"))

        self.assertIsNone(
            re.search(r"\blargeScale\b", stripped),
            "startMenu.js still contains undefined identifier `largeScale`",
        )

        open_body = _extract_js_method_body(stripped, "open")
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
            "startMenu.js open() must guard this._buildMenu() inside a try/catch rollback block",
        )
        assert build_guard is not None
        self.assertIn(
            "this.close(true)",
            build_guard.group("catch_blk"),
            "startMenu.js open() catch block must roll back via this.close(true)",
        )


class TestShutdownDialogM85RegressionGuard(unittest.TestCase):
    """M8.5 regression guards for 2K@125% Windows 7 Shut Down Windows dialog parity."""

    @staticmethod
    def _load_shutdown_module():
        spec = importlib.util.spec_from_file_location("aero7_shutdown_test_mod", SHUTDOWN_PY)
        assert spec and spec.loader
        mod = importlib.util.module_from_spec(spec)
        sys.modules[spec.name] = mod
        spec.loader.exec_module(mod)
        return mod

    def test_shutdown_dimensions_action_order_aliases_and_i18n(self) -> None:
        # ADR-0003: Win7 125% UI baseline (628x310, banner 90 @ 100% integer scale)
        mod = self._load_shutdown_module()
        self.assertEqual(mod.DIALOG_WIDTH, 628)
        self.assertEqual(mod.DIALOG_HEIGHT, 310)
        self.assertEqual(mod.BANNER_HEIGHT, 90)
        self.assertEqual(
            mod.ACTIONS,
            ("switch-user", "logout", "restart", "sleep", "shutdown"),
        )
        self.assertEqual(mod.DEFAULT_ACTION, "shutdown")

        # Verify all CLI aliases remain valid and map cleanly into ACTIONS
        self.assertGreaterEqual(len(mod.ACTION_ALIASES), 20)
        for alias, target in mod.ACTION_ALIASES.items():
            self.assertIn(target, mod.ACTIONS, f"Alias `{alias}` maps to invalid action `{target}`")
            self.assertEqual(mod.normalize_action(alias), target)

        parsed = mod.parse_cli_args(["--action=restart", "--dry-run"])
        self.assertEqual(parsed.action, "restart")
        self.assertTrue(parsed.dry_run)

        # Verify all 5 languages stay in lockstep for all 5 action labels & descriptions
        expected_langs = {"en", "zh-CN", "zh-TW", "ja", "ko"}
        self.assertEqual(set(mod.SHUTDOWN_STRINGS.keys()), expected_langs)
        en_keys = set(mod.SHUTDOWN_STRINGS["en"].keys())
        for lang in expected_langs:
            self.assertEqual(set(mod.SHUTDOWN_STRINGS[lang].keys()), en_keys)
            for action_id in mod.ACTIONS:
                self.assertIn(f"action.{action_id}.label", mod.SHUTDOWN_STRINGS[lang])
                self.assertIn(f"action.{action_id}.desc", mod.SHUTDOWN_STRINGS[lang])

    def test_shutdown_hides_close_button_and_configures_arrowless_sharp_dropdown(self) -> None:
        py_raw = SHUTDOWN_PY.read_bytes()
        css_raw = SHUTDOWN_CSS.read_bytes()
        self.assertNotIn(b"\r\n", py_raw, "aero7_shutdown.py must use Unix LF")
        self.assertNotIn(b"\r\n", css_raw, "shutdown.css must use Unix LF")

        py_src = py_raw.decode("utf-8")
        css_src = css_raw.decode("utf-8")

        # Compatible show_close_button=False forwarding + defensive aero7-caption-wrap hiding
        self.assertIn("show_close_button", py_src)
        self.assertIn("aero7-caption-wrap", py_src)
        self.assertIn("set_visible(False)", py_src)

        # Seamless #f0f0f0 banner with no bottom divider helper
        self.assertNotIn("_draw_banner_divider", py_src)
        self.assertRegex(
            css_src,
            r"drawingarea\.aero7-shutdown-banner\s*\{[^}]*background-color:\s*#f0f0f0\s*;",
        )

        # Custom SignalListItemFactory (no GTK4 checkmark column) + arrowless sharp popover
        self.assertIn("Gtk.SignalListItemFactory", py_src)
        self.assertIn(".set_factory(", py_src)
        self.assertIn(".set_list_factory(", py_src)
        self.assertIn("set_has_arrow(False)", py_src)
        self.assertIn("Gtk.PositionType.BOTTOM", py_src)
        self.assertIn("set_size_request(", py_src)

        # 1:1 Win7 CBS_DROPDOWNLIST & bottom button CSS checks (ADR-0003 Win7 125% baseline)
        self.assertIn("border: 1px solid #646464;", css_src)
        self.assertIn("border-radius: 0;", css_src)
        self.assertIn("min-height: 21px;", css_src)
        self.assertIn("background-color: #3399ff;", css_src)
        self.assertIn("border-color: #2c628b;", css_src)
        self.assertIn("min-width: 98px;", css_src)
        self.assertIn("min-height: 27px;", css_src)


class TestPackagingSpecAndCleanroomRelease(unittest.TestCase):
    """Validates RPM spec, packaging docs, release packager dry-run, and isolated clean-room archive."""

    def test_rpm_spec_completeness_and_non_destructive_layout(self) -> None:
        self.assertTrue(RPM_SPEC_FILE.is_file(), f"Missing RPM spec: {RPM_SPEC_FILE}")
        raw = RPM_SPEC_FILE.read_bytes()
        self.assertNotIn(b"\r\n", raw, "packaging/aero7-glass-suite.spec must use Unix LF")
        spec = raw.decode("utf-8")

        for required_tag in (
            "Name:",
            "Version:",
            "Release:",
            "License:",
            "BuildArch:      noarch",
            "%description",
            "%prep",
            "%build",
            "%install",
            "%files",
            "%changelog",
        ):
            self.assertIn(required_tag, spec, f"RPM spec missing required section/tag: {required_tag}")

        # Verify all mandated EL10 runtime dependencies are declared under Requires:
        requires_lines = [
            ln.split(":", 1)[1].strip()
            for ln in spec.splitlines()
            if ln.startswith("Requires:")
        ]
        requires_blob = "\n".join(requires_lines)
        for dep in (
            "gnome-shell >= 47",
            "python3-gobject",
            "gtk4",
            "libadwaita",
            "librsvg2-tools",
            "glib2",
            "NetworkManager",
            "wireplumber",
        ):
            self.assertIn(dep, requires_blob, f"RPM spec missing required EL10 dependency: {dep}")

        # Verify clean installation prefix & user-space wrappers without clobbering system files
        self.assertIn("%{_datadir}/%{name}", spec)
        self.assertIn("/usr/share/aero7-glass-suite/", spec)
        self.assertIn("%{_bindir}/aero7-glass-setup", spec)
        self.assertIn("%{_bindir}/aero7-glass-rollback", spec)
        self.assertNotIn("glib-compile-resources", spec, "RPM spec must never patch GDM gresource at install time")

    def test_packaging_readme_and_build_release_hygiene(self) -> None:
        for path in (PACKAGING_README, BUILD_RELEASE_SCRIPT):
            self.assertTrue(path.is_file(), f"Missing packaging file: {path}")
            self.assertNotIn(b"\r\n", path.read_bytes(), f"{path.name} must use Unix LF")

        readme_text = PACKAGING_README.read_text(encoding="utf-8")
        for kw in ("build_release.py", "rpmbuild", "SHA256SUMS", "aero7-glass-setup", "aero7-glass-rollback"):
            self.assertIn(kw, readme_text, f"packaging/README.md missing expected topic `{kw}`")

        # Verify packaging/build_release.py uses strictly Python stdlib (zero third-party deps)
        stdlib = set(sys.stdlib_module_names)
        tree = ast.parse(BUILD_RELEASE_SCRIPT.read_text(encoding="utf-8"), filename=str(BUILD_RELEASE_SCRIPT))
        third_party: list[str] = []
        for node in ast.walk(tree):
            if isinstance(node, ast.Import):
                for alias in node.names:
                    top = alias.name.split(".")[0]
                    if top not in stdlib:
                        third_party.append(alias.name)
            elif isinstance(node, ast.ImportFrom):
                if node.level == 0 and node.module:
                    top = node.module.split(".")[0]
                    if top not in stdlib:
                        third_party.append(node.module)
        self.assertEqual(third_party, [], f"build_release.py must be stdlib-only; found: {third_party}")

    def test_build_release_dry_run_passes_cleanroom_checks(self) -> None:
        with tempfile.TemporaryDirectory(prefix="aero7_dryrun_") as td:
            out_dir = Path(td) / "out"
            proc = subprocess.run(
                [
                    sys.executable,
                    str(BUILD_RELEASE_SCRIPT),
                    "--version",
                    "1.0.0",
                    "--out",
                    str(out_dir),
                    "--dry-run",
                ],
                cwd=str(REPO_ROOT),
                capture_output=True,
                text=True,
                encoding="utf-8",
                errors="replace",
                timeout=120,
            )
            combined = f"STDOUT:\n{proc.stdout}\nSTDERR:\n{proc.stderr}"
            self.assertEqual(proc.returncode, 0, f"build_release.py --dry-run failed:\n{combined}")
            self.assertIn("Clean-room verification PASSED", proc.stdout)
            self.assertIn("15/15 groups", proc.stdout)
            self.assertIn("29/29 WAV files", proc.stdout)
            self.assertIn("0 CRLF", proc.stdout)
            self.assertIn("0 violations", proc.stdout)
            # --dry-run must NOT write archive artifacts into out_dir
            self.assertFalse(out_dir.exists(), "--dry-run should not create output archive directory")

    def test_build_release_archive_and_sha256sums_isolated(self) -> None:
        with tempfile.TemporaryDirectory(prefix="aero7_rel_out_") as td:
            out_dir = Path(td)
            proc = subprocess.run(
                [
                    sys.executable,
                    str(BUILD_RELEASE_SCRIPT),
                    "--version",
                    "1.0.0",
                    "--out",
                    str(out_dir),
                ],
                cwd=str(REPO_ROOT),
                capture_output=True,
                text=True,
                encoding="utf-8",
                errors="replace",
                timeout=120,
            )
            combined = f"STDOUT:\n{proc.stdout}\nSTDERR:\n{proc.stderr}"
            self.assertEqual(proc.returncode, 0, f"build_release.py failed:\n{combined}")

            archive_name = "aero7-glass-suite-1.0.0-almalinux10.tar.gz"
            archive_path = out_dir / archive_name
            sums_path = out_dir / "SHA256SUMS"
            self.assertTrue(archive_path.is_file(), f"Missing release archive {archive_name}")
            self.assertTrue(sums_path.is_file(), "Missing SHA256SUMS")

            sums_raw = sums_path.read_bytes()
            self.assertNotIn(b"\r\n", sums_raw, "SHA256SUMS must use Unix LF")
            expected_digest = hashlib.sha256(archive_path.read_bytes()).hexdigest()
            self.assertEqual(sums_raw.decode("utf-8").strip(), f"{expected_digest}  {archive_name}")

            # Audit tarball contents directly
            manifest = json.loads(MANIFEST_FILE.read_text(encoding="utf-8"))
            cursor_canonicals = set(manifest["cursor_aliases"].keys())
            self.assertEqual(len(cursor_canonicals), 15)

            found_files: set[str] = set()
            wav_members: list[str] = []
            png_members: list[str] = []
            crlf_members: list[str] = []
            forbidden_hits: list[str] = []
            prefix = "aero7-glass-suite-1.0.0/"

            with tarfile.open(archive_path, "r:gz") as tf:
                for member in tf.getmembers():
                    if not member.isfile():
                        continue
                    self.assertTrue(
                        member.name.startswith(prefix),
                        f"Archive member outside version root '{prefix}': {member.name}",
                    )
                    rel = member.name[len(prefix) :]
                    found_files.add(rel)

                    lower_rel = rel.lower()
                    if any(seg in lower_rel.split("/") for seg in ("fonts", "local-assets", "extracted")):
                        forbidden_hits.append(rel)
                    if Path(rel).suffix.lower() in {".dll", ".exe", ".msstyles", ".ttf", ".otf", ".cur", ".ani", ".ico", ".key", ".pem"}:
                        forbidden_hits.append(rel)
                    if Path(rel).name.lower() in {"agents.md", "deploy.local.json", ".env"}:
                        forbidden_hits.append(rel)

                    if rel.startswith("sounds/Aero7-Sounds/stereo/") and rel.endswith(".wav"):
                        wav_members.append(rel)
                    if rel.endswith(".png"):
                        png_members.append(rel)

                    if Path(rel).suffix.lower() in {".sh", ".css", ".js", ".py", ".json", ".xml", ".md", ".theme"} or Path(rel).name == "LICENSE":
                        fh = tf.extractfile(member)
                        assert fh is not None
                        if b"\r\n" in fh.read():
                            crlf_members.append(rel)

            self.assertEqual(forbidden_hits, [], f"Forbidden clean-room files inside tarball: {forbidden_hits}")
            self.assertEqual(crlf_members, [], f"CRLF detected inside tarball text files: {crlf_members}")
            self.assertEqual(len(wav_members), 29, f"Expected 29 primary Aero7-Sounds WAV files in tarball, found {len(wav_members)}")
            self.assertIn("wallpapers/aero7-logon-brand.png", png_members, "Missing clean-room logon brand watermark PNG in tarball")
            rel_mod = _load_release_module()
            allowed_logon_pngs = {f"logon/{name}" for name in rel_mod.ALLOWED_LOGON_SPRITE_PNGS}
            allowed_atlas_pngs = {f"atlas/{name}" for name in rel_mod.ALLOWED_ATLAS_PNGS}
            allowed_brand_pngs = {"wallpapers/aero7-logon-brand.png", "wallpapers/aero7-logon-brand-zh.png"}
            self.assertIn("atlas/atlas.json", found_files, "Missing clean-room atlas/atlas.json in tarball")
            self.assertTrue(allowed_atlas_pngs.issubset(set(png_members)), "Missing clean-room atlas PNGs in tarball")
            avatar_pngs = [
                p for p in png_members
                if p not in allowed_brand_pngs and p not in allowed_logon_pngs and p not in allowed_atlas_pngs
            ]
            self.assertGreaterEqual(len(avatar_pngs), 8)
            for p in avatar_pngs:
                self.assertRegex(p, r"^avatars/aero7-[a-z0-9-]+\.png$", f"Unexpected PNG in clean-room tarball: {p}")

            # Verify all 7 theme wallpaper suites and 6 additional sound schemes are present in clean-room tarball
            for theme_id in ("windows7", "architecture", "characters", "landscapes", "nature", "scenes", "china"):
                theme_svgs = [
                    rel for rel in found_files
                    if rel.startswith(f"wallpapers/themes/{theme_id}/") and rel.endswith(".svg")
                ]
                self.assertGreaterEqual(len(theme_svgs), 2, f"Missing theme SVGs for '{theme_id}' in release tarball")
            for scheme in (
                "Aero7-Sounds-Cityscape",
                "Aero7-Sounds-Characters",
                "Aero7-Sounds-Landscape",
                "Aero7-Sounds-Garden",
                "Aero7-Sounds-Afternoon",
                "Aero7-Sounds-Calligraphy",
            ):
                self.assertIn(f"sounds/{scheme}/index.theme", found_files, f"Missing {scheme}/index.theme in tarball")
                scheme_wavs = [
                    rel for rel in found_files
                    if rel.startswith(f"sounds/{scheme}/stereo/") and rel.endswith(".wav")
                ]
                self.assertGreaterEqual(len(scheme_wavs), 15, f"Missing WAV files for {scheme} in tarball")

            for req in (
                "README.md",
                "LICENSE",
                "INSTALL_GUIDE.md",
                "RELEASE_NOTES.md",
                "install.sh",
                "uninstall.sh",
                "apps/shutdown/aero7_shutdown.py",
            ):
                self.assertIn(req, found_files, f"Release tarball missing `{req}`")
            for cname in cursor_canonicals:
                self.assertIn(f"cursors/Aero7-Cursors/cursors/{cname}", found_files, f"Missing XCursor `{cname}` in tarball")

    def test_cleanroom_verifier_rejects_injected_violations(self) -> None:
        """Negative tests proving verify_cleanroom_tree actively blocks copyright, secret, and CRLF leaks."""
        mod = _load_release_module()
        with tempfile.TemporaryDirectory(prefix="aero7_neg_") as td:
            base = Path(td) / "base"
            mod.run_cleanroom_build(base, repo_root=REPO_ROOT)
            mod.attach_release_docs(base, repo_root=REPO_ROOT)

            baseline = mod.verify_cleanroom_tree(base, manifest_path=MANIFEST_FILE)
            self.assertTrue(baseline.ok, f"Baseline cleanroom tree unexpectedly failed: {baseline.errors}")

            # Case 1: Proprietary Windows binary (.dll with MZ header)
            case1 = Path(td) / "case_dll"
            shutil.copytree(base, case1)
            (case1 / "shell32.dll").write_bytes(b"MZ\x90\x00fake-pe")
            rep1 = mod.verify_cleanroom_tree(case1, manifest_path=MANIFEST_FILE)
            self.assertFalse(rep1.ok)
            self.assertTrue(any(".dll" in e or "MZ" in e for e in rep1.errors))

            # Case 2: Credential file (deploy.local.json)
            case2 = Path(td) / "case_cred"
            shutil.copytree(base, case2)
            (case2 / "deploy.local.json").write_text('{"host": "192.168.10.250"}\n', encoding="utf-8")
            rep2 = mod.verify_cleanroom_tree(case2, manifest_path=MANIFEST_FILE)
            self.assertFalse(rep2.ok)
            self.assertTrue(any("credential" in e.lower() or "deploy.local.json" in e for e in rep2.errors))

            # Case 3: CRLF injection in install.sh
            case3 = Path(td) / "case_crlf"
            shutil.copytree(base, case3)
            orig = (case3 / "install.sh").read_bytes()
            (case3 / "install.sh").write_bytes(orig.replace(b"\n", b"\r\n", 1))
            rep3 = mod.verify_cleanroom_tree(case3, manifest_path=MANIFEST_FILE)
            self.assertFalse(rep3.ok)
            self.assertTrue(any("CRLF" in e for e in rep3.errors))

            # Case 4: Unauthorized BYOA PNG sprite outside procedural avatar/logon-brand allowlist
            case4 = Path(td) / "case_byoa_png"
            shutil.copytree(base, case4)
            (case4 / "wallpapers" / "aero7-desktop.png").write_bytes(b"\x89PNG\r\n\x1a\nfake")
            rep4 = mod.verify_cleanroom_tree(case4, manifest_path=MANIFEST_FILE)
            self.assertFalse(rep4.ok)
            self.assertTrue(any("Unauthorized PNG" in e for e in rep4.errors))

            # Case 5: Unauthorized WAV outside the 7 frozen Aero7-Sounds* schemes
            case5 = Path(td) / "case_bad_wav"
            shutil.copytree(base, case5)
            bad_wav = case5 / "sounds" / "Windows-Proprietary" / "stereo" / "bell.wav"
            bad_wav.parent.mkdir(parents=True, exist_ok=True)
            bad_wav.write_bytes(b"RIFF\x24\x00\x00\x00WAVEfmt " + b"\x00" * 32)
            rep5 = mod.verify_cleanroom_tree(case5, manifest_path=MANIFEST_FILE)
            self.assertFalse(rep5.ok)
            self.assertTrue(any("Unauthorized WAV" in e for e in rep5.errors))


class TestReleaseGovernanceDocs(unittest.TestCase):
    """Verifies ADR-0001 and v1.0 Release Notes exist, are Unix LF, and cover all locked decisions."""

    def test_adr_0001_exists_and_covers_five_locks(self) -> None:
        self.assertTrue(ADR_FILE.is_file(), f"Missing ADR file: {ADR_FILE}")
        raw = ADR_FILE.read_bytes()
        self.assertNotIn(b"\r\n", raw, "ADR-0001 must use Unix LF")
        txt = raw.decode("utf-8")
        for marker in (
            "Shell.BlurEffect",
            "Windows 10",
            "BYOA",
            "GSettings",
            "potplayer-linux",
        ):
            self.assertIn(marker, txt, f"ADR-0001 missing expected architecture lock keyword `{marker}`")

    def test_release_notes_v1_0_exists_and_is_complete(self) -> None:
        self.assertTrue(RELEASE_NOTES_FILE.is_file(), f"Missing Release Notes: {RELEASE_NOTES_FILE}")
        raw = RELEASE_NOTES_FILE.read_bytes()
        self.assertNotIn(b"\r\n", raw, "RELEASE_NOTES_v1.0.md must use Unix LF")
        txt = raw.decode("utf-8")
        for marker in (
            "v1.0",
            "AlmaLinux 10",
            "aero7-glass-suite-1.0.0-almalinux10.tar.gz",
            "SHA256SUMS",
            "--with-gdm",
            "--restore-gdm",
            "Ctrl+Shift+Esc",
            "Super+Tab",
        ):
            self.assertIn(marker, txt, f"RELEASE_NOTES_v1.0.md missing expected content `{marker}`")


if __name__ == "__main__":
    unittest.main()
