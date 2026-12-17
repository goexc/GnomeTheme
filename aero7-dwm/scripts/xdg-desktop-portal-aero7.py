#!/usr/bin/env python3
"""
Aero7 DWM Track C2 XDG Desktop Portal Backend (`xdg-desktop-portal-aero7.py`).

Standalone zero-pip Python 3.12+ portal backend for the `aero7-dwm` Wayland
compositor (Milestone RC v0.6.0), exporting standard Freedesktop portal
implementation interfaces on dedicated Session Bus name:
  - Bus Name:    `org.freedesktop.impl.portal.desktop.aero7`
  - Object Path: `/org/freedesktop/portal/desktop`
  - Interfaces:
      1. `org.freedesktop.impl.portal.Screenshot`  (`Screenshot`, `PickColor`)
      2. `org.freedesktop.impl.portal.ScreenCast`  (`CreateSession`, `SelectSources`, `Start`)
      3. `org.freedesktop.impl.portal.FileChooser` (`OpenFile`, `SaveFile`)
      4. `org.freedesktop.impl.portal.Settings`    (`Read`, `ReadOne`, `ReadAll`, `SettingChanged`)
  - Dynamic Objects:
      * `org.freedesktop.impl.portal.Session` on active ScreenCast session handles
      * `org.freedesktop.impl.portal.Request` on interactive request handles

Communicates with `aero7-dwm` via NDJSON over `$XDG_RUNTIME_DIR/aero7-dwm-portal.sock`
(or `--compositor-socket <path>`).

CRITICAL COEXISTENCE REDLINE:
  - Dedicated bus name `org.freedesktop.impl.portal.desktop.aero7` NEVER touches
    `org.freedesktop.impl.portal.desktop.gnome` or `...gtk`.
  - Owns its bus name with `Gio.BusNameOwnerFlags.NONE` by default (only uses
    `ALLOW_REPLACEMENT | REPLACE` when `--replace` is explicitly passed on CLI).
  - Imports cleanly with zero third-party pip packages on both Windows (unit tests)
    and AlmaLinux 10.3 (PyGObject `gi.repository.{Gio, GLib, Gtk}`).
"""

from __future__ import annotations

import argparse
from dataclasses import dataclass, field
import datetime
import fnmatch
import json
import logging
import os
from pathlib import Path
import re
import shutil
import signal
import socket
import struct
import subprocess
import sys
import tempfile
import threading
import time
from typing import Any, Callable, Mapping, Sequence
import urllib.parse
import uuid
import zlib

# Optional PyGObject bindings (available on AlmaLinux 10.3; absent on Windows CI/tests)
try:
    import gi  # type: ignore[import-not-found]

    gi.require_version("Gio", "2.0")
    gi.require_version("GLib", "2.0")
    from gi.repository import Gio, GLib  # type: ignore[import-not-found]

    HAS_GIO = True
except Exception:
    gi = None  # type: ignore[assignment]
    Gio = None  # type: ignore[assignment]
    GLib = None  # type: ignore[assignment]
    HAS_GIO = False

try:
    if gi is not None:
        gi.require_version("Gtk", "4.0")
        from gi.repository import Gtk  # type: ignore[import-not-found]

        HAS_GTK4 = True
    else:
        Gtk = None  # type: ignore[assignment]
        HAS_GTK4 = False
except Exception:
    Gtk = None  # type: ignore[assignment]
    HAS_GTK4 = False


LOG = logging.getLogger("xdg-desktop-portal-aero7")

# ---------------------------------------------------------------------------
# Constants & Freedesktop Portal D-Bus Introspection Schemas
# ---------------------------------------------------------------------------

PORTAL_VERSION = "0.6.0"

PORTAL_BUS_NAME = "org.freedesktop.impl.portal.desktop.aero7"
PORTAL_OBJECT_PATH = "/org/freedesktop/portal/desktop"

SCREENSHOT_IFACE = "org.freedesktop.impl.portal.Screenshot"
SCREENCAST_IFACE = "org.freedesktop.impl.portal.ScreenCast"
FILECHOOSER_IFACE = "org.freedesktop.impl.portal.FileChooser"
SETTINGS_IFACE = "org.freedesktop.impl.portal.Settings"
SESSION_IFACE = "org.freedesktop.impl.portal.Session"
REQUEST_IFACE = "org.freedesktop.impl.portal.Request"

PORTAL_ERROR_NOT_FOUND = "org.freedesktop.portal.Error.NotFound"
PORTAL_ERROR_FAILED = "org.freedesktop.portal.Error.Failed"

# Standard XDG Desktop Portal response codes
RESPONSE_OK = 0
RESPONSE_CANCELLED = 1
RESPONSE_OTHER = 2

# ScreenCast bitmasks (Freedesktop org.freedesktop.impl.portal.ScreenCast v4)
SOURCE_TYPE_MONITOR = 1
SOURCE_TYPE_WINDOW = 2
AVAILABLE_SOURCE_TYPES = SOURCE_TYPE_MONITOR | SOURCE_TYPE_WINDOW  # 3

CURSOR_MODE_HIDDEN = 1
CURSOR_MODE_EMBEDDED = 2
AVAILABLE_CURSOR_MODES = CURSOR_MODE_HIDDEN | CURSOR_MODE_EMBEDDED  # 3

SCREENSHOT_PORTAL_VERSION = 2
SCREENCAST_PORTAL_VERSION = 4
SETTINGS_PORTAL_VERSION = 2
SESSION_PORTAL_VERSION = 1

# Appearance defaults (ADR-0003 / Windows 7 Aero Glass light chrome)
APPEARANCE_NAMESPACE = "org.freedesktop.appearance"
AERO7_NAMESPACE = "org.aero7.desktop"

COLOR_SCHEME_PREFER_LIGHT = 2
CONTRAST_NO_PREFERENCE = 0

DEFAULT_GLASS_TINT_HEX = "#3360C8"
DEFAULT_ACCENT_RGB: tuple[float, float, float] = (
    51.0 / 255.0,
    96.0 / 255.0,
    200.0 / 255.0,
)
DEFAULT_COMPOSITOR_SETTINGS: dict[str, Any] = {
    "language": "zh-CN",
    "glass_tint_hex": DEFAULT_GLASS_TINT_HEX,
    "glass_opacity": 0.62,
    "enable_blur": True,
    "taskbar_height": 50,
}

DEFAULT_OUTPUTS: list[dict[str, Any]] = [
    {"name": "HDMI-A-1", "x": 0, "y": 0, "width": 2560, "height": 1440}
]

DEFAULT_IPC_TIMEOUT_S = 5.0
DEFAULT_POLL_INTERVAL_S = 2.5
MAX_NDJSON_LINE_BYTES = 262_144  # 256 KiB safety cap
PNG_SIGNATURE = b"\x89PNG\r\n\x1a\n"

PORTAL_SCREENSHOT_XML = """\
<node>
  <interface name="org.freedesktop.impl.portal.Screenshot">
    <method name="Screenshot">
      <arg name="handle" type="o" direction="in"/>
      <arg name="app_id" type="s" direction="in"/>
      <arg name="parent_window" type="s" direction="in"/>
      <arg name="options" type="a{sv}" direction="in"/>
      <arg name="response" type="u" direction="out"/>
      <arg name="results" type="a{sv}" direction="out"/>
    </method>
    <method name="PickColor">
      <arg name="handle" type="o" direction="in"/>
      <arg name="app_id" type="s" direction="in"/>
      <arg name="parent_window" type="s" direction="in"/>
      <arg name="options" type="a{sv}" direction="in"/>
      <arg name="response" type="u" direction="out"/>
      <arg name="results" type="a{sv}" direction="out"/>
    </method>
    <property name="version" type="u" access="read"/>
  </interface>
</node>
"""

PORTAL_SCREENCAST_XML = """\
<node>
  <interface name="org.freedesktop.impl.portal.ScreenCast">
    <method name="CreateSession">
      <arg name="handle" type="o" direction="in"/>
      <arg name="session_handle" type="o" direction="in"/>
      <arg name="app_id" type="s" direction="in"/>
      <arg name="options" type="a{sv}" direction="in"/>
      <arg name="response" type="u" direction="out"/>
      <arg name="results" type="a{sv}" direction="out"/>
    </method>
    <method name="SelectSources">
      <arg name="handle" type="o" direction="in"/>
      <arg name="session_handle" type="o" direction="in"/>
      <arg name="app_id" type="s" direction="in"/>
      <arg name="options" type="a{sv}" direction="in"/>
      <arg name="response" type="u" direction="out"/>
      <arg name="results" type="a{sv}" direction="out"/>
    </method>
    <method name="Start">
      <arg name="handle" type="o" direction="in"/>
      <arg name="session_handle" type="o" direction="in"/>
      <arg name="app_id" type="s" direction="in"/>
      <arg name="parent_window" type="s" direction="in"/>
      <arg name="options" type="a{sv}" direction="in"/>
      <arg name="response" type="u" direction="out"/>
      <arg name="results" type="a{sv}" direction="out"/>
    </method>
    <property name="AvailableSourceTypes" type="u" access="read"/>
    <property name="AvailableCursorModes" type="u" access="read"/>
    <property name="version" type="u" access="read"/>
  </interface>
</node>
"""

PORTAL_FILECHOOSER_XML = """\
<node>
  <interface name="org.freedesktop.impl.portal.FileChooser">
    <method name="OpenFile">
      <arg name="handle" type="o" direction="in"/>
      <arg name="app_id" type="s" direction="in"/>
      <arg name="parent_window" type="s" direction="in"/>
      <arg name="title" type="s" direction="in"/>
      <arg name="options" type="a{sv}" direction="in"/>
      <arg name="response" type="u" direction="out"/>
      <arg name="results" type="a{sv}" direction="out"/>
    </method>
    <method name="SaveFile">
      <arg name="handle" type="o" direction="in"/>
      <arg name="app_id" type="s" direction="in"/>
      <arg name="parent_window" type="s" direction="in"/>
      <arg name="title" type="s" direction="in"/>
      <arg name="options" type="a{sv}" direction="in"/>
      <arg name="response" type="u" direction="out"/>
      <arg name="results" type="a{sv}" direction="out"/>
    </method>
  </interface>
</node>
"""

PORTAL_SETTINGS_XML = """\
<node>
  <interface name="org.freedesktop.impl.portal.Settings">
    <method name="ReadAll">
      <arg name="namespaces" type="as" direction="in"/>
      <arg name="value" type="a{sa{sv}}" direction="out"/>
    </method>
    <method name="Read">
      <arg name="namespace" type="s" direction="in"/>
      <arg name="key" type="s" direction="in"/>
      <arg name="value" type="v" direction="out"/>
    </method>
    <method name="ReadOne">
      <arg name="namespace" type="s" direction="in"/>
      <arg name="key" type="s" direction="in"/>
      <arg name="value" type="v" direction="out"/>
    </method>
    <signal name="SettingChanged">
      <arg name="namespace" type="s"/>
      <arg name="key" type="s"/>
      <arg name="value" type="v"/>
    </signal>
    <property name="version" type="u" access="read"/>
  </interface>
</node>
"""

