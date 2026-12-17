#!/usr/bin/env python3
"""
Aero7 Glass Suite — 100% Open-Source Clean-Room Release Packager.

Builds Aero7 Glass Suite strictly from open-source sources in an isolated
temporary directory (`src/scripts/build.py --no-local-cursors --out ...`),
performs a comprehensive secondary clean-room verification audit (zero
proprietary Windows binaries/assets, zero credentials, zero CRLF, full 15/15
procedural XCursors, full 29/29 open-source sounds, all 10 native GTK4 apps,
and compiled token themes), and produces:

  - aero7-glass-suite-<version>-almalinux10.tar.gz
  - SHA256SUMS

Zero third-party Python dependencies (Python 3 standard library only).
"""

from __future__ import annotations

import argparse
import gzip
import hashlib
import io
import json
import os
import re
import shutil
import struct
import subprocess
import sys
import tarfile
import tempfile
from dataclasses import dataclass, field
from pathlib import Path

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
if hasattr(sys.stderr, "reconfigure"):
    sys.stderr.reconfigure(encoding="utf-8", errors="replace")

REPO_ROOT = Path(__file__).resolve().parents[1]
BUILD_SCRIPT = REPO_ROOT / "src" / "scripts" / "build.py"
MANIFEST_PATH = REPO_ROOT / "src" / "assets" / "icon-manifest.json"
DEFAULT_OUT_DIR = REPO_ROOT / "build" / "release"
DEFAULT_SOURCE_DATE_EPOCH = 1765670400  # Fixed reproducible Unix timestamp fallback when SOURCE_DATE_EPOCH is unset

VERSION_RE = re.compile(r"^[0-9]+(?:\.[0-9]+){1,2}(?:[-+][A-Za-z0-9._-]+)?$")

# Strictly forbidden extensions inside any clean-room release payload
FORBIDDEN_EXTENSIONS = {
    ".dll", ".exe", ".msstyles", ".mun", ".cpl", ".sys", ".ocx",
    ".ico", ".cur", ".ani", ".bmp", ".jpg", ".jpeg", ".gif", ".webp",
    ".mp3", ".ogg", ".flac", ".wma",
    ".ttf", ".otf", ".ttc", ".woff", ".woff2",
    ".zip", ".tar", ".gz", ".bz2", ".xz", ".7z", ".rar",
    ".key", ".pem", ".p12", ".pfx", ".env",
}

# Binary headers that must never appear in a clean-room release tree
FORBIDDEN_MAGIC_PREFIXES: tuple[tuple[bytes, str], ...] = (
    (b"MZ", "Windows PE binary (MZ)"),
    (b"\x00\x01\x00\x00\x00", "TrueType font binary"),
    (b"OTTO", "OpenType font binary"),
    (b"ttcf", "TrueType font collection"),
    (b"PK\x03\x04", "ZIP archive"),
    (b"BM", "Windows BMP image"),
)

# Forbidden top-level or nested path segments (BYOA / extracted / credentials)
FORBIDDEN_DIR_NAMES = {
    "fonts",
    "local-assets",
    "extracted",
    "win7-ultimate",
    "win7-reference",
    "__pycache__",
    ".git",
}

# Forbidden credential / local-only filenames (case-insensitive)
FORBIDDEN_FILENAMES_LOWER = {
    "agents.md",
    ".env",
    "deploy.local.json",
    "deploy.local.yaml",
    "deploy.local.yml",
    "id_rsa",
    "id_ed25519",
    "thumbs.db",
    ".ds_store",
}

FORBIDDEN_FILENAME_PREFIXES_LOWER = (
    "deploy.local.",
    ".env.",
    "win7-assets-",
)

# Secret / local-machine credential strings forbidden inside any archived text file
FORBIDDEN_TEXT_PATTERNS: tuple[tuple[str, str], ...] = (
    ("BEGIN PRIVATE KEY", "PEM private key material"),
    ("BEGIN RSA PRIVATE KEY", "RSA private key material"),
    ("BEGIN OPENSSH PRIVATE KEY", "OpenSSH private key material"),
    ("BEGIN EC PRIVATE KEY", "EC private key material"),
    ("deploy.local.json", "Local test-host credential config reference"),
    ("SSH_ASKPASS", "SSH password helper leak"),
    ("192.168.10.250", "Private lab VM IP address"),
    ("192.168.10.251", "Private Win7 lab VM IP address"),
)

# Text extensions requiring strict Unix LF (\n) normalization
TEXT_EXTENSIONS = {
    ".sh", ".css", ".qss", ".json", ".xml", ".py", ".js", ".tmpl", ".desktop",
    ".svg", ".theme", ".txt", ".md", ".spec", ".ini", ".cfg", ".conf",
}
TEXT_FILENAMES = {"LICENSE", "SHA256SUMS", "NOTICE"}

EXPECTED_SOUND_COUNT = 29
EXPECTED_CURSOR_GROUPS = 15
EXPECTED_MIN_AVATARS = 8
ANIMATED_CURSORS = {"watch", "left_ptr_watch"}

