"""Tests for libmpv GL lifecycle/shutdown safety, worker-safe storyboard extraction, and hardened IPC."""

from __future__ import annotations

import ast
import ctypes
import importlib
import os
import sys
import tempfile
import threading
import types
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from potplayer.core.ipc import SingleInstanceServer, get_ipc_server_name
from potplayer.engine.libmpv_ctypes import (
    MPV_RENDER_PARAM_INVALID,
    MPV_RENDER_PARAM_WL_DISPLAY,
    MPV_RENDER_PARAM_X11_DISPLAY,
    MPV_RENDER_UPDATE_FRAME,
    MpvRenderParam,
    _bind_symbols,
)
from potplayer.engine.thumbnails import compose_storyboard_image, extract_storyboard_frames


class _FakeSignalInstance:
    def __init__(self) -> None:
        self.slots: list = []
        self.emitted: list[tuple] = []

    def connect(self, slot, *_args, **_kwargs) -> None:
        self.slots.append(slot)

    def disconnect(self, slot=None) -> None:
        if slot is None:
            self.slots.clear()
        elif slot in self.slots:
            self.slots.remove(slot)
        else:
            raise RuntimeError("slot not connected")

    def emit(self, *args) -> None:
        self.emitted.append(args)
        for slot in list(self.slots):
            slot(*args)


class _FakeSignalDescriptor:
    def __init__(self, *_types) -> None:
        self._attr = ""

    def __set_name__(self, _owner, name: str) -> None:
        self._attr = f"__sig_{name}"

    def __get__(self, instance, _owner):
        if instance is None:
            return self
        sig = instance.__dict__.get(self._attr)
        if sig is None:
            sig = _FakeSignalInstance()
            instance.__dict__[self._attr] = sig
        return sig


