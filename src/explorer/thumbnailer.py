#!/usr/bin/env python3
"""
Aero7 Explorer - Asynchronous Two-Level Thumbnail Cache Engine

Provides non-blocking thumbnail generation for high-resolution images and videos:
  - Controlled background ThreadPoolExecutor with per-scope generation/epoch
    cancellation so rapid directory navigation or selection changes never stall
    on stale work.
  - Level 1: Thread-safe in-memory LRU cache (OrderedDict) for instant re-display
    without flicker on sort/selection changes.
  - Level 2: Freedesktop Thumbnail Managing Standard disk cache
    (~/.cache/thumbnails/normal/ <=128px and large/ <=256px) using MD5 of the
    canonical file:// URI and PNG tEXt Thumb::URI / Thumb::MTime validation.
  - Video frame extraction via system `ffmpegthumbnailer` (preferred) or
    `ffmpeg` (fallback), gracefully degrading to file-type icons when neither
    tool is installed.
  - Pure-Python URI/hash/PNG metadata/LRU/disk-cache logic works headlessly
    even when PyGObject (gi) is unavailable.
"""

from __future__ import annotations

import concurrent.futures
import hashlib
import os
import posixpath
import shutil
import struct
import subprocess
import tempfile
import threading
import urllib.parse
import zlib
from collections import OrderedDict
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Callable

try:
    import gi

    gi.require_version("Gdk", "4.0")
    gi.require_version("GdkPixbuf", "2.0")
    from gi.repository import Gdk, GdkPixbuf, GLib

    HAS_GTK = True
except Exception:  # pragma: no cover - headless Windows/CI without PyGObject
    Gdk = None  # type: ignore[assignment]
    GdkPixbuf = None  # type: ignore[assignment]
    GLib = None  # type: ignore[assignment]
    HAS_GTK = False

PNG_SIGNATURE = b"\x89PNG\r\n\x1a\n"

IMAGE_EXTS: frozenset[str] = frozenset(
    {".png", ".jpg", ".jpeg", ".webp", ".gif", ".bmp", ".ico", ".svg", ".tif", ".tiff"}
)
VIDEO_EXTS: frozenset[str] = frozenset(
    {".mp4", ".mkv", ".avi", ".mov", ".webm", ".wmv", ".flv", ".m4v", ".mpg", ".mpeg", ".ts", ".3gp", ".ogv"}
)

MAX_IMAGE_THUMB_BYTES = 128 * 1024 * 1024  # 128 MiB safety guard for single images
NORMAL_BUCKET_MAX_PX = 128
LARGE_BUCKET_MAX_PX = 256
SOFTWARE_TAG = "Aero7 Explorer"


# ---------------------------------------------------------------------------
# Freedesktop Thumbnail Spec: Canonical URI, MD5 Hash, Bucket & PNG tEXt
# ---------------------------------------------------------------------------

def canonical_file_uri(path_or_uri: str | os.PathLike[str]) -> str:
    """
    Convert a local filesystem path (or existing file:// URI) into a canonical
    Freedesktop `file://` URI suitable for MD5 thumbnail hashing.
    Idempotent across POSIX paths, Windows paths, and `file://` URIs.
    """
    raw = os.fspath(path_or_uri)
    if raw.startswith("file://"):
        parsed = urllib.parse.urlsplit(raw)
        decoded = urllib.parse.unquote(parsed.path)
        if decoded.startswith("/"):
            # Preserve Windows drive prefix (/C:/) when running headless tests on Windows
            if len(decoded) >= 3 and decoded[1].isalpha() and decoded[2] == ":":
                drive = decoded[:3]
                rest = posixpath.normpath("/" + decoded[3:].lstrip("/"))
                if rest.startswith("//"):
                    rest = "/" + rest.lstrip("/")
                return "file://" + drive + urllib.parse.quote(rest, safe="/")
            norm = posixpath.normpath(decoded)
            if norm.startswith("//"):
                norm = "/" + norm.lstrip("/")
            return "file://" + urllib.parse.quote(norm, safe="/")
        return raw

    if raw.startswith("/"):
        norm = posixpath.normpath(raw)
        if norm.startswith("//"):
            norm = "/" + norm.lstrip("/")
        return "file://" + urllib.parse.quote(norm, safe="/")

    return Path(raw).resolve().as_uri()


