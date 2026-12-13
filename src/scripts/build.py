#!/usr/bin/env python3
"""
Aero7 Glass Suite Build Script
Compiles token-driven CSS templates, copies GNOME 49 extension files,
generates procedural SVG/XCursor/Wallpaper/Sound/Avatar assets, and prepares LF-clean scripts in dist/.
"""

from __future__ import annotations

import argparse
import json
import os
import re
import shutil
import stat
import subprocess
import sys
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(REPO_ROOT / "src" / "assets"))
sys.path.insert(0, str(REPO_ROOT / "src" / "tools"))
from generate_assets import generate_all_assets  # noqa: E402
from byoa_local_override import apply_local_media_overrides  # noqa: E402

TOKEN_PATTERN = re.compile(r"\{\{([a-zA-Z0-9_]+)\.([a-zA-Z0-9_]+)\}\}")


def render_template(template_text: str, tokens: dict, source_name: str) -> str:
    def _replace(match: re.Match) -> str:
        section, key = match.group(1), match.group(2)
        if section not in tokens or key not in tokens[section]:
            raise KeyError(f"Unresolved token '{{{{{section}.{key}}}}}' in {source_name}")
        return str(tokens[section][key])

    rendered = TOKEN_PATTERN.sub(_replace, template_text)
    if "{{" in rendered or "}}" in rendered:
        raise ValueError(f"Leftover template markers detected in {source_name}")
    return rendered


