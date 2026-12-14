"""Gesture primitives, bitmasks, mnemonics, and conflict detection for WGestures Linux."""

from __future__ import annotations

from dataclasses import dataclass, field
from enum import IntEnum, IntFlag
from typing import Any


class TriggerButton(IntFlag):
    """Trigger button bitmask (Frozen Contract 1.2)."""

    NONE = 0
    RIGHT = 1
    MIDDLE = 2
    X1 = 4       # BTN_SIDE
    X2 = 8       # BTN_EXTRA
    SUPER = 16   # KEY_LEFTMETA (aliases to RIGHT for matching & mnemonics)


class GestureModifier(IntFlag):
    """Gesture modifier bitmask (Frozen Contract 1.2)."""

    NONE = 0
    WHEEL_UP = 1
    WHEEL_DOWN = 2
    MIDDLE = 4
    LEFT = 8
    RIGHT = 16
    X1 = 32
    X2 = 64


class GestureDir(IntEnum):
    """8-direction gesture codes (Frozen Contract 1.2)."""

    UP = 0
    RIGHT_UP = 1
    RIGHT = 2
    RIGHT_DOWN = 3
    DOWN = 4
    LEFT_DOWN = 5
    LEFT = 6
    LEFT_UP = 7


VALID_TRIGGER_BUTTONS: frozenset[int] = frozenset({
    int(TriggerButton.RIGHT),
    int(TriggerButton.MIDDLE),
    int(TriggerButton.X1),
    int(TriggerButton.X2),
    int(TriggerButton.SUPER),
})

VALID_SINGLE_MODIFIERS: frozenset[int] = frozenset({
    int(GestureModifier.NONE),
    int(GestureModifier.WHEEL_UP),
    int(GestureModifier.WHEEL_DOWN),
    int(GestureModifier.MIDDLE),
    int(GestureModifier.LEFT),
    int(GestureModifier.RIGHT),
    int(GestureModifier.X1),
    int(GestureModifier.X2),
})

TRIGGER_MNEMONICS: dict[int, str] = {
    int(TriggerButton.RIGHT): "◑",
    int(TriggerButton.MIDDLE): "●",
    int(TriggerButton.X1): "X1",
    int(TriggerButton.X2): "X2",
    int(TriggerButton.SUPER): "◑",
}

DIR_MNEMONICS: dict[int, str] = {
    int(GestureDir.UP): "↑",
    int(GestureDir.RIGHT_UP): "↗",
    int(GestureDir.RIGHT): "→",
    int(GestureDir.RIGHT_DOWN): "↘",
    int(GestureDir.DOWN): "↓",
    int(GestureDir.LEFT_DOWN): "↙",
    int(GestureDir.LEFT): "←",
    int(GestureDir.LEFT_UP): "↖",
}

MODIFIER_MNEMONICS: dict[int, str] = {
    int(GestureModifier.WHEEL_UP): "▲",
    int(GestureModifier.WHEEL_DOWN): "▼",
    int(GestureModifier.MIDDLE): "●",
    int(GestureModifier.LEFT): "◐",
    int(GestureModifier.RIGHT): "◑",
    int(GestureModifier.X1): "X1",
    int(GestureModifier.X2): "X2",
}


def canonical_trigger_button(button: int) -> int:
    """Normalize trigger button (Super aliases to Right per Feature Spec §1.1)."""
    btn = int(button)
    if btn == int(TriggerButton.SUPER):
        return int(TriggerButton.RIGHT)
    return btn


def format_trigger_mnemonic(button: int) -> str:
    """Return display glyph for a trigger button."""
    return TRIGGER_MNEMONICS.get(int(button), "?")


def format_modifier_mnemonic(modifier: int) -> str:
    """Return display glyph(s) for a gesture modifier bitmask."""
    mod = int(modifier)
    if mod == 0:
        return ""
    if mod in MODIFIER_MNEMONICS:
        return MODIFIER_MNEMONICS[mod]
    parts: list[str] = []
    for bit, glyph in MODIFIER_MNEMONICS.items():
        if mod & bit:
            parts.append(glyph)
    return "+".join(parts)