def thumbnail_md5(path_or_uri: str | os.PathLike[str]) -> str:
    """Return lowercase 32-char MD5 hex digest of the canonical file:// URI."""
    uri = canonical_file_uri(path_or_uri)
    return hashlib.md5(uri.encode("utf-8")).hexdigest()


def thumbnail_bucket(max_px: int) -> tuple[str, int]:
    """Map requested pixel dimension to Freedesktop ('normal', 128) or ('large', 256)."""
    if max_px <= NORMAL_BUCKET_MAX_PX:
        return "normal", NORMAL_BUCKET_MAX_PX
    return "large", LARGE_BUCKET_MAX_PX


def default_cache_root() -> Path:
    """Return the XDG Freedesktop thumbnails cache root (~/.cache/thumbnails)."""
    xdg_cache = os.environ.get("XDG_CACHE_HOME", "").strip()
    if xdg_cache:
        return Path(xdg_cache) / "thumbnails"
    return Path.home() / ".cache" / "thumbnails"


def thumbnail_cache_path(
    path_or_uri: str | os.PathLike[str],
    max_px: int,
    cache_root: Path | None = None,
) -> Path:
    """Return full ~/.cache/thumbnails/{normal|large}/<md5>.png path."""
    root = cache_root if cache_root is not None else default_cache_root()
    bucket, _ = thumbnail_bucket(max_px)
    return root / bucket / f"{thumbnail_md5(path_or_uri)}.png"


def is_inside_cache_dir(path: str | os.PathLike[str], cache_root: Path | None = None) -> bool:
    """Prevent recursive thumbnailing of files already inside the thumbnail cache."""
    root = cache_root if cache_root is not None else default_cache_root()
    try:
        src_r = Path(path).resolve()
        root_r = root.resolve()
        return src_r == root_r or root_r in src_r.parents
    except OSError:
        return False


def is_image_file(path: str | os.PathLike[str], content_type: str = "") -> bool:
    ext = Path(os.fspath(path)).suffix.lower()
    return ext in IMAGE_EXTS or content_type.startswith("image/")


def is_video_file(path: str | os.PathLike[str], content_type: str = "") -> bool:
    ext = Path(os.fspath(path)).suffix.lower()
    return ext in VIDEO_EXTS or content_type.startswith("video/")


def classify_media_kind(path: str | os.PathLike[str], content_type: str = "") -> str | None:
    """Return 'image', 'video', or None if not a thumbnailable media type."""
    if is_image_file(path, content_type):
        return "image"
    if is_video_file(path, content_type):
        return "video"
    return None


def read_png_text_chunks(source: bytes | str | os.PathLike[str]) -> dict[str, str]:
    """
    Fast pure-Python reader for PNG `tEXt` chunks (e.g. Thumb::URI, Thumb::MTime).
    Skips pixel IDAT payloads without decompressing so validation takes microseconds.
    """
    meta: dict[str, str] = {}
    if isinstance(source, (bytes, bytearray, memoryview)):
        data = bytes(source)
        if len(data) < 8 or data[:8] != PNG_SIGNATURE:
            return meta
        pos = 8
        total = len(data)
        while pos + 12 <= total:
            length, ctype = struct.unpack_from(">I4s", data, pos)
            pos += 8
            if pos + length + 4 > total:
                break
            if ctype == b"tEXt":
                payload = data[pos : pos + length]
                sep = payload.find(b"\x00")
                if sep > 0:
                    key = payload[:sep].decode("latin-1", errors="ignore")
                    val = payload[sep + 1 :].decode("utf-8", errors="replace")
                    meta[key] = val
            elif ctype == b"IEND":
                break
            pos += length + 4
        return meta

    try:
        with open(source, "rb") as fh:
            if fh.read(8) != PNG_SIGNATURE:
                return meta
            while True:
                hdr = fh.read(8)
                if len(hdr) < 8:
                    break
                length, ctype = struct.unpack(">I4s", hdr)
                if ctype == b"tEXt" and length <= 65536:
                    payload = fh.read(length)
                    if len(payload) < length:
                        break
                    sep = payload.find(b"\x00")
                    if sep > 0:
                        key = payload[:sep].decode("latin-1", errors="ignore")
                        val = payload[sep + 1 :].decode("utf-8", errors="replace")
                        meta[key] = val
                    fh.seek(4, os.SEEK_CUR)  # skip CRC
                elif ctype == b"IEND":
                    break
                else:
                    fh.seek(length + 4, os.SEEK_CUR)
    except OSError:
        return {}
    return meta


