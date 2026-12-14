"""Shared immutable/mutable data models for tracks, chapters, bookmarks, and telemetry."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Literal


TrackKind = Literal["video", "audio", "sub"]


@dataclass
class TrackInfo:
    """Represents a single audio, video, or subtitle stream."""

    track_id: int
    kind: TrackKind
    title: str = ""
    lang: str = ""
    codec: str = ""
    selected: bool = False
    external: bool = False
    default: bool = False
    forced: bool = False
    channels: int = 0
    sample_rate: int = 0
    width: int = 0
    height: int = 0

    def display_label(self) -> str:
        parts: list[str] = [f"#{self.track_id}"]
        if self.title:
            parts.append(self.title)
        if self.lang:
            parts.append(f"[{self.lang.upper()}]")
        if self.codec:
            parts.append(f"({self.codec.upper()})")
        if self.kind == "video" and self.width and self.height:
            parts.append(f"{self.width}x{self.height}")
        elif self.kind == "audio" and self.channels:
            ch_map = {1: "Mono", 2: "Stereo", 6: "5.1", 8: "7.1"}
            ch_str = ch_map.get(self.channels, f"{self.channels}ch")
            sr_str = f"{self.sample_rate // 1000}kHz" if self.sample_rate else ""
            parts.append(" ".join(x for x in (ch_str, sr_str) if x))
        if self.external:
            parts.append("[Ext]")
        if self.forced:
            parts.append("[Forced]")
        return " ".join(parts)


@dataclass
class ChapterInfo:
    """Represents a container chapter mark."""

    index: int
    title: str
    start_time: float
    end_time: float = 0.0


@dataclass
class BookmarkItem:
    """Represents a user-created timestamp bookmark for a media file."""

    time_sec: float
    label: str = ""
    created_at: float = 0.0


@dataclass
class MediaStats:
    """Live technical playback telemetry for the Tab OSD and Ctrl+F1 Properties dialog."""

    path: str = ""
    filename: str = ""
    media_title: str = ""
    file_size_bytes: int = 0
    container_format: str = ""
    duration: float = 0.0
    position: float = 0.0

    # Video
    video_codec: str = ""
    video_codec_desc: str = ""
    width: int = 0
    height: int = 0
    display_width: int = 0
    display_height: int = 0
    fps: float = 0.0
    container_fps: float = 0.0
    pixel_format: str = ""
    color_space: str = ""
    video_primaries: str = ""
    video_gamma: str = ""
    hwdec_current: str = ""
    video_bitrate: int = 0
    dropped_frames: int = 0
    av_sync: float = 0.0

    # Audio
    audio_codec: str = ""
    audio_codec_desc: str = ""
    audio_format: str = ""
    audio_bit_depth: int = 0
    audio_channels: int = 0
    audio_channel_layout: str = ""
    audio_sample_rate: int = 0
    audio_bitrate: int = 0
    audio_exclusive: bool = False
    audio_passthrough: bool = False
    is_audio_only: bool = False
    media_artist: str = ""
    media_album: str = ""

    # Engine / Runtime
    backend_name: str = ""
    speed: float = 1.0
    volume: float = 100.0
    muted: bool = False
    cache_duration: float = 0.0
    demuxer_cache_state: str = ""

    @property
    def is_hwdec_active(self) -> bool:
        val = (self.hwdec_current or "").strip().lower()
        return bool(val and val not in ("no", "none", "auto", "sw", "software"))

    @property
    def hdr_badge(self) -> str:
        gamma = (self.video_gamma or "").strip().lower()
        prim = (self.video_primaries or "").strip().lower()
        if "pq" in gamma or "st2084" in gamma or "smpte2084" in gamma:
            return "HDR10"
        if "hlg" in gamma or "arib-std-b67" in gamma:
            return "HLG"
        if "dolby" in gamma or "dovi" in self.pixel_format.lower():
            return "Dolby Vision"
        if "bt.2020" in prim or "bt2020" in prim:
            return "BT.2020"
        return ""

    @property
    def is_lossless_audio(self) -> bool:
        c = (self.audio_codec or "").strip().lower()
        if not c:
            return False
        return (
            c in ("flac", "alac", "ape", "wavpack", "tta", "tak", "truehd", "mlp", "dst")
            or c.startswith("pcm_")
            or c.startswith("dsd_")
        )

    @property
    def is_hires_audio(self) -> bool:
        if not self.is_lossless_audio:
            return False
        c = (self.audio_codec or "").strip().lower()
        if c.startswith("dsd_"):
            return True
        return self.audio_bit_depth >= 24 or self.audio_sample_rate > 48000

    @property
    def audio_spec_summary(self) -> str:
        parts: list[str] = []
        if self.audio_codec:
            c = self.audio_codec.upper()
            if c.startswith("PCM_"):
                c = "PCM"
            elif c.startswith("DSD_"):
                c = "DSD"
            parts.append(c)
        if self.audio_bit_depth > 0:
            parts.append(f"{self.audio_bit_depth}-bit")
        if self.audio_sample_rate > 0:
            khz = self.audio_sample_rate / 1000.0
            parts.append(f"{khz:g} kHz")
        if self.audio_channels > 0:
            ch_map = {1: "1.0ch", 2: "2.0ch", 6: "5.1ch", 8: "7.1ch"}
            parts.append(ch_map.get(self.audio_channels, f"{self.audio_channels}ch"))
        if self.audio_bitrate > 0:
            parts.append(f"{self.audio_bitrate / 1000.0:.0f} kbps")
        return " · ".join(parts)

    @property
    def resolution_badge(self) -> str:
        if self.height >= 4320 or self.width >= 7680:
            return "8K"
        if self.height >= 2100 or self.width >= 3800:
            return "4K"
        if self.height >= 1400:
            return "1440p"
        if self.height >= 1000:
            return "1080p"
        if self.height >= 700:
            return "720p"
        if self.height >= 460:
            return "480p"
        if self.width and self.height:
            return f"{self.width}x{self.height}"
        return ""

    @property
    def short_codec_badge(self) -> str:
        raw = (self.video_codec or "").lower()
        mapping = {
            "h264": "H.264",
            "avc": "H.264",
            "hevc": "HEVC",
            "h265": "HEVC",
            "av1": "AV1",
            "vp9": "VP9",
            "vp8": "VP8",
            "mpeg2video": "MPEG2",
            "mpeg4": "MPEG4",
            "vc1": "VC-1",
            "wmv3": "WMV",
            "prores": "ProRes",
        }
        vcodec = mapping.get(raw, raw.upper()[:6]) if raw else ""
        res = self.resolution_badge
        if vcodec and res:
            return f"{vcodec} · {res}"
        if vcodec:
            return vcodec
        if self.audio_codec:
            return self.audio_codec.upper()[:8]
        return ""


@dataclass
class VideoAdjustments:
    """Video equalizer and geometry state."""

    brightness: int = 0     # -100 .. 100
    contrast: int = 0       # -100 .. 100
    saturation: int = 0     # -100 .. 100
    hue: int = 0            # -100 .. 100
    gamma: int = 0          # -100 .. 100
    zoom: float = 0.0       # log2 zoom factor (0.0 = 100%)
    scale_x: float = 1.0    # horizontal stretch
    scale_y: float = 1.0    # vertical stretch
    pan_x: float = 0.0      # -1.0 .. 1.0
    pan_y: float = 0.0      # -1.0 .. 1.0
    rotate: int = 0         # 0, 90, 180, 270
    hflip: bool = False
    vflip: bool = False
    deinterlace: bool = False
    aspect_ratio: str = "auto"


@dataclass
class SubtitleState:
    """Live subtitle rendering & synchronization parameters."""

    visible: bool = True
    primary_sid: int | None = None
    secondary_sid: int | None = None
    delay_sec: float = 0.0
    scale: float = 1.0
    pos_y: int = 96         # 0 (top) .. 100 (bottom)


@dataclass
class AudioState:
    """Live audio engine state."""

    volume: int = 100
    muted: bool = False
    delay_sec: float = 0.0
    eq_enabled: bool = False
    eq_preset: str = "Flat"
    eq_gains: list[float] = field(default_factory=lambda: [0.0] * 10)
    normalizer: bool = False
    voice_emphasis: bool = False
    voice_removal: bool = False
    mono_downmix: bool = False
    channel_swap: bool = False
    pitch_correction: bool = True
    exclusive_mode: bool = False
    spdif_passthrough: bool = False
    bit_perfect: bool = False
    audio_device: str = "auto"
    gapless_audio: bool = True


def read_flac_bit_depth(path: str) -> int:
    """Read true source bits-per-sample (e.g. 16 or 24) directly from a local FLAC STREAMINFO header."""
    if not path or "://" in path or not path.lower().endswith(".flac"):
        return 0
    try:
        with open(path, "rb") as fh:
            hdr = fh.read(26)
        if len(hdr) >= 26 and hdr[:4] == b"fLaC" and (hdr[4] & 0x7F) == 0:
            bps = (((hdr[20] & 0x01) << 4) | (hdr[21] >> 4)) + 1
            if 4 <= bps <= 32:
                return bps
    except OSError:
        pass
    return 0


def format_timecode(seconds: float | None, always_hours: bool = True) -> str:
    """Format seconds as HH:MM:SS (or MM:SS if always_hours=False and <1h)."""
    if seconds is None or seconds != seconds:  # NaN check
        return "00:00:00" if always_hours else "00:00"
    neg = seconds < 0
    total = int(abs(seconds))
    h, rem = divmod(total, 3600)
    m, s = divmod(rem, 60)
    prefix = "-" if neg else ""
    if always_hours or h > 0:
        return f"{prefix}{h:02d}:{m:02d}:{s:02d}"
    return f"{prefix}{m:02d}:{s:02d}"


def format_timecode_ms(seconds: float | None) -> str:
    """Format seconds as HH:MM:SS.mmm."""
    if seconds is None or seconds != seconds:
        return "00:00:00.000"
    neg = seconds < 0
    val = abs(seconds)
    total_ms = int(round(val * 1000))
    total_s, ms = divmod(total_ms, 1000)
    h, rem = divmod(total_s, 3600)
    m, s = divmod(rem, 60)
    prefix = "-" if neg else ""
    return f"{prefix}{h:02d}:{m:02d}:{s:02d}.{ms:03d}"


def parse_timecode(text: str) -> float | None:
    """Parse HH:MM:SS, MM:SS, or raw seconds string into float seconds."""
    cleaned = text.strip()
    if not cleaned:
        return None
    if ":" not in cleaned:
        try:
            val = float(cleaned)
            return val if val >= 0 else None
        except ValueError:
            return None
    parts = cleaned.split(":")
    if len(parts) not in (2, 3):
        return None
    try:
        nums = [float(p) for p in parts]
    except ValueError:
        return None
    if any(n < 0 for n in nums):
        return None
    if len(nums) == 2:
        return nums[0] * 60.0 + nums[1]
    return nums[0] * 3600.0 + nums[1] * 60.0 + nums[2]


def format_filesize(num_bytes: int) -> str:
    """Format byte counts cleanly (e.g. 1.42 GB)."""
    if num_bytes <= 0:
        return "0 B"
    units = ("B", "KB", "MB", "GB", "TB")
    size = float(num_bytes)
    for unit in units:
        if size < 1024.0 or unit == units[-1]:
            if unit == "B":
                return f"{int(size)} B"
            return f"{size:.2f} {unit}"
        size /= 1024.0
    return f"{num_bytes} B"
