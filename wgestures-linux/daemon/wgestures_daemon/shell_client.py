"""ShellBridge clients for Frozen Contract 2 (GNOME D-Bus, Unix NDJSON socket, and Mock)."""

from __future__ import annotations

from abc import ABC, abstractmethod
from collections.abc import Mapping
import json
import logging
import os
from pathlib import Path
import queue
import socket
import threading
from typing import Any, Callable

try:
    from gi.repository import Gio, GLib  # type: ignore[import-not-found]
except Exception:  # pragma: no cover - optional on non-Linux dev hosts
    Gio = None  # type: ignore[assignment]
    GLib = None  # type: ignore[assignment]

from .context_matcher import WindowContext

logger = logging.getLogger(__name__)

SHELL_BUS_NAME = "org.wgestures.ShellBridge"
SHELL_OBJECT_PATH = "/org/wgestures/ShellBridge"
SHELL_INTERFACE_NAME = "org.wgestures.ShellBridge"

DEFAULT_DBUS_TIMEOUT_MS = 1500
HOT_PATH_DBUS_TIMEOUT_MS = 250
PICK_WINDOW_TIMEOUT_MS = 60000

SHELL_SOCKET_ENV_VAR = "WGESTURES_SHELL_SOCKET"
AERO7_DWM_SHELL_SOCKET_NAME = "aero7-dwm-wgestures.sock"
UNIX_SHELL_MAX_FRAME_BYTES = 262144
UNIX_SHELL_RECV_TIMEOUT_SEC = 0.25


def _parse_json_dict(value: Any) -> dict[str, Any] | None:
    if isinstance(value, dict):
        return value
    if isinstance(value, str) and value:
        try:
            parsed = json.loads(value)
            return parsed if isinstance(parsed, dict) else None
        except json.JSONDecodeError:
            return None
    return None


def _parse_json_list(value: Any) -> list[Any] | None:
    if isinstance(value, list):
        return value
    if isinstance(value, str) and value:
        try:
            parsed = json.loads(value)
            return parsed if isinstance(parsed, list) else None
        except json.JSONDecodeError:
            return None
    return None


class ShellBridgeClient(ABC):
    """Abstract client interface matching Frozen Contract 2."""

    def __init__(self) -> None:
        self.on_active_context_changed: Callable[[WindowContext], None] | None = None
        self.on_stroke_sample: Callable[[int, int, int], None] | None = None
        self.on_hot_corner_triggered: Callable[[str, int], None] | None = None
        self.on_edge_rubbed: Callable[[str, int], None] | None = None
        self.on_tray_action: Callable[[str], None] | None = None
        self.on_left_handed_changed: Callable[[bool], None] | None = None
        self.on_connection_changed: Callable[[bool], None] | None = None
        self.last_call_failed: bool = False

    @property
    @abstractmethod
    def is_connected(self) -> bool:
        pass

    @abstractmethod
    def start(self) -> None:
        pass

    @abstractmethod
    def stop(self) -> None:
        pass

    @abstractmethod
    def ping(self) -> str:
        pass

    @abstractmethod
    def get_context_at_pointer(self, timeout_ms: int | None = None) -> WindowContext:
        pass

    @abstractmethod
    def get_focused_context(self, timeout_ms: int | None = None) -> WindowContext:
        pass

    @abstractmethod
    def get_monitor_info(self) -> list[dict[str, Any]]:
        pass

    @abstractmethod
    def begin_trail(self, options: dict[str, Any]) -> bool:
        pass

    @abstractmethod
    def set_trail_feedback(self, feedback: dict[str, Any]) -> bool:
        pass

    @abstractmethod
    def end_trail(self, fade_out: bool, flash_accent: bool) -> bool:
        pass

    @abstractmethod
    def window_action(self, win_id: int, op: str) -> bool:
        pass

    @abstractmethod
    def pick_window(self) -> dict[str, Any]:
        pass

    @abstractmethod
    def get_clipboard_text(self) -> str:
        pass

    @abstractmethod
    def set_clipboard_text(self, text: str) -> bool:
        pass

    @abstractmethod
    def set_hot_zone_config(self, config: dict[str, Any]) -> bool:
        pass

    @abstractmethod
    def set_tray_state(self, paused: bool, visible: bool, lang: str) -> bool:
        pass


