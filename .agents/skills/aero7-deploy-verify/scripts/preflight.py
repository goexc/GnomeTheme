#!/usr/bin/env python3
"""
Fast local pre-flight validation for Aero7 Glass Suite before build/deploy.
Catches Python/JS syntax errors, unresolved tokens, bad GSettings XML,
windowGlass.js APP_ID drift, and i18n parity issues in <2 seconds locally.
"""

from __future__ import annotations

import argparse
import ast
import json
import os
import re
import shutil
import subprocess
import sys
import xml.etree.ElementTree as ET
from pathlib import Path

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")

REPO_ROOT = Path(__file__).resolve().parents[4]
SRC = REPO_ROOT / "src"
TOKEN_RE = re.compile(r"\{\{([a-zA-Z0-9_]+)\.([a-zA-Z0-9_]+)\}\}")
INCLUDE_RE = re.compile(r"\{\{INCLUDE:([^{}]+)\}\}")
LANGS = ("en", "zh-CN", "zh-TW", "ja", "ko")
SHELL_SCRIPTS = (
    REPO_ROOT / "setup.sh",
    REPO_ROOT / "src" / "scripts" / "install.sh",
    REPO_ROOT / "src" / "scripts" / "uninstall.sh",
    REPO_ROOT / "packaging" / "build_rpm.sh",
    REPO_ROOT / "potplayer-linux" / "install.sh",
    REPO_ROOT / "wgestures-linux" / "install.sh",
)
STANDALONE_CSS_DIRS = (
    SRC / "extension",
    SRC / "logon",
    SRC / "apps",
    SRC / "explorer",
    SRC / "taskmgr",
)
ST_CSS_RELS = frozenset({
    "src/extension/stylesheet.css",
    "src/logon/stylesheet.css",
})
ST_BOX_SHADOW_RE = re.compile(r"(?<![a-zA-Z0-9_-])box-shadow\s*:\s*([^;{}]+?)(?:;|(?=\}))", re.IGNORECASE)
CSS_COLOR_FN_RE = re.compile(r"\b(?:rgba?|hsla?)\s*\([^)]*\)", re.IGNORECASE)
CSS_STRING_RE = re.compile(r'"(?:\\.|[^"\\])*"|\'(?:\\.|[^\'\\])*\'')
GTK4_FORBIDDEN_PROP_RE = re.compile(
    r"(?<![a-zA-Z0-9_-])(?:(?:backdrop-filter|position|z-index|display|flex-direction|gap|cursor|background-gradient-direction)\s*:|grid-template)",
    re.IGNORECASE,
)


def _extract_placeholders(text: str) -> set[str]:
    """Extract format placeholder names from a string, ignoring escaped {{ / }}."""
    cleaned = text.replace("{{", "").replace("}}", "")
    names: set[str] = set()
    for m in re.finditer(r"\{([^{}]*)\}", cleaned):
        inner = m.group(1)
        name = re.split(r"[!:\[\.]", inner, maxsplit=1)[0].strip()
        names.add(name)
    return names


def _check_css_braces_balanced(stripped: str) -> bool:
    depth = 0
    for ch in stripped:
        if ch == "{":
            depth += 1
        elif ch == "}":
            depth -= 1
            if depth < 0:
                return False
    return depth == 0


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
    return which_bash


