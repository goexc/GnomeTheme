"""Wave 12 Phase 2 tests: 5-lang i18n parity, GStreamer/QtMultimedia SPI contracts, CJK/DPL decoding, Wayland seekbar, shortcut table & async diagnostics."""

from __future__ import annotations

import ast
import importlib
import re
import sys
import tempfile
import types
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from potplayer.core.cue_parser import decode_cue_bytes, parse_cue
from potplayer.core.i18n import STRINGS
from potplayer.core.media_types import AudioState, SubtitleState, VideoAdjustments
from potplayer.core.playlist import load_playlist_file

PROJECT_ROOT = Path(__file__).resolve().parents[1]

_ALLOWED_IDENTICAL_TOKENS = frozenset(
    {
        "PotPlayer",
        "OK",
        "150%",
        "Reinhard",
        "GStreamer 1.0",
        "QtMultimedia",
        "VA-API (Intel/AMD)",
        "NVDEC (NVIDIA)",
        "Vulkan",
    }
)


class _SigInst:
    def __init__(self) -> None:
        self.slots: list = []
        self.emitted: list[tuple] = []

    def connect(self, slot, *_args, **_kwargs) -> None:
        self.slots.append(slot)

    def emit(self, *args) -> None:
        self.emitted.append(args)
        for s in list(self.slots):
            s(*args)


class _SigDesc:
    def __init__(self, *_types) -> None:
        self._attr = ""

    def __set_name__(self, _owner, name: str) -> None:
        self._attr = f"__sig_{name}"

    def __get__(self, inst, _owner):
        if inst is None:
            return self
        sig = inst.__dict__.get(self._attr)
        if sig is None:
            sig = _SigInst()
            inst.__dict__[self._attr] = sig
        return sig


