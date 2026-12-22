#!/usr/bin/env python3
"""
Track 3 Regression & Mechanism Alignment Test Suite:
Win7 LogonUI Credential Provider / Ease of Access / Hibernate & UxTheme Cross-Fade / GTK3 Parity.

Covers all 4 verified Win7 mechanism alignments:
  1. LogonUI Credential Provider State Machine, Caps Lock Anchor & Esc Reset
     (`src/logon/logonAuthPrompt.js`, `src/logon/logonUserWall.js`, `src/logon/logonCore.js`)
  2. LogonUI Modal Ease of Access Dialog (`Win+U`) & Power Split Popup Hibernate
     (`src/logon/logonChrome.js`, `src/logon/logonConstants.js`, `src/logon/stylesheet.css`)
  3. UxTheme Interpolatable Cross-Fade Transitions, Default Pulse, TreeView Auto-Fade Expanders &
     Dedicated Valid GTK3 CSS (`src/tools/msstyles_compiler.py`, `gtk-4.0/gtk.css.tmpl`, `gtk-3.0/gtk.css.tmpl`)
  4. Symmetric `gtk-3.0/settings.ini` (`gtk-auto-mnemonics=1`, `gtk-overlay-scrolling=0`)
     (`src/scripts/install.sh`, `src/scripts/uninstall.sh`)

Pure Python standard library unittest (zero external deps).
"""

from __future__ import annotations

import json
import re
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]
SRC_DIR = REPO_ROOT / "src"
LOGON_DIR = SRC_DIR / "logon"
TOOLS_DIR = SRC_DIR / "tools"
GTK4_TMPL = SRC_DIR / "themes" / "gtk-4.0" / "gtk.css.tmpl"
GTK3_TMPL = SRC_DIR / "themes" / "gtk-3.0" / "gtk.css.tmpl"
INSTALL_SH = SRC_DIR / "scripts" / "install.sh"
UNINSTALL_SH = SRC_DIR / "scripts" / "uninstall.sh"
TOKENS_PATH = REPO_ROOT / "tokens" / "aero7-tokens.json"

if str(TOOLS_DIR) not in sys.path:
    sys.path.insert(0, str(TOOLS_DIR))

import msstyles_compiler  # noqa: E402

LANGS = ("en", "zh-CN", "zh-TW", "ja", "ko")


def _find_bash() -> str | None:
    found = shutil.which("bash")
    if found and not found.lower().endswith("\\system32\\bash.exe"):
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
    return found


def _strip_css_comments(css: str) -> str:
    return re.sub(r"/\*.*?\*/", "", css, flags=re.DOTALL)


def _full_mock_gtk_sprites() -> dict[str, dict]:
    names = [
        "btn-normal.png",
        "btn-hover.png",
        "btn-pressed.png",
        "btn-disabled.png",
        "btn-defaulted.png",
        "btn-defaulted-anim.png",
        "check-unchecked-normal.png",
        "check-unchecked-hover.png",
        "check-unchecked-pressed.png",
        "check-unchecked-disabled.png",
        "check-checked-normal.png",
        "check-checked-hover.png",
        "check-checked-pressed.png",
        "check-checked-disabled.png",
        "check-mixed-normal.png",
        "check-mixed-hover.png",
        "radio-unchecked-normal.png",
        "radio-unchecked-hover.png",
        "radio-unchecked-pressed.png",
        "radio-unchecked-disabled.png",
        "radio-checked-normal.png",
        "radio-checked-hover.png",
        "radio-checked-pressed.png",
        "radio-checked-disabled.png",
        "trackbar-thumb-bottom-normal.png",
        "trackbar-thumb-bottom-hover.png",
        "trackbar-thumb-bottom-pressed.png",
        "trackbar-thumb-bottom-disabled.png",
        "trackbar-thumb-right-normal.png",
        "trackbar-thumb-right-hover.png",
        "trackbar-thumb-right-pressed.png",
        "progress-trough.png",
        "progress-fill-normal.png",
        "progress-fill-paused.png",
        "progress-fill-error.png",
        "scrollbar-thumb-vert-normal.png",
        "scrollbar-thumb-vert-hover.png",
        "scrollbar-thumb-vert-pressed.png",
        "scrollbar-thumb-horz-normal.png",
        "scrollbar-thumb-horz-hover.png",
        "scrollbar-thumb-horz-pressed.png",
        "scrollbar-gripper-vert-normal.png",
        "scrollbar-gripper-vert-hover.png",
        "scrollbar-gripper-vert-pressed.png",
        "scrollbar-gripper-horz-normal.png",
        "scrollbar-gripper-horz-hover.png",
        "scrollbar-gripper-horz-pressed.png",
        "tab-normal.png",
        "tab-hover.png",
        "tab-selected.png",
        "tooltip-bg.png",
        "treeview-chevron-closed.png",
        "treeview-chevron-open.png",
        "treeview-chevron-closed-hover.png",
        "treeview-chevron-open-hover.png",
    ]
    for d in ("up", "down", "left", "right"):
        for st in ("normal", "hover", "pressed", "disabled"):
            names.append(f"scrollbar-arrow-{d}-{st}.png")
            names.append(f"scrollbar-arrow-bg-{d}-{st}.png")
        names.append(f"scrollbar-arrow-bg-{d}-trackhover.png")
    return {n: {} for n in names}


