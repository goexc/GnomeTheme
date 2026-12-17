#!/usr/bin/env python3
"""
Aero7 Explorer - Authentic Windows 7 ItemsView Grouping Engine

Clean-room pure-Python grouping classifiers and collapse-state helpers for
Windows 7 Explorer (`none`, `name`, `date`, `type`, `size`, plus `folder` for
Win7 Libraries Arrange by: Folder). Zero GTK runtime dependency so every
bucket rule and collapse helper is 100% unit-testable headlessly.
"""

from __future__ import annotations

import datetime
import unicodedata
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Callable, Sequence

VALID_GROUP_MODES: tuple[str, ...] = ("none", "name", "date", "type", "size")

_FALLBACK_LABELS: dict[str, str] = {
    "group.none": "(None)",
    "group.folders": "Folders",
    "group.other": "Other",
    "group.date_today": "Today",
    "group.date_yesterday": "Yesterday",
    "group.date_earlier_week": "Earlier this week",
    "group.date_earlier_month": "Earlier this month",
    "group.date_earlier_year": "Earlier this year",
    "group.date_long_ago": "A long time ago",
    "group.size_unspecified": "Unspecified",
    "group.size_empty": "Empty (0 KB)",
    "group.size_tiny": "Tiny (0 - 10 KB)",
    "group.size_small": "Small (10 - 100 KB)",
    "group.size_medium": "Medium (100 KB - 1 MB)",
    "group.size_large": "Large (1 - 16 MB)",
    "group.size_huge": "Huge (16 - 128 MB)",
    "group.size_gigantic": "Gigantic (> 128 MB)",
    "type.folder": "File folder",
    "type.file": "File",
}

_KB = 1024
_MB = 1024 * 1024


@dataclass
class GroupBucket:
    """Single Win7 Explorer collapsible group section."""

    key: str
    label: str
    entries: list[Any]

    @property
    def count(self) -> int:
        return len(self.entries)

    @property
    def header_text(self) -> str:
        return f"{self.label} ({len(self.entries)})"


def _resolve_tr(translate: Callable[[str], str] | None, key: str) -> str:
    if translate is not None:
        try:
            res = translate(key)
            if isinstance(res, str) and res and res != key:
                return res
        except Exception:
            pass
    return _FALLBACK_LABELS.get(key, key)


def normalize_group_by(mode: str | None) -> str:
    """Normalize persisted/menu group_by keys (maps legacy `mtime` -> `date`)."""
    raw = (mode or "none").strip().lower()
    if raw == "mtime":
        return "date"
    if raw in ("none", "name", "date", "type", "size", "folder"):
        return raw
    return "none"


def _extract_leading_ascii(name: str) -> str:
    """Extract normalized ASCII base character for Latin letters/digits, else ''."""
    s = (name or "").lstrip()
    if not s:
        return ""
    ch = s[0]
    if ch.isascii():
        return ch.upper()
    decomp = unicodedata.normalize("NFKD", ch)
    for part in decomp:
        if part.isascii() and (part.isalpha() or part.isdigit()):
            return part.upper()
    return ""


def classify_name_bucket(
    name: str,
    translate: Callable[[str], str] | None = None,
) -> tuple[str, str]:
    """
    Classify an item display name into exact Win7 Name buckets:
      `0-9`, `A-H`, `I-P`, `Q-Z`, `Other` (handles CJK/Unicode gracefully).
    """
    ch = _extract_leading_ascii(name)
    if "0" <= ch <= "9":
        return "name:0_09", "0-9"
    if "A" <= ch <= "H":
        return "name:1_ah", "A-H"
    if "I" <= ch <= "P":
        return "name:2_ip", "I-P"
    if "Q" <= ch <= "Z":
        return "name:3_qz", "Q-Z"
    return "name:4_other", _resolve_tr(translate, "group.other")


def classify_date_bucket(
    mtime: float,
    *,
    now: datetime.datetime | None = None,
    translate: Callable[[str], str] | None = None,
) -> tuple[str, str]:
    """
    Classify a POSIX modification timestamp into calendar-day accurate Win7 buckets:
      `Today`, `Yesterday`, `Earlier this week`, `Earlier this month`,
      `Earlier this year`, `A long time ago`.
    """
    if not isinstance(mtime, (int, float)) or mtime <= 0:
        return "date:5_long_ago", _resolve_tr(translate, "group.date_long_ago")

    cur = now if now is not None else datetime.datetime.now()
    try:
        dt = (
            datetime.datetime.fromtimestamp(float(mtime), tz=cur.tzinfo)
            if cur.tzinfo is not None
            else datetime.datetime.fromtimestamp(float(mtime))
        )
    except (OSError, OverflowError, ValueError):
        return "date:5_long_ago", _resolve_tr(translate, "group.date_long_ago")

    today = cur.date()
    d = dt.date()
    yesterday = today - datetime.timedelta(days=1)
    week_start = today - datetime.timedelta(days=today.weekday())
    month_start = today.replace(day=1)
    year_start = today.replace(month=1, day=1)

    if d >= today:
        return "date:0_today", _resolve_tr(translate, "group.date_today")
    if d == yesterday:
        return "date:1_yesterday", _resolve_tr(translate, "group.date_yesterday")
    if d >= week_start:
        return "date:2_earlier_week", _resolve_tr(translate, "group.date_earlier_week")
    if d >= month_start:
        return "date:3_earlier_month", _resolve_tr(translate, "group.date_earlier_month")
    if d >= year_start:
        return "date:4_earlier_year", _resolve_tr(translate, "group.date_earlier_year")
    return "date:5_long_ago", _resolve_tr(translate, "group.date_long_ago")