def _parse_js_i18n_blocks(text: str) -> tuple[dict[str, set[str]], dict[str, dict[str, str]]]:
    """Parse 5-language JS object literal blocks (quoted or bare language/property keys)."""
    blocks = re.findall(
        r"^\s*(?:'(en|zh-CN|zh-TW|ja|ko)'|(en|ja|ko))\s*:\s*\{(.*?)^\s*\},?",
        text,
        flags=re.MULTILINE | re.DOTALL,
    )
    lang_keys: dict[str, set[str]] = {}
    lang_vals: dict[str, dict[str, str]] = {}
    for q_lg, bare_lg, body in blocks:
        lg = q_lg or bare_lg
        keys = set(
            m.group(1) or m.group(2)
            for m in re.finditer(r"^\s*(?:'([^']+)'|([A-Za-z_][A-Za-z0-9_]*))\s*:", body, flags=re.MULTILINE)
        )
        vals: dict[str, str] = {}
        for m in re.finditer(
            r"^\s*(?:'([^']+)'|([A-Za-z_][A-Za-z0-9_]*))\s*:\s*'((?:\\.|[^'\\])*)'",
            body,
            flags=re.MULTILINE,
        ):
            vals[m.group(1) or m.group(2)] = m.group(3)
        for m in re.finditer(
            r'^\s*(?:\'([^\']+)\'|([A-Za-z_][A-Za-z0-9_]*))\s*:\s*"((?:\\.|[^"\\])*)"',
            body,
            flags=re.MULTILINE,
        ):
            vals[m.group(1) or m.group(2)] = m.group(3)
        lang_keys[lg] = keys
        lang_vals[lg] = vals
    return lang_keys, lang_vals


def _expand_includes(tmpl: Path, text: str, seen: frozenset[Path] | None = None) -> tuple[str, list[str]]:
    seen_set = seen or frozenset({tmpl.resolve()})
    errs: list[str] = []

    def _replace(match: re.Match) -> str:
        rel_raw = match.group(1).strip()
        if not rel_raw or rel_raw.startswith("/") or re.match(r"^[a-zA-Z]:", rel_raw):
            errs.append(f"Invalid include '{rel_raw}' in {tmpl.relative_to(REPO_ROOT)}")
            return ""
        cand = (tmpl.parent / rel_raw).resolve()
        if not cand.is_file():
            cand = (SRC / rel_raw).resolve()
        if not cand.is_file():
            errs.append(f"Missing include '{rel_raw}' in {tmpl.relative_to(REPO_ROOT)}")
            return ""
        if cand in seen_set:
            errs.append(f"Circular include '{rel_raw}' in {tmpl.relative_to(REPO_ROOT)}")
            return ""
        sub_text, sub_errs = _expand_includes(cand, cand.read_text(encoding="utf-8"), seen_set | {cand})
        errs.extend(sub_errs)
        return sub_text

    return INCLUDE_RE.sub(_replace, text), errs


def check_python_syntax(scope: str) -> tuple[int, int]:
    dirs = {
        "apps": [SRC / "apps", SRC / "explorer", SRC / "taskmgr"],
        "assets": [SRC / "assets", SRC / "tools"],
        "scripts": [SRC / "scripts"],
        "all": [SRC],
    }.get(scope, [])
    if not dirs:
        return 0, 0
    files = [p for d in dirs if d.exists() for p in sorted(d.rglob("*.py")) if "__pycache__" not in p.parts]
    fails = 0
    for py in files:
        try:
            source = py.read_text(encoding="utf-8")
            compile(source, str(py), "exec")
        except Exception as exc:
            fails += 1
            print(f"[FAIL] Python syntax: {py.relative_to(REPO_ROOT)}: {exc}")
    if fails == 0:
        print(f"[OK]   Python compile ({len(files)} files)")
    return fails, 0