class TestMech1LogonCredentialStateMachine(unittest.TestCase):
    """Mechanism 1: LogonUI Caps Lock anchor/focus guard, Esc -> Switch User, reset cleanup & PAM cancel."""

    @classmethod
    def setUpClass(cls) -> None:
        cls.auth_js = (LOGON_DIR / "logonAuthPrompt.js").read_text(encoding="utf-8")
        cls.wall_js = (LOGON_DIR / "logonUserWall.js").read_text(encoding="utf-8")
        cls.core_js = (LOGON_DIR / "logonCore.js").read_text(encoding="utf-8")

    def test_capslock_balloon_strict_anchor_and_password_focus_guard(self) -> None:
        # Strict anchor: _gdmOtherUserMode ? _otherUserPassEntry : authPrompt._entryArea
        self.assertRegex(
            self.auth_js,
            r"const\s+anchor\s*=\s*engine\._gdmOtherUserMode\s*\?\s*engine\._otherUserPassEntry\s*:\s*authPrompt\?\._entryArea\s*;",
        )
        # Must NOT fall back to authPrompt._mainBox in positionFloatingCapsLockBalloon
        pos_fn = re.search(
            r"export function positionFloatingCapsLockBalloon\([^)]*\)\s*\{(.*?)^\}",
            self.auth_js,
            flags=re.MULTILINE | re.DOTALL,
        )
        self.assertIsNotNone(pos_fn, "positionFloatingCapsLockBalloon missing")
        self.assertNotIn("_mainBox", pos_fn.group(1))
        self.assertIn("anchor.visible === false", pos_fn.group(1))

        # Password focus guard: never show when username entry has focus or authPrompt/form is hidden
        self.assertIn("export function isActivePasswordFieldFocused(", self.auth_js)
        self.assertIn("_entryHasKeyFocus(engine._otherUserNameEntry)", self.auth_js)
        self.assertIn("activeEntry === authPrompt._textEntry", self.auth_js)
        self.assertIn("isActivePasswordFieldFocused(engine, authPrompt)", self.auth_js)

        # Entry focus signals wired to sync Caps Lock balloon immediately
        self.assertIn("entry, 'key-focus-in', onStateChange", self.auth_js)
        self.assertIn("entry, 'key-focus-out', onStateChange", self.auth_js)

    def test_escape_routes_through_invoke_switch_user_and_reset_clears_other_user_state(self) -> None:
        # Escape handling on dialog (captured-event), authPrompt (key-press-event), and Other User form
        self.assertIn("handleAuthPromptKeyPress(", self.auth_js)
        self.assertIn("engine._invokeSwitchUser(dialog)", self.auth_js)
        self.assertIn("authPrompt, 'key-press-event'", self.auth_js)
        self.assertIn("dialog, 'captured-event'", self.core_js)
        self.assertIn("handleAuthPromptKeyPress(this, dialog, promptActor, event)", self.core_js)
        self.assertIn("Clutter.KEY_Escape", self.wall_js)
        self.assertIn("invokeSwitchUser(engine, dialog)", self.wall_js)

        # authPrompt 'reset' signal clears _pendingOtherUserPassword and _gdmOtherUserMode
        # on full reset while preserving them across GNOME 49 soft-reset (REUSE_USERNAME)
        reset_blk = re.search(
            r"authPrompt,\s*'reset',\s*\([^)]*\)\s*=>\s*\{(.*?)^\s*\}\);",
            self.auth_js,
            flags=re.MULTILINE | re.DOTALL,
        )
        self.assertIsNotNone(reset_blk, "authPrompt reset handler missing")
        body = reset_blk.group(1)
        self.assertIn("RESET_TYPE.REUSE_USERNAME", body)
        self.assertIn("engine._pendingOtherUserPassword = null;", body)
        self.assertIn("engine._gdmOtherUserMode = false;", body)
        self.assertIn("_enteringOtherUserMode", body)

    def test_dismiss_error_state_cancels_active_pam_session_before_reset(self) -> None:
        self.assertIn("function cancelActivePamSession(authPrompt)", self.auth_js)
        self.assertIn("authPrompt._userVerifier.cancel()", self.auth_js)

        dismiss_blk = re.search(
            r"export function dismissErrorState\([^)]*\)\s*\{(.*?)^\}",
            self.auth_js,
            flags=re.MULTILINE | re.DOTALL,
        )
        self.assertIsNotNone(dismiss_blk, "dismissErrorState missing")
        body = dismiss_blk.group(1)
        cancel_idx = body.find("cancelActivePamSession(authPrompt)")
        reset_idx = body.find("authPrompt.reset?.()")
        self.assertGreaterEqual(cancel_idx, 0, "dismissErrorState must call cancelActivePamSession")
        self.assertGreater(reset_idx, cancel_idx, "PAM cancel must happen BEFORE authPrompt.reset()")
        self.assertIn("authPrompt.begin(", body)


