#!/usr/bin/env python3
"""
Procedural 100% original Aero7 Glass asset generator facade & CLI orchestrator.

Delegates domain synthesis to pure-stdlib submodules under `src/assets/generators/`:
  1. `generators.svg_icons`: Start Orbs, Tray/Flip3D, complete 100+ icon Aero7 SVG theme
  2. `generators.wallpapers_avatars`: 2560x1440 Aurora & 7-theme wallpapers, 8 OSS avatars,
     and 438x63 transparent lockscreen brand watermark
  3. `generators.cursors_sounds`: multi-size (24/32/48px) binary XCursor theme with
     12-frame animated Aero ring & crisp pointing hand, plus 7 crystal WAV sound schemes
  4. `generators.logon_sprites`: all 37 open-source Win7 LogonUI / AuthUI fallback sprites
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

_ASSETS_DIR = str(Path(__file__).resolve().parent)
if _ASSETS_DIR not in sys.path:
    sys.path.insert(0, _ASSETS_DIR)

from generators.atlas import (  # noqa: E402
    ATLAS_SCHEMA_VERSION,
    generate_atlas_assets,
)
from generators.cursors_sounds import (  # noqa: E402
    AERO7_CURSOR_THEME_IDS,
    AERO7_CURSOR_THEMES,
    ALL_SOUND_SCHEMES,
    CURSOR_SIZES,
    SOUND_SAMPLE_RATE,
    THEME_SOUND_CORE_EVENTS,
    THEME_SOUND_SCHEME_PROFILES,
    generate_all_cursor_themes,
    generate_cursor_theme,
    generate_sound_theme,
    generate_theme_sound_schemes,
    write_xcursor,
)
from generators.logon_sprites import (  # noqa: E402
    generate_logon_assets,
    make_logon_ui_svgs,
)
from generators.svg_icons import (  # noqa: E402
    generate_icon_theme_and_extension_assets,
    make_explorer_action_svgs,
    make_flip3d_icon_svg,
    make_optical_svg,
    make_printer_svg,
    make_start_orb_svg,
    make_status_orb_svg,
    make_symbolic_caption_svgs,
    make_taskbar_tray_svgs,
    make_usb_svg,
)
from generators.wallpapers_avatars import (  # noqa: E402
    LOGON_BRAND_HEIGHT,
    LOGON_BRAND_WIDTH,
    THEME_WALLPAPER_IDS,
    generate_fallback_avatars,
    generate_logon_brand_png,
    generate_theme_wallpapers,
    generate_wallpapers_and_brand,
    make_desktop_wallpaper_svg,
    make_logon_wallpaper_svg,
    make_theme_wallpaper_svgs,
)

__all__ = [
    "ATLAS_SCHEMA_VERSION",
    "AERO7_CURSOR_THEME_IDS",
    "AERO7_CURSOR_THEMES",
    "ALL_SOUND_SCHEMES",
    "CURSOR_SIZES",
    "LOGON_BRAND_HEIGHT",
    "LOGON_BRAND_WIDTH",
    "SOUND_SAMPLE_RATE",
    "THEME_SOUND_CORE_EVENTS",
    "THEME_SOUND_SCHEME_PROFILES",
    "THEME_WALLPAPER_IDS",
    "generate_all_assets",
    "generate_all_cursor_themes",
    "generate_atlas_assets",
    "generate_cursor_theme",
    "generate_fallback_avatars",
    "generate_icon_theme_and_extension_assets",
    "generate_logon_assets",
    "generate_logon_brand_png",
    "generate_sound_theme",
    "generate_theme_sound_schemes",
    "generate_theme_wallpapers",
    "generate_wallpapers_and_brand",
    "make_desktop_wallpaper_svg",
    "make_explorer_action_svgs",
    "make_flip3d_icon_svg",
    "make_logon_ui_svgs",
    "make_logon_wallpaper_svg",
    "make_optical_svg",
    "make_printer_svg",
    "make_start_orb_svg",
    "make_status_orb_svg",
    "make_symbolic_caption_svgs",
    "make_taskbar_tray_svgs",
    "make_theme_wallpaper_svgs",
    "make_usb_svg",
    "write_xcursor",
]


def generate_all_assets(
    dist_dir: Path,
    manifest_path: Path,
    *,
    rasterize_wallpapers: bool = True,
    skip_sounds: bool = False,
    skip_cursors: bool = False,
    skip_wallpapers: bool = False,
) -> None:
    """
    Generate the complete procedural open-source Aero7 Glass asset suite into `dist_dir`.

    Optional BYOA fast-path flags allow `build.py` (or callers) to skip synthesizing heavy
    procedural sounds, multi-size cursors, or wallpapers when local BYOA overrides will
    replace them immediately afterward.
    """
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))

    generate_icon_theme_and_extension_assets(dist_dir, manifest)

    if not skip_wallpapers:
        generate_wallpapers_and_brand(
            dist_dir / "wallpapers",
            rasterize_wallpapers=rasterize_wallpapers,
        )

    if not skip_cursors:
        generate_all_cursor_themes(dist_dir / "cursors", manifest)

    if not skip_sounds:
        generate_sound_theme(dist_dir / "sounds" / "Aero7-Sounds")
        generate_theme_sound_schemes(dist_dir / "sounds")

    generate_fallback_avatars(dist_dir / "avatars")
    generate_logon_assets(dist_dir)
    generate_atlas_assets(dist_dir / "atlas")


def _parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    repo = Path(__file__).resolve().parents[2]
    parser = argparse.ArgumentParser(description="Aero7 Glass procedural open-source asset generator")
    parser.add_argument("--out", type=Path, default=repo / "dist", help="Destination dist directory")
    parser.add_argument(
        "--manifest",
        type=Path,
        default=repo / "src" / "assets" / "icon-manifest.json",
        help="Path to icon-manifest.json",
    )
    parser.add_argument("--no-raster-wallpapers", action="store_true", help="Skip rsvg-convert PNG rasterization")
    parser.add_argument("--skip-sounds", action="store_true", help="Skip procedural crystal WAV synthesis")
    parser.add_argument("--skip-cursors", action="store_true", help="Skip procedural multi-size XCursor synthesis")
    parser.add_argument("--skip-wallpapers", action="store_true", help="Skip procedural wallpaper & brand generation")
    return parser.parse_args(argv)


if __name__ == "__main__":
    args = _parse_args()
    generate_all_assets(
        args.out,
        args.manifest,
        rasterize_wallpapers=not args.no_raster_wallpapers,
        skip_sounds=args.skip_sounds,
        skip_cursors=args.skip_cursors,
        skip_wallpapers=args.skip_wallpapers,
    )
    print("[Aero7-Glass] Procedural assets generated successfully.")
