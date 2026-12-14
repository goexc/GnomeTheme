"""Zero-dependency ctypes bindings for libmpv (API v1 & v2) including OpenGL Render API."""

from __future__ import annotations

import ctypes
import ctypes.util
import os
from typing import Optional

# ---------------------------------------------------------------------------
# libmpv C constants (mpv/client.h, mpv/render.h, mpv/render_gl.h)
# ---------------------------------------------------------------------------

MPV_FORMAT_NONE = 0
MPV_FORMAT_STRING = 1
MPV_FORMAT_OSD_STRING = 2
MPV_FORMAT_FLAG = 3
MPV_FORMAT_INT64 = 4
MPV_FORMAT_DOUBLE = 5
MPV_FORMAT_NODE = 6

MPV_EVENT_NONE = 0
MPV_EVENT_SHUTDOWN = 1
MPV_EVENT_LOG_MESSAGE = 2
MPV_EVENT_GET_PROPERTY_REPLY = 3
MPV_EVENT_SET_PROPERTY_REPLY = 4
MPV_EVENT_COMMAND_REPLY = 5
MPV_EVENT_START_FILE = 6
MPV_EVENT_END_FILE = 7
MPV_EVENT_FILE_LOADED = 8
MPV_EVENT_IDLE = 11
MPV_EVENT_VIDEO_RECONFIG = 17
MPV_EVENT_AUDIO_RECONFIG = 18
MPV_EVENT_SEEK = 20
MPV_EVENT_PLAYBACK_RESTART = 21
MPV_EVENT_PROPERTY_CHANGE = 22
MPV_EVENT_QUEUE_OVERFLOW = 24

MPV_END_FILE_REASON_EOF = 0
MPV_END_FILE_REASON_STOP = 2
MPV_END_FILE_REASON_QUIT = 3
MPV_END_FILE_REASON_ERROR = 4
MPV_END_FILE_REASON_REDIRECT = 5

MPV_RENDER_PARAM_INVALID = 0
MPV_RENDER_PARAM_API_TYPE = 1
MPV_RENDER_PARAM_OPENGL_INIT_PARAMS = 2
MPV_RENDER_PARAM_OPENGL_FBO = 3
MPV_RENDER_PARAM_FLIP_Y = 4
MPV_RENDER_PARAM_DEPTH = 5
MPV_RENDER_PARAM_ICC_PROFILE = 6
MPV_RENDER_PARAM_AMBIENT_LIGHT = 7
MPV_RENDER_PARAM_X11_DISPLAY = 8
MPV_RENDER_PARAM_WL_DISPLAY = 9
MPV_RENDER_PARAM_ADVANCED_CONTROL = 10
MPV_RENDER_PARAM_NEXT_FRAME_INFO = 11
MPV_RENDER_PARAM_BLOCK_FOR_TARGET_TIME = 12
MPV_RENDER_PARAM_SKIP_RENDERING = 13

MPV_RENDER_API_TYPE_OPENGL = b"opengl"

MPV_RENDER_UPDATE_FRAME = 1


# ---------------------------------------------------------------------------
# C Structures
# ---------------------------------------------------------------------------

class MpvEvent(ctypes.Structure):
    _fields_ = [
        ("event_id", ctypes.c_int),
        ("error", ctypes.c_int),
        ("reply_userdata", ctypes.c_uint64),
        ("data", ctypes.c_void_p),
    ]


class MpvEventProperty(ctypes.Structure):
    _fields_ = [
        ("name", ctypes.c_char_p),
        ("format", ctypes.c_int),
        ("data", ctypes.c_void_p),
    ]


class MpvEventEndFile(ctypes.Structure):
    _fields_ = [
        ("reason", ctypes.c_int),
        ("error", ctypes.c_int),
        ("playlist_entry_id", ctypes.c_int64),
        ("playlist_insert_id", ctypes.c_int64),
        ("playlist_insert_num_entries", ctypes.c_int),
    ]


class MpvRenderParam(ctypes.Structure):
    _fields_ = [
        ("type", ctypes.c_int),
        ("data", ctypes.c_void_p),
    ]


class MpvOpenGLFBO(ctypes.Structure):
    _fields_ = [
        ("fbo", ctypes.c_int),
        ("w", ctypes.c_int),
        ("h", ctypes.c_int),
        ("internal_format", ctypes.c_int),
    ]


GET_PROC_ADDR_CB = ctypes.CFUNCTYPE(ctypes.c_void_p, ctypes.c_void_p, ctypes.c_char_p)
RENDER_UPDATE_CB = ctypes.CFUNCTYPE(None, ctypes.c_void_p)
WAKEUP_CB = ctypes.CFUNCTYPE(None, ctypes.c_void_p)


class MpvOpenGLInitParams(ctypes.Structure):
    # Extra trailing NULL pointer is ABI-safe across both libmpv v1 (extra_exts) and v2.
    _fields_ = [
        ("get_proc_address", GET_PROC_ADDR_CB),
        ("get_proc_address_ctx", ctypes.c_void_p),
        ("extra_exts", ctypes.c_char_p),
    ]


