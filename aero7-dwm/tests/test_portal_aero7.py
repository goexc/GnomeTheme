#!/usr/bin/env python3
"""
Unit test suite for `aero7-dwm` Track C2 XDG Desktop Portal Backend (`xdg-desktop-portal-aero7.py`).

Covers:
  - Packaging descriptors (`aero7.portal`, `aero7dwm-portals.conf`, `.service`), `UseIn=Aero7DWM`,
    GNOME 49 isolation, pure Unix LF, zero UTF-8 BOM, and zero third-party pip imports AST audit
  - D-Bus ownership flag safety (`Gio.BusNameOwnerFlags.NONE` default) & introspection XML validation
  - Pure-Python lossless RGBA/BGRA PNG encoder (`IHDR`, `IDAT`, `IEND`, CRC32, scanline filter=0)
  - `CompositorPortalClient` full `socket.socketpair()` NDJSON roundtrip (`ping`, `capture_frame`,
    `pick_color`, `get_settings`), PNG capture cleanup, and error/reconnect resilience
  - `ScreenshotBackend` (`Screenshot` PNG creation + `file://` URI, unreachable fallback, `PickColor`)
  - `ScreenCastBackend` (`CreateSession` -> `SelectSources` -> `Start` -> `Close`, geometry, fallback)
  - `FileChooserBackend` (`parse_file_chooser_options`, `build_file_chooser_response`, headless cancel)
  - `SettingsBackend` (`Read`, `ReadAll` glob/wildcard matching, hex->RGB accent, `SettingChanged`)
  - CLI `--self-test-screenshot` and `--self-test-settings` verification helpers
"""

from __future__ import annotations

import ast
import configparser
import contextlib
import datetime
import importlib.util
import io
import json
import os
from pathlib import Path
import socket
import struct
import sys
import tempfile
import threading
from typing import Any, Callable
import unittest
from unittest import mock
import urllib.parse
import xml.etree.ElementTree as ET
import zlib

DWM_ROOT = Path(__file__).resolve().parents[1]
PORTAL_SCRIPT = DWM_ROOT / "scripts" / "xdg-desktop-portal-aero7.py"
PACKAGING_DIR = DWM_ROOT / "packaging"
AERO7_PORTAL_FILE = PACKAGING_DIR / "aero7.portal"
PORTALS_CONF_FILE = PACKAGING_DIR / "aero7dwm-portals.conf"
DBUS_SERVICE_FILE = PACKAGING_DIR / "org.freedesktop.impl.portal.desktop.aero7.service"


def _load_portal_module() -> Any:
    spec = importlib.util.spec_from_file_location("xdg_desktop_portal_aero7", PORTAL_SCRIPT)
    assert spec is not None and spec.loader is not None
    mod = importlib.util.module_from_spec(spec)
    sys.modules["xdg_desktop_portal_aero7"] = mod
    spec.loader.exec_module(mod)
    return mod


portal = _load_portal_module()


def _parse_png_chunks(png_bytes: bytes) -> list[tuple[bytes, bytes, int, int]]:
    """
    Parse PNG byte stream into `[(chunk_type, data, stored_crc, computed_crc), ...]`.
    Raises `AssertionError` if signature or framing is invalid.
    """
    assert png_bytes[:8] == b"\x89PNG\r\n\x1a\n", "Invalid PNG signature"
    pos = 8
    chunks: list[tuple[bytes, bytes, int, int]] = []
    while pos < len(png_bytes):
        assert pos + 12 <= len(png_bytes), "Truncated PNG chunk header"
        length = struct.unpack(">I", png_bytes[pos : pos + 4])[0]
        ctype = png_bytes[pos + 4 : pos + 8]
        data_start = pos + 8
        data_end = data_start + length
        assert data_end + 4 <= len(png_bytes), f"Truncated PNG chunk {ctype!r}"
        data = png_bytes[data_start:data_end]
        stored_crc = struct.unpack(">I", png_bytes[data_end : data_end + 4])[0]
        computed_crc = zlib.crc32(data, zlib.crc32(ctype)) & 0xFFFFFFFF
        chunks.append((ctype, data, stored_crc, computed_crc))
        pos = data_end + 4
    return chunks


class _MockCompositorServer:
    """In-process NDJSON mock compositor serving requests over a `socket.socketpair()` peer."""

    def __init__(self, handler: Callable[[dict[str, Any]], dict[str, Any] | str | None]) -> None:
        self._handler = handler
        self.received: list[dict[str, Any]] = []
        self._client_sock, self._server_sock = socket.socketpair()
        self._stop = threading.Event()
        self._thread = threading.Thread(target=self._serve, daemon=True)
        self._thread.start()

    @property
    def client_sock(self) -> socket.socket:
        return self._client_sock

    def _serve(self) -> None:
        self._server_sock.settimeout(0.2)
        buf = bytearray()
        try:
            while not self._stop.is_set():
                try:
                    chunk = self._server_sock.recv(65536)
                except TimeoutError:
                    continue
                except OSError:
                    break
                if not chunk:
                    break
                buf.extend(chunk)
                while True:
                    nl = buf.find(b"\n")
                    if nl == -1:
                        break
                    line = bytes(buf[:nl]).decode("utf-8", errors="replace").strip()
                    del buf[: nl + 1]
                    if not line:
                        continue
                    req = json.loads(line)
                    self.received.append(req)
                    resp = self._handler(req)
                    if resp is None:
                        return
                    if isinstance(resp, str):
                        self._server_sock.sendall(resp.encode("utf-8"))
                    else:
                        wire = json.dumps(resp, ensure_ascii=False) + "\n"
                        self._server_sock.sendall(wire.encode("utf-8"))
        finally:
            try:
                self._server_sock.close()
            except OSError:
                pass

    def close(self) -> None:
        self._stop.set()
        for s in (self._client_sock, self._server_sock):
            try:
                s.close()
            except OSError:
                pass
        self._thread.join(timeout=2.0)


