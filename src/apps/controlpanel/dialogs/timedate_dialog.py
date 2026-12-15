#!/usr/bin/env python3
"""
Aero7 Control Panel - Classic 3-Tab Windows 7 Date and Time Properties Dialog (`timedate.cpl`).

Implements:
  - `Aero7DateTimeDialog(Aero7PropertySheetDialog)`:
      * Tab 0 (Date and Time): Interactive Gtk.Calendar + live 1Hz Cairo porcelain-aqua
        analog clock + digital readout + searchable IANA timezone selector backed by
        `timedatectl` / stdlib `zoneinfo`.
      * Tab 1 (Additional Clocks): Up to 2 extra timezones with custom display labels and
        live 1Hz previews persisted to `~/.config/aero7-glass/clock-prefs.json`.
      * Tab 2 (Internet Time): NTP synchronization toggle, server selector, live
        `timedatectl` status readout, and async "Update now" trigger.
  - Pure stdlib helpers (`load_clock_prefs`, `save_clock_prefs`, `parse_timedatectl_show`,
    `list_available_timezones`, `format_tz_offset_label`, `format_additional_clock_preview`)
    testable headlessly without a GTK display.

Strictly adheres to ADR-0003: zero inline Python CSS (reuses shared priority-810/812
stylesheets at pure 9pt typography), zero third-party pip packages, and
`snap_logical_dimension(..., 4)` dialog sizing.
"""

from __future__ import annotations

import datetime
import json
import math
import os
import shutil
import subprocess
import tempfile
import threading
import time
from pathlib import Path
from typing import Any, Callable

try:
    from zoneinfo import ZoneInfo, available_timezones
except Exception:  # pragma: no cover - defensive fallback
    ZoneInfo = None  # type: ignore[assignment,misc]
    available_timezones = None  # type: ignore[assignment]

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
        snap_logical_dimension,
    )
    from .. import ensure_controlpanel_css  # noqa: E402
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

    def snap_logical_dimension(value: int, quantum: int = 4) -> int:  # type: ignore[misc]
        iv = int(value)
        if iv <= 0 or quantum <= 1:
            return iv
        rem = iv % quantum
        return iv if rem == 0 else (iv + (quantum - rem))

    def ensure_controlpanel_css() -> None:  # type: ignore[misc]
        return None


# ---------------------------------------------------------------------------
# Constants & Defaults
# ---------------------------------------------------------------------------

DIALOG_WIDTH = 468
DIALOG_HEIGHT = 544

CLOCK_PREFS_PATH = Path.home() / ".config" / "aero7-glass" / "clock-prefs.json"

DEFAULT_NTP_SERVERS: tuple[str, ...] = (
    "pool.ntp.org",
    "time.nist.gov",
    "time.windows.com",
    "time.cloudflare.com",
    "ntp.aliyun.com",
)

DEFAULT_ADDITIONAL_CLOCKS: tuple[dict[str, Any], dict[str, Any]] = (
    {"enabled": False, "timezone": "America/New_York", "label": "New York"},
    {"enabled": False, "timezone": "Asia/Tokyo", "label": "Tokyo"},
)

CURATED_FALLBACK_TIMEZONES: tuple[str, ...] = (
    "UTC",
    "Pacific/Honolulu",
    "America/Anchorage",
    "America/Los_Angeles",
    "America/Denver",
    "America/Chicago",
    "America/New_York",
    "America/Toronto",
    "America/Sao_Paulo",
    "Europe/London",
    "Europe/Paris",
    "Europe/Berlin",
    "Europe/Moscow",
    "Asia/Dubai",
    "Asia/Kolkata",
    "Asia/Bangkok",
    "Asia/Singapore",
    "Asia/Shanghai",
    "Asia/Hong_Kong",
    "Asia/Taipei",
    "Asia/Seoul",
    "Asia/Tokyo",
    "Australia/Sydney",
    "Pacific/Auckland",
)


# ---------------------------------------------------------------------------
# Self-Contained 5-Language Localization (Zero Edits to cp_i18n.py)
# ---------------------------------------------------------------------------

