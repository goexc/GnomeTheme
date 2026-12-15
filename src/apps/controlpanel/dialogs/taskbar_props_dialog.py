#!/usr/bin/env python3
"""
Aero7 Control Panel - Classic 3-Tab Windows 7 Taskbar and Start Menu Properties Dialog.

Implements:
  - `Aero7TaskbarPropertiesDialog(Aero7PropertySheetDialog)`:
      * Tab 1 (Taskbar): lock, auto-hide, small icons, edge location (bottom/top),
        button combine mode (always/when-full/never), Notification Area "Customize..."
        button, and Aero Peek desktop preview toggle.
      * Tab 2 (Start Menu): primary power button action (6 Win7 actions), classic
        desktop notification balloons toggle, and multi-monitor taskbar mode.
      * Tab 3 (Toolbars): Quick Launch Flip 3D button, Desktop icons toggle, and
        link to Aero7 Glass Extension Advanced Preferences.
  - `Aero7NotificationIconsDialog(Aero7DialogWindow)`:
      * Per-tray-icon 3-state visibility editor (`show` / `hide` / `notifications-only`)
        persisted to `tray-icon-visibility` JSON + synchronized `pinned-sni-ids`.
  - Pure stdlib helpers (`load_tray_visibility_map`, `serialize_tray_visibility_map`,
    `sync_pinned_sni_ids_with_visibility`, `read_taskbar_gsettings`,
    `apply_taskbar_gsettings`) testable headlessly without a GTK display.

Strictly adheres to ADR-0003: zero inline Python CSS (reuses shared priority-810/812
stylesheets at pure 9pt typography) and `snap_logical_dimension(..., 4)` dialog sizing.
"""

from __future__ import annotations

import json
from typing import Any, Callable

try:
    import gi

    gi.require_version("Gtk", "4.0")
    gi.require_version("Gdk", "4.0")
    gi.require_version("Gio", "2.0")
    gi.require_version("Pango", "1.0")

    from gi.repository import Gdk, Gio, GLib, Gtk, Pango  # noqa: E402

    _HAS_GTK = True
except Exception:  # pragma: no cover - headless unit test fallback without PyGObject
    gi = None  # type: ignore[assignment]
    Gdk = Gio = GLib = Gtk = Pango = None  # type: ignore[assignment]
    _HAS_GTK = False

if _HAS_GTK:
    from common.aero7_window import (  # noqa: E402
        Aero7DialogWindow,
        Aero7PropertySheetDialog,
        BaseI18n,
        load_aero7_gsettings,
        make_color_icon,
        snap_logical_dimension,
    )
    from .. import ensure_controlpanel_css  # noqa: E402
    from ..backend.personalize_backend import _schema_has_key  # noqa: E402
    from ..backend.system_backend import spawn_detached  # noqa: E402
else:  # pragma: no cover - headless pure-Python fallback

    class Aero7DialogWindow:  # type: ignore[no-redef]
        pass

    class Aero7PropertySheetDialog(Aero7DialogWindow):  # type: ignore[no-redef]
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

    def spawn_detached(*_args: Any, **_kwargs: Any) -> tuple[bool, str]:  # type: ignore[misc]
        return False, ""


# ---------------------------------------------------------------------------
# Frozen M20 Constants & Schema Choices
# ---------------------------------------------------------------------------

DIALOG_WIDTH = 520
DIALOG_HEIGHT = 580
NOTIF_DIALOG_WIDTH = 560
NOTIF_DIALOG_HEIGHT = 480

TASKBAR_POSITIONS: tuple[str, ...] = ("bottom", "top")
TASKBAR_COMBINE_MODES: tuple[str, ...] = ("always", "when-full", "never")
START_POWER_ACTIONS: tuple[str, ...] = (
    "shutdown",
    "switch-user",
    "log-off",
    "lock",
    "restart",
    "sleep",
)
MULTI_MONITOR_MODES: tuple[str, ...] = (
    "primary-only",
    "all-mirrors",
    "per-monitor",
)
TRAY_VISIBILITY_MODES: tuple[str, ...] = (
    "show",
    "hide",
    "notifications-only",
)
DEFAULT_TRAY_VISIBILITY_MODE = "notifications-only"

BUILTIN_TRAY_ICONS: tuple[tuple[str, str, str], ...] = (
    ("action-center", "notif.sys.action_center", "dialog-information"),
    ("network", "notif.sys.network", "network-workgroup"),
    ("volume", "notif.sys.volume", "audio-volume-high"),
    ("power", "notif.sys.power", "battery-good"),
    ("input-method", "notif.sys.input_method", "input-keyboard"),
)
BUILTIN_TRAY_ICON_IDS: frozenset[str] = frozenset(item[0] for item in BUILTIN_TRAY_ICONS)

TASKBAR_PROPS_DEFAULTS: dict[str, Any] = {
    "taskbar-locked": True,
    "taskbar-auto-hide": False,
    "taskbar-small-icons": False,
    "taskbar-position": "bottom",
    "taskbar-combine-mode": "always",
    "enable-aero-peek": True,
    "start-menu-power-action": "shutdown",
    "enable-balloon-tips": True,
    "multi-monitor-taskbar-mode": "primary-only",
    "show-taskbar-flip3d-button": False,
    "enable-desktop-icons": True,
    "tray-icon-visibility": {},
    "pinned-sni-ids": [],
}


# ---------------------------------------------------------------------------
# Self-Contained 5-Language Localization (Zero Edits to cp_i18n.py)
# ---------------------------------------------------------------------------

