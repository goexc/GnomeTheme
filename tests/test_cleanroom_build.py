#!/usr/bin/env python3
"""
Clean-room open-source build & copyright hygiene tests.

Runs `src/scripts/build.py` inside a fresh `tempfile.TemporaryDirectory` containing ONLY
`src/` and `tokens/` (no `local-assets/`, no `extracted/`, never touching workspace `dist/`),
verifying template rendering, procedural asset manifest completeness, shared chrome
distribution, Unix LF normalization, and clean-room copyright/dependency boundaries.
"""

from __future__ import annotations

import ast
import importlib.util
import json
import shutil
import struct
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]
SRC_DIR = REPO_ROOT / "src"
TOKENS_FILE = REPO_ROOT / "tokens" / "aero7-tokens.json"
MANIFEST_FILE = SRC_DIR / "assets" / "icon-manifest.json"
BUILD_SCRIPT = SRC_DIR / "scripts" / "build.py"

FORBIDDEN_SRC_EXTENSIONS = {
    ".dll", ".exe", ".msstyles", ".mun", ".cpl",
    ".ico", ".cur", ".ani", ".bmp", ".png", ".jpg", ".jpeg", ".gif", ".webp",
    ".wav", ".mp3", ".ogg", ".ttf", ".otf", ".ttc", ".woff", ".woff2",
    ".zip", ".tar", ".gz", ".7z", ".rar", ".key", ".pem",
}

FORBIDDEN_MAGIC_PREFIXES: tuple[tuple[bytes, str], ...] = (
    (b"MZ", "Windows PE binary (MZ)"),
    (b"\x89PNG\r\n\x1a\n", "PNG binary"),
    (b"RIFF", "RIFF/WAV/ANI binary"),
    (b"\x00\x01\x00\x00\x00", "TrueType font binary"),
    (b"OTTO", "OpenType font binary"),
    (b"PK\x03\x04", "ZIP archive"),
)


def _load_build_module():
    spec = importlib.util.spec_from_file_location("aero7_build_mod", BUILD_SCRIPT)
    assert spec and spec.loader
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