TIMEDATE_STRINGS: dict[str, dict[str, str]] = {
    "en": {
        "dlg.title": "Date and Time",
        "btn.ok": "OK",
        "btn.cancel": "Cancel",
        "btn.apply": "Apply",
        "tab.datetime": "Date and Time",
        "tab.clocks": "Additional Clocks",
        "tab.internet": "Internet Time",
        "dt.grp_datetime": "Date and time",
        "dt.grp_timezone": "Time zone",
        "dt.current_tz": "Current time zone:",
        "dt.select_tz": "Time zone:",
        "dt.tz_hint": "Selecting a different time zone applies via timedatectl when you click Apply or OK.",
        "dt.date_fmt_label": "Date:",
        "clk.intro": "Display up to two additional clocks for different time zones. Saved to Aero7 clock preferences.",
        "clk.grp_1": "Clock 1",
        "clk.grp_2": "Clock 2",
        "clk.show_clock": "Show this clock",
        "clk.select_tz": "Select time zone:",
        "clk.display_name": "Enter display name:",
        "clk.preview": "Current time:",
        "ntp.grp_settings": "Internet Time Settings",
        "ntp.enable": "Synchronize with an Internet time server",
        "ntp.server_lbl": "Server:",
        "ntp.btn_update": "Update now",
        "ntp.grp_status": "Synchronization Status",
        "ntp.service_lbl": "NTP service:",
        "ntp.synced_lbl": "Clock synchronized:",
        "ntp.rtc_lbl": "RTC in local TZ:",
        "ntp.status_lbl": "Status:",
        "ntp.yes": "Yes",
        "ntp.no": "No",
        "ntp.state_active": "Active",
        "ntp.state_inactive": "Inactive",
        "ntp.status_synced": "The clock is synchronized with an Internet time server.",
        "ntp.status_unsynced": "Internet time synchronization is enabled; waiting for sync.",
        "ntp.status_disabled": "Internet time synchronization is currently turned off.",
        "ntp.status_updating": "Contacting time server and refreshing status...",
        "ntp.status_updated_ok": "Clock synchronization refreshed successfully.",
        "ntp.status_updated_err": "Could not update time synchronization: {err}",
        "notice.applied": "Date and Time preferences saved.",
        "notice.tz_err": "Clock preferences saved; time zone change requires administrator privileges ({err}).",
        "notice.ntp_err": "Clock preferences saved; NTP toggle requires administrator privileges ({err}).",
        "weekday.0": "Monday",
        "weekday.1": "Tuesday",
        "weekday.2": "Wednesday",
        "weekday.3": "Thursday",
        "weekday.4": "Friday",
        "weekday.5": "Saturday",
        "weekday.6": "Sunday",
    },
    "zh-CN": {
        "dlg.title": "日期和时间",
        "btn.ok": "确定",
        "btn.cancel": "取消",
        "btn.apply": "应用(A)",
        "tab.datetime": "日期和时间",
        "tab.clocks": "附加时钟",
        "tab.internet": "Internet 时间",
        "dt.grp_datetime": "日期和时间",
        "dt.grp_timezone": "时区",
        "dt.current_tz": "当前时区:",
        "dt.select_tz": "时区:",
        "dt.tz_hint": "选择新时区后，点击“应用”或“确定”将通过 timedatectl 应用更改。",
        "dt.date_fmt_label": "日期:",
        "clk.intro": "最多可为不同时区显示两个附加时钟，设置将保存至 Aero7 时钟配置。",
        "clk.grp_1": "时钟 1",
        "clk.grp_2": "时钟 2",
        "clk.show_clock": "显示此时钟",
        "clk.select_tz": "选择时区:",
        "clk.display_name": "输入显示名称:",
        "clk.preview": "当前时间:",
        "ntp.grp_settings": "Internet 时间设置",
        "ntp.enable": "与 Internet 时间服务器同步",
        "ntp.server_lbl": "服务器:",
        "ntp.btn_update": "立即更新",
        "ntp.grp_status": "同步状态",
        "ntp.service_lbl": "NTP 服务:",
        "ntp.synced_lbl": "时钟已同步:",
        "ntp.rtc_lbl": "硬件时钟使用本地时区:",
        "ntp.status_lbl": "状态:",
        "ntp.yes": "是",
        "ntp.no": "否",
        "ntp.state_active": "已启用",
        "ntp.state_inactive": "已停用",
        "ntp.status_synced": "时钟已与 Internet 时间服务器成功同步。",
        "ntp.status_unsynced": "已启用 Internet 时间同步，正在等待同步。",
        "ntp.status_disabled": "Internet 时间同步当前已关闭。",
        "ntp.status_updating": "正在联系时间服务器并刷新同步状态...",
        "ntp.status_updated_ok": "时间同步状态已刷新。",
        "ntp.status_updated_err": "无法更新时间同步：{err}",
        "notice.applied": "日期和时间设置已保存。",
        "notice.tz_err": "附加时钟已保存；更改系统时区需要管理员权限（{err}）。",
        "notice.ntp_err": "附加时钟已保存；切换 NTP 需要管理员权限（{err}）。",
        "weekday.0": "星期一",
        "weekday.1": "星期二",
        "weekday.2": "星期三",
        "weekday.3": "星期四",
        "weekday.4": "星期五",
        "weekday.5": "星期六",
        "weekday.6": "星期日",
    },
    "zh-TW": {
        "dlg.title": "日期和時間",
        "btn.ok": "確定",
        "btn.cancel": "取消",
        "btn.apply": "套用(A)",
        "tab.datetime": "日期和時間",
        "tab.clocks": "其他時鐘",
        "tab.internet": "網際網路時間",
        "dt.grp_datetime": "日期和時間",
        "dt.grp_timezone": "時區",
        "dt.current_tz": "目前時區:",
        "dt.select_tz": "時區:",
        "dt.tz_hint": "選取新時區後，按一下「套用」或「確定」將透過 timedatectl 套用變更。",
        "dt.date_fmt_label": "日期:",
        "clk.intro": "最多可為不同時區顯示兩個其他時鐘，設定將儲存至 Aero7 時鐘偏好設定。",
        "clk.grp_1": "時鐘 1",
        "clk.grp_2": "時鐘 2",
        "clk.show_clock": "顯示這個時鐘",
        "clk.select_tz": "選取時區:",
        "clk.display_name": "輸入顯示名稱:",
        "clk.preview": "目前時間:",
        "ntp.grp_settings": "網際網路時間設定",
        "ntp.enable": "與網際網路時間伺服器同步處理",
        "ntp.server_lbl": "伺服器:",
        "ntp.btn_update": "立即更新",
        "ntp.grp_status": "同步處理狀態",
        "ntp.service_lbl": "NTP 服務:",
        "ntp.synced_lbl": "時鐘已同步:",
        "ntp.rtc_lbl": "硬體時鐘使用本機時區:",
        "ntp.status_lbl": "狀態:",
        "ntp.yes": "是",
        "ntp.no": "否",
        "ntp.state_active": "已啟用",
        "ntp.state_inactive": "已停用",
        "ntp.status_synced": "時鐘已與網際網路時間伺服器完成同步。",
        "ntp.status_unsynced": "已啟用網際網路時間同步，正在等待同步。",
        "ntp.status_disabled": "網際網路時間同步目前為關閉狀態。",
        "ntp.status_updating": "正在聯絡時間伺服器並重新整理狀態...",
        "ntp.status_updated_ok": "已重新整理時間同步狀態。",
        "ntp.status_updated_err": "無法更新時間同步：{err}",
        "notice.applied": "已儲存日期和時間設定。",
        "notice.tz_err": "其他時鐘已儲存；變更系統時區需要系統管理員權限（{err}）。",
        "notice.ntp_err": "其他時鐘已儲存；切換 NTP 需要系統管理員權限（{err}）。",
        "weekday.0": "星期一",
        "weekday.1": "星期二",
        "weekday.2": "星期三",
        "weekday.3": "星期四",
        "weekday.4": "星期五",
        "weekday.5": "星期六",
        "weekday.6": "星期日",
    },
    "ja": {
        "dlg.title": "日付と時刻",
        "btn.ok": "OK",
        "btn.cancel": "キャンセル",
        "btn.apply": "適用(A)",
        "tab.datetime": "日付と時刻",
        "tab.clocks": "追加の時計",
        "tab.internet": "インターネット時刻",
        "dt.grp_datetime": "日付と時刻",
        "dt.grp_timezone": "タイムゾーン",
        "dt.current_tz": "現在のタイムゾーン:",
        "dt.select_tz": "タイムゾーン:",
        "dt.tz_hint": "新しいタイムゾーンを選択し、[適用] または [OK] をクリックすると timedatectl で反映されます。",
        "dt.date_fmt_label": "日付:",
        "clk.intro": "異なるタイムゾーンの時計を最大 2 つまで追加表示できます。設定は Aero7 時計設定に保存されます。",
        "clk.grp_1": "時計 1",
        "clk.grp_2": "時計 2",
        "clk.show_clock": "この時計を表示する",
        "clk.select_tz": "タイムゾーンの選択:",
        "clk.display_name": "表示名の入力:",
        "clk.preview": "現在時刻:",
        "ntp.grp_settings": "インターネット時刻設定",
        "ntp.enable": "インターネット時刻サーバーと同期する",
        "ntp.server_lbl": "サーバー:",
        "ntp.btn_update": "今すぐ更新",
        "ntp.grp_status": "同期状態",
        "ntp.service_lbl": "NTP サービス:",
        "ntp.synced_lbl": "時刻同期済み:",
        "ntp.rtc_lbl": "ローカル TZ の RTC:",
        "ntp.status_lbl": "状態:",
        "ntp.yes": "はい",
        "ntp.no": "いいえ",
        "ntp.state_active": "有効",
        "ntp.state_inactive": "無効",
        "ntp.status_synced": "インターネット時刻サーバーと正常に同期されています。",
        "ntp.status_unsynced": "インターネット時刻同期は有効です。同期待機中。",
        "ntp.status_disabled": "インターネット時刻同期は現在オフです。",
        "ntp.status_updating": "時刻サーバーへ問い合わせて状態を更新しています...",
        "ntp.status_updated_ok": "時刻同期の状態を更新しました。",
        "ntp.status_updated_err": "時刻同期を更新できませんでした: {err}",
        "notice.applied": "日付と時刻の設定を保存しました。",
        "notice.tz_err": "時計設定を保存しました。タイムゾーン変更には管理者権限が必要です ({err})。",
        "notice.ntp_err": "時計設定を保存しました。NTP 切り替えには管理者権限が必要です ({err})。",
        "weekday.0": "月曜日",
        "weekday.1": "火曜日",
        "weekday.2": "水曜日",
        "weekday.3": "木曜日",
        "weekday.4": "金曜日",
        "weekday.5": "土曜日",
        "weekday.6": "日曜日",
    },
    "ko": {
        "dlg.title": "날짜 및 시간",
        "btn.ok": "확인",
        "btn.cancel": "취소",
        "btn.apply": "적용(A)",
        "tab.datetime": "날짜 및 시간",
        "tab.clocks": "추가 시계",
        "tab.internet": "인터넷 시간",
        "dt.grp_datetime": "날짜 및 시간",
        "dt.grp_timezone": "표준 시간대",
        "dt.current_tz": "현재 표준 시간대:",
        "dt.select_tz": "표준 시간대:",
        "dt.tz_hint": "새 표준 시간대를 선택하고 적용 또는 확인을 누르면 timedatectl을 통해 반영됩니다.",
        "dt.date_fmt_label": "날짜:",
        "clk.intro": "다른 표준 시간대의 시계를 최대 2개까지 추가로 표시할 수 있습니다. Aero7 시계 설정에 저장됩니다.",
        "clk.grp_1": "시계 1",
        "clk.grp_2": "시계 2",
        "clk.show_clock": "이 시계 표시",
        "clk.select_tz": "표준 시간대 선택:",
        "clk.display_name": "표시 이름 입력:",
        "clk.preview": "현재 시간:",
        "ntp.grp_settings": "인터넷 시간 설정",
        "ntp.enable": "인터넷 시간 서버와 동기화",
        "ntp.server_lbl": "서버:",
        "ntp.btn_update": "지금 업데이트",
        "ntp.grp_status": "동기화 상태",
        "ntp.service_lbl": "NTP 서비스:",
        "ntp.synced_lbl": "시간 동기화됨:",
        "ntp.rtc_lbl": "로컬 TZ의 RTC:",
        "ntp.status_lbl": "상태:",
        "ntp.yes": "예",
        "ntp.no": "아니요",
        "ntp.state_active": "활성",
        "ntp.state_inactive": "비활성",
        "ntp.status_synced": "인터넷 시간 서버와 시계가 동기화되었습니다.",
        "ntp.status_unsynced": "인터넷 시간 동기화가 활성화되어 있으며 동기화를 기다리는 중입니다.",
        "ntp.status_disabled": "인터넷 시간 동기화가 현재 꺼져 있습니다.",
        "ntp.status_updating": "시간 서버에 연결하고 상태를 새로 고치는 중...",
        "ntp.status_updated_ok": "시간 동기화 상태를 새로 고쳤습니다.",
        "ntp.status_updated_err": "시간 동기화를 업데이트할 수 없습니다: {err}",
        "notice.applied": "날짜 및 시간 설정이 저장되었습니다.",
        "notice.tz_err": "시계 설정이 저장되었습니다. 표준 시간대 변경에는 관리자 권한이 필요합니다 ({err}).",
        "notice.ntp_err": "시계 설정이 저장되었습니다. NTP 전환에는 관리자 권한이 필요합니다 ({err}).",
        "weekday.0": "월요일",
        "weekday.1": "화요일",
        "weekday.2": "수요일",
        "weekday.3": "목요일",
        "weekday.4": "금요일",
        "weekday.5": "토요일",
        "weekday.6": "일요일",
    },
}


