"""CUE sheet (.cue) parser for lossless whole-disc albums (FLAC/APE/WAV/WV) with CJK encoding auto-detection."""

from __future__ import annotations

import re
from dataclasses import dataclass
from pathlib import Path
from typing import Optional

_LOSSLESS_FALLBACK_EXTS: tuple[str, ...] = (
    ".flac",
    ".ape",
    ".wv",
    ".wav",
    ".alac",
    ".m4a",
    ".aiff",
    ".aif",
    ".dsf",
    ".dff",
    ".mp3",
    ".opus",
    ".ogg",
)

_ENCODING_CANDIDATES: tuple[str, ...] = (
    "utf-8-sig",
    "utf-8",
    "gb18030",
    "big5",
    "shift_jis",
    "cp949",
    "latin-1",
)

_FILE_RE = re.compile(r'^FILE\s+(?:"([^"]+)"|(\S+))\s+\S+', re.IGNORECASE)
_TRACK_RE = re.compile(r"^TRACK\s+(\d+)\s+(\S+)", re.IGNORECASE)
_INDEX_RE = re.compile(r"^INDEX\s+(\d+)\s+(\d+):(\d+):(\d+)", re.IGNORECASE)
_TAG_RE = re.compile(r'^(TITLE|PERFORMER)\s+(?:"(.*)"|(.+))$', re.IGNORECASE)


@dataclass
class CueTrack:
    """Parsed track entry from a CUE sheet."""

    number: int
    title: str
    performer: str
    album: str
    audio_path: str
    start_sec: float
    end_sec: float = 0.0  # 0.0 means play until EOF

    @property
    def duration(self) -> float:
        return max(0.0, self.end_sec - self.start_sec) if self.end_sec > self.start_sec else 0.0

    @property
    def display_title(self) -> str:
        prefix = f"{self.number:02d}."
        if self.performer and self.title:
            return f"{prefix} {self.performer} - {self.title}"
        if self.title:
            return f"{prefix} {self.title}"
        return f"{prefix} Track {self.number:02d}"


def decode_cue_bytes(raw: bytes) -> str:
    """Decode raw CUE file bytes cleanly across UTF-8, GB18030/GBK, Big5, Shift-JIS, CP949."""
    for enc in _ENCODING_CANDIDATES:
        try:
            return raw.decode(enc)
        except UnicodeDecodeError:
            continue
    return raw.decode("utf-8", errors="replace")


def parse_cue_timestamp(mm: int, ss: int, ff: int) -> float:
    """Convert CUE MM:SS:FF (75 CDDA frames per second) to float seconds."""
    return round(mm * 60.0 + ss + (ff / 75.0), 4)


def resolve_cue_audio_path(raw_file: str, base_dir: Optional[Path]) -> str:
    """Resolve FILE reference in a CUE sheet, transparently falling back to sibling lossless files.

    Many archival CUE sheets still reference 'Album.wav' even after the image was compressed to
    'Album.flac', 'Album.ape', or 'Album.wv'.
    """
    normalized = raw_file.replace("\\", "/").strip()
    if base_dir is None:
        return normalized

    direct = base_dir / normalized
    if direct.is_file():
        return str(direct)

    # Try basename inside base_dir (handles C:\rips\album.wav stored inside CUE)
    base_name = Path(normalized).name
    in_dir = base_dir / base_name
    if in_dir.is_file():
        return str(in_dir)

    # Try same stem with lossless/audio extensions
    stem = Path(base_name).stem
    for ext in _LOSSLESS_FALLBACK_EXTS:
        candidate = base_dir / f"{stem}{ext}"
        if candidate.is_file():
            return str(candidate)

    # Case-insensitive stem match inside base_dir
    try:
        stem_lower = stem.lower()
        for entry in base_dir.iterdir():
            if entry.is_file() and entry.stem.lower() == stem_lower and entry.suffix.lower() in _LOSSLESS_FALLBACK_EXTS:
                return str(entry)
    except OSError:
        pass

    return str(direct)


def parse_cue(content: str, base_dir: Optional[Path] = None) -> list[CueTrack]:
    """Parse CUE sheet text into ordered CueTrack entries with exact start/end timestamps."""
    album_title = ""
    album_performer = ""
    current_file = ""
    current_track: Optional[dict] = None
    raw_tracks: list[dict] = []

    for raw_line in content.splitlines():
        line = raw_line.strip()
        if not line or line.upper().startswith("REM "):
            continue

        m_file = _FILE_RE.match(line)
        if m_file:
            fname = m_file.group(1) or m_file.group(2) or ""
            current_file = resolve_cue_audio_path(fname, base_dir)
            continue

        m_trk = _TRACK_RE.match(line)
        if m_trk:
            num = int(m_trk.group(1))
            kind = m_trk.group(2).upper()
            if kind == "AUDIO":
                current_track = {
                    "number": num,
                    "title": "",
                    "performer": "",
                    "audio_path": current_file,
                    "index00": None,
                    "index01": None,
                }
                raw_tracks.append(current_track)
            else:
                current_track = None
            continue

        m_tag = _TAG_RE.match(line)
        if m_tag:
            key = m_tag.group(1).upper()
            val = (m_tag.group(2) if m_tag.group(2) is not None else (m_tag.group(3) or "")).strip()
            if current_track is None:
                if key == "TITLE":
                    album_title = val
                elif key == "PERFORMER":
                    album_performer = val
            else:
                if key == "TITLE":
                    current_track["title"] = val
                elif key == "PERFORMER":
                    current_track["performer"] = val
            continue

        m_idx = _INDEX_RE.match(line)
        if m_idx and current_track is not None:
            idx_num = int(m_idx.group(1))
            sec = parse_cue_timestamp(int(m_idx.group(2)), int(m_idx.group(3)), int(m_idx.group(4)))
            if idx_num == 1:
                current_track["index01"] = sec
            elif idx_num == 0:
                current_track["index00"] = sec

    # Build final tracks and compute end_sec from next track sharing the same backing audio file
    tracks: list[CueTrack] = []
    valid_raw = [t for t in raw_tracks if t["audio_path"] and (t["index01"] is not None or t["index00"] is not None)]
    for i, t in enumerate(valid_raw):
        start_sec = float(t["index01"] if t["index01"] is not None else t["index00"])
        end_sec = 0.0
        if i + 1 < len(valid_raw) and valid_raw[i + 1]["audio_path"] == t["audio_path"]:
            nxt = valid_raw[i + 1]
            # Prefer next track's INDEX 00 pregap if valid and after start_sec, else INDEX 01
            nxt_cut = nxt["index00"] if (nxt["index00"] is not None and nxt["index00"] > start_sec) else nxt["index01"]
            if nxt_cut is not None and nxt_cut > start_sec:
                end_sec = float(nxt_cut)
        tracks.append(
            CueTrack(
                number=int(t["number"]),
                title=t["title"] or f"Track {t['number']:02d}",
                performer=t["performer"] or album_performer,
                album=album_title,
                audio_path=t["audio_path"],
                start_sec=start_sec,
                end_sec=end_sec,
            )
        )
    return tracks


def load_cue_file(path: Path) -> list[CueTrack]:
    """Read and parse a .cue file from disk with automatic CJK/UTF-8 encoding detection."""
    raw = path.read_bytes()
    text = decode_cue_bytes(raw)
    return parse_cue(text, base_dir=path.parent)
