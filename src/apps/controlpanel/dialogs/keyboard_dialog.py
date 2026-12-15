#!/usr/bin/env python3
"""
Aero7 Control Panel - Classic 2-Tab Windows 7 Keyboard Properties Dialog (`main.cpl` / Keyboard).

Implements:
  - `Aero7KeyboardPropertiesDialog(Aero7PropertySheetDialog)`:
      * Tab 0 (Speed): Character repeat delay & repeat rate sliders + live test entry
        backed by `org.gnome.desktop.peripherals.keyboard` (`repeat`, `delay`,
        `repeat-interval`), plus Cursor blink rate slider with live Cairo blinking I-beam
        preview backed by `org.gnome.desktop.interface` (`cursor-blink`, `cursor-blink-time`).
      * Tab 1 (Hardware): Detected keyboard input devices parsed from
        `/proc/bus/input/devices` with live Device Properties readout.
  - Pure stdlib helpers (`delay_ms_to_slider`, `slider_to_delay_ms`,
    `repeat_interval_to_slider`, `slider_to_repeat_interval`, `blink_to_slider`,
    `slider_to_blink`, `parse_proc_input_keyboards`, `detect_keyboard_devices`,
    `read_keyboard_gsettings`, `apply_keyboard_gsettings`) testable headlessly.

Strictly adheres to ADR-0003: zero inline Python CSS (reuses shared priority-810/812
stylesheets at pure 9pt typography), zero third-party pip packages, and
`snap_logical_dimension(..., 4)` dialog sizing.
"""

from __future__ import annotations

import re
from pathlib import Path
from typing import Any, Callable

try:
    import cairo
    import gi

    gi.require_version("Gtk", "4.0")
    gi.require_version("Gdk", "4.0")
    gi.require_version("Gio", "2.0")
    gi.require_version("Pango", "1.0")

    from gi.repository import Gdk, Gio, GLib, Gtk, Pango  # noqa: E402

    _HAS_GTK = True
except Exception:  # pragma: no cover - headless unit test fallback without PyGObject
    cairo = None  # type: ignore[assignment]
    gi = None  # type: ignore[assignment]
    Gdk = Gio = GLib = Gtk = Pango = None  # type: ignore[assignment]
    _HAS_GTK = False

if _HAS_GTK:
    from common.aero7_window import (  # noqa: E402
        Aero7PropertySheetDialog,
        BaseI18n,
        load_aero7_gsettings,
        make_color_icon,
        snap_logical_dimension,
    )
    from .. import ensure_controlpanel_css  # noqa: E402
    from ..backend.hardware_backend import load_gsettings_schema  # noqa: E402
    from ..backend.personalize_backend import _schema_has_key  # noqa: E402
else:  # pragma: no cover - headless pure-Python fallback

    class Aero7PropertySheetDialog:  # type: ignore[no-redef]
        pass

    class BaseI18n:  # type: ignore[no-redef]
        def __init__(self, strings: dict[str, dict[str, str]], settings: Any = None) -> None:
            self._strings = strings
            self.settings = settings
            self.lang = "en"

        def refresh(self) -> str:
            return self.lang

        def t(self, key: str, **kwargs: Any) -> str:
            table = self._strings.get(self.lang) or self._strings.get("en", {})
            raw = table.get(key) or self._strings.get("en", {}).get(key) or key
            if kwargs:
                try:
                    return raw.format(**kwargs)
                except Exception:
                    return raw
            return raw

    def load_aero7_gsettings() -> Any:  # type: ignore[misc]
        return None

    def make_color_icon(*_args: Any, **_kwargs: Any) -> Any:  # type: ignore[misc]
        return None

    def snap_logical_dimension(value: int, quantum: int = 4) -> int:  # type: ignore[misc]
        iv = int(value)
        if iv <= 0 or quantum <= 1:
            return iv
        rem = iv % quantum
        return iv if rem == 0 else (iv + (quantum - rem))

    def ensure_controlpanel_css() -> None:  # type: ignore[misc]
        return None

    def load_gsettings_schema(_schema_id: str) -> Any:  # type: ignore[misc]
        return None

    def _schema_has_key(settings: Any, key: str) -> bool:  # type: ignore[misc]
        if settings is None:
            return False
        schema = getattr(settings, "props", None)
        if schema is not None:
            s_obj = getattr(schema, "settings_schema", None)
            if s_obj is not None and hasattr(s_obj, "has_key"):
                return bool(s_obj.has_key(key))
        checker = getattr(settings, "has_key", None)
        if callable(checker):
            return bool(checker(key))
        return True


# ---------------------------------------------------------------------------
# Constants & Curve Bounds
# ---------------------------------------------------------------------------

DIALOG_WIDTH = 440
DIALOG_HEIGHT = 496

REPEAT_DELAY_MAX_MS = 1000  # Slider 0.0 (Long)
REPEAT_DELAY_MIN_MS = 150   # Slider 10.0 (Short)
REPEAT_INTERVAL_MAX_MS = 110  # Slider 0.0 (Slow ~9/s)
REPEAT_INTERVAL_MIN_MS = 15   # Slider 10.0 (Fast ~66/s)
BLINK_MAX_MS = 2400  # Slider 1.0 (Slow blink)
BLINK_MIN_MS = 250   # Slider 10.0 (Fast blink)

PROC_INPUT_DEVICES_PATH = Path("/proc/bus/input/devices")

_BUS_NAMES: dict[str, str] = {
    "0003": "USB",
    "0005": "Bluetooth",
    "0006": "Virtual (uinput)",
    "0011": "PS/2 (i8042)",
    "0018": "I2C",
    "0019": "Platform / ACPI",
}

