"""Linux evdev KEY_* table and WGestures SendText lexer.

Zero third-party dependencies. All key codes follow Linux <linux/input-event-codes.h>.
"""

from __future__ import annotations

from dataclasses import dataclass
import re
from typing import Any

# Standard Linux evdev KEY_* codes (<linux/input-event-codes.h>)
KEY_ESC = 1
KEY_1 = 2
KEY_2 = 3
KEY_3 = 4
KEY_4 = 5
KEY_5 = 6
KEY_6 = 7
KEY_7 = 8
KEY_8 = 9
KEY_9 = 10
KEY_0 = 11
KEY_MINUS = 12
KEY_EQUAL = 13
KEY_BACKSPACE = 14
KEY_TAB = 15
KEY_Q = 16
KEY_W = 17
KEY_E = 18
KEY_R = 19
KEY_T = 20
KEY_Y = 21
KEY_U = 22
KEY_I = 23
KEY_O = 24
KEY_P = 25
KEY_LEFTBRACE = 26
KEY_RIGHTBRACE = 27
KEY_ENTER = 28
KEY_LEFTCTRL = 29
KEY_A = 30
KEY_S = 31
KEY_D = 32
KEY_F = 33
KEY_G = 34
KEY_H = 35
KEY_J = 36
KEY_K = 37
KEY_L = 38
KEY_SEMICOLON = 39
KEY_APOSTROPHE = 40
KEY_GRAVE = 41
KEY_LEFTSHIFT = 42
KEY_BACKSLASH = 43
KEY_Z = 44
KEY_X = 45
KEY_C = 46
KEY_V = 47
KEY_B = 48
KEY_N = 49
KEY_M = 50
KEY_COMMA = 51
KEY_DOT = 52
KEY_SLASH = 53
KEY_RIGHTSHIFT = 54
KEY_KPASTERISK = 55
KEY_LEFTALT = 56
KEY_SPACE = 57
KEY_CAPSLOCK = 58
KEY_F1 = 59
KEY_F2 = 60
KEY_F3 = 61
KEY_F4 = 62
KEY_F5 = 63
KEY_F6 = 64
KEY_F7 = 65
KEY_F8 = 66
KEY_F9 = 67
KEY_F10 = 68
KEY_NUMLOCK = 69
KEY_SCROLLLOCK = 70
KEY_KP7 = 71
KEY_KP8 = 72
KEY_KP9 = 73
KEY_KPMINUS = 74
KEY_KP4 = 75
KEY_KP5 = 76
KEY_KP6 = 77
KEY_KPPLUS = 78
KEY_KP1 = 79
KEY_KP2 = 80
KEY_KP3 = 81
KEY_KP0 = 82
KEY_KPDOT = 83
KEY_F11 = 87
KEY_F12 = 88
KEY_KPENTER = 96
KEY_RIGHTCTRL = 97
KEY_KPSLASH = 98
KEY_SYSRQ = 99
KEY_RIGHTALT = 100
KEY_HOME = 102
KEY_UP = 103
KEY_PAGEUP = 104
KEY_LEFT = 105
KEY_RIGHT = 106
KEY_END = 107
KEY_DOWN = 108
KEY_PAGEDOWN = 109
KEY_INSERT = 110
KEY_DELETE = 111
KEY_MUTE = 113
KEY_VOLUMEDOWN = 114
KEY_VOLUMEUP = 115
KEY_POWER = 116
KEY_PAUSE = 119
KEY_LEFTMETA = 125
KEY_RIGHTMETA = 126
KEY_COMPOSE = 127
KEY_CALC = 140
KEY_MAIL = 155
KEY_BACK = 158
KEY_FORWARD = 159
KEY_NEXTSONG = 163
KEY_PLAYPAUSE = 164
KEY_PREVIOUSSONG = 165
KEY_STOPCD = 166
KEY_HOMEPAGE = 172
KEY_REFRESH = 173
KEY_SEARCH = 217
KEY_BRIGHTNESSDOWN = 224
KEY_BRIGHTNESSUP = 225

