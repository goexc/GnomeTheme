"""Abstract MediaBackend SPI and shared audio/video filter builders."""

from __future__ import annotations

from abc import ABC, abstractmethod
from dataclasses import dataclass
from typing import Any

from ..core.constants import EQ_BANDS_HZ
from ..core.media_types import (
    AudioState,
    ChapterInfo,
    MediaStats,
    SubtitleState,
    TrackInfo,
    VideoAdjustments,
)


def build_lavfi_audio_filters(state: AudioState) -> str:
    """Compile PotPlayer audio DSP toggles & 10-band EQ into an mpv lavfi filter chain."""
    if state.bit_perfect or state.spdif_passthrough:
        return ""
    filters: list[str] = []

    if state.eq_enabled and any(abs(g) > 0.05 for g in state.eq_gains):
        for freq, gain in zip(EQ_BANDS_HZ, state.eq_gains):
            clamped = max(-12.0, min(12.0, float(gain)))
            if abs(clamped) > 0.05:
                # Constant-Q peaking EQ band (bandwidth ~1.0 octave)
                filters.append(f"lavfi=[equalizer=f={freq}:width_type=o:w=1.0:g={clamped:.2f}]")

    if state.voice_emphasis:
        filters.append("lavfi=[equalizer=f=1200:width_type=o:w=1.5:g=4.5,equalizer=f=3000:width_type=o:w=1.2:g=3.0]")

    if state.voice_removal:
        # Center-channel cancellation karaoke filter
        filters.append("lavfi=[stereotools=mlev=0.015625:slev=1.0:phase=1]")

    if state.channel_swap:
        filters.append("lavfi=[pan=stereo|c0=c1|c1=c0]")

    if state.mono_downmix:
        filters.append("lavfi=[pan=mono|c0=0.5*c0+0.5*c1]")

    if state.normalizer:
        filters.append("lavfi=[dynaudnorm=f=150:g=15:p=0.92:m=10.0]")

    return ",".join(filters)


def build_lavfi_video_filters(adj: VideoAdjustments) -> str:
    """Compile hflip/vflip into mpv vf chain (rotation/eq/panscan use native properties)."""
    filters: list[str] = []
    if adj.hflip:
        filters.append("hflip")
    if adj.vflip:
        filters.append("vflip")
    return ",".join(filters)


def build_mpv_quality_options(video_cfg: dict[str, Any]) -> dict[str, Any]:
    """Compute libmpv scaling, FBO, HDR peak, framedrop & software-decode options from video config."""
    profile = str(video_cfg.get("quality_profile", "high-quality") or "high-quality").lower()
    fast_sw = bool(video_cfg.get("fast_sw_decode", False))
    deep10 = bool(video_cfg.get("deep_color_10bit", True))

    if profile == "fast":
        opts: dict[str, Any] = {
            "scale": "bilinear",
            "cscale": "bilinear",
            "dscale": "bilinear",
            "correct-downscaling": False,
            "linear-downscaling": False,
            "sigmoid-upscaling": False,
            "hdr-compute-peak": False,
            "framedrop": "decoder+vo",
            "vd-lavc-framedrop": "nonref",
            "vd-lavc-fast": True,
            "vd-lavc-skiploopfilter": "all" if fast_sw else "nonref",
        }
    elif profile == "balanced":
        opts = {
            "scale": "bicubic_fast",
            "cscale": "bilinear",
            "dscale": "mitchell",
            "correct-downscaling": True,
            "linear-downscaling": False,
            "sigmoid-upscaling": False,
            "hdr-compute-peak": False,
            "framedrop": "decoder+vo",
            "vd-lavc-framedrop": "nonref",
            "vd-lavc-fast": fast_sw,
            "vd-lavc-skiploopfilter": "all" if fast_sw else "nonref",
        }
    else:
        opts = {
            "scale": "spline36",
            "cscale": "spline36",
            "dscale": "mitchell",
            "correct-downscaling": True,
            "linear-downscaling": True,
            "sigmoid-upscaling": True,
            "hdr-compute-peak": True,
            "framedrop": "decoder+vo" if fast_sw else "vo",
            "vd-lavc-framedrop": "nonref",
            "vd-lavc-fast": fast_sw,
            "vd-lavc-skiploopfilter": "all" if fast_sw else "default",
        }

    opts["fbo-format"] = "rgba16f" if deep10 else "rgba8"
    opts["dither-depth"] = "auto" if deep10 else "no"
    return opts


@dataclass
class BackendProbeResult:
    name: str
    available: bool
    version: str = ""
    detail: str = ""