TASKBAR_PROPS_STRINGS: dict[str, dict[str, str]] = {
    "en": {
        "dlg.title": "Taskbar and Start Menu Properties",
        "btn.ok": "OK",
        "btn.cancel": "Cancel",
        "btn.apply": "Apply",
        "tab.taskbar": "Taskbar",
        "tab.start_menu": "Start Menu",
        "tab.toolbars": "Toolbars",
        "tb.grp_appearance": "Taskbar appearance",
        "tb.lock": "Lock the taskbar",
        "tb.auto_hide": "Auto-hide the taskbar",
        "tb.small_icons": "Use small icons",
        "tb.position_lbl": "Taskbar location on screen:",
        "tb.pos.bottom": "Bottom",
        "tb.pos.top": "Top",
        "tb.combine_lbl": "Taskbar buttons:",
        "tb.combine.always": "Always combine, hide labels",
        "tb.combine.when-full": "Combine when taskbar is full",
        "tb.combine.never": "Never combine",
        "tb.grp_notif": "Notification area",
        "tb.notif_desc": "Customize which icons and notifications appear in the notification area.",
        "tb.notif_summary": "{count} icon visibility rule(s) configured",
        "tb.btn_customize": "Customize...",
        "tb.grp_peek": "Preview desktop with Aero Peek",
        "tb.peek_desc": "Temporarily view the desktop when you move your mouse to the Show desktop button at the end of the taskbar.",
        "tb.peek_check": "Use Aero Peek to preview the desktop",
        "sm.grp_power": "Start Menu power button",
        "sm.power_lbl": "Power button action:",
        "sm.power.shutdown": "Shut down",
        "sm.power.switch-user": "Switch user",
        "sm.power.log-off": "Log off",
        "sm.power.lock": "Lock",
        "sm.power.restart": "Restart",
        "sm.power.sleep": "Sleep",
        "sm.privacy_hint": "Press the Windows (Super) key to open the Start Menu. Jump Lists store pinned and recently opened items per app.",
        "sm.grp_notif": "Notifications",
        "sm.balloon_check": "Show classic notification area balloon tips",
        "sm.balloon_desc": "Display Windows 7 pointed notification balloons above the system tray (automatically silenced in Do Not Disturb mode).",
        "sm.grp_multimon": "Multiple displays",
        "sm.multimon_lbl": "Multi-monitor taskbar mode:",
        "sm.multimon.primary-only": "Primary display only",
        "sm.multimon.all-mirrors": "All displays (mirror buttons)",
        "sm.multimon.per-monitor": "Per-monitor window buttons",
        "sm.multimon_desc": "Choose how the Aero7 taskbar appears when secondary monitors are connected.",
        "tlb.desc": "Select which toolbars and desktop elements to integrate with the taskbar.",
        "tlb.grp_items": "Classic toolbars",
        "tlb.flip3d_btn": "Quick Launch — Show Flip 3D button next to Start Orb",
        "tlb.desktop_icons": "Desktop — Show native Aero7 desktop icons",
        "tlb.builtin_note": "Clock, Input Language Indicator, Action Center, Network, Volume, and Power are built into the notification area.",
        "tlb.grp_advanced": "Aero7 Glass extension preferences",
        "tlb.advanced_desc": "Configure GLSL frosted glass shaders, window titlebar blur rules, and keyboard shortcuts.",
        "tlb.open_ext_prefs": "Open Aero7 Glass Extension Advanced Preferences...",
        "notif.title": "Notification Area Icons",
        "notif.header": "Select which icons and notifications appear on the taskbar.",
        "notif.col_icons": "Icons",
        "notif.col_behaviors": "Behaviors",
        "notif.mode.show": "Show icon and notifications",
        "notif.mode.hide": "Hide icon and notifications",
        "notif.mode.notifications-only": "Only show notifications",
        "notif.add_placeholder": "Add app/SNI icon ID (e.g. obs, telegram)...",
        "notif.btn_add": "Add",
        "notif.btn_restore": "Restore default icon behaviors",
        "notif.sys.action_center": "Action Center",
        "notif.sys.network": "Network",
        "notif.sys.volume": "Volume",
        "notif.sys.power": "Power",
        "notif.sys.input_method": "Input Language Indicator",
        "notice.applied": "Taskbar and Start Menu properties applied.",
        "notice.prefs_missing": "Unable to launch Aero7 Extension Preferences ({cmd}).",
    },
    "zh-CN": {
        "dlg.title": "任务栏和「开始」菜单属性",
        "btn.ok": "确定",
        "btn.cancel": "取消",
        "btn.apply": "应用(A)",
        "tab.taskbar": "任务栏",
        "tab.start_menu": "「开始」菜单",
        "tab.toolbars": "工具栏",
        "tb.grp_appearance": "任务栏外观",
        "tb.lock": "锁定任务栏(L)",
        "tb.auto_hide": "自动隐藏任务栏(U)",
        "tb.small_icons": "使用小图标(I)",
        "tb.position_lbl": "屏幕上的任务栏位置(T):",
        "tb.pos.bottom": "底部",
        "tb.pos.top": "顶部",
        "tb.combine_lbl": "任务栏按钮(B):",
        "tb.combine.always": "始终合并、隐藏标签",
        "tb.combine.when-full": "当任务栏被占满时合并",
        "tb.combine.never": "从不合并",
        "tb.grp_notif": "通知区域",
        "tb.notif_desc": "自定义在通知区域中显示的图标和通知。",
        "tb.notif_summary": "已配置 {count} 项托盘图标显示规则",
        "tb.btn_customize": "自定义(C)...",
        "tb.grp_peek": "使用 Aero Peek 预览桌面",
        "tb.peek_desc": "当鼠标移至任务栏末端的「显示桌面」按钮上时，临时查看桌面。",
        "tb.peek_check": "使用 Aero Peek 预览桌面(P)",
        "sm.grp_power": "「开始」菜单电源按钮",
        "sm.power_lbl": "电源按钮操作(P):",
        "sm.power.shutdown": "关机",
        "sm.power.switch-user": "切换用户",
        "sm.power.log-off": "注销",
        "sm.power.lock": "锁定",
        "sm.power.restart": "重新启动",
        "sm.power.sleep": "睡眠",
        "sm.privacy_hint": "按 Windows (Super) 键打开「开始」菜单。跳转列表将按应用保存固定项目与最近打开的文件。",
        "sm.grp_notif": "通知气球",
        "sm.balloon_check": "启用经典通知区域气球提示",
        "sm.balloon_desc": "在系统托盘上方弹出经典 Windows 7 尖角语音气球通知（勿扰模式下自动静音）。",
        "sm.grp_multimon": "多显示器",
        "sm.multimon_lbl": "多显示器任务栏模式:",
        "sm.multimon.primary-only": "仅主显示器",
        "sm.multimon.all-mirrors": "所有显示器（镜像任务栏按钮）",
        "sm.multimon.per-monitor": "按显示器独立显示窗口按钮",
        "sm.multimon_desc": "选择连接副屏时 Aero7 任务栏的显示布局。",
        "tlb.desc": "选择要添加到任务栏的工具栏和桌面组件。",
        "tlb.grp_items": "经典工具栏",
        "tlb.flip3d_btn": "快速启动 — 在开始圆球旁显示 Flip 3D 按钮",
        "tlb.desktop_icons": "桌面 — 显示原生 Aero7 桌面图标",
        "tlb.builtin_note": "时钟、输入法语言栏、操作中心、网络、音量与电源已原生集成于通知区域。",
        "tlb.grp_advanced": "Aero7 Glass 扩展高级设置",
        "tlb.advanced_desc": "配置 GLSL 毛玻璃着色器、窗口标题栏模糊匹配规则与全局快捷键。",
        "tlb.open_ext_prefs": "打开 Aero7 Glass 扩展高级首选项...",
        "notif.title": "通知区域图标",
        "notif.header": "选择在任务栏上显示的图标和通知。",
        "notif.col_icons": "图标",
        "notif.col_behaviors": "行为",
        "notif.mode.show": "显示图标和通知",
        "notif.mode.hide": "隐藏图标和通知",
        "notif.mode.notifications-only": "仅显示通知",
        "notif.add_placeholder": "输入应用/SNI 图标 ID（例如 obs、telegram）...",
        "notif.btn_add": "添加",
        "notif.btn_restore": "还原默认图标行为",
        "notif.sys.action_center": "操作中心",
        "notif.sys.network": "网络",
        "notif.sys.volume": "音量",
        "notif.sys.power": "电源",
        "notif.sys.input_method": "语言栏输入法指示器",
        "notice.applied": "已应用任务栏和「开始」菜单属性。",
        "notice.prefs_missing": "无法启动 Aero7 扩展高级设置（{cmd}）。",
    },
    "zh-TW": {
        "dlg.title": "工作列和 [開始] 功能表內容",
        "btn.ok": "確定",
        "btn.cancel": "取消",
        "btn.apply": "套用(A)",
        "tab.taskbar": "工作列",
        "tab.start_menu": "[開始] 功能表",
        "tab.toolbars": "工具列",
        "tb.grp_appearance": "工作列外觀",
        "tb.lock": "鎖定工作列(L)",
        "tb.auto_hide": "自動隱藏工作列(U)",
        "tb.small_icons": "使用小圖示(I)",
        "tb.position_lbl": "工作列在螢幕上的位置(T):",
        "tb.pos.bottom": "底部",
        "tb.pos.top": "頂端",
        "tb.combine_lbl": "工作列按鈕(B):",
        "tb.combine.always": "一律合併、隱藏標籤",
        "tb.combine.when-full": "工作列滿時合併",
        "tb.combine.never": "永不合併",
        "tb.grp_notif": "通知區域",
        "tb.notif_desc": "自訂通知區域中顯示的圖示和通知。",
        "tb.notif_summary": "已設定 {count} 項系統匣圖示顯示規則",
        "tb.btn_customize": "自訂(C)...",
        "tb.grp_peek": "使用 Aero Peek 預覽桌面",
        "tb.peek_desc": "將滑鼠移到工作列尾端的 [顯示桌面] 按鈕上時，暫時檢視桌面。",
        "tb.peek_check": "使用 Aero Peek 預覽桌面(P)",
        "sm.grp_power": "[開始] 功能表電源按鈕",
        "sm.power_lbl": "電源按鈕動作(P):",
        "sm.power.shutdown": "關機",
        "sm.power.switch-user": "切換使用者",
        "sm.power.log-off": "登出",
        "sm.power.lock": "鎖定",
        "sm.power.restart": "重新啟動",
        "sm.power.sleep": "睡眠",
        "sm.privacy_hint": "按 Windows (Super) 鍵可開啟 [開始] 功能表。捷徑清單會依應用程式儲存釘選與最近開啟的項目。",
        "sm.grp_notif": "通知氣球",
        "sm.balloon_check": "顯示經典通知區域氣球提示",
        "sm.balloon_desc": "於系統匣上方顯示經典 Windows 7 尖角語音氣球通知（勿擾模式自動靜音）。",
        "sm.grp_multimon": "多部顯示器",
        "sm.multimon_lbl": "多顯示器工作列模式:",
        "sm.multimon.primary-only": "僅主要顯示器",
        "sm.multimon.all-mirrors": "所有顯示器（鏡像工作列按鈕）",
        "sm.multimon.per-monitor": "依顯示器獨立顯示視窗按鈕",
        "sm.multimon_desc": "選擇連接次要顯示器時 Aero7 工作列的呈現方式。",
        "tlb.desc": "選取要新增到工作列的工具列與桌面元件。",
        "tlb.grp_items": "經典工具列",
        "tlb.flip3d_btn": "快速啟動 — 在開始圓球旁顯示 Flip 3D 按鈕",
        "tlb.desktop_icons": "桌面 — 顯示原生 Aero7 桌面圖示",
        "tlb.builtin_note": "時鐘、輸入法語言列、行動作業中心、網路、音量與電源已內建於通知區域。",
        "tlb.grp_advanced": "Aero7 Glass 擴充功能進階設定",
        "tlb.advanced_desc": "設定 GLSL 毛玻璃著色器、視窗標題列模糊規則與快速鍵。",
        "tlb.open_ext_prefs": "開啟 Aero7 Glass 擴充功能進階偏好設定...",
        "notif.title": "通知區域圖示",
        "notif.header": "選取要顯示在工作列上的圖示和通知。",
        "notif.col_icons": "圖示",
        "notif.col_behaviors": "行為",
        "notif.mode.show": "顯示圖示和通知",
        "notif.mode.hide": "隱藏圖示和通知",
        "notif.mode.notifications-only": "僅顯示通知",
        "notif.add_placeholder": "輸入應用程式/SNI 圖示 ID（例如 obs、telegram）...",
        "notif.btn_add": "新增",
        "notif.btn_restore": "還原預設圖示行為",
        "notif.sys.action_center": "行動作業中心",
        "notif.sys.network": "網路",
        "notif.sys.volume": "音量",
        "notif.sys.power": "電源",
        "notif.sys.input_method": "語言列輸入法指示器",
        "notice.applied": "已套用工作列和 [開始] 功能表內容。",
        "notice.prefs_missing": "無法啟動 Aero7 擴充功能進階設定（{cmd}）。",
    },
    "ja": {
        "dlg.title": "タスク バーと [スタート] メニューのプロパティ",
        "btn.ok": "OK",
        "btn.cancel": "キャンセル",
        "btn.apply": "適用(A)",
        "tab.taskbar": "タスク バー",
        "tab.start_menu": "[スタート] メニュー",
        "tab.toolbars": "ツール バー",
        "tb.grp_appearance": "タスク バーのデザイン",
        "tb.lock": "タスク バーを固定する(L)",
        "tb.auto_hide": "タスク バーを自動的に隠す(U)",
        "tb.small_icons": "小さいアイコンを使う(I)",
        "tb.position_lbl": "画面上のタスク バーの位置(T):",
        "tb.pos.bottom": "下",
        "tb.pos.top": "上",
        "tb.combine_lbl": "タスク バーのボタン(B):",
        "tb.combine.always": "常に結合、ラベルを非表示",
        "tb.combine.when-full": "タスク バーがいっぱいの場合に結合",
        "tb.combine.never": "結合しない",
        "tb.grp_notif": "通知領域",
        "tb.notif_desc": "通知領域に表示するアイコンと通知をカスタマイズします。",
        "tb.notif_summary": "{count} 件のトレイ アイコン表示ルールを設定済み",
        "tb.btn_customize": "カスタマイズ(C)...",
        "tb.grp_peek": "Aero Peek でデスクトップをプレビューする",
        "tb.peek_desc": "タスク バーの端にある [デスクトップの表示] ボタンにマウスを移動したときに一時的にデスクトップを表示します。",
        "tb.peek_check": "Aero Peek を使ってデスクトップをプレビューする(P)",
        "sm.grp_power": "[スタート] メニューの電源ボタン",
        "sm.power_lbl": "電源ボタンの操作(P):",
        "sm.power.shutdown": "シャットダウン",
        "sm.power.switch-user": "ユーザーの切り替え",
        "sm.power.log-off": "ログオフ",
        "sm.power.lock": "ロック",
        "sm.power.restart": "再起動",
        "sm.power.sleep": "スリープ",
        "sm.privacy_hint": "Windows (Super) キーで [スタート] メニューを開きます。ジャンプ リストはアプリごとにピン留め項目と最近使った項目を記憶します。",
        "sm.grp_notif": "通知バルーン",
        "sm.balloon_check": "クラシック通知領域バルーン ヒントを表示する",
        "sm.balloon_desc": "システム トレイ上に Windows 7 風の吹き出し通知を表示します（応答不可モード時は自動抑制）。",
        "sm.grp_multimon": "マルチ ディスプレイ",
        "sm.multimon_lbl": "マルチモニター タスク バー モード:",
        "sm.multimon.primary-only": "プライマリ ディスプレイのみ",
        "sm.multimon.all-mirrors": "すべてのディスプレイ（ボタンをミラー）",
        "sm.multimon.per-monitor": "モニターごとにウィンドウ ボタンを表示",
        "sm.multimon_desc": "サブ モニター接続時の Aero7 タスク バーの動作を選択します。",
        "tlb.desc": "タスク バーに追加するツール バーおよびデスクトップ項目を選択します。",
        "tlb.grp_items": "クラシック ツール バー",
        "tlb.flip3d_btn": "クイック起動 — スタート ボタン横に Flip 3D ボタンを表示",
        "tlb.desktop_icons": "デスクトップ — ネイティブ Aero7 デスクトップ アイコンを表示",
        "tlb.builtin_note": "時計、入力言語インジケーター、アクション センター、ネットワーク、音量、電源は通知領域に標準統合されています。",
        "tlb.grp_advanced": "Aero7 Glass 拡張機能の高度な設定",
        "tlb.advanced_desc": "GLSL すりガラス シェーダー、ウィンドウ タイトルバーぼかし、ショートカットを設定します。",
        "tlb.open_ext_prefs": "Aero7 Glass 拡張機能の高度な設定を開く...",
        "notif.title": "通知領域アイコン",
        "notif.header": "タスク バーに表示するアイコンと通知を選択します。",
        "notif.col_icons": "アイコン",
        "notif.col_behaviors": "動作",
        "notif.mode.show": "アイコンと通知を表示",
        "notif.mode.hide": "アイコンと通知を非表示",
        "notif.mode.notifications-only": "通知のみを表示",
        "notif.add_placeholder": "アプリ/SNI アイコン ID を追加（例: obs, telegram）...",
        "notif.btn_add": "追加",
        "notif.btn_restore": "既定のアイコンの動作を復元する",
        "notif.sys.action_center": "アクション センター",
        "notif.sys.network": "ネットワーク",
        "notif.sys.volume": "音量",
        "notif.sys.power": "電源",
        "notif.sys.input_method": "入力言語インジケーター",
        "notice.applied": "タスク バーと [スタート] メニューのプロパティを適用しました。",
        "notice.prefs_missing": "Aero7 拡張機能の高度な設定を起動できませんでした ({cmd})。",
    },
    "ko": {
        "dlg.title": "작업 표시줄 및 시작 메뉴 속성",
        "btn.ok": "확인",
        "btn.cancel": "취소",
        "btn.apply": "적용(A)",
        "tab.taskbar": "작업 표시줄",
        "tab.start_menu": "시작 메뉴",
        "tab.toolbars": "도구 모음",
        "tb.grp_appearance": "작업 표시줄 모양",
        "tb.lock": "작업 표시줄 잠금(L)",
        "tb.auto_hide": "작업 표시줄 자동 숨기기(U)",
        "tb.small_icons": "작은 아이콘 사용(I)",
        "tb.position_lbl": "화면에 표시할 작업 표시줄 위치(T):",
        "tb.pos.bottom": "아래쪽",
        "tb.pos.top": "위쪽",
        "tb.combine_lbl": "작업 표시줄 단추(B):",
        "tb.combine.always": "항상 단추 하나로 표시, 레이블 숨기기",
        "tb.combine.when-full": "작업 표시줄이 꽉 찼을 때 단추 하나로 표시",
        "tb.combine.never": "단추 하나로 표시 안 함",
        "tb.grp_notif": "알림 영역",
        "tb.notif_desc": "알림 영역에 표시되는 아이콘 및 알림을 사용자 지정합니다.",
        "tb.notif_summary": "{count}개의 트레이 아이콘 표시 규칙이 구성됨",
        "tb.btn_customize": "사용자 지정(C)...",
        "tb.grp_peek": "Aero Peek를 사용하여 바탕 화면 미리 보기",
        "tb.peek_desc": "마우스를 작업 표시줄 끝의 바탕 화면 보기 단추로 이동하면 일시적으로 바탕 화면을 봅니다.",
        "tb.peek_check": "Aero Peek를 사용하여 바탕 화면 미리 보기(P)",
        "sm.grp_power": "시작 메뉴 전원 단추",
        "sm.power_lbl": "전원 단추 동작(P):",
        "sm.power.shutdown": "시스템 종료",
        "sm.power.switch-user": "사용자 전환",
        "sm.power.log-off": "로그오프",
        "sm.power.lock": "잠금",
        "sm.power.restart": "다시 시작",
        "sm.power.sleep": "절전",
        "sm.privacy_hint": "Windows (Super) 키를 눌러 시작 메뉴를 엽니다. 점프 목록은 앱별 고정 항목과 최근 항목을 저장합니다.",
        "sm.grp_notif": "알림 풍선",
        "sm.balloon_check": "클래식 알림 영역 풍선 팁 표시",
        "sm.balloon_desc": "시스템 트레이 위에 클래식 Windows 7 말풍선 알림을 표시합니다(방해 금지 모드에서는 자동 억제).",
        "sm.grp_multimon": "다중 디스플레이",
        "sm.multimon_lbl": "다중 모니터 작업 표시줄 모드:",
        "sm.multimon.primary-only": "주 디스플레이만",
        "sm.multimon.all-mirrors": "모든 디스플레이(단추 미러링)",
        "sm.multimon.per-monitor": "모니터별 창 단추 표시",
        "sm.multimon_desc": "보조 모니터가 연결된 경우 Aero7 작업 표시줄 표시 방식을 선택합니다.",
        "tlb.desc": "작업 표시줄에 추가할 도구 모음 및 바탕 화면 요소를 선택합니다.",
        "tlb.grp_items": "클래식 도구 모음",
        "tlb.flip3d_btn": "빠른 실행 — 시작 단추 옆에 Flip 3D 단추 표시",
        "tlb.desktop_icons": "바탕 화면 — 네이티브 Aero7 바탕 화면 아이콘 표시",
        "tlb.builtin_note": "시계, 입력 언어 표시기, 관리 센터, 네트워크, 볼륨, 전원은 알림 영역에 기본 통합되어 있습니다.",
        "tlb.grp_advanced": "Aero7 Glass 확장 고급 기본 설정",
        "tlb.advanced_desc": "GLSL 불투명 유리 셰이더, 창 제목 표시줄 흐림 규칙 및 단축키를 구성합니다.",
        "tlb.open_ext_prefs": "Aero7 Glass 확장 고급 기본 설정 열기...",
        "notif.title": "알림 영역 아이콘",
        "notif.header": "작업 표시줄에 표시할 아이콘 및 알림을 선택합니다.",
        "notif.col_icons": "아이콘",
        "notif.col_behaviors": "동작",
        "notif.mode.show": "아이콘 및 알림 표시",
        "notif.mode.hide": "아이콘 및 알림 숨기기",
        "notif.mode.notifications-only": "알림만 표시",
        "notif.add_placeholder": "앱/SNI 아이콘 ID 추가 (예: obs, telegram)...",
        "notif.btn_add": "추가",
        "notif.btn_restore": "기본 아이콘 동작 복원",
        "notif.sys.action_center": "관리 센터",
        "notif.sys.network": "네트워크",
        "notif.sys.volume": "볼륨",
        "notif.sys.power": "전원",
        "notif.sys.input_method": "입력 언어 표시기",
        "notice.applied": "작업 표시줄 및 시작 메뉴 속성이 적용되었습니다.",
        "notice.prefs_missing": "Aero7 확장 고급 기본 설정을 실행할 수 없습니다({cmd}).",
    },
}


