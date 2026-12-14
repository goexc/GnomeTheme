"""CUE sheet (.cue) parser for lossless whole-disc albums (FLAC/APE/WAV/WV) with CJK encoding auto-detection."""

from __future__ import annotations

import codecs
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

_CJK_CANDIDATES: tuple[str, ...] = (
    "gb18030",
    "big5",
    "cp932",
    "cp949",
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

_COMMON_CJK_PUNCT = frozenset("　、。，．！？：；（）「」『』【】《》〈〉—…～・ー")


_HANGUL_PLAIN_L = frozenset({0, 2, 3, 5, 6, 7, 9, 11, 12, 14, 15, 16, 17, 18})
_HANGUL_COMMON_V = frozenset({0, 1, 4, 5, 6, 8, 13, 18, 20})  # ㅏㅐㅓㅔㅕㅗㅜㅡㅣ
_HANGUL_COMMON_T = frozenset({0, 1, 4, 8, 16, 17, 19, 21})    # none, ㄱㄴㄹㅁㅂㅅㅇ
_HANGUL_COMMON_IRREGULAR = frozenset("좋있없같않많꽃빛낮앞옆밑끝숲높깊싶")


def _score_hangul_char(ch: str) -> float:
    """Score a Hangul syllable: KS X 1001 common jamo patterns score high; CP949-only/rare mojibake scores low."""
    try:
        b = ch.encode("cp949")
    except UnicodeEncodeError:
        return -3.0
    # Strict KS X 1001 2,350-syllable plane is 0xB0A1..0xC8FE; anything outside is CP949 extended rare Hangul
    if not (len(b) == 2 and 0xB0 <= b[0] <= 0xC8 and 0xA1 <= b[1] <= 0xFE):
        return -3.0
    if ch in _HANGUL_COMMON_IRREGULAR:
        return 4.5
    idx = ord(ch) - 0xAC00
    l_idx = idx // 588
    v_idx = (idx % 588) // 28
    t_idx = idx % 28
    if l_idx in _HANGUL_PLAIN_L and v_idx in _HANGUL_COMMON_V and t_idx in _HANGUL_COMMON_T:
        return 4.2 if t_idx == 0 else 3.8
    if l_idx in _HANGUL_PLAIN_L and t_idx in _HANGUL_COMMON_T:
        return 1.2
    return -1.2


def _score_cjk_candidate(text: str, encoding: str) -> float:
    """Heuristic quality score distinguishing GB18030, Big5, Shift-JIS/CP932, and CP949."""
    score = 0.0
    non_ascii_count = 0

    # Check ASCII quote balance per line: bad CJK lead-byte swallowing breaks CUE/DPL quotes
    for line in text.splitlines():
        if line.count('"') % 2 == 1:
            score -= 6.0

    for ch in text:
        code = ord(ch)
        if code < 0x80:
            if code < 0x20 and ch not in ("\t", "\n", "\r"):
                score -= 10.0
            continue

        non_ascii_count += 1
        # C1 controls, replacement char, or private use area => almost certainly mojibake
        if 0x80 <= code <= 0x9F or code == 0xFFFD or 0xE000 <= code <= 0xF8FF:
            score -= 12.0
            continue

        # Halfwidth Katakana is a classic mojibake artifact when GBK/Big5/CP949 is decoded as Shift-JIS
        if 0xFF61 <= code <= 0xFF9F:
            score -= 2.5
            continue

        # Box drawing / random Greek / Cyrillic / math symbols / enclosed chars rarely appear in CUE/DPL tags
        if (0x0370 <= code <= 0x04FF) or (0x2460 <= code <= 0x25FF) or (0x3200 <= code <= 0x33FF):
            score -= 2.5
            continue

        if ch in _COMMON_CJK_PUNCT:
            score += 2.0
            continue

        if encoding == "cp949":
            if 0xAC00 <= code <= 0xD7A3:
                score += _score_hangul_char(ch)
            elif 0x3131 <= code <= 0x318E:
                score -= 1.0  # Standalone Jamo rarely appears in album tags; common mojibake from Big5
            elif 0x4E00 <= code <= 0x9FFF:
                try:
                    b = ch.encode("cp949")
                    score += 1.5 if (len(b) == 2 and 0xCA <= b[0] <= 0xFD and 0xA1 <= b[1] <= 0xFE) else -1.5
                except UnicodeEncodeError:
                    score -= 2.5
            else:
                score -= 2.0

        elif encoding == "cp932":
            if 0x3040 <= code <= 0x309F:  # Hiragana
                score += 6.0
            elif 0x30A0 <= code <= 0x30FF:  # Fullwidth Katakana
                score += 5.0
            elif 0x4E00 <= code <= 0x9FFF:
                try:
                    b = ch.encode("euc_jp")
                    if len(b) == 2 and 0xB0 <= b[0] <= 0xCF:  # JIS X 0208 Level 1 Kanji
                        score += 3.0
                    elif len(b) == 2 and 0xD0 <= b[0] <= 0xF4:  # JIS Level 2 Kanji
                        score += 0.2
                    else:
                        score -= 1.5
                except UnicodeEncodeError:
                    score -= 2.5
            else:
                score -= 1.5

        elif encoding == "big5":
            if 0x4E00 <= code <= 0x9FFF:
                try:
                    b = ch.encode("big5")
                    if len(b) == 2 and 0xA4 <= b[0] <= 0xC6:  # Big5 Level 1 common Traditional
                        score += 3.0
                        # Extra bonus for distinctly Traditional chars absent from GB2312
                        try:
                            ch.encode("gb2312")
                        except UnicodeEncodeError:
                            score += 1.2
                    elif len(b) == 2 and 0xC9 <= b[0] <= 0xF9:  # Big5 Level 2 rare
                        score += 0.2
                    else:
                        score -= 1.5
                except UnicodeEncodeError:
                    score -= 2.5
            else:
                score -= 1.5

        elif encoding == "gb18030":
            if 0x4E00 <= code <= 0x9FFF:
                try:
                    b = ch.encode("gb2312")
                    if len(b) == 2 and 0xB0 <= b[0] <= 0xD7:  # GB2312 Level 1 common Simplified
                        score += 3.0
                        # Extra bonus for distinctly Simplified chars absent from Big5
                        try:
                            ch.encode("big5")
                        except UnicodeEncodeError:
                            score += 1.2
                    elif len(b) == 2 and 0xD8 <= b[0] <= 0xF7:  # GB2312 Level 2 rare
                        score += 0.2
                    else:
                        score -= 1.5
                except UnicodeEncodeError:
                    # GBK/GB18030 extension rare Hanzi (often mojibake from Big5/SJIS/CP949)
                    score -= 1.8
            elif 0x3400 <= code <= 0x4DBF or code > 0xFFFF:
                # CJK Ext A/B via 4-byte GB18030 sequences is almost never genuine legacy CUE text
                score -= 3.5
            else:
                score -= 1.5

    if non_ascii_count == 0:
        return 0.0
    return score / float(non_ascii_count)


def decode_text_bytes(raw: bytes) -> str:
    """Decode CUE/playlist bytes cleanly across UTF-16LE/BE, UTF-8, GB18030, Big5, Shift-JIS/CP932 & CP949."""
    if not raw:
        return ""

    # 1. Explicit BOM detection
    if raw.startswith(codecs.BOM_UTF8):
        return raw.decode("utf-8-sig", errors="replace")
    if raw.startswith((codecs.BOM_UTF16_LE, codecs.BOM_UTF16_BE)):
        return raw.decode("utf-16", errors="replace")

    # 2. BOM-less UTF-16LE / UTF-16BE heuristic (common in Windows .dpl files)
    if len(raw) >= 4 and len(raw) % 2 == 0:
        sample = raw[: min(len(raw), 512)]
        even_zeros = sample[0::2].count(0)
        odd_zeros = sample[1::2].count(0)
        half = len(sample) // 2
        if odd_zeros > half * 0.30 and even_zeros < half * 0.05:
            try:
                return raw.decode("utf-16-le")
            except UnicodeDecodeError:
                pass
        elif even_zeros > half * 0.30 and odd_zeros < half * 0.05:
            try:
                return raw.decode("utf-16-be")
            except UnicodeDecodeError:
                pass

    # 3. Strict UTF-8 (valid UTF-8 multi-byte sequences almost never collide with legacy CJK)
    try:
        return raw.decode("utf-8")
    except UnicodeDecodeError:
        pass

    # 4. Competitive CJK scoring so Big5, Shift-JIS/CP932 & CP949 are never swallowed by greedy GB18030
    best_text: Optional[str] = None
    best_score = float("-inf")
    for enc in _CJK_CANDIDATES:
        try:
            decoded = raw.decode(enc)
        except UnicodeDecodeError:
            continue
        sc = _score_cjk_candidate(decoded, enc)
        if sc > best_score:
            best_score = sc
            best_text = decoded

    if best_text is not None:
        return best_text

    try:
        return raw.decode("latin-1")
    except Exception:
        return raw.decode("utf-8", errors="replace")


def decode_cue_bytes(raw: bytes) -> str:
    """Decode raw CUE file bytes cleanly across UTF-8, UTF-16, GB18030/GBK, Big5, Shift-JIS/CP932 & CP949."""
    return decode_text_bytes(raw)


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