_NON_MAIN_KBD_RE = re.compile(
    r"\b(power button|sleep button|lid switch|video bus|pc speaker|hd-audio|hdmi/dp)\b",
    re.IGNORECASE,
)


# ---------------------------------------------------------------------------
# Self-Contained 5-Language Localization (Zero Edits to cp_i18n.py)
# ---------------------------------------------------------------------------

KEYBOARD_STRINGS: dict[str, dict[str, str]] = {
    "en": {
        "dlg.title": "Keyboard Properties",
        "btn.ok": "OK",
        "btn.cancel": "Cancel",
        "btn.apply": "Apply",
        "tab.speed": "Speed",
        "tab.hardware": "Hardware",
        "spd.grp_repeat": "Character repeat",
        "spd.enable_repeat": "Enable key repeat when holding a key",
        "spd.delay_lbl": "Repeat delay:",
        "spd.delay_long": "Long",
        "spd.delay_short": "Short",
        "spd.rate_lbl": "Repeat rate:",
        "spd.rate_slow": "Slow",
        "spd.rate_fast": "Fast",
        "spd.delay_fmt": "{ms} ms",
        "spd.rate_fmt": "{cps} chars/s ({ms} ms)",
        "spd.test_lbl": "Click here and hold down a key to test repeat rate:",
        "spd.test_placeholder": "Hold down any key here to test...",
        "spd.grp_blink": "Cursor blink rate",
        "spd.blink_none": "None",
        "spd.blink_fast": "Fast",
        "spd.blink_off": "No blink",
        "spd.blink_fmt": "{ms} ms",
        "spd.schema_warn": "GNOME keyboard GSettings schema is unavailable; settings are read-only.",
        "hw.grp_devices": "Devices",
        "hw.desc": "Detected keyboard input devices registered by the Linux kernel:",
        "hw.grp_props": "Device Properties",
        "hw.prop_name": "Device:",
        "hw.prop_bus": "Bus / Type:",
        "hw.prop_location": "Location:",
        "hw.prop_id": "Hardware ID:",
        "hw.prop_event": "Input node:",
        "hw.prop_status": "Device status:",
        "hw.status_ok": "This device is working properly.",
        "hw.no_devices": "No keyboard input devices detected in /proc/bus/input/devices.",
        "hw.unknown": "Unknown",
        "notice.applied": "Keyboard properties applied.",
    },
    "zh-CN": {
        "dlg.title": "键盘属性",
        "btn.ok": "确定",
        "btn.cancel": "取消",
        "btn.apply": "应用(A)",
        "tab.speed": "速度",
        "tab.hardware": "硬件",
        "spd.grp_repeat": "字符重复",
        "spd.enable_repeat": "按住按键时启用字符重复",
        "spd.delay_lbl": "重复延迟(D):",
        "spd.delay_long": "长",
        "spd.delay_short": "短",
        "spd.rate_lbl": "重复速度(R):",
        "spd.rate_slow": "慢",
        "spd.rate_fast": "快",
        "spd.delay_fmt": "{ms} 毫秒",
        "spd.rate_fmt": "{cps} 字/秒 ({ms} ms)",
        "spd.test_lbl": "单击此处并按住一个键以便测试重复速度(T):",
        "spd.test_placeholder": "按住任意键测试重复速度...",
        "spd.grp_blink": "光标闪烁速度(B)",
        "spd.blink_none": "无",
        "spd.blink_fast": "快",
        "spd.blink_off": "不闪烁",
        "spd.blink_fmt": "{ms} 毫秒",
        "spd.schema_warn": "GNOME 键盘 GSettings 架构不可用，设置当前为只读。",
        "hw.grp_devices": "设备",
        "hw.desc": "Linux 内核检测到的键盘输入设备:",
        "hw.grp_props": "设备属性",
        "hw.prop_name": "设备:",
        "hw.prop_bus": "总线 / 类型:",
        "hw.prop_location": "位置:",
        "hw.prop_id": "硬件 ID:",
        "hw.prop_event": "输入节点:",
        "hw.prop_status": "设备状态:",
        "hw.status_ok": "这个设备运转正常。",
        "hw.no_devices": "未在 /proc/bus/input/devices 中检测到键盘设备。",
        "hw.unknown": "未知",
        "notice.applied": "键盘属性已应用。",
    },
    "zh-TW": {
        "dlg.title": "鍵盤內容",
        "btn.ok": "確定",
        "btn.cancel": "取消",
        "btn.apply": "套用(A)",
        "tab.speed": "速度",
        "tab.hardware": "硬體",
        "spd.grp_repeat": "字元重複",
        "spd.enable_repeat": "按住按鍵時啟用字元重複",
        "spd.delay_lbl": "重複延遲(D):",
        "spd.delay_long": "長",
        "spd.delay_short": "短",
        "spd.rate_lbl": "重複速率(R):",
        "spd.rate_slow": "慢",
        "spd.rate_fast": "快",
        "spd.delay_fmt": "{ms} 毫秒",
        "spd.rate_fmt": "{cps} 字/秒 ({ms} ms)",
        "spd.test_lbl": "按一下這裡並按住一個按鍵，測試重複速率(T):",
        "spd.test_placeholder": "按住任意按鍵以測試重複速率...",
        "spd.grp_blink": "游標閃爍速率(B)",
        "spd.blink_none": "無",
        "spd.blink_fast": "快",
        "spd.blink_off": "不閃爍",
        "spd.blink_fmt": "{ms} 毫秒",
        "spd.schema_warn": "GNOME 鍵盤 GSettings 架構無法使用，設定為唯讀。",
        "hw.grp_devices": "裝置",
        "hw.desc": "Linux 核心偵測到的鍵盤輸入裝置:",
        "hw.grp_props": "裝置內容",
        "hw.prop_name": "裝置:",
        "hw.prop_bus": "匯流排 / 類型:",
        "hw.prop_location": "位置:",
        "hw.prop_id": "硬體識別碼:",
        "hw.prop_event": "輸入節點:",
        "hw.prop_status": "裝置狀態:",
        "hw.status_ok": "這個裝置運作正常。",
        "hw.no_devices": "未在 /proc/bus/input/devices 中偵測到鍵盤裝置。",
        "hw.unknown": "未知",
        "notice.applied": "已套用鍵盤內容。",
    },
    "ja": {
        "dlg.title": "キーボードのプロパティ",
        "btn.ok": "OK",
        "btn.cancel": "キャンセル",
        "btn.apply": "適用(A)",
        "tab.speed": "速度",
        "tab.hardware": "ハードウェア",
        "spd.grp_repeat": "文字の入力",
        "spd.enable_repeat": "キーを押し続けたときに文字を反復入力する",
        "spd.delay_lbl": "表示までの待ち時間(D):",
        "spd.delay_long": "長く",
        "spd.delay_short": "短く",
        "spd.rate_lbl": "表示の間隔(R):",
        "spd.rate_slow": "遅く",
        "spd.rate_fast": "速く",
        "spd.delay_fmt": "{ms} ms",
        "spd.rate_fmt": "{cps} 文字/秒 ({ms} ms)",
        "spd.test_lbl": "ここをクリックしてキーを押し続け、表示の間隔をテストしてください(T):",
        "spd.test_placeholder": "任意のキーを押し続けてテスト...",
        "spd.grp_blink": "カーソルの点滅速度(B)",
        "spd.blink_none": "なし",
        "spd.blink_fast": "速く",
        "spd.blink_off": "点滅なし",
        "spd.blink_fmt": "{ms} ms",
        "spd.schema_warn": "GNOME キーボード GSettings スキーマが利用できないため読み取り専用です。",
        "hw.grp_devices": "デバイス",
        "hw.desc": "Linux カーネルが検出したキーボード入力デバイス:",
        "hw.grp_props": "デバイスのプロパティ",
        "hw.prop_name": "デバイス:",
        "hw.prop_bus": "バス / 種類:",
        "hw.prop_location": "場所:",
        "hw.prop_id": "ハードウェア ID:",
        "hw.prop_event": "入力ノード:",
        "hw.prop_status": "デバイスの状態:",
        "hw.status_ok": "このデバイスは正常に動作しています。",
        "hw.no_devices": "/proc/bus/input/devices でキーボードデバイスが検出されませんでした。",
        "hw.unknown": "不明",
        "notice.applied": "キーボードのプロパティを適用しました。",
    },
    "ko": {
        "dlg.title": "키보드 속성",
        "btn.ok": "확인",
        "btn.cancel": "취소",
        "btn.apply": "적용(A)",
        "tab.speed": "속도",
        "tab.hardware": "하드웨어",
        "spd.grp_repeat": "문자 반복",
        "spd.enable_repeat": "키를 누르고 있을 때 문자 반복 사용",
        "spd.delay_lbl": "재입력 시간(D):",
        "spd.delay_long": "길게",
        "spd.delay_short": "짧게",
        "spd.rate_lbl": "반복 속도(R):",
        "spd.rate_slow": "느리게",
        "spd.rate_fast": "빠르게",
        "spd.delay_fmt": "{ms} ms",
        "spd.rate_fmt": "{cps} 자/초 ({ms} ms)",
        "spd.test_lbl": "여기를 클릭한 다음 키를 누르고 반복 속도를 테스트하십시오(T):",
        "spd.test_placeholder": "아무 키나 누르고 있어 테스트...",
        "spd.grp_blink": "커서 깜박임 속도(B)",
        "spd.blink_none": "없음",
        "spd.blink_fast": "빠르게",
        "spd.blink_off": "깜박임 없음",
        "spd.blink_fmt": "{ms} ms",
        "spd.schema_warn": "GNOME 키보드 GSettings 스키마를 사용할 수 없어 읽기 전용입니다.",
        "hw.grp_devices": "장치",
        "hw.desc": "Linux 커널에서 감지된 키보드 입력 장치:",
        "hw.grp_props": "장치 속성",
        "hw.prop_name": "장치:",
        "hw.prop_bus": "버스 / 유형:",
        "hw.prop_location": "위치:",
        "hw.prop_id": "하드웨어 ID:",
        "hw.prop_event": "입력 노드:",
        "hw.prop_status": "장치 상태:",
        "hw.status_ok": "이 장치가 올바르게 작동하고 있습니다.",
        "hw.no_devices": "/proc/bus/input/devices에서 키보드 장치를 찾지 못했습니다.",
        "hw.unknown": "알 수 없음",
        "notice.applied": "키보드 속성이 적용되었습니다.",
    },
}


