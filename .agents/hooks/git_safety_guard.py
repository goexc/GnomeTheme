#!/usr/bin/env python3
"""
Zero-token PreToolUse hook: blocks accidental staging of gitignored secrets or
copyrighted Win7 assets (AGENTS.md, deploy.local.*, extracted/, local-assets/, *.zip, dist/).
"""

from __future__ import annotations

import json
import re
import sys

GIT_ADD_RE = re.compile(r"\bgit\s+(?:-[^\s]+\s+)*(?:add|stage)\b", re.IGNORECASE)
FORCE_FLAG_RE = re.compile(r"(?:^|\s)(?:-f|--force)(?:\s|$)")
FORBIDDEN_PATH_RE = re.compile(
    r"(?:^|[\s\"'/\\])(?:AGENTS\.md|deploy\.local[^\s\"']*|extracted(?:[/\\][^\s\"']*)?|local-assets(?:[/\\][^\s\"']*)?|dist(?:[/\\][^\s\"']*)?|\S+\.zip|\.env(?:\.\S+)?|\S+\.(?:key|pem))(?=$|[\s\"'])",
    re.IGNORECASE,
)


def emit(decision: str, reason: str | None = None) -> None:
    payload = {"decision": decision}
    if reason:
        payload["reason"] = reason
    sys.stdout.write(json.dumps(payload, ensure_ascii=False))


def main() -> int:
    try:
        raw = sys.stdin.read()
        data = json.loads(raw) if raw.strip() else {}
    except Exception:
        emit("allow")
        return 0

    tool_call = data.get("toolCall") or {}
    args = tool_call.get("args") or {}
    cmd = str(args.get("CommandLine") or args.get("command") or "")

    if not GIT_ADD_RE.search(cmd):
        emit("allow")
        return 0

    if FORCE_FLAG_RE.search(cmd):
        emit(
            "deny",
            "Blocked by git-copyright-secret-guard: 'git add -f/--force' is forbidden in GnomeTheme to prevent committing credentials (AGENTS.md, deploy.local.*) or copyrighted Win7 assets (extracted/, local-assets/, *.zip).",
        )
        return 0

    m = FORBIDDEN_PATH_RE.search(cmd)
    if m:
        emit(
            "deny",
            f"Blocked by git-copyright-secret-guard: staging protected gitignored path '{m.group(0).strip()}' is forbidden. Keep credentials and Win7/BYOA assets out of Git.",
        )
        return 0

    emit("allow")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
