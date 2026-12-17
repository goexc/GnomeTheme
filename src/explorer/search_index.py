#!/usr/bin/env python3
"""
Aero7 Explorer - Persistent Incremental SQLite Search Index & Win7 Query Engine

Pure-stdlib SQLite (WAL mode) incremental search index stored at
`~/.cache/aero7-explorer/search_index.db` (respecting `XDG_CACHE_HOME`), with:
  - Schema: `entries(path PRIMARY KEY, parent_dir, name, name_lower, ext, size,
    mtime, is_dir, indexed_at)` + B-tree indexes on `parent_dir`, `name_lower`, `ext`.
  - Incremental folder-navigation upserts & `Gio.FileMonitor` event sync.
  - Throttled, non-blocking background daemon warmup across standard user
    libraries (`Desktop`, `Documents`, `Downloads`, `Pictures`, `Music`, `Videos`)
    strictly capped by depth & entry budget.
  - Windows 7 Search query syntax parser (`parse_win7_search_query`):
    substrings, quoted phrases, `kind:`, `ext:`, `size:`, `datemodified:`, `content:`.
"""

from __future__ import annotations

import collections
import dataclasses
import datetime
import os
import re
import sqlite3
import stat
import threading
import time
from pathlib import Path
from typing import Any, Sequence

DEFAULT_WARMUP_MAX_DEPTH = 4
DEFAULT_WARMUP_MAX_ENTRIES = 25000
DEFAULT_WARMUP_BATCH_SIZE = 200
DEFAULT_WARMUP_YIELD_SECONDS = 0.015

_SKIP_DIR_NAMES = frozenset({
    ".git",
    ".hg",
    ".svn",
    ".cache",
    "__pycache__",
    "node_modules",
    ".venv",
    "venv",
    ".Trash",
    "Trash",
})

_SKIP_ROOT_PREFIXES = frozenset({"/proc", "/sys", "/dev", "/run"})

_SIZE_UNIT_MULT: dict[str, int] = {
    "": 1,
    "b": 1,
    "k": 1024,
    "kb": 1024,
    "m": 1024 ** 2,
    "mb": 1024 ** 2,
    "g": 1024 ** 3,
    "gb": 1024 ** 3,
    "t": 1024 ** 4,
    "tb": 1024 ** 4,
}

_SIZE_PRESETS: dict[str, tuple[int | None, int | None, bool, bool]] = {
    "empty": (0, 0, True, True),
    "tiny": (1, 10 * 1024, True, True),
    "small": (10 * 1024, 100 * 1024, False, True),
    "medium": (100 * 1024, 1024 * 1024, False, True),
    "large": (1024 * 1024, 16 * 1024 * 1024, False, True),
    "huge": (16 * 1024 * 1024, 128 * 1024 * 1024, False, True),
    "gigantic": (128 * 1024 * 1024, None, False, True),
}

_KIND_ALIASES: dict[str, str] = {
    "folder": "folder",
    "folders": "folder",
    "dir": "folder",
    "directory": "folder",
    "picture": "picture",
    "pictures": "picture",
    "photo": "picture",
    "photos": "picture",
    "image": "picture",
    "images": "picture",
    "video": "video",
    "videos": "video",
    "movie": "video",
    "movies": "video",
    "music": "music",
    "audio": "music",
    "song": "music",
    "songs": "music",
    "document": "document",
    "documents": "document",
    "doc": "document",
    "docs": "document",
    "text": "document",
    "archive": "archive",
    "archives": "archive",
    "zip": "archive",
    "compressed": "archive",
    "script": "script",
    "scripts": "script",
    "program": "script",
    "programs": "script",
    "executable": "script",
}

KIND_EXTENSIONS: dict[str, frozenset[str]] = {
    "picture": frozenset({
        "png", "jpg", "jpeg", "jpe", "gif", "bmp", "webp", "svg", "ico",
        "tif", "tiff", "avif", "heic", "heif", "raw", "cr2", "nef", "psd",
    }),
    "video": frozenset({
        "mp4", "mkv", "avi", "mov", "wmv", "webm", "flv", "m4v", "mpg",
        "mpeg", "ts", "3gp", "ogv",
    }),
    "music": frozenset({
        "mp3", "flac", "wav", "ogg", "oga", "m4a", "aac", "wma", "opus",
        "aiff", "mid", "midi",
    }),
    "document": frozenset({
        "txt", "md", "markdown", "rst", "log", "csv", "tsv", "json", "yaml",
        "yml", "toml", "ini", "cfg", "conf", "xml", "html", "htm", "css",
        "pdf", "doc", "docx", "odt", "rtf", "xls", "xlsx", "ods", "ppt",
        "pptx", "odp", "epub", "tex",
    }),
    "archive": frozenset({
        "zip", "tar", "gz", "tgz", "bz2", "tbz2", "xz", "txz", "7z", "rar",
        "zst", "lz4", "cab", "iso",
    }),
    "script": frozenset({
        "sh", "bash", "zsh", "fish", "py", "js", "mjs", "ts", "rb", "pl",
        "php", "ps1", "bat", "cmd", "c", "h", "cpp", "hpp", "rs", "go",
        "java", "kt", "lua", "desktop",
    }),
}