EXPECTED_THEME_WALLPAPER_IDS: tuple[str, ...] = (
    "windows7",
    "architecture",
    "characters",
    "landscapes",
    "nature",
    "scenes",
    "china",
)
EXPECTED_EXTRA_SOUND_SCHEMES: tuple[str, ...] = (
    "Aero7-Sounds-Cityscape",
    "Aero7-Sounds-Characters",
    "Aero7-Sounds-Landscape",
    "Aero7-Sounds-Garden",
    "Aero7-Sounds-Afternoon",
    "Aero7-Sounds-Calligraphy",
)
ALLOWED_SOUND_SCHEMES: frozenset[str] = frozenset(("Aero7-Sounds", *EXPECTED_EXTRA_SOUND_SCHEMES))

# Frozen M11.0 open-source procedural LogonUI sprite PNG allowlist & expected dimensions (100% / 125% DPI)
ALLOWED_LOGON_SPRITE_PNGS: dict[str, set[tuple[int, int]]] = {
    "avatar-frame-100.png": {(190, 190)},
    "avatar-frame-125.png": {(238, 238)},
    "tile-frame-normal.png": {(100, 100), (80, 80)},
    "tile-frame-hover.png": {(100, 100), (80, 80)},
    "tile-frame-selected.png": {(100, 100), (80, 80)},
    "tile-frame-active.png": {(100, 100), (80, 80)},
    "btn-blue-normal.png": {(44, 35), (35, 28)},
    "btn-blue-hover.png": {(44, 35), (35, 28)},
    "btn-blue-focus.png": {(44, 35), (35, 28)},
    "btn-blue-pressed.png": {(44, 35), (35, 28)},
    "btn-blue-disabled.png": {(44, 35), (35, 28)},
    "btn-glass-normal.png": {(44, 35), (35, 28)},
    "btn-glass-hover.png": {(44, 35), (35, 28)},
    "btn-glass-focus.png": {(44, 35), (35, 28)},
    "btn-glass-hover-focus.png": {(44, 35), (35, 28)},
    "btn-glass-pressed.png": {(44, 35), (35, 28)},
    "btn-glass-disabled.png": {(44, 35), (35, 28)},
    "orb-arrow-normal.png": {(38, 38), (30, 30)},
    "orb-arrow-hover.png": {(38, 38), (30, 30)},
    "orb-arrow-pressed.png": {(38, 38), (30, 30)},
    "orb-arrow-disabled.png": {(38, 38), (30, 30)},
    "edit-normal.png": {(9, 9)},
    "edit-hover.png": {(9, 9)},
    "edit-focus.png": {(9, 9)},
    "edit-disabled.png": {(9, 9)},
    "power-main-normal.png": {(48, 35), (38, 28), (21, 28)},
    "power-main-hover.png": {(48, 35), (38, 28), (21, 28)},
    "power-main-focus.png": {(48, 35), (38, 28), (21, 28)},
    "power-main-pressed.png": {(48, 35), (38, 28), (21, 28)},
    "power-arrow-normal.png": {(26, 35), (25, 35), (21, 28), (20, 28)},
    "power-arrow-hover.png": {(26, 35), (25, 35), (21, 28), (20, 28)},
    "power-arrow-focus.png": {(26, 35), (25, 35), (21, 28), (20, 28)},
    "power-arrow-pressed.png": {(26, 35), (25, 35), (21, 28), (20, 28)},
    "glyph-a11y.png": {(24, 24), (20, 20), (16, 16)},
    "glyph-power.png": {(24, 24), (20, 20), (16, 16)},
    "glyph-chevron-up.png": {(9, 6), (12, 8)},
    "glyph-warning.png": {(32, 32), (24, 24), (16, 16), (48, 48)},
}

# Frozen M-99-1 open-source procedural AeroThemeAtlas clean-room sprite PNG allowlist & dimensions
# (Strictly excludes BYOA `dwm_atlas.png` so clean-room releases can never ship extracted Windows binaries)
ALLOWED_ATLAS_PNGS: dict[str, set[tuple[int, int]]] = {
    "start_orb_normal.png": {(66, 66)},
    "start_orb_hover.png": {(66, 66)},
    "start_orb_pressed.png": {(66, 66)},
    "user_avatar_frame.png": {(80, 80)},
    "reflection.png": {(256, 128)},
    "taskbar_tile_strip.png": {(60, 400)},
    "shortcut_arrow.png": {(18, 18)},
    "clock_dial.png": {(136, 136)},
    "tray_chevron.png": {(24, 24)},
    "tray_action_center.png": {(24, 24)},
    "tray_network_wired.png": {(24, 24)},
    "tray_network_wifi.png": {(24, 24)},
    "tray_volume_high.png": {(24, 24)},
    "tray_volume_muted.png": {(24, 24)},
    "tray_battery.png": {(24, 24)},
}

REQUIRED_LOGON_EXT_FILES: tuple[str, ...] = (
    "logon-extension/aero7-logon@aero7-theme/metadata.json",
    "logon-extension/aero7-logon@aero7-theme/extension.js",
    "logon-extension/aero7-logon@aero7-theme/logonCore.js",
    "logon-extension/aero7-logon@aero7-theme/stylesheet.css",
)