class GioShellClient(ShellBridgeClient):
    """Real Gio.DBusProxy client for org.wgestures.ShellBridge on Session Bus."""

    def __init__(self, connection: Any | None = None) -> None:
        super().__init__()
        self._bus = connection
        self._proxy: Any | None = None
        self._connected: bool = False
        self._signal_hid: int | None = None
        self._owner_hid: int | None = None

    @property
    def is_connected(self) -> bool:
        return self._connected and self._proxy is not None

    def start(self) -> None:
        if Gio is None or GLib is None:
            logger.warning("PyGObject Gio/GLib unavailable; ShellBridge client disabled")
            return
        if self._proxy is not None:
            return
        try:
            if self._bus is None:
                self._bus = Gio.bus_get_sync(Gio.BusType.SESSION, None)
            self._proxy = Gio.DBusProxy.new_sync(
                self._bus,
                Gio.DBusProxyFlags.DO_NOT_LOAD_PROPERTIES | Gio.DBusProxyFlags.DO_NOT_AUTO_START,
                None,
                SHELL_BUS_NAME,
                SHELL_OBJECT_PATH,
                SHELL_INTERFACE_NAME,
                None,
            )
            self._signal_hid = self._proxy.connect("g-signal", self._on_dbus_signal)
            self._owner_hid = self._proxy.connect("notify::g-name-owner", self._on_owner_changed)
            self._update_connection_state(bool(self._proxy.get_name_owner()))
        except Exception as exc:
            logger.warning("Failed to initialize ShellBridge D-Bus proxy: %s", exc)
            self._update_connection_state(False)

    def stop(self) -> None:
        if self._proxy is not None:
            if self._signal_hid is not None:
                self._proxy.disconnect(self._signal_hid)
                self._signal_hid = None
            if self._owner_hid is not None:
                self._proxy.disconnect(self._owner_hid)
                self._owner_hid = None
            self._proxy = None
        self._update_connection_state(False)

    def _update_connection_state(self, connected: bool) -> None:
        if connected != self._connected:
            self._connected = connected
            if self.on_connection_changed is not None:
                try:
                    self.on_connection_changed(connected)
                except Exception:
                    logger.exception("Error in ShellBridge on_connection_changed callback")

    def _on_owner_changed(self, proxy: Any, pspec: Any) -> None:
        _ = pspec
        self._update_connection_state(bool(proxy.get_name_owner()))

    def _on_dbus_signal(
        self,
        proxy: Any,
        sender_name: str,
        signal_name: str,
        parameters: Any,
    ) -> None:
        _ = (proxy, sender_name)
        try:
            args = parameters.unpack()
        except Exception as exc:
            logger.warning("Failed to unpack ShellBridge signal %s: %s", signal_name, exc)
            return

        try:
            if signal_name == "ActiveContextChanged" and len(args) >= 1:
                if self.on_active_context_changed is not None:
                    data = json.loads(args[0]) if args[0] else {}
                    self.on_active_context_changed(WindowContext.from_dict(data))
            elif signal_name == "StrokeSample" and len(args) >= 3:
                if self.on_stroke_sample is not None:
                    self.on_stroke_sample(int(args[0]), int(args[1]), int(args[2]))
            elif signal_name == "HotCornerTriggered" and len(args) >= 2:
                if self.on_hot_corner_triggered is not None:
                    self.on_hot_corner_triggered(str(args[0]), int(args[1]))
            elif signal_name == "EdgeRubbed" and len(args) >= 2:
                if self.on_edge_rubbed is not None:
                    self.on_edge_rubbed(str(args[0]), int(args[1]))
            elif signal_name == "TrayAction" and len(args) >= 1:
                if self.on_tray_action is not None:
                    self.on_tray_action(str(args[0]))
            elif signal_name == "LeftHandedChanged" and len(args) >= 1:
                if self.on_left_handed_changed is not None:
                    self.on_left_handed_changed(bool(args[0]))
        except Exception:
            logger.exception("Error dispatching ShellBridge signal %s", signal_name)

    def _call(
        self,
        method: str,
        variant: Any | None = None,
        timeout_ms: int = DEFAULT_DBUS_TIMEOUT_MS,
    ) -> tuple[Any, ...] | None:
        if not self.is_connected or self._proxy is None:
            self.last_call_failed = True
            return None
        try:
            res = self._proxy.call_sync(
                method,
                variant,
                Gio.DBusCallFlags.NO_AUTO_START,
                timeout_ms,
                None,
            )
            self.last_call_failed = False
            return res.unpack() if res is not None else ()
        except Exception as exc:
            self.last_call_failed = True
            logger.debug("ShellBridge.%s failed: %s", method, exc)
            return None

    def ping(self) -> str:
        res = self._call("Ping")
        return str(res[0]) if res else ""

    def get_context_at_pointer(self, timeout_ms: int | None = None) -> WindowContext:
        effective_timeout = HOT_PATH_DBUS_TIMEOUT_MS if timeout_ms is None else int(timeout_ms)
        res = self._call("GetContextAtPointer", timeout_ms=effective_timeout)
        if res and res[0]:
            try:
                return WindowContext.from_dict(json.loads(str(res[0])))
            except json.JSONDecodeError:
                pass
        return WindowContext()

    def get_focused_context(self, timeout_ms: int | None = None) -> WindowContext:
        effective_timeout = DEFAULT_DBUS_TIMEOUT_MS if timeout_ms is None else int(timeout_ms)
        res = self._call("GetFocusedContext", timeout_ms=effective_timeout)
        if res and res[0]:
            try:
                return WindowContext.from_dict(json.loads(str(res[0])))
            except json.JSONDecodeError:
                pass
        return WindowContext()

    def get_monitor_info(self) -> list[dict[str, Any]]:
        res = self._call("GetMonitorInfo")
        if res and res[0]:
            try:
                parsed = json.loads(str(res[0]))
                return parsed if isinstance(parsed, list) else []
            except json.JSONDecodeError:
                pass
        return []

    def begin_trail(self, options: dict[str, Any]) -> bool:
        if GLib is None:
            return False
        payload = json.dumps(options, ensure_ascii=False)
        res = self._call("BeginTrail", GLib.Variant("(s)", (payload,)), timeout_ms=HOT_PATH_DBUS_TIMEOUT_MS)
        return bool(res[0]) if res else False

    def set_trail_feedback(self, feedback: dict[str, Any]) -> bool:
        if GLib is None:
            return False
        payload = json.dumps(feedback, ensure_ascii=False)
        res = self._call("SetTrailFeedback", GLib.Variant("(s)", (payload,)), timeout_ms=HOT_PATH_DBUS_TIMEOUT_MS)
        return bool(res[0]) if res else False

    def end_trail(self, fade_out: bool, flash_accent: bool) -> bool:
        if GLib is None:
            return False
        res = self._call(
            "EndTrail",
            GLib.Variant("(bb)", (bool(fade_out), bool(flash_accent))),
            timeout_ms=HOT_PATH_DBUS_TIMEOUT_MS,
        )
        return bool(res[0]) if res else False

    def window_action(self, win_id: int, op: str) -> bool:
        if GLib is None:
            return False
        res = self._call("WindowAction", GLib.Variant("(us)", (max(0, int(win_id)), str(op))))
        return bool(res[0]) if res else False

    def pick_window(self) -> dict[str, Any]:
        res = self._call("PickWindow", timeout_ms=PICK_WINDOW_TIMEOUT_MS)
        if res and res[0]:
            try:
                parsed = json.loads(str(res[0]))
                return parsed if isinstance(parsed, dict) else {"cancelled": True}
            except json.JSONDecodeError:
                pass
        return {"cancelled": True}

    def get_clipboard_text(self) -> str:
        res = self._call("GetClipboardText")
        return str(res[0]) if res else ""

    def set_clipboard_text(self, text: str) -> bool:
        if GLib is None:
            return False
        res = self._call("SetClipboardText", GLib.Variant("(s)", (str(text),)))
        return bool(res[0]) if res else False

    def set_hot_zone_config(self, config: dict[str, Any]) -> bool:
        if GLib is None:
            return False
        payload = json.dumps(config, ensure_ascii=False)
        res = self._call("SetHotZoneConfig", GLib.Variant("(s)", (payload,)))
        return bool(res[0]) if res else False

    def set_tray_state(self, paused: bool, visible: bool, lang: str) -> bool:
        if GLib is None:
            return False
        res = self._call("SetTrayState", GLib.Variant("(bbs)", (bool(paused), bool(visible), str(lang))))
        return bool(res[0]) if res else False