def _make_gradient_rgba(width: int, height: int) -> bytes:
    """Create deterministic RGBA test pixel buffer."""
    buf = bytearray(width * height * 4)
    idx = 0
    for y in range(height):
        for x in range(width):
            buf[idx] = (x * 37) & 0xFF
            buf[idx + 1] = (y * 53) & 0xFF
            buf[idx + 2] = ((x + y) * 29) & 0xFF
            buf[idx + 3] = 255 if (x + y) % 2 == 0 else 180
            idx += 4
    return bytes(buf)


class TestPackagingAndContracts(unittest.TestCase):
    def test_all_five_files_unix_lf_and_no_bom(self) -> None:
        owned_files = (
            PORTAL_SCRIPT,
            Path(__file__).resolve(),
            AERO7_PORTAL_FILE,
            PORTALS_CONF_FILE,
            DBUS_SERVICE_FILE,
        )
        for fpath in owned_files:
            self.assertTrue(fpath.is_file(), f"Missing owned file: {fpath}")
            raw = fpath.read_bytes()
            self.assertFalse(raw.startswith(b"\xef\xbb\xbf"), f"{fpath.name} must not have UTF-8 BOM")
            self.assertNotIn(b"\r\n", raw, f"{fpath.name} must use pure Unix LF line endings")
            self.assertTrue(raw.endswith(b"\n"), f"{fpath.name} must end with Unix LF")

        script_text = PORTAL_SCRIPT.read_text(encoding="utf-8")
        self.assertTrue(script_text.startswith("#!/usr/bin/env python3\n"))

    def test_zero_third_party_imports_ast_audit(self) -> None:
        script_text = PORTAL_SCRIPT.read_text(encoding="utf-8")
        tree = ast.parse(script_text, filename=str(PORTAL_SCRIPT))
        allowed = set(sys.stdlib_module_names) | {"gi"}
        for node in ast.walk(tree):
            if isinstance(node, ast.Import):
                for alias in node.names:
                    top = alias.name.split(".")[0]
                    self.assertIn(top, allowed, f"Disallowed third-party import: {top}")
            elif isinstance(node, ast.ImportFrom) and node.module:
                top = node.module.split(".")[0]
                self.assertIn(top, allowed, f"Disallowed third-party import: {top}")

    def test_packaging_descriptors_integrity_and_gnome_isolation(self) -> None:
        # 1. aero7.portal
        portal_cfg = configparser.ConfigParser(interpolation=None)
        portal_cfg.optionxform = str  # preserve case
        portal_cfg.read(AERO7_PORTAL_FILE, encoding="utf-8")
        self.assertIn("portal", portal_cfg)
        self.assertEqual(portal_cfg["portal"]["DBusName"], "org.freedesktop.impl.portal.desktop.aero7")
        self.assertEqual(portal_cfg["portal"]["UseIn"], "Aero7DWM")
        ifaces = [s for s in portal_cfg["portal"]["Interfaces"].split(";") if s]
        self.assertEqual(
            ifaces,
            [
                "org.freedesktop.impl.portal.Screenshot",
                "org.freedesktop.impl.portal.ScreenCast",
                "org.freedesktop.impl.portal.FileChooser",
                "org.freedesktop.impl.portal.Settings",
            ],
        )

        # 2. aero7dwm-portals.conf
        conf_cfg = configparser.ConfigParser(interpolation=None)
        conf_cfg.optionxform = str
        conf_cfg.read(PORTALS_CONF_FILE, encoding="utf-8")
        self.assertIn("preferred", conf_cfg)
        self.assertEqual(conf_cfg["preferred"]["default"], "gtk")
        for iface in ifaces:
            self.assertEqual(conf_cfg["preferred"][iface], "aero7")
        self.assertNotIn("gnome", PORTALS_CONF_FILE.read_text(encoding="utf-8").lower())

        # 3. D-Bus activation .service
        svc_cfg = configparser.ConfigParser(interpolation=None)
        svc_cfg.optionxform = str
        svc_cfg.read(DBUS_SERVICE_FILE, encoding="utf-8")
        self.assertIn("D-BUS Service", svc_cfg)
        self.assertEqual(
            svc_cfg["D-BUS Service"]["Name"],
            "org.freedesktop.impl.portal.desktop.aero7",
        )
        self.assertEqual(
            svc_cfg["D-BUS Service"]["Exec"],
            "/usr/local/bin/xdg-desktop-portal-aero7",
        )
        self.assertNotIn("--replace", svc_cfg["D-BUS Service"]["Exec"])

    def test_dbus_ownership_flags_and_introspection_xml(self) -> None:
        # Default flags MUST be NONE (0 without gi), only REPLACE when replace=True
        default_flags = portal.resolve_bus_name_owner_flags()
        expected_none = portal.Gio.BusNameOwnerFlags.NONE if portal.HAS_GIO else 0
        self.assertEqual(default_flags, expected_none)

        replace_flags = portal.resolve_bus_name_owner_flags(replace=True)
        expected_rep = (
            (portal.Gio.BusNameOwnerFlags.ALLOW_REPLACEMENT | portal.Gio.BusNameOwnerFlags.REPLACE)
            if portal.HAS_GIO
            else 3
        )
        self.assertEqual(replace_flags, expected_rep)
        self.assertEqual(portal.PORTAL_BUS_NAME, "org.freedesktop.impl.portal.desktop.aero7")
        self.assertEqual(portal.PORTAL_OBJECT_PATH, "/org/freedesktop/portal/desktop")

        # Validate all 6 D-Bus introspection XML documents
        specs = [
            (portal.PORTAL_SCREENSHOT_XML, "org.freedesktop.impl.portal.Screenshot", {"Screenshot", "PickColor"}, {"version": "u"}),
            (
                portal.PORTAL_SCREENCAST_XML,
                "org.freedesktop.impl.portal.ScreenCast",
                {"CreateSession", "SelectSources", "Start"},
                {"AvailableSourceTypes": "u", "AvailableCursorModes": "u", "version": "u"},
            ),
            (portal.PORTAL_FILECHOOSER_XML, "org.freedesktop.impl.portal.FileChooser", {"OpenFile", "SaveFile"}, {}),
            (
                portal.PORTAL_SETTINGS_XML,
                "org.freedesktop.impl.portal.Settings",
                {"ReadAll", "Read", "ReadOne"},
                {"version": "u"},
            ),
            (portal.PORTAL_SESSION_XML, "org.freedesktop.impl.portal.Session", {"Close"}, {"version": "u"}),
            (portal.PORTAL_REQUEST_XML, "org.freedesktop.impl.portal.Request", {"Close"}, {}),
        ]
        for xml_str, iface_name, expected_methods, expected_props in specs:
            root = ET.fromstring(xml_str)
            iface = root.find("interface")
            self.assertIsNotNone(iface)
            assert iface is not None
            self.assertEqual(iface.attrib["name"], iface_name)
            methods = {m.attrib["name"] for m in iface.findall("method")}
            self.assertEqual(methods, expected_methods)
            props = {p.attrib["name"]: p.attrib["type"] for p in iface.findall("property")}
            self.assertEqual(props, expected_props)

        # Verify SettingChanged signal signature (ssv)
        settings_iface = ET.fromstring(portal.PORTAL_SETTINGS_XML).find("interface")
        assert settings_iface is not None
        sig = settings_iface.find("signal")
        self.assertIsNotNone(sig)
        assert sig is not None
        self.assertEqual(sig.attrib["name"], "SettingChanged")
        self.assertEqual([a.attrib["type"] for a in sig.findall("arg")], ["s", "s", "v"])


