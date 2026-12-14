"""Table-driven PotPlayer keyboard shortcut registry and key-event dispatcher."""

from __future__ import annotations

from typing import Any, Callable, Optional

from PySide6.QtCore import Qt

from ..core.constants import SPEED_STEP

ActionHandler = Callable[[Any], None]


def _named_key_map() -> dict[str, Qt.Key]:
    mapping: dict[str, Qt.Key] = {
        "SPACE": Qt.Key.Key_Space,
        "ESC": Qt.Key.Key_Escape,
        "ESCAPE": Qt.Key.Key_Escape,
        "TAB": Qt.Key.Key_Tab,
        "RETURN": Qt.Key.Key_Return,
        "ENTER": Qt.Key.Key_Return,
        "PAUSE": Qt.Key.Key_Pause,
        "BACKSPACE": Qt.Key.Key_Backspace,
        "DELETE": Qt.Key.Key_Delete,
        "DEL": Qt.Key.Key_Delete,
        "INSERT": Qt.Key.Key_Insert,
        "INS": Qt.Key.Key_Insert,
        "HOME": Qt.Key.Key_Home,
        "END": Qt.Key.Key_End,
        "PGUP": Qt.Key.Key_PageUp,
        "PAGEUP": Qt.Key.Key_PageUp,
        "PGDN": Qt.Key.Key_PageDown,
        "PGDOWN": Qt.Key.Key_PageDown,
        "PAGEDOWN": Qt.Key.Key_PageDown,
        "LEFT": Qt.Key.Key_Left,
        "RIGHT": Qt.Key.Key_Right,
        "UP": Qt.Key.Key_Up,
        "DOWN": Qt.Key.Key_Down,
    }
    for n in range(1, 25):
        k = getattr(Qt.Key, f"Key_F{n}", None)
        if k is not None:
            mapping[f"F{n}"] = k
    for ch in "ABCDEFGHIJKLMNOPQRSTUVWXYZ":
        k = getattr(Qt.Key, f"Key_{ch}", None)
        if k is not None:
            mapping[ch] = k
    for d in "0123456789":
        k = getattr(Qt.Key, f"Key_{d}", None)
        if k is not None:
            mapping[d] = k
    return mapping


def parse_shortcut_spec(spec: str) -> Optional[tuple[Qt.Key, bool, bool, bool]]:
    """Parse a human key sequence like 'F12' or 'Ctrl+Shift+B' into (Qt.Key, ctrl, shift, alt)."""
    if not spec or not spec.strip():
        return None
    parts = [p.strip().upper() for p in spec.replace(" ", "").split("+") if p.strip()]
    if not parts:
        return None
    ctrl = False
    shift = False
    alt = False
    key_token = ""
    for part in parts:
        if part in ("CTRL", "CONTROL"):
            ctrl = True
        elif part == "SHIFT":
            shift = True
        elif part == "ALT":
            alt = True
        else:
            key_token = part
    if not key_token:
        return None
    qt_key = _named_key_map().get(key_token)
    if qt_key is None:
        return None
    return (qt_key, ctrl, shift, alt)