class _PendingRequest:
    """In-flight NDJSON RPC request correlation state."""

    __slots__ = ("event", "response", "aborted")

    def __init__(self) -> None:
        self.event = threading.Event()
        self.response: dict[str, Any] | None = None
        self.aborted: bool = False


class UnixShellBridgeClient(ShellBridgeClient):
    """NDJSON Unix domain socket client for Frozen Contract 2 (Wayland compositors).

    Speaks line-delimited UTF-8 JSON over an AF_UNIX stream socket (or an injected
    socket via ``sock_factory`` for cross-platform unit tests):
      - Request:  ``{"id": <int>, "method": "<Contract2Method>", "params": {...}}``
      - Response: ``{"id": <int>, "ok": <bool>, "result": ...}``
      - Push:     ``{"event": "<Contract2Signal>", ...}``
    """

    def __init__(
        self,
        socket_path: str | os.PathLike[str] | None = None,
        *,
        sock_factory: Callable[[], socket.socket] | None = None,
        connect_timeout_sec: float = 1.0,
        dispatch_via_glib: bool | None = None,
    ) -> None:
        super().__init__()
        self.socket_path: str | None = (
            os.fspath(socket_path)
            if socket_path is not None
            else resolve_compositor_shell_socket()
        )
        self._sock_factory = sock_factory
        self._connect_timeout_sec = max(0.05, float(connect_timeout_sec))
        self._dispatch_via_glib = dispatch_via_glib

        self._state_lock = threading.Lock()
        self._send_lock = threading.Lock()
        self._sock: socket.socket | None = None
        self._connected: bool = False
        self._next_id: int = 0
        self._pending: dict[int, _PendingRequest] = {}
        self._stop_event = threading.Event()
        self._event_queue: queue.Queue[Callable[[], None] | None] = queue.Queue()
        self._reader_thread: threading.Thread | None = None
        self._dispatch_thread: threading.Thread | None = None

    @property
    def is_connected(self) -> bool:
        with self._state_lock:
            return self._connected and self._sock is not None

    def start(self) -> None:
        if self.is_connected:
            return

        sock: socket.socket | None = None
        try:
            if self._sock_factory is not None:
                sock = self._sock_factory()
            else:
                if not self.socket_path:
                    logger.warning("UnixShellBridgeClient has no socket_path configured")
                    return
                if not hasattr(socket, "AF_UNIX"):
                    logger.warning("AF_UNIX sockets are not supported on this platform")
                    return
                sock = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
                sock.settimeout(self._connect_timeout_sec)
                sock.connect(self.socket_path)
            sock.settimeout(UNIX_SHELL_RECV_TIMEOUT_SEC)
        except Exception as exc:
            logger.warning(
                "Failed to connect UnixShellBridgeClient (%s): %s",
                self.socket_path or "sock_factory",
                exc,
            )
            if sock is not None:
                try:
                    sock.close()
                except OSError:
                    pass
            return

        stop_event = threading.Event()
        event_queue: queue.Queue[Callable[[], None] | None] = queue.Queue()
        dispatcher = threading.Thread(
            target=self._dispatch_loop,
            args=(event_queue,),
            name="wg-shell-dispatch",
            daemon=True,
        )
        reader = threading.Thread(
            target=self._reader_loop,
            args=(sock, stop_event, event_queue),
            name="wg-shell-reader",
            daemon=True,
        )

        with self._state_lock:
            self._stop_event = stop_event
            self._event_queue = event_queue
            self._sock = sock
            self._connected = True
            self._dispatch_thread = dispatcher
            self._reader_thread = reader
            dispatcher.start()
            reader.start()

        self._invoke_connection_changed(True)

    def stop(self) -> None:
        with self._state_lock:
            was_connected = self._connected
            self._connected = False
            self._stop_event.set()
            sock = self._sock
            self._sock = None
            self._abort_all_pending_locked()
            event_queue = self._event_queue
            reader = self._reader_thread
            dispatcher = self._dispatch_thread
            self._reader_thread = None
            self._dispatch_thread = None

        if sock is not None:
            try:
                sock.shutdown(socket.SHUT_RDWR)
            except OSError:
                pass
            try:
                sock.close()
            except OSError:
                pass

        event_queue.put(None)

        current = threading.current_thread()
        if reader is not None and reader is not current:
            reader.join(timeout=2.0)
        if dispatcher is not None and dispatcher is not current:
            dispatcher.join(timeout=2.0)

        if was_connected:
            self._invoke_connection_changed(False)

    def _abort_all_pending_locked(self) -> None:
        for pending in self._pending.values():
            pending.aborted = True
            pending.event.set()
        self._pending.clear()

    def _invoke_connection_changed(self, connected: bool) -> None:
        cb = self.on_connection_changed
        if cb is not None:
            try:
                cb(connected)
            except Exception:
                logger.exception("Error in UnixShellBridge on_connection_changed callback")

    def _should_use_glib_idle(self) -> bool:
        if self._dispatch_via_glib is not None:
            return bool(self._dispatch_via_glib and GLib is not None)
        if GLib is None:
            return False
        try:
            ctx = GLib.MainContext.default()
            if ctx is None:
                return False
            if ctx.is_owner():
                return True
            if ctx.acquire():
                ctx.release()
                return False
            return True
        except Exception:
            return False

    def _schedule_callback(
        self,
        fn: Callable[[], None],
        event_queue: queue.Queue[Callable[[], None] | None] | None = None,
    ) -> None:
        if self._should_use_glib_idle() and GLib is not None:
            def _glib_runner() -> bool:
                try:
                    fn()
                except Exception:
                    logger.exception("Error in GLib-dispatched UnixShellBridge callback")
                return False

            GLib.idle_add(_glib_runner)
            return

        target_queue = event_queue if event_queue is not None else self._event_queue
        target_queue.put(fn)

    @staticmethod
    def _dispatch_loop(event_queue: queue.Queue[Callable[[], None] | None]) -> None:
        while True:
            item = event_queue.get()
            if item is None:
                return
            try:
                item()
            except Exception:
                logger.exception("Error in UnixShellBridge event dispatch worker")

    def _handle_disconnect(
        self,
        reason: str,
        *,
        expected_sock: socket.socket | None = None,
    ) -> None:
        with self._state_lock:
            if expected_sock is not None and self._sock is not expected_sock:
                return
            was_connected = self._connected
            self._connected = False
            self._stop_event.set()
            sock = self._sock
            self._sock = None
            self._abort_all_pending_locked()
            event_queue = self._event_queue

        if sock is not None:
            try:
                sock.shutdown(socket.SHUT_RDWR)
            except OSError:
                pass
            try:
                sock.close()
            except OSError:
                pass

        if was_connected:
            logger.info("UnixShellBridgeClient disconnected: %s", reason)
            self._schedule_callback(
                lambda: self._invoke_connection_changed(False),
                event_queue=event_queue,
            )
        event_queue.put(None)

    def _reader_loop(
        self,
        sock: socket.socket,
        stop_event: threading.Event,
        event_queue: queue.Queue[Callable[[], None] | None],
    ) -> None:
        buf = bytearray()
        disconnect_reason: str | None = None
        try:
            while not stop_event.is_set():
                try:
                    chunk = sock.recv(4096)
                except (TimeoutError, socket.timeout):
                    continue
                except OSError as exc:
                    if not stop_event.is_set():
                        disconnect_reason = f"recv error: {exc}"
                    break
                if not chunk:
                    if not stop_event.is_set():
                        disconnect_reason = "peer closed connection"
                    break
                buf.extend(chunk)
                while True:
                    nl = buf.find(b"\n")
                    if nl == -1:
                        if len(buf) > UNIX_SHELL_MAX_FRAME_BYTES:
                            logger.warning("Dropping oversized incomplete UnixShellBridge frame")
                            buf.clear()
                        break
                    line = bytes(buf[:nl])
                    del buf[: nl + 1]
                    if len(line) > UNIX_SHELL_MAX_FRAME_BYTES:
                        logger.warning(
                            "Dropping oversized UnixShellBridge line (%d bytes)", len(line)
                        )
                        continue
                    self._handle_line(line, event_queue)
        finally:
            if disconnect_reason is not None:
                self._handle_disconnect(disconnect_reason, expected_sock=sock)

    def _handle_line(
        self,
        line: bytes,
        event_queue: queue.Queue[Callable[[], None] | None],
    ) -> None:
        stripped = line.strip()
        if not stripped:
            return
        try:
            msg = json.loads(stripped.decode("utf-8"))
        except (UnicodeDecodeError, json.JSONDecodeError) as exc:
            logger.warning("Malformed NDJSON frame from UnixShellBridge: %s", exc)
            return
        if not isinstance(msg, dict):
            return

        if "id" in msg and msg["id"] is not None and not isinstance(msg["id"], bool):
            try:
                req_id = int(msg["id"])
            except (TypeError, ValueError):
                return
            with self._state_lock:
                pending = self._pending.get(req_id)
            if pending is not None:
                pending.response = msg
                pending.event.set()
            return

        event_name = msg.get("event")
        if isinstance(event_name, str) and event_name:
            self._schedule_callback(
                lambda payload=msg: self._dispatch_event(payload),
                event_queue=event_queue,
            )

    def _dispatch_event(self, msg: dict[str, Any]) -> None:
        event_name = str(msg.get("event", ""))
        try:
            if event_name == "ActiveContextChanged":
                if self.on_active_context_changed is not None:
                    data = _parse_json_dict(msg.get("data")) or {}
                    self.on_active_context_changed(WindowContext.from_dict(data))
            elif event_name == "StrokeSample":
                if self.on_stroke_sample is not None:
                    self.on_stroke_sample(
                        int(msg.get("x", 0)),
                        int(msg.get("y", 0)),
                        int(msg.get("ts_ms", 0)),
                    )
            elif event_name == "HotCornerTriggered":
                if self.on_hot_corner_triggered is not None:
                    self.on_hot_corner_triggered(
                        str(msg.get("corner", "")),
                        int(msg.get("monitor_idx", 0)),
                    )
            elif event_name == "EdgeRubbed":
                if self.on_edge_rubbed is not None:
                    self.on_edge_rubbed(
                        str(msg.get("edge", "")),
                        int(msg.get("monitor_idx", 0)),
                    )
            elif event_name == "TrayAction":
                if self.on_tray_action is not None:
                    self.on_tray_action(str(msg.get("action", "")))
            elif event_name == "LeftHandedChanged":
                if self.on_left_handed_changed is not None:
                    self.on_left_handed_changed(bool(msg.get("left_handed", False)))
        except Exception:
            logger.exception("Error dispatching UnixShellBridge event %s", event_name)

    def _call(
        self,
        method: str,
        params: dict[str, Any] | None = None,
        *,
        timeout_ms: int = DEFAULT_DBUS_TIMEOUT_MS,
    ) -> tuple[bool, Any]:
        pending = _PendingRequest()
        with self._state_lock:
            sock = self._sock
            if not self._connected or sock is None:
                self.last_call_failed = True
                return (False, None)
            self._next_id += 1
            req_id = self._next_id
            self._pending[req_id] = pending

        request_obj = {
            "id": req_id,
            "method": method,
            "params": {} if params is None else params,
        }
        try:
            frame = (
                json.dumps(request_obj, ensure_ascii=False, separators=(",", ":")) + "\n"
            ).encode("utf-8")
        except (TypeError, ValueError) as exc:
            with self._state_lock:
                self._pending.pop(req_id, None)
            self.last_call_failed = True
            logger.warning("UnixShellBridgeClient.%s encode failed: %s", method, exc)
            return (False, None)

        try:
            with self._send_lock:
                sock.sendall(frame)
        except OSError as exc:
            with self._state_lock:
                self._pending.pop(req_id, None)
            self.last_call_failed = True
            logger.debug("UnixShellBridgeClient.%s send failed: %s", method, exc)
            self._handle_disconnect(f"send error: {exc}", expected_sock=sock)
            return (False, None)

        timeout_sec = max(0.001, float(timeout_ms) / 1000.0)
        signaled = pending.event.wait(timeout=timeout_sec)
        with self._state_lock:
            self._pending.pop(req_id, None)

        if not signaled or pending.aborted or pending.response is None:
            self.last_call_failed = True
            if not signaled:
                logger.debug(
                    "UnixShellBridgeClient.%s timed out after %dms", method, timeout_ms
                )
            return (False, None)

        resp = pending.response
        if not bool(resp.get("ok", False)):
            self.last_call_failed = True
            err = resp.get("error")
            if err:
                logger.debug("UnixShellBridgeClient.%s returned error: %s", method, err)
            return (False, None)

        self.last_call_failed = False
        return (True, resp.get("result"))

    def ping(self) -> str:
        ok, res = self._call("Ping")
        return str(res) if ok and res is not None else ""

    def get_context_at_pointer(self, timeout_ms: int | None = None) -> WindowContext:
        effective_timeout = HOT_PATH_DBUS_TIMEOUT_MS if timeout_ms is None else int(timeout_ms)
        ok, res = self._call("GetContextAtPointer", timeout_ms=effective_timeout)
        if ok:
            parsed = _parse_json_dict(res)
            if parsed is not None:
                return WindowContext.from_dict(parsed)
        return WindowContext()

    def get_focused_context(self, timeout_ms: int | None = None) -> WindowContext:
        effective_timeout = DEFAULT_DBUS_TIMEOUT_MS if timeout_ms is None else int(timeout_ms)
        ok, res = self._call("GetFocusedContext", timeout_ms=effective_timeout)
        if ok:
            parsed = _parse_json_dict(res)
            if parsed is not None:
                return WindowContext.from_dict(parsed)
        return WindowContext()

    def get_monitor_info(self) -> list[dict[str, Any]]:
        ok, res = self._call("GetMonitorInfo")
        if ok:
            parsed = _parse_json_list(res)
            if parsed is not None:
                return parsed
        return []

    def begin_trail(self, options: dict[str, Any]) -> bool:
        ok, res = self._call(
            "BeginTrail",
            {"options": dict(options)},
            timeout_ms=HOT_PATH_DBUS_TIMEOUT_MS,
        )
        return bool(res) if ok else False

    def set_trail_feedback(self, feedback: dict[str, Any]) -> bool:
        ok, res = self._call(
            "SetTrailFeedback",
            {"feedback": dict(feedback)},
            timeout_ms=HOT_PATH_DBUS_TIMEOUT_MS,
        )
        return bool(res) if ok else False

    def end_trail(self, fade_out: bool, flash_accent: bool) -> bool:
        ok, res = self._call(
            "EndTrail",
            {"fade_out": bool(fade_out), "flash_accent": bool(flash_accent)},
            timeout_ms=HOT_PATH_DBUS_TIMEOUT_MS,
        )
        return bool(res) if ok else False

    def window_action(self, win_id: int, op: str) -> bool:
        ok, res = self._call(
            "WindowAction",
            {"win_id": max(0, int(win_id)), "op": str(op)},
        )
        return bool(res) if ok else False

    def pick_window(self) -> dict[str, Any]:
        ok, res = self._call("PickWindow", timeout_ms=PICK_WINDOW_TIMEOUT_MS)
        if ok:
            parsed = _parse_json_dict(res)
            if parsed is not None:
                return parsed
        return {"cancelled": True}

    def get_clipboard_text(self) -> str:
        ok, res = self._call("GetClipboardText")
        return str(res) if ok and res is not None else ""

    def set_clipboard_text(self, text: str) -> bool:
        ok, res = self._call("SetClipboardText", {"text": str(text)})
        return bool(res) if ok else False

    def set_hot_zone_config(self, config: dict[str, Any]) -> bool:
        ok, res = self._call("SetHotZoneConfig", {"config": dict(config)})
        return bool(res) if ok else False

    def set_tray_state(self, paused: bool, visible: bool, lang: str) -> bool:
        ok, res = self._call(
            "SetTrayState",
            {"paused": bool(paused), "visible": bool(visible), "lang": str(lang)},
        )
        return bool(res) if ok else False