_SIZE_NUM_RE = re.compile(r"^(\d+(?:\.\d+)?)\s*(b|kb|k|mb|m|gb|g|tb|t)?$", re.IGNORECASE)
_QUERY_TOKEN_RE = re.compile(r'([a-zA-Z]+:"[^"]*")|"([^"]*)"|(\S+)')
_ISO_DATE_RE = re.compile(r"^(\d{4})-(\d{1,2})-(\d{1,2})$")


@dataclasses.dataclass(frozen=True)
class Win7SizeFilter:
    min_bytes: int | None = None
    max_bytes: int | None = None
    min_inclusive: bool = True
    max_inclusive: bool = True

    def matches(self, size_bytes: int) -> bool:
        if self.min_bytes is not None:
            if self.min_inclusive:
                if size_bytes < self.min_bytes:
                    return False
            elif size_bytes <= self.min_bytes:
                return False
        if self.max_bytes is not None:
            if self.max_inclusive:
                if size_bytes > self.max_bytes:
                    return False
            elif size_bytes >= self.max_bytes:
                return False
        return True


@dataclasses.dataclass(frozen=True)
class Win7DateFilter:
    min_ts: float | None = None
    max_ts: float | None = None

    def matches(self, mtime: float) -> bool:
        if mtime <= 0:
            return False
        if self.min_ts is not None and mtime < self.min_ts:
            return False
        if self.max_ts is not None and mtime > self.max_ts:
            return False
        return True


@dataclasses.dataclass(frozen=True)
class Win7SearchQuery:
    raw: str = ""
    text_terms: tuple[str, ...] = ()
    extensions: frozenset[str] = frozenset()
    kinds: frozenset[str] = frozenset()
    size_filters: tuple[Win7SizeFilter, ...] = ()
    date_filters: tuple[Win7DateFilter, ...] = ()
    content_terms: tuple[str, ...] = ()

    @property
    def is_empty(self) -> bool:
        return not (
            self.text_terms
            or self.extensions
            or self.kinds
            or self.size_filters
            or self.date_filters
            or self.content_terms
        )

    @property
    def has_filters(self) -> bool:
        return bool(
            self.extensions
            or self.kinds
            or self.size_filters
            or self.date_filters
            or self.content_terms
        )


@dataclasses.dataclass(frozen=True)
class IndexedEntry:
    path: str
    parent_dir: str
    name: str
    ext: str
    size: int
    mtime: float
    is_dir: bool
    indexed_at: float


def default_search_index_path() -> Path:
    xdg_cache = os.environ.get("XDG_CACHE_HOME", "").strip()
    base = Path(xdg_cache) if xdg_cache else (Path.home() / ".cache")
    return base / "aero7-explorer" / "search_index.db"


def _norm_path(p: str | Path) -> str:
    return os.path.normpath(str(p))


def _extract_ext(name: str, is_dir: bool) -> str:
    if is_dir or not name:
        return ""
    suffix = Path(name).suffix.lower().lstrip(".")
    return suffix


def _escape_like(value: str) -> str:
    return value.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")


def _parse_iso_day_bounds(raw: str) -> tuple[float, float] | None:
    m = _ISO_DATE_RE.match(raw.strip())
    if not m:
        return None
    try:
        y, mo, d = int(m.group(1)), int(m.group(2)), int(m.group(3))
        start = datetime.datetime(y, mo, d, 0, 0, 0).timestamp()
        end = datetime.datetime(y, mo, d, 23, 59, 59, 999999).timestamp()
        return start, end
    except ValueError:
        return None


