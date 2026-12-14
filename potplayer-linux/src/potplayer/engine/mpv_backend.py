"""Primary libmpv backend with OpenGL zero-copy QOpenGLWidget rendering (Wayland & X11)."""

from __future__ import annotations

import ctypes
import json
import locale
import logging
import os
import threading
from pathlib import Path
from typing import Any, Optional

from PySide6.QtCore import Qt, QTimer, Signal
from PySide6.QtGui import QGuiApplication, QImage, QOpenGLContext, QSurfaceFormat
from PySide6.QtOpenGLWidgets import QOpenGLWidget

from ..core.constants import MAX_SPEED, MIN_SPEED
from ..core.media_types import (
    AudioState,
    ChapterInfo,
    MediaStats,
    SubtitleState,
    TrackInfo,
    VideoAdjustments,
    read_flac_bit_depth,
)
from .base import (
    BackendProbeResult,
    MediaBackend,
    build_lavfi_audio_filters,
    build_lavfi_video_filters,
)
from .libmpv_ctypes import (
    GET_PROC_ADDR_CB,
    MPV_END_FILE_REASON_EOF,
    MPV_END_FILE_REASON_ERROR,
    MPV_END_FILE_REASON_STOP,
    MPV_EVENT_END_FILE,
    MPV_EVENT_FILE_LOADED,
    MPV_EVENT_NONE,
    MPV_EVENT_PROPERTY_CHANGE,
    MPV_EVENT_SHUTDOWN,
    MPV_EVENT_VIDEO_RECONFIG,
    MPV_FORMAT_DOUBLE,
    MPV_FORMAT_FLAG,
    MPV_FORMAT_INT64,
    MPV_FORMAT_NONE,
    MPV_FORMAT_STRING,
    MPV_RENDER_API_TYPE_OPENGL,
    MPV_RENDER_PARAM_API_TYPE,
    MPV_RENDER_PARAM_BLOCK_FOR_TARGET_TIME,
    MPV_RENDER_PARAM_FLIP_Y,
    MPV_RENDER_PARAM_INVALID,
    MPV_RENDER_PARAM_OPENGL_FBO,
    MPV_RENDER_PARAM_OPENGL_INIT_PARAMS,
    MPV_RENDER_PARAM_WL_DISPLAY,
    MPV_RENDER_PARAM_X11_DISPLAY,
    MPV_RENDER_UPDATE_FRAME,
    RENDER_UPDATE_CB,
    LibMpvHandle,
    MpvEventEndFile,
    MpvEventProperty,
    MpvOpenGLFBO,
    MpvOpenGLInitParams,
    MpvRenderParam,
    find_and_load_libmpv,
)


_LOG = logging.getLogger(__name__)


def _get_native_display_param() -> Optional[tuple[int, ctypes.c_void_p]]:
    """Retrieve native Wayland (wl_display*) or X11 (Display*) handle for VA-API/NVDEC GL interop."""
    try:
        app = QGuiApplication.instance()
        if app is None:
            return None
        platform = (QGuiApplication.platformName() or "").lower()
        native = app.nativeInterface()
        if native is None:
            return None
        disp_fn = getattr(native, "display", None)
        if not callable(disp_fn):
            return None
        raw_disp = disp_fn()
        if not raw_disp:
            return None
        try:
            ptr_val = int(raw_disp)
        except (TypeError, ValueError):
            ptr_val = ctypes.cast(raw_disp, ctypes.c_void_p).value or 0
        if not ptr_val:
            return None
        if "wayland" in platform:
            return (MPV_RENDER_PARAM_WL_DISPLAY, ctypes.c_void_p(ptr_val))
        if platform == "xcb" or "x11" in platform:
            return (MPV_RENDER_PARAM_X11_DISPLAY, ctypes.c_void_p(ptr_val))
        cls_name = type(native).__name__
        if "Wayland" in cls_name:
            return (MPV_RENDER_PARAM_WL_DISPLAY, ctypes.c_void_p(ptr_val))
        if "X11" in cls_name:
            return (MPV_RENDER_PARAM_X11_DISPLAY, ctypes.c_void_p(ptr_val))
    except Exception:
        return None
    return None


def probe_libmpv() -> BackendProbeResult:
    lib, path = find_and_load_libmpv()
    if lib is None:
        return BackendProbeResult(
            name="libmpv",
            available=False,
            detail="libmpv.so.2 / libmpv.so.1 not found (install mpv-libs / libmpv2)",
        )
    try:
        ver = int(lib.mpv_client_api_version())
        ver_str = f"API {ver >> 16}.{ver & 0xFFFF}"
    except Exception:
        ver_str = "detected"
    return BackendProbeResult(name="libmpv", available=True, version=ver_str, detail=path)