PORTAL_SESSION_XML = """\
<node>
  <interface name="org.freedesktop.impl.portal.Session">
    <method name="Close"/>
    <signal name="Closed"/>
    <property name="version" type="u" access="read"/>
  </interface>
</node>
"""

PORTAL_REQUEST_XML = """\
<node>
  <interface name="org.freedesktop.impl.portal.Request">
    <method name="Close"/>
  </interface>
</node>
"""


def resolve_bus_name_owner_flags(*, replace: bool = False) -> Any:
    """
    Return the Session D-Bus ownership flags for `org.freedesktop.impl.portal.desktop.aero7`.

    Always defaults to `Gio.BusNameOwnerFlags.NONE`. Only enables replacement when
    the user explicitly passes `--replace` on the CLI.
    """
    if HAS_GIO:
        if replace:
            return Gio.BusNameOwnerFlags.ALLOW_REPLACEMENT | Gio.BusNameOwnerFlags.REPLACE
        return Gio.BusNameOwnerFlags.NONE
    return 3 if replace else 0


# ---------------------------------------------------------------------------
# Pure-Python Lossless PNG Encoder, Color & Path Utilities
# ---------------------------------------------------------------------------


def _png_chunk(chunk_type: bytes, data: bytes) -> bytes:
    """Build a single PNG chunk: 4-byte BE length + 4-byte type + payload + CRC32."""
    if len(chunk_type) != 4:
        raise ValueError(f"PNG chunk type must be 4 bytes, got {chunk_type!r}")
    crc = zlib.crc32(data, zlib.crc32(chunk_type)) & 0xFFFFFFFF
    return struct.pack(">I", len(data)) + chunk_type + data + struct.pack(">I", crc)


def encode_rgba_png(
    width: int,
    height: int,
    rgba_bytes: bytes | bytearray | memoryview,
    *,
    stride: int | None = None,
    pixel_format: str = "RGBA",
    compress_level: int = 6,
) -> bytes:
    """
    Encode raw 8-bit RGBA (or BGRA) pixel bytes into a valid lossless PNG byte stream
    using Python stdlib `zlib` and `struct` only (zero third-party image deps).

    Uses PNG color type 6 (Truecolor + Alpha, 8-bit per channel), filter type 0 (None)
    per scanline, and standard `IHDR` + `IDAT` + `IEND` chunks with IEEE CRC32.
    """
    if not isinstance(width, int) or not isinstance(height, int) or width <= 0 or height <= 0:
        raise ValueError(f"Invalid PNG dimensions: {width}x{height}")

    row_bytes = width * 4
    row_stride = row_bytes if stride is None else int(stride)
    if row_stride < row_bytes:
        raise ValueError(f"Row stride {row_stride} is smaller than width*4 ({row_bytes})")

    mv = memoryview(rgba_bytes)
    if mv.ndim != 1 or mv.itemsize != 1:
        mv = mv.cast("B")

    required_bytes = row_stride * (height - 1) + row_bytes
    if len(mv) < required_bytes:
        raise ValueError(
            f"Insufficient pixel buffer: need at least {required_bytes} bytes, got {len(mv)}"
        )

    fmt_upper = str(pixel_format or "RGBA").strip().upper()
    if fmt_upper not in ("RGBA", "BGRA"):
        raise ValueError(f"Unsupported pixel format {pixel_format!r}; expected 'RGBA' or 'BGRA'")

    dst_stride = row_bytes + 1
    scanlines = bytearray(height * dst_stride)
    if fmt_upper == "RGBA":
        for y in range(height):
            src_off = y * row_stride
            dst_off = y * dst_stride
            scanlines[dst_off] = 0  # Filter type 0 (None)
            scanlines[dst_off + 1 : dst_off + dst_stride] = mv[src_off : src_off + row_bytes]
    else:
        # Convert BGRA -> RGBA per scanline
        for y in range(height):
            src_off = y * row_stride
            dst_off = y * dst_stride
            scanlines[dst_off] = 0
            row = bytearray(mv[src_off : src_off + row_bytes])
            row[0::4], row[2::4] = row[2::4], row[0::4]
            scanlines[dst_off + 1 : dst_off + dst_stride] = row

    ihdr_data = struct.pack(">IIBBBBB", width, height, 8, 6, 0, 0, 0)
    compressed = zlib.compress(scanlines, level=compress_level)

    return (
        PNG_SIGNATURE
        + _png_chunk(b"IHDR", ihdr_data)
        + _png_chunk(b"IDAT", compressed)
        + _png_chunk(b"IEND", b"")
    )


_HEX_COLOR_RE = re.compile(r"^#?(?:([0-9a-fA-F]{3})|([0-9a-fA-F]{6})|([0-9a-fA-F]{8}))$")


def parse_hex_color_rgb(
    hex_color: str | None,
    *,
    default: tuple[float, float, float] = DEFAULT_ACCENT_RGB,
) -> tuple[float, float, float]:
    """
    Parse `#RRGGBB`, `#RGB`, or `#AARRGGBB` hex tint string into normalized `(r, g, b)`
    floats in `[0.0, 1.0]` for `org.freedesktop.appearance.accent-color`.
    """
    if not isinstance(hex_color, str):
        return default
    m = _HEX_COLOR_RE.match(hex_color.strip())
    if not m:
        return default
    short3, full6, argb8 = m.groups()
    if short3:
        r = int(short3[0] * 2, 16)
        g = int(short3[1] * 2, 16)
        b = int(short3[2] * 2, 16)
    elif full6:
        r = int(full6[0:2], 16)
        g = int(full6[2:4], 16)
        b = int(full6[4:6], 16)
    else:
        # 8-digit ARGB (e.g. #FF3360C8 -> RGB = 33, 60, C8)
        r = int(argb8[2:4], 16)
        g = int(argb8[4:6], 16)
        b = int(argb8[6:8], 16)
    return (r / 255.0, g / 255.0, b / 255.0)


def path_to_file_uri(path: str | Path) -> str:
    """
    Convert a local filesystem path (POSIX or Windows) into a standards-compliant
    `file://` URI, preserving existing `file://` URIs verbatim.
    """
    if isinstance(path, str):
        stripped = path.strip()
        if stripped.startswith("file://"):
            return stripped
        # Preserve pure POSIX absolute paths cleanly even when unit-tested on Windows
        if stripped.startswith("/") and not (len(stripped) >= 3 and stripped[2] == ":"):
            return "file://" + urllib.parse.quote(stripped, safe="/:@!$&'()*+,;=-._~")
        return Path(stripped).resolve().as_uri()
    return path.resolve().as_uri()


def _parse_user_dirs_pictures(user_dirs_file: Path, home: Path) -> Path | None:
    """Parse `XDG_PICTURES_DIR=...` from `~/.config/user-dirs.dirs` if present."""
    try:
        text = user_dirs_file.read_text(encoding="utf-8", errors="replace")
    except OSError:
        return None
    for raw_line in text.splitlines():
        line = raw_line.strip()
        if not line or line.startswith("#") or not line.startswith("XDG_PICTURES_DIR="):
            continue
        val = line.split("=", 1)[1].strip()
        if len(val) >= 2 and val[0] == val[-1] and val[0] in ('"', "'"):
            val = val[1:-1]
        if val.startswith("$HOME/"):
            return home / val[len("$HOME/") :]
        if val == "$HOME":
            return home
        if val:
            return Path(val)
    return None


def resolve_pictures_dir(
    *,
    env: Mapping[str, str] | None = None,
    home: Path | None = None,
) -> Path:
    """Resolve `XDG_PICTURES_DIR` (env -> `~/.config/user-dirs.dirs` -> `~/Pictures`)."""
    env_map = os.environ if env is None else env
    home_dir = Path.home() if home is None else Path(home)

    env_pic = env_map.get("XDG_PICTURES_DIR", "").strip()
    if env_pic:
        return Path(env_pic)

    xdg_cfg = env_map.get("XDG_CONFIG_HOME", "").strip()
    cfg_dir = Path(xdg_cfg) if xdg_cfg else (home_dir / ".config")
    parsed = _parse_user_dirs_pictures(cfg_dir / "user-dirs.dirs", home_dir)
    if parsed is not None:
        return parsed
    return home_dir / "Pictures"


def default_compositor_socket_path(*, env: Mapping[str, str] | None = None) -> Path:
    """Compute default `$XDG_RUNTIME_DIR/aero7-dwm-portal.sock` IPC path."""
    env_map = os.environ if env is None else env
    override = env_map.get("AERO7_DWM_PORTAL_SOCK", "").strip()
    if override:
        return Path(override)
    runtime_dir = env_map.get("XDG_RUNTIME_DIR", "").strip()
    if runtime_dir:
        return Path(runtime_dir) / "aero7-dwm-portal.sock"
    return Path(tempfile.gettempdir()) / "aero7-dwm-portal.sock"


def _clamp_unit(value: Any, fallback: float = 0.0) -> float:
    try:
        v = float(value)
    except (TypeError, ValueError):
        return fallback
    if v < 0.0:
        return 0.0
    if v > 1.0:
        return 1.0
    return v


# ---------------------------------------------------------------------------
# Compositor Portal IPC Client (NDJSON over Unix Domain Socket)
# ---------------------------------------------------------------------------


class CompositorIpcError(RuntimeError):
    """Raised when `aero7-dwm` portal IPC fails, times out, or returns an error."""


