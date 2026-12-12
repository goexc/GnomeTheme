"""Async FFmpeg seekbar thumbnail preview worker & Alt+N Storyboard contact sheet generator."""

from __future__ import annotations

import os
import shutil
import subprocess
import threading
from collections import OrderedDict
from pathlib import Path
from typing import Optional

from ..core.media_types import format_filesize, format_timecode


def has_ffmpeg() -> bool:
    return shutil.which("ffmpeg") is not None


class ThumbnailPreviewWorker:
    """Debounced single-worker FFmpeg frame extractor with LRU cache for seekbar hover preview."""

    def __init__(self, on_ready_callback, max_cache: int = 96, width: int = 192) -> None:
        self._on_ready = on_ready_callback
        self._max_cache = max_cache
        self._thumb_w = width
        self._cache: OrderedDict[tuple[str, int], bytes] = OrderedDict()
        self._lock = threading.Lock()
        self._cond = threading.Condition(self._lock)
        self._pending: Optional[tuple[str, float]] = None
        self._stop = False
        self._ffmpeg = shutil.which("ffmpeg")
        self._thread = threading.Thread(target=self._run, name="pot-thumb-worker", daemon=True)
        self._thread.start()

    @property
    def available(self) -> bool:
        return self._ffmpeg is not None

    def clear_cache(self) -> None:
        with self._lock:
            self._cache.clear()
            self._pending = None

    def request(self, media_path: str, timestamp: float) -> Optional[bytes]:
        """Return cached JPEG bytes immediately if present, else enqueue async extraction."""
        if not self._ffmpeg or not media_path or "://" in media_path or not os.path.isfile(media_path):
            return None
        bucket = int(round(max(0.0, timestamp) / 2.0) * 2)
        key = (media_path, bucket)
        with self._lock:
            if key in self._cache:
                self._cache.move_to_end(key)
                return self._cache[key]
            self._pending = (media_path, float(bucket))
            self._cond.notify()
        return None

    def _run(self) -> None:
        while True:
            with self._lock:
                while self._pending is None and not self._stop:
                    self._cond.wait(timeout=0.5)
                if self._stop:
                    return
                req = self._pending
                self._pending = None

            if req is None or not self._ffmpeg:
                continue
            media_path, sec = req
            bucket = int(sec)
            key = (media_path, bucket)

            try:
                proc = subprocess.run(
                    [
                        self._ffmpeg,
                        "-hide_banner",
                        "-loglevel",
                        "error",
                        "-ss",
                        f"{sec:.2f}",
                        "-i",
                        media_path,
                        "-frames:v",
                        "1",
                        "-vf",
                        f"scale={self._thumb_w}:-2",
                        "-q:v",
                        "6",
                        "-f",
                        "image2pipe",
                        "-vcodec",
                        "mjpeg",
                        "pipe:1",
                    ],
                    stdout=subprocess.PIPE,
                    stderr=subprocess.DEVNULL,
                    timeout=3.0,
                    check=False,
                )
                data = proc.stdout
            except Exception:
                data = b""

            if data and len(data) > 128:
                with self._lock:
                    self._cache[key] = data
                    self._cache.move_to_end(key)
                    while len(self._cache) > self._max_cache:
                        self._cache.popitem(last=False)
                try:
                    self._on_ready(media_path, float(bucket), data)
                except Exception:
                    pass

    def shutdown(self) -> None:
        with self._lock:
            self._stop = True
            self._cond.notify_all()