class TestTemplateRenderingUnit(unittest.TestCase):
    """Unit tests for build.py's token template compiler and LF writer."""

    @classmethod
    def setUpClass(cls) -> None:
        cls.build_mod = _load_build_module()

    def test_render_template_replaces_tokens(self) -> None:
        tokens = {"colors": {"accent": "#246BB2"}, "metrics": {"height": "48px"}}
        rendered = self.build_mod.render_template(
            "color: {{colors.accent}}; height: {{metrics.height}};",
            tokens,
            "inline.css.tmpl",
        )
        self.assertEqual(rendered, "color: #246BB2; height: 48px;")

    def test_render_template_rejects_unresolved_token(self) -> None:
        with self.assertRaises(KeyError):
            self.build_mod.render_template("color: {{colors.missing}};", {"colors": {}}, "bad.tmpl")

    def test_render_template_rejects_leftover_markers(self) -> None:
        with self.assertRaises(ValueError):
            self.build_mod.render_template("broken {{not-a-valid-token}} marker", {}, "bad2.tmpl")

    def test_write_lf_strips_crlf(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            target = Path(td) / "sub" / "sample.sh"
            self.build_mod.write_lf(target, "#!/usr/bin/env bash\r\necho hi\r\n")
            raw = target.read_bytes()
            self.assertNotIn(b"\r\n", raw)
            self.assertEqual(raw, b"#!/usr/bin/env bash\necho hi\n")


class TestIsolatedCleanroomBuild(unittest.TestCase):
    """Executes the full open-source build in a temporary sandbox with zero local-assets/."""

    @classmethod
    def setUpClass(cls) -> None:
        cls._tmpdir = tempfile.TemporaryDirectory(prefix="aero7_cleanroom_")
        cls.sandbox = Path(cls._tmpdir.name)
        shutil.copytree(
            SRC_DIR,
            cls.sandbox / "src",
            ignore=shutil.ignore_patterns("__pycache__", "*.pyc"),
        )
        shutil.copytree(REPO_ROOT / "tokens", cls.sandbox / "tokens")
        cls.dist = cls.sandbox / "dist"
        # Run build.py directly inside sandbox (no local-assets/ directory exists at all)
        cls.build_proc = subprocess.run(
            [sys.executable, str(cls.sandbox / "src" / "scripts" / "build.py")],
            cwd=str(cls.sandbox),
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=60,
        )

    @classmethod
    def tearDownClass(cls) -> None:
        cls._tmpdir.cleanup()

    def test_cleanroom_build_succeeds_without_local_assets(self) -> None:
        self.assertEqual(
            self.build_proc.returncode,
            0,
            f"Isolated cleanroom build failed:\nSTDOUT:\n{self.build_proc.stdout}\nSTDERR:\n{self.build_proc.stderr}",
        )
        self.assertTrue(self.dist.is_dir())
        self.assertFalse((self.sandbox / "local-assets").exists())
        # Cleanroom build must not fabricate BYOA-only proprietary font packs
        self.assertFalse((self.dist / "fonts").exists())
        # If open-source procedural sounds are generated, verify valid index.theme & RIFF WAVE headers
        sound_root = self.dist / "sounds" / "Aero7-Sounds"
        if sound_root.is_dir():
            self.assertTrue((sound_root / "index.theme").is_file())
            wavs = list((sound_root / "stereo").glob("*.wav"))
            self.assertGreater(len(wavs), 0)
            self.assertTrue(wavs[0].read_bytes().startswith(b"RIFF"))

    def test_compiled_themes_and_gdm_have_no_leftover_tokens(self) -> None:
        compiled_files = [
            self.dist / "themes" / "Aero7-Glass" / "index.theme",
            self.dist / "themes" / "Aero7-Glass" / "gtk-4.0" / "gtk.css",
            self.dist / "themes" / "Aero7-Glass" / "gtk-3.0" / "gtk.css",
            self.dist / "themes" / "Aero7-Glass" / "gnome-shell" / "gnome-shell.css",
            self.dist / "gdm" / "gdm-overlay.css",
        ]
        for path in compiled_files:
            self.assertTrue(path.is_file(), f"Missing compiled theme output: {path.name}")
            content = path.read_text(encoding="utf-8")
            self.assertGreater(len(content.strip()), 0)
            self.assertNotIn("{{", content, f"Unresolved '{{{{' in {path}")
            self.assertNotIn("}}", content, f"Unresolved '}}}}' in {path}")

    def test_icon_manifest_completeness_in_cleanroom_build(self) -> None:
        manifest = json.loads(MANIFEST_FILE.read_text(encoding="utf-8"))
        icon_root = self.dist / "icons" / "Aero7-Glass"
        index_theme = icon_root / "index.theme"
        self.assertTrue(index_theme.is_file())
        index_text = index_theme.read_text(encoding="utf-8")
        for req_dir in (
            "scalable/places",
            "scalable/devices",
            "scalable/apps",
            "scalable/mimetypes",
            "scalable/status",
            "scalable/actions",
            "symbolic/actions",
        ):
            self.assertIn(req_dir, index_text)

        missing_svgs: list[str] = []
        for cat, mapping in manifest["aliases"].items():
            cat_dir = icon_root / "scalable" / cat
            for canonical, aliases in mapping.items():
                for name in [canonical, *aliases]:
                    svg = cat_dir / f"{name}.svg"
                    if not svg.is_file():
                        missing_svgs.append(f"{cat}/{name}.svg")
                    else:
                        head = svg.read_text(encoding="utf-8")[:120]
                        if "<svg" not in head:
                            missing_svgs.append(f"{cat}/{name}.svg (invalid SVG)")

        self.assertEqual(
            missing_svgs,
            [],
            f"Missing or invalid manifest icons in cleanroom dist: {missing_svgs[:15]}",
        )

    def test_procedural_extension_assets_wallpapers_and_xcursors(self) -> None:
        ext_assets = self.dist / "extension" / "aero7-glass@aero7-theme" / "assets"
        for fname in (
            "start-orb-normal.svg",
            "start-orb-hover.svg",
            "start-orb-active.svg",
            "flip3d-icon.svg",
        ):
            p = ext_assets / fname
            self.assertTrue(p.is_file(), f"Missing extension asset {fname}")
            self.assertIn("<svg", p.read_text(encoding="utf-8"))

        # Wallpapers + 7 frozen theme wallpaper suites + 438x63 open-source transparent logon brand watermark
        for wp in ("aero7-desktop.svg", "aero7-logon.svg"):
            p = self.dist / "wallpapers" / wp
            self.assertTrue(p.is_file(), f"Missing wallpaper {wp}")
            txt = p.read_text(encoding="utf-8")
            self.assertIn("2560", txt)
            self.assertIn("1440", txt)

        frozen_themes = ("windows7", "architecture", "characters", "landscapes", "nature", "scenes", "china")
        for theme_id in frozen_themes:
            tdir = self.dist / "wallpapers" / "themes" / theme_id
            self.assertTrue(tdir.is_dir(), f"Missing theme wallpaper directory: wallpapers/themes/{theme_id}")
            svgs = sorted(tdir.glob("*.svg"))
            self.assertGreaterEqual(
                len(svgs),
                2,
                f"Expected at least 2 procedural wallpapers in wallpapers/themes/{theme_id}/, found {len(svgs)}",
            )
            for svg in svgs:
                raw = svg.read_bytes()
                self.assertNotIn(b"\r\n", raw, f"CRLF detected in {svg.name}")
                txt = raw.decode("utf-8")
                self.assertIn("<svg", txt)
                self.assertIn("2560", txt)
                self.assertIn("1440", txt)

        brand_png = self.dist / "wallpapers" / "aero7-logon-brand.png"
        self.assertTrue(brand_png.is_file(), "Missing open-source lockscreen brand watermark aero7-logon-brand.png")
        brand_raw = brand_png.read_bytes()
        self.assertTrue(brand_raw.startswith(b"\x89PNG\r\n\x1a\n"), "Invalid PNG magic in aero7-logon-brand.png")
        bw, bh = struct.unpack_from(">II", brand_raw, 16)
        self.assertEqual((bw, bh), (438, 63), f"Expected 438x63 logon brand PNG, got {bw}x{bh}")
        wac_mod = _load_py_module("aero7_wac_brand_check", SRC_DIR / "tools" / "win_asset_converter.py")
        dec_brand = wac_mod.decode_png_to_rgba(brand_raw)
        self.assertIsNotNone(dec_brand)
        assert dec_brand is not None
        _, _, brand_rows = dec_brand
        alphas = [row[x * 4 + 3] for row in brand_rows for x in range(bw)]
        self.assertEqual(min(alphas), 0, "aero7-logon-brand.png must have transparent background (alpha=0)")
        self.assertGreaterEqual(max(alphas), 220, "aero7-logon-brand.png must contain visible white/emblem pixels")

        # 7 frozen Aero7-Sounds* sound themes (valid LF index.theme + RIFF WAVE + distinct timbres)
        frozen_schemes = (
            "Aero7-Sounds",
            "Aero7-Sounds-Cityscape",
            "Aero7-Sounds-Characters",
            "Aero7-Sounds-Landscape",
            "Aero7-Sounds-Garden",
            "Aero7-Sounds-Afternoon",
            "Aero7-Sounds-Calligraphy",
        )
        bell_payloads: dict[str, bytes] = {}
        for scheme in frozen_schemes:
            sdir = self.dist / "sounds" / scheme
            idx = sdir / "index.theme"
            self.assertTrue(idx.is_file(), f"Missing sound theme index: sounds/{scheme}/index.theme")
            idx_raw = idx.read_bytes()
            self.assertNotIn(b"\r\n", idx_raw, f"CRLF detected in sounds/{scheme}/index.theme")
            idx_txt = idx_raw.decode("utf-8")
            self.assertIn("[Sound Theme]", idx_txt)
            self.assertIn(f"Name={scheme}", idx_txt)
            self.assertIn("Directories=stereo", idx_txt)
            self.assertIn("OutputProfile=stereo", idx_txt)
            if scheme != "Aero7-Sounds":
                self.assertIn("Inherits=Aero7-Sounds,freedesktop", idx_txt)
            wavs = sorted((sdir / "stereo").glob("*.wav"))
            expected_min = 29 if scheme == "Aero7-Sounds" else 15
            self.assertGreaterEqual(len(wavs), expected_min, f"Too few WAV files in sounds/{scheme}/stereo/")
            for wf in wavs:
                head = wf.read_bytes()[:12]
                self.assertTrue(head[:4] == b"RIFF" and head[8:12] == b"WAVE", f"Invalid WAV header in {scheme}/{wf.name}")
            bell_path = sdir / "stereo" / "bell.wav"
            self.assertTrue(bell_path.is_file(), f"Missing bell.wav in {scheme}")
            bell_payloads[scheme] = bell_path.read_bytes()
        self.assertEqual(
            len(set(bell_payloads.values())),
            len(frozen_schemes),
            "All 7 open-source sound schemes must synthesize distinct audio timbres",
        )

        # Binary XCursor validation: full 15/15 manifest cursor groups + all aliases
        manifest = json.loads(MANIFEST_FILE.read_text(encoding="utf-8"))
        cursor_aliases: dict[str, list[str]] = manifest["cursor_aliases"]
        self.assertEqual(len(cursor_aliases), 15, f"Expected 15 cursor groups in manifest, got {len(cursor_aliases)}")

        cur_root = self.dist / "cursors" / "Aero7-Cursors"
        cur_dir = cur_root / "cursors"
        cur_index = cur_root / "index.theme"
        self.assertTrue(cur_index.is_file())
        self.assertNotIn(b"\r\n", cur_index.read_bytes(), "cursors/Aero7-Cursors/index.theme contains CRLF")

        animated_cursors = {"watch", "left_ptr_watch"}
        expected_hotspots = {
            "left_ptr": (2, 2),
            "nwse-resize": (16, 16),
            "nesw-resize": (16, 16),
            "help": (2, 2),
            "up_arrow": (16, 4),
            "pencil": (4, 4),
        }

        missing_cursors: list[str] = []
        for canonical, aliases in cursor_aliases.items():
            cpath = cur_dir / canonical
            if not cpath.is_file():
                missing_cursors.append(canonical)
                continue
            raw = cpath.read_bytes()
            magic, hdr_sz, version, ntoc = struct.unpack_from("<4sIII", raw, 0)
            self.assertEqual(magic, b"Xcur", f"Invalid XCursor magic in {canonical}")
            self.assertEqual(hdr_sz, 16)
            self.assertEqual(version, 0x00010000)
            expected_frames = (36, 48) if canonical in animated_cursors else (3, 4)
            self.assertIn(ntoc, expected_frames, f"Unexpected multi-size frame count in {canonical}")

            # Validate first image chunk header, hotspot bounds, and non-blank alpha payload
            toc_type, _toc_sub, chunk_off = struct.unpack_from("<III", raw, hdr_sz)
            self.assertEqual(toc_type, 0xFFFD0002, f"Unexpected TOC type in {canonical}")
            ch_sz, ch_type, _nom, _ver, w, h, xhot, yhot, _delay = struct.unpack_from("<IIIIIIIII", raw, chunk_off)
            self.assertEqual(ch_sz, 36)
            self.assertEqual(ch_type, 0xFFFD0002)
            self.assertEqual((w, h), (32, 32), f"Unexpected dimensions in {canonical}")
            self.assertTrue(0 <= xhot < w and 0 <= yhot < h, f"Out-of-bounds hotspot {(xhot, yhot)} in {canonical}")
            if canonical in expected_hotspots:
                ex, ey = expected_hotspots[canonical]
                self.assertTrue(
                    abs(xhot - ex) <= 3 and abs(yhot - ey) <= 3,
                    f"Unexpected hotspot {(xhot, yhot)} for {canonical} (expected near {(ex, ey)})",
                )
            pixels = struct.unpack_from(f"<{w * h}I", raw, chunk_off + ch_sz)
            non_empty = sum(1 for px in pixels if (px >> 24) & 0xFF > 0)
            self.assertGreater(non_empty, 20, f"Procedural cursor `{canonical}` appears blank ({non_empty} visible px)")

            for alias in aliases:
                apath = cur_dir / alias
                if not apath.is_file():
                    missing_cursors.append(f"{canonical}->{alias}")
                else:
                    self.assertEqual(apath.read_bytes(), raw, f"Cursor alias `{alias}` bytes differ from `{canonical}`")

        self.assertEqual(missing_cursors, [], f"Missing procedural XCursor groups/aliases: {missing_cursors}")

    def test_shared_chrome_and_all_nine_apps_bundled(self) -> None:
        for fname in ("aero7_nav_bar.py", "aero7_window.py", "aero7_pixbuf.py", "aero7_tokens.css", "aero7_chrome.css"):
            self.assertTrue((self.dist / "apps" / "common" / fname).is_file(), f"Missing canonical shared chrome in dist/apps/common/{fname}")
        # Wave 12 Phase 2: zero 3x redundant copying of shared chrome into explorer/ and taskmgr/
        self.assertFalse((self.dist / "explorer" / "aero7_window.py").exists(), "Redundant dist/explorer/aero7_window.py should not exist")
        self.assertFalse((self.dist / "taskmgr" / "aero7_window.py").exists(), "Redundant dist/taskmgr/aero7_window.py should not exist")

        expected_entries = [
            "explorer/aero7_explorer.py",
            "taskmgr/aero7_taskmgr.py",
            "apps/controlpanel/aero7_control_panel.py",
            "apps/photoviewer/aero7_photoviewer.py",
            "apps/calc/aero7_calc.py",
            "apps/notepad/aero7_notepad.py",
            "apps/run/aero7_run.py",
            "apps/snipping/aero7_snipping.py",
            "apps/gadgets/aero7_gadgets.py",
            "install.sh",
            "uninstall.sh",
        ]
        for rel in expected_entries:
            self.assertTrue((self.dist / rel).is_file(), f"Missing cleanroom dist artifact: {rel}")

        # Parallel Track C-1 (M7.3): strictly assert shutdown bundle once src/apps/shutdown exists
        if (SRC_DIR / "apps" / "shutdown").is_dir():
            for rel in (
                "apps/shutdown/aero7_shutdown.py",
                "apps/shutdown/org.aero7.Shutdown.desktop.tmpl",
            ):
                self.assertTrue((self.dist / rel).is_file(), f"Missing cleanroom dist artifact: {rel}")

        # Clean-room build must never fabricate proprietary BYOA shutdown banner PNG
        self.assertFalse(
            (self.dist / "apps" / "shutdown" / "assets" / "shutdown-banner.png").exists(),
            "Cleanroom build must not include BYOA shutdown-banner.png",
        )

    def test_charter_text_artifacts_are_unix_lf_clean(self) -> None:
        # Charter §3.5: ALL text artifacts in dist/ (scripts, CSS, JSON, XML, Python, JS, SVG, templates, .theme) must be Unix LF
        checked = 0
        crlf_hits: list[str] = []
        lf_exts = {".sh", ".css", ".json", ".xml", ".py", ".js", ".tmpl", ".desktop", ".svg", ".theme", ".txt"}
        for p in sorted(self.dist.rglob("*")):
            if not p.is_file():
                continue
            rel = p.relative_to(self.dist).as_posix()
            if p.suffix.lower() in lf_exts:
                checked += 1
                if b"\r\n" in p.read_bytes():
                    crlf_hits.append(rel)
        self.assertGreater(checked, 100)
        self.assertEqual(crlf_hits, [], f"Found CRLF line endings in dist/: {crlf_hits}")


class TestCleanroomHygieneAndZeroPipDeps(unittest.TestCase):
    """Ensures no copyrighted Windows binaries, secrets, or unauthorized pip deps enter src/."""

    def test_no_copyrighted_or_binary_files_in_src_or_tokens(self) -> None:
        bad_ext: list[str] = []
        bad_magic: list[str] = []
        for root in (SRC_DIR, REPO_ROOT / "tokens"):
            for p in sorted(root.rglob("*")):
                if not p.is_file() or "__pycache__" in p.parts:
                    continue
                rel = p.relative_to(REPO_ROOT).as_posix()
                if p.suffix.lower() in FORBIDDEN_SRC_EXTENSIONS:
                    bad_ext.append(rel)
                head = p.read_bytes()[:16]
                for magic, label in FORBIDDEN_MAGIC_PREFIXES:
                    if head.startswith(magic):
                        bad_magic.append(f"{rel} ({label})")

        self.assertEqual(bad_ext, [], f"Forbidden asset/binary extensions in src/ or tokens/: {bad_ext}")
        self.assertEqual(bad_magic, [], f"Forbidden binary file headers in src/ or tokens/: {bad_magic}")

    def test_gitignore_protects_byoa_and_credentials(self) -> None:
        gitignore = (REPO_ROOT / ".gitignore").read_text(encoding="utf-8")
        lines = {ln.strip() for ln in gitignore.splitlines() if ln.strip() and not ln.strip().startswith("#")}
        for required in ("dist/", "local-assets/", "extracted/", "*.zip", "AGENTS.md", "deploy.local.*"):
            self.assertIn(required, lines, f".gitignore missing cleanroom/credential protection `{required}`")

    def test_src_python_files_have_no_unapproved_third_party_imports(self) -> None:
        stdlib = set(sys.stdlib_module_names)
        # Dynamically discover all intra-repo module stems & package folders under src/
        internal_modules: set[str] = set()
        for py in SRC_DIR.rglob("*.py"):
            if "__pycache__" in py.parts:
                continue
            internal_modules.add(py.stem)
            internal_modules.add(py.parent.name)
        # System bindings allowed by Charter §3.2 + optional try/except-guarded PIL fast path
        allowed_extra = internal_modules | {"gi", "cairo", "PIL"}
        unauthorized: list[str] = []
        for py in sorted(SRC_DIR.rglob("*.py")):
            if "__pycache__" in py.parts:
                continue
            tree = ast.parse(py.read_text(encoding="utf-8"), filename=str(py))
            rel = py.relative_to(REPO_ROOT).as_posix()
            for node in ast.walk(tree):
                if isinstance(node, ast.Import):
                    for alias in node.names:
                        top = alias.name.split(".")[0]
                        if top not in stdlib and top not in allowed_extra:
                            unauthorized.append(f"{rel}: import {alias.name}")
                elif isinstance(node, ast.ImportFrom):
                    if node.level == 0 and node.module:
                        top = node.module.split(".")[0]
                        if top not in stdlib and top not in allowed_extra:
                            unauthorized.append(f"{rel}: from {node.module} import ...")

        self.assertEqual(
            unauthorized,
            [],
            "Unauthorized third-party Python imports in src/ (Charter §3.2):\n  " + "\n  ".join(unauthorized),
        )


def _find_bash_executable() -> str | None:
    """Locate bash across Linux/macOS PATH or Git-for-Windows installations."""
    found = shutil.which("bash")
    if found:
        return found
    git_bin = shutil.which("git")
    candidates: list[Path] = []
    if git_bin:
        git_root = Path(git_bin).resolve().parents[1]
        candidates.extend([git_root / "bin" / "bash.exe", git_root / "usr" / "bin" / "bash.exe"])
    candidates.extend([
        Path("C:/Program Files/Git/bin/bash.exe"),
        Path("C:/Program Files/Git/usr/bin/bash.exe"),
        Path("D:/Program Files/Git/bin/bash.exe"),
        Path("D:/Program Files/Git/usr/bin/bash.exe"),
    ])
    for cand in candidates:
        if cand.is_file():
            return str(cand)
    return None


def _load_py_module(name: str, path: Path):
    spec = importlib.util.spec_from_file_location(name, path)
    assert spec and spec.loader
    mod = importlib.util.module_from_spec(spec)
    sys.modules[name] = mod
    spec.loader.exec_module(mod)
    return mod


class TestByoaShutdownBannerAndPackagingHygiene(unittest.TestCase):
    """Tests optional BYOA shutdown-banner pipeline (M7.5) and packaging/build_rpm.sh static hygiene."""

    def test_byoa_shutdown_banner_silent_skip_and_override(self) -> None:
        byoa_mod = _load_py_module(
            "aero7_byoa_override_test_mod",
            SRC_DIR / "tools" / "byoa_local_override.py",
        )
        with tempfile.TemporaryDirectory(prefix="aero7_byoa_banner_") as td:
            root = Path(td)
            tmp_local = root / "local-assets"
            tmp_dist = root / "dist"
            tmp_local.mkdir()
            (tmp_dist / "apps" / "shutdown").mkdir(parents=True)

            # Case 1: Pure open-source / no local-assets/ui/branding/ -> silently skipped
            byoa_mod.apply_local_overrides(local_assets=tmp_local, dist=tmp_dist)
            dst_banner = tmp_dist / "apps" / "shutdown" / "assets" / "shutdown-banner.png"
            self.assertFalse(
                dst_banner.exists(),
                "byoa_local_override must silently skip shutdown-banner.png when local-assets/ui/branding/ is absent",
            )

            # Case 2: Local BYOA branding banner exists -> copied losslessly into dist/apps/shutdown/assets/
            src_banner = tmp_local / "ui" / "branding" / "shutdown-banner.png"
            src_banner.parent.mkdir(parents=True, exist_ok=True)
            sample_png = b"\x89PNG\r\n\x1a\n" + b"AERO7-TEST-BANNER-PAYLOAD"
            src_banner.write_bytes(sample_png)

            byoa_mod.apply_local_overrides(local_assets=tmp_local, dist=tmp_dist)
            self.assertTrue(dst_banner.is_file(), "Expected BYOA shutdown-banner.png to be copied to dist/apps/shutdown/assets/")
            self.assertEqual(dst_banner.read_bytes(), sample_png)

    def test_win_asset_converter_branding_ids_and_unmatte(self) -> None:
        conv_mod = _load_py_module(
            "aero7_win_converter_test_mod",
            SRC_DIR / "tools" / "win_asset_converter.py",
        )
        # Highest-resolution Win7 Ultimate light-bg basebrd.dll banner (#2121 = 687x108) must be prioritized
        self.assertEqual(conv_mod.WINDOWS_BRANDING_BANNER_IDS[0], 2121)
        self.assertIn(121, conv_mod.WINDOWS_BRANDING_BANNER_IDS)

        # Synthetic 5x5 RGBA test:
        # - Exterior border: pure white (255,255,255,255) -> transparent (0,0,0,0)
        # - (1,1) black text -> opaque black (0,0,0,255)
        # - (1,2) grey AA pixel (128,128,128,255) -> semi-transparent black (0,0,0,127)
        # - 3x3 colored ring around (3,2) containing a white highlight at (3,2) -> ring & inner white stay opaque!
        w, h = 6, 5
        grid = [[(255, 255, 255, 255) for _ in range(w)] for _ in range(h)]
        grid[1][1] = (0, 0, 0, 255)
        grid[2][1] = (128, 128, 128, 255)
        blue = (30, 120, 220, 255)
        for ry in (1, 2, 3):
            for rx in (2, 3, 4):
                if (rx, ry) != (3, 2):
                    grid[ry][rx] = blue
        # (3, 2) stays white inside the chromatic blue ring (simulates glossy flag specular highlight)
        rows = [b"".join(bytes(px) for px in row) for row in grid]
        out = conv_mod.unmatte_white_background_rgba(w, h, rows)

        def px_at(x: int, y: int) -> tuple[int, int, int, int]:
            return tuple(out[y][x * 4 : x * 4 + 4])  # type: ignore[return-value]

        self.assertEqual(px_at(0, 0), (0, 0, 0, 0), "Exterior white border should become fully transparent")
        self.assertEqual(px_at(1, 1), (0, 0, 0, 255), "Black text pixel should remain opaque black")
        self.assertEqual(px_at(1, 2), (0, 0, 0, 127), "Grey AA pixel should un-matte to semi-transparent black")
        self.assertEqual(px_at(2, 1), blue, "Chromatic flag pixel should remain opaque and unchanged")
        self.assertEqual(px_at(3, 2), (255, 255, 255, 255), "Interior flag specular white must remain opaque")

    def test_no_byoa_flag_ignores_local_assets_and_builds_all_v13_oss_assets(self) -> None:
        """build.py --out <tmp> --no-byoa --no-raster-wallpapers must ignore local-assets/ and produce full v1.3 OSS tree."""
        with tempfile.TemporaryDirectory(prefix="aero7_nobyoa_") as td:
            root = Path(td)
            shutil.copytree(
                SRC_DIR,
                root / "src",
                ignore=shutil.ignore_patterns("__pycache__", "*.pyc"),
            )
            shutil.copytree(REPO_ROOT / "tokens", root / "tokens")

            # Inject synthetic BYOA markers in sandbox local-assets/ that --no-byoa MUST ignore
            fake_brand = root / "local-assets" / "wallpapers" / "aero7-logon-brand.png"
            fake_brand.parent.mkdir(parents=True, exist_ok=True)
            fake_brand.write_bytes(b"\x89PNG\r\n\x1a\nFAKE-BYOA-SHOULD-BE-IGNORED")
            fake_wp = root / "local-assets" / "wallpapers" / "themes" / "china" / "CN-wp1.jpg"
            fake_wp.parent.mkdir(parents=True, exist_ok=True)
            fake_wp.write_bytes(b"\xff\xd8\xff\xe0FAKE-JPEG")
            fake_snd = root / "local-assets" / "sounds" / "Aero7-Sounds-Cityscape" / "stereo" / "bell.wav"
            fake_snd.parent.mkdir(parents=True, exist_ok=True)
            fake_snd.write_bytes(b"RIFF\x24\x00\x00\x00WAVEFAKE")

            out_dir = root / "out_oss"
            proc = subprocess.run(
                [
                    sys.executable,
                    str(root / "src" / "scripts" / "build.py"),
                    "--out",
                    str(out_dir),
                    "--no-byoa",
                    "--no-raster-wallpapers",
                ],
                cwd=str(root),
                capture_output=True,
                text=True,
                encoding="utf-8",
                errors="replace",
                timeout=60,
            )
            self.assertEqual(proc.returncode, 0, f"build.py --no-byoa failed:\n{proc.stdout}\n{proc.stderr}")
            self.assertFalse((out_dir / "wallpapers" / "themes" / "china" / "CN-wp1.jpg").exists())
            self.assertTrue((out_dir / "wallpapers" / "themes" / "china" / "aero7-china-01.svg").is_file())
            self.assertNotEqual(
                (out_dir / "wallpapers" / "aero7-logon-brand.png").read_bytes(),
                fake_brand.read_bytes(),
            )
            self.assertNotEqual(
                (out_dir / "sounds" / "Aero7-Sounds-Cityscape" / "stereo" / "bell.wav").read_bytes(),
                fake_snd.read_bytes(),
            )

    def test_byoa_override_merges_theme_wallpapers_sounds_and_logon_brand(self) -> None:
        """byoa_local_override.py must replace overridden theme wallpaper/sound dirs while preserving OSS fallbacks."""
        byoa_mod = _load_py_module(
            "aero7_byoa_v13_override_test",
            SRC_DIR / "tools" / "byoa_local_override.py",
        )
        with tempfile.TemporaryDirectory(prefix="aero7_byoa_v13_") as td:
            root = Path(td)
            tmp_local = root / "local-assets"
            tmp_dist = root / "dist"

            # Seed open-source procedural fallbacks in dist
            (tmp_dist / "wallpapers" / "themes" / "architecture").mkdir(parents=True)
            (tmp_dist / "wallpapers" / "themes" / "architecture" / "aero7-architecture-01.svg").write_text("<svg/>\n", encoding="utf-8")
            (tmp_dist / "wallpapers" / "themes" / "china").mkdir(parents=True)
            (tmp_dist / "wallpapers" / "themes" / "china" / "aero7-china-01.svg").write_text("<svg/>\n", encoding="utf-8")
            (tmp_dist / "wallpapers" / "aero7-logon-brand.png").write_bytes(b"\x89PNG\r\n\x1a\nOSS-BRAND")
            (tmp_dist / "sounds" / "Aero7-Sounds-Cityscape" / "stereo").mkdir(parents=True)
            (tmp_dist / "sounds" / "Aero7-Sounds-Cityscape" / "stereo" / "old-oss.wav").write_bytes(b"RIFFold")
            (tmp_dist / "sounds" / "Aero7-Sounds-Garden" / "stereo").mkdir(parents=True)
            (tmp_dist / "sounds" / "Aero7-Sounds-Garden" / "stereo" / "bell.wav").write_bytes(b"RIFFgarden")

            # Seed local BYOA overrides (override architecture + logon-brand + Cityscape only; leave china & Garden as OSS)
            (tmp_local / "wallpapers" / "themes" / "architecture").mkdir(parents=True)
            (tmp_local / "wallpapers" / "themes" / "architecture" / "img13.jpg").write_bytes(b"\xff\xd8\xff\xe0ARCH")
            (tmp_local / "wallpapers" / "aero7-logon-brand.png").write_bytes(b"\x89PNG\r\n\x1a\nBYOA-1120")
            (tmp_local / "sounds" / "Aero7-Sounds-Cityscape" / "stereo").mkdir(parents=True)
            (tmp_local / "sounds" / "Aero7-Sounds-Cityscape" / "stereo" / "bell.wav").write_bytes(b"RIFF\x24\x00\x00\x00WAVEcity")
            (tmp_local / "sounds" / "Aero7-Sounds-Cityscape" / "index.theme").write_bytes(
                b"[Sound Theme]\r\nName=Aero7-Sounds-Cityscape\r\nInherits=Aero7-Sounds,freedesktop\r\n"
            )

            byoa_mod.apply_local_overrides(local_assets=tmp_local, dist=tmp_dist)

            # Overridden architecture replaces procedural SVG cleanly; non-overridden china keeps OSS SVG
            self.assertTrue((tmp_dist / "wallpapers" / "themes" / "architecture" / "img13.jpg").is_file())
            self.assertFalse((tmp_dist / "wallpapers" / "themes" / "architecture" / "aero7-architecture-01.svg").exists())
            self.assertTrue((tmp_dist / "wallpapers" / "themes" / "china" / "aero7-china-01.svg").is_file())

            # Logon brand PNG replaced losslessly
            self.assertEqual(
                (tmp_dist / "wallpapers" / "aero7-logon-brand.png").read_bytes(),
                b"\x89PNG\r\n\x1a\nBYOA-1120",
            )

            # Overridden Cityscape replaces stereo WAVs and normalizes index.theme to pure LF; Garden remains intact
            self.assertTrue((tmp_dist / "sounds" / "Aero7-Sounds-Cityscape" / "stereo" / "bell.wav").is_file())
            self.assertFalse((tmp_dist / "sounds" / "Aero7-Sounds-Cityscape" / "stereo" / "old-oss.wav").exists())
            self.assertNotIn(b"\r\n", (tmp_dist / "sounds" / "Aero7-Sounds-Cityscape" / "index.theme").read_bytes())
            self.assertTrue((tmp_dist / "sounds" / "Aero7-Sounds-Garden" / "stereo" / "bell.wav").is_file())

    def test_packaging_build_rpm_sh_is_lf_and_passes_bash_syntax(self) -> None:
        pkg_dir = REPO_ROOT / "packaging"
        build_rpm_sh = pkg_dir / "build_rpm.sh"
        self.assertTrue(build_rpm_sh.is_file(), f"Missing RPM build script: {build_rpm_sh}")

        for rel in ("build_rpm.sh", "aero7-glass-suite.spec", "build_release.py", "README.md"):
            p = pkg_dir / rel
            self.assertTrue(p.is_file(), f"Missing packaging artifact: packaging/{rel}")
            self.assertNotIn(b"\r\n", p.read_bytes(), f"packaging/{rel} must use pure Unix LF line endings")

        text = build_rpm_sh.read_text(encoding="utf-8")
        self.assertTrue(text.startswith("#!/usr/bin/env bash\n"))
        self.assertIn("set -euo pipefail", text)
        self.assertIn("--srpm", text)
        self.assertIn("--rpm", text)
        self.assertIn("build_release.py", text)
        self.assertIn("rpmbuild -bs", text)
        self.assertIn("rpmbuild -ba", text)

        bash_bin = _find_bash_executable()
        if bash_bin is None:
            self.skipTest("bash executable not available in environment for `bash -n` check")
        proc = subprocess.run(
            [bash_bin, "-n", str(build_rpm_sh)],
            cwd=str(REPO_ROOT),
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=15,
        )
        self.assertEqual(
            proc.returncode,
            0,
            f"`bash -n packaging/build_rpm.sh` failed:\nSTDOUT:\n{proc.stdout}\nSTDERR:\n{proc.stderr}",
        )


if __name__ == "__main__":
    unittest.main()