# ---------------------------------------------------------------------------
# Pure Headless Helpers (Testable Without Display / PyGObject)
# ---------------------------------------------------------------------------

def _default_clock_prefs() -> dict[str, Any]:
    return {
        "additional_clocks": [dict(c) for c in DEFAULT_ADDITIONAL_CLOCKS],
        "ntp_server": DEFAULT_NTP_SERVERS[0],
    }


def load_clock_prefs(path: Path | None = None) -> dict[str, Any]:
    """Load persisted Additional Clocks & NTP server preferences from JSON."""
    target = path if path is not None else CLOCK_PREFS_PATH
    out = _default_clock_prefs()
    try:
        if not target.is_file():
            return out
        raw = json.loads(target.read_text(encoding="utf-8"))
        if not isinstance(raw, dict):
            return out
        raw_clocks = raw.get("additional_clocks")
        if isinstance(raw_clocks, list):
            normalized: list[dict[str, Any]] = []
            for idx in range(2):
                fallback = DEFAULT_ADDITIONAL_CLOCKS[idx]
                item = raw_clocks[idx] if idx < len(raw_clocks) and isinstance(raw_clocks[idx], dict) else {}
                tz = str(item.get("timezone") or fallback["timezone"]).strip() or fallback["timezone"]
                lbl = str(item.get("label") if item.get("label") is not None else fallback["label"]).strip()
                normalized.append(
                    {
                        "enabled": bool(item.get("enabled", False)),
                        "timezone": tz,
                        "label": lbl or tz.split("/")[-1].replace("_", " "),
                    }
                )
            out["additional_clocks"] = normalized
        srv = str(raw.get("ntp_server") or "").strip()
        if srv:
            out["ntp_server"] = srv
    except Exception:
        return _default_clock_prefs()
    return out