MODIFIER_NAME_TO_CODE: dict[str, int] = {
    "ctrl": KEY_LEFTCTRL,
    "control": KEY_LEFTCTRL,
    "lctrl": KEY_LEFTCTRL,
    "control_l": KEY_LEFTCTRL,
    "rctrl": KEY_RIGHTCTRL,
    "control_r": KEY_RIGHTCTRL,
    "shift": KEY_LEFTSHIFT,
    "lshift": KEY_LEFTSHIFT,
    "shift_l": KEY_LEFTSHIFT,
    "rshift": KEY_RIGHTSHIFT,
    "shift_r": KEY_RIGHTSHIFT,
    "alt": KEY_LEFTALT,
    "lalt": KEY_LEFTALT,
    "alt_l": KEY_LEFTALT,
    "ralt": KEY_RIGHTALT,
    "alt_r": KEY_RIGHTALT,
    "super": KEY_LEFTMETA,
    "meta": KEY_LEFTMETA,
    "win": KEY_LEFTMETA,
    "lwin": KEY_LEFTMETA,
    "super_l": KEY_LEFTMETA,
    "meta_l": KEY_LEFTMETA,
    "rsuper": KEY_RIGHTMETA,
    "rwin": KEY_RIGHTMETA,
    "super_r": KEY_RIGHTMETA,
    "meta_r": KEY_RIGHTMETA,
}