def _build_qt_stub_modules():
    """Construct minimal PySide6 stub modules so MpvOpenGLWidget/LibMpvBackend can be unit-tested headlessly."""
    pyside6 = types.ModuleType("PySide6")
    qtcore = types.ModuleType("PySide6.QtCore")
    qtgui = types.ModuleType("PySide6.QtGui")
    qtopengl = types.ModuleType("PySide6.QtOpenGLWidgets")

    class _ConnectionType:
        QueuedConnection = 2
        UniqueConnection = 128

    class _AlignmentFlag:
        AlignCenter = 0x84

    class _Qt:
        ConnectionType = _ConnectionType
        AlignmentFlag = _AlignmentFlag

    class _QObject:
        def __init__(self, parent=None) -> None:
            self._parent = parent

    class _QTimer:
        def __init__(self, parent=None) -> None:
            self._parent = parent
            self.interval = 0
            self.started = False
            self.timeout = _FakeSignalInstance()

        def setInterval(self, ms: int) -> None:
            self.interval = ms

        def start(self, *_args) -> None:
            self.started = True

        def stop(self) -> None:
            self.started = False

    class _QRect:
        def __init__(self, x: int, y: int, w: int, h: int) -> None:
            self.x, self.y, self.w, self.h = x, y, w, h

    qtcore.Qt = _Qt
    qtcore.QObject = _QObject
    qtcore.QTimer = _QTimer
    qtcore.QRect = _QRect
    qtcore.Signal = _FakeSignalDescriptor

    class _QSurfaceFormat:
        def setAlphaBufferSize(self, _size: int) -> None:
            pass

        @classmethod
        def defaultFormat(cls) -> "_QSurfaceFormat":
            return cls()

    class _QOpenGLContext:
        _current = None

        def __init__(self) -> None:
            self.aboutToBeDestroyed = _FakeSignalInstance()

        @classmethod
        def currentContext(cls):
            return cls._current

        def getProcAddress(self, _name):
            return 0x1000

        def functions(self):
            return mock.MagicMock()

    class _QGuiApplication:
        _instance = None
        _platform = ""

        @classmethod
        def instance(cls):
            return cls._instance

        @classmethod
        def platformName(cls) -> str:
            return cls._platform

    class _QImage:
        class Format:
            Format_RGB32 = 4

        def __init__(self, w: int = 0, h: int = 0, _fmt: int = 4) -> None:
            self._w = w
            self._h = h
            self._null = w <= 0 or h <= 0
            self.saved_paths: list[str] = []

        @classmethod
        def fromData(cls, data: bytes) -> "_QImage":
            if not data:
                return cls(0, 0)
            return cls(160, 90)

        def isNull(self) -> bool:
            return self._null

        def width(self) -> int:
            return self._w

        def height(self) -> int:
            return self._h

        def fill(self, _color) -> None:
            pass

        def save(self, path: str) -> bool:
            self.saved_paths.append(path)
            Path(path).write_bytes(b"\x89PNG\r\n\x1a\nstub")
            return True

    class _QColor:
        def __init__(self, *args) -> None:
            self.args = args

    class _QFont:
        class Weight:
            Bold = 700

        def __init__(self, family: str, point_size: int = 10, weight: int = 400) -> None:
            self.family = family
            self.point_size = point_size
            self.weight = weight

    class _QPainter:
        class RenderHint:
            Antialiasing = 1
            TextAntialiasing = 2

        def __init__(self, device) -> None:
            self.device = device
            self.drawn_texts: list = []
            self.ended = False

        def setRenderHint(self, *_args) -> None:
            pass

        def fillRect(self, *_args) -> None:
            pass

        def setPen(self, *_args) -> None:
            pass

        def setFont(self, *_args) -> None:
            pass

        def drawText(self, *args) -> None:
            self.drawn_texts.append(args)

        def drawImage(self, *_args) -> None:
            pass

        def drawRect(self, *_args) -> None:
            pass

        def end(self) -> None:
            self.ended = True

    qtgui.QGuiApplication = _QGuiApplication
    qtgui.QImage = _QImage
    qtgui.QOpenGLContext = _QOpenGLContext
    qtgui.QSurfaceFormat = _QSurfaceFormat
    qtgui.QColor = _QColor
    qtgui.QFont = _QFont
    qtgui.QPainter = _QPainter

    class _QOpenGLWidget:
        class UpdateBehavior:
            PartialUpdate = 1

        def __init__(self, parent=None) -> None:
            self._parent = parent
            self._ctx = _QOpenGLContext()
            self.update_calls = 0

        def setFormat(self, _fmt) -> None:
            pass

        def setUpdateBehavior(self, _beh) -> None:
            pass

        def context(self):
            return self._ctx

        def makeCurrent(self) -> None:
            pass

        def doneCurrent(self) -> None:
            pass

        def update(self) -> None:
            self.update_calls += 1

        def devicePixelRatioF(self) -> float:
            return 1.0

        def width(self) -> int:
            return 640

        def height(self) -> int:
            return 360

        def defaultFramebufferObject(self) -> int:
            return 1

    qtopengl.QOpenGLWidget = _QOpenGLWidget

    pyside6.QtCore = qtcore
    pyside6.QtGui = qtgui
    pyside6.QtOpenGLWidgets = qtopengl
    return {
        "PySide6": pyside6,
        "PySide6.QtCore": qtcore,
        "PySide6.QtGui": qtgui,
        "PySide6.QtOpenGLWidgets": qtopengl,
    }


def _make_fake_mpv_handle(create_rc: int = 0):
    """Build a fake LibMpvHandle whose ctypes-like lib records render calls."""
    lib = mock.MagicMock()
    created_ctxs = [0x1111, 0x2222, 0x3333, 0x4444]
    captured_params: list[list[tuple[int, int | None]]] = []

    def _create(out_ptr, _handle, params_arr):
        parsed: list[tuple[int, int | None]] = []
        for idx in range(16):
            p = params_arr[idx]
            parsed.append((int(p.type), p.data))
            if int(p.type) == MPV_RENDER_PARAM_INVALID:
                break
        captured_params.append(parsed)
        if create_rc < 0:
            return create_rc
        val = created_ctxs.pop(0) if created_ctxs else 0x9999
        ctypes.cast(out_ptr, ctypes.POINTER(ctypes.c_void_p))[0] = val
        return 0

    lib.mpv_render_context_create.side_effect = _create
    lib.mpv_render_context_update.return_value = MPV_RENDER_UPDATE_FRAME
    lib.mpv_render_context_render.return_value = 0

    mpv = mock.MagicMock()
    mpv.lib = lib
    mpv.handle = ctypes.c_void_p(0xABCD)
    mpv.error_string.side_effect = lambda code: f"err({code})"
    mpv._captured_params = captured_params
    return mpv