def save_clock_prefs(prefs: dict[str, Any], path: Path | None = None) -> bool:
    """Atomically save Additional Clocks & NTP server preferences to JSON."""
    target = path if path is not None else CLOCK_PREFS_PATH
    clocks_in = prefs.get("additional_clocks") if isinstance(prefs, dict) else None
    clocks_clean: list[dict[str, Any]] = []
    for idx in range(2):
        fallback = DEFAULT_ADDITIONAL_CLOCKS[idx]
        item = clocks_in[idx] if isinstance(clocks_in, list) and idx < len(clocks_in) and isinstance(clocks_in[idx], dict) else {}
        tz = str(item.get("timezone") or fallback["timezone"]).strip() or fallback["timezone"]
        lbl = str(item.get("label") if item.get("label") is not None else fallback["label"]).strip()
        clocks_clean.append(
            {
                "enabled": bool(item.get("enabled", False)),
                "timezone": tz,
                "label": lbl,
            }
        )
    payload = {
        "additional_clocks": clocks_clean,
        "ntp_server": str((prefs or {}).get("ntp_server") or DEFAULT_NTP_SERVERS[0]).strip() or DEFAULT_NTP_SERVERS[0],
    }
    try:
        target.parent.mkdir(parents=True, exist_ok=True)
        fd, tmp_name = tempfile.mkstemp(prefix=".clock-prefs-", suffix=".json", dir=str(target.parent))
        try:
            with os.fdopen(fd, "w", encoding="utf-8", newline="\n") as fh:
                json.dump(payload, fh, ensure_ascii=False, indent=2)
                fh.write("\n")
            os.replace(tmp_name, target)
        except Exception:
            try:
                os.unlink(tmp_name)
            except OSError:
                pass
            raise
        return True
    except Exception:
        return False


def parse_timedatectl_show(stdout: str) -> dict[str, Any]:
    """Parse key=value lines from `timedatectl show`."""
    data: dict[str, str] = {}
    for line in (stdout or "").splitlines():
        if "=" in line:
            k, v = line.split("=", 1)
            data[k.strip()] = v.strip()
    return {
        "timezone": data.get("Timezone", ""),
        "ntp_enabled": data.get("NTP", "").lower() == "yes",
        "ntp_synced": data.get("NTPSynchronized", "").lower() == "yes",
        "local_rtc": data.get("LocalRTC", "").lower() == "yes",
        "can_ntp": data.get("CanNTP", "yes").lower() != "no",
    }


def collect_timedate_status() -> dict[str, Any]:
    """Probe live timezone & NTP state via `timedatectl show` with safe fallbacks."""
    status: dict[str, Any] = {
        "timezone": "",
        "ntp_enabled": False,
        "ntp_synced": False,
        "local_rtc": False,
        "can_ntp": True,
        "has_timedatectl": bool(shutil.which("timedatectl")),
    }
    if status["has_timedatectl"]:
        try:
            proc = subprocess.run(
                [
                    "timedatectl",
                    "show",
                    "-p",
                    "Timezone",
                    "-p",
                    "NTP",
                    "-p",
                    "NTPSynchronized",
                    "-p",
                    "LocalRTC",
                    "-p",
                    "CanNTP",
                ],
                capture_output=True,
                text=True,
                timeout=3,
                check=False,
            )
            if proc.returncode == 0 and proc.stdout:
                status.update(parse_timedatectl_show(proc.stdout))
        except Exception:
            pass

    if not status["timezone"]:
        tz_file = Path("/etc/timezone")
        if tz_file.is_file():
            try:
                status["timezone"] = tz_file.read_text(encoding="utf-8").strip()
            except Exception:
                pass
    if not status["timezone"]:
        try:
            lt = Path("/etc/localtime")
            if lt.is_symlink():
                resolved = str(lt.resolve())
                marker = "zoneinfo/"
                if marker in resolved:
                    status["timezone"] = resolved.split(marker, 1)[1].strip()
        except Exception:
            pass
    if not status["timezone"]:
        status["timezone"] = (time.tzname[0] if time.tzname else "") or "UTC"
    return status


def list_available_timezones() -> list[str]:
    """Return sorted IANA timezone names from `timedatectl` or stdlib `zoneinfo`."""
    zones: set[str] = set()
    if shutil.which("timedatectl"):
        try:
            proc = subprocess.run(
                ["timedatectl", "list-timezones"],
                capture_output=True,
                text=True,
                timeout=3,
                check=False,
            )
            if proc.returncode == 0 and proc.stdout:
                for ln in proc.stdout.splitlines():
                    z = ln.strip()
                    if z:
                        zones.add(z)
        except Exception:
            pass

    if not zones and callable(available_timezones):
        try:
            zones = {z for z in available_timezones() if z and not z.startswith(("posix/", "right/", "Etc/"))}
            if zones:
                zones.add("UTC")
        except Exception:
            zones = set()

    if not zones:
        zones = set(CURATED_FALLBACK_TIMEZONES)
    return sorted(zones)


