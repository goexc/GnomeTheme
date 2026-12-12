#!/usr/bin/env python3
"""
Fast token-saving query tool for extracted/win7-reference/catalog.json (2.36MB / 93k lines).
Never read catalog.json directly with read_file; query it via this CLI instead.
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")

REPO_ROOT = Path(__file__).resolve().parents[4]
REF_ROOT = REPO_ROOT / "extracted" / "win7-reference"
CATALOG_PATH = REF_ROOT / "catalog.json"


def main() -> int:
    parser = argparse.ArgumentParser(description="Query Win7 reference catalog.json without blowing token budget")
    parser.add_argument("--summary", action="store_true", help="Print kind & top-25 source counts")
    parser.add_argument("--dll", "--source", dest="dll", help="Case-insensitive substring match on source/source_rel")
    parser.add_argument("--kind", choices=["icon", "image", "bitmap", "cursor", "avatar", "wallpaper"])
    parser.add_argument("--id", dest="res_id", help="Exact or substring match on res_id")
    parser.add_argument("--query", "-q", help="Case-insensitive match across source, source_rel, preview, res_type, res_id")
    parser.add_argument("--min-size", type=int, default=0, help="Filter max(width, height) >= N")
    parser.add_argument("--max-size", type=int, default=0, help="Filter max(width, height) <= N")
    parser.add_argument("--limit", type=int, default=20, help="Max results to print (default 20, cap 100)")
    parser.add_argument("--abs-preview", action="store_true", help="Print absolute paths to preview images")
    args = parser.parse_args()

    if not CATALOG_PATH.is_file():
        print(f"[ERROR] Catalog not found: {CATALOG_PATH}", file=sys.stderr)
        print("Hint: Run 'python src/tools/import_win7_pack.py extracted/win7-ultimate' first.", file=sys.stderr)
        return 2

    data = json.loads(CATALOG_PATH.read_text(encoding="utf-8"))
    summary = data.get("summary", {})

    if args.summary:
        print(f"Total items: {summary.get('total_items')} (parsed binaries: {summary.get('parsed_binaries')})")
        print("By kind:", ", ".join(f"{k}={v}" for k, v in summary.get("by_kind", {}).items()))
        top_src = list(summary.get("by_source", {}).items())[:25]
        print("Top 25 sources:", ", ".join(f"{k}({v})" for k, v in top_src))
        return 0

    items = data.get("items", [])
    dll_q = args.dll.lower() if args.dll else None
    id_q = str(args.res_id).lower() if args.res_id is not None else None
    text_q = args.query.lower() if args.query else None
    limit = max(1, min(100, args.limit))

    matches = []
    for it in items:
        if args.kind and it.get("kind") != args.kind:
            continue
        if dll_q:
            src = f"{it.get('source', '')} {it.get('source_rel', '')}".lower()
            if dll_q not in src:
                continue
        if id_q is not None:
            rid = str(it.get("res_id", "")).lower()
            if rid != id_q and id_q not in rid:
                continue
        if text_q:
            blob = " ".join(
                str(it.get(k, "")) for k in ("source", "source_rel", "preview", "res_type", "res_id", "kind")
            ).lower()
            if text_q not in blob:
                continue
        dim = max(int(it.get("width") or 0), int(it.get("height") or 0))
        if args.min_size and dim < args.min_size:
            continue
        if args.max_size and dim > args.max_size:
            continue
        matches.append(it)

    print(f"Matched {len(matches)} item(s); showing first {min(len(matches), limit)}:")
    print(f"{'KIND':<9} {'SOURCE':<22} {'RES_ID':<12} {'DIM':<11} {'SIZES':<18} PREVIEW")
    for it in matches[:limit]:
        kind = str(it.get("kind", ""))
        src = str(it.get("source", ""))[:22]
        rid = str(it.get("res_id", ""))[:12]
        dim = f"{it.get('width', 0)}x{it.get('height', 0)}"
        sizes = ",".join(str(s) for s in (it.get("sizes") or []))[:18]
        prev = str(it.get("preview", ""))
        if args.abs_preview and prev:
            prev = str((REF_ROOT / prev).resolve())
        print(f"{kind:<9} {src:<22} {rid:<12} {dim:<11} {sizes:<18} {prev}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
