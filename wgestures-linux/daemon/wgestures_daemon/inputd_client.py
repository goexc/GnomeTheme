"""Non-blocking Unix Socket NDJSON client for wgestures-inputd (Contract 1).

Provides an abstract transport interface with a real GLib-integrated Unix socket
implementation and an in-memory MockInputdTransport for unit testing.
"""

from __future__ import annotations

from abc import ABC, abstractmethod
import json
import logging
import os
import socket
import threading
import time
from typing import Any, Callable

try:
    from gi.repository import GLib  # type: ignore[import-not-found]
except Exception:  # pragma: no cover - optional on non-Linux dev hosts
    GLib = None  # type: ignore[assignment]

logger = logging.getLogger(__name__)

DEFAULT_SOCKET_PATH = "/run/wgestures/inputd.sock"
MAX_FRAME_BYTES = 8192
HEARTBEAT_INTERVAL_MS = 200
PROTOCOL_VERSION = 1


def resolve_socket_path(override: str | None = None) -> str:
    """Resolve inputd Unix socket path."""
    if override:
        return override
    return (
        os.environ.get("WGESTURES_INPUTD_SOCKET")
        or os.environ.get("WGESTURES_INPUTD_SOCK")
        or DEFAULT_SOCKET_PATH
    )


def encode_ndjson(message: dict[str, Any]) -> bytes:
    """Serialize a Contract 1 JSON message into a single UTF-8 LF-terminated frame."""
    raw = (json.dumps(message, ensure_ascii=False, separators=(",", ":")) + "\n").encode("utf-8")
    if len(raw) > MAX_FRAME_BYTES:
        raise ValueError(f"NDJSON frame exceeds {MAX_FRAME_BYTES} bytes ({len(raw)} bytes)")
    return raw


def decode_ndjson_line(line: bytes) -> dict[str, Any] | None:
    """Decode one NDJSON line into a dict; returns None on malformed/empty input."""
    stripped = line.strip()
    if not stripped:
        return None
    if len(line) > MAX_FRAME_BYTES:
        logger.warning("Dropping oversized inputd frame (%d bytes)", len(line))
        return None
    try:
        obj = json.loads(stripped.decode("utf-8"))
    except (UnicodeDecodeError, json.JSONDecodeError) as exc:
        logger.warning("Malformed NDJSON frame from inputd: %s", exc)
        return None
    if not isinstance(obj, dict):
        return None
    return obj


class InputdTransport(ABC):
    """Abstract bidirectional NDJSON line transport."""

    @abstractmethod
    def connect(
        self,
        on_message: Callable[[dict[str, Any]], None],
        on_disconnect: Callable[[str], None],
    ) -> bool:
        """Open connection; return True if connected."""

    @abstractmethod
    def send_frame(self, payload: bytes) -> bool:
        """Send an encoded NDJSON frame; return True on success."""

    @abstractmethod
    def close(self) -> None:
        """Close underlying transport and release resources."""

    @property
    @abstractmethod
    def is_connected(self) -> bool:
        """Return True if transport is currently connected."""