class TestPurePythonPngEncoder(unittest.TestCase):
    def test_png_encoder_signature_chunks_crc_and_pixel_roundtrip(self) -> None:
        w, h = 7, 5
        rgba = _make_gradient_rgba(w, h)
        png = portal.encode_rgba_png(w, h, rgba)

        self.assertTrue(png.startswith(b"\x89PNG\r\n\x1a\n"))
        chunks = _parse_png_chunks(png)
        self.assertEqual([c[0] for c in chunks], [b"IHDR", b"IDAT", b"IEND"])

        for ctype, _data, stored_crc, computed_crc in chunks:
            self.assertEqual(stored_crc, computed_crc, f"CRC mismatch on chunk {ctype!r}")

        ihdr_w, ihdr_h, bit_depth, color_type, comp, flt, interlace = struct.unpack(">IIBBBBB", chunks[0][1])
        self.assertEqual((ihdr_w, ihdr_h), (w, h))
        self.assertEqual((bit_depth, color_type, comp, flt, interlace), (8, 6, 0, 0, 0))
        self.assertEqual(chunks[2][1], b"")

        # Decompress IDAT and verify filter byte 0 + exact lossless pixel equality
        raw_scanlines = zlib.decompress(chunks[1][1])
        row_bytes = w * 4
        self.assertEqual(len(raw_scanlines), h * (row_bytes + 1))
        recovered = bytearray()
        for y in range(h):
            off = y * (row_bytes + 1)
            self.assertEqual(raw_scanlines[off], 0)
            recovered.extend(raw_scanlines[off + 1 : off + 1 + row_bytes])
        self.assertEqual(bytes(recovered), rgba)

    def test_png_encoder_padded_stride_bgra_and_validation(self) -> None:
        # 2x2 image with stride=12 (4 bytes padding per row) in BGRA order
        # Pixel (0,0) BGRA=(200, 96, 51, 255) -> RGBA=(51, 96, 200, 255)
        row0 = bytes([200, 96, 51, 255, 10, 20, 30, 128, 0xAA, 0xBB, 0xCC, 0xDD])
        row1 = bytes([40, 50, 60, 255, 70, 80, 90, 255, 0xEE, 0xFF, 0x11, 0x22])
        png = portal.encode_rgba_png(2, 2, row0 + row1, stride=12, pixel_format="BGRA")
        chunks = _parse_png_chunks(png)
        for _t, _d, stored, computed in chunks:
            self.assertEqual(stored, computed)

        scanlines = zlib.decompress(chunks[1][1])
        expected_row0 = bytes([0, 51, 96, 200, 255, 30, 20, 10, 128])
        expected_row1 = bytes([0, 60, 50, 40, 255, 90, 80, 70, 255])
        self.assertEqual(scanlines, expected_row0 + expected_row1)

        with self.assertRaises(ValueError):
            portal.encode_rgba_png(0, 10, b"")
        with self.assertRaises(ValueError):
            portal.encode_rgba_png(4, 4, b"\x00" * 16)  # too short
        with self.assertRaises(ValueError):
            portal.encode_rgba_png(4, 4, b"\x00" * 64, stride=8)  # stride < width*4


