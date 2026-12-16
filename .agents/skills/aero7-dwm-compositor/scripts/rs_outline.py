#!/usr/bin/env python3
"""
Compact Rust symbol, impl-method, section banner & GLSL shader-const indexer for aero7-dwm/.
Prevents blind full-file reads of large Rust compositor files (e.g. state.rs, shaders.rs, render/mod.rs).
"""

from __future__ import annotations

import argparse
import re
import sys
from pathlib import Path

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")

REPO_ROOT = Path(__file__).resolve().parents[4]
DWM_ROOT = REPO_ROOT / "aero7-dwm"
DWM_SRC = DWM_ROOT / "crates" if (DWM_ROOT / "crates").is_dir() else (DWM_ROOT / "src")

BANNER_RE = re.compile(r"^\s*//[/!]?\s*(?:={3,}|-{3,})\s*(.+?)\s*(?:={3,}|-{3,})?\s*$")
MOD_RE = re.compile(r"^\s*(?:pub(?:\([^)]*\))?\s+)?mod\s+(\w+)\s*[{;]")
TYPE_RE = re.compile(
    r"^\s*(?:pub(?:\([^)]*\))?\s+)?(struct|enum|trait|type)\s+([A-Za-z_][A-Za-z0-9_]*)"
)
IMPL_RE = re.compile(r"^\s*(?:unsafe\s+)?impl(?:<[^>]*>)?\s+([^{]+?)\s*(?:where\b|\{)")
FN_RE = re.compile(
    r"^(\s*)(?:pub(?:\([^)]*\))?\s+)?(?:async\s+)?(?:unsafe\s+)?(?:const\s+)?(?:extern\s+\"[^\"]*\"\s+)?fn\s+([A-Za-z_][A-Za-z0-9_]*)\s*[<(]"
)
CONST_RE = re.compile(
    r"^\s*(?:pub(?:\([^)]*\))?\s+)?(?:const|static)\s+([A-Z][A-Z0-9_]{2,})\s*:"
)
MACRO_RE = re.compile(r"^\s*macro_rules!\s+([A-Za-z_][A-Za-z0-9_]*)")


def _find_block_end(lines: list[str], start_idx: int) -> int:
    """Find closing brace line (1-based) for a brace-delimited Rust item, respecting raw/normal strings."""
    depth = 0
    seen_open = False
    in_raw_hashes: int | None = None
    in_block_comment = False

    for idx in range(start_idx, len(lines)):
        line = lines[idx]
        i = 0
        n = len(line)
        in_str = False
        while i < n:
            if in_raw_hashes is not None:
                if line[i] == '"':
                    end_tag = '"' + ("#" * in_raw_hashes)
                    if line.startswith(end_tag, i):
                        in_raw_hashes = None
                        i += len(end_tag)
                        continue
                i += 1
                continue

            if in_block_comment:
                end_c = line.find("*/", i)
                if end_c == -1:
                    break
                in_block_comment = False
                i = end_c + 2
                continue

            if in_str:
                if line[i] == "\\":
                    i += 2
                    continue
                if line[i] == '"':
                    in_str = False
                i += 1
                continue

            # Line comment
            if line.startswith("//", i):
                break
            if line.startswith("/*", i):
                in_block_comment = True
                i += 2
                continue
            # Raw string literal r#"..."# or br#"..."#
            if (line[i] == "r" or (line[i] == "b" and i + 1 < n and line[i + 1] == "r")) and (
                i == 0 or not (line[i - 1].isalnum() or line[i - 1] == "_")
            ):
                j = i + (2 if line[i] == "b" else 1)
                hashes = 0
                while j < n and line[j] == "#":
                    hashes += 1
                    j += 1
                if j < n and line[j] == '"':
                    in_raw_hashes = hashes
                    i = j + 1
                    continue
            if line[i] == '"':
                in_str = True
                i += 1
                continue
            if line[i] == "'" and i + 2 < n and line[i + 2] == "'":
                i += 3
                continue

            if line[i] == "{":
                depth += 1
                seen_open = True
            elif line[i] == "}":
                depth -= 1
                if seen_open and depth <= 0:
                    return idx + 1
            elif line[i] == ";" and not seen_open:
                return idx + 1
            i += 1
    return len(lines)