class CompositorPortalClient:
    """
    Thread-safe NDJSON client for `aero7-dwm`'s portal Unix domain socket
    (`$XDG_RUNTIME_DIR/aero7-dwm-portal.sock`).

    Supports an injectable `sock_factory` returning a connected socket-like object
    (e.g. `socket.socketpair()` in unit tests on Windows & Linux).
    """

    def __init__(
        self,
        socket_path: str | Path | None = None,
        *,
        timeout_s: float = DEFAULT_IPC_TIMEOUT_S,
        sock_factory: Callable[[], socket.socket] | None = None,
    ) -> None:
        self.socket_path = (
            Path(socket_path) if socket_path is not None else default_compositor_socket_path()
        )
        self.timeout_s = max(0.1, float(timeout_s))
        self._sock_factory = sock_factory
        self._sock: socket.socket | None = None
        self._recv_buf = bytearray()
        self._next_id = 0
        self._lock = threading.Lock()
        self._last_outputs: list[dict[str, Any]] = []

    @property
    def last_outputs(self) -> list[dict[str, Any]]:
        """Most recently observed compositor outputs from `ping()`."""
        return [dict(item) for item in self._last_outputs]

    def close(self) -> None:
        with self._lock:
            self._close_locked()

    def __enter__(self) -> CompositorPortalClient:
        return self

    def __exit__(self, *_exc: Any) -> None:
        self.close()

    def _close_locked(self) -> None:
        if self._sock is not None:
            try:
                self._sock.close()
            except OSError:
                pass
            self._sock = None
        self._recv_buf.clear()

    def _connect_locked(self) -> socket.socket:
        if self._sock is not None:
            return self._sock
        if self._sock_factory is not None:
            sock = self._sock_factory()
            sock.settimeout(self.timeout_s)
            self._sock = sock
            self._recv_buf.clear()
            return sock

        if not hasattr(socket, "AF_UNIX"):
            raise CompositorIpcError("AF_UNIX sockets are unavailable on this platform")
        sock = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
        sock.settimeout(self.timeout_s)
        try:
            sock.connect(str(self.socket_path))
        except OSError as exc:
            sock.close()
            raise CompositorIpcError(
                f"Cannot connect to compositor portal socket {self.socket_path}: {exc}"
            ) from exc
        self._sock = sock
        self._recv_buf.clear()
        return sock

    def _read_line_locked(self, sock: socket.socket) -> str:
        deadline = time.monotonic() + self.timeout_s
        while True:
            nl_idx = self._recv_buf.find(b"\n")
            if nl_idx != -1:
                raw = bytes(self._recv_buf[:nl_idx])
                del self._recv_buf[: nl_idx + 1]
                return raw.decode("utf-8", errors="replace").strip()

            remaining = deadline - time.monotonic()
            if remaining <= 0:
                raise TimeoutError("Timed out waiting for compositor NDJSON reply")

            sock.settimeout(max(0.05, remaining))
            chunk = sock.recv(65536)
            if not chunk:
                if self._recv_buf:
                    raw = bytes(self._recv_buf)
                    self._recv_buf.clear()
                    return raw.decode("utf-8", errors="replace").strip()
                raise EOFError("Compositor portal socket closed before reply")

            self._recv_buf.extend(chunk)
            if len(self._recv_buf) > MAX_NDJSON_LINE_BYTES:
                self._recv_buf.clear()
                raise CompositorIpcError(
                    f"Compositor NDJSON reply exceeded {MAX_NDJSON_LINE_BYTES} bytes"
                )

    def send_command(self, cmd: str, **params: Any) -> dict[str, Any]:
        """Send one NDJSON command and return the parsed JSON reply dictionary."""
        with self._lock:
            self._next_id += 1
            req_id = self._next_id
            payload_obj: dict[str, Any] = {"id": req_id, "cmd": cmd}
            payload_obj.update(params)
            wire = (json.dumps(payload_obj, ensure_ascii=False, separators=(",", ":")) + "\n").encode(
                "utf-8"
            )

            last_exc: Exception | None = None
            for attempt in range(2):
                reused = self._sock is not None
                try:
                    sock = self._connect_locked()
                    sock.settimeout(self.timeout_s)
                    sock.sendall(wire)
                    line = self._read_line_locked(sock)
                except (BrokenPipeError, ConnectionResetError, EOFError, TimeoutError, OSError) as exc:
                    last_exc = exc
                    old_sock = self._sock
                    self._close_locked()
                    # Reconnect once if a previously pooled connection went stale
                    if attempt == 0 and reused:
                        try:
                            new_sock = self._connect_locked()
                        except CompositorIpcError as conn_exc:
                            last_exc = conn_exc
                            break
                        if new_sock is old_sock:
                            break
                        continue
                    break

                if not line:
                    last_exc = CompositorIpcError("Empty NDJSON line received from compositor")
                    self._close_locked()
                    break

                try:
                    reply = json.loads(line)
                except json.JSONDecodeError as exc:
                    self._close_locked()
                    raise CompositorIpcError(
                        f"Malformed JSON reply from compositor for {cmd!r}: {exc}"
                    ) from exc

                if not isinstance(reply, dict):
                    raise CompositorIpcError(
                        f"Expected JSON object reply for {cmd!r}, got {type(reply).__name__}"
                    )
                return reply

            raise CompositorIpcError(
                f"Compositor IPC command {cmd!r} failed: {last_exc}"
            ) from last_exc

    def ping(self) -> dict[str, Any]:
        """Query compositor version and output geometry list."""
        reply = self.send_command("ping")
        if not reply.get("ok"):
            raise CompositorIpcError(f"Compositor ping failed: {reply.get('error', reply)}")
        outputs = reply.get("outputs")
        if isinstance(outputs, list):
            parsed: list[dict[str, Any]] = []
            for item in outputs:
                if isinstance(item, dict):
                    parsed.append(
                        {
                            "name": str(item.get("name", "output-0")),
                            "x": int(item.get("x", 0)),
                            "y": int(item.get("y", 0)),
                            "width": max(1, int(item.get("width", 2560))),
                            "height": max(1, int(item.get("height", 1440))),
                        }
                    )
            self._last_outputs = parsed
        return reply

    def capture_frame(self, out_path: str | Path) -> dict[str, Any]:
        """Request compositor to dump the current frame as raw RGBA pixels to `out_path`."""
        reply = self.send_command("capture_frame", out_path=str(out_path))
        if not reply.get("ok"):
            raise CompositorIpcError(
                f"Compositor capture_frame failed: {reply.get('error', reply)}"
            )
        return reply

    def capture_png(
        self,
        dest_path: str | Path,
        *,
        raw_temp_dir: str | Path | None = None,
    ) -> str:
        """
        Capture a live RGBA frame from `aero7-dwm`, encode it to a lossless PNG at
        `dest_path`, delete the temporary raw RGBA file, and return its `file://` URI.
        """
        temp_dir = Path(raw_temp_dir) if raw_temp_dir is not None else Path(tempfile.gettempdir())
        temp_dir.mkdir(parents=True, exist_ok=True)
        raw_path = temp_dir / f"aero7_portal_raw_{os.getpid()}_{uuid.uuid4().hex[:10]}.rgba"
        reply_path: Path | None = None
        try:
            reply = self.capture_frame(raw_path)
            width = int(reply.get("width", 0))
            height = int(reply.get("height", 0))
            stride = int(reply.get("stride", width * 4))
            pixel_format = str(reply.get("format", "RGBA"))
            actual_raw = Path(reply["path"]) if reply.get("path") else raw_path
            reply_path = actual_raw

            try:
                raw_bytes = actual_raw.read_bytes()
            except OSError as exc:
                raise CompositorIpcError(
                    f"Failed to read raw frame dump {actual_raw}: {exc}"
                ) from exc

            png_bytes = encode_rgba_png(
                width,
                height,
                raw_bytes,
                stride=stride,
                pixel_format=pixel_format,
            )
            dest = Path(dest_path)
            dest.parent.mkdir(parents=True, exist_ok=True)
            dest.write_bytes(png_bytes)
            return path_to_file_uri(dest)
        finally:
            for candidate in {raw_path, reply_path}:
                if candidate is not None:
                    try:
                        candidate.unlink(missing_ok=True)
                    except OSError:
                        pass

    def pick_color(self, x: int, y: int) -> tuple[float, float, float]:
        """Sample normalized `(r, g, b)` color at compositor logical coordinates `(x, y)`."""
        reply = self.send_command("pick_color", x=int(x), y=int(y))
        if not reply.get("ok"):
            raise CompositorIpcError(f"Compositor pick_color failed: {reply.get('error', reply)}")
        return (
            _clamp_unit(reply.get("r"), 0.0),
            _clamp_unit(reply.get("g"), 0.0),
            _clamp_unit(reply.get("b"), 0.0),
        )

    def get_settings(self) -> dict[str, Any]:
        """Fetch live Aero7 glass/language/taskbar settings from compositor."""
        reply = self.send_command("get_settings")
        if not reply.get("ok"):
            raise CompositorIpcError(
                f"Compositor get_settings failed: {reply.get('error', reply)}"
            )
        return reply


# ---------------------------------------------------------------------------
# Portal Backend 1: org.freedesktop.impl.portal.Screenshot
# ---------------------------------------------------------------------------


class ScreenshotBackend:
    """
    Pure-Python implementation of `org.freedesktop.impl.portal.Screenshot`.

    Captures live frames from `aero7-dwm` IPC into lossless PNGs under
    `~/Pictures/Screenshots/Aero7_<YYYYMMDD_HHMMSS>.png` (respecting `XDG_PICTURES_DIR`).
    """

    version = SCREENSHOT_PORTAL_VERSION

    def __init__(
        self,
        client: CompositorPortalClient,
        *,
        screenshots_dir: Path | None = None,
        clock: Callable[[], datetime.datetime] | None = None,
        raw_temp_dir: Path | None = None,
    ) -> None:
        self.client = client
        self._screenshots_dir = screenshots_dir
        self._clock = clock or datetime.datetime.now
        self._raw_temp_dir = raw_temp_dir

    def _resolve_screenshots_dir(self) -> Path:
        if self._screenshots_dir is not None:
            return Path(self._screenshots_dir)
        return resolve_pictures_dir() / "Screenshots"

    def _allocate_screenshot_path(self) -> Path:
        out_dir = self._resolve_screenshots_dir()
        out_dir.mkdir(parents=True, exist_ok=True)
        stamp = self._clock().strftime("%Y%m%d_%H%M%S")
        candidate = out_dir / f"Aero7_{stamp}.png"
        if not candidate.exists():
            return candidate
        for idx in range(1, 1000):
            alt = out_dir / f"Aero7_{stamp}_{idx:02d}.png"
            if not alt.exists():
                return alt
        return out_dir / f"Aero7_{stamp}_{uuid.uuid4().hex[:6]}.png"

    def screenshot(
        self,
        handle: str,
        app_id: str,
        parent_window: str,
        options: Mapping[str, Any] | None = None,
    ) -> tuple[int, dict[str, Any]]:
        """Handle `Screenshot(handle, app_id, parent_window, options) -> (u, a{sv})`."""
        _ = (handle, app_id, parent_window, options)
        try:
            dest_path = self._allocate_screenshot_path()
            uri = self.client.capture_png(dest_path, raw_temp_dir=self._raw_temp_dir)
            return RESPONSE_OK, {"uri": uri}
        except (CompositorIpcError, ValueError, OSError) as exc:
            LOG.warning("Screenshot failed (compositor unreachable or IPC error): %s", exc)
            return RESPONSE_OTHER, {}

    def pick_color(
        self,
        handle: str,
        app_id: str,
        parent_window: str,
        options: Mapping[str, Any] | None = None,
    ) -> tuple[int, dict[str, Any]]:
        """Handle `PickColor(handle, app_id, parent_window, options) -> (u, a{sv})`."""
        _ = (handle, app_id, parent_window)
        opts = options or {}
        if "x" in opts and "y" in opts:
            try:
                px, py = int(opts["x"]), int(opts["y"])
            except (TypeError, ValueError):
                px, py = 1280, 720
        elif self.client.last_outputs:
            primary = self.client.last_outputs[0]
            px = int(primary.get("x", 0)) + int(primary.get("width", 2560)) // 2
            py = int(primary.get("y", 0)) + int(primary.get("height", 1440)) // 2
        else:
            px, py = 1280, 720

        try:
            rgb = self.client.pick_color(px, py)
            return RESPONSE_OK, {"color": rgb}
        except (CompositorIpcError, OSError) as exc:
            LOG.warning("PickColor failed: %s", exc)
            return RESPONSE_OTHER, {}

    # Freedesktop D-Bus method aliases
    Screenshot = screenshot
    PickColor = pick_color


