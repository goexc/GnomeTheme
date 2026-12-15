#!/usr/bin/env python3
"""
Zero-token PreToolUse hook: prevents blowing token budgets by blindly reading
extracted/win7-reference/catalog.json (93k lines) or >1,200-line source monoliths
without StartLine/EndLine bounds.
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

MONOLITH_LINE_THRESHOLD = 1200
SOURCE_EXTS = {".py", ".js", ".css", ".tmpl", ".rs"}


def emit(decision: str, reason: str | None = None) -> None:
    payload = {"decision": decision}
    if reason:
        payload["reason"] = reason
    sys.stdout.write(json.dumps(payload, ensure_ascii=False))


def suggest_outline_cmd(path: Path) -> str:
    ext = path.suffix.lower()
    if ext == ".js":
        return f"python .agents/skills/aero7-shell-extension/scripts/js_outline.py \"{path}\""
    if ext == ".rs":
        return f"python .agents/skills/aero7-dwm-compositor/scripts/rs_outline.py \"{path}\""
    if ext in (".css", ".tmpl"):
        return f"python .agents/skills/aero7-theme-tokens/scripts/css_section_map.py \"{path}\""
    return f"python .agents/skills/aero7-gtk4-apps/scripts/py_outline.py \"{path}\" --classes-only"


def main() -> int:
    try:
        raw = sys.stdin.read()
        data = json.loads(raw) if raw.strip() else {}
    except Exception:
        emit("allow")
        return 0

    tool_call = data.get("toolCall") or {}
    args = tool_call.get("args") or {}
    path_str = str(args.get("Path") or args.get("AbsolutePath") or args.get("path") or "").strip()
    if not path_str:
        emit("allow")
        return 0

    start = args.get("StartLine") or args.get("start_line")
    end = args.get("EndLine") or args.get("end_line")
    norm = path_str.replace("\\", "/").lower()

    # 1. Always guard 2.36MB / 93,010-line Win7 catalog.json unless tiny explicit range <= 120 lines
    if norm.endswith("extracted/win7-reference/catalog.json"):
        span = (int(end) - int(start) + 1) if (start is not None and end is not None) else 999999
        if span > 120:
            emit(
                "deny",
                "Blocked by large-file-token-guard: catalog.json has 93,010 lines (2.36 MB). Query it via: python .agents/skills/aero7-assets-byoa/scripts/query_win7_catalog.py --dll <name> --kind <kind> --limit 20",
            )
            return 0
        emit("allow")
        return 0

    # 2. If StartLine or EndLine is provided, allow targeted reads immediately
    if start is not None or end is not None:
        emit("allow")
        return 0

    # 3. For unranged reads on large source monoliths (>1,200 lines), redirect to outline script
    target = Path(path_str)
    if target.suffix.lower() in SOURCE_EXTS and target.is_file():
        try:
            # Fast byte pre-check (>35KB likely >1,200 lines)
            if target.stat().st_size > 35_000:
                with target.open("rb") as fh:
                    line_count = fh.read().count(b"\n") + 1
                if line_count > MONOLITH_LINE_THRESHOLD:
                    hint = suggest_outline_cmd(target)
                    emit(
                        "deny",
                        f"Blocked by large-file-token-guard: '{target.name}' has {line_count} lines. First inspect its symbol/section map with `{hint}`, then call read_file with explicit StartLine and EndLine.",
                    )
                    return 0
        except OSError:
            pass

    emit("allow")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