def resolve_compositor_shell_socket(env: Mapping[str, str] | None = None) -> str | None:
    """Resolve an external Wayland compositor ShellBridge Unix socket if active.

    Discovery order:
      1. Explicit ``WGESTURES_SHELL_SOCKET`` environment variable (if non-empty).
      2. ``$XDG_RUNTIME_DIR/aero7-dwm-wgestures.sock`` when ``XDG_CURRENT_DESKTOP``
         contains ``Aero7DWM`` (case-insensitive) and the socket path exists.
      3. ``None`` (fall back to stock GNOME Shell D-Bus ``GioShellClient``).
    """
    environ = os.environ if env is None else env
    explicit = (environ.get(SHELL_SOCKET_ENV_VAR) or "").strip()
    if explicit:
        return explicit

    desktop = (environ.get("XDG_CURRENT_DESKTOP") or "").lower()
    runtime_dir = (environ.get("XDG_RUNTIME_DIR") or "").strip()
    if "aero7dwm" in desktop and runtime_dir:
        candidate = Path(runtime_dir) / AERO7_DWM_SHELL_SOCKET_NAME
        if candidate.exists() and not candidate.is_dir():
            return str(candidate)
    return None


def create_default_shell_client(env: Mapping[str, str] | None = None) -> ShellBridgeClient:
    """Create the appropriate Contract 2 ShellBridgeClient for the active session.

    Defaults to ``GioShellClient`` on stock GNOME 47-49; selects ``UnixShellBridgeClient``
    only when an external compositor ShellBridge Unix socket is configured or detected.
    """
    sock_path = resolve_compositor_shell_socket(env=env)
    if sock_path:
        return UnixShellBridgeClient(socket_path=sock_path)
    return GioShellClient()


