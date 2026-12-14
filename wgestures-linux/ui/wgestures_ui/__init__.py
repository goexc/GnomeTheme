"""WGestures for Linux — Light-Flat GTK 4.16 Settings UI Package."""

from __future__ import annotations

import os
from pathlib import Path

__version__ = "0.1.0"
APP_ID = "org.wgestures.Settings"


def find_assets_dir() -> Path:
    """Locate the shared assets directory across repo checkout and installed prefixes."""
    env_dir = os.environ.get("WGESTURES_ASSETS_DIR")
    candidates: list[Path] = []
    if env_dir:
        candidates.append(Path(env_dir))

    pkg_root = Path(__file__).resolve().parent
    # Repo layout: wgestures-linux/ui/wgestures_ui/__init__.py -> wgestures-linux/assets
    candidates.extend([
        pkg_root.parent.parent / "assets",
        pkg_root.parent / "assets",
        Path.home() / ".local" / "share" / "wgestures-linux" / "assets",
        Path("/usr/local/share/wgestures-linux/assets"),
        Path("/usr/share/wgestures-linux/assets"),
    ])
    for candidate in candidates:
        if candidate.is_dir():
            return candidate
    return pkg_root.parent.parent / "assets"


def asset_path(*parts: str) -> Path:
    """Return an absolute Path to a file inside assets/."""
    return find_assets_dir().joinpath(*parts)