class LibMpvBindingAndGLTests(unittest.TestCase):
    def test_mpv_render_context_update_is_bound(self) -> None:
        fake_lib = mock.MagicMock()
        _bind_symbols(fake_lib)
        self.assertEqual(MPV_RENDER_UPDATE_FRAME, 1)
        self.assertEqual(fake_lib.mpv_render_context_update.argtypes, [ctypes.c_void_p])
        self.assertEqual(fake_lib.mpv_render_context_update.restype, ctypes.c_uint64)

    def test_gl_context_recreation_resets_destroyed_flag_and_avoids_duplicate_connections(self) -> None:
        stubs = _build_qt_stub_modules()
        with mock.patch.dict(sys.modules, stubs):
            sys.modules.pop("potplayer.engine.mpv_backend", None)
            mod = importlib.import_module("potplayer.engine.mpv_backend")
            try:
                mpv = _make_fake_mpv_handle()
                widget = mod.MpvOpenGLWidget(mpv)

                # Initial GL init
                widget.initializeGL()
                self.assertFalse(widget._destroyed_flag)
                self.assertTrue(widget.is_gl_ready())
                self.assertEqual(len(widget.context().aboutToBeDestroyed.slots), 1)

                # Simulate Always-on-Top / Mini Mode tearing down the GL context
                widget.release_gl_context()
                self.assertTrue(widget._destroyed_flag)
                self.assertFalse(widget.is_gl_ready())
                self.assertIsNone(widget._render_ctx)
                self.assertEqual(len(widget.context().aboutToBeDestroyed.slots), 0)

                # Recreate GL context (new QOpenGLContext, as Qt does on window flag change)
                widget._ctx = stubs["PySide6.QtGui"].QOpenGLContext()
                widget.initializeGL()
                self.assertFalse(widget._destroyed_flag)
                self.assertTrue(widget.is_gl_ready())
                self.assertIsNotNone(widget._render_ctx)
                self.assertEqual(len(widget.context().aboutToBeDestroyed.slots), 1)

                # Re-running initializeGL with an existing stale render_ctx frees old one and stays deduplicated
                free_before = mpv.lib.mpv_render_context_free.call_count
                widget.initializeGL()
                self.assertEqual(mpv.lib.mpv_render_context_free.call_count, free_before + 1)
                self.assertEqual(len(widget.context().aboutToBeDestroyed.slots), 1)
                self.assertFalse(widget._destroyed_flag)

                # _on_frame_ready consults mpv_render_context_update
                mpv.lib.mpv_render_context_update.return_value = 0
                widget._on_frame_ready()
                self.assertEqual(widget.update_calls, 0)

                mpv.lib.mpv_render_context_update.return_value = MPV_RENDER_UPDATE_FRAME
                widget._on_frame_ready()
                self.assertEqual(widget.update_calls, 1)

                # paintGL invokes mpv_render_context_update + render + report_swap
                upd_before = mpv.lib.mpv_render_context_update.call_count
                widget.paintGL()
                self.assertEqual(mpv.lib.mpv_render_context_update.call_count, upd_before + 1)
                self.assertEqual(mpv.lib.mpv_render_context_render.call_count, 1)
                self.assertEqual(mpv.lib.mpv_render_context_report_swap.call_count, 1)
            finally:
                sys.modules.pop("potplayer.engine.mpv_backend", None)

    def test_initialize_gl_passes_native_wayland_and_x11_display_and_guards_failure(self) -> None:
        stubs = _build_qt_stub_modules()
        with mock.patch.dict(sys.modules, stubs):
            sys.modules.pop("potplayer.engine.mpv_backend", None)
            mod = importlib.import_module("potplayer.engine.mpv_backend")
            qapp_cls = stubs["PySide6.QtGui"].QGuiApplication
            try:
                # Wayland display handle
                class _WaylandNative:
                    def display(self) -> int:
                        return 0xDEADBEEF

                qapp_cls._instance = mock.MagicMock(nativeInterface=lambda: _WaylandNative())
                qapp_cls._platform = "wayland"
                mpv_wl = _make_fake_mpv_handle()
                w_wl = mod.MpvOpenGLWidget(mpv_wl)
                w_wl.initializeGL()
                wl_params = dict(mpv_wl._captured_params[-1])
                self.assertEqual(wl_params.get(MPV_RENDER_PARAM_WL_DISPLAY), 0xDEADBEEF)

                # X11 display handle
                class _X11Native:
                    def display(self) -> int:
                        return 0xCAFEBABE

                qapp_cls._instance = mock.MagicMock(nativeInterface=lambda: _X11Native())
                qapp_cls._platform = "xcb"
                mpv_x11 = _make_fake_mpv_handle()
                w_x11 = mod.MpvOpenGLWidget(mpv_x11)
                w_x11.initializeGL()
                x11_params = dict(mpv_x11._captured_params[-1])
                self.assertEqual(x11_params.get(MPV_RENDER_PARAM_X11_DISPLAY), 0xCAFEBABE)

                # Failure in mpv_render_context_create must NOT raise out of initializeGL
                qapp_cls._instance = None
                qapp_cls._platform = ""
                mpv_fail = _make_fake_mpv_handle(create_rc=-4)
                w_fail = mod.MpvOpenGLWidget(mpv_fail)
                with self.assertLogs("potplayer.engine.mpv_backend", level="ERROR") as cm:
                    w_fail.initializeGL()
                self.assertTrue(w_fail._gl_failed)
                self.assertFalse(w_fail.is_gl_ready())
                self.assertEqual(len(w_fail.glError.emitted), 1)
                self.assertIn("mpv_render_context_create failed (-4)", w_fail.glError.emitted[0][0])
                self.assertTrue(any("mpv_render_context_create failed (-4)" in line for line in cm.output))

                # _render_update CFUNCTYPE callback must swallow exceptions from deleted Qt objects
                mpv_ok = _make_fake_mpv_handle()
                w_cb = mod.MpvOpenGLWidget(mpv_ok)
                w_cb.initializeGL()
                w_cb._frameReady.emit = mock.MagicMock(side_effect=RuntimeError("C++ object already deleted"))
                w_cb._update_cb(None)  # Must not raise
            finally:
                sys.modules.pop("potplayer.engine.mpv_backend", None)

    def test_shutdown_wakes_event_thread_and_guards_destroy_against_uaf(self) -> None:
        stubs = _build_qt_stub_modules()
        with mock.patch.dict(sys.modules, stubs):
            sys.modules.pop("potplayer.engine.mpv_backend", None)
            mod = importlib.import_module("potplayer.engine.mpv_backend")
            try:
                # Case 1: Normal shutdown wakes event thread and destroys handle once thread exits
                backend = object.__new__(mod.LibMpvBackend)
                backend._lifecycle_lock = threading.RLock()
                backend._shutting_down = False
                backend._stop_event = threading.Event()
                backend._recording_path = ""
                backend._stats_timer = mock.MagicMock()
                backend._widget = mock.MagicMock()
                woke = threading.Event()

                mpv = mock.MagicMock()
                mpv.handle = ctypes.c_void_p(0x1234)
                mpv.wakeup.side_effect = lambda: woke.set()

                def _fake_wait(_handle, timeout):
                    woke.wait(timeout=timeout)
                    return None

                mpv.lib.mpv_wait_event.side_effect = _fake_wait
                backend._mpv = mpv
                backend._event_thread = threading.Thread(target=backend._event_loop, daemon=True)
                backend._event_thread.start()

                backend.shutdown()
                self.assertTrue(backend._shutting_down)
                self.assertTrue(mpv.wakeup.called)
                self.assertFalse(backend._event_thread.is_alive())
                mpv.destroy.assert_called_once()

                # Case 2: Hung event thread still alive after join -> MUST skip destroy() to avoid UAF
                hung = object.__new__(mod.LibMpvBackend)
                hung._lifecycle_lock = threading.RLock()
                hung._shutting_down = False
                hung._stop_event = threading.Event()
                hung._recording_path = ""
                hung._stats_timer = mock.MagicMock()
                hung._widget = mock.MagicMock()
                hung._mpv = mock.MagicMock()
                hung._mpv.handle = ctypes.c_void_p(0x5678)
                fake_thread = mock.MagicMock()
                fake_thread.is_alive.return_value = True
                hung._event_thread = fake_thread

                with self.assertLogs("potplayer.engine.mpv_backend", level="WARNING") as cm:
                    hung.shutdown()
                hung._mpv.wakeup.assert_called()
                fake_thread.join.assert_called_once_with(timeout=3.0)
                hung._mpv.destroy.assert_not_called()
                self.assertTrue(any("skipping mpv_terminate_destroy" in line for line in cm.output))
            finally:
                sys.modules.pop("potplayer.engine.mpv_backend", None)