class UnixSocketInputdTransport(InputdTransport):
    """Non-blocking AF_UNIX SOCK_STREAM transport integrated with GLib.io_add_watch."""

    def __init__(self, socket_path: str | None = None) -> None:
        self.socket_path = resolve_socket_path(socket_path)
        self._sock: socket.socket | None = None
        self._lock = threading.Lock()
        self._rx_buf = bytearray()
        self._tx_buf = bytearray()
        self._read_watch_id: int | None = None
        self._write_watch_id: int | None = None
        self._active_read_watch_id: int | None = None
        self._active_write_watch_id: int | None = None
        self._on_message: Callable[[dict[str, Any]], None] | None = None
        self._on_disconnect: Callable[[str], None] | None = None
        self._connected = False

    @property
    def is_connected(self) -> bool:
        return self._connected and self._sock is not None

    def connect(
        self,
        on_message: Callable[[dict[str, Any]], None],
        on_disconnect: Callable[[str], None],
    ) -> bool:
        self.close()
        if not hasattr(socket, "AF_UNIX"):
            logger.error("AF_UNIX sockets are not supported on this platform")
            return False

        sock = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
        try:
            sock.settimeout(1.0)
            sock.connect(self.socket_path)
            sock.setblocking(False)
        except OSError as exc:
            logger.debug("Could not connect to inputd at %s: %s", self.socket_path, exc)
            try:
                sock.close()
            except OSError:
                pass
            return False

        with self._lock:
            self._sock = sock
            self._rx_buf.clear()
            self._tx_buf.clear()
            self._on_message = on_message
            self._on_disconnect = on_disconnect
            self._connected = True

            if GLib is not None:
                cond = GLib.IOCondition.IN | GLib.IOCondition.HUP | GLib.IOCondition.ERR
                self._read_watch_id = GLib.io_add_watch(
                    sock.fileno(),
                    GLib.PRIORITY_HIGH,
                    cond,
                    self._on_io_readable,
                )
        return True

    def _on_io_readable(self, fd: int, condition: Any) -> bool:
        _ = fd
        with self._lock:
            if not self._connected or self._sock is None:
                self._read_watch_id = None
                return False
            watch_id = self._read_watch_id
            self._active_read_watch_id = watch_id

        keep_alive = True
        try:
            # Drain buffered bytes before reacting to HUP/ERR so final frames are not lost.
            if GLib is None or (condition & (GLib.IOCondition.IN | GLib.IOCondition.HUP)):
                keep_alive = self.poll_read()

            if keep_alive and GLib is not None and (
                condition & (GLib.IOCondition.HUP | GLib.IOCondition.ERR)
            ):
                self._handle_disconnect("socket HUP/ERR")
                keep_alive = False
        finally:
            with self._lock:
                if self._active_read_watch_id == watch_id:
                    self._active_read_watch_id = None
                if not keep_alive and self._read_watch_id == watch_id:
                    self._read_watch_id = None

        return keep_alive

    def poll_read(self) -> bool:
        """Read all currently available bytes and dispatch complete NDJSON lines."""
        messages: list[dict[str, Any]] = []
        disconnected_reason: str | None = None

        with self._lock:
            sock = self._sock
            if sock is None or not self._connected:
                return False
            while True:
                try:
                    chunk = sock.recv(4096)
                except BlockingIOError:
                    break
                except OSError as exc:
                    disconnected_reason = f"recv error: {exc}"
                    break
                if not chunk:
                    disconnected_reason = "peer closed connection"
                    break
                self._rx_buf.extend(chunk)
                while True:
                    nl = self._rx_buf.find(b"\n")
                    if nl == -1:
                        if len(self._rx_buf) > MAX_FRAME_BYTES:
                            logger.warning("Clearing oversized incomplete inputd buffer")
                            self._rx_buf.clear()
                        break
                    line = bytes(self._rx_buf[: nl + 1])
                    del self._rx_buf[: nl + 1]
                    msg = decode_ndjson_line(line)
                    if msg is not None:
                        messages.append(msg)

        cb = self._on_message
        if cb is not None:
            for msg in messages:
                try:
                    cb(msg)
                except Exception:
                    logger.exception("Unhandled error while processing inputd message: %s", msg)

        if disconnected_reason is not None:
            self._handle_disconnect(disconnected_reason)
            return False
        return self.is_connected

    def _on_io_writable(self, fd: int, condition: Any) -> bool:
        _ = (fd, condition)
        disconnect_reason: str | None = None
        keep_alive = True

        with self._lock:
            watch_id = self._write_watch_id
            self._active_write_watch_id = watch_id
            try:
                sock = self._sock
                if sock is None or not self._connected or not self._tx_buf:
                    self._write_watch_id = None
                    keep_alive = False
                else:
                    try:
                        sent = sock.send(self._tx_buf)
                        if sent == 0:
                            disconnect_reason = "send returned 0"
                        else:
                            del self._tx_buf[:sent]
                    except BlockingIOError:
                        keep_alive = True
                    except OSError as exc:
                        disconnect_reason = f"send error: {exc}"

                    if disconnect_reason is not None:
                        self._close_locked()
                        keep_alive = False
                    elif not self._tx_buf:
                        self._write_watch_id = None
                        keep_alive = False
            finally:
                if self._active_write_watch_id == watch_id:
                    self._active_write_watch_id = None
                if not keep_alive and self._write_watch_id == watch_id:
                    self._write_watch_id = None

        if disconnect_reason is not None:
            self._notify_disconnect(disconnect_reason)
        return keep_alive

    def send_frame(self, payload: bytes) -> bool:
        disconnect_reason: str | None = None
        with self._lock:
            sock = self._sock
            if sock is None or not self._connected:
                return False
            self._tx_buf.extend(payload)
            try:
                while self._tx_buf:
                    sent = sock.send(self._tx_buf)
                    if sent == 0:
                        disconnect_reason = "send returned 0"
                        break
                    del self._tx_buf[:sent]
            except BlockingIOError:
                if GLib is not None and self._write_watch_id is None:
                    self._write_watch_id = GLib.io_add_watch(
                        sock.fileno(),
                        GLib.PRIORITY_HIGH,
                        GLib.IOCondition.OUT,
                        self._on_io_writable,
                    )
            except OSError as exc:
                disconnect_reason = f"send error: {exc}"

            if disconnect_reason is not None:
                self._close_locked()

        if disconnect_reason is not None:
            self._notify_disconnect(disconnect_reason)
            return False
        return True

    def _close_locked(self) -> None:
        self._connected = False
        if GLib is not None:
            if self._read_watch_id is not None:
                if self._read_watch_id != self._active_read_watch_id:
                    GLib.source_remove(self._read_watch_id)
                self._read_watch_id = None
            if self._write_watch_id is not None:
                if self._write_watch_id != self._active_write_watch_id:
                    GLib.source_remove(self._write_watch_id)
                self._write_watch_id = None
        if self._sock is not None:
            try:
                self._sock.close()
            except OSError:
                pass
            self._sock = None
        self._rx_buf.clear()
        self._tx_buf.clear()

    def _notify_disconnect(self, reason: str) -> None:
        cb = self._on_disconnect
        if cb is not None:
            if GLib is not None:
                GLib.idle_add(self._invoke_disconnect_cb, cb, reason)
            else:
                cb(reason)

    @staticmethod
    def _invoke_disconnect_cb(cb: Callable[[str], None], reason: str) -> bool:
        cb(reason)
        return False

    def _handle_disconnect(self, reason: str) -> None:
        with self._lock:
            was_connected = self._connected
            self._close_locked()
        if was_connected:
            self._notify_disconnect(reason)

    def close(self) -> None:
        with self._lock:
            self._close_locked()


