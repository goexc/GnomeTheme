"""Secondary QtMultimedia fallback & Dummy backend when neither libmpv nor GStreamer GI is present."""

from __future__ import annotations

import math
import os
from pathlib import Path
from typing import Any, Optional

from PySide6.QtCore import QRectF, Qt, QUrl
from PySide6.QtGui import QColor, QImage, QPainter
from PySide6.QtWidgets import QWidget

from ..core.constants import MAX_SPEED, MIN_SPEED
from ..core.media_types import (
    AudioState,
    ChapterInfo,
    MediaStats,
    SubtitleState,
    TrackInfo,
    VideoAdjustments,
)
from .base import BackendProbeResult, MediaBackend


def probe_qt_multimedia() -> BackendProbeResult:
    try:
        from PySide6.QtMultimedia import QMediaPlayer  # noqa: F401

        return BackendProbeResult(
            name="QtMultimedia",
            available=True,
            version="PySide6.QtMultimedia",
            detail="Built-in Qt6 fallback",
        )
    except Exception as exc:
        return BackendProbeResult(name="QtMultimedia", available=False, detail=str(exc))


def _build_brightness_contrast_gamma_lut(brightness: int, contrast: int, gamma: int) -> bytes:
    """Build a 256-byte channel LUT for brightness (-100..100), contrast (-100..100), and gamma (-100..100)."""
    b_shift = max(-100, min(100, int(brightness))) * 1.28
    c_factor = max(0.0, 1.0 + max(-100, min(100, int(contrast))) / 100.0)
    g_exp = 2.0 ** (-max(-100, min(100, int(gamma))) / 100.0)
    table = bytearray(256)
    for i in range(256):
        v = ((i - 128.0) * c_factor) + 128.0 + b_shift
        v = max(0.0, min(255.0, v))
        if abs(g_exp - 1.0) > 1e-4:
            v = ((v / 255.0) ** g_exp) * 255.0
        table[i] = max(0, min(255, int(round(v))))
    return bytes(table)


def _build_saturation_hue_matrix(saturation: int, hue: int) -> tuple[tuple[float, float, float], ...]:
    """Compute a 3x3 RGB color matrix combining saturation (-100..100) and hue (-100..100 -> -180..+180 deg)."""
    sat = max(0.0, 1.0 + max(-100, min(100, int(saturation))) / 100.0)
    rw, gw, bw = 0.299, 0.587, 0.114
    s_mat = (
        ((1.0 - sat) * rw + sat, (1.0 - sat) * gw, (1.0 - sat) * bw),
        ((1.0 - sat) * rw, (1.0 - sat) * gw + sat, (1.0 - sat) * bw),
        ((1.0 - sat) * rw, (1.0 - sat) * gw, (1.0 - sat) * bw + sat),
    )
    angle = math.radians(max(-100, min(100, int(hue))) * 1.8)
    if abs(angle) < 1e-6:
        return s_mat

    cos_a = math.cos(angle)
    sin_a = math.sin(angle)
    k = 1.0 / 3.0
    sqrt_k = math.sqrt(k)
    h_mat = (
        (
            cos_a + (1.0 - cos_a) * k,
            k * (1.0 - cos_a) - sqrt_k * sin_a,
            k * (1.0 - cos_a) + sqrt_k * sin_a,
        ),
        (
            k * (1.0 - cos_a) + sqrt_k * sin_a,
            cos_a + k * (1.0 - cos_a),
            k * (1.0 - cos_a) - sqrt_k * sin_a,
        ),
        (
            k * (1.0 - cos_a) - sqrt_k * sin_a,
            k * (1.0 - cos_a) + sqrt_k * sin_a,
            cos_a + k * (1.0 - cos_a),
        ),
    )
    out = []
    for r in range(3):
        row = tuple(
            h_mat[r][0] * s_mat[0][c] + h_mat[r][1] * s_mat[1][c] + h_mat[r][2] * s_mat[2][c]
            for c in range(3)
        )
        out.append(row)
    return tuple(out)