def write_lf(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(text.replace("\r\n", "\n").encode("utf-8"))


def apply_local_cursor_theme(dist: Path) -> int:
    """Apply converted local Windows cursor theme from gitignored local-assets/cursors/Aero7-Cursors if present."""
    local_cur = REPO_ROOT / "local-assets" / "cursors" / "Aero7-Cursors"
    if not (local_cur / "cursors").is_dir():
        return 0
    dist_cur = dist / "cursors" / "Aero7-Cursors"
    if dist_cur.exists():
        shutil.rmtree(dist_cur)
    dist_cur.mkdir(parents=True, exist_ok=True)
    count = 0
    for item in local_cur.rglob("*"):
        if item.is_dir():
            continue
        rel = item.relative_to(local_cur)
        target = dist_cur / rel
        if item.suffix in (".theme", ".txt", ".json"):
            write_lf(target, item.read_text(encoding="utf-8"))
        else:
            target.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(item, target)
            if rel.parts[0] == "cursors":
                count += 1
    return count


def build(
    use_local_cursors: bool = True,
    out_dir: Path | None = None,
    rasterize_wallpapers: bool = True,
    use_byoa: bool | None = None,
) -> None:
    # Maintain clean-room compatibility: passing either --no-byoa or --no-local-cursors disables local-assets overlays
    allow_byoa = use_local_cursors if use_byoa is None else (use_byoa and use_local_cursors)
    tokens_path = REPO_ROOT / "tokens" / "aero7-tokens.json"
    tokens = json.loads(tokens_path.read_text(encoding="utf-8"))
    dist = out_dir.resolve() if out_dir is not None else (REPO_ROOT / "dist")

    if dist.exists():
        def _handle_rm_err(func, fpath, _exc) -> None:
            try:
                os.chmod(fpath, stat.S_IWRITE | stat.S_IREAD)
            except OSError:
                pass
            func(fpath)

        shutil.rmtree(dist, onexc=_handle_rm_err)
    dist.mkdir(parents=True, exist_ok=True)

    # 1. Compile token-driven themes
    theme_out = dist / "themes" / "Aero7-Glass"
    template_map = [
        (REPO_ROOT / "src" / "themes" / "index.theme.tmpl", theme_out / "index.theme"),
        (REPO_ROOT / "src" / "themes" / "gtk-4.0" / "gtk.css.tmpl", theme_out / "gtk-4.0" / "gtk.css"),
        (REPO_ROOT / "src" / "themes" / "gtk-3.0" / "gtk.css.tmpl", theme_out / "gtk-3.0" / "gtk.css"),
        (REPO_ROOT / "src" / "themes" / "gnome-shell" / "gnome-shell.css.tmpl", theme_out / "gnome-shell" / "gnome-shell.css"),
        (REPO_ROOT / "src" / "gdm" / "gdm-overlay.css.tmpl", dist / "gdm" / "gdm-overlay.css"),
    ]
    for src_path, dst_path in template_map:
        raw = src_path.read_text(encoding="utf-8")
        rendered = render_template(raw, tokens, str(src_path))
        write_lf(dst_path, rendered)

    # 2. Copy GNOME Shell extension (normalizing text files to Unix LF)
    ext_src = REPO_ROOT / "src" / "extension"
    ext_dst = dist / "extension" / "aero7-glass@aero7-theme"
    for item in ext_src.rglob("*"):
        if item.is_dir():
            continue
        rel = item.relative_to(ext_src)
        target = ext_dst / rel
        if item.suffix in (".js", ".json", ".css", ".xml"):
            write_lf(target, item.read_text(encoding="utf-8"))
        else:
            target.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(item, target)

    # Compile GSettings schema if glib-compile-schemas is present locally
    schema_compiler = shutil.which("glib-compile-schemas")
    if schema_compiler:
        subprocess.run([schema_compiler, str(ext_dst / "schemas")], check=True)

    # 2b. Build zero-privilege system GDM extension (aero7-logon@aero7-theme) if src/logon/ exists
    #     and synchronize shared logonCore.js into the desktop extension's modules/ directory.
    logon_src = REPO_ROOT / "src" / "logon"
    if logon_src.is_dir():
        logon_ext_dst = dist / "logon-extension" / "aero7-logon@aero7-theme"
        logon_text_exts = (".js", ".json", ".css", ".xml", ".svg", ".txt")
        for item in sorted(logon_src.rglob("*")):
            if item.is_dir() or "__pycache__" in item.parts:
                continue
            rel = item.relative_to(logon_src)
            target = logon_ext_dst / rel
            if item.suffix.lower() in logon_text_exts:
                write_lf(target, item.read_text(encoding="utf-8"))
            else:
                target.parent.mkdir(parents=True, exist_ok=True)
                shutil.copy2(item, target)
        if schema_compiler and (logon_ext_dst / "schemas").is_dir():
            subprocess.run([schema_compiler, str(logon_ext_dst / "schemas")], check=True)
        shared_core = logon_src / "logonCore.js"
        if shared_core.is_file():
            write_lf(ext_dst / "modules" / "logonCore.js", shared_core.read_text(encoding="utf-8"))
        print(f"[Aero7-Glass] Built GDM logon extension -> {logon_ext_dst}")

    # 3. Generate procedural SVG icons, Start Orbs, Wallpapers, XCursor pack, Crystal Sounds, and Fallback Avatars
    generate_all_assets(
        dist,
        REPO_ROOT / "src" / "assets" / "icon-manifest.json",
        rasterize_wallpapers=rasterize_wallpapers,
    )

    # 3a. Overlay converted local Windows cursor theme, 7 theme wallpaper groups, 7 sound schemes & logon watermark
    # from gitignored local-assets/ when BYOA is enabled
    if allow_byoa:
        local_cur_count = apply_local_cursor_theme(dist)
        if local_cur_count > 0:
            print(f"[Aero7-Glass] Applied local cursor theme -> {dist / 'cursors' / 'Aero7-Cursors'} ({local_cur_count} XCursor files)")
        local_assets_root = REPO_ROOT / "local-assets"
        if local_assets_root.is_dir():
            media_stats = apply_local_media_overrides(local_assets_root, dist)
            if (
                media_stats.get("wallpapers_copied")
                or media_stats.get("sounds_copied")
                or media_stats.get("logon_copied")
            ):
                logon_extra = (
                    f", {media_stats['logon_copied']} logon sprite(s)"
                    if media_stats.get("logon_copied")
                    else ""
                )
                print(
                    f"[Aero7-Glass] Applied local BYOA media -> "
                    f"{media_stats.get('wallpapers_copied', 0)} wallpaper/brand file(s) "
                    f"({media_stats.get('theme_groups_overridden', 0)} theme group(s)), "
                    f"{media_stats.get('sounds_copied', 0)} sound file(s) "
                    f"({media_stats.get('sound_schemes_overridden', 0)} scheme(s))"
                    f"{logon_extra}"
                )

    # 3b. Copy native GTK4 Aero7 File Explorer & Aero7 Core Utility Suite (LF-normalized)
    for subdir in ("explorer", "apps"):
        app_src = REPO_ROOT / "src" / subdir
        app_dst = dist / subdir
        if app_src.is_dir():
            for item in app_src.rglob("*"):
                if item.is_dir() or "__pycache__" in item.parts:
                    continue
                rel = item.relative_to(app_src)
                target = app_dst / rel
                if item.suffix in (".py", ".css", ".tmpl", ".desktop", ".sh"):
                    write_lf(target, item.read_text(encoding="utf-8"))
                else:
                    target.parent.mkdir(parents=True, exist_ok=True)
                    shutil.copy2(item, target)

    # Share unified Win7NavBar & Aero7DialogWindow chrome into dist/explorer/ and dist/taskmgr/
    common_dir = REPO_ROOT / "src" / "apps" / "common"
    for target_sub, shared_files in (
        ("explorer", ("aero7_nav_bar.py", "aero7_window.py", "aero7_chrome.css")),
        ("taskmgr", ("aero7_window.py", "aero7_chrome.css")),
    ):
        for fname in shared_files:
            shared_src = common_dir / fname
            if shared_src.is_file():
                write_lf(dist / target_sub / fname, shared_src.read_text(encoding="utf-8"))

    # 3c. Copy native GTK4 Aero7 Win10 Task Manager (LF-normalized)
    taskmgr_src = REPO_ROOT / "src" / "taskmgr"
    taskmgr_dst = dist / "taskmgr"
    if taskmgr_src.is_dir():
        for item in taskmgr_src.rglob("*"):
            if item.is_dir() or "__pycache__" in item.parts:
                continue
            rel = item.relative_to(taskmgr_src)
            target = taskmgr_dst / rel
            if item.suffix in (".py", ".css", ".tmpl", ".desktop", ".sh"):
                write_lf(target, item.read_text(encoding="utf-8"))
            else:
                target.parent.mkdir(parents=True, exist_ok=True)
                shutil.copy2(item, target)

    # 4. Copy LF-normalized install & uninstall scripts into dist/
    for script_name in ("install.sh", "uninstall.sh"):
        src_script = REPO_ROOT / "src" / "scripts" / script_name
        if src_script.exists():
            write_lf(dist / script_name, src_script.read_text(encoding="utf-8"))

    print(f"[Aero7-Glass] Build complete -> {dist}")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Build Aero7 Glass Suite into dist/")
    parser.add_argument(
        "--no-local-cursors",
        action="store_true",
        help="Skip overlaying local-assets/cursors/Aero7-Cursors (and other local BYOA media) and keep procedural fallbacks",
    )
    parser.add_argument(
        "--no-byoa",
        action="store_true",
        help="Skip all gitignored local-assets/ BYOA overlays for a pure open-source clean-room build",
    )
    parser.add_argument(
        "--no-raster-wallpapers",
        action="store_true",
        help="Skip rsvg-convert PNG wallpaper rasterization (keep pure SVG wallpapers; install.sh rasterizes on target)",
    )
    parser.add_argument(
        "--out",
        type=Path,
        default=None,
        help="Optional output directory (default: dist/)",
    )
    args = parser.parse_args()
    build(
        use_local_cursors=not args.no_local_cursors,
        out_dir=args.out,
        rasterize_wallpapers=not args.no_raster_wallpapers,
        use_byoa=not args.no_byoa,
    )