# ---------------------------------------------------------------------------
# Pure Headless Helpers (Testable Without Display / PyGObject)
# ---------------------------------------------------------------------------

def delay_ms_to_slider(delay_ms: int) -> float:
    """Map GNOME key repeat delay ms (1000 Long .. 150 Short) to slider 0.0 .. 10.0."""
    clamped = max(REPEAT_DELAY_MIN_MS, min(REPEAT_DELAY_MAX_MS, int(delay_ms)))
    ratio = (REPEAT_DELAY_MAX_MS - clamped) / float(REPEAT_DELAY_MAX_MS - REPEAT_DELAY_MIN_MS)
    return round(ratio * 10.0, 2)


def slider_to_delay_ms(slider_val: float) -> int:
    """Map slider 0.0 (Long) .. 10.0 (Short) to GNOME key repeat delay ms."""
    s = max(0.0, min(10.0, float(slider_val)))
    ms = REPEAT_DELAY_MAX_MS - (s / 10.0) * (REPEAT_DELAY_MAX_MS - REPEAT_DELAY_MIN_MS)
    return int(round(ms / 10.0) * 10)


def repeat_interval_to_slider(interval_ms: int) -> float:
    """Map GNOME repeat-interval ms (110 Slow .. 15 Fast) to slider 0.0 .. 10.0."""
    clamped = max(REPEAT_INTERVAL_MIN_MS, min(REPEAT_INTERVAL_MAX_MS, int(interval_ms)))
    ratio = (REPEAT_INTERVAL_MAX_MS - clamped) / float(REPEAT_INTERVAL_MAX_MS - REPEAT_INTERVAL_MIN_MS)
    return round(ratio * 10.0, 2)


