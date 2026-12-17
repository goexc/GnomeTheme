#!/usr/bin/env python3
"""
Aero7 Control Panel - Hardware, Sound, Display, Mouse & Default Programs Facade.

Backward-compatible re-export facade preserving all public constants, backend helpers,
4-tab Win32 modal dialogs (`mmsys.cpl` / `main.cpl`), and sub-page builders after
Wave 12 Phase 2 modularization into:
  - `controlpanel.cp_i18n`
  - `controlpanel.backend.hardware_backend`
  - `controlpanel.dialogs.sound_dialog`
  - `controlpanel.dialogs.mouse_dialog`
  - `controlpanel.pages.hardware_pages`
"""

from __future__ import annotations

import shutil
import sys
from pathlib import Path
from typing import Any, Mapping

_CP_DIR = str(Path(__file__).resolve().parent)
_APPS_DIR = str(Path(__file__).resolve().parent.parent)
if _APPS_DIR not in sys.path:
    sys.path.insert(0, _APPS_DIR)
if _CP_DIR not in sys.path:
    sys.path.insert(0, _CP_DIR)

from controlpanel import ensure_controlpanel_css  # noqa: E402
from controlpanel.cp_i18n import HW_STRINGS  # noqa: E402
from controlpanel.backend import hardware_backend as _hw_backend  # noqa: E402
from controlpanel.backend.hardware_backend import (  # noqa: E402, F401
    ACCEL_PROFILES,
    AERO7_COMPANIONS,
    BUILTIN_SOUND_SCHEMES,
    BUILTIN_SOUND_SCHEME_IDS,
    BUILTIN_SOUND_SCHEME_KEYS,
    CURATED_MONO_FONT_SIZES,
    CURATED_TEXT_SCALE_PRESETS,
    CURSOR_PREVIEW_ROLES,
    CURSOR_ROLES_15,
    CURSOR_ROLES_15_BY_ID,
    CURSOR_SIZES,
    CUSTOM_CURSOR_THEME_ID,
    DEFAULT_APP_CATEGORIES,
    DEFAULT_RECOMMENDED_TEXT_SCALE,
    DEFAULT_UI_GEOMETRY_SCALE,
    DOUBLE_CLICK_MAX_MS,
    DOUBLE_CLICK_MIN_MS,
    FALLBACK_MIME_ASSOCIATIONS,
    NO_SOUNDS_SCHEME_ID,
    SOUND_COMM_ACTIONS,
    SOUND_EVENTS,
    SOUND_EXTS,
    TEXT_SCALE_PRESETS,
    _GDCTL_TRANSFORM_NAMES,
    _MOUSE_PROPS_TAB_INDEX,
    _SOUND_PROPS_TAB_INDEX,
    _STARTUP_SOUND_SH_SCRIPT,
    _aero7_config_dir,
    _apply_audio_mute,
    _apply_audio_volume,
    _apply_default_audio_device,
    _apply_mouse_state,
    _argb_pixels_to_cairo_surface,
    _build_cursor_scheme_catalog,
    _c_env,
    _clear_box,
    _convert_cursor_file_to_xcursor,
    _cursor_schemes_path,
    _decode_dib_to_rgba,
    _decode_image_via_pixbuf,
    _decode_png_bytes_pure,
    _desktop_exec_quote,
    _desktop_search_dirs,
    _draw_fallback_cursor_vector,
    _hw_translate,
    _legacy_login_sound_desktop_path,
    _list_scheme_sound_files,
    _load_cursor_file_surface,
    _load_cursor_schemes_store,
    _load_mouse_prefs,
    _load_sound_prefs,
    _load_sound_schemes_store,
    _make_default_check_badge,
    _make_display_scale_preview_widget,
    _make_folder_dblclick_widget,
    _make_mp_option_icon,
    _make_play_triangle_icon,
    _make_sound_comm_icon,
    _make_sound_level_meter_widget,
    _make_sound_tree_glyph,
    _make_win7_action_entry,
    _make_win7_hw_cairo_icon,
    _materialize_sound_scheme_dir,
    _mouse_prefs_path,
    _parse_cur_blob_frames,
    _parse_pactl_devices,
    _parse_wpctl_status,
    _parse_wpctl_volume,
    _patch_desktop_autostart_state,
    _probe_mutter_display_config,
    _read_autostart_enabled,
    _read_json_dict,
    _read_live_mouse_state,
    _read_live_sound_state,
    _read_xcursor_surface,
    _resolve_cursor_surface,
    _resolve_dialog_translator,
    _resolve_draft_event_sound,
    _rgba_bytes_to_xcur_argb,
    _run_cmd,
    _sanitize_scheme_id,
    _save_cursor_schemes_store,
    _save_mouse_prefs,
    _save_sound_prefs,
    _save_sound_schemes_store,
    _schedule_debounced,
    _schema_has_key,
    _sound_prefs_path,
    _sound_scheme_display_name,
    _sound_schemes_path,
    _sound_search_roots,
    _split_audio_device_display,
    _startup_sound_desktop_path,
    _write_json_dict,
    _write_xcursor_binary,
    apply_decoupled_text_scale,
    apply_gio_mime_default,
    apply_sound_scheme,
    build_gdctl_scale_argv,
    cleanup_hardware_timers,
    collect_audio_state,
    collect_display_info,
    default_mouse_prefs,
    delete_custom_sound_scheme,
    describe_mime_type,
    detect_display_session_type,
    discover_cursor_themes,
    discover_sound_schemes,
    discover_sound_themes,
    double_click_ms_to_slider,
    enforce_integer_100_screen_scale,
    filter_mime_associations,
    find_desktop_file,
    find_sound_event_file,
    get_active_sound_scheme_id,
    get_active_sound_scheme_summary,
    get_effective_event_overrides,
    get_sound_communications_action,
    is_startup_sound_enabled,
    load_gsettings_schema,
    load_mime_extension_associations,
    make_kelvin_swatch,
    make_monitor_topology_widget,
    make_mouse_diagram_widget,
    materialize_custom_cursor_theme,
    parse_mime_globs2_text,
    play_sound_event_async,
    query_default_app_for_mime,
    query_gio_mime,
    resolve_curated_text_scale_meta,
    resolve_decoupled_text_scale,
    resolve_desktop_app_meta,
    resolve_sound_event_file,
    resolve_unified_display_scale,
    save_custom_sound_scheme,
    set_mutter_fractional_scaling_enabled,
    set_sound_communications_action,
    set_sound_event_override,
    slider_to_double_click_ms,
    snap_to_curated_text_scale,
)
from controlpanel.dialogs.mouse_dialog import (  # noqa: E402, F401
    Aero7MousePropertiesDialog,
    open_mouse_pointers_dialog,
    open_mouse_properties_dialog,
)
from controlpanel.dialogs.sound_dialog import (  # noqa: E402, F401
    Aero7SoundPropertiesDialog,
    open_sound_properties_dialog,
    open_sound_properties_from_personalize,
)
from controlpanel.pages.hardware_pages import (  # noqa: E402, F401
    Aero7FileAssociationsDialog,
    open_file_associations_dialog,
    rebuild_default_programs_page,
    rebuild_defaults_page,
    rebuild_display_page,
    rebuild_mouse_page,
    rebuild_sound_page,
)


def apply_unified_display_scale(
    target_scale: float,
    dinfo: Mapping[str, Any],
    iface_gs: Any,
    aero7_gs: Any,
) -> tuple[str, float]:
    """Forward Option A display scale application while honoring facade-level patches."""
    return _hw_backend.apply_unified_display_scale(
        target_scale,
        dinfo,
        iface_gs,
        aero7_gs,
        _which_fn=shutil.which,
        _build_argv_fn=build_gdctl_scale_argv,
        _run_cmd_fn=_run_cmd,
    )


def set_startup_sound_enabled(enabled: bool, *, scheme_id: str | None = None) -> bool:
    """Forward startup sound autostart writer while honoring facade-level patches."""
    return _hw_backend.set_startup_sound_enabled(
        enabled,
        scheme_id=scheme_id,
        _resolve_sound_fn=resolve_sound_event_file,
        _startup_path_fn=_startup_sound_desktop_path,
        _legacy_path_fn=_legacy_login_sound_desktop_path,
        _load_prefs_fn=_load_sound_prefs,
        _save_prefs_fn=_save_sound_prefs,
    )


def _ensure_hw_local_css() -> None:
    ensure_controlpanel_css()


def _ensure_mouse_props_css() -> None:
    ensure_controlpanel_css()