class TestMech2EaseOfAccessModalAndHibernate(unittest.TestCase):
    """Mechanism 2: Centered Win7 Aero Modal Ease of Access (Win+U), 5-lang i18n, and logind Hibernate."""

    @classmethod
    def setUpClass(cls) -> None:
        cls.chrome_js = (LOGON_DIR / "logonChrome.js").read_text(encoding="utf-8")
        cls.consts_js = (LOGON_DIR / "logonConstants.js").read_text(encoding="utf-8")
        cls.core_js = (LOGON_DIR / "logonCore.js").read_text(encoding="utf-8")
        cls.css_text = (LOGON_DIR / "stylesheet.css").read_text(encoding="utf-8")

    def test_ease_of_access_modal_dialog_bindings_and_win_u_shortcut(self) -> None:
        # toggleA11yMenu delegates to centered modal openEaseOfAccessDialog (not openWin32PopupMenu)
        toggle_blk = re.search(
            r"export function toggleA11yMenu\([^)]*\)\s*\{(.*?)^\}",
            self.chrome_js,
            flags=re.MULTILINE | re.DOTALL,
        )
        self.assertIsNotNone(toggle_blk)
        self.assertIn("openEaseOfAccessDialog(", toggle_blk.group(1))
        self.assertNotIn("openWin32PopupMenu(", toggle_blk.group(1))

        # All 7 required GNOME GSettings schemas & keys bound in openEaseOfAccessDialog
        for token in (
            "org.gnome.desktop.a11y.applications",
            "org.gnome.desktop.a11y.keyboard",
            "org.gnome.desktop.a11y.interface",
            "org.gnome.desktop.interface",
            "screen-reader-enabled",
            "screen-keyboard-enabled",
            "screen-magnifier-enabled",
            "high-contrast",
            "HighContrast",
            "stickykeys-enable",
            "slowkeys-enable",
            "bouncekeys-enable",
            "aero7-a11y-modal-dialog",
            "aero7-a11y-btn-ok",
            "aero7-a11y-btn-cancel",
            "aero7-a11y-btn-apply",
        ):
            self.assertIn(token, self.chrome_js, f"Missing Ease of Access modal binding/element: {token}")

        # Keyboard shortcuts: Esc cancels, Enter applies & closes, Win+U toggles modal
        self.assertIn("Clutter.KEY_Escape", self.chrome_js)
        self.assertIn("Clutter.KEY_Return", self.chrome_js)
        self.assertIn("Clutter.ModifierType.MOD4_MASK", self.chrome_js)
        self.assertIn("Clutter.ModifierType.MOD4_MASK", self.core_js)
        self.assertIn("Clutter.KEY_u", self.core_js)
        self.assertIn("_toggleA11yMenu(", self.core_js)

    def test_hibernate_async_probe_cache_and_power_split_popup(self) -> None:
        self.assertIn("export function probeCanHibernate(", self.chrome_js)
        self.assertIn("'CanHibernate'", self.chrome_js)
        self.assertIn("verdict === 'yes' || verdict === 'challenge'", self.chrome_js)
        self.assertIn("_canHibernateCache", self.chrome_js)
        self.assertIn("engine._t('hibernate')", self.chrome_js)
        self.assertIn("callLogindPower('Hibernate')", self.chrome_js)
        self.assertIn("probeCanHibernate(engine);", self.chrome_js)
        self.assertIn("this._canHibernateCache = null;", self.core_js)

    def test_five_language_i18n_parity_for_a11y_and_hibernate(self) -> None:
        blocks = re.findall(
            r"^\s*(?:'(en|zh-CN|zh-TW|ja|ko)'|(en|ja|ko))\s*:\s*\{(.*?)^\s*\},?",
            self.consts_js,
            flags=re.MULTILINE | re.DOTALL,
        )
        by_lang: dict[str, set[str]] = {}
        for q_lg, bare_lg, body in blocks:
            lg = q_lg or bare_lg
            keys = set(re.findall(r"^\s*([A-Za-z_][A-Za-z0-9_]*)\s*:", body, flags=re.MULTILINE))
            by_lang[lg] = keys

        required_new_keys = {
            "apply",
            "a11yDialogSubtitle",
            "a11yMagnifier",
            "a11yStickyKeys",
            "a11ySlowKeys",
            "a11yBounceKeys",
            "hibernate",
        }
        for lg in LANGS:
            self.assertIn(lg, by_lang, f"Missing locale block '{lg}' in logonConstants.js")
            missing_req = required_new_keys - by_lang[lg]
            self.assertEqual(missing_req, set(), f"Locale '{lg}' missing keys: {missing_req}")
            self.assertEqual(by_lang[lg], by_lang["en"], f"Locale '{lg}' key mismatch vs 'en'")

    def test_strict_st_css_and_lf_across_all_src_logon_files(self) -> None:
        shadow_re = re.compile(r"(box-shadow|text-shadow)\s*:\s*([^;'\"}\n]+)")
        color_re = re.compile(r"rgba?\([^)]*\)")
        bad_bg_re = re.compile(r"background-size\s*:\s*(?:cover|contain|[^;'\"}\n]*%)", re.IGNORECASE)
        neg_margin_re = re.compile(r"margin-(?:top|bottom|left|right)\s*:\s*-")

        for path in sorted(LOGON_DIR.iterdir()):
            if not path.is_file():
                continue
            raw = path.read_bytes()
            self.assertNotIn(b"\r\n", raw, f"CRLF detected in {path.name}")
            if path.suffix not in (".js", ".css"):
                continue
            text = raw.decode("utf-8")
            for lineno, line in enumerate(text.splitlines(), 1):
                for m in shadow_re.finditer(line):
                    stripped = color_re.sub("COLOR", m.group(2))
                    self.assertNotIn(",", stripped, f"Multi-layer St shadow in {path.name}:{lineno}: {m.group(0)}")
                self.assertIsNone(bad_bg_re.search(line), f"Forbidden St background-size in {path.name}:{lineno}: {line.strip()}")
                self.assertIsNone(neg_margin_re.search(line), f"Negative St margin in {path.name}:{lineno}: {line.strip()}")