# ---------------------------------------------------------------------------
# Pure Headless Helpers (Testable Without Display / PyGObject)
# ---------------------------------------------------------------------------

def load_tray_visibility_map(raw: str | dict[str, Any] | None) -> dict[str, str]:
    """
    Parse and sanitize `tray-icon-visibility` JSON string (or dict) into
    `{icon_id: 'show' | 'hide' | 'notifications-only'}`.
    """
    if raw is None:
        return {}
    parsed: Any
    if isinstance(raw, dict):
        parsed = raw
    elif isinstance(raw, str):
        text = raw.strip()
        if not text:
            return {}
        try:
            parsed = json.loads(text)
        except Exception:
            return {}
    else:
        return {}

    if not isinstance(parsed, dict):
        return {}

    valid_set = set(TRAY_VISIBILITY_MODES)
    out: dict[str, str] = {}
    for k, v in parsed.items():
        if not isinstance(k, str) or not isinstance(v, str):
            continue
        norm_k = k.strip()
        norm_v = v.strip().lower()
        if norm_k and norm_v in valid_set:
            out[norm_k] = norm_v
    return out


def serialize_tray_visibility_map(mapping: dict[str, str] | None) -> str:
    """Serialize sanitized tray visibility mapping to canonical deterministic JSON."""
    cleaned = load_tray_visibility_map(mapping)
    return json.dumps(cleaned, ensure_ascii=False, sort_keys=True)