def apply_video_color_adjustments(img: QImage, adj: VideoAdjustments) -> QImage:
    """Apply brightness, contrast, gamma, saturation, and hue cleanly to a QImage."""
    if img.isNull():
        return img
    has_bcg = bool(adj.brightness or adj.contrast or adj.gamma)
    has_sh = bool(adj.saturation or adj.hue)
    if not has_bcg and not has_sh:
        return img

    try:
        rgb_img = img.convertToFormat(QImage.Format.Format_RGB888)
        w, h = rgb_img.width(), rgb_img.height()
        bpl = rgb_img.bytesPerLine()
        ptr = rgb_img.constBits()
        raw = bytes(ptr[: bpl * h])
    except Exception:
        return img

    if has_bcg:
        lut = _build_brightness_contrast_gamma_lut(adj.brightness, adj.contrast, adj.gamma)
        raw = raw.translate(lut)

    if has_sh:
        mat = _build_saturation_hue_matrix(adj.saturation, adj.hue)
        m00, m01, m02 = mat[0]
        m10, m11, m12 = mat[1]
        m20, m21, m22 = mat[2]
        # Exact per-pixel matrix transform for moderate frames; skip heavy pure-Python loops on huge 4K frames
        if w * h <= 307200:
            buf = bytearray(raw)
            row_bytes = w * 3
            for y in range(h):
                base = y * bpl
                end = base + row_bytes
                for idx in range(base, end, 3):
                    r, g, b = buf[idx], buf[idx + 1], buf[idx + 2]
                    nr = int(m00 * r + m01 * g + m02 * b)
                    ng = int(m10 * r + m11 * g + m12 * b)
                    nb = int(m20 * r + m21 * g + m22 * b)
                    buf[idx] = 0 if nr < 0 else (255 if nr > 255 else nr)
                    buf[idx + 1] = 0 if ng < 0 else (255 if ng > 255 else ng)
                    buf[idx + 2] = 0 if nb < 0 else (255 if nb > 255 else nb)
            raw = bytes(buf)

    try:
        return QImage(raw, w, h, bpl, QImage.Format.Format_RGB888).copy()
    except Exception:
        return img


def _meta_str(meta: Any, key_name: str, key_enum: Any = None) -> str:
    """Safely extract a string attribute from QMediaMetaData or a dict/mock track entry."""
    if meta is None:
        return ""
    if isinstance(meta, dict):
        val = meta.get(key_name) or meta.get(key_name.lower())
        return "" if val is None else str(val)
    if key_enum is not None:
        try:
            if hasattr(meta, "stringValue"):
                s = meta.stringValue(key_enum)
                if s:
                    return str(s)
        except Exception:
            pass
        try:
            if hasattr(meta, "value"):
                v = meta.value(key_enum)
                if v is not None:
                    return str(v)
        except Exception:
            pass
    val = getattr(meta, key_name, None)
    return "" if val is None else str(val)


def _meta_resolution(meta: Any, res_enum: Any = None) -> tuple[int, int]:
    """Safely extract (width, height) from QMediaMetaData Resolution or a dict/mock."""
    val = None
    if isinstance(meta, dict):
        val = meta.get("Resolution") or meta.get("resolution")
        if val is None and "width" in meta and "height" in meta:
            return int(meta["width"]), int(meta["height"])
    elif res_enum is not None and hasattr(meta, "value"):
        try:
            val = meta.value(res_enum)
        except Exception:
            val = None
    if val is None:
        return (0, 0)
    if isinstance(val, (tuple, list)) and len(val) >= 2:
        return int(val[0]), int(val[1])
    if hasattr(val, "width") and hasattr(val, "height"):
        try:
            return int(val.width()), int(val.height())
        except Exception:
            return (0, 0)
    return (0, 0)