def classify_type_bucket(
    entry: Any,
    translate: Callable[[str], str] | None = None,
) -> tuple[str, str]:
    """Classify into Win7 Type buckets: Folders first, then localized file type label."""
    if bool(getattr(entry, "is_dir", False)):
        return "type:0_folder", _resolve_tr(translate, "type.folder")
    type_key = str(getattr(entry, "type_key", "") or "type.file")
    lbl = _resolve_tr(translate, type_key)
    return f"type:1_{lbl.lower()}", lbl


def classify_size_bucket(
    entry: Any,
    translate: Callable[[str], str] | None = None,
) -> tuple[str, str]:
    """
    Classify into exact Win7 Size buckets:
      `Unspecified` (folders), `Empty (0 KB)`, `Tiny (0 - 10 KB)`,
      `Small (10 - 100 KB)`, `Medium (100 KB - 1 MB)`, `Large (1 - 16 MB)`,
      `Huge (16 - 128 MB)`, `Gigantic (> 128 MB)`.
    """
    if bool(getattr(entry, "is_dir", False)):
        return "size:0_unspecified", _resolve_tr(translate, "group.size_unspecified")
    sz = max(0, int(getattr(entry, "size", 0) or 0))
    if sz <= 0:
        return "size:1_empty", _resolve_tr(translate, "group.size_empty")
    if sz <= 10 * _KB:
        return "size:2_tiny", _resolve_tr(translate, "group.size_tiny")
    if sz <= 100 * _KB:
        return "size:3_small", _resolve_tr(translate, "group.size_small")
    if sz <= 1 * _MB:
        return "size:4_medium", _resolve_tr(translate, "group.size_medium")
    if sz <= 16 * _MB:
        return "size:5_large", _resolve_tr(translate, "group.size_large")
    if sz <= 128 * _MB:
        return "size:6_huge", _resolve_tr(translate, "group.size_huge")
    return "size:7_gigantic", _resolve_tr(translate, "group.size_gigantic")


def classify_folder_bucket(
    entry: Any,
    translate: Callable[[str], str] | None = None,
) -> tuple[str, str]:
    """Classify Library items by source folder location (`Arrange by: Folder`)."""
    src_loc = str(getattr(entry, "source_location", "") or "")
    if not src_loc:
        p_str = getattr(entry, "path", None)
        if p_str:
            src_loc = str(Path(p_str).parent)
    if src_loc:
        p_loc = Path(src_loc)
        lbl = f"{p_loc.name} ({src_loc})" if p_loc.name else src_loc
        return f"folder:{src_loc.lower()}", lbl
    return "folder:other", _resolve_tr(translate, "group.other")


def group_entries(
    entries: Sequence[Any],
    group_by: str,
    *,
    translate: Callable[[str], str] | None = None,
    now: datetime.datetime | None = None,
    ascending: bool = True,
) -> list[GroupBucket]:
    """
    Partition `entries` into ordered `GroupBucket` instances for `group_by`.
    When `group_by == 'none'`, returns a single ungrouped bucket if non-empty.
    """
    mode = normalize_group_by(group_by)
    if mode == "none":
        return [GroupBucket(key="all", label="", entries=list(entries))] if entries else []

    buckets: dict[str, tuple[str, list[Any]]] = {}
    for entry in entries:
        if mode == "name":
            name = str(getattr(entry, "display_name", "") or getattr(entry, "name", "") or "")
            key, label = classify_name_bucket(name, translate)
        elif mode == "date":
            mtime = float(getattr(entry, "mtime", 0.0) or 0.0)
            key, label = classify_date_bucket(mtime, now=now, translate=translate)
        elif mode == "type":
            key, label = classify_type_bucket(entry, translate)
        elif mode == "size":
            key, label = classify_size_bucket(entry, translate)
        elif mode == "folder":
            key, label = classify_folder_bucket(entry, translate)
        else:
            name = str(getattr(entry, "display_name", "") or getattr(entry, "name", "") or "")
            key, label = classify_name_bucket(name, translate)

        if key not in buckets:
            buckets[key] = (label, [])
        buckets[key][1].append(entry)

    ordered_keys = sorted(buckets.keys(), reverse=not ascending)
    return [GroupBucket(key=k, label=buckets[k][0], entries=buckets[k][1]) for k in ordered_keys]


def toggle_group_collapse(collapsed_keys: set[str], group_key: str) -> bool:
    """Toggle collapse state for `group_key` in place. Returns True if now expanded."""
    if group_key in collapsed_keys:
        collapsed_keys.discard(group_key)
        return True
    collapsed_keys.add(group_key)
    return False


def filter_visible_entries(
    buckets: Sequence[GroupBucket],
    collapsed_keys: set[str] | frozenset[str],
) -> list[tuple[GroupBucket, bool, list[Any]]]:
    """
    Return `(bucket, is_expanded, visible_entries)` tuples where collapsed
    buckets emit an empty `visible_entries` list while preserving bucket headers.
    """
    out: list[tuple[GroupBucket, bool, list[Any]]] = []
    for bucket in buckets:
        expanded = bucket.key not in collapsed_keys
        out.append((bucket, expanded, list(bucket.entries) if expanded else []))
    return out
