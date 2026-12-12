"""Secondary QtMultimedia fallback & Dummy backend when neither libmpv nor GStreamer GI is present."""

from __future__ import annotations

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


class _SinkSurface(QWidget):
    def __init__(self, parent=None) -> None:
        super().__init__(parent)
        self._img: Optional[QImage] = None
        self._adj = VideoAdjustments()
        self.setAttribute(Qt.WidgetAttribute.WA_OpaquePaintEvent, True)

    def set_image(self, img: Optional[QImage]) -> None:
        self._img = img
        self.update()

    def set_adjustments(self, adj: VideoAdjustments) -> None:
        self._adj = adj
        self.update()

    def current_image(self) -> Optional[QImage]:
        return self._img.copy() if self._img is not None else None

    def paintEvent(self, event) -> None:
        p = QPainter(self)
        p.fillRect(self.rect(), QColor(0, 0, 0))
        if self._img is not None and not self._img.isNull():
            p.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform, True)
            fw, fh = float(self._img.width()), float(self._img.height())
            ww, wh = float(self.width()), float(self.height())
            if fw > 0 and fh > 0 and ww > 0 and wh > 0:
                aspect = fw / fh
                if ww / wh > aspect:
                    dh = wh
                    dw = dh * aspect
                else:
                    dw = ww
                    dh = dw / aspect
                rect = QRectF((ww - dw) * 0.5, (wh - dh) * 0.5, dw, dh)
                p.drawImage(rect, self._img)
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
        self._video_w: int = 0
        self._video_h: int = 0

        self._sink.videoFrameChanged.connect(self._on_video_frame)
        self._player.positionChanged.connect(self._on_pos)
        self._player.durationChanged.connect(self._on_dur)
        self._player.mediaStatusChanged.connect(self._on_status)
        self._player.playbackStateChanged.connect(self._on_state)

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
        if self._ab_a is not None and self._ab_b is not None and self._position >= self._ab_b:
            self.seek(self._ab_a)

    def _on_dur(self, ms: int) -> None:
        self._duration = max(0.0, ms / 1000.0)
        self.signals.durationChanged.emit(self._duration)

    def _on_status(self, status) -> None:
        from PySide6.QtMultimedia import QMediaPlayer

        if status == QMediaPlayer.MediaStatus.EndOfMedia:
            self.signals.eofReached.emit("eof")
        elif status == QMediaPlayer.MediaStatus.LoadedMedia:
            self.signals.fileLoaded.emit(self._current_path)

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
        self._widget.set_adjustments(adj)

    def apply_audio_state(self, state: AudioState) -> None:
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
        return []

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