def slider_to_repeat_interval(slider_val: float) -> int:
    """Map slider 0.0 (Slow) .. 10.0 (Fast) to GNOME repeat-interval ms."""
    s = max(0.0, min(10.0, float(slider_val)))
    ms = REPEAT_INTERVAL_MAX_MS - (s / 10.0) * (REPEAT_INTERVAL_MAX_MS - REPEAT_INTERVAL_MIN_MS)
    return max(REPEAT_INTERVAL_MIN_MS, int(round(ms)))


def blink_to_slider(enabled: bool, blink_ms: int) -> float:
    """Map `(cursor-blink, cursor-blink-time)` to slider 0.0 (None) .. 10.0 (Fast)."""
    if not enabled:
        return 0.0
    clamped = max(BLINK_MIN_MS, min(BLINK_MAX_MS, int(blink_ms)))
    ratio = (BLINK_MAX_MS - clamped) / float(BLINK_MAX_MS - BLINK_MIN_MS)
    return round(1.0 + ratio * 9.0, 2)


def slider_to_blink(slider_val: float) -> tuple[bool, int]:
    """Map slider 0.0 (None) .. 10.0 (Fast) to `(cursor-blink, cursor-blink-time)`."""
    s = max(0.0, min(10.0, float(slider_val)))
    if s < 0.5:
        return False, 1200
    ratio = (s - 1.0) / 9.0 if s > 1.0 else 0.0
    ms = BLINK_MAX_MS - ratio * (BLINK_MAX_MS - BLINK_MIN_MS)
    return True, max(BLINK_MIN_MS, int(round(ms / 50.0) * 50))


def parse_proc_input_keyboards(raw_text: str) -> list[dict[str, Any]]:
    """
    Parse `/proc/bus/input/devices` and return detected keyboard devices.
    Filters out ACPI power/sleep/video button pseudo-keyboards when real keyboards exist.
    """
    all_kbd: list[dict[str, Any]] = []
    primary_kbd: list[dict[str, Any]] = []

    for block in re.split(r"\r?\n\s*\r?\n", raw_text or ""):
        if not block.strip():
            continue
        bus = vendor = product = version = ""
        name = phys = sysfs = handlers = ""
        has_ev_key = False
        has_leds = False

        for line in block.splitlines():
            line = line.strip()
            if line.startswith("I:"):
                m_bus = re.search(r"Bus=([0-9a-fA-F]+)", line)
                m_ven = re.search(r"Vendor=([0-9a-fA-F]+)", line)
                m_prd = re.search(r"Product=([0-9a-fA-F]+)", line)
                m_ver = re.search(r"Version=([0-9a-fA-F]+)", line)
                bus = m_bus.group(1).lower() if m_bus else ""
                vendor = m_ven.group(1).lower() if m_ven else ""
                product = m_prd.group(1).lower() if m_prd else ""
                version = m_ver.group(1).lower() if m_ver else ""
            elif line.startswith("N: Name="):
                name = line.split("=", 1)[1].strip().strip('"')
            elif line.startswith("P: Phys="):
                phys = line.split("=", 1)[1].strip()
            elif line.startswith("S: Sysfs="):
                sysfs = line.split("=", 1)[1].strip()
            elif line.startswith("H: Handlers="):
                handlers = line.split("=", 1)[1].strip()
            elif line.startswith("B: EV="):
                try:
                    ev_mask = int(line.split("=", 1)[1].strip(), 16)
                    has_ev_key = bool(ev_mask & 0x2)
                    has_leds = bool(ev_mask & 0x20000)
                except ValueError:
                    pass

        toks = handlers.split()
        if "kbd" not in toks or not name:
            continue

        event_node = next((f"/dev/input/{tok}" for tok in toks if tok.startswith("event")), "")
        bus_label = _BUS_NAMES.get(bus, f"Bus 0x{bus}" if bus else "Input")
        rec = {
            "name": name,
            "bus": bus,
            "bus_label": bus_label,
            "vendor": vendor or "0000",
            "product": product or "0000",
            "version": version or "0000",
            "phys": phys,
            "sysfs": sysfs,
            "handlers": handlers,
            "event_node": event_node,
            "has_leds": has_leds,
            "has_ev_key": has_ev_key,
        }
        all_kbd.append(rec)
        if not _NON_MAIN_KBD_RE.search(name):
            primary_kbd.append(rec)

    return primary_kbd if primary_kbd else all_kbd


def detect_keyboard_devices(proc_path: Path | None = None) -> list[dict[str, Any]]:
    """Read `/proc/bus/input/devices` and return parsed keyboard device dictionaries."""
    target = proc_path if proc_path is not None else PROC_INPUT_DEVICES_PATH
    try:
        if target.is_file():
            return parse_proc_input_keyboards(target.read_text(encoding="utf-8", errors="replace"))
    except Exception:
        pass
    return []