def generate_storyboard(
    media_path: str,
    duration: float,
    out_path: str,
    cols: int = 4,
    rows: int = 4,
    tile_width: int = 320,
) -> bool:
    """Create a PotPlayer-style labeled 4x4 thumbnail contact sheet (Alt+N) using ffmpeg + Qt QPainter."""
    ffmpeg = shutil.which("ffmpeg")
    if not ffmpeg or not os.path.isfile(media_path) or duration <= 1.0:
        return False

    from PySide6.QtCore import QRect, Qt
    from PySide6.QtGui import QColor, QFont, QImage, QPainter

    total = cols * rows
    step = duration / (total + 1)
    frames: list[tuple[float, QImage]] = []

    for i in range(1, total + 1):
        ts = step * i
        try:
            proc = subprocess.run(
                [
                    ffmpeg,
                    "-hide_banner",
                    "-loglevel",
                    "error",
                    "-ss",
                    f"{ts:.2f}",
                    "-i",
                    media_path,
                    "-frames:v",
                    "1",
                    "-vf",
                    f"scale={tile_width}:-2",
                    "-f",
                    "image2pipe",
                    "-vcodec",
                    "mjpeg",
                    "pipe:1",
                ],
                stdout=subprocess.PIPE,
                stderr=subprocess.DEVNULL,
                timeout=4.0,
                check=False,
            )
            if proc.stdout:
                img = QImage.fromData(proc.stdout)
                if not img.isNull():
                    frames.append((ts, img))
        except Exception:
            continue

    if not frames:
        return False

    tw = frames[0][1].width()
    th = frames[0][1].height()
    gap = 8
    header_h = 62
    canvas_w = gap + cols * (tw + gap)
    canvas_h = header_h + gap + rows * (th + gap)

    sheet = QImage(canvas_w, canvas_h, QImage.Format.Format_RGB32)
    sheet.fill(QColor(22, 24, 28))

    p = QPainter(sheet)
    p.setRenderHint(QPainter.RenderHint.Antialiasing, True)
    p.setRenderHint(QPainter.RenderHint.TextAntialiasing, True)

    # Header bar
    p.fillRect(0, 0, canvas_w, header_h, QColor(30, 33, 39))
    p.setPen(QColor(240, 185, 11))
    title_font = QFont("Sans", 12, QFont.Weight.Bold)
    p.setFont(title_font)
    fname = Path(media_path).name
    p.drawText(14, 26, f"PotPlayer Storyboard  —  {fname}")

    p.setPen(QColor(185, 192, 204))
    meta_font = QFont("Sans", 9)
    p.setFont(meta_font)
    fsize = format_filesize(os.path.getsize(media_path))
    p.drawText(14, 48, f"Duration: {format_timecode(duration)}   |   File Size: {fsize}   |   Grid: {cols}×{rows}")

    ts_font = QFont("Monospace", 9, QFont.Weight.Bold)
    p.setFont(ts_font)

    for idx, (ts, img) in enumerate(frames[:total]):
        r, c = divmod(idx, cols)
        x = gap + c * (tw + gap)
        y = header_h + gap + r * (th + gap)
        p.drawImage(x, y, img)
        p.setPen(QColor(55, 60, 68))
        p.drawRect(x, y, tw - 1, th - 1)

        label = format_timecode(ts)
        badge_rect = QRect(x + tw - 70, y + th - 22, 64, 18)
        p.fillRect(badge_rect, QColor(0, 0, 0, 185))
        p.setPen(QColor(255, 255, 255))
        p.drawText(badge_rect, Qt.AlignmentFlag.AlignCenter, label)

    p.end()
    Path(out_path).parent.mkdir(parents=True, exist_ok=True)
    return sheet.save(out_path)


_COVER_FILENAMES: tuple[str, ...] = (
    "cover.jpg",
    "cover.jpeg",
    "cover.png",
    "folder.jpg",
    "folder.jpeg",
    "folder.png",
    "front.jpg",
    "front.jpeg",
    "front.png",
    "album.jpg",
    "album.png",
)


def extract_cover_art_bytes(media_path: str) -> bytes:
    """Extract embedded cover artwork via ffmpeg or locate sibling cover/folder image bytes."""
    if not media_path or "://" in media_path or not os.path.isfile(media_path):
        return b""

    ffmpeg = shutil.which("ffmpeg")
    if ffmpeg:
        try:
            proc = subprocess.run(
                [
                    ffmpeg,
                    "-nostdin",
                    "-hide_banner",
                    "-loglevel",
                    "error",
                    "-i",
                    media_path,
                    "-an",
                    "-map",
                    "0:v:0",
                    "-frames:v",
                    "1",
                    "-vf",
                    "scale='min(480,iw)':-2",
                    "-f",
                    "image2pipe",
                    "-vcodec",
                    "png",
                    "pipe:1",
                ],
                stdout=subprocess.PIPE,
                stderr=subprocess.DEVNULL,
                timeout=2.5,
                check=False,
            )
            if proc.stdout and len(proc.stdout) > 128:
                return proc.stdout
        except Exception:
            pass

    # Fallback: check common sibling album artwork filenames inside the same folder
    parent = Path(media_path).parent
    try:
        entries = {p.name.lower(): p for p in parent.iterdir() if p.is_file()}
        for name in _COVER_FILENAMES:
            hit = entries.get(name)
            if hit is not None and hit.stat().st_size <= 16 * 1024 * 1024:
                return hit.read_bytes()
    except OSError:
        pass
    return b""
