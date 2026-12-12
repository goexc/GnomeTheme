"""Per-file playback resume memory & timestamp bookmarks persistence."""

from __future__ import annotations

import json
import os
import time
from pathlib import Path
from typing import Any

from .config import get_config_dir
from .media_types import BookmarkItem

MAX_RECORDS = 500
MIN_RESUME_SEC = 5.0
END_FINISH_RATIO = 0.96
END_REMAINING_SEC = 10.0


def _norm_key(path: str) -> str:
    if "://" in path:
        return path
    return os.path.normpath(os.path.abspath(path))


class ResumeStore:
    """Stores per-file resume position, track selections, and PotPlayer bookmarks."""

    def __init__(self, path: Path | None = None) -> None:
        self.path = path or (get_config_dir() / "playback_memory.json")
        self._records: dict[str, dict[str, Any]] = {}
        self.load()

    def load(self) -> None:
        if not self.path.is_file():
            self._records = {}
            return
        try:
            raw = json.loads(self.path.read_text(encoding="utf-8"))
            if isinstance(raw, dict):
                self._records = raw
        except Exception:
            self._records = {}

    def save(self) -> None:
        self._prune()
        self.path.parent.mkdir(parents=True, exist_ok=True)
        tmp = self.path.with_suffix(".json.tmp")
        tmp.write_text(json.dumps(self._records, ensure_ascii=False, indent=2), encoding="utf-8")
        tmp.replace(self.path)

    def _prune(self) -> None:
        if len(self._records) <= MAX_RECORDS:
            return
        ordered = sorted(
            self._records.items(),
            key=lambda kv: float(kv[1].get("updated_at", 0.0)),
            reverse=True,
        )
        self._records = dict(ordered[:MAX_RECORDS])

    def update_position(
        self,
        media_path: str,
        position: float,
        duration: float,
        audio_track: int | None = None,
        sub_track: int | None = None,
    ) -> None:
        if not media_path or duration <= 0:
            return
        key = _norm_key(media_path)
        rec = self._records.setdefault(key, {})
        # If near the start or effectively finished, clear saved position (keep bookmarks!)
        remaining = duration - position
        if position < MIN_RESUME_SEC or (position / duration) >= END_FINISH_RATIO or remaining < END_REMAINING_SEC:
            rec["position"] = 0.0
        else:
            rec["position"] = round(position, 2)
        rec["duration"] = round(duration, 2)
        if audio_track is not None:
            rec["audio_track"] = audio_track
        if sub_track is not None:
            rec["sub_track"] = sub_track
        rec["updated_at"] = time.time()

    def get_resume_position(self, media_path: str) -> float:
        if not media_path:
            return 0.0
        rec = self._records.get(_norm_key(media_path))
        if not rec:
            return 0.0
        pos = float(rec.get("position", 0.0))
        return pos if pos >= MIN_RESUME_SEC else 0.0

    def get_bookmarks(self, media_path: str) -> list[BookmarkItem]:
        if not media_path:
            return []
        rec = self._records.get(_norm_key(media_path), {})
        raw_list = rec.get("bookmarks", [])
        items: list[BookmarkItem] = []
        for entry in raw_list:
            if isinstance(entry, dict) and "time_sec" in entry:
                items.append(
                    BookmarkItem(
                        time_sec=float(entry["time_sec"]),
                        label=str(entry.get("label", "")),
                        created_at=float(entry.get("created_at", 0.0)),
                    )
                )
        items.sort(key=lambda b: b.time_sec)
        return items

    def add_bookmark(self, media_path: str, time_sec: float, label: str = "") -> BookmarkItem:
        key = _norm_key(media_path)
        rec = self._records.setdefault(key, {})
        raw_list: list[dict[str, Any]] = list(rec.get("bookmarks", []))
        bm = BookmarkItem(time_sec=round(max(0.0, time_sec), 2), label=label, created_at=time.time())
        raw_list.append({"time_sec": bm.time_sec, "label": bm.label, "created_at": bm.created_at})
        raw_list.sort(key=lambda x: float(x["time_sec"]))
        rec["bookmarks"] = raw_list
        rec["updated_at"] = time.time()
        self.save()
        return bm

    def remove_bookmark(self, media_path: str, index: int) -> None:
        key = _norm_key(media_path)
        rec = self._records.get(key)
        if not rec:
            return
        raw_list: list[dict[str, Any]] = list(rec.get("bookmarks", []))
        if 0 <= index < len(raw_list):
            raw_list.pop(index)
            rec["bookmarks"] = raw_list
            rec["updated_at"] = time.time()
            self.save()

    def clear_bookmarks(self, media_path: str) -> None:
        key = _norm_key(media_path)
        rec = self._records.get(key)
        if rec and "bookmarks" in rec:
            rec["bookmarks"] = []
            self.save()