def sync_pinned_sni_ids_with_visibility(
    current_pinned: list[str] | tuple[str, ...] | None,
    visibility_map: dict[str, str] | None,
    *,
    builtin_ids: frozenset[str] | set[str] = BUILTIN_TRAY_ICON_IDS,
) -> list[str]:
    """
    Synchronize `pinned-sni-ids` string array with `tray-icon-visibility`:
      - Non-builtin IDs marked `'show'` are ensured present in `pinned-sni-ids`.
      - IDs marked `'hide'` or `'notifications-only'` are removed from `pinned-sni-ids`.
      - Existing ordering of remaining pinned items is preserved without duplicates.
    """
    vis = load_tray_visibility_map(visibility_map)
    out: list[str] = []
    seen: set[str] = set()

    for raw_id in (current_pinned or ()):
        if not isinstance(raw_id, str):
            continue
        item_id = raw_id.strip()
        if not item_id or item_id in seen:
            continue
        mode = vis.get(item_id)
        if mode in ("hide", "notifications-only"):
            continue
        out.append(item_id)
        seen.add(item_id)

    for item_id in sorted(vis.keys()):
        if item_id in builtin_ids or item_id in seen:
            continue
        if vis[item_id] == "show":
            out.append(item_id)
            seen.add(item_id)

    return out