@dataclass(frozen=True)
class Gesture:
    """Immutable gesture signature: (trigger button, direction tuple, modifier)."""

    button: int
    dirs: tuple[int, ...] = ()
    modifier: int = 0

    def __post_init__(self) -> None:
        object.__setattr__(self, "button", int(self.button))
        object.__setattr__(self, "dirs", tuple(int(d) for d in self.dirs))
        object.__setattr__(self, "modifier", int(self.modifier))

    def canonical_key(self) -> tuple[int, tuple[int, ...], int]:
        """Hashable normalized lookup key (maps Super -> Right)."""
        return (canonical_trigger_button(self.button), self.dirs, self.modifier)

    def is_valid(self) -> bool:
        """Check whether this gesture has a valid trigger and at least one dir or modifier."""
        if self.button not in VALID_TRIGGER_BUTTONS:
            return False
        if not self.dirs and self.modifier == 0:
            return False
        return all(0 <= d <= 7 for d in self.dirs)

    def mnemonic(self, compact_dirs: bool = False) -> str:
        """Generate WGestures-style mnemonic string, e.g. '◑ ↓ →' or '◑ ↑ ▲'."""
        parts: list[str] = [format_trigger_mnemonic(self.button)]
        if self.dirs:
            dir_glyphs = [DIR_MNEMONICS.get(d, "?") for d in self.dirs]
            if compact_dirs:
                parts.append("".join(dir_glyphs))
            else:
                parts.extend(dir_glyphs)
        mod_glyph = format_modifier_mnemonic(self.modifier)
        if mod_glyph:
            parts.append(mod_glyph)
        return " ".join(parts)

    def to_dict(self) -> dict[str, Any]:
        """Serialize to Contract 3 / Contract 4.2 JSON object."""
        return {
            "button": canonical_trigger_button(self.button),
            "dirs": list(self.dirs),
            "modifier": self.modifier,
        }

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> Gesture:
        """Deserialize from Contract 3 / Contract 4.2 JSON object."""
        if not isinstance(data, dict):
            raise ValueError("Gesture definition must be a dict")
        button = int(data.get("button", TriggerButton.RIGHT))
        raw_dirs = data.get("dirs", [])
        if not isinstance(raw_dirs, (list, tuple)):
            raw_dirs = []
        dirs = tuple(int(d) for d in raw_dirs if isinstance(d, (int, float)) and 0 <= int(d) <= 7)
        modifier = int(data.get("modifier", 0))
        return cls(button=button, dirs=dirs, modifier=modifier)


@dataclass
class GestureIntent:
    """Binding between a Gesture and a Command payload."""

    id: str
    name: str
    gesture: Gesture
    command: dict[str, Any]
    execute_on_modifier: bool = False

    def to_dict(self) -> dict[str, Any]:
        return {
            "id": self.id,
            "name": self.name,
            "gesture": self.gesture.to_dict(),
            "execute_on_modifier": bool(self.execute_on_modifier),
            "command": dict(self.command),
        }

    @classmethod
    def from_dict(cls, data: dict[str, Any], fallback_id: str = "") -> GestureIntent:
        if not isinstance(data, dict):
            raise ValueError("Intent definition must be a dict")
        intent_id = str(data.get("id") or fallback_id or "intent")
        name = str(data.get("name") or "")
        gesture = Gesture.from_dict(data.get("gesture", {}))
        execute_on_modifier = bool(data.get("execute_on_modifier", False))
        command = data.get("command")
        if not isinstance(command, dict):
            command = {"type": "do_nothing"}
        return cls(
            id=intent_id,
            name=name,
            gesture=gesture,
            command=dict(command),
            execute_on_modifier=execute_on_modifier,
        )


@dataclass(frozen=True)
class GestureConflict:
    """Represents a gesture signature conflict between two intents."""

    key: tuple[int, tuple[int, ...], int]
    mnemonic: str
    existing_id: str
    existing_name: str
    incoming_id: str
    incoming_name: str


def find_gesture_conflicts(intents: list[GestureIntent]) -> list[GestureConflict]:
    """Detect all duplicate canonical gesture keys within a list of intents."""
    seen: dict[tuple[int, tuple[int, ...], int], GestureIntent] = {}
    conflicts: list[GestureConflict] = []
    for intent in intents:
        key = intent.gesture.canonical_key()
        if key in seen:
            existing = seen[key]
            conflicts.append(
                GestureConflict(
                    key=key,
                    mnemonic=intent.gesture.mnemonic(),
                    existing_id=existing.id,
                    existing_name=existing.name,
                    incoming_id=intent.id,
                    incoming_name=intent.name,
                )
            )
        else:
            seen[key] = intent
    return conflicts


def check_gesture_conflict(
    candidate: Gesture,
    intents: list[GestureIntent],
    *,
    ignore_id: str | None = None,
) -> GestureIntent | None:
    """Return the first existing intent colliding with candidate, or None."""
    target_key = candidate.canonical_key()
    for intent in intents:
        if ignore_id is not None and intent.id == ignore_id:
            continue
        if intent.gesture.canonical_key() == target_key:
            return intent
    return None