def check_themes_and_tokens() -> tuple[int, int]:
    fails = warns = 0
    tokens_path = REPO_ROOT / "tokens" / "aero7-tokens.json"
    try:
        tokens = json.loads(tokens_path.read_text(encoding="utf-8"))
    except Exception as exc:
        print(f"[FAIL] tokens/aero7-tokens.json invalid JSON: {exc}")
        return 1, 0

    tmpls = sorted((SRC / "themes").rglob("*.tmpl")) + sorted((SRC / "gdm").rglob("*.tmpl"))
    for tmpl in tmpls:
        text = tmpl.read_text(encoding="utf-8")
        rel = tmpl.relative_to(REPO_ROOT)
        expanded, inc_errs = _expand_includes(tmpl, text)
        for ie in inc_errs:
            fails += 1
            print(f"[FAIL] {ie}")
        for sec, key in TOKEN_RE.findall(expanded):
            if sec not in tokens or key not in tokens[sec]:
                fails += 1
                print(f"[FAIL] Unresolved token '{{{{{sec}.{key}}}}}' in {rel}")
        rendered = TOKEN_RE.sub(lambda m: str(tokens.get(m.group(1), {}).get(m.group(2), "")), expanded)
        if "{{" in rendered or "}}" in rendered:
            fails += 1
            print(f"[FAIL] Leftover template marker in {rel}")
        if tmpl.name.endswith(".css.tmpl"):
            stripped = re.sub(r"/\*.*?\*/", "", rendered, flags=re.DOTALL)
            if stripped.count("{") != stripped.count("}"):
                fails += 1
                print(f"[FAIL] Unbalanced CSS braces in {rel}")
            if "gtk-4.0" in tmpl.parts and "window.desktop-window" not in text:
                fails += 1
                print(f"[FAIL] Missing window.desktop-window transparency guard in {rel}")
    if fails == 0:
        print(f"[OK]   Tokens & templates ({len(tmpls)} files)")
    return fails, warns


def check_standalone_css() -> tuple[int, int]:
    fails = warns = 0
    css_files = sorted({p for d in STANDALONE_CSS_DIRS if d.is_dir() for p in d.rglob("*.css")})
    for css in css_files:
        rel = css.relative_to(REPO_ROOT).as_posix()
        raw = css.read_bytes()
        if b"\r\n" in raw or b"\r" in raw:
            fails += 1
            print(f"[FAIL] CSS has CR/CRLF line endings: {rel}")
        text = raw.decode("utf-8")
        if "{{" in text or "}}" in text:
            fails += 1
            print(f"[FAIL] Unresolved template marker '{{{{'/'}}}}' in {rel}")
        stripped = re.sub(r"/\*.*?\*/", "", text, flags=re.DOTALL)
        if not _check_css_braces_balanced(stripped):
            fails += 1
            print(f"[FAIL] Unbalanced CSS braces in {rel}")
        if rel in ST_CSS_RELS:
            for m in ST_BOX_SHADOW_RE.finditer(stripped):
                val = m.group(1)
                cleaned = CSS_COLOR_FN_RE.sub("COLOR", val)
                if "," in cleaned:
                    fails += 1
                    print(f"[FAIL] St CSS multi-layer box-shadow forbidden in {rel}: box-shadow: {val.strip()}")
        else:
            no_strings = CSS_STRING_RE.sub('""', stripped)
            for m in GTK4_FORBIDDEN_PROP_RE.finditer(no_strings):
                fails += 1
                print(f"[FAIL] Invalid GTK4 web CSS property '{m.group(0).strip()}' in {rel}")
    if fails == 0:
        print(f"[OK]   Standalone CSS ({len(css_files)} files: LF, braces, St/GTK4 rules)")
    return fails, warns


def check_scripts() -> tuple[int, int]:
    fails = warns = 0
    existing: list[Path] = []
    for script in SHELL_SCRIPTS:
        rel = script.relative_to(REPO_ROOT).as_posix()
        if not script.is_file():
            fails += 1
            print(f"[FAIL] Missing shell script: {rel}")
            continue
        existing.append(script)
        raw = script.read_bytes()
        if b"\r\n" in raw or b"\r" in raw:
            fails += 1
            print(f"[FAIL] Shell script has CR/CRLF line endings: {rel}")
    bash = _find_bash()
    if bash:
        for script in existing:
            rel = script.relative_to(REPO_ROOT).as_posix()
            proc = subprocess.run(
                [bash, "-n", str(script)],
                capture_output=True,
                text=True,
                encoding="utf-8",
                errors="replace",
            )
            if proc.returncode != 0:
                fails += 1
                first_err = (proc.stderr or proc.stdout).strip().splitlines()[0] if (proc.stderr or proc.stdout).strip() else f"exit {proc.returncode}"
                print(f"[FAIL] bash -n {rel}: {first_err}")
    else:
        warns += 1
        print("[WARN] bash not found; skipped shell syntax check")
    if fails == 0:
        suffix = "LF & bash -n" if bash else "LF only"
        print(f"[OK]   Shell scripts {suffix} ({len(existing)} files)")
    return fails, warns


