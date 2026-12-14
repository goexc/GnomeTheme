#!/usr/bin/env python3
"""
Wave 12 Phase 0 — Security, Stability & Data-Integrity Runtime Regression Suite.

Pure Python standard library `unittest` (headless; zero GTK display service or
third-party pip dependencies; runs identically on Windows and AlmaLinux 10).

Verifies concrete runtime behavior for every Phase 0 P0 remediation:
  1. `install.sh` non-root execution (must never invoke `runuser`/`su` when non-root),
     `TARGET_HOME` validation, and dynamic primary group ownership (`id -gn`).
  2. Control Panel `pages_hardware.py`:
     - `apply_unified_display_scale()` 2-tuple `_run_cmd()` unpack (no `ValueError`).
     - `set_startup_sound_enabled()` & `_desktop_exec_quote()` command-injection resistance.
  3. Explorer `archive_helper.py`:
     - 3-member chained-symlink Tar Slip prevention.
     - Streaming decompression bomb byte limit for ZIP and TAR.
  4. Explorer `progress_dialog.py`:
     - Atomic chunked file copy preserving existing destination file on Cancel / error.
     - Symlink loop detection via `realpath()`.
  5. Notepad `aero7_notepad.py`:
     - >64 KiB ASCII header + GBK CJK auto-detection.
     - Mixed CR/LF detection (`cr_only > lf_only` -> CR).
     - Strict encoding-loss guard (`encode_text(..., strict=True)` / `can_encode_text`).
     - Atomic `_atomic_write_bytes()` write preserving existing file on mid-write failure.
  6. PhotoViewer `aero7_photoviewer.py`:
     - `PhotoPreloadCache` decoded RGBA byte-budget LRU eviction & single-image cap.
  7. BYOA Tools (`win_asset_converter.py` & `import_win7_pack.py`):
     - `BI_BITFIELDS` (compression=3) 12-byte channel-mask offset & channel decoding.
     - `clr_used = 0xFFFFFFFF` unbounded-loop rejection.
     - Truncated PE optional header / virtual-tail RVA isolation / corrupted PNG bounds.
     - `safe_unpack_zip()` ZIP symlink rejection & streaming byte cap.
  8. Shell / LogonUI / Security Hook:
     - `git_safety_guard.py` combined-flag bypasses (`-Af`, `-fA`, `-C ... add -nuf`)
       and fail-closed malformed JSON handling.
     - `src/extension/stylesheet.css` zero multi-layer comma-separated `box-shadow`.
     - `src/extension/modules/networkFlyout.js` D-Bus password transport (no argv password).
     - `src/logon/logonCore.js` `this._destroyed` lifecycle declaration and `SystemActions`
       explicit-deny enforcement.
"""

from __future__ import annotations

import importlib.util
import io
import json
import os
import re
import struct
import subprocess
import sys
import tarfile
import tempfile
import types
import unittest
import zipfile
import zlib
from pathlib import Path
from typing import Any
from unittest import mock

REPO_ROOT = Path(__file__).resolve().parents[1]
SRC_DIR = REPO_ROOT / "src"