KEY_NAME_TO_CODE: dict[str, int] = {
    # Letters
    "a": KEY_A, "b": KEY_B, "c": KEY_C, "d": KEY_D, "e": KEY_E,
    "f": KEY_F, "g": KEY_G, "h": KEY_H, "i": KEY_I, "j": KEY_J,
    "k": KEY_K, "l": KEY_L, "m": KEY_M, "n": KEY_N, "o": KEY_O,
    "p": KEY_P, "q": KEY_Q, "r": KEY_R, "s": KEY_S, "t": KEY_T,
    "u": KEY_U, "v": KEY_V, "w": KEY_W, "x": KEY_X, "y": KEY_Y,
    "z": KEY_Z,
    # Digits
    "0": KEY_0, "1": KEY_1, "2": KEY_2, "3": KEY_3, "4": KEY_4,
    "5": KEY_5, "6": KEY_6, "7": KEY_7, "8": KEY_8, "9": KEY_9,
    # Function keys
    "f1": KEY_F1, "f2": KEY_F2, "f3": KEY_F3, "f4": KEY_F4,
    "f5": KEY_F5, "f6": KEY_F6, "f7": KEY_F7, "f8": KEY_F8,
    "f9": KEY_F9, "f10": KEY_F10, "f11": KEY_F11, "f12": KEY_F12,
    # Control & navigation
    "esc": KEY_ESC, "escape": KEY_ESC,
    "enter": KEY_ENTER, "return": KEY_ENTER, "cr": KEY_ENTER,
    "tab": KEY_TAB, "iso_left_tab": KEY_TAB,
    "space": KEY_SPACE, " ": KEY_SPACE,
    "backspace": KEY_BACKSPACE, "bs": KEY_BACKSPACE, "bksp": KEY_BACKSPACE,
    "delete": KEY_DELETE, "del": KEY_DELETE,
    "insert": KEY_INSERT, "ins": KEY_INSERT,
    "up": KEY_UP, "down": KEY_DOWN, "left": KEY_LEFT, "right": KEY_RIGHT,
    "home": KEY_HOME, "end": KEY_END,
    "pgup": KEY_PAGEUP, "pageup": KEY_PAGEUP, "page_up": KEY_PAGEUP, "prior": KEY_PAGEUP,
    "pgdn": KEY_PAGEDOWN, "pagedown": KEY_PAGEDOWN, "page_down": KEY_PAGEDOWN, "next": KEY_PAGEDOWN,
    "capslock": KEY_CAPSLOCK, "caps_lock": KEY_CAPSLOCK,
    "numlock": KEY_NUMLOCK, "num_lock": KEY_NUMLOCK,
    "scrolllock": KEY_SCROLLLOCK, "scroll_lock": KEY_SCROLLLOCK,
    "print": KEY_SYSRQ, "printscreen": KEY_SYSRQ, "prtsc": KEY_SYSRQ, "sysrq": KEY_SYSRQ,
    "pause": KEY_PAUSE, "break": KEY_PAUSE,
    "menu": KEY_COMPOSE, "apps": KEY_COMPOSE, "compose": KEY_COMPOSE,
    # Punctuation
    "minus": KEY_MINUS, "-": KEY_MINUS,
    "equal": KEY_EQUAL, "=": KEY_EQUAL, "plus": KEY_EQUAL,
    "bracketleft": KEY_LEFTBRACE, "leftbrace": KEY_LEFTBRACE, "[": KEY_LEFTBRACE,
    "bracketright": KEY_RIGHTBRACE, "rightbrace": KEY_RIGHTBRACE, "]": KEY_RIGHTBRACE,
    "semicolon": KEY_SEMICOLON, ";": KEY_SEMICOLON,
    "apostrophe": KEY_APOSTROPHE, "quote": KEY_APOSTROPHE, "'": KEY_APOSTROPHE,
    "grave": KEY_GRAVE, "backquote": KEY_GRAVE, "`": KEY_GRAVE,
    "backslash": KEY_BACKSLASH, "\\": KEY_BACKSLASH,
    "comma": KEY_COMMA, ",": KEY_COMMA,
    "period": KEY_DOT, "dot": KEY_DOT, ".": KEY_DOT,
    "slash": KEY_SLASH, "/": KEY_SLASH,
    # Numpad
    "kp_0": KEY_KP0, "kp_1": KEY_KP1, "kp_2": KEY_KP2, "kp_3": KEY_KP3,
    "kp_4": KEY_KP4, "kp_5": KEY_KP5, "kp_6": KEY_KP6, "kp_7": KEY_KP7,
    "kp_8": KEY_KP8, "kp_9": KEY_KP9,
    "kp_add": KEY_KPPLUS, "kp_subtract": KEY_KPMINUS,
    "kp_multiply": KEY_KPASTERISK, "kp_divide": KEY_KPSLASH,
    "kp_enter": KEY_KPENTER, "kp_decimal": KEY_KPDOT,
    # XF86 / Media keys
    "xf86audioplay": KEY_PLAYPAUSE,
    "xf86audiopause": KEY_PLAYPAUSE,
    "playpause": KEY_PLAYPAUSE,
    "xf86audioprev": KEY_PREVIOUSSONG,
    "mediaprev": KEY_PREVIOUSSONG,
    "xf86audionext": KEY_NEXTSONG,
    "medianext": KEY_NEXTSONG,
    "xf86audiostop": KEY_STOPCD,
    "mediastop": KEY_STOPCD,
    "xf86audiomute": KEY_MUTE,
    "xf86audioraisevolume": KEY_VOLUMEUP,
    "xf86audiolowervolume": KEY_VOLUMEDOWN,
    "xf86back": KEY_BACK,
    "xf86forward": KEY_FORWARD,
    "xf86refresh": KEY_REFRESH,
    "xf86calculator": KEY_CALC,
    "xf86mail": KEY_MAIL,
    "xf86homepage": KEY_HOMEPAGE,
    "xf86search": KEY_SEARCH,
    "xf86monbrightnessdown": KEY_BRIGHTNESSDOWN,
    "xf86monbrightnessup": KEY_BRIGHTNESSUP,
    # Modifiers also accepted as keys
    **MODIFIER_NAME_TO_CODE,
}