def check_extension(strict_i18n: bool) -> tuple[int, int]:
    fails = warns = 0
    ext = SRC / "extension"
    # metadata.json
    try:
        meta = json.loads((ext / "metadata.json").read_text(encoding="utf-8"))
        assert meta.get("uuid") == "aero7-glass@aero7-theme"
    except Exception as exc:
        fails += 1
        print(f"[FAIL] extension/metadata.json: {exc}")

    # gschema XML
    for xml_file in sorted((ext / "schemas").glob("*.xml")):
        try:
            ET.parse(xml_file)
        except Exception as exc:
            fails += 1
            print(f"[FAIL] GSettings XML {xml_file.name}: {exc}")

    # JS ESM syntax (desktop extension + shared src/logon GDM extension)
    logon_dir = SRC / "logon"
    js_files = sorted(ext.rglob("*.js")) + (sorted(logon_dir.rglob("*.js")) if logon_dir.is_dir() else [])
    node = shutil.which("node")
    if node:
        for jf in js_files:
            proc = subprocess.run(
                [node, "--input-type=module", "--check"],
                input=jf.read_text(encoding="utf-8"),
                text=True,
                encoding="utf-8",
                capture_output=True,
            )
            if proc.returncode != 0:
                fails += 1
                print(f"[FAIL] JS syntax {jf.relative_to(REPO_ROOT)}: {proc.stderr.strip().splitlines()[0]}")
    else:
        warns += 1
        print("[WARN] node not found; skipped JS syntax check")

    # Extension & LogonUI i18n key + placeholder parity
    js_i18n_targets = [ext / "modules" / "i18n.js", logon_dir / "logonConstants.js"]
    for i18n_js in js_i18n_targets:
        if not i18n_js.is_file():
            continue
        rel = i18n_js.relative_to(REPO_ROOT).as_posix()
        text = i18n_js.read_text(encoding="utf-8")
        lang_keys, lang_vals = _parse_js_i18n_blocks(text)
        en_keys = lang_keys.get("en", set())
        en_vals = lang_vals.get("en", {})
        for lg in LANGS[1:]:
            missing = en_keys - lang_keys.get(lg, set())
            if missing:
                if lg == "zh-CN" or strict_i18n:
                    fails += 1
                    print(f"[FAIL] {rel} missing {lg} ({len(missing)} keys)")
                else:
                    warns += 1
                    print(f"[WARN] {rel} missing {lg} ({len(missing)} keys)")
            lg_vals = lang_vals.get(lg, {})
            for key, en_str in en_vals.items():
                if key not in lg_vals:
                    continue
                en_ph = _extract_placeholders(en_str)
                lg_ph = _extract_placeholders(lg_vals[key])
                if lg_ph != en_ph:
                    fails += 1
                    print(
                        f"[FAIL] {rel}: i18n placeholder mismatch for '{key}' in {lg} "
                        f"(expected {sorted(en_ph)}, got {sorted(lg_ph)})"
                    )

    if fails == 0:
        print(f"[OK]   Extension metadata, XML schema & JS ({len(js_files)} files)")
    return fails, warns


