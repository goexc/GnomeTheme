"""Media extensions, PotPlayer defaults, EQ bands/presets, and aspect ratio definitions."""

from __future__ import annotations

VIDEO_EXTENSIONS: frozenset[str] = frozenset(
    {
        ".mp4",
        ".m4v",
        ".mkv",
        ".webm",
        ".avi",
        ".mov",
        ".wmv",
        ".flv",
        ".f4v",
        ".mpg",
        ".mpeg",
        ".m2v",
        ".ts",
        ".m2ts",
        ".mts",
        ".vob",
        ".ogv",
        ".3gp",
        ".3g2",
        ".rm",
        ".rmvb",
        ".asf",
        ".divx",
        ".xvid",
        ".iso",
    }
)

AUDIO_EXTENSIONS: frozenset[str] = frozenset(
    {
        ".mp3",
        ".flac",
        ".wav",
        ".ogg",
        ".opus",
        ".aac",
        ".m4a",
        ".wma",
        ".ape",
        ".wv",
        ".ac3",
        ".dts",
        ".eac3",
        ".alac",
        ".aiff",
        ".aif",
        ".mka",
        ".mid",
        ".midi",
        ".amr",
        ".dsf",
        ".dff",
    }
)

SUBTITLE_EXTENSIONS: frozenset[str] = frozenset(
    {
        ".srt",
        ".ass",
        ".ssa",
        ".vtt",
        ".sub",
        ".idx",
        ".sup",
        ".smi",
        ".sami",
        ".lrc",
        ".rt",
        ".txt",
        ".sbv",
    }
)

PLAYLIST_EXTENSIONS: frozenset[str] = frozenset(
    {
        ".dpl",
        ".m3u",
        ".m3u8",
        ".pls",
        ".asx",
        ".cue",
    }
)

LOSSLESS_AUDIO_CODECS: frozenset[str] = frozenset(
    {
        "flac",
        "alac",
        "ape",
        "wavpack",
        "tta",
        "tak",
        "truehd",
        "mlp",
        "pcm_s16le",
        "pcm_s16be",
        "pcm_s24le",
        "pcm_s24be",
        "pcm_s32le",
        "pcm_s32be",
        "pcm_f32le",
        "pcm_f64le",
        "dsd_lsbf",
        "dsd_msbf",
        "dsd_lsbf_planar",
        "dsd_msbf_planar",
    }
)

VIDEO_QUALITY_PROFILES: tuple[str, ...] = ("high-quality", "balanced", "fast")
HDR_TONE_MAPPING_MODES: tuple[str, ...] = ("bt.2446a", "auto", "hable", "reinhard", "mobius", "clip")

MEDIA_EXTENSIONS: frozenset[str] = VIDEO_EXTENSIONS | AUDIO_EXTENSIONS

# PotPlayer 10-band Graphic Equalizer frequencies (Hz)
EQ_BANDS_HZ: tuple[int, ...] = (60, 170, 310, 600, 1000, 3000, 6000, 12000, 14000, 16000)
EQ_BAND_LABELS: tuple[str, ...] = ("60", "170", "310", "600", "1K", "3K", "6K", "12K", "14K", "16K")