def format_tz_offset_label(tz_name: str, now_utc: datetime.datetime | None = None) -> str:
    """Format an IANA timezone with live UTC offset, e.g. `(UTC+08:00) Asia/Shanghai`."""
    tz = (tz_name or "UTC").strip()
    if ZoneInfo is None:
        return tz
    try:
        ref = now_utc if now_utc is not None else datetime.datetime.now(datetime.timezone.utc)
        dt = ref.astimezone(ZoneInfo(tz))
        off = dt.utcoffset()
        if off is not None:
            total_min = int(off.total_seconds() // 60)
            sign = "+" if total_min >= 0 else "-"
            hh, mm = divmod(abs(total_min), 60)
            return f"(UTC{sign}{hh:02d}:{mm:02d}) {tz}"
    except Exception:
        pass
    return tz


def format_additional_clock_preview(tz_name: str, now_utc: datetime.datetime | None = None) -> str:
    """Format live time/date preview for a given IANA timezone."""
    tz = (tz_name or "UTC").strip()
    ref = now_utc if now_utc is not None else datetime.datetime.now(datetime.timezone.utc)
    if ZoneInfo is not None:
        try:
            dt = ref.astimezone(ZoneInfo(tz))
            off = dt.utcoffset()
            off_txt = ""
            if off is not None:
                total_min = int(off.total_seconds() // 60)
                sign = "+" if total_min >= 0 else "-"
                hh, mm = divmod(abs(total_min), 60)
                off_txt = f"  (UTC{sign}{hh:02d}:{mm:02d})"
            return f"{dt.strftime('%H:%M:%S')}  {dt.strftime('%Y-%m-%d')}{off_txt}"
        except Exception:
            pass
    return f"{ref.strftime('%H:%M:%S')}  {ref.strftime('%Y-%m-%d')}  (UTC)"


def set_system_timezone(tz_name: str) -> tuple[bool, str]:
    """Set system timezone via `timedatectl set-timezone` (non-blocking privilege failure)."""
    if not shutil.which("timedatectl"):
        return False, "timedatectl not found"
    try:
        proc = subprocess.run(
            ["timedatectl", "set-timezone", tz_name],
            capture_output=True,
            text=True,
            timeout=6,
            check=False,
        )
        if proc.returncode == 0:
            return True, ""
        err = (proc.stderr or proc.stdout or f"exit {proc.returncode}").strip()
        return False, err.splitlines()[0] if err else f"exit {proc.returncode}"
    except Exception as exc:
        return False, str(exc)


def set_system_ntp(enabled: bool) -> tuple[bool, str]:
    """Enable or disable NTP synchronization via `timedatectl set-ntp`."""
    if not shutil.which("timedatectl"):
        return False, "timedatectl not found"
    try:
        proc = subprocess.run(
            ["timedatectl", "set-ntp", "true" if enabled else "false"],
            capture_output=True,
            text=True,
            timeout=6,
            check=False,
        )
        if proc.returncode == 0:
            return True, ""
        err = (proc.stderr or proc.stdout or f"exit {proc.returncode}").strip()
        return False, err.splitlines()[0] if err else f"exit {proc.returncode}"
    except Exception as exc:
        return False, str(exc)


def trigger_ntp_sync() -> tuple[bool, str]:
    """Trigger immediate NTP refresh (timedatectl set-ntp true + optional chronyc makestep)."""
    ok, err = set_system_ntp(True)
    if not ok:
        return False, err
    if shutil.which("chronyc"):
        try:
            subprocess.run(
                ["chronyc", "makestep"],
                capture_output=True,
                text=True,
                timeout=4,
                check=False,
            )
        except Exception:
            pass
    return True, ""


def _make_timedate_analog_clock(size: int = 128) -> Any:
    """Render an authentic Windows 7 Date and Time porcelain-aqua Cairo analog clock."""
    da = Gtk.DrawingArea()
    da.set_content_width(size)
    da.set_content_height(size)
    da.set_halign(Gtk.Align.CENTER)
    da.set_valign(Gtk.Align.CENTER)

    def _draw(_area: Any, cr: Any, w: int, h: int) -> None:
        cx, cy = w / 2.0, h / 2.0
        r = min(w, h) / 2.0 - 4.0

        # Soft drop shadow
        cr.arc(cx, cy + 1.5, r + 1.2, 0, 2 * math.pi)
        cr.set_source_rgba(0.08, 0.22, 0.38, 0.16)
        cr.fill()

        # Metallic brushed silver-aqua outer bezel
        bezel = cairo.LinearGradient(0, 2, 0, h - 2)
        bezel.add_color_stop_rgb(0.0, 0.90, 0.95, 0.99)
        bezel.add_color_stop_rgb(0.45, 0.56, 0.69, 0.80)
        bezel.add_color_stop_rgb(0.55, 0.44, 0.58, 0.72)
        bezel.add_color_stop_rgb(1.0, 0.82, 0.90, 0.96)
        cr.arc(cx, cy, r, 0, 2 * math.pi)
        cr.set_source(bezel)
        cr.fill()

        cr.arc(cx, cy, r, 0, 2 * math.pi)
        cr.set_source_rgba(0.28, 0.44, 0.60, 0.72)
        cr.set_line_width(1.0)
        cr.stroke()

        # Porcelain-white dial face
        face = cairo.RadialGradient(cx, cy - r * 0.24, r * 0.08, cx, cy, r * 0.92)
        face.add_color_stop_rgb(0.0, 1.0, 1.0, 1.0)
        face.add_color_stop_rgb(0.75, 0.95, 0.98, 1.0)
        face.add_color_stop_rgb(1.0, 0.84, 0.91, 0.97)
        cr.arc(cx, cy, r - 4.5, 0, 2 * math.pi)
        cr.set_source(face)
        cr.fill()

        # Curved top glass reflection
        cr.save()
        cr.arc(cx, cy, r - 5.0, 0, 2 * math.pi)
        cr.clip()
        cr.move_to(cx - r, cy - r)
        cr.line_to(cx + r, cy - r)
        cr.line_to(cx + r, cy - r * 0.06)
        cr.curve_to(cx + r * 0.25, cy - r * 0.22, cx - r * 0.25, cy + r * 0.14, cx - r, cy + r * 0.08)
        cr.close_path()
        sheen = cairo.LinearGradient(0, cy - r, 0, cy + r * 0.1)
        sheen.add_color_stop_rgba(0.0, 1.0, 1.0, 1.0, 0.70)
        sheen.add_color_stop_rgba(1.0, 1.0, 1.0, 1.0, 0.05)
        cr.set_source(sheen)
        cr.fill()
        cr.restore()

        # 60 minute ticks + 12 bold hour ticks
        for i in range(60):
            ang = (i * math.pi) / 30.0
            is_quarter = i % 15 == 0
            is_hour = i % 5 == 0
            inner = r - (14.0 if is_quarter else (11.0 if is_hour else 8.2))
            outer = r - 5.8
            cr.move_to(cx + math.cos(ang) * inner, cy + math.sin(ang) * inner)
            cr.line_to(cx + math.cos(ang) * outer, cy + math.sin(ang) * outer)
            if is_quarter:
                cr.set_source_rgba(0.14, 0.30, 0.48, 0.94)
                cr.set_line_width(2.0)
            elif is_hour:
                cr.set_source_rgba(0.22, 0.40, 0.58, 0.78)
                cr.set_line_width(1.3)
            else:
                cr.set_source_rgba(0.42, 0.56, 0.70, 0.42)
                cr.set_line_width(0.75)
            cr.stroke()

        now = datetime.datetime.now()
        sec = now.second
        minute = now.minute + sec / 60.0
        hour = (now.hour % 12) + minute / 60.0

        def _hand(angle: float, length: float, width: float, rgb: tuple[float, float, float]) -> None:
            cr.move_to(cx, cy)
            cr.line_to(cx + math.cos(angle) * length, cy + math.sin(angle) * length)
            cr.set_source_rgb(*rgb)
            cr.set_line_width(width)
            cr.set_line_cap(cairo.LINE_CAP_ROUND)
            cr.stroke()

        _hand((hour * math.pi) / 6.0 - math.pi / 2.0, r * 0.48, 3.0, (0.10, 0.22, 0.36))
        _hand((minute * math.pi) / 30.0 - math.pi / 2.0, r * 0.68, 2.0, (0.12, 0.28, 0.44))
        _hand((sec * math.pi) / 30.0 - math.pi / 2.0, r * 0.75, 1.1, (0.12, 0.58, 0.90))

        # Center sapphire jewel cap
        cr.arc(cx, cy, 3.4, 0, 2 * math.pi)
        cr.set_source_rgb(0.18, 0.58, 0.92)
        cr.fill()
        cr.arc(cx, cy, 1.5, 0, 2 * math.pi)
        cr.set_source_rgb(0.95, 0.99, 1.0)
        cr.fill()

    da.set_draw_func(_draw)
    return da


# ---------------------------------------------------------------------------
# Classic 3-Tab Windows 7 Date and Time Properties Dialog (`timedate.cpl`)
# ---------------------------------------------------------------------------

class Aero7DateTimeDialog(Aero7PropertySheetDialog):
    """
    1:1 Windows 7 Ultimate 'Date and Time' (`timedate.cpl`) 3-tab modal Property Sheet:
      - Tab 0: Date and Time (Calendar + live 1Hz Cairo analog clock + timezone selector)
      - Tab 1: Additional Clocks (up to 2 extra timezones persisted to clock-prefs.json)
      - Tab 2: Internet Time (NTP sync status, server selector, enable toggle, Update now)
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
        self._on_applied = on_applied
        self.i18n = BaseI18n(TIMEDATE_STRINGS, self._settings)
        t = self.i18n.t

        super().__init__(
            parent if isinstance(parent, Gtk.Window) else None,
            title=t("dlg.title"),
            icon_name="aero7-cp-clock",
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
        self.add_css_class("aero7-timedate-props-dialog")
        for btn in (self.btn_ok, self.btn_cancel, self.btn_apply):
            btn.add_css_class("cp-b2-compact-btn")

        self._syncing = True
        self._destroyed = False
        self._tick_timer_id: int = 0

        self._status = collect_timedate_status()
        self._tz_list = list_available_timezones()
        cur_tz = self._status.get("timezone") or "UTC"
        if cur_tz and cur_tz not in self._tz_list:
            self._tz_list = sorted(set(self._tz_list) | {cur_tz})
        now_utc = datetime.datetime.now(datetime.timezone.utc)
        self._tz_labels = [format_tz_offset_label(z, now_utc) for z in self._tz_list]

        prefs = load_clock_prefs()
        self._applied_tz: str = cur_tz
        self._staged_tz: str = cur_tz
        self._applied_ntp: bool = bool(self._status.get("ntp_enabled", False))
        self._staged_ntp: bool = self._applied_ntp
        self._staged_ntp_server: str = str(prefs.get("ntp_server") or DEFAULT_NTP_SERVERS[0])
        self._staged_clocks: list[dict[str, Any]] = [
            dict(prefs["additional_clocks"][0]),
            dict(prefs["additional_clocks"][1]),
        ]

        # Ensure configured additional clock timezones exist in dropdown
        for clk in self._staged_clocks:
            tz_val = clk.get("timezone", "")
            if tz_val and tz_val not in self._tz_list:
                self._tz_list.append(tz_val)
                self._tz_labels.append(format_tz_offset_label(tz_val, now_utc))

        self._analog_da: Any = None
        self._digital_lbl: Any = None
        self._date_readout_lbl: Any = None
        self._cur_tz_lbl: Any = None
        self._clock_preview_labels: list[Any] = []
        self._ntp_status_lbl: Any = None
        self._ntp_service_lbl: Any = None
        self._ntp_synced_lbl: Any = None
        self._ntp_rtc_lbl: Any = None
        self._btn_ntp_update: Any = None

        self._build_datetime_tab()
        self._build_additional_clocks_tab()
        self._build_internet_time_tab()

        self.notebook.set_current_page(max(0, min(2, int(initial_tab))))
        self._syncing = False
        self.set_dirty(False)
        self._refresh_live_clocks()
        self._tick_timer_id = GLib.timeout_add_seconds(1, self._on_tick)
        self.connect("destroy", self._on_dlg_destroy)

    def _mark_dirty(self) -> None:
        if not self._syncing:
            self.set_dirty(True)

    # ---- Tab 0: Date and Time ----

    def _build_datetime_tab(self) -> None:
        t = self.i18n.t
        page = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8)

        grp_dt_outer, grp_dt = self.make_groupbox(t("dt.grp_datetime"))
        grp_dt.set_spacing(6)
        page.append(grp_dt_outer)

        cols = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=12)
        cols.set_hexpand(True)

        # Left: Calendar widget
        cal_col = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=4)
        self._calendar = Gtk.Calendar()
        self._calendar.set_show_heading(True)
        self._calendar.set_show_day_names(True)
        cal_col.append(self._calendar)
        cols.append(cal_col)

        # Right: Live Cairo analog clock + digital time + selected date
        clk_col = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=6)
        clk_col.set_hexpand(True)
        clk_col.set_halign(Gtk.Align.CENTER)
        clk_col.set_valign(Gtk.Align.CENTER)

        self._analog_da = _make_timedate_analog_clock(124)
        clk_col.append(self._analog_da)

        self._digital_lbl = Gtk.Label(label="", xalign=0.5)
        self._digital_lbl.add_css_class("cp-field-val-strong")
        clk_col.append(self._digital_lbl)

        self._date_readout_lbl = Gtk.Label(label="", xalign=0.5)
        self._date_readout_lbl.add_css_class("cp-field-val")
        clk_col.append(self._date_readout_lbl)

        cols.append(clk_col)
        grp_dt.append(cols)

        # Time zone GroupBox
        grp_tz_outer, grp_tz = self.make_groupbox(t("dt.grp_timezone"))
        grp_tz.set_spacing(6)
        page.append(grp_tz_outer)

        cur_row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
        cur_k = Gtk.Label(label=t("dt.current_tz"), xalign=0.0)
        cur_k.add_css_class("cp-field-key")
        cur_row.append(cur_k)
        self._cur_tz_lbl = Gtk.Label(label=format_tz_offset_label(self._applied_tz), xalign=0.0)
        self._cur_tz_lbl.add_css_class("cp-field-val-strong")
        self._cur_tz_lbl.set_hexpand(True)
        self._cur_tz_lbl.set_ellipsize(Pango.EllipsizeMode.END)
        cur_row.append(self._cur_tz_lbl)
        grp_tz.append(cur_row)

        tz_row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
        tz_k = Gtk.Label(label=t("dt.select_tz"), xalign=0.0)
        tz_k.add_css_class("cp-field-key")
        tz_row.append(tz_k)

        self._dd_tz = Gtk.DropDown.new_from_strings(self._tz_labels)
        self._dd_tz.add_css_class("cp-dropdown")
        self._dd_tz.set_enable_search(True)
        self._dd_tz.set_hexpand(True)
        cur_idx = self._tz_list.index(self._staged_tz) if self._staged_tz in self._tz_list else 0
        self._dd_tz.set_selected(cur_idx)

        def _on_tz_selected(dd: Any, _pspec: Any) -> None:
            if self._syncing:
                return
            idx = int(dd.get_selected())
            if 0 <= idx < len(self._tz_list):
                self._staged_tz = self._tz_list[idx]
                self._mark_dirty()

        self._dd_tz.connect("notify::selected", _on_tz_selected)
        tz_row.append(self._dd_tz)
        grp_tz.append(tz_row)

        tz_hint = Gtk.Label(label=t("dt.tz_hint"), xalign=0.0)
        tz_hint.add_css_class("aero7-dialog-sub")
        tz_hint.set_wrap(True)
        grp_tz.append(tz_hint)

        self.add_tab(t("tab.datetime"), page)

    # ---- Tab 1: Additional Clocks ----

    def _build_additional_clocks_tab(self) -> None:
        t = self.i18n.t
        page = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8)

        intro = Gtk.Label(label=t("clk.intro"), xalign=0.0)
        intro.add_css_class("cp-field-val")
        intro.set_wrap(True)
        page.append(intro)

        self._clock_preview_labels = []
        for idx, grp_key in ((0, "clk.grp_1"), (1, "clk.grp_2")):
            clk = self._staged_clocks[idx]
            grp_outer, grp = self.make_groupbox(t(grp_key))
            grp.set_spacing(6)
            page.append(grp_outer)

            chk = Gtk.CheckButton(label=t("clk.show_clock"))
            chk.set_active(bool(clk.get("enabled", False)))
            grp.append(chk)

            tz_row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
            tz_lbl = Gtk.Label(label=t("clk.select_tz"), xalign=0.0)
            tz_lbl.add_css_class("cp-field-key")
            tz_row.append(tz_lbl)

            dd = Gtk.DropDown.new_from_strings(self._tz_labels)
            dd.add_css_class("cp-dropdown")
            dd.set_enable_search(True)
            dd.set_hexpand(True)
            sel_idx = self._tz_list.index(clk["timezone"]) if clk["timezone"] in self._tz_list else 0
            dd.set_selected(sel_idx)
            dd.set_sensitive(bool(clk.get("enabled", False)))
            tz_row.append(dd)
            grp.append(tz_row)

            name_row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
            name_lbl = Gtk.Label(label=t("clk.display_name"), xalign=0.0)
            name_lbl.add_css_class("cp-field-key")
            name_row.append(name_lbl)

            ent = Gtk.Entry()
            ent.add_css_class("cp-inline-filter")
            ent.set_hexpand(True)
            ent.set_text(str(clk.get("label") or ""))
            ent.set_sensitive(bool(clk.get("enabled", False)))
            name_row.append(ent)
            grp.append(name_row)

            prev_row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
            prev_k = Gtk.Label(label=t("clk.preview"), xalign=0.0)
            prev_k.add_css_class("cp-field-key")
            prev_row.append(prev_k)
            prev_v = Gtk.Label(label="", xalign=0.0)
            prev_v.add_css_class("cp-field-val-strong")
            prev_v.set_hexpand(True)
            prev_row.append(prev_v)
            grp.append(prev_row)
            self._clock_preview_labels.append(prev_v)

            def _on_chk(btn: Any, i: int = idx, drop: Any = dd, entry: Any = ent) -> None:
                en = bool(btn.get_active())
                self._staged_clocks[i]["enabled"] = en
                drop.set_sensitive(en)
                entry.set_sensitive(en)
                self._mark_dirty()

            def _on_tz(drop: Any, _pspec: Any, i: int = idx) -> None:
                if self._syncing:
                    return
                pos = int(drop.get_selected())
                if 0 <= pos < len(self._tz_list):
                    self._staged_clocks[i]["timezone"] = self._tz_list[pos]
                    self._refresh_live_clocks()
                    self._mark_dirty()

            def _on_name(entry: Any, i: int = idx) -> None:
                if self._syncing:
                    return
                self._staged_clocks[i]["label"] = entry.get_text().strip()
                self._mark_dirty()

            chk.connect("toggled", _on_chk)
            dd.connect("notify::selected", _on_tz)
            ent.connect("changed", _on_name)

        self.add_tab(t("tab.clocks"), page)

    # ---- Tab 2: Internet Time ----

    def _build_internet_time_tab(self) -> None:
        t = self.i18n.t
        page = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=10)

        grp_set_outer, grp_set = self.make_groupbox(t("ntp.grp_settings"))
        grp_set.set_spacing(8)
        page.append(grp_set_outer)

        self._chk_ntp = Gtk.CheckButton(label=t("ntp.enable"))
        self._chk_ntp.set_active(self._staged_ntp)
        self._chk_ntp.set_sensitive(bool(self._status.get("can_ntp", True)))
        grp_set.append(self._chk_ntp)

        srv_row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
        srv_lbl = Gtk.Label(label=t("ntp.server_lbl"), xalign=0.0)
        srv_lbl.add_css_class("cp-field-key")
        srv_row.append(srv_lbl)

        servers = list(DEFAULT_NTP_SERVERS)
        if self._staged_ntp_server not in servers:
            servers.insert(0, self._staged_ntp_server)
        self._ntp_servers = servers

        self._dd_ntp_server = Gtk.DropDown.new_from_strings(servers)
        self._dd_ntp_server.add_css_class("cp-dropdown")
        self._dd_ntp_server.set_hexpand(True)
        self._dd_ntp_server.set_selected(servers.index(self._staged_ntp_server))
        self._dd_ntp_server.set_sensitive(self._staged_ntp)
        srv_row.append(self._dd_ntp_server)

        self._btn_ntp_update = Gtk.Button(label=t("ntp.btn_update"))
        self._btn_ntp_update.add_css_class("aero7-win7-btn")
        self._btn_ntp_update.add_css_class("cp-b2-compact-btn")
        self._btn_ntp_update.set_sensitive(self._staged_ntp and bool(self._status.get("has_timedatectl")))
        self._btn_ntp_update.connect("clicked", self._on_ntp_update_now)
        srv_row.append(self._btn_ntp_update)
        grp_set.append(srv_row)

        def _on_ntp_chk(btn: Any) -> None:
            en = bool(btn.get_active())
            self._staged_ntp = en
            self._dd_ntp_server.set_sensitive(en)
            self._btn_ntp_update.set_sensitive(en and bool(self._status.get("has_timedatectl")))
            self._mark_dirty()

        def _on_srv_sel(dd: Any, _pspec: Any) -> None:
            if self._syncing:
                return
            pos = int(dd.get_selected())
            if 0 <= pos < len(self._ntp_servers):
                self._staged_ntp_server = self._ntp_servers[pos]
                self._mark_dirty()

        self._chk_ntp.connect("toggled", _on_ntp_chk)
        self._dd_ntp_server.connect("notify::selected", _on_srv_sel)

        # Live Synchronization Status GroupBox
        grp_st_outer, grp_st = self.make_groupbox(t("ntp.grp_status"))
        grp_st.set_spacing(5)
        page.append(grp_st_outer)

        def _kv(label_key: str) -> Any:
            row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
            kl = Gtk.Label(label=t(label_key), xalign=0.0)
            kl.add_css_class("cp-field-key")
            row.append(kl)
            vl = Gtk.Label(label="", xalign=0.0)
            vl.add_css_class("cp-field-val")
            vl.set_hexpand(True)
            vl.set_wrap(True)
            row.append(vl)
            grp_st.append(row)
            return vl

        self._ntp_service_lbl = _kv("ntp.service_lbl")
        self._ntp_synced_lbl = _kv("ntp.synced_lbl")
        self._ntp_rtc_lbl = _kv("ntp.rtc_lbl")
        self._ntp_status_lbl = _kv("ntp.status_lbl")
        self._refresh_ntp_status_labels()

        self.add_tab(t("tab.internet"), page)

    def _refresh_ntp_status_labels(self, custom_msg: str | None = None) -> None:
        t = self.i18n.t
        st = self._status
        if self._ntp_service_lbl is not None:
            self._ntp_service_lbl.set_text(
                t("ntp.state_active") if st.get("ntp_enabled") else t("ntp.state_inactive")
            )
        if self._ntp_synced_lbl is not None:
            self._ntp_synced_lbl.set_text(t("ntp.yes") if st.get("ntp_synced") else t("ntp.no"))
        if self._ntp_rtc_lbl is not None:
            self._ntp_rtc_lbl.set_text(t("ntp.yes") if st.get("local_rtc") else t("ntp.no"))
        if self._ntp_status_lbl is not None:
            if custom_msg is not None:
                self._ntp_status_lbl.set_text(custom_msg)
            elif not st.get("ntp_enabled"):
                self._ntp_status_lbl.set_text(t("ntp.status_disabled"))
            elif st.get("ntp_synced"):
                self._ntp_status_lbl.set_text(t("ntp.status_synced"))
            else:
                self._ntp_status_lbl.set_text(t("ntp.status_unsynced"))

    def _on_ntp_update_now(self, *_args: Any) -> None:
        t = self.i18n.t
        if self._btn_ntp_update is not None:
            self._btn_ntp_update.set_sensitive(False)
        self._refresh_ntp_status_labels(t("ntp.status_updating"))

        def _worker() -> None:
            ok, err = trigger_ntp_sync()
            latest = collect_timedate_status()

            def _done() -> bool:
                if self._destroyed:
                    return False
                self._status = latest
                self._applied_ntp = bool(latest.get("ntp_enabled", False))
                if self._btn_ntp_update is not None:
                    self._btn_ntp_update.set_sensitive(self._staged_ntp and bool(latest.get("has_timedatectl")))
                if ok:
                    self._refresh_ntp_status_labels(t("ntp.status_updated_ok"))
                else:
                    self._refresh_ntp_status_labels(t("ntp.status_updated_err", err=err))
                return False

            GLib.idle_add(_done)

        threading.Thread(target=_worker, daemon=True).start()

    # ---- 1Hz Live Clock Refresh ----

    def _refresh_live_clocks(self) -> None:
        now = datetime.datetime.now()
        now_utc = datetime.datetime.now(datetime.timezone.utc)
        if self._digital_lbl is not None:
            self._digital_lbl.set_text(now.strftime("%H:%M:%S"))
        if self._date_readout_lbl is not None:
            wd_name = self.i18n.t(f"weekday.{now.weekday()}")
            self._date_readout_lbl.set_text(f"{now.strftime('%Y-%m-%d')}  ({wd_name})")
        if self._analog_da is not None:
            self._analog_da.queue_draw()
        for idx, lbl in enumerate(self._clock_preview_labels):
            if idx < len(self._staged_clocks):
                tz = self._staged_clocks[idx].get("timezone", "UTC")
                lbl.set_text(format_additional_clock_preview(tz, now_utc))

    def _on_tick(self) -> bool:
        if self._destroyed:
            return False
        self._refresh_live_clocks()
        return True

    # ---- Apply & Lifecycle ----

    def on_apply_changes(self) -> bool:
        t = self.i18n.t
        save_clock_prefs(
            {
                "additional_clocks": self._staged_clocks,
                "ntp_server": self._staged_ntp_server,
            }
        )

        notice_msg = t("notice.applied")
        if self._staged_tz != self._applied_tz:
            ok_tz, err_tz = set_system_timezone(self._staged_tz)
            if ok_tz:
                self._applied_tz = self._staged_tz
                if self._cur_tz_lbl is not None:
                    self._cur_tz_lbl.set_text(format_tz_offset_label(self._applied_tz))
            else:
                notice_msg = t("notice.tz_err", err=err_tz)

        if self._staged_ntp != self._applied_ntp:
            ok_ntp, err_ntp = set_system_ntp(self._staged_ntp)
            if ok_ntp:
                self._applied_ntp = self._staged_ntp
                self._status = collect_timedate_status()
                self._refresh_ntp_status_labels()
            else:
                notice_msg = t("notice.ntp_err", err=err_ntp)

        if self._parent_win is not None and hasattr(self._parent_win, "_show_notice"):
            self._parent_win._show_notice(notice_msg)
        if callable(self._on_applied):
            try:
                self._on_applied()
            except Exception:
                pass
        return True

    def _on_dlg_destroy(self, *_args: Any) -> None:
        self._destroyed = True
        if self._tick_timer_id:
            try:
                GLib.source_remove(self._tick_timer_id)
            except Exception:
                pass
            self._tick_timer_id = 0
        if self._parent_win is not None and getattr(self._parent_win, "_timedate_props_dlg", None) is self:
            self._parent_win._timedate_props_dlg = None


def open_timedate_properties_dialog(
    parent_win: Any = None,
    initial_tab: int = 0,
    settings: Any | None = None,
) -> Aero7DateTimeDialog:
    """Open (or focus) the 3-tab Windows 7 Date and Time Properties modal sheet."""
    ensure_controlpanel_css()
    if parent_win is not None:
        existing = getattr(parent_win, "_timedate_props_dlg", None)
        if existing is not None:
            try:
                existing.notebook.set_current_page(max(0, min(2, int(initial_tab))))
                existing.present()
                return existing
            except Exception:
                parent_win._timedate_props_dlg = None

    dlg = Aero7DateTimeDialog(
        parent=parent_win,
        settings=settings,
        initial_tab=initial_tab,
    )
    if parent_win is not None:
        parent_win._timedate_props_dlg = dlg
    dlg.present()
    return dlg