# Printable US-QWERTY ASCII -> (evdev_code, needs_shift)
ASCII_TO_KEY: dict[str, tuple[int, bool]] = {
    "a": (KEY_A, False), "b": (KEY_B, False), "c": (KEY_C, False),
    "d": (KEY_D, False), "e": (KEY_E, False), "f": (KEY_F, False),
    "g": (KEY_G, False), "h": (KEY_H, False), "i": (KEY_I, False),
    "j": (KEY_J, False), "k": (KEY_K, False), "l": (KEY_L, False),
    "m": (KEY_M, False), "n": (KEY_N, False), "o": (KEY_O, False),
    "p": (KEY_P, False), "q": (KEY_Q, False), "r": (KEY_R, False),
    "s": (KEY_S, False), "t": (KEY_T, False), "u": (KEY_U, False),
    "v": (KEY_V, False), "w": (KEY_W, False), "x": (KEY_X, False),
    "y": (KEY_Y, False), "z": (KEY_Z, False),
    "A": (KEY_A, True), "B": (KEY_B, True), "C": (KEY_C, True),
    "D": (KEY_D, True), "E": (KEY_E, True), "F": (KEY_F, True),
    "G": (KEY_G, True), "H": (KEY_H, True), "I": (KEY_I, True),
    "J": (KEY_J, True), "K": (KEY_K, True), "L": (KEY_L, True),
    "M": (KEY_M, True), "N": (KEY_N, True), "O": (KEY_O, True),
    "P": (KEY_P, True), "Q": (KEY_Q, True), "R": (KEY_R, True),
    "S": (KEY_S, True), "T": (KEY_T, True), "U": (KEY_U, True),
    "V": (KEY_V, True), "W": (KEY_W, True), "X": (KEY_X, True),
    "Y": (KEY_Y, True), "Z": (KEY_Z, True),
    "1": (KEY_1, False), "2": (KEY_2, False), "3": (KEY_3, False),
    "4": (KEY_4, False), "5": (KEY_5, False), "6": (KEY_6, False),
    "7": (KEY_7, False), "8": (KEY_8, False), "9": (KEY_9, False),
    "0": (KEY_0, False),
    "!": (KEY_1, True), "@": (KEY_2, True), "#": (KEY_3, True),
    "$": (KEY_4, True), "%": (KEY_5, True), "^": (KEY_6, True),
    "&": (KEY_7, True), "*": (KEY_8, True), "(": (KEY_9, True),
    ")": (KEY_0, True),
    "-": (KEY_MINUS, False), "_": (KEY_MINUS, True),
    "=": (KEY_EQUAL, False), "+": (KEY_EQUAL, True),
    "[": (KEY_LEFTBRACE, False), "{": (KEY_LEFTBRACE, True),
    "]": (KEY_RIGHTBRACE, False), "}": (KEY_RIGHTBRACE, True),
    "\\": (KEY_BACKSLASH, False), "|": (KEY_BACKSLASH, True),
    ";": (KEY_SEMICOLON, False), ":": (KEY_SEMICOLON, True),
    "'": (KEY_APOSTROPHE, False), '"': (KEY_APOSTROPHE, True),
    "`": (KEY_GRAVE, False), "~": (KEY_GRAVE, True),
    ",": (KEY_COMMA, False), "<": (KEY_COMMA, True),
    ".": (KEY_DOT, False), ">": (KEY_DOT, True),
    "/": (KEY_SLASH, False), "?": (KEY_SLASH, True),
    " ": (KEY_SPACE, False),
    "\t": (KEY_TAB, False),
    "\n": (KEY_ENTER, False),
}

MOD_PREFIX_TO_CODE: dict[str, int] = {
    "^": KEY_LEFTCTRL,
    "+": KEY_LEFTSHIFT,
    "%": KEY_LEFTALT,
}

_SLEEP_RE = re.compile(r"^sleep\s+(\d+)$", re.IGNORECASE)
_REPEAT_RE = re.compile(r"^([^\s]+)\s+(\d+)$")


def resolve_modifier_code(name: str) -> int | None:
    """Resolve a modifier name (ctrl/shift/alt/super) to its evdev KEY_* code."""
    return MODIFIER_NAME_TO_CODE.get(name.strip().lower())


