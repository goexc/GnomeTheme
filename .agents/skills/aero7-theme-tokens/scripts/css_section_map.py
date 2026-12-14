#!/usr/bin/env python3
"""
CSS section indexer & token validator for tokens/aero7-tokens.json and *.css / *.css.tmpl.
Prevents blind reading of 1,200+ line gtk.css.tmpl files and catches unresolved tokens or GTK4 traps.
"""

from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")

REPO_ROOT = Path(__file__).resolve().parents[4]
TOKENS_PATH = REPO_ROOT / "tokens" / "aero7-tokens.json"
TOKEN_RE = re.compile(r"\{\{([a-zA-Z0-9_]+)\.([a-zA-Z0-9_]+)\}\}")
UNSUPPORTED_GTK4_RE = re.compile(r"^\s*(backdrop-filter|grid-template|z-index|position\s*:)", re.IGNORECASE)


def map_css_sections(path: Path, filter_pat: str | None = None) -> None:
    lines = path.read_text(encoding="utf-8", errors="replace").splitlines()
    rx = re.compile(filter_pat, re.IGNORECASE) if filter_pat else None
    rel = path.relative_to(REPO_ROOT) if path.is_relative_to(REPO_ROOT) else path
    print(f"=== {rel} ({len(lines)} lines) ===")

    sections: list[tuple[int, str]] = []
    i = 0
    while i < len(lines):
        line = lines[i].strip()
        # Multi-line banner: /* ==== \n Title \n ==== */
        if line.startswith("/*") and ("===" in line or "---" in line):
            title = ""
            if "*/" in line:
                inner = line.strip("/*= -")
                if inner:
                    title = inner
            elif i + 1 < len(lines):
                nxt = lines[i + 1].strip("/*= -")
                if nxt:
                    title = nxt
            if title:
                sections.append((i + 1, title))
        elif re.match(r"^/\*\s*\d+\.\s+.+\*/$", line):
            sections.append((i + 1, line.strip("/* ").strip()))
        i += 1

    if not sections:
        # Fallback: top-level comment headers
        for idx, raw in enumerate(lines, start=1):
            s = raw.strip()
            if s.startswith("/*") and s.endswith("*/") and len(s) > 8:
                sections.append((idx, s.strip("/* ").strip()))

    matched = 0
    for idx, (start, title) in enumerate(sections):
        end = sections[idx + 1][0] - 1 if idx + 1 < len(sections) else len(lines)
        if rx and not rx.search(title):
            continue
        print(f"L{start:>4}-L{end:<4} {title}")
        matched += 1
    if rx and matched == 0:
        print(f"(no sections matched /{filter_pat}/i)")


def check_tokens_and_css() -> int:
    tokens = json.loads(TOKENS_PATH.read_text(encoding="utf-8"))
    templates = sorted((REPO_ROOT / "src" / "themes").rglob("*.tmpl")) + sorted(
        (REPO_ROOT / "src" / "gdm").rglob("*.tmpl")
    )
    errors = 0
    used_tokens: set[tuple[str, str]] = set()

    include_re = re.compile(r"\{\{INCLUDE:([^{}]+)\}\}")

    def _expand_inc(tmpl_path: Path, raw_text: str, seen: frozenset[Path]) -> str:
        nonlocal errors

        def _sub(match: re.Match) -> str:
            nonlocal errors
            rel_raw = match.group(1).strip()
            cand = (tmpl_path.parent / rel_raw).resolve()
            if not cand.is_file():
                cand = (REPO_ROOT / "src" / rel_raw).resolve()
            if not cand.is_file() or cand in seen:
                errors += 1
                print(f"[FAIL] Invalid/missing/circular include '{rel_raw}' in {tmpl_path.relative_to(REPO_ROOT)}")
                return ""
            return _expand_inc(cand, cand.read_text(encoding="utf-8"), seen | {cand})

        return include_re.sub(_sub, raw_text)

    for tmpl in templates:
        text = tmpl.read_text(encoding="utf-8")
        rel = tmpl.relative_to(REPO_ROOT)
        expanded = _expand_inc(tmpl, text, frozenset({tmpl.resolve()}))
        for sec, key in TOKEN_RE.findall(expanded):
            used_tokens.add((sec, key))
            if sec not in tokens or key not in tokens[sec]:
                errors += 1
                print(f"[FAIL] Unresolved token '{{{{{sec}.{key}}}}}' in {rel}")

        rendered = TOKEN_RE.sub(
            lambda m: str(tokens.get(m.group(1), {}).get(m.group(2), "")),
            expanded,
        )
        if "{{" in rendered or "}}" in rendered:
            errors += 1
            print(f"[FAIL] Malformed '{{{{' or '}}}}' marker in {rel}")

        if tmpl.name.endswith(".css.tmpl"):
            # Strip comments before checking brace balance
            no_comments = re.sub(r"/\*.*?\*/", "", rendered, flags=re.DOTALL)
            opens, closes = no_comments.count("{"), no_comments.count("}")
            if opens != closes:
                errors += 1
                print(f"[FAIL] Unbalanced CSS braces in {rel}: {{={opens}, }}={closes}")

            if "gtk-4.0" in tmpl.parts:
                if "window.desktop-window" not in text:
                    errors += 1
                    print(f"[FAIL] Missing 'window.desktop-window' transparency guard in {rel}")
                for lineno, line in enumerate(text.splitlines(), start=1):
                    if UNSUPPORTED_GTK4_RE.match(line):
                        print(f"[WARN] Possible unsupported GTK4 CSS property at {rel}:{lineno}: {line.strip()}")

    if errors == 0:
        print(f"[OK] Checked {len(templates)} templates; {len(used_tokens)} token refs valid; braces balanced.")
    return 1 if errors else 0


def main() -> int:
    parser = argparse.ArgumentParser(description="Index CSS sections & validate Aero7 tokens")
    parser.add_argument("file", nargs="?", help="CSS or .css.tmpl file path (default: gtk-4.0/gtk.css.tmpl)")
    parser.add_argument("--filter", "-f", help="Regex filter on section titles")
    parser.add_argument("--check-tokens", action="store_true", help="Validate all templates against aero7-tokens.json")
    args = parser.parse_args()

    rc = 0
    if args.check_tokens:
        rc = check_tokens_and_css()
    if args.file or args.filter or not args.check_tokens:
        target = Path(args.file) if args.file else (REPO_ROOT / "src" / "themes" / "gtk-4.0" / "gtk.css.tmpl")
        if not target.is_absolute():
            target = REPO_ROOT / target
        if not target.is_file():
            print(f"[ERROR] File not found: {target}", file=sys.stderr)
            return 2
        map_css_sections(target, filter_pat=args.filter)
    return rc


if __name__ == "__main__":
    raise SystemExit(main())