def _build_qt_stubs_full():
    """Minimal headless PySide6 stubs for testing GStreamer, QtMultimedia, SeekPreviewPopup & ShortcutDispatcher."""
    pyside6 = types.ModuleType("PySide6")
    qtcore = types.ModuleType("PySide6.QtCore")
    qtgui = types.ModuleType("PySide6.QtGui")
    qtwidgets = types.ModuleType("PySide6.QtWidgets")
    qtmm = types.ModuleType("PySide6.QtMultimedia")
    qtopengl = types.ModuleType("PySide6.QtOpenGLWidgets")

    class _Key:
        Key_Escape = 0x01000000
        Key_Tab = 0x01000001
        Key_Backspace = 0x01000003
        Key_Return = 0x01000004
        Key_Enter = 0x01000005
        Key_Insert = 0x01000006
        Key_Delete = 0x01000007
        Key_Pause = 0x01000008
        Key_Home = 0x01000010
        Key_End = 0x01000011
        Key_Left = 0x01000012
        Key_Up = 0x01000013
        Key_Right = 0x01000014
        Key_Down = 0x01000015
        Key_PageUp = 0x01000016
        Key_PageDown = 0x01000017
        Key_Space = 0x20
        Key_Comma = 0x2C
        Key_Period = 0x2E
        Key_Slash = 0x2F
        Key_Less = 0x3C
        Key_Greater = 0x3E
        Key_Question = 0x3F
        Key_BracketLeft = 0x5B
        Key_Backslash = 0x5C
        Key_BracketRight = 0x5D

    for _n in range(1, 25):
        setattr(_Key, f"Key_F{_n}", 0x01000030 + _n - 1)
    for _ch in "ABCDEFGHIJKLMNOPQRSTUVWXYZ":
        setattr(_Key, f"Key_{_ch}", ord(_ch))
    for _d in "0123456789":
        setattr(_Key, f"Key_{_d}", ord(_d))

    class _Qt:
        Key = _Key

        class KeyboardModifier:
            ControlModifier = 0x04000000
            ShiftModifier = 0x02000000
            AltModifier = 0x08000000
            KeypadModifier = 0x20000000

        class ConnectionType:
            QueuedConnection = 2

        class WidgetAttribute:
            WA_OpaquePaintEvent = 1
            WA_TransparentForMouseEvents = 2
            WA_ShowWithoutActivating = 3

        class WindowType:
            ToolTip = 0x01
            FramelessWindowHint = 0x02

        class AlignmentFlag:
            AlignCenter = 0x84

        class CursorShape:
            PointingHandCursor = 13

        class PenStyle:
            NoPen = 0

    class _QPoint:
        def __init__(self, x: int = 0, y: int = 0) -> None:
            self._x, self._y = int(x), int(y)

        def x(self) -> int:
            return self._x

        def y(self) -> int:
            return self._y

    class _QObject:
        def __init__(self, parent=None) -> None:
            self._parent = parent

    class _QTimer:
        def __init__(self, parent=None) -> None:
            self._parent = parent
            self.interval = 0
            self.started = False
            self.timeout = _SigInst()

        def setInterval(self, ms: int) -> None:
            self.interval = ms

        def isActive(self) -> bool:
            return self.started

        def start(self, *_args) -> None:
            self.started = True

        def stop(self) -> None:
            self.started = False

    class _QUrl:
        def __init__(self, s: str = "") -> None:
            self.s = s

        @classmethod
        def fromLocalFile(cls, s: str) -> "_QUrl":
            return cls("file://" + s)

    qtcore.Qt = _Qt
    qtcore.QObject = _QObject
    qtcore.QTimer = _QTimer
    qtcore.QUrl = _QUrl
    qtcore.QPoint = _QPoint
    qtcore.QPointF = lambda x=0.0, y=0.0: (x, y)
    qtcore.QRectF = lambda *a: a
    qtcore.Signal = _SigDesc

    class _QWidget:
        def __init__(self, parent=None, flags=0) -> None:
            self._parent = parent
            self._flags = flags
            self._attrs: dict = {}
            self._pos = _QPoint(0, 0)
            self._w = 120
            self._h = 80
            self._visible = False
            self.raised = False

        def setAttribute(self, attr, val) -> None:
            self._attrs[attr] = val

        def setStyleSheet(self, _s) -> None:
            pass

        def setAlignment(self, _a) -> None:
            pass

        def setObjectName(self, _n) -> None:
            pass

        def setFixedSize(self, *_a) -> None:
            pass

        def setFixedHeight(self, _h) -> None:
            pass

        def setMouseTracking(self, _b) -> None:
            pass

        def setCursor(self, _c) -> None:
            pass

        def hide(self) -> None:
            self._visible = False

        def show(self) -> None:
            self._visible = True

        def raise_(self) -> None:
            self.raised = True

        def adjustSize(self) -> None:
            pass

        def width(self) -> int:
            return self._w

        def height(self) -> int:
            return self._h

        def move(self, x: int, y: int) -> None:
            self._pos = _QPoint(x, y)

        def update(self) -> None:
            pass

        def mapFromGlobal(self, pt: _QPoint) -> _QPoint:
            return _QPoint(pt.x() - 100, pt.y() - 50)

        def mapToGlobal(self, pt: _QPoint) -> _QPoint:
            return _QPoint(pt.x() + 100, pt.y() + 50)

    class _QFrame(_QWidget):
        pass

    class _QLabel(_QWidget):
        def __init__(self, text: str = "", parent=None) -> None:
            super().__init__(parent)
            self.text = text

        def setText(self, s: str) -> None:
            self.text = s

        def setPixmap(self, _pm) -> None:
            pass

    class _QVBoxLayout:
        def __init__(self, _parent=None) -> None:
            pass

        def setContentsMargins(self, *_a) -> None:
            pass

        def setSpacing(self, _s) -> None:
            pass

        def addWidget(self, _w) -> None:
            pass

    qtwidgets.QWidget = _QWidget
    qtwidgets.QFrame = _QFrame
    qtwidgets.QLabel = _QLabel
    qtwidgets.QVBoxLayout = _QVBoxLayout

    class _QGuiApplication:
        _platform = "xcb"

        @classmethod
        def platformName(cls) -> str:
            return cls._platform

    class _QImage:
        class Format:
            Format_RGBA8888 = 1
            Format_RGB888 = 2

        def __init__(self, *args) -> None:
            self._null = False

        def isNull(self) -> bool:
            return self._null

        def copy(self):
            return self

    qtgui.QGuiApplication = _QGuiApplication
    qtgui.QImage = _QImage
    qtgui.QColor = lambda *a: a
    qtgui.QPainter = mock.MagicMock
    qtgui.QPen = mock.MagicMock
    qtgui.QPixmap = mock.MagicMock
    qtgui.QPolygonF = mock.MagicMock
    qtgui.QTransform = mock.MagicMock
    qtgui.QOpenGLContext = mock.MagicMock
    qtgui.QSurfaceFormat = mock.MagicMock

    class _MediaStatus:
        EndOfMedia = 6
        LoadedMedia = 3

    class _PlaybackState:
        StoppedState = 0
        PlayingState = 1
        PausedState = 2

    class _QMediaMetaData:
        class Key:
            Title = "Title"
            Language = "Language"
            VideoCodec = "VideoCodec"
            AudioCodec = "AudioCodec"
            Resolution = "Resolution"

    class _QMediaPlayer:
        MediaStatus = _MediaStatus
        PlaybackState = _PlaybackState

        def __init__(self, parent=None) -> None:
            self.positionChanged = _SigInst()
            self.durationChanged = _SigInst()
            self.mediaStatusChanged = _SigInst()
            self.playbackStateChanged = _SigInst()
            self.tracksChanged = _SigInst()
            self.source = None
            self.position = 0
            self.paused_calls = 0
            self.play_calls = 0
            self.stop_calls = 0
            self._vtracks: list = []
            self._atracks: list = []
            self._stracks: list = []
            self._active_v = 0
            self._active_a = 0
            self._active_s = -1

        def setAudioOutput(self, _ao) -> None:
            pass

        def setVideoSink(self, _s) -> None:
            pass

        def setSource(self, url) -> None:
            self.source = url

        def setPosition(self, ms: int) -> None:
            self.position = ms

        def play(self) -> None:
            self.play_calls += 1

        def pause(self) -> None:
            self.paused_calls += 1

        def stop(self) -> None:
            self.stop_calls += 1

        def setActiveVideoTrack(self, idx: int) -> None:
            self._active_v = idx

        def setActiveAudioTrack(self, idx: int) -> None:
            self._active_a = idx

        def setActiveSubtitleTrack(self, idx: int) -> None:
            self._active_s = idx

        def videoTracks(self):
            return list(self._vtracks)

        def audioTracks(self):
            return list(self._atracks)

        def subtitleTracks(self):
            return list(self._stracks)

        def activeVideoTrack(self) -> int:
            return self._active_v

        def activeAudioTrack(self) -> int:
            return self._active_a

        def activeSubtitleTrack(self) -> int:
            return self._active_s

    class _QAudioOutput:
        def __init__(self, parent=None) -> None:
            self.volume = 1.0
            self.muted = False

        def setVolume(self, v: float) -> None:
            self.volume = v

        def setMuted(self, m: bool) -> None:
            self.muted = m

    class _QVideoSink:
        def __init__(self, parent=None) -> None:
            self.videoFrameChanged = _SigInst()

    qtmm.QMediaPlayer = _QMediaPlayer
    qtmm.QAudioOutput = _QAudioOutput
    qtmm.QVideoSink = _QVideoSink
    qtmm.QMediaMetaData = _QMediaMetaData
    qtopengl.QOpenGLWidget = _QWidget

    pyside6.QtCore = qtcore
    pyside6.QtGui = qtgui
    pyside6.QtWidgets = qtwidgets
    pyside6.QtMultimedia = qtmm
    pyside6.QtOpenGLWidgets = qtopengl
    return {
        "PySide6": pyside6,
        "PySide6.QtCore": qtcore,
        "PySide6.QtGui": qtgui,
        "PySide6.QtWidgets": qtwidgets,
        "PySide6.QtMultimedia": qtmm,
        "PySide6.QtOpenGLWidgets": qtopengl,
    }