def _safe_get_bool(gs: Any, key: str, default: bool) -> bool:
    if gs is None or not _schema_has_key(gs, key):
        return default
    try:
        return bool(gs.get_boolean(key))
    except Exception:
        return default


def _safe_get_choice(gs: Any, key: str, valid: tuple[str, ...], default: str) -> str:
    if gs is None or not _schema_has_key(gs, key):
        return default
    try:
        val = str(gs.get_string(key) or "").strip()
        return val if val in valid else default
    except Exception:
        return default


def read_taskbar_gsettings(gs: Any) -> dict[str, Any]:
    """Read all M20 Taskbar / Start Menu / Toolbars keys with graceful schema fallback."""
    tray_raw = "{}"
    if gs is not None and _schema_has_key(gs, "tray-icon-visibility"):
        try:
            tray_raw = str(gs.get_string("tray-icon-visibility") or "{}")
        except Exception:
            tray_raw = "{}"

    pinned: list[str] = []
    if gs is not None and _schema_has_key(gs, "pinned-sni-ids"):
        try:
            raw_list = gs.get_strv("pinned-sni-ids")
            pinned = [str(x).strip() for x in raw_list if str(x).strip()]
        except Exception:
            pinned = []

    return {
        "taskbar-locked": _safe_get_bool(gs, "taskbar-locked", True),
        "taskbar-auto-hide": _safe_get_bool(gs, "taskbar-auto-hide", False),
        "taskbar-small-icons": _safe_get_bool(gs, "taskbar-small-icons", False),
        "taskbar-position": _safe_get_choice(gs, "taskbar-position", TASKBAR_POSITIONS, "bottom"),
        "taskbar-combine-mode": _safe_get_choice(gs, "taskbar-combine-mode", TASKBAR_COMBINE_MODES, "always"),
        "enable-aero-peek": _safe_get_bool(gs, "enable-aero-peek", True),
        "start-menu-power-action": _safe_get_choice(gs, "start-menu-power-action", START_POWER_ACTIONS, "shutdown"),
        "enable-balloon-tips": _safe_get_bool(gs, "enable-balloon-tips", True),
        "multi-monitor-taskbar-mode": _safe_get_choice(
            gs, "multi-monitor-taskbar-mode", MULTI_MONITOR_MODES, "primary-only"
        ),
        "show-taskbar-flip3d-button": _safe_get_bool(gs, "show-taskbar-flip3d-button", False),
        "enable-desktop-icons": _safe_get_bool(gs, "enable-desktop-icons", True),
        "tray-icon-visibility": load_tray_visibility_map(tray_raw),
        "pinned-sni-ids": pinned,
    }


def apply_taskbar_gsettings(gs: Any, state: dict[str, Any]) -> list[str]:
    """Write staged Taskbar / Start Menu / Toolbars values to GSettings; return keys written."""
    if gs is None:
        return []
    written: list[str] = []

    bool_keys = (
        "taskbar-locked",
        "taskbar-auto-hide",
        "taskbar-small-icons",
        "enable-aero-peek",
        "enable-balloon-tips",
        "show-taskbar-flip3d-button",
        "enable-desktop-icons",
    )
    for key in bool_keys:
        if key in state and _schema_has_key(gs, key):
            val = bool(state[key])
            try:
                if gs.get_boolean(key) != val:
                    gs.set_boolean(key, val)
                    written.append(key)
            except Exception:
                pass

    choice_specs = (
        ("taskbar-position", TASKBAR_POSITIONS),
        ("taskbar-combine-mode", TASKBAR_COMBINE_MODES),
        ("start-menu-power-action", START_POWER_ACTIONS),
        ("multi-monitor-taskbar-mode", MULTI_MONITOR_MODES),
    )
    for key, valid in choice_specs:
        if key in state and _schema_has_key(gs, key):
            val = str(state[key])
            if val in valid:
                try:
                    if gs.get_string(key) != val:
                        gs.set_string(key, val)
                        written.append(key)
                except Exception:
                    pass

    vis_map = load_tray_visibility_map(state.get("tray-icon-visibility"))
    if _schema_has_key(gs, "tray-icon-visibility"):
        payload = serialize_tray_visibility_map(vis_map)
        try:
            if gs.get_string("tray-icon-visibility") != payload:
                gs.set_string("tray-icon-visibility", payload)
                written.append("tray-icon-visibility")
        except Exception:
            pass

    if _schema_has_key(gs, "pinned-sni-ids"):
        base_pinned = state.get("pinned-sni-ids")
        if base_pinned is None:
            try:
                base_pinned = list(gs.get_strv("pinned-sni-ids"))
            except Exception:
                base_pinned = []
        synced_pinned = sync_pinned_sni_ids_with_visibility(base_pinned, vis_map)
        try:
            if list(gs.get_strv("pinned-sni-ids")) != synced_pinned:
                gs.set_strv("pinned-sni-ids", synced_pinned)
                written.append("pinned-sni-ids")
        except Exception:
            pass

    return written


def _humanize_tray_id(icon_id: str) -> str:
    cleaned = icon_id.strip().split("/")[0]
    cleaned = cleaned.replace("appindicator-", "").replace("tray-", "")
    return cleaned.replace("_", " ").replace("-", " ").strip().title() or icon_id


def _clear_gtk_box(box: Any) -> None:
    child = box.get_first_child()
    while child is not None:
        nxt = child.get_next_sibling()
        box.remove(child)
        child = nxt


# ---------------------------------------------------------------------------
# Notification Area Icons 3-State Modal Dialog (TB-12)
# ---------------------------------------------------------------------------