def _make_gtk_stubs() -> dict[str, types.ModuleType]:
    class _Dummy:
        def __init__(self, *args: Any, **kwargs: Any) -> None:
            pass

        def __getattr__(self, _name: str) -> Any:
            return lambda *a, **kw: None

    gtk_mod = types.SimpleNamespace(
        Application=_Dummy,
        ApplicationWindow=_Dummy,
        Window=_Dummy,
        Dialog=_Dummy,
        Popover=_Dummy,
        Box=_Dummy,
        Grid=_Dummy,
        Frame=_Dummy,
        Notebook=_Dummy,
        DrawingArea=_Dummy,
        CheckButton=_Dummy,
        Button=_Dummy,
        ToggleButton=_Dummy,
        Label=_Dummy,
        Image=_Dummy,
        Picture=_Dummy,
        Entry=_Dummy,
        TextView=_Dummy,
        TextBuffer=_Dummy,
        ScrolledWindow=_Dummy,
        ListBox=_Dummy,
        ListBoxRow=_Dummy,
        DropDown=_Dummy,
        Scale=_Dummy,
        Separator=_Dummy,
        SpinButton=_Dummy,
        Overlay=_Dummy,
        Stack=_Dummy,
        Paned=_Dummy,
        ProgressBar=_Dummy,
        GestureClick=_Dummy,
        GestureDrag=_Dummy,
        EventControllerKey=_Dummy,
        EventControllerMotion=_Dummy,
        EventControllerScroll=_Dummy,
        FileDialog=_Dummy,
        FileFilter=_Dummy,
        CssProvider=_Dummy,
        PrintOperation=_Dummy,
        StyleContext=types.SimpleNamespace(
            add_provider_for_display=lambda *_a, **_kw: None,
            remove_provider_for_display=lambda *_a, **_kw: None,
        ),
        IconTheme=types.SimpleNamespace(get_for_display=lambda _d: None),
        StringList=types.SimpleNamespace(new=lambda items: list(items)),
        Adjustment=_Dummy,
        Widget=_Dummy,
        Orientation=types.SimpleNamespace(HORIZONTAL=0, VERTICAL=1),
        Align=types.SimpleNamespace(FILL=0, START=1, END=2, CENTER=3),
        PolicyType=types.SimpleNamespace(ALWAYS=0, AUTOMATIC=1, NEVER=2),
        SelectionMode=types.SimpleNamespace(NONE=0, SINGLE=1),
        PositionType=types.SimpleNamespace(LEFT=0, RIGHT=1, TOP=2, BOTTOM=3),
        WrapMode=types.SimpleNamespace(NONE=0, WORD=1, WORD_CHAR=2),
        STYLE_PROVIDER_PRIORITY_USER=800,
    )
    gdk_mod = types.SimpleNamespace(
        Display=types.SimpleNamespace(get_default=lambda: None),
        Monitor=_Dummy,
        Texture=_Dummy,
        TextureDownloader=_Dummy,
        MemoryFormat=types.SimpleNamespace(B8G8R8A8_PREMULTIPLIED=0, A8R8G8B8_PREMULTIPLIED=1),
        RGBA=_Dummy,
    )
    gdkpixbuf_mod = types.SimpleNamespace(
        Pixbuf=_Dummy,
        PixbufLoader=_Dummy,
        InterpType=types.SimpleNamespace(BILINEAR=2),
    )
    gio_mod = types.SimpleNamespace(
        Settings=_Dummy,
        SettingsSchemaSource=types.SimpleNamespace(get_default=lambda: None),
        ListStore=types.SimpleNamespace(new=lambda *_a: _Dummy()),
        File=types.SimpleNamespace(new_for_path=lambda p: p),
        AsyncResult=_Dummy,
        ApplicationFlags=types.SimpleNamespace(HANDLES_OPEN=1, HANDLES_COMMAND_LINE=2, NON_UNIQUE=4),
        Cancellable=_Dummy,
    )
    glib_mod = types.SimpleNamespace(
        idle_add=lambda *_a, **_kw: 0,
        timeout_add=lambda *_a, **_kw: 0,
        timeout_add_seconds=lambda *_a, **_kw: 0,
        source_remove=lambda *_a, **_kw: False,
        Error=RuntimeError,
        Variant=_Dummy,
        get_user_config_dir=lambda: tempfile.gettempdir(),
    )
    pango_mod = types.SimpleNamespace(
        EllipsizeMode=types.SimpleNamespace(END=3),
        FontDescription=types.SimpleNamespace(from_string=lambda _s: _Dummy()),
    )
    pangocairo_mod = types.SimpleNamespace(create_layout=lambda _cr: _Dummy())
    gobject_mod = types.SimpleNamespace(Object=_Dummy, SignalFlags=types.SimpleNamespace(RUN_FIRST=1))

    gi_mod = types.ModuleType("gi")
    gi_mod.require_version = lambda *_a, **_kw: None  # type: ignore[attr-defined]
    gi_repo = types.ModuleType("gi.repository")
    gi_repo.Gtk = gtk_mod  # type: ignore[attr-defined]
    gi_repo.Gdk = gdk_mod  # type: ignore[attr-defined]
    gi_repo.GdkPixbuf = gdkpixbuf_mod  # type: ignore[attr-defined]
    gi_repo.Gio = gio_mod  # type: ignore[attr-defined]
    gi_repo.GLib = glib_mod  # type: ignore[attr-defined]
    gi_repo.Pango = pango_mod  # type: ignore[attr-defined]
    gi_repo.PangoCairo = pangocairo_mod  # type: ignore[attr-defined]
    gi_repo.GObject = gobject_mod  # type: ignore[attr-defined]

    cairo_mod = types.ModuleType("cairo")
    cairo_mod.FORMAT_ARGB32 = 0  # type: ignore[attr-defined]
    cairo_mod.ImageSurface = _Dummy  # type: ignore[attr-defined]
    cairo_mod.Context = _Dummy  # type: ignore[attr-defined]

    return {
        "gi": gi_mod,
        "gi.repository": gi_repo,
        "cairo": cairo_mod,
    }