class MockShellClient(ShellBridgeClient):
    """Deterministic in-memory ShellBridge mock for unit tests."""

    def __init__(self, version: str = "0.1.0-mock") -> None:
        super().__init__()
        self.version = version
        self._connected = True
        self.pointer_context: WindowContext = WindowContext(x=500, y=500, win_id=101, pid=1234)
        self.focused_context: WindowContext = WindowContext(x=500, y=500, win_id=101, pid=1234)
        self.monitors: list[dict[str, Any]] = [
            {"index": 0, "x": 0, "y": 0, "width": 1920, "height": 1080, "scale": 1.0, "primary": True}
        ]
        self.clipboard_text: str = ""
        self.clipboard_history: list[str] = []
        self.trail_events: list[tuple[str, Any]] = []
        self.window_actions: list[tuple[int, str]] = []
        self.hot_zone_configs: list[dict[str, Any]] = []
        self.tray_states: list[tuple[bool, bool, str]] = []
        self.on_clipboard_read_hook: Callable[[], None] | None = None
        self.last_context_timeout_ms: int | None = None
        self.simulate_pointer_timeout: bool = False
        self.focused_context_calls: int = 0

    @property
    def is_connected(self) -> bool:
        return self._connected

    def start(self) -> None:
        self._connected = True
        if self.on_connection_changed is not None:
            self.on_connection_changed(True)

    def stop(self) -> None:
        self._connected = False
        if self.on_connection_changed is not None:
            self.on_connection_changed(False)

    def ping(self) -> str:
        return self.version if self._connected else ""

    def get_context_at_pointer(self, timeout_ms: int | None = None) -> WindowContext:
        self.last_context_timeout_ms = HOT_PATH_DBUS_TIMEOUT_MS if timeout_ms is None else int(timeout_ms)
        if self.simulate_pointer_timeout:
            self.last_call_failed = True
            return WindowContext()
        self.last_call_failed = False
        return self.pointer_context

    def get_focused_context(self, timeout_ms: int | None = None) -> WindowContext:
        self.last_context_timeout_ms = DEFAULT_DBUS_TIMEOUT_MS if timeout_ms is None else int(timeout_ms)
        self.focused_context_calls += 1
        self.last_call_failed = False
        return self.focused_context

    def get_monitor_info(self) -> list[dict[str, Any]]:
        return list(self.monitors)

    def begin_trail(self, options: dict[str, Any]) -> bool:
        self.trail_events.append(("begin", dict(options)))
        return True

    def set_trail_feedback(self, feedback: dict[str, Any]) -> bool:
        self.trail_events.append(("feedback", dict(feedback)))
        return True

    def end_trail(self, fade_out: bool, flash_accent: bool) -> bool:
        self.trail_events.append(("end", {"fade_out": fade_out, "flash_accent": flash_accent}))
        return True

    def window_action(self, win_id: int, op: str) -> bool:
        self.window_actions.append((int(win_id), str(op)))
        return True

    def pick_window(self) -> dict[str, Any]:
        return self.pointer_context.to_dict()

    def get_clipboard_text(self) -> str:
        if self.on_clipboard_read_hook is not None:
            self.on_clipboard_read_hook()
        return self.clipboard_text

    def set_clipboard_text(self, text: str) -> bool:
        self.clipboard_text = str(text)
        self.clipboard_history.append(self.clipboard_text)
        return True

    def set_hot_zone_config(self, config: dict[str, Any]) -> bool:
        self.hot_zone_configs.append(dict(config))
        return True

    def set_tray_state(self, paused: bool, visible: bool, lang: str) -> bool:
        self.tray_states.append((bool(paused), bool(visible), str(lang)))
        return True

    # Signal simulators for tests
    def emit_active_context_changed(self, ctx: WindowContext) -> None:
        self.focused_context = ctx
        if self.on_active_context_changed is not None:
            self.on_active_context_changed(ctx)

    def emit_stroke_sample(self, x: int, y: int, ts_ms: int = 0) -> None:
        if self.on_stroke_sample is not None:
            self.on_stroke_sample(int(x), int(y), int(ts_ms))

    def emit_hot_corner(self, corner: str, monitor_idx: int = 0) -> None:
        if self.on_hot_corner_triggered is not None:
            self.on_hot_corner_triggered(corner, monitor_idx)

    def emit_edge_rubbed(self, edge: str, monitor_idx: int = 0) -> None:
        if self.on_edge_rubbed is not None:
            self.on_edge_rubbed(edge, monitor_idx)

    def emit_tray_action(self, action: str) -> None:
        if self.on_tray_action is not None:
            self.on_tray_action(action)

    def emit_left_handed_changed(self, left_handed: bool) -> None:
        if self.on_left_handed_changed is not None:
            self.on_left_handed_changed(bool(left_handed))