class TestMech3UxThemeCrossFadeAndDedicatedGtk3Css(unittest.TestCase):
    """Mechanism 3: Interpolatable PushButton cross-fade, 2000ms default pulse, TreeView auto-fade, dedicated GTK3 CSS."""

    @classmethod
    def setUpClass(cls) -> None:
        cls.sprites = _full_mock_gtk_sprites()
        cls.transitions = {
            "Button:p1": {"normal_to_hot_ms": 225, "hot_to_normal_ms": 1000, "normal_to_pressed_ms": 150},
            "Edit:p7": {"normal_to_hot_ms": 225, "hot_to_normal_ms": 635},
        }
        cls.gtk4_css = msstyles_compiler._generate_gtk4_uxtheme_css(cls.sprites, cls.transitions)
        cls.gtk3_css = msstyles_compiler._generate_gtk3_uxtheme_css(cls.sprites, cls.transitions)

    def test_gtk4_interpolatable_pushbutton_crossfade_and_default_pulse(self) -> None:
        # Must NEVER override GTK4 windowcontrols caption buttons (.minimize/.maximize/.close/.aero7-cap-btn)
        self.assertIn(":not(.minimize):not(.maximize):not(.close):not(.aero7-cap-btn)", self.gtk4_css)
        self.assertIn(":not(.minimize):not(.maximize):not(.close)", self.gtk3_css)
        self.assertIn(
            "transition: background-image 1000ms ease-out, background-color 1000ms ease-out, border-color 1000ms ease-out, box-shadow 1000ms ease-out;",
            self.gtk4_css,
        )
        self.assertIn(
            "transition: background-image 225ms ease-out, background-color 225ms ease-out, border-color 225ms ease-out, box-shadow 225ms ease-out;",
            self.gtk4_css,
        )
        self.assertIn(
            "transition: background-image 150ms ease-out, background-color 150ms ease-out, border-color 150ms ease-out, box-shadow 150ms ease-out;",
            self.gtk4_css,
        )
        # Interactive button disables discrete border-image so box-shadow & background-image interpolate smoothly
        self.assertIn("border-image: none;", self.gtk4_css)
        self.assertIn('url("assets/msstyles/btn-normal.png")', self.gtk4_css)
        self.assertIn('url("assets/msstyles/btn-hover.png")', self.gtk4_css)
        self.assertIn('url("assets/msstyles/btn-pressed.png")', self.gtk4_css)

        # 2000ms default button breathing pulse animating btn-defaulted.png <-> btn-defaulted-anim.png
        self.assertIn("@keyframes aero7-uxtheme-default-pulse", self.gtk4_css)
        self.assertIn('url("assets/msstyles/btn-defaulted.png")', self.gtk4_css)
        self.assertIn('url("assets/msstyles/btn-defaulted-anim.png")', self.gtk4_css)
        self.assertIn("animation: aero7-uxtheme-default-pulse 2000ms ease-in-out infinite;", self.gtk4_css)

        # TreeView auto-fade expanders (TVS_EX_FADEINOUTEXPANDOS) in GTK4
        self.assertIn("listview row treeexpander", self.gtk4_css)
        self.assertIn("treeexpander > image", self.gtk4_css)
        self.assertIn('url("assets/msstyles/treeview-chevron-closed.png")', self.gtk4_css)
        self.assertIn('url("assets/msstyles/treeview-chevron-open.png")', self.gtk4_css)
        self.assertIn("transition: opacity 500ms ease-out;", self.gtk4_css)
        self.assertIn("transition: opacity 250ms ease-in;", self.gtk4_css)

        # Balanced braces & zero forbidden web CSS
        stripped = _strip_css_comments(self.gtk4_css)
        self.assertEqual(stripped.count("{"), stripped.count("}"))
        self.assertIsNone(
            re.search(r"(?<![a-zA-Z0-9_-])(?:backdrop-filter|position|z-index|display|flex-direction|gap)\s*:", stripped)
        )

    def test_dedicated_gtk3_css_valid_selectors_steppers_and_zero_gtk4_leaks(self) -> None:
        self.assertNotEqual(self.gtk3_css, self.gtk4_css)

        # Required valid GTK3 selectors & sprites
        for expected in (
            "radiobutton > radio",
            "scrollbar slider",
            "combobox > box > button.combo",
            "treeview.view.expander",
            "scrolledwindow:hover treeview.view.expander",
            "scrollbar button.up",
            "scrollbar button.down",
            "scrollbar button.left",
            "scrollbar button.right",
            'url("assets/msstyles/scrollbar-arrow-up-normal.png")',
            'url("assets/msstyles/scrollbar-arrow-bg-up-hover.png")',
            'url("assets/msstyles/treeview-chevron-closed.png")',
            'url("assets/msstyles/treeview-chevron-open.png")',
            "@keyframes aero7-uxtheme-default-pulse",
            "transition: opacity 500ms ease-out",
            "transition: opacity 250ms ease-in",
        ):
            self.assertIn(expected, self.gtk3_css, f"Dedicated GTK3 UxTheme CSS missing: {expected}")

        # Zero GTK4-only selectors in GTK3 CSS (even outside comments)
        stripped = _strip_css_comments(self.gtk3_css)
        for forbidden in (
            ":focus-within",
            "dropdown",
            "treeexpander",
            "listview",
            "checkbutton > radio",
            "> range > trough > slider",
        ):
            self.assertNotIn(forbidden, stripped, f"GTK4-only selector '{forbidden}' leaked into GTK3 CSS")
            self.assertNotIn(forbidden, self.gtk3_css, f"GTK4-only token '{forbidden}' present in GTK3 CSS")

        self.assertEqual(stripped.count("{"), stripped.count("}"))
        self.assertIsNone(
            re.search(r"(?<![a-zA-Z0-9_-])(?:backdrop-filter|position|z-index|display|flex-direction|gap)\s*:", stripped)
        )

    def test_gtk4_and_gtk3_templates_asymmetric_scrollbars_and_adr0003_9pt(self) -> None:
        for path in (GTK4_TMPL, GTK3_TMPL):
            raw = path.read_bytes()
            self.assertNotIn(b"\r\n", raw, f"{path.name} must use pure Unix LF")
            text = raw.decode("utf-8")
            # Asymmetric Win7 scrollbar transitions (1000ms hover-out / 225ms hover-in / 150ms active)
            sb_start = text.index("scrollbar slider,")
            sb_section = text[sb_start : sb_start + 3200]
            self.assertIn("transition: all 1000ms ease-out;", sb_section, f"{path.name} scrollbar missing 1000ms decay")
            self.assertIn("transition: all 225ms ease-out;", sb_section, f"{path.name} scrollbar missing 225ms hover-in")
            self.assertIn("transition: all 150ms ease-out;", sb_section, f"{path.name} scrollbar missing 150ms active")
            self.assertIn("transition: opacity 500ms ease-out;", text, f"{path.name} missing TreeView 500ms fade-out")
            self.assertIn("transition: opacity 250ms ease-in;", text, f"{path.name} missing TreeView 250ms fade-in")

        # Verify ADR-0003 pure 9pt typography token intact
        tokens = json.loads(TOKENS_PATH.read_text(encoding="utf-8"))
        self.assertEqual(tokens["fonts"]["ui_size"], "9pt")

    def test_compiled_local_msstyles_outputs_when_present(self) -> None:
        ms_root = REPO_ROOT / "local-assets" / "msstyles"
        gtk4_out = ms_root / "gtk4-uxtheme.css"
        gtk3_out = ms_root / "gtk3-uxtheme.css"
        if not (gtk4_out.is_file() and gtk3_out.is_file()):
            self.skipTest("Local gitignored local-assets/msstyles/ not compiled in this environment")
        t4 = gtk4_out.read_text(encoding="utf-8")
        t3 = gtk3_out.read_text(encoding="utf-8")
        self.assertNotEqual(t4, t3)
        self.assertNotIn(":focus-within", t3)
        self.assertNotIn("dropdown", t3)
        self.assertIn("radiobutton > radio", t3)
        self.assertIn("scrollbar button.up", t3)
        self.assertIn("aero7-uxtheme-default-pulse", t4)


