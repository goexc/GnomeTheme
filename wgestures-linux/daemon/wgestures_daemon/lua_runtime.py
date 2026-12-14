"""Embedded Lua 5.4 sandbox loaded dynamically via ctypes (system liblua-5.4.so).

Zero third-party pip dependencies (Architecture Lock L4).
Uses Lua's debug.sethook (wrapping C lua_sethook) with a non-longjmping ctypes
deadline probe so timeout errors unwind purely inside Lua C frames without ever
longjmp-ing across CPython/libffi frames.
"""

from __future__ import annotations

import ctypes
from dataclasses import dataclass
import logging
import subprocess
import threading
import time
from typing import Any, Callable

logger = logging.getLogger(__name__)

# Lua 5.4 C API constants
LUA_OK = 0
LUA_YIELD = 1
LUA_ERRRUN = 2
LUA_ERRSYNTAX = 3
LUA_ERRMEM = 4
LUA_ERRERR = 5

LUA_TNIL = 0
LUA_TBOOLEAN = 1
LUA_TLIGHTUSERDATA = 2
LUA_TNUMBER = 3
LUA_TSTRING = 4
LUA_TTABLE = 5
LUA_TFUNCTION = 6

LUA_C_FUNCTION = ctypes.CFUNCTYPE(ctypes.c_int, ctypes.c_void_p)

LIBRARY_CANDIDATES: tuple[str, ...] = (
    "liblua-5.4.so",
    "/usr/lib64/liblua-5.4.so",
    "liblua.so.5.4",
    "/usr/lib/x86_64-linux-gnu/liblua5.4.so.0",
    "liblua5.4.so",
    "liblua.so",
)

DEFAULT_TIMEOUT_SEC = 5.0

_BOOTSTRAP_LUA = """
local _sethook = debug.sethook
local _getregistry = debug.getregistry
local _load = load
local _pcall = pcall
local _error = error
local _type = type
local _tostring = tostring
local _check = __wg_check_timeout
local _raw_sleep = __wg_raw_sleep

__wg_check_timeout = nil
__wg_raw_sleep = nil

-- Hard sandbox: strip dangerous libraries from both _G and registry _LOADED/_PRELOAD
if _type(_getregistry) == "function" then
    local reg = _getregistry()
    if _type(reg) == "table" then
        local loaded = reg["_LOADED"]
        if _type(loaded) == "table" then
            if _type(loaded.package) == "table" then
                loaded.package.loadlib = nil
                loaded.package.searchers = nil
                loaded.package.preload = nil
            end
            if _type(loaded.os) == "table" then
                loaded.os.execute = nil
                loaded.os.exit = nil
                loaded.os.remove = nil
                loaded.os.rename = nil
                loaded.os.tmpname = nil
                loaded.os.getenv = nil
                loaded.os.setlocale = nil
            end
            loaded.io = nil
            loaded.os = nil
            loaded.package = nil
            loaded.debug = nil
        end
        local preload = reg["_PRELOAD"]
        if _type(preload) == "table" then
            preload.io = nil
            preload.os = nil
            preload.package = nil
            preload.debug = nil
        end
    end
end

if _type(package) == "table" then
    package.loadlib = nil
    package.searchers = nil
    package.preload = nil
end

if _type(os) == "table" then
    local safe_os = {
        clock = os.clock,
        difftime = os.difftime,
        time = os.time,
        date = os.date,
    }
    os.execute = nil
    os.exit = nil
    os.remove = nil
    os.rename = nil
    os.tmpname = nil
    os.getenv = nil
    os.setlocale = nil
    os = safe_os
end

io = nil
package = nil
debug = nil
dofile = nil
loadfile = nil
require = nil
collectgarbage = nil

-- Restrict load() to text chunks only (forbid binary bytecode loading)
load = function(chunk, chunkname, _mode, env)
    if env ~= nil then
        return _load(chunk, chunkname, "t", env)
    end
    return _load(chunk, chunkname, "t")
end

local function _timeout_hook()
    if _check() then
        _sethook(_timeout_hook, "", 1)
        _error("Lua script execution timed out", 0)
    end
end

WG.Sleep = function(ms)
    if _raw_sleep(ms) then
        _sethook(_timeout_hook, "", 1)
        _error("Lua script execution timed out", 0)
    end
end

return function(code, chunk_name)
    local fn, load_err = _load(code, chunk_name, "t")
    if not fn then
        return false, _tostring(load_err)
    end
    _sethook(_timeout_hook, "", 5000)
    local ok, res = _pcall(fn)
    _sethook()
    if not ok then
        return false, _tostring(res)
    end
    return true, res
end
"""


