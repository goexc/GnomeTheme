#!/usr/bin/env python3
"""
AST-based outline & 5-language i18n checker for large Python GTK4 apps (2,000-4,500+ lines).
Replaces blind full-file reads with ~50-line symbol maps showing exact StartLine-EndLine ranges.
"""

from __future__ import annotations

import argparse
import ast
import re
import sys
from pathlib import Path

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")

REPO_ROOT = Path(__file__).resolve().parents[4]
BANNER_RE = re.compile(r"^#\s*(?:={3,}|-{3,})\s*$")
LANGS = ("en", "zh-CN", "zh-TW", "ja", "ko")


def extract_sections(lines: list[str]) -> list[tuple[int, str]]:
    sections: list[tuple[int, str]] = []
    i = 0
    while i < len(lines):
        s = lines[i].strip()
        if BANNER_RE.match(s) and i + 1 < len(lines):
            nxt = lines[i + 1].strip()
            if nxt.startswith("#") and not BANNER_RE.match(nxt):
                title = nxt.lstrip("# ").strip()
                if title:
                    sections.append((i + 1, title))
                i += 2
                continue
        m = re.match(r"^#\s*(?:={3,}|-{3,})\s*(.+?)\s*(?:={3,}|-{3,})\s*$", s)
        if m:
            cleaned = m.group(1).strip("=- ")
            if cleaned:
                sections.append((i + 1, cleaned))
        i += 1
    return sections


def outline_python(path: Path, filter_pat: str | None = None, classes_only: bool = False) -> None:
    text = path.read_text(encoding="utf-8", errors="replace")
    lines = text.splitlines()
    tree = ast.parse(text, filename=str(path))
    rx = re.compile(filter_pat, re.IGNORECASE) if filter_pat else None
    rel = path.relative_to(REPO_ROOT) if path.is_relative_to(REPO_ROOT) else path
    print(f"=== {rel} ({len(lines)} lines) ===")

    items: list[tuple[int, int, str]] = []
    for lineno, title in extract_sections(lines):
        items.append((lineno, lineno, f"[SEC] {title}"))

    for node in tree.body:
        end = getattr(node, "end_lineno", node.lineno) or node.lineno
        if isinstance(node, ast.ClassDef):
            bases = ", ".join(ast.unparse(b) for b in node.bases) if node.bases else ""
            header = f"[CLS] {node.name}({bases})" if bases else f"[CLS] {node.name}"
            items.append((node.lineno, end, header))
            if not classes_only:
                for sub in node.body:
                    if isinstance(sub, (ast.FunctionDef, ast.AsyncFunctionDef)):
                        sub_end = getattr(sub, "end_lineno", sub.lineno) or sub.lineno
                        items.append((sub.lineno, sub_end, f"  .{sub.name}()"))
        elif isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
            items.append((node.lineno, end, f"[FN ] {node.name}()"))
        elif isinstance(node, (ast.Assign, ast.AnnAssign)):
            val = node.value
            target = node.targets[0] if isinstance(node, ast.Assign) else node.target
            name = getattr(target, "id", None)
            if name and (end - node.lineno >= 8 or name.isupper()):
                extra = ""
                if isinstance(val, ast.Dict):
                    extra = f" (dict, {len(val.keys)} keys)"
                elif isinstance(val, (ast.List, ast.Tuple)):
                    extra = f" ({type(val).__name__.lower()}, {len(val.elts)} items)"
                items.append((node.lineno, end, f"[VAR] {name}{extra}"))

    items.sort(key=lambda t: (t[0], 0 if t[2].startswith("[SEC]") else 1))
    matched = 0
    for start, end, label in items:
        if rx and not rx.search(label):
            continue
        span = f"L{start:>4}-L{end:<4}" if end != start else f"L{start:>4}     "
        print(f"{span} {label}")
        matched += 1
    if rx and matched == 0:
        print(f"(no symbols matched /{filter_pat}/i)")


def check_i18n(path: Path) -> int:
    text = path.read_text(encoding="utf-8", errors="replace")
    tree = ast.parse(text, filename=str(path))
    found = False
    errors = 0
    for node in tree.body:
        val = node.value if isinstance(node, (ast.Assign, ast.AnnAssign)) else None
        target = node.targets[0] if isinstance(node, ast.Assign) else getattr(node, "target", None)
        name = getattr(target, "id", "?")
        if not isinstance(val, ast.Dict):
            continue
        top_keys = [k.value for k in val.keys if isinstance(k, ast.Constant) and isinstance(k.value, str)]
        if "en" not in top_keys or "zh-CN" not in top_keys:
            continue
        found = True
        lang_map: dict[str, set[str]] = {}
        for k_node, v_node in zip(val.keys, val.values):
            if isinstance(k_node, ast.Constant) and isinstance(k_node.value, str) and isinstance(v_node, ast.Dict):
                lang_map[k_node.value] = {
                    ik.value for ik in v_node.keys if isinstance(ik, ast.Constant) and isinstance(ik.value, str)
                }
        en_keys = lang_map.get("en", set())
        counts = ", ".join(f"{lg}:{len(lang_map.get(lg, set()))}" for lg in LANGS)
        print(f"[i18n] {name}: {counts}")
        for lg in LANGS[1:]:
            missing = sorted(en_keys - lang_map.get(lg, set()))
            if missing:
                tag = "FAIL" if lg == "zh-CN" else "WARN"
                if lg == "zh-CN":
                    errors += 1
                print(f"  [{tag}] {lg} missing {len(missing)} key(s): {missing[:8]}")
    if not found:
        print("[i18n] No top-level multi-language dictionary found in file.")
    return 1 if errors else 0


def main() -> int:
    parser = argparse.ArgumentParser(description="AST outline & i18n check for Aero7 Python apps")
    parser.add_argument("file", help="Path to .py file (relative to repo root or absolute)")
    parser.add_argument("--filter", "-f", help="Regex filter on symbol/section names")
    parser.add_argument("--classes-only", action="store_true", help="Omit class methods for compact overview")
    parser.add_argument("--check-i18n", action="store_true", help="Verify 5-language dictionary parity")
    args = parser.parse_args()

    target = Path(args.file)
    if not target.is_absolute():
        target = REPO_ROOT / target
    if not target.is_file():
        print(f"[ERROR] File not found: {target}", file=sys.stderr)
        return 2

    outline_python(target, filter_pat=args.filter, classes_only=args.classes_only)
    if args.check_i18n:
        return check_i18n(target)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