class ShortcutDispatcher:
    """Declarative table-driven dispatcher for authentic PotPlayer keyboard shortcuts."""

    def __init__(self, window: Any, boss_key: str = "F12") -> None:
        self._win = window
        self._boss_spec: str = boss_key or "F12"
        self._boss_binding: tuple[Qt.Key, bool, bool, bool] = (
            parse_shortcut_spec(self._boss_spec) or (Qt.Key.Key_F12, False, False, False)
        )
        self._keypad_table: dict[tuple[Qt.Key, bool], ActionHandler] = self._build_keypad_table()
        self._modified_table: dict[tuple[Qt.Key, bool, bool, bool], ActionHandler] = self._build_modified_table()
        self._single_key_table: dict[Qt.Key, ActionHandler] = self._build_single_key_table()

    @property
    def boss_key_label(self) -> str:
        return self._boss_spec

    def set_boss_key(self, spec: str) -> None:
        cleaned = (spec or "F12").strip() or "F12"
        parsed = parse_shortcut_spec(cleaned)
        if parsed is not None:
            self._boss_spec = cleaned
            self._boss_binding = parsed
        else:
            self._boss_spec = "F12"
            self._boss_binding = (Qt.Key.Key_F12, False, False, False)

    @staticmethod
    def _build_keypad_table() -> dict[tuple[Qt.Key, bool], ActionHandler]:
        return {
            (Qt.Key.Key_5, False): lambda w: w.reset_panscan(),
            (Qt.Key.Key_5, True): lambda w: w.reset_panscan(),
            # Ctrl + Numpad: pan offset
            (Qt.Key.Key_8, True): lambda w: w.adjust_panscan(dpy=-0.04),
            (Qt.Key.Key_2, True): lambda w: w.adjust_panscan(dpy=0.04),
            (Qt.Key.Key_4, True): lambda w: w.adjust_panscan(dpx=-0.04),
            (Qt.Key.Key_6, True): lambda w: w.adjust_panscan(dpx=0.04),
            # Plain Numpad: zoom & stretch
            (Qt.Key.Key_9, False): lambda w: w.adjust_panscan(dzoom=0.08),
            (Qt.Key.Key_1, False): lambda w: w.adjust_panscan(dzoom=-0.08),
            (Qt.Key.Key_8, False): lambda w: w.adjust_panscan(dsy=0.05),
            (Qt.Key.Key_2, False): lambda w: w.adjust_panscan(dsy=-0.05),
            (Qt.Key.Key_6, False): lambda w: w.adjust_panscan(dsx=0.05),
            (Qt.Key.Key_4, False): lambda w: w.adjust_panscan(dsx=-0.05),
        }

    @staticmethod
    def _build_modified_table() -> dict[tuple[Qt.Key, bool, bool, bool], ActionHandler]:
        # Key tuple: (Qt.Key, ctrl, shift, alt)
        return {
            # Fullscreen & Borderless
            (Qt.Key.Key_Return, False, False, False): lambda w: w.toggle_fullscreen(),
            (Qt.Key.Key_Enter, False, False, False): lambda w: w.toggle_fullscreen(),
            (Qt.Key.Key_Return, False, False, True): lambda w: w.toggle_fullscreen(),
            (Qt.Key.Key_Enter, False, False, True): lambda w: w.toggle_fullscreen(),
            (Qt.Key.Key_Return, False, True, False): lambda w: w.toggle_borderless_mode(),
            (Qt.Key.Key_Enter, False, True, False): lambda w: w.toggle_borderless_mode(),
            # File / Info / Capture (Ctrl / Alt)
            (Qt.Key.Key_O, True, False, False): lambda w: w.dialog_open_files(),
            (Qt.Key.Key_U, True, False, False): lambda w: w.dialog_open_url(),
            (Qt.Key.Key_F1, True, False, False): lambda w: w.show_media_info_dialog(),
            (Qt.Key.Key_E, True, False, True): lambda w: w.capture_frame(include_subtitles=True),
            (Qt.Key.Key_E, True, False, False): lambda w: w.capture_frame(include_subtitles=False),
            (Qt.Key.Key_C, True, False, False): lambda w: w.copy_frame_to_clipboard(),
            (Qt.Key.Key_N, False, False, True): lambda w: w.create_storyboard(),
            # Window Always-on-Top
            (Qt.Key.Key_T, True, False, False): lambda w: w.cycle_always_on_top(),
            # Subtitle & Track Alt combos
            (Qt.Key.Key_O, False, False, True): lambda w: w.dialog_load_subtitle(),
            (Qt.Key.Key_H, False, False, True): lambda w: w.toggle_subtitles(),
            (Qt.Key.Key_L, False, False, True): lambda w: w.cycle_track("sub"),
            (Qt.Key.Key_A, False, False, True): lambda w: w.cycle_track("audio"),
            (Qt.Key.Key_K, False, False, True): lambda w: w._rotate_video_90(),
            (Qt.Key.Key_PageUp, False, False, True): lambda w: w._adjust_sub_scale(0.1),
            (Qt.Key.Key_PageDown, False, False, True): lambda w: w._adjust_sub_scale(-0.1),
            (Qt.Key.Key_Up, False, False, True): lambda w: w._adjust_sub_pos(-2),
            (Qt.Key.Key_Down, False, False, True): lambda w: w._adjust_sub_pos(2),
            # Audio DSP & Sync Shift combos
            (Qt.Key.Key_E, False, True, False): lambda w: w._toggle_audio_eq(),
            (Qt.Key.Key_N, False, True, False): lambda w: w._toggle_normalizer(),
            (Qt.Key.Key_Less, False, True, False): lambda w: w.adjust_audio_sync(-50),
            (Qt.Key.Key_Comma, False, True, False): lambda w: w.adjust_audio_sync(-50),
            (Qt.Key.Key_Greater, False, True, False): lambda w: w.adjust_audio_sync(50),
            (Qt.Key.Key_Period, False, True, False): lambda w: w.adjust_audio_sync(50),
            (Qt.Key.Key_Question, False, True, False): lambda w: w.adjust_audio_sync(None),
            (Qt.Key.Key_Slash, False, True, False): lambda w: w.adjust_audio_sync(None),
        }

    @staticmethod
    def _build_single_key_table() -> dict[Qt.Key, ActionHandler]:
        return {
            # Panels / Transport
            Qt.Key.Key_F2: lambda w: w.dialog_open_folder(),
            Qt.Key.Key_F4: lambda w: w.stop_playback(),
            Qt.Key.Key_F5: lambda w: w.show_preferences_dialog(),
            Qt.Key.Key_F6: lambda w: w.toggle_playlist_panel(),
            Qt.Key.Key_F7: lambda w: w.toggle_control_panel(),
            Qt.Key.Key_Tab: lambda w: w.toggle_stats_overlay(),
            Qt.Key.Key_Space: lambda w: w.toggle_play_pause(),
            Qt.Key.Key_PageUp: lambda w: w.play_previous(),
            Qt.Key.Key_PageDown: lambda w: w.play_next(),
            Qt.Key.Key_Up: lambda w: w.adjust_volume(int(w.cfg.get("audio.volume_step", 5))),
            Qt.Key.Key_Down: lambda w: w.adjust_volume(-int(w.cfg.get("audio.volume_step", 5))),
            # Playback frame / speed / A-B / bookmarks
            Qt.Key.Key_D: lambda w: w.frame_step_backward(),
            Qt.Key.Key_F: lambda w: w.frame_step_forward(),
            Qt.Key.Key_G: lambda w: w.dialog_jump_to_time(),
            Qt.Key.Key_Z: lambda w: w.toggle_speed_reset(),
            Qt.Key.Key_X: lambda w: w.adjust_speed(-SPEED_STEP),
            Qt.Key.Key_C: lambda w: w.adjust_speed(SPEED_STEP),
            Qt.Key.Key_BracketLeft: lambda w: w.set_ab_point_a(),
            Qt.Key.Key_BracketRight: lambda w: w.set_ab_point_b(),
            Qt.Key.Key_Backslash: lambda w: w.clear_ab_loop(),
            Qt.Key.Key_P: lambda w: w.add_bookmark_now(),
            Qt.Key.Key_H: lambda w: w.show_bookmark_manager(),
            # Audio & Subtitle sync
            Qt.Key.Key_M: lambda w: w.toggle_mute(),
            Qt.Key.Key_Comma: lambda w: w.adjust_subtitle_sync(-0.5),
            Qt.Key.Key_Period: lambda w: w.adjust_subtitle_sync(0.5),
            Qt.Key.Key_Slash: lambda w: w.adjust_subtitle_sync(None),
            # Video color controls (Q/W/E/R/T/Y/U/I/O)
            Qt.Key.Key_Q: lambda w: w.reset_video_color(),
            Qt.Key.Key_W: lambda w: w.adjust_video_color("brightness", -3),
            Qt.Key.Key_E: lambda w: w.adjust_video_color("brightness", 3),
            Qt.Key.Key_R: lambda w: w.adjust_video_color("contrast", -3),
            Qt.Key.Key_T: lambda w: w.adjust_video_color("contrast", 3),
            Qt.Key.Key_Y: lambda w: w.adjust_video_color("saturation", -3),
            Qt.Key.Key_U: lambda w: w.adjust_video_color("saturation", 3),
            Qt.Key.Key_I: lambda w: w.adjust_video_color("hue", -3),
            Qt.Key.Key_O: lambda w: w.adjust_video_color("hue", 3),
            # Window size presets 1/2/3/4
            Qt.Key.Key_1: lambda w: w.resize_to_video_scale(0.5),
            Qt.Key.Key_2: lambda w: w.resize_to_video_scale(1.0),
            Qt.Key.Key_3: lambda w: w.resize_to_video_scale(1.5),
            Qt.Key.Key_4: lambda w: w.resize_to_video_scale(2.0),
        }

    def _seek_step_for_mods(self, ctrl: bool, shift: bool, alt: bool) -> float:
        if alt:
            return float(self._win.cfg.get("playback.seek_extra", 300.0))
        if shift:
            return float(self._win.cfg.get("playback.seek_long", 60.0))
        if ctrl:
            return float(self._win.cfg.get("playback.seek_medium", 30.0))
        return float(self._win.cfg.get("playback.seek_short", 5.0))

    def dispatch_key(
        self,
        key: Qt.Key | int,
        *,
        ctrl: bool = False,
        shift: bool = False,
        alt: bool = False,
        keypad: bool = False,
    ) -> bool:
        """Dispatch a normalized key press; returns True when consumed."""
        win = self._win

        # Escape exits fullscreen or mini mode
        if key == Qt.Key.Key_Escape and (win.isFullScreen() or win._is_mini):
            win._exit_immersive_mode()
            return True

        # Dynamic Boss Key binding (configurable via general.boss_key)
        if (key, ctrl, shift, alt) == self._boss_binding:
            win.trigger_boss_key()
            return True

        # Numpad Pan & Scan
        if keypad:
            kp_handler = self._keypad_table.get((key, ctrl))
            if kp_handler is not None:
                kp_handler(win)
                return True

        # Multi-tier Left / Right seeking
        if key == Qt.Key.Key_Left:
            win.seek_relative(-self._seek_step_for_mods(ctrl, shift, alt))
            return True
        if key == Qt.Key.Key_Right:
            win.seek_relative(self._seek_step_for_mods(ctrl, shift, alt))
            return True

        # Exact modified binding lookup
        mod_handler = self._modified_table.get((key, ctrl, shift, alt))
        if mod_handler is not None:
            mod_handler(win)
            return True

        # Unmodified single-key binding lookup
        if not (ctrl or shift or alt):
            single_handler = self._single_key_table.get(key)
            if single_handler is not None:
                single_handler(win)
                return True

        return False

    def dispatch(self, event) -> bool:
        """Dispatch a Qt QKeyEvent; returns True if handled."""
        mods = event.modifiers()
        return self.dispatch_key(
            event.key(),
            ctrl=bool(mods & Qt.KeyboardModifier.ControlModifier),
            shift=bool(mods & Qt.KeyboardModifier.ShiftModifier),
            alt=bool(mods & Qt.KeyboardModifier.AltModifier),
            keypad=bool(mods & Qt.KeyboardModifier.KeypadModifier),
        )