REQUIRED_RELEASE_FILES = (
    "README.md",
    "LICENSE",
    "setup.sh",
    "install.sh",
    "uninstall.sh",
    "themes/Aero7-Glass/index.theme",
    "themes/Aero7-Glass/gtk-4.0/gtk.css",
    "themes/Aero7-Glass/gtk-3.0/gtk.css",
    "themes/Aero7-Glass/gnome-shell/gnome-shell.css",
    "fontconfig/65-aero7-win7-fonts.conf",
    "gdm/gdm-overlay.css",
    "extension/aero7-glass@aero7-theme/metadata.json",
    "extension/aero7-glass@aero7-theme/extension.js",
    "extension/aero7-glass@aero7-theme/prefs.js",
    "extension/aero7-glass@aero7-theme/stylesheet.css",
    "extension/aero7-glass@aero7-theme/schemas/org.gnome.shell.extensions.aero7-glass.gschema.xml",
    "extension/aero7-glass@aero7-theme/assets/start-orb-normal.svg",
    "extension/aero7-glass@aero7-theme/assets/start-orb-hover.svg",
    "extension/aero7-glass@aero7-theme/assets/start-orb-active.svg",
    "extension/aero7-glass@aero7-theme/assets/flip3d-icon.svg",
    "wallpapers/aero7-desktop.svg",
    "wallpapers/aero7-logon.svg",
    "wallpapers/aero7-logon-brand.png",
    "atlas/atlas.json",
    "qt/aero7-qt.qss",
    "icons/Aero7-Glass/index.theme",
    "cursors/Aero7-Cursors/index.theme",
    "sounds/Aero7-Sounds/index.theme",
    "sounds/Aero7-Sounds/stereo/system-ready.wav",
    "sounds/Aero7-Sounds-Cityscape/index.theme",
    "sounds/Aero7-Sounds-Characters/index.theme",
    "sounds/Aero7-Sounds-Landscape/index.theme",
    "sounds/Aero7-Sounds-Garden/index.theme",
    "sounds/Aero7-Sounds-Afternoon/index.theme",
    "sounds/Aero7-Sounds-Calligraphy/index.theme",
    "apps/common/aero7_nav_bar.py",
    "apps/common/aero7_window.py",
    "apps/common/aero7_pixbuf.py",
    "apps/common/aero7_tokens.css",
    "apps/common/aero7_chrome.css",
    "explorer/aero7_explorer.py",
    "explorer/explorer_menus.py",
    "explorer/explorer_preview.py",
    "explorer/explorer_views.py",
    "taskmgr/aero7_taskmgr.py",
    "apps/controlpanel/aero7_control_panel.py",
    "apps/controlpanel/cp_i18n.py",
    "apps/controlpanel/controlpanel_dialogs.css",
    "apps/photoviewer/aero7_photoviewer.py",
    "apps/calc/aero7_calc.py",
    "apps/notepad/aero7_notepad.py",
    "apps/run/aero7_run.py",
    "apps/snipping/aero7_snipping.py",
    "apps/gadgets/aero7_gadgets.py",
    "apps/shutdown/aero7_shutdown.py",
)

EXECUTABLE_REL_FILES = {
    "setup.sh",
    "install.sh",
    "uninstall.sh",
    "explorer/aero7_explorer.py",
    "taskmgr/aero7_taskmgr.py",
    "apps/controlpanel/aero7_control_panel.py",
    "apps/photoviewer/aero7_photoviewer.py",
    "apps/calc/aero7_calc.py",
    "apps/notepad/aero7_notepad.py",
    "apps/run/aero7_run.py",
    "apps/snipping/aero7_snipping.py",
    "apps/gadgets/aero7_gadgets.py",
    "apps/shutdown/aero7_shutdown.py",
}

DEFAULT_CLEANROOM_LICENSE = """\
Aero7 Glass Suite — Clean-Room Open-Source License & Copyright Notice
=====================================================================

License: GPL-3.0-or-later (GNU General Public License v3.0 or later)

Copyright (c) 2026 Aero7 Glass Suite Contributors

This program is free software: you can redistribute it and/or modify it under
the terms of the GNU General Public License as published by the Free Software
Foundation, either version 3 of the License, or (at your option) any later
version.

This program is distributed in the hope that it will be useful, but WITHOUT ANY
WARRANTY; without even the implied warranty of MERCHANTABILITY or FITNESS FOR A
PARTICULAR PURPOSE. See the GNU General Public License for more details:
https://www.gnu.org/licenses/gpl-3.0.txt

Clean-Room Asset & Trademark Notice
-----------------------------------
1. This release archive is built exclusively from 100% original open-source
   code, token-compiled stylesheets, procedurally generated SVG icons,
   wallpapers, 15/15 binary XCursor files, 29 synthesized crystal-glass WAV
   system sounds, and 8 procedural PNG user avatars.
2. Zero Microsoft Windows binaries (.dll/.exe/.msstyles), proprietary fonts
   (Segoe UI), extracted icons, bitmaps, cursors, or audio files are included
   in this archive.
3. Optional local BYOA (Bring-Your-Own-Assets) conversion scripts exist in the
   source repository solely for end users who wish to locally overlay assets
   from a Windows 7 installation they legally own. BYOA assets are never
   distributed in official release tarballs or RPM packages.
4. "Windows", "Windows 7", "Windows 10", and "Aero" are trademarks of
   Microsoft Corporation. Aero7 Glass Suite is an independent open-source
   community project and is not affiliated with or endorsed by Microsoft.
"""


@dataclass
class VerificationReport:
    """Structured result of the secondary clean-room audit."""

    total_files: int = 0
    text_files_checked: int = 0
    cursor_groups_verified: int = 0
    cursor_files_verified: int = 0
    sound_files_verified: int = 0
    avatar_files_verified: int = 0
    logon_sprite_files_verified: int = 0
    logon_extension_verified: bool = False
    errors: list[str] = field(default_factory=list)

    @property
    def ok(self) -> bool:
        return len(self.errors) == 0