def _parse_date_token(
    val: str,
    *,
    now: datetime.datetime | None = None,
) -> Win7DateFilter | None:
    low = (val or "").strip().lower().replace(" ", "")
    if not low:
        return None
    cur = now if now is not None else datetime.datetime.now()
    tz = cur.tzinfo
    today_start = datetime.datetime(cur.year, cur.month, cur.day, 0, 0, 0, tzinfo=tz)
    today_end = datetime.datetime(cur.year, cur.month, cur.day, 23, 59, 59, 999999, tzinfo=tz)

    if low == "today":
        return Win7DateFilter(min_ts=today_start.timestamp(), max_ts=today_end.timestamp())
    if low == "yesterday":
        y0 = today_start - datetime.timedelta(days=1)
        y1 = today_end - datetime.timedelta(days=1)
        return Win7DateFilter(min_ts=y0.timestamp(), max_ts=y1.timestamp())
    if low in ("thisweek", "week"):
        w0 = today_start - datetime.timedelta(days=cur.weekday())
        return Win7DateFilter(min_ts=w0.timestamp(), max_ts=today_end.timestamp())
    if low == "lastweek":
        this_mon = today_start - datetime.timedelta(days=cur.weekday())
        prev_mon = this_mon - datetime.timedelta(days=7)
        prev_sun = this_mon - datetime.timedelta(microseconds=1)
        return Win7DateFilter(min_ts=prev_mon.timestamp(), max_ts=prev_sun.timestamp())
    if low in ("thismonth", "month"):
        m0 = datetime.datetime(cur.year, cur.month, 1, 0, 0, 0, tzinfo=tz)
        return Win7DateFilter(min_ts=m0.timestamp(), max_ts=today_end.timestamp())
    if low in ("thisyear", "year"):
        y0 = datetime.datetime(cur.year, 1, 1, 0, 0, 0, tzinfo=tz)
        return Win7DateFilter(min_ts=y0.timestamp(), max_ts=today_end.timestamp())
    if ".." in low:
        lhs, rhs = low.split("..", 1)
        lo_b = _parse_iso_day_bounds(lhs) if lhs.strip() else None
        hi_b = _parse_iso_day_bounds(rhs) if rhs.strip() else None
        if lo_b is not None or hi_b is not None:
            return Win7DateFilter(
                min_ts=lo_b[0] if lo_b is not None else None,
                max_ts=hi_b[1] if hi_b is not None else None,
            )
        return None
    for op in (">=", "<=", ">", "<", "="):
        if low.startswith(op):
            bounds = _parse_iso_day_bounds(low[len(op) :])
            if bounds is None:
                return None
            if op == ">=":
                return Win7DateFilter(min_ts=bounds[0])
            if op == ">":
                return Win7DateFilter(min_ts=bounds[1] + 0.001)
            if op == "<=":
                return Win7DateFilter(max_ts=bounds[1])
            if op == "<":
                return Win7DateFilter(max_ts=bounds[0] - 0.001)
            return Win7DateFilter(min_ts=bounds[0], max_ts=bounds[1])
    bounds = _parse_iso_day_bounds(low)
    if bounds is not None:
        return Win7DateFilter(min_ts=bounds[0], max_ts=bounds[1])
    return None


def _parse_size_scalar(expr: str) -> int | None:
    m = _SIZE_NUM_RE.match(expr.strip())
    if not m:
        return None
    val = float(m.group(1))
    unit = (m.group(2) or "").lower()
    return int(round(val * _SIZE_UNIT_MULT.get(unit, 1)))


def _parse_size_token(val: str) -> Win7SizeFilter | None:
    low = (val or "").strip().lower()
    if not low:
        return None
    if low in _SIZE_PRESETS:
        lo, hi, lo_inc, hi_inc = _SIZE_PRESETS[low]
        return Win7SizeFilter(
            min_bytes=lo,
            max_bytes=hi,
            min_inclusive=lo_inc,
            max_inclusive=hi_inc,
        )
    if ".." in low:
        lhs, rhs = low.split("..", 1)
        lo = _parse_size_scalar(lhs) if lhs.strip() else None
        hi = _parse_size_scalar(rhs) if rhs.strip() else None
        if lo is not None or hi is not None:
            return Win7SizeFilter(min_bytes=lo, max_bytes=hi, min_inclusive=True, max_inclusive=True)
        return None
    for op in (">=", "<=", ">", "<", "="):
        if low.startswith(op):
            num = _parse_size_scalar(low[len(op) :])
            if num is None:
                return None
            if op == ">=":
                return Win7SizeFilter(min_bytes=num, min_inclusive=True)
            if op == ">":
                return Win7SizeFilter(min_bytes=num, min_inclusive=False)
            if op == "<=":
                return Win7SizeFilter(max_bytes=num, max_inclusive=True)
            if op == "<":
                return Win7SizeFilter(max_bytes=num, max_inclusive=False)
            return Win7SizeFilter(min_bytes=num, max_bytes=num, min_inclusive=True, max_inclusive=True)
    exact = _parse_size_scalar(low)
    if exact is not None:
        return Win7SizeFilter(min_bytes=exact, max_bytes=exact, min_inclusive=True, max_inclusive=True)
    return None