class StoryboardThreadSafetyTests(unittest.TestCase):
    def test_extract_storyboard_frames_never_touches_qfont_or_drawtext_on_worker_thread(self) -> None:
        poison_qtgui = types.ModuleType("PySide6.QtGui")

        class _ForbiddenQFont:
            def __init__(self, *_args, **_kwargs):
                raise AssertionError("QFont must NOT be constructed during worker extraction")

        class _ForbiddenQPainter:
            def __init__(self, *_args, **_kwargs):
                raise AssertionError("QPainter must NOT be constructed during worker extraction")

            def drawText(self, *_args, **_kwargs):
                raise AssertionError("drawText must NOT be called during worker extraction")

        poison_qtgui.QFont = _ForbiddenQFont
        poison_qtgui.QPainter = _ForbiddenQPainter

        with tempfile.TemporaryDirectory() as tmpdir:
            video = Path(tmpdir) / "sample.mp4"
            video.write_bytes(b"fake-video-content")
            fake_jpeg = b"\xff\xd8\xff\xe0" + b"0" * 256 + b"\xff\xd9"
            fake_proc = mock.MagicMock(stdout=fake_jpeg)

            results: list[tuple[float, bytes]] = []
            errors: list[BaseException] = []

            def _run_in_worker() -> None:
                try:
                    out = extract_storyboard_frames(str(video), duration=120.0, cols=2, rows=2, tile_width=160)
                    results.extend(out)
                except BaseException as exc:  # pragma: no cover
                    errors.append(exc)

            with (
                mock.patch.dict(sys.modules, {"PySide6.QtGui": poison_qtgui}),
                mock.patch("potplayer.engine.thumbnails.shutil.which", return_value="/usr/bin/ffmpeg"),
                mock.patch("potplayer.engine.thumbnails.subprocess.run", return_value=fake_proc) as run_mock,
            ):
                t = threading.Thread(target=_run_in_worker, daemon=True)
                t.start()
                t.join(timeout=5.0)

            self.assertFalse(errors, f"Worker raised unexpected exception: {errors}")
            self.assertEqual(len(results), 4)
            self.assertEqual(run_mock.call_count, 4)
            for ts, raw in results:
                self.assertGreater(ts, 0.0)
                self.assertEqual(raw, fake_jpeg)

    def test_compose_storyboard_image_draws_text_and_saves_png_on_gui_thread(self) -> None:
        stubs = _build_qt_stub_modules()
        with tempfile.TemporaryDirectory() as tmpdir:
            video = Path(tmpdir) / "demo_movie.mkv"
            video.write_bytes(b"0" * 4096)
            out_png = Path(tmpdir) / "out" / "demo_storyboard.png"
            frames = [(15.0, b"jpg1"), (30.0, b"jpg2"), (45.0, b"jpg3"), (60.0, b"jpg4")]

            with mock.patch.dict(sys.modules, stubs):
                ok = compose_storyboard_image(
                    media_path=str(video),
                    duration=90.0,
                    frames=frames,
                    out_path=str(out_png),
                    cols=2,
                    rows=2,
                )
            self.assertTrue(ok)
            self.assertTrue(out_png.is_file())

    def test_main_window_storyboard_worker_uses_extract_not_generate(self) -> None:
        mw_path = Path(__file__).resolve().parents[1] / "src" / "potplayer" / "ui" / "main_window.py"
        tree = ast.parse(mw_path.read_text(encoding="utf-8"), filename=str(mw_path))
        create_fn = None
        for node in ast.walk(tree):
            if isinstance(node, ast.FunctionDef) and node.name == "create_storyboard":
                create_fn = node
                break
        self.assertIsNotNone(create_fn)
        called_names = {
            n.func.id
            for n in ast.walk(create_fn)
            if isinstance(n, ast.Call) and isinstance(n.func, ast.Name)
        }
        self.assertIn("extract_storyboard_frames", called_names)
        self.assertNotIn("generate_storyboard", called_names)