# ---------------------------------------------------------------------------
# Dynamic Library Loader
# ---------------------------------------------------------------------------

_LIB_CACHE: Optional[ctypes.CDLL] = None
_LIB_PATH: str = ""

_CANDIDATE_NAMES = (
    "libmpv.so.2",
    "libmpv.so.1",
    "libmpv.so",
    "/usr/lib64/libmpv.so.2",
    "/usr/lib64/libmpv.so.1",
    "/usr/lib/x86_64-linux-gnu/libmpv.so.2",
    "/usr/lib/x86_64-linux-gnu/libmpv.so.1",
    "/usr/lib/aarch64-linux-gnu/libmpv.so.2",
    "/usr/local/lib/libmpv.so.2",
    "libmpv-2.dll",
    "mpv-2.dll",
    "mpv-1.dll",
)


def find_and_load_libmpv() -> tuple[Optional[ctypes.CDLL], str]:
    """Locate and bind libmpv symbols once per process."""
    global _LIB_CACHE, _LIB_PATH
    if _LIB_CACHE is not None:
        return _LIB_CACHE, _LIB_PATH

    candidates: list[str] = []
    env_override = os.environ.get("POTPLAYER_LIBMPV")
    if env_override:
        candidates.append(env_override)
    found = ctypes.util.find_library("mpv")
    if found:
        candidates.append(found)
    candidates.extend(_CANDIDATE_NAMES)

    for name in candidates:
        try:
            lib = ctypes.CDLL(name)
            _bind_symbols(lib)
            _LIB_CACHE = lib
            _LIB_PATH = name
            return lib, name
        except OSError:
            continue
    return None, ""


def _bind_symbols(lib: ctypes.CDLL) -> None:
    lib.mpv_client_api_version.restype = ctypes.c_ulong
    lib.mpv_client_api_version.argtypes = []

    lib.mpv_error_string.restype = ctypes.c_char_p
    lib.mpv_error_string.argtypes = [ctypes.c_int]

    lib.mpv_free.restype = None
    lib.mpv_free.argtypes = [ctypes.c_void_p]

    lib.mpv_create.restype = ctypes.c_void_p
    lib.mpv_create.argtypes = []

    lib.mpv_initialize.restype = ctypes.c_int
    lib.mpv_initialize.argtypes = [ctypes.c_void_p]

    lib.mpv_terminate_destroy.restype = None
    lib.mpv_terminate_destroy.argtypes = [ctypes.c_void_p]

    lib.mpv_set_option_string.restype = ctypes.c_int
    lib.mpv_set_option_string.argtypes = [ctypes.c_void_p, ctypes.c_char_p, ctypes.c_char_p]

    lib.mpv_command.restype = ctypes.c_int
    lib.mpv_command.argtypes = [ctypes.c_void_p, ctypes.POINTER(ctypes.c_char_p)]

    lib.mpv_command_async.restype = ctypes.c_int
    lib.mpv_command_async.argtypes = [ctypes.c_void_p, ctypes.c_uint64, ctypes.POINTER(ctypes.c_char_p)]

    lib.mpv_set_property_string.restype = ctypes.c_int
    lib.mpv_set_property_string.argtypes = [ctypes.c_void_p, ctypes.c_char_p, ctypes.c_char_p]

    lib.mpv_set_property.restype = ctypes.c_int
    lib.mpv_set_property.argtypes = [ctypes.c_void_p, ctypes.c_char_p, ctypes.c_int, ctypes.c_void_p]

    lib.mpv_get_property_string.restype = ctypes.c_void_p
    lib.mpv_get_property_string.argtypes = [ctypes.c_void_p, ctypes.c_char_p]

    lib.mpv_get_property.restype = ctypes.c_int
    lib.mpv_get_property.argtypes = [ctypes.c_void_p, ctypes.c_char_p, ctypes.c_int, ctypes.c_void_p]

    lib.mpv_observe_property.restype = ctypes.c_int
    lib.mpv_observe_property.argtypes = [ctypes.c_void_p, ctypes.c_uint64, ctypes.c_char_p, ctypes.c_int]

    lib.mpv_wait_event.restype = ctypes.POINTER(MpvEvent)
    lib.mpv_wait_event.argtypes = [ctypes.c_void_p, ctypes.c_double]

    lib.mpv_wakeup.restype = None
    lib.mpv_wakeup.argtypes = [ctypes.c_void_p]

    # Render API
    lib.mpv_render_context_create.restype = ctypes.c_int
    lib.mpv_render_context_create.argtypes = [
        ctypes.POINTER(ctypes.c_void_p),
        ctypes.c_void_p,
        ctypes.POINTER(MpvRenderParam),
    ]

    lib.mpv_render_context_set_update_callback.restype = None
    lib.mpv_render_context_set_update_callback.argtypes = [
        ctypes.c_void_p,
        RENDER_UPDATE_CB,
        ctypes.c_void_p,
    ]

    lib.mpv_render_context_update.restype = ctypes.c_uint64
    lib.mpv_render_context_update.argtypes = [ctypes.c_void_p]

    lib.mpv_render_context_render.restype = ctypes.c_int
    lib.mpv_render_context_render.argtypes = [ctypes.c_void_p, ctypes.POINTER(MpvRenderParam)]

    lib.mpv_render_context_report_swap.restype = None
    lib.mpv_render_context_report_swap.argtypes = [ctypes.c_void_p]

    lib.mpv_render_context_free.restype = None
    lib.mpv_render_context_free.argtypes = [ctypes.c_void_p]