class MpvOpenGLWidget(QOpenGLWidget):
    """Zero-copy OpenGL framebuffer surface driven by libmpv mpv_render_context."""

    _frameReady = Signal()
    glReady = Signal()
    glError = Signal(str)

    def __init__(self, mpv: LibMpvHandle, parent=None) -> None:
        super().__init__(parent)
        self._mpv = mpv
        self._render_ctx: Optional[ctypes.c_void_p] = None
        self._get_proc_cb = None
        self._update_cb = None
        self._destroyed_flag = False
        self._shutting_down = False
        self._gl_failed = False
        self._gl_error_msg = ""
        self._connected_gl_ctx: Optional[QOpenGLContext] = None

        fmt = QSurfaceFormat.defaultFormat()
        fmt.setAlphaBufferSize(8)
        self.setFormat(fmt)
        self.setUpdateBehavior(QOpenGLWidget.UpdateBehavior.PartialUpdate)
        self._frameReady.connect(self._on_frame_ready, Qt.ConnectionType.QueuedConnection)

    def is_gl_ready(self) -> bool:
        return (
            self._render_ctx is not None
            and not self._destroyed_flag
            and not self._shutting_down
            and not self._gl_failed
        )

    def _on_frame_ready(self) -> None:
        if self._destroyed_flag or self._shutting_down or not self._render_ctx:
            return
        try:
            flags = int(self._mpv.lib.mpv_render_context_update(self._render_ctx))
        except Exception:
            return
        if flags & MPV_RENDER_UPDATE_FRAME:
            self.update()

    def _free_render_context(self, *, make_current: bool) -> None:
        ctx = self._render_ctx
        if ctx is None:
            return
        if make_current:
            try:
                self.makeCurrent()
            except Exception:
                pass
        try:
            try:
                self._mpv.lib.mpv_render_context_set_update_callback(
                    ctx, RENDER_UPDATE_CB(0), None
                )
            except Exception:
                pass
            try:
                self._mpv.lib.mpv_render_context_free(ctx)
            except Exception:
                pass
        finally:
            self._render_ctx = None
            if make_current:
                try:
                    self.doneCurrent()
                except Exception:
                    pass

    def initializeGL(self) -> None:
        if self._shutting_down or self._mpv.handle is None:
            return

        if self._render_ctx is not None:
            self._free_render_context(make_current=False)

        def _get_proc_address(_ctx, name_bytes: bytes) -> int:
            try:
                glctx = QOpenGLContext.currentContext()
                if glctx is None:
                    return 0
                # PySide6 getProcAddress accepts bytes / QByteArray and returns int or VoidPtr
                addr = None
                try:
                    addr = glctx.getProcAddress(name_bytes)
                except TypeError:
                    try:
                        addr = glctx.getProcAddress(name_bytes.decode("utf-8"))
                    except Exception:
                        addr = None
                if not addr:
                    return 0
                try:
                    return int(addr)
                except (TypeError, ValueError):
                    return ctypes.cast(addr, ctypes.c_void_p).value or 0
            except Exception:
                return 0

        def _render_update(_ctx) -> None:
            try:
                if not self._destroyed_flag and not self._shutting_down:
                    self._frameReady.emit()
            except Exception:
                pass

        try:
            self._get_proc_cb = GET_PROC_ADDR_CB(_get_proc_address)
            self._update_cb = RENDER_UPDATE_CB(_render_update)

            gl_init = MpvOpenGLInitParams(
                get_proc_address=self._get_proc_cb,
                get_proc_address_ctx=None,
                extra_exts=None,
            )
            api_type_buf = ctypes.create_string_buffer(MPV_RENDER_API_TYPE_OPENGL)
            param_list = [
                MpvRenderParam(MPV_RENDER_PARAM_API_TYPE, ctypes.cast(api_type_buf, ctypes.c_void_p)),
                MpvRenderParam(
                    MPV_RENDER_PARAM_OPENGL_INIT_PARAMS,
                    ctypes.cast(ctypes.byref(gl_init), ctypes.c_void_p),
                ),
            ]
            native_disp = _get_native_display_param()
            if native_disp is not None:
                param_type, disp_ptr = native_disp
                param_list.append(MpvRenderParam(param_type, disp_ptr))
            param_list.append(MpvRenderParam(MPV_RENDER_PARAM_INVALID, None))
            params = (MpvRenderParam * len(param_list))(*param_list)

            ctx_ptr = ctypes.c_void_p()
            err = int(self._mpv.lib.mpv_render_context_create(ctypes.byref(ctx_ptr), self._mpv.handle, params))
            if err < 0 and native_disp is not None:
                _LOG.warning(
                    "mpv_render_context_create with native display failed (%d); retrying without display handle",
                    err,
                )
                fallback_params = (MpvRenderParam * 3)(
                    MpvRenderParam(MPV_RENDER_PARAM_API_TYPE, ctypes.cast(api_type_buf, ctypes.c_void_p)),
                    MpvRenderParam(
                        MPV_RENDER_PARAM_OPENGL_INIT_PARAMS,
                        ctypes.cast(ctypes.byref(gl_init), ctypes.c_void_p),
                    ),
                    MpvRenderParam(MPV_RENDER_PARAM_INVALID, None),
                )
                ctx_ptr = ctypes.c_void_p()
                err = int(
                    self._mpv.lib.mpv_render_context_create(
                        ctypes.byref(ctx_ptr), self._mpv.handle, fallback_params
                    )
                )
            if err < 0:
                msg = f"mpv_render_context_create failed ({err}): {self._mpv.error_string(err)}"
                _LOG.error(msg)
                self._render_ctx = None
                self._gl_failed = True
                self._gl_error_msg = msg
                self.glError.emit(msg)
                return

            self._render_ctx = ctx_ptr
            self._destroyed_flag = False
            self._gl_failed = False
            self._gl_error_msg = ""
            self._mpv.lib.mpv_render_context_set_update_callback(self._render_ctx, self._update_cb, None)

            ctx = self.context()
            if self._connected_gl_ctx is not None and self._connected_gl_ctx is not ctx:
                try:
                    self._connected_gl_ctx.aboutToBeDestroyed.disconnect(self.release_gl_context)
                except Exception:
                    pass
                self._connected_gl_ctx = None
            if ctx is not None and ctx is not self._connected_gl_ctx:
                try:
                    ctx.aboutToBeDestroyed.disconnect(self.release_gl_context)
                except Exception:
                    pass
                ctx.aboutToBeDestroyed.connect(self.release_gl_context)
                self._connected_gl_ctx = ctx
            self.glReady.emit()
        except Exception as exc:
            msg = f"initializeGL failed: {exc}"
            _LOG.exception(msg)
            self._render_ctx = None
            self._gl_failed = True
            self._gl_error_msg = msg
            try:
                self.glError.emit(msg)
            except Exception:
                pass

    def paintGL(self) -> None:
        glctx = QOpenGLContext.currentContext()
        if glctx is not None:
            funcs = glctx.functions()
            funcs.glClearColor(0.0, 0.0, 0.0, 1.0)
            funcs.glClear(0x00004000)  # GL_COLOR_BUFFER_BIT

        if not self._render_ctx or self._destroyed_flag or self._shutting_down or self._gl_failed:
            return

        try:
            self._mpv.lib.mpv_render_context_update(self._render_ctx)
        except Exception:
            pass

        dpr = self.devicePixelRatioF()
        w = max(1, int(round(self.width() * dpr)))
        h = max(1, int(round(self.height() * dpr)))

        fbo = MpvOpenGLFBO(fbo=int(self.defaultFramebufferObject()), w=w, h=h, internal_format=0)
        flip_y = ctypes.c_int(1)
        block_target = ctypes.c_int(0)
        params = (MpvRenderParam * 4)(
            MpvRenderParam(MPV_RENDER_PARAM_OPENGL_FBO, ctypes.cast(ctypes.byref(fbo), ctypes.c_void_p)),
            MpvRenderParam(MPV_RENDER_PARAM_FLIP_Y, ctypes.cast(ctypes.byref(flip_y), ctypes.c_void_p)),
            MpvRenderParam(MPV_RENDER_PARAM_BLOCK_FOR_TARGET_TIME, ctypes.cast(ctypes.byref(block_target), ctypes.c_void_p)),
            MpvRenderParam(MPV_RENDER_PARAM_INVALID, None),
        )
        try:
            self._mpv.lib.mpv_render_context_render(self._render_ctx, params)
            self._mpv.lib.mpv_render_context_report_swap(self._render_ctx)
        except Exception as exc:
            _LOG.error("mpv_render_context_render failed: %s", exc)

    def release_gl_context(self) -> None:
        if self._destroyed_flag and self._render_ctx is None:
            return
        self._destroyed_flag = True
        if self._connected_gl_ctx is not None:
            try:
                self._connected_gl_ctx.aboutToBeDestroyed.disconnect(self.release_gl_context)
            except Exception:
                pass
            self._connected_gl_ctx = None
        self._free_render_context(make_current=True)

    def shutdown_gl(self) -> None:
        self._shutting_down = True
        self.release_gl_context()