def _make_png_chunk(chunk_type: bytes, payload: bytes) -> bytes:
    crc = zlib.crc32(chunk_type + payload) & 0xFFFFFFFF
    return struct.pack(">I", len(payload)) + chunk_type + payload + struct.pack(">I", crc)


def inject_png_text_metadata(png_bytes: bytes, metadata: dict[str, str]) -> bytes:
    """
    Insert or replace PNG `tEXt` metadata chunks right after IHDR.
    Returns original bytes unchanged if input is not a valid PNG.
    """
    if len(png_bytes) < 33 or png_bytes[:8] != PNG_SIGNATURE:
        return png_bytes

    replace_keys = set(metadata.keys())
    out = bytearray(PNG_SIGNATURE)
    pos = 8
    total = len(png_bytes)
    injected = False

    while pos + 12 <= total:
        length, ctype = struct.unpack_from(">I4s", png_bytes, pos)
        chunk_end = pos + 8 + length + 4
        if chunk_end > total:
            return png_bytes
        raw_chunk = png_bytes[pos:chunk_end]
        pos = chunk_end

        if ctype == b"tEXt":
            payload = raw_chunk[8:-4]
            sep = payload.find(b"\x00")
            if sep > 0:
                existing_key = payload[:sep].decode("latin-1", errors="ignore")
                if existing_key in replace_keys:
                    continue

        out.extend(raw_chunk)
        if ctype == b"IHDR" and not injected:
            for k, v in metadata.items():
                key_b = k.encode("latin-1", errors="ignore")
                val_b = str(v).encode("utf-8", errors="replace")
                out.extend(_make_png_chunk(b"tEXt", key_b + b"\x00" + val_b))
            injected = True
        if ctype == b"IEND":
            break

    return bytes(out)


def is_disk_thumbnail_valid(
    cache_path: Path,
    expected_uri: str,
    expected_mtime: float,
) -> bool:
    """
    Verify that a cached Freedesktop PNG thumbnail exists, is a valid PNG,
    and matches the source file's mtime (and URI when embedded).
    """
    try:
        st = cache_path.stat()
    except OSError:
        return False
    if st.st_size < 33:
        return False

    try:
        with open(cache_path, "rb") as fh:
            if fh.read(8) != PNG_SIGNATURE:
                return False
    except OSError:
        return False

    meta = read_png_text_chunks(cache_path)
    expected_sec = int(expected_mtime)

    if "Thumb::URI" in meta and meta["Thumb::URI"] != expected_uri:
        return False
    if "Thumb::MTime" in meta:
        try:
            return int(float(meta["Thumb::MTime"])) == expected_sec
        except ValueError:
            return False

    # Fallback for externally written thumbnails lacking Thumb::MTime tEXt
    return int(st.st_mtime) >= expected_sec


# ---------------------------------------------------------------------------
# Level 1: Thread-Safe In-Memory LRU Cache
# ---------------------------------------------------------------------------