# ---------------------------------------------------------------------------
# Portal Backend 2: org.freedesktop.impl.portal.ScreenCast & SessionManager
# ---------------------------------------------------------------------------


@dataclass
class ScreenCastSession:
    """State for an active `org.freedesktop.impl.portal.ScreenCast` session."""

    session_handle: str
    app_id: str
    options: dict[str, Any] = field(default_factory=dict)
    source_types: int = SOURCE_TYPE_MONITOR
    multiple: bool = False
    cursor_mode: int = CURSOR_MODE_EMBEDDED
    started: bool = False
    closed: bool = False
    streams: list[tuple[int, dict[str, Any]]] = field(default_factory=list)
    stop_event: threading.Event = field(default_factory=threading.Event)
    feeder_procs: list[Any] = field(default_factory=list)
    feeder_threads: list[threading.Thread] = field(default_factory=list)


class SessionManager:
    """Thread-safe registry managing ScreenCast portal sessions and teardown."""

    def __init__(
        self,
        *,
        on_session_created: Callable[[str], None] | None = None,
        on_session_closed: Callable[[str], None] | None = None,
    ) -> None:
        self._lock = threading.Lock()
        self._sessions: dict[str, ScreenCastSession] = {}
        self._on_session_created = on_session_created
        self._on_session_closed = on_session_closed

    def set_callbacks(
        self,
        *,
        on_session_created: Callable[[str], None] | None = None,
        on_session_closed: Callable[[str], None] | None = None,
    ) -> None:
        with self._lock:
            if on_session_created is not None:
                self._on_session_created = on_session_created
            if on_session_closed is not None:
                self._on_session_closed = on_session_closed

    def create(
        self,
        session_handle: str,
        app_id: str,
        options: Mapping[str, Any] | None = None,
    ) -> ScreenCastSession:
        if not session_handle or not session_handle.startswith("/"):
            raise ValueError(f"Invalid session handle: {session_handle!r}")
        with self._lock:
            if session_handle in self._sessions:
                raise ValueError(f"Session already exists: {session_handle}")
            session = ScreenCastSession(
                session_handle=session_handle,
                app_id=app_id,
                options=dict(options or {}),
            )
            self._sessions[session_handle] = session
            cb = self._on_session_created
        if cb is not None:
            try:
                cb(session_handle)
            except Exception as exc:
                LOG.debug("on_session_created callback error for %s: %s", session_handle, exc)
        return session

    def get(self, session_handle: str) -> ScreenCastSession | None:
        with self._lock:
            return self._sessions.get(session_handle)

    def list_handles(self) -> list[str]:
        with self._lock:
            return list(self._sessions.keys())

    def close(self, session_handle: str) -> bool:
        with self._lock:
            session = self._sessions.pop(session_handle, None)
            cb = self._on_session_closed
        if session is None:
            return False

        session.closed = True
        session.stop_event.set()

        for proc in session.feeder_procs:
            # Terminate child FIRST so its read end closes and unblocks any in-flight
            # `proc.stdin.write()` with BrokenPipeError (prevents BufferedWriter lock deadlock!).
            try:
                proc.terminate()
                proc.wait(timeout=1.0)
            except Exception:
                try:
                    proc.kill()
                    proc.wait(timeout=1.0)
                except Exception:
                    pass
        for thread in session.feeder_threads:
            if thread.is_alive() and thread is not threading.current_thread():
                thread.join(timeout=1.5)
        session.feeder_threads.clear()

        for proc in session.feeder_procs:
            try:
                if getattr(proc, "stdin", None) is not None:
                    proc.stdin.close()
            except Exception:
                pass
        session.feeder_procs.clear()

        if cb is not None:
            try:
                cb(session_handle)
            except Exception as exc:
                LOG.debug("on_session_closed callback error for %s: %s", session_handle, exc)
        return True

    def close_all(self) -> int:
        handles = self.list_handles()
        closed_count = 0
        for handle in handles:
            if self.close(handle):
                closed_count += 1
        return closed_count


class ScreenCastBackend:
    """
    Pure-Python implementation of `org.freedesktop.impl.portal.ScreenCast` (version 4).

    Queries `aero7-dwm` `ping` outputs, allocates stream descriptors with real output
    geometry, and optionally spawns a PipeWire GStreamer feeder (`gst-launch-1.0` ->
    `pipewiresink`) when PipeWire + live compositor capture are available, otherwise
    gracefully publishing a valid virtual SHM stream node ID.
    """

    available_source_types = AVAILABLE_SOURCE_TYPES  # 3 (Monitor + Window)
    available_cursor_modes = AVAILABLE_CURSOR_MODES  # 3 (Hidden + Embedded)
    AvailableSourceTypes = AVAILABLE_SOURCE_TYPES
    AvailableCursorModes = AVAILABLE_CURSOR_MODES
    version = SCREENCAST_PORTAL_VERSION  # 4

    def __init__(
        self,
        client: CompositorPortalClient,
        sessions: SessionManager | None = None,
        *,
        enable_pipewire: bool = True,
        gst_launch_bin: str | None = None,
        initial_node_id: int = 42001,
        feeder_fps: int = 10,
    ) -> None:
        self.client = client
        self.sessions = sessions if sessions is not None else SessionManager()
        self.enable_pipewire = enable_pipewire
        self._gst_launch_bin = gst_launch_bin
        self._node_id_lock = threading.Lock()
        self._next_node_id = max(1, int(initial_node_id))
        self._feeder_fps = max(1, int(feeder_fps))

    def _allocate_node_id(self) -> int:
        with self._node_id_lock:
            node_id = self._next_node_id
            self._next_node_id += 1
            return node_id

    def create_session(
        self,
        handle: str,
        session_handle: str,
        app_id: str,
        options: Mapping[str, Any] | None = None,
    ) -> tuple[int, dict[str, Any]]:
        _ = handle
        try:
            self.sessions.create(session_handle, app_id, options)
        except ValueError as exc:
            LOG.warning("ScreenCast.CreateSession rejected: %s", exc)
            return RESPONSE_OTHER, {}
        return RESPONSE_OK, {}

    def select_sources(
        self,
        handle: str,
        session_handle: str,
        app_id: str,
        options: Mapping[str, Any] | None = None,
    ) -> tuple[int, dict[str, Any]]:
        _ = (handle, app_id)
        session = self.sessions.get(session_handle)
        if session is None or session.closed:
            LOG.warning("ScreenCast.SelectSources for unknown session %s", session_handle)
            return RESPONSE_OTHER, {}

        opts = options or {}
        req_types = int(opts.get("types", SOURCE_TYPE_MONITOR)) & AVAILABLE_SOURCE_TYPES
        session.source_types = req_types if req_types else SOURCE_TYPE_MONITOR
        session.multiple = bool(opts.get("multiple", False))
        req_cursor = int(opts.get("cursor_mode", CURSOR_MODE_EMBEDDED)) & AVAILABLE_CURSOR_MODES
        session.cursor_mode = req_cursor if req_cursor else CURSOR_MODE_EMBEDDED
        return RESPONSE_OK, {}

    def _pipewire_socket_available(self) -> bool:
        runtime_dir = os.environ.get("XDG_RUNTIME_DIR", "").strip()
        if not runtime_dir:
            return False
        return (Path(runtime_dir) / "pipewire-0").exists()

    def _resolve_gst_launch(self) -> str | None:
        if self._gst_launch_bin is not None:
            return self._gst_launch_bin if Path(self._gst_launch_bin).exists() else None
        return shutil.which("gst-launch-1.0")

    def _resolve_pw_dump(self) -> str | None:
        return shutil.which("pw-dump")

    def _resolve_wpctl(self) -> str | None:
        return shutil.which("wpctl")

    def _discover_pipewire_node_id(self, stream_name: str, timeout_s: float = 1.5) -> int | None:
        """
        Query live PipeWire graph (`pw-dump` or WirePlumber `wpctl status -n`) for the real
        object ID of `stream_name` created by `pipewiresink`, so ScreenCast clients (OBS/browsers)
        receive the exact live PipeWire Video/Source node ID instead of a synthetic placeholder.
        """
        pw_dump = self._resolve_pw_dump()
        wpctl = self._resolve_wpctl()
        if (not pw_dump and not wpctl) or not self._pipewire_socket_available():
            return None
        deadline = time.monotonic() + timeout_s
        while time.monotonic() < deadline:
            if pw_dump:
                try:
                    out = subprocess.check_output(
                        [pw_dump],
                        stderr=subprocess.DEVNULL,
                        timeout=1.0,
                        text=True,
                    )
                    objs = json.loads(out)
                    if isinstance(objs, list):
                        for obj in objs:
                            if not isinstance(obj, dict):
                                continue
                            if obj.get("type") != "PipeWire:Interface:Node":
                                continue
                            props = (obj.get("info") or {}).get("props") or {}
                            if props.get("node.name") == stream_name:
                                nid = obj.get("id")
                                if isinstance(nid, int) and nid > 0:
                                    return nid
                except Exception:
                    pass
            if wpctl:
                try:
                    out = subprocess.check_output(
                        [wpctl, "status", "-n"],
                        stderr=subprocess.DEVNULL,
                        timeout=1.0,
                        text=True,
                    )
                    for ln in out.splitlines():
                        if stream_name in ln:
                            m = re.search(r"(\d+)\.\s+" + re.escape(stream_name) + r"\b", ln)
                            if m:
                                nid = int(m.group(1))
                                if nid > 0:
                                    return nid
                except Exception:
                    pass
            time.sleep(0.06)
        return None

    def _shm_frame_path(self, node_id: int) -> Path:
        """Prefer RAM-backed `/dev/shm` (zero disk writes) for live ScreenCast frame ring."""
        shm_dir = Path("/dev/shm")
        base = shm_dir if shm_dir.is_dir() and os.access(shm_dir, os.W_OK) else Path(tempfile.gettempdir())
        return base / f"aero7_pw_shm_{os.getpid()}_{node_id}_{uuid.uuid4().hex[:6]}.rgba"

    def _maybe_start_pipewire_feeder(
        self,
        session: ScreenCastSession,
        node_id: int,
        width: int,
        height: int,
    ) -> tuple[bool, int]:
        """
        Spawn `gst-launch-1.0` feeding `pipewiresink` from RAM-backed `/dev/shm` live compositor
        RGBA captures (zero disk I/O), and resolve the real PipeWire node ID via `pw-dump`.
        Returns `(started, effective_node_id)`.
        """
        if not self.enable_pipewire:
            return False, node_id
        gst_bin = self._resolve_gst_launch()
        if not gst_bin or not self._pipewire_socket_available():
            return False, node_id

        stream_name = f"aero7-dwm-cast-{os.getpid()}-{node_id}"
        argv = [
            gst_bin,
            "-q",
            "fdsrc",
            "fd=0",
            "!",
            "rawvideoparse",
            "format=rgba",
            f"width={width}",
            f"height={height}",
            f"framerate={self._feeder_fps}/1",
            "!",
            "videoconvert",
            "!",
            "queue",
            "max-size-buffers=2",
            "leaky=downstream",
            "!",
            "pipewiresink",
            f"stream-properties=props,media.class=Video/Source,node.name={stream_name}",
        ]
        try:
            proc = subprocess.Popen(
                argv,
                stdin=subprocess.PIPE,
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
            )
        except OSError as exc:
            LOG.info("PipeWire GStreamer feeder unavailable (%s); using virtual SHM node %d", exc, node_id)
            return False, node_id

        session.feeder_procs.append(proc)
        frame_interval = 1.0 / float(self._feeder_fps)

        def _feeder_loop() -> None:
            shm_path = self._shm_frame_path(node_id)
            try:
                while not session.stop_event.is_set() and proc.poll() is None:
                    t0 = time.monotonic()
                    try:
                        reply = self.client.capture_frame(shm_path)
                        actual = Path(reply["path"]) if reply.get("path") else shm_path
                        data = actual.read_bytes()
                        if proc.stdin is not None:
                            proc.stdin.write(data)
                            proc.stdin.flush()
                    except Exception:
                        break
                    elapsed = time.monotonic() - t0
                    if elapsed < frame_interval:
                        session.stop_event.wait(frame_interval - elapsed)
            finally:
                shm_path.unlink(missing_ok=True)

        thread = threading.Thread(
            target=_feeder_loop,
            name=f"aero7-pw-feed-{node_id}",
            daemon=True,
        )
        session.feeder_threads.append(thread)
        thread.start()

        # Discover real PipeWire graph node ID once pipewiresink registers its Video/Source node
        real_id = self._discover_pipewire_node_id(stream_name)
        effective_id = real_id if real_id is not None else node_id
        LOG.info(
            "PipeWire ScreenCast feeder active: stream=%s node_id=%d (real=%s)",
            stream_name,
            effective_id,
            real_id is not None,
        )
        return True, effective_id

    def start(
        self,
        handle: str,
        session_handle: str,
        app_id: str,
        parent_window: str,
        options: Mapping[str, Any] | None = None,
    ) -> tuple[int, dict[str, Any]]:
        _ = (handle, app_id, parent_window, options)
        session = self.sessions.get(session_handle)
        if session is None or session.closed:
            LOG.warning("ScreenCast.Start for unknown session %s", session_handle)
            return RESPONSE_OTHER, {}

        live_capture = False
        outputs: list[dict[str, Any]] = []
        try:
            ping_reply = self.client.ping()
            raw_outputs = ping_reply.get("outputs")
            if isinstance(raw_outputs, list) and raw_outputs:
                outputs = [
                    {
                        "name": str(o.get("name", f"output-{idx}")),
                        "x": int(o.get("x", 0)),
                        "y": int(o.get("y", 0)),
                        "width": max(1, int(o.get("width", 2560))),
                        "height": max(1, int(o.get("height", 1440))),
                    }
                    for idx, o in enumerate(raw_outputs)
                    if isinstance(o, dict)
                ]
                live_capture = True
        except CompositorIpcError as exc:
            LOG.info("ScreenCast.Start compositor ping unavailable (%s); using virtual output", exc)

        if not outputs:
            outputs = [dict(o) for o in DEFAULT_OUTPUTS]

        selected_outputs = outputs if session.multiple else outputs[:1]
        stream_source_type = (
            SOURCE_TYPE_MONITOR
            if (session.source_types & SOURCE_TYPE_MONITOR)
            else SOURCE_TYPE_WINDOW
        )

        streams: list[tuple[int, dict[str, Any]]] = []
        for out in selected_outputs:
            node_id = self._allocate_node_id()
            ox, oy = int(out["x"]), int(out["y"])
            ow, oh = int(out["width"]), int(out["height"])
            if live_capture:
                _started, node_id = self._maybe_start_pipewire_feeder(session, node_id, ow, oh)
            stream_props: dict[str, Any] = {
                "position": (ox, oy),
                "size": (ow, oh),
                "source_type": stream_source_type,
            }
            streams.append((node_id, stream_props))

        session.streams = streams
        session.started = True
        return RESPONSE_OK, {"streams": streams}

    def close_session(self, session_handle: str) -> bool:
        return self.sessions.close(session_handle)

    # Freedesktop D-Bus method aliases
    CreateSession = create_session
    SelectSources = select_sources
    Start = start