class TestCompositorPortalClient(unittest.TestCase):
    def test_ipc_socketpair_full_ndjson_roundtrip(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            raw_rgba = _make_gradient_rgba(4, 3)

            def _handle(req: dict[str, Any]) -> dict[str, Any]:
                cmd = req["cmd"]
                rid = req["id"]
                if cmd == "ping":
                    return {
                        "id": rid,
                        "ok": True,
                        "version": "0.6.0",
                        "outputs": [{"name": "HDMI-A-1", "x": 0, "y": 0, "width": 2560, "height": 1440}],
                    }
                if cmd == "capture_frame":
                    out = Path(req["out_path"])
                    out.write_bytes(raw_rgba)
                    return {
                        "id": rid,
                        "ok": True,
                        "width": 4,
                        "height": 3,
                        "stride": 16,
                        "format": "RGBA",
                        "path": str(out),
                    }
                if cmd == "pick_color":
                    return {"id": rid, "ok": True, "r": 0.2, "g": 0.376, "b": 0.784}
                if cmd == "get_settings":
                    return {
                        "id": rid,
                        "ok": True,
                        "language": "zh-CN",
                        "glass_tint_hex": "#3360C8",
                        "glass_opacity": 0.62,
                        "enable_blur": True,
                        "taskbar_height": 50,
                    }
                return {"id": rid, "ok": False, "error": "unknown"}

            srv = _MockCompositorServer(_handle)
            client = portal.CompositorPortalClient(sock_factory=lambda: srv.client_sock, timeout_s=2.0)
            try:
                pong = client.ping()
                self.assertTrue(pong["ok"])
                self.assertEqual(pong["version"], "0.6.0")
                self.assertEqual(client.last_outputs[0]["width"], 2560)

                raw_out = Path(tmp) / "frame.rgba"
                cap = client.capture_frame(raw_out)
                self.assertEqual((cap["width"], cap["height"], cap["stride"]), (4, 3, 16))
                self.assertTrue(raw_out.is_file())

                rgb = client.pick_color(1280, 720)
                self.assertEqual(rgb, (0.2, 0.376, 0.784))

                settings = client.get_settings()
                self.assertEqual(settings["glass_tint_hex"], "#3360C8")
                self.assertEqual(settings["taskbar_height"], 50)

                self.assertEqual([r["id"] for r in srv.received], [1, 2, 3, 4])
                self.assertEqual(
                    [r["cmd"] for r in srv.received],
                    ["ping", "capture_frame", "pick_color", "get_settings"],
                )
            finally:
                client.close()
                srv.close()

    def test_ipc_capture_png_writes_valid_png_and_cleans_temp_raw(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            tmp_dir = Path(tmp)
            raw_dir = tmp_dir / "raw"
            dest_png = tmp_dir / "out" / "shot.png"
            captured_paths: list[Path] = []
            pixels = _make_gradient_rgba(6, 4)

            def _handle(req: dict[str, Any]) -> dict[str, Any]:
                out_p = Path(req["out_path"])
                out_p.write_bytes(pixels)
                captured_paths.append(out_p)
                return {
                    "id": req["id"],
                    "ok": True,
                    "width": 6,
                    "height": 4,
                    "stride": 24,
                    "format": "RGBA",
                    "path": str(out_p),
                }

            srv = _MockCompositorServer(_handle)
            client = portal.CompositorPortalClient(sock_factory=lambda: srv.client_sock)
            try:
                uri = client.capture_png(dest_png, raw_temp_dir=raw_dir)
                self.assertTrue(uri.startswith("file://"))
                self.assertTrue(dest_png.is_file())
                chunks = _parse_png_chunks(dest_png.read_bytes())
                self.assertEqual([c[0] for c in chunks], [b"IHDR", b"IDAT", b"IEND"])
                for _t, _d, stored, computed in chunks:
                    self.assertEqual(stored, computed)
                # Verify temporary raw RGBA file was deleted cleanly
                self.assertEqual(len(captured_paths), 1)
                self.assertFalse(captured_paths[0].exists())
            finally:
                client.close()
                srv.close()

    def test_ipc_error_malformed_json_disconnect_and_reconnect_resilience(self) -> None:
        # 1. Explicit ok=False from compositor
        srv_err = _MockCompositorServer(lambda req: {"id": req["id"], "ok": False, "error": "busy"})
        client_err = portal.CompositorPortalClient(sock_factory=lambda: srv_err.client_sock)
        try:
            with self.assertRaises(portal.CompositorIpcError):
                client_err.ping()
        finally:
            client_err.close()
            srv_err.close()

        # 2. Malformed JSON line
        srv_bad = _MockCompositorServer(lambda _req: "{not valid json\n")
        client_bad = portal.CompositorPortalClient(sock_factory=lambda: srv_bad.client_sock)
        try:
            with self.assertRaises(portal.CompositorIpcError):
                client_bad.get_settings()
        finally:
            client_bad.close()
            srv_bad.close()

        # 3. Immediate peer EOF disconnect
        srv_eof = _MockCompositorServer(lambda _req: None)
        client_eof = portal.CompositorPortalClient(sock_factory=lambda: srv_eof.client_sock)
        try:
            with self.assertRaises(portal.CompositorIpcError):
                client_eof.ping()
        finally:
            client_eof.close()
            srv_eof.close()

        # 4. Stale pooled connection triggers single automatic reconnect
        srv1 = _MockCompositorServer(lambda req: {"id": req["id"], "ok": True, "version": "0.6.0", "outputs": []})
        srv2 = _MockCompositorServer(lambda req: {"id": req["id"], "ok": True, "version": "0.6.0", "outputs": []})
        sockets = iter([srv1.client_sock, srv2.client_sock])
        client_rec = portal.CompositorPortalClient(sock_factory=lambda: next(sockets))
        try:
            self.assertTrue(client_rec.ping()["ok"])
            srv1.close()  # Kill first server so cached socket goes stale
            # Next ping must reconnect to srv2 cleanly!
            self.assertTrue(client_rec.ping()["ok"])
            self.assertEqual(len(srv2.received), 1)
        finally:
            client_rec.close()
            srv1.close()
            srv2.close()


class TestScreenshotBackend(unittest.TestCase):
    def test_screenshot_backend_end_to_end_and_collision_naming(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            tmp_dir = Path(tmp)
            shots_dir = tmp_dir / "Pictures" / "Screenshots"
            pixels = _make_gradient_rgba(8, 6)

            def _handle(req: dict[str, Any]) -> dict[str, Any]:
                out_p = Path(req["out_path"])
                out_p.write_bytes(pixels)
                return {
                    "id": req["id"],
                    "ok": True,
                    "width": 8,
                    "height": 6,
                    "stride": 32,
                    "format": "RGBA",
                    "path": str(out_p),
                }

            srv = _MockCompositorServer(_handle)
            client = portal.CompositorPortalClient(sock_factory=lambda: srv.client_sock)
            fixed_now = datetime.datetime(2026, 12, 16, 13, 15, 0)
            backend = portal.ScreenshotBackend(
                client,
                screenshots_dir=shots_dir,
                clock=lambda: fixed_now,
                raw_temp_dir=tmp_dir / "raw",
            )
            try:
                code1, res1 = backend.screenshot("/req/1", "org.gnome.Test", "", {})
                self.assertEqual(code1, 0)
                self.assertTrue(res1["uri"].startswith("file://"))
                expected1 = shots_dir / "Aero7_20261216_131500.png"
                self.assertTrue(expected1.is_file())
                chunks = _parse_png_chunks(expected1.read_bytes())
                self.assertEqual([c[0] for c in chunks], [b"IHDR", b"IDAT", b"IEND"])

                # Second screenshot in the same second deduplicates cleanly
                code2, res2 = backend.screenshot("/req/2", "org.gnome.Test", "", {})
                self.assertEqual(code2, 0)
                expected2 = shots_dir / "Aero7_20261216_131500_01.png"
                self.assertTrue(expected2.is_file())
                self.assertNotEqual(res1["uri"], res2["uri"])
            finally:
                client.close()
                srv.close()

    def test_screenshot_backend_unreachable_returns_response_2(self) -> None:
        def _fail_connect() -> socket.socket:
            raise portal.CompositorIpcError("compositor not running")

        client = portal.CompositorPortalClient(sock_factory=_fail_connect)
        backend = portal.ScreenshotBackend(client)
        with self.assertLogs(portal.LOG, level="WARNING"):
            code, res = backend.screenshot("/req/1", "app", "", {})
        self.assertEqual(code, 2)
        self.assertEqual(res, {})

    def test_screenshot_backend_pick_color_default_cached_and_explicit(self) -> None:
        def _handle(req: dict[str, Any]) -> dict[str, Any]:
            if req["cmd"] == "ping":
                return {
                    "id": req["id"],
                    "ok": True,
                    "version": "0.6.0",
                    "outputs": [{"name": "DP-1", "x": 100, "y": 200, "width": 1920, "height": 1080}],
                }
            if req["cmd"] == "pick_color":
                return {"id": req["id"], "ok": True, "r": 0.2, "g": 0.376, "b": 0.784}
            return {"id": req["id"], "ok": False}

        srv = _MockCompositorServer(_handle)
        client = portal.CompositorPortalClient(sock_factory=lambda: srv.client_sock)
        backend = portal.ScreenshotBackend(client)
        try:
            # Default center (1280, 720) before any ping
            code, res = backend.pick_color("/req/1", "app", "", {})
            self.assertEqual(code, 0)
            self.assertEqual(res, {"color": (0.2, 0.376, 0.784)})
            self.assertEqual((srv.received[-1]["x"], srv.received[-1]["y"]), (1280, 720))

            # Explicit coordinates
            code2, _ = backend.pick_color("/req/2", "app", "", {"x": 42, "y": 99})
            self.assertEqual(code2, 0)
            self.assertEqual((srv.received[-1]["x"], srv.received[-1]["y"]), (42, 99))

            # After ping(), defaults to primary output center (100 + 960, 200 + 540) = (1060, 740)
            client.ping()
            code3, _ = backend.pick_color("/req/3", "app", "", {})
            self.assertEqual(code3, 0)
            self.assertEqual((srv.received[-1]["x"], srv.received[-1]["y"]), (1060, 740))
        finally:
            client.close()
            srv.close()

    def test_resolve_pictures_dir_env_and_user_dirs(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            tmp_dir = Path(tmp)
            cfg_dir = tmp_dir / ".config"
            cfg_dir.mkdir(parents=True)
            (cfg_dir / "user-dirs.dirs").write_text(
                '# XDG user dirs\nXDG_PICTURES_DIR="$HOME/MyShots"\n',
                encoding="utf-8",
            )
            self.assertEqual(
                portal.resolve_pictures_dir(env={}, home=tmp_dir),
                tmp_dir / "MyShots",
            )
            self.assertEqual(
                portal.resolve_pictures_dir(env={"XDG_PICTURES_DIR": str(tmp_dir / "Override")}, home=tmp_dir),
                tmp_dir / "Override",
            )


class TestScreenCastBackend(unittest.TestCase):
    def test_screencast_full_lifecycle_and_dual_output_geometry(self) -> None:
        def _handle(req: dict[str, Any]) -> dict[str, Any]:
            if req["cmd"] == "ping":
                return {
                    "id": req["id"],
                    "ok": True,
                    "version": "0.6.0",
                    "outputs": [
                        {"name": "HDMI-A-1", "x": 0, "y": 0, "width": 2560, "height": 1440},
                        {"name": "DP-1", "x": 2560, "y": 0, "width": 1920, "height": 1080},
                    ],
                }
            return {"id": req["id"], "ok": False}

        srv = _MockCompositorServer(_handle)
        client = portal.CompositorPortalClient(sock_factory=lambda: srv.client_sock)
        closed_handles: list[str] = []
        mgr = portal.SessionManager(on_session_closed=closed_handles.append)
        backend = portal.ScreenCastBackend(client, mgr, enable_pipewire=False, initial_node_id=5001)
        try:
            self.assertEqual(backend.available_source_types, 3)
            self.assertEqual(backend.available_cursor_modes, 3)
            self.assertEqual(backend.version, 4)

            sh = "/org/freedesktop/portal/desktop/session/1_1/cast1"
            code_c, res_c = backend.create_session("/req/1", sh, "com.obsproject.Studio", {})
            self.assertEqual((code_c, res_c), (0, {}))
            self.assertIn(sh, mgr.list_handles())

            code_s, res_s = backend.select_sources(
                "/req/2",
                sh,
                "com.obsproject.Studio",
                {"types": 3, "multiple": True, "cursor_mode": 2},
            )
            self.assertEqual((code_s, res_s), (0, {}))

            code_st, res_st = backend.start("/req/3", sh, "com.obsproject.Studio", "", {})
            self.assertEqual(code_st, 0)
            streams = res_st["streams"]
            self.assertEqual(len(streams), 2)
            self.assertEqual(
                streams[0],
                (5001, {"position": (0, 0), "size": (2560, 1440), "source_type": 1}),
            )
            self.assertEqual(
                streams[1],
                (5002, {"position": (2560, 0), "size": (1920, 1080), "source_type": 1}),
            )

            # Session.Close() cleans up session & invokes closed callback
            self.assertTrue(backend.close_session(sh))
            self.assertFalse(backend.close_session(sh))
            self.assertEqual(closed_handles, [sh])
            self.assertEqual(mgr.list_handles(), [])
        finally:
            client.close()
            srv.close()

    def test_screencast_error_handling_and_offline_virtual_fallback(self) -> None:
        def _fail_connect() -> socket.socket:
            raise portal.CompositorIpcError("offline")

        client = portal.CompositorPortalClient(sock_factory=_fail_connect)
        backend = portal.ScreenCastBackend(client, enable_pipewire=False, initial_node_id=7001)

        # Invalid or unknown sessions return response 2
        with self.assertLogs(portal.LOG, level="WARNING"):
            self.assertEqual(backend.create_session("/req/0", "not-a-path", "app", {})[0], 2)
            self.assertEqual(backend.select_sources("/req/1", "/missing", "app", {})[0], 2)
            self.assertEqual(backend.start("/req/2", "/missing", "app", "", {})[0], 2)

        sh = "/org/freedesktop/portal/desktop/session/1_2/virtual"
        self.assertEqual(backend.create_session("/req/3", sh, "app", {})[0], 0)
        # Duplicate session rejected
        with self.assertLogs(portal.LOG, level="WARNING"):
            self.assertEqual(backend.create_session("/req/4", sh, "app", {})[0], 2)

        # Offline compositor still gracefully yields valid virtual SHM stream descriptor
        code, res = backend.start("/req/5", sh, "app", "", {})
        self.assertEqual(code, 0)
        self.assertEqual(
            res["streams"],
            [(7001, {"position": (0, 0), "size": (2560, 1440), "source_type": 1})],
        )
        backend.close_session(sh)


class TestFileChooserBackend(unittest.TestCase):
    def test_file_chooser_option_parsing_all_fields_and_nul_bytes(self) -> None:
        open_opts = portal.parse_file_chooser_options(
            {
                "modal": True,
                "multiple": True,
                "directory": True,
                "accept_label": "Choose Folder",
                "current_folder": b"/home/d/Documents/Aero 7\x00trailing",
                "filters": [
                    ("Images", [(0, "*.png"), (1, "image/jpeg")]),
                    ("All Files", [(0, "*")]),
                ],
                "current_filter": ("Images", [(0, "*.png"), (1, "image/jpeg")]),
            },
            mode="open",
        )
        self.assertTrue(open_opts.modal)
        self.assertTrue(open_opts.multiple)
        self.assertTrue(open_opts.directory)
        self.assertEqual(open_opts.accept_label, "Choose Folder")
        self.assertEqual(open_opts.current_folder, "/home/d/Documents/Aero 7")
        self.assertEqual(len(open_opts.filters), 2)
        self.assertEqual(open_opts.filters[0].name, "Images")
        self.assertEqual(open_opts.filters[0].patterns, ((0, "*.png"), (1, "image/jpeg")))
        self.assertIsNotNone(open_opts.current_filter)

        # SaveFile disables multiple/directory and supports byte-list current_folder + current_name
        save_opts = portal.parse_file_chooser_options(
            {
                "multiple": True,
                "directory": True,
                "current_name": "Aero7_Report.png",
                "current_folder": list(b"/home/d/Pictures\x00"),
                "current_file": b"/home/d/Pictures/old.png\x00",
            },
            mode="save",
        )
        self.assertFalse(save_opts.multiple)
        self.assertFalse(save_opts.directory)
        self.assertEqual(save_opts.current_name, "Aero7_Report.png")
        self.assertEqual(save_opts.current_folder, "/home/d/Pictures")
        self.assertEqual(save_opts.current_file, "/home/d/Pictures/old.png")

    def test_file_chooser_uri_formatting_headless_cancel_and_mock_runner(self) -> None:
        # Pure URI builder with spaces, CJK UTF-8, and pre-formatted file:// URI
        code_ok, res_ok = portal.build_file_chooser_response(
            [
                "/home/d/My Files/测试 报告.txt",
                "file:///tmp/already.png",
            ]
        )
        self.assertEqual(code_ok, 0)
        self.assertEqual(
            res_ok["uris"],
            [
                "file:///home/d/My%20Files/" + urllib.parse.quote("测试 报告.txt"),
                "file:///tmp/already.png",
            ],
        )

        # Cancelled / empty response -> code 1
        self.assertEqual(portal.build_file_chooser_response([], cancelled=False), (1, {}))
        self.assertEqual(portal.build_file_chooser_response(["/a"], cancelled=True), (1, {}))

        # Headless mode (no GTK / no Wayland display) cleanly returns cancelled (1, {})
        headless_backend = portal.FileChooserBackend()
        with mock.patch.dict("os.environ", {"WAYLAND_DISPLAY": "", "DISPLAY": ""}, clear=False):
            self.assertEqual(
                headless_backend.open_file("/req/1", "app", "", "Open", {}),
                (1, {}),
            )
            self.assertEqual(
                headless_backend.save_file("/req/2", "app", "", "Save", {"current_name": "a.txt"}),
                (1, {}),
            )

        # Injected dialog_runner verifies full OpenFile & SaveFile dispatch
        seen_modes: list[tuple[str, str, str]] = []

        def _fake_dialog(
            mode: str,
            title: str,
            parsed: Any,
            _parent: str,
            _cancel: Any,
        ) -> list[str] | None:
            seen_modes.append((mode, title, parsed.current_name))
            return ["/home/d/Desktop/aero7 note.md"]

        mock_backend = portal.FileChooserBackend(dialog_runner=_fake_dialog)
        oc, ores = mock_backend.open_file("/req/3", "app", "", "Open Document", {"multiple": True})
        self.assertEqual(oc, 0)
        self.assertEqual(ores["uris"], ["file:///home/d/Desktop/aero7%20note.md"])

        sc, sres = mock_backend.save_file(
            "/req/4", "app", "", "Save As", {"current_name": "draft.md"}
        )
        self.assertEqual(sc, 0)
        self.assertEqual(sres["uris"], ["file:///home/d/Desktop/aero7%20note.md"])
        self.assertEqual(seen_modes, [("open", "Open Document", ""), ("save", "Save As", "draft.md")])


class TestSettingsBackend(unittest.TestCase):
    def test_settings_read_and_hex_accent_conversion(self) -> None:
        state = {
            "language": "zh-CN",
            "glass_tint_hex": "#3360C8",
            "glass_opacity": 0.62,
            "enable_blur": True,
            "taskbar_height": 50,
        }
        srv = _MockCompositorServer(lambda req: {"id": req["id"], "ok": True, **state})
        client = portal.CompositorPortalClient(sock_factory=lambda: srv.client_sock)
        backend = portal.SettingsBackend(client)
        try:
            self.assertEqual(backend.version, 2)
            self.assertEqual(backend.read("org.freedesktop.appearance", "color-scheme"), 2)
            self.assertEqual(backend.read("org.freedesktop.appearance", "contrast"), 0)

            r, g, b = backend.read("org.freedesktop.appearance", "accent-color")
            self.assertAlmostEqual(r, 51 / 255.0, places=6)
            self.assertAlmostEqual(g, 96 / 255.0, places=6)
            self.assertAlmostEqual(b, 200 / 255.0, places=6)

            self.assertEqual(backend.read("org.aero7.desktop", "language"), "zh-CN")
            self.assertEqual(backend.read("org.aero7.desktop", "glass-tint-hex"), "#3360C8")
            self.assertAlmostEqual(backend.read("org.aero7.desktop", "glass-opacity"), 0.62, places=6)
            self.assertIs(backend.read("org.aero7.desktop", "enable-blur"), True)
            self.assertEqual(backend.read("org.aero7.desktop", "taskbar-height"), 50)

            with self.assertRaises(KeyError):
                backend.read("org.freedesktop.appearance", "unknown-key")
            with self.assertRaises(KeyError):
                backend.read("org.unknown.ns", "foo")

            # Verify shorthand #RGB, ARGB #AARRGGBB, and invalid fallback
            self.assertEqual(portal.parse_hex_color_rgb("#36C"), (51 / 255.0, 102 / 255.0, 204 / 255.0))
            self.assertEqual(portal.parse_hex_color_rgb("#FF3360C8"), (51 / 255.0, 96 / 255.0, 200 / 255.0))
            self.assertEqual(portal.parse_hex_color_rgb("not-hex"), portal.DEFAULT_ACCENT_RGB)
        finally:
            client.close()
            srv.close()

    def test_settings_read_all_glob_and_wildcard_matching(self) -> None:
        backend = portal.SettingsBackend(client=None)

        all_empty = backend.read_all([])
        self.assertEqual(set(all_empty.keys()), {"org.freedesktop.appearance", "org.aero7.desktop"})

        all_wildcard = backend.read_all([""])
        self.assertEqual(set(all_wildcard.keys()), {"org.freedesktop.appearance", "org.aero7.desktop"})

        fdo_glob = backend.read_all(["org.freedesktop.*"])
        self.assertEqual(list(fdo_glob.keys()), ["org.freedesktop.appearance"])
        self.assertEqual(fdo_glob["org.freedesktop.appearance"]["color-scheme"], 2)

        aero_exact = backend.read_all(["org.aero7.desktop"])
        self.assertEqual(list(aero_exact.keys()), ["org.aero7.desktop"])

        none_match = backend.read_all(["org.gnome.desktop.*"])
        self.assertEqual(none_match, {})

    def test_settings_live_poll_diff_and_setting_changed_signal(self) -> None:
        state = {
            "language": "zh-CN",
            "glass_tint_hex": "#3360C8",
            "glass_opacity": 0.62,
            "enable_blur": True,
            "taskbar_height": 50,
        }
        srv = _MockCompositorServer(lambda req: {"id": req["id"], "ok": True, **state})
        client = portal.CompositorPortalClient(sock_factory=lambda: srv.client_sock)
        events: list[tuple[str, str, Any]] = []
        backend = portal.SettingsBackend(client, on_setting_changed=lambda ns, k, v: events.append((ns, k, v)))
        try:
            # First poll matches default snapshot -> 0 changes
            self.assertEqual(backend.poll_changes(), [])
            self.assertEqual(events, [])

            # Mutate compositor tint + language live -> fires SettingChanged for 3 keys
            state["glass_tint_hex"] = "#C83340"
            state["language"] = "en-US"
            diff = backend.poll_changes()
            changed_keys = {(ns, k) for ns, k, _ in diff}
            self.assertEqual(
                changed_keys,
                {
                    ("org.freedesktop.appearance", "accent-color"),
                    ("org.aero7.desktop", "glass-tint-hex"),
                    ("org.aero7.desktop", "language"),
                },
            )
            self.assertEqual(len(events), 3)
            accent_ev = next(v for ns, k, v in events if (ns, k) == ("org.freedesktop.appearance", "accent-color"))
            self.assertAlmostEqual(accent_ev[0], 0xC8 / 255.0, places=6)
            self.assertAlmostEqual(accent_ev[1], 0x33 / 255.0, places=6)
            self.assertAlmostEqual(accent_ev[2], 0x40 / 255.0, places=6)

            # Subsequent unchanged poll emits nothing
            self.assertEqual(backend.poll_changes(), [])
        finally:
            client.close()
            srv.close()


class TestCliSelfTestModes(unittest.TestCase):
    def test_cli_self_test_screenshot_and_settings_json_output(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            out_png = Path(tmp) / "cli_shot.png"
            pixels = _make_gradient_rgba(4, 4)

            def _handle(req: dict[str, Any]) -> dict[str, Any]:
                if req["cmd"] == "capture_frame":
                    p = Path(req["out_path"])
                    p.write_bytes(pixels)
                    return {
                        "id": req["id"],
                        "ok": True,
                        "width": 4,
                        "height": 4,
                        "stride": 16,
                        "format": "RGBA",
                        "path": str(p),
                    }
                if req["cmd"] == "get_settings":
                    return {
                        "id": req["id"],
                        "ok": True,
                        "language": "ja-JP",
                        "glass_tint_hex": "#228844",
                        "glass_opacity": 0.55,
                        "enable_blur": True,
                        "taskbar_height": 48,
                    }
                return {"id": req["id"], "ok": False}

            srv = _MockCompositorServer(_handle)
            client = portal.CompositorPortalClient(sock_factory=lambda: srv.client_sock)
            try:
                buf_shot = io.StringIO()
                with contextlib.redirect_stdout(buf_shot):
                    rc_shot = portal.run_self_test_screenshot(client, out_png)
                self.assertEqual(rc_shot, 0)
                shot_json = json.loads(buf_shot.getvalue())
                self.assertTrue(shot_json["ok"])
                self.assertTrue(shot_json["uri"].startswith("file://"))
                self.assertGreater(shot_json["bytes"], 40)
                self.assertTrue(out_png.is_file())
                _parse_png_chunks(out_png.read_bytes())

                buf_set = io.StringIO()
                with contextlib.redirect_stdout(buf_set):
                    rc_set = portal.run_self_test_settings(client)
                self.assertEqual(rc_set, 0)
                set_json = json.loads(buf_set.getvalue())
                self.assertTrue(set_json["ok"])
                self.assertTrue(set_json["live"])
                self.assertEqual(set_json["settings"]["org.freedesktop.appearance"]["color-scheme"], 2)
                self.assertEqual(set_json["settings"]["org.aero7.desktop"]["language"], "ja-JP")
            finally:
                client.close()
                srv.close()

    def test_screencast_shm_frame_path_and_pw_dump_node_discovery(self) -> None:
        srv = _MockCompositorServer(lambda req: {"id": req["id"], "ok": True, "outputs": []})
        client = portal.CompositorPortalClient(sock_factory=lambda: srv.client_sock)
        try:
            sc = portal.ScreenCastBackend(client, enable_pipewire=False)
            shm_p = sc._shm_frame_path(1001)
            self.assertIn("aero7_pw_shm_", shm_p.name)
            if Path("/dev/shm").is_dir() and os.access("/dev/shm", os.W_OK):
                self.assertEqual(shm_p.parent, Path("/dev/shm"))

            fake_pw_dump = json.dumps(
                [
                    {"id": 42, "type": "PipeWire:Interface:Node", "info": {"props": {"node.name": "other"}}},
                    {
                        "id": 87,
                        "type": "PipeWire:Interface:Node",
                        "info": {"props": {"node.name": "aero7-dwm-cast-target"}},
                    },
                ]
            )
            orig_resolve = sc._resolve_pw_dump
            orig_wpctl = sc._resolve_wpctl
            orig_sock = sc._pipewire_socket_available
            orig_check_out = portal.subprocess.check_output
            try:
                sc._resolve_pw_dump = lambda: "/usr/bin/pw-dump"  # type: ignore[method-assign]
                sc._resolve_wpctl = lambda: None  # type: ignore[method-assign]
                sc._pipewire_socket_available = lambda: True  # type: ignore[method-assign]
                portal.subprocess.check_output = lambda *a, **kw: fake_pw_dump  # type: ignore[assignment]
                self.assertEqual(sc._discover_pipewire_node_id("aero7-dwm-cast-target", timeout_s=0.1), 87)

                # Verify wpctl status -n fallback (stock EL10 without pipewire-utils)
                fake_wpctl = "Video\n ├─ Sources:\n │  *   73. aero7-dwm-cast-target\n"
                sc._resolve_pw_dump = lambda: None  # type: ignore[method-assign]
                sc._resolve_wpctl = lambda: "/usr/bin/wpctl"  # type: ignore[method-assign]
                portal.subprocess.check_output = lambda *a, **kw: fake_wpctl  # type: ignore[assignment]
                self.assertEqual(sc._discover_pipewire_node_id("aero7-dwm-cast-target", timeout_s=0.1), 73)
            finally:
                sc._resolve_pw_dump = orig_resolve  # type: ignore[method-assign]
                sc._resolve_wpctl = orig_wpctl  # type: ignore[method-assign]
                sc._pipewire_socket_available = orig_sock  # type: ignore[method-assign]
                portal.subprocess.check_output = orig_check_out  # type: ignore[assignment]
        finally:
            client.close()
            srv.close()


if __name__ == "__main__":
    unittest.main()
