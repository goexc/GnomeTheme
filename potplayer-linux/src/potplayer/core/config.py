"""Persistent configuration store for PotPlayer Linux (~/.config/potplayer-linux/config.json)."""

from __future__ import annotations

import copy
import json
import os
from pathlib import Path
from typing import Any

from .constants import (
    DEFAULT_SEEK_EXTRA,
    DEFAULT_SEEK_LONG,
    DEFAULT_SEEK_MEDIUM,
    DEFAULT_SEEK_SHORT,
    DISCOVER_SIMILAR,
    EOF_STOP,
    FRAME_BORDERLESS,
    FRAME_MINIMAL,
    ON_TOP_NEVER,
    REPEAT_SEQUENTIAL,
)


def get_config_dir() -> Path:
    """Return XDG-compliant configuration directory."""
    xdg = os.environ.get("XDG_CONFIG_HOME")
    base = Path(xdg) if xdg else (Path.home() / ".config")
    cfg = base / "potplayer-linux"
    cfg.mkdir(parents=True, exist_ok=True)
    return cfg


def get_cache_dir() -> Path:
    """Return XDG-compliant cache directory."""
    xdg = os.environ.get("XDG_CACHE_HOME")
    base = Path(xdg) if xdg else (Path.home() / ".cache")
    cache = base / "potplayer-linux"
    cache.mkdir(parents=True, exist_ok=True)
    return cache


def get_default_screenshots_dir() -> Path:
    """Return sensible default screenshot output folder."""
    pictures = Path.home() / "Pictures"
    if pictures.is_dir():
        return pictures / "PotPlayer"
    return Path.home() / "PotPlayer_Captures"


DEFAULT_CONFIG: dict[str, Any] = {
    "version": 1,
    "general": {
        "language": "auto",                     # auto | zh-CN | zh-TW | en | ja | ko
        "multiple_instances": False,            # False = PotPlayer default single-instance
        "frame_mode": FRAME_MINIMAL,            # minimal | borderless
        "always_on_top": ON_TOP_NEVER,          # never | always | while_playing
        "remember_window_geometry": True,
        "window_x": -1,
        "window_y": -1,
        "window_width": 1180,
        "window_height": 680,
        "window_maximized": False,
        "playlist_visible": False,
        "playlist_width": 300,
        "playlist_detached": False,
        "minimize_to_tray": False,
        "show_tray_icon": True,
        "boss_key": "F12",
        "accent_color": "#f0b90b",              # PotPlayer signature gold-amber
        "recent_files": [],
        "max_recent_files": 25,
        "last_open_dir": "",
    },
    "playback": {
        "auto_discover_siblings": DISCOVER_SIMILAR,  # selected_only | similar | all_in_folder
        "remember_position": True,
        "auto_play_on_open": True,
        "repeat_mode": REPEAT_SEQUENTIAL,
        "eof_action": EOF_STOP,
        "default_speed": 1.0,
        "seek_short": DEFAULT_SEEK_SHORT,
        "seek_medium": DEFAULT_SEEK_MEDIUM,
        "seek_long": DEFAULT_SEEK_LONG,
        "seek_extra": DEFAULT_SEEK_EXTRA,
        "exact_seek": False,                    # False = fast keyframe seek like PotPlayer default
        "show_remaining_time": False,
        "osd_enabled": True,
        "osd_duration_ms": 1800,
    },
    "video": {
        "backend": "auto",                      # auto | mpv | gstreamer | qt
        "hwdec": "auto-safe",                   # auto-safe | auto-copy | vaapi | nvdec | no
        "quality_profile": "high-quality",      # high-quality | balanced | fast
        "hdr_tone_mapping": "bt.2446a",         # bt.2446a | auto | hable | reinhard | mobius | clip
        "deep_color_10bit": True,               # 16-bit internal FBO + auto dither for 10-bit 4K/8K HDR
        "fast_sw_decode": False,                # Skip in-loop deblocking & enable fast lavc path for software decode
        "demuxer_cache_mb": 400,                # High-bitrate 4K/8K demuxer forward cache (MiB)
        "vd_lavc_threads": 0,                   # 0 = auto all CPU threads for software decode
        "deinterlace": False,
        "aspect_ratio": "auto",
        "auto_resize_window": True,
        "max_auto_resize_ratio": 0.90,
        "seekbar_preview": True,
        "screenshot_format": "png",             # png | jpg
        "screenshot_quality": 95,
        "screenshot_dir": "",
        "auto_hide_controls_fs": True,
        "auto_hide_delay_ms": 2400,
    },
    "audio": {
        "volume": 85,
        "muted": False,
        "volume_max": 200,                      # PotPlayer 200% boost!
        "volume_step": 5,
        "pitch_correction": True,
        "normalizer": False,
        "eq_enabled": False,
        "eq_preset": "Flat",
        "eq_gains": [0.0] * 10,
        "exclusive_mode": False,                # Hi-Fi ALSA/exclusive audio output
        "spdif_passthrough": False,             # HDMI / S/PDIF bitstream passthrough
        "bit_perfect": False,                   # Lock 100% unity gain & bypass software DSP
        "audio_device": "auto",                 # Output device (auto | pipewire | alsa | specific DAC)
        "gapless_audio": True,                  # Gapless album playback for FLAC/CUE/WAV
    },
    "subtitles": {
        "visible": True,
        "auto_load": True,
        "font_family": "Noto Sans CJK SC",
        "font_size": 42,
        "font_bold": False,
        "font_color": "#FFFFFF",
        "outline_color": "#000000",
        "outline_size": 2.2,
        "shadow_offset": 1.2,
        "pos_y": 96,
        "scale": 1.0,
        "codepage": "auto",
    },
    "input": {
        "left_click_action": "play_pause",      # play_pause | none
        "double_click_action": "fullscreen",    # fullscreen | play_pause | none
        "middle_click_action": "fullscreen",    # fullscreen | mini_mode | mute | none
        "wheel_action": "volume",               # volume | seek
        "drag_video_moves_window": True,
    },
}