# ---------------------------------------------------------------------------
# Portal Backend 3: org.freedesktop.impl.portal.FileChooser
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class FileFilterSpec:
    """Normalized Freedesktop FileChooser filter `(name, [(kind, pattern), ...])`."""

    name: str
    patterns: tuple[tuple[int, str], ...]

    def to_dbus_tuple(self) -> tuple[str, list[tuple[int, str]]]:
        return (self.name, list(self.patterns))


@dataclass
class FileChooserOptions:
    """Normalized options parsed from `OpenFile` / `SaveFile` portal calls."""

    mode: str = "open"
    modal: bool = True
    multiple: bool = False
    directory: bool = False
    accept_label: str = ""
    current_name: str = ""
    current_folder: str = ""
    current_file: str = ""
    filters: list[FileFilterSpec] = field(default_factory=list)
    current_filter: FileFilterSpec | None = None


def _decode_dbus_path_bytes(value: Any) -> str:
    """
    Decode Freedesktop `ay` (NUL-terminated byte array) or string path option into
    a clean filesystem path string.
    """
    if value is None:
        return ""
    if isinstance(value, str):
        return value.rstrip("\x00")
    if isinstance(value, (bytes, bytearray, memoryview)):
        raw = bytes(value).split(b"\x00", 1)[0]
        return raw.decode("utf-8", errors="surrogateescape")
    if isinstance(value, (list, tuple)):
        try:
            raw = bytes(int(b) & 0xFF for b in value).split(b"\x00", 1)[0]
            return raw.decode("utf-8", errors="surrogateescape")
        except (TypeError, ValueError):
            return ""
    return str(value).rstrip("\x00")


def _parse_single_filter(raw: Any) -> FileFilterSpec | None:
    if isinstance(raw, FileFilterSpec):
        return raw
    if not isinstance(raw, (list, tuple)) or len(raw) != 2:
        return None
    name, raw_rules = raw
    if not isinstance(name, str) or not isinstance(raw_rules, (list, tuple)):
        return None
    rules: list[tuple[int, str]] = []
    for rule in raw_rules:
        if isinstance(rule, (list, tuple)) and len(rule) == 2:
            try:
                kind = int(rule[0])
            except (TypeError, ValueError):
                continue
            pat = str(rule[1]).strip()
            if kind in (0, 1) and pat:
                rules.append((kind, pat))
    return FileFilterSpec(name=name, patterns=tuple(rules))


def parse_file_chooser_options(
    options: Mapping[str, Any] | None,
    *,
    mode: str = "open",
) -> FileChooserOptions:
    """Parse Freedesktop `OpenFile` / `SaveFile` `a{sv}` options into `FileChooserOptions`."""
    opts = options or {}
    norm_mode = "save" if str(mode).lower() == "save" else "open"

    filters: list[FileFilterSpec] = []
    raw_filters = opts.get("filters")
    if isinstance(raw_filters, (list, tuple)):
        for entry in raw_filters:
            spec = _parse_single_filter(entry)
            if spec is not None:
                filters.append(spec)

    current_filter = _parse_single_filter(opts.get("current_filter"))

    return FileChooserOptions(
        mode=norm_mode,
        modal=bool(opts.get("modal", True)),
        multiple=bool(opts.get("multiple", False)) if norm_mode == "open" else False,
        directory=bool(opts.get("directory", False)) if norm_mode == "open" else False,
        accept_label=str(opts.get("accept_label", "") or "").strip(),
        current_name=str(opts.get("current_name", "") or "").strip(),
        current_folder=_decode_dbus_path_bytes(opts.get("current_folder")),
        current_file=_decode_dbus_path_bytes(opts.get("current_file")),
        filters=filters,
        current_filter=current_filter,
    )


def build_file_chooser_response(
    paths: Sequence[str | Path] | None,
    *,
    cancelled: bool = False,
    current_filter: FileFilterSpec | None = None,
) -> tuple[int, dict[str, Any]]:
    """Format selected local paths (or cancellation) into a portal `(response, results)` tuple."""
    if cancelled or not paths:
        return RESPONSE_CANCELLED, {}
    uris = [path_to_file_uri(p) for p in paths if str(p).strip()]
    if not uris:
        return RESPONSE_CANCELLED, {}
    results: dict[str, Any] = {"uris": uris}
    if current_filter is not None:
        results["current_filter"] = current_filter.to_dbus_tuple()
    return RESPONSE_OK, results


