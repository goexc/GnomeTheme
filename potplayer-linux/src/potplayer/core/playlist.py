"""PotPlayer Multi-Album Playlist Engine: natural sorting, sibling discovery, .dpl/.m3u8/.pls I/O."""

from __future__ import annotations

import os
import random
import re
from dataclasses import dataclass, field
from pathlib import Path
from typing import Iterable
from urllib.parse import urlparse

from .constants import (
    DISCOVER_ALL_IN_FOLDER,
    DISCOVER_SELECTED_ONLY,
    DISCOVER_SIMILAR,
    MEDIA_EXTENSIONS,
    PLAYLIST_EXTENSIONS,
    REPEAT_ALL,
    REPEAT_ONE,
    REPEAT_SEQUENTIAL,
    REPEAT_SHUFFLE,
)
from .cue_parser import decode_text_bytes, load_cue_file

_NATURAL_RE = re.compile(r"(\d+)")
_EPISODE_STRIP_RE = re.compile(r"[\d_\-\.\[\]\(\)\s]+")


def natural_sort_key(text: str) -> list[int | str]:
    """Natural sort key so Episode_2 comes before Episode_10."""
    parts = _NATURAL_RE.split(text.lower())
    return [int(p) if p.isdigit() else p for p in parts]


def is_url(target: str) -> bool:
    parsed = urlparse(target)
    return parsed.scheme.lower() in ("http", "https", "rtsp", "rtmp", "mms", "rtp", "udp", "ftp")


def is_media_file(path: Path) -> bool:
    return path.suffix.lower() in MEDIA_EXTENSIONS


def is_playlist_file(path: Path) -> bool:
    return path.suffix.lower() in PLAYLIST_EXTENSIONS


def _similarity_signature(stem: str) -> str:
    """Extract normalized textual skeleton to match consecutive episodes in the same folder."""
    # Strip trailing episode numbers / tags like S01E03, EP04, [1080p], (2024)
    cleaned = re.sub(r"\[[^\]]*\]|\([^)]*\)", " ", stem)
    cleaned = re.sub(r"(?i)\b(s\d+e\d+|ep?\d+|part\s*\d+|cd\d+|\d{3,4}p|x26[45]|h\.?26[45]|hevc|aac|flac)\b", " ", cleaned)
    cleaned = _EPISODE_STRIP_RE.sub("", cleaned).lower()
    return cleaned


def _are_filenames_similar(stem_a: str, stem_b: str) -> bool:
    """Approximate PotPlayer's 'Open similar files together' heuristic."""
    sig_a = _similarity_signature(stem_a)
    sig_b = _similarity_signature(stem_b)
    if not sig_a or not sig_b:
        return True
    if sig_a == sig_b:
        return True
    # Common prefix ratio
    prefix_len = 0
    for ca, cb in zip(sig_a, sig_b):
        if ca == cb:
            prefix_len += 1
        else:
            break
    shorter = min(len(sig_a), len(sig_b))
    return shorter >= 3 and (prefix_len / shorter) >= 0.65


def discover_sibling_media(target_file: Path, mode: str = DISCOVER_SIMILAR) -> list[Path]:
    """Return naturally-sorted list of media files according to PotPlayer's folder-open rule."""
    resolved = target_file.expanduser()
    if mode == DISCOVER_SELECTED_ONLY or not resolved.parent.is_dir():
        return [resolved]

    try:
        candidates = [
            p
            for p in resolved.parent.iterdir()
            if p.is_file() and is_media_file(p)
        ]
    except OSError:
        return [resolved]

    if mode == DISCOVER_SIMILAR:
        target_stem = resolved.stem
        filtered = [
            p
            for p in candidates
            if p == resolved or _are_filenames_similar(target_stem, p.stem)
        ]
        candidates = filtered or [resolved]

    if resolved not in candidates:
        candidates.append(resolved)

    candidates.sort(key=lambda p: natural_sort_key(p.name))
    return candidates


