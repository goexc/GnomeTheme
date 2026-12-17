#!/usr/bin/env python3
"""
Zero-token PreToolUse hook (ADR-0005 L18): blocks accidental staging of gitignored secrets
or original Windows 7 binaries/UI assets (AGENTS.md, deploy.local.*, extracted/, local-assets/,
os/, win7-assets/, dist/, *.dll/*.exe/*.msstyles/*.png/*.wav/*.ttf/*.cur/*.zip, etc.).
"""

from __future__ import annotations

import json
import re
import sys

CMD_SEGMENT_SPLIT_RE = re.compile(r"(?:&&|\|\||[;|\r\n])")
GIT_ADD_RE = re.compile(
    r"\bgit\s+(?:(?:-[Cc]\s+\S+|(?:--git-dir|--work-tree|--namespace|--super-prefix|--config-env)\s+\S+|-[^\s]+)\s+)*(?:add|stage)\b",
    re.IGNORECASE,
)
FORCE_FLAG_RE = re.compile(r"(?:^|\s)(?:--force(?:=\S+)?|-[a-zA-Z]*f[a-zA-Z]*)(?=$|[\s\"'])")
FORBIDDEN_PATH_RE = re.compile(
    r"(?:^|[\s\"'/\\])(?:"
    r"AGENTS\.md|"
    r"deploy\.local[^\s\"']*|"
    r"(?:extracted|local-assets|dist|os|build|win7-assets)(?:[/\\][^\s\"']*)?|"
    r"aero7-dwm[/\\]target(?:[/\\][^\s\"']*)?|"
    r"\.env(?:\.\S+)?|"
    r"\S+\.(?:zip|iso|tar\.gz|cab|key|pem|dll|exe|msstyles|mun|cpl|cur|ani|ico|bmp|ttf|otf|ttc|wav|gadget|themepack|png|jpg|jpeg)"
    r")(?=$|[\s\"'])",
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
        if not raw.strip():
            emit(
                "deny",
                "Blocked by git-copyright-secret-guard: empty hook payload (failing closed).",
            )
            return 2
        data = json.loads(raw)
        if not isinstance(data, dict):
            raise ValueError("Hook payload must be a JSON object")
    except Exception as exc:
        emit(
            "deny",
            f"Blocked by git-copyright-secret-guard: malformed hook JSON payload ({exc}); failing closed.",
        )
        return 2

    tool_call = data.get("toolCall")
    if tool_call is None:
        tool_call = {}
    if not isinstance(tool_call, dict):
        emit(
            "deny",
            "Blocked by git-copyright-secret-guard: invalid toolCall payload (failing closed).",
        )
        return 2
    args = tool_call.get("args")
    if args is None:
        args = {}
    if not isinstance(args, dict):
        emit(
            "deny",
            "Blocked by git-copyright-secret-guard: invalid args payload (failing closed).",
        )
        return 2
    cmd = str(args.get("CommandLine") or args.get("command") or "")

    for seg in CMD_SEGMENT_SPLIT_RE.split(cmd):
        add_match = GIT_ADD_RE.search(seg)
        if not add_match:
            continue

        add_tail = seg[add_match.end() :]
        if FORCE_FLAG_RE.search(add_tail):
            emit(
                "deny",
                "Blocked by git-copyright-secret-guard: 'git add -f/--force' (including combined short flags like -Af/-fA) is forbidden in GnomeTheme to prevent committing credentials (AGENTS.md, deploy.local.*) or copyrighted Win7 assets (extracted/, local-assets/, *.zip).",
            )
            return 0

        m = FORBIDDEN_PATH_RE.search(seg)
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