class FileChooserBackend:
    """
    Implementation of `org.freedesktop.impl.portal.FileChooser` (`OpenFile` / `SaveFile`).

    Runs a native GTK 4.16 `Gtk.FileDialog` styled for Aero7 when `Gtk` and a Wayland/X11
    display are available; cleanly returns `response=1` (cancelled) in headless mode.
    """

    def __init__(
        self,
        *,
        dialog_runner: Callable[[str, str, FileChooserOptions, str, Any], list[str] | None]
        | None = None,
    ) -> None:
        self._dialog_runner = dialog_runner

    @staticmethod
    def _has_graphical_display() -> bool:
        return bool(os.environ.get("WAYLAND_DISPLAY") or os.environ.get("DISPLAY"))

    def _run_gtk4_file_dialog(
        self,
        mode: str,
        title: str,
        parsed: FileChooserOptions,
        parent_window: str,
        cancellable: Any = None,
    ) -> list[str] | None:
        """Open a native GTK 4.16 `Gtk.FileDialog` with Aero7 Win7 window title/style."""
        _ = parent_window
        if not (HAS_GIO and HAS_GTK4 and self._has_graphical_display()):
            return None
        try:
            if not Gtk.init_check():
                return None
        except Exception as exc:
            LOG.warning("GTK4 initialization failed in FileChooser: %s", exc)
            return None

        dialog = Gtk.FileDialog()
        default_title = "Save File — Aero7" if mode == "save" else "Open File — Aero7"
        dialog.set_title(title.strip() if title and title.strip() else default_title)
        dialog.set_modal(parsed.modal)
        if parsed.accept_label:
            dialog.set_accept_label(parsed.accept_label)
        if mode == "save" and parsed.current_name:
            dialog.set_initial_name(parsed.current_name)
        if parsed.current_folder:
            try:
                dialog.set_initial_folder(Gio.File.new_for_path(parsed.current_folder))
            except Exception:
                pass
        if mode == "save" and parsed.current_file:
            try:
                dialog.set_initial_file(Gio.File.new_for_path(parsed.current_file))
            except Exception:
                pass

        if parsed.filters:
            filter_store = Gio.ListStore.new(Gtk.FileFilter)
            default_gtk_filter = None
            for spec in parsed.filters:
                gfilter = Gtk.FileFilter()
                gfilter.set_name(spec.name)
                for kind, pattern in spec.patterns:
                    if kind == 0:
                        gfilter.add_pattern(pattern)
                    elif kind == 1:
                        gfilter.add_mime_type(pattern)
                filter_store.append(gfilter)
                if parsed.current_filter is not None and spec.name == parsed.current_filter.name:
                    default_gtk_filter = gfilter
            dialog.set_filters(filter_store)
            if default_gtk_filter is not None:
                dialog.set_default_filter(default_gtk_filter)

        # Transient invisible Aero7-styled host window for clean Win7 portal titlebar semantics
        host_win = Gtk.Window()
        host_win.set_title(dialog.get_title())
        host_win.add_css_class("aero7-portal-filechooser")

        selected: list[str] = []
        loop = GLib.MainLoop()

        def _extract_files(result_obj: Any, *, multi: bool) -> list[str]:
            if result_obj is None:
                return []
            out: list[str] = []
            if multi:
                for idx in range(result_obj.get_n_items()):
                    gfile = result_obj.get_item(idx)
                    if gfile is not None:
                        uri = gfile.get_uri() or gfile.get_path()
                        if uri:
                            out.append(uri)
            else:
                uri = result_obj.get_uri() or result_obj.get_path()
                if uri:
                    out.append(uri)
            return out

        def _finish(finish_method: str, multi: bool) -> Callable[[Any, Any], None]:
            def _cb(src: Any, res: Any) -> None:
                try:
                    value = getattr(src, finish_method)(res)
                    selected.extend(_extract_files(value, multi=multi))
                except Exception:
                    pass
                finally:
                    loop.quit()

            return _cb

        try:
            if mode == "save":
                dialog.save(host_win, cancellable, _finish("save_finish", False))
            elif parsed.directory and parsed.multiple:
                dialog.select_multiple_folders(
                    host_win, cancellable, _finish("select_multiple_folders_finish", True)
                )
            elif parsed.directory:
                dialog.select_folder(host_win, cancellable, _finish("select_folder_finish", False))
            elif parsed.multiple:
                dialog.open_multiple(host_win, cancellable, _finish("open_multiple_finish", True))
            else:
                dialog.open(host_win, cancellable, _finish("open_finish", False))
            loop.run()
        finally:
            try:
                host_win.destroy()
            except Exception:
                pass

        return selected if selected else None

    def _dispatch(
        self,
        mode: str,
        handle: str,
        app_id: str,
        parent_window: str,
        title: str,
        options: Mapping[str, Any] | None,
        *,
        cancellable: Any = None,
    ) -> tuple[int, dict[str, Any]]:
        _ = (handle, app_id)
        parsed = parse_file_chooser_options(options, mode=mode)
        runner = self._dialog_runner if self._dialog_runner is not None else self._run_gtk4_file_dialog
        try:
            chosen = runner(mode, title, parsed, parent_window, cancellable)
        except Exception as exc:
            LOG.warning("FileChooser %s dialog error: %s", mode, exc)
            return RESPONSE_CANCELLED, {}
        if not chosen:
            return build_file_chooser_response(None, cancelled=True)
        return build_file_chooser_response(chosen, current_filter=parsed.current_filter)

    def open_file(
        self,
        handle: str,
        app_id: str,
        parent_window: str,
        title: str,
        options: Mapping[str, Any] | None = None,
        *,
        cancellable: Any = None,
    ) -> tuple[int, dict[str, Any]]:
        return self._dispatch(
            "open", handle, app_id, parent_window, title, options, cancellable=cancellable
        )

    def save_file(
        self,
        handle: str,
        app_id: str,
        parent_window: str,
        title: str,
        options: Mapping[str, Any] | None = None,
        *,
        cancellable: Any = None,
    ) -> tuple[int, dict[str, Any]]:
        return self._dispatch(
            "save", handle, app_id, parent_window, title, options, cancellable=cancellable
        )

    # Freedesktop D-Bus method aliases
    OpenFile = open_file
    SaveFile = save_file


# ---------------------------------------------------------------------------
# Portal Backend 4: org.freedesktop.impl.portal.Settings
# ---------------------------------------------------------------------------


def _namespace_matches(namespace: str, patterns: Sequence[str]) -> bool:
    """
    Freedesktop `org.freedesktop.impl.portal.Settings.ReadAll` namespace matching:
      - Empty `patterns` or any `""` entry matches ALL namespaces.
      - Exact string matches that namespace.
      - Glob patterns such as `org.freedesktop.*` match via prefix / `fnmatchcase`.
    """
    if not patterns:
        return True
    for pat in patterns:
        if pat == "" or pat == "*":
            return True
        if pat == namespace:
            return True
        if pat.endswith(".*") and namespace.startswith(pat[:-1]):
            return True
        if "*" in pat or "?" in pat:
            if fnmatch.fnmatchcase(namespace, pat):
                return True
    return False


class SettingsBackend:
    """
    Implementation of `org.freedesktop.impl.portal.Settings` (version 2).

    Exposes:
      - `org.freedesktop.appearance`:
          * `color-scheme`: `2` (prefer-light, Windows 7 Aero Glass light chrome)
          * `accent-color`: `(r, g, b)` parsed live from compositor `glass_tint_hex`
          * `contrast`:     `0` (no preference)
      - `org.aero7.desktop`:
          * `language`, `glass-tint-hex`, `glass-opacity`, `enable-blur`, `taskbar-height`

    Tracks live changes via `poll_changes()` and notifies subscribed listeners for
    `SettingChanged(namespace, key, value)` D-Bus signal emission.
    """

    version = SETTINGS_PORTAL_VERSION  # 2

    def __init__(
        self,
        client: CompositorPortalClient | None = None,
        *,
        on_setting_changed: Callable[[str, str, Any], None] | None = None,
    ) -> None:
        self.client = client
        self._lock = threading.Lock()
        self._raw_settings: dict[str, Any] = dict(DEFAULT_COMPOSITOR_SETTINGS)
        self._last_live = False
        self._subscribers: list[Callable[[str, str, Any], None]] = []
        if on_setting_changed is not None:
            self._subscribers.append(on_setting_changed)
        self._last_snapshot: dict[str, dict[str, Any]] = self._build_namespaces(self._raw_settings)

    @property
    def last_refresh_live(self) -> bool:
        """True if the most recent refresh received live data from `aero7-dwm` IPC."""
        return self._last_live

    def subscribe(self, callback: Callable[[str, str, Any], None]) -> None:
        with self._lock:
            if callback not in self._subscribers:
                self._subscribers.append(callback)

    @staticmethod
    def _build_namespaces(raw: Mapping[str, Any]) -> dict[str, dict[str, Any]]:
        tint_hex = str(raw.get("glass_tint_hex") or DEFAULT_GLASS_TINT_HEX).strip()
        if not _HEX_COLOR_RE.match(tint_hex):
            tint_hex = DEFAULT_GLASS_TINT_HEX
        elif not tint_hex.startswith("#"):
            tint_hex = "#" + tint_hex
        accent_rgb = parse_hex_color_rgb(tint_hex, default=DEFAULT_ACCENT_RGB)

        try:
            glass_opacity = float(raw.get("glass_opacity", 0.62))
        except (TypeError, ValueError):
            glass_opacity = 0.62
        glass_opacity = _clamp_unit(glass_opacity, 0.62)

        try:
            taskbar_height = int(raw.get("taskbar_height", 50))
        except (TypeError, ValueError):
            taskbar_height = 50

        language = str(raw.get("language") or "zh-CN").strip() or "zh-CN"
        enable_blur = bool(raw.get("enable_blur", True))

        return {
            APPEARANCE_NAMESPACE: {
                "color-scheme": COLOR_SCHEME_PREFER_LIGHT,
                "accent-color": accent_rgb,
                "contrast": CONTRAST_NO_PREFERENCE,
            },
            AERO7_NAMESPACE: {
                "language": language,
                "glass-tint-hex": tint_hex,
                "glass-opacity": glass_opacity,
                "enable-blur": enable_blur,
                "taskbar-height": taskbar_height,
            },
        }

    def _refresh_from_compositor(self) -> tuple[dict[str, dict[str, Any]], bool]:
        if self.client is None:
            with self._lock:
                self._last_live = False
                return self._build_namespaces(self._raw_settings), False
        try:
            reply = self.client.get_settings()
        except CompositorIpcError as exc:
            LOG.debug("Settings IPC refresh fallback to cached/defaults: %s", exc)
            with self._lock:
                self._last_live = False
                return self._build_namespaces(self._raw_settings), False

        with self._lock:
            merged = dict(self._raw_settings)
            for key in DEFAULT_COMPOSITOR_SETTINGS:
                if key in reply:
                    merged[key] = reply[key]
            self._raw_settings = merged
            self._last_live = True
            return self._build_namespaces(merged), True

    def read_all(
        self,
        namespaces: Sequence[str] | None = None,
        *,
        refresh: bool = True,
    ) -> dict[str, dict[str, Any]]:
        """Handle `ReadAll(as namespaces) -> a{sa{sv}}`."""
        if refresh:
            snap, _ = self._refresh_from_compositor()
        else:
            with self._lock:
                snap = self._build_namespaces(self._raw_settings)

        patterns = list(namespaces or ())
        return {
            ns: dict(kv)
            for ns, kv in snap.items()
            if _namespace_matches(ns, patterns)
        }

    def read(
        self,
        namespace: str,
        key: str,
        *,
        refresh: bool = True,
    ) -> Any:
        """Handle `Read(s namespace, s key) -> v` (raises `KeyError` if not found)."""
        if refresh:
            snap, _ = self._refresh_from_compositor()
        else:
            with self._lock:
                snap = self._build_namespaces(self._raw_settings)

        ns_map = snap.get(namespace)
        if ns_map is None or key not in ns_map:
            raise KeyError(f"{namespace}/{key}")
        return ns_map[key]

    def poll_changes(self) -> list[tuple[str, str, Any]]:
        """
        Poll compositor settings, diff against previous snapshot, invoke subscribed
        `SettingChanged` callbacks for every changed `(namespace, key, value)`, and
        return the list of changes.
        """
        new_snap, _ = self._refresh_from_compositor()
        changes: list[tuple[str, str, Any]] = []
        with self._lock:
            old_snap = self._last_snapshot
            for ns, kv in new_snap.items():
                old_kv = old_snap.get(ns, {})
                for key, val in kv.items():
                    if key not in old_kv or old_kv[key] != val:
                        changes.append((ns, key, val))
            self._last_snapshot = {ns: dict(kv) for ns, kv in new_snap.items()}
            subs = list(self._subscribers)

        for ns, key, val in changes:
            for cb in subs:
                try:
                    cb(ns, key, val)
                except Exception as exc:
                    LOG.warning("SettingChanged listener error (%s/%s): %s", ns, key, exc)
        return changes

    # Freedesktop D-Bus method aliases
    Read = read
    ReadOne = read
    ReadAll = read_all


# ---------------------------------------------------------------------------
# GLib.Variant Conversion & GIO Session D-Bus Exporter
# ---------------------------------------------------------------------------