def resolve_key_code(name: str) -> int | None:
    """Resolve a key name (e.g. 'C', 'BackSpace', 'XF86AudioPlay') to its evdev KEY_* code."""
    if not name:
        return None
    low = name.strip().lower()
    if low in KEY_NAME_TO_CODE:
        return KEY_NAME_TO_CODE[low]
    if low.startswith("key_"):
        return KEY_NAME_TO_CODE.get(low[4:])
    return None


def build_hotkey_steps(mods: list[str], keys: list[str]) -> list[dict[str, Any]]:
    """Build Contract 1.3 inject_keys step list for a hotkey combination."""
    mod_codes: list[int] = []
    for m in mods:
        code = resolve_modifier_code(m)
        if code is not None and code not in mod_codes:
            mod_codes.append(code)

    key_codes: list[int] = []
    for k in keys:
        code = resolve_key_code(k)
        if code is not None:
            key_codes.append(code)

    steps: list[dict[str, Any]] = []
    if not key_codes:
        # Modifier-only tap (e.g. Super for Activities Overview)
        if len(mod_codes) == 1:
            steps.append({"op": "tap", "code": mod_codes[0]})
        elif mod_codes:
            for mc in mod_codes:
                steps.append({"op": "down", "code": mc})
            steps.append({"op": "sleep", "ms": 10})
            for mc in reversed(mod_codes):
                steps.append({"op": "up", "code": mc})
        return steps

    for mc in mod_codes:
        steps.append({"op": "down", "code": mc})

    for idx, kc in enumerate(key_codes):
        if idx > 0:
            steps.append({"op": "sleep", "ms": 10})
        steps.append({"op": "tap", "code": kc})

    for mc in reversed(mod_codes):
        steps.append({"op": "up", "code": mc})

    return steps


@dataclass(frozen=True)
class KeyStepsToken:
    """A coalesced sequence of uinput inject_keys steps."""

    steps: tuple[dict[str, Any], ...]


@dataclass(frozen=True)
class SleepToken:
    """A pause in milliseconds (clamped 0..10000)."""

    ms: int


@dataclass(frozen=True)
class PasteTextToken:
    """A non-ASCII / Unicode text chunk to inject via atomic clipboard Ctrl+V."""

    text: str


SendTextToken = KeyStepsToken | SleepToken | PasteTextToken


def _emit_key_with_mods(
    pending_steps: list[dict[str, Any]],
    mods: list[int],
    code: int,
    needs_shift: bool = False,
) -> None:
    effective_mods = list(mods)
    if needs_shift and KEY_LEFTSHIFT not in effective_mods:
        effective_mods.append(KEY_LEFTSHIFT)
    for mc in effective_mods:
        pending_steps.append({"op": "down", "code": mc})
    pending_steps.append({"op": "tap", "code": code})
    for mc in reversed(effective_mods):
        pending_steps.append({"op": "up", "code": mc})