class LuaRuntimeError(RuntimeError):
    """Base error raised by the embedded Lua 5.4 runtime."""


class LuaRuntimeUnavailableError(LuaRuntimeError):
    """Raised when system liblua-5.4.so cannot be loaded."""


class LuaTimeoutError(LuaRuntimeError):
    """Raised when a Lua script exceeds its execution time limit."""


class _Lua54Bindings:
    """Bound ctypes wrapper around system liblua-5.4.so."""

    def __init__(self, lib: ctypes.CDLL, path: str) -> None:
        self.lib = lib
        self.path = path
        self._bind()

    def _bind(self) -> None:
        c = ctypes
        lib = self.lib

        lib.lua_version.argtypes = [c.c_void_p]
        lib.lua_version.restype = c.c_double

        lib.luaL_newstate.argtypes = []
        lib.luaL_newstate.restype = c.c_void_p

        lib.luaL_openlibs.argtypes = [c.c_void_p]
        lib.luaL_openlibs.restype = None

        lib.lua_close.argtypes = [c.c_void_p]
        lib.lua_close.restype = None

        lib.luaL_loadbufferx.argtypes = [c.c_void_p, c.c_void_p, c.c_size_t, c.c_char_p, c.c_char_p]
        lib.luaL_loadbufferx.restype = c.c_int

        lib.lua_pcallk.argtypes = [c.c_void_p, c.c_int, c.c_int, c.c_int, c.c_ssize_t, c.c_void_p]
        lib.lua_pcallk.restype = c.c_int

        lib.lua_gettop.argtypes = [c.c_void_p]
        lib.lua_gettop.restype = c.c_int

        lib.lua_settop.argtypes = [c.c_void_p, c.c_int]
        lib.lua_settop.restype = None

        lib.lua_absindex.argtypes = [c.c_void_p, c.c_int]
        lib.lua_absindex.restype = c.c_int

        lib.lua_type.argtypes = [c.c_void_p, c.c_int]
        lib.lua_type.restype = c.c_int

        lib.lua_tolstring.argtypes = [c.c_void_p, c.c_int, c.POINTER(c.c_size_t)]
        lib.lua_tolstring.restype = c.c_void_p

        lib.lua_tointegerx.argtypes = [c.c_void_p, c.c_int, c.POINTER(c.c_int)]
        lib.lua_tointegerx.restype = c.c_longlong

        lib.lua_tonumberx.argtypes = [c.c_void_p, c.c_int, c.POINTER(c.c_int)]
        lib.lua_tonumberx.restype = c.c_double

        lib.lua_toboolean.argtypes = [c.c_void_p, c.c_int]
        lib.lua_toboolean.restype = c.c_int

        lib.lua_pushnil.argtypes = [c.c_void_p]
        lib.lua_pushnil.restype = None

        lib.lua_pushboolean.argtypes = [c.c_void_p, c.c_int]
        lib.lua_pushboolean.restype = None

        lib.lua_pushinteger.argtypes = [c.c_void_p, c.c_longlong]
        lib.lua_pushinteger.restype = None

        lib.lua_pushnumber.argtypes = [c.c_void_p, c.c_double]
        lib.lua_pushnumber.restype = None

        lib.lua_pushlstring.argtypes = [c.c_void_p, c.c_void_p, c.c_size_t]
        lib.lua_pushlstring.restype = c.c_void_p

        lib.lua_pushvalue.argtypes = [c.c_void_p, c.c_int]
        lib.lua_pushvalue.restype = None

        lib.lua_pushcclosure.argtypes = [c.c_void_p, c.c_void_p, c.c_int]
        lib.lua_pushcclosure.restype = None

        lib.lua_createtable.argtypes = [c.c_void_p, c.c_int, c.c_int]
        lib.lua_createtable.restype = None

        lib.lua_setfield.argtypes = [c.c_void_p, c.c_int, c.c_char_p]
        lib.lua_setfield.restype = None

        lib.lua_getfield.argtypes = [c.c_void_p, c.c_int, c.c_char_p]
        lib.lua_getfield.restype = c.c_int

        lib.lua_setglobal.argtypes = [c.c_void_p, c.c_char_p]
        lib.lua_setglobal.restype = None

        lib.lua_getglobal.argtypes = [c.c_void_p, c.c_char_p]
        lib.lua_getglobal.restype = c.c_int

        lib.lua_rawgeti.argtypes = [c.c_void_p, c.c_int, c.c_longlong]
        lib.lua_rawgeti.restype = c.c_int

        lib.lua_rawlen.argtypes = [c.c_void_p, c.c_int]
        lib.lua_rawlen.restype = c.c_size_t

        lib.lua_checkstack.argtypes = [c.c_void_p, c.c_int]
        lib.lua_checkstack.restype = c.c_int

    def pop(self, state: int, count: int = 1) -> None:
        self.lib.lua_settop(state, -count - 1)

    def push_str(self, state: int, text: str) -> None:
        # Strip embedded NUL bytes and pass via c_void_p buffer so ctypes never raises ValueError
        data = text.replace("\x00", "").encode("utf-8", errors="replace")
        buf = ctypes.create_string_buffer(data, len(data)) if data else ctypes.create_string_buffer(1)
        self.lib.lua_pushlstring(state, ctypes.cast(buf, ctypes.c_void_p), len(data))

    def to_str(self, state: int, idx: int) -> str:
        length = ctypes.c_size_t(0)
        ptr = self.lib.lua_tolstring(state, idx, ctypes.byref(length))
        if not ptr:
            return ""
        raw = ctypes.string_at(ptr, length.value)
        return raw.decode("utf-8", errors="replace")

    def to_int(self, state: int, idx: int, default: int = 0) -> int:
        isnum = ctypes.c_int(0)
        val = int(self.lib.lua_tointegerx(state, idx, ctypes.byref(isnum)))
        if isnum.value:
            return val
        num = float(self.lib.lua_tonumberx(state, idx, ctypes.byref(isnum)))
        return int(num) if isnum.value else default

    def to_string_list(self, state: int, idx: int) -> list[str]:
        """Extract either a Lua sequence table of strings or a single string."""
        abs_idx = self.lib.lua_absindex(state, idx)
        t = self.lib.lua_type(state, abs_idx)
        if t == LUA_TSTRING:
            raw = self.to_str(state, abs_idx).strip()
            return [part.strip() for part in raw.split(",") if part.strip()] if raw else []
        if t != LUA_TTABLE:
            return []
        result: list[str] = []
        n = int(self.lib.lua_rawlen(state, abs_idx))
        for i in range(1, n + 1):
            if not self.lib.lua_checkstack(state, 2):
                break
            self.lib.lua_rawgeti(state, abs_idx, i)
            if self.lib.lua_type(state, -1) in (LUA_TSTRING, LUA_TNUMBER):
                s = self.to_str(state, -1)
                if s:
                    result.append(s)
            self.pop(state, 1)
        return result


