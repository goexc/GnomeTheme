#!/usr/bin/env python3
"""
Comprehensive Unit & Contract Verification Suite for Track 5:
Windows 7 Mechanism Alignments across Explorer (Items 1-6) and 7 Classic Accessories (Items 7-13).

Pure Python standard library `unittest` (zero GTK display server, zero third-party pip deps).
"""

from __future__ import annotations

import importlib.util
import math
import os
import random
import re
import struct
import sys
import tempfile
import types
import unittest
from pathlib import Path
from typing import Any

REPO_ROOT = Path(__file__).resolve().parents[1]
SRC_DIR = REPO_ROOT / "src"
EXPLORER_DIR = SRC_DIR / "explorer"
APPS_DIR = SRC_DIR / "apps"
COMMON_DIR = APPS_DIR / "common"

LANGS = ("en", "zh-CN", "zh-TW", "ja", "ko")
PLACEHOLDER_RE = re.compile(r"\{([a-zA-Z_][a-zA-Z0-9_]*)(?:[^}]*)\}")


def _make_gi_cairo_stubs() -> dict[str, types.ModuleType]:
    """Minimal headless PyGObject + Cairo stubs for Windows/CI unit testing."""

    class _StubObj:
        def __init__(self, *_a: Any, **_kw: Any) -> None:
            pass

        def __getattr__(self, _name: str) -> Any:
            return lambda *_a, **_kw: None

    class _StubEnum:
        def __getattr__(self, name: str) -> int:
            return (abs(hash(name)) % 5000) + 1

    gtk_mod = types.ModuleType("Gtk")
    for cls_name in (
        "Application", "ApplicationWindow", "Window", "Box", "Overlay", "WindowHandle",
        "Button", "ToggleButton", "CheckButton", "Entry", "Label", "Image", "Frame",
        "Grid", "Stack", "Paned", "ScrolledWindow", "FlowBox", "FlowBoxChild",
        "ListBox", "ListBoxRow", "Popover", "Notebook", "Scale", "Separator",
        "SpinButton", "DropDown", "DrawingArea", "Picture", "ProgressBar", "Expander",
        "Text", "TextView", "TextBuffer", "WindowControls", "Widget", "Revealer",
        "EventControllerKey", "EventControllerFocus", "EventControllerMotion",
        "EventControllerScroll", "GestureClick", "GestureDrag", "DragSource",
        "DropTarget", "CssProvider", "IconTheme", "Adjustment", "StringList",
        "PrintOperation", "PageSetup", "PrintSettings", "ShortcutController",
        "FileFilter", "Calendar", "Fixed", "AspectFrame", "ColorDialog", "FontDialog",
        "SignalListItemFactory", "ListView",
    ):
        setattr(gtk_mod, cls_name, type(cls_name, (_StubObj,), {}))
    for enum_name in (
        "Orientation", "Align", "PolicyType", "SelectionMode", "StackTransitionType",
        "PositionType", "PackType", "ContentFit", "Justification", "Overflow",
        "EventSequenceState", "EventControllerScrollFlags", "PropagationPhase",
        "DirectionType", "IconLookupFlags", "TextDirection", "EntryIconPosition",
        "PickFlags", "WrapMode", "PrintOperationAction", "PrintOperationResult",
        "Unit", "PageOrientation", "BaselinePosition",
    ):
        setattr(gtk_mod, enum_name, _StubEnum())
    gtk_mod.STYLE_PROVIDER_PRIORITY_USER = 800  # type: ignore[attr-defined]
    gtk_mod.STYLE_PROVIDER_PRIORITY_APPLICATION = 600  # type: ignore[attr-defined]
    gtk_mod.StyleContext = types.SimpleNamespace(  # type: ignore[attr-defined]
        add_provider_for_display=lambda *_a, **_kw: None,
        remove_provider_for_display=lambda *_a, **_kw: None,
    )
    gtk_mod.__getattr__ = lambda name: type(name, (_StubObj,), {})  # type: ignore[attr-defined]

    gdk_mod = types.ModuleType("Gdk")
    gdk_mod.Display = _StubObj  # type: ignore[attr-defined]
    gdk_mod.Monitor = _StubObj  # type: ignore[attr-defined]
    gdk_mod.Texture = _StubObj  # type: ignore[attr-defined]
    gdk_mod.ContentProvider = _StubObj  # type: ignore[attr-defined]
    gdk_mod.Clipboard = _StubObj  # type: ignore[attr-defined]
    gdk_mod.Cursor = _StubObj  # type: ignore[attr-defined]
    gdk_mod.RGBA = _StubObj  # type: ignore[attr-defined]
    gdk_mod.Rectangle = _StubObj  # type: ignore[attr-defined]
    gdk_mod.ModifierType = _StubEnum()  # type: ignore[attr-defined]
    gdk_mod.DragAction = _StubEnum()  # type: ignore[attr-defined]
    gdk_mod.ToplevelState = _StubEnum()  # type: ignore[attr-defined]
    gdk_mod.SurfaceEdge = _StubEnum()  # type: ignore[attr-defined]
    gdk_mod.keyval_to_unicode = lambda kv: kv if 32 <= kv < 127 else 0  # type: ignore[attr-defined]
    gdk_mod.keyval_to_lower = lambda kv: ord(chr(kv).lower()) if 65 <= kv <= 90 else kv  # type: ignore[attr-defined]
    gdk_mod.__getattr__ = lambda name: (abs(hash(name)) % 50000) + 100 if name.startswith("KEY_") else _StubObj  # type: ignore[attr-defined]

    gdkpixbuf_mod = types.ModuleType("GdkPixbuf")
    gdkpixbuf_mod.Pixbuf = _StubObj  # type: ignore[attr-defined]
    gdkpixbuf_mod.InterpType = _StubEnum()  # type: ignore[attr-defined]
    gdkpixbuf_mod.Colorspace = _StubEnum()  # type: ignore[attr-defined]
    gdkpixbuf_mod.PixbufRotation = _StubEnum()  # type: ignore[attr-defined]

    gio_mod = types.ModuleType("Gio")
    gio_mod.File = _StubObj  # type: ignore[attr-defined]
    gio_mod.AppInfo = _StubObj  # type: ignore[attr-defined]
    gio_mod.DesktopAppInfo = _StubObj  # type: ignore[attr-defined]
    gio_mod.Settings = _StubObj  # type: ignore[attr-defined]
    gio_mod.SettingsSchemaSource = _StubObj  # type: ignore[attr-defined]
    gio_mod.ApplicationFlags = _StubEnum()  # type: ignore[attr-defined]
    gio_mod.FileQueryInfoFlags = _StubEnum()  # type: ignore[attr-defined]
    gio_mod.FileMonitorFlags = _StubEnum()  # type: ignore[attr-defined]
    gio_mod.FileType = _StubEnum()  # type: ignore[attr-defined]
    gio_mod.BusType = _StubEnum()  # type: ignore[attr-defined]
    gio_mod.DBusCallFlags = _StubEnum()  # type: ignore[attr-defined]
    gio_mod.DBusSignalFlags = _StubEnum()  # type: ignore[attr-defined]
    gio_mod.MountMountFlags = _StubEnum()  # type: ignore[attr-defined]
    gio_mod.VolumeMonitor = _StubObj  # type: ignore[attr-defined]
    gio_mod.ApplicationCommandLine = _StubObj  # type: ignore[attr-defined]
    gio_mod.FileMonitor = _StubObj  # type: ignore[attr-defined]
    gio_mod.ThemedIcon = _StubObj  # type: ignore[attr-defined]
    gio_mod.bus_get_sync = lambda *_a, **_kw: _StubObj()  # type: ignore[attr-defined]

    glib_mod = types.ModuleType("GLib")
    glib_mod.Error = RuntimeError  # type: ignore[attr-defined]
    glib_mod.Variant = _StubObj  # type: ignore[attr-defined]
    glib_mod.VariantType = _StubObj  # type: ignore[attr-defined]
    glib_mod.Bytes = _StubObj  # type: ignore[attr-defined]
    glib_mod.UserDirectory = _StubEnum()  # type: ignore[attr-defined]
    glib_mod.get_user_special_dir = lambda *_a, **_kw: None  # type: ignore[attr-defined]
    glib_mod.idle_add = lambda *_a, **_kw: 1  # type: ignore[attr-defined]
    glib_mod.timeout_add = lambda *_a, **_kw: 1  # type: ignore[attr-defined]
    glib_mod.timeout_add_seconds = lambda *_a, **_kw: 1  # type: ignore[attr-defined]
    glib_mod.source_remove = lambda *_a, **_kw: True  # type: ignore[attr-defined]
    glib_mod.SOURCE_REMOVE = False  # type: ignore[attr-defined]
    glib_mod.SOURCE_CONTINUE = True  # type: ignore[attr-defined]
    glib_mod.PRIORITY_HIGH = -100  # type: ignore[attr-defined]

    gobject_mod = types.ModuleType("GObject")
    gobject_mod.Object = _StubObj  # type: ignore[attr-defined]
    gobject_mod.Value = _StubObj  # type: ignore[attr-defined]
    gobject_mod.TYPE_STRING = str  # type: ignore[attr-defined]
    gobject_mod.TYPE_NONE = None  # type: ignore[attr-defined]
    gobject_mod.SignalFlags = _StubEnum()  # type: ignore[attr-defined]

    pango_mod = types.ModuleType("Pango")
    pango_mod.EllipsizeMode = _StubEnum()  # type: ignore[attr-defined]
    pango_mod.WrapMode = _StubEnum()  # type: ignore[attr-defined]
    pango_mod.Alignment = _StubEnum()  # type: ignore[attr-defined]
    pango_mod.Weight = _StubEnum()  # type: ignore[attr-defined]
    pango_mod.Style = _StubEnum()  # type: ignore[attr-defined]
    pango_mod.FontDescription = _StubObj  # type: ignore[attr-defined]
    pango_mod.SCALE = 1024  # type: ignore[attr-defined]

    pangocairo_mod = types.ModuleType("PangoCairo")
    pangocairo_mod.create_layout = lambda *_a, **_kw: _StubObj()  # type: ignore[attr-defined]
    pangocairo_mod.show_layout = lambda *_a, **_kw: None  # type: ignore[attr-defined]

    repo_mod = types.ModuleType("gi.repository")
    repo_mod.Gtk = gtk_mod  # type: ignore[attr-defined]
    repo_mod.Gdk = gdk_mod  # type: ignore[attr-defined]
    repo_mod.GdkPixbuf = gdkpixbuf_mod  # type: ignore[attr-defined]
    repo_mod.Gio = gio_mod  # type: ignore[attr-defined]
    repo_mod.GLib = glib_mod  # type: ignore[attr-defined]
    repo_mod.GObject = gobject_mod  # type: ignore[attr-defined]
    repo_mod.Pango = pango_mod  # type: ignore[attr-defined]
    repo_mod.PangoCairo = pangocairo_mod  # type: ignore[attr-defined]

    gi_mod = types.ModuleType("gi")
    gi_mod.require_version = lambda *_a, **_kw: None  # type: ignore[attr-defined]
    gi_mod.repository = repo_mod  # type: ignore[attr-defined]

    cairo_mod = types.ModuleType("cairo")
    cairo_mod.Context = _StubObj  # type: ignore[attr-defined]
    cairo_mod.ImageSurface = _StubObj  # type: ignore[attr-defined]
    cairo_mod.LinearGradient = _StubObj  # type: ignore[attr-defined]
    cairo_mod.RadialGradient = _StubObj  # type: ignore[attr-defined]
    cairo_mod.SurfacePattern = _StubObj  # type: ignore[attr-defined]
    cairo_mod.FORMAT_ARGB32 = 0  # type: ignore[attr-defined]
    cairo_mod.OPERATOR_OVER = 2  # type: ignore[attr-defined]
    cairo_mod.OPERATOR_SOURCE = 1  # type: ignore[attr-defined]
    cairo_mod.OPERATOR_CLEAR = 0  # type: ignore[attr-defined]
    cairo_mod.OPERATOR_MULTIPLY = 14  # type: ignore[attr-defined]
    cairo_mod.LINE_CAP_ROUND = 1  # type: ignore[attr-defined]
    cairo_mod.LINE_CAP_SQUARE = 2  # type: ignore[attr-defined]
    cairo_mod.LINE_JOIN_ROUND = 1  # type: ignore[attr-defined]
    cairo_mod.LINE_JOIN_MITER = 0  # type: ignore[attr-defined]
    cairo_mod.LINE_JOIN_BEVEL = 2  # type: ignore[attr-defined]
    cairo_mod.FILL_RULE_EVEN_ODD = 1  # type: ignore[attr-defined]
    cairo_mod.FONT_SLANT_NORMAL = 0  # type: ignore[attr-defined]
    cairo_mod.FONT_WEIGHT_NORMAL = 0  # type: ignore[attr-defined]
    cairo_mod.FONT_WEIGHT_BOLD = 1  # type: ignore[attr-defined]
    cairo_mod.FILTER_BILINEAR = 3  # type: ignore[attr-defined]
    cairo_mod.FILTER_BEST = 4  # type: ignore[attr-defined]

    return {
        "gi": gi_mod,
        "gi.repository": repo_mod,
        "cairo": cairo_mod,
    }