class MemoryThumbnailLRU:
    """Bounded thread-safe LRU cache keyed by (uri, mtime_sec, target_px)."""

    def __init__(self, max_entries: int = 256) -> None:
        self._max_entries = max(16, int(max_entries))
        self._lock = threading.RLock()
        self._items: OrderedDict[tuple[str, int, int], Any] = OrderedDict()
        self._failed: OrderedDict[tuple[str, int, str], bool] = OrderedDict()

    def get(self, uri: str, mtime: float, target_px: int) -> Any | None:
        key = (uri, int(mtime), int(target_px))
        with self._lock:
            val = self._items.get(key)
            if val is not None:
                self._items.move_to_end(key)
            return val

    def put(self, uri: str, mtime: float, target_px: int, value: Any) -> None:
        key = (uri, int(mtime), int(target_px))
        with self._lock:
            self._items[key] = value
            self._items.move_to_end(key)
            while len(self._items) > self._max_entries:
                self._items.popitem(last=False)

    def mark_failed(self, uri: str, mtime: float, bucket: str) -> None:
        key = (uri, int(mtime), bucket)
        with self._lock:
            self._failed[key] = True
            self._failed.move_to_end(key)
            while len(self._failed) > self._max_entries:
                self._failed.popitem(last=False)

    def is_failed(self, uri: str, mtime: float, bucket: str) -> bool:
        key = (uri, int(mtime), bucket)
        with self._lock:
            return key in self._failed

    def invalidate_uri(self, uri: str) -> None:
        with self._lock:
            for k in [k for k in self._items if k[0] == uri]:
                self._items.pop(k, None)
            for k in [k for k in self._failed if k[0] == uri]:
                self._failed.pop(k, None)

    def clear(self) -> None:
        with self._lock:
            self._items.clear()
            self._failed.clear()

    def __len__(self) -> int:
        with self._lock:
            return len(self._items)


# ---------------------------------------------------------------------------
# Level 2: Freedesktop Disk Cache & Video Frame Extractor Detection
# ---------------------------------------------------------------------------

class DiskThumbnailCache:
    """Manages ~/.cache/thumbnails/{normal,large}/<md5>.png with atomic writes."""

    def __init__(self, cache_root: Path | None = None) -> None:
        self.root = cache_root if cache_root is not None else default_cache_root()

    def path_for(self, uri: str, max_px: int) -> Path:
        return thumbnail_cache_path(uri, max_px, self.root)

    def lookup(self, uri: str, mtime: float, max_px: int) -> Path | None:
        cpath = self.path_for(uri, max_px)
        if is_disk_thumbnail_valid(cpath, uri, mtime):
            return cpath
        return None

    def store_png_bytes(
        self,
        uri: str,
        mtime: float,
        max_px: int,
        png_bytes: bytes,
        file_size: int | None = None,
    ) -> Path | None:
        if len(png_bytes) < 33 or png_bytes[:8] != PNG_SIGNATURE:
            return None
        meta = {
            "Thumb::URI": uri,
            "Thumb::MTime": str(int(mtime)),
            "Software": SOFTWARE_TAG,
        }
        if file_size is not None and file_size >= 0:
            meta["Thumb::Size"] = str(int(file_size))
        stamped = inject_png_text_metadata(png_bytes, meta)

        dest = self.path_for(uri, max_px)
        try:
            dest.parent.mkdir(parents=True, exist_ok=True)
            if os.name == "posix":
                try:
                    os.chmod(self.root, 0o700)
                    os.chmod(dest.parent, 0o700)
                except OSError:
                    pass
            fd, tmp_name = tempfile.mkstemp(prefix=".aero7-thumb-", suffix=".png", dir=str(dest.parent))
            tmp_path = Path(tmp_name)
            try:
                with os.fdopen(fd, "wb") as fh:
                    fh.write(stamped)
                if os.name == "posix":
                    try:
                        os.chmod(tmp_path, 0o600)
                    except OSError:
                        pass
                os.replace(tmp_path, dest)
                return dest
            except Exception:
                try:
                    tmp_path.unlink(missing_ok=True)
                except OSError:
                    pass
                return None
        except OSError:
            return None


@dataclass(frozen=True)
class VideoToolInfo:
    tool: str | None  # "ffmpegthumbnailer", "ffmpeg", or None
    executable: str | None


def detect_video_thumbnailer() -> VideoToolInfo:
    """Detect available system video thumbnail generator (ffmpegthumbnailer > ffmpeg)."""
    ft = shutil.which("ffmpegthumbnailer")
    if ft:
        return VideoToolInfo("ffmpegthumbnailer", ft)
    ff = shutil.which("ffmpeg")
    if ff:
        return VideoToolInfo("ffmpeg", ff)
    return VideoToolInfo(None, None)