class IpcSecurityHardeningTests(unittest.TestCase):
    def test_get_ipc_server_name_prefers_xdg_runtime_dir(self) -> None:
        with tempfile.TemporaryDirectory() as rt_dir:
            with mock.patch.dict(os.environ, {"XDG_RUNTIME_DIR": rt_dir}, clear=False):
                name = get_ipc_server_name()
                self.assertEqual(os.path.dirname(name), os.path.normpath(rt_dir))
                self.assertTrue(os.path.basename(name).startswith("potplayer-linux-ipc-"))

    def test_get_ipc_server_name_falls_back_to_tempdir_when_unset(self) -> None:
        with mock.patch.dict(os.environ, {"XDG_RUNTIME_DIR": ""}, clear=False):
            name = get_ipc_server_name()
            self.assertEqual(os.path.dirname(name), os.path.normpath(tempfile.gettempdir()))
            self.assertTrue(os.path.basename(name).startswith("potplayer-linux-ipc-"))

    def test_single_instance_server_sets_user_access_option_before_listen(self) -> None:
        call_order: list[tuple] = []

        class _FakeSocketOption:
            UserAccessOption = 0x01

        class _FakeQLocalServer:
            SocketOption = _FakeSocketOption

            def __init__(self) -> None:
                self.newConnection = _FakeSignalInstance()

            @staticmethod
            def removeServer(name: str) -> bool:
                call_order.append(("removeServer", name))
                return True

            def setSocketOptions(self, opts) -> None:
                call_order.append(("setSocketOptions", opts))

            def listen(self, name: str) -> bool:
                call_order.append(("listen", name))
                return True

        qtnet = types.ModuleType("PySide6.QtNetwork")
        qtnet.QLocalServer = _FakeQLocalServer
        pyside6 = types.ModuleType("PySide6")
        pyside6.QtNetwork = qtnet

        with mock.patch.dict(sys.modules, {"PySide6": pyside6, "PySide6.QtNetwork": qtnet}):
            srv = SingleInstanceServer(on_message=lambda _m: None, server_name="/run/user/1000/potplayer-linux-ipc-1000")
            self.assertTrue(srv.start())

        self.assertEqual(
            call_order,
            [
                ("removeServer", "/run/user/1000/potplayer-linux-ipc-1000"),
                ("setSocketOptions", _FakeSocketOption.UserAccessOption),
                ("listen", "/run/user/1000/potplayer-linux-ipc-1000"),
            ],
        )


if __name__ == "__main__":
    unittest.main()