def _load_module(path: Path, mod_name: str, extra_sys_paths: list[Path] | None = None) -> types.ModuleType:
    stubs = _make_gi_cairo_stubs()
    saved_mods: dict[str, Any] = {}
    for k, v in stubs.items():
        saved_mods[k] = sys.modules.get(k)
        sys.modules[k] = v

    added_paths: list[str] = []
    for p in ([COMMON_DIR] + (extra_sys_paths or [])):
        s = str(p)
        if s not in sys.path:
            sys.path.insert(0, s)
            added_paths.append(s)

    try:
        spec = importlib.util.spec_from_file_location(mod_name, str(path))
        assert spec is not None and spec.loader is not None
        mod = importlib.util.module_from_spec(spec)
        sys.modules[mod_name] = mod
        spec.loader.exec_module(mod)
        return mod
    finally:
        for s in added_paths:
            if s in sys.path:
                sys.path.remove(s)
        for k, prev in saved_mods.items():
            if prev is None:
                sys.modules.pop(k, None)
            else:
                sys.modules[k] = prev


# ---------------------------------------------------------------------------
# Binary Media Fixtures for Explorer #4 Adaptive Details Pane Metadata Tests
# ---------------------------------------------------------------------------


def _make_png_bytes(w: int, h: int) -> bytes:
    return b"\x89PNG\r\n\x1a\n" + struct.pack(">I", 13) + b"IHDR" + struct.pack(">II", w, h) + b"\x08\x06\x00\x00\x00\x00\x00\x00\x00"