class FiveLanguageI18nParityTests(unittest.TestCase):
    def test_all_five_languages_have_exact_100_percent_key_parity(self) -> None:
        en_keys = set(STRINGS["en"].keys())
        self.assertGreaterEqual(len(en_keys), 300)
        for lang in ("zh-CN", "zh-TW", "ja", "ko"):
            lang_keys = set(STRINGS[lang].keys())
            missing = en_keys - lang_keys
            extra = lang_keys - en_keys
            self.assertEqual(missing, set(), f"Missing {lang} keys: {sorted(missing)[:10]}")
            self.assertEqual(extra, set(), f"Unexpected extra {lang} keys: {sorted(extra)[:10]}")

            for k in en_keys:
                val = STRINGS[lang][k]
                en_val = STRINGS["en"][k]
                self.assertTrue(val.strip(), f"Empty translation for {lang}:{k}")
                # Ensure no untranslated English placeholders slipped in
                if en_val not in _ALLOWED_IDENTICAL_TOKENS:
                    self.assertNotEqual(
                        val,
                        en_val,
                        f"Untranslated English placeholder for {lang}:{k} -> {val!r}",
                    )
                # Ensure format placeholders ({val}, {path}, etc.) match identically
                en_ph = set(re.findall(r"\{([a-zA-Z0-9_]+)(?::[^}]*)?\}", en_val))
                lg_ph = set(re.findall(r"\{([a-zA-Z0-9_]+)(?::[^}]*)?\}", val))
                self.assertEqual(lg_ph, en_ph, f"Placeholder mismatch for {lang}:{k}: {lg_ph} != {en_ph}")

    def test_preferences_dialog_uses_valid_i18n_keys_and_async_probe(self) -> None:
        pref_path = PROJECT_ROOT / "src" / "potplayer" / "ui" / "preferences_dialog.py"
        src = pref_path.read_text(encoding="utf-8")
        used_keys = set(re.findall(r'\bt\("([a-z0-9_.]+)"', src))
        self.assertGreaterEqual(len(used_keys), 70)
        missing = used_keys - set(STRINGS["en"].keys())
        self.assertEqual(missing, set(), f"PreferencesDialog references undefined i18n keys: {missing}")

        # Verify _build_diagnostics_page does NOT call probe_hardware_capabilities synchronously
        tree = ast.parse(src, filename=str(pref_path))
        build_diag = next(
            n for n in ast.walk(tree) if isinstance(n, ast.FunctionDef) and n.name == "_build_diagnostics_page"
        )
        called = {n.func.id for n in ast.walk(build_diag) if isinstance(n, ast.Call) and isinstance(n.func, ast.Name)}
        self.assertNotIn("probe_hardware_capabilities", called)
        self.assertNotIn("probe_all_backends", called)