_cached_bindings: _Lua54Bindings | None = None
_bindings_lock = threading.Lock()


def load_lua54_bindings(force_reload: bool = False) -> _Lua54Bindings:
    """Locate and bind system liblua-5.4.so; raises LuaRuntimeUnavailableError if absent."""
    global _cached_bindings
    with _bindings_lock:
        if _cached_bindings is not None and not force_reload:
            return _cached_bindings
        errors: list[str] = []
        for candidate in LIBRARY_CANDIDATES:
            try:
                lib = ctypes.CDLL(candidate)
            except OSError as exc:
                errors.append(f"{candidate}: {exc}")
                continue
            try:
                lib.lua_version.argtypes = [ctypes.c_void_p]
                lib.lua_version.restype = ctypes.c_double
                ver = float(lib.lua_version(None))
            except Exception as exc:
                errors.append(f"{candidate}: missing lua_version ({exc})")
                continue
            if not (504.0 <= ver < 505.0):
                errors.append(f"{candidate}: Lua version {ver} not in [504, 505)")
                continue
            _cached_bindings = _Lua54Bindings(lib, candidate)
            logger.info("Loaded Lua %.0f runtime from %s", ver, candidate)
            return _cached_bindings
        raise LuaRuntimeUnavailableError(
            "Unable to load system liblua-5.4.so (tried: " + "; ".join(errors) + ")"
        )


def is_lua54_available() -> bool:
    """Return True if system liblua-5.4.so can be loaded."""
    try:
        load_lua54_bindings()
        return True
    except LuaRuntimeUnavailableError:
        return False