class LibMpvHandle:
    """Ergonomic, memory-safe wrapper around a libmpv handle."""

    def __init__(self, lib: ctypes.CDLL) -> None:
        self.lib = lib
        self.handle = lib.mpv_create()
        if not self.handle:
            raise RuntimeError("mpv_create() returned NULL (ensure LC_NUMERIC=C is set)")

    def api_version_str(self) -> str:
        ver = int(self.lib.mpv_client_api_version())
        major = ver >> 16
        minor = ver & 0xFFFF
        return f"{major}.{minor}"

    def set_option(self, name: str, value: str) -> int:
        if not self.handle:
            return -1
        return int(self.lib.mpv_set_option_string(self.handle, name.encode("utf-8"), value.encode("utf-8")))

    def initialize(self) -> None:
        err = int(self.lib.mpv_initialize(self.handle))
        if err < 0:
            msg = self.error_string(err)
            raise RuntimeError(f"mpv_initialize failed ({err}): {msg}")

    def error_string(self, code: int) -> str:
        raw = self.lib.mpv_error_string(code)
        return raw.decode("utf-8", errors="replace") if raw else str(code)

    def command(self, *args: str) -> int:
        if not self.handle:
            return -1
        encoded = [a.encode("utf-8") for a in args]
        arr = (ctypes.c_char_p * (len(encoded) + 1))(*encoded, None)
        return int(self.lib.mpv_command(self.handle, arr))

    def command_async(self, *args: str, userdata: int = 0) -> int:
        if not self.handle:
            return -1
        encoded = [a.encode("utf-8") for a in args]
        arr = (ctypes.c_char_p * (len(encoded) + 1))(*encoded, None)
        return int(self.lib.mpv_command_async(self.handle, userdata, arr))

    def set_property_string(self, name: str, value: str) -> int:
        if not self.handle:
            return -1
        return int(self.lib.mpv_set_property_string(self.handle, name.encode("utf-8"), value.encode("utf-8")))

    def set_property_double(self, name: str, value: float) -> int:
        if not self.handle:
            return -1
        v = ctypes.c_double(float(value))
        return int(self.lib.mpv_set_property(self.handle, name.encode("utf-8"), MPV_FORMAT_DOUBLE, ctypes.byref(v)))

    def set_property_int(self, name: str, value: int) -> int:
        if not self.handle:
            return -1
        v = ctypes.c_int64(int(value))
        return int(self.lib.mpv_set_property(self.handle, name.encode("utf-8"), MPV_FORMAT_INT64, ctypes.byref(v)))

    def set_property_flag(self, name: str, value: bool) -> int:
        if not self.handle:
            return -1
        v = ctypes.c_int(1 if value else 0)
        return int(self.lib.mpv_set_property(self.handle, name.encode("utf-8"), MPV_FORMAT_FLAG, ctypes.byref(v)))

    def get_property_string(self, name: str) -> Optional[str]:
        if not self.handle:
            return None
        ptr = self.lib.mpv_get_property_string(self.handle, name.encode("utf-8"))
        if not ptr:
            return None
        try:
            return ctypes.string_at(ptr).decode("utf-8", errors="replace")
        finally:
            self.lib.mpv_free(ptr)

    def get_property_double(self, name: str, default: float = 0.0) -> float:
        if not self.handle:
            return default
        v = ctypes.c_double(0.0)
        err = int(self.lib.mpv_get_property(self.handle, name.encode("utf-8"), MPV_FORMAT_DOUBLE, ctypes.byref(v)))
        return float(v.value) if err >= 0 else default

    def get_property_int(self, name: str, default: int = 0) -> int:
        if not self.handle:
            return default
        v = ctypes.c_int64(0)
        err = int(self.lib.mpv_get_property(self.handle, name.encode("utf-8"), MPV_FORMAT_INT64, ctypes.byref(v)))
        return int(v.value) if err >= 0 else default

    def get_property_flag(self, name: str, default: bool = False) -> bool:
        if not self.handle:
            return default
        v = ctypes.c_int(0)
        err = int(self.lib.mpv_get_property(self.handle, name.encode("utf-8"), MPV_FORMAT_FLAG, ctypes.byref(v)))
        return bool(v.value) if err >= 0 else default

    def observe_property(self, name: str, fmt: int, reply_id: int = 0) -> int:
        if not self.handle:
            return -1
        return int(self.lib.mpv_observe_property(self.handle, reply_id, name.encode("utf-8"), fmt))

    def wakeup(self) -> None:
        if self.handle:
            self.lib.mpv_wakeup(self.handle)

    def destroy(self) -> None:
        if self.handle:
            h = self.handle
            self.handle = None
            self.lib.mpv_terminate_destroy(h)