def parse_win7_search_query(
    raw: str,
    *,
    now: datetime.datetime | None = None,
) -> Win7SearchQuery:
    """
    Parse Windows 7 Windows Search query syntax:
      - Plain substrings & quoted phrases
      - `kind:picture|video|music|document|folder` (and common aliases)
      - `ext:.pdf|pdf` (supports comma-separated lists & leading dot / `*`)
      - `size:>1MB|<100KB|empty|tiny|small|medium|large|huge|gigantic`
      - `datemodified:today|yesterday|thisweek|thismonth|thisyear|YYYY-MM-DD`
      - `content:<text>`
    """
    text_terms: list[str] = []
    exts: set[str] = set()
    kinds: set[str] = set()
    sizes: list[Win7SizeFilter] = []
    dates: list[Win7DateFilter] = []
    contents: list[str] = []

    for m in _QUERY_TOKEN_RE.finditer(raw or ""):
        kv_quoted, quoted, bare = m.group(1), m.group(2), m.group(3)
        if quoted is not None:
            q = quoted.strip().lower()
            if q:
                text_terms.append(q)
            continue
        tok = (kv_quoted if kv_quoted is not None else (bare or "")).strip()
        if not tok:
            continue
        low = tok.lower()
        if low.startswith("ext:"):
            rhs = low[4:].strip().strip('"')
            for part in rhs.split(","):
                cleaned = part.strip().lstrip("*").lstrip(".")
                if cleaned:
                    exts.add(cleaned)
        elif low.startswith("kind:"):
            rhs = low[5:].strip().strip('"')
            for part in rhs.split(","):
                mapped = _KIND_ALIASES.get(part.strip())
                if mapped:
                    kinds.add(mapped)
        elif low.startswith("size:"):
            sf = _parse_size_token(low[5:].strip().strip('"'))
            if sf is not None:
                sizes.append(sf)
        elif low.startswith(("datemodified:", "modified:")):
            rhs = low.split(":", 1)[1].strip().strip('"')
            df = _parse_date_token(rhs, now=now)
            if df is not None:
                dates.append(df)
        elif low.startswith("content:"):
            rhs = low[8:].strip().strip('"')
            if rhs:
                contents.append(rhs)
        else:
            text_terms.append(low)

    return Win7SearchQuery(
        raw=raw or "",
        text_terms=tuple(text_terms),
        extensions=frozenset(exts),
        kinds=frozenset(kinds),
        size_filters=tuple(sizes),
        date_filters=tuple(dates),
        content_terms=tuple(contents),
    )


def _file_matches_content(path_str: str, terms: tuple[str, ...]) -> bool:
    if not terms:
        return True
    try:
        with open(path_str, "rb") as fh:
            raw = fh.read(131072)
    except OSError:
        return False
    if b"\x00" in raw[:2048]:
        return False
    text = raw.decode("utf-8", errors="ignore").lower()
    return all(term in text for term in terms)


def default_warmup_roots(xdg: dict[str, Path] | None = None) -> list[Path]:
    """Return deduplicated existing standard user library roots for throttled background warmup."""
    home = Path.home()
    candidates: list[Path] = []
    if xdg:
        for key in ("desktop", "documents", "downloads", "pictures", "music", "videos"):
            p = xdg.get(key)
            if isinstance(p, Path):
                candidates.append(p)
    for folder_name in ("Desktop", "Documents", "Downloads", "Pictures", "Music", "Videos"):
        candidates.append(home / folder_name)

    seen: set[str] = set()
    roots: list[Path] = []
    for p in candidates:
        try:
            if not p.is_dir():
                continue
            rp = str(p.resolve())
        except OSError:
            continue
        if rp not in seen:
            seen.add(rp)
            roots.append(Path(rp))
    return roots