def check_apps_i18n_and_glass(strict_i18n: bool) -> tuple[int, int]:
    fails = warns = 0
    # 1. Python i18n dicts (key parity + {placeholder} token parity)
    checked_dicts = 0
    placeholder_keys = 0
    for base in (SRC / "apps", SRC / "explorer", SRC / "taskmgr"):
        for py in sorted(base.rglob("*.py")):
            if "__pycache__" in py.parts:
                continue
            try:
                tree = ast.parse(py.read_text(encoding="utf-8"))
            except SyntaxError:
                continue
            for node in tree.body:
                val = node.value if isinstance(node, (ast.Assign, ast.AnnAssign)) else None
                if not isinstance(val, ast.Dict):
                    continue
                top_keys = [k.value for k in val.keys if isinstance(k, ast.Constant) and isinstance(k.value, str)]
                if "en" not in top_keys or "zh-CN" not in top_keys:
                    continue
                checked_dicts += 1
                lang_map: dict[str, set[str]] = {}
                lang_vals: dict[str, dict[str, str]] = {}
                for kn, vn in zip(val.keys, val.values):
                    if isinstance(kn, ast.Constant) and isinstance(kn.value, str) and isinstance(vn, ast.Dict):
                        keys_set: set[str] = set()
                        vals_map: dict[str, str] = {}
                        for ik, iv in zip(vn.keys, vn.values):
                            if isinstance(ik, ast.Constant) and isinstance(ik.value, str):
                                keys_set.add(ik.value)
                                if isinstance(iv, ast.Constant) and isinstance(iv.value, str):
                                    vals_map[ik.value] = iv.value
                        lang_map[kn.value] = keys_set
                        lang_vals[kn.value] = vals_map
                en_keys = lang_map.get("en", set())
                en_vals = lang_vals.get("en", {})
                rel = py.relative_to(REPO_ROOT).as_posix()
                for lg in LANGS[1:]:
                    missing = en_keys - lang_map.get(lg, set())
                    if missing:
                        if lg == "zh-CN" or strict_i18n:
                            fails += 1
                            print(f"[FAIL] {rel}: {lg} missing {len(missing)} i18n keys")
                        else:
                            warns += 1
                            print(f"[WARN] {rel}: {lg} missing {len(missing)} i18n keys (fallback to en)")
                for key, en_str in en_vals.items():
                    en_ph = _extract_placeholders(en_str)
                    if en_ph:
                        placeholder_keys += 1
                    for lg in LANGS[1:]:
                        lg_vals = lang_vals.get(lg, {})
                        if key not in lg_vals:
                            continue
                        lg_ph = _extract_placeholders(lg_vals[key])
                        if lg_ph != en_ph:
                            fails += 1
                            print(
                                f"[FAIL] {rel}: i18n placeholder mismatch for '{key}' in {lg} "
                                f"(expected {sorted(en_ph)}, got {sorted(lg_ph)})"
                            )

    # 2. Verify all .desktop.tmpl app IDs are covered by windowGlass.js GTK_ALLOW_RE
    wg_path = SRC / "extension" / "modules" / "windowGlass.js"
    if wg_path.is_file():
        wg_text = wg_path.read_text(encoding="utf-8")
        m = re.search(r"const\s+GTK_ALLOW_RE\s*=\s*/(.+?)/([gimsuy]*);", wg_text)
        if m:
            allow_rx = re.compile(m.group(1), re.IGNORECASE if "i" in m.group(2) else 0)
            for tmpl in sorted(SRC.rglob("*.desktop.tmpl")):
                desktop_id = tmpl.name.replace(".desktop.tmpl", "")
                if not allow_rx.search(desktop_id):
                    warns += 1
                    print(f"[WARN] Desktop ID '{desktop_id}' does not match windowGlass.js GTK_ALLOW_RE")

    if fails == 0:
        print(f"[OK]   App i18n parity ({checked_dicts} dicts, {placeholder_keys} parameterized keys) & windowGlass APP_ID check")
    return fails, warns


def check_assets_manifest() -> tuple[int, int]:
    manifest = SRC / "assets" / "icon-manifest.json"
    try:
        data = json.loads(manifest.read_text(encoding="utf-8"))
        assert "aliases" in data and "cursor_aliases" in data
    except Exception as exc:
        print(f"[FAIL] icon-manifest.json invalid: {exc}")
        return 1, 0
    print(f"[OK]   icon-manifest.json ({len(data['aliases'])} icon categories, {len(data['cursor_aliases'])} cursor groups)")
    return 0, 0