class MockInputdTransport(InputdTransport):
    """In-memory Mock transport for deterministic unit testing of InputdClient."""

    def __init__(self, auto_connect: bool = True) -> None:
        self.auto_connect = auto_connect
        self.sent_messages: list[dict[str, Any]] = []
        self._connected = False
        self._on_message: Callable[[dict[str, Any]], None] | None = None
        self._on_disconnect: Callable[[str], None] | None = None

    @property
    def is_connected(self) -> bool:
        return self._connected

    def connect(
        self,
        on_message: Callable[[dict[str, Any]], None],
        on_disconnect: Callable[[str], None],
    ) -> bool:
        if not self.auto_connect:
            return False
        self._on_message = on_message
        self._on_disconnect = on_disconnect
        self._connected = True
        return True

    def send_frame(self, payload: bytes) -> bool:
        if not self._connected:
            return False
        decoded = decode_ndjson_line(payload)
        if decoded is not None:
            self.sent_messages.append(decoded)
        return True

    def close(self) -> None:
        self._connected = False

    def simulate_receive(self, message: dict[str, Any]) -> None:
        """Inject an inputd -> daemon message through NDJSON round-trip."""
        raw = encode_ndjson(message)
        decoded = decode_ndjson_line(raw)
        if decoded is not None and self._on_message is not None:
            self._on_message(decoded)

    def simulate_disconnect(self, reason: str = "mock disconnect") -> None:
        self._connected = False
        if self._on_disconnect is not None:
            self._on_disconnect(reason)