def outline_rust(path: Path, filter_pat: str | None = None, show_methods: bool = True) -> None:
    lines = path.read_text(encoding="utf-8", errors="replace").splitlines()
    rx = re.compile(filter_pat, re.IGNORECASE) if filter_pat else None
    rel = path.relative_to(REPO_ROOT) if path.is_relative_to(REPO_ROOT) else path
    print(f"=== {rel} ({len(lines)} lines) ===")

    entries: list[tuple[int, int, str]] = []
    in_raw_hashes: int | None = None
    in_test_mod = False
    test_mod_end = -1

    for idx, line in enumerate(lines):
        lineno = idx + 1
        if in_test_mod and lineno > test_mod_end:
            in_test_mod = False

        # Skip lines inside multiline raw string literals (e.g., GLSL shaders)
        if in_raw_hashes is not None:
            end_tag = '"' + ("#" * in_raw_hashes)
            if end_tag in line:
                in_raw_hashes = None
            continue

        m_raw = re.search(r'\bb?r(#+)"', line)
        if m_raw:
            hashes = len(m_raw.group(1))
            rest = line[m_raw.end() :]
            end_tag = '"' + ("#" * hashes)
            if end_tag not in rest:
                in_raw_hashes = hashes

        m = BANNER_RE.match(line)
        if m:
            title = m.group(1).strip("=- /")
            if title:
                entries.append((lineno, lineno, f"[SEC] {title}"))
            continue

        m = MOD_RE.match(line)
        if m:
            mod_name = m.group(1)
            end = _find_block_end(lines, idx) if "{" in line else lineno
            if mod_name == "tests":
                in_test_mod = True
                test_mod_end = end
                entries.append((lineno, end, "[TST] mod tests"))
            else:
                entries.append((lineno, end, f"[MOD] mod {mod_name}"))
            continue

        m = TYPE_RE.match(line)
        if m:
            kind, name = m.group(1), m.group(2)
            end = _find_block_end(lines, idx)
            tag = {"struct": "STR", "enum": "ENM", "trait": "TRT", "type": "TYP"}[kind]
            entries.append((lineno, end, f"[{tag}] {kind} {name}"))
            continue

        m = IMPL_RE.match(line)
        if m:
            sig = re.sub(r"\s+", " ", m.group(1).strip())
            if len(sig) > 64:
                sig = sig[:61] + "..."
            end = _find_block_end(lines, idx)
            entries.append((lineno, end, f"[IMP] impl {sig}"))
            continue

        m = CONST_RE.match(line)
        if m and not line.startswith("        "):
            end = _find_block_end(lines, idx)
            tag = "[SHD]" if ("SHADER" in m.group(1) or "FRAG" in m.group(1) or "VERT" in m.group(1)) else "[VAR]"
            if end - lineno >= 4 or tag == "[SHD]" or line.lstrip().startswith("pub "):
                entries.append((lineno, end, f"{tag} {m.group(1)}"))
            continue

        m = MACRO_RE.match(line)
        if m:
            end = _find_block_end(lines, idx)
            entries.append((lineno, end, f"[MAC] {m.group(1)}!"))
            continue

        m = FN_RE.match(line)
        if m:
            indent, fn_name = m.group(1), m.group(2)
            is_indented = len(indent) > 0
            if is_indented and not show_methods:
                continue
            end = _find_block_end(lines, idx)
            if in_test_mod:
                entries.append((lineno, end, f"  [test] {fn_name}()"))
            elif is_indented:
                entries.append((lineno, end, f"  .{fn_name}()"))
            else:
                entries.append((lineno, end, f"[FN ] {fn_name}()"))

    matched = 0
    for start, end, label in entries:
        if rx and not rx.search(label):
            continue
        span = f"L{start:>4}-L{end:<4}" if end != start else f"L{start:>4}     "
        print(f"{span} {label}")
        matched += 1
    if rx and matched == 0:
        print(f"(no symbols matched /{filter_pat}/i)")


def main() -> int:
    parser = argparse.ArgumentParser(description="Outline Rust files in aero7-dwm/ without full-file reads")
    parser.add_argument("file", nargs="?", help="Path to a .rs file (relative to repo root or absolute)")
    parser.add_argument("--filter", "-f", help="Regex filter on symbol/section names")
    parser.add_argument("--no-methods", action="store_true", help="Hide indented impl methods")
    parser.add_argument("--summary", action="store_true", help="List all aero7-dwm/src/*.rs files by line count")
    args = parser.parse_args()

    if args.summary or not args.file:
        if not DWM_SRC.is_dir():
            print(f"[ERROR] aero7-dwm/src not found at {DWM_SRC}", file=sys.stderr)
            return 2
        rows = []
        for rs in DWM_SRC.rglob("*.rs"):
            if "target" in rs.parts:
                continue
            n = len(rs.read_text(encoding="utf-8", errors="replace").splitlines())
            rows.append((n, rs.relative_to(REPO_ROOT)))
        rows.sort(reverse=True)
        total = sum(n for n, _ in rows)
        print(f"{DWM_SRC.relative_to(REPO_ROOT)}: {len(rows)} files, {total} total lines")
        for n, rel in rows:
            flag = " [>1200L]" if n > 1200 else ""
            print(f"  {n:>5} L  {rel}{flag}")
        return 0

    target = Path(args.file)
    if not target.is_absolute():
        target = REPO_ROOT / target
    if not target.is_file():
        print(f"[ERROR] File not found: {target}", file=sys.stderr)
        return 2
    outline_rust(target, filter_pat=args.filter, show_methods=not args.no_methods)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