GIT_FORBIDDEN_EXTS = frozenset({
    ".dll", ".exe", ".msstyles", ".mun", ".cpl", ".cur", ".ani", ".ico", ".bmp",
    ".ttf", ".otf", ".ttc", ".wav", ".gadget", ".themepack", ".cab", ".iso", ".zip",
    ".png", ".jpg", ".jpeg", ".key", ".pem",
})
GIT_FORBIDDEN_PREFIXES = (
    "extracted/",
    "local-assets/",
    "dist/",
    "build/",
    "os/",
    "win7-assets/",
    "aero7-dwm/target/",
)
GIT_FORBIDDEN_EXACT = frozenset({"AGENTS.md", ".env"})


def check_git_asset_isolation() -> tuple[int, int]:
    """ADR-0005 L18: ensure zero original Win7 UI assets, binaries, or secrets are tracked in Git."""
    git_bin = shutil.which("git")
    if not git_bin or not (REPO_ROOT / ".git").exists():
        return 0, 0
    proc = subprocess.run(
        [git_bin, "-C", str(REPO_ROOT), "ls-files", "-z"],
        capture_output=True,
        check=False,
    )
    if proc.returncode != 0:
        return 0, 0
    violations: list[str] = []
    tracked_count = 0
    for raw in proc.stdout.split(b"\x00"):
        if not raw:
            continue
        rel = raw.decode("utf-8", errors="replace").replace("\\", "/")
        tracked_count += 1
        base = rel.rsplit("/", 1)[-1]
        ext = Path(rel).suffix.lower()
        if (
            rel in GIT_FORBIDDEN_EXACT
            or base.startswith("deploy.local.")
            or base.startswith(".env.")
            or any(rel.startswith(pref) for pref in GIT_FORBIDDEN_PREFIXES)
            or ext in GIT_FORBIDDEN_EXTS
        ):
            violations.append(rel)
    if violations:
        for v in violations[:20]:
            print(f"[FAIL] Tracked forbidden Win7 asset or secret in Git (ADR-0005 L18): {v}")
        if len(violations) > 20:
            print(f"[FAIL] ... and {len(violations) - 20} more forbidden tracked path(s)")
        return len(violations), 0
    print(f"[OK]   Git zero-leak asset isolation ({tracked_count} tracked files, 0 forbidden Win7 assets/secrets)")
    return 0, 0


def main() -> int:
    parser = argparse.ArgumentParser(description="Aero7 Glass local pre-flight validator")
    parser.add_argument(
        "--scope",
        choices=["all", "extension", "themes", "apps", "assets", "scripts"],
        default="all",
    )
    parser.add_argument("--strict-i18n", action="store_true", help="Fail on missing zh-TW/ja/ko keys too")
    args = parser.parse_args()

    total_fails = total_warns = 0
    checks = []
    if args.scope in ("all", "apps", "assets", "scripts"):
        checks.append(check_python_syntax(args.scope))
    if args.scope in ("all", "scripts"):
        checks.append(check_scripts())
    if args.scope in ("all", "themes"):
        checks.append(check_themes_and_tokens())
    if args.scope in ("all", "themes", "apps", "extension"):
        checks.append(check_standalone_css())
    if args.scope in ("all", "extension"):
        checks.append(check_extension(args.strict_i18n))
    if args.scope in ("all", "apps"):
        checks.append(check_apps_i18n_and_glass(args.strict_i18n))
    if args.scope in ("all", "assets"):
        checks.append(check_assets_manifest())
    checks.append(check_git_asset_isolation())

    for f, w in checks:
        total_fails += f
        total_warns += w

    status = "PASSED" if total_fails == 0 else "FAILED"
    print(f"--- Preflight {status} (errors={total_fails}, warnings={total_warns}) ---")
    return 1 if total_fails else 0


if __name__ == "__main__":
    raise SystemExit(main())