class _SinkSurface(QWidget):
    def __init__(self, parent=None) -> None:
        super().__init__(parent)
        self._img: Optional[QImage] = None
        self._adj = VideoAdjustments()
        self._cached_rendered: Optional[QImage] = None
        self._cached_color_key: Optional[tuple[int, int, int, int, int]] = None
        self.setAttribute(Qt.WidgetAttribute.WA_OpaquePaintEvent, True)

    def set_image(self, img: Optional[QImage]) -> None:
        self._img = img
        self._cached_rendered = None
        self._cached_color_key = None
        self.update()

    def set_adjustments(self, adj: VideoAdjustments) -> None:
        self._adj = adj
        self._cached_rendered = None
        self._cached_color_key = None
        self.update()

    def _rendered_image(self) -> Optional[QImage]:
        if self._img is None or self._img.isNull():
            return None
        key = (
            self._adj.brightness,
            self._adj.contrast,
            self._adj.saturation,
            self._adj.hue,
            self._adj.gamma,
        )
        if key == (0, 0, 0, 0, 0):
            return self._img
        if self._cached_rendered is None or self._cached_color_key != key:
            self._cached_rendered = apply_video_color_adjustments(self._img, self._adj)
            self._cached_color_key = key
        return self._cached_rendered

    def current_image(self) -> Optional[QImage]:
        img = self._rendered_image()
        return img.copy() if img is not None else None

    def paintEvent(self, event) -> None:
        p = QPainter(self)
        p.fillRect(self.rect(), QColor(0, 0, 0))
        frame = self._rendered_image()
        if frame is not None and not frame.isNull():
            p.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform, True)
            fw, fh = float(frame.width()), float(frame.height())
            ww, wh = float(self.width()), float(self.height())
            if fw > 0 and fh > 0 and ww > 0 and wh > 0:
                adj = self._adj
                target_aspect = fw / fh
                if adj.aspect_ratio == "fill":
                    target_aspect = ww / wh
                elif ":" in adj.aspect_ratio:
                    try:
                        num, den = adj.aspect_ratio.split(":", 1)
                        target_aspect = float(num) / float(den)
                    except ValueError:
                        pass

                rot = adj.rotate % 360
                if rot in (90, 270):
                    target_aspect = 1.0 / target_aspect

                if ww / wh > target_aspect:
                    dh = wh
                    dw = dh * target_aspect
                else:
                    dw = ww
                    dh = dw / target_aspect

                zoom_factor = 2.0 ** adj.zoom
                dw *= zoom_factor * adj.scale_x
                dh *= zoom_factor * adj.scale_y
                cx = ww * 0.5 + adj.pan_x * ww * 0.5
                cy = wh * 0.5 + adj.pan_y * wh * 0.5

                p.save()
                p.translate(cx, cy)
                if rot:
                    p.rotate(rot)
                sx = -1.0 if adj.hflip else 1.0
                sy = -1.0 if adj.vflip else 1.0
                if sx != 1.0 or sy != 1.0:
                    p.scale(sx, sy)
                if rot in (90, 270):
                    rect = QRectF(-dh * 0.5, -dw * 0.5, dh, dw)
                else:
                    rect = QRectF(-dw * 0.5, -dh * 0.5, dw, dh)
                p.drawImage(rect, frame)
                p.restore()
        p.end()


