#!/usr/bin/env python3
"""
M12 (v1.6) Explorer Secondary Dialogs & Cross-Track Parity Regression Suite (Track E3).

Pure Python standard library `unittest` (zero GTK display service, zero Pillow,
zero third-party pip packages; runs identically on Windows dev hosts and AlmaLinux 10).

Covers:
  1. `src/explorer/folder_options_dialog.py`:
     - Frozen contract `FolderOptionsState` & `default_folder_options()`
     - State cloning, diffing, `ADVANCED_SETTINGS_SPEC` coverage, 5-language fallback i18n
     - `Aero7FolderOptionsDialog` API & E1/fallback inheritance guard
  2. `src/explorer/properties_dialog.py`:
     - Pure-stdlib image dimension parsing (`parse_image_dimensions`) for synthetic
       PNG (`2560 x 1440`), BMP (v3 bottom-up, top-down negative height, OS/2 v1),
       JPEG (baseline SOF0 + APP0/APP1/DQT, progressive SOF2 + fill bytes), GIF, WebP
     - `read_detail_rows(path, meta, i18n)` metadata & MIME coverage
     - POSIX permission matrix (`build_mode_from_matrix`, `format_mode_preview`),
       read-only/hidden toggles, disk allocation, and cancellable `compute_dir_stats`
     - 3-tab `Aero7PropertiesDialog` signature & 5-language fallback i18n guard
  3. `src/explorer/progress_dialog.py` & `src/explorer/archive_helper.py`:
     - Rate/size/mtime/ETA formatters & `progress_bar_state()` visual state machine
     - `OperationContext` pause/resume (excluding pause time), cancel wakeup, speed/ETA
     - `ConflictInfo` & conflict resolution (`replace`/`skip`/`keep_both`/`cancel`/`apply_all`)
     - End-to-end `copy_move_worker`, `compress_to_zip_worker`, `extract_archive_worker`
       (.zip & .tar.gz), Zip/Tar Slip traversal protection, and legacy 5-arg ctx compatibility
  4. `docs/M12_EXPLORER_PARITY_CONTRACT.md` static guardrails:
     - Pure Unix LF, zero external pip imports, 9px crystal bezel invariant
     - Strict GTK4 CSS compliance (balanced braces, zero forbidden web/St CSS properties)
     - Smooth cross-track contract checks for Track E1 & Track E2 symbols/views/i18n
"""

from __future__ import annotations

import ast
import importlib.util
import io
import json
import os
import re
import stat
import struct
import sys
import tarfile
import tempfile
import threading
import time
import unittest
import zipfile
import zlib
from pathlib import Path
from typing import Any

REPO_ROOT = Path(__file__).resolve().parents[1]
SRC_DIR = REPO_ROOT / "src"
EXPLORER_DIR = SRC_DIR / "explorer"
COMMON_DIR = SRC_DIR / "apps" / "common"
TOKENS_PATH = REPO_ROOT / "tokens" / "aero7-tokens.json"
CONTRACT_DOC = REPO_ROOT / "docs" / "M12_EXPLORER_PARITY_CONTRACT.md"
BUILD_PY = SRC_DIR / "scripts" / "build.py"
GTK4_TMPL = SRC_DIR / "themes" / "gtk-4.0" / "gtk.css.tmpl"
CHROME_CSS = COMMON_DIR / "aero7_chrome.css"
EXPLORER_CSS = EXPLORER_DIR / "explorer.css"
AERO7_WINDOW_PY = COMMON_DIR / "aero7_window.py"
AERO7_NAV_BAR_PY = COMMON_DIR / "aero7_nav_bar.py"
EXPLORER_PY = EXPLORER_DIR / "aero7_explorer.py"
EXPLORER_I18N_PY = EXPLORER_DIR / "i18n.py"
WINDOW_GLASS_JS = SRC_DIR / "extension" / "modules" / "windowGlass.js"

LANGS = ("en", "zh-CN", "zh-TW", "ja", "ko")


def _load_module(name: str, path: Path):
    spec = importlib.util.spec_from_file_location(name, path)
    assert spec and spec.loader
    mod = importlib.util.module_from_spec(spec)
    sys.modules[name] = mod
    spec.loader.exec_module(mod)
    return mod


def _ensure_explorer_importable() -> None:
    exp_str = str(EXPLORER_DIR)
    if exp_str not in sys.path:
        sys.path.insert(0, exp_str)


class _StubI18n:
    """Minimal headless I18n stub mirroring src/explorer/i18n.py behavior."""

    def __init__(self, lang: str = "en", overrides: dict[str, str] | None = None) -> None:
        self.lang = lang
        self._overrides = dict(overrides or {})

    def t(self, key: str, **kwargs: Any) -> str:
        raw = self._overrides.get(key, key)
        if kwargs:
            try:
                return raw.format(**kwargs)
            except Exception:
                return raw
        return raw


# ---------------------------------------------------------------------------
# Pure-Python Synthetic Image Builders (Zero Pillow Dependency)
# ---------------------------------------------------------------------------

def _make_png(width: int, height: int) -> bytes:
    """Build a valid minimal PNG with exact IHDR width x height."""
    def _chunk(tag: bytes, payload: bytes) -> bytes:
        crc = zlib.crc32(tag + payload) & 0xFFFFFFFF
        return struct.pack(">I", len(payload)) + tag + payload + struct.pack(">I", crc)

    ihdr = struct.pack(">IIBBBBB", width, height, 8, 6, 0, 0, 0)
    idat = zlib.compress(b"\x00\x00\x00\x00\x00", level=1)
    return b"\x89PNG\r\n\x1a\n" + _chunk(b"IHDR", ihdr) + _chunk(b"IDAT", idat) + _chunk(b"IEND", b"")


def _make_bmp_v3(width: int, height: int, *, top_down: bool = False) -> bytes:
    """Build a minimal 40-byte BITMAPINFOHEADER BMP file."""
    bi_h = -height if top_down else height
    file_hdr = struct.pack("<2sIHHI", b"BM", 58, 0, 0, 54)
    dib_hdr = struct.pack("<IiiHHIIiiII", 40, width, bi_h, 1, 24, 0, 4, 0, 0, 0, 0)
    return file_hdr + dib_hdr + b"\x00\x00\x00\x00"