@dataclass
class PlaylistItem:
    """Single playable entry inside an album (supports whole-disc CUE track segments)."""

    path: str
    title: str = ""
    duration: float = 0.0
    start_sec: float = 0.0
    end_sec: float = 0.0
    artist: str = ""
    album: str = ""

    def __post_init__(self) -> None:
        if not self.title:
            if is_url(self.path):
                self.title = self.path
            else:
                self.title = Path(self.path).name

    @property
    def is_cue_segment(self) -> bool:
        return self.start_sec > 0.0 or self.end_sec > 0.0

    @property
    def identity_key(self) -> tuple[str, float, float]:
        return (self.path, round(self.start_sec, 3), round(self.end_sec, 3))

    @property
    def exists(self) -> bool:
        if is_url(self.path):
            return True
        return Path(self.path).is_file()


@dataclass
class PlaylistAlbum:
    """Named PotPlayer playlist tab (Album)."""

    name: str
    items: list[PlaylistItem] = field(default_factory=list)
    current_index: int = -1
    _shuffle_history: list[int] = field(default_factory=list, repr=False)

    def add_items(self, new_items: Iterable[PlaylistItem], deduplicate: bool = False) -> int:
        existing = {it.identity_key for it in self.items} if deduplicate else set()
        added = 0
        for item in new_items:
            key = item.identity_key
            if deduplicate and key in existing:
                continue
            self.items.append(item)
            existing.add(key)
            added += 1
        return added

    def remove_indices(self, indices: Iterable[int]) -> None:
        idx_set = {i for i in indices if 0 <= i < len(self.items)}
        if not idx_set:
            return
        cur_item = self.current_item()
        self.items = [it for i, it in enumerate(self.items) if i not in idx_set]
        if cur_item and cur_item in self.items:
            self.current_index = self.items.index(cur_item)
        elif not self.items:
            self.current_index = -1
        else:
            self.current_index = min(self.current_index, len(self.items) - 1)
        self._shuffle_history.clear()

    def remove_dead(self) -> int:
        before = len(self.items)
        dead_indices = [i for i, it in enumerate(self.items) if not it.exists]
        self.remove_indices(dead_indices)
        return before - len(self.items)

    def clear(self) -> None:
        self.items.clear()
        self.current_index = -1
        self._shuffle_history.clear()

    def current_item(self) -> PlaylistItem | None:
        if 0 <= self.current_index < len(self.items):
            return self.items[self.current_index]
        return None

    def move_item(self, src_index: int, dst_index: int) -> None:
        if not (0 <= src_index < len(self.items) and 0 <= dst_index < len(self.items)):
            return
        if src_index == dst_index:
            return
        cur = self.current_item()
        item = self.items.pop(src_index)
        self.items.insert(dst_index, item)
        if cur is not None:
            self.current_index = self.items.index(cur)

    def sort_by(self, mode: str) -> None:
        cur = self.current_item()
        if mode == "natural":
            self.items.sort(key=lambda it: natural_sort_key(it.title))
        elif mode == "name":
            self.items.sort(key=lambda it: it.title.lower())
        elif mode == "path":
            self.items.sort(key=lambda it: it.path.lower())
        elif mode == "duration":
            self.items.sort(key=lambda it: it.duration)
        elif mode == "reverse":
            self.items.reverse()
        elif mode == "shuffle":
            random.shuffle(self.items)
        if cur is not None and cur in self.items:
            self.current_index = self.items.index(cur)

    def next_index(self, repeat_mode: str = REPEAT_SEQUENTIAL, manual: bool = False) -> int:
        """Compute next track index honoring PotPlayer repeat/shuffle semantics."""
        n = len(self.items)
        if n == 0:
            return -1
        if repeat_mode == REPEAT_ONE and not manual:
            return self.current_index if 0 <= self.current_index < n else 0
        if repeat_mode == REPEAT_SHUFFLE:
            if n == 1:
                return 0
            remaining = [i for i in range(n) if i != self.current_index and i not in self._shuffle_history]
            if not remaining:
                self._shuffle_history.clear()
                remaining = [i for i in range(n) if i != self.current_index]
            nxt = random.choice(remaining)
            if 0 <= self.current_index < n:
                self._shuffle_history.append(self.current_index)
            return nxt
        nxt = self.current_index + 1
        if nxt < n:
            return nxt
        if repeat_mode == REPEAT_ALL or manual:
            return 0 if repeat_mode == REPEAT_ALL else -1
        return -1

    def prev_index(self, repeat_mode: str = REPEAT_SEQUENTIAL) -> int:
        n = len(self.items)
        if n == 0:
            return -1
        if repeat_mode == REPEAT_SHUFFLE and self._shuffle_history:
            return self._shuffle_history.pop()
        prv = self.current_index - 1
        if prv >= 0:
            return prv
        if repeat_mode == REPEAT_ALL:
            return n - 1
        return -1