class QtMultimediaBackend(MediaBackend):
    """Last-resort playback backend using PySide6.QtMultimedia."""

    backend_id = "qt"
    display_name = "QtMultimedia (Fallback)"

    def __init__(self, parent=None, hwdec: str = "auto-safe", volume_max: int = 200) -> None:
        super().__init__()
        self.init_signals()
        from PySide6.QtMultimedia import QAudioOutput, QMediaPlayer, QVideoSink

        self._widget = _SinkSurface(parent=parent)
        self._player = QMediaPlayer(self._widget)
        self._audio = QAudioOutput(self._widget)
        self._sink = QVideoSink(self._widget)
        self._player.setAudioOutput(self._audio)
        self._player.setVideoSink(self._sink)

        self._current_path = ""
        self._position = 0.0
        self._duration = 0.0
        self._paused = False
        self._idle = True
        self._ab_a: float | None = None
        self._ab_b: float | None = None
        self._pending_end: float = 0.0
        self._file_loaded_emitted: bool = False
        self._video_w: int = 0
        self._video_h: int = 0
        self._adj = VideoAdjustments()
        self._audio_state = AudioState()
        self._tracks: list[TrackInfo] = []

        self._sink.videoFrameChanged.connect(self._on_video_frame)
        self._player.positionChanged.connect(self._on_pos)
        self._player.durationChanged.connect(self._on_dur)
        self._player.mediaStatusChanged.connect(self._on_status)
        self._player.playbackStateChanged.connect(self._on_state)
        if hasattr(self._player, "tracksChanged"):
            self._player.tracksChanged.connect(self._refresh_tracks)

    def _on_video_frame(self, frame) -> None:
        if frame.isValid():
            img = frame.toImage()
            if not img.isNull():
                w, h = img.width(), img.height()
                if w > 0 and h > 0 and (w != self._video_w or h != self._video_h):
                    self._video_w, self._video_h = w, h
                    self.signals.videoSizeChanged.emit(w, h)
                self._widget.set_image(img)

    def _on_pos(self, ms: int) -> None:
        self._position = ms / 1000.0
        self.signals.positionChanged.emit(self._position)
        if self._ab_a is not None and self._ab_b is not None and self._ab_b > self._ab_a:
            if self._position >= self._ab_b:
                self.seek(self._ab_a)
        elif self._pending_end > 0.0 and self._position >= self._pending_end:
            self._pending_end = 0.0
            self._player.pause()
            self.signals.eofReached.emit("eof")

    def _on_dur(self, ms: int) -> None:
        self._duration = max(0.0, ms / 1000.0)
        self.signals.durationChanged.emit(self._duration)

    def _on_status(self, status) -> None:
        from PySide6.QtMultimedia import QMediaPlayer

        if status == QMediaPlayer.MediaStatus.EndOfMedia:
            self._pending_end = 0.0
            self.signals.eofReached.emit("eof")
        elif status == QMediaPlayer.MediaStatus.LoadedMedia:
            self._refresh_tracks()
            if not self._file_loaded_emitted:
                self._file_loaded_emitted = True
                self.signals.fileLoaded.emit(self._current_path)

    def _refresh_tracks(self, emit: bool = True) -> list[TrackInfo]:
        tracks: list[TrackInfo] = []
        try:
            from PySide6.QtMultimedia import QMediaMetaData

            key_cls = getattr(QMediaMetaData, "Key", None)
        except Exception:
            key_cls = None

        k_title = getattr(key_cls, "Title", None)
        k_lang = getattr(key_cls, "Language", None)
        k_vcodec = getattr(key_cls, "VideoCodec", None)
        k_acodec = getattr(key_cls, "AudioCodec", None)
        k_res = getattr(key_cls, "Resolution", None)

        try:
            v_tracks = list(self._player.videoTracks()) if hasattr(self._player, "videoTracks") else []
            v_active = int(self._player.activeVideoTrack()) if hasattr(self._player, "activeVideoTrack") else -1
            for i, meta in enumerate(v_tracks):
                w, h = _meta_resolution(meta, k_res)
                tracks.append(
                    TrackInfo(
                        track_id=i + 1,
                        kind="video",
                        title=_meta_str(meta, "Title", k_title),
                        lang=_meta_str(meta, "Language", k_lang),
                        codec=_meta_str(meta, "VideoCodec", k_vcodec),
                        selected=(i == v_active),
                        width=w,
                        height=h,
                    )
                )
        except Exception:
            pass

        try:
            a_tracks = list(self._player.audioTracks()) if hasattr(self._player, "audioTracks") else []
            a_active = int(self._player.activeAudioTrack()) if hasattr(self._player, "activeAudioTrack") else -1
            for i, meta in enumerate(a_tracks):
                tracks.append(
                    TrackInfo(
                        track_id=i + 1,
                        kind="audio",
                        title=_meta_str(meta, "Title", k_title),
                        lang=_meta_str(meta, "Language", k_lang),
                        codec=_meta_str(meta, "AudioCodec", k_acodec),
                        selected=(i == a_active),
                    )
                )
        except Exception:
            pass

        try:
            s_tracks = list(self._player.subtitleTracks()) if hasattr(self._player, "subtitleTracks") else []
            s_active = int(self._player.activeSubtitleTrack()) if hasattr(self._player, "activeSubtitleTrack") else -1
            for i, meta in enumerate(s_tracks):
                tracks.append(
                    TrackInfo(
                        track_id=i + 1,
                        kind="sub",
                        title=_meta_str(meta, "Title", k_title),
                        lang=_meta_str(meta, "Language", k_lang),
                        selected=(i == s_active),
                    )
                )
        except Exception:
            pass

        self._tracks = tracks
        if emit:
            self.signals.tracksChanged.emit(tracks)
        return tracks

    def _on_state(self, state) -> None:
        from PySide6.QtMultimedia import QMediaPlayer

        self._paused = state == QMediaPlayer.PlaybackState.PausedState
        self._idle = state == QMediaPlayer.PlaybackState.StoppedState
        self.signals.pausedChanged.emit(self._paused)
        self.signals.idleChanged.emit(self._idle)

    def video_widget(self) -> QWidget:
        return self._widget

    def load(self, source: str, start_time: float = 0.0, paused: bool = False, end_time: float = 0.0) -> None:
        self._current_path = source
        self._position = 0.0
        self._duration = 0.0
        self._ab_a = None
        self._ab_b = None
        self._pending_end = max(0.0, float(end_time))
        self._file_loaded_emitted = False
        self._tracks = []
        self._video_w = 0
        self._video_h = 0
        url = QUrl(source) if "://" in source else QUrl.fromLocalFile(os.path.abspath(source))
        self._player.setSource(url)
        if start_time > 0:
            self._player.setPosition(int(start_time * 1000))
        if paused:
            self._player.pause()
        else:
            self._player.play()
        self._idle = False
        self.signals.idleChanged.emit(False)

    def play(self) -> None:
        self._player.play()

    def pause(self) -> None:
        self._player.pause()

    def toggle_pause(self) -> None:
        if self._paused:
            self.play()
        else:
            self.pause()

    def stop(self) -> None:
        self._player.stop()
        self._widget.set_image(None)
        self._current_path = ""
        self._pending_end = 0.0
        self._file_loaded_emitted = False
        self._tracks = []
        self._video_w = 0
        self._video_h = 0
        self._idle = True
        self.signals.idleChanged.emit(True)

    def seek(self, seconds: float, exact: bool = False) -> None:
        self._player.setPosition(int(max(0.0, seconds) * 1000))

    def seek_relative(self, delta_seconds: float, exact: bool = False) -> None:
        self.seek(max(0.0, self._position + delta_seconds))

    def frame_step(self) -> None:
        self.pause()
        self.seek(self._position + 1.0 / 24.0)

    def frame_back_step(self) -> None:
        self.pause()
        self.seek(max(0.0, self._position - 1.0 / 24.0))

    def set_speed(self, speed: float) -> None:
        self._player.setPlaybackRate(max(MIN_SPEED, min(MAX_SPEED, float(speed))))

    def set_volume(self, volume: int) -> None:
        if self._audio_state.bit_perfect or self._audio_state.spdif_passthrough:
            self._audio.setVolume(1.0)
            return
        self._audio.setVolume(max(0.0, min(1.0, volume / 100.0)))

    def set_mute(self, muted: bool) -> None:
        self._audio.setMuted(bool(muted))

    def set_hwdec(self, mode: str) -> None:
        pass

    def set_video_track(self, track_id: int | None) -> None:
        if track_id is not None:
            self._player.setActiveVideoTrack(max(0, track_id - 1))

    def set_audio_track(self, track_id: int | None) -> None:
        if track_id is not None:
            self._player.setActiveAudioTrack(max(0, track_id - 1))

    def set_subtitle_track(self, track_id: int | None) -> None:
        self._player.setActiveSubtitleTrack(-1 if track_id is None else max(0, track_id - 1))

    def set_secondary_subtitle_track(self, track_id: int | None) -> None:
        pass

    def add_external_subtitle(self, path: str) -> None:
        pass

    def apply_subtitle_state(self, state: SubtitleState, style_cfg: dict[str, Any]) -> None:
        if not state.visible:
            self._player.setActiveSubtitleTrack(-1)

    def apply_video_adjustments(self, adj: VideoAdjustments) -> None:
        self._adj = adj
        self._widget.set_adjustments(adj)

    def apply_audio_state(self, state: AudioState) -> None:
        self._audio_state = state
        if state.bit_perfect or state.spdif_passthrough:
            self._audio.setVolume(1.0)
        else:
            self.set_volume(state.volume)
        self.set_mute(state.muted)

    def set_ab_loop(self, point_a: float | None, point_b: float | None) -> None:
        self._ab_a = point_a
        self._ab_b = point_b
        self.signals.abLoopChanged.emit(point_a, point_b)

    def capture_frame(self, out_path: str, include_subtitles: bool = False) -> bool:
        img = self._widget.current_image()
        if img is None:
            return False
        Path(out_path).parent.mkdir(parents=True, exist_ok=True)
        return img.save(out_path)

    def grab_frame_image(self) -> Optional[QImage]:
        return self._widget.current_image()

    def get_tracks(self) -> list[TrackInfo]:
        return list(self._refresh_tracks(emit=False))

    def get_chapters(self) -> list[ChapterInfo]:
        return []

    def get_stats(self) -> MediaStats:
        return MediaStats(
            path=self._current_path,
            filename=Path(self._current_path).name if self._current_path else "",
            duration=self._duration,
            position=self._position,
            backend_name=self.display_name,
        )

    def is_paused(self) -> bool:
        return self._paused

    def is_idle(self) -> bool:
        return self._idle

    def get_position(self) -> float:
        return self._position

    def get_duration(self) -> float:
        return self._duration

    def shutdown(self) -> None:
        self._player.stop()