# Authentic PotPlayer / Winamp 10-band EQ presets (in dB, -12.0 to +12.0)
EQ_PRESETS: dict[str, tuple[float, ...]] = {
    "Flat": (0.0, 0.0, 0.0, 0.0, 0.0, 0.0, 0.0, 0.0, 0.0, 0.0),
    "Classical": (0.0, 0.0, 0.0, 0.0, 0.0, 0.0, -4.5, -4.5, -4.5, -6.0),
    "Club": (0.0, 0.0, 4.5, 3.0, 3.0, 3.0, 1.5, 0.0, 0.0, 0.0),
    "Dance": (5.5, 4.0, 1.0, 0.0, 0.0, -3.5, -4.5, -4.5, 0.0, 0.0),
    "Full Bass": (5.5, 5.5, 5.5, 3.5, 1.0, -2.5, -5.0, -6.0, -6.5, -6.5),
    "Full Bass & Treble": (4.5, 3.5, 0.0, -4.5, -3.0, 1.0, 5.0, 6.5, 7.0, 7.0),
    "Full Treble": (-6.0, -6.0, -6.0, -2.5, 1.5, 6.5, 9.5, 9.5, 9.5, 10.0),
    "Live": (-3.0, 0.0, 2.5, 3.0, 3.5, 3.5, 2.5, 1.5, 1.5, 1.0),
    "Party": (4.5, 4.5, 0.0, 0.0, 0.0, 0.0, 0.0, 0.0, 4.5, 4.5),
    "Pop": (-1.0, 2.5, 4.0, 4.5, 3.0, 0.0, -1.5, -1.5, -1.0, -1.0),
    "Reggae": (0.0, 0.0, 0.0, -3.5, 0.0, 4.0, 4.0, 0.0, 0.0, 0.0),
    "Rock": (4.5, 2.5, -3.5, -5.0, -2.0, 2.5, 5.0, 6.5, 6.5, 6.5),
    "Soft": (2.5, 1.0, -0.5, -1.5, -0.5, 2.5, 5.0, 6.0, 6.5, 7.0),
    "Techno": (4.5, 3.5, 0.0, -3.5, -3.0, 0.0, 4.5, 5.5, 5.5, 5.0),
    "Voice": (-4.0, -3.0, -1.0, 2.5, 5.0, 5.0, 3.0, 0.0, -2.0, -3.0),
}

# Aspect Ratio presets (id -> (display_label, mpv_aspect_value))
ASPECT_RATIOS: tuple[tuple[str, str, str], ...] = (
    ("auto", "Default (Auto)", "-1"),
    ("16:9", "16:9 (Widescreen)", "16:9"),
    ("16:10", "16:10", "16:10"),
    ("4:3", "4:3 (Classic)", "4:3"),
    ("21:9", "21:9 (Ultrawide)", "21:9"),
    ("2.35:1", "2.35:1 (CinemaScope)", "2.35:1"),
    ("1.85:1", "1.85:1 (Flat)", "1.85:1"),
    ("1:1", "1:1 (Square)", "1:1"),
    ("fill", "Stretch to Window", "fill"),
)

# Playback speed presets
SPEED_PRESETS: tuple[float, ...] = (0.25, 0.5, 0.75, 1.0, 1.25, 1.5, 1.75, 2.0, 3.0, 4.0)

# Speed bounds matching PotPlayer
MIN_SPEED: float = 0.2
MAX_SPEED: float = 12.0
SPEED_STEP: float = 0.1

# Hardware decode modes
HWDEC_MODES: tuple[str, ...] = ("auto-safe", "auto-copy", "vaapi", "nvdec", "no")

# Repeat / playback order modes
REPEAT_SEQUENTIAL = "sequential"
REPEAT_ONE = "repeat_one"
REPEAT_ALL = "repeat_all"
REPEAT_SHUFFLE = "shuffle"
REPEAT_MODES: tuple[str, ...] = (
    REPEAT_SEQUENTIAL,
    REPEAT_ONE,
    REPEAT_ALL,
    REPEAT_SHUFFLE,
)

# Window frame modes (frameless minimalist default + auto-hide pure video)
FRAME_MINIMAL = "minimal"
FRAME_BORDERLESS = "borderless"

# Auto-discover sibling modes
DISCOVER_SELECTED_ONLY = "selected_only"
DISCOVER_SIMILAR = "similar"
DISCOVER_ALL_IN_FOLDER = "all_in_folder"

# Always-on-top modes (exact PotPlayer 3-state model!)
ON_TOP_NEVER = "never"
ON_TOP_ALWAYS = "always"
ON_TOP_WHILE_PLAYING = "while_playing"

# End-of-playlist actions
EOF_STOP = "stop"
EOF_REPEAT_ALL = "repeat_all"
EOF_CLOSE_APP = "close"

# Seek step defaults (seconds) — exact PotPlayer defaults!
DEFAULT_SEEK_SHORT = 5.0       # Left / Right
DEFAULT_SEEK_MEDIUM = 30.0     # Ctrl + Left / Right
DEFAULT_SEEK_LONG = 60.0       # Shift + Left / Right
DEFAULT_SEEK_EXTRA = 300.0     # Alt + Left / Right