class GStreamerSpiContractTests(unittest.TestCase):
    def _make_fake_gst_modules(self):
        gi = types.ModuleType("gi")
        gi.require_version = lambda *_a: None
        gi_repo = types.ModuleType("gi.repository")

        class _FakeElement:
            def __init__(self, factory: str, name: str) -> None:
                self.factory = factory
                self.name = name
                self.props: dict[str, object] = {"flags": (1 << 4) | (1 << 2)}
                self.states: list = []
                self.seeks: list = []
                self.bus = None

            def set_property(self, k: str, v) -> None:
                self.props[k] = v

            def get_property(self, k: str):
                return self.props.get(k, 0)

            def set_state(self, st) -> None:
                self.states.append(st)

            def get_bus(self):
                return self.bus

            def get_static_pad(self, name: str):
                return f"pad:{self.name}:{name}"

            def add(self, _el) -> None:
                pass

            def link(self, _other) -> None:
                pass

            def add_pad(self, _pad) -> None:
                pass

            def connect(self, *_a) -> None:
                pass

            def seek(self, *args) -> None:
                self.seeks.append(args)

            def query_position(self, _fmt):
                return (False, 0)

            def query_duration(self, _fmt):
                return (False, 0)

            def emit(self, *_a):
                return None

        class _FakeBus:
            def __init__(self) -> None:
                self.queue: list = []

            def pop(self):
                return self.queue.pop(0) if self.queue else None

        class _FakeMsg:
            def __init__(self, mtype) -> None:
                self.type = mtype

        created: dict[str, _FakeElement] = {}
        bus = _FakeBus()

        class _Gst:
            SECOND = 1_000_000_000

            class State:
                NULL = 1
                READY = 2
                PAUSED = 3
                PLAYING = 4

            class Format:
                TIME = 3
                BUFFERS = 4

            class SeekFlags:
                FLUSH = 1
                ACCURATE = 2
                KEY_UNIT = 4

            class SeekType:
                NONE = 0
                SET = 1

            class MessageType:
                EOS = 1
                ERROR = 2
                ASYNC_DONE = 3
                TAG = 4

            class FlowReturn:
                OK = 0

            class ElementFactory:
                @staticmethod
                def make(factory: str, name: str) -> _FakeElement:
                    el = _FakeElement(factory, name)
                    if factory == "playbin":
                        el.bus = bus
                    created[name] = el
                    return el

            class Bin:
                @staticmethod
                def new(name: str) -> _FakeElement:
                    el = _FakeElement("bin", name)
                    created[name] = el
                    return el

            class Caps:
                @staticmethod
                def from_string(s: str) -> str:
                    return s

            class GhostPad:
                @staticmethod
                def new(name: str, target) -> tuple:
                    return (name, target)

            @staticmethod
            def is_initialized() -> bool:
                return True

            @staticmethod
            def init(_args) -> None:
                pass

            @staticmethod
            def version_string() -> str:
                return "GStreamer 1.24.0"

        gi_repo.Gst = _Gst
        gi.repository = gi_repo
        return {"gi": gi, "gi.repository": gi_repo}, _Gst, created, bus, _FakeMsg

    def test_bit_perfect_and_spdif_bypass_dsp_and_seek_does_not_reemit_file_loaded(self) -> None:
        qt_stubs = _build_qt_stubs_full()
        gst_stubs, Gst, created, bus, FakeMsg = self._make_fake_gst_modules()
        with mock.patch.dict(sys.modules, {**qt_stubs, **gst_stubs}):
            sys.modules.pop("potplayer.engine.gst_backend", None)
            mod = importlib.import_module("potplayer.engine.gst_backend")
            try:
                backend = mod.GStreamerBackend()
                # Stats polling is throttled off by default
                self.assertFalse(backend._stats_timer.isActive())
                backend.set_stats_polling_enabled(True)
                self.assertTrue(backend._stats_timer.isActive())
                backend.set_stats_polling_enabled(False)
                self.assertFalse(backend._stats_timer.isActive())

                # 1. Bit-perfect mode bypasses EQ, locks volume=1.0, disables SOFT_VOLUME & swaps to direct sink
                st = AudioState(
                    volume=55,
                    eq_enabled=True,
                    eq_gains=[6.0] * 10,
                    bit_perfect=True,
                )
                backend.apply_audio_state(st)
                playbin = created["potplayer_playbin"]
                eq = created["pot_eq10"]
                self.assertEqual(playbin.props["volume"], 1.0)
                self.assertEqual(playbin.props["flags"] & (1 << 4), 0)
                self.assertIs(playbin.props["audio-sink"], created["pot_direct_asink"])
                for idx in range(10):
                    self.assertEqual(eq.props[f"band{idx}"], 0.0)

                # set_volume cannot attenuate while bit-perfect is active
                backend.set_volume(30)
                self.assertEqual(playbin.props["volume"], 1.0)

                # Disabling bit-perfect & spdif restores DSP audio bin & soft volume
                st.bit_perfect = False
                st.spdif_passthrough = False
                backend.apply_audio_state(st)
                self.assertNotEqual(playbin.props["flags"] & (1 << 4), 0)
                self.assertIs(playbin.props["audio-sink"], created["pot_audio_bin"])
                self.assertAlmostEqual(playbin.props["volume"], 0.55, places=2)
                self.assertEqual(eq.props["band0"], 6.0)

                # S/PDIF passthrough also engages full bypass
                st.spdif_passthrough = True
                backend.apply_audio_state(st)
                self.assertEqual(playbin.props["volume"], 1.0)
                self.assertEqual(playbin.props["flags"] & (1 << 4), 0)
                self.assertIs(playbin.props["audio-sink"], created["pot_direct_asink"])
                self.assertEqual(eq.props["band0"], 0.0)

                # 2. Normal Seek ASYNC_DONE must NOT re-emit spurious fileLoaded
                backend.load("/tmp/demo.flac")
                bus.queue.append(FakeMsg(Gst.MessageType.ASYNC_DONE))
                backend._poll_bus_and_clock()
                self.assertEqual(len(backend.signals.fileLoaded.emitted), 1)

                # Seek produces another ASYNC_DONE on GStreamer bus -> must NOT emit fileLoaded again!
                backend.seek(42.0)
                bus.queue.append(FakeMsg(Gst.MessageType.ASYNC_DONE))
                backend._poll_bus_and_clock()
                self.assertEqual(len(backend.signals.fileLoaded.emitted), 1)

                # Loading a new file resets the guard and emits fileLoaded once for the new file
                backend.load("/tmp/second.flac")
                bus.queue.append(FakeMsg(Gst.MessageType.ASYNC_DONE))
                backend._poll_bus_and_clock()
                self.assertEqual(len(backend.signals.fileLoaded.emitted), 2)
                self.assertEqual(backend.signals.fileLoaded.emitted[-1], ("/tmp/second.flac",))
            finally:
                sys.modules.pop("potplayer.engine.gst_backend", None)


