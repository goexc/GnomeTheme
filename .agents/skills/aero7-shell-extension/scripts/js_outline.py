#!/usr/bin/env python3
"""
Compact JS/ESM symbol & section outline + syntax/i18n checker for src/extension/.
Avoids blind full-file reads of 1,500-2,000L GNOME Shell extension modules.
"""

from __future__ import annotations

import argparse
import re
import shutil
import subprocess
import sys
from pathlib import Path

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")

REPO_ROOT = Path(__file__).resolve().parents[4]
EXT_ROOT = REPO_ROOT / "src" / "extension"

BANNER_RE = re.compile(r"^\s*//\s*(?:={3,}|-{3,}|#)\s*(.+?)\s*(?:={3,}|-{3,})?\s*$")
CLASS_RE = re.compile(
    r"^\s*(?:export\s+(?:default\s+)?)?(?:const\s+(\w+)\s*=\s*GObject\.registerClass\(|class\s+(\w+))"
)
FUNC_RE = re.compile(r"^\s*(?:export\s+)?(?:async\s+)?function\s+(\w+)\s*\(")
CONST_RE = re.compile(r"^\s*(?:export\s+)?const\s+([A-Z][A-Z0-9_]{2,})\s*=")
METHOD_RE = re.compile(
    r"^(\s{4}|\t)(?:async\s+)?(?:get\s+|set\s+|static\s+)?([A-Za-z_#][A-Za-z0-9_]*)\s*\([^)]*\)\s*\{"
)
KEYWORDS = {"if", "for", "while", "switch", "catch", "else", "try", "do", "return", "function"}


def outline_file(path: Path, filter_pat: str | None = None, show_methods: bool = True) -> None:
    lines = path.read_text(encoding="utf-8", errors="replace").splitlines()
    rx = re.compile(filter_pat, re.IGNORECASE) if filter_pat else None
    rel = path.relative_to(REPO_ROOT) if path.is_relative_to(REPO_ROOT) else path
    print(f"=== {rel} ({len(lines)} lines) ===")

    entries: list[tuple[int, str]] = []
    for idx, line in enumerate(lines, start=1):
        m = BANNER_RE.match(line)
        if m:
            title = m.group(1).strip("=- ")
            if title:
                entries.append((idx, f"[SEC] {title}"))
            continue
        m = CLASS_RE.match(line)
        if m:
            name = m.group(1) or m.group(2)
            entries.append((idx, f"[CLS] {name}"))
            continue
        m = FUNC_RE.match(line)
        if m:
            entries.append((idx, f"[FN ] {m.group(1)}()"))
            continue
        m = CONST_RE.match(line)
        if m:
            entries.append((idx, f"[VAR] {m.group(1)}"))
            continue
        if show_methods:
            m = METHOD_RE.match(line)
            if m and m.group(2) not in KEYWORDS:
                entries.append((idx, f"  .{m.group(2)}()"))

    matched = 0
    for i, (lineno, label) in enumerate(entries):
        end_line = entries[i + 1][0] - 1 if i + 1 < len(entries) else len(lines)
        if rx and not rx.search(label):
            continue
        print(f"L{lineno:>4}-L{end_line:<4} {label}")
        matched += 1
    if rx and matched == 0:
        print(f"(no symbols matched /{filter_pat}/i)")


def check_extension_js() -> int:
    node = shutil.which("node")
    js_files = sorted(EXT_ROOT.rglob("*.js"))
    errors = 0
    if node:
        for jf in js_files:
            # Parse as ESM without executing or resolving gi:// / resource:// imports
            code = jf.read_text(encoding="utf-8")
            proc = subprocess.run(
                [node, "--input-type=module", "--check"],
                input=code,
                text=True,
                encoding="utf-8",
                capture_output=True,
            )
            if proc.returncode != 0:
                errors += 1
                print(f"[FAIL] {jf.relative_to(REPO_ROOT)}:\n{proc.stderr.strip()}")
        if errors == 0:
            print(f"[OK] Node ESM syntax check passed ({len(js_files)} JS files)")
    else:
        print("[WARN] node not found; skipped JS AST syntax check")

    # Check i18n.js 5-lang keys
    i18n_file = EXT_ROOT / "modules" / "i18n.js"
    if i18n_file.is_file():
        text = i18n_file.read_text(encoding="utf-8")
        lang_blocks = re.findall(
            r"^\s*'(en|zh-CN|zh-TW|ja|ko)'\s*:\s*\{(.*?)^\s*\},",
            text,
            flags=re.MULTILINE | re.DOTALL,
        )
        lang_keys = {
            lang: set(re.findall(r"^\s*'([^']+)'\s*:", body, flags=re.MULTILINE))
            for lang, body in lang_blocks
        }
        en_keys = lang_keys.get("en", set())
        if en_keys:
            summary = []
            for lang in ("en", "zh-CN", "zh-TW", "ja", "ko"):
                keys = lang_keys.get(lang, set())
                missing = en_keys - keys
                extra = keys - en_keys
                summary.append(f"{lang}:{len(keys)}")
                if lang == "zh-CN" and missing:
                    errors += 1
                    print(f"[FAIL] i18n.js missing zh-CN keys ({len(missing)}): {sorted(missing)[:8]}")
                elif missing:
                    print(f"[WARN] i18n.js missing {lang} keys ({len(missing)}): {sorted(missing)[:5]}")
                if extra:
                    print(f"[WARN] i18n.js extra {lang} keys ({len(extra)}): {sorted(extra)[:5]}")
            print(f"[INFO] i18n.js key counts: {', '.join(summary)}")
    return 1 if errors else 0


def main() -> int:
    parser = argparse.ArgumentParser(description="Outline & check GNOME Shell extension JS files")
    parser.add_argument("file", nargs="?", help="Path to a .js file (relative to repo root or absolute)")
    parser.add_argument("--filter", "-f", help="Regex filter on symbol/section names")
    parser.add_argument("--no-methods", action="store_true", help="Hide class methods")
    parser.add_argument("--check", action="store_true", help="Run ESM syntax & i18n.js parity check")
    args = parser.parse_args()

    rc = 0
    if args.check:
        rc = check_extension_js()
    if args.file:
        target = Path(args.file)
        if not target.is_absolute():
            target = REPO_ROOT / target
        if not target.is_file():
            print(f"[ERROR] File not found: {target}", file=sys.stderr)
            return 2
        outline_file(target, filter_pat=args.filter, show_methods=not args.no_methods)
    elif not args.check:
        for jf in sorted(EXT_ROOT.rglob("*.js")):
            lines = len(jf.read_text(encoding="utf-8", errors="replace").splitlines())
            print(f"{jf.relative_to(REPO_ROOT)} ({lines} lines)")
    return rc


if __name__ == "__main__":
    raise SystemExit(main())