class SearchIndex:
    """Thread-safe persistent SQLite WAL search index for Aero7 Explorer."""

    def __init__(self, db_path: str | Path | None = None) -> None:
        self.db_path: Path = Path(db_path) if db_path is not None else default_search_index_path()
        self._lock = threading.RLock()
        self._closed = False
        self._warmup_cancel = threading.Event()
        self._warmup_thread: threading.Thread | None = None
        self._conn = self._open_db()

    def _open_db(self) -> sqlite3.Connection:
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        conn = sqlite3.connect(
            str(self.db_path),
            timeout=5.0,
            check_same_thread=False,
        )
        conn.execute("PRAGMA journal_mode=WAL;")
        conn.execute("PRAGMA synchronous=NORMAL;")
        conn.execute("PRAGMA temp_store=MEMORY;")
        conn.execute("PRAGMA busy_timeout=3000;")
        conn.executescript(
            """
            CREATE TABLE IF NOT EXISTS entries (
                path TEXT PRIMARY KEY,
                parent_dir TEXT NOT NULL,
                name TEXT NOT NULL,
                name_lower TEXT NOT NULL,
                ext TEXT NOT NULL,
                size INTEGER NOT NULL,
                mtime REAL NOT NULL,
                is_dir INTEGER NOT NULL,
                indexed_at REAL NOT NULL
            );
            CREATE INDEX IF NOT EXISTS idx_entries_parent_dir ON entries(parent_dir);
            CREATE INDEX IF NOT EXISTS idx_entries_name_lower ON entries(name_lower);
            CREATE INDEX IF NOT EXISTS idx_entries_ext ON entries(ext);
            CREATE TABLE IF NOT EXISTS indexed_roots (
                root_path TEXT PRIMARY KEY,
                indexed_at REAL NOT NULL,
                entry_count INTEGER NOT NULL DEFAULT 0
            );
            """
        )
        conn.commit()
        return conn

    def __enter__(self) -> "SearchIndex":
        return self

    def __exit__(self, *_exc: Any) -> None:
        self.close()

    def close(self) -> None:
        self.stop_warmup(join_timeout=1.0)
        with self._lock:
            if not self._closed:
                self._closed = True
                try:
                    self._conn.close()
                except Exception:
                    pass

    def journal_mode(self) -> str:
        with self._lock:
            if self._closed:
                return ""
            row = self._conn.execute("PRAGMA journal_mode;").fetchone()
            return str(row[0]).lower() if row else ""

    def entry_count(self) -> int:
        with self._lock:
            if self._closed:
                return 0
            row = self._conn.execute("SELECT COUNT(*) FROM entries;").fetchone()
            return int(row[0]) if row else 0

    def has_indexed_tree(self, root_dir: str | Path) -> bool:
        norm = _norm_path(root_dir)
        with self._lock:
            if self._closed:
                return False
            row = self._conn.execute(
                "SELECT 1 FROM indexed_roots WHERE root_path = ? LIMIT 1;",
                (norm,),
            ).fetchone()
            if row is not None:
                return True
            row2 = self._conn.execute(
                "SELECT 1 FROM entries WHERE parent_dir = ? LIMIT 1;",
                (norm,),
            ).fetchone()
            return row2 is not None

    def upsert_entry(
        self,
        path: str | Path,
        *,
        parent_dir: str | None = None,
        name: str | None = None,
        size: int | None = None,
        mtime: float | None = None,
        is_dir: bool | None = None,
        indexed_at: float | None = None,
    ) -> bool:
        """Upsert a single filesystem path (stats disk if metadata omitted; deletes if gone)."""
        norm = _norm_path(path)
        p = Path(norm)
        if name is None or size is None or mtime is None or is_dir is None:
            try:
                st = os.lstat(norm)
            except OSError:
                self.remove_path(norm, recursive=True)
                return False
            is_d = stat.S_ISDIR(st.st_mode)
            if is_dir is None:
                is_dir = is_d
            if size is None:
                size = 0 if is_dir else int(st.st_size)
            if mtime is None:
                mtime = float(st.st_mtime)
            if name is None:
                name = p.name or norm

        par = _norm_path(parent_dir) if parent_dir is not None else _norm_path(p.parent)
        now_ts = float(indexed_at if indexed_at is not None else time.time())
        ext = _extract_ext(name, bool(is_dir))
        row = (
            norm,
            par,
            name,
            name.lower(),
            ext,
            max(0, int(size)),
            float(mtime),
            1 if is_dir else 0,
            now_ts,
        )
        with self._lock:
            if self._closed:
                return False
            self._conn.execute(
                """
                INSERT INTO entries
                    (path, parent_dir, name, name_lower, ext, size, mtime, is_dir, indexed_at)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
                ON CONFLICT(path) DO UPDATE SET
                    parent_dir=excluded.parent_dir,
                    name=excluded.name,
                    name_lower=excluded.name_lower,
                    ext=excluded.ext,
                    size=excluded.size,
                    mtime=excluded.mtime,
                    is_dir=excluded.is_dir,
                    indexed_at=excluded.indexed_at;
                """,
                row,
            )
            self._conn.commit()
        return True

    def upsert_directory_entries(
        self,
        dir_path: str | Path,
        entries: Sequence[Any] | None = None,
        *,
        prune_missing: bool = True,
        indexed_at: float | None = None,
    ) -> int:
        """
        Incrementally upsert all direct children of `dir_path` in a single transaction.
        Accepts pre-loaded `FileEntry` / duck-typed objects or scans `dir_path` directly.
        """
        norm_dir = _norm_path(dir_path)
        now_ts = float(indexed_at if indexed_at is not None else time.time())
        rows: list[tuple[str, str, str, str, str, int, float, int, float]] = []

        if entries is not None:
            for item in entries:
                item_path = getattr(item, "path", None)
                if not item_path:
                    continue
                norm_item = _norm_path(item_path)
                nm = str(getattr(item, "name", "") or Path(norm_item).name)
                is_d = bool(getattr(item, "is_dir", False))
                sz = 0 if is_d else max(0, int(getattr(item, "size", 0) or 0))
                mt = float(getattr(item, "mtime", 0.0) or 0.0)
                par = _norm_path(Path(norm_item).parent)
                rows.append((
                    norm_item,
                    par,
                    nm,
                    nm.lower(),
                    _extract_ext(nm, is_d),
                    sz,
                    mt,
                    1 if is_d else 0,
                    now_ts,
                ))
        else:
            try:
                with os.scandir(norm_dir) as it:
                    for de in it:
                        try:
                            st = de.stat(follow_symlinks=False)
                        except OSError:
                            continue
                        is_d = stat.S_ISDIR(st.st_mode)
                        norm_item = _norm_path(de.path)
                        nm = de.name
                        rows.append((
                            norm_item,
                            norm_dir,
                            nm,
                            nm.lower(),
                            _extract_ext(nm, is_d),
                            0 if is_d else int(st.st_size),
                            float(st.st_mtime),
                            1 if is_d else 0,
                            now_ts,
                        ))
            except OSError:
                return 0

        with self._lock:
            if self._closed:
                return 0
            if rows:
                self._conn.executemany(
                    """
                    INSERT INTO entries
                        (path, parent_dir, name, name_lower, ext, size, mtime, is_dir, indexed_at)
                    VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
                    ON CONFLICT(path) DO UPDATE SET
                        parent_dir=excluded.parent_dir,
                        name=excluded.name,
                        name_lower=excluded.name_lower,
                        ext=excluded.ext,
                        size=excluded.size,
                        mtime=excluded.mtime,
                        is_dir=excluded.is_dir,
                        indexed_at=excluded.indexed_at;
                    """,
                    rows,
                )
            if prune_missing:
                keep_paths = {r[0] for r in rows}
                existing = [
                    r[0]
                    for r in self._conn.execute(
                        "SELECT path FROM entries WHERE parent_dir = ?;",
                        (norm_dir,),
                    ).fetchall()
                ]
                stale = [p for p in existing if p not in keep_paths]
                for sp in stale:
                    self._delete_path_unlocked(sp, recursive=True)

            self._conn.execute(
                """
                INSERT INTO indexed_roots (root_path, indexed_at, entry_count)
                VALUES (?, ?, ?)
                ON CONFLICT(root_path) DO UPDATE SET
                    indexed_at=excluded.indexed_at,
                    entry_count=excluded.entry_count;
                """,
                (norm_dir, now_ts, len(rows)),
            )
            self._conn.commit()
        return len(rows)

    def _delete_path_unlocked(self, norm_path: str, *, recursive: bool = True) -> int:
        cur = self._conn.execute("DELETE FROM entries WHERE path = ?;", (norm_path,))
        deleted = cur.rowcount if cur.rowcount and cur.rowcount > 0 else 0
        if recursive:
            prefix = norm_path if norm_path.endswith(os.sep) else (norm_path + os.sep)
            like_pat = _escape_like(prefix) + "%"
            cur2 = self._conn.execute(
                "DELETE FROM entries WHERE path LIKE ? ESCAPE '\\';",
                (like_pat,),
            )
            if cur2.rowcount and cur2.rowcount > 0:
                deleted += cur2.rowcount
            self._conn.execute(
                "DELETE FROM indexed_roots WHERE root_path = ? OR root_path LIKE ? ESCAPE '\\';",
                (norm_path, like_pat),
            )
        return deleted

    def remove_path(self, path: str | Path, *, recursive: bool = True) -> int:
        """Delete `path` (and all descendants when `recursive=True`) from the index."""
        norm = _norm_path(path)
        with self._lock:
            if self._closed:
                return 0
            deleted = self._delete_path_unlocked(norm, recursive=recursive)
            self._conn.commit()
            return deleted

    def handle_fs_event(
        self,
        event_type: str,
        path: str | Path | None,
        other_path: str | Path | None = None,
    ) -> None:
        """Apply an incremental update from a `Gio.FileMonitor` event."""
        if not path:
            return
        ev = (event_type or "").strip().lower()
        if "deleted" in ev or "moved_out" in ev:
            self.remove_path(path, recursive=True)
        elif "renamed" in ev or ev == "moved":
            self.remove_path(path, recursive=True)
            if other_path:
                self.upsert_entry(other_path)
                if Path(other_path).is_dir():
                    self.upsert_directory_entries(other_path, prune_missing=True)
        elif any(k in ev for k in ("created", "changed", "moved_in", "attribute")):
            self.upsert_entry(path)

    def index_tree(
        self,
        root_dir: str | Path,
        *,
        max_depth: int = DEFAULT_WARMUP_MAX_DEPTH,
        max_entries: int = DEFAULT_WARMUP_MAX_ENTRIES,
        batch_size: int = DEFAULT_WARMUP_BATCH_SIZE,
        yield_seconds: float = 0.0,
        cancel_event: threading.Event | None = None,
        include_hidden: bool = False,
    ) -> int:
        """BFS walk `root_dir` and incrementally upsert entries into SQLite with throttling."""
        root_p = Path(root_dir)
        if not root_p.is_dir():
            return 0
        norm_root = _norm_path(root_p)
        queue: collections.deque[tuple[str, int]] = collections.deque([(norm_root, 0)])
        pending: list[tuple[str, str, str, str, str, int, float, int, float]] = []
        total = 0

        def _flush() -> None:
            if not pending:
                return
            with self._lock:
                if self._closed:
                    pending.clear()
                    return
                self._conn.executemany(
                    """
                    INSERT INTO entries
                        (path, parent_dir, name, name_lower, ext, size, mtime, is_dir, indexed_at)
                    VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
                    ON CONFLICT(path) DO UPDATE SET
                        parent_dir=excluded.parent_dir,
                        name=excluded.name,
                        name_lower=excluded.name_lower,
                        ext=excluded.ext,
                        size=excluded.size,
                        mtime=excluded.mtime,
                        is_dir=excluded.is_dir,
                        indexed_at=excluded.indexed_at;
                    """,
                    pending,
                )
                self._conn.commit()
            pending.clear()

        while queue and total < max_entries:
            if self._closed or (cancel_event is not None and cancel_event.is_set()):
                break
            cur_dir, depth = queue.popleft()
            if depth > 0 and cur_dir in _SKIP_ROOT_PREFIXES:
                continue
            now_ts = time.time()
            try:
                with os.scandir(cur_dir) as it:
                    for de in it:
                        if self._closed or (cancel_event is not None and cancel_event.is_set()):
                            break
                        nm = de.name
                        if not include_hidden and nm.startswith("."):
                            continue
                        try:
                            st = de.stat(follow_symlinks=False)
                        except OSError:
                            continue
                        is_d = stat.S_ISDIR(st.st_mode)
                        norm_item = _norm_path(de.path)
                        pending.append((
                            norm_item,
                            cur_dir,
                            nm,
                            nm.lower(),
                            _extract_ext(nm, is_d),
                            0 if is_d else int(st.st_size),
                            float(st.st_mtime),
                            1 if is_d else 0,
                            now_ts,
                        ))
                        total += 1
                        if is_d and depth < max_depth and nm not in _SKIP_DIR_NAMES:
                            try:
                                if not de.is_symlink():
                                    queue.append((norm_item, depth + 1))
                            except OSError:
                                pass
                        if len(pending) >= batch_size:
                            _flush()
                            if yield_seconds > 0.0:
                                if cancel_event is not None:
                                    if cancel_event.wait(yield_seconds):
                                        break
                                else:
                                    time.sleep(yield_seconds)
                        if total >= max_entries:
                            break
            except OSError:
                continue

        _flush()
        with self._lock:
            if not self._closed:
                self._conn.execute(
                    """
                    INSERT INTO indexed_roots (root_path, indexed_at, entry_count)
                    VALUES (?, ?, ?)
                    ON CONFLICT(root_path) DO UPDATE SET
                        indexed_at=excluded.indexed_at,
                        entry_count=excluded.entry_count;
                    """,
                    (norm_root, time.time(), total),
                )
                self._conn.commit()
        return total

    def start_background_warmup(
        self,
        roots: Sequence[str | Path] | None = None,
        *,
        xdg: dict[str, Path] | None = None,
        max_depth: int = DEFAULT_WARMUP_MAX_DEPTH,
        max_entries: int = DEFAULT_WARMUP_MAX_ENTRIES,
        batch_size: int = DEFAULT_WARMUP_BATCH_SIZE,
        yield_seconds: float = DEFAULT_WARMUP_YIELD_SECONDS,
    ) -> threading.Thread:
        """Start a lightweight, throttled non-blocking daemon thread warming up user libraries."""
        self.stop_warmup(join_timeout=0.5)
        self._warmup_cancel = threading.Event()
        cancel_ev = self._warmup_cancel
        target_roots = list(roots) if roots is not None else default_warmup_roots(xdg)

        def _worker() -> None:
            remaining = max_entries
            for root in target_roots:
                if self._closed or cancel_ev.is_set() or remaining <= 0:
                    break
                indexed = self.index_tree(
                    root,
                    max_depth=max_depth,
                    max_entries=remaining,
                    batch_size=batch_size,
                    yield_seconds=yield_seconds,
                    cancel_event=cancel_ev,
                )
                remaining -= indexed

        t = threading.Thread(target=_worker, name="aero7-search-warmup", daemon=True)
        self._warmup_thread = t
        t.start()
        return t

    def stop_warmup(self, *, join_timeout: float = 0.5) -> None:
        self._warmup_cancel.set()
        t = self._warmup_thread
        self._warmup_thread = None
        if t is not None and t.is_alive():
            try:
                t.join(timeout=join_timeout)
            except Exception:
                pass

    def query(
        self,
        raw_query: str | Win7SearchQuery,
        *,
        root_dir: str | Path | None = None,
        show_hidden: bool = False,
        limit: int = 500,
        now: datetime.datetime | None = None,
    ) -> list[IndexedEntry]:
        """Execute a fast SQLite-indexed Windows 7 search query scoped optionally under `root_dir`."""
        q = (
            raw_query
            if isinstance(raw_query, Win7SearchQuery)
            else parse_win7_search_query(raw_query, now=now)
        )
        if q.is_empty:
            return []

        clauses: list[str] = []
        params: list[Any] = []
        norm_root: str | None = None
        root_prefix: str | None = None

        if root_dir is not None:
            norm_root = _norm_path(root_dir)
            root_prefix = norm_root if norm_root.endswith(os.sep) else (norm_root + os.sep)
            clauses.append("(parent_dir = ? OR path LIKE ? ESCAPE '\\')")
            params.append(norm_root)
            params.append(_escape_like(root_prefix) + "%")

        for term in q.text_terms:
            clauses.append("name_lower LIKE ? ESCAPE '\\'")
            params.append(f"%{_escape_like(term)}%")

        if q.extensions:
            placeholders = ",".join("?" for _ in q.extensions)
            clauses.append(f"(is_dir = 0 AND ext IN ({placeholders}))")
            params.extend(sorted(q.extensions))

        if q.kinds:
            kind_ors: list[str] = []
            if "folder" in q.kinds:
                kind_ors.append("is_dir = 1")
            file_exts: set[str] = set()
            for k in q.kinds:
                if k != "folder":
                    file_exts.update(KIND_EXTENSIONS.get(k, ()))
            if file_exts:
                placeholders = ",".join("?" for _ in file_exts)
                kind_ors.append(f"(is_dir = 0 AND ext IN ({placeholders}))")
                params.extend(sorted(file_exts))
            if kind_ors:
                clauses.append("(" + " OR ".join(kind_ors) + ")")

        if q.size_filters:
            if "folder" not in q.kinds:
                clauses.append("is_dir = 0")
            for sf in q.size_filters:
                if sf.min_bytes is not None:
                    op = ">=" if sf.min_inclusive else ">"
                    clauses.append(f"size {op} ?")
                    params.append(sf.min_bytes)
                if sf.max_bytes is not None:
                    op = "<=" if sf.max_inclusive else "<"
                    clauses.append(f"size {op} ?")
                    params.append(sf.max_bytes)

        for df in q.date_filters:
            clauses.append("mtime > 0")
            if df.min_ts is not None:
                clauses.append("mtime >= ?")
                params.append(df.min_ts)
            if df.max_ts is not None:
                clauses.append("mtime <= ?")
                params.append(df.max_ts)

        if q.content_terms:
            clauses.append("is_dir = 0")

        if not show_hidden:
            clauses.append("name NOT LIKE '.%'")

        where_sql = " AND ".join(clauses) if clauses else "1=1"
        fetch_cap = max(limit * 2, limit + 100) if (q.content_terms or not show_hidden) else limit
        sql = (
            "SELECT path, parent_dir, name, ext, size, mtime, is_dir, indexed_at "
            f"FROM entries WHERE {where_sql} "
            "ORDER BY is_dir DESC, name_lower ASC LIMIT ?;"
        )
        params.append(fetch_cap)

        with self._lock:
            if self._closed:
                return []
            rows = self._conn.execute(sql, params).fetchall()

        results: list[IndexedEntry] = []
        for r in rows:
            entry_path = str(r[0])
            if root_prefix is not None:
                # Exact case-aware containment verification on POSIX
                if os.name != "nt" and not entry_path.startswith(root_prefix):
                    continue
                if not show_hidden:
                    rel = entry_path[len(root_prefix) :]
                    if any(part.startswith(".") for part in rel.split(os.sep) if part):
                        continue
            if q.content_terms and not _file_matches_content(entry_path, q.content_terms):
                continue
            results.append(
                IndexedEntry(
                    path=entry_path,
                    parent_dir=str(r[1]),
                    name=str(r[2]),
                    ext=str(r[3]),
                    size=int(r[4]),
                    mtime=float(r[5]),
                    is_dir=bool(r[6]),
                    indexed_at=float(r[7]),
                )
            )
            if len(results) >= limit:
                break
        return results