def tokenize_send_text(text: str) -> list[SendTextToken]:
    """Lex WGestures SendText DSL into KeyStepsToken / SleepToken / PasteTextToken.

    Supports:
    - Modifier prefixes: ^ (Ctrl), + (Shift), % (Alt)
    - Parenthesized modifier groups: ^(abc)
    - Braced special keys: {enter}, {tab}, {esc}, {backspace}, {delete},
      {up}/{down}/{left}/{right}, {home}/{end}, {pgup}/{pgdn}, {f1}..{f12}, {space}
    - Optional repeat counts: {enter 3}
    - Escaped literal chars: {^}, {+}, {%}, {{}, {}}, {(}, {)}
    - Delay directive: {sleep N} (clamped to 0..10000 ms)
    - Non-ASCII / UTF-8 runs grouped into PasteTextToken
    """
    tokens: list[SendTextToken] = []
    pending_steps: list[dict[str, Any]] = []
    pending_paste: list[str] = []

    def flush_steps() -> None:
        if pending_steps:
            tokens.append(KeyStepsToken(steps=tuple(pending_steps)))
            pending_steps.clear()

    def flush_paste() -> None:
        if pending_paste:
            tokens.append(PasteTextToken(text="".join(pending_paste)))
            pending_paste.clear()

    def emit_char(ch: str, mods: list[int]) -> None:
        if ch in ASCII_TO_KEY:
            flush_paste()
            code, needs_shift = ASCII_TO_KEY[ch]
            # When Ctrl/Alt active on lowercase letters, keep shift only if explicitly uppercase/requested
            _emit_key_with_mods(pending_steps, mods, code, needs_shift=needs_shift)
        else:
            flush_steps()
            pending_paste.append(ch)

    def parse_segment(src: str, inherited_mods: list[int]) -> None:
        i = 0
        n = len(src)
        active_mods: list[int] = []

        while i < n:
            ch = src[i]

            # Handle modifier prefix (^ / + / %)
            if ch in MOD_PREFIX_TO_CODE and i + 1 < n:
                code = MOD_PREFIX_TO_CODE[ch]
                if code not in active_mods:
                    active_mods.append(code)
                i += 1
                continue

            combined_mods = list(inherited_mods)
            for m in active_mods:
                if m not in combined_mods:
                    combined_mods.append(m)

            # Parenthesized modifier group: ^(abc)
            if ch == "(" and active_mods:
                close_idx = src.find(")", i + 1)
                if close_idx != -1:
                    inner = src[i + 1 : close_idx]
                    active_mods.clear()
                    parse_segment(inner, combined_mods)
                    i = close_idx + 1
                    continue

            # Braced token: {enter}, {sleep 200}, {^}, {{}, {}}
            if ch == "{":
                # Handle escaped literal braces {{} and {}}
                if src.startswith("{{}", i):
                    active_mods.clear()
                    emit_char("{", combined_mods)
                    i += 3
                    continue
                if src.startswith("{}}", i):
                    active_mods.clear()
                    emit_char("}", combined_mods)
                    i += 3
                    continue

                close_idx = src.find("}", i + 1)
                if close_idx != -1:
                    body = src[i + 1 : close_idx]
                    active_mods.clear()

                    # {sleep N}
                    m_sleep = _SLEEP_RE.match(body.strip())
                    if m_sleep:
                        flush_steps()
                        flush_paste()
                        ms = max(0, min(10000, int(m_sleep.group(1))))
                        tokens.append(SleepToken(ms=ms))
                        i = close_idx + 1
                        continue

                    # Escaped single literal symbol like {^}, {+}, {%}, {(}, {)}, {~}
                    if len(body) == 1 and body in ASCII_TO_KEY:
                        emit_char(body, combined_mods)
                        i = close_idx + 1
                        continue

                    # Named special key with optional repeat count: {enter} or {tab 3}
                    key_name = body.strip()
                    repeat = 1
                    m_rep = _REPEAT_RE.match(key_name)
                    if m_rep:
                        maybe_code = resolve_key_code(m_rep.group(1))
                        if maybe_code is not None:
                            key_name = m_rep.group(1)
                            repeat = max(1, min(100, int(m_rep.group(2))))

                    code = resolve_key_code(key_name)
                    if code is not None:
                        flush_paste()
                        for _ in range(repeat):
                            _emit_key_with_mods(pending_steps, combined_mods, code)
                        i = close_idx + 1
                        continue

                    # Unknown brace expression -> emit literally
                    for lit in src[i : close_idx + 1]:
                        emit_char(lit, combined_mods)
                    i = close_idx + 1
                    continue

            # Regular character (ASCII or Unicode)
            active_mods.clear()
            if ch == "\r":
                # Normalize CRLF to single LF/Enter
                if i + 1 < n and src[i + 1] == "\n":
                    i += 1
                emit_char("\n", combined_mods)
            else:
                emit_char(ch, combined_mods)
            i += 1

        # Trailing lone modifier symbol (e.g. string ends with '+')
        if active_mods:
            # Emit raw trailing characters from the end
            pass

    # Handle edge case where input ends with bare modifier chars like "1+"
    parse_segment(text, [])
    flush_steps()
    flush_paste()
    return tokens
