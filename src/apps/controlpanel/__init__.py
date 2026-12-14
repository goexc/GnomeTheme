#!/usr/bin/env python3
"""
Aero7 Control Panel package (`src/apps/controlpanel/`).

Subpackages:
  - `cp_i18n`: consolidated 5-language (`en`, `zh-CN`, `zh-TW`, `ja`, `ko`) strings
  - `backend`: system, personalization, and hardware probes/controllers
  - `dialogs`: classic Win32 `.cpl` 4-tab/modal property sheets
  - `pages`:   Control Panel home and sub-page UI builders
"""

from __future__ import annotations

from pathlib import Path

CP_PACKAGE_DIR = Path(__file__).resolve().parent


def ensure_controlpanel_css() -> None:
    """Load Control Panel main & dialog external stylesheets at canonical APP_CSS_PRIORITY (812)."""
    from common.aero7_window import ensure_aero7_css, load_app_css

    ensure_aero7_css(CP_PACKAGE_DIR / "controlpanel.css")
    load_app_css(CP_PACKAGE_DIR / "controlpanel_dialogs.css")


__all__ = ["CP_PACKAGE_DIR", "ensure_controlpanel_css"]