def _encode_setting_variant(namespace: str, key: str, value: Any) -> Any:
    """Encode a setting value into the exact Freedesktop `GLib.Variant` type."""
    if not HAS_GIO:
        return value
    if namespace == APPEARANCE_NAMESPACE:
        if key in ("color-scheme", "contrast"):
            return GLib.Variant("u", int(value))
        if key == "accent-color":
            r, g, b = value
            return GLib.Variant("(ddd)", (float(r), float(g), float(b)))
    if namespace == AERO7_NAMESPACE:
        if key in ("language", "glass-tint-hex"):
            return GLib.Variant("s", str(value))
        if key == "glass-opacity":
            return GLib.Variant("d", float(value))
        if key == "enable-blur":
            return GLib.Variant("b", bool(value))
        if key == "taskbar-height":
            return GLib.Variant("i", int(value))
    # Generic fallback
    if isinstance(value, bool):
        return GLib.Variant("b", value)
    if isinstance(value, int):
        return GLib.Variant("i", value)
    if isinstance(value, float):
        return GLib.Variant("d", value)
    if isinstance(value, tuple) and len(value) == 3:
        return GLib.Variant("(ddd)", tuple(float(x) for x in value))
    return GLib.Variant("s", str(value))


def _encode_portal_results_variant(interface_name: str, response: int, results: Mapping[str, Any]) -> Any:
    """Encode `(u response, a{sv} results)` into a `GLib.Variant("(ua{sv})")`."""
    if not HAS_GIO:
        return (int(response), dict(results))

    encoded: dict[str, Any] = {}
    for k, v in results.items():
        if interface_name == SCREENSHOT_IFACE:
            if k == "uri":
                encoded[k] = GLib.Variant("s", str(v))
            elif k == "color":
                r, g, b = v
                encoded[k] = GLib.Variant("(ddd)", (float(r), float(g), float(b)))
        elif interface_name == SCREENCAST_IFACE and k == "streams":
            stream_items = []
            for node_id, props in v:
                p_dict: dict[str, Any] = {}
                if "position" in props:
                    px, py = props["position"]
                    p_dict["position"] = GLib.Variant("(ii)", (int(px), int(py)))
                if "size" in props:
                    sw, sh = props["size"]
                    p_dict["size"] = GLib.Variant("(ii)", (int(sw), int(sh)))
                if "source_type" in props:
                    p_dict["source_type"] = GLib.Variant("u", int(props["source_type"]))
                stream_items.append((int(node_id), p_dict))
            encoded[k] = GLib.Variant("a(ua{sv})", stream_items)
        elif interface_name == FILECHOOSER_IFACE:
            if k == "uris":
                encoded[k] = GLib.Variant("as", [str(u) for u in v])
            elif k == "current_filter":
                fname, fpatterns = v
                encoded[k] = GLib.Variant(
                    "(sa(us))",
                    (str(fname), [(int(kind), str(pat)) for kind, pat in fpatterns]),
                )
        else:
            if isinstance(v, bool):
                encoded[k] = GLib.Variant("b", v)
            elif isinstance(v, int):
                encoded[k] = GLib.Variant("u", max(0, v))
            elif isinstance(v, float):
                encoded[k] = GLib.Variant("d", v)
            elif isinstance(v, str):
                encoded[k] = GLib.Variant("s", v)
            elif isinstance(v, list):
                encoded[k] = GLib.Variant("as", [str(x) for x in v])

    return GLib.Variant("(ua{sv})", (int(response), encoded))


class PortalDbusService:
    """
    GIO Session D-Bus host exporting all 4 Aero7 portal implementation interfaces
    on `/org/freedesktop/portal/desktop` under `org.freedesktop.impl.portal.desktop.aero7`.
    """

    def __init__(
        self,
        *,
        screenshot: ScreenshotBackend,
        screencast: ScreenCastBackend,
        filechooser: FileChooserBackend,
        settings: SettingsBackend,
        replace: bool = False,
        poll_interval_s: float = DEFAULT_POLL_INTERVAL_S,
    ) -> None:
        self.screenshot = screenshot
        self.screencast = screencast
        self.filechooser = filechooser
        self.settings = settings
        self.replace = bool(replace)
        self.poll_interval_s = max(0.25, float(poll_interval_s))

        self._conn: Any = None
        self._reg_ids: list[int] = []
        self._session_reg_ids: dict[str, int] = {}
        self._own_id: int | None = None
        self._poll_source_id: int | None = None
        self.name_acquired = False

        self.screencast.sessions.set_callbacks(
            on_session_created=self._export_session_object,
            on_session_closed=self._unexport_session_object,
        )
        self.settings.subscribe(self.emit_setting_changed)

    def start(self) -> bool:
        if not HAS_GIO:
            LOG.error("PyGObject Gio/GLib is required to run the D-Bus portal daemon")
            return False

        self._conn = Gio.bus_get_sync(Gio.BusType.SESSION, None)

        # Export all 4 interfaces on /org/freedesktop/portal/desktop BEFORE owning bus name
        registrations = [
            (
                PORTAL_SCREENSHOT_XML,
                self._handle_screenshot_method,
                self._handle_screenshot_get_property,
            ),
            (
                PORTAL_SCREENCAST_XML,
                self._handle_screencast_method,
                self._handle_screencast_get_property,
            ),
            (
                PORTAL_FILECHOOSER_XML,
                self._handle_filechooser_method,
                None,
            ),
            (
                PORTAL_SETTINGS_XML,
                self._handle_settings_method,
                self._handle_settings_get_property,
            ),
        ]
        for xml_spec, method_cb, prop_cb in registrations:
            iface_info = Gio.DBusNodeInfo.new_for_xml(xml_spec).interfaces[0]
            reg_id = self._conn.register_object(
                PORTAL_OBJECT_PATH,
                iface_info,
                method_cb,
                prop_cb,
                None,
            )
            self._reg_ids.append(reg_id)

        flags = resolve_bus_name_owner_flags(replace=self.replace)
        self._own_id = Gio.bus_own_name_on_connection(
            self._conn,
            PORTAL_BUS_NAME,
            flags,
            self._on_name_acquired,
            self._on_name_lost,
        )

        # Periodically poll compositor settings and emit SettingChanged on live updates
        self._poll_source_id = GLib.timeout_add(
            int(self.poll_interval_s * 1000),
            self._on_settings_poll_tick,
        )
        return True

    def stop(self) -> None:
        self.screencast.sessions.close_all()
        if not HAS_GIO:
            return
        if self._poll_source_id is not None:
            try:
                GLib.source_remove(self._poll_source_id)
            except Exception:
                pass
            self._poll_source_id = None
        if self._own_id is not None:
            try:
                Gio.bus_unown_name(self._own_id)
            except Exception:
                pass
            self._own_id = None
        if self._conn is not None:
            for reg_id in list(self._session_reg_ids.values()):
                try:
                    self._conn.unregister_object(reg_id)
                except Exception:
                    pass
            self._session_reg_ids.clear()
            for reg_id in self._reg_ids:
                try:
                    self._conn.unregister_object(reg_id)
                except Exception:
                    pass
            self._reg_ids.clear()

    def _on_name_acquired(self, _conn: Any, name: str) -> None:
        self.name_acquired = True
        LOG.info("Acquired portal Session D-Bus name: %s", name)

    def _on_name_lost(self, _conn: Any, name: str) -> None:
        self.name_acquired = False
        LOG.warning("Lost or could not acquire portal Session D-Bus name: %s", name)

    def _on_settings_poll_tick(self) -> bool:
        try:
            self.settings.poll_changes()
        except Exception as exc:
            LOG.debug("Settings poll error: %s", exc)
        return True

    def emit_setting_changed(self, namespace: str, key: str, value: Any) -> None:
        if not HAS_GIO or self._conn is None:
            return
        try:
            variant_val = _encode_setting_variant(namespace, key, value)
            self._conn.emit_signal(
                None,
                PORTAL_OBJECT_PATH,
                SETTINGS_IFACE,
                "SettingChanged",
                GLib.Variant("(ssv)", (namespace, key, variant_val)),
            )
        except Exception as exc:
            LOG.warning("Failed to emit SettingChanged(%s, %s): %s", namespace, key, exc)

    # -- Dynamic Session Object Export ---------------------------------------

    def _export_session_object(self, session_handle: str) -> None:
        if not HAS_GIO or self._conn is None:
            return
        if session_handle in self._session_reg_ids:
            return
        try:
            session_info = Gio.DBusNodeInfo.new_for_xml(PORTAL_SESSION_XML).interfaces[0]
            reg_id = self._conn.register_object(
                session_handle,
                session_info,
                self._handle_session_method,
                self._handle_session_get_property,
                None,
            )
            self._session_reg_ids[session_handle] = reg_id
        except Exception as exc:
            LOG.warning("Failed to export Session object %s: %s", session_handle, exc)

    def _unexport_session_object(self, session_handle: str) -> None:
        if not HAS_GIO or self._conn is None:
            return
        try:
            self._conn.emit_signal(None, session_handle, SESSION_IFACE, "Closed", None)
        except Exception:
            pass
        reg_id = self._session_reg_ids.pop(session_handle, None)
        if reg_id is not None:
            try:
                self._conn.unregister_object(reg_id)
            except Exception:
                pass

    def _handle_session_method(
        self,
        _conn: Any,
        _sender: str,
        object_path: str,
        _iface: str,
        method_name: str,
        _params: Any,
        invocation: Any,
    ) -> None:
        if method_name == "Close":
            self.screencast.close_session(object_path)
            invocation.return_value(None)
        else:
            invocation.return_dbus_error(PORTAL_ERROR_FAILED, f"Unknown Session method: {method_name}")

    def _handle_session_get_property(
        self, _conn: Any, _sender: str, _path: str, _iface: str, prop_name: str
    ) -> Any:
        if prop_name == "version":
            return GLib.Variant("u", SESSION_PORTAL_VERSION)
        return None

    # -- Screenshot Interface Handlers ---------------------------------------

    def _handle_screenshot_method(
        self,
        _conn: Any,
        _sender: str,
        _path: str,
        _iface: str,
        method_name: str,
        params: Any,
        invocation: Any,
    ) -> None:
        handle, app_id, parent_window, options = params.unpack()
        if method_name == "Screenshot":
            code, results = self.screenshot.screenshot(handle, app_id, parent_window, options)
        elif method_name == "PickColor":
            code, results = self.screenshot.pick_color(handle, app_id, parent_window, options)
        else:
            invocation.return_dbus_error(PORTAL_ERROR_FAILED, f"Unknown Screenshot method: {method_name}")
            return
        invocation.return_value(_encode_portal_results_variant(SCREENSHOT_IFACE, code, results))

    def _handle_screenshot_get_property(
        self, _conn: Any, _sender: str, _path: str, _iface: str, prop_name: str
    ) -> Any:
        if prop_name == "version":
            return GLib.Variant("u", self.screenshot.version)
        return None

    # -- ScreenCast Interface Handlers ---------------------------------------

    def _handle_screencast_method(
        self,
        _conn: Any,
        _sender: str,
        _path: str,
        _iface: str,
        method_name: str,
        params: Any,
        invocation: Any,
    ) -> None:
        if method_name == "CreateSession":
            handle, session_handle, app_id, options = params.unpack()
            code, results = self.screencast.create_session(handle, session_handle, app_id, options)
        elif method_name == "SelectSources":
            handle, session_handle, app_id, options = params.unpack()
            code, results = self.screencast.select_sources(handle, session_handle, app_id, options)
        elif method_name == "Start":
            handle, session_handle, app_id, parent_window, options = params.unpack()
            code, results = self.screencast.start(
                handle, session_handle, app_id, parent_window, options
            )
        else:
            invocation.return_dbus_error(PORTAL_ERROR_FAILED, f"Unknown ScreenCast method: {method_name}")
            return
        invocation.return_value(_encode_portal_results_variant(SCREENCAST_IFACE, code, results))

    def _handle_screencast_get_property(
        self, _conn: Any, _sender: str, _path: str, _iface: str, prop_name: str
    ) -> Any:
        if prop_name == "AvailableSourceTypes":
            return GLib.Variant("u", self.screencast.available_source_types)
        if prop_name == "AvailableCursorModes":
            return GLib.Variant("u", self.screencast.available_cursor_modes)
        if prop_name == "version":
            return GLib.Variant("u", self.screencast.version)
        return None

    # -- FileChooser Interface Handlers --------------------------------------

    def _handle_filechooser_method(
        self,
        _conn: Any,
        _sender: str,
        _path: str,
        _iface: str,
        method_name: str,
        params: Any,
        invocation: Any,
    ) -> None:
        handle, app_id, parent_window, title, options = params.unpack()
        cancellable = Gio.Cancellable.new() if HAS_GIO else None
        req_reg_id: int | None = None

        if HAS_GIO and self._conn is not None and isinstance(handle, str) and handle.startswith("/"):
            try:
                req_info = Gio.DBusNodeInfo.new_for_xml(PORTAL_REQUEST_XML).interfaces[0]

                def _on_req_method(
                    _c: Any, _s: str, _p: str, _i: str, m: str, _pr: Any, inv: Any
                ) -> None:
                    if m == "Close" and cancellable is not None:
                        cancellable.cancel()
                    inv.return_value(None)

                req_reg_id = self._conn.register_object(handle, req_info, _on_req_method, None, None)
            except Exception:
                req_reg_id = None

        try:
            if method_name == "OpenFile":
                code, results = self.filechooser.open_file(
                    handle, app_id, parent_window, title, options, cancellable=cancellable
                )
            elif method_name == "SaveFile":
                code, results = self.filechooser.save_file(
                    handle, app_id, parent_window, title, options, cancellable=cancellable
                )
            else:
                invocation.return_dbus_error(
                    PORTAL_ERROR_FAILED, f"Unknown FileChooser method: {method_name}"
                )
                return
        finally:
            if req_reg_id is not None and self._conn is not None:
                try:
                    self._conn.unregister_object(req_reg_id)
                except Exception:
                    pass

        invocation.return_value(_encode_portal_results_variant(FILECHOOSER_IFACE, code, results))

    # -- Settings Interface Handlers -----------------------------------------

    def _handle_settings_method(
        self,
        _conn: Any,
        _sender: str,
        _path: str,
        _iface: str,
        method_name: str,
        params: Any,
        invocation: Any,
    ) -> None:
        if method_name == "ReadAll":
            (namespaces,) = params.unpack()
            all_vals = self.settings.read_all(namespaces)
            encoded_all = {
                ns: {k: _encode_setting_variant(ns, k, v) for k, v in kv.items()}
                for ns, kv in all_vals.items()
            }
            invocation.return_value(GLib.Variant("(a{sa{sv}})", (encoded_all,)))
            return

        if method_name in ("Read", "ReadOne"):
            namespace, key = params.unpack()
            try:
                val = self.settings.read(namespace, key)
            except KeyError:
                invocation.return_dbus_error(
                    PORTAL_ERROR_NOT_FOUND, f"Requested setting not found: {namespace}/{key}"
                )
                return
            variant_val = _encode_setting_variant(namespace, key, val)
            invocation.return_value(GLib.Variant("(v)", (variant_val,)))
            return

        invocation.return_dbus_error(PORTAL_ERROR_FAILED, f"Unknown Settings method: {method_name}")

    def _handle_settings_get_property(
        self, _conn: Any, _sender: str, _path: str, _iface: str, prop_name: str
    ) -> Any:
        if prop_name == "version":
            return GLib.Variant("u", self.settings.version)
        return None