def read_keyboard_gsettings(kb_gs: Any, iface_gs: Any) -> dict[str, Any]:
    """Read keyboard repeat and cursor blink settings from GNOME GSettings safely."""
    state: dict[str, Any] = {
        "repeat": True,
        "delay": 500,
        "repeat-interval": 30,
        "cursor-blink": True,
        "cursor-blink-time": 1200,
    }
    if kb_gs is not None:
        try:
            if _schema_has_key(kb_gs, "repeat"):
                state["repeat"] = bool(kb_gs.get_boolean("repeat"))
        except Exception:
            pass
        try:
            if _schema_has_key(kb_gs, "delay"):
                state["delay"] = int(kb_gs.get_uint("delay"))
        except Exception:
            pass
        try:
            if _schema_has_key(kb_gs, "repeat-interval"):
                state["repeat-interval"] = int(kb_gs.get_uint("repeat-interval"))
        except Exception:
            pass
    if iface_gs is not None:
        try:
            if _schema_has_key(iface_gs, "cursor-blink"):
                state["cursor-blink"] = bool(iface_gs.get_boolean("cursor-blink"))
        except Exception:
            pass
        try:
            if _schema_has_key(iface_gs, "cursor-blink-time"):
                state["cursor-blink-time"] = int(iface_gs.get_int("cursor-blink-time"))
        except Exception:
            pass
    return state


def apply_keyboard_gsettings(kb_gs: Any, iface_gs: Any, state: dict[str, Any]) -> None:
    """Commit staged keyboard repeat and cursor blink settings to GNOME GSettings."""
    if kb_gs is not None:
        try:
            if _schema_has_key(kb_gs, "repeat"):
                kb_gs.set_boolean("repeat", bool(state.get("repeat", True)))
        except Exception:
            pass
        try:
            if _schema_has_key(kb_gs, "delay"):
                kb_gs.set_uint("delay", max(100, min(2000, int(state.get("delay", 500)))))
        except Exception:
            pass
        try:
            if _schema_has_key(kb_gs, "repeat-interval"):
                kb_gs.set_uint("repeat-interval", max(10, min(500, int(state.get("repeat-interval", 30)))))
        except Exception:
            pass
    if iface_gs is not None:
        try:
            if _schema_has_key(iface_gs, "cursor-blink"):
                iface_gs.set_boolean("cursor-blink", bool(state.get("cursor-blink", True)))
        except Exception:
            pass
        try:
            if _schema_has_key(iface_gs, "cursor-blink-time"):
                iface_gs.set_int("cursor-blink-time", max(100, min(2500, int(state.get("cursor-blink-time", 1200)))))
        except Exception:
            pass


# ---------------------------------------------------------------------------
# Classic 2-Tab Windows 7 Keyboard Properties Dialog
# ---------------------------------------------------------------------------