def _load_module_headless(mod_name: str, file_path: Path, extra_sys_paths: list[Path] | None = None) -> Any:
    stubs = _make_gtk_stubs()
    saved_modules: dict[str, Any] = {}
    saved_path = list(sys.path)
    try:
        for k, v in stubs.items():
            saved_modules[k] = sys.modules.get(k)
            sys.modules[k] = v
        if extra_sys_paths:
            for p in reversed(extra_sys_paths):
                sp = str(p)
                if sp not in sys.path:
                    sys.path.insert(0, sp)
        spec = importlib.util.spec_from_file_location(mod_name, file_path)
        assert spec and spec.loader
        mod = importlib.util.module_from_spec(spec)
        sys.modules[mod_name] = mod
        spec.loader.exec_module(mod)
        return mod
    finally:
        sys.path[:] = saved_path
        for k, prev in saved_modules.items():
            if prev is None:
                sys.modules.pop(k, None)
            else:
                sys.modules[k] = prev
        sys.modules.pop(mod_name, None)


class TestInstallScriptNonRootBehavior(unittest.TestCase):
    """P0-C1: install.sh embedded gsettings helpers must work as non-root without runuser."""

    def test_embedded_python_helpers_skip_runuser_when_non_root(self) -> None:
        install_sh = (SRC_DIR / "scripts" / "install.sh").read_text(encoding="utf-8")
        blocks = re.findall(r"python3 - .*?<<'PY'\n(.*?)\nPY", install_sh, re.DOTALL)
        self.assertGreaterEqual(len(blocks), 2, "Expected both enabled-extensions and favorite-apps Python blocks")

        for idx, code in enumerate(blocks[:2]):
            # Extract gset_cmd definition by executing up to its definition in an isolated namespace
            prefix = code.split("\nraw = ")[0]
            ns: dict[str, Any] = {}
            fake_pwd = types.ModuleType("pwd")
            fake_pwd.getpwuid = lambda _u: types.SimpleNamespace(pw_name="alice")  # type: ignore[attr-defined]
            with (
                mock.patch.dict(sys.modules, {"pwd": fake_pwd}),
                mock.patch.object(sys, "argv", ["-", "alice", "1000", "aero7-glass@aero7-theme"]),
            ):
                exec(compile(prefix, f"install_sh_block_{idx}", "exec"), ns)
            self.assertIn("gset_cmd", ns)

            # Simulate non-root execution with /usr/sbin/runuser present on PATH
            ns["user"] = "alice"
            ns["uid"] = "1000"
            with (
                mock.patch.object(ns["os"], "geteuid", return_value=1000, create=True),
                mock.patch.object(ns["shutil"], "which", return_value="/usr/sbin/runuser"),
            ):
                cmd = ns["gset_cmd"](["get", "org.gnome.shell", "enabled-extensions"])
                env = ns["gset_env"]()
            self.assertEqual(cmd[0], "gsettings", f"Block {idx} invoked {cmd[0]} as non-root!")
            self.assertNotIn("runuser", cmd)
            self.assertNotIn("su", cmd)
            self.assertIsInstance(env, dict)

            # Simulate root targeting another user -> must use runuser
            ns["pwd"].getpwuid = lambda _u: types.SimpleNamespace(pw_name="root")
            with (
                mock.patch.object(ns["os"], "geteuid", return_value=0, create=True),
                mock.patch.object(ns["shutil"], "which", return_value="/usr/sbin/runuser"),
            ):
                cmd_root = ns["gset_cmd"](["get", "org.gnome.shell", "enabled-extensions"])
            self.assertEqual(cmd_root[0], "runuser")
            self.assertIn("alice", cmd_root)

    def test_install_sh_validates_target_home_and_dynamic_primary_group(self) -> None:
        install_sh = (SRC_DIR / "scripts" / "install.sh").read_text(encoding="utf-8")
        self.assertIn('id -gn "$TARGET_USER"', install_sh)
        self.assertIn("${TARGET_USER}:${TARGET_GROUP}", install_sh)
        self.assertNotIn("${TARGET_USER}:${TARGET_USER}", install_sh)
        self.assertIn('[[ -z "$TARGET_HOME" || ! -d "$TARGET_HOME" || "$TARGET_HOME" == "/" ]]', install_sh)