def _make_bmp_core(width: int, height: int) -> bytes:
    """Build a minimal 12-byte BITMAPCOREHEADER (OS/2) BMP file."""
    file_hdr = struct.pack("<2sIHHI", b"BM", 30, 0, 0, 26)
    core_hdr = struct.pack("<IHHHH", 12, width, height, 1, 24)
    return file_hdr + core_hdr + b"\x00\x00\x00\x00"


def _make_jpeg(width: int, height: int, *, sof_marker: int = 0xC0, extra_fill: bool = False) -> bytes:
    """Build a valid synthetic JPEG header sequence with APP0, APP1, DQT, SOF, and EOI."""
    def _seg(marker: int, payload: bytes) -> bytes:
        prefix = b"\xff\xff\xff" if extra_fill else b"\xff"
        return prefix + bytes([marker]) + struct.pack(">H", len(payload) + 2) + payload

    app0 = _seg(0xE0, b"JFIF\x00\x01\x01\x00\x00\x01\x00\x01\x00\x00")
    app1 = _seg(0xE1, b"Exif\x00\x00" + b"\x00" * 64)
    dqt = _seg(0xDB, b"\x00" + bytes(range(64)))
    # SOF payload: precision(1) + height(2) + width(2) + num_components(1) + comp_spec(3)
    sof_payload = struct.pack(">BHHB", 8, height, width, 1) + b"\x01\x11\x00"
    sof = _seg(sof_marker, sof_payload)
    return b"\xff\xd8" + app0 + app1 + dqt + sof + b"\xff\xd9"


def _make_gif(width: int, height: int, *, version: bytes = b"GIF89a") -> bytes:
    """Build a minimal valid GIF87a / GIF89a header + trailer."""
    return version + struct.pack("<HHBBB", width, height, 0, 0, 0) + b"\x3b"


def _make_webp_vp8x(width: int, height: int) -> bytes:
    """Build a minimal RIFF WEBP VP8X extended header."""
    w_m1 = (width - 1).to_bytes(3, "little")
    h_m1 = (height - 1).to_bytes(3, "little")
    vp8x_data = b"\x00\x00\x00\x00" + w_m1 + h_m1
    body = b"WEBP" + b"VP8X" + struct.pack("<I", len(vp8x_data)) + vp8x_data
    return b"RIFF" + struct.pack("<I", len(body)) + body


def _make_webp_vp8l(width: int, height: int) -> bytes:
    """Build a minimal RIFF WEBP VP8L lossless header."""
    bits = ((width - 1) & 0x3FFF) | (((height - 1) & 0x3FFF) << 14)
    vp8l_data = b"\x2f" + struct.pack("<I", bits) + b"\x00\x00\x00\x00"
    body = b"WEBP" + b"VP8L" + struct.pack("<I", len(vp8l_data)) + vp8l_data
    return b"RIFF" + struct.pack("<I", len(body)) + body


# ---------------------------------------------------------------------------
# 1. Folder Options Dialog Pure Model & Contract Tests
# ---------------------------------------------------------------------------