class QtMultimediaSpiContractTests(unittest.TestCase):
    def test_qt_backend_honors_end_time_tracks_and_video_adjustments(self) -> None:
        qt_stubs = _build_qt_stubs_full()
        with mock.patch.dict(sys.modules, qt_stubs):
            sys.modules.pop("potplayer.engine.qt_backend", None)
            mod = importlib.import_module("potplayer.engine.qt_backend")
            try:
                backend = mod.QtMultimediaBackend()
                # Populate tracks on stub QMediaPlayer
                backend._player._vtracks = [
                    {"Title": "Main Video", "VideoCodec": "HEVC", "Resolution": (3840, 2160)},
                ]
                backend._player._atracks = [
                    {"Title": "Japanese FLAC", "Language": "ja", "AudioCodec": "FLAC"},
                    {"Title": "English AC3", "Language": "en", "AudioCodec": "AC3"},
                ]
                backend._player._stracks = [
                    {"Title": "Simplified Chinese", "Language": "zh"},
                ]
                backend._player._active_v = 0
                backend._player._active_a = 1
                backend._player._active_s = 0

                tracks = backend.get_tracks()
                self.assertEqual(len(tracks), 4)
                v_tr = [t for t in tracks if t.kind == "video"]
                a_tr = [t for t in tracks if t.kind == "audio"]
                s_tr = [t for t in tracks if t.kind == "sub"]
                self.assertEqual((v_tr[0].width, v_tr[0].height, v_tr[0].codec), (3840, 2160, "HEVC"))
                self.assertEqual(len(a_tr), 2)
                self.assertFalse(a_tr[0].selected)
                self.assertTrue(a_tr[1].selected)
                self.assertEqual(a_tr[1].lang, "en")
                self.assertTrue(s_tr[0].selected)
                self.assertEqual(s_tr[0].title, "Simplified Chinese")

                # Honor CUE track end_time -> emits eofReached("eof") once when position >= end_time
                backend.load("/tmp/album.flac", start_time=10.0, end_time=120.0)
                backend._on_pos(119_500)
                self.assertEqual(len(backend.signals.eofReached.emitted), 0)
                backend._on_pos(120_050)
                self.assertEqual(backend.signals.eofReached.emitted, [("eof",)])
                # Subsequent ticks after end_time must not spam EOF
                backend._on_pos(120_500)
                self.assertEqual(len(backend.signals.eofReached.emitted), 1)

                # Video adjustments stored cleanly and LUT/matrix helpers transform pixel values
                adj = VideoAdjustments(brightness=25, contrast=20, saturation=-50, hue=30)
                backend.apply_video_adjustments(adj)
                self.assertIs(backend._adj, adj)
                self.assertIs(backend._widget._adj, adj)
                lut = mod._build_brightness_contrast_gamma_lut(25, 20, 0)
                self.assertEqual(len(lut), 256)
                self.assertGreater(lut[128], 128)
                mat = mod._build_saturation_hue_matrix(-100, 0)
                # Full desaturation produces equal luminance weights across R/G/B rows
                self.assertAlmostEqual(mat[0][0], mat[1][0], places=5)
                self.assertAlmostEqual(mat[1][1], mat[2][1], places=5)
            finally:
                sys.modules.pop("potplayer.engine.qt_backend", None)