# ---------------------------------------------------------------------------
# CLI Self-Test Modes & Main Daemon Entrypoint
# ---------------------------------------------------------------------------


def _build_arg_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="xdg-desktop-portal-aero7",
        description="Aero7 DWM XDG Desktop Portal Backend (Screenshot, ScreenCast, FileChooser, Settings)",
    )
    parser.add_argument(
        "--compositor-socket",
        type=Path,
        default=None,
        help="Path to aero7-dwm portal IPC Unix socket (default: $XDG_RUNTIME_DIR/aero7-dwm-portal.sock)",
    )
    parser.add_argument(
        "--replace",
        action="store_true",
        help="Replace an existing org.freedesktop.impl.portal.desktop.aero7 instance",
    )
    parser.add_argument(
        "--poll-interval",
        type=float,
        default=DEFAULT_POLL_INTERVAL_S,
        help=f"Seconds between compositor settings polls for SettingChanged (default: {DEFAULT_POLL_INTERVAL_S})",
    )
    parser.add_argument(
        "--disable-pipewire",
        action="store_true",
        help="Disable optional gst-launch-1.0 PipeWire feeder (publish virtual SHM stream descriptors)",
    )
    parser.add_argument(
        "--self-test-screenshot",
        type=Path,
        default=None,
        metavar="OUT_PNG",
        help="Capture one live PNG screenshot directly via compositor IPC and exit",
    )
    parser.add_argument(
        "--self-test-settings",
        action="store_true",
        help="Query compositor settings via SettingsBackend.read_all([]) and print JSON",
    )
    parser.add_argument(
        "--self-test-screencast",
        action="store_true",
        help="Start a live PipeWire ScreenCast session briefly, verify real node_id, and tear down cleanly",
    )
    parser.add_argument(
        "-v",
        "--verbose",
        action="store_true",
        help="Enable verbose debug logging",
    )
    return parser


def run_self_test_screenshot(client: CompositorPortalClient, out_png: Path) -> int:
    """CLI self-test: capture live RGBA frame from compositor IPC and write lossless PNG."""
    try:
        uri = client.capture_png(out_png)
        size = out_png.stat().st_size
        print(
            json.dumps(
                {
                    "ok": True,
                    "uri": uri,
                    "path": str(out_png.resolve()),
                    "bytes": size,
                },
                ensure_ascii=False,
            )
        )
        return 0
    except Exception as exc:
        print(
            json.dumps({"ok": False, "error": str(exc)}, ensure_ascii=False),
            file=sys.stderr,
        )
        return 1


def run_self_test_settings(client: CompositorPortalClient) -> int:
    """CLI self-test: query `SettingsBackend.read_all([])` and emit JSON snapshot."""
    backend = SettingsBackend(client)
    data = backend.read_all([])
    # Convert tuple accent-color to JSON-friendly list automatically via json.dumps
    print(
        json.dumps(
            {
                "ok": True,
                "live": backend.last_refresh_live,
                "compositor_socket": str(client.socket_path),
                "settings": data,
            },
            ensure_ascii=False,
            indent=2,
        )
    )
    return 0


def run_self_test_screencast(client: CompositorPortalClient) -> int:
    """CLI self-test: start a live ScreenCast session, verify PipeWire node registration, and close."""
    backend = ScreenCastBackend(client, enable_pipewire=True)
    sess = f"/org/freedesktop/portal/desktop/session/selftest/sc_{os.getpid()}"
    try:
        rc1, _ = backend.create_session("/req/1", sess, "aero7.selftest", {})
        rc2, _ = backend.select_sources("/req/2", sess, "aero7.selftest", {"types": SOURCE_TYPE_MONITOR})
        rc3, res = backend.start("/req/3", sess, "aero7.selftest", "", {})
        streams = res.get("streams") or []
        time.sleep(0.4)
        active_sess = backend.sessions.get(sess)
        feeder_alive = bool(
            active_sess
            and active_sess.feeder_procs
            and any(p.poll() is None for p in active_sess.feeder_procs)
        )
        ok = (rc1 == RESPONSE_OK and rc2 == RESPONSE_OK and rc3 == RESPONSE_OK and bool(streams))
        print(
            json.dumps(
                {
                    "ok": ok,
                    "streams": [
                        {"node_id": nid, "size": list(props.get("size", (0, 0)))}
                        for nid, props in streams
                    ],
                    "feeder_alive": feeder_alive,
                    "shm_supported": Path("/dev/shm").is_dir(),
                },
                ensure_ascii=False,
            )
        )
        return 0 if ok else 1
    finally:
        backend.close_session(sess)


def run_daemon(args: argparse.Namespace) -> int:
    if not HAS_GIO:
        LOG.error("PyGObject (gi.repository.Gio / GLib) is not installed; cannot start D-Bus daemon")
        return 1

    client = CompositorPortalClient(args.compositor_socket)
    screenshot = ScreenshotBackend(client)
    screencast = ScreenCastBackend(client, enable_pipewire=not args.disable_pipewire)
    filechooser = FileChooserBackend()
    settings = SettingsBackend(client)

    service = PortalDbusService(
        screenshot=screenshot,
        screencast=screencast,
        filechooser=filechooser,
        settings=settings,
        replace=bool(args.replace),
        poll_interval_s=args.poll_interval,
    )
    if not service.start():
        client.close()
        return 1

    loop = GLib.MainLoop()

    def _request_shutdown(*_sig_args: Any) -> bool:
        LOG.info("Shutting down xdg-desktop-portal-aero7 cleanly")
        loop.quit()
        return False

    for sig in (signal.SIGINT, signal.SIGTERM):
        try:
            GLib.unix_signal_add(GLib.PRIORITY_DEFAULT, sig, _request_shutdown)
        except Exception:
            signal.signal(sig, lambda *_a: loop.quit())

    try:
        loop.run()
    finally:
        service.stop()
        client.close()
    return 0


def main(argv: Sequence[str] | None = None) -> int:
    parser = _build_arg_parser()
    args = parser.parse_args(argv)

    logging.basicConfig(
        level=logging.DEBUG if args.verbose else logging.INFO,
        format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
    )

    if args.self_test_screenshot is not None:
        with CompositorPortalClient(args.compositor_socket) as client:
            return run_self_test_screenshot(client, args.self_test_screenshot)

    if args.self_test_settings:
        with CompositorPortalClient(args.compositor_socket) as client:
            return run_self_test_settings(client)

    if args.self_test_screencast:
        with CompositorPortalClient(args.compositor_socket) as client:
            return run_self_test_screencast(client)

    return run_daemon(args)


if __name__ == "__main__":
    raise SystemExit(main())