class TestFolderOptionsModel(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        _ensure_explorer_importable()
        cls.mod = _load_module("aero7_m12_fopt", EXPLORER_DIR / "folder_options_dialog.py")

    def test_default_folder_options_matches_frozen_contract(self) -> None:
        st = self.mod.default_folder_options()
        self.assertIsInstance(st, self.mod.FolderOptionsState)
        self.assertEqual(
            st,
            self.mod.FolderOptionsState(
                show_hidden=False,
                hide_extensions=False,
                show_menu_bar=False,
                show_status_bar=False,
                show_nav_pane=True,
                show_details_pane=True,
                show_preview_pane=False,
                single_click_open=False,
                show_file_icon_on_thumb=True,
            ),
        )
        # Mutating returned instance must not pollute future calls
        st.show_hidden = True
        st.show_status_bar = True
        fresh = self.mod.default_folder_options()
        self.assertFalse(fresh.show_hidden)
        self.assertFalse(fresh.show_status_bar)

    def test_clone_and_diff_folder_options(self) -> None:
        base = self.mod.default_folder_options()
        cloned = self.mod.clone_folder_options(base)
        self.assertEqual(base, cloned)
        self.assertEqual(self.mod.diff_folder_options(base, cloned), {})

        cloned.hide_extensions = True
        cloned.show_menu_bar = True
        cloned.single_click_open = True
        diff = self.mod.diff_folder_options(base, cloned)
        self.assertEqual(
            diff,
            {
                "hide_extensions": (False, True),
                "show_menu_bar": (False, True),
                "single_click_open": (False, True),
            },
        )
        self.assertFalse(base.hide_extensions)

    def test_advanced_settings_spec_covers_contract_view_options(self) -> None:
        fields = {field for _kind, field, _key, _indent in self.mod.ADVANCED_SETTINGS_SPEC if field}
        for required_field in (
            "show_hidden",
            "hide_extensions",
            "show_menu_bar",
            "show_status_bar",
            "show_file_icon_on_thumb",
            "show_nav_pane",
            "show_details_pane",
            "show_preview_pane",
        ):
            self.assertIn(required_field, fields)

    def test_5lang_fallback_i18n_and_override_precedence(self) -> None:
        tbl = self.mod._FALLBACK_STRINGS
        en_keys = set(tbl["en"].keys())
        for lg in LANGS:
            self.assertIn(lg, tbl)
            self.assertEqual(set(tbl[lg].keys()), en_keys, f"Language {lg} key mismatch in folder_options_dialog")

        contract_fopt_keys = (
            "fopt.tab_general",
            "fopt.tab_view",
            "fopt.browse_group",
            "fopt.click_group",
            "fopt.single_click",
            "fopt.double_click",
            "fopt.nav_group",
            "fopt.adv_group",
            "fopt.hide_ext",
            "fopt.always_menu",
            "fopt.show_status",
            "fopt.thumb_icon",
            "fopt.restore_defaults",
        )
        stub_zh = _StubI18n("zh-CN")
        for key in contract_fopt_keys:
            resolved = self.mod._tr(stub_zh, key)
            self.assertNotEqual(resolved, key, f"Fallback failed for {key}")
            self.assertTrue(len(resolved) > 0)

        # When i18n supplies a translated value, it must take precedence over fallback
        stub_override = _StubI18n("en", {"fopt.tab_general": "Custom General Tab"})
        self.assertEqual(self.mod._tr(stub_override, "fopt.tab_general"), "Custom General Tab")

    def test_dialog_class_signature_and_propsheet_fallback_in_ast(self) -> None:
        src = (EXPLORER_DIR / "folder_options_dialog.py").read_text(encoding="utf-8")
        tree = ast.parse(src)
        cls_nodes = [n for n in ast.walk(tree) if isinstance(n, ast.ClassDef) and n.name == "Aero7FolderOptionsDialog"]
        self.assertEqual(len(cls_nodes), 1)
        init_fn = next(n for n in cls_nodes[0].body if isinstance(n, ast.FunctionDef) and n.name == "__init__")
        arg_names = [a.arg for a in init_fn.args.args]
        self.assertEqual(arg_names, ["self", "parent", "state", "i18n", "on_apply"])
        self.assertIn("Aero7PropertySheetDialog", src)
        self.assertIn("Aero7DialogWindow", src)


# ---------------------------------------------------------------------------
# 2. Properties Dialog Details Tab, Image Parsers & Permissions Matrix Tests
# ---------------------------------------------------------------------------

class TestPropertiesDialogDetailsAndPermissions(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        _ensure_explorer_importable()
        cls.mod = _load_module("aero7_m12_props", EXPLORER_DIR / "properties_dialog.py")

    def test_image_dimension_parsers_png_bmp_jpeg_gif_webp(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            cases = [
                ("wallpaper_2k.png", _make_png(2560, 1440), (2560, 1440), "image/png"),
                ("screen_fhd.png", _make_png(1920, 1080), (1920, 1080), "image/png"),
                ("tile_v3.bmp", _make_bmp_v3(800, 600, top_down=False), (800, 600), "image/bmp"),
                ("tile_topdown.bmp", _make_bmp_v3(1280, 720, top_down=True), (1280, 720), "image/bmp"),
                ("icon_core.bmp", _make_bmp_core(64, 48), (64, 48), "image/bmp"),
                ("photo_4k.jpg", _make_jpeg(3840, 2160, sof_marker=0xC0), (3840, 2160), "image/jpeg"),
                ("progressive.jpeg", _make_jpeg(1024, 768, sof_marker=0xC2, extra_fill=True), (1024, 768), "image/jpeg"),
                ("anim.gif", _make_gif(320, 240, version=b"GIF89a"), (320, 240), "image/gif"),
                ("tiny87.gif", _make_gif(16, 16, version=b"GIF87a"), (16, 16), "image/gif"),
                ("ext.webp", _make_webp_vp8x(1920, 1080), (1920, 1080), "image/webp"),
                ("lossless.webp", _make_webp_vp8l(512, 256), (512, 256), "image/webp"),
            ]
            i18n = _StubI18n("zh-CN")

            for fname, blob, expected_dims, expected_mime in cases:
                fp = root / fname
                fp.write_bytes(blob)
                self.assertEqual(
                    self.mod.parse_image_dimensions(fp),
                    expected_dims,
                    f"Dimension parse failed for {fname}",
                )
                meta = self.mod.read_posix_meta(fp)
                self.assertIsNotNone(meta)
                rows = self.mod.read_detail_rows(fp, meta, i18n)
                row_map = dict(rows)
                self.assertEqual(
                    row_map.get("分辨率"),
                    f"{expected_dims[0]} × {expected_dims[1]}",
                    f"Missing or wrong resolution row for {fname}: {rows}",
                )
                self.assertEqual(row_map.get("MIME 类型"), expected_mime)
                self.assertIn("所有者", row_map)
                self.assertIn("权限", row_map)

    def test_read_detail_rows_non_image_corrupt_dir_and_none(self) -> None:
        i18n = _StubI18n("en")
        self.assertEqual(self.mod.read_detail_rows(None, None, i18n), [])

        with tempfile.TemporaryDirectory() as td:
            root = Path(td)

            # Corrupt/truncated PNG must not crash
            bad_png = root / "broken.png"
            bad_png.write_bytes(b"\x89PNG\r\n\x1a\n\x00\x00")
            self.assertIsNone(self.mod.parse_image_dimensions(bad_png))
            bad_rows = dict(self.mod.read_detail_rows(bad_png, None, i18n))
            self.assertNotIn("Dimensions", bad_rows)
            self.assertEqual(bad_rows.get("MIME type"), "image/png")

            # Corrupt JPEG must not crash
            bad_jpg = root / "broken.jpg"
            bad_jpg.write_bytes(b"\xff\xd8\xff\xe0\x00\x01")
            self.assertIsNone(self.mod.parse_image_dimensions(bad_jpg))

            # Plain text file
            txt = root / ".hidden_notes.txt"
            txt.write_text("hello aero7", encoding="utf-8")
            txt_rows = dict(self.mod.read_detail_rows(txt, None, i18n))
            self.assertEqual(txt_rows.get("Name"), ".hidden_notes.txt")
            self.assertEqual(txt_rows.get("MIME type"), "text/plain")
            self.assertNotIn("Dimensions", txt_rows)
            self.assertIn("Hidden", txt_rows.get("Attributes", ""))

            # Directory
            sub = root / "subdir"
            sub.mkdir()
            dir_rows = dict(self.mod.read_detail_rows(sub, None, i18n))
            self.assertEqual(dir_rows.get("MIME type"), "inode/directory")
            self.assertIn("Permissions", dir_rows)

    def test_permission_bit_matrix_special_bits_and_attributes(self) -> None:
        # Preserve setuid (0o4000), setgid (0o2000), sticky (0o1000) bits
        mode_suid = self.mod.build_mode_from_matrix(
            0o4600,
            {"owner": (True, True, True), "group": (True, False, True), "others": (True, False, True)},
        )
        self.assertEqual(mode_suid, 0o4755)

        mode_sgid = self.mod.build_mode_from_matrix(
            0o2000,
            {"owner": (True, True, False), "group": (True, False, False), "others": (False, False, False)},
        )
        self.assertEqual(mode_sgid, 0o2640)

        mode_sticky = self.mod.build_mode_from_matrix(
            0o1000,
            {"owner": (True, True, True), "group": (True, True, True), "others": (True, True, True)},
        )
        self.assertEqual(mode_sticky, 0o1777)

        sym_file, oct_file = self.mod.format_mode_preview(stat.S_IFREG | 0o644, 0o755)
        self.assertEqual(sym_file, "-rwxr-xr-x")
        self.assertEqual(oct_file, "0755")

        sym_dir, oct_dir = self.mod.format_mode_preview(stat.S_IFDIR | 0o700, 0o750)
        self.assertEqual(sym_dir, "drwxr-x---")
        self.assertEqual(oct_dir, "0750")

        # Read-only toggle helpers
        self.assertFalse(self.mod.is_readonly_mode(0o644))
        ro_mode = self.mod.apply_readonly_to_mode(0o664, True)
        self.assertEqual(ro_mode, 0o444)
        self.assertTrue(self.mod.is_readonly_mode(ro_mode))
        rw_mode = self.mod.apply_readonly_to_mode(ro_mode, False)
        self.assertEqual(rw_mode, 0o644)
        self.assertFalse(self.mod.is_readonly_mode(rw_mode))

        # Hidden dotfile helpers
        self.assertFalse(self.mod.is_hidden_name("readme.txt"))
        self.assertTrue(self.mod.is_hidden_name(".bashrc"))
        self.assertFalse(self.mod.is_hidden_name("."))
        self.assertFalse(self.mod.is_hidden_name(".."))
        self.assertEqual(self.mod.toggle_hidden_name("readme.txt", True), ".readme.txt")
        self.assertEqual(self.mod.toggle_hidden_name(".readme.txt", False), "readme.txt")

        # Disk size estimation fallback
        self.assertEqual(self.mod.compute_size_on_disk(0), 0)
        self.assertEqual(self.mod.compute_size_on_disk(1), 4096)
        self.assertEqual(self.mod.compute_size_on_disk(4096), 4096)
        self.assertEqual(self.mod.compute_size_on_disk(4097), 8192)

    def test_compute_dir_stats_and_cancellation(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            (root / "a.bin").write_bytes(b"x" * 100)
            sub = root / "sub"
            sub.mkdir()
            (sub / "b.bin").write_bytes(b"y" * 250)
            (root / "empty_dir").mkdir()

            total_b, files, folders = self.mod.compute_dir_stats(root)
            self.assertEqual(total_b, 350)
            self.assertEqual(files, 2)
            self.assertEqual(folders, 2)

            t_b, d_b, f2, d2 = self.mod.compute_dir_stats_with_disk(root)
            self.assertEqual((t_b, f2, d2), (350, 2, 2))
            self.assertGreaterEqual(d_b, 350)

            cancel = threading.Event()
            cancel.set()
            cb, cf, cd = self.mod.compute_dir_stats(root, cancel_event=cancel)
            self.assertEqual((cb, cf, cd), (0, 0, 0))

    def test_properties_5lang_fallback_and_three_tabs_in_ast(self) -> None:
        tbl = self.mod._FALLBACK_STRINGS
        en_keys = set(tbl["en"].keys())
        for lg in LANGS:
            self.assertEqual(set(tbl[lg].keys()), en_keys)
        for key in ("props.tab_details", "props.col_property", "props.col_value", "props.dimensions", "props.mime_type"):
            self.assertIn(key, en_keys)

        src = (EXPLORER_DIR / "properties_dialog.py").read_text(encoding="utf-8")
        tree = ast.parse(src)
        cls_nodes = [n for n in ast.walk(tree) if isinstance(n, ast.ClassDef) and n.name == "Aero7PropertiesDialog"]
        self.assertEqual(len(cls_nodes), 1)
        init_fn = next(n for n in cls_nodes[0].body if isinstance(n, ast.FunctionDef) and n.name == "__init__")
        self.assertEqual([a.arg for a in init_fn.args.args], ["self", "parent", "entry", "i18n", "on_changed"])
        self.assertIn("_build_general_tab", src)
        self.assertIn("_build_permissions_tab", src)
        self.assertIn("_build_details_tab", src)
        self.assertIn("Aero7PropertySheetDialog", src)


# ---------------------------------------------------------------------------
# 3. Progress Dialog State Machine, Conflict Engine & Archive Worker Tests
# ---------------------------------------------------------------------------

class TestProgressDialogAndArchiveWorkers(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        _ensure_explorer_importable()
        cls.arch = _load_module("archive_helper", EXPLORER_DIR / "archive_helper.py")
        cls.prog = _load_module("aero7_m12_progress", EXPLORER_DIR / "progress_dialog.py")

    def test_formatters_and_visual_bar_states(self) -> None:
        i18n = _StubI18n(
            "en",
            {
                "op.calculating": "Calculating...",
                "op.eta_less_sec": "About 1 second",
                "op.eta_secs": "About {s} seconds",
                "op.eta_mins": "About {m} min {s} sec",
                "op.eta_hours": "About {h} hr {m} min",
            },
        )
        self.assertEqual(self.prog.format_size(512), "512 B")
        self.assertEqual(self.prog.format_size(2048), "2.0 KB")
        self.assertEqual(self.prog.format_rate(0), "0 B/s")
        self.assertEqual(self.prog.format_rate(1024 * 1024 * 12), "12.0 MB/s")
        self.assertEqual(self.prog.format_mtime(0), "—")
        self.assertEqual(self.prog.format_eta(None, i18n.t), "Calculating...")
        self.assertEqual(self.prog.format_eta(0.4, i18n.t), "About 1 second")
        self.assertEqual(self.prog.format_eta(42.0, i18n.t), "About 42 seconds")
        self.assertEqual(self.prog.format_eta(125.0, i18n.t), "About 2 min 5 sec")
        self.assertEqual(self.prog.format_eta(7320.0, i18n.t), "About 2 hr 2 min")

        Snap = self.prog.ProgressSnapshot
        self.assertEqual(self.prog.progress_bar_state(Snap(phase="scanning")), "scanning")
        self.assertEqual(self.prog.progress_bar_state(Snap(phase="running")), "running")
        self.assertEqual(self.prog.progress_bar_state(Snap(phase="paused")), "paused")
        self.assertEqual(self.prog.progress_bar_state(Snap(phase="done")), "done")
        self.assertEqual(self.prog.progress_bar_state(Snap(phase="running", errors=["EACCES"])), "error")

    def test_operation_context_rate_eta_pause_resume_and_cancel(self) -> None:
        i18n = _StubI18n("en")
        ctx = self.prog.OperationContext("copy", i18n.t, src_label="Src", dst_label="Dst")

        snap0, hist0 = ctx.snapshot()
        self.assertEqual(snap0.phase, "scanning")
        self.assertEqual(len(hist0), 48)

        ctx.set_totals(total_items=4, total_bytes=10_000_000)
        ctx.set_current_item("video.mp4", "/src", "/dst")
        time.sleep(0.06)
        ctx.add_bytes(2_500_000)
        ctx.item_done()

        snap1, _ = ctx.snapshot()
        self.assertEqual(snap1.phase, "running")
        self.assertAlmostEqual(snap1.fraction, 0.25, places=3)
        self.assertGreater(snap1.speed_bps, 0.0)
        self.assertIsNotNone(snap1.eta_seconds)
        self.assertGreater(snap1.eta_seconds, 0.0)

        # Pause must zero displayed speed and suspend ETA
        ctx.pause()
        self.assertTrue(ctx.is_paused())
        snap_p, _ = ctx.snapshot()
        self.assertEqual(snap_p.phase, "paused")
        self.assertEqual(snap_p.speed_bps, 0.0)
        self.assertIsNone(snap_p.eta_seconds)

        # Verify cancel unblocks a worker waiting in wait_if_paused()
        unblocked = threading.Event()

        def _waiter() -> None:
            ctx.wait_if_paused()
            unblocked.set()

        th = threading.Thread(target=_waiter, daemon=True)
        th.start()
        time.sleep(0.03)
        self.assertFalse(unblocked.is_set())
        ctx.cancel()
        self.assertTrue(unblocked.wait(timeout=1.5))
        th.join(timeout=1.0)
        self.assertTrue(ctx.is_cancelled())

        res = ctx.mark_finished()
        self.assertTrue(res.cancelled)
        self.assertEqual(res.done_items, 1)
        self.assertEqual(res.done_bytes, 2_500_000)

    def test_conflict_context_countdown_and_apply_all_policy(self) -> None:
        seen_infos: list[Any] = []

        def _resolver(info: Any) -> tuple[str, bool]:
            seen_infos.append(info)
            if len(seen_infos) == 1:
                return ("skip", False)
            return ("replace", True)

        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            src_dir = root / "src"
            dst_dir = root / "dst"
            src_dir.mkdir()
            dst_dir.mkdir()

            for idx in (1, 2, 3):
                (src_dir / f"doc{idx}.png").write_bytes(b"NEW" * idx)
                (dst_dir / f"doc{idx}.png").write_bytes(b"OLD")

            ctx = self.prog.OperationContext("copy", _StubI18n("en").t, conflict_resolver=_resolver)
            src_items = [( (src_dir / f"doc{i}.png").as_uri(), src_dir / f"doc{i}.png" ) for i in (1, 2, 3)]
            self.prog.copy_move_worker(src_items, dst_dir, is_move=False, ctx=ctx)
            res = ctx.mark_finished()

            self.assertFalse(res.cancelled)
            self.assertEqual(res.errors, [])
            # Resolver called for doc1 (skip, apply_all=False) and doc2 (replace, apply_all=True); doc3 auto-replaced!
            self.assertEqual(len(seen_infos), 2)
            self.assertEqual(seen_infos[0].remaining_conflicts, 2)
            self.assertEqual(seen_infos[0].src_path, src_dir / "doc1.png")
            self.assertEqual(seen_infos[0].icon_name, "image-x-generic")
            self.assertEqual(seen_infos[1].remaining_conflicts, 1)

            self.assertEqual((dst_dir / "doc1.png").read_bytes(), b"OLD")
            self.assertEqual((dst_dir / "doc2.png").read_bytes(), b"NEWNEW")
            self.assertEqual((dst_dir / "doc3.png").read_bytes(), b"NEWNEWNEW")

    def test_copy_keep_both_move_and_nested_self_copy_guard(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            src_dir = root / "src"
            dst_dir = root / "dst"
            src_dir.mkdir()
            dst_dir.mkdir()

            (src_dir / "notes.txt").write_text("incoming", encoding="utf-8")
            (dst_dir / "notes.txt").write_text("existing", encoding="utf-8")

            # keep_both creates 'notes (2).txt'
            ctx_kb = self.prog.OperationContext(
                "copy", _StubI18n("en").t, conflict_resolver=lambda _info: ("keep_both", False)
            )
            self.prog.copy_move_worker(
                [((src_dir / "notes.txt").as_uri(), src_dir / "notes.txt")],
                dst_dir,
                is_move=False,
                ctx=ctx_kb,
            )
            self.assertEqual((dst_dir / "notes.txt").read_text(encoding="utf-8"), "existing")
            self.assertEqual((dst_dir / "notes (2).txt").read_text(encoding="utf-8"), "incoming")

            # Move records moved_uris and removes source
            mfile = src_dir / "move_me.txt"
            mfile.write_text("moved-body", encoding="utf-8")
            ctx_mv = self.prog.OperationContext("move", _StubI18n("en").t)
            self.prog.copy_move_worker([(mfile.as_uri(), mfile)], dst_dir, is_move=True, ctx=ctx_mv)
            res_mv = ctx_mv.mark_finished()
            self.assertFalse(mfile.exists())
            self.assertEqual((dst_dir / "move_me.txt").read_text(encoding="utf-8"), "moved-body")
            self.assertEqual(res_mv.moved_uris, [mfile.as_uri()])

            # Nested self-copy must fail safely with error
            parent_d = root / "loop_dir"
            child_d = parent_d / "inner"
            child_d.mkdir(parents=True)
            ctx_nested = self.prog.OperationContext("copy", _StubI18n("en").t)
            self.prog.copy_move_worker([(parent_d.as_uri(), parent_d)], child_d, is_move=False, ctx=ctx_nested)
            res_nested = ctx_nested.mark_finished()
            self.assertTrue(len(res_nested.errors) >= 1)

    def test_archive_helper_zip_tar_progress_conflicts_and_slip_guard(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            src_tree = root / "bundle"
            (src_tree / "empty_sub").mkdir(parents=True)
            (src_tree / "alpha.txt").write_text("alpha-1", encoding="utf-8")
            (src_tree / "beta.txt").write_text("beta-2", encoding="utf-8")

            # 1. Compress files + empty subdir: done_items must reach total_items
            zip_path = root / "bundle.zip"
            ctx_c = self.prog.OperationContext("compress", _StubI18n("en").t)
            self.arch.compress_to_zip_worker([src_tree], zip_path, ctx_c)
            res_c = ctx_c.mark_finished()
            self.assertTrue(zip_path.is_file())
            self.assertEqual(res_c.errors, [])
            self.assertEqual(res_c.done_items, res_c.total_items)

            # 2. Extract ZIP with existing collisions + verify remaining_conflicts & src_path
            out_zip = root / "out_zip"
            (out_zip / "bundle").mkdir(parents=True)
            (out_zip / "bundle" / "alpha.txt").write_text("old-alpha", encoding="utf-8")
            (out_zip / "bundle" / "beta.txt").write_text("old-beta", encoding="utf-8")

            conflicts: list[Any] = []

            def _zip_resolver(info: Any) -> tuple[str, bool]:
                conflicts.append(info)
                return ("keep_both", False)

            ctx_e = self.prog.OperationContext("extract", _StubI18n("en").t, conflict_resolver=_zip_resolver)
            self.arch.extract_archive_worker(zip_path, out_zip, to_subfolder=False, ctx=ctx_e)
            res_e = ctx_e.mark_finished()
            self.assertEqual(res_e.errors, [])
            self.assertEqual(len(conflicts), 2)
            self.assertEqual(conflicts[0].remaining_conflicts, 1)
            self.assertEqual(conflicts[1].remaining_conflicts, 0)
            self.assertIsNotNone(conflicts[0].src_path)
            self.assertEqual((out_zip / "bundle" / "alpha (2).txt").read_text(encoding="utf-8"), "alpha-1")

            # 3. Tar.gz extraction with Zip/Tar Slip traversal blocked
            tar_path = root / "evil.tar.gz"
            with tarfile.open(tar_path, "w:gz") as tf:
                good = root / "good.txt"
                good.write_text("safe", encoding="utf-8")
                tf.add(good, arcname="good.txt")
                ti = tarfile.TarInfo(name="../../escape.txt")
                ti.size = 4
                tf.addfile(ti, fileobj=io.BytesIO(b"evil"))

            out_tar = root / "out_tar"
            ctx_t = self.prog.OperationContext("extract", _StubI18n("en").t)
            self.arch.extract_archive_worker(tar_path, out_tar, to_subfolder=False, ctx=ctx_t)
            res_t = ctx_t.mark_finished()
            self.assertTrue((out_tar / "good.txt").is_file())
            self.assertFalse((root / "escape.txt").exists())
            self.assertTrue(len(res_t.errors) >= 1)

            # 4. Backward compatibility with a legacy 5-argument conflict callback stub
            legacy_calls: list[str] = []

            class _LegacyCtx:
                def set_phase_scanning(self) -> None: pass
                def set_locations(self, **_kw: Any) -> None: pass
                def set_totals(self, **_kw: Any) -> None: pass
                def wait_if_paused(self) -> None: pass
                def is_cancelled(self) -> bool: return False
                def set_current_item(self, **_kw: Any) -> None: pass
                def add_bytes(self, _n: int) -> None: pass
                def item_done(self) -> None: pass
                def record_error(self, _m: str) -> None: pass
                def t(self, k: str, **_kw: Any) -> str: return k

                def resolve_conflict(self, src_name, src_size, src_mtime, dest_path, is_dir=False):
                    legacy_calls.append(src_name)
                    return "skip"

            self.arch.extract_archive_worker(zip_path, out_zip, to_subfolder=False, ctx=_LegacyCtx())
            self.assertEqual(sorted(legacy_calls), ["alpha.txt", "beta.txt"])

    def test_progress_5lang_fallback_parity(self) -> None:
        tbl = self.prog._FALLBACK_STRINGS
        en_keys = set(tbl["en"].keys())
        for lg in LANGS:
            self.assertEqual(set(tbl[lg].keys()), en_keys)
        self.assertIn("复制和替换", tbl["zh-CN"]["conflict.replace_title_copy"])
        self.assertIn("不要复制", tbl["zh-CN"]["conflict.skip_title_copy"])
        self.assertIn("复制，但保留这两个文件", tbl["zh-CN"]["conflict.keep_title_copy"])
        self.assertIn("{n}", tbl["zh-CN"]["conflict.apply_next_n"])


# ---------------------------------------------------------------------------
# 4. M12 Frozen Contract Static & Cross-Track Guardrails
# ---------------------------------------------------------------------------

class TestM12ContractStaticGuardrails(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.tokens = json.loads(TOKENS_PATH.read_text(encoding="utf-8"))
        cls.build_mod = _load_module("aero7_m12_build_mod", BUILD_PY)
        cls.gtk4_css = cls.build_mod.render_template(
            GTK4_TMPL.read_text(encoding="utf-8"), cls.tokens, str(GTK4_TMPL)
        )
        cls.chrome_css = CHROME_CSS.read_text(encoding="utf-8")
        cls.explorer_css = EXPLORER_CSS.read_text(encoding="utf-8")

    def test_track_e3_files_pure_lf_and_zero_third_party_imports(self) -> None:
        e3_files = (
            EXPLORER_DIR / "properties_dialog.py",
            EXPLORER_DIR / "progress_dialog.py",
            EXPLORER_DIR / "archive_helper.py",
            EXPLORER_DIR / "folder_options_dialog.py",
            Path(__file__).resolve(),
            CONTRACT_DOC,
        )
        for path in e3_files:
            self.assertTrue(path.is_file(), f"Missing file: {path}")
            self.assertNotIn(b"\r\n", path.read_bytes(), f"{path.name} must use pure Unix LF")

        stdlib_names = set(getattr(sys, "stdlib_module_names", set()))
        allowed_local = {
            "gi",
            "cairo",
            "aero7_window",
            "aero7_nav_bar",
            "aero7_file_dialog",
            "archive_helper",
            "fs_backend",
            "i18n",
            "progress_dialog",
            "properties_dialog",
            "folder_options_dialog",
            "thumbnailer",
        }
        for py in sorted(EXPLORER_DIR.glob("*.py")):
            tree = ast.parse(py.read_text(encoding="utf-8"))
            for node in ast.walk(tree):
                if isinstance(node, ast.Import):
                    for alias in node.names:
                        top = alias.name.split(".")[0]
                        self.assertTrue(
                            top in stdlib_names or top in allowed_local,
                            f"Unexpected external dependency '{top}' in {py.name}",
                        )
                elif isinstance(node, ast.ImportFrom) and node.module and node.level == 0:
                    top = node.module.split(".")[0]
                    self.assertTrue(
                        top in stdlib_names or top in allowed_local,
                        f"Unexpected external dependency '{top}' in {py.name}",
                    )

    def test_m12_9px_crystal_bezel_and_mutter_sync(self) -> None:
        # ADR-0003: Win7 125% 7px glass bezel (+ 1px outer + 1px inner = 9px) rendered at 100% integer scale
        metrics = self.tokens["metrics"]
        self.assertEqual(metrics["window_bezel_width"], "7px")
        self.assertEqual(metrics["glass_border_outer"], "1px")
        self.assertEqual(metrics["glass_border_inner"], "1px")

        self.assertIn("padding: 0 7px 7px 7px;", self.chrome_css)
        self.assertIn("padding: 0 7px 7px 7px;", self.explorer_css)
        self.assertIn("padding: 0 7px 7px 7px;", self.gtk4_css)

        wg_text = WINDOW_GLASS_JS.read_text(encoding="utf-8")
        self.assertRegex(wg_text, r"BEZEL_BASE\s*=\s*6\b")
        self.assertRegex(wg_text, r"EXTENDED_HEADER_BASE\s*=\s*64\b")

    def test_gtk4_css_strict_compliance_across_suite_and_e3_dialogs(self) -> None:
        # Collect all GTK4 CSS sources including E3 embedded dialog stylesheets
        _ensure_explorer_importable()
        props_mod = _load_module("aero7_m12_props_css", EXPLORER_DIR / "properties_dialog.py")
        fopt_mod = _load_module("aero7_m12_fopt_css", EXPLORER_DIR / "folder_options_dialog.py")
        prog_mod = _load_module("aero7_m12_prog_css", EXPLORER_DIR / "progress_dialog.py")

        css_bundles = (
            ("aero7_chrome.css", self.chrome_css),
            ("explorer.css", self.explorer_css),
            ("gtk-4.0/gtk.css", self.gtk4_css),
            ("properties_dialog._PROPS_EXTRA_CSS", props_mod._PROPS_EXTRA_CSS),
            ("folder_options_dialog._FOPT_EXTRA_CSS", fopt_mod._FOPT_EXTRA_CSS),
            ("progress_dialog._PROGRESS_EXTRA_CSS", prog_mod._PROGRESS_EXTRA_CSS),
        )
        forbidden_gtk4 = (
            (r"(?<![a-zA-Z0-9_-])backdrop-filter\s*:", "backdrop-filter is unsupported in GTK4 CSS"),
            (r"(?<![a-zA-Z0-9_-])position\s*:", "position is unsupported in GTK4 CSS"),
            (r"(?<![a-zA-Z0-9_-])z-index\s*:", "z-index is unsupported in GTK4 CSS"),
            (r"(?<![a-zA-Z0-9_-])display\s*:", "display is unsupported in GTK4 CSS"),
            (r"(?<![a-zA-Z0-9_-])flex-direction\s*:", "flex-direction is unsupported in GTK4 CSS"),
            (r"(?<![a-zA-Z0-9_-])grid-template", "grid-template is unsupported in GTK4 CSS"),
            (r"(?<![a-zA-Z0-9_-])gap\s*:", "gap is unsupported in GTK4 CSS (use border-spacing / margin)"),
            (r"(?<![a-zA-Z0-9_-])cursor\s*:", "cursor is unsupported in GTK4 CSS"),
            (r"(?<![a-zA-Z0-9_-])background-gradient-direction\s*:", "St CSS gradient syntax invalid in GTK4"),
        )
        for label, css in css_bundles:
            self.assertNotIn("{{", css, f"Unresolved template token in {label}")
            self.assertNotIn("}}", css, f"Unresolved template token in {label}")
            stripped = re.sub(r"/\*.*?\*/", "", css, flags=re.DOTALL)
            self.assertEqual(
                stripped.count("{"),
                stripped.count("}"),
                f"Unbalanced CSS braces in {label}",
            )
            for pattern, reason in forbidden_gtk4:
                self.assertIsNone(
                    re.search(pattern, stripped, flags=re.IGNORECASE),
                    f"{label} violates GTK4 CSS grammar: {reason}",
                )

    def test_win32_propsheet_and_progress_css_primitives_present(self) -> None:
        # Shared Win32 Property Sheet primitives in aero7_chrome.css
        for sel in (
            ".aero7-win7-propsheet",
            "notebook.aero7-tabs",
            "frame.cp-win7-groupbox",
            ".cp-win7-sunken-list",
            ".aero7-dialog-footer",
        ):
            self.assertIn(sel, self.chrome_css)
        self.assertIn("#f0f0f0", self.chrome_css.lower())

        # Progress & Conflict dialog selectors in explorer.css
        for sel in (
            ".aero7-op-banner",
            "progressbar.aero7-op-progress",
            "progressbar.aero7-op-progress.paused",
            "progressbar.aero7-op-progress.error",
            "button.aero7-cmdlink-btn",
            ".aero7-props-wrap",
        ):
            self.assertIn(sel, self.explorer_css)

    def test_cross_track_e1_shared_chrome_smooth_contract(self) -> None:
        """
        Smooth cross-track check for Track E1 symbols:
        verifies frozen contract methods automatically once Track E1 merges.
        """
        win_tree = ast.parse(AERO7_WINDOW_PY.read_text(encoding="utf-8"))
        classes = {n.name: n for n in win_tree.body if isinstance(n, ast.ClassDef)}
        self.assertIn("Aero7AppWindow", classes)
        self.assertIn("Aero7DialogWindow", classes)

        if "Win32MenuPopover" in classes:
            methods = {m.name for m in classes["Win32MenuPopover"].body if isinstance(m, ast.FunctionDef)}
            for req in ("add_item", "add_submenu", "add_separator", "popup_at"):
                self.assertIn(req, methods, f"Track E1 Win32MenuPopover missing {req}()")

        if "Aero7PropertySheetDialog" in classes:
            methods = {m.name for m in classes["Aero7PropertySheetDialog"].body if isinstance(m, ast.FunctionDef)}
            for req in ("add_tab", "make_groupbox", "set_dirty", "on_apply_changes"):
                self.assertIn(req, methods, f"Track E1 Aero7PropertySheetDialog missing {req}()")

        nav_tree = ast.parse(AERO7_NAV_BAR_PY.read_text(encoding="utf-8"))
        nav_cls = next(n for n in nav_tree.body if isinstance(n, ast.ClassDef) and n.name == "Win7NavBar")
        nav_methods = {m.name: m for m in nav_cls.body if isinstance(m, ast.FunctionDef)}
        if "set_backdrop" in nav_methods:
            self.assertGreaterEqual(len(nav_methods["set_backdrop"].args.args), 2)

        if ".aero7-win32-menu" in self.chrome_css:
            self.assertIn("#f0f0f0", self.chrome_css.lower())
            self.assertIn("#979797", self.chrome_css.lower())

    def test_cross_track_e2_explorer_views_and_i18n_smooth_contract(self) -> None:
        """
        Smooth cross-track check for Track E2:
        always validates baseline 6 views + 5-language i18n parity, and enforces
        full 8-view Win7 matrix & M12 §3.2 i18n keys once Track E2 merges.
        """
        exp_src = EXPLORER_PY.read_text(encoding="utf-8")
        exp_tree = ast.parse(exp_src)

        view_modes: list[str] = []
        view_icons: set[str] = set()
        for node in exp_tree.body:
            if isinstance(node, ast.Assign):
                for tgt in node.targets:
                    if isinstance(tgt, ast.Name) and tgt.id == "VIEW_MODES" and isinstance(node.value, (ast.List, ast.Tuple)):
                        for elt in node.value.elts:
                            if isinstance(elt, (ast.Tuple, ast.List)) and elt.elts and isinstance(elt.elts[0], ast.Constant):
                                view_modes.append(str(elt.elts[0].value))
            elif isinstance(node, ast.AnnAssign) and isinstance(node.target, ast.Name):
                if node.target.id == "VIEW_MODES" and isinstance(node.value, (ast.List, ast.Tuple)):
                    for elt in node.value.elts:
                        if isinstance(elt, (ast.Tuple, ast.List)) and elt.elts and isinstance(elt.elts[0], ast.Constant):
                            view_modes.append(str(elt.elts[0].value))
                elif node.target.id == "VIEW_MODE_ICONS" and isinstance(node.value, ast.Dict):
                    for k in node.value.keys:
                        if isinstance(k, ast.Constant) and isinstance(k.value, str):
                            view_icons.add(k.value)

        for baseline in ("extra_large", "large", "medium", "small", "tiles", "details"):
            self.assertIn(baseline, view_modes)

        # Once Track E2 lands 8-mode views, assert all 8 exact Win7 modes & icons
        if len(view_modes) >= 8 or "list" in view_modes or "content" in view_modes:
            expected_8 = {"extra_large", "large", "medium", "small", "list", "details", "tiles", "content"}
            self.assertEqual(set(view_modes), expected_8)
            if view_icons:
                self.assertTrue(expected_8.issubset(view_icons))

        # Check Explorer i18n 5-language parity and M12 §3.2 key groups once landed
        i18n_tree = ast.parse(EXPLORER_I18N_PY.read_text(encoding="utf-8"))
        strings_dict: dict[str, set[str]] = {}
        for node in i18n_tree.body:
            val = node.value if isinstance(node, (ast.Assign, ast.AnnAssign)) else None
            if isinstance(val, ast.Dict):
                top = [k.value for k in val.keys if isinstance(k, ast.Constant) and isinstance(k.value, str)]
                if "en" in top and "zh-CN" in top:
                    for kn, vn in zip(val.keys, val.values):
                        if isinstance(kn, ast.Constant) and isinstance(vn, ast.Dict):
                            strings_dict[str(kn.value)] = {
                                str(ik.value) for ik in vn.keys if isinstance(ik, ast.Constant) and isinstance(ik.value, str)
                            }
                    break
        self.assertIn("en", strings_dict)
        for lg in LANGS:
            self.assertEqual(strings_dict.get(lg), strings_dict["en"], f"Explorer i18n {lg} parity broken")

        en_keys = strings_dict["en"]
        if "fopt.tab_general" in en_keys:
            for k in (
                "fopt.tab_general", "fopt.tab_view", "fopt.browse_group", "fopt.click_group",
                "fopt.single_click", "fopt.double_click", "fopt.nav_group", "fopt.adv_group",
                "fopt.hide_ext", "fopt.always_menu", "fopt.show_status", "fopt.thumb_icon",
                "fopt.restore_defaults",
            ):
                self.assertIn(k, en_keys)
        if "props.tab_details" in en_keys:
            for k in ("props.tab_details", "props.col_property", "props.col_value", "props.dimensions", "props.mime_type"):
                self.assertIn(k, en_keys)

        if re.search(r"^\s*(?:from|import)\s+folder_options_dialog\b", exp_src, flags=re.MULTILINE):
            self.assertIn("Aero7FolderOptionsDialog", exp_src)
            self.assertIn("FolderOptionsState", exp_src)


if __name__ == "__main__":
    unittest.main()