@dataclass
class LuaHostBridge:
    """Host callbacks injected into a LuaSandbox as global WG.* and Context.* APIs."""

    send_keys: Callable[[str], None]
    hotkey: Callable[[list[str], list[str]], None]
    window_action: Callable[[str], bool]
    exec_cmd: Callable[[str], int]
    get_clipboard: Callable[[], str]
    set_clipboard: Callable[[str], bool]
    report_status: Callable[[str], None]
    activate_target_window: Callable[[], bool]


class LuaSandbox:
    """Persistent, thread-safe Lua 5.4 state with WG/Context API and watchdog timeout."""

    def __init__(
        self,
        *,
        timeout_sec: float = DEFAULT_TIMEOUT_SEC,
        bindings: _Lua54Bindings | None = None,
    ) -> None:
        self._b = bindings or load_lua54_bindings()
        self.timeout_sec = max(0.05, float(timeout_sec))
        self._lock = threading.Lock()
        self._state: int | None = None
        self._deadline: float = 0.0
        self._bridge: LuaHostBridge | None = None
        # Keep strong references to all CFUNCTYPE trampolines for lifetime of _state!
        self._callbacks: list[Any] = []
        self._init_state()

    @property
    def is_open(self) -> bool:
        return self._state is not None

    def _register_cfunc(self, fn: Callable[[int], int]) -> ctypes.c_void_p:
        cb = LUA_C_FUNCTION(fn)
        self._callbacks.append(cb)
        return ctypes.cast(cb, ctypes.c_void_p)

    def _init_state(self) -> None:
        L = self._b.lib.luaL_newstate()
        if not L:
            raise LuaRuntimeError("luaL_newstate() returned NULL")
        self._state = int(L)
        self._b.lib.luaL_openlibs(self._state)
        if not self._b.lib.lua_checkstack(self._state, 8):
            self.close()
            raise LuaRuntimeError("Lua stack overflow during sandbox initialization")

        # Register WG table (FEATURE_SPEC §4.1)
        self._b.lib.lua_createtable(self._state, 0, 16)
        wg_funcs: dict[str, Callable[[int], int]] = {
            "SendKeys": self._lua_send_keys,
            "HotKey": self._lua_hotkey,
            "WindowAction": self._lua_window_action,
            "Exec": self._lua_exec,
            "GetClipboard": self._lua_get_clipboard,
            "SetClipboard": self._lua_set_clipboard,
            "ReportStatus": self._lua_report_status,
        }
        for name, py_fn in wg_funcs.items():
            ptr = self._register_cfunc(py_fn)
            self._b.lib.lua_pushcclosure(self._state, ptr, 0)
            self._b.lib.lua_setfield(self._state, -2, name.encode("utf-8"))

        # Modifier constants on WG
        for cname, cval in (
            ("MOD_NONE", 0),
            ("MOD_WHEEL_UP", 1),
            ("MOD_WHEEL_DOWN", 2),
            ("MOD_MIDDLE", 4),
            ("MOD_LEFT", 8),
            ("MOD_RIGHT", 16),
            ("MOD_X1", 32),
            ("MOD_X2", 64),
        ):
            self._b.lib.lua_pushinteger(self._state, cval)
            self._b.lib.lua_setfield(self._state, -2, cname.encode("utf-8"))

        self._b.lib.lua_setglobal(self._state, b"WG")

        # Register temporary watchdog probes captured into bootstrap closure upvalues
        check_ptr = self._register_cfunc(self._lua_check_timeout)
        self._b.lib.lua_pushcclosure(self._state, check_ptr, 0)
        self._b.lib.lua_setglobal(self._state, b"__wg_check_timeout")

        sleep_ptr = self._register_cfunc(self._lua_raw_sleep)
        self._b.lib.lua_pushcclosure(self._state, sleep_ptr, 0)
        self._b.lib.lua_setglobal(self._state, b"__wg_raw_sleep")

        # Keep ActivateTargetWindow trampoline ready
        self._activate_ptr = self._register_cfunc(self._lua_activate_target)

        # Load & run bootstrap -> leaves protected runner function permanently at stack slot 1
        boot_bytes = _BOOTSTRAP_LUA.encode("utf-8")
        boot_buf = ctypes.create_string_buffer(boot_bytes, len(boot_bytes))
        rc = self._b.lib.luaL_loadbufferx(
            self._state, ctypes.cast(boot_buf, ctypes.c_void_p), len(boot_bytes), b"=@wg_bootstrap", b"t"
        )
        if rc != LUA_OK:
            err = self._b.to_str(self._state, -1)
            self.close()
            raise LuaRuntimeError(f"Failed to compile Lua bootstrap: {err}")

        rc = self._b.lib.lua_pcallk(self._state, 0, 1, 0, 0, None)
        if rc != LUA_OK:
            err = self._b.to_str(self._state, -1)
            self.close()
            raise LuaRuntimeError(f"Failed to initialize Lua bootstrap: {err}")

    def _update_context_table(self, ctx_data: dict[str, Any]) -> None:
        assert self._state is not None
        L = self._state
        if not self._b.lib.lua_checkstack(L, 4):
            raise LuaRuntimeError("Lua stack overflow while updating Context table")
        self._b.lib.lua_createtable(L, 0, 12)

        int_fields = (
            ("StartX", int(ctx_data.get("StartX", 0))),
            ("StartY", int(ctx_data.get("StartY", 0))),
            ("EndX", int(ctx_data.get("EndX", 0))),
            ("EndY", int(ctx_data.get("EndY", 0))),
            ("ProcId", int(ctx_data.get("ProcId", 0))),
            ("WinId", int(ctx_data.get("WinId", 0))),
            ("GestureButton", int(ctx_data.get("GestureButton", 0))),
            ("Modifier", int(ctx_data.get("Modifier", 0))),
        )
        for fname, fval in int_fields:
            self._b.lib.lua_pushinteger(L, fval)
            self._b.lib.lua_setfield(L, -2, fname.encode("utf-8"))

        for fname, fval in (
            ("AppId", str(ctx_data.get("AppId", ""))),
            ("Title", str(ctx_data.get("Title", ""))),
        ):
            self._b.push_str(L, fval)
            self._b.lib.lua_setfield(L, -2, fname.encode("utf-8"))

        self._b.lib.lua_pushcclosure(L, self._activate_ptr, 0)
        self._b.lib.lua_setfield(L, -2, b"ActivateTargetWindow")

        self._b.lib.lua_setglobal(L, b"Context")

        # Also expose Modifier top-level convenience global
        self._b.lib.lua_pushinteger(L, int(ctx_data.get("Modifier", 0)))
        self._b.lib.lua_setglobal(L, b"Modifier")

    def execute(
        self,
        code: str,
        *,
        chunk_name: str = "=script",
        context: dict[str, Any] | None = None,
        bridge: LuaHostBridge | None = None,
        timeout_sec: float | None = None,
    ) -> Any:
        """Execute Lua code inside this persistent state with timeout enforcement."""
        if not code or not code.strip():
            return None

        with self._lock:
            if self._state is None:
                raise LuaRuntimeError("LuaSandbox is closed")
            L = self._state
            self._bridge = bridge
            if context is not None:
                self._update_context_table(context)

            limit = self.timeout_sec if timeout_sec is None else max(0.05, float(timeout_sec))
            self._deadline = time.monotonic() + limit

            # Stack slot 1 holds the protected bootstrap runner function
            self._b.lib.lua_settop(L, 1)
            if not self._b.lib.lua_checkstack(L, 4):
                raise LuaRuntimeError("Lua stack overflow before script execution")
            self._b.lib.lua_pushvalue(L, 1)
            self._b.push_str(L, code)
            self._b.push_str(L, chunk_name)

            try:
                rc = self._b.lib.lua_pcallk(L, 2, 2, 0, 0, None)
                if rc != LUA_OK:
                    err = self._b.to_str(L, -1)
                    self._b.lib.lua_settop(L, 1)
                    if "timed out" in err.lower():
                        raise LuaTimeoutError(err)
                    raise LuaRuntimeError(err)

                ok = bool(self._b.lib.lua_toboolean(L, -2))
                res_type = self._b.lib.lua_type(L, -1)
                if not ok:
                    err = self._b.to_str(L, -1)
                    self._b.lib.lua_settop(L, 1)
                    if "timed out" in err.lower():
                        raise LuaTimeoutError(err)
                    raise LuaRuntimeError(err)

                py_res: Any
                if res_type == LUA_TNIL:
                    py_res = None
                elif res_type == LUA_TBOOLEAN:
                    py_res = bool(self._b.lib.lua_toboolean(L, -1))
                elif res_type == LUA_TNUMBER:
                    isnum = ctypes.c_int(0)
                    num = float(self._b.lib.lua_tonumberx(L, -1, ctypes.byref(isnum)))
                    py_res = int(num) if num.is_integer() else num
                elif res_type == LUA_TSTRING:
                    py_res = self._b.to_str(L, -1)
                else:
                    py_res = None

                self._b.lib.lua_settop(L, 1)
                return py_res
            finally:
                self._bridge = None

    def close(self) -> None:
        with self._lock:
            if self._state is not None:
                try:
                    self._b.lib.lua_close(self._state)
                finally:
                    self._state = None
                    self._callbacks.clear()

    def __del__(self) -> None:
        try:
            self.close()
        except Exception:
            pass

    # --- C-function callbacks (NEVER longjmp out of Python!) ---

    def _lua_check_timeout(self, L: int) -> int:
        timed_out = time.monotonic() > self._deadline
        self._b.lib.lua_pushboolean(L, 1 if timed_out else 0)
        return 1

    def _lua_raw_sleep(self, L: int) -> int:
        ms = max(0, self._b.to_int(L, 1, 0))
        end_time = time.monotonic() + (ms / 1000.0)
        while True:
            now = time.monotonic()
            if now > self._deadline:
                self._b.lib.lua_pushboolean(L, 1)
                return 1
            if now >= end_time:
                break
            chunk = min(0.05, end_time - now, max(0.0, self._deadline - now))
            if chunk > 0:
                time.sleep(chunk)
        self._b.lib.lua_pushboolean(L, 0)
        return 1

    def _lua_activate_target(self, L: int) -> int:
        ok = False
        if self._bridge is not None:
            try:
                ok = bool(self._bridge.activate_target_window())
            except Exception as exc:
                logger.warning("Context.ActivateTargetWindow failed: %s", exc)
        self._b.lib.lua_pushboolean(L, 1 if ok else 0)
        return 1

    def _lua_send_keys(self, L: int) -> int:
        seq = self._b.to_str(L, 1)
        if self._bridge is not None and seq:
            try:
                self._bridge.send_keys(seq)
            except Exception as exc:
                logger.warning("WG.SendKeys failed: %s", exc)
        return 0

    def _lua_hotkey(self, L: int) -> int:
        mods = self._b.to_string_list(L, 1)
        keys = self._b.to_string_list(L, 2)
        if self._bridge is not None:
            try:
                self._bridge.hotkey(mods, keys)
            except Exception as exc:
                logger.warning("WG.HotKey failed: %s", exc)
        return 0

    def _lua_window_action(self, L: int) -> int:
        op = self._b.to_str(L, 1)
        ok = False
        if self._bridge is not None and op:
            try:
                ok = bool(self._bridge.window_action(op))
            except Exception as exc:
                logger.warning("WG.WindowAction failed: %s", exc)
        self._b.lib.lua_pushboolean(L, 1 if ok else 0)
        return 1

    def _lua_exec(self, L: int) -> int:
        cmd = self._b.to_str(L, 1)
        rc = -1
        if cmd:
            if self._bridge is not None:
                try:
                    rc = int(self._bridge.exec_cmd(cmd))
                except Exception as exc:
                    logger.warning("WG.Exec failed: %s", exc)
            else:
                try:
                    subprocess.Popen(["/bin/bash", "-c", cmd], start_new_session=True)
                    rc = 0
                except OSError as exc:
                    logger.warning("WG.Exec fallback failed: %s", exc)
        self._b.lib.lua_pushinteger(L, rc)
        return 1

    def _lua_get_clipboard(self, L: int) -> int:
        text = ""
        if self._bridge is not None:
            try:
                text = str(self._bridge.get_clipboard() or "")
            except Exception as exc:
                logger.warning("WG.GetClipboard failed: %s", exc)
        self._b.push_str(L, text)
        return 1

    def _lua_set_clipboard(self, L: int) -> int:
        text = self._b.to_str(L, 1)
        ok = False
        if self._bridge is not None:
            try:
                ok = bool(self._bridge.set_clipboard(text))
            except Exception as exc:
                logger.warning("WG.SetClipboard failed: %s", exc)
        self._b.lib.lua_pushboolean(L, 1 if ok else 0)
        return 1

    def _lua_report_status(self, L: int) -> int:
        text = self._b.to_str(L, 1)
        if self._bridge is not None:
            try:
                self._bridge.report_status(text)
            except Exception as exc:
                logger.warning("WG.ReportStatus failed: %s", exc)
        return 0