def write_lf(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(text.replace("\r\n", "\n").encode("utf-8"))


def _is_text_file(path: Path) -> bool:
    return path.suffix.lower() in TEXT_EXTENSIONS or path.name in TEXT_FILENAMES


def validate_version(version: str) -> str:
    clean = version.strip()
    if not VERSION_RE.match(clean):
        raise ValueError(
            f"Invalid release version '{version}'. Expected semantic version such as '1.0.0' or '1.0.0-rc1'."
        )
    return clean


def run_cleanroom_build(payload_dir: Path, repo_root: Path = REPO_ROOT) -> None:
    """Execute src/scripts/build.py --no-local-cursors --out <payload_dir>."""
    build_script = repo_root / "src" / "scripts" / "build.py"
    if not build_script.is_file():
        raise FileNotFoundError(f"Build script not found: {build_script}")

    cmd = [
        sys.executable,
        str(build_script),
        "--no-byoa",
        "--no-local-cursors",
        "--no-raster-wallpapers",
        "--out",
        str(payload_dir),
    ]
    proc = subprocess.run(
        cmd,
        cwd=str(repo_root),
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        timeout=120,
    )
    if proc.returncode != 0:
        raise RuntimeError(
            f"Clean-room build failed (exit {proc.returncode}):\n"
            f"STDOUT:\n{proc.stdout}\nSTDERR:\n{proc.stderr}"
        )


def attach_release_docs(bundle_dir: Path, repo_root: Path = REPO_ROOT) -> None:
    """Attach LF-normalized README.md, LICENSE, INSTALL_GUIDE.md, and RELEASE_NOTES.md."""
    readme_src = repo_root / "README.md"
    if readme_src.is_file():
        write_lf(bundle_dir / "README.md", readme_src.read_text(encoding="utf-8"))
    else:
        write_lf(
            bundle_dir / "README.md",
            "# Aero7 Glass Suite\n\nRun `bash ./install.sh` on AlmaLinux 10 (GNOME 47-49).\n",
        )

    license_src = repo_root / "LICENSE"
    if license_src.is_file():
        write_lf(bundle_dir / "LICENSE", license_src.read_text(encoding="utf-8"))
    else:
        write_lf(bundle_dir / "LICENSE", DEFAULT_CLEANROOM_LICENSE)

    install_guide_src = repo_root / "packaging" / "README.md"
    if install_guide_src.is_file():
        write_lf(bundle_dir / "INSTALL_GUIDE.md", install_guide_src.read_text(encoding="utf-8"))

    setup_guide_src = repo_root / "docs" / "SETUP_GUIDE.md"
    if setup_guide_src.is_file():
        write_lf(bundle_dir / "SETUP_GUIDE.md", setup_guide_src.read_text(encoding="utf-8"))

    for release_notes_src in (
        repo_root / "docs" / "RELEASE_NOTES_v1.8.md",
        repo_root / "docs" / "RELEASE_NOTES_v1.0.md",
    ):
        if release_notes_src.is_file():
            write_lf(bundle_dir / "RELEASE_NOTES.md", release_notes_src.read_text(encoding="utf-8"))
            break


def verify_cleanroom_tree(
    bundle_dir: Path,
    manifest_path: Path = MANIFEST_PATH,
    repo_root: Path | None = None,
) -> VerificationReport:
    """
    Secondary clean-room audit on the staged release directory before packaging.

    Enforces:
      1. Zero proprietary/copyrighted files, zero BYOA fonts/sprites/bitmaps.
      2. Zero credential files or leaked local-host secrets.
      3. Zero CRLF line endings across all text artifacts.
      4. Complete 15/15 procedural binary XCursor groups + all aliases.
      5. Complete 29/29 open-source synthesized WAV sound theme files.
      6. Complete procedural fallback avatars, compiled themes (no leftover tokens),
         extension, optional zero-privilege GDM logon extension (`aero7-logon@aero7-theme`)
         + `logon/` open-source sprites, all native GTK4 apps, and install/uninstall scripts.
    """
    report = VerificationReport()
    if not bundle_dir.is_dir():
        report.errors.append(f"Bundle directory does not exist: {bundle_dir}")
        return report

    # 1. Check mandatory files exist
    for rel in REQUIRED_RELEASE_FILES:
        if not (bundle_dir / rel).is_file():
            report.errors.append(f"Missing required release artifact: {rel}")

    # 2. Walk every file in bundle_dir for copyright, credential, and CRLF hygiene
    primary_wav_files: list[Path] = []
    extra_scheme_wavs: dict[str, int] = {s: 0 for s in EXPECTED_EXTRA_SOUND_SCHEMES}
    avatar_png_files: list[Path] = []
    logon_sprite_files: list[Path] = []

    for item in sorted(bundle_dir.rglob("*")):
        rel = item.relative_to(bundle_dir).as_posix()
        parts_lower = {part.lower() for part in item.relative_to(bundle_dir).parts}

        # Forbidden directory segments (e.g. fonts/, local-assets/, extracted/)
        bad_dirs = parts_lower & FORBIDDEN_DIR_NAMES
        if bad_dirs:
            report.errors.append(f"Forbidden clean-room directory segment {sorted(bad_dirs)} in path: {rel}")
            continue

        if item.is_dir():
            continue

        report.total_files += 1
        name_lower = item.name.lower()
        suffix_lower = item.suffix.lower()

        # Credential / local-only filenames
        if name_lower in FORBIDDEN_FILENAMES_LOWER or any(
            name_lower.startswith(pref) for pref in FORBIDDEN_FILENAME_PREFIXES_LOWER
        ):
            report.errors.append(f"Forbidden credential/local-only filename in release tree: {rel}")
            continue

        # Forbidden copyright/archive/font extensions
        if suffix_lower in FORBIDDEN_EXTENSIONS:
            report.errors.append(f"Forbidden extension '{suffix_lower}' in clean-room tree: {rel}")
            continue

        raw = item.read_bytes()
        head = raw[:16]

        # Forbidden binary magic headers
        for magic, label in FORBIDDEN_MAGIC_PREFIXES:
            if head.startswith(magic):
                report.errors.append(f"Forbidden binary header ({label}) in clean-room tree: {rel}")

        # Strict allowlist for .png:
        #   - procedural avatars/aero7-*.png
        #   - 438x63 open-source wallpapers/aero7-logon-brand.png (and optional aero7-logon-brand-zh.png)
        #   - frozen M11.0 open-source procedural logon/<sprite>.png allowlist
        if suffix_lower == ".png":
            if re.fullmatch(r"avatars/aero7-[a-z0-9-]+\.png", rel):
                avatar_png_files.append(item)
                if not head.startswith(b"\x89PNG\r\n\x1a\n"):
                    report.errors.append(f"Invalid PNG signature in avatar: {rel}")
            elif rel in ("wallpapers/aero7-logon-brand.png", "wallpapers/aero7-logon-brand-zh.png"):
                if not head.startswith(b"\x89PNG\r\n\x1a\n") or len(raw) < 24:
                    report.errors.append(f"Invalid PNG signature in logon brand watermark: {rel}")
                else:
                    bw, bh = struct.unpack_from(">II", raw, 16)
                    if (bw, bh) != (438, 63):
                        report.errors.append(
                            f"Unexpected logon brand watermark dimensions ({bw}x{bh}, expected 438x63): {rel}"
                        )
            elif rel.startswith("logon/") and rel.count("/") == 1 and item.name in ALLOWED_LOGON_SPRITE_PNGS:
                if not head.startswith(b"\x89PNG\r\n\x1a\n") or len(raw) < 24:
                    report.errors.append(f"Invalid PNG signature in logon sprite: {rel}")
                else:
                    sw, sh = struct.unpack_from(">II", raw, 16)
                    expected_dims = ALLOWED_LOGON_SPRITE_PNGS[item.name]
                    if (sw, sh) not in expected_dims:
                        report.errors.append(
                            f"Unexpected logon sprite dimensions ({sw}x{sh}, expected {sorted(expected_dims)}): {rel}"
                        )
                    else:
                        logon_sprite_files.append(item)
            elif rel.startswith("atlas/") and rel.count("/") == 1 and item.name in ALLOWED_ATLAS_PNGS:
                if not head.startswith(b"\x89PNG\r\n\x1a\n") or len(raw) < 24:
                    report.errors.append(f"Invalid PNG signature in atlas sprite: {rel}")
                else:
                    sw, sh = struct.unpack_from(">II", raw, 16)
                    expected_dims = ALLOWED_ATLAS_PNGS[item.name]
                    if (sw, sh) not in expected_dims:
                        report.errors.append(
                            f"Unexpected atlas sprite dimensions ({sw}x{sh}, expected {sorted(expected_dims)}): {rel}"
                        )
            else:
                report.errors.append(
                    f"Unauthorized PNG outside procedural fallback avatars/logon-brand/logon/atlas allowlist: {rel}"
                )

        # Verify clean-room atlas/ directory contains only allowlisted PNGs + clean-room atlas.json
        if rel == "atlas/atlas.json":
            try:
                atlas_man = json.loads(raw.decode("utf-8"))
                if atlas_man.get("source_mode") != "clean-room":
                    report.errors.append(
                        f"Clean-room release atlas.json must have source_mode='clean-room', got {atlas_man.get('source_mode')!r}"
                    )
                for skey, sinfo in atlas_man.get("sprites", {}).items():
                    if isinstance(sinfo, dict) and sinfo.get("origin") not in (None, "clean-room"):
                        report.errors.append(f"Non-clean-room sprite origin in atlas.json: {skey} ({sinfo.get('origin')})")
            except Exception as exc:
                report.errors.append(f"Invalid atlas/atlas.json: {exc}")
        elif rel.startswith("atlas/") and suffix_lower not in (".png", ".json"):
            report.errors.append(f"Unauthorized file type in clean-room atlas/ directory: {rel}")

        # Track open-source SVG sprites under logon/
        if rel.startswith("logon/") and suffix_lower == ".svg":
            logon_sprite_files.append(item)
        elif rel.startswith("logon/") and suffix_lower not in (".png", ".svg"):
            report.errors.append(f"Unauthorized file type in clean-room logon/ directory: {rel}")

        # Strict allowlist for .wav (only the 7 frozen Aero7-Sounds*/stereo/*.wav schemes)
        if suffix_lower == ".wav":
            m_wav = re.fullmatch(r"sounds/(Aero7-Sounds(?:-[A-Za-z0-9]+)?)/stereo/[a-z0-9-]+\.wav", rel)
            if not m_wav or m_wav.group(1) not in ALLOWED_SOUND_SCHEMES:
                report.errors.append(
                    f"Unauthorized WAV outside Aero7-Sounds*/stereo allowlist: {rel}"
                )
            elif len(raw) <= 44 or not (raw[:4] == b"RIFF" and raw[8:12] == b"WAVE"):
                report.errors.append(f"Invalid RIFF/WAVE header in sound file: {rel}")
            else:
                scheme = m_wav.group(1)
                if scheme == "Aero7-Sounds":
                    primary_wav_files.append(item)
                else:
                    extra_scheme_wavs[scheme] = extra_scheme_wavs.get(scheme, 0) + 1

        # Text checks: zero CRLF, zero leaked credentials, zero unresolved tokens in compiled CSS/theme
        if _is_text_file(item):
            report.text_files_checked += 1
            if b"\r\n" in raw:
                report.errors.append(f"CRLF line ending detected in text artifact: {rel}")
            try:
                text = raw.decode("utf-8")
            except UnicodeDecodeError as exc:
                report.errors.append(f"Invalid UTF-8 in text artifact {rel}: {exc}")
                continue

            for needle, reason in FORBIDDEN_TEXT_PATTERNS:
                if needle in text:
                    report.errors.append(f"Credential/secret pattern ({reason}) found in {rel}")

            if rel.startswith(("themes/", "gdm/")) and ("{{" in text or "}}" in text):
                report.errors.append(f"Unresolved template token marker left in compiled theme: {rel}")

    # 3. Verify procedural fallback avatars count, logon sprites, GDM extension & 7 theme wallpaper suites
    report.avatar_files_verified = len(avatar_png_files)
    report.logon_sprite_files_verified = len(logon_sprite_files)
    if report.avatar_files_verified < EXPECTED_MIN_AVATARS:
        report.errors.append(
            f"Expected at least {EXPECTED_MIN_AVATARS} procedural fallback avatars, found {report.avatar_files_verified}"
        )

    # 3b. Verify zero-privilege GDM logon extension (`aero7-logon@aero7-theme`) when present or when src/logon/ exists
    logon_ext_root = bundle_dir / "logon-extension" / "aero7-logon@aero7-theme"
    expect_logon_ext = logon_ext_root.is_dir() or (
        repo_root is not None and (repo_root / "src" / "logon").is_dir()
    )
    if expect_logon_ext:
        logon_ext_ok = True
        for req_rel in REQUIRED_LOGON_EXT_FILES:
            if not (bundle_dir / req_rel).is_file():
                report.errors.append(f"Missing required GDM logon extension artifact: {req_rel}")
                logon_ext_ok = False
        meta_path = logon_ext_root / "metadata.json"
        if meta_path.is_file():
            try:
                lmeta = json.loads(meta_path.read_text(encoding="utf-8"))
                if lmeta.get("uuid") != "aero7-logon@aero7-theme":
                    report.errors.append(
                        f"Unexpected GDM extension uuid '{lmeta.get('uuid')}' (expected 'aero7-logon@aero7-theme')"
                    )
                    logon_ext_ok = False
                if lmeta.get("session-modes") != ["gdm"]:
                    report.errors.append(
                        f"GDM extension session-modes must be strictly ['gdm'], got {lmeta.get('session-modes')}"
                    )
                    logon_ext_ok = False
                for ver in ("47", "48", "49"):
                    if ver not in lmeta.get("shell-version", []):
                        report.errors.append(f"GDM extension metadata.json missing shell-version '{ver}'")
                        logon_ext_ok = False
            except Exception as exc:
                report.errors.append(f"Invalid JSON in GDM extension metadata.json: {exc}")
                logon_ext_ok = False
        gdm_core = logon_ext_root / "logonCore.js"
        desk_core = bundle_dir / "extension" / "aero7-glass@aero7-theme" / "modules" / "logonCore.js"
        if gdm_core.is_file():
            if not desk_core.is_file():
                report.errors.append(
                    "Missing synchronized extension/aero7-glass@aero7-theme/modules/logonCore.js"
                )
                logon_ext_ok = False
            elif gdm_core.read_bytes() != desk_core.read_bytes():
                report.errors.append(
                    "Synchronized logonCore.js mismatch between logon-extension/ and extension/modules/"
                )
                logon_ext_ok = False
        report.logon_extension_verified = logon_ext_ok
    for theme_id in EXPECTED_THEME_WALLPAPER_IDS:
        tdir = bundle_dir / "wallpapers" / "themes" / theme_id
        svgs = list(tdir.glob("*.svg")) if tdir.is_dir() else []
        if len(svgs) < 2:
            report.errors.append(
                f"Expected at least 2 procedural SVG wallpapers in wallpapers/themes/{theme_id}/, found {len(svgs)}"
            )

    # 4. Verify complete 29/29 primary Aero7-Sounds + 6 additional Aero7-Sounds-* theme schemes
    report.sound_files_verified = len(primary_wav_files)
    if report.sound_files_verified != EXPECTED_SOUND_COUNT:
        report.errors.append(
            f"Expected exactly {EXPECTED_SOUND_COUNT} open-source primary Aero7-Sounds WAV files, found {report.sound_files_verified}"
        )
    sound_index = bundle_dir / "sounds" / "Aero7-Sounds" / "index.theme"
    if sound_index.is_file():
        idx_txt = sound_index.read_text(encoding="utf-8")
        if "Name=Aero7-Sounds" not in idx_txt:
            report.errors.append("sounds/Aero7-Sounds/index.theme missing Name=Aero7-Sounds")
    for scheme_name in EXPECTED_EXTRA_SOUND_SCHEMES:
        s_idx = bundle_dir / "sounds" / scheme_name / "index.theme"
        if s_idx.is_file():
            s_txt = s_idx.read_text(encoding="utf-8")
            if f"Name={scheme_name}" not in s_txt or "Inherits=Aero7-Sounds" not in s_txt:
                report.errors.append(f"sounds/{scheme_name}/index.theme missing required Name/Inherits entries")
        if extra_scheme_wavs.get(scheme_name, 0) < 15:
            report.errors.append(
                f"Expected at least 15 WAV files in sounds/{scheme_name}/stereo/, found {extra_scheme_wavs.get(scheme_name, 0)}"
            )

    # 5. Verify complete 15/15 procedural binary XCursor groups + aliases
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    cursor_aliases: dict[str, list[str]] = manifest.get("cursor_aliases", {})
    if len(cursor_aliases) != EXPECTED_CURSOR_GROUPS:
        report.errors.append(
            f"Expected {EXPECTED_CURSOR_GROUPS} cursor groups in icon-manifest.json, got {len(cursor_aliases)}"
        )

    cur_dir = bundle_dir / "cursors" / "Aero7-Cursors" / "cursors"
    if not cur_dir.is_dir():
        report.errors.append("Missing cursors/Aero7-Cursors/cursors directory")
    else:
        for canonical, aliases in cursor_aliases.items():
            cpath = cur_dir / canonical
            if not cpath.is_file():
                report.errors.append(f"Missing canonical XCursor: {canonical}")
                continue
            raw = cpath.read_bytes()
            if len(raw) < 16:
                report.errors.append(f"Truncated XCursor file: {canonical}")
                continue
            magic, hdr_sz, version, ntoc = struct.unpack_from("<4sIII", raw, 0)
            allowed_frames = (12, 36, 48) if canonical in ANIMATED_CURSORS else (1, 3, 4)
            if magic != b"Xcur" or hdr_sz != 16 or version != 0x00010000:
                report.errors.append(f"Invalid XCursor header in {canonical}")
                continue
            if ntoc not in allowed_frames:
                report.errors.append(
                    f"XCursor '{canonical}' has {ntoc} frames (expected one of {allowed_frames} for clean-room procedural cursor)"
                )
                continue
            # Validate image chunk is 32x32 procedural size (guards against accidental BYOA overlay)
            toc_type, _toc_sub, chunk_off = struct.unpack_from("<III", raw, hdr_sz)
            if toc_type != 0xFFFD0002 or chunk_off + 36 > len(raw):
                report.errors.append(f"Invalid XCursor TOC entry in {canonical}")
                continue
            ch_sz, ch_type, _nom, _ver, w, h, xhot, yhot, _delay = struct.unpack_from("<IIIIIIIII", raw, chunk_off)
            if ch_sz != 36 or ch_type != 0xFFFD0002 or (w, h) != (32, 32) or not (0 <= xhot < w and 0 <= yhot < h):
                report.errors.append(
                    f"Unexpected XCursor geometry in '{canonical}': {w}x{h} hotspot=({xhot},{yhot})"
                )
                continue

            report.cursor_groups_verified += 1
            report.cursor_files_verified += 1

            for alias in aliases:
                apath = cur_dir / alias
                if not apath.is_file():
                    report.errors.append(f"Missing XCursor alias: {canonical} -> {alias}")
                elif apath.read_bytes() != raw:
                    report.errors.append(f"XCursor alias '{alias}' diverges from canonical '{canonical}'")
                else:
                    report.cursor_files_verified += 1

    return report


def _tar_mode_for(rel_posix: str, is_dir: bool) -> int:
    if is_dir:
        return 0o755
    if rel_posix in EXECUTABLE_REL_FILES or rel_posix.endswith(".sh"):
        return 0o755
    return 0o644


def _resolve_build_mtime(build_mtime: int | None = None) -> int:
    if build_mtime is not None:
        return int(build_mtime)
    raw = os.environ.get("SOURCE_DATE_EPOCH", "").strip()
    if not raw:
        return DEFAULT_SOURCE_DATE_EPOCH
    try:
        parsed = int(raw)
    except ValueError as exc:
        raise ValueError(
            f"Invalid SOURCE_DATE_EPOCH value '{raw}': expected non-negative integer Unix timestamp."
        ) from exc
    if parsed < 0:
        raise ValueError(f"Invalid SOURCE_DATE_EPOCH value '{raw}': must be non-negative.")
    return parsed


def create_release_tarball(
    bundle_dir: Path,
    archive_path: Path,
    top_name: str,
    build_mtime: int | None = None,
) -> str:
    """Create a byte-deterministic POSIX .tar.gz release archive and return its SHA-256 hex digest."""
    archive_path.parent.mkdir(parents=True, exist_ok=True)
    resolved_mtime = _resolve_build_mtime(build_mtime)

    with archive_path.open("wb") as raw_fp:
        with gzip.GzipFile(
            filename="",
            mode="wb",
            compresslevel=6,
            fileobj=raw_fp,
            mtime=resolved_mtime,
        ) as gz_fp:
            with tarfile.open(fileobj=gz_fp, mode="w", format=tarfile.GNU_FORMAT) as tf:
                # Root directory entry
                root_info = tarfile.TarInfo(name=top_name)
                root_info.type = tarfile.DIRTYPE
                root_info.mode = 0o755
                root_info.uid = 0
                root_info.gid = 0
                root_info.uname = "root"
                root_info.gname = "root"
                root_info.mtime = resolved_mtime
                tf.addfile(root_info)

                for item in sorted(
                    bundle_dir.rglob("*"),
                    key=lambda p: p.relative_to(bundle_dir).as_posix(),
                ):
                    rel_posix = item.relative_to(bundle_dir).as_posix()
                    arcname = f"{top_name}/{rel_posix}"
                    info = tarfile.TarInfo(name=arcname)
                    info.uid = 0
                    info.gid = 0
                    info.uname = "root"
                    info.gname = "root"
                    info.mtime = resolved_mtime
                    if item.is_dir():
                        info.type = tarfile.DIRTYPE
                        info.mode = _tar_mode_for(rel_posix, is_dir=True)
                        tf.addfile(info)
                    else:
                        data = item.read_bytes()
                        info.type = tarfile.REGTYPE
                        info.mode = _tar_mode_for(rel_posix, is_dir=False)
                        info.size = len(data)
                        tf.addfile(info, io.BytesIO(data))

    return compute_sha256(archive_path)


def compute_sha256(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as fh:
        for chunk in iter(lambda: fh.read(65536), b""):
            h.update(chunk)
    return h.hexdigest()


def build_release(
    version: str,
    out_dir: Path,
    dry_run: bool = False,
    repo_root: Path = REPO_ROOT,
) -> tuple[VerificationReport, Path | None, Path | None]:
    """Run full isolated clean-room build, verify, and emit tarball + SHA256SUMS."""
    clean_version = validate_version(version)
    top_name = f"aero7-glass-suite-{clean_version}"
    archive_name = f"{top_name}-almalinux10.tar.gz"

    with tempfile.TemporaryDirectory(prefix="aero7_release_") as tmp:
        bundle_dir = Path(tmp) / top_name
        run_cleanroom_build(bundle_dir, repo_root=repo_root)
        attach_release_docs(bundle_dir, repo_root=repo_root)

        report = verify_cleanroom_tree(
            bundle_dir,
            manifest_path=repo_root / "src" / "assets" / "icon-manifest.json",
            repo_root=repo_root,
        )
        if not report.ok:
            details = "\n  - ".join(report.errors)
            raise RuntimeError(f"Clean-room verification failed ({len(report.errors)} errors):\n  - {details}")

        if dry_run:
            return report, None, None

        resolved_out = out_dir.resolve()
        archive_path = resolved_out / archive_name
        sha256 = create_release_tarball(bundle_dir, archive_path, top_name=top_name)
        sums_path = resolved_out / "SHA256SUMS"
        write_lf(sums_path, f"{sha256}  {archive_name}\n")
        return report, archive_path, sums_path


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Build a 100% open-source clean-room Aero7 Glass Suite release tarball for AlmaLinux 10."
    )
    parser.add_argument(
        "--version",
        default="1.8.0",
        help="Semantic release version (default: 1.8.0)",
    )
    parser.add_argument(
        "--out",
        type=Path,
        default=DEFAULT_OUT_DIR,
        help="Output directory for tarball and SHA256SUMS (default: build/release)",
    )
    parser.add_argument(
        "--dry-run",
        action="store_true",
        help="Run full isolated clean-room build and verification checks without writing archive files",
    )
    args = parser.parse_args(argv)

    try:
        report, archive_path, sums_path = build_release(
            version=args.version,
            out_dir=args.out,
            dry_run=args.dry_run,
        )
    except Exception as exc:
        print(f"[ERROR] {exc}", file=sys.stderr)
        return 1

    print("[Aero7-Release] Clean-room verification PASSED:")
    print(f"  - Total files audited : {report.total_files}")
    print(f"  - Text files (LF only): {report.text_files_checked} (0 CRLF)")
    print(f"  - Procedural XCursors : {report.cursor_groups_verified}/{EXPECTED_CURSOR_GROUPS} groups ({report.cursor_files_verified} files)")
    print(f"  - Open-source sounds  : {report.sound_files_verified}/{EXPECTED_SOUND_COUNT} WAV files")
    print(f"  - Procedural avatars  : {report.avatar_files_verified} PNG files")
    if report.logon_extension_verified:
        print("  - GDM logon extension : aero7-logon@aero7-theme (verified gdm-only)")
    if report.logon_sprite_files_verified:
        print(f"  - Open-source logon/  : {report.logon_sprite_files_verified} sprite file(s)")
    print("  - Copyright & secrets : 0 violations")

    if args.dry_run:
        print(
            f"[Aero7-Release] --dry-run complete: would write "
            f"aero7-glass-suite-{args.version}-almalinux10.tar.gz and SHA256SUMS into {args.out.resolve()}"
        )
        return 0

    assert archive_path is not None and sums_path is not None
    print(f"[Aero7-Release] Archive  : {archive_path} ({archive_path.stat().st_size} bytes)")
    print(f"[Aero7-Release] Checksum : {sums_path}")
    print(f"  {sums_path.read_text(encoding='utf-8').strip()}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