# ---------------------------------------------------------------------------
# Authentic PotPlayer .dpl (DAUMPLAYLIST), .m3u / .m3u8, and .pls I/O
# ---------------------------------------------------------------------------

def parse_dpl(content: str, base_dir: Path | None = None) -> list[PlaylistItem]:
    """Parse authentic PotPlayer DAUMPLAYLIST (.dpl) text."""
    entries: dict[int, dict[str, str]] = {}
    for raw_line in content.splitlines():
        line = raw_line.strip()
        if not line or line.startswith("DAUMPLAYLIST") or "*" not in line:
            continue
        parts = line.split("*", 2)
        if len(parts) != 3 or not parts[0].isdigit():
            continue
        idx = int(parts[0])
        field_name = parts[1].strip().lower()
        val = parts[2].strip()
        entries.setdefault(idx, {})[field_name] = val

    items: list[PlaylistItem] = []
    for idx in sorted(entries):
        rec = entries[idx]
        file_val = rec.get("file", "")
        if not file_val:
            continue
        if not is_url(file_val) and base_dir and not Path(file_val).is_absolute():
            file_val = str((base_dir / file_val).resolve())
        title = rec.get("title", "")
        dur = 0.0
        if "duration2" in rec:
            try:
                dur = int(rec["duration2"]) / 1000.0
            except ValueError:
                dur = 0.0
        elif "duration" in rec:
            try:
                dur = float(rec["duration"])
            except ValueError:
                dur = 0.0
        items.append(PlaylistItem(path=file_val, title=title, duration=dur))
    return items


def serialize_dpl(items: list[PlaylistItem], current_index: int = -1, playtime_ms: int = 0) -> str:
    """Serialize playlist into native PotPlayer DAUMPLAYLIST (.dpl) format."""
    lines: list[str] = ["DAUMPLAYLIST"]
    if 0 <= current_index < len(items):
        lines.append(f"playname={items[current_index].path}")
    lines.append(f"playtime={max(0, int(playtime_ms))}")
    lines.append("topindex=0")
    lines.append("saveplaypos=0")
    for idx, item in enumerate(items, start=1):
        lines.append(f"{idx}*file*{item.path}")
        if item.title:
            lines.append(f"{idx}*title*{item.title}")
        if item.duration > 0:
            lines.append(f"{idx}*duration2*{int(round(item.duration * 1000))}")
    return "\n".join(lines) + "\n"


def parse_m3u(content: str, base_dir: Path | None = None) -> list[PlaylistItem]:
    """Parse M3U / M3U8 playlist."""
    items: list[PlaylistItem] = []
    pending_title = ""
    pending_dur = 0.0
    for raw_line in content.splitlines():
        line = raw_line.strip()
        if not line:
            continue
        if line.startswith("#EXTINF:"):
            meta = line[len("#EXTINF:") :]
            if "," in meta:
                dur_str, pending_title = meta.split(",", 1)
                try:
                    pending_dur = max(0.0, float(dur_str.strip()))
                except ValueError:
                    pending_dur = 0.0
                pending_title = pending_title.strip()
            continue
        if line.startswith("#"):
            continue
        path_val = line
        if not is_url(path_val) and base_dir and not Path(path_val).is_absolute():
            path_val = str((base_dir / path_val).resolve())
        items.append(PlaylistItem(path=path_val, title=pending_title, duration=pending_dur))
        pending_title = ""
        pending_dur = 0.0
    return items


def serialize_m3u8(items: list[PlaylistItem]) -> str:
    """Serialize playlist to UTF-8 EXTM3U (.m3u8)."""
    lines: list[str] = ["#EXTM3U"]
    for item in items:
        dur = int(round(item.duration)) if item.duration > 0 else -1
        lines.append(f"#EXTINF:{dur},{item.title}")
        lines.append(item.path)
    return "\n".join(lines) + "\n"