class CjkCueAndDplDecodingTests(unittest.TestCase):
    def test_cjk_cue_encodings_not_swallowed_by_greedy_gb18030(self) -> None:
        samples = [
            (
                "gb18030",
                "蔡琴",
                "民歌蔡琴",
                "渡口",
            ),
            (
                "big5",
                "鄧麗君",
                "甜蜜蜜 經典精選輯",
                "月亮代表我的心",
            ),
            (
                "cp932",
                "宇多田ヒカル",
                "初恋",
                "あなた",
            ),
            (
                "shift_jis",
                "坂本龍一",
                "戦場のメリークリスマス",
                "メリークリスマス ミスターローレンス",
            ),
            (
                "cp949",
                "아이유",
                "좋은 날",
                "밤편지",
            ),
        ]
        for enc, perf, album, title in samples:
            cue_txt = (
                f'PERFORMER "{perf}"\n'
                f'TITLE "{album}"\n'
                'FILE "disc.flac" WAVE\n'
                "  TRACK 01 AUDIO\n"
                f'    TITLE "{title}"\n'
                "    INDEX 01 00:00:00\n"
            )
            decoded = decode_cue_bytes(cue_txt.encode(enc))
            tracks = parse_cue(decoded)
            self.assertEqual(len(tracks), 1, f"Failed parse for {enc}")
            self.assertEqual(tracks[0].performer, perf, f"Wrong performer for {enc}")
            self.assertEqual(tracks[0].album, album, f"Wrong album for {enc}")
            self.assertEqual(tracks[0].title, title, f"Wrong title for {enc}")

    def test_dpl_playlist_supports_utf16le_and_gbk(self) -> None:
        dpl_body = "DAUMPLAYLIST\n1*file*/media/音乐/蔡琴-渡口.flac\n1*title*蔡琴 - 渡口\n1*duration2*245000\n"
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            for name, enc in (("utf16_bom.dpl", "utf-16"), ("utf16le_nobom.dpl", "utf-16-le"), ("gbk.dpl", "gbk")):
                p = root / name
                p.write_bytes(dpl_body.encode(enc))
                items = load_playlist_file(p)
                self.assertEqual(len(items), 1, f"Failed .dpl load for {enc}")
                self.assertEqual(items[0].title, "蔡琴 - 渡口", f"Corrupted .dpl title for {enc}")
                self.assertAlmostEqual(items[0].duration, 245.0, places=2)


