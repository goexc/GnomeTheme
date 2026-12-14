"""Out-of-the-box Linux-native default gestures, apps, hot corners, and rub edges.

Aligns 1:1 with FEATURE_SPEC.md §4.2 and PROTOCOL_CONTRACTS.md Contract 4.2.
"""

from __future__ import annotations

from typing import Any

from .gesture_model import GestureDir, GestureModifier, TriggerButton
from .i18n import DEFAULT_LANGUAGE, normalize_language, tr

# Shorthand constants for readability
_R = int(TriggerButton.RIGHT)
_X1 = int(TriggerButton.X1)

_U = int(GestureDir.UP)
_RU = int(GestureDir.RIGHT_UP)
_RT = int(GestureDir.RIGHT)
_RD = int(GestureDir.RIGHT_DOWN)
_D = int(GestureDir.DOWN)
_LD = int(GestureDir.LEFT_DOWN)
_LT = int(GestureDir.LEFT)
_LU = int(GestureDir.LEFT_UP)

_MOD_NONE = int(GestureModifier.NONE)
_MOD_WUP = int(GestureModifier.WHEEL_UP)
_MOD_WDN = int(GestureModifier.WHEEL_DOWN)
_MOD_MID = int(GestureModifier.MIDDLE)
_MOD_LFT = int(GestureModifier.LEFT)


def _intent(
    intent_id: str,
    name: str,
    button: int,
    dirs: list[int],
    command: dict[str, Any],
    *,
    modifier: int = _MOD_NONE,
    execute_on_modifier: bool = False,
) -> dict[str, Any]:
    return {
        "id": intent_id,
        "name": name,
        "gesture": {
            "button": button,
            "dirs": list(dirs),
            "modifier": modifier,
        },
        "execute_on_modifier": execute_on_modifier,
        "command": command,
    }


