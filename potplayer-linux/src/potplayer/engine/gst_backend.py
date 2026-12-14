"""Automatic GStreamer fallback backend (playbin3/playbin + videobalance + 10-band EQ + appsink)."""

from __future__ import annotations

import os
import threading
from pathlib import Path
from typing import Any, Optional
from urllib.parse import quote

from PySide6.QtCore import QRectF, Qt, QTimer, Signal
from PySide6.QtGui import QColor, QImage, QPainter, QTransform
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


def probe_gstreamer() -> BackendProbeResult:
    try:
        import gi

        gi.require_version("Gst", "1.0")
        from gi.repository import Gst

        if not Gst.is_initialized():
            Gst.init([])
        ver = Gst.version_string()
        return BackendProbeResult(name="GStreamer", available=True, version=ver, detail="gi.repository.Gst 1.0")
    except Exception as exc:
        return BackendProbeResult(
            name="GStreamer",
            available=False,
            detail=f"Unavailable: {exc}",
        )


def _to_uri(source: str) -> str:
    if "://" in source:
        return source
    abs_path = os.path.abspath(os.path.expanduser(source))
    return "file://" + quote(abs_path)


class GstVideoWidget(QWidget):
    """QPainter surface rendering RGBA frames emitted by GStreamer appsink with Pan/Scan & Rotate."""

    frameArrived = Signal()

    def __init__(self, parent=None) -> None:
        super().__init__(parent)
        self._lock = threading.Lock()
        self._frame: Optional[QImage] = None
        self._adj = VideoAdjustments()
        self.setAttribute(Qt.WidgetAttribute.WA_OpaquePaintEvent, True)
        self.frameArrived.connect(self.update, Qt.ConnectionType.QueuedConnection)

    def set_frame(self, img: Optional[QImage]) -> None:
        with self._lock:
            self._frame = img
        self.frameArrived.emit()

    def get_frame_copy(self) -> Optional[QImage]:
        with self._lock:
            return self._frame.copy() if self._frame is not None else None

    def set_adjustments(self, adj: VideoAdjustments) -> None:
        self._adj = adj
        self.update()

    def paintEvent(self, event) -> None:
        painter = QPainter(self)
        painter.fillRect(self.rect(), QColor(0, 0, 0))
        with self._lock:
            frame = self._frame
        if frame is None or frame.isNull():
            painter.end()
            return

        painter.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform, True)

        fw, fh = float(frame.width()), float(frame.height())
        ww, wh = float(self.width()), float(self.height())
        if fw <= 0 or fh <= 0 or ww <= 0 or wh <= 0:
            painter.end()
            return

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
            draw_h = wh
            draw_w = draw_h * target_aspect
        else:
            draw_w = ww
            draw_h = draw_w / target_aspect

        zoom_factor = 2.0 ** adj.zoom
        draw_w *= zoom_factor * adj.scale_x
        draw_h *= zoom_factor * adj.scale_y

        cx = ww * 0.5 + adj.pan_x * ww * 0.5
        cy = wh * 0.5 + adj.pan_y * wh * 0.5

        painter.save()
        painter.translate(cx, cy)
        if rot:
            painter.rotate(rot)
        sx = -1.0 if adj.hflip else 1.0
        sy = -1.0 if adj.vflip else 1.0
        if sx != 1.0 or sy != 1.0:
            painter.scale(sx, sy)
        if rot in (90, 270):
            rect = QRectF(-draw_h * 0.5, -draw_w * 0.5, draw_h, draw_w)
        else:
            rect = QRectF(-draw_w * 0.5, -draw_h * 0.5, draw_w, draw_h)
        painter.drawImage(rect, frame)
        painter.restore()
        painter.end()