def parse_pls(content: str, base_dir: Path | None = None) -> list[PlaylistItem]:
    """Parse INI-style .pls playlist."""
    files: dict[int, str] = {}
    titles: dict[int, str] = {}
    lengths: dict[int, float] = {}
    for raw_line in content.splitlines():
        line = raw_line.strip()
        if "=" not in line:
            continue
        k, v = line.split("=", 1)
        k_low = k.strip().lower()
        v = v.strip()
        if k_low.startswith("file") and k_low[4:].isdigit():
            files[int(k_low[4:])] = v
        elif k_low.startswith("title") and k_low[5:].isdigit():
            titles[int(k_low[5:])] = v
        elif k_low.startswith("length") and k_low[6:].isdigit():
            try:
                lengths[int(k_low[6:])] = max(0.0, float(v))
            except ValueError:
                pass
    items: list[PlaylistItem] = []
    for idx in sorted(files):
        p = files[idx]
        if not is_url(p) and base_dir and not Path(p).is_absolute():
            p = str((base_dir / p).resolve())
        items.append(PlaylistItem(path=p, title=titles.get(idx, ""), duration=lengths.get(idx, 0.0)))
    return items


def load_playlist_file(path: Path) -> list[PlaylistItem]:
    ext = path.suffix.lower()
    if ext == ".cue":
        return [
            PlaylistItem(
                path=tr.audio_path,
                title=tr.display_title,
                duration=tr.duration,
                start_sec=tr.start_sec,
                end_sec=tr.end_sec,
                artist=tr.performer,
                album=tr.album,
            )
            for tr in load_cue_file(path)
        ]
    raw = path.read_bytes()
    text = decode_text_bytes(raw)
    if ext == ".dpl" or text.lstrip().startswith("DAUMPLAYLIST"):
        return parse_dpl(text, base_dir=path.parent)
    if ext == ".pls":
        return parse_pls(text, base_dir=path.parent)
    return parse_m3u(text, base_dir=path.parent)


def save_playlist_file(path: Path, items: list[PlaylistItem], current_index: int = -1, playtime_ms: int = 0) -> None:
    ext = path.suffix.lower()
    if ext == ".dpl":
        data = serialize_dpl(items, current_index=current_index, playtime_ms=playtime_ms)
    else:
        data = serialize_m3u8(items)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(data, encoding="utf-8")