def _make_wav_bytes(duration_sec: float = 12.0, sample_rate: int = 44100, artist: str = "Win7 Artist", album: str = "Aero Album") -> bytes:
    channels = 2
    bits = 16
    byte_rate = sample_rate * channels * (bits // 8)
    block_align = channels * (bits // 8)
    data_size = int(round(duration_sec * byte_rate))
    fmt_chunk = b"fmt " + struct.pack("<IHHIIHH", 16, 1, channels, sample_rate, byte_rate, block_align, bits)

    def _info_sub(tag: bytes, text: str) -> bytes:
        raw = text.encode("utf-8") + b"\x00"
        pad = b"\x00" if (len(raw) & 1) else b""
        return tag + struct.pack("<I", len(raw)) + raw + pad

    info_body = b"INFO" + _info_sub(b"IART", artist) + _info_sub(b"IPRD", album)
    list_chunk = b"LIST" + struct.pack("<I", len(info_body)) + info_body
    # Only need header + small body after declared data_size; parser seeks cleanly
    data_chunk = b"data" + struct.pack("<I", data_size) + b"\x00" * 16
    body = b"WAVE" + fmt_chunk + list_chunk + data_chunk
    return b"RIFF" + struct.pack("<I", len(body)) + body


def _make_vorbis_comment(tags: dict[str, str]) -> bytes:
    vendor = b"aero7-test"
    parts = [struct.pack("<I", len(vendor)), vendor, struct.pack("<I", len(tags))]
    for k, v in tags.items():
        enc = f"{k}={v}".encode("utf-8")
        parts.append(struct.pack("<I", len(enc)))
        parts.append(enc)
    return b"".join(parts)


def _make_flac_bytes(duration_sec: float = 185.0, sample_rate: int = 44100, artist: str = "FLAC Artist", album: str = "Crystal Glass") -> bytes:
    total_samples = int(round(duration_sec * sample_rate))
    channels = 2
    bps = 16
    packed = ((sample_rate & 0xFFFFF) << 44) | (((channels - 1) & 0x7) << 41) | (((bps - 1) & 0x1F) << 36) | (total_samples & 0xFFFFFFFFF)
    streaminfo = b"\x00" * 10 + struct.pack(">Q", packed) + b"\x00" * 16
    blk0 = bytes([0x00, 0x00, 0x00, 34]) + streaminfo
    vc = _make_vorbis_comment({"ARTIST": artist, "ALBUM": album, "TITLE": "Track 1"})
    blen = len(vc)
    blk4 = bytes([0x80 | 4, (blen >> 16) & 0xFF, (blen >> 8) & 0xFF, blen & 0xFF]) + vc
    return b"fLaC" + blk0 + blk4 + b"\x00" * 2048


def _make_ogg_page(granule: int, payload: bytes) -> bytes:
    segs: list[int] = []
    rem = len(payload)
    while rem > 255:
        segs.append(255)
        rem -= 255
    segs.append(rem)
    hdr = b"OggS" + b"\x00\x00" + struct.pack("<q", granule) + b"\x00" * 12 + bytes([len(segs)]) + bytes(segs)
    return hdr + payload


def _make_ogg_vorbis_bytes(duration_sec: float = 95.0, sample_rate: int = 48000, bitrate_bps: int = 160000, artist: str = "Ogg Artist", album: str = "Vorbis LP") -> bytes:
    ident = b"\x01vorbis" + struct.pack("<IBIiiiBB", 0, 2, sample_rate, 0, bitrate_bps, 0, 0, 1)
    comment = b"\x03vorbis" + _make_vorbis_comment({"ARTIST": artist, "ALBUM": album})
    granule = int(round(duration_sec * sample_rate))
    p1 = _make_ogg_page(0, ident)
    p2 = _make_ogg_page(0, comment)
    p3 = _make_ogg_page(granule, b"\x00" * 64)
    return p1 + p2 + p3


def _make_mp3_id3v23_bytes(artist: str = "MP3 Artist", album: str = "Win7 Hits", bitrate_idx: int = 11, audio_bytes: int = 240000) -> bytes:
    def _frame(fid: bytes, text: str) -> bytes:
        payload = b"\x03" + text.encode("utf-8")
        return fid + struct.pack(">I", len(payload)) + b"\x00\x00" + payload

    frames = _frame(b"TPE1", artist) + _frame(b"TALB", album) + _frame(b"TIT2", "Aero Theme")
    sz = len(frames)
    syncsafe = bytes([(sz >> 21) & 0x7F, (sz >> 14) & 0x7F, (sz >> 7) & 0x7F, sz & 0x7F])
    id3_hdr = b"ID3\x03\x00\x00" + syncsafe + frames
    # MPEG1 (ver=3) Layer III (layer=1) bitrate_idx=11 (192 kbps) sr_idx=0 (44100 Hz)
    b1 = 0xE0 | (3 << 3) | (1 << 1) | 1
    b2 = (bitrate_idx << 4) | (0 << 2)
    mpeg_hdr = bytes([0xFF, b1, b2, 0x00])
    return id3_hdr + mpeg_hdr + (b"\x00" * max(0, audio_bytes - 4))


# ---------------------------------------------------------------------------
# Part A Tests: Windows Explorer (Items 1 - 6)
# ---------------------------------------------------------------------------


class TestExplorerMechanisms(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.progress_mod = _load_module(EXPLORER_DIR / "progress_dialog.py", "t5_progress_dialog", [EXPLORER_DIR])
        cls.fs_mod = _load_module(EXPLORER_DIR / "fs_backend.py", "t5_fs_backend", [EXPLORER_DIR])
        cls.preview_mod = _load_module(EXPLORER_DIR / "explorer_preview.py", "t5_explorer_preview", [EXPLORER_DIR])
        cls.views_mod = _load_module(EXPLORER_DIR / "explorer_views.py", "t5_explorer_views", [EXPLORER_DIR])
        cls.menus_mod = _load_module(EXPLORER_DIR / "explorer_menus.py", "t5_explorer_menus", [EXPLORER_DIR])
        cls.i18n_mod = _load_module(EXPLORER_DIR / "i18n.py", "t5_explorer_i18n", [EXPLORER_DIR])

    # Item 1: Taskbar Progress & Conflict Flash
    def test_01_taskbar_progress_state_machine_and_wiring(self) -> None:
        Snap = self.progress_mod.ProgressSnapshot
        fn = self.progress_mod.compute_taskbar_progress_state

        self.assertEqual(fn(Snap(phase="scanning", fraction=0.0)), ("indeterminate", 0.0))
        self.assertEqual(fn(Snap(phase="running", fraction=0.5)), ("normal", 0.5))
        self.assertEqual(fn(Snap(phase="paused", fraction=0.5)), ("paused", 0.5))
        self.assertEqual(fn(Snap(phase="running", fraction=0.4), has_active_conflict=True), ("paused", 0.4))
        self.assertEqual(fn(Snap(phase="running", fraction=0.6, errors=["EACCES"])), ("error", 0.6))
        self.assertEqual(fn(Snap(phase="done", fraction=1.0)), ("none", 0.0))

        src = (EXPLORER_DIR / "progress_dialog.py").read_text(encoding="utf-8")
        self.assertIn("set_taskbar_progress", src)
        self.assertIn("flash_taskbar_window", src)
        self.assertIn('self._push_taskbar_progress("none", 0.0)', src)
        self.assertIn("self._push_taskbar_flash(3, continuous=True)", src)

    # Item 2: Menubar UISF_HIDEACCEL & Extended Titlebar Right-Click
    def test_02_menubar_uistate_and_titlebar_sysmenu(self) -> None:
        fmt = self.menus_mod.format_menubar_mnemonic_text
        self.assertEqual(fmt("File", "F"), "_File")
        self.assertEqual(fmt("Edit", "E"), "_Edit")
        self.assertEqual(fmt("View", "V"), "_View")
        self.assertEqual(fmt("Tools", "T"), "_Tools")
        self.assertEqual(fmt("Help", "H"), "_Help")
        self.assertEqual(fmt("文件", "F"), "文件(_F)")
        self.assertEqual(fmt("ファイル", "E"), "ファイル(_E)")

        menus_src = (EXPLORER_DIR / "explorer_menus.py").read_text(encoding="utf-8")
        self.assertIn("window=win", menus_src)
        self.assertIn("uistate_mnemonics", menus_src)
        self.assertIn("register_button", menus_src)

        exp_src = (EXPLORER_DIR / "aero7_explorer.py").read_text(encoding="utf-8")
        self.assertIn("attach_titlebar_system_menu_gesture", exp_src)
        self.assertIn("self.titlebar_handle", exp_src)

    # Item 3: Slow Double-Click Inline Rename (550ms) & 800ms Incremental Type-Ahead Jump
    def test_03_slow_rename_and_type_ahead_buffer(self) -> None:
        self.assertEqual(self.views_mod.SLOW_RENAME_DELAY_MS, 550)
        self.assertEqual(self.views_mod.TYPE_AHEAD_TIMEOUT_MS, 800)

        buf = self.views_mod.TypeAheadBuffer(timeout_ms=800)
        items = [
            ("alpha.txt", "file:///alpha.txt"),
            ("apricot.txt", "file:///apricot.txt"),
            ("avocado.txt", "file:///avocado.txt"),
            ("readme.md", "file:///readme.md"),
            ("report.pdf", "file:///report.pdf"),
        ]
        # Repeated single char cycles within 800ms
        u1 = buf.push("a", items, current_uri=None, now=10.0)
        self.assertEqual(u1, "file:///alpha.txt")
        u2 = buf.push("a", items, current_uri=u1, now=10.3)
        self.assertEqual(u2, "file:///apricot.txt")
        u3 = buf.push("a", items, current_uri=u2, now=10.6)
        self.assertEqual(u3, "file:///avocado.txt")
        u4 = buf.push("a", items, current_uri=u3, now=10.9)
        self.assertEqual(u4, "file:///alpha.txt")

        # After >800ms timeout, buffer resets & narrows multi-char prefix ("rep")
        u5 = buf.push("r", items, current_uri=u4, now=12.0)
        self.assertEqual(u5, "file:///readme.md")
        u6 = buf.push("e", items, current_uri=u5, now=12.2)
        self.assertEqual(u6, "file:///readme.md")
        u7 = buf.push("p", items, current_uri=u6, now=12.4)
        self.assertEqual(u7, "file:///report.pdf")
        self.assertEqual(buf.buffer, "rep")

        exp_src = (EXPLORER_DIR / "aero7_explorer.py").read_text(encoding="utf-8")
        self.assertIn("self._type_ahead.push", exp_src)
        self.assertIn("self._select_and_scroll_to_uri", exp_src)

    # Item 4: Adaptive Details Pane Metadata & Visual Drive Capacity Bar
    def test_04_adaptive_details_metadata_and_drive_bar(self) -> None:
        self.preview_mod.clear_metadata_cache()
        with tempfile.TemporaryDirectory() as tmp:
            td = Path(tmp)
            png = td / "photo.png"
            png.write_bytes(_make_png_bytes(1920, 1080))
            wav = td / "clip.wav"
            wav.write_bytes(_make_wav_bytes(12.0, 44100, "Wav Artist", "Wav Album"))
            flac = td / "song.flac"
            flac.write_bytes(_make_flac_bytes(185.0, 44100, "FLAC Artist", "Crystal Glass"))
            ogg = td / "theme.ogg"
            ogg.write_bytes(_make_ogg_vorbis_bytes(95.0, 48000, 160000, "Ogg Artist", "Vorbis LP"))
            mp3 = td / "aero.mp3"
            mp3.write_bytes(_make_mp3_id3v23_bytes("MP3 Artist", "Win7 Hits", bitrate_idx=11, audio_bytes=240000))

            m_png = self.preview_mod.extract_file_metadata(png)
            self.assertEqual(m_png.kind, "image")
            self.assertEqual((m_png.width, m_png.height), (1920, 1080))

            m_wav = self.preview_mod.extract_file_metadata(wav)
            self.assertEqual(m_wav.kind, "audio")
            self.assertAlmostEqual(m_wav.duration_sec or 0.0, 12.0, delta=0.1)
            self.assertEqual(m_wav.artist, "Wav Artist")
            self.assertEqual(m_wav.album, "Wav Album")
            self.assertEqual(m_wav.bitrate_kbps, 1411)

            m_flac = self.preview_mod.extract_file_metadata(flac)
            self.assertEqual(m_flac.kind, "audio")
            self.assertAlmostEqual(m_flac.duration_sec or 0.0, 185.0, delta=0.1)
            self.assertEqual(m_flac.artist, "FLAC Artist")
            self.assertEqual(m_flac.album, "Crystal Glass")

            m_ogg = self.preview_mod.extract_file_metadata(ogg)
            self.assertEqual(m_ogg.kind, "audio")
            self.assertAlmostEqual(m_ogg.duration_sec or 0.0, 95.0, delta=0.1)
            self.assertEqual(m_ogg.artist, "Ogg Artist")
            self.assertEqual(m_ogg.album, "Vorbis LP")
            self.assertEqual(m_ogg.bitrate_kbps, 160)

            m_mp3 = self.preview_mod.extract_file_metadata(mp3)
            self.assertEqual(m_mp3.kind, "audio")
            self.assertEqual(m_mp3.artist, "MP3 Artist")
            self.assertEqual(m_mp3.album, "Win7 Hits")
            self.assertEqual(m_mp3.bitrate_kbps, 192)
            self.assertAlmostEqual(m_mp3.duration_sec or 0.0, 10.0, delta=0.2)

            # Cached lookup returns identical object
            self.assertIs(self.preview_mod.extract_file_metadata(png), m_png)

        self.assertEqual(self.preview_mod.format_duration(225), "3:45")
        self.assertEqual(self.preview_mod.format_duration(3729), "1:02:09")
        self.assertEqual(self.preview_mod.DRIVE_CRITICAL_THRESHOLD, 0.90)

        css = (EXPLORER_DIR / "explorer.css").read_text(encoding="utf-8")
        self.assertIn("aero7-details-drive-bar", css)
        self.assertIn("progressbar.aero7-drive-bar.critical", css)

    # Item 5: True Multi-Location Libraries (aero7://library/<id>) + Arrange by: Banner
    def test_05_multi_location_libraries_aggregation(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            td = Path(tmp)
            dir_a = td / "DocsA"
            dir_b = td / "DocsB"
            dir_a.mkdir()
            dir_b.mkdir()
            (dir_a / "budget.txt").write_text("a", encoding="utf-8")
            (dir_b / "spec.md").write_text("b", encoding="utf-8")
            cfg = td / "libraries.json"
            xdg = {
                "home": td,
                "documents": dir_a,
                "music": td / "Music",
                "pictures": td / "Pictures",
                "videos": td / "Videos",
            }

            libs = self.fs_mod.load_libraries(xdg=xdg, config_path=cfg)
            self.assertEqual([l.lib_id for l in libs[:4]], ["documents", "music", "pictures", "videos"])

            self.assertTrue(self.fs_mod.add_library_location("documents", dir_b, xdg=xdg, config_path=cfg))
            self.assertTrue(cfg.is_file())

            doc_lib = self.fs_mod.get_library("documents", xdg=xdg, config_path=cfg)
            self.assertIsNotNone(doc_lib)
            assert doc_lib is not None
            self.assertEqual(len(doc_lib.locations), 2)
            self.assertEqual(doc_lib.uri, "aero7://library/documents")

            # list_directory aggregates entries across ALL backing directories
            entries = self.fs_mod.list_directory("aero7://library/documents", config_path=cfg)
            names = {e.name for e in entries}
            self.assertEqual(names, {"budget.txt", "spec.md"})
            srcs = {e.source_location for e in entries}
            self.assertEqual(len(srcs), 2)

            # Remove second location -> only DocsA remains
            self.assertTrue(self.fs_mod.remove_library_location("documents", dir_b, xdg=xdg, config_path=cfg))
            entries2 = self.fs_mod.list_directory("aero7://library/documents", config_path=cfg)
            self.assertEqual({e.name for e in entries2}, {"budget.txt"})

            # Custom library creation
            custom = self.fs_mod.create_library("Projects", [str(dir_b)], xdg=xdg, config_path=cfg)
            self.assertEqual(custom.uri, "aero7://library/projects")
            entries_custom = self.fs_mod.list_directory(custom.uri, config_path=cfg)
            self.assertEqual({e.name for e in entries_custom}, {"spec.md"})

        # Verify symlink hack is gone from explorer_menus.py
        menus_src = (EXPLORER_DIR / "explorer_menus.py").read_text(encoding="utf-8")
        self.assertNotIn("os.symlink", menus_src)
        self.assertIn("fs.add_library_location", menus_src)

    # Item 6: Context-Sensitive Command Bar (FolderBand)
    def test_06_context_sensitive_command_bar(self) -> None:
        FE = self.fs_mod.FileEntry
        resolve = self.menus_mod.compute_command_bar_actions

        # Empty selection in local folder -> Include in library + New folder shown
        act_empty = resolve("file:///home/d", [], is_local=True)
        self.assertIn("include_lib", act_empty)
        self.assertIn("new_folder", act_empty)
        self.assertNotIn("open_split", act_empty)
        self.assertNotIn("extract_all", act_empty)

        # Archive selected -> Open split + Extract all shown, New folder hidden
        for arc_name in ("backup.zip", "pkg.tar.gz", "data.7z", "pack.rar"):
            arc = FE(arc_name, arc_name, f"file:///{arc_name}", f"/{arc_name}", False, False, 100, 1.0, "application/zip", "application-x-archive", "type.archive")
            act_arc = resolve("file:///home/d", [arc], is_local=True)
            self.assertIn("open_split", act_arc)
            self.assertIn("extract_all", act_arc)
            self.assertNotIn("new_folder", act_arc)

        # Image selected -> Open split + Preview + Set as desktop background, New folder hidden
        img = FE("wall.png", "wall.png", "file:///wall.png", "/wall.png", False, False, 100, 1.0, "image/png", "image-x-generic", "type.image")
        act_img = resolve("file:///home/d", [img], is_local=True)
        self.assertIn("open_split", act_img)
        self.assertIn("preview", act_img)
        self.assertIn("set_background", act_img)
        self.assertNotIn("new_folder", act_img)

        # Inside aero7://libraries -> New library shown
        act_libs = resolve("aero7://libraries", [], is_local=False)
        self.assertIn("new_library", act_libs)

        menus_src = (EXPLORER_DIR / "explorer_menus.py").read_text(encoding="utf-8")
        self.assertIn("Win32SplitButton", menus_src)
        self.assertIn("get_all_for_type", menus_src)


# ---------------------------------------------------------------------------
# Part B Tests: 7 Classic Accessories (Items 7 - 13)
# ---------------------------------------------------------------------------


class TestAccessoriesMechanisms(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.pv = _load_module(APPS_DIR / "photoviewer" / "aero7_photoviewer.py", "t5_photoviewer")
        cls.notepad = _load_module(APPS_DIR / "notepad" / "aero7_notepad.py", "t5_notepad")
        cls.run_mod = _load_module(APPS_DIR / "run" / "aero7_run.py", "t5_run")
        cls.snip = _load_module(APPS_DIR / "snipping" / "aero7_snipping.py", "t5_snipping")
        cls.gadgets_core = _load_module(APPS_DIR / "gadgets" / "gadgets_core.py", "t5_gadgets_core", [APPS_DIR / "gadgets"])
        cls.shutdown = _load_module(APPS_DIR / "shutdown" / "aero7_shutdown.py", "t5_shutdown")

    # Item 7: Photo Viewer 1600% piecewise log zoom + Ctrl+0 / Ctrl+Alt+0 bindings
    def test_07_photoviewer_zoom_and_shortcuts(self) -> None:
        self.assertEqual(self.pv.MAX_ZOOM, 16.0)
        self.assertEqual(self.pv.SLIDER_MAX_PCT, 1600.0)
        self.assertAlmostEqual(self.pv.slider_pos_to_zoom_pct(0.0), 10.0, places=4)
        self.assertAlmostEqual(self.pv.slider_pos_to_zoom_pct(0.5), 100.0, places=4)
        self.assertAlmostEqual(self.pv.slider_pos_to_zoom_pct(0.75), 400.0, places=4)
        self.assertAlmostEqual(self.pv.slider_pos_to_zoom_pct(1.0), 1600.0, places=4)

        for pct in (10.0, 25.0, 50.0, 100.0, 200.0, 400.0, 800.0, 1600.0):
            pos = self.pv.zoom_pct_to_slider_pos(pct)
            self.assertAlmostEqual(self.pv.slider_pos_to_zoom_pct(pos), pct, places=4)

        src = (APPS_DIR / "photoviewer" / "aero7_photoviewer.py").read_text(encoding="utf-8")
        self.assertIn("if ctrl and alt and keyval in (Gdk.KEY_0, Gdk.KEY_KP_0):", src)
        self.assertIn("if ctrl and not alt and keyval in (Gdk.KEY_0, Gdk.KEY_KP_0):\n            self.set_actual_size()", src)

    # Item 8: Calculator non-resizable fixed keypad with clean mode resize
    def test_08_calculator_fixed_resizable_false(self) -> None:
        src = (APPS_DIR / "calc" / "aero7_calc.py").read_text(encoding="utf-8")
        self.assertIn("self.set_resizable(False)", src)
        self.assertIn("self.set_size_request(sw, sh)", src)
        self.assertIn("self.set_default_size(sw, sh)", src)

    # Item 9: Notepad Word Wrap / Status Bar / Go To state machine
    def test_09_notepad_word_wrap_statusbar_goto(self) -> None:
        res = self.notepad.resolve_notepad_word_wrap_state
        # Word Wrap ON -> hides status bar, disables Status Bar & Go To regardless of pref
        self.assertEqual(
            res(True, True),
            {"statusbar_visible": False, "statusbar_sensitive": False, "goto_sensitive": False},
        )
        self.assertEqual(
            res(True, False),
            {"statusbar_visible": False, "statusbar_sensitive": False, "goto_sensitive": False},
        )
        # Word Wrap OFF -> restores pref and re-enables both
        self.assertEqual(
            res(False, True),
            {"statusbar_visible": True, "statusbar_sensitive": True, "goto_sensitive": True},
        )
        self.assertEqual(
            res(False, False),
            {"statusbar_visible": False, "statusbar_sensitive": True, "goto_sensitive": True},
        )

        src = (APPS_DIR / "notepad" / "aero7_notepad.py").read_text(encoding="utf-8")
        self.assertIn("self._statusbar_pref", src)
        self.assertIn("if self._loading_active or self.word_wrap:", src)
        self.assertIn("if key == Gdk.KEY_g:\n                    if not self.word_wrap:", src)

    # Item 10: Run aliases + elevated pkexec env resolving absolute WAYLAND_DISPLAY without leaking XDG_RUNTIME_DIR
    def test_10_run_aliases_and_elevated_env(self) -> None:
        self.assertIn("shell:sendto", self.run_mod._SHELL_DIR_ALIASES)
        for msc in ("devmgmt.msc", "compmgmt.msc", "diskmgmt.msc"):
            self.assertIn(msc, self.run_mod._WIN_ALIASES)

        pairs = self.run_mod.build_elevated_env_pairs(
            {
                "DISPLAY": ":0",
                "WAYLAND_DISPLAY": "wayland-0",
                "XAUTHORITY": "/run/user/1000/xauth",
                "XDG_RUNTIME_DIR": "/run/user/1000",
                "DBUS_SESSION_BUS_ADDRESS": "unix:path=/run/user/1000/bus",
            }
        )
        # Never forward unprivileged XDG_RUNTIME_DIR or user DBUS into root pkexec,
        # while resolving relative WAYLAND_DISPLAY into an explicit absolute Wayland socket path.
        self.assertFalse(any(p.startswith("XDG_RUNTIME_DIR=") for p in pairs))
        self.assertFalse(any(p.startswith("DBUS_SESSION_BUS_ADDRESS=") for p in pairs))
        self.assertIn("WAYLAND_DISPLAY=/run/user/1000/wayland-0", pairs)
        self.assertIn("DISPLAY=:0", pairs)
        self.assertIn("XAUTHORITY=/run/user/1000/xauth", pairs)

        # Already-absolute WAYLAND_DISPLAY is preserved verbatim; traversal in XDG_RUNTIME_DIR is rejected
        abs_pairs = self.run_mod.build_elevated_env_pairs(
            {
                "WAYLAND_DISPLAY": "/run/user/1000/wayland-1",
                "XDG_RUNTIME_DIR": "/tmp/../etc",
            }
        )
        self.assertIn("WAYLAND_DISPLAY=/run/user/1000/wayland-1", abs_pairs)
        self.assertFalse(any(p.startswith("XDG_RUNTIME_DIR=") for p in abs_pairs))

    # Item 11: Snipping Tool Highlighter OPERATOR_MULTIPLY, Window Hover Hit-Test, DWM mask
    def test_11_snipping_highlighter_window_picker_and_dwm_mask(self) -> None:
        ops: list[int] = []

        class _FakeCairo:
            def save(self) -> None:
                pass

            def restore(self) -> None:
                pass

            def set_source_rgba(self, *_a: Any) -> None:
                pass

            def set_line_width(self, *_a: Any) -> None:
                pass

            def set_line_cap(self, *_a: Any) -> None:
                pass

            def set_line_join(self, *_a: Any) -> None:
                pass

            def set_operator(self, op: int) -> None:
                ops.append(op)

            def move_to(self, *_a: Any) -> None:
                pass

            def line_to(self, *_a: Any) -> None:
                pass

            def stroke(self) -> None:
                pass

        stroke = self.snip.Stroke(
            kind="highlighter",
            color=(1.0, 0.96, 0.12),
            width=18.0,
            alpha=0.45,
            points=[(10.0, 10.0), (120.0, 10.0)],
        )
        self.snip.draw_stroke(_FakeCairo(), stroke)
        self.assertEqual(ops, [self.snip.cairo.OPERATOR_MULTIPLY])

        # Window-rect hit testing skips minimized & Snipping overlay, prefers focused overlap
        wins = [
            {"id": 1, "title": "Aero7 Snip Selection", "app_id": "org.aero7.SnippingTool", "x": 0, "y": 0, "w": 2560, "h": 1440, "focused": True, "minimized": False},
            {"id": 2, "title": "Minimized App", "app_id": "org.test.Min", "x": 100, "y": 100, "w": 500, "h": 400, "focused": False, "minimized": True},
            {"id": 3, "title": "Back Window", "app_id": "org.test.Back", "x": 50, "y": 50, "w": 800, "h": 600, "focused": False, "minimized": False},
            {"id": 4, "title": "Notepad", "app_id": "org.aero7.Notepad", "x": 200, "y": 150, "w": 400, "h": 300, "focused": True, "minimized": False},
        ]
        hit_front = self.snip.hit_test_window_rect(300, 250, wins)
        self.assertIsNotNone(hit_front)
        assert hit_front is not None
        self.assertEqual(hit_front["title"], "Notepad")

        hit_back = self.snip.hit_test_window_rect(80, 80, wins)
        self.assertIsNotNone(hit_back)
        assert hit_back is not None
        self.assertEqual(hit_back["title"], "Back Window")

        self.assertIsNone(self.snip.hit_test_window_rect(2000, 1200, wins))

        src = (APPS_DIR / "snipping" / "aero7_snipping.py").read_text(encoding="utf-8")
        self.assertIn("set_dwm_caption_button_mask", src)
        self.assertIn("list_window_rects", src)
        self.assertIn("ListWindowRects", src)

    # Item 12: Desktop Gadgets (CLOCK_FACE_COUNT==8, PicturePuzzle, Currency, Blur Exclusion, Hover Split, Portal Fallback)
    def test_12_gadgets_clock_puzzle_currency_blur_and_chrome(self) -> None:
        self.assertEqual(self.gadgets_core.CLOCK_FACE_COUNT, 8)
        self.assertIn("puzzle", self.gadgets_core.GADGET_ORDER)
        self.assertIn("currency", self.gadgets_core.GADGET_ORDER)

        # Shaped/circular blur exclusion
        self.assertFalse(self.gadgets_core.should_enable_dwm_blur_behind("clock"))
        self.assertFalse(self.gadgets_core.should_enable_dwm_blur_behind("cpumeter"))
        self.assertFalse(self.gadgets_core.should_enable_dwm_blur_behind("cpu_meter"))
        for rect_kind in ("calendar", "notes", "slideshow", "weather", "feeds", "puzzle", "currency"):
            self.assertTrue(self.gadgets_core.should_enable_dwm_blur_behind(rect_kind))

        # PicturePuzzle 4x4 state machine: shuffle -> move -> hint -> solve
        pz = self.gadgets_core.PicturePuzzleState()
        self.assertTrue(pz.is_solved())
        pz.shuffle(steps=40, rng=random.Random(42))
        self.assertFalse(pz.is_solved())
        self.assertEqual(pz.moves, 0)
        hint = pz.hint_index()
        self.assertIsNotNone(hint)
        assert hint is not None
        self.assertTrue(pz.can_move(hint))
        self.assertTrue(pz.move_tile(hint))
        self.assertEqual(pz.moves, 1)

        # Solve from 1 move away
        almost = list(range(1, 15)) + [0, 15]
        pz2 = self.gadgets_core.PicturePuzzleState(almost)
        self.assertFalse(pz2.is_solved())
        self.assertFalse(pz2.move_tile(0))  # non-adjacent rejected
        self.assertTrue(pz2.move_tile(15))
        self.assertTrue(pz2.is_solved())

        # Currency conversion & formatting
        eur = self.gadgets_core.convert_currency(100.0, "USD", "EUR")
        self.assertAlmostEqual(eur, 92.0, places=4)
        back_usd = self.gadgets_core.convert_currency(eur, "EUR", "USD")
        self.assertAlmostEqual(back_usd, 100.0, places=4)
        jpy = self.gadgets_core.convert_currency(100.0, "USD", "JPY")
        self.assertEqual(self.gadgets_core.format_currency_amount(jpy, "JPY"), "15,400")
        self.assertEqual(self.gadgets_core.format_currency_amount(eur, "EUR"), "92.00")

        # Verify split hover buttons, options dialogs & aero7-dwm portal socket fallback wiring
        gw_src = (APPS_DIR / "gadgets" / "gadget_widgets.py").read_text(encoding="utf-8")
        self.assertIn("class WeatherOptionsDialog", gw_src)
        self.assertIn("class FeedOptionsDialog", gw_src)
        self.assertIn("class PicturePuzzleGadget", gw_src)
        self.assertIn("class CurrencyGadget", gw_src)
        self.assertIn("self.btn_size", gw_src)
        self.assertIn("self.btn_options", gw_src)
        self.assertIn("dwm_portal_get_window_geometry", gw_src)
        self.assertIn("dwm_portal_move_window", gw_src)
        self.assertIn("should_enable_dwm_blur_behind", gw_src)

        ag_src = (APPS_DIR / "gadgets" / "aero7_gadgets.py").read_text(encoding="utf-8")
        self.assertIn("widget.open_options_dialog", ag_src)
        self.assertIn("widget.toggle_large_size", ag_src)

    # Item 13: Shutdown hibernate persistence + save_last_action strictly BEFORE execute_power_action
    def test_13_shutdown_hibernate_and_save_before_exec(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            prefs = Path(tmp) / "prefs.json"
            self.assertTrue(self.shutdown.save_last_action("hibernate", prefs_path=prefs))
            self.assertEqual(self.shutdown.load_last_action(prefs_path=prefs), "hibernate")
            self.assertEqual(self.shutdown.resolve_initial_action(None, prefs_path=prefs), "hibernate")
            self.assertEqual(self.shutdown.resolve_initial_action("hibernate", prefs_path=prefs), "hibernate")

        # Verify save_last_action is strictly BEFORE execute_power_action inside _on_ok_clicked
        src = (APPS_DIR / "shutdown" / "aero7_shutdown.py").read_text(encoding="utf-8")
        m_ok = re.search(r"def _on_ok_clicked\b.*?(?=\n    def |\Z)", src, re.S)
        self.assertIsNotNone(m_ok)
        assert m_ok is not None
        body = m_ok.group(0)
        idx_save = body.find("save_last_action(")
        idx_exec = body.find("execute_power_action(")
        self.assertGreater(idx_save, 0)
        self.assertGreater(idx_exec, 0)
        self.assertLess(idx_save, idx_exec)


# ---------------------------------------------------------------------------
# Cross-Cutting Guards: Pure Unix LF, 5-Language i18n Parity, Zero Gtk.FileDialog
# ---------------------------------------------------------------------------


class TestTrack5CrossCuttingInvariants(unittest.TestCase):
    TOUCHED_FILES: tuple[Path, ...] = (
        EXPLORER_DIR / "progress_dialog.py",
        EXPLORER_DIR / "aero7_explorer.py",
        EXPLORER_DIR / "explorer_menus.py",
        EXPLORER_DIR / "explorer_views.py",
        EXPLORER_DIR / "explorer_preview.py",
        EXPLORER_DIR / "fs_backend.py",
        EXPLORER_DIR / "i18n.py",
        EXPLORER_DIR / "explorer.css",
        APPS_DIR / "photoviewer" / "aero7_photoviewer.py",
        APPS_DIR / "calc" / "aero7_calc.py",
        APPS_DIR / "notepad" / "aero7_notepad.py",
        APPS_DIR / "run" / "aero7_run.py",
        APPS_DIR / "snipping" / "aero7_snipping.py",
        APPS_DIR / "gadgets" / "gadgets_core.py",
        APPS_DIR / "gadgets" / "gadget_widgets.py",
        APPS_DIR / "gadgets" / "aero7_gadgets.py",
        APPS_DIR / "gadgets" / "gadgets.css",
        APPS_DIR / "shutdown" / "aero7_shutdown.py",
        REPO_ROOT / "tests" / "test_win7_mech_explorer_accessories.py",
    )

    def test_pure_unix_lf_and_no_gtk_file_dialog(self) -> None:
        for path in self.TOUCHED_FILES:
            raw = path.read_bytes()
            self.assertNotIn(b"\r", raw, f"CRLF found in {path}")
            if path.suffix == ".py" and path.parent != REPO_ROOT / "tests":
                txt = raw.decode("utf-8")
                self.assertNotIn("Gtk.FileDialog(", txt, f"Forbidden Gtk.FileDialog() in {path}")

    def test_five_language_i18n_parity(self) -> None:
        targets = [
            (EXPLORER_DIR / "i18n.py", "STRINGS"),
            (APPS_DIR / "snipping" / "aero7_snipping.py", "STRINGS"),
            (APPS_DIR / "gadgets" / "gadget_widgets.py", "GADGET_STRINGS"),
        ]
        for idx, (path, dict_name) in enumerate(targets):
            extra = [path.parent]
            mod = _load_module(path, f"t5_i18n_chk_{idx}", extra)
            table = getattr(mod, dict_name)
            self.assertEqual(set(table.keys()), set(LANGS), f"Language mismatch in {path}")
            en_keys = set(table["en"].keys())
            for lang in LANGS:
                self.assertEqual(set(table[lang].keys()), en_keys, f"Key mismatch for {lang} in {path}")
                for k, en_val in table["en"].items():
                    en_ph = sorted(PLACEHOLDER_RE.findall(en_val))
                    lg_ph = sorted(PLACEHOLDER_RE.findall(table[lang][k]))
                    self.assertEqual(lg_ph, en_ph, f"Placeholder mismatch {path}:{lang}:{k}")


if __name__ == "__main__":
    unittest.main()