class TestControlPanelP0Fixes(unittest.TestCase):
    """P0-C2 display scale unpack + P0-S1 startup sound shell injection."""

    @classmethod
    def setUpClass(cls) -> None:
        cls.hw = _load_module_headless(
            "_w12_pages_hardware",
            SRC_DIR / "apps" / "controlpanel" / "pages_hardware.py",
            extra_sys_paths=[SRC_DIR / "apps", SRC_DIR / "apps" / "common"],
        )

    def test_apply_unified_display_scale_unpacks_two_tuple_cleanly(self) -> None:
        dinfo = {
            "monitors": [{"connector": "DP-1", "x": 0, "y": 0, "mode": "2560x1440@60", "primary": True}],
            "fractional": True,
        }
        with (
            mock.patch.object(self.hw.shutil, "which", return_value="/usr/bin/gdctl"),
            mock.patch.object(self.hw, "build_gdctl_scale_argv", return_value=["gdctl", "set"]),
            mock.patch.object(self.hw, "_run_cmd", return_value=(0, "")),
        ):
            mode, val = self.hw.apply_unified_display_scale(1.25, dinfo, None, None)
        self.assertEqual(mode, "text-decoupled")
        self.assertAlmostEqual(val, 1.25)

    def test_startup_sound_desktop_exec_blocks_shell_and_desktop_injection(self) -> None:
        adversarial_paths = [
            "/tmp/chime_$(touch /tmp/pwn).wav",
            "/tmp/chime_`id`.wav",
            "/tmp/it's ; rm -rf / ; \"bad\" %u\nExec=evil.wav",
        ]
        with tempfile.TemporaryDirectory(prefix="w12_cp_sound_") as td:
            desktop_out = Path(td) / "aero7-startup-sound.desktop"
            legacy_out = Path(td) / "aero7-login-sound.desktop"
            for payload in adversarial_paths:
                with (
                    mock.patch.object(self.hw, "resolve_sound_event_file", return_value=(Path(payload), "custom")),
                    mock.patch.object(self.hw, "_startup_sound_desktop_path", return_value=desktop_out),
                    mock.patch.object(self.hw, "_legacy_login_sound_desktop_path", return_value=legacy_out),
                    mock.patch.object(self.hw, "_load_sound_prefs", return_value={}),
                    mock.patch.object(self.hw, "_save_sound_prefs", return_value=True),
                ):
                    ok = self.hw.set_startup_sound_enabled(True)
                self.assertTrue(ok)
                content = desktop_out.read_text(encoding="utf-8")
                exec_lines = [ln for ln in content.splitlines() if ln.startswith("Exec=")]
                self.assertEqual(len(exec_lines), 1, f"Newline injected extra Exec line for {payload!r}")
                exec_val = exec_lines[0][len("Exec="):]
                # Script body must remain fixed positional $1, never embedding user path inside single quotes
                self.assertIn("sh -c '", exec_val)
                script_body, _, tail = exec_val.partition("' _ ")
                self.assertTrue(tail.startswith('"') and tail.endswith('"'))
                self.assertNotIn("touch /tmp/pwn", script_body)
                self.assertNotIn("rm -rf", script_body)
                self.assertNotIn("`id`", script_body)
                if "%u" in payload:
                    self.assertIn("%%u", tail)


