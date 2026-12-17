#!/usr/bin/env python3
"""
Aero7 Control Panel - Personalization, Accounts & Fonts Facade.

Backward-compatible re-export facade preserving all public constants, backend helpers,
Desktop Icon Settings dialog (`desk.cpl`), and sub-page builders after Wave 12 Phase 2
modularization into:
  - `controlpanel.cp_i18n`
  - `controlpanel.backend.personalize_backend`
  - `controlpanel.dialogs.deskicons_dialog`
  - `controlpanel.pages.personalize_pages`
  - `controlpanel.pages.accounts_fonts_pages`

Permanent Design Lock (ADR-0001): Personalization strictly has NO Screen Saver entry or dialog.
"""

from __future__ import annotations

import sys
from pathlib import Path

_CP_DIR = str(Path(__file__).resolve().parent)
_APPS_DIR = str(Path(__file__).resolve().parent.parent)
if _APPS_DIR not in sys.path:
    sys.path.insert(0, _APPS_DIR)
if _CP_DIR not in sys.path:
    sys.path.insert(0, _CP_DIR)

from controlpanel import ensure_controlpanel_css  # noqa: E402
from controlpanel.cp_i18n import PERS_STRINGS  # noqa: E402
from controlpanel.backend import personalize_backend as _pers_backend  # noqa: E402
from controlpanel.backend.personalize_backend import (  # noqa: E402, F401
    AERO_THEMES,
    BUILTIN_AERO_THEMES,
    DESKTOP_ICON_CHECKBOXES,
    DESKTOP_ICON_PICKER_BUILTINS,
    DESKTOP_ICON_SLOTS,
    FONT_ANTIALIAS_OPTIONS,
    FONT_HINTING_OPTIONS,
    GLASS_SWATCHES,
    IMAGE_EXTS,
    PICTURE_POSITIONS,
    PINNED_FONT_FAMILIES,
    PREVIEW_PT_SIZES,
    SLIDESHOW_INTERVALS,
    SLIDESHOW_INTERVALS_SEC,
    SOLID_BG_COLORS,
    SOUND_SCHEME_LABEL_MAP,
    SYSTEMD_SERVICE_NAME,
    SYSTEMD_TIMER_NAME,
    WIN7_GLASS_SWATCHES,
    _AVATAR_WRITE_LOCK,
    _ROTATOR_SCRIPT_SOURCE,
    _SLIDESHOW_STATUS_CACHE,
    _SLIDESHOW_STATUS_INFLIGHT,
    _THUMB_CACHE_MAX,
    _THUMB_PIXBUF_CACHE,
    _THUMB_PIXBUF_CACHE_LOCK,
    _active_theme_state_path,
    _aero7_wallpapers_dir,
    _apply_aero_theme_settings,
    _avatar_search_dirs,
    _c_env,
    _call_set_icon_file_dbus,
    _clamp_float,
    _clamp_int,
    _clear_box,
    _clear_flowbox,
    _clear_listbox,
    _collect_live_theme_fingerprint,
    _config_root,
    _default_backgrounds_dir,
    _describe_desktop_background_summary,
    _draw_aero_glass_square,
    _draw_aurora_wallpaper,
    _find_matching_win7_swatch_hex,
    _find_win7_swatch_name,
    _generate_procedural_theme_wallpapers,
    _get_accounts_icon_file,
    _hex_to_hsv,
    _hex_to_rgb,
    _hsv_to_hex,
    _load_cached_thumb_pixbuf,
    _load_current_user_avatar_pixbuf,
    _load_gsettings,
    _load_square_cropped_pixbuf,
    _make_avatar_picture,
    _make_bg_position_preview,
    _make_bottom_tile_bg_icon,
    _make_bottom_tile_color_icon,
    _make_bottom_tile_sound_icon,
    _make_crystal_avatar_preview,
    _make_font_specimen_canvas,
    _make_hsv_gradient_bar,
    _make_theme_preview_widget,
    _make_win7_disclosure_orb,
    _make_win7_info_badge,
    _make_win7_swatch_gem,
    _make_win7_theme_card_preview,
    _make_win7_uac_shield_icon,
    _natural_sort_key,
    _path_to_file_uri,
    _pixbuf_to_surface,
    _read_desktop_custom_icons,
    _read_transparency_enabled,
    _resolve_accounts_user_obj_path,
    _rgb_to_hex,
    _run_cmd,
    _safe_is_dir,
    _safe_is_file,
    _scan_flat_images,
    _schema_has_key,
    _slideshow_config_path,
    _slideshow_rotator_path,
    _slugify_theme_name,
    _sync_accounts_service_direct_file,
    _systemd_quote,
    _systemd_user_dir,
    _theme_matches_live,
    _theme_wallpaper_search_dirs,
    _themes_dir,
    _uri_to_local_path,
    _write_text_lf_atomic,
    _write_transparency_enabled,
    apply_sound_scheme,
    cleanup_personalize_timers,
    collect_pango_fallback_fonts,
    collect_system_fonts,
    default_slideshow_config,
    delete_custom_theme,
    detect_active_theme,
    discover_avatars,
    discover_wallpapers,
    ensure_builtin_theme_wallpaper,
    format_avatar_label,
    format_font_desc,
    get_active_sound_scheme_id,
    get_active_sound_scheme_summary,
    get_current_gnome_wallpaper_uri,
    load_active_theme_state,
    load_custom_themes,
    load_slideshow_config,
    parse_fc_list_output,
    parse_font_desc,
    pick_next_wallpaper,
    probe_slideshow_timer_status,
    probe_slideshow_timer_status_async,
    resolve_theme_wallpapers,
    restore_gnome_background,
    save_active_theme_state,
    save_avatar_as_face,
    save_current_custom_theme,
    save_slideshow_config,
    set_gnome_solid_background,
    set_gnome_wallpaper,
    snapshot_gnome_background,
    sync_accounts_service_avatar,
    sync_accounts_service_avatar_async,
    sync_personalization_from_gsettings,
    sync_slideshow_systemd_async,
)
from controlpanel.dialogs.deskicons_dialog import (  # noqa: E402, F401
    Aero7DesktopIconsDialog,
    _DesktopIconsPropertySheet,
    _make_desktop_icon_widget,
    _open_change_icon_picker_dialog,
    open_desktop_icons_dialog,
)
from controlpanel.dialogs.mouse_dialog import (  # noqa: E402, F401
    open_mouse_pointers_dialog,
)
from controlpanel.dialogs.sound_dialog import (  # noqa: E402, F401
    open_sound_properties_from_personalize,
)
from controlpanel.pages.accounts_fonts_pages import (  # noqa: E402, F401
    Aero7ChangePasswordDialog,
    change_password_via_pty,
    open_change_password_dialog,
    rebuild_accounts_page,
    rebuild_change_picture_page,
    rebuild_fonts_page,
    rebuild_users_page,
    validate_password_change,
)
from controlpanel.pages.personalize_pages import (  # noqa: E402, F401
    rebuild_desktop_background_page,
    rebuild_personalization_page,
    rebuild_personalize_page,
    rebuild_wallpaper_page,
    rebuild_window_color_page,
)


def _render_systemd_units(
    interval_minutes: int,
    interval_seconds: int | None = None,
) -> tuple[str, str]:
    """Forward systemd unit rendering while honoring facade-level rotator path patches."""
    return _pers_backend._render_systemd_units(
        interval_minutes,
        interval_seconds=interval_seconds,
        _rotator_path_fn=_slideshow_rotator_path,
    )


def _ensure_personalize_b2_css() -> None:
    ensure_controlpanel_css()