class InputdClient:
    """High-level Contract 1 client managing handshake, heartbeat, state sync, and injection."""

    def __init__(
        self,
        transport: InputdTransport | None = None,
        *,
        on_event: Callable[[dict[str, Any]], None] | None = None,
        on_connection_changed: Callable[[bool], None] | None = None,
    ) -> None:
        self.transport: InputdTransport = transport or UnixSocketInputdTransport()
        self.on_event = on_event
        self.on_connection_changed = on_connection_changed

        self._lock = threading.Lock()
        self._ping_seq: int = 0
        self._last_pong_ts: float = 0.0
        self._devices: list[dict[str, Any]] = []
        self._last_state: tuple[bool, bool, str] | None = None
        self._hello_acked: bool = False

    @property
    def is_connected(self) -> bool:
        return self.transport.is_connected

    @property
    def devices(self) -> list[dict[str, Any]]:
        with self._lock:
            return list(self._devices)

    @property
    def last_pong_ts(self) -> float:
        return self._last_pong_ts

    def connect(self) -> bool:
        """Connect to inputd and send Contract 1.3 handshake."""
        ok = self.transport.connect(self._handle_message, self._handle_disconnect)
        if not ok:
            return False
        with self._lock:
            self._last_state = None
            self._hello_acked = False
            self._last_pong_ts = time.monotonic()
        self.send_hello()
        if self.on_connection_changed is not None:
            self.on_connection_changed(True)
        return True

    def disconnect(self) -> None:
        was_connected = self.is_connected
        self.transport.close()
        with self._lock:
            self._last_state = None
            self._hello_acked = False
        if was_connected and self.on_connection_changed is not None:
            self.on_connection_changed(False)

    def _handle_message(self, msg: dict[str, Any]) -> None:
        msg_type = msg.get("type")
        if msg_type == "pong":
            self._last_pong_ts = time.monotonic()
            return
        if msg_type == "hello_ack":
            devs = msg.get("devices")
            with self._lock:
                self._hello_acked = True
                self._devices = list(devs) if isinstance(devs, list) else []
                self._last_pong_ts = time.monotonic()
        if self.on_event is not None:
            self.on_event(msg)

    def _handle_disconnect(self, reason: str) -> None:
        logger.warning("Disconnected from inputd: %s", reason)
        with self._lock:
            self._last_state = None
            self._hello_acked = False
        if self.on_connection_changed is not None:
            self.on_connection_changed(False)

    def send_message(self, message: dict[str, Any]) -> bool:
        if not self.is_connected:
            return False
        try:
            frame = encode_ndjson(message)
        except ValueError as exc:
            logger.error("Refusing to send invalid inputd message: %s", exc)
            return False
        return self.transport.send_frame(frame)

    def send_hello(self) -> bool:
        return self.send_message({"type": "hello", "version": PROTOCOL_VERSION})

    def send_config(self, config_payload: dict[str, Any]) -> bool:
        msg = dict(config_payload)
        msg["type"] = "config"
        return self.send_message(msg)

    def send_state(
        self,
        *,
        paused: bool,
        passthrough: bool,
        reason: str,
        force: bool = False,
    ) -> bool:
        state_tuple = (bool(paused), bool(passthrough), str(reason))
        with self._lock:
            if not force and self._last_state == state_tuple:
                return True
        ok = self.send_message({
            "type": "state",
            "paused": state_tuple[0],
            "passthrough": state_tuple[1],
            "reason": state_tuple[2],
        })
        if ok:
            with self._lock:
                self._last_state = state_tuple
        return ok

    def send_gesture_cancel(self, replay_normal: bool = False) -> bool:
        return self.send_message({
            "type": "gesture_cancel",
            "replay_normal": bool(replay_normal),
        })

    def send_inject_keys(self, steps: list[dict[str, Any]]) -> bool:
        if not steps:
            return True
        # Chunk large step arrays so every frame stays well below 8192 bytes
        chunk_size = 120
        for idx in range(0, len(steps), chunk_size):
            chunk = steps[idx : idx + chunk_size]
            if not self.send_message({"type": "inject_keys", "steps": chunk}):
                return False
        return True

    def send_inject_mouse(self, op: str, btn: int = 1, delta: int = 0) -> bool:
        return self.send_message({
            "type": "inject_mouse",
            "op": str(op),
            "btn": int(btn),
            "delta": int(delta),
        })

    def send_ping(self) -> bool:
        with self._lock:
            self._ping_seq += 1
            seq = self._ping_seq
        return self.send_message({"type": "ping", "seq": seq})