class TestMech4SymmetricGtk3SettingsIni(unittest.TestCase):
    """Mechanism 4: Symmetric ~/.config/gtk-3.0/settings.ini management in install.sh & uninstall.sh."""

    @classmethod
    def setUpClass(cls) -> None:
        cls.inst_raw = INSTALL_SH.read_bytes()
        cls.uninst_raw = UNINSTALL_SH.read_bytes()
        cls.inst = cls.inst_raw.decode("utf-8")
        cls.uninst = cls.uninst_raw.decode("utf-8")

    def test_lf_and_bash_syntax_check(self) -> None:
        self.assertNotIn(b"\r\n", self.inst_raw, "install.sh must be pure Unix LF")
        self.assertNotIn(b"\r\n", self.uninst_raw, "uninstall.sh must be pure Unix LF")
        bash = _find_bash()
        if not bash:
            self.skipTest("bash not available")
        for script in (INSTALL_SH, UNINSTALL_SH):
            proc = subprocess.run([bash, "-n", str(script)], capture_output=True, text=True, timeout=15)
            self.assertEqual(proc.returncode, 0, f"bash -n {script.name} failed:\n{proc.stderr}")

    def test_gtk3_settings_ini_keys_and_symmetry(self) -> None:
        for snippet in (
            'mkdir -p "${TARGET_HOME}/.themes" "${TARGET_HOME}/.config/gtk-4.0" "${TARGET_HOME}/.config/gtk-3.0"',
            '${TARGET_HOME}/.config/gtk-3.0/settings.ini.aero7-backup',
            'cat > "${TARGET_HOME}/.config/gtk-3.0/settings.ini"',
            "gtk-overlay-scrolling=0",
            "gtk-auto-mnemonics=1",
            "gtk-enable-animations=1",
            "gtk-hint-font-metrics=1",
            '"${TARGET_HOME}/.config/gtk-3.0"',
        ):
            self.assertIn(snippet, self.inst, f"install.sh missing GTK3 settings.ini snippet: {snippet}")

        for snippet in (
            'if [[ -f "${TARGET_HOME}/.config/gtk-3.0/settings.ini.aero7-backup" ]]; then',
            'mv -f "${TARGET_HOME}/.config/gtk-3.0/settings.ini.aero7-backup" "${TARGET_HOME}/.config/gtk-3.0/settings.ini"',
            'rm -f "${TARGET_HOME}/.config/gtk-3.0/settings.ini"',
        ):
            self.assertIn(snippet, self.uninst, f"uninstall.sh missing GTK3 settings.ini cleanup: {snippet}")

    def test_gtk3_settings_ini_backup_and_restore_behavior_in_bash(self) -> None:
        bash = _find_bash()
        if not bash:
            self.skipTest("bash not available")

        # Extract the exact GTK3 install & uninstall blocks from install.sh and uninstall.sh
        m_inst = re.search(
            r"(# 1c\. Configure symmetric GTK 3\.0.*?^GTK3INI)",
            self.inst,
            flags=re.MULTILINE | re.DOTALL,
        )
        m_uninst = re.search(
            r'(if \[\[ -f "\$\{TARGET_HOME\}/\.config/gtk-3\.0/settings\.ini\.aero7-backup" \]\]; then.*?^fi)',
            self.uninst,
            flags=re.MULTILINE | re.DOTALL,
        )
        self.assertIsNotNone(m_inst, "Could not extract GTK3 install block")
        self.assertIsNotNone(m_uninst, "Could not extract GTK3 uninstall block")

        with tempfile.TemporaryDirectory(prefix="aero7_gtk3_ini_") as td:
            home = Path(td)
            gtk3_dir = home / ".config" / "gtk-3.0"
            gtk3_dir.mkdir(parents=True)
            ini = gtk3_dir / "settings.ini"
            backup = gtk3_dir / "settings.ini.aero7-backup"
            orig_content = "[Settings]\ngtk-theme-name=Adwaita\n"
            ini.write_text(orig_content, encoding="utf-8", newline="\n")

            home_posix = home.as_posix()
            inst_cmd = f'set -euo pipefail\nTARGET_HOME="{home_posix}"\n{m_inst.group(1)}\n'
            uninst_cmd = f'set -euo pipefail\nTARGET_HOME="{home_posix}"\n{m_uninst.group(1)}\n'

            # Case 1: Pre-existing settings.ini -> backed up on install, restored verbatim on uninstall
            subprocess.run([bash, "-c", inst_cmd], check=True, timeout=15)
            self.assertTrue(backup.is_file())
            self.assertEqual(backup.read_text(encoding="utf-8"), orig_content)
            managed = ini.read_text(encoding="utf-8")
            self.assertIn("gtk-overlay-scrolling=0", managed)
            self.assertIn("gtk-auto-mnemonics=1", managed)
            self.assertIn("gtk-enable-animations=1", managed)
            self.assertIn("gtk-hint-font-metrics=1", managed)

            # Second install must NOT overwrite immutable .aero7-backup
            subprocess.run([bash, "-c", inst_cmd], check=True, timeout=15)
            self.assertEqual(backup.read_text(encoding="utf-8"), orig_content)

            subprocess.run([bash, "-c", uninst_cmd], check=True, timeout=15)
            self.assertFalse(backup.exists())
            self.assertEqual(ini.read_text(encoding="utf-8"), orig_content)

            # Case 2: Fresh install (no prior settings.ini) -> created on install, removed on uninstall
            ini.unlink()
            subprocess.run([bash, "-c", inst_cmd], check=True, timeout=15)
            self.assertFalse(backup.exists())
            self.assertTrue(ini.is_file())
            subprocess.run([bash, "-c", uninst_cmd], check=True, timeout=15)
            self.assertFalse(ini.exists())


if __name__ == "__main__":
    unittest.main()