class GStreamerBackend(MediaBackend):
    """Automatic fallback playback engine built on GStreamer 1.0 playbin."""

    backend_id = "gstreamer"
    display_name = "GStreamer 1.0"

    def __init__(self, parent=None, hwdec: str = "auto-safe", volume_max: int = 200) -> None:
        super().__init__()
        self.init_signals()
        import gi

        gi.require_version("Gst", "1.0")
        from gi.repository import Gst

        if not Gst.is_initialized():
            Gst.init([])
        self._Gst = Gst
        self._widget = GstVideoWidget(parent=parent)
        self._current_path: str = ""
        self._position: float = 0.0
        self._duration: float = 0.0
        self._paused: bool = False
        self._idle: bool = True
        self._speed: float = 1.0
        self._volume: int = 100
        self._muted: bool = False
        self._ab_a: float | None = None
        self._ab_b: float | None = None
        self._tracks: list[TrackInfo] = []
        self._chapters: list[ChapterInfo] = []
        self._video_w: int = 0
        self._video_h: int = 0
        self._video_codec: str = ""
        self._audio_codec: str = ""
        self._pending_start: float = 0.0
        self._pending_end: float = 0.0
        self._pending_paused: bool = False
        self._file_loaded_emitted: bool = False
        self._bit_perfect: bool = False
        self._spdif_passthrough: bool = False
        self._audio_bypass_active: bool = False
        self._stats_polling_enabled: bool = False
        self._cached_file_path: str = ""
        self._cached_file_size: int = 0
        self._adj = VideoAdjustments()

        self._pipeline = Gst.ElementFactory.make("playbin", "potplayer_playbin")
        if self._pipeline is None:
            raise RuntimeError("Failed to create GStreamer playbin element")

        self._videobalance = None
        self._equalizer = None
        self._scaletempo = None
        self._audio_dsp_bin = None
        self._audio_direct_sink = None
        self._build_custom_sinks()

        self._bus = self._pipeline.get_bus()
        self._poll_timer = QTimer(self._widget)
        self._poll_timer.setInterval(80)
        self._poll_timer.timeout.connect(self._poll_bus_and_clock)
        self._poll_timer.start()

        self._stats_timer = QTimer(self._widget)
        self._stats_timer.setInterval(500)
        self._stats_timer.timeout.connect(self._emit_stats)

    def _build_custom_sinks(self) -> None:
        Gst = self._Gst

        # Video bin: videobalance -> videoconvert -> capsfilter(RGBA) -> appsink
        vbin = Gst.Bin.new("pot_video_bin")
        vb = Gst.ElementFactory.make("videobalance", "pot_videobalance")
        vconv = Gst.ElementFactory.make("videoconvert", "pot_videoconvert")
        vcaps = Gst.ElementFactory.make("capsfilter", "pot_vcaps")
        appsink = Gst.ElementFactory.make("appsink", "pot_appsink")

        if vconv and vcaps and appsink:
            vcaps.set_property("caps", Gst.Caps.from_string("video/x-raw,format=RGBA"))
            appsink.set_property("emit-signals", True)
            appsink.set_property("max-buffers", 2)
            appsink.set_property("drop", True)
            appsink.set_property("sync", True)
            appsink.connect("new-sample", self._on_new_sample)

            chain = [el for el in (vb, vconv, vcaps, appsink) if el is not None]
            for el in chain:
                vbin.add(el)
            for a, b in zip(chain, chain[1:]):
                a.link(b)
            ghost = Gst.GhostPad.new("sink", chain[0].get_static_pad("sink"))
            vbin.add_pad(ghost)
            self._videobalance = vb
            self._pipeline.set_property("video-sink", vbin)

        # Audio bin: equalizer-10bands -> scaletempo -> audioconvert -> autoaudiosink
        abin = Gst.Bin.new("pot_audio_bin")
        eq = Gst.ElementFactory.make("equalizer-10bands", "pot_eq10")
        st = Gst.ElementFactory.make("scaletempo", "pot_scaletempo")
        aconv = Gst.ElementFactory.make("audioconvert", "pot_aconv")
        asink = Gst.ElementFactory.make("autoaudiosink", "pot_asink")
        if aconv and asink:
            achain = [el for el in (eq, st, aconv, asink) if el is not None]
            for el in achain:
                abin.add(el)
            for a, b in zip(achain, achain[1:]):
                a.link(b)
            aghost = Gst.GhostPad.new("sink", achain[0].get_static_pad("sink"))
            abin.add_pad(aghost)
            self._equalizer = eq
            self._scaletempo = st
            self._audio_dsp_bin = abin
            self._pipeline.set_property("audio-sink", abin)

    def _set_soft_volume_flag(self, enabled: bool) -> None:
        try:
            flags = int(self._pipeline.get_property("flags"))
            GST_PLAY_FLAG_SOFT_VOLUME = 1 << 4
            flags = (flags | GST_PLAY_FLAG_SOFT_VOLUME) if enabled else (flags & ~GST_PLAY_FLAG_SOFT_VOLUME)
            self._pipeline.set_property("flags", flags)
        except Exception:
            pass

    def _configure_audio_bypass(self, bypass: bool) -> None:
        """Bypass software equalizer/scaletempo/volume elements for bit-perfect or S/PDIF passthrough."""
        self._set_soft_volume_flag(not bypass)
        if bypass:
            if self._equalizer is not None:
                for idx in range(10):
                    try:
                        self._equalizer.set_property(f"band{idx}", 0.0)
                    except Exception:
                        pass
            if not self._audio_bypass_active:
                direct = self._audio_direct_sink
                if direct is None:
                    direct = self._Gst.ElementFactory.make("autoaudiosink", "pot_direct_asink")
                    self._audio_direct_sink = direct
                if direct is not None:
                    try:
                        self._pipeline.set_property("audio-sink", direct)
                    except Exception:
                        pass
        else:
            if self._audio_bypass_active and self._audio_dsp_bin is not None:
                try:
                    self._pipeline.set_property("audio-sink", self._audio_dsp_bin)
                except Exception:
                    pass
        self._audio_bypass_active = bypass

    def _on_new_sample(self, sink) -> Any:
        Gst = self._Gst
        sample = sink.emit("pull-sample")
        if sample is None:
            return Gst.FlowReturn.OK
        caps = sample.get_caps()
        buf = sample.get_buffer()
        if not caps or not buf:
            return Gst.FlowReturn.OK
        struct = caps.get_structure(0)
        w = int(struct.get_value("width"))
        h = int(struct.get_value("height"))
        dw = w
        try:
            ok_par, par_n, par_d = struct.get_fraction("pixel-aspect-ratio")
            if ok_par and par_n > 0 and par_d > 0 and par_n != par_d:
                dw = max(1, int(round(w * par_n / float(par_d))))
        except Exception:
            pass
        ok, mapinfo = buf.map(Gst.MapFlags.READ)
        if ok:
            try:
                raw = bytes(mapinfo.data)
                img = QImage(raw, w, h, w * 4, QImage.Format.Format_RGBA8888).copy()
                if dw != self._video_w or h != self._video_h:
                    self._video_w, self._video_h = dw, h
                    self.signals.videoSizeChanged.emit(dw, h)
                self._widget.set_frame(img)
            finally:
                buf.unmap(mapinfo)
        return Gst.FlowReturn.OK

    def _poll_bus_and_clock(self) -> None:
        Gst = self._Gst
        while True:
            msg = self._bus.pop()
            if msg is None:
                break
            mtype = msg.type
            if mtype == Gst.MessageType.EOS:
                self.signals.eofReached.emit("eof")
            elif mtype == Gst.MessageType.ERROR:
                err, dbg = msg.parse_error()
                self.signals.errorOccurred.emit(f"{err.message} ({dbg or ''})")
                self.signals.eofReached.emit("error")
            elif mtype == Gst.MessageType.ASYNC_DONE:
                if self._pending_start > 0:
                    t = self._pending_start
                    self._pending_start = 0.0
                    self.seek(t, exact=False)
                if self._pending_paused:
                    self._pending_paused = False
                    self.pause()
                if not self._file_loaded_emitted:
                    self._file_loaded_emitted = True
                    self._refresh_tracks()
                    self.signals.fileLoaded.emit(self._current_path)
            elif mtype == Gst.MessageType.TAG:
                tags = msg.parse_tag()
                ok_v, vcod = tags.get_string("video-codec")
                if ok_v and vcod:
                    self._video_codec = vcod
                ok_a, acod = tags.get_string("audio-codec")
                if ok_a and acod:
                    self._audio_codec = acod

        if not self._idle:
            ok_p, pos_ns = self._pipeline.query_position(Gst.Format.TIME)
            if ok_p and pos_ns >= 0:
                self._position = pos_ns / Gst.SECOND
                self.signals.positionChanged.emit(self._position)
                if self._ab_a is not None and self._ab_b is not None and self._ab_b > self._ab_a:
                    if self._position >= self._ab_b:
                        self.seek(self._ab_a, exact=True)
                elif self._pending_end > 0.0 and self._position >= self._pending_end:
                    self._pending_end = 0.0
                    self.signals.eofReached.emit("eof")
            ok_d, dur_ns = self._pipeline.query_duration(Gst.Format.TIME)
            if ok_d and dur_ns > 0:
                new_dur = dur_ns / Gst.SECOND
                if abs(new_dur - self._duration) > 0.25:
                    self._duration = new_dur
                    self.signals.durationChanged.emit(self._duration)

    def _refresh_tracks(self) -> None:
        tracks: list[TrackInfo] = []
        try:
            n_vid = int(self._pipeline.get_property("n-video") or 0)
            cur_vid = int(self._pipeline.get_property("current-video") or 0)
            for i in range(n_vid):
                tracks.append(TrackInfo(track_id=i + 1, kind="video", codec=self._video_codec, selected=(i == cur_vid)))
            n_aud = int(self._pipeline.get_property("n-audio") or 0)
            cur_aud = int(self._pipeline.get_property("current-audio") or 0)
            for i in range(n_aud):
                lang = ""
                tags = self._pipeline.emit("get-audio-tags", i)
                if tags:
                    ok, val = tags.get_string("language-code")
                    if ok:
                        lang = val or ""
                tracks.append(TrackInfo(track_id=i + 1, kind="audio", lang=lang, codec=self._audio_codec, selected=(i == cur_aud)))
            n_txt = int(self._pipeline.get_property("n-text") or 0)
            cur_txt = int(self._pipeline.get_property("current-text") or -1)
            for i in range(n_txt):
                lang = ""
                tags = self._pipeline.emit("get-text-tags", i)
                if tags:
                    ok, val = tags.get_string("language-code")
                    if ok:
                        lang = val or ""
                tracks.append(TrackInfo(track_id=i + 1, kind="sub", lang=lang, selected=(i == cur_txt)))
        except Exception:
            pass
        self._tracks = tracks
        self.signals.tracksChanged.emit(tracks)

    def set_stats_polling_enabled(self, enabled: bool) -> None:
        self._stats_polling_enabled = bool(enabled)
        if self._stats_polling_enabled:
            if not self._stats_timer.isActive():
                self._stats_timer.start()
        else:
            self._stats_timer.stop()

    def _emit_stats(self) -> None:
        if self._stats_polling_enabled and not self._idle:
            self.signals.statsUpdated.emit(self.get_stats())

    def video_widget(self) -> QWidget:
        return self._widget

    def load(self, source: str, start_time: float = 0.0, paused: bool = False, end_time: float = 0.0) -> None:
        Gst = self._Gst
        self._pipeline.set_state(Gst.State.READY)
        self._current_path = source
        self._position = 0.0
        self._duration = 0.0
        self._ab_a = None
        self._ab_b = None
        self._video_w = 0
        self._video_h = 0
        self._video_codec = ""
        self._audio_codec = ""
        self._pending_start = max(0.0, float(start_time))
        self._pending_end = max(0.0, float(end_time))
        self._pending_paused = paused
        self._file_loaded_emitted = False
        self._cached_file_path = ""
        self._cached_file_size = 0
        self._pipeline.set_property("uri", _to_uri(source))
        self._pipeline.set_state(Gst.State.PLAYING)
        self._idle = False
        self._paused = False
        self.signals.idleChanged.emit(False)
        self.signals.pausedChanged.emit(False)

    def play(self) -> None:
        if not self._idle:
            self._pipeline.set_state(self._Gst.State.PLAYING)
            self._paused = False
            self.signals.pausedChanged.emit(False)

    def pause(self) -> None:
        if not self._idle:
            self._pipeline.set_state(self._Gst.State.PAUSED)
            self._paused = True
            self.signals.pausedChanged.emit(True)

    def toggle_pause(self) -> None:
        if self._paused:
            self.play()
        else:
            self.pause()

    def stop(self) -> None:
        self._pipeline.set_state(self._Gst.State.READY)
        self._widget.set_frame(None)
        self._idle = True
        self._paused = False
        self._position = 0.0
        self._duration = 0.0
        self._video_w = 0
        self._video_h = 0
        self._current_path = ""
        self._file_loaded_emitted = False
        self._cached_file_path = ""
        self._cached_file_size = 0
        self.signals.positionChanged.emit(0.0)
        self.signals.durationChanged.emit(0.0)
        self.signals.idleChanged.emit(True)

    def seek(self, seconds: float, exact: bool = False) -> None:
        Gst = self._Gst
        target = max(0.0, float(seconds))
        flags = Gst.SeekFlags.FLUSH | (Gst.SeekFlags.ACCURATE if exact else Gst.SeekFlags.KEY_UNIT)
        self._pipeline.seek(
            self._speed,
            Gst.Format.TIME,
            flags,
            Gst.SeekType.SET,
            int(target * Gst.SECOND),
            Gst.SeekType.NONE,
            0,
        )

    def seek_relative(self, delta_seconds: float, exact: bool = False) -> None:
        self.seek(max(0.0, self._position + delta_seconds), exact=exact)

    def frame_step(self) -> None:
        Gst = self._Gst
        if not self._paused:
            self.pause()
        ev = Gst.Event.new_step(Gst.Format.BUFFERS, 1, abs(self._speed), True, False)
        self._pipeline.send_event(ev)

    def frame_back_step(self) -> None:
        self.pause()
        self.seek(max(0.0, self._position - (1.0 / 24.0)), exact=True)

    def set_speed(self, speed: float) -> None:
        self._speed = max(MIN_SPEED, min(MAX_SPEED, float(speed)))
        if not self._idle:
            self.seek(self._position, exact=False)

    def set_volume(self, volume: int) -> None:
        if self._bit_perfect or self._spdif_passthrough:
            self._volume = 100
            self._pipeline.set_property("volume", 1.0)
            return
        self._volume = max(0, min(200, int(volume)))
        self._pipeline.set_property("volume", self._volume / 100.0)

    def set_mute(self, muted: bool) -> None:
        self._muted = bool(muted)
        self._pipeline.set_property("mute", self._muted)

    def set_hwdec(self, mode: str) -> None:
        # GStreamer selects VA-API/NVDEC automatically via plugin rank
        pass

    def set_video_track(self, track_id: int | None) -> None:
        if track_id is not None:
            self._pipeline.set_property("current-video", max(0, track_id - 1))

    def set_audio_track(self, track_id: int | None) -> None:
        if track_id is not None:
            self._pipeline.set_property("current-audio", max(0, track_id - 1))

    def set_subtitle_track(self, track_id: int | None) -> None:
        if track_id is None:
            self._set_sub_flag(False)
        else:
            self._set_sub_flag(True)
            self._pipeline.set_property("current-text", max(0, track_id - 1))

    def set_secondary_subtitle_track(self, track_id: int | None) -> None:
        # Dual subtitle rendering requires libmpv
        pass

    def add_external_subtitle(self, path: str) -> None:
        self._pipeline.set_property("suburi", _to_uri(path))
        self._set_sub_flag(True)

    def _set_sub_flag(self, show: bool) -> None:
        try:
            flags = int(self._pipeline.get_property("flags"))
            GST_PLAY_FLAG_TEXT = 1 << 2
            flags = (flags | GST_PLAY_FLAG_TEXT) if show else (flags & ~GST_PLAY_FLAG_TEXT)
            self._pipeline.set_property("flags", flags)
        except Exception:
            pass

    def apply_subtitle_state(self, state: SubtitleState, style_cfg: dict[str, Any]) -> None:
        self._set_sub_flag(state.visible)
        try:
            font = style_cfg.get("font_family", "Sans")
            size = max(10, int(round(int(style_cfg.get("font_size", 32)) * 0.5 * state.scale)))
            self._pipeline.set_property("subtitle-font-desc", f"{font} {size}")
        except Exception:
            pass
        codepage = str(style_cfg.get("codepage", "auto") or "auto").strip()
        if codepage and codepage.lower() != "auto":
            try:
                self._pipeline.set_property("subtitle-encoding", codepage)
            except Exception:
                pass

    def apply_video_adjustments(self, adj: VideoAdjustments) -> None:
        self._adj = adj
        self._widget.set_adjustments(adj)
        if self._videobalance is not None:
            try:
                self._videobalance.set_property("brightness", max(-1.0, min(1.0, adj.brightness / 100.0)))
                self._videobalance.set_property("contrast", max(0.0, min(2.0, 1.0 + adj.contrast / 100.0)))
                self._videobalance.set_property("saturation", max(0.0, min(2.0, 1.0 + adj.saturation / 100.0)))
                self._videobalance.set_property("hue", max(-1.0, min(1.0, adj.hue / 100.0)))
            except Exception:
                pass

    def apply_audio_state(self, state: AudioState) -> None:
        self._bit_perfect = bool(state.bit_perfect)
        self._spdif_passthrough = bool(state.spdif_passthrough)
        bypass = self._bit_perfect or self._spdif_passthrough
        self._configure_audio_bypass(bypass)

        if bypass:
            self._volume = 100
            self._pipeline.set_property("volume", 1.0)
        else:
            self.set_volume(state.volume)
        self.set_mute(state.muted)

        if self._equalizer is not None:
            for idx in range(10):
                if bypass:
                    gain = 0.0
                else:
                    gain = state.eq_gains[idx] if (state.eq_enabled and idx < len(state.eq_gains)) else 0.0
                try:
                    self._equalizer.set_property(f"band{idx}", max(-24.0, min(12.0, float(gain))))
                except Exception:
                    pass

    def set_ab_loop(self, point_a: float | None, point_b: float | None) -> None:
        self._ab_a = point_a
        self._ab_b = point_b
        self.signals.abLoopChanged.emit(point_a, point_b)

    def capture_frame(self, out_path: str, include_subtitles: bool = False) -> bool:
        img = self._widget.get_frame_copy()
        if img is None or img.isNull():
            return False
        Path(out_path).parent.mkdir(parents=True, exist_ok=True)
        return img.save(out_path)

    def grab_frame_image(self) -> Optional[QImage]:
        return self._widget.get_frame_copy()

    def get_tracks(self) -> list[TrackInfo]:
        return list(self._tracks)

    def get_chapters(self) -> list[ChapterInfo]:
        return list(self._chapters)

    def get_stats(self) -> MediaStats:
        fsize = 0
        if self._current_path:
            if self._current_path == self._cached_file_path:
                fsize = self._cached_file_size
            elif "://" not in self._current_path and os.path.isfile(self._current_path):
                try:
                    fsize = os.path.getsize(self._current_path)
                except OSError:
                    fsize = 0
                self._cached_file_path = self._current_path
                self._cached_file_size = fsize
        return MediaStats(
            path=self._current_path,
            filename=Path(self._current_path).name if self._current_path else "",
            file_size_bytes=fsize,
            duration=self._duration,
            position=self._position,
            video_codec=self._video_codec,
            width=self._video_w,
            height=self._video_h,
            hwdec_current="auto",
            audio_codec=self._audio_codec,
            audio_exclusive=self._bit_perfect,
            audio_passthrough=self._spdif_passthrough,
            backend_name=f"GStreamer ({self._Gst.version_string()})",
            speed=self._speed,
            volume=float(self._volume),
            muted=self._muted,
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
        self._poll_timer.stop()
        self._stats_timer.stop()
        self._pipeline.set_state(self._Gst.State.NULL)