def build_video_thumbnail_cmd(
    tool_info: VideoToolInfo,
    src_path: str,
    out_png: str,
    bucket_px: int,
    seek_seconds: int = 2,
) -> list[str] | None:
    """Construct safe argv list for video frame extraction without shell invocation."""
    if tool_info.tool == "ffmpegthumbnailer" and tool_info.executable:
        return [
            tool_info.executable,
            "-i",
            src_path,
            "-o",
            out_png,
            "-s",
            str(bucket_px),
            "-t",
            "10%",
        ]
    if tool_info.tool == "ffmpeg" and tool_info.executable:
        vf = f"scale={bucket_px}:{bucket_px}:force_original_aspect_ratio=decrease"
        cmd = [
            tool_info.executable,
            "-nostdin",
            "-loglevel",
            "error",
        ]
        if seek_seconds > 0:
            cmd += ["-ss", str(seek_seconds)]
        cmd += [
            "-i",
            src_path,
            "-an",
            "-sn",
            "-frames:v",
            "1",
            "-vf",
            vf,
            "-y",
            out_png,
        ]
        return cmd
    return None


def extract_video_frame_png(
    src_path: str,
    bucket_px: int,
    tool_info: VideoToolInfo | None = None,
    timeout: float = 12.0,
) -> bytes | None:
    """
    Extract a single PNG frame from a video file using ffmpegthumbnailer or ffmpeg.
    Returns raw PNG bytes on success, or None if unavailable / failed.
    """
    info = tool_info if tool_info is not None else detect_video_thumbnailer()
    if info.tool is None or not info.executable:
        return None

    tmp_dir = tempfile.mkdtemp(prefix="aero7-vthumb-")
    out_png = os.path.join(tmp_dir, "frame.png")
    try:
        attempts = [2, 0] if info.tool == "ffmpeg" else [0]
        for seek_sec in attempts:
            cmd = build_video_thumbnail_cmd(info, src_path, out_png, bucket_px, seek_seconds=seek_sec)
            if not cmd:
                return None
            try:
                proc = subprocess.run(
                    cmd,
                    stdout=subprocess.DEVNULL,
                    stderr=subprocess.DEVNULL,
                    timeout=timeout,
                    check=False,
                )
            except (OSError, subprocess.SubprocessError):
                return None
            if proc.returncode == 0 and os.path.isfile(out_png) and os.path.getsize(out_png) >= 33:
                data = Path(out_png).read_bytes()
                if data[:8] == PNG_SIGNATURE:
                    return data
        return None
    finally:
        shutil.rmtree(tmp_dir, ignore_errors=True)


# ---------------------------------------------------------------------------
# Controlled Background ThreadPoolExecutor & GTK4 Async Coordinator
# ---------------------------------------------------------------------------

def _pixbuf_to_png_bytes(pixbuf: Any) -> bytes | None:
    """Serialize a GdkPixbuf.Pixbuf to PNG bytes using GdkPixbuf's built-in codec."""
    if not HAS_GTK or pixbuf is None:
        return None
    try:
        ok, buf = pixbuf.save_to_bufferv("png", [], [])
        if ok and buf:
            return bytes(buf)
    except Exception:
        pass
    return None


def _scale_pixbuf_fit(pixbuf: Any, max_px: int) -> Any:
    """Downscale a GdkPixbuf proportionally to fit within max_px x max_px."""
    if not HAS_GTK or pixbuf is None:
        return None
    w = pixbuf.get_width()
    h = pixbuf.get_height()
    if w <= 0 or h <= 0:
        return None
    if w <= max_px and h <= max_px:
        return pixbuf
    scale = min(max_px / float(w), max_px / float(h))
    nw = max(1, int(round(w * scale)))
    nh = max(1, int(round(h * scale)))
    return pixbuf.scale_simple(nw, nh, GdkPixbuf.InterpType.BILINEAR)