class LibMpvBackend(MediaBackend):
    """Full-featured PotPlayer media backend powered by libmpv."""

    backend_id = "mpv"
    display_name = "libmpv (OpenGL)"

    def __init__(self, parent=None, hwdec: str = "auto-safe", volume_max: int = 200) -> None:
        super().__init__()
        self.init_signals()
        # libmpv requires C numeric locale
        try:
            locale.setlocale(locale.LC_NUMERIC, "C")
        except locale.Error:
            pass

        lib, _ = find_and_load_libmpv()
        if lib is None:
            raise RuntimeError("libmpv shared library is not available")

        self._mpv = LibMpvHandle(lib)
        self._configure_initial_options(hwdec=hwdec, volume_max=volume_max)
        self._mpv.initialize()

        self._widget = MpvOpenGLWidget(self._mpv, parent=parent)
        self._widget.glReady.connect(self._flush_deferred_load, Qt.ConnectionType.QueuedConnection)
        self._widget.glError.connect(self._on_gl_error, Qt.ConnectionType.QueuedConnection)
        self._current_path: str = ""
        self._deferred_load: Optional[tuple[str, float, bool, float]] = None
        self._position: float = 0.0
        self._duration: float = 0.0
        self._paused: bool = False
        self._idle: bool = True
        self._ab_a: float | None = None
        self._ab_b: float | None = None
        self._tracks: list[TrackInfo] = []
        self._chapters: list[ChapterInfo] = []
        self._lifecycle_lock = threading.RLock()
        self._shutting_down: bool = False
        self._stop_event = threading.Event()
        self._pending_start_time: float = 0.0
        self._pending_paused: bool = False
        self._recording_path: str = ""
        self._last_emitted_video_size: tuple[int, int] = (0, 0)
        self._has_real_video: bool = False
        self._audio_exclusive: bool = False
        self._audio_passthrough: bool = False
        self._audio_bit_perfect: bool = False
        self._stats_polling_enabled: bool = False
        self._cached_disk_path: str = ""
        self._cached_file_size: int = 0
        self._cached_flac_bps: int = 0

        self._register_observers()
        self._event_thread = threading.Thread(target=self._event_loop, name="libmpv-events", daemon=True)
        self._event_thread.start()

        # Throttled telemetry refresher: only runs while live Tab OSD is actually visible
        self._stats_timer = QTimer(self._widget)
        self._stats_timer.setInterval(400)
        self._stats_timer.timeout.connect(self._emit_stats)

    def _configure_initial_options(self, hwdec: str, volume_max: int) -> None:
        opts = {
            "vo": "libmpv",
            "keep-open": "no",
            "idle": "yes",
            "osc": "no",
            "osd-level": "0",
            "input-default-bindings": "no",
            "input-vo-keyboard": "no",
            "hwdec": hwdec or "auto-safe",
            "hwdec-codecs": "all",
            "vd-lavc-dr": "yes",
            "vd-lavc-threads": "0",
            "fbo-format": "rgba16f",
            "dither-depth": "auto",
            "scale": "spline36",
            "cscale": "spline36",
            "dscale": "mitchell",
            "correct-downscaling": "yes",
            "linear-downscaling": "yes",
            "sigmoid-upscaling": "yes",
            "tone-mapping": "bt.2446a",
            "gamut-mapping-mode": "perceptual",
            "hdr-compute-peak": "yes",
            "volume-max": str(max(100, int(volume_max))),
            "sub-auto": "fuzzy",
            "sub-file-paths": "subs:subtitles:Subtitles:Subs",
            "audio-pitch-correction": "yes",
            "audio-channels": "auto-safe",
            "gapless-audio": "yes",
            "replaygain": "no",
            "audio-resample-cutoff": "0.96",
            "demuxer-max-bytes": "400MiB",
            "demuxer-max-back-bytes": "150MiB",
            "ytdl": "yes",
            "screenshot-format": "png",
        }
        for k, v in opts.items():
            self._mpv.set_option(k, v)

    def _register_observers(self) -> None:
        observed = (
            ("time-pos", MPV_FORMAT_DOUBLE),
            ("duration", MPV_FORMAT_DOUBLE),
            ("pause", MPV_FORMAT_FLAG),
            ("idle-active", MPV_FORMAT_FLAG),
            ("media-title", MPV_FORMAT_STRING),
            ("track-list/count", MPV_FORMAT_INT64),
            ("chapter-list/count", MPV_FORMAT_INT64),
            ("ab-loop-a", MPV_FORMAT_NONE),
            ("ab-loop-b", MPV_FORMAT_NONE),
        )
        for idx, (prop, fmt) in enumerate(observed, start=1):
            self._mpv.observe_property(prop, fmt, reply_id=idx)

    def _on_gl_error(self, msg: str) -> None:
        self.signals.errorOccurred.emit(msg)

    def _event_loop(self) -> None:
        lib = self._mpv.lib
        while not self._stop_event.is_set():
            with self._lifecycle_lock:
                if self._shutting_down or self._stop_event.is_set():
                    break
                handle = self._mpv.handle
                if not handle:
                    break
            try:
                ev_ptr = lib.mpv_wait_event(handle, 0.25)
            except Exception as exc:
                _LOG.error("mpv_wait_event failed: %s", exc)
                break
            if self._stop_event.is_set() or self._shutting_down:
                break
            if not ev_ptr:
                continue
            ev = ev_ptr.contents
            eid = ev.event_id
            if eid == MPV_EVENT_NONE:
                continue
            if eid == MPV_EVENT_SHUTDOWN:
                break
            with self._lifecycle_lock:
                if self._shutting_down or self._stop_event.is_set() or not self._mpv.handle:
                    break
                try:
                    self._dispatch_event(eid, ev)
                except Exception as exc:
                    _LOG.debug("libmpv event dispatch error (%s): %s", eid, exc)

    def _dispatch_event(self, eid: int, ev: Any) -> None:
        if eid == MPV_EVENT_FILE_LOADED:
            self._idle = False
            self._refresh_tracks_and_chapters()
            if self._pending_start_time > 0.0:
                t = self._pending_start_time
                self._pending_start_time = 0.0
                self.seek(t, exact=False)
            if self._pending_paused:
                self._pending_paused = False
                self.pause()
            self.signals.idleChanged.emit(False)
            self.signals.fileLoaded.emit(self._current_path)
            self._emit_video_size()
        elif eid == MPV_EVENT_VIDEO_RECONFIG:
            self._emit_video_size()
        elif eid == MPV_EVENT_END_FILE:
            reason_str = "stop"
            if ev.data:
                ef = ctypes.cast(ev.data, ctypes.POINTER(MpvEventEndFile)).contents
                if ef.reason == MPV_END_FILE_REASON_EOF:
                    reason_str = "eof"
                elif ef.reason == MPV_END_FILE_REASON_ERROR:
                    reason_str = "error"
                    self.signals.errorOccurred.emit(self._mpv.error_string(ef.error))
                elif ef.reason == MPV_END_FILE_REASON_STOP:
                    reason_str = "stop"
            self.signals.eofReached.emit(reason_str)
        elif eid == MPV_EVENT_PROPERTY_CHANGE and ev.data:
            prop = ctypes.cast(ev.data, ctypes.POINTER(MpvEventProperty)).contents
            name = prop.name.decode("utf-8", errors="replace") if prop.name else ""
            self._handle_property_event(name, prop.format, prop.data)

    def _handle_property_event(self, name: str, fmt: int, data_ptr: Any) -> None:
        if name == "time-pos" and fmt == MPV_FORMAT_DOUBLE and data_ptr:
            val = ctypes.cast(data_ptr, ctypes.POINTER(ctypes.c_double)).contents.value
            self._position = float(val)
            self.signals.positionChanged.emit(self._position)
        elif name == "duration" and fmt == MPV_FORMAT_DOUBLE and data_ptr:
            val = ctypes.cast(data_ptr, ctypes.POINTER(ctypes.c_double)).contents.value
            self._duration = max(0.0, float(val))
            self.signals.durationChanged.emit(self._duration)
        elif name == "pause" and fmt == MPV_FORMAT_FLAG and data_ptr:
            val = bool(ctypes.cast(data_ptr, ctypes.POINTER(ctypes.c_int)).contents.value)
            self._paused = val
            self.signals.pausedChanged.emit(val)
        elif name == "idle-active" and fmt == MPV_FORMAT_FLAG and data_ptr:
            val = bool(ctypes.cast(data_ptr, ctypes.POINTER(ctypes.c_int)).contents.value)
            self._idle = val
            self.signals.idleChanged.emit(val)
        elif name == "media-title" and fmt == MPV_FORMAT_STRING and data_ptr:
            cstr = ctypes.cast(data_ptr, ctypes.POINTER(ctypes.c_char_p)).contents.value
            if cstr:
                self.signals.mediaTitleChanged.emit(cstr.decode("utf-8", errors="replace"))
        elif name in ("track-list/count", "chapter-list/count"):
            self._refresh_tracks_and_chapters()
        elif name in ("ab-loop-a", "ab-loop-b"):
            self._ab_a = self._read_ab_point("ab-loop-a")
            self._ab_b = self._read_ab_point("ab-loop-b")
            self.signals.abLoopChanged.emit(self._ab_a, self._ab_b)

    def _read_ab_point(self, prop: str) -> float | None:
        raw = self._mpv.get_property_string(prop)
        if not raw or raw == "no":
            return None
        try:
            return float(raw)
        except ValueError:
            return None

    def _is_albumart_only(self) -> bool:
        """Return True when the active video track is only embedded cover art (e.g. FLAC/MP3)."""
        tracks_json = self._mpv.get_property_string("track-list")
        if not tracks_json:
            return False
        try:
            raw_list = json.loads(tracks_json)
            vtracks = [it for it in raw_list if it.get("type") == "video"]
            if not vtracks:
                return True
            selected = [it for it in vtracks if it.get("selected")]
            if selected:
                return all(bool(it.get("albumart", False)) for it in selected)
            return all(bool(it.get("albumart", False)) for it in vtracks)
        except Exception:
            return False

    def _emit_video_size(self) -> None:
        if self._is_albumart_only():
            self._has_real_video = False
            return
        w = self._mpv.get_property_int("video-out-params/dw", 0)
        h = self._mpv.get_property_int("video-out-params/dh", 0)
        if w > 0 and h > 0:
            rot = self._mpv.get_property_int("video-out-params/rotate", 0)
            if rot % 180 == 90:
                w, h = h, w
        else:
            w = self._mpv.get_property_int("dwidth", 0) or self._mpv.get_property_int("width", 0)
            h = self._mpv.get_property_int("dheight", 0) or self._mpv.get_property_int("height", 0)
        if w > 0 and h > 0:
            self._has_real_video = True
            if (w, h) != self._last_emitted_video_size:
                self._last_emitted_video_size = (w, h)
                self.signals.videoSizeChanged.emit(w, h)

    def _refresh_tracks_and_chapters(self) -> None:
        tracks_json = self._mpv.get_property_string("track-list")
        tracks: list[TrackInfo] = []
        if tracks_json:
            try:
                raw_list = json.loads(tracks_json)
                for item in raw_list:
                    kind = item.get("type")
                    if kind not in ("video", "audio", "sub"):
                        continue
                    tracks.append(
                        TrackInfo(
                            track_id=int(item.get("id", 0)),
                            kind=kind,
                            title=str(item.get("title") or ""),
                            lang=str(item.get("lang") or ""),
                            codec=str(item.get("codec") or ""),
                            selected=bool(item.get("selected", False)),
                            external=bool(item.get("external", False)),
                            default=bool(item.get("default", False)),
                            forced=bool(item.get("forced", False)),
                            channels=int(item.get("demux-channel-count") or 0),
                            sample_rate=int(item.get("demux-samplerate") or 0),
                            width=int(item.get("demux-w") or 0),
                            height=int(item.get("demux-h") or 0),
                        )
                    )
            except Exception:
                pass
        self._tracks = tracks
        self.signals.tracksChanged.emit(tracks)

        chapters_json = self._mpv.get_property_string("chapter-list")
        chapters: list[ChapterInfo] = []
        if chapters_json:
            try:
                raw_ch = json.loads(chapters_json)
                for idx, ch in enumerate(raw_ch):
                    start = float(ch.get("time", 0.0))
                    title = str(ch.get("title") or f"Chapter {idx + 1}")
                    chapters.append(ChapterInfo(index=idx, title=title, start_time=start))
                for i in range(len(chapters) - 1):
                    chapters[i].end_time = chapters[i + 1].start_time
                if chapters and self._duration > 0:
                    chapters[-1].end_time = self._duration
            except Exception:
                pass
        self._chapters = chapters
        self.signals.chaptersChanged.emit(chapters)

    def set_stats_polling_enabled(self, enabled: bool) -> None:
        self._stats_polling_enabled = bool(enabled)
        if self._stats_polling_enabled:
            if not self._stats_timer.isActive():
                self._stats_timer.start()
        else:
            self._stats_timer.stop()

    def _emit_stats(self) -> None:
        if not self._stats_polling_enabled or self._shutting_down or self._idle or not self._mpv.handle:
            return
        self.signals.statsUpdated.emit(self.get_stats())

    # ------------------------------------------------------------------
    # MediaBackend SPI Implementation
    # ------------------------------------------------------------------

    def video_widget(self) -> QOpenGLWidget:
        return self._widget

    def _flush_deferred_load(self) -> None:
        if self._deferred_load is not None:
            src, start_t, paused, end_t = self._deferred_load
            self._deferred_load = None
            self._execute_load(src, start_t, paused, end_t)

    def load(self, source: str, start_time: float = 0.0, paused: bool = False, end_time: float = 0.0) -> None:
        self._current_path = source
        self._position = 0.0
        self._duration = 0.0
        self._ab_a = None
        self._ab_b = None
        self._last_emitted_video_size = (0, 0)
        self._has_real_video = False
        self._cached_disk_path = ""
        self._cached_file_size = 0
        self._cached_flac_bps = 0
        if not self._widget.is_gl_ready():
            self._deferred_load = (source, start_time, paused, end_time)
            return
        self._deferred_load = None
        self._execute_load(source, start_time, paused, end_time)

    def _execute_load(self, source: str, start_time: float, paused: bool, end_time: float = 0.0) -> None:
        start_val = max(0.0, float(start_time))
        end_val = max(0.0, float(end_time))
        if end_val > start_val:
            # CUE track segment: enforce exact start/end bounds so EOF advances cleanly to next track
            self._pending_start_time = 0.0
            self._mpv.set_property_string("start", f"{start_val:.3f}")
            self._mpv.set_property_string("end", f"{end_val:.3f}")
        else:
            self._pending_start_time = start_val
            self._mpv.set_property_string("start", "none")
            self._mpv.set_property_string("end", "none")
        self._pending_paused = paused
        self._mpv.set_property_string("ab-loop-a", "no")
        self._mpv.set_property_string("ab-loop-b", "no")
        self._mpv.set_property_flag("pause", False)
        self._mpv.command("loadfile", source, "replace")

    def play(self) -> None:
        self._mpv.set_property_flag("pause", False)

    def pause(self) -> None:
        self._mpv.set_property_flag("pause", True)

    def toggle_pause(self) -> None:
        self._mpv.command("cycle", "pause")

    def stop(self) -> None:
        self._current_path = ""
        self._position = 0.0
        self._duration = 0.0
        self._last_emitted_video_size = (0, 0)
        self._has_real_video = False
        self._cached_disk_path = ""
        self._cached_file_size = 0
        self._cached_flac_bps = 0
        self._mpv.set_property_string("start", "none")
        self._mpv.set_property_string("end", "none")
        self._mpv.command("stop")
        self.signals.positionChanged.emit(0.0)
        self.signals.durationChanged.emit(0.0)
        self.signals.idleChanged.emit(True)

    def seek(self, seconds: float, exact: bool = False) -> None:
        target = max(0.0, float(seconds))
        mode = "absolute+exact" if exact else "absolute+keyframes"
        self._mpv.command_async("seek", f"{target:.3f}", mode)

    def seek_relative(self, delta_seconds: float, exact: bool = False) -> None:
        mode = "relative+exact" if exact else "relative+keyframes"
        self._mpv.command_async("seek", f"{float(delta_seconds):.3f}", mode)

    def frame_step(self) -> None:
        self._mpv.command("frame-step")

    def frame_back_step(self) -> None:
        self._mpv.command("frame-back-step")

    def set_speed(self, speed: float) -> None:
        clamped = max(MIN_SPEED, min(MAX_SPEED, float(speed)))
        self._mpv.set_property_double("speed", clamped)

    def set_volume(self, volume: int) -> None:
        self._mpv.set_property_double("volume", float(max(0, volume)))

    def set_mute(self, muted: bool) -> None:
        self._mpv.set_property_flag("mute", bool(muted))

    def set_hwdec(self, mode: str) -> None:
        self._mpv.set_property_string("hwdec", mode)

    def set_video_track(self, track_id: int | None) -> None:
        self._mpv.set_property_string("vid", "no" if track_id is None else str(track_id))
        self._refresh_tracks_and_chapters()

    def set_audio_track(self, track_id: int | None) -> None:
        self._mpv.set_property_string("aid", "no" if track_id is None else str(track_id))
        self._refresh_tracks_and_chapters()

    def set_subtitle_track(self, track_id: int | None) -> None:
        self._mpv.set_property_string("sid", "no" if track_id is None else str(track_id))
        self._refresh_tracks_and_chapters()

    def set_secondary_subtitle_track(self, track_id: int | None) -> None:
        self._mpv.set_property_string("secondary-sid", "no" if track_id is None else str(track_id))

    def add_external_subtitle(self, path: str) -> None:
        self._mpv.command("sub-add", path, "select")
        self._refresh_tracks_and_chapters()

    def apply_subtitle_state(self, state: SubtitleState, style_cfg: dict[str, Any]) -> None:
        self._mpv.set_property_flag("sub-visibility", bool(state.visible))
        self._mpv.set_property_double("sub-delay", float(state.delay_sec))
        self._mpv.set_property_double("sub-scale", max(0.2, min(4.0, float(state.scale))))
        self._mpv.set_property_int("sub-pos", max(0, min(100, int(state.pos_y))))

        font = style_cfg.get("font_family")
        if font:
            self._mpv.set_property_string("sub-font", str(font))
        if "font_size" in style_cfg:
            self._mpv.set_property_int("sub-font-size", int(style_cfg["font_size"]))
        if "font_bold" in style_cfg:
            self._mpv.set_property_flag("sub-bold", bool(style_cfg["font_bold"]))
        if "font_color" in style_cfg:
            self._mpv.set_property_string("sub-color", str(style_cfg["font_color"]))
        if "outline_color" in style_cfg:
            self._mpv.set_property_string("sub-border-color", str(style_cfg["outline_color"]))
        if "outline_size" in style_cfg:
            self._mpv.set_property_double("sub-border-size", float(style_cfg["outline_size"]))
        if "shadow_offset" in style_cfg:
            self._mpv.set_property_double("sub-shadow-offset", float(style_cfg["shadow_offset"]))
        if "auto_load" in style_cfg:
            self._mpv.set_property_string("sub-auto", "fuzzy" if bool(style_cfg["auto_load"]) else "no")
        if "codepage" in style_cfg:
            cp = str(style_cfg.get("codepage") or "auto").strip() or "auto"
            self._mpv.set_property_string("sub-codepage", cp)

    def apply_video_adjustments(self, adj: VideoAdjustments) -> None:
        self._mpv.set_property_int("brightness", max(-100, min(100, int(adj.brightness))))
        self._mpv.set_property_int("contrast", max(-100, min(100, int(adj.contrast))))
        self._mpv.set_property_int("saturation", max(-100, min(100, int(adj.saturation))))
        self._mpv.set_property_int("hue", max(-100, min(100, int(adj.hue))))
        self._mpv.set_property_int("gamma", max(-100, min(100, int(adj.gamma))))
        self._mpv.set_property_double("video-zoom", float(adj.zoom))
        self._mpv.set_property_double("video-scale-x", max(0.25, min(4.0, float(adj.scale_x))))
        self._mpv.set_property_double("video-scale-y", max(0.25, min(4.0, float(adj.scale_y))))
        self._mpv.set_property_double("video-pan-x", max(-1.0, min(1.0, float(adj.pan_x))))
        self._mpv.set_property_double("video-pan-y", max(-1.0, min(1.0, float(adj.pan_y))))
        self._mpv.set_property_int("video-rotate", int(adj.rotate) % 360)
        self._mpv.set_property_flag("deinterlace", bool(adj.deinterlace))

        if adj.aspect_ratio == "fill":
            self._mpv.set_property_string("keepaspect", "no")
            self._mpv.set_property_string("video-aspect-override", "-1")
        else:
            self._mpv.set_property_string("keepaspect", "yes")
            val = "-1" if adj.aspect_ratio in ("auto", "", "-1") else adj.aspect_ratio
            self._mpv.set_property_string("video-aspect-override", val)

        vf_str = build_lavfi_video_filters(adj)
        self._mpv.set_property_string("vf", vf_str)

    def apply_video_quality_settings(self, video_cfg: dict[str, Any]) -> None:
        """Apply live 4K/8K rendering profile, HDR tone-mapping, 10-bit pipeline & cache size."""
        profile = str(video_cfg.get("quality_profile", "high-quality")).lower()
        if profile == "fast":
            self._mpv.set_property_string("scale", "bilinear")
            self._mpv.set_property_string("cscale", "bilinear")
            self._mpv.set_property_string("dscale", "bilinear")
            self._mpv.set_property_flag("correct-downscaling", False)
            self._mpv.set_property_flag("linear-downscaling", False)
            self._mpv.set_property_flag("sigmoid-upscaling", False)
            self._mpv.set_property_flag("hdr-compute-peak", False)
        elif profile == "balanced":
            self._mpv.set_property_string("scale", "bicubic_fast")
            self._mpv.set_property_string("cscale", "bilinear")
            self._mpv.set_property_string("dscale", "mitchell")
            self._mpv.set_property_flag("correct-downscaling", True)
            self._mpv.set_property_flag("linear-downscaling", False)
            self._mpv.set_property_flag("sigmoid-upscaling", False)
            self._mpv.set_property_flag("hdr-compute-peak", True)
        else:
            self._mpv.set_property_string("scale", "spline36")
            self._mpv.set_property_string("cscale", "spline36")
            self._mpv.set_property_string("dscale", "mitchell")
            self._mpv.set_property_flag("correct-downscaling", True)
            self._mpv.set_property_flag("linear-downscaling", True)
            self._mpv.set_property_flag("sigmoid-upscaling", True)
            self._mpv.set_property_flag("hdr-compute-peak", True)

        tm = str(video_cfg.get("hdr_tone_mapping", "bt.2446a") or "bt.2446a")
        self._mpv.set_property_string("tone-mapping", tm)
        self._mpv.set_property_string("gamut-mapping-mode", "perceptual")

        deep10 = bool(video_cfg.get("deep_color_10bit", True))
        self._mpv.set_property_string("fbo-format", "rgba16f" if deep10 else "rgba8")
        self._mpv.set_property_string("dither-depth", "auto" if deep10 else "no")

        cache_mb = max(64, min(1024, int(video_cfg.get("demuxer_cache_mb", 400))))
        back_mb = max(32, min(256, cache_mb // 3))
        self._mpv.set_property_string("demuxer-max-bytes", f"{cache_mb}MiB")
        self._mpv.set_property_string("demuxer-max-back-bytes", f"{back_mb}MiB")

        threads = max(0, min(64, int(video_cfg.get("vd_lavc_threads", 0))))
        self._mpv.set_property_int("vd-lavc-threads", threads)
        self._mpv.set_property_string("hwdec-codecs", "all")

        shot_fmt = str(video_cfg.get("screenshot_format", "png") or "png").lower()
        if shot_fmt in ("png", "jpg", "jpeg", "webp"):
            self._mpv.set_property_string("screenshot-format", "jpg" if shot_fmt == "jpeg" else shot_fmt)
        shot_q = max(1, min(100, int(video_cfg.get("screenshot_quality", 95))))
        self._mpv.set_property_int("screenshot-jpeg-quality", shot_q)

    def set_gapless_audio(self, enabled: bool) -> None:
        self._mpv.set_property_string("gapless-audio", "yes" if enabled else "no")

    def get_audio_devices(self) -> list[tuple[str, str]]:
        devices: list[tuple[str, str]] = [("auto", "Auto (System Default)")]
        raw = self._mpv.get_property_string("audio-device-list")
        if not raw:
            return devices
        try:
            seen = {"auto"}
            for entry in json.loads(raw):
                name = str(entry.get("name") or "").strip()
                desc = str(entry.get("description") or name).strip()
                if name and name not in seen:
                    seen.add(name)
                    devices.append((name, f"{desc} [{name}]" if desc != name else name))
        except Exception:
            pass
        return devices

    def apply_audio_state(self, state: AudioState) -> None:
        self._audio_exclusive = bool(state.exclusive_mode)
        self._audio_passthrough = bool(state.spdif_passthrough)
        self._audio_bit_perfect = bool(state.bit_perfect)

        dev = (state.audio_device or "auto").strip() or "auto"
        self._mpv.set_property_string("audio-device", dev)
        self._mpv.set_property_flag("audio-exclusive", self._audio_exclusive)
        self._mpv.set_property_string(
            "audio-spdif",
            "ac3,eac3,dts,dts-hd,truehd" if self._audio_passthrough else "",
        )

        # Bit-Perfect / Bitstream Passthrough enforces 100% unity gain & bypasses software DSP
        eff_vol = 100.0 if (self._audio_bit_perfect or self._audio_passthrough) else float(max(0, state.volume))
        self._mpv.set_property_double("volume", eff_vol)
        self._mpv.set_property_flag("mute", bool(state.muted))
        self._mpv.set_property_double("audio-delay", float(state.delay_sec))
        self._mpv.set_property_flag(
            "audio-pitch-correction",
            False if self._audio_bit_perfect else bool(state.pitch_correction),
        )
        self._mpv.set_property_string("gapless-audio", "yes" if bool(state.gapless_audio) else "no")
        af_str = build_lavfi_audio_filters(state)
        self._mpv.set_property_string("af", af_str)

    def set_ab_loop(self, point_a: float | None, point_b: float | None) -> None:
        self._ab_a = point_a
        self._ab_b = point_b
        self._mpv.set_property_string("ab-loop-a", "no" if point_a is None else f"{point_a:.3f}")
        self._mpv.set_property_string("ab-loop-b", "no" if point_b is None else f"{point_b:.3f}")
        self.signals.abLoopChanged.emit(self._ab_a, self._ab_b)

    def capture_frame(self, out_path: str, include_subtitles: bool = False) -> bool:
        if self._idle:
            return False
        Path(out_path).parent.mkdir(parents=True, exist_ok=True)
        flag = "subtitles" if include_subtitles else "video"
        err = self._mpv.command("screenshot-to-file", out_path, flag)
        return err >= 0 and Path(out_path).is_file()

    def grab_frame_image(self) -> Optional[QImage]:
        if self._idle:
            return None
        try:
            return self._widget.grabFramebuffer()
        except Exception:
            return None

    def start_recording(self, out_path: str) -> bool:
        if self._idle or not self._mpv.handle:
            return False
        Path(out_path).parent.mkdir(parents=True, exist_ok=True)
        err = self._mpv.set_property_string("stream-record", out_path)
        if err >= 0:
            self._recording_path = out_path
            return True
        return False

    def stop_recording(self) -> str:
        saved = self._recording_path
        if self._mpv.handle:
            self._mpv.set_property_string("stream-record", "")
        self._recording_path = ""
        return saved

    def is_recording(self) -> bool:
        return bool(self._recording_path)

    def get_tracks(self) -> list[TrackInfo]:
        return list(self._tracks)

    def get_chapters(self) -> list[ChapterInfo]:
        return list(self._chapters)

    @staticmethod
    def _infer_audio_bit_depth(codec: str, sample_fmt: str) -> int:
        c = (codec or "").lower()
        f = (sample_fmt or "").lower()
        if c.startswith("dsd_"):
            return 1
        if "24" in c or "s24" in f:
            return 24
        if "32" in c or "s32" in f or "float" in f:
            return 32
        if "16" in c or "s16" in f:
            return 16
        if "64" in c or "double" in f:
            return 64
        return 0

    def _read_cached_disk_metadata(self, path: str, audio_codec: str) -> tuple[int, int]:
        """Cache file size & FLAC STREAMINFO bit depth per loaded media path to avoid repeated disk I/O."""
        if not path or "://" in path:
            return (0, 0)
        if path != self._cached_disk_path:
            fsize = 0
            if os.path.isfile(path):
                try:
                    fsize = os.path.getsize(path)
                except OSError:
                    fsize = 0
            flac_bps = read_flac_bit_depth(path) if path.lower().endswith(".flac") else 0
            self._cached_disk_path = path
            self._cached_file_size = fsize
            self._cached_flac_bps = flac_bps
        bps = self._cached_flac_bps if audio_codec.lower() == "flac" else 0
        return (self._cached_file_size, bps)

    def get_stats(self) -> MediaStats:
        path = self._current_path
        audio_codec = self._mpv.get_property_string("audio-codec-name") or ""
        audio_fmt = self._mpv.get_property_string("audio-params/format") or ""
        fsize, bit_depth = self._read_cached_disk_metadata(path, audio_codec)
        if bit_depth <= 0:
            bit_depth = self._infer_audio_bit_depth(audio_codec, audio_fmt)
        # Prefer actual source bit depth from track-list when available (e.g., 24-bit FLAC decoded into s32p)
        tracks_json = self._mpv.get_property_string("track-list")
        is_audio_only = not self._has_real_video
        if tracks_json:
            try:
                raw_tracks = json.loads(tracks_json)
                has_non_art_video = any(
                    t.get("type") == "video" and t.get("selected") and not t.get("albumart", False)
                    for t in raw_tracks
                )
                has_audio = any(t.get("type") == "audio" and t.get("selected") for t in raw_tracks)
                is_audio_only = bool(has_audio and not has_non_art_video)
                for t in raw_tracks:
                    if t.get("type") == "audio" and t.get("selected"):
                        bps = int(t.get("demux-bits-per-sample") or t.get("audio-bits") or 0)
                        if bps > 0:
                            bit_depth = bps
                        break
            except Exception:
                pass
        artist = (
            self._mpv.get_property_string("metadata/by-key/artist")
            or self._mpv.get_property_string("metadata/by-key/album_artist")
            or ""
        )
        album = self._mpv.get_property_string("metadata/by-key/album") or ""
        return MediaStats(
            path=path,
            filename=Path(path).name if path and "://" not in path else path,
            media_title=self._mpv.get_property_string("media-title") or "",
            media_artist=artist,
            media_album=album,
            file_size_bytes=fsize,
            container_format=self._mpv.get_property_string("file-format") or "",
            duration=self._duration,
            position=self._position,
            video_codec=self._mpv.get_property_string("video-codec-name") or self._mpv.get_property_string("video-format") or "",
            video_codec_desc=self._mpv.get_property_string("video-codec") or "",
            width=self._mpv.get_property_int("width", 0),
            height=self._mpv.get_property_int("height", 0),
            display_width=self._mpv.get_property_int("dwidth", 0),
            display_height=self._mpv.get_property_int("dheight", 0),
            fps=self._mpv.get_property_double("estimated-vf-fps", 0.0),
            container_fps=self._mpv.get_property_double("container-fps", 0.0),
            pixel_format=self._mpv.get_property_string("video-params/pixelformat") or "",
            color_space=self._mpv.get_property_string("video-params/colormatrix") or "",
            video_primaries=self._mpv.get_property_string("video-params/primaries") or "",
            video_gamma=self._mpv.get_property_string("video-params/gamma") or "",
            hwdec_current=self._mpv.get_property_string("hwdec-current") or "no",
            video_bitrate=int(self._mpv.get_property_double("video-bitrate", 0.0)),
            dropped_frames=self._mpv.get_property_int("frame-drop-count", 0),
            av_sync=self._mpv.get_property_double("avsync", 0.0),
            audio_codec=audio_codec,
            audio_codec_desc=self._mpv.get_property_string("audio-codec") or "",
            audio_format=audio_fmt,
            audio_bit_depth=bit_depth,
            audio_channels=self._mpv.get_property_int("audio-params/channel-count", 0),
            audio_channel_layout=self._mpv.get_property_string("audio-params/channels") or "",
            audio_sample_rate=self._mpv.get_property_int("audio-params/samplerate", 0),
            audio_bitrate=int(self._mpv.get_property_double("audio-bitrate", 0.0)),
            audio_exclusive=self._audio_exclusive,
            audio_passthrough=self._audio_passthrough,
            is_audio_only=is_audio_only,
            backend_name=f"libmpv {self._mpv.api_version_str()} (OpenGL)",
            speed=self._mpv.get_property_double("speed", 1.0),
            volume=self._mpv.get_property_double("volume", 100.0),
            muted=self._mpv.get_property_flag("mute", False),
            cache_duration=self._mpv.get_property_double("demuxer-cache-duration", 0.0),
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
        with self._lifecycle_lock:
            if self._shutting_down:
                return
            if self._recording_path:
                self.stop_recording()
            self._shutting_down = True
            self._stop_event.set()
            handle = self._mpv.handle

        self._stats_timer.stop()

        # Wake mpv_wait_event immediately so libmpv-events exits promptly
        if handle:
            try:
                self._mpv.wakeup()
            except Exception:
                pass

        # Release OpenGL render context while the mpv core handle is still alive
        self._widget.shutdown_gl()

        if self._event_thread.is_alive() and threading.current_thread() is not self._event_thread:
            if handle:
                try:
                    self._mpv.wakeup()
                except Exception:
                    pass
            self._event_thread.join(timeout=3.0)

        with self._lifecycle_lock:
            if self._event_thread.is_alive():
                _LOG.warning(
                    "libmpv-events thread still alive after 3.0s join; skipping mpv_terminate_destroy to prevent UAF"
                )
                return
            self._mpv.destroy()
