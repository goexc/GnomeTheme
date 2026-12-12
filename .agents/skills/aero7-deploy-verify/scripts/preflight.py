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
LANGS = ("en", "zh-CN", "zh-TW", "ja", "ko")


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
        for sec, key in TOKEN_RE.findall(text):
            if sec not in tokens or key not in tokens[sec]:
                fails += 1
                print(f"[FAIL] Unresolved token '{{{{{sec}.{key}}}}}' in {rel}")
        rendered = TOKEN_RE.sub(lambda m: str(tokens.get(m.group(1), {}).get(m.group(2), "")), text)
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

    # JS ESM syntax
    js_files = sorted(ext.rglob("*.js"))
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

    # Extension i18n parity
    i18n_js = ext / "modules" / "i18n.js"
    if i18n_js.is_file():
        text = i18n_js.read_text(encoding="utf-8")
        blocks = re.findall(
            r"^\s*'(en|zh-CN|zh-TW|ja|ko)'\s*:\s*\{(.*?)^\s*\},",
            text,
            flags=re.MULTILINE | re.DOTALL,
        )
        lang_keys = {
            lg: set(re.findall(r"^\s*'([^']+)'\s*:", body, flags=re.MULTILINE)) for lg, body in blocks
        }
        en_keys = lang_keys.get("en", set())
        for lg in LANGS[1:]:
            missing = en_keys - lang_keys.get(lg, set())
            if missing:
                if lg == "zh-CN" or strict_i18n:
                    fails += 1
                    print(f"[FAIL] extension i18n.js missing {lg} ({len(missing)} keys)")
                else:
                    warns += 1
                    print(f"[WARN] extension i18n.js missing {lg} ({len(missing)} keys)")

    if fails == 0:
        print(f"[OK]   Extension metadata, XML schema & JS ({len(js_files)} files)")
    return fails, warns


def check_apps_i18n_and_glass(strict_i18n: bool) -> tuple[int, int]:
    fails = warns = 0
    # 1. Python i18n dicts
    checked_dicts = 0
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
                lang_map = {}
                for kn, vn in zip(val.keys, val.values):
                    if isinstance(kn, ast.Constant) and isinstance(kn.value, str) and isinstance(vn, ast.Dict):
                        lang_map[kn.value] = {
                            ik.value for ik in vn.keys if isinstance(ik, ast.Constant) and isinstance(ik.value, str)
                        }
                en_keys = lang_map.get("en", set())
                rel = py.relative_to(REPO_ROOT)
                for lg in LANGS[1:]:
                    missing = en_keys - lang_map.get(lg, set())
                    if missing:
                        if lg == "zh-CN" or strict_i18n:
                            fails += 1
                            print(f"[FAIL] {rel}: {lg} missing {len(missing)} i18n keys")
                        else:
                            warns += 1
                            print(f"[WARN] {rel}: {lg} missing {len(missing)} i18n keys (fallback to en)")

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
        print(f"[OK]   App i18n parity ({checked_dicts} dicts) & windowGlass APP_ID check")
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
    if args.scope in ("all", "themes"):
        checks.append(check_themes_and_tokens())
    if args.scope in ("all", "extension"):
        checks.append(check_extension(args.strict_i18n))
    if args.scope in ("all", "apps"):
        checks.append(check_apps_i18n_and_glass(args.strict_i18n))
    if args.scope in ("all", "assets"):
        checks.append(check_assets_manifest())

    for f, w in checks:
        total_fails += f
        total_warns += w

    status = "PASSED" if total_fails == 0 else "FAILED"
    print(f"--- Preflight {status} (errors={total_fails}, warnings={total_warns}) ---")
    return 1 if total_fails else 0


if __name__ == "__main__":
    raise SystemExit(main())