class Aero7NotificationIconsDialog(Aero7DialogWindow):
    """
    Classic Windows 7 'Notification Area Icons' sub-dialog opened via Taskbar Properties
    'Customize...'. Manages per-tray-icon 3-state visibility (`show` / `hide` /
    `notifications-only`) persisted to `tray-icon-visibility` + `pinned-sni-ids`.
    """

    def __init__(
        self,
        parent: Gtk.Window | None,
        visibility_map: dict[str, str],
        pinned_sni_ids: list[str],
        on_save: Callable[[dict[str, str], list[str]], None],
        settings: Any | None = None,
    ) -> None:
        ensure_controlpanel_css()
        self._settings = settings if settings is not None else getattr(parent, "_settings", None)
        self.i18n = BaseI18n(TASKBAR_PROPS_STRINGS, self._settings)
        t = self.i18n.t

        super().__init__(
            parent=parent,
            title=t("notif.title"),
            icon_name="preferences-system",
            width=snap_logical_dimension(NOTIF_DIALOG_WIDTH, 4),
            height=snap_logical_dimension(NOTIF_DIALOG_HEIGHT, 4),
            modal=True,
            resizable=False,
            white_client=False,
            show_close_button=True,
        )
        self.add_css_class("aero7-notif-icons-dialog")

        self._on_save = on_save
        self._destroyed = False
        self._staged_vis: dict[str, str] = dict(load_tray_visibility_map(visibility_map))
        self._staged_pinned: list[str] = [str(x).strip() for x in pinned_sni_ids if str(x).strip()]
        self._discovered_ids: list[str] = []
        self._dbus_cancellable: Any = Gio.Cancellable() if _HAS_GTK and Gio is not None else None

        for pid in self._staged_pinned:
            if pid not in self._staged_vis:
                self._staged_vis[pid] = "show"

        body = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8)
        body.add_css_class("aero7-dialog-body")
        body.add_css_class("gray-bg")
        body.set_hexpand(True)
        body.set_vexpand(True)
        self.client_box.append(body)

        hdr = Gtk.Label(label=t("notif.header"), xalign=0.0)
        hdr.add_css_class("aero7-dialog-message")
        hdr.set_wrap(True)
        body.append(hdr)

        col_hdr = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
        lbl_ic = Gtk.Label(label=t("notif.col_icons"), xalign=0.0)
        lbl_ic.add_css_class("cp-field-key")
        lbl_ic.set_hexpand(True)
        col_hdr.append(lbl_ic)

        lbl_bh = Gtk.Label(label=t("notif.col_behaviors"), xalign=0.0)
        lbl_bh.add_css_class("cp-field-key")
        col_hdr.append(lbl_bh)
        body.append(col_hdr)

        scroll = Gtk.ScrolledWindow()
        scroll.add_css_class("cp-win7-sunken-list")
        scroll.set_policy(Gtk.PolicyType.NEVER, Gtk.PolicyType.AUTOMATIC)
        scroll.set_hexpand(True)
        scroll.set_vexpand(True)
        scroll.set_min_content_height(240)
        body.append(scroll)

        self._rows_box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=4)
        self._rows_box.set_margin_top(6)
        self._rows_box.set_margin_bottom(6)
        self._rows_box.set_margin_start(8)
        self._rows_box.set_margin_end(8)
        scroll.set_child(self._rows_box)

        # Optional custom SNI/App ID entry row
        add_row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=6)
        self._add_entry = Gtk.Entry()
        self._add_entry.add_css_class("aero7-dialog-entry")
        self._add_entry.set_hexpand(True)
        self._add_entry.set_placeholder_text(t("notif.add_placeholder"))
        self._add_entry.connect("activate", self._on_add_custom_id)
        add_row.append(self._add_entry)

        btn_add = Gtk.Button(label=t("notif.btn_add"))
        btn_add.add_css_class("aero7-win7-btn")
        btn_add.add_css_class("cp-b2-compact-btn")
        btn_add.connect("clicked", self._on_add_custom_id)
        add_row.append(btn_add)
        body.append(add_row)

        # Restore defaults link
        restore_btn = Gtk.Button()
        restore_btn.add_css_class("cp-win7-link")
        restore_btn.set_halign(Gtk.Align.START)
        restore_btn.set_focus_on_click(False)
        restore_btn.set_cursor_from_name("pointer")
        restore_btn.set_child(Gtk.Label(label=t("notif.btn_restore"), xalign=0.0))
        restore_btn.connect("clicked", self._on_restore_defaults)
        body.append(restore_btn)

        self._rebuild_rows()
        self._probe_live_sni_items_async()

        self.add_footer_buttons(
            [
                (t("btn.ok"), self._on_ok, True),
                (t("btn.cancel"), self.close, False),
            ]
        )
        self.connect("destroy", self._on_notif_destroy)

    def _collect_display_entries(self) -> list[tuple[str, str, str]]:
        """Build ordered list of `(icon_id, display_title, icon_name)` rows."""
        t = self.i18n.t
        entries: list[tuple[str, str, str]] = []
        seen: set[str] = set()

        for sys_id, lbl_key, icon_name in BUILTIN_TRAY_ICONS:
            entries.append((sys_id, t(lbl_key), icon_name))
            seen.add(sys_id)

        extra_ids = sorted(
            (set(self._staged_vis.keys()) | set(self._staged_pinned) | set(self._discovered_ids)) - seen
        )
        for app_id in extra_ids:
            entries.append((app_id, _humanize_tray_id(app_id), "application-x-executable"))
            seen.add(app_id)
        return entries

    def _rebuild_rows(self) -> None:
        _clear_gtk_box(self._rows_box)
        t = self.i18n.t
        mode_labels = [
            t("notif.mode.show"),
            t("notif.mode.hide"),
            t("notif.mode.notifications-only"),
        ]

        for icon_id, title, icon_name in self._collect_display_entries():
            row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
            row.set_valign(Gtk.Align.CENTER)

            ic = make_color_icon(icon_name, 20, "cp-cat-icon", fallback="application-x-executable")
            if ic is not None:
                row.append(ic)

            text_col = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=1)
            text_col.set_hexpand(True)
            lbl_name = Gtk.Label(label=title, xalign=0.0)
            lbl_name.add_css_class("cp-field-val")
            lbl_name.set_ellipsize(Pango.EllipsizeMode.END)
            text_col.append(lbl_name)

            lbl_id = Gtk.Label(label=icon_id, xalign=0.0)
            lbl_id.add_css_class("aero7-dialog-sub")
            lbl_id.set_ellipsize(Pango.EllipsizeMode.END)
            text_col.append(lbl_id)
            row.append(text_col)

            cur_mode = self._staged_vis.get(icon_id, DEFAULT_TRAY_VISIBILITY_MODE)
            cur_idx = TRAY_VISIBILITY_MODES.index(cur_mode) if cur_mode in TRAY_VISIBILITY_MODES else 2

            dd = Gtk.DropDown.new_from_strings(mode_labels)
            dd.add_css_class("cp-dropdown")
            dd.set_selected(cur_idx)

            def _on_mode_changed(dropdown: Any, _pspec: Any, key_id: str = icon_id) -> None:
                idx = int(dropdown.get_selected())
                if 0 <= idx < len(TRAY_VISIBILITY_MODES):
                    self._staged_vis[key_id] = TRAY_VISIBILITY_MODES[idx]

            dd.connect("notify::selected", _on_mode_changed)
            row.append(dd)
            self._rows_box.append(row)

    def _on_add_custom_id(self, *_args: Any) -> None:
        raw = self._add_entry.get_text().strip()
        if not raw:
            return
        if raw not in self._staged_vis:
            self._staged_vis[raw] = "show"
        self._add_entry.set_text("")
        self._rebuild_rows()

    def _on_restore_defaults(self, *_args: Any) -> None:
        self._staged_vis = {}
        self._staged_pinned = []
        self._rebuild_rows()

    def _probe_live_sni_items_async(self) -> None:
        """Non-blocking session D-Bus query for currently registered StatusNotifierItems."""
        if not _HAS_GTK or Gio is None or GLib is None:
            return

        def _on_reply(conn: Any, res: Any) -> None:
            if self._destroyed:
                return
            try:
                variant = conn.call_finish(res)
                if variant is None:
                    return
                unpacked = variant.unpack()
                if not unpacked:
                    return
                raw_items = unpacked[0]
                if hasattr(raw_items, "unpack"):
                    raw_items = raw_items.unpack()
                if not isinstance(raw_items, (list, tuple)):
                    return
                added = False
                for svc in raw_items:
                    svc_str = str(svc or "").strip()
                    if not svc_str:
                        continue
                    norm_id = svc_str.split("/")[0] if "/" in svc_str else svc_str
                    if norm_id and norm_id not in self._discovered_ids:
                        self._discovered_ids.append(norm_id)
                        added = True
                if added and not self._destroyed:
                    self._rebuild_rows()
            except Exception:
                return

        def _on_bus_ready(_src: Any, res: Any) -> None:
            if self._destroyed:
                return
            try:
                bus = Gio.bus_get_finish(res)
            except Exception:
                return
            if bus is None or self._destroyed:
                return
            try:
                bus.call(
                    "org.kde.StatusNotifierWatcher",
                    "/StatusNotifierWatcher",
                    "org.freedesktop.DBus.Properties",
                    "Get",
                    GLib.Variant("(ss)", ("org.kde.StatusNotifierWatcher", "RegisteredStatusNotifierItems")),
                    GLib.VariantType("(v)"),
                    Gio.DBusCallFlags.NONE,
                    800,
                    self._dbus_cancellable,
                    _on_reply,
                )
            except Exception:
                pass

        try:
            Gio.bus_get(Gio.BusType.SESSION, self._dbus_cancellable, _on_bus_ready)
        except Exception:
            pass

    def _on_ok(self) -> None:
        cleaned = load_tray_visibility_map(self._staged_vis)
        synced_pinned = sync_pinned_sni_ids_with_visibility(self._staged_pinned, cleaned)
        self._on_save(cleaned, synced_pinned)
        self.close()

    def _on_notif_destroy(self, *_args: Any) -> None:
        self._destroyed = True
        if self._dbus_cancellable is not None:
            try:
                self._dbus_cancellable.cancel()
            except Exception:
                pass
            self._dbus_cancellable = None