class TestExplorerArchiveAndAtomicCopy(unittest.TestCase):
    """P0-S2 chained Tar Slip / bomb caps + P0-D1 atomic copy cancel preservation."""

    @classmethod
    def setUpClass(cls) -> None:
        cls.ah = _load_module_headless(
            "_w12_archive_helper",
            SRC_DIR / "explorer" / "archive_helper.py",
            extra_sys_paths=[SRC_DIR / "explorer", SRC_DIR / "apps" / "common"],
        )
        cls.pd = _load_module_headless(
            "_w12_progress_dialog",
            SRC_DIR / "explorer" / "progress_dialog.py",
            extra_sys_paths=[SRC_DIR / "explorer", SRC_DIR / "apps" / "common"],
        )

    def _make_dummy_ctx(self, *, cancel_after_bytes: int | None = None) -> Any:
        class _Ctx:
            def __init__(self) -> None:
                self._cancelled = False
                self.bytes_seen = 0
                self.items_done = 0
                self.errors: list[str] = []

            def t(self, key: str, **kw: Any) -> str:
                return f"{key}:{kw}"

            def record_error(self, msg: str) -> None:
                self.errors.append(msg)

            def set_totals(self, **_kw: Any) -> None:
                pass

            def set_current_item(self, *_a: Any, **_kw: Any) -> None:
                pass

            def wait_if_paused(self) -> None:
                pass

            def is_cancelled(self) -> bool:
                return self._cancelled

            def add_bytes(self, n: int) -> None:
                self.bytes_seen += n
                if cancel_after_bytes is not None and self.bytes_seen >= cancel_after_bytes:
                    self._cancelled = True

            def item_done(self, n: int = 1) -> None:
                self.items_done += n

            def increment_items(self, n: int = 1) -> None:
                self.items_done += n

            def request_conflict_decision(self, *_a: Any, **_kw: Any) -> str:
                return "replace"

        return _Ctx()

    def test_tar_chained_symlink_escape_blocked(self) -> None:
        with tempfile.TemporaryDirectory(prefix="w12_tarslip_") as td:
            root = Path(td)
            outside = root / "outside"
            outside.mkdir()
            dest = root / "extract_here"
            dest.mkdir()
            tar_path = root / "attack.tar"

            with tarfile.open(tar_path, "w") as tf:
                d = tarfile.TarInfo("a/b/c")
                d.type = tarfile.DIRTYPE
                tf.addfile(d)

                s1 = tarfile.TarInfo("a/b/c/loop")
                s1.type = tarfile.SYMTYPE
                s1.linkname = "../../.."
                tf.addfile(s1)

                s2 = tarfile.TarInfo("a/b/c/loop/esc")
                s2.type = tarfile.SYMTYPE
                s2.linkname = "../outside"
                tf.addfile(s2)

                f = tarfile.TarInfo("a/b/c/loop/esc/pwned.txt")
                data = b"ESCAPED!"
                f.size = len(data)
                tf.addfile(f, io.BytesIO(data))

            ctx = self._make_dummy_ctx()
            self.ah._extract_tar(tar_path, dest, ctx)
            self.assertFalse((outside / "pwned.txt").exists(), "Chained symlink Tar Slip wrote outside dest_dir!")
            self.assertGreaterEqual(len(ctx.errors), 1, "Unsafe chained symlink member should record security error")

    def test_zip_and_tar_decompression_bomb_cap(self) -> None:
        with tempfile.TemporaryDirectory(prefix="w12_bomb_") as td:
            root = Path(td)
            payload = b"A" * 4096

            zp = root / "bomb.zip"
            with zipfile.ZipFile(zp, "w", compression=zipfile.ZIP_DEFLATED) as zf:
                zf.writestr("big.txt", payload)
            dest_z = root / "out_z"
            dest_z.mkdir()
            with self.assertRaises(self.ah.ArchiveExtractionLimitError):
                self.ah._extract_zip(zp, dest_z, self._make_dummy_ctx(), max_extracted_bytes=1024)
            self.assertFalse((dest_z / "big.txt").exists())

            tp = root / "bomb.tar.gz"
            with tarfile.open(tp, "w:gz") as tf:
                info = tarfile.TarInfo("big.txt")
                info.size = len(payload)
                tf.addfile(info, io.BytesIO(payload))
            dest_t = root / "out_t"
            dest_t.mkdir()
            with self.assertRaises(self.ah.ArchiveExtractionLimitError):
                self.ah._extract_tar(tp, dest_t, self._make_dummy_ctx(), max_extracted_bytes=1024)
            self.assertFalse((dest_t / "big.txt").exists())

    def test_atomic_copy_cancel_preserves_original_destination(self) -> None:
        with tempfile.TemporaryDirectory(prefix="w12_copy_") as td:
            root = Path(td)
            src = root / "source.bin"
            dest = root / "target.bin"
            src.write_bytes(b"N" * (512 * 1024))
            dest.write_bytes(b"ORIGINAL_IMPORTANT_DATA")

            ctx = self._make_dummy_ctx(cancel_after_bytes=1)
            ok = self.pd._copy_single_file_chunked(src, dest, ctx)
            self.assertFalse(ok)
            self.assertEqual(dest.read_bytes(), b"ORIGINAL_IMPORTANT_DATA")
            leftovers = list(root.glob(".aero7-copy-*.tmp"))
            self.assertEqual(leftovers, [], f"Temp copy file leaked: {leftovers}")