class WaylandSeekbarAndShortcutDispatcherTests(unittest.TestCase):
    def test_seek_preview_popup_wayland_docked_vs_x11_floating(self) -> None:
        qt_stubs = _build_qt_stubs_full()
        with mock.patch.dict(sys.modules, qt_stubs):
            sys.modules.pop("potplayer.ui.seekbar", None)
            mod = importlib.import_module("potplayer.ui.seekbar")
            try:
                container = qt_stubs["PySide6.QtWidgets"].QWidget()
                container._w = 800
                container._h = 500
                qpt = qt_stubs["PySide6.QtCore"].QPoint

                # Wayland mode: docked child overlay positioned in local coordinates inside container
                qt_stubs["PySide6.QtGui"].QGuiApplication._platform = "wayland"
                wl_popup = mod.SeekPreviewPopup(parent=container)
                self.assertTrue(wl_popup.is_docked_overlay)
                self.assertEqual(wl_popup._flags, 0)
                pos = wl_popup.position_for_anchor(container, qpt(450, 450))
                # local_pt = (350, 400); x = 350 - 60 = 290; y = 400 - 80 - 8 = 312
                self.assertEqual((pos.x(), pos.y()), (290, 312))
                self.assertTrue(wl_popup.raised)

                # X11 mode: floating ToolTip popup positioned in global coordinates
                qt_stubs["PySide6.QtGui"].QGuiApplication._platform = "xcb"
                x11_popup = mod.SeekPreviewPopup(parent=container)
                self.assertFalse(x11_popup.is_docked_overlay)
                self.assertNotEqual(x11_popup._flags, 0)
                pos_x11 = x11_popup.position_for_anchor(container, qpt(450, 450))
                self.assertEqual((pos_x11.x(), pos_x11.y()), (390, 362))
            finally:
                sys.modules.pop("potplayer.ui.seekbar", None)

    def test_shortcut_dispatcher_table_and_configurable_boss_key(self) -> None:
        qt_stubs = _build_qt_stubs_full()
        with mock.patch.dict(sys.modules, qt_stubs):
            sys.modules.pop("potplayer.ui.shortcut_dispatcher", None)
            mod = importlib.import_module("potplayer.ui.shortcut_dispatcher")
            try:
                Qt = qt_stubs["PySide6.QtCore"].Qt
                win = mock.MagicMock()
                win._is_mini = False
                win.isFullScreen.return_value = False
                win.cfg.get.side_effect = lambda k, d=None: {"playback.seek_short": 5.0, "playback.seek_medium": 30.0}.get(k, d)

                disp = mod.ShortcutDispatcher(win, boss_key="F12")
                self.assertTrue(disp.dispatch_key(Qt.Key.Key_F12))
                win.trigger_boss_key.assert_called_once()

                # Reconfigure boss key to Ctrl+B -> F12 no longer triggers boss key, Ctrl+B does
                win.trigger_boss_key.reset_mock()
                disp.set_boss_key("Ctrl+B")
                self.assertFalse(disp.dispatch_key(Qt.Key.Key_F12))
                self.assertTrue(disp.dispatch_key(Qt.Key.Key_B, ctrl=True))
                win.trigger_boss_key.assert_called_once()

                # Table-driven seek & frame step dispatch
                self.assertTrue(disp.dispatch_key(Qt.Key.Key_Right, ctrl=True))
                win.seek_relative.assert_called_with(30.0)
                self.assertTrue(disp.dispatch_key(Qt.Key.Key_F))
                win.frame_step_forward.assert_called_once()
                self.assertTrue(disp.dispatch_key(Qt.Key.Key_5, keypad=True))
                win.reset_panscan.assert_called_once()
            finally:
                sys.modules.pop("potplayer.ui.shortcut_dispatcher", None)

    def test_packaging_depends_on_full_pyside6_for_qtmultimedia(self) -> None:
        pyproject = (PROJECT_ROOT / "pyproject.toml").read_text(encoding="utf-8")
        install_sh = (PROJECT_ROOT / "install.sh").read_text(encoding="utf-8")
        self.assertIn('"PySide6>=6.5.0"', pyproject)
        self.assertNotIn("PySide6-Essentials", pyproject)
        self.assertIn('"PySide6>=6.5.0"', install_sh)
        self.assertNotIn("PySide6-Essentials", install_sh)

    def test_mpv_backend_wires_gapless_sub_codepage_and_throttles_stats_polling(self) -> None:
        qt_stubs = _build_qt_stubs_full()
        with mock.patch.dict(sys.modules, qt_stubs):
            sys.modules.pop("potplayer.engine.mpv_backend", None)
            mod = importlib.import_module("potplayer.engine.mpv_backend")
            try:
                backend = object.__new__(mod.LibMpvBackend)
                backend._mpv = mock.MagicMock()
                backend._stats_polling_enabled = False
                backend._stats_timer = qt_stubs["PySide6.QtCore"].QTimer()
                backend._shutting_down = False
                backend._idle = False
                backend.signals = mock.MagicMock()
                backend._audio_exclusive = False
                backend._audio_passthrough = False
                backend._audio_bit_perfect = False
                backend._current_path = ""
                backend._cached_disk_path = ""
                backend._cached_file_size = 0
                backend._cached_flac_bps = 0

                # Stats timer does NOT run while OSD is hidden; _emit_stats is a no-op
                backend._emit_stats()
                backend.signals.statsUpdated.emit.assert_not_called()
                backend.set_stats_polling_enabled(True)
                self.assertTrue(backend._stats_timer.isActive())
                backend.set_stats_polling_enabled(False)
                self.assertFalse(backend._stats_timer.isActive())

                # gapless_audio wired into mpv property
                backend.apply_audio_state(AudioState(gapless_audio=False))
                backend._mpv.set_property_string.assert_any_call("gapless-audio", "no")
                backend.set_gapless_audio(True)
                backend._mpv.set_property_string.assert_any_call("gapless-audio", "yes")

                # subtitles.codepage and subtitles.auto_load wired into mpv properties
                backend.apply_subtitle_state(
                    SubtitleState(),
                    {"codepage": "cp932", "auto_load": False},
                )
                backend._mpv.set_property_string.assert_any_call("sub-codepage", "cp932")
                backend._mpv.set_property_string.assert_any_call("sub-auto", "no")
            finally:
                sys.modules.pop("potplayer.engine.mpv_backend", None)


if __name__ == "__main__":
    unittest.main()