# ---------------------------------------------------------------------------
# Classic 3-Tab Windows 7 Taskbar and Start Menu Properties Sheet (TB-09/SM-05)
# ---------------------------------------------------------------------------

class Aero7TaskbarPropertiesDialog(Aero7PropertySheetDialog):
    """
    1:1 Windows 7 Ultimate 'Taskbar and Start Menu Properties' 3-tab modal Property Sheet:
      - Tab 0: Taskbar (lock, auto-hide, small icons, position, combine mode,
               Notification Area Customize..., Aero Peek preview desktop)
      - Tab 1: Start Menu (power button action, balloon tips, multi-monitor mode)
      - Tab 2: Toolbars (Quick Launch Flip 3D button, Desktop icons, Extension Prefs link)
    """

    def __init__(
        self,
        parent: Gtk.Window | None = None,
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
        self._on_applied = on_applied
        self.i18n = BaseI18n(TASKBAR_PROPS_STRINGS, self._settings)
        t = self.i18n.t

        super().__init__(
            parent,
            title=t("dlg.title"),
            icon_name="preferences-desktop-wallpaper",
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
        self.add_css_class("aero7-taskbar-props-dialog")
        for btn in (self.btn_ok, self.btn_cancel, self.btn_apply):
            btn.add_css_class("cp-b2-compact-btn")

        self._syncing = True
        self._staged: dict[str, Any] = read_taskbar_gsettings(self._settings)
        self._notif_summary_lbl: Any = None
        self._notif_dlg: Any = None

        self._build_taskbar_tab()
        self._build_start_menu_tab()
        self._build_toolbars_tab()

        self.notebook.set_current_page(max(0, min(2, int(initial_tab))))
        self._syncing = False
        self.set_dirty(False)
        self.connect("destroy", self._on_dlg_destroy)

    def _mark_dirty(self) -> None:
        if not self._syncing:
            self.set_dirty(True)

    def _make_check(self, label: str, key: str) -> Any:
        cb = Gtk.CheckButton(label=label)
        cb.set_active(bool(self._staged.get(key, False)))

        def _on_toggled(btn: Any) -> None:
            self._staged[key] = bool(btn.get_active())
            self._mark_dirty()

        cb.connect("toggled", _on_toggled)
        return cb

    def _make_choice_dropdown(
        self,
        key: str,
        choices: tuple[str, ...],
        labels: list[str],
    ) -> Any:
        dd = Gtk.DropDown.new_from_strings(labels)
        dd.add_css_class("cp-dropdown")
        dd.set_hexpand(True)
        cur_val = str(self._staged.get(key, choices[0]))
        cur_idx = choices.index(cur_val) if cur_val in choices else 0
        dd.set_selected(cur_idx)

        def _on_selected(dropdown: Any, _pspec: Any) -> None:
            idx = int(dropdown.get_selected())
            if 0 <= idx < len(choices):
                self._staged[key] = choices[idx]
                self._mark_dirty()

        dd.connect("notify::selected", _on_selected)
        return dd

    def _refresh_notif_summary(self) -> None:
        if self._notif_summary_lbl is None:
            return
        vis_map = load_tray_visibility_map(self._staged.get("tray-icon-visibility"))
        self._notif_summary_lbl.set_text(
            self.i18n.t("tb.notif_summary", count=len(vis_map))
        )

    # ---- Tab 0: Taskbar ----

    def _build_taskbar_tab(self) -> None:
        t = self.i18n.t
        page = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=10)

        # GroupBox 1: Taskbar appearance
        grp_app_outer, grp_app = self.make_groupbox(t("tb.grp_appearance"))
        grp_app.set_spacing(6)
        page.append(grp_app_outer)

        self.chk_lock = self._make_check(t("tb.lock"), "taskbar-locked")
        self.chk_auto_hide = self._make_check(t("tb.auto_hide"), "taskbar-auto-hide")
        self.chk_small_icons = self._make_check(t("tb.small_icons"), "taskbar-small-icons")
        grp_app.append(self.chk_lock)
        grp_app.append(self.chk_auto_hide)
        grp_app.append(self.chk_small_icons)

        grid = Gtk.Grid()
        grid.set_column_spacing(12)
        grid.set_row_spacing(6)
        grid.set_margin_top(4)
        grp_app.append(grid)

        lbl_pos = Gtk.Label(label=t("tb.position_lbl"), xalign=0.0)
        lbl_pos.add_css_class("cp-field-key")
        self.dd_position = self._make_choice_dropdown(
            "taskbar-position",
            TASKBAR_POSITIONS,
            [t(f"tb.pos.{p}") for p in TASKBAR_POSITIONS],
        )
        grid.attach(lbl_pos, 0, 0, 1, 1)
        grid.attach(self.dd_position, 1, 0, 1, 1)

        lbl_comb = Gtk.Label(label=t("tb.combine_lbl"), xalign=0.0)
        lbl_comb.add_css_class("cp-field-key")
        self.dd_combine = self._make_choice_dropdown(
            "taskbar-combine-mode",
            TASKBAR_COMBINE_MODES,
            [t(f"tb.combine.{m}") for m in TASKBAR_COMBINE_MODES],
        )
        grid.attach(lbl_comb, 0, 1, 1, 1)
        grid.attach(self.dd_combine, 1, 1, 1, 1)

        # GroupBox 2: Notification area
        grp_notif_outer, grp_notif = self.make_groupbox(t("tb.grp_notif"))
        grp_notif.set_spacing(6)
        page.append(grp_notif_outer)

        notif_row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=10)
        notif_row.set_valign(Gtk.Align.CENTER)

        notif_text_col = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=2)
        notif_text_col.set_hexpand(True)
        notif_desc = Gtk.Label(label=t("tb.notif_desc"), xalign=0.0)
        notif_desc.add_css_class("cp-field-val")
        notif_desc.set_wrap(True)
        notif_text_col.append(notif_desc)

        self._notif_summary_lbl = Gtk.Label(xalign=0.0)
        self._notif_summary_lbl.add_css_class("aero7-dialog-sub")
        notif_text_col.append(self._notif_summary_lbl)
        self._refresh_notif_summary()
        notif_row.append(notif_text_col)

        self.btn_customize_notif = Gtk.Button(label=t("tb.btn_customize"))
        self.btn_customize_notif.add_css_class("aero7-win7-btn")
        self.btn_customize_notif.add_css_class("cp-b2-compact-btn")
        self.btn_customize_notif.set_valign(Gtk.Align.CENTER)
        self.btn_customize_notif.connect("clicked", self._on_open_notif_customize)
        notif_row.append(self.btn_customize_notif)
        grp_notif.append(notif_row)

        # GroupBox 3: Preview desktop with Aero Peek
        grp_peek_outer, grp_peek = self.make_groupbox(t("tb.grp_peek"))
        grp_peek.set_spacing(5)
        page.append(grp_peek_outer)

        peek_desc = Gtk.Label(label=t("tb.peek_desc"), xalign=0.0)
        peek_desc.add_css_class("cp-field-val")
        peek_desc.set_wrap(True)
        grp_peek.append(peek_desc)

        self.chk_aero_peek = self._make_check(t("tb.peek_check"), "enable-aero-peek")
        grp_peek.append(self.chk_aero_peek)

        self.add_tab(t("tab.taskbar"), page)

    # ---- Tab 1: Start Menu ----

    def _build_start_menu_tab(self) -> None:
        t = self.i18n.t
        page = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=10)

        # GroupBox 1: Power button action
        grp_pwr_outer, grp_pwr = self.make_groupbox(t("sm.grp_power"))
        grp_pwr.set_spacing(6)
        page.append(grp_pwr_outer)

        pwr_row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=12)
        pwr_row.set_valign(Gtk.Align.CENTER)
        lbl_pwr = Gtk.Label(label=t("sm.power_lbl"), xalign=0.0)
        lbl_pwr.add_css_class("cp-field-key")
        pwr_row.append(lbl_pwr)

        self.dd_power_action = self._make_choice_dropdown(
            "start-menu-power-action",
            START_POWER_ACTIONS,
            [t(f"sm.power.{act}") for act in START_POWER_ACTIONS],
        )
        pwr_row.append(self.dd_power_action)
        grp_pwr.append(pwr_row)

        hint_lbl = Gtk.Label(label=t("sm.privacy_hint"), xalign=0.0)
        hint_lbl.add_css_class("aero7-dialog-sub")
        hint_lbl.set_wrap(True)
        grp_pwr.append(hint_lbl)

        # GroupBox 2: Notification balloons
        grp_bal_outer, grp_bal = self.make_groupbox(t("sm.grp_notif"))
        grp_bal.set_spacing(5)
        page.append(grp_bal_outer)

        self.chk_balloon_tips = self._make_check(t("sm.balloon_check"), "enable-balloon-tips")
        grp_bal.append(self.chk_balloon_tips)

        bal_desc = Gtk.Label(label=t("sm.balloon_desc"), xalign=0.0)
        bal_desc.add_css_class("aero7-dialog-sub")
        bal_desc.set_wrap(True)
        grp_bal.append(bal_desc)

        # GroupBox 3: Multi-monitor taskbar mode
        grp_mm_outer, grp_mm = self.make_groupbox(t("sm.grp_multimon"))
        grp_mm.set_spacing(6)
        page.append(grp_mm_outer)

        mm_row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=12)
        mm_row.set_valign(Gtk.Align.CENTER)
        lbl_mm = Gtk.Label(label=t("sm.multimon_lbl"), xalign=0.0)
        lbl_mm.add_css_class("cp-field-key")
        mm_row.append(lbl_mm)

        self.dd_multimon = self._make_choice_dropdown(
            "multi-monitor-taskbar-mode",
            MULTI_MONITOR_MODES,
            [t(f"sm.multimon.{m}") for m in MULTI_MONITOR_MODES],
        )
        mm_row.append(self.dd_multimon)
        grp_mm.append(mm_row)

        mm_desc = Gtk.Label(label=t("sm.multimon_desc"), xalign=0.0)
        mm_desc.add_css_class("aero7-dialog-sub")
        mm_desc.set_wrap(True)
        grp_mm.append(mm_desc)

        self.add_tab(t("tab.start_menu"), page)

    # ---- Tab 2: Toolbars ----

    def _build_toolbars_tab(self) -> None:
        t = self.i18n.t
        page = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=10)

        intro = Gtk.Label(label=t("tlb.desc"), xalign=0.0)
        intro.add_css_class("cp-field-val")
        intro.set_wrap(True)
        page.append(intro)

        grp_tb_outer, grp_tb = self.make_groupbox(t("tlb.grp_items"))
        grp_tb.set_spacing(6)
        page.append(grp_tb_outer)

        self.chk_flip3d_btn = self._make_check(t("tlb.flip3d_btn"), "show-taskbar-flip3d-button")
        self.chk_desktop_icons = self._make_check(t("tlb.desktop_icons"), "enable-desktop-icons")
        grp_tb.append(self.chk_flip3d_btn)
        grp_tb.append(self.chk_desktop_icons)

        builtin_note = Gtk.Label(label=t("tlb.builtin_note"), xalign=0.0)
        builtin_note.add_css_class("aero7-dialog-sub")
        builtin_note.set_wrap(True)
        grp_tb.append(builtin_note)

        # GroupBox 2: Link to Aero7 Glass Extension Advanced Prefs
        grp_adv_outer, grp_adv = self.make_groupbox(t("tlb.grp_advanced"))
        grp_adv.set_spacing(6)
        page.append(grp_adv_outer)

        adv_desc = Gtk.Label(label=t("tlb.advanced_desc"), xalign=0.0)
        adv_desc.add_css_class("aero7-dialog-sub")
        adv_desc.set_wrap(True)
        grp_adv.append(adv_desc)

        prefs_link = Gtk.Button()
        prefs_link.add_css_class("cp-win7-link")
        prefs_link.set_halign(Gtk.Align.START)
        prefs_link.set_focus_on_click(False)
        prefs_link.set_cursor_from_name("pointer")
        prefs_link.set_child(Gtk.Label(label=t("tlb.open_ext_prefs"), xalign=0.0))
        prefs_link.connect("clicked", self._on_open_extension_prefs)
        grp_adv.append(prefs_link)

        self.add_tab(t("tab.toolbars"), page)

    # ---- Sub-dialog & Lifecycle Actions ----

    def _on_open_notif_customize(self, *_args: Any) -> None:
        if self._notif_dlg is not None:
            try:
                self._notif_dlg.present()
                return
            except Exception:
                self._notif_dlg = None

        def _on_saved(new_vis: dict[str, str], new_pinned: list[str]) -> None:
            self._staged["tray-icon-visibility"] = dict(new_vis)
            self._staged["pinned-sni-ids"] = list(new_pinned)
            self._refresh_notif_summary()
            self._mark_dirty()

        dlg = Aero7NotificationIconsDialog(
            parent=self,
            visibility_map=dict(self._staged.get("tray-icon-visibility") or {}),
            pinned_sni_ids=list(self._staged.get("pinned-sni-ids") or []),
            on_save=_on_saved,
            settings=self._settings,
        )
        dlg.connect("destroy", lambda *_a: setattr(self, "_notif_dlg", None))
        self._notif_dlg = dlg
        dlg.present()

    def _on_open_extension_prefs(self, *_args: Any) -> None:
        ok, cmd = spawn_detached(("gnome-extensions",), ("prefs", "aero7-glass@aero7-theme"))
        if not ok and self._parent_win is not None and hasattr(self._parent_win, "_show_notice"):
            self._parent_win._show_notice(self.i18n.t("notice.prefs_missing", cmd=cmd))

    def on_apply_changes(self) -> bool:
        prev_sync = getattr(self._parent_win, "_syncing", False)
        if self._parent_win is not None and hasattr(self._parent_win, "_syncing"):
            self._parent_win._syncing = True
        try:
            apply_taskbar_gsettings(self._settings, self._staged)
        finally:
            if self._parent_win is not None and hasattr(self._parent_win, "_syncing"):
                self._parent_win._syncing = prev_sync

        if callable(self._on_applied):
            try:
                self._on_applied()
            except Exception:
                pass
        return True

    def _on_dlg_destroy(self, *_args: Any) -> None:
        if self._notif_dlg is not None:
            try:
                self._notif_dlg.close()
            except Exception:
                pass
            self._notif_dlg = None
        if self._parent_win is not None and getattr(self._parent_win, "_taskbar_props_dlg", None) is self:
            self._parent_win._taskbar_props_dlg = None


def open_taskbar_properties_dialog(
    parent_win: Any = None,
    initial_tab: int = 0,
    settings: Any | None = None,
) -> Aero7TaskbarPropertiesDialog:
    """Open (or focus) the 3-tab Windows 7 Taskbar and Start Menu Properties modal sheet."""
    ensure_controlpanel_css()
    if parent_win is not None:
        existing = getattr(parent_win, "_taskbar_props_dlg", None)
        if existing is not None:
            try:
                existing.notebook.set_current_page(max(0, min(2, int(initial_tab))))
                existing.present()
                return existing
            except Exception:
                parent_win._taskbar_props_dlg = None

    def _notify_applied() -> None:
        if parent_win is not None and hasattr(parent_win, "_show_notice"):
            parent_win._show_notice(dlg.i18n.t("notice.applied"))

    dlg = Aero7TaskbarPropertiesDialog(
        parent=parent_win,
        settings=settings,
        initial_tab=initial_tab,
        on_applied=_notify_applied,
    )
    if parent_win is not None:
        parent_win._taskbar_props_dlg = dlg
    dlg.present()
    return dlg