def build_default_gestures(lang: str = DEFAULT_LANGUAGE) -> dict[str, Any]:
    """Generate the complete Linux-native default gestures.json schema v1."""
    loc = normalize_language(lang)
    t = lambda key: tr(key, loc)  # noqa: E731

    global_intents: list[dict[str, Any]] = [
        # --- Edit & Text ---
        _intent(
            "global-copy", t("preset.copy"), _R, [_U],
            {"type": "hotkey", "mods": ["ctrl"], "keys": ["C"]},
        ),
        _intent(
            "global-paste", t("preset.paste"), _R, [_D],
            {"type": "hotkey", "mods": ["ctrl"], "keys": ["V"]},
        ),
        _intent(
            "global-paste-enter", t("preset.paste_enter"), _R, [_D],
            {"type": "send_text", "text": "^v{enter}"},
            modifier=_MOD_LFT,
        ),
        _intent(
            "global-cut", t("preset.cut"), _R, [_U],
            {"type": "hotkey", "mods": ["ctrl"], "keys": ["X"]},
            modifier=_MOD_LFT,
            execute_on_modifier=True,
        ),
        _intent(
            "global-undo", t("preset.undo"), _R, [_D, _RT, _U, _RT, _D],
            {"type": "hotkey", "mods": ["ctrl"], "keys": ["Z"]},
        ),
        _intent(
            "global-backspace", t("preset.backspace"), _R, [_LT, _RT],
            {"type": "hotkey", "mods": [], "keys": ["BackSpace"]},
        ),
        _intent(
            "global-delete", t("preset.delete"), _R, [_LT, _RT, _LT, _RT],
            {"type": "hotkey", "mods": [], "keys": ["Delete"]},
        ),
        _intent(
            "global-enter", t("preset.enter"), _R, [_D, _RT, _D],
            {"type": "hotkey", "mods": [], "keys": ["Return"]},
        ),
        _intent(
            "global-web-search", t("preset.web_search"), _R, [_U, _D],
            {
                "type": "web_search",
                "engine_name": t("engine.bing"),
                "url_template": "https://www.bing.com/search?q={0}",
                "browser_cmd": "",
            },
        ),
        # --- Window & Desktop ---
        _intent(
            "global-maximize-restore", t("preset.maximize_restore"), _R, [_RU],
            {"type": "window_control", "op": "maximize_restore"},
        ),
        _intent(
            "global-minimize", t("preset.minimize"), _R, [_LD],
            {"type": "window_control", "op": "minimize"},
        ),
        _intent(
            "global-fullscreen", t("preset.fullscreen"), _R, [_RU],
            {"type": "hotkey", "mods": [], "keys": ["F11"]},
            modifier=_MOD_MID,
            execute_on_modifier=True,
        ),
        _intent(
            "global-close-tab-window", t("preset.close_tab_window"), _R, [_D, _RT],
            {"type": "hotkey", "mods": ["ctrl"], "keys": ["W"]},
        ),
        _intent(
            "global-quit-app", t("preset.quit_app"), _R, [_D, _LT],
            {"type": "hotkey", "mods": ["alt"], "keys": ["F4"]},
        ),
        _intent(
            "global-force-kill", t("preset.force_kill"), _R, [_D, _LT],
            {
                "type": "cmd",
                "code": f"# {t('preset.force_kill')}\nkill -9 \"$WG_PROCID\"",
                "show_window": False,
                "auto_working_dir": False,
            },
            modifier=_MOD_LFT,
        ),
        _intent(
            "global-toggle-top-most", t("preset.toggle_top_most"), _R, [_U, _RT, _U],
            {"type": "window_control", "op": "toggle_top_most"},
        ),
        _intent(
            "global-activities", t("preset.activities"), _R, [_LU],
            {"type": "hotkey", "mods": ["super"], "keys": []},
        ),
        _intent(
            "global-show-desktop", t("preset.show_desktop"), _R, [_RD],
            {"type": "hotkey", "mods": ["super"], "keys": ["D"]},
        ),
        _intent(
            "global-switch-last-window", t("preset.switch_last_window"), _R, [_RT, _D, _RT],
            {"type": "hotkey", "mods": ["alt"], "keys": ["Tab"]},
        ),
        _intent(
            "global-task-switcher-up", t("preset.task_switcher_up"), _R, [_RT, _D, _RT],
            {"type": "task_switcher"},
            modifier=_MOD_WUP,
            execute_on_modifier=True,
        ),
        _intent(
            "global-task-switcher-down", t("preset.task_switcher_down"), _R, [_RT, _D, _RT],
            {"type": "task_switcher"},
            modifier=_MOD_WDN,
            execute_on_modifier=True,
        ),
        _intent(
            "global-next-workspace", t("preset.next_workspace"), _X1, [_RT],
            {"type": "hotkey", "mods": ["ctrl", "alt"], "keys": ["Right"]},
        ),
        _intent(
            "global-prev-workspace", t("preset.prev_workspace"), _X1, [_LT],
            {"type": "hotkey", "mods": ["ctrl", "alt"], "keys": ["Left"]},
        ),
        # --- Navigation & Zoom ---
        _intent(
            "global-forward", t("preset.forward"), _R, [_RT],
            {"type": "hotkey", "mods": ["alt"], "keys": ["Right"]},
        ),
        _intent(
            "global-back", t("preset.back"), _R, [_LT],
            {"type": "hotkey", "mods": ["alt"], "keys": ["Left"]},
        ),
        _intent(
            "global-address-bar", t("preset.address_bar"), _R, [_RT, _U],
            {"type": "hotkey", "mods": ["ctrl"], "keys": ["L"]},
        ),
        _intent(
            "global-bookmark", t("preset.bookmark"), _R, [_RT, _U],
            {"type": "hotkey", "mods": ["ctrl"], "keys": ["D"]},
            modifier=_MOD_MID,
        ),
        _intent(
            "global-new-tab", t("preset.new_tab"), _R, [_RT, _D],
            {"type": "hotkey", "mods": ["ctrl"], "keys": ["T"]},
        ),
        _intent(
            "global-reopen-tab", t("preset.reopen_tab"), _R, [_RT, _D],
            {"type": "hotkey", "mods": ["ctrl", "shift"], "keys": ["T"]},
            modifier=_MOD_LFT,
            execute_on_modifier=True,
        ),
        _intent(
            "global-refresh", t("preset.refresh"), _R, [_LT, _U, _RT],
            {"type": "hotkey", "mods": [], "keys": ["F5"]},
        ),
        _intent(
            "global-hard-refresh", t("preset.hard_refresh"), _R, [_LT, _U, _RT],
            {"type": "hotkey", "mods": ["ctrl", "shift"], "keys": ["R"]},
            modifier=_MOD_LFT,
        ),
        _intent(
            "global-scroll-top", t("preset.scroll_top"), _R, [_LT, _U],
            {"type": "hotkey", "mods": [], "keys": ["Home"]},
        ),
        _intent(
            "global-scroll-bottom", t("preset.scroll_bottom"), _R, [_LT, _D],
            {"type": "hotkey", "mods": [], "keys": ["End"]},
        ),
        _intent(
            "global-prev-tab", t("preset.prev_tab"), _R, [],
            {"type": "hotkey", "mods": ["ctrl", "shift"], "keys": ["Tab"]},
            modifier=_MOD_WUP,
            execute_on_modifier=True,
        ),
        _intent(
            "global-next-tab", t("preset.next_tab"), _R, [],
            {"type": "hotkey", "mods": ["ctrl"], "keys": ["Tab"]},
            modifier=_MOD_WDN,
            execute_on_modifier=True,
        ),
        _intent(
            "global-quick-new-tab", t("preset.new_tab"), _R, [],
            {"type": "hotkey", "mods": ["ctrl"], "keys": ["T"]},
            modifier=_MOD_LFT,
            execute_on_modifier=True,
        ),
        _intent(
            "global-quick-close-tab", t("preset.close_tab"), _R, [],
            {"type": "hotkey", "mods": ["ctrl"], "keys": ["W"]},
            modifier=_MOD_MID,
            execute_on_modifier=True,
        ),
        _intent(
            "global-zoom-in", t("preset.zoom_in"), _R, [_U],
            {"type": "hotkey", "mods": ["ctrl"], "keys": ["Equal"]},
            modifier=_MOD_WUP,
            execute_on_modifier=True,
        ),
        _intent(
            "global-zoom-out", t("preset.zoom_out"), _R, [_U],
            {"type": "hotkey", "mods": ["ctrl"], "keys": ["Minus"]},
            modifier=_MOD_WDN,
            execute_on_modifier=True,
        ),
        _intent(
            "global-zoom-reset", t("preset.zoom_reset"), _R, [_U],
            {"type": "hotkey", "mods": ["ctrl"], "keys": ["0"]},
            modifier=_MOD_MID,
            execute_on_modifier=True,
        ),
        # --- Media & Volume ---
        _intent(
            "global-mute-toggle", t("preset.mute_toggle"), _R, [_U, _RT, _D],
            {"type": "audio_volume", "delta": 4},
        ),
        _intent(
            "global-volume-up", t("preset.volume_up"), _R, [_U, _RT, _D],
            {"type": "audio_volume", "delta": 4},
            modifier=_MOD_WUP,
            execute_on_modifier=True,
        ),
        _intent(
            "global-volume-down", t("preset.volume_down"), _R, [_U, _RT, _D],
            {"type": "audio_volume", "delta": 4},
            modifier=_MOD_WDN,
            execute_on_modifier=True,
        ),
        _intent(
            "global-media-play-pause", t("preset.media_play_pause"), _R, [_D, _RT, _U, _RT],
            {"type": "hotkey", "mods": [], "keys": ["XF86AudioPlay"]},
            modifier=_MOD_MID,
            execute_on_modifier=True,
        ),
        _intent(
            "global-media-prev", t("preset.media_prev"), _R, [_D, _RT, _U, _RT],
            {"type": "hotkey", "mods": [], "keys": ["XF86AudioPrev"]},
            modifier=_MOD_WUP,
            execute_on_modifier=True,
        ),
        _intent(
            "global-media-next", t("preset.media_next"), _R, [_D, _RT, _U, _RT],
            {"type": "hotkey", "mods": [], "keys": ["XF86AudioNext"]},
            modifier=_MOD_WDN,
            execute_on_modifier=True,
        ),
    ]

    apps: list[dict[str, Any]] = [
        {
            "id": "app-ptyxis",
            "name": t("preset.app.ptyxis"),
            "icon_name": "org.gnome.Ptyxis",
            "match": {
                "app_id": "org.gnome.Ptyxis",
                "wm_class": "ptyxis",
                "exe_path": "",
            },
            "enabled": True,
            "inherit_global": True,
            "intents": [
                _intent(
                    "ptyxis-copy", t("preset.app.term_copy"), _R, [_U],
                    {"type": "hotkey", "mods": ["ctrl", "shift"], "keys": ["C"]},
                ),
                _intent(
                    "ptyxis-paste", t("preset.app.term_paste"), _R, [_D],
                    {"type": "hotkey", "mods": ["ctrl", "shift"], "keys": ["V"]},
                ),
            ],
        },
        {
            "id": "app-gnome-terminal",
            "name": t("preset.app.gnome_terminal"),
            "icon_name": "org.gnome.Terminal",
            "match": {
                "app_id": "org.gnome.Terminal",
                "wm_class": "gnome-terminal-server",
                "exe_path": "",
            },
            "enabled": True,
            "inherit_global": True,
            "intents": [
                _intent(
                    "gnome-term-copy", t("preset.app.term_copy"), _R, [_U],
                    {"type": "hotkey", "mods": ["ctrl", "shift"], "keys": ["C"]},
                ),
                _intent(
                    "gnome-term-paste", t("preset.app.term_paste"), _R, [_D],
                    {"type": "hotkey", "mods": ["ctrl", "shift"], "keys": ["V"]},
                ),
            ],
        },
        {
            "id": "app-nautilus",
            "name": t("preset.app.nautilus"),
            "icon_name": "org.gnome.Nautilus",
            "match": {
                "app_id": "org.gnome.Nautilus",
                "wm_class": "org.gnome.Nautilus",
                "exe_path": "",
            },
            "enabled": True,
            "inherit_global": True,
            "intents": [
                _intent(
                    "nautilus-new-window", t("preset.app.new_window"), _R, [_RT, _D],
                    {"type": "hotkey", "mods": ["ctrl"], "keys": ["N"]},
                ),
                _intent(
                    "nautilus-rename", t("preset.app.rename"), _R, [_U, _RT],
                    {"type": "hotkey", "mods": [], "keys": ["F2"]},
                ),
            ],
        },
    ]

    hot_corners: dict[str, dict[str, Any]] = {
        "left_bottom": {"type": "hotkey", "mods": ["super"], "keys": []},
        "left_top": {"type": "hotkey", "mods": ["alt"], "keys": ["Tab"]},
        "right_top": {"type": "hotkey", "mods": ["super"], "keys": ["Tab"]},
        "right_bottom": {"type": "hotkey", "mods": ["super"], "keys": ["D"]},
    }

    rub_edges: dict[str, dict[str, Any]] = {
        "left": {
            "type": "cmd",
            "code": f"# {t('preset.edge.settings')}\ngnome-control-center",
            "show_window": False,
            "auto_working_dir": False,
        },
        "top": {
            "type": "cmd",
            "code": f"# {t('preset.edge.lock_screen')}\nloginctl lock-session",
            "show_window": False,
            "auto_working_dir": False,
        },
        "right": {
            "type": "cmd",
            "code": f"# {t('preset.edge.system_monitor')}\ngnome-system-monitor",
            "show_window": False,
            "auto_working_dir": False,
        },
        "bottom": {"type": "do_nothing"},
    }

    return {
        "schema_version": 1,
        "global": {
            "enabled": True,
            "intents": global_intents,
        },
        "apps": apps,
        "hot_corners": hot_corners,
        "rub_edges": rub_edges,
    }