class PlaylistManager:
    """Manages multiple PotPlayer albums and persistence across sessions."""

    def __init__(self, default_album_name: str = "Default Album", storage_path: Path | None = None) -> None:
        self.storage_path = storage_path
        self.albums: list[PlaylistAlbum] = [PlaylistAlbum(name=default_album_name)]
        self.active_album_index: int = 0
        self.repeat_mode: str = REPEAT_SEQUENTIAL

    @property
    def active_album(self) -> PlaylistAlbum:
        if not self.albums:
            self.albums.append(PlaylistAlbum(name="Default Album"))
            self.active_album_index = 0
        self.active_album_index = max(0, min(self.active_album_index, len(self.albums) - 1))
        return self.albums[self.active_album_index]

    def add_album(self, name: str) -> PlaylistAlbum:
        album = PlaylistAlbum(name=name)
        self.albums.append(album)
        self.active_album_index = len(self.albums) - 1
        return album

    def close_album(self, index: int) -> bool:
        if len(self.albums) <= 1 or not (0 <= index < len(self.albums)):
            return False
        self.albums.pop(index)
        if self.active_album_index >= len(self.albums):
            self.active_album_index = len(self.albums) - 1
        return True

    def open_targets(
        self,
        targets: list[str],
        discover_mode: str = DISCOVER_SIMILAR,
        replace_album: bool = True,
    ) -> PlaylistItem | None:
        """Open file(s), folder(s), playlist(s), or URL(s) with authentic PotPlayer semantics."""
        if not targets:
            return None

        resolved_items: list[PlaylistItem] = []
        play_target_path: str | None = None

        # Single local media file -> PotPlayer sibling auto-discovery!
        if len(targets) == 1 and not is_url(targets[0]):
            p = Path(targets[0]).expanduser()
            if p.is_file() and is_playlist_file(p):
                resolved_items = load_playlist_file(p)
                play_target_path = resolved_items[0].path if resolved_items else None
            elif p.is_dir():
                resolved_items = self._scan_folder(p)
                play_target_path = resolved_items[0].path if resolved_items else None
            elif p.is_file():
                siblings = discover_sibling_media(p, mode=discover_mode)
                resolved_items = [PlaylistItem(path=str(s)) for s in siblings]
                play_target_path = str(p)
            else:
                return None
        else:
            for raw in targets:
                if is_url(raw):
                    resolved_items.append(PlaylistItem(path=raw))
                    play_target_path = play_target_path or raw
                    continue
                p = Path(raw).expanduser()
                if p.is_file() and is_playlist_file(p):
                    loaded = load_playlist_file(p)
                    resolved_items.extend(loaded)
                    if loaded and not play_target_path:
                        play_target_path = loaded[0].path
                elif p.is_dir():
                    scanned = self._scan_folder(p)
                    resolved_items.extend(scanned)
                    if scanned and not play_target_path:
                        play_target_path = scanned[0].path
                elif p.is_file():
                    resolved_items.append(PlaylistItem(path=str(p)))
                    play_target_path = play_target_path or str(p)

        if not resolved_items:
            return None

        album = self.active_album
        if replace_album:
            album.clear()
            album.add_items(resolved_items, deduplicate=False)
        else:
            album.add_items(resolved_items, deduplicate=True)

        # Select the exact clicked file inside the discovered album
        target_idx = 0
        if play_target_path:
            for idx, it in enumerate(album.items):
                if os.path.normpath(it.path) == os.path.normpath(play_target_path):
                    target_idx = idx
                    break
        album.current_index = target_idx
        return album.current_item()

    @staticmethod
    def _scan_folder(folder: Path) -> list[PlaylistItem]:
        found: list[Path] = []
        try:
            for p in folder.iterdir():
                if p.is_file() and is_media_file(p):
                    found.append(p)
        except OSError:
            return []
        found.sort(key=lambda p: natural_sort_key(p.name))
        return [PlaylistItem(path=str(p)) for p in found]

    def save_state(self) -> None:
        if not self.storage_path:
            return
        import json

        payload = {
            "active_album_index": self.active_album_index,
            "repeat_mode": self.repeat_mode,
            "albums": [
                {
                    "name": alb.name,
                    "current_index": alb.current_index,
                    "items": [
                        {
                            "path": it.path,
                            "title": it.title,
                            "duration": it.duration,
                            "start_sec": it.start_sec,
                            "end_sec": it.end_sec,
                            "artist": it.artist,
                            "album": it.album,
                        }
                        for it in alb.items
                    ],
                }
                for alb in self.albums
            ],
        }
        self.storage_path.parent.mkdir(parents=True, exist_ok=True)
        tmp = self.storage_path.with_suffix(".json.tmp")
        tmp.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
        tmp.replace(self.storage_path)

    def load_state(self) -> None:
        if not self.storage_path or not self.storage_path.is_file():
            return
        import json

        try:
            payload = json.loads(self.storage_path.read_text(encoding="utf-8"))
            albums_raw = payload.get("albums")
            if isinstance(albums_raw, list) and albums_raw:
                loaded_albums: list[PlaylistAlbum] = []
                for entry in albums_raw:
                    items = [
                        PlaylistItem(
                            path=str(it["path"]),
                            title=str(it.get("title", "")),
                            duration=float(it.get("duration", 0.0)),
                            start_sec=float(it.get("start_sec", 0.0)),
                            end_sec=float(it.get("end_sec", 0.0)),
                            artist=str(it.get("artist", "")),
                            album=str(it.get("album", "")),
                        )
                        for it in entry.get("items", [])
                        if isinstance(it, dict) and it.get("path")
                    ]
                    alb = PlaylistAlbum(
                        name=str(entry.get("name", "Default Album")),
                        items=items,
                        current_index=int(entry.get("current_index", -1)),
                    )
                    if alb.current_index >= len(alb.items):
                        alb.current_index = len(alb.items) - 1
                    loaded_albums.append(alb)
                self.albums = loaded_albums
                self.active_album_index = max(
                    0, min(int(payload.get("active_album_index", 0)), len(self.albums) - 1)
                )
            rep = payload.get("repeat_mode")
            if rep in (REPEAT_SEQUENTIAL, REPEAT_ONE, REPEAT_ALL, REPEAT_SHUFFLE):
                self.repeat_mode = rep
        except Exception:
            pass