def _deep_merge(base: dict[str, Any], override: dict[str, Any]) -> dict[str, Any]:
    result = copy.deepcopy(base)
    for key, val in override.items():
        if key in result and isinstance(result[key], dict) and isinstance(val, dict):
            result[key] = _deep_merge(result[key], val)
        else:
            result[key] = copy.deepcopy(val)
    return result


class ConfigStore:
    """Thread-safe JSON configuration manager with dotted-key helpers."""

    def __init__(self, path: Path | None = None) -> None:
        self.path = path or (get_config_dir() / "config.json")
        self.data: dict[str, Any] = copy.deepcopy(DEFAULT_CONFIG)
        self.load()

    def load(self) -> None:
        if not self.path.is_file():
            self.data = copy.deepcopy(DEFAULT_CONFIG)
            return
        try:
            raw = json.loads(self.path.read_text(encoding="utf-8"))
            if isinstance(raw, dict):
                self.data = _deep_merge(DEFAULT_CONFIG, raw)
                # Migrate legacy frame modes cleanly to minimalist frameless mode
                fm = self.data.get("general", {}).get("frame_mode")
                if fm not in (FRAME_MINIMAL, FRAME_BORDERLESS):
                    self.data.setdefault("general", {})["frame_mode"] = FRAME_MINIMAL
        except Exception:
            self.data = copy.deepcopy(DEFAULT_CONFIG)

    def save(self) -> None:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        tmp = self.path.with_suffix(".json.tmp")
        tmp.write_text(json.dumps(self.data, ensure_ascii=False, indent=2), encoding="utf-8")
        tmp.replace(self.path)

    def get(self, dotted_key: str, default: Any = None) -> Any:
        node: Any = self.data
        for part in dotted_key.split("."):
            if isinstance(node, dict) and part in node:
                node = node[part]
            else:
                return default
        return node

    def set(self, dotted_key: str, value: Any, autosave: bool = False) -> None:
        parts = dotted_key.split(".")
        node = self.data
        for part in parts[:-1]:
            if part not in node or not isinstance(node[part], dict):
                node[part] = {}
            node = node[part]
        node[parts[-1]] = value
        if autosave:
            self.save()

    def add_recent_file(self, path: str) -> None:
        if not path:
            return
        recent: list[str] = list(self.get("general.recent_files", []))
        if path in recent:
            recent.remove(path)
        recent.insert(0, path)
        limit = int(self.get("general.max_recent_files", 25))
        self.set("general.recent_files", recent[:limit])

    def clear_recent_files(self) -> None:
        self.set("general.recent_files", [])

    def reset_defaults(self) -> None:
        self.data = copy.deepcopy(DEFAULT_CONFIG)
        self.save()