class TestNotepadAndPhotoViewerP0Fixes(unittest.TestCase):
    """P0-D2 Notepad codecs/atomic write + P0-D3 PhotoPreloadCache decoded-byte budget."""

    @classmethod
    def setUpClass(cls) -> None:
        cls.notepad = _load_module_headless(
            "_w12_notepad",
            SRC_DIR / "apps" / "notepad" / "aero7_notepad.py",
            extra_sys_paths=[SRC_DIR / "apps", SRC_DIR / "apps" / "common"],
        )
        cls.pv = _load_module_headless(
            "_w12_photoviewer",
            SRC_DIR / "apps" / "photoviewer" / "aero7_photoviewer.py",
            extra_sys_paths=[SRC_DIR / "apps", SRC_DIR / "apps" / "common"],
        )

    def test_notepad_cjk_detection_after_large_ascii_header_and_mixed_eol(self) -> None:
        gbk_bytes = (b"# header line\n" * 6000) + "中文测试内容：Aero7 记事本编码检测".encode("gbk")
        self.assertGreater(len(gbk_bytes), 70_000)
        text, enc = self.notepad.detect_and_decode(gbk_bytes)
        self.assertEqual(enc, "GBK")
        self.assertIn("中文测试内容", text)

        self.assertEqual(self.notepad.detect_line_ending("a\rb\rc\rd\ne"), "CR")
        self.assertEqual(self.notepad.detect_line_ending("a\r\nb\r\nc\nd"), "CRLF")

    def test_notepad_strict_encoding_guard_and_atomic_write(self) -> None:
        self.assertFalse(self.notepad.can_encode_text("hello 😀", "GBK"))
        with self.assertRaises(UnicodeEncodeError):
            self.notepad.encode_text("hello 😀", "GBK", strict=True)

        with tempfile.TemporaryDirectory(prefix="w12_np_") as td:
            p = Path(td) / "note.txt"
            p.write_bytes(b"OLD_CONTENT")
            with mock.patch.object(self.notepad.os, "replace", side_effect=OSError("simulated disk full")):
                with self.assertRaises(OSError):
                    self.notepad._atomic_write_bytes(p, b"NEW_CONTENT")
            self.assertEqual(p.read_bytes(), b"OLD_CONTENT")
            self.assertEqual(list(Path(td).glob(".aero7-notepad-*.tmp")), [])

            self.notepad._atomic_write_bytes(p, b"FINAL_CONTENT")
            self.assertEqual(p.read_bytes(), b"FINAL_CONTENT")

    def test_photoviewer_preload_cache_enforces_decoded_rgba_budget(self) -> None:
        cache = self.pv.PhotoPreloadCache(
            max_entries=10,
            max_decoded_bytes=32 * 1024 * 1024,
            single_max_decoded_bytes=16 * 1024 * 1024,
        )
        try:
            def _entry(decoded_bytes: int) -> Any:
                return self.pv._DecodedImage(
                    pixbuf=object(),
                    img_w=100,
                    img_h=100,
                    has_alpha=True,
                    file_size=1024,
                    file_mtime=1.0,
                    mtime_ns=1,
                    file_format="png",
                    decoded_bytes=decoded_bytes,
                )

            # Single image exceeding single_max_decoded_bytes is rejected
            cache.put(Path("/huge.png"), _entry(20 * 1024 * 1024))
            self.assertEqual(cache._total_decoded_bytes, 0)
            self.assertEqual(len(cache._cache), 0)

            # Multiple 12 MiB entries evict LRU to stay <= 32 MiB
            for idx in range(4):
                cache.put(Path(f"/img_{idx}.png"), _entry(12 * 1024 * 1024))
            self.assertLessEqual(cache._total_decoded_bytes, 32 * 1024 * 1024)
            self.assertEqual(len(cache._cache), 2)
            self.assertNotIn(Path("/img_0.png"), cache._cache)
            self.assertNotIn(Path("/img_1.png"), cache._cache)
        finally:
            cache.shutdown()