class DummyBackend(MediaBackend):
    """Headless / no-decoder fallback so the UI stays inspectable with clear install guidance."""

    backend_id = "dummy"
    display_name = "No Decoder Installed"

    def __init__(self, parent=None) -> None:
        super().__init__()
        self.init_signals()
        self._widget = _SinkSurface(parent=parent)

    def video_widget(self) -> QWidget:
        return self._widget

    def load(self, source: str, start_time: float = 0.0, paused: bool = False, end_time: float = 0.0) -> None:
        self.signals.errorOccurred.emit(
            "No playback engine available. Please install libmpv (mpv-libs) or GStreamer."
        )

    def play(self) -> None: ...
    def pause(self) -> None: ...
    def toggle_pause(self) -> None: ...
    def stop(self) -> None: ...
    def seek(self, seconds: float, exact: bool = False) -> None: ...
    def seek_relative(self, delta_seconds: float, exact: bool = False) -> None: ...
    def frame_step(self) -> None: ...
    def frame_back_step(self) -> None: ...
    def set_speed(self, speed: float) -> None: ...
    def set_volume(self, volume: int) -> None: ...
    def set_mute(self, muted: bool) -> None: ...
    def set_hwdec(self, mode: str) -> None: ...
    def set_video_track(self, track_id: int | None) -> None: ...
    def set_audio_track(self, track_id: int | None) -> None: ...
    def set_subtitle_track(self, track_id: int | None) -> None: ...
    def set_secondary_subtitle_track(self, track_id: int | None) -> None: ...
    def add_external_subtitle(self, path: str) -> None: ...
    def apply_subtitle_state(self, state: SubtitleState, style_cfg: dict[str, Any]) -> None: ...
    def apply_video_adjustments(self, adj: VideoAdjustments) -> None: ...
    def apply_audio_state(self, state: AudioState) -> None: ...
    def set_ab_loop(self, point_a: float | None, point_b: float | None) -> None: ...
    def capture_frame(self, out_path: str, include_subtitles: bool = False) -> bool: return False
    def grab_frame_image(self) -> Any: return None
    def get_tracks(self) -> list[TrackInfo]: return []
    def get_chapters(self) -> list[ChapterInfo]: return []
    def get_stats(self) -> MediaStats: return MediaStats(backend_name=self.display_name)
    def is_paused(self) -> bool: return True
    def is_idle(self) -> bool: return True
    def get_position(self) -> float: return 0.0
    def get_duration(self) -> float: return 0.0
    def shutdown(self) -> None: ...