def _create_signal_emitter():
    """Lazily create a QObject signal carrier so core tests work even without PySide6 installed."""
    from PySide6.QtCore import QObject, Signal

    class BackendSignals(QObject):
        positionChanged = Signal(float)
        durationChanged = Signal(float)
        pausedChanged = Signal(bool)
        idleChanged = Signal(bool)
        eofReached = Signal(str)          # reason: eof | stop | error
        fileLoaded = Signal(str)          # media path
        tracksChanged = Signal(list)      # list[TrackInfo]
        chaptersChanged = Signal(list)    # list[ChapterInfo]
        statsUpdated = Signal(object)     # MediaStats
        mediaTitleChanged = Signal(str)
        videoSizeChanged = Signal(int, int)
        abLoopChanged = Signal(object, object)  # float|None, float|None
        errorOccurred = Signal(str)

    return BackendSignals()


class MediaBackend(ABC):
    """Unified playback engine SPI implemented by libmpv, GStreamer, and QtMultimedia."""

    backend_id: str = "base"
    display_name: str = "Base"

    def __init__(self) -> None:
        self.signals: Any = None

    def init_signals(self) -> Any:
        if self.signals is None:
            self.signals = _create_signal_emitter()
        return self.signals

    @abstractmethod
    def video_widget(self) -> Any:
        """Return the QWidget hosting rendered video frames."""

    @abstractmethod
    def load(self, source: str, start_time: float = 0.0, paused: bool = False, end_time: float = 0.0) -> None:
        """Load a local media file or network URL (optional end_time for CUE track segments)."""

    @abstractmethod
    def play(self) -> None:
        ...

    @abstractmethod
    def pause(self) -> None:
        ...

    @abstractmethod
    def toggle_pause(self) -> None:
        ...

    @abstractmethod
    def stop(self) -> None:
        ...

    @abstractmethod
    def seek(self, seconds: float, exact: bool = False) -> None:
        ...

    @abstractmethod
    def seek_relative(self, delta_seconds: float, exact: bool = False) -> None:
        ...

    @abstractmethod
    def frame_step(self) -> None:
        ...

    @abstractmethod
    def frame_back_step(self) -> None:
        ...

    @abstractmethod
    def set_speed(self, speed: float) -> None:
        ...

    @abstractmethod
    def set_volume(self, volume: int) -> None:
        ...

    @abstractmethod
    def set_mute(self, muted: bool) -> None:
        ...

    @abstractmethod
    def set_hwdec(self, mode: str) -> None:
        ...

    @abstractmethod
    def set_video_track(self, track_id: int | None) -> None:
        ...

    @abstractmethod
    def set_audio_track(self, track_id: int | None) -> None:
        ...

    @abstractmethod
    def set_subtitle_track(self, track_id: int | None) -> None:
        ...

    @abstractmethod
    def set_secondary_subtitle_track(self, track_id: int | None) -> None:
        ...

    @abstractmethod
    def add_external_subtitle(self, path: str) -> None:
        ...

    @abstractmethod
    def apply_subtitle_state(self, state: SubtitleState, style_cfg: dict[str, Any]) -> None:
        ...

    @abstractmethod
    def apply_video_adjustments(self, adj: VideoAdjustments) -> None:
        ...

    @abstractmethod
    def apply_audio_state(self, state: AudioState) -> None:
        ...

    @abstractmethod
    def set_ab_loop(self, point_a: float | None, point_b: float | None) -> None:
        ...

    @abstractmethod
    def capture_frame(self, out_path: str, include_subtitles: bool = False) -> bool:
        ...

    @abstractmethod
    def grab_frame_image(self) -> Any:
        """Return current video frame as QImage (or None) for clipboard copy."""

    def start_recording(self, out_path: str) -> bool:
        """Start recording current playback stream to out_path (returns True if active)."""
        return False

    def stop_recording(self) -> str:
        """Stop active recording and return saved file path (or empty string)."""
        return ""

    def is_recording(self) -> bool:
        return False

    def apply_video_quality_settings(self, video_cfg: dict[str, Any]) -> None:
        """Apply 4K/8K quality profile, HDR tone-mapping, 10-bit FBO, cache & decoder threads."""
        return None

    def set_gapless_audio(self, enabled: bool) -> None:
        """Enable or disable gapless audio playback between consecutive lossless tracks."""
        return None

    def set_stats_polling_enabled(self, enabled: bool) -> None:
        """Enable periodic telemetry polling only while live stats OSD is visible."""
        return None

    def get_audio_devices(self) -> list[tuple[str, str]]:
        """Return selectable audio output devices as (device_id, human_label) tuples."""
        return [("auto", "Auto (System Default)")]

    @abstractmethod
    def get_tracks(self) -> list[TrackInfo]:
        ...

    @abstractmethod
    def get_chapters(self) -> list[ChapterInfo]:
        ...

    @abstractmethod
    def get_stats(self) -> MediaStats:
        ...

    @abstractmethod
    def is_paused(self) -> bool:
        ...

    @abstractmethod
    def is_idle(self) -> bool:
        ...

    @abstractmethod
    def get_position(self) -> float:
        ...

    @abstractmethod
    def get_duration(self) -> float:
        ...

    @abstractmethod
    def shutdown(self) -> None:
        ...