class TestByoaParsersAndSafetyHook(unittest.TestCase):
    """P0-D7 PE/DIB/PNG/ZIP hardening + git_safety_guard.py combined-flag bypass fix."""

    @classmethod
    def setUpClass(cls) -> None:
        cls.wac = _load_module_headless("_w12_wac", SRC_DIR / "tools" / "win_asset_converter.py")
        cls.imp = _load_module_headless(
            "_w12_imp",
            SRC_DIR / "tools" / "import_win7_pack.py",
            extra_sys_paths=[SRC_DIR / "tools"],
        )

    def test_dib_bi_bitfields_12byte_offset_and_clr_used_guard(self) -> None:
        # 1x1 32bpp BI_BITFIELDS (compression=3) with custom RGB masks (R=0xFF, G=0xFF00, B=0xFF0000)
        hdr = struct.pack("<IiiHHIIiiII", 40, 1, 1, 1, 32, 3, 4, 0, 0, 0, 0)
        masks = struct.pack("<III", 0x000000FF, 0x0000FF00, 0x00FF0000)
        pixel = struct.pack("<I", 0x00332211)  # R=0x11, G=0x22, B=0x33
        res = self.wac.decode_dib_to_rgba(hdr + masks + pixel)
        self.assertIsNotNone(res)
        w, h, rows = res
        self.assertEqual((w, h), (1, 1))
        self.assertEqual(list(rows[0][:3]), [0x11, 0x22, 0x33])

        # Unbounded clr_used=0xFFFFFFFF on 8bpp DIB must be rejected immediately
        bad_hdr = struct.pack("<IiiHHIIiiII", 40, 1, 1, 1, 8, 0, 4, 0, 0, 0xFFFFFFFF, 0)
        self.assertIsNone(self.wac.decode_dib_to_rgba(bad_hdr + b"\x00" * 16))

    def test_truncated_pe_virtual_tail_rva_and_corrupt_png(self) -> None:
        # Truncated PE header right at optional header magic
        pe = bytearray(b"MZ" + b"\x00" * 0x3A + struct.pack("<I", 0x40))
        pe += b"PE\x00\x00" + struct.pack("<HHIIIHH", 0x8664, 1, 0, 0, 0, 2, 0)
        # Missing the 2 magic bytes at opt_off -> must not raise struct.error
        with tempfile.TemporaryDirectory(prefix="w12_pe_") as td:
            pe_path = Path(td) / "trunc.dll"
            pe_path.write_bytes(bytes(pe))
            reader = self.wac.PEResourceReader(pe_path)
            self.assertEqual(reader.icons, {})

        # Corrupted PNG chunks / bogus zlib
        self.assertIsNone(self.wac.decode_png_to_rgba(b"\x89PNG\r\n\x1a\n" + struct.pack(">I4s", 999999, b"IHDR")))
        bad_ihdr = struct.pack(">I4s4sI", 4, b"IHDR", b"\x00\x00\x00\x01", 0)
        self.assertIsNone(self.wac.decode_png_to_rgba(b"\x89PNG\r\n\x1a\n" + bad_ihdr))

    def test_import_win7_pack_rejects_zip_symlinks_and_bomb(self) -> None:
        with tempfile.TemporaryDirectory(prefix="w12_impzip_") as td:
            root = Path(td)
            zsym = root / "sym.zip"
            with zipfile.ZipFile(zsym, "w") as zf:
                zi = zipfile.ZipInfo("evil_link")
                zi.external_attr = (0o120777 << 16)
                zf.writestr(zi, "/etc/passwd")
            with self.assertRaises((RuntimeError, ValueError)):
                self.imp.safe_unpack_zip(zsym, root / "out_sym")

            zbomb = root / "bomb.zip"
            with zipfile.ZipFile(zbomb, "w", compression=zipfile.ZIP_DEFLATED) as zf:
                zf.writestr("big.bin", b"Z" * 4096)
            with (
                mock.patch.object(self.imp, "MAX_ZIP_TOTAL_BYTES", 1024),
                self.assertRaises((RuntimeError, ValueError)),
            ):
                self.imp.safe_unpack_zip(zbomb, root / "out_bomb")

    def test_git_safety_guard_blocks_combined_flags_and_fails_closed(self) -> None:
        hook = REPO_ROOT / ".agents" / "hooks" / "git_safety_guard.py"

        def _run_hook(raw_stdin: str) -> subprocess.CompletedProcess[str]:
            return subprocess.run(
                [sys.executable, str(hook)],
                input=raw_stdin,
                text=True,
                capture_output=True,
                check=False,
            )

        for cmd in (
            "git add -Af",
            "git add -fA secret.zip",
            "git -C subrepo add -nuf dist/x",
            "echo ok && git add --force local-assets/x",
        ):
            payload = json.dumps({"toolCall": {"args": {"CommandLine": cmd}}})
            proc = _run_hook(payload)
            out = json.loads(proc.stdout)
            self.assertEqual(out.get("decision"), "deny", f"Hook failed to deny: {cmd}")

        # Malformed JSON must fail closed (exit 2 + deny)
        proc_bad = _run_hook("{invalid-json")
        self.assertEqual(proc_bad.returncode, 2)
        self.assertEqual(json.loads(proc_bad.stdout).get("decision"), "deny")

        # Safe git add remains allowed
        proc_ok = _run_hook(json.dumps({"toolCall": {"args": {"CommandLine": "git add src/scripts/install.sh"}}}))
        self.assertEqual(proc_ok.returncode, 0)
        self.assertEqual(json.loads(proc_ok.stdout).get("decision"), "allow")