class AsyncThumbnailer:
    """
    Background thumbnail scheduler combining:
      - Per-scope generation counters (e.g. 'grid', 'preview', 'details') for
        instant cancellation of stale directory/selection tasks
      - Bounded ThreadPoolExecutor
      - MemoryThumbnailLRU (L1) + DiskThumbnailCache (L2)
      - Main-thread delivery via GLib.idle_add
    """

    def __init__(
        self,
        *,
        max_workers: int | None = None,
        memory_limit: int = 256,
        cache_root: Path | None = None,
        video_tool: VideoToolInfo | None = None,
    ) -> None:
        cpu = os.cpu_count() or 2
        workers = max_workers if max_workers is not None else min(4, max(2, cpu // 2))
        self.memory = MemoryThumbnailLRU(max_entries=memory_limit)
        self.disk = DiskThumbnailCache(cache_root=cache_root)
        self.video_tool = video_tool if video_tool is not None else detect_video_thumbnailer()

        self._lock = threading.RLock()
        self._generations: dict[str, int] = {}
        self._scope_futures: dict[str, list[concurrent.futures.Future]] = {}
        self._shutdown = False
        self._executor = concurrent.futures.ThreadPoolExecutor(
            max_workers=max(1, int(workers)),
            thread_name_prefix="aero7-thumb",
        )

    @property
    def has_video_support(self) -> bool:
        return self.video_tool.tool is not None

    def current_generation(self, scope: str = "grid") -> int:
        with self._lock:
            return self._generations.get(scope, 0)

    def begin_generation(self, scope: str = "grid") -> int:
        """
        Advance generation epoch for `scope` and cancel all queued (unstarted)
        futures belonging to previous epochs of that scope.
        """
        with self._lock:
            gen = self._generations.get(scope, 0) + 1
            self._generations[scope] = gen
            old_futures = self._scope_futures.pop(scope, [])
            self._scope_futures[scope] = []
        for fut in old_futures:
            fut.cancel()
        return gen

    def is_generation_current(self, scope: str, generation: int) -> bool:
        with self._lock:
            return (not self._shutdown) and self._generations.get(scope, 0) == generation

    def lookup_memory(self, path_or_uri: str | os.PathLike[str], mtime: float, target_px: int) -> Any | None:
        """Fast synchronous L1 memory LRU check (zero disk I/O)."""
        uri = canonical_file_uri(path_or_uri)
        return self.memory.get(uri, mtime, target_px)

    def invalidate_path(self, path_or_uri: str | os.PathLike[str]) -> None:
        uri = canonical_file_uri(path_or_uri)
        self.memory.invalidate_uri(uri)

    def _produce_pixbuf_sync(
        self,
        src_path: str,
        uri: str,
        mtime: float,
        file_size: int,
        target_px: int,
        media_kind: str,
        scope: str,
        generation: int,
    ) -> Any | None:
        """Worker-thread pipeline: disk cache check -> decode/extract -> disk store -> scale."""
        if not self.is_generation_current(scope, generation):
            return None
        if not HAS_GTK:
            return None
        if is_inside_cache_dir(src_path, self.disk.root):
            return None

        bucket, bucket_px = thumbnail_bucket(target_px)
        if self.memory.is_failed(uri, mtime, bucket):
            return None

        # 1. Level-2 Freedesktop disk cache hit?
        cached_png = self.disk.lookup(uri, mtime, target_px)
        if cached_png is not None:
            try:
                pb = GdkPixbuf.Pixbuf.new_from_file_at_scale(
                    str(cached_png), target_px, target_px, True
                )
                if pb is not None:
                    return pb
            except Exception:
                pass

        if not self.is_generation_current(scope, generation):
            return None

        # 2. Cache miss -> generate thumbnail at Freedesktop bucket size
        if media_kind == "image":
            if file_size > MAX_IMAGE_THUMB_BYTES:
                self.memory.mark_failed(uri, mtime, bucket)
                return None
            try:
                pb_bucket = GdkPixbuf.Pixbuf.new_from_file_at_scale(
                    src_path, bucket_px, bucket_px, True
                )
                if pb_bucket is None:
                    self.memory.mark_failed(uri, mtime, bucket)
                    return None
                try:
                    oriented = pb_bucket.apply_embedded_orientation()
                    if oriented is not None:
                        pb_bucket = oriented
                except Exception:
                    pass
            except Exception:
                self.memory.mark_failed(uri, mtime, bucket)
                return None

            if not self.is_generation_current(scope, generation):
                return None

            png_bytes = _pixbuf_to_png_bytes(pb_bucket)
            if png_bytes:
                self.disk.store_png_bytes(uri, mtime, target_px, png_bytes, file_size=file_size)

            return _scale_pixbuf_fit(pb_bucket, target_px)

        if media_kind == "video":
            png_bytes = extract_video_frame_png(src_path, bucket_px, tool_info=self.video_tool)
            if not png_bytes:
                self.memory.mark_failed(uri, mtime, bucket)
                return None

            saved = self.disk.store_png_bytes(uri, mtime, target_px, png_bytes, file_size=file_size)
            if not self.is_generation_current(scope, generation):
                return None

            try:
                if saved is not None:
                    pb = GdkPixbuf.Pixbuf.new_from_file_at_scale(str(saved), target_px, target_px, True)
                    if pb is not None:
                        return pb
                loader = GdkPixbuf.PixbufLoader.new_with_type("png")
                loader.write(png_bytes)
                loader.close()
                pb = loader.get_pixbuf()
                return _scale_pixbuf_fit(pb, target_px)
            except Exception:
                self.memory.mark_failed(uri, mtime, bucket)
                return None

        return None

    def request_async(
        self,
        src_path: str,
        mtime: float,
        target_px: int,
        on_ready: Callable[[Any | None], None],
        *,
        file_size: int = 0,
        content_type: str = "",
        scope: str = "grid",
        generation: int | None = None,
    ) -> bool:
        """
        Schedule asynchronous thumbnail loading for `src_path`.
        Returns True if scheduled (or delivered immediately from L1 memory),
        False if the file is not thumbnailable or executor is shut down.
        `on_ready(texture_or_none)` is always invoked on the GTK main thread.
        """
        media_kind = classify_media_kind(src_path, content_type)
        if media_kind is None:
            return False

        uri = canonical_file_uri(src_path)
        bucket, _ = thumbnail_bucket(target_px)

        # Fast path: L1 memory hit
        cached_tex = self.memory.get(uri, mtime, target_px)
        if cached_tex is not None:
            on_ready(cached_tex)
            return True

        if self.memory.is_failed(uri, mtime, bucket):
            return False

        with self._lock:
            if self._shutdown:
                return False
            gen = self._generations.get(scope, 0) if generation is None else generation
            if gen != self._generations.get(scope, 0):
                return False

            def _worker() -> None:
                if not self.is_generation_current(scope, gen):
                    return
                pixbuf = self._produce_pixbuf_sync(
                    src_path,
                    uri,
                    mtime,
                    file_size,
                    target_px,
                    media_kind,
                    scope,
                    gen,
                )
                if not self.is_generation_current(scope, gen):
                    return

                def _deliver() -> bool:
                    if not self.is_generation_current(scope, gen):
                        return False
                    tex = None
                    if pixbuf is not None and HAS_GTK:
                        try:
                            tex = Gdk.Texture.new_for_pixbuf(pixbuf)
                            self.memory.put(uri, mtime, target_px, tex)
                        except Exception:
                            tex = None
                    try:
                        on_ready(tex)
                    except Exception:
                        pass
                    return False

                if HAS_GTK and GLib is not None:
                    GLib.idle_add(_deliver)
                else:
                    _deliver()

            fut = self._executor.submit(_worker)
            bucket_futs = self._scope_futures.setdefault(scope, [])
            if len(bucket_futs) > 64:
                bucket_futs[:] = [f for f in bucket_futs if not f.done()]
            bucket_futs.append(fut)
            return True

    def shutdown(self) -> None:
        """Cancel all pending thumbnail work and release worker threads."""
        with self._lock:
            self._shutdown = True
            for scope in list(self._generations.keys()):
                self._generations[scope] += 1
            all_futs = [f for futs in self._scope_futures.values() for f in futs]
            self._scope_futures.clear()
        for fut in all_futs:
            fut.cancel()
        try:
            self._executor.shutdown(wait=False, cancel_futures=True)
        except TypeError:  # pragma: no cover - Python <3.9 fallback
            self._executor.shutdown(wait=False)