class Aero7KeyboardPropertiesDialog(Aero7PropertySheetDialog):
    """
    1:1 Windows 7 Ultimate 'Keyboard Properties' 2-tab modal Property Sheet:
      - Tab 0: Speed (repeat delay, repeat rate, test input entry, cursor blink rate + preview)
      - Tab 1: Hardware (detected keyboard devices from `/proc/bus/input/devices` + properties)
    """

    def __init__(
        self,
        parent: Any = None,
        settings: Any | None = None,
        initial_tab: int = 0,
        on_applied: Callable[[], None] | None = None,
    ) -> None:
        ensure_controlpanel_css()
        self._parent_win = parent
        resolved_gs = (
            settings
            if settings is not None
            else (getattr(parent, "gsettings", None) if parent is not None else None)
        )
        if resolved_gs is None and _HAS_GTK:
            resolved_gs = load_aero7_gsettings()
        self._settings = resolved_gs
        self._kb_gs = load_gsettings_schema("org.gnome.desktop.peripherals.keyboard")
        self._iface_gs = load_gsettings_schema("org.gnome.desktop.interface")
        self._on_applied = on_applied
        self.i18n = BaseI18n(KEYBOARD_STRINGS, self._settings)
        t = self.i18n.t

        super().__init__(
            parent if isinstance(parent, Gtk.Window) else None,
            title=t("dlg.title"),
            icon_name="input-keyboard",
            width=snap_logical_dimension(DIALOG_WIDTH, 4),
            height=snap_logical_dimension(DIALOG_HEIGHT, 4),
            modal=True,
            resizable=False,
            white_client=False,
            show_close_button=True,
            ok_label=t("btn.ok"),
            cancel_label=t("btn.cancel"),
            apply_label=t("btn.apply"),
            show_apply=True,
        )
        self.add_css_class("cp-region-props-dialog")
        self.add_css_class("aero7-keyboard-props-dialog")
        for btn in (self.btn_ok, self.btn_cancel, self.btn_apply):
            btn.add_css_class("cp-b2-compact-btn")

        self._syncing = True
        self._destroyed = False
        self._staged: dict[str, Any] = read_keyboard_gsettings(self._kb_gs, self._iface_gs)
        self._blink_visible: bool = True
        self._blink_timer_id: int = 0
        self._blink_da: Any = None
        self._devices: list[dict[str, Any]] = detect_keyboard_devices()
        self._hw_prop_labels: dict[str, Any] = {}

        self._build_speed_tab()
        self._build_hardware_tab()

        self.notebook.set_current_page(max(0, min(1, int(initial_tab))))
        self._syncing = False
        self.set_dirty(False)
        self._restart_blink_timer()
        self.connect("destroy", self._on_dlg_destroy)

    def _mark_dirty(self) -> None:
        if not self._syncing:
            self.set_dirty(True)

    # ---- Tab 0: Speed ----

    def _build_speed_tab(self) -> None:
        t = self.i18n.t
        page = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=10)

        has_kb = self._kb_gs is not None
        has_iface = self._iface_gs is not None
        if not has_kb and not has_iface:
            warn = Gtk.Label(label=t("spd.schema_warn"), xalign=0.0)
            warn.add_css_class("cp-notice-bar")
            warn.set_wrap(True)
            page.append(warn)

        # GroupBox 1: Character repeat
        grp_rep_outer, grp_rep = self.make_groupbox(t("spd.grp_repeat"))
        grp_rep.set_spacing(6)
        page.append(grp_rep_outer)

        self._chk_repeat = Gtk.CheckButton(label=t("spd.enable_repeat"))
        self._chk_repeat.set_active(bool(self._staged["repeat"]))
        self._chk_repeat.set_sensitive(has_kb)
        grp_rep.append(self._chk_repeat)

        # Repeat delay slider
        delay_hdr = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
        delay_lbl = Gtk.Label(label=t("spd.delay_lbl"), xalign=0.0)
        delay_lbl.add_css_class("cp-field-key")
        delay_lbl.set_hexpand(True)
        delay_hdr.append(delay_lbl)
        self._delay_val_lbl = Gtk.Label(label=t("spd.delay_fmt", ms=self._staged["delay"]), xalign=1.0)
        self._delay_val_lbl.add_css_class("cp-slider-val")
        delay_hdr.append(self._delay_val_lbl)
        grp_rep.append(delay_hdr)

        delay_row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
        l_long = Gtk.Label(label=t("spd.delay_long"))
        l_long.add_css_class("aero7-dialog-sub")
        delay_row.append(l_long)

        self._sc_delay = Gtk.Scale.new_with_range(Gtk.Orientation.HORIZONTAL, 0.0, 10.0, 0.5)
        self._sc_delay.add_css_class("aero7-win7-scale")
        self._sc_delay.set_draw_value(False)
        self._sc_delay.set_hexpand(True)
        self._sc_delay.set_value(delay_ms_to_slider(self._staged["delay"]))
        self._sc_delay.set_sensitive(has_kb and bool(self._staged["repeat"]))
        for mark in (0.0, 3.33, 6.67, 10.0):
            self._sc_delay.add_mark(mark, Gtk.PositionType.BOTTOM, None)
        delay_row.append(self._sc_delay)

        l_short = Gtk.Label(label=t("spd.delay_short"))
        l_short.add_css_class("aero7-dialog-sub")
        delay_row.append(l_short)
        grp_rep.append(delay_row)

        # Repeat rate slider
        rate_hdr = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
        rate_hdr.set_margin_top(4)
        rate_lbl = Gtk.Label(label=t("spd.rate_lbl"), xalign=0.0)
        rate_lbl.add_css_class("cp-field-key")
        rate_lbl.set_hexpand(True)
        rate_hdr.append(rate_lbl)
        init_iv = max(1, int(self._staged["repeat-interval"]))
        self._rate_val_lbl = Gtk.Label(
            label=t("spd.rate_fmt", cps=int(round(1000.0 / init_iv)), ms=init_iv),
            xalign=1.0,
        )
        self._rate_val_lbl.add_css_class("cp-slider-val")
        rate_hdr.append(self._rate_val_lbl)
        grp_rep.append(rate_hdr)

        rate_row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
        l_slow = Gtk.Label(label=t("spd.rate_slow"))
        l_slow.add_css_class("aero7-dialog-sub")
        rate_row.append(l_slow)

        self._sc_rate = Gtk.Scale.new_with_range(Gtk.Orientation.HORIZONTAL, 0.0, 10.0, 0.5)
        self._sc_rate.add_css_class("aero7-win7-scale")
        self._sc_rate.set_draw_value(False)
        self._sc_rate.set_hexpand(True)
        self._sc_rate.set_value(repeat_interval_to_slider(self._staged["repeat-interval"]))
        self._sc_rate.set_sensitive(has_kb and bool(self._staged["repeat"]))
        for mark in (0.0, 2.5, 5.0, 7.5, 10.0):
            self._sc_rate.add_mark(mark, Gtk.PositionType.BOTTOM, None)
        rate_row.append(self._sc_rate)

        l_fast = Gtk.Label(label=t("spd.rate_fast"))
        l_fast.add_css_class("aero7-dialog-sub")
        rate_row.append(l_fast)
        grp_rep.append(rate_row)

        # Test input box
        test_lbl = Gtk.Label(label=t("spd.test_lbl"), xalign=0.0)
        test_lbl.add_css_class("cp-field-val")
        test_lbl.set_wrap(True)
        test_lbl.set_margin_top(6)
        grp_rep.append(test_lbl)

        self._test_entry = Gtk.Entry()
        self._test_entry.add_css_class("cp-inline-filter")
        self._test_entry.set_hexpand(True)
        self._test_entry.set_placeholder_text(t("spd.test_placeholder"))
        grp_rep.append(self._test_entry)

        def _on_repeat_toggled(chk: Any) -> None:
            en = bool(chk.get_active())
            self._staged["repeat"] = en
            self._sc_delay.set_sensitive(has_kb and en)
            self._sc_rate.set_sensitive(has_kb and en)
            self._mark_dirty()

        def _on_delay_changed(sc: Any) -> None:
            ms = slider_to_delay_ms(sc.get_value())
            self._staged["delay"] = ms
            self._delay_val_lbl.set_text(t("spd.delay_fmt", ms=ms))
            self._mark_dirty()

        def _on_rate_changed(sc: Any) -> None:
            ms = slider_to_repeat_interval(sc.get_value())
            self._staged["repeat-interval"] = ms
            self._rate_val_lbl.set_text(t("spd.rate_fmt", cps=int(round(1000.0 / max(1, ms))), ms=ms))
            self._mark_dirty()

        self._chk_repeat.connect("toggled", _on_repeat_toggled)
        self._sc_delay.connect("value-changed", _on_delay_changed)
        self._sc_rate.connect("value-changed", _on_rate_changed)

        # GroupBox 2: Cursor blink rate
        grp_blk_outer, grp_blk = self.make_groupbox(t("spd.grp_blink"))
        grp_blk.set_spacing(6)
        page.append(grp_blk_outer)

        blk_row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=10)
        blk_row.set_valign(Gtk.Align.CENTER)

        # Live blinking vertical cursor preview
        preview_box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL)
        preview_box.add_css_class("cp-win7-sunken-list")
        preview_box.set_valign(Gtk.Align.CENTER)
        self._blink_da = Gtk.DrawingArea()
        self._blink_da.set_content_width(28)
        self._blink_da.set_content_height(28)
        self._blink_da.set_draw_func(self._draw_blink_preview)
        preview_box.append(self._blink_da)
        blk_row.append(preview_box)

        blk_col = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=4)
        blk_col.set_hexpand(True)

        blk_top = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
        l_none = Gtk.Label(label=t("spd.blink_none"), xalign=0.0)
        l_none.add_css_class("aero7-dialog-sub")
        blk_top.append(l_none)

        self._sc_blink = Gtk.Scale.new_with_range(Gtk.Orientation.HORIZONTAL, 0.0, 10.0, 0.5)
        self._sc_blink.add_css_class("aero7-win7-scale")
        self._sc_blink.set_draw_value(False)
        self._sc_blink.set_hexpand(True)
        self._sc_blink.set_value(
            blink_to_slider(bool(self._staged["cursor-blink"]), int(self._staged["cursor-blink-time"]))
        )
        self._sc_blink.set_sensitive(has_iface)
        for mark in (0.0, 2.5, 5.0, 7.5, 10.0):
            self._sc_blink.add_mark(mark, Gtk.PositionType.BOTTOM, None)
        blk_top.append(self._sc_blink)

        l_bfast = Gtk.Label(label=t("spd.blink_fast"), xalign=1.0)
        l_bfast.add_css_class("aero7-dialog-sub")
        blk_top.append(l_bfast)
        blk_col.append(blk_top)

        self._blink_val_lbl = Gtk.Label(
            label=(
                t("spd.blink_fmt", ms=self._staged["cursor-blink-time"])
                if self._staged["cursor-blink"]
                else t("spd.blink_off")
            ),
            xalign=1.0,
        )
        self._blink_val_lbl.add_css_class("cp-slider-val")
        blk_col.append(self._blink_val_lbl)

        blk_row.append(blk_col)
        grp_blk.append(blk_row)

        def _on_blink_changed(sc: Any) -> None:
            enabled, ms = slider_to_blink(sc.get_value())
            self._staged["cursor-blink"] = enabled
            self._staged["cursor-blink-time"] = ms
            self._blink_val_lbl.set_text(t("spd.blink_fmt", ms=ms) if enabled else t("spd.blink_off"))
            self._restart_blink_timer()
            self._mark_dirty()

        self._sc_blink.connect("value-changed", _on_blink_changed)

        self.add_tab(t("tab.speed"), page)

    def _draw_blink_preview(self, _da: Any, cr: Any, w: int, h: int) -> None:
        cr.set_source_rgb(1.0, 1.0, 1.0)
        cr.rectangle(0, 0, w, h)
        cr.fill()
        if self._blink_visible or not self._staged.get("cursor-blink", True):
            cx = round(w / 2.0) + 0.5
            cr.set_source_rgb(0.08, 0.12, 0.18)
            cr.set_line_width(1.6)
            cr.move_to(cx, 5.0)
            cr.line_to(cx, h - 5.0)
            cr.stroke()
            # Classic subtle top/bottom I-beam serifs
            cr.set_line_width(1.0)
            cr.move_to(cx - 2.5, 5.5)
            cr.line_to(cx + 2.5, 5.5)
            cr.move_to(cx - 2.5, h - 5.5)
            cr.line_to(cx + 2.5, h - 5.5)
            cr.stroke()

    def _restart_blink_timer(self) -> None:
        if self._blink_timer_id:
            try:
                GLib.source_remove(self._blink_timer_id)
            except Exception:
                pass
            self._blink_timer_id = 0
        self._blink_visible = True
        if self._blink_da is not None:
            self._blink_da.queue_draw()
        if self._destroyed or not self._staged.get("cursor-blink", True):
            return
        half_ms = max(120, int(self._staged.get("cursor-blink-time", 1200)) // 2)

        def _toggle() -> bool:
            if self._destroyed:
                return False
            self._blink_visible = not self._blink_visible
            if self._blink_da is not None:
                self._blink_da.queue_draw()
            return True

        self._blink_timer_id = GLib.timeout_add(half_ms, _toggle)

    # ---- Tab 1: Hardware ----

    def _build_hardware_tab(self) -> None:
        t = self.i18n.t
        page = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=10)

        grp_dev_outer, grp_dev = self.make_groupbox(t("hw.grp_devices"))
        grp_dev.set_spacing(6)
        page.append(grp_dev_outer)

        desc = Gtk.Label(label=t("hw.desc"), xalign=0.0)
        desc.add_css_class("cp-field-val")
        desc.set_wrap(True)
        grp_dev.append(desc)

        list_frame = Gtk.Box(orientation=Gtk.Orientation.VERTICAL)
        list_frame.add_css_class("cp-win7-sunken-list")
        scroll = Gtk.ScrolledWindow()
        scroll.set_policy(Gtk.PolicyType.NEVER, Gtk.PolicyType.AUTOMATIC)
        scroll.set_min_content_height(132)
        scroll.set_max_content_height(156)
        scroll.set_hexpand(True)
        list_frame.append(scroll)

        lb = Gtk.ListBox()
        lb.add_css_class("cp-font-listbox")
        lb.set_selection_mode(Gtk.SelectionMode.SINGLE)
        scroll.set_child(lb)
        grp_dev.append(list_frame)

        # Device Properties GroupBox
        grp_prop_outer, grp_prop = self.make_groupbox(t("hw.grp_props"))
        grp_prop.set_spacing(4)
        page.append(grp_prop_outer)

        self._hw_prop_labels = {}
        for key, lbl_key in (
            ("name", "hw.prop_name"),
            ("bus_label", "hw.prop_bus"),
            ("phys", "hw.prop_location"),
            ("hw_id", "hw.prop_id"),
            ("event_node", "hw.prop_event"),
            ("status", "hw.prop_status"),
        ):
            row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
            kl = Gtk.Label(label=t(lbl_key), xalign=0.0)
            kl.add_css_class("cp-field-key")
            row.append(kl)
            vl = Gtk.Label(label=t("hw.unknown"), xalign=0.0)
            vl.add_css_class("cp-field-val")
            vl.set_hexpand(True)
            vl.set_ellipsize(Pango.EllipsizeMode.END)
            row.append(vl)
            grp_prop.append(row)
            self._hw_prop_labels[key] = vl

        row_map: dict[Any, dict[str, Any]] = {}

        def _show_device(dev: dict[str, Any] | None) -> None:
            unk = t("hw.unknown")
            if dev is None:
                for k, lbl in self._hw_prop_labels.items():
                    lbl.set_text(unk)
                return
            self._hw_prop_labels["name"].set_text(dev.get("name") or unk)
            self._hw_prop_labels["bus_label"].set_text(dev.get("bus_label") or unk)
            self._hw_prop_labels["phys"].set_text(dev.get("phys") or unk)
            self._hw_prop_labels["hw_id"].set_text(
                f"VID:{dev.get('vendor', '0000').upper()}  PID:{dev.get('product', '0000').upper()}"
            )
            self._hw_prop_labels["event_node"].set_text(dev.get("event_node") or unk)
            self._hw_prop_labels["status"].set_text(t("hw.status_ok"))

        if not self._devices:
            empty_row = Gtk.ListBoxRow()
            empty_row.set_selectable(False)
            em = Gtk.Label(label=t("hw.no_devices"), xalign=0.0)
            em.add_css_class("cp-page-subtitle")
            em.set_margin_top(10)
            em.set_margin_bottom(10)
            em.set_margin_start(10)
            em.set_wrap(True)
            empty_row.set_child(em)
            lb.append(empty_row)
            _show_device(None)
        else:
            for dev in self._devices:
                row = Gtk.ListBoxRow()
                hbox = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
                hbox.set_margin_top(4)
                hbox.set_margin_bottom(4)
                hbox.set_margin_start(8)
                hbox.set_margin_end(8)
                hbox.append(make_color_icon("input-keyboard", 18, "cp-cat-icon"))
                nl = Gtk.Label(label=dev["name"], xalign=0.0)
                nl.add_css_class("cp-field-val")
                nl.set_hexpand(True)
                nl.set_ellipsize(Pango.EllipsizeMode.END)
                hbox.append(nl)
                bl = Gtk.Label(label=dev["bus_label"], xalign=1.0)
                bl.add_css_class("aero7-dialog-sub")
                hbox.append(bl)
                row.set_child(hbox)
                lb.append(row)
                row_map[row] = dev

            def _on_sel(_box: Any, row: Any) -> None:
                _show_device(row_map.get(row))

            lb.connect("row-selected", _on_sel)
            first_row = lb.get_row_at_index(0)
            if first_row is not None:
                lb.select_row(first_row)

        self.add_tab(t("tab.hardware"), page)

    # ---- Apply & Lifecycle ----

    def on_apply_changes(self) -> bool:
        apply_keyboard_gsettings(self._kb_gs, self._iface_gs, self._staged)
        if self._parent_win is not None and hasattr(self._parent_win, "_show_notice"):
            self._parent_win._show_notice(self.i18n.t("notice.applied"))
        if callable(self._on_applied):
            try:
                self._on_applied()
            except Exception:
                pass
        return True

    def _on_dlg_destroy(self, *_args: Any) -> None:
        self._destroyed = True
        if self._blink_timer_id:
            try:
                GLib.source_remove(self._blink_timer_id)
            except Exception:
                pass
            self._blink_timer_id = 0
        if self._parent_win is not None and getattr(self._parent_win, "_keyboard_props_dlg", None) is self:
            self._parent_win._keyboard_props_dlg = None


def open_keyboard_properties_dialog(
    parent_win: Any = None,
    initial_tab: int = 0,
    settings: Any | None = None,
) -> Aero7KeyboardPropertiesDialog:
    """Open (or focus) the 2-tab Windows 7 Keyboard Properties modal sheet."""
    ensure_controlpanel_css()
    if parent_win is not None:
        existing = getattr(parent_win, "_keyboard_props_dlg", None)
        if existing is not None:
            try:
                existing.notebook.set_current_page(max(0, min(1, int(initial_tab))))
                existing.present()
                return existing
            except Exception:
                parent_win._keyboard_props_dlg = None

    dlg = Aero7KeyboardPropertiesDialog(
        parent=parent_win,
        settings=settings,
        initial_tab=initial_tab,
    )
    if parent_win is not None:
        parent_win._keyboard_props_dlg = dlg
    dlg.present()
    return dlg