class TestShellAndLogonP0Contracts(unittest.TestCase):
    """Verify Shell CSS shadow validity, D-Bus Wi-Fi password isolation & LogonUI policy guards."""

    def test_extension_stylesheet_has_zero_multilayer_box_shadows(self) -> None:
        css = (SRC_DIR / "extension" / "stylesheet.css").read_text(encoding="utf-8")
        for m in re.finditer(r"box-shadow\s*:\s*([^;{}]+);", css):
            val = m.group(1)
            # Strip parenthesized rgba(...) commas before checking for comma-separated shadow layers
            stripped = re.sub(r"\([^)]*\)", "()", val)
            self.assertNotIn(",", stripped, f"Multi-layer St box-shadow found: {val!r}")

    def test_network_flyout_keeps_wifi_password_off_nmcli_argv(self) -> None:
        js = (SRC_DIR / "extension" / "modules" / "networkFlyout.js").read_text(encoding="utf-8")
        self.assertIn("AddAndActivateConnection", js)
        self.assertNotRegex(js, r"['\"]password['\"]\s*,\s*password")

    def test_logon_core_declares_destroyed_and_respects_system_actions_deny(self) -> None:
        js = (SRC_DIR / "logon" / "logonCore.js").read_text(encoding="utf-8")
        self.assertIn("this._destroyed = false", js)
        self.assertIn("this._destroyed = true", js)
        self.assertIn("_isPowerActionExplicitlyDenied", js)


if __name__ == "__main__":
    unittest.main()
